#!/usr/bin/env python3
"""Fixture checks for the modules the last three rounds changed, using recorded takes.

Not a unit-test framework: each check prints PASS, FAIL or BLOCKED and compares against a
number that was measured on a real take and written down here, so a later edit that moves
the behaviour is visible instead of silently changing the delivery.

    .venv-pose/bin/python tools/test_mocap_units.py --json out/stage_runs/unit_checks.json

A fixture that is absent is BLOCKED with the path it wanted, never a pass.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "_rgbmocap"))
from acceptance_gate import parse_bvh

RESULTS = []


def record(name, status, detail):
    RESULTS.append({"check": name, "status": status, "detail": detail})
    print("%-28s %-8s %s" % (name, status, detail))


def fixture(relative: str) -> Path | None:
    path = ROOT / relative
    return path if path.exists() else None


def check_focal():
    from mocap.calibration import focal
    board = fixture("out/stage_runs/calibration_synth.json")
    if board is None:
        record("focal native", "BLOCKED", "out/stage_runs/calibration_synth.json missing")
        return
    # `focal` looks for `<project>/calibration.json`; hand it a directory that has one.
    with tempfile.TemporaryDirectory() as holder:
        shutil.copyfile(board, Path(holder) / "calibration.json")
        fx, source = focal(1280, 720, holder)
        ok = abs(fx - 1100.08) < 0.5
        record("focal native", "PASS" if ok else "FAIL", "%.2f px (%s)" % (fx, source))
        scaled, _ = focal(1920, 1080, holder)
        ok = abs(scaled - 1100.08 * 1.5) < 1.0
        record("focal scaled", "PASS" if ok else "FAIL", "%.2f px at 1920x1080" % scaled)
        refused, why = focal(960, 720, holder)
        ok = abs(refused - np.hypot(960, 720)) < 0.5
        record("focal aspect refusal", "PASS" if ok else "FAIL", why[:70])


def check_identity():
    from mocap.calibration import source_identity
    project = fixture("_rgbmocap/.linux-spike/flow163/flowhmr")
    if project is None:
        record("focal identity", "BLOCKED", "flow163 project missing")
        return
    before = source_identity(project)
    record("focal identity default", "PASS" if before == "default:hypot" else "FAIL", before)


def check_offsets():
    """`offsets` must put the pelvis on the tracked hip, in the take's camera frame."""
    from mocap.root_anchor import offsets
    fx = 1000.0
    K = np.array([[fx, 0.0, 640.0], [0.0, fx, 360.0], [0.0, 0.0, 1.0]])
    frames = 5
    joints = np.zeros((frames, 22, 3))
    joints[:, 0] = [0.0, 0.0, 5.0]                 # pelvis 5 m in front, on the axis
    world_to_camera = np.eye(3, 4)
    # The solver is gauged at frame 0, so the target has to move to be measurable.
    target_u = np.array([640.0, 700.0, 740.0, 760.0, 780.0])
    shifted, _ = offsets(joints, target_u, K, world_to_camera, smooth=1)
    expected = (target_u - target_u[0]) * 5.0 / fx
    error = float(np.max(np.abs(shifted[:, 0] - expected)))
    ok = error < 0.01
    record("root offsets", "PASS" if ok else "FAIL",
           "frame 2 shift %.4f m against %.4f expected (worst frame off by %.4f)"
           % (shifted[2, 0], expected[2], error))


def check_hip_pixels():
    """`hip_pixels` priority: take keypoints, then a usable sidecar, then boxes.

    The user-test fixture is a numpy copy of the real take (points, boxes and the series
    produced from them). Torch is not imported by this suite: a module stub serves the
    same array through `torch.load`, so the keypoint branch is exercised, not reimplemented.
    """
    from mocap.root_anchor import hip_pixels
    fixture_path = fixture("out/stage_runs/root_anchor_review/hip_pixels_fixture.npz")
    if fixture_path is None:
        record("hip pixels priority", "BLOCKED", "hip_pixels_fixture.npz missing")
        return
    with np.load(fixture_path, allow_pickle=False) as data:
        points = data["points"].copy()
        boxes = data["boxes"].copy()
        expected = data["expected"].copy()
        expected_note = str(data["note"].item())
    if points.ndim != 3 or len(expected) != len(points):
        record("hip pixels priority", "FAIL", "fixture shape %r" % (points.shape,))
        return

    def landmarks(x):
        rows = [{"x": 0.0, "visibility": 0.0} for _ in range(33)]
        for index in (23, 24):
            rows[index] = {"x": x, "visibility": 0.9}
        return rows

    def entry(left, right):
        return {"people": [{"track": 7, "landmarks": landmarks(left)},
                           {"track": 9, "landmarks": landmarks(right)}]}

    frames = 3
    # Boxes that follow track 9, not track 7, so the nearest-track choice is measured.
    sidecar_boxes = np.array([[680.0, 0.0, 720.0, 100.0]] * frames)
    pose = {"width": 1000.0, "frames": [entry(0.10, 0.80) for _ in range(frames)]}
    no_width = {"width": 0.0, "frames": [entry(0.10, 0.80) for _ in range(frames)]}

    previous = sys.modules.get("torch")
    module = types.ModuleType("torch")
    module.load = lambda *args, **kwargs: points
    sys.modules["torch"] = module
    try:
        with tempfile.TemporaryDirectory() as holder:
            project = Path(holder)
            sidecar, sidecar_note = hip_pixels(project, pose, frames, sidecar_boxes)
            boxed, box_note = hip_pixels(project, no_width, frames, sidecar_boxes)
            (project / "exmr_keypoints.pt").write_bytes(b"stub")
            keypoints, key_note = hip_pixels(project, pose, len(points), boxes)
    finally:
        if previous is None:
            sys.modules.pop("torch", None)
        else:
            sys.modules["torch"] = previous

    sidecar_ok = sidecar == [800.0] * frames and sidecar_note == "pose landmarks 23/24, track 9"
    box_ok = boxed == [700.0] * frames and box_note == "box centre"
    values = np.array([np.nan if value is None else value for value in keypoints])
    keypoint_ok = (key_note == expected_note
                   and np.array_equal(values, expected, equal_nan=True))
    ok = sidecar_ok and box_ok and keypoint_ok
    record("hip pixels priority", "PASS" if ok else "FAIL",
           "keypoints %d frames exact=%s (%s); sidecar track 9 %.0f px=%s; "
           "width 0 box %.0f px=%s"
           % (len(keypoints), keypoint_ok, key_note, sidecar[0], sidecar_ok,
              boxed[0], box_ok))


def check_silhouette():
    from mocap import silhouette
    project = fixture("_rgbmocap/.linux-spike/flow163/flowhmr")
    pose = fixture("out/stage_runs/flow163_pose.json")
    if project is None or pose is None:
        record("silhouette crop", "BLOCKED", "flow163 project or pose sidecar missing")
        return
    with np.load(project / "tracking.npz") as data:
        boxes = data["boxes"].copy()
        K = np.asarray(data["K"]).reshape(-1, 3)
    width, height = float(K[0, 2] * 2), float(K[1, 2] * 2)
    people = json.loads(pose.read_text(encoding="utf-8"))
    people = people if isinstance(people, list) else (people.get("frames") or people.get("people"))
    sources = silhouette.sources_from_pose(people, len(boxes), 0, width, height)
    rebuilt, report = silhouette.fit_boxes(boxes, sources, width, height, silhouette.DEFAULT_PAD)
    ok = report["rebuilt"] == 151 and abs(report["median_area_growth"] - 0.92) < 0.01
    record("silhouette crop", "PASS" if ok else "FAIL",
           "%d rebuilt, area x%.3f" % (report["rebuilt"], report["median_area_growth"] or 0))


def check_masks():
    from mocap import silhouette
    masks = fixture("out/stage_runs/clip001_masks")
    if masks is None:
        record("mask selection", "BLOCKED", "out/stage_runs/clip001_masks missing")
        return
    p1 = sum(1 for source in silhouette.sources_from_masks(masks, 274, 1) if source is not None)
    p0 = sum(1 for source in silhouette.sources_from_masks(masks, 274, 0) if source is not None)
    both = [source for source in silhouette.sources_from_masks(masks, 274, None)]
    ok = p1 == 164 and p0 == 273 and all(source is None for source in both)
    record("mask selection", "PASS" if ok else "FAIL",
           "track0 %d, track1 %d, no-track %d" % (p0, p1, sum(s is not None for s in both)))


def check_bvh_units():
    export = fixture("out/mocap_delivery")
    project = fixture("_rgbmocap/.linux-spike/flow163/flowhmr")
    if export is None:
        record("export units", "BLOCKED", "out/mocap_delivery missing")
        return
    check_units_in("delivery", export)
    if project is not None:
        check_units_in("stage project", project)


