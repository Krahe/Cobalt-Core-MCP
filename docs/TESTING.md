# Testing and known limits

## Windows preview 3.32

This page covers [`cobalt-game-rig-3.32-windows-preview.zip`](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.32/cobalt-game-rig-3.32-windows-preview.zip) with exporter 0.3.32. Verify the original download in PowerShell from the folder containing the ZIP.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\cobalt-game-rig-3.32-windows-preview.zip
```

The expected SHA-256 is `b6c6e54fc7b383a3818b58518a1ba0f9b4649e73deb048452eb575f1776d1b07`.

## What we tested in 3.32

We tested the release ZIP on a Windows desktop with the English Steam game 1.2.9, Python 3.14.3 x64 and the official Nickel 1.21.3 Windows ZIP placed beside `Setup.cmd`. The test ended at the first ordinary hand. The full flights below used 3.31.

- **Setup and launch.** In a fresh folder, setup connected all ten tools with the game closed. We connected a local stdio client using the generated configuration. `Play-Test.cmd` opened a new profile in a 1920 × 1080 window.
- **First picture.** Windows refused the pilot’s first focus request. After we brought Nickel to the front, the image showed three empty slots. The highlight followed a hover, and selecting an empty slot changed the image to the title menu.
- **Tutorial.** The last Nickel update prompt returned `accepted_pending` while CAT was starting up. We waited for dialogue and read again without repeating the click. All seven tutorial targets worked on the first try. The three visible cards matched the text, and their IDs matched the hand shown by the game’s UI data.
- **Save protection.** Save + Exit left zero game windows. All 44 files in the regular profile matched their pre-install hashes. Running the profile setup step again preserved all 21 files in the test profile.
- **Offline checks.** All 1,083 Python tests and 3,762 native assertions passed. We verified the size and SHA-256 of every file listed in the ZIP manifest.

## Earlier flights on 3.31

The [3.31 test report](https://github.com/Krahe/Cobalt-Core-MCP/blob/v3.31/docs/TESTING.md#what-we-tested) covers the original ZIP checks and two full flights in a Windows 11 guest on VMware Workstation. Glass Wing won on Normal in 101 combat turns. Ashwing lost in 78 turns. Neither flight had refused inputs, exporter errors or changes to protected profiles. See the [flight records](FLIGHTS.md) for pilot settings and token counts and [VM setup](WINDOWS.md#playing-in-a-virtual-machine) for the separate relay used in those tests.

## Host desktop check on 3.31

We also tried the 3.31 ZIP on a 3440 × 1440 Windows desktop. Both fresh installations connected all ten tools. In fullscreen, a verified Continue action changed the live menu state while the captured image stayed byte-for-byte identical. A transparent cursor overlay separately triggered the overlap check. Disconnecting the overlay cleared the warning but left the picture stale.

At 1920 × 1080 in windowed mode, a menu highlight moved in fresh captures and all seven CAT targets worked on the first try through the first ordinary hand. A separate new test profile also opened windowed when initialized with only `{"fullscreen":false}`. That’s the setting 3.32 now writes when creating a test folder. See [Windows troubleshooting](WINDOWS.md#troubleshooting) for existing profiles.

## Limits worth knowing

- Use images for profile selection, title overlays, some transitions, artwork, unreported badges and a full or scrolled results inventory. Text may be unavailable while the screen is changing. Wait and observe again. A pending input may already have worked.
- After a ship shuffle, the stock ship description can disagree with the current layout. Use the live `parts` under `YOU` and Assist’s `AIM now` to aim.
- Assist describes the current position. Several shots can change a lane after the first impact. When you see a blocker and uncertain contact, check the part behind it.
- A printed attack can omit conditional effects. Check artifacts such as Piercer. Midrow text describes current positions and base effects. Some objects can be outside the camera.
- A portrait on the next crew selection screen can be hard to read. Look for an explicit unlock announcement before reporting a new crew member.
- Brief combat speech can pass between reads. Simultaneous bubbles have no guaranteed order. Follow a conversation from the top of the returned text.
- This preview still needs tests with other computers, MCP clients, ships, artifacts and difficulties. A fixture checks a constructed case. A live flight covers only what that pilot encountered.
- Long flights can need a context refresh. Record the build and intended next move. Read the current scene again after a handoff.

[3.27 installation tests and flight](https://github.com/Krahe/Cobalt-Core-MCP/blob/v3.27/docs/TESTING.md) and [earlier 3.25 flights](https://github.com/Krahe/Cobalt-Core-MCP/blob/v3.25/docs/TESTING.md) used a different build.

## A short independent check

1. Use a fresh directory, a separate save and the commands in [Windows setup](WINDOWS.md). Confirm the ten tools with the game closed.
2. Start with `Play-Test.cmd`. Check that the new test profile opens windowed and that the image matches the three empty slots on screen. If they disagree, stop. Otherwise, follow [the first launch steps](WINDOWS.md#connect-and-launch) and read CAT’s dialogue in text. Does the pilot follow each highlight through the first ordinary hand? Stopping here is a useful test.
3. On a player turn, read the full hand. Check a tooltip, return to text, play one affordable card and check the result. Perform a movement or end the turn when appropriate.
4. If a card offer flips, pick one enabled target using the most recent text. On a refusal, read again. Never replay a pending action.
5. Choose Save + Exit once. Check for zero game windows with `status()`, even if the closing window returned no successor. Relaunch with the same test path to check that your progress persisted.
6. If you want a longer test, vary ship, difficulty and reading mode. A normal defeat is a useful completed test. Track whether you needed an operator to get past any screen.

## Reporting a problem

[Open a playtest report](https://github.com/Krahe/Cobalt-Core-MCP/issues/new?template=playtest.md) and share a short description of the first discrepancy and what you saw next. State the bridge and exporter versions, Windows, Python, game and Nickel versions, client, view mode, scene, difficulty and whether a VM was involved. Include the expected result, the tool name and whether input was accepted, refused or uncertain. For a setup problem include the failing command with private paths replaced.

Keep saves, full chats, client configurations, screenshots and raw receipts private. Review any short excerpt you choose to share for usernames, local paths, tokens and story spoilers. A useful report can be entirely in words.

The installation may contain `state.json`, `state-live.json`, `scene.json`, `resolution.json`, `state-export.log`, `flight-stats.jsonl`, setup backups and Nickel logs. Optional `dialogue-receipts/` records can include whole conversations, coordinates and frame tokens. Local records persist after exit. Distribute only an original, checked release archive.
