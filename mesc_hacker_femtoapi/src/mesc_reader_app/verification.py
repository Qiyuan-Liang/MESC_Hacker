# Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""Opt-in application acceptance run, also usable from a frozen app bundle."""
from __future__ import annotations

import json
import time
import traceback

import numpy as np
import tifffile
from PySide6.QtCore import QTimer, QEvent, Qt, QSettings
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtWidgets import QApplication, QLineEdit

from .models import ExportRequest


def verify_application(app, window, source, output):
    output.mkdir(parents=True, exist_ok=True)
    window.settings = QSettings(str(output/'verification-preferences.ini'), QSettings.Format.IniFormat)
    state = {"stage": 0, "started": time.monotonic(), "checks": []}
    timer = QTimer(window)
    timer.setInterval(250)
    window._verification_timer = timer

    def record(text):
        state["checks"].append(text)

    def save_report(success, error=None):
        report = {"passed": success, "checks": state["checks"], "error": error,
                  "elapsed_s": round(time.monotonic()-state["started"], 2)}
        (output/'verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')

    def tick():
        try:
            if time.monotonic()-state["started"] > 180:
                raise TimeoutError(f"GUI verification timed out at stage {state['stage']}")
            stage = state["stage"]
            if stage == 0:
                window.open_file(source)
                state["stage"] = 1
            elif stage == 1 and window.current_unit and window.images:
                assert len(window.units) == 139
                record("Indexed 71 recordings and 68 backgrounds")
                window.tree.setCurrentItem(window.items['/MSession_0/MUnit_3'])
                state["stage"] = 2
            elif stage == 2 and window.current_unit and window.current_unit.unit == 3 and window.images and not window.workers:
                assert window.current_unit.layout.samples == 41667
                assert window.current_unit.rois[0].pixel_count == 55
                assert len(window.overlays) == 6
                window.grab().save(str(output/'recording-preview.png'))
                record("Line reference preview, measurement outlines and saved analysis pixels")
                window.edit_comments.setChecked(True)
                window.tree.editItem(window.items['/MSession_0/MUnit_3'], 1)
                state['editor'] = window.tree.findChild(QLineEdit)
                state['stage'] = 'editor'
            elif stage == 'editor':
                assert state['editor'].height() >= state['editor'].fontMetrics().height()+8
                window.grab().save(str(output/'comment-editor.png'))
                QApplication.sendEvent(state['editor'], QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
                window.edit_comments.setChecked(False)
                window.tabs.setCurrentIndex(1)
                window.meta_search.setText('ConversionLinearOffset')
                state["stage"] = 3
            elif stage == 3:
                window.grab().save(str(output/'metadata.png'))
                record("Searchable channel conversion metadata")
                window.tabs.setCurrentIndex(0)
                window.meta_search.clear()
                window.open_trace()
                state["stage"] = 4
            elif stage == 4 and window.trace_dialogs[-1].data is not None:
                trace = window.trace_dialogs[-1]
                assert trace.channels['UG'].isChecked() and not trace.channels['UR'].isChecked()
                trace.roi_list.item(1).setSelected(True)
                trace.window.setValue(.2)
                trace.slider.setValue(5000)
                trace.y_plus.click()
                trace.average_mode.setCurrentIndex(1)
                trace.average_samples.setValue(5)
                state["stage"] = 5
            elif stage == 5 and not window.trace_dialogs[-1].workers and not window.trace_dialogs[-1].timer.isActive():
                trace = window.trace_dialogs[-1]
                assert trace.data[0][0] > 4
                trace.grab().save(str(output/'trace-viewer.png'))
                record("Trace window slider, 0.2 s duration, rolling T average and centered Y range")
                trace.close()
                window.tree.setCurrentItem(window.items['/MSession_0/MUnit_1'])
                state["stage"] = 6
            elif stage == 6 and window.current_unit and window.current_unit.unit == 1 and not window.workers:
                window.frame_number.setValue(8)
                state["stage"] = 7
            elif stage == 7 and not window.workers and not window.image_timer.isActive():
                assert window.current_unit.layout.samples == 44
                window.grab().save(str(output/'z-stack.png'))
                record("Z-stack frame navigation to plane 8 of 44")
                window.tree.setCurrentItem(window.items['/MSession_0/MUnit_3'])
                window.items['/MSession_0/MUnit_4'].setSelected(True)
                state["stage"] = 8
            elif stage == 8 and window.current_unit and not window.workers:
                assert len(window.selected_units()) == 2
                window.resize(1100,700)
                state["stage"] = 9
            elif stage == 9:
                window.grab().save(str(output/'compact-layout.png'))
                record("Multi-selection and compact window layout")
                from .window import ExportDialog
                dialog = ExportDialog(window.selected_units(), output/'exports', window)
                dialog.show()
                dialog.grab().save(str(output/'export-dialog.png'))
                dialog.close()
                request = ExportRequest(window.selected_units(),output/'exports',raw=('UG','UR'),reference_formats=('png','tiff'))
                window.start_export(request,show_result=False)
                state["stage"] = 10
            elif stage == 10 and window.last_export_result is not None and window.export_worker is None:
                result = window.last_export_result
                from .file_access import signature
                assert signature(source) == window.snapshot.source_signature
                record("Original file unchanged; all browsing and exports used the private snapshot")
                assert not result.messages, result.messages
                assert len(result.files) == 14, result.files
                assert sum(f.suffix == '.json' for f in result.files)==2
                assert all(f.parent.name=='references' for f in result.files if f.suffix in ('.json','.png') or f.name.endswith('_reference.ome.tiff'))
                for file in result.files:
                    if file.name.endswith('_raw.ome.tiff'):
                        with tifffile.TiffFile(file) as tf:
                            assert tf.series[0].axes == 'CTYX'
                            assert tf.series[0].dtype == np.dtype('float32')
                            assert tf.series[0].shape[0] == 2
                            assert 'Name="UG"' in tf.ome_metadata and 'Name="UR"' in tf.ome_metadata
                    elif file.suffix == '.png':
                        assert not QImage(str(file)).isNull()
                    elif file.suffix == '.csv' and 'coordinates' not in file.name and 'time_offsets' not in file.name:
                        data = np.loadtxt(file,delimiter=',',skiprows=1,max_rows=2)
                        assert data[0,0] == 0
                        assert np.isfinite(data).all()
                record("Both-channel batch CSV, reference, coordinates and raw OME-TIFF exports reopened")
                unit=next(u for u in window.units if u.path=='/MSession_0/MUnit_1')
                request=ExportRequest([unit],output/'stack-export',traces=(),spatial=(),coordinates=False,raw=('UG','UR'))
                window.start_export(request,show_result=False)
                state['stage']=11
            elif stage == 11 and window.last_export_result is not None and window.export_worker is None:
                result=window.last_export_result
                assert not result.messages,result.messages
                target=next(f for f in result.files if f.name.endswith('_raw.ome.tiff'))
                import h5py
                from .reader import load_unit
                unit=load_unit(next(u for u in window.units if u.path=='/MSession_0/MUnit_1'))
                with tifffile.TiffFile(target) as tf, h5py.File(unit.file,'r') as source_file:
                    actual=tf.asarray()
                    assert tf.series[0].axes=='CZYX' and actual.shape==(2,44,496,496)
                    for i,channel in enumerate(unit.channels):
                        expected=source_file[unit.path][channel.key][:]
                        assert actual.dtype==expected.dtype
                        if not unit.viewport.invert_y: expected=expected[:,::-1,:]
                        if unit.viewport.invert_x: expected=expected[:,:,::-1]
                        np.testing.assert_array_equal(actual[i],expected)
                    assert 'PhysicalSizeZ="5.0"' in tf.ome_metadata
                    assert 'scan_mode' in tf.ome_metadata
                record('Both-channel Z-stack: every pixel matches display-oriented source; original bit depth and calibration retained')
                save_report(True)
                timer.stop()
                window.close()
                app.exit(0)
        except Exception:
            save_report(False,traceback.format_exc())
            timer.stop()
            window.close()
            app.exit(1)

    timer.timeout.connect(tick)
    timer.start()
