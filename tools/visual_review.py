#!/usr/bin/env python3
"""Visual fidelity review: delivered mocap beside the footage it was solved from.

This is the *visual* half of QA. `acceptance_gate.py` answers "are the numbers
plausible"; this answers "is it the same move" - the delivered 52-joint skeleton
is drawn at the same wall-clock time as the source frame, in three fixed views,
so pose, timing, facing, ground contact and root travel can be seen rather than
inferred.

    .venv-pose/bin/python tools/visual_review.py \
        --bvh out/mocap_delivery/flowhmr_dropkick.bvh \
        --video media/dropkick_source.webm \
        --label "FlowHMR (static camera)" \
        --sheet out/qa_visual/flowhmr_sheet.png \
        --movie out/qa_visual/flowhmr_review.mp4

Panels, left to right:

    SOURCE      the footage at the same t (50 fps source, 30 fps solve)
    FRONT       skeleton, orthographic, root translation removed (X-Y)
    SIDE        skeleton, orthographic, root translation removed (Z-Y)
    TOP         world root path at a fixed scale, so drift shows on screen

FRONT and SIDE are centred on the pelvis *horizontally only*: height stays
world-absolute, so a body that floats or sinks is visible as such. The TOP panel
keeps the world origin fixed and never re-centres - that is the point of it.
"""

from __future__ import annotations

import argparse
import math
import re
import sys

import cv2
import numpy as np

PANEL_W, PANEL_H = 400, 300
HEADER_H, FOOTER_H = 40, 30
FONT = cv2.FONT_HERSHEY_SIMPLEX

LEFT = (120, 200, 120)
RIGHT = (230, 170, 110)
SPINE = (235, 235, 235)
HEAD = (90, 170, 255)
GROUND = (110, 110, 110)
SKIP = re.compile(r"(?:Thumb|Index|Middle|Ring|Pinky)")


# ------------------------------------------------------------------------ BVH parse
class Joint:
    __slots__ = ("name", "parent", "offset", "channels", "index", "body_depth")

    def __init__(self, name, parent, channels):
        self.name = name
        self.parent = parent
        self.channels = channels
        self.offset = np.zeros(3)
        self.index = None
        self.body_depth = None


def parse_bvh(path):
    """Brace-depth tokenizer: every joint owns exactly one {...} body."""
    tokens = re.findall(r"[^\s{}]+|[{}]", open(path, "r", errors="replace").read())
    joints, stack, i, depth, pending = [], [], 0, 0, None
    while i < len(tokens):
        tok = tokens[i]
        if tok == "End" and tokens[i + 1] == "Site":
            # Skip the whole `End Site { OFFSET ... }` body. Its OFFSET is the length of
            # the bone that ends there, not a position for the joint owning the site; read
            # as one it overwrites that joint's own OFFSET, which put every leaf joint
            # (a finger tip, a foot with no toe child) at the wrong place.
            end = tokens.index("{", i + 2) if "{" in tokens[i + 2:] else None
            if end is None:
                i += 2
                continue
            depth_seen, k = 0, end
            while k < len(tokens):
                if tokens[k] == "{":
                    depth_seen += 1
                elif tokens[k] == "}":
                    depth_seen -= 1
                    if depth_seen == 0:
                        break
                k += 1
            i = k + 1
            continue
        if tok in ("ROOT", "JOINT"):
            pending = Joint(tokens[i + 1], stack[-1] if stack else None, [])
            pending.index = len(joints)
            joints.append(pending)
            i += 2
            continue
        if tok == "{":
            # `End Site { }` opens a brace with no joint: it must not pop the
            # owning joint, so a joint is scoped to the depth of its own body.
            depth += 1
            if pending is not None:
                pending.body_depth = depth
                stack.append(pending)
                pending = None
            i += 1
            continue
        if tok == "}":
            if stack and stack[-1].body_depth == depth:
                stack.pop()
            depth = max(0, depth - 1)
            i += 1
            continue
        if tok == "OFFSET" and stack:
            stack[-1].offset = np.array([float(tokens[i + k + 1]) for k in range(3)])
            i += 4
            continue
        if tok == "CHANNELS" and stack:
            count = int(tokens[i + 1])
            stack[-1].channels = tokens[i + 2:i + 2 + count]
            i += 2 + count
            continue
        i += 1

    text = open(path, "r", errors="replace").read()
    header = text.find("MOTION")
    frames = int(re.search(r"Frames:\s*(\d+)", text).group(1))
    frame_time = float(re.search(r"Frame Time:\s*([0-9.eE+-]+)", text).group(1))
    rows = []
    for line in text[header:].splitlines()[1:]:
        parts = line.split()
        if len(parts) < 3:
            continue
        try:
            rows.append([float(v) for v in parts])
        except ValueError:
            continue
    if len(rows) != frames:
        raise SystemExit("%s declares %d frames, holds %d" % (path, frames, len(rows)))
    return joints, rows, frame_time


