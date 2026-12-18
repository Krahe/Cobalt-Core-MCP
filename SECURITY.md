# Security and privacy

## Before running the Windows preview

- Use a ZIP from a source you trust. [Check its SHA-256](docs/TESTING.md#windows-preview-333) before extracting into a new, private folder. Stop if the hash differs. Leave previous installations and saves intact.
- Use regular CPython 3.14 x64 with pip and the official Nickel 1.21.3 Windows ZIP. [Setup](docs/WINDOWS.md#install) checks Nickel and installs only wheels matching the pinned hashes. Keep those checks enabled for offline installs too.
- Connect only the generated `cobalt_game` entry. Review any other tools your client can use. The bridge cannot limit what those tools or other programs do.

## During play

Use `Play-Test.cmd` and verify the intended pilot and save before handing over control. The bridge uses your desktop’s mouse and keyboard. A window can take focus between checks. Keep the game in front and uncovered. Pause the pilot before using other apps. If the picture is stale or a move is uncertain, stop input and get a fresh observation. Never repeat a click just to see if it worked.

## What stays on disk

Saves, logs, backups, paths, game state and dialogue receipts can persist after exit. [Named pilots](docs/WINDOWS.md#optional-pilot-journals) also have unencrypted journals and optional pictures. Separate pilot folders provide no protection from people or software with file access. Switching off preserves the files.

Game observations and journal calls can send text and images through your client to its provider. Keep private details and credentials out of entries. Treat old notes and pictures as historical information. Check the live game before acting.

Share only an untouched archive. [Describe ordinary problems](docs/TESTING.md#reporting-a-problem) without raw logs, configurations or receipts. Keep sensitive security details out of public reports.
