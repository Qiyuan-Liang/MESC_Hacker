"""CPU entry points borrowed unchanged from standalone gui.py."""
import numpy as np
from .vendor.processing import process_cell_simple, process_cell_template_matching
from .vendor.combo import process_cell_combo
from .vendor.qc import run_with_qc
from .vendor.validation import mask_windows
from .vendor.boundaries import observation_bounds, protected_preprocess, embed_observed_result
from .vendor.denoise import adaptive_wavelet_denoise

def _detect_cell(raw, fs, params, baseline_params, frames, frame_mode, templates, denoise_cfg,
                 fixed_exclusion_masks=None, fixed_whitening=None):
    start, stop = observation_bounds(len(raw), fs, params.get('INITIAL_BLANK_MS', 150.0),
                                      params.get('FINAL_BLANK_MS', 50.0))
    minimum = 6*max(int(params.get('CS_FILTER_ORDER', 4)), int(params.get('SS_FILTER_ORDER', 4)))+4
    if stop-start < minimum or frames > stop-start:
        raise ValueError(f'Boundary blanks leave {stop-start} samples; at least {minimum} observed samples (and at least the frame count) are required for these filters. Reduce the blanks/frame count or use a longer recording.')
    local = dict(params, INITIAL_BLANK_MS=0.0, FINAL_BLANK_MS=0.0)
    masks = ({key: np.asarray(value)[start:stop] for key, value in fixed_exclusion_masks.items()}
             if fixed_exclusion_masks is not None else None)
    result = _detect_observed_cell(np.asarray(raw)[start:stop], fs, local, baseline_params,
        frames, frame_mode, templates, denoise_cfg, fixed_exclusion_masks=masks,
        fixed_whitening=fixed_whitening)
    return embed_observed_result(result, len(raw), start, stop)


