# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from PySide6.QtCore import Qt
from mesc_reader_app.window import MainWindow, ExportDialog


def test_gui_load_preview_multiselect_trace(qtbot,fixture_file,monkeypatch,tmp_path):
    from PySide6.QtCore import QSettings
    w=MainWindow(); qtbot.addWidget(w); w.show()
    w.settings = QSettings(str(tmp_path/'main.ini'), QSettings.Format.IniFormat)
    assert w.windowTitle() == 'MESC Hacker 1.2.22'
    assert 'MESC Hacker' not in [label.text() for label in w.findChildren(__import__('PySide6.QtWidgets',fromlist=['QLabel']).QLabel)]
    assert w.main_splitter.count() == 2
    assert w.details_splitter.orientation() == Qt.Orientation.Vertical
    assert w.details_splitter.count() == 2
    w.open_file(fixture_file)
    qtbot.waitUntil(lambda: w.current_unit is not None and bool(w.images),timeout=20000)
    assert w.current_unit.unit==2
    assert not w.edit_comments.isChecked()
    assert 'Channels' not in [w.tree.headerItem().text(i) for i in range(w.tree.columnCount())]
    assert not w.plot.getAxis('bottom').isVisible()
    assert not w.plot.getAxis('left').isVisible()
    assert w.canvas.height() >= 230
    assert not w.preview_hint.isVisible()
    w.fit_image()
    bounds = w.plot.vb.viewRect()
    height, width = w.image_item.image.shape[:2]
    assert max(width / bounds.width(), height / bounds.height()) > .9
    assert len(w.overlays)>=2
    import numpy as np
    original_images=w.images
    w.images={'UG':np.arange(400,dtype=float).reshape(20,20)}
    w.contrast.setValue(0)
    low=w.image_item.image.copy()
    w.contrast.setValue(100)
    assert w.image_item.image[10,10,1] > low[10,10,1]
    w.images=original_images
    w.contrast.setValue(5)
    item = w.items['/MSession_0/MUnit_2']
    w.edit_comments.setChecked(True)
    w.tree.editItem(item,1)
    from PySide6.QtWidgets import QLineEdit
    editor=w.tree.findChild(QLineEdit)
    assert editor is not None
    assert editor.width() > w.tree.columnWidth(1)
    assert editor.height() >= editor.fontMetrics().height()+8
    qtbot.keyClick(editor,Qt.Key.Key_Escape)
    item.setText(1, 'Edited comment')
    assert w.pending_comments[w.unit_key(item.data(0,Qt.ItemDataRole.UserRole))] == 'Edited comment'
    assert w.current_unit.comment == 'Edited comment'
    import h5py
    with h5py.File(fixture_file,'r') as f:
        assert f['MSession_0/MUnit_2'].attrs['Comment'] == 'A:test'
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox,'warning',lambda *args: QMessageBox.StandardButton.Cancel)
    w.confirm_save_comments()
    assert w.pending_comments
    monkeypatch.setattr(QMessageBox,'warning',lambda *args: QMessageBox.StandardButton.Save)
    w.confirm_save_comments()
    qtbot.waitUntil(lambda: w.comment_worker is None and not w.pending_comments,timeout=10000)
    with h5py.File(fixture_file,'r') as f:
        assert f['MSession_0/MUnit_2'].attrs['Comment'] == 'Edited comment'
    assert not fixture_file.with_name('small.comments-backup.mesc').exists()
    w.edit_comments.setChecked(False)
    assert not w.save_comments_button.isVisible()
    w.meta_search.setText('ConversionLinearOffset')
    assert w.meta_tree.topLevelItemCount()>0
    w.show_background.setChecked(True)
    bg=w.items['/MSession_1/MUnit_0']
    bg.setSelected(True)
    assert len(w.selected_units())==2
    w.open_trace()
    dialog=w.trace_dialogs[-1]
    qtbot.waitUntil(lambda: dialog.data is not None,timeout=10000)
    assert dialog.roi_list.y()+dialog.roi_list.height() <= dialog.slider.y()
    assert dialog.slider.y()+dialog.slider.height() <= dialog.window.y()
    assert dialog.slider.width() < dialog.graph.width()
    assert dialog.channels['UG'].isChecked() and not dialog.channels['UR'].isChecked()
    assert len(dialog.roi_list.selectedItems()) == 1
    first_curve=dialog.curves[('UG',0)]
    dialog.plot()
    assert dialog.curves[('UG',0)] is first_curve
    assert not (dialog.roi_list.item(0).flags() & Qt.ItemFlag.ItemIsUserCheckable)
    dialog.roi_list.item(1).setSelected(True)
    assert len(dialog.curves) == 2
    assert len({curve.opts['pen'].color().name() for curve in dialog.curves.values()}) == 2
    qtbot.mouseClick(dialog.roi_list.viewport(),Qt.MouseButton.LeftButton,pos=dialog.roi_list.visualItemRect(dialog.roi_list.item(1)).center())
    assert len(dialog.curves) == 1
    dialog.slider.setValue(5000)
    assert dialog.average_mode.currentData() == 'rolling'
    assert dialog.average_samples.value() == 0
    dialog.average_plus.click()
    assert dialog.average_samples.value() == 1
    dialog.average_minus.click()
    assert dialog.average_samples.value() == 0
    y_before = dialog.graph.viewRange()[1]
    dialog.y_minus.click()
    y_after = dialog.graph.viewRange()[1]
    assert y_after[1]-y_after[0] < y_before[1]-y_before[0]
    assert abs((y_after[1]-y_after[0])-dialog.y_range.value()) < .01
    assert abs(sum(y_after)-sum(y_before)) < .01
    dialog.y_range.setValue(42)
    assert abs(dialog.graph.viewRange()[1][1]-dialog.graph.viewRange()[1][0]-42) < .01
    window_before = dialog.window.value()
    dialog.x_minus.click()
    assert dialog.window.value() < window_before
    dialog.x_plus.click()
    assert dialog.window.value() > window_before/1.3
    dialog.average_mode.setCurrentIndex(2)
    dialog.average_samples.setValue(3)
    qtbot.waitUntil(lambda: not dialog.workers,timeout=10000)
    dialog.close()
    export=ExportDialog(w.selected_units(),fixture_file.parent,w)
    assert not export.boxes['raw','UG'].isChecked()
    assert export.request().traces==('UG',)
    assert export.request().coordinates
    assert export.request().metadata
    assert export.request().reference_formats == ('png',)
    assert not export.roi_overlay.isChecked() and export.roi_overlay.isEnabled()
    export.roi_overlay.setChecked(True)
    assert export.request().roi_overlay
    export.reference_png.setChecked(False)
    assert not export.roi_overlay.isChecked() and not export.roi_overlay.isEnabled()
    export.close()
    w.close()


