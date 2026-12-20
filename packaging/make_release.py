"""Build the sellable Linux source release of RGB MoCap.

Produces ``dist/rgbmocap-<version>-linux-x86_64/`` and its ``.tar.gz``:

* the application source tree, with weights, runtimes, projects, caches,
  sample videos and generated artifacts excluded;
* the Linux installer, launcher and installation/porting documentation;
* a generated model manifest (MODELS.md + models.lock.json) from the app's own
  registry, so the archive documents every weight without containing one;
* VERSION, RELEASE.json, SHA256SUMS.

Usage:  python3 packaging/make_release.py [--version VERSION] [--no-tar]

``--version`` relabels the release (folder, tarball, VERSION, RELEASE.json,
banner, INSTALL.md) without touching the application's own version in
``pyproject.toml``. It defaults to that application version.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
APP = (PROJECT / '_rgbmocap').resolve()
RELEASE_FILES = HERE / 'release'
DIST = PROJECT / 'dist'

# Top-level entries copied from the application folder. Everything else in it is
# a runtime, a weight folder, a project, a cache or a scratch directory.
TOP_LEVEL = [
    'app.py', 'worker_boot.py', 'launch_source.py', 'scene_boot.py',
    'gemx_worker_boot.py', 'mamma_worker_boot.py', 'prompthmr_worker_boot.py',
    'sam31_worker_boot.py',
    'pyproject.toml', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'SOURCE_MANIFEST.json',
    '.gitattributes', 'README.md',
    'requirements', 'mocap', 'installer', 'assets', 'blender_addon', 'prebuilt',
    'native_compat', 'tools', 'third_party', 'docs', 'developer-build',
    'install.cmd', 'update.cmd', 'RGBMoCap.cmd', 'Setup_MAMMA.cmd',
    'Setup_PromptHMR.cmd', 'Setup_GEMX.cmd', 'Setup_SAM31.cmd',
]

EXCLUDE_DIRS = {'__pycache__', '.git', '.github', 'checkpoints', 'ckpts',
                'inputs', 'node_modules', '.mypy_cache', '.pytest_cache',
                'build', 'logs', 'projects', 'cache'}

# Weights, media, archives and Windows binaries. Individual files that must ship
# despite the suffix (the Blender add-on ZIP, Linux extension modules) are
# allow-listed below.
EXCLUDE_SUFFIXES = {
    '.pyc', '.pyo', '.pyd', '.obj', '.lib', '.exp', '.pdb',
    '.pt', '.pth', '.ckpt', '.safetensors', '.onnx', '.npz', '.npy', '.pkl',
    '.bin', '.h5', '.hdf5',
    '.mp4', '.webm', '.avi', '.mov', '.mkv',
    '.fbx', '.bvh', '.blend', '.blend1', '.blend2', '.vrm', '.pmx', '.pmd',
    '.vmd', '.vpd', '.pmm',
    '.zip', '.7z', '.tar', '.gz', '.xz', '.whl',
}
KEEP_FILES = {'blender_addon/rgbmocap_bone_stream.zip'}
KEEP_SUFFIXES = {'.so'}

# Release documents carry the version the archive is labelled with, which a
# --version build may differ from. Substituted when the file is copied.
VERSION_TOKEN = '@@VERSION@@'

README_BANNER = (
    '> **This archive is the Linux release {version}.** Install it with\n'
    '> `./install.sh` and read [INSTALL.md](INSTALL.md) first. The install and\n'
    '> runtime steps below describe the upstream Windows distribution; the Linux\n'
    '> equivalents are in INSTALL.md, and the technical differences are in\n'
    '> [LINUX_PORT.md](LINUX_PORT.md). Model weights are not included — see\n'
    '> [MODELS.md](MODELS.md).\n\n'
)


def product_version() -> str:
    text = (APP / 'pyproject.toml').read_text(encoding='utf-8')
    for line in text.splitlines():
        if line.startswith('version'):
            return line.split('=', 1)[1].strip().strip('"\'')
    raise SystemExit('cannot read the version from app/pyproject.toml')


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(4 * 1024 ** 2), b''):
            digest.update(block)
    return digest.hexdigest()


def wanted(relative: Path) -> bool:
    name = relative.as_posix()
    if name in KEEP_FILES:
        return True
    if any(part in EXCLUDE_DIRS or part.startswith('.venv') for part in relative.parts[:-1]):
        return False
    if relative.suffix.lower() in KEEP_SUFFIXES:
        return True
    return relative.suffix.lower() not in EXCLUDE_SUFFIXES


def copy_tree(target: Path) -> dict[str, int]:
    stats = {'files': 0, 'bytes': 0, 'skipped': 0}
    for entry in TOP_LEVEL:
        source = APP / entry
        if not source.exists():
            print(f'  ! missing in the app folder: {entry}', file=sys.stderr)
            continue
        if source.is_file():
            destination = target / entry
            shutil.copy2(source, destination)
            stats['files'] += 1
            stats['bytes'] += destination.stat().st_size
            continue
        for path in sorted(source.rglob('*')):
            relative = path.relative_to(APP)
            if path.is_dir() or path.is_symlink():
                continue
            if not wanted(relative):
                stats['skipped'] += 1
                continue
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
            stats['files'] += 1
            stats['bytes'] += destination.stat().st_size
    return stats


def human(size: int | float) -> str:
    value = float(size)
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if value < 1024 or unit == 'TiB':
            return f'{value:.0f} {unit}' if unit in ('B', 'KiB') else f'{value:.1f} {unit}'
        value /= 1024


def dump_registry(target: Path) -> dict:
    runtime = APP / 'runtime' / 'bin' / 'python'
    if not runtime.is_file():
        raise SystemExit('the app runtime is missing: run the application once before packaging')
    result = subprocess.run(
        [str(runtime), str(HERE / 'dump_models.py')],
        cwd=APP, capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise SystemExit('model registry dump failed:\n' + result.stderr[-4000:])
    data = json.loads(result.stdout)
    (target / 'models.lock.json').write_text(json.dumps(data, indent=1) + '\n', encoding='utf-8')
    return data


def write_models_doc(target: Path, data: dict) -> None:
    models = data['models']
    groups: dict[str, list[dict]] = {}
    for model in models:
        groups.setdefault(model['group'], []).append(model)

    automatic = sum(1 for m in models if m['automatic'])
    lines = [
        '# Model files',
        '',
        'RGB MoCap downloads or imports its model files through **Model Manager**',
        '(Tools → Model Manager). None of them are in this archive: their licences',
        'differ from the application licence, several require an account and terms',
        'acceptance, and they total tens of gigabytes. This page is the complete',
        'inventory the app validates against',
        f'(**{len(models)} files: {automatic} automatic downloads, {len(models) - automatic} by hand**).',
        '',
        '*Paths are relative to the `models/` folder inside the installation.*',
        'Sizes are measured where the file was installed when this release was built,',
        'and the registry minimum otherwise — treat them as planning figures.',
        '*A file without the `.receipt.json` sidecar Model Manager writes is treated',
        'as missing, so always install through the app (or its **Import** button)',
        'rather than copying a weight into place.*',
        '',
    ]

    for group in sorted(groups):
        rows = groups[group]
        group_manual = [m for m in rows if not m['automatic']]
        lines += [f'## {group}', '']
        if group_manual:
            lines += ['Obtain these by hand — registration, terms acceptance or a gated',
                      'repository. The matching guide in `docs/models/` and the Model',
                      'Manager row carry the same steps.', '']
        lines += ['| Key | File under `models/` | Size | SHA-256 | Fetched from |',
                  '| --- | --- | ---: | --- | --- |']
        for m in sorted(rows, key=lambda item: (item['automatic'], item['key'])):
            source = m['source']
            if not m['automatic']:
                source = m['homepage']
            digest = f"`{m['sha256'][:16]}…`" if m['sha256'] else '—'
            lines.append(
                f"| `{m['key']}` | `{m['relative']}` | {human(m['bytes'])} | "
                f"{digest} | {source} |"
            )
        lines += ['', f"Needed by: {', '.join(sorted({s for m in rows for s in m['stages']})) or '—'}", '']

    assets = data['assets']
    lines += [
        '## Third-party source assets',
        '',
        'These small files live inside the vendored third-party trees and are not',
        'model weights: joint regressors, a mean-shape array, a vertex map. Upstream',
        'repositories ship them next to their code, and `install.sh --assets`',
        'fetches and SHA-256-verifies every one of them (that is the default of a',
        'full `./install.sh` run). They are listed in',
        '`installer/external-assets.json`.',
        '',
        '| File | Size | SHA-256 | Source |',
        '| --- | ---: | --- | --- |',
    ]
    for asset in assets:
        lines.append(
            f"| `{asset['path']}` | {human(asset['bytes'])} | `{asset['sha256'][:16]}…` | {asset['url']} |"
        )
    lines += [
        '',
        '## Disk use',
        '',
        '| Configuration | Weights |',
        '| --- | ---: |',
        f"| Every file in the registry | {human(sum(m['bytes'] for m in models))} |",
    ]
    for label, keys in (
        ('ExMR only', {'yolo', 'person_reid', 'exmr', 'exmr_config', 'exmr_sapiens',
                       'flow_sam', 'flow_sam_config', 'flow_mhr', 'hand_hamer',
                       'hand_config', 'hand_mean', 'hand_detector', 'mano_right',
                       'smplx', 'pva'}),
        ('FlowHMR only', {'yolo', 'person_reid', 'flowhmr', 'flow_config', 'flow_metadata',
                          'flow_sam', 'flow_sam_config', 'flow_mhr', 'flow_vggt',
                          'smplh', 'handflow', 'handflow_stats', 'hand_hamer',
                          'hand_config', 'hand_mean', 'hand_detector', 'mano_right'}),
        ('Timing refinement (PVA-Net)', {'pva'}),
    ):
        total = sum(m['bytes'] for m in models if m['key'] in keys)
        lines.append(f'| {label} | {human(total)} |')
    lines += [
        '',
        'Runtimes are separate (≈ 47 GB after `./install.sh`) and are rebuilt from',
        '`requirements/` rather than shipped.',
        '',
    ]
    (target / 'MODELS.md').write_text('\n'.join(lines), encoding='utf-8')


def write_models_readme(target: Path) -> None:
    (target / 'models').mkdir(parents=True, exist_ok=True)
    (target / 'models' / 'README.md').write_text(
        '# models/\n\n'
        'Installed model weights live here, one subfolder per pipeline. This folder\n'
        'must exist: the app keeps new projects and caches in a RAM work root but\n'
        'reads weights from the installation.\n\n'
        'Install them with **Tools → Model Manager**, or with its **Import** button\n'
        'for the files that need registration. The complete list, with sizes,\n'
        'checksums and sources, is [../MODELS.md](../MODELS.md).\n\n'
        'This archive ships no weights.\n',
        encoding='utf-8',
    )


def write_manifest(target: Path, version: str, stats: dict) -> None:
    (target / 'VERSION').write_text(version + '\n', encoding='utf-8')
    release = {
        'product': 'RGB MoCap',
        'version': version,
        'release': f'rgbmocap-{version}-linux-x86_64',
        'platform': 'linux-x86_64',
        'built': time.strftime('%Y-%m-%d'),
        'contents': 'application source, installer, documentation',
        'models_included': False,
        'runtimes_included': False,
        'source_files': stats['files'],
        'source_bytes': stats['bytes'],
        'application_source': str(APP),
        'installer': './install.sh',
        'launcher': './rgbomap',
    }
    (target / 'RELEASE.json').write_text(json.dumps(release, indent=2) + '\n', encoding='utf-8')


def write_checksums(target: Path) -> int:
    lines, count = [], 0
    for path in sorted(target.rglob('*')):
        if not path.is_file() or path.name == 'SHA256SUMS':
            continue
        lines.append(f'{sha256(path)}  {path.relative_to(target).as_posix()}')
        count += 1
    (target / 'SHA256SUMS').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return count


def audit(target: Path) -> list[str]:
    problems = []
    for path in target.rglob('*'):
        if not path.is_file():
            continue
        relative = path.relative_to(target).as_posix()
        if path.suffix.lower() in EXCLUDE_SUFFIXES and relative not in KEEP_FILES:
            problems.append(f'forbidden suffix: {relative}')
        if path.stat().st_size > 40 * 1024 ** 2:
            problems.append(f'unexpectedly large: {path.relative_to(target)}')
    return problems


def make_tarball(target: Path) -> Path:
    archive = target.parent / f'{target.name}.tar.gz'
    archive.unlink(missing_ok=True)
    subprocess.run(
        ['tar', '--sort=name', '--owner=0', '--group=0', '--numeric-owner',
         '-czf', str(archive), '-C', str(target.parent), target.name],
        check=True,
    )
    (archive.parent / (archive.name + '.sha256')).write_text(
        f'{sha256(archive)}  {archive.name}\n', encoding='utf-8')
    return archive


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-tar', action='store_true', help='build the folder only')
    parser.add_argument('--version', default=None, metavar='VERSION',
                        help='release version label (default: the application version)')
    args = parser.parse_args()

    version = args.version or product_version()
    name = f'rgbmocap-{version}-linux-x86_64'
    target = DIST / name
    print(f'RGB MoCap {version} -> {target}')

    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)

    stats = copy_tree(target)
    print(f'  source tree: {stats["files"]} files, {human(stats["bytes"])} '
          f'({stats["skipped"]} weight/media files skipped)')

    for item in ('install.sh', 'rgbomap', 'INSTALL.md', 'LINUX_PORT.md'):
        destination = target / item
        shutil.copy2(RELEASE_FILES / item, destination)
        if VERSION_TOKEN in destination.read_text(encoding='utf-8'):
            text = destination.read_text(encoding='utf-8')
            destination.write_text(text.replace(VERSION_TOKEN, version), encoding='utf-8')
        destination.chmod(0o755 if item.endswith('.sh') or item == 'rgbomap' else 0o644)

    banner = README_BANNER.format(version=version)
    readme = target / 'README.md'
    readme.write_text(banner + readme.read_text(encoding='utf-8'), encoding='utf-8')

    data = dump_registry(target)
    write_models_doc(target, data)
    write_models_readme(target)
    print(f'  model manifest: {len(data["models"])} entries, '
          f'{sum(1 for m in data["models"] if m["automatic"])} automatic, '
          f'{len(data["assets"])} source assets')

    write_manifest(target, version, stats)

    problems = audit(target)
    if problems:
        for problem in problems:
            print('  ! ' + problem, file=sys.stderr)
        raise SystemExit('release audit failed')

    for document in ('INSTALL.md', 'LINUX_PORT.md'):
        if VERSION_TOKEN in (target / document).read_text(encoding='utf-8'):
            raise SystemExit(f'unsubstituted version token in {document}')

    count = write_checksums(target)
    total = sum(p.stat().st_size for p in target.rglob('*') if p.is_file())
    print(f'  {count} files, {human(total)}, SHA256SUMS written')

    if not args.no_tar:
        archive = make_tarball(target)
        print(f'  archive: {archive} ({human(archive.stat().st_size)})')

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
