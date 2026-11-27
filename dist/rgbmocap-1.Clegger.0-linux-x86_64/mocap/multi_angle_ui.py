"""Multiple-angle session: People and Movie Clip panels, one tile per video."""
import json
from pathlib import Path

import numpy as np
from PySide6.QtCore import QEvent, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import (QAbstractSpinBox, QCheckBox, QColorDialog, QComboBox,
    QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidgetItem, QPushButton,
    QSizePolicy, QSlider, QSpinBox, QVBoxLayout, QWidget)

from .people_store import DEFAULT_COLOR
from .people_ui import PeopleList
from .tooltips import tooltip_text
from .viewer import VideoView


# One colour per angle, shared by the video tiles and the 3D comparison.
ANGLE_COLORS = ('#ff9f6e', '#7cecff', '#c3a1ff', '#ffe066', '#8ce99a', '#ff8fab')


class ElidedLabel(QLabel):
    """One-line label that ends in an ellipsis instead of cutting a word."""

    def __init__(self, text=''):
        super().__init__()
        self._full = ''
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def fullText(self):
        return self._full

    def setText(self, text):
        self._full = str(text)
        super().setText(self._fitted())

    def _fitted(self):
        return self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(0, self.width() - 2))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        fitted = self._fitted()
        if fitted != super().text():
            super().setText(fitted)


class AngleHeader(QWidget):
    """A tile's title bar: clicking it selects that video for the batch jobs."""

    clicked = Signal(object)

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(event.modifiers())
            event.accept()
            return
        super().mousePressEvent(event)


