**Mandatory: Do not modify ANY existing MES program, code, or installation file.**

# Run with uv or build a Windows application

## Recommended: use the ready-made Windows source kit

Copy **`dist/MESC Hacker_v0.2.4_build.zip`** to the Windows PC and extract it completely, for example into `C:\codes_softwares`. Open the extracted `MESC Hacker_v0.2.4_build` folder and double-click **`Build Windows.bat`**. This is the only BAT file you need. Do not run it from inside the ZIP viewer.

The ZIP includes the application source, locked dependencies, icon and tests. The builder downloads missing tools/packages on first use, so an internet connection is required for a clean Windows PC. No recordings, manual PDF, Conda environment, Mac app, or previous build folder is needed. For manual copying, preserve this structure:

```text
MESC Hacker_v0.2.4_build/
  Build Windows.bat
  pyproject.toml
  uv.lock
  .python-version             Optional for the Windows builder
  MANIFEST.in
  README.md
  src/mesc_reader_app/         Whole folder, including assets/
  tests/                      Whole folder
  packaging/                  build_identity.py, spec, entry.py, installer, helpers
  docs/                       Instructions
```

Your reported failure occurred because the hidden `.python-version` was omitted from the manual copy. The builder now explicitly selects **Python 3.11** and the packaging test permits this optional file to be absent. It can recreate its project `.venv` if the previous attempt used Python 3.12. No need to delete the environment yourself; do not store personal files in `.venv`.

## 1. Run from source with uv (Mac or Windows)

Install [uv using the official instructions](https://docs.astral.sh/uv/getting-started/installation/). With Homebrew on macOS, use `brew install uv`. On Windows, use `winget install --id=astral-sh.uv -e`, then reopen your terminal.

Open a terminal in the project folder containing `pyproject.toml`, then run:

```sh
uv sync
uv run mesc-hacker
```

Or open a recording immediately:

```sh
uv run python -m mesc_reader_app "sample_data/20260903_B10_ASAP7_tri_MZ_puff.mesc"
```

`uv sync` creates a project-local `.venv`, installs the application and its test/build tools, and uses the checked-in `uv.lock`. `.python-version` selects Python 3.11; uv can download Python if needed. No Conda activation is required. Do not use `--active` or point `UV_PROJECT_ENVIRONMENT` at your scientific/Conda environment: sync removes packages not in this project's dependency set. [uv sync behavior](https://docs.astral.sh/uv/concepts/projects/sync/).

For a reproducible install that refuses an outdated lockfile:

```sh
uv sync --locked
uv run --locked python -m pytest -q
```

Keep `pyproject.toml`, `uv.lock` and `.python-version` together. Do not copy or sync `.venv` between Mac and Windows; run `uv sync` separately on each machine. A local folder outside OneDrive is preferable for virtual environments/builds. Sample recordings and the PDF manual are optional for running the app; real-file tests skip if samples are absent.

## 2. Build a portable Windows .exe

Build on **Windows 10/11 x64**, not on the Mac. Use the source ZIP above. No separate Python installation is required. If `uv` is missing, the BAT uses the [official installer](https://docs.astral.sh/uv/configuration/installer/) to place it in `.build-tools/` inside the extracted folder; it does not modify your shell profile. Internet access is needed for this and the first dependency sync.

Double-click **`Build Windows.bat`** in the extracted root folder, or run in PowerShell:

```powershell
& '.\Build Windows.bat'
```

The single script checks required files, runs `uv sync --locked --python 3.11`, verifies architecture, runs tests, and packages Python, Qt, HDF5 and other libraries with PyInstaller. It checks that the expected EXE was actually created before reporting success. Missing sample-data tests are expected to skip. The smile icon is embedded in the executable and used for the application window. The console stays open on success or failure so errors remain readable.

Output:

```text
dist/
  MESC Hacker v0.2.4/
    MESC Hacker v0.2.4.exe
    _internal/           Required bundled libraries and resources
```

Copy or ZIP the **entire `MESC Hacker v0.2.4` folder**. Double-click `MESC Hacker v0.2.4.exe` to run. End users need no Python, uv or Conda. Moving only the EXE will not work. This portable folder is not an installer and does not create shortcuts automatically.

Names are derived from the application's display name and release version by `packaging/build_identity.py`. Build kits always use `<software name>_v<version>_build.zip` with an identically named extracted folder. Application EXEs and portable folders use `<software name> v<version>`. The BAT, PyInstaller and optional installer share these values, so future version changes do not require renaming paths independently. Update both `pyproject.toml` and the application's `__version__` together and refresh `uv.lock` when bumping a release.

## 3. Optional Setup .exe installer

If you also want an installer, install [Inno Setup 6](https://jrsoftware.org/isdl.php). Its `ISCC.exe` must be in PATH or the default `Program Files` folder. The **same `Build Windows.bat`** automatically detects it and compiles `packaging/windows_installer.iss` after building the portable app. Without Inno Setup, the script succeeds with just the portable app; there is no second BAT file.

Installer output:

```text
dist/installer/MESC Hacker v0.2.4 Setup.exe
```

The installer uses the smile icon, installs per user under `%LOCALAPPDATA%\Programs\MESC Hacker`, creates a Start Menu shortcut, offers an optional desktop shortcut, and includes an uninstaller. It does not require administrator privileges, associate `.mesc` files, or install microscope drivers. Installed program files are removed by uninstall; user logs/preferences and recordings are not deliberately deleted.

These builds are unsigned on Windows. SmartScreen or antivirus may warn about an unfamiliar publisher. For broader distribution, obtain a Windows code-signing certificate and sign the executable/installer; do not disable security software as a workaround.

## Icon source and regeneration

The original icon is `src/mesc_reader_app/assets/smile.svg`: a simple teal circle with cream eyes and a smile. The supplied `.ico` contains 16, 24, 32, 48, 64, 128 and 256-pixel images; the PNG is used by Qt, and ICNS is supplied for Mac bundles. No downloaded artwork or external font is used.

To regenerate after editing the SVG:

```sh
uv run python packaging/generate_icons.py
```

On Windows this regenerates PNG/ICO; on macOS it also regenerates ICNS using Apple's `iconutil`. Normal builds use the supplied assets and do not need to regenerate them. The ICO includes the sizes recommended by [Inno Setup](https://jrsoftware.org/ishelp/topic_setup_setupiconfile.htm).

## Verification before distributing a Windows build

- Run the EXE without an activated development environment; verify the Explorer/window icon and readable layout at common display scales.
- Load MES 8.4 and MES 8.6 files; check background filtering, ROI previews, trace navigation, both-channel exports and TIFF calibration.
- Test the Setup EXE, shortcuts, upgrade and uninstall on a separate Windows PC/account. Back up recordings before testing original-comment edits; keep Femtonics closed for explicit saves.
- The Windows scripts/installer must be compiled and exercised on Windows. Mac tests do not certify Windows packaging or live Femtonics file-sharing behavior.
# Appearance update (September 2026)

The application now explicitly requests light mode and supplies a complete light
Qt palette, including menus, tabs, sliders, scrollbars and checkbox indicators.
This does not change the operating system theme. ROI traces have a **Line width**
numeric control, targeting 2 pt on the current display (2.0 logical px on this
Mac), rounded to 0.5 px, with −/+ steps of 0.5 px;
it changes display only. Window, Y range, average size, and line width all
have matching numeric input and −/+ buttons.
Re-extract the refreshed Windows source ZIP and run `Build Windows.bat` to rebuild.
