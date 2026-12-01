"""Acquired Chessboard tiles must survive partial analysis polygons in all readers."""
from copy import deepcopy
from pathlib import Path
from threading import Event
import csv,json
import h5py
import numpy as np
import pytest
from chessboard_three_roi_fixture import METADATA
from mesc_reader_app.models import MeasurementUnit,LogicalDatasetLayout
from mesc_reader_app.reader import ADAPTERS,analysis_rois,load_unit,traces,index_file
from mesc_reader_app.export import export_traces
from mesc_reader_app.femtoapi_source import native_attributes,preview_rois,write_cached_unit
from test_reference_first import repo

def unit(saved_count):
    meta=deepcopy(METADATA);meta['Roi']['rois']=meta['Roi']['rois'][:saved_count]
    attrs=native_attributes(meta['base'])
    for key,alias in [('CoordinateMap','CoordinateMapJSON'),('MultiRoiProtocol','MultiROIProtocolJSON'),('Roi','ROIJSON')]:attrs[alias]=json.dumps(meta[key])
    u=MeasurementUnit(Path('metadata-only'),'MSession_0/MUnit_3',0,3,8,'Chessboard','',False,[],attrs,
                      layout=LogicalDatasetLayout(0,5,8,24,'T'))
    u.measurement_rois=ADAPTERS[8].geometry(u);return u,meta

@pytest.mark.parametrize('saved_count',[0,1,2,3])
def test_all_sampled_tiles_retained_and_existing_masks_unchanged(saved_count):
    u,_=unit(saved_count);u.rois=analysis_rois(u)
    assert [r.number for r in u.rois]==[1,2,3]
    assert [r.bounds for r in u.rois]==[(0,8,0,8),(0,8,8,16),(0,8,16,24)]
    assert [r.pixel_count for r in u.rois]==[49]*saved_count+[64]*(3-saved_count)
    assert [r.source for r in u.rois]==['analysis']*saved_count+['measurement']*(3-saved_count)

def test_partial_mask_on_last_tile_keeps_measurement_order():
    u,_=unit(3);meta=json.loads(u.attributes['ROIJSON']);meta['rois']=meta['rois'][2:]
    u.attributes['ROIJSON']=json.dumps(meta);rois=analysis_rois(u)
    assert [r.number for r in rois]==[1,2,3] and [r.pixel_count for r in rois]==[64,64,49]

def test_api_preview_and_qc_geometry_use_same_complete_rois():
    u,meta=unit(1);u.layout=None;preview_rois(u,meta)
    assert len(u.measurement_rois)==len(u.rois)==3 and u.layout is None

def test_disk_snapshot_and_csv_keep_three_distinct_traces(tmp_path):
    u,meta=unit(1);channels=[]
    raw=np.concatenate([np.full((5,8,8),n,dtype='uint16') for n in (10,20,30)],axis=2)
    np.save(tmp_path/'channel_0.npy',raw)
    channels=[dict(index=0,name='UG',file='channel_0.npy')]
    meta['ChannelInfo']=dict(channels=[dict(channelIdx=0,name='UG',dataType='uint16',conversion=dict(type='LinearMapping',scale=1,offset=0))])
    manifest=dict(channels=channels,metadata=meta)
    path=tmp_path/'private.h5'
    with h5py.File(path,'x') as f:write_cached_unit(f,u.path,u.attributes,manifest,tmp_path)
    loaded=load_unit(index_file(path)[0]);assert not loaded.error
    time,values=traces(loaded,('UG',),Event())
    np.testing.assert_array_equal(values['UG'],np.tile([10,20,30],(5,1)))
    export_traces(loaded,('UG',),tmp_path/'traces.csv',None)
    with (tmp_path/'traces.csv').open() as f:rows=list(csv.reader(f))
    assert rows[0]==['t(ms)','ROI1_UG','ROI2_UG','ROI3_UG']
    np.testing.assert_allclose(np.asarray(rows[1:],float)[:,1:],np.tile([10,20,30],(5,1)))

def test_analysis_only_edit_invalidates_preview_without_base_change(repo,monkeypatch):
    r,api=repo;u=list(r.sources.values())[0].units[0];first=r.preview(u)
    original=api.unit_metadata
    def changed(handle,key):
        value=original(handle,key)
        if key=='Roi':return dict(rois=[],roiFormatVersion=2,revision='edited without new acquisition')
        return value
    monkeypatch.setattr(api,'unit_metadata',changed)
    holders=r.refresh(only_changes=True)
    assert holders is not None and not r.preview_cache
    refreshed=r.preview(holders[0].units[0])
    assert refreshed is not first and 'revision' in refreshed.attributes['ROIJSON']

def test_materialized_roi_cache_rechecked_before_export(repo,monkeypatch):
    r,api=repo;u=list(r.sources.values())[0].units[0];r.materialize(u)
    original=api.unit_metadata
    monkeypatch.setattr(api,'unit_metadata',lambda h,k:dict(rois=[],revision='new') if k=='Roi' else original(h,k))
    loaded=r.materialize(u)
    assert 'new' in loaded.attributes['ROIJSON']
