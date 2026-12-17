import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def offline_repo(tmp_path):
    repo = tmp_path / "repo"
    for name in ("scripts/doctor.sh", "scripts/keephz.sh", "scripts/benchmark-frames.sh", "tools/display_modes.py", "tools/frame_ids.py", "tools/evidence_table.py",
                 "tools/device_report.py"):
        destination = repo / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, destination)
    (repo / "config").mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    adb = bin_dir / "adb"
    adb.write_text('''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys
args = sys.argv[1:]
with open(os.environ["MOCK_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if args[:2] != ["-s", "TEST_SERIAL_PRIVATE"]:
    sys.exit(77)
args = args[2:]
if args == ["get-state"]:
    if os.environ.get("MOCK_NO_DEVICE"):
        sys.exit(1)
    print("device")
elif args[:2] == ["shell", "getprop"]:
    props = {"ro.product.brand": "HONOR", "ro.product.model": "HONOR 200/Pro",
             "ro.product.device": "ELP", "ro.build.version.magic": "10.0",
             "ro.build.version.release": "16", "ro.build.display.id": "10.0.0.123(C431)",
             "ro.soc.model": "SM8635", "ro.board.platform": "pineapple"}
    print(props[args[2]])
elif args == ["shell", "wm", "size"]:
    if os.environ.get("MOCK_WM_FAIL"):
        sys.exit(1)
    print(os.environ.get("MOCK_WM", "Physical size: 1224x2700"))
elif args == ["shell", "wm", "density"]:
    print("Physical density: 480")
elif args == ["shell", "dumpsys", "display"]:
    print(Path(os.environ["MOCK_DISPLAY"]).read_text())
    print('uniqueId="virtual:TEST_SERIAL_PRIVATE,192.0.2.5:5555"')
elif args == ["shell", "service", "list"]:
    if os.environ.get("MOCK_DENIED"):
        sys.exit(1)
    print("42 AGPService: [com.hihonor.agp]")
elif len(args) == 2 and args[0] == "shell" and args[1].startswith("if [ -d /"):
    if not os.environ.get("MOCK_NO_LIB") and "-d /vendor/lib64 " in args[1]:
        print("/vendor/lib64/libagp.so")
elif args == ["exec-out", "cat", "/vendor/lib64/libagp.so"]:
    if os.environ.get("MOCK_DENIED"):
        sys.exit(1)
    sys.stdout.buffer.write(b"ELF\\x00" + (b"EncodeVirtualTest" if not os.environ.get("MOCK_NO_TOKEN") else b"other"))
else:
    print("Unexpected adb command", file=sys.stderr)
    sys.exit(78)
''')
    adb.chmod(0o755)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    env = {key: value for key, value in os.environ.items() if key not in
           {"WIDTH", "HEIGHT", "ADB_SERIAL", "TRANSPORT", "WIFI_HOST", "BITRATE"}}
    env.update(PATH=f"{bin_dir}:{env['PATH']}", ADB_SERIAL="TEST_SERIAL_PRIVATE",
               MOCK_LOG=str(tmp_path / "adb.jsonl"), TMPDIR=str(scratch),
               MOCK_DISPLAY=str(ROOT / "tests/python/fixtures/phone_dumpsys_display.txt"))
    return repo, env, scratch


def run_doctor(repo, env, routed=False):
    command = [str(repo / "scripts/keephz.sh"), "doctor"] if routed else [str(repo / "scripts/doctor.sh")]
    return subprocess.run(command, env=env, capture_output=True, text=True)


@pytest.mark.parametrize("routed", [False, True])
def test_doctor_read_only_report_and_cleanup(offline_repo, routed):
    repo, env, scratch = offline_repo
    result = run_doctor(repo, env, routed)
    assert result.returncode == 0, result.stderr
    report_path = repo / "results/devices/HONOR_200_Pro_10_0_0_123_C431.md"
    report = report_path.read_text()
    assert result.stdout.startswith(report)
    assert "TEST_SERIAL_PRIVATE" not in report
    assert "192.0.2.5" not in report
    assert "| Whitelist EncodeVirtualTest | OK | /vendor/lib64/libagp.so |" in report
    assert "id 3: 1224x2700 @ 120 Hz" in report
    assert "10.0.0.123(C431)" in report
    assert not list(scratch.iterdir())
    calls = [json.loads(line) for line in Path(env["MOCK_LOG"]).read_text().splitlines()]
    assert all(call[:2] == ["-s", "TEST_SERIAL_PRIVATE"] for call in calls)
    assert len(calls) == 18  # state + 8 props + wm x2 + display/services + find x4 + cat


@pytest.mark.parametrize(("flag", "expected"), [
    ("MOCK_DENIED", "| Whitelist EncodeVirtualTest | UNKNOWN |"),
    ("MOCK_NO_TOKEN", "| Whitelist EncodeVirtualTest | MISSING |"),
    ("MOCK_NO_LIB", "| libagp.so | MISSING |"),
])
def test_doctor_missing_or_unreadable(offline_repo, flag, expected):
    repo, env, scratch = offline_repo
    env[flag] = "1"
    result = run_doctor(repo, env)
    assert result.returncode == 0, result.stderr
    assert expected in result.stdout
    if flag == "MOCK_DENIED":
        assert "| AGPService | UNKNOWN |" in result.stdout
    assert not list(scratch.iterdir())


