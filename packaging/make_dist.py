#!/usr/bin/env python3
"""Archive only explicitly selected runtime files, preserving executable bits."""
import hashlib
import io
from pathlib import Path
import sys
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    version = sys.argv[1]
    output = ROOT / 'dist/release'
    common = [
        'LICENSE', 'THIRD_PARTY_NOTICES.md',
        'docs/START_HERE.md', 'docs/START_HERE.it.md', 'docs/BUILD.md',
        'packaging/runtime-manifest.json',
        'tools/keephz.jar', 'tools/keephz.jar.sha256',
        'tools/display_modes.py', 'tools/device_report.py', 'tools/keephz_relay.py',
    ]
    common += [str(path.relative_to(ROOT)) for path in sorted((ROOT / 'tools/keephz_ui').iterdir())
               if path.is_file() and path.suffix in ('.py', '.js', '.css', '.html')]
    selections = {
        'windows': common + ['KeepHz.cmd', 'packaging/windows/bootstrap.ps1', 'scripts/keephz.ps1'],
        'linux': common + ['Start-KeepHz.sh', 'packaging/linux/bootstrap.py',
                           'scripts/keephz.sh', 'scripts/doctor.sh', 'scripts/restore.sh'],
    }
    archives = []
    for platform, files in selections.items():
        prefix = f'KeepHz-{version}-{platform}'
        path = output / (prefix + ('.zip' if platform == 'windows' else '.tar.gz'))
        if platform == 'windows':
            with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
                for name in sorted(files):
                    info = zipfile.ZipInfo(f'{prefix}/{name}', date_time=(2024, 1, 1, 0, 0, 0))
                    info.external_attr = 0o100644 << 16
                    data = (ROOT / name).read_bytes()
                    if name.endswith(('.cmd', '.ps1', '.bat')):
                        data = data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
                    archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
        else:
            with tarfile.open(path, 'w:gz') as archive:
                for name in sorted(files):
                    data = (ROOT / name).read_bytes()
                    info = tarfile.TarInfo(f'{prefix}/{name}')
                    info.size = len(data)
                    info.mode = 0o755 if name.endswith('.sh') else 0o644
                    info.mtime = 1704067200
                    archive.addfile(info, io.BytesIO(data))
        archives.append(path)
        print(f'{path.relative_to(ROOT)} ({path.stat().st_size:,} bytes)')
    # Include standalone engine assets in the same release checksum file.
    for name in ('keephz.jar', 'keephz.jar.sha256'):
        path = output / name
        path.write_bytes((ROOT / 'tools' / name).read_bytes())
        archives.append(path)
    checksums = ''.join(f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n' for path in archives)
    (output / 'SHA256SUMS').write_text(checksums, encoding='ascii')
    print(checksums, end='')


if __name__ == '__main__':
    main()
