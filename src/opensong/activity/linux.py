"""Linux activity detection via PulseAudio/PipeWire (``pactl``)."""

from __future__ import annotations

import subprocess

from . import Activity


def _count(kind: str) -> int:
    try:
        out = subprocess.run(["pactl", "list", "short", kind], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return 0
    return sum(1 for line in out.splitlines() if line.strip())


class LinuxActivity:
    def current(self) -> Activity:
        # Any open recording stream is treated as a call.
        if _count("source-outputs"):
            return Activity.CALL
        if _count("sink-inputs"):
            return Activity.MEDIA
        return Activity.IDLE
