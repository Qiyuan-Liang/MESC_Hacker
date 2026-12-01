# Match FOV recorded preview and method documentation

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

Current main app is 1.1.35; see [the project map](../PROJECT_MAP.md) and
[methods/cycle guide](METHODS.md). This folder's recorded preview remains separate
from live hardware coordination in `fov_motion`. The default main acquisition is
now Live readout; native Z-stack is experimental. The following versioned sections
are historical evidence, not current startup or hardware authorization.

# Historical main-app workflow: 1.1.0

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

Use the main MESC Hacker toolbar: Connect FemtoAPI, select a supported completed
reference recording, Match FOV. Z focus (Objective/AO), starting step and plane
count are under Automatic alignment. Default 7 planes / 4 um gives +/-12 um and
24 um span. Peak acceptance halves step/range with unchanged count; no peak
stops. Advanced holds convergence, movement limits, preprocessing and recorded
preview. The native AO-stack tester remains separate; both Match FOV Z choices
currently use focus-step/capture. The main operator route binds the selected API
reference and reads fresh native pose/profile on Run, without old test IDs or
startup-command pasting. Opening never loads hardware drivers. Offline 1.1.0
checks passed (199 tests, 6 optional-data skips); the user will do live acceptance.

Earlier sections below preserve analysis/prototype history. See the current
[operator integration](../skills/connect-mes/references/match-fov-1.1.0.md) and
[main GUI guide](../mesc_hacker_femtoapi/README.md) for current behavior.

# Match FOV, MESC Hacker 1.0.7

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

The recorded-data preview analyzes private copies from FemtoAPI and works with the microscope off. The new live path is separate and lazy: it opens the existing MES/Thorlabs owners only after an explicitly approved Run live Match FOV. It does not edit MES files, illumination settings or the active native .mesc file. Previous manual Z/XY tester GUIs remain standalone; Match FOV uses its own scoped acquisition/correction coordinator.

## Revision 1.0.7 live boundary

Current default: XY Thorlabs stage; Z Objective. The AO options are independent.
AO Z was tested at +/-1 µm. AO XY remains unvalidated and cannot execute or fall
back to the stage. Start with +/-20 µm at 4 µm steps, maximum 5 iterations, 1 µm
tolerance. Each accepted peak halves range and step, subject to accepted travel
bounds. No peak stops. Full convergence needs a fine enough accepted Z profile
and a fresh frame; an XY correction forces another Z iteration at the new XY.
Final Z is explicitly parked at the matched target, not the final stack slice.
If XY is outside its accepted envelope, a valid in-bounds Z target can be parked
and reported as partial Z-only completion, without claiming full alignment.

Limits/preprocessing are hidden under Advanced settings. One comparison image
shows gray current tissue and cyan reference contours, Y upward like MES. Leave
display warping OFF to see residual misalignment; normalization is visual only.
Progress/action text, connection states, native request IDs, residual history and
Z scores are reported. The native capture is X×Y×channel; transpose to CYX for
analysis and use Y-up plotting. A screenshot comparison, not square-array guessing,
verified this convention. Native quaternions are WXYZ; API quaternions are XYZW.

See [the first live plan](../MATCH_FOV_RUN_PLAN_1.0.7.md). The current clearance
file is unapproved: software preparation does not authorize the larger scan.
The mounted-spleen tests approved only +/-1 µm requests inside +/-2 µm. Stage ch2
ended at +1 count (+0.211626 µm), stationary. Objective/AO returned to their starts.
Direction/scale prototype tests do not certify independent physical accuracy.

The native GUI path currently enforces 0.1 µm command increments. If a requested
refinement grid cannot be represented (e.g. an exact 0.25 µm grid), it stops rather
than silently rounding the acquisition. Default 1 µm convergence can be evaluated
at coarser steps, but is not assumed. No unattended recovery certification exists.

## Historical 1.0.6 recorded preview

## Recorded-data preview and adaptive plan

`../mesc_hacker_femtoapi/Launch FOV Preview.ps1` opens the cached example without an
API/MATLAB/hardware connection. The main viewer can fetch a new completed pair
through read-only FemtoAPI. Load cached images reuses a private `inputs.json`
cache. Settings and computations never change the underlying recording.

Left: starting Z half-range ±50 µm, maximum 5 iterations, target tolerance 1 µm,
per-axis cumulative planning limits ±100 µm, alignment channels, future Z route
and advanced preprocessing. Limits are measured from the starting image center;
they are not controller limits and cannot widen any hardware envelope. Z range
must fit the Z planning limit. No hidden default maximum-range scan is repeated.

The first iteration searches a subset of the recorded stack about its true
midpoint. An accepted interior match virtually recenters the next window and
shrinks the half-range to 45%, retaining at least two original Z steps and three
tolerances on either side. Every proposed matched location and next window must
remain within the fixed origin envelope. Ambiguity, boundary peaks or an exceeded
limit stop the plan for review, without clamping the match into an incorrect move.

The iteration plots/table show **predicted image-coordinate residuals** after
virtual recentering. Every iteration reuses the same recording; none is a fresh
acquisition, physical move or independent confirmation. An 8 µm source stack
cannot validate a 1 µm tolerance: the replay requests finer sampling rather than
fabricating interpolated evidence. Suggested finer step is at most tolerance/2.
All reports retain hardwareCommandAllowed=false and physicalConvergenceVerified=false.

