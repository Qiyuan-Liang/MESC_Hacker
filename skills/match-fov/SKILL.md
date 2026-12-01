---
name: match-fov
description: Implement, diagnose, or adapt MESC Hacker Match FOV from a reference plane, calibrated XY/Z actuation, and fresh Z stacks. Use for Femtonics MES/Thorlabs workflows, image normalization and translation, and planning a Bruker Ultima PrairieView/PrairieLink adapter. Recorded-data review never grants hardware control.
---

# Match FOV

**Mandatory. Do not modify ANY existing MES program, code, or installation file.** Keep bridge logic and artifacts in the project. For Femtonics, read project `AGENTS.md` and `skills/connect-mes/SKILL.md` for current session rules and evidence. Follow `skills/thorlab-stage/SKILL.md` for the installed XY controller. A skill or saved run never authorizes new motion or exposure.

Read [registration and adapters](references/registration-and-adapters.md) for the image conventions, method choices, Femtonics transport, and PrairieLink porting checks. Use the following sequence to review a run, test a fix, or implement a new rig.

For Cell Map references/export or Live label mismatch, read
[1.2.17](../../CELL_MAP_MES_1.2.17.md). The selected calibrated slider plane is
frozen; one verified XYZ translation maps all original cells to current MES,
and its inverse maps current QC centers back to the volume. Export requires
this map's runtime match, current Pattern2–16 and a known Chessboard profile.
The separate1217 loader retains the native transaction and pending-write guards.
Explicit Live1217 proof alone allows0.501µm label/model offset after exact raster
identity, precise stability and full averaging. It retains raw labels and anchors
registration to precise focus. Legacy proofs remain0.151µm. These new paths have
offline validation only; a stored audit or skill grants no hardware action.

For the current release, read [1.1.38](../../MATCH_FOV_1.1.38.md),
[absolute ROI reach](../../MATCH_FOV_1.1.37.md) and the
[tolerance/grid policy](../../MATCH_FOV_1.1.36.md). Align exactly
one channel, default UG. `z_search.select_best_plane` uses the acquired maximum,
with center-nearest tie selection. A single interior peak halves step/range;
multiple/no peaks keep both for the next numbered iteration. Channel/tile Z
diagnostics do not veto that candidate. This supersedes 1.1.34 confidence gates
and the earlier retry-once/abort proposal. Preserve finite budgets and native/XY
checks. The current operator rule accepts measured XYZ within tolerance plus
fresh verification without an extra fine-sampling or peak-shape gate. Within-
tolerance Z holds the search center, including a return from the last plane;
outside tolerance it moves to the sampled winner and requires another stack.
Refinement uses a representable command grid (seven planes: 4, 2, 1, .5, .2,
.1 µm), repeating the minimum step instead of failing late. Live accepts
Focusing collapsed on the selected AO page.

After matching, absolute translated ROI footprints need not fit inside the
reference/current raster. The1137 loader checks calibrated native AO reach and
uses cache/Space-Z focus proof without GUI page dependency. Preserve all corners,
drift margin, sampling, rotation and native transaction checks. Unequal image
sizes/crops use physical grids and separate anchors; image registration still
needs shared content. The Z-search table shows offsets from each iteration center.

For Femtonics precise Z, read [the 1.1.33 evidence](../../MATCH_FOV_1.1.33.md).
Keep GUI command coordinates, calibrated native model and native raster/image
coordinates distinct. Compare each frame with the native raster and precise
model; a fixed display/image offset can change during normal focus callbacks.
Use the applicable versioned proof and its bounded label policy; never substitute
a rounded display for precise focus or call the Live accessor while MES is stopped.

1. Resolve the exact reference and physical sampling. Use a completed raster, the chosen slice of a recorded Z stack, or a special scan's linked background raster. Record the reference identity, slice, viewport, and channel mapping. Replay recorded data without connecting hardware.
2. For an explicit live Run, require an idle native session, verified hardware mode, pinned acquisition profile, calibrated direction and scale, and current clearance. Freeze original XYZ origins, bounds, capture budget, and expiry. Read a baseline frame before interpreting the live geometry. Choose XY and Z independently.
3. RUN defaults to the existing native raster in Live after stopped preflight. A recognized native-owned AO page is enough; Focusing may be collapsed. Only the optional native-stack route needs AO Z-stack scan. Defaults are seven planes at 4 µm steps, or ±12 µm. Read timing from stored raster statistics and average, not hidden GUI pages. Allow 300 ms for movement, counting time already spent in the callback, then wait a full frame time × (average + 1) after verified readback. The bounded move/wait/read call handles averaging waits up to 5 s; longer waits stay in Python. Check both focus axes, image Z and task ownership. Read fresh stage identity, PNP, enabled state, status and encoders before/after each Live sample. Full parameter/limit/scale reads remain at connection, stack/iteration boundaries and every XY move. Keep exposure unchanged.
4. Convert the selected channel's reference and stack to a common metric grid. Fit bounded overlap ZNCC XY and refine it below a pixel; phase-assisted XY and gradient Z scoring are optional. The Z candidate is the highest-scoring acquired plane, not the parabolic diagnostic. Its signed residual is sampled Z minus search center. Count interior peaks with both observed shoulders; a smaller endpoint uptick is not another interior peak.
5. Hold the search center if the measured Z residual is within tolerance; otherwise place the selected actuator at the sampled winner. An unchanged center may still need a return from the stack's last plane. Apply calibrated XY correction as needed and acquire fresh verification. A first stack within XYZ tolerance may succeed immediately. A correction outside tolerance needs another measured stack. If continuing, refine spacing/range on the native grid only after one interior peak; otherwise retain both. Never extend original origins, travel, expiry or capture budget. Acceptance at a sampled maximum within tolerance is not independent axial metrology.
6. Use task-only release status, independent of tabs, focus fields and acquisition expiry. Stop only the pinned Live once and reconcile asynchronous completion. After native Stopped, discard only project bookkeeping while preserving any unverified outcome in its audit. Do not clear an outstanding native COM call/dialog or replay a movement/acquisition with an uncertain outcome. Confirmed external movement can discard and reacquire the search within the original budget. Report image residuals separately from actuator readback. Native Z-stack is an opt-in recording route with clean normal-completion shutdown evidence; fault/cancellation paths remain separate. A successful detach alone does not establish universal clean shutdown.

For changes to live behavior, exercise the image code and coordinator with saved data and a fake rig first. A different microscope needs its own coordinate calibration, native completion evidence, safety limits, and supervised acceptance. Keep registration independent of vendor SDKs.