def check_units_in(label, export):
    lengths = bvh_root_lengths(export)
    if len(lengths) < 2:
        record("units (%s)" % label, "BLOCKED", "fewer than two BVH roots")
        return
    low, high = min(lengths.values()), max(lengths.values())
    ok = high / low < 1.5
    record("units (%s)" % label, "PASS" if ok else "FAIL",
           "x%.1f between %s" % (high / low, ", ".join("%s %.1f" % kv for kv in sorted(lengths.items()))))


def bvh_root_lengths(export):
    """Horizontal root path of each BVH, parsed the way the gate parses it."""
    lengths = {}
    for path in sorted(export.glob("*.bvh")):
        bvh = parse_bvh(path)
        names = [c.lower() for c in bvh["channels"]]
        if "xposition" not in names or "zposition" not in names:
            continue
        ix, iz = names.index("xposition"), names.index("zposition")
        rows = [[row[ix], row[iz]] for row in bvh["rows"] if len(row) > max(ix, iz)]
        if len(rows) > 2:
            lengths[path.name] = sum(abs(rows[i + 1][0] - rows[i][0])
                                     + abs(rows[i + 1][1] - rows[i][1])
                                     for i in range(len(rows) - 1))
    return lengths


def check_determinism_rules():
    """Glob outputs pair by pattern across runs; JSON file-stat pairs are ignored.

    The exported rig artifacts carry a fresh uuid on every run, so a filename-keyed
    comparison would see each run deleting the other's files. The first `flow_export`
    verdict was a false NOT DETERMINISTIC for exactly that reason.
    """
    import determinism

    with tempfile.TemporaryDirectory() as root:
        def snapshot(token: str, height: float, index: int, method: str = "rigid XZ offset",
                     samples=(163, 30)):
            run = Path(root) / ("run%d-%s" % (index, token))
            run.mkdir()
            for role in ("rig", "rig-joints", "reference"):
                np.save(run / ("initial_flow-%s-%s.npy" % (token, role)), np.arange(6.0))
            np.savez(run / "initial_joints.npz", joints=np.zeros((2, 3)))
            (run / "motion.bvh").write_text("Frames: 2\n", encoding="utf-8")
            (run / "initial_motion.bvh").write_text("Frames: 2\n", encoding="utf-8")
            (run / "initial_mixamo.json").write_text(json.dumps({
                "frames": 163, "height": height, "offset": [2.18, 0.0, 5.98],
                "method": method,
                # a two-integer measurement, not [bytes, mtime_ns] provenance
                "samples": list(samples),
                # the report names its own artefacts, token included
                "frames_file": "initial_flow-%s-rig.npy" % token,
                # [bytes, mtime_ns] provenance; the mtime moves on every rewrite
                "context": {"inputs": {"flow_prediction.pt": [521757, 1795197379092852911],
                                       "tracking.npz": [3227, 1795179275274070000 + index]}},
            }), encoding="utf-8")
            files, optional = determinism.snapshot(run, "flow_export")
            return {"run": index, "files": files, "optional": optional}

        first, second = snapshot("0f1e2d3c", 1.43, 1), snapshot("9a8b7c6d", 1.43, 2)
        diffs, equal = determinism.compare([first, second])
        rows = {row["file"]: row for row in diffs}
        paired = all(
            rows.get(pattern, {}).get("as") == {"1": "initial_flow-0f1e2d3c-%s.npy" % role,
                                               "2": "initial_flow-9a8b7c6d-%s.npy" % role}
            for pattern, role in (("initial_flow-*-rig.npy", "rig"),
                                  ("initial_flow-*-rig-joints.npy", "rig-joints"),
                                  ("initial_flow-*-reference.npy", "reference")))
        json_row = rows.get("initial_mixamo.json", {})
        stats = (json_row.get("same_sha256") is None
                 and json_row.get("ignored") == "file stats (bytes, mtime_ns)"
                 and not json_row.get("differences"))
        ok = equal and paired and stats
        record("determinism pairing", "PASS" if ok else "FAIL",
               "%d outputs, equal=%s, uuid globs paired=%s, mtime pairs ignored=%s"
               % (len(first["files"]), equal, paired, stats))

        # The other half of the rule: what the payload says still decides the verdict once
        # the byte digest and the stat pairs are set aside - the same numbers under a new
        # token stay equal, and a moved number, a moved string or a two-integer
        # measurement that merely looks like provenance are all caught.
        token_only = determinism.compare([first, snapshot("11112222", 1.43, 5)])[1]
        height_diffs, height_differs = determinism.compare([first, snapshot("11112222", 1.44, 6)])
        named = bool({row["file"]: row for row in height_diffs}
                     .get("initial_mixamo.json", {}).get("differences", {}).get("payload"))
        method_differs = determinism.compare([first, snapshot("11112222", 1.43, 7, "yaw only")])[1]
        counts_differ = determinism.compare(
            [first, snapshot("11112222", 1.43, 8, samples=(163, 31))])[1]
        caught = (token_only and not height_differs and not method_differs
                  and not counts_differ and named)
        record("determinism numbers", "PASS" if caught else "FAIL",
               "token-only equal=%s, height/method/count caught=%s, payload diff named=%s"
               % (token_only, not (height_differs or method_differs or counts_differ), named))


def check_determinism_optional():
    """A `?` output missing from every run is skipped; one a run stops writing is not."""
    import determinism

    declared = [name for name, optional, _ in determinism.outputs_for("flow_features")
                if optional]
    with tempfile.TemporaryDirectory() as root:
        run = Path(root) / "run"
        run.mkdir()
        # An empty take gives the real key set and the real optional map.
        absent, optional_names = determinism.snapshot(run, "flow_features")

    def written(names):
        return {name: ({"file": name, "digest": {"bytes": 1, "sha256": "0" * 64},
                        "arrays": {"values": np.arange(3.0)}, "provenance": False}
                       if name in names else None) for name in absent}

    required = set(absent) - set(optional_names)
    both = [{"run": index, "files": written(required), "optional": optional_names}
            for index in (1, 2)]
    diffs, equal = determinism.compare(both)
    skipped = (bool(optional_names and declared == sorted(optional_names)) and equal
               and not any(row["file"] in optional_names for row in diffs))
    record("determinism optional", "PASS" if skipped else "FAIL",
           "%s absent in both runs -> skipped=%s" % (",".join(sorted(optional_names)), skipped))

    diffs, equal = determinism.compare([
        {"run": 1, "files": written(required | set(optional_names)), "optional": optional_names},
        {"run": 2, "files": written(required), "optional": optional_names}])
    caught = (not equal
              and any(row["file"] in optional_names and row.get("missing") for row in diffs))
    record("determinism stops writing", "PASS" if caught else "FAIL",
           "run 2 drops %s -> caught=%s" % (",".join(sorted(optional_names)), caught))


def check_foot_slide():
    """foot_slide: a still foot scores no slide, a dragged one is caught frame by frame."""
    import foot_slide

    heights = np.full(20, 0.5)
    heights[4:12] = 0.10
    still = np.zeros((20, 2))
    dragged = np.c_[np.arange(20) * 0.03, np.zeros(20)]
    mask, floor = foot_slide.contact(heights)
    runs = foot_slide.runs_of(mask)
    calm = foot_slide.foot_report(heights, still, heights, still, runs)
    moving = foot_slide.foot_report(heights, still, heights, dragged, runs)
    ok = (runs == [(4, 11)] and abs(floor - 0.10) < 1e-9
          and calm["after"]["slide_path_m"] == 0.0
          and calm["quiet_before"]["after_drag_frames"] == 0
          and moving["after"]["step_mm_mean"] == 30.0
          and moving["delta"]["step_mm"] == 30.0
          and moving["quiet_before"]["after_drag_frames"] == 7)
    record("foot slide rules", "PASS" if ok else "FAIL",
           "floor %.2f m, runs %s, still %.2f m left, 3 cm/frame dragged %.2f m"
           % (floor, runs, calm["after"]["slide_path_m"], moving["after"]["slide_path_m"]))


def check_perspective_scale():
    """perspective_scale: a synthetic pinhole recovers a body built at 0.9x."""
    import perspective_scale as ps

    rng = np.random.default_rng(7)
    K = np.array([[1400.0, 0.0, 640.0], [0.0, 1400.0, 360.0], [0.0, 0.0, 1.0]])
    truth = np.r_[0.12, -0.08, 0.05, 0.30, 0.05, 6.0]
    body = (rng.normal(scale=0.35, size=(300, 3)) * np.array([1.0, 1.6, 0.6])
            + np.array([0.1, 1.0, 0.0]))
    roots = np.tile([0.1, 1.0, 0.0], (len(body), 1))
    fixed = ps.fit_pose(body, ps.project(body, K, truth[:3], truth[3:]), K,
                        np.r_[0.0, 0.0, 0.0, 0.0, 0.0, 6.0])
    shrunk = ps.project(ps.scaled(body, roots, 0.9), K, truth[:3], truth[3:])

    def measure(scale):
        return ps.score(ps.scaled(body, roots, scale), shrunk, K, fixed)[0]

    best, _, _ = ps.solve_scale(measure, 0.75, 1.15)
    at_one, at_best = measure(1.0), measure(best)
    ok = abs(best - 0.9) < 0.01 and at_one > at_best + 1.0
    record("perspective scale", "PASS" if ok else "FAIL",
           "0.9x body solved at %.3f (%.1f px at 1.0, %.1f px at best)"
           % (best, at_one, at_best))


