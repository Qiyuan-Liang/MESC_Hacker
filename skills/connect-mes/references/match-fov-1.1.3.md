# Match FOV 1.1.3 native-stack and slice-reference boundary

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

Read [the release workflow and evidence](../../../MATCH_FOV_1.1.3.md).
This supersedes manual per-plane acquisition for the main operator-run Match FOV
path only. Standalone Z/stage testers remain separate. Both native stack modes
were verified in small no-specimen mock tests, not on a newly aligned specimen.

- A main-viewer completed stack slice is pinned by index/UUID/physical geometry.
  Its exact plane is read through FemtoAPI; never infer a selected slice from a
  stack handle alone or silently use plane 1. Reopen the dialog to change it.
- AO 2P selection must be confirmed before native tab selection, stage attachment
  or acquisition. Ask the operator to switch hardware/lightpath in MES if needed;
  never invoke a hardware-mode callback or treat a camera image as an AO plane.
- Main native acquisition uses independent task copies, explicit Slow/Objective
  or Fast/AO, current display average, exact Finished result and new-unit checks.
  Native per-plane averaging is verified with displayAverage and frameLoop. The
  rolling Live/Store buffer path is not commissioned. Step <=4 um/span <=100 um.
- Reconcile actual ending focus; AO may return to its initial FastZ. The matching
  engine must explicitly set and verify the final fitted plane before success.
- Original origins/bounds/expiry and consumed budgets stay fixed. Native selected
  Z moves are expected and manual interference can be indistinguishable; unknown
  responses still stop. Known completed stack interference may be discarded with
  exact task/result identity before bounded stable-readback recovery. Never edit
  or reload an active dispatcher and never repeat a lost start/stop.
- QC arrows and exported iteration images/profiles are display-only. They never
  move hardware or change the reference. Actual warnings remain visible while
  the generic snapshot information block and old top banner are hidden.
