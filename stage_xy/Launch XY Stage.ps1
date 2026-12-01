# Mandatory: Do not modify ANY existing MES program, code, or installation file.
# Independent GUI using the existing project environment; no automatic movement.
$stagePython = Join-Path $PSScriptRoot '..\mesc_hacker_femtoapi\.venv\Scripts\python.exe'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $stagePython (Join-Path $PSScriptRoot 'gui.py')
