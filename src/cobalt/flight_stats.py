"""Passive numeric accounting for one dispatched outer MCP call per JSONL row.

Hooks inspect values only while computing lengths and allowlisted numeric facts.
They never retain arguments, tokens, text, images, hashes, paths or errors. This
module has no controller, OS input, observation, receipt or retry capabilities.
All instrumentation and file failures are fail-open and counted in status().

``public_text_chars`` measures exact Python string characters when a tool
returns a string; dicts use canonical JSON (ensure_ascii=False, sorted keys,
compact separators, no NaN). PNG bytes are counted separately and excluded.
Returned frames are serialization occurrences, including verbose duplicates;
references are not frames. New observations come only from explicit hooks.
Primitive input counts mean the requested action: pointer for hover, action
down for click/key. Pointer placement and release remain separate operations.
"""
from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import threading
import time
import uuid


SCHEMA = "cobalt.flight_stats.v1"
DEFAULT_STATS_PATH = Path(__file__).with_name("flight-stats.jsonl")
_ACTIVE: ContextVar[CallStats | None] = ContextVar("cobalt_flight_stats", default=None)
_TOOLS = frozenset(("focus", "status", "observe", "observe_text", "hover", "click", "key", "scroll", "advance", "recover_input",
                    "read_journal", "write_journal", "journal_photo"))
_SCENES = frozenset(("combat", "dialogue", "menu", "map", "tutorial", "image", "unknown"))
_SEQUENCES = frozenset(("combat", "scene", "frame", "none", "unknown"))
_ACTIONS = frozenset(("hover", "click", "key", "scroll"))
_OPERATIONS = (
    ("pointer", "pointer_move_attempted", "pointer_move_api_accepted"),
    ("down", "button_or_key_down_attempted", "button_or_key_down_api_accepted"),
    ("release", "release_attempted", "release_api_accepted"),
    ("wheel", "wheel_attempted", "wheel_api_accepted"),
)


def _label(value, allowed, default="unknown"):
    return value if type(value) is str and value in allowed else default


def _integer(value):
    return value if type(value) is int and value >= 0 else None


def _tri(value):
    return value if type(value) is bool else None


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _empty_input():
    return {
        "transactions": 0, "input_attempted": False, "down_attempted": False,
        "primitive_count": 0, "accepted": 0, "rejected": 0, "unknown": 0,
        "actions": {action: 0 for action in sorted(_ACTIONS)},
        "operations": {name: {"attempted": 0, "accepted": 0, "rejected": 0, "unknown": 0}
                       for name, _, _ in _OPERATIONS},
    }


def _frames(value):
    """Walk only known envelope containers; frame_ref/start_ref are not followed."""
    if type(value) is not dict:
        return
    observed = value.get("observation")
    text_kind = value.get("kind")
    if type(observed) is str and observed.startswith("live_") and observed.endswith("_text"):
        text_kind = observed[5:-5]
    text_observation = (text_kind in ("combat", "dialogue", "menu", "map", "tutorial") and
                        type(value.get("text")) is str and
                        type(value.get("state_seq")) is int)
    if ("frame_token" in value or "frame_sequence" in value or
            value.get("view_only") is True or text_observation):
        yield value
    for name in ("frame", "start"):
        child = value.get(name)
        if type(child) is dict:
            yield from _frames(child)
    steps = value.get("steps")
    if type(steps) is list:
        for step in steps:
            if type(step) is dict:
                yield from _frames(step.get("result"))


def _envelopes(value):
    if type(value) is not dict:
        return
    yield value
    steps = value.get("steps")
    if type(steps) is list:
        for step in steps:
            if type(step) is dict:
                yield from _envelopes(step.get("result"))


class FlightRecorder:
    """A fixed local append sink; callers may inject a temporary path in tests."""

    def __init__(self, path=DEFAULT_STATS_PATH, *, clock=time.perf_counter):
        self._path = path
        self._clock = clock
        self._session = uuid.uuid4().hex
        self._lock = threading.Lock()
        self._calls = 0
        self._rows = 0
        self._errors = 0

    def _failed(self):
        try:
            with self._lock:
                self._errors += 1
        except Exception:
            pass

    def call(self, tool):
        return CallStats(self, tool)

    def status(self):
        """Diagnostics for an explicit status path, never a compact action reply."""
        with self._lock:
            return {"schema": SCHEMA, "enabled": self._path is not None,
                    "logger_session": self._session,
                    "calls_started": self._calls, "rows_written": self._rows,
                    "logging_errors": self._errors}

    def _write(self, row):
        if self._path is None:
            return
        # Serialize before opening: an accounting bug cannot leave a partial
        # serialization in the file. Never retry a failed append.
        line = _canonical(row) + "\n"
        with self._lock:
            with open(self._path, "a", encoding="utf-8", newline="\n") as stream:
                written = stream.write(line)
                if written != len(line):
                    raise OSError("Incomplete statistics append")
            self._rows += 1


