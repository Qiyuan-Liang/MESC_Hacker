import json
from dataclasses import asdict
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from mesc_reader_app.cell_map.storage import Volume, synchronize, save_bundle, load_bundle
from mesc_reader_app.cell_map.vendor.models import Project


def volume_project():
    volume = Volume(np.arange(2*3*4*5,dtype=np.uint16).reshape(2,3,4,5), ['UG','UR'])
    affine = np.eye(4)
    affine[:3,:3] = Rotation.from_euler('z',90,degrees=True).as_matrix() @ np.diag([2,3,4])
    affine[:3,3] = [100,-200,-17000]
    metadata = asdict(volume.metadata)
    metadata.update(pixel_to_absolute_um=affine.tolist(),coordinate_frame='MES recorded absolute µm')
    project = Project.new('test stack',metadata)
    cell = project.add_cell(1,2,1,'group_good',0)
    cell.notes = 'test';cell.label='cell 1'
    return volume,project


def test_portable_roundtrip_rotation_and_raw_pixels(tmp_path):
    volume, project = volume_project()
    path = tmp_path/'test.cellmap'
    save_bundle(path, volume, project)
    restored, annotation = load_bundle(path)
    np.testing.assert_array_equal(restored.pixels, volume.pixels)
    cell = annotation.cells[0]
    np.testing.assert_allclose([cell.physical_x,cell.physical_y,cell.physical_z],[94,-198,-16996])
    assert annotation.to_dict()==json.loads(json.dumps(project.to_dict()))
    assert restored.channels[1].name=='UR'
    assert list(tmp_path.iterdir())==[path]


def test_tiff_project_does_not_invent_absolute_origin(tmp_path):
    volume, project = volume_project(); project.image_metadata.pop('pixel_to_absolute_um')
    save_bundle(tmp_path/'tiff.cellmap',volume,project)
    _,restored=load_bundle(tmp_path/'tiff.cellmap')
    assert restored.cells[0].physical_x is None


def test_corrupt_embedded_geometry_rejected(tmp_path):
    volume,project=volume_project(); project.image_metadata['size_z']=30
    # Corrupted foreign archive cannot silently remap ROIs.
    path=tmp_path/'bad.cellmap';save_bundle(path,volume,project)
    with pytest.raises(ValueError,match='geometry'):load_bundle(path)


def test_coordinate_edits_update_absolute_position():
    _,project=volume_project();synchronize(project)
    project.cells[0].x_px=2;synchronize(project)
    assert project.cells[0].physical_y==pytest.approx(-196)
    project.cells[0].z_index=99
    with pytest.raises(ValueError,match='outside'):synchronize(project)


def test_editor_interactions_and_save_reopen(qtbot,tmp_path):
    from mesc_reader_app.cell_map.window import CellMapWindow
    from mesc_reader_app.cell_map.vendor.exporters import project_to_dataframe
    volume,project=volume_project();window=CellMapWindow();qtbot.addWidget(window)
    window.set_volume(volume,project.image_metadata,'test stack',project)
    window.current_z=1;window.add_cell_from_click(3,2)
    window.move_cell_to(project.cells[0].cell_id,2,1)
    path=tmp_path/'window.cellmap';window.project_path=path
    assert window.save_project()
    restored=CellMapWindow();qtbot.addWidget(restored);restored.load_project(path)
    assert restored.project.to_dict()==json.loads(json.dumps(window.project.to_dict()))
    assert 'physical_x' in project_to_dataframe(restored.project).to_csv(index=False)
    restored.close();window.close()


def test_menu_order_and_cell_map_button(qtbot):
    from mesc_reader_app.femto_window import FemtoMainWindow
    window=FemtoMainWindow(viewer_only=True);qtbot.addWidget(window)
    window.connection_timer.stop()
    assert [a.text() for a in window.menuBar().actions()]==['File','Tools','Help']
    top=window.centralWidget().layout().itemAt(0).layout()
    assert top.indexOf(window.spike_qc_button)<top.indexOf(window.cell_map_button)<top.indexOf(window.match_fov_button)
    assert [a.text() for a in window.tools_menu.actions()]==['Spike QC…','Cell Map…','Pattern manager…']
    window.close()


def test_native_downloader_is_the_shared_binary_reader():
    from control_v5.controller import MesController
    from mesc_reader_app import femtoapi_transport
    assert MesController._reader() is femtoapi_transport


def test_selected_disk_volume_raw_calibration_and_absolute_origin(tmp_path):
    import h5py
    from threading import Event
    from mesc_reader_app.reader import index_file,load_unit
    from mesc_reader_app.cell_map.source import read_volume
    path=tmp_path/'stack.mesc'
    pixels=np.arange(3*4*5,dtype=np.uint16).reshape(3,4,5)
    with h5py.File(path,'w') as f:
        g=f.create_group('MSession_0/MUnit_0')
        g.attrs.update(MethodType=2,ImageRole=0,XDim=5,YDim=4,ZDim=3,MinZ=-100,MaxZ=-92)
        g.attrs['ReferenceViewportJSON']=json.dumps(dict(viewports=[dict(width=10,height=12,geomTransTransl=[20,30,-100],geomTransRot=[0,0,0,1])]))
        g.create_dataset('Channel_0',data=pixels);g.attrs['Channel_0_Name']='UG'
        g.attrs['Channel_0_Conversion_ConversionLinearScale']=2.
    unit=load_unit(index_file(path)[0])
    stack,metadata,title=read_volume(unit,None,Event(),lambda *args:None)
    np.testing.assert_array_equal(stack.pixels[0],pixels)
    project=Project.new(title,metadata);cell=project.add_cell(2,1,2,'group_good',0);synchronize(project)
    assert [cell.physical_x,cell.physical_y,cell.physical_z]==[24,33,-92]
    assert metadata['channel_calibration'][0]['scale']==2
    save_bundle(tmp_path/'native-metadata.cellmap',stack,project)
    restored,annotation=load_bundle(tmp_path/'native-metadata.cellmap')
    np.testing.assert_array_equal(restored.pixels,stack.pixels)
    assert annotation.cells[0].physical_z==-92


