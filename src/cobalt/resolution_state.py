"""Validate a fixed, descriptive end-turn journal; never authorize game input.

The bridge supplies a separately validated rendered-scene session. A journal
can explain a past turn, including a terminal turn, but cannot certify targets,
readiness, a frame token, or the current board.
"""
from __future__ import annotations

from dataclasses import dataclass
from combat_state import _open_live_snapshot
import json
from pathlib import Path
import time
import uuid

PATH = Path(__file__).resolve().with_name('resolution.json')
MAX_BYTES = 65536
MAX_EVENTS = 32
MAX_NUMBER = 1_000_000_000
MAX_INTEGER = (1 << 63) - 1
MAX_AGE_MS = 1500
FUTURE_TOLERANCE_MS = 100
COMPLETIONS = ('next_player_turn', 'loss', 'win', 'left', 'interrupted')
STATE_FIELDS = ('x', 'hull', 'shield', 'tempShield', 'heat')


class ResolutionStateError(RuntimeError):
    """The optional journal is absent, stale, malformed, or from another game."""


def _integer(value, label, low=0, high=MAX_NUMBER):
    if type(value) is not int or not low <= value <= high:
        raise ResolutionStateError(label + ' must be a bounded integer.')
    return value


def _object(value, label, maximum):
    if type(value) is not dict or len(value) > maximum:
        raise ResolutionStateError(label + ' must be a bounded object.')
    return value


