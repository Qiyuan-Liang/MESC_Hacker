# Local slide optical test, 2026-11-17

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**
All new artifacts stay in this project. No COM6/COM7 or stage serial access. Do not
repeat the consumed Chessboard mock setter, restore old patterns automatically,
or bypass the production pattern loading hold.

The user mounted and focused a NEW tissue slide, unrelated to the old
20260527_A75_ASAP7_pair / Pair1_1 recording, and confirmed short captures ready
with illumination unchanged. This is an optical placement test, not retrieval of
the historical brain cells. No current movement clearance/origin is inferred from
the earlier spleen experiments.

## Passive specimen baseline

- MES Stopped, AO 2P confirmed; no API units recording.
- MES-owned cached Objective -17307.37 um, FastZ 0; not independent encoder data.
- Raster viewport 500 x 500 um, 504 x 504 pixels, axis-aligned, origin
  (-250,-250,-17307.37) um.
- Pattern2 still contains the historical empty-stage mock. Its absolute Z is
  stale after mounting/focusing. Do not start it as the current sample test.
- Protocol remains finite 100 ms; no software setting was changed in this review.
- Fresh passive report: control_v5/runtime/sample_readiness_186ff6e976584e7ba0a3550f01f8b146.
- Full library backup: control_v5/runtime/pattern_import_audit_7409381b382d471fa5a109a141e0e0fb.
- API baseline: roi_relocation/runtime/native_capture_baseline_8f0c8bfd28e84a66a3c8e0102f626880.

The existing stopped Live raster was copied privately, with its native viewport,
by inspect_cached_background.m. StopReason is UserInterrupt: these pixels are
inspection evidence, NOT an identified fresh Finished capture or a Match FOV
reference receipt. Both channels contain tissue structure; UR has clearer local
contrast. Evidence: control_v5/runtime/cached_background_5bc67759f11f4f7a99ea2cb35a7307b1.
No capture/motion/settings commands were sent. A multiline-label issue in the
project-only passive inspector was corrected; no MES dispatcher was edited.

## Next local data acquisition

The operator was asked to create a fresh Pattern3 using normal MES controls:
two Chessboard ROIs on recognizable landmarks at current focus/current viewport
orientation, finite 0.5-1 s, infinity OFF, comment Slide_ROI_test, untitled target.
Do not reuse Pattern2 coordinates. Stop Live/recording afterward. This request
does not automatically commission Pattern3, its sampling, or the ROI loader.

When the operator confirms completion:

1. Identify a unique new inactive Slide_ROI_test unit by file/unit UUID and time;
   refuse ambiguity. Read source geometry, active pattern and linked reference
   via the owner FemtoAPI; no external native .mesc handle.
2. Verify the linked reference belongs to this slide/current pose and is a
   supported full-frame image; compare orientation, physical pixel scale and ROI
   footprints. Do not substitute the old Pair1_1 reference or latest unrelated
   unit. Read native completion/pose/profile and keep the exact acquisition data.
3. Preview the two local ROIs over their local reference in absolute scan um.
   Check packed ROI sample shapes and consistency with native scan metadata.
4. Prepare a concrete small perturbation/relocalization plan from fresh reported
   pose, clearances and reference, with current-session movement authorization.
   Do not borrow prior 200 um spleen clearance or sample-free limits.
5. Compare a fresh verification image and transformed local ROI outlines after
   matching. Only a successful reconciled live match supplies a reusable transform.
   Translation is sufficient for the local same-orientation test; no claimed tilt
   correction, cell identity, or physical accuracy from numerical equality alone.

Copied-task shutdown/disposal remains unresolved. Prefer the existing native
operator-owned acquisition path for this commissioning step; do not silently
resume routine project-copied acquisitions or modify native lifecycle code.

## Standalone reader correction

The native name multiROIChessBoard (capital B) was rejected by the prototype's
case-sensitive whitelist. api.read_rois now uses the main viewer's existing
normalized mode parser, preserving the same supported-mode set and all identity/
inactive-state checks. Six offline cases cover native name variants, pattern and
linked reference identities, active-source and nonspatial-source rejection.
Targeted standalone regression: 14 passed. Main GUI stays 1.1.8; no delivered GUI
revision or live controller change accompanies this diagnostic work.
