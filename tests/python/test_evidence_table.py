import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from evidence_table import load, render


def write(folder, name, **overrides):
    evidence = {
        'schema_version': 1, 'arm': name, 'requested_fps': 120,
        'layers': {'panel_hz': [120.0], 'encoded_pictures_per_s': 119.6,
                   'encoder_self_reported_fps': 119.4,
                   'distinct_source_images_per_s': 119.6,
                   'distinct_source_images': 2392, 'container_frames': 2400},
        'frame_ids': {'repeated_ids': 0}, 'passes_capture_gate': True,
    }
    evidence.update(overrides)
    path = folder / f'{name}.json'
    path.write_text(json.dumps(evidence))
    return path


def test_render_separates_layers_and_marks_failure(tmp_path):
    full = write(tmp_path, 'full')
    control = write(tmp_path, 'none', passes_capture_gate=False, layers={
        **json.loads(full.read_text())['layers'], 'panel_hz': [60.0, 60.0],
        'distinct_source_images_per_s': 59.8, 'encoded_pictures_per_s': 59.8})
    control.write_text(json.dumps({**json.loads(control.read_text()), 'arm': 'none'}))
    table = render(load([full, control]))
    assert 'distinct fps' in table and 'encoded fps' in table and 'panel Hz' in table
    assert 'PASS' in table and 'FAIL' in table
    assert '60' in table


def test_bad_and_missing_files_are_skipped_loudly(tmp_path, capsys):
    good = write(tmp_path, 'full')
    broken = tmp_path / 'broken.json'
    broken.write_text('{not json')
    future = tmp_path / 'future.json'
    future.write_text(json.dumps({'schema_version': 99}))
    rows = load([good, broken, future, tmp_path / 'absent.json'])
    assert [row['arm'] for row in rows] == ['full']
    errors = capsys.readouterr().err
    assert 'broken.json' in errors and 'absent.json' in errors and 'schema' in errors


def test_empty_selection_is_not_an_error(capsys):
    assert render(load([])) == 'no evidence files'
    assert capsys.readouterr().err == ''
