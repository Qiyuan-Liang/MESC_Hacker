# Mandatory: Do not modify ANY existing MES program, code, or installation file.
# Attach only to an existing MATLAB. Never CreateObject, Quit or retry a call.
param([Parameter(Mandatory=$true)][string]$Script)
$ErrorActionPreference = 'Stop'
$mesControlRoot = [IO.Path]::GetFullPath($PSScriptRoot) + [IO.Path]::DirectorySeparatorChar
$mesControlScript = [IO.Path]::GetFullPath($Script)
if (-not $mesControlScript.StartsWith($mesControlRoot, [StringComparison]::OrdinalIgnoreCase) -or
    [IO.Path]::GetExtension($mesControlScript) -ne '.m' -or -not (Test-Path -LiteralPath $mesControlScript)) {
    throw 'Only existing project control_v5 MATLAB scripts may be called.'
}
$mesControlProcesses = @(Get-Process -Name MATLAB -ErrorAction SilentlyContinue)
if ($mesControlProcesses.Count -eq 0) {
    [Console]::Error.WriteLine('MESBridge:NoMatlab: Start MES normally in MATLAB, then try again.')
    exit 3
}
if ($mesControlProcesses.Count -gt 1) {
    [Console]::Error.WriteLine("MESBridge:SessionCount: Found $($mesControlProcesses.Count) MATLAB processes. Close the extra MATLAB session normally and leave the one running MES open.")
    exit 3
}
try {
    $mesControlCom = [Runtime.InteropServices.Marshal]::GetActiveObject('Matlab.Application.9.9')
} catch {
    [Console]::Error.WriteLine("MESBridge:AutomationUnavailable: In the MATLAB window running MES, enter enableservice('AutomationServer',true), then try again.")
    exit 4
}
$mesControlQuoted = $mesControlScript.Replace("'", "''")
try {
    $mesControlOutput = $mesControlCom.Execute("run('$mesControlQuoted');")
    [Console]::Out.WriteLine($mesControlOutput)
} finally {
    # Release our reference only. Never quit or disable the user's MATLAB.
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($mesControlCom)
}
