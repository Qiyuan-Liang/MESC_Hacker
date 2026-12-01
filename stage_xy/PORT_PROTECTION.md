# Serial-port protection — 2026-11-16

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

The user explicitly identifies COM6 as a laser port and Thorlabs as COM12.
Preserve COM6 and the existing laser setup. The current LaserManagerConfig.cfg
also identifies COM7 for the other laser. Treat COM6/COM7 as reserved: never open,
probe by sending serial commands, remap, reassign, change baud/driver settings,
disable/restart devices, or rewrite the laser configuration as part of stage work.

For this installation use only the identified MCM301 (VID1313/PID2016, serial
TP03852161-698754) on COM12. If discovery disagrees, stop and reconcile with the
user; do not automatically repair a COM assignment or try another port. This
current user constraint takes precedence over older generic auto-discovery advice.

## Read-only findings

- The audited stage JSONL logs contain temporary alias events only for
  COM12 -> \\Device\\USBSER001. No COM6/COM9 alias changes were found. Project
  code uses an exact removal of its own temporary alias and has no serial-port
  registry assignment or laser-configuration writer.
- Laser configuration remains `Alcor1040_2,COM6,115200` and
  `Alcor920_2,COM7,115200`; its reported last write predates this project work.
- PnP reports the COM6 FTDI adapter (serial AQ03YWR3A) present/OK, problem code0;
  its Device Parameters still specify COM6. Thorlabs remains configured as COM12.
- In the diagnostic process, QueryDosDevice(COM6) returned error2 (not found),
  while COM7 resolved to \\Device\\VCP1 and COM12 to \\Device\\USBSER001.
  The hardware serial-device map listed \\Device\\VCP0 as COM9, though COM9 also
  failed that name lookup. This is a configuration/runtime-name discrepancy,
  not proof of its cause. Laser Manager's screenshot independently reports
  error2 opening COM6. Do not infer a safe repair target from the stale map.

No serial port was opened and no Windows/laser/Thorlabs setting or mapping was
changed during this review. No attributable COM6 modification was found to
restore. Further driver/name-resolution repair is a separate task requiring
device-specific evidence; never create a guessed COM6 alias or rename the laser.

## COM6 versus working COM7 — further read-only comparison

Both ports use FTDI FTSER2K version 2.12.36.20/oem116.inf, matching FTDI bus
drivers 2.12.36.20/oem110.inf. Both port and USB parent nodes report OK/problem0.
Both have LatencyTimer16, matching polling/read/write timeout/priority settings,
and Laser Manager specifies115200 for both. Their driver installation entries
are from September4, before project development; those dates do not establish
when any individual port-number setting may have changed.

The important differences are live name resolution and number allocation:
COM7 resolves to VCP1 and its COM Name Arbiter bit is reserved. COM6's configured
PortName/FriendlyName still say COM6, but that name does not resolve in the
diagnostic process and its allocation bit is clear. The hardware serial map has
a VCP0->COM9 entry rather than COM6; COM9 also does not resolve. VCP0's exact
physical-device association has not been independently established by a port open.
ComDB is allocation bookkeeping, not a test of whether an application holds a
serial handle. Do not diagnose exclusive port ownership from its bits.

This supports a stale/inconsistent Windows COM6 registration or device-name
publication issue. It does not prove its cause or establish physical laser health.
Laser Manager's own error2 supports the diagnostic name-lookup observation;
different process namespaces remain relevant when interpreting DOS-device names.
No protocol/baud test, port open, USB reset, driver change, restart or remap ran.
The vendor dialog's suggestion to reconnect the affected USB cable is consistent
with a stale runtime state; any such step belongs to the operator's normal safe
laser procedure, preserving COM6 and leaving working COM7/Thorlabs COM12 intact.

Microsoft references: [device-name lookup](https://learn.microsoft.com/en-us/windows/win32/fileio/defining-an-ms-dos-device-name),
[COM allocation database](https://learn.microsoft.com/en-us/windows/win32/api/msports/nf-msports-comdbgetcurrentportusage).
