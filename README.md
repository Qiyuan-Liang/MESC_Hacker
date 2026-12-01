# MESC Hacker 1.2.20

Desktop tools for Femtonics `.mesc` recordings: reference images, ROI traces,
Spike QC, 3D Cell Map annotation, and separately guarded Match FOV / MES pattern
transfer. This repository contains source, tests, docs and application icons.
No EXEs, installers, wheels, DLLs, Python environments, recordings, machine
calibration, runtime receipts or ownership/interlock files are uploaded.

## Install with uv

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run:

```powershell
git clone https://github.com/Qiyuan-Liang/MESC_Hacker.git
cd MESC_Hacker
uv sync --locked
uv run --locked mesc-hacker --viewer-only
```

uv installs dependencies into a local `.venv` and can obtain managed Python.
The viewer, disk exports, saved Cell Maps and offline Spike QC need no microscope
connection. Open saved, closed `.mesc` files with **Open .mesc**. Keep the source
checkout together: the UI and native adapters are separate modules.

For the explicitly operated controls on a commissioned Windows setup:

```powershell
uv run --locked mesc-hacker
```

The root PowerShell launchers also work after installation. Opening the app
does not start acquisition. `uv sync` does not install or configure a microscope.

## Optional fast FemtoAPI reader

Connect FemtoAPI to browse files open in MESc. **Real-time QC** analyzes NEW
completed Line/Chessboard recordings; use **Analyze selected recording** for
existing data. Historical unfinished entries do not block a different completed
target. See [reading rules](MESC_READING_OPTIONS.md).

For binary reads and automatic QC, build the isolated Windows x64 reader once:

```powershell
uv run --locked python mesc_hacker_femtoapi/packaging/build_spike_qc_binary.py
```

This downloads femtoapi, PySide2 and build dependencies into private project
folders and builds a Python3.10/Qt5 child locally. It does not edit MES or connect
to the microscope; the Qt6 viewer never imports Qt5 into its process. Supported
manual completed-data reads can use JSON without the helper; automatic QC
requires binary. Actual acquisition/Save coexistence remains unvalidated.

## Cell Map and hardware setup

Select a completed Z stack and click **Cell Map**, or use Tools → Cell Map to
open a `.cellmap` / TIFF. Save Project embeds images and ROIs in one file. For
calibrated MES volumes, select a reference plane, use **Match FOV**, then
**Export to MES** for groups checked Export with an existing Chessboard profile.
See [Cell Map coordinates/export](CELL_MAP_MES_1.2.17.md).

Live alignment and pattern loading require a separately commissioned MES/MATLAB
setup. Thorlabs XY also requires its installed MCM301 SDK and measured rig
calibration. The example `fov_motion/operator_config.example.json` documents the
local config path; do not copy another machine's calibration or movement approval.
Missing calibration leaves live control unavailable. Never clear an interlock
or unresolved operation to make a run start.

**Do not modify any existing MES program, code or installation file.**
See [development boundaries](docs/CONTRIBUTING.md).

## Develop and test

```powershell
uv sync --locked --group dev
uv run --locked --group dev pytest
```

Tests use synthetic files and fake endpoints. Real recordings are optional and
are not distributed. Set `QT_QPA_PLATFORM=offscreen` for headless testing.
**Build Windows.bat** can build an EXE locally; keep the entire generated folder
together. Generated packages stay outside Git. Dependency licenses remain with
their authors; no MES/vendor binaries are redistributed here.

See [source installation changes](SOURCE_INSTALL_1.2.20.md).

Version1.2.20 also fixes partial saved Line analysis lists hiding acquired ROIs:
all acquired targets remain available to previews, trace export and Spike QC.

