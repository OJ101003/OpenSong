"""OpenSong tray app: quick switch for Bluetooth earbuds.

* Left-click the tray icon (or press Ctrl+Alt+B): bring the earbuds to this
  PC, or release them so another device can take them.
* Right-click: choose earbuds and options.
* Galaxy Buds (Buds2 and newer): with "Keep both devices connected" on, the PC
  registers itself as an Auto Switch peer (asVer 2) after every connect, so the
  buds stay connected to both the PC and the phone and the audio follows
  whichever one plays. With it off, the PC registers as asVer 1 (Samsung's
  default for PCs), so the phone can take the buds whenever you pick them there.

The UI thread only draws; all Bluetooth work happens on a worker thread.
"""

from __future__ import annotations

import logging
import queue
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import __version__
from .settings import Settings, app_dir
from . import win32

log = logging.getLogger("opensong.tray")

HOTKEY_MODS = win32.MOD_CONTROL | win32.MOD_ALT
HOTKEY_VK = ord("B")
HOTKEY_LABEL = "Ctrl+Alt+B"
POLL_SECONDS = 1.5
CONNECT_TIMEOUT = 10.0
# Samsung's own Windows app may re-register the PC after a connect, so the
# multipoint registration is written twice.
UNLOCK_DELAYS = (3.0, 15.0)

_NAME = re.compile(r"^[^(]*\((.*)\)\s*$")


def clean_name(endpoint_name: str) -> str:
    """'Headphones (Galaxy Buds3 Pro)' -> 'Galaxy Buds3 Pro'."""
    m = _NAME.match(endpoint_name)
    return m.group(1).strip() if m else endpoint_name.strip()


@dataclass
class Device:
    address: str
    name: str
    connected: bool


@dataclass
class State:
    devices: list[Device] = field(default_factory=list)
    connected: bool | None = None
    busy: str | None = None
    galaxy: bool | None = None

    def current(self, address: str | None) -> Device | None:
        return next((d for d in self.devices if d.address == address), None)


