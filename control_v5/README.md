# MESC Hacker 1.0.3 Z control

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

Current main Match FOV 1.1.3 uses `mes_live_match_dispatch.m`, selected stack-slice
references, AO 2P mode gating and native copied Slow/Objective or Fast/AO tasks.
Read [its current workflow/evidence](../MATCH_FOV_1.1.3.md). Both small no-specimen
tests passed; specimen acceptance remains pending. Standalone manual testers below
retain their separate scope. Never edit/reload an active/uncertain dispatcher.

This component runs short calls inside the existing MES MATLAB process using its Windows COM Automation service. It creates no MATLAB process, polling timer or MATLAB foreground loop. All scripts, immutable request/reply records, image exports and task copies belong to this project. MES remains the only hardware owner.

Read [the current connection/safety review](SAFETY_REVIEW.md) for shared-interpreter effects, the temporary current-folder change caused by run(), manual-control races and the limits of mock validation. The component is not an unattended safety controller.

## Operator workflow

Open `../mesc_hacker_femtoapi/Launch Z Control.ps1`. The GUI implementation is now `control_v5/gui.py`, outside the main app package; the launcher is retained for convenience. The window attaches and reads status automatically; opening it never moves or acquires. If automation is unavailable, run `enableservice('AutomationServer', true)` once in the **existing MES MATLAB** Command Window, then click Connect MES. No MES files, MATLAB startup or persistent path are changed. Exactly one MATLAB process must be running.

- Choose Objective Z or AO FastZ, select a 0.1–50 µm step, and click − Z or + Z. One click sends one absolute native valuefield action for the explicit axis. There is no held-button repeat, action queue, arming checkbox, home, zero or automatic return. A second action waits for the first native readback to settle.
- For an AO stack, enter its **absolute FastZ center**, step, plane count and averaging. The window shows inclusive endpoints and span. Apply parameters creates/configures an independent native task and verifies readback; it does not move or acquire. Start AO stack executes that plan once. Editing a parameter or moving focus invalidates the plan. Native manual stack fields retain their own configuration because this component uses a separate task copy.
- Capture frame runs a copied raster task. Its exact cached image is saved as a new `runtime/operation_<id>/capture.mat`, containing native numeric pixels, channel names and viewport. These are calibrated native MATLAB image values, not claimed to be raw detector integers. Native dimensions and axisOrder are preserved.

When reading a capture in Python, use `scipy.io.loadmat(path, simplify_cells=True, mat_dtype=True)`. MATLAB may compactly encode an integral-valued double array as a smaller MAT storage type; `mat_dtype=True` restores its declared MATLAB class. Preserve the native array axes/viewport rather than guessing an anatomical orientation from square dark test frames.
- Completed stacks are identified from the **owned task result**, then checked against the plan through read-only FemtoAPI. Both raw channels are copied to a fresh project export, with identity, dimensions, Z mode/step/span, first coordinates, channels, overlap slabs and array reload checks. No external handle is opened to the native .mesc.
- Stop acquisition targets only the exact task owned by this controller. MES may ask whether to keep the incomplete stack. **The operator must resolve that native prompt.** The GUI waits without retrying Stop or choosing discard. Cancellation is therefore supervised, not an unattended emergency-stop contract. Physical/native emergency stop remains available.

The current release is commissioned for the user's **no-specimen, laser/PMTs OFF mock setup**. It requires native PMT OFF and no task-requested shutters, keeps channels/illumination settings, and refuses variable device/intensity profiles. It never enables illumination. The approved envelopes are objective ±5000 µm about the connection origin (intersected with native widget bounds), absolute AO ±1000 µm (intersected with its own bounds), and stack span ≤100 µm. Bounds from widgets are validation limits, not independently measured hardware limits.

## Match FOV integration

Since revision 1.0.6, this workspace is standalone testing only: use Launch Z Control.ps1. Match FOV has no Z-control or XY-tester button and never attaches to MATLAB. New acquisitions are inspected by deliberately refreshing the main viewer's FemtoAPI catalog. See `../fov_matching/README.md` for the independent recorded-data preview and `../fov_motion/README.md` for future modular adapters and offline bead calibration.

Reusable backend: `controller.MesController`. Run it from a worker, not the GUI thread. The intended sequence is `connect()` → `focus_relative(axis, delta)` → read-only `status()` until terminal, or `prepare_stack(start_fast_z_um, step_um, layers, average)` → inspect effective readback → `start_stack()` → `status()` → `verify_stack_result()`. Start requires the plan ID prepared by this client. `capture()` and `stop_owned()` use the same operation identity and audit path.

`wait()` is a convenience for supervised scripts; it polls only status, never repeats an action. GUI status polling runs in Python, not in a MATLAB timer or foreground loop. If a call/reply is lost, use status to reconcile; never replay the action. Do not edit/reload the dispatcher while an operation is outstanding. After a MES restart, old tokens/requests are invalid; inspect the previous audit and current native state before opening a fresh controller. Closing an idle window never quits MATLAB or disables its automation service.

No optical/encoder calibration or registration-quality thresholds were established with these dark mock images. Automatic specimen FOV alignment and illuminated acquisition remain disabled. These controls are reusable supervised building blocks, not proof of an autonomous closed-loop pipeline.

## Evidence, 2026-11-12

- COM attachment confirmed the existing R2020b Update 8 and MES 8.6.19116 instance. Native task state and geometry were read through public stored properties, with no private controller access.
- `copy_contract.json` proves independent stack/parameter/SmartParam/viewport/transformation/secondary-task/protocol handles. `copy_parameters.json` demonstrates that `isSizeFixed=false` preserves the other geometry variable, start distance offsets the secondary viewport along +Z, and copied-task changes leave the source unchanged.
- Objective +1/−1 µm and FastZ +1/−1 µm produced expected selected-axis/Sum response with the other axis unchanged. Native display settling is verified; independent physical encoder feedback is not.
- Initial stack unit **11,0,3** finished (3 planes, 2 µm, zMode=fast), but the first project evalAtEnd function lacked MES's expected return value. That error was acknowledged and the callback route removed. Read-only reconciliation preserved the result; acquisition was not repeated as recovery.
- A new callback-free stack unit **11,0,4** completed and was reconciled automatically from its pinned task. A later capture saved 400×400×2 double pixels and viewport: `runtime/operation_7ea7e0317be34ee0a7fbda3493a8842e/capture.mat`.
- Cancellation of operation **0484546b46b2444f94d463473eb56df4** produced **UserInterrupt**, unit **11,0,5**, and unchanged objective/AO readback. Its keep/discard prompt was resolved by the user with **keep**. The original 20 s client timeout was shorter than the dialog interaction; Stop now permits a longer wait without a retry.
- Full stack operation **737a624786b843c8a2aab3fbfac54eb8** completed as unit **11,0,6**, UUID **8580df50-2316-405c-b282-90f2042136d3**, zMode=fast, 21×400×400 per UG/UR channel, 5 µm spacing/100 µm span. The exact task returned Finished; objective stayed fixed. API raw exports/reloads passed. Report: `runtime/client_ee2e62fe27bf4e9f9406bd4b1ee6ca33/acceptance.json`. That export is a private copy, not a permanent native MESc save.

Development trial scripts are not launchers and must not be run casually: they perform their explicitly named hardware test once. Read the current authorization and skill before using them.

Only one local Z controller may own the connection at a time. The Python backend holds a project-local byte lock, released on idle window close or process exit. This lock is on a **project control file**, never on a native recording. Stop is marked attempted internally before dispatch, so another request cannot repeat it while the native prompt is unresolved.
