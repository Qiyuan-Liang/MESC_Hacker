"""Main viewer transfer: binary parity, lifecycle, yielding and source guards."""
import json
import numpy as np
import pytest
from test_spike_api_traces import repo
from test_spike_binary import FakeBinary
from mesc_reader_app import femtoapi_transport as transport
from mesc_reader_app.femtoapi_binary import pixels
from mesc_reader_app.femtoapi_binary.client import FemtoAPIBusy


def install(monkeypatch,api,client):
    monkeypatch.setattr(pixels,'ReadOnlyFemtoAPI',type(api))
    monkeypatch.setattr(pixels,'open_reader',lambda *args:(client,'binary'))


@pytest.mark.parametrize('disconnect',[False,True])
def test_main_download_binary_or_disconnect_fallback_matches_all_channels(repo,monkeypatch,disconnect):
    r,api,u,live=repo;client=FakeBinary(api,disconnect);install(monkeypatch,api,client)
    folder,manifest=transport.download_recording(api,u.api_handle,chunk_planes=2)
    for c in manifest['channels']:
        actual=np.load(folder/c['file'])
        np.testing.assert_array_equal(actual,api.pixels+100*c['index'])
        assert c['rowColumnSlabsMatch'] and c['reloadedArrayMatches']
    assert manifest['status']=='export_verified' and client.closed
    assert ('fallback' in manifest['transfer']['transport'])==disconnect
    assert live.read_bytes()==b'NEVER OPEN NATIVE SOURCE'


def test_main_busy_server_yields_without_json_fallback(repo,monkeypatch):
    r,api,u,_=repo
    class Busy(FakeBinary):
        def read_raw(self,*args):raise FemtoAPIBusy('Server is busy!')
    client=Busy(api);install(monkeypatch,api,client);api.audit.clear()
    with pytest.raises(FemtoAPIBusy):transport.download_recording(api,u.api_handle)
    assert client.closed
    assert not any(a['method']=='readRawChannelDataJSON' for a in api.audit)


def test_main_active_target_rejected_before_binary_connection(repo,monkeypatch):
    r,api,u,_=repo;api.base['isBeingRecorded']=True
    def forbidden(*args):raise AssertionError('Must not open a bulk reader for an active target')
    monkeypatch.setattr(pixels,'RawPixels',forbidden)
    with pytest.raises(ValueError,match='inactive'):transport.download_recording(api,u.api_handle)


def test_main_file_reuse_cannot_publish_snapshot(repo,monkeypatch):
    r,api,u,_=repo;client=FakeBinary(api);install(monkeypatch,api,client)
    original=client.read_raw
    def changed(*args):
        result=original(*args);api.file['uuid']='changed-file';return result
    client.read_raw=changed
    with pytest.raises(ValueError,match='file identity'):transport.download_recording(api,u.api_handle)
    assert client.closed
    manifests=list((transport.PROJECT_ROOT/'runtime').rglob('manifest.json'))
    assert manifests and all(json.loads(p.read_text())['status']=='incomplete' for p in manifests)


def test_pixel_session_rejects_channel_from_another_recording(repo):
    r,api,u,_=repo
    with pixels.RawPixels(api,u.api_handle,api.base) as reader:
        with pytest.raises(ValueError,match='outside the pinned'):reader.read('11,0,99,0',[0,0,0],[1,1,1],'uint16')


def test_saved_stack_slice_uses_binary_without_changing_geometry(repo,monkeypatch):
    from mesc_reader_app.stack_reference import read_stack_plane
    r,api,u,_=repo;api.base.update(methodType='zStack',minZ=0,maxZ=5)
    client=FakeBinary(api);install(monkeypatch,api,client);api.audit.clear()
    arrays,names,pitch,viewport,selection=read_stack_plane(api,u.api_handle,api.base,1)
    np.testing.assert_array_equal(arrays,np.stack([api.pixels[1],api.pixels[1]+100]))
    assert names==['UG','UR'] and pitch==[.5,.5]
    np.testing.assert_allclose(viewport['geomTransTransl'],[0,0,-11995])
    assert selection['planeIndex0']==1 and client.closed
    assert all(a['args'][1].split(',')[-1]=='1' for a in api.audit if a['method']=='readRawChannelDataJSON')


def test_saved_stack_slice_rejects_active_before_pixel_session(repo,monkeypatch):
    from mesc_reader_app import stack_reference
    r,api,u,_=repo;api.base.update(methodType='zStack',isBeingRecorded=True)
    def forbidden(*args):raise AssertionError('Active reference must not be read')
    monkeypatch.setattr(stack_reference,'RawPixels',forbidden)
    with pytest.raises(ValueError,match='inactive'):stack_reference.read_stack_plane(api,u.api_handle,api.base,0)
