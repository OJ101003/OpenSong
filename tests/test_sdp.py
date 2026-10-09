import pytest

from opensong import sdp
from opensong.bt import normalize_address


@pytest.mark.parametrize("raw,channel", [
    # Real ProtocolDescriptorList attributes read from a Windows SDP cache.
    ("350c350319010035051900030802", 2),               # HFP, 8-bit lengths
    ("36000e3600031901003600051900030806", 6),         # vendor service, 16-bit lengths
    ("35113503190100350519000308133503190008", 19),    # OBEX: L2CAP, RFCOMM, OBEX
])
def test_rfcomm_channel(raw, channel):
    assert sdp.rfcomm_channel(bytes.fromhex(raw)) == channel


def test_no_rfcomm():
    # L2CAP only, PSM 0x19 (AVDTP)
    assert sdp.rfcomm_channel(bytes.fromhex("3506350419010009 0019".replace(" ", ""))) is None


def test_uuid128():
    raw = bytes([0x1C]) + bytes.fromhex("f8620674a1ed41aba8b9de9ad655729d")
    assert str(sdp.parse(raw)) == "f8620674-a1ed-41ab-a8b9-de9ad655729d"


def test_truncated():
    with pytest.raises(sdp.SdpError):
        sdp.parse(bytes.fromhex("350c3503"))


def test_normalize_address():
    assert normalize_address("a0b1c2d3e4f5") == "A0:B1:C2:D3:E4:F5"
    assert normalize_address("A0-B1-C2-D3-E4-F5") == "A0:B1:C2:D3:E4:F5"
    with pytest.raises(ValueError):
        normalize_address("12:34")
