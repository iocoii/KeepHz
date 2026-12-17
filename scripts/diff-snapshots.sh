#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -ne 2 ]; then
    echo "Usage: $0 <snapshot_dir_1> <snapshot_dir_2>"
    exit 1
fi

DIR1="$1"
DIR2="$2"

echo "========================================================"
echo "DIFF ANALYSIS: $(basename "$DIR1") vs $(basename "$DIR2")"
echo "========================================================"

echo ""
echo "### 1. DISPLAY SETTINGS & STATE DIFF"
echo "--------------------------------------------------------"
diff -u <(grep -a -E 'DisplayDeviceInfo\{|mBaseDisplayInfo=|mOverrideDisplayInfo=|modeId|renderFrameRate' "$DIR1/dumpsys_display.txt" || true) \
        <(grep -a -E 'DisplayDeviceInfo\{|mBaseDisplayInfo=|mOverrideDisplayInfo=|modeId|renderFrameRate' "$DIR2/dumpsys_display.txt" || true) || echo "No DisplayDeviceInfo diffs"

echo ""
echo "### 2. SURFACEFLINGER ACTIVE MODES & REFRESH DIFF"
echo "--------------------------------------------------------"
diff -u <(grep -a -iE 'active mode|refresh-rate|refresh rate|current display mode|displayMode|renderRate' "$DIR1/dumpsys_surfaceflinger.txt" || true) \
        <(grep -a -iE 'active mode|refresh-rate|refresh rate|current display mode|displayMode|renderRate' "$DIR2/dumpsys_surfaceflinger.txt" || true) || echo "No SurfaceFlinger refresh diffs"

echo ""
echo "### 3. VIRTUAL DISPLAYS & MEDIAPROJECTION DIFF"
echo "--------------------------------------------------------"
diff -u <(grep -a -iE 'VirtualDisplay|MediaProjection|ProjectionInfo|DisplayDevice' "$DIR1/dumpsys_media_projection.txt" "$DIR1/dumpsys_display.txt" || true) \
        <(grep -a -iE 'VirtualDisplay|MediaProjection|ProjectionInfo|DisplayDevice' "$DIR2/dumpsys_media_projection.txt" "$DIR2/dumpsys_display.txt" || true) || echo "No MediaProjection diffs"

echo ""
echo "### 4. SETTINGS DIFF (SYSTEM / GLOBAL / SECURE)"
echo "--------------------------------------------------------"
diff -u <(cat "$DIR1/settings_system.txt" "$DIR1/settings_global.txt" "$DIR1/settings_secure.txt" | sort) \
        <(cat "$DIR2/settings_system.txt" "$DIR2/settings_global.txt" "$DIR2/settings_secure.txt" | sort) || echo "No settings diffs"

echo ""
echo "### 5. THERMAL & BATTERY DIFF"
echo "--------------------------------------------------------"
diff -u <(grep -a -iE 'mCurrentStatus|temperature|level|status' "$DIR1/dumpsys_thermalservice.txt" "$DIR1/dumpsys_battery.txt" || true) \
        <(grep -a -iE 'mCurrentStatus|temperature|level|status' "$DIR2/dumpsys_thermalservice.txt" "$DIR2/dumpsys_battery.txt" || true) || echo "No thermal diffs"

echo ""
echo "### 6. TOP ACTIVITIES DIFF"
echo "--------------------------------------------------------"
diff -u <(grep -a -E 'ACTIVITY|top-resumed' "$DIR1/dumpsys_activity_top.txt" || true) \
        <(grep -a -E 'ACTIVITY|top-resumed' "$DIR2/dumpsys_activity_top.txt" || true) || echo "No top activity diffs"

echo ""
echo "### 7. POWERGENIUS / HONOR SERVICES DIFF"
echo "--------------------------------------------------------"
diff -u "$DIR1/dumpsys_powergenius.txt" "$DIR2/dumpsys_powergenius.txt" | head -n 50 || echo "No powergenius diffs"
