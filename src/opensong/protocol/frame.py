"""Samsung Galaxy Buds RFCOMM framing.

Every message on both RFCOMM channels uses the same envelope::

    SOM | header (u16 LE) | msg id (u8) | payload | crc16 (u16 LE) | EOM

* SOM/EOM are ``FD``/``DD`` on the regular manager channel (Buds+ and newer),
  ``FE``/``EE`` on the 2019 Galaxy Buds, and ``FC``/``CC`` on the SMEP channel.
* ``header & 0x03FF`` is the size of ``msg id + payload + crc``.
  ``0x1000`` is the request/response bit and ``0x2000`` marks a fragment.
  Bits 14-15 are a rolling 2-bit sequence number in frames sent by Buds3 Pro
  (observed 00, 01, 10, 11, 00, ...); hosts may leave them at zero.
* The CRC is CRC-16/XMODEM (poly 0x1021, init 0) over ``msg id + payload``.

The 2019 Galaxy Buds use a legacy header of ``type (u8) | size (u8)`` instead.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .crc import crc16_xmodem


class Channel(Enum):
    """Start/end-of-message markers for each RFCOMM channel."""

    MANAGER = (0xFD, 0xDD)
    LEGACY = (0xFE, 0xEE)
    SMEP = (0xFC, 0xCC)

    @property
    def som(self) -> int:
        return self.value[0]

    @property
    def eom(self) -> int:
        return self.value[1]


SIZE_MASK = 0x03FF
FLAG_RESPONSE = 0x1000
FLAG_FRAGMENT = 0x2000
SEQ_SHIFT = 14


class FrameError(ValueError):
    pass


@dataclass
class Frame:
    msg_id: int
    payload: bytes = b""
    response: bool = False
    fragment: bool = False
    channel: Channel = Channel.MANAGER
    seq: int = 0
    raw: bytes = field(default=b"", compare=False, repr=False)

    def encode(self) -> bytes:
        body = bytes([self.msg_id]) + self.payload
        size = len(body) + 2
        if self.channel is Channel.LEGACY:
            header = bytes([1 if self.response else 0, size])
        else:
            if size > SIZE_MASK:
                raise FrameError(f"frame too large: {size} bytes")
            value = size
            if self.response:
                value |= FLAG_RESPONSE
            if self.fragment:
                value |= FLAG_FRAGMENT
            value |= (self.seq & 0x3) << SEQ_SHIFT
            header = value.to_bytes(2, "little")
        crc = crc16_xmodem(body).to_bytes(2, "little")
        return bytes([self.channel.som]) + header + body + crc + bytes([self.channel.eom])

    @classmethod
    def decode(cls, data: bytes, channel: Channel = Channel.MANAGER) -> "Frame":
        frame, consumed = _decode_one(data, channel)
        if frame is None:
            raise FrameError("incomplete frame")
        if consumed != len(data):
            raise FrameError(f"{len(data) - consumed} trailing bytes")
        return frame

    def hex(self) -> str:
        return (self.raw or self.encode()).hex(" ").upper()


def _decode_one(buf: bytes, channel: Channel) -> tuple[Frame | None, int]:
    """Decode one frame from the start of ``buf``.

    Returns ``(None, 0)`` when more bytes are needed.
    """
    if len(buf) < 1:
        return None, 0
    if buf[0] != channel.som:
        raise FrameError(f"bad SOM {buf[0]:#04x}, expected {channel.som:#04x}")

    if channel is Channel.LEGACY:
        header_len = 2
        if len(buf) < 1 + header_len:
            return None, 0
        response = buf[1] == 1
        fragment = False
        seq = 0
        size = buf[2]
    else:
        header_len = 2
        if len(buf) < 1 + header_len:
            return None, 0
        header = int.from_bytes(buf[1:3], "little")
        response = bool(header & FLAG_RESPONSE)
        fragment = bool(header & FLAG_FRAGMENT)
        seq = header >> SEQ_SHIFT
        size = header & SIZE_MASK

    if size < 3:
        raise FrameError(f"declared size {size} is smaller than id + crc")

    total = 1 + header_len + size + 1
    if len(buf) < total:
        return None, 0

    body = buf[1 + header_len : 1 + header_len + size - 2]
    crc = int.from_bytes(buf[1 + header_len + size - 2 : 1 + header_len + size], "little")
    if buf[total - 1] != channel.eom:
        raise FrameError(f"bad EOM {buf[total - 1]:#04x}, expected {channel.eom:#04x}")
    if crc16_xmodem(body) != crc:
        raise FrameError(f"bad CRC {crc:#06x}, expected {crc16_xmodem(body):#06x}")

    frame = Frame(
        msg_id=body[0],
        payload=bytes(body[1:]),
        response=response,
        fragment=fragment,
        channel=channel,
        seq=seq,
        raw=bytes(buf[:total]),
    )
    return frame, total


class FrameReader:
    """Reassembles frames from an RFCOMM byte stream.

    RFCOMM reads can split or merge frames arbitrarily, so bytes are buffered
    until a full frame is present. Garbage before a SOM byte is skipped.
    """

    def __init__(self, channel: Channel = Channel.MANAGER):
        self.channel = channel
        self._buf = bytearray()
        self.errors: list[str] = []

    def feed(self, data: bytes) -> list[Frame]:
        self._buf += data
        frames: list[Frame] = []
        while self._buf:
            start = self._buf.find(self.channel.som)
            if start < 0:
                self._buf.clear()
                break
            if start:
                del self._buf[:start]
            try:
                frame, consumed = _decode_one(bytes(self._buf), self.channel)
            except FrameError as e:
                # Drop the bad SOM and resynchronise on the next one.
                self.errors.append(str(e))
                del self._buf[:1]
                continue
            if frame is None:
                break
            frames.append(frame)
            del self._buf[:consumed]
        return frames
