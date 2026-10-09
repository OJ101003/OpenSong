# OpenSong

**One-click quick switch for Bluetooth earbuds on Windows, with Galaxy Buds multipoint support.**

OpenSong sits in your system tray. Click it, or press **Ctrl+Alt+B**, and your earbuds
move to your PC. Click again and they're released, so your phone can take them back.

With **Galaxy Buds2 or newer** it goes a step further. It registers your PC with the
buds the same way a Galaxy phone or tablet does, so the buds stay connected to the PC
*and* your phone at once, and the audio follows whichever device you play on.

> OpenSong is an independent project. It is not affiliated with, endorsed by or
> supported by Samsung. "Galaxy" and "Galaxy Buds" are trademarks of Samsung Electronics.

---

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Install on Windows](#install-on-windows)
- [First-time setup](#first-time-setup)
- [How to use it](#how-to-use-it)
- [Troubleshooting](#troubleshooting)
- [Uninstall](#uninstall)
- [Privacy](#privacy)
- [How it works](#how-it-works)
- [For developers](#for-developers)
- [License and credits](#license-and-credits)

## Features

- **One click or one hotkey** connects or releases your earbuds. Switching takes under a second.
- **Galaxy Buds multipoint**: keep the PC and your phone connected together, and the
  audio follows whichever one is playing.
- **Works with any Bluetooth earbuds or headphones** as a fast connect/release toggle.
- **Lightweight**: a single tray icon drawn by Windows itself, about 17 MB of RAM, and no
  background network traffic.
- **No admin rights needed**: installs for your Windows user only, starts with
  Windows, and uninstalls from Settings.

## Requirements

- Windows 10 or Windows 11, 64-bit, with current updates
- A Bluetooth adapter (built-in or USB)
- Earbuds or headphones **already paired with Windows**
- For multipoint: Galaxy Buds that have Samsung's Auto Switch service. That's the
  **Buds2, Buds2 Pro, Buds FE, Buds Core, Buds3, Buds3 Pro, Buds3 FE and Buds4** families.
  Tested so far on **Galaxy Buds3 Pro**; reports for other models are welcome. Older Galaxy
  Buds and other brands get the connect/release toggle.

## Install on Windows

1. Download **`OpenSong-Setup-<version>.exe`** from the [Releases](../../releases) page.
2. Run it. Windows SmartScreen may say *"Windows protected your PC"*, because the
   installer isn't code-signed yet. Click **More info**, then **Run anyway**.
3. Click **Yes** to install. No administrator prompt appears. OpenSong is installed to
   `%LOCALAPPDATA%\Programs\OpenSong`, gets a Start Menu shortcut, and starts automatically
   with Windows.
4. Look for the **earbud icon** in the system tray, near the clock. If you can't see it,
   click the **^** arrow; you can drag the icon onto the taskbar so it's always visible.

**Upgrading:** run the newer installer. It closes the running copy and replaces it,
and keeps your settings.

**Silent install** (for scripts): `OpenSong-Setup-<version>.exe /S`

## First-time setup

1. **Pair your earbuds with Windows** if you haven't yet: *Settings > Bluetooth & devices >
   Add device > Bluetooth*, with the earbuds in pairing mode (see your earbuds' manual
   for how to enter it).
2. **Connect them to the PC once.** OpenSong automatically picks the first earbuds that
   connect. To choose different ones, right-click the icon and pick them under
   **Earbuds**.
3. **Galaxy Buds users:** keep the buds paired with your phone too. OpenSong doesn't
   replace the Galaxy Wearable app on your phone.

## How to use it

### The basics

| Action | What happens |
|---|---|
| **Left-click** the tray icon | Earbuds not on this PC: **connect them here**. Already here: **release them** so another device can take them. |
| **Ctrl+Alt+B** (anywhere) | Same as left-click |
| **Right-click** the tray icon | Menu with status and options |
| Hover over the icon | Shows which earbuds, and whether they're connected here |

The icon is **blue** when the earbuds are connected to this PC and **grey** when they aren't.
A small notification confirms each switch.

### Moving your earbuds between PC and phone

**Phone → PC**
1. Pause what's playing on your phone.
2. Click the tray icon (or press Ctrl+Alt+B). The earbuds connect to the PC in about a second.

If "Keep both devices connected" is on and the PC is already connected, just press play on
the PC; the audio follows once the phone is paused.

**PC → phone**
1. Click the tray icon (or press Ctrl+Alt+B) to release the earbuds from the PC.
2. Your phone takes them, usually by itself within a few seconds. If it doesn't, connect
   from the phone: on a Galaxy phone, swipe down, tap **Media output**, and pick your
   Buds; on any phone, tap the earbuds in its Bluetooth settings.

### The right-click menu

| Item | What it does |
|---|---|
| *Earbuds name: status* | Shows whether they're connected here |
| **Bring earbuds here / Release to other device** | Same as left-click |
| **Earbuds** ▸ | Choose which paired earbuds OpenSong controls |
| **Keep both devices connected** | Galaxy Buds2 and newer only, on by default. See below. |
| **Hotkey Ctrl+Alt+B** | Turn the global hotkey on or off |
| **Notifications** | Turn the switch notifications on or off |
| **Start with Windows** | Start OpenSong when you sign in |
| **Open log folder** | Opens `%APPDATA%\OpenSong`, for troubleshooting |
| **Quit OpenSong** | Closes it until the next sign-in (or start it from the Start Menu) |

### "Keep both devices connected" (Galaxy Buds)

Galaxy Buds decide which devices may stay connected at the same time based on how each
device registered itself with them.

- **On (default):** the PC registers like a Galaxy tablet. The buds stay connected to
  both the PC and your phone. **Pause on one, play on the other, and the audio follows in
  a second or two.**
- **Off:** the PC registers the way Samsung's own Windows app does. Picking the buds on
  your phone always pulls them away from the PC, even while the PC is playing.

Either way, the earbuds stay with the device you're currently **hearing**. While your phone
is playing through them, the PC can't take them over; pause the phone first. This is
how the earbuds' firmware works, and no known command overrides it.

### Earbuds from other brands

OpenSong works as a connect/release toggle for any Bluetooth earbuds or headphones that
Windows can connect to. If your earbuds support standard multipoint, they may already
stay connected to two devices; OpenSong then simply brings audio to the PC on demand.

## Troubleshooting

| Problem | Try this |
|---|---|
| I can't see the icon | Click the **^** arrow next to the clock. Or start *OpenSong* from the Start Menu. |
| "Couldn't connect" | Take the earbuds out of the case and keep them near the PC. Check they appear under *Settings > Bluetooth & devices*. If they were last used with a phone that's still playing, pause it first. |
| The earbuds won't move to the PC | Your phone is probably still playing through them. Pause it, then click the icon again. |
| Ctrl+Alt+B does nothing | Another app has taken that shortcut. You'll see a notification at start-up if so. Use left-click, or turn the hotkey off. |
| Multipoint doesn't seem to work | Make sure "Keep both devices connected" is ticked. Put the buds in the case for a few seconds, take them out, and click the icon. The registration is lost every time the buds go back in the case, and OpenSong redoes it on the next connect. |
| Wrong earbuds are controlled | Right-click > **Earbuds** and pick the right ones. |
| Antivirus warns about the installer | The installer is built with PyInstaller and isn't code-signed, which some scanners flag. You can build it yourself from source (see below). |
| Start over with default settings | Quit OpenSong, delete `%APPDATA%\OpenSong\tray.json`, start it again. |

The log is at `%APPDATA%\OpenSong\opensong.log`. If you open an issue, attach it, after
checking it for anything you'd rather not share.

## Uninstall

*Settings > Apps > Installed apps > OpenSong > Uninstall.* This removes the app, the Start
Menu shortcut and autostart. Your settings in `%APPDATA%\OpenSong` are kept; delete that
folder too if you want them gone.

## Privacy

The OpenSong tray app makes **no network connections** and collects no data. It talks only
to your local Bluetooth earbuds and writes a small log on your PC. (The optional LAN agent
for developers, described below, uses your local network only, with signed messages.)

## How it works

- **Connect and release** use the same Bluetooth audio driver controls that Windows'
  own Settings app uses (`KSPROPERTY_ONESHOT_RECONNECT/DISCONNECT`).
- **Galaxy Buds multipoint:** Galaxy Buds expose a hidden Bluetooth service ("SMEP")
  that Samsung devices use for Auto Switch. Each host writes an "Auto Switch version"
  (`asVer`) for itself. When two devices are connected and one has `asVer` below 2, the
  buds keep only the device being heard. OpenSong writes `asVer 2` for the PC after every
  connect, which is the same message a Galaxy phone sends.

The full reverse-engineering notes are in **[docs/RESEARCH.md](docs/RESEARCH.md)**: frame
format, the SMEP property protocol, the peer table and the asVer rules, observed on real
Buds3 Pro hardware.

## For developers

### Build from source

```powershell
git clone https://github.com/<your-username>/OpenSong.git
cd OpenSong
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"

pytest                            # run the tests
python -m opensong.tray           # run the tray app from source
python packaging\build.py         # build dist\OpenSong-Setup-<version>.exe
```

Pushing a tag such as `v0.1.0` makes GitHub Actions run the tests, build the installer
and attach it to the release.

### Command-line tools

The `opensong` command is for exploring and reverse-engineering the protocol.

```powershell
opensong devices                          # paired Bluetooth devices
opensong audio list                       # Bluetooth audio endpoints and their state
opensong audio connect "Galaxy Buds"      # connect (name or address)
opensong audio disconnect "Galaxy Buds"   # release
opensong services AA:BB:CC:DD:EE:FF       # RFCOMM services and channels
opensong status AA:BB:CC:DD:EE:FF         # read-only: battery, firmware, hosts, Auto Switch peers
opensong unlock AA:BB:CC:DD:EE:FF         # write asVer 2 for this PC (Galaxy Buds)
opensong monitor AA:BB:CC:DD:EE:FF --smep # live decoded frames from the buds
opensong decode-capture btsnoop_hci.log   # decode an Android Bluetooth HCI log
```

There's also an experimental **LAN agent** (`opensong init`, `opensong agent`). It lets
several computers negotiate who gets the earbuds; see
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Project layout

```
src/opensong/
  protocol/     Galaxy Buds frame codec, SMEP properties, MDE (Auto Switch) messages
  bt/           paired devices, SDP lookup, RFCOMM links (Windows WinRT, Linux BlueZ)
  audio/        connect/release Bluetooth audio (Windows Core Audio + KS, BlueZ)
  activity/     is this PC playing media or in a call?
  tray/         the Windows tray app (Win32 via ctypes)
  agent/        experimental LAN hand-off agent
  galaxy.py     high-level Galaxy Buds operations
  winsetup.py   per-user install, uninstall, autostart
  capture.py    btsnoop HCI log decoder
  cli.py        the `opensong` command
packaging/      PyInstaller entry points and the installer build script
tests/          unit tests (real captured bytes, address placeholders)
docs/           RESEARCH.md, ARCHITECTURE.md, TEST_PLAN.md
```

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

## License and credits

MIT. See [LICENSE](LICENSE).

The Galaxy Buds protocol basics (frame format, message IDs, the SMEP channel and the
MDE_VERSION message) were first documented by the
[GalaxyBudsClient](https://github.com/timschneeb/GalaxyBudsClient) project (GPL-3.0).
OpenSong reimplements those protocol facts independently and contains none of its code.
The Bluetooth audio connect technique follows the approach of
[ToothTray](https://github.com/m2jean/ToothTray).
