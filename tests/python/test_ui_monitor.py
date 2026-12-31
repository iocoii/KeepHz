import json
import os
from pathlib import Path
import subprocess

import pytest

from tools.keephz_ui.monitor import (
    Adb, AdbError, FAST_PROBE, Session, ThermalGuard, engine_metrics,
    latency_metrics, panel_hz, parse_apps, parse_sample, thermal_level,
)


ROOT = Path(__file__).resolve().parents[2]
SNAPSHOTS = sorted((ROOT / "snapshots").glob("*/dumpsys_surfaceflinger.txt"))
FIXTURES = Path(__file__).parent / "fixtures"
# The full device dumps are private and deliberately not published: these two tests assert
# against real captures, so they are skipped rather than weakened when the dumps are absent.
needs_dumps = pytest.mark.skipif(
    not SNAPSHOTS or not (ROOT / "snapshots/20260827_160422_cod_120_running").is_dir(),
    reason="private device dumps are not part of the public snapshot")


def probe(**sections):
    return "".join(f"__{key}__\n{value}\n" for key, value in sections.items()) + "__END__\n"


@needs_dumps
@pytest.mark.parametrize("path", SNAPSHOTS or [None], ids=lambda path: path.parent.name if path else "no-dumps")
def test_physical_panel_rate_from_real_snapshots(path):
    recording = path.parent.name in {"20260827_160502_cod_with_screen_recording", "20260827_160821_scrcpy_running"}
    expected = 60 if recording else 120
    assert panel_hz(path.read_text()) == pytest.approx(expected, abs=0.001)
    # The physical display fallback must not use the stale logical 120 Hz override.
    assert panel_hz("unavailable", path.with_name("dumpsys_display.txt").read_text()) == pytest.approx(expected, abs=0.001)


def test_pacesetter_wins_over_encoder_display():
    surface = "Display 99\n activeFrameRateMode={fps=30.0 Hz}\nPacesetter Display 7\n activeFrameRateMode={fps=120.0 Hz}\nDisplay 8\n activeFrameRateMode={fps=60.0 Hz}\n"
    assert panel_hz(surface) == 120
    assert panel_hz("activeFrameRateMode={fps=30.0 Hz}\nactiveFrameRateMode={fps=60.0 Hz}") is None


@pytest.mark.parametrize("text", ["", "Permission denied", "activeFrameRateMode={fps=nan}", "activeFrameRateMode={fps=0}", "activeFrameRateMode={fps=99999}", "activeFrameRateMode={fps=..}"])
def test_unknown_and_malformed_rates_are_not_invented(text):
    assert panel_hz(text) is None


@needs_dumps
def test_current_hal_temperatures_and_latest_client_log():
    directory = ROOT / "snapshots/20260827_160422_cod_120_running"
    sample = parse_sample(probe(
        SF=(directory / "dumpsys_surfaceflinger.txt").read_text(),
        THERMAL=(directory / "dumpsys_thermalservice.txt").read_text(),
        BATTERY="temperature: 333",
        TOP="mResumedActivity: ActivityRecord{1 u0 com.example.game/.Main t1}",
        PS="ARGS\napp_process / it.keephz.engine.KeepHz 120\n",
        LOG="Clients: raw=0 unified=1\nClients: raw=2 unified=3"))
    assert sample["skin_c"] == 35.689  # Cached 32.817 is stale.
    assert sample["battery_c"] == 32.0
    assert sample["thermal_status"] == 0
    assert sample["thermal_label"] == "None"
    assert sample["foreground"] == "com.example.game"
    assert sample["engine_running"] is True
    assert sample["clients"] == {"raw": 2, "unified": 3}


def test_unknown_measurements_and_battery_fallback():
    sample = parse_sample(probe(THERMAL="Thermal Status: 99", BATTERY="temperature: 341", PS="Permission denied"))
    assert sample["hz"] is None
    assert sample["skin_c"] is None
    assert sample["battery_c"] == 34.1
    assert sample["thermal_label"] == "Unknown"
    assert sample["engine_running"] is None
    assert sample["clients"] is None
    assert parse_sample(probe(PS="ARGS\n/system/bin/surfaceflinger"))["engine_running"] is False
    assert parse_sample(probe(PS="app_process / it.keephz.engine.KeepHzExtra"))["engine_running"] is False


