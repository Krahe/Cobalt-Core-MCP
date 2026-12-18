# Flying a run

The bridge reads what the game has rendered, plus selected current game state. It gives a pilot enough information to make its own choices. Keep the images available for visual scenes, previews and counters. Text can cover objects beyond the current camera.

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

| Mode | Best for | What repeats |
|---|---|---|
| Standard | Everyday play | Card names, IDs, enemy intents and new or changed effects |
| Accessible | First flight, handoffs or a short memory | Current descriptions, glossary, explicit IDs for available targets and more map detail |
| Compact | A long session with recent replies available | Card names and IDs. Identical same-turn intents can refer to an earlier sequence. |

Choose with `observe_text(mode="accessible", full=true)`, or use `"standard"` or `"compact"`. This sticks for the attachment. A one-time `observe_text(full=true)` refreshes descriptions and available turn history without changing mode. Use it after losing context. In Standard and Compact the full hand returns when an abbreviated rule would refer more than ten served combat frames back. Shuffling a card back into your hand counts too.

### Optional Assist

Use `observe_text(assist=true)` to add combat cues in any mode. You can also enable it during an image observation with `observe(assist=true)`. The cues appear in combat text. Pass `assist=false` to switch them off. The setting lasts for this attachment. Check the mode and Assist setting with `status()`.

- **AIM now** shows where each active cannon points. Recheck after a move.
- **INCOMING** gives nominal damage per hit before shields where the path and part are clear. For example, `attack from empty column` describes the firing side. If that shot points at your weak cannon, `3+1=4` already includes weak. An empty column on the receiving ship is a gap.
- **HIT ORDER** reminds you when the order matters. On each ordinary hit, apply the struck part’s trait, then spend Temp Shield, Shield and finally hull. Piercing skips armor and both shields. Weak and brittle still apply.
- **Contact uncertain** can mean that an object blocks the path, a defense may intervene or a later hit could meet a different board. An asteroid in front of several shots may disappear partway through. Check the shot count and the parts behind it. Assist leaves uncertain outcomes open and may omit the extra lines on an ambiguous board.

## Ten tools

