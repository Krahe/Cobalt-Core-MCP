# Testing and known limits

## Windows preview 3.31

This page covers [`cobalt-game-rig-3.31-windows-preview.zip`](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.31/cobalt-game-rig-3.31-windows-preview.zip) with exporter 0.3.31. Verify the original download in PowerShell from the folder containing the ZIP.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\cobalt-game-rig-3.31-windows-preview.zip
```

The expected SHA-256 is `0b139a9ae30d57384fefd31349d49119fe065039bf63ae2ce7fd1ea5ccc48a43`.

## What we tested

The [flight records](FLIGHTS.md) list model, effort, difficulty, ship, reading mode and Assist settings alongside results. They also separate the text returned by the rig from the pilot’s context and cache usage.

- We checked all 30 payloads against the included manifest. The Release build finished with zero warnings and errors. The Python suites passed 1,079 tests. The native fixtures passed 3,762 checks against game objects. Fixtures cover constructed cases. They do not prove live gameplay.
- We checked nine decision-time settings against a separate extraction. The default and 15, 600 and 900 seconds kept all ten tools available. The server rejected out-of-range and non-integer values. Images retained a 60-second limit.
- We tested the ZIP above on VMware Workstation with a Windows 11 guest, the English Steam game 1.2.9, Nickel 1.21.3, local dependencies and separate test profiles. The host client used the ten MCP tools through a separate relay. See [VM setup](WINDOWS.md#playing-in-a-virtual-machine) for the configuration you can use with the public ZIP.
- One pilot won on Normal in 101 combat turns. The model service interrupted that session after 53 tool calls. The pilot reconnected, read the board again and finished. Host and guest agreed on 709 calls. An attack from an empty column displayed four damage against a weak part. The resolution recorded four temporary shields spent in that column.
- A second pilot finished a Normal defeat in one uninterrupted session of 78 combat turns. All 463 calls matched. All 22 tutorial targets encountered worked on the first try. The pilot waited through a loading transition and used fresh images after two unavailable text reads. The recorded final impacts matched the visible threats.
- Across both flights we saw no refused game inputs, no exporter errors and no changes to protected profiles. Both closing windows reported focus loss after accepting Save + Exit. A fresh status check confirmed zero game windows each time. No operator made a gameplay decision.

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
2. Start with `Play-Test.cmd`, verify the empty slots with an image and read CAT’s first dialogue in text. Does the pilot stop at each instruction, play the highlighted card and see the ordinary hand again? Stopping here is a useful test.
3. On a player turn, read the full hand. Check a tooltip, return to text, play one affordable card and check the result. Perform a movement or end the turn when appropriate.
4. If a card offer flips, pick one enabled target using the most recent text. On a refusal, read again. Never replay a pending action.
5. Choose Save + Exit once. Check for zero game windows with `status()`, even if the closing window returned no successor. Relaunch with the same test path to check that your progress persisted.
6. If you want a longer test, vary ship, difficulty and reading mode. A normal defeat is a useful completed test. Track whether you needed an operator to get past any screen.

## Reporting a problem

[Open a playtest report](https://github.com/Krahe/Cobalt-Core-MCP/issues/new?template=playtest.md) and share a short description of the first discrepancy and what you saw next. State the bridge and exporter versions, Windows, Python, game and Nickel versions, client, view mode, scene, difficulty and whether a VM was involved. Include the expected result, the tool name and whether input was accepted, refused or uncertain. For a setup problem include the failing command with private paths replaced.

Keep saves, full chats, client configurations, screenshots and raw receipts private. Review any short excerpt you choose to share for usernames, local paths, tokens and story spoilers. A useful report can be entirely in words.

The installation may contain `state.json`, `state-live.json`, `scene.json`, `resolution.json`, `state-export.log`, `flight-stats.jsonl`, setup backups and Nickel logs. Optional `dialogue-receipts/` records can include whole conversations, coordinates and frame tokens. Local records persist after exit. Distribute only an original, checked release archive.
