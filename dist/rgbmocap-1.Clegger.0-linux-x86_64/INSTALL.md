# RGB MoCap — Linux installation

This archive is the RGB MoCap source release for Linux x86_64: the application,
its pinned dependency specifications, the installer that builds its runtimes, and
the product documentation. **Model weights are not in this archive** — they are
listed in [MODELS.md](MODELS.md) with sizes, checksums and sources, because their
licences differ from the application's and several require an account.

| | |
|---|---|
| Product | RGB MoCap 1.Clegger.0 — video to editable human motion, on Linux |
| Platform | Linux x86_64 (glibc), X11/Wayland desktop for the GUI |
| Application licence | MIT — see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) |
| Archive | source + documentation only: no runtimes, no weights, no projects |
| Runtime size | ≈ 47 GB after `./install.sh` (shared 14, ExMR 18, FlowHMR overlay 15, HTD 11 MB) |
| Weights | ≈ 15 GiB for ExMR, ≈ 12 GiB for FlowHMR (≈ 22 GiB together, sharing the tracker and hand models), ≈ 51 GiB for every pipeline in the registry |

## 1. Requirements

| Item | Detail |
|---|---|
| OS | Linux x86_64. Ubuntu 22.04+ / Debian 12+ or equivalent; glibc 2.35+ |
| Python | none to install — `uv` fetches the pinned CPython 3.10 and 3.12 builds |
| `uv` | required: <https://docs.astral.sh/uv/getting-started/installation/> |
| GPU, NVIDIA | driver 550+; `torch 2.7.1+cu128` (ExMR 2.8.0+cu128) is installed from the cu128 index |
| GPU, AMD | ROCm 7.1; validated on `gfx1200` (Radeon RX 9060 XT, 16 GB). Other ROCm 7.1 targets should work; `torch 2.10.0+rocm7.1` |
| GPU, none | `--torch-backend cpu` works for the GUI, tracking and export; reconstruction is impractically slow |
| VRAM | 8 GB usable for ExMR and FlowHMR at 720p; 12 GB+ recommended |
| RAM | 16 GB minimum, 32 GB recommended. New projects live in a RAM work root (see §5) |
| Disk | ≈ 70 GB free for runtimes plus the ExMR/FlowHMR weights |
| `ffmpeg` | on `PATH` — video decode, frame extraction, preview encoding |
| Blender | 4.5+ on `PATH` — only for retargeting, `.blend` project export and bone streaming |

**Not usable:** NVIDIA Maxwell (compute 5.0, e.g. Quadro K1200). No current
PyTorch build targets `sm_50`; the app will fall back to CPU or fail to load the
models. This is an upstream limitation, not an installer defect.

## 2. Install

```bash
tar -xzf rgbmocap-1.Clegger.0-linux-x86_64.tar.gz
cd rgbmocap-1.Clegger.0-linux-x86_64

./install.sh --check     # prerequisites, GPU, disk, what is already present
./install.sh             # builds the runtimes, pins torch, verifies, fetches required source assets
./install.sh --check     # again: every profile should now report "present"
```

`install.sh` is idempotent and resumable: an existing runtime is reused, a missing
one is built. Useful options:

| Option | Effect |
|---|---|
| `--dry-run` | print every command it would run, change nothing |
| `--only shared` / `--only shared,exmr` … | build a subset (`flow` and `htd` overlay the `shared` runtime) |
| `--torch-backend rocm\|cu128\|cu126\|cu121\|cpu` | override GPU auto-detection |
| `--assets` / `--skip-assets` | fetch / skip the pinned third-party source assets (default: fetch) |

What it does, and why the steps matter:

1. **`runtime/`** — CPython 3.10 venv from `requirements/runtime-shared.txt`,
   which carries PySide6, OpenCV, NumPy/SciPy, `gdown` and the export stack. The
   `torch`/`torchvision` pins in that file are filtered out and installed from the
   vendor index instead.
2. **`runtime_exmr/`** — CPython 3.12 venv from `requirements/runtime-exmr.txt`.
   ExMR needs a different interpreter and a different NumPy, so it cannot share
   the base runtime.
3. **`runtime_flow/`**, **`runtime_htd/`** — overlays installed with `--target`
   and `--no-deps` on top of `runtime/`. Installing them with dependency
   resolution pulls a CUDA torch into the overlay, which then shadows the vendor
   torch in the base runtime and makes the app refuse to start a worker.
4. **torch pin** — `mocap/runtime_registry.py` records the validated torch
   version per profile; `activate()` refuses a mismatch. When you install a torch
   other than the shipped pin, `install.sh` rewrites that single value and records
   it in `install-receipt.json`. Nothing else in the app is edited.
5. **verification** — each profile is checked with the app's own
   `activate()`, which compares interpreter, package versions and import paths,
   then imports the packages that profile exists for.

## 3. Model files (not included)

The app's **Model Manager** (Tools → Model Manager) is the supported way to
install weights. It reports every row as *Ready* or *Missing*, downloads the
public files with checksum verification, and **Import** registers a file you
obtained yourself.

* **50 of the 64 registry entries download automatically** (Hugging Face, GitHub
  releases, a public Google Drive folder).
* **14 must be obtained by hand** because they sit behind registration or a gated
  repository: SMPL-X, SMPL, SMPL-H, MANO, HaMeR, SAM 3D Body (3 files),
  VGGT-Omega 512. [MODELS.md](MODELS.md) lists each one with its source page and
  the file to select; the in-app rows carry the same steps.

