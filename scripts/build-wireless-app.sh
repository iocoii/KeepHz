#!/usr/bin/env bash
# Costruisce KeepHz Wireless.apk senza Gradle: aapt2 + javac + d8 + zipalign + apksigner.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SDK_ROOT="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}"

ANDROID_JAR=$(find "$SDK_ROOT/platforms" -name android.jar 2>/dev/null | sort -V | tail -n1)
BUILD_TOOLS=$(find "$SDK_ROOT/build-tools" -maxdepth 1 -mindepth 1 -type d 2>/dev/null | sort -V | tail -n1)
[ -n "$ANDROID_JAR" ] && [ -n "$BUILD_TOOLS" ] || { echo "[-] SDK Android non trovato" >&2; exit 1; }
AAPT2="$BUILD_TOOLS/aapt2"; D8="$BUILD_TOOLS/d8"; ZIPALIGN="$BUILD_TOOLS/zipalign"; APKSIGNER="$BUILD_TOOLS/apksigner"

OUT="$REPO_ROOT/tools/KeepHzWireless.apk"
KS="$REPO_ROOT/tools/keephz-app-debug.keystore"
if [ ! -s "$KS" ]; then
  keytool -genkeypair -v -keystore "$KS" -storepass android -keypass android \
    -alias keephz -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=KeepHz Debug, OU=dev, O=local, L=NA, S=NA, C=IT" >/dev/null 2>&1
fi

BUILD_DIR="/tmp/keephz_app_build_$$"
mkdir -p "$BUILD_DIR/classes" "$BUILD_DIR/dex"
trap 'rm -rf "$BUILD_DIR"' EXIT

echo "[*] javac (app + MpegTsMuxer condiviso)…"
javac -nowarn \
  -classpath "$ANDROID_JAR" \
  -d "$BUILD_DIR/classes" \
  "$REPO_ROOT"/android-app/src/com/honor/keephzapp/*.java \
  "$REPO_ROOT"/src/com/honor/bypass/MpegTsMuxer.java

echo "[*] d8…"
find "$BUILD_DIR/classes" -name '*.class' -print0 | xargs -0 "$D8" --release --min-api 29 --lib "$ANDROID_JAR" --output "$BUILD_DIR/dex"

echo "[*] aapt2 link…"
"$AAPT2" link -o "$BUILD_DIR/base.apk" -I "$ANDROID_JAR" \
  --manifest "$REPO_ROOT/android-app/AndroidManifest.xml" \
  --min-sdk-version 29 --target-sdk-version 34 \
  --version-code 4 --version-name 1.3

echo "[*] Packaging + signing…"
cd "$BUILD_DIR/dex" && zip -q "$BUILD_DIR/base.apk" classes.dex
"$ZIPALIGN" -f 4 "$BUILD_DIR/base.apk" "$BUILD_DIR/aligned.apk"
"$APKSIGNER" sign --ks "$KS" --ks-pass pass:android --key-pass pass:android --out "$OUT" "$BUILD_DIR/aligned.apk"
"$APKSIGNER" verify "$OUT" >/dev/null
echo "[+] $OUT ($(stat -c%s "$OUT") bytes)"
