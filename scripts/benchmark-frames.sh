#!/usr/bin/env bash
# One reproducible measurement: how many DISTINCT images per second does a capture path deliver,
# while the panel is (or is not) allowed to stay at its maximum refresh rate?
#
# Nothing in the pipeline is retimed, duplicated or interpolated: the device displays a Gray-coded
# frame counter, the capture carries it to this PC bit-exactly, and frame_ids.py reads the counter
# back from the decoded video. Encoded picture count and panel mode are read separately, so the
# three layers (panel / encoder / distinct content) can never be confused again.
#
#   ./scripts/benchmark-frames.sh --arm matrix        # every arm, back to back (start here)
#   ./scripts/benchmark-frames.sh --arm refresh       # bypass + explicit 120 Hz virtual display
#   ./scripts/benchmark-frames.sh --arm full          # bypass, legacy 60 Hz virtual display
#   ./scripts/benchmark-frames.sh --arm none          # control: neither lever
#
# Every arm writes results/frames/<stamp>-<arm>/ with the clip, the raw dumps and evidence.json.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ADB="${ADB:-adb}"
SECONDS_TO_RECORD=20
FPS=120
ARM=full
OUT_ROOT="$REPO_ROOT/results/frames"
HTTP_PORT=8199
PATTERN_URL_PATH=/pattern.html
SKIP_START=0

usage() {
    cat <<EOF
Usage: $0 [--arm refresh|full|noname|nogroup|none|matrix] [--seconds N] [--fps 120] [--out DIR] [--no-start]

  --arm       ablation arm: full (default), refresh (full + explicit 120 Hz virtual display),
              noname (no display-name whitelist), nogroup (no OWN_DISPLAY_GROUP),
              none (both off = control), matrix (all five)
  --seconds   capture length per arm (default 20)
  --fps       requested capture rate (default 120)
  --no-start  do not start/stop the engine; it must already be running at --fps
  --out       destination root (default results/frames)

Before running: connect the device over USB, enable USB debugging, and remove any screen
recorder, scrcpy or MediaProjection app. The script opens benchmark/pattern.html in the
device browser; leave that page fullscreen and undisturbed for every arm.
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --arm) ARM="$2"; shift 2 ;;
        --seconds) SECONDS_TO_RECORD="$2"; shift 2 ;;
        --fps) FPS="$2"; shift 2 ;;
        --out) OUT_ROOT="$2"; shift 2 ;;
        --no-start) SKIP_START=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "[-] unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

case "$ARM" in full|refresh|noname|nogroup|none|matrix) ;; *) echo "[-] bad --arm: $ARM" >&2; exit 2 ;; esac
[[ "$SECONDS_TO_RECORD" =~ ^[1-9][0-9]*$ ]] || { echo "[-] --seconds must be a positive integer" >&2; exit 2; }
[[ "$FPS" =~ ^[1-9][0-9]*$ ]] || { echo "[-] --fps must be a positive integer" >&2; exit 2; }
for tool in "$ADB" ffmpeg ffprobe python3; do
    command -v "$tool" >/dev/null 2>&1 || { echo "[-] missing tool: $tool" >&2; exit 2; }
done
[ "$("$ADB" get-state 2>/dev/null || true)" = "device" ] || { echo "[-] no authorised adb device" >&2; exit 2; }

STAMP="$(date +%Y%m%d_%H%M%S)"
HTTP_PID=""
cleanup() {
    [ -z "$HTTP_PID" ] || kill "$HTTP_PID" 2>/dev/null || true
    "$ADB" reverse --remove "tcp:$HTTP_PORT" >/dev/null 2>&1 || true
}
trap cleanup EXIT

preflight() {
    local model
    model=$("$ADB" shell getprop ro.product.model 2>/dev/null | tr -d '\r')
    echo "[*] device: ${model:-unknown}"
    echo "[*] contract: one thing changes per arm; everything else stays identical"
    if "$ADB" shell "ps -A -o NAME" 2>/dev/null | grep -qE 'com.honor.keephzapp'; then
        echo "[!] a MediaProjection capture app is running: it pins the panel to 60 Hz by itself" >&2
    fi
}

open_pattern() {
    # KEEPHZ_PATTERN_APP=<component>: native frame-ID source, for devices that cap the browser.
    if [ -n "${KEEPHZ_PATTERN_APP:-}" ]; then
        "$ADB" shell am start -n "$KEEPHZ_PATTERN_APP" --ei hz "$FPS" >/dev/null
        sleep 4
        return
    fi
    python3 -m http.server "$HTTP_PORT" --bind 127.0.0.1 --directory "$REPO_ROOT/benchmark" \
        >/dev/null 2>&1 &
    HTTP_PID=$!
    for _ in $(seq 1 30); do
        curl -fsS "http://127.0.0.1:$HTTP_PORT$PATTERN_URL_PATH" -o /dev/null 2>/dev/null && break
        sleep 0.2
    done
    # adb reverse keeps the page off the LAN: USB only, no firewall, no Wi-Fi dependency.
    "$ADB" reverse "tcp:$HTTP_PORT" "tcp:$HTTP_PORT" >/dev/null
    "$ADB" shell am start -a android.intent.action.VIEW -d \
        "http://127.0.0.1:$HTTP_PORT$PATTERN_URL_PATH" >/dev/null 2>&1 || true
    cat <<EOF

[*] On the device, tap "Start fullscreen frame test" and keep that page in the foreground.
    Leave the tablet untouched, plugged in, and below 35 °C for every arm.
    Press ENTER when the fullscreen counter is running.
EOF
    read -r _
}

