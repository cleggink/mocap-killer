"""Export the rigged character plus every retargeted clip as one glTF.

The FBX path is what tears the skin: O3DE's FBX-importer motions carry joint
transforms in a convention the glTF-imported actor does not share, so only
motions made by the *same* importer as the actor deform correctly (the GLB's own
motion plays perfectly). This writes a GLB whose animations O3DE's glTF importer
cooks into .motion products sitting on the same skeleton as its .actor.

    blender -b --factory-startup --python tools/export_clips_gltf.py -- OUT.glb
"""

import sys

import bpy

BLEND = "/home/zero/Public/Project_mocap-killer/out/mixamo_review/base_character_mixamo.blend"
out = sys.argv[-1]

bpy.ops.wm.open_mainfile(filepath=BLEND)

arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
print("ACTIONS", len(bpy.data.actions), "BONES", len(arm.data.bones))

bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
for mesh in meshes:
    mesh.select_set(True)
bpy.context.view_layer.objects.active = arm

bpy.ops.export_scene.gltf(
    filepath=out, export_format="GLB", use_selection=True,
    export_animations=True, export_animation_mode="ACTIONS",
    export_force_sampling=True, export_skins=True, export_yup=True,
    export_apply=False, export_nla_strips=False,
    export_bake_animation=True)
print("WROTE", out)
