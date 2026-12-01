import importlib.util,json
from pathlib import Path
import pytest


def module():
    path=Path(__file__).resolve().parents[2]/'maintenance/femtoapi_sdk_notification_trial.py'
    spec=importlib.util.spec_from_file_location('sdk_event_probe',path);result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result


@pytest.mark.parametrize('encoded',[False,True])
def test_sdk_event_decode_does_not_import_qt5_or_connect(encoded):
    value=dict(event='sessionMetadataChanged',values=[dict(unitHandles=[[11,0,5]])])
    raw=json.dumps(value)
    if encoded:raw=json.dumps(raw)
    assert module().decode_event(raw)==value


def test_sdk_notification_budget_is_bounded_before_parsing():
    with pytest.raises(ValueError,match='Oversized'):module().decode_event('x'*65537)
