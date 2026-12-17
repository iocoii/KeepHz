#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

TABLET_IP="${1:-192.0.2.10}"
CAPTURE_FPS="${2:-60}"
BITRATE="${3:-}"
CAPTURE_WIDTH="${CAPTURE_WIDTH:-1440}"
CAPTURE_HEIGHT="${CAPTURE_HEIGHT:-900}"
OBS_PORT="${OBS_PORT:-12347}"
ADB_SERIAL="${ADB_SERIAL:-}"
MEDIA_TRANSPORT="${MEDIA_TRANSPORT:-wifi}"
OUTPUT="${OUTPUT:-$REPO_ROOT/recordings/keephz_${CAPTURE_WIDTH}x${CAPTURE_HEIGHT}_$(date +%Y%m%d_%H%M%S)_${CAPTURE_FPS}fps.mkv}"
STARTED_ENGINE=0 USB_MEDIA_FORWARD=0

case "$CAPTURE_FPS" in
  30)  : "${BITRATE:=4000000}" ;;
  60)  : "${BITRATE:=7000000}" ;;
  120) : "${BITRATE:=30000000}" ;;
  *) echo "Uso: $0 [IP_TABLET] [30|60|120] [bitrate_bps]" >&2; exit 2 ;;
esac
case "$MEDIA_TRANSPORT" in
  wifi|usb) ;;
  *) echo "[-] MEDIA_TRANSPORT deve essere wifi oppure usb." >&2; exit 2 ;;
esac

for tool in adb ffmpeg ffprobe; do
  command -v "$tool" >/dev/null 2>&1 || { echo "[-] Dipendenza mancante: $tool" >&2; exit 1; }
done
USB_SERIAL=$(adb devices | awk '$2=="device" && $1 !~ /:/ {print $1; exit}')
if [ -n "$USB_SERIAL" ]; then
  ADB_SERIAL="$USB_SERIAL"
elif [ -z "$ADB_SERIAL" ] || [ "$(timeout 2 adb -s "$ADB_SERIAL" get-state 2>/dev/null || true)" != device ]; then
  echo "[-] Collega USB: serve al lifecycle shell che conserva il gioco a 120 Hz." >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"
DURATION_ARGS=()
if [ -n "${DURATION:-}" ]; then
  DURATION_ARGS=(-t "$DURATION")
fi

cleanup() {
  local rc=$?
  trap - EXIT INT TERM
  if [ "$USB_MEDIA_FORWARD" -eq 1 ]; then
    adb -s "$ADB_SERIAL" forward --remove "tcp:$OBS_PORT" >/dev/null 2>&1 || true
  fi
  if [ "$STARTED_ENGINE" -eq 1 ]; then
    echo "[*] Arresto KeepHz e ripristino impostazioni tablet..."
    ADB_SERIAL="$ADB_SERIAL" timeout 12 "$SCRIPT_DIR/keephz.sh" stop >/dev/null 2>&1 || true
  fi
  exit "$rc"
}
trap cleanup EXIT INT TERM

if [ "$CAPTURE_FPS" = 120 ]; then
  echo "[!] 120 FPS nel FILE via Wi-Fi non è ancora il profilo stabile validato."
  echo "[!] Il profilo consigliato è 60 FPS di cattura: pannello e gioco restano comunque a 120 FPS."
fi

echo "================================================================"
echo " KeepHz Wireless Recorder"
echo " Controllo: USB $ADB_SERIAL | Media: $MEDIA_TRANSPORT"
echo " Tablet/game: 120 Hz/FPS | file: ${CAPTURE_WIDTH}x${CAPTURE_HEIGHT}@${CAPTURE_FPS} | $((BITRATE / 1000000)) Mbps"
echo " Output: $OUTPUT"
echo "================================================================"

echo "[*] Avvio engine in modalità pull diretta (nessun relay)..."
WIDTH="$CAPTURE_WIDTH" HEIGHT="$CAPTURE_HEIGHT" BITRATE="$BITRATE" ADB_SERIAL="$ADB_SERIAL" \
  "$SCRIPT_DIR/keephz.sh" pull "$TABLET_IP" "$CAPTURE_FPS"
STARTED_ENGINE=1

sleep 2
if [ "$MEDIA_TRANSPORT" = usb ]; then
  adb -s "$ADB_SERIAL" forward "tcp:$OBS_PORT" "tcp:$OBS_PORT" >/dev/null
  USB_MEDIA_FORWARD=1
  MEDIA_INPUT="tcp://127.0.0.1:${OBS_PORT}?listen=0&timeout=5000000"
else
  MEDIA_INPUT="tcp://${TABLET_IP}:${OBS_PORT}?listen=0&timeout=5000000"
fi

echo "[*] Registrazione HEVC+AAC senza ricodifica. Premi Ctrl+C o q per terminare."
ffmpeg -hide_banner -stats \
  -probesize 5000000 -analyzeduration 3000000 -f mpegts \
  -i "$MEDIA_INPUT" \
  -map 0:v -map 0:a -c:v copy -c:a copy \
  "${DURATION_ARGS[@]}" -f matroska "$OUTPUT"

if [ ! -s "$OUTPUT" ]; then
  echo "[-] Nessun file utile prodotto." >&2
  exit 1
fi

echo "[*] Verifica file..."
ffprobe -v error -show_entries \
  format=duration,size:stream=index,codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels \
  -of default=noprint_wrappers=1 "$OUTPUT"

echo "[+] Registrazione salvata: $OUTPUT"
echo "[+] Dimensione: $(du -h "$OUTPUT" | awk '{print $1}')"
