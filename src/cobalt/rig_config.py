"""Owner-edited rig settings, read once at bridge startup.

MCP callers cannot select executables or state paths. The Nickel executable and
all producer/reader output remain beside this installation. rig-config.json can
set the Steam game location and the lifetime of combat receipts.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import ntpath
from pathlib import Path


DEFAULT_GAME_EXE = r"C:\Program Files (x86)\Steam\steamapps\common\Cobalt Core\CobaltCore.exe"
CONFIG_MAX_BYTES = 4096
DEFAULT_COMBAT_RECEIPT_SECONDS = 300


class RigConfigError(ValueError):
    pass


@dataclass(frozen=True)
class RigConfig:
    root: Path
    game_exe: str
    nickel_exe: str
    state_path: str
    combat_receipt_seconds: int = DEFAULT_COMBAT_RECEIPT_SECONDS

    def as_dict(self):
        return {'root': str(self.root), 'game_exe': self.game_exe,
                'nickel_exe': self.nickel_exe, 'state_path': self.state_path,
                'combat_receipt_seconds': self.combat_receipt_seconds}


def _object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise RigConfigError(f'Duplicate rig configuration field: {key}')
        value[key] = item
    return value


def validate_game_exe(value):
    if (type(value) is not str or not value or value != value.strip()
            or '\x00' in value or not ntpath.isabs(value)
            or not ntpath.splitdrive(value)[0]
            or ntpath.basename(value).lower() != 'cobaltcore.exe'):
        raise RigConfigError('game_exe must be an absolute Windows path to CobaltCore.exe.')
    return ntpath.normpath(value)


def _read_settings(root):
    path = root / 'rig-config.json'
    value = {}
    if path.exists():
        try:
            raw = path.read_bytes()
            if len(raw) > CONFIG_MAX_BYTES:
                raise RigConfigError('rig-config.json exceeds the 4096-byte limit.')
            value = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_object)
        except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
            raise RigConfigError(f'Cannot read rig-config.json: {exc}') from exc
        if type(value) is not dict or set(value) - {'game_exe', 'combat_receipt_seconds'}:
            raise RigConfigError('rig-config.json must be an object. Only game_exe and '
                                 'combat_receipt_seconds are allowed.')
        if 'combat_receipt_seconds' in value:
            seconds = value['combat_receipt_seconds']
            if type(seconds) is not int or not 15 <= seconds <= 900:
                raise RigConfigError('combat_receipt_seconds must be a JSON integer from 15 to 900 inclusive.')
    return value


def explicit_combat_receipt_seconds(root):
    """Let setup retain an explicit timeout even when replacing a broken game path."""
    return _read_settings(Path(root)).get('combat_receipt_seconds')


def load_config(root=None):
    root = Path(root).resolve() if root is not None else Path(__file__).resolve().parent
    value = _read_settings(root)
    game_exe = validate_game_exe(value.get('game_exe', DEFAULT_GAME_EXE))
    return RigConfig(root, game_exe, str(root / 'nickel' / 'Nickel.exe'),
                     str(root / 'state.json'),
                     value.get('combat_receipt_seconds', DEFAULT_COMBAT_RECEIPT_SECONDS))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true', help='Print resolved local rig settings.')
    args = parser.parse_args()
    if not args.json:
        parser.print_help()
        return
    try:
        print(json.dumps(load_config().as_dict()))
    except RigConfigError as exc:
        parser.exit(2, f'Rig configuration error: {exc}\n')


if __name__ == '__main__':
    main()
