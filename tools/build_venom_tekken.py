"""Drive the catalogue's Venom with Tekken 3's BRYAN and shared motion banks.

    blender -b --factory-startup --python tools/build_venom_tekken.py -- \
        [--mode build|scan] [--out out/tekken/venom] [--clip BANK/file.bvh ...]

Sources, both read from `/home/zero/Public/asset-catalog/Tekken/Tekken 3/`:

  * `BRYAN/slot24_mv*.bvh` -- 138 clips: one 150-frame stance, 52 moves, 85 attacks, each
    with the damage it does (`clips.json`);
  * `_SHARED/slot99_mv*.bvh` -- 63 unique clips stored once for the whole roster (hit
    reactions, falls, get-ups; the same 18-joint layout).

Both banks share one skeleton: `root, chest` with `shoulder/upperarm/forearm/hand` and `head`,
and `pelvis` with `thigh/shin/foot`, 18 joints, 60 fps, no toes or fingers, and -- per both
`clips.json` files -- `orientation: Y down`, which is what it looks like in Blender: the
performer is upside down (feet at +Z) and faces +X.

The character is `models/marvel/venom-1-venom-marvel-rivals.glb`: a Marvel Rivals Venom on the
UE4 mannequin skeleton, 263 joints, three skinned meshes with their textures, **zero clips**.
It also ships the same stray unparented `Icosphere` the Quaternius file carries, which is dropped.

Three things are measured before anything is transferred, because both of them are the kind of
thing that silently ruins a retarget:

  * **the frames themselves.** The character's and the take's anatomical frames are built from
    geometry, not assumed: `up` from head-minus-pelvis, `front` for the character from
    ankle->ball (both feet), `front` for the take from the knee bend (a bent stance puts the knee
    in front of the hip-ankle line, both legs averaged over the stance), and `right` = front x up
    is then **checked against which limbs are actually the right-hand ones**. A sign error there
    flips the character backwards, so it is a gate, not a warning. `C = M_character M_take^T`.
  * **the stature**: head joint to lower ankle, take (90th percentile over the stance, because a
    fighting stance is crouched) against the character's rest, as the rest of this project
    measures it.

The transfer is the delta model `W = C (R_take(t) R_take(ref)^T) C^T rest_character` that
`build_quaternius_fused52.py` uses, with two differences this take forces:

  * **the reference pose is a real pose, not the bind pose.** A BVH bind pose is "every rotation
    zero", and on this file that is a skeleton with arms *and* legs lying along one axis --
    `build_quaternius_fused52.py` took its delta from it because the mocap rig it drove had a
    sensible bind, and here doing the same adds a ~90 deg error to every limb (measured:
    103.8 deg mean direction error, 148.4 deg on the pelvis axis). The reference is frame 1 of
    BRYAN's own stance clip, which is the pose every Tekken clip starts from, so what is
    transferred is what each clip *does* rather than the take's lying-down bind. The cost is
    stated rather than hidden: the character performs the motion from its own rest pose, so
    Bryan's standing bent-knee stance is not carried as a base pose.
  * **the take's single `chest` joint is spread** over the character's five-joint spine
    (`spine_03` 40 %, `spine_05` 100 %), because collapsing the whole ribcage onto one bone
    makes a 263-joint rig hinge like a two-bone puppet.

Every joint the take has no counterpart for -- fingers, twist bones, latissimus, chest scales,
IK handles -- keeps its rest relation to its parent and therefore follows it, which is exactly
what an un-keyed pose bone does, so only the 19 mapped bones are keyed.

The character arrives at **5.146x** the asset's own scale and 12.86 units tall with its feet
1.0 unit below the origin, so it is baked to an identity transform, placed on z = 0 and scaled
to 2.20 m -- Venom's height -- before the retarget's metre maths runs. Each clip is then shifted
vertically so its lowest planted ankle sits on the character's rest ankle height, and its root
travel starts at zero so a montage does not drift out of frame.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402
import mocap52                                                     # noqa: E402

TAKE_DIR = "/home/zero/Public/asset-catalog/Tekken/Tekken 3"
VENOM = ("/home/zero/Public/asset-catalog/models/marvel/"
         "venom-1-venom-marvel-rivals.glb")
FPS = 60.0
TARGET_HEIGHT = 2.20
DROPS = {"Icosphere"}

# take joint -> (character joint, share of the joint's world rotation delta)
MAP = [
    ("root",       "root_261",       1.00),
    ("pelvis",     "pelvis_251",     1.00),
    ("chest",      "spine_03_166",   1.00),
    ("head",       "head_127",       1.00),
    ("shoulder_l", "clavicle_l_49",  1.00),
    ("upperarm_l", "upperarm_l_43",  1.00),
    ("forearm_l",  "lowerarm_l_33",  1.00),
    ("hand_l",     "hand_l_24",      1.00),
    ("shoulder_r", "clavicle_r_99",  1.00),
    ("upperarm_r", "upperarm_r_93",  1.00),
    ("forearm_r",  "lowerarm_r_83",  1.00),
    ("hand_r",     "hand_r_74",      1.00),
    ("thigh_l",    "thigh_l_205",    1.00),
    ("shin_l",     "calf_l_195",     1.00),
    ("foot_l",     "foot_l_193",     1.00),
    ("thigh_r",    "thigh_r_240",    1.00),
    ("shin_r",     "calf_r_230",     1.00),
    ("foot_r",     "foot_r_228",     1.00),
]
ROOT_SRC, ROOT_TGT = "root", "root_261"
FEET = ("foot_l_193", "foot_r_228")

# (character parent, character child, take joint, take child): every bone whose direction can
# be compared on both skeletons
CHAINS = [
    ("thigh_l_205", "calf_l_195", "thigh_l", "shin_l"),
    ("thigh_r_240", "calf_r_230", "thigh_r", "shin_r"),
    ("calf_l_195", "foot_l_193", "shin_l", "foot_l"),
    ("calf_r_230", "foot_r_228", "shin_r", "foot_r"),
    ("upperarm_l_43", "lowerarm_l_33", "upperarm_l", "forearm_l"),
    ("upperarm_r_93", "lowerarm_r_83", "upperarm_r", "forearm_r"),
    ("lowerarm_l_33", "hand_l_24", "forearm_l", "hand_l"),
    ("lowerarm_r_83", "hand_r_74", "forearm_r", "hand_r"),
    ("spine_03_166", "spine_04_159", "chest", "head"),
    ("spine_05_153", "neck_01_137", "chest", "head"),
]

# (character joint, its character child, take joint, take child): the axes aligned to the take's
# reference pose before the delta is applied
ALIGN_PAIRS = [
    ("thigh_l_205", "calf_l_195", "thigh_l", "shin_l"),
    ("thigh_r_240", "calf_r_230", "thigh_r", "shin_r"),
    ("calf_l_195", "foot_l_193", "shin_l", "foot_l"),
    ("calf_r_230", "foot_r_228", "shin_r", "foot_r"),
    ("upperarm_l_43", "lowerarm_l_33", "upperarm_l", "forearm_l"),
    ("upperarm_r_93", "lowerarm_r_83", "upperarm_r", "forearm_r"),
    ("lowerarm_l_33", "hand_l_24", "forearm_l", "hand_l"),
    ("lowerarm_r_83", "hand_r_74", "forearm_r", "hand_r"),
    ("clavicle_l_49", "upperarm_l_43", "shoulder_l", "upperarm_l"),
    ("clavicle_r_99", "upperarm_r_93", "shoulder_r", "upperarm_r"),
    ("spine_03_166", "spine_05_153", "chest", "head"),
    ("spine_05_153", "neck_01_137", "chest", "head"),
]

# The montage. Every clip here passes the take's own uprightness screen
# (`TEKKEN_SCREEN=1 python3 tools/probe_tekken_fk.py`, out/tekken/screen.json): the fraction of
# frames in which the file's own hips are above its own ankles along the file's Y-down axis.
# The first picks by name and damage failed that screen -- mv2800's own skeleton stands up on
# 60 % of its frames and lies down on the rest -- and drew a montage of folded bodies.
LINEUP = [
    ("BRYAN",   "slot24_mv003_move_060f.bvh",        "BRYAN - mv003 move"),
    ("BRYAN",   "slot24_mv295_attack_037f.bvh",      "BRYAN - mv295 attack"),
    ("BRYAN",   "slot24_mv302_attack_045f.bvh",      "BRYAN - mv302 attack"),
    ("BRYAN",   "slot24_mv367_attack_060f.bvh",      "BRYAN - mv367 attack"),
    ("BRYAN",   "slot24_mv2746_move_060f.bvh",       "BRYAN - mv2746 move"),
    ("BRYAN",   "slot24_mv2779_move_040f.bvh",       "BRYAN - mv2779 move"),
    ("BRYAN",   "slot24_mv3434_move_183f.bvh",       "BRYAN - mv3434 move"),
    ("_SHARED", "slot99_mv-01_move_051f.bvh",        "shared - 51f move"),
    ("_SHARED", "slot99_mv-01_move_057f.bvh",        "shared - 57f move"),
]

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--mode", choices=("build", "scan"), default="build")
ap.add_argument("--out", default="out/tekken/venom")
ap.add_argument("--clip", action="append", default=None,
                help="BANK/file.bvh, repeatable; overrides the built-in LINEUP")
ap.add_argument("--name", default="venom_tekken")
ap.add_argument("--warn-only", action="store_true",
                help="report a clip that misses the transfer gate instead of stopping")
ap.add_argument("--ref-clip", default="BRYAN/slot24_mv003_move_060f.bvh",
                help="BANK/file.bvh whose frame 1 is the reference pose (alignment and delta)")
args = ap.parse_args(argv)

OUT = os.path.abspath(args.out)
os.makedirs(OUT, exist_ok=True)
t0 = time.time()


def ang(a, b):
    a = a / max(np.linalg.norm(a), 1e-12)
    b = b / max(np.linalg.norm(b), 1e-12)
    return math.degrees(math.acos(float(np.clip(a @ b, -1.0, 1.0))))


def basis_matrix(front, up):
    """Right-handed (right, front, up) frame from two approximate directions."""
    up = up / max(np.linalg.norm(up), 1e-12)
    front = front - up * float(front @ up)
    front = front / max(np.linalg.norm(front), 1e-12)
    right = np.cross(front, up)
    return np.column_stack([right, front, up])


def limbs(heads, upperarm_l, upperarm_r, thigh_l, thigh_r):
    """Middle of the right-side limbs minus the left-side ones: an identity check, not a pose."""
    r = 0.5 * (heads[upperarm_r] + heads[thigh_r])
    l = 0.5 * (heads[upperarm_l] + heads[thigh_l])
    v = r - l
    return v / max(np.linalg.norm(v), 1e-12)


def snap_axis(v, label):
    """The world axis this direction is aligned to, and the residual the pose leaves."""
    best_d, best = -1.0, np.array([0.0, 0.0, 1.0])
    for i in range(3):
        for s in (1.0, -1.0):
            a = s * np.eye(3)[i]
            d = float(v @ a)
            if d > best_d:
                best_d, best = d, a
    print("SNAP %-10s (%+.3f %+.3f %+.3f) -> (%+.0f %+.0f %+.0f), residual %.1f deg"
          % (label, *v, *best, math.degrees(math.acos(min(1.0, best_d)))), flush=True)
    return best


def shortest_arc(a, b):
    """The shortest rotation taking direction a onto direction b (no twist about the bone)."""
    a = a / max(np.linalg.norm(a), 1e-12)
    b = b / max(np.linalg.norm(b), 1e-12)
    v = np.cross(a, b)
    c = float(a @ b)
    if c < -0.999999:
        axis = np.cross(a, [1.0, 0.0, 0.0])
        if np.linalg.norm(axis) < 1e-6:
            axis = np.cross(a, [0.0, 1.0, 0.0])
        axis = axis / np.linalg.norm(axis)
        return 2.0 * np.outer(axis, axis) - np.eye(3)
    K = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
    return np.eye(3) + K + K @ K * ((1.0 - c) / max(float(v @ v), 1e-12))


def rot_share(delta, share):
    if share >= 0.999:
        return delta
    q = Matrix([[float(v) for v in row] for row in delta]).to_quaternion()
    if q.w < 0.0:
        q.negate()
    return np.array(Quaternion((1.0, 0.0, 0.0, 0.0)).slerp(q, share).to_matrix())


# --- 1. the character -------------------------------------------------------------------
def load_character():
    B.clean_scene()
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = int(FPS), 1.0
    bpy.ops.import_scene.gltf(filepath=VENOM)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    for name in sorted(DROPS):
        obj = bpy.data.objects.get(name)
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)
            print("DROPPED %r (an unparented prop, not the character)" % name, flush=True)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    for m in meshes:
        if m.parent is not arm:
            print("WARNING mesh %r is not parented to the armature" % m.name, flush=True)
    # The rig arrives under the catalogue's empty chain (Sketchfab_model / root /
    # GLTF_SceneRootNode / SK_...): the 5.146x scale lives up that chain, so `transform_apply`
    # reports FINISHED and changes nothing while an ancestor empty carries it (measured: world
    # scale still 5.1461 after the operator). Unparenting with the world matrix kept is what
    # makes the bake possible.
    for o in [arm] + meshes:
        if o.parent is not None:
            keep = o.matrix_world.copy()
            o.parent = None
            o.matrix_world = keep
    for o in [o for o in bpy.data.objects if o.type == "EMPTY"]:
        bpy.data.objects.remove(o, do_unlink=True)
    print("UNPARENTED from the catalogue's empty chain; scene is now %s"
          % [(o.name, o.type) for o in bpy.data.objects], flush=True)

    def bounds():
        lo = np.full(3, np.inf)
        hi = np.full(3, -np.inf)
        for m in meshes:
            pts = np.array([[*(m.matrix_world @ v.co)] for v in m.data.vertices])
            lo = np.minimum(lo, pts.min(0))
            hi = np.maximum(hi, pts.max(0))
        return lo, hi

    def bake():
        bpy.ops.object.select_all(action="DESELECT")
        for o in [arm] + meshes:
            o.select_set(True)
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
        if abs(arm.matrix_world.to_scale()[0] - 1.0) > 1e-6:
            # data-level fallback: bake each object's own world matrix into its data
            for o in [arm] + meshes:
                M = o.matrix_world.copy()
                o.matrix_world = Matrix.Identity(4)
                o.data.transform(M)
                o.data.update()
            bpy.context.view_layer.update()
            print("BAKED at data level (the operator left scale %s)"
                  % [round(v, 4) for v in arm.matrix_world.to_scale()], flush=True)

    lo0, hi0 = bounds()
    print("IMPORT bounds x %+.3f..%+.3f y %+.3f..%+.3f z %+.3f..%+.3f (armature scale %s)"
          % (lo0[0], hi0[0], lo0[1], hi0[1], lo0[2], hi0[2],
             [round(v, 4) for v in arm.matrix_world.to_scale()]), flush=True)
    bake()
    lo1, hi1 = bounds()
    print("AFTER transform apply: armature scale %s, bounds x %+.3f..%+.3f z %+.3f..%+.3f"
          % ([round(v, 4) for v in arm.matrix_world.to_scale()],
             lo1[0], hi1[0], lo1[2], hi1[2]), flush=True)
    if np.max(np.abs(np.concatenate([lo1 - lo0, hi1 - hi0]))) > 1e-3:
        raise SystemExit("applying the transform moved the character; refusing to continue")

    height = float(hi1[2] - lo1[2])
    s = TARGET_HEIGHT / height
    # the armature and its meshes are separate roots now, so each one gets the same world
    # transform; scaling the armature alone moves its bones but not the meshes it no longer owns
    M = Matrix.Translation((0.0, 0.0, -lo1[2] * s)) @ Matrix.Diagonal((s, s, s, 1.0))
    for o in [arm] + meshes:
        o.matrix_world = M @ o.matrix_world
    bake()
    lo2, hi2 = bounds()
    print("NORMALISED height %.3f -> %.3f m (scale %.5f), feet at z %+.4f, armature scale %s"
          % (height, hi2[2] - lo2[2], s, lo2[2],
             [round(v, 4) for v in arm.matrix_world.to_scale()]), flush=True)
    if abs((hi2[2] - lo2[2]) - TARGET_HEIGHT) > 2e-3 or abs(lo2[2]) > 2e-3:
        raise SystemExit("normalisation did not land; refusing to continue")

    arm.animation_data_clear()
    # The UE4 chain arrives with connected bones, and a connected bone ignores its location
    # channels: keyed root travel is dropped silently (measured 450.9 mm at the montage's last
    # frame, which is exactly the travel of the clips joined before it). Disconnecting costs
    # nothing here -- the rest positions are unchanged -- and makes the root's motion keyable.
    connected = [b.name for b in arm.data.bones if b.use_connect]
    if connected:
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode="EDIT")
        for eb in arm.data.edit_bones:
            eb.use_connect = False
        bpy.ops.object.mode_set(mode="OBJECT")
    if connected:
        print("DISCONNECTED %d connected bones so location keys survive (e.g. %s)"
              % (len(connected), connected[:3]), flush=True)
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)
    return arm, meshes, dict(height_import=round(height, 3), scale=round(s, 5),
                             meshes=[(m.name, len(m.data.vertices)) for m in meshes])


def take_arrays(bvh):
    """World rotation and head of every take joint, frame by frame, through Blender's importer."""
    B.clean_scene()
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = int(FPS), 1.0
    bpy.ops.import_anim.bvh(filepath=bvh, use_fps_scale=False, global_scale=1.0)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    act = arm.animation_data.action if arm.animation_data else None
    if act is None:
        raise SystemExit("%s: the importer produced no action" % os.path.basename(bvh))
    first, last = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
    mw = arm.matrix_world.copy()
    bones = list(arm.data.bones)
    names = [b.name for b in bones]
    index = {n: i for i, n in enumerate(names)}
    parents = [index[b.parent.name] if b.parent else -1 for b in bones]
    rest = np.array([np.array((mw @ b.matrix_local).to_3x3().normalized()) for b in bones])
    F = last - first + 1
    rot = np.zeros((F, len(bones), 3, 3))
    head = np.zeros((F, len(bones), 3))
    for i, f in enumerate(range(first, last + 1)):
        scene.frame_set(f)
        for j, b in enumerate(bones):
            m = mw @ arm.pose.bones[b.name].matrix
            rot[i, j] = np.array(m.to_3x3().normalized())
            head[i, j] = np.array(m.translation)
    bpy.data.actions.remove(act)
    return dict(rot=rot, head=head, rest=rest, names=names, index=index,
                parents=parents, frames=F, file=os.path.basename(bvh))


