"""Read-only adb monitoring and honest time-weighted session measurements."""
import math
import os
from pathlib import Path
import re
import shutil
import shlex
import subprocess
import time
from tools.display_modes import parse_display_modes

THERMAL = ['None', 'Light', 'Moderate', 'Severe', 'Critical', 'Emergency', 'Shutdown']
# CPU/GPU junction temperatures must not be compared with skin thresholds.
WARNING_SKIN_C = 43.0
CRITICAL_SKIN_C = 46.0
CRITICAL_STATUS = 3  # Android Severe
CRITICAL_HOLD_S = 20.0
SLOW_INTERVAL_S = 8.0
THERMAL_MAX_GAP_S = 12.0
SLOW_PROBE = '''echo __THERMAL__
dumpsys thermalservice
echo __BATTERY__
dumpsys battery
echo __CURRENT__
cat /sys/class/power_supply/battery/current_now 2>/dev/null
echo __VOLTAGE__
cat /sys/class/power_supply/battery/voltage_now 2>/dev/null
echo __TOP__
top_activity=$(dumpsys activity activities | grep -m1 -E 'topResumedActivity|mResumedActivity')
[ -n "$top_activity" ] || top_activity=$(dumpsys window windows | grep -m1 mCurrentFocus)
printf '%s\\n' "$top_activity"
game_package=$(printf '%s\\n' "$top_activity" | sed -n 's@.* \\([a-zA-Z0-9_.]*\\)/.*@\\1@p')
echo __PS__
ps -A -o ARGS | grep -v '^sh -c '
'''
FAST_PROBE = '''echo __SF__
dumpsys SurfaceFlinger | grep -E 'Pacesetter Display|^Display [0-9]+$|activeFrameRateMode='
echo __LAYER__
layer=''
if [ -n "$game_package" ]; then
    layer=$(dumpsys SurfaceFlinger --list | awk -v package="$game_package" '
        {
            position=index($0, package)
            before=substr($0, position-1, 1)
            after=substr($0, position+length(package), 1)
            if (!position || (position>1 && before ~ /[A-Za-z0-9_.]/) || after ~ /[A-Za-z0-9_.]/) next
            if (!fallback) fallback=$0
            if (/SurfaceView/) { print; found=1; exit }
            if (/BLAST/ && !blast) blast=$0
        }
        END { if (!found) { if (blast) print blast; else if (fallback) print fallback } }')
fi
printf '%s\\n' "$layer"
echo __LATENCY__
[ -z "$layer" ] || dumpsys SurfaceFlinger --latency "$layer"
echo __LOG__
tail -c 8192 /data/local/tmp/keephz.log 2>/dev/null
echo __END__
'''
PROBE = SLOW_PROBE + FAST_PROBE
APPS_PROBE = '''echo __RECENTS__
dumpsys activity recents | grep -E 'Recent #|intent=' | head -80
echo __PROCS__
ps -A -o NAME | tail -n +2
echo __END__
'''
SLOW_KEYS = ('skin_c', 'battery_c', 'cpu_c', 'gpu_c', 'thermal_status', 'thermal_label',
             'battery_percent', 'charging', 'current_ma', 'power_w', 'foreground', 'engine_running')


def latency_metrics(raw):
    """Use actualPresent timestamps from the most recent <=1 s window."""
    frames = set()
    for line in raw.splitlines()[1:]:
        columns = line.split()
        if len(columns) != 3:
            continue
        try:
            values = [int(value) for value in columns]
        except ValueError:
            continue
        if all(0 < value < 9223372036854775807 for value in values):
            frames.add(values[1])
    if not frames:
        return dict(game_fps=None, worst_frame_ms=None)
    newest = max(frames)
    window = sorted(frame for frame in frames if newest - frame <= 1_000_000_000)
    if len(window) < 2:
        return dict(game_fps=None, worst_frame_ms=None)
    gaps = [later - earlier for earlier, later in zip(window, window[1:])]
    return dict(game_fps=(len(window) - 1) * 1e9 / (window[-1] - window[0]),
                worst_frame_ms=max(gaps) / 1e6)


