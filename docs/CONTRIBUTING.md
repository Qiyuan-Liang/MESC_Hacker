# Development boundaries

The UI and data adapters live in `mesc_hacker_femtoapi/src/mesc_reader_app`.
Spike QC, Cell Map and the isolated binary helper each have a subpackage.
`fov_matching` / `fov_motion` own registration and alignment coordination;
`control_v5`, `roi_relocation` and `stage_xy` are separate native/control adapters.
New modules should preserve these interfaces and ownership/lifecycle boundaries.

Do not modify any existing MES installation file. No scan, focus/stage move,
illumination change or native recovery is authorized by installation, import,
tests, a saved calibration or this document. Use only explicitly operated,
bounded and commissioned routes. Preserve real recordings, calibration,
operation receipts, ownership locks and unresolved-operation markers.

Git intentionally excludes all local runtime state and third-party packages.
Existing microscope-computer state must not be removed just because a fresh
clone starts without it. Never use a new clone to evade an unresolved operation.

Keep Qt5 in the separate binary child; the main UI uses Qt6. API metadata and
pixel reads remain serialized and bounded. Completed targets need fresh
identity/state/layout/scientific checks before and after reading. Do not infer
completion from a stopped microscope GUI or overwrite source recording flags.

Run `uv sync --locked --group dev` and `uv run --locked --group dev pytest`.
Offline tests must not connect to MES, controllers or native source files.
Use fakes and synthetic data; optional real-data tests skip absent data.
Keep generated outputs, private reports and dependency caches out of Git.
