"""Tray app settings, stored as JSON in %APPDATA%\\OpenSong\\tray.json."""

from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)
_save_lock = threading.Lock()  # the UI, worker and registration threads all save


def app_dir() -> Path:
    return Path(os.environ.get("APPDATA", Path.home())) / "OpenSong"


@dataclass
class Settings:
    device: str | None = None          # Bluetooth address of the chosen earbuds
    multipoint: bool = True            # keep this PC registered as asVer 2 on Galaxy Buds
    hotkey: bool = True                # Ctrl+Alt+B
    notifications: bool = True
    galaxy: dict[str, bool] = field(default_factory=dict)  # address -> exposes SMEP

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or app_dir() / "tray.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
            return cls(**known)
        except FileNotFoundError:
            return cls()
        except (ValueError, TypeError) as e:
            log.warning("ignoring unreadable settings %s: %s", path, e)
            return cls()

    def save(self, path: Path | None = None) -> None:
        path = path or app_dir() / "tray.json"
        with _save_lock:
            data = json.dumps(asdict(self), indent=2)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(data, encoding="utf-8")
            tmp.replace(path)
