# MESC Hacker 1.2.23

Desktop tools for Femtonics `.mesc` recordings: reference images, ROI traces,
Spike QC, 3D Cell Map annotation, and separately guarded Match FOV / MES pattern
transfer. This repository contains source, tests, docs and application icons.
No EXEs, installers, wheels, DLLs, Python environments, recordings, machine
calibration, runtime receipts or ownership/interlock files are uploaded.

## What can I do with it?

| Function | Start here | Main result |
| --- | --- | --- |
| [Connect FemtoAPI](#connect-femtoapi) | Connect to the MESc file server | Browse open files, inspect references and read completed recordings without first exporting them from MESc |
| [Match FOV](#match-fov) | Select a recording or a Cell Map plane | Align the current microscope field to a saved reference using calibrated XYZ translation |
| [Spike QC](#spike-qc) | Select a completed Line or Chessboard recording | Inspect fluorescence traces, CS/SS detections, waveforms and per-ROI statistics |
| [Cell Map](#cell-map) | Select a completed Z stack or open a saved project/TIFF | Annotate cells throughout a volume, save images and ROIs together, and transfer matched cells to MES |

Reading a recording and changing a microscope pattern are separate actions.
The viewer-only launch supports browsing and analysis; native Match FOV and
MES pattern loading require the normal launch and a commissioned microscope setup.

## Install with uv

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run:

```powershell
git clone https://github.com/Qiyuan-Liang/MESC_Hacker.git
cd MESC_Hacker
uv sync --locked
uv run --locked mesc-hacker --viewer-only
```

uv installs dependencies into a local `.venv` and can obtain managed Python.
The viewer, disk exports, saved Cell Maps and offline Spike QC need no microscope
connection. Open saved, closed `.mesc` files with **Open .mesc**. Keep the source
checkout together: the UI and native adapters are separate modules.

For the explicitly operated controls on a commissioned Windows setup:

```powershell
uv run --locked mesc-hacker
```

The root PowerShell launchers also work after installation. Opening the app
does not start acquisition. `uv sync` does not install or configure a microscope.

## Optional fast FemtoAPI reader

For binary reads and automatic QC, build the isolated Windows x64 reader once:

```powershell
uv run --locked python mesc_hacker_femtoapi/packaging/build_spike_qc_binary.py
```

This downloads femtoapi, PySide2 and build dependencies into private project
folders and builds a Python3.10/Qt5 child locally. It does not edit MES or connect
to the microscope; the Qt6 viewer never imports Qt5 into its process. Supported
manual completed-data reads can use JSON without the helper; automatic QC
requires binary. Actual acquisition/Save coexistence remains unvalidated.

## Connect FemtoAPI

**Purpose:** browse recordings in files already open in MESc, including data
which MESc has not yet saved to disk. MES, the MATLAB microscope acquisition
application, and MESc, the processing/file server, have different roles.
An available file-server connection does not establish that the microscope is
idle or that a recording has completed.

### Browse and read recordings

1. Start MESc normally and open the desired recording file. Establish the
   connection while the acquisition application is idle and responsive.
2. Click **Connect FemtoAPI** in MESC Hacker. The browser lists files, sessions
   and recording units, with comments, scan type, rate and duration.
3. Select a recording. Special scans initially show their linked spatial
   reference and ROI geometry; the packed temporal scan data are separate.
   Use **Composite**, **UG** or **UR**, **ROIs**, **Fit** and **Contrast** to
   inspect the image. Z stacks also have a plane slider.
4. Inspect **Summary** or **All metadata**. Click **Load ROI traces…** when
   temporal pixels are needed, or open **Spike QC** to analyze the selected
   completed recording. **Export selected…** exports selected recording data.

Discovery runs automatically on a one-second schedule after connection. There
is no manual Refresh button or Auto checkbox. A busy reader or slow server can
delay an update; the schedule is not a guarantee that every new recording will
appear within one second. New active/unfinalized units may appear as metadata
before their pixels are available for analysis.

**Disconnect** removes the API-backed entries and releases MESC Hacker's
connection. Locally opened disk files remain. It does not close MES/MESc, save
their files or stop their acquisition.

### Data transfer and connection limits

Small metadata use JSON. Supported pixel reads prefer the isolated binary helper,
which avoids serializing millions of values as JSON. Completed manual reads can
use the bounded JSON compatibility path; automatic QC requires binary. The reader
checks file/unit identity, recording state, dimensions, data type, byte count,
channel layout and calibration before accepting data. A private snapshot/cache
may be used for subsequent viewing; the app does not open the active writer's
HDF5 file directly.

Current automatic QC reads **completed targets only**. Old unfinished flags on
other recordings do not block a different verified completed target, and MESC
Hacker does not rewrite MESc's `isBeingRecorded` flags. An explicit server-busy
reply yields work; an API fault pauses background work until explicit
reconnection rather than repeatedly sending failed requests.

Connection-only disposable recording/Save tests passed, but a targeted metadata
poll also produced a native FemtoAPI event-handler warning. Safe coexistence
with all acquisition/Save paths is **not established**. The current restrictions
and test evidence are described in [reading options](MESC_READING_OPTIONS.md).

## Match FOV

**Purpose:** return to the tissue region represented by a saved image, then
reuse recorded ROI locations in that matched coordinate frame. The current model
estimates XYZ **translation**; it does not estimate arbitrary mounting rotation
or tissue deformation.

### Run an alignment

1. Select a reference in the main browser: a supported image recording, a chosen
   Z-stack plane, or the linked background image of a special scan. The Line or
   Chessboard trace matrix itself is not used as a spatial reference.
2. Click **Match FOV**. Choose **XY actuator** and **Z focus**, then set starting
   Z step, plane count and target tolerance. Alignment uses one channel:
   **UG** by default, or **UR** if it shows more useful structure.
3. Check the calculated Z range and movement limits. Seven planes at 4 µm spacing
   cover **−12 to +12 µm** around the current search center. The table's Z search
   ranges are relative to each iteration's center. **Live sampling** permits
   steps up to **10 µm** (seven planes cover ±30 µm); intermediate focus commands
   retain the existing movement cap. **Native Z stack** remains limited to 4 µm
   steps. The total planned span must remain at most 100 µm and inside travel limits.
4. Press **RUN** to start the explicitly selected capture and movement sequence.
   The button becomes **Cancel** while running. Cancellation stops further work
   after the current native operation is reconciled; it cannot instantly undo
   an already issued movement or exposure.
5. Review the image, XYZ residuals, Z score profile, iteration table and log.
   **Export** saves the match report. **Tips**, beside **Advanced settings**,
   explains the controls in the application.

The window opens with a reachability check; opening it does not start a scan.
Live sampling supports recognized AO scan pages and accepts collapsed
**Focusing** controls when their selected native-page readback is valid. The
optional native-stack route requires **AO Z-stack scan**. The chosen acquisition
axis does not intentionally change the operator's Objective/FastZ focusing selector.

### Acquisition and iteration cycle

**Live sampling** is the default. It starts the existing MES raster in Live,
moves the selected Z actuator, waits for settled focus and display averaging,
then reads the native raster's `getLastImage` arrays. These frames do not create
extra MESc recording units. This route uses the existing MES/MATLAB bridge;
it is separate from FemtoAPI reads of completed recordings.

The timing allowance per moved plane is:

```text
frame scan time × (display average + 1) + 300 ms movement allowance
```

For 123 ms frames and display average 4, this is about **915 ms**, plus native
callback, validation and image-transfer overhead. Values come from MES's current
scan parameters. The app preserves the acquisition/illumination settings rather
than reducing averaging to make a run faster.

**Native Z stack** is an alternative in Advanced settings. It uses MES's native
Z sequencer, reads the exact completed result through the shared reader and
restores the operator's stack settings after verified completion. It creates
native stack recordings. Clean normal shutdown evidence exists, but does not
certify every cancellation, timeout or fault path.

The 1.2.22 native path uses one event-based completion wait instead of repeated
MATLAB status requests during the stack. Preflight requires an observable native
state property; unsupported setups are directed to Live sampling before starting.
This replacement path still needs supervised microscope validation. A previous
timeout has not been proven to be caused by status polling. Cancellation lets
the current finite native acquisition finish. See the
[native-stack failure review](NATIVE_STACK_1.2.22.md).

![A saved 2D reference plane, a current 3D Z search and the same ROIs in the matched field](docs/diagrams/match-fov-geometry.svg)

The saved reference is a **2D XY plane**. The current search samples a small
**3D volume**, fitting XY and comparing its planes to find the best acquired Z.
The accepted match then locates the reference anchor in current MES coordinates.
The diagram is schematic: matching does not reconstruct a new 3D tissue model.

Z residual is **best sampled Z minus the iteration's center Z**. The acquired
maximum wins for a single peak, multiple peaks or a slope, even when the score
difference is only one floating-point increment; only exact ties favor the
center. A single interior peak permits a smaller next Z step/range, on the
actuator's representable grid. Multiple/no interior peaks retain the step/range.
The original movement bounds, capture budget and maximum iterations still apply.

Tolerance applies separately to **X, Y and Z**. A Z winner already within
tolerance keeps the center, avoiding a needless small correction or compulsory
finer stack. Focus still returns from the last acquired plane to that center.
A larger Z correction requires another measured stack before success; reaching
a commanded focus position alone is not proof of image alignment.

### Similarity methods and normalization

Advanced settings contain two independent choices: an XY registration method
and a Z similarity method. Defaults are **Overlap ZNCC + Feature ZNCC**.

| Method | How it works | When to compare it |
| --- | --- | --- |
| **Overlap ZNCC** — XY | Searches bounded translations using zero-mean normalized correlation of the actual overlap, then refines the best shift below one pixel | General starting point, including unequal FOV sizes with sufficient shared tissue |
| **Phase-assisted ZNCC** — XY | Fourier phase correlation proposes a shift; overlap ZNCC checks/refines it and retains the overlap winner if the proposal is unsuitable | An alternative lateral proposal for textured images; it still computes the overlap map, so it is not inherently faster |
| **Feature ZNCC** — Z | Scores processed pixel texture at every depth using one common refined XY transform | General depth matching; “feature” means processed pixels, not learned features or keypoint descriptors |
| **Gradient ZNCC** — Z | Scores spatial Sobel edge magnitude with ZNCC | When cell/vessel boundaries are more stable than brightness; noisy edges can make the profile less reliable |

Default preprocessing clips the 0.2nd/99.8th percentiles, smooths at 0.8 pixels,
subtracts a 16-pixel Gaussian background and removes the mean. Optional local
contrast normalization is available. ZNCC normalizes the compared overlap's mean
and variance, reducing sensitivity to overall brightness offset and positive gain.
A high score describes similar processed structure; it is not a probability of
correct targeting.

XY ambiguity compares **distinct local maxima**, rather than comparing a broad
peak with its own descending shoulder. Real competing XY matches, insufficient
image information and hardware-state faults still stop matching. An XY stop is
reported as **XY alignment unconfirmed**, while retaining the sampled best Z and
its score for inspection. See [the 1.2.21 matching fix](MATCH_FOV_1.2.21.md).

**Normalized difference** is the default display: red means stronger current
image, blue means stronger reference, and white means a small difference **or
missing overlap**. Opposite red/blue edges often reveal a remaining shift.
Display scaling uses separate percentiles and does not change matching scores.
Check the tissue structure and residuals alongside the color image.

Reference and current FOV sizes/crops can differ: matching uses calibrated
physical coordinates and their shared image area. Absolute coordinates alone
cannot establish correspondence when there is no recognizable overlap. See the
[registration and adapter guide](skills/match-fov/references/registration-and-adapters.md)
for the implementation and future microscope-adapter boundary.

### Load recorded ROIs after matching

Right-click a supported special recording in the matched coordinate frame and
choose **load ROIs (translated)**. Review the proposal, then explicitly select
**Load ROIs into Pattern 2**. Recorded absolute XYZ coordinates receive the
verified translation; stored Chessboard orientation and Line guide geometry are
preserved. Loading is configuration-only: it does not start scanning or move XYZ.

### How normal Match FOV translates coordinates

The match establishes two corresponding anchors, expressed in calibrated µm:

- **R:** the saved reference plane's center, calculated from its recorded
  viewport origin, dimensions and orientation.
- **C:** the same reference location in the final current MES field. This uses
  the current viewport's physical anchor and the accepted remaining XY image
  offset, converted into its XYZ axes. Its Z comes from the verified current
  placement.

Their difference maps the old recording frame into the current scan frame:

```text
Δ = C − R
current ROI XYZ = recorded ROI XYZ + Δ
```

For example, if `Δ = (+12, −7, +18) µm`, an ROI recorded at
`(40, −25, −17230) µm` is loaded at `(52, −32, −17212) µm`. Every Chessboard
center and every XYZ point of a Line guide receives the **same** translation.
Distances between targets, tile sizes and stored pattern orientation remain
unchanged. Displaying the FOV with different view axes does not itself rotate
the saved pattern.

**The ROI translation is not the last iteration's residual.** That residual
describes the small mismatch remaining around the current search center; the
ROI transform describes the full old-to-current coordinate correspondence.
Likewise, Thorlabs channel positions are actuator coordinates, not MES scan XYZ.
The stage calibration is used to move the field during matching; raw stage
travel is not added again to the ROI translation.

The transform applies to recordings verified to share the matched source frame.
It cannot be reused for an unrelated file/frame merely because its numbers look
similar. Original recorded coordinates remain intact; the translated proposal
is what is reviewed and loaded into MES.

An ROI may extend outside the displayed raster and still be valid. Loading uses
the calibrated native AO envelope, including the ROI footprint/drift margin and
current Objective-relative AO Z reach. It does not use the image crop as a scan
boundary. A supported native replacement path handles a different current pattern
mode; incompatible or uncertain configurations still report a specific blocker.
Re-match after moving the sample: fixed recorded coordinates do not automatically
track tissue movement.

## Spike QC

**Purpose:** inspect temporal ROI fluorescence and detect candidate complex-spike
(CS) and simple-spike (SS) events, with waveforms and per-ROI quality statistics.
These are signal-derived detections for review, not a biological ground-truth label.

### Analyze a recording

1. Select a completed **Line** or **Chessboard** recording in the browser.
   Open **Spike QC** from the main button or **Tools → Spike QC**, then click
   **Analyze selected recording**.
2. Choose one detection channel, **UG** by default. All acquired targets in that
   channel are included, even when the recording contains only a partial saved
   analysis-ROI list. The ROI selector changes the displayed trace.
3. Choose **Default**, **Microzone**, **1 PC** or **Customize**. Adjust averaging,
   rolling/downsampling, baseline and detection settings for the signal.
   **Threshold** detects events using the configured criteria; **Template
   matching** builds per-ROI templates from conservative threshold seeds and
   applies the standalone detector's Combo logic. It needs sufficient clean seeds;
   no external template bank is loaded.
4. Inspect the fluorescence trace, dashed baseline, orange SS ticks and green
   CS width bars. **Show detection channel** expands the detector tracks.
   Settings changes trigger background recomputation.

The **ROI statistics** table has one row per ROI, with CS/SS waveform, rate (Hz),
SNR, dF/F (%) and FWHM (ms). Missing metrics show `--`. **Waveform** controls
preview visibility; heatmap checkboxes color each metric relative to the other
finite ROI values in that column. These display choices do not alter detections
or exported numbers. **Distribution** opens waveform, autocorrelogram, width,
SNR/dF/F/CV2 and rate/time-course views for the selected ROI or all ROIs.

### Automatic QC and outputs

- **Real-time QC** is opt-in completed-recording automation. Enable it after
  connecting FemtoAPI to watch **new** supported recordings. It waits for the
  exact target to become complete, then validates and transfers its pixels before
  analysis. It does not stream active acquisition buffers. Existing recordings
  are analyzed with **Analyze selected recording**.
- Discovery has no added completion-grace delay. Transfer, server response and
  detection still take time. Historical unfinished entries do not veto a different
  completed target. Previous valid results remain visible during waiting/errors.
- **Save detection** writes a standalone-compatible `_analyzed.npz`, containing
  raw samples/timestamps, processed traces, detections, waveforms, metrics and
  the settings used for that published result.
- **Export ROI** adds selected ROIs to an open **Cell Map**, using a chosen map
  and group. Group choices follow that map's current groups, initially Best,
  Good and Bad. The button is unavailable without an open Cell Map. This saves
  annotations to the map; it does not load a microscope pattern.

For source-state and binary requirements, see [Connect FemtoAPI](#connect-femtoapi)
and [automatic target QC](AUTOMATIC_TARGET_QC_1.2.19.md).

## Cell Map

**Purpose:** build a persistent cell inventory across a 3D image volume, keep
group identity and coordinates, and reuse the same cells after FOV matching.

### Create, annotate and save a map

1. Select a completed Z-stack unit in the main browser and click **Cell Map**.
   Alternatively, use **Tools → Cell Map** and **Open Project** for a saved
   `.cellmap`, or **Open TIFF** for an image stack.
2. Navigate depth with the Z slider/spinner. Adjust channel visibility, color and
   contrast, and use **Fit** to reset the view. Display orientation follows the
   recorded MES frame without changing raw pixels or stored coordinates.
3. Set **Mode** above **Current**: **Point** (default) creates a cell with one
   click; **Line** uses two clicks to define two 3D guide anchors. You can change
   the displayed Z plane between clicks. Escape or **Cancel unfinished line**
   discards an incomplete guide. Select the **Current** group before drawing.
   Manage groups/cells in the editor. **On** controls a group's
   marker visibility; **Export** independently selects its cells for export.
4. Click **Save Project**. One compressed `.cellmap` contains the images, cells,
   groups and metadata. The default name is `recording_comment.cellmap`, omitting
   an empty comment and replacing invalid filename characters. Reopen it with
   **Open Project**; the original image file is not required.

Calibrated MES volumes retain absolute XYZ in µm alongside their volume
coordinates. TIFF-only projects have pixel/plane coordinates and no MES absolute
origin; they remain useful for annotation but cannot automatically use the MES
matching/export actions. **Export** offers coordinate CSV, clipboard coordinates
and current-view TIFF with or without annotations. **Save Project** preserves
the full editable image-and-ROI project.

### Draw and edit Line ROIs

A line stores both anchors in volume coordinates and, for calibrated MES stacks,
in original absolute XYZ µm. Its cell coordinate is their **3D midpoint**, including
fractional depth between image planes. Both anchors and the midpoint are saved;
CSV exports include them. TIFF Line annotations also save/reopen, but TIFF-only
maps still lack the calibrated MES frame required for matching/export.

Click an anchor to select it. Dragging changes XY and assigns it to the **currently
displayed Z plane**, as in MES. The **Anchor 1/2 → Z plane** control changes its
depth directly. A square marks an anchor on the displayed plane; triangles mark
anchors above/below it. Each endpoint is evaluated separately, so a line may
connect two different depths. Undo restores the previous geometry.

The drawn segment is the **guide**, not a simulation of the full drift scan.
MES builds the actual scan from the guide and its own Pixel size/Drift length
settings. Cell Map does not extend or resample the endpoints itself.

### Match a volume and export its cells to MES

Choose a recognizable plane with the Cell Map slider, then click **Match FOV**
in its **Project** section. The selected plane is frozen as the reference for
that run. A successful match provides one translation for the whole volume.

![Two calibrated 3D volumes with corresponding 2D planes and cells, showing export and inverse import coordinate transforms](docs/diagrams/cell-map-coordinates.svg)

The right-hand volume shows the saved cells' predicted positions in the current
frame; matching one plane does not acquire a new copy of the entire volume.

### Cell Map coordinates: volume, original absolute and current absolute

There are three coordinate representations:

| Representation | Meaning | Units |
| --- | --- | --- |
| Volume position `(u, v, k)` | Image pixel positions and depth-plane position inside the saved volume | Pixels / planes |
| Original absolute position `p` | The cell's location in the MES coordinate frame recorded with the volume | µm |
| Current absolute position `q` | Where that same cell should be targeted after the Cell Map match | µm |

The stored volume calibration **A** maps `(u, v, k)` to original absolute XYZ.
It includes pixel spacing, plane spacing/direction, image orientation and origin;
plane number is therefore not itself an absolute Z value. In homogeneous form:

```text
[pX, pY, pZ, 1]ᵀ = A · [u, v, k, 1]ᵀ
```

Matching the selected plane finds its corresponding current anchor. As in normal
Match FOV, `Δ = current anchor − original anchor`. That translation applies to
**every cell at every depth**, not just cells on the selected plane:

```text
Export to MES:                  q = p + Δ
Import a current-frame QC ROI:  p = q − Δ
Back to volume position:       [u, v, k, 1]ᵀ = A⁻¹ · [pX, pY, pZ, 1]ᵀ
```

For the illustrative `Δ = (+12, −7, +18) µm`:

| Cell | Original absolute XYZ (µm) | Current target XYZ (µm) |
| --- | --- | --- |
| A | `(40, −25, −17230)` | `(52, −32, −17212)` |
| B, 20 µm above A in Z | `(−10, 15, −17210)` | `(2, 8, −17192)` |

Both cells move by the same Δ and remain 20 µm apart in Z. The saved image,
volume calibration and original cell coordinates do not change. No reslicing,
new volume rotation or deformation is introduced by this match. It assumes the
relative anatomy remains sufficiently rigid for a single translation.

For **Spike QC → Export ROI**, choose current matched MES coordinates when the
recording was made after relocation: subtracting Δ brings its ROIs back into
the stored volume before the volume bounds check. **Original Cell Map
coordinates** is for recordings already in the old volume's frame; applying
the inverse again would shift them incorrectly. A main-window match can support
this import only when it is verified to reference the exact source volume and
calibrated grid. **Export to MES still requires this Cell Map's own match.**

### Load selected cells into MES

For microscope export:

1. Complete **this Cell Map's own Match FOV** in the current MES session.
2. Check **Export** for the desired groups and click **Export to MES**.
3. Review the selected destination **Pattern 2–16** and an existing fixed-pixel
   MES profile. **Line scan — Line ROIs** is the default when checked groups
   contain lines: both anchors receive the match translation and are loaded as
   Line guides. Pixel size and drift length come from the chosen MES Line profile.
   Point ROIs are excluded from this route, with their count shown in the dialog.
   **Chessboard — centers** explicitly exports every checked cell's center,
   using line midpoints where needed. Then click **Load to MES**. Pattern 1 is
   background. A single MES pattern uses one scan mode; mixed Point/Line maps
   require separate exports to keep both native types.
4. Inspect placement in MES before scanning. Loading checks stopped AO 2P,
   calibrated AO reach, profile compatibility and native readback. It can replace
   a different current scan mode using the selected existing profile; it does not
   guess sampling settings, move focus/stage, change illumination or start a scan.

A saved map retains an alignment audit, not live export authorization. Reopening
the map, restarting MES or moving the sample requires a new appropriate match.
See [Line drawing and export](CELL_MAP_LINES_1.2.23.md) and
[Cell Map coordinates and MES export](CELL_MAP_MES_1.2.17.md) for validation
limits, including the remaining supervised acceptance work.

## Microscope setup and operating boundaries

Live alignment and pattern loading require a separately commissioned MES/MATLAB
setup. Thorlabs XY also requires its installed MCM301 SDK and measured rig
calibration. The example `fov_motion/operator_config.example.json` documents the
local config path; do not copy another machine's calibration or movement approval.
Missing calibration leaves live control unavailable. Never clear an interlock
or unresolved operation to make a run start.

**Do not modify any existing MES program, code or installation file.**
See [development boundaries](docs/CONTRIBUTING.md).

## Develop and test

```powershell
uv sync --locked --group dev
uv run --locked --group dev pytest
```

Tests use synthetic files and fake endpoints. Real recordings are optional and
are not distributed. Set `QT_QPA_PLATFORM=offscreen` for headless testing.
**Build Windows.bat** can build an EXE locally; keep the entire generated folder
together. Generated packages stay outside Git. Dependency licenses remain with
their authors; no MES/vendor binaries are redistributed here.

See [source installation changes](SOURCE_INSTALL_1.2.20.md).

Version1.2.20 also fixes partial saved Line analysis lists hiding acquired ROIs:
all acquired targets remain available to previews, trace export and Spike QC.

