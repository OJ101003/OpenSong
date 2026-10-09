"""Generates the tray/app icon: an earbud glyph, drawn with plain Python.

Writes multi-size .ico files whose entries are PNGs (supported since Vista),
so no imaging library is needed at build or run time.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

CONNECTED = (0x3B, 0x82, 0xF6)  # blue
IDLE = (0x9C, 0xA3, 0xAF)       # grey
SIZES = (16, 20, 24, 32, 48, 64, 256)


def _inside(x: float, y: float) -> bool:
    """Earbud shape in unit coordinates: a round head plus a stem."""
    # head
    if (x - 0.42) ** 2 + (y - 0.38) ** 2 <= 0.27 ** 2:
        return True
    # stem: rounded capsule from (0.60, 0.50) to (0.66, 0.86), radius 0.09
    ax, ay, bx, by, r = 0.58, 0.50, 0.66, 0.84, 0.095
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    px, py = ax + t * dx, ay + t * dy
    return (x - px) ** 2 + (y - py) ** 2 <= r * r


def _speaker_hole(x: float, y: float) -> bool:
    return (x - 0.36) ** 2 + (y - 0.34) ** 2 <= 0.07 ** 2


def render(size: int, color: tuple[int, int, int], samples: int = 4) -> bytes:
    """RGBA pixels, top-down, 4x4 supersampled."""
    out = bytearray()
    step = 1.0 / (size * samples)
    for row in range(size):
        for col in range(size):
            cover = hole = 0
            for sy in range(samples):
                for sx in range(samples):
                    x = (col * samples + sx + 0.5) * step
                    y = (row * samples + sy + 0.5) * step
                    if _inside(x, y):
                        cover += 1
                        if _speaker_hole(x, y):
                            hole += 1
            n = samples * samples
            alpha = round(255 * cover / n)
            shade = 1.0 - 0.45 * (hole / max(cover, 1))
            out += bytes([int(color[0] * shade), int(color[1] * shade), int(color[2] * shade), alpha])
    return bytes(out)


def _png(size: int, rgba: bytes) -> bytes:
    raw = b"".join(b"\x00" + rgba[r * size * 4:(r + 1) * size * 4] for r in range(size))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def ico_bytes(color: tuple[int, int, int], sizes=SIZES) -> bytes:
    images = [_png(s, render(s, color)) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    for s, img in zip(sizes, images):
        dim = 0 if s >= 256 else s
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(img), offset)
        offset += len(img)
    return header + entries + b"".join(images)


def write_icons(directory: Path) -> dict[str, Path]:
    """Write ``connected.ico`` and ``idle.ico`` (and ``app.ico``) into ``directory``."""
    directory.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, color in (("connected", CONNECTED), ("idle", IDLE), ("app", CONNECTED)):
        path = directory / f"{name}.ico"
        if not path.exists():
            path.write_bytes(ico_bytes(color))
        paths[name] = path
    return paths
