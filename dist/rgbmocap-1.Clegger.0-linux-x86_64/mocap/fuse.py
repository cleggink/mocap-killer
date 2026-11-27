"""Fuse registered multiple-angle takes into one consensus body.

Registration into a shared world is already done by the angle session, so the
solver only has to choose how strongly each angle pulls the result, keep one
skeleton length profile, and average the SMPL-X surfaces the angles share.
No bone length is ever taken from the blend: ``lock_bone_lengths`` writes the
reference take's lengths back onto the fused skeleton, so averaging can never
shrink or stretch it.

Fused bodies are grouped by person, never by video: two actors in one clip are
two solutions with their own pulls and their own BVH.
"""
from pathlib import Path

import numpy as np


def person_key(name):
    """Stable identity for a person's fused solution across angles."""
    text = ' '.join(str(name or '').split())
    return text.casefold() or 'person 1'


def blend_weights(offsets):
    """Weights for the angles' offsets, 0 = centre average, 1 = that angle.

    With every offset at zero the result is the uniform centroid (the midpoint
    of two angles, the centroid of three, the centre of four). Raising one
    offset moves the result toward that angle and reaches it alone at 1; equal
    maxima split the pull between those angles.
    """
    offsets = np.clip(np.asarray(offsets, dtype=float).reshape(-1), 0.0, 1.0)
    if not offsets.size:
        return offsets
    strongest = float(offsets.max())
    base = 1.0 / offsets.size
    values = offsets + (1.0 - strongest) * base
    total = float(values.sum())
    return values / total if total > 1e-9 else np.full(offsets.size, base)


def bone_lengths(joints, parents):
    """Distance from each joint to its parent, in the given pose."""
    joints = np.asarray(joints, dtype=float)
    lengths = np.zeros(len(parents), dtype=float)
    for bone, parent in enumerate(parents):
        if parent >= 0:
            lengths[bone] = float(np.linalg.norm(joints[bone] - joints[parent]))
    return lengths


def lock_bone_lengths(joints, parents, lengths, passes=2):
    """Keep the fused skeleton's bone lengths equal to the reference profile.

    Each child is placed along its current direction from its parent at the
    reference length. Two passes settle a hierarchy whose parents were moved
    after their children; the root stays where the blend put it.
    """
    points = np.array(joints, dtype=float, copy=True)
    for _ in range(max(1, int(passes))):
        for bone, parent in enumerate(parents):
            if parent < 0 or lengths[bone] <= 1e-9:
                continue
            direction = points[bone] - points[parent]
            norm = float(np.linalg.norm(direction))
            if norm < 1e-9:
                continue
            points[bone] = points[parent] + direction * (lengths[bone] / norm)
    return points


def fuse_points(points, weights):
    """Weighted centroid of each joint across the registered takes."""
    return np.einsum('n,n...->...', np.asarray(weights, dtype=float),
                     np.asarray(points, dtype=float))


def fuse_vertices(vertices, weights):
    """Weighted centroid of each surface vertex across the registered takes."""
    return np.einsum('n,nvj->vj', np.asarray(weights, dtype=float),
                     np.asarray(vertices, dtype=float))


def bone_rotations(points, rest, parents):
    """Global bone rotations that reproduce a posed skeleton's directions.

    A BVH stores rotations, not points. Each joint's frame is the proper rigid
    fit of its child offsets from rest to the posed skeleton; a bone's local
    rotation is its parent's inverse applied to its own. With the reference
    rest offsets and these rotations, forward kinematics returns the fused
    joint positions to within the branch fit (sub-millimetre on the test take),
    so the saved solution keeps the locked lengths.
    """
    from .mixamo_rig import fit_frame
    points = np.asarray(points, dtype=float)
    rest = np.asarray(rest, dtype=float)
    parents = np.asarray(parents, int)
    count = len(parents)
    children = [[] for _ in range(count)]
    for bone, parent in enumerate(parents):
        if parent >= 0:
            children[parent].append(bone)
    globals_ = np.tile(np.eye(3), (count, 1, 1))
    for bone in range(count):
        kids = children[bone]
        if kids:
            reference = np.asarray([rest[kid] - rest[bone] for kid in kids])
            desired = np.asarray([points[kid] - points[bone] for kid in kids])
            turn = fit_frame(reference, desired[None])[0]
            globals_[bone] = turn if np.isfinite(turn).all() else np.eye(3)
        elif parents[bone] >= 0:
            globals_[bone] = globals_[parents[bone]]
    local = np.tile(np.eye(3), (count, 1, 1))
    local[0] = globals_[0]
    for bone in range(1, count):
        local[bone] = globals_[parents[bone]].T @ globals_[bone]
    return local


