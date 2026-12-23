"""One guest-side controller for a fresh, operator-selected ITB campaign flight.

The trusted runner and this process must be the only writers. The runner owns
the game and capture. We never execute flight files or read the save/history.
Closing before the first request releases the claim. Otherwise a new controller
requires a fresh flight, including after timeout, crash or lost transport.
"""
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import stat
import struct
import threading
import time
import zlib


_CLAIM = ".itb-relay-owner"
_TIMEOUT = 140
# Time to inspect a view and decide. The execution budget in _controls
# still applies independently after the player submits a batch.
_FRESH = 300
_CONFIG = "Select one fresh, unoccupied, ready ITB campaign flight."
_STOP = "ITB session stopped. Delivery may be uncertain. Do not retry. Ask the operator to inspect the game."
_INVALID = "Invalid ITB arguments. Check the tool schema and allowed game controls."
_KEYS = "1 2 3 Escape space Return r q w e z Tab".split()
_SCREENS = (
    "battle deployment profile inventory shop pilot rewards region_preview island_unlocked "
    "headquarters campaign_map menu main_menu hangar difficulty victory statistics pilot_select "
    "end_turn_confirmation shop_confirmation sell_pilot_confirmation seismic_warning"
).split()


def _cost(token):
    """Validate a player token and budget seconds for the runner's waits/checks."""
    if type(token) is not str or not 1 <= len(token) <= 38:
        raise ValueError(_INVALID)
    if token in _KEYS or re.fullmatch("[hr]?[0-7]{2}", token):
        return 0.5
    if token.startswith("ui") and token[2:] in _SCREENS:
        return 4
    if re.fullmatch("(at|ready)[0-2][0-7]{2}|spent[0-2]|check[1-9]", token):
        return 9
    if re.fullmatch("turn[1-9]", token):
        return 49
    if re.fullmatch("w[0-9]{1,4}", token) and int(token[1:]) <= 8000:
        return int(token[1:]) / 1000
    if re.fullmatch("[hr]?[0-9]{1,3},[0-9]{1,3}|d([0-9]{1,3},){3}[0-9]{1,3}", token):
        coords = map(int, token.lstrip("hrd").split(","))
        if all(v < (768, 432)[i % 2] for i, v in enumerate(coords)):
            if token == "73,53":  # End Turn may trigger an additional probe.
                return 5
            return 2 if token.startswith("d") else 0.5
    raise ValueError(_INVALID)


def _controls(name, args):
    if type(args) is not dict:
        raise ValueError(_INVALID)
    if name == "itb_observe" and not args:
        return [], 0
    if name != "itb_act" or args.keys() != {"moment", "actions", "wait"}:
        raise ValueError(_INVALID)
    actions, wait = args["actions"], args["wait"]
    if (type(actions) is not list or not 1 <= len(actions) <= 30
            or type(wait) not in (int, float) or not 0 <= wait <= 15):
        raise ValueError(_INVALID)
    actions = actions.copy()
    cost = wait + sum(_cost(a) for a in actions)
    if (cost > 120 or any(a.startswith("turn") for a in actions[:-1])
            or sum(int(a[1:]) for a in actions if a.startswith("w") and a != "w") > 22000):
        raise ValueError("Split long batches. Keep wN waits within 22000 ms and turnN last.")
    return actions, wait


def _require(condition):
    if not condition:
        raise ValueError(_CONFIG)


def _unlinked(path):
    info = path.lstat()
    _require(not stat.S_ISLNK(info.st_mode)
             and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return info


def _directory(folder):
    _require(isinstance(folder, Path) and folder.is_absolute() and ".." not in folder.parts
             and re.fullmatch("flight[0-9a-z]+", folder.name))
    if os.name == "nt":
        _require(not folder.anchor.startswith(("\\\\?", "\\\\."))
                 and not any(os.path.isreserved(part) for part in folder.parts[1:]))
    for path in (*reversed(folder.parents), folder):
        info = _unlinked(path)
        _require(stat.S_ISDIR(info.st_mode))
    return info


def _read(path, limit=4 * 1024 * 1024):
    before = _unlinked(path)
    _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit)
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        _require(os.path.samestat(before, opened) and opened.st_nlink == 1)
        data = stream.read(limit + 1)
    _require(len(data) <= limit and os.path.samestat(before, _unlinked(path)))
    return data


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _record(raw):
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    _require(type(obj) is dict)
    return obj


def _check_files(folder, last):
    """Reject stale replies, queued future requests and competing writers."""
    for entry in folder.iterdir():
        name = entry.name.casefold()
        _require(name != "done.json" and not name.endswith(".pending"))
        if name.endswith(".req") or re.fullmatch("[0-9]+(-[a-z]+)?[.](json|png)", name):
            number = name.split(".")[0].split("-")[0]
            _require(number.isascii() and number.isdigit() and number == f"{int(number):03}"
                     and int(number) <= last and name != "000.req")


