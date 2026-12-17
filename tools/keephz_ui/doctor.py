"""Windows read-only doctor adapter, rendered by the shared device report."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.device_report import render_report
from tools.keephz_ui.monitor import Adb, AdbError


def main():
    adb = Adb()
    try:
        adb.select()
        with tempfile.TemporaryDirectory() as directory:
            probes = Path(directory)

            def probe(name, *args):
                try:
                    value = adb.run(*args)
                except AdbError:
                    return ''
                (probes / name).write_text(value, encoding='utf-8')
                (probes / (name + '.ok')).touch()
                return value

            for prop in ('ro.product.brand', 'ro.product.model', 'ro.product.device', 'ro.build.version.magic',
                         'ro.build.version.release', 'ro.build.display.id', 'ro.soc.model', 'ro.board.platform'):
                probe(prop, 'shell', 'getprop', prop)
            for name, command in [('wm_size', 'wm size'), ('wm_density', 'wm density'), ('display', 'dumpsys display'),
                                  ('services', 'service list')]:
                probe(name, 'shell', command)
            libraries = []
            for location in ('/system/lib64', '/vendor/lib64', '/system_ext/lib64', '/product/lib64'):
                paths = probe('lib_' + location.replace('/', '_'), 'shell', f'if [ -d {location} ]; then find {location} -name libagp.so; fi')
                for path in sorted(set(paths.splitlines())):
                    if not re.fullmatch(r'/(system|vendor|system_ext|product)/lib64/([a-zA-Z0-9_.-]+/)*libagp\.so', path):
                        continue
                    status = 'UNKNOWN'
                    try:
                        command = ['adb', '-s', adb.serial, 'exec-out', 'cat', path]
                        result = subprocess.run(command, capture_output=True, timeout=10)
                        if result.returncode == 0 and result.stdout:
                            status = 'OK' if b'EncodeVirtualTest' in result.stdout else 'MISSING'
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                    libraries.append(f'{path}\t{status}\n')
            (probes / 'libraries').write_text(''.join(libraries), encoding='utf-8')
            report, filename = render_report(probes)
            destination = Path(__file__).resolve().parents[2] / 'results/devices'
            destination.mkdir(parents=True, exist_ok=True)
            (destination / filename).write_text(report, encoding='utf-8')
            print(report)
            print(f'Report saved: results/devices/{filename}')
    except AdbError as exc:
        print(f'[-] doctor: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
