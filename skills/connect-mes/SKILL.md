---
name: connect-mes
description: Reuse the evidence and procedures for connecting Python to the existing Femtonics Atlas MES MATLAB session, controlling objective Z or AO FastZ, planning frame and Z-stack acquisition, retrieving images, and saving MESc data for FOV alignment. Use for MES control, diagnostics, acquisition, storage, or recovery in this project. Separates tested native callbacks from documented interfaces and unresolved contracts.
---

# Connect MES

**Mandatory: Do not modify ANY existing MES program, code, or installation file.** Keep new code, reports and bridge components inside this project. Do not replace callbacks, shadow vendor functions, change persistent paths/settings/startup, install into MES, or open a second hardware owner. This rule applies to generated code and plans too.

This is a project-local skill package. Its presence does not install or start a bridge. Read the project root AGENTS.md and [current evidence](references/evidence.md) first. The evidence was collected on 2026-11-12; re-establish runtime conditions after a MES restart.

## Current operating boundary

- **1.2.17:** see [Cell Map and Live label proof](../../CELL_MAP_MES_1.2.17.md).
  New project-only1217 dispatchers leave1134/1137 untouched. Live accepts up to
  0.501µm image/raster-label versus precise-model offset only with explicit
  stable-focus/full-averaging proof, retaining raw evidence and anchoring match
  Z to precise native focus. Exact raster identity and movement limits remain.
  Selected-slot Cell Map export reuses the audited native Chessboard transaction
  for current Pattern2–16, same PID/stopped AO2P, known sampling and native reach.
  No acquisition/motion from export; uncertain writes retain the shared marker.
  Offline tested only; do not infer new microscope commissioning or universal
  FemtoAPI coexistence. Saved Cell Map alignment summaries are not authorization.

- **1.1.38:** see [clean normal native-stack shutdown](../../MATCH_FOV_1.1.38.md).
  Latest run completed two Objective stacks with settings restored and Stopped/
  released cleanup; operator quit log has no teardown errors and reaches Bye-bye.
  Native selector no longer says experimental. No native behavior/readiness/
  recovery change is implied, and fault/cancel paths remain separately bounded.

- **1.1.37:** read [ROI reach and configuration focus proof](../../MATCH_FOV_1.1.37.md).
  ROI configuration uses separate load_matched_rois_1137.m and native calibrated
  AO limits, not raster boundaries. MES Space.getXYLimitsForViewport supplies
  allowed centers for detached footprints; reconstruct absolute edges and check
  native size invariance. Focus uses established calibrated cache plus Space Z,
  independent of visible GUI page. No changes to Live movement proof/timing.
  Exact rejected request passed validate-only with unchanged native state; no
  live write or acquisition was sent. Do not infer scan accuracy from this check.

- **1.1.36:** see [tolerance, planning and timing](../../MATCH_FOV_1.1.36.md).
  Within-tolerance Z holds the search center and can accept after the first stack
  plus fresh XY verification. Continued refinement follows representable command
  units. Native1134 timing/dispatcher stays unchanged. Fresh slide +/-1um tests
  on both axes passed, ending -17233.9/0 Stopped/released. COM12 full versus fresh
  pose readout was benchmarked without XY movement. Exact native restoration and
  clean supplied quit log were audited; do not delete the native MES-owned task.

- **1.1.35:** read [the discrete-search/transport review](../../MATCH_FOV_1.1.35.md).
  Each generated request is a uniquely named MATLAB function. A plain variable-
  assigning script can fail when COM is serviced inside the native waitbar/timer's
  static nested workspace. Synthetic old-fail/new-pass and a real read-only
  preflight verified the correction; do not replace it with base-workspace writes.
  Current matching selects one channel (UG default), acquired max-score Z and
  same step for multiple/no peaks. Native 1.1.34 sampling/ownership stays unchanged.
  No new movement/acquisition or shutdown acceptance was performed for this patch.

