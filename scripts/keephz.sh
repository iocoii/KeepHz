#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Audio capture defaults to all device playback. Set GAME_PACKAGE to capture
# one application in isolation and to apply the per-game 120 Hz grants.
GAME_PACKAGE="${GAME_PACKAGE:-}"
if [[ -n "$GAME_PACKAGE" && ! "$GAME_PACKAGE" =~ ^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$ ]]; then
    echo "[-] GAME_PACKAGE must be an Android package name when set." >&2
    exit 1
fi

# --- optional wireless profile ----------------------------------------
# Recorded before any default is applied, so "unset" stays distinguishable from
# "0" and "". Precedence: explicit environment > config/wireless.conf > defaults.
_ENV_TRANSPORT="${TRANSPORT-}" _ENV_WIFI_HOST="${WIFI_HOST-}" _ENV_WIFI_PORT="${WIFI_PORT-}"
_ENV_FPS="${FPS-}" _ENV_BITRATE="${BITRATE-}"
_ENV_WIDTH="${WIDTH-}" _ENV_HEIGHT="${HEIGHT-}"
if [ -f "$REPO_ROOT/config/wireless.conf" ]; then
    . "$REPO_ROOT/config/wireless.conf"
fi

PORT="${PORT:-12345}"
OBS_PORT="${OBS_PORT:-12347}"
export OBS_PORT   # the dashboard preview reads it
AUTO_SIZE=0
if [ -z "${_ENV_WIDTH:-${WIDTH:-}}" ] && [ -z "${_ENV_HEIGHT:-${HEIGHT:-}}" ]; then
    AUTO_SIZE=1
fi
WIDTH="${_ENV_WIDTH:-${WIDTH:-1920}}"
HEIGHT="${_ENV_HEIGHT:-${HEIGHT:-1200}}"
FPS="${_ENV_FPS:-${FPS:-60}}"          # Default recommended: 60 FPS
BITRATE="${_ENV_BITRATE:-${BITRATE:-0}}"   # 0 = auto based on FPS; leaner for Wi-Fi

# Quale binario installare/avviare: di default il jar costruito da ./scripts/build.sh.
# JAR_PATH=tools/keephz-known-good.jar serve per l'A/B contro l'ultimo commit noto-buono.
JAR_PATH="${JAR_PATH:-$REPO_ROOT/tools/keephz.jar}"

PLAYER="ffplay"
# Playback PTS compensation in microseconds.  Keep 0: the AudioPolicy loopback
# already timestamps every block at its real DAC render time (see notes §6), and
# both tracks share one clock inside the MPEG-TS, so OBS needs no offset.
AUDIO_COMP_US="${AUDIO_COMP_US:-0}"
# Pre-encoder audio gain in dB.  The playback tap is post-volume, so raising this
# (e.g. AUDIO_GAIN_DB=12) boosts the OBS feed while the tablet stays quiet.
AUDIO_GAIN_DB="${AUDIO_GAIN_DB:-0}"
# TRANSPORT=usb keeps today's behaviour exactly (media flows through adb forward).
# TRANSPORT=wifi makes the tablet dial WIFI_HOST:WIFI_PORT and push the very same
# MPEG-TS over the LAN; USB stays available in parallel because the listening
# sockets are not removed.
TRANSPORT="${_ENV_TRANSPORT:-${TRANSPORT:-usb}}"
WIFI_HOST="${_ENV_WIFI_HOST:-${WIFI_HOST:-}}"
# Inbound TCP port the tablet dials on the PC (1234x family, next to 12347).
WIFI_PORT="${_ENV_WIFI_PORT:-${WIFI_PORT:-12348}}"
# MODE=benchmark keeps the video path, disables audio, binds to loopback only and skips the
# vendor frame-rate grants: it exists so one measurement changes one thing.
MODE="${MODE:-usb}"
# BYPASS selects the ablation arm: full, noname, nogroup, none (see scripts/benchmark-frames.sh).
BYPASS="${BYPASS:-full}"
# VD_REFRESH: 0 keeps the legacy createVirtualDisplay call, whose AOSP refresh is 60 Hz by
# construction. Set it to the panel rate (e.g. 120) to request one explicitly on Android 14+.
VD_REFRESH="${VD_REFRESH:-0}"
# Plain `adb` is unambiguous with a single device, wired or wireless. Set
# ADB_SERIAL (ip:port) when both a USB and a wireless adb session exist.
# restore.sh is a separate process and needs them too, also when they come from wireless.conf.
[ -z "${ADB_SERIAL:-}" ] || export ADB_SERIAL
[ -z "${GAME_PACKAGE:-}" ] || export GAME_PACKAGE
if [ -n "${ADB_SERIAL:-}" ]; then
    ADB="adb -s $ADB_SERIAL"
