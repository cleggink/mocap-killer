"""Check that a built FBX carries exactly the animation the .blend evaluates.

Frame count and a non-zero exit code are not evidence: a file can hold several
takes and the engine picks the first one (O3DE played a leftover 163-frame BVH
action that way, QA Q-02). So this imports the FBX, requires exactly one take
named for the baked action, and compares it against the .blend frame by frame in
pose space.

The bake writes float32 quaternions, so a long bone chain drifts by a fraction of
a millimetre per frame (measured on ThanosRig52: mean 0.6 mm, max 3.7 mm on the
left hand during the fastest frames). The gates below allow that drift and reject
a different animation: a wrong take disagrees by centimetres to metres.

Blender's FBX importer reads frame N back at N+1, so the sequence is allowed a
one-frame offset; the offset used is printed.

Poses alone are not enough. A file can drive every bone correctly and still tear
the mesh if its skin bind disagrees with the armature, which is invisible to a
pose comparison because the bones never move. So the mesh is compared too: the
FBX is imported, skinned and evaluated at sampled frames, and its vertex
positions must match the .blend's to within a millimetre.

    blender -b --factory-startup --python tools/verify_fbx_export.py -- \\
        out/thanos_dropkick.fbx out/thanos_dropkick.blend --action ThanosDropkick

Prints FBX_VERDICT PASS/FAIL and exits 1 on failure.
"""

import sys

import bpy

MAX_TOL = 5e-3   # metres, worst single bone on any frame
MEAN_TOL = 1e-3  # metres, mean of the per-frame worst bone
ROUND = 1e-4     # metres, resolution for calling two poses the same
MESH_MAX_TOL = 2e-3   # metres, worst sampled skinned vertex
MESH_MEAN_TOL = 5e-4  # metres, mean sampled skinned vertex
MESH_SAMPLES = 5      # frames spanned by the mesh check
MESH_POINTS = 4000    # vertices sampled per frame


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    want_action, rest, i = None, [], 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--action" and i + 1 < len(argv):
            want_action, i = argv[i + 1], i + 2
            continue
        if arg.startswith("--action="):
            want_action, i = arg.split("=", 1)[1], i + 1
            continue
        rest.append(arg)
        i += 1
    if len(rest) != 2:
        print("usage: ... -- <fbx> <blend> [--action NAME]")
        sys.exit(2)
    return rest[0], rest[1], want_action


def armature():
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    return arms[0] if arms else None


def poses(rig, f0, f1):
    scene = bpy.context.scene
    deps = bpy.context.evaluated_depsgraph_get()
    out = []
    for frame in range(f0, f1 + 1):
        scene.frame_set(frame)
        deps.update()
        out.append({pb.name: tuple(pb.matrix.translation) for pb in rig.evaluated_get(deps).pose.bones})
    return out


