"""Build the optional SAM 3.1 overlay on Linux.

`tools/setup_sam31.py` is the Windows installer: it takes `app_lock()` from
`tools/session_lock.py`, which imports `msvcrt`, so it cannot even be imported
here, and it installs five wheels by hash - hashes that belong to the Windows
wheels, so `--require-hashes --only-binary=:all:` cannot resolve them on Linux.
This script performs the same install with the same pinned source revision and
the same verification, and nothing else:

  * fetch `facebookresearch/sam3` at `mocap.sam31_runtime.REVISION` (shallow),
  * install the five overlay packages at the same versions the Windows setup
    pins, with `uv pip install --target` (the frozen runtimes are uv-built and
    carry no pip),
  * copy `sam3/` and the SAM licence into the overlay,
  * run the same CUDA bfloat16 attention check the Windows setup runs,
  * write `runtime.json` and publish `runtime_sam31/` atomically.

It never touches the base runtimes, the model files, or any take. The optional
checkpoint is separate: fetch it through Model Manager, or

    ./runtime_exmr/bin/python -c "import sys;sys.path.insert(0,'.');from mocap import models as M;print(M.download('sam31_people'))"

Run it with the frozen ExMR interpreter (it reuses that Torch):

    ./runtime_exmr/bin/python -I -X utf8 -B tools/setup_sam31_linux.py
    ./runtime_exmr/bin/python -I -X utf8 -B tools/setup_sam31_linux.py --verify-only

Undo by deleting `runtime_sam31/` (and `models/sam31/` for the checkpoint).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mocap.sam31_runtime import PROFILE_VERSION, REVISION, location  # noqa: E402

SOURCE = 'https://github.com/facebookresearch/sam3.git'
PACKAGES = ('timm==1.0.30', 'ftfy==6.1.1', 'regex==2026.9.29',
            'wcwidth==0.9.4', 'pycocotools==2.0.11')

# The Windows setup's own check, unchanged: the overlay must import, the GPU must
# support native bfloat16, a bf16 attention call must be finite, and the model
# builder must come from the overlay rather than any installed copy.
VERIFY = r'''
import sys
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])
from pathlib import Path
import torch, torchvision
from mocap.sam31_engine import windows_builder
model_builder = windows_builder()
from torch.nn import functional as F
if not torch.cuda.is_bf16_supported(including_emulation=False):
    raise RuntimeError("SAM 3.1 requires native CUDA bfloat16 support.")
x = torch.randn((1, 4, 32, 32), device="cuda", dtype=torch.bfloat16)
assert F.scaled_dot_product_attention(x, x, x).isfinite().all().item()
assert Path(model_builder.__file__).is_relative_to(Path(sys.argv[1]))
print('verify ok:', Path(model_builder.__file__))
'''


def run(command, **kwargs):
    print('>>', ' '.join(map(str, command))[:240], flush=True)
    return subprocess.run(command, check=True, **kwargs)


def verify(folder: Path) -> None:
    run([sys.executable, '-I', '-X', 'utf8', '-B', '-c', VERIFY, str(folder), str(ROOT)],
        timeout=1800)


def require(tool: str, reason: str) -> None:
    if shutil.which(tool) is None:
        raise RuntimeError(f'{tool} is required to {reason} and is not on PATH.')


def build(force: bool = False) -> Path:
    try:
        existing = location()
    except RuntimeError:
        existing = None
    if existing is not None and not force:
        verify(existing)
        print(f'SAM 3.1 runtime already installed and verified: {existing}')
        return existing

    require('git', 'fetch the pinned SAM 3.1 source')
    require('uv', 'install the overlay packages into runtime_sam31')
    print(f'pinned revision {REVISION}')

    with tempfile.TemporaryDirectory(prefix='.sam31-linux-', dir=ROOT) as name:
        stage = Path(name)
        checkout = stage / 'upstream'
        overlay = stage / 'overlay'
        checkout.mkdir()

        run(['git', '-C', str(checkout), 'init', '-q'], timeout=60)
        git = ['git', '-C', str(checkout)]
        run([*git, 'fetch', '--depth=1', SOURCE, REVISION], timeout=1800)
        head = subprocess.run([*git, 'rev-parse', 'FETCH_HEAD'], capture_output=True,
                              text=True, check=True, timeout=60).stdout.strip()
        if head != REVISION:
            raise RuntimeError(f'SAM 3.1 source resolved to {head}, expected {REVISION}.')
        run([*git, 'checkout', '--detach', REVISION], timeout=600)
        if not (checkout / 'sam3/model_builder.py').is_file():
            raise RuntimeError('The pinned SAM 3.1 source has no sam3/model_builder.py.')

        run(['uv', 'pip', 'install', '--python', str(ROOT / 'runtime_exmr/bin/python'),
             '--target', str(overlay), '--no-deps', '--link-mode=copy', *PACKAGES],
            timeout=3600)
        shutil.copytree(checkout / 'sam3', overlay / 'sam3')
        shutil.copy2(checkout / 'LICENSE', overlay / 'SAM_LICENSE')
        verify(overlay)
        (overlay / 'runtime.json').write_text(
            json.dumps(dict(version=PROFILE_VERSION, revision=REVISION)), encoding='utf-8')

        destination = ROOT / 'runtime_sam31'
        previous = stage / 'previous-runtime_sam31'
        if destination.exists():
            destination.rename(previous)
        try:
            overlay.rename(destination)
        except OSError:
            if previous.exists():
                previous.rename(destination)
            raise

    verify(destination)
    print(f'SAM 3.1 runtime ready: {destination}')
    print('Checkpoint: Model Manager row "SAM 3.1 Person Tracking (Optional)", '
          'or models.download("sam31_people").')
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description='Build the SAM 3.1 runtime overlay on Linux.')
    parser.add_argument('--verify-only', action='store_true',
                        help='only re-run the attention/import check on the installed overlay')
    parser.add_argument('--force', action='store_true',
                        help='rebuild even when runtime_sam31/ already verifies')
    arguments = parser.parse_args()
    try:
        if arguments.verify_only:
            verify(location())
            print('SAM 3.1 runtime verified.')
            return 0
        build(force=arguments.force)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'SAM 3.1 Linux setup failed: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