def test_malformed_temperatures_do_not_stop_monitoring():
    sample = parse_sample(probe(THERMAL="Current temperatures from HAL:\n"
        "Temperature{mValue=.., mType=3, mName=skin, mStatus=0}\n"
        "Temperature{mValue=9999, mType=2, mName=battery, mStatus=0}"))
    assert sample["skin_c"] is None
    assert sample["battery_c"] is None


def observation(timestamp, hz=120, running=True, temperature=35):
    return dict(timestamp=timestamp, hz=hz, engine_running=running, skin_c=temperature, battery_c=None)


def test_session_is_time_weighted_with_exact_threshold_and_unknown_denominator():
    session = Session()
    session.update(observation(99, running=False))
    assert session.summary()["percent_120"] is None
    for row in [observation(100, 119), observation(102, 118.999), observation(103, 120),
                observation(105, None, running=None), observation(110, 120),
                observation(111, 120, temperature=42), observation(112, running=False)]:
        session.update(row)
    summary = session.summary()
    assert summary["active"] is False
    assert summary["duration_s"] == 12
    assert summary["high_hz_s"] == 3
    assert summary["observed_s"] == 4
    assert summary["unknown_s"] == 8
    assert summary["percent_120"] == 25
    assert summary["peak_temperature_c"] == 42


def test_session_does_not_round_a_short_drop_to_100_percent():
    session = Session()
    for row in [observation(100), observation(101), observation(101.0001, 60), observation(101.0002)]:
        session.update(row)
    result = session.summary()["percent_120"]
    assert 99.9 < result < 100
    assert result == pytest.approx(100 * 1.0001 / 1.0002)


def test_new_capture_resets_previous_session():
    session = Session()
    for row in [observation(100), observation(101, running=False), observation(110, 60, temperature=30), observation(111, 60, temperature=30)]:
        session.update(row)
    summary = session.summary()
    assert summary["started_at"] == 110
    assert summary["duration_s"] == 1
    assert summary["percent_120"] == 0
    assert summary["peak_temperature_c"] == 30
    assert len(session.rows) == 2


@pytest.mark.parametrize(("devices", "message", "state"), [
    ("", "No device", "no_device"),
    ("one\tdevice\ntwo\tdevice", "Multiple devices", "multiple"),
    ("one\tunauthorized", "unauthorized", "unauthorized"),
    ("one\toffline", "offline", "offline"),
])
def test_adb_device_errors(monkeypatch, devices, message, state):
    monkeypatch.delenv("ADB_SERIAL", raising=False)
    adb = Adb()
    monkeypatch.setattr(adb, "run", lambda *args: "List of devices attached\n" + devices)
    with pytest.raises(AdbError, match=message) as error:
        adb.select()
    assert error.value.state == state


def test_adb_serial_selects_explicit_device(monkeypatch):
    monkeypatch.setenv("ADB_SERIAL", "two")
    adb = Adb()
    monkeypatch.setattr(adb, "run", lambda *args: "List of devices attached\none\tdevice\ntwo\tdevice\n")
    assert adb.select() == "two"
    monkeypatch.setenv("ADB_SERIAL", "absent")
    with pytest.raises(AdbError, match="ADB_SERIAL"):
        adb.select()


def test_adb_missing_executable_and_incomplete_probe(monkeypatch):
    monkeypatch.setattr("tools.keephz_ui.monitor.shutil.which", lambda _: None)
    with pytest.raises(AdbError, match="adb was not found") as error:
        Adb().run("devices")
    assert error.value.state == 'missing_adb'
    assert 'launcher downloads it for you' in str(error.value)
    adb = Adb()
    monkeypatch.setattr(adb, "run", lambda *args: "__SF__\nactiveFrameRateMode={fps=120}")
    with pytest.raises(AdbError, match="disconnected"):
        adb.sample()


def test_session_duration_uses_monotonic_time_across_wall_clock_correction():
    session = Session()
    first = observation(100)
    first['monotonic_s'] = 10
    second = observation(500)
    second['monotonic_s'] = 11
    session.update(first)
    session.update(second)
    assert session.summary()['duration_s'] == 1
    assert session.summary()['percent_120'] == 100
    assert session.rows[-1]['elapsed_s'] == 1


