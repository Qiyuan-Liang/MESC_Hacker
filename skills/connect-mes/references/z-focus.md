# Objective Z and AO FastZ

**Current implementation:** use [v5 control](v5-control.md). Both axes now have tested +1/-1 um routes through explicit native absolute-edit wrappers, with other-axis/Sum/bounds checks and short COM calls. The native arrow route below remains historical evidence. Neither route supplies independent encoder/optical calibration.

**Mandatory: Do not modify ANY existing MES program, code, or installation file.** The snippets below describe observed native runtime routes; they are not a standalone script to run on an unknown MES state.

## Establish the route

Use exactly one existing MES v8 figure and one effectively visible focus panel. Visibility must include ancestors: hidden raster/stack panels contain duplicate tags and stale values. Inspect Style as well as Tag. Read-only inspection may read disabled controls; writes and native dispatch must respect native enabled state. Do not force Enable=on.

Relevant tags: `vfAbsoluteObjective`, `vfAbsoluteFastZ`, `labelSumAbsolute`, `popupZStep`, `rlModes`, `btnMoveZUp`, `btnMoveZDown`. Confirm finite objective, parsed FastZ and Sum; check Sum approximately equals objective+FastZ within observed display rounding. String echo alone does not prove a native update.

The observed objective GUI bounds were -48000..0 um; FastZ bounds -1000..1000 um. Treat these as per-control validation limits, re-read per session and intersect with authorization. Hardware configuration counts in PES XML are not interchangeable with micrometres. Do not set positions through unverified device getters/setters or assume setPositionRelative means a displacement.

## Objective (tested native display response)

Require the objective focus route explicitly selected and independently established readiness. Native arrow callbacks observed in `C:\MES\MES8_released\main\GUI\Panel\FocusingPanel\AOFocusingPanelGUI.p`:

```matlab
% Mandatory: Do not modify ANY existing MES program/code/installation file.
% Illustration after callback identity, bounds, state and route validation.
% cb is the inspected existing button callback; invoke exactly once.
feval(cb, button, []);
```

Observed callback text: `@(src,ev)obj.btnMoveZUp_Callback()` or corresponding Down. Validate both bound function and vendor file; do not invoke a forged anonymous callback or replace a control's Callback. Native up increased the displayed objective coordinate (less negative); this is not an established physical anatomical direction.

Native popup step callback was `@(src,ev)obj.popupZStep_Callback(src)`. Observed options included 0.1, 0.5, 1, 5, 10, 15, 20, 50 um. Runtime selection followed by its existing callback worked; never save user settings. Changing step/axis disarms. Check the target against native bounds and +/-5000 um around the accepted session origin before each step, then verify the expected objective delta and unchanged FastZ. A software-envelope rebase changes no MES zero or hardware position.

## AO FastZ (one-shot +1 um confirmed by user)

The visible edit uses legacy `valuefield`, not a modern MCOS class. Its outer callback was exactly `valuefield_callback(getappdata(gcbo, 'objdata'), 'edit')`; inner callback `@(src,ev)obj.vfAbsoluteFastZ_Callback(src)` in AOFocusingPanelGUI.p. The tested route:

```matlab
% Mandatory: Do not modify ANY existing MES program/code/installation file.
% Illustration only after exact widget/callback/state/bounds validation.
widget = getappdata(fastZEdit, 'objdata');
set(fastZEdit, 'String', sprintf('%.17g', targetUm));
valuefield_callback(widget, 'edit'); % once; no fallback or retry
```

Validate the actual stored widget and callbacks rather than evaluating arbitrary callback strings. The tested wrapper supplied the native callback context. Constrain target to the intersection of the read GUI bounds and absolute +/-1000 um. Read parsed numeric `Value`, Sum and unchanged objective afterward. A String that matches target is insufficient because Python/MATLAB itself just wrote it. A returned callback plus coherent displays still does not establish physical focusing accuracy.

## State and handoff

Reject motion if readiness, selected route, native edit/action availability or current coordinates are unknown. The old v4 rule requiring Start Z-stack enabled for every jog was incorrect; removing that rule without an authoritative readiness replacement is also insufficient. Candidate `Task_SM.isReady`/`isLiveRunning` contracts need validation. A manual MES or physical-controller move invalidates relevant armed baselines; refresh readback and explicitly re-arm without unsolicited counter-movement.

Every command needs an explicit axis, displacement/target units, fresh preconditions and one durable attempt ID. On ambiguous response, disarm and inspect. Never queue held-button repeats, automatically compensate, home, zero, swap axes, or consume an old request after MES restarts.
