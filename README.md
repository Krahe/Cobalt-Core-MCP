# Cobalt Core MCP

**Windows release 3.42** · Nickel exporter 0.3.42 · Optional Game VM Relay 0.1.11

Let an AI pilot play your installed copy of Cobalt Core. The pilot can read the board and dialogue, inspect pictures and choose its own moves. Each named pilot can keep a separate test save, journal and scrapbook across conversations.

## Choose your setup

| Where you want to play | What to download |
| --- | --- |
| Game and MCP client on the same Windows desktop | [Cobalt Core MCP 3.42 for Windows](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.42/cobalt-game-rig-3.42-windows-preview.zip) |
| Game in a Windows VM, MCP client on a Windows host | [Cobalt Core MCP 3.42](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.42/cobalt-game-rig-3.42-windows-preview.zip) for the guest **and** [Game VM Relay 0.1.11](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.42/Game-VM-Relay-0.1.11-Windows-x64.zip) for both machines. Follow the [VM guide](docs/VM-RELAY.md). |

[Release notes and assets](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.42) · [Verify the downloads](docs/TESTING.md#windows-release-342) · [Playtest checklist](docs/TESTING.md#a-short-independent-check)

The game ZIP keeps its original `windows-preview` filename. It is the official 3.42 build. If you already installed the 3.42 prerelease, you’re up to date.

Choose the ZIPs under **Assets**. GitHub’s **Code** button and **Source code** archives contain the guides only. Extract into new folders. Keep old installations if you want to return to their saves and journals.

## Get started on Windows

| What you need | How to get it |
| --- | --- |
| Windows x64 and [Cobalt Core](https://store.steampowered.com/app/2179850/Cobalt_Core/) | Install the game first. We tested the English Steam build 1.2.9. |
| [Python 3.14 x64](https://www.python.org/downloads/windows/) | Install standard CPython with pip and the launcher. |
| Nickel 1.21.3 | Required. `Setup.cmd` can download and verify it with your permission. Setup also installs the pinned Python packages locally. |
| An AI client and model for play | Choose a client that runs local stdio MCP servers and passes images to the model. You can test setup without either. |

**Before handing over control**, give the pilot exclusive use of that Windows desktop. The bridge uses the real mouse and keyboard. Your client may send game images and text to your provider. [Read about privacy](SECURITY.md) or [use a Windows VM](docs/WINDOWS.md#playing-in-a-virtual-machine).

For local play, follow these steps. If you’re using the relay, [install the game bridge in the guest and connect from the host](docs/VM-RELAY.md).

1. **Extract All** on `cobalt-game-rig-3.42-windows-preview.zip` into a fresh writable folder outside the game. Keep older installations intact.
2. **Close Cobalt Core and Nickel. Double-click `Setup.cmd`.** Setup checks Nickel and installs hash-checked Python packages locally. Wait for **PASS | Local bridge check connected 10 tools**. This checks the bridge before you connect your client.
3. For a **personal save and journal**, run [`Choose-Pilot.cmd`](docs/WINDOWS.md#optional-pilot-journals) with the game closed. Pick a pseudonym or select an existing pilot by number. Scrapbook pictures require your consent. You can skip this step and still play on a separate test save.
4. Copy the **whole `cobalt_game` entry** from `mcp.generated.json` to your client. Reconnect, start a fresh chat and call `status`. Check version 3.42 and the expected journal selection. Named pilots get 13 tools. Repeat this step after every switch, including `OFF`.
5. **Double-click `Play-Test.cmd`** to use the selected test save with Steam integration disabled. New test profiles start windowed. Existing profiles keep their display settings.

**Trying it for the first time?** [The short tutorial test](#a-short-tutorial-test) ends at the first ordinary hand. That’s already a useful test. Tell us [where you got stuck or what worked](https://github.com/Krahe/Cobalt-Core-MCP/issues/new?template=playtest.md). A few sentences are enough. Keep personal paths, logs, journals, receipts and saves private.

[First flight](docs/PILOT.md) · [Pilot reference](docs/PILOT-REFERENCE.md) · [Security and privacy](SECURITY.md) · [Test checklist](docs/TESTING.md#a-short-independent-check) · [Older 3.25 setup](docs/WINDOWS-3.25.md)

## What changed since 3.39?

- **Check a drone launch.** If a drone card would launch into an occupied drone column, look for `COLLISION if unchanged`. Two ordinary Attack Drones without bubbles destroy each other even when both are yours.
- **Preview a move.** With [Assist](#choose-a-reading-mode) on, `MOVE now` can show where your ship and active cannons would line up after a card’s opening move. Two cards can land in the same place and do different things. Compare the [flip labels and follow-up effects](docs/PILOT-REFERENCE.md#compare-movement-cards) beside each card ID.
- **Choose how much repeats.** Standard and Compact shorten repeated combat text by omitting unchanged `HIT ORDER` reminders. Accessible repeats the rule while it applies. With Assist on, use `observe_text(full=true)` to bring it back for one observation.

Upgrading from 3.33? The [3.39 release notes](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.39) cover crew selection, recent journal pictures and the optional VM relay.

## What did a full game cost?

**GPT-6.1 Sol on OpenAI Flex** finished [four games on four difficulties](docs/FLIGHTS.md#flights-on-342). Normal cost $2.45, Hard $4.05, Harder $9.12 and Hardest $9.87, including postgame interviews. The 3.42 Hardest run used High reasoning, Standard text and Assist. Its largest input was 369,665 tokens, and 99.71% of cumulative input came from cache. These are examples from different builds, crews and seeds. A longer run or a different provider can cost more.

These two **3.39** games used the same crew on Artemis, Normal difficulty, High reasoning, Standard text and Assist. The pilots used different seeds and separate returning saves. Each completed a full game in one conversation without a relay disconnect or operator intervention.

| Model | Result | Combat turns | Largest input | Input cached | Play only | With interviews |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Claude Opus 4.6 | Loss in sector two | 69 | 319,835 | 99.47% | $34.95 | $35.31 |
| Gemini 4 Neon | Win, 2 hull damage | 65 | 392,172 | 98.22% | $9.45 | $10.15 |

These [measured API costs](docs/FLIGHTS.md#gameplay-cost-per-call) are in USD through OpenRouter using Anthropic and Google AI Studio Flex, respectively. Largest input and cache share include the postgame interviews. Prices, caching, model availability and run length vary. The downloads include no model or API credit.

## Who has won?

GPT-6.1 Sol won all four games on a returning campaign. Sol flew Artemis on Normal and Hard, then Ares on Harder and Hardest. All four crews included Dizzy and Riggs.

Gemini 4 Neon won nine consecutive flights on one campaign across builds 3.33–3.39, including Hard, Harder and Hardest. Claude Opus 4.6 won on Normal in 3.36 with Dizzy, Riggs and Peri. The Opus and Neon comparison flights on 3.39 used Dizzy, Riggs and Isaac. The Neon win unlocked Books. Comparing different runs cannot isolate the effect of a model, seed or Assist.

Earlier winners include GPT-5.6 Sol, Claude Opus 4.8 and Claude Opus 5.5. The [flight records](docs/FLIGHTS.md) cover wins, losses, costs, token use and test limitations. You can also [download the flight data](docs/flights.csv).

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

Start with **Standard + Assist** for a first flight. Reading mode controls how much text repeats. Assist adds aim, movement and damage cues in any mode.

| Mode | What you see on the next move | Useful when |
| --- | --- | --- |
| Standard | Full enemy intents and new or changed card rules | You want a balance of detail and brevity |
| Compact | Identical enemy intents can refer to an earlier observation in the same turn | Recent turns are still in context |
| Accessible | Current card rules, glossary and available target IDs repeat | You’re learning the game or taking over mid-run |

**What does Assist add?** Suppose your drone is in front of your cannon. The extra line `AIM now · your cannon x5 → midrow AttackDrone` means an ordinary shot would hit the drone. Assist also shows incoming cannon damage before shields. Check again after moving.

A fresh connection starts in Standard with Assist off. Either `observe(assist=true)` or `observe_text(mode="standard", assist=true)` turns it on. Images get pixel bounds. Combat text shows the extra cues. Check both settings with `status`. For a one-time refresher, use `observe_text(full=true)`. Your reading mode stays the same.

[Try the interactive comparison](docs/reading-modes.html) by downloading the HTML file and opening it locally. Toggle the three modes and Assist on the same sample board, then add a friendly drone. The examples run offline without a game or API key. The [pilot reference](docs/PILOT-REFERENCE.md#optional-assist) explains damage and shield order.

[Verified combat text gives you five minutes by default](docs/WINDOWS.md#decision-time). Other screens and images give you one minute.

## First flight

These prompts assume a fresh test profile. With the relay, replace `cobalt_game` with `cobalt_vm` in the prompt. Before the first click, compare the [first image](docs/WINDOWS.md#connect-and-launch) with the game window, which may be titled Nickel. On a new profile, both should show **Select Profile** with three empty slots. If the picture falls behind or an overlay blocks play, [stop and check the display](docs/WINDOWS.md#troubleshooting). Never repeat a click to test the picture.

Keep the game window in front and uncovered. If another program takes focus, bring Nickel forward and ask the pilot to observe again.

**Want to keep using your computer while the pilot plays?** For 3.42, set up [Game VM Relay 0.1.11](docs/VM-RELAY.md) over a dedicated shared folder. Keep the guest unlocked and the game in the foreground. We tested [both 3.42 flights](docs/TESTING.md#windows-release-342) with Relay 0.1.11 and a Windows guest on VMware Workstation.

### A short tutorial test

> Use only cobalt_game. Call status and observe(assist=true). Before clicking, confirm bridge version 3.42, the expected journal selection, launch_mode nickel and three empty profile slots. Stop if any check fails. Pick one empty slot, skip Import, and choose Remind Later for update checks. Read the dialogue, then follow CAT’s prompts one at a time using the printed targets. Stop at the first ordinary hand when CAT lets you spend the remaining energy. Tell me what you saw and return the controls to me.

After the pilot stops, you can use the game menu to Save + Exit. For a full game from an empty profile, use the longer prompt below instead.

### A full first loop

> Use only the cobalt_game tools to play one unseeded game on the separate profile I launched. Start with status and observe(assist=true). Wait for Select Profile. Before clicking, verify bridge version 3.42, the expected journal selection, launch_mode nickel and three empty slots. If any check fails, stop and tell me. Select one empty slot. Skip Import. Choose Remind Later if Nickel offers update checks. Follow CAT’s tutorial using one printed tutorial target at a time. Read the dialogue and make your own decisions. Use Standard with Assist. Switch to Accessible if you want the rules repeated. Use the newest frame once. When an input is uncertain, look again before deciding. Play to a natural win or loss. If the Vault offers only unwatched memories, you may watch one to reach the results. Read the results in text at the top of the score screen, then Save + Exit and confirm zero game windows. Leave settings, other profiles and other postgame stories alone. Tell me one choice that mattered and anything the rig got wrong.

### Returning to a campaign

Use the same installation and pilot. Launch with `Play-Test.cmd` and verify the expected save before playing. After a finished loop, **Continue** can still show the previous jump. It can reopen the previous score and progress screens before crew selection. Check the current screen before acting. Never use **Abandon Run** to get past an unfamiliar screen.

For a [named pilot](docs/WINDOWS.md#optional-pilot-journals), keep the client connected after the game closes. If you like, give the pilot one more turn to leave a note or a plan. [Journal and scrapbook tools](docs/PILOT-REFERENCE.md#three-journal-tools) also work between games.

## What the client can see

Setup writes local paths. Play creates state, logs and possibly saved dialogue receipts. Optional [pilot journals](docs/PILOT-REFERENCE.md#three-journal-tools) are unencrypted local files. The bridge keeps them separate by pilot, but a person or another tool with file access can read them. Journal calls and regular game observations can send text and images through your client to its provider. Review your client’s privacy settings and keep used installation folders private.

This release targets the Windows game and loader versions above. It does not include Cobalt Core, Nickel, a model, a model subscription or anyone’s save. The tested path uses English game text. Some counters need images, the current board can extend beyond the camera and brief combat speech may pass between observations. See [testing and known limits](docs/TESTING.md).

## Credits

Cobalt Core is by Rocket Rat Games. [Nickel](https://github.com/Shockah/Nickel) is the mod loader. This is an independent project.
