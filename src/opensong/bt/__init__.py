"""Bluetooth host backends.

``resolver()`` returns the platform's object for listing paired devices and
resolving service UUIDs to RFCOMM channels.
"""

import sys
from dataclasses import dataclass


@dataclass
class PairedDevice:
    name: str
    address: str
    connected: bool | None


def resolver():
    if sys.platform == "win32":
        from .windows import WindowsResolver

        return WindowsResolver()
    if sys.platform.startswith("linux"):
        from .linux import LinuxResolver

        return LinuxResolver()
    raise NotImplementedError(f"no Bluetooth backend for {sys.platform}")


def normalize_address(address: str) -> str:
    """``a0b1c2d3e4f5`` / ``A0-B1-...`` -> ``A0:B1:C2:D3:E4:F5``."""
    hexdigits = "".join(c for c in address if c.isalnum()).upper()
    if len(hexdigits) != 12:
        raise ValueError(f"not a Bluetooth address: {address!r}")
    return ":".join(hexdigits[i : i + 2] for i in range(0, 12, 2))
