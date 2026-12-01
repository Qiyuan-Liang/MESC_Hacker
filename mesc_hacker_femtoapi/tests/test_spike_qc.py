from copy import deepcopy
from types import SimpleNamespace
from threading import Event
import numpy as np
import pytest
from mesc_reader_app.spike_qc.engine import (Recording, DEFAULTS, analyze, load_csv,
    CompletionTracker, load_templates, from_unit)
from mesc_reader_app.spike_qc.detector import _detect_cell


@pytest.fixture(autouse=True)
def isolated_preferences(monkeypatch):
    from mesc_reader_app.spike_qc.window import SpikeQCDialog
    monkeypatch.setattr(SpikeQCDialog,'restore_preferences',lambda self:None)


def settings(method='Threshold'):
    p=dict(DEFAULTS,DETECTION_METHOD=method,CS_MIN_FWHM_MS=0.,SS_MAX_FWHM_MS=0.)
    return dict(params=p,baseline=dict(method='Median',window_ms=30.,percentile=20.),
        frames=3,frame_mode='Rolling average',templates={})


def recording():
    fs=5000;t=np.arange(15000)/fs
    rng=np.random.default_rng(3);x=1000+rng.normal(0,1,len(t))
    for c in (.4,.8,1.2,1.6,2.,2.4):x-=35*np.exp(-.5*((t-c)/.0006)**2)
    return Recording('synthetic',t*1000,np.column_stack([x,x+100]),['ROI1_UG','ROI2_UG'])

@pytest.mark.parametrize('mode',['Threshold','Template Matching','Combo'])
def test_analysis_matches_standalone_entry(mode):
    rec=recording();s=settings('Template Matching' if mode=='Combo' else mode)
    s['params']['COMBO_DETECTION']=mode=='Combo'
    t=np.arange(-20,21)/5000;wave=np.exp(-.5*(t/.0006)**2)
    s['templates']=dict(ss_templates=[wave],fs_ss=[5000.],cs_templates=[],fs_cs=[])
    out=analyze(rec,s)
    expected=_detect_cell(rec.values[:,0],rec.validate(),s['params'],s['baseline'],s['frames'],s['frame_mode'],s['templates'],{})
    for kind in ('cs','ss'):
        np.testing.assert_array_equal(out['results'][0][kind+'_peaks'],expected[kind+'_peaks'])
        assert len(out['results'][0]['metrics'][kind]['width'])==len(expected[kind+'_peaks'])
    assert len(out['results'])==2
    assert out['results'][0]['metrics']['ss']['count']>=6
    assert out['results'][0]['metrics']['ss']['dff'].mean()>0


def test_reject_irregular_and_nonfinite():
    r=recording();r.time_ms[20]+=.1
    with pytest.raises(ValueError,match='Irregular'):r.validate()
    r=recording();r.values[3,0]=np.nan
    with pytest.raises(ValueError,match='nonfinite'):r.validate()


def test_blanks_and_cancel():
    r=recording();r.values[10,0]=-10000
    out=analyze(r,settings())
    assert not out['results'][0]['valid'][10]
    for kind in ('cs','ss'):assert np.all(out['results'][0][kind+'_peaks']>=750)
    event=Event();event.set()
    from mesc_reader_app.models import CancelledError
    with pytest.raises(CancelledError):analyze(r,settings(),event)


def test_csv_matches_export(tmp_path):
    p=tmp_path/'trace.csv';p.write_text('t(ms),ROI1_UG,ROI2_UR\n0,10,20\n0.2,11,21\n0.4,12,22\n')
    r=load_csv(p);assert r.validate()==5000;assert r.names==['ROI1_UG','ROI2_UR']
    with pytest.raises(ValueError):load_csv(tmp_path/'test_coordinates.csv')


def unit(uuid,active=False,method=6):
    return SimpleNamespace(title='mock recording',api_handle='1,0,1',api_unit_uuid=uuid,source_file='private',method=method,background=False,attributes={'IsBeingRecorded':active,'LogicalDimSizes':[10,15000] if method==6 else [10,2,15000]})


