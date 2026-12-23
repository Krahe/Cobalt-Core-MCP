# Game VM Relay 0.1.16

Let an AI client on your PC use one game inside a Windows virtual machine. You can keep using your PC while the game has its own mouse, keyboard and foreground window in the VM.

**Start with [START HERE.html](START%20HERE.html)** from the extracted ZIP. The relay has no model, subscription or API key requirement of its own. Your client handles model access and billing.

| In the VM | What the host gets | What you supply separately |
| --- | --- | --- |
| Cobalt Core | `cobalt_vm` with ten game tools or thirteen for a named pilot | Windows preview [3.33](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.33) through 3.44, the game, standard Python 3.14 x64 and Nickel 1.21.3. Run the game's Setup.cmd first. |
| Into the Breach | `itb_vm` with 4–8 kit tools, or 2 raw flight tools | The separate [ITB Windows preview 0.1.1 or a compatible campaign runner](docs/ITB.md) and your own game. |

Use **one active game and one controlling client**. The host and guest each need a writable **local** extraction on 64-bit Windows. This preview targets Windows 10 and 11 x64. Use a VM with working graphics, a logged-in desktop and a read/write shared folder. We tested VMware Workstation. The relay has no TCP listener. No administrator access or system Python installation is required for the relay itself.

## Waiting between moves

During long pauses the host sends a small heartbeat so the guest knows the client is still there. The VM removes each heartbeat it reads so a VMware shared folder can accept the next one. The host also allows up to 12 seconds for a busy Windows share. Update both computers together. The relay never automatically repeats a game action. If the connection closes, reconnect, check the pilot and observe the board before deciding what to do.

## First pairing

1. **Both computers.** Extract the relay locally on each side. The first host launch asks before downloading about 17 MB of [hash-checked runtime packages](docs/OFFLINE.md). The VM can install its copy from the host share. Neither step changes system Python. Choose a new folder when upgrading.
2. **Host.** Double-click **Host Setup.cmd**. Accept the suggested empty folder or supply a new one. In VMware Workstation, install VMware Tools in the guest if needed, enable Shared Folders, and give the VM read/write access to **only that new folder** under the share name `GameRelayShare`. Host Setup puts a pairing marker and four verified runtime archives in that folder. Keep the rest of the kit on local disks. Keep the code private.
3. **VM.** Double-click **Connect VM.cmd**. Accept the suggested path if the share name matches. Otherwise paste the path as seen in the VM. Wait for the runtime check to finish, then paste the code from the host once. The hidden prompt is normal. Choose 1 for the local Cobalt installation or 2 for the local ITB installation or a fresh ITB flight. The choice stays with the VM operator.
4. **Host.** At **READY**, run **Check Link.cmd** and choose the same game. PASS verifies the connection and tool list without requesting a screenshot or sending a move. Keep the VM console open.
5. **Host.** In your image-capable stdio MCP client, add only the entry for the selected game from the file next to Host Setup.cmd. Use `cobalt-vm.json` or `itb-vm.json`. Keep unrelated settings in place. For a client with separate fields, use the exact command and each argument from that file. The VM's local paths belong in the VM.
6. **VM.** Keep the actual game visible and in front. Confirm the guest responds to the first approved action and that the host pointer remains yours. Minimize the VMware viewer only after checking the connection. Keep the guest unlocked and the host awake.

### Cobalt Core

On the VM, follow the Windows setup guide for your Cobalt Core MCP release. For 3.34 through 3.44, open **QUICKSTART-WINDOWS.md** in the extracted folder. For 3.33, use the [3.33 setup guide](https://github.com/Krahe/Cobalt-Core-MCP/blob/v3.33/docs/WINDOWS.md). Keep each release in its own folder. Select an optional pilot before opening the link. Run **Play-Test.cmd** from that installation for its isolated test save. The relay does not install or start the game.

To change pilots, finish and close the game, disconnect the client and rerun **Choose-Pilot.cmd** on the VM. Reopen the VM relay and reconnect the host client in a fresh conversation. The host entry stays the same.

Try this before authorizing any input.

> Use only cobalt_vm. Call status. Verify that the bridge matches the selected release (3.33 through 3.44) and the pilot is correct. Call observe when Nickel is ready. Describe the screen. Wait for permission before clicking or pressing a key.

Compare the picture to the VM window. Make sure the save is correct. The bridge checks the game executable, but cannot prove which save was launched. If the pilot can see a journal, check whose it is and whether photo access is intended. Enable only the tools you mean to share.

With a named pilot in 3.38 through 3.44, call `read_journal` with `kind="recent_photos"` to list temporary game images. To view one, pass its `photo_id` to `journal_photo`. For a saved journal picture, pass the journal entry's `entry_id`. Use exactly one ID per call. Versions 3.33 through 3.37 support only `entry_id` on `journal_photo`. The bridge controls photo access.

### Into the Breach

For the full [ITB experience](docs/ITB.md), run the separate ITB kit's **Setup.cmd**, optionally **Choose-Pilot.cmd**, then **Play-Test.cmd** inside the VM. In the relay choose **2** and paste the ITB installation folder. The host gets the kit's tactical views, optional images and any journal, photo and inbox tools enabled by the operator.

For the two-tool interface, launch **Play-VM.cmd** or a compatible runner and paste its fresh flight folder instead. Connect one controller only. In both modes, each fresh observation gives you a one-use moment valid for 300 seconds.

## Ending and reconnecting

- Finish any outstanding move. Save and exit from the game if appropriate. Disconnect the MCP client. If the VM console is still waiting, press Ctrl+C in that console while idle. Closing the link leaves the game itself running.
- A real client connection uses one invitation. Each time the client disconnects, run **Connect VM.cmd** again. Check Link can be used before the client connects without consuming the play connection. If your client connects for discovery and then closes, reopen Connect VM before the next connection. After an ITB observation or action, use a new flight.
- Send **one call at a time**. Disable automatic retries. If configurable, allow at least 180 seconds for a tool response. A disconnect, cancellation, crash or timeout can leave the action outcome uncertain. Check the game first. Never replay a move blindly.
- To recover the pairing code, run Host Setup on the original PC. To change the saved guest connection use **Pair Again.cmd** on the VM. To retire a code or replace a missing pairing folder, stop both ends, unshare the old folder, extract a fresh host copy and choose a new empty folder. Pair the VM again. Remove stale client entries. Do not delete game saves.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Missing runtime or download denied | Use the [offline instructions](docs/OFFLINE.md). Keep security and hash checks enabled. |
| Missing marker or code refused | Check that the guest sees `GameRelay.link` and can write in the chosen share. Try the original host code. Use a dedicated share outside both kits. |
| No available link | Connect VM must show READY for the same game. Close competing clients. Check both Windows clocks and reconnect. |
| Cobalt verification failed | Extract a supported Windows release (3.33 through 3.44) into a fresh folder. Run its Setup.cmd and select the VM's generated file from that folder. Do not copy a host environment into the VM. |
| ITB won't attach | Match **Play-Test.cmd** with the kit folder, or **Play-VM.cmd** with the flight folder. Use the exact supported kit, with no extra files in its source tree. Check that no other controller owns this flight. A used flight cannot be reopened here. |
| Wrong pilot, wrong save or stale picture | Stop. Verify the selected profile and foreground window in the VM. Clear overlapping windows. Take a fresh observation before continuing. |

See [What we tested](docs/TESTING.md) for the scope of this preview. Read [Security and privacy](SECURITY.md) before sharing any folder. Please report the stage that failed, the game and versions, and a paraphrase of the error. Leave out codes, paths, screenshots, raw receipts, journals and client settings.
