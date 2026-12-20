"""Dump the app's own model registry for the release manifest.

Run with the app's runtime interpreter, from the application folder:

    ./runtime/bin/python /path/to/packaging/dump_models.py > models.json

Nothing is downloaded and no directory is created; this only reads
mocap.models (the same table Model Manager shows) plus the pinned
third-party source assets in installer/external-assets.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, '.')

from mocap.models import MODELS_LIST, STAGE_REQUIREMENTS  # noqa: E402


def group_of(key: str) -> str:
    if key in {'yolo', 'person_reid', 'sam31_people'}:
        return 'Tracking and person identity'
    if key.startswith('exmr'):
        return 'ExMR'
    if key.startswith('flow'):
        return 'FlowHMR'
    if key.startswith('gemx'):
        return 'GEM-X'
    if key.startswith('mamma'):
        return 'MAMMA'
    if key.startswith('pear'):
        return 'PEAR'
    if key.startswith('phmr'):
        return 'PromptHMR'
    if key.startswith('hand') or key.startswith('mano'):
        return 'Hands (HaMeR / HandFlow)'
    if key in {'smplx', 'smpl', 'smplh'}:
        return 'Body models (registration required)'
    if key in {'gvhmr', 'hmr2', 'vitpose', 'vitpose_wholebody', 'pva', 'footmr'}:
        return 'GVHMR and refinement'
    return 'Other'


def main() -> int:
    needs: dict[str, list[str]] = {}
    for stage, keys in STAGE_REQUIREMENTS.items():
        for key in keys:
            needs.setdefault(key, []).append(stage)

    models = []
    for model in MODELS_LIST:
        present = model.path.is_file()
        size = model.path.stat().st_size if present else model.minimum_bytes
        models.append({
            'key': model.key,
            'name': model.name,
            'group': group_of(model.key),
            'relative': model.relative,
            'bytes': size,
            'bytes_are_measured': present,
            'sha256': model.expected_sha256,
            'automatic': bool(model.drive_id or model.download_url),
            'source': model.download_url or model.url,
            'homepage': model.url,
            'stages': sorted(needs.get(model.key, [])),
        })

    external = json.loads(Path('installer/external-assets.json').read_text(encoding='utf-8'))
    assets = [{
        'path': item['path'],
        'bytes': item['bytes'],
        'sha256': item['sha256'],
        'url': item['urls'][0] if item.get('urls') else '',
        'present': Path(item['path']).is_file(),
    } for item in external['files']]

    json.dump({'models': models, 'assets': assets}, sys.stdout, indent=1)
    sys.stdout.write('\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
