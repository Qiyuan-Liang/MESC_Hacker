# Mandatory: Do not modify ANY existing MES program, code, or installation file.
# Project-only pipe worker. Attach to existing MATLAB for one function call;
# release that COM reference afterward. Never create or quit MATLAB, retry an
# action, change native paths, start a MATLAB polling loop, or open serial ports.
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$mesWorkerRoot = [IO.Path]::GetFullPath($PSScriptRoot) + [IO.Path]::DirectorySeparatorChar
while ($null -ne ($mesWorkerLine = [Console]::ReadLine())) {
    $mesWorkerCom = $null
    $mesWorkerReply = @{ id=''; stdout=''; stderr=''; returncode=0 }
    try {
        $mesWorkerMessage = $mesWorkerLine | ConvertFrom-Json
        $mesWorkerReply.id = $mesWorkerMessage.id
        if ($mesWorkerMessage.command -eq 'quit') { break }
        $mesWorkerPath = [IO.Path]::GetFullPath([string]$mesWorkerMessage.script)
        if (-not $mesWorkerPath.StartsWith($mesWorkerRoot,[StringComparison]::OrdinalIgnoreCase) -or
            [IO.Path]::GetExtension($mesWorkerPath) -ne '.m' -or -not (Test-Path -LiteralPath $mesWorkerPath)) {
            throw 'MESBridge:Script: Only existing project MATLAB scripts may be called.'
        }
        $mesWorkerProcesses = @(Get-Process -Name MATLAB -ErrorAction SilentlyContinue)
        if ($mesWorkerProcesses.Count -eq 0) { throw 'MESBridge:NoMatlab: Start MES normally in MATLAB, then try again.' }
        if ($mesWorkerProcesses.Count -ne 1) { throw 'MESBridge:SessionCount: Leave exactly one MATLAB running MES.' }
        try { $mesWorkerCom = [Runtime.InteropServices.Marshal]::GetActiveObject('Matlab.Application.9.9') }
        catch { throw "MESBridge:AutomationUnavailable: In the MATLAB running MES, enter enableservice('AutomationServer',true)." }
        # Feval invokes run as a function, outside the Command Window's text
        # parser. Generated function entries keep request variables in their
        # own workspace, even when MES services COM during a nested callback.
        $mesWorkerResult = $null
        $null = $mesWorkerCom.Feval('run',0,[ref]$mesWorkerResult,$mesWorkerPath)
        $mesWorkerReply.matlabPid = $mesWorkerProcesses[0].Id
    } catch {
        $mesWorkerReply.returncode = 1
        $mesWorkerReply.stderr = [string]$_.Exception.Message
    } finally {
        if ($null -ne $mesWorkerCom) { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($mesWorkerCom) }
    }
    [Console]::Out.WriteLine(($mesWorkerReply | ConvertTo-Json -Compress -Depth 4))
    [Console]::Out.Flush()
}
