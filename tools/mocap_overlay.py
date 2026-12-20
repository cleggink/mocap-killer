"""Render the stage-1 deliverable: source wrestling clip beside its captured motion.

Left panel is the source footage, right panel is what the mocap stage actually
recovered from it — the 33 MediaPipe pose landmarks (image space), drawn with
visibility-weighted colour, plus the track id and per-frame confidence.

    .venv-pose/bin/python tools/mocap_overlay.py \
        --pose out/stage_runs/dropkick_source_pose.json --video media/dropkick_source.webm \
        --out media/thanos_mocap_stage1_dropkick.mp4 \
        --poster media/mocap_stage_poster.png
"""

import argparse
import json

import cv2
import numpy as np

# MediaPipe pose topology (33 landmarks), drawn as bone segments.
BONES = [
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8),
    (9, 10), (11, 12), (11, 13), (13, 15), (15, 17), (15, 19), (15, 21),
    (17, 19), (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24), (23, 25), (25, 27), (27, 29), (27, 31),
    (24, 26), (26, 28), (28, 30), (28, 32), (29, 31), (30, 32),
]

PANEL_W, PANEL_H = 640, 360
HEADER_H, FOOTER_H = 48, 34
FONT = cv2.FONT_HERSHEY_SIMPLEX


def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pose", required=True)
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--poster")
    ap.add_argument("--max-frames", type=int, default=0)
    ap.add_argument("--track", type=int, default=0)
    return ap.parse_args()


def pick_person(people, track=0):
    """Stay on the track the rig was built from (`pose_extract --track 0`).

    Falling back to the most visible person keeps the panel populated on frames
    where the subject track is missing, and the label shows which track was drawn.
    """
    if not people:
        return None
    for person in people:
        if person.get("track") == track:
            return person
    return max(people, key=lambda p: p.get("visibility_mean", 0.0))


def draw_pose(panel, person, colour_scale=1.0):
    pts = {}
    for mark in person.get("landmarks", []):
        x = int(round(mark["x"] * PANEL_W))
        y = int(round(mark["y"] * PANEL_H))
        if not (0 <= x < PANEL_W and 0 <= y < PANEL_H):
            pts[mark["name"]] = None
            continue
        pts[mark["name"]] = (x, y, float(mark.get("visibility", 1.0)))
    names = [m["name"] for m in person.get("landmarks", [])]
    for a, b in BONES:
        if a >= len(names) or b >= len(names):
            continue
        pa, pb = pts.get(names[a]), pts.get(names[b])
        if not pa or not pb:
            continue
        vis = min(pa[2], pb[2])
        if vis < 0.3:
            continue
        strength = min(1.0, max(0.0, (vis - 0.3) / 0.7)) * colour_scale
        colour = (int(60 * (1 - strength)), int(230 * strength + 40), int(255 * strength))
        cv2.line(panel, (pa[0], pa[1]), (pb[0], pb[1]), colour, 2, cv2.LINE_AA)
    for name, p in pts.items():
        if not p or p[2] < 0.4:
            continue
        cv2.circle(panel, (p[0], p[1]), 3, (255, 255, 255), -1, cv2.LINE_AA)


def label(img, text, org, scale=0.5, colour=(255, 255, 255), thickness=1):
    cv2.putText(img, text, org, FONT, scale, colour, thickness, cv2.LINE_AA)


def main():
    args = parse_args()
    data = json.load(open(args.pose))
    frames = data["frames"]
    if args.max_frames:
        frames = frames[: args.max_frames]
    fps = float(data.get("fps", 25))
    total = len(frames)

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        raise SystemExit("cannot open %s" % args.video)

    canvas_h = HEADER_H + PANEL_H + FOOTER_H
    writer = cv2.VideoWriter(args.out, cv2.VideoWriter_fourcc(*"mp4v"),
                             fps, (PANEL_W * 2, canvas_h))
    poster_frames = {1, total // 3, (2 * total) // 3, total - 1}
    posters = []

    for entry in frames:
        ok, frame = cap.read()
        if not ok:
            break
        src = cv2.resize(frame, (PANEL_W, PANEL_H), interpolation=cv2.INTER_AREA)
        right = np.full((PANEL_H, PANEL_W, 3), 24, np.uint8)

        person = pick_person(entry.get("people") or [], args.track)
        if person:
            draw_pose(right, person)

        canvas = np.full((canvas_h, PANEL_W * 2, 3), 18, np.uint8)
        canvas[HEADER_H:HEADER_H + PANEL_H, :PANEL_W] = src
        canvas[HEADER_H:HEADER_H + PANEL_H, PANEL_W:] = right

        idx = entry.get("index", 0)
        t = entry.get("time", idx / fps)
        label(canvas, "SOURCE  Dropkick - pro wrestling move (CC BY 3.0)",
              (12, 20), 0.44, (200, 200, 200))
        label(canvas, "CAPTURED MOTION  33 landmarks/frame",
              (PANEL_W + 12, 20), 0.44, (200, 200, 200))
        conf = person.get("visibility_mean", 0.0) if person else 0.0
        track = person.get("track", "-") if person else "-"
        label(canvas, "track %s   visibility %.2f" % (track, conf),
              (PANEL_W + 12, 40), 0.4, (150, 210, 150))

        label(canvas, "frame %d/%d   t=%.2fs   %.0f fps" % (idx + 1, total, t, fps),
              (12, canvas_h - 12), 0.44, (190, 190, 190))
        label(canvas, "Blender/MediaPipe pose_landmarker_heavy - stage 1 of 2",
              (PANEL_W // 2, canvas_h - 12), 0.4, (140, 140, 140))
        bar_w = int((PANEL_W * 2 - 24) * (idx + 1) / total)
        cv2.rectangle(canvas, (12, canvas_h - 6), (12 + bar_w, canvas_h - 3),
                      (80, 170, 255), -1)

        writer.write(canvas)
        if idx in poster_frames:
            posters.append(canvas.copy())

    writer.release()
    cap.release()
    print("WROTE", args.out, "frames", len(posters) and total)

    if args.poster and posters:
        cols = 2
        rows = (len(posters) + cols - 1) // cols
        h, w = posters[0].shape[:2]
        sheet = np.full((h * rows, w * cols, 3), 18, np.uint8)
        for i, img in enumerate(posters):
            r, c = divmod(i, cols)
            sheet[r * h:(r + 1) * h, c * w:(c + 1) * w] = img
        cv2.imwrite(args.poster, sheet)
        print("WROTE", args.poster)


main()