def check_scale_far_start():
    """`fit_pose_robust` does not return a beyond-cap camera when the primary start is far.

    The old 316 km failure was a start that never left the orthographic basin. The robust
    wrapper is supposed to prefer the aimed scan once the primary has crossed the cap; this
    fixture forces the primary start to 1e6 m and pins that the returned depth is still a
    body-scale fit, not the far start echoed back.
    """
    import perspective_scale as ps

    rng = np.random.default_rng(11)
    K = np.array([[1400.0, 0.0, 640.0], [0.0, 1400.0, 360.0], [0.0, 0.0, 1.0]])
    truth = np.r_[0.12, -0.08, 0.05, 0.30, 0.05, 6.0]
    body = (rng.normal(scale=0.35, size=(300, 3)) * np.array([1.0, 1.6, 0.6])
            + np.array([0.1, 1.0, 0.0]))
    uv = ps.project(body, K, truth[:3], truth[3:])
    span = ps.body_span_m(body)
    original = ps.start_pose
    ps.start_pose = lambda points, landmarks, intrinsics: np.r_[np.pi / 2.0, 0.0, 0.0,
                                                                 0.0, 0.0, 1e6]
    try:
        params = ps.fit_pose_robust(body, uv, K)
    finally:
        ps.start_pose = original
    depth = float(np.median((body @ ps.rodrigues(params[:3]).T + params[3:])[:, 2]))
    ok = 0.0 < depth <= ps.MAX_START_SPAN * span
    record("scale far start", "PASS" if ok else "FAIL",
           "primary start 1e6 m -> fitted depth %.2f m (cap %.1f m)"
           % (depth, ps.MAX_START_SPAN * span))


def check_refine_decision():
    """reprojection_refine: a gain inside the landmark noise is not worth a take."""
    import reprojection_refine as rr

    rng = np.random.default_rng(3)
    frames, joints = np.repeat(np.arange(20), 4), np.tile(np.arange(4), 20)
    truth = rng.normal(size=(20, 6, 3))
    camera = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]])
    uv = truth[frames, joints][:, :2] + rng.normal(scale=1.0, size=(len(frames), 2))
    offset = truth.copy()
    offset[frames, joints, 0] += 6.0        # the body sits 6 px to the right of the truth

    unchanged = rr.improvement(offset, offset, frames, joints, uv, camera, 200)
    clear = rr.improvement(offset, truth, frames, joints, uv, camera, 200)
    # A correction that worsens the median on 12 of 20 frames and improves the other
    # eight: the take-wide residual gets worse, but the frame bootstrap still spans
    # zero, so the interval must take the noise decline.
    worse_before = np.zeros_like(truth)
    worse_before[:, :, 0] = 1.0
    worse_after = np.zeros_like(truth)
    worse_after[np.arange(20) < 12, :, 0] = 1.1
    worse = rr.improvement(worse_before, worse_after, frames, joints,
                           np.zeros((len(frames), 2)), camera, 200)
    worse_reason = rr.decision_reason(worse, 0.0)
    clear_reason = rr.decision_reason(clear, 0.0)
    # The 6 px offset is 2-D, so the median residual it removes is ~4.7 px, not 6.
    ok = (abs(unchanged["gain_px"]) < 1e-9 and not unchanged["worth_applying"]
          and clear["gain_px"] > 4.0 and clear["worth_applying"]
          and clear["ci95_px"][0] > 1.0 and "clears noise" in clear_reason
          and worse["gain_px"] < 0.0 and not worse["worth_applying"]
          and worse["ci95_px"][0] < 0.0 < worse["ci95_px"][1]
          and "inside landmark noise" in worse_reason
          and "includes zero" in worse_reason)
    record("refine decision", "PASS" if ok else "FAIL",
           "no-change gain %.2f (%s), 6 px offset gain %.1f CI [%.1f, %.1f] (%s), "
           "worse gain %.2f CI [%.2f, %.2f] (%s)"
           % (unchanged["gain_px"],
              "skip" if not unchanged["worth_applying"] else "apply",
              clear["gain_px"], clear["ci95_px"][0], clear["ci95_px"][1],
              "apply" if clear["worth_applying"] else "skip",
              worse["gain_px"], worse["ci95_px"][0], worse["ci95_px"][1],
              "skip, noise sentence" if not worse["worth_applying"] else "apply"))



def check_refine_stale_output():
    """reprojection_refine: a declined pass leaves no take at --out for the next stage."""
    import tempfile
    import reprojection_refine as rr

    with tempfile.TemporaryDirectory() as tmp:
        out, neighbour = Path(tmp) / "solved.bvh", Path(tmp) / "keep.bvh"
        neighbour.write_text("another take")
        empty = rr.clear_stale_output(out)              # nothing there: nothing to report
        out.write_text("stale take from an earlier run")
        removed = rr.clear_stale_output(out)
        ok = (empty is None and not out.exists() and neighbour.exists()
              and removed is not None and not out.exists()
              and removed["bytes"] == len("stale take from an earlier run")
              and len(removed["sha256"]) == 64 and removed["path"] == str(out)
              # a second call on the same path finds nothing, so it is safe to repeat
              and rr.clear_stale_output(out) is None)
        record("refine stale output", "PASS" if ok else "FAIL",
               "absent -> %s, present -> %s bytes (sha %s...), neighbour kept %s"
               % ("nothing" if empty is None else "reported",
                  removed["bytes"] if removed else -1,
                  removed["sha256"][:8] if removed else "-",
                  "yes" if neighbour.exists() else "no"))


def check_travel_speed():
    """G5 has two speed bounds: a 5-frame mean and a single-interval peak."""
    import acceptance_gate as gate

    def track(step, frames):
        return [[0.0, 1.0, 0.0]] + [[step * i, 1.0, 0.0] for i in range(1, frames)]

    walk_30 = gate.judge_track(track(0.12, 40), 30.0)       # 3.6 m/s
    walk_50 = gate.judge_track(track(0.072, 66), 50.0)      # the same 3.6 m/s, more frames
    run_30 = gate.judge_track(track(0.30, 40), 30.0)        # 9.0 m/s: sustained only
    run_50 = gate.judge_track(track(0.18, 66), 50.0)        # the same 9.0 m/s
    doubled = gate.judge_track(track(0.12, 79), 30.0)       # same 3.6 m/s, twice as long
    pop = gate.judge_track(track(0.424, 40), 30.0)          # D32: both bounds
    # one 0.36 m step in an otherwise 0.01 m/frame take: 10.8 m/s peak, 2.4 m/s mean
    spike = [[0.0, 1.0, 0.0]]
    for i in range(1, 40):
        spike.append([0.01 * i + (0.35 if i >= 6 else 0.0), 1.0, 0.0])
    one_bad, one_stats, _ = gate.judge_track(spike, 30.0)
    named = (len(one_bad) == 1 and "single-interval" in one_bad[0]
             and "5-frame" not in one_bad[0]
             and one_stats["frames_over_bound_at"] == ["f6->f7"]
             and one_stats["travel_max_at"] == "f6->f7"
             and abs(one_stats["travel_5frame_max_m_per_s"] - 2.4) < 0.05)
    many_bad, many_stats, _ = gate.judge_track(track(0.40, 40), 30.0)
    labels = many_stats["frames_over_bound_at"]
    capped = (len(labels) == 39 and labels[0] == "f1->f2" and labels[-1] == "f39->f40"
              and "39 of 39 intervals over the bound" in many_bad[1]
              and "(27 more)" in many_bad[1])
    sustained_30 = (len(run_30[0]) == 1 and "5-frame" in run_30[0][0]
                    and "single-interval" not in run_30[0][0]
                    and abs(run_30[1]["travel_5frame_max_m_per_s"] - 9.0) < 0.05)
    sustained_50 = (len(run_50[0]) == 1 and "5-frame" in run_50[0][0]
                    and "single-interval" not in run_50[0][0]
                    and abs(run_50[1]["travel_5frame_max_m_per_s"] - 9.0) < 0.05)
    both = (len(pop[0]) == 2 and "5-frame" in pop[0][0]
            and "single-interval" in pop[0][1])
    chain = [gate.track_cadence(50.0, 30.0, 163, 5.43),    # the file's own cadence wins
             gate.track_cadence(None, 30.0, 163, 5.43),    # then the manifest's
             gate.track_cadence(None, None, 163, 5.43),    # then frames over clip duration
             gate.track_cadence(None, None, 163, None)]    # nothing to go on
    refused = []
    for nothing in (None, 0.0):
        try:
            gate.judge_track(track(0.12, 40), nothing)
        except ValueError:
            refused.append(nothing)
    ok = (not walk_30[0] and not walk_50[0] and not doubled[0]
          and abs(walk_30[1]["travel_5frame_max_m_per_s"] - 3.6) < 0.05
          and abs(walk_50[1]["travel_5frame_max_m_per_s"] - 3.6) < 0.05
          and walk_30[1]["fps"] == 30.0 and walk_50[1]["fps"] == 50.0
          and sustained_30 and sustained_50 and both and named and capped
          and chain[0] == (50.0, "bvh header") and chain[1] == (30.0, "manifest")
          and chain[2][1] == "frames / clip duration" and abs(chain[2][0] - 30.02) < 0.02
          and chain[3] == (None, None) and len(refused) == 2)
    record("travel speed basis", "PASS" if ok else "FAIL",
           "3.6 m/s passes at 30/50 fps (%.1f/%.1f); 9 m/s fails only the 5-frame bound "
           "at both (%.1f/%.1f); a single 10.8 m/s step fails only the peak; D32's 12.7 "
           "m/s fails both; twice the frames changes nothing (%s); cadence from %s, no "
           "cadence refuses rather than assuming 30 (%s); failing take labels %s"
           % (walk_30[1]["travel_5frame_max_m_per_s"],
              walk_50[1]["travel_5frame_max_m_per_s"],
              run_30[1]["travel_5frame_max_m_per_s"],
              run_50[1]["travel_5frame_max_m_per_s"],
              "pass" if not doubled[0] else "fail",
              "/".join(src for _, src in chain[:3]),
              "refused" if len(refused) == 2 else "guessed",
              "named" if named and capped else "unnamed"))


