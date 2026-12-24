# Cobalt Core MCP on Windows

**Setup 2 · Bridge 3.50 · HuginStateExport 0.3.50** · December 24, 2026

[Install](#install) · [Optional pilot journals](#optional-pilot-journals) · [Connect and launch](#connect-and-launch) · [Troubleshooting](#troubleshooting) · [Reading the board](#reading-the-board)

## Install

**Before you start**, check these four things.

- **Windows x64 with Cobalt Core installed.** Earlier desktop tests used English Steam 1.2.9. Leave the game where it is. Save and exit Cobalt Core and quit Nickel.
- **[Python 3.14 for Windows](https://www.python.org/downloads/windows/)**. Choose the standard x64 (64-bit) installer with pip and the launcher, or add Python to PATH. The package lock targets regular CPython 3.14 on x64. ARM64, 32-bit and free-threaded Python builds use different packages.
- **Nickel 1.21.3 for Windows.** Setup can download the mod loader with your permission. For offline setup, have its ZIP and the [locked Python wheels](#optional-command-line) ready.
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

**After every selection**, wait for the local check to pass. The selector replaces `mcp.generated.json`. Follow the connection steps again, even if you picked the same pilot or switched off. Start a fresh chat to avoid carrying the previous pilot’s conversation into the next flight. Check any separate memory features in your client.

### Three journal tools

A named pilot gets 13 tools in total. Use the journal before launch, during play or after exit. Read it when you want to recall a plan. Old notes never authorize a move. Check the current screen and obtain a fresh token before acting.

| Tool | How to use it |
| --- | --- |
| `write_journal(kind, text, photo_id?)` | Choose `highlight`, `plan`, `tactic`, `strategy` or `meta`. Write one nonblank line of 1 to 1,000 characters. With pictures enabled, a `highlight` can include any available `photo_id` from this connection. Saving the picture sends only a text confirmation. |
| `read_journal(kind?, query?, limit?, before?)` | Read the newest five notes by default. Filter by kind, including `flight`, or search for up to 128 characters. Request 1 to 10 entries per page. Pass the returned `next_before` as `before` to read older matches. |
| `journal_photo(entry_id? or photo_id?)` | Send one picture to the model. Give exactly one ID. Use `entry_id` to view a saved highlight with `photo: true` or `photo_id` for a recent unsaved picture. A past image grants no live input token. |

Use `read_journal(query="evade")` for a literal search. If a parameter name is unfamiliar, the journal reports the supported names. Neither kind of picture ID replaces a live observation token.

### Choosing a recent picture

With pictures enabled, the bridge holds the last eight eligible game images in memory on this connection. Each image is at most 4 MiB. A picture already returned by a game tool can be saved without another capture or image request. Text reads, movements without pictures and journal lookups keep the available pictures intact.

1. List pictures with `read_journal(kind="recent_photos")`. The reply is text only. It shows the newest available offers first with image numbers, IDs, source tools, dimensions and short checksums. Omit `query` and `before`.
2. If you need another look, use `journal_photo(photo_id="…")` with one listed ID. This step is optional and sends that image to the model.
3. Save the chosen picture with `write_journal(kind="highlight", text="…", photo_id="…")`. A successful save uses up that ID. Use the returned entry ID to recall the saved picture later.

Eight newer offers expire an old ID. Disconnecting the bridge clears unsaved offers. Only pictures deliberately saved as highlights go into the journal on disk. Your client may independently keep tool responses. A client or model provider may charge for images already received or included again in conversation history.

The bridge records a `flight` only when it sees a verified result in text. It skips exact duplicates. Looking at a results screenshot alone can leave a flight unrecorded. Journal entries are never replayed automatically. If a journal warning appears after a move, check the game again. Never repeat an input to fix a missing record.

## Optional zone handoffs

For smaller context windows, see [zone handoffs](ZONE-HANDOFF.md).
A client can let its pilot write a letter with plans, memories and lessons
on the map after boss rewards. Guarded mode also allows earlier breaks
when the conversation needs space.
This is off by default and requires client support. Compact text only changes
how much the bridge repeats.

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

Save the file and restart the Cobalt MCP server in your client. Check the
`observe_text` tool description for the active limit. Remove just the
new field and its separating comma to restore five minutes. Setup keeps
an explicit value on reruns. Each installation has its own setting.

The bridge still checks for a current export and the same board before
acting. A newer observation replaces your token. After a refusal, read
again and use the new token. In an upgrade or reward menu, click the
printed `target_id` such as `card:123`. The integer `card_id` is for cards
in your combat hand. If a click was accepted and the next screen is
uncertain, observe the result before making another decision.

On **Upgrade a Card**, open a card to compare the available upgrades.
The game shows the choices on the next screen. Select Cancel there to
return to the list or choose an upgrade to apply it.

## Connect and launch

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

   **New test profiles start with Nickel’s GitHub and NexusMods update checks off.** This skips both update prompts. Use Mod Settings to enable checks for this profile. The launcher leaves existing settings, regular saves and other pilots alone.

3. **On a fresh test launch, look for Select Profile with three empty slots.** For a returning pilot, check that the slots match the expected save. A new test profile starts in windowed mode. The launcher writes the preference only when creating `playtest-profile/Settings.json` in a new profile. Existing profiles keep their settings. The window can be called **Nickel**. Keep it in front and uncovered. Try this prompt.

   > Call cobalt_game status. If Nickel is attached but behind another window, try focus once. Then observe and tell me what you see. Do not click or send keys yet.

   Before the first click, check that `status` reports `launch_mode: nickel` and that the pilot sees the same screen you do. Nickel alone cannot confirm the save location. Stop if you see a different run or unexpected slots. If Steam or another window covers the game, switch to Nickel yourself and ask again. For a new test, choose an empty slot once you approve play. Skip **Import** for a clean test. Try `observe_text` once dialogue begins.

4. The game and helper share the desktop's mouse and keyboard. Give the pilot exclusive use while it plays. In a VM, run everything in the same interactive Windows guest session on its local disk. Check input isolation before using the host. Use **Save + Exit** to finish.

### Choose a reading mode

Start with **Standard + Assist** for a first flight. Reading mode controls how much text repeats. Assist adds aim, movement and damage cues in any mode.

| Mode | What you see on the next move | Useful when |
| --- | --- | --- |
| Standard | Full enemy intents and new or changed card rules | You want a balance of detail and brevity |
| Compact | Identical enemy intents can refer to an earlier observation in the same turn | Recent turns are still in context |
| Accessible | Current card rules, glossary and available target IDs repeat | You’re learning the game or taking over mid-run |

**What does Assist add?** Suppose your drone is in front of your cannon. The extra line `AIM now · your cannon x5 → midrow AttackDrone` means an ordinary shot would hit the drone. Assist also shows incoming cannon damage before shields. Check again after moving.

A fresh connection starts in Standard with Assist off. Use `observe(assist=true)` on an image screen or `observe_text(mode="standard", assist=true)` on a text screen. Check both settings with `status`. For a one-time refresher, use `observe_text(full=true)`. Your reading mode stays the same.

The first `status` reply for each Nickel attachment includes a labeled example. It illustrates the extra line on a sample board. Read the current combat observation to check your own firing lane.

### Optional Assist

Ask the pilot to start with `observe(assist=true)`. Choose a profile by
image. At the main menu, try `observe_text()` for the visible Play or Continue
button. Click its printed `target_id` with the current token. The bridge also
recognizes Save + Exit when verified. Use `observe()` for other controls, profile
selection and overlays. A failed text read clears the old token. Cropping also
clears it. Crop in the same detail as the source image.

In a fight, **AIM now** shows where current cannon columns line up.
**INCOMING** adds up visible cannon damage before shields, then lists each hit.
With Evade available, compare the ship's current position with one move
left or right. For example, a ship at x7..11 might see

```text
INCOMING cannons now · 5 before shields · 0 temp + 1 shield · hull 9
Evade 1 (cost 1, fixed cannon lanes) · L1 x6..10 → 4 dmg / R1 x8..12 → 7 dmg
```

The enemy cannons stay in their columns in this comparison. Moving the
ship changes which parts are underneath. All three numbers include each shot
in a volley and use visible traits only. A `?` means the subtotal is uncertain. Check the paths below.
The line `x4 → your cannon(weak), damage 3+1=4` means the current shot lines up with
a weak part at x4. Blockers, piercing, triggered effects and later movement
can change the outcome. The numbers cover current cannon intents only.
An enemy can show an attack from an empty column. The incoming cue keeps
that attack visible. On the receiving ship, an empty column is still a gap.
Read the board for missiles and other effects. These cues never rank moves,
reveal upcoming encounters or advance conversation.

**DRONE SHIFT** compares one Q (left) or E (right) while you have a charge.
Both ships stay put. Every movable midrow object shifts one column together,
including enemy objects. The preview shows where your active cannon would
aim through the shifted field and which parts the drones would line up with.

For example, with an Attack Drone in front of your cannon at x7, you might see

```text
E right · cannon x7 → outside enemy ship · AttackDrone x7→8 enemy wing
```

That clears the cannon, but the cannon would still miss. The drone lines up
with the wing. These positions come before triggers. Missiles show new
positions only. Seekers can change aim. Visible wall and goal collisions
are marked uncertain. A crowded or unverified board can omit details or
the whole comparison. Check the fresh board after each shift.

**MOVE now** previews a single opening move on the visible board.
For example, `R3 → ship x6..10 · cannon x8 → enemy missile bay` shows
where the ship and its currently active cannon would line up. The displayed
distance already reflects Heat, flips and Hermes. A random direction shows
both possibilities. Visible walls limit the ship's span, including empty
slots. The preview uses current positions before triggers. Wall damage,
missiles and drones are separate. Engine Stall can spend an Evade without
moving the ship. Anchor and Lockdown can block Evade without a spend.

Read the name and the bracketed icons next to each ID. In a movement row,
`flip=base` and `flip=flipped` identify the current face and a verified
right-click control. `fixed` means the current card has no flip capability.
If you see `flip unverified`, rely on a fresh observation before trying
to flip. The displayed icons after a move describe that card's effects.
Two cards with identical destinations can still have different actions.

These positions describe geometry only. Check the cost, order of effects and
live board again after playing. Triggers, unseen limits and changes to the
active cannon can change the result. A later move on a card, a teleport
or an incomplete set of icons can leave a card without a preview.

**HIT ORDER** appears when a ship shows a damage modifier or both shield
layers. Standard and Compact show it when first relevant in each fight,
when the rule changes or returns, and after an interruption. Accessible
repeats it while relevant. Ask for `observe_text(full=true)` for the full
view. AIM and INCOMING still use the current board on every observation.

Each ordinary hit uses the struck part's current trait.
Weak adds one, brittle doubles the hit and armor subtracts one down to zero.
Temp Shield absorbs the adjusted damage first, then Shield. Excess reaches
hull. A hit of 3 on brittle becomes 6. With 1 Temp Shield and 2 Shield,
3 reaches hull. Piercing bypasses armor and both pools, leaving them intact.
Weak and brittle still apply. Special protections can prevent hull loss.
Recheck the current part between hits because on-hit effects can change it.

You can also turn it on mid-run with `observe_text(assist=true)`. Combine
it with `mode="standard"`, `"compact"` or `"accessible"`. The setting stays on
until you set `assist=false` on either observation or the bridge reattaches.
Check `status` for `assist` and `text_mode`. A fresh attachment starts with
Assist off.

### Boss repairs

In a qualifying boss fight, Assist shows the reward on your first turn.
For example, a ship at 5 of 11 hull on Normal can see

```text
BOSS REWARD · +2 max hull, then repair up to 8 hull. Win at 5/11 → 13/13.
```

The last number assumes you win with the hull and maximum you have now.
A hit, repair or change to maximum hull can update the projection.
The maximum gain includes difficulty and Adaptive Plating. The boss repair
adds that gain to half the new maximum, rounded down, plus Heal Booster.
Nanofiber Hull heals separately against the old cap first. Heal Booster
applies to each heal. Neither can take you above the applicable maximum.

Standard and Compact repeat the line when it changes. Use
`observe_text(full=true)` for a refresher. Accessible keeps it visible.
Assist skips this forecast for elites, final-zone bosses, battles without
rewards and unverified rules. Other effects on the winning play can change
the actual result.

### Gemini weapon swaps

With Assist on, **AIM now** shows the active cannon and missile bay.
**NEXT swap** shows the other pair on this same board. For example, with
Gemini Core Booster installed, you might see

```text
AIM now · RED cannon x8 → enemy missile bay · bay x7 clear · Booster +1 damage
NEXT swap (same positions) · BLUE cannon x10 → outside enemy ship · bay x11 clear · Booster −1 damage, stun
```

An ordinary card resolves on the current side, then swaps the pair. Even a
zero-cost card or a shield card swaps sides. Spending Evade moves the ship
without swapping. Flipping a card in hand also leaves the active side alone.
Admin Deploy swaps before its free play. If that card plays, it swaps again.

The colors follow the actual parts after a shuffle. The Booster modifiers
are already in the current attack icons. Stun still needs an eligible hit.
The bay label describes its column, including any object there. Recheck the
board after movement, offsets or other triggers. If the two pairs cannot be
verified, Assist keeps its usual aim line.

### Game tools

The ten default tools are `focus`, `status`, `observe`, `observe_text`, `hover`, `click`, `key`, `scroll`, `advance` and `recover_input`. Your AI client may send game images and dialogue to your provider. Keep setup logs, paths, saves and receipts private. Share only the untouched download.

## Troubleshooting

| What you see | What to do |
| --- | --- |
| Missing file, changed file, or no setup button | Use Extract All on the complete **Setup 2** ZIP in a new folder. The first 3.25 ZIP uses a different PowerShell setup. |
| Python missing | Install standard x64 Python 3.14 with pip. If you have multiple Pythons, try the explicit interpreter option below. |
| Nickel one folder too deep | The final path must be `Nickel\Nickel.exe` beside `Setup.cmd`. For `Nickel\Nickel\Nickel.exe`, rename the outer folder first, then move its entire inner `Nickel` beside `Setup.cmd`. |
| Wrong or incomplete Nickel | Preserve that folder or ZIP elsewhere. Use the exact 1.21.3 Windows ZIP above. The two EXEs alone are insufficient. |
| Package install failed | Check PyPI access and available space, then rerun setup. A failed check may leave `.venv` and Nickel for retry. Review `setup-log.txt` locally. |
| Game already open | Save and exit it. Launch options can't switch an open game's save. |
| Wrong pilot or tool count | Close the game. Check your choice in `Choose-Pilot.cmd`, copy the entire new entry, reconnect and start a fresh chat. Verify `status` before launching. |
| No tools or no live image | Verify the generated command and each argument, reconnect the client, and confirm only one game is running from this folder. Close the setup console after PASS. Switch to Nickel if Steam is covering the game. |
| Input blocked by an overlapping window | Move other windows away, including transparent overlays and floating indicators. Bring Nickel to the front and observe again. |
| Pilot still sees a loading image after the game has moved on | Pause input. If the game is full screen, switch to windowed mode in the game. Take another observation and compare it with your screen. Never repeat an accepted click to test the picture. |
| Broken environment or moved folder | Extract into a fresh folder and set up there. Update your client's paths. Keep any previous playtest profile. |

Setup backs up changed exporter and generated configuration files in `setup-backups` and restores them if the local connection check fails. If you uninstall, remove the client entry and keep the test profile, `pilots` folder and any backups you want before retiring the folder.

## Optional command line

For test saves, use **`Play-Test.cmd`**. The optional `Start-Cobalt.ps1` stops without an explicit save choice. It accepts `-UseRegularSave` for your regular save or `-SavePath` for a custom path and refuses to run while a named pilot is selected.

For a local prerequisite check with no download or install, put the Nickel ZIP beside `Setup.cmd` or supply its path. From this folder in PowerShell 7, use your own paths.

```powershell
.\Setup-Windows.ps1 -Check -GameExe 'D:\SteamLibrary\steamapps\common\Cobalt Core\CobaltCore.exe'
```

To install, omit `-Check`. Use `-DownloadNickel` for an explicit download or `-NickelZip 'D:\Downloads\Nickel-1.21.3-Windows.zip'` for a local file. If necessary pass `-PythonExe 'C:\Python314\python.exe'`. For offline setup, also supply `-Wheelhouse 'D:\wheels'` containing all the Windows wheels matching `requirements-windows.lock`. The same options are available from `python -I -B -X utf8 .\setup_windows.py --help`.

To repeat just the local MCP check with the game closed, run `.\.venv\Scripts\python.exe -B .\check_mcp.py`. A `lifespan` warning on stderr can accompany a passing check. Keep stderr separate from the protocol on stdout.

## Your first loop

On a new test profile, expect to go straight past Nickel’s update setup.
If an existing profile asks about update checks, choose **Remind Later**
to leave the decision with the owner.
The opening transition can take a while. If the screen goes dark, wait for
CAT to appear and observe again. Never repeat a click that was accepted.

**Tutorial.** Read CAT’s instruction. Use the single printed TARGET as
`target_id` with that frame’s `frame_token`. For example, when the text
shows `TARGET tutorial:card`, call `click(frame_token=..., target_id="tutorial:card")`.
This plays the card CAT highlighted. Each prompt needs its own decision.
`advance` handles dialogue only. It stops at the tutorial. If the instruction
is still appearing, wait briefly and read again. Use an image if needed.

**Transitions and results.** A verified map exit waits through the title
sequence. An animated screen can still require a fresh observation.
The Duplitron confirmation names the copies. At the top of the results
page read the crew, ship, difficulty, time, turns, hull damage and seed.
Use an image for the full inventory. Progress and unlocks have a Continue
target when the native button is enabled.

**Returning to a save.** After finishing a loop, the title screen can still show
the last jump. Continue may open crew selection (Begin Timeloop) or resume an
unfinished game. A completed defeat can show its score again with a
different elapsed time. Before any map, tutorial or combat text is seen,
the journal recognizes a repeat of the latest defeat when every other score
field matches. It keeps the original time. Check the pilot and save first.

**Begin Timeloop.** Use `observe_text()` for the current loadout. Remove
a selected crew member to make space before picking a new one. Read the
updated targets after every change. The START RUN target appears only with
three crew and an unlocked ship. Check the ship and difficulty first.
On screens that need a picture, including mod update prompts, use
`observe()` and its image coordinates. A valid `mode` requested with
`observe_text` on an image-only screen persists until the next supported
text screen. The error grants no input token.

## Reading the board

**Radio Control.** All three versions immediately activate both sides’ active drones and missiles, left to right. Enemy missiles can hit you before your next card. Your turn continues. B has Retain, so you can wait. The warning stays beside the card even when the rest of the rule is abbreviated.

Assist lists the current columns of incoming missiles while Radio Control is in hand. A seeker can land elsewhere. Jupiter Drones copy attacks and do not fire from Radio Control alone. Radio Repeater is a separate artifact that adds a pass at the end of the turn.

**Admin Deploy.** Assist shows the leftmost other card that base or A would play for free and exhaust for the fight. `In circulation` counts hand, draw and discard after that removal alone. B lets you choose and adds no exhaust. Other effects still apply.

**Fumes.** A verified zero-cost Fumes card in your hand says `exhausts on play`. Playing a copy for 0 energy keeps it out of the normal reshuffle. If you discard it instead, it can come back. Assist explains this once per hand, even with several copies. Playing a card can still trigger ship or artifact effects.

**On ship hit.** In `attack1 moveEnemyL2 (on ship hit)`, that shot tries to move the enemy left two spaces only if it hits the ship. Shields and armor can absorb the damage and the push can still trigger. A miss or a midrow interception gives no push. Each shot, including a Jupiter Drone copy, checks its own lane. An earlier push can change where the next shot lands. Movement after a `>` is a separate action.

**Overheat.** If heat reaches the ship’s threshold and stays there through
the end of that ship’s turn, overheat deals direct hull damage. Temp Shield
and Shield cannot absorb it. Perfect Shield can block it. Read the current
ship line for base damage and the heat reset value.

**Story choices.** An unnamed speaker with the same fractured portrait keeps a short visual label across backgrounds. In Standard and Accessible, arriving at a choice with a
fractured portrait on the system fault screen can include an image of that
moment. Use the same text receipt and `dialogue:choice:N` ID. Compact keeps the
short scene description. `observe_text` always returns text alone. Asking for
a separate image replaces your receipt. Refresh in text before using an ID.

**Card gifts.** Look for `DECK +` on the next ready line of the same conversation
after the game adds a card directly to your deck. The three ephemeral gifts
include their base effects. Check the current hand, status and artifact limits
before playing one. The deck browser remains available to check other rewards.

**Ship Status.** Wait for the final hull reading and the enabled `continue`
target. Click it once. Use an image for the individual changes to max hull
and healing. If a reply is pending, observe again without repeating the input.


Deck names follow the card cost and traits. For example, Flux A [1] Peri 🟪
belongs to Peri’s purple deck. Corrosion Beam [2] exh Dizzy 🟦 belongs
to Dizzy’s blue deck. These describe the deck, independent of the illustration.
Colour swatches are approximate and optional. Standard and Compact keep the
name when shortening repeated rules. A full refresh restores the colour cue.
Damage printed in hand can already include modifiers. Check artifact rules
for conditional bonuses. Your first shot each turn uses Piercer even if it
misses. Cards in hand can omit that bonus. Drone attacks show base values before Drone Piercer. A colorless card with a crew name in its title is still colorless.

Regenerator counter 2/3 means the next Dizzy card earns one shield.
Overclocked Generator counter 2/3 means the next turn earns an extra energy,
even if it starts the next combat. Crosslink counter 4/5 means your next
attack earns one evade and resets the counter to 0/5. Heat Distiller
counter 2/3 means you gain one serenity at the start of your next turn,
even in a new combat. Overcharger at 3/4 grants one Overdrive at the start
of your next turn. Dakka Drum at 4/5 adds a Chip Shot to your hand on the
next Peri card. Dirty Engines at 1/2 adds Trash to your draw pile next turn.
Its extra energy applies every turn. Both counters carry between fights. If a counter is absent, inspect the icon. PORTRAIT TOOLTIP
reports text available by hovering the visible computer portrait. It gives
story context. For the effect of a missing crew member, read the cards.

To play a combat card, use its integer `card_id`. For example, if the latest
reply shows `#42` in `HAND` and `42` in `targetable`, use
`click(frame_token=token, card_id=42)` with that reply's token. When
`targetable` is `"hand"`, use the IDs in `HAND`. Check energy and card rules
before playing. Save `target_id` for dialogue, maps, menus and rewards.

During your turn, use the key tool with name "space" to end the turn. A and D
spend evade to move the ship. Q and E spend drone shift to move all movable
midrow objects left and right. Check the new turn number or scene after input.

Buoyant cards are drawn first at the start of combat. The Flywheel counter on
the YOU line shows progress toward the next energy gain. If the count is
absent, check the icon before planning around the extra energy. A visible
zero is different from a missing count.

On higher difficulties check the HARDMODE rule and the parts row. Each hit
on a weak part does one extra damage. Brittle doubles damage and armor
reduces it by one. Piercing ignores armor and shields. Weak and brittle still
apply. Incoming numbers describe the base threat. Use the current
part and path to assess it. Look for an extra choice at boot.

A span such as x-7..-2 includes both endpoints. Check empty x[4..5] even
when the other parts are unchanged. A shot through an empty column can
miss the ship. Hitting a breakable part empties it and cancels its intents.
On Tiderunner a lone card triggers no edge move. In Sports aim for ENEMY
GOAL and defend YOUR GOAL. Mystery (?) means the game hides the action.
An enemy launch shows the source part and column. The object remains
unknown until it appears in the midrow. The deploy row lists active missile
bays. An enemy cannon can launch even if the ship has no bays. Follow
the source column in the enemy intents. Some projections such as status
amounts go beyond the game's hover text. Recheck paths after moving.

**Launching drones.** Check `COLLISION if unchanged` near the hand.
For example, `#42 AttackDrone → x8 occupied by AttackDrone · both destroyed,
even on the same side` describes a launch into an unprotected drone.
With exactly one bubble the bubbled drone survives and loses its bubble.
If both have bubbles, both are destroyed. Invincibility takes priority.
These checks describe contact in the current columns. Recheck after
moving, shifting drones or flipping a card.

The cue requires a verified drone launch and a known drone in its path.
It stays visible across repeated reads, including Compact. Mixed actions,
overlapping launches, multiple active bays or missing details can prevent
a cue. A quiet display does not guarantee a clear lane. Check the current
`DEPLOY LANES NOW` and `MIDROW` entries as well.

On Begin Timeloop, CLEAR resets the ship to Artemis along with the crew.
Check the ship before START RUN. Use the key tool with name `esc` to return to the main
menu. The tool rejects `escape`. On the map, open the menu with the gear
icon. Choose Save + Exit to resume later. Abandon Run ends the run.

After choosing Save + Exit, the window may close before the foreground
check. If the click was accepted, check status for zero windows. Never
refocus or replay that click just to clear a warning.

In the sports encounter, the temporary, unplayable penalty card has a blank name in English. The rig
shows its internal name YellowCardTrash so you can identify it.

Both size and bubble protection matter when reading mines. A list such as
x[-2,3,8] beside one SpaceMine effect means it applies at each listed column.

A Shaker missile that hits your ship applies 1 Shaken even if a temporary
or normal shield absorbs the damage. You draw one fewer card next turn.
The game clears Shaken during the draw. Count new cards separately from
retained cards. Punch is the missile that pushes on hit.
Always recheck aim after moving.

Check `ENVIRONMENT`, `WALLS` and `FORCEFIELD` before spending movement.
Hard walls stop movement. A forcefield can be crossed, but a ship still
inside it before the next player turn gets pushed back toward the boundary.
The displayed amount is based on current positions. Other moves and effects
can change it. Empty ship slots count toward ship width. A missing limit
does not prove the lane is open. If a visible badge is missing from
text, use an image and hover to read it. A shift describes the difference
between two layouts. It cannot tell which objects survived the turn.

An incoming card hint stays generic until the game reveals the card.
On a card reward use the exact enabled `target_id` from the latest reply. A dual
card can flip while you read. For a verified rotating offer, a card target or an enabled
skip target can wait up to four seconds for the same complete offer and
faces to return before the pointer moves. A recheck sends no input. If the choice is refused,
observe again or inspect a fresh image. Check the active side in hand.
Browser previews may omit combat modifiers. Reward and browser previews list shard
prices. Check actual effects and funding in hand. A shard cost marked
partial1/2 shows only one of the two required shards in the preview.
Other actions on the card may still happen. A flip
divider separates two faces and has no effect. If an input was accepted
and the next screen is pending, observe again. Never repeat an accepted input
just to obtain its result.

## Choose how much to repeat

Start with `observe_text()`. The default `standard` view keeps every card name,
ID and enemy intent in view. New and changed rules are explained as they appear.

Standard and Compact repeat all hand rules when an unchanged card would
refer more than ten served combat frames back. This includes cards returning
after a shuffle. A refresh also restores the rules immediately.

- Try `observe_text(mode="accessible")` for a first flight or frequent handoffs.
  It repeats the current descriptions, glossary, map details and explicit target
  IDs even on action replies. Past end-turn events stay separate.
- `observe_text(mode="compact")` can refer back to identical enemy intents on
  consecutive same-turn updates. Current card names, upgrades and IDs remain
  explicit even with ten cards. If a referenced sequence is out of context,
  use `observe_text(full=true)` before choosing a move.
- `observe_text(mode="standard")` returns to the default. The selection lasts
  for the attachment. `status` reports `text_mode` while attached. A one-time
  `full=true` refresh restores full descriptions and available end-turn history
  without switching modes. Use the fresh receipt after every observation.

An animated preview can keep moving after a hover. If the reply says
the pointer moved and the image is unsettled, call `observe` for a fresh
image. Inspect it before deciding whether to click. Do not replay the hover.

## Follow a conversation

Use `observe_text` to read the first line, then `advance` with its frame token.
Read `frame.text` from the top in every mode. Intervening speech appears before
`CURRENT` when there are new lines on the way to a choice or scene. The final
scene supplies the next targets. If progress is uncertain, check
`dialogue_history` and observe again. If Next was accepted but a new scene
is unconfirmed, use `observe` to see the screen. Do not replay the click.
A fallback combat heartbeat error during a cinematic does not tell you whether
the story has advanced. The bridge stops for every decision.

A step_cap or call_limit can end a batch while speech continues. Read the
intervening lines, then CURRENT. If the new frame is advance_ready and
has no choices, use its token to continue. A time limit can return all
step records inline even when you requested a file.

By default, `advance` includes the individual click records. To save context,
pass `receipts="file"` on that call. A successful batch can then return the
transcript, current frame, accepted step count, filename and SHA-256 digest.
The full reply, including dialogue, coordinates and observation tokens, stays
under `dialogue-receipts/` beside the bridge on the game machine. Keep these
files private. They persist until you remove them. Use the current frame token
from the live reply for your next action. Uncertain batches, unavailable
storage and verbose mode keep detailed replies inline.

Combat text includes fully printed speech bubbles that are visible at capture.
Several visible bubbles share a frame. Their speaking order is unknown.
Very brief lines can pass between observations. Use an image for expression
and timing. When CAT goes missing, affected cards bring her back in place of
their usual effects. Existing missiles show their current target.
Check them after a launch, especially during a missile malfunction.

Choose a reply with the current `dialogue_targets.choices[].id` as
`target_id`. This lets the bridge locate the choice again if it moves.
Some replies include a short preview of the reward you can inspect by
hovering. A preview leaves the choice open. Only a later confirmation
such as `DECK +` tells you a card was added. Artifact offers show a count
without revealing which artifacts will appear.

For more detail, hover at the current `dialogue_targets.choices[].at`
point. When the bridge verifies the same choice across three fresh frames,
it returns one picture with a new text receipt. Use that receipt's
`frame_token` and the current choice ID. You may choose a different reply.
Some choices have no tooltip. If you receive just a picture, refresh with
`observe_text` before using a choice ID. If a hover is pending, observe
again without repeating the hover.
If you switch to `observe()` for a picture, its image token replaces
the previous token. To click by ID again, call `observe_text()` and
use the new `frame_token` with a `target_id` from that response.
Use images for visual staging and screens without native text.

The combat view explains Space Mines and Medusa Field, defines incoming
statuses earlier and distinguishes missiles from other midrow effects.
After picking a card, recheck the list. A second selection can open a new
browser at the top. The list may be shorter. Use a fresh target from the
new view and scroll manually if necessary.

Card browsers mark visible rows and report more cards above or below when the
game supplies enough evidence. Hover or scroll using the newest targets.

## Read current combat context

Midrow `fromPlayer`, `friendly` and `hostile` labels preserve native flags.
`fromPlayer` alone does not establish who spawned or owns an object; affinity
predicates have type-specific meanings.

`CATCH NOW` reports the current occupant at Catch's first active player port, or
at its explicitly resolved `world_x`. It also reports an empty column or no
active port. An empty Catch play is legal and still consumes/exhausts the card.
The line does not forecast preceding card actions or later Catch B geometry.
Read the next observation after a play.

A locally matched `Missile` blocker carries `[blocker may resolve first]` while
the underlying ship part remains visible. This is a timing caveat, not a forecast
of survival or the intent's eventual hit. Geodes have no autonomous action and
block normal ship shots. Native Geode destruction queues +1 SHARD to YOU (cap
applies), regardless of `fromPlayer` or the destroyer; it does not guarantee a
net gain or imply an HP counter. Catch removes without destruction, so catching
a Geode does not promise a shard.

## Scroll and compact receipts

Use `scroll(frame_token, x, y, notches)` to reach lower cards in a native card
browser. Coordinates use the current receipt image. The integer amount must be
nonzero and at most ten notches in either direction: positive down, negative up.
One call sends one vertical wheel event and returns its successor. Inspect that
frame before another action; no scroll or selection is automatic. An
accepted-pending reply requires a fresh observation before deciding again.

A combat reply can abbreviate the complete target list as `targetable: "hand"`
only when the current ordered native and rendered hand IDs match exactly. Use the
IDs in its fresh `HAND` line. This certifies click targeting, not energy or card
playability. `observe_text(full=true)` restores the explicit ID list and full
descriptions. Standard and accessible keep full enemy intents. Compact can
refer to an earlier sequence under the conditions above.

For `receipt_format: "advance-v1"`, each `steps[].receipt` array uses the named
`receipt_columns` and shared `receipt_session`. `intermediate_frame_defaults`
apply only to `steps[].result.frame`, never to the outer final frame. The Python
helper `receipt_format.expand_advance(value)` reconstructs the complete ordinary
per-step proofs, lines and coordinates. Treat these as private records.

The setup file selects the local game executable at helper startup. Paths cannot
be changed by an MCP gameplay action. The launcher puts native exports beside
the bridge, matching its readers. Move the whole installation together and rerun
setup to regenerate the MCP paths.

## Interrupted input

An unsuccessful or uncertain key/button release keeps the rig in a recovery
state. Observations remain available, but gameplay input stays blocked. Read
`status`, then use `recover_input`; it only cleans up the outstanding control.
A physical press and release of the named key/button can also resolve a held
state before recovery checks it. Windows can make a zero key-state query
ambiguous; an accepted matching cleanup is labelled separately from an observed
up state. If the original game has exited and cleanup cannot be targeted, release
the named control physically before restarting the helper. Recovery never replays
the original click or keypress. Obtain a fresh observation after recovery.

The controls share the desktop with you. Give the game the mouse/keyboard while
the pilot acts; stop the pilot before using another application. This is a
Windows game-specific bridge, with the normal race limits of global input.

## Reporting a problem

Tell us which step failed, your Windows, Python, game and Nickel versions, and the first error with personal details removed. Include whether you saw the local PASS and whether your client received a live game image. Keep logs, configuration, receipts, journals, pictures and saves private.
