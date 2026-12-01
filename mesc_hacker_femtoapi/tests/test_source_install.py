"""Source-only installation without bundled dependencies or private rig data."""
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
import pytest
from mesc_reader_app import femtoapi_transport


def test_installed_websocket_works_without_any_local_wheel(monkeypatch,tmp_path):
    calls=[];closed=[]
    socket=SimpleNamespace(abort=lambda:closed.append('abort'),shutdown=lambda:closed.append('shutdown'))
    def connect(endpoint,**kwargs):calls.append((endpoint,kwargs));return socket
    monkeypatch.setitem(sys.modules,'websocket',SimpleNamespace(create_connection=connect))
    monkeypatch.setattr(femtoapi_transport,'WHEEL',tmp_path/'NOT_DISTRIBUTED.whl')
    api=femtoapi_transport.ReadOnlyFemtoAPI().connect()
    assert api.ws is socket and len(calls)==1 and calls[0][0]==femtoapi_transport.ENDPOINT
    assert not api.audit  # Import/connect sends no API command.
    api.close();assert closed==['abort','shutdown']


def test_portable_payload_does_not_require_private_calibration_or_wheel(tmp_path):
    root=Path(__file__).resolve().parents[1]
    app=tmp_path/'mesc_hacker_femtoapi';source=app/'src/mesc_reader_app/app.py'
    source.parent.mkdir(parents=True);source.write_text('# source fixture')
    helper=runpy.run_path(str(root/'packaging/portable_payload.py'))
    payload=helper['payload'](app)
    assert len(payload)==1 and Path(payload[0][0])==source
    assert not any('.whl' in path or 'calibration' in path for path,_ in payload)


def test_payload_still_rejects_configured_calibration_outside_runtime(tmp_path):
    root=Path(__file__).resolve().parents[1];app=tmp_path/'mesc_hacker_femtoapi'
    app.mkdir();config=tmp_path/'fov_motion/operator_config.json';config.parent.mkdir()
    config.write_text('{"calibrationFile":"outside.json"}')
    helper=runpy.run_path(str(root/'packaging/portable_payload.py'))
    with pytest.raises(ValueError,match='outside expected runtime'):helper['payload'](app)
