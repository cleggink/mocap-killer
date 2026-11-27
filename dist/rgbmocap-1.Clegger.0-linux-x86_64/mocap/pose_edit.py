"""Interactive skeleton edits on the displayed export rig.

An edit is a per-frame local rotation delta for one bone plus an optional root
translation. The committed motion files are never rewritten: the viewport, the
2D overlay and the saved deviation record all rebuild from the same base frame,
so a studied result can be compared with the automatic result without touching
a delivered take.
"""
import json
import math
from pathlib import Path

import numpy as np

VERSION = 1


def _inverse(matrix):
    """True inverse: a transpose is only the inverse of a perfectly rigid frame.

    Frames that carry earlier edits drift from rigid by a little; inverting them
    with a transpose then multiplies that drift in on every edit, which made
    bones grow while a chain was rolled bone by bone.
    """
    try:
        return np.linalg.inv(np.asarray(matrix, float))
    except np.linalg.LinAlgError:
        return _rigid_inverse(matrix)


def _rigid_inverse(matrix):
    out = np.eye(4)
    rotation = matrix[:3, :3]
    out[:3, :3] = rotation.T
    out[:3, 3] = -rotation.T @ matrix[:3, 3]
    return out


class PoseEdit:
    """Bounded, undoable pose edits for one prepared export skeleton."""

    def __init__(self, parents, names=None):
        self.parents = np.asarray(parents, int)
        if self.parents.ndim != 1 or self.parents[0] != -1 or any(not 0 <= self.parents[j] < j for j in range(1, len(self.parents))):
            raise ValueError('Invalid export skeleton hierarchy')
        self.names = list(names) if names is not None else [f'Bone {j}' for j in range(len(self.parents))]
        if len(self.names) != len(self.parents):
            raise ValueError('Bone names and hierarchy differ in length')
        self.frames = {}
        self.offsets = {}
        # Session-level consensus pulls recorded with the same deviation file:
        # {person_key: {frame: {angle_index: pull}}}. They are pose edits too,
        # so Save/Clear Pose Edits save and clear them, and Pose Edit gates them.
        self.fuse = {}
        self.revision = 0
        self._undo = []
        self._redo = []

    def __len__(self):
        return len(self.frames)

    def touched(self, index):
        return index in self.frames or index in self.offsets

    def matrix(self, base, index):
        """Edited global bone matrices, or the untouched base frame."""
        edits = self.frames.get(index) or {}
        offset = self.offsets.get(index)
        if not edits and offset is None:
            return base
        count = len(base)
        source = np.asarray(base, float)
        # One batched rigid inverse and one batched parent product: the forward
        # pass is sequential, so each bone then costs a single 4x4 product.
        # True inverses: a transposed 3x3 is only the inverse of a perfectly
        # rigid frame, and the float32 frames are rigid only to ~1e-7. That
        # residue compounded while a chain was edited bone by bone.
        try:
            inverse = np.linalg.inv(source)
        except np.linalg.LinAlgError:
            inverse = np.empty_like(source)
            inverse[:, :3, :3] = source[:, :3, :3].transpose(0, 2, 1)
            inverse[:, :3, 3] = -np.einsum('bij,bj->bi', inverse[:, :3, :3], source[:, :3, 3])
            inverse[:, 3, :] = (0., 0., 0., 1.)
        local = np.empty_like(source)
        local[0] = source[0]
        local[1:] = inverse[self.parents[1:]] @ source[1:]
        identity = np.eye(4)
        out = np.empty_like(source)
        root = local[0] @ edits.get(0, identity)
        if offset is not None:
            root[:3, 3] += offset
        out[0] = root
        for bone in range(1, count):
            delta = edits.get(bone)
            out[bone] = out[self.parents[bone]] @ (local[bone] if delta is None else local[bone] @ delta)
        return out

    def _store(self, index, bone, delta, record=True):
        frame = self.frames.setdefault(index, {})
        previous = frame.get(bone)
        frame[bone] = delta
        if record:
            self._undo.append(('bone', index, bone, previous, delta))
            self._redo.clear()
        self.revision += 1

    def drag(self, base, index, bone, target):
        """Move one joint to a world point by rotating its parent bone."""
        count = len(self.parents)
        if not 0 < bone < count:
            return False
        parent = int(self.parents[bone])
        current = self.matrix(base, index)
        pivot = current[parent][:3, 3]
        start = current[bone][:3, 3] - pivot
        wanted = np.asarray(target, float) - pivot
        if np.linalg.norm(start) < 1e-9 or np.linalg.norm(wanted) < 1e-9:
            return False
        from .mixamo_rig import align
        turn = align(start, wanted)
        desired = current[parent].copy()
        desired[:3, :3] = turn @ desired[:3, :3]
        grand = int(self.parents[parent])
        if grand < 0:
            delta = _inverse(np.asarray(base, float)[0]) @ desired
            # The root translation lives in offsets, never inside the rotation.
            delta[:3, 3] = 0.
        else:
            local = _inverse(current[grand]) @ desired
            base_local = _inverse(np.asarray(base, float)[grand]) @ np.asarray(base, float)[parent]
            delta = _inverse(base_local) @ local
            delta[:3, 3] = 0.
        self._store(index, parent, delta)
        return True

    def aim(self, base, index, bone, target, tip):
        """Rotate one bone about its own joint so its tip points at a target.

        The tip is not a joint, so there is no child to move; this is the same
        delta maths as ``drag`` with the bone itself in place of its parent.
        """
        count = len(self.parents)
        if not 0 <= bone < count:
            return False
        current = self.matrix(base, index)
        origin = current[bone][:3, 3]
        start = np.asarray(tip, float) - origin
        wanted = np.asarray(target, float) - origin
        if np.linalg.norm(start) < 1e-9 or np.linalg.norm(wanted) < 1e-9:
            return False
        from .mixamo_rig import align
        turn = align(start, wanted)
        desired = current[bone].copy()
        desired[:3, :3] = turn @ desired[:3, :3]
        parent = int(self.parents[bone])
        if parent < 0:
            delta = _inverse(np.asarray(base, float)[0]) @ desired
            delta[:3, 3] = 0.
        else:
            local = _inverse(current[parent]) @ desired
            base_local = _inverse(np.asarray(base, float)[parent]) @ np.asarray(base, float)[bone]
            delta = _inverse(base_local) @ local
            delta[:3, 3] = 0.
        self._store(index, bone, delta)
        return True

    def twist(self, base, index, bone, angle, tip):
        """Roll one bone about its own drawn length, with both ends in place.

        ``aim`` only decides where the bone points; a bone has one more degree
        of freedom, so this turns the bone (and everything below it) about the
        line from its joint to its drawn tip. The axis comes from the tip, not
        from the frame's +Y: the export frames are only Y-aligned near the
        root, and rolling about +Y swung bones such as the shoulders sideways
        instead of spinning them. A roll leaves that line alone, so repeated
        calls add up exactly.
        """
        count = len(self.parents)
        if not 0 <= bone < count or not math.isfinite(angle):
            return False
        current = self.matrix(base, index)
        axis = np.asarray(tip, float) - np.asarray(current[bone][:3, 3], float)
        length = float(np.linalg.norm(axis))
        if length < 1e-9:
            axis = np.asarray(current[bone][:3, 1], float)
            length = float(np.linalg.norm(axis))
        if length < 1e-9:
            return False
        axis = axis / length
        cosine, sine = math.cos(angle), math.sin(angle)
        cross = np.array([[0., -axis[2], axis[1]],
                          [axis[2], 0., -axis[0]],
                          [-axis[1], axis[0], 0.]])
        turn = np.eye(4)
        turn[:3, :3] = cosine * np.eye(3) + (1. - cosine) * np.outer(axis, axis) + sine * cross
        desired = current[bone].copy()
        desired[:3, :3] = turn[:3, :3] @ desired[:3, :3]
        parent = int(self.parents[bone])
        if parent < 0:
            delta = _inverse(np.asarray(base, float)[0]) @ desired
            delta[:3, 3] = 0.
        else:
            local = _inverse(current[parent]) @ desired
            base_local = _inverse(np.asarray(base, float)[parent]) @ np.asarray(base, float)[bone]
            delta = _inverse(base_local) @ local
            delta[:3, 3] = 0.
        self._store(index, bone, delta)
        return True

    def translate_root(self, base, index, delta):
        """Slide the edited root in world space; kept apart from rotations."""
        before = self.offsets.get(index, np.zeros(3)).copy()
        after = before + np.asarray(delta, float)
        self.offsets[index] = after
        self._undo.append(('offset', index, before, after))
        self._redo.clear()
        self.revision += 1
        return True

    def _apply(self, command, value):
        if command[0] == 'bone':
            _, index, bone, _, _ = command
            frame = self.frames.setdefault(index, {})
            if value is None:
                frame.pop(bone, None)
            else:
                frame[bone] = value
            if not frame:
                self.frames.pop(index, None)
        else:
            _, index, _, _ = command
            if np.allclose(value, 0):
                self.offsets.pop(index, None)
            else:
                self.offsets[index] = value
        self.revision += 1

    def undo(self):
        if not self._undo:
            return False
        command = self._undo.pop()
        self._apply(command, command[-2])
        self._redo.append(command)
        return True

    def redo(self):
        if not self._redo:
            return False
        command = self._redo.pop()
        self._apply(command, command[-1])
        self._undo.append(command)
        return True

    def reset(self):
        if self.frames or self.offsets or self.fuse:
            self._undo.clear()
            self._redo.clear()
            self.frames.clear()
            self.offsets.clear()
            self.fuse = {}
            self.revision += 1

    def dirty(self, index):
        """True when this frame needs a redraw after an edit."""
        return index in self.frames or index in self.offsets

    def summary(self):
        bones = sum(len(frame) for frame in self.frames.values())
        return dict(frames=len(set(self.frames) | set(self.offsets)), bones=bones)

    def to_dict(self, kind, context=None):
        edits = []
        for index in sorted(set(self.frames) | set(self.offsets)):
            bones = {self.names[bone]: list(map(float, _rotvec(delta)))
                     for bone, delta in sorted(self.frames.get(index, {}).items())}
            entry = dict(frame=int(index), bones=bones)
            if index in self.offsets:
                entry['root_offset'] = list(map(float, self.offsets[index]))
            edits.append(entry)
        data = dict(version=VERSION, kind=kind, parents=[int(p) for p in self.parents],
                    names=self.names, context=context or {}, edits=edits)
        if self.fuse:
            data['fuse'] = self.fuse
        return data

    @classmethod
    def from_dict(cls, data):
        parents = data.get('parents')
        model = cls(parents, data.get('names'))
        lookup = {name: index for index, name in enumerate(model.names)}
        for entry in data.get('edits', ()):
            index = int(entry['frame'])
            for name, value in entry.get('bones', {}).items():
                bone = lookup.get(name)
                if bone is None:
                    raise ValueError('Pose edit refers to an unknown bone: ' + str(name))
                model.frames.setdefault(index, {})[bone] = _matrix(np.asarray(value, float))
            if 'root_offset' in entry:
                model.offsets[index] = np.asarray(entry['root_offset'], float)
        fuse = data.get('fuse')
        model.fuse = fuse if isinstance(fuse, dict) else {}
        return model

    def save(self, project, kind, context=None):
        from .storage import atomic_json
        path = Path(project) / f'{kind}_pose_edit.json'
        atomic_json(path, self.to_dict(kind, context))
        return path


def _rotvec(delta):
    from scipy.spatial.transform import Rotation
    return Rotation.from_matrix(np.asarray(delta, float)[:3, :3]).as_rotvec()


def _matrix(value):
    from scipy.spatial.transform import Rotation
    out = np.eye(4)
    out[:3, :3] = Rotation.from_rotvec(np.asarray(value, float)).as_matrix()
    return out


def load(path, parents):
    """Read saved edits only when the skeleton hierarchy still matches."""
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if data.get('version') != VERSION:
            return None
        if list(map(int, data.get('parents', ()))) != list(map(int, np.asarray(parents, int))):
            return None
        return PoseEdit.from_dict(data)
    except (OSError, ValueError, KeyError, TypeError):
        return None
