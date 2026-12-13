# Testing and known limits

## Windows preview 3.27

This page covers [`cobalt-game-rig-3.27-windows-preview.zip`](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.27/cobalt-game-rig-3.27-windows-preview.zip) with exporter 0.3.27. Verify the original download in PowerShell from the folder containing the ZIP.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\cobalt-game-rig-3.27-windows-preview.zip
```

The expected SHA-256 is `02112ee78ff169a026e86c2c12ef7e58a97a8139f73fdabb3f6c858ea1ed1815`.

## What we tested

- Release build against Cobalt Core 1.2.9 and Nickel 1.21.3 on Windows x64 with English text. All 29 payload files matched the included manifest. The build finished without warnings or errors. The Python suites passed 1,022 tests and the native fixtures passed 3,698 assertions. We reran 140 of those tests against an independent extraction.
- Fresh extractions into paths containing spaces and a non-ASCII character. Setup worked with the official download, a local Nickel ZIP and an offline wheel folder. We tested missing prerequisites and declining the download, then repeated successful installations and rechecked all ten tools.
- During a first attempt, the pilot reached the map but Windows occasionally blocked the helper from reading a new scene. We stopped and changed how the exporter replaces files. In a local stress test the rebuilt exporter published 5,000 replacements. All 75,119 reads returned one complete version.
- The Windows VM test used the ZIP above, a new installation, local dependencies and an empty test profile. The client used the ten MCP tools through a VM relay. A different pilot started from profile selection. The pilot won the unseeded first loop on Normal with Artemis in 38:41 over 68 combat turns. All 23 CAT instructions encountered worked with the first printed target. We checked the victory screen, progress, Isaac’s unlock and a normal exit. Host and guest agreed on all 563 tool calls. No exporter errors or changes to protected profiles were detected.

## Limits worth knowing

- Use images for profile selection, the title, some transitions, artwork, unreported badges and a full or scrolled results inventory. Text may be unavailable while the screen is changing. Wait and observe again. A pending input may already have worked.
- After a ship shuffle, the stock ship description can disagree with the current layout. Use the live `parts` under `YOU` to aim.
- A printed attack can omit conditional effects. Check artifacts such as Piercer. Midrow text describes current positions and base effects. Some objects can be outside the camera.
- Brief combat speech can pass between reads. Simultaneous bubbles have no guaranteed order. Follow a conversation from the top of the returned text.
- This preview still needs tests with other computers, MCP clients, ships, artifacts and difficulties. A fixture checks a constructed case. A live flight covers only what that pilot encountered.
- Long flights can need a context refresh. Record the build and intended next move. Read the current scene again after a handoff.

[Earlier 3.25 flights and their coverage](https://github.com/Krahe/Cobalt-Core-MCP/blob/v3.25/docs/TESTING.md) used a different build.

## A short independent check

1. Use a fresh directory, a separate save and the commands in [Windows setup](WINDOWS.md). Confirm the ten tools with the game closed.
2. Start with `Play-Test.cmd`, verify the empty slots with an image and read CAT’s first dialogue in text. Does the pilot stop at each instruction, play the highlighted card and see the ordinary hand again? Stopping here is a useful test.
3. On a player turn, read the full hand. Check a tooltip, return to text, play one affordable card and check the result. Perform a movement or end the turn when appropriate.
4. If a card offer flips, pick one enabled target using the most recent text. On a refusal, read again. Never replay a pending action.
5. Save and exit. Confirm zero windows. Relaunch with the same test path and check that you can continue.
6. If you want a longer test, vary ship, difficulty and reading mode. A normal defeat is a useful completed test. Track whether you needed an operator to get past any screen.

## Reporting a problem

[Open a playtest report](https://github.com/Krahe/Cobalt-Core-MCP/issues/new?template=playtest.md) and share a short description of the first discrepancy and what you saw next. State the bridge and exporter versions, Windows, Python, game and Nickel versions, client, view mode, scene, difficulty and whether a VM was involved. Include the expected result, the tool name and whether input was accepted, refused or uncertain. For a setup problem include the failing command with private paths replaced.

Keep saves, full chats, client configurations, screenshots and raw receipts private. Review any short excerpt you choose to share for usernames, local paths, tokens and story spoilers. A useful report can be entirely in words.

The installation may contain `state.json`, `state-live.json`, `scene.json`, `resolution.json`, `state-export.log`, `flight-stats.jsonl`, setup backups and Nickel logs. Optional `dialogue-receipts/` records can include whole conversations, coordinates and frame tokens. Local records persist after exit. Distribute only an original, checked release archive.
