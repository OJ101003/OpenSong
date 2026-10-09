"""Agent configuration (JSON)."""

from __future__ import annotations

import json
import os
import socket
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .bt import normalize_address


def default_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home()))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "OpenSong" / "config.json"


@dataclass
class DeviceConfig:
    address: str
    name: str = ""
    # "handoff": negotiate with other agents and keep one host connected.
    # "multipoint": stay connected and let the buds route audio (Galaxy only).
    mode: str = "handoff"
    # Write MDE_VERSION asVer=2 after every connect so the buds accept this
    # host as an Auto Switch peer. Only for Galaxy Buds2 and newer.
    galaxy_unlock: bool = False

    def __post_init__(self):
        self.address = normalize_address(self.address)
        if self.mode not in ("handoff", "multipoint"):
            raise ValueError(f"unknown mode {self.mode!r}")


@dataclass
class Config:
    host: str = field(default_factory=socket.gethostname)
    key: str = ""
    devices: list[DeviceConfig] = field(default_factory=list)
    poll_interval: float = 0.5
    claim_timeout: float = 2.0
    mic_ignore: list[str] | None = None

    @classmethod
    def load(cls, path: Path) -> "Config":
        data = json.loads(path.read_text(encoding="utf-8"))
        data["devices"] = [DeviceConfig(**d) for d in data.get("devices", [])]
        cfg = cls(**data)
        if len(bytes.fromhex(cfg.key)) < 16:
            raise ValueError("config key must be at least 16 bytes of hex; run `opensong keygen`")
        return cfg

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
