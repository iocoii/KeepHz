#!/usr/bin/env bash
# Build tools/keephz.jar from src/ with the Android SDK's javac + d8.
#
# The SDK location is never assumed: set ANDROID_HOME (or ANDROID_SDK_ROOT) and
# the newest installed platform/build-tools are used, or pass ANDROID_JAR and
# D8_BIN explicitly (that is what CI does).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

find_sdk() {
    local candidate
    for candidate in "${ANDROID_HOME:-}" "${ANDROID_SDK_ROOT:-}" \
                     "$HOME/Android/Sdk" "$HOME/Library/Android/sdk" \
                     "${LOCALAPPDATA:-}/Android/Sdk"; do
        [ -n "$candidate" ] && [ -d "$candidate" ] && printf '%s\n' "$candidate" && return 0
    done
    return 1
}

# The jar validated on the tablet was built against android-35 with build-tools
# 35.0.0. Prefer exactly that toolchain so a rebuild is comparable; only fall
# back to the newest installed version when it is absent.
PREFERRED_PLATFORM="${KEEPHZ_ANDROID_PLATFORM:-android-35}"
PREFERRED_BUILD_TOOLS="${KEEPHZ_BUILD_TOOLS:-35.0.0}"

if [ -z "${ANDROID_JAR:-}" ]; then
    if ! SDK_ROOT=$(find_sdk); then
        echo "error: no Android SDK found." >&2
        echo "       set ANDROID_HOME, or install one with:" >&2
        echo "       sdkmanager 'platforms;android-35' 'build-tools;35.0.0'" >&2
        exit 1
    fi
    if [ -f "$SDK_ROOT/platforms/$PREFERRED_PLATFORM/android.jar" ]; then
        ANDROID_JAR="$SDK_ROOT/platforms/$PREFERRED_PLATFORM/android.jar"
    else
        ANDROID_JAR=$(find "$SDK_ROOT/platforms" -name android.jar 2>/dev/null | sort -V | tail -n 1)
    fi
fi
[ -n "$ANDROID_JAR" ] && [ -f "$ANDROID_JAR" ] || {
    echo "error: android.jar not found (set ANDROID_JAR or install a platform)." >&2
    exit 1
}

if [ -z "${D8_BIN:-}" ]; then
    if ! SDK_ROOT="${SDK_ROOT:-$(find_sdk)}"; then
        echo "error: no Android SDK found for d8 (set D8_BIN)." >&2
        exit 1
    fi
    if [ -x "$SDK_ROOT/build-tools/$PREFERRED_BUILD_TOOLS/d8" ]; then
        D8_BIN="$SDK_ROOT/build-tools/$PREFERRED_BUILD_TOOLS/d8"
    else
        D8_BIN=$(find "$SDK_ROOT/build-tools" -type f -name d8 2>/dev/null | sort -V | tail -n 1)
    fi
fi
[ -n "$D8_BIN" ] && [ -e "$D8_BIN" ] || {
    echo "error: d8 not found (set D8_BIN or install build-tools)." >&2
    exit 1
}

echo "[*] Using Android JAR: $ANDROID_JAR"
echo "[*] Using d8: $D8_BIN"

BUILD_DIR="$(mktemp -d "${TMPDIR:-/tmp}/keephz_build.XXXXXX")"
trap 'rm -rf "$BUILD_DIR"' EXIT

SOURCES=("$REPO_ROOT"/src/it/keephz/engine/*.java)
echo "[*] Compiling ${#SOURCES[@]} Java source files..."
javac -nowarn -cp "$ANDROID_JAR" -d "$BUILD_DIR" "${SOURCES[@]}"

echo "[*] Converting bytecode to DEX..."
"$D8_BIN" --lib "$ANDROID_JAR" "$BUILD_DIR"/it/keephz/engine/*.class --output "$BUILD_DIR/"

echo "[*] Packaging DEX into tools/keephz.jar..."
mkdir -p "$REPO_ROOT/tools"
# Byte-identical rebuilds: d8 emits a deterministic classes.dex, but the `jar`
# tool stamps entry times with the clock and injects a Created-By line naming
# the local JDK, so two builds of the same source differed. Packaging is done
# here instead: fixed entry dates, a fixed manifest, deterministic entry order
# and STORED (no zlib version dependency), so a published sha256 can be
# reproduced by anyone who runs this script.
python3 - "$REPO_ROOT/tools/keephz.jar" "$BUILD_DIR/classes.dex" <<'PY'
import os, sys, zipfile

out, dex_path = sys.argv[1], sys.argv[2]
manifest = b"Manifest-Version: 1.0\r\n\r\n"
with open(dex_path, "rb") as handle:
    dex = handle.read()

entries = (("META-INF/MANIFEST.MF", manifest), ("classes.dex", dex))
tmp = out + ".tmp"
with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as archive:
    for name, data in entries:
        info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_STORED
        info.external_attr = 0o644 << 16
        archive.writestr(info, data)
os.replace(tmp, out)
PY

echo "[+] Built $REPO_ROOT/tools/keephz.jar ($(wc -c < "$REPO_ROOT/tools/keephz.jar") bytes)"
if command -v sha256sum >/dev/null 2>&1; then
    echo "[+] SHA256 $(sha256sum "$REPO_ROOT/tools/keephz.jar" | cut -d' ' -f1)"
fi
