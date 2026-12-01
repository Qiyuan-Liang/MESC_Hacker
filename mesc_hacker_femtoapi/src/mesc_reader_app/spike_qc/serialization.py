"""Standalone detector NPZ writer, using its original export builder."""
import copy
import json
import re
from pathlib import Path
import numpy as np
from .. import __version__
from .vendor.processing import compute_event_snrs, EVENT_SNR_POLICY
from .vendor.boundaries import protected_preprocess
APP_VERSION = 'MESC Hacker ' + __version__


def json_safe(value):
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, np.ndarray)):
        return [json_safe(v) for v in value]
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, (np.integer, np.bool_)):
        return value.item()
    return value

def output_paths(data, fallback_folder):
    source = Path(data['session_path'])
    folder = Path(data.get('source_folder') or fallback_folder or source.parent)
    base = data.get('output_basename') or source.stem
    if data.get('loaded_detection_result') and source.suffix.lower() == '.npz' and not data.get('output_basename'):
        base = base.removesuffix('_analyzed').removesuffix('_labels')
    destination = folder / 'spike_detection' / (base + '_analyzed.npz')
    return destination, [destination, destination.with_suffix('.npy'),
        destination.with_name(destination.stem + '_settings.json')]

def _stats_window_ms(spike_type):
    """Per-type waveform window used for SNR/FWHM statistics.

    Keep this centralized so summary text and Spike Statistics viewer stay aligned.
    """
    return 100.0 if str(spike_type).upper() == 'CS' else 50.0

