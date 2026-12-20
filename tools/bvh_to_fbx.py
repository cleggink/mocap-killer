"""Convert a delivered BVH into an FBX, preserving frame timing exactly.

Blender's default scene is 24 fps and the BVH importer scales the take to it, which
silently retimes a 30 fps clip. The scene fps is therefore set *before* import.

    blender -b --factory-startup --python tools/bvh_to_fbx.py -- \
        --bvh out/mocap_delivery/flowhmr_dropkick.bvh \
        --out out/mocap_delivery/flowhmr_dropkick.fbx --fps 30
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--bvh", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--fps", type=float, default=30.0)
    return ap.parse_args(argv)


def main():
    args = parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = int(round(args.fps))
    scene.render.fps_base = 1.0
    # The BVH carries its own frame time; do not rescale it to the scene fps.
    bpy.ops.import_anim.bvh(filepath=args.bvh, global_scale=1.0, frame_start=1,
                            use_fps_scale=False, update_scene_fps=False)
    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if len(armatures) != 1:
        raise SystemExit(f"expected one armature from the BVH, found {len(armatures)}")
    armature = armatures[0]
    action = armature.animation_data.action if armature.animation_data else None
    start, end = action.frame_range if action else (1.0, 1.0)
    scene.frame_start, scene.frame_end = int(round(start)), int(round(end))
    bpy.ops.export_scene.fbx(
        filepath=args.out,
        use_selection=False,
        apply_scale_options="FBX_SCALE_NONE",
        axis_forward="-Z",
        axis_up="Y",
        object_types={"ARMATURE"},
        bake_anim=True,
        bake_anim_use_all_bones=True,
        bake_anim_use_nla_strips=False,
        bake_anim_use_all_actions=False,
        add_leaf_bones=False,
    )
    print(f"WROTE {args.out} bones={len(armature.pose.bones)} "
          f"range=({start:.1f}, {end:.1f}) fps={scene.render.fps}")
    # The conversion record G13 reads: an FBX is not byte-comparable with a BVH, so the
    # sidecar carries the hash of the BVH it was made from and of its own bytes. The
    # source is named relative to the FBX, so a copied folder still resolves.
    source, written = Path(args.bvh), Path(args.out)
    record = {
        "source_bvh": os.path.relpath(source.expanduser().resolve(),
                                      written.expanduser().resolve().parent),
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "fbx_sha256": hashlib.sha256(written.read_bytes()).hexdigest(),
    }
    sidecar = written.with_suffix(written.suffix + ".origin.json")
    sidecar.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"ORIGIN {sidecar}")


if __name__ == "__main__":
    main()
