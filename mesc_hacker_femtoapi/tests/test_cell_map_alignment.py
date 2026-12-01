from copy import deepcopy
from types import SimpleNamespace
import numpy as np
import pytest
from test_qc_cell_map_export import inputs
from mesc_reader_app.cell_map.window import CellMapWindow
from mesc_reader_app.cell_map.alignment import (plane_reference,chessboard_proposal,current_to_volume,
    main_match_fits_volume,current_match)
from mesc_reader_app.spike_qc.cell_map_export import add_rois


def record(delta=(5,-7,1000)):
    matrix=np.eye(4);matrix[:3,3]=delta
    return dict(id='verified',matrix=matrix.tolist(),sourceFrame=dict(spaceName='ao',scanner='AO',fileUuid='file'),
        finalFocus=dict(matlabPid=123,objectiveUm=-100,fastZUm=0))


def template():
    return dict(scanMode=3,keepSampleNumberPerCycle=False,edgeSize=10,pixelSizeX=.5,pixelSizeY=.5,
                rotation=[0,0,0,1],centerPoints=[[0],[0],[0]])


def window(qtbot):
    volume,metadata,recording=inputs();w=CellMapWindow();qtbot.addWidget(w)
    w.set_volume(volume,metadata,'MUnit_3');return w,recording


@pytest.fixture(autouse=True)
def discard(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox,'question',lambda *args:QMessageBox.StandardButton.Discard)


def test_current_qc_rois_inverse_map_to_original_volume_and_export_back(qtbot):
    w,qc=window(qtbot);w.cell_match_record=record()
    delta=np.array([5,-7,1000.])
    for geom in qc.roi_geometry:
        geom['center_um']=(np.array(geom['center_um'])+delta).tolist()
        geom['outline_um']=(np.array(geom['outline_um'])+delta).tolist()
    assert add_rois(w,qc,[0,1],'group_best')==2
    assert w.project.cells[0].physical_z==-94 and w.project.cells[0].z_position==1.5
    original=deepcopy(w.project.to_dict())
    proposal=chessboard_proposal(w,template(),4)
    np.testing.assert_allclose(np.array(proposal['translatedPattern']['centerPoints']).T,
                               [g['center_um'] for g in qc.roi_geometry])
    assert proposal['destinationSlot']==4 and proposal['originalPattern']['pixelSizeX']==.5
    assert w.project.to_dict()==original
    w.project.group_by_id('group_best').export_enabled=False
    with pytest.raises(ValueError,match='Check Export'):chessboard_proposal(w,template(),4)
    w.close()


def test_plane_reference_uses_selected_depth_and_raw_channel_orientation(qtbot,monkeypatch,tmp_path):
    from mesc_reader_app import femtoapi_transport
    monkeypatch.setattr(femtoapi_transport,'PROJECT_ROOT',tmp_path)
    w,qc=window(qtbot);reference=plane_reference(w,3)
    np.testing.assert_array_equal(reference['pixels'][0],w.stack.plane(0,3))
    assert reference['identity']['viewport']['geomTransTransl']==[10,-20,-88]
    assert reference['pixel_size_xy_um']==[2,3]
    assert reference['identity']['selection']['planeIndex0']==3
    assert reference['identity']['selection']['planeCenterXYZ_um']==[19,-8,-88]
    w.project.image_metadata.pop('pixel_to_absolute_um')
    with pytest.raises(ValueError,match='calibrated'):plane_reference(w,0)
    w.close()


def test_reuse_main_match_only_for_exact_source_volume_and_grid(qtbot):
    w,qc=window(qtbot);w.project.image_metadata['source_uuid']='volume-unit'
    r=record();r['evidence']=dict(oldViewport=dict(geomTransTransl=[10,-20,-92],geomTransRot=[0,0,0,1],width=18,height=24))
    unit=SimpleNamespace(api_unit_uuid='volume-unit',api_handle='11,0,2')
    assert main_match_fits_volume(w,r,unit)
    w.mesc_owner=SimpleNamespace(roi_match_record=r,matching_dialog=SimpleNamespace(reference_unit=unit))
    assert current_match(w) is r
    delta=np.array([5,-7,1000])
    for geometry in qc.roi_geometry:
        geometry['center_um']=(np.asarray(geometry['center_um'])+delta).tolist()
    assert add_rois(w,qc,[0],'group_best')==1
    assert w.project.cells[0].physical_z==-94
    unit.api_unit_uuid='other';assert current_match(w) is None
    unit.api_unit_uuid='volume-unit';r['evidence']['oldViewport']['width']=20
    assert current_match(w) is None
    w.close()


def test_original_qc_coordinate_choice_and_required_own_match(qtbot):
    w,qc=window(qtbot);w.cell_match_record=record()
    assert add_rois(w,qc,[0],'group_good',use_alignment=False)==1
    assert w.project.cells[0].physical_z==-94
    w.cell_match_record=None
    with pytest.raises(ValueError,match='Match FOV'):chessboard_proposal(w,template(),2)
    w.close()


def test_project_actions_require_own_map_match_and_keep_relative_cells(qtbot):
    w,qc=window(qtbot)
    assert w.match_fov_button.text()=='Match FOV' and w.export_mes_button.text()=='Export to MES'
    assert not w.export_mes_button.isEnabled()
    w.mesc_owner=SimpleNamespace(viewer_only=False);w.cell_match_record=record();w.update_mes_actions()
    assert w.match_fov_button.isEnabled() and w.export_mes_button.isEnabled()
    w.set_volume(w.stack,w.project.image_metadata,'replacement')
    assert w.cell_match_record is None and not w.export_mes_button.isEnabled()
    w.close()


