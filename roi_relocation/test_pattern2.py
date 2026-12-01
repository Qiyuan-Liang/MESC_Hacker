"""Persistent no-replay hold and read-only reconciliation tests; fake transport.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from roi_relocation import load_pattern2_keep as native
from roi_relocation.reconcile_pattern2 import differences


def test_persistent_hold_blocks_new_write_before_transport_but_allows_inspect(monkeypatch,tmp_path):
    hold=tmp_path/'hold.json';hold.write_text('{}');monkeypatch.setattr(native,'HOLD',hold);calls=[]
    def run(args,**kwargs):
        entry=Path(args[-1]);q=json.loads((entry.parent/'request.json').read_text());calls.append(q['action'])
        (entry.parent/'reply.json').write_text(json.dumps(dict(id=q['id'],ok=True,attempted=False)))
        return SimpleNamespace(stdout='',stderr='')
    monkeypatch.setattr(native.subprocess,'run',run)
    with pytest.raises(RuntimeError,match='on hold'):native.call(tmp_path,'load_keep',pattern={})
    assert calls==[]
    assert native.call(tmp_path,'inspect')['ok'] and calls==['inspect']
    with pytest.raises(RuntimeError,match='on hold'):native.call(tmp_path,'load_keep',pattern={})
    assert calls==['inspect']


def test_reconciliation_reports_numeric_side_effects_without_false_key_order_change():
    assert differences(dict(a=1,b=[dict(x=2,y=3)]),dict(b=[dict(y=3,x=2)],a=1))==[]
    assert differences(dict(pixelSizeX=1),dict(pixelSizeX=.625))==[dict(path='/pixelSizeX',before=1,after=.625)]
