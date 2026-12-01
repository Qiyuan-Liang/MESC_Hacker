# Spike QC

1.2.16 automatically refreshes on FemtoAPI connection once per second. Main
Refresh/Auto controls are removed; **Real-time QC** remains opt-in. A bounded
metadata pass follows new file/session/unit handles without inter-step sleeps,
and finalized inactive data queues QC without an artificial settling wait.
Actual API reader occupancy, native replies and transfer still add latency.
Binary-only automatic reads and all scientific/fault boundaries remain. See
root AUTOMATIC_REFRESH_1.2.16.md; older timing descriptions below are historical.

1.2.15 uses a one-second grace after MES reports completion. Known pending status
is checked once per second and ready QC has reader priority over discovery.
No second identical inactive reply is required. Fresh scientific validation and
all connection/fault boundaries remain. Cell Map save/naming fixes are documented
in root QC_AND_CELLMAP_1.2.15.md.

1.2.14 restored **Real-time QC** as completed-recording automation. Connect while
MES is idle, then enable it; main Auto discovery is enabled with it. New completed
Line/Chessboard records require finalized temporal data and fresh inactive state.
Active-buffer reads and subscriptions remain disabled. Automatic pixels require
the isolated binary helper, with no JSON fallback. Any automatic API error pauses
Auto/QC until explicit reconnection; previous valid results remain available.
See root COMPLETED_AUTO_QC_1.2.14.md for connection rules and unvalidated overlap
limits. The following detector/editor behavior is unchanged from 1.2.8.

Choose **Default**, **Microzone**, **1 PC** or **Customize** in the upper-right
selector. Detection/preprocessing edits switch to Customize and save immediately,
even without running analysis. The latest custom settings can be recalled after
switching presets. Latest configuration is restored on launch. Default preserves
previous app defaults; the other presets match the supplied screenshots. Presets
start in Threshold and include matching cutoffs; changing method counts as a
custom edit. Channel and table/view choices do not redefine a preset. See the
root SPIKE_QC_1.2.8.md for exact values.

Open **Spike QC**, immediately left of Match FOV. Select a temporal ROI recording
in the main browser, then click **Analyze selected recording**. Detection uses
exactly one fluorescence channel: **UG** by default, **UR** as an explicit choice.
All ROIs in that channel are processed. Channel absence is reported rather than
silently selecting another channel. API channel changes fetch/cache the requested channel with fresh source checks;
preprocessing changes reuse retained traces. Exports contain only that channel.

The upper section has three rows: recording/actions; compact ROI/channel,
averaging, baseline, view-window/time navigation; and one fluorescence trace.
The trace shows frame-processed fluorescence, a dashed baseline, orange vertical
SS ticks and green horizontal CS FWHM bars. An unmeasurable CS width gets a short
dash. **Show detection channel** inside the plot expands SS/CS detector tracks.
Changing preprocessing or detection settings debounces background recomputation.
There are no separate Run QC, CSV-load, Cancel or ZIP-export buttons.

The lower section switches between **ROI statistics** and **Detection settings**.
Waveform previews have relative ms ticks (CS -50/0/+50; SS -25/0/+25).
The table has one row per ROI, with CS followed by SS: waveform, rate, SNR, dF/F,
FWHM. Hover a statistic for event count and uncertain-width count. Missing metrics
show --, rather than zero. Waveforms use the standalone statistics source before
detection filtering; mean metrics use finite values. Rates use observed time.

**Distribution** opens a resizable window with a selected ROI or all ROIs. Pages
show waveform/ACG/FWHM, SNR/dF/F/CV2, and rates/time courses. Pooling sums ACG/PETH
counts and exposure and combines per-ROI metrics; it never forms spike pairs
between cells. Plot labels and axes have dedicated space.

Detection settings use **Threshold** and **Template matching** tabs. Template
matching enables Combo: conservative threshold seeds create separate per-ROI
banks, then matching runs with the standalone logic. At least three clean seeds
are needed per type; an unavailable bank remains unavailable. External template
loading is omitted. Seed cutoffs are shared between the two tabs. Filters,
spacing, observation blanks, SS exclusions, polarity, noise, and amplitude/width
QC are arranged into labelled groups. Settings remain saveable/loadable as JSON.
Automatic QC starts off and the default channel is UG on launch.