def test_game_latency_fixture_uses_actual_presents_and_reports_dropped_frames():
    result = latency_metrics((FIXTURES / 'ui_surface_latency.txt').read_text())
    assert result['game_fps'] == pytest.approx(58, abs=0.01)
    assert result['worst_frame_ms'] == pytest.approx(50, abs=0.01)
    # Desired and ready timestamps need not match the actual display cadence.
    assert latency_metrics('8333333\n1 1000000000 1\n2 1020000000 9\n')['game_fps'] == 50


@pytest.mark.parametrize('raw', ['', '8333333\n', 'Permission denied',
    '8333333\n0 0 0\n1 9223372036854775807 1\n',
    '8333333\n1 1000000000 1\n1 1000000000 1\n',
    '8333333\nnot three numbers\n1 0 1\n'])
def test_unavailable_latency_is_unknown_never_zero(raw):
    assert latency_metrics(raw) == {'game_fps': None, 'worst_frame_ms': None}


def test_latency_discards_old_frames_outside_latest_second():
    result = latency_metrics('8333333\n1 1000000000 1\n1 3000000000 1\n1 3020000000 1\n')
    assert result == {'game_fps': 50, 'worst_frame_ms': 20}


def test_latest_engine_line_contains_capture_rate_bitrate_and_audio_lag():
    result = engine_metrics((FIXTURES / 'ui_engine_log.txt').read_text())
    assert result == dict(capture_fps=119.8, video_mbps=9.87, audio_lag_ms=3.2,
                          clients={'raw': 1, 'unified': 2})
    # Some device locales print decimal commas; numbers must still parse.
    assert engine_metrics('A/V Active: 2,4 FPS | Video: 0,54 Mbps | AudioLag: 21,3 ms | Clients: raw=0 unified=1') == dict(
        capture_fps=2.4, video_mbps=0.54, audio_lag_ms=21.3, clients={'raw': 0, 'unified': 1})
    assert engine_metrics('A/V Active: 0.2 FPS | Video: 0.01 Mbps | AudioLag: -1.5 ms')['capture_fps'] == 0.2
    assert engine_metrics('A/V Active: bad FPS')['capture_fps'] is None
    assert engine_metrics('A/V Active: .. FPS')['capture_fps'] is None
    assert all(value is None for value in engine_metrics('').values())


def test_cpu_gpu_maxima_are_current_hal_values_and_battery_power_is_signed():
    result = parse_sample(probe(THERMAL=(FIXTURES / 'ui_thermal_hal.txt').read_text(),
        BATTERY=(FIXTURES / 'ui_battery.txt').read_text(), CURRENT='-850000', VOLTAGE='3798000'))
    assert result['cpu_c'] == 54.8  # The cached CPU maximum is 78.5.
    assert result['gpu_c'] == 48.9  # The cached GPU maximum is 49.7.
    assert result['skin_c'] == 35.689
    assert result['battery_percent'] == 29
    assert result['charging'] is True
    assert result['current_ma'] == -850
    assert result['power_w'] == pytest.approx(3.2283)


@pytest.mark.parametrize('status,powered,expected', [
    (2, 'false', True), (3, 'true', False), (4, 'true', False),
    (5, 'true', False), (1, 'true', True), (1, 'false', False),
])
def test_battery_charging_status_is_not_inferred_from_current_sign(status, powered, expected):
    result = parse_sample(probe(BATTERY=f'USB powered: {powered}\nstatus: {status}\nlevel: 1\nscale: 2'))
    assert result['charging'] is expected
    assert result['battery_percent'] == 50
    assert result['current_ma'] is None and result['power_w'] is None


@pytest.mark.parametrize('battery,current,voltage', [
    ('', '', ''), ('level: 105\nscale: 100', 'Permission denied', '4000000'),
    ('level: 2\nscale: 0', '1000000', 'bad'),
])
def test_missing_battery_data_stays_unknown(battery, current, voltage):
    result = parse_sample(probe(BATTERY=battery, CURRENT=current, VOLTAGE=voltage))
    assert result['battery_percent'] is None
    assert result['charging'] is None
    assert result['power_w'] is None


def test_stopped_engine_does_not_show_historical_log_metrics():
    result = parse_sample(probe(PS='ARGS\n/system/bin/surfaceflinger',
                               LOG=(FIXTURES / 'ui_engine_log.txt').read_text()))
    for key in ('capture_fps', 'video_mbps', 'audio_lag_ms', 'clients'):
        assert result[key] is None


