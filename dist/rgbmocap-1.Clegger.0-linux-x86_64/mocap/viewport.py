"""SMPL-X mesh viewport with an orbit camera and world-space grid."""
from __future__ import annotations

import math
import os
import time
import zipfile
from collections import OrderedDict
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF, QLineF, Signal, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient, QSurfaceFormat
from PySide6.QtWidgets import QWidget,QLabel
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from .preview_data import mapped_array, motion_summary, close_array
from .foot_contacts import FOOT_COLORS
from .footlock_editor import CONTACT_COLORS

OPENGL_VIEW = os.environ.get("QT_QPA_PLATFORM") != "offscreen"
ViewportBase = QOpenGLWidget if OPENGL_VIEW else QWidget
# SMPL-X hand joints, first joint of each chain, in the fixed Mixamo finger
# order that mixamo_rig builds: thumb, index, middle, ring, pinky.
HAND_BASE = (37, 25, 28, 34, 31)


def finger_joint_map():
    """Rig bone -> SMPL-X hand joint for the 52-bone export rig, both ways."""
    forward, reverse = {}, {}
    for first, offset in ((22, 0), (37, 15)):
        for finger, base in enumerate(HAND_BASE):
            for segment in range(3):
                bone = first + finger * 3 + segment
                joint = base + offset + segment
                forward[bone] = joint
                reverse[joint] = bone
    return forward, reverse


FINGER_RIG_TO_JOINT, FINGER_JOINT_TO_RIG = finger_joint_map()


