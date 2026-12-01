# Mandatory: Do not modify ANY existing MES program, code, or installation file.
# Starts the independent copied GUI. Connection/preview are read-only; explicit
# guarded comment saves use MESc's owner API. Opening does not control hardware.
# A deliberate Match FOV Run uses the separate scoped microscope adapter.
param([switch]$ViewerOnly)

$mesForkPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $mesForkPython)) {
    $mesForkPython = Join-Path (Split-Path $PSScriptRoot -Parent) '.venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $mesForkPython)) {
    throw 'The app environment is missing. Run uv sync --locked from the repository root, then launch again.'
}
$mesForkTemp = Join-Path $PSScriptRoot 'runtime\tmp'
New-Item -ItemType Directory -Path $mesForkTemp -Force | Out-Null
$env:TMP = $mesForkTemp
$env:TEMP = $mesForkTemp
$env:PYTHONDONTWRITEBYTECODE = '1'
$mesForkScript = Join-Path $PSScriptRoot 'launch_femtoapi_copy.py'
$mesForkArgs = @()
if ($ViewerOnly) { $mesForkArgs += '--viewer-only' }
# The uv background trampoline did not show a window reliably on this PC.
# Direct startup is verified and keeps only this launcher busy, never MATLAB.
Push-Location $PSScriptRoot
try {
    & $mesForkPython $mesForkScript @mesForkArgs
} finally {
    Pop-Location
}
