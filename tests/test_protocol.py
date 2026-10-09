import pytest

from opensong.protocol import smep
from opensong.protocol.crc import crc16_xmodem
from opensong.protocol.frame import Channel, Frame, FrameError, FrameReader
from opensong.protocol.ids import MsgId, SmepOp, SmepProperty
from opensong.protocol.messages import MultipointInfo, StreamingMask, manager_info

# Captured from a Galaxy phone and replayed on hardware by the GalaxyBudsClient project.
MDE_VERSION_AS_VER_2 = bytes.fromhex("FC0B00014304030400000B021EAFCC")


def test_crc_matches_xmodem_check_value():
    assert crc16_xmodem(b"123456789") == 0x31C3


def test_mde_version_frame_matches_capture():
    assert smep.mde_set_as_version(2).encode() == MDE_VERSION_AS_VER_2


def test_decode_captured_frame():
    frame = Frame.decode(MDE_VERSION_AS_VER_2, Channel.SMEP)
    assert frame.msg_id == MsgId.SMEP_ENVELOPE
    msg = smep.SmepMessage.from_frame(frame)
    assert msg.op == SmepOp.WRITE_PROPERTY
    [prop] = msg.properties()
    assert prop.key == SmepProperty.CMD_MDE
    assert prop.value == bytes([0, 0, 0x0B, 2])


@pytest.mark.parametrize("channel", list(Channel))
def test_roundtrip(channel):
    f = Frame(0x61, bytes(range(40)), response=channel is not Channel.SMEP, channel=channel)
    back = Frame.decode(f.encode(), channel)
    assert (back.msg_id, back.payload, back.response) == (f.msg_id, f.payload, f.response)


def test_response_and_fragment_bits():
    raw = Frame(0x10, b"\x01", response=True, fragment=True).encode()
    header = int.from_bytes(raw[1:3], "little")
    assert header & 0x3FF == 4 and header & 0x1000 and header & 0x2000


def test_bad_crc_rejected():
    raw = bytearray(MDE_VERSION_AS_VER_2)
    raw[-3] ^= 0xFF
    with pytest.raises(FrameError):
        Frame.decode(bytes(raw), Channel.SMEP)


def test_reader_handles_split_merged_and_garbage():
    a = manager_info().encode()
    b = Frame(MsgId.MULTIPOINT_INFO, b"\x01\x01\x00\x00\x01").encode()
    stream = b"\x00\x13" + a + b
    reader = FrameReader(Channel.MANAGER)
    got = []
    for i in range(0, len(stream), 3):
        got += reader.feed(stream[i : i + 3])
    assert [f.msg_id for f in got] == [MsgId.MANAGER_INFO, MsgId.MULTIPOINT_INFO]


def test_reader_resyncs_after_corrupt_frame():
    good = manager_info().encode()
    bad = bytearray(good)
    bad[4] ^= 0x55
    reader = FrameReader(Channel.MANAGER)
    frames = reader.feed(bytes(bad) + good)
    assert len(frames) == 1 and reader.errors


def test_as_version_report_parsing():
    # NOTIFY_PROPERTY with REPORT_MDE (0x0502), declared length 0x4C, opcode 0x0B, asVer at value[3].
    value = bytes([0x0B, 0x00, 0x00, 0x02]) + bytes(6)
    body = bytes([SmepOp.NOTIFY_PROPERTY]) + b"\x02\x05\x4C" + value
    frame = Frame(MsgId.SMEP_ENVELOPE, body, channel=Channel.SMEP)
    msg = smep.SmepMessage.from_frame(Frame.decode(frame.encode(), Channel.SMEP))
    assert smep.as_version_from_report(msg) == 2


def test_read_property_encoding():
    f = smep.read_property(SmepProperty.STATE_NUM_OF_BONDED_DEVICES)
    assert f.payload == bytes([SmepOp.READ_PROPERTY, 0x24, 0x02])


