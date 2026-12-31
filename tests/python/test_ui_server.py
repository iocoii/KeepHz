import csv
import http.client
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

import pytest

from tools.keephz_ui.server import BusyError, Dashboard, compatibility_verdict, control_command, doctor_rows, validate_action


ROOT = Path(__file__).resolve().parents[2]
FAKE_ADB = Path(__file__).parent / "fixtures/ui_fake_adb"
# The fake adb replays a real device snapshot; without it (public snapshot, dumps removed) the
# tests that drive it are skipped instead of asserting on invented data.
DEVICE_DUMPS = ROOT / "snapshots/20260827_160422_cod_120_running"
needs_dumps = pytest.mark.skipif(not DEVICE_DUMPS.is_dir(), reason="private device dumps not published")


class Environment(dict):
    def __repr__(self):
        # Pytest's fixture failure display must never dump inherited secrets.
        return "<fake adb environment>"


@pytest.mark.parametrize("fps", [30, 60, 120])
@pytest.mark.parametrize("bitrate", [1000000, 20000000, 100000000])
def test_valid_control_parameters(fps, bitrate):
    assert validate_action(dict(action="start", fps=fps, bitrate=bitrate)) == ("start", fps, bitrate, None, 0.0)


@pytest.mark.parametrize("data", [
    None, [], "start", {}, {"action": ["start"]}, {"action": "shell"},
    {"action": "start; rm -rf /"}, {"action": "start", "command": "whoami"},
    *({"action": "start", "fps": value} for value in [True, False, 24, 59, "60", 60.0, None]),
    *({"action": "record", "bitrate": value} for value in [True, False, 999999, 100000001, "20000000", 20000000.0, None]),
])
def test_untrusted_control_parameters_are_rejected(data):
    with pytest.raises(ValueError):
        validate_action(data)


def test_platform_commands_delegate_to_existing_scripts():
    linux = control_command("start", 120, 24000000, windows=False)
    assert linux == ["bash", str(ROOT / "scripts/keephz.sh"), "start", "120", "24000000"]
    assert control_command("start", 60, 10000000, windows=True)[7:] == ["-Fps", "60", "-Bitrate", "10000000"]
    assert control_command("start", 60, 10000000, windows=True, audio_gain_db=6)[-2:] == ["-AudioGainDb", "6"]
    assert control_command("preview", 30, 20000000, windows=False)[-2:] == ["view", "30"]
    assert control_command("stop", 60, 20000000, windows=False)[-1] == "stop"
    for action, switch in [("start", "-Start"), ("stop", "-Stop"), ("preview", "-Play"), ("record", "-Record")]:
        command = control_command(action, 120, 24000000, windows=True)
        assert command[:5] == ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
        assert command[5] == str(ROOT / "scripts/keephz.ps1")
        assert command[6] == switch
        if action != "stop":
            assert command[7:11] == ["-Fps", "120", "-Bitrate", "24000000"]
        if action == "preview":
            assert command[-2:] == ["-Restarts", "1"]


def test_doctor_verdict_rows_match_english_cli():
    report = "| Check | Verdict | Detail |\n| adb | OK | Found |\n| Encoder | MISSING | Not available |\n| MagicOS | UNKNOWN | No device |\n"
    assert doctor_rows(report) == [
        {"label": "adb", "verdict": "OK", "detail": "Found"},
        {"label": "Encoder", "verdict": "MISSING", "detail": "Not available"},
        {"label": "MagicOS", "verdict": "UNKNOWN", "detail": "No device"},
    ]


def wait_until(predicate, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.04)
    raise AssertionError("Timed out waiting for dashboard state")


@pytest.fixture
def fake_adb_environment(tmp_path):
    if not DEVICE_DUMPS.is_dir():
        pytest.skip("private device dumps are not published; the fake adb has nothing to replay")
    directory = tmp_path / "bin"
    directory.mkdir()
    executable = directory / "adb"
    shutil.copyfile(FAKE_ADB, executable)
    executable.chmod(0o755)
    state = tmp_path / "adb-state"
    state.write_text("connected")
    env = Environment(os.environ)
    env.pop("ADB_SERIAL", None)
    env.update(PATH=str(directory) + os.pathsep + env.get("PATH", ""),
               UI_FAKE_ADB_ROOT=str(ROOT), UI_FAKE_ADB_STATE=str(state))
    return env, state


