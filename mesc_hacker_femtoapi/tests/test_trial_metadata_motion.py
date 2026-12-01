# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from pathlib import Path

import h5py
import numpy as np
import pytest

from mesc_reader_app.models import recording_start_time
from mesc_reader_app.motion import iter_motion_chunks, motion_envelope
from mesc_reader_app.reader import index_file, load_unit


def add_motion_curves(path):
    with h5py.File(path, "r+") as file:
        unit = file['MSession_0/MUnit_2']
        unit.attrs.update(MeasurementDatePosix=1788400257, MeasurementDateNanoSecs=352853800)
        for axis, key in zip("XYZ", (6, 8, 10)):
            curve = unit.create_group(f"Curve_{key}")
            curve.attrs.update(Name=f"RTMC {axis} correction (total)", CurveDataXType=1,
                               CurveDataXSize=100, CurveDataXRawX0=2., CurveDataXRawDelta=.03,
                               CurveDataXConversionType=0, CurveDataXConversionUnitName='ms',
                               CurveDataYType=2, CurveDataYConversionType=1, CurveDataYConversionUnitName='µm',
                               CurveDataYConversionConversionLinearScale=1/1024,
                               CurveDataYConversionConversionLinearOffset=-8192.)
            curve.create_dataset('CurveDataYIdxNextSample', data=np.array([3, 4, 100], dtype='uint64'))
            curve.create_dataset('CurveDataYRawData', data=[8388608., 8389632., 8387584.])


def test_exact_recording_timestamp_and_missing_date():
    text = recording_start_time({'MeasurementDatePosix': 1788400257, 'MeasurementDateNanoSecs': 352853800})
    assert '.352853800 ' in text
    assert text[-6] in '+-' and text[-3] == ':'
    assert recording_start_time({'CreationTime': 1788400257}) == 'Not recorded'
    assert recording_start_time({'MeasurementDatePosix': 1788400257, 'MeasurementDateNanoSecs': 1_000_000_000}) == 'Not recorded'


def test_motion_rle_boundaries_native_timing_and_peak_preservation(fixture_file):
    add_motion_curves(fixture_file)
    unit = load_unit(index_file(fixture_file)[0])
    assert [c.axis for c in unit.motion_curves] == list('XYZ')
    curve = unit.motion_curves[0]
    assert curve.interval_s == pytest.approx(.00003)
    values = np.concatenate([data for _, data in iter_motion_chunks(unit, curve, 2, 6, chunk_size=2)])
    np.testing.assert_array_equal(values, [0., 1., -1., -1.])
    result = motion_envelope(unit, .002, .005, max_bins=2)
    t, values = result['X']
    assert t[0] == .002
    assert values.max() == 1 and values.min() == -1
    assert curve.interval_s != unit.interval_s


def test_malformed_motion_is_excluded_with_explanation(fixture_file):
    add_motion_curves(fixture_file)
    with h5py.File(fixture_file, 'r+') as file:
        file['MSession_0/MUnit_2/Curve_6/CurveDataYIdxNextSample'][1] = 2
        file['MSession_0/MUnit_2/Curve_8'].attrs['CurveDataYConversionUnitName'] = 'pixels'
    unit = load_unit(index_file(fixture_file)[0])
    assert [c.axis for c in unit.motion_curves] == ['Z']
    assert len(unit.warnings) == 2


