**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

Preserved upstream documentation for the original 0.2.4 app; see the copy root README for the new FemtoAPI workflow.

# MESC Hacker 0.2.4

A desktop browser and exporter for Femtonics `.mesc` recordings. **Temporary copy** is on by default, so browsing and exporting use private snapshots rather than HDF5 handles on the original file. It can be switched off before opening a file to save disk space; direct reads then open the original as needed. Writing original comments requires a separate explicit confirmation. No MATLAB, DataJoint, microscope software, or database is required.

## Start on this Mac

Double-click **`MESC Hacker.app`** in your user **Applications** folder, or **`Launch MESC Hacker.command`** in this project. The launcher prefers the installed app, then the project bundle. The packaged app contains Python and its libraries; Conda does not need to be activated. This build targets Apple Silicon Macs running macOS 13 or later.

The portable archive is **`dist/MESC Hacker-mac-arm64.zip`**. Extract it outside OneDrive (for example, into your user Applications folder). OneDrive adds Finder metadata to framework directories that can invalidate strict macOS signature checks on a loose app bundle. The installed copy and ZIP are produced from a clean temporary build outside the synced folder.

## Run with uv (Mac or Windows)

Install uv, open a terminal in this project folder, then:

```sh
uv sync
uv run mesc-hacker
```

The included `uv.lock` and `.python-version` provide the project environment and Python selection. For complete setup, portable Windows EXE and optional Setup EXE instructions, see [docs/INSTALL.md](INSTALL.md).

The existing Conda development workflow also remains available:

```sh
conda activate asap7
python -m pip install -e '.[dev]'
python -m mesc_reader_app
```

An optional file argument opens a recording at startup:

```sh
python -m mesc_reader_app sample_data/Test_MESC.mesc
```

The app selects PySide6 explicitly and uses that installation's platform plugins, avoiding conflicts with the PyQt5/Qt installation already in `asap7`.

## Browse and inspect

The recording list sits beside one shared detail panel: an image-focused reference preview above the Summary / All metadata tabs. Preview axes are hidden, controls occupy one row, and the image fits the available space with a minimal border. Hover over the image for the reference path and overlay explanation. Pixel scales and coordinates remain in metadata and spatial exports. Drag the horizontal divider within that panel to allocate more space to the image or metadata.

1. Click **Open .mesc…** and select one or several files, or drop `.mesc` files into the window. Opening another file adds it to the tree without closing earlier ones. The checkbox **Temporary copy** controls each newly opened file, not files already loaded. Right-click a filename, session group, or recording and choose **Close** to release that source file while keeping the others open.
2. Click a recording beneath its source filename. When backgrounds are hidden, measurement units appear directly below the filename, without an `MSession_0` row. Comments have their own column beside the `MUnit` number; the Channels column is omitted. Use **Show background units** to reveal reference and auxiliary units, grouped by their recorded session.
3. Choose **Composite**, **UG**, or **UR** above the preview. Move the contrast slider **right for stronger contrast**, with more highlight saturation. Use mouse-wheel zoom, drag-to-pan, and **Fit**. Contrast affects only the preview.
4. Blue outlines show measurement geometry. Yellow points show selected saved analysis pixels; numbers identify trace ROIs. Reference pixel coordinates use the native viewport origin and scale. Display inversion flags are respected by the plot axes.
5. **Summary** begins with the recording start date/time, including stored nanoseconds and the local timezone offset. Missing timestamps are explicitly marked, rather than inferred from the file date. Expand ROI rows for sizes, pixel scales, and absolute/relative XYZ positions. **All metadata** contains decoded JSON and descriptions of every dataset, including recorded curves. All branches start expanded. Search highlights matching fields without hiding other metadata; **Previous / Next** navigate the matches and wrap around.
6. Z-stacks and multi-frame Time Series have a plane/frame slider below the preview. The first plane is used when exporting a full-frame recording as a reference image.

Double-click a supported temporal recording, or click **View ROI traces…**, to inspect its mean ROI intensities. The window opens wide and short to give time features room to breathe. UG and the first ROI are selected initially (UR is used if no UG exists). Click an ROI row to show one trace, or Ctrl/Command-click / Shift-click to select multiple ROIs. There are no ROI checkboxes. Stable color swatches match the curves; UG uses solid lines and UR dashed lines. The legend hides above eight curves to avoid covering data. A compact time-position slider sits below the ROI list. Choose start time; Window −/+ changes its duration by 30%. Directly below it, enter a Y range or use its −/+ buttons to narrow or widen the total intensity span by 30%. Y stays centered on the visible traces; before any Y adjustment, its range also fits them automatically. Line width defaults to 1.0 logical px (2 physical pixels on a 2× Retina screen). Its numeric input and −/+ controls change by 0.5 px per click. Averaging, line width, and the other visualization settings persist between viewers and launches. Display downsampling preserves the minimum and maximum in each time bin. It does not change exported data.

