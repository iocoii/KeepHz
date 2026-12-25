import json
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "tools/keephz_ui"
NODE = shutil.which("node")


def test_ui_has_no_preselected_cod_package_and_defaults_to_all_audio():
    html = (UI / "index.html").read_text(encoding="utf-8")
    script = (UI / "app.js").read_text(encoding="utf-8")
    for source in (html, script):
        assert "callofduty" not in source.lower()
        assert "cod mobile" not in source.lower()
        assert "activision" not in source.lower()
    assert 'name="audio-mode" value="all" checked' in html
    assert '<div id="audio-single" hidden>' in html
    assert 'value="com.activision' not in html
    assert 'id="game-package" type="text" value=""' in html
    assert 'placeholder="com.example.game"' in html
    assert "Use app currently open on device" in html
    assert "All device audio" in html and "Single app (isolated audio)" in html


def test_ui_quality_presets_are_accessible_cards_not_a_select():
    html = (UI / "index.html").read_text(encoding="utf-8")
    assert "<select" not in html
    for label, value in [("Cool", "30:4000000"), ("Balanced", "60:10000000"), ("Max", "120:30000000")]:
        assert label in html
        assert f'name="preset" value="{value}"' in html
    assert "30 FPS · 4 Mbps" in html and "60 FPS · 10 Mbps" in html and "120 FPS · 30 Mbps" in html
    assert 'name="preset" value="60:10000000" checked' in html
    assert 'role="radiogroup"' in html
    assert "Long sessions, lowest heat" in html
    assert "Short clips, high heat" in html
    assert "Recommended for most games" in html
    assert 'id="audio-gain"' in html


def test_ui_recordings_folder_and_stale_device_text():
    html = (UI / "index.html").read_text(encoding="utf-8")
    script = (UI / "app.js").read_text(encoding="utf-8")
    assert "Recordings folder" in html
    assert 'id="recordings-path"' in html
    assert "Open folder" in html
    assert 'id="last-saved"' in html
    assert 'id="rec-badge"' in html and 'id="rec-timer"' in html and 'id="rec-size"' in html
    assert "Last saved: " in script
    assert "Last seen: " in script
    assert "MagicPad 2" in html and "HONOR 200 Pro" in html and "quick smoke test" in html