else
    ADB="adb"
fi

usage() {
    cat <<EOF
KeepHz — dispositivo HONOR — Configurable Low-Latency A/V Capture Engine
Usage: $0 <command> [options]

Commands:
  start [30|60|120] [bitrate_bps]     Start the KeepHz A/V capture engine on tablet (Default: 60 FPS)
  obs   [30|60|120]                   LAUNCH OBS STREAM BRIDGE: Starts engine + OBS source bridge (UDP/SRT)
  view  [30|60|120] [ffplay|mpv]       LIVE PREVIEW ONLY: Zero-latency window on PC (no file saved)
  record [30|60|120] [output.mp4]     RECORDING TO FILE: Saves lossless A/V stream to recordings/
  view-record [30|60|120]             LIVE PREVIEW + RECORDING simultaneously
  measure <video> [options]           Analyze decoded frame IDs from a benchmark clip
  wifi  <PC_LAN_ip> [30|60|120]        WIRELESS MODE: engine + outbound MPEG-TS to the PC (no cable for media)
  pull  <TABLET_LAN_ip> [30|60|120]    WIRELESS (dial-out): PC connects to the tablet, no firewall rules needed
  relay [bind_ip]                     Run the receiver waiting for the tablet (push mode)
  relay-pull <TABLET_LAN_ip>          Run the receiver dialling the tablet (pull mode)
  adb-wifi [tablet_ip]                Move adb itself to TCP so control/debug is cable-free too
  config                              Show the resolved transport/bitrate profile (no device access)
  doctor                              Read-only device compatibility report (saved in results/devices/)
  ui [--port 8120] [--no-browser]      Open the local browser dashboard (Python 3.10+)
  status                              Check tablet refresh rate, SurfaceFlinger mode, and thermals
  stop                                Stop stream engine and restore all tablet settings
  build                               Rebuild tools/keephz.jar from Java source

Examples:
  $0 obs 60                           # Start complete 60 FPS Video + Internal Audio pipeline for OBS Studio
  $0 start 60                         # Start 60 FPS capture daemon on tablet
  $0 view 60                          # Open real-time 60 FPS live preview (no file written)
  $0 record 60                        # Save 60 FPS video + internal audio to recordings/keephz_...mp4
  $0 measure run.ts --target 120      # Analyze an original frame-ID benchmark capture
  $0 wifi 192.0.2.20 60             # Play wireless: tablet pushes A/V to the PC, OBS keeps 127.0.0.1:12347
  $0 relay                            # Receiver on the PC (then add the usual OBS source, unchanged)
  BITRATE=10000000 $0 pull 192.0.2.10 60   # Leaner Wi-Fi feed (measured: 60 FPS, 0 drops)
  $0 stop                             # Teardown and restore display settings
EOF
    exit 1
}

check_device() {
    if [ "$($ADB get-state 2>/dev/null || true)" != "device" ]; then
        echo "[-] Nessun dispositivo ADB autorizzato selezionato. Collegare un dispositivo HONOR; impostare ADB_SERIAL se necessario."
        exit 1
    fi
    MODEL=$($ADB shell getprop ro.product.model 2>/dev/null | tr -d '\r' || true)
    MODEL="${MODEL:-dispositivo HONOR}"
}

resolve_capture_size() {
    # Query only when starting capture, so config/build/relay remain offline.
    # A partial explicit size keeps the historical default for the other edge.
    if [ "$AUTO_SIZE" = "1" ] && command -v python3 >/dev/null 2>&1; then
        local size
        if size=$({ $ADB shell wm size 2>/dev/null || true; } | \
            python3 "$REPO_ROOT/tools/display_modes.py" capture-size); then
            read -r WIDTH HEIGHT <<< "$size"
        fi
    fi
}

