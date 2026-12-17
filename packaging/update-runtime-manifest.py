#!/usr/bin/env python3
"""Maintainer tool: fetch pinned runtime ZIPs and record SHA-256, or --check.

Review vendor URLs, licenses and published checksums before committing the result.
Never run automatically on an end user's machine or during a release build.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='require all pinned hashes (no network)')
    args = parser.parse_args()
    path = Path(__file__).with_name('runtime-manifest.json')
    manifest = json.loads(path.read_text(encoding='utf-8'))
    for platform in ('windows', 'linux'):
        for key, entry in manifest[platform].items():
            label = f'{platform}/{key} {entry["version"]}'
            if not entry['url'].startswith('https://'):
                raise SystemExit(f'{label}: HTTPS is required')
            if args.check:
                if not re.fullmatch(r'[0-9a-f]{64}', entry.get('sha256') or ''):
                    raise SystemExit(f'{label}: missing SHA-256. Run python3 packaging/update-runtime-manifest.py, review and commit the manifest before publishing.')
                continue
            print(f'Downloading {label}: {entry["url"]}', flush=True)
            request = urllib.request.Request(entry['url'], method='HEAD')
            with urllib.request.urlopen(request, timeout=60) as response:
                if not response.url.startswith('https://'):
                    raise SystemExit('Refusing a non-HTTPS redirect')
                print(f'  HEAD: {response.status}', flush=True)
            digest = hashlib.sha256()
            with tempfile.TemporaryFile() as archive:
                with urllib.request.urlopen(entry['url'], timeout=60) as response:
                    if not response.url.startswith('https://'):
                        raise SystemExit('Refusing a non-HTTPS redirect')
                    while block := response.read(1024 * 1024):
                        archive.write(block)
                        digest.update(block)
                archive.seek(0)
                if entry['url'].endswith('.zip'):
                    with zipfile.ZipFile(archive) as zipped:
                        bad = zipped.testzip()
                        if bad:
                            raise SystemExit(f'{label}: corrupt ZIP entry {bad}')
                elif entry['url'].endswith(('.tar.xz', '.tar.gz', '.tgz')):
                    mode = 'r:xz' if entry['url'].endswith('.tar.xz') else 'r:gz'
                    try:
                        with tarfile.open(fileobj=archive, mode=mode) as tar:
                            if next(iter(tar), None) is None:
                                raise SystemExit(f'{label}: empty archive')
                    except (tarfile.TarError, EOFError) as error:
                        raise SystemExit(f'{label}: corrupt archive ({error})')
                else:
                    raise SystemExit(f'{label}: unsupported archive type')
                actual = digest.hexdigest()
                previous = entry.get('sha256')
                if previous and actual != previous:
                    raise SystemExit(f'{label}: pinned hash changed! Review upstream before editing the manifest. Expected {previous}, got {actual}')
                entry['sha256'] = actual
                print(f'  SHA-256: {actual}', flush=True)
    # Commit all hashes together only after every download succeeds.
    if not args.check:
        path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print('Runtime manifest OK.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, urllib.error.URLError, zipfile.BadZipFile) as error:
        raise SystemExit(f'Runtime download failed; manifest left unchanged: {error}') from None
