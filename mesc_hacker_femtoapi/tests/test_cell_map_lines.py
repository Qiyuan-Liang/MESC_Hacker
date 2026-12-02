"""Synthetic 3D guide editing, persistence and configuration proposals; no MES calls."""
from copy import deepcopy
from dataclasses import asdict
import csv,io,json
import numpy as np
import pytest
from PySide6.QtCore import Qt,QPointF
from PySide6.QtWidgets import QMessageBox
from mesc_reader_app.cell_map.window import CellMapWindow
from mesc_reader_app.cell_map.storage import Volume,save_bundle,load_bundle,synchronize
from mesc_reader_app.cell_map.vendor.models import Project
from mesc_reader_app.cell_map.vendor.exporters import project_to_dataframe
from mesc_reader_app.cell_map.alignment import line_proposal,chessboard_proposal,selection_hash
from mesc_reader_app.cell_map.geometry import anchor_symbol


@pytest.fixture
def window(qtbot,monkeypatch):
    monkeypatch.setattr(QMessageBox,'question',lambda *a:QMessageBox.StandardButton.Discard)
    v=Volume(np.zeros((1,7,60,80),np.uint16),['UG'])
    a=np.diag([.5,.75,2.,1.]);a[:3,3]=[10,-20,-100]
    m=asdict(v.metadata);m['pixel_to_absolute_um']=a.tolist()
    w=CellMapWindow();qtbot.addWidget(w);w.set_volume(v,m,'Line test');w.show()
    return w


def draw(w):
    w.roi_mode.setCurrentText('Line');w.set_z(1);w.add_cell_from_click(12,22)
    w.set_z(4);w.add_cell_from_click(28,24)
    return w.project.cells[-1]


def matched(w):
    m=np.eye(4);m[:3,3]=[5,-7,1000]
    w.cell_match_record=dict(id='matched',matrix=m.tolist(),sourceFrame=dict(spaceName='recorded',scanner='AO'),
                             finalFocus=dict(matlabPid=123))


def profile():
    return dict(scanMode=5,keepSampleNumberPerCycle=False,pixelSize=.5,driftLength=10,
                rotation=[0,0,0,1],guideLine=[[[0,1],[0,1],[0,0]]])


def test_two_clicks_across_planes_save_both_anchors_and_exact_midpoint(window,tmp_path):
    w=window;assert w.roi_mode.currentText()=='Point'
    c=draw(w)
    assert c.anchors==[[12,22,1],[28,24,4]] and c.roi_kind=='line'
    assert [c.x_px,c.y_px,c.z_position]==[20,23,2.5]
    np.testing.assert_allclose(c.anchors_um,[[16,-3.5,-98],[24,-2,-92]])
    np.testing.assert_allclose([c.physical_x,c.physical_y,c.physical_z],[20,-2.75,-95])
    path=tmp_path/'line.cellmap';save_bundle(path,w.stack,w.project)
    _,project=load_bundle(path);assert project.to_dict()==json.loads(json.dumps(w.project.to_dict()))
    with np.load(path,allow_pickle=False) as data:assert json.loads(str(data['manifest']))['version']==2
    row=list(csv.DictReader(io.StringIO(project_to_dataframe(project).to_csv())))[0]
    assert row['roi_kind']=='line' and float(row['physical_z'])==-95
    assert float(row['z_position'])==2.5 and float(row['anchor_1_z_plane'])==1
    assert float(row['anchor_1_z_um'])==-98 and float(row['anchor_2_z_um'])==-92


def test_draft_mode_change_and_degenerate_click_never_create_partial_roi(window):
    w=window;w.roi_mode.setCurrentText('Line');w.add_cell_from_click(10,20)
    w.add_cell_from_click(10,20)
    assert not w.project.cells and w.pending_anchor is not None
    w.roi_mode.setCurrentText('Point');assert w.pending_anchor is None
    w.add_cell_from_click(15,25);assert len(w.project.cells)==1 and w.project.cells[0].roi_kind=='point'


def test_anchor_drag_moves_to_current_plane_and_undo_restores_exact_geometry(window):
    w=window;c=draw(w);before=deepcopy(c.anchors)
    w.set_z(2);w.on_image_left_pressed(12,22)
    assert w.drag_anchor==(c.cell_id,0)
    w.on_image_left_dragged(18,30);w.on_image_left_released(18,30)
    assert c.anchors==[[18,30,2],[28,24,4]] and c.physical_z==-94
    w.undo_last_edit();assert w.project.cells[0].anchors==before


def test_anchor_depth_control_preserves_xy_and_midpoint_and_selection_hash(window):
    w=window;c=draw(w);before=selection_hash(w)
    w.anchor_choice.setCurrentIndex(0);w.anchor_z.setValue(3)
    assert c.anchors[0]==[12,22,2] and c.anchors[1]==[28,24,4]
    assert c.z_position==3 and c.physical_z==-94 and selection_hash(w)!=before
    assert [anchor_symbol(k,2) for k in (1,2,3)]==['t1','s','t']


