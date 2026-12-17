#!/usr/bin/env bash
set -euo pipefail

LABEL="${1:-test}"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
RAW_LOG="logs/${TIMESTAMP}_${LABEL}_raw.log"

echo "[*] Capturing logcat to ${RAW_LOG} (background)..."
adb logcat -c
adb logcat -v threadtime > "${RAW_LOG}" 2>&1 &
LOGCAT_PID=$!
echo "${LOGCAT_PID}" > "logs/current_logcat.pid"

echo "[*] Logcat capture running with PID ${LOGCAT_PID}."
echo "[*] Run ./scripts/logcat-stop.sh to stop and generate filtered log."
