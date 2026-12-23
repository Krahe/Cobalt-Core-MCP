"""Owner-selected local profiles. No caller-supplied paths or pilot selectors in MCP."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import secrets
import tempfile
import unicodedata


SELECTOR = "active-pilot.json"
MISMATCH = ("The local pilot selection changed. Stop here. Ask the owner to open a fresh chat "
            "with the current mcp.generated.json and reconnect.")
_INVALID = "Cannot verify the local pilot profile. Keep it intact and check Choose-Pilot.cmd."
_ID = re.compile(r"[0-9a-f]{24}")


class ProfileError(ValueError):
    pass


def safe(path, *, folder=False):
    """Check each private path relative to a verified parent. Never follow redirections."""
    if path.is_symlink() or path.is_junction():
        raise ProfileError(_INVALID)
    if path.exists() and (not path.is_dir() if folder else
                          (not path.is_file() or path.stat().st_nlink != 1)):
        raise ProfileError(_INVALID)
    return path


def _object(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ProfileError(_INVALID)
    return dict(pairs)


def _read(path):
    with safe(path).open("rb") as f:
        raw = f.read(1025)
    if len(raw) > 1024:
        raise ProfileError(_INVALID)
    value = json.loads(raw.decode('utf8'), object_pairs_hook=_object)
    if not isinstance(value, dict):
        raise ProfileError(_INVALID)
    return value


def callsign(text):
    value = unicodedata.normalize("NFC", text).strip()
    if (not 1 <= len(value) <= 40 or not value[0].isalnum() or
            value.casefold().startswith(('sk-', 'ghp_', 'github_pat_', 'xoxb-', 'gho_')) or
            any(not (ch.isalnum() or ch in " -_'") for ch in value)):
        raise ProfileError("Use a nickname starting with a letter or digit, up to 40 letters, "
                           "digits, spaces, hyphens, apostrophes or underscores.")
    return value


@dataclass(frozen=True)
class Pilot:
    directory: Path
    name: str
    binding: str
    photos: bool

    @property
    def args(self):
        return ['--pilot', self.binding]

    @property
    def journal(self):
        return safe(self.directory / 'journal', folder=True)

    def selector(self):
        return dict(id=self.directory.name, photos=self.photos, binding=self.binding)


def _name(directory):
    safe(directory, folder=True)
    data = _read(directory / 'pilot.json')
    if (set(data) != {'name', 'id'} or data['id'] != directory.name or
            type(data['name']) is not str or callsign(data['name']) != data['name']):
        raise ProfileError(_INVALID)
    return data['name']


def selected(root):
    """A missing selector is the original unjournaled mode. Invalid means stop."""
    try:
        path = safe(root / SELECTOR)
        if not path.exists():
            return None
        d = _read(path)
        if d == {'mode': 'off'}:
            return None
        if (set(d) != {'id','photos','binding'} or type(d['photos']) is not bool
                or not all(type(d[k]) is str and _ID.fullmatch(d[k]) for k in ('binding','id'))):
            raise ProfileError(_INVALID)
        directory = safe(root / 'pilots', folder=True) / d['id']
        pilot = Pilot(directory, _name(directory), d['binding'], d['photos'])
        if not pilot.journal.is_dir():
            raise ProfileError(_INVALID)
        return pilot
    except (OSError, ValueError, RecursionError) as exc:
        raise ProfileError(_INVALID) from exc


def require_current(root, pilot):
    if selected(root) != pilot:
        raise ProfileError(MISMATCH)


def choose(root):
    """Interactive, owner-only. Switching is committed by setup after confirmation."""
    current = selected(root)
    print("Pilot journals are optional. Each pilot gets a separate save and local journal.")
    print("Use a nickname. Entries stay on this PC in plain form. Your AI client and provider")
    print("can see notes and pictures exchanged with the pilot. Never share a used folder.")
    print("Current pilot:", current.name if current else "off")
    parent = safe(root / 'pilots', folder=True)
    entries = []
    if parent.exists():
        for path in parent.iterdir():
            if _ID.fullmatch(path.name):
                entries.append((_name(path), path))
    entries.sort(key=lambda item: item[0].casefold())
    for i, (name, _) in enumerate(entries, 1):
        print(f"  {i}. {name}")
    choice = input("Select a number, N for a new pilot, or OFF for the original test save: ").strip().casefold()
    if choice == "off":
        return None
    if choice == "n":
        name = callsign(input("New pilot nickname: "))
        if any(name.casefold() == old.casefold() for old, _ in entries):
            raise ProfileError("That pilot exists. Select their number or use another nickname.")
        directory = parent / secrets.token_hex(12)
    elif choice.isascii() and choice.isdecimal() and 1 <= int(choice) <= len(entries):
        name, directory = entries[int(choice) - 1]
    else:
        raise ProfileError("Selection cancelled. The active pilot has not changed.")
    photos = input(f"Allow {name} to save and recall game screenshots in this journal? [y/N] ").strip().lower()
    if photos not in ('y', 'yes', '', 'n', 'no'):
        raise ProfileError("Please choose Y or N. Selection cancelled.")
    if choice == "n":
        parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent, prefix='.new-') as tmp:
            stage = Path(tmp)
            (stage / 'pilot.json').write_text(json.dumps(dict(name=name, id=directory.name)), 'utf8')
            (stage / 'journal').mkdir()
            stage.rename(directory)
    # A fresh binding prevents a previously configured client following another pilot.
    return Pilot(directory, name, secrets.token_hex(12), photos in ('y','yes'))