def check_cadence_declarations():
    """G4/G10 must use a declared cadence, not the old 30 fps fallback.

    A 50 fps BVH wins over a manifest that says 30; a manifest, or frames over a declared
    duration, is the fallback. A missing cadence blocks G4/G10 after the same named source
    chain G5 uses. The Blender calls are stubbed only to record the fps argument.
    """
    import acceptance_gate as gate

    with tempfile.TemporaryDirectory() as holder:
        export = Path(holder)
        bvh = export / "take.bvh"
        bvh.write_text(
            "HIERARCHY\nROOT Hips\n{\n OFFSET 0 0 0\n"
            " CHANNELS 6 Xposition Yposition Zposition Zrotation Yrotation Xrotation\n"
            " JOINT LeftFoot\n {\n  OFFSET 0 -1 0\n  CHANNELS 3 Zrotation Yrotation Xrotation\n"
            "  End Site\n  {\n   OFFSET 0 0 -0.1\n  }\n }\n}\n"
            "MOTION\nFrames: 50\nFrame Time: 0.02\n" + "0 1 0 0 0 0 0 0 0\n" * 50,
            encoding="utf-8")
        (export / "take.fbx").write_bytes(b"stub")

        bvh_source = gate.export_cadence(export, 30.0, 50, 1.0)
        bvh.unlink()
        manifest_source = gate.export_cadence(export, 30.0)
        duration_source = gate.export_cadence(export, None, 100, 2.0)
        no_source = gate.export_cadence(export)
        pose_fps = gate.pose_cadence({"fps": 50})
        pose_duration = gate.pose_cadence({"frame_count": 100, "duration": 2.0})
        pose_elapsed = gate.pose_cadence({"frame_count": 100, "elapsed_s": 2.0})

        missing_g4 = gate.check_joints(export, None, None)
        pose_path = export / "pose.json"
        pose_path.write_text(json.dumps({"frames": [{"people": []}]}))
        missing_pose = gate.check_body_accuracy(export, 50.0, pose_path)
        pose_path.write_text(json.dumps({"fps": 50.0, "frames": [{"people": []}]}))
        missing_rig = gate.check_body_accuracy(export, None, pose_path)

        seen = []
        real = gate.blender_json

        def capture(_script, argv, timeout=1800):
            seen.append([float(value) for value in argv[1:2]])
            return None, "stub"

        gate.blender_json = capture
        try:
            gate.check_joints(export, None, 50.0)
            gate.check_body_accuracy(export, 50.0, pose_path)
        finally:
            gate.blender_json = real

    expect = (bvh_source == (50.0, "bvh header")
              and manifest_source == (30.0, "manifest")
              and duration_source == (50.0, "frames / clip duration")
              and no_source == (None, None)
              and pose_fps == (50.0, "pose sidecar fps")
              and pose_duration == (50.0, "pose frames / duration")
              and pose_elapsed == (None, None)
              and missing_g4.status == "BLOCKED" and "no cadence" in missing_g4.detail
              and missing_pose.status == "BLOCKED" and "no fps" in missing_pose.detail
              and missing_rig.status == "BLOCKED" and "no cadence" in missing_rig.detail
              and len(seen) == 2 and all(values == [50.0] for values in seen))
    record("cadence declarations", "PASS" if expect else "FAIL",
           "BVH %s, manifest %s, duration %s, none %s; pose %s/%s/refused %s; "
           "G4/G10 missing %s/%s/%s; Blender args %s"
           % (bvh_source, manifest_source, duration_source, no_source,
              pose_fps[0], pose_duration[0], pose_elapsed[0],
              missing_g4.status, missing_pose.status, missing_rig.status, seen))


def check_knee_curve_row():
    """G10's knee row compares 3D with 3D and takes its bar from the footage itself."""
    import acceptance_gate as gate

    export = [170.0, 150.0, 120.0, 90.0, 60.0, 40.0]
    world = [165.0, 145.0, 118.0, 95.0, 62.0, 45.0]
    image = [150.0, 130.0, 150.0, 80.0, 70.0, 30.0]
    score, floor, frames = gate.knee_curve_scores(export, world, image)
    perfect, _, _ = gate.knee_curve_scores(world, world, image)
    short = gate.knee_curve_scores([1.0, 2.0], [1.0, 2.0], [1.0, 2.0])
    no_world = gate.knee_curve_scores(export, [float("nan")] * 6, image)
    no_world_reason = gate.knee_curve_unavailable(no_world[0], no_world[2], 0, 6)
    short_reason = gate.knee_curve_unavailable(short[0], short[2], 6, 6)
    bars = (gate.knee_bar(None), gate.knee_bar(5.0), gate.knee_bar(20.0))
    ok = (frames == 6 and abs(score - 4.24) < 0.01 and abs(floor - 18.2) < 0.05
          and perfect == 0.0 and short == (None, None, 2)
          and no_world == (None, None, 0)
          and "3D" in no_world_reason and "0 usable" in no_world_reason
          and "share" in short_reason
          and bars == (15.0, 15.0, 30.0))
    record("G10 knee row", "PASS" if ok else "FAIL",
           "3D against 3D scores %.1f deg on a 5 deg pose error and %.1f on an exact match; "
           "the bar is the footage's own 2D/3D gap: %.1f deg -> %.1f, 5 -> %.1f, none -> %.1f; "
           "no world: %s"
           % (score, perfect, floor, bars[2], bars[1], bars[0], no_world_reason))


