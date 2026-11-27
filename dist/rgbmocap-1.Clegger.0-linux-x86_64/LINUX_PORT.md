# Linux port notes

The upstream distribution targets Windows and its `install.cmd` / `setup_dev.py`
flow refuses to run anywhere else. This document records what the Linux build
does differently, so an installation can be reproduced and diagnosed without the
Windows context. The application logic is upstream's; the differences below are
environment work, with two exceptions that are code changes and are marked.

## 1. Runtime layout

`mocap/runtime_registry.py` decides which interpreter runs each pipeline stage.
On Linux the layout is:

| Folder | Interpreter | Role |
|---|---|---|
| `runtime/` | CPython 3.10 | shared base: GUI (PySide6), tracking, GVHMR, export, corrected motion |
| `runtime_exmr/` | CPython 3.12 | ExMR stages (separate base — different NumPy, different ABI) |
| `runtime_flow/` | 3.10 packages, added to `runtime/`'s `sys.path` | FlowHMR stages |
| `runtime_htd/` | 3.10 package overlay | temporal refinement (PVA-Net) |

Deviations from the frozen Windows lock (`installer/runtime-lock.json`), all
recorded there under `platform_overrides.linux`:

* **Python 3.10.21 instead of 3.10.22.** `uv` publishes no Linux build of
  3.10.22. `activate()` accepts a patch-level difference on Linux only; the
  major.minor ABI must match exactly, because the pins are wheels for it.
* **torch/torchvision per vendor.** The lock pins `2.7.1+cu128` / `2.8.0+cu128`
  and ROCm 7.1's oldest torch is 2.10.0, so ROCm installs `2.10.0+rocm7.1` and
  `0.25.0+rocm7.1`. `install.sh` writes the installed version into the profile
  entry it validates and records it in `install-receipt.json`.
* **No `runtime_gui` profile.** PySide6 6.8.3 is installed into the shared
  runtime; the Windows installer keeps a separate GUI overlay.
* **`win32-setctime` dropped.** A Windows-only transitive pin with no Linux
  counterpart; nothing imports it.
* **`chumpy` needs `--no-build-isolation`** once `setuptools` is present. A
  failure there aborts the whole resolve, which is why it is installed alone.

## 2. Code changes carried by this port

These are the only places where Linux behaviour differs from upstream beyond
packaging. Each is small and reversible.

**`mocap/platform_compat.py` — `torch_runtime_guard()`.** On HIP it disables the
memory-efficient and flash SDPA kernels and pins the maths kernel. Sapiens2's
forward segfaults on `gfx1200` with MIOpen/Tensile errors otherwise. Cost: the
maths kernel materialises the whole attention matrix, which is why the VGGT
camera stage is VRAM-hungry (see §4).

**`mocap/platform_compat.py` — `prime_first_call()`.** On RDNA4 the first
matmul-heavy fp32 forward of a fresh process can read uninitialised memory and
return `inf`/`NaN` (measured: 3 of 4 fresh processes, on the first call only;
every later call is clean). ExMR's `put_on_ground` trusts exactly one forward to
find the lowest vertex, so one corrupt call poisons the whole world trajectory.
The wrapper computes and discards that first result for `SmplxModel.forward`,
`Decoder.fk` and `Decoder.decode`. If a future backend regresses this, the symptom
is a world trajectory that is plausible in x/z and wrong or non-finite in y.

**`worker_boot.py`, `mocap/worker.py` — `TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1`.**
torch reads this gate once, before attention backends initialise; setting it at
runtime has no effect. With it set, memory-efficient SDPA works and the VGGT
camera stage that otherwise asks for 140 GiB of attention handles 82 keyframes in
under 6 s. Do not remove it when launching workers by hand.

**`mocap/flow_backend.py`** wraps only its VGGT call in that efficient-attention
context, restoring the maths pin afterwards.

**`mocap/peak-RAM reads`** use `platform_compat.peak_ram_gib()`. Upstream read
`psutil.Process().memory_info().peak_wset`, a Windows-only attribute; the shim
returns it where present and falls back to `ru_maxrss`.

**`mocap/correction.py`** resolves its native module by ABI suffix instead of
taking the first match, because the two runtimes (3.10 and 3.12) share one folder
and a CPython extension only loads into the version that compiled it.

## 3. Feature scope on Linux

| Area | Status |
|---|---|
| GUI, video import, tracking, person selection, playback | works |
| ExMR reconstruction (Sapiens2 + ExMR), fingers via HaMeR | verified end to end |
| FlowHMR reconstruction, static and VGGT-estimated camera | verified end to end |
| Export: BVH, FBX, VMD, character retargeting, Blender project | works; Blender and ffmpeg from `PATH` |
| Contact and foot-lock correction | works (native module built for Linux) |
| GVHMR | documented and weight-listed; **not verified on this platform** |
| MAMMA, PromptHMR, GEM-X | **unavailable** — their setup scripts build Windows C++/CUDA modules |
| PEAR live preview, PEAR camera align | **unavailable** — the pinned `kornia_rs` wheel is `cp310-win_amd64` |
| SAM 3.1 tracker | **unavailable** — `Setup_SAM31.cmd` prepares a Windows overlay |
| Motion Correction | works on Python 3.10 and 3.12 (`*.so` shipped) |

Run `./install.sh --check` for the live state rather than trusting this table on
another machine.

## 4. Measured performance (reference machine)

Radeon RX 9060 XT (`gfx1200`, 16 GB), ROCm 7.1, 271-frame 1280x720 clip:

| Stage | Time | Peak VRAM |
|---|---|---|
| `exmr_preprocess` | ≈ 1.2 s/frame end to end (0.73 s/frame inference) | 5.68 GiB |
| `exmr_features` | 226 s | 5.22 GiB |
| `exmr` fitting | ≈ 30 s | 0.83 GiB |
| `flowhmr` (163 frames) | 47.8 s | 1.92 GiB |
| `flow_camera`, 7 keyframes | 51 s | 8.52 GiB |
| `flow_camera`, 82 keyframes | 66 s | 9.38 GiB |

An NVIDIA Quadro K1200 (Maxwell, 4 GB) on the same host cannot run any of it: no
current torch targets `sm_50`. The figure above is what a supported card buys.

## 5. Known behavioural limits

Inherited from the pipelines, not from the port; they matter when judging output.

* **FlowHMR world XZ drift.** A performer who stays in place still accumulates
  several metres of horizontal root travel (measured 5.5–5.7 m over a 5.4 s
  clip), while root *height* stays plausible. Use root Y, rotation and
  camera-space motion for blocking, not world XZ.
* **VGGT focal estimate.** On an upscaled or cropped clip the estimated focal
  length can be ~1.6x the apparent one, which under-reads camera yaw. Denser
  sampling does not fix it; `camera_interval = 30` is the practical choice.
* **Moving-camera needs VGGT-Omega**, a gated checkpoint. With a locked-off shot
  you can skip it entirely with `camera_interval = -1`.

## 6. Rebuilding the native motion-correction module

The shipped `_motion_correction.cpython-{310,312}-x86_64-linux-gnu.so` are built
from `third_party/KimodoMotionCorrection`. `developer-build/motion-correction/`
holds the Windows build script and README; on Linux the equivalent is a plain
extension build against the runtime's NumPy headers, with the sources in that
folder. Rebuild when you change interpreter versions, and place the result in
`third_party/KimodoMotionCorrection/bin/` next to the existing files.
