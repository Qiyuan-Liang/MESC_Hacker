# ROI Relocation Test — standalone prototype

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

Launch `../Launch ROI Relocation Test.ps1`. The main MESC Hacker remains 1.1.3 and is
not integrated with this prototype. Opening the workbench establishes no connection.

**Current MES state, superseding the older temporary background-entry tests:**
the user's requested20 Line ROIs are loaded in visible **Pattern2**, selected and
intentionally KEPT there. Native entry1 is reserved as "for background"; it is not
a selectable numbered scan pattern. Available scan destinations are2–16. The current
placement preserves the old ROI geometry around the current reported focus for a
no-sample test; no tissue registration has been performed against the empty stage.
Read-only reconciliation verified20 guidelines, Pattern2/Line UI values, unchanged
Objective/FastZ0, PMTOFF, AO2P and Stopped. No restore, retry, acquisition, stage/focus,
illumination, serial or native-file action followed this load.
Passive Live-window plot inspection also found the visible `lLine2b` overlay with
20 NaN-separated line segments (117 plotted samples), confirming native display
data was refreshed. Computer Use still failed to bind the MES window; no UI click
or independent screenshot verification was performed.

The native Chessboard→Line conversion also changed pixel sampling sizes in the other
15 stored entries (X sampling, or the ribbon transverse sampling) by a factor0.625.
Their other stored fields/ROI geometry and the entire protocol are unchanged.
The write's strict collateral-change guard therefore STOPPED; this was not a clean
unchanged-other-patterns acceptance. Subsequent READ-ONLY reconciliation confirmed
the requested20 ROIs are correct and retained. Do not overwrite that original failed
guard audit or call it a fully commissioned automation route. Full backup is in
`../control_v5/runtime/pattern2_keep_9cc3260fdb454fa0b63abb6279cca831/6ac89efcba734796a7a9902d5eb80001/before.json`;
reconciliation is `../control_v5/runtime/pattern2_reconcile_e85a556e852a49248499dfc7b2293e71/result.json`.
`PATTERN2_AUTOMATION_HOLD.json` blocks repeat automated writes while this native
sampling coupling is reviewed. No further operator monitoring/input is needed for
the current kept load. The GUI still supports preview/export/read-only placement;
its legacy background-write action is disabled and labelled for Pattern2 review.
Do not run `load_pattern2_keep.py` again or run the old temporary acceptance as a
substitute. Closing the preview does not restore the kept Pattern2.

The method can retrieve the old recorded scan geometry, match its linked full-frame
anchor against an existing recorded stack, and preview/export transformed ROI coordinates.
It also supports a separately labelled no-sample MES configuration mock. It does not
start scans, move focus/stage, change illumination or touch serial ports/native recordings.

## Coordinate model and limitations

For a rigid volume, `new_point = new_anchor + R @ (old_point - old_anchor)`.
Coordinates are MES scan XYZ in µm, not screen pixels or Thorlabs encoder positions.
One anchor match supplies translation only (`R = identity`). A small fixation tilt
can displace distant cells even after the anchor is aligned: 1 degree over 200 µm
is approximately 3.5 µm. Use at least three non-collinear paired 3D landmarks to fit
rotation; four or more allow held-out checks. Deformation needs local validation
and possibly a future nonrigid method. Exact cell identity is never inferred solely
from preserved distances or image-correlation score.

The active CoordinateMap selects the recorded pattern, rather than library slot 0.
Absolute guide/contour positions are transformed; layer offsets receive rotation
only. Pixel ROI rectangles, timing and illumination metadata are retained as source
metadata, not imported as a microscope protocol. Stage movement is not added again
to an image-derived transform. Every proposal pins file/unit UUIDs and coordinate frames.

## Test workflow

1. Read open MESc files; select the old special scan (for example `12,0,3 MZ_puff_1`).
2. Read ROIs and linked anchor. These are scan ROIs, not newly segmented cell masks.
3. Match against a completed **recorded** target Z stack, or preview a known translation.
   The recorded-target option tests registration; it is not a physical current-FOV acquisition.
4. Review old/new ROI outlines, relative X/Z, axial profile and coordinate table.
   Export writes a private `proposal.json` and `centers.csv`; the .mesc stays owned by MESc.
5. Optional paired-landmark JSON has `oldXYZ_um`, `currentXYZ_um` arrays (N×3),
   and `toleranceUm` (default 1). This supports offline rigid tilt fitting/export.

## Historical v2 test: temporary background-entry configuration (retired GUI action)

The workbench uses FemtoAPI for **reading**, and existing-session MATLAB Windows
Automation for native runtime pattern configuration. It never starts another MATLAB.
The project controller lease prevents concurrent project control. There is no polling
loop and no acquisition task copying. The current dispatcher is
`../control_v5/mes_roi_config_v2.m`; the faulted v1 is retired and must not be reused.

For the explicitly authorized no-sample test, select AO Special scan in MES and expand
Focusing. Stop Live/recording, keep PMTs/lasers OFF, and leave MES in AO 2P mode. The
workbench does not switch hardware mode. Click **Read MES placement / prepare load test**.
This places the old geometry near current reported focus for a configuration test;
it is clearly labelled **MES placement mock**, not a biological image match.

