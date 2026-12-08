import pytest

from arena import config
from arena.protocol import ProtocolError, clean_color, clean_name, clean_room, parse, to_input


def test_parse_rejects_bad_messages():
    for raw in ["not json", "[]", '{"no_type": 1}', "x" * (config.MAX_MESSAGE_BYTES + 1)]:
        with pytest.raises(ProtocolError):
            parse(raw)


def test_clean_name():
    assert clean_name("<script>alert(1)</script>") == "scriptalert1scri"
    assert clean_name("") == "Player"
    assert clean_name("Robin_M") == "Robin_M"
    assert len(clean_name("a" * 50)) == 16


def test_clean_color_and_room():
    assert clean_color("#123456") == config.COLORS[0]
    assert clean_color(config.COLORS[2]) == config.COLORS[2]
    assert clean_room("abc12") == "ABC12"
    assert clean_room("../etc") is None
    assert clean_room("toolongroomcode") is None


def test_input_is_clamped_and_typed():
    inp = to_input({"u": True, "d": "yes", "sx": 99, "sy": "nan", "dash": 1})
    assert inp.up is True and inp.down is False and inp.dash is False
    assert inp.shoot_x == 1.0 and inp.shoot_y == 0.0
