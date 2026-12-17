#!/usr/bin/env python3
"""Extract real game presentation FPS and frame pacing from SurfaceFlinger timestats."""

import argparse
import json
import re
from pathlib import Path


def value(section: str, key: str):
    match = re.search(rf"^{re.escape(key)}\s*=\s*([^\n]+)", section, re.MULTILINE)
    return match.group(1).strip() if match else None


def number(section: str, key: str):
    raw = value(section, key)
    match = re.search(r"-?[0-9]+(?:\.[0-9]+)?", raw or "")
    return float(match.group(0)) if match else 0.0


def histogram(section: str):
    match = re.search(
        r"^present2present histogram is as below:\s*\n([^\n]+)",
        section,
        re.MULTILINE,
    )
    if not match:
        return []
    return [(int(ms), int(count)) for ms, count in re.findall(r"(\d+)ms=(\d+)", match.group(1))]


def percentile(pairs, fraction):
    total = sum(count for _, count in pairs)
    if not total:
        return None
    target = total * fraction
    seen = 0
    for milliseconds, count in sorted(pairs):
        seen += count
        if seen >= target:
            return milliseconds
    return pairs[-1][0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path")
    parser.add_argument("--package", default="com.activision.callofduty.shooter")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    text = Path(args.path).read_text(encoding="utf-8", errors="ignore")
    candidates = []
    for section in re.split(r"(?=^displayRefreshRate\s*=)", text, flags=re.MULTILINE):
        if args.package not in section or "layerName" not in section:
            continue
        try:
            frames = int(value(section, "totalFrames") or 0)
        except ValueError:
            frames = 0
        candidates.append((frames, section))
    if not candidates:
        raise SystemExit("no matching SurfaceFlinger layer for " + args.package)

    _, section = max(candidates, key=lambda item: item[0])
    pairs = histogram(section)
    total_hist = sum(count for _, count in pairs)
    result = {
        "layer": value(section, "layerName"),
        "display_refresh_hz": number(section, "displayRefreshRate"),
        "render_rate_hz": number(section, "renderRate"),
        "average_fps": number(section, "averageFPS"),
        "total_frames": int(value(section, "totalFrames") or 0),
        "dropped_frames": int(value(section, "droppedFrames") or 0),
        "p50_ms": percentile(pairs, 0.50),
        "p90_ms": percentile(pairs, 0.90),
        "p95_ms": percentile(pairs, 0.95),
        "p99_ms": percentile(pairs, 0.99),
    }
    for threshold in (10, 12, 16, 20):
        result[f"over_{threshold}ms_pct"] = (
            100.0 * sum(count for ms, count in pairs if ms > threshold) / total_hist
            if total_hist
            else None
        )

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            "game_fps={average_fps:.3f} display={display_refresh_hz:.0f}Hz "
            "render={render_rate_hz:.0f}Hz frames={total_frames} dropped={dropped_frames} "
            "p50={p50_ms}ms p90={p90_ms}ms p95={p95_ms}ms p99={p99_ms}ms".format(**result)
        )


if __name__ == "__main__":
    main()
