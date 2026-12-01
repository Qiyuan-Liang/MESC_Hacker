# Match FOV 1.1.2 recovery boundary

**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

Read [implementation, evidence and acceptance boundary](../../../MATCH_FOV_RECOVERY_1.1.2.md).
This supersedes the blanket no-external-move-restart statement for this finite
operator-run path only. It does not allow retry of unknown hardware commands.
Both Z routes remain focus-step/copied-frame capture. AO XY remains unavailable.

Confirmed external readback movement invalidates the iteration. Finish/reconcile
the exact owned capture, discard its data, wait for three stable observations,
verify unchanged identities/profile and all original bounds, then reacquire the
same iteration. At most two recoveries including baseline; no expiry, origin,
limit or consumed-budget reset. Defaults reserve 57 frames total, hard cap 61.

`accept_external_pose` is metadata-only project bookkeeping. It may acknowledge
an inactive focus hold or discard an exactly Finished, identified owned capture
whose focus changed. It cannot clear unknown focus actions, missing results,
interrupted tasks, changed profiles/tasks, expired authority or stop prompts.
Do not edit/reload any dispatcher during an active or uncertain operation.

Refined broad single peaks need spatial/channel and previous-depth support;
other flags remain. No-match outcomes never imply successful alignment. Do not
relabel the supplied historical stopped run as a completed physical match.
Offline release checks do not replace the user's supervised live acceptance.
