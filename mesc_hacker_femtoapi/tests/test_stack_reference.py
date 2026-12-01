"""Selected-plane identity, physical coordinates and GUI wiring, offline only.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import pytest
from mesc_reader_app import match_reference


class API:
    def __init__(self):
        self.reads=[];self.closed=False
        self.pixels=np.arange(2*5*3*4,dtype=np.uint16).reshape(2,5,3,4)
        self.base=dict(uuid='stack-id',isBeingRecorded=False,methodType='zStack',logicalDimSizes=[4,3,5],
            pixelSizeX=[1.],pixelSizeY=[1.],pixelSizeZ=[2.],minZ=0,maxZ=8)
        self.viewport=dict(width=4,height=3,geomTransRot=[0,0,0,1],geomTransTransl=[10,20,-100])
    def connect(self):return self
    def close(self):self.closed=True
    def unit_metadata(self,handle,item):
        assert handle=='12,0,0'
        return dict(BaseUnitMetadata=self.base,ReferenceViewport=dict(viewports=[self.viewport]),
            ChannelInfo=dict(channels=[dict(channelIdx=i,name=n,dataType='uint16') for i,n in enumerate(['UG','UR'])]))[item]
    def query(self,method,*args):
        if method=='getFileMetadata':return dict(uuid='file-id')
        assert method=='readRawChannelDataJSON'
        self.reads.append(args);x,y,z=map(int,args[1].split(','));nx,ny,nz=map(int,args[2].split(','))
        return self.pixels[int(args[0].split(',')[-1]),z:z+nz,y:y+ny,x:x+nx].ravel().tolist()


def test_exact_selected_stack_plane_is_read_without_downloading_other_planes(tmp_path,monkeypatch):
    monkeypatch.setattr(match_reference,'PROJECT_ROOT',tmp_path);api=API()
    r=match_reference.fetch_reference('12,0,0',factory=lambda:api,plane_index0=3,
        expected={'12,0,0':dict(unitUuid='stack-id',fileUuid='file-id')})
    np.testing.assert_array_equal(r['pixels'],api.pixels[:,3])
    assert all(args[1].split(',')[-1]=='3' and args[2].split(',')[-1]=='1' for args in api.reads)
    assert r['identity']['selection']['planeNumber1']==4
    np.testing.assert_allclose(r['identity']['selection']['planeCenterXYZ_um'],[12,21.5,-94])
    assert api.closed and api.viewport['geomTransTransl']==[10,20,-100]


@pytest.mark.parametrize('index',[None,-1,5,True,1.5])
def test_invalid_or_missing_plane_never_defaults_to_first_plane(tmp_path,monkeypatch,index):
    monkeypatch.setattr(match_reference,'PROJECT_ROOT',tmp_path);api=API()
    with pytest.raises(ValueError):match_reference.fetch_reference('12,0,0',factory=lambda:api,plane_index0=index)
    assert not api.reads and api.closed


def test_active_and_stale_stack_rejected_before_pixels(tmp_path,monkeypatch):
    monkeypatch.setattr(match_reference,'PROJECT_ROOT',tmp_path)
    for active,pin in [(True,{}),(False,dict(unitUuid='stale'))]:
        api=API();api.base['isBeingRecorded']=active
        with pytest.raises(ValueError):match_reference.fetch_reference('12,0,0',factory=lambda:api,plane_index0=2,expected={'12,0,0':pin})
        assert not api.reads


def test_match_dialog_pins_main_viewer_selected_z_plane(qtbot,monkeypatch):
    from types import SimpleNamespace
    from mesc_reader_app.femto_window import FemtoMainWindow
    w=FemtoMainWindow();qtbot.addWidget(w);w.connection_timer.stop()
    unit=SimpleNamespace(title='stack',api_handle='12,0,0',method=2,channels=[])
    w.current_unit=unit;w.units=[unit];w.match_fov_button.setEnabled(True)
    monkeypatch.setattr(w,'update_femto_state',lambda:None)
    w.frame_number.blockSignals(True);w.frame_number.setRange(1,5);w.frame_number.setValue(4);w.frame_number.blockSignals(False)
    w.match_fov();d=w.matching_dialog
    assert d.reference_plane_index0==3 and 'Z plane 4' in d.reference_label.text()
    assert d.banner.isHidden() and d.recorded_preview_group.isHidden() and d.job is None
    assert d.parentWidget() is None and not d.isModal()
    w.show()
    w.showMinimized()
    assert w.isMinimized() and not d.isMinimized()
    w.showNormal()
    d.showMinimized()
    assert d.isMinimized() and not w.isMinimized()
    d.close();w.current_unit=None;w.units=[];w.close()


def test_viewer_only_loads_recordings_without_assembling_microscope_controls(qtbot, fixture_file, monkeypatch):
    from mesc_reader_app.femto_window import FemtoMainWindow
    from mesc_reader_app import match_runtime

    def forbidden(*args, **kwargs):
        pytest.fail('Viewer-only mode must not assemble a microscope service.')

    monkeypatch.setattr(match_runtime, 'services_for', forbidden)
    window = FemtoMainWindow(viewer_only=True)
    qtbot.addWidget(window)
    window.connection_timer.stop()
    window.open_file(fixture_file)
    qtbot.waitUntil(lambda: window.current_unit is not None and bool(window.images), timeout=20000)
    assert window.windowTitle().endswith('Viewer only')
    assert not window.match_fov_button.isEnabled()
    window.match_fov()
    window.load_translated_rois(None, None)
    assert window.matching_dialog is None and window.roi_load_worker is None
    window.close()


def test_open_mesc_reference_uses_selected_slice_without_browser_connection(qtbot, fixture_file, tmp_path, monkeypatch):
    import h5py
    from mesc_reader_app.femto_window import FemtoMainWindow
    from mesc_reader_app import match_runtime

    movie = np.arange(1200, dtype=np.uint16).reshape(3, 20, 20)
    with h5py.File(fixture_file, 'r+') as file:
        group = file['MSession_1/MUnit_0']
        group.attrs.update(MethodType=2, ImageRole=0, ZDim=3, MinZ=30., MaxZ=38.)
        for i in range(2):
            del group[f'Channel_{i}']
            group.create_dataset(f'Channel_{i}', data=movie + i)
        del file['MSession_0']
    monkeypatch.setattr(match_reference, 'PROJECT_ROOT', tmp_path)
    received = {}

    def services(handle, identities, **kwargs):
        received.update(kwargs)
        return None

    monkeypatch.setattr(match_runtime, 'services_for', services)
    w = FemtoMainWindow()
    qtbot.addWidget(w)
    w.connection_timer.stop()
    w.open_file(fixture_file)
    qtbot.waitUntil(lambda: w.match_fov_button.isEnabled())
    assert not w.femto_connected
    w.frame_number.setValue(3)
    w.match_fov()
    reference = received['reference_loader']()
    np.testing.assert_array_equal(reference['pixels'][0], movie[2])
    assert reference['identity']['viewport']['geomTransTransl'] == [10, 20, 38]
    assert reference['identity']['selection']['planeNumber1'] == 3
    w.close()