def blend_rotations(rotations, weights):
    """Weighted mean of registered world rotations, preserving bone twist.

    The angles share one registered world, so their rotations can be averaged
    directly. This is what carries the source roll through a fused 52-bone
    skeleton; deriving it from a single outgoing direction would discard it.
    Returns ``[bones,3,3]`` matrices and a mask for bones with no usable mean.
    """
    from scipy.spatial.transform import Rotation
    rotations=np.asarray(rotations,dtype=float)
    weights=np.asarray(weights,dtype=float).reshape(-1)
    if rotations.ndim!=4 or rotations.shape[-2:]!=(3,3) or len(rotations)!=len(weights) or not len(weights):
        raise ValueError('Expected [angles,bones,3,3] rotations and one weight per angle')
    quaternions=Rotation.from_matrix(rotations.reshape(-1,3,3)).as_quat().reshape(*rotations.shape[:2],4)
    signs=np.where(np.einsum('abj,bj->ab',quaternions,quaternions[0])<0.,-1.,1.)
    quaternions*=signs[...,None]
    mean=np.einsum('a,abj->bj',weights,quaternions)
    norm=np.linalg.norm(mean,axis=-1,keepdims=True)
    valid=norm[:,0]>1e-9
    mean=np.where(valid[:,None],mean/np.maximum(norm,1e-12),[0.,0.,0.,1.])
    return Rotation.from_quat(mean).as_matrix(),valid


def rig_world_rotations(points, rest, parents, blended, hold=None):
    """World frames for a fused 52-bone pose that keep the blended roll.

    A bone's frame places its children, so a branch is fitted to the fused
    child offsets. A single-child bone keeps its blended source twist and is
    swung onto the fused direction; a leaf keeps the blended frame because no
    joint position depends on its own rotation.

    ``hold`` marks bones that keep the blended frame without any fit to the
    fused points. Finger chains use it: their fused positions are the centroid
    of two hands that can disagree by tens of centimetres when one angle has
    lost the hand, and fitting a finger to that centroid turns a hand the other
    angle did not see into a 100 deg/frame channel spike.
    """
    from .mixamo_rig import align, fit_frame
    points=np.asarray(points,dtype=float);rest=np.asarray(rest,dtype=float)
    parents=np.asarray(parents,int);world=np.asarray(blended,dtype=float).copy()
    count=len(parents)
    children=[[] for _ in range(count)]
    for bone,parent in enumerate(parents):
        if parent>=0:children[parent].append(bone)
    for bone in range(count):
        if hold is not None and bool(hold[bone]):
            continue
        kids=children[bone]
        if len(kids)>=2:
            turn=fit_frame(rest[kids]-rest[bone],(points[kids]-points[bone])[None])[0]
            if np.isfinite(turn).all() and np.linalg.det(turn)>0.5:
                world[bone]=turn
                continue
        if len(kids)==1:
            reference=rest[kids[0]]-rest[bone];desired=points[kids[0]]-points[bone]
            if np.linalg.norm(reference)>1e-9 and np.linalg.norm(desired)>1e-9:
                world[bone]=align(world[bone]@reference,desired)@world[bone]
    return world


def local_from_world(world, parents):
    """Parent-relative local rotations, the form ``mixamo_rig.fk`` consumes."""
    world=np.asarray(world,dtype=float);parents=np.asarray(parents,int)
    local=world.copy()
    for bone in range(1,len(parents)):
        local[bone]=world[parents[bone]].T@world[bone]
    return local


