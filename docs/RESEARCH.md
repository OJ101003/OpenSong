# How Galaxy Buds Auto Switch works, and how to open it up

Research notes for OpenSong, October 2026. Each claim is marked with how sure
we are:

- **[confirmed]**: reproduced byte-for-byte in this repo's tests, or verified on hardware by the
  GalaxyBudsClient (GBC) maintainers, with the code citing the captured frames.
- **[observed]**: seen on real devices, but not yet fully explained.
- **[hypothesis]**: inferred from names and structure. Needs a capture to confirm.

## 1. The short version

Samsung's "Auto Switch" is not a Bluetooth standard feature, and it is not
really "the buds switching". It has three layers:

| Layer | What it does | Who implements it |
|---|---|---|
| **Earbud firmware** | Remembers several bonded hosts and keeps a RAM record per connected peer. It only lets a *second* audio link coexist if that peer said it is Auto Switch capable. | Buds firmware |
| **Peer handshake** | Each Galaxy host writes an `MDE_VERSION` record (Auto Switch version `asVer` + Samsung account hash) over a hidden RFCOMM service called **SMEP**. | Galaxy Wearable / Buds Manager on phones, the Galaxy Buds app + Samsung Continuity Service on Galaxy Books |
| **Coordination** | Decides *which* host gets the audio (call beats media, an idle host gives way), then tells the losing host to let go and show a "Move back" notification. | Samsung hosts, using the Samsung account cloud and BLE |

The firmware gate is the only part that locks out non-Samsung hosts, and
**it can be opened from any host that can open an RFCOMM socket**. Everything
above the gate is host software that we can rewrite. That is the basis of
OpenSong.

## 2. The transport: two RFCOMM services

Galaxy Buds expose A2DP/AVRCP/HFP (and LE Audio on newer models) for audio, plus
vendor RFCOMM services for control **[confirmed]**:

| Service UUID | Name | Framing | Used for |
|---|---|---|---|
| `2e73a4ad-332d-41fc-90e2-16bef06523f2` | Manager SPP (Buds Live and newer) | `FD … DD` | Everything the Wearable app shows: battery, ANC, EQ, touch, firmware |
| `00001102-0000-1000-8000-00805f9b34fd` | Manager SPP, legacy (Buds 2019 `FE…EE`, Buds+ `FD…DD`) | | |
| `f8620674-a1ed-41ab-a8b9-de9ad655729d` | **SMEP** (Buds2 and newer) | `FC … CC` | Auto Switch / MDE, property-based state, LE Audio re-pair, renaming |

The RFCOMM channel number is not fixed. Look it up through SDP: OpenSong
parses the raw `ProtocolDescriptorList` (attribute `0x0004`) in `sdp.py`.

### 2.1 Frame format [confirmed]

```
SOM | header u16 LE | msg_id u8 | payload … | crc16 u16 LE | EOM

header: bits 0-9    size of (msg_id + payload + crc)
        bit 12      request/response flag
        bit 13      fragment (large transfers: FOTA, dumps)
        bits 14-15  rolling 2-bit sequence number (frames from the buds; see §2.5)
crc:    CRC-16/XMODEM (poly 0x1021, init 0) over msg_id + payload
```

### 2.2 SMEP: property protocol [confirmed]

Every SMEP frame uses `msg_id = 0x01`. The real opcode is `payload[0]`:

| Opcode | Meaning | Body |
|---|---|---|
| `0x43` | WRITE_PROPERTY | `key u16 LE, len u8, value` |
| `0x44` | READ_PROPERTY | request: `key u16 LE`. Reply, same opcode: a single key returns one `key, len, value` record; a group key (`0xNN00`) returns the bare group key followed by every record in the group |
| `0x45` | NOTIFY_PROPERTY | one or more `key, len, value` records |

