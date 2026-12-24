# Source for Cobalt Core MCP 3.47 (local candidate)

The 3.47 preview keeps [Radio Control’s immediate effect on both sides](../docs/PILOT-REFERENCE.md#radio-control) visible on retained cards. It marks [pushes that require a ship hit](../docs/PILOT-REFERENCE.md#when-an-attack-moves-a-ship) on individual shots. It retains Drone Shift, cannon subtotals and Evade comparisons in [Assist](cobalt/combat_assist.py), alongside [Gemini weapon swaps](../docs/PILOT-REFERENCE.md#gemini-weapon-swaps) and [boss repair previews](../docs/PILOT-REFERENCE.md#boss-repairs). The [released build](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.42) and its checksums still refer to 3.42. Use [the 3.42 sources](https://github.com/Krahe/Cobalt-Core-MCP/tree/b61b854d8f964ecb940649ff87997272c69c8ac5/src) to reproduce that release.

For a smaller model context, see [the host-side handoff guide](cobalt/ZONE-HANDOFF.md).
The optional [Python helper](cobalt/zone_handoff.py) can replace old exchanges with a pilot-written letter and a verified current map. Guarded mode leaves more history intact approaching a boss. Pilots have room to carry memories and lessons alongside the deck plan.

## What to review

| Question | Start here |
| --- | --- |
| Which programs run during setup? | [Setup.cmd](cobalt/Setup.cmd), [setup_windows.py](cobalt/setup_windows.py) and [nickel_setup.py](cobalt/nickel_setup.py). Check the game discovery, pinned downloads and generated MCP configuration. |
| Where does a new save go? | [Play-Test.cmd](cobalt/Play-Test.cmd) calls `play_test` in [setup_windows.py](cobalt/setup_windows.py). Follow `isolate_profile`, the save path and the Steam flag. |
| Can it click a different window? | In [bridge.py](cobalt/bridge.py), start at `CobaltController.click` and `key`. Follow `_validate`, `_point` and `NativeBackend` through to Windows input. [input_outcome.py](cobalt/input_outcome.py) tracks interrupted actions. |
| What can the pilot see? | [ModEntry.cs](cobalt/state-export-mod/src/ModEntry.cs) registers the Nickel hooks. [Exporter.cs](cobalt/state-export-mod/src/Exporter.cs) and [SceneExporter.cs](cobalt/state-export-mod/src/SceneExporter.cs) write local observations. [combat_state.py](cobalt/combat_state.py), [scene_state.py](cobalt/scene_state.py) and [image_frames.py](cobalt/image_frames.py) handle readings and pictures. |
| What stays on disk? | [pilot_profile.py](cobalt/pilot_profile.py), [pilot_journal.py](cobalt/pilot_journal.py) and [flight_stats.py](cobalt/flight_stats.py). See [privacy and storage](../SECURITY.md). |
| What can cross the VM link? | [Relay.py](vm-relay/Relay.py) starts the optional relay. [cobalt.py](vm-relay/relay/cobalt.py) checks the installation and tool inventory. [channel.py](vm-relay/relay/channel.py) and [secure.py](vm-relay/relay/secure.py) handle communication. |

Windows delivers input to the active desktop. The bridge checks the executable, window identity, focus, geometry, overlays and modifier keys. Another program can still take focus during an action. Give the pilot a dedicated session and keep unrelated apps closed. You can [use a VM](../docs/VM-RELAY.md) to keep using your own desktop.

## Build from a clean checkout

These instructions build the Windows candidate using your local game and loader. They do not launch the game or install a mod. Keep your checkout separate from any active game or relay folder. The packaging scripts generate manifests. Run setup only in a new extraction of a built or downloaded ZIP.

We used Windows x64, PowerShell 7.6, .NET SDK 8.0.428 and standard CPython 3.14.3 x64 with zlib-ng 1.3.1. For the mod you also need your copy of Cobalt Core 1.2.9 and the extracted [Nickel 1.21.3 Windows ZIP](https://github.com/Shockah/Nickel/releases/download/release/1.21.3/Nickel-1.21.3-Windows.zip). Use the folder containing `Nickel.dll`, `0Harmony.dll` and `SingleFileExtractor.Core.dll`. These third-party files stay on your machine.

Run the following in PowerShell 7.4 or newer from the repository root. Adjust the two paths for your machine. Set `python` on PATH to the version above.

```powershell
$gameExe = 'C:\Program Files (x86)\Steam\steamapps\common\Cobalt Core\CobaltCore.exe'
$nickelDir = 'C:\Games\CobaltMCP\Nickel'
$out = [IO.Directory]::CreateTempSubdirectory('cobalt-build-').FullName

& .\src\cobalt\Build-Mod.ps1 -GameExe $gameExe -NickelDir $nickelDir
python -I -B .\src\cobalt\build_preview.py --output "$out\cobalt-game-rig-3.47-windows-preview.zip"
if ($LASTEXITCODE) { throw 'Game package failed' }
```

[Build-Mod.ps1](cobalt/Build-Mod.ps1) checks the three Nickel inputs, reads the managed game assembly from your executable into a temporary folder, verifies it, and removes the temporary copy after the build. The [C# project](cobalt/state-export-mod/HuginStateExport.csproj) references the real game and Nickel assemblies. It emits the mod in `src/cobalt/state-export-mod/dist/HuginStateExport`. The project omits the development build’s unused stub and NuGet fallbacks. [The packager](cobalt/build_preview.py) includes only the release files and preserves the original ZIP timestamp.

### Optional VM relay

The private 0.1.19 relay recognizes the exact 3.47 package and keeps support for Into the Breach 0.1.1 and Cobalt 3.33 through 3.46.

To build the relay alone, set `$out` to a fresh folder and run this from the repository root. Packaging uses only Python’s standard library.

```powershell
python -I -B .\src\vm-relay\build.py "$out\Game-VM-Relay-0.1.19-Windows-x64.zip"
if ($LASTEXITCODE) { throw 'Relay package failed' }
```

The [relay packager](vm-relay/build.py) uses generic checks for private data. The [Into the Breach game kit](vm-relay/docs/ITB.md) is separate. Relay setup downloads its [pinned runtime](vm-relay/relay/packages.py) separately.

## Verify the build

Use the SHA-256 sidecars provided with the private candidate. The published 3.42 hashes apply to the older packages.

```powershell
Get-ChildItem -LiteralPath $out -Filter '*.zip' -File | Get-FileHash -Algorithm SHA256 | Format-List
Get-FileHash -LiteralPath .\src\cobalt\state-export-mod\dist\HuginStateExport\HuginStateExport.dll -Algorithm SHA256
```

The 3.47 exporter DLL hash is `81df496122d10bbfd2449ca51f0bbbe4a328e5031c3c07b712309502fd644d4c`. Source line endings, compiler and compression library versions matter. If a ZIP differs, compare each entry and the generated `MANIFEST.json` with a verified release. The VM relay recognizes specific game manifests. A modified build can fail that check.

## Offline tests

The published selection covers bridge input guards, attachment and interrupted input, plus relay packaging and operation with synthetic fixtures. The [3.42 release test counts](../docs/TESTING.md#windows-release-342) also include development checks outside this source set. To run the published tests on Windows, use a Python 3.14 x64 virtual environment. The dependency installation needs network access or a compatible wheel cache. The tests run locally.

```powershell
python -m venv .venv
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install --only-binary=:all: --require-hashes -r .\src\cobalt\requirements-windows.lock
if ($LASTEXITCODE) { throw 'Test dependencies failed' }
& $py -B -X utf8 -m unittest discover -s .\src\cobalt
if ($LASTEXITCODE) { throw 'Bridge tests failed' }
Push-Location .\src\vm-relay
try {
    & $py -B -X utf8 -m unittest discover -s tests
    if ($LASTEXITCODE) { throw 'Relay tests failed' }
} finally { Pop-Location }
```

The project’s original work is dedicated under [CC0 1.0 Universal](../LICENSE). Third-party materials keep their own terms.
