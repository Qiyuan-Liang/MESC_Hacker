# Reading .mesc data: offline and during recording

**Current 1.2.19 behavior:** Automatic QC uses exact target completion and
file/session identity/membership checks, followed by fresh before/after scientific
and binary proofs. Unrelated old active/unknown entries do not veto a completed
target. Active target pixels still reject, automatic pixels remain binary-only,
and faults latch work off. The queue skips nonready items; no source flags reset.
See [automatic target QC](AUTOMATIC_TARGET_QC_1.2.19.md). Coexistence with actual
acquisition/Save remains unvalidated.

Catalog-only API entries never open HDF5. Manual
Spike QC checks the selected target's fresh inactive/UUID/scientific proof;
unrelated cached active flags require binary-only rather than blocking manual
analysis. Selected active pixels still reject. See [catalog and QC fix](CATALOG_QC_1.2.18.md);
its global automatic guard is superseded by 1.2.19.

Connect FemtoAPI to enable automatic one-second
discovery. The main Refresh button and Auto checkbox are removed. Spike QC
**Real-time QC** opts in to analyzing NEW completed recordings. No active pixels
or subscriptions. File/session/unit follow-ups run in one bounded metadata pass,
with no inter-step or completion grace waits. Fresh scientific identity/state
validation remains before binary-only automatic QC. Reader occupancy and native
reply times can delay updates. See [current discovery rules](AUTOMATIC_REFRESH_1.2.16.md).
An API error latches background work off until manual reconnection. See
[current timing and save rules](QC_AND_CELLMAP_1.2.15.md),
[connection rules and limits](COMPLETED_AUTO_QC_1.2.14.md) and
[actual December 1 tests](FEMTOAPI_SUPERVISED_PLAN_20261201.md). No claim of safe
concurrent acquisition/Save follows from an inactive source flag. The 1.2.7
active-prefetch description below is historical and remains disabled.

Updated for MESC Hacker 1.2.7, 2026-11-27. All routes below concern data access;
none requires starting a scan, moving hardware or editing the MES installation.
MES acquisition software and the MESc processing/file server are separate:
FemtoAPI can remain available after the microscope software closes, as it did
for this session's completed-recording benchmarks.

1.2.9 also routes Match FOV's completed native Z-stack result downloader through
the shared binary reader. Native acquisition/control is unchanged. Cell Map reads
selected completed disk/API Z stacks and saves an independent image+ROI archive.

## Available routes

| Route | Offline / completed data | During acquisition | Current MESC Hacker use |
| --- | --- | --- | --- |
| Direct HDF5 reader (`h5py`; MATLAB `h5read` is another client) | Reads the local .mesc datasets and metadata directly. No MESc or API server required. Usually the shortest path for a saved, closed recording. | Concurrent access to the file being written is not a commissioned route here. Reader/writer locking and flush consistency matter; do not disable locking or assume SWMR support. | Default **Open .mesc** route. Keep using it for saved recordings. |
| FemtoAPI JSON (`readRawChannelDataJSON` or converted `readChannelDataJSON`) | Reads a file already open in MESc, including unsaved data exposed by the server. | Can request exposed data, but active QC now avoids this heavier fallback. | Completed-data fallback; small metadata queries also remain JSON. Expensive for millions of numeric values. |
| FemtoAPI binary (`readRawChannelDataToClientsBlob` or converted `readChannelDataToClientsBlob`) | Same server-owned data access, using binary channel bytes instead of JSON numeric arrays. | Same availability limitation: binary changes transfer speed, not which acquisition frames MESc exposes. | **1.2.7 preferred pixel reader across the main window, linked references, saved stack slices, API-backed exports and Spike QC**, isolated Qt5 child. Recorded calibration and layout are preserved. |
| API snapshot followed by local HDF5/NumPy reads | First copy data through API, then use a private local snapshot repeatedly. Never opens the native writer's HDF5 file. | Snapshot creation needs a coherent source; this project's full snapshot remains inactive-only. | Existing compatibility/full viewer materializer. Up-front transfer costs time; subsequent local reads are fast. |
| Exported traces / images | CSV traces, saved detection NPZ, or image exports can be processed without MESc after export. | Export is not inherently a streaming contract. It requires the exporter to have available/coherent data. | MESC Hacker exports CSV; standalone detector loads CSV and detection NPZ. QC saves standalone-compatible detection NPZ. TIFF images alone do not preserve the full ROI/sampling/calibration context needed for equivalent QC. |

