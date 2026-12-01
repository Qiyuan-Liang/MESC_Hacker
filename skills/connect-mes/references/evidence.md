# Evidence and failures, 2026-11-12

**Mandatory: Do not modify ANY existing MES program, code, or installation file.** Reports and tools referenced here belong to this project. Paths below are relative to the project root unless absolute. This file supersedes optimistic instructions in older prototype notes.

## Latest verified control route

Revision 1.0.5 adds a separate supervised Thorlabs MCM301 stage tester, launched explicitly from Match FOV. Read [its connection evidence and operating bounds](../../../stage_xy/README.md) before stage work. COM12 identity, official SDK List-before-Open/COM-name arguments, two connected PLS channels, small positive backend jogs and a negative GUI jog are verified at controller-readback level. No MES commands/files or persistent driver changes were involved. The user confirmed stage clearance for that session and then used the GUI. Physical XY assignment, optical calibration and automatic image-based correction remain unvalidated; registration still has hardwareCommandAllowed=false.

The later MESC Hacker 1.0.3 v5 controller supersedes the earlier unresolved control status below. See [v5 control](v5-control.md) and [its evidence guide](../../../control_v5/README.md): existing-session COM, explicit objective/AO focus in both directions, independently configured copied tasks, callback-free pinned task results, capture MAT export, completed 100 um AO stack **11,0,6** (zMode=fast), exact-unit metadata/raw-array verification and supervised UserInterrupt cancellation are tested. No existing MES files were modified. Cancellation can open a native keep/discard prompt. Optical calibration, unattended recovery, illuminated acquisition and automatic registration remain unvalidated. Earlier failures below remain historical evidence, not instructions to repeat them.

## Environment and sources

