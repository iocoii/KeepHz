#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ADB=(adb)
if [ -n "${ADB_SERIAL:-}" ]; then
    ADB+=(-s "$ADB_SERIAL")
fi

for tool in adb python3; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "[-] doctor: $tool not found; install it before running diagnostics." >&2
        exit 1
    fi
done
if [ "$("${ADB[@]}" get-state 2>/dev/null || true)" != "device" ]; then
    echo "[-] doctor: no authorized ADB device selected. Connect an HONOR device and authorize USB debugging; set ADB_SERIAL when multiple devices are connected." >&2
    exit 1
fi

TMP_DIR=$(mktemp -d)
trap 'rm -rf "$TMP_DIR"' EXIT

# Only read-only shell commands. Keep failures separate from an empty result.
probe() {
    local name="$1"
    shift
    if "${ADB[@]}" "$@" > "$TMP_DIR/$name" 2>/dev/null; then
        touch "$TMP_DIR/$name.ok"
    fi
}

for prop in ro.product.brand ro.product.model ro.product.device ro.build.version.magic \
    ro.build.version.release ro.build.display.id ro.soc.model ro.board.platform; do
    probe "$prop" shell getprop "$prop"
done
probe wm_size shell wm size
probe wm_density shell wm density
probe display shell dumpsys display
probe services shell service list

for dir in /system/lib64 /vendor/lib64 /system_ext/lib64 /product/lib64; do
    name="lib_${dir//\//_}"
    probe "$name" shell "if [ -d $dir ]; then find $dir -name libagp.so; fi"
done

# Download only matching library paths, inspect bytes locally, then delete them.
index=0
while IFS= read -r path; do
    path="${path%$'\r'}"
    if [[ ! "$path" =~ ^/(system|vendor|system_ext|product)/lib64/([a-zA-Z0-9_.-]+/)*libagp\.so$ ]]; then
        continue
    fi
    index=$((index + 1))
    binary="$TMP_DIR/libagp.$index"
    status=UNKNOWN
    if "${ADB[@]}" exec-out cat "$path" > "$binary" 2>/dev/null && [ -s "$binary" ]; then
        if python3 - "$binary" <<'PY'
import pathlib
import sys
sys.exit(0 if b"EncodeVirtualTest" in pathlib.Path(sys.argv[1]).read_bytes() else 1)
PY
        then
            status=OK
        else
            status=MISSING
        fi
    fi
    rm -f "$binary"
    printf '%s\t%s\n' "$path" "$status" >> "$TMP_DIR/libraries"
done < <(cat "$TMP_DIR"/lib_* | sort -u)

python3 "$REPO_ROOT/tools/device_report.py" "$TMP_DIR" "$REPO_ROOT/results/devices"