class Worker(threading.Thread):
    """Owns every Bluetooth call. Talks to the UI through ``notify``."""

    def __init__(self, settings: Settings, notify, balloon):
        super().__init__(daemon=True, name="opensong-worker")
        self.settings = settings
        self.notify = notify          # () -> None, schedules a UI refresh
        self.balloon = balloon        # (title, text) -> None
        self.state = State()
        self.commands: queue.Queue = queue.Queue()
        self._unlock_at: list[tuple[float, int]] = []
        self._unlock_lock = threading.Lock()
        self._stop = threading.Event()
        self._last_snapshot = None

    # Public, thread-safe

    def submit(self, command: str, arg=None) -> None:
        self.commands.put((command, arg))

    def stop(self) -> None:
        self._stop.set()
        self.commands.put(("noop", None))

    # Loop

    def run(self) -> None:
        from ..audio import windows as audio

        self.audio = audio
        while not self._stop.is_set():
            try:
                command, arg = self.commands.get(timeout=POLL_SECONDS)
            except queue.Empty:
                command, arg = "poll", None
            try:
                self._handle(command, arg)
                self._poll()
                self._run_due_unlocks()
            except Exception:
                log.exception("worker error on %s", command)

    def _handle(self, command: str, arg) -> None:
        if command == "toggle":
            if self.state.connected:
                self._release()
            else:
                self._connect()
        elif command == "connect":
            self._connect()
        elif command == "release":
            self._release()
        elif command == "select":
            self.settings.device = arg
            self.settings.save()
            self.state.connected = None
            self.state.galaxy = None
        elif command == "multipoint":
            self.settings.multipoint = bool(arg)
            self.settings.save()
            if self.state.connected:
                self._schedule_unlock((0.0,))

    # Polling

    def _poll(self) -> None:
        endpoints = [e for e in self.audio.bluetooth_endpoints() if e.flow == "render" and e.address]
        devices = {}
        for e in endpoints:
            dev = devices.setdefault(e.address, Device(e.address, clean_name(e.name), False))
            dev.connected = dev.connected or e.active
        self.state.devices = sorted(devices.values(), key=lambda d: d.name.lower())

        if self.settings.device is None:
            # Nothing chosen yet: adopt whichever earbuds connect to this PC.
            live = [d for d in self.state.devices if d.connected]
            if live:
                self.settings.device = live[0].address
                self.settings.save()
                log.info("selected %s (%s)", live[0].name, live[0].address)

        current = self.state.current(self.settings.device)
        connected = current.connected if current else None
        if connected != self.state.connected:
            previous, self.state.connected = self.state.connected, connected
            log.info("%s: %s", self.settings.device, "connected" if connected else "not connected")
            if connected and previous is not None:
                self._schedule_unlock(UNLOCK_DELAYS)
            elif connected and previous is None:
                # App start with the buds already connected: register once.
                self._schedule_unlock((0.0,))
        snapshot = (tuple((d.address, d.name, d.connected) for d in self.state.devices),
                    self.state.connected, self.settings.device)
        if snapshot != self._last_snapshot:
            self._last_snapshot = snapshot
            self.notify()

    # Actions

    def _set_busy(self, text: str | None) -> None:
        self.state.busy = text
        self.notify()

    def _device_name(self) -> str:
        d = self.state.current(self.settings.device)
        return d.name if d else "Earbuds"

    def _connect(self) -> None:
        if not self.settings.device:
            self.balloon("No earbuds selected", "Pair your earbuds with Windows first, then pick them in the menu.")
            return
        name = self._device_name()
        self._set_busy("Connecting…")
        try:
            self.audio.connect(self.settings.device)
            if self.audio.wait_connected(self.settings.device, True, CONNECT_TIMEOUT):
                if self.settings.notifications:
                    self.balloon(name, "Connected to this PC.")
            else:
                self.balloon(name, "Couldn't connect. Are the earbuds out of the case and nearby?")
        except Exception as e:
            log.exception("connect failed")
            self.balloon(name, f"Couldn't connect: {e}")
        finally:
            self._set_busy(None)

    def _release(self) -> None:
        name = self._device_name()
        self._set_busy("Releasing…")
        try:
            self.audio.disconnect(self.settings.device)
            self.audio.wait_connected(self.settings.device, False, 5.0)
            if self.settings.notifications:
                self.balloon(name, "Released. Your other device can take them now.")
        except Exception as e:
            log.exception("release failed")
            self.balloon(name, f"Couldn't release: {e}")
        finally:
            self._set_busy(None)

    # Galaxy multipoint registration

    def _schedule_unlock(self, delays) -> None:
        now = time.monotonic()
        as_ver = 2 if self.settings.multipoint else 1
        self._unlock_at = [(now + d, as_ver) for d in delays]

    def _run_due_unlocks(self) -> None:
        now = time.monotonic()
        due = [x for x in self._unlock_at if x[0] <= now]
        if not due:
            return
        self._unlock_at = [x for x in self._unlock_at if x[0] > now]
        as_ver = due[-1][1]
        address = self.settings.device
        if not address or not self.state.connected:
            return
        threading.Thread(target=self._unlock, args=(address, as_ver), daemon=True).start()

    def _is_galaxy(self, address: str) -> bool:
        """Does the device expose the SMEP service?

        Only a positive answer is saved. An empty SDP answer can just mean the
        buds were still bringing up their profiles, so a negative one is
        re-checked on the next connect instead of disabling multipoint for good.
        """
        if self.settings.galaxy.get(address):
            return True
        from ..bt import resolver
        from ..protocol.ids import Uuids

        try:
            found = resolver().rfcomm_channel(address, Uuids.SMEP) is not None
        except Exception as e:
            log.info("SMEP probe failed for %s: %s", address, e)
            return False
        if found:
            self.settings.galaxy[address] = True
            self.settings.save()
        log.info("%s %s the Galaxy SMEP service", address, "exposes" if found else "did not expose")
        return found

    def _unlock(self, address: str, as_ver: int) -> None:
        if not self._unlock_lock.acquire(blocking=False):
            return
        try:
            if not self._is_galaxy(address):
                self.state.galaxy = False
                return
            self.state.galaxy = True
            from ..galaxy import unlock_multipoint

            result = unlock_multipoint(address, as_ver=as_ver, listen=2.0)
            log.info("registered %s as asVer %s (buds report %s)", address, as_ver, result.reported_as_ver)
        except Exception as e:
            log.warning("asVer %s registration on %s failed: %s", as_ver, address, e)
        finally:
            self._unlock_lock.release()
            self.notify()


