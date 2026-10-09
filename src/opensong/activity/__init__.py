"""What the local host is doing with audio, which drives switching decisions."""

import sys
from enum import IntEnum


class Activity(IntEnum):
    """Ordered by priority: a call outranks media, media outranks idle."""

    IDLE = 0
    MEDIA = 1
    CALL = 2


def monitor():
    if sys.platform == "win32":
        from .windows import WindowsActivity

        return WindowsActivity()
    if sys.platform.startswith("linux"):
        from .linux import LinuxActivity

        return LinuxActivity()
    raise NotImplementedError(f"no activity monitor for {sys.platform}")