When the recording contains **RTMC X/Y/Z correction (total)** curves, the viewer's **View** selector offers **3D-RTMC** alone or together with ROI traces. Axis checkboxes select X, Y, and Z; the separate correction plot uses µm. These are the stored total corrections applied by the microscope, not an independently reconstructed tissue-motion measurement. Their own recorded sample interval and start are preserved (30 µs in the MES 8.6 sample, distinct from ROI timing). RLE data are decoded in bounded chunks, converted once using the curve's scale/offset, and min/max decimated for display. ROI T averaging does not filter the correction curves. Unsupported curve encodings or ambiguous units are reported in warnings instead of guessed. This option is unavailable when corrections were not stored. Unavailable view choices are omitted, not shown disabled. Resizing gives extra vertical space to the ROI list; channel and axis controls remain compact. Both plots use matching Y-axis gutters to align their time axes on screen.

Time navigation caches unfiltered ROI means in a bounded 64 MiB LRU per viewer, reuses curves, and coalesces pending requests with a 40 ms debounce. Revisited cached intervals do not reread HDF5 data. First visits and very large windows still require background computation.

**T average** defaults to Rolling mean with **Average size 0 (off)**, so data initially remain unsmoothed. Average size has a numeric input and matching −/+ buttons, changing one sample per click. One sample is still effectively unfiltered; two or more samples smooth the display. Rolling mean uses a trailing window of N original samples (shorter at the start of the recording). Downsample mean averages non-overlapping N-sample bins anchored to sample zero, with timestamps at bin centers; the final partial bin is retained. Hover over the sample-count control for the duration in milliseconds. Averaging is applied before min/max display decimation, across read-chunk boundaries. It reduces noise but can attenuate short spikes. CSV exports remain unfiltered.

## Source-file safety and comments

With **Temporary copy** checked (default), loading briefly opens the original as a binary stream, copies it in bounded blocks to a private operating-system temporary directory, closes the original, and only then opens the copy with HDF5. On Windows the binary read permits read/write/delete sharing. Size and modification identity are checked before and after copying; a changed file is rejected. Browsing, previews, traces, and exports subsequently use only the copy. Each open file needs approximately its full size in free temporary disk space. Copies remain while the file is open, then are deleted when it is closed or the app exits normally. They are not `.comments-backup.mesc` files and are not placed beside the source.

After a forced quit, a private copy may remain in the operating-system temporary directory. New copies carry an ownership marker with the owner process ID and an OS lock. On the next app launch, two asynchronous cleanup passes remove only marked copies whose process has ended, whose lock is free, and whose contents have the expected structure. **File → Clean orphaned temporary copies…** safely retries this check at any time. Live copies from another MESC Hacker process, older copies without a process ID, symlinks, and unexpected files are never deleted automatically. Older unverified temporary folders require manual inspection after all app instances have closed; the operating system may also clean its temporary directory. The app never deletes unknown folders merely because their names look similar.

With **Temporary copy** unchecked, indexing opens and closes the original directly through HDF5; subsequent preview, trace, and export operations each reopen it for their duration. The app does not deliberately keep an HDF5 handle open between operations, and no full-size copy is made. However, a long trace/export can hold the original open for some time; there is no way to guarantee both complete isolation from Femtonics file locks *and* zero extra disk usage. Use direct mode only for completed recordings closed in Femtonics, especially on Windows. Changing the checkbox does not change the mode of files already open.

