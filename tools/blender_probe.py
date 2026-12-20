"""Probe the Thanos glTF asset: objects, bounds, vertex counts, materials."""
import bpy
import json
from mathutils import Vector

for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)

bpy.ops.import_scene.gltf(filepath="/home/zero/O3DE/Projects/Test/Assets/Characters/Thanos/thanos.gltf")

info = {"objects": [], "blender": bpy.app.version_string}
mins = Vector((1e9, 1e9, 1e9))
maxs = Vector((-1e9, -1e9, -1e9))
for obj in bpy.data.objects:
    entry = {"name": obj.name, "type": obj.type}
    if obj.type == "MESH":
        entry["verts"] = len(obj.data.vertices)
        entry["polys"] = len(obj.data.polygons)
        entry["materials"] = [m.name for m in obj.data.materials]
        entry["vertex_groups"] = len(obj.vertex_groups)
        entry["modifiers"] = [m.type for m in obj.modifiers]
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            mins = Vector((min(mins[i], world[i]) for i in range(3)))
            maxs = Vector((max(maxs[i], world[i]) for i in range(3)))
    entry["parent"] = obj.parent.name if obj.parent else None
    info["objects"].append(entry)

info["bounds_min"] = [round(v, 4) for v in mins]
info["bounds_max"] = [round(v, 4) for v in maxs]
info["size"] = [round(maxs[i] - mins[i], 4) for i in range(3)]
info["total_verts"] = sum(o.get("verts", 0) for o in info["objects"])
info["armatures"] = [o.name for o in bpy.data.objects if o.type == "ARMATURE"]
print("PROBE_JSON:" + json.dumps(info))
