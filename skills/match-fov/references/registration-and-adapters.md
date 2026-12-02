# Match FOV registration and microscope adapters

**Mandatory. Do not modify ANY existing MES program, code, or installation file.** All paths are relative to the MESC Hacker project. These notes describe software behavior and integration requirements. They grant no hardware permission.

## Images, similarity and transformation

- `fov_motion/metric_grid.py` maps the reference and current image onto a common calibrated X/Y pitch. It can retain unequal physical extents. Plane arrays are `CYX`; stacks are `CZYX`; stacked Z values must be verified in increasing physical µm order. Preserve channel names, pixel centers, handedness, viewport rotation, and coordinate origin. Match FOV currently qualifies a translation on supported viewport geometry. A translation shifts the reference into the current image grid.
- `mesc_hacker_femtoapi/src/mesc_reader_app/registration.py` clips each plane and channel to the 0.2nd and 99.8th percentiles by default, smooths at 0.8 pixels, subtracts a Gaussian background at 16 pixels, and subtracts the mean. Feature mode can use smoothed intensity or gradient magnitude. Local contrast normalization divides by a regularized local standard deviation when enabled. ZNCC then uses the means and variances of the compared overlap to reduce sensitivity to additive offsets and positive gain changes.
- Default XY uses exactly one selected channel (UG default), searches bounded translations using FFT-accelerated linear overlap ZNCC and refines the winner with Powell optimization. Phase-assisted mode proposes XY on equal-sized grids, then checks the same overlap map; an unusable proposal uses the overlap winner. XY ambiguity, overlap and search boundaries remain separate from axial shape.
- Z scores all planes at one refined XY transform on the registered common area. Feature ZNCC uses processed texture; Gradient ZNCC uses spatial Sobel magnitude, without double-applying edges if preprocessing already supplies them. Main matching selects the acquired maximum; generic registration's parabolic estimate is diagnostic only. Scores are not confidence probabilities.
- Current `z_search.select_best_plane` always selects the acquired maximum, including multiple peaks, slopes and flat profiles. Even one-ULP differences win; only exact ties prefer the search center. Count interior peaks with both observed shoulders. One interior peak halves spacing/range; multiple/no peaks retain both for the next numbered iteration, preserving original travel/budget/expiry. There is no peak-prominence floor. Channel/tile Z disagreement remains diagnostic and no longer vetoes this selection. These operator rules supersede the legacy 1.1.34 corroboration gates and earlier retry-once/abort proposal.
- Since 1.2.21, XY ambiguity compares distinct local maxima, not the same broad peak's shoulder beyond the exclusion radius. True competing peaks/plateaus, low correlation, overlap and boundary checks remain. Rejections retain their XY/image diagnosis through GUI completion and keep selected Z/score as diagnostics. Live plane spacing can be up to 10 µm using unchanged bounded focus increments (at most 4 µm). Native sequencer spacing remains at most 4 µm. The 100 µm span ceiling and original travel/capture limits remain; no native dispatcher or exposure wait changes.
- The 1.1.36 user rule removes the extra fine-sampling/interior-peak success gate: accept a sampled winner within XYZ tolerance after fresh XY verification. Hold the search center when |ΔZ| <= tolerance instead of chasing a sub-tolerance offset. An out-of-tolerance correction needs another stack. Peak shape controls refinement only. Old `peak_quality.py` is historical, not the current live selector. This is sampled-score acceptance, not proof of a continuous physical optimum on a coarse/flat curve.
- `fov_motion/z_grid.py` validates the full refinement plan before native connection. Halve integer command-grid units, round downward and retain at least one unit; even plane counts need two command-grid units per step to keep endpoints centered. Seven-plane refinement on a 0.1 µm grid is 4, 2, 1, .5, .2, .1, .1 µm, never .25. Preserve plane count and original bounds/budget.
- Lateral correction accounts for unequal image centers, then multiplies by calibrated X/Y pitch. Z residual is best acquired Z minus search center Z, retained in verification even when its correction is withheld within tolerance. Apply the calibrated actuator transform before movement. Live verification measures fresh XY and checks selected-plane/held-center placement against native readback. Focus may need returning from the last acquired plane. Standalone replay cannot measure physical convergence.
- The Normalized difference viewer uses per-image 1st and 99.5th percentile display scaling, then shows current minus reference. Red is stronger in the current plane, blue in the reference. Saturation indicates the size of the normalized difference. White indicates small differences or missing overlap. A red/blue pair across an edge often indicates translation. The color image is separate from the registration preprocessing and objective. The display-warp toggle is no longer exposed in the Match FOV footer.

## Femtonics implementation and ownership

