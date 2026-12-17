#!/usr/bin/env python3
"""Parse Android display diagnostics and calculate aligned capture dimensions."""

import argparse
import json
import re
import sys


def parse_display_modes(text: str) -> dict:
    """Describe the primary internal panel, ignoring virtual/external displays.

    DisplayDeviceInfo reports the physical mode. Logical DisplayInfo can retain
    a 120 Hz override while the physical panel has already switched to 60 Hz.
    Unknown or unsupported formats return empty/None values, never a guessed Hz.
    """
    lines = text.splitlines()
    physical = [line for line in lines if "DisplayDeviceInfo{" in line
                and re.search(r"\btype\s+INTERNAL\b", line)]
    candidates = sorted(physical, key=lambda line: "FLAG_ALLOWED_TO_BE_DEFAULT_DISPLAY" not in line)
    if not candidates:
        candidates = [line for line in lines if "DisplayInfo{" in line
                      and re.search(r"\bdisplayId\s+0\b", line)
                      and re.search(r"\btype\s+INTERNAL\b", line)]
    result = {"modes": [], "active_mode_id": None, "active_mode": None,
              "max_refresh_rate": None}
    if not candidates:
        return result
    line = candidates[0]
    # Bracket depth matters: each mode also contains arrays (HDR, alternatives).
    start = re.search(r"\bsupportedModes\s*[= ]\s*\[", line)
    modes_text = ""
    if start:
        depth = 1
        end = start.end()
        while end < len(line) and depth:
            depth += (line[end] == "[") - (line[end] == "]")
            end += 1
        if depth == 0:
            modes_text = line[start.end():end - 1]
    modes = {}
    for entry in re.findall(r"\{([^{}]+)\}", modes_text):
        fields = dict(re.findall(r"\b(id|width|height|fps)\s*=\s*([0-9.]+)", entry))
        try:
            mode = {key: int(fields[key]) for key in ("id", "width", "height")}
            mode["fps"] = float(fields["fps"])
        except (KeyError, ValueError):
            continue
        if min(mode["width"], mode["height"], mode["fps"]) > 0:
            modes[mode["id"]] = mode
    result["modes"] = sorted(modes.values(), key=lambda mode: mode["id"])
    active = re.search(r"\b(?:modeId|mode)\s*[= ]\s*(\d+)", line)
    if active:
        result["active_mode_id"] = int(active[1])
        result["active_mode"] = modes.get(int(active[1]))
    if modes:
        result["max_refresh_rate"] = max(mode["fps"] for mode in modes.values())
    return result


def parse_wm_size(text: str) -> tuple[int, int] | None:
    """Use the override size when present, otherwise the physical wm size."""
    sizes = {}
    for kind, width, height in re.findall(
            r"(?im)^\s*(Physical|Override) size:\s*(\d+)\s*x\s*(\d+)\s*$", text):
        if int(width) > 0 and int(height) > 0:
            sizes[kind.lower()] = (int(width), int(height))
    return sizes.get("override", sizes.get("physical"))


def capture_size(wm_size: str) -> tuple[int, int]:
    """Landscape capture size: long edge capped at 1920, both edges rounded down to 16.

    Always landscape, whatever the panel's natural orientation: the games we
    capture run in landscape, and the mirrored content is letterboxed into the
    virtual display, so a portrait-sized display on a phone would shrink it.
    Never upscale; use the historical 1920x1200 fallback on unreadable input.
    """
    size = parse_wm_size(wm_size)
    if size is None:
        return 1920, 1200
    longest, shortest = max(size), min(size)
    # 1920x1200 is the size every MagicPad 2 measurement was taken with (panel
    # 3000x1920, 25:16). Keep it for any panel within 5% of 16:10, so automatic
    # sizing changes nothing there and only kicks in for different shapes (phones).
    if longest >= 1920 and abs(longest / shortest - 1.6) / 1.6 <= 0.05:
        return 1920, 1200
    limit = min(longest, 1920)
    aligned = (limit // 16 * 16, shortest * limit // longest // 16 * 16)
    return aligned if min(aligned) > 0 else (1920, 1200)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("modes", "capture-size"))
    args = parser.parse_args()
    text = sys.stdin.read()
    if args.command == "capture-size":
        print(*capture_size(text))
    else:
        print(json.dumps(parse_display_modes(text)))


if __name__ == "__main__":
    main()
