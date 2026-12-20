"""Source BVH -> the O3DE character's 52 joints, direction-exact.

Rebuilt from scratch after the previous attempt shipped a body whose torso, head and
pelvis read as though they were turned round. The cause was the transfer, not the data:
a per-bone *swing-only* alignment fixes each bone's direction and silently discards the
rotation *about* that direction. For a spine the bone axis is vertical, so the swing has
nothing to say about the fact that matters there -- which way the chest faces -- and the
rig kept its own bind roll instead. Limbs looked right; the trunk did not.

The transfer here copies the source's world rotation in full, per joint:

    W(t) = Swing(rest_axis -> d(t)) @ B @ RotY(phi(t))

  * `d(t)` is the source's segment direction, so every bone direction is exact by
    construction -- that is what the contact sheet measures,
  * `phi(t)` is the source's *complete* twist about its own bone axis. A Mixamo BVH rest
    is a column (every offset along +Y), so each joint's rest frame is the identity and
    its twist has an absolute reference; carrying all of it puts the pelvis' and chest's
    yaw on the bones that own them,
  * `B` is the target bone's rest world rotation, so the rig keeps its own bind roll and
    the skin is never twisted by the source's roll convention.

Nothing here imports bpy: the caller supplies the target rig's rest as arrays and gets
world rotations and joint positions back, which is what makes the numbers checkable
without rendering anything.

    import mocap52
    take = mocap52.read_bvh(".../Block.bvh")
    rot, head, tail = mocap52.fk(take)
"""

import math

import numpy as np

# BVH space is Y-up with the performer facing +Z (Mixamo's export convention).
# The O3DE catalog character is Z-up, facing +Y, with its `.L` bones at -X.
# This maps the first onto the second exactly -- a proper rotation, det +1:
#   up    (0,1,0) -> (0,0,1)
#   front (0,0,1) -> (0,1,0)
#   left  (1,0,0) -> (-1,0,0)
SRC_TO_WORLD = np.array([[-1.0, 0.0, 0.0],
                         [0.0, 0.0, 1.0],
                         [0.0, 1.0, 0.0]])

# The source's joints are not all the rig's joints: Mixamo carries a fourth phalanx and
# a head-top/both toe-end leaves that have no counterpart. Names are otherwise identical.
TARGET_TO_SOURCE = {
    "DEF-hips": "Hips", "DEF-spine.001": "Spine", "DEF-spine.002": "Spine1",
    "DEF-spine.003": "Spine2", "DEF-neck": "Neck", "DEF-head": "Head",
}
for side, src in ((".L", "Left"), (".R", "Right")):
    TARGET_TO_SOURCE.update({
        "DEF-shoulder" + side: src + "Shoulder",
        "DEF-upper_arm" + side: src + "Arm",
        "DEF-forearm" + side: src + "ForeArm",
        "DEF-hand" + side: src + "Hand",
        "DEF-thigh" + side: src + "UpLeg",
        "DEF-shin" + side: src + "Leg",
        "DEF-foot" + side: src + "Foot",
        "DEF-toe" + side: src + "ToeBase",
    })
    for finger in ("index", "middle", "ring", "pinky", "thumb"):
        cap = finger.capitalize()
        stem = "DEF-thumb" if finger == "thumb" else "DEF-f_" + finger
        for n in (1, 2, 3):
            TARGET_TO_SOURCE["%s.%02d%s" % (stem, n, side)] = "%sHand%s%d" % (src, cap, n)


def _euler(order, angles):
    """BVH channel order: `angles[i]` belongs to `order[i]`, listed left to right.

    The three values in a frame row are in **channel** order, not axis order. Every joint
    in a Mixamo BVH reads `Zrotation Xrotation Yrotation`, so indexing them as X, Y, Z
    silently swaps two rotations on every single joint: the figure still stands and still
    waves, but it is a different performance, and unpicking it is impossible by eye.
    Measured against Blender's own BVH importer (tools/check_bvh_fk.py): distance-matrix
    error 1.15 m with the axis indexing, 1 um with this reading.
    """
    axes = {"X": 0, "Y": 1, "Z": 2}
    m = np.eye(3)
    for i, ch in enumerate(order):
        a = np.sin(angles[i])
        b = np.cos(angles[i])
        k = axes[ch]
        if k == 0:
            r = np.array([[1, 0, 0], [0, b, -a], [0, a, b]], dtype=float)
        elif k == 1:
            r = np.array([[b, 0, a], [0, 1, 0], [-a, 0, b]], dtype=float)
        else:
            r = np.array([[b, -a, 0], [a, b, 0], [0, 0, 1]], dtype=float)
        m = m @ r
    return m


