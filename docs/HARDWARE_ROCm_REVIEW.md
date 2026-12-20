# Hardware review — RGB MoCap on the AMD-only box (2026-12-01)

Host: RX 9060 XT (gfx1200, 15.92 GiB, 16G BAR) + Raphael iGPU (gfx1036), amdgpu,
Mesa 26.0.8, no NVIDIA driver, no CUDA. Target tree: `_rgbmocap/` (in this project since 2026-12-02; `/home/zero/Public/rgb-mocap` at review time).

## Measured (read-only probes, `runtime_exmr/bin/python`)

| Probe | Result |
|---|---|
| torch | `2.10.0+rocm7.1`, `hip 7.1.25424`, `torch.version.cuda = None` |
| `cuda.is_available()` / `device_count()` | True / **2** |
| device 0 | `AMD Radeon Graphics`, gfx1200, 15.92 GiB, `is_integrated=0` |
| device 1 | `AMD Ryzen 7 7700 8-Core Processor`, gfx1036, **14.98 GiB**, `is_integrated=1` |
| `current_device()`, `mem_get_info()` | 0, 15.85/15.92 GiB |
| `get/set_per_process_memory_fraction` | present; 0.625 accepted under HIP |
| `torch.cuda.OutOfMemoryError is torch.OutOfMemoryError` | True |
| `HIP_VISIBLE_DEVICES=0` / `=1` | count 1, gfx1200 / count 1, gfx1036 (pinning works) |
| arch list | gfx900…gfx1200,gfx1201,gfx950,gfx1150,gfx1151 — **no gfx1036** |
| `worker_boot.py --runtime-check` | shared, flow, htd ok; exmr needs `runtime_exmr` (by design); **hand, gui: runtime missing** |
| `native_compat/pytorch3d` | imports; `axis_angle_to_matrix` ok |
| `prime_first_call` stub test | 3 logical calls → **6** invocations at review time; **4** after the 2026-12-01 fix (one discard, method unwrapped — D34) |
| RAM / /dev/shm | 29 GiB / 15 GiB tmpfs (work root) |

iGPU note: gfx1036 is enumerated by HIP but is **not** in the ROCm wheel's arch list, so
kernels there would be JIT-compiled at best; its 14.98 GiB is GTT, i.e. system RAM that
`tmpfs` and the workers also need.

## Requirement defects (file:line)

- `requirements-windows.txt:1` — cu128 bootstrap comment; torch installed outside the file.
- `requirements-flow-windows.txt:1,3,4` — cu128 index note; `torch==2.7.1`, `torchvision==0.22.1`.
- `requirements-hand-windows.txt:1,12` — no torch pin; `--no-deps` overlay on the base.
- `requirements/runtime-shared.txt:89,91` — `torch==2.7.1+cu128`, `torchvision==0.22.1+cu128`.
- `requirements/runtime-exmr.txt:76,78` — `2.8.0+cu128`, `0.23.0+cu128`; `:44 nvidia-ml-py==13.615.71` (**no importer anywhere**).
- `requirements/runtime-flow.txt:74` — `win32-setctime==1.2.0` (Windows-only, unused here).
- `requirements/runtime-htd.txt` — timm only, platform-neutral.
- `mocap/runtime_registry.py:15,17` — `gui`/`hand` profiles still `2.7.1+cu128`; shared/flow/htd/exmr already `2.10.0+rocm7.1`.
- `installer/runtime-lock.json` — 78 compiled wheels pinned to `win_amd64` (shared 25, exmr 27, flow 22, gui 4, hand 2); `platform_overrides.linux` substitutes only torch/torchvision/python patch.
- `installer/engine.py:6` — `import msvcrt` (Windows-only stdlib) → Setup cannot import on Linux; `:13` TARGETS; `st_file_attributes`/`FILE_ATTRIBUTE_REPARSE_POINT` are Windows-only too.
- `tools/setup_dev.py:13` — refuses non-Windows.

## Config / device

