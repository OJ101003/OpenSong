"""Linux Bluetooth backend: channel lookup via ``sdptool``."""

from __future__ import annotations

import re
import subprocess
from uuid import UUID

from . import PairedDevice


class LinuxResolver:
    def rfcomm_channel(self, address: str, service: UUID) -> int | None:
        out = subprocess.run(["sdptool", "search", "--bdaddr", address, str(service)],
                             capture_output=True, text=True, timeout=30).stdout
        match = re.search(r"Channel:\s*(\d+)", out)
        return int(match.group(1)) if match else None

    def paired_devices(self) -> list[PairedDevice]:
        out = subprocess.run(["bluetoothctl", "devices", "Paired"], capture_output=True, text=True).stdout
        devices = []
        for line in out.splitlines():
            parts = line.split(" ", 2)
            if len(parts) == 3 and parts[0] == "Device":
                devices.append(PairedDevice(name=parts[2], address=parts[1], connected=None))
        return devices
