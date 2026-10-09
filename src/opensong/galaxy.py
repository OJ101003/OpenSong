"""High-level Galaxy Buds operations over RFCOMM."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from uuid import UUID

from .bt import normalize_address, resolver
from .bt.rfcomm import RfcommLink, connect_with_retry
from .protocol import smep
from .protocol.frame import Channel, Frame
from .protocol.ids import Uuids

log = logging.getLogger(__name__)


@dataclass
class Channels:
    manager: int | None
    manager_framing: Channel
    smep: int | None


def resolve_channels(address: str) -> Channels:
    r = resolver()
    manager = r.rfcomm_channel(address, Uuids.SPP_NEW)
    framing = Channel.MANAGER
    if manager is None:
        manager = r.rfcomm_channel(address, Uuids.SPP_LEGACY)
        # SPP_LEGACY is shared by the 2019 Buds (FE/EE) and the Buds+ (FD/DD);
        # the frames themselves tell them apart, so default to FD/DD.
    return Channels(manager, framing, r.rfcomm_channel(address, Uuids.SMEP))


def open_smep(address: str, channel: int | None = None) -> RfcommLink:
    address = normalize_address(address)
    if channel is None:
        channel = resolver().rfcomm_channel(address, Uuids.SMEP)
        if channel is None:
            raise LookupError(f"couldn't find the Galaxy SMEP service ({Uuids.SMEP}) on {address}. "
                              "Make sure the earbuds are out of the case and nearby; "
                              "only Galaxy Buds2 and newer have it")
    return connect_with_retry(address, channel, Channel.SMEP)


def open_manager(address: str, channel: int | None = None,
                 framing: Channel = Channel.MANAGER) -> RfcommLink:
    address = normalize_address(address)
    if channel is None:
        chans = resolve_channels(address)
        if chans.manager is None:
            raise LookupError(f"{address} exposes no Galaxy Buds manager service")
        channel, framing = chans.manager, chans.manager_framing
    return connect_with_retry(address, channel, framing)


@dataclass
class UnlockResult:
    written: bool
    reported_as_ver: int | None
    frames: list[Frame]

    @property
    def verified(self) -> bool:
        return self.reported_as_ver in (2, 3)


def unlock_multipoint(address: str, as_ver: int = 2, listen: float = 3.0,
                      channel: int | None = None) -> UnlockResult:
    """Declare this host Auto Switch capable so the buds keep both links.

    Must be repeated whenever the buds have been in the case. The buds answer
    with a burst of MDE reports; the last one holds the stored value.
    """
    with open_smep(address, channel) as link:
        link.send(smep.mde_set_as_version(as_ver))
        frames = link.read_frames(listen)
    reported = None
    for f in frames:
        try:
            value = smep.as_version_from_report(smep.SmepMessage.from_frame(f))
        except ValueError:
            continue
        if value is not None:
            reported = value
    return UnlockResult(True, reported, frames)


@dataclass
class BudsStatus:
    features: dict[str, bytes]
    state: dict[str, bytes]
    report: smep.MdeReport | None


def read_status(address: str, listen: float = 1.5, report_wait: float = 12.0) -> BudsStatus:
    """Read features, state and the MDE peer table. Writes nothing.

    The MDE report can't be requested. The buds push one when a host writes
    MDE_VERSION (any host, as far as we can tell), so we only wait
    ``report_wait`` seconds for one and may come back without it.
    """
    features: dict[str, bytes] = {}
    state: dict[str, bytes] = {}
    report = None

    def absorb(frames):
        nonlocal report
        for f in frames:
            try:
                msg = smep.SmepMessage.from_frame(f)
            except ValueError:
                continue  # empty or non-SMEP frame
            report = smep.mde_report_from(msg) or report
            yield msg

    with open_smep(address) as link:
        for key, target in ((0x0100, features), (0x0200, state)):
            link.send(smep.read_property(key))
            for msg in absorb(link.read_frames(listen)):
                if msg.op == smep.SmepOp.READ_PROPERTY:
                    target.update({p.name: p.value for p in msg.properties()})
        deadline = time.monotonic() + report_wait
        while report is None and time.monotonic() < deadline:
            list(absorb(link.read_frames(1.0)))
    return BudsStatus(features, state, report)


def describe(frame: Frame) -> str:
    """One-line human readable summary, for monitors and logs."""
    from .protocol.ids import MsgId

    if frame.channel is Channel.SMEP:
        try:
            msg = smep.SmepMessage.from_frame(frame)
        except ValueError:
            return f"SMEP ? {frame.payload.hex(' ')}"
        props = msg.properties()
        if props:
            inner = ", ".join(f"{p.name}={p.value.hex(' ')}" for p in props)
            return f"SMEP {msg.op_name} {inner}"
        return f"SMEP {msg.op_name} {msg.body.hex(' ')}"
    try:
        name = MsgId(frame.msg_id).name
    except ValueError:
        name = f"0x{frame.msg_id:02X}"
    kind = "RSP" if frame.response else "REQ"
    return f"{name} {kind} {frame.payload.hex(' ')}"


def service_report(address: str) -> dict[UUID, int | None]:
    r = resolver()
    if hasattr(r, "rfcomm_services"):
        return r.rfcomm_services(normalize_address(address))
    return {u: r.rfcomm_channel(address, u) for u in (Uuids.SPP_NEW, Uuids.SPP_LEGACY, Uuids.SMEP)}
