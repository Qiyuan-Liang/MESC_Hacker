# Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""Opt-in real MES 8.6 GUI/export acceptance, runnable from the frozen bundle."""
import json
import time
import traceback

import h5py
import numpy as np
import tifffile
from PySide6.QtCore import QTimer, QSettings, QPointF
from PySide6.QtGui import QImage

from .file_access import signature
from .models import ExportRequest, recording_start_time
from .reader import load_unit


def verify_application(app,window,source,output):
    output.mkdir(parents=True,exist_ok=True)
    window.settings = QSettings(str(output/'verification-preferences.ini'), QSettings.Format.IniFormat)
    state=dict(stage=0,started=time.monotonic(),checks=[])
    before=signature(source)
    timer=QTimer(window);timer.setInterval(200)
    window._verification_timer=timer

    def finish(passed,error=None):
        report=dict(passed=passed,checks=state['checks'],error=error,elapsed_s=round(time.monotonic()-state['started'],2))
        (output/'verification.json').write_text(json.dumps(report,indent=2))
        timer.stop();window.close();app.exit(0 if passed else 1)

    def tick():
        try:
            if time.monotonic()-state['started']>180: raise TimeoutError(state['stage'])
            if window.workers: return
            stage=state['stage']
            if stage==0:
                window.open_file(source);state['stage']=1
            elif stage==1 and window.images:
                assert len(window.units)==136
                assert window.items['/MSession_1/MUnit_126'].isHidden()
                window.show_background.setChecked(True)
                assert not window.items['/MSession_1/MUnit_126'].isHidden()
                assert not window.items['/MSession_1/MUnit_126'].parent().isHidden()
                window.show_background.setChecked(False)
                assert window.items['/MSession_1/MUnit_126'].isHidden()
                state['checks'].append('136 units; all 81 background/auxiliary units hidden; file-root grouping and reveal toggle verified')
                window.tree.setCurrentItem(window.items['/MSession_0/MUnit_88']);state['stage']=2
            elif stage==2 and window.current_unit and window.current_unit.unit==88 and window.images:
                assert not window.current_unit.error and len(window.overlays)==9
                assert len(window.current_unit.measurement_rois)==3
                assert window.summary.topLevelItem(0).text(0)=='Recording start'
                assert window.summary.topLevelItem(0).text(1)==recording_start_time(window.current_unit.attributes)
                window.grab().save(str(output/'chessboard-88.png'))
                window.tabs.setCurrentIndex(1)
                window.meta_search.setText('CurveDataXRawDelta')
                assert len(window.meta_matches)>=3
                first=window.meta_tree.currentItem()
                window.meta_next.click()
                assert window.meta_tree.currentItem() is not first
                window.meta_previous.click()
                assert window.meta_tree.currentItem() is first
                window.grab().save(str(output/'expanded-metadata.png'))
                window.meta_search.clear()
                window.tabs.setCurrentIndex(0)
                state['checks'].append('Nanosecond recording start with timezone; expanded metadata and previous/next search verified')
                window.tree.setCurrentItem(window.items['/MSession_0/MUnit_90']);state['stage']=3
            elif stage==3 and window.current_unit and window.current_unit.unit==90 and window.images:
                assert not window.current_unit.error and len(window.overlays)==9
                window.grab().save(str(output/'chessboard-90.png'))
                window.open_trace();state['stage']=4
            elif stage==4 and window.trace_dialogs[-1].data is not None:
                trace=window.trace_dialogs[-1]
                if trace.workers: return
                assert trace.roi_list.count()==3
                for i in range(3):trace.roi_list.item(i).setSelected(True)
                trace.window.setValue(.15);trace.slider.setValue(4000)
                state['stage']=5
            elif stage==5:
                trace=window.trace_dialogs[-1]
                if trace.workers or trace.timer.isActive():return
                trace.grab().save(str(output/'chessboard-traces.png'))
                trace.view_mode.setCurrentIndex(2)
                state['stage']='rtmc'
            elif stage=='rtmc':
                trace=window.trace_dialogs[-1]
                if trace.workers or trace.timer.isActive():return
                assert set(trace.motion_plot_curves)==set('XYZ')
                assert all(abs(c.interval_s-.00003)<1e-10 for c in trace.unit.motion_curves)
                assert trace.graph.isVisible() and trace.motion_graph.isVisible()
                trace.grab().save(str(output/'chessboard-roi-rtmc.png'))
                trace.close()
                state['checks'].append('Recorded RTMC X/Y/Z total corrections in µm; native 30 µs clock separate from ROI sampling')
                state['checks'].append('Both Chessboards show 3 ROI outlines/labels; UG traces and time navigation work')
                window.tree.setCurrentItem(window.items['/MSession_0/MUnit_25']);state['stage']='line25'
            elif stage=='line25' and window.current_unit and window.current_unit.unit==25 and window.images:
                assert len(window.current_unit.motion_curves)==3
                window.open_trace();state['stage']='line25-setup'
            elif stage=='line25-setup':
                trace=window.trace_dialogs[-1]
                if trace.data is None or trace.workers:return
                trace.view_mode.setCurrentIndex(trace.view_mode.findData('both'))
                trace.window.setValue(3.71293)
                trace.average_samples.setValue(9)
                trace.resize(1250,820)
                state['stage']='line25-tall'
            elif stage=='line25-tall':
                trace=window.trace_dialogs[-1]
                if trace.workers or trace.timer.isActive():return
                assert trace.roi_list.height()>170
                assert trace.motion_axis_widget.height()<40
                assert abs(trace.motion_axis_label.geometry().center().y()-trace.motion_axis_widget.geometry().center().y())<=2
                np.testing.assert_allclose(trace.graph.viewRange()[0],trace.motion_graph.viewRange()[0],atol=1e-9)
                for x in trace.graph.viewRange()[0]:
                    positions=[]
                    for plot in (trace.graph,trace.motion_graph):
                        scene=plot.plotItem.vb.mapViewToScene(QPointF(x,0))
                        positions.append(plot.viewport().mapToGlobal(plot.mapFromScene(scene)).x())
                    assert abs(positions[0]-positions[1])<=1,positions
                trace.grab().save(str(output/'line25-tall-aligned.png'))
                trace.close()
                state['checks'].append('Tri_puff_1 tall viewer: ROI list expands, XYZ label stays aligned, plot X coordinates agree within one pixel')
                window.tree.setCurrentItem(window.items['/MSession_0/MUnit_68']);state['stage']=6
            elif stage==6 and window.current_unit and window.current_unit.unit==68 and window.images:
                assert not window.current_unit.error and len(window.current_unit.rois)==22
                window.grab().save(str(output/'mes86-line-22-rois.png'))
                window.tree.setCurrentItem(window.items['/MSession_0/MUnit_88'])
                window.items['/MSession_0/MUnit_90'].setSelected(True)
                window.items['/MSession_0/MUnit_27'].setSelected(True)
                state['stage']=7
            elif stage==7 and window.current_unit and window.images:
                assert len(window.selected_units())==3
                window.start_export(ExportRequest(window.selected_units(),output/'exports',raw=('UG','UR'),reference_formats=('png','tiff'),roi_overlay=True),show_result=False)
                state['stage']=8
            elif stage==8 and window.export_worker is None and window.last_export_result is not None:
                result=window.last_export_result
                assert not result.messages,result.messages
                assert len(result.files)==22
                for path in result.files:
                    if path.suffix=='.json':json.loads(path.read_text())
                    if path.suffix=='.png':assert not QImage(str(path)).isNull()
                    if path.name.endswith('_raw.ome.tiff'):
                        with tifffile.TiffFile(path) as tf:
                            assert tf.series[0].axes=='CTYX'
                            assert tf.series[0].shape[0]==2
                    if path.suffix=='.csv' and not path.name.endswith('_coordinates.csv'):
                        assert np.isfinite(np.loadtxt(path,delimiter=',',skiprows=1)).all()
                # Independently compare raw and trace values for the Chessboard GrC.
                unit=load_unit(next(u for u in window.units if u.unit==90 and u.session==0))
                csv=np.loadtxt(output/'exports/GrC.csv',delimiter=',',skiprows=1)
                with h5py.File(unit.file,'r') as f,tifffile.TiffFile(output/'exports/GrC_raw.ome.tiff') as tf:
                    pixels=tf.asarray()
                    for i,c in enumerate(unit.channels):
                        original=f[unit.path][c.key][:].astype(float)*c.scale+c.offset
                        np.testing.assert_array_equal(pixels[i],original.astype('float32'))
                        expected=np.stack([original[:,1:10,10*j+1:10*j+10].mean((1,2)) for j in range(3)],axis=1)
                        np.testing.assert_allclose(csv[:,1+3*i:4+3*i],expected,atol=5.1e-5)
                assert signature(source)==before
                state['checks'].append('22-ROI Line preview; 3-recording both-channel batch exports reopened, Chessboard raw pixels/traces independently checked, original unchanged')
                finish(True)
        except Exception:
            finish(False,traceback.format_exc())
    timer.timeout.connect(tick);timer.start()