@pytest.mark.parametrize('skin,status,expected', [
    (None, None, 'unknown'), (None, 0, 'normal'), (42.999, 0, 'normal'),
    (43, 0, 'warning'), (45.999, 0, 'warning'), (46, 0, 'critical'),
    (35, 1, 'warning'), (35, 2, 'warning'), (35, 3, 'critical'),
    (None, 6, 'critical'), (None, 99, 'unknown'),
])
def test_thermal_thresholds_use_skin_and_android_severity(skin, status, expected):
    assert thermal_level(dict(skin_c=skin, thermal_status=status, cpu_c=90, gpu_c=85)) == expected


def critical(stamp, **changes):
    return dict(thermal_monotonic_s=stamp, skin_c=46.1, thermal_status=3,
                engine_running=True, **changes)


def test_thermal_guard_is_opt_in_and_requires_twenty_seconds_of_fresh_evidence():
    guard = ThermalGuard()
    for stamp in [0, 8, 16, 24]:
        assert guard.update(critical(stamp)) is False
    guard.enabled = True
    assert not guard.update(critical(30))
    assert not guard.update(critical(38))
    assert not guard.update(critical(46))
    assert guard.update(critical(50)) is True
    assert guard.seconds == 20
    guard.stopped = True
    assert not guard.update(critical(58))


def test_thermal_guard_cached_values_do_not_advance_and_cooling_restarts_hold():
    guard = ThermalGuard()
    guard.enabled = True
    assert not guard.update(critical(0))
    assert not guard.update(critical(8))
    for _ in range(20):
        assert not guard.update(critical(8))
    assert guard.seconds == 8
    cool = critical(16)
    cool.update(skin_c=42, thermal_status=0)
    assert not guard.update(cool)
    assert guard.seconds == 0
    assert not guard.update(critical(24))
    assert not guard.update(critical(32))
    assert not guard.update(critical(40))
    assert guard.update(critical(48))


@pytest.mark.parametrize('break_sample', [
    {'thermal_monotonic_s': None}, {'engine_running': None}, {'engine_running': False},
    {'skin_c': None, 'thermal_status': None}, {'skin_c': 45, 'thermal_status': 2},
])
def test_thermal_guard_interrupted_observations_reset_hold(break_sample):
    guard = ThermalGuard()
    guard.enabled = True
    guard.update(critical(0))
    guard.update(critical(8))
    interrupted = critical(16)
    interrupted.update(break_sample)
    assert not guard.update(interrupted)
    assert guard.seconds == 0
    assert not guard.update(critical(24))


def test_thermal_guard_long_or_reversed_time_gap_restarts_hold():
    guard = ThermalGuard()
    guard.enabled = True
    for stamp in [0, 8, 24, 32, 10]:
        assert not guard.update(critical(stamp))
    assert guard.seconds == 0
    assert not guard.update(critical(18))
    assert not guard.update(critical(26))
    assert guard.update(critical(30))


def test_adb_fast_poll_reuses_slow_measurements_and_invalidates_on_reconnect(monkeypatch):
    adb = Adb()
    clock = [0]
    monkeypatch.setattr('tools.keephz_ui.monitor.time.monotonic', lambda: clock[0])
    commands = []

    def run(*args):
        command = args[-1]
        commands.append(command)
        data = dict(SF='activeFrameRateMode={fps=120}', LATENCY=(FIXTURES / 'ui_surface_latency.txt').read_text(),
                    LOG=(FIXTURES / 'ui_engine_log.txt').read_text())
        if '__THERMAL__' in command:
            data.update(THERMAL=(FIXTURES / 'ui_thermal_hal.txt').read_text(),
                        TOP='mResumedActivity: ActivityRecord{1 u0 com.example.game/.Main t1}',
                        PS='app_process / it.keephz.engine.KeepHz')
        return probe(**data)

    monkeypatch.setattr(adb, 'run', run)
    first = adb.sample()
    clock[0] = 2
    second = adb.sample()
    assert second['skin_c'] == first['skin_c'] == 35.689
    assert second['cpu_c'] == first['cpu_c'] == 54.8
    assert second['capture_fps'] == 119.8
    assert second['engine_running'] is True
    assert second['thermal_monotonic_s'] == 0
    assert '__THERMAL__' in commands[0] and '__THERMAL__' not in commands[1]
    assert 'com.example.game' in commands[1]
    clock[0] = 8
    assert adb.sample()['thermal_monotonic_s'] == 8
    assert '__THERMAL__' in commands[-1]
    adb.invalidate()
    clock[0] = 10
    assert adb.sample()['thermal_monotonic_s'] == 10
    assert '__THERMAL__' in commands[-1]


