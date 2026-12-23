# Into the Breach with an existing campaign runner

The relay requires an existing Windows GameStation-ITB `campaign_guest.py` runner. It includes no public ITB installer, game files, campaign runner, lab persona or player history.

## Prepare the VM

- Use the existing trusted runner to launch the game. Leave it watching a fresh flight for numbered `.req` files. Stop other controllers.
- Select a folder like `flight12a` (pattern `flight[0-9a-z]+`). Its `000.json` must report `ready`, a positive game PID and schema `itb.campaign.v1`. Reject previous requests or replies, `.pending` files, `done.json`, `.itb-relay-owner`, links and junctions.
- Keep the flight separate from the relay exchange. Restrict writes to the runner and guest adapter. Never expose the runner's working share to the MCP client.
- Keep **Into the Breach** in the foreground with a **1280 × 720 client area**. Clear overlays and notifications. Anything covering the game could appear in the image.

## Connect and check without playing

1. Run **Host Setup.cmd** on the host. Use a dedicated empty folder for `GameRelayShare` and separate local relay copies on both machines. Keep the pairing code private.
2. Run **Connect VM.cmd** in the VM, pair if prompted, choose **2** and paste the full flight folder path seen by the VM. Leave the console open. Return focus to the game manually.
3. At **READY**, run **Check Link.cmd** on the host and choose **2**. A pass confirms the link and two tools without sending a game request. Capture and focus remain unchecked.
4. Add the `itb_vm` entry from the host's **itb-vm.json** to one MCP client. Disable automatic tool retries.

## Play one batch at a time

Call `itb_observe` with `{}` to request a 768 × 432 PNG without sending controls. The accompanying JSON gives `screen` and a one-use `moment`. The optional battle sample (`turn`, `busy`, `player_turn`) follows capture and may differ during animations.

To hover without clicking, substitute the latest moment and call `itb_act`.

```json
{"moment":"<replace with latest moment>","actions":["h380,216"],"wait":0.5}
```

Moments expire after 120 seconds. Review the new image and moment after each successful batch. Send 1–30 controls and a final `wait` of 0–15 seconds. Split long batches.

| Control | Meaning |
| --- | --- |
| `34`, `380,216` | Click a board cell (digits 0–7) or image pixel (x 0–767, y 0–431). Prefix `h` to hover or `r` to right-click. |
| `dx,y,x,y` | Drag between two image pixels. |
| `1 2 3 Escape space Return r q w e z Tab` | Allowed keys, each a separate string. |
| `w500` | Wait 500 ms. Maximum 8,000 ms each and 22,000 ms combined. |
| `uibattle`, `atSXY`, `readySXY`, `spentS`, `checkN` | Check a screen, position, readiness, spent slot or turn. Slots S are 0–2. The tool description lists accepted screens. |
| `turnN` | Wait for turn N, 1–9. This must come last. |

There are no focus, desktop, shell, file or history tools. Keep pairing data, generated configuration, raw logs and account names out of chat and issue reports.

## Stop and recover

- **Confirmed batch stop** — Some controls may have taken effect. Observe again before choosing new actions.
- **Lost link, uncertain delivery or 140-second receipt timeout** — Stop. Have the operator inspect the game and runner. Never replay the batch, remove claim files or renumber receipts to reconnect.
- **Normal shutdown** — Wait for the current reply, then disconnect the host client. If the guest console is still waiting, press Ctrl+C there while idle. The relay leaves the game and runner running.

A clean close before the first game request releases the claim. Once even an observation has been submitted, a new connection requires a fresh operator-prepared flight.
