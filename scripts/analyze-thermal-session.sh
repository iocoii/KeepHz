#!/usr/bin/env bash
# shellcheck disable=SC2154  # elapsed, max_skin, max_status, min_hz, first_t2, first_drop arrivano da eval "$METRICS"
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
THERMAL_LOG="${1:-}"
VIDEO_FILE="${2:-}"
WARMUP_SECONDS="${WARMUP_SECONDS:-90}"
REQUIRED_SECONDS="${REQUIRED_SECONDS:-1200}"

if [ -z "$THERMAL_LOG" ]; then
  THERMAL_LOG=$(ls -1t "$REPO_ROOT"/logs/thermal-session-*.csv 2>/dev/null | head -n1 || true)
fi
if [ -z "$VIDEO_FILE" ]; then
  VIDEO_FILE=$(ls -1t "$REPO_ROOT"/recordings/keephz_*.mkv 2>/dev/null | head -n1 || true)
fi
[ -n "$THERMAL_LOG" ] && [ -r "$THERMAL_LOG" ] || { echo "[-] Log termico non trovato." >&2; exit 1; }
[ -n "$VIDEO_FILE" ] && [ -r "$VIDEO_FILE" ] || { echo "[-] File MKV non trovato." >&2; exit 1; }
command -v ffprobe >/dev/null || { echo "[-] ffprobe mancante." >&2; exit 1; }

METRICS=$(awk -F, -v warmup="$WARMUP_SECONDS" '
  NR == 1 { next }
  $1 ~ /^[0-9]+$/ {
    elapsed=$1+0
    if ($2 ~ /^[0-9]+$/) {
      status=$2+0
      if (!have_status || status > max_status) max_status=status
      if (status >= 2 && first_t2 < 0) first_t2=elapsed
      have_status=1
    }
    if ($3 ~ /^[0-9.]+$/) {
      skin=$3+0
      if (!have_skin || skin > max_skin) max_skin=skin
      have_skin=1
    }
    if (elapsed >= warmup && $5 ~ /^[0-9.]+$/) {
      hz=$5+0
      if (!have_hz || hz < min_hz) min_hz=hz
      if (hz < 119 && first_drop < 0) first_drop=elapsed
      have_hz=1
    }
  }
  BEGIN { first_t2=-1; first_drop=-1 }
  END {
    printf "elapsed=%d\n", elapsed
    printf "max_status=%s\n", have_status ? max_status : "?"
    printf "max_skin=%s\n", have_skin ? sprintf("%.3f", max_skin) : "?"
    printf "min_hz=%s\n", have_hz ? sprintf("%.2f", min_hz) : "?"
    printf "first_t2=%d\n", first_t2
    printf "first_drop=%d\n", first_drop
  }
' "$THERMAL_LOG")

# Variabili assegnate da awk tramite eval: elapsed, max_skin, max_status, min_hz, first_t2, first_drop
eval "$METRICS"
DURATION=$(ffprobe -v error -show_entries format=duration -of default=nk=1:nw=1 "$VIDEO_FILE")
STREAMS=$(ffprobe -v error -show_entries \
  stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels \
  -of compact=p=0:nk=0 "$VIDEO_FILE")

printf '%s\n' "================================================================"
printf '%s\n' " KeepHz — VERIFICA SESSIONE TERMICA"
printf ' Durata monitorata: %ss (richiesti: %ss)\n' "$elapsed" "$REQUIRED_SECONDS"
printf ' Durata MKV: %.1fs\n' "$DURATION"
printf ' Skin massima: %s°C | Thermal status massimo: %s\n' "$max_skin" "$max_status"
printf ' Display minimo dopo warm-up: %s Hz\n' "$min_hz"
[ "$first_t2" -ge 0 ] && printf ' Primo Thermal Status 2: %ss\n' "$first_t2"
[ "$first_drop" -ge 0 ] && printf ' Primo calo sotto 119 Hz: %ss\n' "$first_drop"
printf ' Stream: %s\n' "$STREAMS"
printf '%s\n' "================================================================"

PASS=1
[ "$elapsed" -ge "$REQUIRED_SECONDS" ] || PASS=0
[ "$max_status" != "?" ] && [ "$max_status" -lt 2 ] || PASS=0
if [ "$min_hz" = "?" ] || ! awk -v hz="$min_hz" 'BEGIN { exit !(hz >= 119.0) }'; then PASS=0; fi
if ! awk -v d="$DURATION" -v required="$REQUIRED_SECONDS" 'BEGIN { exit !(d >= required) }'; then PASS=0; fi

if [ "$PASS" -eq 1 ]; then
  echo "[PASS] 120 Hz sostenuti per almeno ${REQUIRED_SECONDS}s senza entrare in Thermal Status 2."
  exit 0
fi
echo "[NON ANCORA PASS] Il profilo richiede un altro intervento o una sessione completa."
exit 2