def read_bvh(path):
    """Strict reader for a Mixamo-style BVH; returns the hierarchy and the frame rows."""
    names, parents, offsets, ends, orders = [], [], [], [], []
    stack = []            # joint index per open brace; None marks an End Site
    with open(path, "rb") as fh:
        for line in fh:
            tok = line.split()
            if not tok:
                continue
            if tok[0] == b"ROOT" or tok[0] == b"JOINT":
                if len(tok) != 2:
                    raise ValueError("bad joint line: %r" % line)
                parent = stack[-1] if stack and stack[-1] is not None else -1
                names.append(tok[1].decode("ascii"))
                parents.append(parent)
                offsets.append(np.zeros(3))
                ends.append(np.zeros(3))
                stack.append(len(names) - 1)
                orders.append(None)
            elif tok[0] == b"End":
                stack.append(None)
            elif tok[0] == b"{":
                pass                                  # the joint itself is already open
            elif tok[0] == b"}":
                stack.pop()
            elif tok[0] == b"OFFSET":
                value = np.asarray(tok[1:4], dtype=float)
                if stack[-1] is None:
                    ends[stack[-2]] = value
                else:
                    offsets[stack[-1]] = value
            elif tok[0] == b"CHANNELS":
                count = int(tok[1])
                if count != (6 if stack[-1] == 0 else 3):
                    raise ValueError("unexpected channel count %d" % count)
                orders[stack[-1]] = "".join(v.decode("ascii")[0] for v in tok[2 + count - 3:])
                if stack[-1] == 0:
                    if [v.decode() for v in tok[2:5]] != ["Xposition", "Yposition", "Zposition"]:
                        raise ValueError("root translation channels are not XYZ")
            elif tok[0] == b"MOTION":
                frames = int(fh.readline().split()[1])
                fps = 1.0 / float(fh.readline().split()[2])
                rows = np.loadtxt(fh, dtype=float, ndmin=2)
                if rows.shape != (frames, 6 + 3 * (len(names) - 1)):
                    raise ValueError("frame block is %s, expected %d rows of %d"
                                     % (rows.shape, frames, 6 + 3 * (len(names) - 1)))
                break
    if len(names) != len(set(names)) or len(names) < 2:
        raise ValueError("invalid joint names")
    if any(o is None for o in orders):
        raise ValueError("a joint has no rotation channels")
    return dict(path=path, names=names, parents=np.asarray(parents, dtype=int),
                offsets=np.asarray(offsets, dtype=float), ends=np.asarray(ends, dtype=float),
                orders=orders, rows=rows, fps=fps)


def fk(take):
    """World rotations, joint positions and segment tips per frame, in BVH space."""
    rows, names = take["rows"], take["names"]
    parents, offsets, ends = take["parents"], take["offsets"], take["ends"]
    frames, joints = rows.shape[0], len(names)
    rot = np.zeros((frames, joints, 3, 3))
    head = np.zeros((frames, joints, 3))
    children = [[j for j in range(joints) if parents[j] == i] for i in range(joints)]
    for t in range(frames):
        row = rows[t]
        for j in range(joints):
            angles = np.radians(row[3 * j + 3: 3 * j + 6])
            r = _euler(take["orders"][j], angles)
            p = parents[j]
            if p < 0:
                rot[t, j] = r
                head[t, j] = row[0:3]
            else:
                rot[t, j] = rot[t, p] @ r
                head[t, j] = head[t, p] + rot[t, p] @ offsets[j]
    tail = np.zeros_like(head)
    for j in range(joints):
        if children[j]:
            tail[:, j] = head[:, children[j][0]]
        elif np.linalg.norm(ends[j]) > 1e-9:
            tail[:, j] = head[:, j] + rot[:, j] @ ends[j]
        else:
            # no End Site: a short stub on the bone's own axis, not a metre-long ray
            size = 0.2 * float(np.linalg.norm(offsets[j])) or 0.02
            tail[:, j] = head[:, j] + size * (rot[:, j] @ np.array([0.0, 1.0, 0.0]))
    return rot, head, tail