- **1.1.34:** read [the axial/Live/UI review](../../MATCH_FOV_1.1.34.md).
  Separate `mes_live_readout_1134.m` uses selected AO-page focus controls even
  with Focusing collapsed, retaining precise-model, disabled-control and native
  ownership checks. Finite combined waits allow up to 5 s averaging; required
  exposure/300 ms settling are unchanged. Private transfer is uncompressed MATv6.
  Success needs the last measured stack Z residual within tolerance, not just
  placement readback. Both fresh slide +/-1 um Objective/AO sweeps passed after
  the operator collapsed Focusing, ending -17253.8/0, Stopped/released. Z-only
  tester times 1.54–1.96 s exclude real Thorlabs queries. No native stack or ROI
  write was tested in this patch; clean native shutdown remains separate.

- **1.1.33:** read [the precise-Z review](../../MATCH_FOV_1.1.33.md).
  GUI focus uses a 0.1 um command grid; do not treat it as the full-precision
  native model. Use verified stored cache/calibration with selected-display
  cross-check. Frame Z must match the current raster viewport and precise MES
  model within the unchanged 0.151 um gate. Native focus callbacks can
  resynchronize the raster, so do not enforce a fixed baseline display/image
  offset when explicit per-frame native proof is available. Both slide Z
  tests passed. `getLastImage` is only commissioned in Running/Live; a stopped
  call produced KPX empty-buffer errors. Use stored BackgroundPool when stopped.

- **1.1.32:** read [the timing/lifecycle review](../../MATCH_FOV_1.1.32.md).
  The separate `mes_live_readout_1132.m` uses actual stored native raster
  timing and averaging, a 300 ms movement allowance, and full post-readback
  averaging. One finite combined move/read call can handle waits up to 2 s;
  no MATLAB polling loop or timer. A project pipe worker uses existing-session
  COM Feval and releases its COM reference after each command. Live accepts
  recognized native-owned AO pages without an AO Z-stack tab dependency.
  Release uses task-only state and at most one pinned Stop; Stopped can release
  project bookkeeping with unverified outcomes preserved in the audit. Do not
  clear an outstanding native COM call/dialog or replay a failed action.
  Native bounds and original approved run/window caps remain; the stale
  legacy +/-5 mm origin guard is removed. Slide tests of both Z options passed
  at 1.14–1.32 s/plane; pure timing formulas exclude callback/transfer costs.
  Native Z-stack is an explicit experimental option with unresolved shutdown
  behavior. Its connection/profile, not an acquisition, were checked here.

- **1.1.31:** RUN starts the existing native raster in Live after stopped
  preflight and run authorization. Small no-specimen Objective and AO Live
  sweeps passed. MES switches its validator to the raster during Live; accept
  this only when the native source and active raster equal the pinned objects.
  Native Stop is asynchronous: send one owned Stop and poll its exact pending
  `live_stop` result. Never resend Stop because the first call still says
  Running. Tissue matching and clean quit remain unvalidated for this route.

- **Match FOV 1.1.30** uses a separate native Live sampler. Wait
  frameSeconds × (Display average + 1) after settled focus, read
  `getLastImage`, and verify native task, both focus axes and image-coordinate
  Z. The elapsed wait is the freshness assumption pending supervised motion
  validation. Do not claim a timestamp or measured independent frame counter.
  The old seven-plane sequence completed after its start timed out. Preserve
  its audit and original settings reconciliation.

- **Match FOV 1.1.29** reuses the existing native AO Z-stack sequencer for
  speed and preserves the no-copy rule. Verify the exact result and native
  runtime stack-geometry restoration. Closing with confirmed MES absence
  releases local handles without starting MATLAB. For the separate raw
  Live reader investigation see [the Live frame review](../../MES_LIVE_FRAME_REVIEW_20261119.md).

- **Match FOV 1.1.28** samples Z with finite captures from the existing
  MES-owned raster. The active Match FOV dispatcher never copies or deletes
  scan tasks and leaves vendor callbacks alone. A pending native frame finishes
  on Cancel. See [the latest shutdown review](../../MES_SHUTDOWN_REVIEW_1.1.21.md)
  for the 156 warnings and the outstanding live acceptance check. Older
  copied-sequencer tests below are historical for Match FOV.