def test_match_button_pins_slider_plane_and_retains_xyz_transform(qtbot,monkeypatch,tmp_path):
    from mesc_reader_app import femtoapi_transport,matching_window
    monkeypatch.setattr(femtoapi_transport,'PROJECT_ROOT',tmp_path)
    w,qc=window(qtbot)
    class Signal:
        def __init__(self):self.callbacks=[]
        def connect(self,f):self.callbacks.append(f)
        def emit(self,*args):
            for f in self.callbacks:f(*args)
    class Dialog:
        def __init__(self,**kwargs):
            self.kwargs=kwargs;self.job=None;self.live_services=None
            self.roi_match_ready=Signal();self.roi_match_invalidated=Signal()
        def show(self):pass
        def raise_(self):pass
        def activateWindow(self):pass
        def close(self):return True
    monkeypatch.setattr(matching_window,'FovMatchDialog',Dialog)
    w.mesc_owner=SimpleNamespace(viewer_only=False,matching_dialog=None,roi_load_worker=None,invalidate_roi_match=lambda:None)
    w.z_spin.setValue(2);w.match_cell_map();dialog=w.match_dialog
    w.z_spin.setValue(4)
    reference=dialog.kwargs['reference_loader']();old=reference['identity']['viewport']
    assert reference['identity']['selection']['planeIndex0']==2
    origin=np.array(old['geomTransTransl'])+[5,-7,1000]
    result=dict(state='matched',hardwareConvergenceVerified=True,requiresHardwareReconciliation=False,
        roiRelocationEvidence=dict(oldViewport=old,sourceFrame=reference['identity']['sourceFrame'],
            currentViewport=dict(translationUm=origin.tolist(),rotationQuaternion=[1,0,0,0],widthUm=18,heightUm=24),referenceOffsetXY_um=[0,0]),
        nativeFocusFinal=dict(matlabPid=123,objectiveUm=origin[2],fastZUm=0))
    dialog.roi_match_ready.emit(result)
    np.testing.assert_allclose(np.array(w.cell_match_record['matrix'])[:3,3],[5,-7,1000])
    assert w.export_mes_button.isEnabled()
    dialog.roi_match_invalidated.emit();assert w.cell_match_record is None
    w.close()


def test_export_review_uses_existing_chessboard_profile_and_selected_destination(qtbot):
    from mesc_reader_app.cell_map.mes_actions import ChessboardExportDialog
    w,qc=window(qtbot);add_rois(w,qc,[0],'group_best');w.cell_match_record=record()
    patterns=[dict(scanMode=5) for _ in range(16)];patterns[2]=template()
    dialog=ChessboardExportDialog(w,dict(selectedSlot=6,collection=dict(patterns=patterns)));qtbot.addWidget(dialog)
    assert dialog.proposal['destinationSlot']==6
    assert dialog.proposal['originalPattern']['scanMode']==3
    assert dialog.profile.currentText().startswith('Pattern 3:')
    assert '1 cells' in dialog.summary.text()
    dialog.close();w.close()


def test_new_project_dispatchers_keep_scoped_transaction_guards():
    from pathlib import Path
    root=Path(__file__).resolve().parents[2]
    source=(root/'control_v5/load_cell_map_rois_1217.m').read_text()
    for text in ('plain(protocol,\'mainPatternIndex\')~=slot','mes_roi_check_bounds_1137',
                 'require_translation(original,to,delta)','libraryVerified',
                 'setPatternCenterPoints(slot,','prepare_native_pattern_1217(before,target,slot)',
                 'isequal(writtenProtocol,beforeProtocol)','mes_roi_focus_1137()'):
        assert text in source
    assert 'setPatternCenterPoints(2,' not in source
    assert 'startLive(' not in source and 'startScan(' not in source
    live=(root/'control_v5/mes_live_readout_1217.m').read_text()
    assert 'abs(modelOffset)>.501' in live and 'abs(origin(3)-taskOrigin(3))>1e-6' in live
    assert 'abs(after.modelObjectiveUm-snap.modelObjectiveUm)>.051' in live
    assert 'abs(modelOffset)>.151' in (root/'control_v5/mes_live_readout_1134.m').read_text()


def test_cell_map_adapter_keeps_selected_slot_in_request_and_receipt(monkeypatch,tmp_path):
    from roi_relocation import mes_config
    import json
    class Owner:
        def _claim(self):pass
        def close(self):pass
    monkeypatch.setattr(mes_config,'MesController',Owner)
    monkeypatch.setattr(mes_config,'CONTROL_ROOT',tmp_path)
    (tmp_path/'runtime').mkdir()
    def reply(args,**kwargs):
        entry=__import__('pathlib').Path(args[-1]);q=json.loads((entry.parent/'request.json').read_text())
        assert q['parameters']['slot']==6
        r=dict(id=q['id'],ok=True,uncertain=False,attempted=True,libraryVerified=True,keptLoaded=True,visiblePattern=6)
        (entry.parent/'reply.json').write_text(json.dumps(r));return SimpleNamespace(stdout='',stderr='')
    monkeypatch.setattr(mes_config.subprocess,'run',reply)
    adapter=mes_config.MesCellMapRoiConfig(6)
    proposal=dict(matchRecord=record(),originalPattern=template(),translatedPattern=template())
    assert adapter.apply(proposal)['visiblePattern']==6
    assert not (tmp_path/'runtime/MATCHED_ROI_WRITE_PENDING.json').exists()