@pytest.fixture
def running_server(fake_adb_environment):
    env, state_file = fake_adb_environment
    process = subprocess.Popen([sys.executable, str(ROOT / "tools/keephz_ui"), "--port", "0", "--no-browser"],
                               cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines = queue.Queue()
    reader = threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True)
    reader.start()
    try:
        line = lines.get(timeout=8)
        if line.startswith('Unable to start dashboard:') and ('[Errno 1] Operation not permitted' in line or '[Errno 13] Permission denied' in line):
            pytest.skip('Sandbox denies binding a localhost socket; socket-free HTTP/SSE integration runs separately.')
        assert line.startswith("KeepHz dashboard: http://127.0.0.1:"), line
        url = line.split("dashboard: ", 1)[1].strip()
        yield urlsplit(url).port, state_file
    finally:
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        process.stdout.close()


def request(port, path, method="GET", data=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    request_headers = dict(headers or {})
    body = None
    if data is not None:
        body = json.dumps(data)
        request_headers.setdefault("Content-Type", "application/json")
    try:
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        payload = response.read()
        if "application/json" in response.getheader("Content-Type", ""):
            payload = json.loads(payload)
        return response.status, payload
    finally:
        connection.close()


def test_real_cli_server_with_fake_adb_api_sse_security_and_reconnection(running_server):
    port, state_file = running_server
    status = wait_until(lambda: (state if (state := request(port, "/api/status")[1])["connected"] else None))
    assert status["device"] == {"model": "ROD2-W09", "magicos": "MagicOS_10.0.0", "soc": "SM8635"}
    assert status["sample"]["hz"] == 120
    assert status["sample"]["skin_c"] == 35.689
    assert status["sample"]["engine_running"] is True
    assert status["sample"]["clients"] == {"raw": 1, "unified": 2}
    assert status["connection_state"] == "connected"
    assert status["sample"]["game_fps"] == pytest.approx(58, abs=0.01)
    assert status["sample"]["capture_fps"] == 119.8
    assert status["sample"]["cpu_c"] == 54.8
    assert status["sample"]["gpu_c"] == 48.9
    assert status["sample"]["battery_percent"] == 29
    assert status["sample"]["charging"] is True
    assert status["thermal"]["auto_stop"] is False
    assert request(port, "/api/device") == (200, status["device"])
    assert request(port, "/api/session")[1]["active"] is True
    for path in ["/", "/index.html", "/app.js", "/chart.js", "/style.css"]:
        code, body = request(port, path)
        assert code == 200 and len(body) > 100
    assert request(port, "/api/apps") == (200, {"foreground": "com.activision.callofduty.shooter", "apps": [
        {"package": "com.activision.callofduty.shooter", "label": None},
        {"package": "com.example.game", "label": None},
        {"package": "com.example.other", "label": None},
        {"package": "it.keephz.engine.KeepHz", "label": None},
    ]})
    assert request(port, "/../server.py")[0] == 404
    assert request(port, "/api/status", headers={"Host": "evil.example"})[0] == 403
    assert request(port, "/api/status", headers={"Origin": "https://evil.example"})[0] == 403
    assert request(port, "/api/status", headers={"Origin": f"http://127.0.0.1:{port}"})[0] == 200
    assert request(port, "/api/action", "POST", {"action": "start"}, {"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert request(port, "/api/action", "POST", {"action": "shell", "command": "id"})[0] == 400
    assert request(port, "/api/action", "POST", {"action": "start", "fps": True})[0] == 400
    assert request(port, "/api/export", "POST", {"path": "/tmp/arbitrary.csv"})[0] == 400

    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.putrequest("GET", "/api/status")
        connection.putheader("Host", f"127.0.0.1:{port}")
        connection.endheaders()
        response = connection.getresponse()
        assert response.status == 403  # Duplicate Host headers cannot bypass validation.
        response.read()
    finally:
        connection.close()

    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", "/api/events")
        response = connection.getresponse()
        assert response.status == 200
        assert response.getheader("Content-Type") == "text/event-stream"
        assert response.readline() == b"event: state\n"
        event = response.readline()
        assert event.startswith(b"data: ")
        assert json.loads(event[6:])["connected"] is True
        assert response.readline() == b"\n"
    finally:
        connection.close()

    previous_tick = request(port, "/api/status")[1]["sample"]["timestamp"]
    state_file.write_text("fallback")
    # Force a display fallback, then disconnect and recover without restarting HTTP.
    wait_until(lambda: request(port, "/api/status")[1]["sample"]["timestamp"] > previous_tick)
    assert request(port, "/api/status")[1]["sample"]["hz"] == pytest.approx(120, abs=0.001)
    state_file.write_text("disconnected")
    disconnected = wait_until(lambda: (state if not (state := request(port, "/api/status")[1])["connected"] else None))
    assert "No device" in disconnected["error"]
    assert disconnected["connection_state"] == "no_device"
    assert disconnected["sample"]["hz"] is None
    assert disconnected["sample"]["engine_running"] is None
    assert disconnected["session"]["active"] is True
    state_file.write_text("connected")
    wait_until(lambda: request(port, "/api/status")[1]["connected"])


def test_export_writes_precise_session_csv_inside_results(tmp_path, monkeypatch):
    monkeypatch.setattr(Dashboard, "poll", lambda self: None)
    dashboard = Dashboard(root=tmp_path)
    try:
        with pytest.raises(ValueError, match="No capture session"):
            dashboard.export()
        for timestamp, hz in [(100, 120), (101, 60), (103, 120)]:
            dashboard.session.update(dict(timestamp=timestamp, hz=hz, engine_running=True, skin_c=35.125, battery_c=None,
                game_fps=59.8, worst_frame_ms=33.3, capture_fps=119.8, video_mbps=9.87, audio_lag_ms=3.2,
                cpu_c=54.8, gpu_c=48.9, battery_percent=29, charging=True, current_ma=-850, power_w=3.2283))
        result = dashboard.export()
        path = tmp_path / result["path"]
        assert path.parent == tmp_path / "results/sessions"
        assert result["rows"] == 3
        with path.open(newline="") as source:
            rows = list(csv.DictReader(source))
        assert [float(row["elapsed_s"]) for row in rows] == [0, 1, 3]
        assert float(rows[-1]["session_percent_120"]) == 100 / 3
        assert float(rows[-1]["session_duration_s"]) == 3
        assert float(rows[-1]["session_unknown_s"]) == 0
        for key, value in dict(game_fps=59.8, worst_frame_ms=33.3, capture_fps=119.8, video_mbps=9.87,
                               audio_lag_ms=3.2, cpu_c=54.8, gpu_c=48.9, battery_percent=29,
                               current_ma=-850, power_w=3.2283).items():
            assert float(rows[-1][key]) == value
        assert rows[-1]['charging'] == 'True'
    finally:
        dashboard.close()


def test_controls_serialize_and_cancel_recording(tmp_path, monkeypatch):
    monkeypatch.setattr(Dashboard, "poll", lambda self: None)
    code = "import sys; print('recording ready', flush=True); sys.stdin.readline(); print('recording saved', flush=True)"
    monkeypatch.setattr("tools.keephz_ui.server.control_command", lambda *args: [sys.executable, "-u", "-c", code])
    dashboard = Dashboard(root=tmp_path)
    dashboard.connected = True
    try:
        dashboard.action({"action": "record"})
        wait_until(lambda: any("recording ready" in row["text"] for row in dashboard.snapshot()["logs"]))
        with pytest.raises(BusyError):
            dashboard.action({"action": "start"})
        dashboard.action({"action": "cancel"})
        wait_until(lambda: not dashboard.snapshot()["control"]["busy"])
        assert dashboard.snapshot()["control"]["exit_code"] == 0
        assert any("recording saved" in row["text"] for row in dashboard.snapshot()["logs"])
        with pytest.raises(ValueError, match="no active"):
            dashboard.action({"action": "cancel"})
    finally:
        dashboard.close()


def test_http_api_and_sse_adapter_with_fake_adb_without_socket(fake_adb_environment, monkeypatch, tmp_path):
    """Exercise real adb subprocess polling and HTTP parsing even in socket-denied sandboxes."""
    import io
    from types import SimpleNamespace
    from tools.keephz_ui.server import Handler

    env, _ = fake_adb_environment
    for name in ('PATH', 'UI_FAKE_ADB_ROOT', 'UI_FAKE_ADB_STATE'):
        monkeypatch.setenv(name, env[name])
    monkeypatch.delenv('ADB_SERIAL', raising=False)
    dashboard = Dashboard(root=tmp_path, interval=0.1)
    server = SimpleNamespace(dashboard=dashboard, authorities={'127.0.0.1:8120'})

    class Connection:
        def __init__(self, request):
            self.request = request
            self.output = bytearray()

        def makefile(self, *_):
            return io.BytesIO(self.request)

        def sendall(self, data):
            self.output.extend(data)
            if data.startswith(b'event: state'):
                dashboard.closed.set()  # End the SSE stream after its first real event.

    def exchange(path, method='GET', body=None, host='127.0.0.1:8120'):
        payload = json.dumps(body).encode() if body is not None else b''
        request = f'{method} {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n'.encode()
        if body is not None:
            request += f'Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n'.encode()
        connection = Connection(request + b'\r\n' + payload)
        Handler(connection, ('127.0.0.1', 1), server)
        headers, output = bytes(connection.output).split(b'\r\n\r\n', 1)
        return int(headers.split(b' ', 2)[1]), output

    try:
        wait_until(lambda: dashboard.snapshot()['connected'])
        code, payload = exchange('/api/status')
        state = json.loads(payload)
        assert code == 200 and state['sample']['hz'] == 120
        assert state['sample']['skin_c'] == 35.689
        assert state['sample']['capture_fps'] == 119.8
        assert state['sample']['power_w'] == pytest.approx(3.2283)
        assert state['thermal']['auto_stop'] is False
        assert exchange('/api/settings', 'POST', {'auto_stop': True})[0] == 200
        assert dashboard.snapshot()['thermal']['auto_stop'] is True
        assert exchange('/api/settings', 'POST', {'auto_stop': 'true'})[0] == 400
        assert json.loads(exchange('/api/device')[1])['model'] == 'ROD2-W09'
        assert json.loads(exchange('/api/session')[1])['active'] is True
        assert exchange('/api/status', host='rebinding.example')[0] == 403
        assert exchange('/api/action', 'POST', {'action': 'shell'})[0] == 400
        code, payload = exchange('/api/export', 'POST', {})
        assert code == 200 and (tmp_path / json.loads(payload)['path']).is_file()
        code, payload = exchange('/api/events')
        assert code == 200
        assert payload.startswith(b'event: state\ndata: ')
        assert json.loads(payload.split(b'data: ', 1)[1].strip())['connected'] is True
    finally:
        dashboard.close()


@pytest.mark.parametrize('package', ['com.example.game', 'com.EXAMPLE.Game_2', 'org.game123.app'])
def test_game_package_is_validated_and_balanced_is_default(package):
    assert validate_action({'action': 'start', 'game_package': package}) == ('start', 60, 10000000, package, 0.0)
    assert validate_action({'action': 'start', 'audio_mode': 'single', 'game_package': package}) == ('start', 60, 10000000, package, 0.0)


def test_all_device_audio_is_the_default_and_accepts_no_package():
    assert validate_action({'action': 'start'}) == ('start', 60, 10000000, None, 0.0)
    assert validate_action({'action': 'start', 'audio_mode': 'all'}) == ('start', 60, 10000000, None, 0.0)
    with pytest.raises(ValueError, match='All device audio'):
        validate_action({'action': 'start', 'audio_mode': 'all', 'game_package': 'com.example.game'})


@pytest.mark.parametrize('data', [
    {'audio_mode': 'single'},
    {'audio_mode': 'single', 'game_package': None},
    {'audio_mode': 'single', 'game_package': ''},
    {'audio_mode': 'single', 'game_package': 'game'},
    {'audio_mode': 'single', 'game_package': 'com.game;id'},
    {'audio_mode': 'other'},
    {'audio_mode': 1},
])
def test_single_app_audio_requires_a_valid_package_and_mode(data):
    with pytest.raises(ValueError):
        validate_action({'action': 'start', **data})


@pytest.mark.parametrize('package', [True, 123, [], 'game', '.com.game', 'com.game.',
    'com..game', 'com.2game', 'com.game;id', 'com.game$(id)', 'com.game`id`',
    'com.game\n', 'com.game other', 'com.game/Activity', 'com.' + 'x' * 252])
def test_game_package_rejects_shell_and_invalid_android_names(package):
    with pytest.raises(ValueError, match='package'):
        validate_action({'action': 'start', 'game_package': package})


@pytest.mark.parametrize('gain', [-24, -6.5, 0, 3.25, 24])
def test_audio_gain_is_bounded_and_finite(gain):
    assert validate_action({'action': 'start', 'audio_gain_db': gain})[-1] == float(gain)


@pytest.mark.parametrize('gain', [True, False, None, '3', -24.5, 24.5, float('nan'), float('inf')])
def test_audio_gain_rejects_invalid_values(gain):
    with pytest.raises(ValueError, match='gain'):
        validate_action({'action': 'start', 'audio_gain_db': gain})


def test_game_package_windows_command_and_linux_environment(tmp_path, monkeypatch):
    package = 'org.example.another_game'
    windows = control_command('preview', 60, 10000000, windows=True, game_package=package)
    assert windows[-4:] == ['-GamePackage', package, '-Restarts', '1']
    assert control_command('stop', 60, 10000000, windows=True, game_package=package)[-1] == '-Stop'
    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    code = "import os; print('selected game=' + os.environ['GAME_PACKAGE'])"
    monkeypatch.setattr('tools.keephz_ui.server.control_command', lambda *args: [sys.executable, '-c', code])
    dashboard = Dashboard(root=tmp_path)
    dashboard.connected = True
    try:
        dashboard.action({'action': 'start', 'game_package': package})
        wait_until(lambda: not dashboard.snapshot()['control']['busy'])
        assert dashboard.snapshot()['control']['exit_code'] == 0
        assert any('selected game=' + package in row['text'] for row in dashboard.snapshot()['logs'])
    finally:
        dashboard.close()


@pytest.mark.parametrize('soc,token,expected', [
    ('SM8635', 'OK', 'Same platform as the tested device: very likely to work'),
    ('sm8635', 'OK', 'Same platform as the tested device: very likely to work'),
    ('SM8650', 'OK', 'Different chip: may work, untested — please send a device report'),
    ('SM8635', 'MISSING', 'Not supported on this firmware'),
    ('SM8650', 'MISSING', 'Not supported on this firmware'),
    ('SM8635', 'UNKNOWN', 'Compatibility unknown: doctor could not read the firmware token'),
])
def test_compatibility_verdict_uses_soc_and_actual_firmware_token(soc, token, expected):
    rows = [{'label': 'Whitelist EncodeVirtualTest', 'verdict': token, 'detail': 'fixture'}]
    assert compatibility_verdict(soc, rows) == expected


def test_compatibility_missing_library_and_unfinished_doctor_are_honest():
    assert compatibility_verdict('SM8635', [{'label': 'libagp.so', 'verdict': 'MISSING'}]) == 'Not supported on this firmware'
    assert compatibility_verdict('SM8635', []) == 'Compatibility unknown: doctor could not read the firmware token'


@pytest.mark.parametrize('data', [None, [], {}, {'auto_stop': 1}, {'auto_stop': 'true'},
    {'auto_stop': None}, {'auto_stop': True, 'critical_skin_c': 100}])
def test_thermal_settings_accept_only_explicit_boolean_opt_in(tmp_path, monkeypatch, data):
    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    dashboard = Dashboard(root=tmp_path)
    try:
        assert dashboard.snapshot()['thermal']['auto_stop'] is False
        with pytest.raises(ValueError, match='boolean'):
            dashboard.settings(data)
        assert dashboard.snapshot()['thermal']['auto_stop'] is False
    finally:
        dashboard.close()


def test_dashboard_thermal_guard_stops_once_via_existing_action_and_logs_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    dashboard = Dashboard(root=tmp_path)
    actions = []
    monkeypatch.setattr(dashboard, 'action', actions.append)
    sample = dict(skin_c=46.1, thermal_status=3, thermal_label='Severe', engine_running=True)
    try:
        for stamp in [0, 8, 16, 24]:
            dashboard.check_thermal(dict(sample, thermal_monotonic_s=stamp))
        assert actions == []
        dashboard.settings({'auto_stop': True})
        for stamp in [30, 38, 46]:
            dashboard.check_thermal(dict(sample, thermal_monotonic_s=stamp))
        assert actions == []
        dashboard.check_thermal(dict(sample, thermal_monotonic_s=50))
        assert actions == [{'action': 'stop'}]
        dashboard.check_thermal(dict(sample, thermal_monotonic_s=58))
        assert actions == [{'action': 'stop'}]
        logs = [row['text'] for row in dashboard.snapshot()['logs']]
        assert any('Automatic thermal stop:' in text and '20 seconds' in text and 'Severe' in text for text in logs)
        dashboard.settings({'auto_stop': False})
        assert dashboard.snapshot()['thermal']['critical_seconds'] == 0
    finally:
        dashboard.close()


def test_dashboard_thermal_stop_retries_when_control_is_busy(tmp_path, monkeypatch):
    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    dashboard = Dashboard(root=tmp_path)
    attempts = []

    def action(data):
        attempts.append(data)
        if len(attempts) == 1:
            raise BusyError('finishing command')

    monkeypatch.setattr(dashboard, 'action', action)
    sample = dict(skin_c=46.1, thermal_status=3, engine_running=True)
    try:
        dashboard.settings({'auto_stop': True})
        for stamp in [0, 8, 16, 24]:
            dashboard.check_thermal(dict(sample, thermal_monotonic_s=stamp))
        assert len(attempts) == 1 and not dashboard.thermal_guard.stopped
        dashboard.check_thermal(dict(sample, thermal_monotonic_s=32))
        assert attempts == [{'action': 'stop'}, {'action': 'stop'}]
        assert dashboard.thermal_guard.stopped
    finally:
        dashboard.close()


@pytest.mark.parametrize('fake_state,connection_state', [
    ('disconnected', 'no_device'), ('unauthorized', 'unauthorized'),
    ('offline', 'offline'), ('multiple', 'multiple'),
])
def test_connection_guidance_state_recovers_with_fake_adb(fake_adb_environment, monkeypatch, tmp_path,
                                                         fake_state, connection_state):
    env, state_file = fake_adb_environment
    state_file.write_text(fake_state)
    for name in ('PATH', 'UI_FAKE_ADB_ROOT', 'UI_FAKE_ADB_STATE'):
        monkeypatch.setenv(name, env[name])
    monkeypatch.delenv('ADB_SERIAL', raising=False)
    dashboard = Dashboard(root=tmp_path, interval=0.05)
    try:
        state = wait_until(lambda: (state if (state := dashboard.snapshot())['connection_state'] == connection_state
                                    and state['sample'] is not None else None))
        assert not state['connected']
        assert state['sample']['engine_running'] is None
        assert state['thermal']['critical_seconds'] == 0
        state_file.write_text('connected')
        wait_until(lambda: dashboard.snapshot()['connected'])
        assert dashboard.snapshot()['connection_state'] == 'connected'
        assert dashboard.snapshot()['sample']['cpu_c'] == 54.8
    finally:
        dashboard.close()


def test_disconnected_dashboard_keeps_the_cached_device_for_last_seen(fake_adb_environment, monkeypatch, tmp_path):
    env, state_file = fake_adb_environment
    for name in ('PATH', 'UI_FAKE_ADB_ROOT', 'UI_FAKE_ADB_STATE'):
        monkeypatch.setenv(name, env[name])
    monkeypatch.delenv('ADB_SERIAL', raising=False)
    dashboard = Dashboard(root=tmp_path, interval=0.05)
    try:
        wait_until(lambda: dashboard.snapshot()['connected'])
        assert dashboard.snapshot()['device'] == {'model': 'ROD2-W09', 'magicos': 'MagicOS_10.0.0', 'soc': 'SM8635'}
        assert isinstance(dashboard.snapshot()['device_last_seen'], float)
        state_file.write_text('disconnected')
        disconnected = wait_until(lambda: (s if not (s := dashboard.snapshot())['connected'] else None))
        # The model stays cached so the page can show where it was last seen.
        assert disconnected['device']['model'] == 'ROD2-W09'
        assert isinstance(disconnected['device_last_seen'], float)
        assert disconnected['connection_state'] == 'no_device'
    finally:
        dashboard.close()


@pytest.mark.parametrize('recording', [False, True])
def test_critical_temperature_runs_stop_and_finishes_recording_first(tmp_path, monkeypatch, recording):
    """Exercise the real action worker, cancellation and stop subprocess path."""
    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)

    def command(action, *args):
        if action == 'record':
            code = "import sys; print('recording ready', flush=True); sys.stdin.readline(); print('recording saved', flush=True)"
        else:
            assert action == 'stop'
            code = "print('engine stop invoked', flush=True)"
        return [sys.executable, '-u', '-c', code]

    monkeypatch.setattr('tools.keephz_ui.server.control_command', command)
    dashboard = Dashboard(root=tmp_path)
    dashboard.connected = True
    try:
        if recording:
            dashboard.action({'action': 'record'})
            wait_until(lambda: any('recording ready' in row['text'] for row in dashboard.snapshot()['logs']))
        dashboard.settings({'auto_stop': True})
        for stamp in [0, 8, 16, 24]:
            dashboard.check_thermal(dict(thermal_monotonic_s=stamp, skin_c=46.1, thermal_status=3,
                                         thermal_label='Severe', engine_running=True))
        wait_until(lambda: dashboard.snapshot()['control']['action'] == 'stop'
                   and not dashboard.snapshot()['control']['busy'])
        snapshot = dashboard.snapshot()
        assert snapshot['control']['exit_code'] == 0
        output = [row['text'] for row in snapshot['logs']]
        assert output.count('engine stop invoked') == 1
        assert any('Automatic thermal stop:' in row for row in output)
        if recording:
            assert output.index('recording saved') < output.index('engine stop invoked')
    finally:
        dashboard.close()


def test_open_folder_uses_only_the_configured_recordings_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    dashboard = Dashboard(root=tmp_path)
    opened = []
    monkeypatch.setattr('tools.keephz_ui.server.shutil.which', lambda name: '/usr/bin/xdg-open')
    monkeypatch.setattr('tools.keephz_ui.server.subprocess.Popen',
                        lambda command, **options: opened.append((command, options)))
    try:
        result = dashboard.open_folder()
        expected = (tmp_path / 'recordings').resolve()
        assert result == {'path': str(expected)}
        assert expected.is_dir()
        assert opened[0][0] == ['/usr/bin/xdg-open', str(expected)]
        assert 'start_new_session' in opened[0][1]
    finally:
        dashboard.close()


def test_open_folder_rejects_client_paths_and_cross_origin_requests(tmp_path, monkeypatch):
    import io
    from types import SimpleNamespace
    from tools.keephz_ui.server import Handler

    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    dashboard = Dashboard(root=tmp_path)
    opened = []
    monkeypatch.setattr('tools.keephz_ui.server.shutil.which', lambda name: '/usr/bin/xdg-open')
    monkeypatch.setattr('tools.keephz_ui.server.subprocess.Popen',
                        lambda command, **options: opened.append(command))
    server = SimpleNamespace(dashboard=dashboard, authorities={'127.0.0.1:8120'})

    class Connection:
        def __init__(self, request):
            self.request = request
            self.output = bytearray()
        def makefile(self, *_):
            return io.BytesIO(self.request)
        def sendall(self, data):
            self.output.extend(data)

    def exchange(path, method='GET', body=None, host='127.0.0.1:8120', headers=''):
        payload = json.dumps(body).encode() if body is not None else b''
        request = f'{method} {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n'.encode()
        if body is not None:
            request += f'Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n'.encode()
        connection = Connection(request + headers.encode() + b'\r\n' + payload)
        Handler(connection, ('127.0.0.1', 1), server)
        head, output = bytes(connection.output).split(b'\r\n\r\n', 1)
        return int(head.split(b' ', 2)[1]), output

    try:
        assert exchange('/api/open-folder', 'POST', {})[0] == 200
        assert opened == [['/usr/bin/xdg-open', str((tmp_path / 'recordings').resolve())]]
        assert exchange('/api/open-folder', 'POST', {'path': '/etc'})[0] == 400
        assert exchange('/api/open-folder', 'POST', {}, host='evil.example')[0] == 403
        assert exchange('/api/open-folder', 'POST', {}, headers='Origin: https://evil.example\r\n')[0] == 403
        assert exchange('/api/open-folder', 'POST', {}, headers='Sec-Fetch-Site: cross-site\r\n')[0] == 403
        # A query string cannot select a client path; traversal paths are not the endpoint.
        assert exchange('/api/open-folder?path=/etc', 'POST', {})[0] == 200
        assert exchange('/api/open-folder/../etc', 'POST', {})[0] == 404
        assert exchange('/api/open-folder', 'GET')[0] == 404
        assert len(opened) == 2
    finally:
        dashboard.close()


def test_recording_status_shows_rec_badge_data_and_last_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    code = ("import pathlib, sys, time; p = pathlib.Path('recordings/keephz_test.mp4'); "
            "p.parent.mkdir(exist_ok=True); p.write_bytes(b'video'); "
            "print('recording ready', flush=True); sys.stdin.readline(); print('recording saved', flush=True)")
    monkeypatch.setattr('tools.keephz_ui.server.control_command', lambda *args: [sys.executable, '-u', '-c', code])
    dashboard = Dashboard(root=tmp_path)
    dashboard.connected = True
    try:
        assert dashboard.snapshot()['recordings_dir'] == str((tmp_path / 'recordings').resolve())
        dashboard.action({'action': 'record'})
        state = wait_until(lambda: (s if (s := dashboard.snapshot())['recording']['file'] else None))
        assert state['recording']['active'] is True
        assert state['recording']['file'] == 'keephz_test.mp4'
        assert state['recording']['size_bytes'] == 5
        assert state['recording']['elapsed_s'] is not None
        dashboard.action({'action': 'cancel'})
        state = wait_until(lambda: (s if not (s := dashboard.snapshot())['control']['busy'] else None))
        assert state['recording']['active'] is False
        assert state['recording']['last_saved']['name'] == 'keephz_test.mp4'
        assert state['recording']['last_saved']['size_bytes'] == 5
    finally:
        dashboard.close()


def test_apps_endpoint_lists_foreground_and_device_apps(tmp_path, monkeypatch):
    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    dashboard = Dashboard(root=tmp_path)
    dashboard.sample = dict(foreground='com.example.foreground')
    monkeypatch.setattr(dashboard.adb, 'list_apps', lambda: ['com.example.recent', 'com.example.running'])
    try:
        result = dashboard.apps()
        assert result['foreground'] == 'com.example.foreground'
        assert [entry['package'] for entry in result['apps']] == ['com.example.foreground', 'com.example.recent', 'com.example.running']
    finally:
        dashboard.close()


def test_dashboard_commands_pass_all_device_audio_and_gain(tmp_path, monkeypatch):
    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    monkeypatch.setattr('tools.keephz_ui.server.control_command', lambda *args: [sys.executable, '-c', 'pass'])
    seen = []
    original = Dashboard.run_action
    def capture(self, action, fps, bitrate, package=None, gain=0.0):
        seen.append((action, fps, bitrate, package, gain))
        return original(self, action, fps, bitrate, package, gain)
    monkeypatch.setattr(Dashboard, 'run_action', capture)
    dashboard = Dashboard(root=tmp_path)
    dashboard.connected = True
    try:
        dashboard.action({'action': 'start', 'fps': 60, 'bitrate': 10000000})
        wait_until(lambda: not dashboard.snapshot()['control']['busy'])
        assert seen[0] == ('start', 60, 10000000, None, 0.0)
        dashboard.action({'action': 'start', 'fps': 120, 'bitrate': 30000000, 'audio_mode': 'single',
                          'game_package': 'com.example.game', 'audio_gain_db': 4.5})
        wait_until(lambda: not dashboard.snapshot()['control']['busy'])
        assert seen[1] == ('start', 120, 30000000, 'com.example.game', 4.5)
    finally:
        dashboard.close()


def test_screen_preview_reads_jpeg_frames_without_touching_the_device(tmp_path, monkeypatch):
    import os as _os
    from tools.keephz_ui.server import ScreenPreview
    if _os.name == 'nt':
        pytest.skip('executable helper script is POSIX-only')
    helper = tmp_path / 'fake-ffmpeg'
    helper.write_text(
        '#!/usr/bin/env python3\n'
        'import sys, time\n'
        'out = sys.stdout.buffer\n'
        'out.write(b"\\xff\\xd8first-jpeg\\xff\\xd9"); out.flush()\n'
        'time.sleep(0.1)\n'
        'out.write(b"\\xff\\xd8second-jpeg\\xff\\xd9"); out.flush()\n'
        'time.sleep(30)\n')
    helper.chmod(0o755)
    monkeypatch.setattr('tools.keephz_ui.server.ffmpeg_binary', lambda name: str(helper))
    preview = ScreenPreview()
    try:
        started = preview.start()
        assert started['active'] is True
        wait_until(lambda: preview.frame_bytes() is not None)
        assert preview.frame_bytes() == b'\xff\xd8second-jpeg\xff\xd9' or preview.frame_bytes() == b'\xff\xd8first-jpeg\xff\xd9'
        status = preview.status()
        assert status['has_frame'] is True
        stopped = preview.stop()
        assert stopped['active'] is False
        assert preview.frame_bytes() is None
    finally:
        preview.stop()


def test_screen_preview_requires_ffmpeg(tmp_path, monkeypatch):
    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    monkeypatch.setattr('tools.keephz_ui.server.ffmpeg_binary', lambda name: None)
    dashboard = Dashboard(root=tmp_path)
    dashboard.connected = True
    try:
        with pytest.raises(ValueError, match='FFmpeg is missing'):
            dashboard.screen_control({'active': True})
        with pytest.raises(ValueError, match='boolean'):
            dashboard.screen_control({'active': 1})
        with pytest.raises(ValueError, match='boolean'):
            dashboard.screen_control({})
        assert dashboard.snapshot()['tools'] == {'ffmpeg': False, 'ffplay': False}
    finally:
        dashboard.close()


def test_screen_endpoint_rejects_bad_bodies_and_missing_frame(tmp_path, monkeypatch):
    import io
    from types import SimpleNamespace
    from tools.keephz_ui.server import Handler

    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    dashboard = Dashboard(root=tmp_path)
    server = SimpleNamespace(dashboard=dashboard, authorities={'127.0.0.1:8120'})

    class Connection:
        def __init__(self, request):
            self.request = request
            self.output = bytearray()
        def makefile(self, *_):
            return io.BytesIO(self.request)
        def sendall(self, data):
            self.output.extend(data)

    def exchange(path, method='GET', body=None):
        payload = json.dumps(body).encode() if body is not None else b''
        request = f'{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:8120\r\nConnection: close\r\n'.encode()
        if body is not None:
            request += f'Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n'.encode()
        connection = Connection(request + b'\r\n' + payload)
        Handler(connection, ('127.0.0.1', 1), server)
        head, output = bytes(connection.output).split(b'\r\n\r\n', 1)
        return int(head.split(b' ', 2)[1]), output

    try:
        assert exchange('/api/screen/frame')[0] == 404
        assert exchange('/api/screen', 'POST', {'active': 'yes'})[0] == 400
        assert exchange('/api/screen', 'POST', {'active': True, 'path': '/etc'})[0] == 400
        assert exchange('/api/screen', 'POST', {'active': False})[0] == 200
    finally:
        dashboard.close()


def test_failed_preview_shows_actionable_ffmpeg_error(tmp_path, monkeypatch):
    monkeypatch.setattr(Dashboard, 'poll', lambda self: None)
    monkeypatch.setattr('tools.keephz_ui.server.ffmpeg_binary', lambda name: None)
    monkeypatch.setattr('tools.keephz_ui.server.control_command',
                        lambda *args: [sys.executable, '-u', '-c', 'import sys; print("bash: ffplay: command not found", flush=True); sys.exit(127)'])
    dashboard = Dashboard(root=tmp_path)
    dashboard.connected = True
    try:
        dashboard.action({'action': 'preview'})
        state = wait_until(lambda: (s if not (s := dashboard.snapshot())['control']['busy'] else None))
        control = state['control']
        assert control['exit_code'] == 127
        assert control['error'] == 'preview failed (exit 127).'
        assert 'FFmpeg is missing' in control['hint']
        assert 'runtime/ffmpeg' in control['hint']
        assert state['tools'] == {'ffmpeg': False, 'ffplay': False}
    finally:
        dashboard.close()
