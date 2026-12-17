#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TABLET_IP="${1:-192.0.2.10}"
FPS="${2:-60}"
BITRATE="${3:-10000000}"
PORT=12345
OBS_PORT=12347
WIDTH=1920
HEIGHT=1200

case "$FPS" in 30|60|120) ;; *) echo "Uso: $0 [IP_TABLET] [30|60|120] [bitrate]" >&2; exit 2;; esac
USB_SERIAL="${USB_SERIAL:-$(adb devices | awk '$2=="device" && $1 !~ /:/ {print $1; exit}')}"
if [ -z "$USB_SERIAL" ]; then
  echo "[-] Collega temporaneamente il tablet via USB e autorizza ADB." >&2
  exit 1
fi
ADB=(adb -s "$USB_SERIAL")

mkdir -p "$REPO_ROOT/config" "$REPO_ROOT/logs"
ORIG_PEAK="$("${ADB[@]}" shell settings get system peak_refresh_rate 2>/dev/null | tr -d '\r')"
ORIG_MIN="$("${ADB[@]}" shell settings get system min_refresh_rate 2>/dev/null | tr -d '\r')"
printf 'peak_refresh_rate=%s\nmin_refresh_rate=%s\n' "$ORIG_PEAK" "$ORIG_MIN" > "$REPO_ROOT/config/original-values.txt"

AUDIO_UID="$("${ADB[@]}" shell 'cmd package list packages -U com.activision.callofduty.shooter' 2>/dev/null | sed -n 's/.*uid://p' | head -n1 | tr -d '\r')"
AUDIO_UID="${AUDIO_UID:--1}"

echo "[*] Preparo KeepHz detached: ${WIDTH}x${HEIGHT}@${FPS}, $((BITRATE/1000000)) Mbps..."
"${ADB[@]}" shell 'cmd game mode custom com.activision.callofduty.shooter' >/dev/null 2>&1 || true
"${ADB[@]}" shell 'cmd game set --fps 120 com.activision.callofduty.shooter' >/dev/null 2>&1 || true
"${ADB[@]}" shell 'service call AGPService 251 s16 com.activision.callofduty.shooter i32 120' >/dev/null 2>&1 || true
"${ADB[@]}" shell 'service call AGPService 154 i32 120' >/dev/null 2>&1 || true
"${ADB[@]}" shell 'pkill -f com.honor.bypass.KeepHz' >/dev/null 2>&1 || true
sleep 1
"${ADB[@]}" push "$REPO_ROOT/tools/keephz.jar" /data/local/tmp/keephz.jar >/dev/null

REMOTE_CMD="env CLASSPATH=/data/local/tmp/keephz.jar app_process /data/local/tmp com.honor.bypass.KeepHz $PORT $WIDTH $HEIGHT $FPS $BITRATE $OBS_PORT $AUDIO_UID 0 0"
if "${ADB[@]}" shell 'command -v setsid >/dev/null 2>&1'; then
  REMOTE_CMD="setsid $REMOTE_CMD"
fi
"${ADB[@]}" shell "nohup sh -c '$REMOTE_CMD' </dev/null >/data/local/tmp/keephz-detached.log 2>&1 &" </dev/null
sleep 3

if ! "${ADB[@]}" shell 'ps -ef | grep -v grep | grep -q com.honor.bypass.KeepHz'; then
  echo "[-] Il daemon detached non è rimasto attivo." >&2
  "${ADB[@]}" shell 'tail -n 30 /data/local/tmp/keephz-detached.log' >&2 || true
  exit 1
fi

"${ADB[@]}" shell 'service call AGPService 251 s16 com.activision.callofduty.shooter i32 120' >/dev/null 2>&1 || true
"${ADB[@]}" shell 'service call AGPService 154 i32 120' >/dev/null 2>&1 || true
"${ADB[@]}" shell 'am start -n com.activision.callofduty.shooter/com.tencent.tmgp.cod.CODMainActivity' >/dev/null 2>&1 || true

READY=0
for _ in $(seq 1 15); do
  if timeout 1 bash -c "exec 3<>/dev/tcp/${TABLET_IP}/${OBS_PORT}" 2>/dev/null; then
    READY=1
    break
  fi
  sleep 1
done
if [ "$READY" -ne 1 ]; then
  echo "[-] Daemon attivo sul tablet ma porta ${TABLET_IP}:${OBS_PORT} non raggiungibile." >&2
  exit 1
fi

echo "[+] Daemon detached attivo e porta ${TABLET_IP}:${OBS_PORT} raggiungibile."
echo "[+] Ora puoi scollegare USB e avviare:"
echo "    ./scripts/record-wireless-preview.sh ${TABLET_IP}"
echo "[!] Il daemon continua a codificare finché non ricolleghi USB e lanci ./scripts/keephz.sh stop, oppure riavvii il tablet."
