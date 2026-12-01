# Verified SDK connection and diagnosis

**Mandatory: Do not modify ANY existing MES program, code, or installation file.** Do not patch the Thorlabs GUI/DLL, replace drivers, or modify persistent Windows/MES configuration to reproduce this method. New implementation and evidence stay in the project.

## Device and installed SDK

Observed on 2026-11-13:

| Item | Observed value |
| --- | --- |
| Controller | Thorlabs MCM301 |
| USB identity | VID 1313, PID 2016 |
| USB serial | TP03852161-698754 |
| Port at acceptance | COM12 |
| Windows PNP state | OK, problem code 0 |
| Driver | Microsoft usbser.inf, 10.0.26100.8328 |
| Channel 1 | PLS-283775 |
| Channel 2 | PLS-283774 |
| Firmware bytes | [19, 0, 6, 0]; SDK documents minor/interim/major order |

Official installation directory:

```text
C:\Program Files (x86)\Thorlabs\MCM301\Sample\Thorlabs_MCM301_PythonSDK
```

Load `MCM301Lib_x64.dll` via `ctypes.CDLL` with 64-bit Python. The installed C++ header and Python wrapper are the source for signatures. The project Python is `mesc_hacker_femtoapi/.venv/Scripts/python.exe`; no pyserial package is needed. Do not alter the original app's environment or copy vendor DLLs into MES. Resolve a different SDK installation explicitly rather than guessing exports.

## Enumeration and Open contract

`List(char *buffer, int length)` returned:

```text
TP03852161-698754,1313&2016&MCM301&Thorlabs&COM12&COM
```

Parse alternating serial/descriptor fields, then validate the descriptor and current COM token. Preserve the USB serial as identity. Treat the COM name as a potentially changing transport address.

The installed Python example suggests `open(serial_number, 115200, 3)`. This failed with return -1. **Calling List first, then Open with COM12 succeeded** and firmware/status queries returned zero. Open without preceding List also failed in a fresh process. The tested call is:

```python
# Mandatory: Do not modify ANY existing MES program, code, or installation file.
# Fragment only: enumerate/pin the device and establish exclusive ownership first.
# dll is the installed official DLL with ctypes signatures already set.
buffer = ctypes.create_string_buffer(10240)
count = dll.List(buffer, len(buffer))
# Parse and verify the enumerated serial, VID/PID/model and current port here.
handle = dll.Open(b"COM12", 115200, 3)
# handle >= 0 means open succeeded; 0 is a valid handle, not a failure.
```

Use the bundled backend for complete checks and cleanup; this fragment is not a complete safe controller. Preserve the tested timeout argument `3`: the installed Python wrapper labels it seconds while a C++ example uses `3000`. This discrepancy and a blocked unused-channel query mean it is not a verified maximum call duration. Do not promise a responsive emergency stop based on this argument.

## Narrow native API surface

Every native function returns `int`. `Open` returns a nonnegative handle or a negative failure. Reads/motion calls used here must return zero. Check each result; do not use an uninitialized output after failure.

| Export | Arguments after handle | Meaning |
| --- | --- | --- |
| GetHardwareInfo | char*, int, char*, int | Firmware/CPID buffers |
| GetPNPStatus | char slot, uint32* | Plug-and-play error state; 0 healthy |
| GetSlotDeviceType | char slot, char*, int | Attached stage identity |
| GetChanEnableState | char slot, char* | Read enable state, never set it |
| GetMotStatus | char slot, int32*, uint32* | Position counts and status bits |
| GetStageParams | char slot, Params* | Native stage geometry; see bundled ctypes structure |
| GetSoftwareLimit | char slot, int32*, int32*, int32*, int32* | CW-enabled/CW-limit/CCW-enabled/CCW-limit |
| ConvertEncoderTonm | char slot, int32 count, double* | Controller conversion to nm |
| ConvertnmToEncoder | char slot, double nm, int32* | Controller conversion to counts |
| MoveAbsolute | char slot, int32 target | Single authorized target dispatch |
| MoveStop | char slot | Single owned-motion stop request |
| Close | no extra arguments | Release port |

Match header types and default struct alignment; do not guess packing. Counts are signed for position/targets; native stage parameter minimum/maximum fields are unsigned. Use current firmware/stage contracts when extending beyond these verified linear PLS stages. Preserve unknown status bits in reports instead of assigning guessed meanings.

## Temporary DOS alias in the automation session

Registry/PnP enumeration saw COM12, but `QueryDosDeviceW("COM12")` and an exclusive COM12 open initially returned Windows error 2 (file not found) in the automation session. An open-only diagnostic of `\\?\GLOBALROOT\Device\USBSER001` succeeded. That established endpoint presence, not a general direct-device control route.

The backend's compatibility path creates a DOS alias only if absent (error 2), only for the selected SDK device's current COM name, using its unique existing `HKLM\HARDWARE\DEVICEMAP\SERIALCOMM` USB-serial mapping. `DefineDosDeviceW(9, port, target)` combines RAW_TARGET_PATH and NO_BROADCAST_SYSTEM. On cleanup it uses flags 15, including REMOVE_DEFINITION and EXACT_MATCH_ON_REMOVE, for its own recorded name/target only. It never replaces an existing mapping or writes the registry. This is temporary and local to the Windows logon session, not strictly process-private; a hard process termination can bypass cleanup. Preserve the audit and perform exact cleanup only after ownership is understood.

Do not hardcode USBSER001 or create a global/persistent alias. A valid existing DOS mapping needs no compatibility action. A competing owner produces a different failure; creating another alias does not remove exclusive ownership.

## Why the vendor GUI failed: evidence versus inference

The supplied screenshot says `Failed to open TP03852161-698754` in MCM Motion Control Software. This is an Open-stage failure, before stage-motion control is established. It confirms the GUI knows the serial identity, but does not expose the argument actually passed to its DLL or a Windows error code.

The strongest demonstrated software mismatch is serial-based SDK Open failing while List-before-COM-based Open worked. A GUI/DLL identifier or enumeration compatibility problem is therefore plausible; this is an inference, not a proven internal GUI bug. The automation-session alias issue was independently observed; it was not established in the vendor GUI's session. Also, if the Python tester remains connected, it owns the port exclusively and the vendor GUI cannot connect concurrently. This is a competing-owner explanation for later attempts, not proof about the original failure.

The working SDK reads and movement provide evidence that the installed driver/device path can function. Generic “USB Serial Device” naming and the conventional driver date do not establish driver failure. No driver reinstall or firmware update was needed to get the project controller working.

If the user later requests vendor-GUI diagnosis, first disconnect the tester/integrated owner normally; then test only the vendor connection with the exact same USB identity. Collect its actual connection log/error and DLL version, and compare with a matching vendor SDK. Do not kill MES or modify vendor files. A documentation-only request does not authorize this live test or a driver/firmware update.
