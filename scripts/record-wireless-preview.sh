#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TABLET_IP="${1:-192.0.2.10}"
CAPTURE_FPS="${2:-60}"
BITRATE="${3:-7000000}"
CAPTURE_WIDTH="${CAPTURE_WIDTH:-1440}"
CAPTURE_HEIGHT="${CAPTURE_HEIGHT:-900}"
OBS_PORT="${OBS_PORT:-12347}"
ADB_SERIAL="${ADB_SERIAL:-}"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUTPUT="${OUTPUT:-$REPO_ROOT/recordings/keephz_${CAPTURE_WIDTH}x${CAPTURE_HEIGHT}_${STAMP}_${CAPTURE_FPS}fps.mkv}"
REC_LOG="$REPO_ROOT/logs/wireless-recorder-${STAMP}.log"
THERMAL_LOG="$REPO_ROOT/logs/thermal-session-${STAMP}.csv"
REC_PID="" PREVIEW_PID=""
ENGINE_STARTED=0 STOPPING=0

case "$CAPTURE_FPS" in 30|60) ;; *) echo "Uso stabile: $0 [IP_TABLET] [30|60] [bitrate]" >&2; exit 2;; esac
for tool in adb ffmpeg ffplay ffprobe; do
  command -v "$tool" >/dev/null 2>&1 || { echo "[-] Dipendenza mancante: $tool" >&2; exit 1; }
done
mkdir -p "$(dirname "$OUTPUT")" "$REPO_ROOT/logs"

USB_SERIAL=$(adb devices | awk '$2=="device" && $1 !~ /:/ {print $1; exit}')
if [ -n "$USB_SERIAL" ]; then
  ADB_SERIAL="$USB_SERIAL"
elif [ -z "$ADB_SERIAL" ] || [ "$(timeout 2 adb -s "$ADB_SERIAL" get-state 2>/dev/null || true)" != device ]; then
  echo "[-] Collega USB: senza il motore shell isolato MagicOS limita il gioco a 60 Hz." >&2
  exit 1
fi
ADB=(adb -s "$ADB_SERIAL")

thermal_snapshot() {
  local raw status skin battery display
  raw=$(timeout 6 "${ADB[@]}" shell dumpsys thermalservice 2>/dev/null || true)
  status=$(printf '%s\n' "$raw" | sed -n 's/.*Thermal Status: *\([0-9][0-9]*\).*/\1/p' | head -n1)
  skin=$(printf '%s\n' "$raw" | sed -n 's/.*mValue=\([0-9.]*\),.*mName=skin.*/\1/p' | head -n1)
  battery=$(printf '%s\n' "$raw" | sed -n 's/.*mValue=\([0-9.]*\),.*mName=battery.*/\1/p' | head -n1)
  display=$(timeout 6 "${ADB[@]}" shell dumpsys SurfaceFlinger 2>/dev/null \
    | sed -n 's/.*renderRate=\([0-9.]*\) Hz.*/\1/p' | head -n1 || true)
  printf '%s,%s,%s,%s' "${status:-?}" "${skin:-?}" "${battery:-?}" "${display:-?}"
}

BASELINE=$(thermal_snapshot)
IFS=, read -r BASE_STATUS BASE_SKIN BASE_BATTERY BASE_DISPLAY <<< "$BASELINE"
BATTERY_DUMP=$(timeout 5 "${ADB[@]}" shell dumpsys battery 2>/dev/null || true)
USB_POWERED=$(printf '%s\n' "$BATTERY_DUMP" | sed -n 's/.*USB powered: *//p' | head -n1)
CHARGE_STATUS=$(printf '%s\n' "$BATTERY_DUMP" | sed -n 's/.*status: *//p' | head -n1)
BATTERY_LEVEL=$(printf '%s\n' "$BATTERY_DUMP" | sed -n 's/.*level: *//p' | head -n1)
CHARGE_LIMIT_SYSTEM=$(timeout 3 "${ADB[@]}" shell settings get system UserBatteryLimitState 2>/dev/null | tr -d '\r' || true)
CHARGE_LIMIT_GLOBAL=$(timeout 3 "${ADB[@]}" shell settings get global UserBatteryLimitState 2>/dev/null | tr -d '\r' || true)
echo "elapsed_s,thermal_status,skin_c,battery_c,display_hz" > "$THERMAL_LOG"
echo "0,$BASE_STATUS,$BASE_SKIN,$BASE_BATTERY,$BASE_DISPLAY" >> "$THERMAL_LOG"

