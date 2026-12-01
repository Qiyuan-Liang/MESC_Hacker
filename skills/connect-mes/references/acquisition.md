# Python acquisition plans, completion and storage

**Current implementation:** [v5 control](v5-control.md) now configures an independent task from Python and has verified a complete AO stack, exact task result and FemtoAPI pixels. Its maintained guide records the resolved setter/coordinate/copy contracts and native cancellation prompt. The earlier design/unknown-contract notes below are historical where that later evidence supersedes them; permanent native MESc save remains separate and unvalidated.

**Mandatory: Do not modify ANY existing MES program, code, or installation file.** All proposed components are project-owned. Do not mutate shared default tasks, replace native callbacks, change illumination/settings to overcome rejection, or write directly to a live .mesc file.

For the current working route, see [manual acquisition with Python readout](manual-acquisition.md): a real 21-plane mechanical stack has been read and exported successfully. The browser/reader are usable without the experimental acquisition bridge. Live Python parameter application and automated objective/capture sequencing remain separate, unvalidated work.

## Python must own the requested parameters

The intended GUI must let Python set a stack's explicit actuator (AO FastZ), center/start in a defined coordinate frame, step, plane count/span, averaging, image geometry, channel selection and destination. It must distinguish a preview, applying parameters, starting acquisition, stopping, and saving. The current prototype does not implement this end to end; filling fields manually is not the final workflow.

`scripts/stack_plan.py` implements **offline geometry only**. For example, using a hypothetical fresh FastZ display of 1 um:

```powershell
# Mandatory: Do not modify ANY existing MES program/code/installation file.
python 'C:\codes_softwares\MESC Hacker _v1.0\skills\connect-mes\scripts\stack_plan.py' --axis ao --center-um 1 --span-um 100 --step-um 5 --average 3 --channel UG --gui-min-um -1000 --gui-max-um 1000
```

This produces 21 inclusive planes from -49 to +51 um **in absolute FastZ device coordinates**, with `dispatchAllowed=false`. It does not claim that native `vfStartDistance` or `setStartDistance` uses those coordinates. The planner rejects nonintegral span/step, invalid numbers and out-of-bounds endpoints; it does not clip/round a requested scan into a different one. Channels/average are requested metadata, not applied illumination changes. GUI bounds can be supplied for offline checking but must be freshly obtained before any future dispatch.

The plan schema is an internal proposal. No existing bridge consumes it. Mechanical stack geometry can be previewed with an explicit objective origin/bounds, but **mechanical stack acquisition is not authorized** by the user's AO mock test. The span cap remains 100 um for these previews.

## Applying a plan safely (design; not implemented)

1. Attach through a validated nonblocking connection. Verify existing MES identity, correct AO scanner, authoritative idle/task state, no other bridge, fresh objective/FastZ/Sum and no-specimen/mock illumination conditions. PMT OFF alone does not verify laser/shutter state. Do not enable any of them.
2. Capture immutable requested parameters and a configuration revision. Preview endpoint coordinates in both user/device and native task frames once the transform is established. Do not infer native start coordinates from GUI labels. In the latest screenshot native start equals objective alone, not FastZ or Sum.
3. Installed AOZStackTask/ZStackParams signatures are now established by the user's passive report (see below). Mode values, isSizeFixed behavior, start-distance interpretation, routing and copy independence remain unresolved. Do not supply guessed arguments.
4. Prefer a project-owned copy of `DefaultAO.instance().zStackTask` once it is established that copying/setting does not modify the live shared task or its shared parameter objects. Retain its default channel/illumination settings; do not assign channels/shutters as an incidental part of geometry configuration. Do not call saveUserSettings. If an independent safe copy is not possible, stop and resolve the vendor-supported configuration route.
5. Apply the verified setters to this copy, explicitly choosing FastZ and disabling any automatic actuator-selection behavior **only through a verified task-level interface**. Never guess a mode number/string or call an unverified method because its name sounds right. The installed task has enableAutoZMode/disableAutoZMode method names; semantics require verification.
6. Read back the task's effective mode, step, layer count, start/end coordinates, viewport, average, retained channels and relevant device settings through established getters. Recompute span and all bounds. Verify objective will remain stationary and no hidden per-plane device values, secondary tasks, laser profiles or automatic mode switching can move it or enable illumination. Stop if any of these remain unknown.
7. Python shows the accepted plan and enables a separate Start action only when all checks match. A parameter change invalidates start permission. Dispatch once, record acceptance, then observe task-scoped completion. Never use a global grey Start button as the sole busy/readiness oracle.
8. Verify exact resulting unit, plane count, Z coordinates and channels against the accepted plan. For the first supervised mock, verify objective unchanged and FastZ response using native readback; physical calibration remains a separate requirement. Do not issue an automatic return move unless that behavior is explicitly planned/authorized and its outcome can be verified.

