#!/usr/bin/env bash
# Contract tests for the MPEG-TS muxer on a desktop JVM: no tablet, no adb, no Android runtime.
# The muxer only imports java.io/java.util, which is what makes this possible at all.
set -uo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT" || exit 2
OUT=/tmp/mux-contract-classes
rm -rf "$OUT"; mkdir -p "$OUT"
if ! javac -d "$OUT" src/it/keephz/engine/MpegTsMuxer.java tests/mux/MuxerContractTest.java 2>/tmp/mux-contract-javac.log; then
  echo "[-] compilation failed:"; sed 's/^/    /' /tmp/mux-contract-javac.log | head -20; exit 2
fi
java -cp "$OUT" MuxerContractTest; rc=$?
echo "--- independent check of the stream (ts_diag audit) ---"
if [ -s /tmp/mux-contract.ts ]; then ./tools/ts_diag.py audit /tmp/mux-contract.ts 2>&1 | tail -4 | sed 's/^/    /'; fi
exit $rc
