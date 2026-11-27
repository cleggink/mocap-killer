"""Pose a fused body by rotating its chain, not by stretching its joints.

The fused skeleton is a point cloud rather than a rig, so a drag must not put
the grabbed joint at the pointer: that pulls a wrist away from a fixed elbow
and deforms the limb. A drag is an inverse-kinematics target instead. The
joint's ancestors (elbow then shoulder for a wrist, knee then hip for a foot)
rotate about their own joints, the root stays put so the other limb never
follows, and every bone keeps its reference length because each step is a
rigid rotation of that joint's subtree.

``skin_vertices`` moves the fused surface with those rotations, weighting
every bone by distance to its segment on the unedited body, so the mesh
follows a bent arm instead of being stretched between two joint positions.
"""
import math

import numpy as np


def _subtree(parents):
    """Indices moved when each joint rotates, itself included."""
    children = [[] for _ in parents]
    for bone, parent in enumerate(parents):
        if parent >= 0:
            children[parent].append(bone)
    masks = []
    for bone in range(len(parents)):
        found = []
        stack = [bone]
        while stack:
            current = stack.pop()
            found.append(current)
            stack.extend(children[current])
        masks.append(np.asarray(sorted(found), int))
    return masks


def _sweep(points, chain, masks, joint, target, shares, max_step):
    """One pass; each node turns its subtree by its share of the short arc."""
    moved = False
    for rank, node in enumerate(chain):
        pivot = points[node]
        arm = points[joint] - pivot
        goal = target - pivot
        ax, ay, az = float(arm[0]), float(arm[1]), float(arm[2])
        gx, gy, gz = float(goal[0]), float(goal[1]), float(goal[2])
        arm_length = (ax * ax + ay * ay + az * az) ** .5
        goal_length = (gx * gx + gy * gy + gz * gz) ** .5
        if arm_length < 1e-9 or goal_length < 1e-9:
            continue
        cx, cy, cz = ay * gz - az * gy, az * gx - ax * gz, ax * gy - ay * gx
        sine = (cx * cx + cy * cy + cz * cz) ** .5
        if sine < 1e-9:
            continue
        cosine = (ax * gx + ay * gy + az * gz) / (arm_length * goal_length)
        angle = math.atan2(sine, max(-1., min(1., cosine)))
        if angle < 1e-6:
            continue
        angle *= float(shares[min(rank, len(shares) - 1)])
        if angle > max_step:
            angle = max_step
        ux, uy, uz = cx / sine, cy / sine, cz / sine
        cosine, sine = math.cos(angle), math.sin(angle)
        index = masks[node]
        relative = points[index] - pivot
        rx, ry, rz = relative[:, 0], relative[:, 1], relative[:, 2]
        dot = rx * ux + ry * uy + rz * uz
        move = (1. - cosine) * dot
        points[index] = pivot + np.stack((
            rx * cosine + (uy * rz - uz * ry) * sine + ux * move,
            ry * cosine + (uz * rx - ux * rz) * sine + uy * move,
            rz * cosine + (ux * ry - uy * rx) * sine + uz * move), axis=1)
        moved = True
    return moved


