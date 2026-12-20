#!/usr/bin/env python3
"""Measure a performer's facing in the source footage, per source frame.

Answers "does the subject really pivot here?" without trusting the solver: the
shoulder and hip lines of the pose landmarks give a facing estimate, and the frame
to frame steps show whether a rotation the solve reports is present in the clip.

    # 1. take the window of interest at the source frame rate, keep the audio out
    ffmpeg -y -ss 1.90 -i media/dropkick_source.webm -t 0.90 -an \
        -c:v libx264 -crf 16 -pix_fmt yuv420p /tmp/win.mp4
    # 2. landmarks for that window
    .venv-pose/bin/python tools/pose_extract.py /tmp/win.mp4 \
        --model models_cache/pose_landmarker_heavy.task --out /tmp/win_pose.json
    # 3. the measurement
    .venv-pose/bin/python tools/facing_check.py --pose /tmp/win_pose.json --start 1.90

The vector across the shoulders is perpendicular to the facing direction, so its
angle is a facing estimate modulo 180 degrees; steps are unwrapped to the nearest
branch. Occlusion makes the landmarks noisy, which the step column shows directly.
"""

from __future__ import annotations

import argparse
import json
import math


def unwrap(prev, cur, period=180.0):
    while cur - prev > period / 2:
        cur -= period
    while cur - prev < -period / 2:
        cur += period
    return cur


def yaw_of(world, a, b):
    dx = world[b][0] - world[a][0]
    dz = world[b][2] - world[a][2]
    return math.degrees(math.atan2(dz, dx))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pose", required=True)
    ap.add_argument("--start", type=float, default=0.0,
                    help="time offset of the first frame in the trimmed clip")
    ap.add_argument("--track", type=int, action="append", default=None,
                    help="track id to measure (repeatable; default: every track)")
    ap.add_argument("--window", type=float, nargs=2, default=None, metavar=("T0", "T1"),
                    help="only print rows inside this time range")
    args = ap.parse_args()

    data = json.load(open(args.pose))
    fps = float(data["fps"])
    tracks = args.track or sorted({p["track"] for f in data["frames"] for p in f["people"]})
    if not tracks:
        print("no people in %s" % args.pose)
        return 1

    for track in tracks:
        shoulder, hip, centre = [], [], []
        for entry in data["frames"]:
            person = next((p for p in entry["people"] if p["track"] == track), None)
            if person is None:
                shoulder.append(None)
                hip.append(None)
                centre.append(None)
                continue
            world = {lm["name"]: (lm["x"], lm["y"], lm["z"]) for lm in person["world"]}
            image = {lm["name"]: (lm["x"], lm["y"]) for lm in person["landmarks"]}
            shoulder.append(yaw_of(world, "left_shoulder", "right_shoulder"))
            hip.append(yaw_of(world, "left_hip", "right_hip"))
            centre.append((image["left_hip"][0] + image["right_hip"][0]) / 2.0)
        if all(v is None for v in shoulder):
            print("\ntrack %d: absent" % track)
            continue
        for series in (shoulder, hip):
            prev = None
            for i, value in enumerate(series):
                if value is None:
                    continue
                if prev is not None:
                    series[i] = unwrap(prev, value)
                prev = series[i]

        seen = [i for i, v in enumerate(shoulder) if v is not None]
        print("\ntrack %d: %d/%d frames, hip centre x %.2f-%.2f" % (
            track, len(seen), len(shoulder),
            min(centre[i] for i in seen), max(centre[i] for i in seen)))
        print("  t(s)   shoulder   step    hip     step")
        prev_s = prev_h = None
        for i, s in enumerate(shoulder):
            if s is None:
                continue
            t = args.start + i / fps
            h = hip[i]
            ds = "" if prev_s is None else "%6.1f" % (s - prev_s)
            dh = "" if prev_h is None else "%6.1f" % (h - prev_h)
            if args.window is None or args.window[0] <= t <= args.window[1]:
                print("  %5.2f  %8.1f %6s  %6.1f %6s" % (t, s, ds, h, dh))
            prev_s, prev_h = s, h
        steps_s = [abs(shoulder[i] - shoulder[i - 1]) for i in range(1, len(shoulder))
                   if shoulder[i] is not None and shoulder[i - 1] is not None]
        steps_h = [abs(hip[i] - hip[i - 1]) for i in range(1, len(hip))
                   if hip[i] is not None and hip[i - 1] is not None]
        period = 1.0 / fps
        print("  max step per %.0f ms: shoulder %.1f deg, hip %.1f deg" % (
            period * 1000, max(steps_s), max(steps_h)))
        print("  range across the window: shoulder %.1f deg, hip %.1f deg" % (
            max(v for v in shoulder if v is not None) - min(v for v in shoulder if v is not None),
            max(v for v in hip if v is not None) - min(v for v in hip if v is not None)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
