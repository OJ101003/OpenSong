"""Linux audio connection control through BlueZ (``bluetoothctl``)."""

from __future__ import annotations

import subprocess


def _ctl(*args: str) -> str:
    result = subprocess.run(["bluetoothctl", *args], capture_output=True, text=True, timeout=20)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout


def connect(address: str) -> str:
    return _ctl("connect", address)


def disconnect(address: str) -> str:
    return _ctl("disconnect", address)


def is_connected(address: str) -> bool:
    try:
        return "Connected: yes" in _ctl("info", address)
    except (RuntimeError, OSError):
        return False
