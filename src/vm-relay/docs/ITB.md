# Into the Breach in a Windows VM

Install relay 0.1.20 on both computers. The VM also needs your game and the separately supplied ITB Windows preview 0.1.1 or a compatible campaign runner. Use one controller per launch. Keep the guest unlocked, with a fully visible 1280 × 720 game client. Disable overlays and notifications.

## Choose a mode inside the VM

| Mode | Launch inside the VM | Paste after choosing 2 in Connect VM.cmd | What the host gets |
| --- | --- | --- | --- |
| Full ITB kit | **Play-Test.cmd** | The local ITB installation folder with `MANIFEST.json` and `mcp.generated.json` | 4 default tools, or 6–8 tools for a named pilot |
| Raw flight | **Play-VM.cmd** or a compatible runner | Fresh flight folder containing `000.json` | 2 tools |

### Full ITB kit

1. Install the exact supported ITB preview in a local folder outside the exchange and relay. Use its **Setup.cmd** inside the VM. Keep the installed files in place. Extra files in the release tree, including old bytecode, prevent attachment.
2. With the game closed, optionally run **Choose-Pilot.cmd** there. A named pilot can read and write its journal with `itb_journal` and `itb_note`. Enable `itb_photo` and `itb_inbox` separately if desired. These permissions let the host client request saved pictures and operator messages. Keep personal information out of both.
3. Run **Play-Test.cmd** inside the VM. Wait for the game to be ready. This starts the local game helper used by the full bridge. Connect VM will start the bridge itself. Leave the VM's local MCP client disconnected.
4. On the host, check `itb_status` before `itb_observe`. Confirm the pilot, permissions and ready state. Try `{"view":"full","image":true}` for detailed game information. Supported views are `standard`, `compact` and `full`. Set `image` to false for text alone. The ITB kit's flight guide explains the screen, tactical details and controls.

### Raw flight

- Use the ITB kit's **Play-VM.cmd** or the existing trusted runner to launch the game. Leave it watching a fresh flight for numbered `.req` files. Stop other controllers.
- Select a folder like `flight12a` (pattern `flight[0-9a-z]+`). Its `000.json` must report `ready`, a positive game PID and schema `itb.campaign.v1`. Reject previous requests or replies, `.pending` files, `done.json`, `.itb-relay-owner`, links and junctions.
- Keep the flight separate from the relay exchange. Restrict writes to the runner and guest adapter. Never expose the runner's working share to the MCP client.

## Preview in kit mode

The full kit also offers `itb_preview` on a settled player turn. Send the current moment, mech ID and target cell. The optional origin is a hypothetical firing position. The answer leaves the game and the original moment unchanged. Use the game kit's pilot guide for detailed examples. Match relay 0.1.20 on both machines with kit 0.1.1. Keep earlier installs separate.

## Connect and check without playing

1. Run **Host Setup.cmd** on the host. Use a dedicated empty folder for `GameRelayShare` and separate local relay copies on both machines. Keep the pairing code private.
2. Run **Connect VM.cmd** in the VM, pair if prompted, choose **2** and paste the folder for your mode from the table above. Leave the console open. Return focus to the game manually.
3. At **READY**, run **Check Link.cmd** on the host and choose **2**. A pass confirms the link and tool count without sending a game request. Capture and focus remain unchecked.
4. Add the `itb_vm` entry from the host's **itb-vm.json** to one MCP client. Disable automatic tool retries.

## Play one batch at a time

Call `itb_observe` with `{}` to request the default view with a 768 × 432 PNG without sending controls. The accompanying JSON gives `screen` and a one-use `moment`. The optional battle sample follows capture and may differ during animations. Raw flight mode reports just a few fields such as `turn`, `busy` and `player_turn`.

To hover without clicking, substitute the latest moment and call `itb_act`.

```json
{"moment":"<replace with latest moment>","actions":["h380,216"],"wait":0.5}
```

You have **five minutes (300 seconds)** from each new view to submit your decision. A new observation replaces the previous moment. Each moment authorizes one batch. On expiry, observe again and choose from the fresh view. Send 1–30 controls and a final `wait` of 0–15 seconds. The separate 120-second estimated execution limit keeps long batches within the receipt deadline.

| Control | Meaning |
| --- | --- |
| `34`, `380,216` | Click a board cell (digits 0–7) or image pixel (x 0–767, y 0–431). Prefix `h` to hover or `r` to right-click. |
| `dx,y,x,y` | Drag between two image pixels. |
| `1 2 3 Escape space Return r q w e z Tab` | Allowed keys, each a separate string. |
| `w500` | Wait 500 ms. Maximum 8,000 ms each and 22,000 ms combined. |
| `uibattle`, `atSXY`, `readySXY`, `spentS`, `checkN` | Check a screen, position, readiness, spent slot or turn. Slots S are 0–2. The tool description lists accepted screens. |
| `turnN` | Wait for turn N, 1–9. This must come last. |

The relay provides no focus, desktop, shell or file browser tools. Keep pairing data, generated configuration, raw logs, notes and account names out of chat and issue reports.

## Stop and recover

- **Confirmed batch stop** — Some controls may have taken effect. Observe again before choosing new actions.
- **Lost link, uncertain delivery or timeout** — Stop. Have the operator inspect the game and runner. Never replay the batch, remove claim files or renumber receipts to reconnect. The runner waits up to 140 seconds for a receipt. The full kit's relay allows up to 150 seconds for a tool reply. Allow at least 180 seconds in the host client.
- **Normal shutdown** — Wait for the current reply, then disconnect the host client. If the guest console is still waiting, press Ctrl+C there while idle. The relay leaves the game and runner running.

A clean close before the first game request releases the claim. Once even an observation has been submitted, a new connection requires a fresh operator-prepared flight.