Property keys are grouped by their high byte (names from GBC, which took them from
Samsung's app):

- `0x01xx` **features**: `FEATURE_AUTO_SWITCH 0x010E`, `FEATURE_SEAMLESS_EARBUD_CONNECTION 0x0108`, `FEATURE_LE_AUDIO 0x011C`…
- `0x02xx` **state**: `STATE_SINK_CONDITION 0x021B`, `STATE_SBM_SINK_PREFERENCE 0x021A`, `STATE_CONN_COUNT 0x021F`, `STATE_NUM_OF_BONDED_DEVICES 0x0224`, `STATE_DEVICE_GROUP_ID 0x0219`…
- `0x03xx` **commands**: `CMD_SUBSCRIBE 0x0301`, `CMD_TERMINATE_PROFILE 0x0302`, `CMD_SUPPORT_SBM 0x0303`, `0x0304` (see below)…
- `0x04xx` **descriptions**: `DESCRIPTION_EIR_MANU_DATA 0x0401` (the BLE/EIR advertising payload)
- `0x05xx` **reports** from the buds

### 2.3 The Auto Switch gate: `MDE_VERSION` [confirmed]

This is the frame a Galaxy phone sends. It was captured and replayed on
hardware by GBC, and `tests/test_protocol.py` checks that OpenSong produces exactly the same bytes:

```
FC 0B 00 | 01 | 43 | 04 03 | 04 | 00 00 0B 02 | 1E AF | CC
SOM size   env  WRITE key=0x0304 len  value         crc   EOM
                                     `- 00 00 | opcode 0x0B (MDE_VERSION) | asVer=2
```

What the GBC maintainers found on hardware (summarised from
`GalaxyBudsClient/Platform/MultipointPatcher.cs`):

1. The buds keep a record for each connected peer. One field, `asVer`, can only be
   written by MDE_VERSION (opcode `0x0B`).
2. When a **second audio connection** comes up and the peer's `asVer` is not 2 or 3,
   the firmware force-releases a link with reason **`0xA9`**. That is why
   connecting a PC normally kicks the phone off.
3. After writing `asVer=2` from the PC, both links stay up. The account hash that
   rides in the longer form of the same message **is not checked** for this: a
   wrong hash and a zeroed hash both work, but `asVer=0` drops the phone at once.
4. The records live in **RAM**. Booting clears them. An ordinary disconnect keeps
   them, but putting the buds back in the case wipes them. So the write has to be
   repeated on every power session. OpenSong's agent re-runs it on every connect.
5. The buds answer the write with a burst of NOTIFY frames on key `0x0502`
   (`02 05 4C 0B …`), with `asVer` at value offset 3. The last frame holds the new value.

**[hypothesis]** GBC names key `0x0304` `CMD_RELAY_CALL_STATE` and `0x0502`
`REPLY_RELAY_CALL_ANSWER`. The MDE traffic lives on these keys, so either
those names are off by one, or call relay and MDE share a generic
"command blob / report blob" pair. OpenSong calls them `CMD_MDE` and
`REPORT_MDE`.

### 2.4 Other switching-related messages

| Message | Channel | Notes | Status |
|---|---|---|---|
| `MULTIPOINT_INFO` (118) | manager | revision, multipoint supported, one/several devices, audio focus fg/bg, streaming mask (A2DP / HFP / CIS music / BIS / CIS call) | confirmed decoder in GBC |
| `SET_SEAMLESS_CONNECTION` (175) | manager | "Seamless earbud connection" toggle; the payload is the inverse flag | confirmed |
| `AUTO_SWITCH_AUDIO_OUTPUT` (115) | manager | Buds3+: switch audio output by wearing state; reported in extended status byte 25 | confirmed |
| `CONNECTION_UPDATED` (98), `PROFILE_CONTROL` (113) | manager | profile connect/disconnect events and control | IDs known, payload **unknown** |
| `UNK_DUMP_BONDED_DEVICES` (212) → `UNK_BONDED_DEVICES` (214) | manager | ASCII dump of the bonded-host table | observed |
| `UNKNOWN_39` | manager | "Buds+: disconnects device" | observed |
| `CMD_TERMINATE_PROFILE` (`0x0302`) | SMEP | **[hypothesis]** how the winning host asks the buds to drop the other host's profile | unknown payload |
| `CMD_SUBSCRIBE` (`0x0301`) | SMEP | **[hypothesis]** subscribe to state NOTIFYs | unknown payload |
| `STATE_SINK_CONDITION`, `STATE_SBM_SINK_PREFERENCE`, `CMD_SUPPORT_SBM` | SMEP | **[hypothesis]** "SBM" = Samsung's sink-selection logic (which host should own the sink) | unknown |

GBC's enum also lists app-internal keys that never reach the buds, for example
`CUSTOM_DISC_FOR_AUTO_SWITCH`. This shows that the *disconnect* half of Auto Switch is
decided and run on the host side.

### 2.5 Observed on a Galaxy Buds3 Pro (2026-10-08) [observed]

Buds3 Pro `SM-R630`, firmware `R630XXU0AZG2`, connected to a Windows 11 PC running
Samsung's Galaxy Buds app and to a Galaxy S23+ (address suffixes below are placeholders). The decoded dumps are in
`opensong status`; the raw bytes are in `tests/test_protocol.py`.

- **SDP**: manager SPP on ch 27, SMEP on ch 29. There are also seven more vendor RFCOMM services
  (`f8d1fbe4-…`, `81c2e72a-…`, `b4a9d6a0-…`, `a23d00bc-…`, `e7ab2241-…`,
  `d908aab5-…`) plus standard SPP and HFP. Their purpose is unknown.
- **The manager channel is exclusive.** While Samsung's `BudsManager.exe` holds it, a
  second RFCOMM connect from the same PC fails with WSAEADDRINUSE (10048).
  **SMEP is not held** by Samsung's Windows app and is always available.
- **Header bits 14-15 are a sequence counter.** Frames from the buds cycle 00 → 01
  → 10 → 11 → 00 (`FC 08 10…`, `FC 08 50…`, `FC 94 90…`, `FC 0A D1…`). Samsung's
  own log shows the same thing on the manager channel. Hosts send 00 and the buds don't object.
- **Group reads work**: `READ 0x0100` returns 34 feature records and `READ 0x0200` 37 state
  records, including `FEATURE_AUTO_SWITCH=1`, `FEATURE_LE_AUDIO=1`, `FEATURE_AURACAST=1`,
  `STATE_CONN_COUNT=2`, `STATE_NUM_OF_BONDED_DEVICES=7`, both earbud addresses, serials,
  firmware and names. Features `0x011E`, `0x0120` and `0x0121` exist but have no name. Single-key reads of
  features and states get **no reply**. Only groups and `0x0401` answer.
- **`DESCRIPTION_EIR_MANU_DATA (0x0401)`** = `2E FF 75 00 02 09 01 00 00 00 15 03 … 03 01 54 01 "[Headphone] "`:
  a ready-made advertising structure (len `0x2E`, type `0xFF` manufacturer data, company `0x0075`).
  `54 01` is the device id (Buds3 Pro silver = 0x0154 = 340), the same as `STATE_DEVICE_ID_L/R`.
- **The MDE report is a peer table.** After writing `asVer=2` the buds pushed one
  `REPORT_MDE` (76 bytes):

  ```
  header  0b | 00 80 | 02 | 01 00 00 00 | 01 | 1e 00
          op   ? evt  asVer  ?             ?    record size (30)
  peer    ff ff ff ff | aa 01 | 01 | 02 | 41 | 00 15 00 … 04 …        <- the PC (…AA:01)
  peer    ff ff ff ff | bb 02 | 02 | 02 | 40 | 00 … f0 b4 00 1e 1b …  <- the phone (…BB:02)
          hash?         addr    slot asVer flags
  tail    00 3a ef c7 6a
  ```

  Both hosts have asVer 2, and both "hash" fields are `ff ff ff ff`, which fits GBC's finding that the
  account hash isn't enforced. Bit 0 of `flags` is the only difference: it marks either the
  host that wrote, or the audio owner.
- **Reports can't be requested.** A 60 s passive capture with no writes saw none.
  But some reports turned up unsolicited after our write, with different event bytes
  (byte 2 = `0x81/0x85/0x87`, byte 7 = `0x00/0x01/0x80`). **[hypothesis]** The buds send
  every SMEP listener a report whenever *any* host writes MDE_VERSION, and the phone
  re-announced itself after our write changed the table.
- **`MULTIPOINT_INFO`** from these buds is 8 bytes (`01 01 00 00 00 01 00 00`), not 5:
  multipoint supported, several hosts, foreground focus, nothing streaming, and 3 unknown bytes.

### 2.6 How the buds pick a host: the asVer rule (tested 2026-10-08) [observed]

Tests on the Buds3 Pro with this PC and a Galaxy S23+:

| Setup | What happened |
|---|---|
| Both hosts asVer >= 2 (2 or 3) | Both stay connected (multipoint). Audio follows whoever plays once the other pauses. A host that starts playing while the other is still audible is **not** heard. |
| PC set to asVer 0 while the phone was audible | Buds dropped the **PC** at once (audio + SMEP) |
| PC set to asVer 1 while the PC was audible | Buds dropped the **phone's** audio profiles (mask 0x15 -> 0x00); the phone kept a background link |
| PC set to asVer 1 while both played but the phone was audible | Buds dropped the **PC** |
| PC at asVer 1 (what Samsung's Windows app writes), phone picks the buds in Media output | Phone connects and the PC is dropped within ~0.5 s. When the phone later releases, the PC is reconnected in ~10 s |

**Rule:** when two hosts hold audio links and one of them has asVer < 2, the buds
keep the host they are currently rendering and release the other. asVer 3 behaves
like 2 (no preemption). Samsung registers PCs as asVer 1 and phones as asVer 2, which
gives "phone can always take the buds from the PC". **No known message lets a host
take the buds from a host that is being heard.** The `00 00` prefix of the MDE write
is not a target index: `01 00 0B 01` still changed the sender's own record.

Peer record fields, refined:

```
0-3   ff ff ff ff   account hash? (always unset)
4-5   address suffix
6     slot
7     asVer
8     flags: bit 0 set on the host that has (had) audio focus
9     ?
10    profile mask: 0x15 audio connected (A2DP+HFP+...), 0x10 PC after audio release, 0x00 link only
14    1 while streaming (phone record)
```

Report header: `0B | subject index | event | subject asVer | subject slot | 2 bytes from
subject record | stream state (0x80 starting, 0x01 playing, 0x00 stopped) | ? | record size`.
Events seen: 0x80 (MDE write), 0x81 (stream state), 0x83, 0x85, 0x87 (stream starting),
0x88 (audio reconnected).

## 3. The host side (what Samsung keeps closed)

- **Requirements** (Samsung support pages): every host signed into the same Samsung
  account, Bluetooth on, the buds paired with each host at least once, Auto
  Switch enabled on each host. On Galaxy Books you also need Wi-Fi and the
  "Galaxy Buds" Microsoft Store app running in the background. Laptop support
  came in 2024 (Buds2 Pro update, Galaxy Book4 first). Buds won't switch away
  from a host that is playing media. On TVs (2022+) Buds3 only switch for calls.
- **Each host bonds on its own, probably.** Samsung's requirement is that the buds were "paired
  at least once" with each host, so the switch is "host B connects to buds it already
  knows, host A gets released". No cloud key sync is *needed*, which is why the
  approach works for us too. However, Samsung's Windows stack does include a
  `SamsungCloudBluetoothSync` package, so Samsung may also sync pairings
  through the account. That needs checking.
- **Samsung's Windows host stack** (seen on this PC): `GalaxyBuds` 6.9.8.0
  (`BudsManager.exe` + a 44 MB `BudsManager.dll`, a **.NET Native** UWP build, so
  strings and metadata only, no IL), `SamsungContinuityService` 4.6 (MCFCore; its
  logs never mention earbuds), `SamsungCloudBluetoothSync` 1.0.49, `SamsungAccount`,
  `MultiControl`.
  - The Buds app's `QuickControls` component **logs every frame it sends and
    receives in hex** to `%LOCALAPPDATA%\Packages\SAMSUNGELECTRONICSCO.LTD.GalaxyBuds_…\LocalState\Logs\QCLog*.log`
    (`[Tx]` / `[Rx]` lines). It only ever *sends* one frame: an ack of
    EXTENDED_STATUS_UPDATED (`FD 04 10 61 00 1B 38 DD`), which OpenSong reproduces
    byte for byte. No MANAGER_INFO and no MDE writes are logged, so the Auto Switch
    logic lives in a part of the stack that doesn't log frames.
  - Log class names map the app: `QuickControls.Connection.Communication.BudsCommunicationManager`,
    `PairedDeviceConnectionStatusWatcher`, `LEDeviceConnectionStatusWatcher`,
    `BudsManager.ManagerServices.Connection.GBConnectionHelper`.
- **[hypothesis] BLE/EIR advertising** with Samsung's company ID `0x0075` lets
  nearby same-account hosts see the buds, and see who they are connected to,
  without connecting. The buds expose this payload as SMEP `DESCRIPTION_EIR_MANU_DATA (0x0401)`.
  The same channel drives the phone pop-up and SmartThings Find.
- **[observed]** A Galaxy S23+'s SDP record lists Samsung-specific RFCOMM services
  `3a622e58-c035-4a26-928c-5601dde7c657`, `111fab8f-00a2-4935-b6b4-aca388cdd473`,
  `a82efa21-ae5c-3dde-9bbc-f16da7b16c5a` and `931c7e8a-540f-4686-b798-e8df0a2ad9f7`.
  These are phone-side services: candidates for Samsung's host-to-host
  continuity channel. They are worth probing during the capture work.

## 4. Can it work with "any device"?

| Host | Open the firmware gate (multipoint) | Control its own audio link | Verdict |
|---|---|---|---|
| **Windows** | Yes: Winsock RFCOMM to the SMEP channel | Yes: `KSPROPERTY_ONESHOT_RECONNECT/DISCONNECT` on the BT audio driver's KS filter (works in this repo) | **Full support** |
| **Linux** | Yes: BlueZ RFCOMM socket | Yes: BlueZ `Connect/Disconnect` | Full support |
| **macOS** | Yes: IOBluetooth RFCOMM | Yes: `IOBluetoothDevice openConnection/closeConnection` | Feasible (agent not written yet) |
| **Android (non-Samsung)** | Yes: `createRfcommSocketToServiceRecord(SMEP_UUID)` from a normal app | Limited: A2DP connect/disconnect are system APIs. In multipoint mode you don't need them. | Feasible as an app |
| **Galaxy phone/tablet** | Native: it writes asVer itself | Native | Works today, coexists with OpenSong hosts |
| **iPhone/iPad** | **No**: iOS blocks RFCOMM to non-MFi accessories | No | Can't join the gate. It can still *lose* the buds to an OpenSong host (the firmware force-release acts as a hand-off), but it can't pull them back automatically. |
| **Any other earbuds** (e.g. CMF Buds 2a) | n/a | Same as above | OpenSong's **hand-off mode** works with any headset, as long as every host runs an agent |

## 5. Ways to build it

1. **Firmware multipoint (Galaxy Buds2 and newer)**. Every OpenSong host writes
   `asVer=2` after connecting. The buds then hold two links at once and route
   audio by their own focus rules, as a Galaxy phone + tablet pair does.
   The least code and the most "native" result. Limit: two hosts at once.
2. **Host-orchestrated hand-off (any earbuds)**. Agents on each host agree over
   the LAN who should have the buds. The loser disconnects and the winner connects.
   This rebuilds Samsung's account-based coordination without Samsung. Switching
   takes about 2–4 s (a Bluetooth reconnect), compared with near-instant in mode 1.
3. **Hybrid (what OpenSong implements)**. Pick a mode per device. Galaxy devices can use
   multipoint with hand-off policy on top. Everything else uses hand-off.

Rejected options:

- **Syncing link keys between hosts so they impersonate one host**: fragile, needs
  admin/root on every OS, and breaks with LE Audio and with the Bluetooth address checks.
- **A custom firmware patch to the buds**: possible in principle (GBC ships
  firmware tooling and ImHex patterns). But it risks bricking the buds, has to be redone
  on every update, and isn't needed, because the gate opens from the host side.
- **Joining Samsung's cloud**: needs a Samsung account protocol that is undocumented
  and authenticated, would break the terms of service, and isn't needed.

## 6. Open questions and how to answer them

Ordered by value. A Galaxy phone is the best capture tool.

1. **Capture a real Auto Switch.** On a Galaxy phone: Developer options → *Enable
   Bluetooth HCI snoop log*, toggle Bluetooth, trigger switches between the phone
   and a second Galaxy device (or a Galaxy Book), then
   `adb bugreport` → `FS/data/misc/bluetooth/logs/btsnoop_hci.log`. Open it in Wireshark,
   or run `opensong decode-capture btsnoop_hci.log`, which pulls every
   manager and SMEP frame out of the log. Expected: the long MDE_VERSION with the account hash, `CMD_SUBSCRIBE`,
   and the `CMD_TERMINATE_PROFILE` / SBM exchange at the moment of switching.
2. **Map the 0x03xx commands.** With the buds on the PC, `opensong smep-read`
   every `0x02xx` state key and watch `opensong monitor --smep` while a Galaxy
   phone connects and disconnects.
3. **Decode the BLE advert.** Scan the buds in the case, connected to the phone, and
   connected to the PC (nRF Connect, or `bleak` on Windows). Diff the `0x0075`
   payloads and compare them with SMEP `0x0401`.
4. **Record a switch while listening on SMEP.** SMEP is free even while Samsung's app
   runs, so `opensong monitor <buds> --smep --raw` on this PC can watch the
   MDE reports (and any TERMINATE/SBM traffic) live while you start audio on the phone
   and then on the PC.
5. **Decompile the host apps** for names and state machines:
   `com.samsung.accessory.*mgr` (the per-model Buds plugin APKs) and the Galaxy
   Wearable app with jadx. Grep for `f8620674`, `MDE`, `asVer`, `AUTO_SWITCH`,
   `SBM`. Samsung's Windows "Galaxy Buds" app is .NET Native, so use string and
   metadata extraction rather than ILSpy.
6. **Check what `asVer=3` means** and whether a non-Samsung phone with
   `asVer=0` survives when the *other* host has `asVer=2`. This decides how
   well iPhones coexist.

## 7. Legal notes

Reverse engineering for interoperability is generally protected (EU Software
Directive Art. 6, US DMCA §1201(f)), but stay on your own hardware. Don't
redistribute Samsung firmware or decompiled code. GalaxyBudsClient is
GPL-3.0. OpenSong reimplements only the protocol *facts* (IDs, UUIDs, byte
layouts) and does not copy its code.

## Sources

- GalaxyBudsClient source, commit `754b6fd` (Oct 2026): `MultipointPatcher.cs`,
  `SppAlternativeMessage.cs`, `SppMessage.cs`, `SppMessageEnums.cs`, `Constants.cs`,
  `MultipointInfoDecoder.cs`, `Galaxy Buds Plus RFComm Protocol Notes.md`.
  https://github.com/timschneeb/GalaxyBudsClient
- Gadgetbridge Galaxy Buds protocol notes: https://gadgetbridge.org/internals/specifics/galaxy-buds-protocol/
- Samsung: Use Auto switch with your Galaxy buds: https://www.samsung.com/us/support/answer/ANS10002627/
- Samsung Buds FE spec sheet (Galaxy Book requirements): https://image-us.samsung.com/SamsungUS/home/my-assets/010924/B2B_BudsFE_SpecSheet.pdf
- Buds2 Pro Auto Switch for laptops (2024): https://www.sammobile.com/news/galaxy-buds-2-pro-auto-switch-galaxy-book-laptops/
- Buds3 Auto Switch limited to calls on TVs: https://www.samsung.com/ae/support/mobile-devices/galaxy-buds-auto-switch-limited-to-call-scenarios-with-tv
- Microsoft: HFP device connection / KSPROPERTY_ONESHOT_*: https://learn.microsoft.com/en-us/windows-hardware/drivers/audio/hfp-device-connection
- ToothTray (Windows BT audio connect via Core Audio): https://github.com/m2jean/ToothTray
