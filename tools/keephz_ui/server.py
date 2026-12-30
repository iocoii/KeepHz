"""HTTP/JSON/SSE dashboard; no third-party runtime dependencies."""
import argparse
from collections import deque
import csv
from datetime import datetime, timezone
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import webbrowser

from tools.keephz_ui.monitor import (
    Adb, AdbError, Session, ThermalGuard, thermal_level, WARNING_SKIN_C,
    CRITICAL_SKIN_C, CRITICAL_HOLD_S, parse_sample,
)

ROOT = Path(__file__).resolve().parents[2]
STATIC = Path(__file__).parent
RUNTIME_FFMPEG = ROOT / 'runtime/ffmpeg/bin'


def ffmpeg_binary(name):
    """Resolve a media tool from PATH or the launcher's verified runtime folder."""
    found = shutil.which(name)
    if found:
        return found
    candidate = RUNTIME_FFMPEG / name
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return None


def tool_environment():
    env = os.environ.copy()
    if RUNTIME_FFMPEG.is_dir():
        parts = env.get('PATH', '').split(os.pathsep)
        if str(RUNTIME_FFMPEG) not in parts:
            env['PATH'] = str(RUNTIME_FFMPEG) + os.pathsep + env.get('PATH', '')
    return env
ACTIONS = {'start', 'stop', 'preview', 'record', 'doctor', 'cancel'}
DEFAULT_AUDIO_GAIN_DB = 0.0
PACKAGE_PATTERN = r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+'


def validate_action(data):
    if not isinstance(data, dict) or set(data) - {'action', 'fps', 'bitrate', 'game_package', 'audio_mode', 'audio_gain_db'}:
        raise ValueError('Expected action, fps, bitrate, game_package, audio_mode and audio_gain_db only.')
    action = data.get('action')
    if not isinstance(action, str) or action not in ACTIONS:
        raise ValueError('Unknown action.')
    fps, bitrate = data.get('fps', 60), data.get('bitrate', 10000000)
    if type(fps) is not int or fps not in {30, 60, 120}:
        raise ValueError('Capture FPS must be 30, 60 or 120.')
    if type(bitrate) is not int or not 1000000 <= bitrate <= 100000000:
        raise ValueError('Bitrate must be an integer from 1000000 to 100000000 bps.')
    package = data.get('game_package')
    audio_mode = data.get('audio_mode')
    if audio_mode is None:
        # API compatibility: a package still selects isolated single-app audio.
        audio_mode = 'single' if package not in (None, '') else 'all'
    if audio_mode not in {'all', 'single'}:
        raise ValueError('Audio source must be all or single.')
    needs_package = action in {'start', 'preview', 'record'}
    if audio_mode == 'all':
        if package not in (None, ''):
            raise ValueError('All device audio does not accept a game package.')
        package = None
    elif needs_package and (not isinstance(package, str) or len(package) > 255 or not re.fullmatch(PACKAGE_PATTERN, package)):
        raise ValueError('Single app audio requires a valid Android package name, for example com.example.game.')
    elif package in (None, ''):
        package = None
    gain = data.get('audio_gain_db', DEFAULT_AUDIO_GAIN_DB)
    if isinstance(gain, bool) or not isinstance(gain, (int, float)) or not math.isfinite(gain) or not -24 <= gain <= 24:
        raise ValueError('Audio gain must be a number from -24 to 24 dB.')
    return action, fps, bitrate, package, float(gain)


def control_command(action, fps, bitrate, windows=None, game_package=None, audio_gain_db=DEFAULT_AUDIO_GAIN_DB):
    windows = os.name == 'nt' if windows is None else windows
    if windows:
        switches = {'start': '-Start', 'stop': '-Stop', 'preview': '-Play', 'record': '-Record'}
        command = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'scripts/keephz.ps1'), switches[action]]
        if action != 'stop':
            command += ['-Fps', str(fps), '-Bitrate', str(bitrate)]
            if game_package:
                command += ['-GamePackage', game_package]
            if audio_gain_db:
                command += ['-AudioGainDb', str(audio_gain_db)]
        if action == 'preview':
            command += ['-Restarts', '1']
        return command
    command = ['bash', str(ROOT / 'scripts/keephz.sh'), {'preview': 'view'}.get(action, action)]
    if action != 'stop':
        command.append(str(fps))
    if action == 'start':
        command.append(str(bitrate))
    return command