Snapshot mode removes persistent original-file occupancy and HDF5 read locks, but is **not a guarantee of safe live-acquisition access**. Copying still briefly accesses the original, and an unflushed/changing acquisition can yield an inconsistent snapshot. Load completed recordings with acquisition stopped; if Femtonics denies access, close the file there and retry. HDF5 locking is not globally disabled. See the [HDF Group's concurrency warning](https://portal.hdfgroup.org/documentation/hdf5/latest/_file_lock.html) and [Windows file-sharing documentation](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew).

**Enable editing** is unchecked initially. Check it and double-click the Comment cell (or use F2). The adjacent **Save comments** button appears only while editing is enabled. Edits affect the current app session and export filenames immediately but do not write to the original automatically. Edits are tracked separately for every source file; saving applies only to the currently selected file. Saving requires explicit confirmation that acquisition has stopped and the recording is closed in Femtonics and all other programs. Keep it closed until saving finishes. The app acquires an exclusive OS lock, rejects externally changed originals, writes only Comment attributes, and reopens them to verify. Its temporary `.comments-backup.mesc` is removed after a successful verified save. On opening a snapshot and on closing either mode, old recovery backups are removed only if every dataset and non-comment attribute matches and neither file changed during verification. Direct mode does not run the potentially lengthy old-backup check on opening, only on explicit Close. Unverified recovery backups are retained, never overwritten or duplicated. If saving fails, inspect the error and backup; no automatic restore is attempted against a possibly active recording. Closing a source file prompts before discarding its unsaved edits; closing the app prompts for any remaining edits. When unchecked, new comment edits, Save comments and trial deletion are blocked. Pending edits are kept in memory until editing is enabled again or they are discarded.

## Delete selected trials

Check **Enable editing** first. Ctrl/Command-click to select trials, then right-click one of the selected rows and choose **Delete selected trials…**. The confirmation lists the exact original files and trial paths. This permanently unlinks those trials from the originals; it does not merely hide them. Stop acquisition and close the files in Femtonics and every other program first. Background/reference units are retained, dependent references are checked, surviving trial IDs and session high-water counters are preserved, and the app refreshes its private copies after successful deletion.

The app rejects originals changed since opening and takes an exclusive OS lock. It first creates one sibling `<source>.deletion-backup.mesc` recovery copy, then verifies surviving metadata and dataset layouts after deletion. Successful verification removes this recovery copy; failures retain it and report its path. An existing recovery copy is never overwritten or automatically cleaned. Extra free space approximately equal to the original file size is needed during deletion, in addition to any browsing snapshot. Cancellation is honored during preparation and between files; once a file is being changed, verification completes before cancellation. A multi-file batch is not an all-or-nothing transaction. The app never automatically restores a possibly active recording.

HDF5 deletion may not reduce file size immediately. `NeedsH5Repack` is set; reclaiming space requires a separate MES/HDF5 repack. Confirmed deletion discards unsaved comments on the deleted trials only. **Close** remains a separate, nondestructive action.

## Batch export

Use **Command-click on Mac**, **Ctrl-click on Windows**, or Shift-click for a range, including across source files. Click **Export selected…** and choose UG/UR independently for traces, reference image, and raw TIFF. On first use, traces and reference image select UG only (UR if UG is unavailable); raw-pixel TIFF is disabled. Coordinates and metadata start enabled. Reference format checkboxes allow PNG, TIFF, or both; only PNG is enabled by default. **ROI overlay** is available only with PNG and adds a second display image with the preview's blue measurement geometry, yellow analysis pixels, and numbered trace ROIs. The destination starts in the currently selected `.mesc` file's folder. If you choose another folder, that choice is remembered for the same source file; selecting a different recording starts beside that recording instead. Other accepted export choices persist across launches.

| Output | Files | Contents |
| --- | --- | --- |
| ROI traces | `<name>.csv` | `t(ms)` (time in milliseconds), then `ROI1_UG`, …, `ROI1_UR`, …; one mean value per ROI per recorded cycle |
| Line ROI timing | `<name>_time_offsets.csv` | Constant within-cycle offset per sequential line ROI; apply as `t_corrected_ms = t(ms) + Offset_ms` |
| Coordinates | `<name>_coordinates.csv` | Shared ROI centers, independent of channel/image selection |
| Reference image | `references/<name>_reference.png`, optional `<name>_reference_ROI_overlay.png`, and/or `<name>_reference.ome.tiff` | Linked FOV with selected channels; PNG is an 8-bit RGB display image (UG green, UR red); full-frame TIFF retains stored bit depth, special-scan references use float32 converted values |
| Metadata (default on) | `references/<name>_metadata.json` | Key summary, recording metadata tree, ROI geometry and conversion coefficients |
| Raw pixels | `<name>_raw.ome.tiff` | All stored scan pixels, packed as acquired for special scans; complete frame/depth sequence for Time Series/Z-stacks |

Reference images and metadata are grouped in `references/`. PNG uses a per-channel 1–99.5th-percentile display stretch; it is not a quantitative intensity export. Reference images and full-frame TIFFs match the preview's axis directions, baked into top-left-origin raster pixels. FOV coordinates use that same displayed orientation (continuous pixel-edge coordinates); absolute XYZ coordinates are unchanged. Special-scan raw TIFFs retain their packed scan arrangement, not the reference-image orientation.

Selected channels share each CSV/TIFF file. Full-frame recordings without ROIs can export a reference image and raw pixels; ROI traces are skipped with an explanation. Unsupported outputs do not prevent other selected recordings from exporting. Cancellation removes incomplete work for the current recording and retains completed recordings.

Names come from trimmed recording comments, falling back to `MSession_<s>_MUnit_<u>`. Invalid Windows characters are replaced. Duplicate names receive a session/unit suffix and, if needed, a counter. Existing outputs are never silently overwritten.

### Intensities and timing

Trace CSVs and special-scan TIFFs apply the documented conversion:

```text
converted = stored_value * Channel_n_Conversion_ConversionLinearScale
            + Channel_n_Conversion_ConversionLinearOffset
```

Calculation uses floating-point arithmetic; negative values are preserved. Special-scan TIFF output is float32 with MES conversion applied. Time Series and Z-stack TIFFs instead retain the original stored dtype and detector values, without scale/offset conversion; coefficients remain in the embedded metadata. OME-TIFF includes channel names, timing/depth spacing, physical pixel size, and a JSON summary; TIFF resolution tags also record XY calibration. No LUT, display averaging, background subtraction, smoothing, or extra intensity/motion compensation is added. Acquisition corrections already incorporated into stored data must not be applied twice. Unsupported channel conversion types are reported instead of silently assumed linear.

Trace time is `T0InMs + sample_index * TStepInMs` in milliseconds, with a zero-based sample index. Line mode retains this rectangular shared-time format. Its companion time-offset CSV estimates each sequential ROI's constant acquisition-center phase from its packed pixel-center fraction of `TStepInMs`; apply the stated positive offset when per-ROI timing matters. MES metadata does not expose every AO dead/transition interval, so this phase correction is an estimate rather than a hardware-clock timestamp. The actual dataset length controls export length, including interrupted acquisitions. Line time is stored on HDF5 axis 1; frame-based scans use axis 0. OME-TIFF preserves logical `CTYX` or `CZYX` dimensions (readers may omit singleton axes).

### ROI and coordinate interpretation

Coordinate-map format v1 (MES 8.4 sample) uses one-based map indices and inclusive measurement bounds. Format v2 (MES 8.6 sample) uses zero-based map/pattern indices and zero-based inclusive bounds. The reader normalizes both to Python slices, selects the active v2 pattern via the map's `patternIdx`, and checks section-level map assignments. Unknown versions or changing maps are rejected explicitly. Unequal ROI sizes are supported.

Saved standard `polygonXY` analysis regions are mapped in the packed scan plane using the active pattern's pixel scale. Line regions with two vertices select an interval; area regions use a polygon mask. Analysis regions must map unambiguously inside one measurement ROI. Unsupported types, depth selections, or regions crossing measurement boundaries trigger a visible fallback to measurement ROIs. Summary states the exact pixel counts and whether analysis or measurement segmentation was used. No automatic cell segmentation is performed.

Line absolute geometry follows the ordered `driftEndPoints`. Chessboard geometry follows the four contour corners; ribbons interpolate their two boundaries. These coordinates are projected through the linked reference viewport's quaternion and translation. CSV centers are mean selected-pixel positions, in absolute objective micrometres. Exported FOV XY uses continuous pixel-edge coordinates from the displayed image's top-left corner, after display flips (pixel centers lie at half-integers). Summary additionally reports coordinates relative to `LabelingOriginTransl`. A negative absolute Z value is retained as recorded.

## Supported recordings

| Mode | Status |
| --- | --- |
| Line | Validated with 68 MES 8.4 and 24 MES 8.6 recordings |
| Z-stack | Validated with the sample's three stacks |
| Time Series | Array handling tested synthetically and with the sample's 68 single-frame backgrounds |
| Chessboard, map v2 | Both MES 8.6 recordings tested: 3 packed 10 × 10 tiles, geometry, converted pixels and ROI means; rotated geometry tested synthetically |
| Legacy Chessboard, Transverse/Longitudinal Ribbon | Experimental; representative recordings still needed |
| Point, Multiline, Volume, Multicube, Snake, electrophysiology, unknown modes | Listed with metadata; scientific export requires a dedicated adapter |

Time-varying coordinate maps and multiple reference viewports are not yet interpreted. Missing geometry or channels produce specific warnings; nothing is inferred from an unrelated scan pattern. Three-dimensional contours are projected onto the reference plane, which does not imply that every ROI lies at the reference image's depth.

The supplied `Tri_puff_2/3/4` exports are format references. Their comments are absent from the MES 8.4 sample. The MES 8.6 file contains those comments and matching time vectors. Those native exports exposed the line ROIJSON v2 one-based packed-pixel convention; after normalization, the UG traces agree with the reference CSVs to their four-decimal export precision. Saved Chessboard analysis masks retain their separately validated packed-plane convention and select 81 of each tile's 100 measurement pixels.

The MES 8.6 manual (printed pp. 189–191, 431–432) describes Chessboard squares and their packed-frame arrangement. Map-v2 contours are absolute LL/LR/UR/UL edges, already rotated; pixel centers are interpolated inside them without applying the rotation twice. The manual's printed p. 247 identifies `pmtDataThreshold` as FPGA motion-correction reliability gating, not fluorescence subtraction, so it is not reapplied during trace export. `ImageRole=0` identifies measurements; all nonzero roles are hidden until **Show background units** is checked. This includes older-file AIC amplitude/factor companions (`ImageRole=3/4`) in addition to reference and motion-correction units (`1/2`). Genuine measurement units are never hidden simply because their session number is 1. Multicube units remain inspectable but unsupported for scientific export.

## Build and test

On this Mac, double-click `packaging/build_mac.command`. It installs development requirements in `asap7`, runs tests, and builds `dist/MESC Hacker.app` and `dist/MESC Hacker-mac-arm64.zip`. Set `MESC_PYTHON` to override the Python executable. The build is native Apple Silicon; an Intel Mac needs a separate native build. The generated app is ad-hoc signed, not Developer ID signed/notarized for internet distribution. See `docs/VALIDATION.md` for completed checks and remaining validation limits.

On **Windows 10/11 x64**, extract `dist/MESC Hacker_v0.2.4_build.zip`, install uv if needed, and double-click the single **`Build Windows.bat`** in its root folder. It selects Python 3.11 explicitly, syncs `.venv`, runs tests and builds `dist/MESC Hacker v0.2.4/MESC Hacker v0.2.4.exe` with the smile icon. A missing hidden `.python-version` no longer breaks packaging. If Inno Setup 6 is installed, the same BAT also builds the Setup EXE; otherwise the portable app is ready to use. Copy the **entire** built `MESC Hacker v0.2.4` folder to the target PC, not just the EXE. See [instructions and exact folder contents](INSTALL.md). End users need no Python. Windows artifacts still require native Windows build/launch verification.

Both platforms use PyInstaller, the same PySide6 widgets, Qt Fusion styling, layouts, and scientific code. OS-native dialogs, fonts, title bars, scaling, and file-sharing behavior can differ. Functional parity and comparable layout are intended, but Windows parity cannot be certified until its native tests and GUI/export checks run on Windows, particularly alongside Femtonics.

```sh
conda activate asap7
QT_QPA_PLATFORM=offscreen PYQTGRAPH_QT_LIB=PySide6 python -m pytest -q
```

Optional application acceptance check with the supplied sample, including screenshots and reopened exports:

```sh
python -m mesc_reader_app sample_data/Test_MESC.mesc \
  --smoke-check --output output/development-verification
```

Qt tests and interactive verification require access to macOS graphics services. On some sandboxed execution hosts they must run outside the sandbox. Logs and preferences are stored in the operating system's per-user application-data/settings locations, not beside the executable.

## Project layout

```text
src/mesc_reader_app/   Reader, typed models, scan adapters, exporters, Qt UI
tests/                Small synthetic fixtures, sample integration and GUI tests
packaging/            Native build scripts, launcher entry point, PyInstaller spec
sample_data/          Original MES 8.4 / MES 8.6 recordings and example_exports/
docs/reference/       Original MES manual
legacy/               Original mesc_reader.py and aod.py, preserved unchanged
dist/                 Generated app and portable distribution
output/               Verification screenshots, reports and example run outputs
```

The application bundle excludes samples, the manual, original scripts, and tests. The reader/export modules can be used independently of Qt. See `MeasurementUnit`, `RoiInfo`, `LogicalDatasetLayout`, `ExportRequest`, and the adapter registry in the source for extension points.