class MultiAngleWorkspace:
    def init_angles(self):
        self.angles = []
        self._active_angle = -1
        self._multi_angle = False
        self._angle_selection = set()
        self._angle_anchor = 0
        self._angle_batch = None
        self._angle_switching = False
        self._single_video = self.video_view
        self._single_people = (self.people_panel, self.people_list, self.person_takes, self.people_note)
        self._single_overlay = self.video_overlay
        self._single_tracker = self.people_tracker
        self._single_find = self.find_person_button
        # Fused body: one consensus skeleton/surface over the checked angles.
        # Offsets are per displayed frame, so a weight can change over a take.
        self._fuse_offsets = {}
        # {person: {frame: {joint: [dx, dy, dz]}}}. A listed joint is an IK
        # target measured from the unposed consensus joint; its ancestors
        # rotate to reach it, so a limb bends instead of stretching. See
        # fused_joint_edited and mocap/fused_ik.py.
        self._fuse_joint_targets = {}
        self.fuse_color = '#eff3f7'
        self.fuse_visible = True
        self._style_fuse_color()

    def choose_multiple_angles(self):
        if self.busy or self.contact_saving:
            self.status.setText('Finish or cancel the current job before opening multiple angles.')
            return False
        names, _ = QFileDialog.getOpenFileNames(self, 'Open Multiple Angles', '',
            'Videos (*.mp4 *.mov *.avi *.mkv *.webm)')
        if not names:
            return False
        return self.open_multiple_angles([Path(name) for name in names])

    def open_multiple_angles(self, paths):
        """Start a session with one independently reconstructed take per video."""
        if self.busy or self.contact_saving:
            self.status.setText('Finish or cancel the current job before opening multiple angles.')
            return False
        if getattr(self, '_pear_active', False) or self.model_choice.currentData() in ('mamma', 'prompthmr', 'gemx', 'pear'):
            self.status.setText('Open Multiple Angles is for the single-video motion tools. '
                                'The selected tool has its own multi-camera inputs.')
            return False
        paths = [Path(path) for path in paths if Path(path).is_file()]
        if not paths:
            return False
        return self._open_angle_session(paths)

    def _open_angle_session(self, paths, projects=None, active=0):
        """Build the tiles and the shared session for a list of sources.

        A fresh selection passes no projects; a saved angle folder passes each
        tile's saved project so activation opens the reconstruction it names.
        """
        self.stop_playback()
        self.clear_preview()
        self.reset_people()
        self.workspace_root = None
        self._workspace_video_reference = False
        self._workspace_camera = None
        self.project = None
        self.video_path = None
        self.info = None
        self.video_readable = False
        self.slider.setRange(0, 0)
        self.clip_label.setText('Clip: no video')
        self._close_angle_blocks()
        self.motion_view.set_fused_take(None)
        self._angle_batch = None
        self._fuse_offsets = {}
        self._fuse_joint_targets = {}
        # One Overlays switch for the whole stack, starting where the single
        # video left it.
        self.angle_overlay.blockSignals(True)
        self.angle_overlay.setChecked(self._single_overlay.isChecked())
        self.angle_overlay.blockSignals(False)
        for position, path in enumerate(paths):
            block = self.add_angle_block(path)
            if projects is not None and position < len(projects) and projects[position] is not None:
                block['project'] = Path(projects[position])
                block['camera'] = None
                for key in ('camera_key', 'camera_pending', 'joints_key', 'mesh_key'):
                    block[key] = None
        self._multi_angle = True
        self._angle_selection = set(range(len(self.angles)))
        self._angle_anchor = 0
        self.save_project_action.setText('Save Angle Projects As...')
        self.save_fused_bvh_action.setEnabled(not self.busy and not self.contact_saving)
        self.video_panel.hide()
        self.angles_panel.show()
        # People on the left, Movie Clip on the right, like a single video; the
        # sources stay stacked inside each column.
        self.angles_panel.setSizes([240, 640])
        self.editors_split.setSizes([0, 640, 640])
        self.people_tracker = self.angle_tracker
        self.find_person_button = self.angle_find
        self._active_angle = -1
        self.filename.setText(f'{len(paths)} angles · choose one with Show in 3D')
        self.setWindowTitle(f'RGB MoCap | Multiple Angles ({len(paths)})')
        active = max(0, min(int(active), len(self.angles) - 1))
        self.activate_angle(active)
        self._angle_selection = set(range(len(self.angles)))
        self._angle_anchor = active
        self._sync_angle_selection()
        self.refresh_angle_overlays()
        self.status.setText(f'{len(paths)} angles loaded. Each angle keeps its own project; Analyze 2D, '
                            'Reconstruct 3D, Find person, Apply Correction and Prepare Preview run on the '
                            'videos selected in the People panel with the same options and timeline range '
                            '(all are selected now). Click a video\'s title to work on just that one; '
                            'Shift-click a second title to select a range. The angles play together. Tick '
                            'Person 1 in each angle\'s People panel to show those takes in one shared 3D world.')
        if len(paths) > 1:
            self.status.setText(self.status.text() + ' Show in 3D only chooses the tile being edited; '
                                                     'the People checkboxes choose what the 3D view shows.')
        self.motion_view.angle_world_note = ''
        return True

    @staticmethod
    def angle_project_manifest(root):
        """The saved multiple-angle manifest in a folder, or None.

        New saves write the session as this folder's project.json. Earlier
        saves only wrote angles.json, so both names are accepted; a normal
        single project's project.json is never mistaken for a session.
        """
        root = Path(root)
        try:
            data = json.loads((root / 'project.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = None
        if isinstance(data, dict) and data.get('kind') == 'multi_angle':
            return data if isinstance(data.get('angles'), list) and data['angles'] else None
        if data is not None:
            return None
        try:
            legacy = json.loads((root / 'angles.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
        return legacy if isinstance(legacy, dict) and legacy.get('angles') else None

    def open_angle_project(self, root):
        """Reopen a saved angle folder as one tile per saved angle project."""
        if self.busy or self.contact_saving:
            self.status.setText('Finish or cancel the current job before opening the angle projects.')
            return False
        root = Path(root).resolve()
        data = self.angle_project_manifest(root)
        if data is None:
            self.status.setText('This folder is not a saved multiple-angle project.')
            return False
        from .project_storage import source_video
        paths, projects, missing = [], [], []
        for position, entry in enumerate(data.get('angles') or []):
            try:
                project = (root / str(entry['project'])).resolve()
            except (KeyError, TypeError, OSError):
                continue
            if not project.is_relative_to(root) or not (project / 'project.json').is_file():
                missing.append(str(entry.get('project', position)))
                continue
            # The saved copy carries its own media; the recorded original path
            # is only a fallback for folders whose media was never copied.
            candidates = [Path(entry['video'])] if entry.get('video') else []
            try:
                candidates.append(source_video(project))
            except (OSError, ValueError, KeyError):
                pass
            candidates.append(project / 'input.mp4')
            path = next((candidate for candidate in candidates if candidate.is_file()), None)
            if path is None:
                missing.append(project.name)
                continue
            paths.append(path)
            projects.append(project)
        if not paths:
            self.status.setText('No angle project in this folder could be opened.' +
                                (f' Missing: {", ".join(missing[:3])}' if missing else ''))
            return False
        active = data.get('active', 0)
        active = active if isinstance(active, int) and 0 <= active < len(paths) else 0
        if not self._open_angle_session(paths, projects, active):
            return False
        self.setWindowTitle(f'RGB MoCap | Multiple Angles · {root.name}')
        self.status.setText(f'Opened {len(paths)} saved angles from {root.name}. Each angle keeps its '
                            'own project and reconstruction.' +
                            (f' Skipped {len(missing)} angle(s) whose folder or video is missing.'
                             if missing else ''))
        return True

    def leave_multi_angle(self):
        if not getattr(self, '_multi_angle', False):
            return
        self.remember_angle()
        self._detach_observations(self.video_view)
        self.stop_playback()
        self._multi_angle = False
        self._angle_batch = None
        self.angles_panel.hide()
        self.video_panel.show()
        self.editors_split.setSizes([460, 0, 650])
        self.save_project_action.setText('Save Project As...')
        self.save_fused_bvh_action.setEnabled(False)
        self.people_tracker = self._single_tracker
        self.find_person_button = self._single_find
        self.video_overlay = self._single_overlay
        self.people_panel, self.people_list, self.person_takes, self.people_note = self._single_people
        self.video_view = self._single_video
        self._active_angle = -1
        self._fuse_offsets = {}
        self._fuse_joint_targets = {}
        self._close_angle_blocks()
        self.motion_view.set_overlay_takes([])
        self.motion_view.set_fused_take(None)
        self.setWindowTitle('RGB MoCap | Motion Workspace')

    def _close_angle_blocks(self):
        for block in self.angles:
            for source in (block.get('person_sources') or {}).values():
                frames = source.get('mesh_frames') if isinstance(source, dict) else None
                if frames is not None:
                    try:
                        frames.close()
                    except (AttributeError, RuntimeError):
                        pass
            block['person_sources'] = {}
            loader = block.get('camera_loader')
            if loader is not None:
                try:
                    loader.close()
                except (AttributeError, RuntimeError):
                    pass
            frames = block.get('mesh_frames')
            if frames is not None:
                try:
                    frames.close()
                except (AttributeError, RuntimeError):
                    pass
                block['mesh_frames'] = None
            block['mesh_asset'] = None
            block['mesh_key'] = None
            block['mesh_error'] = None
            video = block.get('video')
            if video is not None:
                video.projected_overlay = None
            try:
                block['video'].shutdown()
            except (AttributeError, RuntimeError):
                pass
            # Detach before the deferred delete so a quick re-open cannot show
            # the previous session's tiles above the new ones.
            for key in ('frame', 'video_frame'):
                tile = block.get(key)
                if tile is not None:
                    tile.hide()
                    tile.setParent(None)
                    tile.deleteLater()
        self.angles = []
        self._angle_selection = set()
        self._angle_anchor = 0
        if hasattr(self, 'motion_view'):
            self.motion_view.set_overlay_takes([])

    def angle_selected_blocks(self):
        """The videos the batch buttons act on, in tile order."""
        selected = getattr(self, '_angle_selection', None)
        if not selected:
            return list(self.angles)
        return [block for block in self.angles if block['index'] in selected]

    def angle_batch_selected(self):
        """True when the People-panel selection drives a run, not one loaded tile."""
        return getattr(self, '_multi_angle', False) and len(self.angle_selected_blocks()) > 1

    def _activate_selected(self, index):
        if index != self._active_angle:
            try:
                self.activate_angle(index)
            except (OSError, ValueError, KeyError, RuntimeError) as error:
                # A saved project can be missing its media; the selection still
                # stands and the status bar names the file that could not open.
                self.status.setText(f'Cannot show {Path(self.angles[index]["path"]).name}: {error}')

    def angle_pick(self, index, modifiers):
        """Select a video title: click one, Shift-click a range, Ctrl-click to add."""
        if not 0 <= index < len(self.angles):
            return
        shift = bool(modifiers & Qt.ShiftModifier)
        control = bool(modifiers & Qt.ControlModifier)
        if shift:
            first, last = sorted((self._angle_anchor, index))
            selection = set(range(first, last + 1))
            if control:
                selection |= self._angle_selection
            self._angle_selection = selection
        elif control:
            if index == self._active_angle:
                return  # The tile being edited always stays in the selection.
            if index in self._angle_selection:
                self._angle_selection.discard(index)
            else:
                self._angle_selection.add(index)
                self._activate_selected(index)
        else:
            self._angle_selection = {index}
            self._angle_anchor = index
            self._activate_selected(index)
        self._sync_angle_selection()
        count = len(self._angle_selection)
        self.status.setText(f'{count} of {len(self.angles)} videos selected for batch processing.' if count > 1 else
                            f'Only {Path(self.angles[index]["path"]).name} is selected; the buttons act on it alone.')

    def _sync_angle_selection(self):
        """Show the batch selection on every People tile title."""
        for block in self.angles:
            index = block['index']
            colour = ANGLE_COLORS[index % len(ANGLE_COLORS)]
            selected = index in getattr(self, '_angle_selection', set())
            header = block.get('header')
            if header is not None:
                if selected:
                    tint = QColor(colour)
                    header.setStyleSheet(
                        'QWidget#editorHeader{background:rgba(%d,%d,%d,70);border-left:3px solid %s}'
                        'QWidget#editorHeader QLabel{color:#f2f2f2}' %
                        (tint.red(), tint.green(), tint.blue(), colour))
                else:
                    header.setStyleSheet('QWidget#editorHeader{background:transparent;'
                                         'border-left:3px solid transparent}')
        count = len(getattr(self, '_angle_selection', ()))
        if hasattr(self, 'angle_find'):
            self.angle_find.setToolTip(tooltip_text(
                f'Find people in the {count} selected videos (Default tracker).' if count > 1 else
                'Find people in the selected video so you can choose who to reconstruct.'))

    def add_angle_block(self, path):
        index = len(self.angles)
        name = path.name

        # People panel tile: this source's people, stacked with the other sources.
        frame = QFrame()
        frame.setObjectName('angleBlock')
        frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        column = QVBoxLayout(frame)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)

        header = AngleHeader()
        header.setObjectName('editorHeader')
        header.setToolTip(tooltip_text('Click to select this video for the batch buttons. Shift-click to '
                                        'select a range, Ctrl-click to add or remove one. A selected tile '
                                        'is tinted in its angle colour.'))
        bar = QHBoxLayout(header)
        bar.setContentsMargins(9, 3, 6, 3)
        title = ElidedLabel(f'{index + 1} · {name}')
        title.setToolTip(tooltip_text(str(path)))
        bar.addWidget(title, 1)
        header.clicked.connect(lambda modifiers, i=index: self.angle_pick(i, modifiers))
        column.addWidget(header)
        controls = QWidget()
        controls_bar = QHBoxLayout(controls)
        controls_bar.setContentsMargins(6, 0, 6, 2)
        controls_bar.addStretch()
        activate = QPushButton('Show in 3D')
        activate.setToolTip(tooltip_text('Make this angle the one the 3D viewport, timeline and processing buttons use. '
                                         'The other angles stay overlaid in the 3D viewport for comparison.'))
        activate.clicked.connect(lambda checked=False, i=index: self.activate_angle(i))
        controls_bar.addWidget(activate)
        column.addWidget(controls)

        people_list = PeopleList()
        people_list.setToolTip(tooltip_text("Check to reconstruct and show this angle's people; select to edit."))
        people_list.setMinimumHeight(64)
        people_list.setMaximumHeight(140)
        column.addWidget(people_list, 1)
        # One pull row per checked person, not one per video: a clip with two
        # actors keeps a separate fused body and a separate pull for each.
        fuse_box = QWidget()
        fuse_layout = QVBoxLayout(fuse_box)
        fuse_layout.setContentsMargins(0, 0, 0, 0)
        fuse_layout.setSpacing(1)
        fuse_box.hide()
        column.addWidget(fuse_box)
        takes = QComboBox()
        takes.setToolTip(tooltip_text("Choose a visible section of this angle's person motion."))
        takes.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        takes.setMinimumContentsLength(1)
        takes.hide()
        column.addWidget(takes)
        note = QLabel('')
        note.setObjectName('muted')
        note.setWordWrap(True)
        note.hide()
        column.addWidget(note)

        # Movie Clip panel tile: the same source, in its own stacked video.
        video_frame = QFrame()
        video_frame.setObjectName('angleBlock')
        video_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        video_column = QVBoxLayout(video_frame)
        video_column.setContentsMargins(0, 0, 0, 0)
        video_column.setSpacing(2)
        video_header = QWidget()
        video_header.setObjectName('editorHeader')
        video_bar = QHBoxLayout(video_header)
        video_bar.setContentsMargins(9, 3, 6, 3)
        video_title = ElidedLabel(f'{index + 1} · {name}')
        video_title.setObjectName('muted')
        video_title.setToolTip(tooltip_text(str(path)))
        video_bar.addWidget(video_title, 1)
        video_column.addWidget(video_header)
        video = VideoView()
        video.setMinimumSize(200, 110)
        video.show_observations = self.angle_overlay.isChecked()
        video_column.addWidget(video, 1)

        video.metadata_ready.connect(lambda info, i=index: self.angle_video_ready(i, info))
        video.decode_error.connect(lambda message, i=index: self.angle_video_failed(i, message))
        video.frame_presented.connect(lambda number, i=index: self.angle_frame_presented(i, number))
        people_list.currentItemChanged.connect(lambda item, previous, i=index: self.angle_person_selected(i, item))
        people_list.itemChanged.connect(lambda item, i=index: self.angle_person_checked(i, item))
        people_list.colorRequested.connect(lambda ident, i=index: self.angle_person_action(i, 'color', ident))
        people_list.renameRequested.connect(lambda ident, i=index: self.angle_person_action(i, 'rename', ident))
        takes.currentIndexChanged.connect(lambda choice, i=index: self.angle_take_selected(i, choice))
        people_list.setEnabled(False)

        block = dict(index=index, path=path, frame=frame, video_frame=video_frame, title=video_title,
                     header=header, people_panel=frame, people_list=people_list, takes=takes, note=note,
                     fuse_box=fuse_box, fuse_widgets={}, person_sources={},
                     video=video, overlay=self.angle_overlay, activate=activate,
                     project=None, info=None, video_path=path, clip=None,
                     camera=None, camera_loader=None, camera_key=None, camera_pending=None,
                     joints=None, joints_key=None, overlay_painter=None)
        self.angles.append(block)
        # Equal shares: sources are stacked and split each panel's height.
        self.angle_people_tiles.addWidget(frame, 1)
        self.angle_video_tiles.addWidget(video_frame, 1)
        video.open(path)
        return block

    def angle_focus(self, index):
        """Point the panels at one tile; loading its video stays the caller's job."""
        if not 0 <= index < len(self.angles):
            return False
        if 0 <= self._active_angle < len(self.angles) and self._active_angle != index:
            # The outgoing tile keeps its boxes but its arrays are owned by the
            # preview that the next load closes; a snapshot keeps it paintable.
            self._detach_observations(self.angles[self._active_angle]['video'])
        block = self.angles[index]
        for position, other in enumerate(self.angles):
            active = position == index
            # Checking a person is how an angle is added to the shared 3D world,
            # so every tile stays enabled; only the row selection that edits a
            # person belongs to the tile shown with Show in 3D.
            other['people_list'].setEnabled(True)
            other['people_list'].setToolTip(tooltip_text(
                'Check to show this angle in 3D. Click a colour square to change a person\'s colour; '
                'select a row in the tile shown with Show in 3D to rename it.'
                if not active else
                "Check to reconstruct and show this angle's people; select to edit."))
            other['activate'].setEnabled(not active)
            edge = 'QFrame#angleBlock{border:1px solid %s}' % ('#8ac1ff' if active else '#3a3a3a')
            other['frame'].setStyleSheet(edge)
            other['video_frame'].setStyleSheet(edge)
        self._active_angle = index
        self.video_view = block['video']
        self.people_panel = block['people_panel']
        self.people_list = block['people_list']
        self.person_takes = block['takes']
        self.people_note = block['note']
        self.video_overlay = block['overlay']
        self.angle_people_scroll.ensureWidgetVisible(block['frame'], 0, 0)
        self.angle_video_scroll.ensureWidgetVisible(block['video_frame'], 0, 0)
        # Keep each column left-aligned; the tiles never scroll sideways.
        self.angle_people_scroll.horizontalScrollBar().setValue(0)
        self.angle_video_scroll.horizontalScrollBar().setValue(0)
        return True

    def activate_angle(self, index):
        if self._angle_switching or not 0 <= index < len(self.angles):
            return False
        if self.busy or self.contact_saving:
            self.status.setText('Finish or cancel the current job before switching angles.')
            return False
        if index == self._active_angle:
            return True
        self._angle_switching = True
        try:
            self.stop_playback()
            if 0 <= self._active_angle < len(self.angles):
                self.remember_angle()
            block = self.angles[index]
            self.angle_focus(index)
            if block['project'] and (Path(block['project']) / 'project.json').is_file():
                self.load_project(Path(block['project']))
            else:
                self.load_video(Path(block['path']))
            if block['info'] and not self.video_readable:
                # The metadata signal can arrive while the switch guard is set;
                # reuse the block's already-read metadata instead of staying blank.
                self.video_ready(block['info'])
            self.angle_tracker.setCurrentIndex(self.angle_tracker.findData(self._single_tracker.currentData()))
        finally:
            self._angle_switching = False
        self._angle_selection.add(index)
        self._angle_anchor = index
        self._sync_angle_selection()
        self.update_readiness()
        self.refresh_angle_overlays()
        return True

    @staticmethod
    def _detach_observations(view):
        """Replace a tile's mapped preview arrays with plain snapshots."""
        if view.boxes is None:
            return
        length = len(view.boxes)
        arrays = {'boxes': np.array(view.boxes[:length], copy=True),
                  'observed': np.array(view.observed[:length], copy=True)}
        if view.keypoints is not None:
            arrays['keypoints'] = np.array(view.keypoints[:length], copy=True)
            arrays['confidence'] = np.array(view.confidence[:length], copy=True)
        view.set_observations(arrays)

    def seek_angles(self, index):
        """Every angle video follows the shared timeline, not only the active one."""
        if not getattr(self, '_multi_angle', False):
            return
        for block in self.angles:
            view = block['video']
            if view is self.video_view:
                continue
            view.seek(index)

    def _bind_angle_media(self, block):
        """Point an inactive tile at its project preview once that project exists."""
        project = block.get('project')
        fps = self.info['fps'] if self.info else None
        if not project or fps is None or block['video'] is self.video_view:
            return
        project = Path(project)
        manifest_path = project / 'project.json'
        try:
            key = (str(project), manifest_path.stat().st_mtime_ns)
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return
        if block.get('media_key') == key:
            return
        block['media_key'] = key
        from .video import select_preview
        block['video'].open(select_preview(project), (manifest['width'], manifest['height']),
                            timeline_fps=fps, timeline_start=0)
        block['video'].seek(self.slider.value())

    def angle_observations(self, block):
        """Boxes and points for one tile, read without opening its whole preview."""
        project = block.get('project')
        arrays = {}
        if not project:
            return arrays
        try:
            with np.load(Path(project) / 'tracking.npz', allow_pickle=False) as data:
                for key in ('boxes', 'observed'):
                    if key in data:
                        arrays[key] = np.array(data[key])
            if 'boxes' not in arrays:
                return {}
            with np.load(Path(project) / 'keypoints.npz', allow_pickle=False) as data:
                for key in ('keypoints', 'confidence'):
                    if key in data:
                        arrays[key] = np.array(data[key])
        except (OSError, ValueError, KeyError):
            return {}
        return arrays

    def angle_joints(self, block):
        """Newest committed take of one angle, as the 22-joint body."""
        project = block.get('project')
        if not project:
            block['joints'], block['joints_key'], block['joints_kind'] = None, None, None
            return None
        from .motion_tools import RESULTS
        newest = None
        for kind in RESULTS:
            path = Path(project) / f'{kind}_joints.npz'
            try:
                stamp = path.stat().st_mtime_ns
            except OSError:
                continue
            if newest is None or stamp > newest[0]:
                newest = (stamp, path, kind)
        key = (str(newest[1]), newest[0]) if newest is not None else None
        if key is not None and block.get('joints_key') == key:
            return block.get('joints')
        joints = None
        kind = None
        if newest is not None:
            kind = newest[2]
            try:
                with np.load(newest[1], allow_pickle=False) as data:
                    joints = np.array(data['joints'], dtype=np.float32)
            except (OSError, ValueError, KeyError):
                joints = None
        if joints is not None and not (joints.ndim == 3 and joints.shape[1] >= 13 and len(joints)):
            joints = None
        block['joints_key'], block['joints'] = key, joints
        block['joints_kind'] = kind if joints is not None else None
        return joints

    def angle_block_checked(self, block):
        """Whether this angle's current person is checked in its People panel."""
        if block.get('person_checked') is not None:
            return bool(block['person_checked'])
        project = block.get('project')
        if not project:
            return bool(block.get('checked', True))
        project = Path(project)
        try:
            from .people_store import load_people, root_for
            state = None
            root = project
            if (project / 'people.json').is_file():
                state = load_people(project)
            else:
                root = root_for(project)
                if (root / 'people.json').is_file():
                    state = load_people(root)
            if state:
                target = project.resolve()
                for person in state['people']:
                    for take in person.get('takes', []):
                        if (root / take['project']).resolve() == target:
                            block['person_checked'] = bool(person.get('checked'))
                            return block['person_checked']
                # The take is not listed yet; fall back to the selected person.
                person = next((p for p in state['people'] if p['id'] == state.get('active')), None)
                if person is not None:
                    block['person_checked'] = bool(person.get('checked'))
                    return block['person_checked']
        except (OSError, ValueError, KeyError):
            pass
        from .single_actor import preferences
        block['person_checked'] = bool(preferences(project).get('checked', True))
        return block['person_checked']

    def angle_people_rows(self, block):
        """Saved people rows for one angle, read without loading its panels."""
        project = block.get('project')
        if not project:
            return None
        project = Path(project)
        _root, state = self.angle_person_state(block)
        if state:
            return [(person['id'], person['name'], bool(person.get('checked', True)),
                     person.get('color') or DEFAULT_COLOR) for person in state['people']]
        from .single_actor import preferences
        try:
            person = preferences(project)
        except (OSError, ValueError, KeyError):
            return None
        return [(1, person.get('name', 'Person 1'), bool(person.get('checked', True)),
                 person.get('color') or DEFAULT_COLOR)]

    def sync_angle_people(self, block):
        """Fill an inactive tile's People list from its saved project.

        A batch prepares and discovers people angle by angle and only the active
        tile's list is loaded by the panels, so every other tile reads the rows
        its project saved.
        """
        if block is None or block['index'] == self._active_angle:
            return
        rows = self.angle_people_rows(block)
        if rows is None:
            return
        people_list = block['people_list']
        existing = [people_list.item(row).data(Qt.UserRole) for row in range(people_list.count())]
        if existing != [row[0] for row in rows]:
            blocked = people_list.blockSignals(True)
            try:
                people_list.clear()
                for ident, name, checked, colour in rows:
                    item = QListWidgetItem(name)
                    item.setData(Qt.UserRole, ident)
                    item.setData(Qt.UserRole + 1, colour)
                    item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
                    item.setToolTip(tooltip_text(f'{name} | Check to show this angle\'s take in the shared 3D world.'))
                    people_list.addItem(item)
            finally:
                people_list.blockSignals(blocked)
            return
        blocked = people_list.blockSignals(True)
        try:
            for row, (_, _, checked, _) in enumerate(rows):
                item = people_list.item(row)
                state = Qt.Checked if checked else Qt.Unchecked
                if item.checkState() != state:
                    item.setCheckState(state)
        finally:
            people_list.blockSignals(blocked)

    @staticmethod
    def angle_clock(block):
        """Source start, frame rate and frame count for one angle's take."""
        project = block.get('project')
        joints = block.get('joints')
        frames = len(joints) if joints is not None else 0
        if not project:
            return 0., 30., frames
        try:
            manifest = json.loads((Path(project) / 'project.json').read_text(encoding='utf-8'))
            return float(manifest['start']), float(manifest['fps']), int(manifest.get('frames', frames))
        except (OSError, ValueError, KeyError):
            return 0., 30., frames

    def angle_mesh(self, block, joints):
        """Mesh frames and skin asset for one angle, or (None, None)."""
        project = block.get('project')
        kind = block.get('joints_kind')
        if not project or not kind or joints is None:
            return None, None
        project = Path(project)
        metadata = project / f'{kind}_mesh.json'
        frames = None
        try:
            info = json.loads(metadata.read_text(encoding='utf-8'))
            from .mesh_data import MESH_VERSION, FRAME_FLOATS
            if info.get('version') != MESH_VERSION:
                return None, None
            frames_path = project / Path(info.get('frames_file', f'{kind}_mesh.npy')).name
            if not frames_path.is_file():
                return None, None
            key = (str(project), kind, metadata.stat().st_mtime_ns, frames_path.stat().st_mtime_ns)
            if block.get('mesh_key') == key:
                return block.get('mesh_frames'), block.get('mesh_asset')
            old = block.get('mesh_frames')
            if old is not None:
                try:
                    old.close()
                except (AttributeError, RuntimeError):
                    pass
            block['mesh_frames'] = block['mesh_asset'] = block['mesh_key'] = None
            from .preview_data import FrameArray
            frames = FrameArray(frames_path, max_blocks=2)
            if frames.shape != (len(joints), FRAME_FLOATS) or frames.dtype != np.float32:
                frames.close()
                return None, None
            from .project_storage import resolve_reference
            asset_path = resolve_reference(project, info['asset'])
            if not asset_path.exists():
                from .paths import MODELS
                asset_path = MODELS / 'body_models/smplx' / asset_path.name
            if not asset_path.exists():
                frames.close()
                return None, None
            with np.load(asset_path, allow_pickle=False) as data:
                asset = {name: data[name] for name in ('packed', 'faces', 'offsets', 'neighbors', 'vertex_count')}
            stat = asset_path.stat()
            asset['key'] = (str(asset_path.resolve()), stat.st_size, stat.st_mtime_ns)
            block['mesh_frames'], block['mesh_asset'], block['mesh_key'] = frames, asset, key
            block['mesh_error'] = None
            return frames, asset
        except (OSError, ValueError, KeyError, AttributeError, TypeError) as error:
            if frames is not None:
                try:
                    frames.close()
                except (AttributeError, RuntimeError):
                    pass
            block['mesh_frames'] = block['mesh_asset'] = block['mesh_key'] = None
            block['mesh_error'] = f'{type(error).__name__}: {error}'
            return None, None

    def angle_rig(self, project, kind, frames):
        """A prepared angle's 52-bone export rig, basis and world frames.

        The BVH writer needs the internal rest and tips behind the export
        basis, not the 22 displayed joints. Loaded on demand and cached by the
        metadata stamp so a fused export does not reread every frame on each
        refresh. Returns None until that angle's Prepare Preview has run.
        """
        if not project or not kind or not frames:
            return None
        project = Path(project)
        metadata = project / f'{kind}_mixamo.json'
        try:
            stamp = metadata.stat().st_mtime_ns
        except OSError:
            return None
        key = (str(metadata), stamp)
        cache = getattr(self, '_angle_rig_cache', None)
        if cache is None:
            cache = self._angle_rig_cache = {}
        cached = cache.get(key)
        if cached is not None:
            return cached
        try:
            info = json.loads(metadata.read_text(encoding='utf-8'))
            if int(info.get('frames', 0)) != frames or len(info.get('names') or []) != 52:
                return None
            from .bvh_bind import rig_from_export
            with np.load(project / Path(info['asset_file']).name, allow_pickle=False) as asset:
                rig = rig_from_export(info['names'], asset['rest'], asset['ends'],
                                      asset['parents'], asset['export_basis'],
                                      asset['anatomical_calibration'],
                                      version=info.get('fit_version', 17))
                basis = np.array(asset['export_basis'], dtype=float)
            world = np.load(project / Path(info['frames_file']).name, mmap_mode='r')
            if world.shape != (frames, 52, 4, 4) or world.dtype != np.float32:
                return None
            data = dict(rig=rig, basis=basis, world=world)
        except (OSError, ValueError, KeyError, TypeError):
            return None
        for old in [item for item in cache if item[0] == key[0]]:
            previous = cache.pop(old, None) or {}
            array = previous.get('world')
            if array is not None:
                try:
                    array._mmap.close()
                except (AttributeError, ValueError):
                    pass
        cache[key] = data
        return data

    def angle_world_transform(self, reference, block):
        """Place one angle in the reference angle's world from its static camera
        and the performance both views share.

        Each take's world is its own camera's frame, so the two cannot be drawn
        together without a registration. The saved `world_to_camera` pair gives
        each camera's position relative to the subject; the subject's root path
        gives the yaw between the two worlds (a static room marker would do the
        same job when it is visible in both views). A residual test keeps a bad
        fit from flinging the take across the world: when the paths disagree the
        first shared frame is used as the anchor instead.
        """
        if reference is block:
            matrix = np.eye(4)
            return dict(transform=matrix, residual_m=0., method='reference',
                        camera_center=None, reference_camera_center=None)
        first, second = reference.get('joints'), block.get('joints')
        if first is None or second is None or not len(first) or not len(second):
            return None
        start0, fps0, frames0 = self.angle_clock(reference)
        start1, fps1, frames1 = self.angle_clock(block)
        begin = max(start0, start1)
        end = min(start0 + len(first) / max(fps0, 1e-6), start1 + len(second) / max(fps1, 1e-6))
        if end - begin < 1e-3:
            begin = max(start0, start1)
            end = begin + 1e-3
        count = min(512, max(2, int((end - begin) * min(fps0, fps1)) + 1))
        times = np.linspace(begin, end, count)
        index0 = np.clip(np.rint((times - start0) * fps0).astype(int), 0, len(first) - 1)
        index1 = np.clip(np.rint((times - start1) * fps1).astype(int), 0, len(second) - 1)
        roots0 = np.asarray(first[index0, 0], float)
        roots1 = np.asarray(second[index1, 0], float)
        # Search yaw about the world Y axis: the cameras are upright, and the
        # subject's own path is the shared static reference in both views.
        degrees = np.arange(-180., 180., .5)
        radians = np.radians(degrees)
        cosine, sine = np.cos(radians), np.sin(radians)
        px = roots1[None, :, 0]
        pz = roots1[None, :, 2]
        rx = cosine[:, None] * px + sine[:, None] * pz
        rz = -sine[:, None] * px + cosine[:, None] * pz
        bx = roots0[None, :, 0].mean(axis=1) - rx.mean(axis=1)
        bz = roots0[None, :, 2].mean(axis=1) - rz.mean(axis=1)
        error = (((roots0[None, :, 0] - (rx + bx[:, None])) ** 2 +
                  (roots0[None, :, 2] - (rz + bz[:, None])) ** 2).mean(axis=1))
        best = int(np.argmin(error))
        angle = float(radians[best])
        rotation = np.array([[np.cos(angle), 0., np.sin(angle)],
                             [0., 1., 0.],
                             [-np.sin(angle), 0., np.cos(angle)]])
        translation = np.array([bx[best], (roots0[:, 1] - roots1[:, 1]).mean(), bz[best]])
        method = 'shared subject path'
        # A bad trajectory fit is still enough to anchor the first shared frame.
        if np.sqrt(error[best]) > .75:
            translation = roots0[0] - rotation @ roots1[0]
            method = 'first shared frame'
        matrix = np.eye(4)
        matrix[:3, :3] = rotation
        matrix[:3, 3] = translation
        matched = roots1 @ rotation.T + translation
        residual = float(np.linalg.norm(matched - roots0, axis=1).mean())
        centers = []
        for candidate, start in ((reference, start0), (block, start1)):
            data = candidate.get('camera')
            center = None
            if data and data.get('cameras'):
                from .camera_tracks import at
                camera = data['cameras'][0]
                pose = at(camera, start, 0)
                if pose is not None:
                    center = -pose[:3, :3].T @ pose[:3, 3]
            centers.append(center)
        center0, center1 = centers
        moved = None if center1 is None else rotation @ np.asarray(center1, float) + translation
        return dict(transform=matrix, residual_m=residual, method=method,
                    camera_center=moved,
                    reference_camera_center=None if center0 is None else np.asarray(center0, float),
                    yaw_deg=float(np.degrees(angle)))

    def angle_pose_transform(self, block):
        """Registration into the edited take's world, cached per winning take.

        The tile skeleton is repainted on every video frame, so the yaw search
        behind `angle_world_transform` must not run in the paint path.
        """
        active = self.angles[self._active_angle] if 0 <= self._active_angle < len(self.angles) else None
        if active is None or block is active:
            return np.eye(4)
        key = (id(active.get('joints')), id(block.get('joints')),
               active.get('project'), block.get('project'))
        if block.get('pose_transform_key') != key:
            data = self.angle_world_transform(active, block)
            block['pose_transform_key'] = key
            block['pose_transform'] = data['transform'] if data else None
        return block.get('pose_transform')

    def angle_takes(self):
        """Every checked angle in one world, for the 3D viewport.

        The active angle's loaded preview already draws its own body. The other
        checked angles are handed to the viewport with the static-camera/subject
        transform that puts them in the active angle's world.
        """
        checked = []
        for block in self.angles:
            joints = block.get('joints')
            if joints is None:
                joints = self.angle_joints(block)
            if joints is not None and self.angle_block_checked(block):
                checked.append((block, joints))
        if not checked:
            self.motion_view.angle_world_note = ''
            return []
        active = self.angles[self._active_angle] if 0 <= self._active_angle < len(self.angles) else None
        reference = active if any(block is active for block, _ in checked) else checked[0][0]
        takes = []
        notes = []
        # Pose edits are stored against the displayed take's frames. Every
        # overlay carries its own clock and the displayed take's clock, so the
        # viewport can apply an edit to whichever of its frames covers the same
        # source time.
        edit_start = float(getattr(self, 'source_offset', 0.))
        edit_fps = float(self.info['fps']) if getattr(self, 'info', None) else 30.
        for block, joints in checked:
            if block is active:
                continue  # the loaded preview owns this body
            data = self.angle_world_transform(reference, block)
            transform = data['transform'] if data else None
            frames, asset = self.angle_mesh(block, joints)
            start, fps, _ = self.angle_clock(block)
            takes.append(dict(index=block['index'], joints=joints,
                              color=block.get('overlay_color') or ANGLE_COLORS[block['index'] % len(ANGLE_COLORS)],
                              label=f'{block["index"] + 1} · {Path(block["path"]).stem}',
                              transform=transform,
                              start=start, fps=fps,
                              edit_start=edit_start, edit_fps=edit_fps,
                              mesh_frames=frames, mesh_asset=asset,
                              camera_center=data.get('camera_center') if data else None,
                              reference_camera_center=data.get('reference_camera_center') if data else None))
            if data and data.get('residual_m') is not None:
                notes.append((data['residual_m'], data.get('method', '')))
        actor_count = f'{len(checked)} checked actor' + ('' if len(checked) == 1 else 's')
        if notes:
            residual = max(value for value, _ in notes)
            method = notes[0][1]
            self.motion_view.angle_world_note = (
                f'{actor_count} · static cameras + shared subject'
                f' · {residual * 100:.0f} cm gap' +
                ('' if method == 'shared subject path' else f' · {method}'))
        else:
            self.motion_view.angle_world_note = f'{actor_count} · shared world'
        return takes

    def refresh_angle_overlays(self):
        """Keep every tile's own overlay and the shared 3D comparison in step."""
        if not getattr(self, '_multi_angle', False):
            return
        fps = self.info['fps'] if self.info else None
        for index, block in enumerate(self.angles):
            if fps:
                block['video'].timeline_fps = fps
                block['video'].timeline_start = 0
            self._bind_angle_media(block)
            self.angle_joints(block)
            self.sync_angle_overlay_color(block)
            if index == self._active_angle:
                continue  # The loaded preview owns this tile's arrays.
            self.sync_angle_people(block)
            block['video'].set_observations(self.angle_observations(block))
        self.bind_angle_skeletons()
        if 0 <= self._active_angle < len(self.angles):
            self.motion_view.single_actor_visible = self.angle_block_checked(
                self.angles[self._active_angle])
        self.motion_view.set_overlay_takes(self.angle_takes())
        self.sync_fuse_sliders()
        self.motion_view.set_fused_take(self.fused_take())

    def _style_fuse_color(self):
        """Paint the shared fused-mesh colour button as its own swatch."""
        button = getattr(self, 'angle_fuse_color', None)
        if button is None:
            return
        color = QColor(self.fuse_color)
        edge = '#f2f2f2' if color.lightness() < 150 else '#303030'
        button.setStyleSheet('QPushButton{background:%s;color:%s;border:1px solid #666;'
                             'border-radius:3px;padding:1px 6px}'
                             % (self.fuse_color, edge))
        button.setToolTip(tooltip_text('Colour of the fused body in the 3D viewport.'))

    def angle_fuse_toggled(self, enabled):
        self.fuse_visible = bool(enabled)
        button = getattr(self, 'angle_fuse_color', None)
        if button is not None:
            button.setEnabled(self.fuse_visible)
        self.update_fused()

    def choose_fuse_color(self):
        chosen = QColorDialog.getColor(QColor(self.fuse_color), self, 'Fused Body Colour')
        if chosen.isValid():
            self.fuse_color = chosen.name()
            self._style_fuse_color()
            self.update_fused()

    @staticmethod
    def _person_key(name):
        return ' '.join(str(name or '').split()).casefold() or 'person 1'

    def angle_block_person(self, block):
        """The person whose project this tile currently shows, or None."""
        root, state = self.angle_person_state(block)
        if not state:
            return None
        project = block.get('project')
        try:
            target = Path(project).resolve() if project else None
        except OSError:
            target = None
        if target is not None:
            for person in state.get('people') or []:
                for take in person.get('takes') or []:
                    try:
                        if (root / take['project']).resolve() == target:
                            return person
                    except (KeyError, TypeError, OSError):
                        continue
        active = state.get('active')
        people = state.get('people') or []
        return (next((p for p in people if p['id'] == active), None)
                or (people[0] if people else None))

    def angle_overlay_color(self, block):
        """A camera body's colour, kept distinct from the loaded body.

        The active body uses its own exact person colour. A ghost also uses its
        own exact colour when that differs; when both cameras were given the
        same colour, the ghost is shifted toward its angle colour and nudged
        lighter or darker so the two meshes never merge into one.
        """
        person = self.angle_block_person(block)
        color = (person or {}).get('color')
        angle = ANGLE_COLORS[block['index'] % len(ANGLE_COLORS)]
        base = QColor(color if isinstance(color, str) and len(color) == 7 else angle)
        if not base.isValid():
            base = QColor(angle)
        if block['index'] == self._active_angle:
            return base.name()
        active = (self.angles[self._active_angle]
                  if 0 <= self._active_angle < len(self.angles) else None)
        active_person = self.angle_block_person(active) if active is not None else None
        active_color = QColor((active_person or {}).get('color') or '')
        if not active_color.isValid():
            active_color = QColor(getattr(self.motion_view, 'body_color', base))
        if base.name().lower() != active_color.name().lower():
            return base.name()
        shifted = QColor.fromRgbF(base.redF() * .6 + QColor(angle).redF() * .4,
                                  base.greenF() * .6 + QColor(angle).greenF() * .4,
                                  base.blueF() * .6 + QColor(angle).blueF() * .4)
        return (shifted.darker(112) if block['index'] % 2 else shifted.lighter(112)).name()

    def sync_angle_overlay_color(self, block):
        """Cache the colour the 3D ghost and 2D skeleton paint with."""
        block['overlay_color'] = self.angle_overlay_color(block)
        return block['overlay_color']

    @staticmethod
    def _newest_joints(project):
        """Newest reconstructed 22-joint take in a project folder."""
        from .motion_tools import RESULTS
        newest = None
        for kind in RESULTS:
            path = Path(project) / f'{kind}_joints.npz'
            try:
                stamp = path.stat().st_mtime_ns
            except OSError:
                continue
            if newest is None or stamp > newest[0]:
                newest = (stamp, path, kind)
        if newest is None:
            return None, None
        try:
            with np.load(newest[1], allow_pickle=False) as data:
                joints = np.array(data['joints'], dtype=np.float32)
        except (OSError, ValueError, KeyError):
            return None, None
        if not (joints.ndim == 3 and joints.shape[1] >= 13 and len(joints)):
            return None, None
        return joints, newest[2]

    def angle_checked_people(self, block):
        """Checked people in one tile, including its single-actor fallback."""
        rows = self.angle_people_rows(block)
        if rows is None:
            person = self.angle_block_person(block)
            name = (person or {}).get('name') or 'Person 1'
            ident = (person or {}).get('id', 1)
            return [(ident, name, self.angle_block_checked(block))]
        return [(ident, name, checked) for ident, name, checked, _ in rows if checked]

    def angle_person_source(self, block, ident=None, name=None):
        """Joints and clock for one person in one angle, if they have a take."""
        current = self.angle_block_person(block)
        if ident is None or current is None or current.get('id') == ident:
            joints = block.get('joints')
            if joints is None:
                joints = self.angle_joints(block)
            if joints is None:
                return None
            return dict(project=block.get('project'), joints=joints,
                        joints_kind=block.get('joints_kind'),
                        name=name or (current or {}).get('name') or 'Person 1',
                        mesh_key=None, mesh_frames=None, mesh_asset=None, mesh_error=None)
        cached = (block.get('person_sources') or {}).get(ident)
        if cached is not None:
            return cached
        root, state = self.angle_person_state(block)
        person = next((p for p in (state or {}).get('people') or [] if p['id'] == ident), None)
        takes = (person or {}).get('takes') or []
        if root is None or not takes:
            return None
        try:
            project = (root / takes[-1]['project']).resolve()
        except (KeyError, TypeError, OSError):
            return None
        joints, kind = self._newest_joints(project)
        if joints is None:
            return None
        source = dict(project=project, joints=joints, joints_kind=kind,
                      name=name or person.get('name') or 'Person 1',
                      mesh_key=None, mesh_frames=None, mesh_asset=None, mesh_error=None)
        block.setdefault('person_sources', {})[ident] = source
        return source

    @staticmethod
    def _subject_transform(first, clock0, second, clock1):
        """Yaw and translation that put ``second``'s subject path on ``first``'s.

        Each take is solved in its own camera's world. The performance both
        views share supplies the rotation (yaw) and the translation, so the
        skeletons, surfaces and facing direction agree in one world.
        """
        start0, fps0 = float(clock0[0]), float(clock0[1])
        start1, fps1 = float(clock1[0]), float(clock1[1])
        first = np.asarray(first, float)
        second = np.asarray(second, float)
        begin = max(start0, start1)
        end = min(start0 + len(first) / max(fps0, 1e-6), start1 + len(second) / max(fps1, 1e-6))
        if end - begin < 1e-3:
            begin = max(start0, start1)
            end = begin + 1e-3
        count = min(512, max(2, int((end - begin) * min(fps0, fps1)) + 1))
        times = np.linspace(begin, end, count)
        index0 = np.clip(np.rint((times - start0) * fps0).astype(int), 0, len(first) - 1)
        index1 = np.clip(np.rint((times - start1) * fps1).astype(int), 0, len(second) - 1)
        roots0 = first[index0, 0]
        roots1 = second[index1, 0]
        degrees = np.arange(-180., 180., .5)
        radians = np.radians(degrees)
        cosine, sine = np.cos(radians), np.sin(radians)
        px, pz = roots1[None, :, 0], roots1[None, :, 2]
        rx = cosine[:, None] * px + sine[:, None] * pz
        rz = -sine[:, None] * px + cosine[:, None] * pz
        bx = roots0[None, :, 0].mean(axis=1) - rx.mean(axis=1)
        bz = roots0[None, :, 2].mean(axis=1) - rz.mean(axis=1)
        error = (((roots0[None, :, 0] - (rx + bx[:, None])) ** 2 +
                  (roots0[None, :, 2] - (rz + bz[:, None])) ** 2).mean(axis=1))
        best = int(np.argmin(error))
        angle = float(radians[best])
        rotation = np.array([[np.cos(angle), 0., np.sin(angle)],
                             [0., 1., 0.],
                             [-np.sin(angle), 0., np.cos(angle)]])
        translation = np.array([bx[best], (roots0[:, 1] - roots1[:, 1]).mean(), bz[best]])
        method = 'shared subject path'
        if np.sqrt(error[best]) > .75:
            translation = roots0[0] - rotation @ roots1[0]
            method = 'first shared frame'
        return rotation, translation, method

    def fused_take(self, require_mesh=True):
        """One consensus body per checked person, never one per video.

        ``require_mesh`` is for the viewport, which draws the fused surface as
        well as the skeleton. BVH export passes False so a missing mesh preview
        does not discard a valid skeleton solution.

        A person is matched across angles by name, the identity the app already
        uses for exports. Each group is registered into its reference angle's
        world (camera yaw/translation and facing direction included), then the
        viewport averages the skeletons and surfaces with that person's pulls.
        Bone lengths come from the reference take and are written back after
        the average, so fusion never changes them.
        """
        if not getattr(self, '_multi_angle', False):
            return []
        groups, order = {}, []
        multi = len(self.angles) > 1
        for block in self.angles:
            if not multi:
                continue
            for ident, name, checked in self.angle_checked_people(block):
                if not checked:
                    continue
                source = self.angle_person_source(block, ident, name)
                if source is None:
                    continue
                key = self._person_key(name)
                if key not in groups:
                    groups[key] = dict(name=name, items=[])
                    order.append(key)
                groups[key]['items'].append((block, source))
        active = self.angles[self._active_angle] if 0 <= self._active_angle < len(self.angles) else None
        edit_start = float(getattr(self, 'source_offset', 0.))
        edit_fps = float(self.info['fps']) if getattr(self, 'info', None) else 30.
        takes = []
        from .fuse import bone_lengths
        from .mixamo_rig import BODY_PARENTS
        for key in order:
            group = groups[key]
            items = group['items']
            if len(items) < 2:
                continue
            reference_block, reference = next(((block, source) for block, source in items
                                               if block is active), items[0])
            angles = []
            faces = offsets = neighbors = None
            for block, source in items:
                if source is reference:
                    transform = np.eye(4)
                else:
                    rotation, translation, _ = self._subject_transform(
                        reference['joints'], self.angle_clock(reference),
                        source['joints'], self.angle_clock(source))
                    transform = np.eye(4)
                    transform[:3, :3] = rotation
                    transform[:3, 3] = translation
                frames, asset = self.angle_mesh(source, source['joints'])
                start, fps, _ = self.angle_clock(source)
                angles.append(dict(index=block['index'], joints=source['joints'],
                                   project=source.get('project'), kind=source.get('joints_kind'),
                                   transform=transform, start=start, fps=fps,
                                   edit_start=edit_start, edit_fps=edit_fps,
                                   mesh_frames=frames, mesh_asset=asset,
                                   label=f'{block["index"] + 1} · {Path(block["path"]).stem}'))
                if faces is None and asset is not None:
                    faces = asset['faces']
                    offsets = asset['offsets']
                    neighbors = asset['neighbors']
            joints = reference['joints']
            if len(angles) < 2 or not len(joints) or (require_mesh and faces is None):
                continue
            count = min(22, joints.shape[1])
            parents = np.asarray(BODY_PARENTS[:count], int)
            lengths = bone_lengths(np.asarray(joints[0, :count], float), parents)
            takes.append(dict(person=key, label=group['name'], angles=angles,
                              reference=reference, weights=self._fuse_offsets.get(key, {}),
                              joint_targets=self._fuse_joint_targets.get(key, {}),
                              color=self.fuse_color, visible=self.fuse_visible,
                              parents=parents, lengths=lengths,
                              faces=faces, offsets=offsets, neighbors=neighbors))
        return takes

    def update_fused(self):
        """Hand the viewport every person's consensus take and its settings."""
        if not getattr(self, '_multi_angle', False) or not hasattr(self, 'motion_view'):
            return
        self.motion_view.set_fused_take(self.fused_take())

    @staticmethod
    def fuse_angle_label(block):
        """Short camera/angle tag that keeps two Person 1 rows distinct."""
        stem = Path(block.get('path') or '').stem
        return f'{block["index"] + 1}:{stem[:8]}' if stem else f'Angle {block["index"] + 1}'

    def sync_fuse_sliders(self):
        """Show one pull row per checked person under that person's list.

        The pull is a pose edit, so Pose Edit gates the control: with the main
        Pose Edit checkbox off the rows stay visible but are disabled, and the
        saved values still drive the fused body.
        """
        if not getattr(self, '_multi_angle', False):
            return
        frame = int(self.motion_view.index)
        editing = bool(getattr(self, 'pose_edit', None) is not None and self.pose_edit.isChecked())
        multi = len(self.angles) > 1
        for block in self.angles:
            box = block.get('fuse_box')
            if box is None:
                continue
            widgets = block.setdefault('fuse_widgets', {})
            shown = set()
            if multi:
                for ident, name, checked in self.angle_checked_people(block):
                    if not checked or self.angle_person_source(block, ident, name) is None:
                        continue
                    key = self._person_key(name)
                    shown.add(key)
                    entry = widgets.get(key)
                    if entry is None:
                        row = QWidget()
                        bar = QHBoxLayout(row)
                        bar.setContentsMargins(6, 0, 6, 2)
                        bar.setSpacing(4)
                        camera = self.fuse_angle_label(block)
                        label = QLabel(f'{str(name)[:10]} · {camera}')
                        label.setMinimumWidth(96)
                        slider = QSlider(Qt.Horizontal)
                        slider.setRange(0, 100)
                        slider.setToolTip(tooltip_text(
                            f'How far {name}\'s fused body is pulled from the centre average toward '
                            f'this angle ({camera}) on the current frame. 0% is the shared centre, '
                            '100% equals this angle alone. Turn on Pose Edit to change it; Save Pose '
                            'Edits records it.'))
                        slider._fuse_key = (block['index'], key)
                        slider._fuse_pressed = False
                        slider.installEventFilter(self)
                        slider.valueChanged.connect(
                            lambda value, i=block['index'], k=key, s=slider:
                                self.angle_fuse_weight(i, k, value, s))
                        slider.sliderReleased.connect(
                            lambda i=block['index'], k=key, s=slider:
                                self.angle_fuse_weight(i, k, s.value(), s, True))
                        editor = QSpinBox()
                        editor.setRange(0, 100)
                        editor.setSuffix('%')
                        editor.setKeyboardTracking(False)
                        editor.setButtonSymbols(QAbstractSpinBox.NoButtons)
                        editor.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                        editor.setFixedWidth(56)
                        editor.setToolTip(tooltip_text(
                            f'Type the percentage for {name}\'s pull toward this angle ({camera}); '
                            'press Enter or leave the box to apply it. 0% is the shared centre, '
                            '100% equals this angle alone.'))
                        editor.valueChanged.connect(
                            lambda value, i=block['index'], k=key:
                                self.angle_fuse_weight(i, k, value, None, True))
                        bar.addWidget(label)
                        bar.addWidget(slider, 1)
                        bar.addWidget(editor)
                        box.layout().addWidget(row)
                        entry = dict(row=row, slider=slider, editor=editor,
                                     label=label, name=name, camera=camera)
                        widgets[key] = entry
                    value = round(float((self._fuse_offsets.get(key, {}).get(frame) or {})
                                        .get(block['index'], 0.)) * 100)
                    for widget in (entry['slider'], entry['editor']):
                        blocked = widget.blockSignals(True)
                        try:
                            widget.setValue(value)
                        finally:
                            widget.blockSignals(blocked)
                    entry['slider'].setEnabled(editing)
                    entry['editor'].setEnabled(editing)
                    entry['label'].setText(
                        f'{str(entry["name"])[:10]} · {entry["camera"]}')
                    entry['row'].show()
            for key, entry in widgets.items():
                if key not in shown:
                    entry['row'].hide()
            box.setVisible(bool(shown))

    def eventFilter(self, watched, event):
        """Commit a fuse pull when the mouse button is released.

        Qt changes a slider's value on a track click without emitting
        sliderPressed/sliderReleased, so the filter records the press itself and
        commits on the release; a handle drag still commits through
        sliderReleased.
        """
        if isinstance(watched, QSlider) and hasattr(watched, '_fuse_key'):
            if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                watched._fuse_pressed = True
            elif event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                watched._fuse_pressed = False
                if not watched.isSliderDown():
                    index, key = watched._fuse_key
                    self.angle_fuse_weight(index, key, watched.value(), watched, True)
        return False

    def angle_fuse_weight(self, index, person, value, slider=None, commit=None):
        """Store one person's pull toward one angle for the displayed frame.

        A mouse drag is previewed in the row labels but the fused body is only
        rebuilt when the button is released; moving the slider must not make
        the 3D consensus jump on every intermediate value. Keyboard steps and
        programmatic changes have no held button and update immediately.
        """
        if self._angle_switching or not 0 <= index < len(self.angles):
            return
        if getattr(self, 'pose_edit', None) is None or not self.pose_edit.isChecked():
            self.status.setText('Turn on Pose Edit to change a fused body: its pull is a pose edit.')
            self.sync_fuse_sliders()
            return
        frame = int(self.motion_view.index)
        value = max(0.0, min(1.0, float(value) / 100.0))
        table = self._fuse_offsets.setdefault(person, {})
        offsets = table.setdefault(frame, {})
        if value <= 1e-6:
            offsets.pop(index, None)
        else:
            offsets[index] = value
        if not offsets:
            table.pop(frame, None)
        if not table:
            self._fuse_offsets.pop(person, None)
        dragging = bool(slider is not None and
                        (getattr(slider, '_fuse_pressed', False) or slider.isSliderDown()))
        defer = commit is False or (commit is None and dragging)
        if defer:
            # Each row is this angle's pull. Update only the dragged row; the
            # other angle's Person 1 slider has its own value and must not move.
            item = ((self.angles[index].get('fuse_widgets') or {}).get(person))
            if item is not None:
                for widget in (item['slider'], item['editor']):
                    blocked = widget.blockSignals(True)
                    try:
                        widget.setValue(round(value * 100))
                    finally:
                        widget.blockSignals(blocked)
            return
        # Show each angle's own settled value; the rows are per person and angle.
        self.sync_fuse_sliders()
        self.update_fused()

    def fuse_record(self):
        """Pose-edit representation of every person's per-frame pulls."""
        persons = {}
        for key, table in self._fuse_offsets.items():
            frames = {}
            for frame, row in table.items():
                values = {str(int(index)): float(value) for index, value in row.items()
                          if abs(float(value)) > 1e-6}
                if values:
                    frames[str(int(frame))] = values
            if frames:
                persons[str(key)] = frames
        targets = {}
        for key, table in self._fuse_joint_targets.items():
            frames = {}
            for frame, row in (table or {}).items():
                entries = {}
                for joint, delta in (row or {}).items():
                    try:
                        value = [float(x) for x in np.asarray(delta, float).reshape(3)]
                    except (TypeError, ValueError):
                        continue
                    if any(abs(x) > 1e-6 for x in value):
                        entries[str(int(joint))] = value
                if entries:
                    frames[str(int(frame))] = entries
            if frames:
                targets[str(key)] = frames
        record = {'persons': persons, 'color': self.fuse_color}
        if targets:
            record['ik'] = targets
        return record

    def apply_fuse_record(self, model):
        """Restore saved pulls from a pose-edit record, if it has any."""
        data = getattr(model, 'fuse', None)
        if not isinstance(data, dict) or not data:
            return
        persons = data.get('persons') if isinstance(data.get('persons'), dict) else data
        if not isinstance(persons, dict):
            return
        table = {}
        for key, rows in persons.items():
            if not isinstance(rows, dict):
                continue
            frames = {}
            for frame, row in rows.items():
                if not isinstance(row, dict):
                    continue
                try:
                    number = int(frame)
                except (TypeError, ValueError):
                    continue
                values = {}
                for index, value in row.items():
                    try:
                        pull = max(0.0, min(1.0, float(value)))
                        number_index = int(index)
                    except (TypeError, ValueError):
                        continue
                    if pull > 1e-6:
                        values[number_index] = pull
                if values:
                    frames[number] = values
            if frames:
                table[str(key)] = frames
        if table:
            self._fuse_offsets = table
        joint_records = data.get('ik') if isinstance(data.get('ik'), dict) else {}
        joint_table = {}
        for key, rows in joint_records.items():
            if not isinstance(rows, dict):
                continue
            frames = {}
            for frame, row in rows.items():
                if not isinstance(row, dict):
                    continue
                try:
                    number = int(frame)
                except (TypeError, ValueError):
                    continue
                entries = {}
                for joint, delta in row.items():
                    if not isinstance(delta, (list, tuple)) or len(delta) != 3:
                        continue
                    try:
                        joint = int(joint)
                        value = [float(x) for x in delta]
                    except (TypeError, ValueError):
                        continue
                    if np.isfinite(value).all() and any(abs(x) > 1e-6 for x in value):
                        entries[joint] = value
                if entries:
                    frames[number] = entries
            if frames:
                joint_table[str(key)] = frames
        self._fuse_joint_targets = joint_table
        color = data.get('color')
        if color and QColor(color).isValid():
            self.fuse_color = QColor(color).name()
            self._style_fuse_color()
        self.sync_fuse_sliders()
        self.update_fused()

    def clear_fuse_edits(self):
        """Clear every person's pulls with Clear Pose Edits."""
        self._fuse_offsets = {}
        self._fuse_joint_targets = {}
        model = getattr(self, 'pose_edit_model', None)
        if model is not None:
            model.fuse = {}
        self.sync_fuse_sliders()
        self.update_fused()

    def fused_joint_edited(self, change):
        """Store the IK targets a drag on a fused skeleton committed.

        The viewport previews the chain rotation while the mouse is down and
        sends the settled offsets once, so this is one fused rebuild per drag
        rather than one per mouse-move. Each offset is measured from the
        unposed consensus joint, so changing a body-wide pull afterwards keeps
        the pose relative to the new consensus.
        """
        if not getattr(self, '_multi_angle', False) or not isinstance(change, dict):
            return False
        try:
            frame = int(change.get('frame'))
        except (TypeError, ValueError):
            return False
        stored = 0
        for slot, joints in (change.get('joints') or {}).items():
            for joint, delta in (joints or {}).items():
                try:
                    joint = int(joint)
                    value = [float(x) for x in np.asarray(delta, float).reshape(3)]
                except (TypeError, ValueError):
                    continue
                table = self._fuse_joint_targets.setdefault(str(slot), {})
                rows = table.setdefault(frame, {})
                if any(abs(x) > 1e-6 for x in value):
                    rows[joint] = value
                    stored += 1
                else:
                    rows.pop(joint, None)
                if not rows:
                    table.pop(frame, None)
                if not table:
                    self._fuse_joint_targets.pop(str(slot), None)
        self.update_fused()
        if stored:
            self.status.setText(f'Fused joint pose set on frame {frame + 1}. Save Pose Edits records it.')
        return True

    def fused_export_folder(self, project=None):
        """The folder holding this multiple-angle session's project.json.

        The active result folder is a clip below the session, and the
        workspace root is that clip's camera folder, so neither is where the
        multiple-angle project.json is saved. Find the owning multi-angle
        manifest; an unsaved session falls back to its workspace root.
        """
        project = Path(project or self.project).resolve()
        for folder in (project, *project.parents):
            if self.angle_project_manifest(folder) is not None:
                return folder
        try:
            from .project_storage import storage_root
            root = getattr(self, 'workspace_root', None) or storage_root(project)
        except (OSError, ValueError, KeyError):
            root = None
        return Path(root) if root is not None else project

    def save_fused_bvh(self):
        """Export the fused body through the normal File > Export dialog."""
        return self.save_fbx(fused=True)

    def save_fused_export(self):
        """Choose a file or folder, then write the fused skeleton BVH."""
        if not getattr(self, '_multi_angle', False):
            self.status.setText('Open Multiple Angles and check a person in two angles before exporting a fused body.')
            return False
        takes = self.fused_take(require_mesh=False)
        if not takes:
            self.status.setText('Check the same person in at least two angles before exporting a fused body.')
            return False
        project = self.project or takes[0]['reference'].get('project')
        if not project:
            self.status.setText('The angle projects are not ready yet; export the fused body after they load.')
            return False
        folder = self.fused_export_folder(project)
        if len(takes) == 1:
            name, _ = QFileDialog.getSaveFileName(
                self, 'Export Fused BVH', str(folder / 'fused_motion.bvh'), 'BVH (*.bvh)')
            if not name:
                return False
            target = Path(name)
            if not target.suffix:
                target = target.with_suffix('.bvh')
            written, skipped = [], []
            try:
                ok = self.write_fused_bvh(takes[0], target)
            except Exception as error:
                ok = False
                skipped.append(f"{takes[0]['label']} ({error})")
            if ok:
                written.append(target)
            elif not skipped:
                skipped.append(takes[0]['label'] + ' (no frames)')
        else:
            chosen = QFileDialog.getExistingDirectory(self, 'Export Fused BVH Folder', str(folder))
            if not chosen:
                return False
            import re
            folder = Path(chosen)
            used = {path.name.casefold() for path in folder.iterdir()}
            written, skipped = [], []
            for take in takes:
                safe = re.sub(r'[^A-Za-z0-9._-]+', '_', str(take['label'])).strip('_') or 'person'
                name = f'fused_{safe}_motion.bvh'
                number = 2
                while name.casefold() in used:
                    name = f'fused_{safe}_motion_{number}.bvh'
                    number += 1
                used.add(name.casefold())
                target = folder / name
                try:
                    ok = self.write_fused_bvh(take, target)
                except Exception as error:
                    ok = False
                    skipped.append(f"{take['label']} ({error})")
                if ok:
                    written.append(target)
                elif not any(item.startswith(str(take['label']) + ' (') for item in skipped):
                    skipped.append(take['label'] + ' (no frames)')
        if not written:
            self.status.setText('No fused BVH could be written: ' +
                                ('; '.join(skipped) if skipped else 'every checked angle ran out of frames.'))
            return False
        names = ', '.join(path.name for path in written)
        self.status.setText(
            f'Exported the fused skeleton as {names}. The angle takes and their motion files are untouched.' +
            (f' Skipped: {", ".join(skipped)}.' if skipped else ''))
        return True

    def fused_frames(self, take, edit_start, fps, mesh=False, skeleton=False):
        """Build one person's consensus joints, optionally its surface and rig.

        ``skeleton`` also fuses the 52-bone export rig: the body stays the
        consensus joint solution, while the finger positions, world rotations
        and roll come from each angle's prepared export frames.
        """
        from .fuse import (blend_rotations, blend_weights, finger_set, fuse_points,
                           fuse_vertices, local_from_world, lock_bone_lengths,
                           rig_world_rotations, stabilize_finger_rotations)
        from .fused_ik import skin_vertices, solve_targets
        from .mesh_data import reference_vertices
        reference = take['reference']
        parents = np.asarray(take['parents'], int)
        lengths = np.asarray(take['lengths'], float)
        table = take.get('weights') or {}
        joint_table = take.get('joint_targets') or {}
        frames = len(reference['joints'])
        have_mesh = bool(mesh and take.get('faces') is not None)
        rigs = {}
        rig = parents52 = rest52 = lengths52 = None
        if skeleton:
            reference_rig = self.angle_rig(reference.get('project'), reference.get('joints_kind'),
                                           len(reference['joints']))
            if reference_rig is None:
                raise ValueError('Prepare Preview for the reference angle before saving a 52-bone fused BVH.')
            rig = reference_rig['rig']
            parents52 = np.asarray(rig['parents'], int)
            rest52 = np.asarray(rig['rest'], float)
            fingers52, hinges52 = finger_set(rig['names'])
            hold52 = np.zeros(len(parents52), bool)
            hold52[fingers52] = True
            lengths52 = np.zeros(len(parents52), float)
            for bone, parent in enumerate(parents52):
                if parent >= 0:
                    lengths52[bone] = float(np.linalg.norm(rest52[bone] - rest52[parent]))
            for item in take['angles']:
                data = self.angle_rig(item.get('project'), item.get('kind'), len(item['joints']))
                if data is None:
                    raise ValueError('Prepare Preview for angle ' + str(item.get('label', '')) +
                                     ' before saving a 52-bone fused BVH.')
                rigs[id(item)] = data
        solution, surfaces, roots, locals52 = [], [], [], []
        for number in range(frames):
            timestamp = edit_start + number / max(fps, 1e-6)
            samples = []
            for item in take['angles']:
                value = (timestamp - float(item['start'])) * float(item['fps'])
                if value < -1e-6:
                    continue
                # A shorter angle holds its last pose at the very end of the
                # session instead of dropping the final solution frame.
                index = min(int(np.floor(value + 1e-6)), len(item['joints']) - 1)
                row = table.get(number)
                if row is None:
                    row = table.get(str(number)) or {}
                pull = float(row.get(item['index'], 0.))
                body = np.asarray(item['joints'][index, :len(parents)], float)
                transform = item.get('transform')
                if transform is not None:
                    transform = np.asarray(transform, float)
                    body = body @ transform[:3, :3].T + transform[:3, 3]
                samples.append((item, index, body, transform, pull))
            if len(samples) < 2:
                continue
            weights = blend_weights([sample[4] for sample in samples])
            points = np.asarray([sample[2] for sample in samples], float)
            rows = np.tile(np.asarray(weights, float)[:, None], (1, points.shape[1]))
            fused = np.einsum('nj,njc->jc', rows, points)
            fused = lock_bone_lengths(fused[:len(parents)], parents, lengths)
            # A joint dragged on the fused skeleton is an IK target measured
            # from this unposed consensus point. Rotating its ancestors keeps
            # every bone length and bends the same elbow/knee the viewport
            # bends, so the exported solution is the pose that was seen.
            targets = {}
            for joint, delta in ((joint_table.get(number) or
                                  joint_table.get(str(number)) or {}).items()):
                try:
                    joint = int(joint)
                    delta = np.asarray(delta, float).reshape(3)
                except (TypeError, ValueError):
                    continue
                if 0 < joint < len(parents) and np.isfinite(delta).all():
                    targets[joint] = delta
            posed = solve_targets(fused, parents, targets) if targets else fused
            solution.append(posed)
            if skeleton:
                bodies, rotations = [], []
                for item, index, _, transform, _ in samples:
                    data = rigs[id(item)]
                    frame = np.asarray(data['world'][index], dtype=float)
                    points = frame[:, :3, 3]
                    rotation = np.einsum('bij,bkj->bik', frame[:, :3, :3], data['basis'])
                    if transform is not None:
                        points = points @ transform[:3, :3].T + transform[:3, 3]
                        rotation = np.einsum('ij,bjk->bik', transform[:3, :3], rotation)
                    bodies.append(points); rotations.append(rotation)
                points52 = fuse_points(bodies, weights)
                points52[:len(parents)] = solution[-1]
                points52 = lock_bone_lengths(points52, parents52, lengths52)
                blended, _ = blend_rotations(rotations, weights)
                # Finger positions are the centroid of two hands that can be
                # tens of centimetres apart when one angle has lost the hand;
                # fitting a finger to that centroid turns an unseen hand into a
                # 100 deg/frame spike. Fingers keep the blended frame, and a
                # hinge/twist fix plus a per-frame cap keep them anatomical.
                world = rig_world_rotations(points52, rest52, parents52, blended,
                                            hold=hold52)
                roots.append(points52[0])
                locals52.append(local_from_world(world, parents52))
            if not have_mesh:
                continue
            values = []
            for item, index, _, transform, _ in samples:
                array, asset = item.get('mesh_frames'), item.get('mesh_asset')
                if array is None or asset is None or not 0 <= index < len(array):
                    have_mesh = False
                    break
                value = np.asarray(reference_vertices(
                    asset['packed'], array[index], int(asset['vertex_count'])), float)
                if transform is not None:
                    value = value @ transform[:3, :3].T + transform[:3, 3]
                values.append(value)
            if have_mesh and len(values) == len(samples):
                array = np.asarray(values, float)
                vertices = fuse_vertices(array, weights)
                if targets:
                    vertices = skin_vertices(vertices, fused, posed, parents)
                surfaces.append(vertices.astype(np.float32, copy=False))
            else:
                have_mesh = False
        animation = None
        if skeleton:
            # Applied to the whole take, because the twist fix is per bone and
            # the rate cap is per frame; only the finger bones are modified.
            local = stabilize_finger_rotations(
                np.asarray(locals52, float), rest52, parents52,
                reference_rig['basis'], fingers52, hinges52)
            animation = dict(rig=rig, roots=np.asarray(roots, float).reshape(-1, 3),
                             local=local)
        return reference, parents, solution, surfaces, have_mesh, animation

    def write_fused_bvh(self, take, target):
        """Write one fused person as a full 52-bone BVH without pose edits."""
        from .source_bvh import write_bvh
        fps = float(self.info['fps']) if getattr(self, 'info', None) else 30.
        edit_start = float(getattr(self, 'source_offset', 0.))
        reference, parents, solution, _, _, animation = self.fused_frames(
            take, edit_start, fps, mesh=False, skeleton=True)
        if not solution or animation is None:
            return False
        write_bvh(Path(target), animation['rig'], animation['roots'], animation['local'], fps)
        return True

    def export_fused(self, folder, bvh=True, mesh=False, save_edits=True):
        """Write the fused skeleton animation and, optionally, its surface.

        BVH is the full 52-bone Y-up centimetre animation, encoded with the
        same hierarchy, tips and per-bone rotation order as an angle take. The mesh file is
        a compressed NPZ per person with ``vertices`` (frames, vertices, 3),
        ``faces`` and the fused ``joints``, for Blender/Python import. Manual
        joint drags remain the separate pose-edit study layer, as with the
        existing fused BVH.
        """
        if not getattr(self, '_multi_angle', False):
            self.status.setText('Open Multiple Angles and check a person in two angles before exporting a fused body.')
            return False
        takes = self.fused_take(require_mesh=False)
        if not takes:
            self.status.setText('Check the same person in at least two angles before exporting a fused body.')
            return False
        if not bvh and not mesh:
            self.status.setText('Choose the fused skeleton animation, the animated mesh, or both.')
            return False
        project = self.project or takes[0]['reference'].get('project')
        if not project:
            self.status.setText('The angle projects are not ready yet; export the fused body after they load.')
            return False
        folder = Path(folder).expanduser()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self.status.setText('Cannot create the fused export folder: ' + str(error))
            return False
        if not folder.is_dir():
            self.status.setText('The fused export destination is not a folder: ' + str(folder))
            return False
        edit_warning = ''
        if save_edits:
            try:
                saved = self.save_pose_edits()
            except Exception as error:
                saved = False
                edit_warning = str(error)
            if not saved:
                # The fused body is independent of the edit record. Keep the
                # requested BVH/mesh export and tell the user the record needs
                # saving separately instead of leaving the folder empty.
                edit_warning = edit_warning or self.status.text()
        import re
        from .source_bvh import write_bvh
        from .storage import atomic_json
        fps = float(self.info['fps']) if getattr(self, 'info', None) else 30.
        edit_start = float(getattr(self, 'source_offset', 0.))
        entries, skipped = [], []
        for take in takes:
            try:
                reference, parents, solution, surfaces, have_mesh, animation = self.fused_frames(
                    take, edit_start, fps, mesh=mesh, skeleton=bvh)
            except ValueError as error:
                skipped.append(f"{take['label']} ({error})")
                continue
            if not solution:
                skipped.append(take['label'])
                continue
            safe = re.sub(r'[^A-Za-z0-9._-]+', '_', str(take['label'])).strip('_') or 'person'
            entry = dict(person=take['label'], frames=len(solution), fps=fps,
                         angles=[item.get('label') for item in take['angles']])
            if bvh:
                name = 'fused_motion.bvh' if len(takes) == 1 else f'fused_{safe}_motion.bvh'
                write_bvh(folder / name, animation['rig'], animation['roots'],
                          animation['local'], fps)
                entry['bvh'] = name
                entry['bones'] = int(len(animation['rig']['names']))
            if have_mesh and len(surfaces) == len(solution):
                name = 'fused_mesh.npz' if len(takes) == 1 else f'fused_{safe}_mesh.npz'
                np.savez_compressed(folder / name,
                                    vertices=np.asarray(surfaces, np.float32),
                                    faces=np.asarray(take['faces'], np.int32),
                                    joints=np.asarray(solution, np.float32),
                                    parents=np.asarray(parents, np.int32),
                                    rest=np.asarray(reference['joints'][0, :len(parents)], np.float32),
                                    fps=np.float32(fps), person=str(take['label']))
                entry['mesh'] = name
            elif mesh:
                skipped.append(take['label'] + ' (no complete mesh preview)')
            if not entry.get('bvh') and not entry.get('mesh'):
                skipped.append(take['label'] + ' (no exportable output)')
                continue
            entries.append(entry)
        if not entries:
            self.status.setText('No fused body could be written: every checked angle ran out of frames.')
            return False
        atomic_json(folder / 'fused_motion.json', dict(
            fps=fps, solutions=entries, pulls=self.fuse_record(),
            exports=dict(bvh=bool(bvh), mesh=bool(mesh))))
        names = ', '.join(part for entry in entries for part in (entry.get('bvh'), entry.get('mesh')) if part)
        self.status.setText(f'Exported the fused solution as {names} in {folder}. '
                            'The angle takes and their motion files are untouched.' +
                            (f' Skipped: {", ".join(skipped)}.' if skipped else '') +
                            (f' Pose edits were not saved: {edit_warning}' if edit_warning else ''))
        return True

    def bind_angle_skeletons(self):
        """Project each reconstructed angle's body over its own video."""
        for block in self.angles:
            video = block['video']
            if block.get('joints') is None or not block.get('project'):
                video.projected_overlay = None
                block['overlay_painter'] = None
                continue
            if block.get('overlay_painter') is None:
                block['overlay_painter'] = self.angle_skeleton_overlay(block)
            video.projected_overlay = block['overlay_painter']
            self.request_angle_camera(block)
            video.update()

    def request_angle_camera(self, block):
        """Load one angle's saved camera so its body can be projected onto the tile."""
        project = block.get('project')
        if not project or getattr(self, 'busy', False):
            # A running job owns the machine; the refresh after it starts these.
            return
        try:
            key = (str(Path(project)), (Path(project) / 'project.json').stat().st_mtime_ns)
        except OSError:
            return
        if block.get('camera_key') == key or block.get('camera_pending') == key:
            return
        from .camera_ui import CameraLoader
        if block.get('camera_loader') is None:
            loader = CameraLoader(self)
            index = block['index']
            loader.ready.connect(lambda token, data, i=index: self.angle_camera_ready(i, data))
            loader.failed.connect(lambda token, message, i=index: self.angle_camera_failed(i))
            loader.start()
            block['camera_loader'] = loader
        block['camera'] = None
        block['camera_key'] = None
        block['camera_pending'] = key
        block['camera_loader'].request(Path(project), None, False)

    def angle_camera_ready(self, index, data):
        if not 0 <= index < len(self.angles):
            return
        block = self.angles[index]
        block['camera'] = data
        block['camera_key'] = block.pop('camera_pending', None)
        block['video'].update()
        # The shared-world transform needs this angle's saved camera, so the
        # 3D comparison is rebuilt once it arrives.
        self.refresh_angle_overlays()

    def angle_camera_failed(self, index):
        if not 0 <= index < len(self.angles):
            return
        self.angles[index]['camera_pending'] = None

    def angle_skeleton_overlay(self, block):
        """One angle's reconstructed body, drawn in its person's colour."""

        def paint(painter, rect):
            colour = QColor(block.get('overlay_color') or ANGLE_COLORS[block['index'] % len(ANGLE_COLORS)])
            data = block.get('camera')
            joints = block.get('joints')
            if not data or joints is None or not data.get('cameras'):
                return
            camera = data['cameras'][0]
            if 'K' not in camera or 'size' not in camera:
                return
            from .camera_tracks import at
            from .mixamo_rig import BODY_PARENTS
            video = block['video']
            fps = (self.info['fps'] if self.info else 30.) or 30.
            index = max(0, min(int(video.index), len(joints) - 1))
            matrix = at(camera, camera['start'] + index / fps, 0)
            if matrix is None:
                return
            points = np.asarray(joints[index, :len(BODY_PARENTS)], float)
            view = getattr(self, 'motion_view', None)
            if (view is not None and view.pose_edit is not None and
                    0 <= self._active_angle < len(self.angles)):
                # Pose Edit moves every visible body. This tile's skeleton uses
                # the same source-time match and registration as the 3D ghosts,
                # so a drag updates the video overlays too, not only the meshes.
                start, block_fps, _ = self.angle_clock(block)
                edited = view.edit_joints(
                    joints, index, self.angle_pose_transform(block),
                    start, block_fps, float(getattr(self, 'source_offset', 0.)),
                    float(self.info['fps']) if getattr(self, 'info', None) else 30.)
                if edited is not None:
                    points = edited
            points = points @ matrix[:3, :3].T + matrix[:3, 3]
            if not np.isfinite(points).all():
                return
            k, (width, height) = camera['K'], camera['size']
            painter.save()
            painter.setClipRect(rect)
            painter.setPen(QPen(colour, 2, Qt.SolidLine, Qt.RoundCap))
            for joint, parent in enumerate(BODY_PARENTS[:len(points)]):
                if parent < 0:
                    continue
                a, b = points[parent].copy(), points[joint].copy()
                if max(a[2], b[2]) <= .03:
                    continue
                if a[2] < .03:
                    a += (b - a) * ((.03 - a[2]) / (b[2] - a[2]))
                if b[2] < .03:
                    b += (a - b) * ((.03 - b[2]) / (a[2] - b[2]))
                q = np.array([a, b]) @ k.T
                q = q[:, :2] / q[:, 2:]
                painter.drawLine(QPointF(rect.left() + q[0, 0] * rect.width() / width,
                                         rect.top() + q[0, 1] * rect.height() / height),
                                 QPointF(rect.left() + q[1, 0] * rect.width() / width,
                                         rect.top() + q[1, 1] * rect.height() / height))
            painter.restore()
        return paint

    def remember_angle(self):
        if not self.angles or not 0 <= self._active_angle < len(self.angles):
            return
        block = self.angles[self._active_angle]
        block['project'] = self.project
        block['info'] = self.info
        block['video_path'] = self.video_path
        try:
            block['clip'] = (self.slider.clip_in, self.slider.clip_out)
        except AttributeError:
            pass

    def set_angle_project(self, project):
        if not getattr(self, '_multi_angle', False) or not 0 <= self._active_angle < len(self.angles):
            return
        plan = getattr(self, '_angle_batch', None)
        if plan and plan['index'] < len(plan['items']):
            # A batch prepares one angle at a time. Point the panels at it first so
            # the prepared project and its preview land on the right tile.
            self.angle_focus(plan['items'][plan['index']]['index'])
        self.angles[self._active_angle]['project'] = Path(project) if project else None
        self.refresh_angle_overlays()
        if plan:
            self.angle_batch_prepared(project)

    def angle_range(self, block, first, end):
        """The session's start/end seconds inside one angle's own video."""
        info = block.get('info')
        if not info or not info.get('duration'):
            return None
        duration = float(info['duration'])
        start = max(0., min(first, duration))
        stop = duration if end is None else min(end, duration)
        if stop - start < 1 / 30.:
            return None
        return start, stop

    @staticmethod
    def angle_prepare_args(path, span, prepare):
        """One angle's prepare command with the shared range and options."""
        start, end = span
        options, index = [], 0
        while index < len(prepare):
            if prepare[index] in ('--video', '--start', '--end', '--project'):
                index += 2
                continue
            options.append(prepare[index])
            index += 1
        return ['--video', str(path), '--start', str(start), '--end', str(end), *options]

    def angle_batch_jobs(self, jobs, stages):
        """Run one pipeline for every angle, each in its own prepared project."""
        if getattr(self, '_angle_batch', None) or not getattr(self, '_multi_angle', False):
            return False
        blocks = self.angle_selected_blocks()
        if len(blocks) < 2 or not jobs or jobs[0][0] != 'prepare':
            return False
        if any(stage == 'sam31_people' for stage in stages) or (
                'people' in stages and self.people_tracker.currentData() == 'sam31'):
            self.status.setText('SAM 3.1 person discovery needs frame marks, so it runs on the angle chosen '
                                'with Show in 3D. Choose the Default tracker to find people in every selected video.')
            return False
        if any(not block.get('info') for block in blocks):
            self.status.setText('Wait for every selected angle video to finish opening before processing them.')
            return False
        first, end = self.processing_range()
        prepare, stage_jobs = jobs[0][1], jobs[1:]
        items = []
        for block in blocks:
            span = self.angle_range(block, first, end)
            if span is None:
                continue
            items.append(dict(index=block['index'], prepare=self.angle_prepare_args(block['path'], span, prepare),
                              stages=[(stage, list(args or [])) for stage, args in stage_jobs]))
        if len(items) < 2:
            return False
        self._angle_batch = dict(items=items, index=0)
        self.start_jobs([('prepare', items[0]['prepare'])])
        self.status.setText(f'Preparing {len(items)} selected angles: same options and timeline range for each. '
                            'Each angle writes its own project.')
        return True

    def angle_stage_jobs(self, item, project):
        """One angle's stage list, pointed at the project that owns its clip."""
        jobs = []
        for stage, args in item['stages']:
            scoped = list(args)
            while '--project' in scoped:
                position = scoped.index('--project')
                del scoped[position:position + 2]
            # Person discovery needs the prepared clip's `input.mp4`, frame
            # manifest and people.json, and all three live in the model project;
            # the workspace folder above it has no video of its own.
            jobs.append((stage, [*scoped, '--project', str(project)]))
        return jobs

    @staticmethod
    def angle_batch_person(project):
        """The person a reconstruct job belongs to, once the angle was searched."""
        if not (Path(project) / 'people.json').is_file():
            return None
        from .people_store import load_people
        try:
            state = load_people(project)
        except (OSError, ValueError, KeyError):
            return None
        people = state.get('people') or []
        return (next((person for person in people if person.get('checked')), None)
                or next((person for person in people if person['id'] == state.get('active')), None)
                or (people[0] if people else None))

    def angle_person_args(self, project, person):
        """Prepare this angle's take before its motion stages run on it."""
        manifest = json.loads((Path(project) / 'project.json').read_text(encoding='utf-8'))
        options = self.selected_correction_options()
        args = ['--project', str(project), '--person-id', str(person['id']),
                '--first-frame', '0', '--end-frame', str(int(manifest.get('frames') or 0)),
                '--result', self.active_result,
                '--correction-preset', options['preset'], '--correction-mode', options['mode'],
                '--foot-lock', str(int(options['foot_lock'])), '--hand-lock', str(int(options['hand_lock'])),
                '--knee-lock', str(int(options['knee_lock'])), '--elbow-lock', str(int(options['elbow_lock'])),
                '--hip-lock', str(int(options['hip_lock'])),
                '--pelvis-offset', str(options['pelvis_offset'])]
        if not options['auto_floor']:
            args += ['--floor', str(options['floor'])]
        return args

    def angle_batch_prepared(self, project):
        """After one angle is prepared, prepare its take or queue its stages."""
        plan = getattr(self, '_angle_batch', None)
        if not plan or plan['index'] >= len(plan['items']):
            return
        if getattr(self, 'cancelled', False) or getattr(self, 'failed', False):
            self._angle_batch = None
            return
        item = plan['items'][plan['index']]
        plan['index'] += 1
        project = Path(project)
        if 0 <= item['index'] < len(self.angles):
            self.angles[item['index']]['project'] = project
        name = Path(self.angles[item['index']]['path']).name if 0 <= item['index'] < len(self.angles) else ''
        # Reconstruction switches to the person take: the take owns the clip,
        # tracking and the motion result, and prepare_person records it in
        # people.json. Discovery and other stages keep running on the model folder.
        person = (MultiAngleWorkspace.angle_batch_person(project)
                  if any(stage not in ('people', 'sam31_people') for stage in item['stages']) else None)
        if person is not None:
            plan['person'] = dict(item=item, project=project)
            self.jobs = [('person', self.angle_person_args(project, person))] + self.jobs
            self.status.setText(f'Angle {plan["index"]} of {len(plan["items"])} · {name}')
            self.refresh_angle_overlays()
            return
        follow = plan['items'][plan['index']] if plan['index'] < len(plan['items']) else None
        jobs = self.angle_stage_jobs(item, project)
        if follow is not None:
            jobs.append(('prepare', follow['prepare']))
            self.status.setText(f'Angle {plan["index"]} of {len(plan["items"])} · {name}')
        self.jobs = jobs + self.jobs
        self.refresh_angle_overlays()

    def angle_person_prepared(self, event):
        """Queue one angle's stages on the take projects its person prep made."""
        plan = getattr(self, '_angle_batch', None)
        if event.get('type') != 'person_prepared' or not plan or not plan.get('person'):
            return False
        pending = plan['person']
        plan['person'] = None
        item = pending['item']
        projects = [Path(path) for path in event.get('projects') or []
                    if (Path(path) / 'project.json').is_file()]
        if not projects:
            projects = [pending['project']]
        if 0 <= item['index'] < len(self.angles):
            self.angles[item['index']]['project'] = projects[0]
        jobs = [job for path in projects for job in self.angle_stage_jobs(item, path)]
        follow = plan['items'][plan['index']] if plan['index'] < len(plan['items']) else None
        if follow is not None:
            jobs.append(('prepare', follow['prepare']))
            name = Path(self.angles[item['index']]['path']).name if 0 <= item['index'] < len(self.angles) else ''
            self.status.setText(f'Angle {plan["index"]} of {len(plan["items"])} · {name}')
        self.jobs = jobs + self.jobs
        self.refresh_angle_overlays()
        return True

    def angle_correction_jobs(self, kind):
        """Correction and export for every selected angle that already has a result."""
        blocks = self.angle_selected_blocks()
        if not getattr(self, '_multi_angle', False) or len(blocks) < 2:
            return None
        from .storage import atomic_json
        options = self.selected_correction_options()
        jobs = []
        for block in blocks:
            project = block.get('project')
            if not project or not (Path(project) / 'project.json').is_file():
                continue
            project = Path(project)
            try:
                state = json.loads((project / 'project.json').read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if state.get('correction') != options:
                state['correction'] = options
                atomic_json(project / 'project.json', state)
            jobs.extend([('correct', ['--project', str(project), '--result', kind]),
                         ('export', ['--project', str(project), '--result', kind])])
        return jobs or None

    def angle_preview_jobs(self, result, force=False):
        """Prepare the display rig for every selected angle's current result."""
        blocks = self.angle_selected_blocks()
        if not getattr(self, '_multi_angle', False) or len(blocks) < 2:
            return None
        jobs = []
        for block in blocks:
            project = block.get('project')
            if not project or not (Path(project) / 'project.json').is_file():
                continue
            if not (Path(project) / f'{result}_joints.npz').is_file():
                continue
            jobs.append(('rig', ['--project', str(project), '--result', result] +
                         (['--force'] if force else [])))
        return jobs or None

    def angle_overlays_toggled(self, enabled):
        """One Overlays switch for every stacked source video."""
        for block in self.angles:
            block['video'].show_observations = bool(enabled)
            block['video'].update()
        if hasattr(self, 'camera_tools'):
            self.camera_tools.sync()

    def angle_video_ready(self, index, info):
        if index >= len(self.angles):
            return
        block = self.angles[index]
        block['info'] = info
        label = f"{Path(block['path']).name} · {info['width']}×{info['height']} · {info['fps']:.2f} fps · {info['duration']:.2f} s"
        block['title'].setText(f"{index + 1} · {Path(block['path']).name}")
        block['title'].setToolTip(tooltip_text(label))
        if index == self._active_angle and not self._angle_switching:
            self.video_ready(info)
            # The session frame rate is known now: map every tile to it.
            self.refresh_angle_overlays()

    def angle_video_failed(self, index, message):
        if index == self._active_angle and not self._angle_switching:
            self.video_failed(message)

    def angle_frame_presented(self, index, number):
        if index == self._active_angle and not self._angle_switching:
            self.present_frame(number)

    def angle_person_selected(self, index, item):
        if index != self._active_angle or item is None or self._angle_switching:
            return
        self.person_selected(item)

    def angle_person_checked(self, index, item):
        """Check/uncheck a person in any angle, not only the active one.

        The People checkboxes are the selection for the shared 3D world: a
        checked angle contributes its current person, whether or not its tile is
        the one Show in 3D currently owns.
        """
        if self._angle_switching or getattr(self, '_people_syncing', False):
            return
        if not 0 <= index < len(self.angles) or item is None:
            return
        ident = item.data(Qt.UserRole)
        if isinstance(ident, str):
            return
        block = self.angles[index]
        block['person_checked'] = None
        if index == self._active_angle:
            self.person_checked(item)
        else:
            project = block.get('project')
            if not project:
                return
            project = Path(project)
            checked = item.checkState() == Qt.Checked
            try:
                from .people_store import load_people, root_for, save_people
                root = project
                state = load_people(project) if (project / 'people.json').is_file() else None
                if state is None:
                    root = root_for(project)
                    state = load_people(root) if (root / 'people.json').is_file() else None
                if state is not None:
                    person = next((p for p in state['people'] if p['id'] == ident), None)
                    if person is not None:
                        person['checked'] = checked
                        save_people(root, state)
                else:
                    from .single_actor import preferences, save_preferences
                    person = preferences(project)
                    person['checked'] = checked
                    save_preferences(project, person)
            except (OSError, ValueError, KeyError):
                self.status.setText('Could not save this angle\'s People selection.')
                return
        self.refresh_angle_overlays()

    def angle_take_selected(self, index, choice):
        if index != self._active_angle or self._angle_switching:
            return
        self.person_take_selected(choice)

    def angle_person_action(self, index, action, ident):
        """Edit one angle's person from that angle's own People tile.

        A colour belongs to the person in that angle: each tile's chooser saves
        in that angle's own people.json/preferences, so the camera bodies can
        be coloured differently. A name decides that angle's export filenames,
        so renaming stays with the tile Show in 3D owns.
        """
        if self._angle_switching or not 0 <= index < len(self.angles):
            return
        if action == 'color':
            self.angle_person_color(index, ident)
            return
        if index != self._active_angle:
            self.status.setText('Show this angle in 3D to rename its people. '
                                'Colours can be changed in every tile.')
            return
        self.rename_person(ident)

    def angle_person_color(self, index, ident):
        """Change one person's display colour from that angle's People list.

        Each tile owns its own person colour, so cam2 and cam3 can show the
        same actor in different colours and their 3D bodies stay distinct.
        """
        if not 0 <= index < len(self.angles):
            return
        block = self.angles[index]
        rows = self.angle_people_rows(block) or []
        row = next((entry for entry in rows if entry[0] == ident), None)
        if row is not None:
            name, color = row[1], row[3]
        elif index == self._active_angle:
            person = self.current_person()
            if person is None:
                return
            name, color = person.get('name') or 'Person 1', person.get('color') or DEFAULT_COLOR
        else:
            return
        chosen = QColorDialog.getColor(QColor(color), self, f'Color | {name}')
        if not chosen.isValid():
            return
        value = chosen.name()
        saved = self.angle_set_person_color(block, ident, value)
        active_saved = False
        if index == self._active_angle:
            people = (self.people_state.get('people')
                      if isinstance(self.people_state, dict) else None)
            panel_has = (any(p.get('id') == ident for p in people)
                         if people is not None
                         else self.people_state is None and ident == 1)
            if panel_has:
                try:
                    self.set_person_color(ident, value)
                    active_saved = True
                except (ValueError, KeyError, OSError, StopIteration):
                    pass
        if not (saved or active_saved):
            self.status.setText("Could not save this angle's person colour.")
            return
        # A ghost's colour depends on both its own colour and the loaded
        # body's colour, so a change on either tile can affect the split.
        for item in self.angles:
            self.sync_angle_overlay_color(item)
            item['video'].update()
        if hasattr(self, 'motion_view'):
            self.motion_view.set_overlay_takes(self.angle_takes())
        self.status.setText(f'Colour saved for {name} in angle {index + 1}.')

    @staticmethod
    def angle_person_state(block):
        """One angle's saved people state, with the folder that owns it."""
        project = block.get('project')
        if not project:
            return None, None
        project = Path(project)
        from .people_store import load_people, root_for
        try:
            if (project / 'people.json').is_file():
                return project, load_people(project)
            root = root_for(project)
            if root is not None and (root / 'people.json').is_file():
                return root, load_people(root)
        except (OSError, ValueError, KeyError):
            return None, None
        # A saved angle usually points at one person's take, whose own project
        # is the single-actor record. The people.json that owns that take is
        # the nearest ancestor carrying one (the model folder), which is where
        # a multi-person colour and name must live.
        folder = block.get('folder')
        try:
            limit = Path(folder).resolve() if folder else None
        except (TypeError, OSError):
            limit = None
        try:
            for parent in list(project.parents)[:6]:
                if limit is not None and not parent.is_relative_to(limit):
                    break
                if (parent / 'people.json').is_file():
                    return parent, load_people(parent)
                if limit is not None and parent == limit:
                    break
        except (OSError, ValueError, KeyError):
            pass
        return project, None

    def angle_set_person_color(self, block, ident, color):
        """Save a colour in the angle's owning people.json or single-actor record."""
        project = block.get('project')
        if not project:
            return False
        root, state = self.angle_person_state(block)
        try:
            if state is not None:
                person = next((p for p in state['people'] if p['id'] == ident), None)
                if person is None:
                    return False
                person['color'] = color
                from .people_store import save_people
                save_people(root, state)
            else:
                from .single_actor import preferences, save_preferences
                project = Path(project)
                person = preferences(project)
                person['color'] = color
                save_preferences(project, person)
        except (OSError, ValueError, KeyError):
            self.status.setText("Could not save this angle's person colour.")
            return False
        people_list = block.get('people_list')
        if people_list is not None:
            blocked = people_list.blockSignals(True)
            try:
                for row in range(people_list.count()):
                    item = people_list.item(row)
                    if item.data(Qt.UserRole) == ident:
                        item.setData(Qt.UserRole + 1, color)
            finally:
                people_list.blockSignals(blocked)
            people_list.viewport().update()
        self.status.setText(f'Colour saved for angle {block["index"] + 1}.')
        return True
