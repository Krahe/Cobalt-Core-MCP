# Cobalt Core MCP on Windows

**Windows release · Setup 2 · Bridge 3.50 · HuginStateExport 0.3.50**

[Install](#install) · [Optional pilot journals](#optional-pilot-journals) · [Connect and launch](#connect-and-launch) · [Virtual machines](#playing-in-a-virtual-machine) · [Decision time](#decision-time) · [Troubleshooting](#troubleshooting) · [Your first loop](#your-first-loop) · [Pilot guide](PILOT.md)

## Install

[Download the 3.50 Windows ZIP](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.50/cobalt-game-rig-3.50-windows-preview.zip) and [verify its SHA-256](TESTING.md#windows-release-350) before extracting it. The ZIP includes `START-HERE.txt` and `QUICKSTART-WINDOWS.md`. For the original 3.25 release, use [these instructions](WINDOWS-3.25.md).

**Where will your AI client run?** Install the game tools on the Windows desktop that runs Cobalt Core. Choose one connection.

| Where the client runs | What to use |
| --- | --- |
| On the same desktop as the game, including inside a VM | Follow this page. Use `cobalt_game` from `mcp.generated.json` beside `Setup.cmd`. |
| On a Windows host while the game runs in a Windows VM | Follow the [Game VM Relay guide](VM-RELAY.md). You’ll also need the [optional Relay 0.1.22 ZIP](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.50/Game-VM-Relay-0.1.22-Windows-x64.zip). The host client uses `cobalt_vm` from the host’s `cobalt-vm.json`. |

**Upgrading from an older version?** Extract 3.50 into a new folder and run `Setup.cmd` there. Connect your client to the new installation. It starts with a fresh test profile. Keep the old folder to revisit its saves and journals. If you use the relay, [update both ends](VM-RELAY.md#downloads-and-requirements).

**Before you start**, check these four things.

- **Windows x64 with Cobalt Core installed.** The [3.39 flights](TESTING.md#windows-preview-339) used English Steam 1.2.9. Leave the game where it is. Save and exit Cobalt Core and quit Nickel.
- **[Python 3.14 for Windows](https://www.python.org/downloads/windows/)**. Choose the standard x64 (64-bit) installer with pip and the launcher, or add Python to PATH. The package lock targets regular CPython 3.14 on x64. ARM64, 32-bit and free-threaded Python builds use different packages.
- **Nickel 1.21.3 for Windows.** Setup can download the mod loader with your permission. For offline setup, have its ZIP and the [locked Python wheels](#install-without-guest-internet) ready.
- **An AI client with local stdio MCP and image support** to play. You can check setup before connecting a client. The rig doesn't provide a model or ask for an API key.

1. Use **Extract All** on the rig ZIP. Choose a fresh, writable local folder such as `C:\Games\CobaltMCP`. Keep this separate from the Steam game, your saves and any existing mod setup. Open the folder containing `Setup.cmd` and `START-HERE.txt`.
2. Double-click **`Setup.cmd`**. If asked where the game is, use Steam → Library → right-click Cobalt Core → Manage → Browse local files. Right-click `CobaltCore.exe`, select **Copy as path**, paste it in the setup window and press Enter. Quotes are fine.
3. **Nickel is required.** It loads the included state exporter so the helper can read the live game. Press **Y** when asked to download the official [Nickel 1.21.3 Windows package](https://github.com/Shockah/Nickel/releases/tag/release/1.21.3) (about 38 MB). Setup verifies the archive and installs it locally. You can also put [Nickel-1.21.3-Windows.zip](https://github.com/Shockah/Nickel/releases/download/release/1.21.3/Nickel-1.21.3-Windows.zip) **beside** `Setup.cmd` before running it. Leave the ZIP intact. A complete existing `Nickel` folder here takes priority and must match this version.
4. Let setup install the hash-checked wheels from PyPI into `.venv`, including MCP 1.30.0, Pydantic 2.13.4 and Pillow 13.0.0. It copies the exporter to the local Nickel folder. On a fresh install, look for **PASS | Local bridge check connected 10 tools. Game closed as expected.** This checks the local bridge. You still need to connect your client.

Setup uses the current Windows account. You don’t need PowerShell 7, a .NET SDK or a separate mod manager for the buttons. The ZIP omits the game, Nickel and Python. Setup leaves Steam, your client configuration and saves alone.

## Optional pilot journals

**Skip this step for the default ten tools.** With journals off, `Play-Test.cmd` uses the separate `playtest-profile` in this folder. You can try that first and choose a pilot later.

With the game closed, double-click **`Choose-Pilot.cmd`** after setup and before connecting the client. Type **N** and enter a pseudonymous callsign, pick an existing pilot by number from the local list, or type **OFF** to return to the original test save. Each new pilot starts fresh in `pilots/<id>/playtest-profile`. Selecting an existing one resumes that pilot’s save and journal. The same model can fly under different callsigns.

Press Enter to decline scrapbook images. Choose **Y** only if you want this pilot to save and recall game pictures. This choice controls the scrapbook. Ordinary game images can still reach your model provider.

The bridge keeps the pilots’ journals separate. It stores them locally without encryption in `pilots/<id>/journal/journal.sqlite3`. Pilot selection does not create a Windows sandbox. A person or another tool with file access can read them. Journal calls can send notes and pictures through your client to its provider. Keep personal information, paths, receipts and secrets out of entries. Switching pilots or choosing OFF preserves existing records.

Each pilot can keep 2,000 entries, including automatic flight records, and 64 MiB of pictures up to 4 MiB each. Nothing is automatically erased when a limit is reached. To start a new notebook and save, choose a new callsign. A new ZIP in a different folder also starts fresh. Keep the old installation if you want to revisit those pilots.

**After every selection**, wait for the local check to pass. The selector replaces `mcp.generated.json`. For a local client, repeat [Connect and launch](#connect-and-launch) with the new entry, even if you picked the same pilot or switched off. For a host client, [reopen the relay](VM-RELAY.md#reconnect-or-change-pilots) and keep the host entry. Start a fresh chat to avoid carrying the previous pilot’s conversation into the next flight. Check any separate memory features in your client.

See the [pilot guide](PILOT-REFERENCE.md#three-journal-tools) for entries, result records and pictures.

For long runs, [optional zone handoffs](../src/cobalt/ZONE-HANDOFF.md) let the pilot write a letter for the next part of the run. Automatic handoffs are off by default and need client support. You can use them with journals off.

### Choose a journal picture

With pictures enabled, the bridge keeps the last eight eligible game images in memory for this connection. You can save a moment after the game has moved on.

1. Call `read_journal(kind="recent_photos")` for a text list, newest first. Leave out `query` and `before`.
2. Pick a `photo_id` from the list. If you need another look, `journal_photo(photo_id="…")` sends that picture to the model again.
3. Call `write_journal(kind="highlight", text="…", photo_id="…")`. Saving uses up the temporary ID and returns a text confirmation without resending the picture. Use `journal_photo(entry_id=…)` with the saved entry’s ID to see it later.

Give `journal_photo` exactly one ID. Eight newer offers expire an older ID, and disconnecting clears unsaved offers. Only pictures you save as highlights enter the on-disk journal. Your client may keep its own copies. A journal picture gives no live input token.

## Connect and launch

These steps connect a client on the game desktop. If your client runs on the host and your game runs in a VM, continue with [Game VM Relay setup](VM-RELAY.md).

1. Open **`mcp.generated.json`** in a text editor. Copy the **whole `cobalt_game` entry** into your client’s local MCP settings. Replace the old entry if you have one and keep your other servers. Leave the generated file and packaged guides unchanged. The launcher checks them. In a client with separate fields, choose **stdio** and enter each argument separately. This example uses `C:\Games\CobaltMCP`.

   | Field | Example value |
   | --- | --- |
   | Name | `cobalt_game` |
   | Command | `C:\Games\CobaltMCP\.venv\Scripts\python.exe` |
   | First argument | `-B` |
   | Second argument | `C:\Games\CobaltMCP\bridge.py` |
   | Third argument, named pilot only | `--pilot` |
   | Fourth argument, named pilot only | Copy the generated value exactly, including after a switch. |

   Use the actual paths and arguments from your file. In JSON, keep the escaped backslashes. **Reconnect and start a fresh chat.** Ask for `status`. Check for `bridge_version: 3.50`. Expect 10 tools by default. A named pilot has 13 tools and a `journal` section showing `pilot` and `photos`. Verify both. With the game closed, zero game windows and `ready: false` are normal. Stop if you see the wrong pilot or version.

2. Double-click **`Play-Test.cmd`**. This keeps saves, Nickel mod settings and the assembly cache in the selected test profile. Steam integration is disabled for this launch. Future launches reuse this profile.

   **New profiles skip Nickel’s GitHub and NexusMods setup prompts.** Play-Test creates both update sources with checks off in this test profile’s private mod storage. To opt in, open Mod Settings for the profile and enable the source you want. Existing profiles, other pilots and your regular game keep their own settings. This preference is separate from the dependency downloads during installation.

   **New test profiles start windowed.** The launcher writes `{"fullscreen":false}` to `Settings.json` only when it creates the `playtest-profile` folder. In an existing test folder, it leaves settings alone even if the file is missing. If the launcher doesn’t recognize the folder, keep it intact and extract the ZIP elsewhere.

3. **On a fresh test launch, look for Select Profile with three empty slots.** The window can be called **Nickel**. Keep it in front and uncovered. Try this prompt.

   > Call cobalt_game status. If Nickel is attached but behind another window, try focus once. Then observe and tell me what you see. Do not click or send keys yet.

   If Windows refuses the focus request, use Alt+Tab to select Nickel yourself. Keep other windows clear of the game, then ask the pilot to call `status` and `observe` again.

   **Before the first click**, compare the returned image with the game window. If they disagree, stop input and follow [Troubleshooting](#troubleshooting). Confirm you used `Play-Test.cmd`, `status` reports `launch_mode: nickel` and the slots match your test profile. Nickel alone cannot confirm the save location. If you see `vanilla`, an unexpected occupied slot or a different run, stop. Save and close the other game when ready and relaunch with `Play-Test.cmd`.

   Profile selection uses images. An early `observe_text` can report a missing state file here. Once you’ve checked the image and save, approve play. For a new test, choose an empty slot. Skip **Import** for a clean test. If the last Nickel prompt returns `accepted_pending`, wait for CAT’s first line and try `observe_text` without repeating the click.

4. The game and helper share the desktop's mouse and keyboard. Give the pilot exclusive use of that desktop while it plays. Use **Save + Exit** to finish.

The ten default tools are `focus`, `status`, `observe`, `observe_text`, `hover`, `click`, `key`, `scroll`, `advance` and `recover_input`. Your AI client may send game images and dialogue to your provider. Keep setup logs, paths, saves and receipts private. Share only the untouched download.

### Resume the same pilot

1. Keep the same folder and pilot selected. If you haven't changed pilots, reuse the current client entry. After a switch, replace the entire local entry or [reopen the VM relay](VM-RELAY.md#reconnect-or-change-pilots). Check the callsign with `status` before launch.
2. Use `Play-Test.cmd`. A returning profile may open on the title screen. If you need to check the slot, use **Profile Select**. Keep existing slots intact and skip **Import**.
3. After you finish a loop, **Continue** can still show the previous loop and jump. It may lead to [Begin Timeloop](#choose-your-crew), sometimes after a Nickel prompt, or resume a game in progress. A finished defeat can show the score again with a different elapsed time. Verify the expected profile first, then inspect the next screen. Stop on a mismatch. Leave **Abandon Run** alone.
4. To record an outcome, ask for `observe_text` at the top of the final score screen. After **Save + Exit**, check for zero game windows with `status`. A named pilot can still use [the journal](PILOT-REFERENCE.md#three-journal-tools) until you disconnect the MCP server.

## Playing in a virtual machine

A VM is optional. The **host** is your everyday computer. The **guest** is the Windows desktop inside the VM. Install the game, Python and the 3.50 game tools on the guest’s local disk. Run `Setup.cmd` there and choose a pilot if desired.

- **Client in the guest** — Use the guest’s `mcp.generated.json` and follow [Connect and launch](#connect-and-launch). This setup needs only the game ZIP.
- **Client on the Windows host** — Use [Game VM Relay 0.1.22](VM-RELAY.md). Extract the relay locally on both computers, pair them through a dedicated read/write folder and use the host’s `cobalt_vm` entry. Keep the guest’s generated paths in the guest.

**Viewing a remote Windows desktop from Linux?** If your AI client runs inside that Windows desktop too, use the game ZIP there. Your laptop can simply display the session. The optional host relay requires Windows on both ends.

Use `Play-Test.cmd` inside the guest. Before authorizing input, compare the pilot’s first image with the VM screen and check the save. Watch the first approved action and verify that only the guest responds. Keep the host awake, the guest signed in and unlocked, and the game in front inside the guest.

**To try background play**, minimize the VMware viewer and ask for a fresh image before continuing. Earlier [3.31 and 3.33 flights](FLIGHTS.md) used VMware Workstation with a different host connection. See [3.50 testing and limits](TESTING.md#windows-release-350) for evidence about this release.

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

Save the file and restart the Cobalt MCP server in your client. With the
relay, [reconnect both ends](VM-RELAY.md#reconnect-or-change-pilots). Check the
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
| Continue mentions the last jump after a victory or defeat | [Check the selected pilot and slot](#resume-the-same-pilot). The title alone cannot tell you which screen comes next. |
| Wrong pilot or tool count | Close the game. Check your choice in `Choose-Pilot.cmd`. Replace the entire local entry or [reopen the relay](VM-RELAY.md#reconnect-or-change-pilots). Start a fresh chat and verify `status` before launching. |
| Host client cannot connect to the game VM | Check the [relay troubleshooting table](VM-RELAY.md#troubleshooting). The host needs its own generated entry and a fresh guest connection. |
| No tools or no live image | Verify the generated command and each argument, reconnect the client, and confirm only one game is running from this folder. Close the setup console after PASS. Switch to Nickel if Steam is covering the game. |
| "Another window overlaps the game" but nothing looks in the way | Check for always-on-top indicators such as a dictation overlay. Hide the indicator if convenient, or move the windowed game clear of it. Bring the game to the front, then call `status()` and `observe()` again. |
| A screenshot still shows loading or the previous menu while the game has moved on | Pause the pilot. A click may have landed. Never repeat it to test the picture. Switch the game to windowed mode yourself and request a fresh `observe()`. Check that the image follows a visible change, such as a menu highlight, before resuming. On supported screens, `observe_text()` can help check the current scene. |
| Broken environment or moved folder | Extract into a fresh folder and set up there. Update your client's paths. Keep any previous playtest profile. |

We reproduced [both symptoms on a Windows desktop](https://github.com/Krahe/Cobalt-Core-MCP/issues/1) with 3.31. Clearing the overlay fixed the overlap warning, but fullscreen captures still showed a loading bar after Continue worked.

Since 3.32 the overlap warning and the note on identical images both offer tips. The overlap check still blocks input. `same_as_previous: true` means two images matched, which can be normal on a still menu. The bridge can’t tell from that alone whether the picture is stale.

**If you cannot reach the display menu**, close the game first. For an existing test profile, open `playtest-profile\Settings.json` inside the extracted rig folder, or `pilots/<id>/playtest-profile/Settings.json` for the selected pilot. If `fullscreen` is `true`, change only that value to `false` and relaunch with `Play-Test.cmd`. If the file is missing, leave the folder intact and try a fresh 3.50 installation in a separate folder. Leave your regular save folder alone.

Setup backs up changed exporter and generated configuration files in `setup-backups` and restores them if the local connection check fails. If you uninstall, remove the client entry and keep the test profile, `pilots` folder and any backups you want before retiring the folder.

## Install without guest internet

The relay supplies its own runtime. Cobalt Core MCP also needs the game, standard Python 3.14 x64, Nickel and the Python packages below on the Windows guest. For a guest without internet, install the game and Python first.

On a connected Windows x64 computer with standard Python 3.14, extract the same game rig ZIP. Open PowerShell in the folder containing `Setup.cmd`. Download the [Nickel 1.21.3 Windows archive](https://github.com/Shockah/Nickel/releases/download/release/1.21.3/Nickel-1.21.3-Windows.zip) and keep it zipped. Fetch the matching Python wheels with this command.

```powershell
py -3.14 -I -m pip --isolated --disable-pip-version-check download --index-url https://pypi.org/simple --only-binary=:all: --require-hashes -r .\requirements-windows.lock -d .\wheels
```

Copy the Nickel ZIP and the whole `wheels` folder beside `Setup.cmd` in the guest’s local extraction. Keep the relay’s pairing folder separate. Open PowerShell there in the game rig folder and run the following with the game closed.

```powershell
py -3.14 -I -B -X utf8 .\setup_windows.py --nickel-zip .\Nickel-1.21.3-Windows.zip --wheelhouse .\wheels
```

If Steam discovery misses your game, add `--game-exe 'D:\SteamLibrary\steamapps\common\Cobalt Core\CobaltCore.exe'` with your actual path. If you use Python without the launcher, replace `py -3.14` in both commands with the full path to your Python 3.14 interpreter, for example `& 'C:\Python314\python.exe'`.

Wait for the local bridge check to pass. Then [connect and launch](#connect-and-launch).

## Optional command line

For test saves, use **`Play-Test.cmd`**. The optional `Start-Cobalt.ps1` stops without an explicit save choice. It accepts `-UseRegularSave` for your regular save or `-SavePath` for a custom path and refuses to run while a named pilot is selected.

For a local prerequisite check with no download or install, put the Nickel ZIP beside `Setup.cmd` or supply its path. From this folder in PowerShell 7, use your own paths.

```powershell
.\Setup-Windows.ps1 -Check -GameExe 'D:\SteamLibrary\steamapps\common\Cobalt Core\CobaltCore.exe'
```

To install, omit `-Check`. Use `-DownloadNickel` for an explicit download or `-NickelZip 'D:\Downloads\Nickel-1.21.3-Windows.zip'` for a local file. If necessary pass `-PythonExe 'C:\Python314\python.exe'`. For offline setup, also supply `-Wheelhouse 'D:\wheels'` containing all the Windows wheels matching `requirements-windows.lock`. For Python command-line options, run `py -3.14 -I -B -X utf8 .\setup_windows.py --help`. The PowerShell option `-PythonExe` selects the interpreter. With Python, select it directly in the command.

To repeat just the local MCP check with the game closed, run `.\.venv\Scripts\python.exe -B .\check_mcp.py`. A `lifespan` warning on stderr can accompany a passing check. Keep stderr separate from the protocol on stdout.

## Your first loop

On a verified title screen, `observe_text` can list Play, Continue or Save + Exit. Left-click only the listed `target_id` you want. Use an image for the profile picker and any overlays. A failed text read invalidates the previous token.

**Try Standard with Assist for a first flight.** A fresh Nickel attachment starts in Standard with Assist off. Its first `status` reply includes a short reading guide and a sample firing lane. Use a fresh observation to see your actual board. Ask for `observe(assist=true)` on an image screen or `observe_text(mode="standard", assist=true)` on a text screen. [Assist](PILOT-REFERENCE.md#optional-assist) shows aim, movement previews and incoming cannon damage before shields. When Evade is available, compare a step left with a step right. The preview keeps enemy firing lanes fixed. You can also preview [the next Gemini weapon swap](PILOT-REFERENCE.md#gemini-weapon-swaps) and [repairs after a boss win](PILOT-REFERENCE.md#boss-repairs).

**Try a movement check.** When a card starts with a move, look for `MOVE now`. Ask your pilot where the cannon would line up, which way the card faces and what happens after the move. After an approved play, compare the next frame with the preview. See [how to compare movement cards](PILOT-REFERENCE.md#compare-movement-cards).

Use `mode="accessible"` to repeat current rules and target IDs or `mode="compact"` to shorten repeated information. A valid mode requested on an image-only screen takes effect on the next supported text screen. The failed text read gives no input token. Call `observe()` for the picture. Check `text_mode` and `assist` with `status`. For a one-time refresher, call `observe_text(full=true)` and use the new token. This keeps your reading mode.

On new test profiles, wait for CAT after pressing Play. If an older profile
shows an update prompt, **Remind Later** leaves the decision open. Check
the current picture and click the center of the button. The transition
can take a while. If the bridge reports `accepted_pending`, observe again
before deciding what to do. Never repeat an accepted click.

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

### Choose your crew

On **Begin Timeloop**, ask for `observe_text()` to see the current crew, ship, difficulty and available controls. Use each printed `target_id` with that frame’s token. If all three crew slots are full, remove a selected crew member before choosing a replacement. Read the updated targets after each change.

**CLEAR** also resets the ship to Artemis. Check the ship and difficulty again before approving **START RUN**. Its target appears only with three crew and an unlocked ship. If a mod prompt covers the screen, switch to `observe()` and inspect it before continuing.

For playing tips and recovery, see the [pilot guide](PILOT.md). If a step fails, [report the first problem](TESTING.md#reporting-a-problem).