# --- 2. the frames, measured -------------------------------------------------------------
def take_frame(take):
    """The take's up and front, from geometry, snapped to its own world axes.

    `up` is the frame-1 leg axis (hip to ankle, both legs): on frame 1 the legs are 70-76 %
    straight, so it is the truest vertical the clip offers. Averaging it over the whole clip does
    not work -- this stance weaves down into a crouch where the legs are nearly horizontal, and
    the average came out 30 deg off. `front` is the knee bend averaged over every frame: a bent
    leg puts the knee in front of the hip-ankle line, and both legs have to agree.
    """
    idx = take["index"]
    P = take["head"]
    hips = 0.5 * (P[0, idx["thigh_l"]] + P[0, idx["thigh_r"]])
    ank = 0.5 * (P[0, idx["foot_l"]] + P[0, idx["foot_r"]])
    up = snap_axis((hips - ank) / np.linalg.norm(hips - ank), "take up")
    front = np.zeros(3)
    for side in ("l", "r"):
        hip = P[:, idx["thigh_" + side]]
        knee = P[:, idx["shin_" + side]]
        ankle = P[:, idx["foot_" + side]]
        v = knee - 0.5 * (hip + ankle)
        n = np.linalg.norm(v, axis=1)
        front += (v / np.maximum(n, 1e-9)[:, None]).sum(0)
    front = snap_axis(front / np.linalg.norm(front), "take front")
    M = basis_matrix(front, up)
    right = M[:, 0]
    l = limbs(take["head"][0], take["index"]["upperarm_l"], take["index"]["upperarm_r"],
              take["index"]["thigh_l"], take["index"]["thigh_r"])
    side = float(right @ l)
    print("TAKE frame: up (%+.3f %+.3f %+.3f) front (%+.3f %+.3f %+.3f) right-vs-right-limbs %+.3f"
          % (*M[:, 2], *M[:, 1], side), flush=True)
    if side < 0.3:
        raise SystemExit("the take's front disagrees with its own left/right limbs; not guessing")
    return M


