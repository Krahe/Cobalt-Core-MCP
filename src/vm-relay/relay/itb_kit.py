"""Guest-only adapter for the operator's pinned ITB Windows preview.

Only the installed stdio bridge can run. The owner starts and stops the game,
selects the pilot, and controls the journal in the separate ITB installation.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading

from . import VERSION, cobalt, itb


ITB_MANIFEST = '1e91a84f8b0317a178a608f500b3478af4476e210331c7f687d7b27f7400994c'
_KIT_VERSION = "0.1.1"
_INSTALL = ("Check the local ITB Windows preview, its Setup.cmd and the selected pilot. "
            "Use a fresh installation with the matching release files.")
_FAILURE = ("ITB bridge stopped. The last request may have taken effect. "
            "Stop and inspect the game. Do not replay.")
_BASE = {"itb_status", "itb_observe", "itb_act", "itb_preview"}
_JOURNAL = {"itb_note", "itb_journal"}
_OPTIONAL = {"itb_photo", "itb_inbox"}
_FIELDS = {
    "itb_status": set(), "itb_observe": {"view", "image"},
    "itb_act": {"moment", "actions", "wait", "view", "image"},
    "itb_preview": {"moment", "mech", "target", "origin", "slot"},
    "itb_note": {"text", "kind"}, "itb_journal": {"before"},
    "itb_photo": {"entry"}, "itb_inbox": {"after"},
}
_REQUIRED = {"itb_act": {"moment", "actions", "wait"}, "itb_note": {"text"},
             "itb_photo": {"entry"}, "itb_preview": {"moment", "mech", "target"}}


def _require(value):
    if not value:
        raise ValueError


def _payload(root):
    raw = cobalt._read(root / "MANIFEST.json", 65536)
    _require(hashlib.sha256(raw).hexdigest() == ITB_MANIFEST)
    manifest = cobalt._json(raw)
    _require(type(manifest) is dict and set(manifest) == {"version", "files"}
             and manifest["version"] == _KIT_VERSION)
    files = manifest["files"]
    _require(type(files) is dict and {"bridge.py", "itb_home.py", "itb_wire.py"} <= files.keys())
    # The pinned bridge adds its own directory to sys.path. Reject extras
    # including old bytecode and unlisted imports in the public source tree.
    expected = {root: {"MANIFEST.json", "mcp.generated.json", ".venv", "playroom"}}
    for name, digest in files.items():
        rel = Path(name)
        _require(rel.parts and not rel.anchor and ".." not in rel.parts
                 and rel.as_posix() == name and rel.parts[0] not in {".venv", "playroom"})
        path = root / rel
        cobalt._local(path)
        directory = root
        for part in rel.parts[:-1]:
            expected[directory].add(part)
            directory /= part
            if directory not in expected:
                cobalt._check(directory, directory=True)
                expected[directory] = set()
        expected[directory].add(path.name)
        data = cobalt._read(path, 32 * 1024 * 1024)
        _require(hashlib.sha256(data).hexdigest() == digest)
    for directory, names in expected.items():
        _require({p.name for p in directory.iterdir()} == names)


def _install(folder):
    try:
        root = Path(folder)
        cobalt._local(root)
        for parent in (*reversed(root.parents), root):
            cobalt._check(parent, directory=True)
        root = root.resolve(strict=True)
        _payload(root)
        venv = root / ".venv"
        exe = venv / "Scripts/python.exe"
        for directory in (root / "playroom", venv, exe.parent, venv / "Lib", venv / "Lib/site-packages"):
            cobalt._check(directory, directory=True)
        cobalt._check(exe)
        settings = cobalt._read(venv / "pyvenv.cfg", 16384).decode("utf-8")
        homes = re.findall(r"(?im)^[ \t]*home[ \t]*=(.*)$", settings)
        _require(len(homes) == 1)
        cobalt._local(Path(homes[0].strip()))
        args = ["-I", "-B", "-X", "utf8", str(root / "bridge.py")]
        expected = {"type": "stdio", "command": str(exe), "args": args}
        config = cobalt._json(cobalt._read(root / "mcp.generated.json", 65536))
        _require(config == {"mcpServers": {"itb_game": expected}})
        return root, exe, args
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, OverflowError):
        raise ValueError(_INSTALL) from None


def validate_install(folder: Path) -> Path:
    """Check the public kit and generated entry without launching anything."""
    return _install(folder)[0]


def check_inventory(tools):
    """Accept only configurations exposed by the pinned kit on both ends."""
    _require(type(tools) is list and all(type(t) is dict for t in tools))
    offered = {t["name"] for t in tools}
    _require(len(offered) == len(tools) and (
        offered == _BASE or _BASE | _JOURNAL <= offered <= _BASE | _JOURNAL | _OPTIONAL))
    allowed = {}
    for item in tools:
        name = item["name"]
        fields = _FIELDS[name]
        if name == "itb_note" and "itb_photo" in offered:
            fields = fields | {"photo_moment"}
        schema = item["inputSchema"]
        _require(set(item) == {"name", "description", "inputSchema"}
                 and type(item["description"]) is str and type(schema) is dict
                 and set(schema) <= {"type", "properties", "required", "additionalProperties"}
                 and schema["type"] == "object" and schema["additionalProperties"] is False
                 and type(schema["properties"]) is dict and set(schema["properties"]) == fields
                 and all(type(v) is dict for v in schema["properties"].values()))
        required = schema.get("required", [])
        _require(type(required) is list and set(required) == _REQUIRED.get(name, set())
                 and len(required) == len(set(required)))
        allowed[name] = fields
    return allowed


def _validate(name, args, allowed):
    _require(type(name) is str and name in allowed and type(args) is dict
             and _REQUIRED.get(name, set()) <= args.keys() <= allowed[name])
    if name in ("itb_observe", "itb_act"):
        fields = args.copy()
        _require(fields.pop("view", "standard") in ("standard", "compact", "full")
                 and type(fields.pop("image", True)) is bool)
        itb._controls(name, fields)
    if name == "itb_preview":
        _require(type(args["mech"]) is int and 0 <= args["mech"] <= 2
                 and type(args.get("slot",1)) is int and args.get("slot",1) in (1,2))
        for key in ("target","origin"):
            if key in args:
                _require(type(args[key]) is str and re.fullmatch("[0-7]{2}",args[key]))
    if name == "itb_note":
        text = args["text"]
        _require(type(text) is str and 0 < len(text) <= 1000 and text.strip() and text.isprintable()
                 and args.get("kind", "moment") in ("moment", "plan", "letter", "message"))
    for key in ("moment", "photo_moment"):
        if key in args:
            _require(type(args[key]) is str and re.fullmatch("[a-f0-9]{32}", args[key]))
    for key in ("entry", "before", "after"):
        if key in args:
            low, high = (0, 4096) if key == "after" else (1, 99999)
            _require(type(args[key]) is int and low <= args[key] <= high)
    _require(len(json.dumps({"name": name, "arguments": args}, ensure_ascii=False,
                            allow_nan=False).encode()) <= cobalt._REQUEST_LIMIT - 128)


class ItbKitGame(cobalt._StdioProcess):
    """One bridge lifetime per connection. Never retry an uncertain call."""

    _call_timeout = 150  # the guest runner's receipt watchdog is 140 seconds

    def __init__(self, folder: Path):
        root, exe, args = _install(folder)
        self._proc = None
        self._serial = threading.Lock()
        self._seq = 0
        try:
            env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "TMP", "TEMP") if k in os.environ}
            self._proc = subprocess.Popen(
                [str(exe), *args], cwd=root, env=env, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            hello = self._rpc("initialize", {
                "protocolVersion": cobalt._VERSION, "capabilities": {},
                "clientInfo": {"name": "game-vm-relay", "version": VERSION},
            })
            _require(hello["protocolVersion"] == cobalt._VERSION
                     and hello["serverInfo"] == {"name": "itb_game", "version": _KIT_VERSION})
            self.instructions = hello["instructions"]
            _require(type(self.instructions) is str)
            inventory = self._rpc("tools/list", {}, initialized=True)
            _require(set(inventory) == {"tools"})
            self.tools = inventory["tools"]
            self._allowed = check_inventory(self.tools)
        except BaseException as exc:
            self.close()
            if not isinstance(exc, Exception):
                raise
            raise RuntimeError(_FAILURE) from None

    def call(self, name, arguments):
        if not self._serial.acquire(blocking=False):
            raise ValueError("An ITB request is already in progress.")
        try:
            if self._proc is None:
                raise RuntimeError(_FAILURE)
            try:
                _validate(name, arguments, self._allowed)
            except (TypeError, ValueError, KeyError, RecursionError, OverflowError):
                raise ValueError("Invalid ITB tool or arguments.") from None
            try:
                raw = self._rpc("tools/call", {"name": name, "arguments": arguments})
                _require(set(raw) == {"content", "isError"})
                result = cobalt._result(raw)
                if len(result["content"]) == 2:
                    _require(not result["isError"] and name in ("itb_observe", "itb_act", "itb_photo"))
                    image = result["content"][1]
                    image["data"] = itb._thumbnail(base64.b64decode(image["data"], validate=True))
                return result
            except BaseException as exc:
                self.close()
                if not isinstance(exc, Exception):
                    raise
                raise RuntimeError(_FAILURE) from None
        finally:
            self._serial.release()
