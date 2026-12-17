#!/usr/bin/env bash
# Assemble allowlisted end-user distributions; never vendor third-party runtimes.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$ROOT"
VERSION="${1:-$(git describe --tags --always)}"
if [[ ! "$VERSION" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ ]]; then
    echo 'Version must contain only letters, digits, dots, underscores and hyphens.' >&2
    exit 1
fi
if [[ ! -f tools/keephz.jar ]]; then
    echo 'Missing tools/keephz.jar: run scripts/build.sh first.' >&2
    exit 1
fi
(cd tools && sha256sum --check keephz.jar.sha256)
mkdir -p dist/release
python3 packaging/make_dist.py "$VERSION"
