"""All acquired Line targets survive a partial saved MESc analysis-ROI list.
Synthetic geometry only; no specimen coordinates or native files are included.
"""
from copy import deepcopy
from pathlib import Path
from threading import Event
import csv
import json
import h5py
import numpy as np
import pytest
from mesc_reader_app.femtoapi_source import FemtoRepository,native_attributes,preview_rois
from mesc_reader_app.models import MeasurementUnit,LogicalDatasetLayout
from mesc_reader_app.reader import ADAPTERS,analysis_rois,traces
from mesc_reader_app.spike_qc.engine import from_unit
from mesc_reader_app.export import export_traces
from test_femtoapi_sources import FakeAPI


def metadata(selected=(0,14,15),samples=20):
    widths=[8+i%3 for i in range(21)];edges=np.r_[0,np.cumsum(widths)].astype(int)
    rois=[dict(lowerLeftFramePix=[int(a),0],upperRightFramePix=[int(b)-1,0]) for a,b in zip(edges[:-1],edges[1:])]
    geometry=[[[float(i*10),float(i*10+3)],[float(i*2),float(i*2)],[0.,0.]] for i in range(21)]
    mapping=dict(coordinateMapFormatVersion=2,mainPatternMapIdx=0,mapIdxs=[0],
        maps=[dict(patternIdx=1,measurementROIs=rois,driftEndPoints=geometry)])
    saved=dict(roiFormatVersion=2,rois=[dict(type='polygonXY',role='standard',label=str(i+1),
        firstZPlane=1,lastZPlane=1,vertices=[[(float(edges[i])+.3)*.5,0],[(float(edges[i+1])-.3)*.5,0]]) for i in selected])
    base=dict(uuid='synthetic-line-21',methodType='multiROILineScan',imageRole='measurement',isBeingRecorded=False,
        logicalDimSizes=[int(edges[-1]),samples],xDim=int(edges[-1]),yDim=samples,zDim=1,
        t0InMs=0.,tStepInMs=1.,backgroundImagePath='',pixelSizeX=[.5],pixelSizeY=[.5])
    protocol=dict(scanPatterns=dict(patterns=[{},dict(pixelSize=.5)]))
    return base,dict(CoordinateMap=mapping,MultiRoiProtocol=protocol,Roi=saved),edges


def spatial(selected=(0,14,15)):
    base,meta,edges=metadata(selected);attrs=native_attributes(base)
    for key,alias in [('CoordinateMap','CoordinateMapJSON'),('MultiRoiProtocol','MultiROIProtocolJSON'),('Roi','ROIJSON')]:attrs[alias]=json.dumps(meta[key])
    unit=MeasurementUnit(Path('NO_FILE_READ'),'/MSession_0/MUnit_2',0,2,6,'Line','',False,[],attrs,
        layout=LogicalDatasetLayout(1,20,1,int(edges[-1]),'T'))
    unit.measurement_rois=ADAPTERS[6].geometry(unit)
    return unit,meta,edges


@pytest.mark.parametrize('count',[0,1,3,7,20,21])
def test_line_keeps_all_twenty_one_acquired_targets(count):
    unit,_,_=spatial(tuple(range(count)));unit.rois=analysis_rois(unit)
    assert len(unit.measurement_rois)==len(unit.rois)==21
    assert [r.number for r in unit.rois]==list(range(1,22))
    assert [r.source for r in unit.rois]==['analysis']*count+['measurement']*(21-count)


def test_partial_line_masks_preserve_native_boundary_and_acquisition_order():
    unit,meta,edges=spatial((15,0,14));rois=analysis_rois(unit)
    assert len(rois)==21 and [r.number for r in rois if r.source=='analysis']==[1,15,16]
    for index in (0,14,15):
        assert rois[index].bounds==(0,1,max(0,int(edges[index])-1),int(edges[index+1])-1)
        np.testing.assert_array_equal(rois[index].outline,unit.measurement_rois[index].outline)
    assert rois[15].bounds!=unit.measurement_rois[15].bounds # Membership must not compare exact bounds.


def test_reference_preview_retains_twenty_one_geometry_targets():
    unit,meta,_=spatial();unit.layout=None;preview_rois(unit,meta)
    assert unit.layout is None and len(unit.measurement_rois)==len(unit.rois)==21
    assert any('18 sampled target' in w for w in unit.warnings)


class LineAPI(FakeAPI):
    def __init__(self,path):
        super().__init__(path);self.base,self.meta,self.edges=metadata()
        self.pixels=np.tile(np.concatenate([np.full(b-a,i+1,dtype='uint16') for i,(a,b) in enumerate(zip(self.edges[:-1],self.edges[1:]))]),(20,1))
    def unit_metadata(self,handle,key):
        if key in self.meta:return deepcopy(self.meta[key])
        return super().unit_metadata(handle,key)
    def query(self,method,*args):
        if method=='readRawChannelDataJSON':
            self.audit.append(dict(method=method,args=args));handle,origin,counts=args
            x,t=map(int,origin.split(','));w,n=map(int,counts.split(','))
            return self.pixels[t:t+n,x:x+w].reshape(-1).tolist()
        return super().query(method,*args)


@pytest.fixture
def repo(tmp_path,monkeypatch):
    from mesc_reader_app import femtoapi_source,femtoapi_transport
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path);monkeypatch.setattr(femtoapi_transport,'PROJECT_ROOT',tmp_path)
    native=tmp_path/'NATIVE_NOT_HDF5.mesc';native.write_bytes(b'NEVER OPEN THIS SOURCE')
    api=LineAPI(native);r=FemtoRepository(lambda:api);u=r.refresh()[0].units[0]
    yield r,api,u,native
    r.disconnect()


def test_disk_export_and_direct_binary_qc_share_all_twenty_one_traces(repo,monkeypatch,tmp_path):
    from mesc_reader_app.femtoapi_binary import client
    r,api,u,native=repo;loaded=r.materialize(u)
    assert not loaded.error and len(loaded.rois)==21
    time,expected=traces(loaded,('UG',),Event());reads=[]
    class Binary:
        def read_raw(self,handle,origin,counts,dtype):
            reads.append(handle);x,t=origin;w,n=counts
            return api.pixels[t:t+n,x:x+w].reshape(-1).copy()
        def query(self,method,*args):return dict(result=api.unit_metadata(*args) if method=='getUnitMetadata' else api.query(method,*args))
        def close(self):pass
    monkeypatch.setattr(client,'open_reader',lambda *a:(Binary(),'binary'))
    api.audit.clear();qc=from_unit(u,r,Event(),channel='UG',binary_only=True)
    assert len(qc.names)==len(qc.roi_geometry)==21 and qc.names[15]=='ROI16_UG'
    np.testing.assert_array_equal(qc.values,expected['UG'])
    assert reads and not any(a['method']=='readRawChannelDataJSON' for a in api.audit)
    export_traces(loaded,('UG',),tmp_path/'all.csv',None)
    with (tmp_path/'all.csv').open() as stream:rows=list(csv.reader(stream))
    assert len(rows[0])==22 and rows[0][-1]=='ROI21_UG'
    assert native.read_bytes()==b'NEVER OPEN THIS SOURCE'


def test_analysis_only_line_edit_invalidates_snapshot_cache(repo):
    r,api,u,_=repo;first=r.materialize(u);assert len(first.rois)==21
    api.meta['Roi']['rois']=api.meta['Roi']['rois'][:1]
    again=r.materialize(u)
    assert len(again.rois)==21 and len(json.loads(again.attributes['ROIJSON'])['rois'])==1
    assert [x.number for x in again.rois if x.source=='analysis']==[1]
