#!/usr/bin/env python3
"""Rebuild the README drawings. The 30-minute strips come from the CSV files in results/, nothing is typed in by hand.

    python3 docs/images/build.py
"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FONT = "font-family=\"-apple-system,'Segoe UI',Inter,'Noto Sans',Helvetica,Arial,sans-serif\""
INK, MUTED, FAINT, DROP = "#ffffff", "#a8a8a8", "#3a3a3a", "#ff8a4c"
# results/BENCHMARK_20260831_200607.md: the first 391 s of that run are not gameplay.
WIFI_GAME_START = 391


def text(x, y, size, words, fill=INK, weight=400, anchor="start", extra=""):
    return f'<text x="{x}" y="{y}" {FONT} font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" {extra}>{words}</text>'


def svg(width, height, label, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-label="{label}">\n'
            f'<rect width="{width}" height="{height}" rx="22" fill="#000"/>\n' + "\n".join(body) + "\n</svg>\n")


def ticks(x0, bottom, tall, pitch, levels):
    """One tick per value. 120 Hz is full height and white, anything lower is shorter and orange, None is a dot."""
    out = []
    for i, hz in enumerate(levels):
        h = 3 if hz is None else tall * hz / 120
        fill = FAINT if hz is None else INK if hz >= 119 else DROP
        out.append(f'<rect x="{x0 + i * pitch:.1f}" y="{bottom - h:.1f}" width="{pitch * .6:.1f}" height="{h:.1f}" fill="{fill}"/>')
    return "".join(out)


def load(name, start=0):
    with open(ROOT / "results" / name, newline="") as f:
        rows = [(int(r["elapsed_s"]), float(r["display_hz"])) for r in csv.DictReader(f) if r["display_hz"]]
    return [(t - start, hz) for t, hz in rows if t >= start]


def share_at_120(rows):
    total = sum(b[0] - a[0] for a, b in zip(rows, rows[1:]))
    return 100 * sum(b[0] - a[0] for a, b in zip(rows, rows[1:]) if a[1] >= 119) / total


def slots(rows, count, length=1800):
    """The lowest reading in each slot, so a short drop is never averaged away."""
    out = []
    for i in range(count):
        inside = [hz for t, hz in rows if i * length / count <= t < (i + 1) * length / count]
        if not inside:  # between two readings the last one still holds, for up to 8 s
            inside = [hz for t, hz in rows if 0 <= i * length / count - t <= 8][-1:]
        out.append(min(inside) if inside else None)
    return out


def hero():
    x0, pitch, n, press = 64, 8, 134, 40
    cut = x0 + press * pitch - 3
    body = [
        text(60, 104, 76, "KeepHz", weight=750, extra='letter-spacing="-2.5"'),
        text(64, 146, 24, "Record an HONOR screen without losing 120 Hz. No root.", MUTED),
        text(64, 218, 19, "scrcpy, or the built-in recorder", weight=600),
        text(1136, 218, 19, "60 Hz", DROP, 600, "end"),
        ticks(x0, 292, 58, pitch, [120] * press + [60] * (n - press)),
        text(64, 344, 19, "KeepHz", weight=600),
        text(1136, 344, 19, "120 Hz", INK, 600, "end"),
        ticks(x0, 418, 58, pitch, [120] * n),
        f'<rect x="{cut}" y="228" width="2" height="204" fill="{MUTED}"/>',
        text(cut, 456, 17, "you press record", MUTED, anchor="middle"),
    ]
    return svg(1200, 484, "When you press record, scrcpy and the built-in recorder drop the panel from 120 to 60 Hz. KeepHz stays at 120.", body)


def panel():
    x0, pitch, n = 64, 6, 179
    body = []
    for k, (name, rows, end) in enumerate((
            ("On USB, with a fan behind the tablet", load("benchmark-20260831_213124.csv"), None),
            ("On Wi-Fi, no fan", load("benchmark-20260831_200607.csv", WIFI_GAME_START), "Too hot: 90 Hz until the test was stopped"))):
        top = 62 + k * 172
        levels = slots(rows, n)
        body.append(text(x0, top, 20, name, weight=600))
        body.append(text(1136, top, 20, f"{share_at_120(rows):.0f}% of the time at 120 Hz", MUTED, anchor="end"))
        body.append(ticks(x0, top + 104, 84, pitch, levels))
        if end:
            used = max(i for i, hz in enumerate(levels) if hz is not None) + 1
            body.append(text(x0 + used * pitch + 18, top + 62, 18, end, DROP))
    for minute in range(0, 31, 5):
        x = x0 + n * pitch * minute / 30
        body.append(text(round(x, 1), 374, 16, f"{minute} min" if minute else "0", MUTED, anchor="start" if minute == 0 else "end" if minute == 30 else "middle"))
    return svg(1200, 404, "Panel refresh during two recordings of the same game. With a fan it stays at 120 Hz for 96% of 30 minutes, with four drops. "
                          "Without, it falls to 90 Hz after about four minutes.", body)


if __name__ == "__main__":
    (HERE / "hero.svg").write_text(hero())
    (HERE / "panel.svg").write_text(panel())
    print(f'USB, fan: {share_at_120(load("benchmark-20260831_213124.csv")):.1f}% at 120 Hz')
    print(f'Wi-Fi, no fan: {share_at_120(load("benchmark-20260831_200607.csv", WIFI_GAME_START)):.1f}% at 120 Hz')