Every file lands under `models/` in this folder, keyed by the path in
[MODELS.md](MODELS.md). Keep that directory on disk: the app puts everything
transient in RAM, but weights stay where they are installed. A file without the
`.receipt.json` sidecar that Model Manager writes is treated as missing, so
copying a weight in by hand is not enough — use **Import**.

`./install.sh --assets` fetches the 25 small source-tree assets pinned in
`installer/external-assets.json` (joint regressors, a mean-shape NPZ and similar
files that upstream repositories ship next to their code). They are not model
weights and are verified against their SHA-256.

## 4. Launch

```bash
./rgbomap                                  # GUI
./rgbomap --video /path/to/clip.mp4         # open a clip
QT_QPA_PLATFORM=offscreen ./rgbomap         # headless
```

`rgbomap` sets `RGB_MOCAP_MANAGED=1`, which is what makes the app launch its
workers with the frozen runtimes instead of a developer layout. Session output
goes to `/dev/shm/rgb-mocap-<uid>/logs/mocap_gui.log` (override with
`RGB_MOCAP_LAUNCH_LOG`). A desktop shortcut should point at this script, not at
`app.py`.

Optional environment variables:

| Variable | Purpose |
|---|---|
| `RGB_MOCAP_MODELS` | weight library somewhere other than `<install>/models` |
| `RGB_MOCAP_TMPFS` | work root override; `off` keeps projects on disk |
| `RGB_MOCAP_DATA` | data root when the tmpfs work root is disabled |
| `RGB_MOCAP_TORCH_BACKEND` | default `--torch-backend` for `install.sh` |

## 5. Where your data goes

New projects, caches and temporary files are written to a **tmpfs work root**
(`/dev/shm/rgb-mocap-<uid>`, or `$XDG_RUNTIME_DIR`): nothing transient touches the
installation drive and a crash cannot leave a half-written project behind. Work
becomes durable when you save a project; `File → Save Project` copies it to the
folder you choose. The work root is lost on reboot, so save before you log out.
Set `RGB_MOCAP_TMPFS=off` to write to `<install>/projects` instead.

## 6. Troubleshooting

| Message / symptom | Cause and fix |
|---|---|
| `flow runtime is missing. Run Setup to repair this installation.` | `runtime_flow/` absent → `./install.sh --only shared,flow` |
| `Incompatible torch in flow. Run Setup to repair this installation.` | the overlay contains its own torch → `rm -rf runtime_flow/{torch,torchvision,triton,nvidia}*` and rebuild the overlay |
| `exmr runtime is missing …` | `./install.sh --only exmr` |
| a runtime fails verification at the end of `install.sh` | delete that folder (`runtime/`, `runtime_exmr/`, `runtime_flow/`, `runtime_htd/`) and re-run `./install.sh --only <profile>`; the traceback above the message names the missing or wrong package |
| `Motion Correction runtime is missing. Reinstall or rebuild the app.` | `third_party/KimodoMotionCorrection/bin/_motion_correction*.so` for your Python is absent; the archive ships cp310 and cp312 builds — check you are not on another interpreter |
| Model row stays *Missing* after copying a file | a file copied by hand has no receipt → use **Import** in that row |
| `Obtain this model from its official website, then import it.` | that entry has no automatic download; follow [MODELS.md](MODELS.md) |
| FlowHMR camera stage fails with a huge allocation | moving-camera estimation needs VGGT-Omega and much more VRAM; use a static camera (`camera_interval = -1`) or sample fewer keyframes (`30`) |
| GUI does not start on a headless box | `QT_QPA_PLATFORM=offscreen`, and install `libegl1`/`mesa` for a real display |
| Blender features fail | `blender` is not on `PATH` |

## 7. Updating and removing

Replace the source folder with a newer archive and reuse `models/` and
`install-receipt.json`; re-run `./install.sh` (it reuses verified runtimes) and
`./install.sh --check`. Projects saved outside this folder are unaffected.
Removing the installation is deleting the folder — nothing is written outside it
except the RAM work root.

## 8. Licensing and commercial use

The application code and this documentation are MIT-licensed, which permits
redistribution and sale. The third-party components **and every model weight**
keep their own licences; that is why they are not redistributed here. Before
selling or deploying, review [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and
each weight's terms:

* SMPL-X, SMPL and SMPL-H require registration and are licensed for
  non-commercial research by default; commercial use needs a separate licence
  from the MPI.
* MANO and HaMeR carry their own research licences.
* SAM 3D Body, VGGT-Omega, FlowHMR, ExMR and Sapiens2 are distributed under
  their repositories' terms; some are gated or research-only.
* Ultralytics YOLO weights are AGPL-3.0 — a commercial deployment that links
  them may have obligations to consider.

The installer downloads nothing except the pinned source assets in
`installer/external-assets.json`. Installing weights is the operator's decision
and responsibility, made in the app or by importing a file.

## 9. What is not in this archive

| Excluded | Why |
|---|---|
| `models/` weights | licences differ per model; documented in [MODELS.md](MODELS.md) |
| `runtime*/` environments | rebuilt by `./install.sh`; ≈ 47 GB of wheels |
| `projects/`, saved takes, caches | customer work, not product |
| demo videos and screenshots of captures | not part of the product; the upstream repository hosts its own sample clips |
| internal QA/Rigging records | delivery-process documents for one studio, not installation material |
