# OpenSong architecture and roadmap

OpenSong has two layers:

1. **The tray app** (`src/opensong/tray/`), which ships in the installer. It's a quick
   switch: one click moves the earbuds to this PC or releases them. On Galaxy Buds it
   also keeps the PC registered as a multipoint peer.
2. **The research toolkit and LAN agent**: the protocol library, the `opensong` CLI,
   and an experimental agent that negotiates hand-offs between several computers.

## The tray app

```
 UI thread (Win32, ctypes only)              worker thread
 ┌──────────────────────────────┐   submit   ┌───────────────────────────────────────┐
 │ tray icon, menu, balloons    │ ─────────► │ queue: toggle / connect / release /   │
 │ Ctrl+Alt+B (RegisterHotKey)  │            │        select / multipoint            │
 │                              │ ◄───────── │ poll every 1.5 s: one Core Audio      │
 └──────────────────────────────┘   wake()   │   enumeration -> connected state      │
                                             │ connect/release: KS ONESHOT on the    │
                                             │   headset's A2DP + hands-free filters │
                                             │ on connect (Galaxy only), at +3 s and │
                                             │   +15 s: SMEP MDE_VERSION asVer=2     │
                                             │   (or 1 when multipoint is off)       │
                                             └───────────────────────────────────────┘
```

- `tray/win32.py`: hidden window, `Shell_NotifyIconW`, popup menu, hotkey.
- `tray/app.py`: the `Worker` (all Bluetooth calls) and the `TrayApp` (all drawing).
- `tray/icon.py`: draws the icon in code and writes PNG-in-ICO files.
- `winsetup.py`: per-user install with an atomic folder swap, autostart, the Settings >
  Apps entry, and uninstall.
- `packaging/`: PyInstaller entry points and `build.py`, which produces
  `dist/OpenSong-Setup-<version>.exe`.

Why asVer 2 is written twice: Samsung's own Windows app may register the PC as asVer 1
right after a connect, and the later write wins. See RESEARCH.md §2.6 for what the
buds do with asVer.

## LAN agent components

```
                 ┌──────────── LAN: UDP multicast 239.255.42.99:47999, HMAC-SHA256 ───────────┐
                 │                                                                            │
┌────────────────┴───────────────┐                                       ┌────────────────────┴─────┐
│ Agent (Windows PC)             │                                       │ Agent (laptop / Android) │
│                                │                                       │          …same…          │
│  activity/   media playing?    │   CLAIM / YIELD / DENY                └──────────────────────────┘
│              mic in use?  ───► agent/coordinator.py (pure logic)
│                                │        │ Connect / Disconnect
│  audio/windows.py  ◄───────────┘        ▼
│   KS ONESHOT_RECONNECT / DISCONNECT on the BT audio driver
│                                │
│  galaxy.py + protocol/         │  after every connect (Galaxy Buds2+):
│   RFCOMM → SMEP channel  ──────┼──► MDE_VERSION asVer=2  → the buds keep both links
└────────────────────────────────┘
```

| Module | Role |
|---|---|
| `protocol/frame.py`, `crc.py` | Galaxy Buds frame codec + stream reassembly |
| `protocol/smep.py`, `ids.py` | SMEP property protocol, MDE_VERSION, asVer report parsing |
| `protocol/messages.py` | Manager-channel messages used for switching (MULTIPOINT_INFO, seamless toggle) |
| `sdp.py` | SDP data-element parser: service UUID → RFCOMM channel |
| `bt/` | Paired-device listing and channel lookup (WinRT on Windows, sdptool on Linux), RFCOMM link |
| `audio/` | Connect/disconnect a headset's audio (Windows KS properties, BlueZ) |
| `activity/` | Local activity: IDLE < MEDIA < CALL |
| `agent/coordinator.py` | Hand-off negotiation as a pure state machine (fully unit-tested) |
| `agent/net.py` | Authenticated multicast transport with replay protection |
| `agent/daemon.py` | Polling loop that ties it all together |
| `capture.py` | btsnoop → RFCOMM → Galaxy frames, for reverse engineering |
| `tray/` | The Windows tray app (see above) |
| `winsetup.py` | Install, uninstall, autostart |

## Device modes

**handoff** (any earbuds). When this host's activity rises (idle → media,
or anything → call), it multicasts `CLAIM`. The host that holds the buds
either answers `DENY` (it is doing something at least as important) or
disconnects and answers `YIELD`, and then the claimer connects. If no agent answers within
`claim_timeout`, the claimer connects anyway. That covers buds that are free or held
by a host without an agent.

**multipoint** (Galaxy Buds2 and newer, with `galaxy_unlock: true`). The agent connects
as soon as there is local activity, and after each connect it writes `asVer=2` over
SMEP. The buds then keep this host and the other host connected and pick the
audio source themselves.

## Hand-off sequence

```
 PC agent                     Phone agent                    Buds
    │  media starts              │ (connected, idle)           │
    │── CLAIM(buds, MEDIA) ─────►│                             │
    │                            │── A2DP/HFP disconnect ─────►│
    │◄──── YIELD(buds, to=PC) ───│                             │
    │── KS ONESHOT_RECONNECT ──────────────────────────────────►│
    │── (Galaxy) SMEP: MDE_VERSION asVer=2 ────────────────────►│
```

## Security model

All agents share a 256-bit group key (`opensong keygen`). Every datagram is
HMAC-SHA256 signed. Datagrams more than 10 s old, or replays, are dropped. An
attacker on the LAN without the key can't make your host give up or grab
the buds. Multicast TTL is 1, so nothing leaves the subnet.

## Roadmap

**Done (0.1.0)**
- Protocol library with byte-exact tests against captured Galaxy frames
- Windows: paired devices, SDP/RFCOMM, BT audio connect/disconnect, activity detection
- Coordinator + signed multicast, agent loop, CLI, btsnoop decoder
- Hardware validation on Galaxy Buds3 Pro (see RESEARCH.md §2.5–2.6 and [TEST_PLAN.md](TEST_PLAN.md))
- Windows tray app + per-user installer

**Next: take the buds from a phone that is playing.** The buds keep the host they're
rendering, so the PC can't take over while the phone plays. A tiny phone companion
that pauses playback on request would close the gap.

**Phase 2: finish reverse engineering** (see RESEARCH.md §6)
- Capture a real phone↔tablet/Book switch on a Galaxy phone and decode it with `decode-capture`
- Decode `CMD_TERMINATE_PROFILE`, `CMD_SUBSCRIBE`, SBM, `CONNECTION_UPDATED`
- BLE advert decoder, so agents see "buds nearby / connected to X" without connecting
- If TERMINATE_PROFILE works, multipoint mode can evict the other host directly,
  even one without an agent (iPhone), instead of waiting for the firmware

**Phase 3: more hosts**
- Android agent (Kotlin): SMEP unlock + activity from `AudioPlaybackCallback`/`TelephonyCallback`
- macOS agent (Swift, IOBluetooth)
- LAN discovery via mDNS, and pairing hosts with a QR code instead of copying the key

**Phase 4: polish**
- Event-driven instead of polling (`IMMNotificationClient`, GSMTC events, BlueZ D-Bus signals)
- "Moved to <host>, move back?" notification
- Per-app rules (e.g. Teams/Zoom count as calls, ignore system sounds)
