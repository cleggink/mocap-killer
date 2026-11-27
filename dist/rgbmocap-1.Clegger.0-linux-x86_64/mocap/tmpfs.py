"""RAM-backed working storage for every path the editor writes.

`configure()` runs before `mocap.paths` is first imported (see `app.py`,
`launch_source.py` and `worker_boot.py`), so `HOME`, `PROJECTS`, `CACHE`,
`CONFIG` and `TMP` all resolve inside one tmpfs work root instead of the
installation drive. New projects, worker request files, model caches,
character sessions, temporary renders and the session log are written there;
nothing transient touches the disk.

Installed models are the one exception. The weight library is tens of GiB and
read-only during a session, so `RGB_MOCAP_MODELS` keeps it on disk at
`<install>/models`. Everything else is disposable: the work root lives in RAM
until the machine reboots.

Work becomes durable only at an explicit project save. `staging()` builds the
copy in the work root and `commit()` installs it in the project directory;
`fill_missing()` is the copy-out that guarantees the saved project contains
every file the work root holds, including ones written after the save scanned
it.

The root is `$RGB_MOCAP_TMPFS` when that is set, otherwise the first tmpfs
candidate under `/dev/shm`, the session runtime directory or the temporary
directory. Set `RGB_MOCAP_TMPFS=off` to keep the previous on-disk behaviour.
On a host without a tmpfs `configure()` returns `None` and nothing changes.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

ENV_ROOT = 'RGB_MOCAP_TMPFS'
LAYOUT = ('projects', 'cache', 'config', 'character_scenes', 'logs', 'saves', 'tmp')
DISABLED = {'0', 'off', 'false', 'none', 'no'}
RESERVE = 64 * 1024**2

_INSTALL: Path | None = None
_ROOT: Path | None = None


def _mounts():
    try:
        with open('/proc/mounts', encoding='utf-8', errors='replace') as stream:
            for line in stream:
                parts = line.split()
                if len(parts) >= 3:
                    yield Path(parts[1].replace('\\040', ' ')), parts[2]
    except OSError:
        return


def _is_tmpfs(path):
    """True when `path` sits on a tmpfs/ramfs mount (best effort, Linux)."""
    if os.name == 'nt':
        return False
    try:
        path = Path(path).resolve()
    except OSError:
        path = Path(path)
    for mount, kind in _mounts():
        if kind not in ('tmpfs', 'ramfs'):
            continue
        if path == mount or mount in path.parents:
            return True
    return False


def _uid():
    return str(os.getuid()) if hasattr(os, 'getuid') else 'user'


def _candidates():
    bases = ['/dev/shm', os.environ.get('XDG_RUNTIME_DIR'),
             tempfile.gettempdir(), '/tmp']
    seen = set()
    for base in bases:
        if not base:
            continue
        base = Path(base)
        try:
            if not base.is_dir() or not _is_tmpfs(base):
                continue
        except OSError:
            continue
        candidate = base / ('rgb-mocap-' + _uid())
        if candidate in seen:
            continue
        seen.add(candidate)
        yield candidate


def default_root():
    """The tmpfs root this host should use, or None when none is available."""
    override = os.environ.get(ENV_ROOT, '').strip()
    if override:
        if override.lower() in DISABLED:
            return None
        return Path(override).expanduser().resolve()
    for candidate in _candidates():
        try:
            candidate.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError:
            continue
        if _is_tmpfs(candidate) and os.access(candidate, os.W_OK):
            return candidate
    return None


def root():
    """The configured work root, or None when the app is running on disk."""
    return _ROOT


def install_root():
    return _INSTALL


def is_work(path):
    """True when `path` is inside the configured work root."""
    if _ROOT is None:
        return False
    try:
        return Path(path).resolve().is_relative_to(_ROOT)
    except (OSError, ValueError):
        return False


def _seed_config():
    """Carry durable user preferences into the fresh work root.

    `config/local.json` (Resource Safety) lives under the installation on disk;
    a tmpfs root starts empty, so read the last saved value rather than
    silently reverting to the default on every launch. Writes go to the work
    root and `persist()` mirrors them back.
    """
    if _INSTALL is None or _ROOT is None:
        return
    source, target = _INSTALL / 'config', _ROOT / 'config'
    if not source.is_dir():
        return
    for path in source.rglob('*'):
        try:
            if not path.is_file() or path.is_symlink():
                continue
        except OSError:
            continue
        destination = target / path.relative_to(source)
        if destination.exists():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)


def configure(install=None, path=None):
    """Point every writable path at the tmpfs work root.

    Returns the root, or None when no tmpfs is available (or the feature is
    disabled) and the caller should keep using the installation layout.
    """
    global _INSTALL, _ROOT
    install = Path(install if install is not None else (_INSTALL or Path.cwd())).resolve()
    work = Path(path).expanduser().resolve() if path is not None else default_root()
    if work is None:
        return None
    if os.environ.get(ENV_ROOT, '').strip().lower() in DISABLED:
        return None
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in LAYOUT:
        (work / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    _INSTALL, _ROOT = install, work
    cache = work / 'cache'
    temporary = work / 'tmp'
    environment = {
        # `mocap.paths` derives HOME/PROJECTS/CACHE from this value.
        'RGB_MOCAP_DATA': str(work),
        ENV_ROOT: str(work),
        'TMPDIR': str(temporary), 'TMP': str(temporary), 'TEMP': str(temporary),
        'XDG_CACHE_HOME': str(cache),
        'HF_HOME': str(cache / 'huggingface'),
        'TORCH_HOME': str(cache / 'torch'),
        'TORCH_EXTENSIONS_DIR': str(cache / 'torch_extensions'),
        'TORCHINDUCTOR_CACHE_DIR': str(cache / 'torchinductor'),
        'TRITON_CACHE_DIR': str(cache / 'triton'),
        'NUMBA_CACHE_DIR': str(cache / 'numba'),
        'MPLCONFIGDIR': str(cache / 'matplotlib'),
        'CUDA_CACHE_PATH': str(cache / 'cuda'),
        'MIOPEN_CUSTOM_CACHE_DIR': str(cache / 'miopen'),
        'PYTHONPYCACHEPREFIX': str(cache / 'pycache'),
        'PYTHONDONTWRITEBYTECODE': '1',
    }
    # Installed weights stay where they are: 45 GiB does not fit in RAM and
    # nothing in a session writes them. An explicit override always wins.
    if not os.environ.get('RGB_MOCAP_MODELS'):
        installed = install / 'models'
        if installed.is_dir() or not (work / 'models').exists():
            environment['RGB_MOCAP_MODELS'] = str(installed)
    os.environ.update(environment)
    # `tempfile` caches the first directory it resolves; drop it so every
    # caller created after this point uses the work root.
    tempfile.tempdir = None
    _seed_config()
    return work


def persist(relative):
    """Mirror a small durable file or folder from the work root to the install.

    Only user preferences use this; project data leaves through `commit()`.
    """
    if _INSTALL is None or _ROOT is None:
        return None
    source = _ROOT / relative
    if not source.exists():
        return None
    target = _INSTALL / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target, dirs_exist_ok=True, copy_function=shutil.copy2)
    else:
        shutil.copy2(source, target)
    return target


def staging(size=0):
    """Create a fresh staging folder for a project save, in tmpfs when it fits.

    Returns None when no work root is configured or the copy would not fit, so
    the caller can stage beside the destination exactly as before.
    """
    if _ROOT is None:
        return None
    try:
        if shutil.disk_usage(_ROOT).free < size + RESERVE:
            return None
    except OSError:
        return None
    folder = _ROOT / 'saves'
    folder.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix='save-', dir=folder))


def commit(staging_path, target):
    """Install a finished staging folder at `target`.

    Same-device renames keep the atomic commit. A staging folder in tmpfs is on
    another device, so it is copied into the project directory instead and
    removed only after the copy succeeds.
    """
    staging_path, target = Path(staging_path), Path(target)
    try:
        same_device = staging_path.stat().st_dev == target.parent.stat().st_dev
    except OSError:
        same_device = False
    if same_device:
        staging_path.rename(target)
        return target
    # Create the destination ourselves: on failure only this folder is
    # removed, never a directory that appeared from somewhere else.
    try:
        target.mkdir()
    except FileExistsError:
        raise ValueError('The destination appeared during saving. Choose another folder name.') from None
    try:
        for path in staging_path.iterdir():
            destination = target / path.name
            if path.is_dir():
                shutil.copytree(path, destination, copy_function=shutil.copy2)
            else:
                shutil.copy2(path, destination)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    shutil.rmtree(staging_path, ignore_errors=True)
    return target


def fill_missing(destination, source):
    """Copy every file of `source` that `destination` does not have yet.

    Existing files are never overwritten and links are refused, matching the
    project-save copy rules. Returns the number of files copied.
    """
    destination, source = Path(destination), Path(source)
    copied = 0
    if not destination.is_dir() or not source.is_dir():
        return copied
    for path in source.rglob('*'):
        try:
            if path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(source)
        except (OSError, ValueError):
            continue
        target = destination / relative
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with path.open('rb') as reader, target.open('xb') as writer:
            shutil.copyfileobj(reader, writer, 4 * 1024**2)
        shutil.copystat(path, target)
        copied += 1
    return copied