@pytest.mark.parametrize('kind', ['SurfaceView', 'BLAST', 'fallback', 'absent'])
def test_layer_discovery_preserves_shell_metacharacters_and_preferences(tmp_path, kind):
    package = 'com.example.game'
    layers = ['com.other.game/.Main#8', f'SurfaceView[{package}.extra/.Main](BLAST)#9',
              f'SurfaceView[other{package}/.Main](BLAST)#10']
    app = f'{package}/.Main Activity #11'
    blast = f'{package}/.Main (BLAST)#12'
    surface = f"SurfaceView[{package}/.Main Activity](BLAST)#13 'quote' $(echo injected)"
    if kind != 'absent':
        layers.append(app)
    if kind in {'BLAST', 'SurfaceView'}:
        layers.append(blast)
    if kind == 'SurfaceView':
        layers.append(surface)
    expected = {'SurfaceView': surface, 'BLAST': blast, 'fallback': app, 'absent': None}[kind]
    log = tmp_path / 'arguments.json'
    helper = tmp_path / 'dumpsys'
    helper.write_text('#!/usr/bin/env python3\nimport json, os, sys\n'
        'if sys.argv[1:] == ["SurfaceFlinger", "--list"]: print(os.environ["UI_TEST_LAYERS"])\n'
        'elif sys.argv[1:3] == ["SurfaceFlinger", "--latency"]:\n'
        '    open(os.environ["UI_TEST_ARGUMENTS"], "w").write(json.dumps(sys.argv[3:]))\n'
        '    print("8333333\\n1 1000000000 1\\n1 1020000000 1")\n')
    helper.chmod(0o755)
    env = os.environ.copy()
    env.update(PATH=str(tmp_path) + os.pathsep + os.path.dirname(os.sys.executable) + os.pathsep + env.get('PATH', ''),
               UI_TEST_LAYERS='\n'.join(layers), UI_TEST_ARGUMENTS=str(log))
    result = subprocess.run(['sh', '-c', 'game_package=com.example.game\n' + FAST_PROBE],
                            env=env, capture_output=True, text=True, timeout=5)
    assert result.returncode == 0
    sample = parse_sample(result.stdout)
    assert sample['game_layer'] == expected
    if expected:
        assert json.loads(log.read_text()) == [expected]
        assert sample['game_fps'] == 50
    else:
        assert not log.exists()
        assert sample['game_fps'] is None


def test_parse_apps_reads_recent_tasks_and_running_processes_in_order():
    raw = probe(
        RECENTS="* Recent #0: Task{abc #42 type=standard A=10123:com.example.game U=0 visible=true}\n"
                "  intent={act=android.intent.action.MAIN cmp=com.example.game/.MainActivity}\n"
                "* Recent #1: Task{def #7 type=standard A=10100:com.example.other U=0 visible=false}\n"
                "  intent={act=android.intent.action.MAIN cmp=com.example.other/.Main}\n",
        PROCS="NAME\ncom.example.game\ncom.example.running\nit.keephz.engine.KeepHz\nnot a package\n")
    assert parse_apps(raw) == ["com.example.game", "com.example.other", "com.example.running",
                               "it.keephz.engine.KeepHz"]
    assert parse_apps(probe(RECENTS="", PROCS="")) == []
    assert parse_apps("malformed") == []


def test_adb_list_apps_rejects_incomplete_probe(monkeypatch):
    adb = Adb()
    monkeypatch.setattr(adb, "run", lambda *args: probe(RECENTS="", PROCS="com.example.running"))
    assert adb.list_apps() == ["com.example.running"]
    monkeypatch.setattr(adb, "run", lambda *args: "__RECENTS__\npartial")
    with pytest.raises(AdbError, match="disconnected"):
        adb.list_apps()


def test_process_probe_excludes_its_own_shell_command():
    # The probe script itself contains the KeepHz log path and markers. If ps lists the
    # `sh -c` wrapper, its single giant line hides the engine process (or the markers
    # split the output early), so the wrapper must be filtered out in the device shell.
    from tools.keephz_ui.monitor import PROBE, SLOW_PROBE
    assert "ps -A -o ARGS | grep -v '^sh -c '" in SLOW_PROBE
    assert "ps -A -o ARGS | grep -v '^sh -c '" in PROBE