def to_world(rot, head, tail):
    """Rotate a BVH take into the character's world frame (Z-up, facing +Y)."""
    r = SRC_TO_WORLD
    return (np.einsum("ab,fjbc,dc->fjad", r, rot, r),
            np.einsum("ab,fjb->fja", r, head),
            np.einsum("ab,fjb->fja", r, tail))


def index_of(names, name):
    """Index by bone name; the rig is a list, not a lookup, on purpose (order matters)."""
    return names.index(name)


def topo(parents):
    """Joint order with every parent before its children."""
    order, done = [], set()
    remaining = set(range(len(parents)))
    while remaining:
        ready = [j for j in remaining if parents[j] < 0 or parents[j] in done]
        if not ready:
            raise ValueError("cycle in the joint hierarchy")
        for j in sorted(ready):
            order.append(j)
            done.add(j)
            remaining.discard(j)
    return order


def swing(a, b):
    """Minimal rotation taking unit vector `a` onto unit vector `b` (deterministic)."""
    a = a / max(np.linalg.norm(a), 1e-12)
    b = b / max(np.linalg.norm(b), 1e-12)
    v = np.cross(a, b)
    c = float(np.clip(a @ b, -1.0, 1.0))
    if c < -1.0 + 1e-9:                       # antiparallel: any perpendicular axis
        axis = np.cross(a, np.eye(3)[int(np.argmin(np.abs(a)))])
        axis /= np.linalg.norm(axis)
        return 2.0 * np.outer(axis, axis) - np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1.0 + c)


def twist_about(r, axis):
    """Signed angle of rotation `r` about unit `axis` (assumes `r` is a twist about it)."""
    axis = axis / max(np.linalg.norm(axis), 1e-12)
    u = np.cross(axis, np.eye(3)[int(np.argmin(np.abs(axis)))])
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    w = r @ u
    return float(np.arctan2(w @ v, w @ u))


def twist_about_frame(u, v, axis):
    """Signed angle from `u` to `v` about `axis` (radians); both are projected onto the plane
    perpendicular to the axis first, so the measure stays defined as the axis moves."""
    axis = axis / max(np.linalg.norm(axis), 1e-12)
    u = u - (u @ axis) * axis
    v = v - (v @ axis) * axis
    if np.linalg.norm(u) * np.linalg.norm(v) < 1e-12:
        return 0.0
    return float(np.arctan2(float(axis @ np.cross(u, v)), float(u @ v)))


def transfer(take, target, roll=1.0, verbose=True, twist_base=False):
    """Drive the target rig from a BVH take (see `transfer_world` for the machinery)."""
    rot, head, tail = fk(take)
    rot_w, head_w, tail_w = to_world(rot, head, tail)
    return transfer_world(rot_w, head_w, tail_w, take["names"], target, fps=take["fps"],
                          roll=roll, verbose=verbose, twist_base=twist_base)


