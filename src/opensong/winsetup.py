"""Per-user install, uninstall and autostart for Windows (no admin rights needed).

Layout:
    %LOCALAPPDATA%\\Programs\\OpenSong\\       app files (OpenSong.exe + runtime)
    Start Menu\\Programs\\OpenSong.lnk
    HKCU\\...\\Run\\OpenSong                   start with Windows
    HKCU\\...\\Uninstall\\OpenSong             entry in Settings > Apps
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import winreg
import zipfile
from pathlib import Path

APP_NAME = "OpenSong"
EXE_NAME = "OpenSong.exe"
WINDOW_CLASS = "OpenSongTray"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\OpenSong"
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008


def install_dir() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / APP_NAME


def shortcut_path() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk"


# Autostart

def autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except OSError:
        return False


def set_autostart(enabled: bool, exe: Path) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if enabled:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, f'"{exe}"')
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except FileNotFoundError:
                pass


# Shortcut (IShellLink, in-process through comtypes)
#
# Don't shell out to PowerShell/WScript here: behaviour blockers such as Sophos
# Intercept X "Lockdown" stop an unsigned installer that spawns a script host.

def create_shortcut(link: Path, target: Path, icon: Path | None = None) -> None:
    import comtypes
    from comtypes.persist import IPersistFile
    from comtypes.shelllink import IShellLinkW, ShellLink

    link.parent.mkdir(parents=True, exist_ok=True)
    comtypes.CoInitialize()
    try:
        sl = comtypes.CoCreateInstance(ShellLink._reg_clsid_, IShellLinkW, comtypes.CLSCTX_INPROC_SERVER)
        sl.SetPath(str(target))
        sl.SetWorkingDirectory(str(target.parent))
        sl.SetDescription("Quick switch for Bluetooth earbuds")
        if icon:
            sl.SetIconLocation(str(icon), 0)
        sl.QueryInterface(IPersistFile).Save(str(link), True)
        del sl
    finally:
        comtypes.CoUninitialize()


# Uninstall registration

def register_uninstall(target: Path, version: str) -> None:
    exe = target / EXE_NAME
    size_kb = sum(f.stat().st_size for f in target.rglob("*") if f.is_file()) // 1024
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        for name, kind, value in (
            ("DisplayName", winreg.REG_SZ, APP_NAME),
            ("DisplayVersion", winreg.REG_SZ, version),
            ("Publisher", winreg.REG_SZ, APP_NAME),
            ("InstallLocation", winreg.REG_SZ, str(target)),
            ("DisplayIcon", winreg.REG_SZ, f"{exe},0"),
            ("UninstallString", winreg.REG_SZ, f'"{exe}" --uninstall'),
            ("QuietUninstallString", winreg.REG_SZ, f'"{exe}" --uninstall --quiet'),
            ("NoModify", winreg.REG_DWORD, 1),
            ("NoRepair", winreg.REG_DWORD, 1),
            ("EstimatedSize", winreg.REG_DWORD, size_kb),
        ):
            winreg.SetValueEx(k, name, 0, kind, value)


def unregister_uninstall() -> None:
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except FileNotFoundError:
        pass


# Running instance

def stop_running_instance(timeout: float = 5.0) -> bool:
    """Ask a running OpenSong to quit, force it if it doesn't. True once none is left."""
    from .tray.win32 import FindWindowW, close_running

    if not close_running(WINDOW_CLASS):
        return True
    deadline = time.monotonic() + timeout
    while FindWindowW(WINDOW_CLASS, None) and time.monotonic() < deadline:
        time.sleep(0.2)
    if FindWindowW(WINDOW_CLASS, None):
        # Never kill ourselves: the uninstaller runs as OpenSong.exe too.
        subprocess.run(["taskkill", "/F", "/IM", EXE_NAME, "/FI", f"PID ne {os.getpid()}"],
                       capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=15)
        time.sleep(0.5)
    time.sleep(0.5)  # let the process release its files
    return not FindWindowW(WINDOW_CLASS, None)


# Install / uninstall

def _is_ours_or_absent(path: Path) -> bool:
    """Safe to replace: missing, an empty folder, or an OpenSong install."""
    if not path.exists():
        return True
    if not path.is_dir():
        return False
    return (path / EXE_NAME).is_file() or not any(path.iterdir())


def _rename_with_retry(src: Path, dst: Path, attempts: int = 10) -> None:
    for attempt in range(attempts):
        try:
            src.rename(dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.5)


def install(payload_zip: Path, version: str, target: Path | None = None, autostart: bool = True,
            register: bool = True) -> Path:
    """Unpack the app into ``target`` and register it for the current user.

    The new version is unpacked next to the old one and swapped in with a
    rename, so a locked file from a still-running copy fails the install
    cleanly instead of leaving a half-deleted folder.
    """
    target = (target or install_dir()).resolve()
    staging = target.with_name(target.name + ".new")
    previous = target.with_name(target.name + ".old")
    for path in (target, staging, previous):
        if not _is_ours_or_absent(path):
            raise RuntimeError(f"{path} exists and is not an OpenSong install; refusing to overwrite it")

    if (target / EXE_NAME).exists() and not stop_running_instance():
        raise RuntimeError("OpenSong is still running. Quit it from the tray icon and run setup again.")

    for path in (staging, previous):
        if path.exists():
            shutil.rmtree(path)
    staging.mkdir(parents=True)
    try:
        with zipfile.ZipFile(payload_zip) as z:
            z.extractall(staging)
        if target.exists():
            try:
                _rename_with_retry(target, previous)
            except PermissionError as e:
                raise RuntimeError("Files of the installed OpenSong are in use. "
                                   "Quit OpenSong and run setup again.") from e
        staging.rename(target)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    shutil.rmtree(previous, ignore_errors=True)

    exe = target / EXE_NAME
    if register:
        create_shortcut(shortcut_path(), exe, exe)
        register_uninstall(target, version)
        set_autostart(autostart, exe)
    return exe


def unregister(target: Path | None = None) -> Path:
    """Remove autostart, the Settings > Apps entry and the Start Menu shortcut."""
    target = target or install_dir()
    if not (target / EXE_NAME).exists():
        raise FileNotFoundError(f"{target} does not look like an OpenSong install")
    set_autostart(False, target / EXE_NAME)
    unregister_uninstall()
    try:
        shortcut_path().unlink()
    except FileNotFoundError:
        pass
    return target


def schedule_removal(target: Path) -> None:
    """Delete the install folder from a detached shell once this process has exited.

    The running exe can't delete its own folder. The shell retries for ~20 s,
    so it doesn't matter how long the caller takes to exit.
    """
    if not (target / EXE_NAME).exists():
        raise FileNotFoundError(f"{target} does not look like an OpenSong install")
    t = str(target)
    subprocess.Popen(
        f'cmd /c for /L %i in (1,1,20) do @(if exist "{t}" (ping 127.0.0.1 -n 2 >nul & rmdir /s /q "{t}" 2>nul))',
        creationflags=DETACHED_PROCESS,
        close_fds=True,
    )