def doctor_rows(report):
    rows = []
    for line in report.splitlines():
        match = re.match(r'^\| (.*?) \| (OK|MISSING|UNKNOWN) \| (.*) \|$', line)
        if match:
            rows.append(dict(zip(('label', 'verdict', 'detail'), match.groups())))
    return rows


def compatibility_verdict(soc, rows):
    tokens = [row['verdict'] for row in rows if row['label'] == 'Whitelist EncodeVirtualTest']
    if 'OK' in tokens:
        if soc.strip().upper() == 'SM8635':
            return 'Same platform as the tested device: very likely to work'
        return 'Different chip: may work, untested — please send a device report'
    if (tokens and all(token == 'MISSING' for token in tokens)) or any(row['label'] == 'libagp.so' and row['verdict'] == 'MISSING' for row in rows):
        return 'Not supported on this firmware'
    return 'Compatibility unknown: doctor could not read the firmware token'


class BusyError(RuntimeError):
    pass


class ScreenPreview:
    """Decode the already-running MPEG-TS stream to JPEG frames for the browser.

    It attaches to the engine's existing unified endpoint as one more reader, like
    Preview or OBS. It never starts a second capture, encoder or MediaProjection on
    the device. Decoding happens on the PC with FFmpeg.
    """

    def __init__(self, notify=None):
        self.lock = threading.Lock()
        self.notify = notify
        self.process = None
        self.thread = None
        self.frame = None
        self.frame_at = None
        self.error = None
        self.stopping = False

    def status(self):
        with self.lock:
            active = bool(self.process is not None and self.process.poll() is None)
            return dict(active=active, frame_at=self.frame_at, has_frame=self.frame is not None,
                        error=self.error)

    def frame_bytes(self):
        with self.lock:
            return self.frame

    def start(self):
        ffmpeg = ffmpeg_binary('ffmpeg')
        if not ffmpeg:
            raise ValueError('FFmpeg is missing on this PC. Install FFmpeg or launch KeepHz through its launcher so it downloads it into runtime/ffmpeg.')
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                return dict(active=True, frame_at=self.frame_at, has_frame=self.frame is not None, error=self.error)
            self.error = None
            self.frame = None
            self.frame_at = None
            self.stopping = False
            command = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-fflags', 'nobuffer',
                       '-flags', 'low_delay', '-probesize', '5000000', '-analyzeduration', '1000000',
                       '-f', 'mpegts', '-i', f'tcp://127.0.0.1:{os.environ.get("OBS_PORT") or 12347}?listen=0',
                       '-an', '-sn', '-dn', '-vf', 'fps=4,scale=960:-2', '-c:v', 'mjpeg', '-q:v', '5',
                       '-f', 'image2pipe', 'pipe:1']
            options = dict(stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           env=tool_environment())
            if os.name != 'nt':
                options['start_new_session'] = True
            try:
                process = subprocess.Popen(command, **options)
            except OSError as exc:
                self.error = str(exc)
                raise ValueError(f'Could not start FFmpeg for the browser screen view: {exc}')
            self.process = process
            self.thread = threading.Thread(target=self._read, args=(process,), daemon=True)
            self.thread.start()
            return dict(active=True, frame_at=None, has_frame=False, error=None)

    def _read(self, process):
        buffer = bytearray()
        try:
            while True:
                chunk = process.stdout.read1(65536)
                if not chunk:
                    break
                buffer.extend(chunk)
                while True:
                    start = buffer.find(b'\xff\xd8')
                    if start < 0:
                        if len(buffer) > 1:
                            del buffer[:-1]
                        break
                    if start:
                        del buffer[:start]
                    end = buffer.find(b'\xff\xd9', 2)
                    if end < 0:
                        break
                    frame = bytes(buffer[:end + 2])
                    del buffer[:end + 2]
                    with self.lock:
                        first = self.frame is None
                        self.frame = frame
                        self.frame_at = time.time()
                    if first and self.notify:
                        self.notify()
                    if len(buffer) > 8 * 1024 * 1024:
                        del buffer[:-2]
        except (OSError, ValueError):
            pass
        finally:
            try:
                process.stdout.close()
            except OSError:
                pass
            code = process.wait()
            with self.lock:
                if self.process is process:
                    self.process = None
                if not self.stopping and code not in (0, -signal.SIGTERM, -signal.SIGKILL):
                    self.error = (f'FFmpeg screen view stopped (exit {code}). '
                                  'Check that the engine is running and the stream is available.')

    def stop(self):
        with self.lock:
            process = self.process
            self.process = None
            self.stopping = True
            self.frame = None
            self.frame_at = None
        if process is not None and process.poll() is None:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True, timeout=10)
            else:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=3)
                except ProcessLookupError:
                    pass
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
        with self.lock:
            self.stopping = False
            self.error = None
        return self.status()


