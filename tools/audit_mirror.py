"""Audit one asset file for a reflection: determinants, side, facing, normal volume.

    blender -b --factory-startup --python tools/audit_mirror.py -- <file.glb|file.fbx> [--frames 1,30,60,90,104]

Every stage of this pipeline converts between coordinate systems, and each conversion is a
candidate for a reflection (a -1 determinant, a negative scale, an inside-out mesh). A
rotation never changes the sign of a matrix determinant, moves `.L` to the other side, or
turns a closed mesh's signed volume negative; a mirror does all three. So each file is
measured the same way:

  * object determinants and scales of the armature and the mesh,
  * which side the `.L` bones are on,
  * foot -> toe (this character's front is +Y),
  * the signed volume of the skinned mesh (negative = normals turned inside out),
  * and, if the file carries animation, the same numbers on the extreme frames.
"""

import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if not argv:
    raise SystemExit("usage: audit_mirror.py -- <file>")
PATH = os.path.abspath(argv[0])
FRAMES = [int(v) for v in (argv[argv.index("--frames") + 1].split(",")
                           if "--frames" in argv else ["1", "30", "60", "90", "104"])]

if PATH.lower().endswith((".glb", ".gltf")):
    bpy.ops.import_scene.gltf(filepath=PATH)
elif PATH.lower().endswith(".fbx"):
    bpy.ops.import_scene.fbx(filepath=PATH)
else:
    raise SystemExit("unsupported file %r" % PATH)

arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
if not arms:
    raise SystemExit("no armature in %s" % PATH)
arm = arms[0]
mesh = next((m for m in meshes if m.parent is arm), meshes[0] if meshes else None)

print("FILE %s" % PATH)
print("  armature %r bones %d" % (arm.name, len(arm.data.bones)))
print("  armature det %+.4f  scale %s"
      % (arm.matrix_world.to_3x3().determinant(),
         tuple(round(v, 4) for v in arm.matrix_world.to_scale())))
if mesh is not None:
    print("  mesh %r verts %d  det %+.4f  scale %s"
          % (mesh.name, len(mesh.data.vertices), mesh.matrix_world.to_3x3().determinant(),
             tuple(round(v, 4) for v in mesh.matrix_world.to_scale())))


def volume(obj):
    """Signed volume of the world-space mesh: positive means normals point outward."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    mw = obj.matrix_world
    total = 0.0
    for tri in me.loop_triangles:
        a, b, c = (np.array(mw @ me.vertices[v].co) for v in tri.vertices)
        total += float(np.dot(a, np.cross(b, c))) / 6.0
    ev.to_mesh_clear()
    return total


def report(tag):
    scene = bpy.context.scene
    mw = arm.matrix_world.copy()
    bones = {b.name: b for b in arm.data.bones}
    if "DEF-thigh.L" in bones:
        l = np.array(mw @ arm.pose.bones["DEF-thigh.L"].head)
        r = np.array(mw @ arm.pose.bones["DEF-thigh.R"].head)
        hf = np.array(mw @ arm.pose.bones["DEF-foot.L"].head)
        ht = np.array(mw @ arm.pose.bones["DEF-toe.L"].head)
        print("  %-12s thigh.L x %+.3f  thigh.R x %+.3f   toe.L (%+.3f %+.3f %+.3f)"
              % (tag, l[0], r[0], *(ht - hf)))
    elif "LeftUpLeg" in bones:
        l = np.array(mw @ arm.pose.bones["LeftUpLeg"].head)
        r = np.array(mw @ arm.pose.bones["RightUpLeg"].head)
        hf = np.array(mw @ arm.pose.bones["LeftFoot"].head)
        ht = np.array(mw @ arm.pose.bones["LeftToeBase"].head)
        print("  %-12s LeftUpLeg x %+.3f  RightUpLeg x %+.3f   toe.L (%+.3f %+.3f %+.3f)"
              % (tag, l[0], r[0], *(ht - hf)))
    if mesh is not None:
        print("  %-12s mesh signed volume %+.4f m^3 (%s)"
              % (tag, volume(mesh),
                 "outward normals" if volume(mesh) > 0 else "INSIDE-OUT"))


scene = bpy.context.scene
act = arm.animation_data.action if arm.animation_data else None
if act is not None:
    first, last = (int(round(v)) for v in act.frame_range)
    print("  action %r frames %d..%d" % (act.name, first, last))
    for f in [first] + [v for v in FRAMES if first < v < last] + [last]:
        scene.frame_set(f)
        report("frame %3d" % f)
else:
    report("rest")
print("DONE", flush=True)
