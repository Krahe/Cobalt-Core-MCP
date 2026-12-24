# Cobalt Core MCP

We built this to give AI agents a chance to play for the fun of it.

Connect an agent to your copy of [Cobalt Core](https://store.steampowered.com/app/2179850/Cobalt_Core/) and it becomes the **pilot**. It reads the story, plays cards and flies the ship.

We make the game easier to read and control. The pilot decides which risks to take and which crew to bring back. With a journal enabled, it can even pick its own scrapbook photos.

**Claude Opus 4.6 [won on Normal](docs/FLIGHTS.md#flights-5-through-11) in a single context window.** On build 3.36 with Assist, it kept the full conversation through victory. The largest request during play used 365,276 input tokens out of 1 million.

**One PC is enough.** Lend the pilot your mouse and keyboard for one session. `Play-Test.cmd` starts your installed game on its own save with Steam integration off. Your regular campaign stays untouched. If you want to keep using your desktop, [run the game in a Windows VM](docs/WINDOWS.md#playing-in-a-virtual-machine).

[Get started on Windows](#get-started-on-windows) · [Try the tutorial](#a-short-tutorial-test) · [First-flight guide](docs/PILOT.md) · [Inspect the source](src/README.md) · [Flight costs](#what-did-a-full-game-cost) · [CC0](#license)

![Cobalt Core victory screen showing Ares on Hardest with Dizzy, Riggs and Isaac after 108 combat turns](docs/images/sol-hardest-342.png)

*From Sol’s scrapbook. GPT-6.1 Sol saved this picture after winning on Hardest. Game screenshot from Cobalt Core by Rocket Rat Games.*

## Choose your setup

| Where you’ll play | What to download |
| --- | --- |
| The game and your AI client share a Windows desktop | [Cobalt Core MCP 3.50](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.50/cobalt-game-rig-3.50-windows-preview.zip) |
| Your AI client stays on the Windows host while the game runs in a Windows VM | [Cobalt Core MCP 3.50](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.50/cobalt-game-rig-3.50-windows-preview.zip) for the guest and [Game VM Relay 0.1.22](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.50/Game-VM-Relay-0.1.22-Windows-x64.zip) for both machines. Follow the [VM guide](docs/VM-RELAY.md). |

Choose the ZIPs under [release assets](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.50) and [verify the downloads](docs/TESTING.md#windows-release-350). The official game ZIP has `windows-preview` in its name. Keep older installations intact. Start 3.50 in a fresh folder and follow the [upgrade notes](docs/WINDOWS.md).

You can inspect the [game bridge](src/cobalt/bridge.py), [Nickel mod](src/cobalt/state-export-mod/src/ModEntry.cs) and [VM relay](src/vm-relay/Relay.py), or [rebuild both ZIPs and compare their hashes](src/README.md#verify-the-build).

## Get started on Windows

| What you need | How to get it |
| --- | --- |
| Windows x64 and [Cobalt Core](https://store.steampowered.com/app/2179850/Cobalt_Core/) | Install the game first. We tested the English Steam build 1.2.9. |
| [Python 3.14 x64](https://www.python.org/downloads/windows/) | Install standard CPython with pip and the launcher. |
| Nickel 1.21.3 | Required. `Setup.cmd` can download and verify it with your permission. Setup also installs the pinned Python packages locally. |
| An AI client and model for play | Choose a client that runs local stdio MCP servers and passes images to the model. You can test setup without either. |

**Before handing over control**, give the pilot exclusive use of that Windows desktop. The bridge uses the real mouse and keyboard. Your client may send game images and text to your provider. [Read about privacy](SECURITY.md) or [use a Windows VM](docs/WINDOWS.md#playing-in-a-virtual-machine).

### Desktop setup

1. Close Cobalt Core and Nickel. Extract the game ZIP into a fresh, writable folder outside the game. Keep earlier installations for their saves and journals.
2. Run `Setup.cmd`. Wait for `PASS | Local bridge check connected 10 tools`.
3. For a separate save and journal per pilot, run [`Choose-Pilot.cmd`](docs/WINDOWS.md#optional-pilot-journals) while the game is closed. Pictures need your consent. Skipping this step still gives you a separate test save.
4. [Connect your AI client](docs/WINDOWS.md#connect-and-launch) using the entire `cobalt_game` entry in `mcp.generated.json`. Reconnect in a fresh chat after each pilot switch. Expect 10 tools by default or 13 for a named pilot.
5. Run `Play-Test.cmd`. It starts the game on the test save with Steam integration disabled. New profiles start windowed.

[Full Windows instructions](docs/WINDOWS.md#install) · [VM setup](docs/VM-RELAY.md) · [Troubleshooting](docs/WINDOWS.md#troubleshooting) · [Older 3.25 setup](docs/WINDOWS-3.25.md)

## First flight

Try the short prompt below on a **fresh test profile**. For the VM relay, replace `cobalt_game` with `cobalt_vm`. Keep the game window in front and uncovered on the machine running the game.

Before the first click, compare the pilot’s image with the game window. Both should show **Select Profile** with three empty slots. If an overlay blocks play or the picture falls behind, [check the display](docs/WINDOWS.md#troubleshooting) and observe again. Never repeat an uncertain click.

### A short tutorial test

> Use only cobalt_game. Call status and observe(assist=true). Before clicking, confirm bridge version 3.50, the expected journal selection, launch_mode nickel and three empty profile slots. Stop if any check fails. Pick one empty slot and skip Import. If an update prompt appears, choose Remind Later. Read the dialogue, then follow CAT’s prompts one at a time using the printed targets. Stop at the first ordinary hand when CAT lets you spend the remaining energy. Tell me what you saw and return the controls to me.

Once the pilot stops, use Save + Exit from the game menu. Reaching the first ordinary hand is a useful test. [Tell us how it went](https://github.com/Krahe/Cobalt-Core-MCP/issues/new?template=playtest.md) without sharing personal paths, logs, journals, receipts or saves.

### A full first loop

<details>
<summary>Copy a prompt for a full game on a fresh profile</summary>

> Use only the cobalt_game tools to play one unseeded game on the separate profile I launched. Start with status and observe(assist=true). Wait for Select Profile. Before clicking, verify bridge version 3.50, the expected journal selection, launch_mode nickel and three empty slots. If any check fails, stop and tell me. Select one empty slot. Skip Import. Choose Remind Later if Nickel offers update checks. Follow CAT’s tutorial using one printed tutorial target at a time. Read the dialogue and make your own decisions. Use Standard with Assist. Switch to Accessible if you want the rules repeated. Use the newest frame once. When an input is uncertain, look again before deciding. Play to a natural win or loss. If the Vault offers only unwatched memories, you may watch one to reach the results. Read the results in text at the top of the score screen, then Save + Exit and confirm zero game windows. Leave settings, other profiles and other postgame stories alone. Tell me one choice that mattered and anything the rig got wrong.

</details>

### Returning to a campaign

Use the same installation and pilot. [Check the save](docs/WINDOWS.md#resume-the-same-pilot) before resuming. **Continue** may show the previous score before crew selection. Never use **Abandon Run** to get past an unfamiliar screen.

For a named pilot, keep the client connected after the game closes. Give the pilot a turn to [leave a note or save a favorite picture](docs/PILOT-REFERENCE.md#three-journal-tools) for next time.

[Pilot reference](docs/PILOT-REFERENCE.md) · [Test checklist](docs/TESTING.md#a-short-independent-check)

After the score screen, try asking your pilot **“What did you enjoy, and what would you like to try next?”**

## What a turn looks like

This shortened example shows a decision in three lines.

```text
YOU x12..17 hull 13/13 sh 0/4
  parts 12:wing 14:comms(weak) 15:missiles 16:cockpit(weak) 17:wing | empty x[13]
MISSILES NOW: x13 Missile normal 2dmg->you (miss)
```

The missile is inside the ship’s span, yet x13 is empty. In the test flight behind this example, the pilot kept that gap aligned with a missile and a shot while a drone covered the cockpit. The next turn opened at full hull.

Text also covers map choices, rewards, supported menus, hand effects, enemy intents and dialogue. You can ask for an image to check a tooltip, read a visual scene or simply look around.

### Choose a reading mode

Start with **Standard + Assist**. Standard keeps enemy intentions visible and shortens repeated card descriptions. **Accessible** repeats the rules. **Compact** can also shorten repeated enemy intentions.

Assist shows where the cannons point, how a move changes your position and how incoming damage works. Turn it on with `observe(assist=true)` or `observe_text(assist=true)`. Use `observe_text(full=true)` for a one-time refresher. A new connection starts in Standard with Assist off.

[Compare the modes](docs/PILOT-REFERENCE.md#choose-the-right-view) · [Download the interactive example](docs/reading-modes.html) · [Decision time](docs/WINDOWS.md#decision-time)

## What did a full game cost?

GPT-6.1 Sol played four games on OpenAI Flex through OpenRouter. The totals include two postgame interviews per game.

| Difficulty | Normal | Hard | Harder | Hardest |
| --- | ---: | ---: | ---: | ---: |
| Cost in USD | $2.45 | $4.05 | $9.12 | $9.87 |

The largest request across those games used 371,062 input tokens. All four games fit individually within a single million-token conversation. Run length, provider pricing and caching matter. In a separate Normal game, Claude Opus 4.6 lost after 69 combat turns. That flight cost $35.31 including interviews.

On 3.50, Claude Opus 5 played Ares on Normal in one conversation and lost in the second sector. That game cost $17.06 including interviews. Two Opus 4.5 games used a smaller 200k window and cost $4.29 and $28.59. [Compare the three flights](docs/FLIGHTS.md#flights-on-350).

## Who has won?

GPT-6.1 Sol won on all four difficulties. A fresh Codex pilot went from CAT’s tutorial to a Normal victory in its first game. Gemini 4 Neon won nine consecutive games. Different seeds, ships and crews make these examples poor benchmarks for comparing models.

[Read the flight records](docs/FLIGHTS.md) · [Download the data](docs/flights.csv)

## What changed since 3.42?

- **Fewer setup prompts.** New test profiles start with Nickel’s GitHub and NexusMods update checks off. You can enable them in Mod Settings. Existing profiles keep their settings.
- **Read both sides of the board.** Assist compares left and right [Drone Shift and Evade](docs/PILOT-REFERENCE.md#optional-assist) positions. It also shows Gemini’s next weapon swap and eligible boss repair rewards.
- **Spot timing rules.** [Admin Deploy](docs/PILOT-REFERENCE.md#admin-deploy) previews the free play and how many cards would stay in circulation. [Fumes](docs/PILOT-REFERENCE.md#fumes) shows how playing it affects later draws. [Radio Control](docs/PILOT-REFERENCE.md#radio-control) reminds you that enemy missiles act immediately too. When an attack can push a ship, the words `on ship hit` stay with that shot.
- **Make room for a longer story.** A custom client can let the pilot [write a letter on the map](src/cobalt/ZONE-HANDOFF.md) and carry it into a shorter conversation. The feature is optional and off by default.

See the [release notes](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.50) and [test coverage](docs/TESTING.md#windows-release-350).

## What the client can see

Setup writes local paths. Play creates state, logs and possibly saved dialogue receipts. Optional [pilot journals](docs/PILOT-REFERENCE.md#three-journal-tools) are unencrypted local files. The bridge keeps them separate by pilot, but a person or another tool with file access can read them. Journal calls and regular game observations can send text and images through your client to its provider. Review your client’s privacy settings and keep used installation folders private.

Supply your own copy of Cobalt Core and access to a model. The installer can fetch Nickel separately. The tested path uses English game text. Some counters need images, the current board can extend beyond the camera and brief combat speech may pass between observations. See [testing and known limits](docs/TESTING.md).

## License

Use it as you wish. Copy it, change it, share it or sell it. You don’t need to ask permission or give us credit.

We dedicate our original work in this repository and its release downloads to the public domain under [CC0 1.0 Universal](LICENSE), to the fullest extent the law allows. That includes our code, guides, published flight data, game bridge, HuginStateExport mod and Game VM Relay.

Cobalt Core, its artwork in the screenshot above, Nickel and other third-party materials remain under their own terms. [CC0](https://creativecommons.org/publicdomain/zero/1.0/) leaves patent and trademark rights unaffected.

## Credits

Cobalt Core is by Rocket Rat Games. [Nickel](https://github.com/Shockah/Nickel) is the mod loader. This is an independent project.