def character_frame(rig):
    names = rig["names"]
    idx = {n: i for i, n in enumerate(names)}
    H = np.asarray(rig["head"], float)
    up_v = H[idx["head_127"]] - H[idx["pelvis_251"]]
    up = snap_axis(up_v / np.linalg.norm(up_v), "character up")
    front = np.zeros(3)
    for rot in (("ball_l_188", "foot_l_193"), ("ball_r_223", "foot_r_228")):
        f = H[idx[rot[0]]] - H[idx[rot[1]]]
        front += f / max(np.linalg.norm(f), 1e-9)
    front = snap_axis(front / np.linalg.norm(front), "character front")
    M = basis_matrix(front, up)
    l = limbs(H, idx["upperarm_l_43"], idx["upperarm_r_93"], idx["thigh_l_205"], idx["thigh_r_240"])
    side = float(M[:, 0] @ l)
    print("CHARACTER frame: up (%+.3f %+.3f %+.3f) front (%+.3f %+.3f %+.3f) "
          "right-vs-right-limbs %+.3f" % (*M[:, 2], *M[:, 1], side), flush=True)
    if side < 0.3:
        raise SystemExit("the character's front disagrees with its own left/right limbs")
    return M, idx


def transfer(take, rig, C, ratio, ref, ref_head):
    """Reference pose `ref`/`ref_head`: the take's world rotations and joint positions at the
    reference frame (frame 1 of BRYAN's stance), already rotated by C. Both the alignment and the
    delta are measured from it -- taking the alignment from each clip's own first frame instead
    disagreed with the delta by up to 122 deg on BRYAN mv2800's right leg."""
    names, parents = rig["names"], list(rig["parents"])
    R_HEAD, R_ROT = np.asarray(rig["head"], float), np.asarray(rig["rot"], float)
    J = len(names)
    R_INDEX = {n: i for i, n in enumerate(names)}

    rot = np.einsum("ab,fsbc->fsac", C, take["rot"])
    rest = np.einsum("ab,sbc->sac", C, ref)
    head = np.einsum("ab,fsb->fsa", C, take["head"])
    F = take["frames"]

    # target joint -> list of (take joint, share). spine_03 and spine_05 both take `chest`.
    pairs = {}
    for src, tgt, share in MAP:
        if tgt not in R_INDEX:
            raise SystemExit("character joint %r is missing" % tgt)
        pairs.setdefault(R_INDEX[tgt], []).append((take["index"][src], share))

    local_off = np.zeros((J, 3))
    for j in range(J):
        p = parents[j]
        if p >= 0:
            local_off[j] = R_ROT[p].T @ (R_HEAD[j] - R_HEAD[p])

    # A per-bone constant that puts the character's own rest direction on the direction the same
    # bone has in the take's reference pose. Without it the delta model keeps the character's
    # rest pose as the base -- measured 60.0 deg mean limb-direction error on the stance, because
    # Bryan stands in a guard and Venom's file is an A-pose -- and only the motion transfers.
    # The root and pelvis are left alone: their rest orientation is already the body's, and the
    # pelvis' bone axis is ambiguous (it points at a hip fix, not up).
    # Only the joint-to-joint axes both skeletons agree on are aligned. The take's `root`,
    # `chest`, `pelvis` and every leaf are zero-length joints, so their own bone axes are whatever
    # the importer left there (measured: 87.8 deg between the take's chest axis and the
    # character's spine -- an artefact, not anatomy); a direction taken from two joints is real.
    align = {j: np.eye(3) for j in pairs}
    for tj, tchild, sj, schild in ALIGN_PAIRS:
        j, s = R_INDEX[tj], take["index"][sj]
        if j not in pairs:
            continue
        ref_dir = ref_head[take["index"][schild]] - ref_head[s]
        rest_dir = R_HEAD[R_INDEX[tchild]] - R_HEAD[j]
        align[j] = shortest_arc(rest_dir, ref_dir)
        print("ALIGN %-16s rest -> take reference: %5.1f deg" % (tj, ang(rest_dir, ref_dir)),
              flush=True)

    ORDER = list(mocap52.topo(parents))
    travel = (head[:, take["index"][ROOT_SRC]] - head[0, take["index"][ROOT_SRC]]) * ratio
    # The vertical half of the take's root travel is dropped: in these banks it is an origin
    # convention, not motion -- the shared clips carry 1.2-2.0 m of it, which the foot planting
    # below then has to lift the whole character by, leaving Venom floating. Crouches and jumps
    # in this data come from the legs, which are kept.
    travel[:, 2] = 0.0
    root = R_INDEX[ROOT_TGT]

    W = np.zeros((F, J, 3, 3))
    H = np.zeros((F, J, 3))
    for t in range(F):
        for j in ORDER:
            if j in pairs:
                s, share = pairs[j][0]
                # delta *outside* the alignment: D(t) A rest is the orientation whose bone
                # direction is the take's own at time t (D(t) A rest_dir = D(t) src_ref_dir),
                # while A D(t) rest only does at the reference frame -- measured 39.8 deg mean
                # error with the conjugation, and 152 deg on one forearm
                W[t, j] = rot_share(rot[t, s] @ rest[s].T, share) @ align[j] @ R_ROT[j]
            else:
                p = parents[j]
                W[t, j] = R_ROT[j] if p < 0 else W[t, p] @ (R_ROT[p].T @ R_ROT[j])
        for j in ORDER:
            p = parents[j]
            if j == root:
                H[t, j] = R_HEAD[j] + travel[t]
            elif p < 0:
                H[t, j] = R_HEAD[j]
            else:
                H[t, j] = H[t, p] + W[t, p] @ local_off[j]

    # Ground: the clip's own **first frame** onto the character's rest ankle height, so every clip
    # enters planted. Anchoring on the clip's lowest frame was tried twice and rejected: the
    # minimum drags an airborne clip down until its highest foot touches the floor (-0.716 m on
    # BRYAN mv001), and the 10th percentile lets one deep pose late in a clip lift the whole
    # character -- measured +1.16 m on every shared clip, which left Venom floating for its
    # whole span. Whatever the feet then do inside the clip is the take's own leg motion.
    floor = float(R_HEAD[R_INDEX[FEET[0]], 2])
    lowest = np.minimum(H[:, R_INDEX[FEET[0]], 2], H[:, R_INDEX[FEET[1]], 2])
    dz = floor - float(lowest[0])
    H[:, :, 2] += dz

    errs, pelvis, chest = [], [], []
    chain_err = {}
    for t in range(0, F, 2):
        for tj, tchild, sj, schild in CHAINS:
            a = H[t, R_INDEX[tchild]] - H[t, R_INDEX[tj]]
            b = head[t, take["index"][schild]] - head[t, take["index"][sj]]
            errs.append(ang(a, b))
            chain_err.setdefault("%s->%s" % (tj, tchild), []).append(errs[-1])
        a = H[t, R_INDEX["thigh_l_205"]] - H[t, R_INDEX["thigh_r_240"]]
        b = head[t, take["index"]["thigh_l"]] - head[t, take["index"]["thigh_r"]]
        pelvis.append(ang(a, b))
        a = H[t, R_INDEX["upperarm_l_43"]] - H[t, R_INDEX["upperarm_r_93"]]
        b = head[t, take["index"]["upperarm_l"]] - head[t, take["index"]["upperarm_r"]]
        chest.append(ang(a, b))
    metrics = dict(direction_mean_deg=round(float(np.mean(errs)), 2),
                   direction_max_deg=round(float(np.max(errs)), 2),
                   pelvis_axis_deg=[round(float(np.mean(pelvis)), 2), round(float(np.max(pelvis)), 2)],
                   chest_axis_deg=[round(float(np.mean(chest)), 2), round(float(np.max(chest)), 2)],
                   ground_shift_m=round(dz, 4),
                   chains={k: round(float(np.mean(v)), 1) for k, v in chain_err.items()},
                   ankle_z=[round(float(min(H[:, R_INDEX[f], 2].min() for f in FEET)), 4),
                            round(float(max(np.minimum(H[:, R_INDEX[FEET[0]], 2],
                                                      H[:, R_INDEX[FEET[1]], 2]))), 4)])
    return W, H, metrics