def test_whole_line_move_preserves_direction_and_refuses_out_of_volume(window):
    w=window;c=draw(w);w.current_z=3
    w.move_cell_to(c.cell_id,25,25)
    np.testing.assert_allclose(np.diff(c.anchors,axis=0),[[16,2,3]])
    assert [c.x_px,c.y_px,c.z_position]==[25,25,3]
    saved=deepcopy(c.anchors);w.move_cell_to(c.cell_id,-30,25);assert c.anchors==saved


def test_line_export_translates_endpoints_and_preserves_native_sampling(window):
    w=window;c=draw(w);matched(w)
    w.project.add_cell(40,30,2,'group_bad',None)
    w.project.group_by_id('group_bad').export_enabled=False
    p=line_proposal(w,profile(),6)
    assert p['cellIds']==[c.cell_id] and p['destinationSlot']==6
    expected=np.asarray(c.anchors_um)+[5,-7,1000]
    np.testing.assert_allclose(np.asarray(p['translatedPattern']['guideLine'][0]).T,expected)
    assert p['translatedPattern']['pixelSize']==.5 and p['translatedPattern']['driftLength']==10
    # Even an edit that keeps the same midpoint must invalidate a frozen request.
    old_hash=p['cellMapSelectionHash'];c.anchors[0][0]-=1;c.anchors[1][0]+=1
    assert selection_hash(w)!=old_hash
    w.project.group_by_id('group_good').export_enabled=False
    with pytest.raises(ValueError,match='Check Export'):line_proposal(w,profile(),6)


def test_chessboard_fallback_uses_midpoint_but_keeps_saved_line(window):
    w=window;c=draw(w);matched(w)
    chess=dict(scanMode=3,keepSampleNumberPerCycle=False,edgeSize=10,pixelSizeX=.5,pixelSizeY=.5,
               rotation=[0,0,0,1],centerPoints=[[0],[0],[0]])
    p=chessboard_proposal(w,chess,2)
    np.testing.assert_allclose(np.asarray(p['translatedPattern']['centerPoints']).ravel(),[25,-9.75,905])
    assert c.roi_kind=='line' and len(c.anchors)==2


def test_export_review_defaults_to_line_and_reports_excluded_points(window,qtbot):
    from mesc_reader_app.cell_map.mes_actions import ChessboardExportDialog
    w=window;draw(w);w.project.add_cell(40,30,2,'group_good',None);matched(w)
    parts=[dict(scanMode=1) for _ in range(16)];parts[3]=profile()
    parts[2]=dict(scanMode=3,keepSampleNumberPerCycle=False,edgeSize=10,pixelSizeX=.5,pixelSizeY=.5,
                  rotation=[0,0,0,1],centerPoints=[[0],[0],[0]])
    d=ChessboardExportDialog(w,dict(selectedSlot=6,collection=dict(patterns=parts)));qtbot.addWidget(d)
    assert d.kind.currentData()=='line' and d.proposal['originalPattern']['scanMode']==5
    assert len(d.proposal['cellIds'])==1 and '1 Point ROI(s) excluded' in d.selection_note.text()
    assert 'drift 10' in d.profile.currentText()
    d.kind.setCurrentIndex(0);assert len(d.proposal['cellIds'])==2
    d.close()


def test_tiff_line_roundtrip_retains_volume_geometry_without_inventing_mes_frame(window,tmp_path):
    w=window;w.project.image_metadata.pop('pixel_to_absolute_um');c=draw(w)
    assert c.anchors_um is None and c.physical_z is None
    p=tmp_path/'tiff-line.cellmap';save_bundle(p,w.stack,w.project)
    _,project=load_bundle(p);assert project.cells[0].anchors==c.anchors
    matched(w)
    with pytest.raises(ValueError,match='calibrated absolute'):line_proposal(w,profile(),2)


def test_real_scene_clicks_draw_line_and_drag_anchor_to_current_slice(window,qtbot):
    w=window;w.roi_mode.setCurrentText('Line');qtbot.wait(30);w.viewer.fit_image()
    def pos(x,y):return w.viewer.graphics.mapFromScene(w.viewer.view.mapViewToScene(QPointF(x,y)))
    viewport=w.viewer.graphics.viewport()
    w.set_z(1);qtbot.mouseClick(viewport,Qt.MouseButton.LeftButton,pos=pos(12,22))
    assert w.pending_anchor is not None and not w.project.cells
    w.set_z(4);qtbot.mouseClick(viewport,Qt.MouseButton.LeftButton,pos=pos(28,24))
    assert len(w.project.cells)==1
    cell=w.project.cells[0];w.set_z(2)
    qtbot.mousePress(viewport,Qt.MouseButton.LeftButton,pos=pos(*cell.anchors[0][:2]))
    qtbot.mouseMove(viewport,pos(18,30),delay=10)
    qtbot.mouseRelease(viewport,Qt.MouseButton.LeftButton,pos=pos(18,30))
    np.testing.assert_allclose(cell.anchors[0],[18,30,2],atol=.3)
    assert len(w.project.cells)==1
