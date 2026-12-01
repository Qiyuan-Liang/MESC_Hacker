# Revision 1.0.6 preview acceptance

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

Validated offline on 2026-11-13. No live stage connection, MATLAB attachment,
capture, illumination or movement was performed for this revision.

- Copied-app plus modular-calibration/fake-stage regression: **159 passed,
  6 skipped** (optional sample files), final pytest directory
  `mesc_hacker_femtoapi/runtime/pytest_106_final`.
- All 45 recorded original 0.2.4 source-file hashes remain unchanged.
- Main title/package/lockfile/build identity: MESC Hacker 1.0.6.
- Existing MES test GUI moved out of the viewer package to `control_v5/gui.py`.
  Its standalone launcher remains available. Main matching has no XY/Z tester
  buttons, driver imports, controller attachment or movement dispatch.
- Supplied thorlab-stage archive installed without overwriting an existing skill.
  Packaged controller bytes match maintained `stage_xy/controller.py` exactly.
  That backend's historical supervised acceptance is not a new optical calibration.
- Recorded-data acceptance uses the pinned cached pair for reference 12,0,3,
  linked raster 12,1,2, stack 12,0,0. Defaults: ±50 um Z, 5 iterations, 1 um
  tolerance, ±100 um XYZ planning limits, UG/UR, default bandpass preprocessing.
- Two virtual iterations. First search [-50,+50] um; second [-59.040,-14.040] um
  about the matched center (±22.5 um). Match X +2.478, Y -4.478, Z -36.540 um
  from starting image center. Second predicted residual is zero because the same
  data are replayed; it is not independent convergence evidence.
- Original 8 um Z sampling leads to `finer_stack_required`, with a proposed next
  window ±16 um and 0.5 um step. No such stack was acquired. Recorded absolute
  matched-center coordinates are reported separately from actuator coordinates.
- Populated overlay and normalized-difference workspaces and the offline
  calibration workbench were rendered and visually inspected. Screenshots:
  `mesc_hacker_femtoapi/runtime/fov_preview_106.png`,
  `fov_preview_106_difference.png`, `bead_calibration_106.png` in the same folder.
- Numerical calibration tests recover sign/swap/scale/coupling and reject
  singular or one-direction-only data. Draft reports never authorize actuation.
  Busy operations are discarded; uncertain backend results are not retried.

Next hardware milestone needs the user's bead preparation, fresh operating
clearance, both-sign optical calibration, independent held-out displacement
checks, settling/backlash assessment and recovery validation. This preview
deliberately keeps hardwareCommandAllowed=false and physicalConvergenceVerified=false.
