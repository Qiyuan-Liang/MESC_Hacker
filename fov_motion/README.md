# Modular axis integration and bead calibration

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

## Current entry point: 1.1.38

Use [the project map](../PROJECT_MAP.md), [current evidence](../MATCH_FOV_1.1.38.md)
and [methods/cycle guide](../fov_matching/METHODS.md). Default main-app acquisition
now uses native AO 2P Live readout, independent Objective/AO Z selection and a
persistent existing-session COM helper. Native Z-stack creates recordings and has
clean normal-completion shutdown evidence; recovery checks remain. The
versioned sections below preserve historical behavior and do not supersede the
current skills or AGENTS.md.

Main alignment now uses exactly one channel (UG default) and the discrete
maximum in `z_search.py`. A single interior peak halves spacing/range;
multiple/no peaks retain them within the finite run. The request envelope is
a unique MATLAB function to avoid native callback static-workspace failures.
Within-tolerance Z holds the search center; first-stack acceptance needs XYZ
tolerance and fresh verification, with no mandatory finer stack. `z_grid.py`
keeps refinement uniform and representable, including the actuator minimum.

## Current patch: 1.1.3

Read [selected slice/native-stack workflow and limits](../MATCH_FOV_1.1.3.md).
Current main path uses native copied Slow/Objective or Fast/AO tasks, current
display averaging and exact Finished/new-unit readout, <=4um steps/100um span.
AO2P mode is required; Python never switches hardware modes. Selected API slice
references and QC history are independent of the hardware path. Small no-specimen
tests passed for both axes; real-specimen alignment and induced live-interference
recovery remain unvalidated in this patch. Preserve original bounds/counters,
owned results and no unknown-action replay. Manual testers remain separate.

## Previous patch: 1.1.2

Read [external movement recovery and refined Z-peak review](../MATCH_FOV_RECOVERY_1.1.2.md).
Confirmed reported external motion invalidates the entire iteration; reacquire
after exact capture completion and stable readback, maximum two recoveries/run.
Keep original bounds/expiry/counters and planned Z window; use actual XY center.
Defaults reserve57 captures (41 nominal +16 recovery), maximum61. Unknown owned
commands, own-move mismatches, faults and changed profiles still stop. Fine broad
single peaks need region/channel/prior-depth support and fresh verification;
other flags remain. 212 offline tests passed/6 skipped; live recovery untested.
This supersedes historical blanket no-external-restart statements below.

## Current main-app integration: 1.1.0

The main viewer now calls operator-managed services for its selected FemtoAPI
reference. operator_plan.py loads measured calibration from operator_config.json,
prepares intent only on an explicit Run, and reads/pins fresh stopped poses and
stored native profile through the separate controller. It does not inherit old
test capture IDs, expired permission or specimen origins. First accepted origins
stay fixed across runs in that window. Opening loads no driver. Manual testers
remain separate; AO XY remains unavailable. Both Objective/AO Z currently use
explicit focus-step/copied-frame capture, not native AO-stack sequencing.

Defaults: 7 planes / 4 um step, calculated +/-12 um / 24 um span. Each accepted
peak halves step/range while retaining count. No peak or insufficient travel
stops. Advanced holds convergence, XYZ limits, preprocessing and recorded replay.
Default five iterations need at most 41 frames; hard cap remains 61. Command
quantization is checked with absolute tolerance before stack motion.

Offline release: 199 tests passed, 6 optional-data skips. No agent hardware
connection, motion or capture in this revision; real-sample acceptance is the
user's GUI test. Read ../skills/connect-mes/references/match-fov-1.1.0.md.
The following 1.0.7 sections preserve earlier evidence and historical limits.

## Match FOV 1.0.7

