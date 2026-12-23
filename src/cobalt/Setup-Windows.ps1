#Requires -Version 7.0
[CmdletBinding()]
param(
    [string]$GameExe,
    [string]$PythonExe,
    [string]$NickelZip,
    [switch]$DownloadNickel,
    [switch]$Check,
    [string]$Wheelhouse
)
$ErrorActionPreference = 'Stop'
if (-not $IsWindows) { throw 'This preview requires Windows.' }
$scriptPath = Join-Path $PSScriptRoot 'setup_windows.py'
if (-not (Test-Path -LiteralPath $scriptPath -PathType Leaf)) {
    throw 'Extract the entire Windows preview ZIP into a new folder before setup.'
}
$pyArgs = @()
if ($PythonExe) {
    $python = (Get-Command $PythonExe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
} else {
    $python = (Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
    if (-not $python -or $python -like '*\Microsoft\WindowsApps\*') {
        $python = (Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
        $pyArgs += '-3.14'
    }
}
if (-not $python) {throw 'Install 64-bit Python 3.14 or supply -PythonExe with the full path to python.exe.'}
$pyArgs += @('-I', '-B', '-X', 'utf8', $scriptPath)
if ($GameExe) { $pyArgs += @('--game-exe', $GameExe) }
if ($NickelZip) { $pyArgs += @('--nickel-zip', $NickelZip) }
if ($DownloadNickel) { $pyArgs += '--download-nickel' }
if ($Check) { $pyArgs += '--check' }
if ($Wheelhouse) { $pyArgs += @('--wheelhouse', $Wheelhouse) }
& $python @pyArgs
if ($LASTEXITCODE) { exit $LASTEXITCODE }
