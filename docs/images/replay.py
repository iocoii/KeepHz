#!/usr/bin/env python3
"""Open the dashboard on recorded data, without a device. Used for the README screenshot and for design work.

    python3 docs/images/replay.py [--at 930] [--scene live|hold|record|setup|unauthorized|hot|idle|doctor] [--port 8130]

Panel, temperatures, capture rate and bitrate are the real 30-minute benchmark, moved to the present.
Game FPS stays empty: that run did not log it reliably. The buttons do nothing.
"""
import argparse
import csv
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "tools/keephz_ui"
MIME = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
LABELS = ["None", "Light", "Moderate", "Severe"]


def load():
    with open(ROOT / "results/benchmark-20260831_213124.csv", newline="") as f:
        return [{k: float(v) for k, v in row.items() if v} for row in csv.DictReader(f)]


def build(rows, at, scene):
    if scene == "hold":
        at = 470
    if scene == "hot":
        at = max(rows, key=lambda r: r["skin_c"])["elapsed_s"]
    now, used = time.time(), [r for r in rows if r["elapsed_s"] <= at]

    def sample(r):
        return {"timestamp": now - (at - r["elapsed_s"]), "hz": r["display_hz"], "skin_c": r["skin_c"], "battery_c": r["battery_c"],
                "cpu_c": r["cpu_max_c"], "gpu_c": r["gpu_max_c"], "battery_percent": r["battery_level"], "charging": True,
                "thermal_status": r["thermal_status"], "thermal_label": LABELS[int(r["thermal_status"])], "capture_fps": r["encoder_fps"],
                "video_mbps": r["encoder_mbps"], "game_fps": None, "worst_frame_ms": None, "audio_lag_ms": None, "power_w": None,
                "current_ma": None, "foreground": None, "engine_running": scene != "idle", "clients": {"unified": 1, "raw": 0}}

    history = [sample(r) for r in used if r["elapsed_s"] >= at - 600]
    last = dict(history[-1], timestamp=now)
    spans = list(zip(used, used[1:]))
    high = sum(b["elapsed_s"] - a["elapsed_s"] for a, b in spans if a["display_hz"] >= 119)
    connected = scene not in {"setup", "unauthorized"}
    doctor = {"rows": [], "report": "", "compatibility": ""}
    if scene == "doctor":
        doctor = {"compatibility": "Same platform as the tested device: very likely to work", "report": "",
                  "rows": [{"label": "Panel 120 Hz mode", "verdict": "OK", "detail": "1920x3000 at 120 Hz"},
                           {"label": "AGPService", "verdict": "OK", "detail": "present"},
                           {"label": "Whitelist EncodeVirtualTest", "verdict": "OK", "detail": "found in libagp.so"}]}
    recording = scene == "record"
    return {
        "connected": connected, "connection_state": "connected" if connected else "unauthorized" if scene == "unauthorized" else "no_device",
        "error": None, "device": {"model": "ROD2-W09", "magicos": "MagicOS_10.0.0", "soc": "SM8635"} if connected else {},
        "recordings_dir": "~/Videos/KeepHz", "history": history if connected else [], "sample": last if connected else {},
        "recording": {"active": recording, "file": "keephz_20260831_213124_30fps.mp4", "elapsed_s": at, "size_bytes": 836285004 * at / 1800, "last_saved": None},
        "thermal": {"level": "critical" if scene == "hot" else "normal", "auto_stop": scene == "hot", "critical_seconds": 7, "hold_seconds": 20, "critical_skin_c": 46.0},
        "session": {"active": connected and scene != "idle", "started_at": now - at if connected and scene != "idle" else None, "duration_s": at, "observed_s": at, "high_hz_s": high,
                    "unknown_s": 0, "percent_120": 100 * high / at, "peak_temperature_c": max(r["skin_c"] for r in used)} if connected and scene != "idle" else {},
        "control": {"busy": recording, "action": "record" if recording else None, "exit_code": None, "error": None, "hint": None},
        "logs": [], "doctor": doctor, "screen": {"active": False, "has_frame": False, "error": None}, "tools": {"ffmpeg": True, "ffplay": True},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--at", type=int, default=930)
    parser.add_argument("--scene", default="live")
    parser.add_argument("--port", type=int, default=8130)
    args = parser.parse_args()
    rows = load()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, body, mime):
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Security-Policy", "default-src 'self'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path, _, query = self.path.partition("?")
            scene = self.headers.get("Referer", "").partition("scene=")[2] or args.scene
            state = json.dumps(build(rows, args.at, scene))
            if path == "/api/events":
                self.reply(f"retry: 2000\nevent: state\ndata: {state}\n\n".encode(), "text/event-stream")
                try:
                    while True:
                        time.sleep(2)
                        self.wfile.write(f"event: state\ndata: {json.dumps(build(rows, args.at, scene))}\n\n".encode())
                        self.wfile.flush()
                except OSError:
                    return
            elif path == "/api/status":
                self.reply(state.encode(), "application/json")
            else:
                name = UI / ("index.html" if path == "/" else Path(path).name)
                if name.is_file():
                    self.reply(name.read_bytes(), MIME.get(name.suffix, "text/plain") + "; charset=utf-8")
                else:
                    self.send_error(404)

    print(f"http://127.0.0.1:{args.port}/?scene={args.scene}")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
