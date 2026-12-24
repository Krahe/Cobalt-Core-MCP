"""Render HuginStateExport's state.json as a terse text block for a model (~150-250 tokens).

Pure stdlib. Usage:
    python state_reader.py                 # render the default state.json
    python state_reader.py --path X.json   # another file
    python state_reader.py --json          # JSON with hidden legacy intent fields removed
    python state_reader.py --max-age 30    # mark STALE if older than 30 s (default 120)

From code:
    from state_reader import load, render, read_if_new
    st = load(); print(render(st))
    st, seq = read_if_new(last_seq)        # None if seq unchanged

Columns are world x. The own-cannon warning describes occupied lanes in CURRENT geometry.
Normal ship-fired raycasts meet midrow objects before a ship. It does not forecast future
enemy-phase blockers, object survival, or the effects of a particular card.
"""
from __future__ import annotations

import argparse
from functools import lru_cache
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

DEFAULT_PATH = os.environ.get(
    "HUGIN_STATE_PATH", str(Path(__file__).resolve().parent.parent / "state.json")
)

FLAG_NAMES = {"E": "exh", "R": "ret", "Y": "recyc", "I": "inf", "U": "unplayable", "T": "temp", "S": "1use", "B": "buoyant"}


def _card_on_hit_visible(intent: dict) -> bool:
    # In 1.2.9 a status takes precedence over the card icon and tooltip.
    # Older snapshots used a private card key in place of a visible flag.
    return "st" not in intent and (intent.get("cardOnHit") is True or
                                   ("cardOnHit" not in intent and bool(intent.get("card"))))


# These names were exposed by older exporters even though the game
# uses one icon and one tooltip. Never retain their private parameters.
_MYSTERY_KEYS = ('completeMystery', 'CrystalInsertRight', 'ClonerAddCannon',
                 'AncientShiftSize', 'hurtSelf', 'HurtSelf')


_LAUNCH_KEYS = ('launch', 'spawn', 'missile')


def _public_launch_rules(state):
    # Older versions defined the size of a hidden Space Mine in the glossary
    # before launch. Keep mine definitions tied to deployed mines or to the
    # rendered faces of cards. The live ship's source column stays visible.
    rules = state.get('rules')
    if type(rules) is not dict or type(rules.get('midrow')) is not list:
        return rules
    enemy = state.get('enemy')
    parts = enemy.get('parts') if type(enemy) is dict else None
    if type(parts) is not list or not any(
            type(p) is dict and type(p.get('i')) is dict
            and p['i'].get('k') in _LAUNCH_KEYS for p in parts):
        return rules

    def rows(items):
        return (v for v in (items if type(items) is list else []) if type(v) is dict)

    visible = set()
    for item in rows(state.get('midrow')):
        if item.get('k') == 'SpaceMine' and type(item.get('bigMine')) is bool:
            visible.add('SpaceMineBig' if item['bigMine'] else 'SpaceMine')
    for card in rows(state.get('hand')):
        for spawn in rows(card.get('spawns')):
            if spawn.get('kind') == 'SpaceMine' and type(spawn.get('upgraded')) is bool:
                visible.add('SpaceMineBig' if spawn['upgraded'] else 'SpaceMine')
    return {**rules, 'midrow': [row for row in rules['midrow']
            if type(row) is not dict or row.get('key') not in ('SpaceMine', 'SpaceMineBig')
            or row['key'] in visible]}


def redact_legacy_intent_cards(state):
    """Remove hidden fields in a newly decoded snapshot before caching or returning it."""
    enemy = state.get("enemy") if isinstance(state, dict) else None
    parts = enemy.get("parts") if isinstance(enemy, dict) else None
    if not isinstance(parts, list):
        return
    if 'rules' in state:
        state['rules'] = _public_launch_rules(state)
    for part in parts:
        intent = part.get("i") if isinstance(part, dict) else None
        if not isinstance(intent, dict):
            continue
        if intent.get("k") in _MYSTERY_KEYS:
            part["i"] = {"k": "completeMystery"}
        elif intent.get("k") in _LAUNCH_KEYS:
            part["i"] = {"k": "launch"}
        elif intent.get("k") == "giveCard":
            intent.pop("card", None)
            intent.pop("n", None)
        elif intent.get("k") == "attack":
            if _card_on_hit_visible(intent):
                intent["cardOnHit"] = True
            else:
                intent.pop("cardOnHit", None)
            intent.pop("card", None)


def load(path: str = DEFAULT_PATH, retries: int = 5) -> dict | None:
    """Read state.json; None if missing. Retries briefly around the writer's atomic replace."""
    for i in range(retries):
        try:
            with open(path, "r", encoding="utf-8") as f:
                state = json.load(f)
                redact_legacy_intent_cards(state)
                return state
        except FileNotFoundError:
            return None
        except (PermissionError, json.JSONDecodeError):
            if i == retries - 1:
                raise
            time.sleep(0.02)
    return None


def read_if_new(last_seq: int | None, path: str = DEFAULT_PATH) -> tuple[dict | None, int | None]:
    """Return (state, seq) if seq advanced past last_seq, else (None, last_seq)."""
    st = load(path)
    if not st:
        return None, last_seq
    seq = st.get("seq")
    if last_seq is not None and seq is not None and seq <= last_seq:
        return None, last_seq
    return st, seq


def _parts(ship: dict, show_empty: bool = False) -> str:
    out = []
    for p in ship.get("parts", []):
        t = p.get("t", "?")
        if t == "empty" and not show_empty:
            continue
        tag = t
        if p.get("m") and p.get("invincible") is not True:
            tag += f"({p['m']})"
        if p.get("invincible") is True:
            tag += "(invincible)"
        if p.get("stun") and p['stun'] != 'none':
            tag += f"({p['stun']})"
        if p.get("off"):
            tag += "(off)"
        out.append(f"{p.get('x')}:{tag}")
    return " ".join(out)


def _status(ship: dict) -> str:
    st = ship.get("status") or {}
    repeated = {key for key in ("heat", "shard", "droneShift") if type(ship.get(key)) is int}
    return " ".join(f"{k}{v}" for k, v in st.items() if k not in repeated)


def _heat_timing(ship: dict, is_player: bool) -> str:
    """Native heat rule, separate from always-current movement warnings."""
    statuses = ship.get("status") or {}
    heat, trigger, damage = (ship.get(key) for key in ("heat", "heatTrigger", "overheatDamage"))
    if (type(heat) is int and type(trigger) is int and type(damage) is int
            and (heat != 0 or heat >= trigger)):
        turn = "YOUR" if is_player else "ENEMY"
        floor = ship.get("heatMin")
        reset = f"resets heat{max(0, floor)}" if type(floor) is int else "resets heat to native minimum"
        note = (f"heat: if >= {trigger} at {turn} turn end, overheat base {damage} direct hull damage "
                "(bypasses Temp Shield and Shield), " + reset)
        if statuses.get("perfectShield", 0) > 0:
            note += "; perfectShield can block"
        return note
    return ""


