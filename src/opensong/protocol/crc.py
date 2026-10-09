"""CRC-16/XMODEM (poly 0x1021, init 0x0000, no reflection), as used by Galaxy Buds frames."""

_TABLE = []
for _i in range(256):
    _c = _i << 8
    for _ in range(8):
        _c = ((_c << 1) ^ 0x1021) if _c & 0x8000 else (_c << 1)
    _TABLE.append(_c & 0xFFFF)


def crc16_xmodem(data: bytes) -> int:
    crc = 0
    for b in data:
        crc = (_TABLE[((crc >> 8) ^ b) & 0xFF] ^ (crc << 8)) & 0xFFFF
    return crc
