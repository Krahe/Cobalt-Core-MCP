"""Validate the fixed live-mod state/heartbeat pair before rendering combat.

This module only reads two bounded local files and uses the existing renderer.
An old, unchanged state is legitimate while a matching heartbeat stays fresh.
No environment variable selects these files. Constructor overrides exist for
offline tests; the MCP caller should instantiate CombatStateReader() unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass
import errno
from functools import lru_cache
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time
from typing import Callable
import uuid


ROOT = Path(__file__).resolve().parent
STATE_PATH = ROOT / "state.json"
HEARTBEAT_PATH = ROOT / "state-live.json"
MAX_BYTES = 65536
MAX_INTEGER = (1 << 63) - 1
MAX_NUMBER = 1_000_000_000
HEARTBEAT_MAX_AGE_MS = 1500
FUTURE_TOLERANCE_MS = 100


class CombatStateError(RuntimeError):
    """The exported pair is missing, stale, inconsistent, or incomplete."""


@dataclass(frozen=True)
class CombatSnapshot:
    text: str
    seq: int
    session_id: str
    digest: str
    heartbeat_ms: int
    state_ms: int
    kind: str = "combat"
    data: dict | None = None
    scene_required: bool = False


def _integer(value, label, low=0, high=MAX_NUMBER):
    if type(value) is not int or not low <= value <= high:
        raise CombatStateError(f"{label} must be an integer in [{low}, {high}].")
    return value


def _object(value, label, maximum=1024):
    if type(value) is not dict or len(value) > maximum:
        raise CombatStateError(f"{label} must be a bounded JSON object.")
    return value


def _array(value, label, minimum=0, maximum=1024):
    if type(value) is not list or not minimum <= len(value) <= maximum:
        raise CombatStateError(f"{label} must be an array with {minimum}–{maximum} entries.")
    return value


def _string(value, label, minimum=1, maximum=256):
    if type(value) is not str or not minimum <= len(value) <= maximum:
        raise CombatStateError(f"{label} must be a string of {minimum}–{maximum} characters.")
    return value


def _boolean(value, label):
    if type(value) is not bool:
        raise CombatStateError(f"{label} must be a JSON boolean.")
    return value


def _guid(value, label):
    _string(value, label, maximum=36)
    try:
        # Guid.NewGuid() may be rendered in C# N or D format; compare UUIDs.
        if len(value) not in (32, 36):
            raise ValueError("unsupported GUID form")
        parsed = uuid.UUID(value)
        if parsed.int == 0:
            raise ValueError("empty GUID")
        return str(parsed)
    except (ValueError, AttributeError) as exc:
        raise CombatStateError(f"{label} must identify a nonempty producer session GUID.") from exc


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CombatStateError("Duplicate JSON keys are not accepted.")
        result[key] = value
    return result


def _reject_constant(value):
    raise CombatStateError("Non-finite JSON numbers are not accepted.")


def _no_export_errors(value, depth=0, _path=()):
    if depth > 32:
        raise CombatStateError("Exported JSON nesting exceeds the limit.")
    if type(value) is dict:
        for key, child in value.items():
            if ((key == 'rules' and _path in ((), ('menu',)))
                    or (key == 'midrow_info' and _path == ())
                    or (key in ('spawns', 'catches') and _path in (('card_effects', None), ('menu', 'items', None)))):
                # Optional descriptive metadata has its own bounded display
                # consumer. It neither certifies nor invalidates an input.
                continue
            if key.startswith("err_"):
                raise CombatStateError("The mod reported an incomplete err_ section.")
            _no_export_errors(child, depth + 1, _path + (key,))
    elif type(value) is list:
        for child in value:
            _no_export_errors(child, depth + 1, _path + (None,))


@lru_cache(maxsize=1)
def _renderer_module():
    path = ROOT / "state-export-mod" / "state_reader.py"
    try:
        spec = importlib.util.spec_from_file_location("_cobalt_validated_renderer", path)
        if spec is None or spec.loader is None:
            raise ImportError("renderer loader unavailable")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as exc:
        raise CombatStateError("The fixed combat text renderer is unavailable.") from exc


@lru_cache(maxsize=1)
def _renderer():
    return _renderer_module().render


def card_deck_cue(key):
    """Share the same bounded card labels between native hand and menu faces."""
    return _renderer_module().card_deck_cue(key)


def radio_control_cue(card):
    return _renderer_module().radio_control_cue(card)


def render_rule_definitions(rules, prev_sections=None):
    """Render only optional public rules, using the fixed shared consumer."""
    return _renderer_module().render_rule_definitions(rules, prev_sections)


def _open_snapshot_file(path):
    """Allow an atomic rename while holding a read-only handle to the old snapshot."""
    if sys.platform != "win32":
        return path.open("rb")
    import _winapi
    import msvcrt
    import os
    # Python's ordinary Windows open omits FILE_SHARE_DELETE. The renderer
    # replaces (never edits) live files, so the previous bytes remain stable
    # for this reader while a new open sees the new version.
    share_read, share_delete = 0x1, 0x4
    handle = _winapi.CreateFile(os.fspath(path), _winapi.GENERIC_READ, share_read | share_delete,
                                0, _winapi.OPEN_EXISTING, 0, 0)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    except BaseException:
        _winapi.CloseHandle(handle)
        raise
    try:
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _open_live_snapshot(path):
    """Retry only a Windows snapshot open, never a read, validation or input."""
    # Fallback Windows filesystems can briefly deny an open or make the
    # name unavailable during replacement. Check the returned document and
    # its freshness normally. Bound total requested sleep to 31 ms.
    for delay in (0, 0.001, 0.002, 0.004, 0.008, 0.016):
        try:
            return _open_snapshot_file(path)
        except OSError as exc:
            winerror = getattr(exc, "winerror", None)
            busy = (isinstance(exc, PermissionError) and exc.errno == errno.EACCES
                    and winerror in (None, 5, 32, 33))
            absent = isinstance(exc, FileNotFoundError) and winerror == 2
            if sys.platform != "win32" or not (busy or absent):
                raise
            # An uncreated snapshot (e.g. before the first end turn) is
            # normal. Do not sleep on two misses without a publisher.
            if absent and delay and not path.with_name(path.name + ".tmp").exists() and not path.exists():
                raise
            if delay:
                time.sleep(delay)
    return _open_snapshot_file(path)


class CombatStateReader:
    def __init__(self, state_path=None, heartbeat_path=None, *, now_ms: Callable[[], int] | None = None):
        self.state_path = Path(state_path) if state_path is not None else STATE_PATH
        self.heartbeat_path = Path(heartbeat_path) if heartbeat_path is not None else HEARTBEAT_PATH
        self.now_ms = now_ms if now_ms is not None else lambda: int(time.time() * 1000)

    def _read_document(self, path):
        try:
            with _open_live_snapshot(path) as handle:
                raw = handle.read(MAX_BYTES + 1)
        except OSError as exc:
            # Keep paths and arbitrary OS text private while distinguishing a
            # missing heartbeat from contention or a failed device read.
            reason = "access denied or busy" if isinstance(exc, PermissionError) else (
                "missing" if isinstance(exc, FileNotFoundError) else "I/O error")
            raise CombatStateError(f"Required combat export file is unavailable: {path.name} ({reason}).") from exc
        if not raw or len(raw) > MAX_BYTES:
            raise CombatStateError(f"{path.name} is empty or exceeds {MAX_BYTES} bytes.")
        try:
            value = json.loads(
                raw.decode("utf-8"), object_pairs_hook=_unique_object,
                parse_constant=_reject_constant,
            )
        except CombatStateError:
            raise
        except (UnicodeError, ValueError, RecursionError) as exc:
            raise CombatStateError(f"{path.name} is not complete strict UTF-8 JSON.") from exc
        _object(value, path.name)
        _no_export_errors(value)
        return value, raw

    @staticmethod
    def _heartbeat(value, pid, now, after_ms):
        if _integer(value.get("v"), "heartbeat.v", 1, 1) != 1:
            raise CombatStateError("Unsupported heartbeat schema.")
        producer = _integer(value.get("producer_pid"), "heartbeat.producer_pid", 1, (1 << 32) - 1)
        if producer != pid:
            raise CombatStateError("Heartbeat producer does not match the bound game process.")
        session = _guid(value.get("session_id"), "heartbeat.session_id")
        stamp = _integer(value.get("ms"), "heartbeat.ms", 0, MAX_INTEGER)
        if not now - HEARTBEAT_MAX_AGE_MS <= stamp <= now + FUTURE_TOLERANCE_MS:
            raise CombatStateError("The mod heartbeat is stale or future-dated.")
        if stamp <= after_ms:
            raise CombatStateError("The mod heartbeat does not postdate the required action boundary.")
        if _boolean(value.get("ready"), "heartbeat.ready") is not True:
            raise CombatStateError("The mod is not ready for a player-turn observation.")
        sequence = _integer(value.get("state_seq"), "heartbeat.state_seq", 1, MAX_INTEGER)
        return producer, session, sequence, stamp

    @staticmethod
    def _intent(value, label):
        _object(value, label, maximum=32)
        kind = _string(value.get("k"), label + ".k", maximum=128)
        required_numbers = {
            "attack": ("dmg", "tx"), "missile": ("dmg", "tx"),
            "spawn": ("tx",), "status": ("n",), "hurtSelf": ("dmg",),
        }
        required_strings = {
            "attack": ("hit",), "missile": ("mt", "hit"),
            "spawn": ("what",), "status": ("st",),
        }
        for key in required_numbers.get(kind, ()):
            _integer(value.get(key), label + "." + key, -MAX_NUMBER)
        for key in required_strings.get(kind, ()):
            _string(value.get(key), label + "." + key)
        for key in ("dmg", "tx", "n", "xDir", "pushOnHit"):
            if key in value:
                _integer(value[key], label + "." + key, -MAX_NUMBER)
        if "hits" in value:
            _integer(value["hits"], label + ".hits", 1)
        for key in ("st", "card", "mt", "what", "hit", "blk"):
            if key in value:
                _string(value[key], label + "." + key)
        if "st" in value and kind == "attack":
            _integer(value.get("n"), label + ".n", -MAX_NUMBER)
        for key in ("dmgRaw", "self", "toPlayer", "seeking", "bigMine", "reversed", "cardOnHit"):
            if key in value:
                _boolean(value[key], label + "." + key)

    @classmethod
    def _ship(cls, value, label, enemy=False):
        _object(value, label, maximum=32)
        if enemy:
            _string(value.get("name"), label + ".name")
        _integer(value.get("x"), label + ".x", -MAX_NUMBER)
        for key in ("hull", "shield", "shieldMax", "tempShield", "evade"):
            _integer(value.get(key), label + "." + key)
        for key in ("shard", "shardMax"):
            if key in value:
                _integer(value[key], label + "." + key)
        for key in ("heat", "heatMin", "heatTrigger", "overheatDamage", "droneShift"):
            if key in value:
                # Preserve native/modded signed values, without inventing a
                # narrower heat or threshold policy. Booleans are not ints.
                _integer(value[key], label + "." + key, -MAX_NUMBER)
        _integer(value.get("hullMax"), label + ".hullMax", 1)
        statuses = _object(value.get("status"), label + ".status", maximum=256)
        for key, amount in statuses.items():
            _string(key, label + ".status key", maximum=128)
            _integer(amount, label + ".status value", -MAX_NUMBER)
        parts = _array(value.get("parts"), label + ".parts", minimum=1, maximum=256)
        for index, part in enumerate(parts):
            part_label = label + f".parts[{index}]"
            _object(part, part_label, maximum=16)
            _integer(part.get("x"), part_label + ".x", -MAX_NUMBER)
            _string(part.get("t"), part_label + ".t", maximum=128)
            if "m" in part:
                _string(part["m"], part_label + ".m", maximum=128)
            if "off" in part:
                _boolean(part["off"], part_label + ".off")
            if "invincible" in part:
                _boolean(part["invincible"], part_label + ".invincible")
            if "stun" in part:
                _string(part["stun"], part_label + ".stun", maximum=32)
                if part["stun"] not in ("none", "stunnable", "unstunnable", "breakable"):
                    raise CombatStateError(part_label + ".stun is not a supported visible stun trait.")
            if "i" in part:
                cls._intent(part["i"], part_label + ".i")

    @staticmethod
    def _hand(value):
        for index, card in enumerate(_array(value, "state.hand", maximum=512)):
            label = f"state.hand[{index}]"
            _object(card, label, maximum=16)
            _string(card.get("key"), label + ".key")
            # Native penalty cards such as YellowCardTrash deliberately have
            # an empty title. Preserve that value; the renderer uses the
            # required nonempty key as its display fallback.
            _string(card.get("name"), label + ".name", minimum=0)
            if 'id' in card:
                _integer(card['id'], label + '.id', -(1 << 31), (1 << 31) - 1)
            for flag in ('flipped', 'flippable', 'floppable'):
                if flag in card:
                    _boolean(card[flag], label + '.' + flag)
            if "cost" not in card:
                raise CombatStateError(label + ".cost is required, including explicit null for an unknown cost.")
            if card["cost"] is not None:
                _integer(card["cost"], label + ".cost", -MAX_NUMBER)
            if "owner_missing" in card and card["owner_missing"] not in ("CAT", "owner", "unknown"):
                raise CombatStateError(label + ".owner_missing is invalid.")
            for key in ("up", "f", "desc"):
                if key in card:
                    _string(card[key], label + "." + key, minimum=0, maximum=2048 if key == "desc" else 256)

    @staticmethod
    def _midrow(value):
        for index, item in enumerate(_array(value, "state.midrow", maximum=1024)):
            label = f"state.midrow[{index}]"
            _object(item, label, maximum=24)
            _integer(item.get("x"), label + ".x", -MAX_NUMBER)
            _string(item.get("k"), label + ".k")
            _boolean(item.get("toPlayer"), label + ".toPlayer")
            for key in ("up", "bubble", "hostile", "fromPlayer", "friendly", "seeking", "impactUnknown", "bigMine"):
                if key in item:
                    _boolean(item[key], label + "." + key)
            for key in ("mt", "hit", "impactHit"):
                if key in item:
                    _string(item[key], label + "." + key)
            if "mt" in item and "dmg" not in item:
                raise CombatStateError(label + ".dmg is required for a missile type.")
            if "dmg" in item:
                _integer(item["dmg"], label + ".dmg", -MAX_NUMBER)
            for key in ("xDir", "pushOnHit", "impactX"):
                if key in item:
                    _integer(item[key], label + "." + key, -MAX_NUMBER)
            if ("impactX" in item) != ("impactHit" in item):
                raise CombatStateError(label + " requires both current impact column and part.")
            if ("impactX" in item or item.get("impactUnknown") is True) and item.get("seeking") is not True:
                raise CombatStateError(label + " current seeking aim requires a seeking missile.")
            if item.get("impactUnknown") is True and "impactX" in item:
                raise CombatStateError(label + " cannot claim both known and unknown seeking aim.")

    @classmethod
    def _state(cls, value, pid, session, seq, heartbeat_ms, now):
        _integer(value.get("v"), "state.v", 1, 1)
        if _integer(value.get("producer_pid"), "state.producer_pid", 1, (1 << 32) - 1) != pid:
            raise CombatStateError("State producer does not match the bound game process.")
        if _guid(value.get("session_id"), "state.session_id") != session:
            raise CombatStateError("State and heartbeat belong to different producer sessions.")
        if 'combat_id' in value:
            _guid(value['combat_id'], 'state.combat_id')
        if _integer(value.get("seq"), "state.seq", 1, MAX_INTEGER) != seq:
            raise CombatStateError("State and heartbeat sequences do not match.")
        stamp = _integer(value.get("ms"), "state.ms", 0, MAX_INTEGER)
        if stamp > heartbeat_ms or stamp > now + FUTURE_TOLERANCE_MS:
            raise CombatStateError("The state timestamp is later than its heartbeat or is future-dated.")
        if value.get("phase") != "player_turn":
            raise CombatStateError("Only a settled player_turn state can be observed as combat text.")
        if _boolean(value.get("isPlayerTurn"), "state.isPlayerTurn") is not True:
            raise CombatStateError("The combat state does not describe a player turn.")
        _integer(value.get("turn"), "state.turn")
        _integer(value.get("energy"), "state.energy", -MAX_NUMBER)
        if "result" in value:
            _string(value["result"], "state.result", maximum=128)
        if "compact" in value:
            _boolean(value["compact"], "state.compact")
        cls._ship(value.get("player"), "state.player")
        cls._ship(value.get("enemy"), "state.enemy", enemy=True)
        cls._hand(value.get("hand"))
        cls._midrow(value.get("midrow"))
        piles = _object(value.get("piles"), "state.piles", maximum=16)
        for key in ("draw", "discard", "exhaust"):
            _integer(piles.get(key), "state.piles." + key)
        return stamp

    def read(self, pid, after_ms=0):
        pid = _integer(pid, "bound process ID", 1, (1 << 32) - 1)
        after_ms = _integer(after_ms, "action boundary", 0, MAX_INTEGER)
        before, _ = self._read_document(self.heartbeat_path)
        state, raw_state = self._read_document(self.state_path)
        after, _ = self._read_document(self.heartbeat_path)
        now = _integer(self.now_ms(), "reader clock", 0, MAX_INTEGER)
        first = self._heartbeat(before, pid, now, after_ms)
        last = self._heartbeat(after, pid, now, after_ms)
        for heartbeat in (before, after):
            if 'scene_schema' in heartbeat:
                _integer(heartbeat['scene_schema'], 'heartbeat.scene_schema', 1, 1)
        if before.get('scene_schema') != after.get('scene_schema'):
            raise CombatStateError('Scene capability changed while being read.')
        if first[:3] != last[:3] or last[3] < first[3]:
            raise CombatStateError("The heartbeat/state pair changed while being read; observe again.")
        _, session, seq, heartbeat_ms = last
        state_ms = self._state(state, pid, session, seq, min(first[3], last[3]), now)
        try:
            # Older producers named hidden intent cards. Keep the original
            # bytes for input guards but omit private data from text and history.
            _renderer_module().redact_legacy_intent_cards(state)
            # Presentation data is supplied only by a matching rendered scene.
            for field in ('_visible_boss_repair', '_visible_gemini', '_visible_flywheel', '_visible_regenerator',
                          '_visible_overclocked_generator', '_visible_crosslink',
                          '_visible_heat_distiller', '_visible_overcharger',
                          '_visible_dakka_drum', '_visible_dirty_engines', '_visible_computer_tooltip'):
                state.pop(field, None)
            for card in state['hand']:
                card.pop('_visible_card_deck', None)
            # A stationary player turn may be arbitrarily old. Freshness comes
            # from the matched live heartbeat, never the renderer's age label.
            rendered = _renderer()(state, now_ms=heartbeat_ms, max_age_s=1e15)
        except CombatStateError:
            raise
        except Exception as exc:
            raise CombatStateError("The validated combat state could not be rendered.") from exc
        if type(rendered) is not str or not rendered.strip():
            raise CombatStateError("The combat renderer returned no text.")
        return CombatSnapshot(
            text="SOURCE: live mod snapshot\n" + rendered,
            seq=seq, session_id=session,
            digest=hashlib.sha256(raw_state).hexdigest(),
            heartbeat_ms=heartbeat_ms, state_ms=state_ms,
            data=state,
            scene_required=after.get('scene_schema') == 1,
        )