def check_g11_frame_size():
    """G11 without K: the frame size comes from the boxes, and the verdict follows it.

    `--frame-width` used to be a branch of its own. Merged into the no-K path it has to
    agree with a K camera and with the size the boxes imply, and that size decides both
    rules G11 runs: a box on the frame border (D12) and a step over half the frame.
    """
    import acceptance_gate as gate

    def frame(root, name, boxes, **extra):
        path = Path(root) / name
        np.savez(path, boxes=np.asarray(boxes, dtype=float),
                 observed=np.ones(len(boxes), bool), **extra)
        return path

    def border_run():
        boxes = np.tile([700.0, 100.0, 1000.0, 500.0], (30, 1))
        boxes[20:24] = [700.0, 100.0, 1919.0, 140.0]   # on the 1920 border, 40 px against 400
        return boxes

    def clean():
        boxes = np.tile([600.0, 100.0, 900.0, 500.0], (30, 1))
        boxes[8:12] = [1000.0, 300.0, 1279.0, 420.0]   # 120 px, a border only in a 1280 frame
        boxes[20:] += [700.0, 0.0, 700.0, 0.0]         # a real 700 px move
        return boxes

    # A 1920x1080 take: the boxes reach x=1919, so the frame cannot be the 1280 floor.
    K = np.array([[1400.0, 0.0, 960.0], [0.0, 1400.0, 540.0], [0.0, 0.0, 1.0]])
    with tempfile.TemporaryDirectory() as root:
        boxes = border_run()
        bare = gate.check_track_identity(frame(root, "bare.npz", boxes))
        with_k = gate.check_track_identity(frame(root, "k.npz", boxes, K=K))
        flagged = gate.check_track_identity(frame(root, "flagged.npz", boxes), frame_width=1920)
        wide = gate.check_track_identity(frame(root, "wide.npz", clean()))
        narrow = gate.check_track_identity(frame(root, "narrow.npz", clean()), frame_width=1280)

    def size(check):
        return (check.evidence.get("frame_width_px"), check.evidence.get("frame_height_px"))

    sizes = [size(chk) for chk in (bare, with_k, flagged)]
    # K is the ground truth (2·cx by 2·cy); the derived size and the flag must land on it,
    # and all three must reach the same verdict on the same run.
    sized_like_k = all(abs(w - 2 * K[0, 2]) < 0.1 and abs(h - 2 * K[1, 2]) < 0.1
                       for w, h in sizes)
    agree = all(chk.status == gate.FAIL
                and chk.evidence.get("short_border_runs") == [[20, 23]]
                for chk in (bare, with_k, flagged))
    # The take whose 1279 box is inside the frame passes only if the derived width exceeded
    # twice the 700 px move (a 1280 frame would pin that box and flag the step), so the
    # verdict is the assertion; the size is printed for the reader, not compared.
    clean_passes = (wide.status == gate.PASS and wide.evidence.get("jumps_over_half_frame") == 0
                    and not wide.evidence.get("short_border_runs"))
    # ... and the flag still overrides the derivation when it names a narrower frame.
    flag_bites = (narrow.status == gate.FAIL
                  and narrow.evidence.get("short_border_runs") == [[8, 11]]
                  and narrow.evidence.get("jumps_over_half_frame") == 1)
    ok = sized_like_k and agree and clean_passes and flag_bites
    record("g11 frame size", "PASS" if ok else "FAIL",
           "no K/K/flag agree on %s -> %s; boxes-only frame %s passes (runs %s, jumps %s); "
           "at 1280 the same take fails on run %s and %s jump"
           % (sizes[0], "/".join(chk.status for chk in (bare, with_k, flagged)), size(wide),
              wide.evidence.get("short_border_runs"), wide.evidence.get("jumps_over_half_frame"),
              narrow.evidence.get("short_border_runs"),
              narrow.evidence.get("jumps_over_half_frame")))


def check_g13_origin():
    """G13/G9: every link the row can follow, and every link it must refuse to grade."""
    import os

    import acceptance_gate as gate

    with tempfile.TemporaryDirectory() as holder:
        holder = Path(holder)
        take_dir, export = holder / "take", holder / "delivery"
        take_dir.mkdir()
        export.mkdir()
        take = take_dir / "motion.bvh"
        take_bytes = b"HIERARCHY\nROOT Hips\n" + bytes(range(64))
        take.write_bytes(take_bytes)
        receipt = take_dir / "flow_export_receipt.json"

        def stamp():
            receipt.write_text(json.dumps({"outputs": {
                "motion.bvh": [take.stat().st_size, take.stat().st_mtime_ns]}}))

        stamp()
        digest = gate.sha256(take)
        delivered = export / "flowhmr_dropkick.bvh"
        shutil.copyfile(take, delivered)
        fbx_bytes = b"Kaydara FBX Binary  \x00" + bytes(range(32))
        fbx = export / "flowhmr_dropkick.fbx"
        fbx.write_bytes(fbx_bytes)
        sidecar = export / "flowhmr_dropkick.fbx.origin.json"
        sidecar_record = {"source_bvh": "flowhmr_dropkick.bvh",
                          "source_sha256": digest, "fbx_sha256": gate.sha256(fbx)}
        sidecar.write_text(json.dumps(sidecar_record))
        manifest = {"origin": {"flowhmr_dropkick.bvh": {
            "take": str(take), "sha256": digest, "receipt": str(receipt)}}}

        def with_bvh(**overrides):
            entry = dict(manifest["origin"]["flowhmr_dropkick.bvh"], **overrides)
            return {"origin": {"flowhmr_dropkick.bvh": entry}}

        consistent = gate.check_delivery_origin(export, manifest)
        # The drift that happened: same filename, different take.
        delivered.write_bytes(take_bytes + b"\n")
        stale = gate.check_delivery_origin(export, manifest)
        shutil.copyfile(take, delivered)
        # The take itself moved on under a manifest nobody updated.
        take.write_bytes(take_bytes + b"\n")
        moved = gate.check_delivery_origin(export, manifest)
        take.write_bytes(take_bytes)
        stamp()                      # the receipt follows the restored take
        # An FBX whose conversion record no longer describes its bytes.
        fbx.write_bytes(fbx_bytes + b"\x00")
        stale_fbx = gate.check_delivery_origin(export, manifest)
        fbx.write_bytes(fbx_bytes)
        # A folder with no origin records at all must not read as a pass.
        blind = gate.check_delivery_origin(export, {})
        # Sidecars: wrong source hash, unparseable, and naming a BVH nobody can resolve.
        sidecar.write_text(json.dumps(dict(sidecar_record, source_sha256="0" * 64)))
        orphan = gate.check_delivery_origin(export, manifest)
        sidecar.write_text("{not json")
        bad_sidecar = gate.check_delivery_origin(export, manifest)
        sidecar.write_text(json.dumps(dict(sidecar_record, source_bvh="missing/other.bvh")))
        lost_source = gate.check_delivery_origin(export, manifest)
        sidecar.unlink()
        no_sidecar = gate.check_delivery_origin(export, manifest)
        sidecar.write_text(json.dumps(sidecar_record))

        # A receipt is an external record: a shape the row cannot read blocks the file
        # whose bytes match its take, while a real disagreement still fails it.
        shapes = {
            "odd_stat": {"motion.bvh": [take.stat().st_size, take.stat().st_mtime_ns, "x"]},
            "dict_stat": {"motion.bvh": {"size": take.stat().st_size, "mtime": 1}},
            "list_outputs": ["motion.bvh"],
        }
        blocked_receipts = []
        for name, outputs in shapes.items():
            receipt.write_text(json.dumps({"outputs": outputs}))
            blocked_receipts.append(gate.check_delivery_origin(export, manifest))
        receipt.write_text(json.dumps({"outputs": {"someone_else.bvh": [1, 2]}}))
        not_listed = gate.check_delivery_origin(export, manifest)
        stamp()
        # A receipt that resolves to a directory cannot be read; one that resolves
        # nowhere cannot even be found. Both are unrunnable, not disagreements.
        (take_dir / "receipt_dir.json").mkdir()
        dir_receipt = gate.check_delivery_origin(
            export, with_bvh(receipt=str(take_dir / "receipt_dir.json")))
        nowhere = gate.check_delivery_origin(export, with_bvh(receipt="no/such/receipt.json"))
        gone = gate.check_delivery_origin(export, with_bvh(take="no/such/take/motion.bvh"))
        # Resolution must not depend on where the gate was launched from.
        here = os.getcwd()
        try:
            os.chdir("/")
            other_cwd = gate.check_delivery_origin(export, with_bvh(take="../take/motion.bvh"))
        finally:
            os.chdir(here)

        # One disagreement is a FAIL even when another file is only unproven...
        delivered.write_bytes(take_bytes + b"\n")
        sidecar.unlink()
        mixed = gate.check_delivery_origin(export, manifest)
        shutil.copyfile(take, delivered)
        sidecar.write_text(json.dumps(sidecar_record))
        # ...and a folder with nothing to certify proves nothing.
        (holder / "empty").mkdir()
        empty = gate.check_delivery_origin(holder / "empty", manifest)

        # G9: the manifest's own file hashes, against the bytes in the folder.
        provenance = {"source_video": "clip.webm", "sha256": digest,
                      "clip": {"fps": 30, "frames": 1}, "tools": {"tool": "exmr"},
                      "skeleton": {"bones": 52},
                      "files": {"flowhmr_dropkick.bvh": {
                          "bytes": delivered.stat().st_size,
                          "sha256": gate.sha256(delivered)}}}
        g9_ok = gate.check_manifest(export, provenance, export / "manifest.json")
        tampered = json.loads(json.dumps(provenance))
        tampered["files"]["flowhmr_dropkick.bvh"]["sha256"] = "f" * 64
        g9_stale = gate.check_manifest(export, tampered, export / "manifest.json")
        wrong_size = json.loads(json.dumps(provenance))
        wrong_size["files"]["flowhmr_dropkick.bvh"]["bytes"] = 3
        g9_size = gate.check_manifest(export, wrong_size, export / "manifest.json")
        undeclared = {k: v for k, v in provenance.items() if k != "files"}
        g9_none = gate.check_manifest(export, undeclared, export / "manifest.json")

        rows = consistent.evidence["files"]
        bookkept = (len(rows) == 2 and all(row["verdict"] in ("PASS", "FAIL", "BLOCKED")
                                           for row in rows))

    expected = {
        "consistent": (consistent, "PASS"), "stale copy": (stale, "FAIL"),
        "take moved": (moved, "FAIL"), "stale FBX": (stale_fbx, "FAIL"),
        "no origin": (blind, "BLOCKED"), "wrong source": (orphan, "FAIL"),
        "unparseable sidecar": (bad_sidecar, "FAIL"),
        "unresolvable source": (lost_source, "BLOCKED"),
        "no sidecar": (no_sidecar, "BLOCKED"),
        "3-number stat": (blocked_receipts[0], "BLOCKED"),
        "dict stat": (blocked_receipts[1], "BLOCKED"),
        "list outputs": (blocked_receipts[2], "BLOCKED"),
        "take not listed": (not_listed, "FAIL"),
        "receipt is a dir": (dir_receipt, "BLOCKED"),
        "receipt nowhere": (nowhere, "BLOCKED"),
        "take gone": (gone, "BLOCKED"),
        "other cwd": (other_cwd, "PASS"),
        "FAIL beats BLOCKED": (mixed, "FAIL"),
        "nothing to certify": (empty, "BLOCKED"),
        "G9 hashes": (g9_ok, "PASS"), "G9 tampered": (g9_stale, "FAIL"),
        "G9 wrong size": (g9_size, "FAIL"), "G9 no files": (g9_none, "BLOCKED"),
    }
    wrong = ["%s %s!=%s" % (name, chk.status, want)
             for name, (chk, want) in expected.items() if chk.status != want]
    ok = not wrong and bookkept
    record("g13 delivery origin", "PASS" if ok else "FAIL",
           ("%d links as expected; %s" % (len(expected), ", ".join(wrong))) if wrong else
           ("%d links as expected (PASS/FAIL/BLOCKED), one verdict per file: %s"
            % (len(expected), ", ".join(sorted({chk.status for chk, _ in expected.values()})))))


