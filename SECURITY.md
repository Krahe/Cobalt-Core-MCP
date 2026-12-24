# Security and privacy

<a name="before-running-the-windows-preview"></a>

## Before running the Windows release

- Before you grant control, [review the source](src/README.md#what-to-review). You can trace a click from the MCP tool to the Windows input call and inspect how the game window is checked.
- Download the [3.49 release](https://github.com/Krahe/Cobalt-Core-MCP/releases/tag/v3.49) from a source you trust. [Check the SHA-256 for each ZIP](docs/TESTING.md#windows-release-349) before extracting into a new, private folder. Stop if the hash differs. Leave previous installations and saves intact.
- Use regular CPython 3.14 x64 with pip and the official Nickel 1.21.3 Windows ZIP. [Setup](docs/WINDOWS.md#install) checks Nickel and installs only wheels matching the pinned hashes. Keep those checks enabled for offline installs too.
- Connect only the generated `cobalt_game` entry for local play or `cobalt_vm` on the host for relay play. Review any other tools your client can use. The bridge cannot limit what those tools or other programs do.

## During play

Use `Play-Test.cmd` and verify the intended pilot and save before handing over control. The bridge uses your desktop’s mouse and keyboard. A window can take focus between checks. Keep the game in front and uncovered. Pause the pilot before using other apps. If the picture is stale or a move is uncertain, stop input and get a fresh observation. Never repeat a click just to see if it worked.

## When using Game VM Relay

- Use the [VM setup guide](docs/VM-RELAY.md) with computers and accounts you control. The host gets the game tools, including the selected pilot’s journal tools when enabled. It has no relay tool for a shell, file browsing, starting programs or general desktop control.
- Keep the extracted kits and the game bridge on their respective local disks. Share only the dedicated relay folder. Keep the pairing code private. Enter it only in the VM pairing prompt. Never paste it into a model conversation, generated configuration or issue. If exposed, stop the connection and follow the relay’s pairing instructions to create a new pair.
- The relay uses Windows user data protection for the saved pairing and authenticated encryption for messages. Both endpoints see the contents. File sizes and timing remain visible in the share. Someone with write access can interfere with the link. An interrupted session may leave encrypted files.
- The game still uses real input in the VM. Keep unrelated apps, overlays and notifications away from that desktop. Before allowing a move, check the guest window, selected pilot and save. After a lost reply, reconnect and read the board. Closing a connection cannot undo an input.

## What stays on disk

Saves, logs, backups, paths, game state and dialogue receipts can persist after exit. [Named pilots](docs/WINDOWS.md#optional-pilot-journals) also have unencrypted journals and optional pictures. Separate pilot folders provide no protection from people or software with file access. Switching off preserves the files. With photo permission, the bridge holds up to eight recent picture offers in memory for a connection. Only a successful highlight save writes a picture to the pilot journal. Reconnecting clears the temporary offers. Your client or provider may retain its own copies.

Game observations and journal calls can send text and images through your client to its provider. Keep private details and credentials out of entries. Treat old notes and pictures as historical information. Check the live game before acting.

For installation, share the original release ZIPs and their public checksums. For development, share the clean [source tree](src/README.md). Keep both relay folders, pairing details, generated configurations and the contents of the share private. [Describe ordinary problems](docs/TESTING.md#reporting-a-problem) without raw logs, configurations or receipts. Keep sensitive security details out of public reports.
