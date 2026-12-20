"""Re-export the O3DE actor FBX with the scale O3DE's FBX pipeline expects.

`tools/`'s original export used `apply_scale_options="FBX_SCALE_NONE"`, which
writes Blender metres straight into the FBX. O3DE then multiplies by 0.01 (FBX
is centimetres by convention), so the actor arrived 100x too small and its skin
tore apart. This exports the same mesh + rig with the 100x factor baked in.

    blender -b --factory-startup --python tools/reexport_actor_cm.py -- OUT.fbx
"""

import sys

import bpy

BLEND = "/home/zero/Public/Project_mocap-killer/out/mixamo_review/base_character_mixamo.blend"
out = sys.argv[-1]

bpy.ops.wm.open_mainfile(filepath=BLEND)

arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
arm.animation_data_clear()
print("ARMATURE", arm.name, "height_m", round(arm.dimensions.z, 4),
      "meshes", [m.name for m in meshes])

bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
for mesh in meshes:
    mesh.select_set(True)
bpy.context.view_layer.objects.active = arm

bpy.ops.export_scene.fbx(
    filepath=out, use_selection=True,
    apply_scale_options="FBX_SCALE_ALL", global_scale=100.0,
    bake_anim=False, add_leaf_bones=False, mesh_smooth_type="FACE",
    path_mode="COPY", embed_textures=False,
    object_types={"ARMATURE", "MESH"})
print("WROTE", out)
