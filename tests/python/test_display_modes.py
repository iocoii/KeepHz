from pathlib import Path

import pytest

from tools.display_modes import capture_size, parse_display_modes, parse_wm_size


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures"
# Sanitised single-line excerpts of real MagicPad 2 dumps (uniqueId replaced by local:0).
# The full device dumps are deliberately not published: they are not needed to pin the parser.
MAGICPAD = sorted(FIXTURES.glob("magicpad2_*.txt"))
PHONE = FIXTURES / "phone_dumpsys_display.txt"


@pytest.fixture
def phone_dump():
    return PHONE.read_text()


@pytest.mark.parametrize("path", MAGICPAD, ids=lambda path: path.stem)
def test_real_magicpad_snapshots(path):
    result = parse_display_modes(path.read_text())
    assert len(result["modes"]) == 4
    assert {(mode["width"], mode["height"]) for mode in result["modes"]} == {(1920, 3000)}
    assert sorted(mode["fps"] for mode in result["modes"]) == pytest.approx([60, 90, 120, 144])
    assert result["max_refresh_rate"] == pytest.approx(144, abs=0.001)
    # The logical override stays at 120 in both of these real 60 Hz captures.
    recording = path.stem.endswith("60_recording")
    assert result["active_mode_id"] == (1 if recording else 3)
    assert result["active_mode"]["fps"] == pytest.approx(60 if recording else 120, abs=0.001)


def test_synthetic_portrait_phone(phone_dump):
    result = parse_display_modes(phone_dump)
    assert [mode["fps"] for mode in result["modes"]] == [60, 90, 120]
    assert result["active_mode"] == {"id": 3, "width": 1224, "height": 2700, "fps": 120.0}
    assert result["max_refresh_rate"] == 120


def test_virtual_display_does_not_contaminate_modes(phone_dump):
    virtual = phone_dump.replace("type INTERNAL", "type VIRTUAL").replace("120.0", "240.0")
    result = parse_display_modes(virtual + phone_dump)
    assert result["max_refresh_rate"] == 120
    assert parse_display_modes(virtual)["modes"] == []


def test_logical_internal_fallback(phone_dump):
    logical = phone_dump.replace('DisplayDeviceInfo{"Built-in": uniqueId="local:0",',
                                 'mBaseDisplayInfo=DisplayInfo{"Built-in", displayId 0,')
    logical = logical.replace("modeId 3", "mode 3")
    assert parse_display_modes(logical)["active_mode"]["fps"] == 120


def test_unknown_active_mode_is_not_guessed(phone_dump):
    result = parse_display_modes(phone_dump.replace("modeId 3", "modeId 99"))
    assert result["active_mode_id"] == 99
    assert result["active_mode"] is None
    assert result["max_refresh_rate"] == 120


@pytest.mark.parametrize("dump", ["", "Permission Denial: can't dump display", "unrecognized format"])
def test_unavailable_display(dump):
    assert parse_display_modes(dump) == {
        "modes": [], "active_mode_id": None, "active_mode": None, "max_refresh_rate": None}


@pytest.mark.parametrize(("wm", "expected"), [
    ("Physical size: 2560x1600", (1920, 1200)),
    ("Physical size: 1920x3000", (1920, 1200)),  # MagicPad 2 panel: keep the measured size
    ("Physical size: 1224x2700", (1920, 864)),
    ("Physical size: 2700x1224", (1920, 864)),
    ("Physical size: 1280x800", (1280, 800)),
    ("Physical size: 1080x1920", (1920, 1072)),
    ("Physical size: 2560x1600\r\nOverride size: 1280x800\r\n", (1280, 800)),
    ("Override size: 2560x1600\nPhysical size: 1224x2700", (1920, 1200)),
    ("Physical size: 0x1600", (1920, 1200)),
    ("Physical size: 1x1", (1920, 1200)),
    ("wm: service unavailable", (1920, 1200)),
    ("", (1920, 1200)),
])
def test_capture_size(wm, expected):
    assert capture_size(wm) == expected
    assert all(edge % 16 == 0 for edge in capture_size(wm))


def test_wm_override_wins():
    assert parse_wm_size("Physical size: 2560x1600\nOverride size: 1920x1200") == (1920, 1200)