def _text(value, label, maximum):
    if (type(value) is not str or not 1 <= len(value) <= maximum
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ResolutionStateError(label + ' must be bounded single-line text.')
    return value


def _boolean(value, label):
    if type(value) is not bool:
        raise ResolutionStateError(label + ' must be a boolean.')
    return value


def _guid(value, label):
    _text(value, label, 36)
    try:
        result = uuid.UUID(value)
        if len(value) not in (32, 36) or result.int == 0:
            raise ValueError()
        return str(result)
    except ValueError as exc:
        raise ResolutionStateError(label + ' must identify a producer/combat GUID.') from exc


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ResolutionStateError('Duplicate journal JSON keys are not accepted.')
        result[key] = value
    return result


def _reject_constant(_):
    raise ResolutionStateError('Non-finite journal numbers are not accepted.')


def _tree(value, depth=0):
    if depth > 16:
        raise ResolutionStateError('Journal nesting exceeds the bound.')
    if isinstance(value, dict):
        for key, child in value.items():
            if key.startswith('err_'):
                raise ResolutionStateError('The journal reports an incomplete export.')
            _tree(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            _tree(child, depth + 1)
    elif isinstance(value, float):
        # Journal v1 has no float fields, including in extension metadata.
        raise ResolutionStateError('Journal v1 does not accept floating-point fields.')


def _state(value, label):
    _object(value, label, 8)
    for field in STATE_FIELDS:
        _integer(value.get(field), label + '.' + field,
                 -MAX_NUMBER if field in ('x', 'heat') else 0)


@dataclass(frozen=True)
class ResolutionSnapshot:
    session_id: str
    combat_id: str
    stamp_ms: int
    data: dict

    @property
    def key(self):
        return self.session_id, self.combat_id, self.data['id']

    def metadata(self, *, full=False):
        return {'id': self.data['id'], 'combat_id': self.combat_id,
                'text': render(self.data, full=full)}


class ResolutionReader:
    def __init__(self, path=None, *, now_ms=None):
        self.path = Path(path) if path is not None else PATH
        self.now_ms = now_ms if now_ms is not None else lambda: int(time.time() * 1000)

    def read(self, pid, session_id, *, after_ms=0, process_started_ms=0):
        pid = _integer(pid, 'bound pid', 1, (1 << 32) - 1)
        session_id = _guid(session_id, 'rendered scene session')
        after_ms = _integer(after_ms, 'action boundary', 0, MAX_INTEGER)
        process_started_ms = _integer(process_started_ms, 'process birth', 0, MAX_INTEGER)
        try:
            with _open_live_snapshot(self.path) as stream:
                raw = stream.read(MAX_BYTES + 1)
        except OSError as exc:
            raise ResolutionStateError('The optional resolution journal is unavailable.') from exc
        if not raw or len(raw) > MAX_BYTES:
            raise ResolutionStateError('Resolution journal is empty or exceeds its bound.')
        try:
            value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object,
                               parse_constant=_reject_constant)
        except (UnicodeError, ValueError, RecursionError) as exc:
            raise ResolutionStateError('Resolution journal is not strict UTF-8 JSON.') from exc
        _object(value, 'journal', 12)
        _tree(value)
        if 'resolution' not in value or 'combat_id' not in value:
            raise ResolutionStateError('Resolution journal envelope is incomplete.')
        _integer(value.get('v'), 'journal.v', 1, 1)
        if _integer(value.get('producer_pid'), 'journal.pid', 1, (1 << 32) - 1) != pid:
            raise ResolutionStateError('Resolution producer does not match the game.')
        session = _guid(value.get('session_id'), 'journal.session_id')
        if session != session_id:
            raise ResolutionStateError('Resolution and rendered scene sessions differ.')
        stamp = _integer(value.get('ms'), 'journal.ms', 0, MAX_INTEGER)
        now = _integer(self.now_ms(), 'reader clock', 0, MAX_INTEGER)
        if not now - MAX_AGE_MS <= stamp <= now + FUTURE_TOLERANCE_MS:
            raise ResolutionStateError('Resolution heartbeat is stale or future-dated.')
        if stamp <= after_ms or stamp < process_started_ms:
            raise ResolutionStateError('Resolution predates its action or game lifetime.')
        resolution = value.get('resolution')
        combat = value.get('combat_id')
        if resolution is None:
            if combat is not None:
                _guid(combat, 'journal.combat_id')
            return None
        combat = _guid(combat, 'journal.combat_id')
        _object(resolution, 'resolution', 20)
        _integer(resolution.get('id'), 'resolution.id', 1, MAX_INTEGER)
        _integer(resolution.get('turn'), 'resolution.turn')
        _text(resolution.get('enemy'), 'resolution.enemy', 128)
        _state(resolution.get('before'), 'resolution.before')
        _state(resolution.get('after'), 'resolution.after')
        if resolution.get('completion') not in COMPLETIONS:
            raise ResolutionStateError('Unknown resolution completion.')
        _boolean(resolution.get('complete'), 'resolution.complete')
        _boolean(resolution.get('coverage_complete'), 'resolution.coverage_complete')
        _integer(resolution.get('events_omitted'), 'resolution.events_omitted')
        if 'incomplete_reason' in resolution:
            _text(resolution['incomplete_reason'], 'resolution.incomplete_reason', 256)
        start = _integer(resolution.get('started_ms'), 'resolution.started_ms', 1, MAX_INTEGER)
        end = _integer(resolution.get('completed_ms'), 'resolution.completed_ms', 1, MAX_INTEGER)
        if not process_started_ms <= start <= end <= stamp:
            raise ResolutionStateError('Resolution observation boundaries are inconsistent.')
        events = resolution.get('events')
        if type(events) is not list or len(events) > MAX_EVENTS:
            raise ResolutionStateError('Resolution event count exceeds its bound.')
        for index, event in enumerate(events):
            label = f'resolution.events[{index}]'
            _object(event, label, 10)
            if event.get('kind') not in ('damage', 'move'):
                raise ResolutionStateError('Unknown observed event kind.')
            _text(event.get('source'), label + '.source', 128)
            _state(event.get('before'), label + '.before')
            _state(event.get('after'), label + '.after')
            if 'world_x' in event:
                _integer(event['world_x'], label + '.world_x', -MAX_NUMBER)
            if 'missile' in event:
                _text(event['missile'], label + '.missile', 64)
            fields = ('x',) if event['kind'] == 'move' else ('hull', 'shield', 'tempShield')
            if all(event['before'][field] == event['after'][field] for field in fields):
                raise ResolutionStateError('An observed event must describe an actual change.')
        return ResolutionSnapshot(session, combat, stamp, resolution)


def _changes(before, after, fields):
    labels = {'x': 'YOU x', 'hull': 'hull ', 'shield': 'sh ', 'tempShield': 'tmp ', 'heat': 'heat '}
    return ', '.join(f'{labels[field]}{before[field]}→{after[field]}' for field in fields)


def render(value, *, full=False):
    """Observed endpoint changes and native call context, never a prediction."""
    before, after = value['before'], value['after']
    lines = [f"END-TURN T{value['turn']} vs {value['enemy']} → {value['completion']}: "
             + _changes(before, after, ('hull', 'shield', 'tempShield', 'x', 'heat'))
             + ' [observed; no input authority]']
    events = value['events']
    selected = events if full else events[-6:]
    if len(events) > len(selected):
        lines.append(f'{len(events) - len(selected)} earlier recorded events hidden in this view; full observation shows all.')
    for event in selected:
        fields = ('x',) if event['kind'] == 'move' else ('hull', 'shield', 'tempShield')
        changed = tuple(field for field in fields if event['before'][field] != event['after'][field])
        detail = _changes(event['before'], event['after'], changed)
        context = event['source']
        if 'missile' in event:
            context += '; missile ' + event['missile']
        if 'world_x' in event:
            context += f"; impact x{event['world_x']}"
        lines.append(f"  {event['kind']}: {detail} [observed during {context}]")
    if value['events_omitted']:
        lines.append(f"JOURNAL TRUNCATED: {value['events_omitted']} earlier events not retained; endpoint changes remain shown.")
    if not value['complete'] or not value['coverage_complete']:
        lines.append('OBSERVATION INCOMPLETE: ' + value.get('incomplete_reason', 'boundary or hook coverage incomplete'))
    return '\n'.join(lines)
