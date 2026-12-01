# Generated artifact cleanup

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**
This folder owns the cleanup script and its JSON reports. No hardware connection
or microscope-state recovery is performed here.

Run `clean_generated_artifacts.ps1` to inventory, or add `-Apply` to remove:

- Direct `pytest_*` fixture folders under the viewer and FOV-motion runtime folders.
- Source `__pycache__` and `.pytest_cache` folders outside runtime/dependency trees.

The script validates absolute paths and rejects links/junctions before recursive
deletion. It writes the exact inventory and completed deletions to
`last_cleanup.json`. Copy that report to a dated filename when retaining evidence.
Do not run tests concurrently with cleanup.

Keep regression test **source**, real runtime captures and operation receipts,
calibration, locks/interlocks, user recordings, environments and supplied references.
Never treat this script as a way to clear a pending MES operation. Review any
other proposed cleanup separately; filenames such as `test` or `mock` alone do
not establish that a file is disposable.
