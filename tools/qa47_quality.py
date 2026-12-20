"""Animation-quality metrics on the delivered GLB, beyond the rig's four rows.

    blender -b --factory-startup --python /tmp/qa47_quality.py -- --glb PATH --out PATH

Reads joint world transforms only (no mesh evaluation), every frame:
  * contact + slide   - horizontal movement of a toe while it is on the floor
  * root travel       - per-frame hips displacement, and total horizontal span
  * smoothness        - per-bone angular step and step-to-step acceleration, worst and counts
  * loop closure      - joint-position delta between the first and last frame
  * motion coverage   - how much of the skeleton actually moves over the clip
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--glb", default="out/mocap52/fused52/cam2_cam3_fused_52.glb")
ap.add_argument("--out", default="/tmp/qa47_quality.json")
A = ap.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.ops.import_scene.gltf(filepath=os.path.abspath(A.glb))
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
act = arm.animation_data.action
f0, f1 = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
bones = [b.name for b in arm.data.bones]
print("frames %d..%d bones %d" % (f0, f1, len(bones)), flush=True)

pos, quat = [], []
for f in range(f0, f1 + 1):
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()
    P, Q = {}, {}
    for n in bones:
        m = arm.matrix_world @ arm.pose.bones[n].matrix
        P[n] = tuple(m.translation)
        Q[n] = m.to_quaternion()
    pos.append(P)
    quat.append(Q)

names = bones
P = {n: np.array([pos[i][n] for i in range(len(pos))], dtype=np.float64) for n in names}


def qang(a, b):
    d = abs(float(np.clip(a.dot(b), -1.0, 1.0)))
    return 2.0 * math.degrees(math.acos(d))


# ---- contact and slide: toe within 20 mm of its own standing height is "on the floor"
slide = {}
for side in ("L", "R"):
    toe = P["DEF-toe." + side]
    z0 = float(np.percentile(toe[:, 2], 10))
    contact = np.abs(toe[:, 2] - z0) < 0.02
    d = np.linalg.norm(np.diff(toe[:, [0, 1]], axis=0), axis=1) * 1000.0
    both = contact[1:] & contact[:-1]
    vals = d[both]
    slide[side] = dict(contact_frames=int(contact.sum()), contact_pct=round(100.0 * contact.mean(), 1),
                       slide_mm_per_frame_mean=round(float(vals.mean()), 2) if len(vals) else None,
                       slide_mm_per_frame_p95=round(float(np.percentile(vals, 95)), 2) if len(vals) else None,
                       slide_mm_per_frame_max=round(float(vals.max()), 2) if len(vals) else None)

# ---- root
hips = P["DEF-hips"]
d_hips = np.linalg.norm(np.diff(hips[:, [0, 1]], axis=0), axis=1) * 1000.0
root = dict(hips_z_min=round(float(hips[:, 2].min()), 4), hips_z_max=round(float(hips[:, 2].max()), 4),
            travel_mm_per_frame_mean=round(float(d_hips.mean()), 2),
            travel_mm_per_frame_max=round(float(d_hips.max()), 2),
            xz_span_x=round(float(np.ptp(hips[:, 0])), 3), xz_span_y=round(float(np.ptp(hips[:, 1])), 3))

# ---- smoothness
steps, accs = [], []
for i in range(1, len(quat)):
    for n in names:
        steps.append((qang(quat[i - 1][n], quat[i][n]), n, i + f0 - 1))
steps.sort(reverse=True)
for i in range(2, len(quat)):
    for n in names:
        a = qang(quat[i - 2][n], quat[i - 1][n])
        b = qang(quat[i - 1][n], quat[i][n])
        accs.append((abs(b - a), n, i + f0 - 2))
accs.sort(reverse=True)
over10 = sum(1 for s in steps if s[0] > 10.0)
over5 = sum(1 for s in steps if s[0] > 5.0)
smooth = dict(bone_frames=int(len(steps)), worst_step=[[round(s[0], 2), s[1], s[2]] for s in steps[:5]],
              steps_over_10=over10, steps_over_5=over5,
              pct_over_5=round(100.0 * over5 / len(steps), 3),
              worst_accel=[[round(a[0], 2), a[1], a[2]] for a in accs[:5]])

# ---- loop closure and coverage
first, last = 0, len(pos) - 1
loop = sorted(((float(np.linalg.norm(np.array(pos[last][n]) - np.array(pos[first][n])) * 1000.0), n)
               for n in names), reverse=True)
span = {n: round(float(np.linalg.norm(np.ptp(P[n], axis=0))), 4) for n in names}
still = [n for n, s in span.items() if s < 0.005]

out = dict(glb=os.path.abspath(A.glb), range=[f0, f1], fps=30, bones=len(names),
           slide=slide, root=root, smoothness=smooth,
           loop_closure_mm=[[round(l[0], 2), l[1]] for l in loop[:5]],
           moved_joints=len(names) - len(still), still_joints=still,
           largest_path_m=[[v, k] for k, v in sorted(span.items(), key=lambda kv: -kv[1])[:5]])
with open(A.out, "w") as fh:
    json.dump(out, fh, indent=1)
print(json.dumps(out, indent=1), flush=True)
print("WROTE", os.path.abspath(A.out), flush=True)