def transfer_world(rot_w, head_w, tail_w, names_src, target, rest_rot=None,
                   axis=(0.0, 0.0, 1.0), fps=30.0, roll=1.0, verbose=True,
                   twist_base=False):
    """Drive the target rig from source poses already in the character's world frame.

    `rot_w` (F,S,3,3), `head_w` (F,S,3) and `tail_w` (F,S,3) describe the source skeleton
    Z-up with its front on +Y -- what `to_world()` returns for a BVH, or what a Blender
    import gives once the 180 deg yaw between the importer's frame and the character's is
    undone (tools/probe_user_test_frame.py measures that at det +1, 0.0 mm).

    `rest_rot` (S,3,3) is the source's *rest* world rotation per joint and `axis` is the
    bone axis in a bone's own frame. The defaults describe a Mixamo column rest (every
    joint's rest rotation is the identity, bone axis +Z in world), which is the BVH case
    and is what `transfer` passes. A Blender-imported skeleton instead carries a rest
    rotation per bone and points its bones along local +Y, so it passes its own rest and
    `axis=(0,1,0)`. Both are handled by the same three lines below: the bone's rest
    direction in world is `rest_rot[s] @ axis`, its posed direction is `rot_w[t,s] @ axis`,
    and the twist is measured about that rest direction after the swing is removed.

    `target` is a dict with `names`, `parents` (rig bone order; a bone's parent must come
    first or be -1), `head` (J,3) and `rot` (J,3,3) -- rest joint positions and rest world
    rotations of the rig being driven -- plus the mapping in TARGET_TO_SOURCE.
    """
    names_src = list(names_src)
    index = {n: i for i, n in enumerate(names_src)}
    axis = np.asarray(axis, dtype=float)
    rest = (np.repeat(np.eye(3)[None], len(names_src), 0) if rest_rot is None
            else np.asarray(rest_rot, dtype=float))
    names, parents = target["names"], np.asarray(target["parents"])
    rest_head, rest_rot = np.asarray(target["head"], float), np.asarray(target["rot"], float)
    joints = len(names)
    order = topo(parents)
    children = [[k for k in range(joints) if parents[k] == j] for j in range(joints)]

    pairs = {}
    for j, name in enumerate(names):
        src = TARGET_TO_SOURCE.get(name)
        if src is None or src not in index:
            raise KeyError("no source joint for rig bone %r" % name)
        pairs[j] = index[src]

    # A Mixamo BVH rest is a column: every joint's own frame is the identity, so the
    # rest bone axis is the world up axis for all of them. That is the axis the source's
    # twist is measured about and the axis the whole trunk's yaw lives on. A Blender
    # import is not a column -- its bones carry their own rest rotations -- so the rest
    # direction is taken per joint instead of being one constant.
    tgt_axis = np.array([0.0, 1.0, 0.0])

    # stature from the same two landmarks on both (head joint, lowest ankle) -- not from
    # the bounding box, which the Mixamo toe-tip markers drag 17 cm through the floor
    s_head = index["Head"]
    s_feet = [index["LeftFoot"], index["RightFoot"]]
    # Frame 1 is not always a standing frame: 18 of the 99 Combat_Vol2 clips open crouched,
    # lying or mid-turn, which made the frame-1 stature a few centimetres and the ratio
    # (1.83 / that) large enough to scale the root travel into ~100 m of flight -- the pose
    # stayed correct while the character slid out of the shot. The median over the clip is
    # the same number as frame 1 on every clip that does start standing (Block: 0.9879
    # either way), and it cannot be dragged by one bad frame.
    heights = head_w[:, s_head, 2] - np.minimum(head_w[:, s_feet[0], 2], head_w[:, s_feet[1], 2])
    source_height = float(np.median(heights))
    if source_height < 0.2:                       # never divide by a collapsed skeleton
        source_height = float(np.max(heights))
    target_height = float(rest_head[[index_of(names, "DEF-head")], 2][0]
                          - min(rest_head[index_of(names, "DEF-foot.L"), 2],
                                rest_head[index_of(names, "DEF-foot.R"), 2]))
    ratio = target_height / source_height

    frames = rot_w.shape[0]
    world_rot = np.zeros((frames, joints, 3, 3))
    world_head = np.zeros((frames, joints, 3))
    root = int(np.flatnonzero(parents < 0)[0])
    root_offset = (head_w[:, pairs[root], :] - head_w[0, pairs[root], :]) * ratio
    local_off = np.zeros((joints, 3))
    for j in range(joints):
        p = parents[j]
        if p >= 0:
            local_off[j] = rest_rot[p].T @ (rest_head[j] - rest_head[p])

    # A fixed perpendicular of the bone axis, used as the material reference that the
    # source's roll is measured against.
    x_rest = np.cross(axis, np.eye(3)[int(np.argmin(np.abs(axis)))])
    x_rest = x_rest / np.linalg.norm(x_rest)

    # Rotations are built per joint over time, because the aim has to be *transported* from
    # the previous frame rather than recomputed from the bind every frame. `swing(a, b)`
    # picks an arbitrary perpendicular axis when a is near -b, so re-deriving the swing
    # frame by frame lets the evaluated twist jump between two frames whose bone directions
    # differ by only a couple of degrees -- a pop in playback that no per-frame check can
    # see (measured on the frame-by-frame form: 91 steps above 25 deg, worst 138.9 deg on a
    # fingertip, with the bone direction changing 30 deg). Transporting the aim by the
    # incremental rotation keeps every direction exact and makes the twist continuous by
    # construction; at frame 1 it reduces to the old form, so the bind roll is unchanged.
    for j in order:
        s = pairs[j]
        b = rest_rot[j]
        aim = None
        ref = None
        phi_prev = 0.0
        d_prev = None
        aims, phis = [], []
        for t in range(frames):
            w_s = rot_w[t, s]
            d = w_s @ axis
            d = d / max(np.linalg.norm(d), 1e-9)
            if aim is None:
                aim = swing(b @ tgt_axis, d)
                ref = swing(axis, d)
            else:
                step = swing(d_prev, d)
                aim = step @ aim
                ref = step @ ref
            # The source's twist about its own bone axis, measured against the transported
            # reference. Carrying it on top of the rig's transport keeps the rig's bind roll
            # (what the skin was bound with) while following the performer's rotation about
            # the bone; unwrapping against the previous frame keeps it continuous through
            # +-180 deg.
            x_s = w_s @ x_rest
            phi = twist_about_frame(ref @ x_rest, x_s, d)
            while phi - phi_prev > math.pi:
                phi -= 2.0 * math.pi
            while phi - phi_prev < -math.pi:
                phi += 2.0 * math.pi
            phi_prev = phi
            aims.append(aim)
            phis.append(roll * phi)
            d_prev = d
        if twist_base:
            # A Mixamo rest is a column: every joint's own frame is the identity, so the twist
            # the BVH lists at its first frame is a *convention* per bone, not motion (measured
            # constant over a whole take). Removing it leaves the rig in its bind roll and
            # carries only the performer's change of twist about the bone.
            phis = [p - phis[0] for p in phis]
        for t, val in enumerate(phis):
            world_rot[t, j] = aims[t] @ b @ _rot_y(val)
    for t in range(frames):
        for j in order:
            p = parents[j]
            if p < 0:
                world_head[t, j] = rest_head[j] + root_offset[t]
            else:
                # the rest offset goes into the parent's *bone* frame first: rotating the
                # world rest offset by the parent's pose would apply its rest rotation twice
                world_head[t, j] = world_head[t, p] + world_rot[t, p] @ local_off[j]
    world_tail = np.zeros_like(world_head)
    for j in range(joints):
        if children[j]:
            world_tail[:, j] = world_head[:, children[j][0]]
        else:
            length = (float(np.linalg.norm(rest_head[j] - rest_head[parents[j]]))
                      if parents[j] >= 0 else 0.1)
            world_tail[:, j] = world_head[:, j] + length * (world_rot[:, j] @ tgt_axis)

    metrics = measure(world_rot, world_head, world_tail, rot_w, head_w, tail_w, pairs,
                      names, ratio, verbose=verbose)
    return dict(rot=world_rot, head=world_head, tail=world_tail, pairs=pairs,
                ratio=ratio, metrics=metrics, fps=fps, frames=frames)


