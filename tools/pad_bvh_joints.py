"""Give a short BVH take the joints the 52-bone rig needs, by grafting a reference rest.

A take out of the RGB MoCap exporter carries the 21-joint Mixamo *body* skeleton
(`Hips`, `Spine`..`Head`, arms, legs, feet) and no fingers. `mocap52.transfer` needs a
source joint for **every** rig bone (`TARGET_TO_SOURCE`), so `bvh_bake_action.py` stops
with

    KeyError: "no source joint for rig bone 'DEF-f_index.01.L'"

Grafting the missing subtrees from a full 65-joint Mixamo BVH solves it without touching
the take: each missing joint is copied from the reference with its **rest offset** and
**parent**, and its rotation channels are added as zeros, i.e. the finger sits in the
reference's straight rest pose for the whole clip and the hand (which the take does
carry) drives it. No motion of the take is altered, and no joint the take already has
moves in the hierarchy.

    python3 tools/pad_bvh_joints.py \
        --in "<take>.bvh" --ref "<full mixamo>.bvh" --out /tmp/take_padded.bvh

Prints which joints were grafted and the frame count before/after (they must match).
"""

from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mocap52  # noqa: E402  (TARGET_TO_SOURCE is the single list of what the rig reads)


def parse(path):
    """Return (joints, frames, frame_time, rows) for a plain BVH."""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()

    # Block stack: a joint index, or None for an `End Site` block (unnamed, no channels).
    # `pending` is the joint named by the last ROOT/JOINT line, waiting for its `{`.
    joints, blocks, pending = [], [], None
    for raw in lines:
        s = raw.strip()
        if s == "MOTION":
            break
        if not s:
            continue
        head = s.split()[0]
        if head in ("ROOT", "JOINT"):
            pending = dict(name=s.split()[1], parent=-1, offset=[0.0, 0.0, 0.0],
                           channels=[], index=len(joints))
            joints.append(pending)
        elif s.startswith("End Site"):
            pending = None
        elif s == "{":
            if pending is not None:
                pending["parent"] = next((b for b in reversed(blocks) if b is not None), -1)
            blocks.append(pending["index"] if pending is not None else None)
            pending = None
        elif s == "}":
            blocks.pop()
            pending = None
        elif s.startswith("OFFSET") or s.startswith("CHANNELS"):
            cur = joints[blocks[-1]] if blocks and blocks[-1] is not None else None
            if cur is not None:
                if s.startswith("OFFSET"):
                    cur["offset"] = [float(v) for v in s.split()[1:4]]
                else:
                    cur["channels"] = s.split()[2:]

    start = next(i for i, l in enumerate(lines) if l.strip() == "MOTION")
    frames = int(lines[start + 1].split(":")[1])
    frame_time = float(lines[start + 2].split(":")[1])
    width = sum(len(j["channels"]) for j in joints)
    rows = []
    for line in lines[start + 3:start + 3 + frames]:
        vals = line.split()
        if len(vals) != width:
            raise SystemExit("row width %d != %d in %s" % (len(vals), width, path))
        rows.append(vals)
    if len(rows) != frames:
        raise SystemExit("%s: header says %d frames, found %d" % (path, frames, len(rows)))
    return joints, frames, frame_time, rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--ref", required=True, help="a full-skeleton Mixamo BVH (65 joints)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--need", default="", help="extra joint names to graft, comma separated")
    ap.add_argument("--scale", type=float, default=1.0,
                    help="unit factor for offsets and position channels (0.01 = cm -> m)")
    args = ap.parse_args()

    src_joints, frames, frame_time, rows = parse(args.src)
    ref_joints, _, _, ref_rows = parse(args.ref)
    have = {j["name"] for j in src_joints}
    wanted = set(mocap52.TARGET_TO_SOURCE.values()) | {n for n in args.need.split(",") if n}

    # A missing joint whose parent is missing too is grafted as well; walk each wanted
    # joint up the reference hierarchy so no grafted joint hangs off a joint that is not
    # in the output.
    ref_by_name = {j["name"]: j for j in ref_joints}
    graft = set()
    for name in wanted:
        if name in have or name not in ref_by_name:
            continue
        j = ref_by_name[name]
        # Walk up the reference chain only as far as the take already carries a joint:
        # the ancestors it has (Shoulder, Arm, Spine...) must not be duplicated.
        while j["parent"] >= 0 and j["name"] not in have:
            graft.add(j["name"])
            j = ref_joints[j["parent"]]
    if not graft:
        print("nothing to graft: the take already has every joint the rig reads")
        return

    # Build the output skeleton: the take's joints in its own order, then each grafted
    # joint directly after its parent (reference offsets and channel order, zero rows).
    out = [dict(name=j["name"], parent=-1 if j["parent"] < 0 else j["parent"],
                offset=list(j["offset"]), channels=list(j["channels"]),
                src_index=j["index"]) for j in src_joints]
    # grafted joints, repeated until every one has its parent present
    pending = [ref_by_name[n] for n in graft]
    added = 0
    while pending:
        progressed = False
        for rj in list(pending):
            pname = ref_joints[rj["parent"]]["name"] if rj["parent"] >= 0 else None
            parent_idx = next((k for k, o in enumerate(out) if o["name"] == pname), None)
            if pname is not None and parent_idx is None:
                continue
            out.append(dict(name=rj["name"], parent=parent_idx if parent_idx is not None else -1,
                            offset=list(rj["offset"]), channels=list(rj["channels"]),
                            src_index=None))
            pending.remove(rj)
            added += 1
            progressed = True
        if not progressed:
            raise SystemExit("graft ordering stuck on %s" % [j["name"] for j in pending])

    # Motion: a take row spreads over the take's joints in place; grafted joints get zeros.
    src_offsets, acc = {}, 0
    for j in src_joints:
        src_offsets[j["index"]] = acc
        acc += len(j["channels"])

    lines = ["HIERARCHY"]
    depth = {}

    def emit(idx, level):
        j = out[idx]
        depth[idx] = level
        tag = "ROOT" if j["parent"] < 0 else "JOINT"
        lines.append("%s%s %s" % ("\t" * level, tag, j["name"]))
        lines.append("%s{" % ("\t" * level))
        lines.append("%s\tOFFSET %.6f %.6f %.6f"
                     % (("\t" * level,) + tuple(v * args.scale for v in j["offset"])))
        if j["channels"]:
            lines.append("%s\tCHANNELS %d %s"
                         % ("\t" * level, len(j["channels"]), " ".join(j["channels"])))
        for k, child in enumerate(out):
            if child["parent"] == idx:
                emit(k, level + 1)
        lines.append("%s}" % ("\t" * level))

    for k in range(len(out)):
        if out[k]["parent"] < 0:
            emit(k, 0)

    lines += ["MOTION", "Frames: %d" % frames, "Frame Time: %.7f" % frame_time]
    for row in rows:
        vals = []
        for j in out:
            n = len(j["channels"])
            if j["src_index"] is None:
                vals += ["0.000000"] * n
            else:
                a = src_offsets[j["src_index"]]
                chunk = row[a:a + n]
                if args.scale != 1.0:
                    chunk = [str(float(v) * args.scale) if c.endswith("position") else v
                             for v, c in zip(chunk, j["channels"])]
                vals += chunk
        lines.append(" ".join(vals))

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print("grafted %d joints: %s" % (added, ", ".join(sorted(graft))))
    print("joints %d -> %d, frames %d, fps %.3f"
          % (len(src_joints), len(out), frames, 1.0 / frame_time))
    print("wrote", os.path.abspath(args.out))


if __name__ == "__main__":
    main()
