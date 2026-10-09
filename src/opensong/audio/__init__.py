"""Host audio connection control: ``connect(addr)`` / ``disconnect(addr)``."""

import sys


def controller():
    if sys.platform == "win32":
        from . import windows

        return windows
    if sys.platform.startswith("linux"):
        from . import linux

        return linux
    raise NotImplementedError(f"no audio backend for {sys.platform}")