def engine_metrics(raw):
    metrics = dict(capture_fps=None, video_mbps=None, audio_lag_ms=None, clients=None)
    clients = re.findall(r'Clients: raw=(\d+) unified=(\d+)', raw)
    if clients:
        metrics['clients'] = dict(zip(('raw', 'unified'), map(int, clients[-1])))
    lines = [line for line in raw.splitlines() if 'A/V Active:' in line]
    if lines:
        line = lines[-1]
        for key, pattern in (
            ('capture_fps', r'A/V Active:\s*([\d.,]+) FPS'),
            ('video_mbps', r'Video:\s*([\d.,]+) Mbps'),
            ('audio_lag_ms', r'AudioLag:\s*(-?[\d.,]+) ms')):
            match = re.search(pattern, line)
            try:
                # Some device locales print decimal commas ("A/V Active: 2,4 FPS").
                value = float(match[1].replace(',', '.')) if match else None
            except ValueError:
                value = None
            if value is not None and math.isfinite(value):
                metrics[key] = value
    return metrics


def thermal_level(sample):
    skin, status = sample.get('skin_c'), sample.get('thermal_status')
    if (skin is not None and skin >= CRITICAL_SKIN_C) or (status is not None and CRITICAL_STATUS <= status < len(THERMAL)):
        return 'critical'
    if (skin is not None and skin >= WARNING_SKIN_C) or (status is not None and 1 <= status < CRITICAL_STATUS):
        return 'warning'
    return 'normal' if skin is not None or status == 0 else 'unknown'


class ThermalGuard:
    """Require fresh consecutive critical HAL observations before requesting stop."""
    def __init__(self):
        self.enabled = False
        self.reset()

    def reset(self):
        self.since = self.last = None
        self.seconds = 0.0
        self.stopped = False

    def update(self, sample):
        stamp = sample.get('thermal_monotonic_s')
        if not self.enabled or sample.get('engine_running') is not True or thermal_level(sample) != 'critical' or stamp is None:
            self.reset()
            return False
        if self.last is not None and (stamp < self.last or stamp - self.last > THERMAL_MAX_GAP_S):
            self.reset()
        if self.last == stamp:
            return False
        if self.since is None:
            self.since = stamp
        self.last = stamp
        self.seconds = max(0.0, stamp - self.since)
        return self.seconds >= CRITICAL_HOLD_S and not self.stopped


def panel_hz(surface: str, display: str = '') -> float | None:
    # The scheduler's pacesetter is the physical panel, not the encoder display.
    pacesetter = re.search(r'Pacesetter Display[^\n]*\n(?:(?!\n\s*Display ).)*?activeFrameRateMode=\{fps=([\d.]+)', surface, re.S)
    rates = re.findall(r'activeFrameRateMode=\{fps=([\d.]+)', surface)
    try:
        value = float(pacesetter[1]) if pacesetter else float(rates[0]) if len(set(rates)) == 1 else None
    except ValueError:
        value = None
    if value is not None and math.isfinite(value) and 0 < value <= 1000:
        return value
    mode = parse_display_modes(display)['active_mode']
    return mode['fps'] if mode else None


def parse_apps(raw: str) -> list[str]:
    """Extract package names from recent tasks and running processes, newest first."""
    sections = dict(re.findall(r'__([A-Z]+)__\r?\n(.*?)(?=__[A-Z]+__)', raw, re.S))
    packages = []
    seen = set()
    recents = sections.get('RECENTS', '')
    for match in re.finditer(r'\bcmp=([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+)/', recents):
        package = match[1]
        if package not in seen:
            seen.add(package)
            packages.append(package)
    for match in re.finditer(r'\bA=\d+:(\w+(?:\.\w+)+)\b', recents):
        package = match[1]
        if package not in seen:
            seen.add(package)
            packages.append(package)
    for match in re.finditer(r'\bA=([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+)\b', recents):
        package = match[1]
        if package not in seen:
            seen.add(package)
            packages.append(package)
    processes = sections.get('PROCS', '')
    for line in processes.splitlines():
        package = line.strip()
        if len(package) <= 255 and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+', package) and package not in seen:
            seen.add(package)
            packages.append(package)
    return packages[:80]


