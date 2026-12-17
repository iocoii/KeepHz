#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TABLET_IP="${1:-192.0.2.10}"
ADB_SERIAL="${ADB_SERIAL:-}"
CAPTURE_FPS="${CAPTURE_FPS:-30}"
CAPTURE_WIDTH="${CAPTURE_WIDTH:-1280}"
CAPTURE_HEIGHT="${CAPTURE_HEIGHT:-800}"
BITRATE="${BITRATE:-4000000}"
MEDIA_TRANSPORT="${MEDIA_TRANSPORT:-usb}"
DURATION="${DURATION:-1800}"
SAMPLE_SECONDS="${SAMPLE_SECONDS:-5}"
AUTO_STOP="${AUTO_STOP:-0}"
AMBIENT_C="${AMBIENT_C:-non_misurata}"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUTPUT="${OUTPUT:-$REPO_ROOT/recordings/benchmark_${CAPTURE_WIDTH}x${CAPTURE_HEIGHT}_${STAMP}_${CAPTURE_FPS}fps.mkv}"
CSV="${CSV:-$REPO_ROOT/logs/benchmark-${STAMP}.csv}"
REC_LOG="$REPO_ROOT/logs/benchmark-recorder-${STAMP}.log"
TIMESTATS="$REPO_ROOT/logs/timestats-${STAMP}.txt"
STOP_FILE="/tmp/keephz-benchmark-stop-${STAMP}"
REC_PID="" MON_PID="" STOPPING=0 TIMESTATS_STARTED=0

for tool in adb awk sed ffmpeg ffprobe setsid; do
  command -v "$tool" >/dev/null 2>&1 || { echo "[-] Dipendenza mancante: $tool" >&2; exit 1; }
done
USB_SERIAL=$(adb devices | awk '$2=="device" && $1 !~ /:/ {print $1; exit}')
if [ -n "$USB_SERIAL" ]; then
  ADB_SERIAL="$USB_SERIAL"
elif [ -z "$ADB_SERIAL" ] || [ "$(timeout 2 adb -s "$ADB_SERIAL" get-state 2>/dev/null || true)" != device ]; then
  echo "[-] USB ADB non collegato: collega il tablet e riprova." >&2
  exit 1