if [ "$BASE_STATUS" != "?" ] && [ "$BASE_STATUS" -ge 2 ] \
   || [ "$BASE_SKIN" != "?" ] && awk -v t="$BASE_SKIN" 'BEGIN { exit !(t >= 39.0) }'; then
  echo "[-] Tablet già caldo: skin ${BASE_SKIN}°C, thermal status ${BASE_STATUS}." >&2
  echo "    A 40°C MagicOS entra in MODERATE e inizia 120→90→60: serve margine." >&2
  echo "    Lascialo raffreddare sotto 39°C; ALLOW_HOT_START=1 forza comunque." >&2
  [ "${ALLOW_HOT_START:-0}" = 1 ] || exit 3
elif [ "$BASE_SKIN" != "?" ] && awk -v t="$BASE_SKIN" 'BEGIN { exit !(t >= 37.0) }'; then
  echo "[!] Partenza tiepida (${BASE_SKIN}°C): per una sessione lunga conviene iniziare più freddo."
fi

if [ "$CHARGE_LIMIT_SYSTEM" = 1 ] || [ "$CHARGE_LIMIT_GLOBAL" = 1 ]; then
  echo "[+] Limite di carica Honor attivo: riduce il calore introdotto dall'USB."
elif [ "$USB_POWERED" = true ] && [ "$CHARGE_STATUS" = 2 ]; then
  echo "[!] USB sta anche caricando la batteria (${BATTERY_LEVEL:-?}%): è una sorgente di calore."
  echo "    Per la prova lunga attiva il limite di carica Honor all'80%."
fi

stop_all() {
  [ "$STOPPING" -eq 1 ] && return
  STOPPING=1
  if [ -n "$PREVIEW_PID" ] && kill -0 "$PREVIEW_PID" 2>/dev/null; then
    kill -TERM "$PREVIEW_PID" 2>/dev/null || true
    wait "$PREVIEW_PID" 2>/dev/null || true
  fi
  if [ -n "$REC_PID" ] && kill -0 "$REC_PID" 2>/dev/null; then
    kill -TERM "$REC_PID" 2>/dev/null || true
    wait "$REC_PID" 2>/dev/null || true
  fi
  if [ "$ENGINE_STARTED" -eq 1 ]; then
    ADB_SERIAL="$ADB_SERIAL" timeout 12 "$SCRIPT_DIR/keephz.sh" stop >/dev/null 2>&1 || true
  fi
}
trap 'printf "\n[*] Finalizzazione registrazione...\n"; stop_all' EXIT INT TERM

cat <<EOF
================================================================
 KeepHz — PROFILO 120 SOSTENUTO
 Controllo: USB $ADB_SERIAL | Media: Wi-Fi TCP $TABLET_IP:$OBS_PORT
 Tablet/game: 120 Hz/FPS | File: ${CAPTURE_WIDTH}x${CAPTURE_HEIGHT}@${CAPTURE_FPS}
 HEVC: $((BITRATE / 1000000)) Mbps | Timestamp rigorosamente monotonici
 Termica iniziale: skin ${BASE_SKIN}°C | status ${BASE_STATUS}
 Output: $OUTPUT
================================================================
EOF

WIDTH="$CAPTURE_WIDTH" HEIGHT="$CAPTURE_HEIGHT" ADB_SERIAL="$ADB_SERIAL" BITRATE="$BITRATE" \
  "$SCRIPT_DIR/keephz.sh" pull "$TABLET_IP" "$CAPTURE_FPS"
ENGINE_STARTED=1
sleep 3

ffmpeg -hide_banner -stats \
  -probesize 5000000 -analyzeduration 3000000 -f mpegts \
  -i "tcp://${TABLET_IP}:${OBS_PORT}?listen=0&timeout=10000000" \
  -map 0:v -map 0:a -c:v copy -c:a copy -f matroska "$OUTPUT" \
  >"$REC_LOG" 2>&1 &
REC_PID=$!

for _ in $(seq 1 15); do
  if ! kill -0 "$REC_PID" 2>/dev/null; then
    echo "[-] Recorder terminato prima dell'anteprima. Log: $REC_LOG" >&2
    tail -n 25 "$REC_LOG" >&2 || true
    exit 1
  fi
  [ -s "$OUTPUT" ] && break
  sleep 1
