"""Reference-first API selection and deferred full-data loading; no hardware.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
from dataclasses import replace
from threading import Event
import numpy as np
import pytest
from test_femtoapi_sources import FakeAPI
from mesc_reader_app import femtoapi_source,femtoapi_transport
from mesc_reader_app.femtoapi_source import FemtoRepository
from mesc_reader_app.reader import read_image


class ReferenceAPI(FakeAPI):
    def __init__(self,live):
        super().__init__(live);self.base.update(methodType='multiROIChessBoard',backgroundImagePath='/MSession_1/MUnit_0',backgroundImageIdx=[1,0],tStepInMs=1)
    def unit_metadata(self,handle,key):
        if handle!='11,1,0':
            if key=='CoordinateMap':return dict(coordinateMapFormatVersion=2,mainPatternMapIdx=0,mapIdxs=[0],maps=[dict(patternIdx=1,measurementROIs=[dict(lowerLeftFramePix=[0,0],upperRightFramePix=[3,2])],contours=[[[0,2,2,0],[0,0,1.5,1.5],[-12000]*4]])])
            if key=='MultiRoiProtocol':return dict(scanPatterns=dict(patterns=[{},dict(pixelSizeX=.5,pixelSizeY=.5)]))
            return super().unit_metadata(handle,key)
        if key=='BaseUnitMetadata':return dict(self.base,uuid='ref',methodType='timeSeries',imageRole='background',logicalDimSizes=[4,3,1],zDim=1,backgroundImagePath='')
        return super().unit_metadata('11,0,2',key)
    def query(self,method,*args):
        if method=='readRawChannelDataJSON':
            self.audit.append(dict(method=method,args=args))
            _,origin,counts=args;x,y,z=map(int,origin.split(','));dx,dy,dz=map(int,counts.split(','))
            return self.pixels[z:z+dz,y:y+dy,x:x+dx].reshape(-1).tolist()
        return super().query(method,*args)


@pytest.fixture
def repo(tmp_path,monkeypatch):
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path);monkeypatch.setattr(femtoapi_transport,'PROJECT_ROOT',tmp_path)
    api=ReferenceAPI(tmp_path/'native.mesc');r=FemtoRepository(lambda:api);r.refresh()
    yield r,api
    r.disconnect()


def test_selection_fetches_reference_and_roi_metadata_without_trial_pixels(repo):
    r,api=repo;unit=list(r.sources.values())[0].units[0];preview=r.preview(unit)
    assert preview.attributes['FemtoAPIPreviewOnly'] and preview.layout is None and not preview.trace_capable
    assert not r.cache
    assert len(preview.measurement_rois)==len(preview.rois)==1 and preview.rois[0].pixel_count==12
    assert unit.duration_s==preview.duration_s==.002
    import h5py,json
    with h5py.File(preview.file,'r') as snapshot:
        stored=snapshot[unit.path].attrs
        assert 'CoordinateMapJSON' in stored and 'MultiROIProtocolJSON' in stored and 'ROIJSON' in stored
        assert json.loads(stored['ROIJSON'])==api.unit_metadata(unit.api_handle,'Roi')
    reads=[x for x in api.audit if x['method']=='readRawChannelDataJSON']
    assert reads and all(x['args'][0].startswith('11,1,0,') for x in reads)
    np.testing.assert_array_equal(read_image(preview,('UG',),converted=False)['UG'],api.pixels[0])
    count=len(api.audit);again=r.preview(unit);assert len(api.audit)==count and again is not preview
    again.attributes['Comment']='local';assert r.preview(unit).attributes['Comment']!='local'


def test_refresh_invalidates_preview_cache(repo):
    r,api=repo;r.preview(list(r.sources.values())[0].units[0]);assert r.preview_cache
    r.refresh();assert not r.preview_cache and not r.reference_cache


def test_bad_roi_metadata_keeps_reference_available_and_connection_alive(repo,monkeypatch):
    r,api=repo;original=api.unit_metadata
    monkeypatch.setattr(api,'unit_metadata',lambda h,k:{} if k=='CoordinateMap' else original(h,k))
    u=r.preview(list(r.sources.values())[0].units[0])
    assert not u.rois and any('ROI overlay metadata unavailable' in x for x in u.warnings)
    assert r.connected and read_image(u,('UG',))['UG'].shape==(3,4)


def test_changed_identity_and_cancel_do_not_publish_preview(repo):
    r,api=repo;unit=list(r.sources.values())[0].units[0];api.base['uuid']='reused'
    with pytest.raises(ValueError,match='identity'):r.preview(unit)
    assert not r.preview_cache
    e=Event();e.set()
    with pytest.raises(Exception):r.preview(unit,e)


def test_new_session_units_share_reference_pixels(repo):
    r,api=repo;unit=list(r.sources.values())[0].units[0];r.preview(unit)
    # Different unit identity in same frame still shares the exact reference.
    api.base['uuid']='second';other=replace(unit,api_unit_uuid='second')
    api.audit.clear();r.preview(other)
    assert not any(x['method']=='readRawChannelDataJSON' for x in api.audit)


def test_gui_trace_click_materializes_then_opens(qtbot,repo,monkeypatch):
    from mesc_reader_app.femto_window import FemtoMainWindow
    from mesc_reader_app.window import MainWindow
    r,api=repo;unit=r.preview(list(r.sources.values())[0].units[0]);w=FemtoMainWindow(r);qtbot.addWidget(w);w.connection_timer.stop()
    w.current_unit=unit;calls=[]
    full=replace(unit,attributes=dict(unit.attributes,FemtoAPIPreviewOnly=False))
    monkeypatch.setattr(r,'materialize',lambda *args:(calls.append('full') or full))
    monkeypatch.setattr(w,'receive_unit',lambda token,u:setattr(w,'current_unit',u))
    monkeypatch.setattr(MainWindow,'open_trace',lambda self,*args:calls.append('dialog'))
    w.open_trace();qtbot.waitUntil(lambda:w.trace_load_worker is None)
    assert calls==['full','dialog'] and not w.reference_progress.isVisible()
    w.close()


def test_progress_visibility_keeps_content_geometry_fixed(qtbot,repo):
    from PySide6.QtCore import QPoint,QRect
    from mesc_reader_app.femto_window import FemtoMainWindow
    from mesc_reader_app.window import STYLE
    r,api=repo;w=FemtoMainWindow(r);w.setStyleSheet(STYLE);qtbot.addWidget(w);w.connection_timer.stop();w.resize(1100,900);w.show()
    qtbot.wait(10)
    def bounds():return [QRect(x.mapTo(w,QPoint()),x.size()) for x in (w.tree,w.summary,w.canvas)]
    hidden=bounds();w.reference_progress.setRange(0,100);w.reference_progress.setValue(30);w.reference_progress.show();qtbot.wait(10)
    assert bounds()==hidden
    w.reference_progress.hide();qtbot.wait(10);assert bounds()==hidden
    size=w.size();w.busy('Reading recording metadata and image data through FemtoAPI. '*5);qtbot.wait(10)
    assert bounds()==hidden and w.size()==size
    w.finish_busy();qtbot.wait(10);assert bounds()==hidden and w.size()==size
    w.close()


def test_catalog_and_preview_show_duration_and_rois_before_trace_download(qtbot,repo):
    from mesc_reader_app.femto_window import FemtoMainWindow
    r,api=repo;w=FemtoMainWindow(r);qtbot.addWidget(w);w.connection_timer.stop();w.connect_femtoapi()
    qtbot.waitUntil(lambda:w.current_unit is not None and bool(w.images))
    unit=w.current_unit
    assert unit.attributes['FemtoAPIPreviewOnly'] and not unit.trace_capable
    assert w.unit_items[w.unit_key(unit)].text(4)=='0.002 s'
    values={w.summary.topLevelItem(i).text(0):w.summary.topLevelItem(i).text(1) for i in range(w.summary.topLevelItemCount())}
    assert values['Measurement ROIs']=='1' and values['Trace ROIs']=='1'
    assert w.overlays
    assert not r.cache
    w.close()


def test_z_stack_has_no_temporal_duration(repo):
    r,api=repo;unit=list(r.sources.values())[0].units[0]
    assert replace(unit,method=2).duration_s is None


def test_changed_selection_discards_old_trace_result_and_reenables_current(qtbot,repo,monkeypatch):
    from mesc_reader_app.femto_window import FemtoMainWindow
    from mesc_reader_app.window import MainWindow
    r,api=repo;unit=r.preview(list(r.sources.values())[0].units[0]);w=FemtoMainWindow(r);qtbot.addWidget(w);w.connection_timer.stop()
    w.current_unit=unit;entered=Event();release=Event();calls=[]
    def slow(*args):
        entered.set();assert release.wait(5);return unit
    monkeypatch.setattr(r,'materialize',slow)
    monkeypatch.setattr(MainWindow,'open_trace',lambda *args:calls.append('dialog'))
    w.open_trace();qtbot.waitUntil(entered.is_set)
    # Simulate selection replacement while the previous API read unwinds.
    w.trace_load_worker.cancel.set();w.selection_token+=1
    w.current_unit=replace(unit,api_handle='11,0,9');w.trace_button.setEnabled(False)
    release.set();qtbot.waitUntil(lambda:w.trace_load_worker is None)
    assert not calls and w.current_unit.api_handle=='11,0,9' and w.trace_button.isEnabled()
    w.close()


def test_export_hydrates_reference_only_selection(qtbot,repo,monkeypatch,tmp_path):
    from mesc_reader_app.femto_window import FemtoMainWindow
    from mesc_reader_app.models import ExportRequest
    r,api=repo;unit=r.preview(list(r.sources.values())[0].units[0]);w=FemtoMainWindow(r);qtbot.addWidget(w);w.connection_timer.stop()
    full=replace(unit,attributes=dict(unit.attributes,FemtoAPIPreviewOnly=False));calls=[]
    monkeypatch.setattr(r,'materialize',lambda u,cancel:(calls.append(u.api_handle) or full))
    request=ExportRequest(units=[unit],directory=tmp_path)
    prepared=w.prepare_export_request(request,Event())
    assert calls==[unit.api_handle] and prepared.units==[full]
    assert request.units[0].attributes['FemtoAPIPreviewOnly']
    w.close()
