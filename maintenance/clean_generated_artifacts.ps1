# Mandatory: Do not modify ANY existing MES program, code, or installation file.
# Project-only cleanup. Never touch microscope state, recordings, operation audits,
# calibration, dependency environments, supplied references or regression source.
[CmdletBinding()]
param([switch]$Apply)

$ErrorActionPreference = 'Stop'
$taskRoot = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
$taskPrefix = $taskRoot.TrimEnd('\') + '\'
$taskCandidates = [Collections.Generic.List[object]]::new()
$taskSkipped = [Collections.Generic.List[object]]::new()

function Assert-ProjectPath([string]$Path) {
    $absolute = [IO.Path]::GetFullPath($Path)
    if (-not $absolute.StartsWith($taskPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Outside project: $absolute"
    }
    $cursor = $absolute
    while ($cursor.Length -ge $taskRoot.Length) {
        $item = Get-Item -LiteralPath $cursor -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Refusing reparse point: $cursor"
        }
        if ($cursor -eq $taskRoot) { break }
        $cursor = Split-Path -Parent $cursor
    }
    return $absolute
}

function Get-SafeTreeStats([string]$Path) {
    $pending = [Collections.Generic.Stack[string]]::new()
    $pending.Push((Assert-ProjectPath $Path))
    [long]$files = 0
    [long]$bytes = 0
    while ($pending.Count) {
        $directory = $pending.Pop()
        foreach ($item in Get-ChildItem -LiteralPath $directory -Force) {
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw "Refusing tree containing reparse point: $($item.FullName)"
            }
            if ($item.PSIsContainer) { $pending.Push($item.FullName) }
            else { $files++; $bytes += $item.Length }
        }
    }
    return @{ files = $files; bytes = $bytes }
}

function Add-Candidate([string]$Path, [string]$Kind) {
    try {
        $absolute = Assert-ProjectPath $Path
        $stats = Get-SafeTreeStats $absolute
        $taskCandidates.Add([ordered]@{
            path = $absolute; kind = $Kind; files = $stats.files
            bytes = $stats.bytes; removed = $false
        })
    } catch {
        $taskSkipped.Add(@{ path = $Path; reason = $_.Exception.Message })
    }
}

# Only direct pytest fixture trees in these known project-owned runtime folders.
foreach ($relative in @('mesc_hacker_femtoapi\runtime', 'fov_motion\runtime')) {
    $parent = Join-Path $taskRoot $relative
    $null = Assert-ProjectPath $parent
    foreach ($item in Get-ChildItem -LiteralPath $parent -Directory -Force) {
        if ($item.Name -cmatch '^pytest_') { Add-Candidate $item.FullName 'pytest fixtures' }
    }
}

# Source bytecode/test caches only. Do not descend into runtime or dependencies.
$exclude = @('runtime', '.venv', 'venv', '.git', '.agents', '.codex',
             '.project_deps', '.build-tools', 'node_modules', 'References',
             'build', 'dist')
$pending = [Collections.Generic.Stack[string]]::new()
$pending.Push($taskRoot)
while ($pending.Count) {
    foreach ($item in Get-ChildItem -LiteralPath $pending.Pop() -Directory -Force) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
        if ($item.Name -in $exclude) { continue }
        if ($item.Name -in @('__pycache__', '.pytest_cache')) {
            Add-Candidate $item.FullName 'source cache'
        } else { $pending.Push($item.FullName) }
    }
}

$taskReport = [ordered]@{
    project = $taskRoot; createdUtc = [DateTime]::UtcNow.ToString('o')
    apply = [bool]$Apply; candidates = @($taskCandidates.ToArray())
    skipped = @($taskSkipped.ToArray())
}
$taskReportPath = Join-Path $PSScriptRoot 'last_cleanup.json'
$taskReport | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $taskReportPath -Encoding utf8

if ($Apply) {
    foreach ($candidate in $taskCandidates) {
        # Revalidate the complete tree immediately before recursive deletion.
        $null = Assert-ProjectPath $candidate.path
        $null = Get-SafeTreeStats $candidate.path
        Remove-Item -LiteralPath $candidate.path -Recurse -Force
        $candidate.removed = $true
        $taskReport | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $taskReportPath -Encoding utf8
    }
}

[long]$totalFiles = 0
[long]$totalBytes = 0
foreach ($candidate in $taskCandidates) {
    $totalFiles += $candidate.files
    $totalBytes += $candidate.bytes
}
[pscustomobject]@{
    Apply = [bool]$Apply; Directories = $taskCandidates.Count
    Files = $totalFiles; Bytes = $totalBytes; Skipped = $taskSkipped.Count
    Report = $taskReportPath
} | ConvertTo-Json
