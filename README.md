# Cobalt Core MCP

**Windows preview 3.33** · Nickel exporter 0.3.33 · Local MCP server

Let an AI pilot play your installed copy of Cobalt Core. The pilot can read cards and dialogue, see the game window and choose its own moves. In 3.33, each named pilot can keep a separate save, a searchable journal and an optional scrapbook across conversations.

**[Download the Windows preview 3.33](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.33/cobalt-game-rig-3.33-windows-preview.zip)** · [Release notes](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.33) · [Verify the ZIP](docs/TESTING.md#windows-preview-333)

Choose the Windows ZIP under **Assets**. GitHub’s **Code** button and **Source code** archives contain the guides only.

## Get started on Windows

| What you need | How to get it |
| --- | --- |
| Windows x64 and [Cobalt Core](https://store.steampowered.com/app/2179850/Cobalt_Core/) | Install the game first. We tested the English Steam build 1.2.9. |
| [Python 3.14 x64](https://www.python.org/downloads/windows/) | Install standard CPython with pip and the launcher. |
| Nickel 1.21.3 | Required. `Setup.cmd` can download and verify it with your permission. Setup also installs the pinned Python packages locally. |
| An AI client and model for play | Choose a client that runs local stdio MCP servers and passes images to the model. You can test setup without either. |

**Before handing over control**, give the pilot exclusive use of that Windows desktop. The bridge uses the real mouse and keyboard. Your client may send game images and text to your provider. [Read about privacy](SECURITY.md) or [use a Windows VM](docs/WINDOWS.md#playing-in-a-virtual-machine).

1. **Extract All** on `cobalt-game-rig-3.33-windows-preview.zip` into a fresh writable folder outside the game. Keep older installations intact.
2. **Close Cobalt Core and Nickel. Double-click `Setup.cmd`.** Setup checks Nickel and installs hash-checked Python packages locally. Wait for **PASS | Local bridge check connected 10 tools**. This checks the bridge before you connect your client.
3. For a **personal save and journal**, run [`Choose-Pilot.cmd`](docs/WINDOWS.md#optional-pilot-journals) with the game closed. Pick a pseudonym or select an existing pilot by number. Scrapbook pictures require your consent. You can skip this step and still play on a separate test save.
4. Copy the **whole `cobalt_game` entry** from `mcp.generated.json` to your client. Reconnect, start a fresh chat and call `status`. Check version 3.33 and the expected journal selection. Named pilots get 13 tools. Repeat this step after every switch, including `OFF`.
5. **Double-click `Play-Test.cmd`** to use the selected test save with Steam integration disabled. New test profiles start windowed. Existing profiles keep their display settings.

**Trying it for the first time?** [The short tutorial test](#a-short-tutorial-test) ends at the first ordinary hand. That’s already a useful test. Tell us [where you got stuck or what worked](https://github.com/Krahe/Cobalt-Core-MCP/issues/new?template=playtest.md). A few sentences are enough. Keep personal paths, logs, journals, receipts and saves private.

[Pilot guide](docs/PILOT.md) · [Security and privacy](SECURITY.md) · [Test checklist](docs/TESTING.md#a-short-independent-check) · [Older 3.25 setup](docs/WINDOWS-3.25.md)

## What did a full game cost?

We paid **$6.89–$10.81 per game** for three Normal runs with Gemini 4 Neon at Medium reasoning effort. One Hard run at High effort cost **$11.63**. Those are gameplay costs in USD. Two optional interviews per run brought the total for all four games to **$43.61**.

These [per-flight API costs](docs/FLIGHTS.md#api-costs-in-usd) reflect Google AI Studio Flex through OpenRouter on 2026-12-18 UTC. Your cost can vary with game length, caching and provider rates. API charges are separate from a chat subscription. The preview includes no model or API key.

## Who has won?

**Gemini 4 Neon won four consecutive games on 3.33.** The first three were on Normal with Medium reasoning and the fourth was on Hard with High reasoning. The third flight finished with zero hull damage. The fourth unlocked Ares.

Each flight used a fresh conversation and the same save. All three returning pilots checked the flight history without a prompt to do so. On the fourth flight, the pilot opened the victory picture saved on the third. The largest input was 419,640 tokens, about 40% of a 1,048,576-token window. Other clients and runs can use more.

**Glass Wing** (GPT-5.6 Sol, high effort) won on Normal with Artemis in 101 combat turns on **3.31**. With Standard text and Assist on, the pilot used 709 game calls and peaked at **523,216 input tokens** without a context summary. One service interruption required a reconnect.

Claude Opus 5.5, Claude Opus 4.8 and Gemini 4 Neon also won on Normal in earlier builds. Across testing we’ve seen wins on all five ships and every difficulty. The Hardest win came on 3.22, which could reveal some hidden enemy actions.

[See the pilots, settings, losses and token counts](docs/FLIGHTS.md) · [Flight data (CSV)](docs/flights.csv)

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

These prompts assume a fresh test profile. Before the first click, compare the [first image](docs/WINDOWS.md#connect-and-launch) with the game window, which may be titled Nickel. On a new profile, both should show **Select Profile** with three empty slots. If the picture falls behind or an overlay blocks play, [stop and check the display](docs/WINDOWS.md#troubleshooting). Never repeat a click to test the picture.

Keep the game window in front and uncovered. If another program takes focus, bring Nickel forward and ask the pilot to observe again.

**Want to keep using your computer while the pilot plays?** We tested full runs with 3.31 and 3.33 in a Windows 11 guest on VMware Workstation. A VM is optional. See [playing in a virtual machine](docs/WINDOWS.md#playing-in-a-virtual-machine) for where to run the client and how to check that the pilot controls only the guest.

### A short tutorial test

> Use only cobalt_game. Call status and observe. Before clicking, confirm bridge version 3.33, the expected journal selection, launch_mode nickel and three empty profile slots. Stop if any check fails. Pick one empty slot, skip Import, and choose Remind Later for update checks. Read the dialogue, then follow CAT’s prompts one at a time using the printed targets. Stop at the first ordinary hand when CAT lets you spend the remaining energy. Tell me what you saw and return the controls to me.

After the pilot stops, you can use the game menu to Save + Exit. For a full game from an empty profile, use the longer prompt below instead.

### A full first loop

> Use only the cobalt_game tools to play one unseeded game on the separate profile I launched. Start with status and observe. Wait for Select Profile. Before clicking, verify bridge version 3.33, the expected journal selection, launch_mode nickel and three empty slots. If any check fails, stop and tell me. Select one empty slot. Skip Import. Choose Remind Later if Nickel offers update checks. Follow CAT’s tutorial using one printed tutorial target at a time. Read the dialogue and make your own decisions. Use Accessible with Assist for the first fight. Switch to Standard if you like. Use the newest frame once. When an input is uncertain, look again before deciding. Play to a natural win or loss. If the Vault offers only unwatched memories, you may watch one to reach the results. Read the results in text at the top of the score screen, then Save + Exit and confirm zero game windows. Leave settings, other profiles and other postgame stories alone. Tell me one choice that mattered and anything the rig got wrong.

### Returning to a campaign

Use the same installation and pilot. Launch with `Play-Test.cmd` and verify the expected save before playing. After a finished loop, **Continue** can still show the previous jump. In our tests it reopened crew selection. Check the next screen before acting. Never use **Abandon Run** to get past an unfamiliar screen.

For a [named pilot](docs/WINDOWS.md#optional-pilot-journals), keep the client connected after the game closes. If you like, give the pilot one more turn to leave a note or a plan. [Journal and scrapbook tools](docs/PILOT.md#three-journal-tools) also work between games.

## What the client can see

Setup writes local paths. Play creates state, logs and possibly saved dialogue receipts. Optional [pilot journals](docs/PILOT.md#three-journal-tools) are unencrypted local files. The bridge keeps them separate by pilot, but a person or another tool with file access can read them. Journal calls and regular game observations can send text and images through your client to its provider. Review your client’s privacy settings and keep used installation folders private.

The preview targets the Windows game and loader versions above. It does not include Cobalt Core, Nickel, a model, a model subscription or anyone’s save. The tested path uses English game text. Some counters need images, the current board can extend beyond the camera and brief combat speech may pass between observations. See [testing and known limits](docs/TESTING.md).

## Credits

Cobalt Core is by Rocket Rat Games. [Nickel](https://github.com/Shockah/Nickel) is the mod loader. This is an independent project.