This sequence is the implementation plan for Python-driven stack settings; steps 3-6 still require native behavior/ownership contracts beyond method signatures. The skill intentionally provides no guessed runnable setter sequence.

## Installed contracts established by the new report

Source: `runtime/task_contracts_29d8bc98-def6-4e78-a38e-708429505cef/contracts.json`, successfully generated in R2020b by the user. All methods below are AOZStackTask instance methods unless noted.

| Method | Explicit arguments after the object | Output |
| --- | --- | --- |
| setStepSize | newStepSize, isSizeFixed | none |
| setLayerNumber | newLayerNumber, isSizeFixed | none |
| setStartDistance | newDistance | none |
| getStartDistance | none | distance |
| setZMode | zMode | none |
| setAverage | newAverage | none |
| disableAutoZMode / enableAutoZMode | none | none |
| start | none | success |
| stop (inherited TaskIF) | none | none |
| setDeviceValuesStart / Interm / Stop | newValues | none |

The first report did not record method Access; the subsequent stack-state report confirms that setZMode, setStepSize, setLayerNumber, setStartDistance, getStartDistance, setAverage, disableAutoZMode and start are public. `copy` is inherited from matlab.mixin.Copyable; AOZStackTask **overrides protected copyElement**. ZStackParams also overrides copyElement. This provides a copy extension point, not evidence of deep independence or lack of listeners/device side effects. Do not test independence by mutating the live default task or by constructing a new hardware owner.

Actual parameter class: **ZStackParams**. AOZStackParams did not resolve. Its nondependent stored fields include firstLayer, intermDistance, stepSize, layerNumber, mode and deviceValuesStart/Interm/Stop. Its stackSize is dependent: reading it can execute a getter. Recompute span from known numeric step and plane count instead of invoking it during passive inspection. Nondependent alone does not rule out a custom getter; the stack-state helper checks GetMethod, GetObservable, GetAccess and subsref before reading stored fields. The metadata indicates these ZStackParams fields satisfy the field guard, but no live instance was reached/read.

Installed `main/Tasks/ZStackModes.p` has enum members **Slow** and **Fast**. ZStoreStates has **Started** and **Stopped**. Names are now known; do not invent numeric enum values. The active GUI-to-task mode map was not read. `scripts/inspect_mes_stack_state.m` successfully ran once, without instance(), copy(), setters, start/stop or callbacks. Unknown objects/unsafe properties remained opaque, including the non-public controller that blocked traversal to actual task state.

## Actual snapshot at 14:36:24

Source: `runtime/stack_state_b4a80de6-694e-4506-b86f-eff6eca96672/stack_state.json`.

| Observation | Value |
| --- | --- |
| Selected native stack mode | **Z-stack (mechanical)**; FastZ-stack unselected |
| Objective display | -12963.3 um |
| FastZ display | 0 um |
| Sum display | -12963.3 um |
| Step / layers / span | 5 um / 21 / 100 um, mutually consistent |
| Native Start distance display | -12962.3 um |
| Parameter fields / Start button | Enabled at capture time |
| PMT information label | PMT is OFF; laser/shutter state not established |
| Private task traversal | Skipped: GUI controller not public |

The retained start value differs from the current Sum by 1 um. This does not establish the native start coordinate convention. No AO stack may be dispatched from the selected mechanical route. Native enabled state does not establish acquisition permission or resolve the earlier suspected freeze.

