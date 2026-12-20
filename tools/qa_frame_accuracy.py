#!/usr/bin/env python3
"""Grade one take's skeleton frame by frame, for a fine-tune rather than a gate.

`qa_landmark_identity.py` answers "is this take accurate on the whole"; this tool
answers "which frame, which joint, and by how much" - the questions whoever tunes
the skeleton needs - on every one of the proof set's frames, so a bad window
cannot hide inside a median.

Reference: the performer's own MediaPipe landmarks in the source footage, at the
source time of the take's frame. The performer is chosen per frame by the tracked
box - the one anchor independent of both the solver and MediaPipe - not by
MediaPipe's detection index.

Three numbers per frame:

  raw_px      projected joint to landmark, exactly as the overlay draws it.
              Includes any global placement or camera bias.
  hips_px     the same after the Hips joint is pinned to the landmark mid-hip.
              This is the §25.4 convention, so it is comparable with the
              threshold-2 grading, and it is stable when few joints survive the
              visibility floor.
  resid_px    hips-relative error after each joint's own constant offset over the
              clip is removed. The constant part is a definition bias - the BVH
              ToeBase sits at the ball of the foot where MediaPipe's landmark 31
              is the toe tip, and the Hips joint sits above the landmark mid-hip -
              and it is reported per joint rather than charged to every frame.
              What is left is the limb error a tuner can act on.

`err_pct` is the frame's hips-relative median as a share of the tracked box
height, so a far frame and a close frame are graded on one scale. Bands: A <= 3 %,
B <= 5 %, C <= 8 %, D > 8 %. They are a working set for tuning, not a delivery
threshold - D frames are the ones to open first.

    tools/qa_frame_accuracy.py --take <take dir> \
        --bvh out/fresh_mocap_1124/motion_fix.bvh \
        --pose out/fresh_mocap_1124/dropkick_pose.json \
        --out out/qa_1124/frame_accuracy.json --csv out/qa_1124/frame_accuracy_163.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qa_take_frames import fk, parse_bvh, project  # noqa: E402

PAIRS = [("Hips", 23, 24), ("LeftUpLeg", 23, None), ("RightUpLeg", 24, None),
         ("LeftLeg", 25, None), ("RightLeg", 26, None),
         ("LeftFoot", 27, None), ("RightFoot", 28, None),
         ("LeftToeBase", 31, None), ("RightToeBase", 32, None),
         ("LeftArm", 11, None), ("RightArm", 12, None),
         ("LeftForeArm", 13, None), ("RightForeArm", 14, None),
         ("LeftHand", 15, None), ("RightHand", 16, None)]

MIN_VIS = 0.3
BANDS = ((3.0, "A"), (5.0, "B"), (8.0, "C"))


def band(err_pct: float | None) -> str:
    if err_pct is None:
        return "-"
    for edge, name in BANDS:
        if err_pct <= edge:
            return name
    return "D"


def angle_deg(vec: np.ndarray) -> float:
    return math.degrees(math.atan2(float(vec[1]), float(vec[0])))


def wrap(deg: float) -> float:
    while deg > 180.0:
        deg -= 360.0
    while deg < -180.0:
        deg += 360.0
    return deg


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--take", required=True, type=Path)
    ap.add_argument("--bvh", type=Path, help="defaults to <take>/motion.bvh")
    ap.add_argument("--pose", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--csv", type=Path, help="per-frame, per-joint rows for a tuner")
    a = ap.parse_args()

    joints, frame_time, n_frames, data = parse_bvh(a.bvh or a.take / "motion.bvh")
    joints[0].offset = np.zeros(3)
    world = fk(joints, data)

    cam = json.loads((a.take / "scene_camera.json").read_text(encoding="utf-8"))
    K = np.asarray(cam["K"], dtype=np.float64)
    w2c = np.asarray(cam["world_to_camera"], dtype=np.float64)[:3, :4]
    boxes = np.asarray(np.load(a.take / "tracking.npz", allow_pickle=True)["boxes"],
                       dtype=np.float64)

    pose = json.loads(a.pose.read_text(encoding="utf-8"))
    pw, ph = float(pose["width"]), float(pose["height"])
    fps = float(pose["fps"])
    pframes = pose["frames"]

    def px(lm, i):
        return np.array([lm[i]["x"] * pw, lm[i]["y"] * ph], dtype=np.float64)

    measured: list[dict] = []   # one entry per graded frame, with per-joint vectors
    rows: list[dict] = []
    for fi in range(min(n_frames, boxes.shape[0])):
        t = fi * frame_time
        src = min(int(round(t * fps)), len(pframes) - 1)
        people = pframes[src].get("people") or []
        x0, y0, x1, y1 = boxes[fi]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        box_h = float(y1 - y0)
        row = {"frame": fi + 1, "t_s": round(t, 3), "detections": len(people),
               "box_h_px": round(box_h, 1)}
        rows.append(row)
        if not people:
            row.update({"band": "-", "note": "no MediaPipe detection in the source frame"})
            continue

        def hip_px(det):
            hip = det.get("hip_image")
            if hip is not None:
                return np.array([float(hip[0]) * pw, float(hip[1]) * ph])
            lm = det["landmarks"]
            return (px(lm, 23) + px(lm, 24)) / 2.0

        chosen = min(range(len(people)),
                     key=lambda k: math.hypot(*(hip_px(people[k]) - np.array([cx, cy]))))
        lm = people[chosen]["landmarks"]

        kept = []
        for name, ia, ib in PAIRS:
            vis = lm[ia].get("visibility", 1.0)
            if ib is not None:
                vis = min(vis, lm[ib].get("visibility", 1.0))
            if vis < MIN_VIS:
                continue
            ref = px(lm, ia)
            if ib is not None:
                ref = (ref + px(lm, ib)) / 2.0
            kept.append((name, world[name][fi], ref, float(vis)))
        names = [k[0] for k in kept]
        if "Hips" not in names or len(kept) < 2:
            row.update({"band": "-", "note": "hips landmark unavailable; not graded"})
            continue

        uv = project(np.stack([k[1] for k in kept]), K, w2c)
        ref = np.stack([k[2] for k in kept])
        raw = np.hypot(uv[:, 0] - ref[:, 0], uv[:, 1] - ref[:, 1])

        hi = names.index("Hips")
        # Hips-relative: pin the projected Hips to the landmark mid-hip.
        uv_rel, ref_rel = uv - uv[hi], ref - ref[hi]
        hv = np.stack((uv_rel[:, 0] - ref_rel[:, 0], uv_rel[:, 1] - ref_rel[:, 1]), axis=1)
        hips_px = np.hypot(hv[:, 0], hv[:, 1])

        # How well the reference itself is standing up: how far the landmark hip is
        # from the tracked box centre, the median landmark visibility, and how fast
        # the landmarks move over one take frame (1/30 s). A fast, low-visibility
        # reference on a fast, low-visibility limb is the pair most likely to be
        # wrong about which one moved.
        ref_speed = None
        prev_src = min(int(round((t - frame_time) * fps)), len(pframes) - 1)
        if prev_src >= 0 and prev_src != src:
            prev_people = pframes[prev_src].get("people") or []
            if prev_people:
                prev = prev_people[min(len(prev_people) - 1, chosen)]
                plm = prev["landmarks"]
                steps = []
                for name, ia, ib in PAIRS:
                    if name not in names:
                        continue
                    cur = px(lm, ia)
                    if ib is not None:
                        cur = (cur + px(lm, ib)) / 2.0
                    was = px(plm, ia)
                    if ib is not None:
                        was = (was + px(plm, ib)) / 2.0
                    steps.append(float(np.hypot(*(cur - was))))
                if steps:
                    ref_speed = statistics.median(steps)
        record = {"frame": fi + 1, "chosen_detection": chosen, "box_h": box_h,
                  "hip_to_box_px": float(math.hypot(*(hip_px(people[chosen]) - np.array([cx, cy])))),
                  "ref_vis": float(statistics.median(k[3] for k in kept)),
                  "ref_speed_px": ref_speed,
                  "joints": {}}
        for i, (name, _, _, vis) in enumerate(kept):
            record["joints"][name] = (float(hv[i, 0]), float(hv[i, 1]),
                                      float(raw[i]), vis)
        # Body lean: skeleton axis against the landmark axis, both in image space.
        skel_axis = project(np.stack([world["Hips"][fi], world["Neck"][fi]]), K, w2c)
        skel_vec = skel_axis[1] - skel_axis[0]
        axis_err = None
        if min(lm[i].get("visibility", 1.0) for i in (11, 12, 23, 24)) >= MIN_VIS:
            mid_shoulder = (px(lm, 11) + px(lm, 12)) / 2.0
            mid_hip = (px(lm, 23) + px(lm, 24)) / 2.0
            # Both vectors point Hips -> Neck, i.e. mid-hip -> mid-shoulder.
            axis_err = wrap(angle_deg(mid_shoulder - mid_hip) - angle_deg(skel_vec))
        record["axis_err"] = axis_err
        record["raw_mean"] = float(raw.mean())
        record["hips_median"] = float(np.median(hips_px))
        record["hips_max"] = float(hips_px.max())
        record["worst_hips_joint"] = names[int(hips_px.argmax())]
        measured.append(record)

    # Per-joint constant offset over the clip: definition bias, not per-frame error.
    bias: dict[str, tuple[float, float]] = {}
    acc: dict[str, list[tuple[float, float]]] = {}
    for rec in measured:
        for name, (hx, hy, _, _) in rec["joints"].items():
            acc.setdefault(name, []).append((hx, hy))
    for name, vals in acc.items():
        bias[name] = (statistics.median(v[0] for v in vals),
                      statistics.median(v[1] for v in vals))

    joint_rows: list[dict] = []
    by_frame = {r["frame"]: r for r in rows}
    for rec in measured:
        resid = {}
        for name, (hx, hy, rawp, vis) in rec["joints"].items():
            bx, by = bias[name]
            r = math.hypot(hx - bx, hy - by)
            resid[name] = r
            joint_rows.append({"frame": rec["frame"], "joint": name,
                               "raw_px": round(rawp, 2),
                               "hips_px": round(math.hypot(hx, hy), 2),
                               "resid_px": round(r, 2),
                               "dx": round(hx, 2), "dy": round(hy, 2),
                               "bias_dx": round(bx, 2), "bias_dy": round(by, 2),
                               "visibility": round(vis, 3)})
        med = statistics.median(resid.values())
        err_pct = med / max(rec["box_h"], 1e-6) * 100.0
        row = by_frame[rec["frame"]]
        row.update({
            "chosen_detection": rec["chosen_detection"],
            "pairs": len(rec["joints"]),
            "hip_to_box_px": round(rec["hip_to_box_px"], 1),
            "ref_vis": round(rec["ref_vis"], 2),
            "ref_speed_pct": (round(rec["ref_speed_px"] / max(rec["box_h"], 1e-6) * 100.0, 2)
                              if rec["ref_speed_px"] is not None else None),
            "err_minus_neighbours_px": None,
            "raw_mean_px": round(rec["raw_mean"], 2),
            "hips_median_px": round(rec["hips_median"], 2),
            "hips_max_px": round(rec["hips_max"], 2),
            "worst_hips_joint": rec["worst_hips_joint"],
            "resid_median_px": round(med, 2),
            "resid_max_px": round(max(resid.values()), 2),
            "worst_resid_joint": max(resid, key=resid.get),
            "err_pct": round(err_pct, 2),
            "axis_err_deg": round(rec["axis_err"], 1) if rec["axis_err"] is not None else None,
            "band": band(err_pct),
        })

    graded = [r for r in rows if r.get("err_pct") is not None]

    # Spike test: a frame much worse than both neighbours is more likely a bad
    # reference or a one-frame pose pop than a sustained error, and it is graded
    # as such rather than averaged into a window.
    by_num = {r["frame"]: r for r in rows}
    for r in graded:
        near = [by_num[f]["hips_median_px"] for f in (r["frame"] - 1, r["frame"] + 1)
                if f in by_num and by_num[f].get("hips_median_px") is not None]
        if near:
            r["err_minus_neighbours_px"] = round(r["hips_median_px"] - float(np.median(near)), 2)

    pct = np.array([r["err_pct"] for r in graded])
    hp = np.array([r["hips_median_px"] for r in graded])
    rp = np.array([r["raw_mean_px"] for r in graded])
    ax = np.array([abs(r["axis_err_deg"]) for r in graded if r["axis_err_deg"] is not None])

    per_joint: dict[str, dict] = {}
    for jr in joint_rows:
        d = per_joint.setdefault(jr["joint"], {"raw": [], "hips": [], "resid": []})
        d["raw"].append(jr["raw_px"])
        d["hips"].append(jr["hips_px"])
        d["resid"].append(jr["resid_px"])
    joint_summary = {}
    for name, vals in per_joint.items():
        r = np.array(vals["resid"])
        joint_summary[name] = {
            "frames": len(r),
            "median_raw_px": round(float(np.median(vals["raw"])), 2),
            "median_hips_px": round(float(np.median(vals["hips"])), 2),
            "median_resid_px": round(float(np.median(r)), 2),
            "p90_resid_px": round(float(np.percentile(r, 90)), 2),
            "max_resid_px": round(float(r.max()), 2),
            "bias_dx_px": round(bias[name][0], 2),
            "bias_dy_px": round(bias[name][1], 2),
        }

    out = {
        "take": str(a.take),
        "bvh": str(a.bvh or a.take / "motion.bvh"),
        "pose": str(a.pose),
        "frame_time_s": round(frame_time, 6),
        "frames": len(rows),
        "frames_graded": len(graded),
        "frames_without_landmarks": [r["frame"] for r in rows if r.get("err_pct") is None],
        "bands": {"A": "<=" + str(BANDS[0][0]) + "%", "B": str(BANDS[0][0]) + "-" + str(BANDS[1][0]) + "%",
                  "C": str(BANDS[1][0]) + "-" + str(BANDS[2][0]) + "%", "D": ">" + str(BANDS[2][0]) + "%",
                  "counts": {b: sum(1 for r in graded if r["band"] == b) for b in "ABCD"},
                  "basis": "hips-relative median / tracked box height"},
        "hips_median_px": {"median": round(float(np.median(hp)), 2),
                           "p90": round(float(np.percentile(hp, 90)), 2),
                           "max": round(float(hp.max()), 2),
                           "max_frame": int(graded[int(hp.argmax())]["frame"])},
        "raw_mean_px": {"median": round(float(np.median(rp)), 2),
                        "p90": round(float(np.percentile(rp, 90)), 2),
                        "max": round(float(rp.max()), 2),
                        "max_frame": int(graded[int(rp.argmax())]["frame"])},
        "err_pct": {"median": round(float(np.median(pct)), 2),
                    "p90": round(float(np.percentile(pct, 90)), 2),
                    "max": round(float(pct.max()), 2)},
        "axis_err_deg": {"median": round(float(np.median(ax)), 1),
                         "p90": round(float(np.percentile(ax, 90)), 1),
                         "max": round(float(ax.max()), 1)},
        "per_joint": joint_summary,
        "worst_frames": [{"frame": r["frame"], "err_pct": r["err_pct"],
                          "hips_median_px": r["hips_median_px"],
                          "resid_max_px": r["resid_max_px"],
                          "worst_resid_joint": r["worst_resid_joint"],
                          "axis_err_deg": r["axis_err_deg"], "band": r["band"]}
                         for r in sorted(graded, key=lambda r: -r["err_pct"])[:15]],
        "rows": rows,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")

    if a.csv:
        a.csv.parent.mkdir(parents=True, exist_ok=True)
        with a.csv.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=["frame", "joint", "raw_px", "hips_px",
                                                    "resid_px", "dx", "dy",
                                                    "bias_dx", "bias_dy", "visibility"])
            writer.writeheader()
            writer.writerows(joint_rows)
        print("CSV %d rows -> %s" % (len(joint_rows), a.csv))

    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