def _detect_observed_cell(raw, fs, params, baseline_params, frames, frame_mode, templates, denoise_cfg,
                 fixed_exclusion_masks=None, fixed_whitening=None):
    """CPU-only detection job. No QWidget or mutable GUI state is used here."""
    raw_proc, baseline, _ = protected_preprocess(raw, fs, params, baseline_params, frames, frame_mode)
    corrected = raw_proc - baseline
    denoise_meta = {'ok': False, 'error': 'disabled'}
    ss_input = cs_input = corrected
    if params.get('DENOISE_ENABLED', False):
        denoised, denoise_meta = adaptive_wavelet_denoise(corrected, fs, cfg=denoise_cfg)
        if not denoise_meta.get('ok', False):
            raise ValueError(f"Denoising failed: {denoise_meta.get('error', 'unknown error')}")
        ss_input = denoised
        if params.get('DENOISE_APPLY_TO_CS', False):
            cs_input = denoised
    sign = -1.0 if params.get('NEGATIVE_GOING', True) else 1.0
    common = dict(
        negative_going=params.get('NEGATIVE_GOING', True),
        cs_low_cut=params.get('CS_LOW_CUT_HZ', 0.0),
        cs_high_cut=params.get('CS_HIGH_CUT_HZ', 150.0),
        cs_min_dist_ms=params.get('CS_MIN_DIST_MS', 25.0),
        cs_min_fwhm_ms=0.0,
        ss_low_cut=params.get('SS_LOW_CUT_HZ', 0.0),
        ss_high_cut=params.get('SS_HIGH_CUT_HZ', 0.0),
        ss_min_dist_ms=params.get('SS_MIN_DIST_MS', 3.0),
        ss_blank_ms=params.get('SS_BLANK_MS', 18.0),
        ss_mask_pre_ms=mask_windows(params)[0],
        ss_mask_post_ms=mask_windows(params)[1],
        initial_blank_ms=params.get('INITIAL_BLANK_MS', 150.0),
        use_preprocessed=True, pre_detrended=corrected * sign,
        pre_baseline=baseline, pre_detrended_cs=cs_input * sign,
        pre_detrended_ss=ss_input * sign,
        cs_order=int(params.get('CS_FILTER_ORDER', 4)),
        ss_order=int(params.get('SS_FILTER_ORDER', 4)),
    )
    if params.get('COMBO_DETECTION') or params.get('DETECTION_METHOD') == 'Template Matching':
        template_options = dict(
            cs_thresh_sigma=params.get('TEMPLATE_CS_SIGMA', 30.0),
            cs_min_filtered_peak_sigma=0.0,
            ss_thresh_sigma=params.get('TEMPLATE_SS_SIGMA', 5.0),
            template_match_method=params.get('TEMPLATE_MATCH_METHOD', 'LLR Probability Vector'),
            cs_similarity_threshold=params.get('TEMPLATE_CS_SIMILARITY', .90),
            ss_similarity_threshold=params.get('TEMPLATE_SS_SIMILARITY', .80),
            similarity_min_response_sigma=0.0,
            template_ss_lowpass_hz=params.get('TEMPLATE_SS_LOWPASS_HZ', 700.0),
            template_whitening=bool(params.get('TEMPLATE_WHITENING', False)),
            fixed_whitening=fixed_whitening,
            fixed_exclusion_masks=fixed_exclusion_masks,
            parallel_match=bool(params.get('TEMPLATE_PARALLEL', False)),
            parallel_groups=int(params.get('TEMPLATE_PARALLEL_GROUPS', 3)),
            parallel_components=int(params.get('TEMPLATE_PARALLEL_COMPONENTS', 2)),
            cs_selected_groups=params.get('TEMPLATE_CS_SELECTED_GROUPS'),
            ss_selected_groups=params.get('TEMPLATE_SS_SELECTED_GROUPS'))
        if params.get('COMBO_DETECTION'):
            result = process_cell_combo(raw_proc, fs, common=common,
                seed_options=dict(cs_thresh_sigma=params.get('CS_THRESHOLD_SIGMA', 6.0),
                    ss_thresh_sigma=params.get('SS_THRESHOLD_SIGMA', 3.0),
                    local_baseline=bool(params.get('LOCAL_BASELINE', False)),
                    local_baseline_cs_ms=float(params.get('LOCAL_BASELINE_CS_MS', 200.0)),
                    local_baseline_ss_ms=float(params.get('LOCAL_BASELINE_SS_MS', 50.0))),
                template_options=template_options, fallback_templates=templates,
                cs_window_ms=params.get('TEMPLATE_CS_WINDOW_MS', 30.0),
                ss_window_ms=params.get('TEMPLATE_SS_WINDOW_MS', 8.0),
                ss_max_width=params.get('SS_MAX_FWHM_MS', 4.5) or None,
                qc_params=params, qc_source=corrected * sign)
        else:
            result = run_with_qc(lambda **qc: process_cell_template_matching(raw_proc, fs, **common, **template_options, **qc,
                template_cs_bank=templates.get('cs_templates', []),
                template_ss_bank=templates.get('ss_templates', []),
                template_cs_fs_bank=templates.get('fs_cs', []),
                template_ss_fs_bank=templates.get('fs_ss', [])), corrected * sign, fs, params)
    else:
        result = run_with_qc(lambda **qc: process_cell_simple(raw_proc, fs,
            cs_thresh_sigma=params.get('CS_THRESHOLD_SIGMA', 6.0),
            ss_thresh_sigma=params.get('SS_THRESHOLD_SIGMA', 3.0),
            local_baseline=bool(params.get('LOCAL_BASELINE', False)),
            local_baseline_cs_ms=float(params.get('LOCAL_BASELINE_CS_MS', 200.0)),
            local_baseline_ss_ms=float(params.get('LOCAL_BASELINE_SS_MS', 50.0)), **common, **qc), corrected * sign, fs, params)
    result['denoise_enabled'] = bool(params.get('DENOISE_ENABLED', False))
    result['negative_going'] = bool(params.get('NEGATIVE_GOING', True))
    result['denoise_apply_to_cs'] = bool(params.get('DENOISE_APPLY_TO_CS', False))
    result['denoise_meta'] = denoise_meta
    return result