class ExportBuilder:
    master_folder = None
    def _annotation_session_id(self, data):
        return data['source_session_id']
    def _get_waveform_source_trace_for_stats(self, data, cell):
        return data['results'][cell]['stats_source_trace']
    def _build_detection_export(self, data, settings=None):
            settings = copy.deepcopy(settings if settings is not None else self._current_settings_snapshot())
            params, baseline_params = settings['params'], settings['baseline_params']
            time_ms = np.array(data.get('time_ms', []))
            raw_data = np.array(data.get('raw_data', []))
            fs_save = float(data.get('fs', 1000.0))
            avg_frames_save = int(settings['ui']['avg_frames'])
            frame_mode_save = params.get('FRAME_PROCESSING_MODE', 'Rolling average')
            # Build cs_traces and ss_traces column-stacked if results exist
            cs_traces = np.array([])
            ss_traces = np.array([])
            raw_sigmas = np.array([])
            processed_raw_data = np.array([])
            baseline_traces = np.array([])
            event_snr_cs = []
            event_snr_ss = []
            event_fwhm_cs = []
            event_fwhm_ss = []
            event_minus_dff_percent_cs = []
            event_minus_dff_percent_ss = []
            event_waveforms_minus_dff_percent_cs = []
            event_waveforms_minus_dff_percent_ss = []
            res_list = data.get('results', [])
            if res_list and len(time_ms) > 0:
                n_samples = len(time_ms)
                cs_traces = np.column_stack([r.get('cs_trace', np.zeros(n_samples)) if r is not None else np.zeros(n_samples) for r in res_list])
                ss_traces = np.column_stack([r.get('ss_trace', np.zeros(n_samples)) if r is not None else np.zeros(n_samples) for r in res_list])
                raw_sigmas = np.array([r.get('raw_sigma', np.nan) if r is not None else np.nan for r in res_list])
                proc_cols = []
                base_cols = []
                for cell_i in range(raw_data.shape[1] if raw_data.ndim == 2 else 0):
                    raw_cell_i = np.asarray(raw_data[:, cell_i], dtype=float)
                    raw_proc_i, base_i, _ = protected_preprocess(raw_cell_i, fs_save, params, baseline_params, avg_frames_save, frame_mode_save)
                    proc_cols.append(np.asarray(raw_proc_i, dtype=float))
                    base_cols.append(np.asarray(base_i, dtype=float))
                if len(proc_cols) > 0:
                    processed_raw_data = np.column_stack(proc_cols)
                    baseline_traces = np.column_stack(base_cols)

                def _minus_dff_at_event(raw_proc_arr, baseline_arr, peak_idx, spike_type):
                    p0 = int(peak_idx)
                    n = int(raw_proc_arr.size)
                    win_ms = _stats_window_ms(spike_type)
                    half = max(2, int(round((win_ms * 0.25 / 1000.0) * fs_save)))
                    s0 = max(0, p0 - half)
                    e0 = min(n, p0 + half + 1)
                    if e0 <= s0:
                        return np.nan
                    local = np.asarray(raw_proc_arr[s0:e0]).copy()
                    valid_here = ~data['results'][0]['recording_exclusion_mask'][s0:e0]
                    local[~valid_here] = np.nan
                    if not np.any(np.isfinite(local)):
                        return np.nan
                    if bool(params.get('NEGATIVE_GOING', True)):
                        pk = int(s0 + np.nanargmin(local))
                    else:
                        pk = int(s0 + np.nanargmax(local))
                    f0 = float(baseline_arr[pk]) if 0 <= pk < baseline_arr.size else np.nan
                    if (not np.isfinite(f0)) or abs(f0) <= 1e-12:
                        return np.nan
                    dff = 100.0 * (float(raw_proc_arr[pk]) - f0) / abs(f0)
                    return float(-dff if bool(params.get('NEGATIVE_GOING', True)) else dff)

                def _event_waveforms_minus_dff(raw_proc_arr, baseline_arr, peaks, spike_type):
                    out = []
                    half = int(round((_stats_window_ms(spike_type) / 2.0 / 1000.0) * fs_save))
                    if half < 2:
                        return np.array([], dtype=object)
                    for pp in np.asarray(peaks, dtype=int).ravel():
                        s0 = int(pp) - half
                        e0 = int(pp) + half
                        if s0 < 0 or e0 > raw_proc_arr.size or np.any(data['results'][0]['recording_exclusion_mask'][s0:e0]):
                            continue
                        denom = np.where(np.abs(baseline_arr[s0:e0]) > 1e-12, np.abs(baseline_arr[s0:e0]), np.nan)
                        w = 100.0 * (raw_proc_arr[s0:e0] - baseline_arr[s0:e0]) / denom
                        if bool(params.get('NEGATIVE_GOING', True)):
                            w = -w
                        out.append(np.asarray(w, dtype=float))
                    return np.array(out, dtype=object)

                for cell_i, r in enumerate(res_list):
                    if r is None:
                        event_snr_cs.append(np.array([], dtype=float))
                        event_snr_ss.append(np.array([], dtype=float))
                        event_fwhm_cs.append(np.array([], dtype=float))
                        event_fwhm_ss.append(np.array([], dtype=float))
                        event_minus_dff_percent_cs.append(np.array([], dtype=float))
                        event_minus_dff_percent_ss.append(np.array([], dtype=float))
                        event_waveforms_minus_dff_percent_cs.append(np.array([], dtype=object))
                        event_waveforms_minus_dff_percent_ss.append(np.array([], dtype=object))
                        continue
                    trace_stats = self._get_waveform_source_trace_for_stats(data, cell_i)
                    if trace_stats is None:
                        trace_stats = np.asarray(r.get('detrended', np.zeros(n_samples)), dtype=float)
                    cs_peaks_i = np.asarray(r.get('cs_peaks', []), dtype=int)
                    ss_peaks_i = np.asarray(r.get('ss_peaks', []), dtype=int)
                    try:
                        cs_snr_i = np.asarray(compute_event_snrs(r, 'CS', fs_save, window_ms=_stats_window_ms('CS'), max_per_cell=None, trace_override=trace_stats), dtype=float)
                    except Exception:
                        cs_snr_i = np.array([], dtype=float)
                    try:
                        ss_snr_i = np.asarray(compute_event_snrs(r, 'SS', fs_save, window_ms=_stats_window_ms('SS'), max_per_cell=None, trace_override=trace_stats), dtype=float)
                    except Exception:
                        ss_snr_i = np.array([], dtype=float)
                    cs_fwhm_i = np.asarray([row['fwhm_ms'] for row in r.get('event_widths_cs', [])], dtype=float)
                    ss_fwhm_i = np.asarray([row['fwhm_ms'] for row in r.get('event_widths_ss', [])], dtype=float)
                    if len(cs_snr_i) != len(cs_peaks_i) or len(ss_snr_i) != len(ss_peaks_i):
                        raise ValueError('Event SNR export does not match the labelled/detected event count.')
                    raw_proc_i = processed_raw_data[:, cell_i] if processed_raw_data.ndim == 2 and cell_i < processed_raw_data.shape[1] else np.asarray(raw_data[:, cell_i], dtype=float)
                    base_i = baseline_traces[:, cell_i] if baseline_traces.ndim == 2 and cell_i < baseline_traces.shape[1] else np.zeros_like(raw_proc_i)
                    event_snr_cs.append(cs_snr_i)
                    event_snr_ss.append(ss_snr_i)
                    event_fwhm_cs.append(cs_fwhm_i)
                    event_fwhm_ss.append(ss_fwhm_i)
                    event_minus_dff_percent_cs.append(np.asarray([_minus_dff_at_event(raw_proc_i, base_i, pp, 'CS') for pp in cs_peaks_i], dtype=float))
                    event_minus_dff_percent_ss.append(np.asarray([_minus_dff_at_event(raw_proc_i, base_i, pp, 'SS') for pp in ss_peaks_i], dtype=float))
                    for kind, peaks, values in (('cs', cs_peaks_i, event_minus_dff_percent_cs[-1]), ('ss', ss_peaks_i, event_minus_dff_percent_ss[-1])):
                        r['event_minus_dff_percent_'+kind] = values.copy()
                        r['dff_indices_'+kind] = peaks.copy()
                    event_waveforms_minus_dff_percent_cs.append(_event_waveforms_minus_dff(raw_proc_i, base_i, cs_peaks_i, 'CS'))
                    event_waveforms_minus_dff_percent_ss.append(_event_waveforms_minus_dff(raw_proc_i, base_i, ss_peaks_i, 'SS'))
            else:
                cs_traces = np.array([])
                ss_traces = np.array([])
                raw_sigmas = np.array([])


            analysis_settings = {
                'app_version': APP_VERSION,
                'detection_method': data.get('result_method', params.get('DETECTION_METHOD', 'Threshold')),
                'combo_detection': bool(params.get('COMBO_DETECTION', False)),
                'template_whitening_cells': [res.get('template_whitening') for res in data['results']],
                'combo_cells': [res.get('combo') for res in data['results']] if params.get('COMBO_DETECTION') else [],
                'timestamp_convention': 'input time_ms, original origin preserved',
                'input_time_unit': data.get('input_time_unit', 'ms'),
                'input_warnings': list(data.get('load_warnings', [])),
                'effective_settings': data.get('effective_settings', {}),
                'width_policy': 'candidate-centered; uncertain retained with NaN',
                'observation_policy': 'initial/final blanks excluded before preprocessing, detection and analysis; analysis_valid_mask is authoritative; raw_data retains original excluded samples for viewing',
                'ss_mask_policy': 'pre/post exclusion without signal zeroing; template support also excluded',
                'baseline_params': dict(baseline_params),
                'frame_processing_mode': frame_mode_save,
                'avg_frames': int(avg_frames_save),
                'negative_going': bool(params.get('NEGATIVE_GOING', True)),
                'params': dict(params),
                'stats_windows_ms': {'CS': _stats_window_ms('CS'), 'SS': _stats_window_ms('SS')},
                'event_snr_policy': dict(EVENT_SNR_POLICY),
                'event_metric_units': {
                    'event_minus_dff_percent': '-dF/F (%) for negative-going traces',
                    'event_snr': 'amplitude / local MAD sigma, matching Spike Statistics',
                    'event_fwhm_ms': 'FWHM in ms, matching Spike Statistics source traces',
                },
            }

            cs_masks = np.column_stack([r['cs_exclusion_mask'] for r in data['results']])
            ss_masks = np.column_stack([r['ss_exclusion_mask'] for r in data['results']])
            width_report = [{key: r.get(key, []) for key in
                ('cs_width_candidates', 'ss_width_candidates', 'event_widths_cs', 'event_widths_ss')}
                for r in data['results']]
            width_report = [{key: [{field: (None if isinstance(value, (float, np.floating)) and not np.isfinite(value) else value)
                for field, value in row.items()} for row in rows] for key, rows in cell.items()} for cell in width_report]
            runtime_fields = ('det_method', 'threshold_mode', 'negative_going', 'local_baseline',
                'sigma_cs', 'sigma_ss', 'cs_threshold_used', 'ss_threshold_used',
                'cs_candidate_diagnostics', 'ss_candidate_diagnostics', 'width_alignment_ms',
                'template_whitening', 'combo', 'denoise_enabled', 'denoise_meta',
                'ss_fwhm_filter_removed', 'ss_fwhm_filter_uncertain', 'ss_width_source',
                'cs_detection_enabled', 'ss_detection_enabled', 'manual_labels')
            runtime = [{key: r[key] for key in runtime_fields if key in r} for r in data['results']]
            extra_traces = {key + 's': np.column_stack([
                r.get(key, np.full(n_samples, np.nan)) for r in data['results']])
                for key in ('cs_similarity_trace', 'ss_similarity_trace', 'cs_threshold_trace', 'ss_threshold_trace')}
            save_payload = dict(
                                **extra_traces,
                                source_session_json=json.dumps(dict(source_session_id=self._annotation_session_id(data), output_basename=output_paths(data, self.master_folder)[0].stem.removesuffix('_analyzed'))),
                                analysis_valid_mask=~np.asarray(data['results'][0]['recording_exclusion_mask'], dtype=bool),
                                detection_runtime_json=json.dumps(json_safe(runtime), allow_nan=False),
                                gui_settings_json=json.dumps(settings),
                                cs_exclusion_mask=cs_masks, ss_exclusion_mask=ss_masks,
                                recording_duration_s=len(time_ms)/fs_save,
                                analysis_duration_s=float(np.sum(~data['results'][0]['recording_exclusion_mask'])/fs_save),
                                valid_duration_cs_s=np.sum(~cs_masks, axis=0)/fs_save,
                                valid_duration_ss_s=np.sum(~ss_masks, axis=0)/fs_save,
                                width_quality_json=json.dumps(width_report, allow_nan=False),
                                spike_qc_json=json.dumps([r.get('spike_qc', {}) for r in data['results']], allow_nan=False),
                                time_ms=time_ms,
                                raw_data=raw_data,
                                processed_raw_data=processed_raw_data,
                                baseline_traces=baseline_traces,
                                cs_traces=cs_traces,
                                ss_traces=ss_traces,
                                spike_times_cs=np.array(data.get('spike_times_cs', []), dtype=object),
                                spike_times_ss=np.array(data.get('spike_times_ss', []), dtype=object),
                                cell_names=np.array(data.get('cell_names', [])),
                                fs=fs_save,
                                raw_sigmas=raw_sigmas,
                                event_snr_cs=np.array(event_snr_cs, dtype=object),
                                event_snr_ss=np.array(event_snr_ss, dtype=object),
                                event_fwhm_cs=np.array(event_fwhm_cs, dtype=object),
                                event_fwhm_ss=np.array(event_fwhm_ss, dtype=object),
                                event_minus_dff_percent_cs=np.array(event_minus_dff_percent_cs, dtype=object),
                                event_minus_dff_percent_ss=np.array(event_minus_dff_percent_ss, dtype=object),
                                event_waveforms_minus_dff_percent_cs=np.array(event_waveforms_minus_dff_percent_cs, dtype=object),
                                event_waveforms_minus_dff_percent_ss=np.array(event_waveforms_minus_dff_percent_ss, dtype=object),
                                analysis_settings_json=json.dumps(analysis_settings),
                                baseline_params_json=json.dumps(dict(baseline_params)),
                                detection_params_json=json.dumps(dict(params)))
            return save_payload


