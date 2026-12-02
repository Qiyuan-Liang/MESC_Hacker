# Cell Map Point/Line annotation and MES guide export — 1.2.23

Mandatory: do not modify MES/vendor installation files. This release changes
the project-local Cell Map editor, model, persistence and export proposals.
No native dispatcher, acquisition, focus callback or hardware-control source
changes. The operator's offline-only restriction remains in force.

## Drawing and coordinates

Mode is above Current in the Cell Map panel; Point remains the default. In Line,
the first click starts a guide and the second finishes it. Each click uses the
currently displayed plane; changing slices between clicks makes a 3D segment.
Escape/mode change/Cancel unfinished line drops only the draft, not completed ROIs.

Each Line stores two finite distinct volume anchors and their exact midpoint.
The existing volume affine derives both anchors' original absolute XYZ µm and
the center. Fractional midpoint depth is retained. Lines are rendered between
anchors, with endpoint squares on the current plane and triangles off-plane.
Dragging an anchor moves its XY and places it on the displayed plane. The
selected-anchor Z-plane control edits depth directly and navigates to that slice.
Whole-center dragging translates both endpoints without changing their spacing;
an edit that leaves the volume rejects rather than clipping the line's shape.
Undo restores the previous model. No editor operation queries MES or moves focus.

The one-file `.cellmap` bundle uses version 2 when it contains lines. New code
reads versions 1/2; Point-only saves retain version 1 and omit new optional fields
from Point records. Older apps reject a Line bundle instead of silently losing
its anchors. CSV retains center columns and adds ROI kind and both anchors in
volume/absolute coordinates. TIFF-only maps can annotate/save lines but cannot
invent an absolute MES coordinate frame or enable native export.

## Export to MES

The same map's verified runtime match is required. Export groups filter cells
exactly as before. Line export is the default when those groups contain lines;
only Line ROIs enter this route, with excluded Point count shown. The explicit
Chessboard-centers alternative uses midpoints for lines and centers for Points.
Mixed maps need separate exports for different native modes.

For Line, the proposal copies an existing fixed-pixel scanMode=5 profile, changes
only `guideLine` to one 3×2 XYZ array per Line, and applies the match translation
to **both endpoints**. Pixel size, drift length, orientation and other profile
fields remain unchanged. No synthetic drift endpoint extension is constructed.
The existing selected-slot 1217 loader already supports native Line guides through
`setPatternGuideLine` and detached replacement. It retains full guide/drift-margin
AO bounds, same MES session/stopped state, library/protocol/focus/viewport checks,
exact readback, pending-write evidence and no replay. The selection hash includes
both raw and physical anchors, so even a symmetric edit that keeps the midpoint
invalidates a prepared request.

The supplied **MES 8.6 ATLAS Software manual_v06.pdf**, §5.9.5, printed pages
195–196 (PDF pages 201–202), describes 3D Line guides, guide-point dragging onto
the current plane, and native Pixel size/Drift length settings. The original
manual and private rendered check remain local; no vendor PDF is redistributed.

## Supplied MATLAB warning

The stack begins in native `femtoPESeventPosition`, passes through
`MesExternalPesDevice`, `Space/updateZ` and `Viewport/copyFrom`, and fails in
`AORasterScanTask/updateMeasurement` → `KPM_measure/update` while assigning a
property on an empty object. This identifies a native position/viewport callback
with an unavailable measurement object; it does not identify who caused the
position event or establish the object's lifecycle failure.

The operator reports no action immediately before it. That is consistent with
an asynchronous position event, not proof of an immediate MESC Hacker command.
Earlier activity in the same session cannot be ruled out from the screenshot.
Match FOV focus changes could trigger the same native event chain; local drawing
and saving perform no focus/device calls. No native callback was patched or warning
suppressed, and no connection was made to diagnose it during this release.

## Validation

The full offline suite passed 657 cases, with six optional-data skips. New cases
exercise actual Qt scene clicks/dragging, different-depth anchors, cancel/undo,
direct Z edits, whole-line geometry, versioned save/reopen, TIFF persistence,
midpoint fallback, checked-group filtering, translated endpoint proposals,
unchanged sampling/drift settings, and anchor-sensitive request hashes.
A synthetic UI preview was rendered and inspected locally. Native loading of a
newly drawn Line is not hardware-validated; the existing native writer is reused.
Native-stack 1.2.22 event support/acquisition/shutdown remain unvalidated as well.
