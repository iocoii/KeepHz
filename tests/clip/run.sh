#!/usr/bin/env bash
# The memory that holds the last seconds for "Save clip", tested on a desktop JVM.
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
javac -d "$OUT" android-recorder/src/it/keephz/recorder/ClipBuffer.java tests/clip/ClipBufferTest.java
java -cp "$OUT" it.keephz.recorder.ClipBufferTest