@pytest.mark.parametrize("routed", [False, True])
def test_doctor_no_device(offline_repo, routed):
    repo, env, scratch = offline_repo
    env["MOCK_NO_DEVICE"] = "1"
    result = run_doctor(repo, env, routed)
    assert result.returncode != 0
    assert "no authorized ADB device selected" in result.stderr
    assert not (repo / "results").exists()
    assert not list(scratch.iterdir())


@pytest.mark.parametrize(("profile", "overrides", "expected", "probed"), [
    ("", {}, "1920x864", True),
    ("", {"MOCK_WM": "Physical size: 2560x1600"}, "1920x1200", True),
    ("", {"MOCK_WM_FAIL": "1"}, "1920x1200", True),
    ("WIDTH=1280\nHEIGHT=800\n", {}, "1280x800", False),
    ("WIDTH=1280\nHEIGHT=800\n", {"WIDTH": "960", "HEIGHT": "544"}, "960x544", False),
    ("", {"WIDTH": "1280"}, "1280x1200", False),
])
def test_launcher_resolution_precedence(offline_repo, profile, overrides, expected, probed):
    repo, env, _ = offline_repo
    (repo / "config/wireless.conf").write_text(profile)
    env.update(overrides)
    script = repo / "scripts/keephz.sh"
    # Exercise actual setup and resolution functions, without starting capture.
    script.write_text(script.read_text().split("# Main routing")[0] +
                      '\ncheck_device\nresolve_capture_size\nprintf "%sx%s\\n" "$WIDTH" "$HEIGHT"\n')
    result = subprocess.run([str(script)], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == expected
    calls = [json.loads(line)[2:] for line in Path(env["MOCK_LOG"]).read_text().splitlines()]
    assert (["shell", "wm", "size"] in calls) == probed


def test_config_does_not_access_device(offline_repo):
    repo, env, _ = offline_repo
    result = subprocess.run([str(repo / "scripts/keephz.sh"), "config"],
                            env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "read wm size at capture start" in result.stdout
    assert not Path(env["MOCK_LOG"]).exists()


@pytest.mark.parametrize(("package", "package_info", "expected_uid"), [
    ("", "", "-1"),  # no package: every app's playback is captured
    ("com.example.game", "package:com.example.game uid:10234", "10234"),
    ("com.example.game", "", "-1"),  # unknown UID: all playback, never a guessed UID
])
def test_start_audio_uid_is_all_device_by_default_and_falls_back_to_minus_one(
        tmp_path, package, package_info, expected_uid):
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy2(ROOT / "scripts/keephz.sh", repo / "scripts/keephz.sh")
    (repo / "config").mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    adb = bin_dir / "adb"
    adb.write_text('''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["MOCK_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if args == ["get-state"]:
    print("device")
elif args[:3] == ["shell", "getprop", "ro.product.model"]:
    print("ROD2-W09")
elif len(args) >= 2 and args[0] == "shell" and "cmd package list packages -U" in args[1]:
    print(os.environ.get("MOCK_PACKAGE_INFO", ""))
elif len(args) >= 2 and args[0] == "shell" and "dumpsys SurfaceFlinger" in args[1]:
    print("activeFrameRateMode={fps=120.0 Hz}")
''')
    adb.chmod(0o755)
    sleep = bin_dir / "sleep"
    sleep.write_text("#!/bin/sh\nexit 0\n")
    sleep.chmod(0o755)
    env = {key: value for key, value in os.environ.items() if key not in
           {"WIDTH", "HEIGHT", "ADB_SERIAL", "TRANSPORT", "WIFI_HOST", "BITRATE", "FPS",
            "GAME_PACKAGE", "DETACH", "MODE", "BYPASS", "VD_REFRESH", "JAR_PATH",
            "AUDIO_COMP_US", "AUDIO_GAIN_DB", "ADB", "MOCK_PACKAGE_INFO"}}
    env.update(PATH=f"{bin_dir}:{env['PATH']}", WIDTH="1920", HEIGHT="1200",
               MOCK_LOG=str(tmp_path / "adb.jsonl"), TMPDIR=str(tmp_path / "scratch"))
    (tmp_path / "scratch").mkdir()
    if package:
        env["GAME_PACKAGE"] = package
    if package_info:
        env["MOCK_PACKAGE_INFO"] = package_info
    result = subprocess.run(["bash", str(repo / "scripts/keephz.sh"), "start", "60", "10000000"],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    calls = [json.loads(line) for line in Path(env["MOCK_LOG"]).read_text().splitlines()]
    launch = next(call[1] for call in calls
                  if len(call) > 1 and call[0] == "shell" and "app_process" in call[1]
                  and "com.honor.bypass.KeepHz" in call[1])
    arguments = launch.split("com.honor.bypass.KeepHz ", 1)[1].split()
    # videoPort width height fps bitrate obsPort uid audioCompUs gain
    assert arguments[5:8] == ["12347", expected_uid, "0"]
