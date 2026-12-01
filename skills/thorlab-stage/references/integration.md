# Main-application integration contract

**Mandatory: Do not modify ANY existing MES program, code, or installation file.** Implement only inside the independent MESC Hacker project copy. Include this rule in generated implementation/deployment plans and source headers. This document defines a separate stage module; it never changes MES, MATLAB, Thorlabs installations, persistent paths or vendor callbacks.

## Backend reuse and lifecycle

The bundled `scripts/controller.py` is the verified backend snapshot. It exposes:

| Operation | Behavior |
| --- | --- |
| Controller() | Load installed DLL, define explicit ctypes signatures, prepare project-local audit; no movement |
| devices() | SDK enumeration only; returns serial/port/descriptor dictionaries |
| connect(device) | Re-enumerate/pin identity, acquire project mutex, resolve absent DOS mapping if necessary, Open, read firmware/stage state, capture software travel origins |
| snapshot() | Read both verified connected channels, 1 and 2 |
| move(slot, delta_um) | Preflight, convert/bound target, audit, single dispatch, poll completion, cross-channel verification |
| cancel.set() | Ask the ongoing move loop to dispatch one task-scoped MoveStop between native calls |
| close() | Close port and remove only this owner's temporary alias; never move/home/zero |

Importing the module does not connect. Its top-level `winreg` import makes this a Windows-specific backend. Loading the DLL happens in `Controller.__init__`, so run that on the worker too if startup responsiveness matters. The snapshot supports two connected PLS channels, not arbitrary stage inventories. Use one instance, one serialized worker and the existing local named mutex plus OS port exclusivity. Do not instantiate the controller in every status refresh. Avoid a parallel raw serial client.

Use explicit Connect/Disconnect in the first integration. If later designing automatic attachment, attachment may enumerate/read only and must never imply movement. The previous standalone Qt GUI is a reference for worker lifecycle and busy-click rejection, not a requirement to embed another application window. A future integrated implementation should replace the separate owner, not run both.

Adapt the backend's SDK/runtime locations as explicit application configuration while keeping logs in the project. Packaging this skill does not install the vendor SDK or make an executable distributable. Do not ship or run a vendor example wholesale: those examples change settings and initiate unrelated motion.

## Motion checks to preserve

For each deliberate authorized action:

1. Pin the explicit channel and capture fresh state on both channels. Verify stage identity matches the connection, PNP=0, motor already enabled, connected status and no busy/limit state. Do not enable a motor to pass the check.
2. Reject NaN/Inf/zero steps and magnitudes over 10 um. Convert delta um to nm, use `ConvertnmToEncoder`, then add returned signed delta counts to the fresh current counts. Do not pass micrometers into MoveAbsolute directly. Check nonzero conversion, expected sign and quantized displacement.
3. Intersect reported native stage bounds, any enabled CW/CCW software limits and the +/-100 um software test window measured from connection positions. Reject unknown/inconsistent limit state; do not write or widen native limits. Establish larger travel scope separately if later needed. Reconnection must not be used to evade an agreed operating envelope.
4. Write the request UUID, channel, requested delta, quantized target and both baselines to the audit before dispatch. Send MoveAbsolute exactly once. Suppress additional clicks while the action or a read is running; discard rather than accumulate intents.
5. Poll only GetMotStatus for the selected channel during the move. In this installed contract, `0x100` means connected and `0x2F0` masks moving/jogging/homing; `0xF` contains limit flags. Completion in the current tester requires three stationary observations at target within one count. The high status bit in `0x80000100` is preserved without an invented meaning.
6. Read both channels again and verify the other channel did not change. A successful SDK call alone is acceptance, not completion, and a controller position is not independent metrology.
7. Latch errors/timeouts/uncertain acknowledgement. Preserve the pending intent and fault; allow read-only inspection, but no movement retry, automatic return, silent rollback or reconnect replay. A new instance does not settle an old uncertain request. Reconcile physical/controller state explicitly before resuming.

The completion loop currently has a 15-second deadline between native calls, not a hard wall-clock deadline around a blocked DLL. The unused-channel read previously blocked; avoid empty-channel detail queries. Software cancellation uses an event serviced between calls; Stop is sent once and a latched fault follows. No emergency-stop latency or unattended cancellation guarantee has been validated. Keep a native/physical stop available for supervised use; do not run concurrent DLL Stop calls on another thread as an unverified workaround.

## Controller evidence and accuracy limits

Two +1 um requests each converted to +4 counts at the SDK scale of 211.62635803222656 nm/count: +0.8465054321289063 um reported per request. Channel 1 changed 16199 to 16203; channel 2 changed 28413 to 28417. During each move the other channel was unchanged. The GUI later sent -1 um on channel 1, which returned to 16199 counts; channel 2 remained at 28417. Later operator jogs are distinct audit entries.

Reported native range was 0 to 149022 counts on both channels; existing software limits were disabled. This is controller metadata, not proof of a collision-free physical envelope. Keep integer counts and requested/quantized/reported units in the UI/audit. Do not label these requests as precisely 1 um physical motion.

Acceptance evidence lives in the project `stage_xy/VALIDATION.json`, with backend audit `20261113_100937_f68f0809e0b0434997e2d57085c397c0.jsonl` and GUI audit `20261113_101243_98bf11ec651749eb8143caf5a2895641.jsonl`. Logs are not bundled because they contain operator-session state and are not needed to reuse the method. Fourteen offline tests verify bounds and no resend after lost acknowledgement. Existing app regression was 128 passed/6 skipped; 45 original source files hash-matched. These historical checks do not validate a newly integrated implementation.

## FOV boundary and implementation plan

**Do not modify ANY existing MES program, code, or installation file.** First implement/import the stage module offline with fake native calls, then verify read-only identity/state and busy/close behavior, then carry out only the specifically authorized small supervised jogs with cross-channel readback. Preserve project-local audit storage, one owner and no replay in each phase.

Keep channels explicit until physical X/Y mapping and direction are established. The image match returns image-coordinate translations; it does not directly return actuator commands. Keep `hardwareCommandAllowed=false` and `pipelineReady=false`. Automatic FOV actuation needs a measured image-to-stage transform (axis assignment, signs, units, possible rotation/coupling), travel/collision envelope, registration quality thresholds, backlash/settling and failure/cancellation validation, followed by explicit correction authorization. Never apply MES Z limits to XY or couple movement to acquisition/illumination as a connection test.