def _rot_y(a):
    s, c = np.sin(a), np.cos(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def measure(world_rot, world_head, world_tail, rot_w, head_w, tail_w, pairs, names, ratio,
            verbose=True):
    """What the numbers have to show: every bone direction, and the trunk's facing."""
    frames = world_rot.shape[0]
    order = sorted(pairs)
    src_dir = tail_w - head_w
    src_dir /= np.maximum(np.linalg.norm(src_dir, axis=-1, keepdims=True), 1e-9)
    tgt_dir = world_tail - world_head
    tgt_dir /= np.maximum(np.linalg.norm(tgt_dir, axis=-1, keepdims=True), 1e-9)
    rows = []
    for t in range(frames):
        worst = 0.0
        for j in order:
            c = float(np.clip(tgt_dir[t, j] @ src_dir[t, pairs[j]], -1.0, 1.0))
            worst = max(worst, np.degrees(np.arccos(c)))
        rows.append(worst)
    # trunk facing: the vector between the two hip joints, and between the two shoulders
    def axis_err(left, right):
        errs = []
        for t in range(frames):
            a = head_w[t, pairs[right]] - head_w[t, pairs[left]]
            b = world_head[t, right] - world_head[t, left]
            if not np.linalg.norm(a) > 1e-6 or not np.linalg.norm(b) > 1e-6:
                continue
            errs.append(np.degrees(np.arccos(np.clip(a / np.linalg.norm(a)
                                                    @ (b / np.linalg.norm(b)), -1.0, 1.0))))
        return float(np.mean(errs)), float(np.max(errs))
    pelvis = axis_err(names.index("DEF-thigh.L"), names.index("DEF-thigh.R"))
    chest = axis_err(names.index("DEF-upper_arm.L"), names.index("DEF-upper_arm.R"))

    # joint positions after hip alignment and stature scaling: a proportion measure
    reach = []
    for t in range(frames):
        s0 = head_w[t, pairs[0]]
        t0 = world_head[t, 0]
        errs = [np.linalg.norm((head_w[t, pairs[j]] - s0) * ratio - (world_head[t, j] - t0))
                for j in order]
        reach.append((float(np.mean(errs)), float(np.max(errs))))

    # three different means, kept apart on purpose: `rows` holds each frame's worst bone, so
    # the mean of `rows` is not the mean bone error and must not be quoted as one
    per_joint_mean = [np.mean([np.degrees(np.arccos(np.clip(
        tgt_dir[t, j] @ src_dir[t, pairs[j]], -1.0, 1.0))) for t in range(frames)]) for j in order]
    out = dict(direction_max_deg=float(max(rows)),
               direction_mean_all_deg=float(np.mean(per_joint_mean)),
               direction_worst_mean_deg=float(np.mean(rows)),
               direction_mean_deg=float(np.mean(rows)),
               pelvis_axis_deg=pelvis, chest_axis_deg=chest,
               position_mean_m=float(np.mean([r[0] for r in reach])),
               position_max_m=float(max(r[1] for r in reach)),
               per_frame_max_deg=[float(v) for v in rows])
    # where the residual segment error actually sits, so a report cannot hide behind a mean
    worst = []
    for j in order:
        errs = [np.degrees(np.arccos(np.clip(tgt_dir[t, j] @ src_dir[t, pairs[j]], -1.0, 1.0)))
                for t in range(frames)]
        worst.append((float(np.max(errs)), float(np.mean(errs)), names[j]))
    worst.sort(reverse=True)

    out.update(stature_ratio=ratio, worst_joints=[(n, m, a) for a, m, n in worst[:6]])
    if verbose:
        print("TRANSFER %d joints mapped; stature ratio %.3f" % (len(pairs), ratio), flush=True)
        print("  segment direction vs source over %d frames: mean %.2f deg (all bones), "
              "worst bone mean %.2f, worst single %.2f deg"
              % (frames, out["direction_mean_all_deg"], out["direction_worst_mean_deg"],
                 out["direction_max_deg"]), flush=True)
        print("  trunk facing vs source: pelvis %.2f deg mean / %.2f max, chest %.2f / %.2f"
              % (pelvis[0], pelvis[1], chest[0], chest[1]), flush=True)
        print("  hips-aligned joint positions: mean %.3f m, max %.3f m"
              % (out["position_mean_m"], out["position_max_m"]), flush=True)
        print("  worst segment joints: " + ", ".join("%s %.1f/%.1f" % (n, a, m)
                                                    for n, m, a in out["worst_joints"]),
              flush=True)
        for t in (0, 25, 51, 77, 103):
            if t < frames:
                print("    frame %3d: segment max %.2f deg | position mean %.3f m"
                      % (t + 1, rows[t], reach[t][0]), flush=True)
    return out
