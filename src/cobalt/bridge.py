"""Cobalt Core-only, local stdio MCP controls for an owner-started game.

This narrows capabilities; it does not alter or disable provider safeguards.
Windows SendInput is global, so foreground, modifier, and pointer checks reduce
but cannot eliminate races with concurrent physical input or focus changes.
This is not an OS sandbox. The stronger boundary would be an in-process
game/mod action API.

No arbitrary process, path, command, text, keycode, or network endpoint is an
input to this interface. No game saves are read or written. The text channel
reads fixed live-mod snapshots. Captures stay in memory as MCP images.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import ctypes
from dataclasses import dataclass, replace
import hashlib
import io
import json
import math
import ntpath
import secrets
import sys
import threading
import time
from typing import Literal
from pydantic import StrictBool, StrictInt
from combat_assist import prepare_combat_assist, render_boss_repair

from combat_state import CombatSnapshot, CombatStateError, CombatStateReader, _renderer, _renderer_module
from scene_state import SceneStateError, SceneStateReader, _menu_text, reward_wait_ids
from image_frames import ImageFrameError, changed_fraction, prepare_frame
from input_outcome import GuardError, InputInterrupted, KnownInputRejection, input_transaction
from text_economy import CombatTextHistory
from map_text import MapTextHistory, map_checkpoint
from rule_history import RulesTextHistory
from attachment import AttachmentManager
from flight_stats import DEFAULT_STATS_PATH, FlightRecorder, record_observation
from resolution_state import ResolutionReader
from rig_config import load_config
import pilot_profile as profiles
from receipt_format import public_error
from receipt_format import public_result as format_public_result, journal_advance


def _ship_edges(ship):
    """AMove and AEnvironmentTurn both count every slot, even empty ones."""
    if type(ship) is not dict:
        return None
    origin, parts = ship.get('x'), ship.get('parts')
    if (type(origin) is not int or type(parts) is not list or not 1 <= len(parts) <= 256 or
            origin < -2048 or origin + len(parts) - 1 > 2048 or
            any(type(p) is not dict or type(p.get('x')) is not int or p['x'] != origin + i
                for i, p in enumerate(parts))):
        return None
    return origin, origin + len(parts) - 1


def _visible_walls(value, ship):
    """Current occupied-column limits, independent of the environment badge."""
    if type(value) is not dict or set(value) != {'first', 'last', 'damage'}:
        return None
    left, right, damage = value['first'], value['last'], value['damage']
    edges = _ship_edges(ship)
    if (edges is None or left is None and right is None or type(damage) is not int or not 0 <= damage <= 2048 or
            any(n is not None and (type(n) is not int or abs(n) > 2048) for n in (left, right))):
        return None
    origin, end = edges
    if (left is not None and left > origin) or (right is not None and right < end):
        return None
    if left is not None and right is not None:
        line = f'WALLS ship columns x{left} to x{right} inclusive'
    elif left is not None:
        line = f'WALL left limit x{left} inclusive'
    else:
        line = f'WALL right limit x{right} inclusive'
    if origin == left or end == right:
        side = 'both walls' if origin == left and end == right else 'left wall' if origin == left else 'right wall'
        line += ' · YOU at ' + side
    gaps = []
    if left is not None and origin > left:
        gaps.append(f'{origin - left} left')
    if right is not None and end < right:
        gaps.append(f'{right - end} right')
    if gaps:
        line += ' · room ' + ', '.join(gaps)
    if damage:
        line += f' · moving past a wall deals {damage} damage'
    return line


def _visible_forcefields(value, player, enemy):
    """Current overlap only. AMove can be modified or blocked when it resolves."""
    if type(value) is not dict or set(value) != {'first', 'last'}:
        return None
    left, right = value['first'], value['last']
    edges = _ship_edges(player)
    if (edges is None or left is None and right is None or
            any(n is not None and (type(n) is not int or abs(n) > 2048) for n in (left, right)) or
            left is not None and right is not None and left > right):
        return None
    ships = [('YOU', edges), ('ENEMY', _ship_edges(enemy))]
    lines = []
    for edge, limit, side, push in ((0, left, 'left', 'right'), (1, right, 'right', 'left')):
        if limit is None:
            continue
        line = f'FORCEFIELD {side} of x{limit} · crossable · empty slots count'
        line += f' · tries to push {push} if still inside when your next turn starts'
        for owner, span in ships:
            if span is None:
                continue
            x = span[edge]
            distance = limit - x if side == 'left' else x - limit
            line += f' · {owner} {side} x{x}' + (f' (base push {distance} {push})' if distance > 0 else ' clear')
        lines.append(line)
    return '\n'.join(lines)


def _visible_environment(value):
    """One optional localized rule, with no clickable coordinates or authority."""
    if type(value) is not dict or set(value) != {'name', 'description'}:
        return None
    name, desc = value['name'], value['description']
    for field, limit in ((name, 128), (desc, 1024)):
        if field is not None and (type(field) is not str or not field.strip() or len(field) > limit
                or any(ord(c) < 32 or 127 <= ord(c) <= 159 or c in '\u2028\u2029{}<>' for c in field)):
            return None
    if name is None:
        return 'ENVIRONMENT warning [rule unavailable]' if desc is None else None
    if desc is None:
        return 'ENVIRONMENT ' + name + ' [rule unavailable]'
    return 'ENVIRONMENT ' + name + ' [localized rule]: ' + desc


def _visible_speech(value):
    """Optional display text only. Never let bubbles create actions or hide a board."""
    if type(value) is not list or not 1 <= len(value) <= 8:
        return ()
    lines = []
    for item in value:
        if type(item) is not dict:
            continue
        speaker, words = item.get('speaker'), item.get('text')
        if (type(speaker) is not str or type(words) is not str or len(speaker) > 512
                or not words.strip() or len(words) > 2048
                or any(ord(c) < 32 or c in '\x7f\x85\u2028\u2029' or 0xD800 <= ord(c) <= 0xDFFF
                       for c in speaker + words.replace('\n', ''))):
            continue
        line = (speaker + ': ' if speaker else '') + words
        lines.append('BUBBLE ' + line.replace('\n', '\n  '))
    return tuple(lines)


_rig_config = load_config()
GAME_EXE = _rig_config.game_exe
# The owner-approved Nickel mod loader owns the game window on the modded
# route. This exact two-path allowlist still binds one process/window/image.
NICKEL_EXE = _rig_config.nickel_exe
GAME_EXES = (GAME_EXE, NICKEL_EXE)
KEYS = {
    "left": (0x25, True), "up": (0x26, True),
    "right": (0x27, True), "down": (0x28, True),
    "enter": (0x0D, False), "space": (0x20, False),
    "esc": (0x1B, False), "tab": (0x09, False),
    "a": (0x41, False), "d": (0x44, False),
    "q": (0x51, False), "e": (0x45, False),
}
FRAME_TTL = 60.0
COMBAT_TEXT_TTL = _rig_config.combat_receipt_seconds
CLICK_SETTLE_SECONDS = 0.50
CLICK_HOLD_SECONDS = 0.30
POST_CAPTURE_DELAY = 0.35
STABILITY_INTERVAL = 0.15
STABILITY_MAX_SAMPLES = 15
STABILITY_CHANGED_LIMIT = 0.005
POST_ACTION_TEXT_WAIT_SECONDS = 5.0
POST_ACTION_TEXT_WAIT_CAP_SECONDS = 20.0
POST_ACTION_TEXT_STALL_SECONDS = 5.0
ADVANCE_MAX_STEPS = 10
ADVANCE_CALL_SECONDS = 20.0
SCROLL_MAX_NOTCHES = 10
BRIDGE_VERSION = "3.48"


class ImageSceneRequired(GuardError):
    """A fresh supported envelope confirms an image-only rendered route."""


def normalized_path(value: str) -> str:
    return ntpath.normcase(ntpath.normpath(value))


def is_game_exe(path: str) -> bool:
    return any(normalized_path(path) == normalized_path(allowed) for allowed in GAME_EXES)


@dataclass(frozen=True)
class State:
    pid: int
    hwnd: int
    exe: str
    rect: tuple[int, int, int, int]  # Physical desktop client bounds.
    foreground_hwnd: int
    minimized: bool = False
    occluded: bool = False
    modifiers: tuple[str, ...] = ()
    # Full Windows FILETIME precision distinguishes reused PID/HWND pairs.
    # Injected test states may omit this field.
    process_started_ticks: int | None = None

    @property
    def identity(self):
        return self.pid, self.hwnd, normalized_path(self.exe), self.process_started_ticks

    @property
    def width(self):
        return self.rect[2] - self.rect[0]

    @property
    def height(self):
        return self.rect[3] - self.rect[1]


@dataclass(frozen=True)
class Receipt:
    token: str
    state: State
    at: float
    combat_version: tuple[str, int, str] | None = None
    coordinate_scale: int = 1
    text_kind: str = "combat"
    origin: str = "image"
    rendered_version: tuple[int, str] | None = None
    reward_binding: tuple[int, str] | None = None
    reward_ids: tuple[str, ...] = ()
    reward_rechecked: bool = False
    story_picture: bool = False
    zone_exits: tuple[str, ...] = ()
    title_controls: tuple[str, ...] = ()

    @property
    def expires_after_seconds(self):
        # Only live combat text can use the longer decision window. Images
        # may carry a hand version too, but still allow raw screen actions.
        if self.origin == 'text' and self.text_kind == 'combat' and self.combat_version is not None:
            return COMBAT_TEXT_TTL
        return FRAME_TTL

    @property
    def image_width(self):
        return (self.state.width + self.coordinate_scale - 1) // self.coordinate_scale

    @property
    def image_height(self):
        return (self.state.height + self.coordinate_scale - 1) // self.coordinate_scale


@dataclass(frozen=True)
class PendingRelease:
    state: State
    kind: str
    name: str


class CobaltController:
    """Guarded operations; backend injection permits tests without GUI access."""

    def __init__(self, backend, clock=time.monotonic, combat_reader=None, wall_clock=time.time, scene_reader=None,
                 resolution_reader=None):
        self.backend = backend
        self.clock = clock
        self.wall_clock = wall_clock
        self.combat_reader = combat_reader if combat_reader is not None else CombatStateReader()
        self.scene_reader = scene_reader if scene_reader is not None else SceneStateReader()
        self.resolution_reader = resolution_reader if resolution_reader is not None else ResolutionReader()
        self._last_resolution_key = None
        self.text_mode = 'standard'
        self.assist_enabled = False
        self._reading_guide_shown = False
        self._crew_note_seen = False
        self._scene_failure = None
        self.last_action_ms = 0
        self.bound_identity = None
        self.receipt = None
        self.pending_release: PendingRelease | None = None
        self.frame_sequence = 0
        self.previous_frame_digest = None
        # Text starts in the historical client-pixel space. Once an image is
        # shown, text successors retain that image's explicitly reported scale.
        self.coordinate_scale = 1
        self.flip_state_available = False
        self.text_history = CombatTextHistory()
        self.map_text_history = MapTextHistory()
        self._checkpoint_map = None
        self.rule_text_history = RulesTextHistory()
        self._last_text_proof = None
        self._last_speech = (None, ())
        self._last_environment = None
        self._last_assist = None
        self._last_text_frame = None
        self._elision_action_from = None
        self.lock = threading.RLock()

    def _reset_text_history(self):
        self.text_history.reset()
        self._last_speech = (None, ())
        self._last_environment = None
        self._last_assist = None
        self._last_text_proof = None
        self._last_text_frame = None
        self._elision_action_from = None

    def _reset_display_history(self, *, attachment=True):
        """Forget served display baselines when releasing this attachment."""
        self._reset_text_history()
        self.map_text_history.reset()
        self.rule_text_history.reset()
        if attachment:
            self._checkpoint_map = None
            self._crew_note_seen = False

    def _backend_diagnostics(self):
        describe = getattr(self.backend, "diagnostics", None)
        return describe() if describe else {"platform": "unknown", "input": "unspecified backend"}

    def _prepare_resolution(self, state, *, full=False, force=False):
        """Best-effort descriptive data, separately bound to a fresh scene.

        Preparation never consumes display history, creates an input receipt,
        changes readiness, or replaces the outcome of an accepted input.
        """
        try:
            if (normalized_path(state.exe) != normalized_path(NICKEL_EXE)
                    or (self.bound_identity is not None and state.identity != self.bound_identity)):
                return None, None
            before = self._scene(state)
            if before is None:
                return None, None
            started = getattr(self.backend, 'process_started_ms', None)
            birth = started(state.pid) if started else 0
            summary = self.resolution_reader.read(state.pid, before.session_id,
                after_ms=self.last_action_ms, process_started_ms=birth)
            if summary is None or (summary.key == self._last_resolution_key and not force):
                return None, None
            after = self._scene(state)
            if (after is None or after.session_id != before.session_id or after.seq != before.seq
                    or after.ms < before.ms):
                return None, None
            return summary.metadata(full=full), summary.key
        except Exception:
            # Optional telemetry must never turn a successful input/observation
            # into an error, and must never repair or bypass a failed guard.
            return None, None

    def _commit_resolution(self, key):
        if key is not None:
            self._last_resolution_key = key

    def _action_reply(self, action, **details):
        # Backend diagnostics are available from status(). Keep action
        # replies short while retaining the delivery and effect distinction.
        self.last_action_ms = int(self.wall_clock() * 1000)
        return {
            "action": action, **details,
            "input_api_accepted": True,
            "game_effect_verified": False,
            "delivery_note": "Successful input API returns do not prove that the game consumed the input.",
        }

    def _record_interrupted_input(self, state=None, control=None, progress=None):
        # A new observation must not forget an accepted/unknown down whose up
        # failed. Store this before fallible timestamp/display bookkeeping.
        if progress is not None and progress.release_unresolved:
            self.pending_release = PendingRelease(state, *control)
        self.last_action_ms = int(self.wall_clock() * 1000)
        self.receipt = None
        self._reset_text_history()

    def _recovery_metadata(self):
        pending = self.pending_release
        return ({'kind': pending.kind, 'name': pending.name,
                 'original_process_id': pending.state.pid,
                 'next': 'Call recover_input, then observe again. If the original game exited and input state cannot be sampled, physically press/release this control before restarting the helper.'}
                if pending is not None else None)

    def _assert_no_pending_release(self):
        if self.pending_release is not None:
            self.receipt = None
            self._reset_text_history()
            raise GuardError('An input release is unresolved; call recover_input before any further action. Observing alone does not recover it.')

    def _observation_authority(self, metadata):
        """Keep observation available while withholding all new input receipts."""
        recovery = self._recovery_metadata()
        if recovery is not None:
            self.receipt = None
            metadata.pop('frame_token', None)
            metadata.pop('expires_after_seconds', None)
            metadata.pop('map_checkpoint', None)
            metadata.update(view_only=True, input_recovery_required=True,
                            input_recovery=recovery)
            if 'advance_ready' in metadata:
                metadata.update(advance_ready=False, advance_blocked='input_release_unresolved')
        return metadata

    def _sample_control_down(self, pending):
        sample = getattr(self.backend, 'control_down', None)
        if sample is None:
            return None
        try:
            value = sample(pending.kind, pending.name)
            return value if type(value) is bool else None
        except Exception:
            return None

    def recover_input(self):
        """Resolve only the interrupted control; never replay its down/action."""
        with self.lock:
            self.receipt = None
            self._reset_text_history()
            pending = self.pending_release
            result = {'action': 'recover_input', 'input_attempted': False,
                      'game_effect_verified': False}
            if pending is None:
                return {**result, 'input_recovery_required': False,
                        'next': 'Observe again before any game action.'}
            result['input_recovery'] = self._recovery_metadata()
            observed_down = self._sample_control_down(pending)
            if observed_down is False:
                # A sampled physical/manual release can resolve a dead original
                # process without sending cleanup into a different application.
                self.pending_release = None
                return {**result, 'input_recovery_required': False,
                        'control_observed_up': True, 'release_api_accepted': None,
                        'recovery_basis': 'control_observed_up',
                        'next': 'Control sampled up; observe again before any game action.'}
            # No discovery/reattachment, pointer move, new down or alternate
            # target is permitted. A resize does not change a release target.
            try:
                state = self._ready()
            except GuardError as exc:
                raise GuardError('Cannot safely send the interrupted release to the original game: '
                    + str(exc) + ' Restore that game and retry recover_input. If it exited or input state remains unavailable, '
                    'physically press/release the named control before restarting the helper.') from exc
            if state.identity != pending.state.identity:
                raise GuardError('The original input target is unavailable; physically press/release the named control before restarting the helper.')
            self.last_action_ms = int(self.wall_clock() * 1000)
            try:
                with input_transaction('recover_input', self._record_interrupted_input) as tx:
                    if pending.kind == 'key':
                        tx.release(lambda: self.backend.key_up(pending.name))
                    else:
                        tx.release(lambda: self.backend.mouse_up() if pending.name == 'left'
                                   else self.backend.mouse_up(button=pending.name))
            except InputInterrupted as exc:
                return {**exc.outcome, 'input_recovery_required': True,
                        'input_recovery': self._recovery_metadata(),
                        'control_observed_up': None,
                        'next': 'Release recovery failed; do not send another game action.'}
            # As in an ordinary action transaction, an accepted matching up is
            # a cleanup result, not a verified game effect or sampled-up claim.
            # A positive held sample overrides it and retains the latch.
            observed_down = self._sample_control_down(pending)
            if observed_down is not True:
                self.pending_release = None
            return {**result, 'input_attempted': True, 'release_api_accepted': True,
                    'control_observed_up': None if observed_down is None else not observed_down,
                    'recovery_basis': ('control_observed_up' if observed_down is False else
                                       'release_api_accepted' if observed_down is None else None),
                    'input_recovery_required': self.pending_release is not None,
                    'next': ('Observe again before any game action.' if self.pending_release is None else
                             'Control release is not yet observed; physically release it or call recover_input again.')}

    def _validate_identity(self, state: State):
        if not is_game_exe(state.exe):
            raise GuardError("The window does not belong to the exact Cobalt executable.")
        if state.pid <= 0 or state.hwnd <= 0:
            raise GuardError("The bound game process/window is unavailable.")
        if self.bound_identity is None:
            self.bound_identity = state.identity
        elif state.identity != self.bound_identity:
            raise GuardError("The bound game changed; restart this bridge explicitly.")
        return state

    @staticmethod
    def _validate_modifiers(state: State):
        if state.modifiers:
            raise GuardError("Release physical modifier keys before continuing: " + ", ".join(state.modifiers))

    def _validate(self, state: State, expected: State | None = None):
        self._validate_identity(state)
        self._validate_modifiers(state)
        if state.minimized or state.width <= 0 or state.height <= 0:
            raise GuardError("Restore the game window before observing or acting.")
        if state.foreground_hwnd != state.hwnd:
            raise GuardError("Cobalt Core must already be foreground; call the explicit focus tool first.")
        if state.occluded:
            raise GuardError("Another window overlaps the game or the view could not be verified. "
                             "Check floating indicators, even transparent overlays. "
                             "Clear the view, then check status and observe again.")
        if expected is not None and (
            state.identity != expected.identity or state.rect != expected.rect
        ):
            raise GuardError("The game window changed since the observation; observe again.")
        return state

    def _ready(self, expected=None):
        return self._validate(self.backend.snapshot(), expected)

    def focus(self):
        """Explicitly foreground only the bound game; never send game input."""
        with self.lock:
            self._reset_text_history()
            self.receipt = None
            state = self.backend.snapshot()
            self._validate_identity(state)
            self._validate_modifiers(state)
            if state.foreground_hwnd == state.hwnd and not state.minimized:
                return self.status()
            accepted = self.backend.request_focus(state)
            deadline = self.clock() + 0.50
            for attempt in range(51):
                current = self.backend.snapshot()
                self._validate_identity(current)
                self._validate_modifiers(current)
                if current.foreground_hwnd == current.hwnd and not current.minimized:
                    # Return actual readiness: an overlapping app still blocks
                    # observe/actions even when foreground activation succeeded.
                    return self.status()
                if not accepted:
                    raise GuardError("Windows refused to foreground the bound Cobalt window; focus it manually.")
                remaining = deadline - self.clock()
                if remaining <= 0 or attempt == 50:
                    break
                self.backend.sleep(min(0.01, remaining))
            raise GuardError("The bound Cobalt window did not become foreground within 500ms; focus it manually.")

    def status(self):
        """Read readiness and optional past-turn context; no capture or input."""
        with self.lock:
            try:
                state = self.backend.snapshot()
            except GuardError as exc:
                result = {"bound": False, "ready": False, "reason": str(exc)}
                if self.pending_release is not None:
                    result.update(input_recovery_required=True, input_recovery=self._recovery_metadata())
                return result
            launch_mode = ('nickel' if normalized_path(state.exe) == normalized_path(NICKEL_EXE)
                           else 'vanilla' if normalized_path(state.exe) == normalized_path(GAME_EXE)
                           else 'unrecognized')
            launch_guidance = {
                'nickel': 'Nickel host selected. Use observe for profile selection. Call observe_text to verify the live exporter on a supported screen. Optional assist=true on either observation adds aim, movement, damage cues and verified title controls.',
                'vanilla': 'Vanilla Cobalt Core has image-only controls. For native text and automatic dialogue Next, save and exit when ready, launch Play-Test.cmd (isolated saves) or Start-Cobalt.ps1 -UseRegularSave (regular saves), then call observe_text.',
                'unrecognized': 'The executable is not a recognized Cobalt host; no text support has been established.',
            }[launch_mode]
            result = {
                "bridge_version": BRIDGE_VERSION,
                "text_mode": self.text_mode,
                "assist": self.assist_enabled,
                "bound": is_game_exe(state.exe),
                "launch_mode": launch_mode,
                "launch_guidance": launch_guidance,
                "process_id": state.pid, "window_handle": state.hwnd,
                "process_started_ticks": state.process_started_ticks,
                "executable": state.exe,
                "client_width": state.width, "client_height": state.height,
                "foreground": state.foreground_hwnd == state.hwnd,
                "minimized": state.minimized, "occluded": state.occluded,
                "active_modifiers": list(state.modifiers),
                "backend": self._backend_diagnostics(),
                "click_settle_ms": round(CLICK_SETTLE_SECONDS * 1000),
                "click_hold_ms": round(CLICK_HOLD_SECONDS * 1000),
                "last_observation_sequence": self.frame_sequence,
                "text_frame_protocol": {"kinds": ["combat", "dialogue", "menu", "map", "tutorial"],
                    "viewport": "Each text receipt carries [image_width,image_height,coordinate_scale]; use that receipt, not an earlier status snapshot.",
                    "coordinate_scale": self.coordinate_scale,
                    "image_width": (state.width + self.coordinate_scale - 1) // self.coordinate_scale,
                    "image_height": (state.height + self.coordinate_scale - 1) // self.coordinate_scale,
                    "targetable": "Safe current hand click targets; compact value hand names every ordered HAND id. full=true restores the explicit list. Energy/card rules still determine playability. Resolved again before input.",
                    "full": "observe_text(full=true) resets text elision; receipts always bind full data."},
            }
            try:
                self._validate(state)
                self._assert_no_pending_release()
                result.update(ready=True, reason="Game window ready; no input was sent.")
            except GuardError as exc:
                result.update(ready=False, reason=str(exc))
            if self.pending_release is not None:
                result.update(input_recovery_required=True, input_recovery=self._recovery_metadata())
            addition, key = self._prepare_resolution(state, force=True)
            if addition is not None:
                result['last_end_turn_resolution'] = addition
                self._commit_resolution(key)
            # Orientation follows the game attachment. A hypothetical example
            # never belongs in the live board, a receipt, or a resolution.
            if launch_mode == 'nickel' and not self._reading_guide_shown:
                result['reading_guide'] = (
                    "Standard shows full enemy intents. Compact can shorten repeats. "
                    "Accessible repeats rules and IDs. In any mode, observe(assist=true) "
                    "adds aim, movement and incoming damage cues. Example only — "
                    "“AIM now · your cannon x5 → midrow AttackDrone” means an ordinary shot would hit the drone.")
                self._reading_guide_shown = True
            return result

    def _set_assist(self, assist):
        if assist is None:
            return
        if type(assist) is not bool:
            raise GuardError('assist must be a JSON boolean.')
        self.assist_enabled = assist

    def observe(self, detail: Literal["normal", "full"] = "normal", crop=None, *, assist=None):
        if detail not in ("normal", "full"):
            raise GuardError("Image detail must be normal or full.")
        with self.lock:
            self._set_assist(assist)
            self._reset_text_history()
            if crop is None:
                return self._observe_image(scale=1 if detail == "full" else 2,
                                           resolution_full=detail == 'full')
            self.receipt = None
            try:
                metadata, png = self._observe_image(scale=1 if detail == "full" else 2,
                                                    telemetry_authority=False, resolution_view=False)
                if not isinstance(crop, (tuple, list)) or len(crop) != 4 or any(type(v) is not int for v in crop):
                    raise GuardError("Crop must be four integer image pixels: x, y, width, height. No token remains. Use observe() to act.")
                x, y, width, height = crop
                if min(x, y) < 0 or min(width, height) <= 0 or x + width > metadata['image_width'] or y + height > metadata['image_height']:
                    raise GuardError(
                        f"Crop must stay within the current game image. At detail={detail}, "
                        f"x + width must be ≤ {metadata['image_width']} and y + height ≤ {metadata['image_height']}. "
                        "No token remains. Use observe() without a crop to act.")
                from PIL import Image
                with Image.open(io.BytesIO(png)) as source:
                    output = io.BytesIO()
                    source.crop((x, y, x + width, y + height)).save(output, format='PNG')
                png = output.getvalue()
                return {'view_only': True, 'crop_origin': [x, y],
                        **({'assist': 'View only. Use observe() without a crop for a new token.'}
                           if self.assist_enabled else {}),
                        'image_width': width, 'image_height': height,
                        'coordinate_scale': metadata['coordinate_scale'],
                        'png_sha256': hashlib.sha256(png).hexdigest()}, png
            finally:
                self.receipt = None  # A partial view never grants whole-window authority.

    def _observe_image(self, scale, stable=False, expected=None, hand_stability=False,
                       telemetry_authority=True, resolution_full=False, resolution_view=True):
        self._reset_text_history()
        with self.lock:
            self.receipt = None
            state = self._ready(expected)
            proof_before = self._image_combat_proof(state)
            previous = None
            similar = 0
            samples = 0
            largest_recent_change = 0.0
            hand_signature = None
            hand_ms = -1
            hand_samples = 0
            stability_source = 'visual'
            for sample in range(STABILITY_MAX_SAMPLES if stable else 1):
                self._ready(state)
                png = self.backend.capture(state)
                self._ready(state)
                try:
                    frame = prepare_frame(png, (state.width, state.height), scale)
                    delta = changed_fraction(previous, frame) if previous is not None else None
                except ImageFrameError as exc:
                    raise GuardError("Game capture failed; no observation receipt was issued: " + str(exc)) from exc
                samples += 1
                if not stable:
                    break
                if hand_stability and proof_before is not None:
                    try:
                        current_proof = self._image_combat_proof(state)
                        if current_proof != proof_before:
                            raise GuardError('Combat changed during tooltip observation.')
                        candidate = Receipt('', state, self.clock(), combat_version=current_proof,
                                            coordinate_scale=scale)
                        scene = self._hand_scene(candidate)
                        if not any(card['available'] for card in scene.data['hand_ui']['cards']):
                            raise GuardError('No settled rendered hand target.')
                        signature = json.dumps(scene.data['hand_ui'], sort_keys=True, separators=(',', ':'))
                        if signature != hand_signature:
                            hand_signature, hand_ms, hand_samples = signature, scene.ms, 1
                        elif scene.ms > hand_ms:
                            hand_ms, hand_samples = scene.ms, hand_samples + 1
                        elif scene.ms < hand_ms:
                            hand_ms, hand_samples = scene.ms, 1
                        if hand_samples >= 3:
                            stability_source = 'rendered_hand'
                            break
                    except GuardError:
                        hand_signature, hand_ms, hand_samples = None, -1, 0
                if delta is not None and delta <= STABILITY_CHANGED_LIMIT:
                    similar += 1
                    largest_recent_change = max(largest_recent_change, delta)
                else:
                    similar = 0
                    largest_recent_change = 0.0
                if similar >= 2:
                    break
                previous = frame
                if sample + 1 < STABILITY_MAX_SAMPLES:
                    self.backend.sleep(STABILITY_INTERVAL)
            else:
                raise GuardError("Post-action image did not become visually stable; observe again before another action.")
            self._ready(state)
            proof_after = self._image_combat_proof(state)
            verified_scene = None
            if proof_before is not None and proof_after == proof_before:
                candidate = Receipt('', state, self.clock(), combat_version=proof_after,
                                    coordinate_scale=scale, origin='image')
                try:
                    verified_scene = self._hand_scene(candidate)
                except GuardError:
                    pass
            if stability_source == 'rendered_hand':
                final_signature = (json.dumps(verified_scene.data['hand_ui'], sort_keys=True,
                                             separators=(',', ':')) if verified_scene else None)
                if final_signature != hand_signature:
                    raise GuardError('Rendered hand changed before capture completed; observe again before another action.')
            png = frame.png
            token = secrets.token_urlsafe(12)
            digest = hashlib.sha256(png).hexdigest()
            same_as_previous = None if self.previous_frame_digest is None else digest == self.previous_frame_digest
            self.frame_sequence += 1
            self.previous_frame_digest = digest
            self.receipt = Receipt(token, state, self.clock(), coordinate_scale=scale)
            self.coordinate_scale = scale
            # 2026-11-09 diet: fixed coaching strings dropped; the identical-
            # bytes caveat appears only when it applies.
            metadata = {
                "frame_token": token, "expires_after_seconds": self.receipt.expires_after_seconds,
                "frame_sequence": self.frame_sequence,
                "png_sha256": digest,
                "same_as_previous": same_as_previous,
                "width": state.width, "height": state.height,
                "image_width": frame.width, "image_height": frame.height,
                "coordinate_scale": scale,
            }
            if self.assist_enabled:
                metadata['assist'] = (
                    f"This image uses x 0–{frame.width - 1}, y 0–{frame.height - 1} from top left. "
                    "Use these pixels directly. Match detail when cropping.")
            # Begin Timeloop is image-only. Never infer this screen from a
            # completed run, a title click or a particular button position.
            if (telemetry_authority and not self._crew_note_seen and proof_after is None
                    and normalized_path(state.exe) == normalized_path(NICKEL_EXE)):
                screen = self._scene(state)
                if (screen is not None and screen.kind in ('menu', 'other')
                        and screen.data.get('route') == 'NewRunOptions'):
                    verified = screen.kind == 'menu' and screen.ready
                    metadata['crew_note'] = (
                        'Use observe_text() for crew, ship, difficulty and START RUN targets. '
                        if verified else 'Check your ship before START RUN. '
                    ) + 'CLEAR also resets the ship to Artemis.'
                    self._crew_note_seen = True
            if verified_scene is not None:
                candidate = Receipt(token, state, self.clock(), combat_version=proof_after,
                                    coordinate_scale=scale, origin='image')
                self.receipt = candidate
                metadata['hand_targets'] = self._hand_targets(candidate, verified_scene)
            if stable:
                metadata.update(stability_samples=samples, stability_source=stability_source)
                if stability_source == 'visual':
                    metadata['max_changed_fraction'] = round(largest_recent_change, 6)
                else:
                    metadata['rendered_state_samples'] = hand_samples
                    metadata['visual_changed_fraction_last'] = round(delta or 0.0, 6)
            if same_as_previous:
                metadata["comparison_note"] = (
                    "Identical images do not establish a freeze. If the game changed but the image "
                    "didn't, stop input, try windowed mode and observe again. Never replay a click.")
            addition, resolution_key = (self._prepare_resolution(state, full=resolution_full,
                                        force=resolution_full) if resolution_view else (None, None))
            if addition is not None:
                self._ready(state)
                metadata['last_end_turn_resolution'] = addition
            self._observation_authority(metadata)
            record_observation(metadata, scene_kind='image', seq_kind='frame',
                               seq=self.frame_sequence, authority_valid=telemetry_authority and self.receipt is not None)
            self._commit_resolution(resolution_key)
            return metadata, png

    def _image_combat_proof(self, state):
        if normalized_path(state.exe) != normalized_path(NICKEL_EXE):
            return None
        try:
            snapshot = self._read_combat(state, kind='combat')
            return snapshot.session_id, snapshot.seq, snapshot.digest
        except GuardError:
            return None

    @staticmethod
    def _assist_hand(data, ui_cards):
        """Only a matched, currently clickable face can advertise a flip."""
        hand = data.get('hand')
        if type(hand) is not list:
            return data
        by_id = {c['card_id']: c for c in ui_cards or ()}
        display = []
        for index, card in enumerate(hand):
            target = by_id.get(card.get('id'))
            flip = None
            if (target and target.get('available') is True and target.get('hand_index') == index
                    and target.get('key') == card.get('key')
                    and all(type(card.get(k)) is bool and target.get(k) is card[k]
                            for k in ('flipped', 'flippable', 'floppable'))):
                if target.get('right_click_available') is True:
                    flip = True
                elif not (card['flippable'] or card['floppable']):
                    flip = False
            display.append({**card, '_move_flip': flip})
        return {**data, 'hand': display}

    @staticmethod
    def _hand_targets(receipt, scene):
        targets = []
        for card in scene.data['hand_ui']['cards']:
            if card['available']:
                point = card['target_client']
                targets.append({'id': card['card_id'],
                    'at': [point['x'] * receipt.image_width // receipt.state.width,
                           point['y'] * receipt.image_height // receipt.state.height]})
        return targets

    def _read_combat(self, state, kind=None):
        if normalized_path(state.exe) != normalized_path(NICKEL_EXE):
            raise GuardError("Live combat text requires the installed Nickel game; this host has image-only controls. For native text and automatic dialogue Next, save and exit when ready, launch Play-Test.cmd (isolated saves) or Start-Cobalt.ps1 -UseRegularSave (regular saves), then call observe_text. Use observe for image-only play.")
        scene = self._scene(state)
        if not self.assist_enabled and self._is_title(scene):
            raise ImageSceneRequired("Use observe for the title screen or observe_text(assist=true) for verified controls.")
        if scene is not None and scene.kind in ("dialogue", "menu", "map", "tutorial") and kind != "combat":
            if kind is not None and kind != scene.kind:
                raise GuardError("The observed rendered scene changed; observe again.")
            if not scene.ready:
                raise GuardError("Rendered " + scene.kind + " is not ready for input; wait or inspect an image.")
            snapshot = CombatSnapshot(scene.text, scene.seq, scene.session_id, scene.authority_digest,
                                      scene.ms, scene.ms, kind=scene.kind, data=scene.data)
        elif kind in ("dialogue", "menu", "map", "tutorial"):
            reason = self._scene_failure or 'different scene'
            raise GuardError(f"The observed rendered scene changed or its live export is unavailable ({reason}). Observe again.")
        elif scene is not None and scene.kind != "combat":
            raise ImageSceneRequired("This screen needs an image observation.")
        else:
            if scene is not None and not scene.ready:
                raise GuardError("The rendered combat scene is not ready for input.")
            try:
                snapshot = self.combat_reader.read(state.pid, after_ms=self.last_action_ms)
            except CombatStateError as exc:
                if (self.assist_enabled and self._scene_failure == 'validation failed'
                        and str(exc).endswith('state.json (missing).')):
                    # A fresh profile has no combat snapshot yet. We cannot
                    # infer which screen this is from a failed validation.
                    raise GuardError("No verified text yet. Profile selection and mod prompts use images. "
                                     "If this persists in combat, check the Nickel exporter.") from exc
                context = ''
                if scene is None and self._scene_failure:
                    context = f"Scene unavailable ({self._scene_failure}). Combat fallback: "
                raise GuardError(context + str(exc) + " Use observe for menus, overlays, or unavailable combat text.") from exc
            if getattr(snapshot, 'scene_required', False) and scene is None:
                reason = self._scene_failure or 'no current scene'
                raise GuardError(f"The required rendered scene export is unavailable or invalid ({reason}).")
            if scene is not None and (scene.session_id != snapshot.session_id or
                                      scene.data['combat_state_seq'] != snapshot.seq):
                raise GuardError("Rendered scene and combat state have not synchronized yet.")
            if scene is not None and any(card.get('reason') == 'card_animation_pending'
                    for card in scene.data.get('hand_ui', {}).get('cards', [])):
                # HandUiProjection checks explicit native draw/flip timers
                # before input boxes exist, then movement once a box exists.
                # Missing boxes or unknown actions alone do not establish
                # a transient animation.
                raise GuardError("Rendered hand card animation is not ready; wait for the settled hand.")
            if scene is not None and 'card_effects' in scene.data:
                snapshot = self._with_rendered_effects(snapshot, scene)
            if scene is not None and scene.data.get('environment'):
                # Combat identity and sequence matched above. A badge never
                # changes the board digest, menu targets, or hand authority.
                snapshot = replace(snapshot, data={**(snapshot.data or {}),
                    '_visible_environment': _visible_environment(scene.data['environment'])})
            if scene is not None and scene.data.get('speech'):
                # Scene/session and native state sequence matched above.
                # Updating speech never changes the snapshot's input digest.
                snapshot = replace(snapshot, data={**(snapshot.data or {}),
                    '_visible_speech': _visible_speech(scene.data['speech'])})
            data = getattr(snapshot, 'data', None) or {}
            # Attached only to matching visible combat. No display hint is
            # part of the action proof or retained on loss of evidence.
            display = scene.data if scene is not None else {}
            hints = {'_visible_boss_repair': display.get('boss_repair') if 'card_effects' in display else None,
                     '_visible_gemini': display.get('gemini') if 'card_effects' in display else None,
                     '_visible_walls': _visible_walls(display.get('walls'), data.get('player')),
                     '_visible_forcefields': _visible_forcefields(display.get('forcefields'),
                                                                 data.get('player'), data.get('enemy')),
                     '_visible_flywheel': display.get('flywheel_counter'),
                     '_visible_regenerator': display.get('regenerator_counter'),
                     '_visible_overclocked_generator': display.get('overclocked_generator_counter'),
                     '_visible_crosslink': display.get('crosslink_counter'),
                     '_visible_heat_distiller': display.get('heat_distiller_counter'),
                     '_visible_overcharger': display.get('overcharger_counter'),
                     '_visible_dakka_drum': display.get('dakka_drum_counter'),
                     '_visible_dirty_engines': display.get('dirty_engines_counter'),
                     '_visible_computer_tooltip': display.get('computer_tooltip')}
            # Only pair rendered movement with the same live hand and board.
            # None means no evidence. An unmarked side has no visible limit.
            hints['_move_limits'] = None
            if 'card_effects' in display:
                if 'walls' not in display:
                    hints['_move_limits'] = (None, None)
                elif hints['_visible_walls']:
                    hints['_move_limits'] = (display['walls']['first'], display['walls']['last'])
            if any(v is not None or k in data for k, v in hints.items()):
                snapshot = replace(snapshot, data={**data, **hints})
            hand = data.get('hand') or []
            self.flip_state_available = bool(hand) and all('flipped' in card and
                ('flippable' in card or 'floppable' in card) for card in hand)
        started = getattr(self.backend, "process_started_ms", None)
        if started and snapshot.state_ms < started(state.pid):
            raise GuardError("Combat export predates the bound game process; use observe.")
        return snapshot

    @staticmethod
    def _snapshot_version(snapshot):
        data = getattr(snapshot, 'data', None) or {}
        native = getattr(snapshot, 'kind', 'combat') in ('dialogue', 'menu', 'map', 'tutorial') and data.get('semantic_v') == 1
        return snapshot.session_id, data['semantic_seq'] if native else snapshot.seq, snapshot.digest

    @staticmethod
    def _rendered_version(snapshot):
        data = getattr(snapshot, 'data', None) or {}
        if getattr(snapshot, 'kind', 'combat') not in ('dialogue', 'menu', 'map', 'tutorial') or data.get('semantic_v') != 1:
            return None
        geometry = json.dumps(data.get('geometry'), sort_keys=True, separators=(',', ':'), allow_nan=False)
        return snapshot.seq, hashlib.sha256(geometry.encode('utf-8')).hexdigest()

    @staticmethod
    def _with_rendered_effects(snapshot, scene):
        data = deepcopy(snapshot.data)
        if type(data) is not dict or type(data.get('hand')) is not list:
            raise GuardError("Rendered effects need the matching current combat hand.")
        hand_ids = [card.get('id') for card in data['hand']]
        rows = scene.data['card_effects']
        if any(row['card_id'] not in hand_ids for row in rows):
            raise GuardError("Rendered effects contain a card outside the current combat hand.")
        by_id = {row['card_id']: row for row in rows}
        proof = []
        for card in data['hand']:
            row = by_id.get(card['id'])
            fields = ({key: deepcopy(row[key]) for key in ('effects', 'effects_source',
                       'effects_complete', 'effects_error') if key in row}
                      if row is not None else {'effects_source': 'unavailable',
                          'effects_complete': False, 'effects_error': 'not_rendered'})
            card.update(fields)
            card.pop('_visible_card_deck', None)
            card.pop('radio_control', None)
            if row is not None:
                if (row.get('effects_source') == 'rendered' and type(row.get('card_deck')) is str
                        and row.get('effects_error') not in ('not_rendered', 'not_rendered_in_current_frame')
                        and hand_ids.count(card['id']) == 1):
                    card['_visible_card_deck'] = row['card_deck']
                    if (row.get('radio_control') is True and row['card_deck'] == 'goat'
                            and card.get('key') == 'DroneTurnCard' and 'owner_missing' not in card):
                        card['radio_control'] = True
                for field in ('spawns', 'catches'):
                    if field in row:
                        card[field] = deepcopy(row[field])
            proof.append({'card_id': card['id'], **fields})
        # Public descriptions are optional display data. The matching rendered
        # hand supplies encountered status definitions, but these do not enter
        # the action proof built from combat state and captured effects.
        if 'rules' in scene.data:
            data['rules'] = deepcopy(scene.data['rules'])
            # Older scene exports may reintroduce a hidden launch glossary
            # after combat-state redaction. Recheck with the visible hand.
            _renderer_module().redact_legacy_intent_cards(data)
        try:
            text = "SOURCE: live mod snapshot\n" + _renderer()(data,
                now_ms=snapshot.heartbeat_ms, max_age_s=1e15)
        except Exception as exc:
            raise GuardError("The rendered card effects could not be formatted.") from exc
        digest = hashlib.sha256(json.dumps([snapshot.digest, proof], ensure_ascii=False,
            sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()
        return CombatSnapshot(text, snapshot.seq, snapshot.session_id, digest,
            snapshot.heartbeat_ms, snapshot.state_ms, kind='combat', data=data,
            scene_required=getattr(snapshot, 'scene_required', False))

    @staticmethod
    def _is_setup(scene):
        return (scene is not None and scene.kind == 'menu'
                and (getattr(scene, 'data', None) or {}).get('route') == 'NewRunOptions')

    @staticmethod
    def _is_title(scene):
        return (scene is not None and scene.kind == 'menu'
                and (getattr(scene, 'data', None) or {}).get('route') == 'MainMenu')

    def _scene(self, state, after_ms=None):
        self._scene_failure = None
        try:
            scene = self.scene_reader.read(state.pid, after_ms=self.last_action_ms if after_ms is None else after_ms)
            started = getattr(self.backend, "process_started_ms", None)
            if started and scene.ms < started(state.pid):
                self._scene_failure = 'predates the bound process'
                return None
            return scene
        except SceneStateError as exc:
            # Avoid exposing paths or arbitrary payload content in diagnostics.
            cause = exc.__cause__
            if isinstance(cause, OSError):
                self._scene_failure = type(cause).__name__
            elif 'stale or future-dated' in str(exc):
                self._scene_failure = 'stale or future-dated'
            elif 'postdate' in str(exc):
                self._scene_failure = 'pre-action timestamp'
            else:
                self._scene_failure = 'validation failed'
            return None

    def _hand_scene(self, receipt, after_ms=None):
        scene = self._scene(receipt.state, after_ms)
        if scene is None or scene.kind != "combat" or not scene.ready or receipt.combat_version is None:
            reason = f" Scene check: {self._scene_failure}." if scene is None and self._scene_failure else ""
            raise GuardError("A fresh combat observation with current hand geometry is required for card_id." + reason)
        if scene.session_id != receipt.combat_version[0] or scene.data['combat_state_seq'] != receipt.combat_version[1]:
            raise GuardError("Hand geometry no longer matches the observed combat state.")
        ui = scene.data.get('hand_ui') or {}
        if (ui.get('client_width'), ui.get('client_height')) != (receipt.state.width, receipt.state.height):
            raise GuardError("Hand geometry does not match this game client.")
        return scene

    def _menu_scene(self, receipt, after_ms=None):
        scene = self._scene(receipt.state, after_ms)
        if (receipt.text_kind != 'menu' or receipt.combat_version is None or scene is None
                or scene.kind != 'menu' or not scene.ready):
            raise GuardError("A fresh menu text observation is required for target_id.")
        if (scene.session_id, scene.authority_seq, scene.authority_digest) != receipt.combat_version:
            raise GuardError("The rendered menu changed since the observation; observe again.")
        return scene

    def _semantic_target(self, receipt, target_id, after_ms=None, *, client_point=None):
        if receipt.text_kind == 'menu':
            scene = self._menu_scene(receipt, after_ms)
            return scene.menu_target(target_id, receipt.state.width, receipt.state.height,
                                     receipt.image_width, receipt.image_height, client_point=client_point)
        scene = self._scene(receipt.state, after_ms)
        if (scene is None or not scene.ready or receipt.combat_version is None
                or scene.kind != receipt.text_kind or
                (scene.session_id, scene.authority_seq, scene.authority_digest) != receipt.combat_version):
            raise GuardError('The rendered semantic scene changed; observe again.')
        dimensions = (receipt.state.width, receipt.state.height, receipt.image_width, receipt.image_height)
        if scene.kind == 'tutorial':
            return scene.tutorial_target(target_id, *dimensions, client_point=client_point)
        if scene.kind == 'map':
            return scene.map_target(target_id, *dimensions, client_point=client_point)
        if scene.kind == 'dialogue':
            if target_id == 'dialogue:next':
                return scene.automatic_next_target(*dimensions, client_point=client_point)
            return scene.dialogue_choice_target(target_id, *dimensions, client_point=client_point)
        raise GuardError('This scene does not certify the requested semantic input.')

    def observe_text(self, wait_seconds=1.0, expected=None, *, full=False, adaptive=False,
                     _deadline=None, mode=None, _zone_exit=False, assist=None):
        with self.lock:
            previous_mode = self.text_mode
            try:
                self._set_assist(assist)
                if mode is not None:
                    if type(mode) is not str or mode not in ('standard', 'accessible', 'compact'):
                        raise GuardError('Use standard, accessible or compact text mode.')
                    if mode != previous_mode:
                        self._reset_display_history(attachment=False)
                        self.text_mode = mode
                return self._observe_text_impl(wait_seconds, expected, full=full, adaptive=adaptive, _deadline=_deadline,
                                               _zone_exit=_zone_exit)
            except Exception as exc:
                self.receipt = None
                # A valid preference still applies to the next text-capable
                # screen. No image-only or failed read can mint an input token.
                if not isinstance(exc, ImageSceneRequired):
                    self.text_mode = previous_mode
                self._reset_text_history()
                if expected is None and isinstance(exc, GuardError) and self.pending_release is None:
                    error = ImageSceneRequired if isinstance(exc, ImageSceneRequired) else GuardError
                    note = (f" Text mode is {self.text_mode} for the next supported screen."
                            if mode is not None else "")
                    raise error(f"{exc}{note} No token remains. Use observe() for a fresh image and token.") from exc
                raise

    def _observe_text_impl(self, wait_seconds=1.0, expected=None, *, full=False, adaptive=False, _deadline=None, _zone_exit=False):
        """Observe settled live combat/dialogue/menu; same one-use input guard."""
        with self.lock:
            previous_receipt = self.receipt
            action_from = self._elision_action_from
            self._elision_action_from = None
            self.receipt = None
            state = self._ready(expected)
            if type(full) is not bool:
                raise GuardError('full must be a JSON boolean.')
            # Only an explicit full request replays historical end-turn events.
            # Accessible mode repeats current descriptions on every successor.
            describe_all = full or self.text_mode == 'accessible'
            # A moving export timestamp proves liveness, not semantic progress.
            # Only post-action reads extend their soft wait while that live
            # producer keeps publishing. A dead/stale exporter gets no extension.
            limit = POST_ACTION_TEXT_WAIT_CAP_SECONDS if adaptive else wait_seconds
            started = self.clock()
            if _deadline is not None:
                limit = min(limit, max(0.0, _deadline - started))
            last_live = 0.0
            marker = None
            attempts = math.ceil(limit / 0.10) + 1
            for attempt in range(attempts):
                try:
                    snapshot = self._read_combat(state)
                    break
                except GuardError as exc:
                    # Only a certified map exit has a known interstitial between
                    # zones. Ordinary image routes still return immediately.
                    if isinstance(exc, ImageSceneRequired) and not _zone_exit:
                        raise
                    elapsed = max(self.clock() - started, attempt * 0.10)
                    if adaptive:
                        current_scene = self._scene(state)
                        if current_scene is not None:
                            current_marker = (current_scene.session_id, current_scene.ms)
                            if marker is None or (current_marker[0] == marker[0] and current_marker[1] > marker[1]):
                                marker, last_live = current_marker, elapsed
                    if (attempt == attempts - 1 or elapsed >= limit
                            or (elapsed >= wait_seconds and
                                (not adaptive or elapsed - last_live >= POST_ACTION_TEXT_STALL_SECONDS))):
                        self._reset_text_history()
                        raise
                    self.backend.sleep(min(0.10, max(0.0, limit - elapsed)))
                    self._ready(state)
            self._ready(state)
            self.frame_sequence += 1
            token = secrets.token_urlsafe(12)
            self.receipt = Receipt(token, state, self.clock(),
                                   self._snapshot_version(snapshot),
                                   coordinate_scale=self.coordinate_scale,
                                   text_kind=getattr(snapshot, 'kind', 'combat'), origin='text',
                                   rendered_version=self._rendered_version(snapshot))
            prepared = None
            map_prepared = None
            text = snapshot.text
            proof = self._snapshot_version(snapshot)
            data = getattr(snapshot, 'data', None) or {}
            combat_id = data.get('combat_id')
            continuous = False
            if self.receipt.text_kind == 'combat' and combat_id:
                uninterrupted = (action_from is not None and action_from == self._last_text_proof)
                repeated = (previous_receipt is not None and
                            previous_receipt.origin == 'text' and
                            previous_receipt.combat_version == proof and
                            proof == self._last_text_proof)
                continuous = bool(uninterrupted or repeated)
                prepared = self.text_history.prepare(snapshot,
                    context=(snapshot.session_id, combat_id),
                    continuous=continuous, full=describe_all,
                    compact_intents=self.text_mode == 'compact',
                    now_ms=snapshot.heartbeat_ms, include_rules=False)
                text = prepared.source_prefix + prepared.text
            else:
                self._reset_text_history()
                if self.receipt.text_kind == 'menu':
                    text = _menu_text(data['menu'], True, include_rules=False,
                                      reward_certified='reward_epoch' in data)
            # Only prose is reused. The current snapshot still supplies the
            # complete receipt identity, readiness, viewport and native targets.
            if self.receipt.text_kind == 'map' or describe_all:
                native_map = data.get('map', {}) if self.receipt.text_kind == 'map' else {}
                context = ((snapshot.session_id, native_map.get('topology_id', native_map.get('map_id')))
                           if self.receipt.text_kind == 'map' else None)
                map_prepared = self.map_text_history.prepare(snapshot, context=context, full=describe_all)
                if self.receipt.text_kind == 'map':
                    text = map_prepared.text
            rules = data.get('rules')
            if self.receipt.text_kind == 'menu':
                rules = data.get('menu', {}).get('rules')
            rules_prepared = self.rule_text_history.prepare(rules,
                context=(snapshot.session_id, data.get('producer_pid', state.pid)), full=describe_all)
            if rules_prepared.text:
                text += '\n' + rules_prepared.text
            environment = data.get('_visible_environment') if self.receipt.text_kind == 'combat' else None
            environment_key = None
            if environment:
                environment_key = (snapshot.session_id, combat_id, data.get('turn'), environment)
                if describe_all or not combat_id or environment_key != self._last_environment:
                    text += '\n' + environment
            # Keep position limits visible while the player decides each move.
            if self.receipt.text_kind == 'combat':
                for hint in ('_visible_walls', '_visible_forcefields'):
                    if data.get(hint):
                        text += '\n' + data[hint]
            speech_context = (snapshot.session_id, combat_id)
            speech = data.get('_visible_speech', ()) if self.receipt.text_kind == 'combat' else ()
            previous = self._last_speech[1] if self._last_speech[0] == speech_context else ()
            if speech:
                # Draw order only. Show a scope note once for multiple delivered lines.
                visible = [line for line in speech if describe_all or line not in previous]
                if len(visible) > 1:
                    text += '\nBUBBLES visible together (speaking order unknown)'
                for line in visible:
                    text += '\n' + line
            assist_reminders = None
            # 2026-11-09 diet: fixed coaching strings dropped (protocol lives
            # in the tool description); client size unchanged per status().
            result = {
                "frame_token": token, "expires_after_seconds": self.receipt.expires_after_seconds,
                "observation": "live_" + self.receipt.text_kind + "_text",
                "state_seq": snapshot.seq,
                "text": text,
                "coordinate_scale": self.coordinate_scale,
                "image_width": self.receipt.image_width,
                "image_height": self.receipt.image_height,
            }
            if self.receipt.rendered_version is not None:
                result['semantic_seq'] = data['semantic_seq']
            if self.receipt.text_kind == 'combat':
                try:
                    scene = self._hand_scene(self.receipt)
                    targets = self._hand_targets(self.receipt, scene)
                    ui_cards = scene.data['hand_ui']['cards']
                    if targets:
                        result['hand_targets'] = targets
                        # Display-only hint from the matched current native
                        # hand. The formatter abbreviates only exact ordered
                        # equality; this never changes card input authority.
                        hand = data.get('hand')
                        if type(hand) is list and all(type(card) is dict and
                                type(card.get('id')) is int for card in hand):
                            result['_targetable_hand_ids'] = [card['id'] for card in hand]
                except GuardError:
                    ui_cards = ()  # The rest of the combat text remains useful.
                if self.assist_enabled:
                    # Reuse only the exact reminder from a delivered frame of
                    # this fight. Always recompute aim, incoming and movement.
                    previous_order = previous_repair = ''
                    last = self._last_assist
                    if (continuous and not describe_all and last and last[0] == speech_context
                            and snapshot.seq in (last[1], last[1] + 1)):
                        previous_order, previous_repair = last[2:]
                    guide, order = prepare_combat_assist(self._assist_hand(data, ui_cards), previous_order)
                    repair = render_boss_repair(data)
                    if combat_id and (order or repair):
                        assist_reminders = (speech_context, snapshot.seq, order, repair)
                    if guide:
                        result['text'] += '\n' + guide
                    if repair and repair != previous_repair:
                        result['text'] += '\n' + repair
            elif snapshot.data:
                try:
                    scene = self._scene(state)
                    if scene is not None and scene.authority_digest == snapshot.digest:
                        if self.receipt.text_kind == 'dialogue':
                            result['dialogue_targets'] = scene.dialogue_targets(state.width, state.height,
                                self.receipt.image_width, self.receipt.image_height)
                            dialogue = scene.data['dialogue']
                            if dialogue.get('illustration') == 'fault_screen' and dialogue['choices']:
                                self.receipt = replace(self.receipt, story_picture=True)
                            result['advance_ready'] = dialogue.get('auto_next') is True
                            if not result['advance_ready']:
                                result['advance_blocked'] = dialogue.get('auto_next_reason', 'no_native_next_proof')
                        elif self.receipt.text_kind == 'tutorial':
                            target = 'tutorial:' + scene.data['tutorial']['action']
                            result['tutorial_target'] = scene.tutorial_target(
                                target, state.width, state.height, self.receipt.image_width,
                                self.receipt.image_height)
                        elif self.receipt.text_kind == 'menu':
                            result['menu_targets'] = scene.menu_targets(state.width, state.height,
                                self.receipt.image_width, self.receipt.image_height)
                            binding = scene.reward_binding
                            if binding is not None:
                                self.receipt = replace(self.receipt, reward_binding=binding,
                                                       reward_ids=reward_wait_ids(scene.data['menu']))
                        elif self.receipt.text_kind == 'map':
                            exits = tuple(node['id'] for node in scene.data['map']['nodes']
                                          if node['enabled'] and node['type'] == 'exit')
                            self.receipt = replace(self.receipt, zone_exits=exits)
                            result['map_targets'] = scene.map_targets(state.width, state.height,
                                self.receipt.image_width, self.receipt.image_height)
                            checkpoint = map_checkpoint(scene.data['map'], result['map_targets'])
                            if checkpoint:
                                # Local to the attachment, independent of geometry and
                                # frame tokens. Never expose native identity or process IDs.
                                if self._checkpoint_map is None or self._checkpoint_map[0] != context:
                                    self._checkpoint_map = (context, secrets.token_hex(6))
                                result['map_checkpoint'] = {**checkpoint, 'ref': self._checkpoint_map[1]}
                except SceneStateError:
                    pass  # Text remains available; do not guess viewport geometry.
                if self._is_setup(snapshot):
                    # Never advertise a selection until every enabled control has
                    # a matching point on the same verified native menu.
                    enabled = tuple(item['id'] for item in data['menu']['items'] if item['enabled'])
                    if (not enabled or scene is None or not scene.ready
                            or (scene.session_id, scene.authority_seq, scene.authority_digest)
                                != self.receipt.combat_version
                            or tuple(t['id'] for t in result.get('menu_targets', ())) != enabled):
                        raise ImageSceneRequired("Crew controls changed or are unavailable. Use observe().")
                if self._is_title(snapshot):
                    # A title text receipt is narrower than an image receipt. The
                    # displayed subset must agree with the live, clickable boxes.
                    ids = tuple(item['id'] for item in data['menu']['items'])
                    if (not self.assist_enabled or not ids or scene is None or not scene.ready
                            or (scene.session_id, scene.authority_seq, scene.authority_digest)
                                != self.receipt.combat_version
                            or tuple(t['id'] for t in result.get('menu_targets', ())) != ids):
                        raise ImageSceneRequired("Title controls changed or could not be verified. Use observe().")
                    self.receipt = replace(self.receipt, title_controls=ids)
                    if 'title:continue' in ids:
                        result['text'] += ('\nContinue resumes an unfinished run. After a completed run it may open '
                                           'crew selection (Begin Timeloop). Save + Exit closes the game. '
                                           'No run result is shown here.')
                    result['text'] += '\nUse target_id here. For other controls use observe().'
            addition, resolution_key = self._prepare_resolution(state, full=full, force=full)
            if addition is not None:
                result['last_end_turn_resolution'] = addition
            self._ready(state)
            if prepared is not None:
                self.text_history.commit(prepared)
                self._last_text_proof = proof
            if map_prepared is not None:
                self.map_text_history.commit(map_prepared)
            self.rule_text_history.commit(rules_prepared)
            self._last_speech = (speech_context, speech)
            self._last_environment = environment_key
            self._last_assist = assist_reminders
            text_kind = self.receipt.text_kind
            self._observation_authority(result)
            # Only a fresh, validated text summary can contribute a flight.
            # Bind to the exact outgoing token, including frames returned by actions.
            self._flight_result = None
            if (text_kind == 'menu' and result.get('frame_token') and
                    data.get('menu', {}).get('route') == 'RunSummaryRoute' and
                    data['menu'].get('ready') and data['menu'].get('run_result')):
                self._flight_result = (token, deepcopy(data['menu']['run_result']))
            self._last_text_frame = deepcopy(result)
            record_observation(result, full_text=snapshot.text, compact_text=text,
                               scene_kind=text_kind,
                               seq_kind='combat' if text_kind == 'combat' else 'scene',
                               seq=snapshot.seq, authority_valid=self.receipt is not None,
                               elision=text != snapshot.text)
            self._commit_resolution(resolution_key)
            return result

    def story_picture(self, reply):
        """Illustrate a rare choice without replacing its native text receipt."""
        with self.lock:
            receipt = self.receipt
            if (receipt is None or not receipt.story_picture or self.text_mode == 'compact'
                    or receipt.text_kind != 'dialogue' or receipt.origin != 'text'
                    or receipt.rendered_version is None
                    or reply.get('frame', {}).get('frame_token') != receipt.token):
                return None
            state = receipt.state
            try:
                # Same window and rendered geometry on both sides of capture.
                # A missed illustration must not turn an accepted input into an error.
                self._ready(state)
                self._validate_combat_receipt(receipt)
                png = self.backend.capture(state)
                self._ready(state)
                self._validate_combat_receipt(receipt)
                return prepare_frame(png, (state.width, state.height), receipt.coordinate_scale).png
            except Exception:
                return None

    def _dialogue_hover_picture(self, incoming, x, y):
        """Certify the hovered choice, never the existence or content of a tooltip."""
        prior = self._last_text_frame or {}
        if (incoming.origin != 'text' or incoming.text_kind != 'dialogue'
                or incoming.rendered_version is None or incoming.combat_version is None
                or prior.get('frame_token') != incoming.token):
            return None
        matches = [choice for choice in prior.get('dialogue_targets', {}).get('choices', ())
                   if choice['at'] == [x, y]]
        if len(matches) != 1:
            return None
        choice = matches[0]
        state = incoming.state
        point = self._client_point(incoming, x, y)
        dimensions = state.width, state.height, incoming.image_width, incoming.image_height
        last_ms = -1

        def check():
            nonlocal last_ms
            self._ready(state)
            scene = self._scene(state)
            if (scene is None or scene.kind != 'dialogue' or not scene.ready or scene.ms < last_ms
                    or (scene.session_id, scene.authority_seq, scene.authority_digest) != incoming.combat_version
                    or self._rendered_version(scene) != incoming.rendered_version):
                raise GuardError('Dialogue choice or viewport changed or unavailable during hover.')
            target = scene.dialogue_choice_target(choice['id'], *dimensions, client_point=point)
            self._point(state, *point)
            if (target['at'] != [x, y] or self.backend.pointer_position() !=
                    (state.rect[0] + point[0], state.rect[1] + point[1])):
                raise GuardError('Pointer moved off the observed dialogue choice during hover.')
            fresh = scene.ms > last_ms
            last_ms = scene.ms
            return fresh

        # Dialogue backgrounds can animate continuously. Require three distinct
        # publications after the normal hover delay, even when the pixels match.
        after_delay = int(self.wall_clock() * 1000)
        publications = 0
        for sample in range(STABILITY_MAX_SAMPLES):
            if check() and last_ms > after_delay:
                publications += 1
                if publications == 3:
                    break
            if sample + 1 < STABILITY_MAX_SAMPLES:
                self.backend.sleep(STABILITY_INTERVAL)
        else:
            raise GuardError('Fresh dialogue frames unavailable after hover.')

        # Bracket the image with the same native choice, actual pointer and
        # window. Only a new, matching text receipt can accompany these pixels.
        png = self.backend.capture(state)
        check()
        image = prepare_frame(png, (state.width, state.height), incoming.coordinate_scale)
        frame = self.observe_text(wait_seconds=0, expected=state)
        current = self.receipt
        if (current is None or current.text_kind != 'dialogue' or current.token != frame.get('frame_token')
                or current.combat_version != incoming.combat_version
                or current.rendered_version != incoming.rendered_version
                or choice not in frame.get('dialogue_targets', {}).get('choices', ())):
            raise GuardError('Dialogue changed before the preview receipt was ready.')
        check()
        frame.update(stability_source='rendered_dialogue_choice', rendered_state_samples=publications)
        return frame, image.png

    _exit_check = ('Save + Exit requested. Check status for game_window_count=0. '
                   'Window closure alone cannot confirm a save. Do not replay the click.')

    def act_and_observe(self, action, frame_token, *, _deadline=None, **kwargs):
        """One guarded input and its successor observation, atomically per MCP call."""
        with self.lock:
            if action not in ("hover", "click", "key", "scroll"):
                raise GuardError("Only one supported game action is accepted.")
            incoming = self.receipt
            self._elision_action_from = (incoming.combat_version if incoming is not None
                and incoming.origin == 'text' and incoming.text_kind == 'combat' else None)
            closing = (isinstance(incoming, Receipt) and action == 'click'
                       and kwargs.get('target_id') == 'title:save_exit'
                       and 'title:save_exit' in incoming.title_controls)
            # A partial input transaction returns its recorded API outcome;
            # pre-input guards remain ordinary errors with no injected input.
            try:
                reply = getattr(self, action)(frame_token, **kwargs)
            except InputInterrupted as exc:
                if self.pending_release is not None:
                    exc.outcome.update(input_recovery_required=True,
                        input_recovery=self._recovery_metadata(),
                        next='Call recover_input before any further action, then observe again.')
                elif (action == "click" and exc.outcome.get('input_api_accepted') is True
                      and exc.outcome.get('input_progress', {}).get('release_api_accepted') is True
                      and exc.outcome.get('action_error', '').startswith("Cobalt Core must already be foreground")):
                    # Losing focus also happens when the user exits. Do not
                    # infer a successful exit from a completed button press.
                    exc.outcome['action_error'] = (
                        "Cobalt Core lost foreground. Check status before focusing. "
                        "After Save + Exit verify zero game windows. Do not replay the click.")
                if (closing and self.pending_release is None and exc.outcome.get('input_api_accepted') is True
                        and exc.outcome.get('input_progress', {}).get('release_api_accepted') is True):
                    if exc.outcome.get('action_error', '').startswith('Cobalt Core lost foreground'):
                        exc.outcome['action_error'] = 'Focus lost after Save + Exit input. The game may be closing.'
                    exc.outcome['next'] = self._exit_check
                return exc.outcome, None
            except GuardError:
                self._reset_text_history()
                raise
            if closing:
                # Never attach to a replacement or try another input at exit.
                # Only a separate status call can enumerate current windows.
                reply.update(next=self._exit_check, exit_requested=True)
                return reply, None
            try:
                self._ready(incoming.state)
                if action != "hover" and normalized_path(incoming.state.exe) == normalized_path(NICKEL_EXE):
                    try:
                        exiting = action == 'click' and kwargs.get('target_id') in incoming.zone_exits
                        metadata = self.observe_text(wait_seconds=POST_ACTION_TEXT_WAIT_SECONDS,
                                                     expected=incoming.state, adaptive=True, _deadline=_deadline,
                                                     **({'_zone_exit': True} if exiting else {}))
                        if kwargs.get('button') != 'right' or self.flip_state_available:
                            reply["frame"] = metadata
                            return reply, None
                    except GuardError:
                        if _deadline is not None:
                            raise  # Bounded advance stops; it never waits for an image fallback.
                        # A combat-bound action never bypasses an unsettled or
                        # unavailable combat export by issuing an image token.
                        scene = self._scene(incoming.state)
                        if (scene is not None and scene.kind in ('combat', 'dialogue', 'menu', 'map', 'tutorial')
                                and not self._is_title(scene) and not self._is_setup(scene)):
                            # Title and crew setup is image-capable even if the optional controls
                            # could not be bound or Assist is off.
                            raise
                        if incoming.combat_version is not None and scene is None:
                            raise
                self.backend.sleep(POST_CAPTURE_DELAY)
                self._ready(incoming.state)
                preview = self._dialogue_hover_picture(incoming, kwargs['x'], kwargs['y']) if action == 'hover' else None
                metadata, png = preview or self._observe_image(incoming.coordinate_scale, stable=True,
                                                               expected=incoming.state, hand_stability=action == 'hover')
                reply["frame"] = metadata
                return reply, png
            except Exception as exc:
                self.receipt = None
                self._reset_text_history()
                reply["post_observation_error"] = str(exc) or type(exc).__name__
                reply['observation_status'] = 'accepted_pending'
                reply['pending_reason'] = self._pending_reason(exc)
                reply['next'] = 'Observe again before deciding another action; do not replay this input.'
                if action == 'click' and kwargs.get('target_id') in incoming.zone_exits:
                    reply['next'] = ('Zone exit accepted. Wait for the title or fade to clear, then observe again. '
                                     'Do not repeat the click.')
                if action == 'hover' and reply['pending_reason']['code'] == 'visual_unsettled':
                    reply['next'] = ('Pointer moved. Use observe for a fresh image of the preview. '
                                     'Do not repeat the hover.')
                addition, key = self._prepare_resolution(incoming.state)
                if addition is not None:
                    try:
                        self._ready(incoming.state)
                        reply['last_end_turn_resolution'] = addition
                        self._commit_resolution(key)
                    except Exception:
                        pass  # Preserve the original accepted-pending outcome.
                return reply, None

    def advance(self, frame_token, until='choice', max_steps=ADVANCE_MAX_STEPS):
        """Only native, separately certified Next inputs; never a story choice."""
        if until != 'choice' or type(max_steps) is not int or not 1 <= max_steps <= ADVANCE_MAX_STEPS:
            raise GuardError('advance accepts until=choice and an integer step cap from 1 to 10.')
        with self.lock:
            receipt = self._peek_receipt(frame_token, allow_camera=True)
            reply = {'action': 'advance', 'until': 'choice', 'steps': []}
            if self._last_text_frame is not None:
                reply['start'] = deepcopy(self._last_text_frame)
            image = None
            final_frame = deepcopy(self._last_text_frame)
            deadline = self.clock() + ADVANCE_CALL_SECONDS
            reason = 'step_cap'
            for _ in range(max_steps):
                if deadline - self.clock() < CLICK_SETTLE_SECONDS + CLICK_HOLD_SECONDS + 0.10:
                    reason = 'call_limit'
                    break
                try:
                    receipt = self._peek_receipt(frame_token, allow_camera=True)
                    if receipt.origin != 'text' or receipt.text_kind != 'dialogue':
                        reason = 'scene_change'
                        if receipt.origin != 'text':
                            reply['stop_detail'] = 'advance requires a native dialogue text receipt; the current receipt is an image.'
                            if normalized_path(receipt.state.exe) != normalized_path(NICKEL_EXE):
                                reply['next'] = 'Vanilla Cobalt Core cannot certify automatic Next. Save and exit when ready, launch Start-Cobalt.ps1, then call observe_text and use its fresh dialogue frame_token.'
                            else:
                                reply['next'] = 'Call observe_text to obtain a native dialogue receipt, then call advance with its fresh frame_token. If the current scene is a choice, menu, map or combat, decide its input separately.'
                        else:
                            reply['stop_detail'] = 'The current receipt is native ' + receipt.text_kind + ' text; advance requires dialogue Next.'
                            reply['next'] = 'Decide the current scene input separately. After entering dialogue, call observe_text before advance.'
                        break
                    scene = self._scene(receipt.state)
                    if scene is None or scene.kind != 'dialogue' or not scene.ready:
                        raise GuardError('The current rendered dialogue is uncertain.')
                    if scene.data['dialogue']['choices']:
                        reason = 'choice'
                        break
                    self._semantic_target(receipt, 'dialogue:next')
                    before_version = receipt.combat_version
                    row = {'used_receipt': {'frame_token': frame_token,
                           'session_id': before_version[0],
                           'seq': receipt.rendered_version[0] if receipt.rendered_version else before_version[1],
                           'digest': before_version[2]}}
                    if receipt.rendered_version is not None:
                        row['used_receipt']['semantic_seq'] = before_version[1]
                    outcome, image = self.act_and_observe('click', frame_token,
                        target_id='dialogue:next', _deadline=deadline)
                    row['result'] = outcome
                    reply['steps'].append(row)
                    final_frame = outcome.get('frame')
                    if self.receipt is None or final_frame is None:
                        reason = 'uncertainty'
                        break
                    if self.receipt.combat_version == before_version:
                        # Identical successor content/identity is not proof of
                        # progression. Keep the audit, invalidate its token and
                        # never send a second click on this uncertain result.
                        outcome['successor_receipt_invalidated'] = True
                        self.receipt = None
                        self._reset_text_history()
                        reason = 'uncertainty'
                        break
                    frame_token = self.receipt.token
                    if self.receipt.text_kind != 'dialogue':
                        reason = 'scene_change'
                        break
                except (GuardError, SceneStateError) as exc:
                    self.receipt = None
                    self._reset_text_history()
                    reason = 'uncertainty'
                    reply['stop_detail'] = str(exc)
                    break
            reply['stop_reason'] = reason
            if self.receipt is not None and final_frame is not None and final_frame.get('frame_token') == self.receipt.token:
                reply['frame'] = final_frame
            elif reason == 'uncertainty':
                reply['next'] = 'Observe again before deciding another action; do not replay any recorded input.'
                last = reply['steps'][-1]['result'] if reply['steps'] else {}
                if (last.get('observation_status') == 'accepted_pending'
                        and last.get('input_api_accepted') is True and 'frame' not in last):
                    reply['next'] = ('Next accepted. No fresh scene confirmed. Use observe for an image. '
                                     'Do not replay any recorded input.')
            return reply, image

    def _peek_receipt(self, frame_token, *, allow_camera=False):
        self._assert_no_pending_release()
        receipt = self.receipt
        if receipt is None or not self._token_matches(receipt.token, frame_token):
            self.receipt = None
            self._reset_text_history()
            raise GuardError('No matching unused observation receipt. Observe again for a new token, even after a refusal.')
        age = self.clock() - receipt.at
        if age < 0 or age > receipt.expires_after_seconds:
            self.receipt = None
            self._reset_text_history()
            raise GuardError('Observation receipt expired; observe again.')
        try:
            self._ready(receipt.state)
            self._validate_combat_receipt(receipt, allow_camera=allow_camera)
        except GuardError:
            self.receipt = None
            self._reset_text_history()
            raise
        return receipt

    @staticmethod
    def _pending_reason(exc):
        message = str(exc) or type(exc).__name__
        lowered = message.lower()
        if any(word in lowered for word in ('foreground', 'overlap', 'modifier', 'window changed')):
            code = 'window_guard'
        elif 'visually stable' in lowered:
            code = 'visual_unsettled'
        elif any(word in lowered for word in ('not ready', 'not settled', 'synchronized')):
            code = 'successor_not_ready'
        elif any(word in lowered for word in ('unavailable', 'invalid', 'stale', 'postdate')):
            code = 'export_unavailable'
        else:
            code = 'successor_observation_failed'
        return {'code': code, 'message': message, 'input_replay_allowed': False}

    def _wait_for_reward(self, receipt):
        """No pointer movement or other input here. The one token is already spent.

        CardReward rotates previews every three seconds. Only a continuously
        certified offer may wait for its original exact active side to recur.
        Rebind BEFORE the ordinary pre-move and post-move validation chain.
        """
        session, first, _ = receipt.combat_version
        epoch, digest = receipt.reward_binding
        start = self.clock()
        latest = first
        for _ in range(81):
            self._ready(receipt.state)
            scene = self._scene(receipt.state)
            now = self.clock()
            if not 0 <= now - receipt.at <= FRAME_TTL or not 0 <= now - start <= 4:
                break
            if scene is None:
                raise GuardError("Reward scene unavailable. Observe again before choosing.")
            binding = scene.reward_binding
            if scene.session_id != session or binding is None or binding[0] != epoch:
                raise GuardError("Reward offer or input region changed. Observe again before choosing.")
            if scene.authority_seq < latest:
                raise GuardError("Reward sequence went backwards. Observe again.")
            latest = scene.authority_seq
            if scene.ready and binding[1] == digest:
                if latest == first:
                    return receipt
                return replace(receipt, combat_version=(session, latest, scene.authority_digest),
                               reward_rechecked=True)
            if latest == first:
                break
            self.backend.sleep(0.05)
        raise GuardError("Original reward preview unavailable. No click sent. Observe again or use a fresh image.")

    def _consume(self, frame_token, *, allow_camera=False, reward_id=None):
        self._assert_no_pending_release()
        receipt, self.receipt = self.receipt, None
        if receipt is None or not self._token_matches(receipt.token, frame_token):
            self._reset_text_history()
            raise GuardError("No matching unused observation receipt. Observe again for a new token, even after a refusal.")
        age = self.clock() - receipt.at
        if age < 0 or age > receipt.expires_after_seconds:
            raise GuardError("Observation receipt expired; observe again.")
        if receipt.title_controls and (not allow_camera or reward_id not in receipt.title_controls):
            raise GuardError("Use a current title target_id with a left click, or observe() for image controls.")
        if receipt.text_kind == 'tutorial' and not allow_camera:
            raise GuardError("Use the tutorial's single TARGET with target_id and a fresh receipt.")
        self._ready(receipt.state)
        if (type(reward_id) is str and receipt.reward_binding is not None
                and reward_id in receipt.reward_ids):
            receipt = self._wait_for_reward(receipt)
        self._validate_combat_receipt(receipt, allow_camera=allow_camera)
        return receipt

    @staticmethod
    def _token_matches(expected, supplied):
        # compare_digest(str, str) raises on Unicode. All generated tokens are
        # ASCII; invalid external shapes use the ordinary invalidation path.
        return (type(supplied) is str and supplied.isascii()
                and secrets.compare_digest(expected, supplied))

    def _validate_combat_receipt(self, receipt, *, allow_camera=False):
        if receipt.combat_version is not None:
            snapshot = self._read_combat(receipt.state, kind=receipt.text_kind)
            if self._snapshot_version(snapshot) != receipt.combat_version:
                label = "Combat" if receipt.text_kind == 'combat' else "Rendered scene"
                raise GuardError(label + " changed since the text observation; observe again.")
            if (receipt.rendered_version is not None and not allow_camera
                    and self._rendered_version(snapshot) != receipt.rendered_version):
                raise GuardError('Rendered geometry changed. No input sent. Observe again, then use the new token and any matching target_id.')

    def _point(self, state, x, y):
        if type(x) is not int or type(y) is not int:
            raise GuardError("Client coordinates must be integer pixels.")
        if not (0 <= x < state.width and 0 <= y < state.height):
            raise GuardError("Coordinates must remain inside the observed client image.")
        if not self.backend.target_matches(state, x, y):
            raise GuardError("The target pixel belongs to another window; input refused.")

    @staticmethod
    def _client_point(receipt, x, y):
        if type(x) is not int or type(y) is not int:
            raise GuardError("Image coordinates must be integer pixels.")
        if not (0 <= x < receipt.image_width and 0 <= y < receipt.image_height):
            raise GuardError("Coordinates must remain inside the observed client image.")
        # Match nearest-neighbor source sampling, including odd client sizes.
        # For even half-size images this is exactly 2*x+1, 2*y+1.
        return ((2 * x + 1) * receipt.state.width // (2 * receipt.image_width),
                (2 * y + 1) * receipt.state.height // (2 * receipt.image_height))

    def _hold(self, state, seconds):
        # Recheck during held input; finally blocks always release on failure.
        remaining = seconds
        while remaining > 0:
            amount = min(remaining, 0.01)
            self.backend.sleep(amount)
            remaining -= amount
            self._ready(state)

    def _pointer_at(self, state, x, y):
        expected = (state.rect[0] + x, state.rect[1] + y)
        if self.backend.pointer_position() != expected:
            raise GuardError("The pointer moved during the action; click cancelled. Observe again.")
        self._point(state, x, y)

    def hover(self, frame_token: str, x: int, y: int):
        with self.lock:
            receipt = self._consume(frame_token)
            state = receipt.state
            x, y = self._client_point(receipt, x, y)
            self._point(state, x, y)
            self._ready(state)
            self._validate_combat_receipt(receipt)
            with input_transaction('hover', self._record_interrupted_input) as tx:
                tx.pointer(lambda: self.backend.move(state.rect[0] + x, state.rect[1] + y))
                self.backend.sleep(0.20)
                self._ready(state)
                self._point(state, x, y)
            return self._action_reply("hover")

    def click(self, frame_token: str, x: int | None = None, y: int | None = None,
              button: Literal['left', 'right'] = 'left', card_id: int | None = None,
              target_id: str | None = None):
        with self.lock:
            eligible = button == 'left' and card_id is None and x is None and y is None
            receipt = self._consume(frame_token, allow_camera=target_id is not None,
                                    reward_id=target_id if eligible else None)
            state = receipt.state
            if button not in ('left', 'right'):
                raise GuardError("Only left or right game mouse buttons are accepted.")
            menu_target = None
            if target_id is not None:
                if (type(target_id) is not str or not 1 <= len(target_id) <= 256
                        or card_id is not None or x is not None or y is not None):
                    raise GuardError("Use one observed target_id, card_id, or image x/y, never combine them.")
                if button != 'left':
                    raise GuardError("Rendered menu target_id accepts only a left click.")
                if receipt.text_kind == 'combat' and receipt.combat_version is not None:
                    raise GuardError("target_id cannot select a combat hand card. Observe again. "
                                     "Use click(frame_token=..., card_id=N) with the current targetable HAND ID as an integer.")
                if receipt.origin == 'image':
                    raise GuardError("No click sent. This image token is spent. For target_id, call observe_text() "
                                     "and use its new frame_token with a target_id shown there.")
                try:
                    menu_target = self._semantic_target(receipt, target_id)
                except SceneStateError as exc:
                    raise GuardError(str(exc)) from exc
                x, y = self._client_point(receipt, *menu_target['at'])
            elif card_id is not None:
                if type(card_id) is not int or x is not None or y is not None:
                    raise GuardError("Use one integer card_id or image x/y, never both.")
                if receipt.origin == 'text' and receipt.text_kind == 'menu':
                    raise GuardError("card_id is for combat HAND cards. This menu needs target_id. "
                                     "Token spent. Call observe_text again, then click the exact TARGET with the new token.")
                try:
                    card = self._hand_scene(receipt).card(card_id)
                except SceneStateError as exc:
                    raise GuardError(str(exc)) from exc
                if button == 'right' and not card.get('right_click_available', False):
                    raise GuardError("This rendered card has no verified flip target.")
                x, y = card['target_client']['x'], card['target_client']['y']
            elif target_id is None:
                x, y = self._client_point(receipt, x, y)
            self._point(state, x, y)
            self._ready(state)
            with input_transaction('click', lambda: self._record_interrupted_input(
                    state, ('mouse', button), tx)) as tx:
                tx.pointer(lambda: self.backend.move(state.rect[0] + x, state.rect[1] + y))
                moved_ms = int(self.wall_clock() * 1000)
                self.backend.sleep(CLICK_SETTLE_SECONDS)
                self._ready(state)
                self._point(state, x, y)
                self._ready(state)
                self._pointer_at(state, x, y)
                self._validate_combat_receipt(receipt, allow_camera=menu_target is not None)
                if menu_target is not None:
                    try:
                        current = self._semantic_target(receipt, target_id, after_ms=moved_ms,
                                                        client_point=(x, y))
                    except SceneStateError as exc:
                        raise GuardError(str(exc)) from exc
                    if receipt.rendered_version is None and current != menu_target:
                        raise GuardError("The menu target moved; observe before retrying.")
                if card_id is not None:
                    try:
                        current = self._hand_scene(receipt, after_ms=moved_ms).card(card_id)
                    except SceneStateError as exc:
                        raise GuardError(str(exc)) from exc
                    if button == 'right' and not current.get('right_click_available', False):
                        raise GuardError("The card is no longer a verified flip target.")
                    box = current['client_safe_box']
                    if not (box['x'] <= x < box['x'] + box['w'] and box['y'] <= y < box['y'] + box['h']):
                        raise GuardError("The card moved out from under the pointer; observe before retrying.")
                if receipt.reward_binding is not None and not 0 <= self.clock() - receipt.at <= FRAME_TTL:
                    raise GuardError("Reward receipt expired before button-down. Observe again.")
                try:
                    tx.down(lambda: self.backend.mouse_down() if button == 'left' else self.backend.mouse_down(button='right'))
                    self._hold(state, CLICK_HOLD_SECONDS)
                finally:
                    tx.release(lambda: self.backend.mouse_up() if button == 'left' else self.backend.mouse_up(button='right'))
            return self._action_reply(
                "click", settle_ms=round(CLICK_SETTLE_SECONDS * 1000),
                hold_ms=round(CLICK_HOLD_SECONDS * 1000),
                **({'button': 'right'} if button == 'right' else {}),
                **({'reward_preview_rechecked': True} if receipt.reward_rechecked else {}),
            )

    def key(self, frame_token: str, name: str, hold_ms: int = 70):
        with self.lock:
            receipt = self._consume(frame_token)
            state = receipt.state
            if name not in KEYS:
                raise GuardError("Unsupported game key; no arbitrary codes or text are accepted.")
            if type(hold_ms) is not int or not 30 <= hold_ms <= 200:
                raise GuardError("Key hold must be an integer from 30 to 200 milliseconds.")
            self._ready(state)
            self._validate_combat_receipt(receipt)
            with input_transaction('key', lambda: self._record_interrupted_input(
                    state, ('key', name), tx)) as tx:
                try:
                    tx.down(lambda: self.backend.key_down(name))
                    self._hold(state, hold_ms / 1000)
                finally:
                    tx.release(lambda: self.backend.key_up(name))
            return self._action_reply("key", name=name, hold_ms=hold_ms)

    def scroll(self, frame_token: str, x: int, y: int, notches: int):
        """One bounded vertical wheel event at a fresh receipt-image point."""
        with self.lock:
            receipt = self._consume(frame_token)
            state = receipt.state
            if type(notches) is not int or not 1 <= abs(notches) <= SCROLL_MAX_NOTCHES:
                raise GuardError('Scroll notches must be a nonzero integer from -10 to 10; positive is down.')
            x, y = self._client_point(receipt, x, y)
            self._point(state, x, y)
            self._ready(state)
            with input_transaction('scroll', self._record_interrupted_input) as tx:
                tx.pointer(lambda: self.backend.move(state.rect[0] + x, state.rect[1] + y))
                self.backend.sleep(CLICK_SETTLE_SECONDS)
                self._ready(state)
                self._pointer_at(state, x, y)
                self._validate_combat_receipt(receipt)
                tx.wheel(lambda: self.backend.wheel(notches))
                self._ready(state)
            return self._action_reply('scroll', notches=notches)


class NativeBackend:
    """Win32 implementation bound to one verified game process/window lifetime."""

    @staticmethod
    def diagnostics():
        return {
            "platform": "windows",
            "pointer": "Win32 SetCursorPos",
            "mouse_buttons": "Win32 SendInput with left/right MOUSEINPUT down/up",
            "mouse_wheel": "Win32 SendInput with vertical MOUSEEVENTF_WHEEL; positive public notches scroll down",
            "keyboard": "Win32 SendInput with KEYBDINPUT scan-code down/up",
            "focus": "Explicit fixed-game ShowWindow(SW_RESTORE if minimized) and SetForegroundWindow; no synthetic input",
            "capture": "Pillow ImageGrab of the visible game client rectangle",
            "game_delivery": "Not observed by these APIs; verify by comparing game observations.",
        }

    def __init__(self):
        if sys.platform != "win32":
            raise GuardError("This game bridge requires Windows.")
        from ctypes import wintypes as w
        self.w = w
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.dwm = ctypes.WinDLL("dwmapi", use_last_error=True)
        self.callback_type = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        self._configure()
        try:
            self.user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except AttributeError:
            self.user.SetProcessDPIAware()
        self._discover()

    def _discover(self):
        """Find one owner-started game; discovery never focuses or sends input."""
        candidates = []

        def visit(hwnd, unused):
            if self.user.IsWindowVisible(hwnd) and not self.user.GetWindow(hwnd, 4):
                try:
                    pid = self._pid(hwnd)
                    exe, started = self._process_details(pid)
                    if (is_game_exe(exe) and self.user.IsWindow(hwnd)
                            and self._pid(hwnd) == pid and self.user.IsWindowVisible(hwnd)
                            and not self.user.GetWindow(hwnd, 4)):
                        candidates.append((int(hwnd), pid, exe, started))
                except GuardError:
                    pass
            return True

        if not self._enum(visit):
            raise GuardError("Unable to enumerate the owner-started Cobalt Core windows.")
        if len(candidates) != 1:
            raise GuardError("Expected exactly one owner-started Cobalt Core window; found " + str(len(candidates)) + ".")
        self.hwnd, self.pid, self.exe, self.process_started_ticks = candidates[0]
        self._bound_process()
        if not self.user.IsWindowVisible(self.hwnd) or self.user.GetWindow(self.hwnd, 4):
            raise GuardError("The discovered Cobalt Core window changed before attachment; observe again.")

    def _configure(self):
        w, u, k = self.w, self.user, self.kernel
        signatures = {
            "IsWindowVisible": ([w.HWND], w.BOOL), "IsWindow": ([w.HWND], w.BOOL),
            "IsIconic": ([w.HWND], w.BOOL), "IsChild": ([w.HWND, w.HWND], w.BOOL),
            "GetWindow": ([w.HWND, w.UINT], w.HWND),
            "GetAncestor": ([w.HWND, w.UINT], w.HWND),
            "GetForegroundWindow": ([], w.HWND),
            "SetForegroundWindow": ([w.HWND], w.BOOL),
            "ShowWindow": ([w.HWND, ctypes.c_int], w.BOOL),
            "GetWindowThreadProcessId": ([w.HWND, ctypes.POINTER(w.DWORD)], w.DWORD),
            "GetClientRect": ([w.HWND, ctypes.POINTER(w.RECT)], w.BOOL),
            "GetWindowRect": ([w.HWND, ctypes.POINTER(w.RECT)], w.BOOL),
            "ClientToScreen": ([w.HWND, ctypes.POINTER(w.POINT)], w.BOOL),
            "WindowFromPoint": ([w.POINT], w.HWND),
            "GetCursorPos": ([ctypes.POINTER(w.POINT)], w.BOOL),
            "GetAsyncKeyState": ([ctypes.c_int], w.SHORT),
            "SetCursorPos": ([ctypes.c_int, ctypes.c_int], w.BOOL),
            "MapVirtualKeyW": ([w.UINT, w.UINT], w.UINT),
            "EnumWindows": ([self.callback_type, w.LPARAM], w.BOOL),
        }
        for name, (args, result) in signatures.items():
            function = getattr(u, name)
            function.argtypes, function.restype = args, result
        if hasattr(u, "SetProcessDpiAwarenessContext"):
            u.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            u.SetProcessDpiAwarenessContext.restype = w.BOOL
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.OpenProcess.restype = w.HANDLE
        k.CloseHandle.argtypes = [w.HANDLE]
        k.CloseHandle.restype = w.BOOL
        k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        k.QueryFullProcessImageNameW.restype = w.BOOL
        k.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
        k.GetProcessTimes.restype = w.BOOL
        self.dwm.DwmGetWindowAttribute.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]
        self.dwm.DwmGetWindowAttribute.restype = ctypes.c_long

        class Mouse(ctypes.Structure):
            _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD),
                        ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class Keyboard(ctypes.Structure):
            _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
                        ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class Hardware(ctypes.Structure):
            _fields_ = [("uMsg", w.DWORD), ("wParamL", w.WORD), ("wParamH", w.WORD)]

        class Payload(ctypes.Union):
            _fields_ = [("mi", Mouse), ("ki", Keyboard), ("hi", Hardware)]

        class Input(ctypes.Structure):
            _anonymous_ = ("payload",)
            _fields_ = [("type", w.DWORD), ("payload", Payload)]

        self.Mouse, self.Keyboard, self.Input = Mouse, Keyboard, Input
        u.SendInput.argtypes = [w.UINT, ctypes.POINTER(Input), ctypes.c_int]
        u.SendInput.restype = w.UINT

    def _enum(self, visit):
        # Keep callback alive through the synchronous EnumWindows call.
        callback = self.callback_type(visit)
        return bool(self.user.EnumWindows(callback, 0))

    def _pid(self, hwnd):
        pid = self.w.DWORD()
        if not self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)):
            raise GuardError("Unable to identify the game window's process.")
        return pid.value

    def _path(self, pid):
        return self._process_details(pid)[0]

    def _process_details(self, pid):
        """Read image and full creation time from the same process handle."""
        handle = self.kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            raise GuardError("Unable to verify the game process image.")
        try:
            size = self.w.DWORD(32768)
            text = ctypes.create_unicode_buffer(size.value)
            if not self.kernel.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size)):
                raise GuardError("Unable to verify the game executable path.")
            created, exited, kernel, user = (self.w.FILETIME() for _ in range(4))
            if not self.kernel.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                               ctypes.byref(kernel), ctypes.byref(user)):
                raise GuardError("Unable to verify the game process start time.")
            ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime
            return text.value, ticks
        finally:
            self.kernel.CloseHandle(handle)

    def _bound_process(self):
        """Verify attachment identity without inspecting readiness or changing UI."""
        if not self.user.IsWindow(self.hwnd) or self._pid(self.hwnd) != self.pid:
            raise GuardError("The attached game exited or its window was replaced; observe again to attach.")
        exe, started = self._process_details(self.pid)
        if (not is_game_exe(exe) or normalized_path(exe) != normalized_path(self.exe)
                or started != self.process_started_ticks
                or not self.user.IsWindow(self.hwnd) or self._pid(self.hwnd) != self.pid):
            raise GuardError("The attached game process lifetime changed; observe again to attach.")
        return exe, started

    def attachment_identity(self):
        exe, started = self._bound_process()
        return self.pid, self.hwnd, normalized_path(exe), started

    def attachment_alive(self):
        """Foreground loss, occlusion and minimization do not end attachment."""
        try:
            self._bound_process()
        except GuardError:
            return False
        return True

    def _client_rect(self):
        rect = self.w.RECT()
        if not self.user.GetClientRect(self.hwnd, ctypes.byref(rect)):
            raise GuardError("Unable to read the game client geometry.")
        start, end = self.w.POINT(rect.left, rect.top), self.w.POINT(rect.right, rect.bottom)
        if not self.user.ClientToScreen(self.hwnd, ctypes.byref(start)) or not self.user.ClientToScreen(
            self.hwnd, ctypes.byref(end)
        ):
            raise GuardError("Unable to map the game client geometry.")
        return start.x, start.y, end.x, end.y

    def process_started_ms(self, pid):
        if pid != self.pid:
            raise GuardError("Process start time is available only for the attached game.")
        _, ticks = self._bound_process()
        return ticks // 10000 - 11644473600000

    def _occluded(self, region):
        occluded = False
        found_game = False

        def visit(hwnd, unused):
            nonlocal occluded, found_game
            if int(hwnd) == self.hwnd:
                found_game = True
                return False  # Only windows ABOVE the game in Z order matter.
            if not self.user.IsWindowVisible(hwnd) or self.user.IsIconic(hwnd):
                return True
            cloaked = self.w.DWORD()
            result = self.dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
            if result == 0 and cloaked.value:
                return True
            other = self.w.RECT()
            if not self.user.GetWindowRect(hwnd, ctypes.byref(other)):
                occluded = True  # Fail closed if a visible upper window cannot be inspected.
                return False
            if max(region[0], other.left) < min(region[2], other.right) and max(
                region[1], other.top
            ) < min(region[3], other.bottom):
                occluded = True
                return False
            return True

        self._enum(visit)
        # An incomplete enumeration or a now-invisible target is not proof
        # of an unobscured client. Also fails closed on EnumWindows failure.
        return occluded or not found_game

    def snapshot(self):
        exe, started = self._bound_process()
        rect = self._client_rect()
        foreground = self.user.GetForegroundWindow()
        root = self.user.GetAncestor(foreground, 2) if foreground else 0
        return State(
            self.pid, self.hwnd, exe, rect, int(root or 0),
            bool(self.user.IsIconic(self.hwnd)), self._occluded(rect),
            tuple(name for name, code in (
                ("Shift", 0x10), ("Ctrl", 0x11), ("Alt", 0x12),
                ("Left Windows", 0x5B), ("Right Windows", 0x5C),
            ) if self.user.GetAsyncKeyState(code) & 0x8000),
            started,
        )

    def request_focus(self, expected):
        # Revalidate immediately before each fixed-HWND window-management call.
        # No synthetic clicks/keys, AttachThreadInput, or arbitrary app lookup.
        current = self.snapshot()
        if current.identity != expected.identity or not is_game_exe(current.exe):
            raise GuardError("The bound game changed before the focus request.")
        CobaltController._validate_modifiers(current)
        if current.minimized:
            self.user.ShowWindow(self.hwnd, 9)  # SW_RESTORE, only the bound game.
        current = self.snapshot()
        if current.identity != expected.identity or not is_game_exe(current.exe):
            raise GuardError("The bound game changed before foreground activation.")
        CobaltController._validate_modifiers(current)
        return bool(self.user.SetForegroundWindow(self.hwnd))

    def target_matches(self, state, x, y):
        point = self.w.POINT(state.rect[0] + x, state.rect[1] + y)
        target = self.user.WindowFromPoint(point)
        return bool(target and (int(target) == self.hwnd or self.user.IsChild(self.hwnd, target)))

    def capture(self, state):
        from PIL import ImageGrab
        try:
            image = ImageGrab.grab(bbox=state.rect, all_screens=True)
            if image.size != (state.width, state.height):
                raise GuardError("Capture dimensions did not match the game client.")
            output = io.BytesIO()
            image.save(output, format="PNG")
            return output.getvalue()
        except GuardError:
            raise
        except Exception as exc:
            raise GuardError("Game capture failed: " + type(exc).__name__) from exc

    def move(self, x, y):
        if not self.user.SetCursorPos(x, y):
            raise KnownInputRejection("Windows refused the game-pointer move.")

    def pointer_position(self):
        point = self.w.POINT()
        if not self.user.GetCursorPos(ctypes.byref(point)):
            raise GuardError("Unable to verify the current pointer position.")
        return point.x, point.y

    def _send(self, value):
        if self.user.SendInput(1, ctypes.byref(value), ctypes.sizeof(value)) != 1:
            raise KnownInputRejection("Windows accepted zero input events.")

    def mouse_down(self, button='left'):
        value = self.Input(type=0)
        value.mi = self.Mouse(0, 0, 0, 0x0008 if button == 'right' else 0x0002, 0, 0)
        self._send(value)

    def mouse_up(self, button='left'):
        value = self.Input(type=0)
        value.mi = self.Mouse(0, 0, 0, 0x0010 if button == 'right' else 0x0004, 0, 0)
        self._send(value)

    def wheel(self, notches):
        # The public verb uses positive-down, matching ordinary scroll APIs.
        # Win32 wheel data uses positive-up; preserve signed LONG bits in DWORD.
        value = self.Input(type=0)
        value.mi = self.Mouse(0, 0, (-notches * 120) & 0xFFFFFFFF, 0x0800, 0, 0)
        self._send(value)

    def _key(self, name, up):
        virtual, extended = KEYS[name]
        scan = self.user.MapVirtualKeyW(virtual, 0)
        if not scan:
            raise KnownInputRejection("Windows could not map the allowed game key; no key-down was sent.")
        value = self.Input(type=1)
        value.ki = self.Keyboard(0, scan, 0x0008 | (0x0001 if extended else 0) | (0x0002 if up else 0), 0, 0)
        self._send(value)

    def key_down(self, name):
        self._key(name, False)

    def key_up(self, name):
        self._key(name, True)

    def control_down(self, kind, name):
        """Sample only the known interrupted key/button; never emit input."""
        if kind == 'key' and name in KEYS:
            virtual = KEYS[name][0]
        elif kind == 'mouse' and name in ('left', 'right'):
            virtual = 0x01 if name == 'left' else 0x02
        else:
            raise GuardError('Unknown interrupted control; recovery refused.')
        value = self.user.GetAsyncKeyState(virtual)
        # Zero also documents inaccessible/inactive-desktop or access failure;
        # it cannot prove a control is up. Nonzero + clear MSB is sampled-up.
        if value == 0:
            return None
        return bool(value & 0x8000)

    @staticmethod
    def sleep(seconds):
        time.sleep(seconds)


def make_server(controller_factory=None, verbose=False, flight_recorder=None, *,
                pilot_root=None, binding=None):
    """Construct MCP tools without touching the game until a tool is called."""
    from mcp.server.fastmcp import FastMCP, Image
    root = pilot_root or _rig_config.root
    pilot = profiles.selected(root)
    if binding != (pilot.binding if pilot else None):
        raise profiles.ProfileError(profiles.MISMATCH)
    log = None
    if pilot:
        from journal_tools import PilotLog, JournalMCP
        log = PilotLog(root, pilot)
    server_type = JournalMCP if pilot else FastMCP
    server = server_type("cobalt_game", instructions=(
        "Owner-authorized Cobalt Core game controls only. Keep all game content faithful. "
        "Observe, then use a one-use frame_token for exactly one action. "
        "Action replies include the next observation in frame when available; use frame.frame_token next. "
        "If post_observation_error appears, input was API-accepted; game effect still needs fresh observation. Never retry it blindly. "
        "If action_error appears, input_progress records attempted/accepted/unknown events; no new token is issued. "
        "Neither acceptance nor an error proves game consumption; inspect a fresh state before retrying. "
        "Pointer x/y use the latest receipt's image_width/image_height; the bridge applies coordinate_scale. "
        "Normal images are half resolution; full detail is optional. Text viewport=[image_width,image_height,coordinate_scale] is authoritative for that receipt; status is only a snapshot. Text retains the last image's scale, initially 1. "
        "Use the explicit focus tool to foreground only the bound Cobalt window. "
        "After a game relaunch, status, focus, observe and observe_text can automatically attach to the new verified game lifetime; no MCP reconnect is needed. Old action receipts never transfer. "
        "If Windows refuses focus or game state validation fails, ask the owner to restore the game. "
        "These tools do not disable provider safeguards."
        f" Verified combat text receipts last up to {COMBAT_TEXT_TTL:g}s, all others {FRAME_TTL:g}s. "
        "Use each once. If rejected, observe again before acting. Input API acceptance never proves game effect. "
        "Use click(button='right') to flip; click(card_id=N) targets the observed current hand card without guessing fan slots. "
        "scroll(frame_token,x,y,notches) sends one vertical wheel event at a receipt-image point; positive notches scroll down, negative up, maximum 10 either way. It returns the successor; inspect it before any further input. "
        "Rendered menus expose target_id for one current enabled choice. Dialogue choices expose IDs in dialogue_targets.choices, such as dialogue:choice:2; advance still stops at every choice. accepted_pending means API acceptance without a ready successor receipt; observe, never replay. "
        "Combat text can elide unchanged rules, parts, piles and midrow inventory; call observe_text(full=true) after any context fold/compaction or pilot handoff within this MCP session, and whenever earlier full state is unavailable. Compact can point back to identical same-turn enemy intents. Every mode keeps hand names and upgrades. Repeated SOURCE/path/timing explanations can be omitted within a continuous combat; active overheat warnings remain explicit. targetable=hand means the complete current ordered hand IDs shown in HAND are targetable, not necessarily affordable; full=true restores explicit ID lists. "
        "MIDROW DELTA names its prior served state sequence; apply only those changes or request full=true if that baseline is unavailable. Enemy path-now annotations describe the current board; midrow acts before enemy intents and results may differ. "
        "last_end_turn_resolution is descriptive observed past-turn context, including defeat; it never grants input authority or predicts damage. It normally appears once per record. status repeats its compact view without an image; observe_text(full=true) or observe(detail='full') repeats all retained events. On image-only defeat scenes use status or a full image observation. Observed-during labels are native call context, not guaranteed leaf causes; omitted events and coverage gaps are explicit. "
        "advance delegates only individually receipted native dialogue Next inputs, at most 10; inspect every returned line and stop reason before deciding again. start_text keeps the incoming line; a step's frame_ref=frame points to the single outer final frame. receipt_format=advance-v1 uses receipt_session plus receipt_columns to name every step receipt; intermediate_frame_defaults apply only to steps[].result.frame. All lines, coordinates and proofs remain reconstructible with receipt_format.expand_advance. It never chooses story options or combat actions. "
        "Standard and Accessible can illustrate a fault-screen story choice alongside its text. Use that same text token and choice ID. Compact keeps the scene cue only. "
        "observe(crop=[x,y,w,h]) is a receiptless read-only view and invalidates older tokens."
        + (" Your optional private pilot journal survives game exits. Treat old entries and images as memories only. "
           "Only a current game observation authorizes input." if pilot else "")
    ), log_level="WARNING")
    attachments = AttachmentManager(controller_factory=(controller_factory or
        (lambda: CobaltController(NativeBackend()))))
    # Explicit controller injection is a simulation seam. Tests may opt into a
    # temporary recorder, but never pollute the real flight ledger by default.
    recorder = flight_recorder if flight_recorder is not None else FlightRecorder(
        DEFAULT_STATS_PATH if controller_factory is None else None)
    if log:
        log.register(server, attachments.lock, recorder, attachments)

    def dispatched(tool, operation, **options):
        # Keep native exception text (including local filenames) out of MCP errors.
        try:
            return _dispatched(tool, operation, **options)
        except (GuardError, profiles.ProfileError) as exc:
            raise GuardError(public_error(str(exc))) from None
        except Exception:
            raise GuardError("Local operation interrupted. Check status and observe before continuing. "
                             "Do not replay an input.") from None

    def _dispatched(tool, operation, *, allow_attach=False, unavailable=False, compact_hand=True,
                   journal=False):
        # Keep one lifetime for the entire outer call, including all advance
        # steps and successor acquisition. Only fresh read/focus entries attach.
        with attachments.lock, recorder.call(tool) as stats:
            if tool != 'recover_input':
                profiles.require_current(root, pilot)
            controller = None
            try:
                controller = attachments.get(allow_attach=allow_attach)
                if pilot and tool != 'recover_input':
                    # The owner-selected journal uses Play-Test.cmd with this installation's Nickel.
                    # Window verification alone still cannot attest which save was chosen.
                    if normalized_path(controller.backend.snapshot().exe) != normalized_path(NICKEL_EXE):
                        raise GuardError("A pilot is selected. Close vanilla Cobalt and use Play-Test.cmd.")
                value = operation(controller)
            except GuardError as exc:
                if not unavailable:
                    raise
                value = {"bound": False, "ready": False, "reason": str(exc)}
            if tool == 'status':
                if value.get('reason') == 'Expected exactly one owner-started Cobalt Core window; found 0.':
                    value['game_window_count'] = 0
                value = {**value, 'bridge_version': BRIDGE_VERSION,
                         'flight_recorder': recorder.status()}
                if log:
                    value['journal'] = log.status()
            flight = getattr(controller, '_flight_result', None) if log else None
            compact_hand = compact_hand and getattr(controller, 'text_mode', None) != 'accessible'
            if isinstance(value, tuple):
                reply, png = value
                rendered = format_public_result(reply, verbose=verbose, compact_hand=compact_hand)
                if journal and not verbose and png is None:
                    if pilot:
                        rendered = journal_advance(rendered, directory=pilot.directory / 'dialogue-receipts')
                    else:
                        rendered = journal_advance(rendered)
                if png is None and tool in ('advance', 'click', 'key') and isinstance(controller, CobaltController):
                    png = controller.story_picture(reply)
                if log:
                    log.decorate(rendered, png, flight, source=tool)
                public = json.dumps(rendered, ensure_ascii=False, separators=(',', ':'))
                result = [public]
                if png is not None:
                    result.append(Image(data=png, format='png'))
                stats.returned(public, image_bytes=() if png is None else (png,))
                return result
            result = format_public_result(value, verbose=verbose, compact_hand=compact_hand)
            if log and isinstance(result, dict):
                log.decorate(result, result=flight)
            stats.returned(result)
            return result

    @server.tool()
    def focus() -> dict:
        """Explicitly restore/foreground only the verified Cobalt window; no game keys/clicks."""
        return dispatched('focus', lambda controller: controller.focus(), allow_attach=True)

    @server.tool()
    def status() -> dict:
        """Read readiness, text mode, Assist and the last observed end-turn resolution. The first Nickel status includes a reading guide. No screenshot, focus change, or input authority."""
        return dispatched('status', lambda controller: controller.status(),
                          allow_attach=True, unavailable=True)

    @server.tool()
    def recover_input() -> dict:
        """Recover only a previously interrupted key/button release. Sends matching up only to the original foreground game, or clears after sampling a manual release. No replay, new down or pointer movement; observe again after recovery."""
        return dispatched('recover_input', lambda controller: controller.recover_input())

    @server.tool(structured_output=False)
    def observe(detail: Literal["normal", "full"] = "normal", crop: tuple[int, int, int, int] | None = None,
                assist: StrictBool | None = None) -> list:
        """Game image. Half-size by default; full also repeats all retained end-turn events. Crop x/y/w/h uses this detail, returns a view only and invalidates previous tokens. Optional assist=true adds pixel bounds, text aim and title controls for this attachment."""
        return dispatched('observe', lambda controller: controller.observe(detail, crop=crop, **({} if assist is None else {'assist': assist})),
                          allow_attach=True)

    @server.tool(description=f"""Nickel text with one-use token. Combat allows up to {COMBAT_TEXT_TTL:g}s, other screens {FRAME_TTL:g}s. Refresh after any refusal. Mode and assist persist independently. A valid mode on an image-only screen applies to the next supported screen. assist=true shows firing paths, blockers, incoming cannon damage and verified title controls. Use observe for profiles. Begin Timeloop supports crew, ship, difficulty and START RUN target IDs when verified. Failed reads void old tokens. Standard keeps names and full enemy intents. Accessible repeats current rules, names and IDs. Compact may reference identical same-turn intents. Every mode keeps card names, upgrades and IDs in hand. full=true restores all rules, target IDs and end-turn events once, useful after context loss. targetable='hand' means every current HAND ID has a click point. Check energy separately. x is world column.""")
    def observe_text(full: bool = False, mode: Literal['standard', 'accessible', 'compact'] | None = None,
                     assist: StrictBool | None = None) -> dict:
        return dispatched('observe_text', lambda controller: controller.observe_text(full=full, mode=mode, **({} if assist is None else {'assist': assist})),
                          allow_attach=True, compact_hand=not full)

    @server.tool(structured_output=False)
    def advance(frame_token: str, until: Literal['choice'] = 'choice', max_steps: StrictInt = ADVANCE_MAX_STEPS,
                receipts: Literal['inline', 'file'] = 'inline') -> list:
        """Requires fresh native dialogue text under Nickel. At most 10 separately receipted dialogue Next clicks. Stop at a choice, scene change, uncertainty or cap. Read frame.text for intervening speech and current scene. On interruption read dialogue_history and observe again. Default inline uses advance-v1 and expand_advance. Optional receipts='file' saves complete successful step records including dialogue locally in dialogue-receipts/ beside the bridge and returns the transcript, current frame and file reference. Never chooses options or combat actions."""
        return dispatched('advance', lambda controller: controller.advance(
            frame_token, until=until, max_steps=max_steps), journal=receipts == 'file')

    def action_result(action, frame_token, **kwargs):
        return dispatched(action, lambda controller: controller.act_and_observe(
            action, frame_token, **kwargs))

    @server.tool(structured_output=False)
    def hover(frame_token: str, x: int, y: int) -> list:
        """Hover one receipt-image pixel. A verified dialogue choice center returns a fresh text receipt and image, even on animated backgrounds. Other hovers return an image receipt. No additional action."""
        return action_result("hover", frame_token, x=x, y=y)

    @server.tool(structured_output=False)
    def click(frame_token: str, x: int | None = None, y: int | None = None,
              button: Literal['left', 'right'] = 'left', card_id: int | None = None,
              target_id: str | None = None) -> list:
        """One game click and successor. Choose one of image x/y, card_id or target_id. For a combat HAND card use card_id=N with an integer from targetable (use HAND IDs when targetable='hand'). Right button flips a flippable hand card. Menu cards, rewards, dialogue and maps use the exact printed target_id. Even a refused click spends the token. For CAT tutorials click the sole tutorial:... TARGET, including a highlighted card, with target_id. Never batch or replay accepted_pending."""
        return action_result("click", frame_token, x=x, y=y, button=button, card_id=card_id,
                             target_id=target_id)

    @server.tool(structured_output=False)
    def key(frame_token: str, name: Literal["left", "right", "up", "down", "enter", "space", "esc", "tab", "a", "d", "q", "e"], hold_ms: int = 70) -> list:
        """One game key and fresh frame. Space ends the turn. A/D use evade. Q/E spend one droneshift moving ALL movable midrow left/right. No repeats/modifiers."""
        return action_result("key", frame_token, name=name, hold_ms=hold_ms)

    @server.tool(structured_output=False)
    def scroll(frame_token: str, x: StrictInt, y: StrictInt, notches: StrictInt) -> list:
        """One vertical game wheel event and fresh frame. x/y use the current receipt image; notches is -10..-1 or 1..10, positive down. No horizontal scroll, repeat or automatic selection; never replay accepted_pending."""
        return action_result('scroll', frame_token, x=x, y=y, notches=notches)

    return server


def main(argv=None, controller_factory=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pilot', help='Local pilot binding generated by Choose-Pilot.cmd.')
    parser.add_argument('--verbose', action='store_true', help='Include full diagnostics and hashes in MCP observation/action envelopes.')
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--status", action="store_true", help="Read process/window metadata once; no image or input.")
    operation.add_argument("--focus", action="store_true", help="Explicitly foreground only the verified Cobalt window; then observe again in the MCP session.")
    args = parser.parse_args(argv)
    if args.status or args.focus:
        try:
            current = profiles.selected(_rig_config.root)
            if args.pilot != (current.binding if current else None):
                raise profiles.ProfileError(profiles.MISMATCH)
            controller = controller_factory() if controller_factory else CobaltController(NativeBackend())
            try:
                result = controller.focus() if args.focus else controller.status()
            except GuardError as exc:
                result = controller.status()
                result.update(ready=False, reason=str(exc))
        except (GuardError, profiles.ProfileError) as exc:
            result = dict(bound=False, ready=False, reason=public_error(str(exc)))
        except Exception:
            result = dict(bound=False, ready=False, reason="Local operation interrupted. Check game window and setup.")
        result["operation"] = "focus" if args.focus else "status"
        if args.focus:
            result["next"] = "Call MCP observe again before any game action; a one-shot focus command creates no frame receipt."
        print(json.dumps(format_public_result(result, verbose=args.verbose), indent=2))
        return 0 if result["ready"] else 2
    try:
        server = make_server(controller_factory, verbose=args.verbose, binding=args.pilot)
    except profiles.ProfileError as exc:
        parser.exit(2, str(exc))
    server.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
