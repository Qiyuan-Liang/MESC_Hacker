# Current connection and control safety review

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

This is a review of the existing implementation, not a claim that unattended microscope operation is validated. No hardware commands were issued during this review. Image registration and microscope actuation are separate paths.

## Image analysis

Match FOV reads completed image data through the MESc processing API into private project caches. Registration then uses Python/NumPy/SciPy and those caches. The matching workspace neither attaches to MATLAB nor sends a position/capture/illumination command. It never opens the active native recording with external HDF5 handles. API transfers still consume MESc resources; cache reuse avoids repeating them during algorithm development.

The current pair has measured XY translation, not just Z: reference-to-stack row/column shift [-4.5135,+2.4982] pixels, equivalent to X +2.4784 µm and Y -4.4777 µm at the recorded pixel pitch. Independent UG, UR and central-crop estimates agree closely. On the same interior at sampled plane 16, mean channel ZNCC increases from 0.4470 without XY correction to 0.7115 after correction. See the private result folder's xy_effectiveness.json. These are image transforms; hardware XY movement and its sign/scale calibration are not implemented.

## Explicit Z control

Python writes one uniquely identified request beneath control_v5/runtime. A short-lived Windows PowerShell helper requires exactly one MATLAB process and obtains the existing R2020b COM object with GetActiveObject('Matlab.Application.9.9'). It does not create/start MATLAB. The existing session must have AutomationServer enabled. Execute runs a project-owned entry script/dispatcher; replies and intent/consumption markers are written only in the project.

The MATLAB dispatcher checks the token, request age, consumed marker, existing MES figure/task, native Stopped state, mock PMT status, fresh coordinates and approved/native widget bounds before an action. Focus edits call the inspected native valuefield wrapper for the explicit objective/AO axis. It sends the action once, then checks selected-axis, other-axis and Sum response. That is native display feedback, not an independently verified encoder/physical settling signal.

AO stacks use a separately copied native task. Parameter, viewport, transform, SmartParam, secondary-task and protocol independence was checked. Auto actuator switching and space-viewport realignment are disabled on the copy; FastZ, geometry, channels and constant device profiles are read back. The native source task is checked unchanged during configuration. Completion uses the owned task's fresh stored result and native Stopped, followed by exact-unit FemtoAPI validation. No evalAtEnd callback is used.

## What prevents overlap

- One outstanding command per Python controller and a project-file byte lock against multiple local control windows. This lock never touches a recording file.
- No action queue behind movement/acquisition, automatic action replay, automatic return, homing or zeroing. One deliberate GUI click may wait only for a read-only status request and is discarded if its baseline changes.
- Native state/coordinate checks and prepared-plan IDs reject stale positions/configuration. Restarted sessions invalidate old tokens.
- A timeout means uncertain outcome. It does not mean the action failed or stopped. Reconcile status/results; do not repeat the action. Stop is marked attempted before dispatch and targets only the pinned owned task.
- User envelopes remain intersected with native widget bounds: objective +/-5000 µm about the accepted origin; absolute AO +/-1000 µm; stack span <=100 µm. Current operation is supervised dark mock work, not illuminated specimen operation.

## Remaining shared-process effects and limitations

COM is not an isolation/safety sandbox: Execute can execute MATLAB statements with that session's privileges. Our client restricts its own commands, but this is not an OS-enforced capability boundary.

These commands run in the SAME MATLAB interpreter as MES. A Python worker keeps Python responsive; it does not give MES a separate interpreter. Commands can delay MES callbacks or wait behind native work/dialogs. There is no project MATLAB polling timer or permanent foreground loop, but the open Z window still requests periodic status. Close it when only image analysis is needed.

The current entry mechanism uses MATLAB run with absolute script paths. As documented by MathWorks, run temporarily changes the current folder to execute the script and normally restores it. Persistent path/startup files are unchanged, but temporary current-folder changes are an additional shared-state effect. Avoid treating this as a zero-interference interface. Z connection can also select the normal native stack tab; analysis alone does neither.

The Python lock does not exclude MES's native GUI, a physical handwheel, another vendor client or changes made directly in MATLAB. Fresh checks catch many changes but do not create an atomic hardware lock across all these actors. During a supervised programmatic action, leave native/manual controls alone.

Mock focus success is based on native readback. No independent encoder validation, collision sensing, physical laser-state interlock, optical axis/sign calibration or specimen-safety validation was established. PMT label checks and task shutter restrictions are software checks. Native widget bounds are not independently verified hardware travel limits.

Task cancellation can show MES's keep/discard prompt for an incomplete stack. The operator must answer it. A Python timeout cannot forcibly abort an in-progress MATLAB/native hardware command, and this Stop path is not an unattended emergency-stop mechanism.

Therefore, read-only cached matching is the default low-interference workflow. Z control remains a supervised prototype with validated mock paths; autonomous FOV correction stays disabled. Before unattended use, resolve the shared-folder/command-dispatch effects, authoritative physical feedback and axis calibration, complete readiness/illumination interlocks, and noninteractive task-scoped cancellation with the vendor-supported contracts.

MathWorks sources: [enableservice](https://www.mathworks.com/help/matlab/ref/enableservice.html), [Execute](https://www.mathworks.com/help/matlab/ref/execute.html), [run](https://www.mathworks.com/help/matlab/ref/run.html). Implementation: automation_call.ps1, controller.py and mes_control_dispatch.m in this folder.
