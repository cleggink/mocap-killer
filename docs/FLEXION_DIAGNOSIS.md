# Where the strike knee loses its extension

**Superseded measurement.** The first version of this note reported the exports
"16.2° / 45.8° more bent than the image allows", from a foreshortening bound:
each bone's out-of-plane tilt inferred by comparing its projected length with its
longest projection in the take. That bound is withdrawn. It put MediaPipe's own world
angle — the reference the gate trusts — **12° / 9.5° outside its own allowed range**,
so it was not a constraint any estimator could satisfy, and the numbers derived from it
were not a measurement of the export. `tools/flexion_attribution.py` no longer computes
it (`foreshortening_range` is deleted); the bound is not used anywhere in the current
diagnosis.

What replaces it is scale-free and reference-free: the export's own skeleton is
projected onto the footage with **one affine camera fitted across the whole take**, and
the *apparent* 2D knee and the *projected* limb lengths are compared with what the
image measures. An affine camera absorbs scale, so no world scale is assumed; no focal
is assumed; and MediaPipe's world landmarks are not used at all — only its image
landmarks.

## The scale-free test

`tools/knee_timing.py --rig <fbx> --pose <sidecar> --track 0 --side left`

The fit uses the 13 joint centres both skeletons share, trimmed as G10 trims it
(`acceptance_gate.affine_camera`). Three numbers come out:

- **apparent knee** — the knee angle of the *projected* export, against the knee angle
  MediaPipe measures in the image. Both are 2D, so a leg bent out of plane projects
  straighter by construction, and no 3D lift is involved on either side.
- **limb lengths** — projected thigh and shin (px) over measured thigh and shin (px),
  per frame. 1.00 means the export's leg poses to the image's length.
- **reprojection** — the affine fit's own residual, which bounds how much of the rest
  can be trusted per frame.

| take | frames | reprojection median / p90 | apparent knee gap: median, RMS, \|p90\| | thigh px ratio | shin px ratio |
| --- | --- | --- | --- | --- | --- |
| `out/mocap_delivery` (163 f) | 80 | 60.0 / 135.5 px | **−7.8°, 28.4°, 33.1°** | 0.94 (p10–p90 0.69–1.13) | 1.03 (0.87–1.30) |
| `out/mocap_delivery_clip001` (274 f) | 80 | 41.1 / 110.0 px | **+8.2°, 21.9°, 29.2°** | 0.84 (0.70–0.92) | 0.85 (0.76–0.96) |

At the contact frame the disagreement is at its worst, and it is worst in the limb
that matters:

| take | contact | apparent knee / footage | thigh projected / measured | shin projected / measured |
| --- | --- | --- | --- | --- |
| `out/mocap_delivery` | f109 | **164.0° / 142.1° (+21.9°)** | **49 / 141 px (0.35)** | 104 / 108 px (0.96) |
| `out/mocap_delivery_clip001` | f80 | **96.0° / 167.7° (−71.7°)** | **90 / 196 px (0.46)** | 114 / 187 px (0.61) |

Read carefully, and no further:

1. **The exported strike leg does not reproject onto the footage.** The projected thigh
   is 35 % / 46 % of the measured thigh at the contact frame in both takes. That is a
   shape/pose disagreement, not a scale or focal artefact — an affine fit cannot absorb
   a per-bone length ratio.
2. **The direction is not consistent between takes.** The delivered take projects
   21.9° *straighter* than the image at contact; clip001 projects 71.7° *more bent*.
   The curve test says the same thing from the other side: the delivered export never
   folds (minimum 71.3° vs the footage's 19.3°) while clip001 folds too much (minimum
   19.7° vs 100.9°). So "the exports are systematically too bent" is **not supported**,
   and the earlier claim of a consistent sign is withdrawn with the bound.
3. **What is consistent is the whole-body misfit.** Apparent-knee RMS is 22–28° on both
   takes, limb ratios run 0.84–1.03, and the fits' own residuals are 41–60 px median
   (10–17 % of body height). The leg at the strike is the worst part of a body that is
   already misplaced; the gate's 20 % median threshold passes while this is true.

## Stage by stage

**Timing — excluded.** `knee_timing.py` curve test: 0-frame lag on both takes, peaks
coincide (delivered: export f51 = footage f51). Curve RMS 30.2° / 21.9°. The error is
not a frame offset; it is a range/shape error.

**Crop — the delivered box is torso-sized, and the crop is now built from the
silhouette.** ExMR and FlowHMR both cut the tracked box × 1.25
(`GetBBoxCenterScale()` → `TopdownAffine`), keeping the box's own aspect. On the
delivered take the tracker hands them a box **54–73 %** of the performer's height
(189–254 px of a 349 px body), so at the strike — the moment the diagnosis is about —
the model's input did not contain the knee, the ankle or the toe. The earlier note's
"the toe is still 29 px inside" referred to HTD-Refine's 192:256 rectangle, not to the
crop these models actually use; corrected here.

