#Requires -Version 7.0
# Launch the installed modded game from an existing session. No model is started.
[CmdletBinding()]
param(
    [string]$SavePath,
    [switch]$UseRegularSave,
    [switch]$DisableSteamIntegration
)
$ErrorActionPreference = 'Stop'
if ($UseRegularSave.IsPresent -eq $PSBoundParameters.ContainsKey('SavePath')) {
    throw 'For separate saves use Play-Test.cmd. Advanced users must specify exactly one of -UseRegularSave or -SavePath.'
}
$pilotPath = Join-Path $PSScriptRoot 'active-pilot.json'
if (Test-Path -LiteralPath $pilotPath) {
    $selection = Get-Content -Raw -LiteralPath $pilotPath | ConvertFrom-Json
    if ($selection.mode -ne 'off' -or $selection.id) {
        throw 'A pilot is selected. Use Play-Test.cmd or first turn off journals in Choose-Pilot.cmd.'
    }
}
$nickelRoot = Join-Path $PSScriptRoot 'nickel'
$nickelExe = Join-Path $nickelRoot 'Nickel.exe'
$launcher = Join-Path $nickelRoot 'NickelLauncher.exe'
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
    # Multiple pythons can sit on PATH (real install + WindowsApps stub); take the first real one.
    $pythonPath = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
}
$configJson = & $pythonPath -B (Join-Path $PSScriptRoot 'rig_config.py') --json
if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve the local rig configuration.' }
$rigConfig = $configJson | ConvertFrom-Json
$gameExe = $rigConfig.game_exe
if ($PSBoundParameters.ContainsKey('SavePath')) {
    if ([string]::IsNullOrWhiteSpace($SavePath) -or -not [IO.Path]::IsPathFullyQualified($SavePath)) {
        throw '-SavePath must be an absolute copied or fresh profile directory.'
    }
} else {
    $SavePath = Join-Path $env:APPDATA 'CobaltCore'
}
if (Get-Process -Name CobaltCore,Nickel,NickelLauncher -ErrorAction SilentlyContinue) {
    throw 'Save and exit the running game first. Your requested save and Steam options have not been applied.'
}
if ((Get-FileHash -LiteralPath $nickelExe -Algorithm SHA256).Hash -ne 'BA3AECBEB478A5E436A85B7FA6F75E254D9435F65AEDBA5361622B2585416F5C') {
    throw 'Installed Nickel differs from the verified 1.21.3 executable. Review the installation before launching.'
}
foreach ($required in @($gameExe, $launcher)) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) { throw "Missing launch dependency: $required" }
}
if (-not (Test-Path -LiteralPath (Join-Path $nickelRoot 'ModLibrary\HuginStateExport\HuginStateExport.dll'))) {
    throw 'HuginStateExport is not deployed.'
}
$startInfo = [Diagnostics.ProcessStartInfo]::new()
$startInfo.FileName = $launcher
$startInfo.WorkingDirectory = $nickelRoot
$startInfo.UseShellExecute = $false
$startInfo.CreateNoWindow = $true
$startInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
$startInfo.Environment['HUGIN_STATE_PATH'] = $rigConfig.state_path
$startInfo.ArgumentList.Add('--gamePath')
$startInfo.ArgumentList.Add($gameExe)
$startInfo.ArgumentList.Add('--savePath')
$startInfo.ArgumentList.Add($SavePath)
if ($DisableSteamIntegration) {
    $startInfo.ArgumentList.Add('--initSteam')
    $startInfo.ArgumentList.Add('false')
}
$process = [Diagnostics.Process]::Start($startInfo)
Write-Output ('Nickel launcher started, PID ' + $process.Id + '. Call focus or a fresh observation to attach; no reconnect is needed after a game relaunch.')
