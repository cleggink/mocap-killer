#!/usr/bin/env python3
"""Replace a tracked box with the performer's own silhouette where the box holds two bodies.

The contact window of both takes is the worst crop in the take: YOLO sees the two men
touching and returns their union (894 px wide, IoU 0.11 with either man, then 0.00 while
the box is interpolated), and every solver downstream reconstructs a body from a crop that
holds two. The fix does not need a new model: MediaPipe already segments each person it
finds, so `tools/pose_extract.py --masks` gives one mask per pose per frame, and the
performer's mask is a tighter, single-body box.

    .venv-pose/bin/python tools/pose_extract.py "media/How to do the dropkick_001.mp4" \\
        --model models_cache/pose_landmarker_heavy.task --num-poses 3 \\
        --masks out/stage_runs/clip001_masks --out out/stage_runs/clip001_pose.json
    .venv-pose/bin/python tools/tight_crop.py \\
        --npz _rgbmocap/.linux-spike/clip001/exmr/tracking.npz \\
        --masks out/stage_runs/clip001_masks --out out/stage_runs/clip001_tight.npz \\
        --pose out/stage_runs/clip001_pose.json --frames 70-130 \\
        --json out/stage_runs/clip001_tight.json

On that clip this exits 1 and writes only the report: no window of clip001's masks passes
the guards below (AGENTS.md 30.4-30.6).

`--frames` is inclusive. Masks are followed frame to frame by overlap with the previous
chosen mask, because during contact both masks overlap the union box and the nearest one is
not necessarily the performer. A mask is then only accepted when it belongs to the
performer (see **Identity** below), is body-sized, and produces a box that is
genuinely tighter than the tracked one; frames it cannot improve keep the tracked box.
`observed` and `K` are copied unchanged, so the result is a drop-in `tracking.npz` for
`exmr_preprocess`.

**Identity.** MediaPipe loses the performer entirely for part of the contact window and
leaves only the opponent's mask in the directory, so "follow whichever mask is left"
selects the other man. Two ways to say whose mask a file is, in order of preference:

- **Track ids (`--pose`).** The mask writer emits `fNNNN_pP.png` for pose entry `P` of
  frame `NNNN`, and its sidecar carries that pose's MediaPipe `track` id, which is stable
  across the take. Give the sidecar and a mask whose track the tracked box does not follow
  is rejected outright - no geometry guess. A track counts as followed when its hip image
  lies inside the tracked box on *every* frame the sidecar reports it in the take (identity
  is a property of the take, not of `--frames`); that is what survives a union box holding
  both men, where a single frame of containment says nothing. `--track 0,2` names the ids
  yourself for a take whose box is not a trustworthy witness; a set is needed because
  MediaPipe re-acquires the same man under a new id.
- **Box overlap (`--min-overlap`), the fallback.** With no sidecar there is no identity to
  read, so the tool falls back to geometry, rejecting a mask whose padded box overlaps the
  tracked box by less than the floor (default 0.45). It is a proxy calibrated on clip001's
  detector-tight boxes - performer 0.62-0.91, opponent 0.00-0.35 there - and on a take
  whose boxes are loose or have drifted a genuine performer mask scores 0.33-0.44, which
  the floor rejects (AGENTS.md 30.6). It also applies when a sidecar is given but no track
  stays inside the tracked box.

Either way a rejected mask is never used as the new reference, so the selection cannot
drift onto the other man and stay there.

The accepted frames must form **one contiguous run**, and that is the default on purpose.
MediaPipe's per-person mask merges two overlapping men, so inside a contact window the
masks are usable only on the frames where the bodies have already separated; applying them
there and the union box elsewhere makes the crop width step in and out, and the solver
turns that into a body rotation - the measured result was G4 joint continuity PASS (17.3
deg) becoming FAIL (Hips 143.6 deg at f91->92, AGENTS.md 30.4). A scattered result is
therefore refused: exit 1, no npz written. A window in which the guards reject every mask
is refused the same way. A refusal still writes `--json`, because the report is the only
record of which frames were rejected and by which guard. `--allow-scattered` exists only
to reproduce that experiment, not to ship a take.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np


def parse_range(text: str, total: int) -> list[int]:
    frames = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, end = (int(v) for v in part.split("-", 1))
        else:
            start = end = int(part)
        frames.extend(f for f in range(start, end + 1) if 1 <= f <= total)
    return sorted(set(frames))


def runs_of(frames: list[int]) -> list[str]:
    spans: list[list[int]] = []
    for frame in frames:
        if spans and frame == spans[-1][1] + 1:
            spans[-1][1] = frame
        else:
            spans.append([frame, frame])
    return ["f%d" % s if s == e else "f%d-f%d" % (s, e) for s, e in spans]


def iou(a, b) -> float:
    tl = np.maximum(a[:2], b[:2])
    br = np.minimum(a[2:], b[2:])
    inter = np.maximum(br - tl, 0.0).prod()
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return float(inter / max(union, 1e-6))


def mask_box(path: Path, min_area: float):
    """The mask's body box, its frame coverage, and the mask's own frame size."""
    mask = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if mask is None:
        return None, 0.0, None
    solid = mask > 127
    area = float(solid.mean())
    if area < min_area:
        return None, area, None
    rows = np.flatnonzero(solid.any(1))
    cols = np.flatnonzero(solid.any(0))
    if not len(rows) or not len(cols):
        return None, area, None
    box = np.array([cols[0], rows[0], cols[-1] + 1, rows[-1] + 1], float)
    return box, area, (mask.shape[1], mask.shape[0])


def pad(box, ratio: float, width: int, height: int):
    span_x = (box[2] - box[0]) * ratio
    span_y = (box[3] - box[1]) * ratio
    return np.array([max(0.0, box[0] - span_x), max(0.0, box[1] - span_y),
                     min(width, box[2] + span_x), min(height, box[3] + span_y)], float)


def size(box):
    return box[2] - box[0], box[3] - box[1]


def medians(boxes):
    """Median width and height of the given boxes, in pixels."""
    boxes = np.asarray(boxes, dtype=float)
    return (round(float(np.median(boxes[:, 2] - boxes[:, 0])), 1),
            round(float(np.median(boxes[:, 3] - boxes[:, 1])), 1))


def parse_tracks(text: str) -> list[int]:
    return sorted({int(v) for v in text.replace(" ", "").split(",") if v})


def load_sidecar(path: Path, last_frame: int):
    """Per frame, pose index -> (track id, normalised hip), from `pose_extract.py --out`."""
    frames = json.loads(path.read_text())["frames"]
    if len(frames) < last_frame:
        raise SystemExit("%s covers frames 1-%d; frame %d was requested"
                         % (path, len(frames), last_frame))
    return [[(person["track"], *person["hip_image"]) for person in frame["people"]]
            for frame in frames]


def followed_tracks(sidecar, boxes, width: int, height: int) -> set[int]:
    """The tracks the tracked box follows: inside it on every frame the sidecar sees them.

    During contact the box is the union of both men, so being inside it on one frame says
    nothing about who is who; a track that is inside on every appearance is the one the box
    is on. The whole take is used, not just the requested window, because identity is a
    property of the take: a three-frame window can hold only the other man, and reading
    "nobody matches" there would throw the answer away.
    """
    seen, inside = Counter(), Counter()
    for frame in range(1, min(len(sidecar), len(boxes)) + 1):
        box = boxes[frame - 1]
        # MediaPipe can report one person twice in a frame (pan163 f128 does), so a track is
        # counted once per frame, and counts as inside if any of its copies is.
        hits: dict[int, bool] = {}
        for track, hx, hy in sidecar[frame - 1]:
            hit = box[0] <= hx * width <= box[2] and box[1] <= hy * height <= box[3]
            hits[track] = hits.get(track, False) or hit
        for track, hit in hits.items():
            seen[track] += 1
            inside[track] += hit
    return {track for track in seen if inside[track] == seen[track]}


def write_json(path, report) -> None:
    """Write the per-frame report - on a written take and on a refused one alike."""
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")
    print("WROTE %s" % path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--npz", required=True, type=Path, help="tracking.npz to tighten")
    ap.add_argument("--masks", required=True, type=Path, help="directory written by --masks")
    ap.add_argument("--out", required=True, type=Path, help="new tracking.npz")
    ap.add_argument("--frames", required=True, help="inclusive ranges, e.g. 75-130,140")
    ap.add_argument("--padding", type=float, default=0.06,
                    help="fraction of the mask box added on each side (default 6%%)")
    ap.add_argument("--min-mask", type=float, default=0.004,
                    help="reject masks covering less of the frame than this")
    ap.add_argument("--min-height", type=float, default=0.55,
                    help="reject mask boxes shorter than this fraction of the tracked box")
    ap.add_argument("--pose", type=Path, default=None,
                    help="pose sidecar written by pose_extract.py --out: gives every mask "
                         "its MediaPipe track id, so identity is not a geometry guess")
    ap.add_argument("--track", default=None, metavar="ID[,ID]",
                    help="performer track id(s) in --pose, for a take whose tracked box "
                         "is not a trustworthy witness for which track it follows")
    ap.add_argument("--min-overlap", type=float, default=0.45,
                    help="with no track identity, reject a mask whose box overlaps the "
                         "tracked box less than this (the other man scores low)")
    ap.add_argument("--allow-scattered", action="store_true",
                    help="write a non-contiguous result anyway (reproduces the G4 regression)")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    data = np.load(args.npz)
    boxes = np.asarray(data["boxes"], dtype=np.float32).copy()
    total = len(boxes)
    original = boxes.copy()
    wanted = parse_range(args.frames, total)
    if not wanted:
        raise SystemExit("no frames selected inside 1-%d" % total)

    if args.track and not args.pose:
        raise SystemExit("--track needs --pose: the track ids come from the pose sidecar")
    sidecar = load_sidecar(args.pose, wanted[-1]) if args.pose else None
    performer = set()
    if args.track:
        performer = set(parse_tracks(args.track))
        known = {track for frame in sidecar for track, _, _ in frame}
        unknown = performer - known
        if unknown:
            raise SystemExit("--track %s: %s has no track %s (present: %s)"
                             % (args.track, args.pose,
                                ", ".join(str(t) for t in sorted(unknown)),
                                ", ".join(str(t) for t in sorted(known)) or "none"))
    elif sidecar is not None:
        probe = next(iter(sorted(args.masks.glob("f*_p*.png"))), None)
        if probe is None:
            raise SystemExit("--pose needs masks in %s to size the frame" % args.masks)
        mask = cv2.imread(str(probe), cv2.IMREAD_GRAYSCALE)
        if mask is None:
            raise SystemExit("cannot read %s to size the frame" % probe)
        performer = followed_tracks(sidecar, original, mask.shape[1], mask.shape[0])
    if performer:
        print("identity: track%s %s (%s)" % (
            "s" if len(performer) > 1 else "",
            ", ".join(str(t) for t in sorted(performer)),
            "--track" if args.track else "inside the tracked box on every frame"))
    else:
        print("identity: box overlap floor %.2f (%s)"
              % (args.min_overlap,
                 "no --pose" if sidecar is None
                 else "the sidecar names no track that stays inside the tracked box"))

    previous = None
    rows = []
    for frame in wanted:
        candidates = []
        for path in sorted(args.masks.glob("f%04d_p*.png" % (frame - 1))):
            box, area, dims = mask_box(path, args.min_mask)
            if box is None:
                continue
            track = None
            if sidecar is not None:
                index = int(path.stem.rsplit("_p", 1)[1])
                if index >= len(sidecar[frame - 1]):
                    raise SystemExit("%s has no pose entry in %s" % (path.name, args.pose))
                track = sidecar[frame - 1][index][0]
            candidates.append((path.name, box, area, dims, track))
        tracked = boxes[frame - 1]
        row = {"frame": frame, "tracked": [round(float(v), 1) for v in tracked],
               "mask_candidates": len(candidates)}
        if not candidates:
            row["action"] = "kept: no mask"
            rows.append(row)
            continue
        if performer:
            same = [c for c in candidates if c[4] in performer]
            if not same:
                row["mask_tracks"] = sorted({c[4] for c in candidates})
                row["action"] = "kept: mask is another track"
                rows.append(row)
                continue
            candidates = same
        # During contact both masks overlap the union box, so the mask that continues the
        # previous frame wins; on the first frame the best overlap with the tracked box does.
        reference = previous if previous is not None else tracked
        name, box, area, (width_px, height_px), track = max(
            candidates, key=lambda c: iou(reference, c[1]))
        tight = pad(box, args.padding, width_px, height_px)
        overlap = iou(tracked, tight)
        row.update({"mask": name, "mask_area": round(area, 3),
                    "iou_tracked": round(overlap, 3)})
        if track is not None:
            row["mask_track"] = track
        # With a sidecar the track already said whose mask this is, so the box floor is only
        # the fallback for a take with no identity to read. `previous` is deliberately not
        # advanced on a rejection, so the selection cannot walk onto the other man and stay.
        if not performer and overlap < args.min_overlap:
            row["action"] = "kept: mask not the performer"
            rows.append(row)
            continue
        if size(box)[1] < args.min_height * max(size(tracked)[1], 1.0):
            row["action"] = "kept: mask too short"
            rows.append(row)
            continue
        # A union box is wider than either man while both are the same height, so tightness
        # has to be judged on both axes: tighter by 10% on one and no looser on the other.
        tight_w, tight_h = size(tight)
        track_w, track_h = size(tracked)
        tighter = ((tight_w <= 0.90 * track_w and tight_h <= 1.10 * track_h)
                   or (tight_h <= 0.90 * track_h and tight_w <= 1.10 * track_w))
        if not tighter:
            row.update({"action": "kept: no tighter",
                        "proposed": [round(float(v), 1) for v in tight]})
            rows.append(row)
            previous = tight
            continue
        row["action"] = "tightened"
        row["tight"] = [round(float(v), 1) for v in tight]
        rows.append(row)
        boxes[frame - 1] = tight
        previous = tight

    applied = [row["frame"] for row in rows if row["action"] == "tightened"]
    spans = runs_of(applied)
    scattered = len(spans) > 1
    # One refusal path for both cases: no frame tightened, or the tightened frames are
    # scattered and the override was not asked for. `applied` is empty whenever nothing
    # tightened, so `spans` can never be scattered then and the first branch covers it.
    refused = None
    if not applied:
        counts = Counter(row["action"].removeprefix("kept: ") for row in rows)
        refused = "no usable crop (%s)" % ", ".join(
            "%s: %d" % (reason, counts[reason]) for reason in sorted(counts))
    elif scattered and not args.allow_scattered:
        refused = "tightened frames are not contiguous (%s)" % ", ".join(spans)
    if refused is not None:
        print("== tighten %s" % args.npz.name)
        print("refusing to write: %s" % refused)
        if applied:  # only a contiguous run has a measured regression to explain
            print("a crop that steps out of the union box and back makes the solver see a")
            print("width change it cannot explain: G4 joint continuity PASS -> FAIL (Hips")
            print("143.6 deg at f91->92, AGENTS.md 30.4). Pass --allow-scattered to")
            print("reproduce that regression deliberately.")
        print("no npz was written.")

    picked = np.asarray(wanted) - 1
    window = [wanted[0], wanted[-1]]
    tracked_w, tracked_h = medians(original[picked])
    tight_w, tight_h = medians(boxes[picked])
    report = {
        "npz": str(args.npz), "out": None if refused is not None else str(args.out),
        "masks": str(args.masks), "refused": refused,
        "identity": "track" if performer else "box_overlap",
        "performer_tracks": sorted(performer),
        "frames_requested": len(wanted), "frames_tightened": len(applied),
        "window": window,
        "tightened_spans": spans,
        "scattered": scattered,
        "min_overlap": args.min_overlap,
        "tracked_width_median_px": tracked_w,
        "tight_width_median_px": tight_w,
        "tracked_height_median_px": tracked_h,
        "tight_height_median_px": tight_h,
        "rows": rows,
    }
    # A refused run still writes --json: the report says which frames were rejected and by
    # which guard, which counts alone cannot. Only the npz is withheld.
    if refused is not None:
        write_json(args.json, report)
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(args.out, boxes=boxes, observed=data["observed"], K=data["K"])

    print("== tighten %s" % args.npz.name)
    print("frames %d-%d: tightened %d of %d (%s)"
          % (window[0], window[1], len(applied), len(wanted), ", ".join(spans)))
    print("box width  median %s -> %s px, height %s -> %s px"
          % (tracked_w, tight_w, tracked_h, tight_h))
    for row in rows:
        if row["action"] == "tightened":
            print("   f%-4d %-12s w %4d -> %4d  (%s)"
                  % (row["frame"], row["action"], round(size(row["tracked"])[0]),
                     round(size(row["tight"])[0]), row["mask"]))
    write_json(args.json, report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
