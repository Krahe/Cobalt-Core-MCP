# Testing and known limits

## Windows release 3.50

Cobalt Core MCP 3.50 includes HuginStateExport 0.3.50. Game VM Relay 0.1.22 is optional. Use the relay only when a Windows host runs the client and a separate Windows guest runs the game.

### Verify the 3.50 downloads

Get the original ZIPs from the [3.50 release](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.50). In PowerShell, from the download folder, run the command for each ZIP you chose.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\cobalt-game-rig-3.50-windows-preview.zip
Get-FileHash -Algorithm SHA256 -LiteralPath .\Game-VM-Relay-0.1.22-Windows-x64.zip
```

| Asset | Expected SHA-256 |
| --- | --- |
| [Game ZIP](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.50/cobalt-game-rig-3.50-windows-preview.zip) | `30f00bd88f13789603ecf04fc2afeb767448ccb0bbf7394e62ebba82b5be6002` |
| [Relay ZIP](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.50/Game-VM-Relay-0.1.22-Windows-x64.zip) | `123194d42e4338480c24b9efe120ddad47819501d621437a79d6b1743aa87a60` |

Compare all 64 characters, ignoring case. If a hash differs, stop before extracting. The [checksum file](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.50/SHA256SUMS.txt) lists the same two values. Keep older installations, saves and pilot journals intact.

### What we checked in 3.50

- **Fresh installs.** On Windows x64 with Python 3.14.3 and Cobalt Core 1.2.9, `Setup.cmd` found the game, installed Nickel 1.21.3 after consent and passed the ten-tool check with the game closed. In VMware the guest could find the game but could not resolve GitHub. We completed the [offline install](WINDOWS.md#install-without-guest-internet) using a newly downloaded Nickel ZIP and 31 hash-checked Python wheels. The separate relay host fetched its four runtime archives. The guest paired with Relay 0.1.22 and the standard ten game tools.

- **Full game.** The 3.50 release flight used a separate copy of a completed campaign. We added the missing Tiderunner unlock only to that copy. The pilot inspected all five ships. Seven crew were available and CAT stayed locked. This test preparation is separate from normal setup, which leaves progression to the game. The pilot chose Ares, Dizzy, Peri and Max. The score and save agreed on defeat after 37 combat turns. The game closed, the relay disconnected and the original save checks passed.
- **Input recovery.** Of 243 game calls, two attempted named clicks with an image token. Both were refused before input. Three text requests needed a newer image or a later observation. The pilot recovered without operator input. Two accepted actions returned pending observations. Save + Exit reported lost focus and the next status confirmed zero game windows. Nickel logged no errors.
- **Live Admin Deploy.** The pilot saw 40 previews and played Admin Deploy once. Assist named Trash and predicted a change from 18 to 17 cards in circulation. The next observation showed Trash gone, one more exhausted card and 17 across hand, draw and discard.
- **Admin Deploy replay.** We checked the base card and both upgrades against Cobalt Core 1.2.9. In the extracted ZIP, we reconstructed the seven times a 3.49 pilot used Admin Deploy from the recorded hand order, card IDs and pile counts. We used the native Admin Deploy face and simulated the rest of the board. The seven predicted targets and changes in circulation agreed with the following observations in Standard, Compact and Accessible. A final one-card hand correctly showed no target.
- **Limits.** The count covers the first removal only. Draws, card creation, another free play and other triggers can change the result. B opens a picker. The preview skips ambiguous IDs, missing card data and missing owners. It adds no actions or strategy advice.
- **Offline checks.** The full development suite passed 1,249 bridge tests, 49 reader tests, 73 relay tests and 13 native suites. The public source includes a smaller selection. The native suites exercise constructed game objects and do not establish live coverage for each card.

### What we checked in 3.49

- **Build.** A clean Windows checkout reproduced both ZIPs byte for byte. We ran 1,291 game-side Python tests, 13 native test suites and 73 relay tests. These totals include development checks. The [source build guide](../src/README.md) explains which tests are in the repository.
- **Fumes.** We replayed four hand states from turns eight and nine of an earlier game using a native Fumes capture, the recorded card IDs and the extracted ZIP. The reminder survived hand abbreviation in Standard, Compact and Accessible. The Assist explanation appeared once per hand. The 3.49 VM flight did not draw Fumes, so these examples are offline checks. We also checked modified costs, missing owners, altered effects, duplicate IDs and different cards with no action icons.
- **Radio Control.** Offline checks covered the base card, A and B, including a retained hand, a missing crew member, the reward and card browser, and the difference between current missile positions and impact points. The warning only accompanies a verified native face.
- **Relay.** The packaged relay recognized the new game ZIP with 10 tools by default and 13 with a named pilot in synthetic setup tests. It rejected modified game files and kept the sixteen earlier release pins.
- **First launch.** In 3.49, Continue opened crew selection in a Windows VM using an isolated copy of a completed campaign. A full flight ran through defeat and Save + Exit. The earlier 3.48 check used two separate installations under VMware and cached dependencies. From three empty slots we selected one, skipped Import and pressed Play once. CAT appeared without GitHub or NexusMods setup. On this VM the transition took about 21 seconds. We requested a fresh observation after `accepted_pending`. Relaunching and choosing Continue returned to CAT. In the other installation, a new test profile with a copied completed campaign went directly from Continue to Begin Timeloop.
- **Existing settings.** Offline tests check new anonymous and named profiles, undisturbed existing preferences (including absent or malformed files), interrupted creation and a competing launcher. The fresh-profile startup check on 3.48 stopped before gameplay. A separate 3.47 VM flight reached defeat after 30 combat turns. Radio Control did not appear in that game.

<a name="windows-preview-342"></a>

## Windows release 3.42

Cobalt Core MCP 3.42 includes HuginStateExport 0.3.42. Game VM Relay 0.1.11 is optional. Use the game bridge alone when the game and MCP client run on the same Windows desktop.

### Verify the 3.42 downloads

Download the original ZIPs from the [3.42 release](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.42). Open PowerShell in the download folder and run the line for each ZIP you chose.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\cobalt-game-rig-3.42-windows-preview.zip
Get-FileHash -Algorithm SHA256 -LiteralPath .\Game-VM-Relay-0.1.11-Windows-x64.zip
```

