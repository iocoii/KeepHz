#!/usr/bin/env bash
set -euo pipefail

echo "=========================================================="
echo "Watching Display & Refresh Rate in real time (Ctrl+C to stop)"
echo "=========================================================="

while true; do
    TS=$(date +"%T.%3N")
    INFO=$(adb shell dumpsys display | grep -E 'mOverrideDisplayInfo=|DisplayDeviceInfo\{' | head -n 1)
    MODE_ID=$(echo "$INFO" | grep -o 'modeId [0-9]*' || echo "$INFO" | grep -o 'mode [0-9]*' || echo "mode unknown")
    RENDER_FPS=$(echo "$INFO" | grep -o 'renderFrameRate [0-9.]*' || echo "fps unknown")
    VIRTUAL_DISP=$(adb shell dumpsys display | grep -i 'VirtualDisplay' | head -n 1 || echo "")
    THERMAL=$(adb shell dumpsys thermalservice | grep 'mCurrentStatus' || echo "")
    
    if [ -n "$VIRTUAL_DISP" ]; then
        V_STATUS="[VIRTUAL DISPLAY ACTIVE]"
    else
        V_STATUS="[No VirtualDisplay]"
    fi
    
    echo "[$TS] $MODE_ID | $RENDER_FPS | $V_STATUS | $THERMAL"
    sleep 1
done
