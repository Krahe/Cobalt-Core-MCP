"""Public receipt formatting and optional journaling. No game or input access.

The advance codec factors only recognized fields, retaining every proof, line
and coordinate. Expansion recovers the ordinary compact public envelope exactly.
Unrecognized/future shapes stay explicit. The private full-hand hint comes only
from the controller's matched current snapshot and is never published.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import secrets


ADVANCE_FORMAT = 'advance-v1'
JOURNAL = Path(__file__).resolve().parent / 'dialogue-receipts'
_CODEC_FIELDS = frozenset(('receipt_format', 'receipt_session', 'receipt_columns',
                          'intermediate_frame_defaults'))
_FRAME_FIELDS = ('kind', 'viewport', 'dialogue_targets', 'advance_ready')
_DIAGNOSTICS = frozenset(('delivery_note', 'game_effect_verified', 'settle_ms',
                          'hold_ms', 'expires_after_seconds'))
_HAND_HINT = '_targetable_hand_ids'

# Process identity belongs to the controller and its input guards. Neither
# verbose diagnostics nor a nested recovery or advance receipt may publish it.
_HOST_FIELDS = frozenset((
    'backend', 'input_backend', 'executable', 'exe', 'process_id', 'pid',
    'window_handle', 'hwnd', 'process_started_ticks', 'process_started_ms',
    'window_title', 'logger_session', 'binding', 'pilot_binding', 'pilot_id',
    'username', 'user_name', 'hostname', 'host_name', 'computer_name',
    'path', 'paths', 'root', 'directory', 'cwd', 'command_line', _HAND_HINT,
))
_HOST_SUFFIXES = ('_path', '_paths', '_exe', '_executable', '_pid', '_hwnd',
                  '_process_id', '_window_handle', '_directory')
_HOST_PATH = re.compile(r'[a-z]:[\\/]|\\\\|(?<!\w)/(?!\s)|\bfile://', re.IGNORECASE)
_HOST_DETAIL = re.compile(
    r'\\|\b\w+\.exe\b|(?:\b|_)(?:user|host|computer)[ _-]?name\s*[:=]|'
    r'(?:\b|_)(?:pid|hwnd|process[ _-]?id|window[ _-]?handle|process[ _-]?started[ _-]?(?:ticks|ms))'
    r"""['"\s:=#]+\d""",
    re.IGNORECASE)
_WITHHELD = 'Local diagnostic withheld. Check status before acting. Do not replay input.'


def public_error(message: str) -> str:
    """Keep guard guidance unless it contains a local path or host identity."""
    if _HOST_PATH.search(message) or _HOST_DETAIL.search(message):
        # Suppress the whole diagnostic, including quoted/escaped filenames,
        # multiple paths, and any account or machine name in the same error.
        return _WITHHELD
    return message


def _redact(value, field=None):
    """Filter the complete wire shape, including unknown nested extensions."""
    if isinstance(value, dict):
        return {key: _redact(item, key) for key, item in value.items()
                if not isinstance(key, str) or (
                    key.casefold() not in _HOST_FIELDS and
                    not key.casefold().endswith(_HOST_SUFFIXES))}
    if isinstance(value, (tuple, list)):
        return type(value)(_redact(item, field) for item in value)
    if not isinstance(value, str) or field in (
            'text', 'start_text', 'dialogue_history', 'name', 'label', 'description',
            'id', 'target_id', 'frame_token', 'digest', 'session_id', 'receipt_session', 'receipt'):
        return value
    # Only diagnostics can carry raw exception text. Also block absolute
    # filenames under unexpected metadata keys, preserving game prose.
    if isinstance(field, str) and (
            field in ('reason', 'message', 'stop_detail', 'error', 'detail', 'warning')
            or field.endswith('_error')):
        return public_error(value)
    return _WITHHELD if _HOST_PATH.search(value) else value


def expand_advance(value):
    """Return a detached ordinary compact receipt, validating the codec shape.

This decoder grants no input authority. A caller still needs the final current
frame token and the bridge's normal validation before performing an action.
"""
    result = deepcopy(value)
    if not isinstance(result, dict) or result.get('receipt_format') != ADVANCE_FORMAT:
        return result
    if result.get('action') != 'advance' or type(result.get('steps')) is not list:
        raise ValueError('Invalid compact advance envelope.')
    result.pop('receipt_format')
    session = result.pop('receipt_session', None)
    columns = result.pop('receipt_columns', None)
    defaults = result.pop('intermediate_frame_defaults', {})
    if ((session is None) != (columns is None) or
            (session is not None and (type(session) is not str or not session or
             type(columns) is not list or columns not in (
                 ['frame_token', 'seq', 'digest'],
                 ['frame_token', 'seq', 'digest', 'semantic_seq']))) or
            type(defaults) is not dict or not set(defaults).issubset(_FRAME_FIELDS)):
        raise ValueError('Invalid compact advance defaults.')
    for step in result['steps']:
        if type(step) is not dict or type(step.get('result')) is not dict:
            raise ValueError('Invalid compact advance step.')
        if columns is not None:
            packed = step.pop('receipt', None)
            if ('used_receipt' in step or type(packed) is not list or
                    len(packed) != len(columns)):
                raise ValueError('Invalid compact per-step receipt.')
            step['used_receipt'] = {**dict(zip(columns, packed)), 'session_id': session}
        elif 'receipt' in step:
            raise ValueError('Compact receipt lacks column definitions.')
        frame = step['result'].get('frame')
        if type(frame) is dict:
            if any(field in frame for field in defaults):
                raise ValueError('Explicit frame collides with inherited defaults.')
            frame.update(deepcopy(defaults))
    return result


