# Mandatory: Do not modify ANY existing MES program, code, or installation file.
import csv
import json
from threading import Event

import h5py
import numpy as np
import pytest
import tifffile
from scipy.spatial.transform import Rotation

from mesc_reader_app.export import export_batch, safe_name
from mesc_reader_app.models import CancelledError, ExportRequest, Viewport
from mesc_reader_app.reader import index_file, load_unit, mean_traces, project, traces, iter_chunks
from mesc_reader_app.trace_view import trace_envelope


def test_line_layout_conversion_and_unequal_rois(fixture_file):
    u = load_unit(index_file(fixture_file)[0])
    assert not u.error
    assert (u.layout.samples,u.layout.height,u.layout.width) == (7,1,5)
    assert [r.pixel_count for r in u.rois] == [2,3]
    t, values = traces(u,('UG','UR'))
    np.testing.assert_allclose(t,[.002+i*.0005 for i in range(7)])
    np.testing.assert_allclose(values['UG'][:,0],np.arange(7)*10-9)
    np.testing.assert_allclose(values['UG'][:,1],np.arange(7)*10-4)
    np.testing.assert_allclose(values['UR'], values['UG']+200)
    np.testing.assert_allclose(u.rois[0].center,[11,20,30])


def test_saved_analysis_subset_keeps_other_acquired_line(fixture_file):
    with h5py.File(fixture_file,'r+') as f:
        f['MSession_0/MUnit_2'].attrs['ROIJSON']=json.dumps({'rois':[{'type':'polygonXY','vertices':[[2.5,0],[4.1,0]],'label':'cell'}]})
    u=load_unit(index_file(fixture_file)[0])
    assert len(u.rois)==2
    assert u.rois[0].source=='measurement' and u.rois[0].pixel_count==2
    assert u.rois[1].source=='analysis' and u.rois[1].pixel_count==2
    np.testing.assert_array_equal(traces(u,('UG',))[1]['UG'][0],[-9,-3])


def test_bad_analysis_fallback_and_bad_map(fixture_file):
    with h5py.File(fixture_file,'r+') as f:
        g=f['MSession_0/MUnit_2']
        g.attrs['ROIJSON']=json.dumps({'rois':[{'type':'unknown'}]})
    u=load_unit(index_file(fixture_file)[0])
    assert u.warnings and len(u.rois)==2 and u.rois[0].source=='measurement'
    with h5py.File(fixture_file,'r+') as f:
        g=f['MSession_0/MUnit_2']; cm=json.loads(g.attrs['CoordinateMapJSON'])
        cm['maps'][0]['measurementROIs'][0]['upperRightFramePix']=[50,1]
        g.attrs['CoordinateMapJSON']=json.dumps(cm)
    u=load_unit(index_file(fixture_file)[0])
    assert 'outside' in u.error
    assert u.metadata


def test_rotated_viewport():
    rot=Rotation.from_euler('zyx',[37,22,-13],degrees=True)
    v=Viewport(np.array([10.,20.,30.]),rot.as_quat(),200,100,400,300)
    xyz=rot.apply([[40,20,0],[100,50,0]])+v.translation
    np.testing.assert_allclose(project(v,xyz),[[80,60],[200,150]],atol=1e-10)


@pytest.mark.parametrize('method', [8,9,10])
def test_area_adapters(fixture_file, method):
    with h5py.File(fixture_file,'r+') as f:
        g=f['MSession_0/MUnit_2']; g.attrs['MethodType']=method
        for i in range(2):
            del g[f'Channel_{i}']
            g.create_dataset(f'Channel_{i}', data=np.ones((7,3,4),dtype=np.uint16)*10)
        g.attrs['CoordinateMapJSON']=json.dumps({'mainPatternMapIdx':1,'maps':[{'measurementROIs':[{'lowerLeftFramePix':[1,1],'upperRightFramePix':[4,3]}],
            'contours':[[[4,4,0,0],[0,3,3,0],[30,30,30,30]]]}]})
        g.attrs['MultiROIProtocolJSON']=json.dumps({'protocol':{'scanners':{'mainPatternIndex':1}},'scanPatterns':{'patterns':[{'pixelSizeX':1,'pixelSizeY':1}]}})
    u=load_unit(index_file(fixture_file)[0])
    assert u.error is None and u.experimental
    assert u.rois[0].coordinates.shape==(3,4,3)
    np.testing.assert_allclose(u.rois[0].center,[2,1.5,30])
    np.testing.assert_allclose(traces(u,('UG',))[1]['UG'],10)


