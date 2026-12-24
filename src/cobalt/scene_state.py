"""Validate the fixed, post-render scene snapshot without touching the game.

The exporter refreshes ``ms`` on one atomic file. Scene sequence and digest
describe content, so a timestamp-only refresh does not invalidate a receipt.
No environment variable or tool argument can select another export path.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
import math
from pathlib import Path
import re
import time
from typing import Callable

from combat_state import (
    CombatStateError, FUTURE_TOLERANCE_MS, HEARTBEAT_MAX_AGE_MS,
    MAX_BYTES, MAX_INTEGER, _array, _boolean, _guid, _integer,
    _no_export_errors, _object, _open_live_snapshot, _reject_constant, _string, _unique_object,
    card_deck_cue, radio_control_cue, render_rule_definitions,
)


SCENE_PATH = Path(__file__).resolve().with_name("scene.json")
MAX_COORDINATE = 1_000_000.0
MENU_FLAGS = {'E': 'exhaust', 'R': 'retain', 'Y': 'recycle', 'I': 'infinite',
              'U': 'unplayable', 'T': 'temporary', 'S': 'singleUse', 'B': 'buoyant'}


class SceneStateError(CombatStateError):
    """The rendered scene is unavailable, stale, malformed or not actionable."""


def _number(value, label, maximum=MAX_COORDINATE):
    if type(value) not in (int, float) or abs(value) > maximum or not math.isfinite(value):
        raise SceneStateError(f"{label} must be a bounded finite number.")
    return value


def _dimension(value, label, maximum=32768):
    value = _number(value, label, maximum)
    if value < 1 or int(value) != value:
        raise SceneStateError(f"{label} must be a positive integer dimension.")
    return int(value)


def _finite_tree(value, depth=0):
    if depth > 32:
        raise SceneStateError("Scene JSON nesting exceeds the limit.")
    if type(value) is float and not math.isfinite(value):
        raise SceneStateError("Scene JSON contains a non-finite number.")
    if type(value) is dict:
        for item in value.values():
            _finite_tree(item, depth + 1)
    elif type(value) is list:
        for item in value:
            _finite_tree(item, depth + 1)


def _rect(value, label, *, bounds=None, array=False):
    if array:
        _array(value, label, minimum=4, maximum=4)
        x, y, width, height = (_number(v, label) for v in value)
    else:
        _object(value, label, maximum=8)
        x, y, width, height = (_number(value.get(k), label + "." + k) for k in ("x", "y", "w", "h"))
    if width <= 0 or height <= 0:
        raise SceneStateError(f"{label} must have positive dimensions.")
    if bounds is not None and (x < 0 or y < 0 or x + width > bounds[0] + 1e-6 or y + height > bounds[1] + 1e-6):
        raise SceneStateError(f"{label} lies outside its rendered coordinate space.")
    return x, y, width, height


def _point_in(point, rect):
    return rect[0] <= point[0] < rect[0] + rect[2] and rect[1] <= point[1] < rect[1] + rect[3]


def _native_sample(sampled, matrix):
    # Invert the same transform used to place the target. Even allowed
    # subpixel skew can move a settled pointer across a safe region's edge.
    x, y = sampled[0] - matrix["tx"], sampled[1] - matrix["ty"]
    determinant = matrix["m11"] * matrix["m22"] - matrix["m12"] * matrix["m21"]
    return ((x * matrix["m22"] - y * matrix["m21"]) / determinant,
            (y * matrix["m11"] - x * matrix["m12"]) / determinant)


def _rect_in(inner, outer):
    return (inner[0] >= outer[0] - 1e-6 and inner[1] >= outer[1] - 1e-6
            and inner[0] + inner[2] <= outer[0] + outer[2] + 1e-6
            and inner[1] + inner[3] <= outer[1] + outer[3] + 1e-6)


_TUTORIAL_ACTIONS = {
    "dismiss": "Continue the tutorial",
    "card": "Play the highlighted card",
    "end_turn": "End turn",
    "evade_right": "Evade right",
    "evade_left": "Evade left",
}


def _validate_tutorial(scene, ready, combat_seq):
    if scene.get("route") != "Combat" or combat_seq != 0 or "hand_ui" in scene:
        raise SceneStateError("A tutorial must be isolated from ordinary combat targets.")
    prompt = scene.get("tutorial")
    _object(prompt, "tutorial", maximum=6)
    keys = {"ready", "screen_width", "screen_height"}
    keys.update(("action", "rect", "text") if ready else ("reason",))
    if set(prompt) != keys or prompt.get("ready") is not ready:
        raise SceneStateError("Tutorial readiness or fields disagree.")
    bounds = tuple(_dimension(prompt[k], k, 8192) for k in ("screen_width", "screen_height"))
    if not ready:
        _string(prompt["reason"], "tutorial.reason", maximum=256)
        return
    if _validate_geometry(scene.get("geometry"))[0] != bounds:
        raise SceneStateError("Tutorial viewport changed.")
    if _string(prompt["action"], "tutorial.action", maximum=32) not in _TUTORIAL_ACTIONS:
        raise SceneStateError("Unsupported tutorial control.")
    text = _string(prompt["text"], "tutorial.text", maximum=2048)
    if not text.strip() or re.search(r'[\x00-\x09\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029]', text):
        raise SceneStateError("Invalid tutorial prompt.")
    _rect(prompt["rect"], "tutorial.rect", bounds=bounds, array=True)


def _tutorial_text(prompt, ready):
    if not ready:
        return "TUTORIAL (not ready)"
    action = prompt['action']
    return ("TUTORIAL · CAT\n" + prompt['text'].strip()
            + f"\nTARGET tutorial:{action}: {_TUTORIAL_ACTIONS[action]}")


def _validate_choice_previews(value, ready, choices):
    """A complete set travels inside the existing dialogue authority digest."""
    if (not ready or value["route"] != "Dialogue" or value.get("next_rect") is not None or
            value.get("auto_next") is not False or value.get("auto_next_reason") != "choice_present"):
        raise SceneStateError("Choice previews require a ready native choice dialogue.")
    kinds = []
    for index, choice in enumerate(choices):
        if (not choice["enabled"] or choice["index"] != index or not choice["label"].strip() or
                set(choice) != {"label", "index", "rect", "enabled", "preview"}):
            raise SceneStateError("Incomplete or unavailable choice preview.")
        preview = _object(choice["preview"], "choice.preview", maximum=2)
        kind = _string(preview.get("kind"), "preview.kind", maximum=16)
        kinds.append(kind)
        if kind == "artifacts":
            _integer(preview.get("amount"), "preview.amount", 3, 3)
        elif kind == "label":
            if set(preview) != {"kind"}:
                raise SceneStateError("Unexpected extra choice information.")
        elif kind in _PREVIEW_BASE:
            name = _string(preview.get("name"), "preview.name", maximum=128)
            if not name.strip() or re.search(r'[\x00-\x1f\x7f-\x9f\u2028\u2029<>{}]', name):
                raise SceneStateError("Invalid preview card name.")
        else:
            raise SceneStateError("Unrecognized choice preview.")
    if kinds not in (["artifacts", "orb"], ["orb", "label"], ["repairs", "blast", "dodge"], ["label", "label"]):
        raise SceneStateError("Unrecognized choice preview set.")


def _validate_dialogue(value, ready):
    _object(value, "scene.dialogue", maximum=32)
    if value.get("kind") != "dialogue":
        raise SceneStateError("The dialogue payload identifies a different scene kind.")
    _string(value.get("route"), "dialogue.route", maximum=128)
    payload_ready = _boolean(value.get("ready"), "dialogue.ready")
    if ready and not payload_ready:
        raise SceneStateError("The scene cannot certify a not-ready dialogue payload.")
    bounds = (_dimension(value.get("screen_width"), "dialogue.screen_width", 8192),
              _dimension(value.get("screen_height"), "dialogue.screen_height", 8192))
    if "reason" in value:
        _string(value["reason"], "dialogue.reason", maximum=256)
    if value.get("speaker") is not None:
        _string(value["speaker"], "dialogue.speaker", minimum=0, maximum=512)
    if "complete" in value:
        _boolean(value["complete"], "dialogue.complete")
    if "text" in value:
        _string(value["text"], "dialogue.text", minimum=0, maximum=16384)
        if value.get("complete") is not True and value.get("reason") != "title_card":
            raise SceneStateError("An incomplete line must not expose its unrevealed cached text.")
    if ready and (value.get("complete") is not True or "text" not in value):
        raise SceneStateError("Ready dialogue requires its fully printed current line.")
    seen = set()
    choices = _array(value.get("choices"), "dialogue.choices", maximum=128)
    if "portrait" in value and (not ready or value["portrait"] != "fractured"):
        raise SceneStateError("Invalid portrait cue.")
    if "illustration" in value and (not ready or not choices or value["illustration"] != "fault_screen"):
        raise SceneStateError("Invalid dialogue illustration.")
    if "gained_cards" in value:
        if not ready:
            raise SceneStateError("A deck notice requires ready dialogue.")
        for card in _array(value["gained_cards"], "gained_cards", minimum=1, maximum=8):
            _object(card, "gained card", maximum=2)
            name = _string(card.get("name"), "gained card name", maximum=128)
            if not name.strip() or re.search(r'[\x00-\x1f\x7f-\x9f\u2028\u2029]', name) or set(card) - {"name", "base"}:
                raise SceneStateError("Invalid gained card label.")
            if "base" in card and (type(card["base"]) is not str or card["base"] not in _GIFT_BASE):
                raise SceneStateError("Unknown base gift effect.")
    if choices and value.get("complete") is not True:
        raise SceneStateError("Choices cannot be certified before their current line is fully printed.")
    for choice in choices:
        _object(choice, "dialogue.choice", maximum=8)
        index = _integer(choice.get("index"), "choice.index", 0, 127)
        if index in seen:
            raise SceneStateError("Dialogue choice indices must be unique.")
        seen.add(index)
        _string(choice.get("label"), "choice.label", minimum=0, maximum=8192)
        _boolean(choice.get("enabled"), "choice.enabled")
        _rect(choice.get("rect"), "choice.rect", bounds=bounds, array=True)
    if any("preview" in choice for choice in choices):
        _validate_choice_previews(value, ready, choices)
    if "next_rect" in value and value["next_rect"] is not None:
        _rect(value["next_rect"], "dialogue.next_rect", bounds=bounds, array=True)
    if ready and not choices and value.get("next_rect") is None:
        raise SceneStateError("Ready dialogue has no rendered Next or choice target.")
    if ready and choices and not any(c["enabled"] for c in choices):
        raise SceneStateError("Ready dialogue has no enabled rendered choice.")
    if 'auto_next' in value:
        automatic = _boolean(value['auto_next'], 'dialogue.auto_next')
        if automatic:
            if 'auto_next_reason' in value:
                raise SceneStateError('An automatic Next proof cannot also report uncertainty.')
            if (not ready or not payload_ready or value.get('route') != 'Dialogue'
                    or value.get('complete') is not True or choices or value.get('next_rect') is None):
                raise SceneStateError('Automatic Next requires one fully printed native continuation and no choices.')
            safe = _rect(value.get('next_safe_rect'), 'dialogue.next_safe_rect', bounds=bounds, array=True)
            original = _rect(value['next_rect'], 'dialogue.next_rect', bounds=bounds, array=True)
            if not _rect_in(safe, original):
                raise SceneStateError('Automatic Next safe region is outside its rendered input box.')
            point = _array(value.get('next_target'), 'dialogue.next_target', minimum=2, maximum=2)
            point = tuple(_number(v, 'dialogue.next_target coordinate') for v in point)
            if not _point_in(point, safe):
                raise SceneStateError('Automatic Next target is outside its safe region.')
        elif 'next_target' in value or 'next_safe_rect' in value:
            raise SceneStateError('An ineligible dialogue must not advertise an automatic target.')
        if 'auto_next_reason' in value:
            _string(value['auto_next_reason'], 'dialogue.auto_next_reason', maximum=256)


MAP_TYPES = {'fight', 'elite', 'boss', 'shop', 'event', 'repair', 'artifact', 'exit', 'wormhole', 'unknown'}


def _validate_map(value, ready, geometry):
    _object(value, 'scene.map', maximum=12)
    if value.get('route') != 'MapRoute':
        raise SceneStateError('Unsupported native map route.')
    map_id = _string(value.get('map_id'), 'map.map_id', maximum=128)
    if not map_id.isprintable():
        raise SceneStateError('Map identity must be a printable opaque string.')
    if 'topology_id' in value:
        topology_id = _string(value['topology_id'], 'map.topology_id', maximum=128)
        if not topology_id.isprintable():
            raise SceneStateError('Map topology identity must be a printable opaque string.')
    payload_ready = _boolean(value.get('ready'), 'map.ready')
    if ready and not payload_ready:
        raise SceneStateError('The scene cannot certify an unready map.')
    _string(value.get('zone'), 'map.zone', maximum=512)
    if value.get('zone_source') not in ('localized_rule', 'unavailable'):
        raise SceneStateError('Unsupported map zone provenance.')
    if 'reason' in value:
        _string(value['reason'], 'map.reason', maximum=256)
    native = _validate_geometry(geometry)[0] if geometry is not None else None
    if ready and native is None:
        raise SceneStateError('A ready map requires native viewport geometry.')
    nodes = _array(value.get('nodes'), 'map.nodes', maximum=96)
    seen = set()
    for node in nodes:
        _object(node, 'map.node', maximum=16)
        ident = _string(node.get('id'), 'map.node.id', maximum=128)
        if ident.startswith('title:'):
            raise SceneStateError('Title controls cannot be map targets.')
        if ident.startswith('new_run:'):
            raise SceneStateError('New-run controls cannot be map targets.')
        if ident in seen or any(ord(c) < 32 for c in ident):
            raise SceneStateError('Map node IDs must be unique printable strings.')
        seen.add(ident)
        for coord in ('x', 'y'):
            _integer(node.get(coord), 'map.node.' + coord, -10000, 10000)
        if node.get('type') not in MAP_TYPES:
            raise SceneStateError('Unsupported map node type; unknown must be explicit.')
        for flag in ('reachable', 'current', 'visited', 'enabled'):
            _boolean(node.get(flag), 'map.node.' + flag)
        if node['enabled'] and not node['reachable']:
            raise SceneStateError('An unreachable map node cannot authorize input.')
        _rect(node.get('rect'), 'map.node.rect', bounds=native, array=True)
        edges = _array(node.get('edges'), 'map.node.edges', maximum=96)
        if len(edges) != len(set(_string(edge, 'map edge ID', maximum=128) for edge in edges)):
            raise SceneStateError('Duplicate map edge targets.')
    if any(edge not in seen for node in nodes for edge in node['edges']):
        raise SceneStateError('Map edges must refer only to observed nodes.')
    if sum(n['current'] for n in nodes) > 1:
        raise SceneStateError('Map identifies multiple current nodes.')
    if ready and not any(n['enabled'] for n in nodes):
        raise SceneStateError('Ready map has no enabled native targets.')


def _map_text(value, ready):
    lines = ['MAP ' + value['zone'] + ('' if ready else ' [not ready]')]
    for node in value['nodes']:
        flags = [flag for flag in ('current', 'visited', 'reachable') if node[flag]]
        if node['reachable'] and not node['enabled']:
            flags.append('disabled')
        suffix = ' [' + ','.join(flags) + ']' if flags else ''
        edges = ' -> ' + ' '.join(node['edges']) if node['edges'] else ''
        lines.append(node['id'] + ' ' + node['type'] + suffix + edges)
    return '\n'.join(lines)


_SUMMARY_FIELDS = {
    "ShowCards": "shown_cards", "RunSummaryRoute": "run_result",
    "RunSummaryProgress": "progress", "UnlockedDeck": "unlocked", "UnlockedShip": "unlocked",
}


def _validate_summary(menu, ready, items):
    field = _SUMMARY_FIELDS.get(menu["route"])
    present = set(_SUMMARY_FIELDS.values()).intersection(menu)
    if not field:
        if present:
            raise SceneStateError("Unexpected summary data on another screen.")
        return
    if (menu["ready"] != ready or present != ({field} if ready else set())
            or (not ready and items)):
        raise SceneStateError("Summary content disagrees with the current screen.")
    if not ready:
        return

    def label(value):
        value = _string(value, "summary label", maximum=256)
        if not value.strip() or re.search(r'[\x00-\x1f\x7f-\x9f\u2028\u2029]', value):
            raise SceneStateError("Invalid summary label.")

    label(menu.get("title"))
    if (len(items) != 1 or items[0]["id"] != "continue" or not items[0]["enabled"]
            or set(items[0]) != {"id", "label", "enabled", "rect"}):
        raise SceneStateError("A ready summary requires one enabled Continue.")
    label(items[0]["label"])
    data = menu[field]
    if field in ("shown_cards", "unlocked"):
        count = {"ShowCards": 8, "UnlockedDeck": 7, "UnlockedShip": 1}[menu["route"]]
        for value in _array(data, field, minimum=1, maximum=count):
            label(value)
    elif field == "progress":
        _object(data, field, maximum=4)
        for key in ("cards", "artifacts", "events", "memories"):
            current, total = _array(data.get(key), key, minimum=2, maximum=2)
            _integer(total, "progress total", 1, 1_000_000)
            _integer(current, "progress count", 0, total)
    else:
        _object(data, field, maximum=8)
        _boolean(data.get("won"), "result.won")
        clock = _string(data.get("time"), "result.time", maximum=24)
        if not re.fullmatch(r"[0-9]{1,8}(?::[0-5][0-9]){1,2}", clock):
            raise SceneStateError("Invalid displayed run time.")
        for key in ("combat_turns", "hull_damage", "seed"):
            _integer(data.get(key), "result." + key, 0, 0xffffffff)
        label(data.get("ship"))
        label(data.get("difficulty"))
        for name in _array(data.get("crew"), "result.crew", minimum=1, maximum=3):
            label(name)


def _screen_label(value, field):
    label = _string(value, field, maximum=128)
    if (not label.strip() or re.search(r'[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]', label)
            or len(label.encode('utf-16-le')) > 256):
        raise SceneStateError('Invalid visible control label.')
    return label


def _validate_title(menu, ready, bounds):
    # The native projection publishes the complete active layout or falls
    # back to an image-only scene. Never infer an action from localized text.
    if (not ready or bounds != (480, 270) or menu.get('mode') != 'title' or
            set(menu) != {'kind', 'route', 'ready', 'mode', 'screen_width', 'screen_height', 'items'}):
        raise SceneStateError('Invalid title screen payload.')
    items = _array(menu['items'], 'title items', minimum=1, maximum=2)
    expected = ('title:play',) if len(items) == 1 else ('title:continue', 'title:save_exit')
    rects = []
    for item, ident in zip(items, expected):
        _object(item, 'title item', maximum=4)
        if (set(item) != {'id', 'enabled', 'label', 'rect'} or
                item['id'] != ident or item['enabled'] is not True):
            raise SceneStateError('Invalid or incomplete title controls.')
        _screen_label(item['label'], 'title label')
        rects.append(_rect(item['rect'], 'title control', bounds=bounds, array=True))
    if len(rects) == 2:
        (x, y, w, h), (a, b, c, d) = rects
        if x < a + c and a < x + w and y < b + d and b < y + h:
            raise SceneStateError('Title controls have overlapping safe regions.')


def _validate_new_run(menu, ready, bounds):
    # Native 1.2.9 exports a complete settled menu or leaves this route
    # image-only. Never infer actions from names or a partial layout.
    if (not ready or bounds != (480, 270) or menu.get('mode') != 'new_run'
            or set(menu) != {'kind', 'route', 'mode', 'ready', 'screen_width', 'screen_height',
                             'title', 'new_run', 'items'}):
        raise SceneStateError('Invalid new-run screen payload.')
    if _screen_label(menu['title'], 'new-run title').strip() == '???':
        raise SceneStateError('Unavailable new-run title.')
    config = _object(menu['new_run'], 'menu.new_run', maximum=5)
    if set(config) != {'ship', 'ship_index', 'ship_count', 'difficulty', 'crew'}:
        raise SceneStateError('Incomplete or unexpected new-run selections.')
    count = _integer(config['ship_count'], 'ship count', 5, 5)
    index = _integer(config['ship_index'], 'ship position', 1, count)
    unlocked = config['ship'] is not None
    if unlocked:
        if _screen_label(config['ship'], 'selected ship').strip() == '???':
            raise SceneStateError('A masked ship cannot certify an unlocked selection.')
    elif index == 1:
        raise SceneStateError('The first ship must be available.')
    _integer(config['difficulty'], 'selected difficulty', 0, 3)
    crew = _array(config['crew'], 'selected crew', maximum=3)
    last = -1
    for slot in crew:
        last = _integer(slot, 'crew slot', last + 1, 7)

    controls = []
    for item in _array(menu['items'], 'new-run controls', minimum=12, maximum=17):
        _object(item, 'new-run control', maximum=4)
        if set(item) != {'id', 'label', 'enabled', 'rect'}:
            raise SceneStateError('Unexpected new-run control data.')
        if _screen_label(item['label'], 'new-run control label').strip() == '???':
            raise SceneStateError('A masked control cannot identify a new-run option.')
        ident = _string(item['id'], 'new-run control ID', maximum=32)
        enabled = _boolean(item['enabled'], 'new-run control enabled')
        rect = _rect(item['rect'], 'new-run control', bounds=bounds, array=True)
        controls.append((ident, enabled, rect))

    # Locks can leave gaps among slots 3..7. Only the first three and the
    # selected slots must be present. Never manufacture labels for absent slots.
    ids = {ident for ident, _, _ in controls}
    full = len(crew) == 3
    expected = [(f'new_run:crew:{i}', i in crew or not full, (10 + 34 * (i % 2), 92 + 32 * (i // 2), 35, 33))
                for i in range(8)
                if i < 3 or i in crew or f'new_run:crew:{i}' in ids]
    expected.extend([('new_run:ship_left', True, (121, 160, 18, 21)),
                     ('new_run:ship_right', True, (241, 160, 18, 21))])
    expected.extend((f'new_run:difficulty:{i}', True, (301, 127 + 20 * i, 61, 17)) for i in range(4))
    expected.extend([('new_run:clear', True, (404, 88, 61, 25)),
                     ('new_run:randomize', True, (404, 115, 61, 25)),
                     ('new_run:start', full and unlocked, (404, 183, 61, 25))])
    if len(controls) != len(expected):
        raise SceneStateError('Missing or extra new-run controls.')
    for (ident, enabled, rect), (control, allowed, box) in zip(controls, expected):
        # Reject swapped controls, including a START rectangle over DAILY RUN.
        # NewRunProjection insets each native box by one pixel before clipping
        # blockers. Only the actual exported subrectangle supplies a target.
        x, y, w, h = box
        if (ident != control or enabled != allowed or
                not _rect_in(rect, (x + 1, y + 1, w - 2, h - 2))):
            raise SceneStateError('New-run controls disagree with the current selections or native layout.')


def _validate_menu(value, ready):
    _object(value, "scene.menu", maximum=16)
    if value.get("kind") != "menu":
        raise SceneStateError("The menu payload identifies a different scene kind.")
    _string(value.get("route"), "menu.route", maximum=128)
    payload_ready = _boolean(value.get("ready"), "menu.ready")
    if ready and not payload_ready:
        raise SceneStateError("The scene cannot certify a not-ready menu payload.")
    bounds = (_dimension(value.get("screen_width"), "menu.screen_width", 8192),
              _dimension(value.get("screen_height"), "menu.screen_height", 8192))
    if value['route'] == 'MainMenu':
        return _validate_title(value, ready, bounds)
    if value['route'] == 'NewRunOptions':
        return _validate_new_run(value, ready, bounds)
    if value.get('mode') == 'new_run' or 'new_run' in value:
        raise SceneStateError('New-run selections require the crew screen.')
    if value.get('mode') == 'title':
        raise SceneStateError('Title mode requires the main menu.')
    if 'skip_prevented' in value:
        if value['route'] != 'CardReward':
            raise SceneStateError('Only card rewards report a skip restriction.')
        _boolean(value['skip_prevented'], 'menu.skip_prevented')
    for key in ("title", "reason"):
        if key in value:
            _string(value[key], "menu." + key, minimum=0, maximum=2048)
    if any(key in value for key in ('prompt', 'prompt_source', 'prompt_error')):
        source = value.get('prompt_source')
        if source == 'localized_rule':
            _string(value.get('prompt'), 'menu.prompt', maximum=4096)
            if 'prompt_error' in value:
                raise SceneStateError('An available picker prompt cannot also report an unavailable prompt.')
        elif source == 'unavailable':
            if 'prompt' in value:
                raise SceneStateError('An unavailable picker prompt cannot advertise invented prompt text.')
            _string(value.get('prompt_error'), 'menu.prompt_error', maximum=256)
        else:
            raise SceneStateError('Unsupported or missing menu prompt provenance.')
    seen = set()
    items = _array(value.get("items"), "menu.items", maximum=128)
    for item in items:
        _object(item, "menu.item", maximum=24)
        ident = _string(item.get("id"), "menu.item.id", maximum=256)
        if ident.startswith('title:'):
            raise SceneStateError('Title controls require the main menu.')
        if ident.startswith('new_run:'):
            raise SceneStateError('New-run controls require the crew screen.')
        if ident in seen or any(ord(c) < 32 for c in ident):
            raise SceneStateError("Menu target IDs must be unique printable strings.")
        seen.add(ident)
        _string(item.get("label"), "menu.item.label", minimum=0, maximum=2048)
        _boolean(item.get("enabled"), "menu.item.enabled")
        if value.get('skip_prevented') and item['id'] == 'skip':
            raise SceneStateError('A forced reward cannot also expose a skip control.')
        _rect(item.get("rect"), "menu.item.rect", bounds=bounds, array=True)
        for flag in ('seen', 'selectable'):
            if flag in item:
                _boolean(item[flag], 'menu.item.' + flag)
        if 'deck' in item:
            _string(item['deck'], 'menu.item.deck', maximum=128)
        if 'memory_index' in item:
            _integer(item['memory_index'], 'menu.item.memory_index', 0, 127)
        if 'character_name' in item:
            name = _string(item['character_name'], 'menu.item.character_name', minimum=0, maximum=512)
            if (value['route'] != 'Vault' or value.get('mode') != 'vault' or
                    not ident.startswith('memory:') or 'memory_index' not in item or
                    'deck' not in item or 'seen' not in item or
                    any(ord(c) < 32 or 127 <= ord(c) <= 159 or c in '\u2028\u2029' for c in name)):
                raise SceneStateError('Invalid visible character name on a Vault memory.')
        if "details" in item:
            _string(item["details"], "menu.item.details", minimum=0, maximum=4096)
        if "details_source" in item:
            if item["details_source"] not in ("localized_rule", "rendered"):
                raise SceneStateError("Unsupported menu detail provenance.")
        if "effects" in item:
            for effect in _array(item["effects"], "menu.item.effects", maximum=64):
                _string(effect, "menu.item.effect", minimum=0, maximum=1024)
        if 'cost' in item and item['cost'] is not None:
            _integer(item['cost'], 'menu.item.cost', -1_000_000, 1_000_000)
        if 'f' in item:
            _string(item['f'], 'menu.item.f', minimum=0, maximum=32)
        for key in ('flipped', 'flippable', 'floppable', 'desc_truncated'):
            if key in item:
                _boolean(item[key], 'menu.item.' + key)
        if 'card_id' in item:
            _integer(item['card_id'], 'menu.item.card_id', -(1 << 31), (1 << 31) - 1)
        if 'radio_control' in item:
            _boolean(item['radio_control'], 'menu.item.radio_control')
        if any(key in item for key in ('effects_source', 'effects_complete', 'effects_error')):
            fields = {key: item[key] for key in ('effects', 'effects_source',
                      'effects_complete', 'effects_error') if key in item}
            _validate_card_effects([{'card_id': item.get('card_id'), **fields}])
    _validate_summary(value, ready, items)
    if value['route'] == 'ShipUpgrades':
        if ready != payload_ready or (not ready and ('ship_status' in value or items)):
            raise SceneStateError('Unsettled Ship Status cannot supply a result or control.')
        if ready:
            status = _object(value.get('ship_status'), 'menu.ship_status', maximum=2)
            maximum = _integer(status.get('hull_max'), 'ship_status.hull_max', 1, 1_000_000)
            _integer(status.get('hull'), 'ship_status.hull', 0, maximum)
            if (len(items) != 1 or items[0]['id'] != 'continue' or not items[0]['enabled']
                    or not items[0]['label'].strip() or set(items[0]) != {'id', 'label', 'enabled', 'rect'}):
                raise SceneStateError('Ship Status requires exactly one enabled Continue control.')
    elif 'ship_status' in value:
        raise SceneStateError('Only Ship Status can report settled hull.')
    if 'browse_window' in value:
        if value['route'] != 'CardBrowse' or value.get('source') == 'Codex':
            raise SceneStateError('Browse window requires a native card list.')
        window = _object(value['browse_window'], 'menu.browse_window', maximum=5)
        if window.keys() - {'total', 'above', 'below', 'positions', 'second_pick_at_top'}:
            raise SceneStateError('Unknown browse window metadata.')
        total = _integer(window.get('total'), 'browse_window.total', 0, 2048)
        above = _boolean(window.get('above'), 'browse_window.above')
        below = _boolean(window.get('below'), 'browse_window.below')
        cards = [item for item in items if 'card_id' in item]
        if total < len(cards) + above + below:
            raise SceneStateError('Browse window total conflicts with listed and clipped cards.')
        if 'positions' in window:
            positions = _array(window['positions'], 'browse_window.positions', minimum=1, maximum=len(cards))
            if len(positions) != len(cards) or any(item['id'] != f"card:{item['card_id']}" for item in cards):
                raise SceneStateError('Browse positions must match the listed cards.')
            last = int(above)
            for pos in positions:
                last = _integer(pos, 'browse_window.position', last + 1, total - int(below))
        if 'second_pick_at_top' in window:
            if (window['second_pick_at_top'] is not True or not ready or value.get('mode') != 'Browse'
                    or value.get('source') != 'DrawPile' or value.get('prompt_source') != 'localized_rule'
                    or window.get('positions', [])[:1] != [1] or not any(item['enabled'] for item in cards)):
                raise SceneStateError('Invalid second pick at the top of the draw pile.')
    if ready and not any(item["enabled"] for item in items):
        raise SceneStateError("Ready menu has no enabled rendered target.")


def _validate_card_effects(value):
    seen = set()
    for card in _array(value, "scene.card_effects", maximum=512):
        _object(card, "rendered card effects", maximum=12)
        ident = _integer(card.get("card_id"), "effects.card_id", -(1 << 31), (1 << 31) - 1)
        if ident in seen:
            raise SceneStateError("Rendered card effect IDs must be unique.")
        seen.add(ident)
        if card.get("effects_source") != "rendered":
            raise SceneStateError("Card effects must identify their rendered source.")
        if "radio_control" in card:
            _boolean(card["radio_control"], "effects.radio_control")
        _boolean(card.get("effects_complete"), "effects.effects_complete")
        if card["effects_complete"] and "effects" not in card:
            raise SceneStateError("Complete rendered effects require their action array.")
        if "effects" in card:
            for effect in _array(card["effects"], "effects.effects", maximum=64):
                _string(effect, "effects.effect", maximum=1024)
        if "effects_error" in card:
            _string(card["effects_error"], "effects.effects_error", maximum=512)
            if card["effects_complete"]:
                raise SceneStateError("Complete card effects cannot also report a capture error.")


def _validate_geometry(value, label="scene.geometry"):
    _object(value, label, maximum=16)
    _integer(value.get("v"), label + ".v", 1, 1)
    if value.get("coordinate_space") != "native_ui":
        raise SceneStateError("Unsupported native UI coordinate space.")
    native = (_dimension(value.get("native_width"), label + ".native_width", 8192),
              _dimension(value.get("native_height"), label + ".native_height", 8192))
    client = (_dimension(value.get("client_width"), label + ".client_width"),
              _dimension(value.get("client_height"), label + ".client_height"))
    transform = _object(value.get("native_to_client"), label + ".native_to_client", maximum=8)
    matrix = {key: _number(transform.get(key), "transform." + key) for key in ("m11", "m12", "m21", "m22", "tx", "ty")}
    determinant = matrix["m11"] * matrix["m22"] - matrix["m12"] * matrix["m21"]
    if not math.isfinite(determinant) or abs(determinant) < 1e-9:
        raise SceneStateError("The native-to-client transform must be invertible.")
    # Match the exporter's deliberately narrow geometry support. Rotated or
    # mirrored targets require a different rendered-hitbox contract.
    if matrix["m11"] <= 0 or matrix["m22"] <= 0 or abs(matrix["m12"]) > 1e-6 or abs(matrix["m21"]) > 1e-6:
        raise SceneStateError("Rotated or mirrored native UI transforms are unsupported.")
    return native, client, matrix


def _validate_hand_ui(value):
    native, client, matrix = _validate_geometry(value, "scene.hand_ui")
    identities, indices = set(), set()
    for card in _array(value.get("cards"), "hand_ui.cards", maximum=512):
        _object(card, "hand_ui.card", maximum=24)
        card_id = _integer(card.get("card_id"), "card.card_id", -(1 << 31), (1 << 31) - 1)
        index = _integer(card.get("hand_index"), "card.hand_index", 0, 511)
        if card_id in identities or index in indices:
            raise SceneStateError("Hand card identities and indices must be unique.")
        identities.add(card_id)
        indices.add(index)
        _string(card.get("key"), "card.key", maximum=256)
        for key in ("flipped", "available", "hovered"):
            _boolean(card.get(key), "card." + key)
        for key in ("flippable", "floppable"):
            if card["available"] or card.get(key) is not None:
                _boolean(card.get(key), "card." + key)
        if "right_click_available" in card:
            _boolean(card["right_click_available"], "card.right_click_available")
            if card["right_click_available"] and (not card["available"] or
                    not (card.get("flippable") is True or card.get("floppable") is True)):
                raise SceneStateError("A flip target needs an available card with known flip capability.")
        _number(card.get("depth"), "card.depth")
        if card.get("reason") is not None:
            _string(card["reason"], "card.reason", minimum=0, maximum=256)
        rectangles = {}
        for key, bound in (("box", None), ("safe_box", native), ("client_box", None), ("client_safe_box", client)):
            if card.get(key) is not None:
                rectangles[key] = _rect(card[key], "card." + key, bounds=bound)
        target_client, target_native = card.get("target_client"), card.get("target_native")
        if not card["available"]:
            if target_client is not None or target_native is not None:
                raise SceneStateError("An unavailable card must not advertise a click target.")
            continue
        if set(rectangles) != {"box", "safe_box", "client_box", "client_safe_box"}:
            raise SceneStateError("An available card needs its actual and safe rendered boxes.")
        if not _rect_in(rectangles["safe_box"], rectangles["box"]) or not _rect_in(rectangles["client_safe_box"], rectangles["client_box"]):
            raise SceneStateError("Safe hand targets must remain inside their actual card boxes.")
        _object(target_client, "card.target_client", maximum=4)
        point = (_integer(target_client.get("x"), "target_client.x", 0, client[0] - 1),
                 _integer(target_client.get("y"), "target_client.y", 0, client[1] - 1))
        _object(target_native, "card.target_native", maximum=4)
        logical = (_number(target_native.get("x"), "target_native.x"),
                   _number(target_native.get("y"), "target_native.y"))
        if not _point_in(point, rectangles["client_safe_box"]) or not _point_in(logical, rectangles["safe_box"]):
            raise SceneStateError("Card target is outside its current safe rendered box.")
        if not (0 <= logical[0] < native[0] and 0 <= logical[1] < native[1]):
            raise SceneStateError("Card native target lies outside the rendered viewport.")
        expected = (logical[0] * matrix["m11"] + logical[1] * matrix["m21"] + matrix["tx"],
                    logical[0] * matrix["m12"] + logical[1] * matrix["m22"] + matrix["ty"])
        if any(abs(a - b) > 1.01 for a, b in zip(point, expected)):
            raise SceneStateError("Card client target disagrees with the native viewport transform.")


_GIFT_BASE = {
    "dodge": "[0] single use · base evade 5",
    "blast": "[0] single use · base attack 7",
    "repairs": "[1] single use · base heal 4",
}
_PREVIEW_BASE = {**_GIFT_BASE, "orb": "[1] exhaust · launch Football"}


def _dialogue_text(value, ready):
    head = "DIALOGUE" + ("" if ready else " (not ready)")
    if not ready and value.get("reason"):
        head += ": " + value["reason"]
    lines = [head]
    if "text" in value:
        speaker = value.get("speaker")
        if ready and not speaker and value.get("portrait") == "fractured":
            speaker = "[Fractured portrait]"
        lines.append((speaker + ": " if speaker else "") + value["text"])
    if ready and value.get("illustration") == "fault_screen":
        lines.append("SCENE · fractured portrait against a system fault screen")
    if ready:
        for card in value.get("gained_cards", ()):
            detail = _GIFT_BASE.get(card.get("base"))
            lines.append("DECK + " + card["name"] + (" " + detail if detail else ""))
    hover = False
    for choice in value["choices"]:
        target = ",".join(format(n, ".6g") for n in choice["rect"])
        lines.append(f"CHOICE {choice['index']}: {choice['label']}" +
                     ("" if choice["enabled"] else " [disabled]") + f" @native[{target}]")
        if ready and choice["enabled"]:
            preview = choice.get("preview")
            if preview is None:
                hover = True
            elif preview["kind"] == "artifacts":
                lines.append(f"  PREVIEW · pick from {preview['amount']} artifacts")
            elif preview["kind"] in _PREVIEW_BASE:
                lines.append(f"  PREVIEW · add {preview['name']} to deck · {_PREVIEW_BASE[preview['kind']]}")
    if hover:
        lines.append("Hover a choice for possible previews using dialogue_targets.choices[].at when present.")
    if value.get("next_rect") is not None:
        target = ",".join(format(n, ".6g") for n in value["next_rect"])
        lines.append(f"NEXT @native[{target}]")
    return "\n".join(lines)


_PREVIEW_FUNDING = re.compile(
    r'^(shardCost[0-9]+)\[(?:unfunded|funded|(?:funded|partial)[0-9]+/[0-9]+)\](?=:)')


def reward_wait_ids(menu):
    """Candidate targets only. Waiting also requires the native reward binding."""
    if menu['route'] != 'CardReward':
        return ()
    items = menu['items']
    cards = tuple(item['id'] for item in items
                  if item['enabled'] and type(item.get('card_id')) is int
                  and item['id'] == f"card:{item['card_id']}")
    # MenuProjection.Offer certifies all cards followed by the optional Skip.
    if (menu.get('skip_prevented') is False and cards and len(items) == len(cards) + 1
            and items[-1]['id'] == 'skip' and items[-1]['enabled'] is True
            and 'card_id' not in items[-1]):
        return cards + ('skip',)
    return cards


def _browse_positions(positions):
    """Compress only consecutive runs of listed positions in native grid order."""
    runs = []
    start = last = positions[0]
    for pos in positions[1:]:
        if pos != last + 1:
            runs.append(str(start) if start == last else f'{start}–{last}')
            start = pos
        last = pos
    runs.append(str(start) if start == last else f'{start}–{last}')
    return ', '.join(runs)


def _new_run_text(menu):
    config = menu['new_run']
    labels = {item['id']: item['label'] for item in menu['items']}
    selected = [f'new_run:crew:{i}' for i in config['crew']]
    crew = ', '.join(labels[ident] for ident in selected) or 'none selected'
    difficulty = f"new_run:difficulty:{config['difficulty']}"
    lines = [
        'MENU NewRunOptions: ' + menu['title'],
        f"Ship {config['ship_index']}/{config['ship_count']} · {config['ship'] or '[locked]'}"
        f" · Difficulty {labels[difficulty]}",
        f"Crew {len(selected)}/3 · {crew}",
    ]
    # Full crew disables only the unselected portraits. Show their visible
    # names together without suggesting they are targets or naming locked slots.
    disabled = [item['label'] for item in menu['items']
                if not item['enabled'] and item['id'].startswith('new_run:crew:')]
    if disabled:
        lines.append('Crew full. Remove a member to add another. [disabled] ' + ', '.join(disabled))
    for item in menu['items']:
        ident = item['id']
        if not item['enabled']:
            if ident == 'new_run:start':
                lines.append('[disabled] ' + item['label'] + ' · Requires 3 crew and an unlocked ship.')
            continue
        line = f"TARGET {ident}: {item['label']}"
        if ident.startswith('new_run:crew:'):
            line += ' [selected · remove]' if ident in selected else ' [add]'
        elif ident == difficulty:
            line += ' [selected]'
        elif ident == 'new_run:clear':
            line += ' · Empties crew and resets ship to Artemis. Difficulty stays the same.'
        elif ident == 'new_run:randomize':
            line += ' · Picks 3 crew and an unlocked ship.'
        lines.append(line)
    return '\n'.join(lines)


def _menu_text(value, ready, *, include_rules=True, reward_certified=False):
    if value['route'] == 'NewRunOptions':
        return _new_run_text(value) if ready else 'MENU NewRunOptions (not ready)'
    head = "MENU " + value["route"] + ("" if ready else " (not ready)")
    if value.get("title"):
        head += ": " + value["title"]
    lines = [head]
    if not ready and value.get("reason"):
        lines.append(value["reason"])
    if value.get('prompt_source') == 'localized_rule':
        lines.append('PROMPT: ' + value['prompt'] + ' [localized rule]')
    elif value.get('prompt_source') == 'unavailable':
        lines.append('PROMPT unavailable: ' + value['prompt_error'])
    if ready and 'shown_cards' in value:
        lines.append('Cards shown: ' + ' · '.join(value['shown_cards']))
    if ready and 'unlocked' in value:
        label = 'Ship' if value['route'] == 'UnlockedShip' else 'Character deck'
        lines.append(label + ': ' + ' · '.join(value['unlocked']))
    if ready and 'run_result' in value:
        r = value['run_result']
        lines.append(f"{r['ship']} · {r['difficulty']} · " + ', '.join(r['crew']))
        lines.append(f"Time {r['time']} · combat turns {r['combat_turns']} · hull damage {r['hull_damage']} · seed {r['seed']}")
    if ready and 'progress' in value:
        p = value['progress']
        lines.append(' · '.join(f"{k} {p[k][0]}/{p[k][1]}" for k in ('cards', 'artifacts', 'events', 'memories')))
    if ready and value['route'] == 'ShipUpgrades':
        status = value['ship_status']
        lines.append(f"Hull {status['hull']}/{status['hull_max']} · use image for the listed changes.")
    # Direct Vault can gate Continue on seeing one memory. The projection
    # doesn't distinguish a nested Vault or guarantee every box was captured.
    if (ready and value['route'] == 'Vault' and value.get('mode') == 'vault'
            and value['items'] and all(
                item['id'].startswith('memory:') and item['enabled']
                and item.get('selectable') is True and item.get('seen') is False
                and 'memory_index' in item and 'deck' in item
                for item in value['items'])):
        lines.append("For run results, watching one memory may unlock Continue here.")
    if ready and value['route'] == 'CardBrowse':
        listed = sum('card_id' in item for item in value['items'])
        window = value.get('browse_window')
        if window is None:
            lines.append("Visible cards only. Scroll over the list with notches (+down, -up) to check for more.")
        else:
            total = window['total']
            line = f"Cards listed {listed}/{total}."
            second = window.get('second_pick_at_top')
            if second:
                line += " Second pick starts at the top."
            if listed < total:
                if window.get('positions'):
                    line += " Positions " + _browse_positions(window['positions']) + "."
                sides = ' and '.join(side for side in ('above', 'below') if window[side])
                if sides:
                    line += f" More cards {sides}."
                line += (" Scroll again for lower cards (+down, -up)." if second and window['below']
                         else " Scroll over the list with notches (+down, -up).")
            lines.append(line)
    auto_flip = preview_shards = x_multiplier = browse_faces = upgrade_pick = False
    for item in value["items"]:
        # CardReward uses DB.fakeState for faces. Only this route cycles
        # floppable cards automatically. Hover can pause a card's cycle.
        card_target = (type(item.get('card_id')) is int
                       and item['id'] == f"card:{item['card_id']}")
        reward = card_target and value['route'] == 'CardReward'
        browse = card_target and value['route'] == 'CardBrowse'
        browse_faces |= browse and ('effects' in item or 'details' in item)
        upgrade_pick |= browse and value.get('mode') == 'UpgradeCard' and item['enabled']
        auto_flip |= reward and item.get('floppable') is True
        label = item['label']
        if value.get('mode') == 'vault' and item.get('character_name'):
            label = item['character_name'] + ' · ' + label
        line = f"TARGET {item['id']}: {label}"
        if value.get('mode') == 'vault' and 'seen' in item:
            line += ' [seen]' if item['seen'] else ' [unwatched]'
        if 'cost' in item:
            line += " [" + ('?' if item['cost'] is None else str(item['cost'])) + "]"
        if item.get('f'):
            line += " " + ','.join(MENU_FLAGS.get(flag, flag) for flag in item['f'])
        if item.get('flippable') is True or item.get('floppable') is True:
            line += ' flip=' + ('flipped' if item.get('flipped') else 'base')
        elif item.get('flipped'):
            line += ' flipped'
        if (type(item.get('card_id')) is int and item.get('effects_source') == 'rendered'
                and item.get('effects_error') not in ('not_rendered', 'not_rendered_in_current_frame')):
            line += card_deck_cue(item.get('card_deck'))
            if card_target and item.get('details_source') == 'rendered':
                line += radio_control_cue(item)
        if not item["enabled"]:
            line += " [disabled]"
        if 'effects' in item:
            effects = item['effects']
            if (item.get('effects_source') == 'rendered' and
                    any(effect.startswith('X=') and not effect.startswith('X=unknown') for effect in effects)):
                x_multiplier |= any(re.search(r' \[xHint=[1-9][0-9]*\]$', effect) for effect in effects)
            if (reward or browse) and item.get('effects_source') == 'rendered':
                # Keep the price and active face. The preview budget cannot
                # tell the player if the card will be funded in hand.
                effects = [_PREVIEW_FUNDING.sub(r'\1', effect) for effect in effects]
                preview_shards |= effects != item['effects']
            line += " | " + (' > '.join(effects) if effects else 'no action icons')
            if item.get('effects_complete') is False:
                line += ' [effects incomplete]'
        elif item.get('effects_error'):
            line += (' [description only]' if item['effects_error'] == 'description_only'
                     and item.get('details') else ' [effects unavailable]')
        if item.get("details"):
            source = " [localized rule]" if item.get("details_source") == "localized_rule" else ""
            line += " | " + item["details"] + source
            if item.get('desc_truncated'):
                line += ' [description truncated]'
        lines.append(line)
    if ready and value.get('skip_prevented') is True:
        lines.append("Choose a card. Skipping this reward is disabled.")
    if ready and upgrade_pick:
        lines.append("Use the full target_id including the card: prefix. Save card_id for combat hand cards. Open a card to compare upgrades. Cancel returns here. Choosing an upgrade applies it.")
    if ready and x_multiplier:
        lines.append("xHint is the multiplier on X (2 means 2×X). Action values are previews. Check again in hand.")
    if ready and auto_flip:
        note = "Two-sided rewards may flip automatically."
        eligible = reward_wait_ids(value) if reward_certified else ()
        if eligible:
            choice = "a card or skip" if 'skip' in eligible else "a card"
            note += f" A target_id click on {choice} may wait for the same offer and faces to return."
        lines.append(note + " If refused, observe again.")
    if ready and browse_faces:
        note = "Browser previews can omit combat modifiers."
        if preview_shards:
            note += " Check shard funding in hand."
        lines.append(note)
    elif preview_shards and value['route'] == 'CardReward':
        lines.append("Reward previews use a separate shard balance. Check funding in hand.")
    if include_rules:
        rule_lines, _ = render_rule_definitions(value.get('rules'))
        lines.extend(rule_lines)
    return "\n".join(lines)


@dataclass(frozen=True)
class SceneSnapshot:
    kind: str
    ready: bool
    session_id: str
    seq: int
    ms: int
    digest: str
    text: str
    data: dict

    @property
    def camera_stable(self):
        return self.kind in ('dialogue', 'menu', 'map', 'tutorial') and self.data.get('semantic_v') == 1

    @property
    def authority_seq(self):
        return self.data['semantic_seq'] if self.camera_stable else self.seq

    @property
    def authority_digest(self):
        """Bind semantic epochs while allowing only attested camera translation.

        Old producers retain strict seq/geometry binding. The new producer's
        monotonic semantic epoch also records changes that return between reads.
        Logical targets, readiness, dimensions and transform scale stay bound;
        current translation still requires a fresh inverse hit-test before down.
        """
        if self.kind not in ("dialogue", "menu", "map", "tutorial"):
            return self.digest
        content = {key: value for key, value in self.data.items()
                   if key not in ("ms", "combat_state_seq")}
        if self.camera_stable:
            content.pop('seq', None)
            content.pop('rules', None)
            if 'menu' in content:
                menu = dict(content['menu'])
                menu.pop('rules', None)
                content['menu'] = menu
            if 'geometry' in content:
                geometry = dict(content['geometry'])
                geometry['native_to_client'] = {
                    key: value for key, value in geometry['native_to_client'].items()
                    if key not in ('tx', 'ty')}
                content['geometry'] = geometry
        canonical = json.dumps(content, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":"), allow_nan=False).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    @property
    def reward_binding(self):
        """Exact current offer, ignoring only camera motion and preview epoch churn.

        The independent native reward_epoch stays in the hash. It is revoked
        even on an intervening change that has already returned to normal.
        """
        if (self.kind != 'menu' or not self.camera_stable or self.data.get('route') != 'CardReward'
                or self.data['menu']['route'] != 'CardReward' or 'reward_epoch' not in self.data):
            return None
        return self.data['reward_epoch'], replace(self, data={**self.data, 'semantic_seq': 0}).authority_digest

    def menu_targets(self, client_width, client_height, image_width, image_height):
        if self.kind != "menu" or not self.ready:
            raise SceneStateError("Current scene does not offer ready menu targets.")
        return [{"id": item["id"], "at": self.menu_target(item["id"], client_width,
                  client_height, image_width, image_height)["at"]}
                for item in self.data["menu"]["items"] if item["enabled"]]

    def menu_target(self, target_id, client_width, client_height, image_width, image_height, *, client_point=None):
        """Resolve one current native rectangle, without clamping or guessing."""
        try:
            return self._menu_target(target_id, client_width, client_height, image_width, image_height, client_point=client_point)
        except SceneStateError:
            raise
        except CombatStateError as exc:
            raise SceneStateError(str(exc)) from exc

    def _menu_target(self, target_id, client_width, client_height, image_width, image_height, *, client_point=None):
        _string(target_id, "menu target ID", maximum=256)
        if self.kind != "menu" or not self.ready:
            raise SceneStateError("Current scene does not offer ready menu targets.")
        if self.data.get("geometry") is None:
            raise SceneStateError("Rendered menu geometry is unavailable; no target was guessed.")
        native, client, matrix = _validate_geometry(self.data["geometry"])
        current = (_integer(client_width, "client width", 1, 32768),
                   _integer(client_height, "client height", 1, 32768))
        image = (_integer(image_width, "image width", 1, 32768),
                 _integer(image_height, "image height", 1, 32768))
        if current != client:
            raise SceneStateError("Rendered menu geometry does not match the current client dimensions.")
        if image not in (client, ((client[0] + 1) // 2, (client[1] + 1) // 2)):
            raise SceneStateError("Menu image dimensions do not match a supported receipt scale.")
        item = next((item for item in self.data["menu"]["items"] if item["id"] == target_id), None)
        if item is None:
            raise SceneStateError("The requested menu target is absent from the rendered scene.")
        if not item["enabled"]:
            raise SceneStateError("The requested rendered menu target is disabled.")
        rect = _rect(item["rect"], "menu target", bounds=native, array=True)
        logical = (rect[0] + rect[2] / 2, rect[1] + rect[3] / 2)
        physical = (logical[0] * matrix["m11"] + logical[1] * matrix["m21"] + matrix["tx"],
                    logical[0] * matrix["m12"] + logical[1] * matrix["m22"] + matrix["ty"])
        if not (0 <= physical[0] < client[0] and 0 <= physical[1] < client[1]):
            raise SceneStateError("Rendered menu target lies outside the current client; no clamping was applied.")
        pixel = (math.floor(physical[0] * image[0] / client[0]),
                 math.floor(physical[1] * image[1] / client[1]))
        sampled = ((2 * pixel[0] + 1) * client[0] // (2 * image[0]),
                   (2 * pixel[1] + 1) * client[1] // (2 * image[1]))
        if client_point is not None:
            if (type(client_point) not in (tuple, list) or len(client_point) != 2
                    or any(type(value) is not int for value in client_point)
                    or not 0 <= client_point[0] < client[0] or not 0 <= client_point[1] < client[1]):
                raise SceneStateError('The settled pointer is outside the current client.')
            sampled = client_point
        actual_native = _native_sample(sampled, matrix)
        if not _point_in(actual_native, rect):
            raise SceneStateError("No receipt pixel safely targets this menu rectangle.")
        for other in self.data["menu"]["items"]:
            if other["id"] != target_id and other["enabled"] and _point_in(actual_native, other["rect"]):
                raise SceneStateError("The rendered menu target is ambiguous or overlapped.")
        return {"id": target_id, "at": list(pixel), "rect": list(rect)}

    def tutorial_target(self, target_id, *dimensions, client_point=None):
        if self.kind != "tutorial" or not self.ready:
            raise SceneStateError("The current screen has no ready tutorial.")
        prompt = self.data["tutorial"]
        item = dict(id="tutorial:" + prompt["action"], enabled=True, rect=prompt["rect"])
        proxy = SceneSnapshot("menu", True, self.session_id, self.seq, self.ms, self.digest,
                              self.text, {**self.data, "menu": {"items": [item]}})
        return proxy.menu_target(target_id, *dimensions, client_point=client_point)

    def map_targets(self, client_width, client_height, image_width, image_height):
        if self.kind != 'map' or not self.ready:
            raise SceneStateError('Current scene does not offer ready map targets.')
        return [self.map_target(node['id'], client_width, client_height, image_width, image_height)
                for node in self.data['map']['nodes'] if node['enabled']]

    def map_target(self, target_id, client_width, client_height, image_width, image_height, *, client_point=None):
        if self.kind != 'map' or not self.ready:
            raise SceneStateError('Current scene does not offer ready map targets.')
        # Use the same validated viewport, inverse sample and overlap checks as
        # native menu targets, with a temporary immutable projection only.
        data = dict(self.data)
        data['menu'] = {'items': self.data['map']['nodes']}
        proxy = SceneSnapshot('menu', self.ready, self.session_id, self.seq, self.ms,
                              self.digest, self.text, data)
        return proxy.menu_target(target_id, client_width, client_height, image_width, image_height, client_point=client_point)

    def automatic_next_target(self, client_width, client_height, image_width, image_height, *, client_point=None):
        dialogue = self.data.get('dialogue') or {}
        if (self.kind != 'dialogue' or not self.ready or dialogue.get('auto_next') is not True
                or dialogue.get('choices') or dialogue.get('complete') is not True):
            raise SceneStateError('The rendered dialogue does not certify a unique automatic Next.')
        # The producer supplies an uncovered safe rectangle; menu sampling
        # verifies a real receipt pixel still lands inside it after transforms.
        data = dict(self.data)
        safe = dialogue['next_safe_rect']
        data['menu'] = {'items': [{'id': 'dialogue:next', 'enabled': True, 'rect': safe}]}
        proxy = SceneSnapshot('menu', self.ready, self.session_id, self.seq, self.ms,
                              self.digest, self.text, data)
        return proxy.menu_target('dialogue:next', client_width, client_height, image_width, image_height, client_point=client_point)

    def dialogue_choice_target(self, target_id, client_width, client_height, image_width, image_height, *, client_point=None):
        """Resolve an observed native choice index through checked menu sampling."""
        if self.kind != 'dialogue' or not self.ready:
            raise SceneStateError('Current scene does not offer ready dialogue choices.')
        choices = self.data['dialogue']['choices']
        if not choices:
            raise SceneStateError('Current dialogue has no rendered story choices.')
        data = dict(self.data)
        data['menu'] = {'items': [
            {'id': 'dialogue:choice:' + str(choice['index']),
             'enabled': choice['enabled'], 'rect': choice['rect']}
            for choice in choices
        ]}
        proxy = SceneSnapshot('menu', self.ready, self.session_id, self.seq, self.ms,
                              self.digest, self.text, data)
        return proxy.menu_target(target_id, client_width, client_height, image_width, image_height, client_point=client_point)

    def dialogue_targets(self, client_width, client_height, image_width, image_height):
        """Map only current visible targets using the actual rendered affine.

        Coordinates name receipt-image pixels, not client pixels or native UI
        pixels. Recheck their inverse image sampling lands within the hit rect.
        """
        try:
            return self._dialogue_targets(client_width, client_height, image_width, image_height)
        except SceneStateError:
            raise
        except CombatStateError as exc:
            raise SceneStateError(str(exc)) from exc

    def _dialogue_targets(self, client_width, client_height, image_width, image_height):
        if self.kind != "dialogue" or not self.ready:
            raise SceneStateError("Current scene does not offer ready dialogue targets.")
        if self.data.get("geometry") is None:
            raise SceneStateError("Rendered dialogue geometry is unavailable; no target was guessed.")
        native, client, matrix = _validate_geometry(self.data["geometry"])
        current = (_integer(client_width, "client width", 1, 32768),
                   _integer(client_height, "client height", 1, 32768))
        image = (_integer(image_width, "image width", 1, 32768),
                 _integer(image_height, "image height", 1, 32768))
        if current != client:
            raise SceneStateError("Rendered dialogue geometry does not match the current client dimensions.")
        if image not in (client, ((client[0] + 1) // 2, (client[1] + 1) // 2)):
            raise SceneStateError("Dialogue image dimensions do not match a supported receipt scale.")

        def target(raw_rect):
            rect = _rect(raw_rect, "dialogue target", bounds=native, array=True)
            logical = (rect[0] + rect[2] / 2, rect[1] + rect[3] / 2)
            physical = (logical[0] * matrix["m11"] + logical[1] * matrix["m21"] + matrix["tx"],
                        logical[0] * matrix["m12"] + logical[1] * matrix["m22"] + matrix["ty"])
            if not (0 <= physical[0] < client[0] and 0 <= physical[1] < client[1]):
                raise SceneStateError("Rendered dialogue target lies outside the current client; no clamping was applied.")
            pixel = (math.floor(physical[0] * image[0] / client[0]),
                     math.floor(physical[1] * image[1] / client[1]))
            if not (0 <= pixel[0] < image[0] and 0 <= pixel[1] < image[1]):
                raise SceneStateError("Rendered dialogue target lies outside the receipt image.")
            sampled = ((2 * pixel[0] + 1) * client[0] // (2 * image[0]),
                       (2 * pixel[1] + 1) * client[1] // (2 * image[1]))
            actual_native = _native_sample(sampled, matrix)
            if not _point_in(actual_native, rect):
                raise SceneStateError("No receipt pixel safely targets this dialogue rectangle.")
            return list(pixel)

        dialogue = self.data["dialogue"]
        targets = {"choices": [
            {"index": choice["index"], "id": 'dialogue:choice:' + str(choice['index']),
             "at": self.dialogue_choice_target('dialogue:choice:' + str(choice['index']),
                 client_width, client_height, image_width, image_height)['at']}
            for choice in dialogue['choices'] if choice['enabled']
        ]}
        if dialogue.get("next_rect") is not None:
            targets["next"] = target(dialogue["next_rect"])
        return targets

    def card(self, card_id):
        try:
            _integer(card_id, "card ID", -(1 << 31), (1 << 31) - 1)
        except CombatStateError as exc:
            raise SceneStateError(str(exc)) from exc
        if self.kind != "combat" or not self.ready:
            raise SceneStateError("Current scene does not offer ready hand targets.")
        for card in self.data.get("hand_ui", {}).get("cards", []):
            if card["card_id"] == card_id:
                if not card["available"]:
                    raise SceneStateError("The requested card has no current safe hit target.")
                return card
        raise SceneStateError("The requested card is absent from the current rendered hand.")


class SceneStateReader:
    def __init__(self, path=None, *, now_ms: Callable[[], int] | None = None):
        self.path = Path(path) if path is not None else SCENE_PATH
        self.now_ms = now_ms if now_ms is not None else lambda: int(time.time() * 1000)

    def read(self, pid, after_ms=0):
        try:
            return self._read(pid, after_ms)
        except SceneStateError:
            raise
        except CombatStateError as exc:
            raise SceneStateError(str(exc)) from exc

    def _read(self, pid, after_ms):
        pid = _integer(pid, "bound process ID", 1, (1 << 32) - 1)
        after_ms = _integer(after_ms, "action boundary", 0, MAX_INTEGER)
        try:
            with _open_live_snapshot(self.path) as handle:
                raw = handle.read(MAX_BYTES + 1)
        except OSError as exc:
            raise SceneStateError("The rendered scene export is unavailable.") from exc
        if not raw or len(raw) > MAX_BYTES:
            raise SceneStateError("Scene export is empty or exceeds its size bound.")
        try:
            value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_reject_constant)
        except CombatStateError:
            raise
        except (UnicodeError, ValueError, RecursionError) as exc:
            raise SceneStateError("Scene export is not complete strict UTF-8 JSON.") from exc
        _object(value, "scene", maximum=32)
        _no_export_errors(value)
        _finite_tree(value)
        _integer(value.get("v"), "scene.v", 1, 1)
        if _integer(value.get("producer_pid"), "scene.producer_pid", 1, (1 << 32) - 1) != pid:
            raise SceneStateError("Scene producer does not match the bound game process.")
        session = _guid(value.get("session_id"), "scene.session_id")
        seq = _integer(value.get("seq"), "scene.seq", 1, MAX_INTEGER)
        stamp = _integer(value.get("ms"), "scene.ms", 0, MAX_INTEGER)
        now = _integer(self.now_ms(), "reader clock", 0, MAX_INTEGER)
        if not now - HEARTBEAT_MAX_AGE_MS <= stamp <= now + FUTURE_TOLERANCE_MS:
            raise SceneStateError("Rendered scene is stale or future-dated.")
        if stamp <= after_ms:
            raise SceneStateError("Rendered scene does not postdate the action boundary.")
        kind = value.get("kind")
        if kind not in ("dialogue", "menu", "map", "tutorial", "combat", "other"):
            raise SceneStateError("Unsupported scene kind.")
        ready = _boolean(value.get("ready"), "scene.ready")
        if 'semantic_v' in value or 'semantic_seq' in value:
            _integer(value.get('semantic_v'), 'scene.semantic_v', 1, 1)
            _integer(value.get('semantic_seq'), 'scene.semantic_seq', 1, seq)
            if kind not in ('dialogue', 'menu', 'map', 'tutorial') or value.get('geometry') is None:
                raise SceneStateError('Semantic camera authority requires native noncombat geometry.')
        combat_seq = _integer(value.get("combat_state_seq"), "scene.combat_state_seq", 0, MAX_INTEGER)
        if value.get('route') in ('MainMenu', 'NewRunOptions') and kind not in ('menu', 'other'):
            raise SceneStateError('Unexpected scene type on a title or crew screen.')
        if 'reward_epoch' in value:
            _integer(value['reward_epoch'], 'scene.reward_epoch', 1, MAX_INTEGER)
            if (kind != 'menu' or value.get('semantic_v') != 1 or value.get('route') != 'CardReward'
                    or type(value.get('menu')) is not dict or value['menu'].get('route') != 'CardReward'):
                raise SceneStateError('Reward continuity requires a native CardReward menu.')
        if kind == "tutorial":
            _validate_tutorial(value, ready, combat_seq)
        elif "tutorial" in value:
            raise SceneStateError("Unexpected tutorial data on another screen.")
        if ready and kind == "combat" and combat_seq == 0:
            raise SceneStateError("Ready combat UI must identify its combat state sequence.")
        if kind == "dialogue":
            _validate_dialogue(value.get("dialogue"), ready)
            if value.get("geometry") is not None:
                native, _, _ = _validate_geometry(value["geometry"])
                dialogue = value["dialogue"]
                if native != (dialogue["screen_width"], dialogue["screen_height"]):
                    raise SceneStateError("Dialogue viewport disagrees with its rendered geometry.")
        elif "dialogue" in value:
            raise SceneStateError("A non-dialogue scene must not carry stale dialogue content.")
        if kind == "menu":
            _validate_menu(value.get("menu"), ready)
            if (value.get('route') in ('MainMenu', 'NewRunOptions')
                    or value['menu']['route'] in ('MainMenu', 'NewRunOptions')):
                if value.get('route') != value['menu']['route']:
                    raise SceneStateError('Title or crew route disagrees with the rendered menu.')
                if combat_seq != 0 or set(value) != {
                        'v', 'producer_pid', 'session_id', 'seq', 'ms', 'semantic_v', 'semantic_seq',
                        'kind', 'ready', 'route', 'combat_state_seq', 'geometry', 'menu'}:
                    raise SceneStateError('Title or crew controls require an isolated native menu and semantic epoch.')
            if (value.get("route") in _SUMMARY_FIELDS or value["menu"]["route"] in _SUMMARY_FIELDS):
                if value.get("route") != value["menu"]["route"]:
                    raise SceneStateError("Summary route disagrees with the rendered menu.")
            if (value.get('route') == 'ShipUpgrades') != (value['menu']['route'] == 'ShipUpgrades'):
                raise SceneStateError('Ship Status route disagrees with the rendered menu.')
            if value.get("geometry") is None and ready:
                raise SceneStateError("A ready menu must include rendered viewport geometry.")
            if value.get("geometry") is not None:
                native, _, _ = _validate_geometry(value["geometry"])
                menu = value["menu"]
                if native != (menu["screen_width"], menu["screen_height"]):
                    raise SceneStateError("Menu viewport disagrees with its rendered geometry.")
        elif "menu" in value:
            raise SceneStateError("A non-menu scene must not carry stale menu content.")
        if kind == 'map':
            _validate_map(value.get('map'), ready, value.get('geometry'))
        elif 'map' in value:
            raise SceneStateError('A non-map scene must not carry stale map content.')
        if "hand_ui" in value and value["hand_ui"] is not None:
            if kind != "combat":
                raise SceneStateError("A noncombat scene must not carry stale hand targets.")
            _validate_hand_ui(value["hand_ui"])
        if "card_effects" in value:
            if kind != "combat":
                raise SceneStateError("A noncombat scene must not carry stale hand effects.")
            _validate_card_effects(value["card_effects"])
        if kind == "other" and ready:
            raise SceneStateError("Unparsed scenes cannot issue ready text receipts.")
        content = dict(value)
        content.pop("ms")
        canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        text = (_tutorial_text(value["tutorial"], ready) if kind == "tutorial" else
                _dialogue_text(value["dialogue"], ready) if kind == "dialogue" else
                _menu_text(value["menu"], ready, reward_certified='reward_epoch' in value) if kind == "menu" else
                _map_text(value['map'], ready) if kind == 'map' else "")
        return SceneSnapshot(kind, ready, session, seq, stamp, hashlib.sha256(canonical).hexdigest(), text, value)