cmd_start() {
    check_device
    resolve_capture_size
    if [ $# -ge 1 ] && [ -n "$1" ]; then
        FPS="$1"
    fi
    if [ $# -ge 2 ] && [ -n "$2" ]; then
        BITRATE="$2"
    fi

    # Set default bitrates if not specified
    if [ "$BITRATE" -le 0 ]; then
        case "$FPS" in
            30)  BITRATE=10000000 ;; # 10 Mbps
            60)  BITRATE=20000000 ;; # 20 Mbps (Recommended)
            120) BITRATE=30000000 ;; # 30 Mbps
            *)   BITRATE=20000000 ;;
        esac
    fi

    echo "================================================================"
    echo "   KeepHz Capture Engine — ${MODEL} — Starting Mode: ${FPS} FPS"
    echo "================================================================"
    echo "[*] Panel refresh and app present rate are not guaranteed; measure on your firmware."
    echo "[*] Video Config:   ${WIDTH}x${HEIGHT} @ ${FPS} FPS | Bitrate: $((BITRATE / 1000000)) Mbps (Port ${PORT})"
    echo "[*] Audio Config:   Playback-only AAC-LC Stereo @ 48 kHz | 128 kbps"
    echo "[*] OBS Transport:  Unified timestamped MPEG-TS (Port ${OBS_PORT})"
    WIRELESS_ARGS=""
    if [ "$TRANSPORT" = "pull" ]; then
        if [ -z "$WIFI_HOST" ]; then
            echo "[-] TRANSPORT=pull needs WIFI_HOST=<tablet LAN ip> (see: $0 pull <tablet ip>)"
            exit 1
        fi
        WIRELESS_ARGS=" - 0"
        MODE=lan
        echo "[!] LAN pull opens unauthenticated media ports. Use a trusted isolated network."
        echo "[*] Wireless:     PC dials ${WIFI_HOST}:${OBS_PORT} (no inbound firewall rule needed)"
    elif [ "$TRANSPORT" = "wifi" ]; then
        if [ -z "$WIFI_HOST" ]; then
            echo "[-] TRANSPORT=wifi needs WIFI_HOST=<PC LAN ip> (see: $0 wifi <ip>)"
            exit 1
        fi
        WIRELESS_ARGS=" $WIFI_HOST $WIFI_PORT"
        echo "[*] Wireless:     tablet -> ${WIFI_HOST}:${WIFI_PORT} (no adb forward in the media path)"
    fi

    mkdir -p "$REPO_ROOT/config" "$REPO_ROOT/logs" "$REPO_ROOT/recordings"

    # 1. Backup original display settings
    ORIG_PEAK=$($ADB shell settings get system peak_refresh_rate 2>/dev/null || echo "120")
    ORIG_MIN=$($ADB shell settings get system min_refresh_rate 2>/dev/null || echo "120")
    cat <<EOF > "$REPO_ROOT/config/original-values.txt"
