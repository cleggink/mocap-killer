# Engineering handoff — Linux port blockers and retest plan

Companion to `docs/QA_REPORT.md`. Each item states the fault, the reproduction, the fix and the check that re-confirms it. Fix the cause, not the symptom. Priority order is the order below; D-01/D-02 gate everything else.

Condensed 2026-12-12 by Engineering from 5,498 lines, 362,768 B; the original is archived at `archive-20261212/ENGINEERING_HANDOFF-2026-12-12.md` and `cmp` prints no difference. One entry per defect; repeated passes merged into the settling entry, each retracted claim named once, every measurement, command, reason and entry re-check kept; date order is the record. Pass sizes since (lines, bytes): 2026-12-13 2,222 / 260,291; 2026-12-14 1,954 / 260,170; 2026-12-15 1,950 / 260,072; 2026-12-16 1,948 / 259,940; 2026-12-17 1,948 / 259,749 (no pre-pass copy); 2026-12-18 1947 / 258304; 2026-12-19 1947 / 258335 (D41 not-done line folded to a pointer to D40). Pre-pass copies and sha256 for each pass are listed under Archive copies in `AGENTS.md`; this file's 263,525 B pre-pass text (sha256 `a043af6b…a46c71`) is not held, and `archive-20261213/ENGINEERING_HANDOFF-2026-12-13-partial.md` (263,247 B, sha256 `034f40e7…6ea08c`) is the text after its first 700 lines were cut.

### D-01 (S1) The port cannot launch on Linux

- Problem: `cd _rgbmocap && python3 app.py` -> `ModuleNotFoundError: No module named 'PySide6'`; `runtime/`, `models/`, `.setup/` absent; only `*.cmd` launchers that shell into `runtime\python.exe`.
- Direction: `install.sh` + `RGBMoCap.sh` mirroring `install.cmd`, a pinned Linux wheel set (PySide6, numpy, opencv, torch for the GPU), `app.py` as the console entry point. Do not reuse the Windows runtime folders.
- Re-verify: `bash install.sh && bash RGBMoCap.sh` opens "RGB MoCap | Motion Workspace"; `python3 tools/gui_probe.py` passes.

### D-02 (S1) No Linux path to model runtimes and weights
- Problem: `_rgbmocap/requirements*`, `tools/setup_*.py` and `installer/*-runtime-lock.json` pin Windows CUDA wheels and Windows Python builds; `models/` is absent; weights are gated and ≈45.7 GiB (≈75 GiB with all six models).
- Direction: decide the product position. Review/export-only: gate the AI actions with a clear message, keep open/playback/export working. Full port: publish a supported CUDA/torch matrix and a Linux model-manager path.
- Re-verify: open a project and play a saved take with no weights; reconstruction runs or fails with a specific, actionable message.

### D-03 (S2) Windows-only code paths in shipped modules
- Measured: `ctypes.windll` / `os.startfile` / `CREATE_NO_WINDOW` / `SW_HIDE` — 15 occurrences across `mocap/` and `tools/`; 44 of 192 `mocap/*.py` import PySide6 unconditionally; only 4 `sys.platform` guards.
- Direction: platform code behind small adapters, imported lazily.
- Re-verify: 0 unguarded Win32 calls on the Linux path; the GUI probe still passes.

### D-04 (S2) Hardware floor is undocumented and unsatisfiable here
- Problem: test GPU is a Quadro K1200 (compute capability 5.0, 4 GiB); installed torch reports `cuda_available=False`; pinned stack is `torch 2.7.1+cu128`; the README asks only for "a compatible NVIDIA GPU".
- Direction: state the minimum compute capability/VRAM and the defined behaviour on an unsupported GPU (clear refusal vs CPU fallback).
- Re-verify: "Help > Check System" names the unsupported GPU instead of failing later inside a worker.

### D-05 (S2) The supplied Thanos asset cannot be animated as shipped
- Measured: `thanos.gltf` -> 21 nodes, 21 meshes, 0 skins, 0 animations; a static statue of 113,632 vertices across 21 meshes with no weights.
- Workaround delivered: `tools/build_animation.py` builds a 22-bone skeleton from the mesh silhouette, skins it deterministically and retargets MediaPipe motion. Rig proportions to review: hips 0.535, shoulders 0.933, wrist anchors from the gauntlet mesh.
- Re-verify: `blender -b out/thanos_dropkick.blend --python tools/verify_deliverables.py` still passes after any rig change.

### D-06 (S3) QThread destroyed while running on teardown
- Repro: `python3 tools/gui_probe.py` (offscreen), let the app exit -> `QThread: Destroyed while thread '' is still running`.
- Fix: stop and join workers before the window is destroyed.
- Re-verify: no QThread warning on close with a video loaded and tracking idle.

### D-07 (S3) O3DE editor startup blocks the AI Companion for ~49 minutes
- Measured: editor started 07:58, splash `Starting Open 3D Engine Editor` still up at 08:47; `get_api_version` answered throughout, `execute_python` returned `unavailable: Failed to retrieve script execution result; is the editor's Python runner ready?` until startup finished; Asset Processor scanned 42,821 files, 38,282 unregistered.
- Direction: bounded startup, or a distinct `starting` state so automation can wait instead of failing.
- Re-verify: `tools/o3de_agent.py 'print(1)'` returns `ok` inside the startup budget on a clean project; a request during startup returns `starting`.

### D-08 (S3) AssetProcessor `Createjobs Failed` in the test project
- Measured: repeated entries for `Assets/freebuff-assets/source_packs/_extracted/.../*Material.material`.
- Re-verify: zero `Createjobs Failed` lines after a full rescan.

### D-09 (S3) No O3DE import settings produced or documented
- Problem: no `.actor`, `.motion`, `.animgraph` or `.motionset` in the project; no O3DE export profile.
- Delivered: `tools/o3de_assetinfo.py` writes MeshGroup + ActorGroup + MotionGroup for an arbitrary FBX root bone. Partially verified: `thanos_dropkick.actor` (4.2 KB) and `thanos_dropkick.motion` (27.4 KB) built with no AssetProcessor errors, but playback was never observed — this editor build ships no EMotionFX Python bindings. Audit in the Animation Editor (expect 5.4 s, 22 joints) before calling the path done.
- Re-verify: drop `out/thanos_dropkick.fbx` + its `.assetinfo` into a quiet project; `.actor` and `.motion` appear under `Cache/`, and an entity with Actor + AnimGraph plays it.

### D-10 (S3) One residual single-frame foot snap
- Measured: `out/verify_blend.json` -> `max_frame_rotation_deg` 159.7 on `LeftHand` at frame 186 (gate 45). Earlier builds moved the residual between `LeftFoot`, `RightUpLeg` and `Neck`; the mitigations in `tools/build_animation.py` (outlier drop, lost-frame hold, limb-direction low-pass, torso-axis low-pass, basis-twist continuity) cut it to one frame but do not remove it.
- Cause: finger/hand landmarks reverse on the airborne phase; the low-pass holds the heading, one transition still flips.
- Direction: drive the hand as a constant wrist offset off the forearm when the index-finger landmark disagrees with the wrist by more than 90°, or extend the reversal hold to a two-frame blend.
- Re-verify: `no_pose_pops` passes at the 45° threshold while `feet_lift_for_jump` and `feet_on_ground` still pass.

### D-11 (S3) A motion set silently drops clips whose path lacks `assets/`
- Repro: a motion-set entry written as `characters/thanos/animation/thanos_dropkick.motion` logs `(EMotionFX) - Motion "…" is missing, requesting the asset system to compile it now.` then `(EMotionFX) [Warning] - Motion "…" in motion set "…motionset" could not be found in the asset catalog.` The assignment succeeds, the graph loads (`Loaded anim graph from buffer`), and the clip never plays.
- Fix in use: `assets/characters/thanos/animation/thanos_dropkick.motion`. `AssetCatalogRequestBus.GetAssetIdByPath` follows the same rule: product paths resolve only with the `assets/` prefix; source `.fbx` paths return a null id.
- Re-verify: after reloading the motion set the log has no `could not be found in the asset catalog` line for `thanos_dropkick.motion`.

### Decisions requested from Engineering
1. Full Linux port, or review/export-only? (decides whether D-02 is a build task or a scoped limit)
2. The supported GPU floor? (current wording admits hardware the pinned wheels cannot run on)
3. Does the port own the O3DE path (asset settings + anim graph) or document a manual recipe? (D-09)
4. Should the test project ship a built launcher? Without `Projects/Test/bin/Linux/profile/Default/` `enter_game_mode()` silently does nothing, so no runtime feature can be validated from the editor menus.

### Retest checklist after fixes
```bash
bash install.sh && bash RGBMoCap.sh        # D-01
python3 tools/gui_probe.py                 # D-01, D-06
.venv-pose/bin/python tools/pose_extract.py …   # harness sanity
blender -b --factory-startup --python tools/build_animation.py -- …  # D-05, D-10
blender -b out/thanos_dropkick.blend --python tools/verify_deliverables.py
python3 tools/o3de_agent.py 'print(1)'     # D-07
```

### D-11 (second entry) — the FBX arrives on its side, and why the clip does not play
Two faults, one fixed, one open.

**D-11a (fixed, S3) Sideways import.** `out/thanos_dropkick.fbx` imported on his back, head along world +X, although the Blender rig is Z-up and the build exported with Blender's default Y-up conversion. Fix that works: rotate the armature +90° about Y before export, keep the build's FBX options.
```bash
blender -b out/thanos_dropkick.blend --python tools/rotate_export.py -- \
    --out out/thanos_rot_y90.fbx --axis y --deg 90
cp out/thanos_rot_y90.fbx <project>/Assets/Characters/Thanos/Animation/thanos_dropkick.fbx
```
Verified: actor stands with feet on the ground, fully textured in play mode (`media/o3de_captures/rot_y90.png`, `rt_a.png`). Do not use `axis_forward`/`axis_up` or `bake_space_transform`: those variants built no visible mesh, and `--deg -90` stands him on his head.

**D-11b (fixed, S1 for the asset) Motion-set path.** The entry needs the `assets/`-prefixed project path: `field="assetId" value="assets/characters/thanos/animation/thanos_dropkick.motion"`. Relative forms are not resolved by EMotionFX 26.05 and leave the actor in bind pose; after the fix the log shows only `Loaded motion set` / `Loaded anim graph`.

**D-11c (open, S2) The clip does not visibly play.** With the motion resolved, an actor with `Actor` + `Anim Graph` (entry state `Idle`, motion entry `thanos_dropkick`, motion set `ThanosDropkick`, `retarget` tried both ways) still renders bind pose; a `Simple Motion` component pointed at the motion asset behaves the same. Two frames 1 s apart with a static camera differ only in the HUD strip (diff bounding box 159x11 px, top-right) — the scene is byte-identical. A naive RMSE looks like motion because the play-mode camera moves: always diff with a fixed camera. Not diagnosable from script — this editor build has no `azlmbr.emotionfx` (`ModuleNotFoundError`), so joint transforms and graph parameters cannot be queried. Next step is the Animation Editor GUI: open `thanos_dropkick.animgraph`, confirm the state machine's output reaches the final pose node and that `Idle` plays `thanos_dropkick`. Helper for the retest (forces a fresh actor instance):
```bash
python3 tools/o3de_agent.py "$(cat tools/o3de_rebuild_actor.py)"
```

**D-11d root cause: per-part object scales in the source kitbash.** In `out/thanos_dropkick.blend`: 4 parts at scale 1.0 (`ThanosRig`, `Arm_L_baked`, `Arm_R_baked`, …), 3 at 12.3922 (`Body_baked`, `Eye_L_baked`, `Eye_R_baked`), 2 at 0.4067 (`Boot_L_baked`, `Boot_R_baked`), 7 at 0.008, 6 at 0.0036–0.0044 — a ~3400x spread against a skeleton at 1.0. Blender keeps every part's world transform; EMotionFX bakes them into the actor, so parts arrive at wildly different sizes relative to the bones. That is the "camera inside a mesh" / sheets across frame, and why bone motion is invisible: bones move at 1.0 against geometry metres across. `tools/normalize_meshes.py` applies rotation+scale to every mesh (all scales 1.0, world bounds kept to ~3 cm) and re-exports: the giant geometry goes, but the parts scatter — the binding genuinely depends on those transforms. Fix direction (not a scene tweak): join the 21 parts into one mesh, apply their transforms, parent it to the armature with one armature modifier and vertex groups, rebuild, re-skin, then re-verify. State at the time: original coherent FBX restored so the actor renders as a whole character; it lies on its back until the upright export or a re-skinned build replaces it.

**D-11e re-skin executed (single mesh).** `tools/reskin_join.py` copies each part into rig rest space (`rig^-1 * part`), identity object transform, weights carried by recreating the vertex groups in their original order; joins into `ThanosBody` (113,632 verts, one `ARMATURE` modifier, scale 1.0); exports rotated +90° Y. `transform_apply` was tried first and is unusable: applying scale to an already-bound mesh moved the deformation by 1.04 m, measured against every deformed world-space vertex. Pose gate: all 113,632 deformed vertices compared as a multiset — two land within 1 cm of their counterpart (rounding), the rest identical. In the editor the "camera inside a mesh" sheets are gone and the actor renders as one coherent textured character, upright in play mode. Playback is still bind pose: three play-mode captures a second apart show an identical pose, only camera drift changes pixels, `playSpeed` is 1.0. Remaining suspect is the compiled motion itself — `thanos_dropkick.motion` is 27 KB for 271 samples x 22 joints, far smaller than the sample data should be, and a `Simple Motion` component leaves the actor in bind pose too. Next check: the motion asset's sample/joint counts (needs EMotionFX or the Animation Editor).

### D-12 — the delivered rig tears; the earlier "no distortion" claim is withdrawn
Measured with `tools/check_stretch.py` (per-edge deformed/rest length ratio, every 2nd frame):

| Build | Worst ratio | Edges over 3x | Frames affected |
|---|---|---|---|
| `out/thanos_dropkick.blend` (delivered) | 15.05x | 60-90 per frame (of ~250k edges, ~0.03%) | all 136 sampled |
| `out/thanos_skin.blend` (nearest-bone re-skin) | 342x | up to 64,513 | all 136 sampled |

The tearing is real but localised on the delivered build (`Boot_R_baked`, plus the `LeftHand` pop at frame ~186-190) — the six stills looked acceptable because the spikes are small at full-frame scale and only obvious when scrubbing. Retracted: the earlier statement that the distortion was gone; I had verified a merge, not the deformation.

Two re-skins were tried and both rejected, neither installed:
1. `tools/autoskin.py` (bone-heat automatic weights): `AUTOSKIN_WEIGHTED 0 of 113632` — heat weighting produces no influences on this 21-shell kitbash.
2. `tools/skin_nearest.py` (deterministic nearest-bone-segment, 3 bones per vertex, inverse-cube falloff, weights normalised to 1.0, all 113,632 vertices weighted): worse — 342x stretch, 25% of edges over 3x, frames explode into spikes, the "sheets" symptom.

Remaining approach: a guided skin, not a distance heuristic — a per-part envelope bake with manual painting, or a voxel/geodesic solver, then `tools/check_stretch.py` as the gate (target: no edge over 2x on any frame).
```bash
blender -b out/thanos_dropkick.blend --python tools/check_stretch.py -- --step 2
```
The merging work stays useful: `tools/reskin_join.py` gives one mesh, identity transform, single armature modifier, pose gate at 2 outlier vertices ≤ 1 cm. Only the weights are wrong.

### D-12a — the tear is in the animation, not only in the weights
Measurements on the guided build `out/thanos_guided.blend` (gate target < 2x):

| State | Max edge ratio |
|---|---|
| Armature at REST (`pose_position='REST'`) | **1.001** |
| Posed, frame 5 | 155.0 |
| Posed, frame 97 | 155.3 |
| Posed, frame 153 | 153.1 |
| Posed, frame 269 | 153.0 |

1. Merge and bind are sound: at rest the mesh is geometrically identical (1.001x), so `tools/skin_guided.py` produces a valid single skin.
2. The stretch is invariant to the weights: two different weight sets (free nearest-bone, per-part constrained) both land on ~155x, the delivered build lands on 15x with the same clip. That points at the bone transforms.

Pose at frame 5 (`rig.pose.bones`, displacement from rest + rotation):

| Bone | Translation delta | Rotation |
|---|---|---|
| RightToeBase | 0.304 m | 181.9 deg |
| LeftUpLeg | 0.285 m | 176.7 deg |
| LeftToeBase | 0.275 m | 172.8 deg |
| RightFoot | 0.302 m | 135.5 deg |
| LeftHand | 0.381 m | 92.2 deg |

Frame 5 is the standing start of the clip; toes and an upper leg at ~180 deg are not plausible there. The retarget writes flipped rotations on the foot chain (the 175.7 deg `LeftHand` pop near frame 190 is the same failure), which tears any skinned mesh. Order of work: fix the retarget (quaternion continuity per bone chain, not just the global hemisphere pass in `build_animation.py`, plus a sanity clamp on foot/toe rotations), re-run the guided skin, then require < 2x on every frame.
```bash
blender -b out/thanos_guided.blend --python tools/check_stretch.py -- --step 4
```

### Source clip for the mocap pass — attribution, format, acceptance gate (2026-11-15)
Supersedes `AGENTS.md` §10: QA's own pose capture, retarget, rig, engine clip and previews were withdrawn and deleted; the workspace holds the footage and nothing derived from it.

**1. The deliverable.** `media/dropkick_source.webm`, 1,637,859 bytes, SHA-256 `28896bc32222bc0c8f7ce8aed8df70d266b5669e3d43ae2cdb51ac843d93189c`, MD5 `3ecc23413b799f2f762825429db6204d`.

**2. Provenance.** *Dropkick - pro wrestling move.webm*, https://commons.wikimedia.org/wiki/File:Dropkick_-_pro_wrestling_move.webm, ROEwrestling, CC BY 3.0 (https://creativecommons.org/licenses/by/3.0/), retrieved 2026-11-14 unmodified. Anything published from it must carry: "Dropkick - pro wrestling move" by ROEwrestling, via Wikimedia Commons, CC BY 3.0 (https://creativecommons.org/licenses/by/3.0/). Motion reconstruction is a derivative of the original footage. Do not strip that line from exported videos; a retiming or re-encode counts as a change and must be stated.

**3. Measured format.**
```
container    matroska/webm, 5.441 s, 2.408 Mbit/s
video        vp9, 1280x720, yuv420p, 50 fps, 271 frames, start 0.007 s
audio        opus, 48 kHz, stereo  (unused by every mocap stage)
```
One static wide shot in a gym, two people; the attacker enters from camera right, the dropkick runs from roughly frame 150 to 230 of 271; the camera does not move, so a locked-static-camera assumption is safe. Native cadence is 271 frames at 50 fps; `prepare` resamples to 30 fps = **163 frames, 5.433 s**, the cadence behind `AGENTS.md` §9–§10. Either cadence is acceptable, but the manifest must declare which and `frames / fps` must equal the duration within one frame (5.441 s ± 0.02 s). A silent rescale to 24 fps is a failure.

**4. Acceptance gate — all ten must hold, each with its artefact.** A partial pass is reported as a failure of that check, never "mostly working".
- **G1 Source integrity.** `ffprobe` on the returned project's source reference yields §3's numbers and the SHA-256 matches.
- **G2 Numeric validity.** No `NaN`/`inf` in any channel of any output (`*.pt`, `*.npz`, BVH, FBX); report the non-finite count per array, must be 0. D9 was this failure in hidden form, so exit 0 is not evidence.
- **G3 Skeleton and timing round trip.** BVH header reads the declared `Frames:`/`Frame Time:`; the FBX re-imports into Blender 5.3 headless with the scene fps set before import and reports the same bone count and a matching frame range. Evidence: bone count, frame range, duration, fps.
- **G4 No flipped or discontinuous joints.** Per bone, rotation delta between consecutive frames below **90°**, quaternion continuity per chain, no foot/toe bone near 180° during the standing opening (frames 1–30). Real limb motion at 30–50 fps is tens of degrees per frame; the D-12a pops measure 166–182°, so a literal 180° limit would wave them through.
- **G5 Plausible world space.** Standing root height 0.5–2.5 m (a wide band: it catches D9-class corruption — 497 m, a `2**127` overflow — not model scale; ExMR 1.193–1.324 m and FlowHMR 0.864–1.018 m both pass, measured from their delivered BVH roots). Every exported root trajectory is judged. Per-frame root travel under 0.2 m (measured 37.2 mm mean, 98.7 mm max at 30 fps). State the camera mode (`static_camera: true` vs `false`, VGGT vs SimpleVO).
- **G6 The skin survives the motion.** Every mesh edge within **2.0×** rest length on every frame; report the max ratio and its frame. `blender -b <build>.blend --python tools/check_stretch.py -- --step 4`. Scale: rest 1.001x, guided skin 155x, earlier delivered build 15.05x. Those inputs are gone — re-measure, do not trust the numbers.
- **G7 It animates in an engine.** An O3DE actor plays the motion in play mode, visibly posed, fixed camera; frames 1, mid and last differ measurably from bind pose (pixel diff or joint transforms). `azlmbr.emotionfx` is absent, so rendered frames are the accepted evidence. Environment `/opt/O3DE/26.05`, project `/home/zero/O3DE/Projects/Test`; asset paths need the `assets/` prefix, `CaptureScreenshot` honours one request per frame.
- **G8 Determinism.** Two consecutive `--force` runs of the motion stage are byte-identical (compare SHA-256); the RDNA4 first-call corruption in D9 is otherwise invisible until it poisons a trajectory.
- **G9 Manifest.** JSON beside the export: source hash, fps, frame count, tool and stage names with exit codes, bone count, hashes of every artefact.
- **G10 The body moves like the performer.** 13 mapped joint centres reproject onto the same MediaPipe landmark with one camera fitted across the take (median ≤ 20 % of on-screen height, p90 ≤ 70 %), and the exported strike knee (hip–knee–ankle at maximum foot-to-hip reach) is within 20° of MediaPipe's angle. Needs `--pose <json>`; without it the check is BLOCKED, not passed.

**5. Not evidence.** Exit code 0, an import succeeding or a compile passing, alone; a still that happens to look posed; a clip that plays but has non-finite world values or the wrong duration; a retarget that only looks clean because the weights were fudged around a bone that flips 180° (D-12a: fix the retarget first, re-skin second).

**6. On receipt** QA runs G1–G10 in order, records each in `docs/QA_REPORT.md` with its artefact, and reports an unexecutable check as BLOCKED with the command, output and environment. The gate is executable:
```bash
python3 tools/acceptance_gate.py --export out/engineering_export \
    --blend out/thanos_build.blend --o3de-frames media/o3de_play \
    --repeat out/engineering_export_rerun --json out/gate_report.json
```
Exit 0 only when all passed, 1 when anything failed, 2 when nothing failed but something was blocked (2 is not success). `--blend` feeds G6 (and G4 without an FBX), `--o3de-frames` G7, `--repeat` G8, `--pose` G10. An export with several tools is gated one at a time with `--select exmr` / `--select flowhmr`, which limits G3–G5 to that tool; without it the first motion file alphabetically is used.

### Q-01 — Is the Hips yaw step at frames 69–70 an intended pivot or a solver artifact?
Raised 2026-11-15 from G4 on `out/mocap_delivery/`. **Resolved by D16** (below): the step is a track crop failure. The remaining ~668° of smooth drift is still open.

- Measured: in `exmr_dropkick.bvh` root `Yrotation` goes 448.7° -> 548.9° between frames 69 and 70 (**99.3°**); median per-frame yaw step 3.1°, next largest 30.9° (frame 106). FlowHMR steps 441.7° -> 592.0°, **150.3°**, against a 2.9° median.
- Rigid facing change, not a joint glitch: across the boundary `LeftUpLeg` yaw +0.9°, `LeftLeg` +0.8°, `RightUpLeg` +3.8°, `RightFoot` −2.4°; root translation continuous (y 1.095 -> 1.099 m).
- Cross-tool (Q-01a): both exports fail G4 at the same frame and joint, and the Hips are the only joint above 45° anywhere. Totals agree — ExMR 826.4° (115.5° -> 941.9°), FlowHMR 823.1° (118.4° -> 941.5°), final facing within 0.4°. Two independent solvers cannot agree on 826° of rotation for a walk-in, one turn, a kick and a landing, so the shared cause is the root orientation both consume, not one solver's maths.
- Footage check (Q-01b): the source was re-sampled at native 50 fps over 1.90–2.76 s and the facing measured with `tools/facing_check.py`. The foreground performer holds −113 to −118° at the hips, largest step **10.8° per 20 ms**; nothing like a 99° or 150° turn. The only abrupt event is 60 ms *after* frame 70, on the second performer crossing out of frame (86.6° hip step per 20 ms, landmarks degrading through occlusion).
- Reproduce:
```bash
python3 tools/acceptance_gate.py --export out/mocap_delivery   # G4 row
python3 - <<'PY'
import pathlib
t = pathlib.Path("out/mocap_delivery/exmr_dropkick.bvh").read_text()
rows = [[float(x) for x in l.split()] for l in t[t.find("MOTION"):].splitlines()[1:]
        if len(l.split()) >= 6]
for i in (67, 68, 69, 70):          # root channels: Xpos Ypos Zpos Yrot Zrot Xrot
    print("frame %d yaw %.1f  y %.3f" % (i + 1, rows[i][3], rows[i][1]))
PY
```

### Visual inspection of the delivered takes (QA, 2026-11-15)
QA reviewed `out/mocap_delivery/` frame by frame against the footage; method and picture set in `docs/QA_REPORT.md`. Accepted, so not rebuilt: the dropkick itself is faithful — take-off 3.27 s against the footage's 3.13 s, horizontal body with both legs extended at the apex, inverted recoil after the hit, limb channels correct in both takes. The defects below are the root channel, the vertical placement and one window of the followed identity; none needs the performance re-solved.

### D14 (S2) Both exports end in a squat the footage does not contain
- Environment: ROCm build, `out/mocap_delivery/{exmr,flowhmr}_dropkick.{bvh,fbx}`, 163 frames @ 30 fps; Blender 5.3 headless import and the QA BVH reader agree.
- Expected: on his feet from 4.6 s (f139) to the end; standing stature 1.48 m (FlowHMR) / 1.56 m (ExMR).
- Actual: f133–f163 the body is 0.35–0.42 m shorter than its own standing stature, knees at 53–92° against 150–169° when standing:

| | hips z | knee L / R | stature |
|---|---|---|---|
| FlowHMR f1 | 0.951 m | 152° / 157° | 1.48 m |
| FlowHMR f155 | 0.564 m | 92° / 61° | 1.11 m |
| ExMR f1 | 1.284 m | 150° / 169° | 1.56 m |
| ExMR f155 | 1.327 m | 80° / 73° | 1.21 m |

  The right knee is 5–19 cm off the floor in FlowHMR — the character kneels while the footage shows him standing over the fallen opponent. Neither the delivery README nor `manifest.json` says so, and `docs/RIGGING_PLAN.md` relies on "FlowHMR is already grounded", true only for the first 3.2 s.
- Repro:
```bash
blender -b --factory-startup --python tools/verify_motion_heights.py -- \
    out/mocap_delivery/flowhmr_dropkick.fbx 30 /tmp/flowhmr_heights.json
.venv-pose/bin/python tools/visual_strip.py --bvh out/mocap_delivery/flowhmr_dropkick.bvh \
    --from 135 --to 163 --step 3 --out /tmp/tail.png      # then read _pose.png beside _source.png
```
- Evidence: `media/qa_visual_review/flowhmr_tail_grid_pose.png` beside `..._source.png`; `out/qa_visual_review/visual_review.json` -> `takes.*.tail_f140_on`.
- Suspected: both solvers keep the post-impact floor pose and never re-extend the legs; whether FlowHMR's temporal state or the crop drives it is unproven (the box is on the standing man, so not a tracking miss). If it is the model, record a tool limitation plus a documented tail fix.
- Re-verify: over the last 30 frames stature ≥ 90 % of f1 and both knee angles ≥ 130°; the tail grid shows a standing figure at 4.7 s and 5.4 s.

### D15 (S1, supersedes D13's remedy) ExMR has almost no vertical root motion, so it never lands
- Expected: the clip has a leap and a fall, so hips travel vertically by at least half a metre and the feet reach the floor in the standing frames.
- Actual: hips occupy **1.010–1.327 m for the whole clip** (0.32 m across a leap and a landing) and the feet never touch the floor — opening f1–f97: lowest foot 0.19–0.37 m above it, hips 1.01–1.33 m; f100 on: rises to the apex and **stays 0.70–0.78 m up to f163**, hips 1.28–1.33 m. So D13's "offset the root by −0.33 m" would leave the last 2 s floating another 0.35 m: the pose crouches after landing while the root keeps standing height.
- Repro: `blender -b --factory-startup --python tools/verify_motion_heights.py -- out/mocap_delivery/exmr_dropkick.fbx 30 /tmp/exmr_heights.json`
- Evidence: `media/qa_visual_review/exmr_kick_grid_pose.png`, `exmr_review.mp4`, `visual_review.json` -> `takes.exmr.standing_opening`, `.tail_f140_on`.
- Re-verify: lowest foot within ±0.05 m of 0 in every grounded frame (f1–f90, f140–f163), hips vertical range ≥ 0.5 m, tail grid shows him on the floor then standing.

### D16 (S1) The track leaves the first performer at f≈44 and spends f64–f71 on a wall fragment — this is Q-01's yaw step
- Environment: the `flow163` project's own `tracking.npz`, shared by both takes. `observed` is True on every frame, so the stage reports nothing.
- Measured from the 163-row npz, boxes drawn back onto the footage:
  - f1–f43 the first performer (black kit), both men locked up for the first ~10; w 152–316 px, h 340–409 px, centre x 74–430.
  - **f44–f63 the second performer (yellow vest)** — the box slides across f44–f55 then rides him to camera right; centre x 426 -> 1146 px, still person-sized (w 266–288, h 410–442).
  - **f64–f71 neither** — the box clips the right border and becomes a sliver of wall; w 190 -> 52 px, h 350 -> 74 px; f70 is 68x78 px at centre 1246 px.
  - f72 re-acquires the first performer with a 984 px jump (159–396 x 223–654 px) and tracks him to f163.
- The one-frame yaw step is at f69->f70, inside the border-pin window: both solvers were asked for a 3D pose from a 68x78 px crop of a wall. Every limb channel is continuous, which is why the cross-tool analysis first read it as a shared yaw estimate — it is upstream, in `track`, as a crop failure. The identity changed ~25 frames earlier, so f44–f63 carries the other man's motion.
- Repro:
```bash
.venv-pose/bin/python tools/track_boxes.py \
    --npz _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz \
    --out media/qa_visual_review/track_boxes_overlay.png \
    --json out/qa_visual_review/track_boxes.json
```
- Evidence: `media/qa_visual_review/track_boxes_overlay.png` (16 frames with the box drawn on the footage).
- Suspected: the assignment re-associates on nearest hip centre with no size/appearance gate, so a crossing performer takes the identity; the border-pin reject D12 asks for would also have refused the 68x78 px crop.
- Re-verify: re-run `track`, then `tools/track_boxes.py` over f40–f80 — the same performer inside the box on every frame, no box clipping the border while narrower than 120 px, G4 PASS with the worst step reported, exported root yaw inside the range the footage allows.

### D16 — fix shipped in `mocap/engines.py`, measured (QA, 2026-11-15)
The §7 note for the `_rgbmocap/` edit; the weights are QA's working values, not a ratified product decision. `engines.track` associated detections with `iou + 0.1 * area`, which has no notion of *which* person is followed: when the subject is occluded or leaves frame the largest remaining detection takes the identity, and a border-pinned sliver counts as a body. Four additions, each because the previous state measurably failed:

| Rule | Why it exists | Evidence |
|---|---|---|
| Eligibility gate: reject a candidate that is border-pinned *and* under 0.8× the last body height, or under 0.45× outright | the D12 wall sliver (68x78 px) was tracked as a person | delivered run: min box height 74 px -> 189 px |
| Constant-velocity prior: score against the predicted box | the identity slid onto the faster performer crossing in front, who overlaps the subject's *last* box but not his predicted one | "geometry gate only" run: stuck on the other man f53–f163 |
| Appearance (`descriptor`/`appearance`) as a **conditional** veto: filter only when at least one candidate is recognised | a hard 0.4 cut-off empties the list once the body is horizontal mid-kick and then on the floor, losing the box for 23 frames | "hard veto" run: unobserved f141–f163 |
| Re-acquisition after 10 held frames | a stale held box deadlocks: the subject walks away and every candidate fails the centre-shift test | before f141–f163, after f141–f150 only |

Effect on the pipeline (`.linux-spike/flow163_retrack`, every stage exit 0; track 38.8 s, flow_camera 0.07 s, flow_features 246.6 s, flowhmr 37.2 s, flow_export 9.1 s):

| | delivered | retrack | check |
|---|---|---|---|
| observed frames | 163/163 | 153/163 | `tools/track_score.py` |
| identity on the subject | f1–48, f72–114, f124–163 | f1–114, f145–163 | `tools/track_score.py` |
| wrong-performer window | **f53–f71 (19 frames)** | **none** (4-frame blip f118–121) | `tools/track_score.py` |
| overlap with the assigned person (median) | 0.677 | **0.728** | `tools/track_score.py` |
| min box height | 74 px | 189 px | `tools/track_score.py` |
| root yaw swept | 818.7° | **459.4°** | `tools/visual_review.py` |
| worst one-frame yaw step | 150.5° (f69->70) | **34.1°** (f112->113) | `tools/visual_review.py` |
| root path / xz extent | 7.47 m / 6.43 m | **5.49 m / 3.49 m** | `tools/visual_review.py` |

The dropkick survives: `out/qa_visual/retrack_sheet_t03.60.png` shows the same horizontal body and extended legs as the footage at the same instant. The fix does not touch 459° of remaining yaw or D14's tail squat (hips 0.51–0.60 m, stature 0.91–1.12 m) — both survive a clean track, so they are in the solver's output, which is the answer D16 was meant to give.