def _inspect(folder):
    info = _directory(folder)
    _check_files(folder, 0)
    _require(not os.path.lexists(folder / _CLAIM))
    raw = _read(folder / "000.json")
    ready = _record(raw)
    pid = ready.get("pid")
    _require(ready.get("state") == "ready" and ready.get("campaign_schema") == "itb.campaign.v1"
             and type(pid) is int and 0 < pid <= 0xffffffff)
    return info, sha256(raw).digest(), pid


def validate_install(folder: Path) -> Path:
    """Check the operator-selected flight without creating or submitting anything."""
    try:
        _inspect(folder)
    except (OSError, ValueError, RecursionError, OverflowError):
        raise ValueError(_CONFIG) from None
    return folder


def _thumbnail(data):
    """Only the runner's 768x432 RGB PNG layout, no ancillary data or trailing bytes."""
    _require(data.startswith(bytes.fromhex("89504e470d0a1a0a")))
    offset = 8
    compressed = bytearray()
    while True:
        _require(offset + 12 <= len(data))
        size, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + size
        _require(end + 4 <= len(data)
                 and zlib.crc32(data[offset + 4:end]) == struct.unpack_from(">I", data, end)[0])
        payload = data[offset + 8:end]
        if offset == 8:
            _require(kind == b"IHDR" and payload == struct.pack(">IIBBBBB", 768, 432, 8, 2, 0, 0, 0))
        elif kind == b"IDAT":
            compressed.extend(payload)
        else:
            _require(kind == b"IEND" and size == 0 and end + 4 == len(data))
            break
        offset = end + 4
    stride = 768 * 3 + 1
    decoder = zlib.decompressobj()
    rows = decoder.decompress(compressed, stride * 432 + 1)
    _require(decoder.eof and not decoder.unused_data and len(rows) == stride * 432
             and all(f <= 4 for f in rows[::stride]))
    return base64.b64encode(data).decode("ascii")


def _view(reply):
    ui = reply.get("ui")
    _require(type(ui) is dict and type(ui.get("screen")) is str)
    screen = ui["screen"] if ui["screen"] in _SCREENS else "unknown"
    view = {"screen": screen}
    probe = reply.get("probe")
    if screen == "battle" and type(probe) is dict and not probe.get("pending") and "error" not in probe:
        board = probe.get("board")
        if (type(board) is dict and type(board.get("turn")) is int and 0 <= board["turn"] <= 9
                and type(board.get("busy")) is bool and type(board.get("player_turn")) is bool):
            view["board"] = {key: board[key] for key in ("turn", "busy", "player_turn")}
    return view


def _receipt(reply, request):
    _require(type(reply.get("n")) is int and reply["n"] == request["n"] and "exited" not in reply)
    started, finished = reply.get("started"), reply.get("finished")
    _require(type(started) in (int, float) and type(finished) in (int, float)
             and request["at"] <= started <= finished <= time.time() and started - request["at"] <= 30)
    attempted, delivered, actions = reply.get("attempted"), reply.get("delivered"), request["actions"]
    if "error" in reply:
        _require(type(reply["error"]) is str and reply["error"]
                 and type(attempted) is list and type(delivered) is list
                 and attempted == actions[:len(attempted)] and delivered == attempted[:len(delivered)]
                 and len(attempted) - len(delivered) <= 1)
        message = "Observation unavailable. Ask the operator to check the game before observing again."
        if actions:
            message = (f"Stopped after {len(delivered)} of {len(actions)} controls were confirmed. "
                       "The last attempt may have taken effect. Observe before choosing new actions.")
        return {"isError": True, "content": [{"type": "text", "text": message}]}
    _require("capture_error" not in reply and attempted == delivered == actions)


