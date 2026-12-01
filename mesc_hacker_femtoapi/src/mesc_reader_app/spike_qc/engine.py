"""Input adapters and complete-recording analysis. No Qt or hardware imports."""
from dataclasses import dataclass, field
from pathlib import Path
import csv
import json
from time import monotonic
import numpy as np
from .detector import _detect_cell
from .vendor.validation import validate_time

from .vendor.boundaries import protected_preprocess
from .vendor.stats import (recording_intervals_ms, autocorrelogram_components,
    local_cv2_values, triggered_rate_components)

DEFAULTS = dict(NEGATIVE_GOING=True, DETECTION_METHOD='Threshold', COMBO_DETECTION=False,
    INITIAL_BLANK_MS=150., FINAL_BLANK_MS=50., CS_THRESHOLD_SIGMA=6., SS_THRESHOLD_SIGMA=3.,
    CS_LOW_CUT_HZ=0., CS_HIGH_CUT_HZ=150., SS_LOW_CUT_HZ=0., SS_HIGH_CUT_HZ=0.,
    CS_FILTER_ORDER=4, SS_FILTER_ORDER=4, CS_MIN_DIST_MS=25., SS_MIN_DIST_MS=3.,
    SS_MASK_PRE_MS=4., SS_MASK_POST_MS=6., CS_MIN_AMPLITUDE_SNR=0., SS_MIN_AMPLITUDE_SNR=0.,
    CS_MIN_FWHM_MS=4., CS_MAX_FWHM_MS=0., SS_MIN_FWHM_MS=0., SS_MAX_FWHM_MS=4.5,
    TEMPLATE_CS_SIGMA=30., TEMPLATE_SS_SIGMA=5., TEMPLATE_SS_LOWPASS_HZ=700.,
    TEMPLATE_MATCH_METHOD='LLR Probability Vector', TEMPLATE_CS_SIMILARITY=.90,
    TEMPLATE_SS_SIMILARITY=.80, TEMPLATE_WHITENING=False, TEMPLATE_PARALLEL=False,
    TEMPLATE_PARALLEL_GROUPS=3, TEMPLATE_PARALLEL_COMPONENTS=2,
    TEMPLATE_CS_WINDOW_MS=30., TEMPLATE_SS_WINDOW_MS=8., LOCAL_BASELINE=False,
    LOCAL_BASELINE_CS_MS=200., LOCAL_BASELINE_SS_MS=50.)

@dataclass
class Recording:
    title: str
    time_ms: np.ndarray
    values: np.ndarray
    names: list[str]
    source_id: str = ""
    roi_geometry: list[dict] = field(default_factory=list)
    def validate(self):
        self.time_ms = np.asarray(self.time_ms, float)
        self.values = np.asarray(self.values, float)
        fs = validate_time(self.time_ms)
        if self.values.shape != (len(self.time_ms), len(self.names)) or not self.names:
            raise ValueError('Trace dimensions do not match timestamps and ROI names.')
        if not np.isfinite(self.values).all():
            raise ValueError('Traces contain nonfinite samples.')
        return fs

def load_csv(path):
    path = Path(path)
    if path.stem.lower().endswith(('_coordinates', '_time_offsets')):
        raise ValueError('Select the ROI trace CSV, rather than an auxiliary table.')
    with path.open(encoding='utf-8-sig', newline='') as stream:
        header = next(csv.reader(stream))
    label = header[0].strip().lower()
    if label not in ('t(ms)', 'time_ms', 'time(ms)', 't(s)', 'time_s', 'time(s)'):
        raise ValueError('Label time column t(ms), time_ms, t(s) or time_s.')
    data = np.loadtxt(path, delimiter=',', skiprows=1, ndmin=2)
    t = data[:, 0] * (1000 if label in ('t(s)', 'time_s', 'time(s)') else 1)
    result = Recording(path.name, t, data[:, 1:], header[1:]); result.validate()
    return result

