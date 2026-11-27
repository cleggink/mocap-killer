"""Run SAM 3.1 using the base install's verified ExMR interpreter."""

import os
# D10: torch reads this once, at backend init, and without it the fused
# memory-efficient kernel is unavailable, so ViT-det attention falls back to the
# maths kernel and a single 1280x720 frame asks for 6.41 GiB (measured 23 Nov:
# HIP OOM at 12.65 GiB peak). worker_boot.py and mocap/worker.py already set it;
# this entry point needs the same line or SAM 3.1 cannot run on ROCm at all.
os.environ.setdefault('TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL', '1')
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root))
from mocap.tmpfs import configure as configure_tmpfs
configure_tmpfs(root)
from mocap.runtime_registry import activate
from mocap.sam31_discovery import main
from mocap.worker_progress import emit

try:
    activate(root, 'exmr')
except (OSError, RuntimeError, ValueError) as error:
    emit('failed', stage='sam31_people', message=str(error))
    raise SystemExit(1) from None

raise SystemExit(main(sys.argv[1:], emit))