def test_export_preferences_remember_channels_formats_and_folder(qtbot, fixture_file, tmp_path):
    from PySide6.QtCore import QSettings
    from mesc_reader_app.reader import index_file
    settings = QSettings(str(tmp_path/'preferences.ini'), QSettings.Format.IniFormat)
    units = index_file(fixture_file)
    first = ExportDialog(units[:1], tmp_path, settings=settings, source=fixture_file)
    qtbot.addWidget(first)
    assert first.request().traces == ('UG',)
    assert first.request().spatial == ('UG',)
    assert not first.request().raw
    destination = tmp_path/'chosen'
    first.directory.setText(str(destination))
    first.boxes['traces', 'UR'].setChecked(True)
    first.boxes['spatial', 'UG'].setChecked(False)
    first.boxes['raw', 'UR'].setChecked(True)
    first.reference_tiff.setChecked(True)
    first.coordinates.setChecked(False)
    first.accept()
    assert first.result() == ExportDialog.DialogCode.Accepted
    assert settings.value('export_source') == str(fixture_file.resolve())
    second = ExportDialog(units[:1], settings.value('export_folder'), settings=settings)
    qtbot.addWidget(second)
    assert second.directory.text() == str(destination)
    assert second.request().traces == ('UG', 'UR')
    assert second.request().spatial == ()
    assert second.request().raw == ('UR',)
    assert second.request().reference_formats == ('png', 'tiff')
    assert not second.request().coordinates


def test_export_directory_defaults_to_loaded_file_and_remembers_per_file(qtbot, fixture_file, tmp_path):
    from PySide6.QtCore import QSettings
    window = MainWindow()
    qtbot.addWidget(window)
    window.settings = QSettings(str(tmp_path/'main.ini'), QSettings.Format.IniFormat)
    window.open_file(fixture_file)
    qtbot.waitUntil(lambda: window.snapshot is not None and window.current_unit is not None, timeout=10000)
    assert window.export_directory() == fixture_file.parent
    chosen = tmp_path/'chosen'
    window.settings.setValue('export_folder', str(chosen))
    window.settings.setValue('export_source', str(tmp_path/'other.mesc'))
    assert window.export_directory() == fixture_file.parent
    window.settings.setValue('export_source', str(fixture_file.resolve()))
    assert window.export_directory() == chosen
    from mesc_reader_app.models import ExportRequest
    window.start_export(ExportRequest([window.current_unit], tmp_path/'automatic', traces=('UG',),
                                      spatial=(), raw=(), coordinates=False, metadata=False), show_result=False)
    qtbot.waitUntil(lambda: window.last_export_result is not None and window.export_worker is None, timeout=10000)
    assert window.export_directory() == chosen
    window.close()


