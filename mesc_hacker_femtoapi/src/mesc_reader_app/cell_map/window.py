"""Original cell_dict editor with portable project persistence and MES frame."""
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import re
import uuid
from PySide6 import QtCore, QtWidgets
from .vendor.app import MainWindow
from .vendor.models import Project
from .storage import save_bundle, load_bundle, synchronize
from .line_editor import LineEditingMixin


class CellMapWindow(LineEditingMixin,MainWindow):
    def __init__(self,owner=None):
        self.mesc_owner=owner;self.cell_match_record=None;self.match_dialog=None;self.mes_export_busy=False
        self.volume_token=uuid.uuid4().hex
        super().__init__()
        self.setWindowTitle('MESC Hacker | Cell Map')
        self.setStyleSheet(__import__(__package__+'.vendor.app', fromlist=['APP_STYLESHEET']).APP_STYLESHEET)

    def set_volume(self, stack, metadata, title, project=None, initial_plane=None):
        if self.match_dialog and self.match_dialog.job:raise ValueError('Finish Cell Map Match FOV before replacing its volume.')
        self.cell_match_record=None;self.volume_token=uuid.uuid4().hex
        if self.stack:
            self.stack.close()
        self.stack = stack
        self.project = project or Project.new(title, metadata)
        self.project_path = None
        self._saved_project_state = None
        self.undo_stack.clear()
        self._reset_stack_navigation(); self._initialize_channels()
        self.apply_display_orientation()
        if initial_plane is not None:
            self.z_spin.setValue(max(0, min(int(initial_plane), stack.size_z-1)))
        self.stack_label.setText(f'{title}\n{stack.size_c} channels, {stack.size_z} Z planes\n{stack.size_x} × {stack.size_y}')
        self.refresh_all(); self.resize_for_stack()
        QtCore.QTimer.singleShot(0, self.viewer.fit_image)
        self.update_mes_actions()

    def _project_panel(self):
        panel=super()._project_panel();layout=panel.layout();row=QtWidgets.QHBoxLayout()
        self.match_fov_button=QtWidgets.QPushButton('Match FOV');self.export_mes_button=QtWidgets.QPushButton('Export to MES')
        self.match_fov_button.clicked.connect(self.match_cell_map);self.export_mes_button.clicked.connect(self.export_cells_to_mes)
        row.addWidget(self.match_fov_button);row.addWidget(self.export_mes_button);layout.insertLayout(2,row)
        self.match_label=QtWidgets.QLabel('Match a Cell Map plane before exporting to MES.');self.match_label.setWordWrap(True)
        layout.addWidget(self.match_label);self.update_mes_actions();return panel

    def match_cell_map(self):
        from .mes_actions import match_fov
        match_fov(self)

    def export_cells_to_mes(self):
        from .mes_actions import export_to_mes
        export_to_mes(self)

    def update_mes_actions(self):
        if not hasattr(self,'export_mes_button'):return
        ready=bool(getattr(self,'stack',None) is not None and 'pixel_to_absolute_um' in self.project.image_metadata
                   and self.mesc_owner is not None and not self.mesc_owner.viewer_only and not self.mes_export_busy)
        self.match_fov_button.setEnabled(ready)
        self.match_fov_button.setToolTip('Match the currently selected Cell Map plane; the transform applies to every cell.' if ready else
                                       'Requires a calibrated MES stack and the main app in control mode.')
        self.export_mes_button.setEnabled(bool(ready and self.cell_match_record))
        self.export_mes_button.setToolTip('Export checked groups as Line guides or Chessboard centers, using this Cell Map match and an existing MES sampling profile.')
        if self.cell_match_record:
            delta=[self.cell_match_record['matrix'][i][3] for i in range(3)]
            self.match_label.setText('Matched · ΔXYZ '+', '.join(f'{v:+.2f}' for v in delta)+' µm')
        else:self.match_label.setText('Match a Cell Map plane before exporting to MES.')

    def open_image(self, path):
        if self.match_dialog and self.match_dialog.job:raise ValueError('Finish Cell Map Match FOV before opening another image.')
        self.cell_match_record=None;self.volume_token=uuid.uuid4().hex
        super().open_image(path)
        self.project_path = None
        self.project.image_metadata['coordinate_frame'] = 'TIFF pixel/plane coordinates; no MES absolute origin'
        self.apply_display_orientation()
        self.update_mes_actions()

    def apply_display_orientation(self):
        metadata = self.project.image_metadata
        # Flips affect the view only: stored pixels, markers and absolute affine
        # stay in the same raw image frame. Older MES projects lacked these flags.
        is_mes = 'pixel_to_absolute_um' in metadata
        self.viewer.view.invertX(bool(metadata.get('display_invert_x', False)))
        self.viewer.view.invertY(bool(metadata.get('display_invert_y', not is_mes)))

    def refresh_cell_table(self):
        synchronize(self.project)
        super().refresh_cell_table()

    def move_cell_to(self, cell_id, x, y):
        cell = next((c for c in self.project.cells if c.cell_id == cell_id), None)
        if cell is not None and cell.roi_kind=='line':return self.move_line_center(cell,x,y)
        if cell is not None:cell.z_position = None
        super().move_cell_to(cell_id, x, y)

    def choose_project(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, 'Open Cell Map', '', 'Cell Map (*.cellmap);;Legacy Cell Map (*.json)')
        if path:
            try:
                self.load_project(Path(path))
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Cannot open Cell Map', str(exc))

    def load_project(self, path):
        if Path(path).suffix.lower() == '.json':
            super().load_project(path)
            self.project_path = None
            self._saved_project_state = None
            self.apply_display_orientation()
            return
        stack, project = load_bundle(path)
        self.set_volume(stack, project.image_metadata, Path(path).name, project)
        self.project_path = Path(path)
        self._saved_project_state = deepcopy(project.to_dict())

    def save_project(self):
        if self.stack is None:
            return False
        if self.project_path is None:
            return self.save_project_as()
        try:
            save_bundle(self.project_path, self.stack, self.project)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, 'Cannot save Cell Map', str(exc))
            return False
        self._saved_project_state = deepcopy(self.project.to_dict())
        self.statusBar().showMessage(f'Saved image and ROIs: {self.project_path}')
        return True

    def save_project_as(self):
        if self.stack is None:
            return False
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, 'Save image and ROIs', str(self.project_path or self.default_project_filename()), 'Cell Map (*.cellmap)')
        if not path:
            return False
        previous = self.project_path
        self.project_path = Path(path) if path.lower().endswith('.cellmap') else Path(path+'.cellmap')
        saved = self.save_project()
        if not saved:self.project_path = previous
        return saved

    def default_project_filename(self):
        metadata = self.project.image_metadata
        recording = metadata.get('recording_name') or Path(self.project.image_path.replace('\\','/')).stem or 'recording'
        comment = metadata.get('recording_comment', '')
        parts = [re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(value)).strip().strip('.') for value in (recording, comment)]
        stem = '_'.join(part for part in parts if part)[:180].rstrip(' .') or 'recording'
        if stem.upper().split('.')[0] in {'CON','PRN','AUX','NUL',*[f'COM{n}' for n in range(1,10)],*[f'LPT{n}' for n in range(1,10)]}:
            stem = 'recording_'+stem
        return stem+'.cellmap'

    def closeEvent(self, event):
        if self.mes_export_busy:
            self.statusBar().showMessage('Wait for the MES configuration readback before closing.');event.ignore();return
        if self.match_dialog and not self.match_dialog.close():event.ignore();return
        if self.stack and self.project.to_dict() != self._saved_project_state:
            answer = QtWidgets.QMessageBox.question(self, 'Unsaved Cell Map', 'Save the image and ROIs before closing?',
                QtWidgets.QMessageBox.StandardButton.Save | QtWidgets.QMessageBox.StandardButton.Discard | QtWidgets.QMessageBox.StandardButton.Cancel)
            if answer == QtWidgets.QMessageBox.StandardButton.Cancel or (answer == QtWidgets.QMessageBox.StandardButton.Save and not self.save_project()):
                event.ignore(); return
        if self.stack:
            self.stack.close()
        event.accept()