class Dashboard:
    def __init__(self, root=ROOT, interval=2.0):
        self.root = Path(root)
        self.interval = interval
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.version = 0
        self.closed = threading.Event()
        self.adb = Adb()
        self.device = {}
        self.device_seen_at = None
        self.connected = False
        self.connection_state = 'no_device'
        self.recordings = (self.root / 'recordings').resolve()
        self.recording_started_at = None
        self.last_recording = None
        self.active_package = None
        self.active_gain = DEFAULT_AUDIO_GAIN_DB
        self.thermal_guard = ThermalGuard()
        self.error = 'Waiting for adb…'
        self.sample = None
        self.history = deque(maxlen=1200)
        self.session = Session()
        self.control = dict(busy=False, action=None, exit_code=None, error=None, hint=None)
        self.logs = deque(maxlen=400)
        self.log_id = 0
        self.doctor = dict(report='', rows=[])
        self.process = None
        self.worker = None
        self.screen = ScreenPreview(notify=self.notify)
        self.poller = threading.Thread(target=self.poll, daemon=True)
        self.poller.start()

    def notify(self):
        self.version += 1
        self.changed.notify_all()

    def log(self, value):
        with self.lock:
            self.log_id += 1
            self.logs.append(dict(id=self.log_id, text=value.rstrip()[:4000]))
            self.notify()

    def snapshot(self):
        with self.lock:
            # Serialize under the lock so the poller cannot mutate nested data.
            return json.loads(json.dumps(dict(connected=self.connected, connection_state=self.connection_state, error=self.error,
                device=self.device, device_last_seen=self.device_seen_at,
                recordings_dir=str(self.recordings), recording=self.recording_status(),
                thermal=dict(level=thermal_level(self.sample or {}), auto_stop=self.thermal_guard.enabled,
                             critical_seconds=self.thermal_guard.seconds, warning_skin_c=WARNING_SKIN_C,
                             critical_skin_c=CRITICAL_SKIN_C, hold_seconds=CRITICAL_HOLD_S),
                sample=self.sample, history=list(self.history), session=self.session.summary(),
                control=self.control, logs=list(self.logs), doctor=self.doctor,
                screen=self.screen.status(),
                tools=dict(ffmpeg=bool(ffmpeg_binary('ffmpeg')), ffplay=bool(ffmpeg_binary('ffplay'))))))

    def poll(self):
        backoff = self.interval
        serial = None
        while not self.closed.is_set():
            tick = time.monotonic()
            try:
                selected = self.adb.select()
                if selected != serial:
                    self.adb.invalidate()
                    metadata = self.adb.metadata()
                    with self.lock:
                        # A different device is a new session, never merge them.
                        self.session.reset()
                        self.thermal_guard.reset()
                        self.history.clear()
                        self.device = metadata
                        self.device_seen_at = time.time()
                        self.doctor = dict(report='', rows=[])
                    serial = selected
                sample = self.adb.sample()
                with self.lock:
                    self.connected, self.error = True, None
                    self.connection_state = 'connected'
                    self.device_seen_at = time.time()
                    self.sample = sample
                    self.history.append(sample)
                    cutoff = sample['timestamp'] - 600
                    while self.history and self.history[0]['timestamp'] < cutoff:
                        self.history.popleft()
                    sample['thermal_level'] = thermal_level(sample)
                    sample['thermal_auto_stop'] = self.thermal_guard.enabled
                    self.session.update(sample)
                    self.notify()
                self.check_thermal(sample)
                backoff = self.interval
            except AdbError as exc:
                self.adb.invalidate()
                with self.lock:
                    self.thermal_guard.reset()
                    self.connection_state = exc.state
                    self.connected, self.error = False, str(exc)
                    # Clear stale live readings and explicitly measure missing time.
                    sample = parse_sample('')
                    sample.update(thermal_level='unknown', thermal_auto_stop=self.thermal_guard.enabled)
                    self.sample = sample
                    self.history.append(sample)
                    self.session.update(sample)
                    self.notify()
                backoff = min(max(self.interval, backoff * 2), 15)
            except Exception as exc:
                # An output nobody has seen before must not freeze the page forever: say it and try again.
                traceback.print_exc()
                with self.lock:
                    if self.error != str(exc):
                        self.log(f'Could not read the device ({type(exc).__name__}): trying again.')
                    self.error = str(exc)
                    self.notify()
                backoff = min(max(self.interval, backoff * 2), 15)
            self.closed.wait(max(0.05, backoff - (time.monotonic() - tick)))

    def settings(self, data):
        if not isinstance(data, dict) or set(data) != {'auto_stop'} or type(data['auto_stop']) is not bool:
            raise ValueError('Settings accepts auto_stop as a boolean only.')
        with self.lock:
            if self.thermal_guard.enabled != data['auto_stop']:
                self.thermal_guard.enabled = data['auto_stop']
                self.thermal_guard.reset()
                self.log('Automatic thermal stop ' + ('enabled.' if data['auto_stop'] else 'disabled.'))
            self.notify()

    def check_thermal(self, sample):
        with self.lock:
            if not self.thermal_guard.update(sample):
                return
            try:
                self.action({'action': 'stop'})
            except (BusyError, ValueError):
                # Retry on the next fresh critical observation if a task is finishing.
                return
            self.thermal_guard.stopped = True
            self.log(f'Automatic thermal stop: critical temperature for {self.thermal_guard.seconds:.0f} seconds '
                     f'(skin {sample.get("skin_c")} °C, thermal {sample.get("thermal_label", "Unknown")}).')

    def action(self, data):
        action, fps, bitrate, package, gain = validate_action(data)
        with self.lock:
            busy = self.control['busy']
            if busy:
                if action != 'stop' and (action != 'cancel' or self.control['action'] not in {'record', 'preview'}):
                    raise BusyError('Another control command is running. Wait for it to finish.')
                if self.control.get('cancelling'):
                    raise BusyError('The current task is already finishing.')
                self.control['cancelling'] = True
                current_package = self.active_package
                thread = threading.Thread(target=self.finish_then_stop, args=(action == 'stop', fps, bitrate, current_package, self.active_gain), daemon=True)
                thread.start()
                return
            if action == 'cancel':
                raise ValueError('There is no active preview or recording to finish.')
            if not self.connected:
                raise ValueError(self.error or 'No device connected.')
            if action == 'stop' and package is None:
                package = self.active_package
            if action == 'start':
                self.active_package, self.active_gain = package, gain
            if action == 'record':
                self.recording_started_at = time.time()
                self.last_recording = None
            self.control = dict(busy=True, action=action, exit_code=None, package=package, audio_gain_db=gain, error=None, hint=None)
            self.worker = threading.Thread(target=self.run_action, args=(action, fps, bitrate, package, gain), daemon=True)
            self.worker.start()
            self.notify()

    def recording_status(self):
        now = time.time()
        active = bool(self.control.get('busy') and self.control.get('action') == 'record')
        files = []
        try:
            files = [entry for entry in self.recordings.iterdir() if entry.is_file() and entry.suffix.lower() in {'.mp4', '.mkv'} and not entry.name.startswith('.')]
        except OSError:
            pass
        stat = {entry: entry.stat() for entry in files if entry.exists()}
        result = dict(active=active, started_at=self.recording_started_at if active else None,
                      file=None, size_bytes=None, elapsed_s=None,
                      last_saved=None if active else self.last_recording)
        if active and self.recording_started_at is not None:
            result['elapsed_s'] = max(0.0, now - self.recording_started_at)
            candidates = [entry for entry in stat if stat[entry].st_mtime >= self.recording_started_at - 2]
            if candidates:
                newest = max(candidates, key=lambda entry: (stat[entry].st_mtime, stat[entry].st_size))
                result.update(file=newest.name, size_bytes=stat[newest].st_size)
        return result

    def _saved_recording(self, since):
        try:
            files = [entry for entry in self.recordings.iterdir()
                     if entry.is_file() and entry.suffix.lower() == '.mp4' and entry.stat().st_mtime >= since - 2]
        except OSError:
            return None
        if not files:
            return None
        newest = max(files, key=lambda entry: entry.stat().st_mtime)
        return dict(name=newest.name, size_bytes=newest.stat().st_size, completed_at=time.time())

    def open_folder(self):
        self.recordings.mkdir(parents=True, exist_ok=True)
        path = str(self.recordings)
        if os.name == 'nt':
            os.startfile(path)
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            opener = shutil.which('xdg-open')
            if not opener:
                raise OSError('xdg-open is not installed. Open the recordings folder manually.')
            subprocess.Popen([opener, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return dict(path=path)

    def screen_control(self, data):
        if not isinstance(data, dict) or set(data) != {'active'} or type(data['active']) is not bool:
            raise ValueError('Screen view accepts active as a boolean only.')
        if data['active']:
            if not self.connected:
                raise ValueError(self.error or 'No device connected.')
            return self.screen.start()
        return self.screen.stop()

    def apps(self):
        with self.lock:
            foreground = (self.sample or {}).get('foreground')
        entries = [dict(package=package, label=None) for package in self.adb.list_apps()]
        if foreground and not any(entry['package'] == foreground for entry in entries):
            entries.insert(0, dict(package=foreground, label=None))
        return dict(foreground=foreground, apps=entries)

    def finish_process(self):
        with self.lock:
            process, action = self.process, self.control['action']
        if not process or process.poll() is not None:
            return
        if action == 'record':
            try:
                process.stdin.write('q\n')
                process.stdin.flush()
                process.wait(timeout=15)
                return
            except (OSError, ValueError, subprocess.TimeoutExpired):
                self.log('Recording did not finish promptly; stopping its process tree. Check the output file.')
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True, timeout=10)
        else:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=4)
            except ProcessLookupError:
                pass
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)

    def finish_then_stop(self, stop, fps, bitrate, package=None, gain=DEFAULT_AUDIO_GAIN_DB):
        # Wait until Popen has published its process, without allowing a second command.
        worker = self.worker
        while worker and worker.is_alive():
            self.finish_process()
            worker.join(timeout=0.2)
        if not stop:
            with self.lock:
                self.control['busy'] = False
                self.control['cancelling'] = False
                self.notify()
        if stop and not self.closed.is_set():
            with self.lock:
                self.control = dict(busy=True, action='stop', exit_code=None)
            self.run_action('stop', fps, bitrate, package, gain)

    def run_action(self, action, fps, bitrate, package=None, gain=DEFAULT_AUDIO_GAIN_DB):
        code = 1
        record_started = time.time() if action == 'record' else None
        try:
            env = tool_environment()
            env.update(TRANSPORT='usb', FPS=str(fps), BITRATE=str(bitrate), GAME_PACKAGE=package or '',
                       AUDIO_GAIN_DB=str(gain), PYTHONUNBUFFERED='1')
            if self.adb.serial:
                env['ADB_SERIAL'] = self.adb.serial
                env['ANDROID_SERIAL'] = self.adb.serial
            if action == 'doctor':
                command = ([sys.executable, str(STATIC / 'doctor.py')] if os.name == 'nt'
                           else ['bash', str(ROOT / 'scripts/doctor.sh')])
            else:
                command = control_command(action, fps, bitrate, None, package, gain)
            self.log('> ' + action + (f' ({fps} FPS, {bitrate} bps)' if action == 'start' else ''))
            options = dict(cwd=self.root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, errors='replace', bufsize=1)
            if os.name != 'nt':
                options['start_new_session'] = True
            process = subprocess.Popen(command, **options)
            with self.lock:
                self.process = process
            report = []
            output = []
            for line in process.stdout:
                self.log(line)
                output.append(line)
                if action == 'doctor':
                    report.append(line)
            code = process.wait()
            if code != 0:
                text = ''.join(output)
                hint = None
                if action in {'preview', 'record'} and ('command not found' in text or 'not found' in text.lower()):
                    missing = [name for name in ('ffmpeg', 'ffplay') if not ffmpeg_binary(name)]
                    if missing:
                        hint = ('FFmpeg is missing on this PC (' + ', '.join(missing) + '). '
                                'Install FFmpeg or launch KeepHz through Start-KeepHz.sh so it is available in runtime/ffmpeg.')
                    else:
                        hint = 'Preview/record could not start. Check the activity log above.'
                elif action == 'record':
                    hint = 'Recording did not finish. Check the activity log above.'
                with self.lock:
                    self.control['error'] = f'{action} failed (exit {code}).'
                    self.control['hint'] = hint
            if action == 'doctor':
                report = ''.join(report)
                with self.lock:
                    rows = doctor_rows(report)
                    self.doctor = dict(report=report, rows=rows, compatibility=compatibility_verdict(self.device.get('soc', ''), rows))
        except (OSError, ValueError) as exc:
            self.log(f'Unable to run {action}: {exc}')
        finally:
            with self.lock:
                self.process = None
                # Keep busy until finish_then_stop has moved to the stop command.
                cancelling = self.control.get('cancelling', False)
                state = dict(self.control)
                self.control = dict(busy=cancelling, action=action, exit_code=code, cancelling=cancelling,
                                    error=state.get('error'), hint=state.get('hint'))
                if action == 'record':
                    self.recording_started_at = None
                    if code == 0 and record_started is not None:
                        saved = self._saved_recording(record_started)
                        if saved:
                            self.last_recording = saved
                if action == 'stop' and code == 0:
                    self.active_package = None
                self.notify()
            self.adb.invalidate()
            self.log(f'{action} finished (exit {code}).')

    def export(self):
        with self.lock:
            rows = list(self.session.rows)
            summary = self.session.summary()
        if not rows:
            raise ValueError('No capture session to export yet.')
        destination = self.root / 'results/sessions'
        destination.mkdir(parents=True, exist_ok=True)
        name = datetime.now(timezone.utc).strftime('session_%Y%m%dT%H%M%S_%fZ.csv')
        fields = ['timestamp', 'elapsed_s', 'hz', 'skin_c', 'battery_c', 'thermal_status', 'foreground', 'engine_running',
                  'game_fps', 'worst_frame_ms', 'game_layer', 'capture_fps', 'video_mbps', 'audio_lag_ms',
                  'cpu_c', 'gpu_c', 'battery_percent', 'charging', 'current_ma', 'power_w',
                  'thermal_level', 'thermal_auto_stop',
                  'session_duration_s', 'session_high_hz_s', 'session_observed_s', 'session_unknown_s', 'session_percent_120']
        with (destination / name).open('w', newline='', encoding='utf-8') as output:
            writer = csv.DictWriter(output, fieldnames=fields)
            writer.writeheader()
            for row in rows:
                line = {key: row.get(key) for key in fields}
                line['elapsed_s'] = row['elapsed_s']
                for key in ['duration_s', 'high_hz_s', 'observed_s', 'unknown_s', 'percent_120']:
                    line['session_' + key] = summary[key]
                writer.writerow(line)
        return dict(path='results/sessions/' + name, rows=len(rows))

    def close(self):
        self.closed.set()
        self.screen.stop()
        with self.lock:
            self.notify()
        self.finish_process()
        self.poller.join(timeout=7)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, dashboard):
        self.dashboard = dashboard
        super().__init__(address, Handler)
        host, port = self.server_address[:2]
        self.authorities = {f'{host}:{port}'}
        if host in {'127.0.0.1', '0.0.0.0'}:
            self.authorities.update({f'localhost:{port}', f'127.0.0.1:{port}'})
        if host == '0.0.0.0':
            # Only literal addresses belonging to this machine, never arbitrary Host names.
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                self.authorities.add(f'{info[4][0]}:{port}')


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *_):
        pass

    def secure(self):
        hosts = self.headers.get_all('Host', [])
        if len(hosts) != 1 or hosts[0].lower() not in self.server.authorities:
            self.respond(403, dict(error='Invalid Host header.'))
            return False
        origins = self.headers.get_all('Origin', [])
        if origins and (len(origins) != 1 or origins[0] != 'http://' + hosts[0]):
            self.respond(403, dict(error='Cross-origin requests are forbidden.'))
            return False
        if self.headers.get('Sec-Fetch-Site') == 'cross-site':
            self.respond(403, dict(error='Cross-site requests are forbidden.'))
            return False
        return True

    def respond(self, code, data, content_type='application/json; charset=utf-8'):
        body = json.dumps(data, allow_nan=False).encode() if not isinstance(data, bytes) else data
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.secure():
            return
        path = urlsplit(self.path).path
        dashboard = self.server.dashboard
        if path == '/api/events':
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.close_connection = True
            version = -1
            try:
                while not dashboard.closed.is_set():
                    with dashboard.changed:
                        if version == dashboard.version:
                            dashboard.changed.wait(timeout=10)
                        version = dashboard.version
                        state = dashboard.snapshot()
                    self.wfile.write(('event: state\ndata: ' + json.dumps(state, allow_nan=False) + '\n\n').encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass
        elif path == '/api/apps':
            try:
                self.respond(200, dashboard.apps())
            except AdbError as exc:
                self.respond(503, dict(error=str(exc)))
        elif path == '/api/screen/frame':
            frame = dashboard.screen.frame_bytes()
            if not frame:
                self.respond(404, dict(error='No screen frame yet. Start the browser screen view while the engine is running.'))
            else:
                self.respond(200, frame, 'image/jpeg')
        elif path in {'/api/status', '/api/device', '/api/session'}:
            state = dashboard.snapshot()
            self.respond(200, state if path == '/api/status' else state[path.rsplit('/', 1)[1]])
        elif path in {'/', '/index.html', '/app.js', '/chart.js', '/style.css'}:
            filename = 'index.html' if path == '/' else path[1:]
            mime = {'index.html': 'text/html', 'app.js': 'text/javascript', 'chart.js': 'text/javascript', 'style.css': 'text/css'}[filename]
            self.respond(200, (STATIC / filename).read_bytes(), mime + '; charset=utf-8')
        else:
            self.respond(404, dict(error='Not found.'))

    def do_POST(self):
        if not self.secure():
            self.close_connection = True
            return
        try:
            if self.headers.get('Transfer-Encoding'):
                raise ValueError('Transfer-Encoding is not supported.')
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 4096:
                raise ValueError('Expected a JSON body of at most 4096 bytes.')
            if self.headers.get_content_type() != 'application/json':
                raise ValueError('Content-Type must be application/json.')
            data = json.loads(self.rfile.read(length))
            path = urlsplit(self.path).path
            if path == '/api/action':
                self.server.dashboard.action(data)
                self.respond(202, dict(accepted=True))
            elif path == '/api/screen':
                self.respond(200, self.server.dashboard.screen_control(data))
            elif path == '/api/settings':
                self.server.dashboard.settings(data)
                self.respond(200, dict(accepted=True))
            elif path == '/api/export':
                if data != {}:
                    raise ValueError('Export accepts an empty JSON object only.')
                self.respond(200, self.server.dashboard.export())
            elif path == '/api/open-folder':
                if data != {}:
                    raise ValueError('Open folder accepts an empty JSON object only.')
                try:
                    self.respond(200, self.server.dashboard.open_folder())
                except OSError as exc:
                    self.respond(500, dict(error=str(exc)))
            else:
                self.respond(404, dict(error='Not found.'))
        except BusyError as exc:
            self.respond(409, dict(error=str(exc)))
        except (ValueError, UnicodeError) as exc:
            self.close_connection = True
            self.respond(400, dict(error=str(exc)))
        except OSError:
            self.respond(500, dict(error='Could not save the session. Check results/sessions permissions.'))


def main():
    parser = argparse.ArgumentParser(description='KeepHz local dashboard (Python 3.10+)')
    parser.add_argument('--host', default='127.0.0.1', help='Bind address; default: localhost only. Explicitly set a LAN IP to expose the dashboard.')
    parser.add_argument('--port', type=int, default=8120)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('--port must be between 0 and 65535')
    try:
        ipaddress.IPv4Address(args.host)
    except ValueError:
        if args.host != 'localhost':
            parser.error('--host must be localhost or an IPv4 address')
    dashboard = Dashboard()
    try:
        server = Server((args.host, args.port), dashboard)
    except OSError as exc:
        dashboard.close()
        parser.exit(1, f'Unable to start dashboard: {exc}\n')
    url = f'http://{args.host if args.host != "0.0.0.0" else "127.0.0.1"}:{server.server_port}/'
    print(f'KeepHz dashboard: {url}', flush=True)
    if not args.no_browser:
        def open_browser():
            try:
                webbrowser.open(url)
            except (OSError, webbrowser.Error):
                pass
        threading.Thread(target=open_browser, daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        dashboard.close()
        server.server_close()


if __name__ == '__main__':
    main()