`scripts/review_stack_snapshot.py` extracts these observations offline, filters duplicate spinner tags by Style=edit, rejects ambiguity/bad geometry, and always reports stackStartPermitted=false. It is a report reviewer, not a live interlock or connection.

The copied-task route is blocked on ownership/coordinate semantics; further identical snapshots cannot cross private access. A reasonable alternative is normal native GUI parameter configuration through the actual legacy widgets, which delegates size/step/count coupling to MES. Older GUI reports show valuefield edit wrappers and a radiolist wrapper, but this parameter route has not been validated. Verify actual stored widget classes/bound callbacks, current enabled state and fresh readback before implementing it; no eval of arbitrary callback strings, private controller access or forced Enable changes. Establish first whether selecting FastZ-stack alone causes native controls to become disabled, without invoking Start/Store/Capture.

The manual adds two constraints that the planner must eventually handle: section 5.8.1, printed page 180 (PDF page 186, one-based), describes start distance relative to the current viewport, and size/step/count as coupled controls. Section 5.8, printed pages 178-179, says a tilted stack advances along the viewport normal rather than global Z. These are documented semantics, not a verified transform for this runtime's vfStartDistance/getStartDistance/firstLayer. Until the transform and orientation are established, offline FastZ endpoints must not be passed directly to setStartDistance. A future simple axial test needs a verified axis-aligned viewport; do not silently change orientation.

Saving signatures also improved: static FemtoAPIManager.storeBackgroundImage(image, metaData, isBessel) returns result, while storeImage and storeVolume still take varargin with unspecified conventions. Static getZStackParams(mUnitHandle) returns zStackParams. These signatures do not yet prove successful storage, output schemas or correct result association.

## Single frame and stack start routes

Manual section 13.1.2.1 documents a copied raster task, a Viewport, average, evalAtEnd, and `startCapture()`:

```matlab
% Mandatory: Do not modify ANY existing MES program/code/installation file.
% DOCUMENTED EXAMPLE ONLY: not a validated project acquisition routine.
task = DefaultAO.instance().rasterScanTask.copy();
% Configure a verified independent task, attach project-owned result callback.
% task.evalAtEnd = {@projectResultCallback};
% accepted = task.startCapture();
```

The manual's Viewport constructor is `Viewport(x,y,z,width,height,alpha,beta,gamma,nx,ny)` with micrometres and radians. Axis conventions and applicable focusing controls still need local verification. Section 13.1.2.2 documents a copied zStackTask with `start()` and a result callback; its examples do not establish this user's AO route or start-distance convention.

An alternative **tested dispatch** was the existing visible `btnCapture` callback `@(varargin)obj.btnCapture_Callback(varargin{:})` from ZStackStartPanelGUI.p or FullFrameStartPanelGUI.p, invoked once as `feval(cb,button,[])` after validation. It returned and MES printed Measurement starts; user reported success. This is not yet an automation-ready frame-result contract.

Native stack start is `btnStartStop`, text `Start Z-stack`, callback `@(varargin)obj.btnStartStop_Callback(varargin{:})` in ZStackStartPanelGUI.p. It has **not** produced a verified completed AO stack in these tests. Do not bypass disabled Start or substitute a mechanical stack.

The old mock fixture is retained for historical evidence. Its corrected read-only field selection does not repair its unverified AO anchor assumption or validate it as a stack controller. Its Store start/stack actions now reject before callbacks while those contracts are unresolved. Do not use them as the future parameter API.

## Completion and cancellation

Separate `accepted` from `completed`. The installed `TaskResult` exposes `name`, `mUnitHandle`, `backgroundPoolElement`, **`stopReason`**. Do not use `endState` from a mismatched example. Inspect the version's success/cancel/error stopReason values before interpreting them.

Use a callback on the **project-owned task**, carrying the request ID; never overwrite the active native task's callback. Extract result identity, dimensions/channels and associated viewport/Z metadata. A capture may produce `backgroundPoolElement.image`; a recorded stack may produce `mUnitHandle`. Verify which applies; do not take a random latest background image or current unit. On timeout, reconcile task state and result before any next acquisition. Cancellation must target this task using a validated stop contract, then wait for its terminal result; no global stop of unrelated tasks.

