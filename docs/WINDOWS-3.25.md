# Windows setup for the original 3.25 preview

For the current download, follow [Windows setup](WINDOWS.md).

For **Cobalt Core MCP 3.25**, you install the game, download two ZIP files and run setup in PowerShell. Then you connect your AI client and start a separate test game. Keep Cobalt Core and Nickel closed until the launch step.

## Before you begin

| You supply | What to check |
|---|---|
| Windows | Tested on Windows 11 x64. Use a folder you can write to. Spaces in the path are fine. |
| Cobalt Core | Install your copy through Steam. Leave it in its Steam folder. The tested version is 1.2.9 in English. |
| [Python for Windows](https://www.python.org/downloads/windows/) | Install the full Python **3.14** distribution with pip and venv. Setup checks for 3.14.x. Testing used 3.14.3. |
| [PowerShell 7](https://learn.microsoft.com/powershell/scripting/install/installing-powershell-on-windows) | Both scripts require PowerShell 7 or later. The built-in Windows PowerShell 5.1 is too old. |
| An AI client and model | The client must be able to start a local MCP server over stdio and send image results to the model. You supply the account. |

Setup needs internet access to download Python packages from PyPI. The exporter is already compiled, so you don't need a .NET SDK.

If you use a VM, keep the game, Nickel, the bridge and its local MCP connection in the same interactive Windows guest. Check input isolation before using other applications on the host.

## Extract both ZIP files

1. Download [`cobalt-game-rig-3.25-windows-preview.zip`](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.25/cobalt-game-rig-3.25-windows-preview.zip), [check its SHA-256](https://github.com/Krahe/Cobalt-Core-MCP/blob/v3.25/docs/TESTING.md#windows-preview-325) and choose **Extract All**. Open the new folder containing `bridge.py` and `Setup-Windows.ps1`. This is your **preview folder**. If you only see guides, you downloaded GitHub's source archive.
2. Open the [official Nickel 1.21.3 release](https://github.com/Shockah/Nickel/releases/tag/release/1.21.3). Under **Assets**, download **`Nickel-1.21.3-Windows.zip`**. You need this exact Windows build. Setup and launch verify the hash of `Nickel.exe`.
3. Extract the Nickel ZIP separately. Copy the entire **`Nickel`** folder from inside it into the preview folder. Keep all the files that came with it, including the runtime.

Open the preview folder and compare these paths. Other files are omitted for clarity.

```text
bridge.py
Setup-Windows.ps1
Start-Cobalt.ps1
check_mcp.py
Nickel/
    Nickel.exe
    NickelLauncher.exe
    ...other files from the same archive...
state-export-mod/dist/HuginStateExport/
    HuginStateExport.dll
    nickel.json
```

If setup reports `Missing setup dependency` for `Nickel.exe`, look for an extra folder. From the preview folder, opening **Nickel** once should reveal both executables. Common mistakes are `Nickel\Nickel\` and `Nickel-1.21.3-Windows\Nickel\`.

## Run setup in PowerShell

In File Explorer, open the preview folder. Click the address bar, type `pwsh` and press Enter. Keep that window open for all the PowerShell commands below. Check the versions.

```powershell
$PSVersionTable.PSVersion.Major
python --version
```

Expect `7` or higher and `Python 3.14.x`. If `python` is missing, opens the Microsoft Store or selects another version, locate your installed 3.14 interpreter. With the Python launcher installed, `py -3.14 -c "import sys; print(sys.executable)"` prints its path. Add `-PythonExe 'C:\Python314\python.exe'` to the setup command, substituting your actual interpreter path.

In your Steam Library, right-click **Cobalt Core** and choose **Manage → Browse local files**. Right-click `CobaltCore.exe` and select **Copy as path**. In PowerShell, replace the entire quoted example below with the path you copied. Keep one pair of quotes.

```powershell
.\Setup-Windows.ps1 -GameExe "D:\SteamLibrary\steamapps\common\Cobalt Core\CobaltCore.exe"
```

Setup creates `.venv`, installs and checks Python packages, copies the exporter to `Nickel\ModLibrary\HuginStateExport` and writes `rig-config.json` and `mcp.generated.json`. Wait for **Setup complete**. Your client settings are unchanged.

**Wait to launch the game.** Setup prints a short launch suggestion. Running `Start-Cobalt.ps1` without arguments uses your normal `%APPDATA%\CobaltCore` save. Use the [separate profile command](#protect-your-save) below for testing.

## Check the helper with the game closed

Run this in the same PowerShell window.

```powershell
.\.venv\Scripts\python.exe -B .\check_mcp.py
```

Look for `"mcp_handshake": "PASS"`, ten tools and a status with `ready` false and a reason ending in `found 0.` Zero game windows is correct here. A warning about `lifespan` can appear even when the check passes.

This check starts its own temporary helper and calls `status`. It sends no input, captures no image and starts no model. You still need to connect your client and check the game.

## Connect your AI client

Open `mcp.generated.json` in a text editor. Find `cobalt_game` under `mcpServers`. Merge just that server entry into your client's MCP settings, preserving any other servers. If the client has a form, use these fields.

| Client field | Value |
|---|---|
| Name | `cobalt_game` |
| Transport | Local process / stdio |
| Command | The full path from `command`, ending in `.venv\Scripts\python.exe` |
| First argument | `-B` |
| Second argument | The full path to `bridge.py` from `args` |

JSON uses `\\` to represent a single backslash. Keep the escaping when editing JSON. Use normal Windows paths with single backslashes in form fields.

Reconnect or restart the client. Check that it lists the [ten tools](PILOT-REFERENCE.md#ten-tools). In the client's **chat**, try this before opening the game.

> Use only the cobalt_game status tool. Tell me the bridge version and how many game windows it found.

Check the actual `status` tool result in your client for version `3.25` and zero windows. This confirms your client can reach the helper.

## Protect your save

**Running `Start-Cobalt.ps1` without arguments uses your regular save.** For a first flight, close every Cobalt Core and Nickel instance. Check that the preview folder has no existing `preview-profile` folder. Run this in PowerShell from the preview folder.

```powershell
.\Start-Cobalt.ps1 -SavePath "$PWD\preview-profile" -DisableSteamIntegration
```

**If you see “already running”, stop.** The existing game keeps its original profile and Steam settings. Save and exit that game, wait for Nickel to close and repeat the command. The `status` tool cannot tell which save is open.

The command starts Nickel with Steam integration disabled and a separate game profile. Nickel still uses its usual AppData folders for mod settings and update checks. A fresh profile starts without your regular unlocks. Use the same command from the same folder to resume. To try existing progress later, quit the game, back up your save and point `-SavePath` at the absolute path of a separate copy.

## Get the first frame

The bridge uses the real desktop. A fresh profile opens **Select Profile** with three empty slots. The window can be called **Nickel** and can start in full screen. Keep it visible, release modifier keys and give the pilot exclusive use of the mouse and keyboard. In the client's **chat**, ask for a check before allowing gameplay.

> Use only cobalt_game. Call status. If the game needs focus, call focus and check status again. When launch_mode is nickel and ready is true, call observe and describe the screen you see. Stop without sending any game input.

If Steam is covering the game and Windows refuses focus, switch to Nickel yourself and repeat the check. Choose an empty slot when you are ready to play. Skip **Import** for a clean test. If `launch_mode` is `vanilla`, close the game and use the [PowerShell launch command](#protect-your-save) above.

Once the image works, read the [pilot guide](PILOT.md). At the first settled dialogue, map or player turn, ask the pilot to call `observe_text(full=true)`. Scene text and a fresh `frame_token` confirm the exporter is working. To finish, choose **Save + Exit** and confirm zero windows with `status`.

If supported scenes have no text, check the Nickel layout, the deployed exporter version 0.3.25 and the launch command. Starting Nickel manually can send exports to a different folder. See [reporting a problem](TESTING.md#reporting-a-problem) if you get stuck.

## Update or remove

Close the game and stop the client helper. Keep copies of profiles and settings you want to preserve. Use a fresh directory for an update, rerun setup, import the new paths and reconnect. Moving the installation also requires rerunning setup. On reuse, setup can back up a changed exporter or prior rig configuration in `setup-backups`. It rewrites the generated client entry.

To remove a dedicated installation, remove its client entry, move any saves you want to keep out of the folder and remove that folder. If you used a shared Nickel install, keep the other mods and remove only this exporter from its ModLibrary. Check any external save directory and, after a manual launch, `%LOCALAPPDATA%\HuginStateExport` separately. Keep your ordinary Steam installation and original save intact.
