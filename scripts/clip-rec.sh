#!/usr/bin/env bash
# clip-rec.sh — registrazione clip SENZA limite di tempo, con telemetria.
# Ctrl+C per fermare: a quel punto scegli il nome e il file viene salvato
# in recordings/<nome>.mkv dopo verifica ffprobe.
#
# Uso:  ./scripts/clip-rec.sh            (default 1280x800@30, 4 Mbps, media USB)
#       CAPTURE_FPS=60 ./scripts/clip-rec.sh
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

CAPTURE_FPS="${CAPTURE_FPS:-30}"
CAPTURE_WIDTH="${CAPTURE_WIDTH:-1280}"
CAPTURE_HEIGHT="${CAPTURE_HEIGHT:-800}"
BITRATE="${BITRATE:-4000000}"
MEDIA_TRANSPORT="${MEDIA_TRANSPORT:-usb}"
TABLET_IP="${TABLET_IP:-192.0.2.10}"
STAMP="$(date +%Y%m%d_%H%M%S)"
RAW="$REPO_ROOT/recordings/.clip-raw-${STAMP}.mkv"
CSV="$REPO_ROOT/logs/clip-${STAMP}.csv"
REC_LOG="$REPO_ROOT/logs/clip-recorder-${STAMP}.log"
REC_PID="" MON_PID="" TAIL_PID="" LIVE_PID="" STOPPING=0
SAMPLE_SECONDS="${SAMPLE_SECONDS:-10}"   # ogni 10 s: telemetria più leggera per il tablet

for tool in adb ffmpeg ffprobe setsid; do
  command -v "$tool" >/dev/null 2>&1 || { echo "[-] Dipendenza mancante: $tool" >&2; exit 1; }
done
USB_SERIAL=$(adb devices | awk '$2=="device" && $1 !~ /:/ {print $1; exit}')
if [ -z "$USB_SERIAL" ]; then
  echo "[-] Nessuno USB ADB: collega il tablet (il lifecycle shell richiede USB)." >&2
  exit 1
fi

cleanup() {
  [ "$STOPPING" -eq 1 ] && return
  STOPPING=1
  [ -n "$MON_PID" ] && kill "$MON_PID" 2>/dev/null || true
  [ -n "$TAIL_PID" ] && kill "$TAIL_PID" 2>/dev/null || true
  [ -n "$LIVE_PID" ] && kill "$LIVE_PID" 2>/dev/null || true
  if [ -n "$REC_PID" ] && kill -0 "$REC_PID" 2>/dev/null; then
    kill -INT -- "-$REC_PID" 2>/dev/null || true
    for _ in $(seq 1 15); do kill -0 "$REC_PID" 2>/dev/null || break; sleep 1; done
    kill -TERM -- "-$REC_PID" 2>/dev/null || true
  fi
}
on_stop() {
  trap - INT TERM
  echo; echo "[*] Fermata la registrazione..."
  cleanup
  wait "$REC_PID" 2>/dev/null || true
  MON_PID="" REC_PID=""
  ask_and_save
}
trap on_stop INT TERM

ask_and_save() {
  local name
  if [ ! -s "$RAW" ]; then
    echo "[-] Nessun filmato: la registrazione non era partita o è vuota." >&2
    exit 1
  fi
  while :; do
    read -rp "Nome della clip (o scrivi 'del' per eliminare subito la registrazione): " name
    if [ "$name" = "del" ] || [ "$name" = "rm" ] || [ "$name" = "butta" ] || [ "$name" = "scarta" ]; then
      rm -f "$RAW"
      echo "[🗑️] Registrazione eliminata direttamente come richiesto."
      return
    fi
    name="${name//.mkv/}"
    if [ -n "$name" ] && printf '%s' "$name" | grep -qE '^[A-Za-z0-9][A-Za-z0-9_-]*$'; then
      break
    fi
    echo "   Nome non valido."
  done
  local out="$REPO_ROOT/recordings/${name}.mkv"
  if [ -e "$out" ]; then
    read -rp "Esiste già ${name}.mkv. Sovrascrivere? [y/N] " yn
    [ "${yn:-N}" = "y" ] || { echo "   Rinomino invece:"; out="$REPO_ROOT/recordings/${name}_$(date +%H%M%S).mkv"; read -rp "   nome definitivo: " n2; n2="${n2//.mkv/}"; [ -n "$n2" ] && out="$REPO_ROOT/recordings/${n2}.mkv"; }
  fi
  mv "$RAW" "$out"
  echo "[*] Verifica del file..."
  ffprobe -v error -show_entries format=duration,size:stream=codec_type,codec_name,width,height \
    -of default=noprint_wrappers=1 "$out"
  echo "[+] Clip salvata: $out"

  if [ -d "$REPO_ROOT/editing" ] && command -v uv >/dev/null 2>&1; then
    echo
    echo "================================================================"
    echo " 🎯 AVVIO AUTOMATICO ANALISI HIGHLIGHT (Modalità: $GAME_MODE)"
    echo "================================================================"
    (
      cd "$REPO_ROOT/editing"
      uv run codm-highlight "$out" -i --mode "$GAME_MODE"
    )
  fi
}

