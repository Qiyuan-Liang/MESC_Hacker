# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from threading import Event
import hashlib
import shutil
import json

import h5py
import numpy as np
import pytest
from PySide6.QtGui import QImage

from mesc_reader_app.file_access import Snapshot, save_comments
from mesc_reader_app.reader import index_file, load_unit, traces
from mesc_reader_app.export import export_batch
from mesc_reader_app.models import ExportRequest, CancelledError
from mesc_reader_app.trace_view import averaged_chunks, trace_envelope


def test_backup_cleanup_keeps_different_data(fixture_file):
    redundant=fixture_file.with_name(fixture_file.stem+'.comments-backup.mesc')
    recovery=fixture_file.with_name(fixture_file.stem+'.comments-backup-2.mesc')
    shutil.copy2(fixture_file,redundant)
    shutil.copy2(fixture_file,recovery)
    with h5py.File(redundant,'r+') as f:
        f['MSession_0/MUnit_2'].attrs['Comment']='Older comment'
    with h5py.File(recovery,'r+') as f:
        f.attrs['different_acquisition']=1
    snapshot=Snapshot(fixture_file)
    try:
        assert not redundant.exists()
        assert recovery.exists()
    finally:
        snapshot.close()


def test_metadata_only_export(fixture_file,tmp_path):
    result=export_batch(ExportRequest(index_file(fixture_file)[:1],tmp_path/'json',traces=(),spatial=(),coordinates=False))
    assert not result.messages and len(result.files)==1
    assert result.files[0].parent.name=='references'
    report=json.loads(result.files[0].read_text())
    assert report['summary']['scan_mode']=='Line'
    assert report['summary']['rois'][0]['pixels']>0


def test_trace_cache_reuses_data_and_is_bounded(fixture_file,monkeypatch):
    from mesc_reader_app import trace_view
    u=load_unit(index_file(fixture_file)[0])
    cache=trace_view.TraceCache(budget=1024,tile=4)
    expected=trace_envelope(u,('UG',),0,7,None,cache=cache)
    def forbidden(*args,**kwargs):
        raise AssertionError('Warm navigation should not read HDF5 again')
    monkeypatch.setattr(trace_view,'iter_chunks',forbidden)
    actual=trace_envelope(u,('UG',),2,6,None,cache=cache)
    np.testing.assert_allclose(actual[1]['UG'],expected[1]['UG'][4:12])
    assert cache.bytes<=cache.budget


def test_many_roi_colors_are_stable():
    from mesc_reader_app.trace_view import roi_color
    colors=[roi_color(i).name() for i in range(30)]
    assert len(set(colors))==30
    assert colors==[roi_color(i).name() for i in range(30)]


def test_snapshot_releases_source(fixture_file):
    before = hashlib.sha256(fixture_file.read_bytes()).digest()
    snapshot = Snapshot(fixture_file)
    try:
        moved = fixture_file.with_suffix('.moved')
        fixture_file.rename(moved)
        u = load_unit(snapshot.units[0])
        assert traces(u, ('UG',))[1]['UG'].shape == (7, 2)
        assert hashlib.sha256(moved.read_bytes()).digest() == before
    finally:
        path = snapshot.path
        snapshot.close()
        assert not path.exists()


def test_snapshot_cancellation_and_change(fixture_file):
    cancel = Event(); cancel.set()
    with pytest.raises(CancelledError):
        Snapshot(fixture_file, cancel)
    def progress(n, text):
        with fixture_file.open('ab') as stream:
            stream.write(b'changed')
    with pytest.raises(OSError, match='changed'):
        Snapshot(fixture_file, progress=progress)


def test_save_comments_backup_and_conflict(fixture_file):
    before = fixture_file.read_bytes()
    snapshot = Snapshot(fixture_file)
    try:
        unit = snapshot.units[0]
        backup = save_comments(snapshot, {unit.path: 'Longer comment — neuron α'})
        assert not backup.exists()
        with h5py.File(fixture_file, 'r') as file:
            assert file[unit.path].attrs['Comment'] == 'Longer comment — neuron α'
        with h5py.File(fixture_file, 'r+') as file:
            file.attrs['external_change'] = 1
        with pytest.raises(OSError, match='changed'):
            save_comments(snapshot, {unit.path: 'must not write'})
    finally:
        snapshot.close()


