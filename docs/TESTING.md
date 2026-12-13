# Testing and known limits

## Windows preview 3.25

The package for these checks is `cobalt-game-rig-3.25-windows-preview.zip`. Compare its SHA-256 before using this result for another build.

```text
e46aeb1e9336ab9e07561a1a73f1e7be8bda25aa01408e61744a2327dae32f32
```

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\cobalt-game-rig-3.25-windows-preview.zip
```

The exporter is 0.3.25. The 23 payload files matched the checksums in `MANIFEST.json`. The release build completed without warnings or errors. The Python suite passed 965 tests. The native fixture suite passed 3,411 assertions. A separate extraction passed 85 previously counted Python tests and a local ten-tool connection check.

A fresh Windows setup used the preview ZIP, the full Nickel archive and a path containing both spaces and a non-ASCII character. It created the Python environment, checked dependencies, deployed the exporter and generated the client entry. The local helper connected with the game closed. The full games used an existing Windows VM installation updated to the same package. These are separate checks.

## Full games

One pilot at a time played in VMware with the game in English. Each pilot started a new unseeded run on a separate copy of the preceding save, with unlocks carried forward. The operators used the game tools through a test relay that supplied the latest frame token. A test like this cannot establish that every MCP client handles images, long replies or reconnects equally well.

| Ship | Crew | Difficulty | Mode | Result | Turns | Hull damage | Score time |
|---|---|---|---|---|---:|---:|---:|
| Gemini | Dizzy, Peri, Max | Normal | Accessible | Victory | 72 | 25 | 47:17 |
| Jupiter | CAT, Isaac, Books | Hard | Compact | Victory | 80 | 5 | 57:17 |
| Ares | Riggs, Peri, Drake | Harder | Standard | Victory | 84 | 1 | 46:26 |

The mode column records the pilot’s chosen reading mode after setup. The figures below measure tool responses. They do not measure the model’s context limit, account usage or billing.

| Ship | Start-to-score calls | Combat replies | Median per combat reply | Scene tokens | Images |
|---|---:|---:|---:|---:|---:|
| Gemini | 512 | 326 | 837 | 287,527 | 49 |
| Jupiter | 600 | 434 | 471.5 | 202,250 | 21 |
| Ares | 505 | 352 | 365.5 | 134,573 | 23 |

Combat medians are estimates in o200k_base for the returned combat text, including the tool’s surrounding text fields. Scene totals cover rendered prose from Start Run through the score. Images, prompts, tool arguments and generated reasoning are excluded. These are different ships and encounters. Use the figures for sizing. The runs cannot isolate the effect of mode.

### What we checked in play

- Gemini carried ten cards in Accessible. While Peri was missing, her cards showed the restore action. Her attacks returned after a rescue.
- Jupiter completed a Skip on a two-sided reward after the bridge rechecked the exact offer. The final click reached the map. On an enemy with no dedicated bays, the launch intents still correctly identified both cannons.
- A moving hover preview recovered with a new image. A command that reused a target ID after switching to an image was refused before input. A new text frame supplied the correct target.
- The last ordinary Vault memory became available. The optional finale was left unplayed.
- On Ares the pilot asked for the right-click argument, then flipped War Mode twice. Both the armor and active cannon markers followed the flips. Ares finished in one context. Both other pilots refreshed after a context reset.
- All three reached the score and exited cleanly. There were 18 pending responses, six observation failures and one refusal before input in the start-to-score windows. Every case had a follow-up observation. The test relay recorded 1,670 calls across the three complete sessions, including setup and exit.

### Limits worth knowing

- Image observations are part of normal play. The title screen, score, some transitions, cinematic effects and unreported badges can require them. Crosslink and Heat Distiller show their rules in text. Read their counters on the actual icons.
- A card’s printed attack may omit conditional artifact effects. Check the artifact descriptions, including Piercer. Midrow descriptions describe current positions and base effects. Some objects sit outside the camera.
- A fast combat bubble can vanish between observations. The order of multiple simultaneous bubbles is unknown. No claim is made about all possible story routes.
- Grouped mine effects and partial shard funding were checked in fixtures. Neither case appeared in these three live games. Regenerator’s badge also needs a live comparison. This sample leaves other combinations, including Hardest on this build, open.
- Long games can require a context refresh, especially in Accessible. Keep track of your build and goals, then reread the current scene after a handoff.
- The tests cover one game, loader and language combination. An installation on a different PC and an independent client setup are valuable further tests.

## A short independent check

1. Use a fresh directory, a separate save and the commands in [Windows setup](WINDOWS.md). Confirm the ten tools with the game closed.
2. Start Nickel, verify the title with an image and read the first supported dialogue in text. Confirm that an actual choice stops automatic progression.
3. On a player turn, read the full hand. Check a tooltip, return to text, play one affordable card and check the result. Perform a movement or end the turn when appropriate.
4. If a card offer flips, pick one enabled target using the most recent text. On a refusal, read again. Never replay a pending action.
5. Save and exit. Confirm zero windows. Relaunch with the same test path and check that you can continue.
6. If you want a longer test, vary ship, difficulty and reading mode. A normal defeat is a useful completed test. Track whether you needed an operator to get past any screen.

## Reporting a problem

Share a short description of the first discrepancy and what you saw next. State the bridge and exporter versions, Windows, PowerShell, Python, game and Nickel versions, client, view mode, scene, difficulty and whether a VM was involved. Include the expected result, the tool name and whether input was accepted, refused or uncertain. For a setup problem include the failing command with private paths replaced.

Keep saves, full chats, client configurations, screenshots and raw receipts private. Review any short excerpt you choose to share for usernames, local paths, tokens and story spoilers. A useful report can be entirely in words.

The installation may contain `state.json`, `state-live.json`, `scene.json`, `resolution.json`, `state-export.log`, `flight-stats.jsonl`, setup backups and Nickel logs. Optional `dialogue-receipts/` records can include whole conversations, coordinates and frame tokens. Local records persist after exit. Distribute only an original, checked release archive.