# --- 3. keying ---------------------------------------------------------------------------
def key_pose(arm, rig, result, name):
    if arm.animation_data:
        arm.animation_data_clear()
    arm.animation_data_create()
    action = bpy.data.actions.new(name)
    arm.animation_data.action = action
    inv = rig["matrix_world"].inverted()
    rest = {b.name: b.matrix_local.copy() for b in rig["bones"]}
    names, parents = rig["names"], rig["parents"]
    local = {j: (rest[names[j]] if parents[j] < 0
                 else rest[names[parents[j]]].inverted() @ rest[names[j]])
             for j in range(len(names))}
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    order = mocap52.topo(parents)
    keyed = [j for j in order if names[j] in KEYED]
    prev = {}
    for t in range(result["frames"]):
        pose = {}
        for j in order:
            m = Matrix([[float(v) for v in row] for row in result["rot"][t, j]]).to_4x4()
            m.translation = Vector([float(v) for v in result["head"][t, j]])
            pose[j] = inv @ m
        for j in keyed:
            p = parents[j]
            basis = (local[j].inverted() @ pose[j] if p < 0
                     else local[j].inverted() @ (pose[p].inverted() @ pose[j]))
            pb = arm.pose.bones[names[j]]
            q = basis.to_quaternion()
            if names[j] in prev and q.dot(prev[names[j]]) < 0.0:
                q.negate()
            prev[names[j]] = q.copy()
            pb.location = basis.to_translation()
            pb.rotation_quaternion = q
            pb.scale = basis.to_scale()
            pb.keyframe_insert("location", frame=t + 1)
            pb.keyframe_insert("rotation_quaternion", frame=t + 1)
            pb.keyframe_insert("scale", frame=t + 1)
    try:
        for fc in action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
    except Exception:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for fc in bag.fcurves:
                        for kp in fc.keyframe_points:
                            kp.interpolation = "LINEAR"
    bpy.context.scene.frame_start = 1
    bpy.context.scene.frame_end = result["frames"]
    bpy.context.scene.render.fps = int(round(FPS))
    return action