- **Match FOV 1.1.25** verifies which AO page is visible through the native
  `tabZStack_cpFocusing` section and its page ancestor. The toolbar button's
  `Value=0` was observed while the stack page was open on 2026-11-19. Both the
  validator and the native Z-stack task matched. The corrected preflight passed
  on the same stopped session with Objective selected, no callbacks and no
  token. Keep the native stack and coherent focus readback checks. The separate
  page, collapsed Focusing, and missing task errors have distinct guidance.

- **Match FOV 1.1.24** separates the native Focusing selector from the
  selected stack axis. Stack mode lives on the copied acquisition task,
  and focus edits use the explicit axis. One clear Z edge slope may recenter
  the next numbered iteration on a measured edge at the same spacing and
  plane count within the original limits. A fully accepted peak is required
  before XY correction. See [the shutdown evidence](../../FOV_MATLAB_CRASH_20261119.md).

- **Match FOV 1.1.23:** see [the 2026-11-19 crash review](../../FOV_MATLAB_CRASH_20261119.md).
  Open native AO Z-stack scan and expand Focusing before matching. Preflight checks
  the active tab and focus readback without activating tabs or creating a control
  token. A timed-out COM call halts automatic polling and cleanup calls for that
  run. Reconcile the exact operation or verify a stopped replacement session before
  releasing a retained owner. The MATLAB process crash remains undiagnosed.

- **Match FOV 1.1.19:** an invalid-handle reply from one status call at
  stack completion can be rechecked once, only for the same observed-running
  owned acquisition. Unit 11,0,11 independently verified after the original
  failure. This does not allow replay or weaker geometry/safety gates.
  See [the exact stack and recovery](../../FOV_OBJECTIVE_RECOVERY_20261118.md).

- **Unresolved objective Match FOV from 1.1.13:** see [the exact stack and recovery](../../FOV_OBJECTIVE_RECOVERY_20261118.md).
  The 13:25 run saved complete stack 12,0,0, but the original copied task
  remained pending after the native handoff. The native MES was confirmed
  Stopped separately. Keep the owner interlock until the old MATLAB session
  is retired and the new stopped session is verified. The separate 1.1.14
  dispatcher and asynchronous viewer close were tested offline.

- **Matched ROI loader 1.1.22:** see [the native gate and validation](../../MATCHED_ROI_LOAD_1.1.11.md).
  Compatible writes use the geometry setter. To replace a different
  mode or tile geometry, build an exact detached copy containing only the
  new Pattern 2 and use native `loadPatterns`, with exact post-write
  checks. Cross-mode live acceptance is pending. Do not reuse
  `setPattern`, which previously rescaled other entries.
  Keep same-session match identity, stopped AO 2P, live focus and reachability.
  The previous Z position and acquisition expiry no longer gate loading.

- **Completed slide calibration2026-11-18:** read [calibration result](../../SLIDE_AXIS_CALIBRATION_20261118.md).
  The warning-blocked original Start is reconciled Finished; retained interlock
  now says resolved=true. User approved Z power10 continuation and later21 extra
  planes for isolated-axis tests. Final exact stagecounts13142/34319, native
  Stopped/Objective-17304.65/FastZ0; SDK/lease released. No ROI write. Signs are
  confirmed; scale remains a draft because the earlier matched-power combined
  offset differs2.053um over663s. No calibration promotion or new grant implied.
  Z-stack power is independent of Live power; verify recorded Device.AO and
  frozen start/intermediate/stop profile. Never auto-accept the intensity warning.

- **Historical pending start, now resolved:** read [restart/warning review](../../SLIDE_RESTART_REVIEW_20261118.md).
  The one baseline start is blocked/unknown at an AO intensity warning. No XY
  move;7of21 planes consumed. No Start/Stop/return replay, illumination change,
  active-helper edits or cleanup. Global unresolved-start marker blocks new
  project MES/stage owners. Obtain the warning text, then reconcile the ORIGINAL
  request/task/result/pose/profile after native resolution; do not restart the run.