class MotionView(ViewportBase):
    view_changed = Signal(str)
    pose_edited = Signal()
    fused_edited = Signal(object)
    GRID_HALF_EXTENT = 10.0
    GRID_SPACING = 0.25

    def __init__(self):
        super().__init__()
        if OPENGL_VIEW:
            fmt = QSurfaceFormat()
            fmt.setVersion(4,3)
            fmt.setProfile(QSurfaceFormat.CoreProfile)
            fmt.setDepthBufferSize(24)
            fmt.setStencilBufferSize(8)
            fmt.setSamples(4)
            fmt.setSwapInterval(0)
            self.setFormat(fmt)
        self.setMinimumSize(350, 280)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._pear_renderer=None
        self._pear_notice=QLabel(self);self._pear_notice.setWordWrap(True);self._pear_notice.setAlignment(Qt.AlignCenter);self._pear_notice.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._pear_notice.setStyleSheet("color:#dddddd; background:transparent; font-size:14px; padding:20px;");self._pear_notice.hide()
        self.live_active=False;self.live_data=None;self.live_asset=None;self.live_frame_first=True;self.live_message="";self.live_key=None
        self.joints = None
        self.rotations = None
        self.mesh_frames = self.mesh_asset = self.mesh_renderer = None
        self.mesh_binding=None
        self.mesh_error = None
        self.mesh_presented_index = None
        self.body_color = QColor('#b5b5b5')
        self.path = None
        self.signature = None
        self._owned_array = None
        self._owned_rotations = None
        self.scene_span = 1.7
        self.index = 0
        self.yaw, self.pitch = -2.76, 0.20
        self.distance = 3.2
        self.pan = np.zeros(3)
        self.follow = True
        self.floor = 0.0
        # The grid is a world reference, not the solved contact plane. Moving
        # it with correction concealed manual world-Y changes completely.
        self.grid_floor = 0.0
        self._camera_project = None
        self._camera_initialized = False
        self.body_height = 1.7
        self.scene_center = np.zeros(3)
        self.drag_point = None
        self._camera_paint_at = 0.
        self._camera_update_timer = QTimer(self)
        self._camera_update_timer.setSingleShot(True)
        self._camera_update_timer.setTimerType(Qt.PreciseTimer)
        self._camera_update_timer.timeout.connect(self.update)
        self.auto_fit = True
        self.view_name = "Perspective"
        self.show_grid = True
        self.show_correction_floor = False
        self.correction_floor = None
        self.correction_floor_auto = True
        self.correction_floor_pending = False
        self.correction_floor_enabled = True
        self.show_trajectory = True
        self.show_foot_locks = True
        self.show_names = True
        self.show_cameras=False;self.camera_records=[];self.camera_message='';self.camera_translation_scale=0.
        self.actor_name = 'Person 1'
        self.scene_names = {}
        self.name_labels_presented = []
        self._gizmo_hits = []
        self._paint_camera = None
        self.foot_lock_activity = None
        self.hand_lock_activity = None
        self.joint_lock_activity = None
        # Interactive skeleton study layer. Committed motion files stay intact;
        # the viewport and the 2D overlay read the same edited frame.
        self.pose_edit = None
        # Which skeleton the next drag edits; clicking a joint of
        # either one takes focus. See fused_handles().
        self.edit_focus = None
        self._fused_handle_takes = {}
        self._fused_preview = {}
        self._fused_preview_frame = None
        # Posed (IK) results keyed on the base consensus and its joint targets,
        # and the surface weights they share while only the target moves.
        self._fused_pose_cache = {}
        self._fused_weights = {}
        self.edit_pose = False
        self._edit_hover = None
        self._edit_drag = None
        # One paint per mouse-move means the frame, its handles and the fixed
        # floor geometry must not be rebuilt on every paint.
        self._frame_key = None;self._frame_value = None
        self._edited_key = None;self._edited_value = None
        self._base_key = None;self._base_value = None
        self._handles_key = None;self._handles_value = None
        self._mesh_frame_key = None;self._mesh_frame_value = None
        self._grid_cache = None;self._trail_cache = None
        self.people_scene=None
        self.people_mode=False;self.scene_message='Loading shared scene...';self.scene_fit_root=None
        self.single_actor_visible=True
        self.scene_visible=set();self.scene_colors={};self.scene_selected=None
        self.scene_time=0.;self.scene_renderers={};self.scene_presented={}
        self.character_workspace=None;self.character_renderers={};self.character_error=None
        self.character_name_points=[]
        self.render_mode='raw';self.show_bones=True
        # View > 3D Viewport Visibility: each body part can be hidden alone.
        self.show_selected_mesh=True;self.show_selected_skeleton=True
        self.show_other_mesh=True;self.show_other_skeleton=True
        self.show_fused_mesh=True;self.show_fused_skeleton=True
        self._mesh_depth_cleared=False
        # Other angles' takes, drawn in their own colours for comparison.
        self.overlay_takes=[]
        self.overlay_mesh_renderers={}
        # Pose edits belong to the displayed take. An overlay's edited body is
        # cached per take, frame and edit revision so a drag costs one rebuild.
        self._overlay_edit={}
        self._overlay_edit_stamp=None
        self.angle_world_note=''
        self.angle_mesh_error=None
        # Consensus body built from the checked angles of a session.
        self.fused_take=None
        self.fused_takes=[]
        self.fused_renderer=None
        self.fused_renderers={}
        self._fused_cache=OrderedDict()
        self.fused_error=None
        self.target_frames=None;self.target_asset=None;self.raw_asset=None;self.native_vertices=None
        self.target_renderers={};self.bone_renderers={};self.bone_error=None;self.native_required=False
        # A bounded world-space disk, reused for either foot on every frame.
        angles = np.arange(64) * (2 * math.pi / 64)
        self._contact_circle = np.column_stack((np.cos(angles), np.zeros(64), np.sin(angles))) * .16
        # Fixed world geometry, independent of camera zoom and actor following.
        minor, major = [], []
        steps = round(self.GRID_HALF_EXTENT / self.GRID_SPACING)
        for tick in range(-steps, steps + 1):
            value = tick * self.GRID_SPACING
            batch = major if tick % 4 == 0 else minor
            edge = self.GRID_HALF_EXTENT
            batch.extend([[[value, 0, -edge], [value, 0, edge]],
                          [[-edge, 0, value], [edge, 0, value]]])
        self.grid_minor = np.asarray(minor)
        self.grid_major = np.asarray(major)

    def displayed_frames(self, index):
        """The export rig as shown, including a manual pose edit on this frame."""
        frames = self.target_frames
        if frames is None or not 0 <= index < len(frames):
            return None
        base = frames[index]
        edit = self.pose_edit
        if edit is None or not edit.touched(index):
            return base
        key = (id(edit), edit.revision, id(frames), index)
        if self._frame_key != key:
            self._frame_value = edit.matrix(base, index);self._frame_key = key
        return self._frame_value

    def edit_token(self, index):
        """Cache key component; an edit must re-upload the same frame."""
        return self.pose_edit.revision if self.pose_edit is not None and self.pose_edit.touched(index) else 0

    def set_joints(self, path: Path | None):
        signature = (str(path), path.stat().st_mtime_ns, path.stat().st_size) if path and path.exists() else None
        if signature == self.signature:
            return
        old = self._owned_array
        old_rotations = self._owned_rotations
        array = mapped_array(path, "joints") if signature is not None else None
        rotations = None
        if signature is not None:
            with zipfile.ZipFile(path) as archive:
                if "rotations.npy" in archive.namelist():
                    rotations = mapped_array(path, "rotations")
        self._owned_array = array
        self._owned_rotations = rotations
        self.set_motion(array, motion_summary(array) if array is not None else None, path, rotations)
        self.signature = signature
        close_array(old)
        close_array(old_rotations)

    def set_motion(self, joints, summary=None, path=None, rotations=None, mesh_frames=None, mesh_asset=None):
        self._frame_key=self._edited_key=self._base_key=self._handles_key=None
        self._grid_cache=self._trail_cache=None
        self._mesh_frame_key=self._mesh_frame_value=None
        if self.mesh_frames is not mesh_frames or self.mesh_asset is not mesh_asset:
            self.mesh_error=None
        self.mesh_binding=None
        if joints is None:
            self.target_frames=None;self.target_asset=None;self.raw_asset=None;self.native_vertices=None
            self.release_target_renderers()
        if self._owned_array is not None and self._owned_array is not joints:
            close_array(self._owned_array)
            self._owned_array = None
        if self._owned_rotations is not None and self._owned_rotations is not rotations:
            close_array(self._owned_rotations)
            self._owned_rotations = None
        self.signature = None
        if joints is None and path is None:
            self._camera_initialized=False;self._camera_project=None
        project=path.parent if path is not None else None
        fit=not self._camera_initialized or project!=self._camera_project
        self.path = path
        self.joints = joints
        self.rotations = rotations
        self.mesh_frames, self.mesh_asset = mesh_frames, mesh_asset
        self.mesh_presented_index = None
        if joints is None and not self.people_mode and self.mesh_renderer is not None and OPENGL_VIEW and self.isValid():
            self.makeCurrent()
            self.mesh_renderer.release_buffers()
            self.doneCurrent()
        if self.joints is not None:
            self.floor = self.people_scene.reference['floor'] if self.people_scene else summary["floor"]
            self.body_height = summary["height"] + .16  # Mesh extends above the head joint.
            self.scene_span = summary["span"]
            if fit:
                if not self.people_mode:
                    self.scene_center = summary["center"].copy()
                    self.scene_center[1] = self.floor + self.body_height * 0.50
                self._camera_project=project;self._camera_initialized=True
            if fit and self.auto_fit:
                self.fit_view()
        if self.people_scene and self.people_scene.summary:
            self.apply_scene_summary()
        self.update()

    def set_overlay_takes(self, takes):
        self.overlay_takes = list(takes or [])
        # Takes, their transforms and their arrays are replaced together; the
        # edited-body cache belongs to the old set.
        self._overlay_edit.clear()
        self._overlay_edit_stamp = None
        if not self.overlay_takes:
            self.angle_world_note = ''
            self.angle_mesh_error = None
            self.release_overlay_meshes()
        self.update()

    def overlay_frame(self, take):
        """The frame of this angle's take at the shared source time."""
        joints = take.get('joints')
        if joints is None or not len(joints):
            return None
        start, fps = take.get('start'), take.get('fps')
        if start is not None and fps:
            value = (self.scene_time - float(start)) * float(fps)
            if -1e-6 <= value < len(joints) - 1e-6:
                return max(0, int(np.floor(value + 1e-6)))
            return None
        return min(self.index, len(joints) - 1)

    def edit_source_frame(self, index, start=None, fps=None, edit_start=None, edit_fps=None):
        """Edited frame of the displayed take that covers another take's frame.

        Pose edits are stored against the displayed take's frames. Other angles
        are sampled by shared source time, so an edit applies to whichever of
        their frames covers the same time; an unedited frame stays as it is.
        """
        edit = self.pose_edit
        if edit is None or start is None or not fps or edit_start is None or not edit_fps:
            return None
        value = int(math.floor((float(start) + float(index) / float(fps) -
                                float(edit_start)) * float(edit_fps) + 1e-6))
        return value if value >= 0 and edit.touched(value) else None

    def edit_deltas(self, source, transform=None):
        """World-space bone deltas of an edited frame, in one angle's world."""
        deltas = self.pose_deltas(source)
        if deltas is None:
            return None
        deltas = np.asarray(deltas, float)
        if transform is None:
            return deltas
        transform = np.asarray(transform, float)
        try:
            inverse = np.linalg.inv(transform)
        except np.linalg.LinAlgError:
            return None
        return np.einsum('ij,bjk,kl->bil', inverse, deltas, transform)

    def edit_joints(self, joints, index, transform=None, start=None, fps=None,
                    edit_start=None, edit_fps=None):
        """A take's local joints with the displayed take's pose edit applied."""
        source = self.edit_source_frame(index, start, fps, edit_start, edit_fps)
        if source is None or joints is None or not 0 <= index < len(joints):
            return None
        deltas = self.edit_deltas(source, transform)
        if deltas is None:
            return None
        count = min(22, joints.shape[1], len(deltas))
        return (np.einsum('bij,bj->bi', deltas[:count, :3, :3],
                          np.asarray(joints[index, :count], float)) +
                deltas[:count, :3, 3])

    def overlay_edit_index(self, take, index):
        """Edited frame of the displayed take that covers this take's frame."""
        return self.edit_source_frame(index, take.get('start'), take.get('fps'),
                                      take.get('edit_start'), take.get('edit_fps'))

    def overlay_edit_values(self, take, index):
        """Edited joints and bone deltas for one overlay take.

        The displayed take's deltas are world-space, so they are conjugated
        through the angle's registration transform before they touch this
        take's own body. That is what makes every ghost body execute the same
        drag rather than the same joint-local rotation.
        """
        edit = self.pose_edit
        joints = take.get('joints')
        source = self.overlay_edit_index(take, index)
        if edit is None or source is None or joints is None or not 0 <= index < len(joints):
            return source, None, None
        stamp = (id(edit), edit.revision)
        if self._overlay_edit_stamp != stamp:
            self._overlay_edit_stamp = stamp
            self._overlay_edit.clear()
        key = (id(take), id(joints), id(take.get('mesh_frames')), index, source)
        cached = self._overlay_edit.get(key)
        if cached is None:
            deltas = self.edit_deltas(source, take.get('transform'))
            if deltas is None:
                return source, None, None
            count = min(22, joints.shape[1], len(deltas))
            points = (np.einsum('bij,bj->bi', deltas[:count, :3, :3],
                                np.asarray(joints[index, :count], float)) +
                      deltas[:count, :3, 3])
            cached = [points, deltas, None]
            self._overlay_edit[key] = cached
        return source, cached[0], cached[1]

    def overlay_edited_joints(self, take, index):
        """One overlay take's body with the displayed take's pose edit applied."""
        return self.overlay_edit_values(take, index)[1]

    def overlay_edited_mesh(self, take, index):
        """One overlay take's skinned mesh with the pose edit applied."""
        frames = take.get('mesh_frames')
        if frames is None or not 0 <= index < len(frames):
            return None
        source, _, deltas = self.overlay_edit_values(take, index)
        if deltas is None:
            return None
        key = (id(take), id(take.get('joints')), id(frames), index, source)
        cached = self._overlay_edit.get(key)
        if cached is None:
            return None
        if cached[2] is None:
            cached[2] = self.mesh_with_deltas(frames[index], deltas)
        return cached[2]

    def release_overlay_meshes(self):
        if self.overlay_mesh_renderers and OPENGL_VIEW and self.isValid():
            self.makeCurrent()
            for renderer in self.overlay_mesh_renderers.values():
                renderer.close()
            self.doneCurrent()
        self.overlay_mesh_renderers = {}

    def draw_overlay_takes(self, painter):
        """Every checked angle in the shared world, with its own body and skeleton.

        A transform comes from the angle session's static-camera/subject
        registration; without one the roots are aligned as before so a take
        whose camera is still loading is still comparable.
        """
        if self.people_mode or not self.overlay_takes:
            return False
        if not (self.show_other_mesh or (self.show_bones and self.show_other_skeleton)):
            return False
        ghost_drawn = False
        if self.show_other_mesh and OPENGL_VIEW:
            painter.beginNativePainting()
            try:
                from .mesh_gl import MeshRenderer
                used = set()
                for take in self.overlay_takes:
                    frames, asset = take.get('mesh_frames'), take.get('mesh_asset')
                    if frames is None or asset is None or take.get('transform') is None:
                        continue
                    index = self.overlay_frame(take)
                    if index is None:
                        continue
                    key = ('angle', take.get('index'), asset.get('key'))
                    used.add(key)
                    renderer = self.overlay_mesh_renderers.get(key)
                    if renderer is None:
                        renderer = MeshRenderer()
                        self.overlay_mesh_renderers[key] = renderer
                    renderer.load(asset)
                    # Pose Edit moves every visible body, not only the take it
                    # was made on; the edit is matched by source time.
                    frame = frames[index]
                    edited = self.overlay_edited_mesh(take, index)
                    token = 0
                    if edited is not None:
                        frame = edited
                        token = (id(self.pose_edit), self.pose_edit.revision,
                                 self.overlay_edit_index(take, index))
                    renderer.deform(frame, (str(take.get('index')), id(frames), index, token))
                    color = QColor(take.get('color', '#ffbd62'))
                    renderer.draw(*self._paint_camera, self.width(), self.height(),
                        (color.redF(), color.greenF(), color.blueF()),
                        transform=take.get('transform'),
                        clear_depth=not self._mesh_depth_cleared)
                    self._mesh_depth_cleared = True
                    ghost_drawn = True
                for key in list(self.overlay_mesh_renderers):
                    if key not in used:
                        self.overlay_mesh_renderers.pop(key).close()
                self.angle_mesh_error = None
            except Exception as error:
                self.angle_mesh_error = 'Cannot render angle body: ' + str(error)
            finally:
                painter.endNativePainting()
        if not self.show_bones or not self.show_other_skeleton:
            return ghost_drawn
        from .mixamo_rig import BODY_PARENTS
        anchor = None
        if self.joints is not None:
            anchor = np.asarray(self.joints[min(self.index, len(self.joints) - 1), 0], float)
        drawn = False
        for take in self.overlay_takes:
            joints = take.get('joints')
            if joints is None or not len(joints):
                continue
            index = self.overlay_frame(take)
            if index is None:
                continue
            points = self.overlay_edited_joints(take, index)
            if points is None:
                points = np.asarray(joints[index, :22], float)
            if not np.all(np.isfinite(points)):
                continue
            transform = take.get('transform')
            if transform is not None:
                transform = np.asarray(transform, float)
                points = points @ transform[:3, :3].T + transform[:3, 3]
            elif anchor is not None:
                points = points + (anchor - points[0])
            parents = np.asarray(BODY_PARENTS[:len(points)], int)
            segments = self.projected_segments([[points[bone], points[parent]]
                                                for bone, parent in enumerate(parents) if parent >= 0])
            color = QColor(take.get('color', '#ffbd62'))
            if segments:
                painter.setPen(QPen(color, 1.8, Qt.SolidLine, Qt.RoundCap))
                painter.drawLines(segments)
            xy, depth, focal = self.project(points)
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            for (x, y), z in zip(xy, depth):
                if z > 0.08:
                    size = max(1.5, min(4.0, focal * .012 / z))
                    painter.drawEllipse(QPointF(float(x), float(y)), size, size)
            if depth[0] > 0.08:
                previous = painter.font()
                label_font = QFont(previous)
                label_font.setPixelSize(11)
                painter.setFont(label_font)
                painter.setPen(color)
                painter.drawText(QPointF(float(xy[0][0]) + 9, float(xy[0][1]) - 8),
                                 painter.fontMetrics().elidedText(str(take.get('label', '')), Qt.ElideRight, 150))
                painter.setFont(previous)
            drawn = True
        return drawn

    def set_fused_take(self, take):
        """Receive every person's consensus take; None hides and releases them."""
        takes = [] if take is None else (list(take) if isinstance(take, (list, tuple)) else [take])
        takes = [item for item in takes if item]
        if not takes:
            self.release_fused_renderer()
        self.fused_takes = takes
        self.fused_take = takes[0] if takes else None
        self._fused_cache.clear()
        self._fused_pose_cache.clear()
        self._fused_weights.clear()
        self._fused_handle_takes.clear()
        self._handles_key = None
        self.fused_error = None
        self.update()

    def release_fused_renderer(self):
        if self.fused_renderers and OPENGL_VIEW and self.isValid() and self.makeCurrent():
            try:
                for renderer in self.fused_renderers.values():
                    renderer.close()
            finally:
                self.doneCurrent()
        self.fused_renderers = {}
        self.fused_renderer = None

    def fused_offsets(self, take=None):
        """Per-frame pull toward each checked angle (0 centre, 1 that angle)."""
        take = self.fused_take if take is None else take
        weights = (take or {}).get('weights') or {}
        value = weights.get(self.index)
        if value is None:
            value = weights.get(str(self.index))
        return value or {}

    def fused_base(self, take=None):
        """One person's consensus skeleton and surface, before joint drags.

        The angles are already registered into one world, so this is a pure
        weighted average: skeleton points are averaged and then re-lengthened
        to the reference take's bone profile, and the matching SMPL-X surfaces
        are averaged vertex by vertex. At pull 1 a single angle is reproduced
        exactly, at 0 the result is the centre (midpoint/centroid) body. Joint
        drags are solved on top of this by ``fused_values``.
        """
        take = self.fused_take if take is None else take
        if not take or take.get('visible') is False or self.people_mode:
            return None
        angles = take.get('angles') or []
        if len(angles) < 2:
            return None
        offsets = self.fused_offsets(take)
        frames = []
        for item in angles:
            index = self.overlay_frame(item)
            if index is not None:
                frames.append((item, index))
        if len(frames) < 2:
            return None
        stamp = (id(self.pose_edit), self.pose_edit.revision) if self.pose_edit is not None else None
        key = (id(take), self.index, tuple((item.get('index'), id(item.get('joints')),
                                            id(item.get('mesh_frames')), index,
                                            round(float(offsets.get(item.get('index'), 0.)), 4))
                                           for item, index in frames), stamp)
        cached = self._fused_cache.get(key)
        if cached is not None:
            return cached
        from .fuse import blend_weights, fuse_points, fuse_vertices, lock_bone_lengths
        entries = [(item, index, float(offsets.get(item.get('index'), 0.)))
                   for item, index in frames]
        weights = blend_weights([offset for _, _, offset in entries])
        points = []
        for item, index, _ in entries:
            edited = self.overlay_edited_joints(item, index)
            value = np.asarray(edited if edited is not None else item['joints'][index, :22], float)
            transform = item.get('transform')
            if transform is not None:
                transform = np.asarray(transform, float)
                value = value @ transform[:3, :3].T + transform[:3, 3]
            points.append(value)
        fused = fuse_points(np.asarray(points, float), weights)
        parents = take.get('parents')
        lengths = take.get('lengths')
        parents = np.zeros(0, int) if parents is None else np.asarray(parents, int)
        lengths = np.zeros(0, float) if lengths is None else np.asarray(lengths, float)
        if len(parents) and len(lengths) == len(parents) and len(fused) >= len(parents):
            fused = lock_bone_lengths(fused[:len(parents)], parents, lengths)
        meshes = []
        for item, index, _ in entries:
            array, asset = item.get('mesh_frames'), item.get('mesh_asset')
            if array is None or asset is None or not 0 <= index < len(array):
                continue
            frame = self.overlay_edited_mesh(item, index)
            meshes.append((item, np.asarray(frame if frame is not None else array[index]), asset))
        vertices = None
        if len(meshes) == len(entries):
            from .mesh_data import reference_vertices
            values = []
            for item, frame, asset in meshes:
                value = reference_vertices(asset['packed'], frame, int(asset['vertex_count']))
                transform = item.get('transform')
                if transform is not None:
                    transform = np.asarray(transform, float)
                    value = value @ transform[:3, :3].T + transform[:3, 3]
                values.append(value)
            vertices = fuse_vertices(np.asarray(values, float), weights)
        result = dict(joints=fused, vertices=vertices, parents=parents, key=key)
        self._fused_cache[key] = result
        while len(self._fused_cache) > 6:
            self._fused_cache.pop(next(iter(self._fused_cache)))
        return result

    def fused_targets(self, take=None):
        """Per-joint drag offsets for the frame on screen, in world metres."""
        take = self.fused_take if take is None else take
        if not take:
            return {}
        rows = (take.get('joint_targets') or {}).get(self.index)
        if rows is None:
            rows = (take.get('joint_targets') or {}).get(str(self.index)) or {}
        values = {}
        for joint, delta in (rows or {}).items():
            try:
                values[int(joint)] = np.asarray(delta, float).reshape(3)
            except (TypeError, ValueError):
                continue
        if self._fused_preview_frame == self.index:
            slot = take.get('person') or take.get('label') or 'fused'
            for (preview_slot, joint), delta in self._fused_preview.items():
                if str(preview_slot) == str(slot):
                    values[int(joint)] = np.asarray(delta, float).reshape(3)
        return values

    def fused_values(self, take=None):
        """Consensus body with each dragged joint solved by chain rotation."""
        base = self.fused_base(take)
        if base is None:
            return None
        targets = self.fused_targets(take if take is not None else self.fused_take)
        if not targets:
            return base
        signature = tuple(sorted((joint, float(delta[0]), float(delta[1]), float(delta[2]))
                                 for joint, delta in targets.items()))
        key = base['key'] + (signature,)
        cached = self._fused_pose_cache.get(key)
        if cached is not None:
            return cached
        from .fused_ik import bone_weights, skin_vertices, solve_targets
        joints = solve_targets(base['joints'], base['parents'], targets)
        vertices = base.get('vertices')
        parents = base['parents']
        if vertices is not None and len(parents) and len(parents) == len(joints):
            bone_key = (base['key'], id(vertices), len(vertices))
            weights = self._fused_weights.get(bone_key)
            if weights is None:
                weights = bone_weights(vertices, base['joints'], parents)
                self._fused_weights[bone_key] = weights
                while len(self._fused_weights) > 4:
                    self._fused_weights.pop(next(iter(self._fused_weights)))
            vertices = skin_vertices(vertices, base['joints'], joints, parents,
                                     weights=weights)
        result = dict(joints=joints, vertices=vertices)
        self._fused_pose_cache[key] = result
        while len(self._fused_pose_cache) > 6:
            self._fused_pose_cache.pop(next(iter(self._fused_pose_cache)))
        return result

    def draw_fused_take(self, painter):
        """Draw every person's consensus body, then its skeleton."""
        drawn = False
        for take in list(self.fused_takes):
            if self._draw_fused_one(painter, take):
                drawn = True
        return drawn

    def _draw_fused_one(self, painter, take):
        if not (self.show_fused_mesh or (self.show_bones and self.show_fused_skeleton)):
            self.fused_error = None
            return False
        try:
            values = self.fused_values(take)
        except Exception as error:
            self.fused_error = 'Cannot fuse ' + str(take.get('label', 'the checked angles')) + ': ' + str(error)
            return False
        if values is None or take is None:
            return False
        color = QColor(take.get('color') or '#eff3f7')
        slot = take.get('person') or take.get('label') or 'fused'
        result = False
        vertices = values.get('vertices')
        if (self.show_fused_mesh and vertices is not None and OPENGL_VIEW
                and self._paint_camera is not None
                and take.get('offsets') is not None and take.get('neighbors') is not None):
            painter.beginNativePainting()
            try:
                from .rig_gl import RigRenderer
                renderer = self.fused_renderers.get(slot)
                if renderer is None:
                    renderer = RigRenderer()
                    self.fused_renderers[slot] = renderer
                topology = ('fused', id(take.get('faces')), len(vertices))
                asset = dict(key=topology, faces=take['faces'], mode='raw',
                             vertex_count=len(vertices), topology_key=topology,
                             offsets=take['offsets'], neighbors=take['neighbors'])
                renderer.load(asset)
                key = ('fused', slot, self.index, id(values))
                renderer.deform(np.asarray(vertices, np.float32).reshape(-1), key)
                renderer.draw(*self._paint_camera, self.width(), self.height(),
                    (color.redF(), color.greenF(), color.blueF()),
                    clear_depth=not self._mesh_depth_cleared)
                self._mesh_depth_cleared = True
                self.fused_error = None
                result = True
            except Exception as error:
                self.fused_error = 'Cannot render fused body: ' + str(error)
            finally:
                painter.endNativePainting()
        if not self.show_bones or not self.show_fused_skeleton:
            return result
        points = values.get('joints')
        if points is None or not np.all(np.isfinite(points)):
            return result
        from .mixamo_rig import BODY_PARENTS
        parents = np.asarray(BODY_PARENTS[:len(points)], int)
        segments = self.projected_segments([[points[bone], points[parent]]
                                            for bone, parent in enumerate(parents) if parent >= 0])
        if segments:
            painter.setPen(QPen(color, 2.0, Qt.SolidLine, Qt.RoundCap))
            painter.drawLines(segments)
        xy, depth, focal = self.project(points)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        for (x, y), z in zip(xy, depth):
            if z > 0.08:
                size = max(1.5, min(4.0, focal * .012 / z))
                painter.drawEllipse(QPointF(float(x), float(y)), size, size)
        if depth[0] > 0.08:
            previous = painter.font()
            label_font = QFont(previous)
            label_font.setPixelSize(11)
            painter.setFont(label_font)
            painter.setPen(color)
            painter.drawText(QPointF(float(xy[0][0]) + 9, float(xy[0][1]) - 8),
                             painter.fontMetrics().elidedText(str(take.get('label', 'Fused')),
                                                             Qt.ElideRight, 150))
            painter.setFont(previous)
        return True

    def apply_scene_summary(self):
        summary=self.people_scene.summary
        self.floor=summary['floor'];self.body_height=summary['height']+.16
        self.scene_span=summary['span']
        if self.scene_fit_root!=self.people_scene.root:
            self.scene_center=np.asarray(summary['center']).copy()
            self.scene_center[1]=self.floor+self.body_height*.5

    def set_people_scene(self,scene):
        self.release_scene_renderers()
        self.people_scene=scene;self.scene_presented={}
        if scene and scene.summary:
            self.apply_scene_summary()
            if self.scene_fit_root!=scene.root:
                if self.auto_fit:self.fit_view()
                self.scene_fit_root=scene.root
        self.update()

    def release_scene_renderers(self):
        self.release_target_renderers()
        if self.scene_renderers and OPENGL_VIEW and self.isValid():
            self.makeCurrent()
            for renderer in self.scene_renderers.values():renderer.close()
            self.doneCurrent()
        self.scene_renderers={}

    def release_target_renderers(self):
        if (self.target_renderers or self.bone_renderers) and OPENGL_VIEW and self.isValid():
            self.makeCurrent()
            for renderer in [*reversed(list(self.target_renderers.values())),*self.bone_renderers.values()]:renderer.close()
            self.doneCurrent()
        self.target_renderers={};self.bone_renderers={};self.bone_error=None

    def draw_target(self,slot,asset,frame,key,color,transform=None,clear_depth=True):
        from .rig_gl import RigRenderer
        topology=asset.get('topology_key',asset['key'])
        if slot in self.target_renderers:
            previous=self.target_renderers[slot]
            if previous.shared and previous.shared.topology_key!=topology:self.target_renderers.pop(slot).close()
        if slot not in self.target_renderers:
            shared=next((r for r in self.target_renderers.values() if r.shared is None and r.topology_key==topology),None) if asset.get('mode')=='raw' else None
            self.target_renderers[slot]=RigRenderer(shared)
        renderer=self.target_renderers[slot];renderer.load(asset);renderer.deform(frame,key)
        renderer.draw(*self._paint_camera,self.width(),self.height(),color,transform=transform,clear_depth=clear_depth)

    def draw_bones(self,painter,actors=None):
        if not self.show_bones:return
        entries=[];missing=False
        if actors is not None:
            for take,frame in actors:
                if take.target_asset is None or 'bones' not in take.target_asset or 'rig' not in take.arrays:
                    missing=True;continue
                entries.append(((take.ident,str(take.project)),take.target_asset['bones'],take.arrays['rig'][frame],frame,take.transform))
        elif self.joints is not None:
            if not self.show_selected_skeleton:
                return
            frame=self.displayed_frames(self.index) if self.target_asset is not None else None
            if self.target_asset is not None and 'bones' in self.target_asset and frame is not None:
                entries.append(('single',self.target_asset['bones'],frame,self.index,None))
            else:missing=True
        if OPENGL_VIEW and entries:
            painter.beginNativePainting()
            try:
                from .bone_gl import BoneRenderer
                used=set()
                # One fresh depth pass puts every bone in front of all Raw
                # meshes while retaining occlusion between bones and actors.
                for ordinal,(slot,asset,frame,index,transform) in enumerate(entries):
                    used.add(slot)
                    if slot not in self.bone_renderers:self.bone_renderers[slot]=BoneRenderer()
                    renderer=self.bone_renderers[slot];renderer.load(asset);renderer.deform(frame,(asset['key'],index,self.edit_token(index)))
                    # Same colour as the body it belongs to, like the one-line
                    # ghost skeletons, instead of a fixed highlight colour.
                    renderer.draw(*self._paint_camera,self.width(),self.height(),
                        color=(self.body_color.redF(),self.body_color.greenF(),self.body_color.blueF()),
                        transform=transform,clear_depth=ordinal==0)
                for slot in list(self.bone_renderers):
                    if slot not in used:self.bone_renderers.pop(slot).close()
                self.bone_error=None
            except Exception as error:self.bone_error='Cannot render export bones: '+str(error)
            finally:painter.endNativePainting()
        if missing or self.bone_error:
            painter.setPen(QColor('#e0b06c'))
            painter.drawText(self.rect().adjusted(18,105,-95,-80),Qt.AlignTop|Qt.TextWordWrap,
                self.bone_error or 'Export bone overlay unavailable for this result. Use Prepare Preview / Apply Correction.')

    def scene_actors(self):
        return self.people_scene.actors_at(self.scene_time,self.scene_visible,self.path.parent if self.path else None) if self.people_scene else []

    def draw_names(self,painter,actors=None):
        from .name_overlay import body_points,label_rect,separate_labels
        self.name_labels_presented=[]
        if not self.show_names:return
        entries=[]
        if actors is not None:
            for take,frame in actors:
                if self.scene_presented.get(take.ident)!=(str(take.project),frame):continue
                joints=take.arrays.get('raw_joints') if take.native_required else take.arrays.get('joints')
                if joints is None:joints=take.arrays['joints']
                rig=take.arrays.get('rig')
                points=body_points(joints[frame],rig[frame] if rig is not None else None,
                                   take.target_asset,take.transform)
                entries.append((self.scene_names.get(take.ident,f'Person {take.ident}'),points))
        elif self.single_actor_visible and self.joints is not None and not self.mesh_error and self.mesh_presented_index==self.index:
            points=body_points(self.joints[self.index],
                              self.displayed_frames(self.index),self.target_asset)
            entries.append((self.actor_name,points))
        entries.extend(self.character_name_points)
        painter.save()
        font=QFont(painter.font());font.setPixelSize(14);font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        metrics=painter.fontMetrics()
        for name,points in entries:
            text=metrics.elidedText(name,Qt.ElideRight,min(300,max(0,self.width()-36)))
            xy,depth,focal=self.project(points)
            rect=label_rect(xy,depth,focal,self.width(),self.height(),metrics.horizontalAdvance(text),metrics.height())
            if rect is None or not text:continue
            rect=separate_labels(rect,[r for _,r in self.name_labels_presented],self.width())
            painter.setPen(QPen(QColor(255,255,255,65),1))
            painter.setBrush(QColor(24,27,31,215))
            painter.drawRoundedRect(rect,5,5)
            painter.setPen(QColor('#f4f4f4'))
            painter.drawText(rect.adjusted(10,0,-10,0),Qt.AlignCenter,text)
            self.name_labels_presented.append((name,rect))
        painter.restore()

    def set_body_color(self,color):
        chosen=QColor(color)
        if chosen.isValid():
            self.body_color=chosen
            self.update()

    def target(self):
        if self.live_active:
            target=self.scene_center.copy()
            if self.follow and self.live_data is not None:target[[0,2]]=self.live_data["joints"][0,[0,2]]
            return target+self.pan
        target = self.scene_center.copy()
        if self.follow and self.people_scene is not None:
            actors=self.scene_actors()
            roots=[self.scene_joint_points(take,frame)[0] for take,frame in actors]
            if roots:target[[0,2]]=np.mean(roots,axis=0)[[0,2]]
        elif self.follow and self.joints is not None:
            target[[0, 2]] = self.joints[min(self.index, len(self.joints) - 1), 0, [0, 2]]
        return target + self.pan

    def scene_joint_points(self,take,frame):
        points=take.arrays.get('raw_joints') if getattr(take,'native_required',False) else take.arrays.get('joints')
        return points[frame]@take.transform[:3,:3].T+take.transform[:3,3] if points is not None else take.points(frame)

    def fit_view(self):
        self.pan[:] = 0
        span = max(self.body_height,self.scene_span) if self.people_scene else self.body_height
        if not self.follow and self.joints is not None:
            span = self.scene_span
        aspect = max(0.4, self.width() / max(1, self.height()))
        self.distance = max(1.0, span * 0.60 / math.tan(math.radians(20)) / min(1.0, aspect))
        self.auto_fit = True
        self.update()

    def frame_all(self):
        if self.live_active:
            if self.live_data is not None:
                v=self.live_data.get("bounds",self.live_data.get("vertices"));self.scene_center=(v.min(0)+v.max(0))*.5;self.body_height=float(max(1.,np.ptp(v,axis=0).max()));self.scene_span=self.body_height
            self.fit_view();return
        # Explicit user framing may recenter. Replacing a corrected preview or
        # resizing the widget must retain the existing world-space camera Y.
        if self.people_scene is not None and self.people_scene.summary:
            self.scene_center=np.asarray(self.people_scene.summary['center']).copy()
        self.scene_center[1]=self.floor+self.body_height*.5
        self.fit_view()
        if self.character_workspace:
            bounds=[]
            self.makeCurrent()
            try:
                for c,data,matrix,frame,transform in self.character_workspace.character_draws():
                    renderer=self.character_renderers.get(data['asset']['key'])
                    if renderer is None:continue
                    v=renderer.read_vertices()[:,:3]
                    if transform is not None:
                        T=np.asarray(transform);v=v@T[:3,:3].T+T[:3,3]
                    bounds.extend([v.min(0),v.max(0)])
            finally:self.doneCurrent()
            if bounds:
                points=np.array(bounds);center=(points.min(0)+points.max(0))*.5
                if self.joints is None and self.people_scene is None:self.scene_center=center
                span=2*float(np.max(np.linalg.norm(points-self.target(),axis=1)))
                aspect=max(.4,self.width()/max(1,self.height()))
                self.distance=max(self.distance,span*.60/math.tan(math.radians(20))/min(1.,aspect))
                self.update()

    def set_follow(self, enabled):
        self.follow = enabled
        self.frame_all()

    def set_view(self, name, fit=True):
        self.yaw, self.pitch = {"Perspective": (-2.76, .20), "Front": (math.pi, 0),
            "Back": (0, 0), "Right": (math.pi / 2, 0), "Left": (-math.pi / 2, 0),
            "Top": (0, math.pi / 2 - .001), "Bottom": (0, -math.pi / 2 + .001)}[name]
        self.view_name = name
        if fit:
            self.frame_all()
        else:
            self.auto_fit = False
            self.update()
        self.view_changed.emit(name)

    def camera(self):
        target = self.target()
        offset = self.distance * np.array([math.sin(self.yaw) * math.cos(self.pitch),
                                          math.sin(self.pitch), math.cos(self.yaw) * math.cos(self.pitch)])
        eye = target + offset
        forward = -offset / self.distance
        right = np.cross(forward, [0, 1, 0])
        right /= np.linalg.norm(right)
        up = np.cross(right, forward)
        return eye, np.array([right, up, forward])

    def project(self, points):
        eye, basis = self._paint_camera if self._paint_camera is not None else self.camera()
        view = (np.asarray(points) - eye) @ basis.T
        focal = self.height() * 0.5 / math.tan(math.radians(20))
        depth = np.maximum(view[..., 2], 0.03)
        xy = np.stack([self.width() / 2 + view[..., 0] * focal / depth,
                       self.height() / 2 - view[..., 1] * focal / depth], axis=-1)
        return xy, view[..., 2], focal

    def mousePressEvent(self, event):
        if self.edit_pose and event.button()==Qt.LeftButton and not event.modifiers()&Qt.ShiftModifier:
            hit=self.pose_hit(event.position())
            if hit is not None:
                self.setFocus(Qt.MouseFocusReason)
                key,depth=hit[1],hit[2]
                # Clicking a joint of either skeleton is what takes focus: the
                # displayed take and the fused/calculated body are separate
                # edit targets, and the grab decides which one a drag moves.
                fused=key[0]=='fused'
                self.edit_focus=key[:2] if fused else ('take',)
                # Ctrl rolls the grabbed bone about its own axis: the third
                # degree of freedom a drag cannot reach by aiming the tail.
                roll=event.position().x() if event.modifiers()&Qt.ControlModifier and not fused else None
                # A tip, and any bone past the body (fingers), has no child
                # joint to move, so the drag aims that bone's own tail at the
                # pointer; the tail at press keeps the motion absolute.
                anchor=None
                if roll is None and not fused and (key[0]=='tip' or self.pose_aims(key[1])):
                    anchor=self.bone_tip(self.edit_index(),key[1])
                self._edit_drag=(key,depth,self.unproject(event.position(),depth),anchor,roll)
                self._edit_hover=key
                self.setCursor(Qt.ClosedHandCursor);event.accept();return
        if event.button() == Qt.LeftButton:
            for center, name in reversed(self._gizmo_hits):
                if (event.position() - center).manhattanLength() <= 14:
                    self.set_view(name, fit=False)
                    self.drag_point = None
                    event.accept()
                    return
        self.drag_point = event.position()

    def mouseReleaseEvent(self, event):
        if self._edit_drag is not None:
            fused=self._edit_drag[0][0]=='fused'
            self._edit_drag=None;self.setCursor(Qt.ArrowCursor);self.update()
            # One refresh per completed drag, not one per mouse-move.
            if fused:
                self.emit_fused_edits()
            else:
                self.pose_edited.emit()
        self.drag_point = None
        if self._camera_update_timer.isActive():
            self._camera_update_timer.stop()
            self.update()

    def request_camera_update(self):
        # Keep every input delta, but submit only the latest camera per display
        # interval. A single timer bounds work without an idle render loop.
        screen = self.screen()
        rate = screen.refreshRate() if screen is not None else 60.
        rate = min(240., max(30., rate if math.isfinite(rate) and rate > 0 else 60.))
        remaining = 1. / rate - (time.monotonic() - self._camera_paint_at)
        if remaining <= 0:
            self._camera_update_timer.stop()
            self.update()
        elif not self._camera_update_timer.isActive():
            self._camera_update_timer.start(max(1, math.ceil(remaining * 1000)))

    def mouseMoveEvent(self, event):
        if self._edit_drag is not None:
            self.edit_pose_at(event.position())
            event.accept()
            return
        if self.drag_point is None:
            if self.edit_pose:
                hit=self.pose_hit(event.position())
                previous=self._edit_hover
                self._edit_hover=hit[1] if hit else None
                # A cursor change per mouse-move is a Wayland round trip; only set
                # it when the handle under the pointer actually changes.
                wanted=Qt.SizeAllCursor if hit else Qt.ArrowCursor
                if self.cursor().shape()!=wanted:self.setCursor(wanted)
                if previous!=self._edit_hover:self.update()
                return
            hovered = next((name for center, name in reversed(self._gizmo_hits)
                            if (event.position() - center).manhattanLength() <= 14), None)
            self.setCursor(Qt.PointingHandCursor if hovered else Qt.ArrowCursor)
            return
        delta = event.position() - self.drag_point
        if event.buttons() & Qt.LeftButton and not event.modifiers() & Qt.ShiftModifier:
            self.yaw -= delta.x() * 0.008
            self.pitch = np.clip(self.pitch + delta.y() * 0.006, -1.45, 1.55)
            if self.view_name != "Perspective":
                self.view_name = "Perspective"
                self.view_changed.emit("Perspective")
        elif event.buttons() & (Qt.RightButton | Qt.MiddleButton | Qt.LeftButton):
            _, basis = self.camera()
            scale = 2 * self.distance * math.tan(math.radians(20)) / max(1, self.height())
            self.pan += (-basis[0] * delta.x() + basis[1] * delta.y()) * scale
        self.auto_fit = False
        self.drag_point = event.position()
        self.request_camera_update()

    def wheelEvent(self, event):
        self.distance = np.clip(self.distance * math.exp(-event.angleDelta().y() / 120 * 0.12), 0.4, 80)
        self.auto_fit = False
        self.request_camera_update()
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self.frame_all()

    def keyPressEvent(self, event):
        if self.edit_pose and self.pose_edit is not None and event.modifiers()&Qt.ControlModifier and event.key()==Qt.Key_Z:
            self.pose_edit.redo() if event.modifiers()&Qt.ShiftModifier else self.pose_edit.undo()
            self.pose_edited.emit();self.update();event.accept();return
        if event.key()==Qt.Key_Escape and self._edit_drag is not None:
            self._edit_drag=None;self.setCursor(Qt.ArrowCursor);self.update();event.accept();return
        super().keyPressEvent(event)

    def resizeEvent(self, event):
        if self.auto_fit:
            self.fit_view()
        super().resizeEvent(event)

    def closeEvent(self, event):
        self._camera_update_timer.stop()
        self.set_motion(None)
        self.cleanup_gl()
        super().closeEvent(event)

    def initializeGL(self):
        self.context().aboutToBeDestroyed.connect(self.cleanup_gl)

    def cleanup_gl(self):
        self.release_live_renderer()
        self.clear_characters()
        self.release_overlay_meshes()
        self.release_scene_renderers()
        if self.mesh_renderer is not None:
            self.makeCurrent()
            self.mesh_renderer.close()
            self.mesh_renderer = None
            self.doneCurrent()

    def clear_characters(self):
        self.character_name_points=[]
        if not self.character_renderers:return
        self.makeCurrent()
        for renderer in self.character_renderers.values():renderer.close()
        self.character_renderers.clear()
        self.doneCurrent()

    def draw_characters(self,painter):
        self.character_name_points=[]
        workspace=self.character_workspace
        if workspace is None or not OPENGL_VIEW:return False
        draws=list(workspace.character_draws())
        drawn=False
        painter.beginNativePainting()
        try:
            from .character_gl import CharacterRenderer
            active={data['asset']['key'] for _,data,*_ in draws}
            for key in list(self.character_renderers):
                if key not in active:self.character_renderers.pop(key).close()
            # Characters occupy their own depth layer above all source meshes.
            # Keep depth between characters so they still occlude each other.
            clear=True
            for character,data,matrix,frame,transform in draws:
                key=data['asset']['key']
                if key not in self.character_renderers:self.character_renderers[key]=CharacterRenderer()
                renderer=self.character_renderers[key]
                renderer.load(data['asset'],data['palette']);renderer.deform(matrix,(key,frame))
                renderer.draw(*self._paint_camera,self.width(),self.height(),transform=transform,clear_depth=clear)
                if self.show_names:
                    from .name_overlay import character_points
                    points=character_points(data['asset'].get('name_samples'),matrix,
                        np.asarray(transform) if transform is not None else None)
                    self.character_name_points.append((character['name'],points))
                drawn=True
                clear=False
            self.character_error=None
        except Exception as exc:self.character_error=str(exc)
        finally:painter.endNativePainting()
        if self.character_error:
            painter.setPen(QColor('#e0b06c'));painter.drawText(18,100,'Character: '+self.character_error[:160])
        return drawn

    def paintEvent(self,event):
        self._camera_paint_at = time.monotonic()
        if OPENGL_VIEW:
            super().paintEvent(event)
        else:
            self.paint_scene(event)

    def paintGL(self):
        if self.live_active:
            from .pear.live_view import LiveRenderer
            if self._pear_renderer is None:self._pear_renderer=LiveRenderer(self)
            self._paint_camera=self.camera()
            try:self._pear_renderer.paint(self)
            except Exception as e:self.live_message='PEAR preview: '+str(e)
            self._pear_notice.setGeometry(self.rect());self._pear_notice.setText(self.live_message)
            self._pear_notice.setVisible(bool(self.live_message));return
        self._pear_notice.hide()
        self.paint_scene(None)

    def foot_lock_discs(self,index,joints,activity=None,floor=None):
        """Return at most two fixed-size circles on the displayed floor plane."""
        if not self.show_foot_locks:return []
        active = activity if activity is not None else self.foot_lock_activity(index) if self.foot_lock_activity is not None else (False,False)
        discs = []
        if floor is None and getattr(self,'foot_lock_levels',None) is not None:
            floor=self.foot_lock_levels(index)
        for foot, locked in enumerate(active[:2]):
            if not locked:continue
            center = (joints[7+foot] + joints[10+foot]) * .5
            level=self.floor if floor is None else floor[foot] if isinstance(floor,(list,tuple,np.ndarray)) else floor
            center[1] = level + .008
            if np.all(np.isfinite(center)):
                discs.append((foot, self._contact_circle + center))
        return discs

    def set_correction_floor(self,height,automatic=True,pending=False,enabled=True):
        self.correction_floor=float(height) if height is not None and math.isfinite(height) else None
        self.correction_floor_auto=automatic
        self.correction_floor_pending=pending
        self.correction_floor_enabled=enabled
        self.update()

    def hand_lock_discs(self,index,frames,activity=None,transform=None):
        """Palm centres from the displayed rig, independent of floor and finger curl.

        The four non-thumb knuckle pivots and wrist bound the palm. They retain
        source positions; using their centre avoids following fingertips or
        confusing the wrist pivot with the palm. No inference/mesh work here.
        """
        if not self.show_foot_locks or frames is None:return []
        active=activity if activity is not None else self.hand_lock_activity(index) if self.hand_lock_activity else (False,False)
        if frames.shape!=(52,4,4):return []
        points=frames[:,:3,3]
        discs=[]
        for hand,locked in enumerate(active[:2]):
            if not locked:continue
            wrist=points[20+hand]
            knuckles=points[np.array([25,28,31,34])+15*hand].mean(axis=0)
            center=(wrist+knuckles)*.5
            if transform is not None:center=center@transform[:3,:3].T+transform[:3,3]
            # Horizontal support indicator at palm height: a table must not
            # be projected onto the foot floor. This does not infer a surface.
            if np.isfinite(center).all():discs.append((hand,center+self._contact_circle*(.10/.16)))
        return discs

    def draw_hand_locks(self,painter,index,frames,activity=None,transform=None):
        self.draw_contact_discs(painter,self.hand_lock_discs(index,frames,activity,transform),CONTACT_COLORS[2:])

    def draw_people_hand_locks(self,painter,actors):
        if not self.show_foot_locks:return
        for take,frame in actors:
            rig=take.arrays.get('rig')
            if rig is None:continue
            selected=take.ident==self.scene_selected and self.path is not None and take.project==self.path.parent
            activity=None if selected else take.active_contacts(frame)[2:4]
            self.draw_hand_locks(painter,frame,rig[frame],activity,take.transform)

    def correction_floor_geometry(self):
        if not getattr(self,'correction_floor_applicable',True):return None
        if not self.show_correction_floor or self.correction_floor is None:return None
        center=self.scene_center
        if self.people_mode:
            if self.people_scene is None:return None
            actors=self.scene_actors()
            if not actors:return None
            center=np.mean([self.scene_joint_points(take,frame)[0] for take,frame in actors],axis=0)
        elif self.joints is not None:
            center=self.joints[min(self.index,len(self.joints)-1),0]
        else:return None
        from .floor_overlay import geometry
        return geometry(center,self.correction_floor,self.grid_floor)

    def draw_correction_floor(self,painter,lines3d):
        geometry=self.correction_floor_geometry()
        if geometry is None:return False
        from .floor_overlay import COLOR,clip_polygon
        corners,lines,ruler=geometry
        eye,basis=self._paint_camera
        view=clip_polygon(corners,eye,basis)
        if len(view)>=3:
            focal=self.height()*.5/math.tan(math.radians(20))
            xy=view[:,:2]*focal/view[:,2:]
            xy[:,0]+=self.width()/2;xy[:,1]=self.height()/2-xy[:,1]
            tint=QColor(COLOR);tint.setAlpha(24)
            painter.setBrush(tint);painter.setPen(Qt.NoPen)
            painter.drawPolygon(QPolygonF([QPointF(*p) for p in xy]))
        lines3d(lines,'#9c8058',.75)
        lines3d(np.stack((corners,np.roll(corners,-1,axis=0)),axis=1),COLOR,1.8)
        lines3d(ruler,COLOR,1.7)
        if abs(self.correction_floor-self.grid_floor)>=.0005:
            xy,depth,_=self.project(ruler[0,0])
            if depth>.08 and 0<xy[0]<self.width()-65 and 20<xy[1]<self.height()-90:
                painter.save();font=painter.font();font.setPixelSize(11);painter.setFont(font)
                painter.setPen(QColor(COLOR))
                painter.drawText(QPointF(xy[0]+7,xy[1]-6),f'{(self.correction_floor-self.grid_floor)*100:+.1f} cm')
                painter.restore()
        return True

    def draw_foot_locks(self,painter,index,joints,activity=None,floor=None):
        self.draw_contact_discs(painter,self.foot_lock_discs(index,joints,activity,floor),FOOT_COLORS)

    def joint_lock_discs(self,index,joints,frames=None,activity=None):
        """Knee, elbow and hip locks: same disc, fixed to the named joint."""
        if not self.show_foot_locks:return []
        active=activity if activity is not None else self.joint_lock_activity(index) if self.joint_lock_activity else (False,)*6
        if frames is not None and np.asarray(frames).shape==(52,4,4):points=np.asarray(frames)[:,:3,3]
        else:points=joints
        discs=[]
        for offset,locked in enumerate(active[:6]):
            if not locked:continue
            joint=(4,5,18,19,1,2)[offset]
            center=np.asarray(points[joint],float).copy()
            if np.all(np.isfinite(center)):discs.append((4+offset,center+self._contact_circle*(.10/.16)))
        return discs

    def draw_joint_locks(self,painter,index,joints,frames=None,activity=None):
        self.draw_contact_discs(painter,self.joint_lock_discs(index,joints,frames,activity),CONTACT_COLORS)

    def edit_parents(self):
        """Hierarchy of the skeleton being edited: export rig, else body joints."""
        if self.target_frames is not None and self.target_asset is not None and 'parents' in self.target_asset:
            return tuple(int(p) for p in self.target_asset['parents'])
        if self.joints is not None:
            from .mixamo_rig import BODY_PARENTS
            return tuple(int(p) for p in BODY_PARENTS[:min(len(BODY_PARENTS),self.joints.shape[1])])
        return None

    def edit_index(self):
        if self.target_frames is not None:return min(self.index,len(self.target_frames)-1)
        if self.joints is not None:return min(self.index,len(self.joints)-1)
        return None

    def edit_base(self,index):
        """Base bone matrices of the edited skeleton, prepared or not.

        Without a prepared export rig the loaded motion joints are used as a
        pure-translation skeleton, so a pose study needs no Prepare Preview.
        """
        if self.target_frames is not None and self.target_asset is not None and 'parents' in self.target_asset:
            key=('rig',id(self.target_frames),index)
            if self._base_key!=key:
                self._base_value=np.asarray(self.target_frames[index],float);self._base_key=key
            return self._base_value
        if self.joints is None:return None
        key=('joints',id(self.joints),index)
        if self._base_key==key:return self._base_value
        count=min(22,self.joints.shape[1])
        frames=np.zeros((count,4,4))
        frames[:,:3,:3]=np.eye(3)   # a bone frame without this inverts to zero
        frames[:,3,3]=1.
        frames[:,:3,3]=np.asarray(self.joints[index,:count],float)
        self._base_value=frames;self._base_key=key
        return frames

    def pose_edit_ready(self):
        """The loaded edit record fits the skeleton currently displayed."""
        index=self.edit_index()
        base=self.edit_base(index) if index is not None else None
        return base is not None and self.pose_edit is not None and len(self.pose_edit.parents)==len(base)

    def edited_frame(self,index):
        """Displayed bone matrices with the manual pose edit applied."""
        base=self.edit_base(index)
        if base is None:return None
        edit=self.pose_edit
        if edit is not None and len(edit.parents)==len(base) and edit.touched(index):
            key=('edited',id(edit),edit.revision,index)
            if self._edited_key!=key:
                self._edited_value=edit.matrix(base,index);self._edited_key=key
            return self._edited_value
        return base

    def pose_deltas(self,index):
        """World-space rigid change of each body bone on this frame."""
        base=self.edit_base(index)
        frames=self.edited_frame(index)
        if base is None or frames is None or len(base)!=len(frames):
            return None
        base=np.asarray(base,float)
        frames=np.asarray(frames,float)
        inverse=np.empty_like(base)
        rotation=base[:,:3,:3].transpose(0,2,1)
        inverse[:,:3,:3]=rotation
        inverse[:,:3,3]=-np.einsum('bij,bj->bi',rotation,base[:,:3,3])
        inverse[:,3,:]=(0.,0.,0.,1.)
        return frames@inverse

    def edited_mesh_frame(self,index):
        """SMPL-X skinning frame with the manual pose edit applied to the mesh.

        The surface is skinned from 55 joint transforms, so it follows the
        edited skeleton by pre-multiplying those transforms with the same rigid
        delta that moved each export bone. Vertices weighted to the hands and
        face follow the wrist and head bone they hang from.
        """
        frames=self.mesh_frames
        edit=self.pose_edit
        if frames is None or not 0<=index<len(frames):
            return None
        if edit is None or not edit.touched(index):
            return frames[index]
        key=('mesh',id(edit),edit.revision,id(frames),index)
        if key==self._mesh_frame_key:
            return self._mesh_frame_value
        deltas=self.pose_deltas(index)
        value=frames[index] if deltas is None else self.mesh_with_deltas(frames[index],deltas)
        self._mesh_frame_key=key;self._mesh_frame_value=value
        return value

    def mesh_with_deltas(self,frame,deltas):
        """Skinning frame moved by one rigid world-space delta per body bone.

        Every visible body uses this, including the other angles' ghost meshes,
        so an active pose edit moves them all the same way. A distal mesh joint
        follows the nearest moved bone it hangs from.
        """
        value=np.array(frame,dtype=np.float64)
        translation=value[1386:1389].copy()
        joint=value[:880].reshape(55,4,4)
        joint[:,:3,3]+=translation
        identity=np.eye(4)
        moved=set(np.flatnonzero(~np.isclose(deltas,identity,atol=1e-9).all(axis=(1,2))).tolist())
        for bone in sorted(bone for bone in moved if bone<22):
            joint[bone]=deltas[bone]@joint[bone]
        # The head for the face, its own phalanx for a finger, the wrist for a
        # palm. Untouched chains cost one lookup each.
        if len(deltas)>21:
            parents=self.edit_parents()
            owners={}
            def follow(start):
                if start in owners:return owners[start]
                owner=-1;walk=start;steps=0
                while walk>=0 and steps<64:
                    if walk in moved:owner=walk;break
                    if parents is None or walk>=len(parents):break
                    walk=int(parents[walk]);steps+=1
                owners[start]=owner
                return owner
            fingers=FINGER_JOINT_TO_RIG if len(deltas)==52 else {}
            distal=[(distal,15) for distal in (22,23,24)]
            for joint_index in range(25,55):
                distal.append((joint_index,fingers.get(joint_index,20 if joint_index<40 else 21)))
            for joint_index,start in distal:
                owner=follow(start)
                if owner>=0:
                    joint[joint_index]=deltas[owner]@joint[joint_index]
        value=value.astype(np.float32)
        value[1386:1389]=0.
        return value

    def edited_joint_skeleton(self,index):
        """Joint positions and parents for the 2D overlay when no rig is prepared."""
        parents=self.edit_parents()
        frames=self.edited_frame(index)
        if parents is None or frames is None:return None,None
        return np.asarray(frames[:,:3,3],float),np.asarray(parents,int)

    def pose_tips(self,frames):
        """World tips of bones that have no child joint, from the bone overlay."""
        bones=(self.target_asset or {}).get('bones') or {}
        octahedra=bones.get('octahedra')
        if octahedra is None or frames is None:return []
        if getattr(self,'_tip_asset',None) is not bones:
            self._tip_asset=bones
            self._tip_bones=tuple(int(bone) for bone,child,_ in bones.get('segments',()) if int(child)<0)
        tips=[]
        for bone in self._tip_bones:
            if bone>=len(frames) or bone>=len(octahedra):continue
            local=np.asarray(octahedra[bone][1],float)
            transform=np.asarray(frames[bone],float)
            tips.append((bone,transform[:3,:3]@local+transform[:3,3]))
        return tips

    def pose_aims(self,bone):
        """Fingers bend themselves; body joints keep moving their parent."""
        frames=self.target_frames
        return bone>=22 and frames is not None and len(frames[0])==52

    def bone_tip(self,index,bone):
        """World position of a bone's drawn tail on the displayed frame."""
        bones=(self.target_asset or {}).get('bones') or {}
        octahedra=bones.get('octahedra')
        frames=self.edited_frame(index)
        if octahedra is None or frames is None or bone>=len(frames) or bone>=len(octahedra):
            return None
        local=np.asarray(octahedra[bone][1],float)
        transform=np.asarray(frames[bone],float)
        return transform[:3,:3]@local+transform[:3,3]

    def pose_handles(self):
        """Projected joint handles plus terminal bone tips on the edited frame."""
        if not self.edit_pose or self.people_mode or not self.pose_edit_ready():return []
        index=self.edit_index()
        if index is None:return []
        edit=self.pose_edit
        key=('handles',id(edit),edit.revision if edit is not None else 0,index,id(self.target_asset),
             tuple(id(take) for take in self.fused_takes),
             tuple((slot,int(joint),tuple(float(x) for x in np.round(np.asarray(delta,float),4)))
                   for (slot,joint),delta in sorted(self._fused_preview.items())))
        if self._handles_key==key:return self._handles_value
        frames=self.edited_frame(index)
        if frames is None:return []
        count=len(frames) if self.target_frames is not None else min(22,len(frames))
        value=[(('joint',bone),np.asarray(frames[bone][:3,3],float)) for bone in range(count)]
        value.extend((('tip',bone),point) for bone,point in self.pose_tips(frames))
        value.extend(self.fused_handles())
        self._handles_value=value;self._handles_key=key
        return value

    def pose_hit(self,position):
        """Nearest handle under the pointer: one camera, one projection."""
        handles=self.pose_handles()
        if not handles:return None
        eye,basis=self._paint_camera if self._paint_camera is not None else self.camera()
        points=np.stack([point for _,point in handles])
        view=(points-eye)@basis.T
        depth=view[:,2]
        focal=self.height()*.5/math.tan(math.radians(20))
        safe=np.maximum(depth,.03)
        x=self.width()/2+view[:,0]*focal/safe
        y=self.height()/2-view[:,1]*focal/safe
        distance=np.where(depth>.08,np.hypot(x-position.x(),y-position.y()),np.inf)
        # Handles of both skeletons can overlap on screen. The focused one
        # keeps the grab in a near tie, so focus can be moved deliberately.
        focus=self.edit_focus
        if focus is not None:
            for row,(key,_) in enumerate(handles):
                fused=key[0]=='fused'
                if (focus==('take',) and not fused) or (focus!=('take',) and fused and key[1]==focus[1]):
                    distance[row]=max(0.,distance[row]-2.)
        row=int(np.argmin(distance))
        if not np.isfinite(distance[row]) or distance[row]>11:return None
        return (float(distance[row]),handles[row][0],float(depth[row]))

    def unproject(self,position,depth):
        eye,basis=self.camera()
        focal=self.height()*.5/math.tan(math.radians(20))
        return eye+basis.T@np.array([(position.x()-self.width()/2)*depth/focal,
                                    (self.height()/2-position.y())*depth/focal,depth])

    def fused_handles(self):
        """Joints of every fused/calculated skeleton, as edit handles."""
        value=[]
        self._fused_handle_takes={}
        if not self.edit_pose or self.people_mode:
            return value
        if not (self.show_bones and self.show_fused_skeleton):
            return value
        for take in self.fused_takes:
            if take.get('visible') is False:
                continue
            try:
                values=self.fused_values(take)
            except Exception:
                continue
            if not values:
                continue
            points=np.asarray(values.get('joints'),float)
            slot=take.get('person') or take.get('label') or 'fused'
            for joint,point in enumerate(points[:22]):
                if not np.all(np.isfinite(point)):
                    continue
                key=('fused',slot,int(joint))
                self._fused_handle_takes[key]=take
                value.append((key,point))
        return value

    def drag_fused(self,key,target):
        """Turn a drag on a fused joint into an IK target for its chain.

        The fused body is a point cloud, not a take, so dropping the joint at
        the pointer tears its limb away from a fixed elbow. Instead the drag
        stores an offset from the unposed consensus joint, and the joint's
        ancestors rotate about their own joints to reach it (``fused_ik``),
        keeping every bone length: a wrist bends the elbow and leans the
        shoulder, a foot bends the knee and swings the hip, and the root never
        moves, so the other arm and leg stay where they were.
        """
        take=self._fused_handle_takes.get(key)
        if take is None:
            return False
        joint=int(key[2])
        base=self.fused_base(take)
        if base is None:
            return False
        parents=take.get('parents')
        parents=np.zeros(0,int) if parents is None else np.asarray(parents,int)
        if not 0<joint<len(parents) or int(parents[joint])<0:
            return False
        joints=np.asarray(base.get('joints'),float)
        if joint>=len(joints):
            return False
        delta=np.asarray(target,float)-joints[joint]
        if not np.isfinite(delta).all():
            return False
        self._fused_preview[(key[1],joint)]=delta
        self._fused_preview_frame=int(self.index)
        self.update()
        return True

    def emit_fused_edits(self):
        """Commit the joint targets a fused drag previewed on this frame."""
        if not self._fused_preview:
            return False
        joints={}
        for (slot,joint),delta in self._fused_preview.items():
            joints.setdefault(str(slot),{})[int(joint)]=[float(x) for x in np.asarray(delta,float).reshape(3)]
        self._fused_preview.clear()
        self._fused_preview_frame=None
        self.fused_edited.emit(dict(frame=int(self.index),joints=joints))
        return True

    def edit_pose_at(self,position):
        """Roll a bone, rotate a joint's parent, aim a tip, or slide the root."""
        if self._edit_drag is None or not self.pose_edit_ready():return False
        index=self.edit_index()
        base=self.edit_base(index)
        if base is None:return False
        key,depth,press,anchor,roll=self._edit_drag
        bone=key[-1]
        target=self.unproject(position,depth)
        if key[0]=='fused':
            if not self.drag_fused(key,target):return False
            self.update()
            return True
        elif roll is not None:
            angle=(position.x()-roll)*.01
            if abs(angle)<1e-4:return False
            tip=self.bone_tip(index,bone)
            if tip is None or not self.pose_edit.twist(base,index,bone,angle,tip):return False
            self._edit_drag=(key,depth,press,anchor,position.x())
        elif anchor is not None:
            tip=self.bone_tip(index,bone)
            if tip is None or not self.pose_edit.aim(base,index,bone,anchor+target-press,tip):
                return False
        elif bone==0:
            current=self.edited_frame(index)
            if current is None:return False
            if not self.pose_edit.translate_root(base,index,target-current[0][:3,3]):return False
        elif not self.pose_edit.drag(base,index,bone,target):
            return False
        self.pose_edited.emit()
        self.update()
        return True

    def draw_pose_handles(self,painter):
        if not self.edit_pose:return
        index=self.edit_index() if self.pose_edit is not None else None
        if index is None or self.people_mode:
            painter.setPen(QColor('#e0b06c'))
            painter.drawText(QRectF(15,110,self.width()-30,40),Qt.AlignLeft|Qt.TextWordWrap,
                'Load a motion or correction result before editing the pose.')
            return
        # One projection and one stroke per group: the drag paints this on every
        # mouse-move, so per-handle QPainter calls were the cost, not the geometry.
        if self.target_frames is None:
            # No prepared export rig: draw the edited skeleton from the loaded
            # joints so the drag is visible without a preview mesh.
            points,parents=self.edited_joint_skeleton(index)
            if points is not None and parents is not None:
                xy,depth,_=self.project(points[:len(parents)])
                segments=[QLineF(*xy[parent],*xy[bone]) for bone,parent in enumerate(parents)
                          if parent>=0 and min(depth[bone],depth[parent])>.08]
                if segments:
                    # Same colour as the body, like the export bone overlay.
                    painter.setPen(QPen(QColor(self.body_color),1.2))
                    painter.drawLines(segments)
        handles=self.pose_handles()
        if not handles:return
        xy,depth,_=self.project(np.stack([point for _,point in handles]))
        current=self._edit_drag[0] if self._edit_drag else self._edit_hover
        plain=QPainterPath();chosen=QPainterPath();ring=QPainterPath();tips=QPainterPath()
        for row,(key,point) in enumerate(handles):
            if depth[row]<=.08:continue
            kind=key[0];bone=key[-1]
            if key!=current:
                # Fingers and tips get a smaller mark so a hand stays readable;
                # the hit test is unchanged, so they are as easy to grab.
                if kind=='tip':tips.addEllipse(QPointF(*xy[row]),3.2,3.2)
                else:
                    radius=3.2 if kind=='fused' else 4.0 if bone<22 else 2.6
                    plain.addEllipse(QPointF(*xy[row]),radius,radius)
                continue
            chosen.addEllipse(QPointF(*xy[row]),6,6)
            if kind=='joint' and bone==0:ring.addEllipse(QPointF(*xy[row]),10,10)
        if not plain.isEmpty():
            painter.setPen(QPen(QColor('#d8d8d8'),1.3))
            painter.setBrush(QColor(28,28,28,170));painter.drawPath(plain)
        if not tips.isEmpty():
            painter.setPen(QPen(QColor('#9ec3e0'),1.2))
            painter.setBrush(QColor(28,28,28,170));painter.drawPath(tips)
        if not chosen.isEmpty():
            color=QColor('#ffd166' if self._edit_drag else '#f4e6bb')
            painter.setPen(QPen(color,1.3));painter.setBrush(color);painter.drawPath(chosen)
        if not ring.isEmpty():
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor('#ffd166' if self._edit_drag else '#f4e6bb'),1.3))
            painter.drawPath(ring)

    def draw_contact_discs(self,painter,discs,colors):
        for side,points in discs:
            # Clip against the camera near plane before perspective division.
            eye,basis = self._paint_camera if self._paint_camera is not None else self.camera()
            view = (points-eye) @ basis.T
            inside = view[:,2] >= .08
            if not inside.any():continue
            if not inside.all():
                clipped=[]
                for a,b,visible_a,visible_b in zip(view,np.roll(view,-1,axis=0),inside,np.roll(inside,-1)):
                    if visible_a:clipped.append(a)
                    if visible_a != visible_b:
                        clipped.append(a+(b-a)*((.08-a[2])/(b[2]-a[2])))
                view=np.asarray(clipped)
            focal=self.height()*.5/math.tan(math.radians(20))
            xy=view[:,:2]*focal/view[:,2:]
            xy[:,0]+=self.width()/2
            xy[:,1]=self.height()/2-xy[:,1]
            color=QColor(colors[side]);color.setAlpha(125)
            painter.setBrush(color)
            painter.setPen(QPen(QColor(colors[side]),1.5))
            painter.drawPolygon(QPolygonF([QPointF(*point) for point in xy]))

    def draw_mesh(self,painter,index):
        if self.native_vertices is not None or self.native_required:
            if self.raw_asset is None or self.native_vertices is None:
                painter.setPen(QColor('#e0b06c'));painter.drawText(self.rect().adjusted(25,100,-25,-60),Qt.AlignCenter|Qt.TextWordWrap,
                    'Target preview unavailable. Use Prepare Preview to build it without AI inference.');return
            if OPENGL_VIEW:
                painter.beginNativePainting()
                try:
                    asset=self.raw_asset['raw_asset']
                    frame=self.native_vertices[index]
                    self.draw_target('single',asset,frame,(asset['key'],index),
                        (self.body_color.redF(),self.body_color.greenF(),self.body_color.blueF()))
                    self.mesh_presented_index=index;self.mesh_error=None
                    self._mesh_depth_cleared=True
                except Exception as error:self.mesh_error='Cannot render target: '+str(error)
                finally:painter.endNativePainting()
                if self.mesh_error:
                    painter.setPen(QColor('#e0b06c'));painter.drawText(18,90,self.mesh_error)
            return
        if self.mesh_frames is None or self.mesh_asset is None:
            message = "Mesh data unavailable. Click Prepare Mesh."
        elif not OPENGL_VIEW:
            message = "SMPL-X Mesh requires a native OpenGL viewport."
        elif self.mesh_error:
            message = self.mesh_error
        else:
            painter.beginNativePainting()
            try:
                from .mesh_gl import MeshRenderer
                from .bound_mesh_gl import BoundMeshRenderer
                renderer_type=BoundMeshRenderer if self.mesh_binding is not None else MeshRenderer
                self.ensure_mesh_renderer(renderer_type)
                self.mesh_renderer.load(self.mesh_asset)
                if self.mesh_binding is not None:self.mesh_renderer.bind_skin(self.mesh_binding)
                self.mesh_renderer.deform(self.edited_mesh_frame(index),
                    (str(self.path),id(self.mesh_frames),index,self.edit_token(index)))
                self.mesh_renderer.draw(*self._paint_camera,self.width(),self.height(),
                    (self.body_color.redF(),self.body_color.greenF(),self.body_color.blueF()))
                self.mesh_presented_index = index
                self._mesh_depth_cleared = True
            except Exception as error:
                self.mesh_error = "Cannot render SMPL-X Mesh: " + str(error)
            finally:
                painter.endNativePainting()
            if not self.mesh_error:
                return
            message = self.mesh_error
        painter.setPen(QColor("#e0b06c"))
        painter.drawText(self.rect().adjusted(25,100,-25,-60),Qt.AlignCenter|Qt.TextWordWrap,message)

    def ensure_mesh_renderer(self,renderer_type):
        if self.mesh_renderer is not None and type(self.mesh_renderer)!=renderer_type:
            for renderer in self.scene_renderers.values():renderer.close()
            self.scene_renderers={};self.mesh_renderer.close();self.mesh_renderer=None
        if self.mesh_renderer is None:self.mesh_renderer=renderer_type()

    def draw_people_scene(self,painter,actors,lines3d):
        self.scene_presented={};self.mesh_presented_index=None
        for take,frame in actors:
            points=take.arrays.get('raw_joints') if getattr(take,'native_required',False) else take.arrays.get('joints')
            joints=self.scene_joint_points(take,frame)
            if self.show_trajectory:
                path_points=points if points is not None else take.arrays['joints']
                trail=path_points[max(0,frame-90):frame+1,0]@take.transform[:3,:3].T+take.transform[:3,3]
                trail[:,1]=self.floor+.006
                lines3d(np.stack([trail[:-1],trail[1:]],axis=1),self.scene_colors.get(take.ident,'#b5b5b5'),1.3)
            from .foot_contacts import contact_levels
            levels=contact_levels(getattr(take,'contact_track',None),frame)
            floor=self.people_scene.contact_floor if levels is None else levels
            selected=take.ident==self.scene_selected and self.path is not None and take.project==self.path.parent
            activity=None if selected else take.active_contacts(frame)
            if selected:
                self.draw_foot_locks(painter,frame,joints,floor=floor)
            else:self.draw_foot_locks(painter,frame,joints,activity,floor)
            rig=take.arrays.get('rig')
            self.draw_joint_locks(painter,frame,joints,rig[frame] if rig is not None else None,
                activity[4:] if activity is not None else None)
        # Both contact types use the same background pass; all actor meshes
        # and export bones subsequently occlude them.
        self.draw_people_hand_locks(painter,actors)
        if OPENGL_VIEW and actors:
            painter.beginNativePainting()
            try:
                if any('native' in take.arrays or take.native_required for take,_ in actors):
                    used=set();drawn=0
                    for take,frame in actors:
                        if take.raw_asset is None or 'native' not in take.arrays:
                            self.mesh_error='Target preview unavailable. Use Prepare Preview.';continue
                        slot=(take.ident,str(take.project));used.add(slot)
                        asset=take.raw_asset['raw_asset']
                        color=QColor(self.scene_colors.get(take.ident,'#b5b5b5'))
                        self.draw_target(slot,asset,take.arrays['native'][frame],(asset['key'],frame),
                            (color.redF(),color.greenF(),color.blueF()),take.transform,clear_depth=drawn==0)
                        drawn+=1;self.scene_presented[take.ident]=(str(take.project),frame)
                        if take.ident==self.scene_selected:self.mesh_presented_index=frame
                    for slot in list(self.target_renderers):
                        if slot not in used:
                            owner=self.target_renderers[slot]
                            if not any(self.target_renderers[key].shared is owner for key in used if key in self.target_renderers):
                                self.target_renderers.pop(slot).close()
                    if drawn==len(actors):self.mesh_error=None
                    return
                from .mesh_gl import MeshRenderer
                renderer_type=MeshRenderer
                self.ensure_mesh_renderer(renderer_type)
                if self.mesh_renderer.asset_key not in (None,actors[0][0].asset['key']):
                    for renderer in self.scene_renderers.values():renderer.close()
                    self.scene_renderers={}
                self.mesh_renderer.load(actors[0][0].asset)
                used=set()
                for slot,(take,frame) in enumerate(actors):
                    if slot==0:renderer=self.mesh_renderer
                    else:
                        used.add(take.ident)
                        if take.ident not in self.scene_renderers:self.scene_renderers[take.ident]=renderer_type(self.mesh_renderer)
                        renderer=self.scene_renderers[take.ident]
                        renderer.load(take.asset)
                    mesh=take.arrays['mesh']
                    renderer.deform(mesh[frame],(str(take.project),id(mesh),frame))
                    color=QColor(self.scene_colors.get(take.ident,'#b5b5b5'))
                    renderer.draw(*self._paint_camera,self.width(),self.height(),
                        (color.redF(),color.greenF(),color.blueF()),transform=take.transform,clear_depth=slot==0)
                    self.scene_presented[take.ident]=(str(take.project),frame)
                    if take.ident==self.scene_selected:self.mesh_presented_index=frame
                for ident in list(self.scene_renderers):
                    if ident not in used:self.scene_renderers.pop(ident).close()
                self.mesh_error=None
            except Exception as error:self.mesh_error='Cannot render people scene: '+str(error)
            finally:painter.endNativePainting()
        elif not actors:
            self._empty_people_notice='No checked person has motion at this time.\nCheck a person or reconstruct the selected result.'
        painter.setPen(QColor('#bebebe'))
        painter.drawText(18,53,f'{len(actors)} people visible | Shared camera / world')
        warnings=self.people_scene.warnings
        if self.mesh_error or warnings:
            painter.setPen(QColor('#e0b06c'))
            text=self.mesh_error or '; '.join(warnings[:2])
            painter.drawText(self.rect().adjusted(18,80,-95,-80),Qt.AlignTop|Qt.TextWordWrap,text)

    def release_live_renderer(self):
        self._pear_notice.hide()
        if self._pear_renderer is not None and OPENGL_VIEW and self.isValid():
            self.makeCurrent();self._pear_renderer.close();self.doneCurrent()
        self._pear_renderer=None

    def projected_segments(self, lines):
        """World line segments as screen lines, clipped at the near plane."""
        if not len(lines):return []
        eye, basis = self._paint_camera
        view = (np.asarray(lines, dtype=float) - eye) @ basis.T
        view = view[view[:, :, 2].max(axis=1) > 0.08]
        if not len(view):return []
        for endpoint in (0, 1):
            mask = view[:, endpoint, 2] < 0.08
            behind, front = view[mask, endpoint], view[mask, 1 - endpoint]
            if len(behind):
                factor = (0.08 - behind[:, 2]) / (front[:, 2] - behind[:, 2])
                view[mask, endpoint] = behind + (front - behind) * factor[:, None]
        focal = self.height() * 0.5 / math.tan(math.radians(20))
        xy = view[:, :, :2] * focal / np.maximum(view[:, :, 2:], 0.08)
        xy[:, :, 0] += self.width() / 2
        xy[:, :, 1] = self.height() / 2 - xy[:, :, 1]
        # A fixed floor at 10 m has most of its lines off screen at any zoom; a
        # segment outside the widget costs the same to stroke as one inside it.
        margin = 2.
        keep = ((xy[:, :, 0].max(axis=1) >= -margin) & (xy[:, :, 0].min(axis=1) <= self.width() + margin) &
                (xy[:, :, 1].max(axis=1) >= -margin) & (xy[:, :, 1].min(axis=1) <= self.height() + margin))
        return [QLineF(*segment.reshape(-1)) for segment in xy[keep]]

    def view_cache_key(self):
        """One camera on one canvas: the key every fixed-geometry cache uses."""
        eye, basis = self._paint_camera
        return (eye.tobytes(), basis.tobytes(), self.width(), self.height())

    def grid_segments(self):
        """The floor grid, projected once per camera instead of once per paint."""
        key = self.view_cache_key() + (float(self.grid_floor),)
        if self._grid_cache is not None and self._grid_cache[0] == key:return self._grid_cache[1]
        offset = np.array([0, self.grid_floor, 0])
        value = (self.projected_segments(self.grid_minor + offset),
                 self.projected_segments(self.grid_major + offset))
        self._grid_cache = (key, value)
        return value

    def trail_segments(self, trail, index):
        """The root trail of one frame, projected once per camera and frame."""
        key = self.view_cache_key() + (id(self.joints), int(index))
        if self._trail_cache is not None and self._trail_cache[0] == key:return self._trail_cache[1]
        value = self.projected_segments(np.stack([trail[:-1], trail[1:]], axis=1))
        self._trail_cache = (key, value)
        return value

    def paint_scene(self, event):
        painter = QPainter(self)
        self._empty_people_notice=None
        self._mesh_depth_cleared=False
        self._paint_camera = self.camera()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#383838"))
        def line3d(a, b, color, width=1):
            lines3d([[a, b]], color, width)

        def lines3d(lines, color, width=1):
            segments = self.projected_segments(lines)
            if not segments:
                return
            painter.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap))
            painter.drawLines(segments)

        floor = self.floor
        # Thin grid lines use Qt's fast line rasterizer. Antialiased strokes
        # become expensive when the whole fixed floor is visible at a distance.
        # Keep every world-space grid line; only the stroke rasterization changes.
        painter.setRenderHint(QPainter.Antialiasing, False)
        edge = self.GRID_HALF_EXTENT
        if self.show_grid:
            minor, major = self.grid_segments()
            if minor:
                painter.setPen(QPen(QColor("#454545"), .65, Qt.SolidLine, Qt.RoundCap))
                painter.drawLines(minor)
            if major:
                painter.setPen(QPen(QColor("#515151"), 1.0, Qt.SolidLine, Qt.RoundCap))
                painter.drawLines(major)
            line3d([-edge, self.grid_floor + .001, 0], [edge, self.grid_floor + .001, 0], "#99515b", 1.1)
            line3d([0, self.grid_floor + .001, -edge], [0, self.grid_floor + .001, edge], "#4c759c", 1.1)
        painter.setRenderHint(QPainter.Antialiasing, True)
        if self.live_active:
            painter.setPen(QColor("#dddddd"));painter.drawText(self.rect(),Qt.AlignCenter|Qt.TextWordWrap,self.live_message);painter.end();return
        correction_plane_visible=self.draw_correction_floor(painter,lines3d)
        self.name_labels_presented=[]
        bone_actors=[]

        if self.people_mode:
            if self.people_scene is not None:
                actors=self.scene_actors()
                self.draw_people_scene(painter,actors,lines3d)
                bone_actors=actors
            else:
                painter.setPen(QColor('#bcbcbc'))
                painter.drawText(self.rect().adjusted(25,60,-25,-60),Qt.AlignCenter|Qt.TextWordWrap,self.scene_message)
            if self.mesh_error:
                painter.setPen(QColor('#e0b06c'));painter.drawText(self.rect().adjusted(18,80,-100,-80),Qt.AlignTop|Qt.TextWordWrap,self.mesh_error)
        elif not self.single_actor_visible:
            self._empty_people_notice=f'{self.actor_name} is hidden. Check it in the People list to show.'
        elif self.joints is None and not (self.character_workspace and self.character_workspace.characters):
            painter.setPen(QColor("#bcbcbc"))
            painter.drawText(self.rect().adjusted(25, 30, -25, -30), Qt.AlignCenter | Qt.TextWordWrap,
                             "No motion loaded\n\nReconstruct a motion or open a project\nto compare the initial and refined animation.")
        elif self.joints is not None:
            index = min(self.index, len(self.joints) - 1)
            joints = self.joints[index, :22]
            # Root trajectory preserves world translation when following the actor.
            trail = self.joints[max(0, index - 90):index + 1, 0].copy() if self.show_trajectory else []
            if len(trail):
                trail[:, 1] = floor + .006
            xy, depth, focal = self.project(joints)
            if len(trail) > 1:
                segments = self.trail_segments(trail, index)
                if segments:
                    painter.setPen(QPen(QColor("#92a4b8"), 1.4, Qt.SolidLine, Qt.RoundCap))
                    painter.drawLines(segments)
            # A projected soft footprint makes the ground relationship readable.
            for foot in (joints[7], joints[8]):
                center2d, z, _ = self.project([foot[0], floor + 0.005, foot[2]])
                if z > 0.08:
                    size = focal * 0.13 / z
                    shadow = QRadialGradient(QPointF(*center2d), size)
                    shadow.setColorAt(0, QColor(0, 0, 0, 95))
                    shadow.setColorAt(1, QColor(0, 0, 0, 0))
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(shadow)
                    painter.drawEllipse(QRectF(center2d[0] - size, center2d[1] - size * 0.3, size * 2, size * 0.6))
            # Contact discs are behind the actual mesh, so feet occlude them.
            rig=self.displayed_frames(index)
            self.draw_foot_locks(painter,index,joints)
            if self.show_foot_locks:
                self.draw_joint_locks(painter,index,joints,rig)
                if rig is not None:self.draw_hand_locks(painter,index,rig)
            # Floor arrow indicates the actor's forward direction, independent of camera.
            forward = self.rotations[index,0,:,2].copy() if self.rotations is not None else np.cross(joints[16]-joints[17],joints[12]-joints[0])
            forward[1] = 0
            forward /= max(np.linalg.norm(forward), 1e-7)
            root = np.array([joints[0, 0], floor + .012, joints[0, 2]])
            tip = root + forward * .40
            side = np.cross(forward, [0, 1, 0])
            line3d(root, tip - forward * .06, "#66baff", 2.5)
            arrow, arrow_depth, _ = self.project([tip, tip - forward * .11 + side * .055,
                                                 tip - forward * .11 - side * .055])
            if np.all(arrow_depth > .08):
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor("#66baff"))
                painter.drawPolygon(QPolygonF([QPointF(*point) for point in arrow]))
            if self.show_selected_mesh:
                self.draw_mesh(painter,index)
            bone_actors=None
            painter.setPen(QColor("#bebebe"))
            painter.drawText(QRectF(18, 39, self.width() - 36, 20), Qt.AlignLeft, f"Frame {index + 1} / {len(self.joints)}")
            painter.drawText(QRectF(18, 60, self.width() - 36, 20), Qt.AlignLeft,
                             f"X {joints[0, 0]:+.2f}   Z {joints[0, 2]:+.2f} m")
            if self.angle_world_note:
                painter.setPen(QColor('#9fc7e8'))
                painter.drawText(QRectF(18, 80, self.width() - 36, 20), Qt.AlignLeft,
                                 painter.fontMetrics().elidedText(self.angle_world_note,
                                     Qt.ElideRight, max(0, self.width() - 36)))
        if self.show_cameras:
            from .camera_tracks import at,geometry
            for camera,trail in self.camera_records:
                matrix=at(camera,self.scene_time,self.camera_translation_scale)
                if matrix is None:continue
                edges,origin=geometry(camera,matrix)
                lines3d(edges,'#ffae42',1.4)
                if len(trail)>1:lines3d(np.stack((trail[:-1],trail[1:]),axis=1),'#a48250',1.)
                xy,z,_=self.project(origin)
                if z>.08:
                    painter.setPen(QColor('#ffcc82'));painter.drawText(QPointF(xy[0]+5,xy[1]-5),camera['name'])
            if self.camera_message:
                painter.setPen(QColor('#e8c38d'));painter.drawText(self.rect().adjusted(18,125,-18,-18),Qt.AlignTop|Qt.TextWordWrap,self.camera_message)
        characters_drawn=self.draw_characters(painter)
        # Paint the angle skeletons after the mesh body: a GL body drawn over
        # them hid every take but the active one, so both were never visible.
        self.draw_overlay_takes(painter)
        self.draw_fused_take(painter)
        if self.fused_error:
            painter.setPen(QColor('#e0b06c'))
            painter.drawText(18, 118, self.fused_error[:160])
        if self.angle_mesh_error:
            painter.setPen(QColor('#e0b06c'))
            painter.drawText(18, 100, self.angle_mesh_error[:160])
        # Final independent depth layer: exported bones stay above characters,
        # with the same ordering whether Bone Overlay was on or off previously.
        self.draw_bones(painter,bone_actors)
        if self._empty_people_notice and not characters_drawn:
            painter.setPen(QColor('#bcbcbc'))
            painter.drawText(self.rect().adjusted(25,60,-25,-60),Qt.AlignCenter|Qt.TextWordWrap,
                self._empty_people_notice)
        painter.setPen(QColor("#dedede"))
        painter.drawText(18, 23, "User Perspective" if self.view_name == "Perspective" else self.view_name + " Perspective")
        if correction_plane_visible:
            from .floor_overlay import COLOR,label
            title,status=label(self.correction_floor,self.grid_floor,self.correction_floor_auto,
                               self.correction_floor_pending,self.correction_floor_enabled)
            painter.save()
            font=painter.font();font.setPixelSize(12);painter.setFont(font)
            painter.setPen(QColor(COLOR))
            for y,text in ((self.height()-84,title),(self.height()-65,status)):
                painter.drawText(15,y,painter.fontMetrics().elidedText(text,Qt.ElideRight,max(0,self.width()-30)))
            painter.restore()
        painter.save()
        hint_font = painter.font()
        hint_font.setPixelSize(11)
        painter.setFont(hint_font)
        painter.setPen(QColor("#999999"))
        hint = ("LMB: Drag joint  |  Ctrl+drag: Roll bone  |  Ctrl+Z: Undo  |  MMB / RMB: Pan  |  Wheel: Zoom" if self.edit_pose else
                "LMB: Orbit  |  MMB / RMB: Pan  |  Wheel: Zoom  |  Double-click: Frame")
        hint_width = max(0, self.width() - 30)
        hint = painter.fontMetrics().elidedText(hint, Qt.ElideRight, hint_width)
        painter.drawText(QRectF(15, self.height() - 43, hint_width, 17), Qt.AlignLeft | Qt.AlignVCenter, hint)
        painter.restore()
        painter.setPen(QColor("#a8a8a8"))
        painter.drawText(QRectF(15, self.height() - 26, self.width() - 30, 20), Qt.AlignRight,
                         f"Grid Y {self.grid_floor:+.3f} m | 20 m | 0.25 / 1 m | Y up")
        # Six clickable axis endpoints, drawn back to front in camera space.
        _, basis = self.camera()
        origin = QPointF(self.width() - 56, 58)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(40, 40, 40, 160))
        painter.drawEllipse(origin, 45, 45)
        self._gizmo_hits = []
        endpoints = []
        for axis, color, letter, positive, negative in ((0, "#db6375", "X", "Right", "Left"),
            (1, "#91bb51", "Y", "Top", "Bottom"), (2, "#5795de", "Z", "Back", "Front")):
            for sign, name in ((1, positive), (-1, negative)):
                vector = basis[:2, axis] * 31 * sign
                end = origin + QPointF(float(vector[0]), float(-vector[1]))
                endpoints.append((float(basis[2, axis] * sign), end, color, letter, sign, name))
        for _, end, color, letter, sign, name in sorted(endpoints, key=lambda item: -item[0]):
            tint = QColor(color)
            painter.setPen(QPen(tint.darker(150) if sign < 0 else tint, 1.6))
            painter.drawLine(origin, end)
            painter.setBrush(tint.darker(180) if sign < 0 else tint)
            painter.drawEllipse(end, 8, 8)
            if sign > 0:
                painter.setPen(QColor("#171717"))
                painter.drawText(QRectF(end.x() - 8, end.y() - 8, 16, 16), Qt.AlignCenter, letter)
            self._gizmo_hits.append((end, name))
        # Keep names readable even when a badge approaches the viewport HUD.
        self.draw_names(painter,self.scene_actors() if self.people_scene is not None else [] if self.people_mode else None)
        self.draw_pose_handles(painter)
        self._paint_camera = None
        painter.end()


