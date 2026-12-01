"""Read-only polling with synthetic SDK responses; no DLL constructed.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import pytest
from stage_xy.controller import Controller


def synthetic(**changes):
    c=Controller.__new__(Controller);c.h=1
    c._pose_profile={i:dict(model='PLS',nm_per_count=200,minimum=0,maximum=10000) for i in (1,2)}
    calls=[]
    def call(name,slot,*args):
        calls.append(name)
        if name=='GetPNPStatus':args[0]._obj.value=changes.get('pnp',0)
        elif name=='GetSlotDeviceType':args[0].value=changes.get('model',b'PLS')
        elif name=='GetMotStatus':args[0]._obj.value=100+slot;args[1]._obj.value=0x100
        elif name=='GetChanEnableState':args[0]._obj.value=changes.get('enabled',1)
        else:raise AssertionError('Unexpected static query or hardware setter: '+name)
    c.call=call;return c,calls


def test_pose_queries_both_channels_with_fresh_identity_health_and_position():
    c,calls=synthetic();state=c.pose_snapshot()
    assert len(calls)==8 and state[1]['position_um']==pytest.approx(20.2)
    assert state[2]['position_um']==pytest.approx(20.4) and state[1]['maximum']==10000


@pytest.mark.parametrize('change',[dict(pnp=1),dict(model=b'OTHER'),dict(enabled=0)])
def test_pose_does_not_accept_changed_identity_or_health(change):
    c,calls=synthetic(**change)
    with pytest.raises(RuntimeError):c.pose_snapshot()


def test_full_refresh_cannot_adopt_a_different_stage_identity():
    c,calls=synthetic();before=c._pose_profile.copy();c.identities={1:'PLS',2:'PLS'}
    c.read=lambda slot:dict(before[slot],model='OTHER')
    with pytest.raises(RuntimeError,match='identity changed'):c.snapshot()
    assert c._pose_profile==before and not calls
