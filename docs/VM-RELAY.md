# Play Cobalt Core from a Windows host

**Game VM Relay 0.1.11 · Cobalt Core MCP 3.42 · Windows x64 prerelease**

Use this setup to keep your AI client on your everyday PC (the **host**) while the game uses the mouse and keyboard inside a Windows virtual machine (the **guest**). If your client runs inside the guest too, follow [Windows setup](WINDOWS.md) and skip the relay.

[Downloads](#downloads-and-requirements) · [Pairing](#pair-the-host-and-guest) · [Host client](#connect-the-host-client) · [First screen](#check-the-first-screen) · [Reconnect](#reconnect-or-change-pilots) · [Troubleshooting](#troubleshooting)

## Downloads and requirements

Download the two original ZIPs and [check both SHA-256 values](TESTING.md#windows-preview-342). Use **Extract All** and choose fresh, writable local folders. Keep the game tools and relay in separate folders outside the shared folder.

**Upgrading from 3.39?** Use Relay 0.1.11 on both computers for the 3.42 game tools. Each relay version checks the exact releases it supports. Keep earlier game folders for their saves and journals.

| Download | Host PC | Windows guest |
| --- | --- | --- |
| [Cobalt Core MCP 3.42](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.42/cobalt-game-rig-3.42-windows-preview.zip) | No installation needed | Extract once and run `Setup.cmd` |
| [Game VM Relay 0.1.11](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.42/Game-VM-Relay-0.1.11-Windows-x64.zip) | Extract locally and open `START HERE.html` | Extract a separate local copy of the same ZIP |

- **Both computers** need Windows 10 or 11 x64 and accounts you control and trust. Keep their clocks synchronized. The guest needs working graphics, an interactive desktop and read/write access to one dedicated folder on the host. These steps use VMware Workstation with VMware Tools installed in the guest.
- **Host** needs one image-capable AI client that supports local stdio MCP. The client handles model access and billing. The relay has no model or API key requirement.
- **Guest** needs Cobalt Core, standard Python 3.14 x64 with pip, and Nickel 1.21.3. With the game closed, follow [Install](WINDOWS.md#install) in the guest. Setup can download Nickel and installs the locked Python wheels in the game tools’ own `.venv`. Wait for the local ten-tool **PASS** on a fresh install. Choose an [optional pilot](WINDOWS.md#optional-pilot-journals) now. Leave `mcp.generated.json` in the guest. Skip the local client connection.

### Relay runtime and offline setup

The relay buttons use Windows PowerShell 5.1 to prepare a private runtime on each side. The relay needs neither administrator access nor a system Python install. The game tools still require their own Python setup in the guest.

On first use, **Host Setup.cmd** can download about 17 MB from Python.org and PyPI’s file host. It checks the hashes of four packages for embedded Python 3.14.11 x64, cryptography 51.0.1, cffi 2.1.1 and pycparser 3.12. It copies the archives into `packages` in the dedicated share. The guest verifies them again and installs its own runtime locally. When all four archives are there, the guest needs no internet for relay setup.

For an offline host, use the exact four downloads listed in `docs/OFFLINE.md` inside the relay ZIP. Leave the files unopened with their original names in a local `packages` folder beside `Prepare Runtime.cmd` on the host. Run **Host Setup.cmd** as usual. For offline game setup, separately supply [Nickel and the locked Windows wheels](WINDOWS.md#optional-command-line) in the guest.

## Pair the host and guest

1. **Host** — Double-click **Host Setup.cmd**. Approve the runtime download if needed. Accept the suggested folder or choose a new, empty local folder for this pair. Setup creates `GameRelay.link`, copies the runtime packages and displays a private pairing code.
2. **Host** — In VMware Workstation, enable **Shared Folders**. Share only the folder just prepared, give the guest read/write access and name the share `GameRelayShare`. Keep both relay installations, the game folder, drives, saves and journals out of the share.
3. **Guest** — In the guest’s local relay folder, double-click **Connect VM.cmd**. Press Enter for `\\vmware-host\Shared Folders\GameRelayShare` or enter the path as the guest sees it. Wait for runtime setup to finish. Enter the code only at the guest pairing prompt. Hidden input is normal.
4. **Guest** — Choose **1** for Cobalt Core. Paste the guest path to the game tools’ `mcp.generated.json` or its containing folder. When you see **READY**, leave this console open.
5. **Host** — Close the setup window once paired. Run **Check Link.cmd** and choose **1**. Look for **PASS** with **10 tools** by default or **13** for a named pilot. This checks the connection and tool list without a screenshot or game input. Wait for **READY** again in the guest.

**Keep the code private.** Never put it in a chat, MCP entry, shared file, screenshot or support report. The relay protects saved pairings under the respective Windows accounts. Messages in the share are encrypted. File names, sizes and timing remain visible, and anyone who can write to the folder can disrupt play. The relay opens no TCP listener. See the relay ZIP’s `SECURITY.md` for the limits of these protections.

## Connect the host client

1. **Host** — Open `cobalt-vm.json` beside **Host Setup.cmd**. Copy the entire **`cobalt_vm`** entry into your client’s local MCP configuration. Keep unrelated entries in place. If your client uses separate fields, choose **stdio** and copy the command and each argument exactly. These paths point to the host’s relay.
2. Use one controlling client and send one call at a time. Disable automatic retries. If the timeout is configurable, allow at least **180 seconds** per call. Disable unrelated tools for this session if you want the pilot confined to the game.
3. Connect and start a fresh conversation. Ask for `status` through `cobalt_vm`. Check that the bridge reports **3.42** and, for a named pilot, verify the callsign and photo setting. With the game closed, zero game windows and `ready: false` are expected. The guest console’s **READY** means the relay can accept a client.

The paired host can use the game tools and, if enabled, that pilot’s journal. The relay supplies no desktop controls, general file access or VM management. Your client can send game text, screenshots and requested journal records to its provider. Clear unrelated windows and notifications from the guest.

## Check the first screen

1. **Guest** — Run **Play-Test.cmd** from the selected game tools folder. The relay leaves launching and save selection to you. Keep the Nickel window in front and uncovered.
2. **Host** — Try this prompt before approving a move.

   > Use only cobalt_vm. Call status and check the bridge version, Nickel and the selected pilot. Call observe when the game is ready. Describe the screen and wait for my permission before clicking or pressing a key.

3. Compare the returned image with the guest. Check `launch_mode: nickel`. A fresh test profile should show **Select Profile** with three empty slots. For an existing pilot, verify the expected save. The bridge cannot confirm the save location from Nickel alone. Stop on any mismatch.
4. Once the screens agree, watch the first approved action and check that only the guest responds. For a fresh test, choose an empty slot and skip **Import**. Continue with [your first loop](WINDOWS.md#your-first-loop).

Keep the guest signed in and unlocked, the game in front and the host awake. To try minimizing the VMware viewer, request a fresh image afterward and check it before continuing. The guest still needs a working desktop. The [two 3.39 flights](TESTING.md#windows-preview-339) used returning campaigns on one VMware Workstation setup. A fresh tutorial on your own setup is a useful first test.

## Reconnect or change pilots

**Each client connection uses one invitation.** Check Link leaves another invitation available. If your MCP client connects to discover tools and then disconnects, run **Connect VM.cmd** again before it reconnects.

- **Finish a session** — Wait for the outstanding call to finish. Use **Save + Exit** if you’re done playing. Disconnect the host client. If the guest relay is still waiting, press Ctrl+C in its console while idle. Closing the relay leaves a running game open.
- **Reconnect** — Run **Connect VM.cmd** in the guest and confirm the game installation. Wait for **READY** and reconnect the host client with the same `cobalt_vm` entry. Check `status` and get a fresh observation. Old tokens and unsaved [photo offers](WINDOWS.md#choose-a-journal-picture) expire at disconnect.
- **Switch pilots** — Close the game and disconnect the client first. Run **Choose-Pilot.cmd** in the guest, wait for the local check to pass and reconnect as above. Start a fresh chat. Verify the new pilot and photo setting before running **Play-Test.cmd** again.
- **An action timed out or the link dropped** — Stop input and inspect the game. The action may have taken effect. Reconnect and compare the current screen with the last known state before deciding on a new move. Never repeat an uncertain click or keypress automatically.

During long pauses, the host sends a heartbeat. The guest removes each heartbeat it reads so VMware can accept the next one. The host allows up to 12 seconds for a busy share when writing a heartbeat. It never retries a game action. A lost host can leave the guest waiting until it detects missed heartbeats.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Setup cannot download a runtime file | Follow [offline setup](#relay-runtime-and-offline-setup). Keep the original filenames and hash checks. Use a fresh extraction for a damaged runtime. |
| Guest cannot find the marker or rejects the code | Check that the guest sees `GameRelay.link` and can write to the dedicated share. Rerun **Host Setup.cmd** from the same installation and Windows account to see the existing code. Use **Pair Again.cmd** in the VM to replace its saved connection. |
| No available link or side already in use | Check both clocks. Close competing clients and relay sessions. Wait for a new **READY** for Cobalt Core before connecting the host. |
| Cobalt verification failed | Relay 0.1.11 accepts exact Windows releases 3.33 through 3.42. Use an unchanged game ZIP in a fresh guest folder, run its **Setup.cmd** and select that folder’s generated file. Keep earlier installations intact. |
| Wrong pilot, unexpected save, stale picture or blocked input | Stop. Check the selected pilot, guest foreground window and [display troubleshooting](WINDOWS.md#troubleshooting). Take a fresh observation before acting. |
| Pairing code exposed or shared folder lost | Stop both ends and unshare the old folder. Extract a fresh host relay and pair with a new empty folder and code. Use **Pair Again.cmd** in the guest. Replace the old host MCP entry. Keep the game folders and saves. |

To [report a problem](TESTING.md#reporting-a-problem), describe the stage, versions, tool count and first error in your own words. Keep codes, logs, generated files, paths, receipts, pictures, journals and saves private.
