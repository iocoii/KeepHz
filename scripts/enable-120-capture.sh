#!/usr/bin/env bash
set -euo pipefail

DEVICE=$(adb devices | awk '$2 == "device" {print $1; exit}' || true)
if [ -z "$DEVICE" ]; then
    echo "[-] No authorized ADB device found. Collegare un dispositivo HONOR."
    exit 1
fi

echo "[+] Detected device: $DEVICE"
MODEL=$(adb shell getprop ro.product.model 2>/dev/null | tr -d '\r' || true)
MODEL="${MODEL:-dispositivo HONOR}"
BUILD=$(adb shell getprop ro.build.display.id)
echo "================================================================"
echo "   $MODEL — 120 FPS Gaming & Capture Pipeline"
echo "================================================================"
echo "[+] Model: $MODEL ($BUILD)"

mkdir -p config logs

# 1. Backup original state
ORIG_PEAK=$(adb shell settings get system peak_refresh_rate || echo "120")
ORIG_MIN=$(adb shell settings get system min_refresh_rate || echo "120")
cat <<EOF > config/original-values.txt
peak_refresh_rate=$ORIG_PEAK
min_refresh_rate=$ORIG_MIN
EOF
echo "[+] Original settings backed up to config/original-values.txt"

# 2. Configure Game Manager 120 FPS Intervention for COD Mobile
echo "[*] Applying Game Manager 120 FPS override for Call of Duty Mobile..."
adb shell "cmd game mode custom com.activision.callofduty.shooter" >/dev/null 2>&1 || true
adb shell "cmd game set --fps 120 com.activision.callofduty.shooter" >/dev/null 2>&1 || true

# 3. Apply proprietary HONOR AGPService 120 FPS grants
echo "[*] Registering 120 FPS profile in HONOR AGPService..."
adb shell "service call AGPService 251 s16 com.activision.callofduty.shooter i32 120" >/dev/null 2>&1 || true
adb shell "service call AGPService 154 i32 120" >/dev/null 2>&1 || true

FPS="${1:-120}"

# 4. Push and start KeepHz Engine (Hardware HEVC on Snapdragon 8s Gen 3)
echo "[*] Pushing KeepHz engine to tablet..."
adb push tools/keephz.jar /data/local/tmp/keephz.jar >/dev/null 2>&1

echo "[*] Setting up port forwarding (tcp:12345)..."
adb forward tcp:12345 tcp:12345

echo "[*] Launching KeepHz capture engine (1920x1200 @ ${FPS} FPS)..."
adb shell "CLASSPATH=/data/local/tmp/keephz.jar app_process /data/local/tmp com.honor.bypass.KeepHz 12345 1920 1200 ${FPS}" > logs/keephz.log 2>&1 &
STREAM_PID=$!
echo "$STREAM_PID" > logs/stream_server.pid

sleep 2

# Verify SurfaceFlinger refresh rate
SF_RATE=$(adb shell "dumpsys SurfaceFlinger" | grep -a 'activeFrameRateMode=' | head -n 1)
echo "[+] Active Display Mode: $SF_RATE"

echo ""
echo "================================================================"
echo " [SUCCESS] 120 FPS Capture Engine is RUNNING!"
echo "================================================================"
echo " To view the stream on PC at ultra-low latency & 120 FPS, run:"
echo ""
echo "   ffplay -fflags nobuffer -flags low_delay -framedrop -probesize 32 -analyzeduration 0 tcp://127.0.0.1:12345"
echo ""
echo " or with mpv:"
echo "   mpv --no-cache --untimed --no-correct-pts tcp://127.0.0.1:12345"
echo ""
echo " To restore all settings and stop the stream, run: ./scripts/restore.sh"
echo "================================================================"