panel_dump() { "$ADB" shell "dumpsys SurfaceFlinger" | grep -a -E 'activeFrameRateMode=|Pacesetter Display' || true; }
foreground() { "$ADB" shell "dumpsys window" | grep -a -m1 'mCurrentFocus' || true; }

run_arm() {
    local arm="$1" dir="$REPO_ROOT/results/frames/$STAMP-$1"
    local bypass="$arm" vd_refresh=0
    [ "$arm" = "refresh" ] && { bypass=full; vd_refresh="$FPS"; }
    mkdir -p "$dir"
    echo "[*] arm=$arm -> $dir"

    if [ "$SKIP_START" = "0" ]; then
        "$SCRIPT_DIR/keephz.sh" stop >/dev/null 2>&1 || true
        # The benchmark arm never registers 120 FPS with the vendor service: the bypass, not the
        # game manager, is what this experiment is about.
        GAME_PACKAGE=com.android.settings BYPASS="$bypass" VD_REFRESH="$vd_refresh" MODE=benchmark \
            "$SCRIPT_DIR/keephz.sh" start "$FPS" >/dev/null 2>&1
    fi
    sleep 2

    panel_dump > "$dir/panel_before.txt"
    foreground > "$dir/foreground.txt"

    # 2 s of lead-in lets the encoder settle, then exactly --seconds of measurement.
    ffmpeg -nostdin -v error -y -f mpegts -i "tcp://127.0.0.1:${OBS_PORT:-12347}?listen=0" \
        -t "$((SECONDS_TO_RECORD + 2))" -map 0:v:0 -c copy "$dir/clip.mkv" || true
    panel_dump > "$dir/panel_after.txt"
    "$ADB" shell "tail -c 200000 /data/local/tmp/keephz.log" > "$dir/engine.log" 2>/dev/null || true

    # A display whose aspect differs from the capture leaves black pillars; the analyser reads
    # cells as fractions of the picture, so cut them off (the pattern background is grey, not black).
    local crop
    crop=$(ffmpeg -nostdin -hide_banner -ss 1 -i "$dir/clip.mkv" -frames:v 30 \
        -vf cropdetect=limit=30:round=2:skip=0 -f null - 2>&1 | grep -o 'crop=[0-9:]*' | tail -1 || true)
    crop="${crop#crop=}"
    # shellcheck disable=SC2086
    python3 "$REPO_ROOT/tools/frame_ids.py" "$dir/clip.mkv" --target "$FPS" \
        ${crop:+--crop $(awk -F: '{print $3, $4, $1, $2}' <<<"$crop")} > "$dir/frame_ids.json" || true
    PYTHONPATH="$REPO_ROOT/tools" python3 - "$dir" "$arm" "$FPS" <<'PY'
import json, pathlib, re, subprocess, sys
folder, arm, fps = pathlib.Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
sys.path.insert(0, str(folder.parents[2] / 'tools'))
from keephz_ui.monitor import panel_hz
ids = json.loads((folder / 'frame_ids.json').read_text())
panels = [panel_hz(p.read_text()) for p in (folder / 'panel_before.txt', folder / 'panel_after.txt')]
probe = json.loads(subprocess.run(
    ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames', '-show_entries',
     'stream=nb_read_frames,avg_frame_rate', '-of', 'json', str(folder / 'clip.mkv')],
    capture_output=True, text=True).stdout or '{}')
stream = (probe.get('streams') or [{}])[0]
log = (folder / 'engine.log').read_text(errors='replace') if (folder / 'engine.log').exists() else ''
reported = [float(v) for v in re.findall(r'A/V Active:\s*([\d.]+) FPS', log)]
evidence = {
    'schema_version': 1, 'arm': arm, 'requested_fps': fps,
    'layers': {
        'panel_hz': [v for v in panels if v is not None],
        'encoded_pictures_per_s': ids.get('decoded_fps'),
        'encoder_self_reported_fps': reported[-1] if reported else None,
        'distinct_source_images_per_s': ids.get('observed_source_id_fps_lower_bound'),
        'distinct_source_images': ids.get('forward_id_changes'),
        'container_frames': int(stream.get('nb_read_frames') or 0),
    },
    'frame_ids': ids,
    'passes_capture_gate': bool(ids.get('passes_capture_gate')),
}
(folder / 'evidence.json').write_text(json.dumps(evidence, indent=2) + '\n')
print('[+] {}: panel={} Hz, encoded={} fps, distinct={} fps -> {}'.format(
    arm, evidence['layers']['panel_hz'],
    evidence['layers']['encoded_pictures_per_s'],
    evidence['layers']['distinct_source_images_per_s'],
    'PASS' if evidence['passes_capture_gate'] else 'FAIL'))
PY

    if [ "$SKIP_START" = "0" ]; then "$SCRIPT_DIR/keephz.sh" stop >/dev/null 2>&1 || true; fi
    cp "$dir/evidence.json" "$REPO_ROOT/results/frames/$STAMP-$arm.json"
}

preflight
open_pattern
if [ "$ARM" = "matrix" ]; then
    for level in refresh full noname nogroup none; do run_arm "$level"; sleep 3; done
else
    run_arm "$ARM"
fi

echo
echo "[+] Evidence written under $OUT_ROOT"
"$REPO_ROOT/tools/evidence_table.py" "$REPO_ROOT/results/frames/$STAMP-"*.json 2>/dev/null || true