def _engine_stall_timing(ship: dict) -> str:
    statuses = ship.get("status") or {}
    stall = statuses.get("engineStall")
    if type(stall) is int and stall > 0:
        return "engineStall: blocks next nonzero move and spends 1 stall; evade may still be spent"
    return ""


def _resource_timing(ship: dict, is_player: bool) -> str:
    """Native timing notes, not a simulation of damage or a queued action.

    Ship.OnAfterTurn checks heat outside timeStop; AOverheat uses direct hull
    damage and resets heat. AMove consumes one engineStall on a nonzero move;
    spending evade is a separate earlier input operation.
    """
    return "; ".join(filter(None, (_heat_timing(ship, is_player), _engine_stall_timing(ship))))


def _heat_rule_proof(ship: dict, is_player: bool):
    """Only a fully known, currently inactive heat hazard may abbreviate.

    The heat amount remains on the fresh ship line. Unknown native minima,
    thresholds, damage or protection cannot establish a reusable definition.
    """
    heat, trigger, damage, floor = (ship.get(key) for key in
                                    ("heat", "heatTrigger", "overheatDamage", "heatMin"))
    statuses = ship.get("status") or {}
    protection = statuses.get("perfectShield", 0)
    if (not all(type(value) is int for value in (heat, trigger, damage, floor, protection))
            or trigger <= 0 or damage < 0 or protection < 0):
        return None, False
    return ("heat-rule-v1", is_player, trigger, damage, floor, protection > 0), heat < trigger


def _corrode_rule_proof(ship: dict, is_player: bool):
    statuses = ship.get("status") or {}
    amount, protection = statuses.get("corrode"), statuses.get("perfectShield", 0)
    if type(amount) is not int or amount <= 0 or type(protection) is not int or protection < 0:
        return None
    return ("corrode-rule-v1", is_player, protection > 0)


def _status_timing(ship: dict, is_player: bool) -> str:
    """Corrode's exact game status ID; timing belongs to the affected ship.

    Ship.OnAfterTurn queues ACorrodeDamage outside the timeStop condition.
    AAfterPlayerTurn calls it before midrow/enemy actions; AEnemyTurnAfter
    calls it after enemy intents and before environment actions. The tick
    uses DirectHullDamage; this annotation does not promise a damage result.
    """
    statuses = ship.get("status") or {}
    corrode = statuses.get("corrode")
    if type(corrode) is not int or corrode <= 0:
        return ""
    when = "YOUR turn end, before midrow/enemy" if is_player else "ENEMY turn end, after intents/before environment"
    note = f"corrode tick: {when}; bypasses normal shield"
    if statuses.get("perfectShield", 0) > 0:
        note += "; perfectShield can block"
    return note


def _lane_object_label(item: dict) -> str:
    """Keep raw native flags separate from type-aware action direction.

    StuffBase.fromPlayer defaults true, including some enemy-created objects;
    it does not establish ownership or spawn origin. IsFriendly/IsHostile are
    type-sensitive effect predicates, not a universal owner classification.
    """
    kind = item.get("k") or "midrow object"
    friendly, hostile = item.get("friendly") is True, item.get("hostile") is True
    if kind == "Asteroid" and not friendly and not hostile:
        label = "neutral Asteroid"
    elif kind == "SpaceMine" and item.get("bigMine") is True:
        label = "SpaceMineBig"
    else:
        label = kind
        if item.get("up") is True:
            label += "+"
    if type(item.get("fromPlayer")) is bool:
        label += " [fromPlayer=" + str(item['fromPlayer']).lower() + "]"
    if friendly:
        label += " [friendly=true]"
    if hostile:
        label += " [hostile=true]"
    if item.get("bubble") is True:
        label += " [bubble]"
    return label


def _cannon_lane_warning(ship: dict, midrow: list, *, inventory_known: bool = True) -> str:
    cannons = {
        part["x"] for part in ship.get("parts", [])
        if part.get("t") == "cannon" and not part.get("off") and type(part.get("x")) is int
    }
    occupied = sorted({
        (item["x"], _lane_object_label(item)) for item in midrow
        if type(item.get("x")) is int and item["x"] in cannons
    })
    if not occupied:
        return ""
    def lane(x, label):
        matches = [row for row in midrow if type(row.get('x')) is int and row['x'] == x]
        timing = (' [blocker may resolve first]' if inventory_known and len(matches) == 1
                  and matches[0].get('k') == 'Missile' else '')
        # Keep the danger visible when a moved cannon lines up with a mine
        # whose full destruction rule was already served on an earlier frame.
        if (inventory_known and len(matches) == 1 and matches[0].get('k') == 'SpaceMine'
                and type(matches[0].get('bigMine')) is bool):
            timing += ' [destroyer risks damage here]'
        if len(matches) > 1:
            timing += ' [ambiguous inventory; blocker timing unknown]'
        return f"x{x} {label}" + timing
    return "CANNON LANES NOW: " + "; ".join(lane(x, label) for x, label in occupied) + " (current geometry; normal ship-shot path)"


def _ship_line(label: str, ship: dict) -> str:
    xs = [p.get("x") for p in ship.get("parts", [])]
    span = f"x{min(xs)}..{max(xs)}" if xs else f"x{ship.get('x')}"
    s = (f"{label} {span} hull {ship.get('hull')}/{ship.get('hullMax')} "
         f"sh {ship.get('shield')}/{ship.get('shieldMax')}")
    if ship.get("tempShield"):
        s += f" +{ship['tempShield']}tmp"
    if ship.get("evade"):
        s += f" ev{ship['evade']}"
    if type(ship.get("shard")) is int:
        cap = ship['shardMax'] if type(ship.get("shardMax")) is int else '?'
        s += f" shards{ship['shard']}/{cap}"
    if type(ship.get("heat")) is int:
        trigger = ship['heatTrigger'] if type(ship.get("heatTrigger")) is int else '?'
        s += f" heat{ship['heat']}/{trigger}"
        if type(ship.get("heatMin")) is int and ship['heatMin'] != 0:
            s += f" min{ship['heatMin']}"
    if type(ship.get('droneShift')) is int:
        s += f" droneShift={ship['droneShift']}"
    stat = _status(ship)
    if stat:
        s += f" | {stat}"
    return s


