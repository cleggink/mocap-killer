"""File-menu project saving, with the bulk I/O isolated in a worker."""
import tempfile
from pathlib import Path
from PySide6.QtWidgets import QFileDialog
from .project_storage import storage_root, manifest
from .storage import atomic_json


class ProjectSaving:
    def save_project_as(self):
        if self.busy or self.mamma_pending or self.video_path is None:
            return
        if self.contact_saving:
            self.status.setText('Wait for contact-lock timing to finish saving before saving a project copy.')
            return
        if not self.flush_foot_contacts():
            return
        if any(info.get('unsaved') for info in self.contact_tracks.values()):
            self.status.setText('Save the contact timing successfully before saving a project copy.')
            return
        if getattr(self, '_multi_angle', False) and len(getattr(self, 'angles', [])) > 1:
            return self.save_angles_as()
        root = self.workspace_root or ((storage_root(self.project) or self.people_root or self.project) if self.project else None)
        suggested = root.parent / (root.name + ' Copy') if root else self.video_path.with_suffix('')
        name, _ = QFileDialog.getSaveFileName(self, 'Save Project As — New Folder', str(suggested),
                                              'Project folder (*)', options=QFileDialog.DontConfirmOverwrite)
        if name:
            self.submit_project_save(Path(name))

    @staticmethod
    def angle_folder_name(name, used):
        """A portable folder name for one saved angle, unique inside the session."""
        clean = ''.join(character if character.isalnum() or character in ' -_.' else '_'
                        for character in str(name)).strip(' .') or 'angle'
        candidate, number = clean, 2
        while candidate.lower() in used:
            candidate = f'{clean} {number}'
            number += 1
        used.add(candidate.lower())
        return candidate

    def save_angles_as(self):
        """Save every opened angle's project into one new folder."""
        if self.busy or self.mamma_pending or self.video_path is None:
            return False
        if self.contact_saving:
            self.status.setText('Wait for contact-lock timing to finish saving before saving the angle projects.')
            return False
        if not self.flush_foot_contacts():
            return False
        if any(info.get('unsaved') for info in self.contact_tracks.values()):
            self.status.setText('Save the contact timing successfully before saving the angle projects.')
            return False
        self.remember_angle()
        root = self.workspace_root or ((storage_root(self.project) or self.people_root or self.project) if self.project else None)
        suggested = root.parent / (root.name + ' Angles') if root else self.video_path.with_suffix('')
        name, _ = QFileDialog.getSaveFileName(self, 'Save Angle Projects — New Folder', str(suggested),
                                              'Project folder (*)', options=QFileDialog.DontConfirmOverwrite)
        if name:
            return self.submit_angle_save(Path(name))
        return False

    def _angle_save_items(self, target):
        """One save request per opened angle, all under the chosen folder."""
        from .project_workspace import read as read_workspace
        from .project_storage import storage_root
        items, used = [], set()
        for block in self.angles:
            index = block['index']
            project = block.get('project')
            source = active = None
            model = self.model_choice.currentData()
            view = None
            pipeline = {}
            fps = (block.get('info') or {}).get('fps', 30.)
            frame, trim, extra = 0, None, {}
            if project:
                project = Path(project)
                try:
                    root = storage_root(project)
                except (OSError, ValueError):
                    root = None
                if root is None:
                    source, active = str(project), str(project)
                else:
                    source, active = str(root), str(project)
                try:
                    state = read_workspace(Path(source))
                    model = state.get('active_model', model)
                    view = (state.get('models', {}).get(model, {}) or {}).get('view', state.get('view'))
                except (OSError, ValueError, KeyError):
                    try:
                        model = manifest(project).get('pipeline', {}).get('model', model)
                    except (OSError, ValueError):
                        pass
            if index == self._active_angle and self.project is not None:
                # The tile being edited has live settings the copied files do
                # not carry yet: keep its view, trim and pipeline selection.
                view = self.workspace_view()
                frame, trim = self.slider.value(), [self.slider.clip_in, self.slider.clip_out]
                pipeline = {'result': self.selected_result()}
                try:
                    model = manifest(self.project).get('pipeline', {}).get('model', model)
                except (OSError, ValueError):
                    pass
                extra = dict(workspace_settings=self.workspace_settings(),
                             correction=self.selected_correction_options(),
                             flow_options=self.selected_flow_options(),
                             exmr_options={'static_camera': self.exmr_camera.currentData(),
                                           'smoothing': 'global' if self.exmr_smoothing.isChecked() else 'none'})
            items.append(dict(block=index, source=source, active=active,
                              video=str(block['path']),
                              target=str(target / self.angle_folder_name(Path(block['path']).stem, used)),
                              model=model, pipeline=pipeline, view=view, fps=fps,
                              frame=frame, trim=trim, **extra))
        return items

    def submit_angle_save(self, target):
        """Queue one project copy per angle inside the chosen new folder."""
        if self.busy or self.mamma_pending:
            return False
        if self.contact_saving:
            self.status.setText('Wait for contact-lock timing to finish saving before saving the angle projects.')
            return False
        if not self.flush_foot_contacts():
            return False
        if any(info.get('unsaved') for info in self.contact_tracks.values()):
            self.status.setText('Save the contact timing successfully before saving the angle projects.')
            return False
        self.remember_angle()
        target = Path(target).resolve()
        if target.exists():
            self.status.setText('Choose a new folder name. Existing folders are never overwritten.')
            return False
        if not target.parent.is_dir():
            self.status.setText('Choose an existing location for the saved angle projects.')
            return False
        try:
            items = self._angle_save_items(target)
        except (OSError, ValueError) as error:
            self.status.setText('Cannot save angle projects: ' + str(error))
            return False
        if not items:
            return False
        try:
            # Each angle is saved as its own validated child folder, so the
            # session folder has to exist before the first copy starts.
            target.mkdir()
            self.stop_playback()
            view = self.motion_view
            self._project_save_view = {key: getattr(view, key).copy() if hasattr(getattr(view, key), 'copy') else getattr(view, key)
                for key in ('yaw', 'pitch', 'distance', 'pan', 'scene_center')}
            self._project_save_temp = tempfile.TemporaryDirectory(prefix='rgbmocap-save-')
            self._angle_save_plan = dict(target=target, index=0, items=items, saved=[])
            self._project_saved_root = None
            self._project_saved_project = None
            return self._start_angle_save()
        except (OSError, ValueError) as error:
            self.status.setText('Cannot save angle projects: ' + str(error))
            self._angle_save_plan = None
            self.cleanup_project_save()
            return False

    def _start_angle_save(self):
        plan = getattr(self, '_angle_save_plan', None)
        if not plan:
            return False
        if plan['index'] >= len(plan['items']):
            self._finish_angle_saves()
            return True
        item = plan['items'][plan['index']]
        if self._project_save_temp is None:
            self._project_save_temp = tempfile.TemporaryDirectory(prefix='rgbmocap-save-')
        request = Path(self._project_save_temp.name) / f'angle-{plan["index"]}.json'
        payload = dict(source=item['source'], active=item['active'], video=item['video'],
                       target=item['target'], model=item['model'], pipeline=item['pipeline'],
                       preview_fps=item['fps'], workspace_view=item['view'],
                       frame=item['frame'], trim=item['trim'])
        for key in ('workspace_settings', 'correction', 'flow_options', 'exmr_options'):
            if item.get(key) is not None:
                payload[key] = item[key]
        atomic_json(request, payload)
        self._project_save_request = request
        self._project_saved_root = None
        self._project_saved_project = None
        self.start_jobs([('save_project', ['--request', str(request)])])
        self.status.setText(f'Saving angle {plan["index"] + 1} of {len(plan["items"])} · '
                            f'{Path(item["video"]).name}')
        self.task_info.setText(self.status.text())
        return True

    def _finish_angle_save(self, plan):
        root = getattr(self, '_project_saved_root', None)
        project = getattr(self, '_project_saved_project', None)
        if root is None or self.failed or self.cancelled:
            target = Path(plan['target'])
            self._angle_save_plan = None
            self.cleanup_project_save()
            if not self.failed:
                self.status.setText('Angle project save stopped. The opened projects were kept.')
            try:
                if target.exists() and not any(target.iterdir()):
                    target.rmdir()
            except OSError:
                pass
            self.update_readiness()
            return
        plan['saved'].append((plan['items'][plan['index']], Path(project or root), Path(root)))
        plan['index'] += 1
        self._project_save_request = None
        self._project_saved_root = None
        self._project_saved_project = None
        if plan['index'] < len(plan['items']):
            self._angle_save_plan = plan
            self._start_angle_save()
            return
        self._finish_angle_saves()

    def _finish_angle_saves(self):
        plan = getattr(self, '_angle_save_plan', None)
        self._angle_save_plan = None
        if not plan:
            self.cleanup_project_save()
            return
        target = Path(plan['target'])
        entries = []
        active_project = None
        for item, project, root in plan['saved']:
            entries.append(dict(index=item['block'], video=item['video'],
                                folder=root.relative_to(target).as_posix(),
                                project=Path(project).relative_to(target).as_posix()))
            block = self.angles[item['block']]
            block['project'] = project
            block['camera'] = None
            for key in ('camera_key', 'camera_pending', 'joints_key', 'mesh_key'):
                block[key] = None
            if item['block'] == self._active_angle:
                active_project = project
        document = dict(version=1, kind='multi_angle', name=target.name,
                        active=self._active_angle, angles=entries)
        # The folder's project.json is the session: opening it rebuilds every
        # tile. angles.json remains for folders saved before that manifest.
        atomic_json(target / 'project.json', document)
        atomic_json(target / 'angles.json', document)
        self.cancelled = False
        active_loaded = False
        if active_project is not None and (active_project / 'project.json').is_file():
            active_loaded = bool(self.load_project(active_project))
            for key, value in self._project_save_view.items():
                setattr(self.motion_view, key, value)
            self.motion_view.auto_fit = False
            self.motion_view.update()
            if active_loaded and self.project is not None and 0 <= self._active_angle < len(self.angles):
                self.angles[self._active_angle]['project'] = self.project
        if active_loaded and self.project is not None:
            self.remember_angle()
        self.refresh_angle_overlays()
        self.status.setText(f'Saved {len(entries)} angle projects to {target}. '
                            'Continuing in the saved copies.')
        self.task_info.setText(self.task_info.text().replace('Stopped', 'Done', 1))
        self.progress.setRange(0, 100)
        self.progress.setValue(100)
        self.cleanup_project_save()
        self.update_readiness()

    def submit_project_save(self, target):
        if self.busy or self.mamma_pending or self.video_path is None:
            return False
        if self.contact_saving:
            self.status.setText('Wait for contact-lock timing to finish saving before saving a project copy.')
            return False
        if not self.flush_foot_contacts():
            return False
        if any(info.get('unsaved') for info in self.contact_tracks.values()):
            self.status.setText('Save the contact timing successfully before saving a project copy.')
            return False
        try:
            from .project_save import validate_destination
            root = self.workspace_root or ((storage_root(self.project) or self.people_root or self.project) if self.project else None)
            target = validate_destination(root, target)
            self.stop_playback()
            view = self.motion_view
            self._project_save_view = {key: getattr(view, key).copy() if hasattr(getattr(view, key), 'copy') else getattr(view, key)
                for key in ('yaw', 'pitch', 'distance', 'pan', 'scene_center')}
            self._project_save_temp = tempfile.TemporaryDirectory(prefix='rgbmocap-save-')
            request = Path(self._project_save_temp.name) / 'save.json'
            pipeline = {'result': self.selected_result()}
            # A loaded project's model identity belongs to its inference, even
            # when the user has selected another model for a future run.
            pipeline['model'] = manifest(self.project).get('pipeline', {}).get('model', 'gvhmr') if self.project else self.model_choice.currentData()
            atomic_json(request, dict(source=str(root) if root else None,
                active=str(self.project) if self.project else None, video=str(self.video_path), target=str(target),
                model=self.model_choice.currentData(), pipeline=pipeline,
                preview_fps=self.info['fps'],
                workspace_view=self.workspace_view(),
                workspace_settings=self.workspace_settings(),
                mamma_inputs=self.mamma_inputs,
                mamma_active_camera=self.mamma_active_camera,
                flow_options=self.selected_flow_options(),
                exmr_options={'static_camera':self.exmr_camera.currentData(),'smoothing':'global' if self.exmr_smoothing.isChecked() else 'none'},
                correction=self.selected_correction_options(), frame=self.slider.value(),
                trim=[self.slider.clip_in, self.slider.clip_out]))
            self._project_save_request = request
            self._project_saved_root = None
            self.start_jobs([('save_project', ['--request', str(request)])])
            return True
        except (OSError, ValueError) as error:
            self.status.setText('Cannot save project: ' + str(error))
            self.cleanup_project_save()
            return False

    def finish_project_save(self):
        plan = getattr(self, '_angle_save_plan', None)
        if plan is not None:
            self._finish_angle_save(plan)
            return
        root = getattr(self, '_project_saved_root', None)
        if root is not None:
            # A successful atomic commit wins over a last-millisecond Cancel.
            self.cancelled = False
            self.load_project(root)
            for key, value in self._project_save_view.items():
                setattr(self.motion_view, key, value)
            self.motion_view.auto_fit = False
            self.motion_view.update()
            self.status.setText('Project saved: ' + str(root))
            self.task_info.setText(self.task_info.text().replace('Stopped','Done',1))
            self.progress.setRange(0,100);self.progress.setValue(100)
        elif not self.failed:
            self.status.setText('Project save cancelled. The current project was kept.')
        self.cleanup_project_save()
        self.update_readiness()

    def cleanup_project_save(self):
        self._angle_save_plan = None
        temporary = getattr(self, '_project_save_temp', None)
        if temporary is not None:
            temporary.cleanup()
        self._project_save_temp = None
        self._project_save_request = None
