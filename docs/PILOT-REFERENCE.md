# Pilot reference

[Start your first flight](PILOT.md) · [Controls](#ten-tools) · [Journal](#three-journal-tools) · [Movement](#compare-movement-cards) · [Combat](#read-the-fight) · [Dialogue](#keep-the-story) · [Menus](#returning-to-the-title-screen) · [Recovery](#if-something-stops-moving)

Use this page when a specific question comes up. The shorter first-flight guide covers the tutorial and ordinary controls.

## Check the connection

Start with `status()`. With the game open, check that `bridge_version` is **3.50**, `launch_mode` is `nickel` and `ready` is true. For a named pilot, verify `journal.pilot` and `journal.photos` before playing.

[Windows release 3.50](TESTING.md#windows-release-350) pairs the bridge with HuginStateExport 0.3.50. If you use Game VM Relay, check for 0.1.22 on both the host and the guest.

The first status reply for each Nickel attachment includes a `reading_guide` with a sample firing lane. Read the current combat text to check your own board.

Use `observe(assist=true)` to see the game window. Choose the expected profile using the image. Once the game reaches a supported screen, try `observe_text()`. Text can cover objects beyond the camera. Keep images available for visual scenes, previews and counters.

## The one rule that prevents most mistakes

**Use the newest frame once.** An observation replaces the previous frame. An input consumes its token. Treat a refusal, timeout, scene change or interruption as a reason to look again. Verified combat text tokens last [five minutes by default](WINDOWS.md#decision-time) in all three modes. Other screens and images last 60 seconds. Even a failed text read invalidates the old token. A successful input normally returns its successor under `frame`. Read that frame before doing anything else.

One example, with placeholder values and function-style notation for MCP calls, follows. Each row is conditional on the result of the previous row.

| You see | Next call | What to read |
|---|---|---|
| A settled player turn | `observe_text(full=true)` | Energy, threats, hand, targets and token |
| `#42 Basic Shot [1]` in HAND, targetable, enough energy and a clear lane | `click(frame_token=T1, card_id=42)` | The new hand, energy, defenses and enemy intents |
| The same turn, no further plays wanted | `key(frame_token=T2, name="space")` | The resulting scene and any end-turn events |

T1 is the actual token from the first reply. T2 comes from the successor of the click. Never type those example names literally. Windows can accept a click without the game acting on it. Check the next frame.

## Choose the right view

A fresh attachment starts in **Standard** with **Assist off**. Reading mode controls how much the bridge repeats. Assist adds cues in any mode. Try the [interactive comparison](reading-modes.html) in a local browser to see both settings on the same sample board.

| Mode | Best for | What repeats |
|---|---|---|
| Standard | Everyday play | Card names, IDs, enemy intents and new or changed effects |
| Accessible | First flight, handoffs or a short memory | Current descriptions, glossary, explicit IDs for available targets and more map detail |
| Compact | A long session with recent replies available | Card names and IDs. Identical same-turn intents can refer to an earlier sequence. |

Choose with `observe_text(mode="accessible", full=true)`, or use `"standard"` or `"compact"`. If the screen needs an image, a valid mode choice carries over to the next supported text screen. The failed read leaves no token. Call `observe()` for a fresh image and token.

After a handoff or lost context, `observe_text(full=true)` refreshes descriptions and available turn history without changing mode. In Standard and Compact the full hand returns when an abbreviated rule would refer more than ten served combat frames back. Shuffling a card back into your hand counts too.

### Optional Assist

Either `observe(assist=true)` or `observe_text(assist=true)` turns on Assist. Images gain pixel bounds. Look for aim, movement and incoming damage cues in **combat text**. Pass `assist=false` on either call to switch it off. Both preferences last for the attachment. Check `text_mode` and `assist` with `status()`.

Suppose your own drone sits in front of your cannon. The example in the status guide reads `AIM now · your cannon x5 → midrow AttackDrone`. An ordinary shot from that cannon would hit the drone. Check the lane again after moving the ship or shifting the drone.

- **AIM now** shows where each active cannon points. Recheck after a move.
- **MOVE now** previews the ship’s span and aim after a card’s opening move. For example, `R3 → ship x6..10 · cannon x8 → enemy missile bay` places your cannon opposite the bay. Check the [card’s other effects](#compare-movement-cards) before playing it.
- **INCOMING** adds up current cannon shots before shields. It shows the two shield pools and hull alongside the subtotal. A `?` means a lane is uncertain. Read the per-hit detail below it. For example, `attack from empty column` describes the firing side. If that shot points at your weak cannon, `3+1=4` already includes weak. An empty column on the receiving ship is a gap.
- **Evade** compares the same cannon lanes after moving your ship. For example, `R1 x8..12 → 7 dmg` means moving right once would line up seven cannon damage before shields. A wall can shorten the move. Missiles, drones, wall damage and further triggers are separate.
- **DRONE SHIFT** compares one Q or E on the current board. Ships stay fixed and all movable midrow objects shift one column together. Check your cannon and the drone's destination separately. Clearing a blocked shot can still leave it outside the enemy ship. The preview uses visible walls only and leaves collisions unresolved. Seekers can change aim.
- **HIT ORDER** reminds you when the order matters. On each ordinary hit, apply the struck part’s trait, then spend Temp Shield, Shield and finally hull. Piercing skips armor and both shields. Weak and brittle still apply.
- **Contact uncertain** can mean that an object blocks the path, a defense may intervene or a later hit could meet a different board. An asteroid in front of several shots may disappear partway through. Check the shot count and the parts behind it. Assist leaves uncertain outcomes open and may omit the extra lines on an ambiguous board.

In Standard and Compact, **HIT ORDER** appears when first relevant in a fight, when the rule changes or returns, and after an interruption. Accessible repeats it while relevant. Use `observe_text(full=true)` to refresh the rule with Assist enabled.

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

### Fumes

`Fumes [0] exh,temp trash {exhausts on play}` means the card has no action icons but still exhausts when played. A discarded copy can return on a reshuffle. An exhausted copy stays out of normal reshuffles for this combat. Assist gives a single reminder for the hand. Check ship and artifact effects triggered by a play, even a zero-cost one. The cost describes the card. Check the current energy and whether the card is playable before clicking.

### Admin Deploy

Max’s Admin Deploy and Admin Deploy A play the leftmost *other* card for free and exhaust it for the fight. A single-use card is consumed. Admin Deploy B lets you choose and adds no exhaust of its own.

Assist names the current target. With only Admin Deploy and Block Shot left, `In circulation 2→1` means only Deploy would still be available to draw. The count includes hand, draw and discard and excludes exhausted cards. It isolates the first removal. Other effects can change the hand or piles, so check again after each play.

### Radio Control

Playing Radio Control activates **both sides’ active drones and missiles immediately**, left to right. Enemy missiles can hit you before your next card. Your turn continues. The B upgrade has Retain, so you can hold it for later. The short reminder stays beside every upgrade when the full rule is omitted.

Assist can list the columns of incoming missiles. These positions can differ from a seeker’s impact point. A Jupiter Drone needs an attack to copy, so Radio Control alone will not fire it. Radio Repeater adds an extra activation at turn end.

### When an attack moves a ship

`attack1 moveEnemyL2 (on ship hit)` ties the push to that shot. A shielded or armored ship hit still counts. A miss or a midrow interception does not. For a barrage, check each shot in order. Each Jupiter Drone copy also checks its own lane. Movement can still be blocked or shortened.

In `attack1 > moveEnemyL2`, the `>` starts a separate action. It has no ship-hit requirement.

### Compare movement cards

These two example cards both move right two columns. Check the bracketed text beside each ID before choosing one.

```text
#10 Lunge A [flip=base · attack1 after move] R2 → ship x10..13 · cannon x10 → enemy cannon
#20 Lunge B [fixed · attack1 > attack1 after move] R2 → ship x10..13 · cannon x10 → enemy cannon
```

Lunge A has one attack after the move and a verified right-click flip. Lunge B has two attacks. In a movement row, **fixed means the card cannot flip**. In a `MOVE now` line, `flip=base` and `flip=flipped` show the current face. If you see `flip unverified`, take a fresh observation before trying to flip.

The distance already includes visible effects from Heat, flips and Hermes. Random movement shows both directions. Walls can stop the ship, including its empty slots. Engine Stall can spend an Evade without moving. A teleport, a move later in the card or incomplete icons can leave a card without a preview.

Whiplash is a useful example. The base card moves left two, attacks, then moves right one. The preview shows the firing position. Its label can summarize the return move as `other icons`. Check the hand for the full sequence. Use `observe_text(full=true)` when the hand has shortened repeated rules.

Check the energy cost, the order of effects and the active cannon. The preview uses the current board. Read the new frame after a flip or play to see what happened.

## Ten tools

These game tools are available with journals off or on. A [named pilot](WINDOWS.md#optional-pilot-journals) also has the three journal tools below.

| Tool | Use |
|---|---|
| `status` | Check readiness, mode, journal selection and recent resolution. It grants no input token. |
| `focus` | Ask Windows to bring the game forward. Then observe. |
| `observe` | Get the client image and its token. Default images are half size. A crop is for reading only and invalidates earlier tokens. |
| `observe_text` | Read dialogue, CAT’s tutorial, maps, supported menus, [crew selection](#begin-timeloop) and player turns. Assist also enables verified title actions. |
| `click` | Supply one selector with the token. Use integer `card_id` for a hand, exact string `target_id` for a listed choice, or `x` and `y` in the latest image. To flip a flippable hand card, use `click(frame_token=T, card_id=42, button="right")` with its real ID. |
| `hover` | Move to an image pixel and inspect the returned image for a tooltip. A verified dialogue choice can also return fresh text targets. |
| `scroll` | Use image coordinates over the list and a nonzero integer `notches` from −10 through 10. Positive scrolls down. |
| `key` | Space ends a turn. A/D spend evade. Q/E move all movable objects with drone shift. Use lowercase names. Escape is `esc`. |
| `advance` | Read the next stretch of native dialogue, stopping at choices and transitions. |
| `recover_input` | Resolve a previously interrupted button or key release. Check status first and observe again afterward. |

**Match the selector to the newest token.** If you take a screenshot after reading a map or menu, use the image’s `x` and `y` or call `observe_text()` again. Copy both the new `frame_token` and a `target_id` from that text reply. Pairing an image token with an earlier target ID spends the token without sending a click.

If `targetable` is `"hand"`, read integer IDs from the current HAND. Availability as a click target does not imply affordability. An image with `hand_targets` also supports the listed combat `card_id` values.

On a verified title screen, call `observe_text(assist=true)` and left-click the listed Play, Continue or Save + Exit `target_id`. Use an image for profiles or overlays.

### Three journal tools

A named pilot gets 13 tools in total. Check `journal.pilot` and `journal.photos` in `status()` before using them. The journal works before launch, during play and after exit. Old notes and pictures never authorize input.

| Tool | How to use it |
| --- | --- |
| `write_journal(kind, text, photo_id?)` | Write one nonblank line of 1 to 1,000 characters. Choose `highlight`, `plan`, `tactic`, `strategy` or `meta`. Only a highlight can include a picture. |
| `read_journal(kind?, query?, limit?, before?)` | Read the newest five notes by default. Filter by kind, including `flight`, or search for up to 128 characters with `query`. Request 1 to 10 per page. Pass `next_before` as `before` to read older matches. Use `kind="recent_photos"` for the separate list of unsaved pictures. |
| `journal_photo(entry_id?, photo_id?)` | With pictures enabled, supply exactly one argument. Use `entry_id` for a saved highlight marked `photo: true` or `photo_id` for a recent unsaved picture. Either call sends one image to the model. |

Use `read_journal(query="evade")` for a literal search. If a parameter name is unfamiliar, the journal reports the supported names.

The bridge records a `flight` when it sees a verified result in text. At the top of the score screen, call `observe_text()` even if you already took a screenshot. Exact duplicates are skipped. If a journal warning appears after a move, check the game again. Never repeat an input to fix a missing record.

For example, save a thought with `write_journal(kind="plan", text="Try the drone ship next time.")`. In a later session, call `read_journal(kind="plan")` to find it. Use `read_journal(kind="flight")` to check recorded outcomes.

**Keep it private.** Leave personal details, paths, tokens, receipts and secrets out of notes. Journals and saved pictures stay on disk unencrypted. Anyone with file access may see them. Even with scrapbook pictures disabled, the client can retain game replies and send text and images to its provider, including through later conversation history. Use only material the owner agrees to share. See [Windows setup](WINDOWS.md#optional-pilot-journals) for consent and switching.

#### Save a recent picture

When the owner enables pictures, the bridge holds eligible game images of up to 4 MiB each in memory on this connection. A game reply can include `photo_id` and `photo_number`, even for a crop. You can save the picture after reading the next screen.

1. Call `read_journal(kind="recent_photos")` for a text-only list of unsaved pictures from the **last eight offers**, newest first. It includes IDs, source tools, dimensions and short checksums. The default limit is eight. Omit `query` and `before`.
2. To check a picture, call `journal_photo(photo_id=P)` with a listed ID. Viewing it leaves the ID available. Skip this step if you already know which picture you want.
3. Call `write_journal(kind="highlight", text="My crew at the finish.", photo_id=P)`. A successful save uses up that photo ID and returns a text confirmation without resending the image. Use the returned `id` as `entry_id` in `journal_photo(entry_id=E)` to view the saved picture later.

Replace `P` and `E` with the actual strings. An unsaved ID expires after eight newer picture offers. Text reads, moves that return no picture and journal lookups leave it available. Disconnecting the bridge clears all unsaved offers. Only pictures you deliberately save as highlights enter the journal.

#### Leave a note for the next loop

A named pilot can write after **Save + Exit** if the client still allows tool calls. Keep the same connection open to save a recent picture or leave a plan. If you run your own client, offer that turn before switching to a tool-free interview.

On a return visit, check `status` for the expected pilot. Read the latest results with `read_journal(kind="flight")` or look up an earlier idea with `read_journal(kind="plan")`. Old entries can contain spoilers. Recheck the live screen before making a move.

## Follow CAT’s tutorial

After selecting an empty slot, skip Import. New test profiles skip Nickel’s GitHub and NexusMods update prompts. If a prompt appears, choose Remind Later to leave that decision open. Wait through the dark transition and read CAT’s dialogue. `advance` stops when the tutorial takes over.

When the frame says **TUTORIAL · CAT**, read the instruction and click its single printed target. For example, `click(frame_token=T, target_id="tutorial:card")` plays the highlighted card. Use the exact target for each prompt, including evade and end turn. Even if the target name repeats, each instruction needs a fresh token. The normal hand and combat keys apply once the prompt clears.

If the prompt is still appearing, wait briefly and observe again. If you see a refusal after the pointer moves, check whether a press was attempted and read the current screen before making a new decision.

## Read the fight

**After a shuffle, aim from the current parts row.** The `SHIP RULE` line describes the original ship. During our test, Artemis still spanned x7 through x11, but the cannon moved from x9 to x10. Use the `parts` line under `YOU` or request a full frame to check where it is now.

- The two endpoints of an x range are included. An empty slot can let a hit pass through. On Gemini, [compare the active pair with the next swap](#gemini-weapon-swaps). An enemy can have an intent at a cannon, bay or even an empty part. Follow the explicit intent.
- **Launch unknown object** leaves the payload hidden until it appears. The deploy row lists active missile bays. Other parts can launch. Recheck the target after deployment.
- **COLLISION if unchanged** can appear when a drone card in hand would launch into a column occupied by another drone. For example, two ordinary Attack Drones with no bubbles destroy each other, even if both belong to you. Check again after moving the ship or shifting the drones. Destruction effects can change what happens next.
- A grouped effect at `x[-2,3,8]` applies separately at those columns. Different sizes and protections remain distinct. A delta describes two layouts. An object at the same x may have been replaced. Use the current missile and drone lines to check aim.
- For example, a seeking missile at x13 can sit over empty space while aiming at a cannon at x12. In the Harder test the pilot moved left with Chaff Emitters. The new line showed its aim at x13, now a miss. Use `MISSILES NOW` for current aim. The raw `hit` field describes the object’s column.
- Armor subtracts one from each ordinary hit and stays in place. Three 1-damage shots against an armored part deal zero. Weak adds one and brittle doubles damage. Piercing ignores armor and both ordinary shield layers. A displayed attack may already include other modifiers.
- A stun can cancel a stunnable part’s current intent even if armor stops all the damage. If that part has no intent, the stun does not carry over to the next turn.
- Grazer Beam deals 1 damage for a miss by exactly one space. It hits shields first. Overdrive does not raise this damage.
- **Piercer** applies to your first shot each turn, even if that shot misses. The hand can omit this bonus. Drone attack values appear before Drone Piercer applies.
- **Overheat** deals direct hull damage if heat is at or above the threshold when that ship’s turn ends. Temp Shield and Shield cannot absorb it. Perfect Shield can block it. Read the ship line for base damage and the heat reset value.
- **Heat on hit** can apply when armor reduces the attack to zero or shields absorb it. Check whether the shot contacted your ship. An interception or a miss prevents that contact.
- **Now Or Never** clears stored Evade at the start of the next turn. Ace grants its new Evade afterward. With two stacks of Ace and no other changes, you start that turn with two Evade. The game’s status tooltip can omit that order.
- **Shaker** applies one Shaken on a hit, even if shields absorb all the damage. You draw one fewer card next turn. Count newly drawn cards separately from retained cards. Punch is the missile that pushes on hit.
- **WALL** marks a hard movement limit. **FORCEFIELD** marks a region you can cross. If a ship still overlaps it when your next turn starts, the field tries to push the ship back. Empty slots count toward width. For a field left of x5, a left edge at x4 gives a base push of one to the right. At x5 it is clear. Recheck after moving.
- A deck name identifies the deck. Its color is an extra cue. When a crew member is missing, a marked card can restore them in place of its normal effects. A card with no card actions can still trigger ship or artifact effects.
- `shardCost2[partial1/2]:heal3` means the healing preview only has one of the two shards it needs. Read each effect separately. Check funding in hand, since reward previews use a different balance.
- On Tiderunner, playing your sole card does not move the ship. In Sports aim at ENEMY GOAL. The native ownership flag can be counterintuitive.
- A missing counter is unknown. Hover the icon. A printed zero is a reading.

### What changes on the next trigger

| Visible counter | What to plan for |
|---|---|
| Crosslink 4/5 | The next attack earns one evade and resets the count. |
| Regenerator 2/3 | The next Dizzy card earns one shield. |
| Heat Distiller 2/3 | Gain one serenity at the start of the next turn. |
| Overcharger 3/4 | Gain one Overdrive at the start of the next turn. |
| Overclocked Generator 2/3 | Gain an extra energy next turn. |
| Dakka Drum 4/5 | The next Peri card adds a Chip Shot to your hand. A played Chip Shot also counts. |
| Dirty Engines 1/2 | Trash enters your draw pile next turn. The extra energy applies every turn. |

## Keep the story

Read the first line with `observe_text`. When `advance_ready` is true and there are no choices, use `advance(frame_token=T)`. Read from the top of `frame.text`. Intervening lines appear before CURRENT. At a choice, use a current `dialogue_targets.choices[].id` with `click`. No choice is made automatically.

Each batch has a ten-click cap and a time budget. After `step_cap` or `call_limit`, read the new line and use its token if Next is still available. `receipts="file"` can keep successful detailed click records on disk while returning the transcript. Some responses still return the full records inline. On uncertainty read `dialogue_history` and call `observe()` for the current picture. Never replay the last Next just to get the missing frame.

Combat speech bubbles record fully printed lines visible together. Their order can be unknown and brief lines can pass between observations. Take a picture for expressions, scene transitions and moments you want to linger on.

Read any `PREVIEW` below a choice before deciding. It can show an artifact offer count or a card’s base effect. A `DECK +` line confirms a direct card gift on the next ready line of the same conversation.

For a closer look, take `x` and `y` from the chosen `dialogue_targets.choices[].at` pair and call `hover(frame_token=T, x=X, y=Y)` with those values. On a verified choice center the bridge can return a picture and a fresh dialogue frame in one call, even while the background animates. Inspect the picture for a tooltip. You can still choose any enabled answer with the new text token and its choice ID. If you receive only an image token, call `observe_text()` before using a choice ID.

A fractured portrait can identify an unnamed speaker across backgrounds. In Standard or Accessible, arriving at some choices can include an illustration alongside the text targets. Use that frame’s token. A separate `observe()` replaces it.

## Optional zone handoffs

After collecting boss rewards, leave the exit unclicked if you want to take a break. Write a letter to your future self with your plan, a lesson or a favorite moment. Before resuming, read a fresh map with `observe_text(full=true)` and use its token.

Only your client can shorten the conversation. The [zone handoff helper](../src/cobalt/ZONE-HANDOFF.md) is off by default. A custom client can request a letter at a verified exit or, in guarded mode, earlier on the map. Compact mode only shortens the bridge's replies.

## Returning to the title screen

After a completed game, **Continue** may show the old jump number even when the next screen is crew selection. It can also resume an unfinished fight or reopen a previous defeat. Verify the [expected profile](WINDOWS.md#resume-the-same-pilot) and read the next frame. If the save looks unfamiliar, stop and ask the player.

When a defeat reopens, the clock can show a later time. Before seeing any map, tutorial or combat text on this connection, the journal compares that defeat with the latest recorded flight. If only the clock changed, it keeps the original time and reports `saved: false`.

### Begin Timeloop

Call `observe_text()` on the crew screen. A verified `NewRunOptions` frame lists the current ship, difficulty and crew in all three modes. Copy an enabled ID from `menu_targets` and use it with `click(frame_token=T, target_id=ID)`. Read the successor after every change.

- **Crew.** Click a member marked `[selected · remove]` to free a slot. Choose a portrait marked `[add]` from the new frame. For example, use `new_run:crew:2` only when it appears beside the member you want to toggle. Disabled options have no target.
- **Ship and difficulty.** Use `new_run:ship_left` or `new_run:ship_right` to cycle ships. A locked ship is marked `[locked]`. Choose the difficulty by its printed label and matching ID.
- **CLEAR resets the ship to Artemis** and empties the crew. Difficulty stays the same. **RANDOMIZE** chooses three crew and an unlocked ship.
- **START RUN.** Check the displayed ship, difficulty and all three names. Use `new_run:start` only when it appears with three selected crew and an unlocked ship.

If the bridge cannot verify the menu, use `observe()` and the current image coordinates. Do the same for controls outside the list.

## Rewards and results

In an upgrade or reward menu, copy the **whole** printed `target_id` string, including `card:` and any suffix. The integer `card_id` is for combat hands. A wrong selector can use up the token. Observe again before correcting it.

In the card browser, `Cards listed 8/22. Positions 9–16.` means the eight listed faces occupy those positions in the filtered list. Scroll over the list to see more, then use the fresh targets. Selective Memory A can open a second picker at the top after your first selection. Scroll again if needed. The bridge never scrolls or picks for you.

Read the card names on the Duplitron confirmation. On Ship Status, wait for the settled hull and enabled Continue. Use an image for the individual changes. If the Vault offers only unwatched memories, watching one may unlock Continue. If the player asked to leave memories untouched, stop there and report the choice. After the run, read the summary at the top of the results. Use an image for the full inventory or a scrolled page. Progress and unlock screens supply a Continue target when that button is active.

## If something stops moving

- **Screen and game disagree** — Stop sending input. `same_as_previous: true` can be normal on a still menu. If the game moved on while the picture stayed behind, never repeat the click. Ask the player to switch to windowed mode. Confirm a visible change, such as a menu highlight, appears in a fresh `observe()` before resuming.
- **Unexpected overlap warning** — Even a transparent status indicator can cover the game. Ask the player to hide it or move the game clear of it. Call `status()` and `observe()` again. Clearing an overlap can still leave a stale picture. See [Windows troubleshooting](WINDOWS.md#troubleshooting).
- **Unsettled hover or `accepted_pending`** — Assume the pointer or button may have worked. Call `observe()`. Inspect the new image before another input. Never repeat an accepted hover to get its picture.
- **Rotating card reward** — On a verified offer the bridge may wait up to four seconds for the identical offer and faces to return before moving the pointer. This applies to cards and an enabled Skip. If refused, refresh and choose again.
- **Held control** — Read `status()` and use `recover_input()` for the outstanding release. If the game has closed, the operator may need to release the named control physically. Get a new frame.
- **Leaving the game** — Use Save + Exit on the title screen when available, or open the game menu with the gear. A closing window may return no successor or a foreground warning. Check for zero game windows with `status()` before doing anything else. Never repeat a pending exit. To check persistence, relaunch with the same test profile and verify progress. Abandon Run ends the run.