fi
ADB=(adb -s "$ADB_SERIAL")
PREFLIGHT=$(timeout 10 "${ADB[@]}" shell '
  dumpsys thermalservice | grep "Thermal Status:" | head -1
  dumpsys thermalservice | sed -n "/Current temperatures from HAL:/,/Current cooling devices from HAL:/p" | grep -E "mName=skin|mName=battery"
  settings get system screen_brightness
' 2>/dev/null | tr -d '\r' || true)
BASE_STATUS=$(printf '%s\n' "$PREFLIGHT" | sed -n 's/.*Thermal Status: *\([0-9]*\).*/\1/p' | head -1)
BASE_SKIN=$(printf '%s\n' "$PREFLIGHT" | sed -n 's/.*mValue=\([0-9.]*\),.*mName=skin.*/\1/p' | tail -1)
BASE_BATTERY=$(printf '%s\n' "$PREFLIGHT" | sed -n 's/.*mValue=\([0-9.]*\),.*mName=battery.*/\1/p' | tail -1)
BASE_BRIGHTNESS=$(printf '%s\n' "$PREFLIGHT" | tail -1 | tr -cd '0-9')
if [ -n "$BASE_SKIN" ] && awk -v t="$BASE_SKIN" 'BEGIN {exit !(t >= 39.0)}'; then
  echo "[-] Benchmark non confrontabile: skin ${BASE_SKIN}°C. Sopra 39°C il run è inutile; raffredda (ideale ≤35°C)." >&2
  [ "${ALLOW_HOT_START:-0}" = 1 ] || exit 3
fi
if [ -n "$BASE_SKIN" ] && awk -v t="$BASE_SKIN" 'BEGIN {exit !(t >= 36.0)}'; then
  echo "[!] Attenzione: parti a skin ${BASE_SKIN}°C (caldo). Il tempo di tenuta a 120 Hz sarà più corto: non confrontabile con un cold-start ≤35°C."
fi
if [ -n "$BASE_BRIGHTNESS" ] && [ "$BASE_BRIGHTNESS" -gt 128 ]; then
  echo "[!] Luminosità ${BASE_BRIGHTNESS}/255: il pannello OLED aggiunge calore; per il test controllato usa ≤128."
fi
mkdir -p "$(dirname "$OUTPUT")" "$(dirname "$CSV")"
rm -f "$STOP_FILE"

dump_timestats() {
  if [ "$TIMESTATS_STARTED" -eq 1 ]; then
    timeout 15 "${ADB[@]}" shell dumpsys SurfaceFlinger --timestats -dump > "$TIMESTATS" 2>/dev/null || true
    timeout 8 "${ADB[@]}" shell dumpsys SurfaceFlinger --timestats -disable >/dev/null 2>&1 || true
    TIMESTATS_STARTED=0
  fi
}

cleanup() {
  [ "$STOPPING" -eq 1 ] && return
  STOPPING=1
  touch "$STOP_FILE"
  if [ -n "$REC_PID" ] && kill -0 "$REC_PID" 2>/dev/null; then
    kill -INT -- "-$REC_PID" 2>/dev/null || true
    for _ in $(seq 1 12); do kill -0 "$REC_PID" 2>/dev/null || break; sleep 1; done
    kill -TERM -- "-$REC_PID" 2>/dev/null || true
  fi
  [ -n "$MON_PID" ] && wait "$MON_PID" 2>/dev/null || true
  dump_timestats
}
trap 'cleanup' EXIT INT TERM

cat <<EOF
================================================================
 BENCHMARK KEEPHZ — MINIMO CARICO DI CATTURA
 Controllo/lifecycle: USB $ADB_SERIAL | media: $MEDIA_TRANSPORT (un solo client)
 Gameplay/pannello: obiettivo 120 FPS/Hz
 Registrazione: ${CAPTURE_WIDTH}x${CAPTURE_HEIGHT}@${CAPTURE_FPS}, HEVC hardware $((BITRATE / 1000000)) Mbps
 Monitor: termica, display, carica, Wi-Fi, encoder + FPS reali SurfaceFlinger
 Ambiente dichiarato: ${AMBIENT_C}°C | start skin:${BASE_SKIN}°C thermal:${BASE_STATUS:-?} batteria:${BASE_BATTERY}°C luminosità:${BASE_BRIGHTNESS}/255
 Controllo: il calo a 90 Hz viene marcato, ma chiudi tu scrivendomi STOP
 File: $OUTPUT
 CSV:  $CSV
 Timestats: $TIMESTATS
================================================================
EOF

timeout 8 "${ADB[@]}" shell dumpsys SurfaceFlinger --timestats -clear -enable >/dev/null
TIMESTATS_STARTED=1

setsid env CAPTURE_WIDTH="$CAPTURE_WIDTH" CAPTURE_HEIGHT="$CAPTURE_HEIGHT" DURATION="$DURATION" OUTPUT="$OUTPUT" \
  MEDIA_TRANSPORT="$MEDIA_TRANSPORT" ADB_SERIAL="$ADB_SERIAL" \
  "$SCRIPT_DIR/record-wireless-direct.sh" "$TABLET_IP" "$CAPTURE_FPS" "$BITRATE" \
  >"$REC_LOG" 2>&1 &
REC_PID=$!
SAMPLE_SECONDS="$SAMPLE_SECONDS" "$SCRIPT_DIR/benchmark-monitor.sh" "$ADB_SERIAL" "$CSV" "$REC_PID" &
MON_PID=$!

while kill -0 "$REC_PID" 2>/dev/null; do
  if [ -e "$STOP_FILE" ]; then
    kill -INT -- "-$REC_PID" 2>/dev/null || true
    break
  fi
  sleep 1
done
wait "$REC_PID" 2>/dev/null || true
touch "$STOP_FILE"
wait "$MON_PID" 2>/dev/null || true
dump_timestats
trap - EXIT INT TERM

if [ ! -s "$OUTPUT" ]; then
  echo "[-] Benchmark senza file utile. Log: $REC_LOG" >&2
  tail -n 40 "$REC_LOG" >&2 || true
  exit 1
fi

echo "[*] Riepilogo benchmark:"
awk -F, 'NR==2{startSkin=$3} NR>1{
  if($3+0>maxSkin)maxSkin=$3+0; if($6+0>maxCpu)maxCpu=$6+0; if($7+0>maxGpu)maxGpu=$7+0;
  if(minHz==0||$5+0<minHz)minHz=$5+0; if($2+0>maxT)maxT=$2+0; end=$1
} END{printf "durata=%ss skin_start=%.3fC skin_max=%.3fC cpu_max=%.1fC gpu_max=%.1fC thermal_max=%d display_min=%.2fHz\n",end,startSkin,maxSkin,maxCpu,maxGpu,maxT,minHz}' "$CSV"
ffprobe -v error -show_entries format=duration,size:stream=codec_type,codec_name,width,height,sample_rate,channels \
  -of default=noprint_wrappers=1 "$OUTPUT"
if [ -s "$TIMESTATS" ]; then
  "$REPO_ROOT/tools/parse_timestats.py" "$TIMESTATS" || true
fi
echo "[+] MKV: $OUTPUT"
echo "[+] CSV: $CSV"
echo "[+] Timestats: $TIMESTATS"
echo "[+] Log: $REC_LOG"