class ItbGame:
    instructions = (
        "Start with itb_observe. Inspect the image after every batch. The optional board sample "
        "follows capture and may differ during animations. Use short batches and check the screen "
        "before committing. If a batch stops, observe again before deciding what to do."
    )
    tools = [
        {"name": "itb_observe",
         "description": "Get a fresh 768x432 Into the Breach image and one-use moment. Replaces the previous moment.",
         "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
        {"name": "itb_act",
         "description": (
             f"Use the latest moment within {_FRESH} seconds. Returns a fresh image and moment. "
             "Click XY board cell (0-7 each) or x,y image pixel (0-767,0-431). Prefix h to hover, "
             "r for right click. Drag dx,y,x,y. Keys " + " ".join(_KEYS) +
             ". Wait wN in ms (0-8000 each, 22000 total). Check atSXY or readySXY, spentS "
             "(slot S=0-2), checkN, or wait for turnN (N=1-9, turnN last). Keep batches short. "
             "Check screen with ui followed immediately by one of " + " ".join(_SCREENS) + "."),
         "inputSchema": {"type": "object", "additionalProperties": False,
                         "required": ["moment", "actions", "wait"],
                         "properties": {
                             "moment": {"type": "string", "minLength": 32, "maxLength": 32},
                             "actions": {"type": "array", "minItems": 1, "maxItems": 30,
                                         "items": {"type": "string", "minLength": 1, "maxLength": 38}},
                             "wait": {"type": "number", "minimum": 0, "maximum": 15,
                                      "description": "Seconds to settle after the controls."}}}},
    ]

    def __init__(self, folder: Path):
        self._folder = folder
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._last = 0
        self._evidence = {}
        self._moment = None
        self._owner = secrets.token_bytes(32)
        try:
            self._identity, self._startup, self._pid = _inspect(folder)
            with (folder / _CLAIM).open("xb") as stream:
                stream.write(self._owner)
            self._check()
        except (OSError, ValueError, RecursionError, OverflowError):
            raise ValueError(_CONFIG) from None

    def _check(self):
        _require(os.path.samestat(_directory(self._folder), self._identity)
                 and _read(self._folder / _CLAIM, 32) == self._owner
                 and sha256(_read(self._folder / "000.json")).digest() == self._startup)
        _check_files(self._folder, self._last)
        # Bind the next decision to the last verified receipt and thumbnail.
        for path, digest in self._evidence.items():
            _require(sha256(_read(path)).digest() == digest)

    def close(self):
        self._closed.set()
        with self._lock:
            if self._last == 0:
                try:
                    self._check()
                    (self._folder / _CLAIM).unlink()
                except (OSError, ValueError):
                    pass  # Never reclaim an ambiguous flight.

    def call(self, name: str, arguments: dict) -> dict:
        if not self._lock.acquire(blocking=False):
            raise ValueError("An ITB request is already in progress.")
        try:
            if self._closed.is_set():
                raise RuntimeError(_STOP)
            actions, wait = _controls(name, arguments)
            if actions and (not self._moment or arguments["moment"] != self._moment
                            or time.monotonic() >= self._expires):
                raise ValueError("Observe first. Only the most recent unused ITB moment is valid.")
            self._moment = None
            try:
                return self._step(actions, wait)
            except (OSError, ValueError, RecursionError, OverflowError, zlib.error):
                self._closed.set()
                raise RuntimeError(_STOP) from None
        finally:
            self._lock.release()

    def _step(self, actions, wait):
        self._check()
        _require(not self._closed.is_set())
        self._last += 1
        stem = self._folder / f"{self._last:03}"
        pending, dest = stem.with_suffix(".pending"), stem.with_suffix(".req")
        deadline = time.monotonic() + _TIMEOUT
        request = dict(n=self._last, pid=self._pid, at=time.time(), actions=actions,
                       wait=wait, board=True, campaign=True)
        data = json.dumps(request, allow_nan=False).encode()
        with pending.open("xb") as stream:
            stream.write(data)
        _require(_read(pending) == data and not self._closed.is_set())
        if os.name == "nt":
            pending.rename(dest)  # Windows rename cannot replace an existing request.
        else:
            os.link(pending, dest)
            pending.unlink()
        receipt = stem.with_suffix(".json")
        reply, digest = self._wait(receipt, deadline)
        self._evidence = {dest: sha256(data).digest(), receipt: digest}
        self._check()
        _require(not self._closed.is_set())
        stopped = _receipt(reply, request)
        if stopped:
            return stopped
        view = _view(reply)
        small = self._folder / (stem.name + "-s.png")
        raw = _read(small, 700000)
        image = _thumbnail(raw)
        self._evidence[small] = sha256(raw).digest()
        self._moment = view["moment"] = secrets.token_hex(16)
        self._expires = time.monotonic() + _FRESH
        return {"isError": False, "content": [
            {"type": "text", "text": json.dumps(view)},
            {"type": "image", "data": image, "mimeType": "image/png"}]}

    def _wait(self, path, deadline):
        # The runner creates a reply before writing the JSON. Only retry reading.
        while not self._closed.is_set() and time.monotonic() < deadline:
            _require(not os.path.lexists(self._folder / "done.json"))
            try:
                if os.path.lexists(path):
                    _require(os.path.samestat(_directory(self._folder), self._identity))
                    raw = _read(path)
                    return _record(raw), sha256(raw).digest()
            except (FileNotFoundError, PermissionError):
                pass
            except (json.JSONDecodeError, UnicodeDecodeError):
                deadline = min(deadline, time.monotonic() + 2)
            self._closed.wait(0.075)
        raise ValueError(_STOP)
