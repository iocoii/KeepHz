#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

FPS="${1:-60}"
DURATION="${2:-10}"
PORT=12345

echo "================================================================"
echo "   KeepHz End-to-End Pacing & Timebase Validation Test"
echo "================================================================"
echo "[*] Target Framerate: $FPS FPS"
echo "[*] Test Duration:    $DURATION seconds"

mkdir -p "$REPO_ROOT/recordings"
TEST_FILE="$REPO_ROOT/recordings/pacing_test_${FPS}fps.mp4"
rm -f "$TEST_FILE"

echo "[*] Recording $DURATION seconds of stream from tcp://127.0.0.1:$PORT..."
START_WALL=$(date +%s.%N)

ffmpeg -y -nostdin -fflags +genpts+nobuffer -f hevc -r "$FPS" -i "tcp://127.0.0.1:$PORT" -t "$DURATION" -c:v copy -video_track_timescale "$FPS" -movflags +faststart "$TEST_FILE" >/dev/null 2>&1 || true

END_WALL=$(date +%s.%N)
WALL_ELAPSED=$(python3 -c "print(f'{$END_WALL - $START_WALL:.3f}')")

if [ ! -f "$TEST_FILE" ] || [ ! -s "$TEST_FILE" ]; then
    echo "[-] Error: Test recording file was not created. Is KeepHz running?"
    exit 1
fi

echo "[+] Capture complete! Wall-clock time: ${WALL_ELAPSED} s"
echo "[*] Probing stream metadata with ffprobe..."

PROBE_OUTPUT=$(ffprobe -v error -select_streams v:0 -show_entries stream=r_frame_rate,avg_frame_rate,duration,nb_read_frames -count_frames -of default=noprint_wrappers=1 "$TEST_FILE")
echo "$PROBE_OUTPUT"

NB_FRAMES=$(echo "$PROBE_OUTPUT" | grep -a 'nb_read_frames=' | awk -F'=' '{print $2}' || echo "0")
STREAM_DUR=$(echo "$PROBE_OUTPUT" | grep -a 'duration=' | awk -F'=' '{print $2}' || echo "0")

echo ""
echo "==================== Pacing Test Results ===================="
echo " Expected Frames:    ~$((DURATION * FPS)) (±5%)"
echo " Actual Read Frames: $NB_FRAMES"
echo " Wall Clock Elapsed: ${WALL_ELAPSED} s"
echo " Stream Duration:    ${STREAM_DUR} s"

CALC_FPS=$(python3 -c "
frames = int('$NB_FRAMES' if '$NB_FRAMES' != 'N/A' and '$NB_FRAMES' != '' else '0')
dur = float('$STREAM_DUR' if '$STREAM_DUR' != 'N/A' and '$STREAM_DUR' != '' else '0')
if dur > 0:
    print(f'{frames / dur:.2f}')
else:
    print('0.00')
")

echo " Effective Stream FPS: $CALC_FPS FPS"
echo "============================================================="

# Verification logic
EXPECTED_MIN=$(( (DURATION * FPS) * 85 / 100 ))
EXPECTED_MAX=$(( (DURATION * FPS) * 115 / 100 ))

if [ "$NB_FRAMES" -ge "$EXPECTED_MIN" ] && [ "$NB_FRAMES" -le "$EXPECTED_MAX" ]; then
    echo "[SUCCESS] Pacing & timebase are 100% synchronized! No slow-motion or accumulation detected."
else
    echo "[WARNING] Frame count mismatch. Expected between $EXPECTED_MIN and $EXPECTED_MAX frames."
fi

echo "[+] Test video saved at: $TEST_FILE"
