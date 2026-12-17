#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# File managers may run scripts without a terminal. Keep setup/errors visible.
if [[ ! -t 1 && -z "${KEEPHZ_IN_TERMINAL:-}" && ( -n "${DISPLAY:-}" || -n "${WAYLAND_DISPLAY:-}" ) ]]; then
    export KEEPHZ_IN_TERMINAL=1
    for terminal in x-terminal-emulator gnome-terminal konsole xterm; do
        if command -v "$terminal" >/dev/null 2>&1; then
            case "$terminal" in
                gnome-terminal) exec "$terminal" -- bash "$ROOT/Start-KeepHz.sh" "$@" ;;
                *) exec "$terminal" -e bash "$ROOT/Start-KeepHz.sh" "$@" ;;
            esac
        fi
    done
fi

failed() {
    echo 'KeepHz could not start. See docs/START_HERE.md for help.' >&2
    if [[ -t 0 ]]; then read -r -p 'Press Enter to close...' _; fi
}
trap failed ERR
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo 'Python 3.10 or newer is required. Install Python 3 using your Software app.' >&2
    echo 'Ubuntu/Debian: sudo apt install python3 | Fedora: sudo dnf install python3 | Arch: sudo pacman -S python' >&2
    false
fi
cd -- "$ROOT"
# Ctrl+C is the normal way to close the dashboard.
status=0
python3 "$ROOT/packaging/linux/bootstrap.py" "$@" || status=$?
if (( status != 0 && status != 130 )); then
    failed
fi
exit "$status"
