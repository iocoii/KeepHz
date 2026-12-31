#!/usr/bin/env bash
set -euo pipefail

# Same device as keephz.sh when more than one is connected.
adb() { command "${ADB_BIN:-adb}" ${ADB_SERIAL:+-s "$ADB_SERIAL"} "$@"; }

echo "================================================================"
echo "   KeepHz: stop and restore the display settings"
echo "================================================================"

# 1. Stop any background streaming engine processes
echo "[*] Stopping local streaming engines..."
if [ -f "logs/stream_server.pid" ]; then
    PID=$(cat logs/stream_server.pid 2>/dev/null || true)
    if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
        kill -9 "$PID" || true
    fi
    rm -f logs/stream_server.pid
fi
pkill -9 -f "it.keephz.engine.KeepHz" 2>/dev/null || true

# 2. Terminate Android tablet background stream processes
echo "[*] Cleaning up tablet background processes & virtual displays..."
# The brackets keep pkill from matching, and killing, the shell that runs it.
adb shell "pkill -9 -f '[K]eepHz' 2>/dev/null || true" || true
adb forward --remove tcp:12345 2>/dev/null || true

# 3. Restore Game Manager settings for the selected package, when one was used
if [ -n "${GAME_PACKAGE:-}" ]; then
    echo "[*] Resetting Game Manager settings for ${GAME_PACKAGE}..."
    adb shell "cmd game reset $GAME_PACKAGE" >/dev/null 2>&1 || true
fi

# 4. Clear user preferred display mode override
echo "[*] Clearing DisplayManager user preferred display mode..."
adb shell "cmd display clear-user-preferred-display-mode 0" >/dev/null 2>&1 || true

# 5. Restore original refresh rate settings from backup if available
if [ -f "config/original-values.txt" ]; then
    echo "[*] Restoring settings from config/original-values.txt..."
    source config/original-values.txt
    for key in peak_refresh_rate min_refresh_rate; do
        value="${!key:-null}"
        # "null" means the device had no value of its own: leave it without one.
        if [ "$value" = "null" ]; then command="delete system $key"; else command="put system $key $value"; fi
        adb shell "settings $command" >/dev/null 2>&1 || true
    done
fi

# 6. Ensure system packages are enabled
echo "[*] Verifying system packages status..."
adb shell "cmd package install-existing com.hihonor.android.hnaps" >/dev/null 2>&1 || true
adb shell "cmd package install-existing com.hihonor.iaware" >/dev/null 2>&1 || true
adb shell "cmd package install-existing com.hihonor.awareness" >/dev/null 2>&1 || true

# 7. Bring the selected game back to foreground to trigger a clean refresh sync
if [ -n "${GAME_PACKAGE:-}" ]; then
    adb shell "monkey -p $GAME_PACKAGE -c android.intent.category.LAUNCHER 1" >/dev/null 2>&1 || true
fi

sleep 1
SF_RATE=$(adb shell "dumpsys SurfaceFlinger" | grep -a 'activeFrameRateMode=' | head -n 1 || echo "unknown")
echo "[+] Active Display Mode: $SF_RATE"
echo ""
echo "[+] Restore completed successfully! Tablet is back to default."
echo "================================================================"