- 4 explicit `cuda:0` (`mocap/engines.py:381,421,577,581`), 20 `device="cuda"` declarations, 30 `.cuda()`/`.to('cuda')` — all mean HIP index 0. Nothing pins it.
- `mocap/compute_policy.py:11` `GPU_BUDGET_FRACTION=.625` (9.95 GiB of 15.92); `:32-35` `gpu_reserve` 400 MiB on Linux; `:135` RTX-5090 name test (false here, batch 16).
- ~~`mocap/diagnostics.py:17-25` reports `cuda: True`, `compute_capability [12,0]`, `cuda_runtime None` on ROCm.~~ **FIXED 2026-12-01** (D36): reports `backend: HIP`, `runtime: 7.1.25424`, `gpu_arch: gfx1200`, `gpu_matmul_verified: true`; `compute_capability` only on CUDA.
- `mocap/mamma_manager.py:41` links the CUDA 12.8 toolkit (instructions only).
- Not defects: "NVIDIA CUDA GPU required" strings (`worker.py:288,359`, `exmr_backend.py:245`, `flow_backend.py:427`, `batch_worker.py:62`, `flow_hamer.py:116`, `pear/worker.py:40`, `sam31_discovery.py:101`) are copy only — `cuda.is_available()` is True under ROCm, so they never fire here.

## Code findings, worst first

1. `mocap/platform_compat.py:117-131` — ~~`prime_first_call` calls the original **twice on every call**, forever (measured 3→6)~~ **FIXED 2026-12-01** (`docs/ENGINEERING_HANDOFF.md` D34): the wrapper is removed on the priming call, so exactly one forward is discarded and later calls hit the real method (stub 3→4; `exmr` exit 0 twice, identical output).
2. `installer/engine.py:6` — `msvcrt` import + win_amd64 lock: no reproducible Linux install path in-tree; the Linux runtimes were built by hand (`docs/ENGINEERING_HANDOFF.md` §8-§10).
3. `mocap/runtime_registry.py:15,17` — `handflow` is dead: `--runtime-check hand` → "hand runtime is missing"; profile also pins cu128 so it would fail version validation even if present. ExMR has native fingers, so this is a feature gap, not a blocker.
4. ~~No device pinning~~ **FIXED 2026-12-01** (`docs/ENGINEERING_HANDOFF.md` D35): `platform_compat.pin_discrete_gfx12()` sets `HIP_VISIBLE_DEVICES` to the gfx1200 UUID from KFD topology in `worker_boot.py` and `app.py`, before torch loads. The APU (14.98 GiB GTT, index 1) is no longer visible.
5. `mocap/worker.py:404-410` — ~~the `except` handler re-reads `project.json` unguarded; a corrupt/missing file raises inside the handler, so `emit("failed")` never runs~~ **FIXED 2026-12-01** (D36): log write and manifest update are one guarded block; the failure event always fires and the bookkeeping error goes to stderr.
6. `mocap/diagnostics.py:17-25` — ~~Help→System reports a CUDA GPU with compute capability 12.0~~ **FIXED 2026-12-01** (D36).
7. Misleading failure copy (list above) — on this box a missing weight or bad project can read as "install an NVIDIA GPU".
8. `mocap/mamma_pipeline.py:238-245` — patches upstream `losses.proj_pts_loss` by `exec(compile(source.replace(...)))`; guarded by an exact-string count check, but it is a source-rewrite monkey patch.
9. Dead pins: `nvidia-ml-py`, `win32-setctime`.
10. `mocap/tmpfs.py` — work root on /dev/shm (15 GiB of 29 GiB RAM); `RGB_MOCAP_TMPFS=off` reverts.

## Smallest fixes

1. ~~`HIP_VISIBLE_DEVICES=<dGPU index/uuid>` in the app launcher and every worker env~~ Done 2026-12-01 by UUID, not index (D35).
2. Drop `nvidia-ml-py` / `win32-setctime`; add a Linux lock or `requirements-linux.txt` resolved from PyPI + `download.pytorch.org/whl/rocm7.1` (torch 2.10.0 / torchvision 0.25.0).
3. ~~Unwrap `prime_first_call` after the first call before quoting any ExMR timing.~~ Done 2026-12-01 (D34).
4. ~~Guard the error handler; label `hip` in diagnostics.~~ Done 2026-12-01 (D36).

Not done in this review: full pipeline re-run on the new card, GUI launch, driver/stack changes (out of scope).
