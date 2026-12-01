@REM Mandatory: Do not modify ANY existing MES program, code, or installation file.
@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
echo MESC Hacker - Windows build
echo.
rem Validate the copied source folder before downloading or installing anything.
for %%F in (pyproject.toml uv.lock packaging\build_identity.py packaging\portable_payload.py packaging\MESCReader.spec packaging\entry.py packaging\windows_installer.iss src\mesc_reader_app\__init__.py src\mesc_reader_app\app.py src\mesc_reader_app\assets\smile.ico tests\conftest.py) do (
    if not exist "%%F" (
        echo Missing required file: %%F
        echo Extract the complete versioned build-kit ZIP and try again.
        goto :failed
    )
)
set "TASK_UV=uv"
where uv >nul 2>nul
if errorlevel 1 (
    set "TASK_UV=%CD%\.build-tools\uv.exe"
    if not exist "%CD%\.build-tools\uv.exe" (
        echo uv was not found. Downloading the official uv installer into .build-tools...
        powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $env:UV_UNMANAGED_INSTALL=Join-Path (Get-Location).Path '.build-tools'; irm https://astral.sh/uv/install.ps1 ^| iex"
        if errorlevel 1 goto :failed
    )
    if not exist "%CD%\.build-tools\uv.exe" (
        echo uv installation did not produce .build-tools\uv.exe.
        goto :failed
    )
)
rem Do not depend on a hidden .python-version file surviving a manual copy.
rem Explicit Python selection also repairs a previously created Python 3.12 venv.
set "UV_PROJECT_ENVIRONMENT=%CD%\.venv"
"%TASK_UV%" sync --locked --python 3.11
if errorlevel 1 goto :failed
set "TASK_PYTHON=%CD%\.venv\Scripts\python.exe"
"%TASK_PYTHON%" -c "import platform,sys; assert platform.system()=='Windows' and platform.machine().lower() in ('amd64','x86_64') and sys.maxsize>2**32 and sys.version_info[:2]==(3,11), 'Requires Windows x64 and Python 3.11 x64'"
if errorlevel 1 goto :failed
rem Relative executable path avoids FOR /F command quoting issues in a spaced kit folder.
set "TASK_EXE_STEM="
for /f "tokens=1,* delims==" %%A in ('.venv\Scripts\python.exe packaging\build_identity.py --batch') do set "%%A=%%B"
if not defined TASK_EXE_STEM (
    echo Unable to read application build identity.
    goto :failed
)
echo Building %TASK_EXE_STEM%
set "PYQTGRAPH_QT_LIB=PySide6"
set "QT_QPA_PLATFORM=offscreen"
"%TASK_PYTHON%" -m pytest -q
if errorlevel 1 goto :failed
set "QT_QPA_PLATFORM="
"%TASK_PYTHON%" packaging\build_spike_qc_binary.py --uv "%TASK_UV%"
if errorlevel 1 goto :failed
"%TASK_PYTHON%" -m PyInstaller --noconfirm --clean packaging\MESCReader.spec
if errorlevel 1 goto :failed
if not exist "dist\%TASK_EXE_STEM%\%TASK_EXE_STEM%.exe" (
    echo PyInstaller finished without the expected executable.
    goto :failed
)
echo.
echo Portable app ready: dist\%TASK_EXE_STEM%\%TASK_EXE_STEM%.exe
echo Copy the ENTIRE "dist\%TASK_EXE_STEM%" folder to another PC.
start "" /wait "dist\%TASK_EXE_STEM%\%TASK_EXE_STEM%.exe" --build-check
if errorlevel 1 goto :failed
if not exist "dist\%TASK_EXE_STEM%\build-check.json" goto :failed
"%TASK_PYTHON%" packaging\create_windows_source.py
if errorlevel 1 goto :failed
rem Optional installer uses the same single entry point; no second BAT needed.
set "TASK_ISCC="
for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do set "TASK_ISCC=%%I"
if not defined TASK_ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "TASK_ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined TASK_ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "TASK_ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined TASK_ISCC goto :portable_only
"%TASK_ISCC%" "/DAppName=%TASK_APP_NAME%" "/DAppVersion=%TASK_APP_VERSION%" packaging\windows_installer.iss
if errorlevel 1 goto :failed
echo Installer ready: dist\installer\%TASK_INSTALLER_STEM%.exe
goto :success
:portable_only
echo Inno Setup 6 is not installed. Skipping optional Setup EXE.
echo The portable app above is complete and does not require an installer.
:success
if not defined MESC_BUILD_NO_PAUSE pause
exit /b 0
:failed
echo.
echo Build stopped. Read the error above. Do not distribute older dist outputs.
if not defined MESC_BUILD_NO_PAUSE pause
exit /b 1
