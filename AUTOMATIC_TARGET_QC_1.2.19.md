# Automatic QC with historical unfinished entries — 1.2.19

Mandatory: do not modify MES/vendor installation files. This release changes
only project discovery/QC admission and status, with no native or hardware work.

The supplied status names MUnit_67, MUnit_81 and MUnit_83 as recording. In 1.2.18,
those flags vetoed every automatic QC read in three places: discovery readiness,
the UI tick/dispatch path and the load entry point. A historical entry that never
finalized could therefore block a new completed recording indefinitely. The
screen alone does not establish why those API flags remain set; none is reset.

## Current rule

Automatic QC checks completion and provenance for the **target recording**.
Unrelated active/unknown recordings or uninitialized sessions/files do not veto
it. Its own file/session must be known with UUIDs and contain its exact handle;
its observed unit UUID, explicit inactive state and non-provisional temporal
dimensions must be valid. The last session query still pins session UUID/handle
and target membership. Modification timestamps and sibling additions may change
without invalidating this target. Removed/replaced targets and sessions reject.

The trace adapter then freshly verifies file and unit UUID, inactive state,
dimensions, sampling, ROI geometry, calibration and binary layout before and
after transfer. It remains binary-only for automatic QC; unavailable/busy/error
paths do not start JSON pixel fallback. The target becoming active between
discovery and read is rejected before pixel transport opens. Same-identity
metadata deferrals remain bounded to three attempts. Native API failures still
latch automatic work off without reconnect/replay.

The queue scans for a ready target, so an unfinished first entry cannot starve
later completed entries. Discovery gives any ready queued target priority rather
than checking only the queue head. Metadata and pixel readers remain serialized.
No additional settling/completion wait was added. Real-time QC still observes
NEW completed Line/Chessboard recordings after enabling it; it does not publish
active-acquisition pixels or automatically reanalyze historical completed data.

After a result is ready, the status says it is ready and watches for another
completed recording. It no longer replaces that success with a global wait on
the older unfinished entries. Source flags and valuable recordings are untouched.

This supersedes the 1.2.18 global automatic gate, which proved too broad. The
manual target checks and catalog-only/HDF5 fix remain. Match FOV, Cell Map,
binary helper protocol, acquisition, illumination, native support sources,
calibration and all runtime locks/interlocks remain unchanged.

## Verification

The fake-endpoint GUI regression leaves units 67/81/83 permanently active, then
introduces unit 84. It verifies zero pixel reads while 84 is active; after 84
completes, the real discovery, session admission, binary trace adapter, spike
detector and GUI statistics populate one ROI row. Every old flag stays true and
no JSON pixel command occurs. Further cases cover unrelated unknown sessions,
queue starvation, session timestamp/sibling changes, removed/replaced identity,
provisional targets and active state appearing just before read.

Full regression/build results and SHA256 receipts are in
`maintenance/automatic_target_qc_1219_release.json`. All validation is offline
with fake endpoints or an unconnected packaged helper. No actual acquisition/
Save coexistence, real API read or microscope acceptance was tested for this
release. Binary transport and target proofs do not guarantee producer exclusion.

Open 1.2.19, connect FemtoAPI and enable **Real-time QC**. A new completed
Line/Chessboard recording should be analyzed even while the older entries remain
flagged. For existing completed data, use **Analyze selected recording**.
