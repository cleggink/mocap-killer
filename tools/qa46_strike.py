"""Locate the performance phases inside the 1083-frame clip, from the pose data itself.

    blender -b --factory-startup --python /tmp/qa46_strike.py -- --glb PATH --out PATH

Per frame (every 3rd frame, 1..1083): torso axis (DEF-hips -> DEF-chest) angle from vertical,
both ankle heights, both toe heights, and the horizontal spread of the bone origins. The strike
is the frame where the torso is furthest from vertical, i.e. the body is carried horizontally.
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
ap.add_argument("--step", type=int, default=3)
ap.add_argument("--out", default="/tmp/qa46_strike.json")
A = ap.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.ops.import_scene.gltf(filepath=os.path.abspath(A.glb))
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
act = arm.animation_data.action
f0, f1 = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
names = [b.name for b in arm.data.bones]
print("bones", len(names), "frames", f0, f1, flush=True)
want = ["DEF-hips", "DEF-spine.001", "DEF-spine.002", "DEF-spine.003", "DEF-neck", "DEF-head",
        "DEF-foot.L", "DEF-foot.R", "DEF-toe.L", "DEF-toe.R", "DEF-shin.L", "DEF-shin.R",
        "DEF-hand.L", "DEF-hand.R"]
have = [n for n in want if n in names]
print("using", have, flush=True)

rows = []
for f in range(f0, f1 + 1, A.step):
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()
    p = {n: np.array((arm.matrix_world @ arm.pose.bones[n].matrix).translation, dtype=np.float64)
         for n in have}
    # torso axis: hips -> chest, in world metres
    v = p["DEF-spine.003"] - p["DEF-hips"]
    horiz = math.hypot(v[0], v[1])
    tilt = math.degrees(math.atan2(horiz, v[2])) if v[2] or horiz else 0.0
    allp = np.array([p[n] for n in have])
    rows.append(dict(
        f=f,
        tilt=round(tilt, 2),
        hips_z=round(float(p["DEF-hips"][2]), 4),
        chest_z=round(float(p["DEF-spine.003"][2]), 4),
        foot_l_z=round(float(p["DEF-foot.L"][2]), 4),
        foot_r_z=round(float(p["DEF-foot.R"][2]), 4),
        toe_l_z=round(float(p["DEF-toe.L"][2]), 4),
        toe_r_z=round(float(p["DEF-toe.R"][2]), 4),
        hand_l_z=round(float(p["DEF-hand.L"][2]), 4),
        hand_r_z=round(float(p["DEF-hand.R"][2]), 4),
        spread=round(float(np.ptp(allp[:, 0]) + np.ptp(allp[:, 1])), 4),
        x_span=round(float(np.ptp(allp[:, 0])), 4),
        y_span=round(float(np.ptp(allp[:, 1])), 4),
        z_span=round(float(np.ptp(allp[:, 2])), 4),
    ))

by_tilt = sorted(rows, key=lambda r: -r["tilt"])
strike = by_tilt[0]
# group the sampled frames whose tilt is within 5 deg of the peak: the strike window
win = [r["f"] for r in rows if r["tilt"] >= strike["tilt"] - 5.0]
out = dict(glb=os.path.abspath(A.glb), range=[f0, f1], step=A.step,
           peak_tilt=strike, peak_frame=strike["f"],
           window_frames=[min(win), max(win)], window_count=len(win),
           top_tilt=[[r["f"], r["tilt"]] for r in by_tilt[:12]],
           per_frame=rows)
with open(A.out, "w") as fh:
    json.dump(out, fh, indent=1)
print("PEAK tilt %.2f deg at frame %d" % (strike["tilt"], strike["f"]), flush=True)
print(json.dumps(strike, indent=1), flush=True)
print("window %s (%d sampled frames)" % ([min(win), max(win)], len(win)), flush=True)
print("WROTE", os.path.abspath(A.out), flush=True)
