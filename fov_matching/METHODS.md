# Match FOV methods and iteration cycle

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**
This document explains the current implementation; it grants no hardware control.
Implementation: `mesc_hacker_femtoapi/src/mesc_reader_app/registration.py`,
`fov_motion/services.py`, `metric_grid.py`, and `iteration_runner.py`.

## Two independent choices

| Advanced setting | Method | What it does |
| --- | --- | --- |
| XY registration | Overlap ZNCC (default) | Searches bounded translations using the actual overlapping pixels, then refines the best shift below one pixel. |
| XY registration | Phase-assisted ZNCC | Uses Fourier phase correlation to propose a translation, then checks nearby candidates against overlap ZNCC. An unusable proposal falls back to the overlap winner. |
| Z similarity | Feature ZNCC (default) | Compares processed image texture at one common refined XY shift across the stack, producing a similarity-versus-depth profile. |
| Z similarity | Gradient ZNCC | Uses spatial edge magnitude for the depth profile, emphasizing boundaries rather than intensity texture. XY still uses the selected XY method. |

These are not four competing complete algorithms. An example combination is
Phase-assisted XY plus Gradient Z. "Feature" means processed pixel features here,
not keypoint descriptors, neural features or a rotation/deformation model.

## Normalization and ZNCC

For overlapping pixels, ZNCC is:

`sum((R - mean(R)) * (C - mean(C))) / sqrt(sum((R - mean(R))^2) * sum((C - mean(C))^2))`

The overlap means and standard deviations are recomputed for each candidate.
It reduces sensitivity to a global intensity offset and positive gain. A score
near 1 means similar normalized structure; it is not a probability of correct
alignment. Very dim/noisy, clipped or changed anatomy can still be misleading.

Before scoring, each selected channel/plane is clipped at the 0.2nd/99.8th
percentiles, Gaussian-smoothed at 0.8 pixels, and by default has a 16-pixel
Gaussian background subtracted. The mean is removed. Advanced options include
smoothed intensity, gradient features, smoothing/background scale and local
contrast normalization. Local normalization is off by default; when enabled it
divides by a regularized local standard deviation. These operations are for
matching and are separate from the viewer's contrast slider/display scaling.

## How each method finds a candidate

**Overlap ZNCC:** zero-padded linear FFT correlation evaluates translations without
circular wraparound. Integral-image sums provide overlap-local normalization.
The default minimum overlap is 50% of the smaller image. Flat regions are invalid.
The best integer shift is refined with a bounded Powell search. Unequal physical
image sizes are handled on a common calibrated metric grid; center offsets matter
when converting pixel translation to µm.

The XY ambiguity margin compares distinct 3×3 local maxima outside the winner's
3-pixel exclusion radius. Pixels on the same broad descending shoulder are not
another match. Separate near-equal maxima and broad equal-score plateaus retain
the ambiguity check; overlap, variance and search-boundary checks remain.

**Phase-assisted ZNCC:** Hann-windowed Fourier transforms yield a cross-spectrum,
whose magnitude is normalized so phase carries the translation proposal. A median
proposal across selected channels is used on equal-sized grids. The code searches
within two pixels of it and accepts that local winner only if its ZNCC is within
0.03 of the global overlap maximum. Otherwise it uses the overlap winner. This
can provide a useful alternative proposal for textured images with intensity
differences. Repeated texture, noise and changed overlap can mislead phase
correlation. It is not inherently faster here: the overlap map is still computed.

**Feature ZNCC:** after a coarse per-plane XY search and refinement at the strongest
candidate, all depths are scored at the same XY transform on a common overlap.
Current alignment uses one channel, UG by default. The generic registration
function also provides a parabolic estimate, but Match FOV commands the highest-
scoring acquired plane instead. Holding XY common avoids independently shifting
every plane to inflate its score. Interpolation is retained as a diagnostic.

**Gradient ZNCC:** the depth scorer uses Sobel gradient magnitude in X/Y for each
plane/channel, followed by ZNCC. It does not differentiate along depth and does
not apply the edge detector twice if preprocessing already supplies gradients.
This can help when vessel/cell boundaries persist but fluorescence brightness
varies. Noise, broad blurred edges and repeated structures can make the Z profile
ambiguous; a higher number is not automatically a better physical match.

## From scores to an alignment cycle

1. Pin the selected reference plane or linked background raster, one channel and
   physical geometry. A special scan's trace/line matrix is not a spatial FOV.
2. On an explicit live RUN, preflight the selected adapters and accepted bounds,
   then acquire a baseline and a fresh stack. Default seven planes at 4 µm give
   ±12 µm. Live timing uses the native frame time and display average, with the
   movement allowance and frame-transfer overhead.
3. Fit bounded XY and build the Z profile. The acquired maximum selects Z,
   regardless of one, multiple or no interior peaks. Ties prefer the center.
   Keep image validity and XY ambiguity checks separate. Channel/region Z
   differences are diagnostic, without an axial veto or peak-prominence floor.
4. Hold the search center when the selected Z residual is within tolerance;
   otherwise place Z at the best acquired plane. Correct XY as needed
   through the calibrated actuator mapping. Verify with a fresh frame. Pixel
   offsets become image-axis µm first, then actuator commands; they are not raw
   motor coordinates.
5. With one interior peak, halve step and range for the next iteration. With
   multiple peaks, a slope/boundary winner or flat profile, keep step/range.
   Retain plane count and original bounds/budget/expiry. The latest policy uses
   the next numbered iteration, superseding retry-once/abort for axial shape.
6. Declare success with XYZ residuals within tolerance and fresh verification;
   no additional peak-shape or compulsory finer-sampling gate applies to Live.
   Otherwise continue within the iteration
   budget or report the specific reason for stopping. Leave accepted final focus
   at the matched plane. Unknown hardware outcomes are never replayed.

The tolerance applies separately to X, Y and Z. Native Z readback at a newly
commanded target is a placement check. If the last stack needed a Z correction
larger than tolerance, another measured iteration is required before success.
Z residual is the signed best acquired plane minus search center; the tolerance
uses its absolute value. If the center wins, the next search center is unchanged.
Focus still returns there if capture ended at the last plane. A flat or coarse
center winner still requires valid image correspondence and fresh verification.
Multiple/no peaks retain step if another iteration is needed. The acquired score
maximum wins even for a one-ULP difference; only exactly equal maxima prefer center.

The Live starting step is 0.1–10 µm. Plane spacing is distinct from a physical
command: approaches are split at the unchanged maximum 4 µm focus increment.
Native sequencer sampling remains limited to 4 µm; selecting a larger native
step rejects before connection and asks for Live sampling. Both routes retain
the 100 µm total-span ceiling, command grid, original travel and capture budget.

Start with **Overlap ZNCC + Feature ZNCC** and bandpass preprocessing. Compare
Phase-assisted XY when the lateral candidate is troublesome; compare Gradient Z
when boundaries are more consistent than intensity texture. Review channel
quality before choosing UG or UR; only one channel is used, UG by default.
Changing methods should be judged by residuals, profile consistency and fresh
verification, not by choosing whichever produces the largest score.

## Reading Normalized difference

The display independently scales each image using its 1st/99.5th percentiles and
shows current minus reference: red means current stronger, blue reference
stronger, white small difference **or missing overlap**. Paired red/blue edges
often indicate a lateral displacement. Unpaired residuals can also reflect
brightness, noise, focus or changed tissue. White alone is not proof of alignment.
The viewer shows acquired residual alignment; the display-warp control is no
longer exposed in the Match FOV footer.
