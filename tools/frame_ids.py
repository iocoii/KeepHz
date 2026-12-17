#!/usr/bin/env python3
"""Measure delivered frame cadence and distinct source IDs in a KeepHz test clip."""

import argparse
import json
import math
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile

# Normalised sampling grid: the pattern draws its two 20-cell rows at these fractions of the
# viewport, so any capture that preserves the whole frame works without a crop, whatever its
# resolution or letterboxing. 400x200 keeps each cell 10x24 pixels wide after scaling.
WIDTH, HEIGHT = 400, 200
SPAN, STEP = 0.5, 0.025
ROWS = (0.35, 0.65)


def marker_id(frame):
    rows = []
    for fraction in ROWS:
        y = round(fraction * HEIGHT)
        bits = []
        for i in range(20):
            x = round((0.5 - SPAN / 2 + (i + 0.5) * STEP) * WIDTH)
            samples = [frame[(y + dy) * WIDTH + x + dx]
                       for dy in (-2, 0, 2) for dx in (-2, 0, 2)]
            if max(samples) <= 56:
                bits.append(0)
            elif min(samples) >= 200:
                bits.append(1)
            else:
                return None
        rows.append(bits)
    a, b = rows
    if a[:2] != [1, 0] or a[-2:] != [0, 1] or any(x == y for x, y in zip(a, b)):
        return None
    value = bit = 0
    for gray in a[2:-2]:
        bit ^= gray
        value = (value << 1) | bit
    return value


def measure(pts, ids, target=120):
    if len(pts) != len(ids) or len(pts) < 2 or not all(map(math.isfinite, pts)):
        raise ValueError('need matching decoded frames and at least two finite original PTS')
    intervals = [b - a for a, b in zip(pts, pts[1:])]
    if min(intervals) <= 0:
        raise ValueError('PTS must increase strictly in presentation order')
    elapsed = pts[-1] - pts[0]
    valid = [value for value in ids if value is not None]
    repeats = advances = gaps = reversals = 0
    for a, b in zip(valid, valid[1:]):
        delta = (b - a) & 65535
        if delta == 0:
            repeats += 1
        elif delta < 32768:
            advances += 1
            gaps += delta - 1
        else:
            reversals += 1
    p95 = sorted(intervals)[math.ceil(len(intervals) * 0.95) - 1]
    invalid = len(ids) - len(valid)
    distinct_rate = advances / elapsed if valid and not reversals else None
    # Without a continuous valid counter any classification is inconclusive, not a pass.
    accepted = bool(not invalid and not reversals and elapsed >= 10 and
                    distinct_rate is not None and 0.99 * target <= distinct_rate <= 1.01 * target and
                    repeats / len(intervals) <= 0.01 and p95 <= 1.25 / target and
                    max(intervals) <= 2.5 / target)
    return {
        'schema_version': 1, 'target_fps': target, 'duration_pts_s': round(elapsed, 6),
        'decoded_frames': len(pts), 'decoded_fps': round(len(intervals) / elapsed, 3),
        'valid_ids': len(valid), 'invalid_ids': invalid, 'repeated_ids': repeats,
        'forward_id_changes': advances, 'skipped_id_values': gaps, 'reversed_ids': reversals,
        'observed_source_id_fps_lower_bound': None if distinct_rate is None else round(distinct_rate, 3),
        'pts_interval_ms': {'median': round(statistics.median(intervals) * 1000, 3),
                            'p95': round(p95 * 1000, 3), 'max': round(max(intervals) * 1000, 3)},
        'passes_capture_gate': accepted,
    }


def run_tools(path, crop):
    for name in ('ffmpeg', 'ffprobe'):
        if shutil.which(name) is None:
            raise ValueError(f'{name} is required on PATH')
    metadata = subprocess.run(
        ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_frames',
         '-show_entries', 'frame=pts_time', '-of', 'json', str(path)],
        check=True, capture_output=True, text=True)
    if metadata.stderr.strip():
        raise ValueError(f'ffprobe decode error: {metadata.stderr.strip()}')
    pts = [float(frame.get('pts_time', 'nan')) for frame in json.loads(metadata.stdout).get('frames', [])]
    vf = f'scale={WIDTH}:{HEIGHT}:flags=area,format=gray'
    if crop:
        x, y, w, h = crop
        vf = f'crop={w}:{h}:{x}:{y}:exact=1,{vf}'
    command = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(path),
               '-map', '0:v:0', '-vf', vf, '-fps_mode', 'passthrough',
               '-c:v', 'rawvideo', '-threads:v', '1', '-f', 'rawvideo', 'pipe:1']
    ids = []
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=errors) as proc:
        while frame := proc.stdout.read(WIDTH * HEIGHT):
            if len(frame) != WIDTH * HEIGHT:
                raise ValueError('truncated decoded frame')
            ids.append(marker_id(frame))
        if proc.wait():
            errors.seek(0)
            raise ValueError(f'FFmpeg decode error: {errors.read().decode(errors="replace").strip()}')
    return pts, ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('video', type=Path, help='local original clip; not retimed, upsampled or interpolated')
    parser.add_argument('--target', type=int, default=120)
    parser.add_argument('--crop', nargs=4, type=int, metavar=('X', 'Y', 'W', 'H'),
                        help='exact pixel rectangle of the pattern viewport (if letterboxed)')
    parser.add_argument('--require-pass', action='store_true', help='exit 2 when the capture gate does not pass')
    args = parser.parse_args()
    if args.target <= 0 or not args.video.is_file():
        parser.error('expected a positive target and an existing local video file')
    if args.crop and (min(args.crop) < 0 or min(args.crop[2:]) < 1):
        parser.error('crop coordinates must be nonnegative and dimensions positive')
    try:
        pts, ids = run_tools(args.video.resolve(), args.crop)
        result = measure(pts, ids, args.target)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        print(f'frame_ids: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, allow_nan=False))
    return 2 if args.require_pass and not result['passes_capture_gate'] else 0


if __name__ == '__main__':
    sys.exit(main())
