"""Minimal SDP data-element parser, used to find a service's RFCOMM channel.

Windows' WinRT API resolves a service UUID to a record but only exposes the
channel through the raw ProtocolDescriptorList attribute (0x0004), so we parse
it ourselves and then open a plain RFCOMM socket on that channel.
"""

from __future__ import annotations

from uuid import UUID

ATTR_PROTOCOL_DESCRIPTOR_LIST = 0x0004
UUID_L2CAP = 0x0100
UUID_RFCOMM = 0x0003

_BASE_UUID_TAIL = UUID("00000000-0000-1000-8000-00805f9b34fb").int & ((1 << 96) - 1)

# Data element types
_NIL, _UINT, _SINT, _UUID, _TEXT, _BOOL, _SEQ, _ALT, _URL = range(9)


class SdpError(ValueError):
    pass


def parse(data: bytes):
    """Parse one data element. Sequences become lists, UUIDs become ``uuid.UUID``."""
    value, end = _parse(data, 0)
    return value


def _parse(data: bytes, i: int):
    if i >= len(data):
        raise SdpError("truncated data element")
    desc = data[i]
    kind, size_idx = desc >> 3, desc & 7
    i += 1

    if kind == _NIL:
        return None, i

    if size_idx <= 4:
        length = 1 << size_idx
    else:
        n = 1 << (size_idx - 5)
        if i + n > len(data):
            raise SdpError("truncated length")
        length = int.from_bytes(data[i : i + n], "big")
        i += n

    raw = data[i : i + length]
    if len(raw) != length:
        raise SdpError("truncated value")
    end = i + length

    if kind == _UINT or kind == _BOOL:
        return int.from_bytes(raw, "big"), end
    if kind == _SINT:
        return int.from_bytes(raw, "big", signed=True), end
    if kind == _UUID:
        return _to_uuid(raw), end
    if kind in (_TEXT, _URL):
        return raw.decode("utf-8", "replace"), end
    if kind in (_SEQ, _ALT):
        items = []
        j = i
        while j < end:
            item, j = _parse(data, j)
            items.append(item)
        return items, end
    raise SdpError(f"unknown data element type {kind}")


def _to_uuid(raw: bytes) -> UUID:
    if len(raw) in (2, 4):
        return UUID(int=(int.from_bytes(raw, "big") << 96) | _BASE_UUID_TAIL)
    return UUID(bytes=bytes(raw))


def short_uuid(value: int) -> UUID:
    return UUID(int=(value << 96) | _BASE_UUID_TAIL)


def rfcomm_channel(protocol_descriptor_list: bytes) -> int | None:
    """Return the RFCOMM channel from a raw ProtocolDescriptorList attribute."""
    tree = parse(protocol_descriptor_list)
    rfcomm = short_uuid(UUID_RFCOMM)
    stack = [tree]
    while stack:
        node = stack.pop()
        if not isinstance(node, list):
            continue
        if len(node) >= 2 and node[0] == rfcomm and isinstance(node[1], int):
            return node[1]
        stack.extend(node)
    return None