peak_refresh_rate=$ORIG_PEAK
min_refresh_rate=$ORIG_MIN
EOF

    # 2. Configure Game Mode 120 FPS for the selected game, when one is set
    if [ "$MODE" = "benchmark" ]; then
        echo "[*] Benchmark mode: vendor frame-rate grants are deliberately NOT applied."
    else
    if [ -n "$GAME_PACKAGE" ]; then
        echo "[*] Applying Game Mode 120 FPS intervention for ${GAME_PACKAGE}..."
        $ADB shell "cmd game mode custom $GAME_PACKAGE" >/dev/null 2>&1 || true
        $ADB shell "cmd game set --fps 120 $GAME_PACKAGE" >/dev/null 2>&1 || true
        echo "[*] Registering 120 FPS in HONOR AGPService (Tx 251 & Tx 154)..."
        $ADB shell "service call AGPService 251 s16 $GAME_PACKAGE i32 120" >/dev/null 2>&1 || true
    else
        echo "[*] Audio source: all device playback (no single-app package selected)."
        echo "[*] Registering the global 120 FPS grant in HONOR AGPService (Tx 154)..."
    fi
    $ADB shell "service call AGPService 154 i32 120" >/dev/null 2>&1 || true
    fi

    # 4. Stop any previous instance.
    $ADB shell "pkill -f com.honor.bypass.KeepHz" >/dev/null 2>&1 || true
    sleep 0.5

    # 5. Push DEX & Forward TCP Ports
    echo "[*] Pushing KeepHz engine to tablet..."
    $ADB push "$JAR_PATH" /data/local/tmp/keephz.jar >/dev/null 2>&1

    if [ "$TRANSPORT" != "usb" ]; then
        # The unified A/V endpoint is served by the receiver on this PC, so the
        # ${OBS_PORT} forward is deliberately skipped: it would collide with the
        # relay and would put the cable back into the media path. Raw HEVC stays
        # forwarded for cable-side preview and measurement.
        echo "[*] Wireless mode: forwarding raw HEVC tcp:${PORT} only (A/V comes over Wi-Fi)..."
        $ADB forward "tcp:${PORT}" "tcp:${PORT}"
        $ADB forward --remove "tcp:${OBS_PORT}" >/dev/null 2>&1 || true
    else
        echo "[*] Setting up TCP port forwards (Raw HEVC: tcp:${PORT} | Unified A/V: tcp:${OBS_PORT})..."
        $ADB forward "tcp:${PORT}" "tcp:${PORT}"
        $ADB forward "tcp:${OBS_PORT}" "tcp:${OBS_PORT}"
    fi

    # 6. Launch KeepHz daemon. -1 captures all playback; a package filters by UID.
    AUDIO_UID="-1"
    if [ -n "$GAME_PACKAGE" ]; then
        AUDIO_UID=$($ADB shell "cmd package list packages -U $GAME_PACKAGE 2>/dev/null" \
          | tr -d '\r' | awk -v package="package:$GAME_PACKAGE" '$1 == package {sub(/^uid:/, "", $2); split($2, ids, ","); print ids[1]; exit}' || true)
        AUDIO_UID="${AUDIO_UID:--1}"
    fi
    echo "[*] Launching KeepHz background daemon (playback UID: ${AUDIO_UID})..."
    # DETACH=1 (default) lancia il motore sotto setsid+nohup con log dentro il tablet.
    # Perche': app_process e' figlio della sessione adb shell, quindi staccando il cavo
    # - o chiudendo il terminale - partiva un SIGHUP che uccideva lo streaming e il
    # player restava con la finestra nera su una porta che piu' non rispondeva. Cosi'
    # il cavo serve solo per avviare: poi il flusso vive di vita sua sul Wi-Fi, e il
    # portatile lo puo' prendere sia via adb forward sia dalla porta del tablet.
    if [ "${DETACH:-1}" = "1" ]; then
        $ADB shell "sh -c 'CLASSPATH=/data/local/tmp/keephz.jar setsid nohup app_process /data/local/tmp com.honor.bypass.KeepHz $PORT $WIDTH $HEIGHT $FPS $BITRATE $OBS_PORT $AUDIO_UID $AUDIO_COMP_US $AUDIO_GAIN_DB${WIRELESS_ARGS:- - 0} $MODE $BYPASS $VD_REFRESH </dev/null >/data/local/tmp/keephz.log 2>&1 &'" >/dev/null 2>&1 || true
        sleep 3
        $ADB shell "tail -c 400000 /data/local/tmp/keephz.log" > "$REPO_ROOT/logs/keephz.log" 2>/dev/null || true
        echo "detached" > "$REPO_ROOT/logs/stream_server.pid"
    else
        $ADB shell "CLASSPATH=/data/local/tmp/keephz.jar app_process /data/local/tmp com.honor.bypass.KeepHz $PORT $WIDTH $HEIGHT $FPS $BITRATE $OBS_PORT $AUDIO_UID $AUDIO_COMP_US $AUDIO_GAIN_DB${WIRELESS_ARGS:- - 0} $MODE $BYPASS $VD_REFRESH" > "$REPO_ROOT/logs/keephz.log" 2>&1 &
        STREAM_PID=$!
        echo "$STREAM_PID" > "$REPO_ROOT/logs/stream_server.pid"
    fi

    sleep 1.5

    # HONOR may cache the previous screen-recording decision until the game
    # regains focus. Re-focus once after the isolated display exists, then
    # re-assert the AGP grant. All-audio mode leaves the foreground untouched.
    if [ "$MODE" != "benchmark" ]; then
        if [ -n "$GAME_PACKAGE" ]; then
            $ADB shell "service call AGPService 251 s16 $GAME_PACKAGE i32 120" >/dev/null 2>&1 || true
        fi
        $ADB shell "service call AGPService 154 i32 120" >/dev/null 2>&1 || true
    fi
    if [ "$MODE" = "benchmark" ]; then
        :
    elif [ -n "$GAME_PACKAGE" ]; then
        $ADB shell "monkey -p $GAME_PACKAGE -c android.intent.category.LAUNCHER 1" >/dev/null 2>&1 || true
    fi
    sleep 0.5

    # 7. Check Active Display Refresh Rate
    SF_RATE=$($ADB shell "dumpsys SurfaceFlinger" | grep -a 'activeFrameRateMode=' | head -n 1 || echo "unknown")
    echo "[+] Tablet Display Mode: $SF_RATE"

    echo ""
    echo "================================================================"
    echo " [*] KeepHz requested ${FPS} FPS. Verify delivery before recording."
    echo "================================================================"
    echo " -> OBS STUDIO INTEGRATION (Video + Audio in OBS):"
    echo "      $0 obs $FPS"
    echo ""
    echo " -> LIVE PREVIEW ONLY (Real-Time 1:1, No file written):"
    echo "      $0 view $FPS"
    echo ""
    echo " -> RECORD TO MP4 (Exact 1:1 Duration + Internal Audio):"
    echo "      $0 record $FPS"
    echo ""
    echo " -> MEASURE REAL FPS & BITRATE:"
    echo "      $0 measure 10 $FPS"
    echo ""
    echo " -> STOP & RESTORE TABLET:"
    echo "      $0 stop"
    echo "================================================================"
}