def finger_set(names):
    """Indices of the finger bones, and of the hinge phalanges among them."""
    fingers=[j for j,name in enumerate(names)
             if any(token in str(name) for token in
                    ('Thumb','Index','Middle','Ring','Pinky'))]
    hinges=[j for j in fingers if str(names[j]).endswith(('2','3'))]
    return np.asarray(fingers,int),np.asarray(hinges,int)


def stabilize_finger_rotations(local, rest, parents, basis, fingers, hinges,
                               max_step_deg=20.0):
    """Make finger locals anatomical and rate-limited; body bones untouched.

    Phalanx 2 and 3 are hinges: they flex, they cannot twist about their own
    axis. The blended mean can carry a slow axial drift that a per-frame cap
    never sees but that shows up as a 300 deg span in one Euler channel, so the
    axial (twist) component is removed first, about the bone's own axis.

    A per-frame cap then bounds the finger channels at ``max_step_deg``. A
    finger the other angle did not see is interpolated over a few frames
    instead of jumping in one. Only ``fingers`` are touched.
    """
    from scipy.spatial.transform import Rotation
    result=np.array(local,dtype=float,copy=True)
    rest=np.asarray(rest,dtype=float);parents=np.asarray(parents,int)
    basis=np.asarray(basis,dtype=float)
    hinges=np.asarray(hinges,int)
    for bone in hinges:
        parent=int(parents[bone])
        axis=basis[parent].T@(rest[bone]-rest[parent]) if parent>=0 else rest[bone]
        length=float(np.linalg.norm(axis))
        if length<1e-9:
            continue
        axis=axis/length
        rotation=Rotation.from_matrix(result[:,bone])
        q=rotation.as_quat()
        twist=np.concatenate([(q[:,:3]@axis)[:,None]*axis,q[:,3:4]],axis=1)
        norm=np.linalg.norm(twist,axis=1)
        okay=norm>1e-9
        twist[okay]/=norm[okay,None]
        twist[~okay]=[0.,0.,0.,1.]
        result[:,bone]=(rotation*Rotation.from_quat(twist).inv()).as_matrix()
    cap=np.radians(float(max_step_deg))
    for bone in np.asarray(fingers,int):
        previous=result[0,bone]
        for frame in range(1,len(result)):
            step=previous.T@result[frame,bone]
            turn=Rotation.from_matrix(step)
            angle=float(turn.magnitude())
            if angle>cap:
                result[frame,bone]=previous@Rotation.from_rotvec(
                    turn.as_rotvec()*(cap/angle)).as_matrix()
            previous=result[frame,bone]
    return result




def write_bvh(path, joints, rest, parents, fps):
    """Write a fused body as its own 22-joint BVH solution.

    ``joints`` is ``[frames, 22, 3]`` world positions, ``rest`` the reference
    take's first pose (the source of the locked lengths) and ``parents`` its
    hierarchy. The file is a normal Y-up, centimetre BVH that the existing
    export can open, not a copy of either source angle.
    """
    from scipy.spatial.transform import Rotation
    from .export import write_bvh as write_export

    frames = np.asarray(joints, dtype=float)
    rest = np.asarray(rest, dtype=float)
    parents = np.asarray(parents, int)
    if frames.ndim != 3 or frames.shape[1] != 22 or frames.shape[2] != 3 or not len(frames):
        raise ValueError('Expected [frames,22,3] fused joints')
    if rest.shape != (22, 3) or not np.isfinite(rest).all() or not np.isfinite(frames).all():
        raise ValueError('Invalid fused skeleton')
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError('Invalid frame rate')
    # SciPy only accepts (3, 3) or (N, 3, 3); flatten the frame/joint axes
    # explicitly so the app runtime's older SciPy accepts the batch.
    local = np.stack([bone_rotations(frame, rest, parents) for frame in frames])
    count = len(parents)
    rotvec = Rotation.from_matrix(local.reshape(-1, 3, 3)).as_rotvec()
    rotvec = rotvec.reshape(len(frames), count, 3)
    write_export(Path(path), rest, frames[:, 0], rotvec, fps=float(fps))
    return Path(path)
