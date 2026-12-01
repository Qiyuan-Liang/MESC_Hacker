# Cell Map matching and MES export — 1.2.17

Mandatory: do not modify MES/vendor installation files. This patch is project-local.

## Live Z-label discrepancy

The supplied failure compared image/raster Z -29401.7200 µm with precise native
focus -29401.4700 µm (display -29401.5000 µm). Its 0.2500 µm difference exceeded
the old 0.151 µm label check. The message alone does not prove a physical move
failed, or establish whether the label lagged the focus.

The new versioned `control_v5/mes_live_readout_1217.m` permits up to 0.501 µm
between the image/raster label and precise native focus. It still requires exact
image/current-raster label identity, stable precise Objective/AO readback across
transfer (0.051 µm), owned Live, unchanged acquisition settings, and the full
frame-time × (display-average + 1) wait after settled focus, with the existing
300 ms movement allowance. No extra movement, retry or exposure delay was added.

The explicit v1217 receipt declares the cap, stable-focus proof and completed
averaging wait. Python accepts this cap only for that proof; legacy proofs retain
0.151 µm. Registration anchors the new frame's physical Z to the precise native
model while retaining the raw image label and raw viewport in its receipt. An
accepted discrepancy over 0.151 µm is logged. Larger/unstable discrepancies still
stop. This is a bounded label-tolerance policy, not independent optical metrology
or permission to relax focus movement, image freshness or hardware bounds.
The previous 1134 dispatcher and native Z-stack option are unchanged.

## Cell Map workflow

1. Open a calibrated MES stack or saved `.cellmap`. Select a recognizable plane
   with the Z slider, then click **Match FOV** in Project. In the Match FOV window,
   choose routes/settings and explicitly press RUN. The reference is frozen at
   that selected plane; moving the slider later does not change an active run.
2. A successful reconciled match yields a single translation in absolute µm:
   `current XYZ = original Cell Map XYZ + matched ΔXYZ`. It applies to every cell,
   preserving the volume's original relative positions and stored coordinates.
   This does not estimate mounting rotation or tissue deformation.
3. Check **Export** for the desired groups. Click **Export to MES**, review the
   current MES destination and the existing fixed-pixel Chessboard profile, then
   click **Load to MES**. Patterns 2–16 are supported; Pattern 1 is background.
   A different current scan mode is replaced using the chosen existing profile.
   No AOD sampling values are guessed. Check targeting before scanning; re-match
   after moving the sample.

Export requires this Cell Map's own successful runtime match and the same MES
PID, stopped AO 2P, coherent focus and native calibrated AO reach. TIFF without
an absolute MES frame cannot use these actions. The saved project keeps only an
alignment audit summary: reopening never restores live export authorization.
Replacing the volume or starting another match invalidates its runtime transform.

`cell_map/alignment.py` owns pure reference and coordinate conversion;
`cell_map/mes_actions.py` wires the existing Match FOV services and explicit
configuration review. Selected references are embedded copies of raw CYX pixels,
with pitch, affine, plane and source provenance recorded under app runtime.

## Spike QC imports

For **Export ROI to Cell Map**, the default coordinate choice is current matched
MES coordinates. The inverse transform maps incoming centers back into the saved
volume, retaining fractional Z before bounds checking. A verified main-window
match may be reused only for the exact source stack identity and calibrated grid.
An alternative **Original Cell Map coordinates** choice handles old recordings
whose coordinates already belong to the stored volume. Without a verified match,
the old original-frame behavior applies; out-of-volume imports still reject.

## Native transaction and validation limits

The separate `load_cell_map_rois_1217.m` and `prepare_native_pattern_1217.m`
extend the existing audited loader to the selected slot. They preserve
translation-only checks, detached preparation, full corners/margins against
calibrated AO limits (not raster size), exact geometry/library/protocol/focus/
viewport/alignment readback and the shared pending-write marker. The selected
slot is pinned between inspection and write. A compatible profile uses the
native center setter; a replacement uses native Patterns import. No acquisition,
stage/focus/illumination commands or speculative recovery are sent by export.
An uncertain result is retained for exact reconciliation, never replayed.

Offline regression covers shifted-Z imports, original/current round trips,
selected-plane orientation, source identity/grid checks, immutable volume
coordinates, selected-slot requests/receipts, native guard source checks and
new/legacy Live proof acceptance/rejection. Packaging checks create viewer-only
windows and self-test the isolated binary helper without connecting. See
`maintenance/cell_map_mes_1217_release.json` for final results and hashes.

No microscope connection, motion, capture, ROI write or vendor edit was performed
while implementing this release. The new tolerant frame proof and selected-slot
Cell Map export still require supervised microscope acceptance. Prior native
acquisition/Save/FemtoAPI fault evidence and all interlocks remain retained.
Automatic discovery/completed-only QC behavior from 1.2.16 is unchanged.
