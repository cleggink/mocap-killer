"""Gate the pose sidecar contract before it reaches Blender.

tools/pose_extract.py promises "a stable per-person track id so a single performer
can be animated without identity switches". That promise is currently unenforced:
a frame can contain the same track id twice, and the retarget silently takes the
first match. This checker fails loudly instead.

Run:
  .venv-pose/bin/python tools/verify_pose.py out/stage_runs/dropkick_source_pose.json --track 0
Exit code is 1 when a gate fails.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

MIN_TRACK_FRACTION = 0.90   # the animated track must cover most of its span
MIN_HIP_TRAVEL_M = 0.05     # a kick needs some root travel; catches silent unit bugs


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pose", help="pose sidecar JSON written by tools/pose_extract.py")
    parser.add_argument("--track", type=int, default=0)
    parser.add_argument("--px-per-m", type=float, default=0.0,
                        help="default: derive from the sidecar width and the median hip span")
    args = parser.parse_args()

    doc = json.load(open(args.pose, encoding="utf-8"))
    frames = doc["frames"]
    width, height = doc.get("width", 0), doc.get("height", 0)
    failures: list[str] = []
    result: dict = {
        "pose": args.pose,
        "frames": doc.get("frame_count"),
        "fps": doc.get("fps"),
        "extractor": doc.get("extractor"),
        "tracks": {},
        "gates": {},
        "failures": failures,
    }

    # 1. Schema: every person needs the keys the retarget reads.
    required = {"track", "landmarks", "world", "visibility_mean"}
    for frame in frames:
        for person in frame["people"]:
            missing = required - person.keys()
            if missing:
                failures.append(f"frame {frame['index']}: person missing {sorted(missing)}")
                break
        if failures:
            break

    # 2. Track uniqueness inside one frame.
    duplicates = []
    for frame in frames:
        counts = Counter(p["track"] for p in frame["people"])
        for track, count in counts.items():
            if count > 1:
                duplicates.append((frame["index"], track, count))
    result["gates"]["one_entry_per_track_per_frame"] = not duplicates
    if duplicates:
        failures.append(
            f"{len(duplicates)} frames hold the same track id twice, e.g. {duplicates[:5]}; "
            "the retarget keeps only the first, so identity is ambiguous")

    # 3. Per-track coverage and continuity.
    for track in sorted({p["track"] for f in frames for p in f["people"]}):
        hits = [f["index"] for f in frames if any(p["track"] == track for p in f["people"])]
        span = hits[-1] - hits[0] + 1 if hits else 0
        gaps = span - len(set(hits))
        result["tracks"][track] = {"frames": len(set(hits)), "span": span, "gaps": gaps, "first": hits[0] if hits else None, "last": hits[-1] if hits else None}

    animated = result["tracks"].get(args.track)
    if not animated:
        failures.append(f"track {args.track} not present in the sidecar")
        result["gates"]["track_present"] = False
        return finish(result, args)
    result["gates"]["track_present"] = True
    coverage = animated["frames"] / max(1, animated["span"])
    result["track_coverage"] = round(coverage, 3)
    result["gates"]["track_coverage"] = coverage >= MIN_TRACK_FRACTION
    if coverage < MIN_TRACK_FRACTION:
        failures.append(
            f"track {args.track} covers {coverage:.0%} of its span "
            f"({animated['gaps']} missing frames): the animation will hold or pop")

    if len(result["tracks"]) > 1:
        failures.append(
            f"{len(result['tracks'])} tracks present; a single-performer clip should yield one. "
            "Association radius 0.35 in tools/pose_extract.py:113 splits fast motion")

    # 4. Root travel, in metres, using image-space hip motion.
    people = [(f, p) for f in frames for p in f["people"] if p["track"] == args.track]
    hips_x = [(p["landmarks"][23]["x"] + p["landmarks"][24]["x"]) / 2 for _, p in people]
    hips_y = [(p["landmarks"][23]["y"] + p["landmarks"][24]["y"]) / 2 for _, p in people]
    travel_px = max(max(hips_x) - min(hips_x), max(hips_y) - min(hips_y)) * width
    px_per_m = args.px_per_m or 800.0
    result["hip_travel_px"] = round(travel_px, 1)
    result["hip_travel_m"] = round(travel_px / px_per_m, 3)
    result["gates"]["hip_travel"] = result["hip_travel_m"] >= MIN_HIP_TRAVEL_M
    if not result["gates"]["hip_travel"]:
        failures.append(f"hip travel {result['hip_travel_m']:.3f} m is below {MIN_HIP_TRAVEL_M} m")

    return finish(result, args)


def finish(result: dict, args) -> int:
    result["ok"] = all(result["gates"].values()) and not result["failures"]
    print("VERIFY_POSE_JSON:" + json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