def build_payload(output):
    """Use the standalone writer on the immutable published run, all selected ROIs."""
    recording=output['recording'];s=copy.deepcopy(output['settings'])
    params=dict(s['params'],FRAME_PROCESSING_MODE=s['frame_mode'])
    settings=dict(params=params,baseline_params=s['baseline'],ui=dict(avg_frames=s['frames']),
                  template_sources={'CS':[],'SS':[]})
    basename=re.sub(r'[<>:"/\\|?*]', '_',recording.title).strip() or 'recording'
    data=dict(time_ms=recording.time_ms,raw_data=recording.values,fs=output['fs'],
              cell_names=recording.names,results=copy.deepcopy(output['results']),
              session_path=basename+'.csv',source_session_id=recording.source_id or recording.title,
              result_method='Template Matching + Combo' if params.get('COMBO_DETECTION') else params['DETECTION_METHOD'])
    for kind in ('cs','ss'):
        data['spike_times_'+kind]=[recording.time_ms[r[kind+'_peaks']] for r in output['results']]
    return ExportBuilder()._build_detection_export(data,settings)


def save_detection(path, output):
    """Atomic NPZ publication; original recordings are never modified."""
    import os,tempfile
    path=Path(path)
    payload=build_payload(output)
    fd,temp=tempfile.mkstemp(prefix='.spike_qc_',suffix='.npz',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:np.savez_compressed(stream,**payload)
        os.replace(temp,path)
    finally:
        if os.path.exists(temp):os.unlink(temp)
    return path