mkdir -p "$REPO_ROOT/recordings" "$REPO_ROOT/logs"

GAME_MODE="${GAME_MODE:-}"
if [ -z "$GAME_MODE" ]; then
  echo
  echo "🎮 Modalità di gioco per CODM Highlight AI:"
  echo "  [1] Cerca e Distruggi (CeD) [predefinita - mappa i round ed esclude lo spettatore]"
  echo "  [2] Deathmatch / Altra modalità (streak continue standard)"
  read -t 15 -rp "Scegli [1]: " mode_choice || mode_choice="1"
  case "${mode_choice:-1}" in
    2) GAME_MODE="standard" ;;
    *) GAME_MODE="ced" ;;
  esac
fi
echo "[+] Modalità analisi impostata: $GAME_MODE (l'analisi partirà in automatico a fine registrazione)"
echo
echo "================================================================"
echo " CLIP RECORDER — nessun limite di tempo, media: $MEDIA_TRANSPORT"
echo " Profilo: ${CAPTURE_WIDTH}x${CAPTURE_HEIGHT}@${CAPTURE_FPS}, $((BITRATE / 1000000)) Mbps (pannello/gioco restano a 120)"
echo " Telemetria: $CSV — riga di stato ogni ${SAMPLE_SECONDS}s: FPS gioco, Hz, temperature"
echo " Ctrl+C quando hai finito: ti chiederà il nome del file."
echo "================================================================"

setsid env CAPTURE_WIDTH="$CAPTURE_WIDTH" CAPTURE_HEIGHT="$CAPTURE_HEIGHT" OUTPUT="$RAW" \
  MEDIA_TRANSPORT="$MEDIA_TRANSPORT" ADB_SERIAL="$USB_SERIAL" \
  "$SCRIPT_DIR/record-wireless-direct.sh" "$TABLET_IP" "$CAPTURE_FPS" "$BITRATE" \
  >"$REC_LOG" 2>&1 &
REC_PID=$!
# Log del recorder senza righe di avanzamento ffmpeg (le righe di stato basta il display qui sotto).
tail -n +1 -F "$REC_LOG" 2>/dev/null | grep -vE '^size=' &
TAIL_PID=$!
SAMPLE_SECONDS="$SAMPLE_SECONDS" "$SCRIPT_DIR/benchmark-monitor.sh" "$USB_SERIAL" "$CSV" "$REC_PID" &
MON_PID=$!

# Display live: legge il CSV che il monitor scrive sul PC → nessun lavoro in più per il tablet.
(
  while kill -0 "$REC_PID" 2>/dev/null; do
    sleep "$SAMPLE_SECONDS"
    [ -s "$CSV" ] || continue
    tail -n +2 "$CSV" | tail -1 | awk -F, \
      'NF>=19 { printf "\r[%5ss] gioco %6s fps | pannello %6s Hz | skin %6s C T%s | CPU %5s C | enc %4s fps %4s Mbps%s\n", $1,$19,$5,$3,$2,$6,$14,$15,($16 ~ /activision/ ? "" : "   ** COD non in primo piano: " $16 " **"); fflush() }'
  done
) &
LIVE_PID=$!

while kill -0 "$REC_PID" 2>/dev/null; do sleep 1; done
wait "$REC_PID" 2>/dev/null || true
MON_PID="" REC_PID=""
echo; echo "[!] Il recorder è terminato da solo; la clip grezza è in $RAW"
ask_and_save