Later current-session authorization expands maximum displacement to 200 um per
axis from the recorded trial origins. This supersedes the earlier 2 um scope
below for the user's supervised mounted-spleen experiments only. Longer +/-10 um
direction checks and separate +5 um checks passed (worst prediction error 0.282
um), in `runtime/long_direction_8eaa1e1670a44e0cb50baf03d0975f39`.
The backend accepts an explicit scope up to 200 um while preserving the manual
tester's default 100 um window and all native limits. Planned larger corrections
are split into <=5 um requests, with fresh completion on every request; uncertain
requests are never retried. This is supervised optical evidence, not independent
metrology or unattended commissioning.

Final controlled return passed through the real GUI worker in
`runtime/match_run_1126d9922d3e41f1b859debfe229c3e7`: three iterations / 37 captures,
fresh residual X 0.487 / Y 0.356 um; Objective -16975.8 um, AO 0, native Stopped,
owners released. See `../mesc_hacker_femtoapi/MATCH_FOV_VALIDATION_1.0.7.json`.
Live stacks currently use explicit focus/capture, not the native AO stack function.
The absolute stage channel coordinates and registered FOV/run coordinates are
different declared frames; native image calibration converts pixels to um.

A new deliberate Run can reuse an exact successful idle result under the same
current 200 um scope, without manual MATLAB startup commands. It creates a new
immutable run ID; original bounds/reference/profile/expiry stay fixed. Each Run
reads a fresh stopped pose and checks that its complete search fits the original
global focus envelope. Failure/unknown outcomes never trigger automatic restart.
Do not extend this specimen/session authorization to a new setup. The prepared
Control GUI sends no command on open; the Tissue Review GUI can always inspect
the completed report after the live scope expires. Final offline checks: 190
passed, six optional-data tests skipped; 45 original source files unchanged.

The initial 2 um-limited run parked matched Z and refused XY. The larger run
`runtime/match_run_71997a2ab1d4415a8249b41fe45cefcb` corrected XY, halved range/step,
then stopped at iteration 3 on a broad axial profile. No full alignment success
was claimed. Its original reference/current viewport origins differed by 83.333
um each; a fresh-reference controlled relocation test is separate evidence.
`prepare_relocation_trial.py` captures a new reference, deliberately displaces
both stage channels +5 um and Objective +4 um, verifies the displacement, and
prepares a finite return trial. It never treats a failed older match as success.
`show_tissue_workspace.py` replays completed reports and saved overlays without
connecting or replaying commands. Past bounds described below remain historical.

The old manual tester GUIs remain separate. New `match_engine.py` coordinates
bounded scans with injected services; `native_rig.py` implements selected MES Z
focus plus verified Thorlabs stage mapping; `services.py` supplies registration,
physical-grid resampling and fresh-frame verification. `live_factory.py` opens
owners lazily only for an explicitly approved finite run. No driver loads merely
from imports/window opening. Other microscope families implement the rig/axis
contracts without changing image registration. AO XY has no verified live adapter
and cannot fall back to the stage.

Mounted-spleen direction tests: fov_motion/runtime/spleen_direction_20261113_b.
Native arrays are XY-channel, not YX-channel, verified against the user's supplied
MES screenshot. Convert to CYX and display Y upward. Positive channel 1 shifts
features toward -Y; channel 2 toward +X. FOV-center corrections use the negative
inverse matrix. Stage ch2 stopped at +1 count (0.211626 um), acknowledged without
automatic return/retry. Objective/AO returned to -16966.5/0 um. Symmetric-pair
direction-scale validation max discrepancy is 0.440 um; global-reference fits
also contain tissue drift. No independent physical metrology was established.

The proposed first run is documented in ../MATCH_FOV_RUN_PLAN_1.0.7.md. It is NOT
approved merely by writing the plan. Clearance is single-use, expires within 30
minutes, pins the reference and native profile, and constrains original positions,
selected Z route, capture count and stage/command bounds. Current proposed scope:
XY +/-2 um, Z +/-20 um, maximum 61 frames and 5 iterations. Start range/step 20/4
halve at each accepted peak. Refine further within Z limits when needed. Stop on
no peak. Final focus is explicitly set to the matched target; successful matching
requires a fresh frame and a fine enough profile after any significant XY move.
Known XY-bound failure can report partial matched-Z parking; uncertain operations
never cause automatic return/retry. Existing native/physical stop is the operator's
path. Software commands currently enforce 0.1 um increments, not a claim of physical
resolution; unsupported exact finer grids stop rather than being silently rounded.

