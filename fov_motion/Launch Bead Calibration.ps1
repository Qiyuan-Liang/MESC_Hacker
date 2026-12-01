# Mandatory: Do not modify ANY existing MES program, code, or installation file.
# Offline only: no hardware connection or movement.
$fovCalibrationRoot = Split-Path -Parent $PSScriptRoot
$fovCalibrationPython = Join-Path $fovCalibrationRoot 'mesc_hacker_femtoapi\.venv\Scripts\python.exe'
& $fovCalibrationPython (Join-Path $PSScriptRoot 'calibration_gui.py')
