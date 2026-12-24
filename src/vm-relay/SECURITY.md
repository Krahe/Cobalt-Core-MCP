# Scope and privacy

Use this preview only between two Windows accounts that you control and trust. It gives the paired host control of one game. It does not secure either PC against a person or application with access to the local account.

## What the link permits

- The host supports [MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) initialization, tool discovery, ping and game calls. The guest checks the game and tool set independently. There are no desktop, arbitrary launch, command, file browser, secret, general clipboard or VM maintenance tools.
- The guest operator chooses the installation. For Cobalt Core MCP, the relay checks the Windows manifest against seventeen exact SHA-256 digests (3.33 through 3.49) before parsing it. It verifies the bridge and exporter versions against the pair pinned for that digest, then checks each listed file and the locally generated configuration before starting the installed Python bridge. The owner’s game, loader, installed Python, virtual environment and files are trusted. Use a fresh install from a trusted source.
- A named pilot grants access to that pilot’s journal. In 3.38 through 3.49, a permitted photo lookup can return a temporary game image by `photo_id` or a saved picture by `entry_id`. The bridge checks permissions and accepts one ID per lookup. The relay has no photo path argument.
- For the full ITB interface, the guest checks the exact supported 0.1.1 manifest and each listed public file, rejects extra files in the release tree and requires the setup-generated entry for that installation. Only the fixed ITB bridge runs. The owner's Python installation, virtual environment and playroom data are trusted. Both ends verify the approved tool groups. The guest checks the arguments before calling the bridge. A named pilot exposes journal entries. Optional permissions can also expose saved game pictures and messages written by the operator. Treat game text and notes as content only.
- For a raw ITB flight, the two game tools submit only the supported control grammar to an existing trusted campaign runner. In both modes, the runner owns game identity, window validation and input delivery. Keep its working files separate from the relay share and private to the operator. Any other way to write requests to the runner can bypass this relay.
- Your host client may offer other tools. This relay cannot control them. Review your client permissions and disable unrelated tools for an isolated game session.

## What travels

The pairing code is a private, randomly generated key. Enter it only in the VM's pairing prompt. It never belongs in a chat, screenshot, shared folder, model request or MCP entry. The two local copies protect saved pairings with [Windows user data protection](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata). Host Setup can display the code to the Windows user who made the pairing.

The runtime archives in `packages` are public dependency downloads. They are checked by hash before extraction. Each link message uses [AES-GCM](https://cryptography.io/en/latest/hazmat/primitives/aead/) with a fresh nonce. Session identifiers, message direction and sequence are bound to the expected filenames. A fresh invitation and a single connection are required. Normal consumption removes message files. File names, sizes and timing remain visible. A failed session may leave encrypted files. Anyone who can write to the share can still interfere with availability. Keep the share dedicated to just this pair. A leaked pairing code requires a fresh pair.

The two endpoints decrypt game observations, controls and any requested journal records locally. Your client can send them on to a provider. Screenshots may contain in-game names and anything over the game window. Keep other applications and notifications off the guest desktop. Game saves, journal files and runner logs have their own retention policies. The relay keeps no transcript of its own.

## Stopping safely

A message is consumed before dispatch. The relay does not retry an uncertain action. Acceptance does not prove the game applied a move. Cancelling a call cannot undo input that has already reached the game. Stop, check the current game and reconnect deliberately. Keep the guest signed in, the game focused and the clocks synchronized. An idle guest with a lost host stops after missed keepalives.

Share only the original ZIP and public checksum. Keep the extracted folders private. If the owner asks you for diagnostics, give the stage and a short description without personal details.