def parse_sample(raw: str, display: str = '') -> dict:
    sections = dict(re.findall(r'__([A-Z]+)__\r?\n(.*?)(?=__[A-Z]+__)', raw, re.S))
    thermal = sections.get('THERMAL', '')
    current = thermal.partition('Current temperatures from HAL:')[2].split('Current cooling devices from HAL:')[0]
    temps = {}
    for value, kind, name in re.findall(r'Temperature\{mValue=([-\d.]+),\s*mType=(\d+),\s*mName=([^,}]+)', current):
        try:
            number = float(value)
        except ValueError:
            continue
        if math.isfinite(number) and -40 <= number <= 150:
            temps.setdefault(int(kind), []).append(number)
    battery = sections.get('BATTERY', '')

    def battery_number(key):
        match = re.search(r'(?m)^\s*' + key + r':\s*(-?\d+)\s*$', battery)
        return int(match[1]) if match else None

    def sys_number(key):
        value = sections.get(key, '').strip()
        return int(value) if re.fullmatch(r'-?\d+', value) else None

    battery_temp = battery_number('temperature')
    level, scale = battery_number('level'), battery_number('scale')
    charging_status = battery_number('status')
    powered = re.findall(r'(?m)^\s*(?:AC|USB|Wireless|Dock) powered:\s*(true|false)', battery)
    charging = charging_status == 2 if charging_status in (2, 3, 4, 5) else (any(v == 'true' for v in powered) if powered else None)
    current_ua, voltage_uv = sys_number('CURRENT'), sys_number('VOLTAGE')
    status = re.search(r'Thermal Status:\s*(\d+)', thermal)
    status = int(status[1]) if status else None
    foreground = re.search(r'\b([\w.]+)/(?:[\w.$]+)', sections.get('TOP', ''))
    ps = sections.get('PS', '')
    # Empty/denied ps is unknown, never proof that capture stopped.
    running = bool(re.search(r'(?:^|\s)it\.keephz\.engine\.KeepHz(?:\s|$)', ps)) if ps.strip() and 'denied' not in ps.lower() and 'bad ' not in ps.lower() else None
    metrics = engine_metrics(sections.get('LOG', ''))
    if running is False:
        metrics = dict.fromkeys(metrics)
    return dict(timestamp=time.time(), monotonic_s=time.monotonic(), hz=panel_hz(sections.get('SF', ''), display),
                skin_c=max(temps[3]) if temps.get(3) else None,
                battery_c=max(temps[2]) if temps.get(2) else battery_temp / 10 if battery_temp is not None else None,
                cpu_c=max(temps[0]) if temps.get(0) else None, gpu_c=max(temps[1]) if temps.get(1) else None,
                battery_percent=100 * level / scale if level is not None and scale and 0 <= level <= scale else None,
                charging=charging, current_ma=current_ua / 1000 if current_ua is not None else None,
                power_w=abs(current_ua * voltage_uv) / 1e12 if current_ua is not None and voltage_uv is not None and voltage_uv > 0 else None,
                thermal_status=status, thermal_label=THERMAL[status] if status is not None and status < len(THERMAL) else 'Unknown',
                foreground=foreground[1] if foreground else None, engine_running=running,
                game_layer=sections.get('LAYER', '').strip() or None,
                **latency_metrics(sections.get('LATENCY', '')), **metrics)



class AdbError(RuntimeError):
    def __init__(self, message, state='disconnected'):
        super().__init__(message)
        self.state = state


