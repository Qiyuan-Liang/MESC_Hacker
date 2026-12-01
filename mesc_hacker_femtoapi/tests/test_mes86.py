# Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""MES coordinate-map v2 compatibility, retaining the v1 regression suite."""
import json
from pathlib import Path

import h5py
import numpy as np
import pytest
import tifffile
from scipy.spatial.transform import Rotation

from mesc_reader_app.file_access import Snapshot, signature
from mesc_reader_app.reader import index_file, load_unit, traces, ChessboardAdapter
from mesc_reader_app.models import ExportRequest
from mesc_reader_app.export import export_batch


def test_null_hdf5_attributes_export(fixture_file,tmp_path):
    with h5py.File(fixture_file,'r+') as f:
        f['MSession_0/MUnit_2'].attrs['EmptyMetadata']=h5py.Empty('f8')
    result=export_batch(ExportRequest(index_file(fixture_file)[:1],tmp_path))
    assert not result.messages
    report=json.loads(next(p for p in result.files if p.suffix=='.json').read_text())
    assert report['metadata']['recording']['attributes']['EmptyMetadata'] is None


@pytest.fixture(scope='module')
def mes86_snapshot():
    source=Path(__file__).resolve().parents[1]/'sample_data/20260903_B10_ASAP7_tri_MZ_puff.mesc'
    if not source.exists():
        pytest.skip('Optional MES 8.6 recording is not present')
    before=signature(source)
    snapshot=Snapshot(source)
    yield snapshot
    snapshot.close()
    assert signature(source)==before


def test_mes86_inventory_and_all_temporal_units(mes86_snapshot):
    units=mes86_snapshot.units
    assert len(units)==136
    assert sum(u.background for u in units)==81
    assert all(u.background for u in units if u.session==1)
    for u in units:
        if u.method not in (6,8): continue
        loaded=load_unit(u)
        assert not loaded.error,loaded.error
        assert not loaded.experimental
        assert loaded.rois and loaded.reference_path and loaded.viewport
        assert loaded.layout.samples==u.channels[0].shape[1 if u.method==6 else 0]
    multicube=load_unit(units[0])
    assert 'not supported' in multicube.error and multicube.metadata


def test_mes86_line_rois_match_femtonics_exports(mes86_snapshot):
    examples=Path(__file__).resolve().parents[1]/'sample_data/example_exports'
    for number, unit_number in ((2,27),(3,29),(4,31)):
        unit=load_unit(next(u for u in mes86_snapshot.units if u.session==0 and u.unit==unit_number))
        native=np.loadtxt(examples/f'Tri_puff_{number}.csv',delimiter=',',skiprows=1)
        time,values=traces(unit,('UG',))
        np.testing.assert_allclose(time*1000,native[:,0]*1000,atol=5e-7)
        np.testing.assert_allclose(values['UG'],native[:,1:],atol=5.1e-5)
        assert [r.bounds for r in unit.rois]==[(0,1,0,31),(0,1,31,63),(0,1,63,87)]
        assert [r.pixel_count for r in unit.rois]==[31,32,24]


def test_mes86_chessboard_packed_rois_and_exports(mes86_snapshot,tmp_path):
    units=[u for u in mes86_snapshot.units if u.method==8]
    result=export_batch(ExportRequest(units,tmp_path,raw=('UG','UR'),reference_formats=('png','tiff')))
    assert not result.messages,result.messages
    assert len(result.files)==12
    for u in units:
        u=load_unit(u)
        assert [r.bounds for r in u.measurement_rois]==[(0,10,0,10),(0,10,10,20),(0,10,20,30)]
        assert [r.pixel_count for r in u.measurement_rois]==[100,100,100]
        # Preserve the existing analysis-ROI convention, distinct from measurement bounds.
        assert [r.pixel_count for r in u.rois]==[81,81,81]
        centers=np.asarray(json.loads(u.attributes['MultiROIProtocolJSON'])['scanPatterns']['patterns'][1]['centerPoints']).T
        np.testing.assert_allclose([r.center for r in u.measurement_rois],centers,atol=1e-9)
        time,values=traces(u,('UG','UR'))
        base=u.comment or f'MSession_{u.session}_MUnit_{u.unit}'
        csv=np.loadtxt(tmp_path/f'{base}.csv',delimiter=',',skiprows=1)
        np.testing.assert_allclose(csv[:,0],time*1000,atol=5e-7)
        with h5py.File(u.file,'r') as file, tifffile.TiffFile(tmp_path/f'{base}_raw.ome.tiff') as tf:
            assert tf.series[0].axes=='CTYX'
            pixels=tf.asarray()
            assert pixels.shape==(2,u.layout.samples,10,30)
            assert 'Name="UG"' in tf.ome_metadata and 'Name="UR"' in tf.ome_metadata
            for ci,c in enumerate(u.channels):
                original=file[u.path][c.key][:].astype(float)*c.scale+c.offset
                np.testing.assert_array_equal(pixels[ci],original.astype('float32'))
                # Each saved inset analysis polygon selects index 1..9 in its tile.
                expected=np.stack([original[:,1:10,10*i+1:10*i+10].mean((1,2)) for i in range(3)],axis=1)
                np.testing.assert_allclose(values[c.name],expected)
                np.testing.assert_allclose(csv[:,1+3*ci:4+3*ci],expected,atol=5.1e-5)