def test_completion_baseline_and_identity():
    now=[0.];tracker=CompletionTracker(clock=lambda:now[0]);old=unit('old');new=unit('new',True)
    assert tracker.update([old,new],True)==[]
    new.attributes['IsBeingRecorded']=False
    assert tracker.update([old,new],True)==[]
    now[0]=3.;assert tracker.update([old,new],True)==[new]
    assert tracker.update([old,new],True)==[]
    replacement=unit('replacement');assert tracker.update([replacement],True)==[]
    now[0]=6.;assert tracker.update([replacement],True)==[replacement]
    assert tracker.update([unit('unsupported',method=9)],True)==[]
    assert tracker.update([unit('unknown',active=None)],True)==[]
    tracker.update([],False);assert tracker.update([unit('offline')],True)==[]


def test_active_never_materialized():
    class Repo:
        def materialize(self,*a):raise AssertionError('Active unit read')
    with pytest.raises(ValueError,match='completed'):from_unit(unit('x',True),Repo(),Event())


def test_template_compatibility(tmp_path):
    p=tmp_path/'ss.npz';np.savez(p,ss_waveforms=np.ones((3,21)),template_ss=np.ones(21),fs_ss=5000.)
    waves,fs=load_templates([p],'ss');assert len(waves)==3;assert fs==[5000.]*3


