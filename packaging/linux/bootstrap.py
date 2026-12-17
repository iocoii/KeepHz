#!/usr/bin/env python3
"""Prepare a local runtime, then replace this process with the dashboard."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / 'runtime'


def install_adb():
    entry = json.loads((ROOT / 'packaging/runtime-manifest.json').read_text())['linux']['adb']
    expected = entry.get('sha256') or ''
    if not re.fullmatch(r'[0-9a-f]{64}', expected):
        raise RuntimeError('This release has no verified Android tools checksum. Download a completed release, or install adb from your Software app. Maintainers: run packaging/update-runtime-manifest.py and review the manifest.')
    target = RUNTIME / 'adb'
    marker = target / '.verified-sha256'
    if marker.is_file() and marker.read_text().strip() == expected and (target / 'platform-tools/adb').is_file():
        return target / 'platform-tools'
    if platform.machine().lower() not in ('x86_64', 'amd64'):
        raise RuntimeError('The downloadable Android tools need an x86-64 Linux PC. Install adb for your architecture using your Software app, then start KeepHz again.')
    print(f'Downloading {entry["name"]} (about {entry["approx_mb"]} MB)...', flush=True)
    print('Android tools terms: ' + entry['license'], flush=True)
    RUNTIME.mkdir(exist_ok=True)
    archive = RUNTIME / 'android-tools.zip.part'
    stage = RUNTIME / 'adb-installing'
    try:
        digest = hashlib.sha256()
        with urllib.request.urlopen(entry['url'], timeout=60) as response, archive.open('wb') as output:
            if not response.url.startswith('https://'):
                raise RuntimeError('Refusing a non-HTTPS download redirect.')
            size = int(response.headers.get('Content-Length', 0))
            total = 0
            while block := response.read(1024 * 1024):
                output.write(block)
                digest.update(block)
                total += len(block)
                print(f'  {total // (1024 * 1024)} MB' + (f' / {size // (1024 * 1024)} MB' if size else ''), flush=True)
        if digest.hexdigest() != expected:
            raise RuntimeError('Android tools failed the integrity check. Nothing was installed. Try again or download a fresh KeepHz release.')
        shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir()
        with zipfile.ZipFile(archive) as zipped:
            for item in zipped.infolist():
                destination = (stage / item.filename).resolve()
                if not destination.is_relative_to(stage.resolve()):
                    raise RuntimeError('Unsafe path in Android tools archive.')
            zipped.extractall(stage)
        adb = stage / 'platform-tools/adb'
        if not adb.is_file():
            raise RuntimeError('Android tools archive does not contain adb.')
        adb.chmod(0o755)
        (stage / '.verified-sha256').write_text(expected + '\n')
        shutil.rmtree(target, ignore_errors=True)
        stage.rename(target)
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(stage, ignore_errors=True)
    return target / 'platform-tools'


def install_ffmpeg():
    entry = json.loads((ROOT / 'packaging/runtime-manifest.json').read_text())['linux']['ffmpeg']
    expected = entry.get('sha256') or ''
    if not re.fullmatch(r'[0-9a-f]{64}', expected):
        raise RuntimeError('This release has no verified FFmpeg checksum. Download a completed release, or install FFmpeg with your Software app. Maintainers: run packaging/update-runtime-manifest.py and review the manifest.')
    target = RUNTIME / 'ffmpeg'
    marker = target / '.verified-sha256'
    if marker.is_file() and marker.read_text().strip() == expected and all((target / 'bin' / name).is_file() for name in ('ffmpeg', 'ffplay', 'ffprobe')):
        return target / 'bin'
    if platform.machine().lower() not in ('x86_64', 'amd64'):
        raise RuntimeError('The downloadable FFmpeg needs an x86-64 Linux PC. Install FFmpeg with your Software app, then start KeepHz again.')
    print(f'Downloading {entry["name"]} (about {entry["approx_mb"]} MB)...', flush=True)
    print('FFmpeg license: ' + entry['license'], flush=True)
    RUNTIME.mkdir(exist_ok=True)
    archive = RUNTIME / 'ffmpeg.tar.xz.part'
    stage = RUNTIME / 'ffmpeg-installing'
    try:
        digest = hashlib.sha256()
        with urllib.request.urlopen(entry['url'], timeout=120) as response, archive.open('wb') as output:
            if not response.url.startswith('https://'):
                raise RuntimeError('Refusing a non-HTTPS download redirect.')
            size = int(response.headers.get('Content-Length', 0))
            total = 0
            while block := response.read(1024 * 1024):
                output.write(block)
                digest.update(block)
                total += len(block)
                print(f'  {total // (1024 * 1024)} MB' + (f' / {size // (1024 * 1024)} MB' if size else ''), flush=True)
        if digest.hexdigest() != expected:
            raise RuntimeError('FFmpeg failed the integrity check. Nothing was installed. Try again or download a fresh KeepHz release.')
        shutil.rmtree(stage, ignore_errors=True)
        (stage / 'bin').mkdir(parents=True)
        wanted = {'ffmpeg': 'bin/ffmpeg', 'ffplay': 'bin/ffplay', 'ffprobe': 'bin/ffprobe'}
        with tarfile.open(archive) as tar:
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                name = member.name
                parts = name.split('/')
                if len(parts) >= 2 and parts[-2] == 'bin' and parts[-1] in wanted:
                    destination = stage / wanted[parts[-1]]
                elif parts[-1] == 'LICENSE.txt':
                    destination = stage / 'LICENSE.txt'
                else:
                    continue
                with tar.extractfile(member) as source, destination.open('wb') as output:
                    shutil.copyfileobj(source, output)
                if destination.parent == stage / 'bin':
                    destination.chmod(0o755)
        if not all((stage / 'bin' / name).is_file() for name in ('ffmpeg', 'ffplay', 'ffprobe')):
            raise RuntimeError('Downloaded FFmpeg archive is incomplete. Try again or download a fresh KeepHz release.')
        (stage / '.verified-sha256').write_text(expected + '\n')
        shutil.rmtree(target, ignore_errors=True)
        stage.rename(target)
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(stage, ignore_errors=True)
    return target / 'bin'


def main():
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument('--repair', action='store_true')
    args, dashboard_args = parser.parse_known_args()
    if not (ROOT / 'tools/keephz.jar').is_file():
        raise RuntimeError('The capture engine is missing. Download and extract a KeepHz release from GitHub (not Source code), or build it with scripts/build.sh if you are a developer.')
    reference = (ROOT / 'tools/keephz.jar.sha256').read_text().split()[0]
    if hashlib.sha256((ROOT / 'tools/keephz.jar').read_bytes()).hexdigest() != reference:
        raise RuntimeError('The capture engine failed its integrity check. Extract a fresh KeepHz release.')
    if args.repair:
        if RUNTIME.is_symlink():
            raise RuntimeError('runtime is a symbolic link. Remove the link manually before repairing.')
        if RUNTIME.exists():
            shutil.rmtree(RUNTIME)
        print('Local runtime cleared. Preparing a fresh copy...', flush=True)
    # Prefer a system-managed adb; otherwise use the integrity-checked local copy.
    if not shutil.which('adb'):
        directory = install_adb()
        os.environ['PATH'] = str(directory) + os.pathsep + os.environ.get('PATH', '')
    if not shutil.which('ffmpeg') or not shutil.which('ffplay'):
        directory = install_ffmpeg()
        os.environ['PATH'] = str(directory) + os.pathsep + os.environ.get('PATH', '')
    try:
        devices = subprocess.run(['adb', 'devices'], capture_output=True, text=True, timeout=8)
        if 'no permissions' in devices.stdout + devices.stderr:
            print('USB access is blocked by Linux permissions. On Ubuntu/Debian, ask your administrator to install android-sdk-platform-tools-common, then unplug/reconnect the cable and sign out/in if needed. Other distributions: install their Android udev rules package. See docs/START_HERE.md.', flush=True)
    except (subprocess.TimeoutExpired, OSError):
        print('Android tools did not respond yet. The dashboard will retry; check the USB cable and debugging prompt.', flush=True)
    print('Starting the KeepHz dashboard; your browser opens it. Keep this window open.\n'
          'Use Stop engine in the dashboard before pressing Ctrl+C here.', flush=True)
    os.chdir(ROOT)
    os.execv(sys.executable, [sys.executable, '-m', 'tools.keephz_ui', *dashboard_args])


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, zipfile.BadZipFile) as error:
        print(f'KeepHz: {error}', file=sys.stderr)
        sys.exit(1)