The live native dispatcher is separate from the old dark tester and from the
earlier tissue-diagnostic dispatcher. It has no receipt-restoration path. Do not
edit/reload it during an outstanding/uncertain run. Preserve pending owners for
read-only reconciliation. Stage targets reserve one encoder-count completion
margin inside the accepted envelope. No power/shutter/motor-enable/home/zero/limit
setter is added. Image loading uses owner API snapshots or exact owned frame MATs;
never external live .mesc handles. CLI run_supervised_match.py and the GUI use the
same services and cannot create their own approval.

The first prototype can use the direction-only model ONLY if the operator
explicitly accepts that bounded supervised test, the screenshot convention/device
IDs match, stage travel stays <=2 um and paired validation error meets the requested
tolerance. The calibration draft remains validatedForActuation=false; it is not
globally promoted or represented as independently certified accuracy. Unattended
operation remains unvalidated.

The recorded preview never opens a driver. The live path imports these pure
contracts lazily and owns a stage only for an explicitly approved finite run.
The manual testers and offline calibration workbench remain separate.

`AxisBackend` defines positions in um, one explicit relative move and close.
`ThorlabsXY` reuses the maintained `stage_xy/controller.py` from the supplied
thorlab-stage skill. It keeps channels `ch1`/`ch2` explicit until optical mapping.
`MesZ` uses `control_v5/controller.py` with independent `objective` and `ao` routes.
Drivers are loaded only by explicit supervised connection factory calls. One
serialized worker must own a controller, never concurrently with its tester.
Bounds, uncertainty latches, auditing and no replay remain in the original tested
backends. A new stage/objective implements the same small interface; registration
and planning have no vendor dependency. The MES bridge still has the documented
shared-interpreter and native-dialog limits; adapter tests do not certify safety.

Use `stage_xy/Launch XY Stage.ps1` for deliberate, supervised Thorlabs channel jogs
and `mesc_hacker_femtoapi/Launch Z Control.ps1` for the existing MES Z tester.
Neither is linked from the main viewer. Keep the other stage client disconnected.
Historical operating clearance is not permission to move on a future specimen.

Run `Launch Bead Calibration.ps1` to prepare/fit observed bead measurements offline.
It reads CSV, writes blank templates and draft reports under
`stage_xy/runtime/calibration`, and never loads a hardware driver. Enter an optical
and device identity (serials, objective, zoom, Z route and before/after recordings).

For XY use columns `axis1_um,axis2_um,image_x_um,image_y_um`. For Z use
`axis1_um,image_z_um`. For a coupled XYZ model use
`axis1_um,axis2_um,axis3_um,image_x_um,image_y_um,image_z_um`.
Input actual reported motion, including SDK count quantization, rather than the
requested step. Image X increases column; image Y increases row; Z follows the
recorded depth direction. Convert pixels using the recording calibration first.
Every row is a before/after pair, not an accumulated coordinate. Collect both
positive and negative motions on every axis, independent axis samples and repeats.
Minimum pairs: 6 for XY, 4 for Z, 8 for XYZ. Use additional held-out observations
to check predictions, backlash, settling, drift and repeatability. No movements
or automatic returns are generated by this workbench.

The fitted matrix maps actuator travel to observed image-feature displacement;
its inverse is a numerical preview, not an authorized move. Check signs using
fresh images before applying a registration correction. Fit residuals from the
same training samples are not independent accuracy estimates. Calibration drafts
always have `validatedForActuation=false` and `hardwareCommandAllowed=false`.
No draft silently opens the automatic-alignment gate. Specimen testing still
requires current clearance, an accepted collision/travel envelope, approved
illumination and native/physical stop access; software Stop has no emergency
latency guarantee.
