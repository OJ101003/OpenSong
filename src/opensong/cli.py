"""``opensong`` command line."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from . import __version__
from .bt import normalize_address


def _parse_int(text: str) -> int:
    return int(text, 0)


def cmd_devices(args) -> int:
    from .bt import resolver

    for d in resolver().paired_devices():
        state = {True: "connected", False: "", None: "?"}[d.connected]
        print(f"{d.address}  {d.name:<32} {state}")
    return 0


def cmd_services(args) -> int:
    from .galaxy import service_report
    from .protocol.ids import Uuids

    known = {v: k for k, v in vars(Uuids).items() if not k.startswith("_")}
    report = service_report(args.address)
    if not report:
        print("no RFCOMM services found (is the device on and in range?)")
    for uuid, channel in report.items():
        print(f"ch {channel!s:>4}  {uuid}  {known.get(uuid, '')}")
    return 0


def cmd_monitor(args) -> int:
    from .galaxy import describe, open_manager, open_smep
    from .protocol.ids import ClientDeviceType
    from .protocol.messages import manager_info

    link = open_smep(args.address) if args.smep else open_manager(args.address)
    with link:
        if args.manager_info and not args.smep:
            link.send(manager_info(ClientDeviceType.OTHER))
        deadline = time.monotonic() + args.seconds if args.seconds else None
        while deadline is None or time.monotonic() < deadline:
            for frame in link.read_frames(1.0):
                stamp = time.strftime("%H:%M:%S")
                print(f"{stamp}  {describe(frame)}")
                if args.raw:
                    print(f"          {frame.hex()}")
    return 0


def _text(value: bytes) -> str:
    if value and all(32 <= c < 127 for c in value):
        return value.decode("ascii")
    return value.hex(" ")


def cmd_status(args) -> int:
    from .bt import resolver
    from .galaxy import read_status

    st = read_status(args.address)
    s, f = st.state, st.features

    def get(key, conv=lambda v: v[0] if v else None):
        return conv(s[key]) if key in s else "?"

    print(f"{_text(s.get('STATE_FULL_NAME', b''))}  ({_text(s.get('STATE_MODEL_STR', b''))}, "
          f"firmware {_text(s.get('STATE_BINARY_VERSION_STR', b''))})")
    print(f"battery L/R: {get('STATE_BATTERY_L')}% / {get('STATE_BATTERY_R')}%    "
          f"connected hosts: {get('STATE_CONN_COUNT')}    "
          f"bonded hosts: {get('STATE_NUM_OF_BONDED_DEVICES', lambda v: int.from_bytes(v, 'little'))}")

    def supported(key):
        return "yes" if any(f.get(key, b"")) else "no"

    print(f"auto switch supported: {supported('FEATURE_AUTO_SWITCH')}    "
          f"LE audio: {supported('FEATURE_LE_AUDIO')}")
    if st.report is None:
        print("\nno MDE peer report was pushed while waiting. The buds send one when a host")
        print("writes MDE_VERSION; `opensong unlock` forces one (it writes asVer=2 for this host).")
        return 0
    names = {}
    try:
        r = resolver()
        names = {d.address: d.name for d in r.paired_devices()}
        if hasattr(r, "local_address"):
            names[r.local_address()] = "this host"
    except Exception:
        pass
    print(f"\nMDE peers (asVer {st.report.as_ver} in report header):")
    for peer in st.report.peers:
        host = next((f"{n} ({a})" for a, n in names.items() if peer.matches(a)), f"..{peer.address_suffix}")
        print(f"  slot {peer.slot}  asVer {peer.as_ver}  flags 0x{peer.flags:02X}  "
              f"hash {peer.account_hash.hex()}  {host}")
    if args.raw:
        print(f"\nraw: {st.report.raw.hex(' ')}")
    return 0


def cmd_unlock(args) -> int:
    from .galaxy import describe, unlock_multipoint
    from .protocol import smep

    result = unlock_multipoint(args.address, as_ver=args.as_ver)
    for f in result.frames:
        logging.debug("reply: %s", describe(f))
        report = smep.report_in_frame(f)
        if report:
            for peer in report.peers:
                print(f"  peer ..{peer.address_suffix}  slot {peer.slot}  asVer {peer.as_ver}  flags 0x{peer.flags:02X}")
    if result.verified:
        print(f"OK: buds report asVer={result.reported_as_ver}; this host can now share the buds")
        return 0
    if result.reported_as_ver is None:
        print("written, but the buds sent no MDE report to verify it")
        return 0
    print(f"buds report asVer={result.reported_as_ver}, expected 2 or 3")
    return 1


def cmd_smep_read(args) -> int:
    from .galaxy import describe, open_smep
    from .protocol import smep
    from .protocol.ids import SmepProperty

    key = SmepProperty[args.key].value if args.key in SmepProperty.__members__ else _parse_int(args.key)
    with open_smep(args.address) as link:
        link.send(smep.read_property(key))
        for frame in link.read_frames(args.seconds):
            print(describe(frame))
    return 0


def cmd_send(args) -> int:
    from .galaxy import describe, open_manager, open_smep
    from .protocol.frame import Channel, Frame

    payload = bytes.fromhex(args.payload) if args.payload else b""
    channel = Channel.SMEP if args.smep else Channel.MANAGER
    frame = Frame(_parse_int(args.msg_id), payload, channel=channel)
    print(f">> {frame.hex()}")
    with (open_smep(args.address) if args.smep else open_manager(args.address)) as link:
        link.send(frame)
        for reply in link.read_frames(args.seconds):
            print(f"<< {describe(reply)}")
    return 0


def cmd_audio(args) -> int:
    from . import audio

    ctl = audio.controller()
    if args.action == "list":
        if not hasattr(ctl, "bluetooth_endpoints"):
            print("listing endpoints is only implemented on Windows")
            return 1
        for e in ctl.bluetooth_endpoints():
            state = "active" if e.active else "disconnected"
            print(f"{e.flow:<8} {state:<13} {e.address or '-':<18} {e.name}")
        return 0
    if not args.target:
        print("audio connect/disconnect needs a device name or address")
        return 2
    getattr(ctl, args.action)(args.target)
    print(f"{args.action} requested for {args.target}")
    return 0


def cmd_activity(args) -> int:
    from .activity import monitor

    m = monitor()
    while True:
        print(time.strftime("%H:%M:%S"), m.current().name, flush=True)
        if not args.follow:
            return 0
        time.sleep(1)


def cmd_decode_capture(args) -> int:
    from .capture import decode
    from .galaxy import describe

    for c in decode(args.file):
        arrow = "host->buds" if c.sent else "buds->host"
        print(f"#{c.index:<6} h{c.handle:03x} dlci {c.dlci:<2} {arrow}  {describe(c.frame)}")
        if args.raw:
            print(f"        {c.frame.hex()}")
    return 0


def cmd_keygen(args) -> int:
    from .agent.net import new_key

    print(new_key())
    return 0


def cmd_init(args) -> int:
    from .agent.net import new_key
    from .config import Config, DeviceConfig, default_path

    path = Path(args.config) if args.config else default_path()
    if path.exists() and not args.force:
        print(f"{path} already exists (use --force to overwrite)")
        return 1
    cfg = Config(key=args.key or new_key())
    for spec in args.device or []:
        address, _, name = spec.partition("=")
        cfg.devices.append(DeviceConfig(address=address, name=name, mode=args.mode,
                                        galaxy_unlock=args.galaxy_unlock))
    cfg.save(path)
    print(f"wrote {path}")
    print(f"group key: {cfg.key}")
    print("use the same key on every host (opensong init --key <key> ...)")
    return 0


def cmd_agent(args) -> int:
    from .agent.daemon import Agent
    from .config import Config, default_path

    path = Path(args.config) if args.config else default_path()
    Agent(Config.load(path)).run()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="opensong", description="Auto Switch for Galaxy Buds (and other earbuds) on any host")
    p.add_argument("-v", "--verbose", action="count", default=0)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("devices", help="list paired Bluetooth devices").set_defaults(fn=cmd_devices)

    s = sub.add_parser("services", help="list a device's RFCOMM services and channels")
    s.add_argument("address", type=normalize_address)
    s.set_defaults(fn=cmd_services)

    s = sub.add_parser("monitor", help="print frames from the buds")
    s.add_argument("address", type=normalize_address)
    s.add_argument("--smep", action="store_true", help="use the SMEP (Auto Switch) channel")
    s.add_argument("--seconds", type=float, default=0, help="stop after N seconds (default: forever)")
    s.add_argument("--manager-info", action="store_true", help="announce ourselves like the Wearable app")
    s.add_argument("--raw", action="store_true", help="also print raw bytes")
    s.set_defaults(fn=cmd_monitor)

    s = sub.add_parser("status", help="read-only: buds state and the hosts they accept as Auto Switch peers")
    s.add_argument("address", type=normalize_address)
    s.add_argument("--raw", action="store_true")
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("unlock", help="write MDE_VERSION so the buds keep this host connected alongside another")
    s.add_argument("address", type=normalize_address)
    s.add_argument("--as-ver", type=int, default=2)
    s.set_defaults(fn=cmd_unlock)

    s = sub.add_parser("smep-read", help="read an SMEP property (name or number)")
    s.add_argument("address", type=normalize_address)
    s.add_argument("key")
    s.add_argument("--seconds", type=float, default=2.0)
    s.set_defaults(fn=cmd_smep_read)

    s = sub.add_parser("send", help="send a raw frame (reverse engineering)")
    s.add_argument("address", type=normalize_address)
    s.add_argument("msg_id")
    s.add_argument("payload", nargs="?", default="")
    s.add_argument("--smep", action="store_true")
    s.add_argument("--seconds", type=float, default=2.0)
    s.set_defaults(fn=cmd_send)

    s = sub.add_parser("audio", help="list/connect/disconnect Bluetooth audio")
    s.add_argument("action", choices=["list", "connect", "disconnect"])
    s.add_argument("target", nargs="?", help="device name substring or address")
    s.set_defaults(fn=cmd_audio)

    s = sub.add_parser("activity", help="show what the switcher thinks this host is doing")
    s.add_argument("-f", "--follow", action="store_true")
    s.set_defaults(fn=cmd_activity)

    s = sub.add_parser("decode-capture", help="decode Galaxy Buds frames in an Android btsnoop_hci.log")
    s.add_argument("file")
    s.add_argument("--raw", action="store_true")
    s.set_defaults(fn=cmd_decode_capture)

    sub.add_parser("keygen", help="generate a group key").set_defaults(fn=cmd_keygen)

    s = sub.add_parser("init", help="write an agent config")
    s.add_argument("--config")
    s.add_argument("--key", help="existing group key (to join other hosts)")
    s.add_argument("--device", action="append", metavar="ADDR[=NAME]")
    s.add_argument("--mode", choices=["handoff", "multipoint"], default="handoff")
    s.add_argument("--galaxy-unlock", action="store_true")
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_init)

    s = sub.add_parser("agent", help="run the switching agent")
    s.add_argument("--config")
    s.set_defaults(fn=cmd_agent)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    level = logging.WARNING - 10 * min(args.verbose, 2)
    if args.cmd == "agent":
        level = min(level, logging.INFO)
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    logging.getLogger("comtypes").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    try:
        return args.fn(args)
    except KeyboardInterrupt:
        return 130
    except (LookupError, ConnectionError, OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
