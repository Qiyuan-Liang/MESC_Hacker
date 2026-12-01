"""Small integration hook; volume work uses the viewer worker queue."""
from PySide6.QtWidgets import QPushButton, QMessageBox
from .source import read_volume


def install(owner):
    owner.cell_map_windows = []
    owner.cell_map_loading = False
    button = QPushButton('Cell Map'); owner.cell_map_button = button
    top = owner.centralWidget().layout().itemAt(0).layout()
    top.insertWidget(top.indexOf(owner.match_fov_button), button)

    def show(stack=None, metadata=None, title=None, plane=None):
        from .window import CellMapWindow
        window = CellMapWindow(owner)
        if stack is not None:window.set_volume(stack, metadata, title, initial_plane=plane)
        owner.cell_map_windows.append(window)
        window.show(); window.raise_()

    def open_selected():
        selected = owner.selected_units()
        if len(selected) != 1 or selected[0].method != 2:
            QMessageBox.information(owner, 'Select a Z stack', 'Select one completed Z-stack recording, then click Cell Map. To open a TIFF or saved Cell Map, use Tools → Cell Map.'); return
        if owner.cell_map_loading or owner.workers or owner.probe_worker or owner.femto_worker:
            owner.status.setText('Wait for the current data transfer to finish.'); return
        if owner.matching_dialog and (owner.matching_dialog.job or getattr(owner.matching_dialog, 'releasing_owner', False)):
            owner.status.setText('Wait for Match FOV to finish.'); return
        unit = selected[0]
        plane = owner.frame_number.value()-1 if owner.current_unit and owner.unit_key(owner.current_unit)==owner.unit_key(unit) else 0
        owner.cell_map_loading = True; button.setEnabled(False)
        owner.busy('Loading Cell Map volume…')
        def receive(result):show(*result, plane=plane)
        worker = owner.start_worker(lambda cancel, progress:read_volume(unit, owner.repository, cancel, progress), receive, autostart=False)
        def done():
            owner.cell_map_loading = False; button.setEnabled(True); owner.finish_busy()
        worker.gui_callbacks.finished_callbacks.append(done)
        owner.pool.start(worker)

    button.clicked.connect(open_selected)
    tools = owner.tools_menu
    tools.addAction('Cell Map…', lambda:show())
    def manager():
        from .manager import PatternManager
        try:
            if getattr(owner, 'pattern_manager', None) is None:owner.pattern_manager = PatternManager(owner)
            owner.pattern_manager.show(); owner.pattern_manager.raise_()
        except Exception as exc:QMessageBox.warning(owner, 'Cannot open pattern manager', str(exc))
    tools.addAction('Pattern manager…', manager)
