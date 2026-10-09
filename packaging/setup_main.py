"""PyInstaller entry point for OpenSong-Setup.exe.

Per-user install: no admin rights, no UAC prompt.

    OpenSong-Setup.exe                 interactive
    OpenSong-Setup.exe /S              silent (no dialogs), starts the app
    OpenSong-Setup.exe --target DIR --no-register --no-launch   test install into DIR only
"""

import subprocess
import sys
from pathlib import Path

from opensong import __version__, winsetup
from opensong.tray import win32


def payload_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent / "build"))
    return base / "payload.zip"


def main(argv: list[str]) -> int:
    silent = "/S" in argv or "--silent" in argv
    register = "--no-register" not in argv
    launch = "--no-launch" not in argv
    target = Path(argv[argv.index("--target") + 1]) if "--target" in argv else None

    if not silent:
        answer = win32.message_box(
            f"Install OpenSong {__version__} for this Windows user?\n\n"
            "OpenSong adds a tray icon that moves your Bluetooth earbuds between "
            "this PC and your other devices with one click (or Ctrl+Alt+B).",
            "OpenSong Setup", win32.MB_YESNO | win32.MB_ICONINFORMATION)
        if answer != win32.IDYES:
            return 1
    try:
        exe = winsetup.install(payload_path(), __version__, target=target, register=register)
    except Exception as e:
        if not silent:
            win32.message_box(f"Setup failed:\n{e}", "OpenSong Setup", win32.MB_OK | win32.MB_ICONERROR)
        return 2
    if launch:
        subprocess.Popen([str(exe)], cwd=str(exe.parent), creationflags=winsetup.DETACHED_PROCESS, close_fds=True)
    if not silent:
        win32.message_box(
            "OpenSong is installed and running in the system tray (near the clock; it may be "
            "hidden behind the ^ arrow).\n\n"
            "Left-click the icon or press Ctrl+Alt+B to bring your earbuds to this PC or release them.\n"
            "Right-click for options. Uninstall from Settings > Apps.",
            "OpenSong Setup")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
