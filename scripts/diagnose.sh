#!/usr/bin/env bash
set -euo pipefail

DEVICE=$(adb devices | awk '$2 == "device" {print $1; exit}' || true)
if [ -z "$DEVICE" ]; then
    echo "[-] No authorized ADB device connected."
    exit 1
fi

MODEL=$(adb shell getprop ro.product.model 2>/dev/null | tr -d '\r' || true)
MODEL="${MODEL:-dispositivo HONOR}"
echo "================================================================"
echo "   $MODEL — Full Diagnostic Suite"
echo "================================================================"

echo "[*] Device ID: $DEVICE"
echo "[*] Model: $MODEL"
echo "[*] OS: MagicOS $(adb shell getprop ro.build.version.magic) (Android $(adb shell getprop ro.build.version.release))"
echo "[*] Build: $(adb shell getprop ro.build.display.id)"
echo "[*] SoC: $(adb shell getprop ro.soc.model) ($(adb shell getprop ro.board.platform))"
echo ""

echo "--- SurfaceFlinger Active Mode ---"
adb shell "dumpsys SurfaceFlinger" | grep -a -E 'activeFrameRateMode=|activeDisplayMode=|displayManagerPolicy=|peak-refresh-rate' | head -n 8

echo ""
echo "--- DisplayManager Devices ---"
adb shell "dumpsys display" | grep -E 'DisplayDeviceInfo\{'

echo ""
echo "--- Thermal Status ---"
adb shell "dumpsys thermalservice" | grep -E 'Thermal Status|battery|skin' | head -n 5

echo ""
echo "--- Proprietary HONOR Services ---"
for s in AGPService aps_service IAwareCMSService IAwareSdkService DisplayEngineExService powergenius; do
    echo "  - $s: $(adb shell service check $s)"
done

echo ""
echo "================================================================"
