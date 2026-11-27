"""Options for exporting the fused consensus body."""
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout)


class FusedExportDialog(QDialog):
    """Choose the folder and which fused outputs to write."""

    def __init__(self, parent, folder):
        super().__init__(parent)
        self.setWindowTitle('Export Fused Body')
        self.setMinimumWidth(640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        form = QFormLayout()
        row = QHBoxLayout()
        self.folder = QLineEdit(str(folder))
        browse = QPushButton('Browse...')
        browse.clicked.connect(self.browse)
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        form.addRow('Folder', row)
        layout.addLayout(form)

        self.bvh = QCheckBox('Skeleton animation  (.bvh)')
        self.bvh.setChecked(True)
        self.bvh.setToolTip('Write the fused skeleton and its animation as a normal BVH. '
                            'The fused bone lengths come from the reference angle.')
        layout.addWidget(self.bvh)

        self.mesh = QCheckBox('Animated mesh  (.npz, large)')
        self.mesh.setToolTip('Write every frame\'s fused surface (vertices, faces and joints) '
                             'to a compressed NumPy file for Blender or Python. This is much '
                             'larger than the BVH and can take a while.')
        layout.addWidget(self.mesh)

        self.save_edits = QCheckBox('Save fuse pull edits to the pose-edit record')
        self.save_edits.setChecked(True)
        self.save_edits.setToolTip('Write the pull table into the active result\'s '
                                    '_pose_edit.json before exporting, so reopening the '
                                    'angles restores the same fuse.')
        layout.addWidget(self.save_edits)

        note = QLabel('The export is the displayed consensus body, not either source angle. '
                      'The angle takes and their motion files are not changed. '
                      'An animated mesh is written per person when every checked angle has '
                      'a mesh preview.')
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Save).setText('Export')
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.bvh.toggled.connect(self.validate)
        self.mesh.toggled.connect(self.validate)
        self.folder.textChanged.connect(self.validate)
        self.validate()

    def browse(self):
        chosen = QFileDialog.getExistingDirectory(
            self, 'Export Fused Body Folder', self.folder.text().strip())
        if chosen:
            self.folder.setText(chosen)

    def validate(self):
        enabled = bool(self.folder.text().strip()) and (self.bvh.isChecked() or self.mesh.isChecked())
        self.buttons.button(QDialogButtonBox.Save).setEnabled(enabled)

    def accept(self):
        if not self.folder.text().strip():
            return
        if not (self.bvh.isChecked() or self.mesh.isChecked()):
            return
        super().accept()

    def options(self):
        return dict(folder=Path(self.folder.text().strip()).expanduser(),
                    bvh=self.bvh.isChecked(), mesh=self.mesh.isChecked(),
                    save_edits=self.save_edits.isChecked())