- Latest slide work1.1.9: read [local slide/native-owned stack evidence](../../SLIDE_ROI_AND_API_1.1.9.md).
  User explicitly requested Python configure/acquire one centered native AO stack.
  The existing native-owned zStackTask was configured at runtime (Fast/autoZoff,
  start offset-12,7planes/4um) and one exact Finished Fast unit11,0,4 was verified.
  No task copy, callback replacement, cleanup/deletion, illumination/serial/XY or
  objective move. Native returned FastZ0; project released only its appdata ref.
  This is a narrow tested route for an explicit operator request, not a release
  of routine copied-task acquisition or permission to reuse a consumed run.
  New slide ROI sources11,0,1Line/11,0,2Chessboard are unrelated to old brain data.
  Coarse offline coordinate proposals do not authorize ROI writes or prove live
  hardware convergence. Prior spleen200um motion clearance is not current-slide
  authorization. Native task configuration here was explicit user-requested
  runtime operation; the general prohibition on incidental shared-task mutation
  still applies to project-copy workflows.

- **Unresolved shutdown lifecycle:** the newer failing log has 28 native
  signal-unregistration failures during raster-task teardown, while the
  comparison log has zero. Project copies remain a plausible contributor.
  For a comparison session use the **Viewer Only** launcher and acquire in
  native MES. See [the comparison](../../MES_SHUTDOWN_REVIEW_1.1.21.md)
  and [prior evidence](../../MES_SHUTDOWN_REVIEW_1.1.3.md).
  Idle detach does not establish safe disposal. Never delete live or shared
  vendor tasks, clear signal registries, or suppress the shutdown errors.

- Revision **1.1.3** adds selected Z-stack slices as reference, display-only iteration QC arrows, AO 2P mode gating and native copied-task stacks for both Objective and AO. Read [the native-stack/slice evidence](references/match-fov-1.1.3.md). It supersedes manual per-plane acquisition for this main operator-run path; small no-specimen tests passed, real-specimen GUI acceptance remains pending. Do not use Live/Store rolling buffers as a freshness guarantee or switch hardware mode automatically.

- Revision **1.1.2** adds bounded recovery ONLY for confirmed external reported movement and sampling-aware review of a refined broad single peak. Read [the recovery boundary](references/match-fov-1.1.2.md). It does not authorize unknown-command retries, wider limits, expiry/budget renewal, illumination changes or editing active dispatchers. Live acceptance remains the user's GUI test; this revision was tested offline only.

- Revision **1.1.0** integrates operator-run Match FOV in the main viewer. Read [the operator integration](references/match-fov-1.1.0.md). It supersedes historical per-test-reference/expired-clearance wiring only for a deliberate GUI Run; never treat opening or software testing as permission to actuate. The user will perform this revision's real-sample GUI acceptance themselves.
- Revision 1.0.7 adds a separately scoped, supervised specimen Match FOV route. Read [the current specimen evidence and limits](references/match-fov-1.0.7.md) before using it. That reference supersedes historical preview-only or dark-only statements solely for its explicit finite run; it does not commission unattended alignment or change the standalone tester's dark-test scope.
- The current **v5 short-call controller** has verified objective/AO movement in both directions, Python stack configuration on an independent task, task-scoped completion, cached frame export, a completed 100 um AO stack and exact-unit FemtoAPI readout. Read [v5 control](references/v5-control.md) before operating it; that reference supersedes earlier unimplemented claims.
- This is validated for supervised dark mock work, not independent encoder/optical calibration or illuminated specimen imaging. Cancellation can require MES's native keep/discard prompt and is not an unattended recovery contract. No native MESc disk-save operation was added.
- The v4 foreground bridge has unresolved responsiveness/readiness problems. Do not use it as the current production connection or start it automatically. Earlier procedures telling the operator to run it or Store start repeatedly are superseded by this skill.
- Keep pipelineReady=false. Offline planning and passive metadata inspection can proceed; live dispatch needs the unresolved contracts resolved.

## Select the workflow

