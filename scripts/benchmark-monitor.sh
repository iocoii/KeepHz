#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ADB_SERIAL="${1:?seriale ADB richiesto}"
CSV="${2:?percorso CSV richiesto}"
WATCH_PID="${3:-}"
SAMPLE_SECONDS="${SAMPLE_SECONDS:-5}"
ELAPSED_OFFSET="${ELAPSED_OFFSET:-0}"

if [ ! -s "$CSV" ]; then
  echo "elapsed_s,thermal_status,skin_c,battery_c,display_hz,cpu_max_c,gpu_max_c,battery_level,battery_temp_deci_c,current_now_ua,voltage_mv,wlan_rx_bytes,wlan_tx_bytes,encoder_fps,encoder_mbps,foreground_package,screen_brightness,charge_status,game_present_fps" > "$CSV"
fi
STARTED=$(date +%s)
while :; do
  if [ -n "$WATCH_PID" ] && ! kill -0 "$WATCH_PID" 2>/dev/null; then break; fi
  NOW=$(date +%s); ELAPSED=$((ELAPSED_OFFSET + NOW - STARTED))
  RAW=$(timeout 9 adb -s "$ADB_SERIAL" shell '
    echo __STATUS__
    dumpsys thermalservice | grep "Thermal Status:" | head -1
    echo __CURRENT_HAL__
    dumpsys thermalservice | sed -n "/Current temperatures from HAL:/,/Current cooling devices from HAL:/p" | grep -E "mName=skin|mName=battery|mName=CPU|mName=GPU"
    echo __DISPLAY__
    dumpsys SurfaceFlinger | grep "renderRate=" | head -1
    echo __BATTERY__
    dumpsys battery | grep -E "^  level:|^  temperature:|^  voltage:|^  status:"
    echo __CURRENT__
    cat /sys/class/power_supply/battery/current_now 2>/dev/null || echo 0
    echo __WLAN__
    cat /proc/net/dev 2>/dev/null | grep -E "wlan0:|wlan1:" | head -1
    echo __TOP__
    dumpsys activity activities 2>/dev/null | grep -m1 topResumedActivity
    echo __BRIGHTNESS__
    settings get system screen_brightness
    echo __GAMETS__
    L=$(dumpsys SurfaceFlinger --list 2>/dev/null | grep -F "SurfaceView[com.activision.callofduty.shooter" | grep -F "(BLAST)" | tail -1 | sed "s/^RequestedLayerState{//;s/ parent.*//;s/ relativeParent.*//;s/ z=.*//")
    [ -n "$L" ] && dumpsys SurfaceFlinger --latency "$L" 2>/dev/null | tail -14
    echo __ENDG__
  ' 2>/dev/null | tr -d '\r' || true)
  STATUS=$(printf '%s\n' "$RAW" | sed -n 's/.*Thermal Status: *\([0-9][0-9]*\).*/\1/p' | head -1)
  SKIN=$(printf '%s\n' "$RAW" | sed -n 's/.*mValue=\([0-9.]*\),.*mName=skin.*/\1/p' | tail -1)
  BATT=$(printf '%s\n' "$RAW" | sed -n 's/.*mValue=\([0-9.]*\),.*mName=battery.*/\1/p' | tail -1)
  CPU=$(printf '%s\n' "$RAW" | sed -n 's/.*mValue=\([0-9.]*\),.*mName=CPU[0-9].*/\1/p' | sort -n | tail -1)
  GPU=$(printf '%s\n' "$RAW" | sed -n 's/.*mValue=\([0-9.]*\),.*mName=GPU[0-9].*/\1/p' | sort -n | tail -1)
  DISPLAY=$(printf '%s\n' "$RAW" | sed -n 's/.*renderRate=\([0-9.]*\) Hz.*/\1/p' | head -1)
  LEVEL=$(printf '%s\n' "$RAW" | sed -n '/__BATTERY__/,/__CURRENT__/s/^  level: *\([0-9]*\).*/\1/p' | head -1)
  BTEMP=$(printf '%s\n' "$RAW" | sed -n '/__BATTERY__/,/__CURRENT__/s/^  temperature: *\([0-9]*\).*/\1/p' | head -1)
  VOLTAGE=$(printf '%s\n' "$RAW" | sed -n '/__BATTERY__/,/__CURRENT__/s/^  voltage: *\([0-9]*\).*/\1/p' | head -1)
  CURRENT=$(printf '%s\n' "$RAW" | sed -n '/__CURRENT__/{n;p;}' | head -1 | tr -cd '0-9-')
  read -r RX TX < <(printf '%s\n' "$RAW" | sed -n '/__WLAN__/{n;p;}' | awk '{print $2, $10}')
  ENGINE=$(tail -n 100 "$REPO_ROOT/logs/keephz.log" 2>/dev/null | grep 'A/V Active:' | tail -1 || true)
  EFPS=$(printf '%s\n' "$ENGINE" | sed -n 's/.*Active: *\([0-9][0-9,.]*\) FPS.*/\1/p' | tr ',' '.')
  EMBPS=$(printf '%s\n' "$ENGINE" | sed -n 's/.*Video: *\([0-9][0-9,.]*\) Mbps.*/\1/p' | tr ',' '.')
  FOREGROUND=$(printf '%s\n' "$RAW" | sed -n '/__TOP__/{n;s/.*[uj]0 \([^/ ]*\).*/\1/p;}' | head -1)
  BRIGHTNESS=$(printf '%s\n' "$RAW" | sed -n '/__BRIGHTNESS__/{n;p;}' | head -1 | tr -cd '0-9')
  CHARGE_STATUS=$(printf '%s\n' "$RAW" | sed -n '/__BATTERY__/,/__CURRENT__/s/^  status: *\([0-9]*\).*/\1/p' | head -1)
  GFPS=$(printf '%s\n' "$RAW" | sed -n '/__GAMETS__/,/__ENDG__/{/__ENDG__/d;p;}' | awk 'NF==3 && $3>0 { if (p) { g=$3-p; if (g>0 && g<200000000) { s+=g; n++ } } p=$3 } END { if (n>1) printf "%.1f\n", 1000000000*n/s }')
  printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' \
    "$ELAPSED" "${STATUS:-?}" "${SKIN:-?}" "${BATT:-?}" "${DISPLAY:-?}" \
    "${CPU:-?}" "${GPU:-?}" "${LEVEL:-?}" "${BTEMP:-?}" "${CURRENT:-?}" \
    "${VOLTAGE:-?}" "${RX:-?}" "${TX:-?}" "${EFPS:-?}" "${EMBPS:-?}" \
    "${FOREGROUND:-?}" "${BRIGHTNESS:-?}" "${CHARGE_STATUS:-?}" "${GFPS:-?}" >> "$CSV"
  sleep "$SAMPLE_SECONDS"
done