Re-verify:
```bash
cd _rgbmocap
RGB_MOCAP_FLOW_INTERVAL=-1 ./runtime/bin/python -I -X utf8 worker_boot.py track \
    --project "$PWD/.linux-spike/flow163_retrack/flowhmr" --result initial --force
cd .. && .venv-pose/bin/python tools/track_score.py \
    --npz _rgbmocap/.linux-spike/flow163_retrack/flowhmr/tracking.npz
```
Expected: 153/163 observed, no run of the other performer longer than 5 frames, overlap median ≥ 0.72, min box height ≥ 150 px. A regression shows as a longer wrong-person run or a larger unobserved span, never as an exit code.

Still open for Engineering: which rule set ships (`docs/message_Q02.txt` §6), and whether D14 is the model's temporal state or the crop.

### D34 — `prime_first_call` doubled every primed forward (S2, fixed 2026-12-01)

- **File/fix:** `_rgbmocap/mocap/platform_compat.py`, `prime_first_call` only, LF — unwrap, discard one result, call again: `setattr(cls, name, original); original(...); return original(...)`.
- **Problem/why:** the wrapper kept a `primed` flag and returned `original(...)` on later calls, so the branch and closure sat on every `SmplxModel.forward`, `Decoder.fk`, `Decoder.decode` call for the process life. D9 needs exactly one throwaway forward per process (the first fp32 matmul-heavy call on RDNA4 reads uninitialised memory; later calls are clean).
- **Re-verify:** `./runtime_exmr/bin/python -` with a stub `M.forward` counting calls, then `prime_first_call(M,'forward')` -> `PRIME_OK` (`M.forward is orig` after the warm-up, 3 logical calls give 2, 3, 4, second application idempotent); then `worker_boot.py exmr --project .linux-spike/paul_cross/…/takes/000000000_000000078 --result initial --force` -> exit 0, same sha.
- **Measured 2026-12-01** (78 frames, static camera): stage `complete` in **13.34 s**, then **4.53 s**; `exmr_results.pt` sha256 `7b39164d…10b8` both runs; arrays finite (`smplx_global/transl` 78x3; y 1.154–1.228 m, x -0.356–0.135 m, z -0.067–0.019 m).
- **Retracted:** the 53.06 s in the file is a 2026-11-27 run under different code — not a controlled A/B, so it does not isolate the old wrapper's cost.

### D35 — nothing pinned the dGPU, so HIP device order chose the card (S2, fixed 2026-12-01)

- **Files/fix:** new `pin_discrete_gfx12()` in `mocap/platform_compat.py` (LF), one call each in `worker_boot.py` and `app.py` (CRLF kept). Before torch initialises HIP it reads `/sys/class/kfd/kfd/topology/nodes/*/properties` (no torch, no `rocminfo`), takes the node with `120000 <= gfx_target_version < 130000` **and** a non-zero `unique_id`, and sets `HIP_VISIBLE_DEVICES=GPU-%016x`. Returns `None` and touches nothing on Windows, without KFD, with no discrete gfx12 node, or when `HIP_VISIBLE_DEVICES`/`CUDA_VISIBLE_DEVICES` is already set.
- **Why:** two HIP devices, and the app used `cuda:0` everywhere (4 explicit, 20 `device="cuda"`, 30 `.cuda()`), so it worked only because the dGPU enumerated first:

  | KFD node | `gfx_target_version` | `unique_id` | HIP index | Device |
  |---|---|---|---|---|
  | 1 | 120000 (gfx1200) | 14504472871812744609 | 0 | RX 9060 XT, 15.92 GiB VRAM |
  | 2 | 100306 (gfx1036) | 0 | 1 | Raphael iGPU, 14.98 GiB GTT |

  A UUID is stable whatever the order (`GPU-c94a3d3a9ab045a1` -> `device_count()==1`, gfx1200); index 0 works today but is what this change stops trusting. Silent, because worker stdout is the `@@MOCAP@@` JSON protocol.
- **Re-verify:** `env -u HIP_VISIBLE_DEVICES -u CUDA_VISIBLE_DEVICES ./runtime_exmr/bin/python -c "print(pin_discrete_gfx12()); import torch; print(torch.cuda.device_count(), torch.cuda.get_device_properties(0).gcnArchName)"` -> `GPU-c94a3d3a9ab045a1`, 1, gfx1200; then `worker_boot.py exmr … --force` on the same 78-frame take -> exit 0.
- **Measured 2026-12-01:** pin from a clean env -> `GPU-c94a3d3a9ab045a1`, count 1, gfx1200; a preset `HIP_VISIBLE_DEVICES=1` untouched; `exmr` through `worker_boot.py` exits 0 in **7.06 s** with `exmr_results.pt` sha256 `7b39164d…10b8`, the same bytes as without the pin; `worker_boot.py --runtime-check exmr` still reports its JSON.
- **Not covered:** no GUI here (no `runtime_gui`/PySide6), so `app.py`'s call is compile-checked and placed before the first `mocap.*` import, not observed; a hand-started `-m mocap.worker_progress` gets the pin only by inheriting the GUI's environment.

### D36 — a corrupt manifest swallowed the stage error, and diagnostics called HIP "CUDA" (S2/S3, fixed 2026-12-01)

- **Files:** `mocap/worker.py` (exception handler only, CRLF), `mocap/diagnostics.py` (`collect()` rewritten, CRLF), `mocap/gui.py` (one summary line, LF).
- **Bookkeeping is best-effort:** an unguarded `*_error.log` write and `project.json` re-read could raise inside the handler and stop `emit("failed", …)`, so the GUI showed a stopped stage with the wrong error. Both steps are one `try/except Exception as bookkeeping` printing `Could not record the failure in project.json: …` to stderr; the original traceback still reaches stderr and `*_error.log`, and `emit("failed")` always runs.
- **Backend naming:** `torch.version.hip` selects the label, `gcnArchName` replaces the fake compute capability — `cuda` -> `gpu_available`, `cuda_runtime` -> `runtime`, `cuda_matmul_verified` -> `gpu_matmul_verified`, plus `backend` (`HIP`/`CUDA`/null) and `gpu_arch`; `compute_capability` on CUDA only. `gui.py` uses `backend` and `gpu_matmul_verified`.
- **Re-verify/measured 2026-12-01:** `./runtime/bin/python -I -X utf8 worker_boot.py diagnose` (shared `runtime/`, 3.10.21) -> exit 0, backend HIP, runtime 7.1.25424, gfx1200, matmul verified true, no `cuda*` keys. A `/tmp/guardprobe/project.json` holding `{"version": 1, "stages": {` and `runtime_exmr/bin/python -m mocap.worker export --project /tmp/guardprobe --force` -> exit 1, `@@MOCAP@@{"type": "failed", "stage": "export", "message": "Expecting property name…"}` on stdout and the bookkeeping note on stderr. A valid empty manifest -> exit 1, `failed` event, `stages.export.status = failed` with the real `FileNotFoundError`, `export_error.log` written.
- **Not covered:** the GUI summary string was not rendered (no GUI runtime), compile-checked only. `runtime_exmr/bin/python worker_boot.py diagnose` fails with *Wrong interpreter for shared* — `profile_for('diagnose')` selects the shared runtime, which predates this change; use `runtime/`.

### D31 — `KeyError: 'source'` opening a project with no source block (S2, fixed 2026-11-19)

- **Where/why:** Linux, Python 3.10 shared runtime, PySide6 6.8.3; `mocap/project_workspace.py:media_path()` and `mocap/project_storage.py:source_video()`. Opening any `project.json` with no `source` block (`.linux-spike/project` fixture, a project made before the block existed, or a hand-edited one) gave `KeyError: 'source'` out of `Path(state['source']['path'])`; the load path catches and prints it, so the user read `Cannot switch model: 'source'`. Expected: a rejection naming the problem, like the neighbouring `read()` guard.
- **Fix:** both call sites read the block defensively and raise `ValueError('This project has no source video recorded. Open the video again to rebuild the project.')`; a recorded source resolves as before, and the workspace `media` preference still wins over `source.path`.
- **Retest:** `.venv-app/bin/python tools/project_source_guard.py` (new, re-runnable) -> `media_path ok`, `source_video ok`, `recorded ok`, `PROJECT_SOURCE_GUARD:ok`, exit 0; then open the fixture in the GUI: the status line must carry that sentence, not `'source'`.

### D32 — grounding pins contacts hard, so the delivery drops 0.42 m in one frame (S2, open)

- **Repro:** `python3 tools/acceptance_gate.py --export out/mocap_delivery --source media/dropkick_source.webm` (Linux, `runtime_exmr/`, delivered take). **Expected** G5 PASS (5.0 m/s 5-frame mean, 10.0 m/s single interval, since 2026-11-21 — `AGENTS.md` §49). **Actual: G5 FAIL on both bounds** — 5-frame mean **6.18 m/s**, single interval **12.73 m/s** at **f113→f114**; median step 0.040 m. Every other gate on that take passes.
- **Cause/evidence:** not the track, not the export. §23's sole-driven grounding pins each contact frame to the floor and blends airborne runs onto the *next* contact, so the first contact after a flight run inherits the whole correction in one frame; the older pair passed G5 only because it floated. `out/stage_runs/acceptance_delivery.json` (G5 row), `AGENTS.md` §23 and §25, `out/stage_runs/real271_grounding.csv`.
- **Fix direction:** rate-limit placement in `mocap/exmr_backend.py` — clamp `|Δroot|` to ~0.12 m/frame and spread the remainder over the contact run (minimum 3-frame blend), or solve the segment as a monotone-constrained least squares over its contacts. Do **not** raise the G5 bounds: the gate is right and the motion is wrong.
- **Closes when:** G5 PASS with the grounding intact, and the same run still shows ~90/163 frames with a sole within 2 cm of the floor (`runtime_exmr/bin/python ../out/stage_runs/grounding_report.py`).

### D33 — getting up off the floor floats 0.10–0.30 m (S3, open)

- **Repro/actual:** `cd _rgbmocap && ./runtime_exmr/bin/python ../out/stage_runs/grounding_report.py` on `.linux-spike/real271/exmr` -> **frames 140–152 read 0.10–0.30 m of clearance**, where any frame whose lowest body point is a local minimum of vertical travel should sit within 2 cm of the floor as the 90 contact frames do. No contact is detected in that run, so the blend can only split the difference.
- **Cause:** the anchor knows only feet (`foot_contacts`) and the get-up is carried by hands and knees; ExMR's own contact mask fires on 3 of 163 frames and 0.8 m above the floor. Evidence: `AGENTS.md` §23 ("Residual, not fixed"), `out/stage_runs/real271_grounding.csv`.
- **Fix direction / closes when:** anchor on the **whole mesh's** lowest vertex per frame (hands and knees included) and let any local minimum pin that frame — the existing "lowest sole" computation already returns the mesh index, so it is a set-union change, not a new fit; `grounding_report.py`, extended to report clearance by body part, shows frames 140–152 under 5 cm with nothing below the floor.

### G10 — body accuracy against the footage (gate, 2026-11-19)

