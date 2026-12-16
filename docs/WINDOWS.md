# Cobalt Core MCP on Windows

**Setup 2 · Bridge 3.32 · HuginStateExport 0.3.32**

[Install](#install) · [Connect and launch](#connect-and-launch) · [Virtual machines](#playing-in-a-virtual-machine) · [Decision time](#decision-time) · [Troubleshooting](#troubleshooting) · [Your first loop](#your-first-loop) · [Pilot guide](PILOT.md)

## Install

**[Download the Windows preview 3.32](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.32/cobalt-game-rig-3.32-windows-preview.zip)** and [check its SHA-256](TESTING.md#windows-preview-332). GitHub’s Source code ZIP contains only the documentation. For the original 3.25 release, use [these instructions](WINDOWS-3.25.md).

**Before you start**, check these three things.

- **Windows x64 with Cobalt Core installed.** The tested Steam game is 1.2.9. Leave the game where it is. Save and exit Cobalt Core and quit Nickel.
- **[Python 3.14 for Windows](https://www.python.org/downloads/windows/)**. Choose the standard x64 (64-bit) installer with pip and the launcher, or add Python to PATH. The package lock targets regular CPython 3.14 on x64. ARM64, 32-bit and free-threaded Python builds use different packages.
- **An AI client with local stdio MCP and image support** to play. You can check setup before connecting a client. The rig doesn't provide a model or ask for an API key.

1. Use **Extract All** on the rig ZIP. Choose a fresh, writable local folder such as `C:\Games\CobaltMCP`. Keep this separate from the Steam game, your saves and any existing mod setup. Open the folder containing `Setup.cmd` and `START-HERE.txt`.
2. Double-click **`Setup.cmd`**. If asked where the game is, use Steam → Library → right-click Cobalt Core → Manage → Browse local files. Right-click `CobaltCore.exe`, select **Copy as path**, paste it in the setup window and press Enter. Quotes are fine.
3. **Nickel is required.** It loads the included state exporter so the helper can read the live game. Press **Y** when asked to download the official [Nickel 1.21.3 Windows package](https://github.com/Shockah/Nickel/releases/tag/release/1.21.3) (about 38 MB). Setup verifies the archive and installs it locally. You can also put [Nickel-1.21.3-Windows.zip](https://github.com/Shockah/Nickel/releases/download/release/1.21.3/Nickel-1.21.3-Windows.zip) **beside** `Setup.cmd` before running it. Leave the ZIP intact. A complete existing `Nickel` folder here takes priority and must match this version.
4. Keep the window open. Setup installs the pinned packages from PyPI into `.venv`, copies the exporter to the local Nickel folder and tests the connection. Look for **PASS | 10 tools connected. Game closed as expected.**

You don't need PowerShell 7, a .NET SDK or a separate mod manager for the two buttons. The ZIP omits the game, Nickel and Python. Setup uses the current Windows account. It leaves Steam, your client configuration and saves alone.

## Connect and launch

1. Open **`mcp.generated.json`** in a text editor. Copy from this file and leave it unchanged. The launcher checks the generated settings and all packaged files, including the guides. Keep notes in a separate file. In your client's local MCP settings, add the **`cobalt_game`** entry alongside your existing servers. Preserve your other entries. For a client with separate fields, select **stdio** and copy the values printed by setup. The example below assumes you extracted into `C:\Games\CobaltMCP`.

   | Field | Example value |
   | --- | --- |
   | Name | `cobalt_game` |
   | Command | `C:\Games\CobaltMCP\.venv\Scripts\python.exe` |
   | First argument | `-B` |
   | Second argument | `C:\Games\CobaltMCP\bridge.py` |

   Use the actual paths from your folder. The two arguments are separate entries. In a JSON editor use the escaped paths from the file. Reconnect or restart the client. Ask it to call `status`. Check for `bridge_version: 3.32`. With the game closed, expect `bound: false`, `ready: false` and a reason ending in `found 0.` An older server can also have ten tools. If its version differs, update the client paths and reconnect.
2. Double-click **`Play-Test.cmd`**. This keeps saves, Nickel mod settings and the assembly cache inside `playtest-profile` in the rig folder. Steam integration is disabled for this launch. Nickel may still check for mod updates. **Running the optional `Start-Cobalt.ps1` without flags opens your regular save.**

   **New test profiles start windowed.** The launcher writes `{"fullscreen":false}` to `Settings.json` only when it creates the `playtest-profile` folder. In an existing test folder, it leaves settings alone even if the file is missing. If the launcher doesn’t recognize the folder, keep it intact and extract the ZIP elsewhere.

3. **On a fresh test launch, look for Select Profile with three empty slots.** The window can be called **Nickel**. Keep it in front and uncovered. Try this prompt.

   > Call cobalt_game status. If Nickel is attached but behind another window, try focus once. Then observe and tell me what you see. Do not click or send keys yet.

   If Windows refuses the focus request, use Alt+Tab to select Nickel yourself. Keep other windows clear of the game, then ask the pilot to call `status` and `observe` again.

   **Before the first click**, compare the returned image with the game window. If they disagree, stop input and follow [Troubleshooting](#troubleshooting). Confirm you used `Play-Test.cmd`, `status` reports `launch_mode: nickel` and the slots match your test profile. Nickel alone cannot confirm the save location. If you see `vanilla`, an unexpected occupied slot or a different run, stop. Save and close the other game when ready and relaunch with `Play-Test.cmd`.

   Profile selection uses images. An early `observe_text` can report a missing state file here. Once you’ve checked the image and save, approve play and choose an empty slot. Skip **Import** for a clean test. If the last Nickel prompt returns `accepted_pending`, wait for CAT’s first line and try `observe_text` without repeating the click.

4. The game and helper share the desktop's mouse and keyboard. Give the pilot exclusive use of that desktop while it plays. Use **Save + Exit** to finish.

The ten tools are `focus`, `status`, `observe`, `observe_text`, `hover`, `click`, `key`, `scroll`, `advance` and `recover_input`. Your AI client may send game images and dialogue to your provider. Keep setup logs, paths, saves and receipts private. Share only the untouched download.

## Playing in a virtual machine

A VM is optional. The **host** is your everyday computer. The **guest** is the Windows desktop inside the VM. The game needs to stay in front on the guest while you use the host.

**With the public ZIP**, the simplest setup is to run the MCP client inside the guest too.

1. Follow [Install](#install) inside the guest. Install Cobalt Core and Python there, extract the ZIP to the guest’s local disk and run `Setup.cmd`.
2. In the guest’s MCP client, use the guest’s `mcp.generated.json`. Follow [Connect and launch](#connect-and-launch) with `Play-Test.cmd`. Copying those paths into a host client won’t connect it to the guest.
3. Before handing over control, ask the pilot to call `status` and `observe` without clicking. Confirm the guest shows the expected test profile. Watch the first approved action and check that only the guest responds.
4. Keep the guest signed in and unlocked, the host awake and the game visible inside the guest. If the pilot loses focus, bring the game forward in the guest and request a fresh observation before another move.

We completed [two full 3.31 runs](FLIGHTS.md) in a Windows 11 guest on VMware Workstation. Our client ran on the host through a separate relay that the ZIP doesn’t include. We also observed play with the VMware viewer minimized on the host.

**To try background play**, minimize the VMware viewer on the host and leave the game in front inside the guest. Ask the pilot to check for a fresh image before continuing. We haven’t tested closing the viewer, locking the guest or letting the host sleep.

## Decision time

The rig gives players up to **five minutes (300 seconds)** to act on a
verified combat text observation. This applies in every text mode, with
Assist on or off. Images and other screens keep their 60-second limit.
This setting controls how long a one-use token can be accepted. It does
not pause the game, extend a model request or reserve a provider cache.

To change it for a player, edit `rig-config.json` beside `Setup.cmd` with
a text editor. Keep your existing `game_exe` value. Add a comma after
the preceding field and enter `combat_receipt_seconds` as a whole number
from 15 through 900, without quotes. This example gives ten minutes.

```json
{
  "game_exe": "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Cobalt Core\\CobaltCore.exe",
  "combat_receipt_seconds": 600
}
```

Save the file and restart the Cobalt MCP server in your client. Check the
`observe_text` tool description for the active limit. Remove just the
new field and its separating comma to restore five minutes. Setup keeps
an explicit value on reruns. Each installation has its own setting.

The bridge still checks for a current export and the same board before
acting. A newer observation replaces your token. After a refusal, read
again and use the new token. In an upgrade or reward menu, click the
printed `target_id` such as `card:123`. The integer `card_id` is for cards
in your combat hand. If a click was accepted and the next screen is
uncertain, observe the result before making another decision.

## Troubleshooting

| What you see | What to do |
| --- | --- |
| Missing file, changed file, or no setup button | Use Extract All on the complete **Setup 2** ZIP in a new folder. The first 3.25 ZIP uses a different PowerShell setup. |
| Python missing | Install standard x64 Python 3.14 with pip. If you have multiple Pythons, try the explicit interpreter option below. |
| Nickel one folder too deep | The final path must be `Nickel\Nickel.exe` beside `Setup.cmd`. For `Nickel\Nickel\Nickel.exe`, rename the outer folder first, then move its entire inner `Nickel` beside `Setup.cmd`. |
| Wrong or incomplete Nickel | Preserve that folder or ZIP elsewhere. Use the exact 1.21.3 Windows ZIP above. The two EXEs alone are insufficient. |
| Package install failed | Check PyPI access and available space, then rerun setup. A failed check may leave `.venv` and Nickel for retry. Review `setup-log.txt` locally. |
| Game already open | Save and exit it. Launch options can't switch an open game's save. |
| No tools or no live image | Verify the generated command and each argument, reconnect the client, and confirm only one game is running from this folder. Close the setup console after PASS. Switch to Nickel if Steam is covering the game. |
| "Another window overlaps the game" but nothing looks in the way | Check for always-on-top indicators such as a dictation overlay. Hide the indicator if convenient, or move the windowed game clear of it. Bring the game to the front, then call `status()` and `observe()` again. |
| A screenshot still shows loading or the previous menu while the game has moved on | Pause the pilot. A click may have landed. Never repeat it to test the picture. Switch the game to windowed mode yourself and request a fresh `observe()`. Check that the image follows a visible change, such as a menu highlight, before resuming. On supported screens, `observe_text()` can help check the current scene. |
| Broken environment or moved folder | Extract into a fresh folder and set up there. Update your client's paths. Keep any previous playtest profile. |

We reproduced [both symptoms on a Windows desktop](https://github.com/Krahe/Cobalt-Core-MCP/issues/1) with 3.31. Clearing the overlay fixed the overlap warning, but fullscreen captures still showed a loading bar after Continue worked.

In 3.32 the overlap warning and the note on identical images both offer tips. The overlap check still blocks input. `same_as_previous: true` means two images matched, which can be normal on a still menu. The bridge can’t tell from that alone whether the picture is stale.

**If you cannot reach the display menu**, close the game first. For an existing test profile, open `playtest-profile\Settings.json` inside the extracted rig folder. If `fullscreen` is `true`, change only that value to `false` and relaunch with `Play-Test.cmd`. If the file is missing, leave the folder intact and try a fresh 3.32 installation in a separate folder. Leave your regular save folder alone.

Setup backs up changed exporter and generated configuration files in `setup-backups` and restores them if the local connection check fails. If you uninstall, remove the client entry and keep the test profile and any backups you want before retiring the folder.

## Optional command line

For a local prerequisite check with no download or install, put the Nickel ZIP beside `Setup.cmd` or supply its path. From this folder in PowerShell 7, use your own paths.

```powershell
.\Setup-Windows.ps1 -Check -GameExe 'D:\SteamLibrary\steamapps\common\Cobalt Core\CobaltCore.exe'
```

To install, omit `-Check`. Use `-DownloadNickel` for an explicit download or `-NickelZip 'D:\Downloads\Nickel-1.21.3-Windows.zip'` for a local file. If necessary pass `-PythonExe 'C:\Python314\python.exe'`. For offline setup, also supply `-Wheelhouse 'D:\wheels'` containing all the Windows wheels matching `requirements-windows.lock`. For Python command-line options, run `py -3.14 -I -B -X utf8 .\setup_windows.py --help`. The PowerShell option `-PythonExe` selects the interpreter. With Python, select it directly in the command.

To repeat just the local MCP check with the game closed, run `.\.venv\Scripts\python.exe -B .\check_mcp.py`. A `lifespan` warning on stderr can accompany a passing check. Keep stderr separate from the protocol on stdout.

## Your first loop

On a verified title screen, `observe_text` can list Play, Continue or Save + Exit. Left-click only the listed `target_id` you want. Use an image for the profile picker and any overlays. A failed text read invalidates the previous token.

For optional combat help, ask your pilot to call `observe_text(mode="accessible", assist=true)` on a settled turn. The [pilot guide](PILOT.md#optional-assist) shows how to interpret the extra lines.

Nickel can ask about GitHub and NexusMods update checks after you press Play.
Choose **Remind Later** to try the game without making an account decision.
The opening transition can take a while. If the screen goes dark, wait for
CAT to appear and observe again. Never repeat a click that was accepted.

**Tutorial.** Read CAT’s instruction. Use the single printed TARGET as
`target_id` with that frame’s `frame_token`. For example, when the text
shows `TARGET tutorial:card`, call `click(frame_token=..., target_id="tutorial:card")`.
This plays the card CAT highlighted. The target does not give the card’s name. If you want to see it, use an image and then get a fresh text frame before clicking. Each prompt needs its own decision.
`advance` handles dialogue only. It stops at the tutorial. If the instruction
is still appearing, wait briefly and read again. Use an image if needed.

**Transitions and results.** A verified map exit waits through the title
sequence. An animated screen can still require a fresh observation.
The Duplitron confirmation names the copies. At the top of the results
page read the crew, ship, difficulty, time, turns, hull damage and seed.
Use an image for the full inventory. Progress and unlocks have a Continue
target when the native button is enabled. If the Vault offers only unwatched memories, watching one can unlock the route to results. Decide before launch whether the pilot may watch one.

For playing tips and recovery, see the [pilot guide](PILOT.md). If a step fails, [report the first problem](TESTING.md#reporting-a-problem).
