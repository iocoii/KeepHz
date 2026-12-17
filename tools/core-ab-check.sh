#!/usr/bin/env bash
# core-ab-check.sh - confronta il binario attuale con l'ultimo noto-buono SULLA STESSA
# baseline (tastiera USB -> adb forward -> porta 12347), con le sole metriche che non
# dipendono da cosa c'e' sullo schermo. Nessuna patch al core: misura e basta.
#
#   ./tools/core-ab-check.sh [secondi]     (default 30)
set -uo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"
SECONDS_MEASURE="${1:-30}"
GOOD="$REPO_ROOT/tools/keephz-known-good.jar"
CUR="$REPO_ROOT/tools/keephz.jar"
[ -e "$GOOD" ] || { echo "[-] manca $GOOD (git worktree + build al commit noto-buono)"; exit 1; }
adb get-state >/dev/null 2>&1 || { echo "[-] adb non vede il tablet: attacca il cavo su QUESTO PC"; exit 1; }

probe(){ # $1 = etichetta
  local tag="$1" ts="/tmp/core-ab-$2.ts"
  ./scripts/keephz.sh forward >/dev/null 2>&1 || true
  sleep 2
  timeout $((SECONDS_MEASURE+25)) python3 tools/avsync_probe.py 12347 "$SECONDS_MEASURE" --dump "$ts" > "/tmp/core-ab-$2.txt" 2>&1
  local tick; tick=$(tail -c 400 logs/keephz.log | tr -d '\r' | grep -a 'A/V Active' | tail -1)
  echo "--- $tag ---"
  echo "  tick    : ${tick:-(nessun tick)}"
  grep -aE 'video PES|audio PES|continuity errors|resyncs|A/V PTS offset|delivery|video PTS span' "/tmp/core-ab-$2.txt" | sed 's/^/  /'
  ./tools/ts_diag.py audit "$ts" 2>/dev/null | grep -aE 'lunghezza errata|fuori sincrono' | sed 's/^/  audit: /'
}

for spec in "ATTUALE:$CUR" "NOTO-BUONO:$GOOD"; do
  label="${spec%%:*}"; jar="${spec#*:}"
  echo "==================== $label ($jar) ===================="
  JAR_PATH="$jar" ./scripts/keephz.sh start 60 >/dev/null 2>&1
  sleep 4
  probe "$label" "$(echo "$label" | tr -d '-')"
  ./scripts/keephz.sh stop >/dev/null 2>&1
  sleep 2
done
echo "Il confronto va letto su: continuity errors, resyncs, lunghezza errata, offset A/V"
echo "(mediano/p5/p95) e FPS/bitrate dichiarato dal tick. La scena mostrata dal tablet non c'entra."
