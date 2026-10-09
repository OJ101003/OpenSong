"""Extract Galaxy Buds frames from an Android ``btsnoop_hci.log``.

Pipeline: btsnoop record -> H4 ACL packet -> L2CAP (reassembled) -> RFCOMM
UIH frame -> per-DLCI byte stream -> ``FrameReader``. L2CAP channels are
recognised as RFCOMM by watching signalling for PSM 3. Every stream is
fed to both the manager (FD/DD) and SMEP (FC/CC) readers, and the CRC
filters out the wrong guess.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from .protocol.frame import Channel, Frame, FrameReader

PSM_RFCOMM = 0x0003
_H4_ACL = 0x02
_DATALINK_H4 = 1002
_DATALINK_HCI = 1001  # no H4 type byte; direction in flags


@dataclass
class CapturedFrame:
    index: int
    handle: int
    dlci: int
    sent: bool  # True = host -> buds
    frame: Frame


def _records(data: bytes):
    if data[:8] != b"btsnoop\x00":
        raise ValueError("not a btsnoop file")
    _version, datalink = struct.unpack(">II", data[8:16])
    off = 16
    while off + 24 <= len(data):
        _orig, incl, flags, _drops, _ts = struct.unpack(">IIIIq", data[off : off + 24])
        off += 24
        pkt = data[off : off + incl]
        off += incl
        sent = not (flags & 1)  # bit 0: 0 = sent by host, 1 = received
        if datalink == _DATALINK_H4:
            if not pkt or pkt[0] != _H4_ACL:
                continue
            pkt = pkt[1:]
        elif datalink == _DATALINK_HCI:
            if flags & 2:  # bit 1 set = command/event
                continue
        else:
            raise ValueError(f"unsupported btsnoop datalink {datalink}")
        yield sent, pkt


def _rfcomm_info(pdu: bytes) -> tuple[int, bytes] | None:
    """Return ``(dlci, info)`` for an RFCOMM UIH frame with data, else None."""
    if len(pdu) < 4:
        return None
    address, control = pdu[0], pdu[1]
    dlci = address >> 2
    if control & 0xEF != 0xEF or dlci == 0:  # UIH on a data channel
        return None
    i = 2
    length = pdu[i] >> 1
    if pdu[i] & 1:
        i += 1
    else:
        length |= pdu[i + 1] << 7
        i += 2
    if control & 0x10:  # P/F set on UIH: one credit byte precedes info
        i += 1
    info = pdu[i : i + length]
    return (dlci, bytes(info)) if info else None


def decode(path: Path | str) -> list[CapturedFrame]:
    data = Path(path).read_bytes()
    rfcomm_cids: set[tuple[int, int]] = set()  # (handle, cid)
    pending_psm: dict[tuple[int, int], int] = {}  # (handle, source cid) -> psm
    partial: dict[tuple[int, bool], bytearray] = {}
    readers: dict[tuple, FrameReader] = {}
    out: list[CapturedFrame] = []

    for index, (sent, pkt) in enumerate(_records(data)):
        if len(pkt) < 4:
            continue
        hdr, _length = struct.unpack("<HH", pkt[:4])
        handle, pb = hdr & 0x0FFF, (hdr >> 12) & 0x3
        body = pkt[4:]
        key = (handle, sent)
        if pb == 0x1:  # continuation
            if key not in partial:
                continue
            partial[key] += body
        else:
            partial[key] = bytearray(body)
        buf = partial[key]
        if len(buf) < 4:
            continue
        l2len, cid = struct.unpack("<HH", buf[:4])
        if len(buf) < 4 + l2len:
            continue
        pdu = bytes(buf[4 : 4 + l2len])
        del partial[key]

        if cid == 0x0001:
            _signalling(handle, pdu, pending_psm, rfcomm_cids)
            continue
        if (handle, cid) not in rfcomm_cids:
            continue
        parsed = _rfcomm_info(pdu)
        if parsed is None:
            continue
        dlci, info = parsed
        for channel in (Channel.MANAGER, Channel.SMEP):
            rkey = (handle, dlci, sent, channel)
            reader = readers.setdefault(rkey, FrameReader(channel))
            for frame in reader.feed(info):
                out.append(CapturedFrame(index, handle, dlci, sent, frame))
            reader.errors.clear()
    return out


def _signalling(handle, pdu, pending_psm, rfcomm_cids) -> None:
    i = 0
    while i + 4 <= len(pdu):
        code, _ident, length = pdu[i], pdu[i + 1], struct.unpack("<H", pdu[i + 2 : i + 4])[0]
        cmd = pdu[i + 4 : i + 4 + length]
        if code == 0x02 and len(cmd) >= 4:  # Connection Request: psm, scid
            psm, scid = struct.unpack("<HH", cmd[:4])
            pending_psm[(handle, scid)] = psm
        elif code == 0x03 and len(cmd) >= 8:  # Connection Response: dcid, scid, result
            dcid, scid, result = struct.unpack("<HHH", cmd[:6])
            if result == 0:
                # Each direction addresses the other side's CID, so track both.
                if pending_psm.pop((handle, scid), None) == PSM_RFCOMM:
                    rfcomm_cids.update({(handle, scid), (handle, dcid)})
        i += 4 + length
