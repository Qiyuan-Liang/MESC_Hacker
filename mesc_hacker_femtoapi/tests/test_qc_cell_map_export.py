from copy import deepcopy
from dataclasses import asdict
import numpy as np
import pytest
from mesc_reader_app.spike_qc.engine import Recording
from mesc_reader_app.spike_qc.cell_map_export import add_rois,ExportROIDialog
from mesc_reader_app.cell_map.window import CellMapWindow
from mesc_reader_app.cell_map.storage import Volume,load_bundle


@pytest.fixture(autouse=True)
def discard_unsaved_test_windows(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox,'question',lambda *args:QMessageBox.StandardButton.Discard)


def inputs():
    volume=Volume(np.zeros((1,5,8,9),dtype='uint16'),['UG'])
    matrix=np.eye(4);matrix[:3,:3]=np.diag([2,3,4]);matrix[:3,3]=[10,-20,-100]
    metadata=asdict(volume.metadata);metadata['pixel_to_absolute_um']=matrix.tolist()
    geometry=[dict(number=i+1,label=str(i+1),kind='Line',channel='UG',center_um=center,outline_um=[center,center])
              for i,center in enumerate(([14,-11,-94],[18,-8,-88]))]
    recording=Recording('QC example',np.arange(10),np.zeros((10,2)),['ROI1_UG','ROI2_UG'],'file/unit',geometry)
    return volume,metadata,recording


def test_export_centers_exact_z_contours_and_idempotent_group_update(qtbot,tmp_path):
    volume,metadata,recording=inputs();w=CellMapWindow();qtbot.addWidget(w);w.set_volume(volume,metadata,'map')
    assert add_rois(w,recording,[0,1],'group_best')==2
    first=w.project.cells[0]
    assert first.z_position==1.5 and first.z_index==2
    np.testing.assert_allclose([first.physical_x,first.physical_y,first.physical_z],[14,-11,-94],atol=1e-12)
    assert first.source_geometry['outline_um']==recording.roi_geometry[0]['outline_um']
    add_rois(w,recording,[0],'group_good')
    assert len(w.project.cells)==2 and first.group_id=='group_good'
    w.project_path=tmp_path/'export.cellmap';assert w.save_project()
    _,project=load_bundle(w.project_path)
    assert project.cells[0].physical_z==-94 and project.cells[0].z_position==1.5
    w.close()


def test_export_batch_rejects_wrong_volume_without_partial_addition(qtbot):
    volume,metadata,recording=inputs();w=CellMapWindow();qtbot.addWidget(w);w.set_volume(volume,metadata,'map')
    recording.roi_geometry[1]['center_um']=[10000,0,0]
    before=w.project.to_dict()
    with pytest.raises(ValueError,match='outside'):add_rois(w,recording,[0,1],'group_best')
    assert w.project.to_dict()==before and not w.undo_stack
    w._saved_project_state=w.project.to_dict();w.close()


def setup_gui(qtbot,tmp_path):
    from PySide6.QtCore import QSettings
    from mesc_reader_app.femto_window import FemtoMainWindow
    owner=FemtoMainWindow(viewer_only=True);qtbot.addWidget(owner);owner.connection_timer.stop()
    owner.settings=QSettings(str(tmp_path/'test.ini'),QSettings.Format.IniFormat)
    qc=owner.spike_qc_dialog;qc.poll.stop();qc.debounce.stop()
    volume,metadata,recording=inputs()
    qc.output={'recording':recording};qc.table.setRowCount(2);qc.table.selectRow(0)
    return owner,qc,volume,metadata


def test_dialog_group_changes_save_and_cancel_rollback(qtbot,tmp_path,monkeypatch):
    owner,qc,volume,metadata=setup_gui(qtbot,tmp_path)
    qc.refresh_export_state();assert not qc.export_roi_button.isEnabled()
    target=CellMapWindow();qtbot.addWidget(target);target.set_volume(volume,metadata,'map');target.show()
    owner.cell_map_windows.append(target);qc.refresh_export_state();assert qc.export_roi_button.isEnabled()
    dialog=ExportROIDialog(qc);qtbot.addWidget(dialog)
    assert dialog.groups.currentText()=='Best'
    target.project.group_by_id('group_best').name='Best cells'
    new=target.project.add_group('New group');dialog.refresh()
    assert dialog.groups.currentText()=='Best cells' and dialog.groups.findData(new.group_id)>=0
    before=deepcopy(target.project.to_dict())
    monkeypatch.setattr(target,'save_project',lambda:False)
    dialog.export();assert target.project.to_dict()==before and not target.undo_stack
    monkeypatch.undo();target.project_path=tmp_path/'export.cellmap'
    dialog.export()
    _,saved=load_bundle(target.project_path)
    assert len(saved.cells)==1 and saved.cells[0].group_id=='group_best'
    target.close();qc.refresh_export_state();assert not qc.export_roi_button.isEnabled()
    owner.close()


def test_waveform_single_toggle_and_export_button_order(qtbot,tmp_path):
    owner,qc,_,_=setup_gui(qtbot,tmp_path)
    assert qc.waveform_checks['cs'] is qc.waveform_checks['ss']
    assert qc.waveform_check.text()=='Waveform'
    qc.waveform_check.setChecked(False)
    assert qc.table.isColumnHidden(1) and qc.table.isColumnHidden(6)
    qc.apply_view_config({'waveforms':{'cs':True,'ss':False}})
    assert qc.waveform_check.isChecked() and not qc.table.isColumnHidden(6)
    row=qc.tabs.cornerWidget().layout()
    assert row.indexOf(qc.export_roi_button)+1==row.indexOf(qc.distribution_button)
    owner.close()


def test_selected_channel_geometry_survives_analysis():
    from test_spike_qc import recording,settings
    from mesc_reader_app.spike_qc.engine import analyze
    r=recording();r.roi_geometry=[dict(number=i+1,channel='UG',center_um=[i,0,0],outline_um=[[i,0,0]]) for i in range(len(r.names))]
    out=analyze(r,settings())
    assert [g['number'] for g in out['recording'].roi_geometry]==list(range(1,len(out['recording'].names)+1))


def test_tiff_target_does_not_guess_an_absolute_frame(qtbot):
    volume,metadata,recording=inputs();metadata.pop('pixel_to_absolute_um')
    w=CellMapWindow();qtbot.addWidget(w);w.set_volume(volume,metadata,'TIFF')
    with pytest.raises(ValueError,match='no absolute MES'):add_rois(w,recording,[0],'group_best')
    assert not w.project.cells
    w._saved_project_state=w.project.to_dict();w.close()
