# Source installation and initial Git publication — 1.2.20

The repository root is a uv project with an editable dependency on the separate
GUI package. `uv sync --locked` installs normal dependencies;
`uv run --locked mesc-hacker --viewer-only` launches it. Development dependencies
are opt-in (`--group dev`). The app retains its independent project and lockfile
for historical build scripts.

`websocket-client` is now a normal declared dependency. The transport imports
the installed module first; the former local wheel is an optional compatibility
fallback. Endpoints, commands, timeouts, data-state guards and acquisition/
recovery behavior are unchanged. Source packaging can use the installed module
without a checked-in wheel or private calibration. Missing calibration does not
grant control or create a guessed calibration.

PowerShell launchers support the existing app-local environment and the new
root environment. Qt5/FemtoAPI helper dependencies stay in a separate Python3.10
process and are downloaded/built locally using the existing helper builder.
No binary dependency packages, builds or recordings are published.

## Complete acquired Line ROI coverage

A completed Line recording exposed21 acquired measurement ROIs but only3 saved
analysis masks. The previous reader silently used just those3. Line now follows
the Chessboard coverage rule: retain valid saved masks for their acquired targets
and full measurement masks for uncovered targets, ordered by acquisition. Line-v2
membership uses its acquired target association, not exact rectangle equality,
because the validated native interval can include one preceding boundary sample.
The existing interval formula is unchanged. Analysis-only cache invalidation now
also covers Line, and reference snapshots retain their geometry metadata.

An operator-approved isolated check reproduced21/3 from the exact completed unit's
metadata, with UUID/state checks before/after and zero pixel/native/write calls.
Replaying that metadata after the fix returns21/21; the saved masks belong to
targets1,15,16 and the other18 use full acquired geometry. All raw metadata and
identity receipts stay private. Synthetic tests cover preview, private-disk CSV,
binary QC parity, boundary samples, acquisition ordering and analysis-only edits.

The initial repository excludes runtime trees, acquisition receipts, calibration,
locks/interlocks, vendor references, environments, EXEs/DLLs/wheels/build archives
and recording/image data. Application icons are the only binary assets allowed.
Original private files remain on disk. Publishing does not infer a license
choice for original code; dependency licenses remain applicable.

## Recording flags

Connect re-reads the API catalog. If fresh metadata says false, an old cached
true flag is updated locally. No authoritative per-unit finalization contract
has been established for overriding a true server flag in this MES8.6 setup.
The documented microscope acquisition-state namespace is described for Femto
Smart systems:
https://femtonics.github.io/FemtoAPI/kb/api2/femtoapi-v2-0-home/femtoapi-2-0/the-femtoapi-command-reference/

An idle microscope is not equivalent to an older MESc unit being finalized: an
interrupted recording can remain unfinished after the microscope becomes idle.
No new startup metadata writer or native status query is introduced. Unrelated
unfinished records remain skipped for automatic QC as in1.2.19. Ask Femtonics for
a supported per-unit finalization/repair operation and its acquisition/Save
coexistence contract before changing persisted flags.

The supplied example's `getCurrentSession → getSessionMetadata → latest unit`
observation is now available from the discovery metadata and in the QC status
tooltip. It reports the latest MESc unit, not physical native MES/Live state;
no extra native queries or source-flag writers were introduced. In the exact
metadata check, the latest unit was also the inspected completed source.

Installation verification is offline: source-only environment, imports, CLI/GUI
startup and synthetic tests. No microscope connection or state cleanup.