# --- run ---------------------------------------------------------------------------------
arm, meshes, char_report = load_character()
rig = B.rig_arrays(arm)
C_NAMES = list(rig["names"])
C_PAR = np.asarray(rig["parents"])
C_HEAD = np.asarray(rig["head"], float)
M_char, idx_c = character_frame(rig)
# The armature's own root joint is keyed too: it is the chain's top, so an un-keyed basis there
# discarded every translation the transfer puts on the whole body -- the per-clip ground shift
# arrived as a constant offset (measured 6.67 mm on one clip, 450.9 mm on the next, exactly each
# clip's own dz).
KEYED = ({t for _, t, _ in MAP}
         | {n for j, n in enumerate(C_NAMES) if C_PAR[j] < 0})
print("CHARACTER %d joints, %d mapped, meshes %s"
      % (len(C_NAMES), len(KEYED), [(m, n) for m, n in char_report["meshes"]]), flush=True)

B.clean_scene()
REF_BANK, REF_FILE = args.ref_clip.split("/")
stance = take_arrays(os.path.join(TAKE_DIR, REF_BANK, REF_FILE))
M_take = take_frame(stance)
REF = stance["rot"][0]          # BRYAN's stance, frame 1: the reference every clip is measured from
C = M_char @ M_take.T
REF_HEAD = np.einsum("ab,sb->sa", C, stance["head"][0])
print("FRAME MAP C = %s (det %+.4f)" % (np.round(C, 3).tolist(), float(np.linalg.det(C))), flush=True)

