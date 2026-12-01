# Main-viewer Match FOV, 1.1.0

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

The user requested integration into the current main MESC Hacker and explicitly
chose 1.1.0. They will do the real-sample GUI test. Agent verification for this
release was OFFLINE only, with fake devices/API and saved-image layout rendering.
No microscope/runtime connection, focus, capture or illumination command was sent.

Launch the main source GUI, Connect FemtoAPI, select the reference, then Match FOV.
Opening assembles services without loading drivers. Read-only reference loading
checks file/unit UUID, inactive state and linked full-frame identity. It never
opens a live native file with HDF5 or broadens the reader API's allowed methods.

Automatic alignment exposes Objective/AO FastZ, starting step and plane count.
Default 7 planes / 4 um gives +/-12 um about current focus, 24 um total. Range is
derived, never independently editable. An accepted peak halves step/range with
constant count. No peak or insufficient travel stops. Advanced holds convergence
(5 iterations, 1 um tolerance), XYZ limits, preprocessing and recorded replay.
Preview striding maps results back to exact original recording plane indices.

`match_runtime.services_for` uses operator-managed services for selected API
references. `operator_plan.py` prepares intent only on a deliberate Run; config
loads measured calibration, not previous specimen authority or test capture IDs.
The already running MES is queried through project `inspect_profile`, which only
serializes stored native task settings. The exact JSON is frozen into the native
finite grant, avoiding JSON cell-shape reconstruction. Current stopped positions,
stage identities, reference geometry, constant device profile and limits are
checked before movement. Never start a second MATLAB or another hardware owner.

First accepted per-window origins remain fixed; later Run search centers must fit
the same global 200 um/native bounds. Every run gets a new immutable identity,
at most 30 minutes and 61 frames; defaults need at most 41. The selected focus
axis is explicit and inactive Z must stay fixed. Both choices use existing native
focus/cached-frame capture, not native AO-stack sequencing. Unsupported 0.1 um
command grids reject before stack motion, using absolute quantization tolerance.

Single step caps: stage 5 um, focus 4 um. Profile/identity/unknown errors latch;
no automatic restart, action retry, return, home/zero, illumination setter or
source/native file write. Retain unresolved owners for read-only reconciliation
and operator/native intervention. Software cancellation is not an emergency-stop
latency guarantee. Previous manual testers remain standalone. AO XY stays
unavailable and never falls back. Native/permanent MESc save remains separate.

Offline release checks: 199 passed, 6 optional-data skips. The 1.0.7 specimen return
test remains supporting historical evidence; it does not commission 1.1.0 live
operation. Independent physical metrology and unattended recovery are unvalidated.
