"""Standalone GUI smoke check; no connection on opening.
Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
def test_open_workbench_has_no_hardware_owner_or_native_load(qtbot):
    from roi_relocation.app import RoiWindow
    w=RoiWindow();qtbot.addWidget(w);w.show()
    assert w.mes is None and w.job is None and not w.load_button.isEnabled()
    assert 'standalone' in w.windowTitle() and not w.restore_button.isEnabled()
    w.close()


def test_gui_does_not_write_reserved_background_or_replay_pattern2_load(qtbot):
    from roi_relocation.app import RoiWindow
    class FakeMes:
        loaded=False;unknown=False
        def __init__(self):self.calls=[]
        def load(self,pattern):
            self.calls.append(('load',pattern));self.loaded=True;return dict(guideCount=20)
        def restore(self):self.calls.append(('restore',));self.loaded=False;return dict(ok=True)
        def close(self):return True
    w=RoiWindow();qtbot.addWidget(w);w.source={};w.mes=FakeMes()
    w.result=dict(quality=dict(mode='recorded_image_estimate'),transformedLinePattern=dict(guideLine='fake20'))
    w.buttons();assert not w.load_button.isEnabled()
    w.result['quality']['mode']='MES_placement_mock';w.buttons();assert not w.load_button.isEnabled()
    w.load_button.click();w.load_mes();assert w.mes.calls==[] and w.job is None
    assert 'Pattern 2' in w.load_button.text() and not w.restore_button.isEnabled()
    w.close()
