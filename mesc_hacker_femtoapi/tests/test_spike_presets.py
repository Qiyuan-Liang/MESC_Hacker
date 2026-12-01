"""Screenshot preset values, persistence and compact detector-panel rendering."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication,QCheckBox,QPushButton,QLabel
from mesc_reader_app.spike_qc.presets import preset
from mesc_reader_app.spike_qc.window import SpikeQCDialog

@pytest.fixture
def dialog(qtbot,monkeypatch,tmp_path):
    original=SpikeQCDialog.restore_preferences
    monkeypatch.setattr(SpikeQCDialog,'restore_preferences',lambda self:None)
    from mesc_reader_app.femto_window import FemtoMainWindow
    w=FemtoMainWindow(viewer_only=True);qtbot.addWidget(w);w.connection_timer.stop()
    w.settings=QSettings(str(tmp_path/'preset.ini'),QSettings.Format.IniFormat)
    d=w.spike_qc_dialog;d.poll.stop();d.debounce.stop()
    yield d,original
    w.close()

@pytest.mark.parametrize('name,baseline,avg,cs,ss,lp,match',[
    ('Microzone',100,3,4,0,0,5),('1 PC',50,4,6,3,150,6)])
def test_screenshot_values_and_channel_preservation(dialog,name,baseline,avg,cs,ss,lp,match):
    d,_=dialog;d.channel.setCurrentText('UR');d.preset_box.setCurrentText(name)
    s=d.settings();p=s['params']
    assert d.preset_box.currentText()==name and s['channel']=='UR'
    assert s['baseline']==dict(method='Median',window_ms=baseline,percentile=20.)
    assert s['frames']==avg and s['frame_mode']=='Rolling average'
    assert p['NEGATIVE_GOING'] and p['CS_THRESHOLD_SIGMA']==cs and p['SS_THRESHOLD_SIGMA']==ss
    assert p['CS_HIGH_CUT_HZ']==lp and p['SS_HIGH_CUT_HZ']==0 and p['CS_LOW_CUT_HZ']==p['SS_LOW_CUT_HZ']==0
    assert p['CS_FILTER_ORDER']==p['SS_FILTER_ORDER']==4
    assert p['TEMPLATE_CS_SIGMA']==20 and p['TEMPLATE_SS_SIGMA']==match and p['TEMPLATE_SS_LOWPASS_HZ']==700
    assert p['CS_MIN_FWHM_MS']==4 and p['SS_MAX_FWHM_MS']==4
    assert p['CS_MIN_AMPLITUDE_SNR']==p['SS_MIN_AMPLITUDE_SNR']==0
    assert not p['LOCAL_BASELINE'] and not p['TEMPLATE_PARALLEL'] and not p['TEMPLATE_WHITENING']

def test_custom_edits_saved_without_analysis_and_restored(dialog):
    d,restore=dialog;d.preset_box.setCurrentText('Microzone')
    d.controls['CS_THRESHOLD_SIGMA'].setValue(4.25)
    assert d.preset_box.currentText()=='Customize' and d.output is None
    d.preset_box.setCurrentText('1 PC');d.preset_box.setCurrentText('Customize')
    assert d.controls['CS_THRESHOLD_SIGMA'].value()==4.25
    d.controls['CS_THRESHOLD_SIGMA'].setValue(8)
    # Simulate fresh widget state without changing the persisted configuration.
    control=d.controls['CS_THRESHOLD_SIGMA'];control.blockSignals(True);control.setValue(99);control.blockSignals(False)
    restore(d)
    assert d.preset_box.currentText()=='Customize' and d.controls['CS_THRESHOLD_SIGMA'].value()==8
    d.preset_box.setCurrentText('1 PC');restore(d)
    assert d.preset_box.currentText()=='1 PC'
    d.window.setValue(500);d.roi.setCurrentIndex(-1)
    assert d.preset_box.currentText()=='1 PC'

def test_clean_pages_and_visual_layout(dialog,qtbot,tmp_path):
    d,_=dialog
    from mesc_reader_app.window import STYLE
    from PySide6.QtGui import QFontDatabase,QFont
    QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf')
    app=QApplication.instance();previous=app.styleSheet();app.setStyleSheet(STYLE)
    app.setFont(QFont('Arial',9))
    try:
        d.resize(1180,860);d.show();d.tabs.setCurrentIndex(1);d.preset_box.setCurrentText('1 PC');qtbot.wait(70)
        assert not any(key in d.controls for key in ('LOCAL_BASELINE','TEMPLATE_WHITENING','TEMPLATE_PARALLEL'))
        panel=d.tabs.widget(1)
        labels=[w.text().lower() for w in panel.findChildren(QLabel)+panel.findChildren(QCheckBox)+panel.findChildren(QPushButton)]
        assert not any(t in ('local noise','parallel templates','whiten noise','load cs templates','load ss templates','clear','view') for t in labels)
        assert d.preset_box.mapTo(d,d.preset_box.rect().topRight()).x()>d.width()-30
        assert d.method_tabs.width()>600
        d.grab().save(str(tmp_path/'threshold.png'))
        d.method_tabs.setCurrentIndex(1);qtbot.wait(50)
        assert d.settings()['params']['COMBO_DETECTION']
        assert d.preset_box.currentText()=='Customize'
        d.grab().save(str(tmp_path/'template.png'))
    finally:app.setStyleSheet(previous)