def test_window_offscreen(qtbot,tmp_path):
    from mesc_reader_app.femto_window import FemtoMainWindow
    from mesc_reader_app.qt_setup import configure_light_theme
    from PySide6.QtWidgets import QApplication
    configure_light_theme(QApplication.instance())
    from PySide6.QtGui import QFontDatabase, QFont
    QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf')
    QApplication.instance().setFont(QFont('Arial',9))
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    from PySide6.QtCore import QSettings
    w.settings=QSettings(str(tmp_path/'qc.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop();d.receive(analyze(recording(),settings()))
    assert d.table.rowCount()==2;assert d.roi.currentIndex()==0
    d.show();d.draw_trace();d.resize(1200,900);qtbot.wait(100)
    d.grab().save(str(tmp_path/'spike_qc.png'))
    d.tabs.setCurrentIndex(1);qtbot.wait(30);d.grab().save(str(tmp_path/'settings.png'))
    d.show_distribution();qtbot.wait(50);d.distribution_dialog.grab().save(str(tmp_path/'distribution.png'))
    d.tracks.toggle.setChecked(True);qtbot.wait(30);assert len(d.detection_plots)==2
    d.method_tabs.setCurrentIndex(1);assert d.settings()['params']['COMBO_DETECTION']
    assert d.tabs.count()==2
    layout=w.centralWidget().layout().itemAt(0).layout()
    assert layout.indexOf(w.spike_qc_button)+1==layout.indexOf(w.cell_map_button)
    assert layout.indexOf(w.cell_map_button)+1==layout.indexOf(w.match_fov_button)
    d.close();w.close()

def test_automatic_completion_runs_in_background(qtbot,monkeypatch,tmp_path):
    import mesc_reader_app.spike_qc.window as module
    from mesc_reader_app.femto_window import FemtoMainWindow
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    from PySide6.QtCore import QSettings
    w.settings=QSettings(str(tmp_path/'qc.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop()
    monkeypatch.setattr(module,'from_unit',lambda unit,repo,cancel,**kwargs:recording())
    monkeypatch.setattr(w.repository,'automatic_ready',lambda u:True)
    monkeypatch.setattr(w.repository,'validate_automatic_read',lambda *a:None)
    w.femto_connected=True;w.units=[unit('old')];w.background_api_hold=False;d.auto.setChecked(True)
    d.tick();assert d.worker is None
    from mesc_reader_app.spike_qc import active_capture
    monkeypatch.setattr(active_capture,'grab',lambda *a:'Grabbing UG during recording: 1 samples retained / 1 API-exposed (provisional)')
    new=unit('new',True);w.units.append(new);d.tick()
    qtbot.waitUntil(lambda:d.worker is None)
    assert d.output is None and 'pixel reads are suspended' in d.status.text()
    new.attributes['IsBeingRecorded']=False;d.tracker.stable_seconds=0;d.tick();d.tick()
    qtbot.waitUntil(lambda:d.output is not None and d.worker is None,timeout=10000)
    assert d.table.rowCount()==2
    d.tick();assert d.worker is None
    assert w.current_unit is None
    w.close()


def test_known_ss_times_and_metrics():
    r=recording();s=settings();s['params'].update(CS_THRESHOLD_SIGMA=0.,SS_THRESHOLD_SIGMA=6.)
    out=analyze(r,s);res=out['results'][0]
    np.testing.assert_allclose(r.time_ms[res['ss_peaks']],[400,800,1200,1600,2000,2400],atol=.4)
    assert not len(res['cs_peaks'])
    assert np.all(res['metrics']['ss']['dff']>2)
    assert np.all(res['metrics']['ss']['width']>0)
    assert res['metrics']['ss']['rate']==pytest.approx(6/2.8,rel=.001)


def test_save_detection_npz(qtbot,monkeypatch,tmp_path):
    from PySide6.QtWidgets import QFileDialog
    from PySide6.QtCore import QSettings
    from mesc_reader_app.femto_window import FemtoMainWindow
    from spike_detector_loader_contract import load_saved_detection
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    w.settings=QSettings(str(tmp_path/'qc.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop();out=analyze(recording(),settings());d.receive(out)
    target=tmp_path/'qc_analyzed.npz';monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *a:(str(target),''))
    d.save_npz();qtbot.waitUntil(lambda:d.worker is None,timeout=10000)
    loaded=load_saved_detection(target)
    np.testing.assert_array_equal(loaded['raw_data'],out['recording'].values)
    assert loaded['cell_names']==out['recording'].names
    assert loaded['loaded_detection_result']
    for i,res in enumerate(out['results']):
        for kind in ('cs','ss'):
            np.testing.assert_array_equal(loaded['results'][i][kind+'_peaks'],res[kind+'_peaks'])
            np.testing.assert_allclose(loaded['results'][i]['event_amplitude_snr_'+kind],res['metrics'][kind]['snr'],equal_nan=True)
            np.testing.assert_allclose(loaded['results'][i]['event_minus_dff_percent_'+kind],res['metrics'][kind]['dff'],equal_nan=True)
    w.close()


def test_loaded_line_matches_export_csv(fixture_file,tmp_path):
    from mesc_reader_app.reader import index_file,load_unit
    from mesc_reader_app.export import export_traces
    u=load_unit(next(u for u in index_file(fixture_file) if u.method==6))
    rec=from_unit(u,None,Event())
    path=tmp_path/'trace.csv';export_traces(u,('UG','UR'),path,Event())
    csv_rec=load_csv(path)
    assert rec.names==csv_rec.names
    np.testing.assert_allclose(rec.time_ms,csv_rec.time_ms)
    np.testing.assert_allclose(rec.values,csv_rec.values)


def test_api_chessboard_uses_private_snapshot(tmp_path,monkeypatch):
    from test_reference_first import ReferenceAPI
    from mesc_reader_app import femtoapi_source,femtoapi_transport
    from mesc_reader_app.femtoapi_source import FemtoRepository
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path)
    monkeypatch.setattr(femtoapi_transport,'PROJECT_ROOT',tmp_path)
    live=tmp_path/'live.mesc';live.write_bytes(b'NOT HDF5: never open live source')
    api=ReferenceAPI(live);r=FemtoRepository(lambda:api);holder=r.refresh()[0]
    rec=from_unit(holder.units[0],r,Event())
    assert rec.values.shape==(2,1)
    assert live.read_bytes()==b'NOT HDF5: never open live source'
    assert all(row['method'] in femtoapi_transport.ALLOWED for row in api.audit)
    r.disconnect()

def test_one_channel_only_and_missing_channel():
    rec=recording();rec.names=['ROI1_UG','ROI1_UR'];rec.values[:,1]=-1e6
    s=settings();s['channel']='UG';out=analyze(rec,s)
    assert out['recording'].names==['ROI1_UG']
    assert len(out['results'])==1
    s['channel']='UR';other=analyze(rec,s);assert other['recording'].names==['ROI1_UR']
    rec.names=['ROI1_UG','ROI2_UG']
    with pytest.raises(ValueError,match='No UR'):analyze(rec,s)


def test_cached_api_state_is_rechecked(tmp_path,monkeypatch):
    from test_reference_first import ReferenceAPI
    from mesc_reader_app import femtoapi_source,femtoapi_transport
    from mesc_reader_app.femtoapi_source import FemtoRepository
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path)
    monkeypatch.setattr(femtoapi_transport,'PROJECT_ROOT',tmp_path)
    api=ReferenceAPI(tmp_path/'not-a-file.mesc');r=FemtoRepository(lambda:api);u=r.refresh()[0].units[0]
    from_unit(u,r,Event());assert r.cache
    original=api.unit_metadata
    def active(handle,key):
        value=original(handle,key)
        return dict(value,isBeingRecorded=True) if handle==u.api_handle and key=='BaseUnitMetadata' else value
    monkeypatch.setattr(api,'unit_metadata',active)
    with pytest.raises(ValueError,match='still active'):from_unit(u,r,Event())
    r.disconnect()


def test_122_layout_controls(qtbot,tmp_path):
    from PySide6.QtWidgets import QPushButton
    from PySide6.QtCore import QSettings
    from mesc_reader_app.femto_window import FemtoMainWindow
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    w.settings=QSettings(str(tmp_path/'qc.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop()
    assert d.channel.currentText()=='UG';assert d.auto.text()=='Real-time QC'
    labels={b.text() for b in d.findChildren(QPushButton)}
    assert not labels.intersection({'Run QC','Cancel','Load trace CSV...'})
    assert not any('Export statistics' in t or 'Show detection settings' in t for t in labels)
    assert not d.detection_plots
    d.method_tabs.setCurrentIndex(1);assert d.settings()['params']['COMBO_DETECTION']
    assert d.settings()['templates']=={}
    w.close()

def test_cached_api_after_read_guard(tmp_path,monkeypatch):
    from test_reference_first import ReferenceAPI
    from mesc_reader_app import femtoapi_source,femtoapi_transport
    from mesc_reader_app.femtoapi_source import FemtoRepository
    monkeypatch.setattr(femtoapi_source,'PROJECT_ROOT',tmp_path);monkeypatch.setattr(femtoapi_transport,'PROJECT_ROOT',tmp_path)
    api=ReferenceAPI(tmp_path/'native.mesc');r=FemtoRepository(lambda:api);u=r.refresh()[0].units[0]
    from_unit(u,r,Event());original_materialize=r.materialize;original_metadata=api.unit_metadata
    changed=[False]
    def materialize(*args):
        result=original_materialize(*args);changed[0]=True;return result
    def metadata(handle,key):
        data=original_metadata(handle,key)
        return dict(data,isBeingRecorded=True) if changed[0] and handle==u.api_handle and key=='BaseUnitMetadata' else data
    monkeypatch.setattr(r,'materialize',materialize);monkeypatch.setattr(api,'unit_metadata',metadata)
    with pytest.raises(ValueError,match='changed during QC read'):from_unit(u,r,Event())
    r.disconnect()

def test_observed_provisional_chessboard_sequence():
    now=[0.];tracker=CompletionTracker(clock=lambda:now[0]);tracker.update([],True)
    u=unit('712ca8a4-2d3b-47ba-b492-5e0cad180dc7',method=8)
    u.attributes.update(LogicalDimSizes=[30,5,1],TStepInMs=.9)
    assert tracker.update([u],True)==[]  # actual 15:01:24 provisional False
    now[0]=3.;u.attributes['LogicalDimSizes']=[30,5,334]
    assert tracker.update([u],True)==[]  # actual 15:01:27 final dimensions
    now[0]=5.99;assert tracker.update([u],True)==[]
    now[0]=6.;assert tracker.update([u],True)==[u]
    tracker.defer(u);u.attributes['IsBeingRecorded']=True
    assert tracker.update([u],True)==[]
    now[0]=9.;u.attributes['IsBeingRecorded']=False
    assert tracker.update([u],True)==[]
    now[0]=12.;assert tracker.update([u],True)==[u]
    now[0]=15.;assert tracker.update([u],True)==[]


def test_realtime_pending_read_retains_result_then_publishes_six_rois(qtbot,monkeypatch,tmp_path):
    from mesc_reader_app.femto_window import FemtoMainWindow
    from PySide6.QtCore import QSettings
    import mesc_reader_app.spike_qc.window as module
    from mesc_reader_app.spike_qc.engine import RecordingPending
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    monkeypatch.setattr(w.repository,'automatic_ready',lambda u:True)
    monkeypatch.setattr(w.repository,'validate_automatic_read',lambda *a:None)
    w.settings=QSettings(str(tmp_path/'qc.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop();d.receive(analyze(recording(),settings()));previous=d.output
    w.femto_connected=True;w.units=[];w.background_api_hold=False;d.auto.setChecked(True);d.tracker.stable_seconds=0
    calls=[]
    def read(u,repo,cancel,**kwargs):
        calls.append(u.api_unit_uuid)
        if len(calls)==1:raise RecordingPending('MES is still active/finalizing this recording')
        rng=np.random.default_rng(99)
        return Recording('MUnit_7',np.arange(334)*.9,100+rng.normal(0,.2,(334,6)),[f'ROI{i}_UG' for i in range(1,7)])
    monkeypatch.setattr(module,'from_unit',read)
    u=unit('new-six',method=8);u.attributes['LogicalDimSizes']=[30,5,1];w.units=[u]
    d.tick();d.tick();assert not calls
    u.attributes['LogicalDimSizes']=[30,5,334];d.tick();d.tick()
    qtbot.waitUntil(lambda:d.worker is None,timeout=10000)
    assert d.output is previous and d.table.rowCount()==2
    assert 'Waiting for' in d.status.text()
    d.tick();d.tick();qtbot.waitUntil(lambda:d.worker is None,timeout=10000)
    assert d.output is not previous and d.table.rowCount()==6
    assert d.roi.currentIndex()==0 and d.recording_label.text()=='MUnit_7'
    assert len(d.output['recording'].time_ms)==334
    d.tick();assert len(calls)==2
    d.grab().save(str(tmp_path/'six_rois.png'));w.close()


def test_realtime_pending_read_is_bounded(qtbot,monkeypatch,tmp_path):
    from mesc_reader_app.femto_window import FemtoMainWindow
    from PySide6.QtCore import QSettings
    import mesc_reader_app.spike_qc.window as module
    from mesc_reader_app.spike_qc.engine import RecordingPending
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    monkeypatch.setattr(w.repository,'automatic_ready',lambda u:True)
    monkeypatch.setattr(w.repository,'validate_automatic_read',lambda *a:None)
    w.settings=QSettings(str(tmp_path/'qc.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop();d.receive(analyze(recording(),settings()));previous=d.output
    w.femto_connected=True;w.units=[];w.background_api_hold=False;d.auto.setChecked(True);d.tracker.stable_seconds=0
    calls=[]
    def read(*args,**kwargs):calls.append(1);raise RecordingPending('still finalizing')
    monkeypatch.setattr(module,'from_unit',read);w.units=[unit('waiting')]
    for _ in range(3):
        d.tick();d.tick();qtbot.waitUntil(lambda:d.worker is None,timeout=10000)
    d.tick();d.tick();assert len(calls)==3
    assert d.output is previous and '3 reads' in d.status.text();w.close()

def test_recorded_line_140_by_11905_is_temporal_not_spatial():
    from mesc_reader_app.femtoapi_transport import validate_recording
    base=dict(uuid='5dc3444c-ad60-4792-a540-40c3c94a9dc2',isBeingRecorded=False,
              methodType='multiROILineScan',logicalDimSizes=[140,11905])
    assert validate_recording(base)==(140,11905,1)
    with pytest.raises(ValueError,match='bounded export'):
        validate_recording(dict(base,methodType='timeSeries',logicalDimSizes=[1001,1000]))
    with pytest.raises(ValueError,match='bounded export'):
        validate_recording(dict(base,logicalDimSizes=[1001,1000,2]))
    with pytest.raises(ValueError,match='bounded export'):
        validate_recording(dict(base,logicalDimSizes=[1000,100001]))

def test_independent_windows_and_progress(qtbot,tmp_path):
    from PySide6.QtCore import QSettings,Qt
    from mesc_reader_app.femto_window import FemtoMainWindow
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    w.settings=QSettings(str(tmp_path/'qc.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop();w.show();d.show();qtbot.wait(20)
    assert d.parentWidget() is None
    assert d.windowFlags() & Qt.WindowType.WindowMinimizeButtonHint
    w.showMinimized();qtbot.wait(20);assert not d.isMinimized()
    w.showNormal();d.showMinimized();qtbot.wait(20);assert not w.isMinimized()
    d.showNormal();d.recording=recording();d.run()
    qtbot.waitUntil(lambda:d.worker is None,timeout=10000)
    assert d.output is not None and 'QC complete' in d.status.text()
    w.close();qtbot.wait(20);assert not d.isVisible() and not d.poll.isActive()

def test_progress_stages_are_delivered_on_gui_thread(qtbot,qapp,monkeypatch,tmp_path):
    from threading import Event
    from PySide6.QtCore import QSettings,QThread
    from mesc_reader_app.femto_window import FemtoMainWindow
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    w.settings=QSettings(str(tmp_path/'qc.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop();gate1=Event();gate2=Event();threads=[]
    original=d.update_progress
    def update(value,text):threads.append(QThread.currentThread());original(value,text)
    monkeypatch.setattr(d,'update_progress',update)
    def work(cancel,progress):
        progress(5,'Grabbing UG: 100 / 1000 samples');gate1.wait(2)
        progress(50,'Converting UG to ROI means');gate2.wait(2)
        return 'Done'
    d.launch(work,lambda value:d.status.setText(value))
    qtbot.waitUntil(lambda:'Grabbing UG' in d.status.text(),timeout=3000)
    assert d.stage_progress.value()==5;gate1.set()
    qtbot.waitUntil(lambda:'Converting UG' in d.status.text(),timeout=3000)
    assert d.stage_progress.value()==50;gate2.set()
    qtbot.waitUntil(lambda:d.worker is None,timeout=3000)
    assert threads and all(t==qapp.thread() for t in threads)
    assert d.status.text()=='Done';w.close()


def test_api_channel_switch_fetches_requested_channel(qtbot,monkeypatch,tmp_path):
    from PySide6.QtCore import QSettings
    from mesc_reader_app.femto_window import FemtoMainWindow
    import mesc_reader_app.spike_qc.window as module
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    w.settings=QSettings(str(tmp_path/'qc.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop();calls=[]
    def read(u,repo,cancel,channel,progress):
        r=recording();calls.append(channel)
        return Recording(r.title,r.time_ms,r.values[:,:1],['ROI1_'+channel])
    monkeypatch.setattr(module,'from_unit',read);u=unit('switch')
    d.load_unit(u);qtbot.waitUntil(lambda:d.worker is None,timeout=10000)
    d.channel.setCurrentText('UR');d.run();assert calls==['UG'];d.load_unit(u);qtbot.waitUntil(lambda:d.worker is None,timeout=10000)
    assert calls==['UG','UR'] and d.output['recording'].names==['ROI1_UR'];w.close()

def test_compact_table_visibility_heatmaps_and_five_rows(qtbot,tmp_path,request):
    from PySide6.QtCore import QSettings,Qt
    from PySide6.QtGui import QFontDatabase,QFont
    from PySide6.QtWidgets import QApplication
    from mesc_reader_app.femto_window import FemtoMainWindow
    QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf');QApplication.instance().setFont(QFont('Arial',9))
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    w.settings=QSettings(str(tmp_path/'qc.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop()
    from mesc_reader_app.window import STYLE
    old_style=QApplication.instance().styleSheet();QApplication.instance().setStyleSheet(STYLE)
    request.addfinalizer(lambda:QApplication.instance().setStyleSheet(old_style))
    out=analyze(recording(),settings());base=out['results'][0]
    out['results']=[deepcopy(base) for _ in range(28)]
    out['recording']=Recording('MUnit_15',out['recording'].time_ms,np.repeat(out['recording'].values[:,:1],28,axis=1),[f'ROI{i}_UG' for i in range(1,29)])
    out['input_recording']=out['recording']
    for i,res in enumerate(out['results']):
        for kind in ('cs','ss'):
            res['metrics'][kind]['rate']=float(i)
            res['metrics'][kind]['snr']=np.array([float(i)])
            res['metrics'][kind]['dff']=np.array([float(27-i)])
            res['metrics'][kind]['width']=np.array([5.])
    out['results'][1]['metrics']['cs']['snr']=np.array([np.nan])
    d.receive(out);d.resize(1180,860);d.show();qtbot.wait(100)
    assert '28 ROIs | UG'==d.summary_label.text()
    assert d.table.rowViewportPosition(4)+d.table.rowHeight(4)<=d.table.viewport().height()
    assert d.status.geometry().top()<d.tracks.geometry().top()+80
    for box in d.heatmap_checks.values():box.setChecked(True)
    assert d.table.item(0,2).background().color()!=d.table.item(27,2).background().color()
    assert d.table.item(1,3).background().style()==Qt.BrushStyle.NoBrush
    assert 'z=' in d.table.item(0,2).toolTip()
    assert 'z=0.00' in d.table.item(0,5).toolTip()
    assert d.worker is None
    d.table.selectRow(1);qtbot.wait(30);d.grab().save(str(tmp_path/'compact_heatmap.png'))
    for box in d.waveform_checks.values():box.setChecked(False)
    assert d.table.isColumnHidden(1) and d.table.isColumnHidden(6)
    assert d.table.rowHeight(0)==30
    qtbot.wait(30);d.grab().save(str(tmp_path/'compact_metrics.png'))
    view=d.table_view();d.waveform_checks['cs'].setChecked(True);d.apply_view_config(view)
    assert not d.waveform_checks['cs'].isChecked()
    assert w.settings.value('spike_qc/table_view')
    d.heatmap_checks['rate'].setChecked(False)
    assert d.table.item(0,2).background().style()==Qt.BrushStyle.NoBrush
    assert not d.worker
    w.close()


def test_heatmap_standardization_missing_constant_and_clipping():
    from mesc_reader_app.spike_qc.heatmap import column_zscores,heatmap_rgb
    z=column_zscores([1.,2.,3.,np.nan,np.inf])
    np.testing.assert_allclose(z[:3],[-np.sqrt(1.5),0.,np.sqrt(1.5)])
    assert np.isnan(z[3:]).all()
    np.testing.assert_array_equal(column_zscores([5.,5.]),[0.,0.])
    assert heatmap_rgb(-20)==heatmap_rgb(-2) and heatmap_rgb(20)==heatmap_rgb(2)
    assert heatmap_rgb(np.nan) is None


def test_realtime_recording_suspends_provisional_read_without_publishing_qc(qtbot,tmp_path,monkeypatch):
    from PySide6.QtCore import QSettings
    from mesc_reader_app.femto_window import FemtoMainWindow
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    w.settings=QSettings(str(tmp_path/'qc.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop();w.femto_connected=True;w.units=[];w.background_api_hold=False;d.auto.setChecked(True)
    from mesc_reader_app.spike_qc import active_capture
    calls=[]
    def grab(*args):calls.append(True);return 'Grabbing UG during recording: 12 samples retained / 12 API-exposed (provisional)'
    monkeypatch.setattr(active_capture,'grab',grab)
    w.units=[unit('active',True)];d.tick()
    qtbot.waitUntil(lambda:d.worker is None)
    assert calls==[] and 'pixel reads are suspended' in d.status.text()
    assert d.output is None and d.table.rowCount()==0
    d.tick();assert calls==[]  # repeated ticks must not read acquisition-time pixels
    w.close()