| Need | Read / use |
| --- | --- |
| Current Python Z-control GUI, copied AO tasks, exact results | [v5 control](references/v5-control.md) |
| Read-only XY/Z image matching and special-scan reference links | [FOV registration](../../fov_matching/README.md) |
| Connection, session lifecycle, suspected freeze | [Connection and recovery](references/connection.md) |
| Objective or AO focus | [Z focus](references/z-focus.md) |
| Python stack parameters, snapshot, stack, storage | [Acquisition and storage](references/acquisition.md) |
| Working manual acquisition + Python recording browser/export | [Manual acquisition and readout](references/manual-acquisition.md) |
| Integrated copy of MESC Hacker 0.2.4 with FemtoAPI loading | [Copied Qt app](../../mesc_hacker_femtoapi/README.md) |
| What actually worked, failures, remaining gates | [Evidence](references/evidence.md) |
| Offline stack geometry | `scripts/stack_plan.py` (no MES connection) |
| Installed task signatures | `scripts/inspect_mes_task_contracts.m` (metadata only; user ran successfully; evidence reference has report path) |
| Visible stack configuration and mode metadata | `scripts/inspect_mes_stack_state.m` (user ran successfully; private controller blocked active task traversal) |
| Interpret a saved stack snapshot offline | `scripts/review_stack_snapshot.py` (no MES connection; no dispatch permission) |

## Execute an operation

1. Identify the already running MES instance, version and active panel/task. Read only the relevant reference. Do not infer capability from a method name alone.
2. Establish whether this is inspection, planning, runtime configuration, actuation, acquisition, or saving. Use existing user authorization where applicable; ask only for missing operating facts. Historical no-specimen/laser-off statements must not become unconditional assumptions for future sessions.
3. Pin an explicit axis and coordinate frame, units, limits, task ownership and completion evidence. Unknown values reject the operation; do not fall back from AO to objective or enable illumination to work around a rejection.
4. Separate configuration from starting. Produce a Python plan, apply it once through a verified MES interface, read it back, and compare every consequential field before starting.
5. Persist one request ID and intent before dispatch; send once. A timeout or lost reply is an unknown outcome, not permission to resend. Read-only reconciliation is allowed. Never auto-return an uncertain axis or silently home/zero it.
6. Report evidence at the correct level: callback returned, display changed, acquisition accepted, acquisition completed, image identified, stored unit identified, or disk save completed. Do not merge these claims.

## Existing authorization and limits

The user authorized supervised mock tests without a specimen and with laser/PMTs OFF: objective within +/-5000 um of the explicitly accepted session origin, AO FastZ within absolute +/-1000 um, AO stack span <=100 um. Intersect each with its own established native bounds; never change vendor limits. GUI bounds are validation bounds, not independently verified hardware limits. Objective origin adoption changes only a software envelope; never MES coordinate zero. No autonomous closed-loop FOV motion or illuminated acquisition is authorized by these tests.

The user subsequently authorized an explicit objective-step-and-capture fallback if needed, superseding the earlier mechanical-fallback prohibition for that supervised work. Prefer manual native stack acquisition plus the working reader while sequencer completion/identity contracts remain unresolved. Do not silently substitute mechanical motion for an AO request. Read the manual-acquisition reference for implementation gates and verified evidence.

Do not write directly to an open .mesc file. Saving a new acquisition through MES/MESc is separate from modifying vendor program/configuration files and requires an explicit destination and source identity.

Later user authorization permits guarded comment-only edits through MESc's owner API in the integrated MESC Hacker 1.0.2 copy. See its README and api_comments.py: no external file handles/locks, whole-target-file recording-state check, file/unit identity and stale-comment guards, one metadata write plus exact readback, no uncertain retries. A completed mock-frame write/read/restore preserved original text/all unit metadata/raw pixels. This is not permission for data/trial edits, active-recording comment writes or microscope control. Temporary copy remains a disk-file option only; API image caches are not full native-file copies.

## Extend the FOV pipeline

Reuse the current v5 backend and its verified copied-task/result contracts rather than rediscovering private interfaces. Automatic specimen alignment still needs physical/optical calibration, registration confidence, illumination authorization and unattended recovery; permanent native-file save is separate. Add registration offline before enabling bounded closed-loop moves. Preserve failed trials and distinguish supervised mock validation from specimen use.
