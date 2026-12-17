import shutil
import subprocess
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from frame_ids import HEIGHT, ROWS, SPAN, STEP, WIDTH, marker_id, measure, run_tools


def marker(value):
    gray = value ^ (value >> 1)
    bits = [1, 0, *[(gray >> shift) & 1 for shift in range(15, -1, -1)], 0, 1]
    pixels = bytearray([51] * (WIDTH * HEIGHT))
    for row, fraction in enumerate(ROWS):
        top = round((fraction - 0.06) * HEIGHT)
        height = round(0.12 * HEIGHT)
        for y in range(top, top + height):
            for i, bit in enumerate(bits):
                left = round((0.5 - SPAN / 2 + i * STEP) * WIDTH)
                width = round(STEP * WIDTH)
                index = y * WIDTH + left
                pixels[index:index+width] = bytes([255 * (bit ^ row)]) * width
    return bytes(pixels)


@pytest.mark.parametrize('value', [0, 1, 128, 32768, 65535])
def test_gray_marker(value):
    assert marker_id(marker(value)) == value


def test_ambiguous_marker_rejected():
    pixels = bytearray(marker(123))
    # Grey out the centre of a sampled cell: neither black nor white, so the frame is invalid.
    y = round(ROWS[0] * HEIGHT)
    x = round((0.5 - SPAN / 2 + 0.5 * STEP) * WIDTH)
    for dy in (-2, 0, 2):
        for dx in (-2, 0, 2):
            pixels[(y + dy) * WIDTH + x + dx] = 128
    assert marker_id(pixels) is None


@pytest.mark.parametrize('divisor, expected', [(1, 120), (2, 60), (4, 30)])
def test_distinct_frames_and_wrap(divisor, expected):
    pts = [i / 120 for i in range(1441)]
    result = measure(pts, [(65000 + i // divisor) % 65536 for i in range(len(pts))])
    assert result['decoded_fps'] == 120
    assert result['observed_source_id_fps_lower_bound'] == expected
    assert result['passes_capture_gate'] == (divisor == 1)


def test_gaps_and_reversals():
    assert measure([0, .01, .02], [9, 12, 13])['skipped_id_values'] == 2
    assert measure([0, .01, .02], [9, 13, 12])['observed_source_id_fps_lower_bound'] is None
    assert not measure([0, .01, .02], [9, None, 12])['passes_capture_gate']
    for pts in ([0, 0], [1, 0], [0, float('nan')]):
        with pytest.raises(ValueError):
            measure(pts, [1, 2])


@pytest.mark.skipif(not all(map(shutil.which, ['ffmpeg', 'ffprobe'])), reason='requires FFmpeg and ffprobe')
@pytest.mark.parametrize('divisor', [1, 2])
def test_real_h264_decode(tmp_path, divisor):
    clip = tmp_path / 'fixture.mp4'
    command = ['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'gray',
               '-s', f'{WIDTH}x{HEIGHT}', '-framerate', '120', '-i', 'pipe:0',
               '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-threads', '2', str(clip)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as proc:
        for i in range(1321):
            proc.stdin.write(marker(i // divisor))
        proc.stdin.close()
        assert proc.wait() == 0
    pts, ids = run_tools(clip, None)
    assert len(pts) == 1321
    assert ids == [i // divisor for i in range(1321)]
    result = measure(pts, ids)
    assert result['decoded_fps'] == 120
    assert result['observed_source_id_fps_lower_bound'] == 120 / divisor
    assert result['passes_capture_gate'] == (divisor == 1)
