"""Roll visibility: how many millimetres does a wrong roll cost on each bone's region?

    blender -b out/mocap52/fbx_bake_roll_arms_legs/block_character_baked_action.blend \
        --python tools/audit_roll_visibility.py [-- --angles 180,90,10 --top 14]

The correction under test rotates each bone about its own axis, so its only visible effect is
on the mesh that bone owns. A capsule is a surface of revolution: rolling it by any angle
changes nothing and the eye cannot see an error there. A palm, a chest plate or a joint ball
with a seam is asymmetric, so the same angle is obvious. This measures that difference
instead of arguing about it: the vertices a bone owns (weight >= WMIN) are taken into the
bone's rest frame, turned about the bone axis, and each turned point's distance to the
nearest actual surface point is reported. That distance *is* the visible change, in mm.

Then, for each named joint, it prints which bones own the vertices in the joint band, i.e.
where a roll difference between parent and child is blended into a half twist.

Read-only: it sets no frame, writes no file, saves nothing.
"""

import sys

import bpy
import numpy as np
from mathutils import kdtree

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def arg(flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv else default


ANGLES = [float(a) for a in arg("--angles", "180,90,10").split(",")]
TOP = int(arg("--top", "14"))
WMIN = float(arg("--wmin", "0.5"))
BAND = float(arg("--band", "0.045"))

arm = next(o for o in bpy.data.objects
           if o.type == "ARMATURE" and "DEF-thigh.L" in o.data.bones)
mesh = next(o for o in bpy.data.objects
            if o.type == "MESH" and any(g.name == "DEF-thigh.L" for g in o.vertex_groups))
M = arm.matrix_world.inverted() @ mesh.matrix_world          # mesh space -> armature space
co = np.array([(M @ v.co)[:] for v in mesh.data.vertices])   # every vertex, armature space
gname = {g.index: g.name for g in mesh.vertex_groups}

# per bone: which vertices it owns, kept in the bone's own rest frame (bone axis = local Y)
regions, blends = {}, {}
for i, v in enumerate(mesh.data.vertices):
    for ge in v.groups:
        n = gname.get(ge.group)
        if n is None:
            continue
        if ge.weight >= 0.1:
            blends.setdefault(i, []).append((n, ge.weight))
        if ge.weight >= WMIN:
            regions.setdefault(n, []).append(i)


def local(points, bone):
    """armature space -> the bone's rest frame, origin at the head, +Y along the bone."""
    head = np.array(bone.head_local[:])
    R = np.array(bone.matrix_local.to_3x3().normalized())
    return (points - head) @ R                              # R^T (p - head), as rows


def visibility(pts, deg):
    """mean and 95th-percentile distance from the region to its own `deg`-rotated self."""
    if len(pts) < 8:
        return None
    th = np.radians(deg)
    c, s = np.cos(th), np.sin(th)
    turned = np.empty_like(pts)
    turned[:, 0] = c * pts[:, 0] + s * pts[:, 2]                # rotate about local Y
    turned[:, 1] = pts[:, 1]
    turned[:, 2] = -s * pts[:, 0] + c * pts[:, 2]
    kd = kdtree.KDTree(len(pts))
    for i, p in enumerate(pts):
        kd.insert(p, i)
    kd.balance()
    d = np.array([kd.find(p)[2] for p in turned]) * 1000.0      # mm
    return float(d.mean()), float(np.percentile(d, 95))


print("ROLL VISIBILITY  (distance, mm, from each bone's region to its own rolled self)")
print("  a capsule reads ~0 mm at every angle; a plate or a seamed ball reads large")
print("  %-18s %5s %7s" % ("bone", "n", "radius")
      + "".join("%22s" % ("roll %g deg" % a) for a in ANGLES))
rows = []
for name, idx in regions.items():
    bone = arm.data.bones.get(name)
    if bone is None:
        continue
    pts = local(co[idx], bone)
    rad = float(np.mean(np.hypot(pts[:, 0], pts[:, 2]))) * 1000.0
    vis = [visibility(pts, a) for a in ANGLES]
    if vis[0] is None:
        continue
    rows.append((name, len(idx), rad, vis))
rows.sort(key=lambda r: -r[3][0][1])
for name, n, rad, vis in rows[:TOP]:
    print("  %-18s %5d %6.0f" % (name, n, rad)
          + "".join("%12.1f /%8.1f" % (m, p95) for m, p95 in vis))
print("  ...")
for name, n, rad, vis in rows[-4:]:
    print("  %-18s %5d %6.0f" % (name, n, rad)
          + "".join("%12.1f /%8.1f" % (m, p95) for m, p95 in vis))

print("\nFEATURE BONES  (the ones flagged in review)")
for name in ("DEF-hips", "DEF-spine.001", "DEF-spine.002", "DEF-spine.003", "DEF-neck",
             "DEF-head", "DEF-shoulder.L", "DEF-upper_arm.L", "DEF-forearm.L", "DEF-hand.L",
             "DEF-thigh.L", "DEF-shin.L", "DEF-foot.L", "DEF-toe.L"):
    bone = arm.data.bones.get(name)
    idx = regions.get(name, [])
    if bone is None or len(idx) < 8:
        continue
    pts = local(co[idx], bone)
    rad = float(np.mean(np.hypot(pts[:, 0], pts[:, 2]))) * 1000.0
    vis = [visibility(pts, a) for a in ANGLES]
    print("  %-18s %5d %6.0f" % (name, len(idx), rad)
          + "".join("%12.1f /%8.1f" % (m, p95) for m, p95 in vis))

print("\nJOINT BANDS  (vertices within %.0f mm of the joint; who owns them)" % (BAND * 1000))
for name in ("DEF-hips", "DEF-spine.002", "DEF-spine.003", "DEF-neck",
             "DEF-shoulder.L", "DEF-upper_arm.L", "DEF-forearm.L", "DEF-hand.L",
             "DEF-thigh.L", "DEF-shin.L", "DEF-foot.L"):
    bone = arm.data.bones.get(name)
    if bone is None:
        continue
    head = np.array(bone.head_local[:])
    near = np.where(np.linalg.norm(co - head, axis=1) < BAND)[0]
    tot = {}
    for i in near:
        for n, w in blends.get(i, []):
            tot[n] = tot.get(n, 0.0) + w
    s = sum(tot.values()) or 1.0
    top = sorted(tot.items(), key=lambda kv: -kv[1])[:3]
    print("  %-18s %5d verts   %s" % (name, len(near),
          "  ".join("%s %.0f%%" % (n, 100 * w / s) for n, w in top)))
print("DONE", flush=True)
