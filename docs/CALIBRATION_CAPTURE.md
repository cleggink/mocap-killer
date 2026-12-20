# Focal-length calibration: capture checklist

The pipeline has never had a measured focal length for its footage. `mocap/flow_camera.py`,
`mocap/engines.py` and `mocap/person_tracking.py` all use `fx = hypot(width, height)`,
which is a pinhole *default*: about 47° horizontal FOV for 16:9, regardless of the lens.
Every camera estimate has been scored against that guess, and the room-metrology attempt
in `AGENTS.md` §11 shows the existing clip cannot supply a real number.

One short clip fixes this permanently, provided it is shot with **the same camera, lens,
zoom, focus and resolution** as the footage the app will process. Ten seconds of setup,
then `tools/calibrate_focal.py` returns `fx`, `fy`, `cx`, `cy` and the distortion.

## What to print

- A chessboard with a **known number of inner corners**, 9x7 squares (8x6 inner corners)
  is the default. Any size works if you pass `--cols/--rows`.
- Matte paper, **flat** (no curl, no glass over it). Gloss and bubbles are the usual
  cause of a bad fit.
- Measure **one square** with a ruler and keep the number: pass it as `--square` in
  metres. It sets the metric scale of the board pose, not the focal, but the JSON is
  more useful with it right.
- A4/A3 is plenty. Bigger is better only because it fills the frame from further away.

## Camera settings

Lock these to whatever the motion-capture footage uses. If they differ, the calibration
describes a different camera and is worthless for the mocap project.

- Same device, same lens (not the ultrawide after a wide shot), same zoom.
- **Maximum resolution** the app will see; no digital zoom and no in-camera crop.
- Turn **stabilisation and electronic crop off** if the app's footage also has them off;
  if the app's footage came from a stabilised mode, say so when handing the clip back.
- Focus and exposure locked, if the camera allows it. Autofocus hunting mid-clip smears
  the corners.
- High shutter for sharpness; no motion blur.

## How to shoot

- Film the board on a **static camera**; move the board, not the camera.
- **15-25 distinct poses**, held ~1 s each, fully inside the frame.
- Cover the frame: centre, four corners, four edges. A board that only ever sits in the
  middle leaves `cx/cy` unconstrained.
- Tilt the board **20-45°** about two different axes per pose. A board always parallel to
  the sensor cannot separate focal length from distance — this is the single most
  important instruction.
- Vary distance over roughly **1:2** (e.g. 0.8 m to 1.6 m) so the board spans both small
  and large in frame.
- Even, diffuse light; no glare spot on the paper; no hard shadow across squares.
- 20-40 s total is ample. 15-20 stills are equally fine — `--input` accepts a directory.

## Hand back

1. The clip (or frame directory), unedited and at full resolution.
2. Inner-corner counts (`cols` x `rows`) and the measured square size in mm.
3. The resolution, and whether the recording was cropped, stabilised or digitally zoomed.
4. Which motion-capture project this camera will be used for, so the numbers are stored
   next to the right footage.

## Analyse

```bash
.venv-pose/bin/python tools/calibrate_focal.py \
    --input media/calibration_clip.mp4 \
    --cols 8 --rows 6 --square 0.040 \
    --out out/calibration.json \
    --compare-vggt _rgbmocap/.linux-spike/pan163/flowhmr/flow_camera.npz
```

Omit `--cols/--rows` to let the tool try the common board sizes and report what it found.
`--target-resolution 1280x720` rescales the result if the app's footage is a different
size but the same lens and framing.

## Accepting the result

- **Reprojection RMS under 1 px** is a good fit. `1-2 px` means blur, focus or a warped
  board. Over 2 px, reshoot.
- `fov_w` must be plausible for the lens you used: a phone main camera is usually
  60-75° horizontal, an action camera wider, a telephoto much narrower.
- `cx/cy` should land near the image centre; a large offset usually means the board never
  visited the edges.