class CallStats:
    def __init__(self, recorder, tool):
        self._recorder = recorder
        self._tool = _label(tool, _TOOLS, "other")
        self._token = None
        self._finished = False
        self._entered = False
        self._call_id = None
        self._started = None
        self._utc = None
        self._observations = []
        self._input = _empty_input()
        self._returned = {
            "public_text_chars": 0, "public_text_blocks": 0,
            "public_text_metric": "none", "image_count": 0, "image_bytes": 0,
            "public_frame_count": 0, "public_observation_text_count": 0,
            "public_observation_text_chars": 0,
        }
        self._public_outcome = None

    def __enter__(self):
        try:
            if self._entered:
                return self
            self._entered = True
            with self._recorder._lock:
                self._recorder._calls += 1
                self._call_id = self._recorder._calls
            self._started = self._recorder._clock()
            self._utc = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            self._token = _ACTIVE.set(self)
        except Exception:
            self._recorder._failed()
        return self

    def __exit__(self, exception_type, exception, traceback):
        # Restore the previous collector even if finalization itself breaks.
        try:
            self.finish(exception)
        finally:
            try:
                if self._token is not None:
                    _ACTIVE.reset(self._token)
                    self._token = None
            except Exception:
                self._recorder._failed()
        return False

    def returned(self, value, *, image_bytes=()):
        """Account the final public value without storing its contents.

        Pass a string for exact wire characters, a dict for canonical-JSON
        characters, or a list/tuple of string/dict text blocks. Pass raw PNG
        byte strings separately. Calling again replaces, rather than doubles,
        the public accounting; observation/input hooks are unaffected.
        """
        if self._finished:
            return
        try:
            metrics = dict(self._returned)
            for key in metrics:
                metrics[key] = "none" if key == "public_text_metric" else 0
            blocks = value if type(value) in (list, tuple) else (value,)
            kinds = set()
            outcome = None
            for block in blocks:
                if type(block) is str:
                    chars, kind = len(block), "exact_string_chars"
                    try:
                        envelope = json.loads(block)
                    except (ValueError, TypeError):
                        envelope = None
                elif type(block) is dict:
                    chars, kind = len(_canonical(block)), "canonical_json_chars"
                    envelope = block
                else:
                    continue
                metrics["public_text_chars"] += chars
                metrics["public_text_blocks"] += 1
                kinds.add(kind)
                for frame in _frames(envelope):
                    metrics["public_frame_count"] += 1
                    text = frame.get("text")
                    if type(text) is str:
                        metrics["public_observation_text_count"] += 1
                        metrics["public_observation_text_chars"] += len(text)
                for item in _envelopes(envelope):
                    if item.get("bound") is False:
                        outcome = "unavailable"
                    elif item.get("bound") is True and item.get("ready") is False:
                        outcome = "not_ready"
                    start_text = item.get("start_text")
                    if type(start_text) is str:
                        metrics["public_observation_text_count"] += 1
                        metrics["public_observation_text_chars"] += len(start_text)
                    if item.get("observation_status") == "accepted_pending":
                        outcome = "accepted_pending"
                    elif outcome is None and item.get("stop_reason") == "uncertainty":
                        outcome = "uncertainty"
                    elif outcome is None and "action_error" in item:
                        outcome = "input_interrupted"
            metrics["public_text_metric"] = (next(iter(kinds)) if len(kinds) == 1
                                               else "mixed" if kinds else "none")
            for png in image_bytes:
                if type(png) in (bytes, bytearray):
                    metrics["image_count"] += 1
                    metrics["image_bytes"] += len(png)
            self._returned, self._public_outcome = metrics, outcome
        except Exception:
            self._recorder._failed()

    def observation(self, frame, *, full_text=None, compact_text=None,
                    scene_kind=None, seq_kind=None, seq=None,
                    authority_valid=None, elision=None):
        """Record a fresh observation; authority_valid means issued at creation.

        It never asserts current authority after later steps consume/invalidate
        that receipt. The log spells this field authority_issued explicitly.
        """
        if self._finished:
            return
        try:
            frame = frame if type(frame) is dict else {}
            if scene_kind is None:
                scene_kind = frame.get("kind")
                observed = frame.get("observation")
                if scene_kind is None and type(observed) is str and observed.startswith("live_") and observed.endswith("_text"):
                    scene_kind = observed[5:-5]
                if scene_kind is None and "frame_sequence" in frame:
                    scene_kind = "image"
            if seq is None:
                seq = frame.get("state_seq", frame.get("frame_sequence"))
            if seq_kind is None:
                seq_kind = ("frame" if scene_kind == "image" else
                            "combat" if scene_kind == "combat" else
                            "scene" if scene_kind in ("dialogue", "menu", "map", "tutorial") else "unknown")
            if compact_text is None:
                compact_text = frame.get("text")
            full_chars = len(full_text) if type(full_text) is str else None
            compact_chars = len(compact_text) if type(compact_text) is str else None
            self._observations.append({
                "index": len(self._observations) + 1,
                "scene_kind": _label(scene_kind, _SCENES),
                "seq_kind": _label(seq_kind, _SEQUENCES), "seq": _integer(seq),
                "authority_issued": _tri(authority_valid),
                "full_text_chars": full_chars, "compact_text_chars": compact_chars,
                "elided_text_chars": (max(0, full_chars - compact_chars)
                                       if full_chars is not None and compact_chars is not None else None),
                "elision": _tri(elision),
            })
        except Exception:
            self._recorder._failed()

    def input(self, action, progress):
        """Record each completed transaction once, including partial failures.

        Accept the input_outcome progress object, its outcome dict, or its
        input_progress dict. A false attempted flag contributes no primitive;
        an attempted operation with missing/nonboolean acceptance is unknown.
        """
        if self._finished:
            return
        try:
            if type(progress) is dict:
                progress = progress.get("input_progress", progress)
            get = progress.get if type(progress) is dict else lambda name: getattr(progress, name, None)
            operations = []
            for name, attempted, accepted in _OPERATIONS:
                if get(attempted) is True:
                    status = get(accepted)
                    label = "accepted" if status is True else "rejected" if status is False else "unknown"
                    operations.append((name, label))
            if not operations:
                return
            facts = self._input
            facts["transactions"] += 1
            facts["input_attempted"] = True
            action = _label(action, _ACTIONS)
            primary = ("pointer" if action == "hover" else "wheel" if action == "scroll"
                       else "down" if action in ("click", "key") else None)
            for name, label in operations:
                facts["operations"][name]["attempted"] += 1
                facts["operations"][name][label] += 1
                if name == primary:
                    facts["primitive_count"] += 1
                    facts[label] += 1
                    facts["actions"][action] += 1
                if name == "down":
                    facts["down_attempted"] = True
        except Exception:
            self._recorder._failed()

    def _outcome(self, exception):
        facts = self._input
        operation_accepted = sum(operation["accepted"] for operation in facts["operations"].values())
        operation_unknown = sum(operation["unknown"] for operation in facts["operations"].values())
        input_category = None
        if facts["unknown"] or (not facts["primitive_count"] and operation_unknown):
            input_category = "input_unknown"
        elif ((facts["primitive_count"] and not facts["accepted"]) or
              (facts["input_attempted"] and not operation_accepted)):
            input_category = "input_rejected"
        if exception is not None:
            # Class names are matched only to fixed categories, never logged.
            names = {base.__name__ for base in type(exception).__mro__}
            if facts["input_attempted"]:
                return input_category or "input_interrupted"
            if names.intersection(("GuardError", "KnownInputRejection", "InputInterrupted")):
                return "pre_input_refusal" if self._tool in _ACTIONS or self._tool == "advance" else "observation_failure"
            return "internal_error"
        if input_category is not None:
            return input_category
        return self._public_outcome or "success"

    def finish(self, exception=None):
        if self._finished:
            return
        self._finished = True
        try:
            elapsed = (self._recorder._clock() - self._started) * 1000 if self._started is not None else 0
            duration = round(max(0.0, elapsed), 3)
            if not isinstance(duration, (int, float)) or not math.isfinite(duration):
                duration = 0
            row = {
                "schema": SCHEMA, "utc": self._utc,
                "logger_session": self._recorder._session, "call_id": self._call_id,
                "tool": self._tool, "duration_ms": duration,
                "outcome": self._outcome(exception), **self._returned,
                "new_observation_count": len(self._observations),
                "observations": self._observations, "input": self._input,
            }
            self._recorder._write(row)
        except Exception:
            self._recorder._failed()


def record_observation(frame, **details):
    try:
        call = _ACTIVE.get()
        if call is not None:
            call.observation(frame, **details)
    except Exception:
        # Even a malformed instrumentation hook cannot affect the game path.
        pass


def record_input(action, progress):
    try:
        call = _ACTIVE.get()
        if call is not None:
            call.input(action, progress)
    except Exception:
        pass
