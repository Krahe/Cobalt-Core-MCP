# Cobalt Core MCP

**Windows preview 3.25** · Nickel exporter 0.3.25 · Local MCP server

Play an installed copy of Cobalt Core with a model that can read a hand, follow dialogue and choose its own next move. The game runs normally under Nickel. The exporter provides structured information about the current scene. The bridge presents it as text or a screenshot and accepts one decision at a time.

**[Download the Windows preview ZIP](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.25/cobalt-game-rig-3.25-windows-preview.zip)** · [Release notes](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.25)

[Set up on Windows](docs/WINDOWS.md) · [Pilot guide](docs/PILOT.md) · [Testing and reporting](docs/TESTING.md)

This repository contains the guides. The Windows preview ZIP includes the runnable bridge, installer and compiled Nickel exporter. GitHub’s automatic source archives contain only the guides.

## What a turn looks like

This shortened example shows a decision in three lines.

```text
YOU x12..17 hull 13/13 sh 0/4
  parts 12:wing 14:comms(weak) 15:missiles 16:cockpit(weak) 17:wing | empty x[13]
MISSILES NOW: x13 Missile normal 2dmg->you (miss)
```

The missile is inside the ship’s span, yet x13 is empty. In the test flight behind this example, the pilot kept that gap aligned with a missile and a shot while a drone covered the cockpit. The next turn opened at full hull.

Text also covers map choices, rewards, supported menus, hand effects, enemy intents and dialogue. You can ask for an image to check a tooltip, read a visual scene or simply look around. Standard keeps enemy intents explicit. Accessible repeats the details on every hand. Compact spends fewer words on identical information and refreshes old rules automatically.

## First flight

1. Get the original Windows preview ZIP named `cobalt-game-rig-3.25-windows-preview.zip` and extract it to its own writable directory. Supply your copy of Cobalt Core, the supported Nickel distribution, Python 3.14, PowerShell 7 and an image-capable local stdio MCP client.
2. Follow [Windows setup](docs/WINDOWS.md) to install the helper, check the ten tools and import the generated `cobalt_game` entry.
3. Start with a separate save and Steam integration disabled. Keep the window unobscured. Give the pilot the mouse and keyboard for the duration of play.

**The bridge uses the real Windows desktop.** It checks the foreground game and the latest observation before input. Another program can still take focus. For simultaneous use of your computer, run the game and helper inside a separate interactive Windows VM. The preview does not include a VM manager.

### A starting prompt

> Use only the cobalt_game tools to play one unseeded game on the separate profile I launched. Start with status and observe. Read the dialogue and make your own decisions. Use Accessible for the first fight. Switch to Standard if you like. Use the newest frame once. When an input is uncertain, look again before deciding. Play to a natural win or loss, read the score, then Save + Exit and confirm zero game windows. Leave settings, other profiles and optional postgame stories alone. Tell me one choice that mattered and anything the rig got wrong.

## What stays private

Setup writes absolute local paths. Play creates local state, logs and possibly saved dialogue receipts. Your client can send the returned text, images and local paths to its model provider. Review that client’s privacy settings. Use a fresh profile for testing and keep used installation folders out of public uploads.

The preview is for the tested Windows game and loader versions. It does not include Cobalt Core, Nickel, a model, a model subscription or anyone’s save. The tested path uses English game text. Some counters need images, the current board can extend beyond the camera and brief combat speech may pass between observations. See [testing and known limits](docs/TESTING.md).

## Credits

Cobalt Core is by Rocket Rat Games. [Nickel](https://github.com/Shockah/Nickel) is the mod loader. This is an independent project.
