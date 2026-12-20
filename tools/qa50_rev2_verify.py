"""Quality's independent re-measure of rev 2's row 2 and row 5 numbers, from the delivered GLB.

    blender -b --factory-startup --python /tmp/qa50_verify.py

No use of `tools/check_fused52_acceptance.py`: the same quantities are recomputed here so the
resubmission is graded on a second implementation.
"""

import json
import math

import bpy
import numpy as np

GLB = "/home/zero/Public/Project_mocap-killer/out/mocap52/fused52/cam2_cam3_fused_52.glb"
ANIMGRAPH = "/home/zero/O3DE/Projects/Test/Assets/Characters/Mocap52/fused52.animgraph"

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps = 30
bpy.ops.import_scene.gltf(filepath=GLB)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
act = arm.animation_data.action
first, last = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
bones = [b.name for b in arm.data.bones]
print("ACTION", act.name, first, last, "bones", len(bones), flush=True)

mats, pos = [], []
for f in range(first, last + 1):
    sc.frame_set(f)
    bpy.context.view_layer.update()
    mats.append([np.array((arm.matrix_world @ arm.pose.bones[n].matrix).to_3x3().normalized())
                 for n in bones])
    pos.append([np.array((arm.matrix_world @ arm.pose.bones[n].matrix).translation) for n in bones])
    if f % 200 == 0:
        print("  frame", f, flush=True)

mats = np.array(mats)
pos = np.array(pos)
frames = list(range(first, last + 1))

# --- row 2: per-frame joint rotation step
steps = []
for i in range(len(frames) - 1):
    for j, n in enumerate(bones):
        d = float(np.trace(mats[i][j].T @ mats[i + 1][j]))
        steps.append((math.degrees(math.acos(float(np.clip((d - 1.0) / 2.0, -1.0, 1.0)))), n, frames[i], frames[i + 1]))
steps.sort(reverse=True)
ang = np.array([s[0] for s in steps])
print("\nROW2 bone_frames", len(steps), "= %d frames x %d bones" % (len(frames) - 1, len(bones)))
print("ROW2 worst %.2f deg on %s, step %d->%d" % steps[0])
print("ROW2 top8", [(round(s[0], 2), s[1], s[2], s[3]) for s in steps[:8]])
print("ROW2 over20 %d  over45 %d  over90 %d" % ((ang > 20).sum(), (ang > 45).sum(), (ang > 90).sum()))
print("ROW2 over10 %d" % (ang > 10).sum())

# --- toe-off burst around the worst step, per frame for DEF-foot.R
j = bones.index("DEF-foot.R")
burst = []
for i in range(steps[0][2] - 3, steps[0][2] + 3):
    if first <= i < last:
        d = float(np.trace(mats[i - first][j].T @ mats[i + 1 - first][j]))
        burst.append((i, i + 1, round(math.degrees(math.acos(float(np.clip((d - 1) / 2, -1, 1)))), 1)))
print("ROW2 burst DEF-foot.R", burst)

# --- row 5: wrap delta and the clip's own motion scale
disp = np.linalg.norm(pos[1:] - pos[:-1], axis=2) * 1000.0
normal_mm = float(disp.max())
i_norm = np.unravel_index(int(np.argmax(disp)), disp.shape)
wrap = np.linalg.norm(pos[-1] - pos[0], axis=1) * 1000.0
iw = int(np.argmax(wrap))
print("\nROW5 wrap worst %.1f mm on %s" % (wrap[iw], bones[iw]))
print("ROW5 core", {n: round(float(wrap[bones.index(n)]), 1) for n in
                    ("DEF-hips", "DEF-spine.003", "DEF-head", "DEF-foot.L", "DEF-foot.R",
                     "DEF-hand.L", "DEF-hand.R") if n in bones})
print("ROW5 normal scale %.1f mm at %s, frame %d->%d"
      % (normal_mm, bones[i_norm[1]], frames[i_norm[0]], frames[i_norm[0] + 1]))
print("ROW5 wrap/normal %.2fx" % (wrap[iw] / normal_mm))

src = open(ANIMGRAPH).read()
import re
m = re.search(r'field="loop" value="(true|false)"', src)
print("ROW5 graph loop setting:", m.group(1) if m else "NOT FOUND")

# --- hips travel for context
hips = pos[:, bones.index("DEF-hips")]
travel = np.linalg.norm(np.diff(hips[:, [0, 2]], axis=0), axis=1) * 1000.0
print("ROOT hips xz travel mean %.2f max %.2f mm/frame" % (travel.mean(), travel.max()))

json.dump(dict(worst_step=steps[0], over20=int((ang > 20).sum()), over45=int((ang > 45).sum()),
               over90=int((ang > 90).sum()), bone_frames=len(steps),
               wrap_mm={n: float(v) for n, v in zip(bones, wrap)}, normal_mm=normal_mm,
               burst=burst, top8=[[round(s[0], 2), s[1], s[2], s[3]] for s in steps[:8]]),
          open("/home/zero/Public/Project_mocap-killer/media/o3de_fused52/qa50_rev2_verify.json", "w"), indent=1)
print("DONE")