- `fx / hypot(w,h)` tells you immediately how wrong the pipeline's default was. A value
  near 1.0 means the default was fine for this camera; 0.6 means it was 1.6x off.
- Warnings printed by the tool are advisory but each one names a real weakness; fix the
  capture and rerun rather than ignoring them.

## Applying it

1. Store `out/calibration.json` next to the project; it is a measurement, not a build
   artifact, so it belongs in version control.
2. Use `K` for that footage wherever the pipeline currently builds `hypot(w, h)`, and
   record the change in `AGENTS.md` with the RMS and the resulting `fx`.
3. Re-run `flow_camera` / the fitted tool and compare against the default-intrinsics run.
   With a measured focal the camera yaw error finally has a meaningful denominator:
   previously "0.58x of 7.79°" was a ratio against an assumed 1730 px.

## If a printer is not available

A weaker but usable substitute: put **two marks a measured distance apart** on a wall,
shoot them **face-on** from a taped distance, and use

```
fx = pixel_distance_between_marks * camera_to_wall_distance / real_distance
```

Face-on matters: a few degrees of obliquity biases the estimate by percent-level, and
unlike the checkerboard this method cannot correct for it. Prefer the board.

## Regression clip (real footage, independent reference)

Before relying on the tool, it was checked against a clip whose calibration someone else
published, so the answer is not graded by the same code that produced it.

- Source: `example_input/chessboard.avi` from **smidm/video2calibration** (MIT),
  `https://raw.githubusercontent.com/smidm/video2calibration/master/example_input/chessboard.avi`,
  10,630,282 bytes, sha256 `084e0980e5812ab6…`. The repo's own `example_output/calibration.yaml`
  is the reference. It is scratch input, not a deliverable, so it lives in
  `_rgbmocap/.linux-spike/calib_smidm/` and is re-fetched rather than committed.
- Clip: 1280×720, 25 fps, 89 s, 2,228 frames, board 9×6 inner corners.

| | fx | fy | cx | cy | RMS |
|---|---|---|---|---|---|
| Reference (video2calibration) | 774.56 | 772.96 | 619.69 | 352.50 | 1.02 px |
| `calibrate_focal.py` | 758.6 | 758.3 | 623.5 | 358.4 | 1.06 px |
| difference | −2.1 % | −1.9 % | +3.8 px | +5.9 px | — |

Reproduce with:

```
.venv-pose/bin/python tools/calibrate_focal.py \
    --input _rgbmocap/.linux-spike/calib_smidm/chessboard.avi \
    --cols 9 --rows 6 --square 0.025 --out out/calibration_smidm.json
```

That run found two real defects, both now fixed:

1. **First-40-detections bias.** The tool used to keep the first `--max-views` detections.
   On this clip the opening seconds are one face-on hold, so the focal was barely
   constrained and came out at **2863.6 px — 3.7× too long**, with RMS 1.72 px that
   looked acceptable. Views are now sampled with a stride across the whole clip
   (`--stride`, auto by default), which gave 758.6 px in 65 scanned frames. This is the
   same degeneracy as the room-metrology attempt: without a distance or pose spread the
   focal simply is not in the data, and a plausible-looking RMS does not reveal it.
2. **Half-resolution size probe.** Auto-detection probed candidate boards at 640×360,
   where a 9×6 grid is unreadable but the coarse 4×3 sub-grid inside it still detects, so
   it locked onto 4×3 and produced fx 762 / fy 471 — caught by the square-pixel gate.
   Probing is now full resolution and tries the largest board first, stopping at the first
   real match: `11x8 0/6, 10x7 0/6, 9x6 3/6 → using 9x6`, same answer as passing the size
   explicitly.

Synthetic known-answer check (16 rendered views, true fx 1468.6): **1470.4 px, +0.12 %,
RMS 0.06 px**, identical with and without `--cols/--rows`.

This clip validates the *tool*. It cannot set our focal: its camera, lens and zoom are not
ours, which is why it reads 80° horizontal where the app assumes 47°. The commit that
matters is still a board shot on the actual camera.
