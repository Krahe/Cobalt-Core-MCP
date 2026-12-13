# Windows setup

[Download the Windows preview ZIP](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.25/cobalt-game-rig-3.25-windows-preview.zip) · [Verify the checksum](TESTING.md#windows-preview-325)

Use the original **3.25 Windows preview ZIP**. Extract it into a new writable local folder. Keep all the supplied files together. A space in a path is fine. In a VM, put the game, Nickel, the helper and its local MCP connection in the same interactive Windows guest. Check the VM's input isolation before using other applications on the host.

## Before you begin

| You supply | What this preview expects |
|---|---|
| A Windows PC | Windows 11 was tested. Open PowerShell 7 or later. |
| Cobalt Core | Install your copy through Steam. The tested version is 1.2.9. Find `CobaltCore.exe` using Browse local files. |
| Nickel | Extract the complete Windows archive from [Nickel 1.21.3](https://github.com/Shockah/Nickel/releases/tag/release/1.21.3) into the preview folder. Setup and launch check the SHA-256 of `Nickel.exe`. |
| Python | Use CPython 3.14. Setup checks the major and minor versions. Testing used 3.14.3. |
| A client | Use a client that can start local stdio MCP servers and show image results to its pilot. You choose the model and account. |

The preview includes the compiled exporter. The game and Nickel are separate downloads. Setup uses the prebuilt exporter and requires no .NET SDK. The two Nickel executables should be one folder below the bridge.

```text
bridge.py
Setup-Windows.ps1
Start-Cobalt.ps1
Nickel/
    Nickel.exe
    NickelLauncher.exe
    ...other files from the same archive...
state-export-mod/dist/HuginStateExport/
    HuginStateExport.dll
    nickel.json
```

## Install and check the connection

Save your work and exit Cobalt Core and Nickel. In PowerShell 7, open the extracted preview folder. Change the game path below to match yours.

```powershell
.\Setup-Windows.ps1 -GameExe 'D:\SteamLibrary\steamapps\common\Cobalt Core\CobaltCore.exe'
.\.venv\Scripts\python.exe -B .\check_mcp.py
```

If `python` selects a different interpreter, add `-PythonExe 'C:\Python314\python.exe'` to the setup command with the path to your 3.14 interpreter.

Setup creates a local Python environment, installs dependencies from PyPI, runs `pip check`, and deploys the exporter under `Nickel\ModLibrary\HuginStateExport`. It writes `rig-config.json` and `mcp.generated.json`. It leaves your client settings alone.

With the game closed, look for `mcp_handshake` equal to `PASS`, ten tools and a status reporting zero game windows. Here `ready` should be false. This test starts a local helper, requests its inventory and calls status. It sends no input, captures no images and starts no model.

Import just the `cobalt_game` entry from `mcp.generated.json` into your client. If it uses a different configuration format, copy the generated command and argument list into its local stdio server settings. Keep the absolute paths. Reconnect the helper and check that the same ten tools appear. Keep diagnostic output on stderr separate from protocol messages on stdout.

## Protect your save

For a first flight, check that `preview-profile` is an unused folder name. Run this from the extracted folder.

```powershell
.\Start-Cobalt.ps1 -SavePath "$PWD\preview-profile" -DisableSteamIntegration
```

The launcher requires an absolute path. You decide which folder to use. The same path will reuse an existing profile. A fresh profile starts with its own unlocks. To bring your progress, quit the game completely, back up your save and make a separate copy. Point `-SavePath` at the copy.

**Running `Start-Cobalt.ps1` with no arguments uses your regular `%APPDATA%\CobaltCore` profile.** The launcher also leaves an existing game running with its original save selection. Close it before changing profiles.

## Get the first frame

1. Keep one windowed game unobscured and in the foreground. Use keyboard and mouse controls. Release modifier keys. Give the pilot exclusive use of that desktop.
2. Call `status()`. Look for bridge version 3.25, launch mode `nickel` and `ready` true. Try `focus()` or click the game window yourself if necessary.
3. Call `observe()` on the title screen. Once a dialogue, map or player turn has settled, try `observe_text(full=true)`. Check for the scene text and a fresh `frame_token`. This checks the exporter path that the closed-game test could not exercise.
4. Read the [pilot guide](PILOT.md) before sending input. Use Save + Exit to finish. Confirm zero windows with `status()`.

If the game launches without text on supported scenes, check for duplicate Nickel folders, the exact loader build, the deployed exporter version 0.3.25 and the launch command above. A manually started loader can write its exports somewhere else. If setup or attachment still fails, see [reporting a problem](TESTING.md#reporting-a-problem).

## Update or remove

Close the game and stop the client helper. Keep copies of profiles and settings you want to preserve. Use a fresh directory for an update, rerun setup, import the new paths and reconnect. Moving the installation also requires rerunning setup. On reuse, setup can back up a changed exporter or prior rig configuration in `setup-backups`. It rewrites the generated client entry.

To remove a dedicated installation, remove its client entry, move any saves you want to keep out of the folder and remove that folder. If you used a shared Nickel install, keep the other mods and remove only this exporter from its ModLibrary. Check any external save directory and, after a manual launch, `%LOCALAPPDATA%\HuginStateExport` separately. Keep your ordinary Steam installation and original save intact.
