#!/usr/bin/env bash
# KeepHz watchdog — tiene in piedi il motore durante una live.
#
#   ./scripts/keephz-watchdog.sh [fps] [intervallo_secondi]
#
# Perché serve: l'engine gira come `app_process` avviato da una shell adb. Se quel
# canale si interrompe (blip USB, adb server riavviato, policy di MagicOS che
# ripulisce i processi, SIGHUP sul terminale) il processo muore **in silenzio**:
# nessun output Java nel log, socket chiusa, e chi guarda la live resta sul nero.
# È successo il 28/08 alle ~01:20 con il tablet fermo in lobby: 25,4 FPS nell'ultimo
# tick e poi nessun processo, senza una riga di crash né nel buffer `crash` né in
# `events`. Quindi il watchdog non prova a capire il perché a posteriori: si accorge
# che non c'è più, salva l'evidenza e rimette in piedi tutto.
#
# Rileva due guasti diversi:
#   1. processo morto            -> pgrep vuoto
#   2. processo vivo e bloccato  -> il log non cresce da più di STALL_SECONDS tick
#
# Per fermarlo: touch logs/watchdog.stop  (oppure uccidi questo script).
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$REPO_ROOT" || exit 1

FPS="${1:-60}"
INTERVAL="${2:-5}"
STALL_SECONDS="${STALL_SECONDS:-25}"        # il motore stampa un tick di statistiche al secondo
LOG="logs/watchdog.log"
ADB="${ADB:-adb}"

mkdir -p logs
say() { printf '%s %s\n' "$(date '+%H:%M:%S')" "$*" | tee -a "$LOG"; }

[ -f "$REPO_ROOT/config/wireless.conf" ] && . "$REPO_ROOT/config/wireless.conf"
TRANSPORT="${TRANSPORT:-usb}"

die_hook() {
    # Salva l'evidenza prima di ripartire: se il watchdog scatta durante la live,
    # qui dentro c'è la riga che dice cosa è successo al tablet in quel secondo.
    {
        echo "----- evidenza pre-riavvio $(date '+%F %T') -----"
        "$ADB" shell "ps -A -o PID,NAME" 2>/dev/null | grep -aiE "app_process|KeepHz" | head -5
        "$ADB" logcat -d -b events -t 400 2>/dev/null | grep -aE "am_kill|am_proc_died|am_low_memory" | tail -5
        "$ADB" logcat -d -b crash -t 120 2>/dev/null | tail -6
        "$ADB" shell "dumpsys SurfaceFlinger | grep -a -m1 activeFrameRateMode" 2>/dev/null | tr -d '\r'
    } >> "$LOG" 2>&1
}

restart() {
    local reason="$1"
    say "[!] $reason -> riavvio engine a ${FPS} FPS"
    die_hook
    "$SCRIPT_DIR/keephz.sh" start "$FPS" </dev/null >> "logs/watchdog-restart.log" 2>&1
    sleep 4
    if [ -n "$("$ADB" shell pgrep -f com.honor.bypass.KeepHz 2>/dev/null | tr -d '\r')" ]; then
        say "[+] engine ripristinato"
    else
        say "[!!] il riavvio non ha attecchito, riprovo tra 5 s (controlla logs/watchdog-restart.log)"
        sleep 5
    fi
}

say "[*] watchdog attivo: fps=$FPS trasporto=$TRANSPORT intervallo=${INTERVAL}s stall=${STALL_SECONDS}s"

while [ ! -f logs/watchdog.stop ]; do
    sleep "$INTERVAL"

    if ! "$ADB" get-state >/dev/null 2>&1; then
        say "[!] adb non vede il tablet: aspetto (non riavvio nulla)"
        continue
    fi

    pid="$("$ADB" shell pgrep -f com.honor.bypass.KeepHz 2>/dev/null | tr -d '\r' | head -1)"
    if [ -z "$pid" ]; then
        restart "processo engine assente"
        continue
    fi

    # Tick fermato: il processo esiste ma non produce più statistiche.
    # Con l'avvio sciolto (setsid) il log sta dentro il tablet: lo copiamo qui, cosi'
    # il controllo "il log non cresce da troppi secondi" continua a misurare davvero.
    "$ADB" shell "tail -c 400000 /data/local/tmp/keephz.log" > logs/keephz.log 2>/dev/null || true
    if [ -f logs/keephz.log ]; then
        age=$(( $(date +%s) - $(stat -c %Y logs/keephz.log 2>/dev/null || date +%s) ))
        if [ "$age" -gt "$STALL_SECONDS" ]; then
            restart "nessun tick da ${age}s"
        fi
    fi
done

say "[*] watchdog fermato (logs/watchdog.stop)"