## Store versus save

There are three separate operations:

| Operation | Evidence needed |
| --- | --- |
| Acquire frame/volume | Task-scoped terminal success, dimensions, Z positions, channels and image identity |
| Store in MESc's in-memory file/session | Unique new unit handle linked to this request, metadata and readable pixels |
| Save to disk / export TIFF | Explicit file handle/path, async terminal success, file presence and independently readable intended data |

Manual section 13.1.2.4 documents `liveWindowManager('getAll')` then `liveWindow('storeImage', hLiveWindow)`. Do not select the first window arbitrarily; identify the correct source image/request. Capture is not automatically equivalent to this Store operation, recording or disk persistence.

`FemtoAPIManager` has storeImage/storeVolume methods on this installation, but their varargin contracts and result association remain unverified. Do not guess their arguments. Native manual stack acquisition has produced a readable existing unit; the reader does not need to invoke those storage methods to access it.

Atlas's Python processing wrapper exposes the following calls through the MESc processing service (previously identified as `ws://localhost:8888`; recheck the actual local connection):

| Wrapper | Purpose and caveat |
| --- | --- |
| `getCurrentSession(ws)` | Obtain current session handle; not a unique result correlation by itself |
| `getUnitMetadata(ws, handle, JsonItemName)` | Read unit/viewports/AO and other metadata supported by this version |
| `readRawChannelDataToClientsBlob(ws, handle, fromDims, countDims, filePath=None)` | Binary data to client or selected file; verify dimensions, channel handle and raw type first |
| `saveFileAsync(ws, handle='')` | Save selected file; always specify a resolved file handle in automation |
| `saveFileAsAsync(ws, filePath, handle='', overwrite='false')` | Save As; explicit unique destination, no overwrite |
| `getStatus(ws, sCommandID=None)` | Documented async status; wrapper labels command-ID use “not tested”; establish actual reply schema locally |
| `tiffExport(...)` | Export image/volume; public wrapper conditionally defines this function for a newer femtoapi version, with an additional compatibility caveat; verify installed signature and raw/LUT, channels, range and compression options |

Wrappers return parsed JSON for save/status but the local operation-ID and terminal-state fields are **not established**. Preserve raw replies, discover the actual schema and correlate status by returned operation ID; do not invent `success`/`completed` keys. The wrapper constructs JavaScript strings; validate/escape paths rather than concatenate arbitrary text. Never use an empty handle when several files can be open. Avoid deprecated `getProcessingState` as a new integration contract.

File/session/unit handles and channel handles are distinct. Resolve channel indices, dimension order and raw-data scale/offset from metadata. The older readRawChannelData route can leave data server-side; ToClientsBlob is a client-transfer candidate for the compiled wrapper only. The working simple text WebSocket reader uses readRawChannelDataJSON because attachments/blob commands are unsupported on that endpoint. An accepted save call is not a completed save. Do not open an in-progress .mesc with h5py and write it; use MESc operations, then read an independently saved/closed artifact for verification.

## Other utilities useful for FOV alignment

- Read unit viewport, pixel size, Z coordinates and calibration alongside every image. Keep one explicit transform from image pixels to physical micrometres and actuator coordinates.
- `PointTools.getPoints` returns absolute-coordinate point data according to the manual; inspect installed signatures. Points, analysis masks and acquisition scan patterns are different objects. Do not upload Suite2P masks as hardware scan patterns.
- BreakView measurements may require measurementROIMaps and ReferenceViewport to reconstruct data coordinates. Validate the mapping before registration or ROI targeting.
- Keep registration/quality metrics offline: XY shift/rotation, axial plane scoring, confidence and residual checks. Reject a low-confidence fit; never expand the search or motion limits silently.
- Preserve an audit manifest linking requested plan, accepted plan, pre/post readback, task result, unit/channel IDs, file destination and registration result. No specimen/illumination assumption should be stored as an eternal default.