def test_save_refuses_locked_original(fixture_file):
    snapshot = Snapshot(fixture_file)
    try:
        with h5py.File(fixture_file, 'r'):
            with pytest.raises(OSError, match='did not complete'):
                save_comments(snapshot, {snapshot.units[0].path: 'not written'})
        with h5py.File(fixture_file, 'r') as file:
            assert file[snapshot.units[0].path].attrs['Comment'] == 'A:test'
    finally:
        snapshot.close()


def test_averaging_crosses_chunk_boundary(fixture_file, monkeypatch):
    from mesc_reader_app import trace_view
    original_chunks = trace_view.iter_chunks
    def tiny_chunks(*args, **kwargs):
        return original_chunks(*args, **kwargs, budget=80)
    monkeypatch.setattr(trace_view,'iter_chunks',tiny_chunks)
    u=load_unit(index_file(fixture_file)[0])
    original=traces(u,('UG',))[1]['UG']
    for mode in ('rolling','downsample'):
        values=np.concatenate([v for _,v in averaged_chunks(u,u.channels[0],0,7,None,mode,3)])
        expected=np.array([original[max(0,i-2):i+1].mean(0) for i in range(7)]) if mode=='rolling' else np.array([original[i:i+3].mean(0) for i in range(0,7,3)])
        np.testing.assert_allclose(values,expected)


@pytest.mark.parametrize('mode', ['rolling', 'downsample'])
def test_average_before_decimation(fixture_file, mode):
    u = load_unit(index_file(fixture_file)[0])
    original = traces(u, ('UG',))[1]['UG']
    pieces = list(averaged_chunks(u,u.channels[0],0,7,None,mode,3))
    values = np.concatenate([v for _,v in pieces])
    expected = np.array([original[max(0,i-2):i+1].mean(0) for i in range(7)]) if mode == 'rolling' else np.array([original[i:i+3].mean(0) for i in range(0,7,3)])
    np.testing.assert_allclose(values, expected)
    _, shown = trace_envelope(u,('UG',),0,7,None,mode=mode,average=3)
    np.testing.assert_allclose(shown['UG'][::2], expected)
    if mode == 'rolling':
        partial = np.concatenate([v for _,v in averaged_chunks(u,u.channels[0],3,7,None,mode,3)])
        np.testing.assert_allclose(partial, expected[3:])


def test_default_png_and_independent_coordinates(fixture_file,tmp_path):
    units = index_file(fixture_file)[:1]
    result = export_batch(ExportRequest(units,tmp_path/'default'))
    assert not result.messages
    assert {p.suffix for p in result.files} == {'.png','.csv','.json'}
    assert all(p.parent.name=='references' for p in result.files if p.suffix in ('.png','.json'))
    png = QImage(str(next(p for p in result.files if p.suffix == '.png')))
    assert (png.width(),png.height()) == (20,20)
    result = export_batch(ExportRequest(units,tmp_path/'coords',traces=(),spatial=(),metadata=False))
    assert [p.name for p in result.files] == ['A_test_coordinates.csv']
    result = export_batch(ExportRequest(units,tmp_path/'ref',traces=(),coordinates=False,reference_formats=('png','tiff'),metadata=False))
    assert len(result.files)==2 and not result.messages


def test_reference_png_roi_overlay_is_separate(fixture_file,tmp_path):
    units=index_file(fixture_file)[:1]
    result=export_batch(ExportRequest(units,tmp_path/'overlay',traces=(),coordinates=False,
                                      metadata=False,roi_overlay=True))
    assert not result.messages
    assert {p.name for p in result.files}=={'A_test_reference.png','A_test_reference_ROI_overlay.png'}
    original=QImage(str(tmp_path/'overlay/references/A_test_reference.png'))
    overlay=QImage(str(tmp_path/'overlay/references/A_test_reference_ROI_overlay.png'))
    assert original.size()==overlay.size() and original != overlay
