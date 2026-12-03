"""Build dist/OpenSong-Setup.exe.

    .venv\\Scripts\\python packaging\\build.py

Steps: generate the icon, freeze the tray app (onedir, no console), zip it,
then freeze a small one-file installer with the zip embedded.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
DIST = ROOT / "dist"
sys.path.insert(0, str(ROOT / "src"))

from opensong import __version__  # noqa: E402
from opensong.tray.icon import CONNECTED, ico_bytes  # noqa: E402


def pyinstaller(*args: str) -> None:
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
           "--workpath", str(BUILD / "work"), "--specpath", str(BUILD / "spec"), "--paths", str(ROOT / "src"),
           *args]
    print(">", " ".join(cmd[3:]))
    subprocess.run(cmd, check=True, cwd=ROOT)


def main() -> None:
    BUILD.mkdir(exist_ok=True)
    icon = BUILD / "app.ico"
    icon.write_bytes(ico_bytes(CONNECTED))

    # 1. The app: a folder with OpenSong.exe and the bundled runtime.
    app_dist = BUILD / "app"
    pyinstaller("--windowed", "--onedir", "--name", "OpenSong", "--icon", str(icon),
                "--distpath", str(app_dist),
                "--collect-submodules", "winrt", "--collect-binaries", "winrt",
                "--exclude-module", "tkinter", "--exclude-module", "unittest", "--exclude-module", "pydoc",
                str(ROOT / "packaging" / "app_main.py"))

    # 2. Payload zip.
    payload = BUILD / "payload.zip"
    app_root = app_dist / "OpenSong"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(app_root.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(app_root))
    print(f"payload: {payload.stat().st_size / 1e6:.1f} MB")

    # 3. The installer: one exe with the payload inside. It needs comtypes (for the
    #    Start Menu shortcut) but not WinRT.
    DIST.mkdir(exist_ok=True)
    pyinstaller("--windowed", "--onefile", "--name", f"OpenSong-Setup-{__version__}", "--icon", str(icon),
                "--distpath", str(DIST),
                "--add-data", f"{payload};.",
                "--exclude-module", "winrt", "--exclude-module", "tkinter",
                "--exclude-module", "unittest", "--exclude-module", "pydoc",
                str(ROOT / "packaging" / "setup_main.py"))
    setup = DIST / f"OpenSong-Setup-{__version__}.exe"
    print(f"installer: {setup} ({setup.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
