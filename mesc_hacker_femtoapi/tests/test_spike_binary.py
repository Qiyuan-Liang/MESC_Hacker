"""Offline binary safeguards and provisional-to-final acquisition data checks."""
from threading import Event
import numpy as np
import pytest
from test_spike_api_traces import repo
from mesc_reader_app.femtoapi_binary import client as binary_client
from mesc_reader_app.spike_qc import active_capture
from mesc_reader_app.femtoapi_binary.helper import validate_request
from mesc_reader_app.spike_qc.engine import from_unit


@pytest.mark.parametrize('payload',[
    dict(method='start',args=[]),dict(method='setUnitMetadata',args=['11,0,2','BaseUnitMetadata','{}']),
    dict(method='getUnitMetadata',args=['11,0,2','Device']),
    dict(method='getFileMetadata',args=['11);start()']),
    dict(method='readRawChannelDataToClientsBlob',args=['11,0,2,0','0,0','1001,1000']),
    dict(method='readRawChannelDataToClientsBlob',args=['11,0,2,0','0,0','1,0']),
    dict(method='readRawChannelDataToClientsBlob',args=['11,0,2,0','0,0,0','1,1']),
])
def test_helper_rejects_unsafe_or_unbounded_requests(payload):
    with pytest.raises(ValueError):validate_request(payload)


class FakeBinary:
    def __init__(self,api,fail=False):self.api=api;self.closed=False;self.fail=fail;self.reads=0
    def read_raw(self,handle,origin,counts,dtype):
        self.reads+=1
        if self.fail:raise EOFError('disconnected')
        return np.asarray(self.api.query('readRawChannelDataJSON',handle,','.join(map(str,origin)),','.join(map(str,counts))))
    def query(self,method,*args):
        return dict(result=self.api.unit_metadata(*args) if method=='getUnitMetadata' else self.api.query(method,*args))
    def close(self):self.closed=True


@pytest.mark.parametrize('disconnect',[False,True])
def test_binary_and_disconnect_fallback_preserve_roi_means(repo,monkeypatch,disconnect):
    r,api,u,live=repo;client=FakeBinary(api,disconnect)
    monkeypatch.setattr(binary_client,'open_reader',lambda *args:(client,'binary'))
    result=from_unit(u,r,Event(),channel='UG')
    np.testing.assert_array_equal(result.values[:,0],api.pixels.mean(axis=(1,2))*2-10)
    assert client.closed and client.reads
    assert ('fallback' in r.spike_qc_last_read_timings['transport'])==disconnect
    assert live.read_bytes()==b'NEVER OPEN NATIVE SOURCE'


def test_grabs_growing_active_prefix_once_then_verifies_complete_data(repo,monkeypatch):
    r,api,u,_=repo;api.base.update(isBeingRecorded=True,logicalDimSizes=[4,3,1])
    monkeypatch.setattr(active_capture,'open_reader',lambda *args:(FakeBinary(api),'binary'))
    message=active_capture.grab(u,r,Event())
    assert '1 samples retained / 1 API-exposed' in message
    count=len(api.audit);active_capture.grab(u,r,Event())
    assert not any(a['method']=='readRawChannelDataJSON' for a in api.audit[count:])
    api.base['logicalDimSizes']=[4,3,2]
    assert '2 samples retained' in active_capture.grab(u,r,Event())
    reads=[a for a in api.audit if a['method']=='readRawChannelDataJSON']
    assert [a['args'][1] for a in reads]==['0,0,0','0,0,1']
    api.base['isBeingRecorded']=False
    actual=from_unit(u,r,Event(),channel='UG')
    assert r.spike_qc_last_read_timings['acquisition_prefetched_samples']==2
    assert r.spike_qc_last_read_timings['acquisition_prefix_verified']
    np.testing.assert_array_equal(actual.values[:,0],api.pixels.mean(axis=(1,2))*2-10)
    assert r not in active_capture.CAPTURES


def test_changed_provisional_pixels_never_replace_verified_final_data(repo,monkeypatch):
    r,api,u,_=repo;api.base['isBeingRecorded']=True
    monkeypatch.setattr(active_capture,'open_reader',lambda *args:(FakeBinary(api),'binary'))
    active_capture.grab(u,r,Event());api.pixels+=5;api.base['isBeingRecorded']=False
    actual=from_unit(u,r,Event(),channel='UG')
    assert r.spike_qc_last_read_timings['acquisition_prefix_verified'] is False
    np.testing.assert_array_equal(actual.values[:,0],api.pixels.mean(axis=(1,2))*2-10)


def test_provisional_read_rejects_reused_handle_before_pixels(repo):
    r,api,u,_=repo;api.base.update(isBeingRecorded=True,uuid='reused');api.audit.clear()
    with pytest.raises(ValueError,match='identity'):active_capture.grab(u,r,Event())
    assert not any(a['method']=='readRawChannelDataJSON' for a in api.audit)


def test_binary_header_mismatch_cannot_be_silently_reinterpreted():
    client=object.__new__(binary_client.BinaryClient)
    client.query=lambda *args:dict(result=dict(size=[4,3,1],channelDataType='double'),data='')
    with pytest.raises(ValueError,match='dimensions/type'):client.read_raw('11,0,2,0',[0,0,0],[4,3,1],'uint16')


def test_active_acquisition_does_not_fall_back_to_json(repo,monkeypatch):
    r,api,u,_=repo;api.base['isBeingRecorded']=True;api.audit.clear()
    monkeypatch.setattr(active_capture,'open_reader',lambda *args:(None,'unavailable'))
    assert 'deferring pixel transfer until completion' in active_capture.grab(u,r,Event())
    assert not any(a['method']=='readRawChannelDataJSON' for a in api.audit)


def test_qc_busy_server_defers_without_heavy_json_fallback(repo,monkeypatch):
    from mesc_reader_app.spike_qc.engine import RecordingPending
    r,api,u,_=repo
    class Busy(FakeBinary):
        def read_raw(self,*args):raise binary_client.FemtoAPIBusy('Server is busy!')
    client=Busy(api);api.audit.clear()
    monkeypatch.setattr(binary_client,'open_reader',lambda *args:(client,'binary'))
    with pytest.raises(RecordingPending,match='yielding'):from_unit(u,r,Event(),channel='UG')
    assert client.closed and not any(a['method']=='readRawChannelDataJSON' for a in api.audit)