| Asset | Expected SHA-256 |
| --- | --- |
| [cobalt-game-rig-3.42-windows-preview.zip](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.42/cobalt-game-rig-3.42-windows-preview.zip) | `5d7f489211c7751cdfd5761fd8b0e6059760c0cf07bdf346ad7154729035d047` |
| [Game-VM-Relay-0.1.11-Windows-x64.zip](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.42/Game-VM-Relay-0.1.11-Windows-x64.zip) | `4e00394ee34e29ac0035b6556c28974fc69cd8784abbef1151bd114d687fc855` |

Compare the full hash, ignoring letter case. If it differs, stop before extracting. The same values are in [SHA256SUMS.txt](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.42/SHA256SUMS.txt). The hashes identify the archive bytes we tested. Only download from a source you trust.

### Source verification

The [public source](../src/README.md) was added after the 3.42 release. A clean build on Windows reproduced the exporter DLL and both published ZIPs byte for byte. The release tag and downloads are unchanged. For a comparison against the tested files, use the [build and verification instructions](../src/README.md#verify-the-build).

### What we checked in 3.42

- **Build.** 1,201 Python tests, 4,016 native assertions and 62 relay tests passed. The native checks use Cobalt Core 1.2.9 objects outside a running game. We reran 30 focused checks from a clean extraction of the game ZIP and verified all 34 packaged files afterward.
- **Relay.** We checked the ten game manifests and their 340 files from 3.33 through 3.42. The connection checks used both default and named pilot configurations.
- **Movement.** An offline reconstruction of a 3.41 fight put Lunge A and Lunge B in the same firing lane. The 3.42 movement preview identified only Lunge A as flippable. After the flip it showed a different lane for each card. Tests also covered heat-scaled moves, random directions, wall limits and Engine Stall.

The returning Hardest pilot used a fresh VM installation with the named-pilot tools. We confirmed four results and five stored pictures after reconnecting. The 555 combat replies included 19 damage-order reminders, 53 movement previews and nine collision warnings. The pilot used Whiplash ten times. All ten firing positions matched the first move by calculation, and all ten next boards matched the return move. All movement cards seen in this run had fixed faces. We checked the flippable case separately in the offline tests.

A title-screen coordinate click and an attempted flip of Whiplash were refused. The map changed while the pilot was choosing a shop, so that input was rejected before dispatch. The pilot observed again and continued. The game reported a focus change on exit, and the next status confirmed zero game windows.

A second pilot started in an empty slot with the ten default tools, read 24 CAT tutorial prompts throughout the run and won on Normal. The VM used a fresh copy of each ZIP. The pilot chose Remind Later twice at startup. One accepted input needed another observation and an early dialogue read returned no text. The pilot waited for the scene, then continued without replaying the input. The game save confirmed one win and the Isaac unlock.

Both connections ran on a Windows VMware guest with Cobalt Core 1.2.9, Nickel 1.21.3 and pinned Python dependencies. We used locally cached copies of Nickel and the dependencies. The host test harness handled the relay connection. Both games closed with zero windows, no Nickel error entries and no changes to the protected original saves. We still welcome independent tests of the download steps, MCP client setup and tutorial.

## Windows preview 3.39

Cobalt Core MCP 3.39 includes HuginStateExport 0.3.39. Game VM Relay 0.1.8 is optional. Use the game bridge alone when the game and MCP client run on the same Windows desktop.

### Verify the downloads

Download the original ZIPs from the [3.39 prerelease](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.39). Open PowerShell in the download folder and run the line for each ZIP you chose.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\cobalt-game-rig-3.39-windows-preview.zip
Get-FileHash -Algorithm SHA256 -LiteralPath .\Game-VM-Relay-0.1.8-Windows-x64.zip
```

| Asset | Expected SHA-256 |
| --- | --- |
| [cobalt-game-rig-3.39-windows-preview.zip](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.39/cobalt-game-rig-3.39-windows-preview.zip) | `bf87d5d8b0adc4ab2da83bc3f970c6cc84ad2b05d3645f71ee461b7dccc26e1e` |
| [Game-VM-Relay-0.1.8-Windows-x64.zip](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.39/Game-VM-Relay-0.1.8-Windows-x64.zip) | `2eca67582fa027b99e2b85a79dff4632157acdf3802b1239a337af7223905e54` |

Compare the full hash, ignoring letter case. If it differs, stop before extracting. The same values are in [SHA256SUMS.txt](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.39/SHA256SUMS.txt). The hashes identify the archive bytes we tested. Only download from a source you trust.

### What we verified in 3.39

The two full flights used the same pair of ZIPs on a Windows guest under VMware Workstation. Both used English Cobalt Core 1.2.9, Nickel 1.21.3, a new installation and a separate copy of the returning pilot’s campaign. The installs used the verified Nickel archive and a local set of 31 wheels matching the Windows dependency lock.

- **Packages.** Both ZIPs passed integrity checks. All 34 game payload files and 20 relay payload files matched their manifests and the staged sources. The relay recognizes the exact 3.39 manifest. We ran 1,171 Python tests, 4,016 native assertions and 62 relay tests. These include simulated screens and failures.
- **Connections.** Local setup passed with ten game tools. A named pilot had thirteen. A new connection showed the example in the first Nickel `status` reply and omitted it on the next. The interactive [reading examples](reading-modes.html) exercise two simulated boards in all three modes, with Assist off and on.
- **Play.** Both [3.39 flights](FLIGHTS.md#flights-on-339) used High reasoning, Standard text, Assist and the same crew on Normal. The pilots had different seeds and prior runs. Both completed their flights without a relay disconnect, manual intervention or context summary. Opus had four model waits longer than 45 seconds. The longest was about 67 seconds.
- **Recovery.** After the Opus defeat, one screen needed a picture. Two progress-screen clicks were refused until the pilot refreshed the text token. Neon had no refused inputs. Neither pilot had to repeat a potentially accepted move.
- **Persistence.** Reopening an old defeat with a changed clock kept its original entry. Each new result was logged once. After reconnecting, we verified four and nine total results on the two test campaigns, along with all ten saved pictures byte for byte. Both exits left zero game windows, and the protected original profiles were unchanged.

These were two returning campaigns on one VM setup. Fresh installations, different clients and the first tutorial are especially useful independent tests. Earlier checks below describe the builds on which they ran.

## Windows preview 3.33

The [3.33 Windows ZIP](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.33/cobalt-game-rig-3.33-windows-preview.zip) pairs bridge 3.33 with exporter 0.3.33. From the folder containing the original ZIP, run this in PowerShell.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\cobalt-game-rig-3.33-windows-preview.zip
```

The expected SHA-256 is `891b9cf75a15a8446e8a9e3b581009dc5899afc35f74f831ed9d6933be5a63dd`. If it differs, stop before extraction.

### Installer and offline checks

- All 34 packaged files matched their manifest hashes and the fresh installation. The checks used the official Nickel 1.21.3 Windows archive beside `Setup.cmd`, standard x64 Python 3.14.3 and the pinned wheels from PyPI.
- A local stdio client connected to all ten default tools. Choosing a named pilot added three journal tools. Two temporary pilots started with independent journals. Switching back restored the original entries. Reverting to the unnamed profile restored ten tools. An old client could neither access the new journal nor send game commands.
- A pilot tried a synthetic scene and found that a misspelled search field could return unrelated entries. The journal now rejects unknown arguments. The final ZIP passed the same check in a real client.
- The test suite passed 1,115 Python tests and 3,762 native assertions. Simulations covered privacy filtering, held input recovery, picture consent, scrapbook round trips and duplicate results. A failed journal write did not repeat a move.

### Four live games on one save

We installed this ZIP in a new folder in a Windows 11 guest on VMware Workstation. Setup used Python 3.14.3 x64, a local copy of the verified Nickel 1.21.3 archive and the English Steam game 1.2.9. A host client connected through a [separate relay](WINDOWS.md#playing-in-a-virtual-machine). Each game began in a fresh Gemini 4 Neon conversation on the same named profile with Standard text and Assist enabled. All four were unseeded runs on Artemis.

| Flight | Difficulty / reasoning | Crew | Combat turns | Hull damage | Result | New unlock |
| --- | --- | --- | ---: | ---: | --- | --- |
| 1 | Normal / Medium | Dizzy, Riggs, Peri | 74 | 13 | Win | Isaac |
| 2 | Normal / Medium | Dizzy, Riggs, Isaac | 82 | 4 | Win | Drake |
| 3 | Normal / Medium | Dizzy, Riggs, Drake | 53 | 0 | Win | Max |
| 4 | Hard / High | Dizzy, Peri, Max | 79 | 8 | Win | Ares (ship) |

- **Persistence.** Each result appeared once in the journal. On Flight 4 the pilot opened the victory picture from Flight 3 and saved a second highlight after winning. After exit, a new client retrieved both pictures byte for byte. A separate empty test profile could not recall the first picture.
- **Controls.** No game input was refused. Some text reads needed a wait or an image. An update prompt and animated hovers returned pending observations. The pilots checked the screen before continuing. Each exit ended with zero game windows and a clean Nickel exit.
- **Saves and privacy.** Hash checks found no changes to 932 files in the regular and earlier test profiles. The public data excludes private notes, screenshots and raw transcripts.
- **Context and cost.** All four runs kept their full histories. The largest input was 419,640 tokens. [Per-flight API costs](FLIGHTS.md#api-costs-in-usd) separate gameplay from optional interviews.

These runs cover one machine, ship and model at two difficulties. We’d especially like reports from different Windows setups and clients. Reaching the first ordinary hand with CAT is a useful test on its own.

## Windows preview 3.32

The 3.32 archive was [`cobalt-game-rig-3.32-windows-preview.zip`](https://github.com/Krahe/Cobalt-Core-MCP/releases/download/v3.32/cobalt-game-rig-3.32-windows-preview.zip) with exporter 0.3.32. Verify the original download in PowerShell from the folder containing the ZIP.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\cobalt-game-rig-3.32-windows-preview.zip
```

The expected SHA-256 is `b6c6e54fc7b383a3818b58518a1ba0f9b4649e73deb048452eb575f1776d1b07`.

## What we tested in 3.32

We tested the release ZIP on a Windows desktop with the English Steam game 1.2.9, Python 3.14.3 x64 and the official Nickel 1.21.3 Windows ZIP placed beside `Setup.cmd`. The test ended at the first ordinary hand. The full flights below used 3.31.

- **Setup and launch.** In a fresh folder, setup connected all ten tools with the game closed. We connected a local stdio client using the generated configuration. `Play-Test.cmd` opened a new profile in a 1920 × 1080 window.
- **First picture.** Windows refused the pilot’s first focus request. After we brought Nickel to the front, the image showed three empty slots. The highlight followed a hover, and selecting an empty slot changed the image to the title menu.
- **Tutorial.** The last Nickel update prompt returned `accepted_pending` while CAT was starting up. We waited for dialogue and read again without repeating the click. All seven tutorial targets worked on the first try. The three visible cards matched the text, and their IDs matched the hand shown by the game’s UI data.
- **Save protection.** Save + Exit left zero game windows. All 44 files in the regular profile matched their pre-install hashes. Running the profile setup step again preserved all 21 files in the test profile.
- **Offline checks.** All 1,083 Python tests and 3,762 native assertions passed. We verified the size and SHA-256 of every file listed in the ZIP manifest.

## Earlier flights on 3.31

The [3.31 test report](https://github.com/Krahe/Cobalt-Core-MCP/blob/v3.31/docs/TESTING.md#what-we-tested) covers the original ZIP checks and two full flights in a Windows 11 guest on VMware Workstation. Glass Wing won on Normal in 101 combat turns. Ashwing lost in 78 turns. Neither flight had refused inputs, exporter errors or changes to protected profiles. See the [flight records](FLIGHTS.md) for pilot settings and token counts and [VM setup](WINDOWS.md#playing-in-a-virtual-machine) for the separate relay used in those tests.

## Host desktop check on 3.31

We also tried the 3.31 ZIP on a 3440 × 1440 Windows desktop. Both fresh installations connected all ten tools. In fullscreen, a verified Continue action changed the live menu state while the captured image stayed byte-for-byte identical. A transparent cursor overlay separately triggered the overlap check. Disconnecting the overlay cleared the warning but left the picture stale.

At 1920 × 1080 in windowed mode, a menu highlight moved in fresh captures and all seven CAT targets worked on the first try through the first ordinary hand. A separate new test profile also opened windowed when initialized with only `{"fullscreen":false}`. That’s the setting 3.32 introduced when creating a test folder. See [Windows troubleshooting](WINDOWS.md#troubleshooting) for existing profiles.

## Limits worth knowing

- **Special encounters.** The `ENEMY` heading identifies the ship opposite you. Read the dialogue for the objective. Speech bubbles can refer to an action that already happened. Check the current status and attack lanes before acting.
- **Movement previews.** `MOVE now` shows the first move using the current cannons. A later move or trigger can change the final position. For example, Whiplash can move left two, fire, then move right one. The cue shows the firing position. Check the full card for the return move. In a movement row, `fixed` means there is no flip. If the flip is unverified, refresh the observation.
- **Upgrade comparison.** Open one card from the upgrade list to see its available choices. Cancel returns to the list. The game can restrict the available upgrade paths.
- **Images and target IDs.** An image-only response replaces the previous text token. Use its coordinates, or refresh with `observe_text()` and use a current `target_id`. A crop is for inspection only. Use the coordinate bounds in the latest response.
- **Launch and menus.** Nickel update prompts may need a visual click. Begin Timeloop offers text controls only for verified layouts. The full inventory and some shop lists still require scrolling.
- **Drone deployment.** Check your own launch bay before spawning another drone. Two ordinary, unprotected Attack Drones in the same column can destroy each other. An occupied column may be reported without a prediction of the outcome.
- **Exit.** Save + Exit can produce a focus-loss warning while the game closes. If the input was accepted, check `status` for zero game windows and leave the click alone.

- **Returning saves.** The title screen can show the old jump after a finished game. [Check your pilot and profile](WINDOWS.md#resume-the-same-pilot) before using Continue.
- **Journals.** The game must expose the results in a verified text observation for automatic recording. A screenshot alone won’t record the result. A journal entry is local and cannot grant input authority.

- Use images for profile selection, title overlays, some transitions, artwork, unreported badges and a full or scrolled results inventory. Text may be unavailable while the screen is changing. Wait and observe again. A pending input may already have worked.
- After a ship shuffle, the stock ship description can disagree with the current layout. Use the live `parts` under `YOU` and Assist’s `AIM now` to aim.
- Assist describes the current position. Several shots can change a lane after the first impact. When you see a blocker and uncertain contact, check the part behind it.
- A printed attack can omit conditional effects. Check artifacts such as Piercer. Midrow text describes current positions and base effects. A missed shot can use up Piercer. Some objects can be outside the camera.
- A portrait on the next crew selection screen can be hard to read. Look for an explicit unlock announcement before reporting a new crew member.
- Brief combat speech can pass between reads. Simultaneous bubbles have no guaranteed order. Follow a conversation from the top of the returned text.
- We welcome more tests with other computers, MCP clients, ships, artifacts and difficulties. A fixture checks a constructed case. A live flight covers only what that pilot encountered.
- Long flights can need a context refresh. Record the build and intended next move. Read the current scene again after a handoff.

[3.27 installation tests and flight](https://github.com/Krahe/Cobalt-Core-MCP/blob/v3.27/docs/TESTING.md) and [earlier 3.25 flights](https://github.com/Krahe/Cobalt-Core-MCP/blob/v3.25/docs/TESTING.md) used a different build.

## A short independent check

1. Use a fresh directory, a separate save and the commands in [Windows setup](WINDOWS.md). For a split setup, also run [Check Link](VM-RELAY.md) from the host. Look for the ten-tool local check with the game closed. After connecting, verify `status` in the client. A named pilot should have 13 tools.
2. Start with `Play-Test.cmd`. Check that the new test profile opens windowed and that the image matches the three empty slots on screen. If they disagree, stop. Otherwise, follow [the first launch steps](WINDOWS.md#connect-and-launch) and read CAT’s dialogue in text. Does the pilot follow each highlight through the first ordinary hand? Stopping here is a useful test.
3. On a player turn, read the full hand. Check a tooltip, return to text, play one affordable card and check the result. Perform a movement or end the turn when appropriate.
4. If a card offer flips, pick one enabled target using the most recent text. On a refusal, read again. Never replay a pending action.
5. Choose Save + Exit once. Check for zero game windows with `status()`, even if the closing window returned no successor. Relaunch with the same test path to check that your progress persisted.
6. If you want a longer test, vary ship, difficulty and reading mode. A normal defeat is a useful completed test. Track whether you needed an operator to get past any screen.

### Optional journal check with the game closed

After setup, use [Choose-Pilot.cmd](WINDOWS.md#optional-pilot-journals) to create a test callsign. Copy the complete new entry, reconnect in a fresh chat and check the callsign in `status`. Save a harmless plan, then read it back. Repeat the switch and connection steps for a second new callsign. Its journal should be empty. Switch back to the first to check the note persists. Choose OFF and reconnect to verify the original ten tools. Keep the notes and generated configuration private.

### Optional picture and relay checks

If the selected pilot has photo permission, take a game picture and read a text screen. Use `read_journal(kind="recent_photos")` to check that the offer is still present without requesting another image. Try saving one available picture to a highlight. Reconnect to the same pilot and read that saved picture with its entry ID. The temporary list should be empty on a new connection before taking a picture.

For a VM, leave both endpoints open and wait more than 45 seconds without acting. Call `status`, then get a fresh observation. Confirm the response is from the intended game and pilot. If the link stops, check the current board after reconnecting before choosing another action.

## Reporting a problem

[Open a playtest report](https://github.com/Krahe/Cobalt-Core-MCP/issues/new?template=playtest.md) and share a short description of the first discrepancy and what you saw next. State the bridge and exporter versions, Windows, Python, game and Nickel versions, client, view mode, scene, difficulty and whether a VM was involved. For the relay, include its version on both computers and the last successful setup step. Include the expected result, the tool name and whether input was accepted, refused or uncertain. For a setup problem include the failing command with private paths replaced.

Keep pilot names, pairing codes, journals, saves, full chats, client configurations, shared-folder contents, screenshots and raw receipts private. Review any short excerpt you choose to share for usernames, local paths, tokens and story spoilers. A useful report can be entirely in words.

The installation may contain `state.json`, `state-live.json`, `scene.json`, `resolution.json`, `state-export.log`, `flight-stats.jsonl`, setup backups and Nickel logs. Optional `dialogue-receipts/` records can include whole conversations, coordinates and frame tokens. The `pilots` folder can hold test saves, unencrypted journal text and scrapbook images. Local records persist after exit. Share a link to the [clean source](../src/README.md) or an original, checked release archive. Keep used installation folders private.
