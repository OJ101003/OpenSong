import struct

from opensong.capture import decode
from opensong.protocol import smep
from opensong.protocol.frame import Channel
from opensong.protocol.ids import MsgId
from opensong.protocol.messages import manager_info

HANDLE = 0x0042


def _acl(l2cap: bytes, pb: int = 0x2) -> bytes:
    return bytes([0x02]) + struct.pack("<HH", HANDLE | (pb << 12), len(l2cap)) + l2cap


def _l2cap(cid: int, pdu: bytes) -> bytes:
    return struct.pack("<HH", len(pdu), cid) + pdu


def _uih(dlci: int, info: bytes, credit: bool = False) -> bytes:
    control = 0xFF if credit else 0xEF
    length = bytes([(len(info) << 1) | 1]) if len(info) < 128 else struct.pack("<H", len(info) << 1)
    return bytes([(dlci << 2) | 0x03, control]) + length + (b"\x05" if credit else b"") + info + b"\x00"


def _btsnoop(packets) -> bytes:
    out = b"btsnoop\x00" + struct.pack(">II", 1, 1002)
    for sent, pkt in packets:
        out += struct.pack(">IIIIq", len(pkt), len(pkt), 0 if sent else 1, 0, 0) + pkt
    return out


def test_decode_capture(tmp_path):
    host_cid, buds_cid = 0x0040, 0x0071
    conn_req = bytes([0x02, 0x01]) + struct.pack("<HHH", 4, 0x0003, host_cid)
    conn_rsp = bytes([0x03, 0x01]) + struct.pack("<HHHHH", 8, buds_cid, host_cid, 0, 0)
    smep_frame = smep.mde_set_as_version(2).encode()
    mgr = manager_info().encode()
    uih = _l2cap(buds_cid, _uih(9, smep_frame, credit=True))
    packets = [
        (True, _acl(_l2cap(1, conn_req))),
        (False, _acl(_l2cap(1, conn_rsp))),
        # SMEP frame split across two ACL fragments
        (True, _acl(uih[:7])),
        (True, _acl(uih[7:], pb=0x1)),
        (False, _acl(_l2cap(host_cid, _uih(5, mgr)))),
        # traffic on a non-RFCOMM channel must be ignored
        (True, _acl(_l2cap(0x0099, _uih(9, smep_frame)))),
    ]
    path = tmp_path / "btsnoop_hci.log"
    path.write_bytes(_btsnoop(packets))

    frames = decode(path)
    assert [(f.dlci, f.sent, f.frame.channel, f.frame.msg_id) for f in frames] == [
        (9, True, Channel.SMEP, MsgId.SMEP_ENVELOPE),
        (5, False, Channel.MANAGER, MsgId.MANAGER_INFO),
    ]
    assert frames[0].frame.raw == smep_frame
