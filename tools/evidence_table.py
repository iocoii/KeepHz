#!/usr/bin/env python3
"""Render KeepHz evidence files as one comparison table, without interpreting the numbers."""

import argparse
import json
import sys
from pathlib import Path

COLUMNS = (
    ('arm', lambda e: str(e.get('arm', '-'))),
    ('panel Hz', lambda e: _join(e['layers']['panel_hz'])),
    ('encoded fps', lambda e: _number(e['layers']['encoded_pictures_per_s'])),
    ('distinct fps', lambda e: _number(e['layers']['distinct_source_images_per_s'])),
    ('repeats', lambda e: _number(e['frame_ids']['repeated_ids'])),
    ('gate', lambda e: 'PASS' if e['passes_capture_gate'] else 'FAIL'),
)


def _number(value):
    return '-' if value is None else f'{value:g}'


def _join(values):
    return '-'.join(sorted({f'{value:g}' for value in values})) or '-'


def load(paths):
    rows = []
    for path in sorted(map(Path, paths)):
        try:
            evidence = json.loads(path.read_text())
            if evidence.get('schema_version') != 1:
                raise ValueError(f'unsupported schema {evidence.get("schema_version")!r}')
            rows.append(evidence)
        except (OSError, ValueError, KeyError, AttributeError, TypeError) as exc:
            print(f'evidence_table: skipping {path}: {exc}', file=sys.stderr)
    return rows


def render(rows):
    if not rows:
        return 'no evidence files'
    widths = [max(len(head), *(len(cell(row)) for row in rows)) for head, cell in COLUMNS]
    line = lambda cells: '  '.join(
        cell.ljust(width) for cell, width in zip(cells, widths)).rstrip()
    body = [line([head for head, _ in COLUMNS])]
    body.append(line(['-' * width for width in widths]))
    body.extend(line([cell(row) for _, cell in COLUMNS]) for row in rows)
    return '\n'.join(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence', nargs='+', type=Path, help='evidence.json files')
    args = parser.parse_args()
    print(render(load(args.evidence)))


if __name__ == '__main__':
    main()
