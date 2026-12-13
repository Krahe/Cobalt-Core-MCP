# Flying a run

The bridge reads what the game has rendered, plus selected current game state. It gives a pilot enough information to make its own choices. Keep the images available for visual scenes, previews and counters. Text can cover objects beyond the current camera.

## The one rule that prevents most mistakes

**Use the newest frame once.** An observation replaces the previous frame. An input consumes its token. Treat a refusal, timeout, scene change or interruption as a reason to look again. Tokens expire after 60 seconds. A successful input normally returns its successor under `frame`. Read that frame before doing anything else.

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

## Ten tools

| Tool | Use |
|---|---|
| `status` | Check readiness, mode and recent resolution. It grants no input token. |
| `focus` | Ask Windows to bring the game forward. Then observe. |
| `observe` | Get the client image and its token. Default images are half size. A crop is for reading only and invalidates earlier tokens. |
| `observe_text` | Read dialogue, maps, supported menus and player turns. Use an image if text is unavailable. |
| `click` | Supply one selector with the token. Use integer `card_id` for a hand, exact string `target_id` for a listed choice, or `x` and `y` in the latest image. To flip a flippable hand card, use `click(frame_token=T, card_id=42, button="right")` with its real ID. |
| `hover` | Move to an image pixel and read the tooltip in the successor image. |
| `scroll` | Use image coordinates over the list and a nonzero integer `notches` from −10 through 10. Positive scrolls down. |
| `key` | Space ends a turn. A/D spend evade. Q/E move all movable objects with drone shift. Use lowercase names. Escape is `esc`. |
| `advance` | Read the next stretch of native dialogue, stopping at choices and transitions. |
| `recover_input` | Resolve a previously interrupted button or key release. Check status first and observe again afterward. |

A screenshot may replace a text frame that had named targets. Use the new image coordinates or restore the text before choosing an ID. If `targetable` is `"hand"`, read integer IDs from the current HAND. Availability as a click target does not imply affordability.

## Read the fight

- The two endpoints of an x range are included. An empty slot can let a hit pass through. Check active parts after each card on Gemini. An enemy can have an intent at a cannon, bay or even an empty part. Follow the explicit intent.
- **Launch unknown object** leaves the payload hidden until it appears. The deploy row lists active missile bays. Other parts can launch. Recheck the target after deployment.
- A grouped effect at `x[-2,3,8]` applies separately at those columns. Different sizes and protections remain distinct. A delta describes two layouts. An object at the same x may have been replaced. Use the current missile and drone lines to check aim.
- For example, a seeking missile at x13 can sit over empty space while aiming at a cannon at x12. In the Harder test the pilot moved left with Chaff Emitters. The new line showed its aim at x13, now a miss. Use `MISSILES NOW` for current aim. The raw `hit` field describes the object’s column.
- Armor subtracts one per hit. Weak adds one and brittle doubles damage. Piercing ignores armor and shields. Artifact effects can change the result. Track Piercer's first attack separately. A displayed attack may already include other modifiers.
- A deck name identifies the deck. Its color is an extra cue. When a crew member is missing, a marked card can restore them in place of its normal effects. A card with no card actions can still trigger ship or artifact effects.
- `shardCost2[partial1/2]:heal3` means the healing preview only has one of the two shards it needs. Read each effect separately. Check funding in hand, since reward previews use a different balance.
- On Tiderunner, playing your sole card does not move the ship. In Sports aim at ENEMY GOAL. The native ownership flag can be counterintuitive.
- An absent counter is unknown. Hover the icon. In 3.25 this includes Crosslink and Heat Distiller. A visible zero for Flywheel, Regenerator or Overclocked Generator can be reported explicitly.

## Keep the story

Read the first line with `observe_text`. When `advance_ready` is true and there are no choices, use `advance(frame_token=T)`. Read from the top of `frame.text`. Intervening lines appear before CURRENT. At a choice, use a current `dialogue_targets.choices[].id` with `click`. No choice is made automatically.

Each batch has a ten-click cap and a time budget. After `step_cap` or `call_limit`, read the new line and use its token if Next is still available. `receipts="file"` can keep successful detailed click records on disk while returning the transcript. Some responses still return the full records inline. On uncertainty read `dialogue_history` and call `observe()` for the current picture. Never replay the last Next just to get the missing frame.

Combat speech bubbles record fully printed lines visible together. Their order can be unknown and brief lines can pass between observations. Take a picture for expressions, scene transitions and moments you want to linger on.

## If something stops moving

- **Unsettled hover or accepted_pending** — Assume the pointer or button may have worked. Call `observe()`. Inspect the new image before another input.
- **Rotating card reward** — On a verified offer the bridge may wait up to four seconds for the identical offer and faces to return before moving the pointer. This applies to cards and an enabled Skip. If refused, refresh and choose again.
- **Held control** — Read `status()` and use `recover_input()` for the outstanding release. If the game has closed, the operator may need to release the named control physically. Get a new frame.
- **Leaving the game** — On Begin Timeloop use `esc`, or open the menu with the gear. Choose Save + Exit. A foreground warning may follow the closing window. Check for zero windows with `status()`. Abandon Run ends the run.
