#!/usr/bin/env bash
# Native frame-ID source, for devices that keep the browser below the panel rate.
#   ./benchmark/pattern-app/build.sh [--install]
# Needs ANDROID_HOME (platform android-35, build-tools 35.0.0), a JDK and the debug keystore.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SDK="${ANDROID_HOME:-$HOME/Android/Sdk}"
TOOLS="$SDK/build-tools/${KEEPHZ_BUILD_TOOLS:-35.0.0}"
JAR="$SDK/platforms/${KEEPHZ_ANDROID_PLATFORM:-android-35}/android.jar"
KEYSTORE="${KEYSTORE:-$HOME/.android/debug.keystore}"
OUT="$DIR/../../build/pattern-app"
rm -rf "$OUT"; mkdir -p "$OUT/obj" "$OUT/dex"
"$TOOLS/aapt2" link -o "$OUT/base.apk" -I "$JAR" --manifest "$DIR/AndroidManifest.xml"
javac --release 11 -cp "$JAR" -d "$OUT/obj" "$DIR"/src/it/keephz/pattern/Main.java
"$TOOLS/d8" --min-api 30 --lib "$JAR" --output "$OUT/dex" "$OUT"/obj/it/keephz/pattern/*.class
(cd "$OUT/dex" && zip -q ../base.apk classes.dex)
"$TOOLS/zipalign" -f 4 "$OUT/base.apk" "$OUT/aligned.apk"
"$TOOLS/apksigner" sign --ks "$KEYSTORE" --ks-pass pass:android --out "$OUT/pattern.apk" "$OUT/aligned.apk"
echo "[+] $OUT/pattern.apk"
[ "${1:-}" = "--install" ] && "${ADB:-adb}" install -r "$OUT/pattern.apk"
true
