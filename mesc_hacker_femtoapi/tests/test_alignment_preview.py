"""Adaptive replay, rejection and GUI contracts; no hardware/API operations.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
from dataclasses import replace
import threading

import numpy as np
import pytest
from scipy import ndimage

from mesc_reader_app.alignment_preview import PreviewSettings,absolute_match_xyz,run_preview
from mesc_reader_app.models import CancelledError
from mesc_reader_app.registration import preprocess


@pytest.fixture
def pair():
    rng=np.random.default_rng(8)
    stack=ndimage.gaussian_filter(rng.normal(size=(2,21,64,72)),sigma=(0,1.4,1.1,1.1))
    plane=.75*stack[:,12]+.25*stack[:,13]
    reference=np.stack([ndimage.shift(a,(2.,-3.),order=3,mode='reflect') for a in plane])
    return reference,stack,np.arange(21)*2.


def test_replay_shrinks_uses_um_and_never_claims_physical_convergence(pair):
    ref,stack,z=pair
    r=run_preview(ref,stack,(.5,.7),z,PreviewSettings(initial_z_plane_count=11,x_limit_um=10,y_limit_um=10))
    assert len(r['iterations'])>=2
    np.testing.assert_allclose(r['iterations'][0]['matchedOffsetXYZ_um'],[1.5,-1.4,4.5],atol=.3)
    a,b=r['iterations'][:2]
    assert b['requestedStep_um']==a['requestedStep_um']*.5
    assert a['nextZHalfRange_um']==10 and b['nextZHalfRange_um']==5
    assert b['searchMaxZFromOrigin_um']-b['searchMinZFromOrigin_um']<a['searchMaxZFromOrigin_um']-a['searchMinZFromOrigin_um']
    assert max(abs(x) for x in b['residualXYZ_um'])<1
    assert r['stopReason']=='finer_stack_required' # original 2 um sampling cannot establish 1 um tolerance
    assert not r['hardwareCommandAllowed'] and not r['physicalConvergenceVerified']
    assert all(not row['freshAcquisition'] for row in r['iterations'])


def test_max_iterations_and_channel_selection(pair):
    ref,stack,z=pair
    ref[0]=0;stack[0]=0
    result=run_preview(ref,stack,(.5,.7),z,PreviewSettings(initial_z_plane_count=11,max_iterations=1),channel_indices=[1])
    assert len(result['iterations'])==1 and result['channelIndicesUsed']==[1]
    assert result['stopReason']=='maximum_iterations'
    with pytest.raises(ValueError,match='channel'):run_preview(ref,stack,(1,1),z,channel_indices=[])


def test_seven_plane_preview_preserves_original_plane_indices_when_striding(pair):
    ref,stack,z=pair
    result=run_preview(ref,stack,(.5,.7),z,PreviewSettings(max_iterations=1))
    assert result['iterations'][0]['sourcePlaneCount']==7
    assert result['settings']['initial_z_span_um']==24
    assert z[result['bestPlaneIndex0']]==result['zPositions_um'][int(np.argmax(result['znccProfile']))]
    assert np.interp(result['interpolatedPlaneIndex0'],np.arange(len(z)),z)==pytest.approx(result['matchedZ_um'])


def test_cumulative_limits_reject_recenter_not_clamp_to_wrong_target(pair):
    ref,stack,z=pair
    r=run_preview(ref,stack,(.5,.7),z,PreviewSettings(initial_z_plane_count=11,x_limit_um=1,y_limit_um=10))
    assert r['stopReason'] in ('review_required','no_peak')
    assert r['iterations'][0]['proposedRecenterXYZ_um']==[0,0,0]


def test_boundary_match_is_reviewed_without_followup_window(pair):
    _,stack,z=pair
    r=run_preview(stack[:,0],stack,(1,1),z,PreviewSettings(initial_z_plane_count=11))
    assert r['stopReason']=='no_peak' and len(r['iterations'])==1
    assert any('boundary' in flag for flag in r['qualityFlags'])


def test_invalid_window_and_cancel_are_rejected(pair):
    ref,stack,z=pair
    with pytest.raises(ValueError,match='three recorded'):run_preview(ref,stack,(1,1),z,PreviewSettings(initial_z_plane_count=11,initial_z_step_um=.1))
    with pytest.raises(ValueError,match='exceeds'):replace(PreviewSettings(),z_limit_um=10).validate()
    cancel=threading.Event();cancel.set()
    with pytest.raises(CancelledError):run_preview(ref,stack,(1,1),z,cancel=cancel)


def test_absolute_world_coordinates_apply_viewport_rotation():
    angle=np.pi/2
    inputs=dict(stackCenterXYZ_um=[100,200,-300],stackMetadata=dict(ReferenceViewport=dict(viewports=[dict(geomTransRot=[0,0,np.sin(angle/2),np.cos(angle/2)])])))
    np.testing.assert_allclose(absolute_match_xyz(inputs,[2,3,4]),[97,202,-296],atol=1e-8)
    assert absolute_match_xyz({},[1,2,3]) is None


@pytest.mark.parametrize('mode',['intensity','bandpass','gradient'])
def test_preprocessing_is_finite_with_brightness_variation(mode):
    rng=np.random.default_rng(2);image=rng.normal(size=(40,48))*3+1000
    out=preprocess(image,options=dict(mode=mode,localNormalize=True))
    assert np.isfinite(out).all() and np.std(out)>0
    with pytest.raises(ValueError):preprocess(image,options=dict(smoothSigmaPx=float('nan')))


def test_preview_gui_settings_and_exclusive_green_default(qtbot):
    from mesc_reader_app.matching_window import FovMatchDialog
    d=FovMatchDialog(reference_handle='12,0,3',stack_options=[('12,0,0','stack')]);qtbot.addWidget(d)
    assert d.settings().max_iterations==5 and d.settings().tolerance_um==1
    assert d.settings().initial_z_half_range_um==12 and d.z_step.value()==4 and d.z_planes.value()==7
    assert '24 µm total' in d.z_range_label.text() and not hasattr(d,'z_range')
    d.z_step.setValue(2);assert '±6 µm' in d.z_range_label.text()
    d.z_planes.setValue(9);assert '16 µm total' in d.z_range_label.text()
    assert d.settings().initial_z_half_range_um==8
    assert d.xy_route.currentText()=='Thorlabs stage' and d.z_route.currentText()=='Objective Z'
    assert not d.advanced_panel.isVisible() and len(d.image_items)==1
    d.advanced_toggle.setChecked(True);assert not d.advanced_panel.isHidden()
    assert d.channel_checks['UG'].isChecked() and not d.channel_checks['UR'].isChecked()
    d.channel_checks['UR'].setChecked(True)
    assert not d.channel_checks['UG'].isChecked() and d.channel_checks['UR'].isChecked()
    d.channel_checks['UG'].setChecked(True)
    assert sum(c.isChecked() for c in d.channel_checks.values())==1
    assert not hasattr(d,'control_button') and not hasattr(d,'xy_button')


@pytest.mark.parametrize('planes',[True,2,7.5,102])
def test_invalid_plane_counts_rejected(planes):
    with pytest.raises(ValueError,match='planes'):PreviewSettings(initial_z_plane_count=planes).validate()


def test_cached_gui_replay_exports_selected_settings_without_api(qtbot,monkeypatch,tmp_path,pair):
    import json
    from mesc_reader_app import matching_window as matching
    monkeypatch.setattr(matching,'PROJECT_ROOT',tmp_path)
    def forbidden(*args,**kwargs):raise AssertionError('Cached preview must not connect to FemtoAPI')
    monkeypatch.setattr(matching,'fetch_pair',forbidden)
    ref,stack,z=pair
    baseline=run_preview(ref,stack,(.5,.7),z,PreviewSettings(initial_z_plane_count=11))
    inputs=dict(referenceMeasurementHandle='12,0,3',referenceImageHandle='12,1,2',stackHandle='12,0,0',channels=['UG','UR'],
        pixelSizeXY_um=[.5,.7],stackCenterXYZ_um=[0,0,-100],stackMetadata=dict(BaseUnitMetadata=dict(minZ=0,pixelSizeZ=[2]),
        ReferenceViewport=dict(viewports=[dict(geomTransRot=[0,0,0,1])])))
    d=matching.FovMatchDialog();qtbot.addWidget(d);d.show_result((ref,stack,inputs,baseline,tmp_path))
    d.z_planes.setValue(11);d.channel_checks['UR'].setChecked(False);d.run_match()
    qtbot.waitUntil(lambda:d.job is None,timeout=10000)
    assert d.data[3]['selectedChannels']==['UG'] and d.table.rowCount()>=1
    assert d.data[3]['settings']['tolerance_um']==1
    saved=json.loads((d.data[-1]/'result.json').read_text())
    assert saved['mode']=='recorded_stack_replay' and saved['hardwareCommandsSent'] is False
    assert 'Recorded absolute center' in d.activity_log.toPlainText()
    for index in (1,2,0):d.comparison_combo.setCurrentIndex(index)
    d.apply_xy.setChecked(False);d.apply_xy.setChecked(True)


def test_live_service_routes_channels_visual_and_fault_are_explicit(qtbot):
    from mesc_reader_app.matching_window import FovMatchDialog
    d=FovMatchDialog();qtbot.addWidget(d);calls=[]
    def run(settings,routes,cancel,report,options):
        calls.append((settings,routes,options))
        image=np.indices((32,40))[0].astype(float)[None]
        report(dict(action='overlay',reference=image,current=image,channels=['UR'],pixel_size_xy_um=[1,1]))
        return dict(state='matched',final_xyz_um=[0,0,-100],finalMatchedTargetXYZ_um=[0,0,-100])
    d.configure_live_services(dict(supports=lambda r:r['xy']=='thorlabs',run=run))
    assert d.comparison_combo.currentText()=='Normalized difference'
    assert d.registration_methods()==dict(xy_method='zncc',z_metric='zncc')
    d.xy_method.setCurrentIndex(1);d.z_metric.setCurrentIndex(1)
    d.channel_checks['UR'].setChecked(True);d.z_route.setCurrentIndex(1)
    d.xy_route.setCurrentIndex(1);assert not d.live_button.isEnabled() and calls==[]
    d.xy_route.setCurrentIndex(0);d.run_live_match()
    qtbot.waitUntil(lambda:d.job is None,timeout=5000)
    assert calls[0][1]==dict(xy='thorlabs',z='ao') and calls[0][2]['channels']==['UR']
    assert calls[0][2]['registration']==dict(xy_method='phase_zncc',z_metric='gradient_zncc')
    assert d.live_visual is not None and len(d.image_items)==1 and 'MATCHED' in d.status.text()
    d.report_hardware_event(dict(action='stopped_error_no_retry',reason='uncertain'))
    assert not d.live_button.isEnabled() and d.hardware_fault


def test_missing_mes_focus_control_shows_setup_steps(qtbot):
    from mesc_reader_app.matching_window import FovMatchDialog
    dialog = FovMatchDialog()
    qtbot.addWidget(dialog)
    reason = 'MESZ5:Control: Require one visible native vfAbsoluteObjective (edit).'
    dialog.report_hardware_event(dict(action='stopped_error_no_retry', reason=reason))
    assert 'open AO Z-stack scan and tick Focusing' in dialog.status.text()
    assert 'Objective, FastZ and Sum' in dialog.status.text()
    assert reason in dialog.activity_log.toPlainText()


def test_xy_stop_is_not_relabelled_as_z_failure_at_completion(qtbot):
    from mesc_reader_app.matching_window import FovMatchDialog
    d=FovMatchDialog();qtbot.addWidget(d)
    assert d.z_step.maximum()==10
    assert 'up to 10 µm' in d.z_step.toolTip() and 'up to 4 µm' in d.z_step.toolTip()
    d.z_step.setValue(10)
    assert d.settings().initial_z_half_range_um==30
    d.report_hardware_event(dict(action='acquiring_stack',iteration=1,center_xyz_um=[0,0,-100],z_half_range_um=6,z_step_um=2))
    d.report_hardware_event(dict(action='stopped_no_peak',iteration=1,classification='ambiguous_xy_correspondence',
        reason='Competing XY matches',candidate_z_residual_um=-2.,jointZncc=.554))
    assert d.rows[0]['residualXYZ_um']==[None,None,-2.]
    assert d.rows[0]['jointZncc']==.554
    d.live_finished(dict(state='stopped_no_peak',stopClassification='ambiguous_xy_correspondence',stopReason='Competing XY matches'))
    assert 'XY alignment unconfirmed' in d.status.text()
    assert 'XY alignment unconfirmed' in d.table.item(0,6).text()
    assert 'Z peak' not in d.status.text()


def test_edge_recenter_reports_same_spacing_without_marking_a_match(qtbot):
    from mesc_reader_app.matching_window import FovMatchDialog
    dialog = FovMatchDialog()
    qtbot.addWidget(dialog)
    dialog.report_hardware_event(dict(action='recentering_edge_z', iteration=1, attempt=1,
        from_z_um=-17157.3, edge_z_um=-17169.3, z_half_range_um=12, z_step_um=4, jointZncc=.79))
    assert 'repeating at 4 µm steps' in dialog.status.text()
    assert 'clear edge slope' in dialog.table.item(0,6).text()
    assert dialog.rows[0]['residualXYZ_um'] == [None,None,None]


def test_live_no_peak_is_visible_and_cancellation_never_claims_no_motion(qtbot):
    from types import SimpleNamespace
    from mesc_reader_app.matching_window import FovMatchDialog
    d=FovMatchDialog();qtbot.addWidget(d);d.display_mode='live'
    d.report_hardware_event(dict(action='acquiring_stack',iteration=3,center_xyz_um=[0,0,-100],z_half_range_um=5,z_step_um=1))
    d.report_hardware_event(dict(action='stopped_no_peak',iteration=3,reason='broad peak'))
    assert d.table.rowCount()==1 and d.table.item(0,0).text()=='3'
    assert d.table.item(0,2).text()=='—' and 'Z peak unconfirmed' in d.table.item(0,6).text()
    d.job=SimpleNamespace(cancel=threading.Event())
    d.update_buttons()
    assert d.live_button.text() == 'Cancel' and d.live_button.isEnabled()
    d.live_button.click()
    assert d.job.cancel.is_set() and d.live_button.text() == 'Stopping…'
    d.job_finished()
    assert d.live_button.text() == 'RUN'
    assert d.tolerance.parent().title() == 'Automatic alignment'
    assert d.channels_layout.count() == 2
    assert 'No hardware command was sent' not in d.status.text() and 'last confirmed hardware state' in d.status.text()


def test_compact_axis_has_at_most_three_major_labels(qtbot):
    from mesc_reader_app.matching_window import CompactChartAxis
    axis=CompactChartAxis('left')
    for low,high in [(0,1),(-1.05,1.05),(.751,.754)]:
        spacing=axis.tickSpacing(low,high,40)[0][0]
        count=np.floor(high/spacing+1e-9)-np.ceil(low/spacing-1e-9)+1
        assert 0<count<=3


def test_live_iteration_status_and_compact_plots_below_square_reference(qtbot):
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QHeaderView, QProgressBar
    from mesc_reader_app.matching_window import FovMatchDialog

    dialog = FovMatchDialog()
    qtbot.addWidget(dialog)
    assert dialog.width() == dialog.height() == 800
    dialog.show()
    view = dialog.image_plots[0].getViewBox()

    def is_square():
        size = view.geometry()
        return size.height() > 100 and abs(size.width() - size.height()) < 3

    qtbot.waitUntil(is_square)
    assert dialog.table.horizontalHeader().sectionResizeMode(6) == QHeaderView.ResizeMode.Stretch
    viewer = dialog.image_plots[0].geometry()
    residual = dialog.history_plot.geometry()
    profile = dialog.profile_plot.geometry()
    assert residual.top() >= viewer.bottom() and profile.top() == residual.top()
    assert profile.left() >= residual.right() and profile.height() < viewer.height()
    assert abs(profile.width() - residual.width()) < 2
    assert dialog.history_plot.legend is None
    assert dialog.table.geometry().top() > dialog.graphics.geometry().bottom()
    assert dialog.activity_log.geometry().top() > dialog.table.geometry().bottom()
    assert not dialog.findChildren(QProgressBar)
    dialog.layout().activate()
    footer_controls = (dialog.previous_iteration, dialog.review_label, dialog.next_iteration,
                       dialog.channel_combo, dialog.export_button, dialog.comparison_combo)
    rects = [QRect(widget.mapTo(dialog, QPoint()), widget.size()) for widget in footer_controls]
    assert all(dialog.rect().contains(rect) for rect in rects)
    assert all(not rect.intersects(other) for i, rect in enumerate(rects) for other in rects[i + 1:])
    assert len({widget.geometry().center().y() for widget in footer_controls})<=2
    assert dialog.apply_xy.isHidden() and dialog.translated_rois_button.isHidden()
    assert dialog.z_route.parent().title()=='Actuators'
    assert dialog.reference_label.parent()==dialog.settings_panel
    assert dialog.activity_log.height()<80
    dialog.tips_button.click()
    assert dialog.tips_dialog.isVisible()
    dialog.tips_dialog.close()
    finish = threading.Event()

    def run(settings, routes, cancel, report, options):
        report(dict(action='acquiring_stack', iteration=2))
        report(dict(action='matching_images', iteration=2))
        finish.wait(5)
        return dict(state='matched', final_xyz_um=[0, 0, -100])

    dialog.configure_live_services(dict(supports=lambda routes: True, run=run))
    dialog.run_live_match()
    try:
        qtbot.waitUntil(lambda: 'Calculating XYZ' in dialog.status.text())
        assert dialog.iteration_status.text() == 'Iteration 2 of 5'
    finally:
        finish.set()
    qtbot.waitUntil(lambda: dialog.job is None)
    assert dialog.iteration_status.text() == 'Iteration 2 of 5'
    assert 'MATCHED' in dialog.status.text()


def test_close_releases_owner_without_blocking_the_viewer(qtbot):
    from mesc_reader_app.matching_window import FovMatchDialog

    dialog = FovMatchDialog()
    qtbot.addWidget(dialog)
    requested = threading.Event()
    allow_release = threading.Event()

    def release():
        requested.set()
        return allow_release.wait(5)

    dialog.configure_live_services(dict(supports=lambda routes: False, close=release))
    dialog.show()
    assert not dialog.close()
    qtbot.waitUntil(requested.is_set)
    assert dialog.isVisible() and dialog.releasing_owner
    assert 'Checking' in dialog.status.text()
    allow_release.set()
    qtbot.waitUntil(lambda: not dialog.isVisible())


def test_viewer_finishes_closing_after_match_window_releases(qtbot):
    from mesc_reader_app.femto_window import FemtoMainWindow
    from mesc_reader_app.matching_window import FovMatchDialog
    viewer=FemtoMainWindow();qtbot.addWidget(viewer);viewer.connection_timer.stop()
    dialog=FovMatchDialog(viewer);qtbot.addWidget(dialog)
    dialog.configure_live_services(dict(supports=lambda routes:False,close=lambda:True))
    viewer.matching_dialog=dialog
    viewer.show();dialog.show()
    assert not viewer.close()
    qtbot.waitUntil(lambda:not viewer.isVisible() and not dialog.isVisible())


def test_external_move_removes_only_current_iteration_and_reports_restart_without_fault(qtbot):
    from mesc_reader_app.matching_window import FovMatchDialog
    d=FovMatchDialog();qtbot.addWidget(d);d.display_mode='live'
    for iteration in (1,2):
        d.report_hardware_event(dict(action='peak_found',iteration=iteration,
            target_xyz_um=[0,0,-100],residual_xyz_um=[0,0,0],z_half_range_um=3,z_step_um=1,jointZncc=.97))
    assert d.table.rowCount()==2
    d.report_hardware_event(dict(action='iteration_discarded_external_move',iteration=2))
    assert d.table.rowCount()==1 and d.table.item(0,0).text()=='1' and d.live_visual is None
    d.report_hardware_event(dict(action='restarting_iteration',iteration=2,attempt=2))
    assert 'RESTARTING iteration 2' in d.status.text() and not d.hardware_fault


def test_live_search_range_is_relative_to_actual_center_when_z_is_held(qtbot):
    from mesc_reader_app.matching_window import FovMatchDialog
    d=FovMatchDialog();qtbot.addWidget(d);d.display_mode='live'
    center=-17235.3
    d.report_hardware_event(dict(action='acquiring_stack',iteration=1,center_xyz_um=[0,0,center],
        z_half_range_um=12,z_step_um=4,z_plane_count=7))
    d.report_hardware_event(dict(action='peak_found',iteration=1,search_center_xyz_um=[0,0,center],
        target_xyz_um=[0,0,center],residual_xyz_um=[0,0,.5],z_half_range_um=12,z_step_um=4,jointZncc=.97))
    assert d.table.item(0,1).text()=='-12.0 … +12.0'
    assert d.rows[0]['searchMinZFromOrigin_um']==center-12
    assert f'{center:+.3f}' in d.table.item(0,1).toolTip()


def test_preview_clipped_range_is_relative_to_virtual_search_center(qtbot):
    from mesc_reader_app.matching_window import FovMatchDialog
    d=FovMatchDialog();qtbot.addWidget(d)
    d.update_iteration(dict(iteration=2,searchMinZFromOrigin_um=1,searchMaxZFromOrigin_um=9,
        searchCenterZFromOrigin_um=3,residualXYZ_um=[0,0,0],jointZncc=.9,status='preview',qualityFlags=[]))
    assert d.table.item(0,1).text()=='-2.0 … +6.0'


def test_iteration_arrows_review_frozen_images_while_new_results_arrive(qtbot):
    from mesc_reader_app.matching_window import FovMatchDialog
    d=FovMatchDialog();qtbot.addWidget(d);d.display_mode='live'
    for i in (1,2):
        d.current_live_iteration=i;a=np.full((1,16,16),i,dtype=float)
        d.report_hardware_event(dict(action='overlay',reference=a,current=a,channels=['UG'],pixel_size_xy_um=[1,1]))
    d.previous_iteration.click();assert d.qc_selected==1 and d.live_visual['current'][0,0,0]==1
    d.current_live_iteration=3;b=np.full((1,16,16),3.)
    d.report_hardware_event(dict(action='overlay',reference=b,current=b,channels=['UG'],pixel_size_xy_um=[1,1]))
    b[:]=99 # Cached history must remain an immutable display snapshot.
    assert d.live_visual['current'][0,0,0]==1
    d.next_iteration.click();assert d.qc_selected==2
    d.next_iteration.click();assert d.qc_selected is None and d.live_visual['current'][0,0,0]==3
    assert not d.next_iteration.isEnabled()
