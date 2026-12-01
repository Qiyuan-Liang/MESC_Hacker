# Supervised specimen Match FOV, revision 1.0.7

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

All implementation and reports stay in the project. Main GUI manual stage-control
testers remain separate. This evidence does not authorize another run or unattended
operation. Each live trial requires current specimen/illumination/travel clearance.

## Connection and execution

The GUI assembles `fov_motion/live_factory.py` lazily. Opening the window loads no
driver and sends no hardware command. One explicit approved run owns the existing
MATLAB AutomationServer and official Thorlabs SDK through their exclusive project
leases. No second MATLAB, foreground MATLAB runner, polling timer, raw serial client,
vendor patch or persistent path/configuration change is used.

`control_v5/mes_live_match_dispatch.m` accepts only its finite scoped grant, explicit
focus, copied-task capture and ownership/status/recovery calls. It pins the native
profile and inactive Z axis, consumes capture budget before dispatch, checks fresh
focus/state and preserves exact task-result identity. It has no grant restoration
or renewal. Never edit/reload an active dispatcher. Live uses short serialized COM
calls; MES shares that interpreter, so temporary busy controls during a native call
are possible. This is not an emergency stop or unattended recovery contract.

The Python coordinator samples new images, checks an interior Z peak, focuses the
selected axis at that matched plane, applies only bounded calibrated XY correction,
and verifies a fresh frame. A significant XY move requires another Z iteration.
Both Z range and step halve after an accepted peak. No peak, unsupported sampling,
profile change or uncertain outcome stops further commands without retry/return.

## Direction evidence

Mounted sample: autofluorescent spleen. User authorized +/-1 um requests within
+/-2 um on both stage channels, Objective and AO Z. Actual test artifacts:
`fov_motion/runtime/spleen_direction_20261113_b`.

- Native capture layout is X,Y,channel. Convert to CYX with transpose(2,1,0),
  display positive Y upward. The user's MES screenshot agrees at UG ZNCC 0.964;
  other orientations scored below 0.10. Do not flip canonical data rows.
- Positive stage channel 1 moves tissue features toward -Y, channel 2 toward +X.
  FOV-center corrections use the negative inverse feature-motion matrix.
- Objective and AO +/-1 um changed recorded focus in the same sign. Independent
  physical metrology is unverified. UR gave more consistent axial comparisons.
- Stage channel 2 ended at 28435 counts, one count (0.211626 um) above its original
  28434; channel 1 returned to 16419. No automatic corrective return was issued.
- The direction draft stays validatedForActuation=false. Its held-out paired
  prediction error was 0.440 um. Only an explicitly accepted supervised prototype
  can use it, bounded to +/-2 um with tolerance no tighter than that error.

## First larger trial

The user approved one operator-present Objective-Z trial after reviewing
`MATCH_FOV_RUN_PLAN_1.0.7.md`: +/-20 um from -16966.5 um, per-request cap 4 um,
Thorlabs +/-2 um from 3474.693173 / 6017.595491 um, maximum five iterations / 61
frames, 1 um target, pinned unchanged illumination. Fresh preflight
`preflight_583100d51490481580e769d3cf3eaf86.json` confirmed those starting positions
and native Stopped. Approval is single-use and expires within 30 minutes.

Trial evidence is in `fov_motion/runtime/match_run_8c171a0e70024636831c5268a1189a90`.
Read its actual result/error and final native state before any further action.
Do not interpret a started trial as successful convergence.

AO XY remains unavailable for live execution and never falls back to Thorlabs.
Standalone AO-stack commissioning and this objective-step/capture Match FOV trial
are separate contracts. No permanent native MESc save or direct open-file write is
introduced. Unattended operation and independent physical accuracy remain unverified.

## Software verification

Final revision checks: 190 tests passed, six optional-data tests skipped. Tests use fake
hardware and do not commission live motion. All 45 original 0.2.4 source files
still hash-match their initial copy manifest. GUI review uses saved tissue images;
it is not evidence of a fresh acquisition or successful live alignment.

## Later 200 um scope and completed relocation

The user subsequently authorized free X/Y/Z movement within 200 um and explicitly
requested deliberate displacement followed by image-based return. We stated a
maximum displacement per axis from the recorded original trial pose. Longer stage
+/-10 um checks plus separate +5 um holdouts passed; worst error 0.2824 um. Evidence:
`fov_motion/runtime/long_direction_8eaa1e1670a44e0cb50baf03d0975f39`.

The older reference/current viewport origins differed by 83.333 um on both XY
axes. A larger translation correction reduced error but the iteration-3 Z profile
was broad; that run correctly stopped without claiming one-micrometer convergence.

Fresh-reference test: stage +5 um requests each (actual +4.867406 um after encoder
quantization), Objective +4 um. The first return test lost a read-only status reply;
native Finished and all exact image IDs were reconciled, then supervised final
focus/verification achieved XY 0.423/0.276 um. It is explicitly NOT recorded as
uninterrupted automation. The old error/intent/results remain preserved.

A FRESH repeat through the actual Match FOV GUI worker completed normally:
`fov_motion/runtime/match_run_1126d9922d3e41f1b859debfe229c3e7/result.json`.
Three iterations, 37 captures; +/-20/4, +/-10/2, +/-5/1 um range/step. Final fresh
XY residual 0.487086/0.355970 um; accepted profile ZNCC 0.995542. Objective final
-16975.8 um versus fitted -16975.817456, AO 0. Stage final ch1/ch2
3564.846001/5925.326399 um. Native Stopped, connections released. This is image
registration plus native readback, not independent physical accuracy or unattended
commissioning. Current FOV stacks use explicit selected-axis step-and-capture,
not MES's native AO-stack sequencer; cached MATs are not a native MESc disk-save.

The short-call wait path can issue one NEW read-only status query after a missing
status reply only if the same owned operation is pinned. It never repeats movement,
capture or start. Ambiguous identity, a second failure or native uncertainty stops.
GUI callback closures now execute through GUI-affine QObject slots; accepted close
suppresses late result/error widget updates. No MES callback or installation changed.

Another deliberate GUI Run may reuse a unique reconciled success under the SAME
unexpired 200 um operator scope. It creates a new immutable run identity without
renewing expiry or original bounds. Fresh stopped/current pose inside those bounds
can define the next search center, including after authorized manual focus changes.
Every center, profile and identity is checked before actuation and recorded in
accepted_plan.json. Failure/uncertainty never triggers restart. Native and Python
both retain original per-axis global focus limits. Old small scopes stay single-use.

Use `mesc_hacker_femtoapi/Launch Match FOV Control.ps1` to inspect the current plan
and deliberately Run; opening loads saved reference/current pixels without attaching.
`Launch Match FOV Tissue Review.ps1` displays the completed trial and plots. The
manual Z/XY testers remain separate. XY defaults to Thorlabs; AO XY remains
unavailable with no fallback. Z independently offers Objective/AO, with current
scope/native checks; full mounted-sample return was tested with Objective.
