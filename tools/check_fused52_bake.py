"""Rigging's check on the fused 52-bone take before the engine build.

    blender -b --factory-startup --python tools/check_fused52_bake.py -- \
        [--bvh out/mocap_delivery/cam2_cam3_fused_52/fused_motion.bvh] \
        [--json out/mocap52/fused52/rig_check.json]

Measured, not asserted from the delivery's own `verification.json`:

  * the transfer's own metrics -- every rig bone's direction against the source joint,
    and the pelvis/chest facing, which is what the earlier wrong-basis transfer broke;
  * finger motion -- per-bone local rotation over the take and the largest single-frame
    step, from the world rotations the transfer actually produced;
  * root travel and foot clearance, i.e. does the character stay on the floor;
  * the exported GLB, re-imported, so the engine asset is checked as a file rather than
    as the in-memory scene it came from.
"""

import json
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402
import mocap52                                                     # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def opt(flag, default):
    return argv[argv.index(flag) + 1] if flag in argv else default


BVH = opt("--bvh", "out/mocap_delivery/cam2_cam3_fused_52/fused_motion.bvh")
GLB = opt("--glb", "")
OUT = opt("--json", "out/mocap52/fused52/rig_check.json")

take = mocap52.read_bvh(BVH)
B.clean_scene()
bpy.context.scene.render.fps = int(round(take["fps"]))
arm, mesh = B.load_rig(B.CATALOG)
rig = B.rig_arrays(arm)
res = mocap52.transfer(take, rig, roll=1.0, twist_base=True, verbose=True)

names = rig["names"]
parents = list(rig["parents"])
F = res["frames"]
rot = res["rot"]          # (F, J, 3, 3) world


def q_angle(a, b):
    """Angle of the relative rotation a^T b, in degrees."""
    d = np.trace(np.swapaxes(a, -1, -2) @ b)
    return float(np.degrees(np.arccos(np.clip((d - 1.0) / 2.0, -1.0, 1.0))))


fingers = [j for j, n in enumerate(names) if n.startswith(("DEF-f_", "DEF-thumb"))]
finger_rows = {}
for j in fingers:
    p = parents[j]
    steps = [q_angle(rot[t - 1, p].T @ rot[t - 1, j], rot[t, p].T @ rot[t, j])
             for t in range(1, F)]
    spans = [q_angle(rot[0, p].T @ rot[0, j], rot[t, p].T @ rot[t, j]) for t in range(F)]
    finger_rows[names[j]] = dict(max_local_deg=round(max(spans), 2),
                                 max_step_deg=round(max(steps), 3),
                                 step_frame=int(np.argmax(steps)) + 2)

root = int(np.flatnonzero(np.asarray(parents) < 0)[0])
hips_z = res["head"][:, root, 2]
feet = [j for j, n in enumerate(names) if n in ("DEF-foot.L", "DEF-foot.R", "DEF-toe.L", "DEF-toe.R")]
foot_z = res["head"][:, feet, 2]

payload = dict(
    bvh=os.path.abspath(BVH), frames=F, fps=res["fps"], bones=len(names),
    stature_ratio=round(res["ratio"], 5),
    metrics=res["metrics"],
    root_z=dict(min=round(float(hips_z.min()), 4), max=round(float(hips_z.max()), 4)),
    foot_z_min=round(float(foot_z.min()), 4),
    fingers=dict(count=len(fingers),
                 all_moving=all(r["max_local_deg"] > 1.0 for r in finger_rows.values()),
                 max_local_deg=max(r["max_local_deg"] for r in finger_rows.values()),
                 min_local_deg=min(r["max_local_deg"] for r in finger_rows.values()),
                 worst_step_deg=max(r["max_step_deg"] for r in finger_rows.values()),
                 per_bone=finger_rows),
)
print("CHECK", json.dumps({k: v for k, v in payload.items() if k != "fingers"}), flush=True)
print("CHECK fingers", json.dumps({k: v for k, v in payload["fingers"].items() if k != "per_bone"}),
      flush=True)

if GLB:
    B.clean_scene()
    bpy.ops.import_scene.gltf(filepath=GLB)
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    a = arms[0]
    acts = [x for x in bpy.data.actions]
    payload["glb"] = dict(
        file=os.path.abspath(GLB), bytes=os.path.getsize(GLB),
        armatures=len(arms), bones=len(a.data.bones),
        actions=[dict(name=x.name, frame_range=[round(v, 2) for v in x.frame_range],
                      fcurves=len(x.fcurves) if hasattr(x, "fcurves") else None) for x in acts],
        scene_fps=bpy.context.scene.render.fps,
        object_scale=[round(v, 4) for v in a.scale],
        mesh_verts=sum(len(o.data.vertices) for o in bpy.data.objects if o.type == "MESH"),
    )
    print("CHECK glb", json.dumps(payload["glb"]), flush=True)

os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)
with open(OUT, "w") as fh:
    json.dump(payload, fh, indent=1, default=float)
print("WROTE", OUT, flush=True)
