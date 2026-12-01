# Connection and recovery

**Mandatory: Do not modify ANY existing MES program, code, or installation file.** A bridge must be a separate project component in the already running MES MATLAB process. Never launch a second MES, connect directly to AO electronics, replace callbacks or change startup/path files.

## Responding to a suspected freeze

When the operator says they are relaunching MES, stop sending requests. Do not attach a new controller, replay old commands, or return to a remembered Z. Preserve logs. The user can use the native stop/recovery procedure; if a project foreground loop is still running, its documented Disconnect or MATLAB Ctrl+C is the scoped escape. Do not use broad timer deletion, kill MATLAB or stop arbitrary acquisition on the user's behalf.

After relaunch, establish a fresh runtime identity and fresh observations of displayed objective, FastZ, Sum, selected focus/stack mode, running tasks and mock conditions. Invalidate old handles, arming tokens, pending writes and coordinate anchors. An outstanding attempted request stays uncertain until reconciled; no old mailbox is consumed by the new session.

Latest failure was not established as a timeout or hardware freeze: probe/disarm returned, objective selection differed from requested route, and the bridge inferred idle from disabled buttons. Task-state evidence is needed to distinguish native busy state, invalid configuration, mode restrictions and event-loop interference. Do not infer laser state from the PMT OFF label alone.

## Why sessions existed

The original file-mailbox sessions provided unique request namespaces, sequence numbers, an origin for the objective software travel window, audit records, expiry and protection from stale-file replay. Those are useful safety properties. A new directory and manual startup for every trial were prototype implementation choices, not a fundamental MES requirement.

A smoother connection should require one deliberate attach after MES starts, automatically prepare transport identity, show fresh readback, and remain disarmed until the operation is accepted. Subsequent steps, axis changes and stack configuration can use the same live connection. Reconnect creates a new identity and reconciles uncertain outcomes without resending actions. Arming and inactivity policy can remain separate from attachment.

## Candidate replacement connection (unimplemented)

**Superseded for current mock control:** [v5 control](v5-control.md) now uses the existing R2020b Windows AutomationServer successfully, without a MATLAB polling loop or compatible-Python sidecar. The Engine discussion below is an alternative design history, not the current launch procedure. Do not start v4.

For reading existing recordings, a replacement already works: the read-only Python `femtoapi_reader.py` and `mes_recording_browser.py` connect to MESc's documented simple text endpoint at ws://127.0.0.1:8888/websocket. This connection uses no MATLAB bridge/Engine, no persistent session startup and no microscope commands. See manual-acquisition.md. The remaining discussion below concerns **acquisition/device control**, not the working data reader.

Prefer a verified vendor acquisition interface if this Atlas installation actually supports the required task controls. The presence of `FemtoAPIAcquisition.setAxisPosition` etc. in a class is insufficient: this installation also exposes galvo/resonant APIs that do not prove AO task support. Inspect signatures/capabilities without sending control commands.

Otherwise evaluate MATLAB Engine **attaching by explicit shared name** to this existing MES process, with a separately compatible Python runtime. GUI connection lifecycle must not be a long MATLAB foreground polling loop. One small project function per request should return promptly; an asynchronous native task can finish through a project-owned callback that only reports results. Validate responsiveness and detach behavior before motion.

- R2020b's installed Engine setup lists Python 2.7, 3.6, 3.7, 3.8; current project GUI runtime is 3.12. A compatible sidecar environment would be a separate project dependency, not a change to MES. Do not install it or start a shared engine as part of passive diagnosis.
- Sharing the already running engine, if selected and authorized, is an explicit runtime operation in that MATLAB session. No startup edits.
- Discover named sessions first. Never call `start_matlab`, launch MATLAB if discovery is empty, or use an unnamed connection that could create a new MATLAB process. Confirm the attached process is the existing MES before any operation.
- Confirm safe disconnect semantics. Do not call MATLAB exit/quit, destroy singletons or close the microscope as a side effect of closing Python.
- See [MathWorks existing-session connection documentation](https://www.mathworks.com/help/matlab/matlab_external/connect-python-to-running-matlab-session.html); use documentation matching R2020b for installation/runtime details.

An Engine connection alone does not validate MES setters, ownership, callbacks or acquisition state. Stop evaluation if it cannot coexist safely with MES.

## If retaining file transport for experiments

Keep one outstanding command, immutable uniquely named requests/replies/heartbeats, fresh session and sequence checks, short request expiry, explicit axis/configuration identity, a durable attempt record before native dispatch, and a terminal result. Use bounded file-I/O retry only before/after dispatch; **never retry the native action**. Existing `mailbox_io.py` contains immutable publication helpers. Failure to receive a reply must disarm locally and enter reconciliation, not falsely report a failed motion as no motion.

Do not revive the foreground runner simply because immutable publication tests pass. Its unresolved native integration is independent of the file-lock fix.
