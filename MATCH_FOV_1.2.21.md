# Match FOV selection and diagnostics — 1.2.21

Mandatory: do not modify MES/vendor installation files. This patch changes only
project-local registration, planning, UI, tests and documentation. No microscope
connection, acquisition, movement or state cleanup is part of this release work.

## Why the supplied runs stopped

The preserved December 2 runs against reference `12,0,77` record
`Competing XY matches` with classification `ambiguous_xy_correspondence`.
Their final GUI handler incorrectly replaced that diagnosis with
`Z peak unconfirmed`. The Z maximum had already been selected. A separate
supplied run reports `MESLIVE:LiveOwner`; that is an acquisition ownership fault,
not an axial peak decision. Its native ownership/no-replay protection is unchanged.

The old XY margin compared the winning score with *any* pixel more than three
pixels away. A broad, unique maximum could therefore compete with its own
descending shoulder. The margin now compares distinct 3×3 local maxima outside
the same exclusion radius. Separate near-equal maxima and wide equal-score
plateaus still reject; minimum correlation, overlap, variance and boundary checks
remain. Saved-image replay checks this calculation without requesting new data;
it does not establish physical convergence for the old runs.

## Z selection and display

The highest finite acquired ZNCC score selects the plane, with no prominence or
inter-plane difference threshold. Previously, the selector treated differences
within 64 floating-point epsilons as ties; now even a one-ULP higher score wins.
Only exactly equal maxima prefer the center. Single interior maxima refine the
next step; multiple/no interior maxima retain it. Within-tolerance Z holds the
search center; larger Z corrections require another measured stack.

An image/XY rejection retains its exact reason and classification through final
GUI completion. The report table keeps the best sampled Z residual and score
as diagnostics, leaving unaccepted XY values blank. This does not authorize
movement from ambiguous image correspondence.

## Starting Z step

Live sampling accepts 0.1–10 µm between planes, subject to representable centered
grids, at most 100 µm total span, original per-axis limits and capture budget.
Seven planes at 10 µm cover ±30 µm. Existing bounded focus moves approach each
sample position; the maximum physical command remains 4 µm. No native MATLAB
dispatcher, exposure/averaging wait or hardware limit is increased.

The native Z sequencer retains its existing 4 µm sampling limit. A larger native
plan fails before connecting and instructs the operator to choose Live sampling.

## Validation

Regression cases cover strict one-ULP Z maxima, exact ties/slopes/multiple peaks,
broad unique XY peaks versus true competing peaks/plateaus, final stop messages
and retained Z diagnostics, 10 µm planning with unchanged motion limits, and
fake-controller acquisition of 10 µm-spaced planes through bounded submoves.
The focused suite passed 152 tests. The full suite passed 636 with six optional
data skips; its four old-version assertions were updated and all four passed
on rerun (640 passing cases overall). Both uv lockfiles pass offline checks.
Six preserved Z profiles select their acquired maxima, and six saved image
pairs were replayed through the local-maximum comparison without native access.
Full offline results and local saved-image replay receipts are retained under
`maintenance`; real recordings, calibration, locks and historical audits remain
unchanged and are excluded from publication. Live hardware acceptance is separate.