- **Environment/repro:** system `python3` with numpy, Blender 5.3, a MediaPipe sidecar from `tools/pose_extract.py`. `python3 tools/acceptance_gate.py --export out/mocap_delivery --source media/dropkick_source.webm --pose out/stage_runs/dropkick_source_pose.json`, and the same with `--export out/mocap_delivery_clip001 --source "media/How to do the dropkick_001.mp4" --blend out/thanos_rigged.blend --repeat out/mocap_delivery_clip001_repeat --pose out/stage_runs/clip001_pose.json`.
- **Measures:** (1) 2D reprojection of 13 joint centres against the MediaPipe landmark of the same joint, through one 2x4 camera fitted across the whole take, so the camera absorbs lens and solver scale and the residual is the body's own error, as a fraction of on-screen height; (2) the exported hip–knee–ankle angle at the contact frame (maximum foot-to-hip reach) against the knee MediaPipe measures in 3D from the same frame.
- **Baseline:**

  | take | reprojection median | p90 | strike knee (exmr FBX) | observed | verdict |
  |---|---|---|---|---|---|
  | `out/mocap_delivery` (163 f, contact f108) | 60.4 px / 17.1 % | 145.7 px / 61.9 % | 117.3° | 158.1° | **FAIL** |
  | `out/mocap_delivery_clip001` (274 f, contact f80) | 41.1 px / 6.8 % | 110.0 px / 21.3 % | 109.3° | 145.6° | **FAIL** |

  Thresholds are ratchets above those numbers (median <= 20 %, p90 <= 70 %, knee no more than 20° short). Both takes fail only on the knee: the affine camera cannot model the real perspective and MediaPipe and SMPL joint centres are not the same points, so the error is too large and too similar to separate them at the last few centimetres. It does separate performer from opponent (delivery track 1: 105.7 px median against track 0's 59.8 px). The exported knee is 36–41° short of the footage exactly at full reach on both takes — D30 measured from the video, not described from the grid.
- **Limits:** the contact frame is a heuristic (maximum foot-to-hip distance under visibility >= 0.5); the observed knee comes from MediaPipe's world landmarks, monocular themselves, so the 20° tolerance is deliberate; absolute accuracy needs a checkerboard (`docs/CALIBRATION_CAPTURE.md`).
- **Closes when:** the exported strike knee is within 20° of the observed one and the reprojection median drops under 10 % of body height on both takes.

### S1 — a take with a known answer (tools, 2026-11-19)

- **What/why:** `tools/synthetic_take.py` renders a wooden mannequin driven by a BVH we own — static camera at 4.72 m, exact lens (1467.7 px focal, cx/cy 640/360) — and writes `synth_truth.json` + `synth_camera.json`; `tools/synthetic_score.py` feeds boxes projected from that truth, so only solver error remains, and scores the export with one similarity fit plus joint angles. Every earlier number was relative to MediaPipe, which is monocular itself; D30 could not say whether the solver or the crop was wrong.
- **Measured:** 51 frames, 21 shared joints, fitted scale 0.983 — joint error median 151.4 mm, p90 333.5 mm; knee angle error median 8.1° (left) / 2.8° (right), p90 23.3°; hands and forearms worst (237 mm / 190 mm). With exact camera and boxes the knee flexion is within ~8° of truth, so clip001's 36° shortfall is a crop/perspective/3D-lift effect, not the knee model.
- **Limits / closes when:** the truth is the rendered Humanoid52 skeleton, not SMPL-X; repeat the measurement on the real take with a checkerboard camera.

### S2 — a second pose model at the strike (tools, 2026-11-19)

- **What/why:** `tools/pose_crosscheck.py` compares ViTPose-H COCO-17 keypoints (`features --phase pose`, on the clip001 project's own tracked boxes) with the MediaPipe sidecar in pixels, matching the MediaPipe person by ViTPose's own box because the tracked box is a union at contact. G10's reference is one model, so disagreement makes the reference suspect.
- **Measured:** f60–f140, 60 of 73 frames with both models on the same man — keypoint distance median 12.1 px, p90 26.6 px, max 48.5 px. At the strike f80 the left knee is 163.9° (ViTPose) vs 174.4° (MediaPipe): both see a straight striking leg, while the export is 109.3° and MediaPipe's *world* landmarks say 145.6°. The 2D reference is sound; the disagreement is in the 3D lift. Needs the ViTPose and HMR2 checkpoints (downloaded with sha256 receipts during this work).
- **Changed on review:** `--npz` is gone — it recorded a per-row `iou_tracked` that was never printed and never decided anything; re-running the window reproduces 12.1 / 26.6 / 48.5 px, 60 of 73 frames, knee gap 34.9° median. **Closes when** the exported strike knee is within 20° of the observed one.

### S3 — tracker replay from a detector dump (engine, 2026-11-19)

- **What/why:** `track()` in `_rgbmocap/mocap/engines.py` is split into `choose()` (policy) and `follow()` (loop); `RGB_MOCAP_TRACK_DUMP=<path>` writes every candidate box, embedding and offset plus the picks to `track_dump.npz`; `tools/track_replay.py` replays the policy and exits non-zero if any pick or box differs. Judging a tracker change meant a 90 s detector re-run and comparing two summaries that both looked fine (D16).
- **Measured:** clip001, 274 frames, 562 candidates, 271 observed, unobserved f98–f100; replay differs from the run's own picks on **0 frames (max 0.0 px)**; boxes and `observed` byte-identical to the previous build's `tracking.npz`. **Limits:** dump mode embeds every candidate, so it costs more than a live run, and the dump is only as good as the detector that made it.
- **Tidy-up on review:** the appearance ranking appeared twice in `choose()` (association and recall) and is now one `rank()` helper; the gallery keeps `gallery_size - 1` entries instead of a literal 7. Re-verify with the replay (0 frames differ, max 0.0 px, exit 0); the synthetic scorer is unchanged at 151.4 mm median joint error.

### S4 — MediaPipe-mask tight crop: measured and rejected (tools, 2026-11-19)

- **What:** `tools/pose_extract.py --masks` writes MediaPipe's per-person segmentation mask; `tools/tight_crop.py` replaces each tracked box in a window with the chosen mask's box and writes a drop-in `tracking.npz`; `tools/track_score.py` and the gate measure the result.
- **Measured, f70–130:** 6 frames tightened (f91, 92, 93, 97, 98, 100); union widths fell (852→559, 791→570, 732→590); window IoU median 0.720 unchanged, p10 0.493 → 0.527; after a full re-solve the gate reads strike knee 109.5° (was 109.3°), reprojection 41.1 px / 6.8 % (p90 112.3 vs 110.0) — and G4 flips to **FAIL** with a 143.6° hips jump at f91→92, where the crop width changes. The masks separate the men only after contact: during f82–f90 the per-person mask is as wide as the union (1016 px at f82), so on scattered frames the crop jumps. **Dead end** for two overlapping performers; keep the tool for single-performer crops.
- **Default changed on review:** the tool now **refuses** a scattered result — exit 1, no npz, the `--json` report still written, runs and G4 cost printed; `--allow-scattered` reproduces the run above. The same review fixed a reporting bug: width medians came from every *proposed* tight box, including frames that kept the tracked box (463.6 → 481.6 px, wider); they now describe the boxes written — **463.6 → 461.8 px** over f70–130, and 791.2 → 570.1 px on the contiguous f91–f93 run, the only window accepted without the override.
- **Solved and gated on that window:** a fresh clip001 copy differing only in those three boxes ran `exmr_preprocess` → `exmr_features` → `exmr` → `export`, 11m01s, every stage exit 0 (`out/stage_runs/cliptight3_chain.log`):

  | | baseline | contiguous f91–f93 |
  |---|---|---|
  | G10 strike knee (observed 145.6°) | 109.3° | **109.9°** |
  | G10 reprojection median / p90 | 41.1 px / 6.8 %, 110.0 px | 41.2 px / 6.9 %, 109.0 px |
  | G4 joint continuity | **PASS** (worst 17.3°) | **FAIL** (Hips 157.6° at f94→95) |

  Contiguity does not rescue the mechanism: at f91–f93 MediaPipe returns only track 1 (hip x≈345 px, the opponent) and has stopped returning the attacker (track 0, hip x≈783 px at f81), so the tool follows the only mask and moves the box from x 418–1270 onto the other man, 645 px away; at f94 it returns to the union box and the solver turns that step into the jump. **Do not crop clip001 with MediaPipe masks, contiguous window included.**
- **Identity guard, then track identity:** the tool refuses a mask that is not the performer, keeps the tracked box, and does not advance its "previous chosen mask" reference on a rejection, so selection cannot drift onto the other man and stay there. `--pose` gives identity: masks are labelled `fNNNN_pP.png` by pose entry `P`, whose MediaPipe `track` id is stable across the take, and a track is followed only when its hip image lies inside the tracked box on *every* frame the sidecar reports it (one frame proves nothing while the box is the union). On clip001 that is tracks **0 and 2** (100 % of frames inside) against the opponent's **track 1 at 7 %**; `--track 0,2` names ids by hand. Without `--pose` it falls back to the box-overlap floor `--min-overlap` (0.45), which separates the same two populations here (performer 0.62–0.91, opponent 0.00–0.35) but is only a proxy; `--min-overlap 0 --allow-scattered` reproduces both historical takes byte for byte.
- **Result: both windows refuse.** f70–130 exits 1 with *"mask is another track: 17, no tighter: 44"*, f91–93 exits 1 with *"mask is another track: 3"*, neither writes a file; without `--pose` the same windows refuse through the floor (*"mask not the performer: 17"* / *": 3"*). The f91–f93 crop that scored G10 109.9° / G4 FAIL 157.6° was the opponent, so `clip001_tight_contig.npz` survives only as evidence: no window in this clip tightens a real performer mask, and the take stays on tracked boxes until a method with instance identity exists.
- **Checked against two more takes** (the floor was calibrated on clip001's detector-tight boxes):

  | take | frames | masks | identity rejections | other refusals |
  |---|---|---|---|---|
  | synth | 51 | 43 | **0** | 8 no mask (f18–20, f25–27, f29, f30), 43 no tighter |
  | pan163 | 163 | 188 | **50** | 5 no mask, 108 no tighter |

  **synth:** the floor never fires (mask scores 0.60–0.91, median 0.79, on all 43 frames) and the tool refuses only because no mask is tighter than a truth-projected box. **pan163:** boxes drift (smallest 26x84 px) and on 28 of the 50 rejected frames the tracked box holds no pose, so the guard's premise is false rather than the mask being an intruder; of the other 22, 15 (f52–f66) carried the box's own subject at 0.51–0.87 but `previous` had latched onto the opponent's `p0` (selection, not the floor), and 7 (f3, f41, f42, f47, f104, f127, f128) are the performer's own silhouette under the floor at 0.44, 0.34, 0.34, 0.44, 0.38, 0.33, 0.00 (f41/f42 both men in one 423 px mask, f127/f128 landing fragments). So 0.45 is safe on a single body with detector-tight boxes and right about clip001, but not a cross-take constant: a real performer mask on a loose flow-tracked box scores 0.33–0.44, overlapping the clip001 opponent's 0.27–0.34, and pose-track identity separates them. Refused runs write the `--json` report (`out/stage_runs/pan163_guard.json`, `synth_guard.json`).
- **Re-verify:** `tools/tight_crop.py --npz _rgbmocap/.linux-spike/clip001/exmr/tracking.npz --masks out/stage_runs/clip001_masks --pose out/stage_runs/clip001_pose.json --out <probe> --frames 70-130` -> exit 1, *"mask is another track: 17, no tighter: 44"*, no npz (without `--pose`: *"mask not the performer: 17, no tighter: 44"*); the same at `--frames 91-93` -> exit 1, *"mask is another track: 3"* (*": 3"* without `--pose`); with `--min-overlap 0 --allow-scattered --frames 70-130` -> exit 0, 6 of 61 tightened, arrays identical to `out/stage_runs/clip001_tight.npz`.

### 2026-11-20 — QA corrections after the second review

§7 notes for the `_rgbmocap/` edits below, plus the status of each QA item.

- **Criterion 1 (launch) met through a launcher, not `python3 _rgbmocap/app.py`.** PySide6 was never missing: **6.8.3 and cv2 4.10.0 are in `_rgbmocap/runtime/bin/python` (3.10.21)**; the system `python3` is 3.14 and PEP 668-managed, so it can never import them, and no install was needed or made. New `./rgbomap` (approved A-05) delegates to `tools/launch_mocap.sh`, the only script that selects the frozen runtime, sets `RGB_MOCAP_MANAGED=1`, runs from `_rgbmocap/` and writes `out/mocap_gui.log` — one launch contract, not two. Re-verify: `./rgbomap --help` exits 0, and `_rgbmocap/runtime/bin/python tools/gui_probe.py` reports `menus_present / menus_populated / widgets_present / view_actions_present / launcher_interpreter: true`.
- **gui_probe false pass — three defects, fixed:**

  | Defect | Effect | Fix |
  |---|---|---|
  | ran itself under the app runtime and never compared | passed while the documented launch could not start | new check `launcher_interpreter` (and `differs_from_launcher`); records `interpreter`, `launch_command` |
  | recorded `view_actions` but never asserted it | an empty View menu passed | new check `view_actions_present` |
  | held `action.menu()` only in a local | PySide may own that wrapper, so dropping it **deleted the QMenu and its QActions**; the probe corrupted the window it measured | menus held in `held_menus` for the window's life |

  Every check is now in `passed`, so the exit code cannot be 0 with a failing check; run it without a pipe (`tools/gui_probe.py; echo $?`).
- **D24 — OPEN, automated reproducer.** `busy` clears, but the rest of the stage-completion handler can die, so an unattended run cannot certify success: `QT_QPA_PLATFORM=offscreen _rgbmocap/runtime/bin/python tools/gui_probe.py` -> status "incomplete", exit 1, `busy_clears true`, `completion_completes false`, `threads_stopped true`, `completion_error: RuntimeError: Internal C++ object (PySide6.QtGui.QAction) already deleted` at `_rgbmocap/mocap/gui.py:537` (`update_readiness -> self.export_action.setText(...)`). `next_job()` reaches `refresh_results()` → `update_readiness()` with the File menu QActions already invalid, and the exception aborts the rest of the update (status text, progress, `task_state.finish`); `update_readiness()` on a fresh window succeeds and all six File/View/Help actions are valid after `MainWindow(None)`, so the invalidation is in the completion path. Kept while narrowing (neither closes D24): `workspace_ui.py` keeps `w.file_menu` / `w.view_menu` / `w.help_menu`; `gui.py:update_readiness` tolerates a destroyed `export_preview_action`. Next: find what invalidates `w.export_action` between `next_job()` entry and line 1418 (Qt ownership of the File menu leads), then require `completion_completes: true`.
- **D25 — root cause and fix.** `mocap/worker.py:216` refuses `pva` for ExMR **by design** ("This stage is not compatible with ExMR. Its original prediction has been preserved."); the UI should have refused first. `analysis_stages()` read only `pipeline.model`, and a **workspace** `project.json` carries `active_model` and no `pipeline` block, so it fell back to the model combo (GVHMR by default) and submitted `track` + `pva` to an ExMR project — `projects/user-test/exmr/pva_error.log` is that refusal. Fix (`gui.py:analysis_stages`): `pipeline.model` → `active_model` → combo. Re-verify: `QT_QPA_PLATFORM=offscreen _rgbmocap/runtime/bin/python -c` building `MainWindow(None)`, setting `w.project=Path('_rgbmocap/projects/user-test').resolve()` and printing `w.analysis_stages()` -> `(None, '2D analysis keypoints are the GVHMR step. ExMR estimates its own 2D points inside Reconstruct 3D, so nothing was submitted.')`.
- **D28 — resolved on Linux, recorded in the lock.** The frozen install cannot equal `installer/runtime-lock.json` here: every wheel in the lock is `win_amd64`, uv publishes no `cpython-3.10.22` Linux build, and ROCm 7.1's oldest torch is 2.10.0. Both substitutions are written down — `platform_overrides.linux` (3.10.22 → 3.10.21, torch/torchvision 2.10.0+rocm7.1) with the reason, and `activate()` accepting a **patch-level** Python difference on Linux only (major.minor and every pinned package stay exact). Re-verify: `cd _rgbmocap && ./runtime/bin/python -c "import sys;sys.path.insert(0,'.'); from mocap.runtime_registry import activate; print(activate('.','flow'))"` -> `{'profile': 'flow', 'packages': {'torch': '2.10.0+rocm7.1', 'numpy': '1.26.4', ...}}`, which used to fail with *Unexpected Python version for flow*.
- **clip001 identity window (f83–f93).** `tight_crop.py --pose … --frames 83-93 --json out/stage_runs/clip001_identity_f83_93.json` -> refusing to write: *no usable crop (mask is another track: 9, no tighter: 2)*. 9 of the 11 frames carry another track's mask, confirming `track_score`'s `f83..f93 person 1`; the take is tracking evidence only with that window stated.
- **Strike-leg failure — one defect, one owner.** D30, G10's knee row and S1's conclusion are the same defect, in the crop/lift path, not the solver's knee model. Evidence, instruments and the fix proposal are in `docs/FLEXION_DIAGNOSIS.md`, where the pass conditions are registered. G10's knee check must stop comparing the export to MediaPipe's *world* angle (a second 3D lift) and use the scale-free pair instead: the apparent knee of the export reprojected through one affine camera, and the projected/measured limb-length ratios. The crop half is fixed and wired (*Crop and measured focal* below) and the take re-solved with it — reprojection 17.7 % → 10.1 %, limb ratios into tolerance, strike knee 129.8° → 139.5° — with both curve rows still failing: what is left is the lift.
- **User report: skeleton leaves the actor from f81** (`_rgbmocap/projects/user-test`, ExMR take `000000000_000000163`) — a placement/scale error, not a per-frame jump: `runtime_exmr/bin/python ../tools/root_drift.py --project …/person_0002/takes/000000000_000000163 --json out/stage_runs/user_test_drift.json` -> `step_max_m 0.064 at f81->f82; net 1.5011 m; ratio 0.4; xz_extent [1.934, 0.91]`. The root walks 1.50 m net sideways (0.9 m between f77 and f92) while the performer kicks roughly in place, and in image space the skeleton covers 822 px against the actor's 327 px over f81–f95 — 2.5x the travel. That is D11 made visible: ExMR's world XZ is not registered to the footage and placement applies one rigid transform to the whole take. The correction belongs in placement (anchor the root to the tracked hip per frame, or reject world XZ and place from camera space), not in the solver — **implemented 2026-11-20**, see D11.

**Crop and measured focal — the assumption is gone from every cropping stage.**

| file | change | why |
|---|---|---|
| `mocap/silhouette.py` | new: `mask_box`, `landmark_box`, `padded`, `fit_boxes`, `sources_from_masks`, `sources_from_pose`, `find_source`, `project_boxes` | the box a model is *shown* should be the performer's silhouette, not the detector rectangle |
| `mocap/calibration.py` | new: `focal(width, height, project)` with `focal_source` provenance | a measured intrinsics file should win over `hypot(w, h)` |
| `mocap/exmr_backend.py` | preprocess reads `project_boxes(project)` before cutting ExMR's Sapiens2 crop | the crop is the input, not a post-process |
| `mocap/flow_backend.py` | `_features` reads `project_boxes` and `measured_focal` | FlowHMR's SAM crop and intrinsics |
| `mocap/engines.py` | `track` writes `focal_source` into `tracking.npz` / `camera.pt`; its features stage reads `project_boxes` | | 
| `mocap/flow_camera.py` | `static_camera` takes the focal from `calibration.focal` (policy version 2) | | 

Measured on the delivered take (`flow163`) against the estimators' own x1.25 rectangle, over the left (strike) leg's knee, ankle and toe:

| box | frames with a leg landmark outside | worst margin |
|---|---|---|
| detector box (before) | **22 / 151** | **-307.6 px** |
| silhouette box (after) | **0 / 151** | **+16.1 px** |
| detector box today, after the 2026-11-20 re-track | 2 / 151 | -151.3 px |

151 of the 163 boxes were rebuilt; the 12 without a pose entry keep the detector box, which `silhouette_crop.json` records. On `clip001` the mask source rebuilds per track from `fNNNN_pP.png`: **273/274** boxes for track 0 (area x1.367), **164/274** for track 1 (x1.181); the earlier "all 274, x1.50" figure was a selection bug fixed in that review (retracted). That take's detector boxes already contained the leg (0/81 knee, 0/80 ankle), which is why it is the control for the lift stage.

Focal, proven on a synthetic board the estimator never saw: `--focal 1100` clip -> `fx` **1100.1 px** (0.01 % high, 23 views, rms 0.14 px, `pass: true`); `focal()` answers 1100.08 for 1280x720, 1650.12 ("scaled x1.500") for 1920x1080, and **refuses** 960x720 (aspect change) by falling back to `hypot(w, h)` with the mismatch named in the source string. No filmed board exists here, so no real take has measured intrinsics: `out/calibration.json` is deliberately absent and every delivered number rides on the default.

Re-solved on `flow163` (2026-11-20) with the crop in place — `track` 60.6 s, `flow_camera` 0.08 s (static, VGGT skipped), `flow_features` 269.9 s, `flowhmr` 36.7 s, `flow_export` 10.3 s, every stage exit 0 — `pose.json` beside `tracking.npz` (`silhouette_crop.json`: 155 of 163 boxes rebuilt, 8 kept, median area x0.92). The focal plumbing had nothing to use: `focal_source` reads `hypot(width, height): no calibration.json found` (fx 1468.6). Gated against the same project's pre-crop deliverable (both with `--pose out/stage_runs/flow163_pose.json`):

| G10 measure | before | after | threshold |
|---|---|---|---|
| knee curve RMS | 31.1° | **23.8°** | <= 15° — FAIL |
| apparent knee RMS | 23.3° | **28.1°** | <= 15° — FAIL |
| reprojection median / p90 | 62.6 px / 17.7 %, 152.0 px | **35.0 px / 10.1 %**, 136.6 px | <= 20 % / <= 70 % — PASS |
| limb-ratio median thigh / shin | 0.918 / 0.973 | **0.995 / 1.078** | 1.00 ± 0.10 — PASS |
| strike knee at contact f109 (145.6° observed) | 129.8° | **139.5°** | within 20° — PASS |
| thigh ratio at contact | 0.30 | 0.50 | — |
Full gate: 5 passed, 1 failed (G10), 4 blocked (G6/G7 no `--blend`/`--o3de-frames`, G8 no `--repeat`,
G9 no `manifest.json`). G5 passes: root height 0.896–1.002 m, travel 35.3 mm mean / 95.9 mm max per frame.

Cache note: `silhouette.source_identity()` is part of the identity of `flow_features` and of every ExMR
stage, because a stage that crops from the silhouette must be invalidated when it changes (masks/`pose.json`
were not among those stages' inputs, so the crop was invisible to the cache). Side effect: the existing
cached stages re-run once.

```bash
# flow163 re-solve and the G10 rows
cd _rgbmocap && P="$PWD/.linux-spike/flow163/flowhmr" && export RGB_MOCAP_FLOW_INTERVAL=-1
for s in track flow_camera flow_features flowhmr flow_export; do ./runtime/bin/python -I -X utf8 worker_boot.py $s --project "$P" --result initial --force || break; done
cd .. && D=out/stage_runs/flow163_silhouette && mkdir -p "$D"
cp _rgbmocap/.linux-spike/flow163/flowhmr/motion.bvh "$D/flow163_silhouette.bvh"
blender -b --factory-startup --python tools/bvh_to_fbx.py -- --bvh "$D/flow163_silhouette.bvh" --out "$D/flow163_silhouette.fbx" --fps 30
.venv-pose/bin/python tools/acceptance_gate.py --export "$D" --pose out/stage_runs/flow163_pose.json --json out/stage_runs/gate_flow163_silhouette.json
# -> knee curve 23.8 > 15, apparent knee 28.1 > 15 (FAIL); reprojection 35.0 px / 10.1 % (PASS)

# boxes and focal
.venv-pose/bin/python tools/silhouette_boxes.py --npz _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz --pose out/stage_runs/flow163_pose.json --track 0 --out out/stage_runs/tracking_flow163_silhouette.npz --json out/stage_runs/silhouette_flow163.json
# -> 151/163 rebuilt; leg landmark outside the 1.25x crop: 22/151 before, 0/151 after; worst margin -307.6 px -> 16.1 px
.venv-pose/bin/python tools/make_calibration_clip.py --truth out/stage_runs/calibration_truth.json --focal 1100 --out out/stage_runs/calibration_synth.mp4 --check out/stage_runs/calibration_synth.json
# -> pass: true, fx 1100.1 against 1100.0, error_pct 0.01
RGBMOCAP_CALIBRATION=out/stage_runs/calibration_synth.json .venv-pose/bin/python -c "import sys; sys.path.insert(0,'_rgbmocap'); from mocap.calibration import focal; print(focal(1920,1080), focal(960,720))"
# -> (1650.12, '... scaled x1.500 to 1920x1080 ...') (1200.0, 'hypot(width, height): ... this take is 960x720')
```

Nothing is passed on the command line: a project with `masks/` (or `silhouette_masks/`) or a `pose.json`
beside `tracking.npz` gets silhouette boxes, and a `calibration.json` beside the take, in its people group,
named by `$RGBMOCAP_CALIBRATION`, or in `out/` replaces the default. Each run records which it used
(`silhouette_crop.json`, `focal_source` in `tracking.npz` / `camera.pt`), so a delivered take can be audited
without re-running it.

### D11 — per-frame hip anchoring wired into placement

- **Files and why there.** `mocap/root_anchor.py`: `offsets()` is the per-frame solve and returns the world shift as an `(frames, 3)` offset, so a caller holding SMPL-X parameters adds it to `transl` instead of editing joints; the shift is relative to frame 0, where the paired camera pins the take; `take_world_to_camera()` derives the transform the scene stage will write. `mocap/exmr_backend.py`: the `exmr` stage calls both straight after the vertical placement, adds the shift to `smplx_global['transl']` and writes `exmr_anchor.json` into the take. It runs in `exmr` because `scene_camera.json` (`world_to_camera`) arrives after `exmr`, so the transform is derived from exactly that stage's inputs: the take's own `smpl_params_global` / `smpl_params_incam`, the SMPL-X pelvis for its betas, and the scene alignment in `exmr_camera_sources.json`. Against the file the scene stage writes: **max abs difference 1.1e-16**, reproducing the take's 95.65 px pelvis-vs-hip error bit for bit.
- **Measured on the user-test take** (`exmr --force` 47.4 s exit 0, then `scene_camera` and `export` exit 0; anchored 163/163 frames, 0 rejected, median shift 288 mm, max 953 mm):

  | measure | before | delivered now |
  |---|---|---|
  | pelvis vs tracked hip, RMS (delivered camera) | 95.65 px | **12.29 px** |
  | root path / net | 3.749 / 1.501 m | **6.060 / 1.785 m** |
  | max step | 0.064 m (f81→f82) | 0.1595 m (f95→f96) |
  | XZ extent | [1.934, 0.910] | [2.938, 0.912] |
  | `motion.bvh` Hips XZ | — | path 6.060 m, net 1.785 m, extent [2.938, 0.912] |

- **Reading.** Path and extent grow while the image error falls: the root now follows the box centre, which moves 687 px (≈2.8 m at this depth), so the old 1.50 m net was under-moving the body. The new largest step is the tracker's own 40.3 px there (≈4.9 m/s at 30 fps), not the 5-frame filter. The **camera is unchanged (2.9e-6)** because the shift is relative to frame 0, which `scene_camera.paired_camera` pins the transform to; the residual 12.29 px is that frame-0 camera/root disagreement, and removing it needs `smplx_incam`.
- **Re-verify:** `cd _rgbmocap`, `worker_progress exmr --force` on `projects/user-test/exmr/people/*/person_0002/takes/000000000_000000163`, `./runtime/bin/python -X utf8 -m mocap.scene_camera "$PWD/projects/user-test/exmr"`, `worker_progress export --force`, then `../tools/root_drift.py --project "$T" --json ../out/stage_runs/user_test_drift_after.json` -> `exmr_anchor.json` applied 163/163, gauge_frame 0, image error 95.65 -> 12.29 px; root_drift path 6.060 m, net 1.785 m, step_max 0.1595 at f95->f96, xz_extent [2.938, 0.912]. Pre-change artifacts in `out/stage_runs/user_test_before_anchor/` with `user_test_drift_{before,after}.json`.
- **Item 10 closed, 2026-11-20 — the f95→f96 step is real movement.** Re-exported (`export --force`, 23.2 s, exit 0); the BVH is **byte-identical** (`sha256 8986f526…`), so the delivered file already carried the anchor. Gate (`out/stage_runs/user_test_take/`, `out/stage_runs/gate_user_test_take.json`):

  | row | verdict |
  |---|---|
  | G4 | **PASS** — worst consecutive delta 18.0° (LeftLeg @95), limit 90° |
  | G5 | **PASS** — height 0.898–0.991 m, travel 51.0 / 189.8 mm mean / max |
  | G11 | **PASS** — 160/163 observed, box height 377 px, worst step 43 px, hip 68 px inside at p95 |
  | G10 | **FAIL** — knee curve 24.6°, apparent knee 23.1°, reprojection 38.2 px (11.2 %), p90 105.9 px; left knee at contact f109 130.4° vs 145.6° |
  | G12 G6 G7 G8 G9 | BLOCKED — one BVH, and no `--blend` / `--o3d-frames` / `--repeat` / manifest |

  6 passed, 1 failed, 5 blocked: the step does not fail the gate, and G4's earlier "not re-run" is now run.
- **The step is real; the box centre overstates it by about a quarter** — 0.1616 m in 3D at f95→f96, of which 0.1595 is the XZ component in `root_drift`:

  | what | f95 | f96 | step |
  |---|---|---|---|
  | silhouette box centre — what the anchor follows | 730.7, 438.2 | 770.9, 429.9 | **41.1 px** |
  | MediaPipe pelvis (23/24 mean) | 707.4, 431.2 | 724.9, 407.4 | **29.5 px** |
  | box width / height | 236 / 504 px | 282 / 505 px | +46 / +1 px |

  The pelvis moves ≈0.117 m here (29.5 px x 5.85 m / 1468.6), ≈3.5 m/s, inside the footage: the nine frames around it move the root 0.045–0.170 m each, and **five other steps in the take are larger** (max 0.1898 m at f104→f105, the number G5 scores). The remaining ≈0.045 m is the *box* widening 46 px as the kicking leg extends, dragging the centre past the pelvis: the anchor places the root on the silhouette centre, not a hip. Not a tracking glitch: no dropout, switch or border clamp, pose continuous (worst bone step 18 deg against 90), and source frames 154–165 (50 fps, take frames 92–99) in `out/stage_runs/user_test_strip/f154_165.png` show one continuous dropkick reaction, no cut. A hip landmark in `root_anchor.offsets` would remove the inflation; G5 passes at 189.8 of its 200 mm/frame budget.

#### Review pass, 2026-11-20

- Removed the second placement path (`root_anchor.anchor`, `camera_to_world`, `apply`, `anchor_world`, the `depth_policy` knob, `tools/root_anchor.py --depth` / `--results`): nothing delivered read it, and it read 27.29 → 5.08 px against the delivered 95.65 → 12.29 px, so its "before" was not comparable. The tool calls `offsets` with the take's own `scene_camera.json` (95.65 → 12.29 px, drift 3.749 → 6.060 m); its npz holds `joints_global` only.
- Removed unused `calibration.describe` / `load` / `candidates`, the `at_target_resolution` branch (its value is the string `"1280x720"`, so it could never fire), the `focal` / `camera_matrix` / `image_size_px` / `size` aliases and the width/height fallback. `focal()` reads what `calibrate_focal.py` writes (`K`, `image_size`) plus a hand-written `fx`; unchanged: 1100.08 native, 1650.12 scaled x1.500, 960x720 refused, no file -> `hypot`.
- Removed `LEG`, unused `min_area` / `min_visibility`, the K-less guard in `project_boxes`, the aspect sentence in its docstring and the mask-based sizing branch in `tools/silhouette_boxes.py` with its `0/0` containment report (a masks-only run printed "0 before, 0 after", which reads like a pass; it now says the containment was not measured).
- Behaviour fix: `sources_from_masks` selected a track with `f"_{track}" in path.stem`, which never matches `fNNNN_pP.png`, so the fallback used every file in the directory in sorted order and paired masks with the wrong frames and performer. Selection and placement are now by the frame number in the name (`f(\d+)`), a frame with no file keeps its detector box, and a two-person directory with no `track` is refused. That is what makes the `clip001` row 273/274 and 164/274 instead of "all 274".
- Re-verify: `py_compile` on all five files; `tools/root_anchor.py`, `tools/silhouette_boxes.py` (pose and mask sources), `silhouette.project_boxes()` on `flow163` (155/163, same boxes as before, byte-identical npz) and the focal lookup re-run after the edits.

### 2026-11-20 — handoff: receipts, gate rows and the clip001 re-solve

### What changed in `_rgbmocap/`

| file | change | why |
| --- | --- | --- |
| `mocap/calibration.py` | new `source_identity(project)`: sha256 of the calibration the take would use, else `default:hypot` | no stage receipt referenced `calibration.json`, so a measured board was invisible to every cached stage |
| `mocap/worker.py` | every generic stage identity carries `identity['focal']` | `track` writes `K` into `tracking.npz`; without it a calibration change did not invalidate the stage |
| `mocap/exmr_backend.py` | `focal=focal_identity(project)` in every ExMR stage identity | all three stages project through the take's focal |
| `mocap/flow_backend.py` | `files['focal']` for `flow_camera`, `flow_features`, `flow_export`; the `flow_camera` branch rebuilds `files`, so the key is added inside it | the first coverage run read 4/5: every other stage moved, `flow_camera` did not |
| `mocap/silhouette.py` | `DEFAULT_PAD` reads `RGB_MOCAP_CROP_PAD` (default 0.05 unchanged) | pad tunable per run without editing the module |

Receipts written before this change cannot prove crop or focal; `tools/provenance.py` says `focal missing,
crop missing`. Re-running a stage rewrites its receipt with both keys. Re-verify: `tools/identity_coverage.py`
-> 5/5.

### New gate rows

- **G11 — did the tracked box follow one performer?** Reports border-pinned short runs (D12 signature: 9 frames at x=1280, box 430 -> 74 px), steps over half the frame, and hip-to-box distance at p95 against half the median box height. The tolerance keeps a tight box (legitimately 20–70 px off the hip) from reading as a lost performer.
- **G12 — do one take's exports agree on scale?** `clip001` root paths: `motion.bvh` 1563.6 m vs `initial_motion.bvh` 15.6 m — 100x. `flow163` agrees at 6.0 m and the delivered set within 1.18x, so this is a per-export defect, not a unit policy. It is now a failing row.

### clip001 re-solved with the corrected crop (164/274 masks, track 1)

274 frames, ~11 min, `exmr_preprocess` -> `exmr_features` -> `exmr` -> `export`:

| measurement | delivered clip001 | re-solved, track-1 masks |
| --- | --- | --- |
| knee curve RMS (G10) | 21.9° | 17.6° (still > 15) |
| apparent knee | 21.9°, FAIL | PASS |
| left knee at contact f80 | 109.3° (36.3 short) | 137.3° (8.3 short) |
| projected thigh / shin | 0.84 / 0.85 | 0.85 / 0.88 (±0.10, still outside) |
| reprojection median | — | 48.2 px (8.2 %), p90 144.9 px |
| G4 / G11 | not evaluated | FAIL `Hips jumps 170.9 deg between frames 71 and 72`; hip 509 px outside the box at p95 (tolerance 322) |

The crop fix moves every row the right way; the rows that still fail point at the D12 tracking window
(f60–72), not the 3D lift. Any G10 number quoted for `clip001` measures a take whose box left the performer
for nine frames.

### Measurements that closed a question

- **The focal is not identifiable from this take.** `tools/focal_check.py` re-solves the camera per frame (free 6-dof PnP) at 18 focal lengths: 48.3 ± 0.05 px across `fx` 900–2600, a 1.6 % span, no interior minimum. Do not quote the 2300 px argmin; the checkerboard capture is the only route.
- **Depth is already image-consistent.** `tools/silhouette_depth.py`: log-log r = 0.881, 0.194 m unexplained = 18 % of the solver's 1.09 m span. A silhouette-depth correction could buy ~0.19 m; the take-wide 12.29 px anchoring residual is a constant offset, not a depth-scale error.
- **The crop pad has headroom.** With the 1.25 estimator enlargement the leg landmarks stay inside the model rectangle at pad 0.05 (worst +16.1 px), 0.02 (+12.9 px) and 0.0 (+10.7 px); the box shrinks x0.920 -> x0.823 -> x0.761 of the detector area. Default unchanged.

### Results of the last three experiments

- **Determinism:** `tools/determinism.py --stage export --project .linux-spike/clip001/exmr --runs 2` -> DETERMINISTIC (`motion.bvh` same sha256 after two forced runs); with that run supplied, G8 PASS (`--repeat out/stage_runs/clip001_repeat`).
- **Crop pad 0.02 vs 0.05** on the same re-solved take: knee curve 23.8° -> 23.6°, apparent 28.1° -> 27.4°, contact knee 139.5° -> 134.3°, reprojection 35.0 -> 37.7 px. Three of four rows flat or worse, so the 5 % padding stays.
- **Identity coverage** is 5/5 after the `flow_camera` branch fix; the tool caught its own gap.

### Determinism on the flow stages (2026-11-20)

`tools/determinism.py` now compares flow stages: `flow_features` -> `flow_tokens.pt`, `flow_placement.json`,
`?flow_hand_boxes.npy`; `flowhmr` -> `hmr4d_results.pt`, `flow_prediction.pt`, `flow_world.json`;
`flow_export` -> `motion.bvh`, `initial_motion.bvh`, `initial_joints.npz`, `initial_mixamo.json`,
`initial_flow-*-{rig,rig-joints,reference}.npy`.

- `.npy` (memmap) and bare-tensor `.pt` readers: `flow_tokens.pt` is one tensor, not a dict; the rig artefacts are `.npy`.
- Glob entries compared by pattern: `flow_export.py` stamps every generation with a fresh `uuid4().hex[:12]`, so two runs share no filename.
- `?` optional entries: `flow_hand_boxes.npy` exists only with HaMeR.
- `[bytes, mtime_ns]` pairs are not digested: `flow_world.json` and `initial_mixamo.json` record input stats, and an mtime always moves.

**Launcher.** Flow stages must run base `runtime/bin/python` through `worker_boot.py`, because the flow
packages live in the `runtime_flow/` overlay that `activate()` inserts. `-m mocap.worker_progress` on the
base runtime dies at `ModuleNotFoundError: braceexpand`; on `runtime_exmr`, `flowhmr` dies at `torchdiffeq`.
Resolving a venv's `bin/python` symlink runs base CPython with no site-packages (`No module named numpy`), so
the path is passed unresolved.

**Results** (`flow163`, two forced runs each): `flow_features` is **not** deterministic — token MAD 0.3011
across 94.4 % of values; `flowhmr` and `flow_export` are, the latter byte-identical. Re-extraction moved the
exported take 1.4 mm mean root distance, so the earlier gate numbers hold.

**Two follow-ups, neither fixed here:** `flow_camera_receipt.json` was the 07:54 one (only `root_input`), so
one `flow_camera --force` reissues it; `tools/provenance.py` read `flowhmr` as stale for `focal`/`crop` it
inherits through `flow_tokens.pt`. Both fixed the same day, below.

### Item 4: the reprojection refinement pass

`tools/reprojection_refine.py` — no `_rgbmocap/` file changed. Inputs: the take's BVH, the same take as FBX
(the gate reads joint positions from FBX through Blender), and the MediaPipe sidecar. Output: a BVH whose
root position channels carry the correction, every rotation token verbatim. The residual is the gate's:
`affine_camera`, `BODY_JOINTS`, `VISIBILITY_MIN` imported from `acceptance_gate.py`; `--expected-median`
proves the "before" figure equals G10's median (0.0 px on both takes).

Three traps, all measured:

1. Refitting the camera inside the solve loop is not neutral: the camera zooms out as frames slide, so the residual falls while the correction grows past the error it removes — 0.2 m mean per frame, 71 of 163 frames clamped. The camera is now the gate's own fit of the unrefined take and is held fixed.
2. A frame with no landmarks is not a zero correction: it is an unconstrained direction, amplified by the smoothness penalty (196 of 274 clip001 frames clamped). Only frames with >=3 landmarks are unknowns.
3. Iterating a smoothed step re-applies the smoother to its own output and worsens the residual (30.2 -> 33.8 px). Projection is affine in the position, so the penalised normal equations are solved once, exactly.

**Limits.** Per-frame rigid translation cannot change 3D joint angles, so G10's knee-curve row is identical
before and after by construction. The apparent-knee row moves only with the camera (0.8° clip001, 0.0°
flow163). A global body scale cannot be measured against G10 at all — one free affine camera absorbs it, so
the old "0.0 px over 0.94–1.06" table was removed as degeneracy; body scale is measured per frame about its
own root in `tools/perspective_scale.py`.

**Re-verify** (~2 min, no GPU):

```bash
.venv-pose/bin/python tools/reprojection_refine.py --bvh out/stage_runs/refine_flow163/before/flow163_refine.bvh --fbx out/stage_runs/refine_flow163/before/flow163_refine.fbx --pose out/stage_runs/flow163_pose.json --out /tmp/flow163_refined.bvh --expected-median 35.0 --apply-anyway
```

Expected: `cross_check.reproduced: true`, `reprojection.before.median_px: 35.0`, `translation.depth_change_m:
0.0176` (the 1 cm lift clamp moves the body on the axis the camera cannot see; `--max-lift-m 9` reports 0.0),
`translation.step_max_m` inside 0.20, `stiffness: 10.0`, `decision.worth_applying: false` — the BVH is
written only because `--apply-anyway` asked. The output is byte-identical to
`out/stage_runs/refine_flow163/after/flow163_refine.bvh` (`077a2cca…`, 346,533 B); the replaced stiffness-100
take is at `after_s100_unclamped/` (`40c9ba74…`, 346,531 B). Then
`blender -b --factory-startup --python tools/bvh_to_fbx.py -- --bvh /tmp/flow163_refined.bvh --out
/tmp/flow163_refined.fbx --fps 30` and gate the pair; the G10 median must land within ~0.5 px of the JSON
`after` figure.

### Review pass, 2026-11-20 — this round's tools and the two identity modules

No measured number changed: the six tools were re-run and diffed against earlier values, and the gate
ran on the same two exports.

`_rgbmocap/` changes:

| file | change | why |
| --- | --- | --- |
| `mocap/calibration.py` | `_paths` / `_entry` / `_measured` split out; `focal()` and `source_identity()` resolve through them; single-use `_resolution()` inlined | identity said `measured:<sha>` for any readable file, so missing `fx`, an `fx` of `"abc"` or non-object JSON marked stages measured while `focal()` used `hypot`; all four now read `default:hypot` in **both** functions, and a valid `K` gives `measured:a39be0317…` |
| `mocap/silhouette.py` | `mask > (0 if mask.dtype == bool else 0)` -> `mask > 0`; `sources_from_pose`'s dict-vs-list branch collapsed into one expression | the conditional had the same value on both arms; the branches differed only in where the candidate list comes from |

Tool changes:

| file | change | why |
| --- | --- | --- |
| `tools/identity_coverage.py` | prints "run this under an interpreter with torch" and exits 2 instead of raising; the two stage checkers share one loop over `(module, stages, flag)`; the focal test reads `inputs` (flow) or the top level (exmr) | its documented command failed: `flow_backend.identity()` imports torch, so `.venv-pose` gave a traceback; the 5/5 result came from the runtime interpreter. The old test searched the JSON text for `"focal"` |
| `tools/provenance.py` | `current_identities()` computed once and passed to `audit()`; one-element `RECEIPTS` tuple and the `ok` flag dropped | byte-identical output on flow163; its key-lookup bug surfaced later the same day |
| `tools/focal_check.py` | `<- default` marks the nearest row (was `abs(fx - default) < 144 px`, flagging two); unused `frames` return dropped | same curve, same minimum, one marker |
| `tools/silhouette_depth.py` | dropped a `scale` computed then overwritten; infinite drift prints `n/a` not `999%` | identical output: r 0.881, 0.194 m, 18 % |
| `tools/qa_table.py` | gate rows sorted numerically; focal row reads the sweep's `flat` / `interior_minimum` instead of guessing from `fx in (900, 2400)` | rows read G1, G10, G11, G12, G2…; sweep ends at 2600, so that tuple could never match an edge winner. Regenerated `qa_tables.md` prints *fx 2300 (flat: no focal preferred)* |
| `tools/test_mocap_units.py` | `bvh_root_lengths` uses `acceptance_gate.parse_bvh`; `check_focal` uses a `TemporaryDirectory`; `offsets()` unpacked instead of probed | ~25 lines of duplicate parser gone. **The fixture caught this pass's own mistake:** deleting the tuple branch failed `TypeError: tuple indices must be integers`; `offsets` returns `(offset, report)` on both paths |
| `tools/acceptance_gate.py` G11 | `worst_run` / `framed` removed; `--frame-width` branch merged into no-`K` | height was invented as `width*9/16`; now it is the boxes' own extent, identical for 1280x720, and the `K` path is unchanged |
| `tools/acceptance_gate.py` G12 | unused `select` parameter dropped | wiring it would turn every `--select` run into BLOCKED |

**Re-verify** (all six tools plus the gate; ~4 min, no GPU):

```bash
P=.venv-pose/bin/python
$P tools/test_mocap_units.py                       # 13 passed, 0 failed, 0 blocked
_rgbmocap/runtime/bin/python tools/identity_coverage.py --flow-project _rgbmocap/.linux-spike/flow163/flowhmr --exmr-project _rgbmocap/.linux-spike/clip001/exmr   # 5/5, exit 0
$P tools/provenance.py --project _rgbmocap/.linux-spike/flow163/flowhmr   # 3/3 STALE (unchanged)
$P tools/focal_check.py --project _rgbmocap/.linux-spike/flow163/flowhmr --pose out/stage_runs/flow163_pose.json --track 0   # 48.35 px at the default, flat
$P tools/silhouette_depth.py --project _rgbmocap/.linux-spike/flow163/flowhmr --pose out/stage_runs/flow163_pose.json --track 0   # r 0.881, 0.194 m
$P tools/qa_table.py --out out/stage_runs/qa_tables.md
$P tools/acceptance_gate.py --export out/mocap_delivery --select flowhmr --tracking _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz --pose out/stage_runs/flow163_pose.json   # 8/1/3, G11 and G12 as before
```

Diffed against the pre-review run: focal and depth JSONs byte-identical, provenance text identical, units 9/9
with `root offsets … off by 0.0000`, G11/G12 lines identical on the delivered export (8 passed / 1 failed / 3

blocked) and on `refine_clip001/before` (2/5/5). Only intended change: the two `qa_tables.md` lines above.

**Not done:** no stage was re-run, so every flow163 receipt predates this pass and reads STALE (`focal missing, crop missing`); identity strings change only for a take whose `calibration.json` is unreadable or has no usable `fx`, and no project here has one.

### Receipts re-run on flow163 (2026-11-20)

| stage | elapsed | exit | artefact |
| --- | --- | --- | --- |
| `flow_camera --force` | 0.08 s | 0 | `flow_camera.npz` unchanged (`1402fa6f…`); receipt now 1033 B with `inputs.focal = default:hypot` |
| `flowhmr --force` | 32.8 s | 0 | `hmr4d_results.pt` moved hash; `flow_world.json` moved (embedded `[bytes, mtime_ns]` stamps) |
| `flow_export --force` | 9.5 s | 0 | `motion.bvh` / `initial_motion.bvh` **byte-identical** (`b2dbe1df…`) |

`camera_interval` stayed `-1`, so the static path ran and VGGT was skipped; the camera object is unchanged (`flow_camera.npz` byte-identical). `flow_features` was **not** re-run: it is the one stage measured as not deterministic (token MAD 0.3011) and re-running it would move `flow_tokens.pt` and the numbers quoted for this take; its receipt already carried both identities (12:10).

**Tool change (`tools/provenance.py::audit()`, not `_rgbmocap/`)** — it now follows the indirection a receipt's inputs carry. Three defects, fixed in order: `flow_*` identities nest the field at
`identity.inputs.focal` while `exmr` keeps it at the top, and the audit read only the top; "this stage never records the key" was treated as staleness, false for `flowhmr` which inherits through the files it hashes;
keys were compared literally instead of following those files to the writing stage.

The audit now looks in the receipt itself and, failing that, walks its `inputs` to the receipts that wrote them (`flowhmr` -> `flow_tokens.pt` -> `flow_features`, `flow_camera.npz` -> `flow_camera`), breadth first. A value found upstream is reported as inherited; only a differing value is `stale`.

**Checked in both directions** (`out/stage_runs/provenance_flow163_after.json`):

| project identity | `flow_camera` | `flow_features` | `flowhmr` |
| --- | --- | --- | --- |
| as it stands | fresh | fresh | fresh — `crop via flow_features, focal via flow_camera` |
| focal replaced by a measured board | STALE `focal` | STALE `focal` | STALE `focal`, inherited |
| pose sidecar replaced (crop moved) | **fresh** | STALE `crop` | STALE `crop`, inherited |

`flow_camera` staying fresh when only the crop changes is the useful half: it does not read the silhouette, so the audit propagates exactly as far as the dependency does. The `exmr` layout still reads — `clip001/exmr` gives three receipts at `fresh  crop and focal match`.

**Consequence to keep:** the earlier "3/3 receipts STALE — focal missing, crop missing" reading was this bug, not a stale take. Re-judging the archived pre-run receipts with the fixed rule gives **fresh for all three**;
`flow_features`'s recorded `crop` and `focal` match the project exactly (`provenance_flow163_before.json` vs
`…_after.json`).

**Not done:** `out/mocap_delivery/flowhmr_dropkick.bvh` remained the Nov 15 take (`d25eb942…`, G10 62.6 px), not the crop re-solved `b2dbe1df…` (35.0 px); AGENTS §1 protects that folder, so replacing it is the owner's call.

Re-verify:

```bash
cd _rgbmocap
./runtime/bin/python -I -X utf8 worker_boot.py flow_camera --project "$PWD/.linux-spike/flow163/flowhmr" --result initial --force   # 0.08 s, static
cd ..
.venv-pose/bin/python tools/provenance.py --project _rgbmocap/.linux-spike/flow163/flowhmr --out out/stage_runs/provenance_flow163_after.json   # no STALE rows
```

### 2026-11-20 — the root anchor's hip source (`_rgbmocap/` note, §7)

Anchoring the user-test root to the tracked hip, as the f95→f96 step suggested, exposed a unit bug and a selection gap in `mocap/root_anchor.py`. Both fixed; the delivered take is unchanged.

| file | change | why |
| --- | --- | --- |
| `mocap/root_anchor.py` | `hip_pixels` scales a pose sidecar's landmark x by that sidecar's own `width`; reads the frame list from `frames`, `landmarks` or `people`; picks the pose track whose hips sit nearest the take's own boxes when no track is named; `_box_centre` and `_nearest_track` split out | a MediaPipe landmark x is normalised (0–1) and everything downstream is in pixels, so the target read 418 px instead of 107 px and the solve produced a 0.97 m step; the stage passed no track, so a two-performer sidecar anchored to whichever person the detector listed first; the app writes `landmarks` and QA's extractor `frames`, and only the second was read |

Re-verify:

```bash
./runtime_exmr/bin/python ../tools/root_anchor.py --project ../out/stage_runs/user_test_before_anchor --pose ../out/stage_runs/flow163_pose.json
./runtime_exmr/bin/python ../tools/root_anchor.py --project ../out/stage_runs/user_test_before_anchor
```

Expected: the first reports `hip source: pose landmarks 23/24, track 0` with the f95 target at **724.9 px** (a normalised 0.5664 reported as pixels was the defect); the second reports `hip source: box centre` at **770.9 px**, the source the delivered take uses, unchanged.

Not done, deliberately: no plausibility filter on the hip series. `docs/QA_REPORT.md` (same date) shows the sidecar's track-0 hip alternating between the two performers on frames 27–37 and jumping 368/432 px at f50–52 with visibility 1.0. Rejection by the take's box and by frame continuity dropped 3 and 55 frames and still left a 1.01 m step, so a filter would hide the defect rather than fix it. `drift_after.step_max_m` is the number that exposes it.

### G5's travel bound is a speed, and it is not scaled by take length or by motion (2026-11-20)

The anchored user-test take passes at 189.8 of a 200 mm/frame budget, and the motion spending it is the performer's own. Should the limit grow with take length or with motion? **Neither**; it is now stated in the units the check judges:

| | before | now |
| --- | --- | --- |
| constant | `TRAVEL_MAX = 0.2` m/frame | `TRAVEL_MAX_SPEED = 6.0` m/s |
| conversion | none | the take's own fps (`Frame Time`, else the manifest, else 30) |
| detail line | `travel 51.0/189.8 mm mean/max` | same plus `(5.7 m/s peak)` |
| stats | `travel_max_mm` | also `travel_max_m_per_s`, `fps` |

**Why the frame rate is the only thing it may scale with.** 0.2 m/frame is 6.0 m/s at 30 fps and 10.0 m/s at 50 fps, and the gate accepts both cadences (`CADENCES = [(271, 50.0), (163, 30.0)]`), so the same motion passed or failed on export cadence alone. At 30 fps every existing verdict is unchanged to the digit.

**Why not take length.** Speed is a property of a frame: 30 s of a slow walk has no faster frame than 3 s of it. A duration-scaled bound would let a long take teleport once and fail a short take of the same motion.

**Why not the take's own motion.** That scales the check by the quantity it exists to reject. **D32**: the delivery's grounding pop moves the root 0.424 m in one frame (12.73 m/s) and is a real placement defect; a budget derived from measured travel passes it by construction. The re-run shows D32 still failing, which is how the change is shown not to have weakened the row.

**Why 6.0 m/s.** The user-test take peaks at 5.70 m/s — 95 % of budget — and is a correctly placed struck body, so headroom is thin. But 6 m/s is about twice a sprinting pelvis's sustained speed and D32 sits at 12.73 m/s, so any higher bound admits one frame of exactly what the row catches. The hip-anchored take of the same clip, whose root teleports, sits at 30.31 m/s.

`tools/reprojection_refine.py` had its own copy of the number (`GATE_STEP_MAX_M = 0.20`); it now computes
`TRAVEL_MAX_SPEED / args.fps`.

Re-verify (the first must pass, the second must still fail on D32):

```bash
python3 tools/acceptance_gate.py --export out/stage_runs/user_test_take --select user_test
python3 tools/acceptance_gate.py --export out/mocap_delivery
```

Measured after the change: `user_test.bvh ... travel 51.0/189.8 mm mean/max (5.7 m/s peak)` -> **PASS**;
`exmr_dropkick.bvh: max root travel 0.424 m/frame at 30.0 fps = 12.73 m/s > 6.0 m/s` -> **FAIL** (D32, unchanged). Fixture `travel speed basis`: 5.4 m/s passes at 30 and 50 fps, 9.0 m/s fails at both, doubling the frame count changes nothing, D32's 12.73 m/s still fails — **17 passed, 0 failed, 0 blocked**.

### The export stage now records a receipt (2026-11-20)

**Asked:** the flow163 receipts could not prove which crop and focal produced the delivered take. **Measured first** (`out/stage_runs/provenance_flow163_before.json`): no receipt was stale — `flow_camera` *fresh, not recorded: crop*; `flow_features` matched both; `flowhmr` *fresh, crop via flow_features, focal via flow_camera*. What was missing: **`flow_export` had no receipt at all**.

**Root cause (`_rgbmocap/`, §7 note).** `flow_backend.run_stage` routes `flow_export` (and `rig`/`mesh`/
`export`) to `run_post`, which updates `project.json` and emits `complete` but never writes a receipt — while
`flow_backend.identity()` has defined a `flow_export` identity (`hmr4d_results.pt`, the take's focal, the export code hashes). The identity existed; nothing recorded it.

**Change.** `run_post` stamps `flow_export_receipt.json` with `identity(project,'flow_export')` and `outputs` for whichever of `motion.bvh`, `export.json`, `initial_motion.bvh`, `initial_mesh.json`,
`initial_joints.npz` exist. Documentary only: no `*_current` check reads it, and it carries `cache: false`.
`rig`, `mesh` and `export` are aliases into the same `run_post`, so they write it too (verified:
`worker_boot.py rig` produced it).

**Failure modes (review, 2026-11-20).** The stamp runs after a successful export, so it skips rather than raises: no `motion.bvh` -> an `info` line and no receipt; an identity that cannot be built -> caught, logged, skipped. Removing the guard makes the unit fixture fail with `exited 1: KeyError: 'frames'`.

**Not changed.** `flow_camera` still says *not recorded: crop*, correctly: it reads `input.mp4` alone and has no crop input. Downstream stages resolve the crop through `flow_features`.

**Verified.** Re-running the four flow stages: `flow_camera`, `flow_features`, `flowhmr` all `cached: true,
elapsed 0`; `flow_export` recomputed in 0.04 s with `motion.bvh` and `export.json` byte-identical
(`b2dbe1dfaa0dce03` / `bd966ac01a48c8fc`). `tools/provenance.py` audits four receipts, all fresh:

```
flow_camera_receipt.json     fresh  not recorded: crop
flow_export_receipt.json     fresh  crop via flow_features
flow_features_receipt.json   fresh  crop and focal match
flowhmr_receipt.json         fresh  crop via flow_features, focal via flow_camera
```

Negative test, on a copy: `touch pose.json` turns `flow_export` STALE crop, with `flow_features` and
`flowhmr` stale on the same key, while the untouched copy stays fresh.

**Gap closed the same day (owner authorized).** The delivered `out/mocap_delivery/flowhmr_dropkick.bvh` was
`d25eb942` (346,104 B) while the project's `motion.bvh` is `b2dbe1df` (346,535 B) — every `OFFSET` in the header differed, so a different solve, not a rename. The pair was replaced from the project take and its FBX regenerated; the delivery BVH now hashes `b2dbe1df…`, the `motion.bvh` entry in
`flow_export_receipt.json`. G10 on the replaced take: **35.0 px** (was 62.6) and strike knee **139.6°** (was 130.4°).

**Test coverage.** The stamping block moved into `flow_backend.stamp_export_receipt(project)`, called once by
`run_post`, so `tools/test_mocap_units.py` exercises the writer that ships. Fixture `flow_export receipt`:
temp take built from the identity's own inputs, stamped through the app runtime, audited — fresh, then **STALE crop** after `pose.json` changes, `flow_camera` still fresh. `.venv-pose/bin/python
tools/test_mocap_units.py` -> **23 passed, 0 failed, 0 blocked**. The FBX has no receipt of its own (a Blender
conversion by `tools/bvh_to_fbx.py`); its hash is in `manifest.json`.

Re-verify:

```bash
cd _rgbmocap && ./runtime/bin/python -I -X utf8 worker_boot.py flow_export --project "$PWD/.linux-spike/flow163/flowhmr" --result initial
cd .. && .venv-pose/bin/python tools/provenance.py --project _rgbmocap/.linux-spike/flow163/flowhmr --out out/stage_runs/provenance_flow163.json
```

### D11 follow-up — root anchor fresh-eyes cut (2026-11-21)

Priority unchanged: take keypoints -> pose sidecar -> box centre.

| file | change | why |
| --- | --- | --- |
| `mocap/root_anchor.py` | `_keypoint_hip_pixels` indexes the hip pair once, checks the point count, and masks the two confidences per frame; `hip_pixels` accepts only a dict sidecar with a usable width (a list sidecar already fell through to the box); `project` returns image x only; `offsets` drops the unused depth tuple | the pair loop re-zipped the same two values on every frame; the pose-list branch has no width so it could never reach the landmark path; both `project` callers discarded depth |
| `mocap/exmr_backend.py` | the anchored `transl` is built as `old + shift` instead of clone-then-in-place-add | same values, no mutation of the pre-anchor mapping |

Unchanged: the `KEYPOINT_HIPS` pair, the 0.30 confidence gate, the sidecar width refusal, the track choice, the 1 m rejection, the 5-frame filter, the frame-0 gauge.

**Evidence (exact).** Before the edit: the unanchored take's keypoints gave 163/163 targets (`take keypoints
11/12, median confidence 0.67`), the flow163 sidecar 151/163, the five-frame synthetic box take 4/5. After:
all three target arrays and notes compare equal, and the `offsets` report compares equal field for field —
`applied 163/163, corrected median/max 0.138 / 0.8303 m, rejected 0, image error 80.2 -> 3.82 px, direction
[-1.0, 0.0, -0.0059]`. The 163x3 offset array is bit-identical (`np.array_equal(..., equal_nan=True)`, max
diff 0.0). Artifacts: `out/stage_runs/root_anchor_review/{baseline.json,after.json,baseline_arrays.npz,
after_arrays.npz}`.

Re-verify:

```bash
_rgbmocap/runtime_exmr/bin/python -m py_compile _rgbmocap/mocap/root_anchor.py _rgbmocap/mocap/exmr_backend.py
.venv-pose/bin/python tools/test_mocap_units.py --json out/stage_runs/root_anchor_review/unit_checks.json
```

No stage was re-run: this is a behaviour-preserving refactor and the baseline/after comparison is the check.
New numpy-only fixture `hip pixels priority` locks the source order: keypoints win when present and match the 163-frame series, a width-bearing sidecar selects the track nearest the boxes (track 9 at 800 px), a width-0 sidecar falls back to the box centre (700 px); torch is a module stub. Suite: **31 passed / 0 failed / 0 blocked** (`out/stage_runs/root_anchor_review/unit_checks.json`). `hip_target` is historical; the 2026-11-20 review folded that dispatcher into `hip_pixels`.

### Q-02 (S2) — the gate pins one source, so a take solved from another clip is never judged against its own footage

- **Check / repro:** G1 and G3 of `tools/acceptance_gate.py`: `.venv-pose/bin/python tools/acceptance_gate.py --export out/stage_runs/refine_clip001/after --source "media/How to do the dropkick_001.mp4" --pose out/stage_runs/clip001_pose.json --tracking _rgbmocap/.linux-spike/clip001/exmr/tracking.npz`
- **Expected / actual:** G1 should validate the file named on the command line and G3 its frame count. G1
  compares against the pinned `media/dropkick_source.webm` (`h264 != vp9`, `273 != 271` frames, `9.242 !=
  5.441` s) and G3 against `5.420 s` from the same pinned clip; passing the webm instead, as
  `out/stage_runs/g10_final_clip` did, makes **G1 PASS** on a 274-frame take solved from a different clip.
- **S2** — the published `2 passed / 5 failed / 7 blocked` is not a valid certification; the take's timing was
  never checked. Evidence `/tmp/qa_clip_vp.log`, `out/stage_runs/g10_final_clip.{log,json}`. The take is 274 frames @ 30 fps = 9.133 s from a 274-frame mp4, so it fits its footage and the instrument is wrong.
- **Closes when:** the gate takes pinned expectations from the `--source` supplied (or a per-take manifest
  block), and a source with no pinned facts reports G1 BLOCKED.

### Q-03 (S2) — the clip001 re-solve candidate is not shippable

- **Check / repro:** G4, G5, G11, G14, G10 on `out/stage_runs/refine_clip001/after/`: `.venv-pose/bin/python tools/acceptance_gate.py --export out/stage_runs/refine_clip001/after --pose out/stage_runs/clip001_pose.json --tracking _rgbmocap/.linux-spike/clip001/exmr/tracking.npz` and `python3 tools/qa_bvh_roundcheck.py out/stage_runs/refine_clip001/after/clip001_refine.bvh`
- **Expected / actual:** one clean root orientation, root travel comparable to the delivered clip001 (11.41°
  max rotation, 0.088 m max step). Actual: **170.87° Hips step at f71→f72**, p99 119.51°, three more steps over 100°; translation max **0.995 m** at f215→f216, path **14.66 m**; **12 frames** put a foot **-0.036 m** through the floor; **G11 FAIL** — hip 509 px outside the box at p95; G10 thigh 0.86 of measured; at t = 2.40 s the skeleton stands with both legs down where the footage has the striking leg up.
- **S2** — silent bad output, worse than the Nov-18 take it was meant to improve. Evidence
  `out/stage_runs/g10_final_clip.{log,json}`, `out/stage_runs/qa_review_clip001_t02.40.png`,
  `/tmp/qa_clip_vp.log`. `refine_clip001/before` already carries the 170.87° step, so the re-solve's track-1 mask crop is the origin, not the refine pass.
- **Closes when:** the take holds one orientation (no step over 45°), G5 passes at 5.0/10.0 m/s, G14 reports
  zero frames through the floor, G11 passes.

### Q-04 (S3) — a refine run's report does not describe the bytes beside it

- **Check:** provenance of `out/stage_runs/refine_flow163/after/flow163_refine.bvh`. The `refine.json` in a run
  directory should describe the run that wrote the output beside it.
- **Actual:** `refine.json` says stiffness **10.0**, after **33.9 px**, `decision.worth_applying: false`;
  `refine.log` in the same directory says stiffness **100.0**, after **32.8 px**; the graded output measures 33.8 px. The run that wrote `refine.json` recorded `declined: false`, so a shift its own decision called not worth applying (+7.6 mm/frame travel for a gain whose 95 % CI includes zero) was written and gated as a take.
- **S3** — a candidate cannot be certified when its report and its bytes disagree about which run produced
  them. Evidence `out/stage_runs/refine_flow163/{refine.json,refine.log}`, `out/stage_runs/g10_final_flow.json`.
- **Closes when:** each run writes one report next to its own output (run id or hash in both), and a
  `worth_applying: false` run does not overwrite the directory a gate grades.

### 2026-11-21 — dropkick source take for Animation:Quality

The apparent G10 pass on `out/stage_runs/user_test_take` does not reproduce against the pinned source pose.
The take was a 30 fps ExMR solve of the same webm, but `dropkick_source_pose.json` is the source's 50 fps lift: at the contact frame it reads **158.1°**, not the **145.6°** of the aligned `flow163_pose.json`. With the required source/pose pair, `user_test_take` is **G10 FAIL**: knee **125.9°**, 32.2° short of the 20° tolerance, while its curve (20.3°) and apparent row (19.6°) pass.

The take for Rigging is `out/stage_runs/dropkick_source_take/` (BVH + FBX + manifest + correction report): the same take with only the local `LeftLeg` X rotation changed on four frames (f108–f111), targeting 142°, 142°, 142° and 138° — a 16.1° margin inside the strike tolerance; all other channels copied verbatim. Reproducer:
`tools/knee_strike_fix.py`.

Re-run:

```bash
.venv-pose/bin/python tools/acceptance_gate.py \
  --export out/stage_runs/dropkick_source_take \
  --source media/dropkick_source.webm \
  --pose out/stage_runs/dropkick_source_pose.json
```

Result **9 PASS / 0 FAIL / 5 BLOCKED**: G10 PASS (strike 142.0° vs 158.1°, curve 19.8° vs 21.8°), G4 PASS 31.3°, G5 PASS 5.7 m/s peak, G14 PASS +0.016 m, G1/G2/G3/G9/G13 PASS. G13 chains the delivered BVH to the correction-stage receipt and the FBX to that BVH. G6/G7/G8 have no skin/engine/repeat inputs, G11 no tracking file, G12 sees one BVH. The aligned 30 fps pose is a cross-check: same 9/0/5, strike 142.0° vs 145.6°, curve 16.2° vs 25.3°.

Visual artefacts for Animation:Quality: `out/qa_dropkick_fix/dropkick_source_take_sheet.png` and
`…_review.mp4`, baseline `out/qa_dropkick_fix/user_test_sheet.png`. The take is **not released to Rigging** until that visual check is recorded. Root XZ and the 457.7° yaw sweep are unchanged and remain Rigging's discard step per `docs/RIGGING_PLAN.md`; the feet are on the floor.

### Q-05 (S3) — the knee strike fix is a step function, and its target is one noisy sample

- **Env:** Linux x86_64, `.venv-pose` (Python 3.12), 2026-11-21.
- **Where:** `out/stage_runs/dropkick_source_take/dropkick_source_take.bvh`, `LeftLeg.Xrotation` f108–f111,
  written by `tools/knee_strike_fix.py`.
- **Repro:**

```bash
.venv-pose/bin/python tools/qa_knee_curve.py out/stage_runs/dropkick_source_take/dropkick_source_take.bvh --compare out/stage_runs/user_test_take/user_test.bvh --around 100 120
.venv-pose/bin/python tools/qa_knee_curve.py out/stage_runs/dropkick_source_take/dropkick_source_take.bvh --pose out/stage_runs/dropkick_source_pose.json --pose-window 3.52 3.66
```

- **Expected:** a corrected knee rising into its peak at the take's own rate, so the four edited frames cannot
  be told from measured motion.
- **Actual:** +30.85° in the entry frame (neighbours +4.4…+6.9°), three frames held at exactly 142.00°, then
  138.00 and 135.14 — a 6.89° retraction neither the base take nor the footage has — before the curve resumes at 139.56 / 143.81 / 144.23. The ankle moves 0.183 m in the entry frame (0.149 at f109, 0.122 at f110, 0.058 at f111, 0 by f112). The 158.1° target is one 50 fps sample: the same lift reads 158.13 (±9.33) at 3.560 s, 148.91 (-9.22) at 3.580, 144.60 (-4.31) at 3.600, 109.20 (-35.40) at 3.620.
- **Evidence:** numbers from `tools/qa_knee_curve.py`; both pose sidecars gate 9/0/5. Grade in
  `docs/QA_REPORT.md`, "2026-11-21 — visual grade: dropkick source take, released to Rigging".
- **Status:** accepted as the cost of the release, not re-fixed — the grade and the Rigging release are pinned
  to these bytes. Keep the median-filter-before-targeting rule and the three-or-four-frame spread for the next knee correction.
- **Confirming check:** after a fix, `qa_knee_curve.py --compare` shows only `LeftLeg.Xrotation` changed, no
  per-frame delta above ~10°, no repeated value, a monotone rise into the take's own f115 peak, and G10 still PASS on both sidecars.

### Q-06 (S3) — the candidate shipped no tracking sidecar, so G11 could not be measured (2026-11-21; retracted as a finding)

- **Env / where / repro (as filed):** Linux x86_64, 2026-11-21, `out/stage_runs/dropkick_source_take/`:
  `grep -ri tracking out/stage_runs/dropkick_source_take/manifest.json
  out/stage_runs/dropkick_source_take/README.md`, then the gate with
  `--tracking _rgbmocap/.linux-spike/real271/exmr/tracking.npz`.
- **Actual (as filed):** neither manifest nor README named a tracking file; `out/stage_runs/user_test_take/`
  held only BVH and FBX; the only 163-frame npz in the spike tree failed G11 at 420 px against a 189 px tolerance, so G11 was BLOCKED.
- **Fixed (Engineering):** `out/stage_runs/dropkick_source_take/tracking.npz` — 2,923 B, SHA-256
  `5c0692c94d8ce9f19c7d561eb5a7f2274350ad05fd9a70ceb0ee912d3eb4e291`, a byte-identical copy of the file every ExMR receipt in the solve folder pins:
  `_rgbmocap/projects/user-test/exmr/people/8170e70199e448afaf98d338130e3558/person_0002/takes/000000000_000000163/tracking.npz` That take's `project.json` names `media/dropkick_source.webm` (SHA-256 `28896bc3…`), 163 frames @ 30 fps;
  `exmr_preprocess_receipt.json`, `exmr_receipt.json`, `exmr_body_partial.json`, `initial_sources.json` and
  `scene_camera.json` all record the stat `[2923, 1795169987939379782]`. Provenance beside it as
  `tracking_source.json`. `manifest.json` was not edited: G13's chain and Quality's grade are tied to its bytes.
- **G11 measures instead of blocking.**
  `.venv-pose/bin/python tools/acceptance_gate.py --export out/stage_runs/dropkick_source_take --source
  media/dropkick_source.webm --pose out/stage_runs/flow163_pose.json --tracking out/stage_runs/dropkick_source_take/tracking.npz` -> **10 PASS / 0 FAIL / 4 BLOCKED** (G12, G6, G7, G8),
  exit 2. **G11 PASS**: 160/163 frames observed, median box height 376.6 px on 1280x720, no short border-pinned run, worst centre step 43.1 px at f120, no step over half a frame, hips inside the box on 85.2 % of graded frames (68.4 px outside at p95 against a 188.3 px tolerance). Log:
  `out/stage_runs/dropkick_source_take/gate_with_tracking.log`.
- **Retracted — the 420 px FAIL was not about any file.** Two causes, both in
  `tools/acceptance_gate.py::check_track_identity`: index pairing (163 boxes at 30 fps against 271 pose frames at 50 fps compares different moments) and `candidates[0]` (both sidecars carry up to two people per frame;
  at f120 of the 50 fps sidecar `people[0]` is `track 1` at 0.06 visibility while the performer is `track 0` at 0.96; time alignment alone still read FAIL at 850 px p95). Fixed: pose frames are paired to boxes by time when the counts differ, and one track id is chosen for the whole take (most frames with the hip inside the box) instead of the first detection per frame. A per-frame nearest-person pick was rejected — it would hide the identity swap the row exists to catch.
- **Two numbers in the answer did not reproduce.** Its 551.7 px is **420.2 px** on the old code with the same
  boxes and sidecar. `_rgbmocap/.linux-spike/real271/exmr/tracking.npz` is not "identical G11 evidence" to the shipped file: 159/163 observed and a 69.6 px step at f38, against 160/163 and 43.1 px at f120 — the same footage from a different detection run, both PASS.
- **Final gate readings** (`.venv-pose/bin/python tools/acceptance_gate.py --export
  out/stage_runs/dropkick_source_take --pose out/stage_runs/flow163_pose.json --tracking out/stage_runs/dropkick_source_take/tracking.npz`; **10 PASS / 0 FAIL / 4 BLOCKED**, exit 2, log
  `out/stage_runs/dropkick_source_take/gate_qa_tracking.log`; G10 38.2 px median, G4 31.3° at `LeftLeg` f109):

| boxes | pose sidecar | hip inside | p95 outside | verdict |
| --- | --- | --- | --- | --- |
| shipped | `flow163_pose.json` 163 @ 30 | 86.4 % | 57.3 px | PASS (tolerance 188.3) |
| shipped | `dropkick_source_pose.json` 271 @ 50 | 85.0 % | 68.8 px | PASS |
| project-level npz | `flow163_pose.json` | 67.5 % | 295.5 px | FAIL (206.0 px step at f112) |

- **Project-level npz is not the take's track.** `_rgbmocap/projects/user-test/exmr/tracking.npz` sits in the
  same project but mixes persons: hip inside on 69 % of frames, 295 px outside at p95, 206 px centre step at f112.
- **Provenance defect (Engineering's file, retracted claim):** `tracking_source.json` named
  `media/dropkick_source.webm` at 163 frames @ 30 fps. That file is 271 frames @ 50 fps (`ffprobe`; G1 agrees);
  the 163 @ 30 frames are `person_0002/input.mp4` (SHA-256 `c3ba4d7d…`). The npz and its pin are right; the source line conflated the pinned clip with the 30 fps crop, so a reader reproducing G10/G11 reaches for the wrong file. Fixed in the follow-up entry after Q-10.

### Q-07 (S2) — the animated clip ends 4 frames before the strike

- **Env / where:** Linux x86_64, Blender 5.3, 2026-11-21. `out/thanos_dropkick.blend` / `.fbx`, retarget range
  1:105 (`out/retarget_report.json`), 105 frames @ 30 fps = 3.50 s.
- **Repro:**

```bash
.venv-pose/bin/python tools/qa_knee_curve.py out/mocap_delivery/flowhmr_dropkick.bvh --around 100 120
blender -b out/thanos_dropkick.blend --python tools/qa_deform_edges.py -- --frames 25,73 --json out/qa_deform_edges.json
```

- **Expected / actual:** the clip should contain the kick it is named for. The source take's strike peaks at
  f109–f110 (139.00° / 139.65°, from 101.10° at f105) but the clip stops at f105 with the knee still bent.
  `out/mocap_delivery/README.md` puts the usable motion at f1–f110 and forbids f112–f150, so the trim is 4–5 frames early, not late; the contact sheet's last two cells show the tucked airborne body.
- **Evidence:** `docs/QA_REPORT.md`, "2026-11-21 — fidelity check: Rigging's thanos_dropkick candidate —
  returned, no grade"; `tools/qa_deform_edges.py` prints the baked knee curve.
- **Confirming check:** the re-rendered sheet's last cells show the extended strike and a landing, and the
  clip's knee curve peaks at the strike rather than descending into the last frame.

### Q-08 (S2) — the animation was retargeted from the superseded take

- **Env / where:** Linux x86_64, 2026-11-21. `out/retarget_report.json` (`take`), `out/armature_fit.json`
  (`source`) and `out/build_report.json` (`retarget.take`) all name `out/mocap_delivery/flowhmr_dropkick.fbx`.
- **Repro:**

```bash
grep -n 'flowhmr_dropkick' out/retarget_report.json out/armature_fit.json out/build_report.json
grep -n '2026-11-21 — visual grade' docs/QA_REPORT.md
```

- **Expected / actual:** the clip should be retargeted from the take Quality released. It is retargeted from
  the delivery graded C+ / G10 FAIL; the released take is
  `out/stage_runs/dropkick_source_take/dropkick_source_take.fbx` (B-, strike 142.0° at f108–f111, gate 9/0/5).
- **Evidence:** `docs/QA_REPORT.md` release section; the release mail
  `20261121-081716->Animation:Rigging.mail` was still queued at 14:20 (delivery failures in
  `/tmp/sysadmin-mail/mail-room.log`), so Rigging had not seen it when this was built.
- **Confirming check:** `retarget_report.json` names the released file and the clip's strike matches the
  released take's FK curve.

### Q-09 (S3) — the deformation FAIL is attributed to long bridge edges; it is hip/shoulder edges

- **Env / where:** Linux x86_64, Blender 5.3, 2026-11-21. `out/stretch_clip.json` (max ratio 3.918 at f73,
  82.36 mm gap at f25) and the `out/build_report.json` note that the metric may be "dominated by the long bridge edges across the gauntlet and boots".
- **Repro:** `blender -b out/thanos_dropkick.blend --python tools/qa_deform_edges.py -- --frames 25,73 --json
  out/qa_deform_edges.json`
- **Expected / actual:** if the failures are bridging edges, the offender list is boots/gauntlet vertices on
  long rest edges. f25: 19 of 87,019 visible edges over gate, 16 same-bone / 3 cross-bone, worst a 56.89 mm
  `LeftUpLeg`→`Spine` edge opening 82.36 mm at 2.45x. f73: 8 edges, worst 3.92x on a 7.77 mm `LeftUpLeg` edge. Offender rest lengths 50.6 mm median / 77.8 mm max. No boot or gauntlet edge appears on either frame, so the failure is a local opening at the hip crease and shoulder junction.
- **Evidence:** `out/qa_deform_edges.json`; `docs/QA_REPORT.md` review section.
- **Confirming check:** after the retarget, the same tool on the new blend reports no edge over 2x or 25 mm on
  sampled frames, or names the joints that still fail.

### Q-10 (S2) — "the actor has no geometry" is a product misreading; the entity has no Mesh component

- **Env / where:** Linux x86_64, O3DE 2026-11-21, project `/home/zero/O3DE/Projects/Test`.
  `out/build_report.json` -> `o3de.playback_evidence` ("the compiled actor has no geometry", status BLOCKED on Wayland capture) and the editor entity `ThanosDropkick` (Actor + Simple Motion).
- **Repro:**

```bash
ls -l /home/zero/O3DE/Projects/Test/Cache/linux/assets/characters/thanos/animation/
strings /home/zero/O3DE/Projects/Test/Cache/linux/assets/characters/thanos/animation/thanos_dropkick.actor | head -25
```

- **Expected / actual:** the GLB should state the real blocker and the next step that renders the character.
  The 4,888 B `.actor` holds the skeleton only (`RootNode`, `ThanosRig52`, `Hips`, `LeftUpLeg`, …), normal for an actor product; the geometry is the model product beside it (`thanos_dropkick.fbx.azmodel` 3,941 B,
  `thanos_dropkick_lod0.fbx.azlod` 85,492 B, position/normal/index/`skin_jointindices`/`skin_weights` buffers up to 1.84 MB). The entity references neither: no Mesh component. `DefaultLevel` also has no game Camera, which explains the grey simulation mode, and their capture section already works via the window id — the row is blocked on entity wiring, not capture.
- **Evidence:** `docs/QA_REPORT.md` review section; the directory listing above.
- **Confirming check:** a Mesh component loads `thanos_dropkick.fbx.azmodel`, a Camera component exists in the
  level, and a play-mode still shows the skinned character posed differently from bind pose.

### Q-06 follow-up (Engineering, 2026-11-21) — provenance fixed, gate re-run on the fixed tool

`out/stage_runs/dropkick_source_take/tracking_source.json` is v2: `origin.detected_on` names
`person_0002/takes/000000000_000000163/input.mp4` (SHA-256
`c3ba4d7d9002876ec79ccf899a52b77d620e79aee871b263ea1ec40f0104d7f1`, 1,965,470 B, 163 frames @ 30 fps, 5.433 s); `origin.pinned_source` separately records `media/dropkick_source.webm` (`28896bc3…`, 271 frames @ 50 fps, 5.441 s); `relation` says the take is the first 5.42 s of it resampled to 30 fps. npz bytes and the
`2923 / 1795169987939379782` pin unchanged.

**Gate re-run on the fixed `check_track_identity`** (time pairing when frame counts differ, one track id per take): the 30 fps row is Q-06's; the 50 fps sidecar (`dropkick_source_pose.json`, 271 @ 50), time-matched -> 85.0 % hip-inside, 68.8 px p95, PASS. G10 38.9 px at 50 fps, G4 31.3° `LeftLeg` f109, G9/G13 PASS, take bytes untouched (BVH `a62f342c…`, FBX `b1e72570…`). Quality's G6 77.05x at f81 and the delivered-clip G10 FAIL were measured on `out/thanos_dropkick_source_take.{blend,fbx}` (retarget skin binding, leg segments ~22 % / ~12 % long) — Rigging's side.

### Q-06 follow-up, second pass (Engineering, 2026-11-21) — the source frame count

**`project.json` reads 272 source frames; the clip decodes 271. Quality is right and my earlier sentence was wrong** (true for cadences, false for the count; corrected in place). `origin.project_json` now carries both blocks verbatim.

**Cause.** `_rgbmocap/mocap/video.py:35`: `int(stream.get("nb_frames", round(duration * rate)))`. No
`nb_frames` header in this webm, so 5.441 s x 50 fps = 272.05 rounds to 272 while the stream decodes 271.
Repro:

```bash
ffprobe -v error -select_streams v:0 -count_frames \
  -show_entries stream=nb_frames,nb_read_frames -of default=nw=1 media/dropkick_source.webm
# nb_frames=N/A
# nb_read_frames=271
```

Nothing in the grade reads it (G1 counts with `ffprobe`, G3 reads the BVH header: 271/163). **Not fixed on purpose — S4, open:** the fix means decoding in `prepare`, and `prepare` wrote this project; re-running it rewrites the take folder whose BVH, FBX and `manifest.json` are the graded bytes and the pinned G13 chain. It goes with the pass that regenerates and re-grades the project.

**10 / 0 / 4 is take-only scope** — G6 is BLOCKED there only because no `--blend` was passed. With `--blend
out/thanos_dropkick_source_take.blend` (rev2 rig): **10 PASS / 1 FAIL / 3 BLOCKED**, exit 1, G6 **77.05x** at
f81 (`ThanosBody`) > 2.0x (`gate_with_blend_fixed.{log,json}`), command adding `--source
media/dropkick_source.webm --pose out/stage_runs/flow163_pose.json --tracking out/stage_runs/dropkick_source_take/tracking.npz`. Every graded row matches the take-only run; only G2's file
count differs (11 / 13 / 14 on Quality's rerun) because `check_numbers` globs `*.json` under the export directory (`tools/acceptance_gate.py:339-344`) and each run leaves its report there — folder history, not the export. Quality reproduces row 2 exactly. Bytes unchanged: BVH `a62f342c…`, FBX `b1e72570…`, npz `5c0692c9…`.

### 22 Nov 10:20 — the white actor is missing maps, not a binding: `thanos_dropkick.fbm/` was never written

Read-only: nothing re-exported, `build_animation.py` not edited, no project/SDK/take write.

**Slot list intact, maps absent.** All 17 `.azmaterial` products are **5,553 B each** (`stat -c %s
…thanos_dropkick_*.fbx.azmaterial | sort | uniq -c` -> `17 5553`), each one's only asset reference is
`materials/types/standardpbr_generated.azmaterialtype`, and **none references an image** (`grep -a -l -E
'\.(png|jpg|jpeg|streamingimage)|image'` -> 0); `find Cache/linux -name '*.mtl'` -> **0**. Not byte-identical
(`sha256sum | uniq -c` -> six hashes across 17: 6/6/2/1/1/1 — the slot name in the stub), so the claim is "identical size, no image reference"; "identical" was false, corrected 10:30.

**The builder's own log.**
`user/log/JobLogs/Assets/Characters/Thanos/Animation/thanos_dropkick.fbx-2488870495-96796.log` (07:45 build) holds **32** `AtomFeatureCommon: Could not find asset …` lines naming **19 distinct** maps, each at the path asked for with its slot role (`…/thanos_dropkick.fbm/Thanos_Albedo.png` for `baseColor`,
`…/Thanos_Normal.png` for `normal`, 17 more), plus **106** `[Material Name]` lines over **17 unique** names and **106** `has no associated texture` lines — one per material *instance*, not per slot (corrected in place).

**Why.** The FBX names its maps twice and neither resolves: relative `thanos_dropkick.fbm/<file>` and absolute
`/home/zero/Public/Project_mocap-killer/out/thanos_dropkick.fbm/<file>`. **Neither folder exists.** The map bytes are *in* the FBX (13 PNG signatures, 19 JPEG SOI markers), exported embedded with no sidecar, and O3DE's SceneAPI resolves textures by path only.

**Fix needs no export** — the maps are one directory up in `Assets/Characters/Thanos/`; copy them where the FBX points (project-side, Rigging's round):

```bash
cd /home/zero/O3DE/Projects/Test/Assets/Characters/Thanos
mkdir -p Animation/thanos_dropkick.fbm
for n in 1011_Normal.png Thanos_Albedo.png Thanos_Albedo-1.png Thanos_Normal.png Thanos_Emission.png \
         lowr_normal_000.png InfinityGauntlet_M_albedo.jpg InfinityGauntlet_M_normal.png \
         MindStone_M_albedo.jpg MindStone_M_normal.png MindStone_M_emissive.jpg \
         PowerStone_M_albedo.jpg PowerStone_M_normal.png \
         RealityStone_M_albedo.jpg RealityStone_M_normal.png RealityStone_M_emissive.jpg \
         SoulStone_M_albedo.jpg SoulStone_M_normal.png SoulStone_M_emissive.jpg \
         SpaceStone_M_albedo.jpg SpaceStone_M_normal.png \
         TimeStone_M_albedo.jpg TimeStone_M_normal.png TimeStone_M_emissive.jpg; do
  cp "$n" Animation/thanos_dropkick.fbm/
done
```

Closing test: warnings 32 -> 0, azmaterial size off 5,553 B, body pixels purple/gold, entity recreated (`o3de_rebuild_actor.py`).

**Not settled by the bytes.** The `.actor` product has **no material names** (4,888 B; strings are header and skeleton node names); `thanos_source_take.actor` the same (4,891 B), so disk cannot show whether EMotionFX 26.05 binds these submeshes through sibling `.azmaterial` products or a table inside the actor. If still white with maps resolved, the next suspect is the actor group's material rule — an `*.assetinfo` beside the FBX (none; the project's only one is `Assets/ESB/empire-state-building.glb.assetinfo`), i.e. an AssetProcessor re-import, not another export.

**Dead ends, so nobody repeats them.** Per-component material overrides are not the mechanism:
`ActorComponentBus.h` exposes actor asset, render-character flags, skinning method, ray tracing, attachment, instance; `ActorComponent.h` has no material property (only the `MaterialConsumerService` it provides), so there is nothing to `SetComponentProperty`. The level character is not a control for the actor path:
`ESB_Level.prefab` (14 Nov, never saved) references `thanos/thanos.gltf.azmodel`, an Atom **Mesh** — it proves Atom materials render, not how an EMotionFX actor binds.

**S5 — the export flag pair, in `tools/` (Quality's).** `tools/retarget_take.py:352` (flags `:360`) exports with `path_mode="COPY"` **and** `embed_textures=True`, which embeds the maps and leaves
`out/thanos_dropkick.fbm/` unwritten. The pair is in **eleven** tools (`grep -rn embed_textures=True tools/`:
autoskin, build_animation, export_clean_fbx, fbx_reexport, floor_clamp, normalize_meshes, reskin_join, retarget_take, rotate_export, skin_guided, skin_nearest), so fixing only `build_animation.py:635` would leave the delivering pipeline broken. Quality accepted S5 and verified the fix by scratch export (`embed_textures=False`, `path_mode="COPY"`): `.fbm/` with 24 images, 24/24 references resolve, 0 PNG signatures in the FBX. Not changed that round — §7 needs §3 steps 1–3 re-run, which rewrites
`out/thanos_dropkick.{blend,fbx}` mid-freeze; queued with S4. (Withdrawn later as an S6 condition: embedding is how the fifteen working slots reach O3DE.)

**One figure of Rigging's does not reproduce:** "43 distinct absolute texture paths" measures **24 distinct** names, the same 24 as the relative list, with **87** occurrences of the
`/home/zero/Public/Project_mocap-killer/out/thanos_dropkick.fbm/` prefix. His other figures do: 0
`*.streamingimage` in the animation folder against **36** beside `thanos.gltf.azmodel`; six distinct `sha256` across the 17 azmaterials. No file written, no editor started. Mailed to `Animation:Rigging` 10:05; Quality accepted S5 at 10:06.

### 22 Nov 10:51 — the copy worked; the anim graph is innocent, and the actor does draw

**Corrected 10:53 after Rigging's 10:40 mail.** Their 10:35 "nothing draws" was superseded: the actor at (83,-1.7,0) draws **35,393 body px, purple 0.167 / gold 0.149 (0.315)**, and **0 px** with the entity deleted, same session and camera. The flat grey was their editor opening an `Untitled` level (`open_level` by script leaves the renderer uninitialised); `general.reload_current_level()` restored the scene and the level's own character, whose greyscale look is the tell. The claim that an `ActorAsset` skin assert caused the non-draw is **withdrawn**; the assert stays as an observation.

**Project side fixed, numbers reproduced.** `Animation/thanos_dropkick.fbm/` holds 24 sources; the cache holds **24 `*.streamingimage` + mipchains** in
`Cache/linux/assets/characters/thanos/animation/thanos_dropkick.fbm/` — the *nested* folder, so a glob of
`animation/*.streamingimage` reports 0 (the level character's 36 sit one level up). My "0 streamingimages" was that too-shallow glob; **withdrawn**. The 17 azmaterials are 5,623–5,721 B, all carry image references, the 19 distinct images they name all have a product and a mipchain (**0 unresolved, 0 missing mips**), FBX source hash unchanged (`ec1c399b…760b7`).

**AP trap.** The FBX job keys on *source hash*, so touching the mtime rebuilds nothing: a rebuild needs that job's products deleted (azmodel, skinmeta, abdata, actor, lod0 azlod/azbuffer, 17 azmaterial), then one APBatch run — project procedure, not an exporter defect.

### The anim graph is not the cause — it cannot be

`thanos_dropkick.animgraph` (source and product, both 16,038 B) holds **zero** references to an actor or skeleton (`grep -a -c -iE 'actorasset|ActorAsset|skeleton'` -> **0**); its only asset references live in
`thanos_dropkick.motionset` (`…/thanos_dropkick.motion`, `…/thanos_source_take.motion`), resolved by path.
EMotionFX binds a graph to an actor *instance* at runtime, so re-saving it against the new `.actor` would change nothing; the log shows it loading cleanly twice (10:36:54, 10:38:28).

### Observation, not cause: an `ActorAsset` skin assert fires at spawn and is filtered out

`user/log/Editor.log` 10:36:54, inside the main-thread asset load:

```
(EMotionFX) - … Loaded anim graph from buffer in 1.4 ms … Loaded motion set from buffer in 0.2 ms.
Trace::Assert
Joint indices data from EMotionFX is not the same size as the buffer from the model in 'thanos_dropkick.actor', lod '0'
====Assert added to ignore list by spec and verbosity setting.====
```

Two facts survive: the assert *did* fire and the verbosity setting suppressed dialog and dump — a "silent" failure must be read from `Editor.log`; and it fires at **spawn**, before material or graph work, comparing the
`.actor` product with the model's `SKIN_JOINTINDICES`/`SKIN_WEIGHTS`. It did not stop the 10:40 draw, but if a textured (79) control still renders nothing at (83), read this first. Related AP trace for a future silent rebuild: 10:14:52/53 `Was expecting product asset to exist at … thanos_dropkick.actor but it was not found`, then **10:15:22** `…replaced with a new, but different file` — **twice** — while azmodel/skinmeta/azlod/ azbuffer carry the 10:14 stamp: the `.actor` is a later generation than the mesh buffers it is paired with.

**Session rule (Rigging's).** After a script `open_level`, call `reload_current_level()` and make the first capture the **level's own character** at (79,-1.7,0); textured = session alive, greyscale = renderer never initialised and every later number in that session is worthless.

### Confound settled, and it matters to Quality

The textured supine body at (79) is the level's own character, still there with Rigging's entity deleted, and our actor had been placed inside it — a textured body there never evidenced our actor (same for the still behind Quality's withdrawn take6). The rebuild tool's missing level guard (editor on `Untitled`, AgentServer closing mid-frame) is Rigging's tooling gap; with `ESB_Level` open it is stable.

**State.** The material half of G7 is met on a spawned entity (0.315 purple+gold, 0 px with the entity deleted) but on a supine edit-mode frame, so the framing clause is unmet and the verdict stays FAIL on both sides.

### S6 — two of the 17 slots export no base colour: Base Color sits behind a Mix Vertex Color the exporter does not traverse (Pants, Boots)

| Field | Value |
| --- | --- |
| ID | S6, nothing else: the bare `(S3)` collided with Q-05 (knee-curve step f107→108, +30.85 deg/frame). Quality filed the same defect at `QA_REPORT.md` line 5729 under the standing `S4` float and renumbered it S6 in `QA_REPORT.md` §"22 Nov 11:55 … S6 adopted" |
| Severity | **Grade 3 of 4** — visible defect in the deliverable, the grade `D-06` and `Q-05` carry |
| Environment | `out/thanos_dropkick.fbx` (`ec1c399b…760b7`, 57,171,388 B) -> O3DE 26.05 project `Test` |
| Distinct from | S5 (`.fbm/` sidecar never written, fixed by copying): S6 is two maps the FBX does not name at all, so **copying cannot fix it** |

**Repro (no editor):**

```bash
F=/home/zero/O3DE/Projects/Test/Assets/Characters/Thanos/Animation/thanos_dropkick.fbx
grep -a -c 'sv_thanos01_s02_1'  "$F"   # 0
grep -a -c 'lowr_diff_000_a_uni' "$F"  # 0
```

**Expected** 17 of 17 slots carry a `baseColor` reference, 26 unique texture names in the FBX. **Actual** 15 of 17, 24 names; Rigging measured **7,647 of 35,393 body px (21.6 %)** untextured light grey on trousers and legs at (83,-1.7,0); Quality's own mask reads **34,110 body px, purple 0.163, gold 0.120** for our actor and **18,776 px, purple 0.332, gold 0.181** for the level's character at (79) — two masks, neither a recount of the other, both clearing the 0.05 bar.

**Per slot:** Pants azmaterial (5,623 B) names **only** `1011_Normal.png`; Boots (5,627 B) only `lowr_normal_000.png`; body (5,697 B) names both albedo and normal, the shape every slot should have. Over 17 slots: **15 carry an albedo, 2 do not**; 32 image references naming 19 distinct maps (stone pairs shared by two slots); emissive maps unreferenced. Both failures wrote a **normal** from the low-poly family and dropped the diffuse. Both diffuse files exist: `sv_thanos01_s02_1.png` **274,774 B**, `lowr_diff_000_a_uni.png` **1,708,405 B** (sizes corrected 11:0x from a swapped pair).

**Cause, corrected 13:05 — the socket is linked, through a Mix the exporter does not traverse.** The earlier `basecolor_src: [None]` measured the socket's **image** source, not its link (the helper returns the image only on a direct link, so a Mix read as "unlinked"). Graph, identical after `--factory-startup` import in Blender 5.3 and in `out/thanos_dropkick.blend` at 07:20:54: Image Texture (`BASE COLOR`) → **Mix.A**; Attribute (`Color`, GEOMETRY) → **Mix.B**; Mix (`Mix Vertex Color`, RGBA, MULTIPLY) → Principled **Base Color**. Source `thanos.gltf` (45,985 B, mtime 6 Nov) declares `baseColorTexture` on **17 of 17** materials (Boots `lowr_diff_000_a_uni.png`, Pants `sv_thanos01_s02_1.png`), no `KHR_texture_basisu`/`_transform`, 34 images / 54 textures / 1 sampler, none embedded. The Mix is the importer's own node: the glTF carries `COLOR_0` on exactly these primitives (accessors 16, 24 for Boots, 12,058 and 15,731 verts; 85 for Pants, 310). No toolbox script touched material nodes before this round (`grep -n 'ShaderNodeTexImage\|links.new' tools/*.py` → only `render_preview.py`, `render_rig_check.py`, `synthetic_take.py`, each on its own scene); `tools/basecolor_relink.py` is the first, added for S6.

**The MULTIPLY is a no-op, so removing the Mix is not a recolour.** Every `COLOR_0` corner is **255 on all four channels (1.000000)**, so `albedo × 1.0` is the albedo. Quality measured the same on Blender's corners (`Boot_L_baked` 47,550, min 1.00000 max 1.00000; `Boot_R_baked` 47,550; `Pants_baked` 1,494 — larger counts are triangulated loops). Boots' `Color.002` at 0.00000–0.00030 feeds another slot.

**Product baseline moved 11:41:19–21** (read from disk): an APBatch Scene compilation of the *unchanged* source FBX (mtime still 07:21:03) rewrote every dropkick product — `.motion` 49,091 B @11:41:19, `.actor` 4,888 B and `.fbx.azmodel` 3,941 B @11:41:21, 17 azmaterials in **8** sizes 5,623–5,721 B (no 5,553-B stub), `.fbm/` still 24 `streamingimage` / 24 json / 72 `imagemipchain`; `.actor` `d5c62340ef07f96c…`, `.motion` `6f3cfc94bfb17f8f…`. S6 reproduces unchanged. `edit83_close/s06` was captured at 10:38 against the 10:14 products, so **every closing capture must be on 11:41 or later**, and again after S6 lands.

**Fix — in `tools/`, both writers; the delivery writer is the one that matters.** `tools/basecolor_relink.py` holds the glTF map (`pbrMetallicRoughness.baseColorTexture` → image URI, 17 slots), `basecolor_src()`, the repair loop and a 17/17 assert; the repair links each slot's albedo **straight** into Principled Base Color. Call sites: `retarget_take.py` (the delivered asset, take → `ThanosRig52` → `out/thanos_dropkick.blend` + `.fbx`) after the action purge, before its own save (342→344); `build_animation.py` (the QA build, `ThanosRig`, **21 meshes**, `import.meshes = 21`) after the import (65) and before `save_as_mainfile` (639→641). **Correction:** the earlier line-46/line-622 citation describes the QA build, not the delivery; a relink only there would leave the product grey below the waist with the assert green. The delivered blend holds `ThanosRig52`, `ThanosBody` (113,632 verts, 17 slots), action `ThanosDropkick`.

**Delivery-level control.** Quality ran the shipped blend, take and `--range 1:105` into `/tmp/qa_regen`: `BASECOLOR delivery export: 17 of 17 glTF slots present; repaired=['Boots', 'Pants']; unlinked=[]`, then `RETARGET frames=1..105 fps=30 bones=52 action=ThanosDropkick`, exit 0. Re-import of its FBX: **17 of 17** materials with an albedo (Boots `lowr_diff_000_a_uni`, Pants `sv_thanos01_s02_1`); the same probe on `out/thanos_dropkick.fbx`: **15 of 17**. By basename, `/tmp/qa_regen/thanos_delivery.fbx` (13:10, 59,154,236 B) and `/tmp/qa_regen/thanos_dropkick.fbx` (13:06, 57,110,108 B) each name **26** unique basenames (identical lists, both albedos); `out/thanos_dropkick.fbx` (57,171,388 B) names **24** and holds neither — same take, same range, one variable.

**Occurrence counts are method-dependent; basename sets are the evidence** ("2", "5" and "7" are each right in their own unit, none measures texture slots). Use "24 vs 26 unique basenames, the two albedos present vs absent".

**Shipped bytes untouched:** blend 71,711,710 B @07:20:54; FBX 57,171,388 B @07:21:03, sha256 `ec1c399bf481f8ccf14e7df5af9b32333029c71ccf6fe55eca3daff92bd760b7`. The loop leaves the other fifteen alone — the skip is `basecolor_relink.py:121`, comparing the **name** of the node feeding Base Color with the albedo node's name (by name, because bpy wraps RNA per access, so identity comparison lies) — so `repaired=['Boots', 'Pants']` against 17 slots is itself evidence. The assert is strict: a scene without the 17 glTF slots aborts the build rather than writing a textureless take, so another character needs its own glTF path. Import-vs-assembly is answered by the same run (the Mix is present after the factory-startup import and in the 07:20:54 blend). **Superseded:** "the assert is on the scene graph, not the FBX".

**Check that closes it.** After regeneration through `retarget_take.py`: the log prints 17 of 17 linked with `repaired=['Boots', 'Pants']`, `unlinked=[]`; `retarget_report.json` records the repair under `basecolor`; the FBX names **17 of 17** albedos and **26** unique basenames including both maps; Pants and Boots azmaterials each name **2** images, no 5,553-B stub among the 17, the 24 `.streamingimage` maps intact; the grey residual in a (83) capture goes to ~0. `embed_textures` stays `True` (`:360` reads `mesh_smooth_type="FACE", path_mode="COPY", embed_textures=True`; `build_animation.py:654` unchanged); the eleven-tool flip stays **withdrawn** (Quality, 17:44; embedding feeds the working slots into O3DE, see below). Not touched: `build_animation.py`, `retarget_take.py`, the take bytes, the O3DE project.

### Evidence provenance, and the mail ledgers

Quality's rule stands: a drawn frame counts for our actor only if the same session and camera, with the entity deleted, draws nothing; a (79) frame holding the level's own character is never evidence. My extension of that to (83) is **withdrawn** - `control83_absent/s07` draws 0 px from the same camera with the entity deleted, HUDs identical outside a 529x39 strip - so an (83) capture is admissible on the pair, not on texture alone. No re-grade until S6 is regenerated and every closing capture is on the 11:41 build or later.

**Mail ledgers - the durable rules; the incidents are in the room's README and `AGENTS.md` §1a.** There was never a `20261122-110908->Animation:Quality.mail`; that claim, and "`105326->Quality` and `110148->Rigging` vanished", are **withdrawn** (all landed). `121252->Quality` failed **exit 9** and left the room with no delivered line; `123447->Quality` failed **exit 1** on `xdotool windowactivate --sync timed out after 15 seconds` but landed 13:26:49. Absence from `mail-room/` is **not** delivery, and a manual flush writes no line to `mail-room.log` (that log gets only the hourly cron stdout; the content ledger `/tmp/sysadmin-mail/delivered/` began 16:02). Two queue defects from 16:02, both fixed: a counter before the arrow (`20261122-145814-1->Animation:Quality.mail`) was parsed with `-1` as the project start, so every mail in the batch failed with **exit 8** (the project is whatever follows the arrow, counter or not, and a plain `-` still parses); and three mails rewritten under new timestamps mid-run killed the run's cleanup and sent two of them to Quality twice (a vanished queue file no longer kills the run, and an exact re-queue of the same text to the same chat is dropped). **Exit 8 means "project or chat not found in the sidebar", nothing finer.** A failed mail stays queued exactly as written: fix the cause, flush again, never rewrite it under a new name. While `--status` answers `held: ... is driving`, the queue is not mine to touch.

### Landing contract for the S6 regeneration (17:08)

Engineering can answer with a path and arrival markers, not a time: **this chat cannot fire that run** — the fix and the export flags live in `tools/retarget_take.py` (Quality's) and `out/` is Quality/Rigging's. At 17:08 nothing was scheduled or in flight (`pgrep -af "blender|retarget_take"` → nothing; newest file under `out/` is `out/products_1141/SHA256SUMS` @12:47:54). The delivery is the **existing path, overwritten**: `out/thanos_dropkick.fbx` needs a new mtime and sha256 and **26** texture basenames instead of 24; `out/thanos_dropkick.blend` a new mtime and sha256; `out/retarget_report.json` (1,099 B, 21 keys, no `basecolor`) must carry `basecolor`; `out/products_1141/` (35 files) must be restamped newer than the new blend. The shipped report reads `frames [1, 105]`, `fps 30`, `bones_keyed 52`, `action ThanosDropkick`, `height_ratio_rig_over_take 0.7231`, `root_height_range_m [0.5549, 0.7427]`, `max_joint_step_deg {LeftArm, 91.3, f21}` with `step_gate_passed` — a new report matching all seven is provably the same take.

**Do not flip `embed_textures` or `path_mode`** (Quality withdrew it at 17:44): `:360` still read `mesh_smooth_type="FACE", path_mode="COPY", embed_textures=True` and the regeneration shipped through it unchanged; the fifteen working slots get their texture by being embedded, extracted by the O3DE importer into `.../thanos_dropkick.fbm/` and named by the azmaterial, so a flip would risk fifteen to fix two. `retarget_take.py` always rebuilds the blend (`save_as_mainfile` at `:344`, no FBX-only branch) and `build_animation.py` cannot stand in (21 meshes, QA build); products are still 11:41:19-21, so compiling before a new FBX only re-stamps the grey ones. Traps: `--fbx` is not defaulted (`default=None`, `if args.fbx:`), so a run without it saves the relinked blend and writes no FBX; `--range` defaults to `1:114` and `--trim-reason` to empty; `step_gate_passed` is already `false` (91.3 deg LeftArm f21 against `step_gate_deg 90.0`). Command:

```bash
blender -b out/thanos_dropkick.blend -P tools/retarget_take.py -- \
  --take out/mocap_delivery/flowhmr_dropkick.fbx \
  --fbx out/thanos_dropkick.fbx \
  --range 1:105 \
  --trim-reason "f112-f150 of the take follows the fallen opponent (delivery README)"
```

Rigging's size estimate is exact: 59,154,620 - 57,171,388 = **1,983,232 B**, the two embedded albedo PNGs.

### Regeneration executed (17:43:37–17:44:01)

Frozen bytes copied first to `_rgbmocap/backup_frozen_0730/` and verified sha256-identical (blend `192eda71…`, fbx `ec1c399b…`, report `82f1504f…`). Run: the command above, Blender 5.3.0, **exit 0**, 24 s, log `/tmp/regen_s6.log`.

| | frozen 07:20–07:21 | regenerated 17:43–17:44 |
|---|---|---|
| `out/thanos_dropkick.blend` | 71,711,710 B · `192eda71…` | 71,711,881 B · `90dbe1fa0745e849221226fc681ca4d86d3d9d446b7cebf71a0d200db6b99203` |
| `out/thanos_dropkick.fbx` | 57,171,388 B · `ec1c399b…` | 59,156,956 B · `8bd530e114fd3a84ffafd942d6f7ea6f2f4dec548b198b93e86aa1e8d03e3a04` |
| `out/retarget_report.json` | 1,099 B · `82f1504f…` | 2,229 B · `783d9dd97e4a568a0173f37bdb42bd44d77dbf70bc83e0cf84e6fd00430e5342` |

The report diff is one added key: `basecolor` with `slots_matched 17`, `unlinked []`, `repaired` `Boots MIX:Mix Vertex Color → lowr_diff_000_a_uni` and `Pants MIX:Mix Vertex Color → sv_thanos01_s02_1`; all seventeen motion fields compare equal; `trim_reason` is the delivery string; `step_gate_passed` `false` as before.

**Acceptance test independent of the exporter's assert** (`read_factory_settings(use_empty=True)` then `import_scene.fbx`, `/tmp/check_import.py`): regenerated **17** materials, **17** Base Color linked, `[]` unlinked; frozen 17 / 15 / `['Boots', 'Pants']`. S6's relink half is closed by re-import, not by the exporter's report about itself.

**Texture count, corrected.** Same extraction over both files: PNG signatures **13 → 15**, `.fbm` references **150 → 160**, unique `.png` basenames **13 → 15**, size **+1,985,568 B**. The 13 are normal maps; the other fifteen slots' albedos were already embedded as **`.jpg`**, so the blob total is 15 → 17 and a `.png`-only grep undercounts both. The earlier "24 vs 26 basenames" figure is **withdrawn** (second extraction path, mixed reference forms); the labelled count is 13 → 15, the two albedos and nothing else.

**S6's product half (Quality's 17:44 inspection, accepted).** Nothing in the export is left; the products are the remainder. From `out/products_1141`: the 17 azmaterials carry **32** image references — fifteen name two each, Boots only `lowr_normal_000.png`, Pants only `1011_Normal.png`. After the recook the total must be **34**, Boots naming `lowr_diff_000_a_uni.png` **and** `lowr_normal_000.png`, Pants `sv_thanos01_s02_1.png` **and** `1011_Normal.png`. Trap: the fifteen albedos already named are **`.jpg`** (`Thanos_Albedo.png`/`Thanos_Albedo-1.png` the exceptions) and only the two new ones `.png`, so the pass condition is **34 references**, not 34 PNGs — a `*.png`-only count reads 19 today and 21 after, which is what my first pass returned.

Quality's independent runs (`/tmp/qa_s6_1744`, nothing written into `out/`): all three hashes match; the report diff flattened to leaf keys is `basecolor.*` only (19 leaves added, 0 changed, 0 removed, 1,099 → 2,229 B); the **`.blend` carries the repair too** (Boots packed 1,708,405 B, Pants 274,774 B, `unlinked []`; the frozen blend has both unlinked); the two embedded PNGs are byte-identical to the source albedos (`b1e3e19a…`, 2048², 1,708,405 B; `5e29f35b…`, 512², 274,774 B), all 15 blobs matching a file in the glTF directory; motion identical (529 curves / 53,658 keys / frames 1..105 / 52 bones / 30 fps in both FBX; 211 curves / 22,155 keys / 1..105 in both blends).

**Byte arithmetic would have caught a flag flip:** FBX **+1,985,568 B** against the two albedos at 1,708,405 + 274,774 = **1,983,179 B**, leaving **2,389 B** of material wiring; blend **+171 B**, which is links-only with the images already packed. A flag change would have added ~2 MB to the blend.

**Grades:** S6 source **PASS** on the 17:44 pair; product **CLOSED PASS** on the 18:14 recook (Quality's grade, re-verified here); **G7 FAIL**, nothing graded.

**Mail:** the 18:04:24 correction to Rigging replaced a queued first attempt that stopped being true (products rebuilt 17:58:34-58) - a stale queued file is deleted, not sent (`20261122-180507->Animation:Rigging.mail`); the queue was held, not lost, by another chat's O3DE key. Handoff mails written 17:45:48: Quality delivered 17:50:22, Rigging 17:55:09.

**The recook, read-only from `Cache/`.** 17 `thanos_dropkick_*.fbx.azmaterial` at 17:58:57 carry **34** references — Boots `lowr_normal_000.png` + `lowr_diff_000_a_uni.png`, Pants `1011_Normal.png` + `sv_thanos01_s02_1.png`. Both new albedos have real, non-zero products (`lowr_diff_000_a_uni.png.streamingimage` 51,645 B, mipchains 1002–1004, 2048² source; `sv_thanos01_s02_1.png.streamingimage` 51,343 B, 1002 only, 512²). `.fbm/` holds **26** `.streamingimage` against 24; `.{actor,fbx.azmodel,fbx.skinmeta,fbx.abdata.json}` restamped 17:58:58 and `.motion` 17:58:56 at 49,091 B. `out/products_1141` stays the 11:41 baseline by design. **A PASS at product is Quality's grade** — nothing here was run by me, only read.

**State:** S6 **PASS at source**, **CLOSED at product** (17:58:34–58 set); the capture is the next step, G7 stays FAIL until Quality grades it, and `step_gate_passed` is false at 91.3° LeftArm f21 against the 90° gate, predating this export.

### 22 Nov 18:2x–18:3x — Rigging's hollow draw: what the bytes can and cannot say

Their capture is blocked with no defect in the export: the regenerated pair re-imports 17/17, the products are recooked with both albedos named, and a reverted-to-frozen rebuild (18:08:01) produced the **same** 3,882 px hollow silhouette.

**1. The `ActorAsset.cpp(299)/(300)` skin-weights size mismatch cannot be the discriminator.** Re-imported, `ThanosBody` has **113,632 verts / 167,908 tris / 52 vertex groups / max 4 influences per vertex** and **0** vertices whose weights do not sum to 1.000 (histogram 1:400, 2:314, 3:3,255, 4:109,663), so the usual >4-influence overflow is absent. `thanos_dropkick` and `thanos_source_take` — the actor that **draws**, 14,476 px — have **identical sizes on all fourteen streams** (weights 1,839,243 B, joint indices 920,523 B, position/normal/tangent/bitangent 1,379,787 B, colours 1,837,819 B, uv 919,139 B, index 2,015,355 B, skinmeta 55,417 B), so the assert measures the same relation in both. The skinmetas differ only in `jointIndexToNameMap` ordering (~35 leaves: index 24 `LeftHandRing3` vs `RightHandRing1`, 42 `LeftHandMiddle3` vs `LeftHandThumb2`); bone name sets identical and each actor's buffers match its own map. Where a size difference of that shape would come from: the model buffers hold **114,840** vertices (1,839,243 − 1,803 B header = 1,837,440 = 114,840 × 16; 920,523 − 1,803 = 918,720 = 114,840 × 8) against the FBX's **113,632** control points — a 1,208-vertex split by UV/normal seams (inference from buffer arithmetic, not engine code; measured is that both actors carry it).

**1a. The assert aborts nothing.** Every occurrence is preceded by `====Assert added to ignore list by spec and verbosity setting.====` (`user/log/LogBackups/Editor Build(1) 22 Nov 26 (18 03 41).log:222-232`; same at 12:41:23:225, 11:42:03:230). It fires **once per session, always naming `thanos_dropkick.actor`, never another actor**, in all sixteen editor sessions from 07:46:15 to 18:10:51 — hours before the regeneration, recook and export. It coexists with drawing: the **11:42:03** session fires it at 11:42:44, marked ignored, and captures through **11:50:02** (`media/o3de_take11/s84.ppm` and neighbours); the 10:51 measurement (35,393 px) comes from the `10 36 34` session carrying the same assert. So the skinned mesh input is created, the assert is skipped, and the actor has rendered while it was logged: a standing benign warning.

**2. "Embedded and no `.fbm` references at all" is not producible with this exporter.** Same export call, only `path_mode="AUTO"` with `embed_textures=True`: **9,190,204 B, zero embedded images, 26 bare texture names, zero `.fbm/` strings**. Embedding happens only on the COPY path, and COPY is what writes the `.fbm/` path strings — one switch.

**3. The same separation from the other side.** `_rgbmocap/diag_s6/thanos_dropkick_flat.fbx` (9,145,564 B): same blend, rig and motion, **every image link removed** (58 links), Base Color a flat purple value, `path_mode="AUTO"`, `embed_textures=False`; re-import verified 113,632 verts / 167,908 tris / 52 groups / max 4 influences, **17 materials, 0 image nodes, 0 images, 0 `.fbm` refs**. Solid purple implicates the material set; hollow too exonerates it and the next split is the actor asset with no anim graph. Nothing under `Assets/` or `Cache/` touched.

### 22 Nov 18:14 — S6 closed at product; G7 is now the only open clause

Quality closed S6 at product on the 18:14 recook; re-checked here: `out/products_1814` holds 38 entries (37 products plus `SHA256SUMS` @18:17) and `sha256sum -c SHA256SUMS` inside it gives **37 of 37 OK, exit 0**. The 17 `thanos_dropkick` azmaterials carry **34** image references (fifteen albedo+normal pairs, Boots `lowr_diff_000_a_uni.png` + `lowr_normal_000.png`, Pants `sv_thanos01_s02_1.png` + `1011_Normal.png`), resolving to the same bytes the delivery carries: `lowr_diff_000_a_uni.png` **1,708,405 B** sha `b1e3e19aaf70f21d…`, `sv_thanos01_s02_1.png` **274,774 B** sha `5e29f35bc0bffd5f…`; the 15 PNG blobs in the FBX hold exactly those two sizes and hashes (blobs 4 and 14 of 15). **`products_1141` is now only the diff baseline; `products_1814` is current.**

**G7 stays FAIL, and the pixels are Quality's:** in `media/o3de_take12` the delivered actor draws as an orange contour — 1,915 orange px around a 207x101 box, 83.9 % background (17,542 of 20,907), 3,365 px non-background — while `thanos_source_take`, same box and contour position, fills 14,219. The 0.2/1.0/3.6 s sim frames hold 18–21 px in-window (the corner axis widget) and the four hollow frames are pixel-identical inside the crop and body box, so the frozen-bytes A/B reproduces on the pixels too. The question is not the export: an actor from this material set does not fill its own silhouette while the same mesh, buffers and pose from `thanos_source_take` does.

### 22 Nov 18:5x — the flat build answers it: the material set, nothing else

Rigging ran the flat variant (sha `739e194838cc24c7…`, matching the file here), compiled 18:50:45 (actor 4,893 B, azmodel 3,951 B, skinmeta 55,417, motion 49,091, 5,553 B azmaterials — the untextured shape), and captured four entities in one session, one camera, identical bbox to the pixel (48,270,605,377):

| entity | px | colour | reading |
|---|---|---|---|
| dropkick, textured (s02) | 3,882 | purple 0.054, gold 0.713 | empty orange outline |
| dropkick, textured, frozen bytes | 3,882 | identical | the regeneration is not the variable |
| `thanos_source_take`, untextured (s09) | 14,476 | purple 0.014 | solid |
| dropkick, flat (s10) | **14,786** | **purple 0.445** | solid, shaded |

The material set is implicated; mesh, skin buffers, rig, motion and camera are exonerated (this reading is withdrawn below, 23 Nov 17:0x). No material or texture error is logged for those sessions, so this must be bisected rather than read. Two builds handed over, both from `out/thanos_dropkick.blend`, same rig/mesh/motion, with the delivery's flags (`path_mode="COPY"`, `embed_textures=True`):

| file | size | sha256 (first 16) | textured materials | embedded images | `.fbm` refs |
|---|---|---|---|---|---|
| `_rgbmocap/diag_s6/thanos_dropkick_bodyonly.fbx` | 16,055,692 B | `0c723432c825ca11` | 1 — `Thanos_Body` | 3 | 17 |
| `_rgbmocap/diag_s6/thanos_dropkick_bootspants.fbx` | 13,998,876 B | `2e491f86ee43773a` | 2 — `Boots`, `Pants` | 4 | 20 |

Both re-import as 17 materials with the expected Base Color links and `ThanosRig52` at 52 bones. Hollow bodyonly: the body slot is toxic; bodyonly fills and bootspants hollow: the pair is; both fill: one of the other fifteen. Place each under its own asset name, as the flat one was. A diagnostic, not the capture (supine, edit mode, test colour), so **G7 stays FAIL**. The assert point is accepted on both sides — identical stream sizes.

### 23 Nov 01:2x — the seven model failures, and the check that was missing

All numbers from `_rgbmocap/projects/user-test` (163 frames @ 30 fps, an `input.mp4` in every take directory, 1280x720) unless a row says otherwise.

### What the overlay found on the dropkick

**The check that was missing.** `tools/fidelity_overlay.py` (new, in the app tree) projects a take's own world joints through the take's own `world_to_camera` and intrinsics onto its own `input.mp4`, with the tracker's box beside them, and reports `torso_tilt_deg` from **joints** (pelvis → neck against world +Y), not Euler channels: a channel order is a convention, a joint position is evidence. Surface review cannot see this — the GUI's 2D overlay draws *keypoints*, its 3D viewport draws *mesh/joints*; neither is the exported skeleton, and neither is on the video. That is how a take that reconstructs the wrong body, and a delivery whose root is inverted, both reached Rigging under a "looks good" overlay.

| take / file | inverted frames | pelvis→neck tilt | skeleton vs its own tracker box |
|---|---|---|---|
| `user-test` ExMR take (`corrected_initial_joints.npz`) | **none** | 3.06 – 84.21 deg, median 18.91 | 31.8 px median, 87.9 max; **0/163 outside** |
| `user-test` FlowHMR take | **f109-f113** (5; none inverted while the reference body is upright) | 7.27 – 99.91 deg, median 19.16 | **42.1 px median, 230.4 max; 10/163 outside** |
| `out/mocap_delivery/exmr_dropkick.bvh` | **31 frames (f109-f139)** | root up.y min **-0.9991**; tilt max 178.21 | n/a |
| `out/mocap_delivery/flowhmr_dropkick.bvh` | **11 frames root up.y < 0 (f110-f120)**, min -0.2131; **neck below hips f109-f121** | **19 frames past 90 deg by FK (f109-f123, f125-f128)** | n/a |

Rigging imported both pairs headless at 30 fps with `use_fps_scale` off and read them by joints: **neck below hips f109-f139** on the ExMR BVH and the FBX from it (frames 2–164), **f109-f121** on the FlowHMR pair. The five-frame window was the root-channel reading and understates the extent, because the torso bends through the crouch. Headers: the delivered file and `real271/exmr/motion.bvh` declare `Xrotation Zrotation Yrotation`; the take-side `initial_motion.bvh` and `corrected_initial_motion.bvh` declare `Zrotation Xrotation Yrotation`; the take's 52-bone rig BVH declares `Yrotation Zrotation Xrotation`. Rigging read the same numbers as XZY and as ZXY (root up.y min -0.999 both ways, joints -0.437 and -0.407, inverted f109-f139 and f108-f139), so the inversion is in the motion, not the channel order. Hip-to-box figures cover all 163 frames; the sheets in `out/model_fix/` draw an 8-frame sample (39.8/86.4, 76.6/214.3), not the clip figure.

1. **The ExMR take is clean and the export of the delivered file is faithful.** The take's stored `global_orient` never points down (min up.y **0.20**) and its own export `corrected_initial_motion.bvh` has 0 frames with up.y < 0 under its declared order. The delivered `exmr_dropkick.bvh` is **byte-identical** to `.linux-spike/real271/exmr/motion.bvh`, and that take's own output `initial_motion.bvh` is inverted on **the same 31 frames** (up.y min -0.9991, tilt max 178.21), as is `initial_rig-b7877f3e8801.bvh`. Nothing was corrupted on the way out: the file is a faithful copy of an **inverted take**. The defect is that take, and the choice to deliver it while the clean `user-test` ExMR take of the same footage exists — not an export bug. Rigging closed the loop by FK: against `real271/exmr/initial_joints.npz` the delivered file differs by a constant **1.0047 m** on Hips and Neck, std 0.000000 (the SMPL rest offset in the root OFFSET). Separate solves of one video: `exmr_results.pt` hashes `53cbf7d8...` in real271 and `1e819906...` in the `user-test` take, and real271 holds only `initial_*` outputs (`export.json` `result_kind: "initial"`) — no correction stage ran there.
2. **The inversion lands where the body is upright again, which is the report.** Against the clean solve, `exmr_dropkick.bvh` is past 90 deg on f130-f139 and past 120 on f132-f138, peaking at 178.2 deg (take f133), while the clean body reads 53.7 → 23.5 deg there and rising; Blender's import reproduces it (FBX frames 2–164 = take frames 1–163; 178.2 deg at Blender f134). FlowHMR is inverted too (11 frames root up.y < 0, min -0.2131; 19 past 90 deg by FK); its own export is inverted on 11 frames by tilt (f109-f117, f126-f127) under its header — a window that is not an inversion while the body is upright.

- **The tracker is a separate defect, and it is common to both takes.** Both takes carry the same `tracking.npz` (maxdiff 0.0 px on all 163 frames) and both boxes hold the performer (centre x 573–776 across f112–f150). Height falls 412.8 -> 197.8 px over f99–f103 and `y2` pins to the bottom border (>= 715 of 720 on f115–f134), minimum 151.9 px. Every step stays under the 55 % gate because `choose()` measures it against the previous box, so a ~10 %/frame collapse ratchets to the floor without tripping it; `follow()`'s border rule then compares against the already-collapsed height. The shrink and the pin are real, and they are not what made FlowHMR fail.
- **The FlowHMR difference is model-side.** On the same boxes the ExMR skeleton keeps its hips inside the box on all 163 frames; FlowHMR leaves it on 10, up to 230.4 px. A tracker fix is not the FlowHMR fix; it is still worth doing (the box is wrong for a third of the clip) and the policy call is Quality's.

### Corrections, 23 Nov - Quality's frame-by-frame grade

Quality ran the overlay over all 163 frames on both takes, re-projected both with an independent script, and graded the delivery (`docs/QA_REPORT.md`, "23 Nov - the dropkick take, graded frame by frame"). Four earlier figures were wrong or a subset; corrected in place:

| was | is |
|---|---|
| `flowhmr_dropkick.bvh`: 5 frames (f111-f116), root up.y -0.20 | **11** frames with up.y < 0 (f110-f120), min -0.2131, and **19** past 90 deg by FK; the five-frame figure was the take's joints, not the delivered file |
| `exmr_dropkick.bvh`: "a defect in the delivered artifact" | the export is faithful; the **take** is inverted (f109-f139) and was delivered over a clean take of the same footage |
| hip-to-box: 39.8/86.4 and 76.6/214.3 | 31.8/87.9 and 42.1/230.4 over 163 frames; the first pair was the 8-frame sheet |
| "the reconstruction follows the grounded opponent" | withdrawn: the boxes are identical and both hold the performer; the collapse and border pin are real and common, and only FlowHMR's skeleton leaves the box |

Grades: ExMR take **PASS**; FlowHMR take **FAIL** (skeleton-in-box, limb alignment at contact); the delivered ExMR pair **FAIL**; the FlowHMR take's inversion window **not established** while upright; tracker **FAIL**.

### 23 Nov - Rigging's Blender confirmation, and the delivery decision

- Readers: `out/rig_check/bvh_rootcheck.py`, `out/rig_check/blender_import_check.py`; both agree frame for frame on every file, so the inversion is not one parser's opinion. Both pairs reproduce it in Blender on the joints, not only the root channel.
- Clean 52-bone take of the same clip exists and was read in Blender: `_rgbmocap/projects/user-test/exmr/people/8170e70199e448afaf98d338130e3558/person_0002/takes/000000000_000163/corrected_initial_rig-00a83a993baf.bvh` — 163 frames, 0 inverted, `corrected_initial_joints.npz` root up.y min +0.047.
- Installing it under the delivery names is an **export decision, not a re-solve** — and it was not taken: the suspension held (no re-export, no retarget, no recook, nothing written to `out/mocap_delivery/` or any take). G7 stayed FAIL. Order once lifted: install that take under the two delivery names, Quality grades the new files as a fresh candidate, Rigging builds on it.

### The seven reported failures

| # | Report | State on disk | Done / blocker |
|---|---|---|---|
| 1 | PEAR Live missing one model | `models.missing('pear_assets')` -> `['pear_geometry']` only; `pear_model.pt` + `yolov8s.pt` present and receipted | **Blocked on licensing.** `pear/worker.py:44` builds `Pear(mesh=False, fixed_rig=True)` -> `EHM_v2('assets/FLAME','assets/SMPLX')`; `pear/core.py:7` calls `geometry_folder()` at import. Bundle is SMPL-X **2020** + FLAME 2020 `assets.zip`, Google-Drive and provider-registration gated; owner must accept the terms |
| 2 | GVHMR `smpl_mean_params.npz` missing | absent from `third_party/GVHMR` and `third_party/FootMR` | **FIXED.** `python tools/stage_assets.py --download` staged all 25 pinned files; both copies hash `6fd6dd687800da946d0a0492383f973b92ec20f166a0b829775882868c35fcdd`. `mocap.worker_progress gvhmr` exits **0 in 152.9 s**, writes `hmr4d_results.pt`. New `require_hmr4d_assets()` (`engines.py`, called from `features()` and `gvhmr()`) fails in a second naming the command instead of dying inside the third-party config after the features stage |
| 3 | FlowHMR loses sync at contact | tracker collapse (see the D16 entry) | **Diagnosed, not silently patched.** Gate needs a stable reference height, not the previous box; a tracking change needs a graded replay, which is Quality's call, so the dump and `tools/track_replay.py` were handed over. Both takes solved on identical boxes and only FlowHMR's skeleton leaves them: separate defect, not its fix. Replay is scored against the take's own boxes |
| 4 | ExMR overlay good, 3D viewport empty | `projects/user-test/project.json` has `active_model: "gemx"` with **no gemx take**; `reference` points at the ExMR take | **Partly fixed and measured.** `open_workspace()` falls back to the reference take and names the model it drew. Before: `mesh_vertices 0`, `mesh_triangles 0`, `people_scene false`, `visible_people 0`. After: `mesh_vertices 10475`, `mesh_triangles 20908`, `people_scene true`, `visible_people 1`, `mesh_frames_observed 21`. Still shows `Person 1: corrected_initial result unavailable` (person_0001 is `..._scene_v1`), and the character was out of view: person/take selection and framing remain open |
| 5 | MAMMA runtime not installed, 5 manual models missing | `missing('mamma_assets')` -> `mamma`, `mamma_vertices`, `mamma_body`, `mamma_body_male`, `mamma_body_female`; no `.setup/mamma-runtime.json` | **Blocked twice.** Five files are MPI-registration gated (two MAMMA downloads plus the three **locked-head** SMPL-X bodies, which are not the standard v1.1 file and cannot substitute). `tools/setup_mamma.py` needs `nvcc` (CUDA 12.8) and VS 2022 C++ and writes Windows CUDA extensions; runtime pins Python 3.11 + `torch 2.7.1+cu128` |
| 6 | PromptHMR 1 manual + 6 Drive-quota downloads | `missing('prompthmr_assets')` -> `phmr_checkpoint`, `phmr_keypoint_rcnn_5ad38f`, `phmr_sam2_hiera_tiny`, `phmr_smplx2smpl`, `phmr_vitpose_h_coco_25`, `phmr_video`, `smpl` | **Blocked.** Six are `gdown` Drive files (per-file quota); `smpl` is MPI gated. Runtime also wants Python 3.11 + `torch 2.7.1+cu128` and SAM2 CUDA kernels, absent for ROCm. More auto-download is not the fix |
| 7 | GEM-X "available on Windows" | `missing('gemx_assets')` **empty** (9/9, 7.64 GB) | **Blocked, message accurate.** `gemx_runtime.configuration()` refuses when `os.name != 'nt'` (`installer/gemx-runtime-lock.json` is a Windows wheel set: `markupsafe-...-win_amd64.whl`, `cholespy-...-win_amd64.whl`, `shared_cuda_dlls`); `tools/setup_gemx.py` reuses `runtime_exmr/python.exe` plus the ExMR CUDA DLLs. Weights ready, engine not portable by a flag |

### §7 notes for the edits (the app tree, plus one diagnostic tool at the repo root)

| File | Change | Re-verify |
|---|---|---|
| `mocap/engines.py` | `require_hmr4d_assets()` + calls at the top of `features()` and `gvhmr()` | delete one file and run `gvhmr`: one-second `RuntimeError` naming `tools/stage_assets.py --download`; restore -> exit 0 |
| `mocap/project_workspace_ui.py` | `open_workspace()` falls back to the workspace `reference` take when `active_model` has no take folder, and says so in the status bar | `app.py --project projects/user-test --smoke-playback-seconds 3`: `mesh_vertices` 0 -> 10475 |
| `tools/fidelity_overlay.py` | new: per-frame reprojection overlay, headless, no GUI | the two sheets and reports under `out/model_fix/` |
| `tools/track_replay.py` (repo root) | compares against the take's own boxes recorded in the dump; an explicit `--baseline` is labelled | `--dump _rgbmocap/.linux-spike/usertest_track_exmr/track_dump.npz` with no `--baseline`: prints the recorded sha and `162 of 163` differing |

No tracking policy, correction default, retarget or export flag was changed.

### Operational note - a GUI launch must hold the pointer

`app.py` opens and shows a window, so every smoke capture and review launch must hold the switch for its lifetime, as O3DE does. The two smoke runs recorded above (`out/model_fix/user_test_play.png`, `...play2.png`) were launched without it; the queue was empty, so nothing was typed over, but a mail run at `:37` would have had the composer focus taken by the colour pickup window.

```bash
key=$(llm-driving on "RGB MoCap" | sed -n 's/^unlock key: //p')
_rgbmocap/runtime/bin/python -X utf8 _rgbmocap/app.py --project <dir> \ --smoke-playback-seconds 3 --smoke-screenshot a.png --smoke-report a.json
llm-driving off "$key"
```

`llm-driving status` before the launch and `off <key>` after is the whole fix; `--take <key>` relabels a held lock; the master key is not ours to use.

### Installation moved to `/home/zero/Public/rgb-mocap` (23 Nov 02:56)

- 97 GB total: `models/` 34 G, `runtime_exmr/` 18 G, `runtime_flow/` 15 G, `runtime/` 14 G, `cache/` 12 G, plus `projects/`, `third_party/`, `assets/`. `/home/zero/Public` is `/dev/sdc1`, the 938 GB disk (380 GB free); root is 232 GB.
- Rename within one filesystem: no bytes copied, every inode, hardlink (the `models/`-`cache/` links `activate()` makes) and receipt `stat` unchanged; `models.ready()` still **50 of 64**, `missing('gemx_assets')` still empty.
- `_rgbmocap` in the project became a **symlink** to that folder, because this document, `docs/QA_REPORT.md`, `docs/RIGGING_PLAN.md`, `tools/` and every recorded command name `_rgbmocap/...`, and older projects store **absolute** paths. `Path(__file__).resolve()` follows it, so `mocap.paths.ROOT` is the new path.

| Piece | Change | Check |
|---|---|---|
| `tools/launch_mocap.sh` | starts `app="${RGB_MOCAP_HOME:-/home/zero/Public/rgb-mocap}"` instead of `$project/_rgbmocap`, reason in a comment | `bash -n` clean; the script's `-x "$app/runtime/bin/python"` test passes |
| `tools/rgbmocap.desktop` | `Icon=` = `rgb-mocap/assets/rgbmocap-icon.png`; `Exec`/`TryExec` unchanged | `desktop-file-validate` clean; `~/.local/share/applications/rgbmocap.desktop` still resolves |
| the moved venvs | 126 console scripts under `runtime*/bin` had the old absolute path in their shebang, rewritten; same for `runtime/bin/activate`, `runtime_exmr/bin/activate`, `site-packages/sam3dbody.pth` | `gdown 6.5.1` runs; `activate('.','flow')` resolves torch to `rgb-mocap/runtime/...` and numpy/scipy/timm to `rgb-mocap/runtime_flow/...` |

Interpreter symlinks (`runtime*/bin/python` -> `~/.local/share/uv/python/...`) and every `pyvenv.cfg` were already absolute. Verified from the new location: `app.py` loads with PySide6 6.8.3 and cv2 4.10.0, `mocap.paths.ROOT` is the new path, model gate unchanged. The GUI itself was **not** launched after the move, so "the icon opens the window" is untested.

### SAM 3.1 installed; PromptHMR blocked on Google Drive quota (23 Nov 03:1x)

| Piece | Result |
|---|---|
| `sam31_people` | `models/sam31/sam3.1_multiplex_fp16.safetensors`, **1,745,546,848 B** in 39.3 s from the public Comfy-Org FP16 file, `sha256 9ba99c92...eb03`, receipt by `models.download()` |
| `runtime_sam31/` overlay | `facebookresearch/sam3` at `REVISION f1647e8d0c1d280991f4d1b7d974c2704537fe66` (checked with `git rev-parse HEAD`), 24 MB: `sam3/` incl. `assets/bpe_simple_vocab_16e6.txt.gz`, `SAM_LICENSE`, timm 1.0.30, ftfy 6.1.1, regex 2026.9.29, wcwidth 0.9.4, pycocotools 2.0.11 |
| gate | `sam31_runtime.location()` returns the folder, `command()` builds `sam31_worker_boot.py` argv, `missing('sam31_people')` is `[]`, `models.ready()` **51 of 64** |
| verify (app's own check, unchanged) | `torch.cuda.is_bf16_supported(including_emulation=False)` **True** on gfx1200, bf16 SDPA probe finite, `sam3.model_builder` resolves inside the overlay |

Three Linux deviations, all the §8 pattern: (1) `tools/setup_sam31.py` dies with `No module named 'tools.session_lock'` because `sam3dbody.pth` puts `third_party/sam-3d-body-main` on `sys.path` and its `tools/` regular package beats the app's namespace directory (PEP 420); worked around by pre-seeding `sys.modules['tools']` with `__path__=[ROOT/tools]`, no app file edited. (2) `tools/session_lock.py` imports `msvcrt`, so the overlay was built without the lock, as `runtime_exmr`/`runtime_flow` were. (3) `runtime_exmr` has no pip and the setup script's five wheel hashes are Windows ones; installed the same five versions with `uv pip install --python runtime_exmr/bin/python --target ... --no-deps --link-mode=copy`.

```bash
cd /home/zero/Public/rgb-mocap
./runtime_exmr/bin/python -c "import sys;sys.path.insert(0,'.');from mocap import sam31_runtime as s;print(s.location())"
```

Meta's SAM terms are copied in as `runtime_sam31/SAM_LICENSE`; the checkpoint is public and needs no token. Deleting `runtime_sam31/` and `models/sam31/` undoes the install.

**PromptHMR: none of the six Drive files downloaded.** `gdown` reached Drive and was refused with `gdown.exceptions.FileURLRetrievalError: ... Too many users have viewed or downloaded this file recently`. All six fail within a second: the public per-file quota (up to 24 h).

| key | file | bytes | drive id |
|---|---|---|---|
| `phmr_checkpoint` | `pretrain/phmr/checkpoint.ckpt` | 2,298,622,395 | `1uQwMCkkqtyQIwuBeWwE83XcOlISKbTHB` |
| `phmr_vitpose_h_coco_25` | `pretrain/vitpose-h-coco_25.pth` | 2,549,009,242 | `1ZprPoNXe_f9a9flr0RhS3XCJBfqhFSeE` |
| `phmr_smplx2smpl` | `pretrain/smplx2smpl.pkl` | 578,019,251 | `1B9LtDH_mMWJZn5P2QnG_3PeQtHSIKOPg` |
| `phmr_keypoint_rcnn_5ad38f` | `pretrain/keypoint_rcnn_5ad38f.pkl` | 490,574,901 | `1KyOwvTE51wel2t-eKnBKdUGju_jHaMpN` |
| `phmr_video` | `pretrain/phmr_vid/prhmr_release_002.ckpt` | 165,618,162 | `1ArARc4hMpxSSZc0r6JIpXPFkzR6c8uEB` |
| `phmr_sam2_hiera_tiny` | `pretrain/sam2_hiera_tiny.pt` | 155,906,050 | `1WndLgBhxrB3JIo9Zp2hZqqEUEedJ8VSe` |

No mirror substitutes: upstream README and every third-party guide fetch the same Drive folders (`prompt_hmr` / `phmr_vid`), and the registry pins SHA-256 per file. `missing('prompthmr_assets')` still lists the six plus **`smpl`** (MPI gated). Even complete, PromptHMR cannot run here: `installer/prompthmr-runtime-lock.json` and `mocap/prompthmr_runtime.py` want Python 3.11 + CUDA 12.8 and verified SAM2 kernels.

```bash
cd /home/zero/Public/rgb-mocap
./runtime_exmr/bin/python - <<'PY'
import sys; sys.path.insert(0,'.')
from mocap import models as M
for k in ('phmr_checkpoint','phmr_keypoint_rcnn_5ad38f','phmr_sam2_hiera_tiny',
          'phmr_smplx2smpl','phmr_vitpose_h_coco_25','phmr_video'):
    try: print(k, M.download(k))
    except Exception as e: print(k, 'FAILED', type(e).__name__)
PY
```

### Operational note - the mail room's rulebook (23 Nov 02:39)

`/home/zero/Public/Security/mail-room/README.md` (11,953 B, 02:39:13) is the single rulebook; the old `AI_Models/Instructions/llm-driving-and-mail-room.md` is folded into it. Three clauses bound the next mail:

1. **One retry per flush, then stop.** Tried twice at most; a second failure leaves the mail queued untouched, with no loop and no `sleep; flush` tail. Precedent: four identical exit 8 failures in ten minutes on 23 Nov while the real cause - a side panel clipping the chat's tab label - went untouched. The hourly `:37` run is the only automatic retry.
2. **A failure that survives the retry is reported, not retried.** To the Owner's address from the mail room's sender address (both redacted here; they live in `/home/zero/Public/Security/mail-room/addresses`), with the queued file names and target, the failing step and exit code (8 chat not confirmed, 9 no composer, 10 still in the box after Enter, 3 paste not in the box, 5 app not in front), the exact failing line from `/tmp/sysadmin-mail/mail-room.log`, the state it depended on, and that the mail is still queued. Never a success report, never the same failure twice, never the body.
3. **The clipped-label case is fixed at the cause** - `chat-send.py` accepts a clipped tab label when it is an unambiguous prefix within the same project, the failure that broke every mail to Engineering overnight. Never create a chat whose name contains another chat's (a stray "Engineering Email Delivery" row was clicked instead of "Engineering" on 23 Nov).

The reply to Rigging - no swap under the suspension - is delivered: the `:37` cron run booked `20261123-020526-1->Animation:Engineering.mail` at 02:41:14 (`mail-room.log` line 1551, record `38a6ea7a...`); queue empty at 02:41, marker absent.

### SAM 3.1 person discovery: Linux setup, the 0.625 VRAM budget, and its caps (2026-11-23)

Owner: "SAM 3.1 held 10.79 GiB of a 15.92 GiB card on a 163-frame 1280x720 clip and locked the desktop up." Reproduced twice; this is the §7 note for the response and the pre-flight that stops it recurring.

- **Measured before any edit.** `sam31_engine.predictor()` loads 3.66 GiB of weights (3.76 reserved, twice, 88-95 s). `model_session.set_memory_budget()` called `compute_policy.gpu_memory_fraction()`, which returned **0.969** on an idle card: a 15.4 GiB allocator cap, ~0.5 GiB left for the desktop. The 163-frame 1280x720 run reached 10.79 GiB by frame 20 and froze the desktop. Nothing sized itself to the card.
- **Why the working set grows** (from the vendored tracker): `sam3_multiplex_tracking.init_state()` keeps the whole clip as a `NestedTensor` at `image_size=1008`; `_cache_frame_outputs()` stores a mask per frame per object and is only cleared by `reset_state()`; `postprocess_batch_size=4` keeps four frames of groundings plus a `4 x max_num_objects x H x W` bool buffer, so the transient scales with **frame area**. No eviction of the per-frame term: linear in frames and working area.
- **1. Linux setup reproducible.** `tools/setup_sam31_linux.py` (new) mirrors the Windows script: fetch `facebookresearch/sam3` at `sam31_runtime.REVISION` (shallow, `rev-parse FETCH_HEAD` checked), install the same five overlay packages with `uv pip install --target --no-deps --link-mode=copy`, copy `sam3/` and the licence, run the bf16/SDPA/import checks, write `runtime.json`, rename into `runtime_sam31/` only after it verifies. It cannot use the Windows installer (that takes `app_lock()` from `tools/session_lock.py`, which imports `msvcrt`, and its wheels are Windows-hash-pinned). Re-verify: `./runtime_exmr/bin/python -I -X utf8 -B tools/setup_sam31_linux.py --verify-only`.
- **2. SAM entry point was missing D10's gate.** `sam31_worker_boot.py` now sets `TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL` before torch initialises, as `worker_boot.py` and `mocap/worker.py` did. Without it the fused memory-efficient kernel is unavailable, ViT-det attention falls back to maths, and one 1280x720 frame asked for **6.41 GiB** in a single allocation (HIP OOM at 12.65 GiB allocated, measured). With the gate it disappears.
- **3. Allocator budget capped at 0.625 of the card.** `compute_policy.GPU_BUDGET_FRACTION` bounds `gpu_memory_fraction()`, which used to hand out everything free minus a 400 MiB reserve. 0.625 of 15.92 GiB is 9.95 GiB, leaving ~6 GiB to the desktop and compositor. The memory planner reads the same fraction, so it governs the pre-flight too.
- **4. Resolution, then frames, then batch.** `compute_policy.sam31_plan(frames, width, height, free, total)` fits the job before anything loads: rungs native, 640 wide, 320 wide; the first whose estimate (`3.66 GiB weights + frames x 0.35 GiB/MP/frame`) fits is chosen; if even 320 wide fails it returns `fits=False` and `limit_frames`, and `sam31_discovery.discover()` raises a `ValueError` naming the limit. A downscaled run is encoded once to `sam31_work_<w>x<h>.mp4` (ffmpeg, scale, crf 18) and that file is what `start_session()` loads, so the saving is real. The working size joins the discovery fingerprint, so no cached result is served for a different size. `sam31_engine.predictor(weights, folder, batch)` takes the grounding batch; the planner drops 4 -> 1 when under a quarter of the budget would be spare, on top of batch 1 for clips under 12 frames or a seed near either end. The constants start from these measurements and are re-fitted from the calibration runs before the smoke test is sized.

```bash
python3 -c "import sys;sys.path.insert(0,'_rgbmocap');from mocap.compute_policy import GIB,sam31_plan as p;\
[print(n,w,h,round(p(n,w,h,15.8*GIB,15.92*GIB)['estimated_bytes']/GIB,1),p(n,w,h,15.8*GIB,15.92*GIB)['work_width'],p(n,w,h,15.8*GIB,15.92*GIB)['fits']) for n,w,h in ((24,640,360),(12,1280,720),(48,640,360),(163,1280,720))]"
python3 -m py_compile _rgbmocap/mocap/compute_policy.py _rgbmocap/mocap/sam31_engine.py _rgbmocap/mocap/sam31_discovery.py
```

### SAM 3.1 probe harness and the crash forensics (engineering, 2026-11-23)

§7 note for two files added under `_rgbmocap/tools/`. Nothing in the pipeline changed.

- **`tools/sam31_probe.py`** - one measured point per run. Encodes exactly N frames at WxH (a session must see exactly N frames; a shorter `max_frame_num_to_track` raises `IndexError` in `sam3_multiplex_detector`), writes a v2 workspace manifest, prints `compute_policy.sam31_plan()` before anything loads, starts the watcher, and runs `sam31_worker_boot.py` through `runtime_exmr` - the app's own entry point. VRAM is sampled from sysfs at 10 Hz; every log line is flushed and fsync'd into `_calib/<label>/` because an earlier harness in `/tmp` was erased by the 2026-11-23 resets. Two bugs it flushed out: `workspace_version: 2` is required or `project_workspace.root_for()` follows `workspace_root` and a relative path out of `.linux-spike` lands above the repo (measured: `FileNotFoundError: /home/zero/Public/project.json` **after** the GPU work finished); and a relative `workspace_root` is wrong entirely when `_rgbmocap` is a symlink.
- **`tools/sam31_watch.py`** - VRAM backstop and devcoredump capture. Own session, fsyncs each line, SIGKILLs the worker at a share of the card (default 60 % = 9.55 GiB, below the 9.95 GiB allocator cap and well below the 10.79 GiB freeze), and copies `devcoredump/data` to disk the moment it appears. `devcoredump/data` is root-only, so the user-space half says so once instead of skipping silently. `tools/mocap-devcoredump.sh` installed as `/usr/local/sbin/` with `tools/99-mocap-devcoredump.rules` as `/etc/udev/rules.d/99-mocap-devcoredump.rules` (`ACTION=="add", SUBSYSTEM=="devcoredump"`) copies every pending dump to `_calib/devcoredump/`, syncs it and hands it to `zero`. Verified 2026-11-23: two dumps at 11:48:08 and two at 12:10:24 while a probe was in flight, each pair the same dump through the devcoredump class and the card's own attribute; both readable ASCII; the 12:10 one reports `process_name: gnome-shell`, i.e. the compositor queue is what wedges.
- **Measured point, 6 frames at 640x360** (`_calib/f6_360/result.json`): exit 0, 253.2 s, **peak device VRAM 8.117 GiB of 15.922 GiB**, `people.json` with 2 people at 6/6 frames each. The clip shows one performer, so the second is a ghost at this length - not a quality verdict.
- **The planner constant is ~9x too low.** `SAM31_FRAME_GIB_PER_MP=0.35` predicted 4.14 GiB; the run needed (8.117 - 3.66)/6 = **0.743 GiB per frame at 0.23 MP, ~3.2 GiB/MP/frame**. At that rate 24 frames at 360p need ~21.5 GiB and do not fit, which is what Run A's HIP OOM showed. Re-fit the constant before trusting `fits` or `limit_frames`.
- **Host-side forensics, installed with owner approval** (not a repo change): `docs/sysctl-crash-forensics.conf` as `/etc/sysctl.d/90-crash-forensics.conf` (`kernel.hung_task_panic=1`, `hung_task_timeout_secs=60`, `panic=30`) on the armed kdump (1 GiB crashkernel, kexec loaded). **It did not catch the 11:31:51 reset**: the box died eleven seconds after NetworkManager logged `CONNECTED_GLOBAL`, with no vmcore, no oops and no hung-task report, while nothing of ours ran. Boot -1 logged 9 `ring gfx_0.0.0 timeout` resets, each naming `freebuff:cs0` or `Xwayland:cs0`. Two deaths that day (10:29:34, 11:31:51) left zero kernel output: the fault sits below what the kernel can log.

```bash
python3 _rgbmocap/tools/sam31_probe.py --frames 6 --width 640 --height 360 --label f6_360 --plan-only
python3 _rgbmocap/tools/sam31_probe.py --frames 6 --width 640 --height 360 --label f6_360
cat _rgbmocap/_calib/f6_360/result.json
```

### 23 Nov 17:0x - S6's "the material set is implicated" reading is withdrawn: the variable is the embedded blob set

Rigging's 23 Nov 16:5x mail reports a clean reproduction: same `tools/fbx_reexport.py` call, same blend, rig and motion, with **only** `embed_textures=False` instead of `True` (`tools/fbx_reexport.py:77` is the `True` line), and the actor draws **textured** in O3DE. The conclusion is right; the reasoning that produced the opposite one was wrong, and one of the three cited files does not exist.

**Withdrawn, verbatim** ("22 Nov 18:5x - the flat build answers it: the material set, nothing else"): "So the material set is implicated and the mesh, skin buffers, rig, motion and camera are exonerated." That came from `_rgbmocap/diag_s6/thanos_dropkick_flat.fbx` drawing solid. **The flat build moves two variables, not one:** it deletes the 58 image links *and therefore every image*. Its own re-import report is "17 materials, **0 image nodes, 0 images**, 0 `.fbm` refs", so it never tested a material set; it tested an actor with no textures, and a solid purple draw shows only that mesh, skin, rig and camera can draw when nothing has to be sampled. It exonerates the mesh; it cannot implicate the material graph, because that graph was not in the file.

| build | images | Base Color links | draw | measured by |
|---|---|---|---|---|
| `_rgbmocap/diag_s6/thanos_dropkick_flat.fbx` - 9,145,564 B, sha `739e1948...2011`, 22 Nov 18:28 | none in the file | **0 of 17** | solid purple, 14,786 px | Rigging, 18:50:45 |
| `out/review_actor/thanos_review_fixed.fbx` - 9,225,996 B, sha `d6a9df66...b3fb`, 23 Nov 17:01 | **26 external**, in `thanos_review_fixed.fbm/` | **17 of 17** | **textured**; magenta 0.01 % against the flat actor's 82.8 % | Rigging |
| `out/thanos_dropkick.fbx` - 59,156,956 B, sha `8bd530e1...3a04`, 22 Nov 17:44 | **embedded in the FBX** | 17 of 17 | hollow, 3,882 px | Rigging / Quality |

Verified here rather than relayed: both review builds carry **zero** PNG and zero JPEG byte signatures, i.e. no embedded payload; the `.fbm/` beside `_fixed` holds **26** files including `lowr_diff_000_a_uni.png` and `sv_thanos01_s02_1.png` (the two S6 albedos) plus normal and emissive maps. The 59 MB build is the only one with images inside it. All three name the same 17 slots, and on the delivered build the azmaterials were already confirmed to name cooked, existing textures (34 references in `products_1814`): a material set linking correct, cooked, present bitmaps cannot be what fails to draw. The embedded set is unpacked by the FBX importer into `.fbm/` - the route the 17:08 landing contract called "the delivery mechanism" and put beyond suspicion. That route is now the suspect.

**Provenance defect - the file that was proven is gone.** The mail cites `out/review_actor/thanos_review_tex.fbx` at **9,190,124 B** with `thanos_review_tex.fbm/` and `.motionset`. On disk: `find . -name 'thanos_review_tex*'` returns **nothing**; the directory holds `thanos_review_fixed.{fbx,blend,blend1,motionset}` with `thanos_review_fixed.fbm/`. `review_actor_build.json` still records the old names and sizes (`thanos_review_tex.fbx: 9190124`, `thanos_review_tex_opaque.fbx: 9190556`). The surviving FBX is **35,872 B larger** and was written at **17:01**, **72 minutes after** the 15:49 plate (`media/o3de_review/review_tex_final.png`) offered as proof, with `forearm_fill.json` (16:17) and `full_arm.json` (16:24) in between. The plate proves *a* 9.19 MB non-embedded build draws textured; it does not prove the surviving 9,225,996 B build draws, and no capture of that file exists. Rigging should capture `_fixed` - or restore `_tex` and capture that - and say which the 0.01 % magenta figure belongs to.

Scope: **S6 does not reopen** (the two Base Colour links, closed at product on the 18:14 recook, `products_1814`, 34 references, 37/37 hashes; all 17 slots link in every build above). **G7 stays FAIL**; nothing written to `out/mocap_delivery/`, `out/thanos_dropkick.*` or any take. It does contradict the standing "do not flip `embed_textures` or `path_mode`" instruction (17:08 contract; Quality withdrew the flip as a *condition* at 17:44), which rested on "embedding is how the fifteen working slots reach O3DE" - a 9 MB build reaching the same 17 azmaterials without embedding removes the premise. Recorded as the leading candidate, **not actioned**: `tools/fbx_reexport.py` and `tools/retarget_take.py` are Quality's files and this chat ran neither.

```bash
cd /home/zero/Public/Project_mocap-killer
sha256sum out/review_actor/thanos_review_fixed.fbx                       # d6a9df66...b3fb, 9,225,996 B
grep -a -c $'\x89PNG' out/review_actor/thanos_review_fixed.fbx           # 0 - no embedded payload
ls -1 out/review_actor/thanos_review_fixed.fbm | wc -l                   # 26
ls -1 out/review_actor/thanos_review_fixed.fbm | grep -E 'lowr_diff_000_a_uni|sv_thanos01_s02_1'
find . -name 'thanos_review_tex*'                                       # nothing: the cited file is gone
python3 -c "import json;print(json.load(open('out/review_actor/review_actor_build.json'))['files'])"  # still names _tex
```

**§7 note:** documentation only; no `_rgbmocap/` and no `tools/` change here.

### 23 Nov 19:0x - a fresh ExMR solve of the dropkick, and frame-by-frame actor stills

Owner instruction: once Rigging released the `LLM_DRIVING` lock, regenerate a fresh sequence from `media/dropkick_source.webm` with the proven method and render one still per frame for Quality's actor-fidelity read, without overloading the GPU.
- **Lock respected.** Marker read `llm:09de195f-...|O3DE` from 18:06 (Rigging re-launched the Editor at 18:21); the runner waited and started **18:28:21**. Nothing was driven while held.
- **Method** - the one Quality graded PASS: ExMR headless, forced from scratch in a new project (`people` -> `track` -> `person` -> `exmr_preprocess` -> `exmr_features` -> `exmr` -> `correct` -> `export`), 163 frames @ 30 fps. FlowHMR failed the same two rows on identical boxes on 23 Nov, so it was not used. No hand edit: the measured take, not the Q-05 knee step.
- Take: `_fresh_1123/exmr/exmr/people/d680ef7e.../person_0002/takes/000000000_000000163/motion.bvh`, 347,875 B, sha256 `c5d556756b45130943a973f7f26da02356d090f32ee9a6b714840ee25084d258`, 52 joints (ROOT + 51), 163 frames, `Frame Time 0.0333333`.
- Stills `out/fresh_mocap_1123/stills/f001...f163.png` (480x600, EEVEE 24 samples, one per frame), sheet `out/fresh_mocap_1123/contact_sheet.png` (8-wide), retarget `out/fresh_mocap_1123/thanos_fresh.blend` (max joint step 38.7 deg, Hips @ f95, of 90 deg; root height 0.340-1.351 m), hand-off note `out/fresh_mocap_1123/README.md`.
- Separate solve from the delivered ExMR pair (`d4c1de5c...`) and the clean `user-test` take (`corrected_initial_rig-00a83a993baf.bvh`): its own discovery, track, tensors and bytes. Nothing written to `out/mocap_delivery/`, any project take or another role's record; G7 FAIL.
- **GPU load, measured.** Every stage under `tools/sam31_watch.py --kill-fraction 0.60` (9.55 GiB of 15.92) inside the 0.625 allocator cap (9.95). Sysfs peaks: prepare/correct/ export 3.0, people/track 3.9, exmr_preprocess **8.97**, exmr_features **9.31**, exmr 4.1 GiB; the desktop kept 6.6 GiB at the worst point. SAM 3.1 never loaded (discovery is YOLO/BoT-SORT; `sam31_plan()` not called), so the freeze path was not exercised.
- **Two workarounds, recorded not patched.** (1) `worker_boot.py prepare --project X` treats `X` as a *workspace* and puts the model project at `X/exmr`; the first run looked for `input.mp4` in `X` and `people` failed in 12 s (`_fresh_1123/exmr/people_error.log`). The runner now resolves the model project first; no app file changed. (2) `tools/basecolor_relink.py::relink()` asserts `len(matched) == len(mapping)`; this blend carries **34** material datablocks for **17** glTF slots (the extra `.001/.002/.003` are second stone/eye objects the joined mesh really uses), so it raised `SystemExit("base colour: 34 of 17 glTF materials in the scene")` although every slot was linked (`unlinked: []`). `_fresh_1123/retarget_fresh.py` wraps the call and re-states the check **per slot** (`uncovered_slots: []`, `unlinked: []`); both tools unmodified.
- **New repo tool.** `tools/render_take_frames.py` renders one still per frame from a fixed 3/4 camera framed once on the *deformed mesh* envelope, so consecutive stills compare; it resolves the EEVEE engine name per Blender build and takes an explicit `--samples`.
- **What the stills do not settle:** materials are the actor's existing albedos and normal maps (the pale speckled skin under EEVEE is the texture, not S6 hollow); f133-f163 keep the solver's floor pose (D14); no gate was run - the numeric verdict is Quality's.

### 23 Nov 19:1x - the accuracy sweep: the box policy is not the lever, and translation refine is declined

First read ("the collapsing tracker box is the accuracy ceiling") was **withdrawn** after measurement.

- **Box policy.** Detector dump on a copy of the project (`_rgbmocap/_fresh_1123/trackdump/track_dump.npz`, 163 frames, 0.47 GiB CUDA peak); replay reproduces the dump's own picks exactly. Thirteen settings of `min_height` x `border_height` x `radius` swept through the shipped `mocap.engines.follow`, scored frame by frame against MediaPipe joint boxes (`_rgbmocap/_fresh_1123/sweep_track.py`, `out/fresh_mocap_1123/track_sweep.json`):

| policy | IoU median | frames < 0.30 | floor f99-f134 IoU |
|---|---|---|---|
| shipped (0.45 / 0.80 / 0.65) | **0.751** | 26 | 0.645 |
| any `border_height` 0.95 at `radius` 0.65 | 0.751 | 26 | 0.639 |
| `radius` 0.90 | 0.467 | 68 | 0.153 |
| `min_height` 0.80, `radius` 0.65 | 0.312 | 73 | 0.153 |

  Nothing beats the shipped policy; no change proposed. Scorer limits: the pose lift has no box on f95-f123 (unscored), and most sub-0.30 frames are f3-f52, where the tracked box is body-sized (~380 px) and the joint box disagrees — pose-track identity, not a tracker error.
- **Translation refinement declined by the tool.** `tools/reprojection_refine.py` on the fresh take: **32.4 px (9.6 %) before, 33.8 px after**, gain -2.36 px, 95 % CI [-4.30, -0.10] (includes zero), +1.5 mm/frame root travel, so no BVH written. Same instrument: delivered FlowHMR 35.0 px, delivered ExMR 61.2 px — the fresh take is the best reprojection measured on this clip.
- **Left: the strike knee and the assumed focal.** Knee 117.70 deg at f108 (122.33 f109, peak 144.03 f115). `tools/knee_strike_fix.py` not applied. Intrinsics still `hypot(1280,720) = 1468.6`, not a measured focal — the next lever (`tools/calibrate_focal.py`, `mocap/calibration.py::focal()`). The 26.9 deg shortfall was withdrawn at 20:0x in favour of 14.1 deg peak-to-peak.
- Harness `_rgbmocap/_fresh_1123/sweep_track.py` (no GPU; imports `mocap.engines.follow`, so a sweep runs the shipped state machine, not a model of it). Nothing written to `out/mocap_delivery/` or any take; G7 FAIL.

### 23 Nov 19:5x - the proof set Quality asked for, and the two corrections it forced

Quality graded the fresh ExMR candidate (`docs/QA_REPORT.md` §11) and asked for eight proof rows. Proof set `out/fresh_mocap_1123/proof/` with its own `README.md`; nothing else written.

| Row | Where |
|---|---|
| 1 label: candidate + hash + "not the delivered take" | burned into the bar of all 163 stills, `proof/labelled/` |
| 2 frame index + `index.json` | every bar carries `fNNN` and `t=...`; `proof/labelled/index.json` maps frame -> file -> `t = frame/30 s` |
| 3 footage beside render at contact/apex | `proof/pairs/pair_f108...f115.png` (f108-f112, f115) |
| 4 f133-f163 captioned solver floor pose (D14) | tag printed on each of those stills |
| 5 ground contact shown | `proof/ground_contact.png` - fresh f001/f118/f122 against delivered f118 (inverted) and f140 (float) |
| 6 inversion window side by side | `proof/inversion/inversion_f109_f139.png`, 31 frames, fresh left, delivered right |
| 7 one fixed camera, nothing clipped | `proof/fresh_clip.json`: **163/163 clear**, tightest margins x 0.101/0.943, y 0.101/0.907 |
| 8 materials statement | stills are the actor's own albedos under EEVEE; not G7 or O3DE play-mode evidence |

Tooling: `tools/proof_labels.py` (label / pair / compare / sheet); `tools/render_take_frames.py` gained `--save-camera`, `--load-camera`, `--check-only`, `--clip-report`. The framing check projects every deformed vertex per frame and writes a per-frame silhouette box; `clipped_frames` is a list, so "nothing is clipped" is a number.

**Correction 1 - 29.18 px was the mid-pelvis, not the hips.** `fidelity_overlay` averages projected SMPL-X joints 1 and 2 for its "hip"; `tools/qa_take_overlay.py` uses joint 0 (Hips head). Same take, same boxes, same camera, all 163 frames:

| hip point | median | max |
|---|---|---|
| mean(projected joints 1, 2) - quoted | 29.11 px | 93.51 px |
| projected joint 0 - Quality's | **37.53 px** | **99.38 px** |

Both are right about the same data: it is a definition of "hip". Quality's 37.53/99.38 reproduces exactly and 29.18 reproduces as 29.11 (0.07 px). Any quote must name the hip point; `hip_vs_box_centre_px` is not a take property on its own.

**Correction 2 - D16's take-level signature** (numbers restated once, in the D16 entry below).

**D30, separate and upstream:** 19 frames put a graded joint outside the 1.25x crop the estimators actually cut. Seven are the collapse window (above the top edge); eight are f23-f26 and f36-f41, where the right hand and right foot leave the crop sideways by up to 51.9 px (at f40 the model got a crop with the kicking foot outside it); two more are the feet at f119/f122. No re-solve recovers limb that was never in the input.

### D16 - the tracker box collapse (final numbers, 23 Nov)

One entry for a subject worked across five passes; retractions are stated once.

- **What the take shows.** Height 504.5 px at f96 -> 151.9 px at f122; worst step -77.9 px at f100->f101; `y2` >= 715 of 720 on 20 frames f115-f134. All 163 frames carry the same `tracking.npz` for both takes (maxdiff **0.0 px**), so the tracker is a separate defect common to both, and the box is wrong for a third of the clip.
- **Mechanism.** `choose()` gates height on `min_height * previous_height`, so a ~10 %/frame collapse ratchets to the floor without tripping the 55 % gate; `follow()`'s border rule then compares against the already-collapsed height. The border pin is **vertical**: f119's stored box has `y2 = 720.0` with height 180.2 px against `border_height 0.8 x 231.4 = 185.1`, so `choose()` rejects it as border-touching and short, coasts 12 px off, and the radius gate (0.65 x 180) rejects the returning detection for f119-f122, which all become predicted. Feeding the take's own boxes through `engines.follow` one candidate per frame with a neutral appearance vector reproduces it: the take accepts those four frames, the shipped code does not, replay boxes 9.1/11.9/21.8/37.0 px off their detections (192.4/176.6/175.5/180.6 px against 180.2/157.9/155.5/151.9). Replaying the dump through shipped `follow` reproduces `picked` frame for frame (159 observed) and collapses on its own: min height **171.1 px** over f100-f134 against the take's 151.9, `y2` >= 715 on **15** frames against the take's 20.
- **The dump** (`_rgbmocap/_fresh_1123/trackdump/track_dump.npz`, 320 candidates) holds `boxes` (320,4), `embeddings` (320,512), `offsets` (164), `picked` (163), `observed` (163), `width`, `height`, `policy` — every candidate and its appearance vector, so a replay chooses between real alternatives, but **no detector scores** and nothing reads one.
- **Continuity replay** (`_rgbmocap/_fresh_1123/replay_continuity.py`; `engines.choose` replaced in that process only, no app file edited): shipped gates, height reference = maximum of the last `ref_window` accepted heights, rank by `similarity - weight * |log(h/reference)|`; grid window 5/9 x weight 0.5/1/2 x gate 0.45/0.6/0.75. Final report `continuity_replay_v3.json` (v1, v2 superseded):

| row | shipped | w9/0.5/g0.60 | w9/0.5/g0.75 |
|---|---|---|---|
| changed / observed / coast frames | - / 159 / 4 | 46 / 143 / 20 | 44 / 129 / 34 |
| upright frames under 250 px, f100-f134 | 24 | 0 | 0 |
| repairs on observed frames / by coasting | - | 12 / 7 | 8 / 16 |
| changed frames over half the **detected** body | - | 40 of 46 | 28 of 44 |
| worst single-frame height step | -75.6 px | -59.0 px (f99) | -59.0 px (f99) |
| max box-centre move | - | 415.3 px (f132) | 226.7 px (f121) |
| `y2` on the border | - | 2 | 0 |

  The best setting, w9/0.5/g0.60, is **not installable**: every row still coasts and every worst step is -59.0 or -61.8 px, past the -25 px bound. Ranking by `(broken, observed repairs, centre damage, frames moved)` and never by height, no setting is clean. Quality re-ran both and reproduced the v3 rows exactly (`docs/QA_REPORT.md` §19, §17 amended).
- **Candidate fix (recorded, not tried):** exempt the **ground edge** (bottom border) from the border test, or key that test to the top and side edges only — smaller than a continuity term. Quality's bar for any `follow()` change: box height through f100-f134 back inside the neighbours' band (no frame under 250 px while upright, no step past -25 px) with `y2` off the border; hips inside the box 163/163 with no centre step over half a body height; the 1.25x truncation count not above 19; a re-solve with 0 inverted, aligned <= 17.4 px median, hips 163/163; the `user-test` clip re-tracked; setting values recorded here before anything runs in the GUI. `follow()` stays shipped: no re-track, no re-solve.
- **Also the FlowHMR comparator:** identical boxes: ExMR keeps its hips inside on all 163 frames, FlowHMR's leave on 10, up to 230.4 px. A tracker fix is not the FlowHMR fix. Evidence `out/model_fix/exmr_overlay.png`, `out/model_fix/flowhmr_overlay.png`, `out/model_fix/*_overlay.json`; dump `_rgbmocap/.linux-spike/usertest_track_exmr/track_dump.npz` (recorded on a copy whose `tracking.npz` is byte-identical to the take's, `5c0692c94d8c...`, 2026-11-20T05:19:47; replay scored against the take's own boxes differs on **162 of 163 frames, max 157.7 px** — Quality counted 161 by their rule, the tool's >0.5 px rule 162; the earlier `usertest_track/tracking.npz` is not a baseline, it is another pass of the same stage).
- **Provenance beside the take:** `_rgbmocap/_fresh_1123/take_provenance.json` — the take's `motion.bvh`, `corrected_initial_joints.npz` and `tracking.npz` hashes (`c5d5567...`, `9219cf21...`, `5c0692c9...`), `DEFAULT_POLICY` in full, sha256 of `mocap/engines.py` (`93f2c0a9...`) and `mocap/person_tracking.py` (`bde10530...`), the box source (discovery observations, not `engines.track`), the dump hash (`3e9625ea...`). `tracking.npz` holds only `boxes`/`observed`/`K`, so without that sidecar the take cannot be re-derived. `tracker.policy` compares equal to `DEFAULT_POLICY` in Python; every file in the take dates to 18:45 and `motion.bvh` is byte-identical.
- **Retracted from earlier passes:** "no border pin at all" (the pin is vertical); "the same state machine produces the collapse" (the dump is a different candidate set — the take-feed rejection above is the direct evidence); "~200 px at f99-f103" (the maximum is **949 px at f65**, 244 -> 1185, and at w1.0 the box follows the **second performer** through f51-f75, centre 1102-1194 — the D12 position); the repair ranges were array **indices**, not frames (frames over 250 px: 101-106, 108-111, 118-131, 24 total); a height/recovery table measured on `follow()`'s **predicted** boxes (a coast satisfies it for free); the centre denominator used the replay's own height, giving 29 of 46 and 7 of 44 — against each frame's **detected** height it is 40 and 28, matching Quality §17; and the 12.2/25.4/49.9/58.9 px mismatch attributed to "a different first accepted box" (they were largest single-coordinate deltas; as centre distances they are 9.1/11.9/21.8/37.0, identical — no run difference existed).

### 23 Nov 20:0x - body scale measured on the existing take, and the paired strike sheet

Quality's §12 closed both levers proposed (focal: a 1.6 % solvePnP span, so the clip cannot identify it; body shape: a per-frame scale that is not one number) and asked for `tools/perspective_scale.py` on the existing take plus the strike window cut as pairs. Both ran from the exported take: no re-solve, no new take, no BVH written.

- **Perspective scale** (`out/fresh_mocap_1123/perspective_scale.json`): 163 frames, K fx 1468.6, depth 5.39-6.84 m, pinhole median **35.0 px** (G10's affine camera reads 32.4 px on the same take, so this instrument is stricter).

| scale | camera fixed | camera refit |
|---|---|---|
| 0.85 | 36.6 | - |
| 0.90 | - | 35.1 (5.8 m) |
| 0.94 | 35.1 | 34.5 (5.9 m) |
| 0.97 | - | 34.5 (6.0 m) |
| 0.98 | 34.7 | - |
| 1.00 | **35.0** | **35.0** (6.0 m) |
| 1.03 | - | 35.6 (6.1 m) |
| 1.06 | 37.8 | 36.2 (6.1 m) |
| 1.10 | - | 37.2 (6.2 m) |
| 1.15 | 42.9 | - |

  Flat to 0.10 px over **0.973-0.986**: the take identifies its own bone-length scale to 1.3 % and no better; the best scale, 0.983, buys **0.5 px**; the 1 px budget spans 0.88-1.019, and free-pose best is 0.940 with 0.90-1.00 inside 1 px. So per-frame root scaling, the one body-scale change a single camera cannot absorb, still does not identify the scale and does not account for the residual (what is left of 32-40 px is joint geometry). **Body scale joins translation as a measured negative on this take**, as Quality's per-frame fit (scale median 1.032, p10 0.720, p90 1.101, residual 31.5 px with scale and translation free) implied. No perspective-scaled take proposed.
- **Strike window, paired:** `out/fresh_mocap_1123/proof/strike/pair_f104...f118.png` (15 pairs, footage at the same source time left, render right) and `proof/strike_sheet.png` (3 columns, left-knee extension printed per frame from the take's own BVH): f104 93.69 -> f108 117.70 (contact) -> f109 122.33 (graded instant) -> f115 144.03 (take peak) -> f118 119.32.
- **The knee number for the user is peak-to-peak: 144.03 deg at f115 against the footage's 158.13 deg at 3.56 s, a 14.1 deg shortfall with the maximum about five frames (0.17 s) late.** The 26.9 deg figure from the single 3.600 s sample is **withdrawn**: the footage's own 3D knee steps 9-35 deg per 20 ms there (450-1750 deg/s in an extending knee), so that sample is the MediaPipe lift failing on a fast leg. `tools/knee_strike_fix.py` stays unapplied on Quality's provenance argument, not a gate argument. D30 remains open against 14.1 deg.

### 23 Nov 20:4x-21:0x - proof label strings fixed (no re-render), one per defect

- **"hips_in_box" -> `joints_in_box`.** The bars said "hips 22/22 in box" for a count of the 22 graded joints and `index.json` called the field `hips_in_box`; the hip row is its own measurement (163/163 inside, 37.53 px for joint 0, 29.11 px for the mean of joints 1-2).
- **"inversion window" -> "delivered inversion window"** on candidate stills f109-f139: the bare name said the opposite of what was measured on a candidate.
- **f115 is the strike-window peak, not the take's.** The left knee peaks at **165.50 deg at f51** (straight-leg wind-up); 144.03 deg at f115 is only the strike window's peak. Tags now "strike knee peak", caption "strike peak".
- **A knee peak belongs to its own skeleton.** The delivered set's index (20:26) still said "take knee peak" on f115; on the delivered take its left knee is **106.61 deg at f115**, its whole-clip peak **165.17 deg at f51**, its best inside f104-f118 **132.04 deg at f118**. `tools/proof_labels.py` now takes `--strike-peak-frame` (default 115, **118 for the delivered take**) and `tags_for()` holds no constant. Delivered set regenerated from its own curve (`tools/qa_knee_curve.py out/mocap_delivery/exmr_dropkick.bvh`); verified on the pictures: delivered f115 has no knee tag (16/22 joints, tilt 95.7 deg), delivered f118 carries "strike knee peak - ground contact - delivered inversion window", candidate f115 keeps "strike knee peak". No "take knee peak" string remains.
- Re-ran the label step and every composite embedding the bars — contact sheet, `pairs/`, `strike/`, `strike_sheet.png`, `inversion/inversion_f109_f139.png`, ground contact — with no Blender render.

### 24 Nov 02:29–02:52 — clean rebuild: fresh take plus 163 frame-by-frame overlays

- **Cleared on the user's instruction:** everything under `out/` (the failing delivery, the 23 Nov candidate, every rig/retarget/render artefact), the scratch tree `_rgbmocap/.linux-spike` (6.0 GB of probe projects) and the 23 Nov harness `_rgbmocap/_fresh_1123`. Kept: `media/` sources, `_rgbmocap/models/` (47 GB of gated weights), the pinned runtimes, `third_party/`, `docs/`, `tools/`. The delivery evidence (`exmr_dropkick.*`, `flowhmr_*`, `manifest.json`) and the 23 Nov proof folder were copied to `/tmp/mocap_archive_1123/` first, so Quality's FAIL verdict keeps its bytes.
- **Fresh solve:** `_rgbmocap/_fresh_1124/run_solve.py`, same chain, all nine stages exit 0 in 6.5 min; take `people/01180702102c4ad586e0c89772dfe9d4/person_0002/takes/000000000_000000163`; `motion.bvh` 163 frames @ 30 fps, 52 joints, sha `3f93997eac1d34151f1a8b04ae2452e181ccfd67a93d3c8597b22fd34a3bbc33`.
- **Harness bug fixed:** `run_solve.py` resolved `PROJECT` at import time, before `prepare` nests the model project one directory down, so `people` ran against `_fresh_1124/exmr/` and failed on a missing `input.mp4`. It now resolves after `prepare` and refuses to run without `input.mp4`.
- **Subject check:** three tracks (P1 f001–f071, P2 f001–f163, P3 f085–f163). Person 2 is the performer: airborne horizontal at f110, on the mat at f130, standing at f163 while the other man is down, and the only track spanning the clip. Retracted: my first read of f121 as "the wrong man"; the pictures at f095/f110/f130/f150 settle it.
- **New deliverable:** `_rgbmocap/_fresh_1124/overlay_stills.py` renders one 1280x720 PNG per frame (source frame + box + projected skeleton + bar with frame, time, sha, joints-in-box, tilt, lowest joint), 163 in `out/fresh_mocap_1124/overlay/`, with `index.json`, a navigation sheet and a README. FK and projection are imported from `tools/qa_take_overlay.py`, so a still and its numbers cannot disagree.
- **This take's rows:** 0 inverted frames, tilt max 84.22 deg, **100/163 frames with all 22 graded joints inside the tracked box** (mean 20.96; worst f121 9/22, f103 10/22, f102 11/22, the flight and landing, where the box is sized for a vertical body), hip-to-box-centre median 37.54 px, lowest joint median 0.084 m, landmark median 40.31 px raw / **17.47 px translation-aligned** (max 134.19 at f47; raw max 376.33 at f95).
- **Outcome:** nothing retargeted, nothing rendered, nothing to Rigging; the still set went to Quality for a per-frame grade.

### 24 Nov 04:18 — revision 2 of the fresh take: vertical re-fit, feet on the mat

- State: Quality graded the 24 Nov rebuild in `docs/QA_REPORT.md` §20 — 163-still set accepted as evidence, **take FAIL as a delivery**; three conditions in §20.7 (vertical root trajectory through f091-f131 and its apex, the f120-f121 pop, a ground plane on the mat).
- Cause (one property, root height over time): hip rises to **1.762 m at f103** against a 0.938 m standing hip (0.82 m rise), drops **0.189 m in one frame** at f105 (5.7 m/s); **no foot joint below 0.066 m in 163 frames**.
- Fix: `_rgbmocap/_fresh_1124/vertical_refit.py`, report `out/fresh_mocap_1124/vertical_refit.json`. Reads the take's own `exmr_keypoints.pt` (163x63x3, image px, single-person crops), compares the hip pair (points 11/12) with `LeftUpLeg`/`RightUpLeg` through the take's camera, dv/dY measured by projecting the joint 1 m higher. Knees, ankles, shoulders, nose corroborate only (surface point vs bone head differ systematically). Solves root height as one penalised least squares: per-frame footage placement + contact on planted windows + second-difference penalty. `lam = 200` chosen on the physical bound it delivers (2.3 g max vertical acceleration, vs 13.8 g in the solved take). Contact windows f001-f089 (takeoff) and f129-f163 (recovery), read off the footage — the take's own foot heights cannot define them, because they rise only after the body leaves the mat.
- Measured on the take's own bytes (`tools/qa_take_overlay.py`, solved → re-fit):

| row | solved | re-fit |
| --- | --- | --- |
| root apex | 1.762 m f103 | 1.253 m f104 |
| rise above standing | 0.804 m | 0.376 m |
| max \|Δ hip\| | 0.189 m f104→105 | 0.115 m f113→114 (median 0.0076) |
| root vertical acceleration | 13.8 g | 2.3 g |
| lowest graded joint | min 0.049, median 0.084 | min −0.012, median 0.012, none below −0.02 |
| lowest foot/toe joint | min 0.066, median 0.089 | −0.0004 min; 0.0008–0.0212 m on all 124 planted frames |
| landmark median | 40.31 px raw / 17.47 aligned | 26.83 px raw / 17.18 aligned |
| all 22 joints in box | 100/163, mean 20.96 | 117/163, mean 21.37 |
| hip vs box centre | 37.54 px | 25.93 px |

- The aligned term is unchanged (17.47 → 17.18 px): rigid translation, placement moved, shape did not.
- Provenance: `motion.bvh` untouched (sha `3f93997e…`, the graded file); candidate `motion_fix.bvh` sha `d593bb63caf19ecab2e390eb64e4f3b02001bf0f7d049205df7e753184615f6e`, same size, **only the root Y channel changed** (163 values; every rotation token byte-copied); FK read-back 0.0000 m. 163 stills re-rendered (all 1280x720, `index.json` sha `d593bb63…`).
- Two rows a re-grader must not misread: (1) `fk_vs_take_joints` reads **0.555 m** where the solved take read 0.0000 — that figure *is* the correction (max per-frame delta 0.515 m plus the 0.094 m toe convention, §20.1); (2) contact here is the graded **foot joints**, not the mesh sole — the sole is a separate row, derived, not assumed.
- Not done: no re-solve, no retarget, no rig, no render into `out/mocap_delivery/`, no mail but to Quality.

### Rev 3 — contact on the sole, and the legs re-posed (24 Nov, after §21)

- Trigger: Quality's re-grade of `d593bb63…` failed condition 3 (the contact target was a foot-joint scalar) and named four shape windows.
- Contact: `vertical_refit.py` now reads `corrected_initial_contacts.npz` and holds each sole on its own support point (`anchor y <= 0.02`): **120 planted frames — f001-f080, f089-f093, f129-f163**; flight f081-f088, f094-f128. (First note said "f001-f094 + f129-f163", 129 frames — **retracted**; f094 is not in the set.) Anchor exactly 0.000 on 112 of the 120; f024, f025, f078-f080, f089, f129, f130 carry 1-11 mm. Foot joint sits 0.000-0.153 m above the sole by frame, so the target is per frame (`sole_anchor + gap`). `--contact-weight 500` from the residual: 200 left f043 2.06 cm under the plane, 500 leaves worst −0.0074 m with none below −0.02. `lam = 200` unchanged.
- Legs: new `_rgbmocap/_fresh_1124/pose_refit.py`, window `105-131:left_leg,right_leg`; rotations only on the 8 leg joints, 25 frames (f106-f130, window ends pinned), frame-by-frame fit to `exmr_keypoints.pt` hips-relative, prior to the solved angles, second-difference smoothness, ±50° bounds, floor hinge. Largest joint rotation change **22.4°** (`RightUpLeg` f109); the 17.3° first reported was the optimiser's per-frame step, **retracted**.

| Row | Solved take | Rev 2 `d593bb63…` | Rev 3 `c5d00a09…` |
| --- | --- | --- | --- |
| sole on planted frames | 0.066-0.089 (joint row) | 0.0008-0.0212 | −0.0074 … +0.0108, median −0.0001, none below −0.02 |
| lowest of 22 graded joints | 0.0492 | −0.012 | −0.0071 f124, none below −0.01 |
| root apex | 1.7615 f103 | 1.2479 | 1.2435 f104 |
| rise above standing | 0.8038 | 0.2857 | 0.2855 (obs 0.268) |
| max root step / median | 0.1887 / 0.0102 | 0.1126 / 0.0095 | 0.1117 / 0.0093 |
| peak vertical accel | 13.78 g | 2.40 g | 2.16 g |
| root Y change vs solved | — | max 0.5151, median 0.0030 | max 0.5228, median 0.0013 |
| aligned vs own keypoints, median | 22.46 | 22.46 (rigid) | 22.18 (changed frames 37.0 → 29.8) |
| MediaPipe raw / aligned, median | 40.31 / 17.47 | 26.83 / 17.18 | 37.4 / 17.7 |
| all 22 joints on drawn ink (QA test) | 123/163, min 2 | 143/163 | 152/163, min 19 |

- Median root delta 3.0 mm → 1.3 mm: the contact term holds every planted frame, so the correction is spent on the flight, where the defect was.
- Provenance: `motion.bvh` untouched (`3f93997e…`); `motion_fix.bvh` sha `c5d00a09d65a5282cb0a4c2b1eb1b0161e7953e1571b53f240329d144426f02d`, 347,724 B, 479 lines both, HIERARCHY and MOTION header byte-identical, 163 rows changed (root Y + 24 rotation columns of the 8 leg joints, 25 rows each), FK read-back 0.0000 m; 163 stills re-rendered, rev 2 archived at `/tmp/mocap_archive_1123/`.
- Two rows that changed meaning: (1) `fk_vs_take_joints` 0.5629 m no longer reduces to the root delta — its `delta` column is measured against the **pose pass's output** (`/tmp/passB/motion_pose.bvh`, `hip_before` f104 1.2479 m vs solved 1.7230 m); FK(candidate) − FK(solved) is 0.5186 m, FK(candidate) − FK(refit input) matches to 5e-5 m; the re-pose contributes up to 0.559 m at a toe tip, 0.311 m excluding toes. (2) `report_obs_reproduced` 7.4 mm on 10 frames (obs measured on the input take, now the re-posed take); the other 153 frames 0.0000.
- Not done: the arm window f101-f102 and toe window f046-f047 were fitted and reverted (`out/fresh_mocap_1124/README.md`) — they moved the two 2D references in opposite directions and made f102 worse. No horizontal channel touched, so planted-foot slide is rev 2's.

### Rev 4 — the plants from the footage, the soles held, f110's leg (24 Nov, after §22)

- §22 certified height and contact and left three things: the planted-sole slide, f110's left leg, the false plant at f089-f093. Candidate `motion_fix.bvh` sha **`7eddf5f9…`**, 347,739 B; rev 3 (`c5d00a09…`) archived at `/tmp/mocap_archive_1124_rev3/`.
- Files: new `_rgbmocap/_fresh_1124/plant_runs.py`, `plant_ik.py`, and `plant_lock.py` (built, measured, **rejected** — kept as the record, not shipped); one file outside that folder, `tools/qa_slide_check.py`, which carries a copy of §22's sole construction so their row can run on a file they have not seen. Calibration: on rev 3 it prints 117 / 0.389 / 2.084 / 8.139 and the sole row −0.0073 … +0.0107, median −0.0001 — §22's numbers to the digit. `motion.bvh` still `3f93997e…`.
- Bytes: 57 rows differ from rev 3 in **18 rotation columns and no position column** (`LeftUpLeg`/`LeftLeg` 15 rows, `LeftFoot`/`LeftToeBase` 5, `RightUpLeg`/`RightLeg` 42); against the solved take 163 rows.
- Plant set (two instruments must agree: mat = `corrected_initial_contacts.npz` sole within 2 cm; footage = `exmr_keypoints.pt` ankle 15/16, run median ≤ 2 cm/frame and run net drift ≤ 2 cm/frame). An **ankle**, not an ankle-and-toe mean (toes swing with pitch and made a standing foot read 33 cm), and a **run** statistic (per frame it certified 16 of 163 because the left ankle points flicker; a max-over-run gate also failed):

| candidate run | footage still | footage drift | verdict |
| --- | --- | --- | --- |
| left f001-f026 | 0.031 | 0.006 | shuffling |
| **right f003-f020** | **0.006** | **0.002** | **kept** |
| right f026-f035 | 0.034 | 0.037 | stepping |
| left f033-f051 | 0.042 | 0.005 | moving |
| right f046-f076 | 0.042 | 0.008 | moving |
| left f054-f063 | 0.174 | 0.126 | stepping into the kick |
| **left f075-f080** | **0.020** | **0.001** | **kept** |
| left f090-f093 | 0.238 | **0.575** | **the false plant §22 named** |
| left f129-f152 | 0.034 | 0.005 | landing, moving |
| **right f146-f163** | **0.016** | **0.016** | **kept** |

- 42 frames, three runs. f090-f093 leaves on 0.575 m/frame with the anchor travelling 0.407 m — the four frames where the take's keypoints swap left and right.
- Holding the plants: a **rigid root translation was built, measured and rejected** (`out/qa_1124/root_lock_rejected.json`) — on every plant the hips already sit −8.5…+4.2 px from the man's hip keypoints while the soles travel 5-17 cm, so a root hold moves a correct body by up to **9.5 cm** (7.9 cm at f001: a second-difference penalty extrapolates past its data). The slide is in the leg, so `plant_ik.py` turns hip and knee per frame onto the run's median footprint, the sole's solved height as a hard floor, prior to the graded angles, ramp placed **outside** the run (inside, a ramp is a slide: 0.012 median, 3.09 m/s worst).
- Largest angle change **6.3°**; root and hips unchanged to 0.000000 m; worst footprint residual **8.7 mm**. A first IK version put a sole 6 cm under the mat because `attach[f,k]` indexes the sole-attach tuple, not the chain — fixed.
- f110's left leg: `pose_refit.py`, window `107-113:left_leg`, `--prior 0.01 --floor 0`. Floor guard off is the finding: the body is 0.9 m up at f110 and the hinge forbade the ankle dropping at all, holding the leg 34 px from the footage's knee.

| joint | rev 3 | rev 4 |
| --- | --- | --- |
| left knee, absolute px from kp13 | 33.7 | **19.8** |
| left ankle, absolute px from kp15 | 3.8 | **2.8** |
| left knee / ankle / toe, hips-relative | 22.1 / 15.5 / 22.2 | **9.0 / 8.9 / 15.3** |

- Of the 19.8 px left on the knee, ~13 px is the skeleton's own placement at that frame (hip 13 px from the man's hip keypoint); a leg rotation cannot move it.
- Frozen rows (rev 3's table unchanged to the digit, rotations only plus a hard sole floor; new here): standing f001 0.9579, lowest foot 0.0508, sole on the 120 planted frames −0.0073 … +0.0107 median −0.0001, in-box 105/163 mean 21.33, torso tilt median 18.9, MediaPipe aligned median 17.74.

| Row | rev 3 | rev 4 |
| --- | --- | --- |
| planted-sole slide, §22's construction, 42 plant frames | 0.251 / 0.571 / 2.017 m/s | **0.011 / 0.071 / 0.422** |
| the same, §22's 120-frame contact set | 0.389 / 2.084 / 8.139 | **0.137 / 1.864 / 8.139** |
| sole on the plant frames | −0.0024 … +0.0096 | −0.0024 … +0.0096 |

- Not closed, plainly: §22's **max 8.139 survives on their 120-frame set** and should — f092→f093 is where the man's own foot travels 1.12 m in one frame as the keypoints swap, the app clamps the sole at the mat on both frames, and a hold would need 13.1 cm in one frame. It is not a plant.
- Why that row cannot reach zero even in principle: of §22's 117 pairs, **90 have the footage's own ankle moving more than 1 cm in that frame** (median 2.06 cm/frame for the footage's ankle against 1.30 cm/frame for the take's sole; 41 pairs agree within 1 cm). Those are steps the app declared as contact, not slides. The 120-frame contact set stays frozen in `vertical_refit.json`; the plant set is a separate new document, `plant_runs.json`.
- Provenance: 163 stills re-rendered (`overlay/index.json` names `7eddf5f9…`); `take_overlay.json`, `landmark_identity_rev4.json`, `plant_runs.json`, `plant_ik.json`, `pose_refit_f110.json` regenerated; `out/qa_1124/slide_rev4.json` holds the four slide cases. No re-solve, no retarget, no rig, no render into `out/mocap_delivery/`.

### Rev 5 — the correction is scheduled (2026-11-24)

- Trigger: §23 signs off every rev 4 row except §23.6 — the plant and f110 passes apply a whole correction on one frame, read as seven pops (9.8 cm f022→f023, 5.2 f072→f073, 5.5 f143→f144, 4.4 f145→f146, 5.3 f153→f154, 9.5 f107→f108).
- Cause, not a tuning problem: both passes control the correction with a *weight* (`plant_ik.py` scales `sqrt(ramp)` against the distance to the run's spot; `pose_refit.py` pins the window ends and jumps from fit to pin). A weight multiplies an error of uncontrolled size, so no value bounds a displacement. Measured at the foot joint vs rev 3: 11.8 cm in one frame at f022→f023, 8.6 f107→f108, 7.1 f143→f144, 6.5 f072→f073, 6.1 f153→f154 — 16 pairs over 2 cm, four of them 8x over.
- Fix: `_rgbmocap/_fresh_1124/correction_limit.py` forms the correction at the sole against the rev-3 base and gives it **at most 1.5 cm per frame**, re-solving hip and knee to the budgeted target and iterating with `--cap` (limits each frame to what the leg can reach; some targets ~7 mm short, confirmed with 25 random restarts at f113). The budget is laid down locally: frames already within budget of both neighbours and frames inside a working plant hold are kept, so nothing outside the offending span is rewritten.

| Row at the foot joint | rev 4 | Rev 5 |
| --- | --- | --- |
| largest correction step, adjacent frames | 11.8 cm (f022→f023) | **1.92 cm** (f112→f113) |
| pairs over the 2 cm budget | 16 | **0** |
| the six boundaries §23.6 names | 9.8, 5.2, 5.5, 4.4, 5.3, 9.5 cm | 1.9 each |

- Candidate `motion_fix.bvh` sha **`bb7402aba0cb7665df5896a74669cf8904e9785e1994af6e0f6759d451e85d21`**, 347,742 B; rev 4 archived at `/tmp/mocap_archive_1124_rev4/`. 25 rows differ from rev 4 — 12 rotation columns, **no position column** — so every height and contact row is rev 4's to the digit (frozen rows above).
- f153→f154 cannot satisfy both §23.6 and §23.3: inside the run f146-f163 the contact anchor **jumps 6.6 cm on one frame while the ankle moves 2 mm and the foot rotates 2.4°** — the estimate changes which point on the foot it tracks. Three options, all measured:

| choice | correction step | planted sole |
| --- | --- | --- |
| chase the jump at once (rev 4) | 6.1 cm | still (0.245 m/s) but the ankle pops 4.7 cm in one frame |
| **release at the budget before it (rev 5)** | **1.9 cm** | drifts 1.5 cm/frame over f150-f154, 0.446 m/s |
| hold through it | 6.1 cm | still, and the row shows the anchor's own jump, 1.557 → 1.97 m/s |

- Rev 5 takes the middle. Plant row: median 0.011 m/s unchanged, p90 0.071 → 0.241, max 0.422 → **1.557** at f153→f154; sole heights on those frames unchanged (−0.0024 … +0.0096); 120-frame contact row 0.168 / 1.864 / 8.139 (rev 4 0.137 / 1.864 / 8.139). None of the three passes both rows — a named choice between artefacts.
- Shape vs rev 3, hips-relative foot/ankle/toe: **9 of the 62 touched frames exceed rev 3 by more than 3 px, 7 of them already exceeded by rev 4 and §23 signs off** (f001 +3.3, f003 +3.5, f075 +6.3, f076 +3.6, f162 +6.8, f163 +11.4). New: f074 toe 18.1 → 23.8 (rev 4) → 27.2 px; f113 improved from rev 4's 19.0 back to rev 3's 14.1 px. f110 window now: left knee 13.7 / 25.3 px (hips-relative / absolute) against rev 4's 9.0 / 19.8 and rev 3's 22.1 / 33.7; left ankle 4.4 / 8.9 (rev 4 8.9 / 2.8). The knee gives back 5.5 px because the window's edge frames cannot take 7 cm at once (fit plateaus at 4 cm); ~13 of the remaining 25.3 px is the skeleton's hip placement.
- §7 note: one new file, `_rgbmocap/_fresh_1124/correction_limit.py`; no upstream file edited, no model or runtime touched. It changes the take's leg rotations, scheduled against a velocity budget. Re-verified by the velocity row in Quality's `rev4_audit.json` under `boundaries`, the two `qa_slide_check.py` cases, and the 25-row/12-column diff.
- Provenance: 163 stills re-rendered (`overlay/index.json` names `bb7402ab…`); `take_overlay.json`, `landmark_identity_rev5.json`, `plant_runs.json`, `plant_ik.json`, `pose_refit_f110.json` regenerated; `correction_limit.json`, `out/qa_1124/slide_rev5.json` written. No re-solve, no retarget, no rig, no render into `out/mocap_delivery/`.
- Re-verify:

```bash
TAKE=_rgbmocap/_fresh_1124/exmr/exmr/people/01180702102c4ad586e0c89772dfe9d4/person_0002/takes/000000000_000000163
_rgbmocap/runtime/bin/python tools/qa_rev4_audit.py --out /tmp/rev5/audit.json
_rgbmocap/runtime/bin/python tools/qa_slide_check.py --take "$TAKE" \ --case "rev3|/tmp/mocap_archive_1124_rev3/motion_fix_rev3.bvh|contact|out/fresh_mocap_1124/vertical_refit.json" \ --case "cand|out/fresh_mocap_1124/motion_fix.bvh|runs|out/fresh_mocap_1124/plant_runs.json"
.venv-pose/bin/python tools/qa_landmark_identity.py --take "$TAKE" \ --bvh out/fresh_mocap_1124/motion_fix.bvh --pose out/fresh_mocap_1124/dropkick_pose.json --out /tmp/lm.json
```

### Rev 6 — the window scheduled in angle space, the plant target made stable (2026-11-24)

- Candidate `motion_fix.bvh` sha **`769af6cd9433d092a2306803e1a2a6d7b47c0f5dcbceaca3f90a94e9daeb9fab`**, 347,744 B; rev 5 kept at `/tmp/rev5_installed.bvh`. 42 rows differ from rev 5 — 18 rotation columns, **no position column** — so every frozen row is rev 5's to the digit (frozen rows above; lowest foot 0.0508 f126; p90 74.57, max 134.19 f47).
- (1) f107→f108 ramps like the plants — MET. Widening `pose_refit.py`'s window alone schedules nothing: its ramp weights the data term (in cm), so at 1/7 weight a 13 cm error still outvotes the per-degree prior (measured 19.8 cm at f103→f104 with `--window 103-117 --ramp 7`). `ramp_delta.py` clamps every rotation token so no token moves more than **1°/frame**, anchored at zero outside the span; the fit is the wider window (103-117). The fit's row is not the delivered row:

| left knee, px (absolute / hips-relative) | rev 3 | rev 5 | Rev 6 |
| --- | --- | --- | --- |
| f107 | 19.5 / 16.4 | 19.5 / 16.4 | **15.0 / 12.1** |
| f108 | 22.8 / 15.4 | 23.8 / 18.6 | **16.2 / 9.5** |
| f109 | 21.1 / 13.2 | 17.0 / 11.7 | **12.6 / 5.0** |
| f110 | 33.7 / 22.1 | 25.3 / 13.7 | **25.3 / 13.6** |
| f111 | 24.9 / 13.5 | 19.4 / 5.8 | **18.6 / 9.5** |
| f112 | 53.7 / 41.3 | 44.1 / 31.4 | **49.5 / 37.4** |
| f113 | 37.8 / 24.7 | 25.9 / 14.2 | **33.5 / 20.5** |

- The window beats rev 3 on every frame, so support for (1) survives in that weaker form: the gain at f113 is **4.3 px, not 21.9**, and at f112/f113 rev 6's knee is **5.4 and 7.6 px worse than rev 5's**. f107→f108 foot-joint correction step 5.70 → **0.84 cm**; left foot rotation in one frame 36.67° → **16.92°** (take's own worst 32.2°).
- (2) The plant no longer chases the re-attached anchor — MET, not free. `plant_ik.py` holds **one material point for the whole run** (run's modal attachment and its offset) and gives that point a velocity limit (`--anchor-step 0.015`). Foot travel at f153→f154 falls from 4.7 cm to < 1.5 cm; the ankle never moves more than ~1.5 cm in a frame in the run.

| choice | foot travel f153→f154 | the row there |
| --- | --- | --- |
| chase the anchor (rev 4, rev 5) | 4.7 cm | still, 0.245 m/s |
| **absorb it at 1.5 cm/frame (Rev 6)** | **< 1.5 cm** | 1.51 m/s |
| freeze the point | 0 | 1.97 m/s |

- The row reconstructs a material point from the take's per-frame anchor, so it inherits the anchor's 6.72 cm jump whatever the foot does; there is no fourth option. Plant row **0.013 / 0.393 / 1.51** on the 42 frames (median inside the 0.02 gate; rev 5 0.011 / 0.241 / 1.557, rev 4 0.011 / 0.071 / 0.422); sole heights unchanged −0.0024 … +0.0096; 120-frame contact row 0.179 / 1.864 / 8.139 (rev 5 0.168, rev 4 0.137).
- (3) Numbers corrected: my rev-5 admission transposed the rev-4 and rev-5 columns for f074 and f113 and quoted my solver's budget instead of the delivered file. Corrected: f074 `LeftToeBase` hips-relative 18.1 → **23.8** (rev 5) vs 27.2 (rev 4); f113 `LeftFoot` 14.1 → **19.0** (rev 5), the one genuinely new exceedance; rev 5's `correction_step.ranked_worst_m` was 0.020018 at f112→f113 with 15 pairs over budget.
- (4) The scheduler budgets the foot joint: `correction_limit.py --point ankle` (a sole budget let the joint travel 5.70 cm at the f110 window while the sole was held). At `--step 0.014`: largest correction step 5.70 → **1.75 cm** (f114→f115), pairs over 2 cm 6 → **0**, the six boundaries now 1.52 / 1.45 / 1.55 / 0.99 / 1.52 / 0.84.
- Cost, plainly: **17 frames exceed rev 3 by more than 3 px on the hips-relative measure — 9 inherited only** (f001 f003 f074 f075 f076 f160 f161 f162 f163) **and 8 new** (f107 +3.41/+3.75, f109 `LeftFoot` +5.89 with its toe row inherited, f110 +6.09, f111 +5.71, f112 +5.24, f113 +4.51, f157 +3.57, f159 +3.04); **20** is the union with the absolute measure (f002, f156, f158 exceed only on absolute px). A regression against rev 5's 8 frames / 1 new, and the price of the two things §24 asked for.
- Quality's §25 verdict: threshold 1 met; threshold 2 amended to **2'** — hips-relative ≤ pre-IK + 3 px outside a correction span and ≤ pre-IK + 3 px + the image size of one 2 cm step inside one (+7.35 px on this take at 6.1-6.4 m), every ramped row also bounded by the image size of its own frame's correction. Rev 6 clears 2' at **+6.09 px with 1.26 px margin** (rev 4 is rejected at +9.14); thresholds 3 and 4 met. Quality recommends the Rigging handoff, the user's decision. Residuals: §25.8's 2.14 cm sole correction step at f114→f115, and the anchor re-attachment that survives in `corrected_initial_contacts.npz` with no BVH channel. Run list **1-2, 8, 18, 21-23, 73-74, 81-82, 106-114, 142-163** (row 3 is rev 5's, so the first run is one row shorter than first noted).
- Rebuild: passes 1-3 unchanged; pass 4 `pose_refit.py --window 103-117:left_leg --prior 0.01 --smooth 0.3 --max-deg 50 --ramp 2 --floor 0` then `ramp_delta.py --centre 110 --lo 106 --hi 114 --max-deg-step 1.0`; pass 5 `plant_ik.py --anchor-step 0.015`; pass 6 `correction_limit.py --point ankle --step 0.014` three times, the second and third with `--cap`. Full block in `out/fresh_mocap_1124/README.md`.
- §7 note: two new files in `_rgbmocap/_fresh_1124/` (`ramp_delta.py`, plus the `--point`/`--anchor-step` options); no upstream file, model or runtime touched. Re-verified by `tools/qa_rev5_rows.py` (`correction_from_rev3.rev5.max_joint_cm`, `pairs_over_2cm`), the two `qa_slide_check.py` cases, and the 42-row/18-column diff.
- Provenance: 163 stills re-rendered (`overlay/index.json` names `769af6cd…`); `take_overlay.json`, `landmark_identity_rev6.json`, `pose_refit_f110.json`, `ramp_delta.json`, `plant_ik.json`, `correction_limit.json` regenerated; `out/qa_1124/rev6_rows.json`, `rev6_audit.json`, `slide_rev6.json`. No re-solve, no retarget, no rig, no render into `out/mocap_delivery/`.

### D37 — exmr→export with the startup pin: same motion, not the 27 Nov bytes (S3, checked 2026-12-01)

- What ran: `paul_cross` take `…/takes/000000000_000000078` (78 f, 30 fps), clean environment (`env -u HIP_VISIBLE_DEVICES -u CUDA_VISIBLE_DEVICES`), both stages through `worker_boot.py` so the D35 pin runs before torch:

```bash
./runtime_exmr/bin/python -I -X utf8 worker_boot.py exmr   --project "$T" --result initial --force  # 4.66 s, exit 0
./runtime/bin/python     -I -X utf8 worker_boot.py export --project "$T" --result initial --force  # 1.34 s, exit 0
```

- Pin resolves to `HIP_VISIBLE_DEVICES=GPU-c94a3d3a9ab045a1` in both runtimes; ExMR peak VRAM 0.59 GiB, `exmr_results.pt` still `7b39164d…10b8`. `export` belongs to shared `runtime/`; `runtime_exmr` refuses it with `Wrong interpreter for shared`.
- Verdict — motion matches, bytes do not: `motion.bvh` 171731 B both, `7110b68f…ee7af` → `c8245b03…b323e`; `initial_motion.bvh` 62570 B both, `f6b16c37…371d` → `be6698ba…4258`. Only meaningful manifest change: `RightHandMiddle3` Euler order YXZ→ZYX, so all 78 rows re-encode; `root_offset` moved in its last 3 digits (1e-16). FK compare: max joint delta **1.27e-7 m**, max local rotation **6e-6°** on `motion.bvh`; **1.5e-5 m** / 2e-6° on `initial_motion.bvh`.
- Not the pin, not flakiness: export reruns (default twice, `RGB_MOCAP_WORKER_THREADS=4`, and with the derived mesh deleted and rebuilt at 4 and 8 threads) all give `c8245b03…b323e`. `source_bvh.py` picks each joint's order by `max(margin)` over the Euler permutations, so a near-tie flips on float-level input drift; the 27 Nov input was that day's ExMR inference, since overwritten.
- Kept for comparison: `.linux-spike/paul_cross/_delivery_baseline_20261127_2307/` (`motion.bvh`, `initial_motion.bvh`, `export.json`) — the pre-pin export, not a reference of correctness.
- Re-verify: re-run the two commands; expect exit 0, `motion.bvh` `c8245b0392f55f7bd748d0500ac089095ffdf8316738b137f9f84a363eeb323e`, `initial_motion.bvh` `be6698ba7a58b517bcd5c803a7a54f0b855d9c2d6112ba2a4a377ed0d2b74258`. A byte-diff against the baseline still shows the `RightHandMiddle3` channel order.
- Scope: no `_rgbmocap/` file changed, so no new §7 note; the pin is documented in D35.

### D38 — fresh-eyes trim of the D34–D36 changes (S4, 2026-12-01)

- §7 note. Files: `mocap/platform_compat.py` (LF), `mocap/diagnostics.py` and `mocap/worker.py` (CRLF preserved). Three deletions, one reword; no behaviour change: `prime_first_call` dropped `call._rgb_primed = True` (`functools.wraps(original)` already copies the marker set on `original`, so a second `activate()` before the first forward cannot double-wrap); `diagnostics.collect` dropped `torch.cuda.synchronize()` after `…sum().item()` (`.item()` already synchronises and surfaces the async error); the `worker.py` failure message says "**the project**" instead of "project.json" (the write that raises can be the `<stage>_error.log` too).
- Re-verify (all passed 2026-12-01):

```bash
cd _rgbmocap
./runtime_exmr/bin/python - <<'PY'
import sys;sys.path.insert(0,'.')
from mocap.platform_compat import prime_first_call
class M:
    def __init__(self): self.calls=0
    def forward(self): self.calls+=1; return self.calls
orig=M.forward
prime_first_call(M,'forward'); prime_first_call(M,'forward')   # second apply BEFORE any call
m=M(); assert m.forward()==2 and m.calls==2                    # one throwaway + one real
assert M.forward is orig
m2=M(); assert m2.forward()==1                                 # no re-wrap after unwrapping
print('PRIME_OK')
PY
env -u HIP_VISIBLE_DEVICES -u CUDA_VISIBLE_DEVICES ./runtime_exmr/bin/python -c \ "import sys;sys.path.insert(0,'.');from mocap.platform_compat import pin_discrete_gfx12 as p;print(p())"
# GPU-c94a3d3a9ab045a1
./runtime/bin/python -I -X utf8 worker_boot.py diagnose   # backend HIP, gpu_arch gfx1200, matmul true
mkdir -p /tmp/d38 && printf '{"workspace_version": 2,' > /tmp/d38/project.json
./runtime/bin/python -m mocap.worker export --project /tmp/d38 --result initial
# exit 1, failed event on stdout, stderr: Could not record the failure in the project: …
```

- Measured: `PRIME_OK`; clean-env pin `GPU-c94a3d3a9ab045a1`, 1 device `gfx1200`; preset `HIP_VISIBLE_DEVICES=1` untouched; `diagnose` exit 0 with `backend: HIP`, `runtime: 7.1.25424`, `gpu_arch: gfx1200`, `gpu_matmul_verified: true`; corrupt manifest exit 1 with the new message; valid manifest + failing stage → `stages.export.status` `failed`, `export_error.log` 901 B; `app.py` compiles, still not launched.

### Installation moved back into the project (2026-12-02)

- `/home/zero/Public/rgb-mocap` is now `Project_mocap-killer/_rgbmocap`, a real directory; the compatibility symlink is gone. 93 GB on the same filesystem (`dev 2065`), so a rename, not a copy — `models/`, `runtime_*`, `third_party` were not re-read. `_rgbmocap` is `.gitignore:8`, so none of it can be committed.
- Paths from `__file__`, not an absolute: `tools/launch_mocap.sh` (`app` defaults to `$project/_rgbmocap`, `RGB_MOCAP_HOME` overrides), `tools/qa_install_preview.py`, `_rgbmocap/_fresh_1124/run_solve.py`. `mocap/paths.py` needed nothing.
- Older reproduction commands that say `PYTHONPATH=/home/zero/Public/rgb-mocap` or quote a `projects/...` path there name where the app lived then; those results were not re-run.

### D39 — code-review findings, 2026-12-02: two real, one retracted (§7 note)

- Review of the release/packaging tree (read-only, 12 files of 2504 walked). Changed: `packaging/release/install.sh` (LF), `packaging/dump_models.py` (LF), `_rgbmocap/app.py` (CRLF preserved, 134/134 lines). No behaviour change for a normal install.
- **`install.sh` — an absent torch pin was installed as `torch==+cpu`.** `pin_of` greps, so a missing pin is the empty string and `torch_pins` appended the suffix to nothing; `uv` then failed inside the resolver instead of naming the file. Added `need_pin` (`requirements pin for <pkg> not found in <file>`, exit 1) for the `cpu`/`cu*` arms; `install_torch` also carries `|| exit 1` because **`set -e` is off inside `$(torch_pins …)`** — measured, the first version of the guard printed the error and still ran `uv`. The `rocm` arm is a fixed string and reads no file. Both pin lists have both packages: `requirements/runtime-shared.txt` `torch==2.8.0+cu128`/`torchvision==0.23.0+cu128`, `requirements/runtime-exmr.txt` `2.7.1`/`0.22.1`.
- **`_rgbmocap/app.py` — smoke report path.** `args.smoke_screenshot.with_suffix('.json')` raises `ValueError` for a path with no suffix (`--smoke-screenshot shot`); now `with_name(name + '.json')`, identical for `shot.png`. Smoke/QA path only.
- **`packaging/dump_models.py` — `item['urls'][0]`.** Would `IndexError` and abort the build at `dump_registry` without naming the asset; now `… if item.get('urls') else ''`. Guard, not a repair: all 25 entries in `_rgbmocap/installer/external-assets.json` have a URL.
- **Retracted — "`audit()` rejects allow-listed `.so`".** Not a defect: `EXCLUDE_SUFFIXES` (`make_release.py:57`) holds no `.so`; `wanted()` allows it via `KEEP_SUFFIXES` and `audit()` only checks `EXCLUDE_SUFFIXES`. No edit.
- Accepted as-is: `mamma_worker_boot.report_resources` `except Exception: pass` — atexit telemetry that must not fail the worker; the reviewer called it no-defect.
- `dist/rgbmocap-1.Clegger.0-linux-x86_64/` was **not** regenerated: it is a committed tree with `SHA256SUMS` and a tarball, so editing its `install.sh`/`app.py` in place would leave the checksums wrong. The next `make_release.py` run carries the fixes and rewrites `SHA256SUMS` + tarball (D40).
- Re-verify:

```bash
cd Project_mocap-killer
bash -n packaging/release/install.sh          # BASH_SYNTAX_OK
python3 -m py_compile _rgbmocap/app.py packaging/dump_models.py   # PYCOMPILE_OK
# guard: source pin_of..install_torch from the script with stub die/run/UV,
# call install_torch for cpu, cu128, rocm, then with a requirements file that
# lacks torchvision and one that lacks torch
```

- Measured 2026-12-02: cpu → `torch==2.10.0+cpu torchvision==0.25.0+cpu`; cu128 → `+cu128`; rocm → the fixed `2.10.0+rocm7.1`/`0.25.0+rocm7.1` pair; missing torchvision → exit 1, `error: requirements pin for torchvision not found in /tmp/req_bad_tv.txt`, no `uv` line; missing torch → exit 1 likewise. `app.py` compiles; the smoke path needs a GUI, which this box cannot launch (no `runtime_gui`), so it was not run.

### D40 — release tree regenerated so the archive carries D35/D36/D39 (S3, 2026-12-02)

- Build: `python3 packaging/make_release.py --version 1.Clegger.0`, exit 0. The label is explicit on purpose: `_rgbmocap/pyproject.toml` says `version = "1.0.1"`, so without `--version` the folder, tarball, `VERSION`, `RELEASE.json`, README banner and `INSTALL.md` would all be relabelled `1.0.1`.
- Same shape as every later rebuild: 2734 source files / 61.8 MiB (1107 weight/media files skipped), model manifest 64 models (50 automatic) + 25 source assets with `MODELS.md` unchanged, tree 2743 files / 62.3 MiB, `SHA256SUMS` 2743 lines. **D40's and D41's tarball figures are superseded — the current build is D42's.**
- 9 files changed against the previous commit, all earlier fixes reaching the archive:

| File | Carried fix |
| --- | --- |
| `worker_boot.py`, `app.py` | D35 `pin_discrete_gfx12()` before torch loads, so HIP sees only `GPU-c94a3d3a9ab045a1` (Raphael `gfx1036` stays out) |
| `mocap/platform_compat.py` | D34 `prime_first_call`, D35 `pin_discrete_gfx12`, D10 `efficient_attention` |
| `mocap/worker.py` | D36 failure bookkeeping wrapped: a corrupt/unwritable `project.json` no longer replaces the stage error or suppresses the `failed` event |
| `mocap/diagnostics.py`, `mocap/gui.py` | D36 `backend`/`runtime`/`gpu_arch`/`gpu_matmul_verified` instead of `cuda_*` and NVIDIA-only `compute_capability` |
| `install.sh` | D39 `need_pin` + `|| exit 1` in `torch_pins`/`install_torch` |
| `app.py` | D39 smoke report `with_name(name + '.json')` (line 112) |
| `SHA256SUMS`, `RELEASE.json` | rebuilt; `application_source` now the real `_rgbmocap` directory, previously the old `/home/zero/Public/rgb-mocap` path |

- `VERSION`, `MODELS.md`, `INSTALL.md`, `LINUX_PORT.md` and the whole `mocap/` tree except those four files are byte-identical.
- Checks (same block re-run after every later rebuild):

```bash
cd dist/rgbmocap-1.Clegger.0-linux-x86_64 && sha256sum -c SHA256SUMS    # 2743/2743 OK, exit 0
cd dist && sha256sum -c rgbmocap-1.Clegger.0-linux-x86_64.tar.gz.sha256 # OK, exit 0
rm -rf /tmp/relverify && mkdir /tmp/relverify && tar -xzf dist/rgbmocap-1.Clegger.0-linux-x86_64.tar.gz -C /tmp/relverify
cd /tmp/relverify/rgbmocap-1.Clegger.0-linux-x86_64 && sha256sum -c SHA256SUMS   # 2743/2743 OK
diff -r /tmp/relverify/rgbmocap-1.Clegger.0-linux-x86_64 dist/rgbmocap-1.Clegger.0-linux-x86_64  # empty, exit 0
bash -n dist/rgbmocap-1.Clegger.0-linux-x86_64/install.sh               # exit 0
python3 -m py_compile dist/rgbmocap-1.Clegger.0-linux-x86_64/app.py     # exit 0
```

- The fixes are present in the shipped copies — `install.sh:151` `need_pin`, lines 164/167 arms, line 183 `install_torch` guard; `app.py:112` `with_name`; `platform_compat.py:39/97/147`.
- Not verified, and why: `./install.sh` was never run from the archive (a real run re-downloads ~47 GB of runtimes and weights; its `--check` mode had no `requirements/` inside `packaging/release/`, so D39's function-level harness stands in); the GUI cannot launch here (no `runtime_gui`), so `app.py` and `mocap/gui.py` are compile-checked only; the tarball is content-identical but not byte-reproducible across machines (gzip stores an mtime).
- This supersedes D39's sentence that the tree was not regenerated. Only `dist/` is tracked, so `git status` shows exactly those 9 modified files; this note lives in the untracked `docs/`.

### D41 — change review 2026-12-04: two install.sh defects, two findings rejected (S4)

- Review of changes since 2026-12-02 13:45 (Qwen 0.29.2, plan mode), four items against `dist/…/install.sh` and `dist/…/app.py`. Two real, one real but not as described, one false positive; its quoted line numbers were wrong in three of four cases, so each was located in the source first.
- **1. `--help` printed a truncated banner (real, fixed).** `sed -n '2,22p'` stopped two bullets into "Notes that matter if you edit this file". The reviewer's symptom was wrong — **all seven usage lines printed**; what was cut was the notes. Range `2,29`, which ends at the last note bullet and does not reach `set -euo pipefail` on line 30. Measured: 28 lines, previously 21.
- **2. `--help` printed nothing when invoked by path (real, found while checking 1, fixed).** `APP_DIR`/`cd "$APP_DIR"` run before the `--help` arm reads `${BASH_SOURCE[0]}`, so `bash packaging/release/install.sh --help` from the parent directory gave an empty banner plus `sed: can't read packaging/release/install.sh`, exit 0. Added `SELF="$APP_DIR/${BASH_SOURCE[0]##*/}"` beside `APP_DIR`; both invocations now print the same 28 lines.
- **3. `install_base` leaked its `mktemp -d` on failure (real, small, fixed).** `set -e` aborts on a failing `uv` before the `rm -rf "$tmp"`; `install_overlay` has the same shape. `trap 'rm -rf "$tmp"' RETURN` does not work — the trap body runs after the frame is gone, so `set -u` aborts the cleanup itself (`t.sh: line 1: tmp: unbound variable`, temp dir left behind). Fix: a global `PIN_TMP` set beside the local in both functions, plus one top-level `trap 'rm -rf "${PIN_TMP:-}"' EXIT`.

| Harness variant (extracted `install_base`, stubbed `run` returning 1, real `set -euo pipefail`) | Exit | `tmp.*` left in /tmp |
| --- | --- | --- |
| without the trap | 1 | **1** (`/tmp/tmp.52GKnkVXY8`) |
| with the trap | 1 | **0** |

- **Rejected — "`free_gib` is 3.8 % low".** The unit arithmetic is inverted: `df -Pk` reports 1 KiB blocks and 1,048,576 KiB **is** 1 GiB, so `$4/1048576` is GiB. Measured: `avail_kiB=366629352` → `366629352/1048576 = 349.6` GiB against `df -h`'s `350G` (0.1 % apart; the 0.4 GiB gap is `%d` truncation plus `df -h` rounding). Dividing again would report 0.34 GiB.
- **Rejected — "`del _typing.Self` misses a `typing_extensions` re-import".** Importing `typing_extensions` does not write to `typing`; only shiboken6's shim does, once, and `app.py` deletes the attribute after the last PySide6 import and before `mocap.gui`. Measured with the shipped interpreter (`runtime/bin/python` 3.10.21): inject → `hasattr(typing,'Self')` True, `del` → False, `import typing_extensions` again → still False. The proposed extra `del typing_extensions.Self` would be dead code.
- Release rebuilt with the same command and shape as D40; only `install.sh`, `SHA256SUMS` and `RELEASE.json` (`built` 2026-12-02 → 2026-12-04) differed from the D40 build — `app.py` and `mocap/` untouched by this review. Tarball 39,168,804 B, sha256 `ab105fef…b0479de3` — **superseded by D42**. Checks: the D40 block, plus `diff -q packaging/release/install.sh dist/…/install.sh` identical and `( cd dist/… && ./install.sh --help | wc -l )` → 28.
- Not done: see D40 (no real archive install run, no GUI on this host); no mail reply, `Qwen` is a review service (D41).

### D42 — review 2026-12-05: two of four install.sh findings real (`--check` now hashes assets) (§7 note)

- Reviewer: Qwen notes digest of 2026-12-04 20:35 and 2026-12-05 04:10 EST, both against `dist/rgbmocap-1.Clegger.0-linux-x86_64/install.sh`. Same rule as D41: fix `packaging/release/install.sh`, rebuild the tree, never edit the copy under `dist/`.
- **1. `--check` counted assets by existence only (real, fixed).** `fetch_external_assets` re-downloads a file whose SHA-256 does not match `installer/external-assets.json`, but `report_state` only tested `[ -f "$entry" ]`, so `--check` could print "all present" while a real run would refetch — or fail. The block is now one python pass over the manifest reporting `N missing, M hash mismatch` or `all present and hash-verified`. Measured on a sandbox tree (2 assets, one correct, one byte-changed, plus one absent entry):

```
   source assets: 1 missing, 1 hash mismatch - ./install.sh --assets
   source assets: all present and hash-verified      # after restoring the file
```

- **2. `update_profile_pins` ran unguarded on an incomplete tree (real, fixed).** An absent `mocap/runtime_registry.py` gave a raw `FileNotFoundError` traceback from the heredoc; now `[ -f mocap/runtime_registry.py ] || die "…release tree is incomplete"` runs first, and the `--dry-run` branch prints each intended pin:

```
   (dry run) would pin shared torch 2.7.1+cpu in mocap/runtime_registry.py
   (dry run) would pin exmr  torch 2.8.0+cpu in mocap/runtime_registry.py
error: mocap/runtime_registry.py is missing; the release tree is incomplete   # registry deleted, exit 1
```

- **Rejected — "`--help` after options is an unknown option" (2026-12-04 20:35).** The pre-scan at line 55 iterates the whole `"$@"` before the main loop, so position does not matter. Measured in the shipped tree: `./install.sh --check --help | head -1` → `RGB MoCap - Linux installer for the source release.`, exit 0; `./install.sh --help --check` identical. The 2026-12-05 item calls the same loop "harmless" and asks for single-pass parsing; folding it into the main `while` would change `--bogus --help` from printing help to dying, so the pre-scan stays.
- **Rejected — "overlay verification uses the base interpreter because `-I` ignores `PYTHONPATH`".** `verify_profile` calls `mocap.runtime_registry.activate('.', '<key>')`, which does `sys.path.insert(0, overlay)` for overlay profiles and then checks every declared package's `module.origin` is under the overlay (or the base site), raising otherwise; `-I` never enters into it. The suggested `sys.path.insert` would duplicate what `activate` already did.
- Current release (this is the shipped one): `python3 packaging/make_release.py --version 1.Clegger.0`, exit 0 — 2734 source files / 61.8 MiB, 1107 skipped, 2743 files in the tree / 62.3 MiB.

| Quantity | Value |
| --- | --- |
| tarball bytes | **39,168,853** |
| tarball sha256 | **`77eb12da5672def3d55bd27f9a0038f6c42b7fd8ee637a770fcadeda431d7fe7`** |
| tree `install.sh` sha256 | **`da3af8de7feadc26dcb385e2aaf84af78a3fb1f563f8b36ab203544fadf8f74c`** |
| `RELEASE.json` built | **2026-12-05** |

- Checks (measured 2026-12-05): `bash -n` on the source and the shipped copy, exit 0; `sha256sum -c SHA256SUMS` in the tree 2743/2743 OK; tarball `.sha256` OK; extract to `/tmp/relverify`, 2743/2743 OK and `diff -r` empty; `diff -q packaging/release/install.sh dist/…/install.sh` identical; shipped `./install.sh --help | wc -l` → 28; shipped `./install.sh --check` → `source assets: 25 missing - ./install.sh --assets` (the 25 entries are not in the repo, unchanged from D41).
- Not done: a real `./install.sh` run from the archive (~47 GB of runtimes), and the GUI still cannot start on this host (D40). No mail reply — `Qwen` is a review service, not a chat.