def test_numpy_metadata_and_export_geometry_save_without_pickle(tmp_path):
    volume,project=volume_project()
    project.image_metadata.update(display_invert_x=np.bool_(False),display_invert_y=np.bool_(True),
                                  scalar=np.int64(12),samples=np.array([1,2],dtype=np.int32))
    project.cells[0].source_geometry={'enabled':np.bool_(True),'value':np.float64(1.5)}
    path=tmp_path/'numpy-metadata.cellmap';save_bundle(path,volume,project)
    restored,annotation=load_bundle(path)
    assert annotation.image_metadata['display_invert_y'] is True
    assert annotation.image_metadata['display_invert_x'] is False
    assert annotation.image_metadata['samples']==[1,2]
    assert annotation.cells[0].source_geometry=={'enabled':True,'value':1.5}
    np.testing.assert_array_equal(restored.pixels,volume.pixels)
    prior=path.read_bytes();project.image_metadata['invalid']=object()
    with pytest.raises(TypeError):save_bundle(path,volume,project)
    assert path.read_bytes()==prior


def test_default_cell_map_filename_and_save_as(qtbot,tmp_path,monkeypatch):
    from mesc_reader_app.cell_map.window import CellMapWindow
    from PySide6.QtWidgets import QFileDialog,QMessageBox
    volume,project=volume_project()
    project.image_metadata.update(recording_name='MUnit_3',recording_comment='Test: ROI / A')
    window=CellMapWindow();qtbot.addWidget(window);window.set_volume(volume,project.image_metadata,'MUnit_3',project)
    expected='MUnit_3_Test_ ROI _ A.cellmap';assert window.default_project_filename()==expected
    seen=[]
    def choose(*args):seen.append(args[2]);return str(tmp_path/'saved'), 'Cell Map (*.cellmap)'
    monkeypatch.setattr(QFileDialog,'getSaveFileName',choose)
    assert window.save_project_as() and seen==[expected]
    assert window.project_path==tmp_path/'saved.cellmap'
    _,restored=load_bundle(window.project_path);assert restored.image_metadata['recording_comment']=='Test: ROI / A'
    previous=window.project_path
    monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *args:(str(tmp_path/'absent'/'bad.cellmap'),''))
    monkeypatch.setattr(QMessageBox,'warning',lambda *args:None)
    assert not window.save_project_as() and window.project_path==previous
    window.close()


def test_api_active_and_reused_identity_rejected_before_cached_pixels():
    from types import SimpleNamespace
    from threading import RLock,Event
    from mesc_reader_app.cell_map.source import read_volume
    class API:
        def query(self,*args):return {'uuid':'file'}
        def unit_metadata(self,*args):return {'uuid':'unit','isBeingRecorded':True}
    repository=SimpleNamespace(lock=RLock(),connected=True,api=API(),sources={'source':SimpleNamespace(file_info={'uuid':'file'})})
    unit=SimpleNamespace(method=2,source_read_only=True,api_handle='1,0,0',api_unit_uuid='unit',source_file='source')
    with pytest.raises(ValueError,match='completed'):read_volume(unit,repository,Event(),lambda *args:None)
    repository.sources['source'].file_info['uuid']='replacement'
    with pytest.raises(ValueError,match='file changed'):read_volume(unit,repository,Event(),lambda *args:None)


def test_pattern_library_persists_absolute_rois(qtbot,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QWidget,QInputDialog
    from mesc_reader_app.cell_map.window import CellMapWindow
    from mesc_reader_app.cell_map.manager import PatternManager
    owner=QWidget();qtbot.addWidget(owner)
    volume,project=volume_project();window=CellMapWindow();qtbot.addWidget(window)
    window.set_volume(volume,project.image_metadata,'test',project);window.show()
    owner.cell_map_windows=[window]
    manager=PatternManager(owner);qtbot.addWidget(manager);manager.path=tmp_path/'patterns.json';manager.entries=[]
    monkeypatch.setattr(QInputDialog,'getItem',lambda *args:(args[3][0],True))
    monkeypatch.setattr(QInputDialog,'getText',lambda *args:('Example ROI set',True))
    manager.store()
    payload=json.loads(manager.path.read_text())
    assert payload['entries'][0]['project']['cells'][0]['physical_x']==pytest.approx(94)
    assert 'pixels' not in payload['entries'][0]
    manager.tree.setCurrentItem(manager.tree.topLevelItem(0));manager.remove()
    assert json.loads(manager.path.read_text())['entries']==[]
    window._saved_project_state=window.project.to_dict();window.close()


def test_cancel_save_during_close_keeps_editor_open(qtbot,monkeypatch):
    from PySide6.QtWidgets import QMessageBox,QFileDialog
    from mesc_reader_app.cell_map.window import CellMapWindow
    volume,project=volume_project();window=CellMapWindow();qtbot.addWidget(window)
    window.set_volume(volume,project.image_metadata,'test',project);window.show()
    monkeypatch.setattr(QMessageBox,'question',lambda *args:QMessageBox.StandardButton.Save)
    monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *args:('', ''))
    assert not window.close()
    assert window.isVisible()
    window._saved_project_state=window.project.to_dict();window.close()