The simple text endpoint is `ws://127.0.0.1:8888/websocket`. The compiled binary
client connects to `ws://127.0.0.1:8888` with its own protocol/session handshake.
Sending blob commands through the simple endpoint does not turn it into a binary
client. Raw data retain the channel's storage type; converted data are doubles.
Both clients support spatial/temporal subregions, so one channel and the needed
region can be read instead of unrelated reference images/channels.
[Femtonics binary/JSON command reference](https://femtonics.github.io/FemtoAPI/kb/api2/femtoapi-v2-0-home/femtoapi-2-0/the-femtoapi-command-reference/read-write-binary-channel-data/)

Femtonics' MATLAB/Python wrappers are clients of these same APIs, rather than
additional independent file formats. The official ROI-calculation example reads
ROI metadata, image pixels and axis conversion, then calculates ROI aggregates
on the client. It does not establish a commissioned server-side ROI-mean stream
that would let this app fetch only ready-made traces.
[Official Atlas wrapper](https://github.com/Femtonics/FemtoAPI/blob/Atlas/Python/APIFunctions.py),
[ROI calculation guide](https://femtonics.github.io/FemtoAPI/kb/api2/femtoapi-v2-0-home/femtoapi-2-0/the-femtoapi-matlab-client/femtoapi-matlab-demos/instructions-to-implement-roi-calculations/)

Native MES `getLastImage` is another way to obtain the current **Live raster
image**; Match FOV already has a separately guarded existing-session adapter for
it. It is not a .mesc file reader, a lossless recording stream, or an established
Line/Chessboard time-series accessor. A stopped-state empty-buffer failure was
observed previously. Spike QC does not use or change that route.

## Measured speed and what the numbers include

1.2.7 actual main-window loading, same existing inactive Chessboard, both UG/UR:
**13.38 s JSON -> 1.48 s binary**, with every raw value in both channels identical.
This includes the full repository materializer, verification and private snapshot
creation, rather than only transfer/ROI means. The 28-ROI Line reference preview
took 0.31 s; its full two-channel materialization took 4.53 s. These read more
data and create more cache files than the single-channel QC path. Receipt:
maintenance/main_binary_127_speed.json. No acquisition was started.

Earlier 1.2.6 selected-channel QC measurements:

Same inactive Chessboard, UUID ed955856-c294-4194-aa22-9e7eeee8214f,
12 x 12 x 27,778, UG only (4,000,032 raw values):

| Measurement | Time |
| --- | ---: |
| Raw transfer through JSON | 6.92 s |
| Raw transfer through compiled binary client | 0.18 s, then 0.13 s |
| Integrated JSON ROI trace load, including call/setup/validation/means | 6.45 s |
| Integrated packaged binary ROI trace load, including helper startup, validation and means | 0.71 s |
| Integrated packaged binary Line load, 28 ROIs / 11,364 samples / 20,000,640 raw values | 1.39 s |

A final repeat warmed the same scientific imports for both paths: JSON 5.97 s,
packaged binary 0.46 s, Line 1.41 s. Helper startup/closure and final source checks
are included in these call timings. The first JSON call above also included a
one-time scientific-module import. Both runs and their exact parity checks are
retained; these are repeat measurements rather than guaranteed cold-start limits.

Raw bytes matched exactly between JSON and binary; integrated Chessboard ROI
traces and timestamps also matched exactly. The Line result passed the existing
geometry/calibration/row-column/source checks. These are measurements on this
machine and these records, not guaranteed timings for every recording.
Receipts: maintenance/spike_qc_binary_126.json and
maintenance/spike_qc_integrated_126.json.
Final repeat: maintenance/spike_qc_integrated_126_final.json. The initial
SDK parser-lifecycle failure and JSON fallback run are retained separately as
initial_busy evidence.

These times exclude spike detection, the browser's approximately 3-second catalog
poll interval, and the 3-second quiet-metadata completion gate. Local cached data
can be faster still: the earlier verified trace cache took 0.013 s; reading traces
from an already-built private HDF5 snapshot took 0.061 s. Those do not include
creating the cache/snapshot and are not comparable to a cold source transfer.

## What Real-time QC now does

While Real-time QC is enabled, the catalog identifies active Line/Chessboard
recordings. When no browser/Match FOV job is using the reader, QC makes a finite
read of the selected channel's API-exposed samples. Each job reads at most one
bounded slab and releases the connection/worker. Subsequent jobs advance from
the retained sample count; they do not repeatedly fetch the first frame. The
provisional buffer is capped at 32 MiB. Status reports retained and API-exposed
sample counts, or why a provisional read is unavailable.

From 1.2.7, acquisition-time prefetch requires the binary reader. If that reader
is unavailable or MESc says it is busy, QC yields and waits for a later finite
opportunity/completion; it does not substitute a heavier live JSON read. Completed
data may still use JSON fallback when binary is unavailable. Explicit busy replies
also stop bulk jobs rather than starting a second, slower transfer.

If MESc exposes only one temporal sample while recording, QC can retain only that
sample and reports that limitation. It cannot infer unavailable frames from the
requested recording duration. The current watcher observed no active recording
during its 150-second interval; therefore actual acquisition overlap on this
installation remains **unverified**. Older receipts showing active dimensions of
one are evidence about metadata, not proof that every acquisition-time read is
impossible.

Once the recording is inactive and its temporal metadata stabilizes, QC reads
the full final data using the fast binary route, verifies identities/layout and
compares any provisional prefix against the final pixels before detection.
Provisional samples never supply the published QC values; the final data remain
authoritative even if previously exposed pixels changed. This intentionally still
includes a final transfer; the new speed gain is measured binary transfer, not an
unverified promise of zero-copy streaming. Offline tests cover growing samples,
non-repeated offsets, reused handles, changed provisional pixels and final parity.

For saved recordings, use the default direct HDF5 opener. For a recording already
open in MESc, including immediately after acquisition, use the binary API reader.
For true continuous detection before acquisition finishes, a future live test
must establish progressive frame exposure and timing, and the detector needs a
separate treatment of filter/baseline boundaries; current QC publishes results
after completion.

## How JSON and native MES Live access actually work

JSON file reading follows this route:

`MESc-owned recording -> requested channel subregion -> JSON text -> WebSocket -> Python numbers -> raw array -> calibration/ROI processing`

For example, a client asks for channel `file,session,unit,channel`, a zero-based
origin and a count per dimension. The server sends a flat numeric list such as
`[1023,1024,1026,...]`. The client checks its exact length and values, reshapes
using the validated axis order and applies the channel's stored conversion.
Line uses the actual rank-2 X/time layout; Chessboard commonly uses X/Y/time.
The main viewer then writes a private snapshot for its existing image/trace
reader. It never opens the native live HDF5 source for those API pixels.

Text generation on the server, a larger payload, JSON parsing and temporary
Python numeric objects make this costly for millions of values. Small objects
such as UUIDs, scan settings and ROI metadata are inexpensive, so metadata stays
JSON. Binary transfers the same raw values in their stored type (normally two
bytes per uint16 value) and supplies shape/type metadata. It avoids numeric text
encoding/decoding; it does not change measurement sampling, calibration, channel
selection, frame availability or detection logic.

Native Live readout follows a different route:

`existing MES MATLAB process -> pinned native Live task -> getLastImage -> pixels/channel names/viewport -> private uncompressed MAT transfer -> Python`

The project uses its existing-session COM/Feval bridge, not the MESc JSON/blob
file server, for this path. The existing adapter checks ownership, native raster
identity, viewport and focus/position coherence before and after the image read.
It waits for native frame/averaging timing after a settled focus change. Native
settings determine averaging; this is not automatically the original raw
per-sample Line/Chessboard fluorescence trace.

getLastImage returns the latest native Live image, not a replayable archive of
every acquired frame. Polling can repeat a frame or miss intervening ones without
a separate frame-identity/streaming contract. Stopped access has produced an
empty-buffer error on this installation. It therefore suits Match FOV's image
sampling and cannot replace historical .mesc reading or a lossless spike-recording
stream. The surrounding Match FOV workflow can start/stop its owned Live task and
change focus under its separate authorization; ordinary file loading never
enters that control workflow. No native dispatcher or timing was changed here.

## Avoiding acquisition conflicts

There are two different concerns: interfering with file/control state, and taking
enough computing/I/O time to disturb acquisition. This implementation addresses
the first with explicit boundaries and reduces the second, but software review
alone cannot certify zero acquisition impact.

- Data readers send only allowlisted getters/raw-pixel reads. No start/stop,
  illumination/focus setter, native callback replacement, file save or source
  metadata write is available through the binary helper.
- MESc keeps ownership of the source recording/file and serves copies through
  its API. Local HDF5 writes are to private snapshots. Do not bypass file locks
  or enable direct reading of the file currently being written as a workaround.
- Main full snapshots and saved references require an explicitly inactive target;
  the file/unit UUID and state/layout checks reject reused handles or changing
  sources. This does not claim that no other acquisition can be running.
- Provisional active QC is opt-in, selected-channel only, bounded to one slab per
  finite job and 32 MiB retained data, with at least 1.4 seconds between scheduled job starts. Jobs yield
  to the viewer/Match FOV work; explicit busy replies yield rather than escalate
  traffic. No bulk active snapshot is used as final QC.
- Published data require the full final verification. Provisional pixels can
  change; native completion/abort reason is not inferred from an inactive flag.

The repository lock serializes this application's reader jobs; it is not a lock
on Femtonics acquisition or on other API clients. The API and acquisition can
still share CPU, memory and storage bandwidth. We have verified completed-data
parity/speed and offline race/busy behavior, not simultaneous acquisition timing.

Validate coexistence with normal operator-run recordings: compare acquisition
with QC disabled and enabled using the same settings, inspect Femtonics' own
overrun/error reports, expected versus actual sample/frame counts and recorded
sample timing, and check responsiveness. Also compare the final QC input with
the closed, saved recording offline. Smooth plots or a fast API call alone do
not establish absence of dropped samples. Until this is verified for the relevant
mode/rate/ROI count, post-recording QC is the validated path.