def check_floor_clearance_row():
    """G14: a foot through the floor and a foot that never reaches it are both caught.

    The numbers come from forward kinematics over the BVH's own hierarchy, so the fixture
    writes one-joint skeletons whose root height puts the foot at a known height: on the
    floor, 5 cm under it, and 15 cm above it (the D13-style float), one skeleton with no
    joint the row recognises, and one written in centimetres (the ExMR stage unit), which
    must read as metres rather than as an 8 m float.
    """
    import acceptance_gate as gate

    def write(path, root_y, foot_name, scale=1):
        row = ("0 %.3f 0 0 0 0 0 0 0\n" % root_y)      # root 6 channels, foot 3
        path.write_text(
            "HIERARCHY\nROOT Hips\n{\n OFFSET 0 0 0\n"
            " CHANNELS 6 Xposition Yposition Zposition Zrotation Yrotation Xrotation\n"
            " JOINT %s\n {\n  OFFSET 0 -%d 0\n  CHANNELS 3 Zrotation Yrotation Xrotation\n"
            "  End Site\n  {\n   OFFSET 0 0 -0.1\n  }\n }\n}\n"
            "MOTION\nFrames: 3\nFrame Time: 0.0333333\n%s" % (foot_name, scale, row * 3),
            encoding="utf-8")

    with tempfile.TemporaryDirectory() as root:
        rooms = {}
        for name, root_y, joint, scale in (("grounded", 1.0, "LeftFoot", 1),
                                           ("sunk", 0.95, "LeftFoot", 1),
                                           ("floating", 1.15, "LeftFoot", 1),
                                           ("nofeet", 1.0, "Spine", 1),
                                           # An ExMR stage take is written in centimetres:
                                           # the row must read it as metres, not fail a 8 m float.
                                           ("centimetres", 108.0, "LeftFoot", 100)):
            rooms[name] = Path(root) / name
            rooms[name].mkdir()
            write(rooms[name] / "motion.bvh", root_y, joint, scale)

        grounded = gate.check_floor_clearance(rooms["grounded"])
        sunk = gate.check_floor_clearance(rooms["sunk"])
        floating = gate.check_floor_clearance(rooms["floating"])
        nofeet = gate.check_floor_clearance(rooms["nofeet"])
        centimetres = gate.check_floor_clearance(rooms["centimetres"])

    ok = (grounded.status == gate.PASS and sunk.status == gate.FAIL
          and centimetres.status == gate.PASS
          and centimetres.evidence["files"]["motion.bvh"]["units"] == "cm"
          and floating.status == gate.FAIL and nofeet.status == gate.BLOCKED
          and "through the floor" in sunk.detail
          and "never reaches the floor" in floating.detail
          and abs(grounded.evidence["files"]["motion.bvh"]["clearance_min_m"]) < 1e-6)
    record("g14 floor clearance", "PASS" if ok else "FAIL",
           "grounded %s (foot %+.3f m), sunk %s, floating %s, no foot joint %s, cm take %s"
           % (grounded.status,
              grounded.evidence.get("files", {}).get("motion.bvh", {}).get("clearance_min_m", 9),
              sunk.status, floating.status, nofeet.status, centimetres.status))


def check_refine_vertical_clamp():
    """The vertical bound is the take's floor, and it is not the image-plane budget.

    `solve_shift` clamps in two parts: the frame's whole step against `max_shift`, then its
    vertical component alone against the take's own clearance (`lift_up`) and the room each
    frame has above that height (`lift_down`). The synthetic solve below asks for **0.30 m**
    of vertical movement - fifteen times the 0.02 m the take allows - while the image-plane
    part stays at 0.05 m and the frame length (0.304 m) stays inside `max_shift` (0.5 m), so
    the length clamp cannot be what answers. Pinned: the vertical comes out on the bound in
    both directions and the horizontal does not move at all, while the same call with the
    bound lifted returns the 0.30 m - so deleting the vertical clamp fails this check rather
    than quietly passing it.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import reprojection_refine as refine

    points = np.zeros((2, 1, 3))                       # one joint, two frames
    frames = np.array([0, 0, 0, 1, 1, 1])              # 3 observations per frame: the
    joints = np.zeros(6, dtype=int)                    # solver needs >=3 to treat it as known
    uv = np.array([[0.05, 0.30], [0.05, 0.30], [0.05, 0.30],
                   [-0.05, -0.30], [-0.05, -0.30], [-0.05, -0.30]])
    camera = np.array([[1.0, 0.0, 0.0, 0.0],           # x and y both visible, so the solve
                       [0.0, 1.0, 0.0, 0.0]])          # can put 0.30 m into the floor axis
    vertical = np.array([0.0, 1.0, 0.0])               # the take's up axis
    lift_up, down_room = 0.02, np.array([0.0, 0.015])  # contact frame / 1.5 cm of room

    bounded, clamped, lifted = refine.solve_shift(points, frames, joints, uv, camera, 0.0,
                                                  0.5, vertical, lift_up, down_room)
    free, _, _ = refine.solve_shift(points, frames, joints, uv, camera, 0.0,
                                    0.5, vertical, 10.0, np.array([10.0, 10.0]))
    lift, unbounded = bounded @ vertical, free @ vertical
    ok = (lifted == 2 and clamped == 0 and bounded.shape == (2, 3)
          and abs(lift[0] - lift_up) < 1e-9          # rose to its own clearance, no further
          and abs(lift[1] + down_room[1]) < 1e-9     # descended only as far as its room
          and abs(bounded[0, 0] - 0.05) < 1e-9 and abs(bounded[1, 0] + 0.05) < 1e-9
          and abs(free[0, 0] - bounded[0, 0]) < 1e-9   # the image-plane step is untouched
          and abs(free[1, 0] - bounded[1, 0]) < 1e-9
          and abs(unbounded[0] - 0.30) < 1e-9        # without the bound this is the answer,
          and abs(unbounded[1] + 0.30) < 1e-9)       # so the check above is the bound's work
    record("refine vertical clamp", "PASS" if ok else "FAIL",
           "vertical %+.3f/%+.3f m bounded (bound %.3f up, %.3f down), horizontal "
           "%+.3f/%+.3f m kept, %d length-clamped (0.304 m of 0.5 m), %d vertical "
           "clamped; unbounded solve %+.3f/%+.3f m"
           % (lift[0], lift[1], lift_up, down_room[1], bounded[0, 0], bounded[1, 0],
              clamped, lifted, unbounded[0], unbounded[1]))


def check_refine_sink_clamp():
    """A step that would sink a foot is cut to that frame's room; the image plane keeps its
    own 20 cm budget.

    Same solver, the *shipped* bounds: `MAX_SHIFT_M` on the frame's whole step, and the take's
    own numbers on its vertical part. The rig's up axis is tilted against the camera's
    (0.8 image-up, 0.6 into the scene), as it is on a real take, so the vertical clamp is not a
    no-op in the image plane and cannot be mistaken for the length clamp. Frame 0 would drop
    its foot 8 cm through the floor and has 4 mm of room; frame 1 would rise 8 cm against a
    2 cm clearance. Both land on their bounds; the frame length (0.18 m) stays inside the 20 cm
    budget so the length clamp never fires; and x - the image-plane direction the vertical
    clamp does not act along - keeps exactly the step the solver asked for.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import reprojection_refine as refine

    points = np.zeros((2, 1, 3))
    frames = np.array([0, 0, 0, 1, 1, 1])          # 3 observations per frame, the minimum
    joints = np.zeros(6, dtype=int)                # the solver treats as a known frame
    uv = np.array([[0.15, -0.10]] * 3 + [[-0.15, 0.10]] * 3)
    camera = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]])
    vertical = np.array([0.0, 0.8, 0.6])           # image-up and depth, not pure image-up
    up, down_room = 0.02, np.array([0.004, 0.02])

    bounded, clipped, lifted = refine.solve_shift(points, frames, joints, uv, camera, 0.0,
                                                  refine.MAX_SHIFT_M, vertical, up, down_room)
    free, _, _ = refine.solve_shift(points, frames, joints, uv, camera, 0.0,
                                    refine.MAX_SHIFT_M, vertical, 10.0, np.array([10.0, 10.0]))
    lift, raw = bounded @ vertical, free @ vertical
    ok = (clipped == 0 and lifted == 2
          and abs(lift[0] + down_room[0]) < 1e-9      # sank only its own 4 mm of room
          and abs(lift[1] - up) < 1e-9                # rose only to the take's clearance
          and abs(raw[0] + 0.08) < 1e-9               # unbounded: 8 cm through the floor,
          and abs(raw[1] - 0.08) < 1e-9               # and 8 cm up
          and abs(bounded[0, 0] - 0.15) < 1e-9        # x keeps the solved step, inside the
          and abs(bounded[1, 0] + 0.15) < 1e-9        # 20 cm budget, either way
          and abs(bounded[0, 0] - free[0, 0]) < 1e-9  # identical with the bound lifted
          and abs(bounded[1, 0] - free[1, 0]) < 1e-9)
    record("refine sink clamp", "PASS" if ok else "FAIL",
           "lift %+.4f/%+.4f m bounded (room %.3f, clearance %.3f), unbounded %+.3f/%+.3f m, "
           "x %+.3f/%+.3f m kept, %d length-clamped"
           % (lift[0], lift[1], down_room[0], up, raw[0], raw[1],
              bounded[0, 0], bounded[1, 0], clipped))