After alignment, the1137 ROI configuration path uses calibrated absolute AO
limits rather than the image crop. Native `Space.getXYLimitsForViewport` returns
allowed centers for a detached footprint; reconstruct edges, cross-check two
probe sizes and retain full ROI corners/Line points plus drift margin. Current16x
XY is1000 µm full width. Its configuration-only focus proof uses the established
native cache plus Space Z, independent of visible GUI page. These changes do not
relax Live movement validation or request a scan. See
[the exact rejected request's validation](../../../MATCH_FOV_1.1.37.md).

Request envelopes are uniquely named `mesbridge_<id>()` functions invoked through
the existing COM Feval/run helper. A variable-assigning entry script can fail when
MES services COM inside its native nested timer/waitbar static workspace. Keep
request variables in the generated function, without base-workspace assignment or
persistent path changes. The old-fail/new-pass synthetic proof is in the
[1.1.35 review](../../../MATCH_FOV_1.1.35.md). No uncertain action is resent.

Precise Z uses `mes_live_focus_model_1133.m`: read the existing calibrated
native cache, cross-check selected GUI rounding, and retain the GUI command
grid separately. A frame must match the current raster viewport and precise
model within 0.151 um. Native callbacks may resynchronize a baseline raster
offset; validate the per-frame evidence rather than a fixed GUI/image offset.
See [the reproduced failure and slide tests](../../../MATCH_FOV_1.1.33.md).
Call `getLastImage` only while owned native Live is Running; read stored
BackgroundPool data in Stopped state.

- `fov_motion/live_factory.py` binds the explicit operator Run, reference, accepted plan, native profile, and owners. It connects only to the existing MES MATLAB session using the project COM bridge. The FemtoAPI path reads completed MESc unit data and checks its exact identity. Saved references can come through the normal disk loader. Leave the vendor app, code, and settings alone.
- MES AO 2P, a recognized native-owned AO scan page with coherent Objective/FastZ/Sum, a compatible viewport and stopped operation are Live preflight inputs. Focusing may be collapsed: use only that selected page's controls, cross-check the precise model, and never enable native disabled controls. Live does not require AO Z-stack scan. The optional native sequencer does. Keep the user's Focusing selector independent of the requested actuator. Cleanup reads task state without these UI dependencies. The1.1.38 review adds clean normal Objective-stack shutdown evidence and removes the UI experimental label without changing recovery checks.
- XY uses the verified Thorlabs MCM301 on COM12. Use calibrated `imageShiftPerActuatorUm`; tissue-feature motion is opposite FOV-center motion, so the motor delta is `-solve(matrix, xy_image_offset_um)`. Check each channel's stationary readback, counts and limits. COM6 and COM7 are laser ports. AO XY is currently unavailable. Never substitute an actuator implicitly.
- `fov_motion/native_rig.py` dispatches bounded Objective or AO FastZ moves and checks the inactive axis and Sum. The persistent COM helper invokes project scripts through Feval, without Command Window text or per-request process startup. Native raster statistics and coherent native averaging supply the wait. The 300 ms movement allowance counts callback time; full averaging follows verified readback. A single finite combined call handles averaging waits up to 5 s, with no native polling loop/timer. Transfer channel pixels privately and remove the transfer file; request no recording unit. The 1.1.34 Z-only slide sweeps passed at 1.54–1.96 s/plane (virtual XY, excluding real stage queries), above the pure formula because native/transfer work also takes time. Freshness still lacks an independent frame counter. Task-only stopped cleanup preserves unverified results without replay. See the [current review](../../../MATCH_FOV_1.1.34.md). Never delete native tasks or clear listener registries.
- `fov_motion/services.py` prepares physical images and registration results. `fov_motion/iteration_runner.py` controls successive stacks, placement and fresh verification. Keep contact with the native session serialized. An exposure or move with unknown outcome stops the run. A transport timeout also stops automatic polling. Use separate evidence for clean shutdown, optical accuracy, and authorized live testing.

## Port an adapter to Bruker Ultima 2P

Use the existing injected rig interface. Keep vendor calls in an adapter and reuse the registration, metrics, review, and iteration runner. Bruker documents PrairieLink as the data and script-command interface for Prairie View. Confirm the installed PrairieView/PrairieLink help and the physical stage, objective or piezo actually present before selecting a transport or command. The local Bruker adapter is a design, pending hardware acceptance. [Bruker Ultima brochure](https://www.bruker.com/ja/meta/forms/bns-form-pages/brochures/fm/ultima-investigator-plus/_jcr_content/root/contentpar/embedform/after-content/twocolumns/contentpar-1/calltoaction.download-asset.pdf/primaryButton/ultima-investigator-plus-multiphoton-microscope-brochure-BRUKER.pdf)

| Rig boundary | Bruker adapter responsibility |
| --- | --- |
| `readiness`, `position_xyz_um` | Attach to the operator’s Prairie View session via supported PrairieLink. Identify the active stage, chosen Z actuator, imaging mode and profile. Read stationary positions, calibrated units, limits, status and session identity. |
| `move_xy_image_delta_once`, `focus_to_once` | Convert image-relative µm into bounded stage commands using a separately calibrated mapping. Verify signs, movement limits and settled readback. Use independent axial conventions for the installed motor or piezo. |
| `recenter_stack_block`, `acquire_stack` | Preflight full endpoints and budget. Use a verified finite native Z-Series when supported. If a site needs frame-by-frame capture, explicitly configure and validate settling and fresh capture at each Z. Provide ordered physical Z samples, viewport, pixel pitch, channel order and exact acquisition identity. |
| `capture_frame`, `verify_frame` | Obtain a fresh completed frame from Prairie View with proof of its acquisition and pose. Validate image stride, channel and row/column order against the displayed or saved frame. Reuse the common-image registration checks. |
| Cancellation, recovery and detach | Implement owned-operation completion and cancellation, stationary reconciliation, timeout handling, and a clean disconnect in that installed version. Verify an unknown request cannot be repeated implicitly. |

Acceptance starts with saved Prairie View images and metadata, known synthetic offsets and a fake rig. Then verify imaging configuration and stage readback in a stopped session. With fresh operator authorization, measure small isolated-axis moves, capture a short stack, confirm Z ordering and field geometry, register a known displaced reference, validate cancellation and run a normal native shutdown. Keep physical testing separate from adding the adapter.
