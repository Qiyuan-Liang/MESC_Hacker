"""A cached inactive flag is not an acquisition-start exclusion lock."""
from threading import Event
import pytest
from test_spike_api_traces import repo


def test_qc_timeout_never_falls_back_to_json(repo,monkeypatch):
    from mesc_reader_app.femtoapi_binary import client
    from mesc_reader_app.spike_qc.api_traces import read_traces
    from test_spike_binary import FakeBinary
    r,api,unit,_=repo
    class Delayed(FakeBinary):
        def read_raw(self,*args):raise client.FemtoAPIReadTimeout('simulated SDK stall')
    binary=Delayed(api)
    monkeypatch.setattr(client,'open_reader',lambda *args:(binary,'binary'))
    api.audit.clear()
    with pytest.raises(client.FemtoAPIReadTimeout):read_traces(unit,r,Event(),'UG')
    assert binary.closed
    assert not any(a['method']=='readRawChannelDataJSON' for a in api.audit)


def test_default_background_hold_issues_zero_catalog_or_qc_jobs(qtbot,monkeypatch):
    from mesc_reader_app.femto_window import FemtoMainWindow
    from test_spike_qc import unit
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    qc=w.spike_qc_dialog;qc.poll.stop();qc.debounce.stop()
    assert w.background_api_hold and not qc.auto.isEnabled()
    w.femto_connected=True;w.repository.connected=True
    w.units=[unit('inactive-before-native-precalculation',False)]
    def forbidden(*args,**kwargs):raise AssertionError('Background API job dispatched during native-start hold')
    monkeypatch.setattr(w,'start_worker',forbidden)
    monkeypatch.setattr(w.repository,'refresh',forbidden)
    # No actual Connect success callback has run; merely assigning flags in a
    # test must not impersonate the explicit connection workflow.
    for _ in range(5):w.check_femtoapi();qc.tick()
    assert not qc.auto.isChecked() and not qc.worker and not w.probe_worker
    assert not hasattr(w,'refresh_femto_button')
    w.close()


def test_automatic_load_is_rejected_even_for_cached_inactive_unit(qtbot,monkeypatch):
    from mesc_reader_app.femto_window import FemtoMainWindow
    from test_spike_qc import unit
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    qc=w.spike_qc_dialog;qc.poll.stop();qc.debounce.stop()
    monkeypatch.setattr(qc,'launch',lambda *args,**kwargs:pytest.fail('No automatic transfer allowed'))
    qc.load_unit(unit('finished',False),automatic=True)
    assert qc.worker is None and 'on hold' in qc.status.text()
    w.close()