class Adb:
    def __init__(self):
        self.serial = None
        self.slow_cache = {}
        self.slow_at = None

    def run(self, *args, timeout=6):
        executable = shutil.which('adb')
        if not executable:
            raise AdbError('adb was not found. The launcher downloads it for you, or install Android platform-tools.', 'missing_adb')
        command = [executable] + (['-s', self.serial] if self.serial else []) + list(args)
        try:
            result = subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AdbError('adb did not respond. Check the USB connection; monitoring will retry.') from exc
        if result.returncode:
            raise AdbError('Device query failed. Check USB debugging and authorization; monitoring will retry.')
        return result.stdout.replace('\r', '')

    def select(self):
        lines = self.run('devices')
        devices = dict(re.findall(r'^([^\s]+)\s+(device|offline|unauthorized)\b', lines, re.M))
        requested = os.environ.get('ADB_SERIAL')
        if requested:
            if devices.get(requested) != 'device':
                raise AdbError('The ADB_SERIAL device is disconnected or unauthorized. Reconnect and allow USB debugging.', devices.get(requested, 'no_device'))
            self.serial = requested
        elif len(devices) > 1:
            raise AdbError('Multiple devices detected. Set ADB_SERIAL before starting the dashboard.', 'multiple')
        elif not devices:
            raise AdbError('No device connected. Connect a HONOR device with USB debugging enabled.', 'no_device')
        elif next(iter(devices.values())) != 'device':
            state = next(iter(devices.values()))
            raise AdbError(f'Device is {state}. Unlock it and allow USB debugging.', state)
        else:
            self.serial = next(iter(devices))
        return self.serial

    def metadata(self):
        props = dict(re.findall(r'^\[([^]]+)\]:\s*\[([^]]*)\]', self.run('shell', 'getprop'), re.M))
        return dict(model=props.get('ro.product.model') or 'Unknown', magicos=props.get('ro.build.version.magic') or 'Unknown',
                    soc=props.get('ro.soc.model') or props.get('ro.board.platform') or 'Unknown')

    def sample(self):
        now = time.monotonic()
        slow = self.slow_at is None or now - self.slow_at >= SLOW_INTERVAL_S
        prefix = SLOW_PROBE if slow else 'game_package=' + shlex.quote(self.slow_cache.get('foreground') or '') + '\n'
        raw = self.run('shell', prefix + FAST_PROBE)
        if '__END__' not in raw:
            raise AdbError('Device disconnected during monitoring. Retrying automatically.')
        result = parse_sample(raw)
        if slow:
            self.slow_cache = {key: result[key] for key in SLOW_KEYS}
            self.slow_at = now
        else:
            result.update(self.slow_cache)
        result['thermal_monotonic_s'] = self.slow_at
        if result['engine_running'] is not True:
            result.update(dict.fromkeys(('capture_fps', 'video_mbps', 'audio_lag_ms', 'clients')))
        if result['hz'] is None:
            result['hz'] = panel_hz('', self.run('shell', 'dumpsys display'))
        # Windows redirects stdout to the host; prefer it over an old device log.
        if os.name == 'nt' and result['engine_running']:
            try:
                with (Path(__file__).resolve().parents[2] / 'logs/keephz.log').open('rb') as source:
                    source.seek(0, 2)
                    source.seek(max(0, source.tell() - 8192))
                    result.update(engine_metrics(source.read().decode('utf-8', errors='replace')))
            except OSError:
                pass
        return result

    def list_apps(self):
        raw = self.run('shell', APPS_PROBE)
        if '__END__' not in raw:
            raise AdbError('Device disconnected during app discovery. Retrying automatically.')
        return parse_apps(raw)

    def invalidate(self):
        self.slow_cache = {}
        self.slow_at = None



class Session:
    """Integrate consecutive observations; gaps >3 seconds are unknown.

    Unknown time remains in the denominator. An interval is credited only when
    both endpoints are valid and the earlier observation reports >=119 Hz.
    """
    def __init__(self):
        self.reset()

    def reset(self):
        self.active = False
        self.started_at = None
        self.last = None
        self.end = None
        self.observed = self.high = self.unknown = 0.0
        self.peak = None
        self.rows = []

    def update(self, sample):
        now = sample['timestamp']
        running = sample.get('engine_running')
        if running is True and not self.active:
            self.reset()
            self.active = True
            self.started_at = now
        if not self.active:
            return
        if self.last:
            # Wall-clock corrections must not change retention or duration.
            dt = max(0, sample.get('monotonic_s', now) - self.last.get('monotonic_s', self.last['timestamp']))
            valid = dt <= 3 and self.last.get('hz') is not None and sample.get('hz') is not None and running is True and self.last.get('engine_running') is True
            if valid:
                self.observed += dt
                if self.last['hz'] >= 119:
                    self.high += dt
            else:
                self.unknown += dt
        temperatures = [sample[k] for k in ('skin_c', 'battery_c') if sample.get(k) is not None]
        if temperatures:
            self.peak = max(temperatures + ([self.peak] if self.peak is not None else []))
        self.last = sample.copy()
        self.end = now
        row = sample.copy()
        row['elapsed_s'] = self.observed + self.unknown
        self.rows.append(row)
        if running is False:
            self.active = False

    def summary(self):
        duration = self.observed + self.unknown
        return dict(active=self.active, started_at=self.started_at, duration_s=duration,
                    observed_s=self.observed, high_hz_s=self.high, unknown_s=self.unknown,
                    percent_120=min(100.0, 100 * self.high / duration) if duration else None,
                    peak_temperature_c=self.peak)
