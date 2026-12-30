#!/usr/bin/env bash
# Build the standalone recorder APK without Gradle.  ./android-recorder/build.sh [--install]
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SDK="${ANDROID_HOME:-$HOME/Android/Sdk}"
TOOLS="$SDK/build-tools/${KEEPHZ_BUILD_TOOLS:-35.0.0}"
JAR="$SDK/platforms/${KEEPHZ_ANDROID_PLATFORM:-android-35}/android.jar"
KEYSTORE="${KEYSTORE:-$HOME/.android/debug.keystore}"
export KS_PASS="${KS_PASS:-android}"
OUT="$DIR/../build/recorder"
rm -rf "$OUT"; mkdir -p "$OUT/obj" "$OUT/dex" "$OUT/gen"
# One design: the page uses the dashboard's own stylesheet and chart code.
cp "$DIR/../tools/keephz_ui/style.css" "$DIR/../tools/keephz_ui/chart.js" "$DIR/assets/"
"$TOOLS/aapt2" compile --dir "$DIR/res" -o "$OUT/res.zip"
"$TOOLS/aapt2" link -o "$OUT/base.apk" -I "$JAR" --manifest "$DIR/AndroidManifest.xml" -A "$DIR/assets" --java "$OUT/gen" "$OUT/res.zip"
javac -nowarn --release 11 -cp "$JAR" -d "$OUT/obj" "$OUT"/gen/it/keephz/recorder/R.java "$DIR"/src/it/keephz/recorder/*.java
"$TOOLS/d8" --min-api 29 --lib "$JAR" --output "$OUT/dex" "$OUT"/obj/it/keephz/recorder/*.class
(cd "$OUT/dex" && zip -q ../base.apk classes.dex)
"$TOOLS/zipalign" -f 4 "$OUT/base.apk" "$OUT/aligned.apk"
"$TOOLS/apksigner" sign --ks "$KEYSTORE" --ks-pass env:KS_PASS --out "$OUT/KeepHz.apk" "$OUT/aligned.apk"
echo "[+] $OUT/KeepHz.apk"
[ "${1:-}" = "--install" ] && "${ADB:-adb}" install -r "$OUT/KeepHz.apk"
true
