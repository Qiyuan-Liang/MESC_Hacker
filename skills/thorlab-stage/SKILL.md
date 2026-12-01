---
name: thorlab-stage
description: Connect, diagnose and integrate the verified Thorlabs MCM301 USB XY stage controller into a Python application using the installed official SDK. Use for this project's supervised channel jogs and stage-module implementation; image-registration offsets require separate optical calibration before actuator use.
---

# Thorlabs MCM301 XY stage

Current user constraint (2026-11-16): COM6/COM7 belong to the lasers and must stay
intact. Thorlabs is explicitly COM12 (MCM301 serialTP03852161-698754). Do not open,
probe, reconfigure or remap a laser port, or automatically repair another COM
assignment. Stop if discovery disagrees with COM12. Read
[port audit/protection](../../stage_xy/PORT_PROTECTION.md). This current user
instruction overrides older generic port-discovery advice below.

**Mandatory: Do not modify ANY existing MES program, code, or installation file.** Keep all new code, task instructions, plans, logs and deployment artifacts in the MESC Hacker project. Preserve the original MESC Hacker 0.2.4 source, environments and vendor installations. Do not edit vendor callbacks, settings, DLLs, startup or persistent paths. Carry this protection rule into generated source headers and implementation plans. Structured audit files are covered by their owning module's documentation.

This skill preserves the method verified on 2026-11-13, rather than authorizing future stage motion. Documentation, integration work and read-only inspection do not authorize homing, zeroing, motion or illumination changes. Establish current operating clearance and the requested test scope before dispatch. Prior clearance applied to the supervised test session only.

## Use the verified method

1. Start offline. Read [the SDK contract and connection evidence](references/connection.md). Reuse the bundled [controller.py](scripts/controller.py), which is a byte-identical snapshot of the tested project `stage_xy/controller.py`, rather than running vendor example programs. The vendor examples contain unrelated settings writes and movements.
2. Read [the integration and motion contract](references/integration.md) before implementing the main-app module. Keep one stage owner and one serialized worker. A separate tester and an integrated controller must never connect concurrently.
3. Enumerate with the installed 64-bit official DLL's `List()`, identify the MCM301 by USB serial plus VID/PID/model, resolve its current COM port, then call **Open with the COM name**. On the tested PC the sequence is `List()` followed by `Open(b"COM12", 115200, 3)`. Do not hardcode COM12 as a permanent identity or substitute the USB serial as the Open argument for this installed SDK.
4. Verify firmware, both connected stage identities, PNP/enabled state, positions, conversion scale and existing native limits. Queries on unused channel 3 previously blocked; inspect only the two verified connected channels. Reading another channel needs a separate validated contract, not an automatic detail-query loop.
5. For authorized manual jogs, retain the tested bounds: at most 10 um per request and +/-100 um from each connection's software origin, intersected with reported native limits. Never apply the MES objective/AO envelopes to this XY stage. Never home, zero, enable a disabled motor, write limits/speed, or persist controller settings as a connection workaround.
6. Log intent before one `MoveAbsolute`, observe completion using that channel's `GetMotStatus`, then verify both channels. Discard repeated clicks while busy; do not queue or retry motion/Stop. A lost acknowledgement is uncertain outcome, not permission to replay. Preserve the fault and audit for read-only reconciliation.
7. Disconnect and remove only a temporary session mapping actually created by this component. Opening/closing the app must not move the stage. Never replay old requests after restarting, reconnecting or adopting a new software origin.

## Resources and verification

- `scripts/controller.py`: Windows ctypes backend; loads the installed SDK only on constructing `Controller()`. Default audit directory is `scripts/runtime` when used here. For the main app, adapt runtime paths explicitly into project-local runtime storage. Do not instantiate it just to inspect source.
- `scripts/test_controller.py`: offline bounds and uncertain-motion/no-retry tests; execute with the existing project Python and pytest. These tests do not construct a controller or issue hardware commands.
- In the current workspace the maintained implementation is `stage_xy/controller.py`, GUI is `stage_xy/gui.py`, and acceptance evidence is `stage_xy/VALIDATION.json` plus its referenced JSONL audits. The package is a fixed snapshot: compare it with maintained source before integrating later revisions.

The current app is 1.0.5. This documentation package does not change the app revision. A future delivered app revision increments only the final digit (next 1.0.6) and keeps main title, package metadata, lockfile and build identity synchronized; only the user chooses a major/minor change.

## FOV and diagnosis boundaries

Channel 1/2 are controller channels, not established image X/Y signs. Controller-reported travel is not independently measured physical accuracy. Keep registration `hardwareCommandAllowed=false` and the existing pipeline gate closed until image-to-stage calibration, confidence, travel/collision scope and recovery are validated and correction is explicitly authorized. Use existing MES interfaces separately for Z; this skill never opens a second MES instance or owns MES hardware.

When explaining the vendor GUI's failure, distinguish the verified SDK Open-argument mismatch, the automation session's missing DOS alias, and possible competing port ownership. The screenshot's “Failed to open TP03852161-698754” does not prove which internal operation failed. Do not claim the generic USB serial driver is broken or that the vendor GUI is repaired without a separate observed test. See the diagnostic evidence in [connection.md](references/connection.md).
