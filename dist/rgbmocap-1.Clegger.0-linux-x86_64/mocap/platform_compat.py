"""Proposed mocap/platform_compat.py — the single platform layer the port needs."""
from __future__ import annotations
import functools
import os
import sys
from pathlib import Path

NT = os.name == 'nt'


def venv_python(folder) -> Path:
    """Interpreter inside a managed runtime folder (PEP 405 layout)."""
    return Path(folder) / ('python.exe' if NT else 'bin/python')


def venv_site(folder, version: tuple[int, int] | None = None) -> Path:
    if NT:
        return Path(folder) / 'Lib' / 'site-packages'
    major, minor = version or sys.version_info[:2]
    return Path(folder) / 'lib' / f'python{major}.{minor}' / 'site-packages'


def pyopengl_platform() -> str:
    return 'win32' if NT else 'egl'


def native_module_suffixes() -> tuple[str, ...]:
    return ('.pyd',) if NT else ('.so',)


def no_window_flags() -> dict:
    """Keep child processes console-free without a Windows creationflag."""
    if NT:
        import subprocess
        return dict(creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return dict(start_new_session=True)


def pin_discrete_gfx12() -> str | None:
    """Expose only the discrete gfx12 card to HIP, before torch initialises it.

    The Raphael APU is enumerated as a second HIP device with ~15 GiB of GTT, so
    `cuda:0` is the dGPU only by luck of enumeration order. The KFD topology names
    each node's arch and UUID without loading torch, and HIP_VISIBLE_DEVICES
    accepts that UUID, so the choice cannot depend on order.
    """
    if os.name == 'nt' or os.environ.get('HIP_VISIBLE_DEVICES') or os.environ.get('CUDA_VISIBLE_DEVICES'):
        return None
    try:
        nodes = sorted(Path('/sys/class/kfd/kfd/topology/nodes').iterdir())
    except OSError:
        return None
    for node in nodes:
        try:
            properties = dict(line.split(None, 1) for line in
                              (node / 'properties').read_text().splitlines() if ' ' in line)
            arch, uuid = int(properties['gfx_target_version']), int(properties['unique_id'])
        except (OSError, KeyError, ValueError):
            continue
        # gfx12xx is RDNA4 (RX 9060/9070); the APUs enumerate as gfx10xx and have
        # no UUID, so `uuid` also keeps this to the discrete card.
        if 120000 <= arch < 130000 and uuid:
            value = 'GPU-%016x' % uuid
            os.environ['HIP_VISIBLE_DEVICES'] = value
            return value
    return None


def torch_runtime_guard() -> None:
    """ROCm: torch's memory-efficient and flash SDPA kernels are marked experimental
    on AMD GPUs and hang or segfault on RDNA4 (rocblaslt Tensile init failure).
    Pin attention to the maths kernel so inference is stable."""
    try:
        import torch
    except Exception:
        return
    if not getattr(torch.version, 'hip', None):
        return
    for name, value in (('enable_mem_efficient_sdp', False),
                        ('enable_flash_sdp', False),
                        ('enable_math_sdp', True)):
        try:
            getattr(torch.backends.cuda, name)(value)
        except Exception:
            pass
    # Full fp32 accumulation removes every source of reduced-precision noise on
    # RDNA4 (this build already defaults to 'highest'; pinned explicitly anyway).
    try:
        torch.set_float32_matmul_precision('highest')
    except Exception:
        pass


_efficient_sdpa = None


def efficient_attention():
    """Scope ROCm's memory-efficient SDPA kernel to one call (VGGT moving camera).

    ``torch_runtime_guard`` pins attention to the maths kernel because the fused
    kernels segfault elsewhere on RDNA4 (defect D7). The maths kernel materialises
    the whole attention matrix, so VGGT's global frame attention needs O(frames^2)
    memory and dies at the default sampling (defect D10). The aotriton
    memory-efficient kernel is linear in memory and is safe for VGGT, but torch
    only offers it behind ``TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL``, which it
    reads once when the backends initialise - hence ``worker_boot`` sets it before
    torch loads.

    Uses ``sdpa_kernel`` so only the enclosed call selects the fused kernel; the
    guard's maths pin is restored on exit, which keeps Sapiens2 and the rest of the
    process on the kernel that D7 requires. Returns a null context whenever the
    kernel is unavailable, so callers keep working on the slow-but-safe path.
    """
    global _efficient_sdpa
    import contextlib
    try:
        import torch
    except Exception:
        return contextlib.nullcontext()
    if not getattr(torch.version, 'hip', None):
        return contextlib.nullcontext()
    # Without the gate torch never offers the kernel; skip the probe (and its warnings).
    if not os.environ.get('TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL'):
        return contextlib.nullcontext()
    if _efficient_sdpa is None:
        _efficient_sdpa = False
        import warnings
        try:
            from torch.nn.attention import sdpa_kernel, SDPBackend
            probe = torch.zeros(1, 2, 8, 4, device='cuda')
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore')
                    with sdpa_kernel([SDPBackend.EFFICIENT_ATTENTION]):
                        torch.nn.functional.scaled_dot_product_attention(probe, probe, probe)
                _efficient_sdpa = True
            finally:
                del probe
        except Exception:
            _efficient_sdpa = False
    if not _efficient_sdpa:
        return contextlib.nullcontext()
    from torch.nn.attention import sdpa_kernel, SDPBackend
    return sdpa_kernel([SDPBackend.EFFICIENT_ATTENTION])


def prime_first_call(cls, name='forward'):
    """RDNA4 fp32: the *first* einsum-heavy SMPL-X forward of a fresh process can
    return uninitialised memory - NaN/Inf, or a finite but wildly wrong pose. That
    silently poisons the world translation, because ground placement and the joint
    IK trust their first result. Every later call is clean, so throw one away."""
    original = getattr(cls, name)
    if getattr(original, '_rgb_primed', False):
        return cls
    # Mark the real method: functools.wraps copies this onto the wrapper, and after
    # the wrapper unwraps itself a second activate() must not discard another forward.
    original._rgb_primed = True

    @functools.wraps(original)
    def call(self, *args, **kwargs):
        # Unwrap before the throwaway call, so a re-entrant call cannot double it
        # again, and no later call pays for this branch or the closure.
        setattr(cls, name, original)
        original(self, *args, **kwargs)      # the suspect first result, discarded
        return original(self, *args, **kwargs)

    setattr(cls, name, call)
    return cls


def handle_count() -> int:
    """Open handle count for stage telemetry. psutil exposes num_handles() only on
    Windows; POSIX counts open descriptors instead. Telemetry must never abort a stage,
    so any failure reports 0."""
    try:
        import psutil
        process = psutil.Process()
        counter = getattr(process, 'num_handles', None)
        if counter is not None:
            return int(counter())
        return int(process.num_fds())
    except Exception:
        return 0


def private_mib() -> float:
    """Private working set in MiB for playback telemetry. psutil reports the
    Windows-only `private` field; on POSIX the resident set is the equivalent number."""
    try:
        import psutil
        info = psutil.Process().memory_info()
        value = getattr(info, 'private', None)
        if value is None:
            value = info.rss
        return float(value) / 1024 ** 2
    except Exception:
        return 0.0


def peak_ram_gib() -> float:
    """Peak resident memory in GiB. Windows exposes peak_wset; POSIX does not, so
    fall back to ru_maxrss (KiB on Linux, bytes on macOS)."""
    try:
        import psutil
        info = psutil.Process().memory_info()
        value = getattr(info, 'peak_wset', None)
        if value is not None:
            return float(value) / 1024 ** 3
    except Exception:
        pass
    try:
        import resource, sys
        peak = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return (peak * 1024 if sys.platform.startswith('linux') else peak) / 1024 ** 3
    except Exception:
        return 0.0


def child_pids(pid: int) -> list[int]:
    """Direct children of a process: /proc where available, `ps --ppid` otherwise."""
    try:
        return [int(value) for value in Path(f'/proc/{pid}/task/{pid}/children').read_text().split()]
    except Exception:
        pass
    try:
        import subprocess
        listed = subprocess.run(['ps', '-o', 'pid=', '--ppid', str(pid)],
                                capture_output=True, text=True, timeout=2).stdout
        return [int(value) for value in listed.split()]
    except Exception:
        return []


def kill_tree(pid: int) -> int:
    """Terminate a process and every descendant; returns how many signals were sent.

    Windows answers this with `taskkill /T`. POSIX has no tree kill, and killing only the
    worker leaves its ffmpeg/encoder children running - which is exactly the state a
    cancelled job must not leave behind - so walk the tree and kill the deepest first.
    """
    if not pid or pid == os.getpid():
        return 0
    if NT:
        import subprocess
        try:
            subprocess.run(['taskkill.exe', '/PID', str(pid), '/T', '/F'],
                           capture_output=True, timeout=15, **no_window_flags())
            return 1
        except Exception:
            return 0
    import signal
    order, stack = [], [(pid, False)]
    while stack:
        current, expanded = stack.pop()
        if expanded:
            order.append(current)
            continue
        stack.append((current, True))
        stack.extend((child, False) for child in child_pids(current))
    killed = 0
    for target in order:
        try:
            os.kill(target, signal.SIGKILL)
            killed += 1
        except OSError:
            pass
    return killed
