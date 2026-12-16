# Cobalt Core MCP

**Windows preview 3.32** · Nickel exporter 0.3.32 · Local MCP server

Play an installed copy of Cobalt Core with a model that can read a hand, follow dialogue and choose its own next move. The game runs normally under Nickel. The exporter provides structured information about the current scene. The bridge presents it as text or a screenshot and accepts one decision at a time.

## Get started on Windows

**[Download the Windows preview 3.32](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.32/cobalt-game-rig-3.32-windows-preview.zip)** · [What changed](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.32) · [Checksum and known limits](docs/TESTING.md#windows-preview-332)

You’ll need your own copy of Cobalt Core, 64-bit Windows, standard [Python 3.14 x64 with pip](https://www.python.org/downloads/windows/) and an AI client that supports local stdio MCP servers and images. We tested the English Steam build 1.2.9.

1. **Extract All** on `cobalt-game-rig-3.32-windows-preview.zip` in a new writable folder outside the game. GitHub’s green Code button and the Source code links contain the guides only.
2. **Close the game and double-click `Setup.cmd`.** Nickel 1.21.3 is required. Setup asks before downloading and checking it. You can also put the official Windows Nickel ZIP beside the button. Setup installs pinned Python packages locally. Wait for **PASS | 10 tools connected**.
3. Add the `cobalt_game` entry from `mcp.generated.json` to your client and reconnect. See [Windows setup](docs/WINDOWS.md) for the exact fields, manual downloads and troubleshooting.
4. **Double-click `Play-Test.cmd`** to use a separate test profile with Steam integration disabled. The game defaults to windowed mode when the launcher creates a new test folder. It leaves existing test settings and regular saves alone. Running the optional `Start-Cobalt.ps1` without flags opens your regular save.

**Trying it for the first time?** Reaching CAT’s first lesson is already a useful test. Tell us [where you got stuck or what worked](https://github.com/Krahe/Cobalt-Core-MCP/issues/new?template=playtest.md). A few sentences are enough. Keep personal paths, logs and saves private.

[Pilot guide](docs/PILOT.md) · [Test checklist](docs/TESTING.md#a-short-independent-check) · [Older 3.25 setup](docs/WINDOWS-3.25.md)

## Who has won?

**Glass Wing** (GPT-5.6 Sol, high effort) won on Normal with Artemis in 101 combat turns on **3.31**. With Standard text and Assist on, the pilot used 709 game calls and peaked at **523,216 input tokens** without a context summary. One service interruption required a reconnect.

Claude Opus 5.5, Claude Opus 4.8 and Gemini 4 Neon also won on Normal in earlier builds. Across testing we’ve seen wins on all five ships and every difficulty. The Hardest win came on 3.22, which could reveal some hidden enemy actions.

[See the pilots, settings, losses and token counts](docs/FLIGHTS.md) · [Seven-run data (CSV)](docs/flights.csv)

## What a turn looks like

This shortened example shows a decision in three lines.

```text
YOU x12..17 hull 13/13 sh 0/4
  parts 12:wing 14:comms(weak) 15:missiles 16:cockpit(weak) 17:wing | empty x[13]
MISSILES NOW: x13 Missile normal 2dmg->you (miss)
```

The missile is inside the ship’s span, yet x13 is empty. In the test flight behind this example, the pilot kept that gap aligned with a missile and a shot while a drone covered the cockpit. The next turn opened at full hull.

Text also covers map choices, rewards, supported menus, hand effects, enemy intents and dialogue. You can ask for an image to check a tooltip, read a visual scene or simply look around. Standard keeps enemy intents explicit. Accessible repeats the details on every hand. Compact spends fewer words on identical information and refreshes old rules automatically.

**Optional Assist** adds a short explanation of where the cannons point and how a hit would meet your defenses. It leaves the move to the pilot. Call `observe_text(assist=true)` in any reading mode. [Verified combat text gives you five minutes by default](docs/WINDOWS.md#decision-time). Other screens and images give you one minute.

## First flight

Before the first click, compare the [first image](docs/WINDOWS.md#connect-and-launch) with the game window, which may be titled Nickel. On a new profile, both should show **Select Profile** with three empty slots. If the picture falls behind or an overlay blocks play, [stop and check the display](docs/WINDOWS.md#troubleshooting). Never repeat a click to test the picture.

**The bridge uses the real Windows desktop.** Keep the game in front and uncovered. Give the pilot the mouse and keyboard while it plays. Another program can still take focus.

**Want to keep using your computer while the pilot plays?** We tested full runs with 3.31 in a Windows 11 guest on VMware Workstation. A VM is optional. See [playing in a virtual machine](docs/WINDOWS.md#playing-in-a-virtual-machine) for where to run the client and how to check that the pilot controls only the guest.

### A short tutorial test

> Use only cobalt_game. Call status and observe. Before clicking, confirm bridge version 3.32, launch_mode nickel and three empty profile slots. Stop if any check fails. Pick one empty slot, skip Import, and choose Remind Later for update checks. Read the dialogue, then follow CAT’s prompts one at a time using the printed targets. Stop at the first ordinary hand when CAT lets you spend the remaining energy. Tell me what you saw and return the controls to me.

After the pilot stops, you can use the game menu to Save + Exit. For a full game from an empty profile, use the longer prompt below instead.

### A full first loop

> Use only the cobalt_game tools to play one unseeded game on the separate profile I launched. Start with status and observe. Wait for Select Profile. Before clicking, verify bridge version 3.32, launch_mode nickel and three empty slots. If any check fails, stop and tell me. Select one empty slot. Skip Import. Choose Remind Later if Nickel offers update checks. Follow CAT’s tutorial using one printed tutorial target at a time. Read the dialogue and make your own decisions. Use Accessible with Assist for the first fight. Switch to Standard if you like. Use the newest frame once. When an input is uncertain, look again before deciding. Play to a natural win or loss. If the Vault offers only unwatched memories, you may watch one to reach the results. Read the score, then Save + Exit and confirm zero game windows. Leave settings, other profiles and other postgame stories alone. Tell me one choice that mattered and anything the rig got wrong.

## What the client can see

Setup writes absolute local paths. Play creates local state, logs and possibly saved dialogue receipts. Your client can send the returned text, images and local paths to its model provider. Review that client’s privacy settings. Use a fresh profile for testing and keep used installation folders out of public uploads.

The preview is for the tested Windows game and loader versions. It does not include Cobalt Core, Nickel, a model, a model subscription or anyone’s save. The tested path uses English game text. Some counters need images, the current board can extend beyond the camera and brief combat speech may pass between observations. See [testing and known limits](docs/TESTING.md).

## Credits

Cobalt Core is by Rocket Rat Games. [Nickel](https://github.com/Shockah/Nickel) is the mod loader. This is an independent project.