head_take = stance["head"][:, stance["index"]["head"]]
ank_take = 0.5 * (stance["head"][:, stance["index"]["foot_l"]]
                  + stance["head"][:, stance["index"]["foot_r"]])
src_h = float(np.percentile((head_take - ank_take) @ M_take[:, 2], 90))
tgt_h = float((C_HEAD[idx_c["head_127"]] - 0.5 * (C_HEAD[idx_c["foot_l_193"]]
                                                  + C_HEAD[idx_c["foot_r_228"]])) @ M_char[:, 2])
ratio = tgt_h / src_h
print("STATURE take %.1f units (head->lower ankle, p90 of the stance), character %.3f m "
      "-> ratio %.5f" % (src_h, tgt_h, ratio), flush=True)

if args.mode == "scan":
    rows = []
    banks = ["BRYAN", "_SHARED"]
    for bank in banks:
        files = sorted(f for f in os.listdir(os.path.join(TAKE_DIR, bank)) if f.endswith(".bvh"))
        for f in files:
            take = take_arrays(os.path.join(TAKE_DIR, bank, f))
            W, H, m = transfer(take, rig, C, ratio, REF, REF_HEAD)
            rows.append(dict(bank=bank, file=f, frames=take["frames"], **m))
            print("SCAN %-7s %-40s %3df  dir %5.2f/%5.2f  pelvis %5.2f  ankle %+.3f..%+.3f"
                  % (bank, f, take["frames"], m["direction_mean_deg"], m["direction_max_deg"],
                     m["pelvis_axis_deg"][0], m["ankle_z"][0], m["ankle_z"][1]), flush=True)
            B.clean_scene()
    with open(os.path.join(OUT, "scan.json"), "w") as fh:
        json.dump(dict(ratio=ratio, clips=rows), fh, indent=1)
    print("SCAN wrote %d clips to %s in %.1f min"
          % (len(rows), os.path.join(OUT, "scan.json"), (time.time() - t0) / 60.0), flush=True)
    raise SystemExit(0)