class RecordingPending(ValueError):
    """Same recording is active or its metadata is still settling. Read-only retry."""


def from_unit(unit, repository, cancel, channel=None, progress=None, *, binary_only=False):
    from ..reader import load_unit, traces
    if unit.api_handle and channel is not None and unit.method in (6,8):
        from .api_traces import read_traces
        return read_traces(unit,repository,cancel,channel,progress,binary_only=binary_only)
    if progress:progress(2,'Converting: opening validated recording data')
    source_id=str(getattr(unit,'source_file',None) or getattr(unit,'file',''))+':'+getattr(unit,'path','')
    if unit.api_handle:
        if unit.attributes.get('IsBeingRecorded') is not False:
            raise RecordingPending('Wait until this recording has completed.')
        # The repository can reuse a private cache. Pin a fresh owner-API identity
        # and inactive state even when the pixels are already cached.
        with repository.lock:
            if not repository.connected or repository.api is None:
                raise ConnectionError('Connect FemtoAPI before reading this recording.')
            file_info=json.loads(unit.attributes['FemtoAPIFileMetadataJSON'])
            current_file=repository.api.query('getFileMetadata',unit.api_handle.split(',')[0])
            if current_file.get('uuid')!=file_info.get('uuid'):
                raise ValueError('MESc file identity changed; refresh the browser.')
            before=repository.api.unit_metadata(unit.api_handle,'BaseUnitMetadata')
            if before.get('uuid')!=unit.api_unit_uuid:
                raise ValueError('Recording UUID changed; refresh the browser. This queued identity will not be substituted.')
            if before.get('isBeingRecorded') is not False:
                raise RecordingPending('MES is still active/finalizing this recording; waiting for inactive data.')
            dims=before.get('logicalDimSizes',[])
            if not dims or dims[-1]<=1:
                raise RecordingPending('MES has published only a provisional time sample; waiting for recorded data.')
            try:
                loaded=repository.materialize(unit,cancel)
            except ValueError as exc:
                if str(exc) in ('Source metadata changed while caching data',
                        'Source unit identity/dimensions/recording state changed during export'):
                    # Check identity again: only the SAME unit may be deferred.
                    fresh=repository.api.unit_metadata(unit.api_handle,'BaseUnitMetadata')
                    if fresh.get('uuid')==unit.api_unit_uuid:
                        raise RecordingPending('Recording metadata changed during the read; waiting for stable data.') from exc
                raise
            after=repository.api.unit_metadata(unit.api_handle,'BaseUnitMetadata')
            current_file=repository.api.query('getFileMetadata',unit.api_handle.split(',')[0])
            if current_file.get('uuid')!=file_info.get('uuid') or after.get('uuid')!=unit.api_unit_uuid:
                raise ValueError('Recording/file UUID changed during QC read; refresh the browser.')
            if after.get('isBeingRecorded') is not False or after.get('logicalDimSizes')!=before.get('logicalDimSizes'):
                raise RecordingPending('Recording dimensions or inactive state changed during QC read; waiting for stable data.')
            # A cache may describe an earlier dimension set, even with the same UUID.
            cached=loaded.attributes.get('LogicalDimSizes')
            if cached is not None and list(cached)!=before.get('logicalDimSizes'):
                raise RecordingPending('Cached dimensions are provisional; waiting for the next catalog refresh.')
            source_id=json.dumps(dict(fileUuid=file_info.get('uuid'),unitUuid=unit.api_unit_uuid,handle=unit.api_handle),sort_keys=True)
            unit=loaded
    else:
        unit = load_unit(unit, cancel)
    if not unit.trace_capable:
        raise ValueError(unit.error or 'No supported temporal ROI traces. API supports completed Line/Chessboard; other modes require a supported saved-file adapter.')
    time, channels = traces(unit, tuple(c.name for c in unit.channels), cancel)
    result = Recording(unit.title, time*1000, np.column_stack(list(channels.values())),
        [f'ROI{r.number}_{name}' for name in channels for r in unit.rois], source_id)
    from .roi_geometry import recorded_roi
    result.roi_geometry=[recorded_roi(r,name) for name in channels for r in unit.rois]
    result.validate()
    return result