class TrayApp:
    def __init__(self):
        self.settings = Settings.load()
        self.icons_dir = app_dir() / "icons"
        from .icon import write_icons

        paths = write_icons(self.icons_dir)
        self.window = win32.TrayWindow(_window_class())
        self.icon_connected = win32.load_icon(str(paths["connected"]), 16)
        self.icon_idle = win32.load_icon(str(paths["idle"]), 16)
        self.worker = Worker(self.settings, self.window.wake, self._balloon_from_worker)
        self._pending_balloon: list[tuple[str, str]] = []
        self._balloon_lock = threading.Lock()

        self.window.on_click = lambda: self.worker.submit("toggle")
        self.window.on_hotkey = lambda: self.worker.submit("toggle")
        self.window.on_wake = self.refresh
        self.window.build_menu = self.menu

    # UI thread

    def _balloon_from_worker(self, title: str, text: str) -> None:
        with self._balloon_lock:
            self._pending_balloon.append((title, text))
        self.window.wake()

    def tooltip(self) -> str:
        st = self.worker.state
        dev = st.current(self.settings.device)
        if dev is None:
            if self.settings.device is None and st.devices:
                return "OpenSong: connect your earbuds once, or pick them from the menu"
            return "OpenSong: no paired Bluetooth earbuds found"
        if st.busy:
            return f"OpenSong: {dev.name}: {st.busy}"
        where = "connected here" if st.connected else "not connected here"
        action = "release" if st.connected else "connect"
        return f"OpenSong: {dev.name} {where}\nClick or {HOTKEY_LABEL} to {action}"

    def refresh(self) -> None:
        icon = self.icon_connected if self.worker.state.connected else self.icon_idle
        self.window.update(icon=icon, tip=self.tooltip())
        with self._balloon_lock:
            pending, self._pending_balloon = self._pending_balloon, []
        for title, text in pending:
            self.window.balloon(title, text)

    def menu(self) -> list[win32.MenuItem]:
        from .. import winsetup

        st = self.worker.state
        dev = st.current(self.settings.device)
        M = win32.MenuItem
        items = []
        if dev:
            status = st.busy or ("Connected here" if st.connected else "Not connected here")
            items.append(M(f"{dev.name}: {status}", enabled=False))
            if st.connected:
                items.append(M(f"Release to other device\t{HOTKEY_LABEL}", lambda: self.worker.submit("release"),
                               enabled=not st.busy))
            else:
                items.append(M(f"Bring earbuds here\t{HOTKEY_LABEL}", lambda: self.worker.submit("connect"),
                               enabled=not st.busy))
        elif self.settings.device is None and st.devices:
            items.append(M("Pick your earbuds below", enabled=False))
        else:
            items.append(M("No paired Bluetooth earbuds found", enabled=False))
        items.append(win32.SEPARATOR)

        choices = [M(d.name, (lambda a=d.address: self.worker.submit("select", a)),
                     checked=d.address == self.settings.device) for d in st.devices]
        items.append(M("Earbuds", submenu=choices or [M("(none paired)", enabled=False)]))
        galaxy_note = "" if st.galaxy is not False else " (Galaxy Buds only)"
        items.append(M(f"Keep both devices connected{galaxy_note}",
                       lambda: self.worker.submit("multipoint", not self.settings.multipoint),
                       checked=self.settings.multipoint))
        items.append(M(f"Hotkey {HOTKEY_LABEL}", self.toggle_hotkey, checked=self.settings.hotkey))
        items.append(M("Notifications", self.toggle_notifications, checked=self.settings.notifications))
        frozen = getattr(sys, "frozen", False)
        items.append(M("Start with Windows", self.toggle_autostart,
                       checked=frozen and winsetup.autostart_enabled(), enabled=frozen))
        items.append(win32.SEPARATOR)
        items.append(M("Open log folder", self.open_log_folder))
        items.append(M(f"Quit OpenSong {__version__}", self.window.close))
        return items

    def toggle_hotkey(self) -> None:
        self.settings.hotkey = not self.settings.hotkey
        self.settings.save()
        self.apply_hotkey()

    def apply_hotkey(self) -> None:
        self.window.unregister_hotkey()
        if self.settings.hotkey and not self.window.register_hotkey(HOTKEY_MODS, HOTKEY_VK):
            self.window.balloon("OpenSong", f"{HOTKEY_LABEL} is used by another app; the hotkey is off.")

    def toggle_notifications(self) -> None:
        self.settings.notifications = not self.settings.notifications
        self.settings.save()

    def toggle_autostart(self) -> None:
        from .. import winsetup

        winsetup.set_autostart(not winsetup.autostart_enabled(), Path(sys.executable))

    def open_log_folder(self) -> None:
        import os

        os.startfile(app_dir())

    def run(self) -> None:
        self.window.show(self.icon_idle, "OpenSong: starting…")
        self.apply_hotkey()
        self.worker.start()
        self.window.run()
        self.worker.stop()


