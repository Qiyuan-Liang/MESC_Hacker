"""Local ROI library scaffold; never loads a pattern into the microscope."""
import json
from pathlib import Path
from uuid import uuid4
from PySide6.QtCore import QStandardPaths, QSaveFile, QIODevice
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QTreeWidget, QTreeWidgetItem, QMessageBox, QInputDialog
from .storage import synchronize


class PatternManager(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle('Pattern manager | Local ROI library')
        self.resize(720, 400)
        self.path = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))/'patterns.json'
        layout = QVBoxLayout(self)
        self.tree = QTreeWidget(); self.tree.setHeaderLabels(['Name / ROI', 'X (µm)', 'Y (µm)', 'Z (µm)', 'Frame'])
        layout.addWidget(self.tree)
        buttons = QHBoxLayout(); layout.addLayout(buttons)
        for label, callback in [('Store current Cell Map ROIs', self.store), ('Remove selected set', self.remove)]:
            button = QPushButton(label); button.clicked.connect(callback); buttons.addWidget(button)
        self.entries = []
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if data.get('format') != 'mesc-pattern-library' or data.get('version') != 1:
                raise ValueError('Unsupported pattern library')
            self.entries = data['entries']
        self.refresh()

    def refresh(self):
        self.tree.clear()
        for entry in self.entries:
            parent = QTreeWidgetItem([entry['name'], '', '', '', entry['frame']]); self.tree.addTopLevelItem(parent)
            for cell in entry['project']['cells']:
                values = [cell.get('physical_'+axis) for axis in ('x', 'y', 'z')]
                QTreeWidgetItem(parent, [cell['label'] or cell['cell_id'], *['—' if v is None else f'{v:.3f}' for v in values], entry['frame']])
        self.tree.resizeColumnToContents(0)

    def persist(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = QSaveFile(str(self.path))
        if not stream.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(stream.errorString())
        data = json.dumps(dict(format='mesc-pattern-library', version=1, entries=self.entries), allow_nan=False).encode()
        if stream.write(data) != len(data) or not stream.commit():
            raise OSError(stream.errorString())

    def store(self):
        windows = [w for w in self.owner.cell_map_windows if w.isVisible() and w.stack]
        if not windows:
            QMessageBox.information(self, 'Open Cell Map', 'Open a stack in Cell Map and register ROIs first.'); return
        choices = [f'{i+1}: {w.project.image_path}' for i, w in enumerate(windows)]
        choice, ok = QInputDialog.getItem(self, 'Choose Cell Map', 'ROI source', choices, len(choices)-1, False)
        if not ok:return
        project = windows[choices.index(choice)].project
        synchronize(project)
        name, ok = QInputDialog.getText(self, 'Store ROI set', 'Name')
        if not ok or not name.strip():return
        self.entries.append(dict(id=uuid4().hex, name=name.strip(), kind='roi_set',
            frame=project.image_metadata.get('coordinate_frame', 'TIFF pixels'), project=project.to_dict()))
        try:self.persist()
        except Exception as exc: self.entries.pop(); QMessageBox.warning(self, 'Cannot save library', str(exc))
        self.refresh()

    def remove(self):
        item = self.tree.currentItem()
        if item is None:return
        while item.parent():item = item.parent()
        index = self.tree.indexOfTopLevelItem(item)
        entry = self.entries.pop(index)
        try:self.persist()
        except Exception as exc:self.entries.insert(index,entry); QMessageBox.warning(self, 'Cannot save library', str(exc))
        self.refresh()
