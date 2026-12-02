# Native Z-stack completion review — 1.2.22

Mandatory: do not modify MES/vendor installation files. The Cell Map group-export
report was withdrawn by the operator; no Cell Map export/group source changed.

## Preserved failure evidence

The supplied 1.2.20 run against reference `12,0,77` completed its first stack,
corrected XYZ and started a second seven-plane Objective stack at 2 µm spacing.
Several status requests returned Running. The request created at 09:59:49
entered the project MATLAB dispatcher (`consumed.json` exists) but produced no
reply; the Python transport timed out after 20 seconds. No December 2 MATLAB
crash dump was found in the standard local Temp location. This does not rule out
a crash elsewhere or establish whether polling caused the failure.

Private exact evidence remains in `match_run_068de14c10db426795c323291f7af342`
and client `bfe8f9b3c105410c87ba57e328d9a51b`, request
`c7383a0a392f48d7b0fbb84c3ee20c34`. All old tasks, receipts, ownership locks and
unresolved markers remain. None is cleared to admit a new run.

## Proposed completion path

GUI native acquisition now selects the separate project dispatcher
`mes_native_stack_1222.m`; the historical 1132 dispatcher is unchanged.
Before issuing a new token, the client inspects the historical dispatcher and
refuses a retained old owner, pending result or uncertain state. An idle-looking
GUI is not permission to bypass its exact operation or settings-restoration audit.
Preflight checks the native state property's `SetObservable` metadata. If absent,
no native stack starts and the UI asks for Live sampling.

After one owned Start, the client sends one `wait_native_stack` request pinned
to its token, exact pending operation, MES figure and task/secondary task.
MATLAB `waitfor` waits for native Stopped before reading focus/result snapshots.
It adds no project timer, polling loop, task copy or vendor callback replacement.
The documented purpose of [MATLAB waitfor](https://www.mathworks.com/help/matlab/ref/waitfor.html)
is to block the caller until an object/property condition is met while callbacks
can continue. Its behavior with this installed MES class must still be validated.

During that single pending call, Python retains read-only stage observations.
Stage changes/errors cause the exactly completed stack to be discarded; they
do not interrupt MES. No FemtoAPI pixel or metadata polling is added during the
acquisition. The normal stopped exact-unit read follows completion.

The external transport uses the already bounded stack-completion deadline
(120–1800 seconds), rather than the generic 20-second status deadline. This is
a reply timeout, not an exposure delay or slower Z sampling. Timeout, wrong
identity, changed owner, unverified completion and observer failure still stop
without command replay. Cancel waits for the current finite native stack; native
Stop/keep-discard handling remains in MES. Original geometry, averaging, movement
bounds, capture budget and exact-result/settings-restoration checks remain.

## Validation and remaining work

Offline tests cover one pending COM request with local observations, no resend
on timeout/observer error, exact owned completion and mismatched-result rejection,
and stage-change discard without interrupting the native task. MATLAB R2020b's
standalone Code Analyzer parses the new dispatcher without syntax errors.
The full offline suite passed **645 tests**, with **six optional-data skips**.
Two additional legacy-owner migration cases passed afterward; the final backend
subset passed all 50 cases.
The operator requested offline work only, so no current-session metadata check,
stack acquisition or shutdown test was performed for this patch.

Before microscope use, inspect the existing stopped session's state metadata,
then validate on a disposable finite stack with valuable recordings saved and
closed. A successful metadata check alone does not validate acquisition or
shutdown. The release does not claim the original hang is solved or that the
new wait has passed hardware acceptance. Live sampling remains the default.