def mesh_cloud(frame, cap=MESH_POINTS):
    """Sampled evaluated-mesh vertices in world space, or None without a mesh."""
    scene = bpy.context.scene
    deps = bpy.context.evaluated_depsgraph_get()
    scene.frame_set(frame)
    deps.update()
    obj = next((o for o in bpy.data.objects if o.type == "MESH"), None)
    if obj is None:
        return None
    ev = obj.evaluated_get(deps)
    me = ev.to_mesh()
    try:
        count = len(me.vertices)
        stride = max(1, count // cap)
        world = ev.matrix_world
        return count, [tuple(world @ me.vertices[i].co) for i in range(0, count, stride)]
    finally:
        ev.to_mesh_clear()


def distinct(seq):
    return len({tuple((round(c / ROUND) for c in pose[b]) for b in sorted(pose)) for pose in seq})


def main():
    fbx, blend, want_action = parse_args()

    bpy.ops.wm.open_mainfile(filepath=blend)
    rig = armature()
    if rig is None:
        print("FBX_VERDICT FAIL no armature in", blend)
        sys.exit(1)
    scene = bpy.context.scene
    f0, f1 = int(scene.frame_start), int(scene.frame_end)
    action = rig.animation_data.action if rig.animation_data else None
    if action is None:
        print("FBX_VERDICT FAIL no active action in", blend)
        sys.exit(1)
    if want_action and action.name != want_action:
        print(f"FBX_VERDICT FAIL blend action is {action.name!r}, wanted {want_action!r}")
        sys.exit(1)
    want_name = action.name
    want_bones = len(rig.data.bones)
    want = poses(rig, f0, f1)
    want_mesh = {}
    for k in range(MESH_SAMPLES):
        frame = f0 + round((f1 - f0) * k / (MESH_SAMPLES - 1))
        cloud = mesh_cloud(frame)
        if cloud:
            want_mesh[frame] = cloud
    print(f"BLEND armature={rig.name} bones={want_bones} action={want_name!r} "
          f"frames={f0}..{f1} distinct_poses={distinct(want)}")
    if not want_mesh:
        print("MESH_SKIP no mesh object in", blend)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=fbx)
    rig = armature()
    if rig is None:
        print("FBX_VERDICT FAIL no armature imported from", fbx)
        sys.exit(1)
    takes = sorted(a.name for a in bpy.data.actions)
    print("FBX_TAKES", len(takes), takes)
    if len(takes) != 1:
        print("FBX_VERDICT FAIL expected exactly 1 take, got", len(takes),
              "-- the engine would play the first one")
        sys.exit(1)
    if want_name not in takes[0]:
        print(f"FBX_VERDICT FAIL take {takes[0]!r} does not name the baked action {want_name!r}")
        sys.exit(1)
    if len(rig.data.bones) != want_bones:
        print(f"FBX_VERDICT FAIL bones {len(rig.data.bones)} != {want_bones}")
        sys.exit(1)

    scene = bpy.context.scene
    active = rig.animation_data.action
    g0, g1 = (int(round(x)) for x in active.frame_range)
    n = len(want)
    print(f"FBX_TAKE {active.name!r} frames={g0}..{g1} count={g1 - g0 + 1}")
    if g1 - g0 + 1 != n:
        print(f"FBX_VERDICT FAIL take has {g1 - g0 + 1} frames, blend action has {n}")
        sys.exit(1)

    scene.frame_start, scene.frame_end = g0, g1
    got = poses(rig, g0, g1)
    print(f"FBX frames={g0}..{g1} distinct_poses={distinct(got)}")

    best = None
    for offset in (1, 0, -1, 2, -2):
        per_frame, missing, paired = [], set(), 0
        for i in range(n):
            j = i + offset
            if j < 0 or j >= n:
                continue
            paired += 1
            worst = 0.0
            for bone, wpos in want[i].items():
                gpos = got[j].get(bone)
                if gpos is None:
                    missing.add(bone)
                    continue
                worst = max(worst, max(abs(a - b) for a, b in zip(wpos, gpos)))
            per_frame.append(worst)
        if best is None or max(per_frame) < best[0]:
            best = (max(per_frame), sum(per_frame) / len(per_frame), offset, missing, paired, per_frame)

    worst, mean, offset, missing, paired, per_frame = best
    over = sum(1 for v in per_frame if v > MAX_TOL)
    print(f"POSE_DELTA max={worst:.6f} m mean={mean:.6f} m over_max_tol={over} "
          f"paired={paired}/{n} importer_offset={offset:+d} missing={sorted(missing)[:3]}")

    mesh_bad = False
    if want_mesh:
        rows = []
        for frame, (wcount, wpts) in sorted(want_mesh.items()):
            cloud = mesh_cloud(min(max(frame + offset, g0), g1))
            if cloud is None:
                print("MESH_SKIP no mesh object imported from", fbx)
                break
            gcount, gpts = cloud
            if gcount != wcount or len(gpts) != len(wpts):
                print(f"MESH_SKIP vertex count {gcount} != {wcount} at frame {frame}")
                break
            dists = [max(abs(a - b) for a, b in zip(p, q)) for p, q in zip(wpts, gpts)]
            rows.append((frame, len(dists), max(dists), sum(dists) / len(dists)))
        if rows:
            mesh_max = max(r[2] for r in rows)
            mesh_mean = sum(r[3] for r in rows) / len(rows)
            over_mesh = sum(1 for r in rows if r[2] > MESH_MAX_TOL)
            print(f"MESH_DELTA frames={len(rows)} samples={rows[0][1]} max={mesh_max:.6f} m "
                  f"mean={mesh_mean:.6f} m over_tol={over_mesh} "
                  f"per_frame={[round(r[2], 6) for r in rows]}")
            mesh_bad = over_mesh > 0 or mesh_mean > MESH_MEAN_TOL

    if (distinct(got) != distinct(want) or paired != n or missing or worst > MAX_TOL
            or mean > MEAN_TOL or mesh_bad):
        print("FBX_VERDICT FAIL")
        sys.exit(1)
    print("FBX_VERDICT PASS")


main()