def solve_chain(points, parents, joint, target, iterations=40, max_step=0.30,
                shares=(1.0, .75, .35, .18, .12, .09, .07, .06)):
    """Rotate ``joint``'s ancestors until it reaches ``target``.

    The first sweep runs from the joint's parent up to (not including) the
    root, applying only a share of each node's shortest rotation: highest at
    the elbow/knee, falling up the body, so the elbow and shoulder both move,
    the chest leans a little, and the pelvis never turns. ``_settle`` then
    places the joint exactly with two-bone IK, so the grabbed joint lands on
    the pointer while the reach still looks distributed. No joint spins about
    its own bone and every bone length is untouched.
    """
    points = np.array(points, dtype=float, copy=True)
    parents = np.asarray(parents, int)
    target = np.asarray(target, float)
    joint = int(joint)
    if points.ndim != 2 or points.shape[1] != 3 or len(parents) != len(points):
        raise ValueError('Expected [joints,3] points and one parent per joint')
    if not 0 < joint < len(parents) or not np.isfinite(target).all():
        return points
    chain = []
    walk = int(parents[joint])
    while walk >= 0:
        chain.append(walk)
        walk = int(parents[walk])
    if chain and int(parents[chain[-1]]) < 0:
        root = chain.pop()
        # A hip or spine-base drag has no limb ancestor other than the pelvis;
        # turning the body about the pelvis is the honest answer there, and it
        # is why a wrist or foot drag keeps the root out of the chain.
        if not chain:
            chain = [root]
    if not chain:
        return points
    masks = _subtree(parents)
    for _ in range(max(1, int(iterations))):
        # Stop distributing as soon as the last two bones can finish the move
        # exactly; a wrist usually gets there in a few sweeps, a leg that has
        # to swing its hip takes longer.
        if _reachable(points, chain, joint, target):
            break
        if float(np.linalg.norm(points[joint] - target)) < 1e-4:
            break
        if not _sweep(points, chain, masks, joint, target, shares, max_step):
            break
    if not _settle(points, chain, joint, target, masks):
        full = (1.0,)
        for _ in range(24):
            if float(np.linalg.norm(points[joint] - target)) < 1e-4:
                break
            if not _sweep(points, list(reversed(chain)), masks, joint, target,
                          full, max_step):
                break
    return points


def _reachable(points, chain, joint, target):
    """True when the last two bones alone can put ``joint`` on the target."""
    if len(chain) < 2:
        return False
    upper = np.asarray(points[chain[1]], float)
    middle = np.asarray(points[chain[0]], float)
    first = float(np.linalg.norm(middle - upper))
    second = float(np.linalg.norm(np.asarray(points[joint], float) - middle))
    span = float(np.linalg.norm(np.asarray(target, float) - upper))
    return abs(first - second) + 1e-6 <= span <= first + second - 1e-6


def _settle(points, chain, joint, target, masks):
    """Place the joint exactly with two-bone IK; a foot drag moves the knee.

    The last two bones of every limb chain (shoulder/elbow/wrist,
    hip/knee/ankle) have a closed-form answer, so the grabbed joint lands on
    the pointer instead of the slower CCD residual. The elbow/knee keeps the
    side it is currently bent toward, so the limb bends the way it already
    did; bone lengths are exact by construction.
    """
    from .mixamo_rig import align
    if len(chain) < 2:
        return False
    upper = np.asarray(points[chain[1]], float)
    middle = np.asarray(points[chain[0]], float)
    end = np.asarray(points[joint], float)
    goal = np.asarray(target, float)
    first = float(np.linalg.norm(middle - upper))
    second = float(np.linalg.norm(end - middle))
    span = float(np.linalg.norm(goal - upper))
    if first < 1e-9 or second < 1e-9 or span < 1e-9:
        return False
    reach = min(max(span, abs(first - second) + 1e-9), first + second - 1e-9)
    direction = (goal - upper) / span
    along = (first * first - second * second + reach * reach) / (2. * reach)
    height = math.sqrt(max(first * first - along * along, 0.))
    projected = upper + direction * float((middle - upper) @ direction)
    bend = middle - projected
    if float(np.linalg.norm(bend)) < 1e-9:
        bend = np.cross(direction, [0., 1., 0.])
        if float(np.linalg.norm(bend)) < 1e-9:
            bend = np.cross(direction, [1., 0., 0.])
    bend = bend / float(np.linalg.norm(bend))
    elbow = upper + direction * along + bend * height
    wrist = upper + direction * reach
    turn = align(middle - upper, elbow - upper)
    moved = (points[masks[chain[0]]] - upper) @ turn.T + upper
    wrist_moved = (end - upper) @ turn.T + upper
    turn = align(wrist_moved - elbow, wrist - elbow)
    points[masks[chain[0]]] = (moved - elbow) @ turn.T + elbow
    return True


def solve_targets(points, parents, targets, passes=2):
    """Apply every stored joint target; each is an offset from ``points``.

    Targets are resolved against the unposed consensus, so moving one joint
    twice replaces its pull instead of accumulating it. Two passes let a wrist
    and an elbow stored on the same frame agree on the pose.
    """
    points = np.asarray(points, float)
    parents = np.asarray(parents, int)
    items = []
    for joint, delta in (targets or {}).items():
        try:
            joint = int(joint)
            delta = np.asarray(delta, float).reshape(3)
        except (TypeError, ValueError):
            continue
        if (0 < joint < len(parents) and len(points) == len(parents)
                and np.isfinite(delta).all() and float(np.linalg.norm(delta)) > 1e-6):
            items.append((joint, delta))
    if not items:
        return np.array(points, float, copy=True)
    items.sort(key=lambda item: item[0])
    out = np.array(points, float, copy=True)
    for _ in range(max(1, int(passes))):
        for joint, delta in items:
            out = solve_chain(out, parents, joint, points[joint] + delta)
    return out


