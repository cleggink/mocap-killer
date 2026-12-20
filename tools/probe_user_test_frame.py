"""Where do Blender's imported skeletons sit relative to the character's world frame?

`mocap52.to_world()` puts the take in the character's frame (Z up, toes on +Y, .L bones at
-X). Blender's own BVH importer is an independent second opinion on the same file, and
`user-test.glb` is a third-party export of that import. Neither is guaranteed to be in the
same frame, and a look at a render cannot tell a 180 deg yaw from a mirrored body.

So measure it: fit the one rigid transform + scale that takes each imported skeleton's joint
positions onto the validated reference, per frame, and print the rotation, its determinant
(a reflection shows as -1) and the residual in mm. A residual near zero means the imported
skeleton *is* the reference, up to that transform.

    blender -b --factory-startup --python tools/probe_user_test_frame.py
"""

import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mocap52  # noqa: E402

BVH = "/home/zero/Public/asset-catalog/Motion/Combat_Vol2/Mixamo/Block.bvh"
GLB = "/home/zero/Public/Project_mocap-killer/user-test.glb"


def clean():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for act in list(bpy.data.actions):
        bpy.data.actions.remove(act)


def sample(frames):
    """World head positions and world rest rotations, per bone name, per frame."""
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    mw = arm.matrix_world.copy()
    names = [b.name for b in arm.data.bones]
    rest = {b.name: np.array((mw @ b.matrix_local).to_3x3().normalized()) for b in arm.data.bones}
    out = {}
    for f in frames:
        bpy.context.scene.frame_set(f)
        out[f] = {pb.name: (np.array((mw @ pb.matrix).translation),
                            np.array((mw @ pb.matrix).to_3x3().normalized()))
                  for pb in arm.pose.bones}
    return arm.name, names, rest, out


def kabsch(p, q):
    """Best rigid transform (proper rotation + scale) taking p onto q; returns R, s, rms."""
    pc, qc = p - p.mean(0), q - q.mean(0)
    s0 = float(np.sqrt((qc ** 2).sum() / max((pc ** 2).sum(), 1e-12)))
    h = (pc * s0).T @ qc
    u, _, vt = np.linalg.svd(h)
    d = np.sign(np.linalg.det(vt.T @ u.T))
    r = vt.T @ np.diag([1.0, 1.0, d]) @ u.T
    fitted = (r @ (pc * s0).T).T
    rms = float(np.sqrt(((fitted - qc) ** 2).sum(1).mean()))
    return r, s0, rms


def toe_dir(pose, foot, toe):
    return pose[toe][0] - pose[foot][0]


print("=" * 78, flush=True)
take = mocap52.read_bvh(BVH)
rot, head, tail = mocap52.fk(take)
rot_w, head_w, tail_w = mocap52.to_world(rot, head, tail)
ref_names = take["names"]
ref_index = {n: i for i, n in enumerate(ref_names)}
frames = list(range(1, take["rows"].shape[0] + 1))
print("REFERENCE (mocap52 reader + to_world): %d joints, %d frames" % (len(ref_names), len(frames)))

# --- Blender's own import of the same BVH --------------------------------------------
clean()
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False, rotate_mode="NATIVE",
                        axis_forward="-Z", axis_up="Y")
arm_bvh, names_bvh, rest_bvh, poses_bvh = sample(frames)
print("\nBLENDER BVH IMPORT   armature %r  bones %d  fps %s"
      % (arm_bvh, len(names_bvh), bpy.context.scene.render.fps), flush=True)
shared = [n for n in names_bvh if n in ref_index]
print("  shared joint names: %d of %d" % (len(shared), len(ref_names)), flush=True)
for f in (1, 30, 60, 104):
    p = np.array([poses_bvh[f][n][0] for n in shared])
    q = np.array([head_w[f - 1, ref_index[n]] for n in shared])
    r, s, rms = kabsch(p, q)
    yaw = np.degrees(np.arctan2(r[1, 0], r[0, 0]))
    print("  frame %3d: det %+.3f scale %.4f resid %.1f mm | yaw %+.1f deg | "
          "axis (%+.2f %+.2f %+.2f)"
          % (f, np.linalg.det(r), s, rms * 1000.0, yaw, *r[:, 2]), flush=True)
    d = toe_dir(poses_bvh[f], "LeftFoot", "LeftToeBase")
    print("            Blender toe dir (%+.3f %+.3f %+.3f)  |  reference toe dir (%+.3f %+.3f %+.3f)"
          % (*d, *(tail_w[f - 1, ref_index["LeftToeBase"]] - head_w[f - 1, ref_index["LeftToeBase"]])),
          flush=True)

# --- the user's GLB ------------------------------------------------------------------
clean()
bpy.ops.import_scene.gltf(filepath=GLB)
arm_glb, names_glb, rest_glb, poses_glb = sample(frames)
scn = bpy.context.scene
print("\nUSER GLB IMPORT      armature %r  bones %d  fps %s  frames %d..%d  actions %s"
      % (arm_glb, len(names_glb), scn.render.fps, scn.frame_start, scn.frame_end,
         [a.name for a in bpy.data.actions]), flush=True)
shared_g = [n for n in names_glb if n in ref_index]
print("  shared joint names: %d of %d" % (len(shared_g), len(ref_names)), flush=True)
for f in (1, 30, 60, 104):
    p = np.array([poses_glb[f][n][0] for n in shared_g])
    q = np.array([head_w[f - 1, ref_index[n]] for n in shared_g])
    r, s, rms = kabsch(p, q)
    print("  frame %3d vs reference: det %+.3f scale %.4f resid %.1f mm"
          % (f, np.linalg.det(r), s, rms * 1000.0), flush=True)
    p2 = np.array([poses_bvh[f][n][0] for n in shared_g])
    r2, s2, rms2 = kabsch(p, p2)
    yaw2 = np.degrees(np.arctan2(r2[1, 0], r2[0, 0]))
    print("            vs Blender BVH import: det %+.3f scale %.4f resid %.2f mm yaw %+.1f deg"
          % (np.linalg.det(r2), s2, rms2 * 1000.0, yaw2), flush=True)
    d = toe_dir(poses_glb[f], "LeftFoot", "LeftToeBase")
    print("            GLB toe dir (%+.3f %+.3f %+.3f)" % (*d,), flush=True)

# how far apart are the two actions, and does the GLB pose track the BVH frame for frame?
print("\nFRAME-SYNC CHECK (user GLB frame t vs reference frame t)", flush=True)
errs = []
for f in frames:
    p = np.array([poses_glb[f][n][0] for n in shared_g])
    d = np.array([poses_glb[f][n][0] for n in shared_g]).reshape(-1, 3)
    dm = np.linalg.norm(d[:, None, :] - d[None, :, :], axis=-1)
    q = np.array([head_w[f - 1, ref_index[n]] for n in shared_g])
    qm = np.linalg.norm(q[:, None, :] - q[None, :, :], axis=-1)
    errs.append(float(np.abs(dm - qm).max()))
print("  distance-matrix error over 104 frames: mean %.4f m, max %.4f m"
      % (np.mean(errs), np.max(errs)), flush=True)
print("=" * 78, flush=True)
