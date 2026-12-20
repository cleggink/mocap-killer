"""Which euler convention reproduces Blender's BVH reading? Angles are channel-ordered."""
import sys

import bpy
import numpy as np

sys.path.insert(0, "tools")
import mocap52

BVH = "/home/zero/Public/asset-catalog/Motion/Combat_Vol2/Mixamo/Block.bvh"
take = mocap52.read_bvh(BVH)
names, rows, parents, offsets = take["names"], take["rows"], take["parents"], take["offsets"]


def axis_rot(k, a):
    s, c = np.sin(a), np.cos(a)
    if k == 0:
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if k == 1:
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def local(order, values, mode):
    """values[i] belongs to order[i] -- the channel order is the only correct reading."""
    m = np.eye(3)
    for i, ch in enumerate(order):
        r = axis_rot({"X": 0, "Y": 1, "Z": 2}[ch], values[i])
        m = m @ r if mode == "A" else r @ m
    return m


def fk(mode):
    frames = rows.shape[0]
    J = len(names)
    head = np.zeros((frames, J, 3))
    for t in range(frames):
        row = rows[t]
        rot = np.zeros((J, 3, 3))
        for j in range(J):
            m = local(take["orders"][j], np.radians(row[3 * j + 3:3 * j + 6]), mode)
            p = parents[j]
            if p < 0:
                rot[j] = m
                head[t, j] = row[0:3]
            else:
                rot[j] = rot[p] @ m
                head[t, j] = head[t, p] + rot[p] @ offsets[j]
    return head


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False,
                        rotate_mode="NATIVE", axis_forward="-Z", axis_up="Y")
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
common = [n for n in names if n in arm.pose.bones]

for mode in ("A", "B"):
    head = fk(mode)
    per = []
    for f in (1, 26, 52, 78, 104):
        bpy.context.scene.frame_set(f)
        bpy.context.view_layer.update()
        nat = np.array([tuple(arm.matrix_world @ arm.pose.bones[n].head) for n in common])
        mine = np.array([tuple(head[f - 1, names.index(n)]) for n in common])
        da = np.linalg.norm(nat[:, None] - nat[None], axis=-1)
        db = np.linalg.norm(mine[:, None] - mine[None], axis=-1)
        per.append(round(float(np.abs(da - db).max()), 6))
    print("PROBE mode %s worst %.6f per-frame %s" % (mode, max(per), per), flush=True)