done
[ -s "$OUTPUT" ] || { echo "[-] Il file non ha iniziato a crescere." >&2; exit 1; }

ffplay -hide_banner -loglevel warning \
  -window_title "[REC] KeepHz — chiudi per fermare e salvare" \
  -fflags nobuffer -flags low_delay -framedrop \
  -probesize 5000000 -analyzeduration 3000000 -sync ext \
  "tcp://${TABLET_IP}:${OBS_PORT}?listen=0&timeout=5000000" &
PREVIEW_PID=$!

START_TS=$(date +%s)
LAST_SIZE=$(stat -c %s "$OUTPUT" 2>/dev/null || echo 0)
LAST_GROWTH=$START_TS
STATUS_CACHE="$BASE_STATUS,$BASE_SKIN,$BASE_BATTERY,$BASE_DISPLAY"
printf '\n\033[1;31m● REC ATTIVO\033[0m — chiudi anteprima o Ctrl+C per salvare.\n'

while kill -0 "$PREVIEW_PID" 2>/dev/null; do
  if ! kill -0 "$REC_PID" 2>/dev/null; then
    printf '\n\033[1;31m[ERRORE] Pipeline interrotta: chiudo il falso REC.\033[0m\n' >&2
    kill -TERM "$PREVIEW_PID" 2>/dev/null || true
    tail -n 20 "$REC_LOG" >&2 || true
    exit 1
  fi
  NOW=$(date +%s); ELAPSED=$((NOW - START_TS))
  SIZE=$(stat -c %s "$OUTPUT" 2>/dev/null || echo 0)
  if [ "$SIZE" -gt "$LAST_SIZE" ]; then LAST_GROWTH=$NOW; LAST_SIZE=$SIZE; fi
  if [ $((NOW - LAST_GROWTH)) -ge 12 ]; then
    printf '\n\033[1;31m[ERRORE] File fermo da 12s: chiudo anteprima.\033[0m\n' >&2
    kill -TERM "$PREVIEW_PID" 2>/dev/null || true
    exit 1
  fi
  if [ "$ELAPSED" -eq 0 ] || [ $((ELAPSED % 30)) -eq 0 ]; then
    STATUS_CACHE=$(thermal_snapshot)
    IFS=, read -r TS SKIN BATT DISP <<< "$STATUS_CACHE"
    echo "$ELAPSED,$TS,$SKIN,$BATT,$DISP" >> "$THERMAL_LOG"
    if [ "$TS" != "?" ] && [ "$TS" -ge 2 ]; then
      printf '\n\033[1;33m[TERMICA] status %s, skin %s°C: vicino al calo FPS.\033[0m\n' "$TS" "$SKIN" >&2
    fi
  fi
  IFS=, read -r TS SKIN BATT DISP <<< "$STATUS_CACHE"
  HH=$((ELAPSED / 3600)); MM=$(((ELAPSED % 3600) / 60)); SS=$((ELAPSED % 60)); MIB=$((SIZE / 1048576))
  printf '\r\033[1;31m● REC\033[0m %02d:%02d:%02d  %d MiB  skin:%s°C T:%s display:%sHz   ' \
    "$HH" "$MM" "$SS" "$MIB" "$SKIN" "$TS" "$DISP"
  if [ -n "${DURATION:-}" ] && [ "$ELAPSED" -ge "$DURATION" ]; then
    kill -TERM "$PREVIEW_PID" 2>/dev/null || true
    break
  fi
  sleep 1
done

stop_all
trap - EXIT INT TERM
[ -s "$OUTPUT" ] || { echo "[-] Registrazione vuota." >&2; exit 1; }
echo "[*] Verifica finale..."
ffprobe -v error -show_entries \
  format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels \
  -of default=noprint_wrappers=1 "$OUTPUT"
echo "[+] SALVATO: $OUTPUT"
echo "[+] Termica: $THERMAL_LOG"
if [ "${ELAPSED:-0}" -ge 1200 ]; then
  "$SCRIPT_DIR/analyze-thermal-session.sh" "$THERMAL_LOG" "$OUTPUT" || true
else
  echo "[*] Verifica 20 minuti: $SCRIPT_DIR/analyze-thermal-session.sh '$THERMAL_LOG' '$OUTPUT'"
fi