def test_v2_nonzero_map_and_pattern_indices(fixture_file):
    with h5py.File(fixture_file,'r+') as f:
        g=f['MSession_0/MUnit_2']
        old=json.loads(g.attrs['CoordinateMapJSON'])['maps'][0]
        for roi in old['measurementROIs']:
            for k in ('lowerLeftFramePix','upperRightFramePix'):
                roi[k]=[x-1 for x in roi[k]]
        old['patternIdx']=1
        g.attrs['CoordinateMapJSON']=json.dumps(dict(coordinateMapFormatVersion=2,mainPatternMapIdx=1,maps=[{},old],sections=[dict(mapIdxs=[1,1])]))
        g.attrs['MultiROIProtocolJSON']=json.dumps(dict(protocol=dict(protocolFormatVersion=2,mainPatternIndex=1,scanners=[dict(name='AO1')]),scanPatterns=dict(patterns=[dict(pixelSize=99),dict(pixelSize=1)])))
    u=load_unit(index_file(fixture_file)[0])
    assert not u.error
    assert [r.pixel_count for r in u.rois]==[2,3]
    assert u.rois[0].pixel_size==(1.,1.)
    with h5py.File(fixture_file,'r+') as f:
        g=f[u.path]; data=json.loads(g.attrs['CoordinateMapJSON'])
        data['sections'][0]['mapIdxs']=[0,1]
        g.attrs['CoordinateMapJSON']=json.dumps(data)
    assert 'Time-varying' in load_unit(index_file(fixture_file)[0]).error
    with h5py.File(fixture_file,'r+') as f:
        data['coordinateMapFormatVersion']=99
        f[u.path].attrs['CoordinateMapJSON']=json.dumps(data)
    assert 'version 99' in load_unit(index_file(fixture_file)[0]).error


def test_v2_chessboard_rotation_and_pixel_centers():
    rot=Rotation.from_euler('xyz',[17,29,53],degrees=True)
    contour=rot.apply([[0,0,0],[4,0,0],[4,2,0],[0,2,0]])+[12,30,-50]
    coordinates=ChessboardAdapter().locations_for_version(contour,2,4,2)
    expected=np.array([[[x+.5,y+.5,0] for x in range(4)] for y in range(2)])
    expected=rot.apply(expected.reshape(-1,3)).reshape(2,4,3)+[12,30,-50]
    np.testing.assert_allclose(coordinates,expected)


def test_role2_hidden_with_backgrounds(qtbot,fixture_file):
    from mesc_reader_app.window import MainWindow
    with h5py.File(fixture_file,'r+') as f:
        g=f.create_group('MSession_1/MUnit_1')
        g.attrs.update(MethodType=1,ImageRole=2,ImageRoleDebugString='motionCorrection')
        g.create_dataset('Channel_0',data=np.zeros((3,1,6),dtype='uint16'))
    w=MainWindow();qtbot.addWidget(w);w.show();w.open_file(fixture_file)
    qtbot.waitUntil(lambda: bool(w.images),timeout=20000)
    assert w.items['/MSession_1/MUnit_1'].isHidden()
    assert w.items['/MSession_1/MUnit_1'].parent().isHidden()
    w.show_background.setChecked(True)
    assert not w.items['/MSession_1/MUnit_1'].isHidden()
    assert not w.items['/MSession_1/MUnit_1'].parent().isHidden()
    w.close()