def test_chart_with_zero_and_one_samples_and_gaps():
    if not NODE:
        pytest.skip("Node.js is not installed; chart logic test requires node")
    script = r"""
const path = process.argv[1];
const chart = require(path);
const colors = {muted:'#000', line:'#111', game:'#2', capture:'#3', skin:'#4', battery:'#5', cpu:'#6'};
function canvas() {
  const arcs = [];
  const calls = [];
  const ctx = new Proxy({}, {
    get(target, prop) {
      if (prop in target) return target[prop];
      return (...args) => { calls.push([prop, ...args]); };
    },
    set(target, prop, value) { target[prop] = value; return true; }
  });
  return {
    arcs, calls,
    getBoundingClientRect: () => ({width: 600, height: 160}),
    getContext: () => new Proxy(ctx, {
      get(target, prop) {
        if (prop === 'arc') return (...args) => { arcs.push(args); };
        return target[prop];
      }
    })
  };
}
const now = 1000;
const empty = chart.chartModel([], now - 600, now);
const one = chart.chartModel([{timestamp: now - 20, hz: 120}], now - 600, now);
const gap = chart.seriesSegments(
  [{timestamp: now - 30, hz: 120}, {timestamp: now - 20, hz: 120}, {timestamp: now - 19, hz: 120}],
  'hz', 144, t => t, v => v, 5);
const old = chart.chartModel([{timestamp: now - 700, hz: 120}], now - 600, now);
const c0 = canvas();
const m0 = chart.drawChart(c0, [], now, colors);
const c1 = canvas();
const m1 = chart.drawChart(c1, [{timestamp: now - 20, game_fps: 120}], now, colors);
console.log(JSON.stringify({
  empty: empty.hasData, one: one.hasData, old: old.hasData, oneMaxRate: one.maxRate,
  oneMaxTemp: one.maxTemperature, segmentLengths: gap.map(s => s.length),
  drawEmptyHasData: m0 && m0.hasData, drawOneHasData: m1 && m1.hasData,
  arcsEmpty: c0.arcs.length, arcsOne: c1.arcs.length
}));
"""
    result = subprocess.run([NODE, "-e", script, str(UI / "chart.js")], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data == {
        "empty": False, "one": True, "old": False, "oneMaxRate": 144, "oneMaxTemp": 70,
        "segmentLengths": [1, 2], "drawEmptyHasData": False, "drawOneHasData": True,
        "arcsEmpty": 0, "arcsOne": 2,
    }


def test_chart_is_served_without_inline_scripts():
    server = (UI / "server.py").read_text(encoding="utf-8")
    assert "'/chart.js'" in server
    html = (UI / "index.html").read_text(encoding="utf-8")
    assert '<script src="/chart.js" defer></script>' in html
    # Content-Security-Policy allows only same-origin scripts: no inline JS in the page.
    assert "<script>" not in html


def test_ui_explains_capture_state_and_where_recordings_go():
    html = (UI / "index.html").read_text(encoding="utf-8")
    script = (UI / "app.js").read_text(encoding="utf-8")
    assert 'id="status-banner"' in html and 'id="status-title"' in html and 'id="status-detail"' in html
    assert "KeepHz is idle" in script and "Capture engine running" in script
    assert "Recording" in script and "Preview open" in script
    assert "Start the engine first" in html
    assert "keephz_&lt;date&gt;_&lt;time&gt;_&lt;fps&gt;fps.mp4" in html
    assert 'id="screen-button"' in html and 'id="screen-image"' in html
    assert "Show tablet screen" in html and "does not start another capture on the tablet" in html
    assert "Start the engine first; Preview and Record attach to it." in script
    assert "/api/screen" in script and "/api/screen/frame" in script
    assert "runtime/ffmpeg" in script or "FFmpeg is not available" in script


def run_chart(script):
    if not NODE:
        pytest.skip("Node.js is not installed; chart logic test requires node")
    result = subprocess.run([NODE, "-e", "const chart = require(process.argv[1]);" + script, str(UI / "chart.js")],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_refresh_strip_never_hides_a_drop_and_leaves_gaps_unknown():
    data = run_chart(r"""
const now = 10000;
const at = (ago, hz, engine_running = true) => ({timestamp: now - ago, hz, engine_running});
// Ten slots of 60 s. The drop shares its slot with good readings; the first slots have none.
const slots = chart.refreshSlots([at(150, 120), at(145, 60), at(135, 120), at(5, 120)], now, 10);
console.log(JSON.stringify(slots.map(slot => slot && slot.hz)));
""")
    assert data == [None, None, None, None, None, None, None, 60, None, 120]


def test_drop_summary_counts_runs_only_while_capturing():
    data = run_chart(r"""
const now = 10000;
const at = (ago, hz, engine_running = true) => ({timestamp: now - ago, hz, engine_running});
console.log(JSON.stringify([
  chart.dropSummary([], now),
  chart.dropSummary([at(50, 120), at(45, 60), at(40, 60), at(35, 120), at(30, 90), at(25, 120)], now),
  chart.dropSummary([at(50, 60, false), at(45, 60, null)], now),
  chart.dropSummary([at(700, 60), at(10, 120)], now)
]));
""")
    assert data == [
        {"readings": 0, "drops": 0, "lowest": None},
        {"readings": 6, "drops": 2, "lowest": 60},
        {"readings": 0, "drops": 0, "lowest": None},
        {"readings": 1, "drops": 0, "lowest": None},
    ]


def test_page_has_every_element_the_script_uses():
    import re
    html = (UI / "index.html").read_text(encoding="utf-8")
    script = (UI / "app.js").read_text(encoding="utf-8")
    ids = re.findall(r'id="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    assert set(re.findall(r'(?:\$|text)\("([^"]+)"', script)) <= set(ids)
    # The Content-Security-Policy blocks inline styles.
    assert "style=" not in html
