# Catalog-only viewer and selected-recording QC — 1.2.18

Mandatory: do not modify MES/vendor installation files. All changes are local
to MESC Hacker; no microscope/API connection or native action was used here.

## Reported failure and root causes

The supplied FileNotFoundError names `runtime/femtoapi_sources_<id>/<uuid>/...mesc`.
That is a virtual API catalog identity, not a saved recording or downloaded
snapshot. An active/unfinalized selection returned metadata only, but the generic
viewer still called `read_image`, which attempted to open the virtual path as
HDF5. This was reproducible offline through the real Connect/selection callbacks.
It does not indicate loss of the original MESc file.

The manual Spike QC button also checked whether *any* catalog entry was marked
recording. An unrelated cached/unfinished entry could therefore veto analysis of
a completed target without checking that target's current API state. A stopped
microscope GUI is not proof that a MESc entry has been finalized; the screenshots
alone cannot establish whether the server flag or only the local catalog was old.

## Changes

- API catalog entries carry `FemtoAPICatalogOnly`. The viewer never opens them
  as HDF5; it clears stale image callbacks/overlays and displays metadata/status.
  Missing private previews also produce an actionable in-window message instead
  of sending an invalid path to the image reader.
- Explicitly selecting a cached active/unknown entry checks file UUID and unit
  UUID/current BaseUnitMetadata under the existing reader lock. This sends small
  metadata reads only. It updates the catalog observation and invalidates changed
  in-memory pixel-cache entries without deleting evidence or original files.
  A still-active entry returns metadata, with its title/handle and instructions.
- A metadata-only refresh updates the currently displayed entry's state and
  invalidates stale callbacks. It never implicitly downloads images. Once
  completion is observed, the user can reselect that entry to load its reference.
- Manual **Analyze selected recording** admits the selected target to the
  established fresh read-only trace validator. File/unit UUID, explicit inactive
  state, dimensions, geometry, calibration, type/count/order and before/after
  proofs remain. A selected active target is rejected before opening a pixel
  transport. An unrelated cached active flag does not veto a completed target;
  while any such flags exist, this manual read is binary-only, without JSON pixel
  fallback. No flag is rewritten or inferred from duration/GUI state.
- Automatic QC retains the global observed-active/unknown guard and completed-
  only/binary-only admission. Its status now identifies the blocking recording(s)
  and explains the manual selected-target check. Real-time active pixels remain
  suspended. Discovery remains automatic at one-second scheduling opportunities.

There is no new native query, start/stop, motion, acquisition timing change,
subscription, reconnect/replay or microscope state cleanup. The API fault latch,
busy yielding and prior acquisition/Save coexistence limitations remain.
Match FOV, Cell Map transforms/export and all native support sources are unchanged.

## Validation and use

Fake-endpoint tests reproduce startup with an active catalog and forbid any image
reader call, cover completion while selected with zero implicit pixel reads,
reselection, metadata-only fresh state, canceled requests, replaced UUIDs, manual
completed-target reads despite an unrelated active flag, selected-active rejection
before pixels, and unchanged automatic guards. Full suite and portable startup/
source hashes are recorded in `maintenance/catalog_qc_1218_release.json`.

Open 1.2.18 and connect normally. For existing completed data, select the desired
recording and click **Analyze selected recording**. If a fresh rejection still
names that exact recording, MESc is reporting it as unfinished; choose a known
completed recording. Do not force a flag to false, delete the recording, restart
the microscope, or force Save as a recovery step. Preserve valuable files and
the exact message for the Femtonics engineer.

No actual acquisition/read coexistence or live microscope acceptance was tested.
The Windows build self-test uses viewer-only startup and an unconnected binary
helper; keep the entire portable folder alongside its EXE.
