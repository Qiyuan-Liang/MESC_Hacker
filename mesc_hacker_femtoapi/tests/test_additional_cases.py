# Mandatory: Do not modify ANY existing MES program, code, or installation file.
import json
from threading import Event

import h5py
import numpy as np
import pytest
import tifffile

from mesc_reader_app.export import export_batch, export_raw
from mesc_reader_app.models import ExportRequest, UnsupportedLayoutError
from mesc_reader_app.reader import index_file, load_unit, iter_chunks, polygon_mask


@pytest.mark.parametrize('invert_x,invert_y',[(False,False),(True,False),(False,True),(True,True)])
def test_export_display_origins(fixture_file,tmp_path,invert_x,invert_y):
    from mesc_reader_app.export import export_reference
    with h5py.File(fixture_file,'r+') as f:
        bg=f['MSession_1/MUnit_0']
        bg.attrs.update(XAxisInvertedDisplay=int(invert_x),YAxisInvertedDisplay=int(invert_y))
        bg['Channel_0'][0]=np.arange(400,dtype=np.uint16).reshape(20,20)
    unit=load_unit(index_file(fixture_file)[0])
    target=tmp_path/'reference.ome.tiff'
    export_reference(unit,('UG',),target)
    actual=tifffile.imread(target)
    # Native Qt Y increases upward unless inverted. Raster row zero is top.
    expected=np.arange(400).reshape(20,20)
    if not invert_y: expected=expected[::-1,:]
    if invert_x: expected=expected[:,::-1]
    np.testing.assert_array_equal(actual,expected)


def test_real_stack_bit_depth_orientation_and_calibration(real_file,tmp_path):
    from mesc_reader_app.file_access import Snapshot
    snapshot=Snapshot(real_file)
    try:
        unit=load_unit(next(u for u in snapshot.units if u.path=='/MSession_0/MUnit_1'))
        target=tmp_path/'stack.ome.tiff'
        export_raw(unit,('UG','UR'),target)
        with tifffile.TiffFile(target) as tf, h5py.File(snapshot.path,'r') as source:
            actual=tf.asarray()
            assert tf.series[0].axes=='CZYX'
            assert actual.shape==(2,44,496,496)
            for i,channel in enumerate(unit.channels):
                expected=source[unit.path][channel.key][:]
                assert actual.dtype==expected.dtype
                if not unit.viewport.invert_y: expected=expected[:,::-1,:]
                if unit.viewport.invert_x: expected=expected[:,:,::-1]
                np.testing.assert_array_equal(actual[i],expected)
            import xml.etree.ElementTree as ET
            pixels=ET.fromstring(tf.ome_metadata).find('.//{*}Pixels')
            assert float(pixels.attrib['PhysicalSizeX'])==pytest.approx(400/496)
            assert float(pixels.attrib['PhysicalSizeZ'])==pytest.approx(5)
            assert 'scan_mode' in tf.ome_metadata
    finally:
        snapshot.close()


@pytest.mark.parametrize('method,axis',[ (1,'T'), (2,'Z') ])
def test_full_frame_raw_axes_and_depth(fixture_file,tmp_path,method,axis):
    with h5py.File(fixture_file,'r+') as f:
        g=f['MSession_0/MUnit_2']
        g.attrs['MethodType']=method
        g.attrs.update(XDim=5,YDim=3,ZDim=4,MinZ=0.,MaxZ=6.)
        for i in range(2):
            del g[f'Channel_{i}']
            g.create_dataset(f'Channel_{i}',data=np.arange(60,dtype=np.uint16).reshape(4,3,5)+100*i)
    u=load_unit(index_file(fixture_file)[0])
    target=tmp_path/'frames.ome.tiff'
    export_raw(u,('UG','UR'),target)
    with tifffile.TiffFile(target) as tf:
        assert tf.series[0].axes==f'C{axis}YX'
        assert tf.asarray().shape==(2,4,3,5)
        assert tf.series[0].dtype==np.dtype('uint16')
        np.testing.assert_array_equal(tf.asarray()[1],(np.arange(60).reshape(4,3,5)+100)[:,::-1,:])
        assert 'PhysicalSizeX="1.0"' in tf.ome_metadata
        assert 'scan_mode' in tf.ome_metadata
        assert tf.pages[0].tags['ResolutionUnit'].value==3
        if method==2:
            assert 'PhysicalSizeZ="2.0"' in tf.ome_metadata


def test_channel_names_are_not_assumed_indices(fixture_file,tmp_path):
    with h5py.File(fixture_file,'r+') as f:
        g=f['MSession_0/MUnit_2']
        g.attrs['Channel_0_Name']='UR'; g.attrs['Channel_1_Name']='UG'
    u=load_unit(index_file(fixture_file)[0])
    target=tmp_path/'green.ome.tiff'
    export_raw(u,('UG',),target)
    with tifffile.TiffFile(target) as tf:
        assert 'Name="UG"' in tf.ome_metadata and 'Name="UR"' not in tf.ome_metadata
        assert tf.asarray().flat[0]==190


def test_missing_reference_and_unknown_conversion(fixture_file,tmp_path):
    with h5py.File(fixture_file,'r+') as f:
        g=f['MSession_0/MUnit_2']; g.attrs['BackgroundImagePath']='/missing'
        g.attrs['Channel_0_Conversion_Type']=99
    u=load_unit(index_file(fixture_file)[0])
    assert any('missing' in warning for warning in u.warnings)
    with pytest.raises(UnsupportedLayoutError):
        list(iter_chunks(u,u.channels[0]))
    result=export_batch(ExportRequest([u],tmp_path/'exports',traces=('UR',),spatial=('UR',),raw=()))
    assert len(result.files)==3
    assert any('skipped' in m for m in result.messages)


def test_polygon_includes_boundaries():
    xx,yy=np.meshgrid(np.arange(4),np.arange(4))
    mask=polygon_mask(xx,yy,np.array([[0,0],[2,0],[0,2]]))
    assert mask.sum()==6
    assert mask[0,0] and mask[0,2] and not mask[2,2]


def test_cancel_mid_export_leaves_no_partial_files(fixture_file,tmp_path):
    cancel=Event()
    units=index_file(fixture_file)
    def progress(number,message):
        if message.startswith('Exporting'):
            cancel.set()
    target=tmp_path/'exports'
    result=export_batch(ExportRequest(units,target,raw=('UG',)),cancel,progress)
    assert result.cancelled
    assert not list(target.iterdir())