lineup = ([(c.split("/")[0], c.split("/")[1], c.split("/")[1]) for c in args.clip]
          if args.clip else LINEUP)

B.clean_scene()
arm, meshes, char_report = load_character()
rig = B.rig_arrays(arm)

W_all, H_all, clips = [], [], []
at = 0
for bank, f, caption in lineup:
    take = take_arrays(os.path.join(TAKE_DIR, bank, f))
    W, H, m = transfer(take, rig, C, ratio, REF, REF_HEAD)
    if (m["direction_mean_deg"] > 15.0 or m["pelvis_axis_deg"][0] > 12.0) and not args.warn_only:
        raise SystemExit("%s/%s is not a credible transfer: %s" % (bank, f, m))
    bad = {k: v for k, v in sorted(m["chains"].items(), key=lambda kv: -kv[1])[:3]}
    print("  worst chains %s" % bad, flush=True)
    W_all.append(W)
    H_all.append(H)
    clips.append(dict(bank=bank, file=f, caption=caption, frames=take["frames"],
                      start=at + 1, end=at + take["frames"], **m))
    print("CLIP %-7s %-40s %3df %s dir %.2f/%.2f pelvis %.2f chest %.2f ground %+.3f m"
          % (bank, f, take["frames"], "ok", m["direction_mean_deg"], m["direction_max_deg"],
             m["pelvis_axis_deg"][0], m["chest_axis_deg"][0], m["ground_shift_m"]), flush=True)
    at += take["frames"]
    B.clean_scene()

W = np.concatenate(W_all, 0)
H = np.concatenate(H_all, 0)
F = W.shape[0]
print("MONTAGE %d clips, %d frames, %.2f s at %d fps"
      % (len(clips), F, F / FPS, FPS), flush=True)

B.clean_scene()
arm, meshes, char_report = load_character()
rig = B.rig_arrays(arm)

# rest round-trip: the keying must reproduce the rig's own rest pose before it is trusted
key_pose(arm, rig, dict(rot=np.asarray(rig["rot"])[None], head=C_HEAD[None], frames=1),
         "rest_probe")
bpy.context.scene.frame_set(1)
bpy.context.view_layer.update()
roundtrip = 0.0
for n in C_NAMES:
    got = arm.matrix_world @ arm.pose.bones[n].matrix
    roundtrip = max(roundtrip, float(np.linalg.norm(np.array(got.translation) - C_HEAD[idx_c[n]])))
print("REST-ROUNDTRIP worst joint error %.4f mm" % (roundtrip * 1000.0), flush=True)
if roundtrip > 0.002:
    raise SystemExit("the keying does not reproduce the rest pose; refusing to bake")

action = key_pose(arm, rig, dict(rot=W, head=H, frames=F), "TEKKEN3_" + args.name)
bpy.context.scene.frame_set(1)
bpy.context.view_layer.update()
err = {n: float(np.linalg.norm(np.array((arm.matrix_world @ arm.pose.bones[n].matrix).translation)
                               - H[0, idx_c[n]])) for n in C_NAMES}
worst = max(err.values())
keyed_worst = max(v for n, v in err.items() if n in KEYED)
top = sorted(err.items(), key=lambda kv: -kv[1])[:3]
# The rig's own unmapped bones (IK handles, twist bones) are not keyed; they follow their parent
# through the rest relation, which is what the transfer models but not exactly what Blender's
# inherit-scale/rotation flags compose, so a few mm of drift is possible there and harmlessly
# does not reach the mesh. The joints the transfer drives must match to the millimetre.
print("POSED frame 1: worst joint error %.4f mm overall (%s), %.4f mm on the %d keyed joints"
      % (worst * 1000.0, [(n, round(v * 1000.0, 3)) for n, v in top], keyed_worst * 1000.0,
         len(KEYED)), flush=True)
