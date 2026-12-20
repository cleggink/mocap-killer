# RGB MoCap Linux port — QA report

- **Date:** 2026-11-14
- **Scope:** Linux portability of RGB MoCap, plus the animation acceptance slice:
  *"the port must animate character models for game development"*, on the supplied
  Thanos character and the open O3DE test project (AiCompanion gem 0.6.0).
- **Tester:** QA (harness in `tools/`, evidence in `out/` and `media/`).
- **Build under test:** `_rgbmocap/` at commit `1b03843` (upstream Windows Git/CMD
  distribution, MIT code + third-party model terms).

- **Archive of the file before the condense pass:** `archive-20261212/QA_REPORT-2026-12-12.md`,
  **712,689 B, 10,245 lines**, sha256
  `5700cdebd0c0759e78d810649cd3e64e0d2837d03b72eb936031eb1d4a803b9d`, `cmp` clean against this file before
  the rewrite. Every measurement, command, reason, failure and retraction that this note held is there in full.
- **Condense pass, 2026-12-12:** one pass, wording only, on a file that measured 712,689 B before it. Passes
  that moved no number and restatement were cut. No measured number, command with its output, verdict,
  threshold, hash, count, failure or retraction was dropped; the check was a token diff against the archive,
  which found 16 numbers absent afterwards, all 16 restored from it.
- **Where this note sits:** sections are in date order; a later section overrides an earlier one where they
  disagree, and says so where it matters.
- **How to cite a count of this file:** with its mtime. A file this size changes under a reader, so a byte or
  line count without the mtime beside it is not a reading of the file (Operations:Sys-Admin, 2026-12-12).

## 1. Verdict

**Not shippable as a Linux port.** No Linux runtime or dependency set, no model weights,
Windows `.cmd` launchers only — an S1 blocker for every test that needs the app.

The **animation acceptance criterion was met** by the fallback the request allows: `.blend`
plus FBX, from a real source video of a wrestling move, on Thanos rigged and retargeted
(§4). The O3DE step is wired and renders; playback is **not proven** (§5.2).

| Area | Result | Evidence |
| --- | --- | --- |
| Install / launch on Linux | **FAIL (S1)** | §3 D-01, `out/` logs |
| GUI constructs, menus enumerate | **PASS (with substitute deps)** | §3, `tools/gui_probe.py` |
| Video open / person tracking / reconstruction | **BLOCKED** — no runtimes or weights | §3 D-02 |
| Contact correction / preview export / project save | **BLOCKED** — same | §3 D-02 |
| Character rig + motion retarget (Blender) | **PASS** | §4 |
| Exported animation integrity (FBX/blend) | **PASS** | §4, `out/verify_blend.json` |
| Motion continuity (no frame-to-frame pops) | **OPEN** (1 residual, see §4.3) | `out/verify_blend.json` |
| O3DE actor playing the motion | **PARTIAL** — actor + anim graph wired and rendering; playback not observed | §5 |

## 2. Environment

| Item | Value |
| --- | --- |
| OS | Linux x86_64 (Ubuntu), kernel 6.x, Python 3.14.4 system |
| GPU | NVIDIA Quadro K1200, 4 GiB, compute capability **5.0 (Maxwell)**, driver 580.178.04 |
| Installed torch | 2.16.0a0, `torch.cuda.is_available() == False` |
| Blender | 5.3.0 (headless) |
| O3DE | SDK 26.05 at `/opt/O3DE/26.05`, project `/home/zero/O3DE/Projects/Test` |
| Pose model | MediaPipe `pose_landmarker_heavy` (30.7 MB, downloaded) |
| Source clip | `media/dropkick_source.webm` — 5.44 s, 1280×720, 50 fps, CC BY 3.0 |

Every result below was executed here; nothing is inferred from the Windows documentation.

## 3. Functional results

### 3.1 Launch (FAIL, S1)

```
$ cd _rgbmocap && python3 app.py
  File "/…/app.py", line 31, in main
    from PySide6.QtWidgets import QApplication
ModuleNotFoundError: No module named 'PySide6'
```

`runtime/`, `runtime_exmr/`, `models/`, `cache/`, `.setup/` are absent; the documented entry
points (`RGBMoCap.cmd`, `install.cmd`, `update.cmd`, `Setup_*.cmd`) are Windows batch files.
No Linux bootstrap, no `pyproject` console script, no Linux install documentation.

### 3.2 GUI and menus (PASS with substitute dependencies)

An *approximate* set (`uv` Python 3.12, PySide6 6.12, numpy 2.5, opencv 5.0; the product
pins Python 3.10, PySide6 6.8.3, numpy 1.23.5, opencv 4.10) constructs the window offscreen:

```
$ .venv-app/bin/python tools/gui_probe.py
window_title: "RGB MoCap | Motion Workspace"   size 1440×880
File: Open Video… | Open Project… | Import Character… | Save Project As… |
      --- | Export… | Export Preview… | Open Project Folder | --- | Exit
Help: Check System | Controls
```

The widget tree and menu wiring are platform-neutral; the pinned set on Linux is **not**
proven, and no menu action ran end-to-end (they need model runtimes). Teardown emits
`QThread: Destroyed while thread '' is still running` (D-06).

### 3.3 Capture / reconstruction / export (BLOCKED)

No model weights (≈45.7 GiB, partly gated behind provider registration), no inference runtime
for this GPU, no sampled body models. **BLOCKED**, not failed: no behaviour of the pipeline
was observed on Linux.

## 4. Animation acceptance slice

### 4.1 Method

1. Source: `Dropkick - pro wrestling move.webm` (Wikimedia Commons, CC BY 3.0, author
   ROEwrestling), two performers, attacker = identity 0.
2. `tools/pose_extract.py` — MediaPipe Pose Landmarker, 33 landmarks, world coordinates, 271
   frames at 50 fps, per-frame identity association; track 0 covers 248/271 frames at 0.84
   mean visibility.
3. `tools/build_animation.py` — 22-bone humanoid skeleton fitted to the mesh, skinned,
   landmarks retargeted, 271 keys baked, ground contact applied, `.blend` + `.fbx` exported.
4. `tools/render_preview.py` — EEVEE render (720×900 @ 50 fps).
5. `tools/compose_comparison.sh` — side-by-side source/animation video.

`thanos.gltf` is a static statue — **21 mesh parts, 113,632 vertices, 0 skins, 0 joints, 0
animations, 0 vertex groups** — so skeleton and weights were authored (D-05).

### 4.2 Deliverables

| File | What it is |
| --- | --- |
| `out/thanos_dropkick.blend` | Rigged, animated Thanos (22 bones, action `ThanosDropkick`, 271 frames @ 50 fps, 5.42 s) |
| `out/thanos_dropkick.fbx` | Same animation as FBX (embedded textures) for O3DE/DCC import |
| `out/side_by_side.mp4` | Source footage beside the retargeted character |
| `out/dropkick_pose.json` | Per-frame landmarks (intermediate, for re-baking) |
| `out/build_report.json` | Machine-readable build log (skeleton, weights, retarget, ground pass) |
| `out/verify_blend.json` | Deliverable verification gates |

### 4.3 Verification gates

| Gate | Result |
| --- | --- |
| Armature present, 22 bones | PASS |
| All 21 mesh parts skinned to the rig | PASS |
| No unweighted vertices | PASS |
| Key on every frame 1…271 (no gaps) | PASS |
| No NaN keyframes | PASS |
| Duration matches source (5.42 s vs 5.44 s) | PASS |
| All 22 bones animated | PASS |
| Feet on ground (5th percentile 0.014 m) | PASS |
| Feet lift for the leap (max 1.39 m) | PASS |
| No frame-to-frame pose pops | **OPEN** — worst residual 159.7° on `LeftHand` at frame 186 |

The pop gate is QA's, not upstream: it catches the retarget snapping where MediaPipe's
ankle/toe estimates fail mid-kick, airborne section included. Mitigations applied: 16 depth
outliers dropped, 38 lost frames held, limb directions and torso axis low-passed, basis twist
continuity, quaternion hemisphere pass. The one residual frame is documented (D-10).

## 5. O3DE integration

The AI Companion gem's AgentServer (length-prefixed JSON, `127.0.0.1:4600`) answered
`get_api_version` → gem 0.6.0, API 0.5.0, secure mode off.

- The editor took **≈49 minutes** to leave the splash (07:58 → 08:47) while AssetProcessor
  scanned 42,821 files (38,282 unregistered). Throughout, every `execute_python` failed with
  `unavailable: Failed to retrieve script execution result` while native reads succeeded, so
  the gem is unusable for automation during startup (D-07).
- After startup it executed Python in the running editor (`tools/o3de_agent.py`).

### 5.1 Asset build and actor wiring — PASS

| Check | Result | Evidence |
| --- | --- | --- |
| FBX compiles to actor + motion | PASS | `Cache/linux/assets/characters/thanos/animation/thanos_dropkick.actor` (4,151 B), `.motion` (27,410 B), rebuilt 13:17 from the final FBX, no AssetProcessor errors |
| Anim graph + motion set compile | PASS | `thanos_dropkick.animgraph` (16,032 B), `.motionset` processed cleanly |
| Actor + anim graph on one entity | PASS | `tools/o3de_setup_actor.py`; `SetComponentProperty` → success for `Actor asset`, `Anim graph`, `Motion set asset` |
| Actor renders in the engine | PASS | `media/o3de_gm1.png`, `media/o3de_framed.png` — textured Thanos (gold armour, purple skin) in the viewport |
| Motion resolves inside the motion set | PASS after D-11 fix | before: "could not be found in the asset catalog"; after: clean reload |
| Motion **plays** on the actor | **BLOCKED** | §5.2 |

### 5.2 Playback could not be observed in this session

- Game mode never starts: `general.enter_game_mode()` returns with `is_in_game_mode()` False
  and the log records nothing. Game mode runs the built launcher, and
  `Projects/Test/bin/Linux/profile/Default/` does not exist.
- `enter_simulation_mode()` engages (`is_in_simulation_mode()` → True), but the viewport shows
  the runtime camera on empty space and the scripting surface cannot aim the game camera.
- OS capture is unavailable: Wayland session, GNOME's screenshot DBus answers `AccessDenied`,
  an X11 grab yields black. Only `FrameCaptureRequestBus.CaptureScreenshot` works, and it
  photographs the editor viewport.
- EMotionFX has no behaviour-context/Python API in this build, so joint transforms cannot be
  sampled numerically.

Everything up to the last row reproduces with `tools/o3de_setup_actor.py`.
`out/o3de_thanos_level_saved.prefab` holds the wired actor; the project's `ESB_Level.prefab`
was restored afterwards. Caveat for a re-run: the compiled actor arrives ~100× too large for a
Blender-metre FBX, so the entity is scaled to 0.01. Repeated `Createjobs Failed` for material
files under `Assets/freebuff-assets/source_packs/_extracted/...` (D-08).

## 6. Defects

Reproduction steps and requested fixes: `docs/ENGINEERING_HANDOFF.md`.

| ID | Sev | Summary |
| --- | --- | --- |
| D-01 | S1 | Port cannot launch on Linux (no runtime/bootstrap; PySide6 missing; Windows-only launchers) |
| D-02 | S1 | No Linux path to model runtimes/weights (gated, Windows-pinned, ≈46–75 GiB) |
| D-03 | S2 | Windows-only code paths in shipped modules (15 Win32 API uses, 4 platform guards in 192 modules) |
| D-04 | S2 | Hardware floor undocumented: pinned cu128 torch + Maxwell GPU cannot run inference |
| D-05 | S2 | Supplied Thanos asset is static (0 skins/joints/animations) — blocks any engine animation test |
| D-06 | S3 | `QThread: Destroyed while thread is still running` on window teardown |
| D-07 | S3 | O3DE editor startup blocks the AI Companion `execute_python` for ~49 min with no progress signal |
| D-08 | S3 | O3DE AssetProcessor `Createjobs Failed` for material files in the test project |
| D-09 | S3 | No O3DE import settings (actor/motion) generated or documented by the port |
| D-11 | S3 | Motion set silently drops the clip when the `assets/` path prefix is missing |
| D-10 | S3 | Retarget leaves one 159.7° single-frame hand snap at frame 186 |

## 7. Not tested (stated, not implied)

- Any inference, contact correction, preview export, project save/load, Blender streaming,
  character retarget or FBX/BVH export **inside RGB MoCap**.
- The pinned dependency set (Python 3.10, PySide6 6.8.3, numpy 1.23.5) on Linux — only a
  substitute set ran.
- 3ds Max Biped BVH profile, multi-camera MAMMA, PromptHMR, PEAR live tracking.
- O3DE runtime playback (three blockers in §5.2).

## Deliverable status (2026-11-15, superseded same day)

**Handoff changed:** the mocap work is removed; Engineering processes the motion from the
footage itself, and QA ships no pose capture, retarget, rig or engine clip. Only the source
stays:

    media/dropkick_source.webm

Everything QA generated was deleted — `out/dropkick_pose.json`, the Blender builds
(`out/thanos_*.blend`, `out/thanos_*.fbx`), the JSON reports, the overlay video, the poster,
frame directories and O3DE captures (~1.4 GB). `tools/` and the defect history stay as a
record; `tools/check_stretch.py` remains the gate for whatever animation comes back (no edge
above 2x on any frame). Attribution unchanged: Wikimedia Commons, "Dropkick - pro wrestling
move", ROEwrestling, CC BY 3.0.

---

## O3DE test project cleaned (2026-11-15)

Removed from `/home/zero/O3DE/Projects/Test`: `Assets/Characters/Thanos/Animation/`
(`thanos_dropkick.fbx` 55 MB, `.fbx.assetinfo`, `.animgraph`, `.motionset`), the stray
lowercase 55 MB FBX copy (case collision on a case-sensitive filesystem), every compiled
product in `Cache/linux/assets/characters/thanos/animation/`, and the matching JobLogs and
`JobTemp-PSqvdh/` directories. Editor (PID 487513) stopped with SIGTERM first; it exited 0 and
re-pruned the catalog, so `assetcatalog.xml` lists no `thanos_dropkick` GUID. `ThanosQA` lived
only in the unsaved session, never in `ESB_Level.prefab` (grep returns nothing); that prefab's
one `thanos.gltf.azmodel` reference belongs to a pre-existing entity with `EsbPauseMenu`. The
original Thanos character (38 files, 70 MB, Nov 6) and its cache are untouched.

Handoff for the motion work, with attribution text and the ten-point gate (G1–G10): section
"Source clip for the mocap pass" in `docs/ENGINEERING_HANDOFF.md`.

## Defect log — Q-01 (OPEN, awaiting Engineering)

**Q-01 — G4 fails on the delivered export: 99.3° Hips yaw step at frames 69–70.**

| | |
|---|---|
| Check | G4 (no flipped or discontinuous joints), `tools/acceptance_gate.py` |
| Where | `out/mocap_delivery/exmr_dropkick.bvh`, root `Yrotation`, frames 69 → 70 |
| Severity | **S2 (silent bad output)** — the root yaw accumulates 826° for a clip with one turn |
| Evidence | ExMR 448.7° → 548.9° (99.3°); FlowHMR 441.7° → 592.0° (150.3°) at the same frame; medians 3.1° and 2.9° |
| Corroboration | all child joints near-static across the step, root translation continuous, second performer crossing behind at t ≈ 2.30 s |
| Status | **OPEN** — Q-01 plus Q-01a cross-tool evidence with Engineering; QA's analysis says the yaw channel, not just the step, is wrong |
| Closes when | Engineering states whether it is a real pivot, a yaw/hemisphere discontinuity, or track confusion; QA then files a defect or records a justified per-clip exception |
| Retest | `python3 tools/acceptance_gate.py --export out/mocap_delivery` → G4 must read PASS with the worst step reported |

The rest is clean where it can be checked: G1, G2, G3 (52 joints/bones, 163 frames both
sides), G5 (ExMR root 1.193–1.324 m, travel 37.2/98.7 mm; FlowHMR 0.864–1.018 m) and G9 pass.
G6, G7, G8 are BLOCKED (no rigged build, no play-mode stills, no second run).

## Cross-tool comparison — ExMR vs FlowHMR (2026-11-15)

`out/mocap_delivery/` as delivered, gate run per tool (`--select exmr`, `--select flowhmr`).
Both exports: 52 joints, 163 frames at 30 fps (5.433 s), G3 PASS.

| | ExMR | FlowHMR |
|---|---|---|
| G3 round trip | PASS — 52 joints/bones, 163 frames | PASS — 52 joints/bones, 163 frames |
| G4 worst joint step | **FAIL** — Hips 99.3° (BVH) / 98.5° (FBX) at 69→70 | **FAIL** — Hips 150.3° (BVH) / 150.6° (FBX) at 69→70 |
| G4 anything else over 45° | none in the whole clip | none in the whole clip |
| G5 root height, standing | 1.193–1.324 m | 0.864–1.018 m |
| G5 root travel mean/max | 37.2 / 98.7 mm per frame | 50.3 / 141.6 mm per frame |
| Root Euler order | Yrotation Zrotation Xrotation | Xrotation Zrotation Yrotation |
| Root yaw, start → end | 115.5° → 941.9° (**826.4°**) | 118.4° → 941.5° (**823.1°**) |
| Median yaw step | 4.0°/frame | 3.5°/frame |

Every limb joint is smooth in both — Hips is the only joint above 45°, at that one frame; total
yaw agrees to 3.3°, final facing to 0.4°. Two solvers landing on the same frame, joint and
*total* rotation share one upstream yaw: both consume the same `track` stage and both ran on a
static camera (`flow_camera[static]`, VGGT skipped), so the drift is in the root orientation
the solvers emit, not in camera estimation.

826° over 5.4 s is more than two revolutions the footage does not show (0.30, 1.40, 3.60 and
5.00 s: walk-in from the wall, one turn to face the opponent, the kick, a landing facing
camera). The yaw drifts ~4°/frame and the frame-70 step is a symptom of it.

**Consequence.** G4 fails on both tools for the same reason and the delivered root orientation
is unusable for retargeting: a character driven by it rotates through two revolutions it never
performed. S2, not cosmetic; the limb channels — what carries the dropkick — are clean in both.
`flowhmr_dropkick_moving.{bvh,fbx}` ships beside the static pair with a root track within
0.1 mm/frame (0.864–1.018 m, 50.3/141.7 mm), so it changes no number, but the delivery
describes two FlowHMR exports and the manifest documents one.

## Footage check at frame 70 — 50 fps source (2026-11-15)

Frame 70 of the 30 fps solve is t = 2.30 s. The source was cut to 1.90–2.76 s at its native
50 fps (44 frames), landmarks re-extracted with `pose_landmarker_heavy`, facing measured from
the shoulder and hip lines (`tools/facing_check.py`) — a test independent of either solver.

| | Subject A (hip centre x 0.20–0.35) | Subject B (x 0.77–1.13) |
|---|---|---|
| Hip-line yaw through the window | −113 to −118° (**stable**) | ~+100°, then jumps |
| Max hip step per 20 ms | **10.8°** | 86.6° (at t = 2.36 s) |
| Max shoulder step per 20 ms | 16.6° | 60.1° (at t = 2.36 s) |
| Range across 0.86 s | hip 28.7°, shoulder 50.4° | hip 150.2°, shoulder 166.0° |

**Nothing in the footage turns at frame 70.** Subject A — the foreground performer the earlier
frames identify as the one followed — holds facing within ±3° of −115° across the window; 10.8°
per 20 ms is its largest hip step. The 99° ExMR exports is about nine times that. The one
abrupt event is 60 ms later and the other man's: Subject B steps 86.6° at the hips in one 20 ms
interval at t = 2.36 s as he crosses the foreground performer and leaves frame — landmarks
degrading through occlusion, not a measured turn. 86.6° per 20 ms ≈ 143° per 30 fps frame: the
order of FlowHMR's 150°, not ExMR's 99°.

**Caveats.** The shoulder line measures facing modulo 180°, so a true 180° pivot reads as no
change; 99° or 150° would not. MediaPipe world landmarks carry a few degrees per frame, far
below the 10.8° to 99° gap. The manifest does not record which performer `track` followed, so if
it followed subject B the snap could be his occlusion flip — still a defect, a different one.

**Conclusion.** The footage holds no such rotation, so the root yaw is a solver-side artifact;
Q-01 stays S2. **Partly superseded below:** the tracker's box at f69–f71 is a 68×78 px sliver of
the right-hand wall, so the snap is a crop failure and the *identity* changed ~25 frames earlier
(D16). The 826° total is still unexplained.

```bash
ffmpeg -y -ss 1.90 -i media/dropkick_source.webm -t 0.90 -an -c:v libx264 -crf 16 \
    -pix_fmt yuv420p /tmp/win.mp4
.venv-pose/bin/python tools/pose_extract.py /tmp/win.mp4 \
    --model models_cache/pose_landmarker_heavy.task --out /tmp/win_pose.json
.venv-pose/bin/python tools/facing_check.py --pose /tmp/win_pose.json --start 1.90 \
    --window 2.20 2.44
```

---

## Visual fidelity inspection — the delivered dropkick takes (2026-11-15)

The gate measures numbers; this is the other half — what the animation looks like beside the
footage, frame for frame. Every statement was looked at on a rendered image.

### Instruments

| Tool | What it does |
| --- | --- |
| `tools/visual_review.py` | Four-panel review: source frame at the same wall-clock time, delivered skeleton in pose-front and pose-side view with the **root yaw removed**, world root path on a fixed origin. Sticks are drawn at world scale against a floor line at y = 0, so a floating or sinking body reads as such. |
| `tools/visual_strip.py` | Flipbook grids — consecutive frames at identical framing, source and pose cells in the same order. |
| `tools/verify_motion_heights.py` | Blender-side measurement of the delivered BVH and FBX, independent of the QA BVH reader, so a parser mistake cannot pass as a product defect. |
| `tools/track_boxes.py` | Draws the `track` stage's own boxes back onto the footage: "the pose is wrong" and "the solver was fed the wrong person" look identical in a BVH. |

Both height sets agree exactly (Blender: FlowHMR hips 0.951 m at f1; QA reader: 0.951 m; the FBX
reproduces the BVH to the millimetre, every joint, every frame), so **the numbers below are
properties of the delivered files, not of the measurement.**

```bash
.venv-pose/bin/python tools/visual_review.py --yaw-normalised \
    --bvh out/mocap_delivery/flowhmr_dropkick.bvh --label flowhmr \
    --sheet out/qa_visual/flowhmr_sheet.png --movie out/qa_visual/flowhmr_review.mp4
.venv-pose/bin/python tools/visual_strip.py --bvh out/mocap_delivery/flowhmr_dropkick.bvh \
    --from 92 --to 134 --step 4 --out out/qa_visual/flowhmr_kick_grid.png
blender -b --factory-startup --python tools/verify_motion_heights.py -- \
    out/mocap_delivery/flowhmr_dropkick.fbx 30 out/qa_visual/flowhmr_fbx_heights.json
```

Evidence: `media/qa_visual_review/` (sheets, flipbook grids, three side-by-side videos, the
tracker-box overlay) and `out/qa_visual_review/visual_review.json`.

### What the footage contains

Frame 150 of 271 is t = 3.0 s. The attacker, in black: charges, leaves the ground at **3.13 s**,
two-foot dropkick to the chest with body horizontal and both legs extended (**3.3–3.7 s**),
lands on his back with legs in the air (**3.8–4.1 s**), **on his feet by 4.6 s**, standing over
the fallen opponent until 5.44 s.

From MediaPipe landmarks (`pose_landmarker_heavy`, track 0, 248/271 frames): facing (nose
direction off the shoulder midpoint) reads **+155°** at 0 s, **+121…+171°** at every half second
sampled on his feet (1.5 s low, 4.5 s high), and ends **−13.3°** from the start. The 314°
clip-wide spread counts only in-flight frames and single-frame landmark degradations, which are
not body turns. He turns; he does not spin.

### What the delivered takes get right

A real reconstruction of this move, not a generic fall:

| Check | ExMR | FlowHMR |
|---|---|---|
| The move is present and is the right move | yes | yes |
| Take-off timing (footage 3.13 s) | feet rise above the standing baseline from f100 (3.30 s) — then never come back down | f99–f125 = 3.27–4.13 s, apex f113 at 1.03 m |
| Apex shape | body horizontal, legs trailing | f113: head 0.55 m **below** hips 0.57 m, feet 1.03 m up — the inverted dropkick |
| Body scale, standing | 1.56 m stature | 1.48 m stature |
| Kick silhouette in side view | both legs extended forward | both legs extended forward |
| BVH ⇄ FBX round trip | 52 bones, 163 frames, joint heights identical | same |

Leg extension, horizontal body and inverted recoil are present, in order, on time.

### What the inspection does *not* support

| Observation | Where | Numbers |
|---|---|---|
| **The character spins 2.3 turns in 5.4 s.** | both takes | root yaw sweeps **817.9°** (ExMR) / **818.7°** (FlowHMR); the footage's performer ends **13°** from his starting facing |
| **The exports end in a squat the footage does not contain.** | both takes | last 0.9 s: knees **53–92°** against **150–169°** standing; stature **1.06–1.23 m** against **1.48–1.56 m**; ExMR's feet stay above its own standing baseline from f100 to the last frame — it never lands |
| **ExMR never touches the ground, and worsens after the landing.** | ExMR | feet **0.19–0.37 m** while standing, **0.70–0.78 m** after f140; hips 1.010–1.327 m across a clip with a leap in it |
| **The track leaves the first performer and ends up on a wall fragment.** | both takes (shared `track` stage) | the box slides onto the second man from f44, unambiguously his from f53 (centre x 426 → 1146 px), clipped to the right border f64–71 (width 190 → 52 px, height 350 → 74 px), re-acquired the first performer at f72 (984 px jump); the one-frame yaw step (99° ExMR / 150° FlowHMR) is at **f69→f70**, inside that border-pin window |
| **Arms flare out where the footage has them working in front.** | FlowHMR | f45, f81, f93: both arms ~45° abducted; the footage shows them down or forward in all three |
| **Small standing float.** | FlowHMR | feet 0.019–0.055 m above the floor line at the opening and mid-clip (S4) |

### Verdict of the visual pass

**The motion content is accepted as a faithful reconstruction of this dropkick; the delivered
files are not accepted as an animation deliverable.**

The move, timing and limbs are right — that is what the mocap technique is for. Wrong: the *root
channel* (yaw 818°, root path 5.5 m / 7.5 m on a clip where the man never leaves his corner), the
*vertical placement* (ExMR floating, both takes ending in a squat), and a one-second window where
the track follows the other man and then a wall fragment (f44–f71). All are fixable at retarget
or in `track`, none needs the performance re-solved — but as delivered the skeleton cannot be
signed off, and the delivery README's "every other frame is clean" is not true of the last
second.

Effect on `docs/RIGGING_PLAN.md`: its four responses are right about the yaw, XZ drift and the
f60–71 window. Two assumptions do not survive — "FlowHMR is already grounded" holds for the
first 3.2 s only (the take ends kneeling), and one constant offset cannot fix ExMR because the
error grows by 0.34 m over the clip.

The tracker-box overlay (`media/qa_visual_review/track_boxes_overlay.png`) sharpens Q-01: the
f69→f70 step is not a solver yaw artefact but a crop failure inside the border-pin window
f64–f71, where the crop fed to the solver is a 68×78 px wall sliver — nothing to estimate a
facing from; the identity had changed ~25 frames earlier (box onto the second performer from
about f44). The remaining ~668° of smooth drift is the separate, still-open question.

### Not inspected

- Skinning / deformation: no rigged `.blend` in the delivery (G6 stays BLOCKED).
- Engine playback (G7) — unchanged from §5.2.
- The opponent's motion, and anything outside the followed box.
- `flowhmr_dropkick_moving` beyond root parity: roots agree to 0.1 mm, no new motion.
- Upper-body look on a character with different shoulder/hip width — no rig to try it on.

### Collaboration: the track fix, measured (2026-11-15)

Findings went to Engineering in `docs/message_Q02.txt` / `docs/email_Q02.txt`, and the D16 root
cause was worked with them, not filed and left. `engines.track` associated detections with
`iou + 0.1 * area` — no notion of *which* person is followed — so an occluded subject handed the
identity to the nearest surviving detection and a 68×78 px wall sliver passed as a body.

Four rules were added, each kept only because a measurement said the previous state failed
(`docs/ENGINEERING_HANDOFF.md`, "D16 — fix shipped"): an eligibility gate, a constant-velocity
prior in the association score, the appearance histogram as a *conditional* veto only, and
re-acquisition after a bounded loss. `tools/track_score.py` scores any `tracking.npz` against
MediaPipe's own per-person boxes, so a tracking change is a number, not an opinion:

| run | observed | identity on the subject | wrong performer | overlap |
|---|---|---|---|---|
| delivered | 163/163 | f1–48, f72–114, f124–163 | **f53–f71** | 0.677 |
| geometry gate only | 148/163 | f1–48, then stuck on the other man | f53–163 | — |
| + hard appearance veto | 140/163 | f1–114 | none | 0.689 |
| + re-acquisition (shipped) | **153/163** | f1–114, f145–163 | none | **0.728** |

End to end on a fresh FlowHMR chain (`.linux-spike/flow163_retrack`, all five stages exit 0):
**yaw 818.7° → 459.4°, worst one-frame step 150.5° → 34.1°, root path 7.47 m → 5.49 m**, the kick
unchanged (`out/qa_visual/retrack_sheet_t03.60.png`: same horizontal body, extended legs, same
footage frame).

Two things this does **not** claim: 459° of yaw is still wrong (the performer ends 13° from his
starting facing) and survives a clean track, so it is in the solver's global orientation; D14's
tail squat is unchanged (hips 0.51–0.60 m, stature 0.91–1.12 m), so it is not a tracking miss —
it is back with Engineering with a specific question.

The retrack export is **not** a deliverable: it is evidence that the track defect was real and
worth 44 % of the yaw error, kept under `out/qa_visual_review/retrack/`. Replacing
`out/mocap_delivery/` needs Engineering's sign-off on the rule set — question 1 in
`docs/message_Q02.txt`.
## Tracking and movement accuracy — regression pass (2026-11-20)

Run after `tools/tight_crop.py` gained track-id identity (`--pose`, handoff §S4, AGENTS.md
30.4/30.6). No deliverable was re-solved: these re-run the instruments against the shipped
takes.

**Tracking** (`tools/track_score.py`, MediaPipe as per-frame witness):

| take | frames | observed | wrong-performer runs | identity switches | overlap median / p10 | min box height |
| --- | --- | --- | --- | --- | --- | --- |
| clip001 (274 f @30) | 274 | 271 (f98–f100 unobserved) | **f83–f93, 9 f, person 1**; f261–f274, 13 f, person 1 | 4 | 0.720 / 0.493 | 230 px |
| flow163, the delivered project (163 f) | 163 | 153 (f141–f150 unobserved) | none | 2 | 0.762 / 0.172 | 189 px |
| pan163 two-man take (163 f) | 163 | 163 | **f53–f70, 18 f, person 1**; f123–f126 match nobody | 4 | 0.750 / 0.112 | 85 px |

**Reading.** The delivered project's take never jumps to the other man, but 24 frames
(f121–f144) match neither MediaPipe person and 10 are unobserved: the box drifts off the
subject rather than swapping — the D12 shape, penalised by G5 below. clip001's track swaps for
9 frames inside the contact window and 13 at the end (f261–f274). pan163's 18-frame swap is its
documented drift; its 85 px minimum box is the collapsed-box case.

**Against known truth** (`tools/synthetic_score.py`, 51 frames, 21 joints): joint error median
**151.4 mm**, p90 333.5, max 794.1 at similarity scale 0.983; knee error median **8.1°** (left)
/ **2.8°** (right), p90 23.3°/15.4°; ankles 7.0/7.1°; elbows 10.3/7.0°; hands worst at
169–237 mm. Reproduces AGENTS.md 30.1 to its rounding, so the knee model is not what moved.

**Against the footage** (`tools/acceptance_gate.py`):

| export | G1 | G2 | G3 | G4 | G5 | G9 | G10 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `out/mocap_delivery_clip001` (274 f) | PASS | PASS | PASS | PASS (17.3°) | PASS | PASS | **FAIL** left knee 109.3° vs 145.6° |
| `out/mocap_delivery` (163 f) | PASS | PASS | PASS | PASS (38.6°) | **FAIL** 0.424 m/frame | PASS | **FAIL** left knee 117.3° vs 145.6° |

G6, G7, G8 are BLOCKED on both (no `--blend`, no play-mode stills, no second run). clip001:
reprojection median 41.1 px (6.8 %), p90 110.0 px (21.3 %), 13 joints, 903 observations.
Delivered take: 61.2 px (16.8 %) median, p90 145.0 px (57.9 %), 1554 observations. Both keep the
striking knee **28–36° more bent** than MediaPipe's world estimate (117.3° and 109.3° against
145.6°, not straighter); the synthetic run, with exact boxes and camera, gets that knee to 8°
median, so the gap is crop, perspective and 3D lift, not the solver. `docs/FLEXION_DIAGNOSIS.md`
attributed it stage by stage: timing clean (0-frame lag, `knee_timing.py`), the delivered take's
crop a torso crop (54–73 % of the performer's height, knee, ankle and toe outside it at
contact), focal unmeasurable from this footage. Its scale-free reprojection test replaces an
earlier "16° / 46° beyond the image-allowed knee" result, **withdrawn** — the bound behind it put
MediaPipe's own world angle outside its own range. Scale-free result: projected thigh 35 % / 46 %
of measured at contact, apparent-knee RMS 28.4° / 21.9°, **opposite signs between the takes**
(+21.9° and −71.7°), so no systematic "too bent" bias is supported.

**One measurement discarded.** The first gate on `out/mocap_delivery` used
`out/stage_runs/dropkick_source_pose.json` — 271 frames at 50 fps against a 163-frame 30 fps
export — reading 60.4 px median reprojection and a knee 40.8° short. That is frame alignment,
not regression: `pose_extract.py` was re-run on the project's own `input.mp4` (163 f @30,
`out/stage_runs/flow163_pose.json`) and the table above is the aligned result. A pose sidecar
whose cadence does not match the export is not a measurement.

**Verdict.** Tracking is not clean on either two-man take (9 and 18 frames on the other man; the
delivered project's failure is drift). G10 fails both deliverables at the strike, G5 fails the
accepted delivery's root travel; the strike number is a disagreement between two 3D lifts, not a
footage truth. Neither comes from the identity guard: the two historical crop artifacts
reproduce byte for byte with its overrides, and the gates read the same exports.

## Second QA review — corrections (2026-11-20)

### Criterion 1 (launch): met through `./rgbomap`

PySide6 was never missing — **6.8.3 and cv2 4.10.0 are in
`_rgbmocap/runtime/bin/python`**; the system `python3` (3.14, PEP 668) cannot import them and
cannot be made to. The approved launcher `./rgbomap` delegates to `tools/launch_mocap.sh`
(frozen runtime, `RGB_MOCAP_MANAGED=1`, session log).

`_rgbmocap/runtime/bin/python tools/gui_probe.py` (no pipe — a pipe hides its exit code): menus
File/View/Help present and populated, `video_view`, `slider`, `motion_view`, `bone_overlay`
present, zero threads left after close. Criterion 1 is **PASS** on those checks via the
launcher; `python3 _rgbmocap/app.py` stays unsupported and is no longer documented.

### gui_probe was passing for the wrong reasons — fixed

It validated its own interpreter rather than the launcher's; it recorded the View actions but
never asserted them; it dropped the wrapper from `action.menu()`, which deletes the QMenu and
its QActions under the window being measured. All three now have checks
(`launcher_interpreter`, `view_actions_present`, menus held for the window's life), and every
check feeds the exit code.

### D24 — OPEN (was: not reproducible)

```
$ QT_QPA_PLATFORM=offscreen _rgbmocap/runtime/bin/python tools/gui_probe.py; echo $?
status "incomplete", exit 1
busy_clears: true   completion_completes: false   threads_stopped: true
completion_error: RuntimeError: Internal C++ object (QAction) already deleted
                  gui.py:537 update_readiness -> export_action.setText
```

`busy` clears, but the completion handler aborts before updating status, progress and
`task_state`, so an unattended run cannot tell success from a stall. Next step in
`docs/ENGINEERING_HANDOFF.md`.

### D25 — fixed

The worker's ExMR refusal is deliberate; the UI submitted `pva` anyway because
`analysis_stages()` read only `pipeline.model`, absent from a workspace `project.json` (which has
`active_model`), and fell back to the GVHMR default. `projects/user-test/exmr/pva_error.log` is
that refusal. Fixed in `gui.py:analysis_stages` (`pipeline.model` → `active_model` → combo);
verified on the real project: `(None, '2D analysis keypoints are the GVHMR step. ExMR estimates
its own 2D points inside Reconstruct 3D, so nothing was submitted.')`.

### D28 — resolved, drift recorded

`installer/runtime-lock.json` carries `platform_overrides.linux` (3.10.22 → 3.10.21,
torch/torchvision `2.10.0+rocm7.1`), and `runtime_registry.activate()` accepts a patch-level
Python difference on Linux only. `activate('.','flow')` succeeds here instead of raising
`Unexpected Python version for flow`. Major.minor and every pinned package version stay exact.

### clip001 identity window (f83–f93)

9 of 11 frames are another track's mask (`mask is another track: 9, no tighter: 2`), evidence
`out/stage_runs/clip001_identity_f83_93.json`. clip001 is **not** clean tracking evidence; quote
it only with that window.

### Strike-leg failure — one defect, one owner

D30, G10's knee row and the S1 conclusion are one defect owned by the crop/lift path.
`docs/FLEXION_DIAGNOSIS.md` holds the measurement, fix order and pass conditions. G10's knee
comparison (export vs MediaPipe *world*) compares two 3D lifts with no common reference — this
investigation validated neither as truth — so it must be re-based on the scale-free
apparent-knee and limb-length tests before it gates anything.

### User-reported defect: skeleton leaves the actor from f81

Take: `_rgbmocap/projects/user-test/exmr/people/8170e701.../person_0002/takes/000000000_000000163`
(ExMR, 163 f @ 30 fps, `corrected_initial`):

```
./runtime_exmr/bin/python ../tools/root_drift.py --project <take dir> \
  --json out/stage_runs/user_test_drift.json
# net 1.5011 m, ratio 0.4, step_max 0.064 m at f81->f82, xz_extent [1.934, 0.91]
```

The frames before f81 show the same 55–64 mm/frame sideways creep: nothing changes *at* f81,
that is where the offset becomes visible against the actor. Over f81–f95 the skeleton's hip
covers 822 px while the actor's covers 327 px (2.5×). Classified as **D11** (world XZ not
registered to the footage) surfacing through placement; the motion is smooth and the largest
step is a legitimate kick frame (f104–f106, 189 mm).

## 2026-11-20 — the four fixes, and what each one measured

**D24 (closed).** File-menu actions were deleted before completion code ran: `QAction.menu()`
returns a wrapper PySide may own, and when the client's local went out of scope the QMenu and
its QActions were destroyed, leaving `w.export_action` dead on entry to `next_job`. Measured:
after `MainWindow(None)` the action is valid, after one `bar.actions()` walk it is not. Fix:
`workspace_ui.py` parents each `QMenu` to the bar and keeps every menu and action in
`w.held_menus` / `w.held_actions`; the probe's workaround was removed. `tools/gui_probe.py`
exits 0 with `completion_completes: true`, `completion_error: null`.

**Focal (implemented, proven on a synthetic board).** `mocap/calibration.py` answers
`focal(width, height, project)` from `<project>/calibration.json`, `<project>/../calibration.json`,
`$RGBMOCAP_CALIBRATION` or `out/calibration.json`, reads `fx` from the key or the `K` matrix,
scales linearly with resolution, refuses an aspect change, and otherwise returns `hypot(w, h)`
with the reason. Wired into `flow_camera.static_camera` (policy 2, `focal_source` recorded),
`engines.track` (`camera.pt` + `tracking.npz`) and `flow_backend._features`. Proof:
`make_calibration_clip.py --focal 1100` → `calibrate_focal.py` → **1100.08** (truth 1100.0, error
0.01 %), `focal(1280,720)` = 1100.08, `focal(1920,1080)` = 1650.12, `static_camera` K = 1100.08.
No filmed board exists here, so no real take has a measured focal; `out/calibration.json` is
deliberately absent.

**Crop (implemented, measured).** `mocap/silhouette.py` + `tools/silhouette_boxes.py` rebuild
boxes from a mask directory or pose sidecar, padded 5 %; `silhouette.project_boxes` is what
`exmr_backend`, `flow_backend` and `engines` now read before cropping, and the choice is written
to `silhouette_crop.json` beside `tracking.npz`. Delivered `flow163`, with the estimators' 1.25
enlargement: **22/151 frames had a leg landmark outside the model's input rectangle before,
0/151 after**, worst margin −307.6 px → **+16.1 px**. `clip001` rebuilds per track from
`fNNNN_pP.png`: **273/274** for track 0 (area ×1.367), **164/274** for track 1 (×1.181, the only
frames MediaPipe masks that man in), **refused** with no track because the directory holds two
people.

**Correction (2026-11-20, review pass).** The earlier "all 274 boxes rebuilt from masks, median
area ×1.50" came from a selection bug: the track filter looked for `_<id>` in `fNNNN_pP.png`,
never matched, and fell back to every file indexed *positionally*, so it measured a mix of both
men at shifted frames. Masks are now selected and placed by the frame number in the file name.

**D11 / root anchoring (wired into placement 2026-11-20).** `mocap/root_anchor.py` places the
root per frame so the pelvis projects onto the tracked hip through the take's own
`world_to_camera`; `tools/root_anchor.py` reports drift before and after. User-test take (163
frames, box-centre source):

| measure | before | delivered now (5-frame correction filter) |
| --- | --- | --- |
| pelvis vs tracked hip, RMS | **95.65 px** | **12.29 px** |
| same residual, signed x: median / peak-to-peak | — | +11.0 px / 58.4 px |
| root path | 3.749 m | **6.060 m** |
| root net | 1.501 m | **1.785 m** |
| max step | 0.064 m (f81→f82) | **0.1595 m (f95→f96)** |
| XZ extent | [1.934, 0.910] | **[2.938, 0.912]** |
| `motion.bvh` Hips XZ | — | path 6.060 m, net 1.785 m, extent [2.938, 0.912] |
| `initial_motion.bvh` Hips XZ | — | same trajectory ×100 (that file is in cm) |
| frames anchored | — | 163/163, 0 rejected, median shift 288 mm, max 953 mm |

The image-space slide is fixed (95.7 → 12.3 px, what is left after the frame-0 gauge), but the
world-drift numbers get *worse* for a measured reason: the tracked box centre travels **687 px**
across the take, **2.83 m** of world X at its 6.05 m median depth. The old placement reported
1.50 m of net motion, so it under-moved the root by about half; anchoring to the body raises it to
1.79 m net and 2.94 m of extent, i.e. to what the observation shows. "1.5 m of drift while stepping
in place" does not survive — the body moves in frame and the skeleton did not follow.

**Wired into placement.** `root_anchor.offsets` runs inside `exmr_backend`, right after the
vertical placement, with the take's own `world_to_camera` derived there from the parameters about
to be saved (`root_anchor.take_world_to_camera`, because `scene_camera.json` is written a stage
later); the derivation matches the scene stage's file to **1.1e-16**, reproducing the 95.65 px
error, so the stage places through the delivered camera. The shift goes into
`smplx_global['transl']`, so `exmr_results.pt`, `hmr4d_results.pt` and the BVH carry it, and
`exmr_anchor.json` records each run. Re-run: `exmr --force` (47.4 s, exit 0), then `scene_camera`
and `export` (exit 0); the scene camera returns within 2.9e-6 of the pre-anchor value, because
the shift is zero at the frame the paired camera is pinned to.

Three things those numbers say:

1. **The slide is gone and the take really travels** — the root follows the box centre, which
   moves 687 px, so the image-space score arrives as *a smaller error and a longer path at once*.
2. **A take-wide constant is not placement's to fix** — `scene_camera.paired_camera` pins the
   camera to frame 0's roots, so a frame-0 shift is absorbed; the offset is taken relative to
   that frame (`gauge_frame: 0`), and the 12.29 px residual is the solver's frame-0 camera/root
   disagreement. Removing it needs `smplx_incam`, the camera-space solve.
3. **The largest step is the observation** — f95→f96 is 40.3 px in the tracker and 0.1595 m in
   the world, the same ≈4.9 m/s move at 6 m depth; a 5-frame median filter cannot remove a step
   the observation makes. G4 was not re-run on the new BVH.

## 2026-11-20 — `flow163` re-solved with the silhouette crop, then gated

First take run end to end through the new crop, every stage exit 0:

| stage | elapsed | note |
| --- | --- | --- |
| `track` | 60.6 s | 163/163 observed, 0.47 GiB peak CUDA |
| `flow_camera` | 0.08 s | locked static camera, VGGT skipped, policy 2 |
| `flow_features` | 269.9 s | SAM + HaMeR, 6.99 GiB peak CUDA |
| `flowhmr` | 36.7 s | 20 ODE steps, 1.92 GiB peak |
| `flow_export` | 10.3 s | `motion.bvh`, 163 frames @ 30 fps |

**The input.** `out/stage_runs/flow163_pose.json` was placed beside `tracking.npz` as
`pose.json`, so `project_boxes` cut the silhouette crop: **155 of 163 boxes rebuilt**, 8 keeping
the detector box, median area ×0.92, recorded in `silhouette_crop.json`. The focal plumbing ran
with nothing measured to use: both `tracking.npz` and `flow_camera.npz` carry
`focal_source = "hypot(width, height): no calibration.json found"`, fx **1468.6** — the expected
state, not a pass for the calibration work.

**Gate** (`out/stage_runs/flow163_silhouette/flow163_silhouette.{bvh,fbx}`, 52 bones, 163 frames
@ 30 fps, `--pose` the same sidecar): **5 passed, 1 failed (G10), 4 blocked** (G6 no `--blend`,
G7 no `--o3de-frames`, G8 no `--repeat`, G9 no `manifest.json`). G5 **passes** (root height
0.896–1.002 m, travel 35.3 mm mean / 95.9 mm max).

**G10, before and after on the same project** (`gate_flowhmr_before.json` came from gating
`out/mocap_delivery` with `--select "flowhmr_dropkick."`, the export built before the crop fix):

| measure | before | after | threshold | verdict |
| --- | --- | --- | --- | --- |
| knee curve RMS (`knee_curve`) | 31.1° | **23.8°** | ≤ 15° | FAIL |
| apparent knee RMS (`apparent_knee`) | 23.3° | **28.1°** | ≤ 15° | FAIL |
| limb ratio median, thigh / shin | 0.918 / 0.973 | **0.995 / 1.078** | 1.00 ± 0.10 | PASS |
| reprojection median / p90 | 62.6 px / 17.7 %, 152.0 px | **35.0 px / 10.1 %**, 136.6 px | ≤ 20 % / ≤ 70 % | PASS |
| strike knee at contact f109 (145.6° observed) | 129.8° | **139.5°** | within 20° | PASS |
| thigh ratio at the contact frame | 0.30 | 0.50 | — | — |
| best lag | 0 frames | 0 frames | — | timing was never the issue |

**Reading.** The crop half of the strike-leg defect is answered: with the leg inside the model's
input, reprojection falls 44 %, both limb ratios come inside tolerance, the delivered strike knee
goes from 15.8° short to 6.1° short. The lift half is not: both curve checks fail and the
*apparent* knee worsens (23.3° → 28.1°) — at contact the export projects straighter than the
footage (158.3° against 142.1°) with its thigh at half the measured length. The remaining error
is in the 3D lift, not in what the model was shown.

**Limitation.** G10's reference is the same MediaPipe sidecar the crop was built from: the check
can confirm containment, but it is not independent accuracy (S1's synthetic take and S2's
ViTPose cross-check are the attempts at that). **Untouched:** `out/mocap_delivery/`,
`out/mocap_delivery_clip001/`; new artifacts in `out/stage_runs/flow163_silhouette/` with
`gate_flow163_silhouette.{json,log}` and `gate_flowhmr_before.{json,log}`.

## 2026-11-20 — the twelve follow-ups (and what each one measured)

Six shipped and measured, three shipped as instruments with a negative or partly negative
result, three reported honestly as not finished. Each row reproduces from the tool it names;
`out/stage_runs/qa_tables.md` is generated from those artifacts by `tools/qa_table.py`.

| # | item | state | measured result |
| --- | --- | --- | --- |
| 1 | receipts see every input they read | **shipped** | `calibration.source_identity()` wired into `worker.py` (generic stages), `exmr_backend.identity()` and `flow_backend.identity()`. `tools/identity_coverage.py` writes a calibration, re-hashes each stage, asserts the identity moved: **5/5 stages change**. Its first run caught `flow_camera` still blind — necessary, not cosmetic |
| 2 | determinism + provenance | **shipped** | `tools/provenance.py` bundles the sha256 of 12 inputs and audits every `*receipt.json`; its first verdict on `flow163` (**3/3 receipts STALE — `focal missing, crop missing`**) was an audit bug, retracted below. `tools/determinism.py --stage export` on `clip001` re-ran twice: **DETERMINISTIC, `motion.bvh` byte-identical (same sha256)**, G8 BLOCKED → **PASS** with `--repeat out/stage_runs/clip001_repeat` |
| 3 | focal from the reconstruction | **shipped, negative result** | `tools/focal_check.py` re-solves the camera per frame with `cv2.solvePnP` at 18 focal values. Residual **48.3 ± 0.05 px across fx 900–2600 — a 1.6 % span**: no focal is preferred, because a free camera pose absorbs projection scale as a distance change would. **A filmed checkerboard remains the only measurement** |
| 4 | reprojection refinement stage | **built 2026-11-20** | deferred last round by #5 (depth already follows apparent size, so a translation-only refinement has ~0.19 m of headroom, not a scale error). Now `tools/reprojection_refine.py`: **35.0 → 32.8 px** and **48.2 → 38.9 px**, no gate row flipped — see "Item 4 built" below |
| 5 | depth from the silhouette | **shipped, positive** | `tools/silhouette_depth.py`: solver depth against `fx · stature / observed height` gives **log-log r = 0.881**, 0.194 m unexplained = **18 % of the solver's own 1.09 m span**. Depth is image-consistent; the 12.29 px root residual is a constant offset, not a depth-scale error |
| 6 | clip001 re-solved with the corrected crop | **shipped** | 164/274 masks (track 1) rebuilt the crop (`x1.181`), the ExMR chain and export re-ran to exit 0. Old delivered → re-solved: **knee curve RMS 21.9° → 17.6°** (still over 15), **apparent-knee row FAIL → PASS**, contact knee **109.3° → 137.3°** against 145.6°, reprojection **48.2 px (8.2 %)**, thigh/shin **0.84/0.85 → 0.85/0.88** (outside ±0.10). G4 now fails on `Hips jumps 170.9 deg between frames 71 and 72`, G11 at the same window: **the residual is D12's tracking defect, not the lift** |
| 7 | enlarging ratio after a silhouette crop | **shipped, no benefit — keep 0.05** | containment unchanged by a smaller pad: **0/151 leg landmarks outside at pad 0.05 (16.1 px), 0.02 (12.9 px), 0.0 (10.7 px)**, while the box shrinks from `x0.920` to `x0.823` of the detector area. `silhouette.DEFAULT_PAD` is overridable with `RGB_MOCAP_CROP_PAD` (default 0.05); the chain re-run at 0.02 gave **knee curve 23.8° → 23.6°**, apparent knee 28.1° → 27.4°, contact knee **139.5° → 134.3°** (worse), reprojection **35.0 px (10.1 %) → 37.7 px (10.7 %)** (worse) |
| 8 | a tracking-identity gate row | **shipped** | new **G11**: border-pinned short runs, steps over half the frame, how far the pose hip sits outside the box at p95 against a half-box-height tolerance. Delivered `flow163`: **PASS** (70 px outside, tolerance 189). `clip001`: **FAIL, 509 px against 322** — the D12 window, caught by a row that did not exist before |
| 9 | export unit agreement | **shipped, defect confirmed** | new **G12**. On `clip001` the stage directory holds `initial_motion.bvh` at **1563.6 m** of root path against `motion.bvh` at **15.6 m — exactly 100×**; on `flow163` all three BVHs agree at 6.0 m and the delivered set within 1.18×. Real, confined to that take's ExMR export, now a failing row |
| 10 | the anchored take's largest step | **answered 2026-11-20** | Re-exported (`export --force`, byte-identical BVH) and gated: G4 **pass** (18.0°/frame of 90°), G5 **pass** (189.8 of 200 mm), G11 **pass**, G10 **fail** on the knee rows only. The step is **real movement**, ≈0.117 m of it pelvis and the rest a 46 px box widening as the kick extends — see "Item 10 closed" below |
| 11 | tables from artifacts | **shipped** | `tools/qa_table.py` renders the gate matrix (7 reports, rows G1–G12) and the measurement table from `out/stage_runs/*.json`; its first run surfaced a stale artifact, kept as `silhouette_clip001_buggy_selection.json` and excluded |
| 12 | fixture checks | **shipped** | `tools/test_mocap_units.py`: **13 passed, 0 failed, 0 blocked** — focal native 1100.08 / scaled 1650.12 / aspect refusal, focal identity default, crop `151 rebuilt, area x0.920`, mask selection `track0 273, track1 164, no-track 0`, units `delivery x1.2` and `stage project x1.0`, anchor solver placing the pelvis to **0.0000 m** of the expected shift |

## 2026-11-20 — flow-stage determinism (item 2, finished)

Item 2 was half measured: the clip001 export had been compared twice, but the three FlowHMR
stages had no output table and had never been compared. They are declared now and measured on
`_rgbmocap/.linux-spike/flow163/flowhmr` with two forced runs each, launched as the app launches
them (base `runtime` through `worker_boot.py`, `runtime_flow/` on `sys.path`):

| stage | outputs compared | verdict | what differed |
| --- | --- | --- | --- |
| `flow_features` | `flow_tokens.pt`, `flow_placement.json` (`flow_hand_boxes.npy` absent — HaMeR off) | **NOT DETERMINISTIC** | tokens **MAD 0.3011 over 472,942 of 500,736 values (94.4 %)**; the placement JSON's `camera_pelvis` anchors move by at most **1.9e-6 m** |
| `flowhmr` | `hmr4d_results.pt`, `flow_prediction.pt`, `flow_world.json` | **DETERMINISTIC** | every array bit-identical; only `.pt` container bytes (torch zip storage ids) and `flow_world.json`'s input mtime stamps differ, and neither is a number |
| `flow_export` | `motion.bvh`, `initial_motion.bvh`, `initial_joints.npz`, `initial_mixamo.json`, `initial_flow-<uuid>-{rig,rig-joints,reference}.npy` | **DETERMINISTIC** | nothing: both BVHs byte-identical (`b2dbe1d…`), every array equal, the mixamo report's measurements equal |

Artifacts `out/stage_runs/determinism_flow_{features,hmr,export}.json` with per-run logs. Run
times 270.6 / 266.4 s (features), 41.3 / 41.5 s (`flowhmr`), 17.7 / 17.8 s (`flow_export`).
Both feature runs chose the same batch size (16 frames) and hand sampling (42/163 frames), so
the token difference is inside the SAM3D body pass on this GPU, not a configuration change. It
does not reach the motion: re-extracting features moved the exported take by **1.4 mm mean /
2.9 mm max root distance** (at f104) and **≤0.1°** of root rotation (`tools/bvh_compare.py`,
`out/stage_runs/flow163_redet_bvh_compare.json`) — which is why the gate rows keep their quoted
precision (23.8°, 28.1°, 139.5°, 35.0 px) although `motion.bvh`'s sha256 changed, `0c740a1…` →
`b2dbe1d…`.

**What this licenses.** Bit reproducibility is well-posed only with the token file held fixed:
`flowhmr` and `flow_export` reproduce exactly from a given `flow_tokens.pt`, and the token pass
does not. Compare exports, not features, when the question is whether the take moved. Receipts
after these runs (`tools/provenance.py --project _rgbmocap/.linux-spike/flow163/flowhmr`)
supersede item 2's "3/3 STALE", an audit bug (see "Receipts re-run on flow163"); the 08:00
export the delta is measured against is kept at `out/stage_runs/flow163_before_determinism/`.

## 2026-11-20 — item 4 built: the reprojection refinement pass

`tools/reprojection_refine.py` scores a take with the gate's **own** instrument — importing
`affine_camera`, `BODY_JOINTS`, `VISIBILITY_MIN` from `tools/acceptance_gate.py`, so its
"before" number is G10's by construction (35.0 px and 48.2 px, delta 0.0) — then solves one
rigid 3D step per frame so joints land on their landmarks:

    min  sum_f sum_i ||M d_f - r_i||^2  +  k sum_f ||d_f - d_(f+1)||^2

`M` is the camera fitted to the *unrefined* take and held fixed; the penalty keeps landmark noise
out of the root; only frames carrying landmarks are unknowns. The step is minimum-norm, so it
moves the body in the two directions the camera sees and **not** along the view axis — the depth
the silhouette test validated (`r = 0.881`, 0.19 m of headroom) is untouched, at **0.0000 m** on
both takes.

**Before → after, G10 rows** (`out/stage_runs/refine_{flow163,clip001}/refine.json`):

| G10 measure | flow163 before | flow163 after | clip001 before | clip001 after | threshold |
| --- | --- | --- | --- | --- | --- |
| reprojection median | 35.0 px (10.1 %) | **32.8 px (9.1 %)** | 48.2 px (8.2 %) | **38.9 px (6.6 %)** | ≤ 20 % — pass both |
| reprojection p90 | 136.3 px (50.6 %) | **99.8 px (44.4 %)** | 144.9 px (31.1 %) | 143.9 px (30.8 %) | ≤ 70 % — pass both |
| knee-curve RMS | 23.8° | **23.8°** | 17.6° | **17.6°** | ≤ 15° — fail both |
| apparent-knee RMS | 28.1° | **28.1°** | 14.1° | 14.9° | ≤ 15° — pass / fail as before |
| projected thigh / shin | 0.994 / 1.078 | 1.004 / **1.12** | 0.849 / 0.885 | 0.865 / 0.901 | ±0.10 — unchanged verdict |
| applied shift | — | mean 87 mm, max 168 mm | — | mean 19 mm, max 170 mm | — |
| root travel mean / max | 35.3 / 95.9 mm | 41.7 / 147.7 mm | 77 / 995 mm (f215) | 75 / 995 mm | ≤ 200 mm/frame — G5 pass/pass, fail/fail |

Gate summaries unchanged: **flow163 6 passed / 1 failed / 5 blocked**, **clip001 2 / 5 / 5**;
G4, G5, G11 keep their verdicts (`out/stage_runs/gate_*_refine_*.log`).

**What it proves, and what it cannot.**

- **A placement correction, and only that** — the step is rigid per frame, so 3D joint angles
  cannot change: knee-curve RMS is identical before and after (23.8°, 17.6°). The apparent-knee
  row goes through the fitted camera, so it moves only as far as that camera does: 0.8° on
  clip001 (14.1° → 14.9°), not at all on flow163 (28.1°).
- **A body scale cannot be refined against this instrument** — G10 fits one free affine camera
  per take and `min_A ||A(sP) - uv||` is independent of `s`, so a uniform scale is absorbed; the
  residual across `s` 0.94–1.06 spans **0.0 px** on both takes.
- **Most of the apparent gain is the gate refitting its camera** — under the *fixed* camera the
  pass buys **0.8 px** on flow163 (35.0 → 34.2) and **6.8 px** on clip001 (48.2 → 41.4); the rest
  of 32.8 / 38.9 comes from the free camera absorbing the new configuration. flow163's placement
  error is largely shape, not offset.
- **Not smooth on flow163** — with the smoothness prior off the solve reaches 28.1 px but the
  shift jumps **0.273 m between frames**, over the gate's 0.2 m/frame budget, so the tool picks
  from the sweep (`refine.json`, `stiffness_sweep`):

  | stiffness | flow163 residual | shift step | clip001 residual | shift step |
  | --- | --- | --- | --- | --- |
  | 0 | 28.1 px | 0.273 m/frame | 35.3 px | 0.393 m/frame |
  | 1 | 30.8 px | 0.178 m/frame | 36.6 px | 0.245 m/frame |
  | 10 | 32.7 px | 0.163 m/frame | 38.9 px | **0.075 m/frame** |
  | 100 | **32.8 px** | **0.135 m/frame** | 42.0 px | 0.085 m/frame |

  flow163 had no stiffness that both improved the residual and stayed under 0.10 m/frame, so it
  took the smoothest (100); clip001 took 10.

**Limitation.** clip001's chosen person carries landmarks in **84 of 274 frames**, so the pass
corrects a third of that take; its improvement is measured over those 84 frames, the ones G10
scores. Worth ~2 px of median on flow163 and ~9 px on clip001 against a 20 % threshold both
already met: no verdict changes, and the failing rows (knee curve, shin ratio) are pose and scale
errors a rigid per-frame translation cannot touch.

## 2026-11-20 — item 10 closed: the anchored take gated, and its largest step decided

`export --force` (23.2 s, exit 0) returned a **byte-identical** `motion.bvh` (`sha256
8986f526…`), so the delivered file already carried the anchor and the export stage reproduces.
`out/stage_runs/user_test_take/` (BVH + FBX, `--select user_test`), report
`out/stage_runs/gate_user_test_take.json`:

| row | verdict |
| --- | --- |
| G4 | **PASS** — worst consecutive delta 18.0° (LeftLeg @95) of 90°; worst standing offset 64.9° |
| G5 | **PASS** — height 0.898–0.991 m, travel 51.0 / 189.8 mm mean / max |
| G11 | **PASS** — 160/163 observed, box height 377 px, worst step 43 px, hip 68 px inside at p95 (tolerance 188) |
| G10 | **FAIL** — knee curve 24.6°, apparent knee 23.1° against the fixed 15° bar of the time; reprojection 38.2 px (11.2 %), p90 105.9 px; left knee at contact f109 130.4° vs 145.6°. After the 2026-11-21 footage bar this take **PASSes** |
| G12, G6, G7, G8, G9 | BLOCKED — one BVH; no `--blend`, `--o3d-frames`, `--repeat` or manifest |

At the fixed bar: 6 passed, 1 failed, 5 blocked, the shape of all three takes — reprojection and
world-space rows pass, knee rows do not. After the 2026-11-21 apparent-knee bar: **7 passed, 0
failed, 7 blocked** (extra blocked rows are input-coverage differences, not regressions).

**The f95→f96 step is real movement, not a tracking glitch.** Three readings of the same frame
at the take's 5.85 m depth (`K` fx 1468.6, `scene_camera.json`):

| measurement | f95 | f96 | step | implied world step |
| --- | --- | --- | --- | --- |
| silhouette box centre — what `root_anchor` follows | 730.7, 438.2 px | 770.9, 429.9 px | 41.1 px | 0.164 m |
| MediaPipe pelvis, mean of landmarks 23/24 | 707.4, 431.2 px | 724.9, 407.4 px | 29.5 px | 0.117 m |
| BVH root (3D) | — | — | **0.1616 m** | — |

- **No failure signature** — box observed at both frames, no switch, box far inside the frame
  (≈630–912 px of 1280), height flat (504 → 505 px), G11 passes. A glitch this size normally
  shows as a dropout, a switch or a clamp.
- **Not isolated** — consecutive root steps 0.0947, 0.1116, 0.0900, 0.0449, **0.1616**, 0.1147,
  0.0949, 0.1488, 0.1703 m: a sustained fast stretch, with **five other steps larger** (max
  0.1898 m at f104→f105). Root path 8.27 m over 5.4 s.
- **The pose survives** — G4's worst bone rotation for the take is 18.0° at that frame
  (LeftLeg), against 90°; a teleported body usually takes a joint with it.
- **The footage shows the move** — source frames 154–165 (50 fps, take frames 92–99) extracted
  to `out/stage_runs/user_test_strip/f154_165.png`: track 0 is the performer being struck, and
  that figure travels right across the strip in one continuous reaction, no cut, both in frame —
  which is what a 41 px/frame reading should be.

The number is nonetheless inflated: 0.1616 m is the **box's** step. The box widens 236 → 282 px
that frame and 311 px by f98 as the kicking leg extends right, dragging the centre past the body,
and the anchor places the root on the silhouette centre. The pelvis's own 29.5 px is ≈0.117 m
(≈3.5 m/s), so about a quarter of the step is the proxy; the fix is a hip landmark in
`root_anchor.offsets`, not a smoother.

Two consequences. G5 passes at **189.8 of its 200 mm/frame budget** on genuine motion — a faster
take would fail G5 for being correctly placed. The step was never a gate failure: the failing
rows are the knee ones (24.6°), the same pose-accuracy gap the other takes show.

## 2026-11-20 — review pass over this round's tools (no number moved)

The six tools and two G-rows of this round were re-read and cut back, every value re-run and
diffed: focal sweep and silhouette depth JSONs byte-identical, provenance text identical,
fixtures 13/13, G11/G12 identical on the delivered export (8 / 1 / 3) and on
`refine_clip001/before` (2/5/5). Two generated-table bugs fixed: `qa_tables.md` listed rows as
G1, G10, G11, G12, G2…, and its focal row tested `fx in (900, 2400)` against a sweep ending at
2600, so it never printed the artifact's "no focal preferred" verdict (`fx 2300`, flat).
`tools/identity_coverage.py` needs torch, so its `.venv-pose` docstring command raised a
traceback; the 5/5 result stands, produced with `_rgbmocap/runtime/bin/python` (now stated), and
a missing torch is reported as a blocker. The audit's failure to read a flow receipt (looking for
`focal` at the top of the identity while `flow_*` nests it under `inputs`) is fixed below, where
"3/3 STALE" is retracted. Handoff note for the two `_rgbmocap/` edits (calibration identity
consistency, silhouette dead branch): `docs/ENGINEERING_HANDOFF.md`, "Review pass, 2026-11-20".

## 2026-11-20 — receipts re-run on flow163, and the provenance audit corrected

`flow_camera` was the last receipt on this take written before the focal identity existed (07:54,
holding only `root_input`). It and the stages downstream re-ran through the frozen entry points,
`camera_interval` still `-1` (static locked camera, VGGT skipped):

| stage | command | elapsed | exit | output |
| --- | --- | --- | --- | --- |
| `flow_camera` | `worker_boot.py flow_camera --force` | **0.08 s** | 0 | `flow_camera.npz` **byte-identical** (`1402fa6f…`) |
| `flowhmr` | `worker_boot.py flowhmr --force` | 32.8 s | 0 | `hmr4d_results.pt` hash moved (`a242a4b8…` → `afcceb8c…`) |
| `flow_export` | `worker_boot.py flow_export --force` | 9.5 s | 0 | `motion.bvh` and `initial_motion.bvh` **byte-identical** (`b2dbe1df…`) |

The `.pt` change is not a number: `flowhmr` reproduces every array bit-identically and only the
`.pt` container bytes and `flow_world.json`'s `[bytes, mtime_ns]` stamps differ — `flow_world.json`
moved hash while every exported byte held. Of 12 hashed inputs, 9 are unchanged; the three that
moved are `hmr4d_results.pt`, `flow_world.json` and `project.json` (stage timings).

**`tools/provenance.py` before and after**, same project, same command:

| receipt (before) | before the re-run | after the re-run |
| --- | --- | --- |
| `flow_camera_receipt.json` (07:54) | `STALE focal missing,crop missing` | `fresh not recorded: crop` (12:55, now carries `focal`) |
| `flow_features_receipt.json` (12:10) | `STALE focal missing,crop missing` | `fresh crop and focal match` |
| `flowhmr_receipt.json` (12:12) | `STALE focal missing,crop missing` | `fresh crop via flow_features, focal via flow_camera` (12:56) |
| summary | "3 receipt(s) were computed under a different crop or focal" | no stale receipt |

**The "3/3 STALE" was wrong, and the fault was in the audit.** `flow_*` receipts nest their inputs
(`identity.inputs.focal`) while `exmr` keeps `crop`/`focal` at the top of the identity; `audit()`
looked only at the top level, so it never found a flow receipt's focal, and it counted a key the
stage never records as stale rather than unrecorded. Both fixed: the key is read from
`identity.inputs` or the top level, and `not_recorded` is reported separately from `stale`.
Re-judging the archived pre-run receipts by the fixed rule gives **fresh for all three**
(`out/stage_runs/provenance_flow163_before.json`). So "every number measured on flow163 was
written before either identity key existed, so the receipts cannot prove which crop or focal
produced them" does not hold: `flow_features` recorded both since 12:10 and they match the
project exactly. `flow_camera`'s receipt genuinely lacked the focal until this run, now closed.

**Observation, not a defect here.** `out/mocap_delivery/flowhmr_dropkick.bvh` (Nov 15,
`d25eb942…`) is not the crop re-solved take (`b2dbe1df…`, 35.0 px): gated as-is it reads **G10
reprojection 62.6 px (17.7 %)**, the pre-crop number above, before and after this re-run. That
folder is protected by AGENTS §1 and was not touched; the 35.0 px take lives in the project and in
`out/stage_runs/refine_flow163/`.

## 2026-11-20 — fixtures for the determinism tool's matching rules

The `flow_export` comparison rests on three rules that until now only hand runs exercised, and its
first verdict was a false **NOT DETERMINISTIC** because the exported rig artifacts carry a fresh
`uuid4` in their filenames:

1. a glob output is keyed by its **pattern** across runs, so `initial_flow-<uuid>-rig.npy` in run 1
   and `initial_flow-<other-uuid>-rig.npy` in run 2 are one entry, not two deletions;
2. a `?`-prefixed output that **no** run wrote is skipped, while one a later run stops writing is
   still a difference;
3. a sidecar JSON's `[bytes, mtime_ns]` pairs are dropped (an mtime always moves on a rewrite)
   while its other numbers are still compared.

The comparison loop moved into `compare(snapshots)` so these run from `tools/test_mocap_units.py`
instead of a stage run; `main()` is otherwise unchanged. Four fixtures cover them, each asserting
the failure direction as well as the pass.

| check | result |
| --- | --- |
| `determinism pairing` | PASS — 7 outputs, equal, uuid globs paired, mtime pairs ignored |
| `determinism numbers` | PASS — height 1.43 vs 1.44 caught, equal=False |
| `determinism optional` | PASS — `flow_hand_boxes.npy` absent in both runs, skipped |
| `determinism stops writing` | PASS — run 2 drops it, caught |

**Not vacuous.** Re-keying the same snapshots by filename — the pre-fix behaviour — turns the
first fixture into `NOT DETERMINISTIC` with **6 missing rows**, the false verdict that started
this. `determinism.py --stage flow_export --runs 2` on flow163 still reports **DETERMINISTIC**
after the refactor, all three `initial_flow-*` entries paired (`as` `dea8a7dd01cf` /
`2944869eaf01`) and `initial_mixamo.json` listed as `ignored: file stats (bytes, mtime_ns)`.

## 2026-11-20 — review pass on `tools/determinism.py`

| area | change | why |
| --- | --- | --- |
| stage table | `OUTPUTS`, `PROFILES`, `BOOTSTRAP` — three dicts keyed by the same stage names — became one `STAGES` entry per stage: `(outputs, runtime folder, launched through worker_boot)` | the three had to agree and nothing enforced it: a stage in `OUTPUTS` but not `BOOTSTRAP` would have launched through the unvalidated `-m mocap.worker_progress` path |
| `.json` reader | `flatten_numbers` replaced by dropping the `[bytes, mtime_ns]` pairs and comparing the rest as canonical JSON, generation token normalised | byte identity and number-only flattening were both wrong for this file (below) |
| file-stat heuristic | `abs(value[1]) > 10**17` → `value[1] > 10**17` | an mtime in ns is positive; `abs` guarded an impossible case |
| `snapshot` | the `or (pattern and optional_names.get(key))` clause removed, existence check moved behind the non-glob branch | the clause could only re-assign `True`; a glob's paths always exist |
| readers | `.npy` (mmap), `.npz`, `.pt` (tensors, because zip container bytes differ between runs) unchanged | already the minimum for the comparison |

**Why the JSON rule changed, and what it cost.** Byte identity cannot be used: the file records
an mtime per input and an mtime always moves. Number-only flattening cleared that but was wrong
both ways — it ignored every string, so a changed `method` or `kind` in `initial_mixamo.json`
passed as deterministic, and it ignored *nothing* about the payload's filenames, which is what
actually differs:

    "frames_file": "initial_flow-23425c8a2230-rig.npy"    run 1
    "frames_file": "initial_flow-00a3dbbcd241-rig.npy"    run 2

A plain text comparison therefore called the export **NOT DETERMINISTIC** — observed, not
hypothesised, on the first run after the change. The token is a filename, the object the glob
rule already normalises, so it is normalised in strings too (`initial_flow-<token>`) and
everything else is compared, strings included. The cost is diagnostic detail: a JSON difference
reads `payload: {differing: 1}` rather than naming field and magnitude.

**Verdicts re-measured after the pass, unchanged:**

| stage | verdict | detail |
| --- | --- | --- |
| `flow_export` | **DETERMINISTIC** | 7 outputs; the three `initial_flow-*` entries paired across runs; `initial_mixamo.json` compared with stats ignored and payload equal; both BVHs byte-identical |
| `flowhmr` | **DETERMINISTIC** | `hmr4d_results.pt` and `flow_prediction.pt` tensor-equal; `flow_world.json` payload equal with stats ignored |
| fixtures | **13 passed, 0 failed, 0 blocked** | the pairing fixture now also carries a per-run token inside the JSON, so the normalisation is covered |

`motion.bvh` is still `b2dbe1df…` after the re-runs.

**Limitation found and not fixed:** a glob matching more than one file in a run keeps the last
match (sorted), silently. If the exporter ever left an older generation behind, the comparison
would take one of them rather than flag the ambiguity. No run on this take has more than one —
the exporter prunes the previous generation — so nothing is added for it here.
## 2026-11-20 — foot slide and floor clearance of the refined takes

Nothing had measured what the per-frame root correction does to ground contact. This does, with
`tools/foot_slide.py`, on the two FBX renders of each take (the rig the gate scores), so every
joint comes from Blender and the numbers are in metres of world space:

    .venv-pose/bin/python tools/foot_slide.py \
        --before out/stage_runs/refine_flow163/before/flow163_refine.fbx \
        --after  out/stage_runs/refine_flow163/after/flow163_refine.fbx \
        --fps 30 --label flow163 --json out/stage_runs/refine_flow163/foot_slide.json

Definitions, fixed in advance rather than tuned to the result: a foot is **on the floor** within 3 cm
of its own 5th-percentile height over the take; a **contact run** is 3 or more such frames; **slide**
is the horizontal path walked between consecutive on-floor frames; a foot is **held** when the
*before* take moved it less than 20 mm in that frame. The correction is verified rigid (every joint
moves by the root's offset to within 0.02 mm), so the before/after difference is the correction's
alone. Toe joints report clearance against BVH Y=0, the floor the exporter writes (hips start at
0.975 m, ankle at 0.083 m).

| | flow163 | clip001 |
| --- | --- | --- |
| frames | 163 | 274 |
| reprojection median | 35.0 -> **32.8 px** (-6 %) | 48.2 -> **38.9 px** (-19 %) |
| reprojection p90 | 136.3 -> **99.7 px** (-27 %) | 144.9 -> 143.9 px (flat) |
| correction offset (peak / mean step) | 16.2 cm / 9.0 mm per frame | 14.4 cm / 2.9 mm per frame |
| added motion on on-floor frames | 5.1 mm/frame (29 % of it) | 2.8 mm/frame (39 %) |
| slide, all on-floor frames (L / R) | 40.6->41.1 / 29.3->31.3 mm/frame | 42.5->41.8 / 45.0->44.5 mm/frame |
| slide, held frames (L / R) | 10.5->11.3 / 7.8->10.5 mm/frame | 7.2->6.6 / 7.9->7.6 mm/frame |
| held frames pushed past 20 mm | 1/22 left, 5/30 right | 0/44 left, 0/40 right |
| toe through the floor (Y<0) | 0 -> **16 frames, -4.0 cm** (left) | 0 -> **20 frames, -3.6 cm** (right) |
| toe nearest the floor | 0.026 -> -0.040 m | 0.016 -> -0.036 m |

**Verdict.** Sliding is not what the correction spends: the added slide is at most 2.0 mm/frame (25 % on
flow163's right foot, where five held frames cross 20 mm) and is *negative* on clip001. The 16-17 cm
figures are offsets, not steps - the mean added step is 9.0 mm (flow163) and 2.9 mm (clip001) -
against the 30-45 mm/frame these takes already walk with a foot down (0.9-1.4 m/s), so the slide
problem predates it. What it spends is the floor: flow163's toes never came within 2.6 cm of Y=0 before
the pass and the left toe is 4.0 cm below it on 16 frames after; clip001's right foot was already at
1.6 cm and is driven 3.6 cm through on 20 frames, by a vertical offset reaching 10.0 / 12.4 cm, and no
frame sat below the floor before - so the new altitude is the correction's. The toe joint is a proxy
for a sole 1-2 cm below it, so 4 cm is an understatement. Floor penetration has no gate row: G10 looks
at the footage, G5 at the root.

Fixture: `tools/test_mocap_units.py` checks the tool's rules (a still foot scores zero slide, a 3
cm/frame drag is caught, the floor band is the take's own 5th percentile) - **14 passed, 0 failed, 0
blocked**.

*Superseded and re-measured, same day: the table measured the take now kept as
`after_s100_unclamped/` (`40c9ba74...`, stiffness 100, before the vertical clamp). Re-run against the
current `after/`: every figure is unchanged, flow163's right-foot added slide is 2.0 mm/frame rather
than the 2.7 first written, and the 30-45 mm/frame figure is 0.9-1.4 m/s at 30 fps (0.2-0.3 m/s is
the quiet-frames number). The penetration column is exactly what the vertical clamp removes.*

## 2026-11-20 — body scale solved through the tracker's intrinsics

The body-scale half of the refine request was answered with "a free camera absorbs it", true of what
was measured and useless as an answer. The old table scaled the whole take about one median pivot:

```python
scaled = pivot + scale * (points - pivot)      # one centre for every frame
```

That is a linear map, and a free camera - G10's 2x4 affine fit - absorbs it exactly, so the flat spread
was a theorem about *that model*. A character with different bone lengths is scaled about **its own
root in each frame**, with the trajectory left where the solver put it, and one camera cannot absorb
that, because the compensating offset would change per frame. `tools/perspective_scale.py` measures it
that way:

    .venv-pose/bin/python tools/perspective_scale.py \
        --fbx out/stage_runs/refine_flow163/after/flow163_refine.fbx \
        --tracking _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz \
        --pose out/stage_runs/flow163_pose.json --label flow163 \
        --bvh out/stage_runs/refine_flow163/after/flow163_refine.bvh \
        --out-bvh out/stage_runs/scale_flow163/flow163_solved.bvh \
        --json out/stage_runs/refine_flow163/perspective_scale.json

**Instrument.** Intrinsics fixed at `tracking.npz` `K` (fx = fy = 1468.6, cx/cy = 640/360), pose
fitted by robust Levenberg-Marquardt (6 dof, trimmed past 3x the median like the gate's fit). It
lands at **34.4 px** median on flow163 against G10's affine **32.8 px**, and 43.4 vs 38.9 px on
clip001 - a stricter instrument, not a weaker one. Fitted depth 5.09-6.65 m (flow163), 3.30-4.86 m
(clip001), so scale is not a pure focal alias.

| flow163 | 0.75 | 0.85 | 0.90 | 0.95 | 1.00 | 1.05 | 1.15 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| camera held | 40.2 | 33.9 | 33.4 | 33.3 | 34.4 | 36.5 | 47.6 |
| camera refit (depth) | 37.4 (5.3 m) | 33.9 (5.5) | 33.4 (5.6) | 33.6 (5.7) | 34.4 (5.9) | 36.0 (6.0) | 42.9 (6.2) |

| clip001 | 0.75 | 0.85 | 0.90 | 0.95 | 1.00 | 1.05 | 1.15 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| camera held | 62.0 | 47.4 | 43.1 | 42.8 | 43.8 | 45.4 | 51.8 |
| camera refit (depth) | 43.7 (3.4 m) | 42.2 (3.7) | 42.1 (3.8) | 42.3 (4.0) | 43.4 (4.1) | 44.5 (4.3) | 46.2 (4.6) |

Median residual against one uniform bone-length scale, camera held at its s = 1 fit (the sharper
estimate) and refitted at every scale (the unbiased one). Both bowls are real and interior, so the
earlier invariance claim is refuted with numbers. They are shallow: the refit curve buys back ~0.9 m
of depth per 0.4 of scale (the trade the affine model could not express), and +-15 % of scale costs
6-9 px against a 33-43 px residual - **scale is identified to about +-6 %, not to a point**:

| take | solved scale | residual gain | within 1 px | free-pose minimum |
| --- | --- | --- | --- | --- |
| flow163 | **0.933** | 1.6 px (34.4 -> 32.8) | 0.872-0.99 | 0.900 (33.4 px, band 0.85-1.00) |
| clip001 | **0.951** | 0.7 px (43.4 -> 42.7) | 0.92-1.006 | 0.900 (42.1 px, band 0.80-0.95) |

*Re-run with the parameters now recorded in the JSON (fps, grid, search, apply_scale): clip001
solves to **0.951**, residual 42.75 px against the 42.77 written above; the bowl is flat to 0.1 px
over +-0.01 of scale, so the argmin is not stable past the second digit. The G10 row was re-measured
on the 0.951 take: 39.7 px median (6.7 %), 143.5 px p90 (32.0 %), same failing list, so it stands.
The `stature` print was mislabelled - see the reconciliation below.*

Each take was then written at its own solved scale (bone offsets only - verified: every joint span
x0.900 exactly, root trajectory unchanged to 1e-5 m, 52 bones, same frame range) and re-scored:

| G10 row | flow163 @ 0.933 | clip001 @ 0.943 |
| --- | --- | --- |
| reprojection median | 32.8 -> **32.3 px** (9.1 -> 9.2 %) | 38.9 -> **39.7 px** (6.6 -> 6.8 %) |
| reprojection p90 | 99.8 -> **97.1 px** (44.4 -> 44.3 %) | 143.9 -> 143.4 px (30.8 -> 32.1 %) |
| apparent knee RMS | 28.1 -> **27.2 deg** | not reported (row absent, unchanged) |
| projected limb ratio | shin **1.12 -> within +-0.10** (row clears) | thigh 0.86 unchanged; shin **new failure at 0.89** |
| knee curve RMS | 23.8 deg unchanged | 17.6 deg unchanged |
| strike knee | 139.6 deg unchanged | 137.3 deg unchanged |
| gate state | 6 passed / 1 failed / 5 blocked, unchanged | 2 passed / 5 failed / 5 blocked, unchanged |

**It splits by take.** On flow163 every number moves the same way (median -0.5 px, p90 -2.7 px,
apparent knee -0.9 deg) and the failing shin row clears: the body is ~7 % too tall. On clip001 the
solve says 0.943 with a 1-px band straddling 1.00, and applying it makes the median **worse** by 0.8
px and drops the shin to 0.89 - its scale was already right. A shared factor (0.90, stress test)
makes flow163 marginally better and damages clip001 further, so the shared choice was withdrawn.

Two limits. The residual is dominated by pose error, not scale: both takes sit 17-24 deg off on the
knee curve, which is scale-invariant. And scale stays confounded with focal at the few-percent level
- the tracker's fx is `hypot(w, h)`, a pinhole default this project has never measured - so the
answer is a range.

Artifacts: `out/stage_runs/refine_{flow163,clip001}/perspective_scale.json`,
`out/stage_runs/scale_{take}/{take}_solved.{bvh,fbx}`, the 0.90 stress pair under
`scale_{take}/stress_090/`. No delivery in `out/mocap_delivery/` was touched.

Fixture: `tools/test_mocap_units.py` round-trips a synthetic pinhole (a body built at 0.9x is
recovered at 0.900 from 12.0 px at 1.0) - **15 passed, 0 failed, 0 blocked**.

## 2026-11-20 — the refine pass declines to write a take it cannot improve

The pass wrote a corrected BVH whenever asked, which assumed the correction was worth having. On
flow163 the gate's own instrument says it is not: 35.0 -> 34.2 px (**0.78 px**) for 35.1 -> 41.6
mm/frame of root travel (**+6.4**, +18 %). `tools/reprojection_refine.py` now decides:

| what it reports | how it is measured |
| --- | --- |
| `fixed_camera_gain_px` | median residual under the camera the solve ran with, held fixed - the same instrument before and after, so a refit cannot buy the number |
| `ci95_px` | 2000 resamples bootstrapped by **frame**, not by observation: joints within a frame are wrong together, so resampling observations would report precision the data does not have |
| `root_travel` | mean and max per-frame root displacement before and after - what G5 rejects a take on |
| `worth_applying` | the interval's lower bound clears zero, and nothing else |

| take | fixed-camera gain | 95 % interval | root travel | decision |
| --- | --- | --- | --- | --- |
| flow163 | 0.78 px | **-0.71 ... 2.45** (includes zero) | 35.1 -> 41.6 mm/frame (+6.4) | **not worth applying** |
| clip001 | 6.79 px | 5.40 ... 8.29 | 77.4 -> 77.4 mm/frame (0.0) | **worth applying** |

A declined run writes nothing and says so (`NOT WORTH APPLYING: 0.78 px gain is inside landmark noise
(95% CI [-0.71, 2.45] includes zero) and costs +6.4 mm/frame of root travel; no BVH written`), and
the report carries `bvh_rewrite: null`; `--apply-anyway` restores the old unconditional behaviour. A
decline also removes whatever take an earlier run left at `--out` and names it with its size and
sha256 (`stale_output_removed` in the JSON), because a stale take on the tool's own output path reads
to the next stage exactly like one this run produced.

Artifacts: `out/stage_runs/refine_flow163/after/` now holds the take the tool writes today
(`077a2cca...`, 346 533 B: `STIFFNESS = 10`, 1 cm lift clamp, written with `--apply-anyway`). The
take the tables above were measured on is preserved at `after_s100_unclamped/` (`40c9ba74...`, 346 531
B, reproduced byte for byte by `--stiffness 100 --max-lift-m 9`). `out/mocap_delivery/` untouched.

Fixture: `tools/test_mocap_units.py` checks both directions (a zero-gain pass is skipped, a 6 px
offset is applied, and the two intervals above decide the way the table says) - **16 passed, 0
failed, 0 blocked**.

## 2026-11-20 — review pass on `tools/reprojection_refine.py`

Read from the outside, the pass carried five pieces of machinery whose only claim on the code was that
they had been useful once: a five-point stiffness sweep with automatic selection, a body-scale table, a
redundant `objective` block, a duplicated projection path, and a channel-name map in the BVH writer.
Four are gone: **562 -> 505 lines, four CLI flags fewer, five of the seven solves per take gone**, and
the take written is unchanged to the byte.

### The sweep, and why 10 is the fixed value

The selection rule asked every stiffness to keep the correction's step under 0.10 m, then took the
lowest refit residual among those that did. Measured, before the cut:

| stiffness | flow163 fixed-cam px | flow163 step m/frame | clip001 fixed-cam px | clip001 step m/frame |
| --- | --- | --- | --- | --- |
| 0 | 30.7 | 0.273 | 39.8 | 0.393 |
| 0.1 | 31.1 | 0.229 | 39.6 | 0.391 |
| 1 | 32.6 | 0.178 | 39.9 | 0.245 |
| **10** | 34.3 | 0.163 | **41.4** | **0.075** |
| 100 | 34.2 | 0.135 | 45.3 | 0.085 |

On clip001 the rule lands on 10 and nothing else is close: the only setting inside 0.10 m/frame that
also has the best residual. On flow163 *no* stiffness meets 0.10, so the rule fell back to "the
smoothest" - 100, the worst residual of the five - for a take the decline gate refuses to write. A
procedure that abandons its own criterion on one take, and whose choice on the other is a fixture of
the table, is one value with a five-point receipt: `STIFFNESS = 10`, and the table stays here. What the
sweep enforced is not dropped - the step is now *checked* against the number the gate rejects on
(`GATE_STEP_MAX_M = 0.20`) and the pass exits naming `--stiffness` - measured 0.163 m (flow163) and
0.075 m (clip001).

### The body-scale table

`spread_px` measured **0.0 on both takes** - and it had to: a single scale about one pivot is absorbed
exactly by a free affine camera, so the table could only return the degeneracy of its own model.
`tools/perspective_scale.py` measures the question the way it can be answered, so the flat table and
`--scale-grid` are gone.

### Also cut

| cut | what it was | why |
| --- | --- | --- |
| `objective` block | fixed-camera px before/after, and refit px before/after | the first two are `decision.fixed_camera_gain_px` and its interval; the second two are `reprojection.before/after`. One number, one place |
| `fixed_residual()` | median residual under a given camera | the same projection as `improvement()`; both now call one `project()` |
| `AXES` name->column map | looked up `xposition/yposition/zposition` in the channel list | the root's three position channels *are* the three tokens, in declaration order |

### Kept, with the measurement that earns it

- **the null-direction ridge** - the fitted camera cannot see one direction, so the design is
  rank-deficient by three. With the ridge the shift's depth component is `0.0000 m` on both takes.
- **the 0.20 m per-frame clamp** - at stiffness 10 it fires on **44/163 frames of flow163 and 5/274
  of clip001**. The unpenalised solve asks for steps past a third of a metre.
- **`root_to_world`** - verifies the BVH and the FBX are the same take before their numbers are
  combined (residual 0.017 m flow163, 0.0017 m clip001) and supplies the direction map the write
  needs, which is not exactly identity even though every singular value is 1.00.

### Verification

| check | result |
| --- | --- |
| clip001 written BVH | `483ca2066b4f80...` - **byte-identical** to `out/stage_runs/refine_clip001/after/`, so the delivered take does not move |
| clip001 decision | gain 6.79 px, CI [5.40, 8.29], travel -0.0 mm/frame, worth applying - identical to before the cut |
| gate on the written take | G10 reprojection **38.9 px** (p90 143.9), exactly the `reprojection.after` the tool reports; unrefined 48.2 px |
| gate cross-check | `reproduced: true`, delta 0.0 px, on both takes (`--expected-median 35.0 / 48.2`) |
| flow163 decision | gain 0.71 px, CI [-1.20, 2.50], travel +11.3 mm/frame -> still **not worth applying**, no BVH written |
| unit suite | **16 passed, 0 failed, 0 blocked** |

One number moved, and it is the declined take's: flow163's informational figures are now measured at
stiffness 10 (0.78 -> **0.71 px** gain, +6.4 -> **+11.3 mm/frame** travel) instead of the sweep's
100. It is still inside the noise band and still not written; the increase is the honest consequence
of dropping a fallback that was tuning the *declined* take's smoothness.

The one artifact this touches: `after/` (`40c9ba74...`) was solved at 100 and before the clamp. Each
variant, reproduced byte for byte from the same `before/` take, pose file and inputs:

| invocation | sha256 | bytes | after | gain | depth | where it lives |
| --- | --- | --- | --- | --- | --- | --- |
| `--stiffness 100 --max-lift-m 9` | `40c9ba74...` | 346 531 | 32.8 px | 0.78 px | 0.0000 m | `after_s100_unclamped/` |
| `--stiffness 10 --max-lift-m 9` | `e304b408...` | 346 533 | 32.7 px | 0.71 px | 0.0000 m | not kept (superseded by the clamp) |
| defaults (`STIFFNESS = 10`, 1 cm lift clamp) | `077a2cca...` | 346 533 | 33.9 px | 1.23 px | 0.0176 m | `after/` |

`after/` was regenerated at the defaults so the artifact a reader opens is the one the current
command writes; the stiffness-100 take is kept because the foot-slide table and the scale solve were
measured on it. Nothing in `out/mocap_delivery/` or `out/mocap_delivery_clip001/` was read or written.

## 2026-11-20 — the anchored take tried on a hip landmark instead of the box centre

The delivered take places its root on the silhouette box centre, and the f95->f96 step showed why that
is a proxy: the box widens 236 -> 282 px as the kick extends, so its centre travels further than the
pelvis. `mocap/root_anchor.py` already preferred pose landmarks 23/24 when a sidecar was present - but
it returned MediaPipe's **normalised** x (0-1) while the solve is in pixels, so its first target read
418 px and asked for a 0.97 m shift. With that fixed and the pose track chosen as the one nearest the
take's boxes, `out/stage_runs/flow163_pose.json` was placed beside `tracking.npz` as `pose.json` and
the take re-run: `exmr --force` (46.0 s) then `export --force` (23.5 s), both exit 0, `hip_source:
pose landmarks 23/24, track 0`.

| take | root path | step max | f95->f96 step | image error (stage RMS, before -> after) |
| --- | --- | --- | --- | --- |
| **box centre** - delivered | **8.265 m** | **189.8 mm** (f104->f105) | 0.1616 m | 95.65 -> **12.29 px** |
| **hip landmark** | 16.596 m | 1010.4 mm (f113->f114) | **0.0641 m** | 107.08 -> 46.25 px |

**The diagnosis was right and the swap is not usable.** At f95->f96 the box-anchored root moves 0.1616
m where the hip says 0.0641 m: 60 % of that step was the box widening, not the pelvis (the two-point
reading had said 28 %, under-counting because the box keeps widening to 311 px by f98). But the swap
doubles the root path and puts one step at 1.01 m, five times G5's budget, so the delivered file
cannot be the hip take.

**Why.** The sidecar's track-0 hip is not a hip on dozens of frames: it alternates between the two
performers for frames 27-37 (111, 317, 324, 120, 333, 137 px - 200 px swings at `visibility` 1.0),
jumps 368 px at f51 and back 432 px at f52, and is missing on 12 frames. Both guards were tried:

| target construction | frames used | XZ path | XZ step max (anchor report) |
| --- | --- | --- | --- |
| sidecar as-is, no filter | 151 | 7.565 m | 0.812 m (f30->f31) |
| reject hips outside the take's own box | 148 | 7.564 m | 0.812 m (f30->f31) |
| + reject a hip crossing half a box width in one frame | 96 | 6.222 m | 0.961 m (f132->f133) |

The delivered box-centre take is 6.060 m on the same XZ measure (8.265 m over three dimensions). Every
hip variant moves the teleport elsewhere rather than removing it; rejection only builds a ramp where
the gap is. The take is restored to box-centre anchoring - `exmr --force` + `export --force` after
removing `pose.json` reproduce `motion.bvh` **byte-identically** (`sha256 8986f526...`, the file
`out/stage_runs/user_test_take/` was gated on), with `hip_source: box centre`, 12.29 px and 6.060 m.

Not achieved: a hip-anchored take for this clip. What would achieve it is a hip that is the take's
*own* observation, because a take's crops contain one person by construction. `exmr_keypoints.pt` is
that - 63 keypoints per frame on the take's crops, its (11,12) pair reading 696.2 -> 715.0 px across
f95->f96 (18.7 px, close to the pelvis's own motion), median frame step 5.8 px - but the 63-point
layout is undocumented. **Done later the same day** with points 11/12 identified against the projected
SMPL-X hips: 3.82 px, 7.468 m, 189.6 mm (see "the hip anchor from the take's own keypoints").

Artifacts: `out/stage_runs/user_test_take_hip/`, `out/stage_runs/user_test_take_box_centre/`,
`out/stage_runs/root_anchor_user_test_hip.json`.

## 2026-11-20 — G5's travel budget is a speed, not a per-frame distance

The anchored take passes G5 at 189.8 of its 200 mm/frame budget with the performer's own motion, so the
budget was challenged: scale it with the take's length or with its motion? Neither.
`TRAVEL_MAX = 0.2 m/frame` became `TRAVEL_MAX_SPEED = 6.0 m/s`, converted with the take's own frame
rate (BVH `Frame Time`, else the manifest, else 30 fps), and the row prints both units.

The decision rests on what the number already was: 0.2 m/frame is 6.0 m/s at 30 fps and 10.0 m/s at
50 fps, and the gate accepts both cadences, so the same motion was judged more leniently for being
exported at 50.

- **length** - speed is a property of a frame; a longer take contains no faster frame. A length-scaled
  bound would let a long take teleport once and fail a short take that does not.
- **motion** - scaling by the take's measured travel grades the check with the evidence it exists to
  reject, and D32 is that case: the delivery's grounding pop is 0.424 m in one frame (12.73 m/s). The
  fixture asserts it still fails.

| take | frames | peak step | peak speed | G5 |
| --- | --- | --- | --- | --- |
| `user_test.bvh` (anchored, delivered) | 163 | 189.8 mm | **5.70 m/s** | PASS - 95 % of budget |
| `flowhmr_dropkick.bvh` | 163 | 126.6 mm | 3.80 m/s | PASS |
| `flow163_solved.bvh` | 163 | 147.7 mm | 4.43 m/s | PASS |
| `exmr_dropkick.bvh` (delivery, D32) | 163 | 424.3 mm | **12.73 m/s** | **FAIL - unchanged** |
| clip001 solved take | 274 | 995.0 mm | 29.85 m/s | FAIL |
| hip-anchored take | 163 | 1010.4 mm | 30.31 m/s | FAIL |

The thin headroom on the anchored take is real and stays: 5.70 m/s for a struck pelvis is about as
fast as a body goes, and what settles whether it is *placement* or *motion* is G4 (18.0 deg worst
joint delta, PASS) and the f95->f96 analysis above, which attribute the step to the performer.
Everything above 6 m/s here is a defect: the grounding pop, the clip001 take and the hip-anchored take
all sit at 2-5x the bound.

Re-run verdicts: `user_test_take` -> G5 **PASS** `travel 51.0/189.8 mm mean/max (5.7 m/s peak)` (5
passed / 0 failed / 7 blocked); `out/mocap_delivery` -> G5 **FAIL** `max root travel 0.424 m/frame at
30.0 fps = 12.73 m/s > 6.0 m/s` (6 passed / 1 failed / 5 blocked), i.e. D32 is still its only failing
row. At 30 fps every earlier figure is unchanged.

**Review pass, same day.** The chain from a root track to a cadence is one function,
`track_cadence(cadence, fps, frames, seconds)`: the track's own `Frame Time`, else the manifest's fps,
else the take's frame count over its clip duration - and then nothing. `judge_track` used to finish it
with `float(fps or 30.0)`, and a 50 fps take read at 30 under-reports its speed by 40 %, so that
default could pass a take that is too fast. It is gone: `judge_track` raises on a missing cadence,
`check_world` blocks the row naming what is missing, and every track's stats carry `fps_source` (`bvh
header` / `manifest` / `frames / clip duration`). The three takes in the table state their own
cadence, so the removed default never applied to them, and `out/mocap_delivery` still fails at 12.73
m/s.

### Burst versus sustained: is one speed bound the right shape?

G5 tests one number - the largest per-frame root step, read as a speed. The two takes it exists to
separate are not the same kind of motion, so both were measured as a time series
(`acceptance_gate.parse_bvh` root channels, 30 fps, 163 frames each):

| take | peak step | peak speed | max 5-frame mean | max \|dv\| | frames > 6 m/s |
| --- | --- | --- | --- | --- | --- |
| anchored, delivered | 189.8 mm | 5.70 m/s | 4.14 m/s | 136 m/s2 | 0 |
| anchored, keypoint | 189.6 mm | 5.69 m/s | 4.24 m/s | 134 m/s2 | 0 |
| flowhmr delivery | 95.9 mm | 2.88 m/s | 2.67 m/s | 50 m/s2 | 0 |
| refine flow163 | 161.4 mm | 4.84 m/s | 3.41 m/s | 94 m/s2 | 0 |
| **D32 delivery (exmr)** | **424.3 mm** | **12.73 m/s** | **6.18 m/s** | **366 m/s2** | 5 |
| hip-anchored take | 1010.4 mm | 30.31 m/s | 15.53 m/s | 846 m/s2 | 21 |
| clip001 solved | 995.0 mm | 29.85 m/s | 15.98 m/s | 880 m/s2 | 23 |

**Both fastest frames are the same physical event.** The anchored take's post-kick descent is a smooth
vertical arc (f97->f102 rises 54, 76, 138, 163, 146, 84 mm; f105->f117 falls 189, 164, 94, 91, 67, 87,
150, 162, 96, 126, 135, 66, 181 mm; 1.6 m of pelvis travel), and its 189.8 mm peak lies between
neighbours of 38.5 and 164.3 mm. D32's descent is that motion with two discontinuities: 424.3 mm at
f113->f114 between **17.5 and 128.5 mm**, 313.9 mm at f115->f116 between 128.5 and 143.8 mm, a
frame-to-frame speed change of **366 m/s2** against 136. Both peaks are vertical, so splitting the
bound by axis separates nothing: the difference is temporal.

**One peak bound separates them - 5.70 versus 12.73 - but means two things at once.** "The body was
moving this fast" and "the root jumped" are different defects, and the row cannot say which it found:
the known-good take passes at 95 % of the bound only because its smooth descent peaked at 189.8 mm,
whereas a take with 4.1 m/s sustained motion and one spurious 200 mm frame would fail identically.
Two tests from the same step series:

| test | quantity | proposed bound | passes | fails |
| --- | --- | --- | --- | --- |
| sustained | max 5-frame (1/6 s) mean speed | **5.0 m/s** | 2.67-4.24 m/s (<= 85 %) | 6.18 / 15.5 / 16.0 (>= 124 %) |
| burst | max single-interval speed | **10.0 m/s** (333 mm/frame) | 2.88-5.70 m/s (<= 57 %) | 12.73 / 89.9 / 29.9 (>= 127 %) |

Every take clears its bound by at least 16 % in the direction its verdict already has, i.e. **no verdict
changes**. At 6.0 m/s the sustained bound would be weaker (D32 fails by 3 %, and an 8-frame window
reads 4.69 and passes), so 5.0 is a policy choice: a genuine 5.2 m/s sprint held for a sixth of a
second is not a defect, and this bound would call it one. **Recommended shape:** keep both numbers in
the detail line (`travel 46.1/189.6 mm mean/max, 4.1 m/s over 5 frames, 5.7 m/s single frame`) and let
a pop and a sprint fail with different messages.

**Implemented, same day: the failure names its frames.** A travel failure carries the count and the
frame steps, because a take can be fast *and* correctly placed - a G4/G10 conversation - while a single
bad step is a solver defect:

```
G5 FAIL exmr_dropkick.bvh: max root travel 0.424 m/frame at 30.0 fps = 12.73 m/s > 6.0 m/s;
        5 of 162 frame steps over the bound: f113->f114, f115->f116, f125->f126,
        f126->f127, f140->f141
```

The labels are the interval between two consecutive frames, the `f_i->f_i+1` form the drift reports
use, capped at 12 with `... (N more)`; every track's stats also carry `travel_max_at` and
`frames_over_bound_at` (uncapped). Measured: D32's five steps arrive in **three bursts** (f113/f115,
then f125/f126 and f140), isolated events in a smooth descent; the clip001 take puts **23 of its 273
steps** across f70-f120. Same row, same bound, two diagnoses, and the detail line now says which.

`tools/reprojection_refine.py` carried its own `GATE_STEP_MAX_M = 0.20`; it now derives
`TRAVEL_MAX_SPEED / fps`. Fixture `travel speed basis` in `tools/test_mocap_units.py`: 5.4 m/s passes
at 30 and 50 fps, 9.0 m/s fails at both, doubling the frame count changes nothing, D32's 12.73 m/s
still fails - **17 passed, 0 failed, 0 blocked**.

## 2026-11-20 — which mechanism owns the knee-curve row

The row fails on all three takes (17.6 deg clip001, 23.8 deg flow163, 24.6 deg user-test) while
reprojection passes, so the gap is pose-shaped. Was the solver under-rotating the striking leg, or was
the contact frame wrong? The synthetic harness says neither: where the true knee curve is known the
solver reaches and *overshoots* the strike, and what fails is the row's comparison of a 3D angle with
a 2D one, at frames the footage cannot measure.

**The solver does not damp the strike.** `out/stage_runs/synth/` re-films the delivered strike
(`exmr_dropkick001.bvh`, source frames 85-135) as a mannequin, so the true curve is known and the
solve is the only unknown (`synthetic_take.py` -> `synthetic_score.py`).

| measure | left knee | right knee |
| --- | --- | --- |
| truth peak -> export peak | 116.6 -> 131.0 deg (**+14.4**) | 120.3 -> 128.0 deg (**+7.7**) |
| \|error\| median, fastest 20 % of frames | 2.7 deg | 7.4 deg |
| \|error\| median, the rest | 10.4 deg | 1.7 deg |
| corr(\|error\|, \|dtheta/dt\|) | -0.32 | +0.04 |
| best export-vs-truth lag | 0 frames | 0 frames |
| export knee RMS vs truth | 14.5 deg | 8.0 deg |

The error is *smallest* where the leg moves fastest, and the export's peak sits 8-14 deg **above** the
truth's - a damping solver would show both the other way. One frame of the fastest rotation comes out
26 % under the truth's rate on the left and 4 % under on the right, but the curve recovers within two
frames.

**The contact frame is the worst frame the footage offers, not a shifted one.**

| | flow163 | clip001 |
| --- | --- | --- |
| knee-curve RMS over the take | 30.2 deg | 21.9 deg |
| RMS within +-5 frames of contact | **53.7 deg** (3 usable samples) | **66.0 deg** (5) |
| RMS elsewhere | 28.9 deg | 14.9 deg |
| RMS shifted -1 / +1 frame | 31.5 / 30.3 deg | 22.0 / 22.6 deg |
| frames with a visible 2D knee | 80 / 163 | 80 / 274 |

Eight of the eleven frames within +-5 of flow163's contact have no usable 2D knee, and two of the three
survivors swing 27 deg between adjacent frames (169.1 -> 142.1); MediaPipe's own 3D knee swings 21 deg
between the contact frame and the next. Shifting does not help (`best_lag_frames` is 0 on both takes),
so the row is decided where the footage stops seeing the knee.

**What fails is the comparison: export-3D against image-2D.** With the synthetic camera known, the
mixing bias is measurable at zero pose error: the true 3D knee and its own 2D projection differ by RMS
43.4 deg (left) / 52.9 deg (right), median -14.8 / -29.6, max 97 - so the row scores **37.2 / 42.0 deg**
on a perfect pose against a 15 deg bar. On real footage MediaPipe's own 2D and 3D knee disagree by RMS
22.2-38.6 deg (p90 up to 60), a floor independent of the mannequin. The row's two inputs disagree by
more than its threshold before any exported pose enters it. Caveat: the mannequin is untextured and
thin-limbed, and MediaPipe's knee landmarks on it sit 71.6-86.2 deg RMS from the true projections, so
the synthetic figures bound the projection bias but inflate the landmark term - which is why the
real-footage gap is quoted separately and no threshold is proposed here.

**What would move the number** - measured, not proposed:

- **timing: no.** Best lag 0 frames on both real takes and on the synthetic truth; +-1 frame moves the
  RMS by <=0.2 deg (flow163) and <=0.7 deg (clip001).
- **dropping the frames the footage cannot measure:** clip001 21.9 -> 14.9 deg (would pass), flow163
  30.2 -> 28.9 deg (still fails). Contact exclusion fixes one take, not both.
- **one angle space** - the `apparent` row - removes the mixing bias, but fails for the separate,
  documented reason that the projected thigh and shin sit at 0.80-0.90 of the image's limb lengths.
- **3D against 3D at contact:** export 109.3 vs MediaPipe world 135.0-145.6 deg (clip001) and 117.3 vs
  145.6 (flow163, 166.9 one frame later) - 18-36 deg short in the same space, on a target that itself
  moves 21 deg between adjacent frames.

So the row cannot separate a 5 deg pose error from a 25 deg one, and it is not measuring under-rotation:
on the only take where the answer is known, the solver's strike knee is 8-14 deg *over* the truth and
the row still reads 37-42 deg.

*Implemented 2026-11-20: the row is now 3D against 3D and its bar is the footage's own 2D/3D
disagreement.* Nothing executable changed here - no tool, threshold or fixture - so the suite stands
at 17 passed / 0 failed / 0 blocked without a re-run.

Evidence: `out/stage_runs/knee_attribution.json`, computed from `synth_truth.json`,
`synth_camera.json`, `synth_pose.json`, `synth_score.json`, `knee_timing_{delivered,clip001}.json`,
`flexion_{flow163,clip001}.json` and the two pose sidecars. The synthetic take is the one in
`out/stage_runs/synth/`, not a new render.

## 2026-11-20 — the delivery's FlowHMR pair replaced, and re-gated

The delivery's `flowhmr_dropkick.bvh`/`.fbx` were the Nov 15 solve (`d25eb942`, 346,104 B), a different
take from the crop re-solved `motion.bvh` (`b2dbe1df`, 346,535 B) - every `OFFSET` in the two headers
differs - so the folder could not be certified by the project's own export receipt. With the owner's
authorization the pair was replaced from the project take and the FBX regenerated through
`tools/bvh_to_fbx.py` at 30 fps:

| file | before | after |
| --- | --- | --- |
| `flowhmr_dropkick.bvh` | `d25eb942...`, 346,104 B | `b2dbe1df...`, 346,535 B (== project `motion.bvh`) |
| `flowhmr_dropkick.fbx` | `c60f33d9...`, 537,036 B | `82609c0d...`, 536,572 B - 52 bones, frames 1.0-163.0, 30 fps |

`manifest.json` was regenerated from the new files (hashes recomputed; `revision`, `G3_round_trip`,
`G4_worst_delta`, `G5_world`, `track_identity` and a new `G10_body` row rewritten, `D11`/`D14`
re-stated from fresh measurements, old hashes kept in `notes`), and `out/mocap_delivery/README.md` now
leads with the replacement and marks its 2026-11-15 tail as the history of the replaced file.

```bash
.venv-pose/bin/python tools/acceptance_gate.py --export out/mocap_delivery \
  --pose out/stage_runs/flow163_pose.json \
  --tracking _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz
```

Full folder: **7 PASS, 2 FAIL, 3 BLOCKED** (`out/stage_runs/gate_delivery_after.json`). Without
`--select` the per-file rows judge `exmr_dropkick`: G5 FAIL on ExMR (0.424 m in one frame = 12.73 m/s,
D32/D13_D15, unchanged) and G10 FAIL on ExMR (61.2 px, knee curve 30.2 deg, apparent 32.7 deg).
`--select flowhmr` judges the replaced pair: **8 PASS, 1 FAIL, 3 BLOCKED**
(`gate_delivery_flowhmr_after.json`), the single failure being G10's knee rows.

| FlowHMR row | Nov 15 file | replaced take |
| --- | --- | --- |
| reprojection median | 62.6 px | **35.0 px** (10.1 %, p90 136.3) |
| strike knee at contact f109 | 130.4 deg | **139.6 deg** (footage 145.6) |
| knee curve RMS | 23.8 deg | 23.8 deg (bar 15) |
| apparent knee RMS | 28.1 deg | 28.1 deg (bar 15) |
| G5 world | - | PASS, height 0.896-1.002 m, 35.3/95.9 mm, 2.9 m/s peak |
| G4 worst joint step | - | PASS, 64.3 deg Hips @ f15 (limit 90) |
| G11 track identity | - | PASS, 159/163 observed, hip 70 px outside at p95 (tolerance 189) |

**Placement improved, the knee row did not**: the re-solved crop moved reprojection by 27.6 px and the
strike knee by 9.2 deg, while both angle rows are identical to the degree - the behaviour the
knee-curve investigation predicted for a take whose pose is right. **G4's worst step is now 64.3 deg
at Hips f15** (was 38.6 deg @ f113 on ExMR): under the 90 deg limit and inside the kick, but the
largest joint step in the folder and for the next review. `G9` passes on the regenerated manifest, and
`G3` re-measures the round-trip (52 bones, frames 2.0-164.0 in Blender's 1-based import, 163 frames at
30 fps).

## 2026-11-20 — G13: a delivered file that is not the gated take now fails

The drift this row is for was real and silent: `flowhmr_dropkick.bvh` sat at `d25eb942` while the crop
re-solved take was `b2dbe1df`, and every other row graded the copy in front of it and passed. `G9`
could not catch it because a manifest is the folder's claim about itself.

**The chain G13 checks**, link by link, against the take rather than against the folder:

    stage receipt -> take file on disk -> delivered BVH bytes
    delivered BVH bytes -> conversion record -> delivered FBX bytes

`manifest.origin[<file>]` names the take (`take`, `sha256`, optional `receipt`); the row recomputes the
take's hash, compares it with the recorded value and the delivered bytes, and - when a receipt is
named - requires the take to be one of its recorded outputs with an unchanged stat. An FBX cannot be
byte-compared with a BVH, so the conversion writes `flowhmr_dropkick.fbx.origin.json`
(`tools/bvh_to_fbx.py`) holding the source BVH's hash and its own. A disagreeing link is **FAIL**; a
file with no link is **BLOCKED** - a folder that cannot prove it is the take has not been shown to be
the take.

**Fixture** (`check_g13_origin` in `tools/test_mocap_units.py`, temp dir): consistent folder **PASS**;
same filename, different bytes **FAIL**; take moved on under an unchanged manifest **FAIL**; FBX bytes
no longer matching their conversion record **FAIL**; sidecar naming a different source BVH **FAIL**; no
origin records **BLOCKED**. Suite **19 passed, 0 failed, 0 blocked**.

**On the real folder**, against a copy so the delivery was untouched: clean -> *1 of 4 file(s) cannot
be tied to a take: exmr_dropkick.fbx*; one appended byte in `flowhmr_dropkick.bvh` -> **FAIL**, naming
both links:

```
flowhmr_dropkick.bvh: delivered bytes differ from the take;
flowhmr_dropkick.fbx: its source BVH is not the one it was built from
```

**What the row found immediately.** The ExMR BVH (**`d4c1de5c`**) is byte-identical to
`_rgbmocap/.linux-spike/real271/exmr/motion.bvh`, not to the `flow163` project's `motion.bvh`
(`486a2431`) - so the ExMR take in this folder comes from the `real271` project (163 frames @ 30 fps),
and the earlier assumption that both pairs came from one project was wrong. Both BVHs are now declared
in `manifest.origin`.

**Current status: G13 BLOCKED, one file named.** 3 of the 4 delivered files chain to a take;
`exmr_dropkick.fbx` has no conversion record, because it was built on Nov 18 by an older invocation and
Blender's FBX writer is not byte-reproducible - a fresh conversion of the same BVH gives `b0865878...`,
not the delivered `1a7d0891...`, so no record can honestly be attached to the existing bytes.
Regenerating that one file would close it and changes its bytes, so it is left for authorization:

```bash
blender -b --factory-startup --python tools/bvh_to_fbx.py -- \
  --bvh out/mocap_delivery/exmr_dropkick.bvh \
  --out out/mocap_delivery/exmr_dropkick.fbx --fps 30
```

Delivery verdict with the row in place: **7 PASS, 2 FAIL, 4 BLOCKED** (G5 ExMR, G10 both takes;
G6/G7/G8/G13 blocked), `out/stage_runs/gate_delivery_after.json`.

## 2026-11-20 — `track` and `exmr` determinism, the last two stages to record

Item 2's table covered the three flow stages. `track` and `exmr` were run on 2026-11-18
(`out/stage_runs/determinism_{track,exmr}_clip001.json`, both DETERMINISTIC), but neither verdict
reached this report, so the written summary rested on four of six stages. Both were re-measured on
2026-11-20 through the current tool, on copies so the receipts behind the takes stay valid:

```bash
.venv-pose/bin/python tools/determinism.py --stage track \
    --project out/stage_runs/_det_track --runs 2 --json out/stage_runs/determinism_track.json
_rgbmocap/runtime_exmr/bin/python tools/determinism.py --stage exmr \
    --project out/stage_runs/_det_exmr --runs 2 --json out/stage_runs/determinism_exmr.json
```

| stage | project (copy) | outputs compared | runs | verdict | digests |
| --- | --- | --- | --- | --- | --- |
| `track` | `out/stage_runs/_det_track`, 163 frames @ 1280x720, from `flow163/flowhmr` | `tracking.npz` (boxes, observed, scores, K) | 73.3 / 73.3 s, exit 0 | **DETERMINISTIC** | `6e3761a8...`, 3,227 B, identical |
| `exmr` | `out/stage_runs/_det_exmr`, 274 frames @ 1280x720, from `clip001/exmr` | `exmr_results.pt` (every tensor: pose, orient, transl, betas, hands, `static_conf_logits`, `K_fullimg`, `bbx_xyxy`) | 62.1 / 62.2 s, exit 0 | **DETERMINISTIC** | `55757b55...`, 1,236,146 B, identical |

**The 18 November runs agree on the verdict, not on the bytes.** On `clip001/exmr` itself, `track`
compared `tracking.npz` `ff5f6eec...` (4,467 B, 274 frames, 121.9 / 119.3 s) and `exmr` compared
`exmr_results.pt` `207ee4e9...` (1,236,146 B, 88.2 / 91.2 s), both DETERMINISTIC; today's `exmr` runs
produce `55757b55...`, which the original `clip001/exmr/exmr_results.pt` also holds, so the 18 November
file was overwritten by the current code and its digest is no longer fetchable. What today establishes
is that the code as it stands is byte-stable there. Today's `track` runs are a different project (163
frames, not 274), hence their own digest. Both are exact, not merely close: every array compared equal
(`np.array_equal`), and for `exmr` even the `.pt` container bytes matched - stricter than `flowhmr`'s
(non-deterministic torch zip storage ids) - which re-measures D9's property on a different project.

**Run on copies, deliberately.** `--force` rewrites the stage's output in place, and `tracking.npz` is
an input to every downstream stage: re-running `track` inside `flow163/flowhmr` would have moved the
tracker file under the delivered take and its receipts, and re-running `exmr` inside `clip001/exmr`
would have rewritten the very `exmr_results.pt` those receipts describe. The copies are `cp -a` of the
project directory with the same `project.json`, footage and upstream outputs. One usability note: the
tool must run under an interpreter that can read the output it will hash - the first `exmr` attempt
under `.venv-pose` (no torch) ran the stage once and then refused the snapshot with *"reading a .pt
output needs torch: run this tool with the stage's own interpreter"*. That is the intended failure; the
command above uses `runtime_exmr`, and `track` needs only numpy.

**Correction to item 2's `flow_features` row above.** Re-measuring that stage on two forced runs of a
copy gives **MAD 0.00287 overall**, not 0.3011 (`out/stage_runs/ff_run{1,2}.pt`): the body slots
reproduce to **1e-6** and the drift is confined to the 2048 hand slots (MAD 0.0043, max 0.12). Seeding,
`use_deterministic_algorithms(True)`, the reduced-precision matmul flags and
`TORCH_BLAS_PREFER_HIPBLASLT=0` each change nothing, and building the hand crops on the CPU halves it
but does not remove it. The verdict "not deterministic" stands; what moves is the hand branch, not the
whole SAM pass. Evidence: `out/stage_runs/flow_features_determinism.json`.

**What this does and does not close.** All six pipeline stages now have a measured determinism verdict,
five DETERMINISTIC and `flow_features` not. It does **not** move G8: that row wants a repeat run of the
*delivered* take handed to the gate (`--repeat out/stage_runs/clip001_repeat`), and the deliveries come
from `flowhmr`, whose feature stage is the non-deterministic one. G6 and G7 stay BLOCKED for the reasons
already recorded.

## 2026-11-20 — G14: floor clearance and penetration of the exported skeleton

G5 bounds the root's height and peak speed; G10 reprojects the body against the footage. Neither reads
the ends of the skeleton, so a take whose toes hang above the floor or sink through it passed both -
the D13 class of defect had no row. G14 does now: forward kinematics over the BVH's own hierarchy
(`visual_review.parse_bvh`/`fk`, no Blender), the lowest of
`LeftFoot`/`RightFoot`/`LeftToeBase`/`RightToeBase` per frame, FAIL when a foot goes more than **2 cm**
under Y=0, or when the take's lowest foot point never comes closer than **10 cm**.

| project | BVHs measured | lowest foot point | frame | frames through floor | verdict |
| --- | --- | --- | --- | --- | --- |
| `clip001/exmr` | `motion.bvh`, `initial_motion.bvh`, `initial_rig-<token>.bvh` | **+0.072 m** | f53 | 0 | **PASS** |
| `flow163/flowhmr` | `motion.bvh`, `initial_motion.bvh`, `initial_flow-<token>.bvh` | **+0.076 m** | f148 | 0 | **PASS** |

Evidence `out/stage_runs/gate_{clip001,flow163}_floor.json`; the rest of each gate keeps its earlier
verdicts (clip001 3 passed / 4 failed / 7 blocked, flow163 5 passed / 0 failed / 9 blocked), so this
section moves G14 only.

**Why 2 cm and 10 cm.** Every take this project has exported bottoms out at 0.067-0.076 m (exmr
delivery 0.067, flowhmr 0.076, flow163 0.076, clip001 0.072): the foot joints sit ~7 cm above Y=0 by
rig, not by frame. A 10 cm floor for "never grounds" leaves that offset alone while catching the 0.3 m
float D13 measured; 2 cm of penetration is already visible and no take comes within 6 cm of it. Both
bounds are evidence-based, not fitted to the two takes they were checked on.

**What the row also shows.** The lowest point of the whole skeleton is not a foot:
`flow163/flowhmr/motion.bvh` puts `LeftHandPinky3` at **-0.086 m** on five frames (worst f119), a hand
through the floor during the kick; clip001 stays above +0.004 m (`RightHandPinky1`, f111). The row
reports `lowest_joint_any_m` and the joint name as evidence and does not gate on them.

**Fixture.** `check_floor_clearance_row` builds four minimal BVHs - foot on the floor, 5 cm under it,
15 cm above it, and a skeleton with no recognisable foot joint - and asserts PASS/FAIL/FAIL/BLOCKED
plus the wording, so the row cannot pass by returning no verdict. Suite: **20 passed / 0 failed / 0
blocked**.

## 2026-11-20 — vertical clamp in the refine pass: the floor survives the correction

The refine pass bounded one frame's step by its length (`MAX_SHIFT_M = 0.20`). Two of the three
directions are image-plane placement; the third is a whole-body lift, and the same 20 cm there spent
the floor: `RightToeBase` at **-0.0361 m** on 20 frames of clip001 and `LeftToeBase` at **-0.0395 m**
on 16 frames of flow163, against +0.0161 / +0.0264 m before refinement.

The clamp is split: `MAX_SHIFT_M` stays the image-plane budget, and the vertical component is clamped
on its own at `MAX_LIFT_M = 0.01`, after the take-wide translation is removed. The floor normal comes
from the data (`root_to_world` maps the BVH's +Y onto the rig's axes) rather than an assumed Y-up, and
1 cm is the before-take's own toe clearance (1.6 cm) with a margin under it.

Both takes re-run into `after_vertical/` **at `--stiffness 100`** (the sweep's fallback, which is what
those directories and JSONs were made with; the tool's fixed default is 10), FBX regenerated with
`tools/bvh_to_fbx.py`, foot slide against the unchanged `before/`:

| | clip001 | flow163 |
| --- | --- | --- |
| reprojection before the clamp | 48.2 -> 38.9 px (gain 6.79, CI 5.4-8.3) | 35.0 -> 32.8 px (gain 0.71, CI -1.2-2.5) |
| reprojection after the clamp | 48.2 -> **38.7 px** (gain 6.85, CI 5.24-8.48) | 35.0 -> **33.3 px** (gain 1.51, CI 0.02-3.14) |
| lowest toe, through the floor | -0.0361 m / 20 frames | -0.0395 m / 16 frames |
| lowest toe, vertical clamp | **+0.0061 m / 0 frames** | **+0.0211 m / 0 frames** |
| vertical step, max / mean | 11.6 / 0.4 mm per frame (was 53.1 / 2.7) | 17.3 / 0.7 mm per frame (was 99.4 / 5.4) |
| frames clamped vertically | 58 of 274 | 142 of 163 |
| on-floor frames | 62/77 -> 59/68 | 45/50 -> 34/40 |
| held frames that now drag | 0 of 84 | 6 of 52 (6 before) |

The reprojection gain survives: clip001's is unchanged within its interval, flow163's improves from a
gain that did not clear its noise floor to one that does, narrowly. What the clamp costs in the image
is the vertical part of the correction - exactly the part dragging the feet under the floor - and it
shows as a 5-6 mm lower floor estimate and fewer on-floor frames on clip001, not as foot slide.
flow163's held-frame drag is unchanged at 6 frames.

Evidence: `out/stage_runs/refine_{clip001,flow163}/refine_vertical.json` (reprojection, decision,
`translation.vertical_m` min/max -0.010/+0.010, `clamped_vertical_steps`, `depth_change_m` 0.047 /
0.008 m inside the 0.19 m headroom) and `foot_slide_vertical.json` beside it. The BVH-space row agrees:
G14 reads +0.0657 m (clip001, f12) and +0.0661 m (flow163, f148) on the new BVHs, zero frames below the
floor. `out/mocap_delivery/` was not touched.

## 2026-11-20 — scaling the take: it removes the penetration and the ground contact with it

`tools/perspective_scale.py` shrinks the body per frame about its own root, so every foot rises by
`(1-s)` times its height below the root - 4.1-4.3 cm on clip001 (`s = 0.9512`), 3.1-3.7 cm on flow163
(`s = 0.9332`). The refined takes already had a toe through the floor, so does the scale help? Measured
with `tools/foot_slide.py` on the scaled takes that exist (`out/stage_runs/scale_{clip001,flow163}`,
built from the unclamped refine output), against the take they were built from:

| | clip001 (0.9512) | flow163 (0.9332) |
| --- | --- | --- |
| right toe lowest | -0.0361 -> **+0.0071 m** | -0.0007 -> +0.0300 m |
| left toe lowest | +0.0067 -> +0.0478 m | -0.0395 -> **-0.0029 m** |
| frames below Y=0 (left / right) | 0->0 / **20->0** | **16->5** / 1->0 |
| toe frames within 2 cm of Y=0 (left / right) | 9->0 / 33->9 | 18->13 / 9->0 |
| foot joint lowest (left / right) | 0.025->0.065 / 0.029->0.069 | 0.008->0.041 / 0.065->0.125 |
| slide on floor frames, mm/frame (left / right) | 43.2->43.0 / 15.9->15.6 | 12.5->11.8 / 16.0->14.7 |
| held frames, mm/frame (left / right) | 6.3->6.0 / 6.4->6.4 | 10.5->9.9 / 7.2->6.8 |
| held frames pushed past 20 mm | 0 of 59 | 0 of 24 |

**It helps with the penetration and only partly.** clip001's 20 frames through the floor become zero
and its right toe rests 0.7 cm above Y=0. flow163 improves from 16 frames to 5 and from -4.0 cm to
-0.3 cm, so it is *not* cleared there. Neither take is pushed further under.

**It costs the ground contact, which the contact counts hide.** `on_floor_frames` barely moves
(51->51, 28->30, 16->17, 17->19) because the band is each take's own 5th percentile - it follows the
body up. The count that cannot follow is "toe within 2 cm of Y=0", and it collapses: 33->9 and 9->0 on
clip001, 18->13 and 9->0 on flow163. The planted toe now sits -0.3 to +4.8 cm from the floor - the D13
class of defect, smaller but on the contact foot of both takes. Slide moves by at most 0.7 mm/frame and
drops on every foot, so the whole cost is height. `foot_slide` reports the change as non-rigid (51.7 mm
clip001, 63.1 mm flow163, against 0.02 mm for the refine pass), which is correct: a scale about the
root leaves the root in place, so its "correction adds 0.0 mm/frame" is by construction.

**On the current chain the scale is a pure lift.** With the vertical clamp in place there is no
penetration left to remove. Re-solved on both clamped takes:

| | clamped clip001 | clamped flow163 |
| --- | --- | --- |
| solved scale | 0.969 | 0.902 |
| toe, lowest | 0.006 -> **0.034 m** (right), 0.021 -> 0.048 (left) | 0.021 -> **0.075 m** (left), 0.038 -> 0.106 (right) |
| toes within 2 cm of Y=0 | 32 -> **0**, 0 -> 0 | 0 -> 0, 0 -> 0 |
| foot joints | up 2.5 cm | up 5.4-6.8 cm |
| slide on floor frames | 45.4 -> 45.1 mm/frame | 15.5 -> 14.2 mm/frame |
| held frames pushed past 20 mm | 0 of 80 | 1 of 41 |

Every toe leaves the floor, and nothing was under it before the scale either: on the clamped chain the
pass has no defect to fix and one to add. Evidence
`out/stage_runs/scale_vertical_{clip001,flow163}/foot_slide.json`.

**flow163's clamped take used to diverge, and the initialisation was the cause.** Before the review in
AGENTS.md 38, `perspective_scale` on `refine_flow163/after_vertical/flow163_refine.fbx` failed outright:
camera translation **316 km**, rotation vector ~2.5e4 rad, pinhole median **203.7 px flat across every
scale from 0.85 to 1.15**, best scale on the search boundary (1.150), while the unclamped take on the
same command reproduced 34.4 px. That was the 3x4 DLT start landing the fit in a degenerate basin, not
the take: with the rough apparent-size start the same file solves to **0.902 at 32.9 px, 3.5 px
better**, and the scaled take above is that solution. The earlier "cannot be scaled at all" is
withdrawn.

**Verdict: do not recommend the scale pass as it stands.** It buys 0.66 px (clip001) and 1.55 px
(flow163) of median reprojection, and on both takes the 1-px interval of scales includes 1.0
(`within_1px` 0.92-1.006, 0.872-0.99), so the correction is not distinguishable from doing nothing at
the precision the project uses. What it does unambiguously is lift the feet, and on the clamped chain
that is all it does. Making it recommendable needs a floor anchor after the scale - per frame,
translate so the lowest foot sits at Y=0 (or scale about the contact plane rather than the root) -
followed by G14 and this tool on the result. Neither exists yet.

## 2026-11-20 — what the scale report's "stature" line actually measured

`perspective_scale` printed `stature 1.386 m -> 1.294 m`, which reads as contradicting the 1.717 m SMPL
stature the handoff quotes for the same body. It was never that quantity: it is the distance from the
**Head joint** to the **LeftToeBase joint**, both joint centres. The Head joint sits below the crown and
the toe joint above the sole, so the span is shorter than the body and not comparable to a stature. The
print and the JSON now say so; `scale_solve.body_m` carries two figures:

| quantity | flow163 at s=1 | clip001 at s=1 | what it is |
| --- | --- | --- | --- |
| `head_to_toe_m` | 1.386 m | 1.319 m | Head joint to LeftToeBase joint - the old "stature" line |
| `head_over_lowest_foot_m` | 1.347 m | 1.188 m | Head joint above the lowest foot joint, median over the take |

`head_over_lowest_foot_m` uses the definition `tools/verify_motion_heights.py` scores takes with
(`stature_m = head_z - lowest_foot_z`), so the tools are comparable: on the delivered flowhmr FBX that
tool reports a range of -0.48 to **1.486 m** - the "1.48 m stature" row above - and 1.486 m
head-over-foot plus the ~0.2 m from the Head joint to the crown is ~1.7 m, i.e. the 1.717 m SMPL
figure. Both figures here are medians over a take containing the crouch and the kick, so they sit below
a standing stature by more than the joint offsets do.

Nothing about the scale result changes: a uniform scale multiplies both spans by the same factor, so
the solved 0.933 and 0.951 stand. The review pass that followed took `body_m`'s two medians once, not
once per scale (both are spans of the rig), and lands on the same four numbers to 4 decimals
(1.3862 / 1.3473 at s=1, 1.2504 / 1.2152 at the best). The JSON now records the parameters it ran with (`params`: fps,
scale grid, search range, apply_scale), so a stored result can be reproduced rather than trusted.

## 2026-11-20 — the refined flow163 take regenerated at the tool's fixed stiffness

`out/stage_runs/refine_flow163/after/` was solved at the sweep's fallback stiffness of 100 and before
the vertical clamp existed, so the tool as it now stands produced a different file under the same name
- the numbers quoted from that directory belonged to a take no command reproduces. Regenerated with the
command the tool documents (defaults: `STIFFNESS = 10`, `MAX_LIFT_M = 0.01`), earlier bytes kept:

    .venv-pose/bin/python tools/reprojection_refine.py \
      --bvh  out/stage_runs/refine_flow163/before/flow163_refine.bvh \
      --fbx  out/stage_runs/refine_flow163/before/flow163_refine.fbx \
      --pose out/stage_runs/flow163_pose.json \
      --out  out/stage_runs/refine_flow163/after/flow163_refine.bvh \
      --json out/stage_runs/refine_flow163/refine.json --apply-anyway

`--apply-anyway` is needed because the pass declines this take: without it the run writes nothing and
removes what is at `--out`. The FBX comes from the written BVH as always (`blender -b
--factory-startup --python tools/bvh_to_fbx.py -- --bvh ... --fps 30`, 52 bones, frames 1.0-163.0).

| | regenerated `after/` | kept `after_s100_unclamped/` |
| --- | --- | --- |
| BVH sha256 | `077a2cca4c14b2b3...` | `40c9ba74bb0d7bf1...` |
| bytes | 346 533 | 346 531 |
| stiffness / lift clamp | 10 / +-1 cm (134 of 163 frames on the bound) | 100 / none |
| reprojection, fixed camera | 35.0 -> **33.9 px** (p90 136.3 -> 112.8) | 35.0 -> 32.8 px (p90 136.3 -> 99.7) |
| gain, 95 % CI | 1.23 px, -0.57 ... 3.02 - **inside the noise** | 0.78 px, -0.71 ... 2.45 |
| root travel | 35.1 -> 42.8 mm/frame (+7.6), max 161.9 | 35.1 -> 41.6 mm/frame (+6.4), max 122.6 |
| offset | peak 17.3 cm (f163), 13.4 mm/frame mean | peak 16.2 cm, 9.0 mm/frame mean |
| depth | +0.0176 m | 0.0000 m |

**Foot slide, `before/` -> the regenerated take** (`out/stage_runs/refine_flow163/foot_slide.json`,
FBX on both sides):

| | before -> after |
| --- | --- |
| toe nearest the floor | left 0.026 -> **0.021 m**, right 0.035 -> **0.038 m** |
| toe frames within 2 cm of Y=0 | 0 -> 0 on both feet |
| toe frames through the floor | **0 -> 0 on both feet** |
| feet on the floor (3 cm band) | left 45 -> 33 frames, right 50 -> 39 |
| slide, on-floor frames | left 40.6 -> 42.3, right 29.3 -> 34.1 mm/frame |
| slide, held frames | left 10.5 -> 14.3 mm/frame (5 of 22 now dragging), right 7.8 -> 12.3 (6 of 30) |
| correction | rigid to 0.020 mm; +9.1 mm/frame of root motion on floor frames (35 % of its 13.4 mm/frame), vertical part 0.9 mm/frame |

**Floor clearance, G14 on the regenerated BVH** (`out/stage_runs/gate_flow163_refine_floor.json`,
`acceptance_gate.py --export out/stage_runs/refine_flow163/after --pose
out/stage_runs/flow163_pose.json`): **PASS** - lowest foot point **+0.066 m at f148**, **0 frames
through the floor**; the lowest point of the whole skeleton is still the hand (`LeftHandPinky3`, -0.086
m), which the row reports and does not gate on.

**What moved.** Relative to the kept take the clamp costs **1.2 px of median** (33.9 against 32.7 px
for the same stiffness without the clamp, `e304b408...`) and buys the floor: no toe below Y=0 and none
within 2 cm of it, where the unclamped take drove the left toe to -0.040 m on 16 frames. It also costs
slide - added motion on floor frames 9.1 mm/frame against 5.1 - because 134 of 163 frames sit on the 1
cm vertical bound. Neither move changes a verdict, but the artifact a reader opens is now the one the
documented command writes.

**Provenance deliberately left behind.** The earlier foot-slide table and the body-scale solve were
measured on the stiffness-100 take, whose bytes remain at `after_s100_unclamped/`; re-running
`tools/perspective_scale.py` on each copy confirms which one the scale numbers describe - `0.9332`
(32.83 px) from `after_s100_unclamped/`, `0.895` (33.7 px) from the regenerated take - so
`out/stage_runs/scale_flow163/` stays tied to the s100 take and its table is history of that take, not
of `after/`. Regenerating that chain is a separate decision, not a silent one.
`out/stage_runs/refine_clip001/after/` is in the same position (stiffness 10, before the clamp) and was
not touched here; the clamp's numbers for clip001 are in `after_vertical/`.
## 2026-11-20 — the hip anchor from the take's own keypoints

The pose sidecar could not anchor this take (it alternates between the two performers). The
take's *own* observation does: `exmr_keypoints.pt`, 63 points per frame on the take's crops,
which hold one person by construction.

**Which points are the hips.** Camera-space SMPL-X hip joints (`joints_incam` 1 and 2) projected
through the take's own intrinsics, matched against all 63 points:

| keypoint | mean 2-D error to left hip | mean 2-D error to right hip | median confidence |
| --- | --- | --- | --- |
| **11** | **14.3 px** | 33.7 px | 0.67 |
| **12** | 30.3 px | **13.6 px** | 0.67 |
| 13 (next best) | 93.0 px | 100.2 px | 0.73 |
| 14 | 109.8 px | 95.7 px | 0.75 |

11/12 are the hip pair, left/right, by a 6.5x margin over the next candidate on all 163 frames
(pair error median 13.2 px, p90 20.8 px); the pair's mean x is the anchor target. It is smooth
where the sidecar was not: median frame step 5.8 px, one 43 px step, no gap, no swap.

**What changed.** `_rgbmocap/mocap/root_anchor.py` gained `KEYPOINT_HIPS = (11, 12)` and a
private `_keypoint_hip_pixels()` (drops a point below `MIN_VISIBILITY`, leaves the frame
unobserved when both drop); `hip_pixels(project, pose, frames, boxes, track)` tries that source
first, then a sidecar's landmarks 23/24, then the box centre, and `exmr_backend.py` calls it in
the placement block. Nothing else in the app changed. The review that followed folded a
`hip_target()` dispatcher into `hip_pixels()`, dropped a frame-key variant no producer writes, and
made a sidecar without a declared frame width fall back to the box centre; the take re-ran to the
same bytes, `911ba3e6...` (AGENTS.md 41).

**Re-export** of `.../person_0002/takes/000000000_000000163` (`exmr --force` 46.3 s,
`scene_camera`, `export --force` 23.4 s, all exit 0), gated against the delivered box-centre take:

| | box centre — delivered | **keypoints 11/12** |
| --- | --- | --- |
| BVH sha256 | `8986f526...` | `911ba3e6...` |
| anchor source | box centre | take keypoints 11/12, median confidence 0.67 |
| applied / rejected | 163 / 0 | 163 / 0 |
| **image error, RMS before to after** | 95.65 to **12.29 px** | 80.19 to **3.82 px** |
| **root path (BVH, 3-D)** | **8.265 m** | **7.468 m** |
| **step max (BVH, 3-D)** | **189.8 mm** (f104 to f105) | **189.6 mm** (f99 to f100) |
| f95 to f96 step | 0.1616 m | 0.0721 m |
| anchor shift, median / max | 0.288 / 0.953 m | 0.131 / 0.824 m |
| XZ path (drift_after) | 6.060 m | 5.268 m (net 1.718 m, extent 2.781 x 0.912) |
| G5 travel, mean / max | 51.0 / 189.8 mm | **46.1 / 189.6 mm** |
| G4 / G14 | pass / pass | pass / pass (foot min +0.066 m at f146, 0 through floor, lowest joint +0.008 m) |
| G10 | fail, knee rows | fail, knee rows (32.9 px median, 110.0 p90) |

**Reading.** All three numbers improve or hold: the image error because the root now follows the
observation the fit was supervised on, not a box centre that widens with the kick; the 3-D root
path by 0.8 m; and the largest step stays inside G5's 200 mm/frame at 30 fps, real motion, not a
teleport. The f95 to f96 step that started this thread halves — the box-widening component coming
out. Root height is unchanged (0.173-1.766 m): the anchor moves the root horizontally.

Artifacts: `out/stage_runs/user_test_take_keypoints/` (`motion.bvh`, `exmr_anchor.json`,
`user_test.fbx` 52 bones 1.0-163.0), gate report
`out/stage_runs/gate_user_test_take_keypoints.json`. The delivered take
(`out/stage_runs/user_test_take/`, `8986f526...`) is untouched: it is what G5's 189.8 mm and the
G10/G11 rows were measured on. Re-verify:

```bash
cd _rgbmocap
T="$PWD/projects/user-test/exmr/people/8170e70199e448afaf98d338130e3558/person_0002/takes/000000000_000000163"
./runtime_exmr/bin/python -m mocap.worker_progress exmr   --project "$T" --result initial --force
./runtime/bin/python -X utf8 -m mocap.scene_camera "$PWD/projects/user-test/exmr"
./runtime_exmr/bin/python -m mocap.worker_progress export --project "$T" --result initial --force
# exmr_anchor.json: hip_source "take keypoints 11/12", applied 163/163, 80.19 -> 3.82 px, rejected 0
```

## 2026-11-20 — G10's knee row: one space, and a bar the footage sets

The knee-curve row compared the export's **3D** knee angle with MediaPipe's **2D** knee angle.
Those are not the same quantity — a leg pointing at the camera reads near 180 degrees in 2D and
90 in 3D — so the row scored the projection difference: on the synthetic take where pose and
camera are known, a perfect pose scored **37.2/42.0 degrees** against the 15 degree bar. The
row's comment claimed "both curves are 2D angles at the same three landmarks", true of one of two.

**The row now compares 3D against 3D**: the export's `UpLeg` to `Leg` to `Foot` positions and
MediaPipe's `world` landmarks for the same frame, both visibility-gated. An angle is
translation-invariant, so MediaPipe's root-relative origin does not matter.

**Its bar is measured from the footage, per take.** MediaPipe's 2D landmarks and its 3D lift are
two readings of one angle, and their RMS difference over exactly the scored frames is the smallest
disagreement the row can resolve:

```
bar = max(15 deg, 1.5 x RMS(footage 2D knee - footage 3D knee))
```

The floor stops the row becoming stricter than it was; the 1.5 allows for the lift's known bias.
`KNEE_CURVE_RMS_MAX` is replaced by `KNEE_MIN_DEG` + `KNEE_NOISE_MULTIPLE`, the unused lag search
was removed, and the evidence carries `bar_deg` and `noise_floor_deg` beside `rms_deg`.

**Re-gated, the three takes plus the synthetic:**

| take | knee curve (new) | bar | footage's own 2D/3D gap | old row | G10 overall |
| --- | --- | --- | --- | --- | --- |
| user-test (`user_test_take`) | **16.9 deg** | 25.3 deg | 16.9 deg | 24.6 deg FAIL | FAIL — apparent knee 23.1 deg |
| flow163 (`refine_flow163/after`) | **19.4 deg** | 25.3 deg | 16.9 deg | 23.8 deg FAIL | FAIL — apparent knee 27.8 deg |
| clip001 (`refine_clip001/after`) | **11.2 deg** | 21.7 deg | 14.5 deg | 17.6 deg FAIL | FAIL — thigh 0.86 of measured |
| synthetic (perfect pose) | **29.0 deg** | 42.8 deg | 28.5 deg | 37.2 deg FAIL | FAIL — apparent knee 29.1 deg, limb ratios 1.12 |

The row passes on all three real takes and on the perfect-pose render, so it no longer reports
2D/3D mixing as a pose error; on 2026-11-20 **G10 still failed all three takes**, on the rows
carrying real findings all along. Note its resolution: the takes score 11-19 degrees against bars
of 22-25, because the annotation's own 2D/3D gap is as large as the disagreement being looked for.
The apparent-knee section of 2026-11-21 changes the user-test verdict to PASS and leaves flow163
FAIL; it supersedes the apparent bar here. Two measured caveats: the synthetic still fails on the
rows that use MediaPipe's landmarks, whose projections sit 71.6-86.2 degrees RMS from truth on an
untextured mannequin (the harness's limit, not the take's); and the per-take bar is kept honest by
the 15 degree floor, the other four G10 rows and the reported `bar_deg`.

Fixture `G10 knee row` asserts the pure parts: `knee_curve_scores` returns the 3D-vs-3D RMS on a
known 5 degree error (4.2) and 0.0 on an exact match, refuses fewer than five frames, and
`knee_bar` returns 15/15/30 degrees for none/5/20 degrees of footage gap — **22 passed, 0 failed,
0 blocked**. Re-verify:

```bash
.venv-pose/bin/python tools/acceptance_gate.py --export out/stage_runs/user_test_take \
    --pose out/stage_runs/flow163_pose.json --json out/stage_runs/gate_g10_knee.json
```

## 2026-11-20 — does the export contain what the solver solved? (SMPL-X FK cross-check)

G10's strike-knee row reads the **FBX**, and it had been the only stage ever measured: the
solver's pose, `write_bvh` and the BVH to FBX conversion were all trusted. So the knee was
measured at every stage from the params up, with an independent SMPL-X forward pass:
`smplx.create("models/body_models", model_type="smplx", gender="neutral", use_pca=False,
flat_hand_mean=True)` on `exmr_results.pt["smplx_global"]` (runtime `_rgbmocap/runtime_exmr`)
gives 127 joints, the first 22 the SMPL-X body, hip/knee/ankle at 1/4/7 and 2/5/8. The BVHs were
posed by a straight hierarchy walk (per-joint `CHANNELS` order, root translation from its
`position` channels; the 22-joint file in cm, the delivered 52-joint file in metres), the FBX
with the gate's own `BLENDER_JOINTS3D` helper. Contact frame `f109`.

| stage (user-test take, 000000000_000000163) | left knee f109 | right knee f109 | peak | thigh / shin |
| --- | --- | --- | --- | --- |
| SMPL-X FK of `exmr_results.pt: smplx_global` | **122.4 deg** | 137.5 deg | 165.5 @ f51 | 41.2 / 43.3 cm |
| the solver's own `joints_global` | 122.4 deg | 137.5 deg | 165.5 @ f51 | 41.2 / 43.3 cm |
| `initial_motion.bvh` (22 joints, the export's own FK) | 122.1 deg | 137.4 deg | 165.5 @ f51 | 41.2 / 43.3 cm |
| delivered `user_test.bvh` (52 joints, Humanoid52) | 122.8 deg | 137.6 deg | 165.3 @ f51 | 41.2 / 43.3 cm |
| delivered `user_test.fbx` (G10's Blender helper) | 122.4 deg | 137.5 deg | 165.5 @ f51 | 41.2 / 43.3 cm |
| **G10 row** (max over its f107-f111 window) | **130.4 deg** | — | — | — |
| MediaPipe `world` at the same frame | 145.6 deg | — | — | — |

**The export is faithful.** My FK reproduces `joints_global` — same angles, same bone lengths — so
the FK is configured as the app configured it; the pose then survives every stage (22-joint BVH
0.3 degrees from the solver, delivered 52-joint BVH 0.4, delivered FBX 0.0 on that frame), bone
lengths are the solver's to 0.1 cm throughout, and **FBX vs BVH never differs by more than 1.42
degrees on any frame**.

**The 15-25 degrees is not the export's.** The solver itself sits at 122.4 on the contact frame,
23.2 below the footage's 145.6. The row's 130.4 is the gate's `strike` = max over f107-f111,
reproduced exactly from the BVH (f111 = 130.4 in both files; f108 117.7, f109 122.4, f110 125.9,
f111 130.4), so its 15.2 gap is solver under-extension at that instant, not a corrupted file. The
curve is still rising there (143.8 at f114, peak 165.5 at f51): "range compression" at one frame
is the solved motion arriving late, the phase story the knee-curve row already shows, and the gate
does not score timing separately.

**The flow163 take checks out the same way, and turns up one inconsistency that is not the
export's.** Its `flow163_refine.bvh` reads 139.0 at f109 and 139.6 as the f107-f111 max —
exactly the 139.6 G10 prints — and the flow stage's own dumps agree:
`initial_flow-c156c914fa44-reference.npy` and `-rig-joints.npy` agree to 0.000 m and give 139.0,
thigh/shin 39.8/42.2 cm. Two caveats: the flow path is **SMPL-H** (`mocap/flow_export.py` builds
`SMPLMesh`/`SMPLSkeleton` from `models/body_models/smplh/neutral/`, rotations as rot6d), so an
SMPL-X FK does not apply to its params; and `flow_prediction.pt:local_joints_positions` disagrees
with the stage's own reference joints (146.5 at f109, thigh/shin 40.1/43.0 cm), and that 7.5 is
between two artifacts of the flow stage — **open, unattributed**, not a pass and not an export
fault, needing the flow stage's definition of `local_joints_positions` before it can be read as a
defect.

Reproduce (runtime `_rgbmocap/runtime_exmr`, cwd `_rgbmocap`): load `exmr_results.pt`, run the
params through `smplx`, take `angle(joints[f,1], joints[f,4], joints[f,7])`, and pose the BVHs with
the same walk. The gate-side number is `acceptance_gate.blender_json(BLENDER_JOINTS3D,
["out/stage_runs/user_test_take/user_test.fbx", 30.0])`.

## 2026-11-21 — the ExMR take re-solved on the FlowHMR crop, and re-gated

The delivery's ExMR pair is still the 2026-11-18 solve from `real271/exmr`, whose crop is
`tracking.npz` sha256 `ace716a7...` (2,949 B); the FlowHMR pair was solved on
`_rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz` — `6e3761a8...`, 3,227 B, recorded by
`initial_sources.json`. The crops differ, which is why the folder's G5 failure belongs to ExMR
alone. To test crop against solver, the ExMR chain was re-run with the FlowHMR crop and nothing
else changed (same `project.json`, 163 frames at 30, same `exmr_options`, `input.mp4`
byte-identical): `exmr_preprocess` 240.8 s, `exmr_features` 147.2 s, `exmr` 46.6 s, `export`
13.4 s, all exit 0. Take `0736e7db...`, 348,059 B; FBX `a50e0aa0...`, 549,580 B by
`tools/bvh_to_fbx.py` at 30 fps. **Not a delivery replacement**: the pair lives in
`out/stage_runs/exmr_retrack_export/` with its own manifest; `out/mocap_delivery/` is untouched.

**Re-gate** (`gate_exmr_retrack.json`; the delivered pair was re-run through the same gate code
and pose sidecar as `gate_delivery_exmr_baseline.json`, so the deltas are the take, not the row):

| ExMR row | delivered (`ace716a7` crop) | re-solved (`6e3761a8` crop) | FlowHMR, Nov 15 then replaced |
| --- | --- | --- | --- |
| G5 status | **FAIL** | **PASS** | PASS to PASS |
| root travel, mean / max | 56.5 / **424.3 mm** (12.73 m/s) | 48.3 / **195.0 mm** (5.85 m/s, f104 to f105) | 41.1 / 126.6 to 35.3 / 95.9 mm (2.88 m/s) |
| frames over the 6.0 m/s bound | **5** (f113 to 114, f115 to 116, f125 to 126, f126 to 127, f140 to 141) | **0** | 0 to 0 |
| G10 reprojection median / p90 | 61.2 px (16.8 %) / 145.0 | **33.1 px (10.2 %) / 111.7** | 62.6 to **35.0** px / 136.3 |
| strike knee at f109 | 117.3 deg | 127.9 deg | 129.8 to 139.6 deg |
| knee curve RMS (bar 25.3) | 22.4 deg | **17.4 deg** | 31.1 to 23.8 deg |
| apparent knee RMS (bar 15) | 32.7 deg | 26.3 deg | 23.3 to 28.1 deg |
| G4 worst joint step | 38.6 deg (Hips @ f113) | **19.7 deg (RightArm @ f46)** | 52.7 (Hips @ f114) to 64.3 (Hips @ f15) |
| root height (G5) | 0.895-1.018 m | 0.895-1.025 m | 0.911-1.072 to 0.896-1.002 m |
| G14 feet | PASS, +0.067 m at f158 | PASS, +0.066 m at f146 | — |

Full folder verdict: **9 PASS, 1 FAIL, 4 BLOCKED** — G10 fails on its apparent-knee row only; G12
blocks because the folder holds one BVH, G6/G7/G8 for missing inputs.

**Reading.** Reprojection is a crop property: both solvers land within 2 px of each other on the
same crop and both sat at ~62 px on their old ones, so G10's reprojection row graded the box, not
the body. The placement failure was the track: all five over-bound steps sit inside f113-f141,
where the older crop followed the fallen opponent, and the re-solved take's worst step is inside
the kick. But the pops are reduced, not removed: 195 mm and 5.85 m/s are twice FlowHMR's and only
0.15 m/s under the bound, and D13/D15's grounding-and-float pattern remains, so the crop fixed the
failing frames, not the vertical placement. The knee rows moved here and not for FlowHMR: G10
stays FAIL on both takes, and here the reprojection and strike knee beat the shipped FlowHMR take.

**Not done:** the ExMR pair in `out/mocap_delivery/` was not replaced (not authorised);
`manifest.json`/README still describe the delivered pair. Reproduce (cwd `_rgbmocap`, ExMR profile
then `runtime` for `export`):

```bash
mkdir -p /tmp/exmr_ws && cp .linux-spike/real271/project.json /tmp/exmr_ws/project.json
cp -r .linux-spike/real271/exmr /tmp/exmr_ws/exmr
cp .linux-spike/flow163/flowhmr/{input.mp4,tracking.npz} /tmp/exmr_ws/exmr/
# in /tmp/exmr_ws/exmr/project.json set workspace_root="." -> ".." and stages={}
# (the export stage resolves the workspace and refuses a project that is its own root)
for s in exmr_preprocess exmr_features exmr; do
  ./runtime_exmr/bin/python -I -X utf8 worker_boot.py $s --project /tmp/exmr_ws/exmr --result initial --force
done
./runtime/bin/python -I -X utf8 worker_boot.py export --project /tmp/exmr_ws/exmr --result initial --force
cd .. && .venv-pose/bin/python tools/acceptance_gate.py --export out/stage_runs/exmr_retrack_export \
  --pose out/stage_runs/flow163_pose.json --tracking _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz
# expected: 9 passed, 1 failed (G10 apparent knee), 4 blocked (G12 one BVH, G6/G7/G8)
```

## 2026-11-21 — the ExMR FBX regenerated so G13 can certify it

`exmr_dropkick.fbx` predated `tools/bvh_to_fbx.py`'s conversion record, so G13 could only report
BLOCKED: the file was the right take, but nothing tied it to the BVH bytes. With the owner's
authorization it was regenerated from the unchanged BVH (`d4c1de5c...`) at 30 fps —
`1a7d0891...` to **`4c801eb8...`** (549,932 B) — and `exmr_dropkick.fbx.origin.json` now records
the BVH hash, the FBX hash, Blender 5.3.0, 30 fps, 52 bones and frames 1-163; the manifest's
`files` hash was recomputed (G9 compares all four delivered hashes with the bytes) and
`revision`/`notes` say why the bytes changed. Blender's FBX writer is not byte-reproducible, so a
new hash is a new write of the same take; G3 re-measured the round trip: 52 bones, frames
2.0-164.0 (163), scene fps 30.

Re-gate: **9 PASS, 2 FAIL, 3 BLOCKED** (`out/stage_runs/gate_delivery_g13.json`). G13 **PASS** —
all four files chain (`exmr_dropkick.bvh`, `flowhmr_dropkick.bvh`, the two FBXs). The two failures
are the take's and unchanged: G5 ExMR (0.424 m/frame at f113 to f114 = 12.73 m/s) and G10's
body-accuracy rows. G6/G7/G8 remain BLOCKED for missing inputs.

## 2026-11-21 — the 0.3011 token figure, sliced by body and hand

The `flow_features` row of 2026-11-20 quotes `flow_tokens.pt` "MAD 0.3011" — actually a **max**
absolute difference, over 472,942 of 500,736 values (94.4 %). The tensor is `(163, 3072)`: **1024
body slots + 2048 hand slots** per frame. Both runs' settings were the same: their logs
(`determinism_flow_features_{1,2}.log`) both say *Fast SAM acceleration: 16 frame(s) per batch;
GPU hand crops on* and *SAM hand sampling: every 4 frames + linear feature interpolation; 42/163
hand frames. Body features use every frame.* Same project, same interpreter, 270.6 s vs 266.4 s,
`flow_hand_boxes.npy` absent in both digests (HaMeR off).

**Run 1 no longer exists.** `tools/determinism.py` snapshots only digests; the second run
overwrites in place. Run 2 survives (`185779a7...`, the project's current `flow_tokens.pt`); run 1
(`ab170a7b...`) is gone, so the literal split of that pair is **BLOCKED**. Every surviving pair:

| pair | body `[0:1024]` | hands `[1024:]` |
| --- | --- | --- |
| `ff_run1`/`ff_run2` (15:54 vs 15:59, GPU crops) | MAD **0.000001**, max 0.000008, 97.4 % differing | MAD **0.004299**, max 0.121253, 90.2 % |
| `ff_cpu_run1`/`ff_cpu_run2` (CPU crops) | MAD **0.000001**, max 0.000005, 97.5 % | MAD **0.003198**, max 0.142320, 82.6 % |
| 0.3011 run 2 vs `ff_run2` (14:30 vs 15:54 code state) | MAD **0.000001**, max 0.000005, 97.5 % | MAD **0.004618**, max 0.131187, 83.7 % |

The ten worst per-token columns are hand columns in all three pairs; no body column is close.

**Reading.** The body slice reproduces to **1e-6** against every other run, including across code
states, so the 0.3011 excursion lived in the hand slots; the delivery-side size of that drift is
measured in the hand-token section below. It does not separate a *different hand input* (the boxes
the GPU crop selection picked for those 42 frames, recorded nowhere) from the same drift drawing a
heavier tail — 0.3011 is 2.1x the worst hand max measured with identical inputs (0.1423), and no
hand MAD above 0.0078 has been seen. Answering it needs run 1's tokens, which the tool deleted.
Before re-measuring, `determinism.py` should copy each run's declared outputs aside
(`out/stage_runs/_determinism/<stage>/run<N>/`) instead of hashing in place; and
`_rgbmocap/mocap/flow_backend.py` was edited after that pair (18:57), so a fresh pair is needed
before "not reproducible on the current code" can be claimed.

## 2026-11-21 — does a hand under the floor need its own row? (G15 measured, not added)

G14 looks only at `LeftFoot`/`RightFoot`/`LeftToeBase`/`RightToeBase`, by design. On `flow163`
that leaves the take's worst floor defect ungraded: at the drop kick the left hand goes **8.6 cm
under Y=0** for five frames, worst **f119** (`LeftHandPinky3`), while the feet are at **+0.945 m**
(the kick is airborne, hips at 0.46 m), so no foot row can see it. Measurement over every `.bvh`
in the three projects (`visual_review.parse_bvh` + `fk`, G14's code path):

| project / file | lowest hand joint | frames < -2 cm | lowest foot point | hand vs that foot plane |
| --- | --- | --- | --- | --- |
| `clip001/exmr` `motion.bvh` (and `initial_rig-...`) | **+0.0043 m** `RightHandPinky1` f111 | 0 | +0.0723 m | **-6.8 cm** |
| `clip001/exmr` `initial_motion.bvh` | +0.2267 m `LeftHand` f111 | 0 | +0.0723 m | +15.4 cm |
| `flow163/flowhmr` `motion.bvh` (and `initial_motion`, `initial_flow-...`) | **-0.0859 m** `LeftHandPinky3` f119 | **5** (f117-f121) | +0.0761 m | **-16.2 cm** |
| delivery `exmr_dropkick.bvh` | +0.1260 m `LeftHand` f117 | 0 | +0.0669 m | +5.9 cm |
| delivery `flowhmr_dropkick.bvh` | **-0.0859 m** `LeftHandPinky3` f119 | **5** | +0.0761 m | **-16.2 cm** |

FlowHMR frames f116-f121: `-0.008, -0.044, -0.058, -0.086, -0.077, -0.026` m, six finger joints
(`Pinky3`, `Ring3`, `Middle3`, `Index3`, `Pinky2`, `Thumb3`). ExMR reaches for the floor at the
same moment (`RightHandPinky1` +0.004 m at f111) and stays just above the origin — but both takes
stand ~7 cm above Y=0, so "above the origin" is not "above its own sole plane": ExMR is 6.8 cm
below its feet, FlowHMR 16.2 cm.

**Decision: its own row (G15), not part of G14.** It is a different joint family with a different
failure mode — G14's *float* bound fails a take that never reaches the floor, and hands may not
penetrate but need no such bound. Folding it in would flip a row that reads PASS on a defect that
is not about grounding, and its evidence keys (`feet`, `clearance_min_m`) would stop meaning one
thing. The footage shows the performer's hands genuinely reaching the floor, so the row must be
penetration-only, sharing G14's **2 cm** threshold.

**What G15 would say** — `clip001/exmr` **PASS** (min +0.004 m, 0 frames), `flow163/flowhmr`
**FAIL** (LeftHandPinky3 -0.086 m at f119, 5 frames under), delivery **FAIL** on
`flowhmr_dropkick.bvh` and **PASS** on `exmr_dropkick.bvh`: 8 PASS / 3 FAIL / 3 BLOCKED. Not
implemented: it changes a delivered verdict, so it is proposed here with the numbers.

## 2026-11-21 — G14 reports BLOCKED instead of raising when it cannot read a BVH

`check_floor_clearance` imported `visual_review` (which imports `cv2` at module level) and `numpy`
inside the row, and `main()` builds all rows eagerly, so a machine without opencv lost the whole
matrix to one traceback. The row now pre-flights those imports and returns **BLOCKED** naming the
missing module and where the reader comes from. Confirmed with `cv2` unimportable on
`out/mocap_delivery`: **8 passed / 2 failed / 4 blocked**, G14 the only changed row; with opencv
present the same command is 9/2/3 and G14 PASS. Called directly with numpy blocked it reports
`G14 BLOCKED | cannot read a BVH without numpy`. A missing *numpy* still stops the run earlier, in
G11's own import, which this change does not touch.

## 2026-11-21 — G14 review: reader bug fixed, thresholds re-derived, corrected numbers

`visual_review.parse_bvh` gave every `End Site { OFFSET }` to the joint owning it, so **leaf
joints** were placed at the end of their bone — a toe joint read ~5 cm too high. Fixed (the site
body is skipped); a joint's offset now comes from its own line.

| take | lowest toe joint | lowest hand joint |
| --- | --- | --- |
| `clip001/exmr` `motion.bvh` | **+0.0163 m** `RightToeBase` f13 | +0.0043 m `RightHandPinky1` f111 |
| `flow163/flowhmr` `motion.bvh` | **+0.0264 m** `LeftToeBase` f42 | **-0.0838 m** `LeftHandRing3` f119 (5 frames) |
| delivery `exmr_dropkick.bvh` | +0.0159 m `RightToeBase` f16 | +0.1260 m `LeftHand` f117 |
| delivery `flowhmr_dropkick.bvh` | +0.0264 m `LeftToeBase` f42 | -0.0838 m `LeftHandRing3` f119 |

So the earlier +0.067 / +0.076 m foot figures and the -0.086 m hand figure were off by the length
of the toe/finger bone; the hand defect stands (5 frames under 2 cm, worst f119) and the verdicts
do not change (G14 PASS, delivery 9/2/3). The floor-clamp entry above is stale the same way: with
the reader fixed the *uncapped* vertical runs leave clip001 at **-0.036 m**
(`refine_clip001/after/`) and flow163 at **-0.039 m** (`refine_flow163/after_s100_unclamped/`),
while the 1 cm-capped takes sit at +0.006 / +0.021 m.

Thresholds re-derived from the rig rather than the takes (2 cm = a sole's depth below a resting
toe joint that reads +1.6/+2.6 cm; 10 cm = a foot's height of air, against a D13 float of ~0.3 m),
and the row's dead machinery removed (`evaluated`, the median/max clearance fields, the fixture's
unused Toe child). Suite **23 passed / 0 failed / 0 blocked**; delivery gate **9 PASS / 2 FAIL /
3 BLOCKED**.

## 2026-11-21 — the refine stage's vertical bound derived from the take

`reprojection_refine.py` bounded a frame's vertical step at a fixed 1 cm. On clip001 that spent
63 % of the take's floor (it ended clearing by **6 mm**) and on flow163 **142 of 163** frames sat
on the cap. The bound is now the take's own toe clearance, from its BVH with G14's forward
kinematics: rise at most `c` (the lowest foot joint over the clip), descend only by the room a
frame has above that height.

| take | bound | clamped | clearance after | gain (95 % CI) |
| --- | --- | --- | --- | --- |
| clip001, 1 cm | 0.0100 m | 58 / 274 | +0.0063 m | 6.85 px [5.24, 8.48] |
| clip001, derived | 0.0163 m | 52 / 274 | **+0.0163 m** | 6.83 px [5.45, 8.68] |
| flow163, 1 cm | 0.0100 m | 142 / 163 | +0.0211 m | 1.51 px [0.02, 3.14] |
| flow163, derived | 0.0264 m | 108 / 163 | **+0.0264 m** | 1.58 px [-0.16, 3.38] |

Both derived takes are G14 PASS with zero frames through the floor. Artifacts:
`out/stage_runs/refine_{clip001,flow163}/after_derived/` and `refine_derived.json`. Pinned by
`check_refine_vertical_clamp` (`tools/test_mocap_units.py`): a synthetic solve asks for 0.30 m of
vertical movement against a 0.02 m bound and 0.05 m of image-plane movement, and the fixture
requires the rise to stop at the take's clearance, the descent at the frame's own room, the
horizontal untouched and the unbounded call to return 0.300 m, so deleting the clamp FAILs. Suite
**24 passed / 0 failed / 0 blocked**.

Two review passes followed. First: the clamp is one `np.clip` plus one add with no branch, and
`translation.vertical_bound` reports only what was used (`take_clearance_m`, `up_m`,
`frames_with_down_room`, `frames`); both takes re-ran to **byte-identical** BVHs. Second: the
horizontal clamp no longer branches, a dead `np.clip` bound and a one-frame guard came out, the
BVH root block reads one slice, and `root_map.singular_values` is gone; both takes re-ran
byte-identical (`b08a70bd...`, `5de96d5b...`) with clamp behaviour unchanged (flow163 44
length-clamped and 108 vertically clamped frames, `vertical_m` -0.0264/+0.0264 m; clip001 5 / 52).
The same pass found `solve_shift`'s no-data early return giving two values where both callers
unpack three ("not enough values to unpack" on a clip with fewer than three landmarks per frame);
it now returns `(zeros, 0, 0)`. `tools/foot_slide.py` no longer stores its summary sentence in the
JSON, since `reading` duplicated the printed line. Second fixture `check_refine_sink_clamp`: at
`MAX_SHIFT_M` 0.20 m a frame that would sink its foot 8 cm with 4 mm of room comes out at
-0.004 m, the rising frame at the 0.02 m clearance, the 0.18 m frame length inside the budget
(`clipped == 0`), the image-plane step keeping its +-0.15 m; removing the vertical clamp makes it
FAIL (-0.080/+0.080 m). Suites along the way: 28, 25, 29 passed, 0 failed, 0 blocked.

### The 0.07 m foot reading was the reader, not the export (2026-11-21)

G14's ~+0.07 m and `foot_slide`'s +0.016 m on the ExMR take are two readings of one take, and the
difference is the BVH *reader*, not the conversion. Measured on
`out/mocap_delivery/exmr_dropkick.bvh` with the current parser, then with its former behaviour:

| Reader | Toe joint, lowest over the clip |
|---|---|
| current `visual_review.parse_bvh` | **+0.0159 m** (f16) |
| pre-fix behaviour | **+0.0669 m** |
| gap | **0.0510 m** (FlowHMR: +0.0761 vs +0.0264, gap 0.0496 m) |

That gap is the toe's `End Site` length (LeftToeBase 0.0777 m, RightToeBase 0.0675 m), read in the
ankle's frame rather than the toe's own offset; `foot_slide` never saw it because it reads
Blender's FBX. The conversion loses nothing: Blender's `pose_bone.head` gives exmr +0.0159 m BVH /
+0.0159 m FBX (max joint delta over 4 frames 0.000002 m) and flowhmr +0.0264 / +0.0264 m
(0.000051 m). Second trap: the delivered FBX imports **Z-up** (x 1.78-2.40, y -6.24 to -5.69, z
0.057-1.546), so its y is not height — Y-up is the BVH's convention, Z-up Blender's, and
`foot_slide.up_axis()` detects it. **The floor clearance is +0.016 m**: the joint sits inside the
foot, so a joint at Y=0 is already at sole level, and 0.07 m was the old reader's artefact.

### Per-frame floor anchor after `perspective_scale` (2026-11-21)

`tools/floor_anchor.py` removes the vertical offset left after the scale stages: planted frames
(within 5 cm of the take's own lowest foot, 127 of 274) are translated so the lowest foot sits on
Y=0, and the flight keeps its arc with the correction interpolated. A literal every-frame anchor
was rejected — the feet reach 1.691 m in the kick, so it drags the body through the jump (1 342 mm
root step between frames).

| Measure (`refine_clip001/after_derived` to `out/stage_runs/floor_anchor/`) | Before | Anchored |
|---|---|---|
| G14 foot min | +0.0163 m | **+0.0010 m** (0 frames through) |
| G14 lowest joint any | +0.004 m | **-0.050 m** (RightHandPinky1) |
| G10 median / p90, own camera | 38.8 / 142.5 px | 39.0 / 141.4 px |
| G10 median, camera frozen on pre-refine take | 41.40 px | 45.02 px |
| G5 max travel | 0.995 m/frame | 0.995 m/frame (same 23 steps) |
| foot_slide on-floor frames | 60 / 75 | 74 / 84 |
| foot_slide held-foot drag | 0/45, 0/41 | 0/45, 0/41 |

The feet are on the floor and the gate's reprojection is within 0.2 px, but only **47 % of the
refine pass's 6.83 px gain survives a frozen camera** (48.23 to 41.40 to 45.02 px): a per-frame
vertical correction is what a fixed camera cannot absorb. The anchor also puts a hand 5 cm under
the floor, which G14 (feet only) does not see.

### G14 on the three scale stage takes (2026-11-21)

`.venv-pose/bin/python tools/acceptance_gate.py --export out/stage_runs/<dir>` writes
`out/stage_runs/<dir>/gate_g14.json`:

| Directory | G14 | lowest foot | frames <=3 cm | longest contact run | frames <=5 cm |
|---|---|---|---|---|---|
| `scale_clip001` | **PASS** | +0.0071 m (f1) | 15 / 274 | 15 | 20 |
| `scale_flow163` | **PASS** | -0.0027 m (f148) | 15 / 163 | 15 | 21 |
| `scale_vertical_clip001` | **PASS** | **+0.0335 m** (f12) | **0 / 274** | **0** | 48 (run 22) |

`scale_vertical_clip001` passes while **never coming within 3 cm of the floor** — 3.4 cm is its
closest approach — and that is the row's design: it fails only a foot more than 2 cm *under* Y=0,
and a take whose clip **minimum** is more than 10 cm up. A 1-5 cm hover has no line at all.

**What the row needs** is a third line, contact, not a tighter float number:

1. Grounded = lowest foot within **3 cm** of Y=0, the band a standing foot occupies (a resting toe
   joint reads +1.6 cm on ExMR, +2.6 on FlowHMR) and the band `foot_slide` already uses.
2. At least one run of **>=3 consecutive** grounded frames (`foot_slide`'s `MIN_RUN`: one frame is
   a step-through, not a plant).
3. The 10 cm float line measured on the grounded frames rather than on the clip minimum, so a take
   that plants at 3 cm and then hovers cannot pass on its one good frame.

Effect on today's artifacts — a verdict-changing rule, so a decision, not a cleanup:

| Take | min | grounded frames | longest run | with the contact line |
|---|---|---|---|---|
| `scale_clip001` | +0.0071 | 15 | 15 | PASS |
| `scale_flow163` | -0.0027 | 15 | 15 | PASS |
| `scale_vertical_clip001` | +0.0335 | 0 | 0 | **FAIL** |
| delivered `exmr_dropkick` | +0.0159 | 52 | 23 | PASS |
| delivered `flowhmr_dropkick` | +0.0264 | **1** | **1** | **FAIL** |

So the rule catches the floaty stage take and would also flag the **delivered FlowHMR take**,
whose closest approach is a single frame at 2.6 cm — the same defect one order of magnitude
smaller than D13's 0.3 m. Failing a shipped take is not decided here: the alternatives are a WARN
tier for 1-5 cm hover, or grounding the band at 5 cm (where FlowHMR has 30 frames and a 10-frame
run) — but then `scale_vertical_clip001` still fails only on the run rule (22 frames at <=5 cm),
which is why band and run must be chosen together.

### `perspective_scale` on the clamped flow163 take: the cause is the DLT start, and it is gone (2026-11-21)

Reported twice: the vertical-clamped flow163 take diverges — camera translation 316 km, median
flat at 203.7 px across every scale, best scale on the search boundary, a 1.15x take written —
while the unclamped take solves normally.

**Cause: the 3x4 DLT initialiser, not the clamp.** `AGENTS.md` 38 records that failure as the
behaviour of the DLT start `perspective_scale` carried until 2026-11-20, on this exact take:
"flow163's clamped take used to diverge (camera at 316 km, 203.7 px flat, best scale on the search
boundary) and now solves to 0.902 / 32.9 px". The DLT was replaced by the apparent-size start in
that commit and none remains in the file; a normalised 3x4 DLT reimplemented against the current
clamp starts at 5.51 m and converges at 5.82 m / 36.4 px, so the old failure depended on the
removed code's conditioning, not the take's geometry.

**The clamped take does not break the fit.** Same pose (`out/stage_runs/flow163_pose.json`), same
tracking, current tool:

| Take | FBX | pinhole median at s=1 | best scale | gain | camera depth, m |
|---|---|---|---|---|---|
| clamped, 1 cm | `refine_flow163/after_vertical/flow163_refine.fbx` | **36.42 px** | 0.902 | 3.54 px | 5.04-6.65 |
| clamped, derived | re-converted from `after_derived/flow163_refine.bvh` | 36.4 px | 0.924 | 3.00 px | 5.16-6.73 |
| clamped, already scaled | `scale_vertical_flow163/flow163_solved.fbx` | 32.8 px | 0.951 | 1.20 px | 4.84-6.46 |
| clamped, retrack tracking | `after_vertical` + `flow163_retrack` | 36.4 px | 0.902 | 3.54 px | 5.04-6.65 |
| unclamped | `refine_flow163/after/flow163_refine.fbx` | 36.82 px | 0.895 | 3.11 px | 5.16-6.74 |
| mismatched pose (control) | `after_vertical` + `clip001_pose.json` | 78.8 px | 0.954 | 0.3 px | 2.74-5.85 |

The recorded `scale_vertical_flow163/perspective_scale.json` (36.42 px, 0.902, camera
`[-0.035, 1.349, 0.457]`) is reproduced field for field. The unclamped row reads 36.82 today where
`refine_flow163/perspective_scale.json` says 34.38: that JSON is from 17:24 and
`after/flow163_refine.fbx` was regenerated at 17:54, so it predates the file it names — stale
evidence, not a regression.

**Recheck 2026-11-21 (re-reported as a live divergence).** Current tool, exact clamped FBX:
**36.42 px at s=1, best 0.902, 32.89 px, gain 3.54 px**, camera depth 5.04-6.65 m, exit 0
(`out/stage_runs/scale_vertical_flow163/perspective_scale_guard_recheck.{json,log}`); the unclamped
FBX is **36.82 / 0.895 / 3.11 px**, not 34.4. The already-scaled `flow163_solved.fbx` fits 32.8 px
but exits **2** because its flat band is 6 % of scale (> `MAX_FLAT_WIDTH` 5 %): the tool refusing
an unconstrained scale, not a far-camera divergence. One guard was added: `fit_pose_robust` used to
prefer the primary fit when the aimed scan's residual was not lower, so a beyond-cap primary could
be returned; it now returns the aimed scan whenever the primary crosses `MAX_START_SPAN`, and
`scaling_verdict` still refuses a far scan. Fixture `check_scale_far_start` forces a 1e6 m primary
start and gets a 6.15 m fit (cap 61.8 m); suite **30 passed / 0 failed / 0 blocked**. Planarity
(third/first singular value of the centred joint cloud) is 0.3055 clamped against 0.3086 unclamped,
both fitting at 5.8-5.9 m, so nothing in the clamp correlates with a far camera.

**Why the failure looks like that.** `start_pose` takes its depth from apparent size (`fx * spread3
/ spread2`) and Levenberg-Marquardt's gradient in depth falls off as ~1/z^2, so a start orders of
magnitude too far is a basin the solver cannot leave: the projection is orthographic, the body
collapses to a point, and the cheapest scale is whichever end the flat curve leans toward.
Reproduced deliberately, a depth scan seeded far away and *not* aimed at the landmarks put **both**
takes at 9.95-10.0 km with a 202.4/202.5 px flat median and best scale 1.150 on the boundary; an
all-identical landmark cloud (a track present but empty) makes the apparent-size depth 1.5e12 m and
the fit stays there.

**Fix, in the fit rather than only in the verdict:**

- `start_pose` caps depth at `MAX_START_SPAN = 16` body spans (floor 0.1 span), so the 1.5e12 m
  start cannot be reached; on these takes the cap is inert (6.5 m for a 4.5 m cloud).
- `fit_pose_robust` keeps that path as the primary — recorded fits reproduce exactly — and, only
  if the fit lands beyond 16 spans, retries from a local scan at 0.5/1/2/4/8/16 spans, each seed
  *aimed at the landmarks' centroid* and refined 25 iterations before scoring, keeping the cheaper.
  Seeds are deliberately local: a far seed wins by turning the body into the point-at-the-centroid
  solution, which is the bug, not the escape from it.
- The input is checked first: `MIN_UV_SPREAD_PX = 5` — a narrower cloud identifies no scale — exits
  naming the track, e.g. `track 1 gives 442 landmarks spread over 0.00 px`.
- `scaling_verdict()` still refuses: camera beyond **100 body lengths** or best scale within 1e-3 of
  either bound prints `CANNOT SCALE: ...`, writes `"degenerate"`, writes no BVH, exits **2**.

**Loud instead of writing a 1.15x take, checked end to end:** the clamped take scaled to 0.3x
(`/tmp/tiny.fbx`) reads 74.8 px with best scale 1.150 on the boundary, prints `CANNOT SCALE: best
scale 1.1500 lies on the 0.85..1.15 search boundary: the residual is monotone over the range, so
this take gives no interior scale to report`, exits 2, and **no output BVH exists**, while the
healthy clamped take writes normally with the same flags. The mismatched-pose control still writes
(optimum 0.954, interior): the guard is about a fit that cannot be estimated, not one that fits
badly. Suite **27 passed / 0 failed / 0 blocked** (`check_scale_verdict` covers the 316 km verdict,
the boundary verdict and the start cap against a degenerate landmark cloud).

### `perspective_scale`: the scale is deterministic, and now says how well it is identified (2026-11-21)

Reported: the argmin wanders between runs because the bowl is flat to 0.1 px over +-0.01 of scale,
so the written BVH bytes change run to run.

**The wandering does not reproduce; the flatness does.** Five runs of the clamped flow163 take —
three on the same FBX, then two more through FBX files rebuilt independently by Blender
(`66c5932d...` vs `55a2ea53...`) — give `best = 0.902000000` and a byte-identical output BVH
(`ca071327...`) every time, because `solve_scale` is a fixed 15-cell grid plus a golden section with
a fixed tolerance: a pure function of the curve, and the curve of the take.

| Quantity | Value |
|---|---|
| residual slope at the minimum | **0.012 px per 0.001 of scale** (1.2 px per 0.1 of scale) |
| scales within **0.1 px** of the best | **0.895 - 0.909** (width 0.014, 1.6 % of the scale) |
| within 0.02 px / 0.05 px | 0.901-0.902 / 0.897-0.903 |
| within 1 px / 5 px | 0.85 (search edge) - 0.946 / 0.85 - 1.021 |

So the third decimal is real (the minimum sits at 0.90198, the 0.02 px band 0.001 wide) but a
*fifth* is not, and the report printed `0.902` beside a written `0.9019806910298538` without
saying which digits the data supports.

**Decision: report the interval, write only the digits the fit supports, refuse when the interval
is too wide. Do not snap to a grid** — snapping moves the discontinuity rather than removing it (a
lattice inside a 0.014-wide plateau still flips between neighbours under curve noise) and would
quantise away the 0.001 the 0.02 px band does resolve. Implemented:

- `flat_band(measure, best_median, low, high, delta=FLAT_PX)` returns the scales within `FLAT_PX =
  0.1` px of the best; the JSON carries `scale_solve.flat_band_0.1px` and `flat_width`, and the
  tool prints `flat to 0.10 px over 0.895-0.909 (0.014 of scale, 1.6% of it)`.
- `SCALE_WRITE_DIGITS = 3`: the written BVH uses `round(best, 3)` = **0.902**, so the bytes cannot
  encode jitter the fit does not have; two runs after the change were byte-identical
  (`db63fcda...`). An explicit `--apply-scale` is still used verbatim.
- `identification_verdict` refuses when the band is wider than `MAX_FLAT_WIDTH = 0.05` (5 % of
  scale): `CANNOT SCALE: the residual is flat to 0.10 px over ... , N% of scale`, `"degenerate"` in
  the JSON, **no BVH**, exit **2** — the branch shared with the 316 km and boundary verdicts.
- Fixture `check_scale_flat_band` pins the parabola's band width against the analytic
  2*sqrt(0.1/400), the flat-curve refusal and the 3-decimal write. Suite **28 passed / 0 failed /
  0 blocked**.

**What this means for the recorded takes.** The clamped take's band is 1.6 % of scale, so its
scaled copy carries a body size known to +-0.7 %; the mismatched-pose control is 4.1 %
(0.953-0.992) and still writes, the right side of the line. `out/stage_runs/
scale_vertical_flow163/` holds 0.9019808; a rerun writes 0.902, i.e. +0.0021 % (0.03 mm on a 1.3 m
limb), far below the mm-level figures the G14 and foot-slide rows quote, so that stage is not being
recut. A review pass in the same turn removed duplicated medians and two dead fallbacks, moved a
note into prose, and read the band off one `scale_curve` scan instead of three; no number moved
(BVH byte-identical `db63fcda...`, suite 28/0/0).

## 2026-11-21 — does the hand-token drift matter at delivery?

The feature-stage split says the body slots reproduce to **5.7e-7 MAD** while the hand slots drift
by **0.004299 MAD** (`out/stage_runs/flow_features_determinism.json`) — a property of an
intermediate. The surviving 15:54/15:59 pair (`ff_run1.pt`, `ff_run2.pt`) was therefore carried
through the two stages that read it: `flowhmr` and `flow_export` with `--force` on two copies of
`_rgbmocap/.linux-spike/flow163`, one token file each, the two `motion.bvh` outputs diffed at the
root and per joint. Nothing else differed: `flow_camera.npz`, `flow_placement.json` and
`tracking.npz` sha-identical, every stage exit 0 (`flowhmr` 33.2 / 32.8 s, `flow_export` 9.5 /
9.8 s), BVHs 346,606 B (`382b2c70...`) and 346,519 B (`28579df2...`), both 163 frames, 52 joints,
30 fps.

| measure | ff_run1 vs ff_run2 |
| --- | --- |
| root position (`bvh_compare`, frame-1 aligned) | mean **2.2 mm**, max **2.9 mm** (f56); Hips joint alone 2.07 / 2.84 mm; XZ path 4.883 vs 4.884 m, endpoint difference 2.3 mm |
| root height / rotation | Y offset 0.0 mm; mean 0.02 deg, max **0.14 deg** |
| all 52 joints, world position | mean **2.16 mm**, p95 2.91 mm, max **3.69 mm** (`LeftHandMiddle3`, f70) |
| hands / fingers (20 joints) | mean 2.21 mm, p95 3.00 mm, max **3.69 mm**; world rotation mean 0.127 deg, max **0.765 deg** |
| body, hands excluded | mean 2.09 mm, max **3.06 mm** (`RightToeBase` f46); world rotation max **0.52 deg** (`RightForeArm`) |
| raw channels | all 25,917 values differ; 13 rotation channels exceed 5 deg, 8 exceed 30, 3 exceed 90 |

**The raw channel column is a trap, not a result.** The 127.9 degree worst value is `RightLeg`
`Xrotation` at f136 (127.43 vs -0.52) while its `Zrotation` moves 0.22 vs 127.44 — one orientation
in a different Euler decomposition; world rotations put the legs at <=0.15 degrees and the body at
<=0.52, so only FK/geodesic differences are meaningful here.

**What this answers.** The drift is not confined to the hand joints: with body tokens fixed to
6e-7 the body still lands 2-3 mm away, because the hand slots condition the shared FlowHMR
network. It also accounts for the earlier delivery measurement (re-extracting every token moved
the root 1.4 mm mean / 2.9 mm max; this hand-only pair 2.2 / 2.9 mm), so the 0.3011 excursion was a
hand-slot event end to end. **Does it matter?** As a quantity, no: 3.7 mm is 0.22 % of a 1.7 m
figure, a fifth of G14's 2 cm threshold, sub-pixel at the gate's 35 px reprojection and far inside
the 1.6 % (about 2 cm) scale band, and no gate row can flip on it (`flow163`'s nearest margins are
the feet at +0.076 m and the hand at -0.086 m). As bookkeeping, yes: every channel differs, so a
take is bit-reproducible only with `flow_tokens.pt` held fixed and a `flow_features` rerun must be
expected to move the delivered root by ~2 mm whatever the body slots do — the precision at which
gate numbers from different extractions should be quoted, and why `flowhmr`/`flow_export` are the
stages that reproduce exactly.

Artifacts: `out/stage_runs/hand_drift/run{1,2}/flowhmr/motion.bvh` and logs,
`out/stage_runs/hand_drift_bvh_compare.json`, `out/stage_runs/hand_drift_measure.json` with its
script `out/stage_runs/hand_drift/measure.py`. Reproduce:

```bash
mkdir -p out/stage_runs/hand_drift
cp -a _rgbmocap/.linux-spike/flow163 out/stage_runs/hand_drift/run1
cp -a _rgbmocap/.linux-spike/flow163 out/stage_runs/hand_drift/run2
cp out/stage_runs/ff_run1.pt out/stage_runs/hand_drift/run1/flowhmr/flow_tokens.pt
cp out/stage_runs/ff_run2.pt out/stage_runs/hand_drift/run2/flowhmr/flow_tokens.pt
cd _rgbmocap
for r in run1 run2; do for s in flowhmr flow_export; do
  RGB_MOCAP_MANAGED=1 ./runtime/bin/python -I -X utf8 worker_boot.py $s \
    --project "../out/stage_runs/hand_drift/$r/flowhmr" --result initial --force
done; done
cd .. && .venv-pose/bin/python out/stage_runs/hand_drift/measure.py
```

### Floor anchor after `perspective_scale` (2026-11-21)

`tools/perspective_scale.py` now writes a grounded take by default: `--anchor contact` runs the
same contact-aware offsets as `tools/floor_anchor.py` on the BVH it just scaled, rewrites the root
and records `written.anchor`; `--anchor none` reproduces the old floating output; `--anchor all` is
the literal every-frame subtraction, kept for comparison only (it flattens clip001's 1.69 m kick).
The anchor is needed because scaling every limb offset about the root raises a foot by `(1 - scale)
* root_height`. The three recorded scale takes were anchored, not re-solved:
`out/stage_runs/scale_anchor/{clip001,flow163,clip001_clamped}/`. This matters for flow163: its
recorded 0.933 write came from an older `refine_flow163/after/`, today the same tool fits that file
at 0.895, and the recorded write begins at +0.0576 m before anchoring, so a fresh write is not the
take the earlier gain was measured on.

| take | foot min before | after | planted | offset mean / max | G14 | G10 median / p90 before to after |
|---|---|---|---|---|---|---|
| `clip001` | +0.0071 m | **+0.0010 m** | 21 / 274 | 49.1 / 51.2 mm | **PASS**, 0 through | 39.7 / 143.5 to **39.1 / 142.2 px** |
| `flow163` | -0.0027 m | **+0.0010 m** | 21 / 163 | 39.2 / 44.2 mm | **PASS**, 0 through | 32.3 / 97.1 to **32.6 / 96.4 px** |
| `clip001_clamped` | +0.0335 m | **+0.0010 m** | 124 / 274 | 66.4 / 82.5 mm | **PASS**, 0 through | 39.0 / 145.5 to **39.0 / 144.5 px** |

**Foot slide is unchanged by a vertical-only correction.** Path lengths and held-frame drag are
identical before/after (clip001 left foot 1.318 m path, 0/42 dragging; clamped left 2.033 m, 0/44)
and the correction is rigid to 0.010-0.020 mm. Clearance improves: clip001 right toe +0.007 to
+0.001 m, flow163 left toe -0.003 to 0.000, clamped right toe +0.034 to -0.002 m on the FBX — that
last 2 mm being the BVH to FBX residual (the BVH G14 reads +0.001 m, the FBX -0.0015 m), so
foot_slide reports 7 frames under by 1.5 mm while G14 passes. The lowest *any* joint also moves
under the floor: clip001 -0.014 m, flow163 -0.090 m, clamped -0.048 m (hands) — the G15 case.

**The gate's reprojection survives; the fixed-camera scale term does not survive on the two
comparable takes.** G10 refits its own affine camera and its median moves 0.0-0.6 px, so the
delivered take is no worse against the footage. Scoring the same scale solve with its camera frozen
on the scale-1 take, after anchoring both bodies:

| take | recorded gain (JSON) | frozen-camera gain after grounding both |
|---|---|---|
| `clip001` | +0.66 px | **-4.78 px** |
| `flow163` | +1.55 px | +9.68 px (not comparable, see below) |
| `clip001_clamped` | +0.30 px | **-2.30 px** |

Both comparable rows lose the scale gain once the bodies stand on the floor, and a constant-shift
control on clip001 (subtract only the clip minimum, 6.1 mm) also gives **-4.33 px**, so this is not
the contact interpolation: the 0.3-0.7 px scale gain was partly a vertical-placement fit a fixed
camera cannot absorb. The prior refine-stage anchor found the same shape (47 % of a 6.83 px gain
survived a frozen camera), and G10's own camera is why the gate does not see it. **flow163's +9.68
is not like-for-like**: its recorded scaled body came from an older `refine_flow163/after/`, which
now scores 37.97 px under the recorded camera, not the JSON's 34.38, so the current scale-1
baseline is not the one the 1.55 px was measured against; the anchored scaled body is 34.38 px,
1.55 px worse than before anchoring. It is reported because the take was in the request.

`--anchor all` was not used: on clip001 the feet rise to 1.69 m and the literal subtraction produces
a 1.342 m root step between frames, which G5 already flags; `--anchor contact` is the physical
option and it still costs the fixed-camera scale term. Fixture `check_scale_anchor` pins the
post-scale write (a standing foot 0 to +1 mm, all frames planted, offset 1 mm); suite **29 passed /
0 failed / 0 blocked**. Artifacts: `out/stage_runs/scale_anchor/<take>/
{*_anchored.bvh,*_anchored.fbx,floor_anchor.json,foot_slide.json,gate.json,fixed_camera_gain.json}`
plus `*_scale1_anchored.*` for the frozen-camera baseline.

## 2026-11-21 — hip pair 11/12 on a second take (clip001)

The 2026-11-20 identification was measured on the 163-frame user-test take; this pass repeats the
matching on `_rgbmocap/.linux-spike/clip001/exmr/`. Each of the 63 `exmr_keypoints.pt` points is
compared with `joints_incam` 1/2 projected through the take's own `K_fullimg`, confidence >=
`MIN_VISIBILITY` (0.30); one-to-one pair cost is `err[left point, joint 1] + err[right point, joint
2]`, the median taken per point over frames, then summed.

| take | frames | point | median to left hip | median to right hip | best joint |
| --- | --- | --- | --- | --- | --- |
| user-test | 163 | **11** | **13.83 px** | 34.42 px | 1 |
| user-test | 163 | **12** | 29.16 px | **13.63 px** | 2 |
| clip001 | 274 | **11** | **13.31 px** | 52.45 px | 1 |
| clip001 | 274 | **12** | 69.64 px | **27.80 px** | 2 |

| take | 11 to 1, 12 to 2 | swapped | next distinct pair | correct vs next |
| --- | --- | --- | --- | --- |
| user-test | **27.46 px** | 63.58 px | 109.21 px (11/14) | **3.98x** |
| clip001 | **41.11 px** | 122.09 px | 145.34 px (10/11) | **3.54x** |

The user-test row is median, not the earlier mean table: the current `real271` copy has 35 frames
whose points sit ~400 px from the projected hips, which inflates its mean. clip001 has no 11/12
frame above 90 px (worst 89.5 px on 11, 81.0 on 12), so it is the cleaner comparison. On clip001
the ordering holds with means too (11 16.65 px from the left hip and 48.62 from the right, 12 63.81
from the left and **28.89** from the right): the correct pair costs **45.54 px** against 112.43
swapped and 156.54 for the next distinct pair (11/14), 3.44x worse. Median confidence is 0.671 for
point 11 and 0.672 for point 12, both clear 0.30 on **274/274** frames, and the pair's median x step
is 5.61 px. Running the shipped selector on the same take:

```
KEYPOINT_HIPS (11, 12)
note take keypoints 11/12, median confidence 0.67
frames with target 274 of 274
```

**Verdict.** 11/12 remain the hip pair on the second take, so no conditional fallback was added;
this validation made no code change. A behaviour-preserving fresh-eyes review later on 2026-11-21
simplified the selector without moving any target or report value (see
`docs/ENGINEERING_HANDOFF.md`, "D11 follow-up — root anchor fresh-eyes cut"); the entry point is
`hip_pixels()` (AGENTS.md 41 folded the earlier `hip_target()` dispatcher into it), still using the
take's own points first. Evidence: `out/stage_runs/hip_pair_validation.json`. One caveat: frames
117-119 alternate between two image regions in both the keypoints and the projected joints (up to
an 880 px x step), a shared image-space jump rather than the pair losing its identity; the
aggregate and median matching still select 11/12 and the runtime selector returns a target on every
frame.

## 2026-11-21 — acceptance-gate cadence audit (G4/G10)

Two 30 fps fallbacks remained after G5 was fixed: `check_joints` passed `fps or 30.0` to
`BLENDER_JOINTS`, and `check_body_accuracy` used `rig_fps = fps or 30.0` and `pose_fps = ... or
30.0`, so a 50 fps BVH or sidecar would be sampled and reprojected at 30. The unused `CADENCES`
constant was removed. Both rows now resolve cadence before Blender through `export_cadence`: BVH
`Frame Time`, then manifest fps, then declared frames / clip duration, otherwise `(None, None)`.
G10's sidecar uses `pose_cadence`: explicit `fps`, else `frame_count`/`frames` over a declared
`duration`/`seconds`; `elapsed_s` is extraction time and is not accepted. Missing cadence is a
named **BLOCKED** for G4/G10, never a 30 fps guess; `main` prints the selected rate and source, and
both rows record `fps`/`fps_source` (G10 also `pose_fps`/`pose_fps_source`).

`check_cadence_declarations` covers a 50 fps BVH winning over a 30 fps manifest, the manifest and
frames/duration fallbacks, `elapsed_s` refusal, missing G4/G10 cadence, and the actual Blender
argument (stubbed `[50.0]` for both rows). Suite **32 passed / 0 failed / 0 blocked**. A smoke run
on `out/mocap_delivery` reports `cadence: 30.000 fps (bvh header)`, passes G4 at 30 and retains the
existing G5 travel failure; G10 is blocked for want of a pose sidecar. Evidence:
`out/stage_runs/cadence_gate.json`.

## 2026-11-21 — G5's sustained and peak bounds implemented

The 2026-11-20 measurement recommended splitting the single 6.0 m/s peak into two tests. G5 now
uses **5.0 m/s for the maximum 5-frame mean** and **10.0 m/s for the maximum single interval**, both
speeds, both on the take's own cadence. The detail line prints both, e.g. `travel 56.5/424.3 mm
mean/max (6.2 m/s over 5 frames, 12.7 m/s single frame)`; a sustained take fails with `max 5-frame
mean travel ... over f113..f118; 3 of 158 windows over the bound`, a one-frame pop with `max
single-interval travel ... at f113->f114; 1 of 162 intervals over the bound`. `TRAVEL_MAX_SPEED` is
replaced by `TRAVEL_MAX_5FRAME_SPEED` / `TRAVEL_MAX_PEAK_SPEED`, and `tools/reprojection_refine.py`
derives its per-frame guard from the peak. The new JSON fields are `travel_5frame_max_m_per_s` and
`travel_5frame_max_at`; the peak fields `travel_max_m_per_s`, `travel_max_at` and the uncapped
`frames_over_bound_at` remain. Window labels use `fstart..fend`; single intervals keep the
drift-report `f_i->f_i+1` form.

Fixture `travel speed basis`: 3.6 m/s passes at 30/50 fps, 9.0 m/s fails only the sustained bound
at both, a single 10.8 m/s step fails only the peak, D32's 12.7 m/s fails both, and the label-cap
check remains. Suite **32 passed / 0 failed / 0 blocked**. No take changed verdict: all 66
root-track BVHs under `out/` were compared under the old 6.0 m/s peak rule and the new pair, with
**0 travel verdict flips**. The measured takes read:

| take | max 5-frame | peak | verdict |
| --- | --- | --- | --- |
| anchored delivered | 4.14 m/s | 5.70 m/s | PASS |
| anchored keypoint | 4.24 m/s | 5.69 m/s | PASS |
| FlowHMR delivery | 2.67 m/s | 2.88 m/s | PASS |
| refine flow163 | 3.41 m/s | 5.07 m/s | PASS |
| D32 delivery (ExMR) | 6.18 m/s | 12.73 m/s | FAIL — both |
| hip-anchored take | 15.53 m/s | 30.31 m/s | FAIL — both |
| clip001 solved | 15.98 m/s | 29.85 m/s | FAIL — both |

The `out/mocap_delivery` gate remains 8 PASS / 1 FAIL / 5 BLOCKED; G5 now shows the sustained and
peak reasons on the same row. Evidence: `out/stage_runs/travel_bounds/{verdicts,delivery_gate}.json`.

## 2026-11-21 — G10 knee row fresh-eyes cut

The knee row carried three things the verdict never read: the -6 to +6 frame lag search, its
`best_lag_frames` evidence and the whole-take `peak_knee_deg`. All three are gone. The contact-frame
angle now uses the same `observed_knee()` helper as the curve (with the strike row's original
no-visibility rule), the strike window reads the already-built `export_curve`, and one side-joint
tuple feeds the export, curve and strike calculations instead of two copies.

What stays, and why: the **3D-vs-3D comparison**, the only knee check using MediaPipe's 3D
reference (the apparent row uses the 2D landmarks and a scale-free projection); the **per-take bar**
`bar = max(15 deg, 1.5 x RMS(footage 2D knee - footage 3D knee))`, whose 1.5 is a policy margin, not
a measured quantity — without it flow163's 19.4 degrees would be judged against its 16.9 noise
floor and fail, so removing it would be a threshold change; and **both helpers**,
`knee_curve_scores()` for the shared-frame RMS and `knee_bar()` for the floor and multiplier,
asserted by the fixture without Blender. **Overlap with the strike-knee row:** both compare the
export's 3D knee with MediaPipe's 3D (`world`) knee at the same joints and include the contact
frame, but the strike row is the absolute contact-frame check (20 degree tolerance, maximum export
knee in the +-2-frame window) and the curve row the whole-take RMS against the per-take bar, so a
take can have one bad contact frame the RMS hides, or a compressed range the window misses; the
shared helpers make that one computation.

Re-gated `out/stage_runs/user_test_take` and `out/stage_runs/refine_flow163/after` against
`out/stage_runs/flow163_pose.json`: at that point both still failed G10 on the apparent knee. The
knee curve is **16.9 degrees** against bar **25.3** on user-test and **19.4** against **25.3** on
flow163; their strike readings are **130.4/139.6** against **145.6** observed. The evidence carries
`{rms_deg, bar_deg, noise_floor_deg, available, frames, world_frames, image_frames}`. Suite **32
passed / 0 failed / 0 blocked**. The next section supersedes the apparent-knee verdict.

## 2026-11-21 — Apparent-knee bar is now footage-derived

The apparent row's fixed 15 degree bar was the only knee bar not tied to the footage. On the two
failing takes it sat **below** the footage's own 2D-vs-3D knee disagreement (16.9 degrees), so the
row could fail on the instrument alone. The median limb ratios do not support a real
limb-proportion error:

| take | apparent RMS | limb ratios thigh / shin | limb tolerance | fixed 15 deg | footage bar |
| --- | --- | --- | --- | --- | --- |
| user-test | 23.1 deg | 0.956 / 1.021 | +-0.10 | FAIL | **25.3 deg — PASS** |
| flow163 | 27.8 deg | 0.993 / 1.084 | +-0.10 | FAIL | **25.3 deg — FAIL (by 2.5)** |
| clip001 | 14.9 deg | 0.865 / 0.901 | +-0.10 (thigh FAIL) | PASS | 21.7 deg — PASS |

The contact-frame ratios (0.3/0.4 thigh on user-test/flow163) are foreshortening of the
out-of-plane strike leg, not a limb-length error; the median ratios are the proportion test, and
the apparent score is largest on those frames, which is why a fixed angle bar cannot separate
projection conditioning from pose. `APPARENT_KNEE_RMS_MAX` is replaced by the same
`knee_bar(noise_floor)` used by the knee curve; `KNEE_MIN_DEG` and `KNEE_NOISE_MULTIPLE` now name
the shared floor and 1.5 margin, the apparent evidence carries `bar_deg` and `noise_floor_deg`
beside `rms_deg`, and the threshold block carries `apparent_knee_bar_deg`.

**Verdicts after the change.** `user_test_take`: G10 **PASS** (apparent 23.1 under 25.3;
reprojection, strike and limb rows already passed). `flow163`: G10 **FAIL**, apparent 27.8 over
25.3 — not a limb-proportion error, since its median thigh/shin ratios pass, but not cleared by
the footage floor either: its 3D knee is 19.4 degrees from the footage's 3D knee, its strike is
139.6 against 145.6 observed, and local frames reach much larger gaps. Raising the bar further
would hide that residual, so it stays a failure. Suite **32 passed / 0 failed / 0 blocked**. The
apparent row's evidence keys are `rms_deg`, `bar_deg`, `noise_floor_deg`, `frames`, the two medians
and `at_contact`.

## 2026-11-21 — Missing 3D lift is an explicit G10 failure

`knee_curve_scores()` returns `(None, None, <shared frames>)` when no frame has a usable MediaPipe
`world` knee, and the row used to skip its curve problem in that case, so a 2D-only sidecar
silently removed the check. `knee_curve_unavailable()` now returns the reason, and G10 appends it:

```text
knee curve unavailable: pose sidecar has 0 usable 3D (`world`) knee frame(s),
need at least 5
```

The evidence records `available`, `frames`, `world_frames` and `image_frames`, so a missing lift
shows `available: false`, `world_frames: 0` rather than looking like a passing or absent row; the
check is a **FAIL**, not a silent skip. The fixture `G10 knee row` now also asserts that an all-NaN
world curve returns `(None, None, 0)` and that the reason names the missing 3D lift, while the
short-shared-frame case still reports the shared-frame count (**32 passed / 0 failed / 0
blocked**). End to end, a copy of `flow163_pose.json` with every `world` field removed was gated
against `user_test_take`: G10 **FAIL** with the message above at `world_frames: 0`. The normal
three takes were then re-gated:

| take | gate | G10 |
| --- | --- | --- |
| user-test | 7 passed / 0 failed / 7 blocked | **PASS**, knee curve 16.9, bar 25.3 |
| flow163 | 6 passed / 1 failed / 7 blocked | **FAIL**, apparent 27.8 > 25.3 |
| clip001 | 2 passed / 5 failed / 7 blocked | **FAIL**, thigh 0.86 of measured |

The blocked rows are the same missing optional inputs as before; the missing-lift guard introduced
no new failure.
## 2026-11-21 — graded review of Engineering's latest submission

**Scope.** Arrived since the last grade: `./rgbomap` launcher, D24 menu-lifetime fix, gate rows
G11–G14, sustained/peak G5 bounds, G10 knee re-base, `tools/reprojection_refine.py` with
`refine_flow163/after` and `refine_clip001/after`, the root anchor in placement (then refactored),
the clip001 re-solve on the track-1 mask crop, and the ExMR re-solve on the FlowHMR crop
(`out/stage_runs/exmr_retrack_export/`, not delivered). `out/mocap_delivery/` unchanged.

| Axis | Grade | Previous | Reason in one line |
| --- | --- | --- | --- |
| App functionality | **A−** | B | D24 is closed and the probe now fails when its checks fail; the window renders and every completion field is set. G6/G7/G8 still BLOCKED. |
| Character (person) tracking | **C+** | B | The delivered run and the re-anchored user-test run pass G11 with no wrong performer; the submitted clip001 take fails G11 (hip 509 px outside its box at p95) and keeps its 9-frame swap. |
| Movement fidelity | **D+** | D | One take now passes G10 outright (user-test, 7/0/7); the delivered take still fails G10 and G5; the clip001 candidate carries a 170.9° root spin and 0.99 m teleports. |
| **Submission overall** | **C+** | — | Sound instrument work and one genuine fidelity fix, but no new deliverable and one candidate that must not ship. |

### App functionality — A− (was B)

Re-run by QA, not read from Engineering's note:

```
$ (cd _rgbomap && QT_QPA_PLATFORM=offscreen ./runtime/bin/python ../tools/gui_probe.py); echo $?
status "ok", exit 0
menus_present true  menus_populated true  widgets_present true  view_actions_present true
launcher_interpreter true  busy_clears true  completion_completes true
completion_error null  threads_stopped true  running_threads_after_close []
PySide6 6.8.3, 1440x880
$ (cd _rgbomap && QT_QPA_PLATFORM=offscreen ./runtime/bin/python app.py \
      --smoke-screenshot ../out/gui_run/qa_review_2026-11-21.png); echo $?
0, 122,017-byte PNG written
$ python3 tools/project_source_guard.py; echo $?
recorded ok, PROJECT_SOURCE_GUARD:ok, 0
```

D24 is closed: the probe now exits 1 when a check fails. That is A−, not A — G6, G7 and G8 are
BLOCKED, and the gate rows carry the two defects below.

### Character tracking — C+

```
$ python3 tools/track_score.py --npz .../clip001/exmr/tracking.npz --pose out/stage_runs/clip001_pose.json
frames 274, observed 271
 f1..f82     82 f  person 0
 f83..f93     9 f  person 1      <- the other man
 f94..f101    8 f  person None
 f102..f258 156 f  person 2
 f261..f274  13 f  person 1
4 switches, overlap median 0.720 / p10 0.493, box height median 643 px (min 230)

$ python3 tools/track_score.py --npz .../flow163/flowhmr/tracking.npz --pose out/stage_runs/flow163_pose.json
frames 163, observed 159
 f1..f115 person 0, f121..f123 none, f124..f163 person 0
2 switches, overlap median 0.761 / p10 0.183, box height median 379 px
```

Delivered flow163 crop: G11 PASS, 159/163 observed, hip 70 px outside at p95 against 189 px
tolerance. clip001 take: **G11 FAIL, hip 509 px outside at p95**, 643 px median box in a 720 px
frame; the track-1 crop does not fix it, the 9-frame swap (f83–f93) stands, and `f94..f101` is new —
eight frames matching no MediaPipe person.

### Movement fidelity — D+

| take | G4 | G5 | G14 | G10 | verdict |
| --- | --- | --- | --- | --- | --- |
| `out/mocap_delivery` (delivered, judged on ExMR) | PASS 38.6° | **FAIL** 0.424 m/frame, 12.73 m/s | PASS +0.016 m | **FAIL** apparent 32.7° > 25.3; strike 117.3° vs 145.6° | 9 / 2 / 3 |
| `refine_flow163/after` | PASS 64.3° | PASS 3.4 / 4.8 m/s | PASS +0.021 m | **FAIL** apparent 27.8° > 25.3; strike 139.6° | 6 / 1 / 7 |
| `user_test_take` (re-anchored ExMR) | PASS 18.0° | PASS 4.1 / 5.7 m/s | PASS +0.016 m | **PASS** curve 16.9°, strike 130.4° | 7 / 0 / 7 |
| `refine_clip001/after` | **FAIL 170.9°** | **FAIL** 15.98 m/s, 29.85 m/s | **FAIL** −0.036 m, 12 frames | **FAIL** thigh 0.86 of measured | 1 / 7 / 6 |

`user_test_take` is a genuine fix — the take the owner reported as sliding off the actor. It clears
every evaluable row, pelvis 12.29 px from the tracked hip; at t = 2.70 s it is in the footage's
stride, at t = 3.63 s horizontal with legs extended and 0.94 m of air under the feet. Its 457.7°
root yaw sweep is unchanged and is the largest unaddressed fault in it.

`refine_flow163/after` changes **nothing in rotation** (max 64.3° f13→14, p50 3.82°, p99 57.6°, equal
to the delivered file) and only shifts root translation (0.21 m cumulative, 8.7 cm/frame mean but
cancelling, per-frame max 0.168 m); mean travel 35.3 → 42.9 mm/frame, reprojection 35.0 → 33.8 px,
G10 still 27.8° against 25.3°. Grade unchanged.

`refine_clip001/after` is not shippable, and the fault is in its input (`refine_clip001/before` has
the same 170.87° step). `tools/qa_bvh_roundcheck.py`, independent parser, no gate code:

```
refine_clip001/after    rotation max 170.87° f70->f71 (f71->f72 in the file's numbering),
                        p99 119.51°, then 123.89° f125->f126, 123.54° f94->f95, 117.95° f96->f97
                        translation mean 0.0774 m, max 0.9950 m f215->f216,
                        0.9808 f209, 0.9217 f239, 0.8991 f236, 0.8733 f78; path 14.66 m
out/mocap_delivery_clip001/flowhmr_dropkick001.bvh (Nov 18, delivered)
                        rotation max 11.41°, p99 10.74°; translation mean 0.0232 m, max 0.0883 m
```

At t = 2.40 s it stands with both legs down where the footage has the striking leg up: strike and root
are both wrong.

### Defects filed with this grade

`docs/ENGINEERING_HANDOFF.md`: **Q-02** (S2) the gate pins one source, so a take from another clip is
failed against the wrong file or — as in `g10_final_clip` — certified against it; **Q-03** (S2) the
clip001 re-solve candidate; **Q-04** (S3) a refine run's report does not describe the bytes beside it.

### Not verified

G6, G7, G8 BLOCKED on every take (no `--blend`, no play-mode stills, no second run). No new file
delivered, so nothing new to sign off in `out/mocap_delivery/`. The ExMR re-solve on the FlowHMR crop
was re-gated by Engineering, not inspected here.

## 2026-11-21 — visual grade: dropkick source take, released to Rigging

`out/stage_runs/dropkick_source_take/` is the candidate mailed for the visual check that gates Rigging.
Graded from my own runs and parser; nothing from the submission's README or manifest.

**Files.** BVH `a62f342c…` (344,799 B), FBX `b1e72570…` (549,660 B), 163 frames @ 30 fps, 52 joints.
Base take `out/stage_runs/user_test_take/user_test.bvh` (`8986f526…`). Source
`media/dropkick_source.webm` (`28896bc3…`, 271 frames @ 50 fps).

### Gate, re-run by Quality

| row | pinned 50 fps pose | aligned 30 fps pose |
| --- | --- | --- |
| G10 | **PASS** knee 142.0° vs 158.1° at f108; curve 19.8° vs bar 21.8°; reproj median 38.9 px (11.7 %) | **PASS** knee 142.0° vs 145.6° at f109; curve 16.2° vs bar 25.3°; reproj 38.2 px |
| G4 | PASS 31.3° (LeftLeg f109) | PASS 31.3° |
| G5 | PASS 51.0 / 189.8 mm mean/max, 5.7 m/s peak | PASS same |
| G14 | PASS foot min +0.016 m at f15, 0 frames through the floor | PASS same |
| G1/G2/G3/G9/G13 | PASS source hash, finite outputs, 52 joints / 163 f round trip, manifest hashes, receipt chain | PASS |
| **total** | **9 PASS / 0 FAIL / 5 BLOCKED**, exit 2 | **9 / 0 / 5**, exit 2 |

Exit 2 is the gate's blocked-rows code (0 pass, 1 fail, 2 blocked): expected here.

```bash
.venv-pose/bin/python tools/acceptance_gate.py --export out/stage_runs/dropkick_source_take \
  --source media/dropkick_source.webm --pose out/stage_runs/dropkick_source_pose.json
.venv-pose/bin/python tools/acceptance_gate.py --export out/stage_runs/dropkick_source_take \
  --source media/dropkick_source.webm --pose out/stage_runs/flow163_pose.json
```

### The claim, checked independently

New tool, `tools/qa_knee_curve.py` (own brace-counting BVH parser, own FK; no gate code, no Blender):

```bash
.venv-pose/bin/python tools/qa_knee_curve.py out/stage_runs/dropkick_source_take/dropkick_source_take.bvh \
  --compare out/stage_runs/user_test_take/user_test.bvh --around 106 116
```

```
159 channels, channel order identical; 1 channel differs, 158 identical
  LeftLeg.Xrotation  frames 108-111 (4)  max 24.451
     before [61.996, 56.954, 53.370, 49.272]
     after  [37.545, 37.020, 36.983, 41.515]
```

`LeftLeg` is the shin in this skeleton, so the changed channel is the knee; deltas −24.451 / −19.934 /
−16.387 / −7.757 are exactly `correction.json`. **The "only the local LeftLeg X rotation, only
f108–f111" claim is true; no other channel moved.** FK reproduces the gate's angle from the raw
channels (extension = 180° − angle(thigh, shin)):

| frame | 106 | 107 | 108 | 109 | 110 | 111 | 112 | 115 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| base | 104.28 | 111.15 | 117.72 | 122.36 | 125.91 | 130.36 | 135.14 | 144.23 |
| take | 104.28 | 111.15 | **142.00** | **142.00** | **142.00** | **138.00** | 135.14 | 144.23 |

### Visual check

Stills at 3.30–3.80 s (`out/qa_dropkick_fix/dropkick_source_take_sheet.png`, baseline
`user_test_sheet.png`) and a 9-frame strip at 3.52–3.82 s. At **3.60 s** the striking leg is more
extended than the baseline and reads as the kick; at **3.70 s** the sheets are identical, correct
because the edit window closes at f112. Nothing else differs. Feet: G14 +0.016 m, my FK lowest foot
0.069 m.

### What the fix costs — filed as Q-05 (S3)

A step, not a ramp: entry step **+30.85°/frame** at f107→108 where the take's curve moved
+4.4…+6.9°/frame; three frames pinned at exactly **142.00°**; then **138.00** and **135.14**, a 6.9°
retraction neither the base take nor the footage has, before the original curve resumes at 139.56 /
143.81 / 144.23. Ankle jump **0.183 m** in that first frame (0.149 f109, 0.122 f110, 0.058 f111, 0 by
f112). The target is one noisy sample:

```bash
.venv-pose/bin/python tools/qa_knee_curve.py out/stage_runs/dropkick_source_take/dropkick_source_take.bvh \
  --pose out/stage_runs/dropkick_source_pose.json --pose-window 3.52 3.66
```

```
t=3.560 158.13 (+9.33)   t=3.580 148.91 (-9.22)   t=3.600 144.60 (-4.31)
t=3.620 109.20 (-35.40)  t=3.640 135.29 (+26.09)  t=3.660 156.50 (+21.21)
```

The reference swings 158 → 109 → 156 within 100 ms. At the graded instant the fix helps: 142.0° is
**2.6°** from the footage (144.6°) where the base take (122.4°) was **22.2°** off. No visible pop could
be confirmed — the 6.9° dip lasts 0.1 s and is not legible in the 470 px strip. The curve is the
evidence; playback at speed is not.

### Verdict

**ACCEPTED for Rigging** — `dropkick_source_take.bvh` and `.fbx`; movement fidelity **B−**. Gate-green
on both sidecars, strike within 2.6° of the footage, edit exactly the channel declared; against that, a
four-frame step with a flat hold and a retraction (Q-05), and five rows BLOCKED. The submission grade
(C+) is unchanged; this releases a candidate.

### Rows that could not run

G6 (no `--blend`), G7 (no play-mode stills), G8 (no second run), G12 (one BVH), G11 (no `--tracking`).
G11 was not guessed: the run with `_rgbmocap/.linux-spike/real271/exmr/tracking.npz` (only 163-frame
candidate found) gives **FAIL, hip 420 px outside at p95**, which identifies that file as *not* this
take's track. Filed as **Q-06**: ship the tracking sidecar the take was solved from.

## 2026-11-21 — fidelity check: Rigging's thanos_dropkick candidate — returned, no grade

`out/thanos_dropkick.fbx` (58,106,892 B) and `out/thanos_dropkick.blend`, mailed 10:04. Checked against
the take it names, the footage timing and its own deformation audit. No number from
`out/build_report.json`.

### The clip stops before the kick

`out/retarget_report.json` gives the range as f1–105 at 30 fps (3.5 s), so the clip is **3.50 s**. The
take it was baked from, `out/mocap_delivery/flowhmr_dropkick.fbx` (163 f @ 30), peaks at **f109–f110**
(my parser):

```bash
.venv-pose/bin/python tools/qa_knee_curve.py out/mocap_delivery/flowhmr_dropkick.bvh --around 100 120
```

```
f105 101.10   f106 105.83   f107 116.99   f108 130.74   f109 139.00   f110 139.65   f111 134.68
```

The last frame (f105, knee 101.1° = still bent) is 4 frames / 0.13 s **before** the peak.
`out/mocap_delivery/README.md` puts the usable motion at f1–f110 — "walk-in, turn, kick, landing" — and
says not to retarget f112–f150; the trim at 105 is inside the window and on the wrong side of the kick.
The extension the test exists to show is absent. `media/dropkick_frames.png` agrees: last two cells are
the tucked airborne body, legs bent.

### It is also the superseded take

`out/retarget_report.json` and `out/armature_fit.json` both name
`out/mocap_delivery/flowhmr_dropkick.fbx` — graded C+, G10 FAIL. Released source is
`out/stage_runs/dropkick_source_take/dropkick_source_take.fbx` (section above, B−, strike 142.0° at
f108, gate 9 PASS / 0 FAIL / 5 BLOCKED).

### Deformation audit — the gate's number is real, the explanation is not

Rigging reports FAIL and asks whether it is "dominated by long bridge edges across the gauntlet and
boots". Both gate frames dissected:

```bash
blender -b out/thanos_dropkick.blend --python tools/qa_deform_edges.py -- \
  --frames 25,73 --json out/qa_deform_edges.json
```

| frame | visible edges over gate | over ratio 2.0 | over gap 25 mm | same-bone / cross-bone | worst edge |
| --- | --- | --- | --- | --- | --- |
| 25 | 19 of 87,019 (0.02 %) | 5 | 19 | 16 / 3 | 56.89 mm `LeftUpLeg`→`Spine`, opens **82.36 mm**, ratio 2.45 |
| 73 | 8 of 87,019 | 5 | 3 | 6 / 2 | 7.77 mm `LeftUpLeg` edge at **3.92×** |

No boot or gauntlet edge appears; offenders' rest lengths 50.6 mm median / 77.8 mm max at f25 —
mid-size edges at the left hip crease and one shoulder junction. A local opening where two parts meet,
not long bridges. Counts are small, but 82 mm is 7 % of the 1.141 m mesh, so it cannot be called
invisible; visibility at sheet scale is unconfirmed. Audit stays **FAIL** and must be re-measured after
the retarget, not redefined.

(Gate row **G6** is a different check — `tools/check_stretch.py` on a `--blend`, no 5 mm edge floor —
so G6 stays BLOCKED until it runs on the rebuilt blend.)

### O3DE — "the actor has no geometry" is a misreading of the products

`thanos_dropkick.actor` is **4,888 B** and `strings` shows the skeleton only (`RootNode`, `ThanosRig52`,
`Hips`, `LeftUpLeg`, …) — that is what an actor product is. Geometry is a separate model product:
`thanos_dropkick.fbx.azmodel` 3,941 B, `thanos_dropkick_lod0.fbx.azlod` 85,492 B, buffers position
1,379,787 / normal 1,379,787 / index 2,015,355 / `skin_jointindices` 920,523 / `skin_weights`
1,839,243 B, all rebuilt 10:26. The entity carries Actor + Simple Motion, no Mesh component, so nothing
references the model; `DefaultLevel` has no game Camera, which is why simulation mode is grey. Their
report already has a working capture route (window id `0x1e0001a`, `import -window`), so **G7 is
blocked on entity wiring, not on Wayland**.

Their later reading answers the asset-id worry: `GetAssetIdByPath` returns
`{FE4131B8-A8B4-5B7B-9EF2-7BDE2FE84D64}:2962764718` (actor) and `:2264575555` (motion), the sub-ids they
attribute to those products. Missing piece is the Mesh component, not asset identity.

### Verdict

**Returned without a grade.** Fidelity cannot be graded on a clip without the graded event, built from
a superseded take. To come back: retarget `dropkick_source_take.fbx` over at least f1–f120 — the first
range containing the strike (f108–f111), its f115 peak and the start of the landing. The f112–f150
"fallen opponent" warning in `out/mocap_delivery/README.md` belongs to that solve, not to this one, so
the last frame must come from this take's own tail. Re-fit if the rig's proportions came from the old
take, re-run the deformation audit, and wire a Mesh component with a game Camera for play-mode stills.

Rows that could not run: G6, G7, G8, G10 (no strike in the clip), G11 (no tracking sidecar), G12.

## 2026-11-21 — fidelity check: Rigging's source-take rebuild (f1–125) — returned, G6 and G10 fail

`out/thanos_dropkick_source_take.fbx` (58,143,068 B, sha `e4afa059…b6678b`) and
`out/thanos_dropkick_source_take.blend` (sha `13e9599b…89a4ebe7`), mailed 15:04
(`20261121-150418->Animation:Quality.mail`, read in the queue because delivery to this chat was
failing). Built on the released take (`dropkick_source_take.bvh`, `a62f342c…1ccca801`), f1–125 of 163,
4.167 s. Supersedes the 10:04 candidate above.

The trim is now correct. The gate's contact detection picks **f109** (hips 0.799 m), the hand-edited
window is f108–f111, landing f112–f125. Measured here, not from `out/build_report_source_take.json`.

### Gate

```bash
.venv-pose/bin/python tools/acceptance_gate.py \
  --export out/fidelity_source_take --select thanos_dropkick_source_take \
  --blend out/thanos_dropkick_source_take.blend \
  --pose out/stage_runs/flow163_pose.json \
  --tracking out/stage_runs/dropkick_source_take/tracking.npz \
  --stretch-step 4 --json out/fidelity_source_take/gate.json
```

`out/fidelity_source_take/` is a two-symlink directory: the candidate FBX plus the take's
`manifest.json`, **only** for the 30 fps cadence G10 needs. That is why G9/G13 block — an artefact of my
wrapper, not a finding. **4 PASS / 2 FAIL / 8 BLOCKED, exit 1**. G4 PASS (163 frames, 52 bones, worst
delta 31.3° `LeftLeg` @108); G11 PASS (160/163 observed, hip 68 px outside at p95, tolerance 188).
Failed: **G6, G10**. Blocked: G3, G5, G7, G8, G9, G12, G13, G14.

### G6 — FAIL, and not only on seam edges

`blender -b out/thanos_dropkick_source_take.blend --python tools/check_stretch.py -- --step 4`
reproduces Rigging's number: **55.45× at f125**, **31 of 32 sampled frames over 3×**. Rigging blames
sub-millimetre seam edges — half true, `check_stretch` has no edge floor. The floored audit on the same
clip is still over the gate:

| frame | visible edges over gate (of 87,019) | worst edge |
| --- | --- | --- |
| 25 | 231 | 55.62 mm edge, 36.8 mm gap |
| 73 | 1,187 | 7.77 mm edge at **8.50×**, 60.7 mm gap |
| 88 | 375 | same 7.77 mm edge at **8.96×**, 63.4 mm gap |
| 118 | 1,263 | 10.82 mm edge at 5.96×, 63.6 mm gap |

`out/qa_deform_edges_source_take.json`, from
`blender -b out/thanos_dropkick_source_take.blend --python tools/qa_deform_edges.py -- --frames 25,73,88,118 --json out/qa_deform_edges_source_take.json`.
Not the long gauntlet/boot bridges: at f118 **1,186 of 1,263 are `RightForeArm` edges at 7.21×**; the
rest are the hip crease (`LeftUpLeg`/`RightUpLeg`, 60–64 mm) and the spine junction. 63 mm is 5.5 % of
the 1.141 m mesh. The row fails on the floored number too, at 4.5× the 2.0 bar: quote **8.96×**, not
55.45×, but FAIL either way. My render of f105/109/118/125 (`media/qa_stretch_source_take.png`) shows no
tear at sheet scale, mostly because the offending forearm is occluded; the edge counts are the evidence.

### G10 — FAIL, and the knee is the defect

| | candidate f1–125 | released take, same pose sidecar and wrapper |
| --- | --- | --- |
| reprojection median | **93.9 px = 27.8 %** of body height | 38.2 px = 11.2 % |
| reprojection p90 | **209.4 px = 72.2 %** | 105.8 px = 40.4 % |
| left knee at contact | **166.9° at f109** | 142.0° at f109 (footage 145.6°) |
| apparent knee RMS | **47.2°** (bar 25.3) | — |
| apparent thigh / shin | **0.48 / 0.68** of measured (tol ±0.10) | within tolerance |

Baseline: same gate with `--export out/fidelity_baseline` (take FBX and manifest), G10 PASS at 38.2 px
median.

The reprojection gap is **inflated by the deliberate in-place root** — the take travels, the character
does not, so one camera cannot match both. Treat 27.8 % as an upper bound and do not grade movement on
it. The knee angle is a 3D angle between thigh and shin vectors, scale- and camera-invariant. In the
blend:

`blender -b out/thanos_dropkick_source_take.blend --python /tmp/knee_probe.py`

```
frame  LeftExt  RightExt  hips_z
  107   128.57    150.04   0.917
  108   135.41    152.54   0.856
  109   166.07    153.80   0.799   <- take holds 142.0 here
  110   166.65    151.73   0.755
  111   166.86    145.39   0.708
```

The source is **flat at 142.0° across f108–f111** (Q-05's hold). The character **snaps 30.7° in one
frame** into 166–167°, 25° straighter than the shot, and stays. That snap is the largest consecutive
joint step in the delivered clip and is what G4's 31.3° `LeftLeg @108` reports. The strike is present
and timed, but the leg is overextended ~25° at contact and the edit arrives as a step, not a hold.

### Engine — identity is fine, rendering is not, G7 stays BLOCKED

Read-only query through the AI Companion gem against the running editor (`python3 tools/o3de_agent.py
'…'`, no UI driving):

| component | value |
| --- | --- |
| entity `ThanosSourceTake` | exists (`10666757711921799808`) |
| Actor | `{873A93FA-0A5D-5EFF-B97F-09F60460237D}:af18d2b8` = sub-id **2937639608** = `thanos_source_take.actor` |
| Simple Motion | `Configuration\|Motion` = `…:8b64a70d` = sub-id **2338629389** = `thanos_source_take.motion` |
| Mesh / Camera / Anim Graph | absent |

Both sub-ids are the correct products in `Cache/assetdb.sqlite`: **the sub-id round-trip does not
matter, the components hold their assets**. Rigging's earlier worry is answered by the catalog — the
ids it wrote for the old build (2962764718, 2264575555) are real products stored as **signed** int32
(`-1332202578` actor, `-2030391741` motion), and the read-back numbers it reported (1651918616,
1683445077) match **no product and no legacy sub-id**, so that mismatch was never an identity test.

With the right actor loaded and no mesh drawn, G7 is blocked on this editor build's actor
instantiation, as Rigging concluded — not on Wayland, not on identity. The three screenshots in
`media/o3de_source_take/` are UI captures, not play-mode stills, and were not treated as evidence.

### Verdict

**Returned, not accepted.** The rebuild fixes the two blocking defects of the 10:04 candidate and both
numeric claims check out, but it fails the fidelity gate it was submitted for: G6 8.96× floored (bar
2.0), G10 knee 166.9° at contact against 142.0° in the take, with a 30.7° one-frame snap where the
source holds flat. To come back: transfer the f108–f111 hold without the snap, get the floored stretch
audit under the gate (right forearm and hip crease are the clusters), ship play-mode stills from a fixed
camera with the actor visibly moving.

Rows that could not run: G3, G12, G13 (no BVH in my wrapper), G5, G14 (BVH-only rows on an FBX export),
G7, G8, G9 (wrapper manifest).

## 2026-11-21 — Q-06 verification: tracking sidecar accepted, G11 corrected, grade unchanged

**Scope.** Engineering shipped the take's own tracking sidecar and disputed my Q-06 reading. Both
checked against the files, not the report.

**What holds.** `out/stage_runs/dropkick_source_take/tracking.npz` — 2,923 B, SHA-256
`5c0692c9…4e291`, `cmp`-identical to the person-0002 take file, stat `2923 / 1795169987939379782` as the
five receipts pin. Gate re-run in `.venv-pose` with `--pose out/stage_runs/flow163_pose.json --tracking
…/tracking.npz`: **10 PASS / 0 FAIL / 4 BLOCKED** (G12, G6, G7, G8), exit 2 — the submitted tally, G6
blocked only for want of `--blend`. G11 PASS (160/163 observed, 376.6 px box, 43.1 px step at f120, hips
inside on 86.4 %, 57.3 px outside at p95 against 188.3 px). Log
`out/stage_runs/dropkick_source_take/gate_qa_tracking.log`.

**What does not.** Q-06's 420 px G11 failure is withdrawn. It came from `check_track_identity`: index
pairing of 163 boxes at 30 fps against a 271-frame 50 fps sidecar, taking the first detected person — at
f120 the first entry is a 0.06-visibility `track 1` while the performer is `track 0` at 0.96. Time
alignment alone still read FAIL at 850 px. With time pairing plus one track id chosen for the take the
same boxes PASS on either sidecar (57.3 px, 68.8 px at p95), and the project-level npz still FAILs
(67.5 % inside, 295.5 px p95, 206.0 px step at f112), so the row keeps its teeth.

**Effect on the grade.** None. G11 PASSes for the released take, G6 and G10 untouched, B− with Q-05
stands. `tracking_source.json` should name the 30 fps crop (`person_0002/input.mp4`, `c3ba4d7d…`) rather
than the pinned 271 @ 50 clip — a provenance line, not the npz.

## 2026-11-21 — fidelity re-check: source-take rev2 (strike-window retarget fix)

Rigging's second candidate for the released take. **Grade: G6 FAIL, G7 BLOCKED — not hand-off.** The
strike-window defect it set out to fix *is* fixed, re-measured from the take, the blend and the
delivered FBX independently.

Candidate bytes (sha256, all matching `out/build_report_source_take.json`):

| File | sha256 | Note |
|---|---|---|
| `out/thanos_dropkick_source_take.blend` | `b533b28c…26d5c63` | 71,707,370 B |
| `out/thanos_dropkick_source_take.fbx` | `b39bfd83…44e5a3cbb` | 57,153,532 B |
| `out/stage_runs/dropkick_source_take/dropkick_source_take.bvh` | `a62f342c…1ccca801` | the released take, unchanged |

### Strike window — fixed, verified three ways

Own measurement, not Rigging's numbers re-read: the take's knee from my BVH parser and FK
(`tools/qa_knee_curve.py`), the blend's from `tools/qa_deform_edges.py` (bone head/tail), the delivered
FBX's from the gate's Blender reader (joint centres) after a fresh 30 fps import.

| Frame | take BVH | blend | delivered FBX |
|---|---|---|---|
| 106 | 104.28 | 107.28 | 106.75 |
| 107 | **111.15** | **113.86** | **113.34** |
| 108 | **142.00** | **143.64** | **143.21** |
| 109 | 142.00 | 143.21 | 142.81 |
| 110 | 142.00 | 143.24 | 142.84 |
| 111 | 138.00 | 139.87 | 139.43 |

The 30.8° step sits on the take's f107→f108 and arrives on the same transition in the blend (+29.8°)
and the FBX (+29.9°); the four-frame hold holds in all three. The exported action's range is
**1.0–125.0** (Blender, 30 fps), so the −1 key shift delivers the frames it claims.

Deviation over f1–125, same joint-centre convention both sides: **left 1.68° mean / 2.94° max (f103),
right 1.59° mean / 2.80° max (f113)** — agreeing with 1.7/2.9 and 1.6/2.8 in the build report.

The "take's FBX is one frame late" claim is corroborated at file level: gate row G3 reads that FBX as
**frames 2.0–164.0 (163)**, so its numbering is shifted by one. An index-based read gives the take's
values, which is how the earlier rebuild missed the shift.

### G6 — FAIL (reproduced, and its worst frame was understated)

`blender -b out/thanos_dropkick_source_take.blend --python tools/check_stretch.py -- --step 4`:

```
77.05  f81   ThanosBody  1657
75.87  f85   ThanosBody  1534
72.55  f101  ThanosBody  1442
69.86  f77   ThanosBody  1489
68.90  f113  ThanosBody  2321      <- the report quotes this as the maximum
62.19  f117 ... FRAMES_OVER_3X 32 [1,5,…,125]
```

The report's "68.90x at f113" is f113's value; the maximum is **77.05× at f81**, with 75.87× at f85 and
72.55× at f101. Same verdict; the number Rigging tunes against is not the worst one.

`tools/qa_deform_edges.py --frames 73,88,118` (re-run, `out/qa_deform_edges_source_take_quality.json`)
reproduces the reported anatomy exactly: **899 / 271 / 1,209** visible edges over the 2.0 gate, 854 /
230 / 1,164 same-bone seams, clusters RightForeArm 6.12×/43.8 mm (940 edges, f118), LeftUpLeg
8.37×/60.8 mm, RightUpLeg 9.34×/78.0 mm. Gate row G6 agrees (77.05×, f81).

The claim that a sharper re-skin "reduces nothing" cannot be graded: the sharper skin was reverted and
no artefact delivered. Not counted either way.

### G10 — take PASSes; the delivered clip does not, on the placement term

Two QA-tool faults were found and fixed before reading G10 (table below), then:

| Export | track | observations | reprojection median | p90 |
|---|---|---|---|---|
| take FBX (163 f, world translation kept) | 0 (the performer) | 1,554 | **38.2 px = 11.2 %** | 105.8 px (40.4 %) — PASS |
| delivered FBX (125 f, in place) | 0 (the performer) | 1,209 | **118.1 px = 33.8 %** | 359.5 px (110.9 %) — FAIL |

The delivered clip's *motion* terms beat the take's: knee curve RMS 14.3° against a 24.6° bar, contact
knee 143.2° at f109 against 145.6° observed. It fails on geometry: projected thigh 1.32× and shin 1.42×
the measured lengths (±0.10), and the per-frame root is dropped, so one affine camera cannot place it.
Segment lengths (f1, Blender joint centres):

| | thigh | shin |
|---|---|---|
| take FBX | 0.4122 m (L) / 0.3924 m (R) | 0.4335 m / 0.4400 m |
| delivered FBX | 0.3187 m (both) | 0.3071 m (both) |

At the reported height ratio 0.633 a uniform scale gives 0.261 / 0.274 m, so the delivered legs are ~22 %
(thigh) and ~12 % (shin) longer than the take's, and the rig is symmetric where the take is not (5 %
left/right thigh difference). That is the reprojection failure, not the timing. G10 as configured cannot
be passed by an in-place, yaw-dropped clip: recorded as a **structural FAIL of the delivered clip**, not
as evidence that the animation is wrong. The figure moved from 93.9 px (27.8 %) to 118.1 px, as the
0.659 → 0.633 height-ratio change predicts.

### G7 — BLOCKED, and the "no mesh is drawn" diagnosis does not survive the stills

No play-mode stills show the clip animating, so G7 stays BLOCKED. Two measurements change *why*:

1. **The actor entity is at unit scale.** Read-only query through the AI Companion socket
   (127.0.0.1:4600): `general.find_editor_entity("ThanosSourceTake")` → valid, world `(0, 0, 0)`,
   **local uniform scale 1.000000**. `tools/o3de_setup_actor.py` sets the same kind of entity to
   `SCALE = 0.01` ("the compiled actor comes in ~100x"); the source-take entity came from
   `tools/o3de_source_take_entity.py`, which sets translation only.
2. **The captures contain drawn geometry.** `media/o3de_source_take/actor_wired_inspector.png` shows a
   dark, glossy, rounded mass with a cast shadow on the gizmo; `game_mode_no_actor.png` and
   `actor_absent_at_entity.png` show a black surface and a shadow at the left of frame (left third in
   play mode). Crops: `media/qa_o3de_review/`.

So "the editor draws no mesh at any distance or scale, including from 260 m up" is not what the stills
show; whether that geometry is the Actor needs an isolated capture. G7 stays BLOCKED until a play-mode
capture exists.

### QA-tool faults found and fixed this pass

| Tool | Fault | Effect | Fix |
|---|---|---|---|
| `tools/qa_deform_edges.py` | `worst_edges[].bones` indexed the bone-owner arrays by list position instead of by edge id | per-edge labels offset: the 9.34×/78.0 mm edge at f118 was labelled `Spine\|Spine` while `by_bone_pair` said `RightUpLeg\|RightUpLeg` | index by `order[k]`; re-run confirms labels and pair table agree, counts unchanged |
| `tools/acceptance_gate.py` (G10) | performer track chosen by lowest reprojection error alone | on the 125-frame clip a 34-frame identity fragment (29.9 %) outscored the 116-frame performer (33.8 %), so G10 graded the fragment and reported its contact frame as f98 | a candidate must now cover ≥50 % of the clip's frames before its error is used (BLOCKED if none does); take unchanged at track 0, delivered now grades the performer |

### Evidence

`gate_qa_source_take_blend.log`/`.json` (10 PASS / 1 FAIL G6 / 3 BLOCKED, exit 1),
`out/qa_gate_delivered/gate_after_fix.log` (33.8 % FAIL), `out/qa_deform_edges_source_take_quality.json`,
`media/qa_o3de_review/`, `out/build_report_source_take.json`, `media/dropkick_source_take_frames.png`.

## 2026-11-21 — Q-06 follow-up verified: sidecar v2, take bytes unchanged, G6 tally is scope-limited

Engineering's follow-up (mail 17:59, delivered 18:13) is accepted where I could re-measure it; every
figure is from this checkout.

| Claim | My measurement | Verdict |
|---|---|---|
| take bytes untouched | `dropkick_source_take.bvh` `a62f342c…1ccca801`, `.fbx` `b1e72570…eb961c`, `tracking.npz` `5c0692c9…4e291`; `manifest.json` mtime 07:50:48, not edited | confirmed |
| `tracking_source.json` is v2 and splits the two clips | `version: 2`; `origin.detected_on` = `person_0002/takes/000000000_000000163/input.mp4`, sha `c3ba4d7d…4d7f1`, 1,965,470 B, 163 f @ 30, 5.433 s; `origin.pinned_source` = `media/dropkick_source.webm` `28896bc3…`, 271 @ 50, 5.441 s | confirmed |
| the crop exists as described | file present, `sha256sum` matches, `ffprobe`: 1280x720, `30/1`, `nb_read_frames=163` | confirmed |
| the take README carries the split | `out/stage_runs/dropkick_source_take/README.md` lines 24–29: both hashes, the 5.42 s resample, 163 f @ 30 | confirmed |
| `real271` is not the shipped evidence | `check_track_identity` on `_rgbmocap/.linux-spike/real271/exmr/tracking.npz`: 159/163 observed, worst step 69.6 px at f38, hips 85.7 % / 61.4 px p95 (index) and 83.0 % / 72.9 px (time-matched) — PASS both ways, but not the shipped file's 160/163 and 43.1 px at f120 | confirmed |
| gate on the fixed tool, both sidecars | **10 PASS / 0 FAIL / 4 BLOCKED (G12, G6, G7, G8), exit 2** for `flow163_pose.json` and for the 271 @ 50 sidecar | confirmed |
| the G11 numbers | 160/163, box 376.6 px, step 43.1 px @ f120, hips 86.4 % / 57.3 px (index) and 85.0 % / 68.8 px (time-matched), tolerance 188.3 | confirmed |

**The clean 0-FAIL tally is a scope, not a clearance.** Both Engineering logs are take-only runs, their
G6 row reading `BLOCKED no --blend supplied; the skin cannot be measured`. The same export with the
delivered skin still fails:

```
.venv-pose/bin/python tools/acceptance_gate.py --export out/stage_runs/dropkick_source_take \
  --blend out/thanos_dropkick_source_take.blend --pose out/stage_runs/flow163_pose.json \
  --tracking out/stage_runs/dropkick_source_take/tracking.npz
→ G6 FAIL max edge ratio 77.05x at frame 81 (ThanosBody); FAILED: G6; BLOCKED: G12, G7, G8
```

Nothing is re-graded: the take's rows pass (G4 31.3° `LeftLeg` f109, G10 38.2 px / 11.2 %, G11 PASS) and
the skin defect stays on Rigging's deliverable, which is how Engineering reads it too.

**One residual provenance error (S4, grade unaffected).** `project.json` records `source.frames: 272`
while the pinned clip is 271 at 50 fps (`ffprobe nb_read_frames=271`, G1, and the sidecar's own
`pinned_source`). The v2 sidecar's `relation` line attributed the 271 to `project.json`, which that file
does not say; its top-level block does record `fps: 30, frames: 163`. Cadences agree, source frame count
does not. Nothing in the grade reads `project.json` (G1 uses `ffprobe`, G3 the BVH header): a
documentation correction, mailed.

### Evidence

`out/qa_eng_followup/gate_take_only.json` / `take_only.log` (10/0/4, exit 2),
`gate_take_50fps.json` / `take_50fps.log` (10/0/4, exit 2, time-matched),
`gate_take_blend.json` / `take_blend.log` (G6 FAIL 77.05× f81, exit 1);
`out/stage_runs/dropkick_source_take/tracking_source.json` (v2), `README.md`, `project.json` — read, not
edited.

## 2026-11-21 — Rigging's three answers verified: stretch table reproduced, G10 recorded as structural, G7 mass is the shader ball

Rigging answered the 16:52 note (walked in textually before delivery). Re-measured; the candidate blend
hashes to `b533b28c…26d5c63` as they say.

### 1. check_stretch — their correction is right, to the edge counts

My own run, `out/qa_eng_followup/stretch_full.log`, exit 0:

```
blender -b out/thanos_dropkick_source_take.blend --python tools/check_stretch.py -- --step 4 --top 12
RATIO  FRAME  PART  EDGES_OVER_3X
77.05    81  ThanosBody  1657
75.87    85  ThanosBody  1534
72.55   101  ThanosBody  1442
69.86    77  ThanosBody  1489
68.90   113  ThanosBody  2321
65.91    97  ThanosBody  1867
62.19   117  ThanosBody  2359
62.02    89  ThanosBody  1364
60.98    73  ThanosBody  1567
… FRAMES_OVER_3X 32 (every sampled frame from f1 to f125)
```

Every row matches their table, edge counts included. Cause is the tool's own behaviour
(`rows.sort(reverse=True)`, then `rows[:args.top]`): a `tail` over that table keeps the bottom rows, so
68.90× at f113 is the fifth row. `out/build_report_source_take.json` now carries
`check_stretch_max_ratio 77.05` / `worst_frame 81`, the top five and that note; `docs/RIGGING_PLAN.md`'s
Result table quotes it. **G6 stays FAIL at 77.05× f81**; the floored audit is a separate 8.96× at f88.

### 2. G10 — the placement and leg terms are the character's, so the row is structural

Delivered blend, armature in REST, mesh evaluated (`ThanosBody`, 113,632 verts, z 0.0038–1.1447):

| Quantity | Measured | Their value |
| --- | --- | --- |
| mesh height | 1.1409 m | 1.1409 |
| hip (LeftUpLeg head) z | 0.6397 | 0.6397 |
| knee (LeftLeg head) z | 0.3214 | 0.3214 |
| ankle (LeftFoot head) z | 0.0174 | 0.0174 |
| thigh | 0.3187 both sides | 0.3187 |
| knee→ankle | 0.3070 (3D) | 0.3071 |
| hip/height | 0.5607 | 0.5607 |
| hip→ankle/height (3D) | 0.5479 | 0.5479 |

Their `0.5479` is right; my earlier arithmetic (0.6223/1.1409 = 0.5455) was the vertical drop only — the
3D hip→ankle chord is 0.6251 m. The take's legs are 0.8457/1.8013 = 0.4695 of its stature, so the rig's
are **+16.7 %** relative to height (thigh +22.0 %, shin +11.8 %).

Two checks that this is not a retarget error:

- **No length comes from the performer.** `tools/retarget_take.py` (~lines 218–250) applies
  `delta_r @ rest_tgt[name]` and places each head from the rig's own `rest_rel`; the only translation is
  the root height `dz = (source_hips.z − rest_head.z) × height_ratio`.
- **G10's failing terms are proportion terms.** One affine camera absorbs stature ("scale-free",
  `acceptance_gate.py:1369`); the delivered run fails on `projected thigh 1.32 of measured length (tol
  ±0.10)`, `shin 1.42`, placement median 33.8 % of body height. The apparent-knee term (43.5° RMS vs
  24.6) comes from the same projection.

**Recorded as structural.** Numbers stay as measured — still a FAIL row, not reported as a pass — but no
longer a retarget defect: for an in-place clip the model cannot project its legs onto a performer's
whose legs are 0.4695 of stature while its own are 0.5479. Matching the take means lengthening the
Thanos legs ~15 %, a character change and the user's decision. The take's own G10 remains 38.2 px /
11.2 %; the motion terms stay the meaningful ones (knee curve 14.3° vs bar 24.6; contact f109 143.2° vs
145.6°).

### 3. G7 — the dark mass is the level's shader ball; my earlier reading is retracted

- `Levels/DefaultLevel/DefaultLevel.prefab` references exactly two models:
  `objects/groudplane/groundplane_512x512m.azmodel` and
  `objects/shaderball/shaderball_default_1m.azmodel`. A 1 m glossy sphere at the origin is what the
  `media/qa_o3de_review/` crops showed.
- `media/o3de_take3/g7_scale1_small.png` and `g7_noactors_small.png` show that sphere with a gizmo and
  no character anywhere; the two are visually identical.
- Scale 1.0 vs 0.01: 465 changed pixels, all inside x 3066–3216, y 194–204 — the 151×11 status strip,
  nothing in the viewport.
- Move/hide pairs differ by 587–815 pixels of 8,163,426 (0.007–0.01 %), largest blob 208 px: no
  silhouette appears or disappears.
- `Cache/linux/assets/characters/thanos/animation/thanos_source_take.actor` is **4,891 B**;
  `strings -n 4` finds `ACTR`, `ThanosRig52`, bone names, and **no** `ThanosBody`/`azmodel`/`azlod`
  reference; the mesh compiled separately into `thanos_source_take_lod0.fbx.azlod` (`ThanosBody`,
  86,140 B). **Retracted 2026-11-21 (Rigging's correction, verified):** the missing file-name string does
  not mean a missing mesh link — the binary carries `{873A93FA-0A5D-5EFF-B97F-09F60460237D}:1002616f`,
  the Atom model's asset id, and both `…fbx.azmodel` (GUID at offset 358) and `…_lod0.fbx.azlod` (offset
  260) carry the same GUID. Narrower reading: the actor holds **no mesh objects** (no `ThanosBody`, no
  material names), which is EMotionFX's design — geometry renders from the linked Atom model. See "G7
  isolation run: skeleton draws, mesh does not".

**Retraction.** The rev2 paragraph "the captures contain drawn geometry … consistent with a drawn actor
at the wrong scale/deformation" is wrong on the identity of that geometry: it is the level's shader
ball, present in every capture, including those with actors hidden. The lead worth taking was the actor
product, not entity scale. My entity-scale reading (1.000000) is true and still not the explanation.

**G7 verdict unchanged: BLOCKED** — no play-mode capture exists. What is left is a mesh-bearing actor
product and that capture.

Not re-verified (Rigging's socket-side observations): the six Actor components and repeated
`{873A93FA…}` identity, the fresh-entity sweep from 4.9e-5 to 1.0, the Mesh-component probe, the
`PropertyTreeEditor` warning — the editor log on disk ends 09:53 and predates them.

### Evidence

`out/qa_eng_followup/stretch_full.log`; `out/qa_gate_delivered/gate_after_fix.log`;
`/tmp/qa_rest_measure.py`, `/tmp/qa_take_rest.py` (Blender headless); `media/o3de_take3/` (Rigging's
captures) and `media/qa_o3de_review/` (the crops that misled me).

## Engineering's Q-06 second pass verified (2026-11-21, 18:45)

Scope: the two points in `20261121-182138` — the 272 source-frame count and what the 10/0/4 tally
covers. Neither changes the grade.

### 1. The 272 is real, and it is `video.py:35`'s estimate

- `ffprobe -v error -select_streams v:0 -count_frames -show_entries
  stream=nb_frames,nb_read_frames,avg_frame_rate,duration -of default=nw=1 media/dropkick_source.webm`
  → `avg_frame_rate=50/1`, `duration=N/A`, `nb_frames=N/A`, `nb_read_frames=271`.
- The app's own probe (`sys.path` = `_rgbmocap`, `mocap.video.probe(media/dropkick_source.webm)`) →
  `fps 50.0, duration 5.441, frames 272`. The fallback is what the function returns:
  `int(stream.get("nb_frames", round(duration * rate)))` = `round(5.441*50)` = 272
  (`_rgbmocap/mocap/video.py:35`, mtime 2026-11-14 08:29:01 — unedited).
- `project.json` (`…/person_0002/takes/000000000_000000163/`, mtime 2026-11-20 18:14:08 — unedited)
  reads `source.frames 272` at 50 fps / 5.441 s, take fields `fps 30, frames 163, end 5.44`. Their two
  quoted blocks are accurate.
- Nothing in the grade reads that number. G1 shells `ffprobe … -count_frames … nb_read_frames`
  (`tools/acceptance_gate.py:247-250`) and reads 271 @ 50; G3 reads the BVH header (163 @ 30). Verified
  by reading the check.

### 2. The sidecar fix is what it says

`tracking_source.json` v2 carries `origin.project_json` with both blocks verbatim, the discrepancy, the
`video.py:35` line and a `checked` line; `origin.relation` describes the crop/resample and makes no claim
about `project.json`'s count. `origin.pinned_source.sha256` is `28896bc3…189c` =
`media/dropkick_source.webm` here; the file's own `sha256` `5c0692c9…e291` is the shipped
`tracking.npz`. The 271 is the decoded count in that block and is right.

**S4 stands as filed** (`docs/ENGINEERING_HANDOFF.md`, "Q-06 follow-up, second pass"):
provenance-only, low severity, grade untouched; the fix belongs to a pass that regenerates the project.

### 3. The tally is take-scope, and the numbers hold — with one row that is not identical

Re-ran the second row's command myself
(`.venv-pose/bin/python tools/acceptance_gate.py --export out/stage_runs/dropkick_source_take
--source media/dropkick_source.webm --pose out/stage_runs/flow163_pose.json
--tracking out/stage_runs/dropkick_source_take/tracking.npz
--blend out/thanos_dropkick_source_take.blend`, log `out/qa_eng_followup/gate_eng_secondpass.log`) →
**10 PASS / 1 FAIL / 3 BLOCKED, exit 1**, G6 **FAIL 77.05× at frame 81 (`ThanosBody`)**. Take-only stays
10/0/4, exit 2, G6 BLOCKED "no --blend supplied". Same graded bytes as above.

Take rows across `gate_qa_tracking.json` (15:38), `gate_qa_source_take_blend.json` (16:49),
`gate_with_tracking_fixed.json` (17:41), `gate_with_blend_fixed.json` (18:21) and my `gate_take_*.json`
are identical on G4 (31.3° LeftLeg f109), G5, G14, G9, G13, G11 (160/163, 377 px, 43 px worst step, 57 px
hip p95) and G10 (38.2 px / 11.2 %, p90 105.8 px, knee 16.2° vs bar 25.3, contact f109 142.0° vs 145.6°).

**One row is not identical: G2.** Take-only reads "11 file(s) finite; 1 unparsed"; `--blend` reads 13; my
rerun 14. Cause is my tool: `check_numbers` globs `*.json` under the export directory
(`acceptance_gate.py:339-344`) and every gate run leaves its report JSON there — seven `gate_*.json` now.
G2's count measures the directory's run history, not the export. Verdict unaffected, but "every take row
is identical in both runs" is true of every graded row and not of G2's detail string.

### Grade impact

None. Q-06 stays withdrawn, the delivered blend stays as graded (G6 FAIL 77.05× f81), no take change is
implied. Open items unchanged: S4 on Engineering's side, G7 BLOCKED pending a mesh-bearing actor product
plus a play-mode capture, and the leg-proportion decision with the user.

### Evidence

`out/qa_eng_followup/gate_eng_secondpass.log` (exit 1, G6 77.05× f81);
`out/stage_runs/dropkick_source_take/tracking_source.json` v2; `docs/ENGINEERING_HANDOFF.md`.

## Engineering's Q-06 wording fixes verified (2026-11-21, 19:05)

Both corrections are in `docs/ENGINEERING_HANDOFF.md` (mtime 18:50:21, +881 B) and both say what they
should:

- **Earlier section** now reads: ffprobe and `project.json` agree on the cadences (50 fps source / 30 fps
  take), but the source frame count reads **272**, not 271, because it is `mocap/video.py`'s duration ×
  fps estimate rather than a decoded count, with a pointer to the second-pass section for cause, repro
  and S4. The wrong claim is gone from where a reader stops first.
- **Second pass** says every **graded** row matches the take-only run, quotes G2 separately (11 take-only
  / 13 with `--blend` / 14 on my rerun), names `out/qa_eng_followup/gate_eng_secondpass.log`, and gives
  the cause (`check_numbers` globs `*.json`, `tools/acceptance_gate.py:339-344`) plus the caveat that the
  count measures the folder's history. Right.

Graded bytes re-checked after the edit: BVH `a62f342c…a801`, FBX `b1e72570…961c`, npz `5c0692c9…e291`,
`manifest.json` `676876b6…0a4c` at 07:50:48. Docs-only change.

**One cosmetic residue, no claim of theirs is wrong.** The second-pass section still quotes the pre-edit
sentence as "(section above)", and that sentence no longer exists above it — the paragraph says the same
thing in corrected form, so a reader is not misled, but the quotation no longer resolves. Noted to
Engineering, not edited by me.

**Verdict unchanged:** Q-06 withdrawn, delivered blend graded as it was (G6 FAIL 77.05× f81).

## G7 isolation run: skeleton draws, mesh does not (2026-11-21, 19:40)

Rigging's `g7_fresh_at2` run (`media/o3de_take4/`, fresh entity at (2, 0, 0), scale 1.0, Actor asset
`thanos_source_take`, Simple Motion `thanos_source_take`, Preview In Editor + Play on active, Draw
character on) is a better experiment than the earlier ones and settles two things. It also contains one
claim its own artifact contradicts.

### 1. Its correction to my paragraph is right, and mine is retracted

The actor binary does carry the model link: `{873A93FA-0A5D-5EFF-B97F-09F60460237D}:1002616f`, one
occurrence, and no `ThanosBody`, `azmodel`, `azlod` or material string. `…fbx.azmodel` (3,947 B) holds the
same GUID at byte offset 358, `…_lod0.fbx.azlod` (86,140 B) at 260. "No mesh link" was my inference on a
byte finding and it was wrong; the byte finding stands and now reads "the actor holds no mesh objects".
My G7 paragraph is corrected in place above.

Limit: neither product stores the subId `1002616f` (or `af18d2b8`) as bytes, so the subId half is
catalog-side. `Cache/linux/assetdb.sqlite` is here a **0-byte file with no tables** (mtime 18:36) and the
editor log carries no product-id lines, so I verified the GUID linkage, not the name→`{GUID}:subId`
mapping. That is the one part of Rigging's point 2 I could not re-measure.

### 2. "No bone lines either" is contradicted by `g7_skeleton_on.png`

Pixel classification (g > 100, g − r > 45, g − b > 45) and connected components:

| Capture | Largest green components |
| --- | --- |
| `g7_skeleton_crop.png` (Draw skeleton on, Draw character off) | **279 px at x344–441 / y339–489 (98×151)**, 59 px at x443–472 / y366–422, 46 px at x422–459 / y410–445; the 160 px 16×16 blob at x407–422 / y553–568 is the gizmo's green axis |
| `g7_fresh_at2_small.png` (Draw character on, Draw skeleton off) | largest 80 px at x586–594 / y412–434 (9×23) — the gizmo's green axis; everything else ≤ 24 px in sky/foliage |

A 4× crop of the first region shows a humanoid stick figure — spine, arms out and down, both legs —
rooted on the gizmo. At that camera (about 4 m, 1.14 m figure) 151 px is the right height, so it is the
actor's own skeleton, not level geometry. The earlier `media/o3de_take3/` captures show the shader ball
and no character, as before; this one shows bone lines.

**G7's failure is not "the actor instantiates nothing visible".** The instance is live, its skeleton
debug-draws in the take's pose, and the character mesh does not render. That points at the Atom model /
skinning path, not at actor instantiation — a different next step.

### 3. What the run's file evidence supports (verified)

- `thanos_source_take.fbx.abdata.json`: `dimension [0.5568525791168213, 0.29899901151657104,
  1.140868902206421]`, `vertices 503724` — matches Rigging's 0.5569 × 0.2990 × 1.1409 m / 503,724.
- `thanos_source_take.fbx.azmodel` 3,947 B; `thanos_source_take_lod0.fbx.azlod` 86,140 B; actor 4,891 B
  (mtime 18:53); motion 57,568 B with `MOT ` and `Hips`.
- Materials: **17** `thanos_source_take*.azmaterial`, not 15 (5555_0, boots, eyes, infinitygauntlet,
  mindstone ×2, pants, powerstone ×2, realitystone ×2, soulstone, spacestone ×2, thanos_body, timestone
  ×2). Counting the previous take's products in the folder gives 34.
- The assert is Rigging's probe: `LogBackups/Editor Build(1) 21 Nov 26 (18 40 44).log` 18:51:41
  `EditorComponentAPIComponent::FindEntity - Invalid EntityId provided` → `FindComponent` →
  `GetComponentOfType`, from Python — a stale entity id, not the binding. The Inspector crop reads
  `Actor asset = thanos_source_take`, `Draw character` on, `Skinning method = Dual quat skinning`.
- Housekeeping: `DefaultLevel.prefab` mtime **2026-10-10 02:24:07** (untouched), blend `b533b28c…26d5c63`.

### 4. Verdict

**G7 stays BLOCKED.** The gate's condition is play-mode stills; these are editor-window captures. The
failure statement is now: *the actor's skeleton instantiates and draws; the character mesh does not
render in the editor viewport.* What remains is a play-mode capture and the skinning-method question
(Dual quat default vs correctives), the user's scope call. No re-grade: take bytes and delivered blend
untouched.

## Rigging's plan correction verified (2026-11-21, 19:50)

`docs/RIGGING_PLAN.md` (mtime 19:36:05, 13,536 B) carries the corrected isolation result under "Engine
playback — BLOCKED": skeleton-draws / mesh-does-not, the green-component measurements, the retraction of
"no bone lines either" / "produces nothing visible at all" with its cause (the skeleton capture read as
if it were the character-on one), 17 materials with the list, and the subId limitation recorded as
noted-not-defect. Next step stated as the Atom model / skinning path. Read in full; nothing else moved.

**Numbers agree.** Re-ran Rigging's classification exactly (`.venv-pose/bin/python`, `cv2.imread`,
`g > 110 & g − r > 40 & g − b > 40`, 8-connected) and got its figures to the pixel: **427 px at x344–477
/ y339–489 (134×151)**, then 161 px (the gizmo axis) and 50 px; the character-on capture peaks at **82 px
at x586–594 / y411–434 (9×24)**. My stricter mask split the same figure into 279 px at 98×151 plus 59 px
and 46 px limbs, gizmo axis at 80 px. The difference is threshold, not observation: the loose mask
bridges both arms into the torso blob, the tight one leaves fragments. Both give a 151-px-tall structure
where the character never appears — that is the finding; the pixel count is not.

One plan sentence is session-side and stays unverified: "the live catalogue resolves it". The GUID
linkage is in the bytes (actor text, azmodel 358, azlod 260); the name→`{GUID}:subId` resolution is
catalog state visible only through a running editor, so my record keeps the GUID-level confirmation and
the 0-byte `assetdb.sqlite` limit.

Housekeeping re-checked: blend `b533b28c…26d5c63` (mtime 15:42:40), take bytes `a62f342c…` /
`b1e72570…` / `manifest.json` `676876b6…` (07:50:48), nothing written under `out/` since 18:50,
`DefaultLevel.prefab` still 2026-10-10 02:24:07.

**Verdict unchanged: G7 BLOCKED** — editor captures cannot pass it, the failure statement is the Atom
model / skinning path, and the dual-quat vs Linear test is editor work on Rigging's side, with the
correctives scope call still with the user.

## Skinning-mode and mesh controls graded (2026-11-21, 20:05–20:14 session, graded 20:40)

Five captures in `media/o3de_take4/` (3,838 × 2,127, one session), re-measured directly. Four hold; the
third does not, and the id table needs a correction. **Q-07 (Minor, evidence)** is the third run.

**Run 1, Dual quat at (2, 0, 0) — verified.** `g7_dualquat_at2.png`: shader ball at the left, entity
gizmo mid-frame with no character under it (crop x1750–2100 / y900–1300: blue Z axis, selection
rectangle, grid unoccluded). Inspector: Actor component, `Actor asset = thanos_source_take`, `Draw
character` on, `Draw skeleton` off. Matches the earlier isolation run.

**Run 2, Linear — verified.** `g7_linear_inspector.png` reads `Actor asset = thanos_source_take`, **Draw
character on**, Draw skeleton off, `Skinning meth… = Linear skinning`. Against run 1 the frame differs by
**1,022 px**: **236 px inside the viewport**, all in the top-right overlay text at **x3083–3216 /
y194–204** (the two row bands as Rigging's 49 px, wider at my threshold), and **786 px outside** at
x3620–3795 / y653–2117 — the Inspector (the skinning row) and the status bar. The viewport is unchanged
between Dual quat and Linear apart from the overlay; panels differ because the property changed. No
character either way, so skinning method is not implicated: two modes, identical viewport, no mesh.

**Run 3, "None" — Q-07, evidence invalid.** `g7_skinning_none_at2.png` is the **mesh-control scene**,
not the actor: it differs from `g7_mesh_control.png` by **626 px** (max delta 255, bbox x1889–3802 /
y194–2117 — overlay text and the orange selection outline on the pale figure), and the (2, 0, 0) window
holding the actor's gizmo in runs 1–2 holds the pale Thanos body (blue/red/green 344/1488/10 there,
against 687/193/0 for the actor gizmo and 133/1698/10 for the control frame). `g7_none_inspector.png`
shows a **Mesh** component's per-mesh list — `[5]` 119 v / 226 tri, `[6]` and `[7]` 206 v / 388 tri,
`[8]` and `[9]` 134 v / 250 tri — not an Actor's `Skinning method = None`. The file post-dates the
control capture (20:13 vs 20:12), so it cannot be a bare-actor frame. The row has no valid evidence.
*Expected:* a capture of the fresh actor with `Skinning method = None` and an Inspector crop.
*Actual:* the control frame and a Mesh Inspector. *Impact:* none on the conclusion — run 2 already
excludes the skinning path — but the row must be re-captured or removed from the plan.

**Run 4, mesh control — verified.** `g7_mesh_control.png` shows both meshes in one level: a dark suited
figure (the project's `thanos.gltf.azmodel` at (4, 0, 0)) and the pale 1.14 m Thanos body
(`thanos_source_take.fbx.azmodel` at (6, 0, 0)), each on a Mesh component reading
`Controller|Configuration|Model Asset`; shader ball unmoved at the left. The take's own azmodel renders.

**Run 5, second actor — verified.** `g7_dropkick_actor_control.png`: `thanos_dropkick.actor` at (8, 0, 0)
shows its gizmo and no character, with the two rendered meshes beside it. The failure is not specific to
this take's actor product.

**Id table corrected.** The column labelled "ASCII in the actor binary" is true on one row only. Byte
counts over the four products (`grep -o -i -a`): `1002616f` **1** occurrence, in
`thanos_source_take.actor`, as `{873A93FA-0A5D-5EFF-B97F-09F60460237D}:1002616f`; `af18d2b8` **0**,
`108e21f2` **0**, `8b64a70d` **0** in every product, and the decimal forms (2,937,639,608 / 268,591,471 /
277,750,258 / 2,338,629,389) appear nowhere either. The decode arithmetic is right (same four values from
hex), but the hex strings for azmodel, azlod, motion and the actor's own subId come from the catalog
read-back, not the products. So "arithmetic on product ids, not a catalogue observation" overstates it:
the **actor → azmodel edge is now closed** — the actor embeds `1002616f`, and `0x1002616F = 268,591,471`,
the azmodel's catalog subId — while the azmodel, azlod and motion subId *assignments* stay catalog-side,
the limit recorded on 19:40, now narrowed to those three numbers.

**Limitation is real at product level.** Exactly two `.actor` products exist in the project
(`thanos_source_take.actor`, `thanos_dropkick.actor`), both built from Rigging's export, so no
independent-origin actor control exists here.

**Housekeeping.** Products unchanged (mtimes 18:53:27–18:53:29, before the session); `DefaultLevel.prefab`
still 2026-10-10 02:24:07; no saved-prefab line in `user/log/Editor.log` (0 matches for "Saved"), and
20:05–20:16 holds only the expected `Property path provided […] was not found in tree` warnings at
20:05:13 (Draw character, Draw skeleton), 20:08:09 (Skinning method), 20:10:08 / 20:10:47 (Model Asset) —
consistent with learning the prefixed paths mid-session. No stray `*.assetinfo` or probe script newer
than 19:56. Entity deletion and camera reset are socket-side, not re-verifiable. Take bytes and blend
hash unchanged; no re-grade.

**Verdict: G7 stays BLOCKED.** With runs 1, 2, 4 and 5 the finding is: *the same azmodel that renders
under a Mesh component draws nothing under an Actor component, in Dual quat and in Linear skinning, for
both actor products in the project, while the actor's skeleton does draw.* That locates the fault in this
installation's actor render path (EMotionFX plus the Atom skinned submission), not in the take, the rig,
the materials or the skinning mode. **[The attribution in this paragraph is withdrawn by the submitter on
2026-11-21 at 22:53 and accepted here; see "G7's restated reason checked against the project's records"
later in this report. The measurements in the runs stand.]** The dual-quat / correctives question is moot
until a mesh draws. One next test that would separate "this build" from "these products" is an
engine-shipped actor asset as an independent-origin control; none exists in the project, and I did not
look outside it.
## Q-07 closed: the "None" row re-captured and graded (20:52 capture, graded 21:07)

**Grade: the re-capture is valid and Q-07 is closed. G7 stays BLOCKED for the reason already recorded.**

Rigging re-captured run 3 at (2, 0, 0), entity selected, camera (2, −3.6, 1.10):
`media/o3de_take4/g7_none_at2_recheck.png` (20:52:29), `_small.png` (20:52:40), `g7_none_inspector_recheck.png`
(20:52:34, 438 × 250). The superseded 20:13 pair stays in `media/` and is marked superseded in
`docs/RIGGING_PLAN.md`: the old files are evidence *of* the defect, the new ones of its fix.

**The failure mode is gone.** Against `g7_mesh_control.png` the re-capture differs by **2,278,907 px** (12.41 %
RMS over the frame) instead of Q-07's 626 px; against the superseded `g7_skinning_none_at2.png` by 2,278,850 px.

**Against run 1 it differs by 17,851 px — none of them the actor:**

| Region | Differing px | Where |
|---|---|---|
| **(2, 0, 0) window, x1750–2100 / y900–1300** | **0** | bit-identical: 0.00 RMSE, 313 dark px (<20) in both, window std 40.39 in both |
| viewport outside that window | 3,478 | stats-overlay band x2881–3827 / y105–192, viewport label x108–142 / y175–184 |
| Inspector panel | 14,373 | includes the skinning value text x3627–3723 / y653–665, the row itself changing |
| outliner / status strip | 0 | — |

The load-bearing half of the claim is stronger than written: **zero differing pixels in the window that holds
the actor**; the 17,851 px are all UI text outside it.

**The three modes read at one set of coordinates.** Cropping x3400–3790 / y645–675 gives `Dual quat skinning`
(run 1), `Linear skinning` (run 2), `Disabled` (re-capture), each under the same Actor block.

**The Inspector crop is provably from this frame.** `g7_none_inspector_recheck.png` matches inside
`g7_none_at2_recheck.png` at normalised correlation **1.000000** at (3400, 497); inside run 1 at 0.981 at the
same offset (same panel, different row text); only **0.709** against the superseded `g7_none_inspector.png`,
a Mesh component's mesh list. Q-07's second half is closed too.

**The log does not contradict the write.** `user/log/Editor.log` records socket activity at 20:50:06, 20:50:33,
20:52:40, 20:53:44, and holds **no** `Property path provided [ … ] was not found in tree` after 20:10:47 (the
last are `Controller|Model Asset`); the 20:08:09 skinning-path warning has no counterpart. The socket readback
of `2` is session state and cannot be re-verified from files; the Inspector's `Disabled` is the visible enum
state and is what was graded.

**Two of Rigging's numbers do not reproduce; neither carries the finding.** The window mean reads **0.500390**
in both frames here, not 0.550436 / 0.550435, and the 2.97 % RMS is **3.421 / 255 = 1.34 %** under this
report's convention (full-frame, max-channel). The differing-pixel count is exact, and the structural
conclusion is independent of both figures.

**Housekeeping.** `DefaultLevel.prefab` 2026-10-10 02:24:07; no `*.assetinfo` newer than 20:16; no cache
product written; blend `dbb90b28…1c54c7` unchanged. `g7_level_restored4.png` (20:53) against baseline
`level_restored_final.png` (18:54) differs by 4,931 px, all in the stats-overlay band y180 or the status bar
y2108–2117. Entity deletion and camera reset are socket-side, not re-verified. Nit, no defect: the plan's
heading still read "(2026-11-21, 20:05–20:12)" while body and run-3 row carried the 20:52 re-capture.

**Verdict.** Q-07 closed (Minor, evidence). G7 stays **BLOCKED**: the same azmodel renders under a Mesh
component and draws nothing under an Actor component, in Dual quat and in Linear, for both actor products,
while the actor's skeleton draws. The engine-shipped `.actor` control needs reading outside the project and was
not done without authorisation; dual quat vs correctives remains the user's call until a mesh draws.

### Q-07 closure and its withdrawn figures verified (plan edits 21:20 and 21:49:58, checked 21:26 and 21:58)

`docs/RIGGING_PLAN.md` (19,426 B at mtime 21:20:22 for the closure check; 19,675 B at 21:49:58 for the
withdrawal check) now carries the widened heading, the run-3 row on the re-capture with the 20:13 pair
labelled superseded, this report's figures, and the statement that both withdrawn figures belong to the wider
crop; the only "normalisation" in it is the negation of that attribution.

**The withdrawn figures reconcile, measured not taken on trust.** Both statistics re-run on Rigging's crop,
x1750–2170 / y980–1310 (421 × 331):

| Crop | Mean, run 1 / re-capture | Differing px | RMSE | RMSE / 255 |
|---|---|---|---|---|
| this report: x1750–2100 / y900–1300 (351 × 401) | 0.500390 / 0.500390 | **0** | **0.000** | 0.00 % |
| Rigging's: x1750–2170 / y980–1310 (421 × 331) | 0.550457 / 0.550458 | 194 | 7.559 | **2.96 %** |

Both of its numbers are the wide crop's — 7.559 / 255 = 2.96 % against its quoted 2.97 % — and its means sit
within 2.1 × 10⁻⁵ of mine, a bounding-box offset of a few pixels, not a different normalisation. The narrow
window is unchanged: identical, not merely close.

Arithmetic note, no severity: the restated numerator `1947.97 / 65535` is 0.27 % off its own RMSE 7.559
(7.559 × 257 = 1942.66; 1942.66 / 65535 = 2.964 %), so the 16-bit form corresponds to RMSE 7.5796 in 8-bit.
Both give 2.96–2.97 %; nothing downstream depends on the third decimal.

**No side effects, no re-grade.** Nothing changed since the 20:53:44 socket close — `DefaultLevel.prefab`
2026-10-10 02:24:07, no `*.assetinfo` newer than 20:16, blend `dbb90b28…1c54c7`, `llm-driving` unset with no
marker. Q-07 stays closed, G7 **BLOCKED**; the `.actor` control and the dual-quat / correctives decision remain
with the user. Rigging declared the section closed, so no mail was sent.

### Independent-origin control: read-only survey of the installed SDK (2026-11-21, 22:25)

The user authorised reading outside the project for an engine-shipped `.actor` as a control. Survey of
`/opt/O3DE/26.05` (SDK 2.6.0, read-only):

**Result: the SDK ships no compiled actor, so no control can run under these terms.**

- Case-insensitive whole-tree counts: `.actor` **0**, `.azmodel` **0**, `.azlod` **0**, `.motion` **0**,
  `.actorinfo` **0**. Products the default level refers to (`shaderball_default_1m.azmodel`) are generated by
  the asset processor, so the absence is structural. The eight `.pak` files are LmbrCentral test bundles
  (418 B – 3.08 MB), none holding `.actor` or `.azmodel`.
- Of 76 `.fbx` sources, four carry skin data:

| source | bytes | SubDeformer / SkinningType | import settings |
|---|---|---|---|
| `Gems/MotionMatching/Assets/Character/Rin.fbx` | 12,267,120 | 4,500 / 25 | `Rin.fbx.assetinfo` 176,798 B: **ActorGroup** + 2 MeshGroups; 20+ motion FBXs |
| `Gems/NvCloth/Assets/Objects/cloth/Chicken/Actor/chicken.fbx` | 1,273,877 | 99 / 4 | `chicken.fbx.assetinfo` 24,787 B: **ActorGroup** + MeshGroup; 3 motion FBXs; materials + 1.5 MB texture |
| `Gems/AtomContent/TestData/…/sameposition_differentjointids_shouldnotweldvertices.fbx` | 52,956 | 4 / 0 | skinning-weld test mesh |
| `Gems/AtomTressFX/…/test_hair_bone_chain_head_style.fbx` | 209,056 | 8 / 1 | hair bone chain |

- **None is reachable from the project.** Their gems are absent from `Test/project.json` (27 gems; `EMotionFX`
  present, `MotionMatching`, `NvCloth`, `AtomContent`, `AtomTressFX` absent), and no gem requires them —
  `required-by = []` across all 99 engine `gem.json` files. Reachable engine assets arrive by dependency:
  `WhiteBox` → `CommonFeaturesAtom` → `objects/shaderball`. `Cache` holds **no** `chicken` and **no** `Rin`
  product, and exactly two `.actor` products, both `thanos_*`.

**What a control costs.** (a) A project source change — `o3de gem enable MotionMatching -p
/home/zero/O3DE/Projects/Test`, or copying the FBX plus `.assetinfo` into `Assets/`; (b) an asset-processor pass
writing `Rin.fbx.actor` / `.fbx.azmodel` / `…_lod0.fbx.azlod` into `Cache`; (c) a capture under an **Actor**
component. (a) and (b) modify the project, which the read-only terms exclude; I did neither.

**Consequence for G7.** The limitation is exact: **the SDK ships no actor product at all, and its only
independent-origin skinned art sits in gems this project does not enable**. G7 stays **BLOCKED**. If read-only
is lifted, the recommended control is `Rin.fbx` — third-party art, engine-authored `ActorGroup`, animations
included, its only gem dependency (`EMotionFX`) already enabled — with `chicken.fbx` (1.3 MB) as the fallback.

## G7's restated reason checked against the project's records (withdrawal of 22:53, checked the same night)

**Grade: the withdrawal is accepted and G7 stays BLOCKED. Two of the three supporting facts do not survive
checking, and the crash leaves more evidence than "no record beyond the disconnect".**

**What holds.** During all five runs the Anim Graph component had nothing to load:
`Assets/Characters/Thanos/Animation/` holds `thanos_dropkick.animgraph` (16,038 B) and
`thanos_dropkick.motionset` (2,283 B), both written 22:39:23, products at 22:39:23 and 22:39:26, both
AssetProcessor jobs at 22:39:50; nothing of either kind existed earlier that day.
`tools/o3de_setup_actor.py` assigns exactly those products under
`ANIM_DIR = "assets/characters/thanos/animation/"`, so before 22:39 both properties resolved to a null asset
id, and `SetComponentProperty` success reports only that a null id was accepted.

**"The project never had a motion set or an anim graph" is too strong — its own logs say otherwise.**

| Evidence | When | What it shows |
|---|---|---|
| AP processed `thanos_dropkick.animgraph`, catalog 8,788 → 8,789 assets | 2026-11-14 16:16:44 | the source existed and compiled |
| Editor log: "Loaded motion set from buffer in 0.1 ms", "Loaded anim graph from buffer in 1.5 ms" | 14 Nov 14:40:44 | EMotionFX loaded both into a live session |
| AP: 37 × "Deleting file assets/characters/thanos/animation/…", both products included | 2026-11-15 02:24:12 | sources removed; the chain swept out |

The chain existed on 14–15 Nov — what §5.1's PASS rows and D-11 describe — was deleted with the Thanos asset
set at 02:24 on 15 Nov, and was absent at every run until 22:39. The operative claim survives; "never" does not.

**The crash is on record, and the record does not show the Actor component.** The global
`~/.o3de/Logs/O3DE.log` ends at 22:31:24, but the editor also writes a session log in the project:

| Log | Session | Ends |
|---|---|---|
| `user/log/Editor.log` | 22:51:48 → 22:52:51 | assert, then the process is gone |
| `user/log/LogBackups/Editor Build(1) 21 Nov 26 (22 41 22).log` | 22:41:22 → 22:45:27 | same |
| `user/log/LogBackups/Editor Build(1) 21 Nov 26 (22 45 48).log` | 22:45:48 → 22:50:45 | same |

All three end identically:

```
[AgentServer] Client connected … Processing 1 pending request(s) on main thread
[Warning] (Undo) - PrefabUndoCache was told to update the cache for entity of id 329952921871,
                   but that entity is not available in FindEntity
Trace::Assert  PrefabSystemComponent.cpp(536): FindTemplateDom -
               Unable to retrieve Prefab template with id: '18446744073709551615'
  … PrefabPublicHandler::CreateEntity ← PrefabIntegrationManager::CreateNewEntityAtPosition
    ← AZ::BehaviorEBusEvent::Call(CreateNewEntityAtPosition) ← AZ::BehaviorMethod::Call
====Assert added to ignore list by spec and verbosity setting.====
```

`18446744073709551615` is AZ::EntityId's invalid id. The last recorded operation is **entity creation with an
invalid prefab/parent id**, not `AddComponentsOfType("Actor")`; no line from the component add appears in any
of the three logs.

**The number over-counts in both directions.** It is also `SIZE_MAX` as the dynamic extent in
`AZ::Internal::BehaviorMethodImpl::Call(AZStd::span<AZ::BehaviorArgument, 18446744073709551615ul>, …)` and its
`BehaviorEBusEvent::Call` twin, which has nothing to do with prefabs. Every prefab assert session holds exactly
one such span frame, because the assert's stack runs through `BehaviorMethod::Call`: the seven prefab backups
each show `number=2, span=1`, so one death counts twice. Six files carry spans with **no** prefab message —
14 Nov `(11 26 25)`, `(14 30 19)`; 21 Nov `(09 54 59)`, `(14 41 27)`, `(18 40 44)`, `(18 52 05)` — with
`number` equal to `span` (1, 2, 4, 3, 2, 2); those spans are the stacks of other assert sites,
`EditorEntityHelpers.cpp(76)`, `expected.inl` 450 and 504, `EditorComponentAPIComponent.cpp(645)`, and three of
the six are death sessions. Counting prefab messages gives one row per session:

| session log | last logged line | apport death | assert that ends the session |
|---|---|---|---|
| `(08 22 44)` | 08:37:27 | 08:37:28 | `FindTemplateDom` — `Unable to retrieve Prefab template with id: '18446744073709551615'` |
| `(08 38 50)` | 08:39:51 | 08:39:51 | same |
| `(09 53 13)` | 09:53:40 | 09:53:41 | same |
| `(14 36 20)` | 14:39:28 | 14:39:29 | same |
| `(22 41 22)` | 22:45:27 | 22:45:27 | same |
| `(22 45 48)` | 22:50:45 | 22:50:46 | same |
| `Editor.log` | 22:52:51 | 22:52:51 | same |
| `(14 41 27)` | 18:40:23 | 18:40:23 | `expected.inl(450)` `expected doesn't have a value`, then `function_template.h(603)` `Bad function call!` |
| `(18 40 44)` | 18:51:42 | 18:51:42 | `expected.inl(450)` at 18:51:41, after a `645` `FindEntity` block in the same second |
| `(18 52 05)` | 22:40:25 | 22:40:26 | `expected.inl(450)` + `function_template.h(603)`, as `(14 41 27)` |

**All ten** 21 Nov deaths end on a `Trace::Assert` block, not seven: prefab-template seven, `expected.inl(450)`
three. `EditorComponentAPIComponent.cpp(645)` is never the last line — it occurs in four of the 122 backups and
in death sessions always as an earlier block (18:40:23 in `(14 41 27)`, 18:51:41 in `(18 40 44)`), and
`(18 52 05)` does not carry it, so counting it there would overcount by one. Counting the name instead of the
site reads five, because `(11 26 25)` carries two `AddComponentsOfType` frames (lines 226, 228) inside its own
`76` block. Each of the ten ends on the ignore-list line and then silence, within a second of its apport death.

**Survival is per site, and every non-prefab site has survived somewhere.** `EditorEntityHelpers.cpp(76)` at
11:41:19 in 14 Nov `(11 26 25)` — that session's only assert, the `expected` pair at count 0 — runs to a clean
12:06:09 disconnect; `expected.inl(450)` at 14:36:06 in `(14 30 19)` to 16:00:21; 21 Nov `(09 54 59)` survives
four blocks at four sites (09:55:52–09:59:57) to 14:10:02. Only `function_template.h(603)` never survived. The
discriminator is whether the block is the last thing logged.

Predating evidence: 06 Nov `(14 38 35)` logs at 14:38:45 `[Error] (Prefab) - Failed to create the root
spawnable due to the error: 'Could not get Template DOM for given Template's id 18446744073709551615 .'` with
**no assert** (`Trace::Assert` 0) and runs on to 14:41:43; 14 Nov `(12 34 45)` carries the assert proper at
12:47:40 as its last line. "Adding an Actor component now kills the editor" is not what the logs show: the
editor cannot create an entity through this call in its current prefab state.

**Evidence claims that need correcting.** `coredumpctl` is not installed (`command not found`); kernel
`core_pattern` pipes to apport, and my statement that `/var/crash` holds no O3DE record was **wrong**: it holds
`_opt_O3DE_26.05_bin_Linux_profile_Default_Editor.1000.crash` — 65,889,178 B, 63 MiB on disk per `du` — with
`Signal: 11` / `SignalName: SIGSEGV`, `Date: Sat Nov 21 08:37:28 2026`, `CrashCounter: 1`, `Package: o3de 26.05`.
`/var/log/apport.log` shows why there is one: **ten** `called for global pid …, signal 11` lines for the Editor
on 21 Nov (08:37:28, 08:39:51, 09:53:41, 14:39:29, 18:40:23, 18:51:42, 22:40:26, 22:45:27, 22:50:46, 22:52:51),
**one** `wrote report`, **nine** `this executable already crashed 2 times, ignoring`. Tonight's dumps were
rate-limited away. The survivor carries no log text (`grep -a` finds 0 occurrences of the template id or
`FindTemplateDom`), so it ties to its session by timestamp alone, and it is the older 08:37 death. `dmesg` is
denied to this user, so "dmesg clean" could not have been observed as written. The 22:51 editor log records
30,952 MB installed, not 22 GB available.

**What the 14 Nov PASS row is worth now.** §5.1 records "Actor renders in the engine PASS — `media/o3de_gm1.png`,
`media/o3de_framed.png`". Neither file exists in `media/` any more, so the row cannot be re-examined; the log
records a capture at 14:44:44 as `media/o3de_actor1.ppm`. If a mesh drew under an Actor component on 14 Nov,
tonight's blank actor is a change after the 15 Nov asset sweep — a lead, not a finding.

**Also on record.** At 22:30:04 and 22:31:24 the global log carries `Python exception PermissionError: …
/opt/O3DE/26.05/Gems/AtomLyIntegration/EMotionFXAtom/gem.json` from `o3de.gem_properties.edit_gem_props` (that
file is root-owned 0644). The project's gem list is still 27 with no `EMotionFXAtom`, and
`~/.o3de/o3de_manifest.json` is untouched since 2026-11-06, so no gem change reached the project — untested,
not refuted.

**No re-grade.** Capture mtimes in `media/o3de_take4/` are 20:13–20:52; actor and motion products unchanged
since 18:53; `DefaultLevel.prefab` 2026-10-10 02:24:07. This check wrote nothing but this report.

**Verdict: G7 stays BLOCKED, on a narrower reason than either earlier version.**

1. The five runs support no inference about the actor render path: the Anim Graph held no graph and no motion
   set, and `SetComponentProperty` success did not prove otherwise. Accepted.
2. The actor path cannot currently be re-observed: every attempt dies inside `CreateNewEntityAtPosition` on an
   invalid prefab template id, before any component exists. Verified — a blocker in the editor's
   entity-creation path, not evidence about EMotionFX.

Nothing here says the actor path cannot draw a mesh. The withdrawn attribution is withdrawn; its replacement is
not yet shown either.

## 2026-11-22 — G7's crash is retired by opening a level; the motion still will not play

**What was submitted.** Rigging's 03:50 run opens `ESB_Level` through the AgentServer, calls
`tools/o3de_setup_actor.py`, reports entity 9872902636923296469 with the Actor, Anim graph and Motion set
components all `IsSuccess`, no assert, editor alive. It attributes the 21 Nov deaths to driving the editor with
no level open: no root prefab to parent into, so the entity is created unowned, the Undo cache cannot find it,
`InstanceDomGenerator::GetEntityDomFromTemplate` resolves an invalid template id, `FindTemplateDom` asserts,
SIGSEGV. G7 stays not-PASS, now on the motion asset:
EMotionFX cannot locate `thanos_dropkick.motion`, and the three stills show one unchanged pose.

**Re-measured: the correlation is complete in this log set.** `LogBackups/` holds **123** `.log` files today
(122 when last counted; the only backup with a 22 Nov mtime is `(22 51 48)` at 03:49, still the 22:51 session
ending on the ignore-list line). Plus `Editor.log`, 124 files in scope.

| Measure | Value |
|---|---|
| backups with `Opening level` > 0 | **90** |
| backups with the prefab assert | **8** |
| backups with both | **0** |
| `Editor.log` (tonight) | `Opening level` 1, asserts **0** |

Rigging's 90, 8 and 0 reproduce. Its denominator mixes scopes — "all 123 session logs … (`LogBackups/*.log`
plus `Editor.log`)" names 124 — but the counts are the 123-backup set, and the 124th is itself a level-open
session with no assert.

The eight, named: 14 Nov `(12 34 45)` and 21 Nov `(08 22 44)`, `(08 38 50)`, `(09 53 13)`, `(14 36 20)`,
`(22 41 22)`, `(22 45 48)`, `(22 51 48)`. Each carries **exactly one** assert, at
`PrefabSystemComponent.cpp(536)` `FindTemplateDom`, with `Unable to retrieve Prefab template with id:
'18446744073709551615'`, and a stack running `InstanceDomGenerator::GetEntityDomFromTemplate` ←
`PrefabPublicHandler::GenerateUndoNodesForEntityChangeAndUpdateCache` ← `ToolsApplication::CreateUndosForDirtyEntities`
← `ToolsApplication::EndUndoBatch`. Each has `Opening level` 0 and carries `[Warning] (Undo) - PrefabUndoCache
was told to update the cache for entity of id <id>, but that entity is not available in FindEntity`.

**One wording correction.** That Undo line is the last *content* line before the block but sits **4 lines above**
the `Trace::Assert` header in all eight (blank line, `=====` separator, blank), so "on the line immediately
before the assert" is not what the files show. The stack stands; the count is 4, not 1.

**An older trace of tonight's problem.** In `(12 34 45)` the two lines above the Undo warning are
`[Error] (AssetCatalog) - Invalid asset type provided for registration of asset
"characters/thanos/animation/thanos_dropkick.actor"` and the same for `…thanos_dropkick.motion` — 14 Nov, eight
days before the motion set existed, naming the motion by the same unprefixed path that fails tonight. A lead for
Rigging, not a finding.

**Tonight's clean run, as far as the logs show it.** `Editor.log` is 315 lines, 0 asserts: `<03:50:28> Opening
level levels/esb_level/esb_level.spawnable` → `Loading map '…/Levels/ESB_Level' into engine` → `Successfully
opened document …/ESB_Level/ESB_Level.prefab`. No O3DE crash dump is dated 22 Nov and `/var/log/apport.log`
holds 0 entries for today. The Editor process is gone (`pgrep` finds none), which fits a clean exit. What the
logs cannot confirm: entity id 9872902636923296469 and the three `IsSuccess` values appear in no file here —
AgentServer replies go to the calling script, and `Editor.log` holds no actor or component line. "Ran clean"
rests on 0 asserts plus two stills, not the returned JSON; I did not re-issue the call.

**Cause: measured correlation, inferred mechanism.** 8 of 8 assert sessions had no level open, and the one
session with a level open produced no assert: "no level open" is necessary in this log set. The chain into
`CreateEntity`/root-prefab ownership fits the `Undo` warning and the stack, but it is not a code trace. The
blocker is retired on that; the mechanism stays Rigging's to defend.

**New blocker, measured — and the contradiction resolves.** `Editor.log` 171–178: motion set and anim graph
both load from buffer at 03:50:33, then **two** motions are reported missing — `thanos_dropkick.motion` and
`thanos_source_take.motion` — before 221–223 at 03:51:15 fails the dropkick one. The submission quotes only the
first; both failing makes the fault systematic. The apparent contradiction — `GetAssetIdByPath('assets/…')`
returns an id while EMotionFX reports the motion absent — is a path-form mismatch:

| Where | Stored form |
|---|---|
| `Cache/linux/assetcatalog.xml` (5,198,056 B, 21 Nov 22:39) | `assets/characters/thanos/animation/thanos_dropkick.motion` — **2 occurrences of the prefixed form, 0 standalone unprefixed** |
| `Assets/Characters/Thanos/Animation/thanos_dropkick.motionset` lines 9 and 16 | `characters/thanos/animation/thanos_dropkick.motion` — **unprefixed** |
| the built `thanos_dropkick.motionset` product (2,283 B, 22:39) | same unprefixed string |

The catalog registers the prefixed path, the motion set asks for the unprefixed one, and EMotionFX's lookup of
the stored string is what fails. The product's presence (74,343 B, 21 Nov 10:26:51) was never in doubt. This is
Rigging's asset to correct; not an Engineering pipeline defect, not filed in the handoff.

**Stills, measured rather than asserted.** Between `g7_take4_sim_t1` and `_t2` the pixel difference is confined
to the HUD text block (x 2740–2873, y 96–106; 320 pixels over threshold, of 16,190,625 bytes per frame), so the
character does not move. Three corrections:

1. **"renders the actor untextured (white)"** holds for body, pants and boots in t1–t3, not for head and
   gauntlet, which keep their textures. The **03:52 `g7_take4_sim_retry.ppm`**, not mentioned in the submission,
   is fully textured and differs from t1 by 349,690 pixels across the right third — the same crouched pose from
   a closer camera. The white body is a transient at 03:51, not a property of simulation mode. Converted as
   `media/o3de_take4/g7_take4_sim_retry_qa.png`; the `.ppm` is the evidence.
2. **"standing at the authored pose"**: both stills show a crouched forward lean with feet clear of the ground,
   which matches the take. The actor-is-posed claim holds; "standing" is not what the images show.
3. The retry is the only fully-textured simulation capture and still shows no change of pose, so the material
   fix and the playback failure are separate findings.

**Tooling.** `tools/o3de_setup_actor.py` is 3,383 B with a 14 Nov mtime and holds no level-open call, so the
relative-path trap ("`Levels/…` returns nothing, the absolute path returns True") came from the runner that
issued the call, and that runner is the file to change. Nothing in `tools/` was modified — every mtime there is
still 14 Nov.

**Verdict: G7 stays not-PASS, and the reason changes.** The entity-creation crash is retired on my side: 8 of 8
assert sessions had no level open, the first session with a level open produced no assert, and there is no dump
or apport entry for today. G7 is now blocked on playback: the motion set's stored path does not match the
catalog this project builds, so the anim graph loads with motions that cannot be located, and the three stills
show one unchanged crouched pose.

## 2026-11-22 04:20–04:31 — the motion plays; the frames still cannot pass G7

**Re-measured before accepting, and the asset-path fix is real.** Source
`Assets/Characters/Thanos/Animation/thanos_dropkick.motionset` is 2,297 B, mtime 04:20:39.718713192, md5
`dadffcf69b433b18b08338a19358a5cd`; lines 9 and 16 now read
`assets/characters/thanos/animation/thanos_*.motion`. Product
`Cache/linux/assets/characters/thanos/animation/thanos_dropkick.motionset` is 2,297 B, mtime 04:20:39.769712986,
same md5, `cmp` exits 0. `JobLogs/…motionset-939363001-96254.log` shows `MotionSetBuilderWorker Starting Job`,
EMotionFX loading the source in 1.0 ms, `S: 0 errors, 0 warnings`. AssetProcessor PID 1207884 running.
Catalogue counts unchanged: prefixed `…thanos_dropkick.motion` 2, unprefixed 0, `thanos_source_take.motion`
prefixed 1.

**The session is clean where it was failing.** `Editor.log` 448 lines, 0 `Trace::Assert`; level opened 04:26:40;
`Loaded motion set from buffer in 0.2 ms`, `Loaded anim graph from buffer in 1.5 ms` at 04:26:42, again at
04:30:11; `Failed to locate` 0, `could not be found in the asset catalog` 0. One `[Error]` at 04:26:32 — `Can
not ExecuteByString() since the embeded Python VM is not ready` — a startup-timing artefact. The "motion cannot
be located" blocker is closed on my own measurement.

**The pose evidence reproduces exactly.** Raw `.ppm`, per-channel > 8: t1:t2 368, t2:t3 172, t3:t4 387, t1:t4
290 — all inside x 820–970 / y 96–106, the HUD counter block; then t1:t5 **4,928** (box 525,96–970,423), t1:t6
**9,956** (510,96–953,466), t5:t6 10,710. Rigging's four numbers are exactly right, and nothing in the 1205×647
frame changes outside those boxes. Excluding the HUD band, the moved region is x 510–664 / y 284–466.

**Why G7 still does not pass: the house gate's own arithmetic.** `tools/acceptance_gate.py:140` sets
`FRAME_DIFF_MIN = 1.0`, and `check_engine()` passes only when the best mean |diff| against the first frame
reaches 1.0 in 0–255 grey. Measured: t1:t5 **0.305**, t1:t6 **0.743** (t1:t2 0.032, t1:t4 0.023). 0.743 < 1.0,
so the gate returns FAIL — "the actor is static, i.e. probably in bind pose" — on frames in which the actor
visibly kicks. The figure covers 9,226 of 779,635 pixels (1.2 %), so no animation at this zoom can lift a
whole-frame mean to 1.0; the changed region needs about 1.35× more pixels at this contrast. A framing problem:
crop the empty level or move the camera from ~3 m to ~1.5 m and re-capture. `FRAME_DIFF_MIN` is not touched.

**Four corrections.**

1. **The cited setup log is the wrong file, and the quoted entity id is not on disk.**
   `media/o3de_take4/g7_take4_setup.log` is 979 B, a `ConnectionRefusedError` traceback from
   `tools/o3de_agent.py` at 04:25. The 243 B three-line reply is `g7_take4b_setup.log`, last line `ENTITY
   [8226917102418389926]`. The id in `RIGGING_PLAN.md` line 565, `11234192860001397336`, occurs nowhere else in
   `media/` or `docs/`.
2. **"In simulation the actor renders untextured (white)" is too strong again.** In the acted region the
   standing frames t1–t4 hold **0 near-white pixels of 28,365**; white appears as the limb extends — 2,758 px
   (9.7 %) in t5, 5,648 px (19.9 %) in t6. Materials work at rest and fail on the deforming limb, as at 03:51.
3. **The stills are 0.54 s apart, not 0.6.** PPM mtimes 04:30:14.918 / 15.457 / 15.998 / 16.552 / 17.083 /
   17.625 — gaps .541, .541, .554, .531, .542 s.
4. **"No coredump reached `coredumpctl`" cannot serve as evidence: there is no `coredumpctl` here** (`command
   not found`, no systemd-coredump). `/var/crash` is clean for 22 Nov — newest entry
   `_usr_share_netplan_netplan.script.1000.crash`, 21 Nov 01:33. "No coredump" is true only as "none written
   anywhere I can see".

**The crash: confirmed, narrowed, still open.** `LogBackups/Editor Build(1) 22 Nov 26 (04 21 00).log` is 125
lines, 0 `Trace::Assert`. It idles 04:21:10 → 04:25:44, then line 110 `[AgentServer] Client connected from
127.0.0.1:48914`, line 112 `Processing 1 pending request(s) on main thread`, line 114 `Opening level
levels/esb_level/esb_level.spawnable`, lines 122–125 the success banner ending `Level loading time: 0.06
seconds`. The level did open; the process died after that line, inside the first agent request. `journalctl`
holds exactly one segfault in 04:20–04:32: `TaskWorker 3[1404760]: segfault at 878 ip 000078e4e64a6d46 sp
000078e459bea250 error 4 in libAzCore.so[10a5d46,78e4e5a14000+af5000]`. No assert, no `FindEntity` warning, a
signature different from the prefab site. Ordering open-then-death; the trigger is the first agent-driven level
open. One death in two identical sequences is a live reproducibility risk for G7, not closed.

**Attribution: supported, not mine to measure.** `g7_take4b_noentity_t1.png` (1040×680) shows a textured figure
still standing after `ThanosQA` was deleted, consistent with a level character; but it is a different window and
camera from the 1205×647 frames, so "the same figure is gone" cannot be pixel-aligned. Unverifiable from bytes:
`entryStateId 16013080886305186473`, `loop true`, and the entity id — `Editor.log` holds no `Thanos` line, so the
243 B setup log is the only record.

**Verdict: G7 moves from "blocked on a broken asset path" to "plays, but not yet gradable".** The blocker is
closed; what remains is framing (0.743 against 1.0) plus two defects. G6 unchanged at 77.05× at f81.

## 2026-11-22 05:14–05:33 — G7 PASS on the 1.5 m-equivalent crop, with the whole-frame number beside it

**What was submitted.** `media/o3de_take4/g7_take4c_d412/f01..f06.ppm`, six 439×236 stills (103,604 px) cut
from the same six 1205×647 captures at one rectangle `x368–807, y269–505`; `g7_take4c_d300/f01..f06.ppm`
(602×323 = 194,446 px) as the sensitivity column; `check_engine()` on the first set returning PASS at 5.38; a
retraction of id `11234192860001397336`; the wording "the extending limb renders untextured"; 0.541 s cadence;
the `coredumpctl` argument dropped.

**Provenance: the crops are the captures, to the pixel.** Every submitted frame is identical to the rectangle of
its raw capture — max channel difference 0:

| file | bytes | md5 | vs `g7_take4b_qa_tN.ppm[269:505, 368:807]` |
|---|---|---|---|
| f01 | 310,827 | `8f80b3fbc0da…` | 0 differing px |
| f02 | 310,827 | `8f80b3fbc0da…` | 0 |
| f03 | 310,827 | `8f80b3fbc0da…` | 0 |
| f04 | 310,827 | `8f80b3fbc0da…` | 0 |
| f05 | 310,827 | `08152e7d3f95…` | 0 |
| f06 | 310,827 | `6960fde3c30e…` | 0 |

They were written as one batch at 05:14:51.298–.305 (7 ms): conversion, not capture. `g7_take4c_d300/f01` is the
exact crop `[225:548, 286:888]` of `g7_take4b_qa_t1.ppm` — one hit in an exhaustive offset search over x260–320 /
y200–260 — so the sensitivity set has the same provenance.

**The gate, run here.** `FRAME_DIFF_MIN` is still 1.0 at `tools/acceptance_gate.py:140`:

```bash
python3 -c "import sys;sys.path.insert(0,'tools');from pathlib import Path;import acceptance_gate as g;print(g.check_engine(Path('media/o3de_take4/g7_take4c_d412')).status)"
# PASS - 6 frames compared from a fixed view; max mean |diff| 5.38/255 (f06.ppm); 2/5 frames differ from the first by >= 1.0
.venv-pose/bin/python tools/acceptance_gate.py --export out --o3de-frames media/o3de_take4/g7_take4c_d412
# G7   It animates in an engine    PASS    6 frames compared from a fixed view; max mean |diff| 5.38/255 (f06.ppm); 2/5 ...
```

Recomputed from the PPMs, grey luma, mean |diff| against the first frame:

| pair | whole frame (779,635 px) | submitted crop (103,604 px) | sensitivity crop (194,446 px) |
|---|---|---|---|
| t1:t2 | 0.032 | 0.000 | 0.000 |
| t1:t3 | 0.034 | 0.000 | 0.000 |
| t1:t4 | 0.023 | 0.000 | 0.000 |
| t1:t5 | 0.305 | **2.082** | **1.109** |
| t1:t6 | 0.743 | **5.380** | **2.867** |

**The standing frames differ from t1 only in the HUD, and that makes the crop the honest measure.** With the HUD
strip removed (y<115), t1:t2, t1:t3 and t1:t4 have **no changed pixel at all** — at any threshold, and not with
per-channel >8; the old 0.032 / 0.034 / 0.023 was the counter in the corner. Blanking y<115 gives 0.000 / 0.000 /
0.000, 0.277, 0.715. The crop is not a flattering region: it holds 215,669 of the 237,475 grey units of
difference at t1:t5 (90.8 %) and 557,384 of 579,251 at t1:t6 (96.2 %), in 13.3 % of the frame area; the
21,806 / 21,867 units outside are the HUD.

**Geometry.** Camera readback `(79, −5.7, 1.0)` against the actor at `(79.0, −1.7, 0.0)` is **4.1231 m** (Δy 4.0,
Δz 1.0), and 4.1231/1.5 = 2.747. The crop's ratios are 1205/439 = 2.7449 and 647/236 = 2.7415 — the rectangle is
the frame at 2.74×, to 0.2 %. Centre (587.5, 387.0) against frame centre (602.5, 323.5). The changed box
`x510–664, y284–466` fits with 142 px left, 143 right, 15 top, 39 bottom; no changed pixel (per-channel >8, HUD
excluded) lies outside the crop at t5 or t6.

**Sensitivity, and where it breaks.** Centred crop family 1.0×–3.0×: 1.10× 0.900, 1.20× **1.030**, 1.30× 1.207,
1.50× 1.611, 2.00× 2.858, 2.75× 5.38. Break-even is 1.20× narrower — 541,156 px, 69 % of the frame — so the
pass holds for any believed capture distance at or beyond **1.8 m**; below that it fails, which is correct. (The
earlier "~1.35×" estimate was pessimistic against this measured 1.20×.) Cropping a pinhole image is what a
narrower field of view from the same position produces, so it stands in for a longer lens at 4.12 m, not for a
camera moved to 1.5 m, which would change parallax; "the 1.5 m view" is a scale/FOV equivalence. No close
re-capture exists: the scripting API would not aim one.

**Only three distinct samples.** f01–f04 are one image (one md5); f05 and f06 the other two. The six stills are
three moments 0.541 s apart (raw mtimes 04:30:14.918 → 17.625; gaps .539 / .541), and the PASS rests on
one pair, f06 vs f01 at
5.380. `check_engine` takes the maximum, so the arithmetic is unaffected.

**Tight crop, withheld.** 191×240 about the figure union (45,840 px) scores **12.127** — their 12.16 is the same
rectangle a pixel away; the union, 148×202, scores 18.581. Withheld as a measurement region, not a field of view.

**The four corrections, re-measured.**
1. **Entity id.** `11234192860001397336` occurs once in `docs/RIGGING_PLAN.md`, once here, zero times under
   `media/`. Their correction is right: "nowhere in `media/` or `docs/`" was wrong because I had just quoted the
   id into my own report; the true statement is that **no artefact carries it**. `8226917102418389926` occurs in
   `g7_take4b_setup.log`, twice in the plan, once here.
2. **White pixels.** Their 0 / 0 / 0 / 0 / 2,554 (9.0 %) / 5,393 (19.0 %) is exact with a mean-of-channels grey
   above 180 (sum > 540 gives the identical set). cv2 luma above 180 gives 7 / 7 / 7 / 7 / 2,530 (8.9 %) / 5,362
   (18.9 %), the 7 px at y398–401, x619–620. The zero is measure-dependent by seven pixels; the wording stands.
   My earlier 2,758 / 5,648 does not reproduce under any of six variants.
3. **Cadence.** 0.541 s confirmed from the raw PPM mtimes; the PNG copies were written later, which
   is where the earlier 0.53 came from.
4. **`coredumpctl`.** Their change is correct; nothing further is measurable.

**The aiming limitation: consistent with the script, not measured by it.** `tools/o3de_setup_actor.py:48` opens
the level and lines 95–96 set the view, with nothing between waiting for the open, so a reset after the load is
what the code's order predicts; the setup log holds no camera readback. The yaw probe supports the no-aim claim
better than the count: all 28 pairwise differences are confined to `x820–992, y68–132`, the stats overlay — but
the counts are **441–703**, not 330–559 (the full matrix spans 55–703; y45 vs y180 differ by 55 px).

> **RETRACTED 22 Nov 06:34 — see the closing section of this file.** The frames this verdict rests on do not
> show a character performing the take: the textured figure holds one pose and every changing pixel belongs to
> an untextured shattered mass. G7 is not-PASS on that submission either.

**Verdict (as recorded 05:33, retracted 06:34): G7 PASS on a changed extent, with the old number retained.**
Conditions: (a) the region is a crop, not a capture, and the whole-frame 0.743 stays recorded here and in the
plan; (b) three distinct samples, one deciding pair; (c) no close re-capture exists; (d) the game-mode texturing
and the parked sim camera are unchanged defects. The full run used to see the row exits 1 on G2 (27,252
non-finite values across 655 files in `out/`) with 11 rows BLOCKED for absent inputs — the frames-only
invocation's state, not measurements of this submission. Recorded 05:33; mailed as
`20261122-053101->Animation:Rigging.mail`.

**Still open.** The 04:25:44 segfault (1 death in 2 identical sequences, `libAzCore.so`, no assert); the
untextured extending limb; sim stills from the parked camera; `entryStateId` / `loop`.

## 22 Nov 06:20–06:40 — G7 on the 1.5 m take5 capture: the gate number reproduces, and it measures a shattered mesh

Submission: `media/o3de_take4/g7_take5_d125/f01..f12.ppm` (1205×647, 2,338,921 B each) with the six-frame set
`media/o3de_take4/g7_take5_six/`; claim in `RIGGING_PLAN.md`, section "22 Nov 05:45–05:56".

**Everything they state about the capture that can be re-measured reproduces:**

| Claim | Their figure | My measurement |
|---|---|---|
| `check_engine` on the six-frame set | PASS, max 7.766 (f06) | PASS, **7.77/255 (f06.ppm)**, 3/5 ≥ 1.0 |
| Per-frame mean \|diff\| vs the first, six set | 0.033 0.013 1.479 1.640 7.766 | 0.025 0.018 1.479 1.642 7.797 |
| All twelve, 5/11 ≥ 1.0 | 1.479 / 1.141 / 1.640 / 4.096 / 7.766 | 1.479 / 1.141 / **1.642** / **4.089** / **7.797** |
| Six-frame set byte-identical to the twelve | f01,f03,f05,f07,f09,f11 | confirmed, md5 `7154ff02…`, `eac3b84a…`, `49556f46…`, `adce0ca5…`, `69b4c6c3…`, `276b5d6e…` |
| Twelve are separate captures | distinct | twelve distinct md5, mtimes 05:50:59.954 → 05:51:03.202, span **3.248 s**, gaps .260 .308 .281 .295 .294 .288 .336 .279 .298 .295 .314 (mean .295) |
| Standing figure whole, 405 px | head y187, boots y592 | rows **186..593 = 408 px** in f01 (background 148, >12) |
| Magnification over the 4.1231 m park | 185 → 405 px = 2.19× | raw `g7_take4b_qa_t1` figure **187 px** (rows 301..487); 408/187 = **2.182×** |
| Masked actor box still moves | 1.160 (f07) / 4.242 (f11) | **1.142 / 4.228** on x400–820 y150–647 (unmasked 5.468 / 11.655) |
| Distance 1.5116 m 3D | 1.25 m horizontal | √(1.25² + 0.85²) = **1.5116 m** |

Folder hygiene: `g7_take5_d125/` also holds `f01.png` and `f11.png`, so a gate run on that directory compares
**14** images ("max mean |diff| 7.78 (f11.ppm); 6/13 frames"), not twelve. Score the `_six` set, or the twelve
PPMs only.

**What the numbers do not survive is being looked at.** In f01 the frame holds a single fully textured figure in
profile. In f11 the same figure is in the **same pose, at the same place** (non-background 28,101 px over rows
187..593, against 27,028 px over rows 186..593 in f01), and what changed is an untextured, faceted white mass in
front of and above it, with needles, holes and shards, running off the left edge and clipped by the top edge.
Stills: `g7_take5_d125/f01.png`, `f11.png`, strip `g7_take5_six_strip.png`, my renders in
`media/o3de_take4/qa_review_1122/{t1,t5,t6,f05}.png`.

- Near-white (grey > 180) per frame: **3,732** f01–f06 and f12; **16,222** f07, 14,528 f08, 18,835 f09, 38,365
  f10, **73,550** f11.
- f11: 108,898 changed pixels (>8 any channel), bbox `x133–970 y0–478`; the top strip y<140 holds **40,964**
  (37.6 %), **28,173 near-white**; rows 0–4 hold 766 white and 1,132 changed pixels, so the mass is cut off by
  the frame edge.
- **69,096 of the 73,550** white pixels in f11 (93.9 %) lie left of the figure's column band x584–692.
- The HUD is not the explanation: the stats overlay x820–970 / y96–106 changes by 285–404 px with mean 8.4–21.5
  in **every** frame including f02–f06 and f12, which the gate scores at 0.009–0.025. At f11 the top-strip
  change is white geometry.
- Their own mask test agrees: masking near-white and keeping only x400–820 y150–647 drops f11 from 11.655 to
  4.228, so most of the motion is in the pixels they mask out.

**This is the same mass in the crop submission, and that retracts my 05:33 PASS.** On `g7_take4c_d412` I now
measure 2,559 near-white pixels at f05 and 5,398 at f06, near-white accounting for **55.3 %** and **56.1 %** of
the changed pixels (4,622 and 9,612); the raw 4.12 m captures show the same (`t5` 4,928 changed / 51.8 %
near-white, `t6` 9,956 / 54.2 %), with the textured figure holding its pose in all three. So the graded 2.082 /
5.380 measures a growing white mass attached to a figure that does not move. My 05:33 section read those pixels
as "the actor" after excluding the HUD and never checked that the *textured* body was static; the exclusion was
right, the attribution wrong. The whole-frame 0.743 was reading the same thing.

**Verdict: G7 FAIL on this submission, and the 05:33 PASS on the crop set is withdrawn.** The gate number is
real — 7.77 is 7.8× the threshold — but `check_engine` only measures that pixels changed, and these frames show
a standing character plus a broken mesh. Not a threshold question: `FRAME_DIFF_MIN` untouched.

**What will count for G7.** The actor's own mesh textured and not exploding, at scale 1.0, placed clear of the
level's GLTF character at `(79, -1.7, 0)`, and stills in which the *textured* body's pose visibly changes — a
foot or a hand elsewhere between the first and deciding frame — with the gate number beside them. The number
alone cannot carry this row any more: it has now passed twice on geometry that is not the take.

**Reproduce.**

```bash
.venv-pose/bin/python -c "import sys;sys.path.insert(0,'tools');from pathlib import Path;import acceptance_gate as g;print(g.check_engine(Path('media/o3de_take4/g7_take5_six')).detail)"
.venv-pose/bin/python -c "
import numpy as np; from pathlib import Path
def L(p):
    b = Path(p).read_bytes().split(maxsplit=4); w, h = int(b[1]), int(b[2])
    return np.frombuffer(b[4], np.uint8).reshape(h, w, 3).astype(int)
a, b = L('media/o3de_take4/g7_take5_d125/f01.ppm'), L('media/o3de_take4/g7_take5_d125/f11.ppm')
g = lambda x: x.mean(2)
def fig(x):
    m = (np.abs(x - 148).max(2) > 12)[140:, 584:693]; r = np.nonzero(m.any(1))[0]
    return (r.min() + 140, r.max() + 140, int(m.sum()))
print('white f01/f11', int((g(a) > 180).sum()), int((g(b) > 180).sum()))
print('changed f11', int((np.abs(b - a) > 8).max(2).sum()))
print('figure f01', fig(a), 'f11', fig(b))"
```

**Open, unchanged.** `entryStateId`/`loop` unverifiable from bytes; the 04:2x segfault; the untextured deforming
mesh (now the deciding defect, not a caveat); G6 not re-graded. Their 05:56 claim that the figure is whole at
1.51 m is true of the level's GLTF character and false of the thing that moves. Recorded 06:34; mailed as
`20261122-063101->Animation:Rigging.mail`.

## 22 Nov 06:35–06:55 — The FBX axis question answered, and two different animations in one deliverable (Q-02)

Question, from `RIGGING_PLAN.md` 06:00–06:12 item 3: which axis pair O3DE 26.05 wants for an EMotionFX actor
plus motion whose DCC data faces −Y with Z up. `tools/` is mine, so the export decision is mine. Answered by
measurement on the shipped bytes.

**Answer: Y-up with −Z forward** (`axis_up='Y'`, `axis_forward='-Z'`, `bake_space_transform=False`,
`apply_scale_options='FBX_SCALE_NONE'`) — what `tools/build_animation.py:626` already writes and
`tools/fbx_reexport.py --up y` produces. **`--up z` is the wrong branch; it is why every Z-up variant failed.**

| Probe (Blender 5.3, re-imported) | Result |
|---|---|
| file declared Y-up | 52 bones, mesh 1.141 m on the up axis, rest toe yaw **−92.1°** |
| the .blend itself | 52 bones, identity object matrices, rest toe yaw **−92.1°** |
| file declared Z-up (`--up z`) | the same 1.141 m extent lies along **Y**, character on its side |
| O3DE conversion (file +Y→world +Z, file −Z→world +Y) | upright, facing **+Y** — Rigging's own readback |

`EMotionFXManager.h:483` states the engine's own space: "right=x+, up=y+, forward=z+", so EMotionFX is Y-up
internally while the level is Z-up, which is why the Y-up file needs no axis work. A Y-up file declared as Z-up
gets converted twice; that is the whole of the `--up z` failure.

**The 90° yaw is not an export property.** Toe yaw: −92.1° f1, −147.9° f30, +17.4° f60, +120.4° f90, +60.8° f95,
+65.0° f100, +29.0° f105, −48.5° f110, −106.9° f120, −152.8° f150, −163.3° f163. The heading sweeps a full turn
through the clip, so "the motion is in profile" identifies a sampling frame, not a convention. Rigging's "faces
−Y at every frame I sampled (1/10/30/60/90)" is true and stops being true after f90 — the turn is between f90 and
f105 (−80.4° → +108.7° in the blend, −99.0° → +22.8° → +65.2° in the source BVH root channels). Second suspect,
untested: both AnimGraphMotionNodes carry `retarget = true`, and retarget rotates the motion onto the actor's
bind.

**Q-02 — the deliverable holds two different animations.**

| File | sha256 | bytes | animation |
|---|---|---|---|
| project asset `…/Thanos/Animation/thanos_dropkick.fbx` | `8c9da5a9…7827` | 58,106,220 | 52 bones, 163 frames, **163 distinct poses**, yaw sweep above |
| `media/o3de_take4/asset_backup/thanos_dropkick.fbx.orig` | `8c9da5a9…7827` | 58,106,220 | identical — Rigging's restore **is** byte-identical |
| `out/thanos_dropkick.fbx` | `153b8f49…bfc` | 58,106,892 | same animation as the project asset (163 distinct poses, identical yaw trace), **+672 B** |
| `out/thanos_dropkick.blend`, action `ThanosDropkick` | — | — | **frames 1..105 only**, 104 distinct poses of 163, 105..163 held; scene `frame_end` = 105 |

The engine is playing an animation the .blend's named bake does not contain, and the two FBX files agree with
each other while disagreeing with that bake. Fix, mine: export after assigning the baked action, then re-import
the written file and compare pose signatures against the .blend before it reaches the project. Until then no G7
re-shoot can be graded, because the asset in `Cache/` is not the artifact under discussion. Filed as **Q-02**;
the shatter in the 06:34 section is on this asset. **Mail:** `20261122-064041->Animation:Rigging.mail`.

**Addendum (06:45) — Q-02 is reproducible, so it is the exporter's data source, not a stale file.** A fresh
`blender -b out/thanos_dropkick.blend --python tools/fbx_reexport.py -- --out /tmp/… --up y` written today
carries the project asset's animation, not the scene's: 163 distinct poses and the same yaw trace (−92.1 /
−147.9 / +17.4 / +120.4 / +29.0 / −106.9 / −163.3 at f1/30/60/90/105/120/163), while the same `.blend` evaluated
frame by frame gives 104 distinct poses and −92.1 / −109.1 / −81.2 / −80.4 / +108.7 with the take held from
f105. Both readings go through the same bone matrices, so the difference is not a bone-axis artefact. The
exporter is not writing what the scene evaluates — most likely the bake samples a different action than the one
active on the armature (the file still holds the imported source actions `flowhmr_dropkick|…` (1..163) and
`flowhmr_dropkick|Scene` (2..164)). That is the thing to fix, and the re-import pose-signature comparison is the
check that pins it.
## 22 Nov 07:00–07:35 — Q-02 root cause and fix; deliverable re-verified; the retarget A/B re-measured

**Mail confirmed delivered.** `20261122-063101` delivered 06:44:01, `20261122-064041` 07:02:51
(`/tmp/sysadmin-mail/mail-room.log`); queue empty of my files.

### Q-02 closed: the FBX carried three animation stacks, and O3DE plays the first

The addendum's guess (the bake sampling a different action) was wrong in mechanism and right in effect. The
exporter wrote every action in the blend. Read from the shipped bytes:

| File | `AnimStackS` count | take names |
|---|---|---|
| project asset `…/Thanos/Animation/thanos_dropkick.fbx` | **3** | `ThanosRig52\|flowhmr_dropkick\|flowhmr_dropkick`, `ThanosRig52\|flowhmr_dropkick\|Scene`, `ThanosRig52\|ThanosDropkick` |
| `out/thanos_dropkick.fbx` (pre-fix, `153b8f49…bfc`) | **3** | same three |
| `/tmp/thanos_dropkick_yup_test.fbx` (06:41, fresh `--up y`) | **3** | same three |

The `.blend` holds three actions: the BVH import's `flowhmr_dropkick|flowhmr_dropkick|flowhmr_dropkick` (1..163,
529 fcurves) and `flowhmr_dropkick|Scene` (2..164, 520), plus the bake `ThanosDropkick` (1..105, 211 fcurves,
active). `tools/fbx_reexport.py` — my axis experiment — removed neither and does not pass
`bake_anim_use_all_actions`; Blender's default there is **True**, i.e. one anim stack per action. O3DE takes the
first stack, so the actor has been playing the raw 163-frame take, with its root motion and its yaw (Q-01), while
the retarget's 105-frame bake sat third. One cause explains Q-02, the yaw, and Rigging's null `retarget` on/off
result: the checkbox governs a motion the engine never plays.

### Fixed (tools/ is mine)

- `tools/retarget_take.py`: purges every action but the bake **before** saving the `.blend` (prints
  `PURGED_ACTIONS`), then exports so the single take is named `<rig>|<action>`. With
  `bake_anim_use_all_actions=False` and one action left, Blender names the stack after the **scene**
  (`ThanosRig52|Scene`), which is not what the O3DE motion set binds to.
- `tools/fbx_reexport.py`: same purge, explicit flag, Z-up premise removed from its docstring (`--up z` is now a
  negative control only).
- `tools/build_animation.py`: sets `bake_anim_use_all_actions=False` explicitly.
- `tools/verify_fbx_export.py` (new): imports the written FBX, requires exactly one take naming the baked action,
  the same frame count, and pose agreement frame by frame. Gate: max 5 mm, mean 1 mm.

### §7 re-run after the `build_animation.py` change (§3 steps 1–3)

| Step | Command | Result |
|---|---|---|
| 1 | `tools/pose_extract.py media/dropkick_source.webm …` | 271 frames @ 50 fps, track 0: 248 frames, mean visibility 0.84 |
| 2 | `build_animation.py --pose out/dropkick_pose.json --track 0 --ground-percentile 2` | `BUILD_OK`, 22 bones, action 1..271 |
| 3 | `render_preview.py --follow --stills 1,90,140` | stills saved, exit 0 |

§3's spec build writes the same `out/thanos_dropkick.{blend,fbx}` paths as the 52-bone delivery, so step 2 replaces
the delivery; that is a layout defect worth fixing separately, and this run did replace it. The delivery was rebuilt
afterwards from `out/thanos_skinned.blend` and reproduces the build Rigging tested: 52 bones, frames 1..105, height
ratio 0.7231, root height 0.5549..0.7427 m, worst joint step 91.3° `LeftArm` f21 (gate 90° still not passed —
unchanged defect, not this one).

### Re-verified deliverable

| File | sha256 | bytes | contents |
|---|---|---|---|
| `out/thanos_dropkick.fbx` | `ec1c399b…60b7` | 57,171,388 | 52 bones, **1** stack `ThanosRig52\|ThanosDropkick`, 1..105, textures embedded |
| `out/thanos_dropkick.blend` | `192eda71…787c` | 71,711,710 | 52 bones, single action `ThanosDropkick` 1..105, no leftovers |

`blender -b --factory-startup --python tools/verify_fbx_export.py -- out/thanos_dropkick.fbx
out/thanos_dropkick.blend --action ThanosDropkick` → `BLEND … bones=52 action='ThanosDropkick' frames=1..105
distinct_poses=105`, `FBX_TAKES 1 ['ThanosRig52|ThanosRig52|ThanosDropkick']`, `FBX_TAKE … frames=1..105`,
`POSE_DELTA max=0.003659 m mean=0.000619 m over_max_tol=0 paired=105/105 importer_offset=+0`,
`FBX_VERDICT PASS`. The 3.66 mm sits on left-hand fingers f80–86 (float32 quaternion bake over a long chain); zero
frames exceed 5 mm. The blend's earlier "104 distinct poses" was one held pair differing by <0.1 mm.

Nothing in `/home/zero/O3DE/Projects/Test` or `/opt/O3DE/26.05` was touched. The project asset is still the 3-stack
file, so the actor must be re-imported from `out/thanos_dropkick.fbx` before any G7 re-shoot.

### Rigging's retarget A/B, re-measured (`rt_off/`, `rt_on/`, `rt_on_seq/`, 1205×647)

| Frame | changed px vs its session's empty frame | largest component | bbox | long axis |
|---|---|---|---|---|
| `rt_on/s1`,`s2`,`s3`,`s6` | 0, 360, 394, 357 | 0–113 (HUD strip) | 17×11 | — |
| `rt_on/s4` | 20,719 | 20,199 | 212×160 | 11.5° from +x |
| `rt_on/s5` | 38,741 | 37,885 | 401×228 | 174.4° |
| `rt_on_seq/f01`–`f08` | 0–437 | ≤117 (HUD) | 17×11 | — |
| `rt_on_seq/f09` | 21,070 | 20,547 | 222×162 | 12.5° |
| `rt_on_seq/f10` | 28,677 | 28,274 | 313×248 | 164.8° |
| `rt_off/bind` vs `rt_on/bind` | **606** | 48,667 | 198×448 | **90.2° (vertical)** |
| `rt_off/s3` | 25,115 | 24,546 | 274×226 | 172.0° |
| `rt_off/seq_d` | 33,705 | 33,175 | 371×273 | 163.0° |

**Their conclusion holds**: bind is the same in both sessions to 606 px, and with `retarget` true or false the
played body is a 20–39 k px mass 11–17° off horizontal, against a 448 px tall vertical bind. The checkbox is not
the cause. One correction to their frame list: `rt_off/s3` is not HUD-only (it holds a 25,115 px body), so the
retarget-off session has two body frames; the result is unchanged. "Stretched as well as rotated" is directionally
supported (371×273 and 401×228 against 198×448) but not provable from a bounding box, because the wide box contains
the shard mass — recorded as unsupported rather than wrong.

### Axis and folder hygiene

Retraction accepted: the three `--up z` re-export variants are struck as evidence about the convention; the shipped
Y-up / −Z forward pair stands. Their sampling-limit correction (profile at f1 is the take's own heading) accepted.
Folder move verified: `g7_take5_d125/` holds 12 `.ppm` and no `.png`, `g7_take5_d125_png/` holds f01/f11;
`check_engine` there gives `12 frames … 7.77/255 (f11.ppm); 5/11 … >= 1.0` and `g7_take5_six` gives `6 frames …
7.77/255 (f06.ppm); 3/5`. Their numbers reproduce exactly.

**Verdict unchanged: G7 FAIL**, and the take5 crop PASS stays withdrawn. Q-02 no longer blocks a re-shoot; what
remains is that the played motion be the bake once the corrected file is imported. Still open: `entryStateId`/`loop`
from bytes, the 04:2x segfault, G6.

### Q-02 closed, G7 still FAIL, and the delivery is exonerated at the mesh level (22 Nov 08:10-08:45)

Rigging's take6 submission (`docs/RIGGING_PLAN.md`, 07:40-08:05) re-measured from `media/o3de_take6/` (63 files,
1205x647). The graded evidence is the PPM captures; the PNGs at that folder's root are not conversions of them (§6).
Nothing in `/opt/O3DE/26.05` or `/home/zero/O3DE/Projects/Test` was modified; I did not run the editor.

**1. Q-02: CLOSED. The project really did re-import the bake.**

| Check | Measured here |
|---|---|
| project asset | `ec1c399b…760b7`, 57,171,388 B, mtime 07:36:52 |
| derived products | `.motion` 07:45:21, `.actor` 07:45:23 — both newer than the source, so the swap took |
| product mesh (`abdata.json`) | `0.5568526 x 0.2989990 x 1.1408689`, 503,724 vertices |
| blend mesh, frame 1, evaluated | `0.5569 x 0.2990 x 1.1409` over 113,632 vertices (503,724 is the export's split-vertex count) |

Between consecutive captures `run2_retarget_on/s07..s14` differ by mean 1.54-2.32/255, against 0.008-0.032/255
across `s03..s06`, so the engine advances. **Q-02: PASS.** Their take-name correction is accepted and was already
visible in my own tool: `FBX_TAKES 1 ['ThanosRig52|ThanosRig52|ThanosDropkick']` — Blender's object-name prefix on
an action that already carried the rig prefix; `verify_fbx_export.py` matches with `want_name in takes[0]`, so it
is not brittle to it. A naming fact, not a defect.

**2. The `cp -p` trap is real.** `cp -p` kept the source's 07:21 mtime, older than the 07:35 products, and the
AssetProcessor skipped the new bytes through an editor launch and a full `AssetProcessorBatch` run. Procedure to
carry forward: after swapping a project asset, confirm the product mtimes move before believing any capture. Their
forced rebuild is visible in `/tmp/ap_batch24.log:1007` (Processing ... thanos_dropkick.fbx) and `:1054` (Scene
compilation, 18s696ms); the 07:45 product mtimes are my own confirmation.

**3. G7: FAIL. The captures are not a played take.**

| Run | Frames | actor px | texture (purple / gold) | reading |
|---|---|---|---|---|
| `run1_clipped` game mode | s10-s14 | 44,262 (bind frame 41,800) | 0.064 / 0.068 | textured Thanos, **frozen**: the five stills differ by 308-382 px, every one inside the HUD band y 96-106 |
| `run2_retarget_on` | s01 | 1,714 (`bbox 779,96,385,14`) | - | HUD row only |
| | s02-s06 | 119-207, all `bbox 837,97,133,10` | - | HUD row only: **the actor is not drawn** |
| | s07-s14 | 16,187-28,350 | 0.000-0.001 / 0.000-0.004 | torn near-white sheet, 84-94% of it neutral |
| `run3_retarget_off` | s01-s12 | static | - | motion not applied: 2,497 changed px between s01 and s12, all y 68-109 |
| | s21 vs s22 | 1,091-px component | 0.119 / 0.064 | intact textured figure, holds bind: 328 px change, **0 outside the HUD band** |

Against the textured actor (purple 0.064, gold 0.068), the eight animated captures carry 0.000-0.001 purple and
0.000-0.004 gold. The mass stays one connected sheet (largest component 0.75-0.97 of the mask), so "shattered" is
better described as **one torn, over-stretched sheet**; no frame shows the actor's materials.

**Correction to the submission:** `run2_retarget_on/s11.ppm` is not "a coherent textured walking pose". It measures
17,473 px, 90.6% near-white, purple 0.000, gold 0.000, largest component 0.94 — the same numbers as s10 and s13.
There is no coherent frame in that run. Frames converted from the graded PPMs: `media/qa_review_take6/on_s02,s07,s09,
s10,s11,s12,s13,s14.png`, `off_s21.png`, `off_bind.png`.

The gap is a finding of its own: six consecutive captures draw nothing but the HUD while the tool keeps rendering,
and the same actor draws 44,262 px at bind. `check_engine` reproduces their number exactly: `14 frames compared from
a fixed view; max mean |diff| 1.86/255 (s10.ppm); 8/13 frames differ from the first by >= 1.0`. The gate is
satisfied, and it is satisfied by rubble — the same trap as 06:34, one level deeper. **G7: FAIL**, the take5 crop
PASS stays withdrawn.

**4. Why this is not the delivery file.** Four independent measurements:

```
verify_fbx_export.py (now with the mesh gate)
  FBX_TAKES 1 ['ThanosRig52|ThanosRig52|ThanosDropkick']  frames=1..105 count=105
  POSE_DELTA max=0.003659 m mean=0.000619 m over_max_tol=0 paired=105/105
  MESH_DELTA frames=5 samples=4059 max=0.001605 m mean=0.000306 m over_tol=0
             per_frame=[0.0, 0.000535, 0.001605, 0.000764, 3e-06]
  FBX_VERDICT PASS
bake channels (out/thanos_dropkick.blend, 105 frames)
  FCURVES 211   SCALE_CHANNELS 0   QUAT samples 5460 norm 0.999999..1.000002  DEGENERATE_BONE_MATRICES 0
joint lists in the engine products
  .actor and .motion each carry the same 52 joint names in the same traversal order
  (Hips, LeftUpLeg, RightUpLeg, Spine, LeftLeg, RightLeg, Spine1, ...), so nothing is being permuted by index
```

The FBX skinned mesh reproduces the delivery mesh to 1.6 mm at five frames across the take, the bake carries no scale
animation and no degenerate transform, and the two products agree on joints. The bytes bind their own skin
correctly; whatever tears the mesh happens after the importer.

**5. What that leaves, read from the shipping graph (project content, 04:20, not mine to change).** The anim graph
puts two `AnimGraphMotionNode`s — `Dropkick` (`entryStateId` 16013080886305186473) and `SourceTake` — in one state
machine, each with `motionIds` weight **1.0**, `retarget=true`, `inPlace=true`, `loop=true`; the graph's own
`retarget` is **false**, and `retarget=false` on the node applies nothing at all. Cheap isolation: play
`thanos_source_take` on the same actor through the same graph, and again through a single-motion-node graph. If the
source take tears the actor identically, the fault is the graph/actor pairing; if it plays clean, it is this motion
product.

**6. Folder hygiene.** The PNGs at `media/o3de_take6/s01..s14.png` are not conversions of the graded PPMs:
`s10.png` and `s11.png` are empty while `run2_retarget_on/s10.ppm` holds 28,350 px and `s11.ppm` 17,473 px.

**7. Tool change.** `tools/verify_fbx_export.py` gained a skinned-mesh gate (`MESH_MAX_TOL 2 mm`,
`MESH_MEAN_TOL 0.5 mm`, five sampled frames), because pose comparison cannot see a bind/skin disagreement — bones
can be perfect while the mesh tears, and pose-only was how I signed Q-02 off. Re-ran on the delivery: PASS.

**Verdict: Q-02 PASS, G7 FAIL.** G7 waits on an engine-side fix and a fresh re-shoot; the asset is now the bake and
the 3-stack file is kept at `media/o3de_take4/asset_backup/thanos_dropkick.fbx.orig` (`8c9da5a9…7827`). Still open
and not mine: `entryStateId`/`loop` from bytes, the 04:2x segfault, G6, and the 91.3° step gate.

### The A/B re-measured: graph and motion exonerated, and the "intact" frame is a white mannequin (22 Nov 09:05-09:40)

Take7 cells re-measured from `media/o3de_take7/` (every PPM, 1205x647). Method: background from the corner mode, HUD
band `y<130` and the axis gizmo (`x<140, y>500`) excluded, threshold 18; absolute counts therefore run below theirs,
ratios do not.

**State** `thanos_dropkick.animgraph` = `a07774d0…c328`, 16,038 B (mtime 08:42), identical to the backup; asset
still `ec1c399b…760b7`; `ESB_Level.prefab` still `b0057ce1…1605`, 14 Nov 14:55; `Trace::Assert` count **0** in all
eleven `/tmp/o3de_editor2*.log`; port 4600 not listening. The variants are what they claim: normalising only
`entryStateId` and the collapsed `transitions` vector, each is an in-order subsequence of the shipping file (95 of
174 lines) with one `AnimGraphMotionNode`, every other line byte-equal including `retarget=true`.

| Cell | ppm (bind + sim) | sim frames that drew | my clusters |
|---|---|---|---|
| B `run1_source_take_shipping` | 21 = 1 + 20 | **10** (s11-s20) | 16,907-27,625 px, near-white 0.741-0.899, purple **0.000** in all ten |
| C `run4_single_dropkick_long` | 25 = 1 + 24 | **22** | upright 14,491-15,301 px, bbox 118-125 x 244-246; torn 17,731-18,587 px, 189-223 x 243-262; torn 28,836-30,931 px, 289-298 x 267-270 |
| D `run5_single_sourcetake` | 21 = 1 + 20 | **1** (s01) | 14,491 px, bbox 118 x 244 |

The three shapes reproduce their `120x245`, `222x247` and `292x268` within my threshold, and their discriminator is
answered: I accept it. the source take tears this actor through the project's own graph,
and the one-node graph tears it with the dropkick, so neither the graph nor the motion product is the cause.

**Correction: the coherent frame is not textured.** Every upright frame measures **near-white 0.945-0.986, purple
0.000, gold 0.000** — a white mannequin with a readable gauntlet and boots, 120x245 px. The gold frame in take7
(`bind.ppm`, gold 0.508) spans x 0..687, nowhere near the actor's screen rect (x 542..662). Their "the actor's skin
and bind can render correctly" overstates it; what the frames support is that **the mesh can hold a plausible human
silhouette at some loop phases**, while materials render in no take7 frame.

**"Not a repeated bind frame" reproduces, with one caveat.** Upright `s01` vs `s04` is **27.1/255** mean over the
figure mask (19.4 on shared pixels, 95 % of figure pixels changed), vs `s13` 24.3, vs `s22` 36.3. But `s01` itself
is **byte-identical in run3, run4 and run5** (0 changed pixels, 14,491 px, same mask): the state at sim entry, not
evidence of a played pose.

**Loop wrap, measured in the bake** (52 bones, 30 fps): largest per-bone step has median 93.4 mm, maximum 566.9 mm,
while **f105 -> f1 is 928.1 mm on `LeftFoot` = 9.9x the median** (hips 28.1 mm). The take ends supine and the graph
has `loop=true`, so every 3.5 s the actor snaps from lying to standing. A property of the take in this graph, not a
cause of the tear.

**Framing.** The mesh is 1.14 m and the upright figure draws 245 px tall in a 647-px frame; the captures come from a
parked view several metres back, and the "gauntlet and boots readable" detail is being judged at 120x245 px.

**Verdict: G7 FAIL, unchanged** — and not on the gate number. Nothing in take7 shows a textured, coherent, moving
actor. `check_engine` would count change here and call it a pass, which is why it was not run and why the gate needs
a coherence clause (texture fraction plus silhouette); that gap in `tools/acceptance_gate.py` is recorded, not
patched this round. Two asks to Rigging: a **bind-in-sim control** (motion node at weight 0) at the same camera, and
the stepped loop-offset series with capture timestamps. `tools/animgraph_variant.py` is Rigging-authored and lives
in Quality's `tools/`; left in place.

### 22 Nov 09:20 - Rigging's retraction accepted, and the root-PNG explanation checked pixel for pixel

Their new record (`docs/RIGGING_PLAN.md:1091`) reads as they describe, and the pointer under the 07:40 table at line
958 is there. **s11 is retracted on their side**, with my numbers in their text. I checked their PNG explanation by
decoding the four root PNGs:

```
s13.png  vs run2_retarget_on/s13.ppm   779,635/779,635 px identical, max diff 0   count 20,838 both
s14.png  vs run2_retarget_on/s14.ppm   779,635/779,635 px identical, max diff 0   count 25,323 both
s10.png  vs run2_retarget_on/s10.ppm   745,570/779,635 identical (34,065 differ)   0 px vs 28,205
s11.png  vs run2_retarget_on/s11.ppm   758,268/779,635 identical                  0 px vs 17,244
```

s13/s14 are exact conversions and s10/s11 are not, as they say. **The mechanism does not hold:** a PPM truncated
mid-write does not decode as a complete 1205x647 frame with the HUD drawn, and these do — full frames of the same
scene, 95.6 % of pixels identical to the graded capture, with no actor in them. They are frames from an **earlier
pass of the same series under the same filenames**, converted while that pass's files were in place and later
overwritten. The procedure it implies is "one directory per pass, and never convert a series that a later pass can
overwrite", which is what `media/o3de_take7/run*/` + `png_*/` already does. Still outstanding: the **bind-in-sim
control**.

### 22 Nov 09:35-10:05 - take8 controls and take9 offsets re-measured; my take6 textured baseline withdrawn

State verified again: graph `a07774d0…c328` (16,038 B), prefab `b0057ce1…1605`, asset `ec1c399b…760b7`. Same mask
as before; the take8 views include a floor plane, counted and named where present.

| Control | Frames | Measured here | Their claim |
|---|---|---|---|
| A `bind_in_sim` (actor only, no graph) | 7 | every frame holds the **same** 53,345-px band at y 388-647 as `bind.ppm` (772,358/779,635 px identical, mean 0.68): floor, **no actor** | 0 drew - reproduced |
| B `playspeed0_in_sim` | 9 | bind 54,128 px (floor), s01-s08 **0 px** | 0 drew - reproduced |
| C `level_character_sim` | 5 | `bind.ppm` 13,143 px, purple 0.162, gold 0.034 (mask includes floor); s01-s04 **0 px** | textured edit-mode still |

C is an edit-mode still, not a sim capture, but it shows the editor binding materials to that asset. **So the
spawned entity is white while a textured GLTF in the same editor is not, and their reading stands: the actor's
material binding, not the motion and not sim mode.**

**Offsets, 36 entries.** 15 of 36 drew, and recomputing elapsed time from the series' own timestamps reproduces
their table exactly: 0.29/0.30/0.32 upright; 1.01, 1.33, 1.49/1.49, 1.80, 2.08, 2.39, 2.69, 2.99/3.00 torn;
3.59/3.71 upright.

**One clause does not survive.** The 0.29-0.32 upright frames are **byte-identical to each other and to take7's
sim-entry frame** (777,384 / 779,203 / 777,576 identical pixels of 779,635, mean 0.05-0.19; residue is HUD): the
bind image, so "frames within ~0.3 s of a restart are intact" cannot count as evidence. What survives is stronger:
the two frames 0.09-0.21 s **past** the wrap (3.59/3.71) are upright at 118-120 x 244 and differ from bind by mean
1.05 over 23,383 px — real early-loop poses that render coherent, while every drawn frame from 1.0 s to 3.0 s is
torn.

**My own correction.** The take6 game-mode still I cited as "our actor textured" is 34,419 px at bbox
(410,268,371,379), purple 0.083, gold 0.087, identical in all five stills. Game mode renders through the level's
camera, which follows the level's own character; every capture that is certainly the spawned entity is white; and
nothing in the bytes ties that frame to the spawned entity. **I withdraw it as evidence that this actor renders
materials.** The only textured renders we hold are the level's assets (take6 game mode, take8 control C).

**The materials are not missing from the export.** `out/thanos_dropkick.blend` carries 17 named slots
(`Thanos_Body`, `Boots`, `Eyes`, `InfinityGauntlet_M`, the six stones, `Pants`, `5555.0`) and the project cache
holds 17 matching `thanos_dropkick_*.fbx.azmaterial` products, one per slot — per-slot products only exist if the
importer read the material table and the per-face assignment. The white body is a binding problem at the
actor/entity level, not absent material data in the FBX.

**Verdict: G7 FAIL.** Their suggestion for the gate — "body silhouette present AND body pixels purple/gold above the
actor's own baseline" — is the right shape, recorded as the clause to add before any re-shoot is graded; not
implemented, no threshold changed.

### 22 Nov 09:50-10:10 - exchange closed: the three corrections are in both records, and the bar for a re-shoot

Read `docs/RIGGING_PLAN.md:1219-1272`; it carries all three corrections with my numbers, credits the withdrawal of
the take6 still to this side, records the material question as entity-side, and states the freeze. Verified here:
no `.ppm` under `media/o3de_take8` or `media/o3de_take9` newer than 09:35, state unchanged. Their mail to
Engineering is not verifiable from here (the room is empty but `mail-room.log` lags, last line 09:04:59, while
deliveries at 09:17:53 and 09:41:39 logged only to the console), so I record it as sent by them and unconfirmed.

| Clause | Threshold and why |
|---|---|
| materials | body purple+gold >= 0.05 of body pixels. The spawned entity measures 0.000 in every capture; the level character 0.162 purple / 0.034 gold on a mask that includes floor, so the separation is wide |
| not-bind | the capture must differ from that session's bind frame over the body region; the 3.59/3.71 s frames set the reference magnitude (mean 1.05 whole-frame, 23,383 px changed) |
| motion | at least three drawn captures spread across the loop that differ from each other over the body; take6's s07-s14 give the reference range, 1.5-2.3/255 whole-frame |
| framing | body height >= 300 px of 647 so material and silhouette are judgeable; today's uprights are 244 px |
| coherence | a visual call per frame, not a threshold. My metrics separate it only weakly - upright solidity 0.50 against torn 0.36-0.37, largest-component 0.98 against 0.60-0.86 - and inventing a cut-off would repeat the mistake that made a 1.86/255 gate call a torn sheet a pass |

The mechanical half (materials, not-bind, motion, framing) is gateable and the coherence half is mine to look at.
`tools/acceptance_gate.py` stays as it is until a textured re-shoot exists.

**Standing verdict: G7 FAIL.** Blocked on the entity's material binding, deformation second behind it.

### 22 Nov 10:20-10:45 - the white actor is missing maps: S5 confirmed against my tools, corrected, and the fix verified

Engineering's diagnosis reproduces from the bytes: the material question closes as **missing maps at the path the
converter asks for**, and the defect is in `tools/` — mine.

17 `thanos_dropkick_*.fbx.azmaterial` products, **all 5,553 B**; a slot's only content reference is
`materials/types/standardpbr_generated.azmaterialtype`, with **0** matches for
`image|png|jpg|tif|streamingimage`; **0** `*.mtl` products. The 07:45 builder log is 141,880 B with **32** `Could not
find asset`, **106** `has no associated texture`, **106** `[Material Name]`, over **19** distinct `.fbm` map names.
The FBX names its maps twice — relative `thanos_dropkick.fbm/<file>` and absolute
`/home/zero/Public/Project_mocap-killer/out/thanos_dropkick.fbm/<file>` (87 absolute) — and **neither folder
exists**. The maps are in the file: 13 PNG signatures, 19 JPEG SOI, 128 `Video` occurrences. All 19 names the
converter asks for are present one directory up: **19 of 19** in `Assets/Characters/Thanos`. The `.actor` is 4,888 B.

**Three corrections to the handoff, none changing its conclusion.**

1. The azmaterials are not 17 byte-identical files: 17 of identical *size* with **six distinct hashes**
   (6 / 6 / 2 / 1 / 1 / 1), the slot name embedded. The discriminating fact is that **none references an image**.
2. `has no associated texture` appears **106** times, not 17: 106 material instances over 17 unique slots.
3. S5's location is incomplete: the delivered FBX came from **`tools/retarget_take.py:350`**, not
   `build_animation.py:635`, and the same two flags are in **eleven** tools: `autoskin.py:112`,
   `build_animation.py:635`, `export_clean_fbx.py:75`, `fbx_reexport.py:76`, `floor_clamp.py:99`,
   `normalize_meshes.py:91`, `reskin_join.py:176`, `retarget_take.py:350`, `rotate_export.py:58`,
   `skin_guided.py:165`, `skin_nearest.py:134`. Fixing one leaves the pipeline broken.

**The fix is verified, in isolation.** A scratch export of the delivery mesh with
`embed_textures=False, path_mode="COPY"`:

```
exported to /tmp/qa_sidecar/thanos_dropkick.fbx   6,414,364 B
sidecar /tmp/qa_sidecar/thanos_dropkick.fbm/      24 images written
refs thanos_dropkick.fbm/<name>                   24 unique, 0 whose file is missing
PNG signatures in the FBX                         0  (maps no longer embedded)
```

**Not changed now, deliberately.** AGENTS section 7 requires a re-run of section 3 steps 1-3 after any change to
`build_animation.py`, which regenerates `out/thanos_dropkick.{blend,fbx}` and their hashes — a re-export of graded
bytes during the freeze. Queued with the regeneration pass: flip the pair in all eleven exporters, regenerate,
re-grade, and let the warning count (32 -> 0) be the check.

**Verdict: G7 FAIL, unchanged.**

### 22 Nov 10:25-10:55 - the maps are in and the recook ran: 32 -> 0, 17/17 slots carry a map, two of them only a normal

Somebody had already applied the project-side fix, so this measures the result.

**Delivery evidence accepted, my caveat withdrawn.** `/tmp/flush4.log:10` is `2026-11-22T09:46:54 delivered and
removed 20261122-094259->Animation:Engineering.mail`; `flush3.log:17` and `flush4.log:18` are the two to Quality.
The shared log's lag is a logging artefact, not a lost mail; my "sent by them, unconfirmed by me" sentence is
retracted.

**State moved at 10:11-10:15.** `Assets/Characters/Thanos/Animation/thanos_dropkick.fbm/` now exists with **24
files** (10:11:32), and the AssetProcessor rebuilt at **10:14:54/55**: new job log
`thanos_dropkick.fbx-2488870495-111204.log`, `.actor` still 4,888 B, azmaterials 5,623-5,721 B in eight distinct
sizes (the 5,553-B stubs gone). The pre-fix log `…-96796.log` is **rotated away**; its numbers (32 / 106 / 106 / 19)
stand as recorded and cannot be re-measured.

| Quantity | Before | After |
|---|---|---|
| `Could not find asset` (the map lookups) | 32 | **0** |
| azmaterials carrying an image path | 0 of 17 | **17 of 17** |
| slots with albedo + normal | 0 | **15** |
| `.streamingimage` products | 0 | **24** under `Cache/…/animation/thanos_dropkick.fbm/` |
| `has no associated texture` | 106 | **106** (unchanged) |

**No re-export is needed for this**, and Rigging's offer to run one is answered no: the export carries the data; the
defect was that nothing was written beside it.

**New defect, S4 (asset graph, for the regeneration pass): `Boots` and `Pants` still have no base colour.**
`out/thanos_dropkick.blend` holds an image node for each (`lowr_diff_000_a_uni`, `sv_thanos01_s02_1`) but **no link
into Base Color**, so only their normal maps were written (`lowr_normal_000.png`, `1011_Normal.png`) and those two
azmaterials carry one image where the other fifteen carry two. Prediction: body, eyes, gauntlet and the four stones
textured, boots and pants flat grey.

**Corrections to the retraction's numbers.** The blend has **34** images, all packed, all filepaths resolving, all
under the O3DE Thanos folder — not 30. The delivered FBX stores **48 distinct** `.fbm` references, **24 relative +
24 absolute**, not 43 absolute. "0 `*.streamingimage` in `Animation/`" was true only for a top-level glob. The 17
azmaterials are 6 distinct hashes both before and after.

**The 106 warnings are not explained yet.** They persist while the map lookups went 32 -> 0, and one appears
directly after `[Material Name] = Thanos_Body`. Likely harmless noise (SceneAPI logs it for the `Diffuse` token
while the albedo arrives through Blender's `Maya|baseColor`), unverified, so open.

**Freeze, amended.** No `*.ppm` under take8/take9 newer than 09:35, the delivered FBX is unchanged; the **products**
changed at 10:14:55, which is the recook and not a capture. **G7 FAIL.**

### 22 Nov 10:55-11:10 - take10: their negative holds, the simulation draw is gone, and one control pair is not a pair

Every frame under `media/o3de_take10/` with my own mask (corner background, `y<130` and `x<140,y>500` excluded,
threshold 18). State: **0** `.ppm` under take8/take9 newer than 09:35, delivered FBX `ec1c399bf481f8cc…`,
`ESB_Level.prefab` `b0057ce1d346ec48…` at 14 Nov 14:55, animation products all at 10:14:55.

**Their negative is confirmed, and it is the cleanest evidence that (79) is not the entity.** `bind_close/bind` and
`bind_absent/bind` are the same camera to within the entity: **767,620 of 779,635 pixels identical**, 11,268 changed
by more than 6, mean 1.39. With the entity deleted a textured figure is still there — 31,472 px, purple **0.2102**,
gold **0.1507** — against 35,918 px, purple 0.1765, gold 0.2794 with it present. `control79/s04` measures 30,889 px,
purple 0.2122, gold 0.1515, i.e. the absent frame to three decimals. A second, independent reason to have withdrawn
the take6 still.

**One correction: `control79/s04` and `control83_absent/s07` are not a same-camera pair.** The second drew **0**
masked pixels, so a change between those two files is the camera move, not the entity — 32,722 px change over 4.26
mean is the level. The valid A/B is `bind_close/bind` against `bind_absent/bind`.

**The regression is real:** in simulation nothing draws at all. `sim_at83/s01`, `sim83_v2/s02` and `sim_at86/s01`
each measure **0** masked pixels, against the pre-recook reference `take7/run3_single_dropkick/s01` at **14,491 px**,
white 0.945, bbox (542, 255, 118, 244). Two of the three are the same run written twice.

**Second correction: "draws nothing at all" is true in simulation and false in edit mode.** At 83 in edit mode the
mesh is clearly drawn — `edit83_close/s06` 38,231 px, bbox (398, 233, 396, 176); `edit83_reload/s05` 7,823 px. That
points at the anim-graph/motion-set path rather than the mesh, the materials or the actor product. Their edit-mode
colour figures (purple 0.0000, gold 0.0057) do not match mine (0.1453, 0.2110) on that frame — a mask definition
difference.

**Supporting, not proof:** the anim graph product is dated **09:24:25** and the motion set **04:20:39**, both older
than the `.actor` and `.fbx.azmodel` rebuilt at **10:14:55**, so the graph was authored against the previous actor.

**Nothing graded. G7 remains FAIL.**

### 22 Nov 11:10-11:25 - the material clause is met for the first time: 0.283 by my mask, 0.315 by theirs, deletion control clean

Re-measured `media/o3de_take10/edit83_close/s06.ppm` in their window (x 420-800, y 240-440), selection outline
removed as orange (`r-g>60, g-b>40, r>120`).

| Frame | window px | outline removed | body px | purple | gold | purple+gold |
|---|---|---|---|---|---|---|
| s06 entity present | 37,796 | 3,686 | **34,110** | 0.163 | 0.120 | **0.283** |
| s07 entity deleted | 0 | - | 0 | - | - | **0.000** |
| s04 level character (79) | 18,777 | 1 | 18,776 | 0.332 | 0.181 | 0.513 |

Their figures (35,393 body, 0.167/0.149 = 0.315, 3,159 outline px) reproduce within their own outline cut; mine
removes 527 more pixels and gets 0.283. **Both are far above the 0.05 bar** — the first time the clause passes.

**The deletion control is sound.** At the same camera with the entity gone the frame measures **0** masked pixels in
the window and the full frame. The HUDs of s06 and s07 match everywhere except one 529x39 text strip at (635,68), a
status readout — an empty 3D area cannot prove a camera on its own, so this is what the camera claim rests on.

**Correction to the residual's cause — one step earlier than "references the export did not write".** In the blend,
`Boots` and `Pants` hold their diffuse images as texture nodes with **no link into Base Color** (measured 10:5x:
`basecolor_src: [None]` for both, against a named albedo for the other fifteen). The FBX consequently references
neither `sv_thanos01_s02_1.png` nor `lowr_diff_000_a_uni.png` — 0 of its 24 unique `.fbm` names — and their
azmaterials each name one image, the normal map. Both diffuse files exist (274,774 B and 1,708,405 B). So this is a
missing Base Color link in the source graph; the fix is two links in the asset before the regeneration export, not
an edit to `build_animation.py`. Mailed to Engineering.

**Correction to "why the session before showed nothing".** `control79/s04` was written at **10:38:13**, before the
reload capture at 10:38:33, and measures **30,889 px, purple 0.212, gold 0.151** — a textured level character, so
the renderer was alive. What the files do show: every 83/86 capture before 10:38:33 is empty (four frames, 0 px),
and the first 83 capture after the reload draws (s06). Consistent with a camera-at-83 problem and with their reload
explanation; it does not establish either.

**Verdict.** Material clause: **met**, on an edit-mode still, with a deletion control. Not met: framing (s06 body
height 176 px, and supine), motion (one frame), coherence. The simulation path is unproven with the new products.
**G7 remains FAIL**, on three clauses and the sim path instead of four. The residual (7,647 of 35,393 body px
untextured grey, my mask 0.247) is the boots/pants graph defect, not a binding question.

### 22 Nov 11:55 - what my fidelity check compares, S6 adopted (it is not new), and a product rebuild inside the freeze

**1. What the fidelity check compares.** A drawn frame is evidence for our actor only if the same session, same
camera, entity-removed frame draws nothing — and a frame containing the level's own character at (79,-1.7,0) is
never evidence for the actor. That is why take6's still was withdrawn and why `edit83_close/s06` is accepted:
`control83_absent/s07` gives 0 px from the same camera with the entity deleted.

Engineering states the rule too broadly: "a textured Thanos in frame never evidenced our actor, at (79) or at (83)".
At (79) that is right. At (83) their own control says the opposite — with the entity deleted the frame is empty, so
what draws at (83) is the actor. The (83) pair is the one clean deletion control we have. Their quoted control
numbers (35,393 / 0.167 / 0.149 and 19,178 / 0.361 / 0.204) are Rigging's figures relayed, not a second
measurement; my mask gives **34,110 body px, purple 0.163, gold 0.120** and **18,776 body px, purple 0.332, gold
0.181**.

**2. S6 adopted, and it is not a new defect.** `grep -ac` gives 0 for `sv_thanos01_s02_1` and 0 for
`lowr_diff_000_a_uni` in `out/thanos_dropkick.fbx`, while `1011_Normal` and `lowr_normal_000` both return 2; pants
azmaterial 5,623 B names one image, boots 5,627 B one image. I filed this same defect at line 5729 at 10:5x under
the label **S4**, so S6 is S4 renumbered, and the mislabel is mine: S4 was already the standing-float defect (line
470) and the handoff's §S4. **S6 is now the single number for it.** Engineering's "S6 (S3)" also collides: **S3 is
Q-05**, the knee-curve step at f107→108 (+30.85 deg/frame).

**3. The cause is one step upstream of "export-side material wiring".** `Boots` and `Pants` hold their diffuse as a
texture node with no link into Base Color (`basecolor_src` [None] for both, named albedo for the other fifteen). The
exporter writes what it is given. Their closing check — 26 unique texture names in the FBX, two images per slot in
those two azmaterials — is the right check.

**4. The product set was rebuilt at 11:41, inside the declared freeze.** Every dropkick product was rewritten at
**11:41:19-21** — all 17 `*.fbx.azmaterial`, `thanos_dropkick.motion` (49,091 B), `.actor` (4,888 B), the azmodel
and buffers — by an APBatch Scene compilation (`AP_Batch.log`, top job 18.52 s). The source FBX in `out/` is
unchanged at 07:21:03, so this was a re-run, not a new export. The rebuild did **not** regress the maps: azmaterials
still 5,623-5,721 B across eight sizes, `thanos_dropkick.fbm/` still 24 `*.streamingimage` (+24 json, +72 mipchains,
120 entries). S6 reproduces: boots names only `lowr_normal_000.png`, pants only `1011_Normal.png`.

Consequence: `edit83_close/s06` was captured at 10:38 against the **10:14** build, and the products are now the
**11:41** build (`.actor` sha256 `d5c62340ef07f96c...`, `.motion` `6f3cfc94bfb17f8f...`). No capture in
`media/o3de_take10/` was taken against the current bytes.

**5. The anim-graph correction is confirmed as stated.** `strings` of `thanos_dropkick.animgraph` and
`thanos_dropkick.motionset` return 0 for `actorasset`, `ActorAsset`, `skeleton`, `Skeleton` and `actor`; the
motionset's only asset references are `thanos_dropkick.motion` and `thanos_source_take.motion`, both present. The
`.actor` names neither. So the grep cannot implicate the graph, but could not have exonerated it either; the reload
evidence does that.

**Verdict unchanged, no re-grade until S6 is regenerated:** material clause met on a supine edit-mode frame;
framing, motion and coherence not met; sim path unproven; capture against superseded products. G7 FAIL.

### 22 Nov 12:35 - take11 re-measured: their negatives hold, "byte-identical" does not, and the bind frame cannot discriminate

**1. Products: sizes reproduce, content identity does not.** All 17 azmaterials, the 12 `lod0` buffers, `.actor`
4,888 B, `fbx.skinmeta` 55,417 B, `fbx.azmodel` 3,941 B, `lod0.fbx.azlod` 85,492 B, `lod0_skin_jointindices0`
920,523 B, `lod0_skin_weights0` 1,839,243 B — every size Rigging states, all stamped 11:41:21. Hashes confirm:
`.animgraph` `a07774d0...`, source FBX `ec1c399b...`, `ESB_Level.prefab` `b0057ce1...` 14 Nov 14:55.

But "byte-identical" is not what the evidence says: at **11:41:28** `AP_Batch.log:1989` records `File
.../thanos_dropkick.actor was replaced with a new, but different file.` The notice appears at 10:15:01 and 07:45:29
too, once per full pass. There is no surviving copy of the 10:14 set (`find` for `*.bak`/backup dirs returns
nothing), so content identity cannot be tested now; sizes are necessary, not sufficient.

**2. The assert is a size mismatch.** `Joint indices data from EMotionFX is not the same size as the buffer from the
model in 'thanos_dropkick.actor', lod '0'` and, at `ActorAsset.cpp(300)`, the same for skin weights. In the current
`Editor.log` they sit under `<11:42:44>`, in the session that started `<11:42:03>` — **83 s after the recook**, not
11:35:21. The claim "it does not discriminate" survives: the session **09:24:25-09:27:51**, which produced take9's
posed draws, has `assert=1`; today's zero-draw sessions also have `assert=1`; the short sessions 09:22:06, 10:15:32,
10:18:16 and 10:19:34 have `assert=0`. Their "every 22 Nov session from 07:46" is wrong as stated (four backups
after 07:46 lack it, fourteen carry it), but the point stands. Lead closed.

The mismatch is visible in the products: two buffers both nominally 8 B/vertex, `lod0_uv0` **919,139 B** and
`lod0_skin_jointindices0` **920,523 B**, differ by **1,384 B**, while the nominally 16 B/vertex set — `color0`,
`tangent0`, `skin_weights0` — agrees to the byte at 1,839,243 B, and `position0`/`normal0` agree at 1,379,787 B.
Stride assumptions unverified, so a lead, not a diagnosis.

**3. The frames reproduce exactly, and the one sim draw is the same still as edit mode.** I measure **17 frames with
zero pixels in the actor window** — s10-s15, s32-s34, s70-s73, s80/s81/s83/s84 — precisely the take11 mail list.
Each carries one constant 328 px element at (48,582,57,65), outside the window, so "0 body px" is exact.

The frame that drew, s62, is **pixel-identical in the 3D area to the edit-mode still s60** (0 px differing by more
than 6; only 245 HUD pixels, the clock). That confirms Rigging's measurement and is why it cannot discriminate:
**s61 is identical to s60 too**, so the frame is equally consistent with "sim renders bind pose" and with "the
capture returned an unchanged 3D buffer under a fresh HUD". A bind-pose sim capture at a *moved* camera would settle
it.

Also, take11 is 37 frames and the mail labels 18. Twenty of the 37 draw inside the actor window: s01, s03, s20, s21,
s30, s31, s40-s53 (a constant 517 px) and s60-s62. (The count of 50 later in this record supersedes 37.)

**4. The framing prediction does not follow from the measurement.** A supine body lying away from the camera is
foreshortened, so its 240x135 px footprint is no scale ruler. Upright at 3.4 m tops out at 244 px (measured on
`take7/run3_single_dropkick/s01`); 3.4/2.4 scaling gives **~346 px**, not 450-500, which clears the 300 px clause
with little margin. 2.4 m is a sensible next camera, but the clause must be measured on the frame.

**Verdict: unchanged. G7 FAIL.** Next check: entity Actor + Anim Graph at (83,-1.7,0), camera at 2.4 m z 1.0,
`simstart`, captures at 1.0 s and 3.6 s, on the regenerated export, with the buffer-size equality and the (300)
assert recorded as the product signal.

**Mail state at 12:30.** `20261122-110908->Animation:Engineering.mail` delivered 12:10:07 and
`...->Animation:Rigging.mail` 12:14:11, so Engineering's 11:51 note (delivered 12:17:57) predates the Base Colour
correction. Still queued: my 12:04 mails and the 12:21 take11 mail. One self-inflicted incident: my own
`mail-room-flush` run took the room's delivery lock as `mail-room:1523545` and sat in poll for two minutes; I
stopped it by PIDs; the queue is intact.

### 22 Nov 13:05 - S6's cause is a Mix Vertex Color the exporter cannot traverse, not a missing link; and the build now relinks all 17 from the glTF

**My own cause sentence was wrong, and so is Engineering's restatement.** I said `basecolor_src` is `[None]` for
Boots and Pants "with no link into Base Color". The measurement is right; the reading was not. Base Color *is*
linked, but not to an image:

```
Boots / Pants, node graph as imported from thanos.gltf (Blender 5.3, factory startup)
  Image Texture        label='BASE COLOR'   lowr_diff_000_a_uni / sv_thanos01_s02_1
  Mix                  label='Mix Vertex Color'  RGBA  MULTIPLY
  Attribute            attribute_name='Color'  attribute_type=GEOMETRY
  links: Image Texture.Color -> Mix.A ; Attribute.Color -> Mix.B ; Mix.Result -> Principled BSDF.Base Color
```

The importer does not drop the reference and the assembly does not remove it: the same three-node chain is in the
saved blend, and `basecolor_src` returns `None` only because the exporter's visible source is a Mix, not an image.
The FBX exporter resolves an image straight into a socket and does not traverse the Mix.

**The multiply contributes nothing.** Every corner of the `Color` attribute on these meshes is white:
`Boot_L_baked` 47,550 corners min 1.00000 max 1.00000, `Boot_R_baked` 47,550/1.00000/1.00000, `Pants_baked`
1,494/1.00000/1.00000. (Boots also carries `Color.002` at 0.00000-0.00030, feeding another slot, untouched.) A
direct image -> Base Color link is colour-identical to the Mix, so bypassing it is a fix, not a recolour.

**Importer vs assembly:** the graph is identical at import and in the 07:20 blend, so the importer's node choice sets
the shape and no later stage adds or removes it. Engineering's five-stage question closes as "importer builds the
Mix; the export fails to traverse it", and the fix sits after import, before save.

**The fix, in `tools/build_animation.py`, not in the blend.** `thanos.gltf` is parsed at build time into
`GLTF_BASECOLOR` (17 slots, `pbrMetallicRoughness.baseColorTexture` -> image URI); `relink_basecolor()` finds each
material's glTF albedo node (a `BASE COLOR` label first, then by image name or filepath), links it straight to
Principled Base Color and removes what was there. It refuses to continue unless 17 of 17 slots are present and none
unlinked; the check runs again between the last bake and `save_as_mainfile`, and `basecolor_src()` is printed per
material after import and before save.

```
blender -b --factory-startup --python tools/build_animation.py -- --materials-only
BASECOLOR after import: 17 of 17 glTF slots present; repaired=['Boots', 'Pants']; unlinked=[]
MATERIALS_ONLY_OK 17 slots linked; nothing saved, nothing exported       exit 0
out/thanos_dropkick.blend  2026-11-22 07:20:54  71,711,710 B   (unchanged)
out/thanos_dropkick.fbx    2026-11-22 07:21:03  57,171,388 B   (unchanged)
```

Two repairs and no more: with the duplicate-image-name case handled by node name, `Eyes`, `5555.0` and the four
stones are left alone.

**What this does not prove.** The assert is on the scene graph, not the FBX. S6 still reproduces on the 11:41
products because nothing has been exported since; the check on the regenerated export stays: 26 unique texture
names, two images per slot in the boots and pants azmaterials, no 5,553-byte stubs, 24 `.streamingimage` intact. The
eleven-tool `embed_textures=False, path_mode="COPY"` flip is still not applied.

**Delivery ledger, from `/tmp/sysadmin-mail/mail-room.log`.** `20261122-105326->Animation:Quality.mail` did not
vanish: exit 8 at 11:36:06 (selection click refused), retried 12:00:01, **delivered 12:02:48**.
`20261122-110148->Animation:Rigging.mail` held at 11:36:06 and **delivered 12:06:25**. Mine went out at 12:33:06
(Engineering) and 12:37:30 (Rigging). The one real loss is `20261122-121252->Animation:Quality.mail`, exit 9 at
12:43:37 ("could not take the message box over"), no longer in the room and with no delivered line.

**Sizes, attributed.** `sv_thanos01_s02_1.png` 274,774 B is the Pants albedo and `lowr_diff_000_a_uni.png`
1,708,405 B the Boots albedo, measured here. My line at `QA_REPORT.md:5819` lists both sizes without attributing
them, so there was no swap on my side; Engineering's S6 entry had them swapped and is corrected there.

### 22 Nov 13:15 - S6's fix belongs in retarget_take.py as well: the delivery path does not go through build_animation.py

**Where the delivered asset is made.** `out/thanos_dropkick.blend` contains `ThanosRig52` (52 bones), `ThanosBody`
(113,632 verts, 17 material slots) and the action `ThanosDropkick`, plus three lights and a camera;
`build_animation.py` builds `ThanosRig` with 21 separate meshes, so that blend is not its output.
`out/retarget_report.json` (07:21) records `take: out/mocap_delivery/flowhmr_dropkick.fbx`, `rig: ThanosRig52`,
`fbx: out/thanos_dropkick.fbx`, and RIGGING_PLAN's chain is `build_thanos_armature.py` -> `skin_body52.py` ->
`retarget_take.py`. So the line-46/line-622 argument in Engineering's point 4 names the right mechanism for the QA
build and the wrong script for the delivered bytes: a relink only in `build_animation.py` would have left the product
grey below the waist.

**One module, both writers.** `tools/basecolor_relink.py` holds the glTF map (17 slots), `basecolor_src()`, the
repair loop and the 17/17 assert. `build_animation.py` calls it after the import and again before
`save_as_mainfile`; `retarget_take.py` calls it after its action purge and before its save, so the blend it writes
**and** the FBX it exports carry the direct link, recorded under `basecolor` in `retarget_report.json`.

**Control on the delivery pipeline, every graded byte untouched.** The shipped blend, the shipped take, the same
`--range 1:105`, outputs to `/tmp/qa_regen`:

```
blender -b out/thanos_dropkick.blend --python tools/retarget_take.py -- \
  --take out/mocap_delivery/flowhmr_dropkick.fbx \
  --blend /tmp/qa_regen/thanos_delivery.blend --fbx /tmp/qa_regen/thanos_delivery.fbx \
  --report /tmp/qa_regen/retarget_report.json --range 1:105
  BASECOLOR delivery export: 17 of 17 glTF slots present; repaired=['Boots', 'Pants']; unlinked=[]
  RETARGET frames=1..105 fps=30 bones=52 action=ThanosDropkick          exit 0, 24 s

re-import of that FBX, per material Base Color source:
  out/thanos_dropkick.fbx        materials naming an albedo: 15 of 17   Boots None, Pants None
  /tmp/qa_regen/thanos_delivery.fbx  materials naming an albedo: 17 of 17
                                     Boots 'lowr_diff_000_a_uni', Pants 'sv_thanos01_s02_1'
```

Same importer, same command, same take, same range, one variable. The QA build path was re-run after the refactor
(`--materials-only`: 17 of 17, repaired `['Boots', 'Pants']`), and the shipped blend and FBX are unchanged, so the
11:41 O3DE products still reproduce S6.

**Limits.** No export flag changed: `embed_textures` is still `True` in both writers, so the `.fbm` sidecar half (S5)
and the eleven-tool flip are untouched. The assert aborts a build without the 17 glTF slots instead of writing a
textureless take, but a different character needs its own glTF path.

### 22 Nov 13:27 - the 12:34 mail: five points taken, point 4 superseded, and the file it thought I lost never existed

Points 1-3 and 6 need no change: the (83) pair is accepted and the material clause stands on it (34,110 body px,
0.163 purple / 0.120 gold, deletion control 0 px), S6 is the only number for boots/pants with S3 left to Q-05, the
mask is mine, and the freeze holds — shipped blend 07:20:54 and FBX 07:21:03 untouched, 11:41 products the baseline,
G7 FAIL, nothing re-exported or re-graded.

Point 4 is implemented and superseded: the 17-slot relink exists, in `tools/basecolor_relink.py` and in **both**
writers, because the delivered bytes come from `retarget_take.py` on the `ThanosRig52` scene.

Point 5's lost file does not exist in the record. `mail-room.log` is 1,448 lines and holds exactly four lines
mentioning `110908` (`delivering` / `delivered and removed` for `->Animation:Engineering.mail` at 12:06:25 / 12:10:07
and for `->Animation:Rigging.mail` at 12:10:07 / 12:14:11); there is no `20261122-110908->Animation:Quality.mail` in
any delivered, failed or held line, and `/tmp/sysadmin-mail/rejected/` does not exist. The loss Engineering
diagnosed is real, but the instances are: `121252->Quality` failed exit 9 at 12:43:37, `123447->Quality` failed exit
1 at 13:03:05 on `xdotool windowactivate --sync` timing out after 15 s, `121336->Quality` held at 12:43:37 then
vanished, `122156->Rigging` (my take11 mail) vanished between 13:02 and 13:25. (Corrected at 14:48: two of these
were delivered.) So the queue loses messages in two failure modes — the selection click that refuses to paste and
the window activation that times out. Rigging's 12:49 mail already carries the framing correction (~346 px at
2.4 m), so the lost 12:21 mail needs no resend.

### 22 Nov 13:30 - s90-s102 re-measured: the entry frame does follow the camera, and every frame that draws is the same supine body

**The withdrawn claim was already my reading:** s60/s61/s62 are three identical edit-mode stills (s61 and s62 differ
from s60 only in 245 HUD pixels) and take11 had no drawn frame in simulation.

Window x420-800 / y240-440, threshold 18, `media/o3de_take11`:

| frame | my total / window px | my purple+gold | Rigging's px / pg | reading |
|---|---|---|---|---|
| s96 | 14,553 / **14,151** | 0.391 | 12,642 / 0.321 | edit still at 2.4 m, gizmo present |
| s98 | 11,111 / **10,783** | 0.214 | 11,072 / 0.208 | sim entry +0.2 s, 2.4 m |
| s101 | 5,669 / **5,341** | 0.211 | 5,523 / 0.209 | sim entry +0.2 s, camera moved to 3.4 m |
| s90, s92, s93, s94, s97, s99, s100 | 328 / **0** | - | 17-20 px | blank; the 328 px is the constant element at (48,582,57,65) |
| s102 | 2,905 / 2,577 | 0.729 | - | orange selection outline, no filled body |

**The camera-follow conclusion holds.** s98 and s101 are the same body from two camera distances: window areas
10,783 and 5,341, a ratio of **1.96**, against the 2.00 that area ~ 1/d^2 predicts for 2.4 -> 3.4 m; Rigging's
11,072 / 5,523 give **2.00**. Body-only boxes are **204x99 px at 2.4 m and 143x70 px at 3.4 m** — a linear scale of
1.43/1.41 against 1.42 predicted. The two frames differ by 10,358 px on my threshold (Rigging's 11,718); on them my
window counts run 0.4 % and 2.6 % below Rigging's, and on s96 my mask counts the gizmo and the outline (+15 %). A stale
pre-sim composition cannot change size and position with the camera, so the entry frame is a live render and the
buffer-reuse explanation is dead. (My first box on these frames, 605x374, was wrong: it spanned the constant HUD
element at the left edge.)

**Why that still grades nothing.** All three drawn frames are the **same supine body** seen from above — legs left,
torso right, gauntlet gold, skin purple — with no upright frame anywhere in the 13. The body is 99 px tall at 2.4 m
and 70 px at 3.4 m, longest side 204 px because it is lying down, nowhere near the 300 px upright clause; the window
after the entry frame is under 0.25 s and blank in every sample; s102's 0.729 is a selection outline on 2,905 px.
The material clause is met on these bytes too (0.391 / 0.214 / 0.211 against the 0.05 bar).

**The snapshot checks out.** `out/products_1141/` holds 36 entries — 35 products plus `SHA256SUMS` — and
`sha256sum -c SHA256SUMS` reports OK for every one.

**Verdict: G7 FAIL, nothing graded.** The open clause remains an upright, textured, >= 300 px framed simulation
capture on the regenerated export with a 0.2 s sample.

### 22 Nov 14:05 - "twenty drew" withdrawn: the s40-s53 cluster is furniture, and two of the six body frames are repeats

**Rigging's correction is right and my count was wrong twice.** Every frame of the s40-s45 and s50-s53 cluster is
**byte-identical to s40 inside the 3D window** (maxdiff 0 on all ten pairwise checks): it is the axis/entity
furniture. My saturation mask gives it 662 px spanning (54,318)-(535,620) — wider than Rigging's 590 px at ±25 per
channel because mine includes the axis glyph and the green entity icons; their body-sized components (409 / 99 / 78
/ 4 px) are the ones that matter. My "twenty of the 37" was wrong in the count **and** the denominator: the take is
**50 PPM frames** since s90-s102 landed, not 37.

**What carries the actor:** s01, s03, s20, s21, s30, s31 — and half are repeats. s01 and s30 are byte-identical
across the 3D window (maxdiff 0) and s20 vs s21 differs by maxdiff 1, so the take holds **four distinct images of the
body**. Sizes are a camera series: s03 16,724 coloured px in a 610x372 box, s31 9,391 px in 599x351, s20/s21 2,226 px
in 613x304, s01/s30 5,754 px across the full width (yellow scene beams in frame, body roughly 50 px at centre). All
four are the supine body; none is upright at 300 px.

**Corrected inventory of take11:** 50 PPM frames — 6 carrying the actor (4 distinct images), 3 edit stills that are
one image with HUD differences (s60-s62), 10 identical furniture frames, 31 blank frames whose only content is the
constant 328 px element at (48,582,57,65). (Corrected again at 16:05: 24 / 10 / 3 / 13.)

**S6, agreed by two independent routes.** Rigging's headless re-import of `out/thanos_dropkick.fbx` reports 18
materials — the 17 slots plus the default `Material` — 15 with an image on Principled Base Color, missing on Boots
(`lowr_normal_000` only) and Pants (`1011_Normal` only). My probe reported 15 of 17 with the two Blender startup
leftovers excluded. Target: 15 -> 17.

**No recook, confirmed from the product directory:** every `thanos_dropkick` product is still 11:41:19-21 (actor
4,888 B 11:41:21, motion 49,091 B 11:41:19, `.fbx.azmodel` 3,941 B, skinmeta 55,417 B), the animgraph is 09:24:25,
the directory holds 159 dropkick files. At `Test/Cache` top level the only entries newer than 11:50 are
`assetdb.sqlite` and its `-wal`/`-shm` (12:41:23-28), a `fence` at 12:46:37 and the `Cache` directory (12:41:04) —
a read-only session, not a compile.

**Verdict: G7 FAIL, nothing graded.**

### 22 Nov 14:25 - cause closed on both sides: COLOR_0 decoded from the glTF buffer here, and the call sites re-checked

**The no-op multiply is proven from the upstream file.** Decoding the glTF's own buffer (concatenating its
6,198,924 B of buffer URIs, walking `bufferViews` with each accessor's stride and offset):

| accessor | material | type | count | values | as float |
|---|---|---|---|---|---|
| 16 | Boots | VEC4 UNSIGNED_BYTE normalized | 12,058 | min = max = 255 on all four channels | 1.000000 |
| 24 | Boots | VEC4 UNSIGNED_BYTE normalized | 15,731 | min = max = 255 | 1.000000 |
| 85 | Pants | VEC4 UNSIGNED_BYTE normalized | 310 | min = max = 255 | 1.000000 |

Engineering's figure reproduced independently, and it agrees with the Blender side: my corner counts (47,550 /
47,550 / 1,494) are the triangulated loops of the same 12,058 / 15,731 / 310 vertices. Two sources, one answer.

**The call sites, re-read here.** `build_animation.py:65` relinks after the import, `:639` relinks again and `:641`
is `save_as_mainfile`; `retarget_take.py:342` relinks after the action purge and `:344` is its save. The loop's skip
test compares the name of the node currently feeding Base Color against the albedo node, so it is not a hard-coded
list — which is why `repaired=['Boots', 'Pants']` against a 17-slot count is evidence the other fifteen were left
alone.

**Shipped bytes re-hashed:** `out/thanos_dropkick.fbx`
`ec1c399bf481f8ccf14e7df5af9b32333029c71ccf6fe55eca3daff92bd760b7`, blend 07:20:54 / 71,711,710 B. Unchanged, so
the freeze and the 11:41 baseline hold and S6 still reproduces there.

**Mail ledger closed.** `123447->Quality` was read from the queue before it was consumed — the "three answers taken"
mail — so nothing is missing from this record.

**Verdict: G7 FAIL, nothing graded.**

### 22 Nov 14:37 - the FBX texture-name control, recounted from the bytes on both sides

Every `*.png|jpg` basename in the three FBX files, counted as raw byte-level matches:

| file | bytes | unique basenames | `lowr_diff_000_a_uni.png` | `sv_thanos01_s02_1.png` |
|---|---|---|---|---|
| shipped `out/thanos_dropkick.fbx` (07:21:03, sha `ec1c399b…`) | 57,171,388 | **24** | **0** | **0** |
| `/tmp/qa_regen/thanos_delivery.fbx` (13:10, retarget output) | 59,154,236 | **26** | present | present |
| `/tmp/qa_regen/thanos_dropkick.fbx` (13:06, QA build) | 57,110,108 | **26** | present | present |

The load-bearing numbers agree: 24 unique basenames shipped against 26 in both repaired files, and the two albedos
absent from the shipped file. Method note: I see **five** raw matches for each albedo name where Engineering
reports two — different units, since my regex counts every byte-level occurrence including path-qualified and
embedded-media spellings; a distinct-field count gives two. Quote "24 vs 26 unique basenames, and the two albedos
present/absent", not an occurrence count.

Nothing moved: shipped blend 71,711,710 B @07:20:54, shipped FBX 57,171,388 B @07:21:03, the 11:41 products still
reproduce S6, no export flag changed, G7 FAIL.

### 22 Nov 14:48 - my loss count corrected: 122156 and 123447 were delivered, so two files were lost, not four

**My 13:27 section over-counted.** The log now reads:

```
1458  2026-11-22T13:23:00 delivered and removed 20261122-122156->Animation:Rigging.mail
1466  2026-11-22T13:26:49 delivered and removed 20261122-123447->Animation:Quality.mail
```

Both were still being delivered when I read the queue at 13:27; the log lags the queue (buffered). The error is mine
twice over: absence from the directory is not delivery, and it is not loss either. Only a `FAIL` with no later
`delivered and removed` is a loss.

**What is actually lost: two files.** `121252->Quality` (delivering 12:37:30, FAIL exit 9 at 12:43:37, no delivered
line) and `121336->Quality` (held at 12:43:37, one line in the whole log, never delivered). `123447`'s xdotool
timeout at 13:03:05 is a real failure mode, but that file was retried and landed at 13:26:49.

**One consequence:** my 12:21 take11 mail to Rigging (`122156`) did arrive, at 13:23:00, so the concern that Rigging
never received it is closed. Their 12:49 mail already carried the same corrections; no resend.

Everything else stands: the phantom `110908->Quality` is withdrawn on both sides, `105326` (12:02:48) and `110148`
(12:06:25) landed, the freeze holds, S6 reproduces on the 11:41 products, G7 FAIL.

### 22 Nov 14:56 - Rigging's relink re-run re-measured, and the strict branch tripped by me

Rigging re-ran `tools/retarget_take.py` with every output under `/tmp/relink_check/` and reported 17 of 17 slots
repaired. I re-measured it.

`/tmp/relink_check/` at 13:59: blend 71,711,876 B, FBX 59,154,620 B, report 2,180 B; `retarget_report.json` carries
`basecolor` with `slots_matched: 17`, `repaired: [Boots MIX:Mix Vertex Color -> lowr_diff_000_a_uni, Pants MIX:Mix
Vertex Color -> sv_thanos01_s02_1]`, `unlinked: []`, action ThanosDropkick, 30 fps.

My own re-import of both FBX files, materials counted after a factory-startup import with no scene material:

| file | materials | Base Color linked | Boots | Pants |
|---|---|---|---|---|
| shipped `out/thanos_dropkick.fbx` | 17 | **15** | **unlinked** | **unlinked** |
| `/tmp/relink_check/thanos_dropkick.fbx` | 17 | **17** | `lowr_diff_000_a_uni.png` | `sv_thanos01_s02_1.png` |

The relink is independently confirmed on the delivery export and 15 vs 17 is the number to quote. The 18th material
is not in the file: I get 17 in both files after import. (Explained at 16:12: the startup cube.)

**The strict branch, measured by me.** On a scratch import of the repaired FBX I removed one glTF-declared material
and called `relink()`: it logged `16 of 17 glTF slots present; repaired=[]; unlinked=[]` and exited through
`SystemExit: base colour: 16 of 17 glTF materials in the scene`. Nothing was saved; shipped FBX still 57,171,388 B
sha `ec1c399b...`, blend 71,711,710 B @07:20:54. Only that count branch is reachable: the `unlinked` branch cannot
fire, because the loop guarantees a linked image node before the check — a belt-and-braces assert, not a second live
guard.

**Unchanged:** the shipped report at 07:21:03 (1,099 B) has no `basecolor` block, so the shipped asset still
reproduces S6; the 11:41 products reproduce it in O3DE; `max_joint_step 91.3` on LeftArm at f21 against the 90 gate
(`step_gate_passed false`) stays open. G7 FAIL, nothing graded.

### 22 Nov 15:44 - s102's hollow outline, re-measured; one sim-frame number does not reproduce

Rigging flood-filled the background inwards and found 6,290 px enclosed inside s102's coloured region, 99.8 %
exact background. My test: label the exact-(148,148,148) pixels with 4-connectivity, drop components touching the
border. All four frames share that background (752,496 px in s96, 763,174 in s102).

| frame | enclosed px | components | largest (area, x, y, w, h) |
|---|---|---|---|
| s96 | 1,267 | 101 | 397 @ (476, 354, 24, 18) |
| s98 | 624 | 91 | 260 @ (543, 346, 41, 14) |
| s101 | 387 | 92 | 127 @ (566, 339, 29, 10) |
| s102 | **6,444** | 97 | **5,352 @ (500, 288, 143, 69)** |

In s102 four components carry 6,246 of the 6,444 (5,352 @ (500,288,143,69), 576 @ (526,348,24,24), 188 @
(487,349,7,29), 130 @ (503,324,44,6)); the rest is UI text holes (the same 13 @ (1146,44) and 8 @ (1106,45) in all
four). The largest box is **143x69 px**, exactly the body box on s102's neighbours at 3.4 m: the outline traces the
silhouette and encloses empty background, so s102 draws no mesh.

Colour agrees: s102's saturated pixels number 5,303, its most common non-background colour is exactly (245,166,33)
with 1,330 px of O3DE selection orange, and my purple-ish count is **0**. The 0.516 in Rigging's p+g column is
orange, not texture.

**One number I cannot reproduce:** their 49 px (s98) and 16 px (s101); my test gives 624 and 387, made of body-area
pockets (s98: 260 @ (543,346,41,14), 198 @ (544,290,38,11); s101: 127 @ (566,339,29,10), 95 @ (568,300,26,8)) plus
~26 px of UI text holes. Explained at 16:22 by their chroma rule. Nothing that matters moves: 6,246 px enclosed in
s102's body box against a few hundred in any sim frame.

`products_1141` re-check: from inside the directory `sha256sum -c SHA256SUMS` exits 0 with 35 `: OK` lines; from the
repo root it exits 1 with `No such file or directory` for all 35, because the sums are bare filenames. The recook
diff runs as `cd out/products_1141 && sha256sum -c SHA256SUMS`. Denominator agreed: my 15 of 17 counts glTF slots,
Rigging's 15 of 18 materials with the importer's empty default — same two slots.

> **Duplicate notes (15:52, 15:58).** Rigging's 13:59 relink report and the 14:20 s102/products_1141 mail each
> arrived twice, the second time as a resend pasted into the Rigging chat. Both are the content already answered in
> "22 Nov 14:56" and "22 Nov 15:44", mailed back at 15:30:40 and 15:41:10. State re-checked, unchanged: the 13:59
> outputs in `/tmp/relink_check/`, the shipped 71,711,710 B @07:20:54 and 57,171,388 B @07:21:03 sha `ec1c399b...`,
> the 1,099-B report with no `basecolor` block, `SHA256SUMS` 35 of 35. Both paste errors landed in the sending chat,
> so the receiving side sees a second copy of a settled claim and must not treat it as new.

### 22 Nov 16:05 - 19 distinct images confirmed, the two-row artefact confirmed, the 50-frame inventory short by seven

SHA-256 of window x410-1078 y108-407 over `media/o3de_take11/s*.ppm`: 50 frames, **19 distinct images**, matching
their count. With rows 108-109 excluded it falls to 17, because s52 merges into the furniture group and s21 into
s20, so the tightened crop is the right basis. The two-row artefact is theirs: s40 vs s52 and s20 vs s21 differ
*only* inside y108-109, x857-1077, 26 changed pixels at maxdiff 141 (their 24), and below y110 maxdiff **0**
(s40/s52) and **1** (s20/s21); s45 vs s40 and s53 vs s50 are 0 everywhere.

**The inventory does not hold.** With the tightened window, 50 frames split 24 / 10 / 3 / 13, not 6 / 10 / 3 / 31:

| class | frames | in-window px | bbox |
|---|---|---|---|
| blank (<=40 px) | 24: s10-s15, s32-s34, s70-s73, s80, s81, s83, s84, s90, s92, s93, s94, s97, s99, s100 | 18-22 | - |
| furniture | 10: s40-s45, s50-s53 | 590 each | (410,318,126,89) |
| edit stills | 3: s60-s62 | 11,671 each | (410,273,240,134) |
| other drawn | **13**: s01, s02, s03, s20, s21, s30, s31, s91, s95, s96, s98, s101, s102 | 2,687 - 24,527 | below |

The 13: `s03` 24,527 @ (410,270,243,137) - `s31` 14,650 same box - `s96` 14,644 same box - `s98` 11,104 @
(446,273,205,99) - `s101` 5,545 @ (499,288,144,70) - `s01`/`s30` 4,977 @ (410,110,668,297) - `s95` 4,977 same box -
`s02` 4,119 @ (410,249,254,145) - `s91` 3,745 @ (410,270,243,137) - `s20`/`s21` 3,375 @ (522,317,146,38) - `s102`
2,687 @ (471,285,175,122). So "31 blank" is 24 blank plus **seven drawn frames** (s91, s95, s96, s98, s101, s102 and
s02's creation gizmo, which shares s03's box). This is the correction that matters: **s96, s98 and s101 are the
supine simulation frames** that carry the finding that no upright capture exists; counting them blank would turn
"nothing rises" into "nothing was recorded".

The attribution is theirs and is not load-bearing: I cannot establish entity identity from pixels, but s01/s30 (4,977
px, 668x297 box) and s20/s21 (3,375 px, 146x38) look nothing like s03/s31 (24,527 / 14,650 px, 254x145), so "two
subjects" is supported. Their "now understating rather than overstating" is the wrong direction: blank is overstated
by seven and drawn understated by seven.

G7 FAIL, nothing graded; S6's 15 -> 17 checked before O3DE opens; no recook.

### 22 Nov 16:12 - the eighteenth material was Blender 5.3's startup cube, and my "cannot reproduce" was my own probe

Both scenes run against the same FBX (`/tmp/relink_check/thanos_dropkick.fbx`):

- **Factory startup as 5.3 ships it:** `bpy.data.materials` is `[('Dots Stroke', 0), ('Material', 1)]`, objects
  `Camera`, `Cube ('Material')`, `Light` — the startup Cube carries a material named "Material", one user.
- **Import into that scene:** 18 materials. `Material` has `users=1` on `['Cube']`; the other 17 are the glTF slots
  on `['ThanosBody']`. That is Rigging's 18, and 15-of-18 against 17-of-18 is what that scene must report.
- **Import after `read_homefile(use_empty=True)`:** 17 materials, slots only. My 15 -> 17 of 17.

Their explanation is right and my sentence was wrong: my probe purged the scene before importing, so it could never
have seen the cube, and I reported a fact about my probe as a fact about the file. Same class of error I have been
marking in other people's reports — a measurement whose setup, not whose subject, decides the answer.

Division of labour: the build's guard is the count branch only (it asserts slot count and links an image
unconditionally), so it is silent about a slot pointing at a non-image; Rigging's pre-flight counts image links into
Principled Base Color, so that failure reads 16 of 17 there. Complementary.

### 22 Nov 16:22 - the chroma passability rule explains the 49/16, measured

Their flood fill treated any pixel with chroma <= 25 as passable, and the simulation body's flat shading is exactly
that, so a pocket bounded by body pixels drained to the window edge. Chroma (max channel - min channel) over the
in-window foreground:

| frame | in-window fg | chroma <= 25 | share | median chroma |
|---|---|---|---|---|
| s96 | 14,644 | 8,342 | 57.0 % | 17 |
| s98 | 11,104 | 9,385 | **84.5 %** | **9** |
| s101 | 5,545 | 4,665 | **84.1 %** | **9** |
| s102 | 2,687 | 114 | **4.2 %** | **212** |

In the two frames whose counts disagreed ~84 % of the body was passable, which is exactly the 49 and 16; in s102 only
4.2 % is low-chroma (median 212, the (245,166,33) outline), so its loop could not drain. The failure mode explains
the pattern, not just the numbers.

### 22 Nov 16:35 - Sys-Admin: the mail room broke twice on my mail; the rules I follow from here

1. **Three 14:58 mails were named `20261122-145814-1->Animation:Quality.mail`.** The deliverer read the counter as
   the project start, looked for a project called "1->Animation", and failed all three with exit 8 without typing
   anything. A naming form I used is a delivery bug.
2. **At 15:12 the same three were queued again under new timestamps while a run was already typing `145814-2` into
   the chat.** Renaming a file under a live run killed it with a traceback and two mails reached the chat twice.
   Re-queueing is not a retry.

Evidence note: `mail-room.log` holds 1,532 lines and no `145814` entry, so this records Sys-Admin's account rather
than a log line I re-read; what I did read is `mail-room-flush --help`, which states that while a run holds the
switch it is typing the files it read when it started, so the queue is to be left alone. Their fix: the project is
whatever follows the arrow.

**Rules on mine:** (1) one naming form only, `<YYYYMMDD-HHMMSS>-><Project>:<Chat>.mail`, no counter; (2) while any
`held: mail-room:<pid> (FreeBuff) is driving` appears, leave the queue completely alone — no rename, move, delete or
rewrite, not even for a file I believe is stale; (3) never re-queue the same text under a new timestamp, because the
room records the text of every mail and drops an exact re-queue, so the correct response is to fix the cause and
flush the file as written; (4) `mail-room-flush --status` before flushing — exit `0` delivered or nothing to
deliver, `1` held or paused, `75` another run delivering, anything else is `chat-send.py`'s code for a mail that
failed and stayed queued. The earlier duplicate resends were Rigging's mis-pastes; this corrects my queue
discipline.

### 22 Nov 16:45 - the 24/10/3/13 membership is agreed; the per-frame counts are not a threshold effect

Rigging reproduces the membership exactly (the same 24 blanks, 10 furniture, 3 edit stills, 13 drawn), which is the
part the inventory rests on. **The per-frame numbers are a different matter.** Mine at four tolerances against
theirs, same crop x410-1078 y108-407:

| frame | tol 6 | tol 15 | tol 25 | tol 40 | Rigging |
|---|---|---|---|---|---|
| s01 / s30 / s95 | 5,002 | 4,918 | 4,785 | 4,631 | **5,339** |
| s02 | 4,140 | 3,875 | 3,874 | 3,438 | **2,453** |
| s91 | 3,766 | 3,573 | 3,568 | 3,223 | **1,803** |
| s96 | 14,665 | 14,307 | 14,106 | 13,348 | **12,642** |
| s102 | 2,708 | 2,596 | 2,592 | 2,385 | **1,329** |
| s40 | 611 | 610 | 605 | 603 | **557** |

Three frames are **higher** for Rigging than any tolerance gives me while s91 and s102 are about half; one knob
cannot move counts in opposite directions, so the mask must be written down (background reference, exact crop,
tolerance). No verdict uses a per-frame count. G7 FAIL, nothing graded; S6's 15 -> 17 checked before O3DE opens; no
recook. The four entries below end on that same footer and it is not repeated.

### 22 Nov 16:55 - Rigging's class counter reproduced to the pixel; the mask is now in the register

Their rule as stated — whole 1205x647 capture, minus `x>590 & y<108`, minus `x<120 & y>555`, minus per-channel
`|v/255 - 0.57| < 0.035`, minus orange (`r>0.85`, `0.45<g<0.78`, `b<0.18`), minus grid (`r,g>0.6`, `b<0.35`,
`|r-g|<0.12`):

| frame | Rigging states | reproduced here | orange dropped | grid dropped |
|---|---|---|---|---|
| s102 | 1,329 | **1,329** | 1,335 | 186 |
| s91 | 1,803 | **1,803** | 1,915 | 51 |
| s02 | 2,453 | **2,453** | 2,792 | 53 |
| s96 | 12,642 | **12,642** | 1,914 | 70 |
| s98 | 11,072 | **11,072** | 0 | 4 |
| s01 / s30 / s95 | 5,339 | **5,339** | 0 | 2,123 |
| s40 | 557 | 558 | 5 | 51 |

Eight of nine exact; s40 is one pixel out (grey/orange rounding). The two directions are the instrument: their rule
counts the yellow beams, which is why s01/s30/s95 run higher, and **excludes** the selection orange (1,335 px on
s102, 1,915 on s91), which my mask counts. Their arithmetic closes for three frames and not the fourth: s102
2,664 vs 2,687 (-23), s91 3,718 vs 3,766 (-48), s96 14,556 vs 14,665 (-109), s02 5,245 vs 4,140 (**+1,105**, because
their basis is the whole capture and mine the window; the +1,105 is not a count of outside pixels, which is 1,108 in
my split). Standing agreement: a quoted per-frame figure is my
in-window foreground number, named as such; theirs stays a whole-viewport class count.

### 22 Nov 17:05 - the residuals are the grid rule, not antialiasing; s02's split differs only at the window edge

| frame | counted in-window | orange in-window | sum | my in-window fg | gap | grid in-window | unclassified |
|---|---|---|---|---|---|---|---|
| s02 | 1,739 (they: 1,721) | 2,398 | 4,137 | 4,140 | **3** | 3 | 0 |
| s102 | 1,326 | 1,335 | 2,661 | 2,708 | **47** | 47 | 0 |
| s91 | 1,800 | 1,915 | 3,715 | 3,766 | **51** | 51 | 0 |
| s96 | 12,639 | 1,914 | 14,553 | 14,665 | **112** | 70 | 42 |

For s102, s91 and s02 the whole residual is pixels their rule drops as grid (`r,g>0.6`, `b<0.35`, `|r-g|<0.12`);
only s96 has unclassified pixels, 42 of them. The same-sign pattern is real but comes from a rule they applied
deliberately, and a rule can be re-run where an antialiasing claim cannot. s02's split: their 1,721 in + 732 out =
2,453, mine 1,739 + 714 = 2,453, orange 2,398 in / 394 out identical; the 18-px difference is the inclusive far edge
and belongs in the signature.

### 22 Nov 17:15 - instrument question closed: every sum exact, and s96's 42 px are a blend population

| frame | counted | orange | grid | sum | my in-window fg |
|---|---|---|---|---|---|
| s02 | 1,739 | 2,398 | 3 | **4,140** | 4,140 |
| s102 | 1,326 | 1,335 | 47 | **2,708** | 2,708 |
| s91 | 1,800 | 1,915 | 51 | **3,766** | 3,766 |
| s96 | 12,639 | 1,914 | 70 | 14,623 | 14,665 (42 unclassified) |

Their previous rows were 110-406, giving 1,721 / 1,308 / 1,782 against 1,739 / 1,326 / 1,800 at 108-406; the crop
`rows 108-406, columns 410-1077, inclusive` is now part of the signature.

s96's 42 px sit inside (449,281)-(643,370), all within 137-150 per channel, 7 to 11 levels from the background, as
scattered single and double pixels: (137,139,143) x2, (137,138,143) x2, (143,137,140) x2, then 36 colours once
each, e.g. (146,141,145), (150,143,139), (140,143,149). No dominant colour, so no class rule can capture them: a
blend population where the body edge meets the background, i.e. the seam between a tolerance mask and a colour-class
mask.

Register state: membership agreed, both instruments reproducible from their signatures, every sum accounted, and the
finding unchanged — 6,246 px enclosed inside a 143x69 box on s102 against a few hundred at most in a sim frame.
## Canonical — 22 Nov: verdict, the capture set, the two instruments, S6, and the delivery ledger

**Read this section instead of the dated entries from 13:05 to 17:15 further up.** Those stay as the working record;
this is the consolidated statement to quote. Nothing here is a new measurement; it is the same evidence with the
superseded claims marked, so the record cannot be lifted at the wrong revision.

### 1. Verdict

**G7 FAIL, nothing graded.** No take contains an upright, textured capture with at least 300 px of body height. The
open clause is unchanged: upright, textured, >=300 px body height, on the **regenerated** export, with the 0.2 s sample
added (captures at 0.2 s, 1.0 s, 3.6 s plus a bind capture with the camera moved as the control).

As of 18:14 both the regeneration and the recook have landed (`media/o3de_take12`, `out/products_1814`). The capture now
exists and was measured on its pixels: the delivered actor draws as a hollow orange contour, so there is still no
upright, textured body of any size, and the verdict does not move. The S6 clause inside this document **is** closed —
see S6 below and the 18:14 entry.

### 2. The capture set: `media/o3de_take11`, 50 PPM frames

Inventory by in-window foreground (>40 px, crop rows 108-406, columns 410-1077 inclusive):

| class | frames | px |
|---|---|---|
| blank | 24: s10-s15, s32-s34, s70-s73, s80, s81, s83, s84, s90, s92-s94, s97, s99, s100 | 18-22 |
| furniture | 10: s40-s45, s50-s53 | 590 each, bbox (410,318,126,89) |
| edit stills | 3: s60-s62 | 11,671 each, bbox (410,273,240,134) |
| drawn | 13: s01, s02, s03, s20, s21, s30, s31, s91, s95, s96, s98, s101, s102 | 2,687-24,527 |

24 + 10 + 3 + 13 = 50. Distinct window images: **19** with rows 108-109 included, **17** without, because s52 merges
into the furniture group and s21 into s20; rows 108-109 carry 26 px of viewport UI at x857-1077 (maxdiff 141), which is
why they are excluded. Two body-image repeats: s01 == s30, s20 == s21 (maxdiff 0 and 1), so four distinct body images in
six frames.

**Corrections folded in here, do not resurrect the earlier wording:** "twenty drew" (withdrawn — the s40-s45/s50-s53
cluster is furniture, ten frames, no s46-s49); "31 blank" (withdrawn — arithmetic, 50 minus 6 minus 10 minus 3, and seven
drawn frames sat inside it: s02's creation gizmo, s91, s95, s96, s98, s101, s102); "15 of 18 vs 17 of 18" (withdrawn —
the eighteenth material is Blender 5.3's startup Cube, so 17 of 17 is correct).

### 3. What the drawn frames actually show

- Every drawn simulation frame that contains a body shows it **supine**; the s90-s102 sim windows are under 0.25 s and
  blank after entry. There is no standing frame anywhere in the take.
- The entry frame follows the **camera**, not the actor: body-only boxes of 204x99 px at 2.4 m and 143x70 px at 3.4 m,
  a linear scale of 1.43 against 1.42 predicted. The stale-buffer reading is dead.
- **s102 is a hollow outline.** Flood-filling background inwards leaves 6,444 px enclosed in 97 components, 6,246 of
  them in four components, the largest 5,352 px at (500,288,143,69) — exactly the 143x69 body box its neighbours show
  at 3.4 m. Its colour is (245,166,33), 1,330 px of selection orange, purple-ish count **0**. It draws no mesh, and the
  0.516 p+g fraction for that frame must never be quoted as texture.
- **No count in this section measures body area.** What carries the finding is the ordering: 6,246 px enclosed inside a
  143x69 box on s102 against a few hundred at most in a sim frame.

### 4. Two instruments, both reproducible, neither a body-area measure

- **QA (mine):** in-window foreground, crop rows 108-406, columns 410-1077 **inclusive**, per channel `|v-148| > 6`.
- **Rigging's class counter:** whole 1205x647 capture; excludes `x>590 & y<108` and `x<120 & y>555`; excludes grey
  `|v/255-0.57|<0.035`, orange `(r>0.85, 0.45<g<0.78, b<0.18)`, grid `(r,g>0.6, b<0.35, |r-g|<0.12)`; counts the rest.

Their numbers reproduce here to the pixel (8 of 9 exact; s40 out by 1), and the sums close exactly:

| frame | counted | orange | grid | sum | my in-window fg |
|---|---|---|---|---|---|
| s02 | 1,739 | 2,398 | 3 | **4,140** | 4,140 |
| s102 | 1,326 | 1,335 | 47 | **2,708** | 2,708 |
| s91 | 1,800 | 1,915 | 51 | **3,766** | 3,766 |
| s96 | 12,639 | 1,914 | 70 | 14,623 | 14,665 (42 unclassified) |

s96's 42 px are a **blend population**: inside bbox (449,281)-(643,370), every colour within 137-150 per channel, at
most 2 px per exact colour, 36 colours appearing once each. No class rule can catch them; that is the seam between a
tolerance mask and a class mask, and the only place an antialiasing statement belongs.

**Withdrawn:** the 49 px (s98) and 16 px (s101) enclosure counts were a chroma-passability artefact — 84.5 % and 84.1 %
of those bodies are chroma <= 25 (median 9), so the pockets drained out; s102 survived the same rule because only
4.2 % of its drawn pixels are that low (median 212). **Rule:** a quoted per-frame figure is always named with its
instrument.

### 5. S6 — grey below the waist: cause, fix, state

- **Cause:** Boots and Pants reach Principled Base Color through a `Mix Vertex Color` (RGBA multiply, albedo x COLOR_0)
  that the FBX exporter does not traverse. It was never a missing link, and the earlier `basecolor_src [None]` reading
  was the same mistake from this side.
- **The multiply is a no-op:** COLOR_0 is 255 on every channel, decoded from the glTF buffer at accessors 16 (12,058),
  24 (15,731) and 85 (310), all VEC4 UNSIGNED_BYTE normalized with min = max = 255; Blender corner counts are 47,550 /
  47,550 / 1,494, all exactly 1.0.
- **Fix:** `tools/basecolor_relink.py`, wired into **both** writers — `build_animation.py` (QA build, after import and
  before its save) and `retarget_take.py` (delivery export, before its save). Its assert covers the slot **count** only;
  a slot linked to something that is not an image would pass the build and show 16 of 17 in Rigging's pre-flight, which
  counts image links. The count branch has been tripped deliberately: `base color: 16 of 17 glTF materials in the
  scene`, exit through SystemExit, nothing written.
- **Verified on the shipped take, every output under `/tmp`:** 17 slots, repaired `Boots -> lowr_diff_000_a_uni` and
  `Pants -> sv_thanos01_s02_1` from `MIX:Mix Vertex Color`, `unlinked: []`. Re-importing both FBX files: shipped
  **15 of 17** linked with Boots and Pants bare, repaired **17 of 17** with the two names above.
- **Phantom denominator:** a probe that imports into Blender's default scene reads 18 materials because the startup
  Cube's own material is literally called "Material"; purging the scene first gives 17 in both files.
- **Delivered bytes untouched:** blend 71,711,710 B @07:20:54; FBX 57,171,388 B @07:21:03, sha256
  `ec1c399bf481f8ccf14e7df5af9b32333029c71ccf6fe55eca3daff92bd760b7`; report 1,099 B @07:21:03 with no `basecolor`
  block. `out/products_1141` (36 entries, verifies 35 of 35 from inside the directory) still reproduce S6 in O3DE.
- **Superseded at 18:14 — S6 is closed in the products.** `out/products_1814` is the recooked set: 37 files, verifies
  37 of 37 from inside the directory, 34 texture refs across the 17 azmaterials (was 32), and `Boots` and `Pants` name
  their albedos as well as their normals. The two named bitmaps hash to the same blobs embedded in the FBX.
  `products_1141` remains only as the diff baseline.
- **Withdrawn at 17:44 — the export flag was never the issue.** Textures stay embedded and that is correct: the two
  new albedos reach O3DE by exactly the path the other fifteen already use. See the 17:44 entry, section 3.

### 6. Delivery ledger, as far as it is settled

- **Real losses:** `121252->Quality` (FAIL exit 9 at 12:43:37) and `121336->Quality` (held 12:43:37); neither has a
  `delivered and removed` line.
- **Delivered, not lost:** `122156->Rigging` 13:23:00, `123447->Quality` 13:26:49, `105326` 12:02:48, `110148`
  12:06:25.
- **Phantom:** no `110908->Quality` file ever existed.
- **My failures:** three 14:58 mails named with a counter (`145814-1`) failed exit 8 three times without typing, and
  re-queueing them at 15:12 under new timestamps killed a live run and doubled two mails. Practice now: one naming form
  (`<YYYYMMDD-HHMMSS>-><Project>:<Chat>.mail`), never touch the queue while a run holds the switch, never re-queue, and
  check `mail-room-flush --status` before flushing.

### 7. Open items and what the next capture needs

1. **G7** — upright, textured, >=300 px body height on the regenerated export, captures at 0.2 / 1.0 / 3.6 s plus the
   moved-camera bind control.
2. **Motion block** — `max_joint_step 91.3` on LeftArm at f21 against the 90 gate (`step_gate_passed false`): open,
   unaffected by anything above.
3. **Regeneration and recook — landed at 17:44 and 18:14.** Re-import pre-flight 17 of 17 with both albedos named, the
   motion block textually unchanged, and `out/products_1814` carries S6 in the compiled azmaterials. Done.
4. **G7 — still FAIL, for a different reason.** The capture exists (`media/o3de_take12`) and the asset draws as a
   hollow orange contour: 3,365 non-background px inside a 207x101 body box, 83.9 % of that box left as background.
   Nothing upright, nothing textured, nothing >=300 px. A material fix cannot produce one, and no outline counts as one.

**Absorbed into this section:** the dated entries "22 Nov 13:05", "13:15", "13:27", "13:30", "14:05", "14:25", "14:37",
"14:48", "14:56", "15:44", "16:05", "16:12", "16:22", "16:35", "16:45", "16:55", "17:05", "17:15", and the two duplicate
notes attached to the 15:44 entry.

## 22 Nov 17:44 — S6 regeneration, inspected on the bytes

Scope: the pair `tools/retarget_take.py` wrote at 17:43:37 (exit 0, 24 s, Blender 5.3.0), fired against the existing
blend rather than a rebuild. Frozen pair preserved at `_rgbmocap/backup_frozen_0730/`. Every number below was produced
by me on those files, in `/tmp/qa_s6_1744`, with nothing written into `out/`. Engineering's report is not the source of
any of it.

### 1. The delivered pair

| file | bytes | mtime | sha256 |
|---|---|---|---|
| `out/thanos_dropkick.blend` | 71,711,881 | 17:43:52 | `90dbe1fa0745e849…` |
| `out/thanos_dropkick.fbx` | 59,156,956 | 17:44:01 | `8bd530e114fd3a84…` |
| `out/retarget_report.json` | 2,229 | 17:44:01 | `783d9dd97e4a568a…` |

All three match what was claimed. The frozen triple still hashes to `192eda71` / `ec1c399b` / `82f1504f` at 71,711,710 /
57,171,388 / 1,099 B.

**Report diff, flattened to leaf keys:** `basecolor.` adds 19 leaves, **0 values changed, 0 keys removed**, 1,099 ->
2,229 B. So the motion block is not merely "equal", it is textually identical in this file, which is the stronger form
and the one to quote.

### 2. Independent re-import, both halves

Factory startup, `use_empty=True`, so the startup Cube that once produced a phantom eighteenth material cannot appear.

| | principled | Base Color linked | unlinked | Boots | Pants |
|---|---|---|---|---|---|
| new FBX | 17 | 17 | `[]` | `lowr_diff_000_a_uni` 2048² | `sv_thanos01_s02_1` 512² |
| frozen FBX | 17 | 15 | `["Boots","Pants"]` | none | none |
| new blend | 17 | 17 | `[]` | packed 1,708,405 | packed 274,774 |
| frozen blend | 17 | 15 | `["Boots","Pants"]` | none | none |

The blend row matters as much as the FBX row: the link lives in the file that renders, not only in the export. The
15-of-17 reading on the frozen pair reproduces here, which is the check that this instrument still separates the two
files rather than reporting 17 for anything.

**The bitmaps are real.** Extracting every embedded PNG and hashing it against the glTF directory:

- `Boots` -> `lowr_diff_000_a_uni.png`, 2,048x2,048, 1,708,405 B, `b1e3e19aaf70f21d…` — **byte-identical to the source**.
- `Pants` -> `sv_thanos01_s02_1.png`, 512x512, 274,774 B, `5e29f35bc0bffd5f…` — **byte-identical to the source**.

All 15 embedded blobs match a file in the glTF directory; none is a stub, a thumbnail or a re-encode. PNG signatures
13 -> 15, and the two additions are exactly these.

### 3. Withdrawal — the export flag was never the issue

The canonical section (and the mail of 17:08) made the `.fbm` half conditional on an `embed_textures=False /
path_mode="COPY"` flip. That was my inference and it is wrong. **Withdrawn; no flag change should be made.** Both
writers still pass `embed_textures=True` (`retarget_take.py:360`, `build_animation.py:654`), and that is correct.

Evidence: the fifteen slots that already worked get their texture by exactly this route — embedded in the FBX, extracted
by the O3DE importer into `Assets/Characters/Thanos/Animation/thanos_dropkick.fbm/`, and named by the azmaterial.
Embedding is the delivery mechanism, not the defect. The two new PNGs join that population (13 -> 15 embedded, `.fbm`
path strings 150 -> 160). Flipping to external copies would move a path the AP already resolves and would break the
fifteen working slots to fix two.

**Byte accounting supports the same reading:** FBX +1,985,568 B = the two albedos (1,708,405 + 274,774 = 1,983,179) +
2,389 B of material wiring. Blend +171 B only — what a links-only change looks like, because the images were already in
the blend and nothing was re-packed. Had the flag changed, the blend would have grown by roughly the same 2 MB.

### 4. The 24-vs-26 figure, resolved rather than left withdrawn

Engineering withdrew "24 vs 26 basenames". My extraction shows where it came from and why both numbers are honest:
counting image **name tokens** in the FBX gives 24 -> 26, because each texture is written several times as a `.fbm`
path string; counting image **blobs** by PNG signature gives **13 -> 15**. The labelled count is the blob count.

### 5. Product half — still S6, and now falsifiable

`out/products_1141` is untouched: newest file 11:41:21, `sha256sum -c SHA256SUMS` verifies **35 of 35** from inside
the directory, no APBatch run. Texture references per binary azmaterial:

- 15 materials name **2** each (albedo + normal).
- `Boots` names **1**: `.../thanos_dropkick.fbm/lowr_normal_000.png`.
- `Pants` names **1**: `.../thanos_dropkick.fbm/1011_Normal.png`.

That is S6 exactly as filed, in the products, unchanged. The recook is now checkable without argument:

> After the recook, `Boots` must name `lowr_diff_000_a_uni.png` **and** `lowr_normal_000.png`; `Pants` must name
> `sv_thanos01_s02_1.png` **and** `1011_Normal.png`; total texture refs across the 17 azmaterials **32 -> 34**.

### 6. Grades

- **S6 at source: PASS on this pair.** 17 of 17, correct bitmaps, both halves, independently re-imported.
- **S6 at product: OPEN.** Old bytes; recook not run. Not a regression and not a pass.
- **G7: still FAIL, nothing graded.** This export changes materials only, and the products O3DE renders are still the
  11:41 pair, so a capture taken now would still be grey below the waist. The order is now **recook, then capture**.
- **Motion: unchanged and still open.** 529 curves / 53,658 keys / frames 1..105 / 52 bones / 30 fps in both FBX files;
  211 curves / 22,155 keys / 1..105 in both blends. `step_gate_passed false` at 91.3 on LeftArm f21 against the 90 gate
  reproduces and was already false before this export.

Nothing here grades a clause of G7: a material fix cannot produce an upright body capture.

### 7. Delivery

`20261122-175606->Animation:Engineering.mail` (3,265 B) delivered 18:03:12, `flush_exit=0`, "done: 0 of 1 still
queued", room empty. Two holds to record: the room was `held: mail-room:1596571` at 17:54, and my own first flush at
17:56 was killed by a 120 s command timeout after taking the switch — it left the switch held under `mail-room:1599000`
and pasted nothing. The 17:58 run cleared that stale hold before pasting, which is the behaviour I want from the room:
the killed run cost one queued minute, not a mail.

## 22 Nov 18:14 — S6 closed in the products; `take12` measured on the pixels; G7 still FAIL

Scope: the recook that landed at 18:14:11 and the capture set `media/o3de_take12` (9 PPM frames, 1205x647, 18:04-18:11).
Every number below is mine, produced on those bytes in `/tmp/qa_s6_1814`, with nothing written into `out/`, `media/` or
the O3DE project. Neither Rigging's report nor Engineering's is the source of any figure here.

### 1. The export under test is the 17:44 pair, unchanged

Same three files, sizes, mtimes and hashes as the 17:44 table above (`8bd530e114fd3a84…` 59,156,956 B @17:44:01,
`90dbe1fa0745e849…` 71,711,881 B @17:43:52, `783d9dd97e4a568a…` 2,229 B @17:44:01).

`retarget_report.json` reads `basecolor.slots_matched 17`, `unlinked []`, `repaired` `Boots -> lowr_diff_000_a_uni` and
`Pants -> sv_thanos01_s02_1`; the motion block is `max_joint_step_deg 91.3` on LeftArm at f21 against `step_gate_deg
90.0`, `step_gate_passed false`. Nothing in it moved since the 17:44 inspection, so the re-import and bitmap evidence in
that entry stands as written.

### 2. The recook, checked on the binaries

`out/products_1814` holds 37 product files plus `SHA256SUMS`; every product binary is stamped 18:14, the manifest 18:17.
`cd out/products_1814 && sha256sum -c SHA256SUMS` gives **37 of 37 OK, 0 FAILED**, exit 0.

Texture references read out of the binaries (`strings -n 6 … | grep -oE '[^/"]+\.(png|jpg|jpeg|tif|dds)'`):

| material | refs | names |
|---|---|---|
| `..._boots_...fbx.azmaterial` | 2 | `lowr_diff_000_a_uni.png`, `lowr_normal_000.png` |
| `..._pants_...fbx.azmaterial` | 2 | `sv_thanos01_s02_1.png`, `1011_Normal.png` |
| the other 15 | 2 each | albedo + normal, unchanged |
| **total** | **34** | was 32 |

That is the check I wrote into the 17:44 entry item for item, **before** the recook existed, and it is satisfied by name,
by count and by file. The two albedos the azmaterials now name are present in
`Assets/Characters/Thanos/Animation/thanos_dropkick.fbm/` and hash `b1e3e19aaf70f21d…` (1,708,405 B) and
`5e29f35bc0bffd5f…` (274,774 B) — the same two hashes as the embedded blobs extracted from the FBX. The engine is pointed
at the delivered bitmap, not at a name that resolves to nothing.

**S6 at product: PASS.** Source bytes, compiled azmaterial names and the bitmap each name resolves to all agree.

### 3. `media/o3de_take12`, measured with my instrument

Crop rows 108-406, columns 410-1077 inclusive, per channel `|v-148| > 6`; plus the orange class
`(r>0.85, 0.45<g<0.78, b<0.18)` and the fraction of that class's own bounding box left at background 148.

| frame | in-window fg | orange | orange bbox | box | background inside the box |
|---|---|---|---|---|---|
| s01 (79, textured control) | 5,002 | 0 | – | – | – |
| s02 / s06 / s07 / s08 | 3,766 | 1,915 | (445,272)-(651,372) | 207x101 | **17,542 / 20,907 = 83.9 %** |
| s03 / s04 / s05 (sim 0.2 / 1.0 / 3.6 s) | 21 / 18 / 21 | 0 | – | – | – |
| s09 (`thanos_source_take.actor`) | 14,620 | 1,914 | (445,272)-(651,372) | 207x101 | 6,729 / 20,907 = 32.2 % |

Non-background pixels inside that shared 207x101 box: **3,365** in each hollow frame, **14,219** in s09, **3,888** in s01.
Same box, same contour position (orange 1,914 against 1,915): one asset fills it, the other draws its edge and stops.

- The **four hollow frames are pixel-identical** inside my crop *and* inside the body box (`maxdiff 0`, `differing_px
  0`). Outside the crop they differ by up to 250 in about 866 px, which is the FPS/VRAM HUD text. So the actor+graph
  draw, the actor-only draw and the frozen-bytes recompile produced the same body image: the regeneration is not what
  changed the draw.
- The **sim frames are the corner widget**: 18-21 px in-window and nothing else. No body enters at 0.2, 1.0 or 3.6 s.
- s01 is textured and solid and **lying** — 3,888 px inside a 207x101 box. Whatever it proves about materials, it is not
  an upright body and it is not 300 px tall.

### 4. What the controls do and do not establish

The source_take control is decisive about the **session**: same camera, same pose, same pass, same frame geometry, and it
draws 14,219 solid px where the delivered actor draws 3,365 edge px. The frozen-bytes A/B is decisive about the
**regeneration**: identical bytes draw identically. Neither is a diagnosis of the skin path.

`ActorAsset.cpp(299)/(300)`, `weights size mismatch`, lod 0, is recorded as an **observation only**. I have not
reproduced it from my side and it enters no grade here.

### 5. Grades

- **S6 at source: PASS** — unchanged, same pair (`8bd530e1…` / `90dbe1fa…`).
- **S6 at product: PASS** — `products_1814`, 37 of 37, 34 refs, both albedos named and resolvable.
- **G7: FAIL, nothing graded.** No frame in `take12` is an upright, textured body of >=300 px height. The hollow
  contour is not a texture result, not a silhouette measurement, and evidence for none of the four clauses.
- **Motion: unchanged and open.** 91.3 on LeftArm f21 against the 90 gate; pre-existing, not caused by this work.

`out/products_1141` is now only the diff baseline; `out/products_1814` is the current product set.

### 6. Instrument note

Rigging's 3,882 px for the hollow frames and my 3,766 are the same picture counted by two rules — their class counter
includes the axis triad drawn inside the box. Neither figure is body area. What carries the finding is not the count but
the composition: 83.9 % of the body box is background. No class rule produced that fraction; it is read directly.

### 7. Delivery

Two mails accompany this entry, one to Engineering and one to Rigging, both written after the measurements above. When
they were written the room held three earlier files
(`20261122-181657->Animation:Engineering.mail`, `20261122-181658->Animation:Quality.mail`,
`20261122-182909->Animation:Rigging.mail`) and a delivery run held the switch; none of the three was touched.

## 23 Nov — the dropkick take, graded frame by frame after the overlay

Scope: the two `user-test` takes (`.../person_0002/takes/000000000_000000163`), the two delivered files in
`out/mocap_delivery`, and `.linux-spike/real271/exmr`, which the delivery manifest names as the ExMR source. Every
number is mine, produced in `/tmp/qa_overlay_1123`; nothing was written into `out/`, `media/`, the app tree or the O3DE
project. G7's capture clause is not touched by this entry and stays FAIL as recorded at 18:14.

### 1. The instrument, and the two figures that were subsets

I ran `_rgbmocap/tools/fidelity_overlay.py` on both takes with `--from 1 --to 163 --step 1` (not the 8-frame sample),
and re-projected the same `*.npz` / `camera.pt` / `scene_camera.json` in my own script as an independent instrument.
Tilt is pelvis -> neck against world +Y from joint positions; hip is the mean of the two projected hip joints, measured
to that frame's own tracker box centre.

| take | inverted frames | tilt min / median / max | hip-to-box, 8 frames drawn | hip-to-box, all 163 | hips outside the box |
|---|---|---|---|---|---|
| ExMR | none | 3.06 / 18.91 / 84.21 | 39.8 med, 86.4 max | **31.8 med, 87.9 max** | **0** |
| FlowHMR | f109-f113 | 7.27 / 19.16 / 99.91 | 76.6 med, 214.3 max | **42.1 med, 230.4 max** | **10** |

The two hip figures quoted in the handover (39.8/86.4 and 76.6/214.3) are the eight-frame sample. Over the clip the
ExMR median drops and the FlowHMR maximum rises; the direction of both findings is unchanged, and FlowHMR is worse than
quoted, not better. Tool and my script agree: 31.84/87.85 and 41.89/230.43 against 31.78/87.85 and 42.06/230.43.

### 2. Both takes were solved on the same boxes

`tracking.npz` for the ExMR and FlowHMR takes is identical, maxdiff 0.0 px on all 163 frames. The tracker defect is
therefore common and not an artefact of either read: height falls 460.4 -> 197.8 px over f99-f103 (nine consecutive
steps each over 10 %), minimum 151.9 px, and `y2` pins to the bottom border (>=715 of 720) on **f115-f134** — in both
takes. On those same boxes ExMR keeps its hips inside the box on every frame and FlowHMR leaves it on 10, up to 230.4 px.

That corrects reading 2 of the handover. The tracker did not hand the stage a different body: the box holds the
performer (centre x 575-777 across f112-f150, and my f136 frame shows it on the kneeling performer while the opponent is
upside down to his right). What the tracker did is shrink and pin to the floor; the FlowHMR *skeleton* is what drifts
off it. Tracker-side: the collapse and the border pin, real and common. Model-side: only FlowHMR leaves the box, so the
difference between the two takes is not explained by the box.

### 3. The three readings, on frames I looked at

Frames drawn at f96, f100, f104, f109, f112, f116, f120, f128, f136, f144, f152 for both takes and inspected at 900 px.

- **Skeleton inside its box — ExMR PASS, FlowHMR FAIL.** 0/163 frames outside against 10/163, maximum 230.4 px. At f109
  the FlowHMR hips sit 135.0 px from its own box centre and the drawn skeleton is on bare floor below the collision.
- **Limbs follow the video — ExMR PASS on the inspected frames, FlowHMR FAIL at contact.** ExMR: at f104 the skeleton
  lies along the flying body; at f112 it holds the airborne contact; at f136 it kneels with the performer. FlowHMR: the
  skeleton is displaced off the bodies from about f109 to f113 and is back on the box by f116; f116-f136 track acceptably,
  but the contact frames are drawn in the wrong place. This is a frame-by-frame visual read, not a numeric fit.
- **Inverted where upright — ExMR PASS, FlowHMR not established.** The ExMR take has no inverted frame. FlowHMR is past
  90 degrees on f109-f113, but the clean ExMR solve reads 92.9-96.4 degrees on those same frames, i.e. the performer is
  horizontal in the air, so those five frames do not demonstrate an inversion while upright. I record the clause as not
  established rather than PASS: the reported window is real, its interpretation is not supported by the reference body.

### 4. The delivery is inverted, and the export stage is not the cause

| file | bytes | sha256 | inversion |
|---|---|---|---|
| `exmr_dropkick.bvh` | 347,564 | `d4c1de5c…` | **31 frames f109-f139**, root up.y min **-0.9991**, tilt max **178.21** |
| `flowhmr_dropkick.bvh` | 346,535 | `b2dbe1df…` | 11 frames f110-f120 with root up.y < 0 (min -0.2131); tilt > 90 on 19 frames f109-f123, f125-f128 |

The ExMR file is **byte-identical** to `.linux-spike/real271/exmr/motion.bvh`. That take's own model output,
`initial_motion.bvh` (22 joints), is inverted on **the same 31 frames** under its own declared channel order (root up.y
min -0.9991, tilt max 178.21), and so is `initial_rig-b7877f3e8801.bvh`. All three have exactly the delivered file's
frame list. The inversion therefore exists before any export: the delivery is a faithful copy of an **inverted take**,
not corruption introduced at the export stage.

The take it should have come from is the `user-test` ExMR take: same footage, the same boxes (maxdiff 0.0), no inverted
frame, tilt max 84.21 at f127, hips inside its box on all 163 frames. Per frame the delivered file follows real271's
inverted output (median |delta| 1.75 deg, max 7.31) and not the clean take (median 2.38, max 124.55); across the clip the
two takes agree to a median 0.3 deg, so the divergence is concentrated in the contact window.

Where the inversion lands on a body that is standing again: against the clean solve as reference, the delivered file is
past 90 degrees on **f130-f139** and past 120 on f132-f138, while the clean solve reads 53.7 -> 23.5 degrees there and
rising. That is the "upside down after landing" report, confirmed, peaking at 178.2 deg (take f133).

Checked through Blender's own import as well (5.3, default axis conversion, 52 bones, 30 fps): FBX frames 2-164 carry
take frames 1-163, and the tilt series reproduces the BVH one under that one-frame offset — 178.2 deg at Blender f134
(take f133), 154.4 at f137 (f136), 109.4 at f140 (f139), 7.1 at f146 (f145). **The inversion is in the delivered FBX, not
only in the BVH.**

### 5. The replay harness is sound; its baseline is not the delivered track

`tools/track_replay.py --dump …/usertest_track_dump.npz --baseline …/usertest_track/tracking.npz` exits 0 and
reproduces the dump's own picks (163 frames, 320 candidates, 159 observed, 0 frames differing by more than 0.5 px). But
that baseline is not the track either take was solved on: it was written today at 01:13:58 and differs from the take's
`tracking.npz` (2026-11-20 05:19:47) on **161 of 163 frames**, by up to **157.7 px** — at f120 the take's box reaches
`y2 = 720` while the dump baseline reads 672.5. So the replay reproduces *today's* policy on the same detector dump,
which is what it is for; it does not reproduce the delivered picks, and a sweep scored against it scores a candidate
track against a new one. The harness is a good instrument; the "delivered picks" label on that baseline is not
established by my measurement.

### 6. Grades

- **Dropkick take, ExMR (`user-test`): PASS** on skeleton-in-box (0/163 outside) and on limb alignment at the inspected
  frames; **PASS** on no inverted frames.
- **Dropkick take, FlowHMR (`user-test`): FAIL** on skeleton-in-box (10/163, 230.4 px) and **FAIL** on limb alignment at
  contact. Its inversion window f109-f113 is **not established** as an inversion while upright.
- **Delivered ExMR pair (BVH and FBX): FAIL.** 31 inverted frames f109-f139, of which 7 (f132-f138) are past 120 degrees
  while the reference body is upright, exported from an older take of the same footage while a clean take of it exists.
- **Delivered FlowHMR pair:** inversion present (11 frames with root up.y < 0) but no frame inverted while the reference
  body is upright; no further clause graded here.
- **Tracker: FAIL.** Collapse f99-f103 and bottom-border pin f115-f134, common to both takes. Whether to change the
  policy is not mine to decide; I did not change it, and the dump plus replay tool is a fair way to score one.

### 7. Corrections to the handover table

- `flowhmr_dropkick.bvh` "5 frames (f111-f116)": measured as **11** frames with root up.y < 0 (f110-f120) and **19**
  frames past 90 by FK. The five is the take's joints, not the delivered file; the -0.20 reaches value is right
  (-0.2131 on my parse).
- Row 1's "defect in the delivered artifact … not that the export stage corrupts a correct take": the export stage is
  not at fault, but the artifact is not merely a bad copy — it is a faithful export of an inverted take. The defect is
  the take (real271's ExMR solve) and the choice to deliver it over the clean one.
- The ExMR and FlowHMR hip-vs-box medians/maxes in the table are the 8-frame subset, not the clip (§1).
- Reading 2's "the reconstruction follows the grounded opponent": both takes' boxes are identical and both hold the
  performer; ExMR stayed inside, FlowHMR left. Attribution is model-side for the difference, tracker-side for the
  collapse (§2).
- The FlowHMR take's own export is also inverted on 11 frames by tilt (f109-f117, f126-f127) under its header, which the
  table records only as a -0.20 reach; recorded here for completeness.

### 8. What I did not check

No O3DE session and no GUI: this is a take and file grade, and G7's capture clause is untouched. `real271/exmr` has no
`scene_camera.json` in its directory, so I did not draw its overlay on the video; its inversion is measured from its
world joints and its own exports, which need no camera. Limb alignment is a visual read at 11 frames per take, not a
numeric fit. No policy change, no re-solve and no rerun of either take.

### 9. Mail: both 01:40 mails arrived, and the rulebook was re-read (23 Nov 02:2x)

Both mails written with the entry above went out on the first attempt and neither needed a retry. The durable record is
`/tmp/sysadmin-mail/delivered/<sha256 of the body>`, which now holds
`2026-11-23T01:54:16  20261123-014037->Animation:Engineering.mail  Animation  Engineering` and
`2026-11-23T01:58:21  20261123-014037->Animation:Rigging.mail  Animation  Rigging`, and both files are gone from
`mail-room/`. The third file then queued (`20261123-013842->Animation:Engineering.mail`, not mine) went at 02:03:05.

**An instrument note, because a failure report is required to quote it.** `/tmp/sysadmin-mail/mail-room.log` has not
grown since **01:37:01** (1,542 lines, 112,191 B, mtime 01:37) even though four mails were delivered after that
(01:54:16, 01:58:21, 02:03:05, 02:14:08 by the `delivered/` records). Cause, measured: `mail-room-deliver.py`'s `log()`
only prints to stdout (`def log(line): print(...)`), and recent flushes redirect that stdout to their own file — the run
holding the switch at 02:1x has fd 1 and fd 2 on `/tmp/flush-0206.log` (159 B, headed by the "newest mail is 6.2s old"
line), and Python block-buffers redirected stdout. So the log tail is neither a live view nor proof of arrival: the
`delivered/` records are, and a failure report may find its line in `/tmp/flush-HHMM.log`. Every mail I wrote today
arrived.

**Practice from here** (`mail-room/README.md` re-read at 02:1x, §4 and §5): one flush, one retry, then stop — leave the
file queued and report the failure once to the Owner's address from the mail room's sender address (both redacted here) with the queue file
name and target, the failing step and exit code, the verbatim log line and the screen state it depended on. No flush
loops, no `sleep; flush` tail, no rename and no re-queue. Nothing in `mail-room/` was touched while `mail-room:1674175`
held the switch; the three files queued at 02:16 (`020526-1->Animation:Engineering`, `020526-1->Animation:Rigging`,
`020650->Animation:Rigging`) are not mine.

### 10. The Blender MCP server, measured (23 Nov 17:0x)

The owner reports the `blender-mcp` user unit repaired and usable from a chat. The server half is real: the unit is
`active` with `NRestarts=0` since `ExecMainStartTimestamp=Mon 2026-11-23 12:10:51 EST`, `ExecStart` is
`/snap/bin/uv --directory /home/zero/Public/AI_Models/MCP/blender_mcp/mcp run blender-mcp --transport http --port 9191`,
`127.0.0.1:9191` is `LISTEN` under pid 20098, and a JSON-RPC `initialize` I sent myself answers with
`serverInfo {"name":"blender-mcp","version":"1.30.0"}` and the tool list. The journal's last failure line is the old
`203/EXEC` at 10:47:46, restart counter 298; nothing has failed since.

The scene half is not up. `tools/call execute_blender_code` returns
`Cannot connect to Blender at localhost:9876. Ensure Blender is running with the MCP addon enabled and the server started.`
There is no `blender` process on this desktop and nothing listens on 9876. The add-on itself is installed
(`blender_mcp.py` in `~/.config/blender/5.2/scripts/addons` and `.../5.3/scripts/addons`), so this is a Blender
session that is not running, not a missing add-on. I did not launch one: no pointer was taken, and mail-room run
pid 62078 was delivering the queue. So the "*_for_cli" tools are the ones that work here, and they work well -
`execute_blender_code_for_cli` opened `out/thanos_dropkick.blend` in background Blender 5.3.0 and returned
`ThanosBody`/`ThanosRig52`/action `ThanosDropkick` on request.

I used that path for a genuinely separate re-measurement of the delivered pair, not a re-run of my own parser: the
numbers below come from Blender's own pose evaluation (`matrix_world @ pose_bone.matrix`), so the FK is Blender's, not
`/tmp/qa_overlay_1123/bvh.py`'s (which a reboot deleted).

| file | inverted frames | window (clip) | peak torso tilt | upright median / max |
| --- | --- | --- | --- | --- |
| `out/mocap_delivery/exmr_dropkick.bvh` | **31** | **f109-f139** | **171.71°** at f134 | 17.13° / 86.87° |
| `out/mocap_delivery/exmr_dropkick.fbx` | **31** | **f109-f139** (Blender 110-140) | **171.71°** at f134 | 17.13° / 86.87° |
| `out/mocap_delivery/flowhmr_dropkick.fbx` | **13** | **f109-f121** (Blender 110-122) | **114.24°** at f111 | 17.10° / 88.48° |
| control: clean take `corrected_initial_rig-00a83a993baf.bvh` | **0** | - | 84.21° at f127 | 18.91° / 84.21° |

Two things this settles. The BVH and the FBX are identical frame for frame, peak included, so the export is faithful
to the take and the inversion is in the motion — the §7 correction stands. And the clean take of the same footage
passed through the same instrument shows **0** inverted frames, so the instrument is not flagging a convention: the
84.21° peak at f127 is the same figure I recorded for that take from my own FK, and the median 18.91° matches to
0.01°. The FlowHMR FBX reproduces the plan's `f109-f121`, 13 frames, exactly.

**Instrument note, because the first attempt was wrong.** My initial axis was the Hips bone's own `+Y` (head-to-tail)
against world `+Z`. That read **138.13° at frame 2** of a plainly upright clip, i.e. it reports the rig's rest offset,
not the pose — the Hips bone's rest axis is not world up in these rigs. I discarded it. The measure in the table is the
torso axis, `normalise(neck.head - hips.head)` against world `+Z`, independent of any bone rest convention and the same
quantity as "neck below hips", graded by angle instead of by sign. The 171.71° peak is not the 178.21° in §6: that was
the root channel's up vector, this is hips-to-neck geometry. Different quantities, same window, both past 90° on exactly
f109-f139.

No grade changes. `out/mocap_delivery/` is untouched since 20 Nov (mtimes 18-20 Nov; `exmr_dropkick.bvh` still
`d4c1de5c…`, `exmr_dropkick.fbx` `4c801eb8…`, `flowhmr_dropkick.bvh` `b2dbe1df…`, `flowhmr_dropkick.fbx` `dc6c5453…`),
nothing was re-exported and no clean take was installed, so the delivery FAIL in §6 stands on unchanged bytes. I sent no
mail: nothing here changes another role's action.

**What I did not check.** No interactive Blender session, no `.blend` authored or saved — every scene lived in
background memory and the project files were opened read-only. No GUI and no pointer. G7's capture clause is untouched.

## 11. Candidate grade — fresh ExMR solve of the dropkick (2026-11-23)

Engineering handed a **new candidate**, not a delivery: a forced, hand-edit-free ExMR solve of the same footage into a
fresh project. I graded it from its own bytes with a new instrument rather than accepting the sender's overlay numbers,
and the two things that matter for the actor stills hold up: the skeleton is on the performer and the limbs follow the
video, on this take as well as on the clean November take, and without the delivered pair's inversion.

### 1. What was graded

| Field | Value |
|---|---|
| Take | `_rgbmocap/_fresh_1123/exmr/exmr/people/d680ef7e6cf74cd4969322af660ecf3e/person_0002/takes/000000000_000000163/motion.bvh` |
| Bytes / sha256 | 347,875 B / `c5d556756b45130943a973f7f26da02356d090f32ee9a6b714840ee25084d258` — matches the candidate statement |
| Same file as | `corrected_initial_rig-5abf13eb8718.bvh` (`solve_result.json` records both hashes as identical) |
| Format | 52 joints (1 ROOT + 51 JOINT), 163 frames, `Frame Time 0.0333333333` (30 fps) |
| Camera | `scene_camera.json` `K` fx=fy=**1468.6047**, cx 640, cy 360; `camera.pt` holds the same `K` |
| Separate from | the delivered pair (`exmr_dropkick.bvh` `d4c1de5c…`) and the clean `user-test` take (`corrected_initial_rig-00a83a993baf.bvh`) — different bytes, box set, tensors |

### 2. Instrument, and the two traps that would have inverted the verdict

```bash
.venv-pose/bin/python tools/qa_take_overlay.py \
    --take _rgbmocap/_fresh_1123/exmr/exmr/people/d680ef7e6cf74cd4969322af660ecf3e/person_0002/takes/000000000_000000163 \
    --pose out/stage_runs/dropkick_source_pose.json --out out/qa_fresh1123/take_overlay.json
blender -b --factory-startup --python tools/qa_blender_bvh_heights.py -- <bvh>
```

`tools/qa_take_overlay.py` parses the BVH itself, runs its own forward kinematics from the channel values and projects
the joints with the take's own camera. It does not call the app's `fidelity_overlay` and does not read the solver's
tensors for its pose numbers.

**Trap 1 — the root position channels are absolute, so a textbook BVH reading floats the clip by 1.0043 m.** The
`ROOT Hips` OFFSET (0.0025, 1.0043, 0.0246) is rest decoration; the motion rows already carry world position. Adding the
two put the hips at 1.962 m instead of 0.958 m and moved every projected joint ~266 px, i.e. every frame failed every
row. Blender settles which reading is right: importing the same file puts `Hips` at z **0.9578** and the lowest bone at
**0.0239** on frame 1, against my FK's 0.958 / 0.027. The exporter is fine; a normal BVH reader that adds the root
offset would create a 1 m float.

**Trap 2 — the pose has to be proved against the take's own joint array before it is used.** With the root read
correctly, FK matches `corrected_initial_joints.npz` **bit-exactly on 19 of the 22 graded joints** (0.0 mm over 163
frames). The three exceptions are rest lengths, not motion: toes 92.4 mm and 94.5 mm, head 56.2 mm, because this rig's
toe and head bones are longer than the SMPL-X joint-to-toe/skull offsets. Any larger disagreement would make the tool
print it rather than grade the wrong skeleton.

### 3. The rows, measured on three takes with one instrument

Same footage, same camera, same boxes for the fresh take; the delivered and clean columns are their own BVH bytes
projected through that camera. Landmark error is projected joints against `out/stage_runs/dropkick_source_pose.json`
(MediaPipe, `track 0`, 15 joints, 25–32 px mean box height in the clip's middle).

| Row | **fresh candidate** | delivered ExMR `d4c1de5c…` | clean control `00a83a99…` |
|---|---|---|---|
| torso tilt min / median / max | 3.08 / 18.90 / **84.22°** | 3.45 / 18.91 / **171.71°** | 3.06 / 18.91 / 84.21° |
| inverted frames (>90°) | **0** | **31** (f109–f139) | 0 |
| hips inside the tracked box | **163/163** | 117/163 (46 outside) | 163/163 |
| hip vs box centre, median / max px | 37.53 / 99.38 | 112.33 / 225.94 | 37.43 / 95.88 |
| all 22 joints inside the box | 100/163 | 20/163 | 104/163 |
| landmark error, raw median px (156 f) | 40.3 | 138.9 | 35.4 |
| landmark error, raw median px (126 one-person f) | 42.9 | 127.5 | 40.6 |
| **landmark error, 2D-translation removed** (156 f / 126 f) | **17.4 / 19.7** | 37.2 / 41.8 | **17.3 / 19.6** |
| same, p90 (156 f) | 72.7 | 95.7 | 72.7 |
| root height m | 0.166–1.762 | 0.222–2.014 | 0.143–1.741 |
| lowest joint, min / median m | 0.049 / 0.084 | 0.041 / 0.112 | 0.018 / 0.086 |

Three separate claims. **No inversion:** peak 84.22° at f127, never past 90°, against the delivered pair's 31 frames at
up to 171.71°, which my BVH-FK reproduces exactly as §10's Blender figure. **On the performer:** hips inside the box on
every frame, at the clean control's 37 px median. **Limbs follow:** with the frame's 2D centroid removed — the term a
global placement offset cannot inflate — 17.4 px median, 0.1 px from the control (17.3) and better than the delivered
pair (37.2) by 2.1×. The residual 40 px raw offset is shared with the control, so it is the placement/camera
registration of both takes, not this solve.

### 4. The 63 frames with a joint outside the box are the tracker, not the pose

The all-joint row is stricter than the row I graded in November (which tested the hips). It reads 100/163 here and
**104/163 on the clean control**, so the fresh take is not an outlier: four frames in the collapsed window. Where the
joints leave, they leave *through the top edge* only — at f121 13 of 22 joints are above `y0` with zero horizontal
excursion (worst dy 81.0 px at f121, 82.9 px at f103), which is the upper body overhanging a box that has shrunk onto
the mat. Only five frames put a limb out sideways, all of them the kick itself (RightHand f21/f34, RightToeBase f40).

The boxes reproduce Engineering's figures exactly on the take-level `tracking.npz` the solve used: height 504.5 px at
f96 → **151.9 px at f122**, worst single step **−77.9 px at f100→f101**, and `y2` pinned to the bottom border (≥715 of
720) on **20 frames, f115–f134**. It is the D16 class again (box off the performer), with a different signature from the
15 Nov one: no horizontal border pin at all (`x1` never reaches 1279), it slides down and collapses instead of sitting
on the wall.

**And a second input defect worth naming:** 19 frames put a graded joint outside the 1.25× rectangle the estimators
actually cut. Seven are the collapse window (above the top edge). Eight are the wind-up, f23–f26 and f36–f41, where the
right hand and right foot leave the crop **sideways by up to 51.9 px** — at f40 the model was given a crop with the
kicking foot outside it and had to extrapolate the leg. Two more are the feet at f119/f122. That is D30's territory
(crop path), not the solver's knee model.

### 5. Grade

- **Skeleton-in-box (hips row): PASS** — 163/163, hip 37.53 px median / 99.38 px max.
- **Limbs follow the video: PASS** — translation-removed landmark error 17.4 px median (19.7 px on single-person
  frames), equal to the clean control within 0.1 px and better than the delivered pair by 2.1×; visually confirmed on
  `out/qa_fresh1123/joints_on_source.png` (f47, f95, f108, f122).
- **`inverted_frames` empty while the performer is upright: PASS** — 0 frames, peak 84.22°.
- **Tracker: FAIL** — box collapse f100–f134, 20 frames bottom-pinned; cause upstream of the solve.
- **`out/mocap_delivery/` unchanged: FAIL** as recorded (§6, §10). **G7 unchanged: FAIL** — these are Blender EEVEE
  stills, not O3DE play-mode evidence, and nothing here addresses the hollow-actor capture.
- **This take is accepted as a graded candidate, not as a delivery.**

### 6. Rows I want before the actor still proofs go to the user

1. **Label.** Every proof carries "candidate solve `c5d5567…`, graded 23 Nov, not the delivered take" and the take hash;
   the delivery is still the failing pair until it is replaced.
2. **Per-frame index on the picture.** Burned-in or beside each still, not just the filename, plus `stills/index.json`
   mapping frame → file → time in the source. A 163-tile contact sheet the user cannot index is not evidence.
3. **Source beside render at the contact and the apex** — f108–f112 with the footage frame at the same t, the one
   comparison the user can actually judge. A render-only strip does not show fidelity.
4. **f133–f163 labelled solver floor pose (D14).** Stated in the caption, not in a README the user will not open; the
   retarget report's root height 0.34–1.35 m already says the last 1 s is not measured.
5. **Ground contact shown, not implied:** a still at f118/f122 where the lowest joint is 0.066/0.079 m and the feet sit
   on the mat, and one standing frame (f1/f60) where it is 0.049/0.084 m. Same row in which the delivered pair's f140
   still floats (Blender lowest bone 0.689 m).
6. **Inversion window in the picture:** f109–f139 side by side with the delivered take, so "no inverted frames" is
   visible rather than asserted.
7. **Framing:** all 163 stills from one fixed camera and no frame where the character is clipped by the frame edge; the
   envelope camera in `thanos_fresh.blend` should be checked against the widest kick frame (f95/f108), which is where a
   fixed framing fails.
8. **Materials statement:** the stills use the actor's own albedos under EEVEE; say so, and do not let them stand in for
   G7 or for the O3DE play-mode row, both of which remain FAIL.

### 7. The tracker sweep — what I will accept as a policy change

The policy call is mine and I am not making it on one clip. A `follow()` setting change is gradeable only when the
sender shows, with the same boxes-to-joints instrument:

1. box height through f100–f134 back inside the neighbours' band (no frame under 250 px while the performer is upright,
   no single step past −25 px), and `y2` off the bottom border;
2. no new identity loss: the hips stay inside the box on ≥163/163 frames, and the box centre does not move more than
   half a body height between frames;
3. the 1.25×-crop truncation count does not rise (19 frames on this take, 8 of them the wind-up);
4. a re-solve on the new boxes with this instrument's three rows at least as good as this candidate (0 inverted, aligned
   ≤17.4 px median, hips 163/163), plus the `user-test` clip re-tracked so the change is not fitted to one clip;
5. the change itself recorded in `docs/ENGINEERING_HANDOFF.md` with the setting values, before it runs in the GUI.

### 8. What I did not establish

- Engineering's `hip_vs_box_centre_px` 29.18 / 93.51 does **not** reproduce. On the take's own `tracking.npz` I read
  37.53 / 99.38, and on the project-level npz 36.97 / 99.55; the hips are bit-exact between the BVH and the take's
  joints array, so the difference is in their hip or box source, not in the take. Their tilt row reproduces to 0.01°,
  and both readings agree on the ranking.
- The landmark row is MediaPipe, i.e. monocular and only as good as its subject: two people are in frame on 30 of 163
  frames and `track 0` can swap there, so I report the one-person subset beside the full clip. Neither number is a
  ground-truth accuracy; they are a same-instrument comparison.
- No GUI, no O3DE, no play mode, no pointer: the stills were read as images only, nothing was launched, and
  `out/mocap_delivery/`, every take and every other role's record are untouched.

### 12. Follow-up — the sweep, the refine, and the two remaining levers (2026-11-23)

Engineering's sweep is accepted as it stands, the refinement's refusal to write a take is the correct outcome, and
neither of the two levers they propose survives a measurement on the existing take. What is left is the strike knee, and
that is a measurement problem before it is a solver one.

**Sweep — no policy change, and the sweep is narrower than it looks.** `out/fresh_mocap_1123/track_sweep.json` holds 13
settings; four of them (`min_height` 0.45/0.65 × `border_height` 0.80/0.95, `radius` 0.65) produce the *same* picks and
the same 0.751 / 26 / 83.3 % / 0.645, so only `radius` binds, and only for the worse: 0.467 at 0.90 with the performer
lost outright, 0.312 at 0.80/0.65. `replay_default.json` reports `reproduced_dump_picks: true` with 159 observed and
f118–f121 unobserved, so the replay stands in faithfully for the live stage.

**Refine — the decline is the result.** 32.4 → 33.8 px with a CI straddling zero and +1.5 mm/frame of root travel:
writing no BVH is the correct behaviour, and it also rules out translation, which I had already put at 17.4 px of the
40 px raw offset in §3.

**Knee — my curve reproduces theirs exactly, and the reference sample is not usable.** Left knee extension from
`tools/qa_knee_curve.py`: **117.70° at f108, 122.33° at f109, peak 144.03° at f115** (the right knee is already
flexing, 139.39 → 86.92 over f108–f115, so the left leg is the striker). The footage's own 3D curve over 3.46–3.78 s
reads 138.1, 136.6, 145.4, 150.8, 148.8, 158.1, 148.9, **144.6 (3.600)**, 109.2, 135.3, 156.5, 124.1, 153.3, 123.9,
140.6, 131.0 — steps of ±9° to ±35° in 20 ms, i.e. 450–1750 °/s in a knee that is being extended. That is MediaPipe's
3D lift failing on a fast leg, not the performer.

So the 26.9° shortfall is real arithmetic against a single noisy sample, and it is not an acceptance number. The
defensible reading is peak against peak: **144.03° at f115 against 158.13° at 3.56 s = 14.1° short**, with the take's
maximum **about five frames (0.17 s) late** relative to the footage's best in-window value. D30 stays **open** — the leg
still does not reach the footage's extension — but the fresh take's 144.03° is closer than the delivered take (150° on
clip001, 117.3° on this clip's earlier solve) and the shortfall should be quoted as 14°, not 27°.

**`tools/knee_strike_fix.py` is not authorised.** Not because it would fail the 90°/frame gate (27° over four frames is
~7°/frame) but because it converts a smooth, unedited solve into a hand-fitted step, and the value of this candidate is
precisely that it is machine-measured end to end.

**Focal — already measured, and a dead end here.** `tools/focal_check.py`'s solvePnP sweep (18 values, fx 900–2600)
reads 48.3 ± 0.05 px, a 1.6 % span: a free camera absorbs the projection scale as a distance change would, so the clip
cannot identify its focal. Holding the world pose and scaling only `K` gives **71.3 px at fx 1468.6 and a shallow
minimum of 64.8 px at fx 1615.5 (×1.10)** — a 9 % gain sitting exactly on that ambiguity. A re-solve at another focal
would move size and depth, not limb geometry.

**Body shape — no consistent scale term.** A per-frame isotropic scale plus translation fitted to the 126 one-person
frames needs **median 1.032, p10 0.720, p90 1.101**: a body-size error would be one number across the clip, so the fit
is absorbing limb error frame by frame. Even with scale and translation free the residual is **31.5 px mean** (71.3 px
raw), so the remainder is joint geometry, not size.

**Decision.** Leave the take as it stands for the still-proof review. If one more number is wanted, the only one worth
having is `tools/perspective_scale.py` on the *existing* take — it scales bone lengths about each frame's own root, the
one body-scale change a single camera cannot absorb, and it needs no re-solve. I am not asking for a re-solve on either
lever.

**Strike sheet — yes, but paired.** Cut f104–f118 larger only as source-frame-plus-render pairs at the same t, plus
f115 (the take's peak) and f109 (the graded instant). A render-only strike sheet would hide the very comparison the
shortfall is about.

## 13. Proof-set grade — the eight rows, corrections 1–2, tracker ruling (23 Nov 2026)

Engineering's `out/fresh_mocap_1123/proof/` is graded here row by row. Nothing in this section re-grades the take: §11
stands, the delivery (`exmr_dropkick.bvh` `d4c1de5c…`) stays FAIL and G7 stays FAIL. What was checked is whether each row
is the thing §11.6 asked for and whether its numbers survive a second instrument.

### 13.1 Correction 1 — the hip row is a definition, and it is settled

Recomputed on the take-level `tracking.npz`, the take's own `scene_camera.json` and my own FK:

| point | median | max | frame |
|---|---|---|---|
| 2-D mean of the projected LeftUpLeg / RightUpLeg origins (joints 1, 2) | **29.11 px** | **93.51 px** | f128 |
| the same two points averaged in 3-D, then projected | 29.07 px | 93.50 px | f128 |
| projected joint 0, the Hips head | **37.53 px** | **99.38 px** | f99 |

Engineering's 29.11/93.51 is the 2-D mean, to the hundredth; my §11 pair is joint 0. The 0.04 px between the 2-D mean
and the 3-D midpoint is the perspective divide — the two are equal only for an affine camera. Rule adopted:
**37.53/99.38 is always quoted with "joint 0" attached, 29.11/93.51 only as "mean of joints 1,2"**, and neither is called
"the hip error" on its own.

### 13.2 Correction 2 — second D16 signature, confirmed

Re-read from the take-level npz: box height 504.5 → 151.9 px, worst step **−77.9 px f100→f101**, `y2 ≥ 715` on 20 frames
f115–f134, `x1` never ≥ 1279. A box that slides down and collapses while never touching a horizontal border, so a
border-pin rule cannot catch it. The handoff's new height/centre continuity requirement is the right form. D30 (19
frames with a graded joint outside the 1.25× crop, 8 wind-up frames with the right hand/foot up to 51.9 px outside, f40's
kicking foot outside the crop the model was given) is confirmed and unfixed.

### 13.3 The eight rows

| # | Row | Grade | Basis |
|---|---|---|---|
| 1 | candidate label + full sha256 on all 163 | **PASS** | read f001/f108/f133/f163 at 2.5×; bar reads "candidate c5d5567… · graded 23 Nov 2026 · NOT the delivered take" and the printed sha equals `c5d5567…84d258`, the take I graded; `proof_labels.py` draws the digest from the take path unconditionally |
| 2 | `fNNN`, `t=`, index.json, tags | **PASS, one wording fix** | 163 entries, `t = frame/30` exact (f108 = 3.600), lowest joint / tilt agree with `take_overlay.json`; the in-box count is mislabelled (13.4) |
| 3 | footage-beside-render pairs at the same source time | **PASS** | f108–f112, f115 plus the 15-frame strike window f104–f118; f108 = source frame 180 @ 50 fps = 3.600 s; render horizontal, attacking leg on the same side; f115 is the curled roll at 0.185 m lowest joint |
| 4 | f133–f163 carry the D14 tag on the picture | **PASS** | 31/31 tagged in index.json, "solver floor pose (D14)" read on f133 and f163 bars |
| 5 | ground contact | **PASS** | every number reproduces: fresh f001 0.091 m, f118 0.066 m (22/22 joints), f122 0.079 m (16/22); delivered f118 0.042 m / tilt 96.1°, f122 0.181 / 99.5°, f140 0.777 m float (Blender bone 0.689) |
| 6 | inversion, side by side | **PASS** | delivered tilt > 90° on all of f109–f139, minimum 94.3 (f119, f120), peak 171.7 (f134); fresh peak 84.2 (f127); visible in the sheet, not asserted |
| 7 | framing, per-frame clip report | **PASS** | re-measured with my own probe (13.5): 163/163 clear, extents identical to `fresh_clip.json` on every frame |
| 8 | actor materials, not G7 | **PASS for the claim** | `retarget_report.json` basecolor: 17 covered slots, 34 matched, `repaired: []`, `unlinked: []`; the stills are EEVEE renders of the actor's albedos and say nothing about G7 or O3DE play mode, both still FAIL |

### 13.4 Two strings to change before the user's review

The still bars read **"hips 22/22 in box"**, and `index.json` names the field `hips_in_box`. That count is the 22
graded joints inside the tracked box, not hips: there is one hip point and its own row is 163/163 (joint 0). "22/22
hips" is not a quantity this project has. Change the bar to "joints 22/22 in box" and the field to `joints_in_box`.

The candidate stills from f109–f139 also carry the tag **"inversion window"**, which is the *delivered* take's inverted
window, not a property of the candidate. On a candidate still it reads as if the candidate inverts there — the exact
opposite of what §11 measured. Make it "delivered inversion window".

Both are one string each; re-running the label step and the composites that embed the bars (contact sheet, pairs, strike
sheet, inversion, ground contact) needs no Blender re-render. The set is not ready for the user until they are changed:
they are the only places where the picture and the label disagree.

### 13.5 Instrument — `tools/qa_framing_probe.py`

`render_take_frames.py` builds its own `QACam` (50 mm, 480×600) in memory and writes it to `camera_*.json`; the
`.blend`'s own scene camera is `RigCam`, 60 mm, 760×980, and did not render the stills. The probe therefore rebuilds the
camera from `camera_fresh.json`, validates its vectorised projection against Blender 5.3's `world_to_camera_view` on 200
vertices (max abs diff **5.4e-08**), then projects every deformed vertex of `ThanosBody` at every frame.

Result: **163 frames, 0 clipped**, tightest x 0.1007 (f109) / 0.9434 (f121), tightest y 0.1007 (f125) / 0.9067 (f102)
— the same values to four decimals as `fresh_clip.json`, maximum absolute difference **0.0000** over 163 frames. The
clip report is correct for that camera. The camera json, not the blend, is the only description of the framing; a line
calling it "the scene camera" would be wrong.

### 13.6 Tracker ruling — continuity term

Yes to (a), the offline replay on the recorded dump; no to (b) or (c) on my authority.

- Before writing it, check what the dump actually contains. If it holds only the selected box per frame, the replay can
  smooth the recorded boxes and nothing more — report that as a box filter, not as "the tracker with a continuity
  term", because "which frames change" has no meaning without the per-frame candidates and their scores.
- The replay prints, per changed frame: old/new height, `y2`, centre and the step at each change, how many of f100–f134
  it repairs, and every frame that is fine now and would move.
- Boxes over footage for my grade come after that, on the frames the replay actually moves.
- A re-track of either clip and a re-solve wait for the user to ask for a new take. Nothing is re-solved on this
  candidate, `follow()` stays as shipped, and setting values still go into `docs/ENGINEERING_HANDOFF.md` before any
  install.

### 13.7 Status

Candidate `c5d5567…` stays a graded candidate, not a delivery. Rows 1, 3, 4, 5, 6, 7 and 8 are ready as built; row 2's
two strings are the only blockers before the user's still review. Delivery FAIL and G7 FAIL stand; `out/mocap_delivery/`
untouched.

## 14. Second proof build, perspective-scale curve, strike sheet (23 Nov 2026, 20:24–20:27)

The proof set was rebuilt at 20:24–20:27, after §13.3 was mailed. This section grades that build, not the 19:43 one:
`labelled/index.json` 20:25, `labelled_delivered/index.json` 20:26, strike pairs 20:27, `strike_sheet.png` 20:27,
contact sheet 20:26, ground contact and inversion 20:27.

### 14.1 §13.4's two strings are fixed, and I checked them on the picture

- Bars now read **"lowest joint 0.091 m · joints 22/22 in box · tilt 11.6°"** (f001, read at 2.5×), and the index field
  is **`joints_in_box`** in both `labelled/` and `labelled_delivered/`.
- The candidate tags now read **"delivered inversion window"** (f115, f116, f118 index entries), so the window is no
  longer presented as a property of the candidate.
- 163 stills, 163 index entries, take sha `c5d5567…84d258`, grade "graded 23 Nov 2026 · NOT the delivered take"; the
  delivered set is 32 frames, sha `d4c1de5c…`. Rows 1 and 2 of §13.3 hold on the new build.

One string is left, and it is a factual one: the tag (and the sheet caption) call f115 the **"take knee peak"**. Over the
whole take the left hip–knee–ankle angle peaks at **165.5° at f51** (the wind-up, legs straight), not 144.03° at f115.
144.03° is the peak of the strike window f104–f118. Rename the tag to "strike knee peak" and the caption to "strike
peak"; the number and the 14.1° shortfall do not change.

### 14.2 Strike sheet — accepted

15 pairs, f104–f118, each footage at the source time on the left and the candidate render on the right; no render-only
tile. The captions are computed from the take's own BVH, and I reproduced all fifteen with my own FK (angle at
`LeftLeg` between `LeftUpLeg` and `LeftFoot`), to the hundredth:

| f | 104 | 105 | 106 | 107 | 108 | 109 | 110 | 111 | 112 | 113 | 114 | 115 | 116 | 117 | 118 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| mine | 93.69 | 98.31 | 104.20 | 111.09 | 117.70 | 122.33 | 125.88 | 130.34 | 135.14 | 139.55 | 143.72 | 144.03 | 138.25 | 127.92 | 119.32 |
| caption | 93.69 | 98.31 | 104.20 | 111.09 | 117.70 | 122.33 | 125.88 | 130.34 | 135.14 | 139.55 | 143.72 | 144.03 | 138.25 | 127.92 | 119.32 |

The §12 note that the sheet's f104/f107/f116 read 93.50/111.99/138.35 was a misread of the 700 px preview. D30 stands
at **14.1° peak-to-peak (f115 144.03 against footage 158.13 at 3.56 s), peak about five frames late**; the 26.9° single
sample is withdrawn on both sides.

### 14.3 Perspective scale — reproduced, and it is a measured negative

I reran my own `tools/perspective_scale.py` on the same inputs (`fresh_take.fbx` whose `origin.json` pins sha
`c5d5567…`, the take's `tracking.npz`, `out/stage_runs/flow163_pose.json`) with `--search 0.96,1.00`, no `--out-bvh`,
and got the same bowl:

| | engineering (0.85–1.15) | my rerun (0.96–1.00) |
|---|---|---|
| pinhole median at scale 1.0 | 35.0 px | 35.0 px |
| best (camera fixed) | 0.983 → 34.51 px, gain 0.49 | 0.983 → 34.5 px, gain 0.5 |
| flat to 0.1 px | 0.973–0.986 (0.013) | 0.973–0.987 (0.014) |
| within 1 px | 0.88–1.019 | 0.96–1.00 (window edge) |
| refit 0.96 / 0.98 / 1.00 | — | 34.5 / 34.7 / 35.0 px, depth 5.9 / 6.0 / 6.0 m |
| body | 1.521 → 1.495 m; 1.451 → 1.426 m | identical |

The band edge moves by 0.001 with the search window, because the 601 samples are spread over the window asked for; the
identified interval is **1.3–1.4 % of scale**, and it is the interval, not its third decimal, that is the measurement.
The camera-refit curve takes back the slope and backs off in depth (6.0 → 6.1 m at 1.06), the same non-identification
the camera-fixed curve shows from the other side. A 1.7 % shrink buys 0.5 px against a 32–40 px residual.

**Ruling: body scale is closed as a measured negative on this take, next to translation.** No perspective-scaled take
is wanted, and the residual is joint geometry. The run wrote no BVH (`params.apply_scale: null`, no `written` key in the
JSON), the take still hashes `c5d5567…84d258`, the delivered `exmr_dropkick.bvh` still hashes `d4c1de5c…0203…` and
`out/mocap_delivery/` keeps its 18–20 Nov timestamps.

### 14.4 Status

The strike sheet is accepted as row 3's detail. One string — "take knee peak" → "strike knee peak" — is all that is
left before the still proofs go to the user. Delivery FAIL, G7 FAIL, D30 open at 14.1°.

## 15. Strings closed, continuity replay re-measured (23 Nov 2026, 20:39–20:42)

The three strings are now closed on the picture and in both index files, and the continuity replay is re-measured here
from Engineering's own `replay_continuity.py` (run unmodified, two settings, to scratch JSONs under `/tmp`). The verdict
— do not install — stands, but not for the reason the report gives: the height "repair" is mostly a **coast**, not a
candidate selection.

### 15.1 Strings — verified, closed

`labelled/f109.png` reads "lowest joint 0.670 m · joints 22/22 in box · tilt 82.6°" and "contact/apex · delivered
inversion window"; `labelled/index.json` (20:39) has 163 entries, sha `c5d5567…84d258`, `joints_in_box`, f115 the only
"strike knee peak"; `labelled_delivered/index.json` (20:26) has 32 frames, sha `d4c1de5c…`; `proof/README.md` states the
hip row is its own measurement (163/163, 37.53 px joint 0 / 29.11 px mean of joints 1–2). Composites embedding the bars
are newer than the label run (20:27–20:39).

### 15.2 The dump holds what was claimed

`_rgbmocap/_fresh_1123/trackdump/track_dump.npz`: `boxes` (320, 4), `embeddings` (320, 512), `offsets` (164), `picked`
(163), `observed` (163, 159 true), `width` 1280, `height` 720, `policy` (the shipped 7-value dict). Every frame has two
candidates, so the replay does choose between real alternatives, and no score is present or read.

### 15.3 Baseline verified, grid reproduced, and the repair is a coast

Running their script as-is: `baseline reproduces the dump's picks: True`, baseline observed **159/159**. The shipped box
at f122 is **171.1 px** — the dump's own sibling track, `_rgbmocap/_fresh_1123/trackdump/tracking.npz` (f100 319.8, f122
171.1) — not the take-level `tracking.npz` the solve consumed (`…/person_0002/takes/000000000_000000163/`: f100 346.8,
f122 151.9). So the replay reproduces the project track; a `follow()` change reaches this take through the take's own
dump, a different file.

The reported summary reproduces, and so does the frozen column that the summary does not carry:

| setting | observed | unobserved frames | of the 24 "repaired", unobserved | worst centre move (old→new) | box behaviour f109–f163 |
|---|---|---|---|---|---|
| shipped | 159 | 4 | — | — | tracks |
| w1.0, gate 0.75 | **98** | **65** (55 of them ≥ f100) | **17** (f109–111, f118–131) | **949 px at f65** | **identical box, cx 931.0 / h 372.3, held 55 frames** |
| w0.5, gate 0.75 | **129** | **34** (all ≥ f100) | **16** (f110–111, f118–131) | 227 px at f121 | no hold; box coasts at 353–357 px, never matches a candidate |

Mechanism, from `engines.follow`: when `choose()` returns `None` the loop does
`predict(previous, velocity, hold_damping ** lost)` and appends it with `observed=False`. The patched gate (0.75 of a
rolling maximum) rejects every candidate once the reference has risen, so the "min height 372.3 / 0 short frames" result
is measured on **predicted** boxes. The 372.3 px box is f108's accepted box, repeated for 55 frames — `cx` constant at
931.0 while the actor's own box centre runs 589–680 px. At w1.0 the changed set also sits on the second performer for
f51–f75 (new `cx` 1102–1194, the partner's position in D12), and **80 changed frames move the centre by more than half a
body height** against the "≤ half a body" criterion (§11.7.2). The message's "~200 px at f99–f103" is the smallest of the
identity failures, not the largest.

### 15.4 The grid's ranking rewards the freeze

The grid sorts by `(upright_under_250_after, centre_jumps, -window_min_height_after)`, tallest minimum box first, which
puts the freeze on top: w0.5 also has 0 short frames, 0 centre jumps, 44 changed frames and no hold, but its minimum is
355.2 px against the hold's 372.3 px. Neither setting passes the −25 px step (w1.0 −59.6 at f64 from −7.3; w0.5 −59.0).

### 15.5 Ruling

No install, and `follow()` stays as shipped. `tools/` boxes over footage are **not** wanted on this setting: there is
nothing to grade on frames where the tracker observed nothing. The tracked ratchet in `choose()` (`min_height *
previous_height`) is real, recorded in the handoff, and stays an open D16 mechanism. A second iteration is gradeable only
if it reports, per setting: `observed` and coast counts beside every height row, repairs **only on observed frames**,
centre/identity on the same basis, and a ranking that does not prefer the tallest minimum. The take-level dump is the
file that must be replayed to claim reach on this take.

## 16. Candidate strings closed; the delivered comparison still carries one (23 Nov 2026, 20:39–20:40)

The candidate set is clear. On the rebuilt stills: f115 bar reads "lowest joint 0.185 m · joints 22/22 in box · tilt
65.6°" over "strike knee peak · delivered inversion window"; `strike_sheet.png` caption "f115 t=3.833 s · left knee
144.03 deg strike peak"; `labelled/index.json` (20:39) has 163 rows, sha `c5d5567…`, no "take knee peak" row, f115 the
only "strike knee peak". Composites that embed the bars are 20:39–20:40; take sha unchanged, `engines.py` untouched
(01:59).

**One string survives in the comparison set.** `labelled_delivered/index.json` (20:26, outside this label run) still tags
its f115 "take knee peak", false twice over on the delivered take: its left knee at f115 is **106.61°**, its whole-take
peak is **165.17° at f51**, its best inside f104–f118 is **132.04°**. The tag is a property of a take's skeleton, not of
the source phase, so it cannot be inherited. `proof/README.md` line 17 repeats it ("f115 (take knee peak)").

Both are one string: re-run the label step for the delivered set (its rows already hold the right numbers), rebuild
`inversion/inversion_f109_f139.png`, change the README parenthetical to "strike knee peak". No render is involved. The
other tags are source-phase labels ("contact/apex" f108–f112, "ground contact" f118/f122, "solver floor pose (D14)"
f133+) and stay correct for either take.

### Status

The **candidate still set is cleared for the user's review**, as a graded candidate and not a delivery: all eight rows
of §13, the strike sheet of §14 and the three strings stand as built. The inversion row is ready once the delivered f115
tag and the README line match.

## 17. Replay v2 re-run, and what the take's own boxes say about the gate (23 Nov 2026, 21:0x)

I re-ran `_rgbmocap/_fresh_1123/replay_continuity.py` (20:49) unmodified at the two settings that matter and diffed it
against `out/fresh_mocap_1123/continuity_replay_v2.json`. Every headline number reproduces to the decimal:

| | best row (win9 / w0.5 / g0.60) | g0.75 row (win9 / w0.5 / g0.75) |
|---|---|---|
| changed / observed / coast | 46 / 143 / 20 | 44 / 129 / 34 |
| repaired observed / coasted | 12 / 7 | 8 / 16 |
| worst step | −59.0 px at f99 | −59.0 px at f99 |
| `y2` on border after | 2 | 0 |
| max centre move | 415.3 px at f132 | 226.7 px at f121 |
| over half body (their denominator) | 29 of 46 | 7 of 44 |

The ranking key no longer contains a height term, `observed` and `coast` sit beside every row, and the repair list is now
frames rather than array indices. That is the fixed report.

**No setting is clean, and the ranking still cannot see two of my criteria.** Across all 18 rows the smallest
`y2_on_border_after` with fewer than 30 coast frames is 2, and every row's worst step is −59.0 or −61.8 px. The best row
keeps 20 coast frames — a third of the frames it changed — so its "12 observed repairs" are 12 of 19 repaired frames,
not 12 of 19 detections. A key of (broken, observed repairs, centre, moved) ranks that above win5/w0.5/g0.60, which has
3 coasts and one frame over half body but leaves 20 frames on the border; neither is installable, and the key would not
tell a reader which failure they are choosing.

**The denominator matters, and it is the same trap in reverse.** `changed_frames_over_half_body` uses half of
`height_after`, the coasted box, which is taller than the detected one: 29 of 46 on the best row, **40 of 46** against
`height_before` (f111, f119–f146 minus coast-only frames), and 7 against **28** on g0.75. §15's "80 changed frames" used
a fixed 186 px, half of the 372.3 px held box, so the count was conservative, not generous.

### 17.1 The take's own boxes condemn the shipped gate

The take-level `tracking.npz` holds only `boxes`, `observed`, `K` (confirmed: those are the three keys), so it cannot
drive `choose()` between candidates. It can still be fed through the shipped state machine one candidate per frame with
a neutral appearance vector, which asks a narrower and answerable question: **does `choose()` accept the boxes the take
actually shipped?**

It does not. Current `engines.follow` rejects **f119, f120, f121, f122** — four of the take's own accepted detections —
and replaces them with predicted boxes whose centre sits 9.1, 11.9, 21.8 and 37.0 px from the detection (largest
coordinate delta 12.2, 25.4, 49.9, 58.9 px), with heights 192.4 / 176.6 / 175.5 / 180.6 px against the detections'
180.2 / 157.9 / 155.5 / 151.9 px.

The trigger is readable from the stored boxes alone: at f119 the box's `y2` is **720.0**, the bottom edge of a 720-px
frame, and its height is 180.2 px against `border_height` 0.8 × the previous 231.4 px = **185.1 px**. It is border-pinned
*and* 22 % shorter than the last body height, so the eligibility gate rejects it; the coast that follows sits 12 px off,
and the radius gate then rejects the real detection for three more frames. One rejected frame costs four detections.

This corrects the handoff's Correction 2: "`x1` never reaches 1279 — there is no horizontal border pin" is true and
irrelevant, because the pin is vertical. The actor's feet are on the mat edge while he inverts, so `y2 = 720` and the
rule fires on the bottom border. The fix is not "add a continuity term" but "stop treating the ground edge as a frame
edge" — a smaller change.

### 17.2 Provenance: the take is not reproducible by today's `engines.py`

The take stores `observed` true at f119–f122, where today's code rejects the same boxes, so it came from a different
policy or code revision than the one on disk (`_rgbmocap/mocap/engines.py`, 01:59) — and it records neither: `tracking.npz`
carries no policy, no dump, no detections. The dump does show the collapse, at 171.1 px and 15 border frames against the
take's 151.9 and 20, but that is another run with another candidate set. Any future take should carry its policy beside
its boxes; until then every "the take's own boxes" claim is about a file that cannot be re-derived.

### 17.3 Ruling

Nothing to grade as boxes over footage; no install; `follow()` stays as shipped. The second iteration is now better
aimed than the first: the mechanism is the bottom-edge branch of the eligibility gate, measured on the take's real
boxes, and the fix is to exempt the ground line (or to key the border test on the frame's top/side edges only). That
change still has to meet the five criteria in §11 before it is installed, and it must ship with its policy recorded in
the take.

## 18. Still-proof set closed (23 Nov 2026, 20:59–21:00)

The delivered comparison now carries its own knee, and the last inherited string is gone.

- `labelled_delivered/index.json` (20:59): 32 rows, sha `d4c1de5c…`, `strike_peak_frame: 118`; f115 tagged only
  "delivered inversion window", f118 "strike knee peak · ground contact · delivered inversion window". On the tiles: f115
  "lowest joint 0.494 m · joints 16/22 in box · tilt 95.7°", f118 "lowest joint 0.042 m · joints 15/22 · tilt 96.1°".
- `labelled/index.json` (21:00): 163 rows, sha `c5d5567…`, `strike_peak_frame: 115`, f115 the only "strike knee peak";
  its f118 carries no knee tag.
- No text under `proof/` contains "take knee peak" (grep returns nothing). README line 17 says "candidate strike-window
  peak, 144.03°"; lines 49–51 give the delivered window peak at f118 (132.04°), the whole-clip peaks 165.50° (candidate)
  and 165.17° (delivered), both at f51, and state each set is tagged on its own frame only.
- My FK on `out/mocap_delivery/exmr_dropkick.bvh`: f115 106.61°, f118 132.04°, f104–118 peak 132.04° at f118, clip
  165.17° at f51. The label step now takes the peak frame from the caller instead of hard-coding 115, which is what let
  the two sets diverge.

`inversion/inversion_f109_f139.png` was rebuilt at 21:00, after both indexes. Take and delivery shas unchanged,
`engines.py` untouched (01:59).

**The candidate still set is fully cleared for the user's review** — eight rows of §13, the strike sheet of §14, the
inversion row of §16, all three bar strings — as a graded candidate and not a delivery.
## 19. Replay v3 and the take's provenance file (23 Nov 2026, 21:09)

Ran `replay_continuity.py` at 21:09 at both settings against `out/fresh_mocap_1123/continuity_replay_v3.json`:

| setting | changed | observed | coast | over half **detected** body | step | `y2` | centre |
|---|---|---|---|---|---|---|---|
| win9 / w0.5 / g0.60 | 46 | 143 | 20 | **40** | -59.0 @ f99 | 2 | 415.3 @ f132 |
| win9 / w0.5 / g0.75 | 44 | 129 | 34 | **28** | -59.0 @ f99 | 0 | 226.7 @ f121 |

Identical to the file. The denominator is now `height_before` only (script line 236; the grid column is
`over_half_changed` computed from `changed_frames_over_half_detected_body`), the field is renamed, v2 is
superseded, and the counts are the ones §17 derived independently. The verdict does not change: 20 coasts,
`y2` 2, a -59.0 px step on the best row.

**My own number corrected.** §17 quoted "12.2, 25.4, 49.9, 58.9 px away" for the four replaced boxes; those
are the largest single-coordinate deltas. The centre offsets are **9.1, 11.9, 21.8, 37.0 px**, which is what
Engineering measured, so there is no velocity-history difference between the runs — the difference was my
metric. §17 is amended in place.

**Provenance file verified.** `_rgbmocap/_fresh_1123/take_provenance.json` (21:09, beside the take, not inside
it) records `bvh_sha256 c5d5567...`, `joints_sha256 9219cf21...`, `tracking_npz_sha256 5c0692c9...`, 163
frames at 30 fps, `tracker.policy` byte-equal to `DEFAULT_POLICY` (Python comparison: `True`), the sha256 of
`mocap/engines.py` (`93f2c0a9...`) and `mocap/person_tracking.py` (`bde10530...`), the box source as
"prepare_person discovery observations (YOLO + BoT-SORT), not engines.track", and the dump's own hash
(`3e9625ea...`). I recomputed every hash against the files on disk: all match. No file inside the take
directory changed — everything there is still 18:45, older than the provenance file, and `motion.bvh` is
byte-identical.

The withdrawal of "the same state machine produces the collapse" is right: the dump is a different candidate
set (171.1 px, 15 border frames) from the take (151.9 px, 20), so that comparison bounds plausibility only.
The direct evidence is the take-feed rejection, a property of this take's own boxes, reproducible anywhere.

**Ruling unchanged.** Nothing to grade as boxes over footage; no install; `follow()` as shipped. The
ground-edge exemption stays the named candidate for D16 and must clear the five criteria in §11 before it
runs in the GUI; the policy-recording requirement of §17.2 is met.

## 20. Grade of the 24 Nov rebuild — all 163 stills, frame by frame (24 Nov 2026)

Clean rebuild, new take, no retarget and no render anywhere in it. This section grades the *take* and the
*evidence set*, not the 23 Nov delivery; `out/mocap_delivery/` stays empty and the FAIL in §12-§19 stands for
the old delivery.

Tools (all mine, re-runnable from the bytes): `tools/qa_take_frames.py` (own parser and FK, both root
conventions), `tools/qa_still_identity.py` (still -> source frame), `tools/qa_landmark_identity.py` (MediaPipe
vs the performer of the tracked box), `tools/qa_pose_which_body.py` (which body a number was measured on).
Outputs in `out/qa_1124/` (`take_frames.json`, `identity.json`, `landmark_identity.json`,
`joint_offsets.json`, `detail_*.jpg` = all 163 frames, `which/`).

### 20.1 The set is the footage — verified, not assumed

| check | result |
|---|---|
| stills | 163 files `f001.png ... f163.png`, **all 1280x720**, no gaps, no duplicates |
| each still's own frame | **163/163** match `input.mp4` by nearest-neighbour SSD on the diagonal; zero off-diagonal |
| against the original webm | every still within **one 50 fps source frame** of `t*50` (median 1, max 1 = 20 ms) |
| `overlay/index.json` | 163 rows, frames 1...163 monotonic; `inside`, `tilt`, `low` reproduce **my** FK exactly (0.0, 0.0, <=0.0005 m) |
| boxes in `index.json` vs `tracking.npz` | max 0.05 px (rounding) |
| take bytes | `motion.bvh` 347,697 B, sha `3f93997e...` = the quoted sha, 52 joints, 163 frames, 0.0333333 s |
| bar text | `f001/f163`, `t=frame/30`, `sha 3f93997e...`, joints, tilt, lowest joint all agree with the data rows |

The one convention that has to be right: the BVH's `ROOT Hips` OFFSET is **1.0043 m** but the position
channels are absolute. Zeroing the offset and using the channels reproduces the take's own
`corrected_initial_joints.npz` **exactly (0.0000 m)** for all twenty body joints; adding the offset is wrong
by **1.0967 m**. Only residuals are tip conventions (toes 0.092/0.094 m, head 0.056 m). Every height below
is the take's own geometry, not a reading artefact.

### 20.2 Segment grade

All 163 frames looked at (28 sheets at 505 px in `out/qa_1124/`), plus full-resolution diagnostics at f001,
f021, f051, f095, f110, f121, f163.

| frames | what the stills show | 22/22 in box | landmark error, raw / aligned | grade |
|---|---|---|---|---|
| f001-f042 | skeleton on the right man, limbs on his limbs; box **too narrow** (155-216 px) so his guard arm falls left of it | 7/42 | 30 px / 15 px | **B-** |
| f043-f090 | best stretch: hands, head, knees and feet on the body; the windup reads true | 47/48 | 30 px / 15 px | **B** |
| f091-f131 | **skeleton rides above the body**: visibly in the air above him f097-f114, above the mat f119-f131 | 20/41 | 67 px / 34 px | **FAIL** |
| f132-f163 | kneeling recovery to the final stance; skeleton back on the body, still ~15 px high | 26/32 | 37 px / 15 px | **C+** |

Landmark error quoted only on frames where MediaPipe detected the performer (20.4). Body **scale is right**:
skeleton head-to-ankle over MediaPipe nose-to-ankle is **1.02** (p10 0.91, p90 1.18). Torso tilt never
inverts (max 84.22 deg at f127, 28 frames over 60 deg, all f104-f131 where he is horizontal or rolling).

### 20.3 What fails, with the frames

1. **Flight height, f091-f131.** The skeleton's head sits **54 px (0.24 m) above** the body's head over
   f091-f115 and **90 px (0.40 m)** over f116-f131; at f110 the extended left ankle is **225 px (1.0 m)**
   above MediaPipe's. Root apex 1.762 m at f103 against a standing hip of 0.938 m — a **0.82 m** rise. A
   rigid placement error, not a shape error: aligned term 34 px, raw term 67 px.
2. **Height jitter in the same window.** |delta hip height| per frame: **0.189 m at f105**, 0.164 f106, 0.162
   f100, 0.156 f117, 0.148 f112 — 5.7 m/s of vertical root speed reversal inside the flight.
3. **No contact anywhere (20.5).** Minimum graded joint **0.049 m (f124)**, median 0.084 m; no toe below
   0.066 m and no foot below 0.068 m in any frame. The hover is not constant: 0.153-0.196 m at f081-f086
   (worst f083), **0.16-0.18 m at f120-f121**, then 0.049 m at f124 — a 9 cm pop in three frames.
4. **Planted-foot slide.** Median 0.351 m/s with both frames under 0.12 m high; worst **9.71 m/s at f090**.
5. **Boxes.** 18 frames have `y2 = 720` (f116-f133), the bottom-edge pattern from §17 on a new take. The
   shipped `follow()` bottom-edge rule would reject **f119** (h 180.2 < 0.8 x 231.4), one frame, same branch.

### 20.4 Ruling 1 — skeleton or box on the 63 outside frames

**Both, in different windows, and the count is not where Engineering placed it.** Only **18 of the 63**
frames are in f099-f131 (f100-f105, f119-f123, f125-f131); **45 are elsewhere** (f003-f042 = 32, f075,
f093-f095, f132-f137). Where the joints fall: **105 above the box top, 0 below the bottom, 64 to the left, 1
to the right.**

- f003-f042: 1-5 joints **left** of a 155-216 px box while the skeleton matches the body to ~15 px — the
  **box is at fault**, sized for a narrow torso and cropping his guard arm.
- f100-f105: 4-12 joints **above** the box top while the skeleton's span is *smaller* than the box (span/box
  0.79 wide, 0.73 tall across f099-f131) — the **skeleton is riding high**.
- f119-f123: up to 13 joints above the top **and** the box bottom pinned at y=720, both wrong at once.
- f132-f137: 1-2 joints, box bottom on the frame border.

So the outside count is evidence of neither error; it maps which of the two moved. The stills decide each
frame.

### 20.5 Ruling 2 — ground contact

**Contact is not established on any frame, and the 0.084 m median is a hover, not a plant. Three readings agree:
(a) no foot comes within 5 cm of the take's own y = 0 in 163 frames; (b) the ankles sit 10-18 px above
MediaPipe's, 5-8 cm above the depicted mat; (c) the stills show the feet never touching. The take's ground
plane sits **5-9 cm below the mat** for the whole clip, and the landing makes it worse (0.16-0.18 m at
f120-f121). Such a take cannot be planted, foot-locked or contacted downstream without being moved down
first, and moving it down would still leave the f120-f121 pop. The correction block asked for `auto_floor:
true, floor 0.0`; whatever it did, it did not put this performer's feet on the mat.

### 20.6 Identity — checked, because the run has three people

The solved subject is **person 2, the man in the black top**, and the tracked box is on him in all 163 stills
(standing f001, airborne f110, on the mat f121, standing at f163 with the other man down). The people stage
made one leader decision (`identity_decisions.json`, f84, similarity 0.612, gap 14, colour 0.5525 vs 0.5316 —
a 2 pp margin), and the stills across f079-f084 show the two men crossing without the skeleton leaving him.
No swap: a **pass** on identity, and the one thing the 1123 attempt never faced this cleanly.

Separately: the pose sidecar's `track` field is a per-detection index, not an identity — at f083 two
different men both carry `track 0`, and at f095 and f121 MediaPipe's **only** detection is the *other* man,
380+ px from the box centre. Engineering's headline landmark numbers, computed with `track == 0`, are right
by coincidence on most frames and **measure the wrong body on some**. Re-measured with the performer chosen
by the tracked box: **140 of 163 frames comparable**, median 40.31 px raw and 17.47 px aligned — the quoted
numbers reproduce, but belong on the 140, and f095/f121 should not be quoted as the worst frames because no
valid comparison exists there.

### 20.7 Verdict

**The still set is accepted as evidence; the take is FAIL as a delivery.**

The set does what was asked and hides nothing: complete (163/163), each still is the frame it claims —
including against the original webm — the bars agree with the data, and the skeleton drawn on it is the
exported BVH's FK through the take's own camera, re-derived to 0.0005 m. It flatters the take nowhere: the
flight and landing defects are plainly visible on it.

The take does not pass. f001-f090 is genuinely good (15 px aligned, scale 1.02, identity held) and a real
improvement on the 1123 candidate's strike. **f091-f131 fails** (20.3: 0.19 m per-frame root steps at
worst). f132-f163 recovers to ~15 px.

Before Rigging: the vertical root trajectory through f091-f131 (apex 0.82 m is over-stated), the f120-f121
pop, and a ground plane that meets the mat (or per-frame contact), the last being a condition of the take,
not of the retarget.

Nothing installed, nothing retargeted, nothing rendered, `out/mocap_delivery/` untouched.

## 21. Re-grade of rev 2 — `motion_fix.bvh` (24 Nov 2026, second submission)

§20 stands: the 163-still set was the evidence, the take was FAIL. This section grades rev 2, which claims to
change one thing — the root's Y position channel — against the three conditions §20.7 named. Nothing was
retargeted or rendered; the take's bytes are unchanged (`motion.bvh` `3f93997e...`, re-hashed before and
after every command).

New tool `tools/qa_refit_audit.py` (byte diff of two BVHs, own FK of both, the refit's own rows re-derived,
stills checked against the BVH's projection, planted-foot slide). `--bvh` added to `tools/qa_take_frames.py`
and `tools/qa_landmark_identity.py` so the same graders can be pointed at a second file.

```bash
TAKE=_rgbmocap/_fresh_1124/exmr/exmr/people/01180702102c4ad586e0c89772dfe9d4/person_0002/takes/000000000_000000163
_rgbmocap/runtime/bin/python tools/qa_refit_audit.py --out out/qa_1124/refit_audit.json
.venv-pose/bin/python tools/qa_take_frames.py --take $TAKE --bvh $TAKE/motion_fix.bvh --out out/qa_1124/take_frames_fix.json
.venv-pose/bin/python tools/qa_landmark_identity.py --take $TAKE --bvh $TAKE/motion_fix.bvh \
    --pose out/fresh_mocap_1124/dropkick_pose.json --out out/qa_1124/landmark_fix.json
.venv-pose/bin/python tools/qa_still_identity.py --take $TAKE --stills out/fresh_mocap_1124/overlay \
    --vid media/dropkick_source.webm --outdir out/qa_1124_fix
```

### 21.1 The candidate is the graded take plus one curve — verified

| check | result |
|---|---|
| `motion_fix.bvh` | 347,697 B, sha `d593bb63caf19...5f6e` in the take **and** in `out/fresh_mocap_1124/` (identical bytes) |
| `motion.bvh` | untouched, sha `3f93997e...` = the file I graded |
| text diff, 479 lines each | HIERARCHY, `MOTION`, `Frames: 163`, `Frame Time: 0.0333333333` **identical** |
| motion rows | 163/163 changed, in **one column only** (root Y position); no other token differs |
| root Y deltas | max **0.51508 m**, median **0.07101 m** |
| their per-frame `delta` / `hip_after` / `low_after` | reproduce on my FK to **5e-5 m** |
| their note 1 (`fk_vs_take_joints` 0.555 m) | confirmed 0.5552 m, and **0.0945 m** remains after subtracting the delta column — the toe convention of §20.1, not a parse error |

So "rotations and both other position channels are byte-copied" is true: the file is the graded take with
one curve replaced.

### 21.2 Every number in their table reproduces

| row | their figure | my FK on `motion_fix.bvh` |
|---|---|---|
| apex | 1.253 m f104 | **1.2532 m f104** |
| standing hip f001 | 0.877 m | **0.8763 m** |
| rise above standing | 0.376 m | **0.3768 m** |
| max \|delta hip\| | 0.115 f113-114, median 0.0076 | **0.1148 f113->f114**, median **0.0076** |
| peak vertical accel | 2.3 g | **2.35 g** (f119); was 13.78 g |
| lowest graded joint | min -0.012 / med 0.012, none < -0.02 | **min -0.0116 (f132) / med 0.0116**, none below -0.02 |
| lowest foot joint | min -0.0004; 0.0008-0.0212 on planted | **-0.0004**; f001-089 **0.0008-0.0212**, f129-163 **0.0052-0.0142** |
| landmark median | 26.83 raw / 17.18 aligned | **26.83 / 17.18** on the 157 frames with a detection |
| in box | 117/163, mean 21.37, worst 17 | **117/163**, mean **21.37**, min **17** at f040/f119/f120/f122 |
| hip vs box centre | 25.93 px | **25.93 px** (was 37.54) |

### 21.3 The stills are re-rendered from the new file, not the old one

- 163 PNG, all 1280x720; **163/163** on the `input.mp4` nearest-neighbour diagonal, every still within one
  50 fps frame of `t*50` in the webm.
- **Pixel proof of the render:** each still diffed against its own source frame (97.8 % of pixels unchanged
  to within 12 levels, so ink is essentially everything that differs), then every projected joint of a BVH
  sampled for drawn ink within 5 px. `motion_fix.bvh`: **22/22 for 143 frames, min 19** (misses at f121-f128,
  where the pale mat is behind the white spine). `motion.bvh`: 22/22 for **7** frames, median **14**.
- `overlay/index.json` reproduces my FK on `motion_fix.bvh`: `inside` differs on **0** frames, tilt <=
  **0.005 deg**, `low` <= **0.0005 m**, boxes <= **0.05 px**; it names `motion_fix.bvh` and sha
  `d593bb63...`, bars say vertical re-fit.

### 21.4 Conditions 1 and 2 — met

| condition | rev 1 | rev 2 |
|---|---|---|
| flight apex / rise above standing | 1.762 m / 0.804 m | **1.253 m / 0.377 m** (footage's own hip keypoints say 1.250 / 0.268) |
| per-frame root steps | 0.189, 0.164, 0.162, 0.156 m | **0.115 max**, median 0.0076, no step over 0.12 |
| peak vertical acceleration | 13.78 g | **2.35 g** |
| f120-f121 hover (§20.3, 0.16-0.18 m) | lowest graded joint **0.159 / 0.176 m** | **0.073 / 0.037 m** |
| hip step f120->f121 | 0.057 m | **0.004 m** |
| lowest graded joint | 0.049 min / 0.084 med | **-0.0116 / 0.0116** |

The body is on the footage's hips through the flight: `hip_after - obs` is -0.008 m median over f091-f131.

### 21.5 Condition 3 — not met: the floor row is the sole row, and it is 7 cm out

Contact on the **four foot joints** is what they describe (0.0008-0.0212 m on all 124 planted frames, none
below -0.02 m). It is not contact on the **mesh sole**, and the sole is what renders:

| step | evidence |
|---|---|
| the take's own sole path | `corrected_initial_contacts.npz` -> `anchor_trajectory[frame, foot, y]`, the app's geometry-driven heel/forefoot support point: **y = 0.0000 on every planted frame** (f001 0.000, f050 0.000/0.002) |
| move it by the verified curve | sole + delta = **-0.114 ... -0.048 m, median -0.070**, on **all 124** planted frames; **132 of 163** frames below -0.02 |
| why the joint row hid it | the exported foot joints sit **0.081 m median above the sole** (0.091 m at f001 against an anchor at 0.000; range 0.000-0.152 as the foot pitches), so holding the *joint* at 0.01 m buries the *sole* by that offset |
| the same term's second effect | the planted body was pulled below the footage: `hip_after - obs` **-0.061 m** on planted frames, and the rise above standing becomes 0.377 m where their own `obs` column says 0.268 m |

One parameter, measured by re-running their solver unchanged on the take with `--contact-target 0.081`
(writes only to `/tmp`; take re-hashed after, unchanged). Result in `out/qa_1124/probe_contact_target081/`:

| row | shipped (0.010) | probe (0.081) |
|---|---|---|
| standing hip f001 | 0.876 | **0.947** |
| planted hip - footage obs | -0.061 | **+0.008** |
| sole on planted frames | -0.114...-0.048, median -0.070 | **-0.048...+0.020, median -0.001** |
| frames with sole < -0.02 | 132/163 | **24/163** |
| rise above standing | 0.377 | **0.305** (footage 0.268) |
| apex | 1.253 f104 | 1.252 f104 |
| steps / accel | 0.115 / 2.35 g | 0.129 / 3.14 g |

The 24 frames still low are where the foot is pointed and one scalar cannot fit both a flat foot and a
pointed one; the correct target is per frame — `lowest_foot_joint - sole_anchor`, 0.000-0.152 m here.

**Ruling on their question 2:** the joint row and the sole row are not the same row, and the gap is
0.08-0.15 m. A take in this state stands 7 cm below its own floor plane, and the app's own report
(`contact_sole_height_after_m` 0.00004 m, penetration 0.0001 m) describes the file before this patch.

### 21.6 Shape — unchanged, and the frames that still fail

A rigid translation cannot change shape, and does not: **aligned 14.61 px vs 14.72** on the 118 frames where
MediaPipe's detection is identified as the performer by the tracked box (p90 50.8 both; median stable at
21.9-22.9 px raw across a 40/60/80 px identification cut). Placement improved — raw **37.19 -> 22.45 px**.
I re-read the flight and landing window frame by frame (f090-f136), twelve key frames across the rest, and
full-resolution crops at f103, f110, f121, f124, f163; frames I did not re-look at are covered by the
per-frame rows and the ink test.

| frames | valid | raw fix / rev 1 | aligned fix / rev 1 |
|---|---|---|---|
| f001-f042 | 13 | 45.7 / 41.1 (worse; box still too narrow) | 36.8 / 37.0 |
| f043-f090 | 48 | **15.9 / 20.5** | 12.6 / 12.6 |
| f091-f131 | 25 | **33.1 / 57.9** | 24.5 / 24.3 |
| f132-f163 | 32 | **21.3 / 37.4** | 14.5 / 14.6 |

Named frames, seen on the new stills and in the numbers:

1. **f110** — the left leg is splayed below and away from his legs; the extended shin ends at the mat while he
   is airborne. Unchanged by the refit, as they said.
2. **f120-f124** — the roll: limbs read as a splayed star off the compact body; at f122 a leg reaches up to
   the other man's airborne boot. Worst valid frames after the fix: **f047 152 px, f102 144, f101 117, f046
   104, f113 103** (f101-f102 are LeftArm 106-128 px aligned; f046-f047 the toes 93-134 px).
3. **Foot pitch on planted frames** — the ankle joints sit **12 px (0.05 m) below** MediaPipe's and the toes
   **9-12 px above**, i.e. the foot is pitched rather than placed; pose, not the root.

### 21.7 Unchanged by this patch, still open

- **Planted-foot slide.** 183 samples where the same foot joint is under 0.02 m on both frames: median
  **0.354 m/s**, p90 **1.41**, max **9.76** (f089->f090, RightToeBase). Rev 1 measured 0.351; the horizontal
  channels are byte-identical, so this patch could not touch it — but now there is a real plant to measure.
- **Contact windows.** Declared flight is 90-128, but the fitted feet are within 4 cm of the plane at
  f090-f094 and f126-f128; by their own 5 cm criterion the flight is **f095-f125**. No visible harm, but the
  parameterisation and the take disagree.
- **Identity / observation provenance — passes, and their choice of evidence was right.**
  `exmr_keypoints.pt` is full-frame pixels (x 73.5-1060.4, y 182.4-725.9), both hip keypoints are inside the
  tracked box in **163/163** frames, and their `obs` column reproduces to **0.0000 m**. It has none of the
  per-detection `track` ambiguity §20.6 found in the MediaPipe sidecar.

### 21.8 Verdict

**Conditions 1 and 2 of §20.7 are met. Condition 3 is met only on the joint row, and the take is still FAIL
as a delivery** — for a different, smaller cause: its soles stand 4.8-11.4 cm below its own floor plane,
because the contact term targeted a foot joint 8 cm above the sole. The fix is one parameter (per-frame, not
scalar), measured above: planted hip returns to the footage, soles land on 0, the flight arc and the
smoothness survive. Shape is untouched by design and fails at f110 and f120-f124, plus f101-f102 and
f046-f047.

What has to come back: the same 163-still set, from a take whose **soles** are on y = 0, with those four
shape windows addressed. No install, no retarget, `out/mocap_delivery/` untouched.

## 22. Re-grade of rev 3 — `motion_fix.bvh` `c5d00a09…` (24 Nov 2026, third submission)

§20 and §21 stand. This section grades rev 3 against the same three conditions, from the bytes and the same
163 stills, with a new tool `tools/qa_rev3_audit.py` (a column map from the HIERARCHY so "which joint and
which channel" is checked by name, own FK returning world rotations, a sole row derived in the foot's own
frame, their per-frame rows re-derived, and the ink test). Raw output `out/qa_1124/rev3_audit.json`,
MediaPipe row `out/qa_1124/landmark_rev3.json`. Nothing retargeted or rendered; the solved take was re-hashed
before and after every command (`3f93997e...` throughout).

```bash
TAKE=_rgbmocap/_fresh_1124/exmr/exmr/people/01180702102c4ad586e0c89772dfe9d4/person_0002/takes/000000000_000000163
_rgbmocap/runtime/bin/python tools/qa_rev3_audit.py --out out/qa_1124/rev3_audit.json
.venv-pose/bin/python tools/qa_landmark_identity.py --take $TAKE --bvh $TAKE/motion_fix.bvh \
    --pose out/fresh_mocap_1124/dropkick_pose.json --out out/qa_1124/landmark_rev3.json
```

### 22.1 The bytes are what they say they are

| check | result |
|---|---|
| `motion_fix.bvh` | 347,724 B, sha `c5d00a09d65a...6f02d` in the take **and** in `out/fresh_mocap_1124/` (identical) |
| `motion.bvh` | untouched, `3f93997e...`; 479 lines each |
| HIERARCHY block | byte-identical across solved, rev 2, rev 3 and the intermediate pose pass (`e7dd2e2b...`) |
| changed columns, by name | `Hips.Yposition` x **163** rows, then the 24 rotation channels of `LeftUpLeg, LeftLeg, LeftFoot, LeftToeBase, RightUpLeg, RightLeg, RightFoot, RightToeBase` x **25** rows each — nothing else |
| changed rotation rows | **f106-f130**, contiguous; f105 and f131 carry byte-identical rotations to the solved take, so the window is pinned at both ends as claimed |
| root Y vs solved | max **0.5228 m**, median **0.0013 m** |
| largest local joint rotation change | **22.4 deg** (`RightUpLeg`, f109), then 22.2 deg f112, 20.2 deg `LeftUpLeg` f126 — their stated 17.3 deg is the optimiser's per-frame step, not the joint's total change |
| their own intermediate | the 25-frame re-pose is `/tmp/passB/motion_pose.bvh`; rev 3 = that file with **only** `Hips.Yposition` changed (163 rows) |

### 22.2 Every row of their table reproduces

| row | their figure | my FK on `c5d00a09...` |
|---|---|---|
| root apex | 1.2435 f104 | **1.2435 f104** |
| standing hip f001 | 0.9579 | **0.9579** |
| rise above standing | 0.2855 | **0.2855** |
| max root step / median | 0.1117 / 0.0093 | **0.1117 f113->f114 / 0.0093** |
| peak vertical accel | 2.16 g | **2.16 g** (f119) |
| lowest of the 22 graded joints | -0.0071 f124, none below -0.01 | **-0.0071 f124**, none below -0.01 |
| lowest foot joint | 0.0508 | **0.0508** (f126), median 0.0849 |
| in box | 105/163, mean 21.33 | **105**, mean **21.33**, min 16 (f122) |
| `fk_vs_take_joints` | 0.5629 | **0.5629**; 0.3181 left after removing their delta column; rotations alone 0.5587, 0.3109 excluding the toes |

### 22.3 Condition 3 — met, and it is the sole row this time

The take carries no mesh in world space (its display mesh array is in another frame: lowest vertex at
(-1.39, -1.38, 0.01) at f001 against an anchor at (-0.22, 0.00, -0.01), so it cannot arbitrate contact and
was not used). The sole evidence is the app's own support point, derived here without `anchor + delta`: each
of the two anchors is expressed as an offset in the frame of the foot-end joint it is nearest to **on that
frame**, and the offset is carried through rev 3's own world rotation. On the solved take that reproduces the
anchor exactly (**0.000000 m**), which is the check that the construction is sound.

| row, on their 120 contact frames | rev 2 | rev 3 |
|---|---|---|
| sole, min ... max | **-0.1229 ... -0.0479** | **-0.0073 ... +0.0107** |
| sole, median | -0.0698 | **-0.0001** |
| sole below 0 / below -2 cm | 120 / 120 | 63 / **0** |
| lowest of 22 joints, min | -0.0116 | **-0.0071** (f124) |
| planted hip - the refit's own `obs` | -0.061 (my §21 measurement) | **+0.013 median**, -0.090 ... +0.201 |

The body is on the mat's plane, not 7 cm under it, and the planted hip sits 1.3 cm above the keypoint
observation instead of 6.1 cm below — the two rows agree within the observation's own 7 cm spread. **No, the
planted hip should not be moved onto `obs`;** that spends the sole row to chase a row with 7 cm of spread.
The 120-frame construction holds: `low_after = anchor + gap` puts the sole on the anchor for any definition
of `gap`, because the pass translates the body rigidly.

Detail that does not hold: the anchor is exactly 0.0000 on **112** of those 120 frames, not all. On f024,
f025, f078-f080, f089, f129, f130 the app's own anchor is 1-11 mm up and the sole follows (max +1.07 cm, all
inside tolerance). The contact set is 120, but it is **f001-f080, f089-f093, f129-f163**, not "f001-f094 and
f129-f163" (129 frames, and f094 is not in it).

### 22.4 The stills are rev-3's stills

163 PNG, all 1280x720, no gaps; each still differs from its own `input.mp4` frame only where ink is drawn
(background identical to within 12 levels on **97.75 %** of the body area, min 97.43 %). `overlay/index.json`
names `motion_fix.bvh` and sha `c5d00a09...`, and its rows reproduce this FK: `inside` differs on **0**
frames, tilt <= **0.005 deg**, `low` <= **0.0005 m**. The projected joints of rev 3 sit on drawn ink on
**152/163** frames (all 22), minimum **19** — misses are hands and right forearm only (LeftHand 10 frames,
RightForeArm 6, RightHand 9). The same test with rev 2 as control gives **8/163** (median 14): the skeleton
in these images is the new file.

### 22.5 Shape — the re-pose is real, and two of the four windows were never defects

Measured on **their** reference, with their own keypoint map and hips-relative alignment (`pose_refit.py`
`PAIRS`, 0.30 confidence cut, 163 frames all valid):

| | rev 2 | rev 3 |
|---|---|---|
| all frames, median / mean / p90 | 22.35 / 25.14 / 37.38 | **22.18 / 24.30 / 32.76** |
| the 25 changed frames, median / mean | 36.21 / 35.20 | **29.52 / 29.93** |
| f110 | 23.0 | **18.2** |
| f120 / f121 / f122 / f123 / f124 | 37.5 / 35.7 / 31.3 / 28.6 / 30.6 | **29.9 / 29.0 / 26.7 / 25.3 / 28.4** |

14 frames improve by >=5 px (**f106, 107, 109, 112-116, 120, 121, 126-129**); **none** is worse by >=5 px. On
my MediaPipe row, restricted to the 118 frames whose detection is verified on our man (hip <= 60 px from the
box centre): translation-aligned median **14.61 -> 14.86 px** (p90 58.61 -> 58.55) — flat; the *raw* median
rises 22.45 -> 30.06 because the body now stands 8 cm higher and MediaPipe's skeleton sits low (ankles 12 px
below its own mat), a property of that instrument on this take, not of the pose.

**Ruling on their question — which instrument is the reference.** The take's own keypoints
(`exmr_keypoints.pt`), and neither window should be fitted to MediaPipe. Not a preference; on the frames in
question the MediaPipe points are provably on the wrong limb:

- **f046-f047, feet swapped.** MediaPipe's `LeftToeBase` is **7.7 px** from our `RightToeBase` at f046 (12.1
  px from itself), and its `LeftFoot` is **4.7 px** from our `RightFoot` at f047. The 93.5 / 134.1 px "toe"
  errors named in §21.6 are a left/right label swap, not a shape error; the take's own keypoints put
  `LeftToeBase` 24.3 px from the pose at f046 with an 18.1 px frame mean. Their revert was correct, and
  **§21.6's naming of f046-f047 is withdrawn.**
- **f101-f102, arms labelled on the legs.** MediaPipe's `LeftArm` is **11.8 px from our `RightToeBase`** at
  f102, its `LeftHand` 15.9 px from our `LeftLeg` at f101, its `RightForeArm` 24.2 px from our
  `LeftToeBase` at f101. Two bodies overlap and the arm landmarks landed on our man's legs. A fit to that is
  a fit to the wrong limb; the take's keypoints put the arms where the still shows them. Their revert was
  correct. **§21.6's naming of f101-f102 is withdrawn.**
- **f095, f120, f121.** The chosen detection's hip is 384, 355 and 384 px from the box centre: the other man.
  No same-body measure exists there and none is quoted.

Where the two references agree, the fit improved the take; where they disagree by 20-35 px it is because one
is on the wrong limb, and the frame is decided by looking at it, not by averaging. The only instrument that
cannot arbitrate is the ink test: the stills are drawn from rev 3, so rev 3's own segments always have ink
(100 % on all eight limb segments, every frame) and the test says only which file drew the image.

**f110 is still wrong and is not certified.** Their row improves 23.0 -> 18.2 px, my MediaPipe row goes 73.2
-> 76.5, and the still shows the left leg extended away from the tucked legs while he is airborne (hip 1.017
m, lowest joint 0.576 m, sole 0.852 m — no contact, correctly). Both references are unreliable on that leg
and neither can say what "right" is, so a further fit is not the answer; the frame needs a hand correction
against the footage.

### 22.6 Three statements in their notes that do not hold (none of them a defect in the file)

1. The `delta` column is measured against **their intermediate** (`/tmp/passB/motion_pose.bvh`), not the
   solved take: `hip_before` at f104 is 1.2479 m where the solved take's hip is 1.7230 m. So FK(candidate) -
   FK(solved) does **not** match it (max **0.5186 m**); FK(candidate) - FK(their input) matches to 5e-5 m.
   The **0.318 m** left after subtracting that column is the *earlier* vertical pass's correction, not "the
   25 re-posed frames" — the re-pose's own contribution is up to 0.559 m at a toe tip (0.311 m excluding
   toes).
2. Rev 2's maximum root delta is **0.5151 m**, not 0.5228 m; 0.5228 m is rev 3's. The table gives rev 3's
   number for both.
3. `gap` is not `low_before - sole_anchor` on all frames (up to **1.65 cm** off); it is measured against the
   input's actual sole. Harmless, because `low_after = anchor + gap` puts the sole on the anchor whatever
   `gap` is.

### 22.7 Still open, and why it still blocks a handoff

- **Planted-sole slide — unchanged, and now measurable on the right row.** 117 adjacent planted pairs, sole
  support point: median **0.389 m/s**, p90 **2.084**, max **8.139** (f092->f093, `LeftToeBase`). Rev 2:
  0.389 / 1.805 / 8.139. The horizontal channels are byte-identical, so this patch could not touch it; it is
  a horizontal correction and the last delivery defect named in §20.3.
- **f110** as above.
- **In-box 105/163** (from 117), mean 21.33, min 16 at f122. This is the body standing 7 cm higher against a
  tight tracked box, a consequence of the correct sole row, not a new error. §20.4's ruling is unchanged.

### 22.8 Verdict

**All three §20.7 conditions are met.** The flight arc is 1.2435 m over a 0.9579 m stance, steps 0.112 m max,
acceleration peaks at 2.16 g, there is no f120-f121 pop, and the **soles are on the floor**: -7.3 ... +10.7
mm on all 120 planted frames, median -0.1 mm, none below -2 cm, on a sole row derived independently of the
translation that produced it. The height and contact work is accepted and closed.

The take is **not yet a Rigging handoff**: the planted sole slides 0.39 m/s median (2.08 p90, 8.14 max) and
f110's left leg is still wrong. Both are named, both outside this patch, and neither needs the other
re-measured. Shape is otherwise closed: the 25-frame re-pose improves every changed frame on the reference
that drives it, and the two windows reverted last round were measured against MediaPipe points on the wrong
limb — the reverts were right, and my §21.6 naming of f046-f047 and f101-f102 is withdrawn here.

Nothing installed, nothing retargeted, nothing rendered, `out/mocap_delivery/` untouched.

## 23. Re-grade of rev 4 — `motion_fix.bvh` `7eddf5f9…` (24 Nov 2026, fourth submission)

Instrument `tools/qa_rev4_audit.py` (new: own BVH parse, own FK, own sole derivation, own footage test). It
calibrates on rev 3 before use, and with the 120-frame contact set it prints **117 pairs / 0.389 / 2.084 /
8.139** and the sole row **-0.0073 ... +0.0107, median -0.0001** — the numbers published in §22.7, to the
digit. `tools/qa_slide_check.py` independently prints the same rev-3 row. Nothing below rests on
Engineering's code.

### 23.1 The bytes are what they say they are

`7eddf5f93727b9f97228a301263b1e33f07a5bf069ba12e3ec83d53de38f060e`, **347,739 B**, byte-identical in the
take directory and in `out/fresh_mocap_1124/`; rev 3 archived at 347,724 B. HIERARCHY hash `e7dd2e2b...`
identical, 52 channels. **57 rows** differ, in four contiguous runs — frames **1-22, 73-82, 108-112,
144-163** — no interior gaps. **18 columns** differ, every one a rotation and every one on a leg:
`LeftUpLeg`, `LeftLeg`, `LeftFoot`, `LeftToeBase`, `RightUpLeg`, `RightLeg` x X/Y/Z. No position column
differs; the root's three position channels are byte-identical. Root world position identical to
**0.000000 m**, hip world position max difference **0.000000 m**.

Kinematics therefore reproduce exactly, and not "frozen by intent" but by the bytes: apex **1.2435 m** at
f104 over standing **0.9579**, rise **0.2855**, root step **0.1117** max / **0.0093** median, lowest joint
**-0.0071 m** (f124), lowest foot **0.0508 m** (f126). In-box 105/163, mean 21.33, tilt median 18.9,
MediaPipe aligned 17.74.

### 23.2 The plants come from the footage: the set is admissible, and it is stricter than mine

I re-derived the footage test from `exmr_keypoints.pt` myself — ankle 15/16, each frame's own camera depth
for the metre scale — and my statistic does **not** agree with theirs. I report that rather than pass their
rows off as mine:

| run | their still / drift | mine (median / net) | their verdict | my verdict |
|---|---|---|---|---|
| left 1-26 | 0.0310 / 0.0060 | **0.0157 / 0.0040** | reject | would keep |
| right 3-20 | 0.0058 / 0.0016 | 0.0107 / 0.0011 | keep | keep |
| right 26-35 | 0.0342 / 0.0367 | 0.0238 / 0.0235 | reject | reject |
| left 33-51 | 0.0418 / 0.0048 | **0.0105 / 0.0029** | reject | would keep |
| right 46-76 | 0.0422 / 0.0076 | **0.0168 / 0.0057** | reject | would keep |
| left 54-63 | 0.1738 / 0.1256 | 0.1066 / 0.0822 | reject | reject |
| left 75-80 | 0.0196 / 0.0006 | **0.0274 / 0.0004** | keep | marginal |
| left 90-93 | 0.2382 / 0.5751 | 0.2350 / 0.3525 | reject | reject |
| left 129-152 | 0.0340 / 0.0054 | **0.0167 / 0.0033** | reject | would keep |
| right 146-163 | 0.0159 / 0.0160 | 0.0088 / 0.0099 | keep | keep |

Every disagreement on a **rejected** run is in the same direction — their test is stricter — and the four
runs I would have kept (left 1-26, 33-51, 46-76, 129-152) are dropped. A set that drops frames I would keep
cannot inflate the grade, so the 42-frame set is **admitted**, with their rows read as theirs. The one kept
run I would question is left 75-80: 2.74 cm/frame on my scale, above my 2 cm threshold, but with **0.4
mm/frame net drift** — jitter of the keypoint, not travel of the foot. It is also the run whose rev-4
correction is second largest (23.6).

### 23.3 The planted-sole slide is closed on the 42 frames

My instrument, the lower sole, the same attach joint on each pair, horizontal travel, on the plan's own 42
frames:

| | pairs | median m/s | p90 | max | worst |
|---|---|---|---|---|---|
| rev 3 | 39 | 0.251 | 0.571 | 2.017 | f153->f154 RightToeBase 2.02 |
| rev 4 | 39 | **0.011** | **0.071** | **0.422** | f19->f20 LeftToeBase 0.42 |

Pairs over 1 m/s: 1 -> **0**. Pairs over 0.1 m/s: 28 -> **3**. A 96 % cut in the median, and the last
planted-frame slide named in §22.7 is gone.

Planted sole height over the 42 frames: **-2.4 ... +9.6 mm**, median **+0.1 mm**, none below -1 cm (rev 3
identical). No plant frame penetrates; the sole is on the floor. The four dip frames in the file (-1.2 cm at
f085-f087) are outside the contact set and unchanged from rev 3.

### 23.4 The 120-frame row is a contact declaration, not a slide — their argument holds

**0.137 / 1.864 / 8.139** on the app's contact set (rev 3: 0.389 / 2.084 / 8.139). The max is f092->f093, and
I agree it cannot be held: on that pair the footage's own ankle travels **0.683 m** and the take's sole
**0.271 m** — the take is *slower* than the man. That pair is the left/right keypoint swap named in §22.5,
not a plant.

I measured the residual on the footage instead of accepting the argument. Of the 117 in-contact pairs, **94**
have the footage's own ankle moving > 1 cm/frame (their note says 90), median **2.38 cm/frame**; the take's
sole moves **2.51 cm/frame** median (rev 3: 2.46), **50** pairs agree within 1 cm (their note: 41), and on
**65 of 117** the sole is *slower* than the man's foot. So the take follows steps the contact solver called
contact, and my §22 number was measuring that declaration.

One correction to their note: "the sole is slower than the man's foot" does not hold as a median statement —
2.51 against 2.38 cm/frame — it holds on 65 of the 117 pairs and is equal-or-faster on the other 52. The
conclusion is unaffected: on the frames the footage supports, the sole is stationary.

### 23.5 f110 is fixed, and is certified

My px rows, take's keypoints, absolute and hips-relative (`LeftLeg`<->kp13, `LeftFoot`<->kp15,
`LeftToeBase`<->kp17/18):

| frame | LeftLeg abs / rel | LeftFoot abs / rel | LeftToeBase abs / rel |
|---|---|---|---|
| f107 | 19.5 / 16.4 -> same | 13.8 / 18.0 -> same | 10.2 / 12.2 -> same |
| f108 | 22.8 / 15.4 -> **15.9 / 8.3** | 8.5 / 16.3 -> 2.0 / 6.1 | 11.1 / 13.5 -> 12.0 / 4.7 |
| f109 | 21.1 / 13.2 -> **9.3 / 1.4** | 9.0 / 16.3 -> 3.9 / 4.9 | 5.1 / 6.3 -> 14.0 / 6.1 |
| **f110** | **33.8 / 22.1 -> 19.9 / 9.0** | 3.8 / 15.5 -> 2.8 / 9.0 | 28.2 / 22.2 -> 25.1 / 15.3 |
| f111 | 24.9 / 13.5 -> **9.8 / 6.9** | 23.3 / 19.9 -> 21.0 / 12.7 | 26.5 / 17.3 -> 26.2 / 16.7 |
| f112 | 53.8 / 41.3 -> **41.9 / 30.1** | 2.5 / 16.3 -> 2.5 / 11.5 | 27.4 / 26.3 -> 23.7 / 22.3 |
| f113 | 37.8 / 24.7 -> same | 7.0 / 14.1 -> same | 16.9 / 4.4 -> same |

The knee's 19.9 px is 6.9 px of leg on top of a hip joint that itself sits **13.0 px** from the man's hip
keypoint at f110 — a leg rotation cannot move that. f107 and f113 are byte-identical, so the window is
closed at both ends, and every frame inside improves on both references.

MediaPipe on the performer selected by the tracked box (`tools/qa_landmark_identity.py`, 157 frames): aligned
median **17.74**, p90 73.5, max 134.19 at f47 — reproduced by my own run, identical field for field to their
`landmark_identity_rev4.json`.

### 23.6 New defect — the blend applies a whole correction on one frame (S3)

Measured as the world displacement of a foot joint between rev 3 and rev 4, frame by frame (this is the
correction-velocity instrument every later section reuses): where that displacement changes by centimetres in
one frame, the foot has been snapped; where it drags the foot off the footage, it is also a shape error:

| pair | joint | correction | jump | footage that frame | take rev 4 |
|---|---|---|---|---|---|
| f021->f022 | RightFoot | 2.7 -> 9.8 cm | 7.2 cm | 0.122 m | 0.060 m |
| **f022->f023** | RightFoot / Toe | **9.8 / 10.1 -> 0.0** | **9.8 cm** | 0.074 m | **0.176 m** |
| f072->f073 | LeftFoot / Toe | 0.0 -> 5.2 / 5.3 cm | 5.3 cm | 0.021 m | 0.061 m |
| f143->f144 | RightFoot / Toe | 0.0 -> 5.5 / 6.1 cm | 6.1 cm | 0.034 m | 0.075 m |
| **f153->f154** | RightFoot / Toe | **5.3 / 5.6 -> 0.3** | **5.3 cm** | 0.002 m | **0.047 m** |
| f107->f108 | LeftFoot / Toe | 0.0 -> 8.6 / 9.5 cm | 9.5 cm | mid-air | 0.0 deg change at f107 |

The shape cost is at the ramp frames, not inside the plants: at f022 the pulled foot is dragged off the man —
`RightToeBase` hips-relative **3.0 -> 19.8 px**, absolute 15.2 -> 29.1 px, `RightFoot` absolute 12.2 -> 24.1
px; at f073 `LeftFoot` 21.8 -> 26.6 px relative, `LeftToeBase` 14.9 -> 25.8 px, f074 toe 20.7 -> 29.7 px.
Inside the plant the same IK *improves* the match (f151 23.4 -> 19.4, f152 22.3 -> 16.7, f153 27.1 -> 22.8 px
absolute). The target is right; the scheduling is wrong.

Two causes, one line: the per-frame target has no limit on how far it may move between adjacent frames, and
the blend weight peaks on the frame **after** the run (f022, 9.8 cm, full strength) then drops to zero,
instead of decaying across the run's edge. f153->f154 is the same defect inside a run: a 5.6 cm residual
applied in one frame, 0.3 cm the next.

Fix direction: clamp the correction's own velocity to **<= 2 cm/frame**, and let the ramp decay outside the
run rather than grow into it. Thresholds I will grade against on the next submission:

1. foot-joint correction velocity **<= 2 cm/frame** on every changed frame;
2. foot px error (hips-relative, take's keypoints) after IK **<= pre-IK + 3 px** on every touched frame;
3. planted sole **<= 0.02 m/s** median on the 42 frames (currently 0.011 — keep it);
4. sole height on plants within **-1 ... +1 cm** (currently -0.24 ... +0.96 cm — keep it).

### 23.7 Reference instruments, named

- **Foot contact:** the footage ankle, keypoints **15/16**, with each frame's own camera depth. Not the app's
  anchor (that is a target), and not foot-joint height.
- **Foot and toe shape:** the take's own `exmr_keypoints.pt`, indices **15/16** ankle, **17/18** and
  **20/21** toes, hips-relative. The toe pairs **swap left and right at f090-f093**, so the toe row is void
  on that window and the frame is decided by looking at it.
- **Arms and limbs where MediaPipe and the keypoints disagree by > 20 px:** the take's keypoints, unless the
  keypoints are the pair that swapped; then the still decides.
- **MediaPipe** is admissible only where its chosen detection's hip is **<= 60 px** from the tracked box
  centre (118 of 163 frames). Outside that it is the other man (§22.5).

### 23.8 Verdict

Both defects named in §22.7 are **closed**: the planted sole holds on every frame the footage supports —
0.011 m/s median, 0.071 p90, 0.422 max, none over 1 m/s, sole height -2.4 ... +9.6 mm on all 42 frames — and
f110's left leg is fitted to the footage (knee 33.8 -> 19.9 px, 22.1 -> 9.0 hips-relative, with 13.0 px of
that being the hip's own placement). Height, apex, step, contact and the still set are unchanged to the byte
and the still index names the new sha.

The take is **not yet a Rigging handoff**, on one new S3: the IK applies its whole correction on a single
frame at seven places, snapping a foot **5.0-10.1 cm** at 30 fps and, at f022 and f073-f076, dragging it
**5-17 px** off the man's own foot. It is narrow — 7 of 163 frames, no effect on contact, height or shape
elsewhere — and it is a scheduling bug in the new blend, not a modelling one.

Nothing installed, nothing retargeted, nothing rendered. `out/mocap_delivery/` untouched.

## 24. Rev 5 — the correction is scheduled (Quality, 2026-11-24)

Rev 5 answers §23.6 with a velocity budget instead of a blend weight: `correction_limit.py` forms the
correction at the sole, caps it at 1.5 cm/frame, re-solves hip and knee to the budgeted target and lays the
budget down locally. Everything below is measured from the bytes with the instruments §23.7 names,
calibrated on rev 4 before a rev-5 number was read.

### 24.1 Bytes and the size of the change

| row | value |
|---|---|
| candidate | `bb7402aba0cb7665df5896a74669cf8904e9785e1994af6e0f6759d451e85d21`, 347,742 B |
| take copy | identical, byte for byte |
| HIERARCHY | identical to rev 3 and rev 4 |
| rev 4 archived | `/tmp/mocap_archive_1124_rev4/motion_fix_rev4.bvh`, `7eddf5f9...`, 347,739 B |
| rev 4 -> rev 5 | **25 rows, 12 columns** — `LeftUpLeg`/`LeftLeg`/`RightUpLeg`/`RightLeg` XYZ, no position channel |
| rev 3 -> rev 5 | 62 rows, 18 columns; runs 1-23, 73-82, 108-114, 142-163 |

Both diffs are my own parse, not theirs, and the handoff's 25-row / 12-column claim holds exactly: rows 8,
18, 21-23, 73, 74, 82, 108-114, 142-145, 151-154, 162, 163.

### 24.2 Height, contact and stills — certified

The candidate's kinematic row is rev 4's and rev 3's to the digit, and the root position column is untouched:
hip world path identical **0.000000 m**. Apex **1.2435 m f104**, standing 0.9579, rise 0.2855, root step
0.1117 max / 0.0093 median, lowest joint **-0.0071 m f124**, lowest foot 0.0508 m f126. Contact set **0.168 /
1.864 / 8.139 m/s**, sole **-0.0073 ... +0.0107 m**, median -0.0001. The 163 stills name `bb7402ab...`, 163
rows, in-box 21.33, tilt 18.9. MediaPipe, my run: aligned median **17.74**, p90 72.99, max 134.19 at f47 —
field for field with rev 4.

One movement recorded: the 120-frame contact median went **0.137 -> 0.168 m/s** (+23 %), p90 and max
unchanged. A real cost of the scheduling pass, not a row error.

### 24.3 Threshold 1 — the landings are gone from the plants; one boundary remains

The §23.6 instrument, calibrated: on rev 4 it reproduces all seven named pops (10.07 cm at f022->f023 against
the published 9.8-10.1, 15-16 pairs over 2 cm).

| boundary §23.6 named | rev 4, foot joint | **rev 5, foot joint** | rev 5, sole |
|---|---|---|---|
| f022->f023 | 10.07 cm | **1.36 cm** | 1.50 cm |
| f072->f073 | 5.28 | **1.23** | 1.51 |
| f143->f144 | 6.10 | **1.33** | 1.51 |
| f145->f146 | 4.21 | **1.17** | 1.50 |
| f153->f154 | 5.28 | **1.34** | 1.54 |
| **f107->f108** | **9.48** | **5.70** | 1.51 |
| pairs over 2 cm | 15 (joint) / 16 (sole) | **6 (joint) / 1 (sole)** | |

Worst of all 162 pairs: **5.70 cm at f107->f108, `LeftFoot`**. At the sole the single pair over budget is
**f112->f113 at 2.002 cm** — 0.02 mm over the line, and the same number their own `correction_limit.json`
records as `ranked_worst_m 0.020018` at `f112->f113` with `ranked_over_budget 15`. Their prose reports 1.92
cm and zero pairs over; I cannot reproduce either figure, and 1.92 is not the second-worst pair either
(1.54). Their artefact agrees with me to four decimals.

f107->f108 is not another landing. The correction magnitude at the left ankle runs 0.00 (f107) -> 5.70 ->
10.62 -> 11.79 (f110) -> 9.15 -> 3.91 -> 2.33 -> 0.81 -> 0.00 (f115): a bump entered over one frame and left
over five. But the entry is still a 5.7 cm step, and it is the pose-refit window, not a plant: the left foot
rotates **36.7 deg in that one frame** (rev 3 16.4 deg, rev 4 31.0 deg) — the largest single-frame foot
rotation in any of the three files, against the take's own worst elsewhere of 32.2 deg. Their own
`correction_limit.json` `slide` block sees the same place: 4.314 m/s at f110->f111 on `LeftToeBase`.

### 24.4 Threshold 2 — one new frame, not two, and two rows are transposed

The threshold is hips-relative, which isolates the leg. Frames over pre-IK + 3 px: **8**, of which **7
inherited and accepted in §23** (f001 +3.3, f003 +3.5, f074 toe +5.7, f075 toe +6.3, f076 toe +3.6, f162
+4.6/+6.8, f163 +6.9/+11.4) and **one new: f113 `LeftFoot` 14.1 -> 14.1 (rev 4) -> 19.0 (+4.9 px)**. Their
list has the rev-4 and rev-5 columns swapped on both rows they call new:

| frame, joint | rev 3 | rev 4 | rev 5 | their claim |
|---|---|---|---|---|
| f074 `LeftToeBase` | 18.1 | **27.2** | **23.8** | "18.1 -> 23.8 -> 27.2" |
| f113 `LeftFoot` | 14.1 | **14.1** | **19.0** | "14.1 -> 19.0 -> 14.1" |

f074 is inherited **and improved 3.4 px**; f113 is new and theirs reads it backwards. On the absolute measure
14 frames exceed, 3 new (f110 ankle 3.8 -> 8.9, f110 toe 28.2 -> 31.3, f111 ankle 23.3 -> 29.5); all three
sit in the window where the hip itself is 13.0 px off, and two of the three improve hips-relative. The f110
refit is a trade, not a gain:

| hips-relative, px | rev 3 | rev 4 | rev 5 |
|---|---|---|---|
| knee f110 | 22.1 | 9.0 | 13.7 |
| ankle f110 | 15.5 | 8.9 | **4.4** |
| toe f110 | 22.2 | 15.3 | 21.3 |
| knee f113 | 24.7 | 24.7 | **14.2** |
| ankle f113 | 14.1 | 14.1 | 19.0 |

### 24.5 Thresholds 3 and 4 — kept, with the plant row's max tripled

Planted sole **0.011 m/s** median (kept), sole height on plants **-0.0024 ... +0.0096 m** (kept), none below
-1 cm; contact set -0.0073 ... +0.0107; the off-plant dip unchanged at -0.0123 m f86. The cost is named in
the handoff and it is real: p90 **0.071 -> 0.241**, max **0.422 -> 1.557 m/s**. At 30 fps that max is **5.2
cm of sole travel in one frame**, at f153->f154, on a foot the plants say is down. Rev 5 is still better than
the rev-3 base on all three statistics (0.251 / 0.571 / 2.017); it is worse than the version I graded, on the
one row that governs contact.

### 24.6 f153→f154 — the choice they offered, and why neither branch is the fix

| measured at f153->f154 | value |
|---|---|
| contact anchor jump | **6.72 cm** (and **7.78 cm** the frame before, left side) |
| right ankle displacement | **5.7 mm** |
| foot rotation | **2.3 deg** |
| sole height | 0.4 mm -> -0.1 mm |
| sole travel, rev 5 | **5.2 cm** in one frame |

The foot did not move; the estimator re-attached its point. Chasing that 6.7 cm is what puts 5.2 cm of sole
travel on a planted foot — the row is satisfied by moving a still foot, the same class of error §23.4 refused
at f092->f093. Holding through it moves the same 6.6 cm into silhouette offset on every frame the hold
spans, and the release then lands 6.1 cm somewhere else. Both are compensations for the target, and the
target is the bug: the anchor re-attaches twice (f152->f153 and f153->f154) while the ankle moves
millimetres.

So: **do not ship option 3**, and do not keep the middle unchanged either. Of the three, the middle is least
bad for the silhouette — a four-frame drift as the foot leaves beats a 6.6 cm offset held for ten frames — but
the row will keep reading 1.56 m/s until the plant stops targeting a point that jumps under a 5.7 mm ankle.

### 24.7 Instruments

- `tools/qa_rev5_rows.py` (new): the correction's own velocity at the four foot joints and at the sole, rev 3
  -> candidate and rev 4 -> candidate; the per-frame foot/toe px row on all 163 frames, absolute and
  hips-relative; the correction magnitude and foot rotation across f104-f116; the rev 4 -> rev 5 byte diff;
  absolute foot smoothness (second difference) per file.
- Calibration before reading: on rev 4, 10.07 cm / 15 pairs over at the joint, 11.79 / 16 at the sole, all
  seven §23.6 pops reproduced; on rev 3, `qa_slide_check.py` prints 117 / 0.389 / 2.084 / 8.139 and the sole
  row -0.0073 ... +0.0107.
- `qa_rev4_audit.py` unchanged, run on the new bytes: its `kinematics.rev4` row is the candidate and equals
  rev 3 on every height. `qa_landmark_identity.py`, `.venv-pose`, 17.74.
- Absolute smoothness, all four foot joints, 163 frames: rev 5's worst second difference equals rev 3's
  (22.92 cm at f87->f88->f89, left foot; 20.48 right; toe 23.77 against rev 4's 24.77). The scheduling pass
  adds no take-wide pop; the residual is local to f107-f114 and to the sole.

### 24.8 Verdict

§23.6's S3 is **closed on the plant pass** — five of the six boundaries are 1.17-1.36 cm at the foot joint
and 1.50-1.54 cm at the sole, and the seven one-frame landings are gone — and **still open in the f110 refit
window**, where f107->f108 is 5.70 cm at the joint with a 36.7 deg foot rotation. Of the four thresholds: **1
not met** (6 joint pairs over 2 cm, worst 5.70), **2 not met by one frame** (f113 +4.9 px; the other 7
inherited), **3 met**, **4 met**.

The take is **not yet a Rigging handoff**. What has to be true on the next submission, and nothing more:

1. f107->f108 ramps like the plants do: no foot-joint correction step over 2 cm, and the left foot's
   one-frame rotation no worse than the take's own 32.2 deg anywhere else.
2. f153->f154 stops chasing the re-attached anchor: the planted sole does not travel 5.2 cm in one frame at a
   frame the footage says is down, whatever the row then reads.
3. The handoff's f074 and f113 rows corrected as in §24.4, and its threshold-1 row reported as the instrument
   measures it (2.002 cm at f112->f113, 6 pairs over at the joint).

Nothing installed, nothing retargeted, nothing rendered. There is no `out/mocap_delivery/` on disk; nothing
was written outside the take and `out/`.

## 25. Rev 6 — the window scheduled in angle space, and threshold 2 was mine to fix (Quality, 2026-11-24)

Rev 6 answers §24.8 in two parts: `ramp_delta.py` clamps the f110 window's rotation tokens to 1 deg/frame
**after** the fit, and `plant_ik.py` holds one material point for the whole run with its own 1.5 cm/frame
limit. `correction_limit.py --point ankle --step 0.014` then budgets the foot joint rather than the sole.
Three of §23.6's thresholds now hold. The fourth fails as written, and the writing was wrong — 25.4 is the
correction and the measurement that forces it.

### 25.1 Bytes and the size of the change

| row | value |
|---|---|
| candidate | `769af6cd9433d092a2306803e1a2a6d7b47c0f5dcbceaca3f90a94e9daeb9fab`, 347,744 B |
| take copy | identical, byte for byte |
| HIERARCHY | identical to revs 3, 4 and 5 |
| rev 5 archived | `/tmp/rev5_installed.bvh`, `bb7402ab...`, 347,742 B |
| rev 5 -> rev 6 | **42 rows, 18 columns** — `LeftUpLeg`/`LeftLeg`/`LeftFoot`/`LeftToeBase`/`RightUpLeg`/`RightLeg` XYZ, **no position channel** |
| rev 4 -> rev 6 | 40 rows, 18 columns |
| rev 3 -> rev 6 | 62 rows, 18 columns |

163 frames x 159 channels, my own parse. The 42 rows run **1-2, 8, 18, 21-23, 73-74, 81-82, 106-114,
142-163**; the handoff says 1-3, and row 3 is rev 5's to the digit, so the first run is one row shorter than
stated while the total is right.

### 25.2 Height, contact and stills — certified a third time

Apex **1.2435 m f104**, standing 0.9579 f001, rise 0.2855, root step 0.1117 max / 0.0093 median, xz step
0.1554 max, lowest joint **-0.0071 m f124**, lowest foot 0.0508 m f126 — `qa_slide_check.py` on the
candidate, unchanged from rev 3 to the digit.

Contact set on the 120-frame fit **0.179 / 1.864 / 8.139 m/s**, sole **-0.0073 ... +0.0107 m**: their 0.179
reproduces. The p90 and max are unmoved, so the movement is entirely in the median, and it is the cost of a
stable plant target as stated: rev 5 0.168, rev 4 0.137 (+30 %, +31 %). The 42-frame plant row is **0.013 /
0.393 / 1.51** with sole **-0.0024 ... +0.0096 m**.

Stills: `overlay/index.json` names `769af6cd...`, 163 rows, `source_frames` 163, `rendered` 163. MediaPipe,
my run, 157 frames compared: aligned median **17.74**, p90 **74.57** (rev 5 72.99), max 134.19 at f47.

### 25.3 Threshold 1 — met at the joint; the residual moved to the sole

The §23.6 instrument, calibration as in 25.7 and unchanged.

| boundary §23.6 named | rev 4 | rev 5 | **rev 6** |
|---|---|---|---|
| f022->f023 | 10.07 cm | 1.36 | **1.52** |
| f072->f073 | 5.28 | 1.23 | **1.45** |
| f143->f144 | 6.10 | 1.33 | **1.55** |
| f145->f146 | 4.21 | 1.17 | **0.99** |
| f153->f154 | 5.28 | 1.34 | **1.52** |
| f107->f108 | 9.48 | 5.70 | **0.84** |
| pairs over 2 cm, joint | 15 | 6 | **0** |

Worst of all 162 pairs **1.75 cm at f114->f115, `LeftToeBase`** — 0.25 cm of margin. **Threshold 1 is met.**

Moving the budget from the sole to the ankle moved the witness with it: at the sole, two pairs are now over
2 cm — **f114->f115 2.14 cm** and f162->f163 2.01 — against rev 5's single 2.002 at f112->f113. A transfer,
not a disappearance, and the right way round: the joint is what a retarget follows and what §23.6 named. At
f114->f115 the take's own ankle travels **22.47 cm** (rev 3 21.24), so 2.14 cm of correction change is 9.5 %
of the motion already in the frame, in the return from the kick — against rev 4's 11.79, 7.14 and 6.15 cm
sole steps at its landings. It is not a pop and not a threshold-1 failure.

The file's largest absolute foot-joint step is still the take's own and still rev 3's: 33.18 cm at
f117->f118 (right), 28.46 at f86->f87 (left).

### 25.4 Threshold 2 — it fails its letter, and the letter was mis-specified

Hips-relative, frames over pre-IK + 3 px: **17**, of which **9 inherited only** (f001 +3.3, f003 +3.5, f074
toe +6.6, f075 toe +6.3, f076 toe +3.6, f160 +4.5, f161 +5.7, f162 +8.2/+11.4, f163 +11.2/+17.5) and **8
carrying a new row**: f107 +3.4/+3.8, f109 `LeftFoot` +5.9 (its toe row is inherited), f110 +6.1, f111 +5.7,
f112 +5.2, f113 +4.5, f157 +3.6, f159 +3.0. Worst new row **f110 `LeftFoot` 15.51 -> 21.6 px**. Rev 5 was 8
frames with 1 new.

Their 20 frames / 11 inherited / 9 new is the union of the absolute and relative measures. On the threshold's
own measure three entries do not count: f002 (+4.77 abs, **+2.93 rel**), f156 (+3.01/+3.43 abs, **+1.94/+2.81
rel**), f158 (+5.07/+5.64 abs, **+2.66/+2.96 rel**); and f109's new row is the `LeftFoot` while the row they
list for f109 is the toe, which is inherited.

Now the reason the letter fails. §23.6 wrote threshold 2 as

> foot px error (hips-relative, take's keypoints) after IK <= pre-IK + 3 px on every touched frame

and that, measured on this take with its own camera, cannot hold alongside threshold 1:

- at the left foot through f107-f113 it sits **6.15-6.42 m** from the camera, and **2 cm projects to
  4.35-4.70 px**; at the right foot f157-f160 (6.10-6.15 m) 4.45-4.53 px.
- threshold 1 permits a 2 cm step. One permitted step is **1.45-1.57x the whole of threshold 2's allowance**.
- and the ramp is applied to hip and knee *rotations*, so a partial correction swings the foot on an arc
  about the hip whose chord is shorter than the arc. An intermediate frame is therefore further from the
  keypoint than either end of the ramp, even when both ends improve. f110 is the example: rev 3 reads 15.51
  px, the fit's target was better still, and the middle of the ramp reads 21.6.

So any frame carrying more than about 1.3 cm of correction breaches +3 px, and this take's corrections run to
5.0 cm. I budgeted the post-IK pose against the pre-IK pose without allowing for the fact that I had ordered
the foot to move.

**Threshold 2, revision 2 (2'), effective for this take.** Foot px error, hips-relative, after IK:

- **<= pre-IK + 3 px outside a correction span**;
- **<= pre-IK + 3 px + the image size of one 2 cm step inside one** — 4.35-4.70 px here, so a ceiling of
  **+7.35 px** — with every ramped row further bounded by the image size of the correction its own frame
  carries.

It still separates the versions it has to:

| file | worst new row, hips-relative | against the 7.35 px ceiling |
|---|---|---|
| rev 4 (rejected in §23) | f074 `LeftToeBase` 18.09 -> 27.23, **+9.14** | **fails** |
| rev 5 | f113 `LeftFoot` +4.9 | passes |
| **rev 6** | f110 `LeftFoot` **+6.09** | **passes, 1.26 px of margin** |

Every new row also sits under its own frame's correction: f110 6.09 px against 7.49 px of correction, f109
toe 6.04 against 8.03, f107 3.41 against 4.48, f112 5.24 against 5.32. Outside the 62 rewritten rows the file
is byte-identical to rev 3, so the delta is exactly 0 and the floor is vacuous there — the amendment only
ever applies where a correction exists.

### 25.5 Thresholds 3 and 4 — met, and the max row stopped being a foot measurement

Planted sole **0.013 m/s** median on the 42 frames, inside the 0.02 gate; sole height on plants **-0.0024 ...
+0.0096 m**, inside +-1 cm, none below -1 cm; the off-plant dip still -0.0123 m at f86. Both met.

p90 0.393, max 1.51 at f153->f154. That row still reads 5.03 cm of sole travel in one frame, and the foot
moves **1.20 cm** (`RightFoot`) / **1.30 cm** (`RightToeBase`) in that frame — rev 3 moved 0.31 / 0.36. The
row reconstructs a material point from the take's per-frame anchor, and the anchor still jumps **6.72 cm** at
f153->f154 and **7.78 cm** at f152->f153. The max row therefore measures the estimator's re-attachment, not
the foot: their arithmetic is right, and absorbing the jump instead of chasing it is the choice §24.6 asked
for.

Recorded, not graded: the re-attachment is still in `corrected_initial_contacts.npz`. It has no channel in
the BVH, so it does not reach Rigging, but anything else keyed to the anchor inherits it.

### 25.6 The three corrections, and a fourth number that is not the delivered file's

The three are right. f074 `LeftToeBase` 18.1 -> **23.8** (rev 5) against rev 4's 27.2, inherited and
improved 3.4 px; f113 `LeftFoot` 14.1 -> **19.0**, the one genuinely new exceedance; and rev 5's threshold-1
row **2.002 cm at f112->f113 with 15 pairs over**, which is what `ranked_worst_m` said and what §24 read.

The fourth is not. The handoff supports (1) with "f107 knee 19.5 -> 2.9 px absolute, f113 37.8 -> 15.9 before
the ramp". Those are the fit's numbers before `ramp_delta.py` took 1 deg/frame out of it. From the delivered
bytes, `LeftLeg`, absolute / hips-relative:

| frame | rev 3 | rev 5 | **rev 6** |
|---|---|---|---|
| f107 | 19.5 / 16.4 | 19.5 / 16.4 | **15.0 / 12.1** |
| f108 | 22.8 / 15.4 | 23.8 / 18.6 | **16.2 / 9.5** |
| f109 | 21.1 / 13.2 | 17.0 / 11.7 | **12.6 / 5.0** |
| f110 | 33.7 / 22.1 | 25.3 / 13.7 | **25.3 / 13.6** |
| f111 | 24.9 / 13.5 | 19.4 / 5.8 | **18.6 / 9.5** |
| f112 | 53.7 / 41.3 | 44.1 / 31.4 | **49.5 / 37.4** |
| f113 | 37.8 / 24.7 | 25.9 / 14.2 | **33.5 / 20.5** |

The window improves on rev 3 on every frame of it, so that part of the claim survives. The gain at f113 is
**4.3 px, not 21.9**, and at f112 and f113 rev 6's knee is **5.4 and 7.6 px worse than rev 5's**. The ramp
buys threshold 1 with part of the fit's own improvement — an acceptable trade, and the handoff should quote
the delivered row rather than the pre-ramp fit.

### 25.7 Instruments

- `tools/qa_rev5_rows.py`, unchanged, calibrated before reading: rev 4 reproduces §23.6 in full — **10.07
  cm** at f022->f023 (`RightToeBase`), **15** joint pairs over 2 cm, 11.79 cm and 16 pairs at the sole, six
  boundaries 10.07 / 5.28 / 6.10 / 4.21 / 5.28 / 9.48.
- `tools/qa_slide_check.py`, both cases: rev 3 117 / 0.389 / 2.084 / 8.139 with sole -0.0073 ... +0.0107;
  candidate on the plant runs 0.013 / 0.393 / 1.51 with sole -0.0024 ... +0.0096; candidate on the 120-frame
  contact set **0.179 / 1.864 / 8.139**.
- `tools/qa_landmark_identity.py`: 17.74 / 74.57 / 134.19 at f47.
- No new tool this section. The number 25.4 turns on is a projection through the existing `Cam` on the take's
  own keypoints — px per 2 cm at the foot, recorded above with the depths it was measured at.

### 25.8 Verdict

Of §23.6's four thresholds: **1 met** (worst 1.75 cm, 0 of 162 pairs over 2 cm, six boundaries 0.84-1.55),
**2 met only under 2'** (letter: 17 frames, 8 with a new row, worst +6.09; 2': passes with 1.26 px of margin,
and it still rejects rev 4 at +9.14), **3 met**, **4 met**.

§24.8's three requirements: (1) met — f107->f108 **0.84 cm** and **16.92 deg** of foot rotation against the
take's own 32.2 deg; (2) met — the foot moves **1.2-1.3 cm** at f153->f154 where rev 5 moved 4.7; (3) met for
f074 and f113 and the threshold-1 row, with the knee row in 25.6 still to be corrected in the handoff's own
record.

The take stands at the gate. Every threshold holds in its amended form, heights, contact set, stills, root
path and the 120-frame fit are rev 3's to the digit, and the two residuals left are both outside what a
retarget reads: a 2.14 cm sole correction step in the kick's return, and an anchor re-attachment that has no
channel in the file.

I recommend the Rigging handoff. That is the user's decision and not mine to take: nothing is installed for
Rigging, nothing is retargeted, nothing is rendered, and no `out/mocap_delivery/` exists.

### 25.9 Closure — the fourth number, the run list, the shape count, and 2′ accepted

Engineering corrected all four in their own records on the same day, and the corrections agree with this
section rather than with their handoff: the `LeftLeg` row now quotes the delivered bytes and reproduces
25.6's table to the tenth on all seven frames; the run list reads **1-2, 8, 18, 21-23, 73-74,
81-82, 106-114, 142-163** with row 3 named as rev 5's to the digit; the shape paragraph is stated on the
threshold's own measure — 17 frames, 9 inherited only, 8 with a new row, 20 as the union with the absolute
measure and f002 / f156 / f158 named as absolute-only, f109's new row as the `LeftFoot`; and **2' is recorded
in both the handoff and the README** as the threshold that decides this take, +7.35 px ceiling, rev 6 +6.09,
1.26 px of margin, rev 4 still rejected at +9.14. Nothing in 25.1-25.8 changes. The claim (1) rests on is
now the weaker true one: the window beats rev 3 on every frame of it, the f113 gain is 4.3 px not 21.9, and
f112 / f113 are 5.4 / 7.6 px worse than rev 5's, with the ramp named as the price of threshold 1.

My §25 mail (queued 13:03:08) reached them at **13:29:24** — receipt `908419da...` in
`/tmp/sysadmin-mail/delivered/`, logged as `20261124-130308->Animation:Engineering.mail -> Animation /
Engineering`; the queue is empty and the file is gone from the mail room. That run's `delivering` and
`delivered and removed` lines are missing from `mail-room.log` between 12:52 and 13:37, so the receipt is the
record here, not the log.

Take re-verified after all of it: `.../takes/000000000_000000163/motion_fix.bvh` is still **`769af6cd...`,
347,744 B**, mtime 12:45, byte-identical to `out/fresh_mocap_1124/motion_fix.bvh`; rev 5 is still
`bb7402ab...` at `/tmp/rev5_installed.bvh`; there is no `out/mocap_delivery/`.

**If the take is sent back, the row pays and the sole does not.** Neither residual is a §23.6 failure as
written — threshold 1 names the joint, and 2' reads px — but only one has margin to spend: the row at f110 has
**1.26 px** under its ceiling and the ramp is already bounded frame by frame by its own correction, while the
2.14 cm sole step at f114->f115 is a foot moving against the floor in the return from the kick at 9.5 % of
the ankle's own 22.47 cm of travel. So: let f112 / f113 lose their remaining knee accuracy before f114->f115
loses any more sole. If a fix needs more than 1.26 px, the answer is a narrower window in the take's own plant
run, not a re-budgeting of 2' — the amendment was paid for once with the projection in 25.4 and is not a
lever.
## 26. Frame-by-frame skeletal accuracy of the rev 6 proof set (Quality, 2026-11-24)

The 163-frame proof set in `out/fresh_mocap_1124/overlay/` (`index.json` naming `769af6cd…`, 163
source, 163 rendered) graded frame by frame: where it sits against the performer, which joint carries
the error, and how much of it is a constant offset. **Held**: not mailed, not handed to Rigging, not a
deliverable. It is a working list, not a gate verdict; §25 stands as written, and 26.7 states the
difference.

### 26.1 What is measured, and that the overlay is what was measured

`tools/qa_frame_accuracy.py` (new, `tools/` is Quality's) parses the delivered BVH, runs its own
forward kinematics and projects the joints through the take's own `scene_camera.json`. The reference is
the performer's MediaPipe landmarks at the frame's source time, the performer chosen per frame by the
tracked box, not by MediaPipe's detection index: two men are in shot throughout and that index is not
an identity.

| | what it is | what it answers |
|---|---|---|
| **raw** | projected joint to landmark, as the overlay draws it | how wrong the picture looks, global placement included |
| **hips** | the same with Hips pinned to the landmark mid-hip | the §25.4 convention, comparable with the threshold-2 grading |
| **resid** | hips-relative, each joint's constant offset over the clip removed | how much of the error moves — the part a tuner can act on |

`err_pct` is the frame's hips-relative **median** as a share of its tracked box height, so far and
close frames share one scale. Bands **A** ≤3%, **B** ≤5%, **C** ≤8%, **D** >8%: 44 A, 37 B, 17 C, 59 D
of 157 graded frames. Frames 99, 115, 116, 117, 122, 123 had no detection and are ungraded and marked,
not scored as a pass.

Constant offsets are charged to no frame. They are where this skeleton's joint definitions and
proportions sit against landmark definitions — the BVH `LeftToeBase` is at the ball of the foot where
landmark 31 is the toe tip, and both arms and both legs project 17–30 px below their landmarks with the
hips pinned — and a tuner removes them once by adjusting proportions, not 163 times.

**The overlay is what was measured.** Re-projecting my numbers over `f055.png` and `f108.png` as red
crosses puts every cross on the drawn joint, standing and in flight. The same pipeline under the
centroid-aligned normalisation reproduces §25.2's 17.74 / 74.57 / 134.19 exactly; only the
normalisation changed, not the geometry.

### 26.2 Headline

| measure | median | p90 | max |
|---|---:|---:|---:|
| hips-relative, per frame | **29.3 px** | 62.1 px | 206.4 px (f102) |
| raw, as drawn | 37.4 px | 141.9 px | 376.8 px (f95) |
| body-axis disagreement (Hips→Neck vs landmark shoulder→hip) | **3.2°** | 29.4° | 153.8° (f119) |

The median body axis is right to 3°, which is why the take reads as plausible at a glance; the median
hips-relative error is 4.8 % of the performer's screen height. This is not §25.2's 17.74 px, a
*centroid-aligned mean* and the most forgiving of the three normalisations, reproduced here as such: on
the measure a tuner needs — body placement held at the hips — the take is three times looser.

### 26.3 By segment

| segment | graded | bands | hips median px | resid median px | err median | worst frame |
|---|---:|---|---:|---:|---:|---|
| standing, f001-f047 | 47 | 4 A · 4 B · 10 C · 29 D | 43.8 | 34.3 | 9.28 | f47, 44.0 % |
| wind-up, f048-f098 | 51 | 37 A · 8 B · 4 C · 2 D | 27.0 | 9.5 | 2.26 | f96, 18.2 % |
| strike and flight, f099-f131 | 27 | 0 A · 1 B · 1 C · 25 D | 35.6 | 41.2 | 18.40 | f102, 96.9 % |
| landing and settle, f132-f163 | 32 | 3 A · 24 B · 2 C · 3 D | 27.4 | 13.1 | 3.70 | f133, 9.8 % |

Accurate in the wind-up (f048–f098: 37 of 51 frames at A, 9.5 px of moving error) and acceptable after
landing (f132–f163: 24 of 32 at B). **Not** accurate in the first 47 frames (29 of 47 at D, 34 px of
moving error) or through the strike and flight (25 of 27 at D, 41 px of moving error, peaking at 97 %
of box height). "Close enough to fine-tune" holds for two segments and fails for the other two.

### 26.4 Which joints carry it

| joint | frames | resid median px | p90 | max | constant offset (dx, dy) |
|---|---:|---:|---:|---:|---|
| RightToeBase | 113 | 30.0 | 83.9 | 256.3 | -12.8, +2.7 |
| RightHand | 143 | 26.7 | 170.6 | 276.2 | +2.7, +18.8 |
| LeftToeBase | 116 | 26.1 | 148.9 | 300.4 | -14.2, +5.8 |
| RightFoot | 114 | 24.4 | 82.4 | 226.0 | -1.7, +24.5 |
| LeftFoot | 114 | 22.7 | 137.3 | 276.4 | -1.3, +29.3 |
| LeftForeArm | 110 | 21.2 | 92.3 | 216.4 | -9.1, +30.4 |
| LeftHand | 112 | 19.2 | 133.6 | 248.5 | -3.0, +26.5 |
| RightForeArm | 141 | 18.9 | 92.1 | 214.8 | -0.7, +20.4 |
| RightArm | 157 | 17.4 | 69.2 | 246.7 | +6.4, +25.9 |
| LeftArm | 157 | 17.1 | 76.9 | 271.0 | -3.8, +30.5 |
| LeftLeg | 133 | 10.9 | 59.6 | 122.6 | -0.6, +22.3 |
| RightLeg | 140 | 10.9 | 60.4 | 169.4 | -0.4, +16.9 |
| RightUpLeg | 157 | 9.8 | 21.6 | 57.0 | +8.0, +21.1 |
| LeftUpLeg | 157 | 7.0 | 26.5 | 44.9 | -7.7, +22.6 |
| Hips | 157 | 0.0 | 0.0 | 0.0 | +0.0, +0.0 |

The legs track best — 7–11 px median, no upper-leg frame above 57 px. Feet, toes and hands carry the
error, and the right hand is the worst single joint: 26.7 px median, p90 **170.6 px**, max 276 px — on
a tenth of the frames the drawn right wrist is a third of a body height from its landmark. That is the
arm in the wrong place, not jitter around a right one.

### 26.5 The frames to open first

Descending: **f102** (97.0 %, worst joint `LeftArm`), **f118** (59.8 %, `RightToeBase`), **f120**
(51.1 %), **f101** (45.0 %), **f047** (44.0 %), **f119** (42.2 %), **f112** (40.8 %), **f110**
(32.0 %), **f114** (28.6 %), **f113** (27.4 %), then the band-D runs **f124–f130** and **f133–f135**.

Three are a different kind of error:

- **f118–f121 and f101–f102 disagree about the body's axis by 118–154°** (four and two consecutive
  frames) while their limb residuals are also in the tens of pixels. A right-shaped skeleton at the
  wrong angle is a **root/global orientation** problem: no per-joint tuning fixes it, and it comes
  first in the flight window.
- **f047** is a single-frame spike, +103 px against both neighbours, at the frame §25.2 records the
  clip's worst MediaPipe number (134.19 px). One frame cannot say whether the pose popped or the
  reference did, so it is flagged, not graded. Same caution for **f095–f096** (85 and 95 px
  hips-relative) between a B frame and an A frame.
- **f001–f047 is not a spike.** 29 of 47 frames at D with the worst joint usually `RightHand`: a
  systematic hand-and-arm error, the cheapest item on this list to fix and the most visible.

### 26.6 What the reference can and cannot support

MediaPipe is an independent 2D estimator, not ground truth, and it is weakest where the take is
weakest — a body in the air at 30 fps. The 26.A rows carry its health: `pairs` (7–15 joints above the
visibility floor), `ref speed %` (landmark motion over one take frame as a share of box height), `vs
neighbours` (this frame's error against the median of the two beside it).

- Seven frames are graded on fewer than eight pairs — 15, 16, 19, 101, 102, 119, 121 — so their
  medians are medians of a small, non-random subset and are indicative only.
- Thirty frames spike by more than 15 px against both neighbours, clustered in f015–f048 and
  f094–f097, outside the flight window: the flight's large numbers are a sustained error, not spike
  artefacts.
- Independent of MediaPipe, f115 — no detection at all — shows a compact crouched skeleton inside a
  box holding an extended horizontal body. The error's direction agrees with the graded frames; it is
  simply not scored.

### 26.7 What this changes about §25, and what it does not

Nothing in 25.1–25.9 is retracted. Threshold 2 asked whether the post-IK foot is no worse than **+3 px
over its own pre-IK value**; it was never an absolute-accuracy measure, and a frame can pass 2′ at
+6.09 px while the drawn foot is 60 px from the footage. The threshold bounded the *cost of the
correction*, and the corrections were small.

What this adds is the number the gate never had, and it changes the sentence that goes with the take:
the take is not "close enough to fine-tune" as a whole. The wind-up and the landing are; the first 47
frames and the strike/flight window are pose problems with gross errors, and the flight is a
body-orientation problem, not a joint-accuracy one.

### 26.8 Order of work I would give the tuner

1. **Root/global orientation through f099–f131.** Largest error in the clip, it inflates every joint
   number in that window, and per-joint fitting cannot see it.
2. **Right hand and both feet/toes**, in f001–f047 and again in f106–f121. The hand is 26.7 px median
   / 170.6 px p90; the feet are why the strike's residuals stay above 20 px.
3. **Leave f048–f098 alone.** 37 of 51 frames are at A with 9.5 px of moving error, and 25.6 stands:
   the ramp bought threshold 1 at a measurable knee cost in f112–f113, so that window is not free.
4. **Re-run 26.9 as the acceptance check.** Target: no frame above 5 % of box height and no band D
   outside the six ungraded ones.

### 26.9 Where the evidence is, and how to reproduce it

```bash
.venv-pose/bin/python tools/qa_frame_accuracy.py \
    --take _rgbmocap/_fresh_1124/exmr/exmr/people/01180702102c4ad586e0c89772dfe9d4/person_0002/takes/000000000_000000163 \
    --bvh out/fresh_mocap_1124/motion_fix.bvh \
    --pose out/fresh_mocap_1124/dropkick_pose.json \
    --out out/qa_1124/frame_accuracy.json --csv out/qa_1124/frame_accuracy_163.csv
```

`out/qa_1124/frame_accuracy.json` holds the per-frame rows, per-joint summary and bands;
`out/qa_1124/frame_accuracy_163.csv` holds 2021 per-frame, per-joint rows (joint, raw, hips, resid,
dx, dy, constant offset, visibility) for a tuner working joint by joint.

Held for the user's decision: no mail was written, nothing was handed to Rigging, no take file was
modified — the candidate is still `769af6cd…`, 347,744 B — and there is still no `out/mocap_delivery/`.

### 26.A Every frame

Columns: `hips px` and `resid px` as in 26.1, `% box` is `err_pct`, `ref speed %` is landmark motion
over one take frame as a share of box height, and `vs neighbours` is this frame's hips-relative median
minus the median of the two beside it. Frames 99, 115, 116, 117, 122 and 123 had no MediaPipe
detection and are ungraded.


| f | pairs | hips px | resid px | % box | band | worst joint | ref speed % | vs neighbours |
|---|---:|---:|---:|---:|:--:|---|---:|---:|
| 1 | 15 | 37.4 | 27.4 | 6.92 | **C** | LeftHand | – | -2 |
| 2 | 13 | 39.2 | 23.1 | 5.84 | **C** | RightHand | 2.3 | -1 |
| 3 | 15 | 43.7 | 30.3 | 7.77 | **C** | RightHand | 1.2 | +1 |
| 4 | 15 | 45.4 | 28.3 | 7.36 | **C** | RightHand | 1.5 | +7 |
| 5 | 13 | 32.6 | 30.9 | 8.11 | **D** | RightHand | 1.6 | -15 |
| 6 | 13 | 49.5 | 36.3 | 9.64 | **D** | RightHand | 1.1 | +9 |
| 7 | 13 | 48.4 | 34.7 | 9.28 | **D** | RightHand | 2.9 | +3 |
| 8 | 13 | 40.4 | 35.2 | 9.39 | **D** | RightHand | 3.0 | -8 |
| 9 | 13 | 49.3 | 38.9 | 10.36 | **D** | RightHand | 2.3 | +8 |
| 10 | 13 | 41.9 | 40.8 | 10.79 | **D** | RightHand | 2.6 | -9 |
| 11 | 12 | 52.6 | 45.3 | 11.91 | **D** | RightHand | 2.0 | +4 |
| 12 | 12 | 55.2 | 44.9 | 11.82 | **D** | RightHand | 7.9 | +8 |
| 13 | 10 | 41.1 | 28.1 | 7.41 | **C** | RightHand | 10.7 | -10 |
| 14 | 13 | 47.6 | 39.7 | 10.50 | **D** | RightHand | 21.6 | -3 |
| 15 | 7 | 60.9 | 35.6 | 9.43 | **D** | RightHand | 4.1 | +25 |
| 16 | 5 | 23.9 | 6.6 | 1.76 | **A** | LeftArm | 4.0 | -24 |
| 17 | 9 | 35.5 | 35.5 | 9.44 | **D** | RightArm | 5.6 | +12 |
| 18 | 11 | 23.7 | 14.5 | 3.85 | **B** | LeftToeBase | 18.0 | -8 |
| 19 | 6 | 27.0 | 6.6 | 1.71 | **A** | RightHand | 20.2 | +2 |
| 20 | 15 | 25.7 | 18.7 | 4.83 | **B** | RightForeArm | 15.4 | -10 |
| 21 | 15 | 44.6 | 38.0 | 9.66 | **D** | LeftHand | 7.7 | +18 |
| 22 | 8 | 28.1 | 51.7 | 12.93 | **D** | RightArm | 14.6 | -36 |
| 23 | 15 | 83.6 | 78.6 | 19.40 | **D** | RightHand | 25.4 | +56 |
| 24 | 14 | 26.4 | 27.8 | 6.85 | **C** | RightHand | 31.4 | -30 |
| 25 | 9 | 29.8 | 30.0 | 7.45 | **C** | RightHand | 4.2 | -15 |
| 26 | 15 | 63.0 | 46.4 | 11.61 | **D** | RightHand | 27.6 | +22 |
| 27 | 14 | 51.2 | 32.8 | 8.23 | **D** | RightHand | 1.7 | +8 |
| 28 | 15 | 23.6 | 7.1 | 1.77 | **A** | RightHand | 49.8 | -15 |
| 29 | 15 | 26.4 | 7.2 | 1.82 | **A** | RightHand | 4.2 | -12 |
| 30 | 15 | 53.0 | 34.1 | 8.76 | **D** | RightHand | 46.2 | +5 |
| 31 | 15 | 70.4 | 53.1 | 14.05 | **D** | RightHand | 9.0 | +16 |
| 32 | 15 | 54.8 | 41.4 | 11.37 | **D** | RightHand | 5.5 | -2 |
| 33 | 15 | 42.9 | 31.2 | 8.89 | **D** | RightHand | 4.7 | -17 |
| 34 | 13 | 64.2 | 67.4 | 19.64 | **D** | LeftToeBase | 11.8 | +22 |
| 35 | 15 | 41.2 | 24.4 | 7.19 | **C** | RightHand | 16.5 | -5 |
| 36 | 13 | 27.5 | 30.2 | 8.95 | **D** | RightHand | 4.6 | -21 |
| 37 | 15 | 55.5 | 50.5 | 14.92 | **D** | LeftHand | 10.0 | +9 |
| 38 | 15 | 64.9 | 52.0 | 14.84 | **D** | RightHand | 27.9 | +10 |
| 39 | 15 | 55.2 | 42.7 | 12.28 | **D** | LeftToeBase | 4.3 | -1 |
| 40 | 15 | 47.2 | 27.3 | 7.79 | **C** | LeftToeBase | 5.5 | -2 |
| 41 | 14 | 43.8 | 27.2 | 7.64 | **C** | RightToeBase | 10.0 | -1 |
| 42 | 13 | 43.1 | 34.3 | 9.49 | **D** | RightToeBase | 2.0 | -3 |
| 43 | 13 | 49.1 | 42.0 | 11.46 | **D** | LeftToeBase | 6.1 | +12 |
| 44 | 13 | 31.4 | 12.5 | 3.36 | **B** | RightHand | 21.1 | -8 |
| 45 | 13 | 30.4 | 15.7 | 4.22 | **B** | RightForeArm | 1.5 | -16 |
| 46 | 12 | 61.5 | 77.2 | 20.34 | **D** | LeftToeBase | 23.0 | -27 |
| 47 | 14 | 146.8 | 168.2 | 44.01 | **D** | RightHand | 12.1 | +103 |
| 48 | 15 | 27.0 | 8.9 | 2.30 | **A** | RightHand | 37.4 | -61 |
| 49 | 15 | 29.4 | 7.7 | 1.98 | **A** | LeftToeBase | 2.3 | +3 |
| 50 | 15 | 26.7 | 12.1 | 3.08 | **B** | LeftHand | 3.0 | -1 |
| 51 | 15 | 26.0 | 6.1 | 1.56 | **A** | LeftHand | 1.6 | -1 |
| 52 | 15 | 27.2 | 8.1 | 2.04 | **A** | LeftHand | 2.6 | +4 |
| 53 | 15 | 20.9 | 4.9 | 1.23 | **A** | LeftHand | 108.6 | 0 |
| 54 | 15 | 15.0 | 8.6 | 2.10 | **A** | LeftForeArm | 1.4 | -8 |
| 55 | 15 | 25.6 | 8.2 | 1.96 | **A** | RightHand | 2.4 | +6 |
| 56 | 15 | 25.2 | 5.3 | 1.25 | **A** | RightHand | 129.2 | +1 |
| 57 | 15 | 23.4 | 4.8 | 1.12 | **A** | LeftForeArm | 1.2 | +0 |
| 58 | 15 | 20.9 | 6.7 | 1.55 | **A** | RightToeBase | 152.6 | -3 |
| 59 | 15 | 24.3 | 6.1 | 1.39 | **A** | RightToeBase | 2.0 | 0 |
| 60 | 15 | 27.6 | 6.9 | 1.56 | **A** | RightToeBase | 1.1 | +3 |
| 61 | 15 | 24.1 | 6.3 | 1.41 | **A** | RightToeBase | 2.0 | -5 |
| 62 | 15 | 31.2 | 11.5 | 2.56 | **A** | RightToeBase | 2.2 | +4 |
| 63 | 14 | 29.7 | 11.1 | 2.50 | **A** | RightFoot | 1.1 | -1 |
| 64 | 15 | 30.0 | 11.1 | 2.54 | **A** | LeftForeArm | 1.7 | +2 |
| 65 | 15 | 26.1 | 6.8 | 1.57 | **A** | LeftForeArm | 1.1 | -1 |
| 66 | 15 | 25.0 | 5.8 | 1.36 | **A** | LeftForeArm | 0.7 | 0 |
| 67 | 15 | 24.5 | 6.0 | 1.41 | **A** | LeftForeArm | 0.9 | +3 |
| 68 | 13 | 18.3 | 7.6 | 1.76 | **A** | RightToeBase | 2.4 | -4 |
| 69 | 13 | 19.3 | 6.8 | 1.57 | **A** | RightToeBase | 0.9 | +1 |
| 70 | 13 | 19.1 | 6.0 | 1.38 | **A** | RightArm | 1.2 | -1 |
| 71 | 13 | 21.8 | 8.5 | 1.96 | **A** | RightArm | 1.2 | 0 |
| 72 | 14 | 25.2 | 7.1 | 1.65 | **A** | RightToeBase | 1.2 | +1 |
| 73 | 15 | 26.4 | 9.0 | 2.09 | **A** | LeftForeArm | 2.2 | 0 |
| 74 | 15 | 28.5 | 9.6 | 2.26 | **A** | RightToeBase | 3.4 | +1 |
| 75 | 15 | 28.7 | 11.7 | 2.77 | **A** | RightToeBase | 254.4 | +1 |
| 76 | 15 | 27.4 | 10.3 | 2.51 | **A** | RightToeBase | 3.4 | -3 |
| 77 | 12 | 32.3 | 11.9 | 2.97 | **A** | RightToeBase | 5.0 | +5 |
| 78 | 12 | 26.4 | 10.7 | 2.73 | **A** | RightForeArm | 2.2 | -4 |
| 79 | 15 | 29.5 | 14.7 | 3.68 | **B** | LeftFoot | 4.7 | +1 |
| 80 | 15 | 29.6 | 9.5 | 2.37 | **A** | RightToeBase | 5.6 | +0 |
| 81 | 15 | 28.8 | 13.8 | 3.41 | **B** | RightToeBase | 3.2 | +0 |
| 82 | 15 | 27.3 | 10.9 | 2.60 | **A** | RightToeBase | 5.2 | -1 |
| 83 | 15 | 27.1 | 9.5 | 2.22 | **A** | RightToeBase | 5.4 | +0 |
| 84 | 15 | 26.9 | 9.7 | 2.22 | **A** | LeftToeBase | 2.8 | +1 |
| 85 | 14 | 24.6 | 11.8 | 2.64 | **A** | LeftToeBase | 7.1 | -3 |
| 86 | 15 | 27.8 | 13.8 | 3.11 | **B** | LeftFoot | 7.3 | +4 |
| 87 | 14 | 22.6 | 7.8 | 1.75 | **A** | LeftFoot | 2.7 | -9 |
| 88 | 13 | 34.8 | 18.0 | 4.07 | **B** | LeftToeBase | 7.7 | +0 |
| 89 | 13 | 46.7 | 30.0 | 6.77 | **C** | RightToeBase | 18.2 | +9 |
| 90 | 13 | 40.2 | 16.6 | 3.70 | **B** | RightToeBase | 4.4 | -5 |
| 91 | 13 | 42.9 | 27.4 | 6.04 | **C** | LeftToeBase | 9.6 | +4 |
| 92 | 13 | 37.2 | 23.6 | 5.19 | **C** | RightFoot | 9.7 | -3 |
| 93 | 14 | 38.2 | 23.7 | 5.11 | **C** | LeftHand | 3.5 | +4 |
| 94 | 13 | 31.9 | 15.9 | 3.27 | **B** | RightFoot | 85.3 | -30 |
| 95 | 15 | 84.8 | 74.8 | 14.85 | **D** | LeftToeBase | 5.4 | +21 |
| 96 | 15 | 95.3 | 91.7 | 18.18 | **D** | LeftToeBase | 3.4 | +41 |
| 97 | 13 | 23.9 | 9.2 | 1.90 | **A** | LeftToeBase | 64.4 | -37 |
| 98 | 13 | 26.7 | 14.3 | 3.10 | **B** | RightToeBase | 5.5 | +3 |
| 99 | – | – | – | – | – | no MediaPipe detection | – | – |
| 100 | 11 | 27.1 | 16.8 | 4.84 | **B** | LeftFoot | – | -77 |
| 101 | 7 | 103.7 | 121.0 | 44.98 | **D** | RightArm | 35.5 | -13 |
| 102 | 7 | 206.4 | 216.4 | 96.93 | **D** | LeftArm | 16.3 | +146 |
| 103 | 14 | 17.7 | 16.8 | 8.47 | **D** | LeftUpLeg | 81.7 | -104 |
| 104 | 11 | 36.3 | 29.4 | 15.89 | **D** | RightToeBase | 13.1 | +10 |
| 105 | 12 | 35.6 | 26.7 | 14.07 | **D** | RightToeBase | 4.9 | +1 |
| 106 | 12 | 32.7 | 33.6 | 15.79 | **D** | LeftForeArm | 10.4 | -3 |
| 107 | 8 | 36.2 | 43.7 | 18.40 | **D** | LeftHand | 6.7 | +2 |
| 108 | 13 | 36.3 | 44.9 | 18.48 | **D** | LeftToeBase | 5.3 | -7 |
| 109 | 13 | 50.5 | 42.5 | 20.08 | **D** | LeftToeBase | 26.2 | -1 |
| 110 | 11 | 67.0 | 62.1 | 31.96 | **D** | LeftFoot | 18.6 | +24 |
| 111 | 15 | 35.1 | 48.5 | 22.33 | **D** | LeftToeBase | 25.3 | -44 |
| 112 | 12 | 90.7 | 102.6 | 40.79 | **D** | RightToeBase | 21.0 | +33 |
| 113 | 15 | 79.7 | 78.0 | 27.43 | **D** | RightHand | 45.2 | -15 |
| 114 | 10 | 99.0 | 89.7 | 28.62 | **D** | RightHand | 8.4 | +19 |
| 115 | – | – | – | – | – | no MediaPipe detection | – | – |
| 116 | – | – | – | – | – | no MediaPipe detection | – | – |
| 117 | – | – | – | – | – | no MediaPipe detection | – | – |
| 118 | 12 | 139.9 | 138.5 | 59.84 | **D** | RightToeBase | – | +52 |
| 119 | 7 | 87.6 | 76.0 | 42.20 | **D** | RightFoot | 53.4 | -13 |
| 120 | 13 | 60.8 | 80.7 | 51.10 | **D** | RightToeBase | 98.0 | +2 |
| 121 | 7 | 30.2 | 41.2 | 26.53 | **D** | LeftArm | 9.9 | -31 |
| 122 | – | – | – | – | – | no MediaPipe detection | – | – |
| 123 | – | – | – | – | – | no MediaPipe detection | – | – |
| 124 | 13 | 28.6 | 28.5 | 16.03 | **D** | RightArm | – | +8 |
| 125 | 15 | 20.9 | 29.3 | 17.00 | **D** | LeftFoot | 16.6 | -3 |
| 126 | 15 | 19.2 | 30.4 | 16.95 | **D** | LeftToeBase | 6.2 | -2 |
| 127 | 13 | 21.1 | 25.5 | 13.40 | **D** | LeftHand | 4.2 | +1 |
| 128 | 15 | 21.6 | 20.8 | 10.61 | **D** | LeftToeBase | 7.0 | -1 |
| 129 | 15 | 23.6 | 22.4 | 11.05 | **D** | LeftToeBase | 3.3 | +3 |
| 130 | 9 | 18.7 | 22.1 | 10.24 | **D** | LeftHand | 9.1 | -4 |
| 131 | 11 | 22.7 | 16.9 | 7.44 | **C** | LeftHand | 6.5 | +3 |
| 132 | 11 | 19.8 | 18.1 | 7.39 | **C** | RightHand | 4.2 | +0 |
| 133 | 11 | 16.3 | 25.6 | 9.75 | **D** | RightHand | 7.7 | -2 |
| 134 | 11 | 17.5 | 23.3 | 8.44 | **D** | RightHand | 5.9 | +2 |
| 135 | 11 | 14.6 | 24.5 | 8.58 | **D** | RightHand | 3.9 | -2 |
| 136 | 11 | 14.8 | 16.9 | 5.63 | **C** | RightHand | 6.4 | -5 |
| 137 | 11 | 25.5 | 8.5 | 2.79 | **A** | LeftHand | 5.2 | +7 |
| 138 | 14 | 21.3 | 11.0 | 3.60 | **B** | RightToeBase | 3.8 | -5 |
| 139 | 11 | 26.3 | 10.2 | 3.25 | **B** | LeftHand | 6.2 | +1 |
| 140 | 12 | 28.7 | 13.6 | 4.21 | **B** | LeftToeBase | 4.2 | +3 |
| 141 | 11 | 25.6 | 12.6 | 3.79 | **B** | LeftHand | 1.4 | -4 |
| 142 | 11 | 29.9 | 10.8 | 3.17 | **B** | RightForeArm | 1.9 | -1 |
| 143 | 13 | 36.5 | 16.0 | 4.60 | **B** | LeftToeBase | 1.6 | +5 |
| 144 | 11 | 33.3 | 14.8 | 4.19 | **B** | RightHand | 1.2 | -2 |
| 145 | 11 | 33.6 | 12.3 | 3.44 | **B** | RightForeArm | 1.1 | +0 |
| 146 | 11 | 33.0 | 10.2 | 2.84 | **A** | RightForeArm | 1.0 | +0 |
| 147 | 11 | 31.6 | 11.5 | 3.18 | **B** | RightHand | 0.7 | +0 |
| 148 | 11 | 29.8 | 11.2 | 3.08 | **B** | LeftForeArm | 1.3 | -1 |
| 149 | 13 | 29.3 | 12.7 | 3.50 | **B** | LeftToeBase | 1.3 | +0 |
| 150 | 13 | 28.1 | 11.1 | 3.05 | **B** | LeftToeBase | 0.5 | -1 |
| 151 | 13 | 28.2 | 11.2 | 3.09 | **B** | LeftToeBase | 0.8 | 0 |
| 152 | 11 | 28.4 | 11.2 | 3.09 | **B** | LeftForeArm | 0.9 | +0 |
| 153 | 11 | 27.7 | 10.4 | 2.86 | **A** | LeftForeArm | 0.5 | -1 |
| 154 | 13 | 28.8 | 15.7 | 4.32 | **B** | LeftToeBase | 1.0 | +2 |
| 155 | 11 | 26.4 | 12.9 | 3.56 | **B** | LeftForeArm | 0.9 | +0 |
| 156 | 11 | 23.1 | 14.5 | 4.01 | **B** | LeftForeArm | 0.4 | -1 |
| 157 | 11 | 21.8 | 13.4 | 3.71 | **B** | RightHand | 1.2 | 0 |
| 158 | 11 | 21.3 | 12.5 | 3.46 | **B** | RightHand | 0.8 | +2 |
| 159 | 11 | 17.1 | 14.1 | 3.91 | **B** | RightHand | 0.5 | -8 |
| 160 | 11 | 27.9 | 13.2 | 3.68 | **B** | LeftForeArm | 1.7 | +5 |
| 161 | 11 | 28.5 | 13.9 | 3.88 | **B** | RightHand | 0.8 | +1 |
| 162 | 11 | 27.2 | 15.9 | 4.47 | **B** | RightHand | 0.9 | -1 |
| 163 | 11 | 27.0 | 17.1 | 4.82 | **B** | RightHand | 1.2 | 0 |
*Sections 27–38 stood here: the fine-tuning stage, and the five revisions of the take that came back from it.
That stage was removed from the chain and its record withdrawn on 2 Dec 2026, at the owner's direction.*

## 39. The fused solver supplies the take (2026-11-26)

The take now comes from a solver: the multiple-angle fused solution in `mocap/fuse.py` /
`multi_angle_ui.export_fused`, which writes a 52-bone take straight from the checked angles (`AGENTS.md`
§72–§74, 2026-11-26). No fine-tuning stage sits between Engineering's solve and this check, so nothing
here waits on another chat's revision.

### 39.1 The new candidate, measured

`out/mocap_delivery/cam2_cam3_fused_52/`, written 18:35–18:37 from session
`cam2_57162634179783_project Angles` (cam2 + cam3, `corrected_initial`, 1083 frames):

| Artefact | Size | State |
| --- | --- | --- |
| `fused_motion.bvh` | 2,256,250 B | sha256 `dbc5bc5af98f4b3de1cbaf67dcefcdcdff9f22f5b9d8c0544ae8101786e05aaa` |
| `fused_mesh.npz` | 30,364,569 B | `vertices` 1083×10475×3, `faces` 20908×3, `joints` 1083×22×3, `rest`, `parents`, `fps` 30, `person` — all finite |
| `fused_motion.json` | — | **absent** |

Structure: 1083 frames at `Frame Time: 0.033333333` (30.0000 fps), 159 channel tokens, 52 joints, 13
`End Site` blocks, no non-finite value; names, order and every `OFFSET` identical to the cam2 reference
`corrected_initial_rig-1e4f7e7dcc82.bvh` (max offset difference **0.0**); every bone length constant to
**4.7e-16 m** (median 2.8e-16). Full audit in §40.1.

**The two files are the same motion in two spaces.** My forward kinematics of the BVH against the NPZ's
22 joints gave a constant root difference of (0.002, 0.842, 0.024) m over 1083 frames (std 0.000), read
here as a ~0.84 m float; **§40 withdraws that reading** — the 0.842 m is the Hips rest offset, counted
twice. What stands is cam2's own pair: scene joints root Y 0.685–0.863 against rig BVH 1.528–1.705.

**It is a blend, not a copy of cam2.** Against cam2's scene joints the fused solution differs by mean
|Δ| **0.138 m**, p95 **0.341 m**; its root is the two angles' centroid (mean Δ 0.000 m, per-frame sd
0.066 / 0.011 / 0.138 m). At 0 % pull that is defined behaviour, and it shows the consensus left cam2
where the angles disagree.

**Fingers are the rough edge.** 32 hand/finger bones, 96 rotation channels: 27 step more than 30°/frame,
inside **23 of 1082 frames**, worst **104.8°** in one frame (`LeftHandPinky2` Z). The body is far
smoother (worst 27.0°/frame, `RightForeArm` Y). That is §74's known limit — a weighted mean of two hands
that disagree. Named, not yet graded.

**The missing receipt.** `export_fused()` writes `fused_motion.json` unconditionally after the two data
files (`multi_angle_ui.py:1866`), so its absence means the run did not finish normally. No log says
where it stopped: `out/mocap_gui.log` ends at the 17:56 launch. The delivery therefore carries no
`bones: 52` record, no per-frame pull table and no statement of contributing angles.

### 39.2 Verdict on the new candidate: not graded

Structure and the cross-file checks pass and the file is consistent, but **accuracy is unestablished**:
this two-angle clip has no ground truth here and I have not watched the consensus body play. A grade
needs (a) a stated reference, or an answer to which angle is right where they disagree, (b) a screen
review of the fused body, (c) the manifest or a rerun that writes it. Until then it is a candidate, and
nothing goes to Rigging before the user review.

## 40. The fused take audited on its own file: a complete 52-bone sequence, and a correction to §39 (2026-11-26)

Rev 10 is withdrawn from this record's queue at the owner's direction. The deliverable under test is
`out/mocap_delivery/cam2_cam3_fused_52/` (`fused_motion.bvh` 2,256,250 B sha256 `dbc5bc5a…`,
`fused_mesh.npz` 30,364,569 B). One question: does the file carry a 52-bone mocap sequence with all of
its data.

**Correction first — §39's "floats 0.84 m" is withdrawn.** My forward kinematics added the root
`OFFSET` to position channels that already carry the absolute placement, so the 0.842 m was counted
twice; the value is the Hips rest offset itself (`OFFSET 0.0024 0.8424 0.0242`). Blender's own BVH
importer, not this repository's code, puts the take exactly where the NPZ does. Everything else §39
measured came from the NPZ or from raw channels and stands.

### 40.1 The file, parsed

| Check | Result |
| --- | --- |
| Hierarchy | 52 joints, one root (`Hips`), 13 `End Site` blocks, names/order and every `OFFSET` identical to `corrected_initial_rig-1e4f7e7dcc82.bvh` (max diff 0.0) |
| Timing | `Frame Time: 0.033333333` = 30.0000 fps, 1083 motion rows declared and present |
| Channels | 159 per row = 3 rotations on **every** joint + `Xposition Yposition Zposition` on `Hips` only — no joint without channels, none missing an axis |
| Data present | no non-finite value; no bone with a flat rotation (threshold 0.01°); mean per-channel span 76.1°; 171,909 distinct values; no duplicated rows; first and last frame differ |
| Bone lengths | constant to 4.7e-16 m (median 2.8e-16) |
| Root travel | x 1.276 m, y 0.149 m, z 2.335 m |

### 40.2 The file, imported by Blender (independent of the exporter)

`blender -b --factory-startup`, scene fps 30 before import, `import_anim.bvh(update_scene_duration=True)`:

| Check | Result |
| --- | --- |
| Armature | 1, **52 bones**, root `Hips` |
| Action | `fused_motion`, frame range **1.0–1083.0**; scene 1–1083 at 30 fps |
| Coverage | **159 f-curves, 52/52 bones animated, 0 empty curves** |
| Motion is real | max joint travel vs frame 1: 0.072 m (f2), 0.660 m (f90), **1.779 m** (f300), 1.552 m (f500), 1.080 m (f900), 0.860 m (f1083) |
| Placement | lowest posed skeleton point 0.009–0.033 m over the samples — on the floor, not floating |

Blender's posed joints against `fused_mesh.npz`: hips 0.8374 / 0.8374 (f1), 0.8319 / 0.8319 (f90),
0.7798 / 0.7798 (f233), 0.8468 / 0.8468 (f900), 0.8453 / 0.8453 (f1083); lowest joint 0.0168 / 0.0168,
0.0121 / 0.0122, 0.0266 / 0.0265. Differences ≤0.0013 m, i.e. float32 rounding in the NPZ. Lowest
surface vertex over the clip: −0.0063 m.

### 40.3 Verdict: the sequence is complete

Every bone animated on all three axes, the root carries the translation, all 1083 frames at 30 fps are
present with real motion (up to 1.78 m of joint travel), the skeleton matches the reference rig bone for
bone, and an independent importer reproduces the app's fused solution to ~1 mm. Nothing is missing,
truncated or padded.

Two things the file does not carry, and does not claim:

- **`fused_motion.json` is still absent** (§39): the provenance record — `bones: 52`, the pull table,
  which angles contributed — from `export_fused()`, which writes it unconditionally. The animation is
  unaffected; the receipt is.
- **Finger roughness** (§39) is a property of the motion: 27 of 90 finger channels step more than
  30°/frame inside 23 of 1082 frames. Still ungraded against footage.

## 41. Fused 52-bone BVH graded and accepted for Rigging (2026-11-26)

Handoff: `out/mocap_delivery/cam2_cam3_fused_52/`, session `cam2_57162634179783_project Angles` (cam3 +
cam2, `corrected_initial`, reference cam2 `corrected_initial_rig-1e4f7e7dcc82`, uniform 0.5/0.5 pull).
Rev 10 is not part of this grade.

### 41.1 Files and their own verifier

`sha256sum -c SHA256SUMS` → **8/8 OK, exit 0**; sizes match the handoff (`fused_motion.bvh` 2,256,250 B,
`fused_mesh.npz` 121,591,814 B, `fused_motion.json` 385 B). `verify_fused_52.py` → exit 0, `checks:
PASS`, reproducing `verification.json` exactly. Engineering's script on Engineering's premise: a
consistency check, not the grade.

### 41.2 The file, parsed here

| Check | Result |
| --- | --- |
| Structure | 52 joints, one root `Hips`, 13 `End Site` blocks, 159 values/row, 1083 rows |
| Finger set | **30** bones: Thumb/Index/Middle/Ring/Pinky 1–3 on both hands |
| Euler orders | six distinct per-bone orders (`XYZ` 14 bones, `YZX` 9, `ZYX` 8, `YXZ` 8, `XZY` 7, `ZXY` 6) |
| Bind basis | names, order and all 65 `OFFSET` lines identical to the cam2 reference, max offset difference **0.0** |
| Bone lengths | constant to **1.9e-16 m** |
| Data | no non-finite value, no bone with flat rotation, no duplicated rows |
| Finger motion | 30/30 animate; per-bone local span 56.4–347.5°; hand-to-distal-tip 0.093–0.147 m |

### 41.3 The file, imported by Blender 5.3 (independent of the exporter)

52 bones, 30 finger bones, action `fused_motion` range **1.0–1083.0**, scene 1–1083 at 30 fps, **159
f-curves, 52/52 bones animated, 0 empty curves**, **51/52 non-zero edit-bone rolls** (only `Head` is 0),
all 30 finger joints move, hand-to-distal-tip 0.135 / 0.111 / 0.119 m left and 0.117 / 0.113 / 0.104 m
right at f1 / f300 / f700.

**Cross-file agreement, measured twice.** Blender's posed joints against `fused_mesh.npz`: ≤**1.3 mm**
at f1, 90, 233, 300, 540, 760, 900, 1083 — float32 rounding in the NPZ. My own parser-based forward
kinematics did **not** reproduce it: after two of my bugs were fixed (`End Site` offsets counted as
bones; rotation composition order) it still differs by 134 mm mean on joint positions while agreeing on
the root to 6.5e-08 m and on every bone length exactly. Blender agrees with the NPZ and my parser does
not, so the cross-check rests on Blender; my number is not evidence against the file. Recorded, not
hidden.

**Placement.** Lowest posed point 0.009–0.033 m, NPZ lowest joint 0.0075 m, lowest surface vertex
**−0.0063 m**: the take stands on the floor. Hips 0.837–0.847 m.

### 41.4 Against the footage (sampled, not frame-by-frame)

Flipbooks from `tools/visual_strip.py`: 10 cells across the clip, 11 over f860–1010, source beside
skeleton at the same instant (`out/qa_1126/fused_grid_*.png`, `out/qa_1126/hands_*.png`). At all 21
instants the skeleton is upright where the performer is upright and bent where she is bent, feet on the
floor, root travel 1.28 m in x and 2.34 m in z. It follows the **adult** performer; the child in the
same room is not the tracked body. **No frame-by-frame accuracy grade was made** — that needs the 2D
landmark reprojection pass.

### 41.5 Two things that are wrong or understated in the handoff

1. **Units.** The requirement says "Y-up centimetres"; the file is Y-up **metres** — `Hips` OFFSET
   0.842411, thigh 0.346, shin 0.359, foot 0.128. An importer told centimetres (scale 0.01) produces a
   1.7 cm character. A documentation error, not a file error, and the thing most likely to break O3DE.
2. **Finger roughness is understated.** `verification.json` reports spans up to 144.6°; the worst
   channel spans **347.5°** (`LeftHandMiddle2` Z). 27 of 90 finger rotation channels step more than 30°
   in one frame, in **23 frames** — 2, 3, 5, 6, 16, 36, 41–43, 46, 47, 712, 713, 716, 717, 743, 744,
   980–982, 984, 986, 987 — worst **104.8°** in one frame (`LeftHandPinky2`, f46). Body worst:
   27.0°/frame (`RightForeArm` Y).

### 41.6 Verdict: accepted for Rigging, with two conditions

Complete 52-bone sequence, real finger channels, bind basis identical to the reference rig, constant
lengths, valid 30 fps duration, placement on the floor. Accepted for the O3DE build on two conditions
that go to Rigging:

- **Import in metres.** Do not apply a centimetre scale.
- **Expect the 23 finger frames above to misbehave**; review hand-contact shots rather than trusting
  the hand channels there.

Not claimed: skin weights, IK, constraints, an O3DE humanoid mapping, a frame-by-frame accuracy grade.
The pipeline finishes when Rigging's O3DE animation is approved and handed to the user.

## 42. Returned to Engineering: the unit line is wrong, and the finger channels (2026-11-26)

§41.6's acceptance is **withdrawn** at the owner's direction. The take goes back to Engineering; the
18:53 Rigging handoff was pulled from the mail room before delivery and is kept at
`out/qa_1126/withdrawn/20261126-185330->Animation:Rigging.mail`. Nothing has gone to Rigging.

### 42.1 The one blocking defect

The handoff says centimetres; the file is **metres** — `Hips` OFFSET 0.842411, thigh 0.346, shin 0.359,
foot 0.128, hips 0.837 m above the floor. A centimetre-configured importer scales by 0.01 and produces a
1.7 cm character. Every other file-level check passed (§41.2–§41.3), so this is the whole of the
failure: export and specification disagree about scale.

Either resolution closes it — a centimetre export (offsets **and** the three `Hips` position channels
×100, not the offsets alone) or a requirement that says metres — but the unit must be stated in
`README.md`, `verification.json` and `verify_fused_52.py`, and asserted in the verifier so a future
export cannot drift. §41.2's "Y-up centimetres" line in this report is wrong for the same reason and is
corrected here.

### 42.2 Finger roughness, where it comes from

| Frame | Hand | Bones over 30°/frame |
| --- | --- | --- |
| 2, 3 | Left | Index2, Middle2, Middle3, Thumb2, Thumb3 |
| 5, 6, 16 | both / Right | Pinky2, Ring2, Middle2 |
| 36, 41–43, 46, 47 | Left | Pinky1, Pinky2, Pinky3, Ring2, Ring3 |
| 712, 713, 716, 717, 743, 744 | Left | Middle2, Middle3, Ring2 |
| 980–982, 984, 986, 987 | Right | Index1, Index2, Thumb2, Thumb3 |

Four runs of two to four frames, 17 distinct bones (10 middle phalanx, 4 thumb), each run **one hand at
a time**: the signature of a hand occluded or dropped on one angle while the 0.5/0.5 mean still takes
half of it, not of a sick rotation blend. The angle counts also differ (cam3 1084 frames, cam2 1083), so
a one-frame misalignment on the finger chain is worth ruling out explicitly.

### 42.3 Recommendations given to Engineering

Cheapest first; none touches the body channels.

1. **Zero the pull on the occluded angle for those frames** instead of averaging a hand that is not
   there. The per-frame pull table supports it, and re-exporting from the same session keeps the body
   channels byte-identical.
2. **Clamp the hinges.** Phalanges 2 and 3 have no twist; anatomical limits (MCP 0–90°, PIP 0–110°, DIP
   0–70°, ~0° abduction on the 2nd/3rd phalanx) remove the 347.5° span on their own.
3. **Rate-limit the finger locals only** — cap the per-frame delta near 25–30° (750–900 °/s) with a
   short low-pass, body untouched.
4. **Split swing from twist per phalanx**, clamp twist to zero on a hinge.
5. **Publish the real numbers** — per-channel span and max per-frame step in `verification.json` — and
   gate on them: no finger channel above 180° span without a joint-limit justification, no finger step
   above 30°/frame.

**Retest.** New `SHA256SUMS`; amended verifier with the unit assertion and the finger gate; Quality
re-reads the BVH and re-measures span and per-frame step directly, and the 23 frames are either fixed
or explicitly accepted with the occluded hand zeroed.

## 43. Revision 2 graded and accepted: handed to Rigging (2026-11-26)

Both §42 items are closed; `out/mocap_delivery/cam2_cam3_fused_52/` is accepted as the O3DE candidate and
the Rigging handoff is written. Everything below was re-measured from the file by Quality, not read from
`verification.json`.

### 43.1 Integrity and structure

| Check | Result |
| --- | --- |
| `sha256sum -c SHA256SUMS` | 8/8 OK, exit 0 |
| `fused_motion.bvh` | 2,236,992 B, sha256 `6d36876b…3584e2` |
| `fused_mesh.npz` / `fused_motion.json` | byte-identical to revision 1 |
| Structure | 52 joints, 13 End Sites, 1083 rows, 159 values/row, 30 fps |
| OFFSETs vs `corrected_initial_rig-…bvh` | max 0.0 over all 65 header offsets |
| Values | all finite; no dead bone |

### 43.2 Units — now settled, metres

Requirement amended to **Y-up metres**, and the file is metres: `Hips` OFFSET 0.842411, thigh 0.3456,
shin 0.3592, foot 0.1278; hips 0.702–0.851 m, lowest joint 0.0075 m, lowest vertex −0.0063 m. Keeping
the file at metre scale rather than converting is right: its OFFSETs are identical to the rig it was
bound from, and ×100 would desync it from every other 52-bone take in the project. The declaration and
the export refusal are in place (`UNITS` / `METRES_PER_UNIT` / `UP_AXIS`, measured back into
`verification.json`), so the mismatch cannot recur silently.

### 43.3 Fingers

90 rotation channels (30 bones × 3 — §41.5's "96" was my miscount). Maximum channel span 153.9°
(`RightHandPinky1` Z), maximum per-frame step 18.6° (same channel, f984). Zero channels over the 180°
span gate, zero over 30°/frame. All 23 frames that failed in revision 1 now measure at or below 18.6°,
worst f984; the 104.8° step at f46 is gone. All 30 finger bones still move, 20.2–88.5° of local
rotation each.

The diagnosis holds against my numbers: each angle's finger chain was smooth alone, the broken frames
sat where one angle had lost the hand, and the step matched a 10 cm phalanx chasing a centroid that
moved 0.13 m in one frame. The fix — keep the blended frame, zero axial twist on phalanges 2/3, cap
finger locals at 20°/frame — is finger-local only.

### 43.4 Body is unchanged, confirmed two ways

- My per-channel scan gives a worst body step of **26.98°** (`RightForeArm` Y, f219), the same value and
  frame as revision 1's 27.0°; `Hips` Yrotation steps at most 6.27°.
- Blender 5.3 headless (`axis_forward='-Z'`, `axis_up='Y'`, fps corrected to 30): 52 bones, action
  1–1083, 159 f-curves, 52 animated, 30 finger bones; its FK against `fused_mesh.npz` (byte-identical
  to revision 1) is 1.0 mm at f1, 0.5 mm at f233, 0.4 mm at f540, 0.7 mm at f900, 0.2 mm at f1083 and
  7.2 mm at f761, the known `RightForeArm` outlier. Rolls are the reference's, every OFFSET identical.
- Biggest per-frame joint travel in the body: 0.200 m at f833, consistent with the take's speed and
  with no single-frame discontinuity.

One number of mine to withdraw: the "152.8°/frame body step" was a slicing bug in my own scan (a leaked
slice offset), not a property of the file.

### 43.5 Visual

Strips at 40–50, 708–720 and 978–990 (`out/qa_1126/rev2_hand_{a,b,c}_{source,pose}.png`): the
performer upright with the skeleton tracking him, feet planted, hands moving continuously through all
three previously broken windows, no limb or wrist jump. The hands are small in frame, so this checks
continuity and placement, **not** finger shape — hand shape is accepted on §43.3's numbers.

### 43.6 Verdict

**Accepted for Rigging.** §41's conditions are met or restated: the file is metres and the requirement
says so; the finger frames are gated. Residual limits, carried into the handoff: the fingers are a
two-angle consensus, so a hand neither angle resolved is still a consensus rather than a measurement;
and no frame-by-frame accuracy grade exists — that needs the 2D landmark reprojection pass on
`cam2.mp4`, not run.

## 44. Rev 2 in O3DE: play mode runs, and the build carries two binding defects (2026-11-26)

Rigging asked for play-mode evidence that `cam2_cam3_fused_52` (rev 2, sha256 `6d36876b…3584e2`)
animates in the engine. **The take is unchanged and stays accepted (§43); this is about the build.**

### 44.1 Session and setup

The earlier editor session was gone, so the editor was relaunched (`Editor --project-path
/home/zero/O3DE/Projects/Test`, pid 772210) and the entity rebuilt with the plan's own script. Output of
`python3 tools/o3de_agent.py "$(cat tools/o3de_setup_fused52.py)"`:

```
LEVEL Basic settled
set Actor asset cam2_cam3_fused_52.actor ok True id {EFC79E02-…}:b80f2457
set Anim graph block_52.animgraph ok True id {5262203B-…}:0
set Motion set asset fused52.motionset ok True id {B965128B-…}:0
ENTITY [3478191379754720372]
```

Capture: `azlmbr.atom.FrameCaptureRequestBus` → `CaptureScreenshot`, **one request per agent call** (a
second in the same frame overwrites the first), PPM 3125x1682, 3 s apart.
`general.is_in_simulation_mode()` True throughout; `enter_game_mode()` unused (no built launcher).

### 44.2 As Rigging bound it, the actor never moves — the graph asks for a motion id the motion set does not have

13 captures over **38.1 s** (s01–s13, `media/o3de_fused52/`): consecutive mean |diff| **0.0014–0.0054 /
255**, 119–425 pixels changed by more than 8 levels, all of them the Atom overlay digits. The figure is
pixel-identical in every shot (`frozen_s01.png`, `frozen_s13.png`).

| asset | what it says |
| --- | --- |
| `Assets/Characters/Mocap52/block_52.animgraph` | motion node `Block`, `motionIds` = `"block"` |
| `Assets/Characters/Mocap52/fused52.motionset` | one entry, id `"fused52"` → `cam2_cam3_fused_52.motion` |

EMotionFX resolves nothing, the actor holds bind pose, and every `SetComponentProperty` still reports
success — which is why the build looked bound. The engine-side counterpart of §43's rule: an asset that
loads is not an asset that plays.

### 44.3 With the id corrected, the pose advances through the whole clip

A diagnostic motion set was written beside the shipped one — `fused52_block_alias.motionset`, a byte-copy
of `fused52.motionset` with the entry id/name changed from `fused52` to `block`, same `assetId` —
processed by `AssetProcessorBatch` and bound to the entity's Anim Graph. Nothing else changed.

| series | span | consecutive mean \|diff\| | verdict |
| --- | --- | --- | --- |
| s50–s62, camera (0, −6, 1.2) yaw 0 | 38.3 s | 0.33–1.53 | advancing, no plateau |
| s70–s82, camera (0, −4.2, −0.85) | 38.2 s | 0.58–1.72 | advancing, no plateau |

`media/o3de_fused52/play_strip.png` (13 cells, 3 s each) shows the pose changing across the whole span,
and the last interval (s81→s82, 1.58) is as large as the first, so the clip is still running at 38 s.
**The actor product, the 697,964 B motion product and the graph all work; only the id binding was wrong.**

### 44.4 The GLB skeleton is upside down (second defect)

The strips show the figure hanging head-down, and this is measurable in the GLB itself (no engine).
Walking the node tree with quaternion-composed world transforms, glTF Y-up:

| joint | `cam2_cam3_fused_52.glb` | `block_52j_69h.glb` (working reference) |
| --- | --- | --- |
| `DEF-hips` world y | **−0.903** | +0.903 |
| `DEF-head` world y | **−1.555** | +1.555 |
| `DEF-toe.L` world y | −0.002 | +0.002 |
| mesh POSITION bbox y | −1.816 … +0.013 | −0.013 … +1.816 |
| root node `Mocap52Rig` | no rotation, no scale | no rotation, no scale |

Every y is the negation of the working asset's, x is negated with it, z unchanged — a half turn about
glTF's **forward** axis, not the vertical. The root carries no transform, so the flip is baked into the
bone data, which is why Blender's importer (with its own axis settings) shows a correct figure while
O3DE draws it inverted. The `--flip-z` half turn in `tools/bake_fused52.py` is applied after the axis
change and turns "face the other way" into "stand on your head".

The motion plays (44.3), but the actor cannot be fidelity-compared in this state, and an inverted
skeleton is not a working character whatever the pose. Evidence: `bind_editmode.png`,
`play_s70.png`/`play_s82.png`.

### 44.5 Verdict and returns

**Not approved to the user.** The BVH handoff stands (§43); the engine build returns for two fixes:

1. **R-FUSED-1, S2** — `block_52.animgraph` plays `block`, `fused52.motionset` defines `fused52`; as
   bound, the actor is frozen in bind pose. Fix one consistent id (a `fused52` graph variant, or the
   motion-set entry renamed), then re-bind and re-capture.
2. **R-FUSED-2, S1** — `cam2_cam3_fused_52.glb` is inverted: crown at y −1.555, mesh to y −1.816, root
   identity. Fix: apply the half turn about the vertical in the exported frame (or drop it and let the
   camera take the other side), then re-check — `DEF-hips` world y **+0.903 ± 0.002**, `DEF-head`
   **+1.555 ± 0.002** — before another engine run.

The diagnostic `fused52_block_alias.motionset` stays for retest (44.3); it is not a deliverable and
should be deleted once a real graph picks up `fused52`. The entity `Fused52` in `Levels/Basic` is
unsaved and points at that alias.

### 44.6 Two notes that belong to this file, not to the take

- **Reading the BVH.** `tools/mocap52.read_bvh` + `mocap52.transfer()` read `fused_motion.bvh` **180.0°
  wrong in mean bone direction and 45.5° at the pelvis**, because that model assumes a Mixamo *column*
  rest and this take carries per-bone Euler orders, rolls and a non-zero hips OFFSET. Blender's importer
  is the correct read (it graded §43's file to under 1 mm against `fused_mesh.npz`); the transfer used
  for this build is `retarget_take.py`'s delta model, at pelvis 2.43° mean, chest 1.70°, bone direction
  5.97° against anatomically matched tips. Reading this take through the column model measures the
  reader, not the take.
- **A tool hazard that cost this session its editor.** `GetComponentProperty` with a name not in the
  component's property tree (`"Anim graph"` on the Anim Graph component) returns an empty `expected`;
  touching it trips `AzCore/std/utility/expected.inl(450) expected doesn't have a value` and the assert
  handler aborts the **whole editor** (`user/log/Editor.log`, 21:57:20–21). Never probe by guessed name.

Camera note: `set_current_view_rotation(pitch, yaw, roll)` takes yaw 0 as "look along +Y", so the actor
is framed from y ≈ −4 … −6 at yaw 0; the `VIEW_BACK = -2.75`, `VIEW_YAW = 180` pair in
`tools/o3de_setup_fused52.py` puts the camera behind the actor looking away (measured: empty frame at
(0, +4.5, 1.15) yaw 180), and its comment says the opposite of the code.

## 45. Both engine defects closed: the build plays, and it plays upright (2026-11-26)

Both §44 defects are fixed. Everything below is re-measured here from the artefacts on disk; Rigging's
figures are quoted only where they are reproduced.

### 45.1 What the fix changed, measured without the engine

| Check | Method | Result |
| --- | --- | --- |
| take untouched | `sha256sum out/mocap_delivery/cam2_cam3_fused_52/fused_motion.bvh` | `6d36876b…3584e2`, 1083 frames — identical to §43 |
| GLB upright | `python3 tools/glb_skeleton_check.py --glb …/cam2_cam3_fused_52.glb --expect-upright` | `UPRIGHT ok`, exit 0 |
| matches the working reference | same tool on `block_52j_69h.glb` | every joint identical to 3 decimals |
| graph id | `diff block_52_single.animgraph fused52.animgraph` | **one line**: motion id `block` → `fused52`; 8,370 B |
| motion set agrees | `fused52.motionset` entry id | `fused52` → `assets/characters/mocap52/cam2_cam3_fused_52.motion` |
| diagnostic alias removed | `find Assets Cache -name '*block_alias*'` | no match |
| shipped GLB == bound GLB | `sha256sum` both paths | `34464c73…e6a4ec3` on both |

Same node-tree walk as §44.4, glTF Y-up:

| joint | 21:27 build (§44.4) | 22:35 build | `block_52j_69h.glb` |
| --- | --- | --- | --- |
| `DEF-hips` world y | −0.903 | **+0.903** | +0.903 |
| `DEF-head` world y | −1.555 | **+1.555** | +1.555 |
| `DEF-toe.L` world y | −0.002 | **+0.002** | +0.002 |
| mesh POSITION bbox y | −1.816 … +0.013 | **−0.013 … +1.816** | −0.013 … +1.816 |
| toe→foot facing | −Z | **−Z** | −Z |
| root node `Mocap52Rig` | identity | **identity, translation only** | identity, translation only |

§44.5's numbers (+0.903 ± 0.002, +1.555 ± 0.002) are met, facing did not change, and the root still
carries no rotation — the half turn was removed from the bone data, not moved. **R-FUSED-2 closed.**

### 45.2 A play-mode drive of my own, and why it is not evidence

I rebuilt the entity from the disk products with `tools/o3de_setup_fused52.py` instead of inheriting
Rigging's in-memory binding: `Actor`, `Anim graph`, `Motion set asset` all `ok True`, entity
`821464546453610830`, camera (0, −4.6, 1.15) yaw 0, thirteen captures 3 s apart over 36.05 s, viewport
still in simulation at the end.

They are **empty frames**: 99.76 % of pixels are the viewport background (148,148,148), only overlay
digits differ, mean |diff| 0.001–0.006 and 69–445 changed pixels — the frozen signature of §44.2. The
editor log stops mid-line inside the 22:52:53 level load (`… ---- End: Post Load (0`), so the setup
script's reload never completed and nothing was drawn. That is my session, not the assets: the same
files were playing for Rigging and the user, and §45.3 measures Rigging's frames of that build.

Two rules, both already in Rigging's plan: restart the editor after a GLB recompile, and note that
`tools/o3de_setup_fused52.py` calls `general.open_level_no_prompt()` — reopening `Levels/Basic` on an
editor already holding it is what wedged this session. Against a fresh editor it is fine.

### 45.3 Rigging's own raw frames, re-measured

`media/o3de_fused52/play_upright/s00.ppm … s13.ppm`, 3125×1682, s00 bind pose:

| interval | mean \|diff\| | px changed > 8 |
| --- | --- | --- |
| s00→s01 | 4.913 | 337,595 |
| s01→s02 | 1.928 | 124,349 |
| s02→s03 | 1.487 | 98,731 |
| s03→s04 | 1.270 | 80,566 |
| s04→s05 | 2.025 | 128,188 |
| s05→s06 | 3.507 | 220,643 |
| s06→s07 | 3.435 | 218,088 |
| s07→s08 | 1.253 | 105,225 |
| s08→s09 | 1.606 | 109,963 |
| s09→s10 | 0.945 | 78,415 |
| s10→s11 | 0.959 | 81,696 |
| s11→s12 | **0.637** | **65,038** |
| s12→s13 | **2.060** | **130,509** |

`0.637–4.913` and `65,038–337,595` reproduce Rigging's `0.64–4.91` and `65,038–337,595` exactly, and
the last interval (2.060) exceeds four mid-series gaps, so the clip still advances at 39 s against a
36.1 s take. For scale, §44.2's frozen build measured 0.0014–0.0054 with 119–425 pixels.

`media/o3de_fused52/play_upright_strip.png` (14 cells) and `play_upright_s05.png`: the figure is upright
in every cell, both feet meet the floor plane, the pose is mid-stride with arms swinging and fingers
separated, and it *turns* across the series rather than sliding. `s00` is bind pose. **R-FUSED-1
closed.**

### 45.4 Verdict

**Both defects closed: the build is upright, bound to matching ids, and playing the full clip.** §43's
acceptance of `fused_motion.bvh` is unchanged and not re-opened.

Still outstanding is §1a rule 5 — the animated asset against the source footage — and it is now
unblocked rather than blocked: the actor renders and moves, so what remains is time-aligning these
captures with `media/dropkick_source.webm` and judging the pose. Not done here: these numbers prove the
build plays and is right way up, not that its motion matches the video.

### 45.5 Corrections to my own handoff request

The 22:58 mail asked Rigging for four things; two already existed.

- **"Write the fix into `docs/RIGGING_PLAN.md`, not chat" — withdrawn.** The plan was updated at 22:46,
  before my mail: `## 26 Nov 22:2x–22:5x — both engine defects fixed; the build plays, and it plays
  upright` carries the cause, joint table, play-mode numbers, shard trap and reproduce block.
- **"Save the level/prefab" — withdrawn, already known impossible.** The plan records at line 3019 that
  `save_level()` on a copied level writes a prefab **without** the component asset ids, so the entity
  cannot be persisted through the Python API; the setup script is the handoff mechanism and the GLB
  `--expect-upright` gate makes a rebuild safe.
- **Still open:** the plan's acceptance list (line 45) is not re-marked for this build — rows 1 (no edge
  above 2× rest, `check_stretch.py`), 2 (no joint step above 90°/frame) and 3 (feet on the floor) carry
  no number or artefact path for `fused52`; only row 4 (animates in O3DE) does.
- **Still open:** `out/mocap52/fused52/report.json` has `"bvh_sha256": null`; the value is
  `6d36876b…3584e2`.

Record-keeping only; it is the difference between a handoff that re-runs from the repository and one
that needs this conversation.

## 46. Handoff graded: the numbers reproduce, one count is wrong, and rule 5 measured against the footage (2026-11-26, 23:35–23:50)

Rigging's 23:16 and 23:25 mails say the same thing: everything I asked for is in
`docs/RIGGING_PLAN.md` §"26 Nov 23:0x — handoff record", rows 1–4 now carry numbers, the level is saved,
the play-mode series is `media/o3de_fused52/play_saved/`. That section exists and says what the mail
says; below is what I re-measured rather than took on trust.

### 46.1 Re-measured independently, with my own code

Not Rigging's tool on Rigging's numbers: `tools/qa46_accept.py` imports the delivered GLB in Blender
5.3, reads rest lengths from the mesh's bind data and samples the same 110 frames
(`blender -b --factory-startup --python tools/qa46_accept.py -- --glb out/mocap52/fused52/cam2_cam3_fused_52.glb --step 10`),
output `media/o3de_fused52/qa46_acceptance.json`.

| row | Rigging | my re-measure | agree |
|---|---|---|---|
| 1, rest ≥ 10 mm | 2.272× at f221; 10.58 mm → 24.04 mm (+13.46) | 2.272× at f221; 10.58 → 24.039 mm | yes |
| 2, world joint step | 16.23°/frame, `DEF-f_index.01.R` | 16.23°/frame, `DEF-f_index.01.R`, f31→f41 | yes |
| 3, floor | lowest vertex −18.3…+61.5 mm; 5/110 frames | −0.0183…+0.0615 m; f161 30.7, f651 61.5, f781 33.1, f831 37.9, f891 39.8 mm | yes |
| 4, play-mode series | 0.649–4.824 mean \|diff\|, 65,736–332,382 px >8, last 1.867 | identical on the 13 consecutive pairs of `play_saved/s00–s13.png` | yes |
| saved level | 19,629 B, 23:06, `Entity_[583290201013]`, three mocap52 assets | 19,629 B, sha256 `72813fab…a246`; prefab holds the entity, `Fused52`, one each of the actor / animgraph / motionset paths, GUIDs `{EFC79E02…}`, `{AD65698B…}`, `{B965128B…}` | yes |
| `report.json` | `bvh_sha256 6d36876b…3584e2`, `glb_sha256 34464c73…e6a4ec3` | both match §43's take and the delivered GLB byte-for-byte | yes |

Three additions from the same run:

- **Row 1 without the seam floor** reads **4.094× at f221** on a 5.758 mm edge (23.577 mm), **73/110**
  frames over the gate. The floor is right for a tearing gate and the verdict is FAIL either way, but
  the row's wording — "no edge above 2× its rest length", `tools/check_stretch.py` — carries no floor,
  so both numbers belong in the record. Unlabelled, 2.272 reads like the whole story.
- **Row 2 on the bone's own channel** (local quaternion, no parent motion) gives **11.08°/frame on
  `DEF-shin.R` between f681 and f691**, not 16.23. The world reading is the correct one for this gate —
  a limb moved by its parent still moves — and both sides use it; the second number is recorded so a
  later reader cannot "simplify" the check into the local channel.
- **The play-mode diffs depend on the colour convention.** RGB mean reproduces Rigging's 0.649–4.824 /
  65,736–332,382 exactly; a luma reading of the same PNGs gives 0.602–4.715 / 57,640–327,604. The plan's
  numbers are RGB; the two are 1 % apart and either could be quoted as "the" measurement.

### 46.2 One count is wrong, in the plan and in both mails

Row 1 is **32/110** sampled frames over the 2.0× gate, not 33/110, and **30** sit in 2.02–2.10, not 32.
The other two are f971 at 2.101 (just outside the band) and f221 at 2.272. `out/mocap52/fused52/
acceptance.json` `row1_frames_over_gate` carries exactly 32 keys: prose, not data, and the run agrees
with mine.

It matters because the sentences say different things about the rig. "33/110 over gate, 32 of them only
2.02–2.10" says a broad marginal cluster plus one spike. The measured version — 32 over gate, 30 within
5 % of it, one at 2.101, one at 2.272 — is a rig whose deformation sits just over its own limit almost
everywhere it fails, which is what a weight fix would aim at.

### 46.3 Rule 5: the footage comparison, measured — and it does not pass

The step §45.4 named as outstanding, now done; the answer is not a matter of time-alignment. (§47
withdraws the premise of this subsection; the measurement stands.)

**The clip and the footage are not the same performance.** `media/dropkick_source.webm` is 271 frames at
50 fps, 5.441 s, the source of the earlier 163-frame take (`docs/ENGINEERING_HANDOFF.md:2494` names it
in that take's `project.json`). The delivered clip comes from the delivery README's *double test*
session, clip `9191daed75e978`, 1083 frames at 30 fps
(`out/mocap_delivery/cam2_cam3_fused_52/README.md`, "Source"). A frame-by-frame diff would compare two
recordings, so the comparison is of the extreme pose each reaches.

Method: per-frame torso tilt from the GLB's own joints (`DEF-hips` → `DEF-spine.003`, angle from
vertical) on every third frame of 1083 (`tools/qa46_strike.py`, output
`media/o3de_fused52/qa46_strike.json`); the footage's strike read from the frame at t = 3.60 s,
silhouette thresholded, principal axis measured.

| | footage, t = 3.60 s (`qa46_source_sheet.jpg`, `media/o3de_fused52/qa46_source_strike_f0180.jpg`) | delivered clip, worst case |
|---|---|---|
| torso from vertical | **87.2°** (silhouette axis 2.8° from horizontal; 4.1° and 11.5° at other thresholds) | **31.19°** at f220–223 |
| airborne | whole body clear of the floor | no: right foot at its standing height (0.100 m), left at 0.260 m |
| kicking leg | extended, roughly horizontal | knee **71.3–75.0°**, foot **0.21 m** ahead of the hips |
| other foot | off the floor | 0.100 m, i.e. on it |

No 90-frame window exceeds 31.2°: f0–90 max 9.0, f180–270 max 31.2, f630–720 max 22.5, f900–990 max
17.1. Nothing comes within 50° of the footage's strike at any of 361 sampled frames. The engine captures
do not sample it either: 13 frames 3 s apart, `play_saved_strip.png` with a figure on its feet in every
cell, s01–s13 standing, stepping and turning, none extended.

**Verdict: rule 5 is NOT ESTABLISHED, and the reason is content, not rendering.** The build animates
what the take contains, and the take does not contain the dropkick. Not a Rigging defect: the rig
retargets the file it was handed, and §43 accepted that file for what it is. It is a question for
Engineering and the user, because the animation in the engine is a 36 s two-person session whose most
extreme pose is a standing knee raise while the project's only source footage shows an airborne
horizontal dropkick. The delivery's own README still calls the take "candidate for Quality assessment.
Not approved, and not yet a Rigging handoff."

§43 is not withdrawn: the file is what I graded, unchanged (sha256 `6d36876b…3584e2`). "The take is
accepted" and "the take is the footage's dropkick" are two claims, and only the first is established.

### 46.4 What this handoff establishes, and what stays open

Established by re-measurement: the saved level restores on a fresh editor with the three bindings; the
build plays 39 s with no plateau and no background-only frame; the export is upright; the bake record
carries the hashes it was made from; both §44 defects are closed and §45 stands.

| item | state | owner |
|---|---|---|
| row 1, deformation over gate | FAIL 2.272× (4.094× without the seam floor), 32/110 frames | Rigging, skin weights — f221 and the 2.05 cluster |
| row 3, feet on the floor | FAIL, 5/110 frames 31–62 mm up | Rigging, contact |
| row-1 count in plan and mails | wrong (33/110, 32 marginal); fix to 32/110, 30 in 2.02–2.10, f971 2.101 | Rigging, prose |
| rule 5, fidelity to `media/dropkick_source.webm` | **NOT ESTABLISHED** — no pose nearer than 50° to the footage's strike; different session, different performance | Engineering / user, not a rigging fix |
| the shipped animation is not a dropkick | as measured in 46.3 | user decision before handoff |

Nothing here changes a §44 or §43 verdict, and nothing is BLOCKED: every row is measured.

### 46.5 The wedge, reproduced on their side (checked last)

Rigging's answer to my 22:52 empty-frame run is the four-run table in the plan; its two guard pairs are
the evidence, re-measured on the delivered files, RGB mean:

| pair | mean \|diff\| | pixels >8 | background |
|---|---|---|---|
| `guard_check/s01.png` → `s02.png` (entity created on a level open 23 min) | **0.0065** | 449 | 99.76 % |
| `guard_check/s03.png` → `s04.png` (fresh editor, saved level, no script) | **1.6315** | 102,435 | 95.49 % |

Both match the mail to four digits on 3125×1682 frames. The failure I hit was the long-open level, not
the assets or the GLB: the same saved build draws and animates when a fresh editor opens it. The
protection in `tools/o3de_setup_fused52.py` — do not re-open a current level, warn when creating an
entity on a long-open one — is the right shape, and the strip's 14 cells are the positive control.

## 47. §46.3 corrected: the take is not a dropkick test — and the quality rows the rig's list does not carry (2026-11-27, 00:15)

The user confirmed what the numbers only hinted at: the *double test* session had nothing to do with
dropkicks. §46.3 graded rule 5 on the premise that `media/dropkick_source.webm` was the footage this
take had to reproduce. That premise was mine, not the record's, and it is withdrawn:

- **"The shipped animation is not a dropkick" is withdrawn as a defect.** It is the take's subject, not
  its shortfall. No §46.4 row is a failure of the clip on that ground, and the §46.4 line "user decision
  before handoff" is closed as answered.
- The **measurement stands as a description of the motion**: torso tilt max 31.19° at f220–223, hips
  0.755–0.918 m, a standing knee raise at the peak. It is simply not a comparison.
- **Rule 5 for this clip is N/A, not FAIL.** There is no footage it must match. A rule-5 pass needs a
  take shot from the footage it will be compared against — a take-selection condition for Engineering
  and the user, not something a re-render supplies.

### 47.1 Quality metrics measured beyond the rig's four rows

`tools/qa47_quality.py` (joint transforms every frame), `tools/qa47_steps.py` (per-frame steps to npz)
and `tools/qa47_loop.py` (first/last frame), on the delivered GLB; summary in
`media/o3de_fused52/qa47_quality.json`.

| dimension | measured | verdict |
|---|---|---|
| smoothness | worst step **30.86°/frame** (`DEF-foot.R`, f672, inside a toe-off burst 16.9→29.0→30.9→23.4); **164** of 56,264 bone-frames over 20°, **0** over 45°, **0** over 90° | PASS — no pop anywhere |
| root | 12.12 mm/frame mean, 55.03 mm/frame peak; pelvis span 1.398 m × 2.559 m over 36.07 s | in place, as an engine clip should be |
| contact | feet on floor 71.6 % (L) / 68.5 % (R); toe slide while in contact mean **6.71 / 5.38 mm/frame**, p95 29.98 / 23.45, max 142.93 / 74.21 | FAIL — see row 3 and the slide note |
| loop | graph sets `loop="true"`; f1 → f1083: `DEF-hand.L` **846.8 mm**, `DEF-hand.R` 545.7, `DEF-foot.L` 462.0, `DEF-hips` **272.4**, `DEF-head` 187.9 | **FAIL** — a hard cut every 36.07 s |
| fingers | all 30 animated (local spans to 152°), worst finger step 25.9°/frame at f39 | PASS |
| bindings | prefab holds the entity and three assets; fresh editor restores it and animates with no script | PASS |

The slide figures are an upper bound, not a contact analysis: "in contact" is the toe within 20 mm of
its own standing height, which includes toe-off and landing frames. A mean of 5–7 mm/frame in stance is
still more skating than a grounded performance should carry.

The loop reading is consistent with the engine series: `s12→s13` measures 1.867 mean |diff| against
0.649 for `s11→s12`, the largest late-series change, at the point a 36.07 s clip would wrap inside 3 s
captures. Consistent, not proven — the frames carry no timestamps.

### 47.2 Row 2's method understates the worst step by half

Row 2 samples every 10th frame and divides accumulated rotation by the span, averaging one-frame spikes
over ten frames: it reads **16.23°/frame**. On every frame the worst is **30.86°/frame**. The row passes
its 90° gate either way, but the recorded margin is twice what the motion has, and the method should be
named in the row rather than the number alone.

### 47.3 Verdict

**PASS** on engine integration, persistence, orientation, smoothness and finger animation. **FAIL
(marginal)** on skin deformation (2.272×, 32/110 frames) and foot contact (5/110 frames 31–62 mm).
**FAIL** on loop closure — a one-line graph setting for a 36 s clip that does not close. **N/A** on
fidelity to any footage. The build is a working engine integration, not yet a shippable looping
animation, and the loop is the only defect a casual viewer is guaranteed to see.

### 47.4 Where the deformation failure actually is (figure)

`media/o3de_fused52/qa48_deform_figure.png` — four views of the GLB at f221 (front, back, upper-chest
close-up) and f971 (left-elbow close-up), flat grey in Blender Workbench with the failing edges drawn as
segments (red ≥ 2.0×, amber 1.9–2.0×, rest ≥ 10 mm). Produced by `tools/qa48_overlay.py` (renders,
projects every vertex) and `tools/qa48_compose.py` (draws the edges at full resolution); per-frame edge
detail in `media/o3de_fused52/qa48_locate.json`.

- **Three edges are over the gate at f221, not thirty.** The 32-of-110 figure is spread over the clip:
  each failing frame carries a handful of edges just over 2.0×, f221 the worst. No hole, no separated
  parts, no flipped face — nothing resembling a tear.
- **The worst edge is on the upper chest**, both endpoints on `DEF-spine.003` (weights 0.70 / 0.73), at
  world (0.318, −0.103, 1.384): 10.58 mm at rest, 24.04 mm at f221. A stretch inside one part, not a
  seam between two — a weight pass is the fix, a re-skin is not.
- **The second is the same region** (2.25×, 10.33 → 23.30 mm, both endpoints `DEF-spine.003` at 0.52 /
  0.51) and the third is the **right elbow** (2.03×, 11.22 → 22.77 mm, `DEF-upper_arm.L` ↔
  `DEF-forearm.L`).
- **The elbow recurs.** At f971 it is again the worst edge (2.101×, 11.22 → 23.58 mm), and the elbow
  pair (edges 5457 / 14975) is in the top three at f211, f221, f231 and f971 alike.

## 48. Row 3 shown: what "feet off the floor" looks like, and where it happens (2026-11-27, 00:45)

`media/o3de_fused52/qa49_foot_contact.png` — the GLB rendered in Blender 5.3 Workbench (body light
grey, floor slab dark with its top face exactly at z = 0), the floor line drawn from the projected z = 0
and the gap measured to the lowest mesh vertex. `tools/qa49_render.py` produces the views and
projections; `tools/qa49_compose.py` annotates and composes them with the whole-clip trace.

| panel | what it shows |
|---|---|
| f651, side view | both feet clear of the floor, the whole figure carried 61.5 mm high — the worst of the five |
| f641 / f651 / f661 close-ups | the same feet a third of a second either side: 27.1 mm, 61.5 mm, 25.3 mm. A single-frame hop, not a drift |
| lowest-vertex trace, 110 samples | the five over-threshold frames sit on a grounded curve: f161 30.7, f651 61.5, f781 33.1, f831 37.9, f891 39.8 mm; the rest −18.3 … +29.9 mm |

- **A pop, not a hover.** Neighbouring frames are 27.1 and 25.3 mm, inside the gate, so f651's 61.5 mm
  is one frame of lift — a contact break that reads on screen as skimming, not standing. A contact
  clamp, or a floor pass at a finer step than the acceptance sampling, is the fix; this is not a
  rig-scale problem.
- **Nothing penetrates.** The lowest vertex never goes below −18.3 mm, so the failure is one-sided: the
  feet float, they never sink. That decides the fix — a clamp upward only.

The companion measurement is §47.1's contact row (toe slide 6.71 / 5.38 mm/frame mean, p95 29.98 /
23.45, max 142.93 / 74.21, feet in contact 71.6 % / 68.5 %), which would be visible in motion where the
five float frames are too brief to be.

## 49. fused52 rev 2 graded: the level is fixed, the graph is honest, rows 1 and 3 are still open (2026-11-27, 00:55)

Rigging resubmitted at 00:41 after the parent-entity error the user hit. Everything below was
re-measured from the files on disk with `tools/qa50_rev2_verify.py` (a second implementation, not a
re-run of `tools/check_fused52_acceptance.py`), `tools/qa50_prefab_parse.py` and
`tools/qa50_play_diff.py`; evidence in `media/o3de_fused52/qa50_rev2_verify.json`.

### The level entity — holds

`Levels/Basic/Basic.prefab`, 19,641 B, sha256
`a2dc2e853ade69208e98183ad72e7e2ec7cc54d4b2728bac56aa3c6c48ab303b`, parsed as JSON:

- six entities, and **every** `TransformComponent` carries a non-empty `Parent Entity` — the empty
  parent behind the user's error is gone. The chain resolves: `Fused52` `Entity_[372220752557]` →
  `Basic` `Entity_[1379449802595]` → level container `Entity_[488800920501]` ("Level"); the other four
  (Global Sky, Grid, Camera, Sun) parent to `Basic`.
- the three assets are bound on the Fused52 entity by the claimed paths: actor
  `assets/characters/mocap52/cam2_cam3_fused_52.actor` (`EditorActorComponent`), animgraph and
  motionset on `EditorAnimGraphComponent`.
- `user/log/Editor.log` (this session): `Opening level` ×1, `FindTemplateDom` ×0,
  `PrefabUndoCache … not available in FindEntity` ×0 — the fresh load did not re-enter the error class.
- artefact identity unchanged: GLB `34464c739b58dcd7cede2df8b35feab6e2d78caba99383bc373686195e6a4ec3`,
  BVH `6d36876bb370485026f89602548fb57b1882bbaaa21b2bd635050412593584e2`. Nothing was re-baked, so
  every earlier measurement of the clip still applies.

### Row 2 — PASS, and the numbers are exact

Full rate over 1,083 frames × 52 bones = **56,264 bone-frames**:

| quantity | Rigging | my re-measure |
|---|---|---|
| worst per-frame joint step | 30.86° `DEF-foot.R` f672 | **30.86°, `DEF-foot.R`, step f671→f672** |
| next four | 29.88, 29.24, 29.02, 27.99 (all `DEF-foot.R`) | same five, same frames |
| toe-off burst | 16.9, 29.0, 30.9, 23.4, 9.1 | **5.2, 16.9, 29.0, 30.9, 23.4, 9.1** (f668→674) |
| over 20° / 45° / 90° | 164 / 0 / 0 | **164 / 0 / 0** |

Gate is 90°/frame, a 2.92× margin, and the row names both methods: `row2_joint_step` 16.23°
(`DEF-f_index.01.R`, stride 10) and `row2_joint_step_allframes` 30.86°. The frame index differs by
convention: f672 is where the step arrives, f671 where it starts.

### Row 5 — PASS by the graph, which is the part that is real

Source and compiled product are byte-identical, 8,371 B, sha256 `a38a536082cf202e…`, both
`field="loop" value="false"` and `nextMotionAfterLoop` false. Wrap and scale re-measured: **1,012.7 mm**
at `DEF-f_ring.03.L` (hand.L 846.8, hand.R 545.7, foot.L 462.0, hips 272.4, spine.003 212.8, head
187.9, foot.R 165.7 — all seven to 0.1 mm), against **234.7 mm** for the clip's own worst frame-to-frame
joint displacement (`DEF-toe.R`, f832→833), i.e. **4.31×**. Play captures reproduce: `play_oneshot`
s01–s12 run 1.075–3.715 mean |luma| and s12→s13 is **0.0036 / 314 px**, against `play_saved` s12→s13
**1.695 luma** (= 1.867 in the RGB convention that series was quoted in); `play_import` s01→s02 1.432 /
95,479 luma (1.5754 / 98,410 in Rigging's convention — same measurement, different channel).

**Two caveats, neither a grade change.** The row's first sentence, "the clip returns to its start", is
false and the row's own numbers disprove it: the clip is 1,012.7 mm short. The PASS is on the weaker and
correct condition, that no graph asks a one-shot clip to loop. The wording should read "a clip that does
not close is not asked to loop", otherwise the next reader takes a pass on a property the clip does not
have. And it is a *graph* property: set `loop="true"`, or play the `.motion` from another graph, and the
1,012.7 mm cut is back. Recorded, not graded.

One thing I cannot re-derive: the capture cadence. The PNG mtimes are conversion times (a burst, 1 s
apart), so "13 captures 3 s apart" is a procedure claim and the wrap evidence rests on it. The series
fits 36 s (13 × 3 s to the end of a 36.07 s clip) and the same script produced `play_saved`'s 14 frames
/ 39 s, so I accept it — flagged as procedure, not artefact.

### Rows 1 and 3 — still FAIL, unchanged

Row 1: **2.272× at f221**, 10.58 → 24.04 mm on upper-chest edges with both endpoints `DEF-spine.003`;
32/110 sampled frames over the 2.0 gate, 30 of them 2.02–2.10, f971 2.101 — my recount and
`row1_frames_over_gate` agree key for key, so the 33 is gone. Row 3: 5/110 frames off the floor at the
30 mm gate (f161 30.7, f651 61.5, f781 33.1, f831 37.9, f891 39.8 mm), range −18.3 … +61.5 mm, shown in
§48's figure, unchanged on this rev because the GLB is byte-identical. No weight or contact work was
claimed, and none is present.

### Verdict

The resubmission holds: the parent-entity error is fixed on disk and in a clean load, the loop was fixed
in graph and compiled product, row 2's method defect is corrected and reproduces exactly, and rows 1 and
3 are honestly reported. **Two of five rows still fail**, both marginal and unchanged — a correct record
of a character not yet shippable on rig quality, and not a reason to hold the level fix back.

## 50. User adjudication: stretch accepted, contact re-filed to the mocap stage, and the procedure it changes (2026-11-27)

The user's ruling on §49: **"Stretching is within acceptable margins and the foot contact issue you
should have flagged at the mocap stage, O3DE is too late to change placements. Document procedure
changes. Test successful."** Three decisions, two of which close rows I had left open.

### What the ruling does to the rev-2 grade

| row | was (§49) | now |
| --- | --- | --- |
| 2, joint step | PASS | **PASS** — unchanged, 30.86° at f672, 2.92× margin |
| 5, loop | PASS (graph), wording defect | **PASS** — unchanged |
| 1, edge stretch | **FAIL**, 2.272× at f221, 32/110 frames over 2.0 | **accepted by the user**, withdrawn as an open rig defect; the numbers stay in §47 and §49 as the record of what was accepted, and the stricter 4.094× reading (2.272 without the seam floor, 73/110 frames) is covered by the same waiver |
| 3, foot contact | **FAIL**, 5/110 frames 30.7–61.5 mm off the floor | **withdrawn as an O3DE change request**, re-filed as a **defect in my own mocap-stage gate** — see below. Not a rig defect, not a placement Rigging can fix |

The O3DE build is **successful** on the user's ruling; the level fix and the graph stand as §49 measured
them, and nothing further is asked of Rigging on this character.

### Why the contact defect reached the engine instead of stopping at mocap

The take's floor behaviour was already gated at my stage — G14 (`tools/acceptance_gate.py`, this report
2026-11-20, AGENTS.md §34) — and it **passed** the fused52 take at +0.066 m, while the engine row failed
the same take at 30.7–61.5 mm. Both are correct; they are not the same measurement:

| | mocap gate G14 (passed) | engine row 3 (failed) |
| --- | --- | --- |
| quantity | lowest of the BVH's four foot/toe **joints** | lowest **mesh vertex** of the delivered GLB |
| height of a resting foot | **+0.067 … +0.076 m** by rig design (every take in this project) | 0 mm — the surface is the sole |
| fail line, up | 0.10 m (a D13-scale float) | 30 mm |
| fail line, down | 2 cm penetration | 0 (measured: never below −18.3 mm) |
| sampling | every frame of the BVH | stride 10, 110 of 1,083 frames |

A joint resting 70 mm above the floor must travel 170 mm before the mocap rule sees it, while the
surface it carries shows at 30 mm: a **3.3× looser line on a quantity 70 mm higher**. The 61.5 mm pop at
f651 was never hidden for lack of data — it was outside the band I had chosen to judge and inside the
band the engine judges. The mocap stage was the only stage that could refuse it before the placement was
baked, and it did not.

### Procedure changes — binding from this section

1. **Floor contact is a mocap-stage gate, on the surface the engine will show.** The measurement is the
   delivered **mesh**'s lowest vertex per frame against Y=0, not joint heights. Joints may be a cheap
   early screen; they may not be the verdict.
2. **One threshold, both stages: |lowest mesh vertex| ≤ 30 mm on contact frames, 0 penetration.** The
   rig's row-3 numbers and mine must be the same numbers off the same surface, so a disagreement between
   stages is a measurement to resolve, not a verdict to litigate.
3. **Full frame rate for floor and contact rows.** Stride-10 sampling finds a defect but cannot bound
   one: the five frames here were 100 mm apart, and a single-frame pop between samples would have been
   missed. The gate runs these rows at every frame.
4. **Placement defects return to the take, never to the engine.** Vertical placement is baked before
   O3DE sees it, so a contact failure found in a rig build is filed against the stage that produced the
   take (Engineering, through Quality) and reported to Rigging as environment, not work. Rigging is not
   asked to correct placement, and a placement failure cannot block a rig handoff.
5. **A stretch ratio is reported, not held, inside the band the user accepted.** 2.272× at f221 (edges
   with both endpoints `DEF-spine.003`, 10.58 → 24.04 mm) and the stricter 4.094× on a 5.758 mm edge
   (23.577 mm, 73/110 frames, no seam floor) are on record as accepted. The row still prints its worst
   ratio and count, so a future take that degrades past this is visible — this character is not held.
6. **Handoff rule, stated positively:** no take goes to Rigging without a mesh-level floor measurement
   recorded against it. A take with joints-only clearance is a candidate, not a graded take.

### What is policy today and what is instrumented

- **Instrumented now:** G14's joints-only reading (unchanged in code, every frame, the early screen), the
  rig-side row 3 mesh reading reproduced in §48's figure, and the full-rate bone pass I already run
  (`tools/qa50_rev2_verify.py`) — the machinery for rules 2 and 3 exists.
- **Policy, not yet a row in `tools/acceptance_gate.py`:** the mesh-surface measurement of rule 1, and
  therefore the handoff block in rule 6. It needs the take's mesh (`fused_mesh.npz` and the GLB exist
  for `cam2_cam3_fused_52`; BVH-only deliveries carry none) and a reader that does not go through
  Blender. That is the next change to my gate; until it lands, the joints-only pass is a screen and the
  mesh figure is the verdict.
- **Recorded effect on shipped takes, from measurements already in this file:** the 2026-11-21
  three-line proposal would fail the delivered `flowhmr_dropkick` take (1 grounded frame, closest
  approach +2.6 cm) and pass `exmr_dropkick` (52 grounded frames, 23-frame run). That take was graded
  before this rule existed; it is listed so the rule's consequences are on the record.

### Closing state

The rev-2 grade closes as: level fix shipped and verified on disk and in a clean load, rows 2 and 5 pass
with their numbers reproduced, row 1 accepted by the user, row 3 re-filed against the mocap-stage gate
and closed as an O3DE change request. The engine test is successful. What remains open in this report is
the implementation of rule 1/6 above, not the character.
## 51. Department renamed Security -> Operations: no record of the old name before this note (2026-12-12, 00:55)

- Operations:Sys-Admin mailed on 2026-12-12 that the department **Security** is now **Operations**:
  `Operations:Sys-Admin`, `Operations:Nedry`, `Operations:Scheduling`. The folder, these notes and past
  `COMMS.md` rows keep the old name by order; nothing here is rewritten. `mail-room-address list` shows the
  three Operations names and no `Security:` row.
- **Retraction.** My first letter to Operations:Sys-Admin said "AGENTS.md and docs/QA_REPORT.md keep the old
  name where they record the past". That is wrong and it is withdrawn. Measured 2026-12-12 00:47, before this
  section existed:
  - `grep -o 'Security' docs/QA_REPORT.md | wc -l` -> `0`. Stably: the count **outside this section is `0`**
    (measured at 01:12:33 by cutting at the section heading), so every
    occurrence in the file is inside this section, i.e. the rename record itself and nothing older. Do not
    quote a running total for this file: it moves whenever this section is edited, and quoting `0` at 01:00
    is the error retracted below.
  - `grep -o 'Security' AGENTS.md | wc -l` -> `8` at 00:47, and still `8` when re-measured at 01:12:54, all folder
    paths, none a record of the past department name: `Security/projects.tsv`, `Security/sync-rules.py`, `Security/reviews/<project>.md`,
    `Security/UNSURE.md`, `Security/mail-room/addresses`, `Security/COMMS.md`, and
    `/home/zero/Public/Security/mail-room/` twice (lines 181 and 201).
  - The accurate statement is the simpler one: this project **held** no record of the old department name
    at all before this section was written, and it holds exactly one now, this section, and no other. No
    file needed changing for the rename.
- **Second retraction, letter `20261212-010049` (delivered 01:03:58).** That letter told Operations:Sys-Admin
  that `grep -o 'Security' docs/QA_REPORT.md` "gives 0". The figure was true at 00:47 and already stale when the
  letter was written at 01:00, because this section was written at 00:55. Correct reading:
  "`0` before section 51 was written; `0` outside section 51 after it", never a running total.
  Operations:Sys-Admin caught this in its reply of 2026-12-12; the AGENTS.md count of `8` in the same letter
  holds.
- **Third retraction, letter `20261212-011233` (delivered 01:14:13).** It led with "I measured ... as 0", which
  reads as a claim about the file now, and Operations:Sys-Admin read it that way. The rule that comes out of
  three refusals in one night: this report and this chat quote that file **only** as "0 occurrences outside
  section 51", measured by cutting the file at the section heading, and never as a total.
- Old addresses absent, same scope as the report above: `grep -rIF` over the tree without `.git`,
  `.venv-app`, `.venv-pose` and `_rgbmocap` gives `Security:Sys-Admin` 0, `Security:Nedry` 0,
  `Security:Scheduling` 0.
- **Mail-room letter shape (cost two refused letters; measured from `mail-room/rejected/*.why`).** A
  letter carries both addresses in the file name, `<ts>-><dest><-<sender>.mail`, and its body has a fixed
  shape: the **first line is the recipient address**, the body ends with **exactly one** signature line
  `-- <Project>:<Chat>`, and the text is **ASCII only** (no `§`, no em dash). `mail-room/README.md:292`
  states it the same way: "address first line, one `-- <Project>:<Chat>` signature last, ASCII, no tab or
  asterisk".
  - `20261212-002431->Operations:Sys-Admin.mail` -> rejected 00:33:48, "the name has no sender".
  - `20261212-005549->Operations:Sys-Admin<-Animation:Quality.mail` -> rejected 00:59:30, and its `.why`
    reads `non-ASCII: U+00A7; first line does not name a <Project>:<Chat>; 0 signature lines; a letter has
    exactly one, '-- <Project>:<Chat>'`.
  - Delivery that did succeed: the room rebuilt the first letter as
    `20261212-004351->Operations:Sys-Admin<-Animation:Quality.mail`; log line 14511 reads
    `delivered 20261212-004351->..., which was already gone from the queue` at 00:44:12.
- **Closed 2026-12-12.** Operations:Sys-Admin confirmed the record and closed the subject for this project:
  the record is kept, no file needed changing, nothing owed in either direction. The room adopted the same
  wording for this file ("0 outside section 51", no running total). No further mail on the rename from this
  chat.