def check_floor_anchor():
    """The anchor puts planted feet on Y=0 and leaves the flight alone.

    The take is synthetic on purpose: two planted stretches with a 0.6 m hop between them.
    A literal every-frame anchor would subtract the hop as well (that is what
    `--mode all` does, and on clip001 it produced a 1.342 m root step between two frames),
    so the fixture pins the contact-aware behaviour - planted frames land on exactly 0, the
    airborne frames keep their arc, and no frame jumps.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import floor_anchor

    toe = np.array([0.020, 0.018, 0.30, 0.60, 0.30, 0.019, 0.017])
    offsets, planted = floor_anchor.anchor_offsets(toe, "contact")
    after = toe + offsets
    literal, all_planted = floor_anchor.anchor_offsets(toe, "all")
    ok = (planted.tolist() == [True, True, False, False, False, True, True]
          and np.abs(after[planted] - floor_anchor.ANCHOR_EPS_M).max() < 1e-12  # on the floor
          and 0.28 < after[2] < 0.30                        # flight keeps its arc above them,
          and 0.58 < after[3] < 0.60                        # lowered only by the interpolated
          and 0.28 < after[4] < 0.30                        # anchor, not flattened
          and float(np.abs(np.diff(after)).max()) < 0.35     # the hop is not flattened
          and np.allclose(toe + literal, floor_anchor.ANCHOR_EPS_M)  # literal: flattens it
          and all_planted.all())
    record("floor anchor", "PASS" if ok else "FAIL",
           "planted %d/%d at %.4f m, flight peak %.3f m kept; literal mode flattens to 0"
           % (int(planted.sum()), len(toe), float(np.abs(after[planted]).max()),
              float(after.max())))


def check_scale_anchor():
    """`perspective_scale --anchor` rewrites the scaled BVH's root onto the floor.

    The fixture is a one-foot skeleton standing at Y=0; after the anchor its foot must read
    +1 mm (not 0, because G14 counts -1e-5 m as through the floor) and the report must say
    all three frames were planted. This pins the post-scale wiring, not just `anchor_offsets`.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import acceptance_gate as gate
    import perspective_scale

    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "scaled.bvh"
        row = "0 1.000 0 0 0 0 0 0 0\n"
        path.write_text(
            "HIERARCHY\nROOT Hips\n{\n OFFSET 0 0 0\n"
            " CHANNELS 6 Xposition Yposition Zposition Zrotation Yrotation Xrotation\n"
            " JOINT LeftFoot\n {\n  OFFSET 0 -1 0\n  CHANNELS 3 Zrotation Yrotation Xrotation\n"
            "  End Site\n  {\n   OFFSET 0 0 -0.1\n  }\n }\n}\n"
            "MOTION\nFrames: 3\nFrame Time: 0.0333333\n%s" % (row * 3),
            encoding="utf-8")
        before = gate.foot_heights(path)[1].min()
        result = perspective_scale.anchor_bvh(path, "contact")
        after = gate.foot_heights(path)[1].min()
    ok = (abs(float(before)) < 1e-9 and abs(float(after) - 0.001) < 1e-6
          and result["planted_frames"] == 3
          and abs(result["offset_m"]["max"] - 0.001) < 1e-6)
    record("scale anchor", "PASS" if ok else "FAIL",
           "foot %.4f -> %.4f m, %d/%d planted, offset max %.4f m"
           % (before, after, result["planted_frames"], result["frames"],
              result["offset_m"]["max"]))


