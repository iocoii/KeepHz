#!/usr/bin/env bash
set -euo pipefail

if [ ! -f "logs/current_logcat.pid" ]; then
    echo "[-] No running logcat capture found."
    exit 1
fi

PID=$(cat "logs/current_logcat.pid")
if kill -0 "$PID" 2>/dev/null; then
    kill "$PID" || true
    echo "[*] Stopped logcat process $PID."
fi
rm -f "logs/current_logcat.pid"

LATEST_RAW=$(ls -t logs/*_raw.log 2>/dev/null | head -n 1)
if [ -n "$LATEST_RAW" ]; then
    FILTERED="${LATEST_RAW%_raw.log}_filtered.log"
    echo "[*] Filtering ${LATEST_RAW} -> ${FILTERED}..."
    grep -iE 'AGP|FrameRate|refresh|fps|display|SurfaceFlinger|MediaProjection|VirtualDisplay|record|screenrec|game|iaware|hnaps|thermal|SM8635|SM8|DisplayEngine|PG_|PowerKit|GUE|GameService' "${LATEST_RAW}" > "${FILTERED}" || true
    echo "[*] Filtered log saved to ${FILTERED} ($(wc -l < "${FILTERED}") lines)"
fi