def test_exports_reopen_and_no_overwrites(fixture_file,tmp_path):
    units=index_file(fixture_file)[:1]
    request=ExportRequest(units,tmp_path/'exports',raw=('UG','UR'),reference_formats=('tiff',))
    result=export_batch(request)
    assert not result.messages
    assert len(result.files)==6
    assert (request.directory/'references'/'A_test_metadata.json').exists()
    with (request.directory/'A_test.csv').open() as f:
        rows=list(csv.reader(f))
    assert rows[0]==['t(ms)','ROI1_UG','ROI2_UG','ROI1_UR','ROI2_UR']
    assert rows[1]==['2.000000','-9.0000','-4.0000','191.0000','196.0000']
    np.testing.assert_allclose([float(row[0]) for row in rows[1:]], 2+np.arange(7)*.5)
    with (request.directory/'A_test_time_offsets.csv').open() as f:
        offsets=list(csv.reader(f))
    assert offsets[0]==['ROI','Packed_pixel_start','Packed_pixel_stop_exclusive','Packed_center_fraction','Offset_ms']
    np.testing.assert_allclose([float(row[-1]) for row in offsets[1:]],[.1,.35])
    with tifffile.TiffFile(request.directory/'A_test_raw.ome.tiff') as f:
        assert f.series[0].axes=='CTYX'
        assert f.asarray().shape==(2,7,1,5)
        np.testing.assert_allclose(f.asarray()[0,0,0],[-10,-8,-6,-4,-2])
        assert 'Name="UG"' in f.ome_metadata and 'TimeIncrement="0.0005"' in f.ome_metadata
    with tifffile.TiffFile(request.directory/'references'/'A_test_reference.ome.tiff') as f:
        assert f.asarray().shape==(2,20,20)
    with (request.directory/'A_test_coordinates.csv').open() as f:
        coord=list(csv.reader(f))
    assert coord[1][3:]==['1.000000','20.000000','11.000000','20.000000','30.000000']
    again=export_batch(request)
    assert len(again.files)==6 and not set(result.files)&set(again.files)


def test_cancel_and_unsupported(fixture_file,tmp_path):
    cancel=Event(); cancel.set()
    with pytest.raises(CancelledError): index_file(fixture_file,cancel)
    result=export_batch(ExportRequest(index_file(fixture_file),tmp_path/'export'),cancel)
    assert result.cancelled and not result.files
    with h5py.File(fixture_file,'r+') as f:
        f['MSession_0/MUnit_2'].attrs['MethodType']=12
    u=load_unit(index_file(fixture_file)[0])
    assert 'not supported' in u.error and u.metadata
    assert safe_name('CON')=='_CON'
    assert safe_name('test:\\path?')=='test__path_'


def test_peak_envelope(fixture_file):
    u=load_unit(index_file(fixture_file)[0])
    t,y=trace_envelope(u,('UG',),0,7,None,max_bins=2)
    assert len(t)==4
    np.testing.assert_allclose(y['UG'][:,0],[-9,21,31,51])


def test_real_sample(real_file):
    units=index_file(real_file)
    assert len(units)==139 and sum(u.background for u in units)==68
    loaded=[load_unit(u) for u in units if not u.background]
    assert len(loaded)==71 and all(not u.error for u in loaded)
    u=next(u for u in loaded if u.unit==3)
    assert u.comment=='Hyper' and u.layout.samples==41667
    assert u.interval_s==pytest.approx(.00024)
    ur=next(c for c in u.channels if c.name=='UR')
    chunk=next(iter_chunks(u,ur,stop=1))[1]
    assert mean_traces(chunk,u.measurement_rois)[0,0]==pytest.approx(-211.107142857)
    assert u.rois[0].source=='analysis' and u.rois[0].pixel_count==55
    z=next(u for u in loaded if u.unit==1)
    assert (z.layout.samples,z.layout.width,z.layout.height)==(44,496,496)
    assert z.viewport.width_um/z.viewport.width_px==pytest.approx(.8064516)
    assert (z.attributes['MaxZ']-z.attributes['MinZ'])/(z.layout.samples-1)==5
