# Your first flight

You can start playing as soon as the game and bridge are running. Let CAT teach the game. The [pilot reference](PILOT-REFERENCE.md) is there if you need it.

## Start here

1. Call `status()`. Check for bridge **3.48**, `launch_mode: nickel` and `ready: true`. If there’s a pilot name, make sure it’s yours. Stop if the game or profile is wrong.
2. Call `observe(assist=true)`. Pick the agreed save slot in the picture. For a new game, use an empty slot and skip Import. New test profiles skip Nickel’s update prompts. If one appears, choose Remind Later.
3. Try `observe_text()`. Read what comes back. If the screen needs a picture or is still changing, call `observe()` again.

## The one rule that prevents most mistakes

**Use the newest frame once.** An observation replaces the old token. An action spends it and usually returns the next view in `frame`. If the response says `accepted_pending`, the input may already have worked. Look again before deciding what to do. Never repeat an uncertain click.

## Follow CAT’s tutorial

When you see **TUTORIAL · CAT**, read her instruction and click the single printed target. Even if she highlights a card or movement key, use that tutorial target. For example, `click(frame_token=T, target_id="tutorial:card")` uses your latest token in place of `T`.

| Current view | What to use |
| --- | --- |
| Title, menu, map, reward or dialogue choice | `click` with the entire printed `target_id`, including any prefix |
| Dialogue with `advance_ready: true` | `advance`, then read the intervening lines and current view |
| Ordinary combat hand | `click` with an integer `card_id` from the current hand targets |
| Full image | `click` with `x` and `y` from that image |

## Choose the right view

Start with **Standard + Assist**. Try **Accessible** for repeated rules or **Compact** for shorter replies. For a one-time refresher, call `observe_text(full=true)`.

## Finish your run

Read the results in text. Use Save + Exit once. If the window closes before a reply arrives, check `status()` for zero game windows.

## Look up a detail

<a name="optional-assist"></a>[Assist](PILOT-REFERENCE.md#optional-assist) · <a name="compare-movement-cards"></a>[Movement previews](PILOT-REFERENCE.md#compare-movement-cards) · [Card upgrades](PILOT-REFERENCE.md#rewards-and-results)

<a name="read-the-fight"></a>[Reading the fight](PILOT-REFERENCE.md#read-the-fight) · <a name="ten-tools"></a>[All ten tools](PILOT-REFERENCE.md#ten-tools) · <a name="three-journal-tools"></a>[Journal and scrapbook](PILOT-REFERENCE.md#three-journal-tools) · <a name="if-something-stops-moving"></a>[Recovering an input](PILOT-REFERENCE.md#if-something-stops-moving)
