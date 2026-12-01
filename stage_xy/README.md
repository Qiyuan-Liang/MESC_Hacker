# Thorlabs XY stage proof — MESC Hacker 1.0.5

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

**Current port instruction (2026-11-16): COM6/COM7 are reserved for the lasers;
Thorlabs is COM12.** Read [port protection and read-only audit](PORT_PROTECTION.md).
Never remap/probe/open the laser ports or automatically repair port assignments.
Stop if the identified Thorlabs device is not on COM12. Older discovery guidance
below does not override this explicit installation constraint.
All implementation, logs and deployment artifacts remain in this project. This separate component uses the installed official Thorlabs SDK read-only from its installation directory. It does not load MES, MATLAB or FemtoAPI, replace callbacks, install drivers, change stage settings or create another owner of MES hardware. Do not run a second stage owner.

Run `Launch XY Stage.ps1`, or in the main app open Match FOV → **XY stage tester…**. Opening scans device identities only. Select the MCM301, Connect, then use channel 1/2 minus/plus. Default request is 1 µm. Stage coordinates and controller status appear after each action. Read position refreshes both channels. Disconnect releases the port and any temporary session mapping. Close other stage software first.

The user confirmed the stage is safe to move for this session. Re-establish clearance in future sessions. Keep tests supervised. There is no automatic home, zero, enable, speed/limit setter, EEPROM write, FOV correction or replay after a fault. The native/physical stop remains available. Software Stop is serviced between SDK calls and is not an emergency-stop guarantee. A blocked vendor call can delay it. A timeout/failed motion is latched until the tester is restarted after reviewing physical state; restarting never sends an old request.

## Connection findings, 2026-11-13

- USB COM12: VID 1313 / PID 2016, serial `TP03852161-698754`, bus description MCM301.
- Windows reports problem code 0. Its driver is Microsoft `usbser.inf`, version `10.0.26100.8328`; generic naming alone does not establish a driver defect.
- Installed SDK: `C:\Program Files (x86)\Thorlabs\MCM301\Sample\Thorlabs_MCM301_PythonSDK\MCM301Lib_x64.dll`. ctypes CDLL uses explicit signatures transcribed from the installed vendor header. No copied or modified vendor files.
- **Call List before Open; Open with `COM12`, 115200, 3**, rather than the USB serial number used by the Python example. COM-name connection and firmware query worked. Returned firmware bytes are `[19,0,6,0]` (vendor documents minor/interim/major order).
- The automation command session lacked the COM12 DOS alias although registry/PnP showed the device. Opening its underlying `USBSER001` endpoint succeeded. The backend can create a temporary *session-local* alias only when absent, based on the SDK-selected COM name and its unique existing registry endpoint; removes only its own exact mapping on disconnect. It does not replace an existing alias or change persistent port/driver configuration. This session quirk does not establish why the user's vendor GUI failed.
- Channels 1/2: `PLS-283775` and `PLS-283774`, PNP=0, enabled=1, stationary `0x80000100`. SDK scale 211.626358 nm/count. Reported stage range 0…149022 counts; native software limits are off and remain off.
- Reading stage details on unused channel 3 blocked the vendor call. That read-only diagnostic was terminated, its temporary alias removed, and port ownership released. The delivered tester queries only the two verified connected channels. Do not use a discovery loop querying all stage details on empty channels.

## Motion evidence and bounds

One +1 µm request per channel completed using a single MoveAbsolute each. The SDK conversion truncated each request to **4 counts = +0.846505 µm**. Channel 1 changed 16199→16203 and channel 2 changed 28413→28417; the unselected channel stayed unchanged during each test. These are controller-reported coordinates, not independently measured stage travel. The test deliberately did not return to the original position automatically.

The tester bounds requests to 10 µm/click and ±100 µm from each connection position, intersecting reported stage bounds and any enabled native software limits. These conservative test bounds are not certified hardware limits. Connected/enabled/PNP state, identity, limit bits and both channels' idle state are checked. Each request is audited before dispatch. Completion requires three stationary target observations within one count and checks the unselected channel. Commands are never queued or retried. Logs are private project `stage_xy/runtime/*.jsonl` files owned by controller.py.

## FOV integration plan and gate

**Do not modify ANY existing MES program, code, or installation file.** The copied app's Match FOV workspace now launches the standalone tester explicitly. Registration remains read-only with `hardwareCommandAllowed=false`. No registration result is passed as a target. Next, identify physical X/Y channel assignment and signs, calibrate the image-to-stage transform and backlash, verify independent travel/readback, collision envelope and failure/stop behavior, then separately authorize bounded correction. Stage software coordinates alone do not establish optical alignment.

The visible Python GUI also connected and completed a channel-1 -1 µm request, 16203→16199 counts, while channel 2 remained at 28417. The operator then began using the tester; subsequent manual jogs are in its separate audit. The GUI remains open for supervised use.

Validation: 14 offline guard/no-retry tests; copied-app regression 128 passed, 6 skipped; all 45 original source hashes unchanged. Live read-only identity/geometry queries and the small moves above passed. The current source launch is supported; no portable stage-enabled executable has been built.