def load_templates(paths, kind=None):
    bank, rates = [], []
    for path in paths:
        with np.load(path, allow_pickle=False) as data:
            # Standalone template archives use templates and fs.
            key = next((k for k in ([kind+'_waveforms', 'template_'+kind] if kind else []) + ['templates','cs_waveforms','ss_waveforms','template_cs','template_ss'] if k in data), None)
            if key is None: raise ValueError('Template archive has no supported waveform array.')
            waves = np.asarray(data[key], float)
            rate_key = 'fs_'+kind if kind and 'fs_'+kind in data else 'fs'
            fs = float(np.asarray(data[rate_key]).item())
            if waves.ndim == 1: waves = waves[None, :]
            if waves.ndim != 2 or waves.shape[1] < 3 or not np.isfinite(waves).all() or not np.isfinite(fs) or fs <= 0:
                raise ValueError('Invalid template archive.')
            bank.extend(waves); rates.extend([fs]*len(waves))
    return bank, rates

def standalone_dff(trace,baseline,peaks,fs,negative,valid,kind):
    # Same per-type extremum search used by the standalone NPZ export builder.
    half=max(2,int(round((100 if kind=='cs' else 50)*.25/1000*fs)))
    values=[]
    for peak in peaks:
        start,stop=max(0,int(peak)-half),min(len(trace),int(peak)+half+1)
        local=trace[start:stop].copy();local[~valid[start:stop]]=np.nan
        value=np.nan
        if np.any(np.isfinite(local)):
            p=start+(np.nanargmin(local) if negative else np.nanargmax(local));f0=baseline[p]
            if np.isfinite(f0) and abs(f0)>1e-12:value=(-1 if negative else 1)*100*(trace[p]-f0)/abs(f0)
        values.append(value)
    return np.asarray(values)


def analyze(recording, settings, cancel=None, progress=None):
    original = recording
    channel = settings.get('channel') or 'UG'
    if channel not in ('UG','UR'):raise ValueError('Select UG or UR for spike detection.')
    settings = dict(settings,channel=channel)
    if channel:
        indices=[i for i,name in enumerate(recording.names) if name.rsplit('_',1)[-1]==channel]
        if not indices:raise ValueError(f'No {channel} traces in this recording. Choose an available channel.')
        recording=Recording(recording.title,recording.time_ms,recording.values[:,indices],
            [recording.names[i] for i in indices],recording.source_id,
            [recording.roi_geometry[i] for i in indices] if recording.roi_geometry else [])
    fs = recording.validate()
    params, base, frames, mode, templates = (settings[k] for k in ('params','baseline','frames','frame_mode','templates'))
    if params['DETECTION_METHOD'] == 'Template Matching' and not params['COMBO_DETECTION'] and not any(templates.get(k) for k in ('cs_templates','ss_templates')):
        raise ValueError('Load CS or SS templates, or choose Combo to learn templates from threshold seeds.')
    results = []
    for i, name in enumerate(recording.names):
        if cancel is not None and cancel.is_set():
            from ..models import CancelledError
            raise CancelledError()
        if progress:progress(75+int(24*i/len(recording.names)),f'Preprocessing {name}: averaging and baseline')
        processed, baseline, valid = protected_preprocess(recording.values[:,i], fs, params, base, frames, mode)
        if progress:progress(75+int(24*(i+.25)/len(recording.names)),f'Detection {name}: '+params['DETECTION_METHOD']+(' / Combo' if params['COMBO_DETECTION'] else ''))
        res = _detect_cell(recording.values[:,i], fs, params, base, frames, mode, templates, {})
        res.update(processed=processed, display_baseline=baseline, valid=valid)
        if progress:progress(75+int(24*(i+.75)/len(recording.names)),f'Statistics {name}: waveform, SNR, dF/F and FWHM')
        res['metrics'] = {}
        for kind in ('cs','ss'):
            peaks = res[kind+'_peaks']
            widths = np.array([row['fwhm_ms'] for row in res.get('event_widths_'+kind,[])])
            dff = standalone_dff(processed, baseline, peaks, fs, params['NEGATIVE_GOING'], valid, kind)
            snr = np.asarray(res.get('event_amplitude_snr_'+kind,[]))
            res['metrics'][kind] = dict(width=widths, dff=dff, snr=snr,
                rate=len(peaks)/(np.count_nonzero(valid)/fs), count=len(peaks))
        # Compute potentially expensive statistics on this background worker.
        intervals = recording_intervals_ms(recording.time_ms, fs, ~valid)
        res['statistics'] = {}
        for kind in ('cs','ss'):
            times = recording.time_ms[res[kind+'_peaks']]
            res['statistics'][kind] = dict(
                acg=autocorrelogram_components(times,1000 if kind=='cs' else 100,
                    10 if kind=='cs' else 1,intervals), cv2=local_cv2_values(times,intervals))
        ss_intervals=recording_intervals_ms(recording.time_ms, fs, (~valid)|res['ss_exclusion_mask'])
        res['peth'] = triggered_rate_components(recording.time_ms[res['cs_peaks']],
            recording.time_ms[res['ss_peaks']],np.arange(-20,61,dtype=float),intervals,ss_intervals)
        results.append(res)
        if progress: progress(75+int(24*(i+1)/len(recording.names)), 'Statistics complete: '+name)
    return dict(recording=recording, input_recording=original, results=results, settings=settings, fs=fs)