Only an existing LineScanPattern in native slot 1 is supported for loading, with the
same orientation as that slot. Its full collection/alignment state is backed up first.
The proposed guidelines must fit the current viewport (including a conservative
drift/pixel margin) and objective-relative ±1000 µm envelope. Loading uses existing
native guide/pixel/drift setters, reads back every line and checks all other
patterns, focus and PMT state. It does not import old shutters, tasks or protocols.
The installed Line display-average setter failed during the first native attempt.
The corrected loader preserves native display average and rejects a mismatched
requested average before any setter. It does not try a different average setter.
**Restore original MES pattern** restores and checks the entire original collection.
Do not start a scan with a mock placement. Restore before closing this test workbench.

**Library slot versus visible active pattern:** the loader writes Pattern 1 only;
it does not select it as active. If native MES still selects Pattern 2 (a one-ROI
chessboard in the tested session), that display is unchanged. The acceptance script
also restores Pattern 1 immediately, so its 20 temporary lines are not left loaded
after acceptance finishes. This is a configuration readback test, not the complete
File view → Load parameters → Scanning parameters workflow. The user's native
workflow exposes separate Patterns, Protocol, FoV, tuning and device-position
selections. MES has a protected `feldolg/LoadSettings/loadPatterns.p` handler and
`loadMultipleSettings.p`/`loadMultipleSettingsDlg.p`; these have been located but
not invoked or validated by this module. In particular, do not invoke the screenshot's
Load all selected settings with its default device-position selections checked.
Native active-pattern selection, visible ROI rendering and selective pattern import
remain separate integration gates. Do not call this a completed user-facing ROI restore.

Missing replies/partial changes are unknown outcomes: buttons stop and no action is
replayed or automatically rolled back. Preserve the runtime audit, inspect native
MES state with the operator, and do not launch another controller to overwrite it.
Source exports are still usable when native loading is unavailable. Other scan modes
(including MultiCube) have geometry previews but no commissioned native writer.

## Evidence and next integration gates

**Native acceptance completed (2026-11-16):** the corrected v2 bridge loaded all20
Line ROIs, verified their coordinates and pixel/drift settings, restored the exact
original full collection and alignment flag, and closed its configuration session.
Objective/FastZ remained0, PMT OFF, Task_SM Stopped. No scan, focus/stage command,
illumination/port operation, task creation/copy/delete or native-file write occurred.
Evidence: `runtime/mes_load_acceptance_10a0476345404b93abb1f9b58e0ac3e6/result.json`.
This validates runtime Line-pattern configuration, not acquired scan fidelity,
active-pattern selection in the native UI, or cell retrieval on a specimen.

Earlier partial-load failure and recovery: after Focusing was expanded, readiness
passed (AO 2P, stopped, PMT OFF, Objective/FastZ 0). The Line guide/pixel/drift setters
changed slot1 to the 20-line mock proposal. `setPatternDisplayAverage` then threw
`LineScanPattern has no displayAverage property`; no scan/motion was sent. Passive
readback verified the exact partial change: 20 guides, pixel0.5, drift8, keep-sample
false, alignmentfalse; all other15 patterns and focus unchanged. The old dispatcher
is fault-latched and has NOT been modified or reloaded. The operator approved a
separate reviewed restoration; its one-shot result verifies the exact original
collection/alignment and unchanged focus. Preserve these audits:
`../control_v5/runtime/roi_recovery_088664417eda45f586b0a5636c009c07/result.json`.

Recorded acceptance used `20261111_B39_MZ_Day7.mesc`: source `12,0,3`, active pattern
index 1 (zero-based), 20 Line ROIs, anchor `12,1,2`, target stack `12,0,0`.
The anchor matched near slice 16, XY +2.478/−4.478 µm and Z −36.540 µm from stack center.
Its absolute matched scan Z is −29503.200 µm; the old anchor is −29501.688 µm,
so the ROI transform's net Z translation is −1.513 µm. Stack-center offset and
old-to-new translation are different quantities. Z sampling was 8 µm; interpolation
does not demonstrate submicron physical accuracy. Both channels agreed; no quality
flags were raised. Known translation/inverse/distance checks passed for all 20 ROIs.

Evidence: `runtime/recorded_acceptance_c7268cfbbd4740a6b91f03dac0b52f9d/result.json`
and its `workbench.png`; private proposal JSON/CSV path is recorded there.
Native load/readback/restore has its separate successful result above; it was not
inferred from successful image analysis.
The first native attempt stopped before any setter because Focusing was collapsed
(`runtime/mes_load_acceptance_80e9d5db83694337bd465f07d5d24e15/result.json`).
Computer Use failed twice to bind the MES window, so manual panel expansion was requested.
No microscope motion, acquisition or ROI write has occurred in that attempt.

Offline regression after recovery/v2: 241 passed, 6 optional-data skips. Coverage includes rigid geometry,
ragged line shapes, layer-vector rotation, coordinate-frame signs, held-out landmarks,
unknown-reply no-replay behavior, loaded-session restoration guards, Qt opening,
the GUI load/restore workflow with a fake adapter, and
the existing main viewer/Match FOV/fake-stage tests. Three existing pyqtgraph all-NaN
plot warnings occurred in old cancellation/no-peak tests. The original 45 source
files were hash-verified unchanged; the main version stays 1.1.3.

Before main integration: extend native loading beyond the tested Line slot/orientation,
resolve the existing copied-acquisition-task shutdown lifecycle issue, acquire
a new tissue anchor through a commissioned route, check tilted-volume landmarks and
local cell correspondences, and validate the rendered native scan geometry on tissue.
This module provides a transform/proposal boundary for that future integration.