def test_multipoint_info():
    info = MultipointInfo.decode(bytes([1, 1, 0, 0, 3]))
    assert info.supported and not info.one_device
    assert info.streaming == StreamingMask.A2DP_MUSIC | StreamingMask.HFP_CALL


# REPORT_MDE pushed by a Galaxy Buds3 Pro (R630XXU0AZG2) right after this host
# wrote asVer=2, with a Windows PC and a Galaxy phone connected. The two address
# suffixes are replaced with placeholders (…AA:01 and …BB:02).
BUDS3PRO_REPORT = bytes.fromhex(
    "0b0080020100000001 1e00"
    "ffffffffaa01010241001500000000000000000000000400000000000000"
    "ffffffffbb0202024000000000000000f0b4001e1b000000000000000000"
    "003aefc76a".replace(" ", ""))


def test_mde_report_peer_table():
    report = smep.MdeReport.decode(BUDS3PRO_REPORT)
    assert report.as_ver == 2
    assert [(p.address_suffix, p.slot, p.as_ver, p.flags) for p in report.peers] == [
        ("AA:01", 1, 2, 0x41),
        ("BB:02", 2, 2, 0x40),
    ]
    assert report.peers[0].matches("00:11:22:33:AA:01")
    assert report.peers[1].account_hash == b"\xff" * 4


def test_mde_report_from_notify_frame():
    body = bytes([SmepOp.NOTIFY_PROPERTY]) + b"\x02\x05" + bytes([len(BUDS3PRO_REPORT)]) + BUDS3PRO_REPORT
    msg = smep.SmepMessage.from_frame(Frame(MsgId.SMEP_ENVELOPE, body, channel=Channel.SMEP))
    assert len(smep.mde_report_from(msg).peers) == 2
    assert smep.as_version_from_report(msg) == 2


def test_group_read_response():
    # READ reply for group 0x0200: echoed group key, then records (Buds3 Pro).
    body = bytes([SmepOp.READ_PROPERTY]) + bytes.fromhex("0002" "010201" "08" "1f020102")
    msg = smep.SmepMessage.from_frame(Frame(MsgId.SMEP_ENVELOPE, body, channel=Channel.SMEP))
    assert [(p.name, p.value) for p in msg.properties()] == [("STATE_MODEL", b"\x08"), ("STATE_CONN_COUNT", b"\x02")]


def test_single_read_response():
    body = bytes([SmepOp.READ_PROPERTY]) + bytes.fromhex("010404" "2eff7500")
    msg = smep.SmepMessage.from_frame(Frame(MsgId.SMEP_ENVELOPE, body, channel=Channel.SMEP))
    [prop] = msg.properties()
    assert prop.key == SmepProperty.DESCRIPTION_EIR_MANU_DATA and prop.value == bytes.fromhex("2eff7500")


@pytest.mark.parametrize("raw,seq", [
    # Real frames from Buds3 Pro and from Samsung's own Windows app log.
    ("FC0810014 51F020102C5C5CC", 0),
    ("FC0850014 51F020102C5C5CC", 1),
    ("FD06 50C2260101BA49DD", 1),
    ("FD0B C0770033010009090202 19F5DD", 3),
])
def test_sequence_bits(raw, seq):
    raw = bytes.fromhex(raw.replace(" ", ""))
    channel = Channel.SMEP if raw[0] == 0xFC else Channel.MANAGER
    assert Frame.decode(raw, channel).seq == seq


def test_samsung_host_ack():
    # The only frame Samsung's Windows quick-controls app sends: an ack of EXTENDED_STATUS_UPDATED.
    f = Frame.decode(bytes.fromhex("FD0410610 01B38DD".replace(" ", "")))
    assert f.msg_id == MsgId.EXTENDED_STATUS_UPDATED and f.response and f.payload == b"\x00"
    assert Frame(MsgId.EXTENDED_STATUS_UPDATED, b"\x00", response=True).encode() == f.raw