- User's MES: v8.6.19116, mes8_6-trunk, installed at `C:\MES\MES8_released`; MATLAB 9.9.0.2037887 (R2020b Update 8). Most vendor implementation is protected .p, so names/signatures do not reveal semantics.
- MESc version previously observed: 4.6.2.14386. Recheck after restart; do not infer acquisition capability from a processing API connection.
- `References/MES 8.6 ATLAS Software manual_v06.pdf`, especially sections 13.1.2.1 (raster acquisition), 13.1.2.2 (stack), 13.1.2.4 (store Live image). These are documented examples, not all validated here.
- `matlab/mes_z_interface_details.json`: passive class metadata, including method signatures, device/limit classes and Task_SM. No hardware position/limit reads.
- `matlab/mes_focusing_gui_report.json`: GUI controls/callbacks, including parent visibility. Widget Min/Max are not hardware limits.
- `runtime/94b11ffd0a6d472aa1cd64e8533179d4/result_8bdb9ee6b1f64c23a35485777e2f8f2c.json`: installed class method/property names including AOZStackTask and TaskResult.
- `runtime/task_contracts_29d8bc98-def6-4e78-a38e-708429505cef/contracts.json`: user successfully ran the passive task-contract helper. Confirms signatures and ZStackParams (not AOZStackParams), plus an AOZStackTask copyElement override. No task/device construction, live property reads, callbacks or hardware commands. See acquisition.md for the exact setter signatures and unresolved semantics.
- `runtime/stack_state_b4a80de6-694e-4506-b86f-eff6eca96672/stack_state.json`: user successfully ran the one-shot GUI/stored-state snapshot at 14:36:24. Reveals Slow/Fast enum names and public task setter access. Actual active task fields were NOT read: backing GUI controller GetAccess was non-public. Captured native selection was mechanical Z-stack, not FastZ-stack. Disabled UI is no longer present in this particular snapshot; responsiveness/task readiness are still not established by enabled controls alone.
- User confirmed fields stay editable after selecting FastZ focusing. A manual acquisition log in `C:\Users\measurement\.codex\attachments\0e6eda84-5a2f-4751-a212-70c3d24f794b\Pasted text.txt` contains 21 measurement-start messages without terminal status. The resulting identified recording is described below; no acquisition was initiated by this reader.
- `runtime/mesc_export_89a512c483824f6abf1367cca9c6d8b3/manifest.json`: real read-only export of unit 11,0,1, UUID 8046e5df-a39c-467b-87bd-8f3a55e08508. Two raw uint16 channels (UG/UR), each 21 x 400 x 400, 5 um Z spacing, 100 um span. Metadata says zMode=slow and not being recorded. Row/column checks, UUID/dimensions/inactive-state checks and array reloads passed. Source permanent MESc save and task stopReason were not verified.
- [Femtonics Atlas Python wrapper](https://github.com/Femtonics/FemtoAPI/blob/Atlas/Python/APIFunctions.py): processing/file operations. A local read-only download used during inspection was `%TEMP%\FemtoAPI_Atlas_APIFunctions.py`; this temporary cache is not a durable dependency. Resolve the installed server/version before using wrappers. Main-branch acquisition examples are not proof of Atlas support.

## Capability status

| Capability | Actual evidence | Limit |
| --- | --- | --- |
| Objective +20 um | `matlab/objective_native_step_trial.json`: -6252.9 to -6232.9; FastZ unchanged | Native display response, physical motion unverified |
| Python objective jog | User logs and prototype runtime reports: repeated explicit +1/-1 steps succeeded | Prototype connection later regressed; not a production bridge |
| FastZ +1 um | `runtime/mock_b0ce98c3-5d56-413d-97e5-72b85b5d2fdf/result.json`; user confirmed change; Sum responded; objective unchanged | One-shot native route, not full integrated GUI validation |
| Single Capture | `runtime/mock_5e610e9d-8f35-46b7-8118-9ef5f26489a5/result.json`, MES printed Measurement starts; user reported success | Completion callback, exact image identity, storing and saving not independently checked |
| AO stack | Initial test rejected mechanical mode; later tests failed reading disabled fields | No verified completed AO stack |
| Python stack parameter application | Offline geometry planner only | No validated live setter/coordinate/route contract |
| Installed stack setter signatures | New passive task-contract report, successfully collected in MES | setStepSize/setLayerNumber take isSizeFixed; signatures do not establish its meaning or allow a guessed value |
| Stack mode enums / public methods | Stack-state snapshot: ZStackModes.Slow and .Fast; setter methods public | Active task mode binding/semantics and copy independence remain unverified |
| MESc save / TIFF export | Public Atlas wrapper exposes calls | Not exercised end to end on this installation |
| Manual stack -> Python data access | Verified metadata + pixels from unit 11,0,1 over simple text WebSocket; both channel exports reloaded | Mechanical slow Z mode; permanent MESc save, task stop reason and absolute physical Z remain unverified |
| Python recording browser | Opened exported stack and refreshed live unit inventory successfully via GUI | Read-only; does not acquire/move/save the source MESc |
| Hardware limits / encoder feedback | GUI and class metadata inspected | Hardware bounds and readback semantics remain unverified |

## Failures to avoid repeating

1. **Timer lifecycle:** native actions were followed by loss of a polling timer; deleting the running timer inside StopFcn caused R2020b `timer/timercb` empty-object errors. Cause of the original native stop is unknown. Project lifecycle smoke tests later passed for stop-inside-tick, external stop and natural completion, without hardware commands. Never patch vendor timer code or stop/delete all MATLAB timers.
2. **Foreground runner:** yielded `pause`/`drawnow` allowed repeated moves, but occupied the MATLAB command window. Latest v4 run had grey controls and no jogs. It replied to probe/disarm, so the log does not prove MATLAB deadlocked. MES responsiveness and task readiness remain unresolved; do not repeat this architecture as the default connection.
3. **False idle heuristic:** v4 `idleUi=false` requires both Capture and Start buttons enabled. Disabled Start does not establish acquisition-in-progress. This check blocked all axes too broadly. Do not simply bypass it: replace it with a verified task/state contract and operation-specific readiness.
4. **Axis selection:** latest probe had `objectiveModeSelected=false`, matching native FastZ selection. An objective request must not accidentally execute the selected AO route. Keep explicit per-axis routing.
5. **Disabled parameter reads:** `test_mes_mock_actions.m` originally required all read controls enabled. Disabled edit controls can still be read. Tags such as vfStepSize also identify spinner buttons; filter Style=edit and effective parent visibility. Never set Enable=on to force native permission.
6. **Store start ambiguity:** newest failure `runtime/mock_3662fe57-96c6-4d9d-99a2-65cb5c73f028/result.json` was reading vfStartDistance; check configurationCallbackAttempted before concluding no callback ran. The screenshot's start -12963.3 equals objective alone, while FastZ=1 and Sum=-12962.3. Earlier assumption that start must equal AO or Sum is unvalidated. Do not create a reusable AO anchor from this test.
7. **No stack start:** `runtime/mock_817d4975-10d0-4f20-b620-d8e43893a4fd/result.json` rejected vfStepSize reading; the shown 5 um / 21 planes / 100 um does not establish a started or completed stack.
8. **Windows sharing violation:** replacing a heartbeat while Python held it open produced “file ... used by another process.” This was not a timeout warning. Immutable request/heartbeat/result files fixed that transport issue; it does not prove native readiness or callback safety.
9. **Runtime compatibility:** bundled Python 3.12 cannot use the installed R2020b Engine package, which lists Python 2.7/3.6/3.7/3.8. Do not attempt a pip upgrade of the microscope's installed MATLAB engine as a shortcut.
10. **Private controller boundary:** the stack snapshot's guarded traversal stopped at the non-public controller field. It did not obtain task.firstLayer, deviceValues, autoZModeEnabled or the active ZStackParams. Do not call this a successful internal-task snapshot, read private members through a bypass, or request the same passive script repeatedly to unlock them. Consider normal native GUI configuration as an alternative to copied-task scripting, with exact widget contracts and verified readback.
11. **Computer Use window selection:** fresh window selection and one recovery retry failed with `window id 5508774 no longer belongs to Mathworks.MATLAB.MATLAB.R2020b; current owner is Mathworks.MATLAB.MATLAB.R2020b`. No clicks/keystrokes were sent. This is a Computer Use ownership failure, not evidence that MES froze. Stop retries rather than inventing a process/window binding.
12. **Two FemtoAPI transports:** compiled PyFemtoAPI supports binary blob messages; the documented simple /websocket endpoint does not. The working Python 3.12 reader uses readRawChannelDataJSON slabs and a project-local websocket-client wheel. Do not send ToClientsBlob/attachments through this simple endpoint. getCurrentSession returns a bare comma-separated handle on this installation, not JSON; accept it only in that specific reply context.

## Gates before automatic FOV use

Resolve all of: nonblocking connection and clean detach; authoritative task state; per-axis native bounds and physical calibration; AO stack mode value, start coordinates and copied-task ownership; parameter readback; task-scoped completion/cancellation; unique image/unit identification; disk save completion; and no replay after failures/reconnect. Only then validate a bounded image-registration loop. Keep illumination controls outside automatic configuration until separately authorized.