def bone_weights(vertices, base, parents):
    """How strongly each bone pulls each vertex on the unposed body.

    Inverse fourth power of the distance to each bone segment. Smooth weights
    over every bone matter: picking a single nearest bone tears vertices that
    sit on the boundary between a limb and the torso, and a vertex halfway
    down a forearm still belongs almost entirely to that forearm, so the limb
    rotates rigidly instead of stretching.
    """
    vertices = np.asarray(vertices, float)
    base = np.asarray(base, float)
    count = len(parents)
    starts = np.empty((count, 3), float)
    for bone in range(count):
        parent = int(parents[bone])
        starts[bone] = base[parent] if parent >= 0 else base[bone]
    bones = base - starts
    spans = np.einsum('bj,bj->b', bones, bones)
    relative = vertices[:, None, :] - starts[None, :, :]
    place = np.einsum('vbj,bj->vb', relative, bones) / np.maximum(spans, 1e-12)
    np.clip(place, 0., 1., out=place)
    diff = relative - place[..., None] * bones[None, :, :]
    distance = np.einsum('vbj,vbj->vb', diff, diff)
    weight = 1. / np.maximum(distance + 4e-4, 1e-6) ** 2
    weight /= weight.sum(axis=1, keepdims=True)
    return weight


def skin_vertices(vertices, base, posed, parents, weights=None):
    """Move the fused surface with the bones the IK rotated.

    Each bone turns its vertices by the shortest rotation from its unposed
    direction to its posed one, about the bone, and ``bone_weights`` blends
    the bones. Passing a cached weight matrix skips the distance work when
    only the pose changes, as it does on every drag preview.
    """
    from .mixamo_rig import align, fit_frame
    vertices = np.asarray(vertices, float)
    base = np.asarray(base, float)
    posed = np.asarray(posed, float)
    parents = np.asarray(parents, int)
    if (vertices.ndim != 2 or vertices.shape[1] != 3 or base.shape != posed.shape
            or base.ndim != 2 or base.shape[1] != 3 or len(parents) != len(base)):
        return vertices
    count = len(parents)
    if count < 2:
        return vertices
    weight = bone_weights(vertices, base, parents) if weights is None else weights
    starts = np.empty((count, 3), float)
    for bone in range(count):
        parent = int(parents[bone])
        starts[bone] = base[parent] if parent >= 0 else base[bone]
    bones = base - starts
    spans = np.einsum('bj,bj->b', bones, bones)
    children = [[] for _ in range(count)]
    for bone in range(count):
        if int(parents[bone]) >= 0:
            children[int(parents[bone])].append(bone)
    out = np.zeros_like(vertices)
    for bone in range(count):
        if float(weight[:, bone].max()) < 1e-5:
            continue
        parent = int(parents[bone])
        if parent < 0:
            # The root has no parent direction; a pelvis turn is read from its
            # children, so the hip area follows the body instead of staying.
            kids = children[bone]
            if len(kids) >= 2:
                turn = fit_frame(base[kids] - base[bone],
                                 (posed[kids] - posed[bone])[None])[0]
                moved = ((vertices - base[bone]) @ turn.T + posed[bone]
                         if np.isfinite(turn).all() else vertices)
            elif kids:
                turn = align(base[kids[0]] - base[bone], posed[kids[0]] - posed[bone])
                moved = ((vertices - base[bone]) @ turn.T + posed[bone]
                         if np.isfinite(turn).all() else vertices)
            else:
                moved = vertices
        elif spans[bone] < 1e-12:
            moved = vertices
        else:
            turn = align(bones[bone], posed[bone] - posed[parent])
            moved = (vertices - base[bone]) @ turn.T + posed[bone]
        out += weight[:, bone:bone + 1] * moved
    return out