def factor_advance(value):
    """Losslessly factor a recognized advance envelope, only when smaller."""
    original = deepcopy(value)
    if (type(original) is not dict or original.get('action') != 'advance' or
            type(original.get('steps')) is not list or not original['steps'] or
            any(key in original for key in _CODEC_FIELDS)):
        return original
    result = deepcopy(original)
    steps = result['steps']
    if any(type(step) is not dict or 'receipt' in step or
           type(step.get('used_receipt')) is not dict or
           type(step.get('result')) is not dict for step in steps):
        return original
    proofs = [step['used_receipt'] for step in steps]
    allowed = {'frame_token', 'seq', 'digest', 'session_id'}
    proof_keys = set(proofs[0])
    if (proof_keys not in (allowed, allowed | {'semantic_seq'}) or
            any(set(proof) != proof_keys for proof in proofs)):
        return original
    # Unknown or malformed proofs are printed whole, even if they could be
    # mechanically compressed. No inference of missing fields or identities.
    if any(type(p.get('session_id')) is not str or not p['session_id'] or
           type(p.get('frame_token')) is not str or not p['frame_token'] or
           type(p.get('digest')) is not str or not p['digest'] or
           type(p.get('seq')) is not int or p['seq'] < 0 or
           ('semantic_seq' in p and (type(p['semantic_seq']) is not int or p['semantic_seq'] < 0))
           for p in proofs):
        return original
    sessions = {proof['session_id'] for proof in proofs}
    if len(sessions) != 1:
        return original
    fields = ['frame_token', 'seq', 'digest']
    if 'semantic_seq' in proof_keys:
        fields.append('semantic_seq')
    result['receipt_format'] = ADVANCE_FORMAT
    result['receipt_session'] = next(iter(sessions))
    result['receipt_columns'] = fields
    for step in steps:
        proof = step.pop('used_receipt')
        step['receipt'] = [proof[field] for field in fields]
    frames = []
    for step in steps:
        if type(step['result'].get('frame')) is dict:
            # deepcopy preserves aliases. Detach each occurrence before
            # factoring so a shared final frame keeps its explicit fields.
            step['result']['frame'] = deepcopy(step['result']['frame'])
            frames.append(step['result']['frame'])
    if len(frames) >= 2:
        defaults = {field: deepcopy(frames[0][field]) for field in _FRAME_FIELDS
                    if field in frames[0] and all(field in frame and
                       frame[field] == frames[0][field] for frame in frames)}
        if defaults:
            result['intermediate_frame_defaults'] = defaults
            for frame in frames:
                for field in defaults:
                    del frame[field]
    # This remains a display-only transformation even with malformed/future
    # input: uncertain shapes fall back to the explicit ordinary envelope.
    try:
        if expand_advance(result) != original:
            return original
        if len(json.dumps(result)) >= len(json.dumps(original)):
            return original
    except (TypeError, ValueError, RecursionError):
        return original
    return result


_SPOKEN = re.compile(r'DIALOGUE\n(.*)\nNEXT @native\[[0-9.eE,+\-]+\]', re.DOTALL)


def _spoken(frame):
    """Drop only the renderer's last Next target. Keep multiline speech intact."""
    if not isinstance(frame, dict):
        return None
    if frame.get('kind') != 'dialogue' and frame.get('observation') != 'live_dialogue_text':
        return None
    text = frame.get('text')
    if not isinstance(text, str) or not text:
        return None
    match = _SPOKEN.fullmatch(text)
    return match[1] if match else text


def _present_dialogue(result):
    """Show new intervening speech to a client reading just frame.text.

    The starting line was delivered before advance. The final line is already
    part of the current frame. A repeated spoken line can be intentional, so
    use step position, never text equality, to choose the intervening frames.
    The complete original per-step evidence remains available for auditing.
    """
    steps = result.get('steps')
    if not isinstance(steps, list) or not steps:
        return
    final = result.get('frame')
    has_current = isinstance(final, dict) and isinstance(final.get('text'), str)
    lines = []
    for step in (steps[:-1] if has_current else steps):
        item = step.get('result') if isinstance(step, dict) else None
        if not isinstance(item, dict):
            continue
        line = _spoken(item.get('frame'))
        if line is not None:
            if item.get('successor_receipt_invalidated'):
                line = '[progress unconfirmed] ' + line
            lines.append(line)
    if not lines:
        return
    history = 'DIALOGUE (during advance)\n' + '\n'.join(lines)
    if has_current:
        # Never edit the controller's snapshot, receipt digest or next targets.
        result['frame'] = {**final, 'text': history + '\n\nCURRENT\n' + final['text']}
    else:
        # An uncertain stop must not grow a synthetic actionable frame.
        result['dialogue_history'] = history