cmd_obs() {
    if [ $# -ge 1 ] && [ -n "$1" ]; then
        FPS="$1"
    fi

    # Ensure engine is running
    if ! $ADB shell "ps -ef | grep -v grep | grep -q 'com.honor.bypass.KeepHz'" 2>/dev/null; then
        cmd_start "$FPS"
    fi

    echo "================================================================"
    echo "   KeepHz -> OBS Studio Low-Latency Bridge (${FPS} FPS A/V)"
    echo "================================================================"
    echo "[*] One source: HEVC ${WIDTH}x${HEIGHT}@${FPS} + playback-only AAC 48 kHz"
    echo "[*] Unified timestamped input: tcp://127.0.0.1:${OBS_PORT}?listen=0"
    echo ""
    echo "----------------------------------------------------------------"
    echo "Configurazione OBS Studio (una sola Sorgente multimediale):"
    echo "    1. OBS -> Sorgenti -> '+' -> 'Sorgente multimediale'"
    echo "    2. Nome: 'KeepHz'"
    echo "    3. Deseleziona 'File locale'"
    echo "    4. Input: tcp://127.0.0.1:${OBS_PORT}?listen=0"
    echo "    5. Formato input: mpegts"
    echo "    6. Spunta la decodifica hardware quando disponibile"
    echo "----------------------------------------------------------------"
    echo "[*] Audio: solo playback del gioco; nessun microfono/ambiente."
    echo "[*] Video e audio condividono PTS/PCR monotonic dentro lo stesso MPEG-TS."
    echo "[*] Premi Ctrl+C per fermare la sessione."
    echo ""

    # Keep foreground active and log stream statistics
    while true; do
        sleep 2
    done
}

cmd_view() {
    if [ $# -ge 1 ] && [ -n "$1" ]; then
        FPS="$1"
    fi
    if [ $# -ge 2 ] && [ -n "$2" ]; then
        PLAYER="$2"
    fi

    echo "================================================================"
    echo "   KeepHz — Live Preview Mode (${FPS} FPS, Real-Time Sync)"
    echo "================================================================"
    echo "[*] Destination: LIVE WINDOW ONLY (Not saving to disk)"
    echo "[*] Connecting to tcp://127.0.0.1:${PORT} at ${FPS} FPS..."

    if [ "$PLAYER" = "mpv" ] && which mpv >/dev/null 2>&1; then
        echo "[*] Player: mpv (low-latency profile, framerate=${FPS})"
        mpv --demuxer-lavf-format=hevc --demuxer-lavf-o=framerate="$FPS" --no-cache --profile=low-latency --fps="$FPS" "tcp://127.0.0.1:${PORT}"
    else
        echo "[*] Player: ffplay (demuxer hevc framerate=${FPS}, zero-buffer, sync=ext)"
        ffplay -f hevc -framerate "$FPS" -fflags nobuffer -flags low_delay -framedrop -strict experimental -probesize 32 -analyzeduration 0 -sync ext "tcp://127.0.0.1:${PORT}"
    fi
}

cmd_record() {
    if [ $# -ge 1 ] && [ -n "$1" ]; then
        FPS="$1"
    fi

    mkdir -p "$REPO_ROOT/recordings"
    BASE_NAME="keephz_$(date +%Y%m%d_%H%M%S)_${FPS}fps"
    MKV_TEMP="$REPO_ROOT/recordings/${BASE_NAME}.mkv"
    OUT_FILE="${2:-$REPO_ROOT/recordings/${BASE_NAME}.mp4}"

    echo "================================================================"
    echo "   KeepHz — Recording Mode (${FPS} FPS, Lossless A/V 1:1 Duration)"
    echo "================================================================"
    echo "[*] Destination File: $OUT_FILE"
    echo "[*] Recording live video (HEVC) + internal audio (AAC)..."
    echo "[*] Press Ctrl+C or 'q' in FFmpeg to stop recording."
    echo ""

    # One timestamped A/V input: no independent socket clocks and no recoding.
    # A still screen produces very few HEVC bytes per second. The probe must be
    # large enough to see the parameter sets (the same reason the player uses
    # 5 MB): a 1 MB/0.5 s probe can fail with "dimensions not set" and write an
    # empty file even though the stream is healthy.
    ffmpeg -y \
      -fflags +nobuffer -probesize 5000000 -analyzeduration 3000000 -f mpegts \
      -i "tcp://127.0.0.1:${OBS_PORT}?listen=0" \
      -map 0:v:0 -map 0:a:0 -c:v copy -c:a copy "$MKV_TEMP" || true

    # Lossless remux to MP4 with exact 1:1 timescale
    if [ -f "$MKV_TEMP" ] && [ -s "$MKV_TEMP" ]; then
        echo ""
        echo "[*] Finalizing MP4 container with A/V streams..."
        if ! ffmpeg -y -i "$MKV_TEMP" -map 0 -c copy -movflags +faststart "$OUT_FILE"; then
            echo "[-] MP4 remux failed; original recording retained at $MKV_TEMP" >&2
            return 1
        fi
        rm -f "$MKV_TEMP"

        if [ -f "$OUT_FILE" ] && [ -s "$OUT_FILE" ]; then
            echo "================================================================"
            echo "[+] Recording completed successfully!"
            echo "    File: $OUT_FILE"
            echo "    Size: $(du -h "$OUT_FILE" | awk '{print $1}')"
            echo "================================================================"
            return
        fi
    fi

    rm -f "$MKV_TEMP"
    echo "[-] Recording was stopped before any frames were captured." >&2
    return 1
}

cmd_view_record() {
    if [ $# -ge 1 ] && [ -n "$1" ]; then
        FPS="$1"
    fi

    mkdir -p "$REPO_ROOT/recordings"
    BASE_NAME="keephz_$(date +%Y%m%d_%H%M%S)_${FPS}fps"
    OUT_FILE="$REPO_ROOT/recordings/${BASE_NAME}.mp4"

    echo "================================================================"
    echo "   KeepHz — Live Preview + Recording Mode (${FPS} FPS)"
    echo "================================================================"
    echo "[*] Destination File: $OUT_FILE"
    echo "[*] Live Window: Active"
    echo "[*] Press Ctrl+C or close window to stop."
    echo ""

    ffmpeg -y -fflags +genpts+nobuffer -probesize 32 -analyzeduration 0 -f hevc -framerate "$FPS" -i "tcp://127.0.0.1:${PORT}" \
        -c:v copy -video_track_timescale "$FPS" "$OUT_FILE" \
        -f hevc -c:v copy - | ffplay -f hevc -framerate "$FPS" -fflags nobuffer -flags low_delay -framedrop -probesize 32 -analyzeduration 0 -sync ext - || true

    if [ -f "$OUT_FILE" ] && [ -s "$OUT_FILE" ]; then
        echo "[+] Recording saved to: $OUT_FILE"
    fi
}

cmd_measure() {
    python3 "$REPO_ROOT/tools/frame_ids.py" "$@"
}

cmd_status() {
    check_device
    echo "=== KeepHz System Status ==="
    $ADB shell "dumpsys SurfaceFlinger" | grep -a 'activeFrameRateMode=' || echo "SurfaceFlinger rate: N/A"
    $ADB shell "dumpsys display" | grep -a -E 'DisplayDeviceInfo|mCurrentFrameRateMode' | head -n 3 || true
    $ADB shell "dumpsys thermalservice" | grep -a 'mCurrentStatus' || true
    $ADB shell "dumpsys battery" | grep -a 'temperature:' || true
    if [ -f "$REPO_ROOT/logs/keephz.log" ]; then
        echo ""
        echo "--- Recent KeepHz Log ---"
        grep -a 'Wireless' "$REPO_ROOT/logs/keephz.log" | tail -n 3 || true
        tail -n 8 "$REPO_ROOT/logs/keephz.log"
    fi
}

cmd_stop() {
    echo "[*] Stopping KeepHz engine..."
    $ADB shell "pkill -f com.honor.bypass.KeepHz" >/dev/null 2>&1 || true
    if [ -f "$REPO_ROOT/logs/stream_server.pid" ]; then
        kill "$(cat "$REPO_ROOT/logs/stream_server.pid")" >/dev/null 2>&1 || true
        rm -f "$REPO_ROOT/logs/stream_server.pid"
    fi
    $ADB forward --remove "tcp:${PORT}" >/dev/null 2>&1 || true
    $ADB forward --remove "tcp:${OBS_PORT}" >/dev/null 2>&1 || true

    # Restore settings
    "$SCRIPT_DIR/restore.sh"
    echo "[+] KeepHz stopped and system restored."
}

local_ip() {
    if command -v ip >/dev/null 2>&1; then
        ip route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") { print $(i + 1); exit } }'
    elif command -v getaddrinfo >/dev/null 2>&1; then
        getaddrinfo
    else
        # Windows/other: let the user pass the IP explicitly.
        echo ""
    fi
}

# cmd_wifi <pc_ip> [fps]: same engine, plus the tablet dials the PC.
cmd_wifi() {
    if [ $# -ge 1 ] && [ -n "$1" ]; then
        WIFI_HOST="$1"
    fi
    if [ $# -ge 2 ] && [ -n "$2" ]; then
        FPS="$2"
    fi
    if [ -z "$WIFI_HOST" ]; then
        echo "[-] Usage: $0 wifi <PC_LAN_ip> [30|60|120]"
        exit 1
    fi
    TRANSPORT="wifi"
    cmd_start "$FPS"
    echo ""
    echo " -> sul PC ricevi il flusso con:"
    echo "      python3 tools/keephz_relay.py --listen-port ${WIFI_PORT} --local-port ${OBS_PORT}"
    echo "    oppure: $0 relay ${WIFI_HOST}"
}

# cmd_relay [listen_ip]: cross-platform receiver, run on the destination PC.
cmd_relay() {
    BIND="${1:-0.0.0.0}"
    PY=""
    for candidate in python3 python py -3; do
        if command -v "$candidate" >/dev/null 2>&1; then PY="$candidate"; break; fi
    done
    if [ -z "$PY" ]; then
        echo "[-] Python 3 not found. Install it (on Windows: python.org or winget install Python.Python.3)"
        exit 1
    fi
    echo "[*] This PC is reachable from the tablet at $(local_ip):${WIFI_PORT}"
    echo "[*] The engine must be started with:  $0 wifi <this ip> $FPS"
    echo "[*] OBS/TikTok then keep using 127.0.0.1:${OBS_PORT} exactly as over USB."
    exec "$PY" "$REPO_ROOT/tools/keephz_relay.py" \
        --listen-host "$BIND" --listen-port "$WIFI_PORT" --local-port "$OBS_PORT" ${RECORD_ARGS:-}
}

# cmd_pull <tablet_ip> [fps]: the receiver dials the tablet; firewall-free path.
cmd_pull() {
    if [ $# -ge 1 ] && [ -n "$1" ]; then
        WIFI_HOST="$1"
    fi
    if [ $# -ge 2 ] && [ -n "$2" ]; then
        FPS="$2"
    fi
    if [ -z "$WIFI_HOST" ]; then
        echo "[-] Usage: $0 pull <TABLET_LAN_ip> [30|60|120]"
        exit 1
    fi
    TRANSPORT="pull"
    cmd_start "$FPS"
    echo ""
    echo " -> sul PC ricevi connettendoti al tablet:"
    echo "      python3 tools/keephz_relay.py --connect ${WIFI_HOST}:${OBS_PORT}"
}

# cmd_adb_wifi [tablet_ip]: cut the cable for control/debug too (never needed by the media).
cmd_adb_wifi() {
    check_device
    IP="${1:-$($ADB shell "ip -4 addr show wlan0" 2>/dev/null | awk '/inet /{print $2}' | cut -d/ -f1 | head -n 1)}"
    if [ -z "$IP" ]; then
        echo "[-] Could not read the tablet Wi-Fi address; pass it: $0 adb-wifi 192.0.2.10"
        exit 1
    fi
    echo "[*] Switching adb to TCP on ${IP}:5555 ..."
    $ADB tcpip 5555 >/dev/null
    sleep 1
    adb connect "${IP}:5555"
    echo ""
    echo "[+] Wireless adb ready. Unplug the USB cable, then:"
    echo "      export ADB_SERIAL=${IP}:5555      # only needed if the cable stays plugged in too"
    echo "      $0 wifi $(local_ip) $FPS"
}

cmd_config() {
    echo "=== KeepHz resolved configuration ==="
    echo "  transport        : $TRANSPORT   (usb=adb forward | wifi=tablet dials PC | pull=PC dials tablet)"
    echo "  wireless target  : ${WIFI_HOST:-<unset>}:${WIFI_PORT}"
    echo "  raw HEVC port    : $PORT"
    echo "  unified A/V port : $OBS_PORT   (OBS/TikTok source, same in every transport)"
    echo "  resolution/fps   : ${WIDTH}x${HEIGHT} @ $FPS"
    if [ "$AUTO_SIZE" = "1" ]; then
        echo "  automatic size   : read wm size at capture start (shown size is the fallback)"
    fi
    echo "  bitrate          : ${BITRATE}  (0 = auto from FPS)"
    echo "  audio source     : ${GAME_PACKAGE:-all device playback}"
    echo "  audio            : comp ${AUDIO_COMP_US} us, gain ${AUDIO_GAIN_DB} dB"
    echo "  adb target       : ${ADB}"
    if [ -f "$REPO_ROOT/config/wireless.conf" ]; then
        echo "  profile file     : config/wireless.conf (sourced)"
    else
        echo "  profile file     : none (copy config/wireless.example.conf)"
    fi
    echo "  this PC's LAN ip   : $(local_ip)"
}

cmd_build() {
    "$SCRIPT_DIR/build.sh"
}

# Main routing
CMD="${1:-help}"
shift || true

case "$CMD" in
    start)        cmd_start "$@" ;;
    obs)          cmd_obs "$@" ;;
    view)         cmd_view "$@" ;;
    record)       cmd_record "$@" ;;
    view-record)  cmd_view_record "$@" ;;
    measure)      cmd_measure "$@" ;;
    wifi)         cmd_wifi "$@" ;;
    relay)        cmd_relay "$@" ;;
    pull)         cmd_pull "$@" ;;
    relay-pull)   exec python3 "$REPO_ROOT/tools/keephz_relay.py" --connect "${1:-$WIFI_HOST}:${OBS_PORT}" --local-port "$OBS_PORT" ;;
    adb-wifi)     cmd_adb_wifi "$@" ;;
    config)       cmd_config ;;
    doctor)       exec "$SCRIPT_DIR/doctor.sh" "$@" ;;
    ui)           exec python3 "$REPO_ROOT/tools/keephz_ui" "$@" ;;
    status)       cmd_status ;;
    stop)         cmd_stop ;;
    build)        cmd_build ;;
    *)            usage ;;
esac
