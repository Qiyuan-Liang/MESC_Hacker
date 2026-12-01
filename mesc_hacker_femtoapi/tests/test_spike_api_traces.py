"""Direct QC traces: parity, no unrelated channel/reference reads, guarded caches."""
from threading import Event
from copy import deepcopy
import numpy as np
import pytest
from mesc_reader_app.spike_qc.engine import from_unit,RecordingPending
from mesc_reader_app import femtoapi_source,femtoapi_transport
from mesc_reader_app.femtoapi_source import FemtoRepository
from test_reference_first import ReferenceAPI


class TwoChannelAPI(ReferenceAPI):
    def unit_metadata(self,handle,key):
        if key=='ChannelInfo':
            return {'channels':[dict(channelIdx=i,name=name,dataType='uint16',conversion=dict(type='LinearMapping',scale=2+i,offset=-10+i)) for i,name in enumerate(('UG','UR'))]}
        return deepcopy(super().unit_metadata(handle,key))
    def query(self,method,*args):
        if method=='readRawChannelDataJSON':
            values=super().query(method,*args)
            return (np.asarray(values)+100*int(args[0].split(',')[-1])).tolist()
        return super().query(method,*args)


@pytest.fixture
def repo(tmp_path,monkeypatch):
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path);monkeypatch.setattr(femtoapi_transport,'PROJECT_ROOT',tmp_path)
    live=tmp_path/'live.mesc';live.write_bytes(b'NEVER OPEN NATIVE SOURCE')
    api=TwoChannelAPI(live);r=FemtoRepository(lambda:api);u=r.refresh()[0].units[0]
    yield r,api,u,live
    r.disconnect()


@pytest.mark.parametrize('channel',['UG','UR'])
def test_direct_matches_established_reader_without_other_data(repo,channel):
    r,api,u,live=repo
    expected=from_unit(u,r,Event());api.audit.clear();stages=[]
    actual=from_unit(u,r,Event(),channel=channel,progress=lambda n,t:stages.append((n,t)))
    indices=[i for i,name in enumerate(expected.names) if name.endswith('_'+channel)]
    np.testing.assert_array_equal(actual.values,expected.values[:,indices]);np.testing.assert_array_equal(actual.time_ms,expected.time_ms)
    reads=[row for row in api.audit if row['method']=='readRawChannelDataJSON']
    index='0' if channel=='UG' else '1'
    assert reads and all(row['args'][0]==u.api_handle+','+index for row in reads)
    assert any('Transferring' in text for _,text in stages) and any('Converting' in text for _,text in stages)
    assert live.read_bytes()==b'NEVER OPEN NATIVE SOURCE'
    api.audit.clear();again=from_unit(u,r,Event(),channel=channel)
    np.testing.assert_array_equal(again.values,actual.values)
    assert not any(row['method']=='readRawChannelDataJSON' for row in api.audit)
    assert r.spike_qc_last_read_timings['cache_hit']


def test_direct_rejects_active_even_after_cache(repo):
    r,api,u,_=repo;from_unit(u,r,Event(),channel='UG');api.audit.clear();api.base['isBeingRecorded']=True
    with pytest.raises(RecordingPending):from_unit(u,r,Event(),channel='UG')
    assert not any(row['method']=='readRawChannelDataJSON' for row in api.audit)


def test_direct_rejects_wrong_pixel_count(repo,monkeypatch):
    r,api,u,_=repo;original=api.query
    monkeypatch.setattr(api,'query',lambda method,*args:[] if method=='readRawChannelDataJSON' else original(method,*args))
    with pytest.raises(ValueError,match='slab shape'):from_unit(u,r,Event(),channel='UG')


def test_direct_detects_roi_metadata_changed_during_transfer(repo,monkeypatch):
    r,api,u,_=repo;original=api.unit_metadata
    def changed(handle,key):
        value=original(handle,key)
        if key=='Roi' and any(row['method']=='readRawChannelDataJSON' for row in api.audit):value['extra']='changed'
        return value
    monkeypatch.setattr(api,'unit_metadata',changed)
    with pytest.raises(RecordingPending,match='metadata changed'):from_unit(u,r,Event(),channel='UG')


def test_direct_rank_two_line_matches_offline_roi_means(fixture_file,tmp_path,monkeypatch):
    import json
    from mesc_reader_app.reader import index_file,load_unit
    disk=load_unit(next(u for u in index_file(fixture_file) if u.method==6));expected=from_unit(disk,None,Event())
    class LineAPI(TwoChannelAPI):
        def __init__(self):
            super().__init__(tmp_path/'native.mesc');self.pixels=np.arange(35,dtype='uint16').reshape(7,5)
            self.base.update(methodType='multiROILineScan',logicalDimSizes=[5,7],t0InMs=2.,tStepInMs=.5,backgroundImagePath='')
        def unit_metadata(self,handle,key):
            if key=='CoordinateMap':return json.loads(disk.attributes['CoordinateMapJSON'])
            if key=='MultiRoiProtocol':return json.loads(disk.attributes['MultiROIProtocolJSON'])
            return super().unit_metadata(handle,key)
        def query(self,method,*args):
            if method=='readRawChannelDataJSON':
                self.audit.append(dict(method=method,args=args));handle,origin,counts=args
                x,t=map(int,origin.split(','));w,n=map(int,counts.split(','))
                return self.pixels[t:t+n,x:x+w].reshape(-1).tolist()
            return super().query(method,*args)
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path);api=LineAPI();r=FemtoRepository(lambda:api);u=r.refresh()[0].units[0]
    actual=from_unit(u,r,Event(),channel='UG')
    np.testing.assert_array_equal(actual.values,expected.values[:,:len(actual.names)])
    np.testing.assert_array_equal(actual.time_ms,expected.time_ms);r.disconnect()

def test_direct_uses_measurement_rois_when_analysis_roi_metadata_absent(repo,monkeypatch):
    r,api,u,_=repo;original=api.unit_metadata
    monkeypatch.setattr(api,'unit_metadata',lambda h,k:None if k=='Roi' else original(h,k))
    actual=from_unit(u,r,Event(),channel='UG')
    assert len(actual.names)==1
    np.testing.assert_array_equal(actual.values[:,0],api.pixels.mean(axis=(1,2))*2-10)
