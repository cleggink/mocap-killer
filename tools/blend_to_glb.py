"""Export a baked take's rig + mesh + action to GLB for the O3DE glTF import path.

The FBX route deforms the take inside O3DE while both the .blend and a clean-room
re-import of the same FBX are correct, so the next thing worth trying is a different
importer: O3DE's glTF products come from `gltf_import.py`, not from the FBX pipeline
that builds `.actor`/`.motion` from `scene_import.py`.

    blender -b out/mocap52/fbx_bake_twbase/block_character_baked_action.blend \
        --python tools/blend_to_glb.py -- \
        --out /home/zero/O3DE/Projects/Test/Assets/Characters/Mocap52/block_52_glb_take.glb

Only the armature and its skinned mesh are exported, with the single action on the
armature, so the GLB carries one animation for one skeleton. The keyword set is filtered
against the operator's own properties: Blender adds and renames glTF options between
releases, and an unsupported keyword aborts the export with a TypeError instead of
falling back.
"""

from __future__ import annotations

import argparse
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True, help="destination .glb (inside the O3DE project)")
ap.add_argument("--rig", default=None, help="armature name; defaults to the first one")
ap.add_argument("--start", type=int, default=None)
ap.add_argument("--end", type=int, default=None)
args = ap.parse_args(argv)

scene = bpy.context.scene
scene.render.fps = 30
scene.render.fps_base = 1.0

arm = bpy.data.objects.get(args.rig) if args.rig else None
if arm is None:
    # the bake file also holds the imported BVH reference armature; the deliverable rig is
    # the one a mesh is actually parented to
    arm = next((o for o in bpy.data.objects
                if o.type == "ARMATURE" and o.name != "BVH_reference"
                and any(c.type == "MESH" for c in o.children)), None)
if arm is None:
    sys.exit("no usable armature in this file")

mesh = next((o for o in arm.children if o.type == "MESH"), None)
if mesh is None:
    sys.exit("armature %r has no skinned mesh child" % (arm.name,))

action = arm.animation_data.action if arm.animation_data else None
print("RIG %r bones %d  MESH %r verts %d  ACTION %r"
      % (arm.name, len(arm.data.bones), mesh.name, len(mesh.data.vertices),
         action.name if action else None))
if action is None:
    sys.exit("armature has no action to export")

# O3DE's glTF importer builds its .motion from the FIRST animation in the file. Under
# ACTIONS mode Blender exports every action in the .blend, and these bake files also
# hold an older constant rest-pose action ("Block"), which sorted first: the engine
# got a 4.6 KB motion whose every key equals the rest pose, so the character stood in a
# T-pose while the real baked take sat unused as the second animation. Keep only the
# take; the file is never saved, so removing the extras changes nothing on disk.
keep = action
for other in [a for a in bpy.data.actions if a.name != keep.name]:
    print("DROP action %r (only %r is exported)" % (other.name, keep.name))
    other.use_fake_user = False
    bpy.data.actions.remove(other)

for nla in list(arm.animation_data.nla_tracks) if arm.animation_data else []:
    print("DROP nla track %r" % (nla.name,))
    arm.animation_data.nla_tracks.remove(nla)

start = args.start if args.start is not None else int(action.frame_range[0])
end = args.end if args.end is not None else int(action.frame_range[1])
scene.frame_start = start
scene.frame_end = end
scene.frame_set(start)
print("RANGE %d..%d at %d fps" % (start, end, scene.render.fps))

for obj in bpy.data.objects:
    obj.select_set(False)
arm.select_set(True)
mesh.select_set(True)
bpy.context.view_layer.objects.active = arm

wanted = {
    "filepath": os.path.abspath(args.out),
    "export_format": "GLB",
    "use_selection": True,
    "export_apply": False,
    "export_yup": True,
    "export_animations": True,
    "export_animation_mode": "ACTIONS",
    "export_nla_strips": False,
    "export_frame_range": False,
    "export_anim_single_armature": True,
    "export_skins": True,
    "export_def_bones": False,
    "export_optimize_animation_size": False,
    "export_optimize_animation_keep_anim_armature": True,
    "export_force_sampling": True,
    "export_morph": False,
}
supported = {p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties}
kwargs = {k: v for k, v in wanted.items() if k in supported}
dropped = sorted(set(wanted) - set(kwargs))
print("EXPORT kwargs %s" % (sorted(kwargs),))
if dropped:
    print("DROPPED (not in this build) %s" % (dropped,))

os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
bpy.ops.export_scene.gltf(**kwargs)
size = os.path.getsize(args.out)
print("GLB %s (%d bytes)" % (os.path.abspath(args.out), size))
if size < 10000:
    sys.exit("GLB looks truncated")