def test_y_buttons_follow_visible_data_but_typed_span_stays_fixed(qtbot, fixture_file):
    import numpy as np
    from mesc_reader_app.reader import index_file, load_unit
    from mesc_reader_app.trace_view import TraceDialog
    unit = load_unit(index_file(fixture_file)[0])
    dialog = TraceDialog(unit)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.data is not None and not dialog.workers, timeout=10000)
    dialog.timer.stop()
    dialog.data = (np.arange(2), {'UG': np.array([[0., 0.], [100., 100.]])})
    dialog.fit_y()
    assert abs(dialog.y_range.value()-110) < .01
    dialog.y_plus.click()
    assert abs(dialog.y_range.value()-143) < .01
    dialog.data = (np.arange(2), {'UG': np.array([[20., 20.], [40., 40.]])})
    dialog.fit_y()
    assert abs(dialog.y_range.value()-28.6) < .01
    dialog.y_range.setValue(50)
    dialog.data = (np.arange(2), {'UG': np.array([[100., 100.], [105., 105.]])})
    dialog.fit_y()
    assert dialog.y_range.value() == 50
    low, high = dialog.graph.viewRange()[1]
    assert abs((low+high)/2-102.5) < .01
    dialog.close()


def test_line_width_is_one_logical_pixel_on_all_displays(qtbot, fixture_file):
    from types import SimpleNamespace
    from mesc_reader_app.reader import index_file, load_unit
    from mesc_reader_app.trace_view import TraceDialog, default_line_width
    assert default_line_width(72) == 1.0
    assert default_line_width(96) == 1.0
    assert default_line_width(144) == 1.0
    unit = load_unit(index_file(fixture_file)[0])
    dialog = TraceDialog(unit)
    qtbot.addWidget(dialog)
    dialog.apply_screen_line_width(SimpleNamespace(logicalDotsPerInch=lambda: 144))
    assert dialog.line_width.value() == 1.0
    assert not dialog.line_width_customized
    dialog.width_plus.click()
    assert dialog.line_width.value() == 1.5
    assert dialog.line_width_customized
    dialog.apply_screen_line_width(SimpleNamespace(logicalDotsPerInch=lambda: 72))
    assert dialog.line_width.value() == 1.5
    dialog.close()


def test_trace_display_preferences_and_arbitrary_window(qtbot, fixture_file, tmp_path):
    from PySide6.QtCore import QSettings
    from mesc_reader_app.reader import index_file, load_unit
    from mesc_reader_app.trace_view import TraceDialog
    unit = load_unit(index_file(fixture_file)[0])
    settings = QSettings(str(tmp_path/'trace.ini'), QSettings.Format.IniFormat)
    first = TraceDialog(unit, settings=settings)
    qtbot.addWidget(first)
    first.show()
    first.window.lineEdit().selectAll()
    qtbot.keyClicks(first.window.lineEdit(), '0.0012345')
    qtbot.keyClick(first.window.lineEdit(), Qt.Key.Key_Return)
    assert first.window.value() == 0.0012345
    first.average_samples.setValue(7)
    first.average_mode.setCurrentIndex(2)
    first.line_width.setValue(2.5)
    first.y_range.setValue(120)
    first.close()
    second = TraceDialog(unit, settings=settings)
    qtbot.addWidget(second)
    assert second.window.value() == 0.0012345
    assert second.average_samples.value() == 7
    assert second.average_mode.currentData() == 'downsample'
    assert second.line_width.value() == 2.5
    assert second.y_range_locked and second.y_range.value() == 120
    assert second.channels['UG'].isChecked() and not second.channels['UR'].isChecked()
    second.close()


def test_many_roi_selection_and_latest_navigation(qtbot,fixture_file):
    from dataclasses import replace
    from mesc_reader_app.reader import index_file,load_unit
    from mesc_reader_app.trace_view import TraceDialog, default_line_width
    u=load_unit(index_file(fixture_file)[0])
    u.rois=[replace(u.rois[i%2],number=i+1) for i in range(24)]
    d=TraceDialog(u); qtbot.addWidget(d); d.show()
    qtbot.waitUntil(lambda: d.data is not None,timeout=10000)
    d.roi_list.selectAll()
    assert len(d.curves)==24 and not d.legend.isVisible()
    expected_width = default_line_width(d.screen().logicalDotsPerInch())
    assert d.line_width.value() == expected_width
    generation, data = d.generation, d.data
    d.width_plus.click()
    assert d.line_width.value() == expected_width+0.5
    d.line_width.setValue(3.5)
    assert all(c.opts['pen'].widthF() == 3.5 for c in d.curves.values())
    assert d.generation == generation and d.data is data
    d.line_width.setValue(expected_width+0.5)
    d.width_minus.click()
    assert d.line_width.value() == expected_width
    assert all(c.opts['pen'].widthF() == expected_width for c in d.curves.values())
    d.roi_list.clearSelection()
    d.roi_list.item(23).setSelected(True)
    assert set(d.curves)=={('UG',23)}
    assert d.curves[('UG',23)].opts['pen'].widthF() == expected_width
    d.window.setValue(.001)
    for value in (1000,3000,5000,9000):
        d.slider.setValue(value)
        d.load()
        assert len(d.workers)<=1
    qtbot.waitUntil(lambda: not d.workers and not d.timer.isActive(),timeout=10000)
    assert d.data[0][0]>=.004 # T0=.002 + final requested position
    d.close()
    assert d.cache.bytes==0 and not d.curves