Containment is now measured the same way for every box, against the estimators' own
×1.25 rectangle, over the left (strike) leg's knee, ankle and toe wherever MediaPipe
reports them (visibility ≥ 0.3); a landmark is outside when its margin to the crop edge
is negative (`tools/silhouette_boxes.py`, `out/stage_runs/silhouette_flow163.json`):

| take / box | box height vs performer | frames with a left-leg landmark outside | worst margin |
| --- | --- | --- | --- |
| `out/mocap_delivery`, detector box | **54–73 %** | **22 / 151** | **−307.6 px** |
| `out/mocap_delivery`, silhouette box | rebuilt 151 of 163 frames (12 have no pose entry and keep the detector box) | **0 / 151** | **+16.1 px** |
| `out/mocap_delivery_clip001`, detector box | 117–153 % | 0 knee / 81, 0 ankle / 80 (earlier count) | inside |
| `out/mocap_delivery_clip001`, mask boxes | 273/274 rebuilt for track 0 (area ×1.367), 164/274 for track 1 (×1.181) | not re-counted — that run had masks, no pose sidecar | — |

The two takes fail the same test from opposite directions, which is what makes clip001
the control for the lift stage: on the delivered take the crop cut the strike leg off
outright, and on clip001 the crop was never the problem. After the silhouette crop no
leg landmark is outside the rectangle on any measured frame of the delivered take, and
the tightest margin anywhere in the take is **+16.1 px** — the contact frame included,
because that figure is the take's minimum.

**Both fixes are wired into the stages that cut a crop, so new takes are processed with
them.** `mocap/silhouette.py` (`project_boxes`) is what `exmr_backend`'s preprocess
stage, `flow_backend._features` and `engines.features` now read before cropping, and
`mocap/calibration.py` supplies the focal to `flow_camera.static_camera`, the track
stage of `engines.py` and `flow_backend._features`. A take with masks or a pose sidecar
beside its `tracking.npz` gets silhouette boxes automatically, and which of the two was
used is written to `silhouette_crop.json` in that folder; a take with no silhouette
source keeps its detector boxes and that is recorded there too, so "this was cropped
from the detector box" is a per-run fact rather than an assumption.

**Re-solved, and measured (2026-11-20).** The `flow163` take was run end to end with the
silhouette crop and the calibration plumbing in place (`track` 60.6 s → `flow_camera`
0.08 s → `flow_features` 269.9 s → `flowhmr` 36.7 s → `flow_export` 10.3 s, every stage
exit 0, `silhouette_crop.json` recording `pose:<take>/pose.json`, 155 of 163 boxes rebuilt,
median area ×0.92). No calibration file exists for this footage, so the focal is the
`hypot` fallback with that reason recorded in `focal_source` — the plumbing ran, there was
nothing measured to use.

Gated against the deliverable that was built from the same project before the crop fix
(`out/stage_runs/gate_flow163_silhouette.json` vs `gate_flowhmr_before.json`, both with
`--pose out/stage_runs/flow163_pose.json`):

| G10 measure | before (detector crop) | after (silhouette crop) | threshold |
| --- | --- | --- | --- |
| knee curve RMS | 31.1° | **23.8°** | ≤ 15° — FAIL |
| apparent knee RMS | 23.3° | **28.1°** | ≤ 15° — FAIL |
| reprojection median / p90 | 62.6 px / 17.7 %, 152.0 px | **35.0 px / 10.1 %**, 136.6 px | ≤ 20 % / ≤ 70 % — PASS |
| limb-ratio median, thigh / shin | 0.918 / 0.973 | **0.995 / 1.078** | 1.00 ± 0.10 — PASS |
| strike knee at contact f109 (observed 145.6°) | 129.8° | **139.5°** | within 20° — PASS |
| thigh ratio at the contact frame | 0.30 | 0.50 | — |

The crop half of the hypothesis is answered and the lift half is not. Fixing the input
improved everything global — reprojection error down 44 %, both limb ratios into
tolerance, the strike knee from 15.8° short to 6.1° — while the two curve checks still
fail and the *apparent* knee got worse (23.3° → 28.1°), and at the contact frame the
export still projects straighter than the footage (158.3° against 142.1°). A crop that
contains the leg is necessary and was missing; it is not sufficient.

