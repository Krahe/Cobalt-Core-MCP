# Optional zone handoffs

The pilot can take a break after a zone, with the story and rewards still in memory. The pilot writes a letter to their future self. The client keeps the original instructions, the new letter and a fresh map, then gives the next decision back to the pilot. The exit stays unclicked.

## Who controls this?

**Off by default.** The Cobalt bridge can report a good moment for a break. Only the client that owns the model conversation can shorten it. Installing this ZIP, choosing Compact text, turning on Assist or enabling a journal does not enable automatic handoffs. No new MCP tool is required.

If you use a regular chat app, you can ask the pilot to leave a letter after collecting boss rewards, while the exit is visible. Keep the game and the MCP connection open. Use your client's own compaction feature if it offers one. Have the pilot call `observe_text(full=true)` before acting again. Do not carry over old input tokens. A full refresh also helps after a client-initiated reset.

## What goes in a letter?

The pilot writes to their future self in their own voice. Along with the state of the ship and open plans, there is room for a scene they care about and a lesson they learned. What did they try, what changed and what remains a guess? A pilot might keep a favorite line of dialogue or the moment a combo finally worked. They choose what to carry forward. Keep personal information, receipts and private reasoning out of the letter.

The newest letter replaces the previous one. The helper never adds a separate transcript or writes to a journal.

## Choose a policy for a custom client

| Setting | When a letter is requested |
| --- | --- |
| `Policy()` | Never. The helper returns the request unchanged. |
| `Policy("zones")` | Once per verified exit, after the boss and its rewards, before leaving. |
| `Policy("guarded")` | Break at a zone exit, or earlier on the map at 118,000 input tokens (115,000 when a boss is reachable). Skip an exit if there was an earlier break in the same zone and usage is now below 50,000. |
| `Policy("guarded", map_at=110_000, boss_at=55_000, skip_recent_below=0, note_limit=6_000)` | Restore the more frequent 3.43 breaks and previous letter budget. |

The guarded defaults are a starting point for a 200,000-token window with 24,000 tokens reserved for the next answer and room for unexpected growth. A single boss can use more than a normal fight. These thresholds are estimates. A long fight can still run past the usable budget. The helper pauses at the guard if no safe map is available. It never decides to compact in combat.

A boss, including the last one, only prompts an early letter when the counter reaches `boss_at`. At 102,000 tokens, a pilot can enter with the recent story intact. At 115,000 the pilot writes first. Allow for the fight, the ending and any interviews when choosing that threshold. Reduce it for a pilot with particularly long turns. Choose `skip_recent_below=0` to keep every exit break.

For a 256k window try `Policy("guarded", window=256_000, map_at=150_000, boss_at=150_000)`. A pilot using a larger window may prefer to keep the whole story. Set limits to match your actual model and client overhead.

## Integrate the Python helper

Use the supplied `zone_handoff.py` in the **host client**. It uses the standard library. It has no model credentials, network client or disk storage. In a VM setup the host can take this one module from a clean copy of the same game ZIP. Leave the original installation intact.

This example uses a synchronous client with Chat Completions-style dictionaries. Create one object per game. After a complete assistant tool call and its matching result, before the next model request, run the hook. Do not include unfinished exchanges. Process a terminal result, an operator stop, unresolved input or an API failure before calling the hook.

```python
from zone_handoff import HandoffPaused, Policy, ZoneHandoffs

handoffs = ZoneHandoffs(Policy("guarded"))

def prepare_next_turn(request):
    # Supply these three functions from your client, as described below.
    return handoffs.between_turns(
        request,
        count_tokens=count_request_input,
        complete_note=ask_pilot_without_executing_tools,
        observe_text=read_full_map,
    )

# In the play loop, after appending the current game reply
try:
    request = prepare_next_turn(request)
except HandoffPaused:
    # Keep the old conversation. Pause for the operator.
    raise
messages = request["messages"]  # Use these as the history for future turns.
```

- `count_request_input(request)` returns a nonnegative integer for the entire proposed input, including tool definitions, images, message overhead and cached input. Use a provider counter or a conservative upper bound. Configure exactly one of `max_tokens` and `max_completion_tokens` for decisions. The helper reserves at least that much space.
- `ask_pilot_without_executing_tools(request)` makes one separate, budgeted request to the **same pilot** and returns the first choice dictionary with `finish_reason` and `message`. The helper sets `tool_choice="none"` and an 8,000-token output ceiling including any reasoning. This is a ceiling, never a minimum length. Choose `note_limit` to fit the client and leave room for the prompt within `reserve`. Honor the operator's model and spending limits and count the letter in the bill. Do not execute tools, auto-retry or silently switch models. A refusal, incomplete answer or STOP pauses the flight.
- `read_full_map(*, full)` calls `observe_text(full=True)` on the same connection. Return the decoded, successful direct frame. Raise on an MCP error. The helper checks the map reference, location, kind and enabled target IDs and requires a fresh frame token. Only the pilot may choose the next action.

Use one call at a time. The last exchange must be an assistant function call followed by its matching `role="tool"` result with JSON text from the game. Keep the bridge's original tool names. When forwarding a game screenshot as a separate user message, give that message the reserved name `cobalt_game_image`. Never use this label for operator instructions. System, developer and operator messages are retained, including instructions received during play. The new letter replaces its predecessor, so the pilot should carry forward whatever still matters to them. Save the returned history exactly, without editing the handoff message between turns.

## What the bridge certifies

The optional `map_checkpoint` on a ready map contains the visible zone name, current node, kind and a short opaque reference for the current map. The kind is `zone_end` for a visited current boss with only enabled exit choices, `before_boss` when a boss is available, or `route` for an ordinary decision. The marker works even when the text abbreviates the graph. It grants no input rights. Only the real targets and newest frame token authorize a choice. A reward screen, a future exit, an unresolved action and the final results screen are not sector breaks.

The letter and refresh use the client's existing consent and privacy settings. No pilot journal or photographs are required. A handoff is an extra inference and can reduce cache reuse. Its purpose is to keep a run within context. It cannot guarantee lower costs, tactical continuity or a win.

If anything fails, preserve the original history. A refresh may already have spent the previous frame, and a model call may already have been billed. Stop automated play and reconcile the outstanding call before resuming. The helper keeps its break state in memory for one connection. After a restart, restore your client's last completed history and connection state before considering another handoff.
