import struct
import sys

import pytest

from opensong.tray.icon import CONNECTED, ico_bytes, render
from opensong.tray.settings import Settings

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows tray app")


def test_clean_name():
    from opensong.tray.app import clean_name

    assert clean_name("Headphones (Alex's Buds3 Pro)") == "Alex's Buds3 Pro"
    assert clean_name("Headset (CMF Buds 2a Hands-Free)") == "CMF Buds 2a Hands-Free"
    assert clean_name("Plain Name") == "Plain Name"


def test_icon_is_valid_ico_with_png_entries():
    data = ico_bytes(CONNECTED, sizes=(16, 32, 256))
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind, count) == (0, 1, 3)
    for i in range(count):
        w, h, _, _, planes, bpp, size, offset = struct.unpack("<BBBBHHII", data[6 + 16 * i: 22 + 16 * i])
        assert data[offset:offset + 8] == b"\x89PNG\r\n\x1a\n"
        assert offset + size <= len(data)
    assert struct.unpack("<B", data[6 + 32:7 + 32])[0] == 0  # 256 px is stored as 0


def test_icon_has_shape_and_transparency():
    px = render(32, CONNECTED)
    alphas = px[3::4]
    assert 0 in alphas and 255 in alphas


def test_settings_roundtrip_and_unknown_keys(tmp_path):
    path = tmp_path / "tray.json"
    s = Settings(device="AA:BB:CC:DD:EE:FF", multipoint=False, galaxy={"AA:BB:CC:DD:EE:FF": True})
    s.save(path)
    assert Settings.load(path) == s
    path.write_text('{"device": "11:22:33:44:55:66", "future_option": 1}', encoding="utf-8")
    assert Settings.load(path).device == "11:22:33:44:55:66"
    path.write_text("not json", encoding="utf-8")
    assert Settings.load(path) == Settings()