def check_scale_verdict():
    """`perspective_scale` refuses two fits that are not estimates.

    A camera 316 km from a 1.9 m body and a best scale sitting on the search boundary are
    both shapes of the clamped-take divergence: at that distance the projection is
    orthographic, so the residual is flat in scale and every best is a boundary. The fixture
    pins the three numbers that decide whether a scaled BVH may be written.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import perspective_scale

    healthy = perspective_scale.scaling_verdict(5.8, 1.9, 0.9512, 0.85, 1.15)
    far = perspective_scale.scaling_verdict(316_000.0, 1.9, 0.85, 0.85, 1.15) or ""
    edge = perspective_scale.scaling_verdict(5.8, 1.9, 1.15, 0.85, 1.15) or ""
    ok = (healthy is None                       # the clamped flow163 fit: 5.8 m, 0.95, passes
          and "stuck" in far                   # 316 km is a start that stuck, not a framing
          and "316" in far                     # and it says by how much
          and "boundary" in edge               # monotone residual: no interior optimum
          and perspective_scale.scaling_verdict(5.8, 1.9, 0.8505, 0.85, 1.15) is not None)
    # The start itself is capped: a landmark cloud that never moves makes the apparent-size
    # depth 1.5e12 m, and that is the basin the solver could not leave.
    K = np.array([[1468.6, 0.0, 640.0], [0.0, 1468.6, 360.0], [0.0, 0.0, 1.0]])
    cloud = np.random.default_rng(0).normal(size=(40, 3)) * 0.5
    flat = np.tile([640.0, 360.0], (40, 1))
    params = perspective_scale.start_pose(cloud, flat, K)
    depth = float((cloud.mean(axis=0) @ perspective_scale.rodrigues(params[:3]).T
                   + params[3:])[2])
    span = perspective_scale.body_span_m(cloud)
    ok = ok and 0.0 < depth <= perspective_scale.MAX_START_SPAN * span
    record("scale verdict", "PASS" if ok else "FAIL",
           "healthy None | far: %s | edge: %s" % (far[:58] + "...", edge[:50] + "..."))


def check_flow_export_receipt():
    """flow_export stamps a receipt, and that receipt goes STALE when the crop changes.

    `run_post` bypasses the cached-stage receipt writer, so the exported take used to
    carry an identity that nothing recorded. `mocap.flow_backend.stamp_export_receipt`
    writes it. The fixture builds a take from the same inputs the identity reads, calls
    that function, and then asks `tools/provenance.py` to audit the result: fresh while
    `pose.json` is untouched, STALE on `crop` once it changes.
    """
    import os
    import subprocess

    runtime = next((path for path in (ROOT / "_rgbmocap/runtime/bin/python",
                                     ROOT / "_rgbmocap/runtime_exmr/bin/python")
                    if path.exists()), None)
    needed = [ROOT / "_rgbmocap/models/body_models/smplh/neutral/model.npz",
              ROOT / "_rgbmocap/third_party/FlowHMR"]
    absent = [str(path.relative_to(ROOT)) for path in needed if not path.exists()]
    missing = (["a torch runtime"] if runtime is None else []) + absent
    if missing:
        record("flow_export receipt", "BLOCKED",
               "the writer needs %s; missing %s" % ("the torch runtime, the SMPL-H model "
                                                     "and the FlowHMR tree", ", ".join(missing)))
        return
    sys.path.insert(0, str(ROOT / "tools"))
    import provenance

    # Run on the app's interpreter: `identity()` imports torch for the receipt's runtime
    # field, so this is the real writer, not a stub of it.
    fixture = r'''
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[2])
from mocap.flow_backend import file_stat, stamp_export_receipt
from mocap.silhouette import source_identity as crop_identity
from mocap.calibration import source_identity as focal_identity

take = Path(sys.argv[1])
(take / "project.json").write_text(json.dumps({"frames": 163, "fps": 30,
                                               "flow_options": {"camera_interval": 30}}))
for name in ("hmr4d_results.pt", "flow_tokens.pt", "flow_camera.npz", "tracking.npz",
             "pose.json", "motion.bvh", "export.json", "initial_motion.bvh",
             "initial_mesh.json", "initial_joints.npz"):
    (take / name).write_bytes(("fixture " + name).encode())

crop, focal = crop_identity(take), focal_identity(take)

def write(name, stage, inputs, outputs):
    (take / name).write_text(json.dumps({"identity": {"version": 1, "stage": stage,
                                                      "inputs": inputs},
                                         "outputs": outputs}))

write("flow_camera_receipt.json", "flow_camera", {"focal": focal},
      {"flow_camera.npz": file_stat(take / "flow_camera.npz")})
write("flow_features_receipt.json", "flow_features", {"crop": crop, "focal": focal},
      {"flow_tokens.pt": file_stat(take / "flow_tokens.pt")})
write("flowhmr_receipt.json", "flowhmr",
      {"flow_tokens.pt": file_stat(take / "flow_tokens.pt"),
       "flow_camera.npz": file_stat(take / "flow_camera.npz")},
      {"hmr4d_results.pt": file_stat(take / "hmr4d_results.pt")})
stamp_export_receipt(take)
status = {"stamped": (take / "flow_export_receipt.json").exists()}

# A take with no export is skipped, not stamped with an empty receipt.
(take / "flow_export_receipt.json").unlink()
(take / "motion.bvh").unlink()
stamp_export_receipt(take)
status["absent_skips"] = not (take / "flow_export_receipt.json").exists()

# An identity that cannot be built must not fail an export that already succeeded.
(take / "motion.bvh").write_bytes(b"fixture motion.bvh")
state = json.loads((take / "project.json").read_text())
(take / "project.json").write_text(json.dumps({key: value for key, value in state.items()
                                               if key != "frames"}))
stamp_export_receipt(take)
status["broken_identity_skips"] = not (take / "flow_export_receipt.json").exists()
(take / "project.json").write_text(json.dumps(state))
stamp_export_receipt(take)          # restore the receipt the parent audits
print(json.dumps(status))
'''
    with tempfile.TemporaryDirectory() as root:
        take = Path(root) / "take"
        take.mkdir()
        proc = subprocess.run([str(runtime), "-c", fixture, str(take), str(ROOT / "_rgbmocap")],
                              capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout).strip().splitlines()[-1:]
            record("flow_export receipt", "FAIL",
                   "the export writer exited %d: %s"
                   % (proc.returncode, tail[0] if tail else "no output"))
            return
        status = json.loads((proc.stdout or "{}").strip().splitlines()[-1])
        receipt_path = take / "flow_export_receipt.json"
        if not receipt_path.exists():
            record("flow_export receipt", "FAIL",
                   "the export writer returned 0 but wrote no flow_export_receipt.json "
                   "(take holds %d files)" % len(list(take.iterdir())))
            return
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        identity = receipt.get("identity") or {}
        outputs = receipt.get("outputs") or {}

        def audit():
            data = provenance.bundle(take)
            return provenance.audit(data["receipts"], provenance.current_identities(take),
                                    provenance.producers(data["receipts"]))

        fresh_rows = audit()
        fresh = next(row for row in fresh_rows if row["receipt"] == "flow_export_receipt.json")
        pose = take / "pose.json"
        stamp = pose.stat().st_mtime_ns
        pose.write_bytes(b'{"recut": true}')
        os.utime(pose, ns=(stamp + 10 ** 9, stamp + 10 ** 9))
        stale_rows = audit()
        stale = next(row for row in stale_rows if row["receipt"] == "flow_export_receipt.json")
        camera = next(row for row in stale_rows if row["receipt"] == "flow_camera_receipt.json")
        crop_stale = sorted(row["receipt"] for row in stale_rows if row["stale"] == ["crop"])

    required = {"flow_features_receipt.json", "flowhmr_receipt.json", "flow_export_receipt.json"}
    ok = (identity.get("stage") == "flow_export" and receipt.get("cache") is False
          and "motion.bvh" in outputs and "export.json" in outputs
          and (identity.get("inputs") or {}).get("focal") is not None
          and all(status.get(key) is True
                  for key in ("stamped", "absent_skips", "broken_identity_skips"))
          and fresh["stale"] == [] and fresh["not_recorded"] == []
          and fresh["inherited"].get("crop") == "flow_features"
          and stale["stale"] == ["crop"]
          and set(crop_stale) >= required
          and camera["stale"] == [])
    record("flow_export receipt", "PASS" if ok else "FAIL",
           "%s with %d outputs and cache=%s, audit %s (crop via %s); no motion.bvh -> skip %s, "
           "broken identity -> skip %s; pose.json touched -> crop %s, flow_camera stays %s "
           % (identity.get("stage"), len(outputs), receipt.get("cache"),
              "fresh" if not fresh["stale"] else "stale %s" % ",".join(fresh["stale"]),
              fresh["inherited"].get("crop"),
              "yes" if status.get("absent_skips") else "no",
              "yes" if status.get("broken_identity_skips") else "no",
              "STALE" if stale["stale"] else "not stale",
              "fresh" if not camera["stale"] else "stale %s" % ",".join(camera["stale"])))


def check_scale_flat_band():
    """The written scale is pinned to the interval the bowl identifies, not its float minimum.

    Measured on the clamped flow163 take: the bowl moves 0.012 px per 0.001 of scale, so every
    scale in 0.895-0.909 is within a tenth of a pixel of the best. The tool now reports that
    interval, writes the argmin only to three decimals, and refuses when the interval is wider
    than 5% of the scale - at which point the take constrains size only to a range.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import perspective_scale

    bowl = lambda s: 30.0 + 400.0 * (s - 1.0) ** 2          # 0.1 px over +/-0.0158
    band = perspective_scale.flat_band(perspective_scale.scale_curve(bowl, 0.85, 1.15), 30.0)
    width = 0.0 if band is None else band[1] - band[0]
    ok = band is not None and band[0] < 1.0 < band[1]
    ok = ok and abs(width - 2.0 * (0.1 / 400.0) ** 0.5) < 0.003
    ok = ok and perspective_scale.identification_verdict(band) is None      # 3% -> writable
    flat = perspective_scale.flat_band(
        perspective_scale.scale_curve(lambda s: 30.0, 0.85, 1.15), 30.0)     # no bowl at all
    refused = perspective_scale.identification_verdict(flat) or ""
    ok = ok and "flat to 0.10 px" in refused
    ok = ok and perspective_scale.identification_verdict((0.850, 1.150)) is not None
    ok = ok and round(0.90200049, perspective_scale.SCALE_WRITE_DIGITS) == 0.902
    record("scale flat band", "PASS" if ok else "FAIL",
           "parabola width %.4f (expect %.4f) | flat curve: %s"
           % (width, 2.0 * (0.1 / 400.0) ** 0.5, refused[:48] + "..."))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()
    for check in (check_focal, check_identity, check_silhouette, check_masks,
                  check_bvh_units, check_offsets, check_hip_pixels, check_determinism_rules,
                  check_determinism_optional, check_foot_slide,
                  check_perspective_scale, check_scale_far_start, check_refine_decision, check_refine_stale_output,
                  check_travel_speed, check_cadence_declarations, check_knee_curve_row,
                  check_g11_frame_size, check_g13_origin, check_flow_export_receipt,
                  check_floor_clearance_row, check_refine_vertical_clamp,
                  check_refine_sink_clamp, check_floor_anchor,
                  check_scale_anchor, check_scale_verdict, check_scale_flat_band):
        try:
            check()
        except Exception as error:                    # a broken fixture is not a pass
            record(check.__name__, "FAIL", "%s: %s" % (type(error).__name__, error))
    failed = [row for row in RESULTS if row["status"] == "FAIL"]
    blocked = [row for row in RESULTS if row["status"] == "BLOCKED"]
    print("")
    print("%d passed, %d failed, %d blocked"
          % (len(RESULTS) - len(failed) - len(blocked), len(failed), len(blocked)))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"checks": RESULTS}, indent=2), encoding="utf-8")
        print("report: %s" % args.json)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