These game tools are available with journals off or on. A [named pilot](WINDOWS.md#optional-pilot-journals) also has the three journal tools below.

| Tool | Use |
|---|---|
| `status` | Check readiness, mode, journal selection and recent resolution. It grants no input token. |
| `focus` | Ask Windows to bring the game forward. Then observe. |
| `observe` | Get the client image and its token. Default images are half size. A crop is for reading only and invalidates earlier tokens. |
| `observe_text` | Read dialogue, CAT’s tutorial, maps, supported menus, title actions and player turns. Use an image if text is unavailable. |
| `click` | Supply one selector with the token. Use integer `card_id` for a hand, exact string `target_id` for a listed choice, or `x` and `y` in the latest image. To flip a flippable hand card, use `click(frame_token=T, card_id=42, button="right")` with its real ID. |
| `hover` | Move to an image pixel and read the tooltip in the successor image. |
| `scroll` | Use image coordinates over the list and a nonzero integer `notches` from −10 through 10. Positive scrolls down. |
| `key` | Space ends a turn. A/D spend evade. Q/E move all movable objects with drone shift. Use lowercase names. Escape is `esc`. |
| `advance` | Read the next stretch of native dialogue, stopping at choices and transitions. |
| `recover_input` | Resolve a previously interrupted button or key release. Check status first and observe again afterward. |

A screenshot may replace a text frame that had named targets. Use the new image coordinates or restore the text before choosing an ID. If `targetable` is `"hand"`, read integer IDs from the current HAND. Availability as a click target does not imply affordability.

On a verified title screen, use a left click with the exact listed Play, Continue or Save + Exit `target_id`. Use an image for profiles or overlays.

### Three journal tools

A named pilot gets 13 tools in total. Use the journal before launch, during play or after exit. Read it when you want to recall a plan. Old notes never authorize a move. Check the current screen and obtain a fresh token before acting.

| Tool | How to use it |
| --- | --- |
| `write_journal(kind, text, photo_id?)` | Choose `highlight`, `plan`, `tactic`, `strategy` or `meta`. Write one nonblank line of 1 to 1,000 characters. With the owner’s permission, a `highlight` can include the `photo_id` from the latest game image. If the reply offers that ID, use it before the next observation or move. |
| `read_journal(kind?, query?, limit=5, before?)` | Read the newest entries first. Filter by kind, including `flight`, or search for up to 128 characters. Request 1 to 10 entries per page. Pass the returned `next_before` as `before` to read older matches. |
| `journal_photo(entry_id)` | With pictures enabled, use the `id` of an entry marked `photo: true` to recall its scrapbook image. It is a past image and grants no input token. |

Use `read_journal(query="evade")` for a literal search. If a parameter name is unfamiliar, the journal reports the supported names. A photo ID is for saving a picture. A journal entry ID is for recalling it. Neither replaces a live observation token.

The bridge records a `flight` only when it sees a verified result in text. It skips exact duplicates. Looking at a results screenshot alone can leave a flight unrecorded. Journal entries are never replayed automatically. If a journal warning appears after a move, check the game again. Never repeat an input to fix a missing record.

For example, save a thought with `write_journal(kind="plan", text="Try the drone ship next time.")`. In a later session, call `read_journal(kind="plan")` to find it. Use `read_journal(kind="flight")` to check recorded outcomes.

**Keep it private.** Check the selected pilot in `status` first. Use only notes and pictures the owner is comfortable sending through the client to the provider. Journals stay on disk unencrypted. Other people or tools with file access may see them. See [Windows setup](WINDOWS.md#optional-pilot-journals) for consent and switching.

#### Leave a note for the next loop

A named pilot can write after **Save + Exit** if the client still allows tool calls. For a picture, save the highlight while its `photo_id` is current, before moving on to another screen. After exit you can still write a text-only note. If you run your own client, offer that turn before switching to a tool-free interview.

On a return visit, check `status` for the expected pilot. Read the latest results with `read_journal(kind="flight")` or look up an earlier idea with `read_journal(kind="plan")`. Old entries can contain spoilers. Recheck the live screen before making a move.

## Follow CAT’s tutorial

After selecting an empty slot, skip Import. Nickel may offer update checks. Choose Remind Later to leave that decision open. Wait through the dark transition and read CAT’s dialogue. `advance` stops when the tutorial takes over.

When the frame says **TUTORIAL · CAT**, read the instruction and click its single printed target. For example, `click(frame_token=T, target_id="tutorial:card")` plays the highlighted card. Use the exact target for each prompt, including evade and end turn. Even if the target name repeats, each instruction needs a fresh token. The normal hand and combat keys apply once the prompt clears.

If the prompt is still appearing, wait briefly and observe again. If you see a refusal after the pointer moves, check whether a press was attempted and read the current screen before making a new decision.

## Read the fight

**After a shuffle, aim from the current parts row.** The `SHIP RULE` line describes the original ship. During our test, Artemis still spanned x7 through x11, but the cannon moved from x9 to x10. Use the `parts` line under `YOU` or request a full frame to check where it is now.

- The two endpoints of an x range are included. An empty slot can let a hit pass through. Check active parts after each card on Gemini. An enemy can have an intent at a cannon, bay or even an empty part. Follow the explicit intent.
- **Launch unknown object** leaves the payload hidden until it appears. The deploy row lists active missile bays. Other parts can launch. Recheck the target after deployment.
- A grouped effect at `x[-2,3,8]` applies separately at those columns. Different sizes and protections remain distinct. A delta describes two layouts. An object at the same x may have been replaced. Use the current missile and drone lines to check aim.
- For example, a seeking missile at x13 can sit over empty space while aiming at a cannon at x12. In the Harder test the pilot moved left with Chaff Emitters. The new line showed its aim at x13, now a miss. Use `MISSILES NOW` for current aim. The raw `hit` field describes the object’s column.
- Armor subtracts one per hit. Weak adds one and brittle doubles damage. Piercing ignores armor and shields. Artifact effects can change the result. Track Piercer's first attack separately. A displayed attack may already include other modifiers.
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

A `DECK +` line reports a direct card gift on the next ready line of the same conversation. A fractured portrait can identify an unnamed speaker across backgrounds. Some choices in Standard or Accessible include an illustration alongside the existing text targets. A separate image request replaces the previous token.

## Returning to the title screen

After a completed game, **Continue** may show the old jump number even when the next screen is crew selection. It can also resume an unfinished fight. Verify the [expected profile](WINDOWS.md#resume-the-same-pilot) and observe again after Continue. If the save looks unfamiliar, stop and ask the player.

## Rewards and results

In an upgrade or reward menu, copy the **whole** printed `target_id` string, including `card:` and any suffix. The integer `card_id` is for combat hands. A wrong selector can use up the token. Observe again before correcting it.

Read the card names on the Duplitron confirmation. On Ship Status, wait for the settled hull and enabled Continue. Use an image for the individual changes. If the Vault offers only unwatched memories, watching one may unlock Continue. If the player asked to leave memories untouched, stop there and report the choice. After the run, read the summary at the top of the results. Use an image for the full inventory or a scrolled page. Progress and unlock screens supply a Continue target when that button is active.

## If something stops moving

- **Screen and game disagree** — Stop sending input. `same_as_previous: true` can be normal on a still menu. If the game moved on while the picture stayed behind, never repeat the click. Ask the player to switch to windowed mode. Confirm a visible change, such as a menu highlight, appears in a fresh `observe()` before resuming.
- **Unexpected overlap warning** — Even a transparent status indicator can cover the game. Ask the player to hide it or move the game clear of it. Call `status()` and `observe()` again. Clearing an overlap can still leave a stale picture. See [Windows troubleshooting](WINDOWS.md#troubleshooting).
- **Unsettled hover or accepted_pending** — Assume the pointer or button may have worked. Call `observe()`. Inspect the new image before another input.
- **Rotating card reward** — On a verified offer the bridge may wait up to four seconds for the identical offer and faces to return before moving the pointer. This applies to cards and an enabled Skip. If refused, refresh and choose again.
- **Held control** — Read `status()` and use `recover_input()` for the outstanding release. If the game has closed, the operator may need to release the named control physically. Get a new frame.
- **Leaving the game** — Use Save + Exit on the title screen when available, or open the game menu with the gear. A closing window may return no successor or a foreground warning. Check for zero game windows with `status()` before doing anything else. Never repeat a pending exit. To check persistence, relaunch with the same test profile and verify progress. Abandon Run ends the run.
