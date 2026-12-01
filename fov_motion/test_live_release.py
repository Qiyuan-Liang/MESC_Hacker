"""Lifecycle tests without native UI, MATLAB or stage access.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
from fov_motion.live_factory import release_live_owner


class Owner:
    def __init__(self, states):
        self.states=iter(states);self.calls=[]
    def release_status(self):
        self.calls.append('read');return next(self.states)
    def stop_live(self):self.calls.append('stop')
    def release_idle(self):self.calls.append('release')
    def status(self):raise AssertionError('Must not read focus/tab controls during cleanup')


def state(stopped,owned=True,sent=False):
    return dict(snapshot=dict(stopped=stopped,liveOwned=owned),stopSent=sent,pending=[],uncertain=False)


def test_stopped_uncertain_owner_releases_without_focus_or_another_stop():
    s=state(True);s.update(uncertain=True,pending=dict(kind='focus',id='unverified'))
    m=Owner([s]);assert release_live_owner(m)==s
    assert m.calls==['read','release']


def test_delayed_stop_is_requested_once_then_only_read():
    m=Owner([state(False),state(False,sent=True),state(True)])
    assert release_live_owner(m)['snapshot']['stopped']
    assert m.calls==['read','stop','read','read','release']


def test_previous_stop_receipt_prevents_repeating_a_stop():
    m=Owner([state(False,sent=True),state(True)])
    assert release_live_owner(m)['snapshot']['stopped']
    assert m.calls==['read','read','release']


def test_another_running_task_is_not_stopped_or_released():
    m=Owner([state(False,owned=False)])
    assert release_live_owner(m) is None and m.calls==['read']
