#Requires -Version 7.4
<#
.SYNOPSIS
Build HuginStateExport 0.3.49 against a local Cobalt Core 1.2.9 and Nickel 1.21.3.
.DESCRIPTION
Reads the bundled game assembly without starting the game. Only the mod DLL
and nickel.json go into the distribution directory. Run in a clean checkout.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $GameExe,
    [Parameter(Mandatory)][string] $NickelDir
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Confirm-CobaltBuildFile([string] $Path, [string] $Expected) {
    $f = Get-Item -LiteralPath $Path -ErrorAction Stop
    if ($f.PSIsContainer -or (Get-FileHash -Algorithm SHA256 -LiteralPath $f.FullName).Hash -ne $Expected) {
        throw "Unexpected build input or output at $Path. Check the release versions in src/README.md."
    }
    return $f.FullName
}

$game = Get-Item -LiteralPath $GameExe
if ($game.PSIsContainer -or $game.Name -ne 'CobaltCore.exe') { throw 'Supply your installed CobaltCore.exe.' }
$nickel = (Get-Item -LiteralPath $NickelDir).FullName
$extractor = Confirm-CobaltBuildFile (Join-Path $nickel 'SingleFileExtractor.Core.dll') '6453f1ec57f06c8946eb0c0d0ba3c81afa32986b485ee1911a7d7d86a5901a2b'
$null = Confirm-CobaltBuildFile (Join-Path $nickel 'Nickel.dll') 'c85be5e3338eab2c81c999a420fc53656798b1a599f74ee6af9460b348f725a0'
$null = Confirm-CobaltBuildFile (Join-Path $nickel '0Harmony.dll') '51b15a92da60b716806c7751f239c58f423b78da24d442f3262c3b2508ebbc85'

$project = Join-Path $PSScriptRoot 'state-export-mod\HuginStateExport.csproj'
$scratch = [IO.Directory]::CreateTempSubdirectory('cobalt-reference-')
$reference = Join-Path $scratch.FullName 'CobaltCore.dll'
try {
    $null = [Reflection.Assembly]::LoadFrom($extractor)
    $reader = [SingleFileExtractor.Core.ExecutableReader]::new($game.FullName)
    try {
        $entry = @($reader.Bundle.Files | Where-Object RelativePath -CEQ 'CobaltCore.dll')
        if ($entry.Count -ne 1) { throw 'Expected one bundled CobaltCore.dll.' }
        $inputStream = $entry[0].AsStream()
        try {
            $out = [IO.File]::Open($reference, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
            try { $inputStream.CopyTo($out) } finally { $out.Dispose() }
        } finally { $inputStream.Dispose() }
    } finally { $reader.Dispose() }
    $null = Confirm-CobaltBuildFile $reference '50b071f5288f9539647bfd65a880de793fcb443836d103845ada04d7c97a3acb'

    Push-Location -LiteralPath $PSScriptRoot
    try {
        & dotnet build $project --configuration Release --configfile (Join-Path $PSScriptRoot 'NuGet.Config') -p:NuGetAudit=false "-p:GameDllPath=$reference" "-p:ModLoaderPath=$nickel"
        if ($LASTEXITCODE -ne 0) { throw "dotnet build exited with code $LASTEXITCODE." }
    } finally { Pop-Location }
} finally {
    [IO.File]::Delete($reference)
    $scratch.Delete()
}