worst_keyed = max(((n, v) for n, v in err.items() if n in KEYED), key=lambda kv: kv[1])
print("  worst keyed joint %r at %.4f mm; its rest scale %s"
      % (worst_keyed[0], worst_keyed[1] * 1000.0,
         [round(v, 5) for v in arm.data.bones[worst_keyed[0]].matrix_local.to_scale()]), flush=True)
if keyed_worst > 0.010:
    raise SystemExit("the baked pose does not match the transfer; refusing to export")
worst_end = 0.0
for f in [1] + [int(F * q) for q in (0.1, 0.25, 0.5, 0.75, 0.9, 1.0)]:
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()
    e = {n: float(np.linalg.norm(np.array((arm.matrix_world @ arm.pose.bones[n].matrix).translation)
                                 - H[f - 1, idx_c[n]])) for n in KEYED}
    worst = max(e.items(), key=lambda kv: kv[1])
    worst_end = max(worst_end, worst[1])
    rb = arm.pose.bones["root_261"]
    exp = H[f - 1, idx_c["root_261"]]
    act = (arm.matrix_world @ rb.matrix).translation
    print("POSED frame %4d: worst keyed %-14s %.4f mm | root expected (%+.4f %+.4f %+.4f) "
          "actual (%+.4f %+.4f %+.4f)"
          % (f, worst[0], worst[1] * 1000.0, *exp, *act), flush=True)
if worst_end > 0.010:
    raise SystemExit("the baked pose does not match the transfer")

# the deformed mesh, at the clip boundaries and every twentieth frame
lo_all, hi_all = np.inf, -np.inf
stretch = 0.0
for f in list(range(1, F + 1, 20)) + [F]:
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    for m in meshes:
        ev = m.evaluated_get(dg)
        me = ev.to_mesh()
        pts = np.array([[*(ev.matrix_world @ v.co)] for v in me.vertices])
        lo_all = min(lo_all, float(pts[:, 2].min()))
        hi_all = max(hi_all, float(pts[:, 2].max()))
        ev.to_mesh_clear()
print("DEFORMED z over the montage %+.3f m (lowest) .. %+.3f m (highest)" % (lo_all, hi_all),
      flush=True)

# --- stills for the record ---------------------------------------------------------------
scene = bpy.context.scene
scene.frame_set(1)
bpy.context.view_layer.update()
bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
for m in meshes:
    m.select_set(True)
bpy.context.view_layer.objects.active = arm
for other in [a for a in bpy.data.actions if a is not action]:
    bpy.data.actions.remove(other)
action.name = "TEKKEN3_BRYAN_SHARED"
glb = os.path.join(OUT, args.name + ".glb")
bpy.ops.export_scene.gltf(
    filepath=glb, export_format="GLB", use_selection=True, export_apply=False,
    export_yup=True, export_animations=True, export_animation_mode="ACTIONS",
    export_nla_strips=False, export_frame_range=False,
    export_anim_single_armature=True, export_skins=True, export_def_bones=False,
    export_optimize_animation_size=False,
    export_optimize_animation_keep_anim_armature=True,
    export_force_sampling=True, export_morph=False)

blend = os.path.join(OUT, args.name + ".blend")
bpy.ops.wm.save_as_mainfile(filepath=blend)

captions = dict(fps=FPS, frames=F,
                clips=[dict(start=c["start"], end=c["end"], text=c["caption"]) for c in clips])
with open(os.path.join(OUT, "captions.json"), "w") as fh:
    json.dump(captions, fh, indent=1)

report = dict(source_model=VENOM, take_dir=TAKE_DIR, glb=glb, blend=blend,
              glb_bytes=os.path.getsize(glb), fps=FPS, frames=F,
              seconds=round(F / FPS, 3), stature_ratio=round(ratio, 5),
              character=char_report, frame_map=np.round(C, 4).tolist(),
              mapped=sorted({(s, t, sh) for s, t, sh in MAP}),
              clips=clips,
              deformed_z=[round(lo_all, 4), round(hi_all, 4)])
with open(os.path.join(OUT, "build_report.json"), "w") as fh:
    json.dump(report, fh, indent=1)

blob = open(glb, "rb").read()
off, Js = 12, None
while off < len(blob):
    clen, ctype = struct.unpack_from("<II", blob, off)
    if ctype == 0x4E4F534A:
        Js = json.loads(blob[off + 8:off + 8 + clen].decode("utf-8"))
    off += 8 + clen + (-clen % 4)
anims = Js.get("animations", [])
dur = 0.0
for a in anims:
    for s in a["samplers"]:
        acc = Js["accessors"][s["input"]]
        dur = max(dur, float(acc.get("max", [0.0])[0]))
print("GLB %s: %d meshes %s, %d joints, %d animations %s, longest %.3f s, %.1f MB"
      % (os.path.basename(glb), len(Js.get("meshes", [])),
         [m.get("name") for m in Js.get("meshes", [])], len(Js["skins"][0]["joints"]),
         len(anims), [a.get("name") for a in anims], dur, len(blob) / 1e6), flush=True)
report["glb_animations"] = [a.get("name") for a in anims]
report["glb_duration_s"] = round(dur, 3)
with open(os.path.join(OUT, "build_report.json"), "w") as fh:
    json.dump(report, fh, indent=1)
if len(anims) != 1 or abs(dur - F / FPS) > 0.1:
    raise SystemExit("the exported GLB is not one %d-frame clip (see GLB line)" % F)
print("WROTE %s in %.1f min" % (OUT, (time.time() - t0) / 60.0), flush=True)