## Save detection

**Save detection** writes an `_analyzed.npz` containing all ROIs of the published
single-channel run. It uses a verbatim copy of the standalone Spike Detector's
`_build_detection_export` method, via a headless adapter. It preserves original
timestamps and raw samples, processed fluorescence/baseline/detector matrices,
observation/exclusion masks, ragged CS/SS event times/SNR/FWHM/dF/F and waveform
arrays, width/QC/runtime reports and embedded run settings. Original object-array
dtypes and key names are retained. A temporary file is atomically published to
the user-selected destination; source recordings are not changed. The current
standalone saved-session loader accepts these files without a settings sidecar.
Saving is unavailable during analysis or when settings await recomputation.
The archived settings belong to the published run, not the controls after edits.

## FemtoAPI usage

Completed API recordings use the shared isolated binary client for the selected
channel, with bounded JSON fallback. Active prefetch requires binary; explicit
server-busy replies yield instead of triggering JSON. The Qt5/Python3.10 SDK runs in a hidden
project-owned child, separately from the Qt6 viewer. Metadata and source identities
are verified on both endpoints; raw type, dimensions, byte count, row/column layout,
calibration and final inactive state are checked before publishing traces.
No hardware command, acquisition start, MES/vendor edit or native HDF5 open occurs.

Real-time QC is opt-in. The existing idle 3-second catalog polling identifies
active/new Line and Chessboard units. Finite worker jobs now attempt provisional
reads while recording, reading at most one bounded slab per job and advancing
only when FemtoAPI exposes more samples. Status reports retained/API-exposed
counts. A 32 MiB buffer prevents unbounded acquisition memory growth. One exposed
sample permits one sample; no frames are inferred from expected duration.
Actual acquisition overlap is not live-validated yet: the read-only watcher saw
no active unit during this test window. Offline growing/replaced-prefix tests pass.

After a new recording becomes inactive, has more than one temporal sample and
three seconds of unchanged relevant catalog metadata, QC reads the full final
data and compares any provisional prefix before detection. Final pixels supply
all published QC values; a provisional mismatch never substitutes stale data.
Work yields to browser jobs and Match FOV ownership. Disconnect/disabling auto
clears provisional data; existing completed recordings are baselined on enable.
Fresh UUID/state/geometry checks, three bounded same-identity pending deferrals,
prior valid result retention and 16-entry / 64 MiB completed trace cache remain.
Inactive does not establish the native Finished/aborted reason.

Actual integrated inactive-data benchmark: Chessboard JSON 6.45 s -> packaged
binary 0.71 s, with exact ROI trace/timestamp parity; 28-ROI Line 1.39 s. Times
exclude catalog settling and detection. No universal speed limit is claimed.
Legacy full viewer snapshots and other modules retain their existing readers.
Read the root MESC_READING_OPTIONS.md and FEMTOAPI_BINARY_1.2.7.md for current
details/evidence; SPIKE_QC_1.2.6.md retains the original QC-only measurements.

## 1.2.5 compact table and heatmaps

Title, ROI/channel report and full-tooltip status share the top row. Distribution
and display checkboxes sit on the tab line. CS/SS waveform columns can be hidden
independently; row height is 68 px with waveforms, 30 px with both off. Settings
persist, without rerunning detection. A styled 1180x860 layout shows at least five
complete rows with both waveforms enabled.

Rate, SNR, dF/F and FWHM each have an independent heatmap checkbox. Color is a
per-column z-score across finite ROI values, separately for CS and SS. Blue low,
white mean, orange high; saturate at +/-2 SD. Missing values remain clear and
constant columns neutral. Colors compare relative values, not biological quality.
Selection outlines preserve colors. View controls do not change NPZ or metrics.

The 1.2.5 status-only behavior is superseded by 1.2.6 provisional reads above.