def rot_axis(axis, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    if axis == "X":
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis == "Y":
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def fk(joints, row):
    """Forward kinematics for one frame -> {name: (position, rotation)}."""
    out, cursor = {}, 0
    for joint in joints:
        pos_delta, rot = np.zeros(3), np.eye(3)
        for chan in joint.channels:
            value = row[cursor]
            cursor += 1
            if chan.endswith("position"):
                pos_delta["XYZ".index(chan[0])] = value
            else:
                rot = rot @ rot_axis(chan[0], value)
        if joint.parent is None:
            world_pos = pos_delta
            world_rot = rot
        else:
            parent_pos, parent_rot = out[joint.parent.name]
            world_pos = parent_pos + parent_rot @ joint.offset
            world_rot = parent_rot @ rot
        out[joint.name] = (world_pos + (pos_delta if joint.parent is not None else 0), world_rot)
    return out


# ------------------------------------------------------------------------- drawing
def new_panel():
    img = np.full((PANEL_H, PANEL_W, 3), 26, np.uint8)
    for x in range(0, PANEL_W, 40):
        cv2.line(img, (x, 0), (x, PANEL_H), (36, 36, 36), 1)
    for y in range(0, PANEL_H, 40):
        cv2.line(img, (0, y), (PANEL_W, y), (36, 36, 36), 1)
    return img


def colour_for(name):
    if SKIP.search(name):
        return SPINE
    if name.startswith("Left"):
        return LEFT
    if name.startswith("Right"):
        return RIGHT
    if name in ("Head", "Neck"):
        return HEAD
    return SPINE


def draw_body(img, pose, joints, project, scale):
    for joint in joints:
        if joint.parent is None or SKIP.search(joint.name):
            continue
        a = project(pose[joint.name][0])
        b = project(pose[joint.parent.name][0])
        if a is None or b is None:
            continue
        thick = 3 if joint.name in ("Hips", "Spine", "Spine1", "Spine2",
                                    "LeftUpLeg", "RightUpLeg", "LeftLeg",
                                    "RightLeg") else 2
        cv2.line(img, a, b, colour_for(joint.name), thick, cv2.LINE_AA)
    for name in ("LeftHand", "RightHand", "LeftToeBase", "RightToeBase", "Head"):
        p = project(pose[name][0])
        if p:
            cv2.circle(img, p, 4 if name == "Head" else 3, colour_for(name), -1, cv2.LINE_AA)


def label(img, text, org, scale=0.38, colour=(205, 205, 205)):
    cv2.putText(img, text, org, FONT, scale, colour, 1, cv2.LINE_AA)


def fit_scale(height_m, margin=24):
    return (PANEL_H - 2 * margin) / height_m


def make_views(pose, root_name="Hips", height_m=2.35, yaw_deg=0.0):
    """Orthographic front/side projections, optionally with the root yaw removed.

    Root translation is dropped horizontally (the figure stays in frame) but not
    vertically, so a body that floats off the ground line still reads as floating.
    """
    rx, ry, rz = pose[root_name][0]
    c, sn = math.cos(math.radians(-yaw_deg)), math.sin(math.radians(-yaw_deg))

    def unspin(p):
        x, y, z = p[0] - rx, p[1], p[2] - rz
        return (c * x + sn * z, y, -sn * x + c * z)

    s = fit_scale(height_m)
    base = PANEL_H - 26

    def front(p):
        x, y, z = unspin(p)
        return (int(PANEL_W / 2 + s * x), int(base - s * y))

    def side(p):
        x, y, z = unspin(p)
        return (int(PANEL_W / 2 + s * z), int(base - s * y))

    return front, side, s, base


def top_panel(path_xz, current, centre, scale, extent):
    img = new_panel()
    def proj(x, z):
        return (int(PANEL_W / 2 + scale * (x - centre[0])),
                int(PANEL_H / 2 + scale * (z - centre[1])))
    pts = [proj(x, z) for x, z in path_xz]
    for a, b in zip(pts, pts[1:]):
        cv2.line(img, a, b, (70, 70, 90), 1, cv2.LINE_AA)
    cv2.circle(img, proj(*current), 5, (80, 200, 255), -1, cv2.LINE_AA)
    cv2.circle(img, proj(*path_xz[0]), 4, (110, 230, 110), 1, cv2.LINE_AA)
    cv2.circle(img, proj(*path_xz[-1]), 4, (110, 110, 230), 1, cv2.LINE_AA)
    label(img, "TOP: root path, fixed world origin", (10, 16), 0.4, (185, 185, 185))
    label(img, "%.1f m across" % extent, (10, PANEL_H - 10), 0.36, (150, 150, 150))
    label(img, "start", (proj(*path_xz[0])[0] + 6, proj(*path_xz[0])[1] - 6), 0.33, (110, 230, 110))
    return img


# --------------------------------------------------------------------------- stats
def unwrap(angles):
    out = [angles[0]]
    for a in angles[1:]:
        prev = out[-1]
        while a - prev > 180.0:
            a -= 360.0
        while a - prev < -180.0:
            a += 360.0
        out.append(a)
    return out


def frame_stats(joints, rows):
    poses = [fk(joints, row) for row in rows]
    yaws, root_y, foot_y, root_xz = [], [], [], []
    for pose in poses:
        r = pose["Hips"]
        yaws.append(math.degrees(math.atan2(r[1][0, 2], r[1][2, 2])))
        root_y.append(float(r[0][1]))
        foot_y.append(min(float(pose["LeftToeBase"][0][1]), float(pose["RightToeBase"][0][1]),
                          float(pose["LeftFoot"][0][1]), float(pose["RightFoot"][0][1])))
        root_xz.append((float(r[0][0]), float(r[0][2])))
    yaws = unwrap(yaws)
    run, travel = [0.0], []
    for a, b in zip(root_xz, root_xz[1:]):
        travel.append(math.dist(a, b))
        run.append(run[-1] + travel[-1])
    return {
        "poses": poses,
        "yaw": yaws,
        "root_y": root_y,
        "foot_y": foot_y,
        "root_xz": root_xz,
        "path": run,
        "yaw_end": yaws[-1] - yaws[0],
        "travel_mean": float(np.mean(travel)) if travel else 0.0,
        "travel_max": float(np.max(travel)) if travel else 0.0,
    }


def read_frames(video, count, times, fps_src):
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        raise SystemExit("cannot open %s" % video)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    wanted = []
    for t in times:
        idx = int(round(t * fps_src))
        idx = max(0, min(total - 1 if total else idx, idx))
        wanted.append(idx)
    grabbed, result = 0, {}
    for idx in sorted(set(wanted)):
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if ok:
            result[idx] = cv2.resize(frame, (PANEL_W, PANEL_H), interpolation=cv2.INTER_AREA)
    cap.release()
    return result, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bvh", required=True)
    ap.add_argument("--video", default="media/dropkick_source.webm")
    ap.add_argument("--label", default="")
    ap.add_argument("--sheet", default=None)
    ap.add_argument("--movie", default=None)
    ap.add_argument("--times", default="0.30,1.20,2.00,2.40,3.00,3.60,4.20,5.10")
    ap.add_argument("--fps-src", type=float, default=50.0)
    ap.add_argument("--height", type=float, default=2.35,
                    help="metres of world height the FRONT/SIDE panels show")
    ap.add_argument("--yaw-normalised", action="store_true",
                    help="remove the root yaw from the pose panels, so the limbs can "
                         "be compared to the footage whatever the root does")
    args = ap.parse_args()

    joints, rows, frame_time = parse_bvh(args.bvh)
    fps = 1.0 / frame_time
    stats = frame_stats(joints, rows)
    n = len(rows)
    print("bvh      : %s" % args.bvh)
    print("frames   : %d @ %.3f fps (%.3f s), %d joints"
          % (n, fps, n / fps, len(joints)))
    print("root y   : %.3f - %.3f m" % (min(stats["root_y"]), max(stats["root_y"])))
    print("lowest foot y: %.3f - %.3f m" % (min(stats["foot_y"]), max(stats["foot_y"])))
    print("root yaw : %.1f -> %.1f deg (swept %.1f)"
          % (stats["yaw"][0], stats["yaw"][-1], stats["yaw_end"]))
    print("travel   : %.1f / %.1f mm per frame mean/max"
          % (stats["travel_mean"] * 1000, stats["travel_max"] * 1000))
    print("path len : %.2f m, xz extent %.2f x %.2f m"
          % (stats["path"][-1],
             max(p[0] for p in stats["root_xz"]) - min(p[0] for p in stats["root_xz"]),
             max(p[1] for p in stats["root_xz"]) - min(p[1] for p in stats["root_xz"])))

    times = [float(t) for t in args.times.split(",") if t.strip()]
    frames, total_src = read_frames(args.video, n, times, args.fps_src)

    # fixed scale for the TOP panel: the whole path plus margin
    xs = [p[0] for p in stats["root_xz"]]
    zs = [p[1] for p in stats["root_xz"]]
    extent = max(max(xs) - min(xs), max(zs) - min(zs), 0.5)
    top_scale = (PANEL_W - 60) / (extent * 1.05)
    top_centre = ((max(xs) + min(xs)) / 2.0, (max(zs) + min(zs)) / 2.0)

    def compose(idx):
        pose = stats["poses"][idx]
        yaw_rel = stats["yaw"][idx] - stats["yaw"][0]
        front_proj, side_proj, s, base = make_views(
            pose, height_m=args.height,
            yaw_deg=yaw_rel if args.yaw_normalised else 0.0)
        src_idx = int(round((idx / fps) * args.fps_src))
        src = frames.get(src_idx)
        if src is None:
            src = np.full((PANEL_H, PANEL_W, 3), 18, np.uint8)

        front = new_panel()
        side = new_panel()
        cv2.line(front, (0, base), (PANEL_W, base), GROUND, 1)
        cv2.line(side, (0, base), (PANEL_W, base), GROUND, 1)
        draw_body(front, pose, joints, front_proj, s)
        draw_body(side, pose, joints, side_proj, s)
        top = top_panel(stats["root_xz"], stats["root_xz"][idx], top_centre,
                        top_scale, extent)

        canvas = np.full((HEADER_H + PANEL_H + FOOTER_H, PANEL_W * 4, 3), 18, np.uint8)
        canvas[HEADER_H:HEADER_H + PANEL_H, 0:PANEL_W] = src
        canvas[HEADER_H:HEADER_H + PANEL_H, PANEL_W:2 * PANEL_W] = front
        canvas[HEADER_H:HEADER_H + PANEL_H, 2 * PANEL_W:3 * PANEL_W] = side
        canvas[HEADER_H:HEADER_H + PANEL_H, 3 * PANEL_W:4 * PANEL_W] = top

        label(canvas, "SOURCE  t=%.2fs  (frame %d @ %.0f fps)"
              % (idx / fps, src_idx, args.fps_src), (10, 17), 0.42, (205, 205, 205))
        label(canvas, "DELIVERED  %s" % (args.label[:26] or "front"),
              (PANEL_W + 10, 17), 0.42, (205, 205, 205))
        label(canvas, "pose front" + ("  yaw removed" if args.yaw_normalised else ""),
              (PANEL_W + 160, 17), 0.4, (150, 150, 150))
        label(canvas, "pose side" + ("  yaw removed" if args.yaw_normalised else ""),
              (2 * PANEL_W + 10, 17), 0.42, (205, 205, 205))
        label(canvas, "top  (world, fixed)", (3 * PANEL_W + 10, 17), 0.42, (205, 205, 205))
        label(canvas, "frame %d/%d  t=%.2fs" % (idx + 1, n, idx / fps),
              (10, HEADER_H + PANEL_H + 20), 0.42, (195, 195, 195))
        label(canvas, "root y %.2f m   yaw %+.0f deg   low foot %.2f m"
              % (stats["root_y"][idx], stats["yaw"][idx] - stats["yaw"][0],
                 stats["foot_y"][idx]),
              (PANEL_W + 10, HEADER_H + PANEL_H + 20), 0.42, (150, 210, 150))
        label(canvas, "yaw swept so far %+.0f deg" % (stats["yaw"][idx] - stats["yaw"][0]),
              (2 * PANEL_W + 10, HEADER_H + PANEL_H + 20), 0.42, (150, 210, 150))
        label(canvas, "path %.2f m   step %.0f mm"
              % (stats["path"][idx],
                 (stats["travel_mean"] * 1000 if idx == 0 else
                  math.dist(stats["root_xz"][idx - 1], stats["root_xz"][idx]) * 1000)),
              (3 * PANEL_W + 10, HEADER_H + PANEL_H + 20), 0.42, (150, 210, 150))
        return canvas

    if args.sheet:
        tiles = [compose(min(n - 1, int(round(t * fps)))) for t in times]
        cols, gap = 2, 6
        rows_n = (len(tiles) + cols - 1) // cols
        h, w = tiles[0].shape[:2]
        sheet = np.full((rows_n * (h + gap), cols * (w + gap), 3), 12, np.uint8)
        for i, tile in enumerate(tiles):
            r, c = divmod(i, cols)
            sheet[r * (h + gap):r * (h + gap) + h, c * (w + gap):c * (w + gap) + w] = tile
        import os
        os.makedirs(os.path.dirname(args.sheet) or ".", exist_ok=True)
        cv2.imwrite(args.sheet, sheet)
        print("WROTE %s  (%d x %d)" % (args.sheet, sheet.shape[1], sheet.shape[0]))
        for t, tile in zip(times, tiles):
            still = args.sheet.rsplit(".", 1)[0] + "_t%05.2f.png" % t
            cv2.imwrite(still, tile)
        print("WROTE %d stills beside it" % len(tiles))

    if args.movie:
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        h = HEADER_H + PANEL_H + FOOTER_H
        writer = cv2.VideoWriter(args.movie, fourcc, fps, (PANEL_W * 4, h))
        for idx in range(n):
            writer.write(compose(idx))
        writer.release()
        print("WROTE %s" % args.movie)


if __name__ == "__main__":
    sys.exit(main())