def journal_advance(inline, *, directory=None):
    """Opt-in. Only trim known successful steps after persisting the full public reply."""
    try:
        if (inline.get('receipt_format') != ADVANCE_FORMAT or
                inline.get('stop_reason') not in ('choice', 'scene_change', 'step_cap') or
                set(inline) - (_CODEC_FIELDS | {'action', 'until', 'steps', 'frame',
                                               'start_text', 'stop_reason'})):
            return inline
        full = expand_advance(inline)
        steps, frame = full['steps'], full['frame']
        if not steps or not frame.get('frame_token') or not frame.get('text'):
            return inline
        speech = []
        for i, step in enumerate(steps):
            result = step['result']
            key = 'frame_ref' if i == len(steps) - 1 else 'frame'
            if (set(step) != {'result', 'used_receipt'} or
                    set(result) != {'action', 'input_api_accepted', key} or
                    result['action'] != 'click' or result['input_api_accepted'] is not True):
                return inline
            if key == 'frame':
                line = _spoken(result[key])
                if not line:
                    return inline
                speech.append(line)
            elif result[key] != 'frame':
                return inline
        if speech and not frame['text'].startswith(
                'DIALOGUE (during advance)\n' + '\n'.join(speech) + '\n\nCURRENT\n'):
            return inline
        payload = json.dumps(inline, ensure_ascii=False, separators=(',', ':')).encode()
        directory = JOURNAL if directory is None else Path(directory)
        path = directory / (secrets.token_hex(12) + '.json')
        short = {k: full[k] for k in ('action', 'until', 'stop_reason', 'start_text', 'frame')}
        short.update(steps_accepted=len(steps), receipt_file=path.name,
                     receipt_sha256=hashlib.sha256(payload).hexdigest())
        if len(json.dumps(short, ensure_ascii=False, separators=(',', ':')).encode()) >= len(payload):
            return inline
        if directory.resolve() != directory:
            return inline
        directory.mkdir(exist_ok=True)
        if directory.resolve(strict=True) != directory:
            return inline
        with path.open('xb') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if path.read_bytes() != payload:
            return inline
        return short
    except (OSError, AttributeError, TypeError, KeyError, ValueError, RuntimeError):
        # A logging failure must never turn accepted clicks into a retry.
        return inline


def public_result(value, *, verbose=False, compact_hand=True):
    """Render a detached public reply; repeated calls have identical results."""
    return _redact(_render(value, verbose=verbose, compact_hand=compact_hand))


def _render(value, *, verbose, compact_hand):
    if not isinstance(value, dict):
        return deepcopy(value)
    result = {key: deepcopy(item) for key, item in value.items()
              if key != _HAND_HINT and (verbose or key not in _DIAGNOSTICS)}
    for field in ('frame', 'start'):
        if isinstance(value.get(field), dict):
            result[field] = _render(value[field], verbose=verbose, compact_hand=compact_hand)
    if type(value.get('steps')) is list:
        result['steps'] = [({**deepcopy(step), 'result': _render(step['result'],
                            verbose=verbose, compact_hand=compact_hand)}
                           if type(step) is dict and isinstance(step.get('result'), dict)
                           else deepcopy(step)) for step in value['steps']]
    if verbose:
        if result.get('action') == 'advance':
            _present_dialogue(result)
        return result
    if isinstance(result.get('png_sha256'), str):
        result['png_sha256'] = result['png_sha256'][:8]
    observation = result.get('observation', '')
    if isinstance(observation, str) and observation.startswith('live_') and observation.endswith('_text'):
        result['kind'] = observation[5:-5]
        result['viewport'] = [result['image_width'], result['image_height'], result['coordinate_scale']]
        for field in ('observation', 'coordinate_scale', 'image_width', 'image_height'):
            result.pop(field, None)
        targets = result.pop('hand_targets', None)
        if targets is not None:
            ids = [target['id'] for target in targets]
            full_hand = value.get(_HAND_HINT)
            match = (compact_hand and result['kind'] == 'combat' and
                     type(full_hand) is list and bool(full_hand) and
                     all(type(ident) is int for ident in full_hand) and
                     len(set(full_hand)) == len(full_hand) and full_hand == ids)
            result['targetable'] = 'hand' if match else ids
    if result.get('action') == 'advance':
        start = result.pop('start', None)
        final = result.get('frame')
        if start is not None:
            if start == final:
                result['start_ref'] = 'frame'
            else:
                result['start_text'] = start['text']
        if final is not None:
            for step in result.get('steps', []):
                if step['result'].get('frame') == final:
                    step['result'].pop('frame')
                    step['result']['frame_ref'] = 'frame'
        _present_dialogue(result)
        result = factor_advance(result)
    return result