def _window_class() -> str:
    from ..winsetup import WINDOW_CLASS

    return WINDOW_CLASS


def setup_logging() -> None:
    from logging.handlers import RotatingFileHandler

    app_dir().mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(app_dir() / "opensong.log", maxBytes=256 * 1024, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for noisy in ("comtypes", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    setup_logging()
    if "--uninstall" in argv:
        return run_uninstall(quiet="--quiet" in argv)
    if not win32.single_instance("Local\\OpenSongTray"):
        win32.message_box("OpenSong is already running. Look for its icon in the system tray.")
        return 0
    log.info("OpenSong %s starting", __version__)
    try:
        TrayApp().run()
    except Exception:
        log.exception("fatal error")
        win32.message_box("OpenSong hit an error and has to close. Details are in the log:\n"
                          f"{app_dir() / 'opensong.log'}", flags=win32.MB_OK | win32.MB_ICONERROR)
        return 1
    log.info("OpenSong stopped")
    return 0


def run_uninstall(quiet: bool = False) -> int:
    from .. import winsetup

    if not quiet:
        answer = win32.message_box("Remove OpenSong from this PC?", "Uninstall OpenSong",
                                   win32.MB_YESNO | win32.MB_ICONWARNING)
        if answer != win32.IDYES:
            return 0
    winsetup.stop_running_instance()
    target = Path(sys.executable).parent if getattr(sys, "frozen", False) else winsetup.install_dir()
    try:
        winsetup.unregister(target)
    except FileNotFoundError as e:
        if not quiet:
            win32.message_box(str(e), "Uninstall OpenSong", win32.MB_OK | win32.MB_ICONERROR)
        return 1
    if not quiet:
        win32.message_box("OpenSong has been removed.", "Uninstall OpenSong")
    # Last step, right before exiting, so the folder isn't deleted while this
    # process (and its message box) still holds the files open.
    winsetup.schedule_removal(target)
    return 0
