#!/usr/bin/env bash
set -euo pipefail

mkdir -p results/race_condition

echo "=========================================================="
echo "Running Race Condition Investigation: Capture Start/Stop"
echo "=========================================================="

for i in $(seq 1 5); do
    echo ""
    echo "----------------------------------------------------------"
    echo "[*] ITERATION $i / 5"
    echo "----------------------------------------------------------"

    # Ensure COD is in foreground
    adb shell "am start -n com.activision.callofduty.shooter/com.tencent.tmgp.cod.CODMainActivity" >/dev/null 2>&1 || true
    sleep 1

    # Check baseline refresh
    SF_BEFORE=$(adb shell "dumpsys SurfaceFlinger" | grep -a 'activeFrameRateMode=' | head -n 1)
    echo "[Before Capture] $SF_BEFORE"

    # Start logcat
    adb logcat -c
    LOG_FILE="results/race_condition/run_${i}.log"
    adb logcat -v threadtime > "${LOG_FILE}" 2>&1 &
    LOG_PID=$!

    # Start scrcpy stream for 2 seconds
    echo "[*] Starting capture..."
    DISPLAY=:0 tools/scrcpy-linux-x86_64-v4.1/scrcpy --max-fps=120 --video-codec=h265 --video-encoder=c2.qti.hevc.encoder >/dev/null 2>&1 &
    SCRCPY_PID=$!
    sleep 2

    SF_DURING=$(adb shell "dumpsys SurfaceFlinger" | grep -a 'activeFrameRateMode=' | head -n 1)
    echo "[During Capture] $SF_DURING"

    # Stop capture gracefully with SIGTERM
    echo "[*] Stopping capture (SIGTERM)..."
    kill -15 $SCRCPY_PID 2>/dev/null || true
    wait $SCRCPY_PID 2>/dev/null || true
    sleep 2

    # Stop logcat
    kill -15 $LOG_PID 2>/dev/null || true

    # Check state after stop
    SF_AFTER=$(adb shell "dumpsys SurfaceFlinger" | grep -a 'activeFrameRateMode=' | head -n 1)
    POLICY_AFTER=$(adb shell "dumpsys SurfaceFlinger" | grep -a 'displayManagerPolicy=' | head -n 1)

    echo "[After Stop] $SF_AFTER"
    echo "  Policy: $POLICY_AFTER"

    if echo "$SF_AFTER" | grep -q "120.00 Hz"; then
        echo "[+] RESULT: CASE ALPHA -> Returned to 120 Hz successfully!"
        STATUS="ALPHA_120"
    else
        echo "[-] RESULT: CASE BETA -> STUCK at 60 Hz!"
        STATUS="BETA_60"
    fi

    # Save state dump
    adb shell "dumpsys display" > "results/race_condition/run_${i}_${STATUS}_display.txt"
    adb shell "dumpsys SurfaceFlinger" > "results/race_condition/run_${i}_${STATUS}_sf.txt"
    adb shell "dumpsys AGPService" > "results/race_condition/run_${i}_${STATUS}_agp.txt"
done