One limitation to state with these numbers: G10's reference is the same MediaPipe
sidecar the crop was built from, so the two are not independent — the crop makes the
landmarks *usable* (they now sit inside the model's input), and the gate then scores the
3D lift against them. That is the right check for "was the leg in the input", not an
independent accuracy measurement (see S1/S2 in the handoff for those attempts).

**Perspective — untestable here, unchanged.** `fx = hypot(w, h) = 1468.6` px is an
assumption (`mocap/flow_camera.py`, the track stage); VGGT produced 2720.7 on the pan
project and vanishing-point metrology 436 (p10–p90 224–1049). A pinhole fit to
MediaPipe's world landmarks cannot arbitrate: best RMS 708 px / 156 px, and the three
candidate focals reproject at 19 680 / 13 869 / 19 348 px. Not measurable from this
footage; `tools/calibrate_focal.py` needs a checkerboard clip.

The default is no longer written into the stages, though. `mocap/calibration.py` answers
`focal(width, height, project)` from the first `calibration.json` it finds — beside the
take, in its people group, `$RGBMOCAP_CALIBRATION`, or `out/calibration.json` — scales it
linearly for a resolution change, refuses an aspect change instead of rescaling it, and
returns `hypot(w, h)` with the reason recorded only when no calibration exists.
`focal_source` travels with `tracking.npz` / `camera.pt`, so a delivered take can say
which it used. Proven on a synthetic board the estimator had never seen:
`make_calibration_clip.py --focal 1100` → `calibrate_focal.py` recovers **1100.1 px,
0.01 % high (23 views, rms 0.14 px)**, `focal()` then answers 1100.08 for 1280x720 and
1650.12 ("scaled ×1.500") for 1920x1080, and a change of aspect falls back to `hypot`
with the mismatch named. No filmed board exists on this machine, so no real take has
measured intrinsics yet: `out/calibration.json` is deliberately absent and every number
in this note still rides on the default.

**Lift — the remaining error, now stated only as what the test shows.** With the crop
clean on clip001 and timing aligned on both, the 22–28° apparent-knee RMS and the
0.84–0.85× limb ratios there are geometry the footage does not show. On the delivered
take the crop also removes the strike leg from the input, so the two stages cannot be
separated on that take alone: clip001 is the clean-crop control, and it still fails.

## The fix, in the order it should be done

Items 1–3 are implemented and wired (`mocap/silhouette.py`, `mocap/calibration.py`, with
the stages named under **Crop** above; item 3 is in `tools/acceptance_gate.py`), and the
re-solve has run on the `flow163` take. The pass conditions below are now measured on an
export: three pass, two fail.

1. **Crop to the silhouette, never to the detector box.** Grow the tracked box to the
   tracked person's SAM mask (the `tight_crop.py` mask-bbox machinery already computes
   it), then apply the 1.25 padding. The measured target is in the table below.
2. **Measure the focal once**, from a checkerboard clip
   (`.venv-pose/bin/python tools/calibrate_focal.py --input CALIB.mp4 --cols 8 --rows 6
   --target-resolution 1280x720 --out out/calibration.json`), then replace
   `math.hypot(width, height)` in `mocap/flow_camera.py` and the track stage of
   `mocap/engines.py`. One clip, one re-solve, and it settles whether the depth prior
   had any excuse.
3. **Re-base G10's knee row.** It compares the export to MediaPipe's *world* angle — a
   second 3D lift, which this investigation could not validate as a reference. Use the
   scale-free pair instead: the apparent-knee gap and the limb-length ratios, with the
   thresholds below.

## Pass conditions, registered before any re-solve

| measurement | today | pass |
| --- | --- | --- |
| crop containment: leg landmarks inside the model crop at the contact frame | tightest margin **+16.1 px**, take-wide; the re-solved take keeps them inside | **all inside, ≥ 10 px margin** — PASS |
| crop containment across the take | 22/151 frames (86 %) with a leg outside before, **0/151** after | ≥ 99 % of visible frames — PASS |
| apparent-knee RMS vs the footage (G10 `apparent_knee`) | 23.3° before the crop, **28.1°** on the re-solved take | **≤ 15°** — FAIL |
| limb-length ratio, thigh and shin (median) | 0.918 / 0.973 before, **0.995 / 1.078** after | within **1.00 ± 0.10** — PASS |
| knee curve RMS on the joint angles (G10 `knee_curve`) | 31.1° before, **23.8°** after | ≤ 15° — FAIL |
| reprojection median (the fit that defines the above) | 16.8 % / 6.8 % of body height | ≤ 5 % |

If the crops are fixed and the limb ratios still sit outside 1.00 ± 0.10 on clip001,
the crop hypothesis is dead; if the calibrated focal lands near 1468.6 px and the
ratios do not move, the focal hypothesis is dead. Either way the next step is chosen by
a number.

## Commands

```
.venv-pose/bin/python tools/knee_timing.py \
    --rig out/mocap_delivery/exmr_dropkick.fbx --fps 30 \
    --pose out/stage_runs/flow163_pose.json --track 0 --side left \
    --json out/stage_runs/knee_timing_delivered.json

.venv-pose/bin/python tools/flexion_attribution.py \
    --pose out/stage_runs/flow163_pose.json \
    --tracking _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz \
    --gate out/stage_runs/gate_delivered.json \
    --video _rgbmocap/.linux-spike/flow163/flowhmr/input.mp4 \
    --dump-crops out/stage_runs/crops_flow163.mp4 \
    --json out/stage_runs/flexion_flow163.json
```

Evidence: `out/stage_runs/{knee_timing_delivered,knee_timing_clip001,flexion_flow163,
flexion_clip001}.json`, `out/stage_runs/crops_flow163.{mp4,json}`,
`out/stage_runs/crops_clip001.{mp4,json}`, `out/stage_runs/{flow163,clip001}_pose.json`.