class CompletionTracker:
    """Baseline old data; wait for non-provisional, quiet metadata before dispatch."""
    def __init__(self,stable_seconds=3.0,clock=monotonic):
        self.seen=set();self.armed=False;self.candidates={}
        self.stable_seconds=stable_seconds;self.clock=clock
    @staticmethod
    def key(u):return (str(u.source_file),u.api_handle,u.api_unit_uuid)
    @staticmethod
    def ready(u):
        dims=u.attributes.get('LogicalDimSizes',[])
        return (u.attributes.get('IsBeingRecorded') is False and isinstance(dims,(list,tuple))
                and len(dims)==(2 if u.method==6 and len(dims)==2 else 3)
                and all(type(n) is int and n>0 for n in dims) and dims[-1]>1)
    def defer(self,u):
        key=self.key(u);self.seen.discard(key);self.candidates.pop(key,None)
    def update(self,units,enabled):
        eligible=[u for u in units if u.api_handle and u.api_unit_uuid and u.method in (6,8) and not u.background]
        if not enabled or not self.armed:
            self.seen.update(self.key(u) for u in eligible if self.ready(u))
            self.candidates.clear();self.armed=enabled;return []
        now=self.clock();new=[];available={self.key(u) for u in eligible}
        self.candidates={k:v for k,v in self.candidates.items() if k in available}
        for u in eligible:
            key=self.key(u)
            if key in self.seen:continue
            if not self.ready(u):self.candidates.pop(key,None);continue
            fingerprint=json.dumps(dict(dimensions=u.attributes.get('LogicalDimSizes'),
                metadata=u.attributes.get('FemtoAPIBaseMetadataJSON'),interval=u.attributes.get('TStepInMs')),sort_keys=True)
            previous=self.candidates.get(key)
            if previous is None or previous[0]!=fingerprint:
                self.candidates[key]=(fingerprint,now)
                if self.stable_seconds>0:continue
                previous=self.candidates[key]
            if now-previous[1]>=self.stable_seconds:
                self.seen.add(key);self.candidates.pop(key,None);new.append(u)
        return new
