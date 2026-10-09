"""PyInstaller entry point for OpenSong.exe (the tray app)."""

import sys

from opensong.tray.app import main

if __name__ == "__main__":
    sys.exit(main())
