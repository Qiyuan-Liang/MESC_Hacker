"""Actual-rank, bounded Line-scan read tests without an API connection.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import numpy as np
import json
from dataclasses import replace
import pytest
import h5py
from mesc_reader_app import femtoapi_transport as transport
from mesc_reader_app.femtoapi_source import write_cached_unit
from mesc_reader_app.femtoapi_source import preview_rois
from mesc_reader_app.reader import index_file,load_unit


class RankTwoAPI:
    def __init__(self):
        self.pixels=(np.arange(42*11905,dtype=np.uint32)%65536).astype('uint16').reshape(11905,42)
        self.audit=[]
    def unit_metadata(self,handle,key):
        if key=='BaseUnitMetadata':return dict(uuid='line-local',isBeingRecorded=False,logicalDimSizes=[42,11905])
        if key=='ChannelInfo':return dict(channels=[dict(channelIdx=0,name='UG',dataType='uint16')])
        raise ValueError('No raster viewport on Line data')
    def query(self,method,handle,origin,counts):
        assert method=='readRawChannelDataJSON'
        o=list(map(int,origin.split(',')));c=list(map(int,counts.split(',')))
        assert len(o)==len(c)==2
        assert np.prod(c)<=262144
        self.audit.append(dict(origin=o,counts=c))
        x,y=o;w,h=c
        return self.pixels[y:y+h,x:x+w].reshape(-1).tolist()


def test_real_rank_two_line_is_chunked_on_time_without_fabricated_z(tmp_path,monkeypatch):
    monkeypatch.setattr(transport,'PROJECT_ROOT',tmp_path)
    api=RankTwoAPI()
    folder,manifest=transport.download_recording(api,'11,0,1',require_viewport=False)
    array=np.load(folder/manifest['channels'][0]['file'])
    np.testing.assert_array_equal(array,api.pixels[None])
    assert manifest['status']=='export_verified'
    assert len(api.audit)>3
    assert manifest['channels'][0]['rowColumnSlabsMatch']
    # The private viewer snapshot must keep time on axis 1 for Line scans.
    with h5py.File(tmp_path/'private.h5','x') as out:
        write_cached_unit(out,'/MSession_0/MUnit_1',dict(MethodType=6,LogicalDimSizes=[42,11905]),manifest,folder)
        assert out['/MSession_0/MUnit_1/Channel_0'].shape==(1,11905,42)
        np.testing.assert_array_equal(out['/MSession_0/MUnit_1/Channel_0'][0],api.pixels)


class Socket:
    def send(self,text):self.text=text
    def recv(self):return '[7]'


def test_reader_allows_rank_two_but_rejects_mismatched_rank_and_oversize():
    api=transport.ReadOnlyFemtoAPI(Socket())
    assert api.query('readRawChannelDataJSON','11,0,1,0','0,0','1,1')==[7]
    with pytest.raises(ValueError,match='matching rank'):
        api.query('readRawChannelDataJSON','11,0,1,0','0,0','1,1,1')
    with pytest.raises(ValueError,match='1000000'):
        api.query('readRawChannelDataJSON','11,0,1,0','0,0','1001,1000')


def test_rank_two_line_preview_geometry_and_duration_need_no_trial_data(fixture_file):
    original=load_unit(next(u for u in index_file(fixture_file) if u.method==6))
    attrs=dict(original.attributes,LogicalDimSizes=[5,7])
    preview=replace(original,attributes=attrs,layout=None,rois=[],measurement_rois=[])
    metadata=dict(CoordinateMap=json.loads(attrs['CoordinateMapJSON']),MultiRoiProtocol=json.loads(attrs['MultiROIProtocolJSON']))
    preview_rois(preview,metadata)
    assert preview.layout is None
    assert [r.pixel_count for r in preview.measurement_rois]==[2,3]
    assert preview.duration_s==pytest.approx(.0035)
    assert not preview.trace_capable

def test_140_pixel_line_transfers_more_than_one_million_time_samples(tmp_path,monkeypatch):
    monkeypatch.setattr(transport,'PROJECT_ROOT',tmp_path)
    class WideLineAPI(RankTwoAPI):
        def __init__(self):
            super().__init__();self.pixels=(np.arange(140*11905,dtype=np.uint32)%65536).astype('uint16').reshape(11905,140)
        def unit_metadata(self,handle,key):
            data=super().unit_metadata(handle,key)
            return dict(data,logicalDimSizes=[140,11905],methodType='multiROILineScan') if key=='BaseUnitMetadata' else data
    api=WideLineAPI();folder,manifest=transport.download_recording(api,'11,0,4',require_viewport=False)
    np.testing.assert_array_equal(np.load(folder/manifest['channels'][0]['file']),api.pixels[None])
    assert manifest['status']=='export_verified'
    assert max(np.prod(item['counts']) for item in api.audit)<=262144