def test_expanded_metadata_navigation_timestamp_and_motion_view(qtbot, fixture_file, tmp_path):
    from PySide6.QtCore import QSettings
    from mesc_reader_app.window import MainWindow
    add_motion_curves(fixture_file)
    window = MainWindow()
    window.settings = QSettings(str(tmp_path/'prefs.ini'), QSettings.Format.IniFormat)
    qtbot.addWidget(window)
    window.show()
    window.open_file(fixture_file)
    qtbot.waitUntil(lambda: window.current_unit is not None and bool(window.images), timeout=10000)
    assert window.summary.topLevelItem(0).text(0) == 'Recording start'
    assert '.352853800 ' in window.summary.topLevelItem(0).text(1)
    window.meta_search.setText('CurveDataXRawDelta')
    assert len(window.meta_matches) == 3
    first = window.meta_tree.currentItem()
    window.meta_next.click()
    assert window.meta_tree.currentItem() is not first
    window.meta_previous.click()
    assert window.meta_tree.currentItem() is first
    window.meta_previous.click()
    assert window.meta_match_index == 2
    window.meta_search.clear()
    def expanded(node):
        assert not node.isHidden()
        if node.childCount():
            assert node.isExpanded()
        for i in range(node.childCount()):
            expanded(node.child(i))
    for i in range(window.meta_tree.topLevelItemCount()):
        expanded(window.meta_tree.topLevelItem(i))
    window.open_trace()
    trace = window.trace_dialogs[-1]
    trace.view_mode.setCurrentIndex(2)
    qtbot.waitUntil(lambda: len(trace.motion_plot_curves) == 3 and not trace.workers, timeout=10000)
    assert trace.graph.isVisible() and trace.motion_graph.isVisible()
    assert trace.curves and set(trace.motion_data) == set('XYZ')
    assert trace.motion_data['X'][0][0] == .002
    trace.motion_axes['Z'].setChecked(False)
    assert set(trace.motion_plot_curves) == set('XY')
    trace.view_mode.setCurrentIndex(1)
    qtbot.waitUntil(lambda: not trace.workers and not trace.timer.isActive(), timeout=10000)
    assert not trace.graph.isVisible() and trace.motion_graph.isVisible()
    window.close()


def test_mes86_actual_total_corrections():
    path = Path(__file__).resolve().parents[1]/'sample_data/20260903_B10_ASAP7_tri_MZ_puff.mesc'
    if not path.exists():
        pytest.skip('Optional MES 8.6 sample is absent')
    unit = load_unit(next(u for u in index_file(path) if u.path == '/MSession_0/MUnit_7'))
    assert len(unit.motion_curves) == 3
    for curve in unit.motion_curves:
        assert curve.samples == 333339 and curve.encoding == 'rle'
        assert curve.interval_s == pytest.approx(.00003)
        _, values = next(iter_motion_chunks(unit, curve, 0, 1))
        assert values[0] == 0
        # Independent whole-curve decompression verifies interior run boundaries
        # and conversion, not just the initial zero correction.
        with h5py.File(path, 'r') as file:
            group = file[curve.path]
            ends = group['CurveDataYIdxNextSample'][:].astype('int64')
            expected = np.repeat(group['CurveDataYRawData'][:], np.diff(np.r_[0, ends]))
            expected = expected*curve.scale+curve.offset
        actual = np.concatenate([v for _, v in iter_motion_chunks(unit, curve, 17000, 25000)])
        np.testing.assert_array_equal(actual, expected[17000:25000])


def test_dense_correction_and_motion_only_viewer(qtbot, fixture_file, tmp_path):
    from dataclasses import replace
    from PySide6.QtCore import QSettings
    from mesc_reader_app.trace_view import TraceDialog
    add_motion_curves(fixture_file)
    with h5py.File(fixture_file, 'r+') as file:
        group = file['MSession_0/MUnit_2/Curve_6']
        del group['CurveDataYIdxNextSample']
        del group['CurveDataYRawData']
        group.attrs['CurveDataYType'] = 1
        group.create_dataset('CurveDataYRawData', data=8388608.+np.arange(100)*1024)
    unit = load_unit(index_file(fixture_file)[0])
    assert unit.motion_curves[0].encoding == 'dense'
    _, values = next(iter_motion_chunks(unit, unit.motion_curves[0], 10, 14))
    np.testing.assert_array_equal(values, np.arange(10, 14))
    unit = replace(unit, method=999, mode='Unsupported intensity layout', layout=None, rois=[])
    assert unit.viewer_capable and not unit.trace_capable
    dialog = TraceDialog(unit, settings=QSettings(str(tmp_path/'motion.ini'), QSettings.Format.IniFormat))
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: len(dialog.motion_plot_curves) == 3 and not dialog.workers, timeout=10000)
    assert dialog.view_mode.currentData() == 'motion'
    assert not dialog.graph.isVisible() and dialog.motion_graph.isVisible()
    dialog.close()
