# Mandatory: Do not modify ANY existing MES program, code, or installation file.
import numpy as np
from PySide6.QtCore import QPointF, QSettings
from PySide6.QtWidgets import QMessageBox

from mesc_reader_app.reader import index_file, load_unit
from mesc_reader_app.trace_view import TraceDialog
from mesc_reader_app.window import MainWindow
from test_trial_metadata_motion import add_motion_curves


def test_editing_gate_including_context_menu_and_pending_save(qtbot, fixture_file, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.StandardButton.Yes)
    window = MainWindow()
    window.settings = QSettings(str(tmp_path/'editing.ini'), QSettings.Format.IniFormat)
    qtbot.addWidget(window)
    window.show()
    window.open_file(fixture_file)
    qtbot.waitUntil(lambda: window.current_unit is not None and bool(window.images), timeout=10000)
    item = window.items['/MSession_0/MUnit_2']
    original = item.text(1)
    item.setText(1, 'Not allowed')
    assert item.text(1) == original and not window.pending_comments
    menu = window.create_source_menu(fixture_file)
    actions = [(a.text(), a.isEnabled()) for a in menu.actions()]
    assert ('Delete selected trials…', False) in actions
    window.edit_comments.setChecked(True)
    menu = window.create_source_menu(fixture_file)
    actions = [(a.text(), a.isEnabled()) for a in menu.actions()]
    assert ('Delete selected trials…', True) in actions
    item.setText(1, 'Allowed edit')
    assert window.pending_comments
    window.edit_comments.setChecked(False)
    monkeypatch.setattr(QMessageBox, 'warning', lambda *a: (_ for _ in ()).throw(AssertionError('Disabled write confirmation')))
    window.confirm_save_comments()
    window.confirm_delete_trials()
    assert window.comment_worker is None and window.delete_worker is None
    assert not window.save_comments_button.isVisible()
    window.pending_comments.clear()
    window.close()


def test_only_available_views_are_listed(qtbot, fixture_file):
    unit = load_unit(index_file(fixture_file)[0])
    dialog = TraceDialog(unit)
    qtbot.addWidget(dialog)
    assert [dialog.view_mode.itemData(i) for i in range(dialog.view_mode.count())] == ['roi']
    dialog.close()


def test_tall_viewer_stretches_roi_list_and_preserves_time_alignment(qtbot, fixture_file):
    add_motion_curves(fixture_file)
    unit = load_unit(index_file(fixture_file)[0])
    dialog = TraceDialog(unit)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.view_mode.setCurrentIndex(dialog.view_mode.findData('both'))
    qtbot.waitUntil(lambda: len(dialog.motion_plot_curves) == 3 and not dialog.workers, timeout=10000)
    qtbot.wait(80)
    axis_height = dialog.motion_axis_widget.height()
    channel_height = dialog.channel_widget.height()
    roi_height = dialog.roi_list.height()
    dialog.resize(dialog.width()+200, dialog.height()+400)
    qtbot.wait(100)
    assert dialog.roi_list.height() > roi_height+250
    assert abs(dialog.motion_axis_widget.height()-axis_height) <= 1
    assert abs(dialog.channel_widget.height()-channel_height) <= 1
    label = dialog.motion_axis_label
    row = dialog.motion_axis_widget
    assert abs(label.geometry().center().y()-row.geometry().center().y()) <= 2
    # Deliberately different Y tick widths must not shift either X origin.
    dialog.graph.setYRange(-100000, 100000)
    dialog.motion_graph.setYRange(-.001, .001)
    qtbot.wait(80)
    np.testing.assert_allclose(dialog.graph.viewRange()[0], dialog.motion_graph.viewRange()[0], atol=1e-9)
    for x in dialog.graph.viewRange()[0]:
        positions = []
        for plot in (dialog.graph, dialog.motion_graph):
            scene = plot.plotItem.vb.mapViewToScene(QPointF(x, 0))
            positions.append(plot.viewport().mapToGlobal(plot.mapFromScene(scene)).x())
        assert abs(positions[0]-positions[1]) <= 1
    dialog.close()