Right: progress, XYZ residual history in µm, aligned ZNCC profile, reference,
matched recorded plane and comparison. Overlay uses current=magenta and
reference=green. Normalized difference uses red for current brighter and blue for
reference brighter. Checkerboard and an XY-alignment toggle help compare before/
after. Intensity normalization is for visual structure, not quantitative signal
subtraction. Nonoverlapping pixels are masked. Image axes are local viewport µm;
absolute matched-center XYZ uses the recorded viewport rotation and world origin,
not stage encoder values. Missing calibration is labeled unknown.

Default bandpass preprocessing clips extreme values, lightly denoises and removes
broad background; ZNCC handles global brightness/contrast. Intensity and gradient
modes, smoothing/background scales, clipping, local contrast normalization and
minimum overlap remain available. Channels are selected independently of the
display channel. Export creates private PNG/SVG plus JSON containing settings,
input manifest, full iteration history and view mode under runtime/fov_previews.

XY/Z integration contracts and offline bead calibration are documented in
`../fov_motion/README.md`. They are deliberately not imported by this GUI.

The special-scan measurement can supply a linked full-frame reference: backgroundImagePath and backgroundImageIdx must agree. The current example resolves `12,0,3` (MZ_puff_1) to `12,1,2`. This is not an attempt to interpret its 1248×11495 line-scan matrix as a spatial image. Full special-scan pixel reconstruction in the API viewer remains unimplemented; the saved-file adapters are unchanged.

## Baseline result for 20261111_B39_MZ_Day7.mesc

Reference measurement **12,0,3**, linked reference **12,1,2**, target stack **12,0,0**. Both images have 504×504 pixels, 500×500 µm field, equal pixel pitch and orientation. The stack has 40 planes, 8 µm spacing, and 312 µm total span. Its center is depth 156 µm, halfway between one-based planes 20 and 21.

| Quantity | Image-derived result |
| --- | --- |
| Translation applied to reference columns (X) | +2.498 px = +2.478 µm |
| Translation applied to reference rows (Y) | −4.514 px = −4.478 µm |
| Best sampled plane | 16 / 40 (zero-based index 15) |
| Interpolated depth from stack start | 119.460 µm |
| Axial offset from true stack center | **−36.540 µm** |
| Joint processed-image ZNCC | 0.707 |

Positive image X is increasing column; positive image Y is increasing canonical row. Revision 1.0.7 displays positive Y upward to match MES. Positive Z follows increasing recorded stack depth. These baseline values remain **image transforms/coordinates**, not an authorized actuator correction. No movement was sent for this historical analysis.

UG-only gives −36.735 µm Z, UR-only −36.144 µm, and a central crop gives −36.451 µm. Their XY estimates are close to the joint estimate. Metadata independently places the reference −35.028 µm from stack center. The image/metadata difference is about 1.51 µm, smaller than the 8 µm sampling interval. Interpolation does not establish independent micron-scale accuracy. Quadrant checks span roughly −37.1 to −30.5 µm; do not treat channel agreement or the quality label as a calibrated confidence interval.

The cached result is in `../mesc_hacker_femtoapi/runtime/fov_inputs_b9ed07a4188d45d08c3c9a69f4485bbb/`: inputs.json, result.json, robustness.json, registration.png and registration.svg. Run `../mesc_hacker_femtoapi/View Last FOV Match.ps1` to open this analysis without an API/hardware connection. The report images are percentile-normalized for visualization, not calibrated intensity comparisons.

## Algorithm and limits

1. Pin fresh file/unit identities and inactive state. Resolve the reference link. Read and reload-check raw image arrays only through the owner API, preserving metadata and channel names. Reject stale selected identities before reading pixels.
2. Require matching physical pixel grids and rotations; other geometry needs a verified resampling/rotation adapter. Remove broad background, lightly smooth and clip extreme outliers per image/channel.
3. Search XY translation at each depth using exact linear, overlap-local ZNCC, with at least 50% image overlap. This avoids circular FFT wrap and local mean/variance bias. Average channel score maps at the same translation rather than averaging independently optimized channel maxima.
4. Refine XY continuously on a fixed common interior, then compute a fixed-XY ZNCC depth profile. Fit a local concave parabola about the best depth. Keep the sampled winner, full curves, channel estimates, phase-correlation cross-check and quadrant diagnostics.
5. Flag poor/ambiguous correlations and search/stack boundaries. Flat/nonfinite inputs, inconsistent calibration and unsupported geometry fail explicitly. The output always has hardwareCommandAllowed=false.

Phase correlation is also evaluated as an independent XY check. See the [scikit-image registration documentation](https://scikit-image.org/docs/stable/api/skimage.registration.html) for the cross-power/subpixel registration approach, and [SciPy FFT convolution](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.fftconvolve.html) for linear correlation conventions. The implemented overlap-local ZNCC uses FFT cross-products and integral-image sums/squares; subpixel refinement uses SciPy optimization/interpolation. The current sample computes in about 5.4 seconds after image download.

This is an image-registration building block. Automatic correction, specimen illumination, actuator-axis calibration and unattended recovery remain separate work. Do not turn the reported image shifts directly into a move command.

## Three-second GUI refresh fix

The earlier Z GUI disabled all controls during each status worker. Revision 1.0.4 keeps controls enabled during read-only polling. One deliberate click can wait for that read; its original position/plan baseline must still match before dispatch. Repeated clicks are not accumulated, nothing is queued behind an active movement/acquisition, changed state discards the waiting click, and closing cancels an undispatched intent. Native checks, exclusive local control ownership and no action retry remain in force. Restart an already running older GUI to load the fix.