def _intent(i: dict, *, include_geometry: bool = True) -> str:
    k = i.get("k", "?")
    tx = i.get("tx")
    if k == "attack":
        s = f"cannon {i.get('dmg')}dmg" + (f" x{i['hits']}hits" if i.get("hits") else "")
        if i.get("dmgRaw"):
            s += "(base)"
        if i.get("st"):
            s += f"+{i['st']}{i.get('n', '')}"
        s += f"->x{tx}"
        if _card_on_hit_visible(i):
            s += " [adds a card on hit]"
        # The midrow acts before enemy intents. A current missile overlap is
        # not a next-turn block prediction; report ship geometry only.
        if include_geometry:
            s += f" ({i.get('hit')}; current geometry)"
        return s
    if k in _LAUNCH_KEYS:
        return "launch unknown object"
    if k == "status":
        who = "self" if i.get("self") else "you"
        return f"{i.get('st')}+{i.get('n')}->{who}"
    if k in _MYSTERY_KEYS:
        return "Mystery (?)"
    if k == "Escape":
        return "escape"
    if k == "ChuggaChugga":
        return "chugga chugga choo choo!"
    if k == "unavailable":
        return "[intent unavailable]"
    if k == "giveCard":
        return "gives you a card"
    return k


def _midrow(m: dict) -> str:
    """Economical inventory label; complete producer data stays in history."""
    if not isinstance(m, dict):
        return json.dumps(m, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    s = f"x{m.get('x')} {m.get('k')}"
    if m.get('k') == 'SpaceMine' and m.get('bigMine') is True:
        s += 'Big'
    if m.get("mt"):
        s += f" {m['mt']} {m.get('dmg')}dmg"
    if m.get("up"):
        s += "+"
    if m.get("bubble"):
        s += " [bubble]"
    if m.get("k") in ("Missile",) or m.get("hostile") or m.get("dmg"):
        target = "you" if m.get("toPlayer") is True else "enemy" if m.get("toPlayer") is False else "unknown"
        s += f"->{target}"
        if m.get('seeking') is True:
            aim = (f"x{m['impactX']} {m['impactHit']}"
                   if type(m.get('impactX')) is int and type(m.get('impactHit')) is str
                   else 'unknown')
            s += f" [seeking; current aim {aim}]"
        elif m.get("hit"):
            s += f" ({m['hit']})"
        # Native 1.2.9 Shaker applies one drawLessNextTurn on contact.
        # Seeking can change the impact column. It is not a Punch displacement.
        if m.get("k") == "Missile" and m.get("mt") == "shaker":
            if m.get("toPlayer") is True:
                s += " [on hit: 1 Shaken even through shields, draw 1 fewer card next turn]"
            else:
                s += " [on hit: 1 Shaken]"
        elif type(m.get('pushOnHit')) is int and m['pushOnHit']:
            push = m['pushOnHit']
            s += f" [pushes {'R' if push > 0 else 'L'}{abs(push)} on hit]"
    return s


def _midrow_history(mid: list) -> tuple:
    """Immutable complete rows, with a canonical order only for unique x.

    Ambiguous/invalid columns retain producer order and cannot authorize an
    unchanged marker or delta. History contains JSON strings rather than
    aliases to mutable producer dictionaries.
    """
    unique = all(isinstance(row, dict) and type(row.get("x")) is int for row in mid)
    unique = unique and len({row["x"] for row in mid}) == len(mid)
    ordered = sorted(mid, key=lambda row: row["x"]) if unique else mid
    fingerprint = json.dumps(ordered, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    rows = tuple((row["x"], json.dumps(row, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":"))) for row in ordered) if unique else None
    return "midrow-v1", fingerprint, rows


_MIDROW_ROW_LIMIT = 2048
_MIDROW_DISPLAY_LIMIT = 8192


def _midrow_json(value):
    """Canonical JSON, including the difference between false/0 and absent."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _midrow_complete(row, *, columns=None):
    """One complete row/template, without repeating x or k in its JSON tail.

    Plain native class identifiers are unquoted; unusual class strings retain
    their exact JSON representation. Every other field, including explicit
    false values and unknown future metadata, stays in the JSON tail.
    """
    if type(row) is not dict:
        return _midrow_json(row)
    kind = row.get('k')
    native_name = (type(kind) is str and kind and
                   (kind[0].isalpha() or kind[0] == '_') and
                   all(c.isalnum() or c == '_' for c in kind))
    if type(row.get('x')) is not int or type(kind) is not str:
        return _midrow_json(row)
    label = kind if native_name else _midrow_json(kind)
    where = 'x' + str(row['x']) if columns is None else 'x[' + _midrow_columns(columns) + ']'
    tail = {key: value for key, value in row.items() if key not in ('x', 'k')}
    return where + ' ' + label + (' ' + _midrow_json(tail) if tail else '')


def _midrow_columns(columns):
    """Encode exact sorted columns; holes never become part of a range."""
    result, start, end = [], None, None
    for column in sorted(columns):
        if start is None:
            start = end = column
        elif column == end + 1:
            end = column
        else:
            result.append(str(start) if start == end else f'{start}..{end}')
            start = end = column
    if start is not None:
        result.append(str(start) if start == end else f'{start}..{end}')
    return ','.join(result)


def _midrow_full(rows, fingerprint):
    """Shortest complete inventory grammar, or an explicit bounded diagnostic.

    Group templates compare ALL non-x fields. The short label used by older
    releases is used only for an explicitly incomplete metadata diagnostic.
    """
    if not rows:
        return 'MIDROW: none', True
    complete_rows = [_midrow_complete(row) for row in rows]
    if any(len(text) > _MIDROW_ROW_LIMIT for text in complete_rows):
        legacy = 'MIDROW: ' + ' · '.join(_midrow(row) for row in rows)
        if len(legacy) > _MIDROW_DISPLAY_LIMIT:
            legacy = f'MIDROW: {len(rows)} objects [inventory labels exceed display budget]'
        return legacy + ' [incomplete: oversized row metadata; raw metadata not shown]', False
    flat = 'MIDROW: ' + ' · '.join(complete_rows)
    choices = [flat]
    if fingerprint[2] is not None:
        def grouped_inventory(values):
            groups = {}
            for row in values:
                key = _midrow_json({name: value for name, value in row.items() if name != 'x'})
                groups.setdefault(key, []).append(row)
            grouped = []
            for group in sorted(groups.values(), key=lambda value: value[0]['x']):
                grouped.append(_midrow_complete(group[0],
                    columns=[row['x'] for row in group] if len(group) > 1 else None))
            return ' · '.join(grouped)
        choices.append('MIDROW: ' + grouped_inventory(rows))
        # Shared metadata is explicit once, rather than repeated on every
        # heterogeneous drone. Intersection (not a majority/default guess)
        # preserves absence, explicit false and every exceptional field.
        common_keys = set(rows[0]) - {'x', 'k'}
        for row in rows[1:]:
            common_keys.intersection_update(row)
        common = {key: rows[0][key] for key in common_keys
                  if all(_midrow_json(row[key]) == _midrow_json(rows[0][key]) for row in rows)}
        if common:
            stripped = [{key: value for key, value in row.items() if key not in common} for row in rows]
            common_prefix = 'MIDROW: COMMON ' + _midrow_json(common) + ' | '
            choices.append(common_prefix + ' · '.join(_midrow_complete(row) for row in stripped))
            choices.append(common_prefix + grouped_inventory(stripped))
    best = min(choices, key=len)
    if len(best) > _MIDROW_DISPLAY_LIMIT:
        legacy = 'MIDROW: ' + ' · '.join(_midrow(row) for row in rows)
        if len(legacy) > _MIDROW_DISPLAY_LIMIT:
            legacy = f'MIDROW: {len(rows)} objects [inventory labels exceed display budget]'
        return legacy + ' [incomplete: inventory metadata exceeds display budget; raw metadata not shown]', False
    return best, True


def _midrow_shift_reconstruct(before, offset, exceptions):
    """Apply one display plan to detached full rows; never touches the game."""
    result = {}
    for x, encoded in before.items():
        row = json.loads(encoded)
        row['x'] = x + offset
        result[x + offset] = _midrow_json(row)
    for operation, x, encoded in exceptions:
        if operation == '~':
            if x not in result:
                return None
            result[x] = encoded
        elif operation == 'p':
            if x not in result:
                return None
            patch = json.loads(encoded)
            assigned, removed = patch['set'], patch['unset']
            if ('x' in assigned or 'x' in removed or len(set(removed)) != len(removed)
                    or set(assigned).intersection(removed)):
                return None
            row = json.loads(result[x])
            if any(key not in row for key in removed):
                return None
            for key in removed:
                del row[key]
            row.update(assigned)
            result[x] = _midrow_json(row)
        else:
            return None
    return result


def _midrow_shift_exception_text(operation, x, encoded):
    if operation == 'p':
        patch = json.loads(encoded)
        pieces = []
        if patch['set']:
            pieces.append('SET x' + str(x) + ' ' + _midrow_json(patch['set']))
        if patch['unset']:
            pieces.append('UNSET x' + str(x) + ' ' + _midrow_json(patch['unset']))
        return '; '.join(pieces)
    return operation + _midrow_complete(json.loads(encoded))


def _midrow_shift_plans(before, after):
    """Use a view offset only for a uniform translation of the whole layout.

    Occupied columns, in order, must all agree under one nonzero offset.
    Current hit/aim geometry can change. Preserve all other metadata exactly,
    including ownership, direction, class, flags and future fields.
    """
    if len(before) < 2 or len(before) != len(after):
        return []
    offset = min(after) - min(before)
    if not offset or any(x + offset not in after for x in before):
        return []
    translated = _midrow_shift_reconstruct(before, offset, ())
    changed = sorted(x for x in after if translated[x] != after[x])
    if len(changed) > 16:
        return []
    exceptions = []
    for x in changed:
        prior, current = json.loads(translated[x]), json.loads(after[x])
        assigned = {key: current[key] for key in current
                    if key not in prior or _midrow_json(prior[key]) != _midrow_json(current[key])}
        removed = sorted(prior.keys() - current.keys())
        if (assigned.keys() | set(removed)) - {'hit', 'impactX', 'impactHit'}:
            return []
        patch = ('p', x, _midrow_json({'set': assigned, 'unset': removed}))
        replacement = ('~', x, after[x])
        exceptions.append(min((patch, replacement), key=lambda op: len(_midrow_shift_exception_text(*op))))
    # Verify the exact resulting rows, with canonical JSON distinguishing
    # false from zero and missing fields from explicit nulls.
    if _midrow_shift_reconstruct(before, offset, exceptions) != after:
        return []
    return [(offset, tuple(exceptions))]


def _midrow_delta(previous, current: tuple, baseline_seq, full_line: str) -> str | None:
    if (type(baseline_seq) is not int or type(previous) is not tuple
            or len(previous) != 3 or previous[0] != "midrow-v1"
            or previous[2] is None or current[2] is None):
        return None
    before, after = dict(previous[2]), dict(current[2])
    changed = sorted(x for x in before.keys() | after.keys() if before.get(x) != after.get(x))
    candidates = []
    if 0 < len(changed) <= 5:
        changes = []
        for x in changed:
            old, new = before.get(x), after.get(x)
            if old is None:
                changes.append("+" + _midrow_complete(json.loads(new)))
            elif new is None:
                changes.append("-" + _midrow_complete(json.loads(old)))
            else:
                old_row, new_row = json.loads(old), json.loads(new)
                if any(not (type(key) is str and key and
                            all(c.isalnum() or c == '_' for c in key))
                       for key in old_row.keys() | new_row.keys()):
                    changes.append('~' + _midrow_complete(new_row))
                    continue
                fields = []
                for key in sorted(old_row.keys() | new_row.keys()):
                    old_value = _midrow_json(old_row[key]) if key in old_row else "<absent>"
                    new_value = _midrow_json(new_row[key]) if key in new_row else "<absent>"
                    if old_value != new_value:
                        fields.append(f"{key}:{old_value}→{new_value}")
                changes.append("~x" + str(x) + " {" + ",".join(fields) + "}")
        candidates.append(f"MIDROW DELTA from seq {baseline_seq} ({len(before)}→{len(after)}): "
                          + "; ".join(changes))
    for offset, exceptions in _midrow_shift_plans(before, after):
        suffix = []
        for operation, x, encoded in exceptions:
            suffix.append(_midrow_shift_exception_text(operation, x, encoded))
        line = f"MIDROW SHIFT VIEW from seq {baseline_seq} ({len(before)}→{len(after)}): x+={offset}"
        if suffix:
            line += "; " + "; ".join(suffix)
        candidates.append(line)
    eligible = [line for line in candidates if len(line) <= 2048 and len(line) < len(full_line)]
    return min(eligible, key=len) if eligible else None


def _current_attack_path(intent: dict, midrow: list | None) -> str:
    """Describe one exported ray path on this board, never an intent outcome.

    blk is the producer's ray-blocker observation; hit describes the ship part
    underneath it. Inventory is used only to enrich a matching blocker. A
    disagreement or unavailable inventory remains explicit rather than being
    converted into a confident clear lane or an invented owner.
    """
    tx = intent.get("tx")
    hit = intent.get("hit")
    target = hit if isinstance(hit, str) and hit else "unknown"
    matches = [row for row in midrow or [] if isinstance(row, dict)
               and type(tx) is int and type(row.get("x")) is int and row["x"] == tx]
    blocker = intent.get("blk")
    if isinstance(blocker, str) and blocker:
        if len(matches) == 1 and matches[0].get("k") == blocker:
            label = _lane_object_label(matches[0])
            if blocker != "Asteroid" and type(matches[0].get("fromPlayer")) is not bool:
                label += " [fromPlayer unknown]"
            path = f"blocker {label}@x{tx}"
            if blocker == "Missile":
                path += " [blocker may resolve first]"
        else:
            reason = ("inventory unavailable" if midrow is None else "inventory mismatch"
                      if len(matches) <= 1 else "ambiguous inventory")
            path = f"blocker {blocker}@x{tx} ({reason}; fromPlayer/bubble/upgrade unknown)"
        return f"[current path: {path}; underlying {target}]"
    if "blk" in intent:
        path = "blocker unknown (invalid producer field)"
    elif matches:
        path = "blocker unknown (inventory/intent mismatch)"
    elif midrow is None or type(tx) is not int:
        path = "blocker unknown (inventory/column unavailable)"
    else:
        return f"[current path: clear→{target}]"
    return f"[current path: {path}; underlying {target}]"


# Native 1.2.9 Deck keys from the visible card face. Colour alone is
# ambiguous (Riggs and evilriggs even share a palette). Always keep the
# readable name. The optional swatch is a mnemonic, not a targeting key.
_DECK_NAMES = {
    'dizzy': 'Dizzy', 'peri': 'Peri', 'riggs': 'Riggs', 'goat': 'Isaac',
    'eunice': 'Drake', 'hacker': 'Max', 'shard': 'Books',
    'colorless': 'colorless', 'corrupted': 'corrupted', 'trash': 'trash',
    'catartifact': 'CAT artifact', 'evilriggs': 'Riggs?', 'dracula': 'Dracula',
    'soggins': 'Soggins', 'tooth': 'tooth', 'sasha': 'Sasha', 'test': 'test',
    'ephemeral': 'ephemeral', 'ares': 'Ares', 'jupiter': 'Jupiter',
    'pink': 'pink', 'orange': 'orange',
}
_DECK_SWATCHES = {'peri': '🟪', 'dizzy': '🟦', 'riggs': '🟧', 'goat': '🟩',
                  'eunice': '🟥', 'hacker': '🔷', 'shard': '🟨'}


def card_deck_cue(key, *, swatch=True):
    if type(key) is not str or key not in _DECK_NAMES:
        return ''
    name = _DECK_NAMES[key]
    return ' ' + name + (' ' + _DECK_SWATCHES[key] if swatch and key in _DECK_SWATCHES else '')


def radio_control_cue(card: dict) -> str:
    """A rendered Radio Control face, including a retained or abbreviated one."""
    deck = card.get('_visible_card_deck') if 'key' in card else card.get('card_deck')
    if (card.get('radio_control') is not True or deck != 'goat'
            or card.get('effects_source') != 'rendered' or card.get('effects_error') != 'description_only'
            or card.get('effects_complete') is not False or 'effects' in card
            or 'owner_missing' in card or card.get('desc_truncated')
            or card.get('up') not in (None, 'A', 'B')):
        return ''
    desc = card.get('desc', card.get('details'))
    if not isinstance(desc, str) or not desc.strip():
        return ''
    return ' [Enemy drones and missiles act now too]'


def is_exhaustible_fumes(card: dict) -> bool:
    """The displayed zero-cost, temporary, exhaust-on-play Fumes face only."""
    # Several different cards share this empty action list. The bridge supplies
    # the visible deck only for a unique matching face in this frame.
    return (card.get('key') == 'TrashFumes' and card.get('_visible_card_deck') == 'trash'
            and type(card.get('id')) is int and -(1 << 31) <= card['id'] < (1 << 31)
            and type(card.get('cost')) is int and card['cost'] == 0
            and card.get('f') == 'ET' and 'up' not in card
            and card.get('effects_source') == 'rendered' and card.get('effects_complete') is True
            and card.get('effects') == ['no card actions']
            and not any(field in card for field in
                        ('desc', 'desc_truncated', 'owner_missing', 'effects_error', 'spawns', 'catches')))


def _card(c: dict, *, include_rules: bool = True) -> str:
    s = c.get("name") or c.get("key")
    if "id" in c:
        s = f"#{c['id']} " + s
    if c.get("up"):
        s += f" {c['up']}"
    cost = c.get("cost")
    s += f" [{'?' if cost is None else cost}]"
    if c.get("f"):
        s += " " + ",".join(FLAG_NAMES.get(ch, ch) for ch in c["f"])
    if c.get("flippable") or c.get("floppable"):
        s += " flip=" + ("flipped" if c.get("flipped") else "base")
    s += card_deck_cue(c.get('_visible_card_deck'), swatch=include_rules)
    # Include the gate on every observation, even with an elided rule or
    # stale description. Keeping full == short prevents identity elision.
    if "owner_missing" in c:
        owner = c["owner_missing"]
        if owner not in ("CAT", "owner"):
            return s + " [owner status unknown, effects unavailable]"
        return s + f" [{owner} missing. Play to restore {owner}. No normal card actions.]"
    # Exhaustion is a consequence of playing the card, even with zero action
    # icons. Preserve the cost and flags and keep this on abbreviated hands.
    if is_exhaustible_fumes(c):
        return s + " {exhausts on play}"
    # Keep this beside the retained card even when its full text is elided.
    s += radio_control_cue(c)
    if not include_rules:
        return s
    if c.get("desc"):
        s += f' "{c["desc"]}"'
        if c.get("desc_truncated") is True:
            s += " [description truncated]"
    # These are captured from this rendered card's evaluated action list, not
    # reconstructed from its name. Preserve action order and explicit unknowns.
    if "effects" in c:
        effects = c["effects"]
        if (isinstance(effects, list) and len(effects) <= 64
                and all(isinstance(effect, str) and effect and len(effect) <= 1024
                        for effect in effects)):
            s += " {" + (" > ".join(effects) if effects else "no action icons") + "}"
            if c.get("effects_complete") is not True:
                s += " [effects incomplete]"
        else:
            s += " [effects unavailable]"
    elif c.get("effects_error"):
        s += (" [description only]" if c.get("effects_error") == "description_only"
              and c.get("desc") else " [effects unavailable]")
    return s


def render_rule_definitions(rules, prev_sections=None):
    """Optional native public descriptions and a detached display-history plan.

    Unknown/malformed descriptions never authorize input and never prime an
    elision claim. Known status definitions persist in this caller's history
    after a status leaves the board, so its later return need not repeat it.
    Passing no history (including full=true at the controller) restores rules.
    """
    if rules is None:
        return [], {}
    if type(rules) is not dict or rules.get('unavailable'):
        return ['RULES unavailable (optional descriptions)'], {}
    lines, history = [], {}
    prior = prev_sections if type(prev_sections) is dict else {}

    def row(value):
        if (type(value) is not dict or type(value.get('key')) is not str
                or not 0 < len(value['key']) <= 128 or type(value.get('known')) is not bool):
            return None
        for field, maximum in (('name', 256), ('desc', 2048), ('reason', 128)):
            if field in value and (type(value[field]) is not str or len(value[field]) > maximum):
                return None
        if value['known'] and not value.get('desc'):
            return None
        # Store only validated descriptive fields; arbitrary optional payloads
        # and action-authority-shaped keys have no bearing on this consumer.
        return {key: value[key] for key in ('key', 'known', 'name', 'desc', 'reason') if key in value}

    def label(value):
        name, key = value.get('name'), value['key']
        title = f'{name} [{key}]' if name and name != key else key
        if value['known']:
            extra = (' A sole card triggers no edge move.' if key in ('TideRunner', 'autopilot') else '')
            if key == 'DronePiercer':
                extra = ' Drone lines show base attacks. Piercing ignores armor and shields.'
            if key == 'Piercer':
                extra = ' Your first shot uses Piercer even if it misses. HAND can omit this bonus.'
            return title + ': ' + value['desc'] + extra
        return title + ': rule unavailable (' + value.get('reason', 'unsupported') + ')'

    def fingerprint(value):
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))

    ship = row(rules.get('ship'))
    if ship is not None:
        stamp = fingerprint(ship)
        history['rules.ship'] = stamp
        if not ship['known'] or prior.get('rules.ship') != stamp:
            lines.append('SHIP RULE: ' + label(ship))
    elif 'ship' in rules:
        lines.append('SHIP RULE unavailable (malformed optional metadata)')

    artifacts = rules.get('artifacts')
    if type(artifacts) is list and len(artifacts) <= 96:
        rows = [row(value) for value in artifacts]
        if all(value is not None for value in rows) and len({value['key'] for value in rows}) == len(rows):
            rows.sort(key=lambda value: value['key'])
            stamp = fingerprint(rows)
            history['rules.artifacts'] = stamp
            if prior.get('rules.artifacts') != stamp or any(not value['known'] for value in rows):
                lines.append('ARTIFACT RULES: ' + (' · '.join(label(value) for value in rows) or 'none'))
                # A short glossary alongside the difficulty rules. The parts
                # row shows the current traits. Do not predict damage here.
                if any(value['key'] == 'HARDMODE' and value['known'] for value in rows):
                    lines.append('PART TRAITS per hit: weak +1, brittle doubles damage, armor -1. Piercing ignores armor and shields. Check current parts.')
        else:
            lines.append('ARTIFACT RULES unavailable (malformed optional metadata)')
    elif artifacts is not None:
        lines.append('ARTIFACT RULES unavailable (malformed optional metadata)')

    statuses = rules.get('statuses')
    if type(statuses) is list and len(statuses) <= 128:
        rows = [row(value) for value in statuses]
        if all(value is not None for value in rows) and len({value['key'] for value in rows}) == len(rows):
            # An immutable bounded cumulative baseline; no caller dictionary is
            # mutated while preparing an unserved receipt.
            previous = prior.get('rules.statuses', ())
            known = dict(previous) if (type(previous) is tuple and len(previous) <= 128
                and all(type(v) is tuple and len(v) == 2 and all(type(s) is str for s in v) for v in previous)) else {}
            changed = []
            for value in sorted(rows, key=lambda value: value['key']):
                key, stamp = value['key'], fingerprint(value)
                if not value['known'] or known.get(key) != stamp:
                    changed.append(label(value))
                if value['known']:
                    known[key] = stamp
                else:
                    known.pop(key, None)
            history['rules.statuses'] = tuple(sorted(known.items())[-128:])
            if changed:
                lines.append('STATUS RULES (N=status amount; heatTrigger/shardMax per ship): ' + ' · '.join(changed))
        else:
            lines.append('STATUS RULES unavailable (malformed optional metadata)')
    elif statuses is not None:
        lines.append('STATUS RULES unavailable (malformed optional metadata)')
    midrow_rules = rules.get('midrow')
    if type(midrow_rules) is list and len(midrow_rules) <= 64:
        rows = [row(value) for value in midrow_rules]
        if all(value is not None for value in rows) and len({value['key'] for value in rows}) == len(rows):
            previous = prior.get('rules.midrow', ())
            known = dict(previous) if (type(previous) is tuple and len(previous) <= 128
                and all(type(v) is tuple and len(v) == 2 and all(type(s) is str for s in v) for v in previous)) else {}
            changed = []
            for value in sorted(rows, key=lambda value: value['key']):
                key, stamp = value['key'], fingerprint(value)
                if not value['known'] or known.get(key) != stamp:
                    changed.append(label(value))
                if value['known']:
                    known[key] = stamp
                else:
                    known.pop(key, None)
            history['rules.midrow'] = tuple(sorted(known.items())[-128:])
            if changed:
                lines.append('MIDROW RULES: ' + ' · '.join(changed))
        else:
            lines.append('MIDROW RULES unavailable (malformed optional metadata)')
    elif midrow_rules is not None:
        lines.append('MIDROW RULES unavailable (malformed optional metadata)')
    if rules.get('truncated'):
        lines.append('RULES incomplete (bounded public metadata)')
    return lines, history


@lru_cache(maxsize=1)
def _tactical_module():
    path = Path(__file__).with_name('midrow_tactics.py')
    spec = importlib.util.spec_from_file_location('_cobalt_midrow_tactics', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tactical_renderer():
    return _tactical_module().render_midrow_info


def _tactical_lines(st):
    missiles = [_midrow(row) for row in st.get('midrow') or []
                if type(row) is dict and row.get('k') == 'Missile']
    lines = []
    if missiles:
        text = 'MISSILES NOW: ' + '; '.join(missiles)
        lines.append(text if len(text) <= 4096 else
                     f'MISSILES NOW: {len(missiles)} [current descriptions incomplete: display budget]')
    if st.get('midrow_info') is None and not any(type(card) is dict and 'catches' in card
                                               for card in st.get('hand') or []):
        return lines
    try:
        return lines + _tactical_renderer()(st.get('midrow_info'), st.get('midrow') or [],
                                            st.get('hand') or [], st.get('player'))
    except Exception:
        return lines + ['MIDROW/DEPLOY descriptions unavailable (optional consumer)']


def render(st: dict | None, now_ms: int | None = None, max_age_s: float = 120.0,
           *, seen_cards: dict | None = None, prev_sections: dict | None = None,
           prev_seq: int | None = None, include_history: bool = False,
           include_rules: bool = True) -> str | dict:
    """Render current data, optionally eliding exactly matched prior rules.

    The default is the original full string. ``include_history`` returns a
    detached ``{text, cards, sections}`` plan for transactional caller history;
    it never mutates the input state or the supplied previous dictionaries.
    The caller, not this renderer, must establish combat/receipt continuity.
    ``prev_seq`` names that caller's last served receipt for midrow deltas.
    Unique midrow columns render in canonical x order; duplicate columns
    always print in full. Complete producer fields remain in immutable history
    even when an economical inventory label does not display their metadata.
    """
    if not st:
        text = "STATE: none (no state.json yet — mod not loaded or no combat this session)"
        return dict(text=text, cards={}, sections={}) if include_history else text
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    age = (now_ms - int(st.get("ms", now_ms))) / 1000.0
    head = f"STATE seq {st.get('seq')} {st.get('phase')}"
    if st.get("result"):
        head += f" ({st['result']})"
    head += f" · T{st.get('turn')} · energy {st.get('energy')} · age {age:.0f}s"
    if age > max_age_s:
        head += " · STALE"
    lines = [head]
    card_history, section_history = {}, {}

    def section(key, text, unchanged, *, fingerprint=None):
        comparison = text if fingerprint is None else fingerprint
        section_history[key] = comparison
        return unchanged if prev_sections is not None and prev_sections.get(key) == comparison else text

    def definition(key, text, proof, *, may_elide=True):
        """A caller-certified, committed baseline may omit exact known prose.

        Resource values are freshly rendered independently. Definitions without
        complete native rule data stay full and cannot prime later omission.
        """
        if not text:
            # A known inactive resource need not repeat its rule when it
            # returns later. Retain only an already-served, exactly matching
            # definition; initial zero values never manufacture a baseline.
            prior = prev_sections.get(key) if prev_sections is not None else None
            if (proof is not None and type(prior) is tuple and len(prior) == 3
                    and prior[0] == "definition-v1" and prior[2] == proof):
                section_history[key] = prior
            return ""
        if proof is None:
            return text
        fingerprint = ("definition-v1", text, proof)
        section_history[key] = fingerprint
        return ("" if may_elide and prev_sections is not None
                and prev_sections.get(key) == fingerprint else text)

    def timing_notes(ship, is_player):
        owner = "player" if is_player else "enemy"
        corrode = definition(owner + ".corrode_rule", _status_timing(ship, is_player),
                             _corrode_rule_proof(ship, is_player))
        heat_proof, safe = _heat_rule_proof(ship, is_player)
        heat = definition(owner + ".heat_rule", _heat_timing(ship, is_player), heat_proof,
                          may_elide=safe)
        # Engine stall is a current movement hazard, not a heat definition.
        resource = "; ".join(filter(None, (heat, _engine_stall_timing(ship))))
        return [note for note in (corrode, resource) if note]

    errs = [f"{k[4:]}: {v}" for k, v in st.items() if k.startswith("err_")]
    if errs:
        lines.append("EXPORT ERRORS: " + "; ".join(errs))

    if include_rules:
        rule_lines, rule_history = render_rule_definitions(_public_launch_rules(st), prev_sections)
        lines.extend(rule_lines)
        section_history.update(rule_history)

    portrait = st.get('_visible_computer_tooltip')
    if (type(portrait) is str and 0 < len(portrait) <= 512 and portrait.strip()
            and portrait.isprintable()):
        hint = section('computer.tooltip', "PORTRAIT TOOLTIP " + portrait, "")
        if hint:
            lines.append(hint)

    def parts_line(key, ship):
        # List only explicitly empty columns. Ship bounds alone do not show
        # whether a shot through a gap will reach a part.
        holes = [p["x"] for p in ship.get("parts", [])
                 if p.get("t") == "empty" and type(p.get("x")) is int]
        gaps = " | empty x[" + _midrow_columns(holes) + "]" if holes else ""
        return section(key, "  parts " + _parts(ship) + gaps, "  parts unchanged" + gaps)

    me, en = st.get("player"), st.get("enemy")
    mid = st.get("midrow") or []
    if me:
        you = _ship_line("YOU", me)
        wheel = st.get('_visible_flywheel')
        if type(wheel) is int and 0 <= wheel < 10:
            you += f" | Flywheel counter {wheel}"
        regen = st.get('_visible_regenerator')
        if type(regen) is int and 0 <= regen < 3:
            you += f" | Regenerator counter {regen}/3"
        generator = st.get('_visible_overclocked_generator')
        if type(generator) is int and 0 <= generator < 3:
            you += f" | Overclocked Generator counter {generator}/3"
        crosslink = st.get('_visible_crosslink')
        if type(crosslink) is int and 0 <= crosslink < 5:
            you += f" | Crosslink counter {crosslink}/5"
        distiller = st.get('_visible_heat_distiller')
        if type(distiller) is int and 0 <= distiller < 3:
            you += f" | Heat Distiller counter {distiller}/3"
        overcharger = st.get('_visible_overcharger')
        if type(overcharger) is int and 0 <= overcharger < 4:
            you += f" | Overcharger counter {overcharger}/4"
        drum = st.get('_visible_dakka_drum')
        if type(drum) is int and 0 <= drum < 5:
            you += f" | Dakka Drum counter {drum}/5"
        engines = st.get('_visible_dirty_engines')
        if type(engines) is int and 0 <= engines < 2:
            you += f" | Dirty Engines counter {engines}/2"
        if warning := _cannon_lane_warning(me, mid, inventory_known='err_midrow' not in st):
            you += " | " + warning
        for timing in timing_notes(me, is_player=True):
            you += " | " + timing
        lines.append(you)
        lines.append(parts_line("player.parts", me))
    if en:
        enemy = _ship_line(f"ENEMY {en.get('name', '')}".rstrip(), en)
        for timing in timing_notes(en, is_player=False):
            enemy += " | " + timing
        lines.append(enemy)
        lines.append(parts_line("enemy.parts", en))
        intents = []
        for i, p in enumerate(en.get("parts", [])):
            if not p.get("i"):
                continue
            intent = p["i"]
            attack = intent.get("k") == "attack"
            # The complete path annotation below repeats this exact target.
            # Missing/malformed producer hits keep their original diagnostic.
            known_hit = (type(intent.get("hit")) is str and bool(intent["hit"])
                         and intent["hit"] not in ("unknown", "?")
                         and "\n" not in intent["hit"])
            text = f"part{i}:{p.get('t')}@x{p.get('x')} " + _intent(
                intent, include_geometry=not (attack and known_hit))
            if attack:
                inventory = mid if isinstance(st.get("midrow"), list) and "err_midrow" not in st else None
                text += " " + _current_attack_path(intent, inventory)
            intents.append(text)
        if any(p.get("i", {}).get("k") == "attack" for p in en.get("parts", [])):
            scope = "STALE exported board" if age > max_age_s else "current exported board only"
            scope_text = f"PATH SCOPE: {scope}; midrow acts before intents; blocker survival not predicted"
            scope_proof = ("path-scope-v1", scope) if not errs and isinstance(st.get("midrow"), list) else None
            if text := definition("path.scope", scope_text, scope_proof):
                lines.append(text)
        lines.append("ENEMY intents: " + (", ".join(intents) if intents else "none"))

    # Match the public breakable tooltip only while the parts row can show it.
    # Projection writes PStunMod to stun. Damage modifiers use m.
    if any(p.get("stun") == "breakable" and p.get("t") != "empty" and p.get("invincible") is not True
           for ship in (me, en) if ship for p in ship.get("parts", [])):
        hint = section("parts.breakable", "BREAKABLE: A hit empties the part and cancels its intents.", "")
        if hint:
            lines.append(hint)

    # Compare all producer fields, not only the current label. For example,
    # raw flags, effect predicates and action direction can change without changing an
    # asteroid/drone's short label. Keep the current cannon warning above and
    # enemy intents full even when this inventory is unchanged: ship movement
    # can change their tactical meaning without changing any midrow object.
    mid_fingerprint = _midrow_history(mid)
    prior_mid = prev_sections.get("midrow") if prev_sections is not None else None
    prior_mid_complete = (prev_sections is not None and prev_sections.get('midrow.complete') is True)
    ordered_mid = [json.loads(row) for _, row in mid_fingerprint[2]] if mid_fingerprint[2] is not None else mid
    mid_line, mid_complete = _midrow_full(ordered_mid, mid_fingerprint)
    section_history["midrow"] = mid_fingerprint
    section_history['midrow.complete'] = mid_complete
    if prior_mid == mid_fingerprint and mid_fingerprint[2] is not None and mid_complete and prior_mid_complete:
        mid_display = f"MIDROW unchanged ({len(mid)} {'object' if len(mid) == 1 else 'objects'})"
    else:
        mid_display = (_midrow_delta(prior_mid, mid_fingerprint, prev_seq, mid_line)
                       if mid_complete and prior_mid_complete else None) or mid_line
    if mid or (prior_mid is not None and prior_mid != mid_fingerprint):
        # Preserve the original omission for an already empty midrow, but
        # explicitly announce removal of the final object on a compact frame.
        lines.append(mid_display)
    shift_hint = ("SHIFT VIEW compares layouts. Individual movement is unverified."
                  if mid_display.startswith("MIDROW SHIFT VIEW ") else "")
    if hint := definition("midrow.shift_layout", shift_hint, "whole-layout-v1"):
        lines.append(hint)

    tactical = _tactical_lines(st)
    if tactical:
        # Keep current launch collisions and Catch targets beside the hand.
        # Unchanged deploy detail can still abbreviate independently.
        lines.extend(line for line in tactical if line.startswith(('CATCH', 'COLLISION')))
        tactical = [line for line in tactical if not line.startswith(('CATCH', 'COLLISION'))]
    if tactical:
        text = '\n'.join(tactical)
        if 'unavailable' in text or 'incomplete' in text or 'unknown' in text:
            lines.extend(tactical)
        else:
            heading = ('MISSILES' if len(tactical) == 1 and text.startswith('MISSILES NOW:')
                       else 'MIDROW/DEPLOY' if any(line.startswith('DEPLOY') for line in tactical)
                       else 'MIDROW EFFECTS')
            lines.append(section('midrow.tactics', text, heading + ' current details unchanged'))

    hand = st.get("hand")
    if hand is not None:
        cards, unchanged_ids, full_ids = [], [], []
        # Even a ten-card hand keeps names and upgrades next to live IDs.
        # Missing/duplicate identities can be rendered for diagnostics, but
        # never authorize rule elision under a guessed identity.
        ids = [c.get('id') for c in hand]
        unique_ids = {value for value in ids if type(value) is int and ids.count(value) == 1}
        for card in hand:
            full_card, short_card = _card(card), _card(card, include_rules=False)
            card_id = card.get('id')
            if type(card_id) is int and card_id in unique_ids:
                card_history[card_id] = full_card
            # Unknown/incomplete effects remain visible in every frame. A
            # rendered description-only card still has an explicit known rule.
            known = ('owner_missing' not in card and card.get('desc_truncated') is not True and
                     (not card.get('effects_error') or
                      (card.get('effects_error') == 'description_only' and bool(card.get('desc')))))
            if 'effects' in card:
                effects = card['effects']
                known = (known and card.get('effects_complete') is True
                         and isinstance(effects, list) and len(effects) <= 64
                         and all(isinstance(effect, str) and effect and len(effect) <= 1024
                                 and 'unknown(' not in effect
                                 for effect in effects))
            if (known and type(card_id) is int and card_id in unique_ids and seen_cards is not None
                    and seen_cards.get(card_id) == full_card and short_card != full_card):
                cards.append(short_card)
                unchanged_ids.append(card_id)
            else:
                cards.append(full_card)
                # Unsupported/incomplete rows print fully even when their
                # text has not changed; do not falsely call those rules new.
                new_or_changed = (type(card_id) is int and
                                  (seen_cards is None or seen_cards.get(card_id) != full_card))
                full_ids.append(card_id if known and new_or_changed and card_id in unique_ids else None)
        line = f"HAND ({len(hand)}): " + " · ".join(cards)
        if unchanged_ids:
            if len(unchanged_ids) == len(hand):
                line += " (all rules unchanged)"
            elif len(unchanged_ids) <= len(full_ids) or any(value is None for value in full_ids):
                # Ambiguous IDs or full-but-unchanged diagnostic rules cannot
                # safely name the new/changed side; list the elided IDs then.
                line += " (rules unchanged: " + " ".join(f"#{value}" for value in unchanged_ids) + ")"
            else:
                line += (" (rules new/changed: " + " ".join(f"#{value}" for value in full_ids)
                         + "; others unchanged)")
        lines.append(line)

    piles = st.get("piles")
    if piles:
        line = f"PILES draw {piles.get('draw')} · discard {piles.get('discard')} · exhaust {piles.get('exhaust')}"
        lines.append(section("piles", line, "PILES unchanged"))
    text = "\n".join(lines)
    return dict(text=text, cards=card_history, sections=section_history) if include_history else text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--path", default=DEFAULT_PATH)
    ap.add_argument("--json", action="store_true", help="print JSON with hidden legacy intent fields removed")
    ap.add_argument("--max-age", type=float, default=120.0, help="seconds before STALE is flagged")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    except (AttributeError, ValueError):
        pass
    st = load(a.path)
    if a.json:
        print(json.dumps(st, ensure_ascii=False, indent=1))
    else:
        print(render(st, max_age_s=a.max_age))
    return 0 if st else 1


if __name__ == "__main__":
    sys.exit(main())
