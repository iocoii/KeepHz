#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TABLET_IP="${1:-192.0.2.10}"
FPS="${2:-60}"
BITRATE="${3:-10000000}"
USB_SERIAL="${USB_SERIAL:-$(adb devices | awk '$2=="device" && $1 !~ /:/ {print $1; exit}')}"
APK_DIR="$REPO_ROOT/tools/android-helper-apks"

if [ -z "$USB_SERIAL" ]; then
  echo "[-] Tablet USB non trovato." >&2
  exit 1
fi
case "$FPS" in 30|60|120) ;; *) echo "Uso: $0 [IP_TABLET] [30|60|120] [bitrate]" >&2; exit 2;; esac

ADB_USB=(adb -s "$USB_SERIAL")
for apk in "$APK_DIR/shizuku-v13.6.0.apk" "$APK_DIR/ashell-you-v7.4.0.apk"; do
  [ -s "$apk" ] || { echo "[-] APK mancante: $apk" >&2; exit 1; }
done

"${ADB_USB[@]}" shell pm path moe.shizuku.privileged.api >/dev/null 2>&1 || "${ADB_USB[@]}" install "$APK_DIR/shizuku-v13.6.0.apk" >/dev/null
"${ADB_USB[@]}" shell pm path in.hridayan.ashell >/dev/null 2>&1 || "${ADB_USB[@]}" install "$APK_DIR/ashell-you-v7.4.0.apk" >/dev/null

# Remove legacy tcpip mode: on MagicOS it conflicts with Android's TLS wireless debugging.
"${ADB_USB[@]}" usb >/dev/null 2>&1 || true
sleep 3
USB_SERIAL="$(adb devices | awk '$2=="device" && $1 !~ /:/ {print $1; exit}')"
ADB_USB=(adb -s "$USB_SERIAL")
"${ADB_USB[@]}" shell settings put global adb_wifi_enabled 1 >/dev/null 2>&1 || true
adb disconnect >/dev/null 2>&1 || true
sleep 2

echo "[*] Cerco la porta TLS ufficiale e mi collego dal trasporto Wi-Fi..."
WIFI_SERIAL=""
while IFS= read -r port; do
  candidate="${TABLET_IP}:${port}"
  timeout 3 adb connect "$candidate" >/dev/null 2>&1 || true
  if [ "$(timeout 2 adb -s "$candidate" get-state 2>/dev/null || true)" = device ]; then
    WIFI_SERIAL="$candidate"
    break
  fi
done < <(python3 "$REPO_ROOT/tools/find_adb_wireless.py" "$TABLET_IP")

if [ -z "$WIFI_SERIAL" ]; then
  echo "[-] Nessun trasporto ADB TLS raggiungibile. Lascia aperta la schermata Debug wireless e riprova." >&2
  exit 1
fi
echo "[+] Trasporto ADB wireless: $WIFI_SERIAL"
ADB_WIFI=(adb -s "$WIFI_SERIAL")

unzip -p "$APK_DIR/shizuku-v13.6.0.apk" lib/arm64-v8a/libshizuku.so > /tmp/keephz-shizuku-starter
unzip -p "$APK_DIR/shizuku-v13.6.0.apk" assets/rish_shizuku.dex > /tmp/keephz-rish.dex
"${ADB_WIFI[@]}" push /tmp/keephz-shizuku-starter /data/local/tmp/shizuku_starter >/dev/null
"${ADB_WIFI[@]}" push /tmp/keephz-rish.dex /data/local/tmp/rish_shizuku.dex >/dev/null
"${ADB_WIFI[@]}" push "$REPO_ROOT/tools/keephz.jar" /data/local/tmp/keephz.jar >/dev/null
"${ADB_WIFI[@]}" shell 'chmod 755 /data/local/tmp/shizuku_starter; chmod 400 /data/local/tmp/rish_shizuku.dex'

APK_PATH="$("${ADB_WIFI[@]}" shell pm path moe.shizuku.privileged.api | tr -d '\r' | sed 's/^package://')"
"${ADB_WIFI[@]}" shell "/data/local/tmp/shizuku_starter --apk='$APK_PATH'" >/dev/null
sleep 3
"${ADB_WIFI[@]}" shell 'pm grant in.hridayan.ashell moe.shizuku.manager.permission.API_V23' >/dev/null 2>&1 || true

AUDIO_UID="$("${ADB_WIFI[@]}" shell 'cmd package list packages -U com.activision.callofduty.shooter' | sed -n 's/.*uid://p' | head -n1 | tr -d '\r')"
AUDIO_UID="${AUDIO_UID:--1}"
cat > /tmp/keephz-shizuku-start.sh <<EOF
#!/system/bin/sh
pkill -f com.honor.bypass.KeepHz 2>/dev/null || true
cmd game mode custom com.activision.callofduty.shooter 2>/dev/null || true
cmd game set --fps 120 com.activision.callofduty.shooter 2>/dev/null || true
service call AGPService 251 s16 com.activision.callofduty.shooter i32 120 >/dev/null 2>&1 || true
service call AGPService 154 i32 120 >/dev/null 2>&1 || true
nohup setsid env CLASSPATH=/data/local/tmp/keephz.jar app_process /data/local/tmp com.honor.bypass.KeepHz 12345 1920 1200 $FPS $BITRATE 12347 $AUDIO_UID 0 0 </dev/null >/data/local/tmp/keephz-shizuku.log 2>&1 &
sleep 3
am start -n com.activision.callofduty.shooter/com.tencent.tmgp.cod.CODMainActivity >/dev/null 2>&1 || true
EOF
"${ADB_WIFI[@]}" push /tmp/keephz-shizuku-start.sh /data/local/tmp/keephz-shizuku-start.sh >/dev/null
"${ADB_WIFI[@]}" shell chmod 755 /data/local/tmp/keephz-shizuku-start.sh

# rish runs the command from the persistent Shizuku server, not from the USB adb cgroup.
timeout 12 "${ADB_WIFI[@]}" shell 'RISH_APPLICATION_ID=in.hridayan.ashell CLASSPATH=/data/local/tmp/rish_shizuku.dex app_process /system/bin --nice-name=rish rikka.shizuku.shell.ShizukuShellLoader -c "sh /data/local/tmp/keephz-shizuku-start.sh"' >/dev/null 2>&1 || true

READY=0
for _ in $(seq 1 20); do
  if timeout 1 bash -c "exec 3<>/dev/tcp/${TABLET_IP}/12347" 2>/dev/null; then READY=1; break; fi
  sleep 1
done
if [ "$READY" -ne 1 ]; then
  echo "[-] KeepHz non ha aperto la porta 12347." >&2
  "${ADB_WIFI[@]}" shell tail -n 30 /data/local/tmp/keephz-shizuku.log >&2 || true
  exit 1
fi

if ! "${ADB_WIFI[@]}" shell 'ps -ef | grep -v grep | grep -q shizuku_server'; then
  echo "[-] Shizuku server non attivo." >&2
  exit 1
fi

echo "$WIFI_SERIAL" > "$REPO_ROOT/config/adb-wireless-serial"
echo "[+] Shizuku e KeepHz sono stati avviati dal trasporto ADB wireless."
echo "[+] Ora scollega USB; la porta 12347 deve restare attiva."
