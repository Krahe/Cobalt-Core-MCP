"""Private stdio client for the owner's trusted, already installed Windows rig.

The release files are pinned. The local Python installation, its .venv and
the Windows account that owns them are trusted. No commands come from the peer.
"""

import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import re
import stat
import subprocess
import threading

from . import VERSION


# SHA-256 of MANIFEST.json -> (bridge version, exporter version).
_MANIFESTS = {
    "7c9eda95da14355b9db7e3c9ed337e518d7bb6d935059196b15e2b6f63aebdb2": ("3.33", "0.3.33"),
    "cec33284ef8975a0a5c5a9f3c1e057f20857dd75581fa7205119aac6288f22f3": ("3.34", "0.3.34"),
    "1e420a4a8ae28dce8a4fec3ad02fe0de61cad4ef169450df2d977218835051f0": ("3.35", "0.3.35"),
    "8057761724d17fe87dfdb16c716a8331bf8ae0246b38fe5a8cb165dca4f420de": ("3.36", "0.3.36"),
    "10c741db3f35959f6222b35d292d90f99879f10b7dec061fd84478be5b2c41d3": ("3.37", "0.3.37"),
    "1b1d7695e078e2ef4bad0d54e6151c03e627e8678ec824e14ae9a2d7b76342d9": ("3.38", "0.3.38"),
    "043ac5b738935047c1ab81c8cbb29048aebd012d9f51f73bd51c83130fb39e4c": ("3.39", "0.3.39"),
    "b14829f37112e94665ccacdffcdf589d24038dd3983905001b00e773f1b59b3b": ("3.40", "0.3.40"),
    "cdfaa796d68c522bb9c9d8241333b3d728972578ed5189ec3e1bcbdf8c6ab5d1": ("3.41", "0.3.41"),
    "1dde0c692367aa17eba69ab55828315abe535cf9d24b16f0d5fe123054557ff3": ("3.42", "0.3.42"),
    "7a46571f3f0dbcb3e91fe9cb9df2ab7c656794c947046fa1b149c167459797e9": ("3.43", "0.3.43"),
    "667a40d591fac18aadc2d3aa7869f2c526d6dbff3f7568ffa4c75bcac3c2e80d": ("3.44", "0.3.44"),
    "bfb91c1ee3bf990a88d7cd3f19ec2d7c22a2d9d1dd9fb2587f35776255c7bb47": ("3.45", "0.3.45"),
    "206cf6b7393550810e1a9b333dce688034b27a754306b5122146191a0bc06508": ("3.46", "0.3.46"),
    "3c8a78947846e79d50daddf627c74665efb94100f4fcf7e2ddb50143efdad466": ("3.47", "0.3.47"),
    "1c900587e80dd382aa1b6ec3db7e70168bc43e773f291db042b2c2567046c8ed": ("3.48", "0.3.48"),
    "49207d1185a841a59290b93c468a1e7da458827902af426ffcbd013723237bfe": ("3.49", "0.3.49"),
    "e0f02474c3aa55b39a393b4581ead52e5b046cf41aefc6cb0bc8ec9cc7d83192": ("3.50", "0.3.50"),
}
_CONFIG = "mcp.generated.json"
_VERSION = "2025-06-18"
_TIMEOUT = 45
_REQUEST_LIMIT = 64 * 1024
_REPLY_LIMIT = 32 * 1024 * 1024
_INSTALL_ERROR = "Check the local Cobalt release (3.33 through 3.50), setup and active pilot selection."
_FAILURE = "Cobalt bridge stopped. Input may have taken effect. Reconnect and observe before acting. Do not replay."

_GAME = {
    "focus": (), "status": (), "recover_input": (),
    "observe": ("detail", "crop", "assist"),
    "observe_text": ("full", "mode", "assist"),
    "advance": ("frame_token", "until", "max_steps", "receipts"),
    "hover": ("frame_token", "x", "y"),
    "click": ("frame_token", "x", "y", "button", "card_id", "target_id"),
    "key": ("frame_token", "name", "hold_ms"),
    "scroll": ("frame_token", "x", "y", "notches"),
}
_JOURNAL = {
    "read_journal": ("kind", "query", "limit", "before"),
    "write_journal": ("kind", "text", "photo_id"),
    "journal_photo": ("entry_id",),
}
_JOURNAL_RECENT = _JOURNAL | {"journal_photo": ("entry_id", "photo_id")}


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError
    return number


def _json(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                      parse_constant=_number, parse_float=_number)


def _local(path):
    # Reject UNC, device names, alternate streams and mapped network drives
    # before looking up the path. Inspect parents before resolving anything.
    if (not path.is_absolute() or ".." in path.parts or
            (os.name == "nt" and (
                not re.fullmatch("[a-zA-Z]:", path.drive) or
                any(os.path.isreserved(p) or ":" in p for p in path.parts[1:]) or
                ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3)))):
        raise ValueError


def _check(path, *, directory=False):
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or
            (not stat.S_ISDIR(info.st_mode) if directory else
             not stat.S_ISREG(info.st_mode) or info.st_nlink != 1)):
        raise ValueError
    return info


def _read(path, limit):
    before = _check(path)
    with path.open("rb") as src:
        opened = os.fstat(src.fileno())
        if opened.st_size > limit or opened.st_nlink != 1 or not os.path.samestat(before, opened):
            raise ValueError
        raw = src.read(limit + 1)
    if len(raw) > limit or not os.path.samestat(before, _check(path)):
        raise ValueError
    return raw


def _binding(root):
    try:
        data = _json(_read(root / "active-pilot.json", 1024))
    except FileNotFoundError:
        return None
    if data == {"mode": "off"}:
        return None
    if (not isinstance(data, dict) or set(data) != {"id", "binding", "photos"} or
            type(data["photos"]) is not bool or
            not all(re.fullmatch("[0-9a-f]{24}", data[k]) for k in ("id", "binding"))):
        raise ValueError
    # The pinned server checks pilot.json and the journal, including on
    # subsequent calls. The relay has no reason to read either.
    return data["binding"]


def _install(folder):
    try:
        folder = Path(folder)
        root = folder.parent if folder.name.lower() == _CONFIG else folder
        _local(root)
        for parent in (*reversed(root.parents), root):
            _check(parent, directory=True)
        root = root.resolve(strict=True)
        raw = _read(root / "MANIFEST.json", 64 * 1024)
        release = _MANIFESTS.get(hashlib.sha256(raw).hexdigest())
        if release is None:
            raise ValueError
        manifest = _json(raw)
        if (manifest.get("bridge_version"), manifest.get("exporter_version")) != release:
            raise ValueError
        for name, spec in manifest["files"].items():
            path = root / name  # names and sizes come from pinned bytes only
            for parent in reversed(path.relative_to(root).parents[:-1]):
                _check(root / parent, directory=True)
            payload = _read(path, spec["bytes"])
            if len(payload) != spec["bytes"] or hashlib.sha256(payload).hexdigest() != spec["sha256"]:
                raise ValueError

        venv = root / ".venv"
        exe = venv / "Scripts/python.exe"
        for directory in (venv, exe.parent, venv / "Lib", venv / "Lib/site-packages"):
            _check(directory, directory=True)
        _check(exe)
        settings = _read(venv / "pyvenv.cfg", 16384).decode("utf-8")
        homes = re.findall(r"(?im)^[ \t]*home[ \t]*=(.*)$", settings)
        if len(homes) != 1:
            raise ValueError
        _local(Path(homes[0].strip()))
        try:
            config = _json(_read(root / "rig-config.json", 4096).removeprefix(b"\xef\xbb\xbf"))
        except FileNotFoundError:
            config = {}
        if type(config) is not dict or set(config) - {"game_exe", "combat_receipt_seconds"}:
            raise ValueError
        if "game_exe" in config:
            game = Path(config["game_exe"])
            _local(game)
            if game.name.lower() != "cobaltcore.exe":
                raise ValueError
        seconds = config.get("combat_receipt_seconds", 300)
        if type(seconds) is not int or not 15 <= seconds <= 900:
            raise ValueError
        for name in ("flight-stats.jsonl", "state.json",
                     "state-live.json", "resolution.json", "dialogue-receipts", "pilots"):
            try:
                _check(root / name, directory=name in ("dialogue-receipts", "pilots"))
            except FileNotFoundError:
                pass
        binding = _binding(root)
        args = ["-B", str(root / "bridge.py")]
        if binding:
            args.extend(["--pilot", binding])
        expected = {"type": "stdio", "command": str(exe), "args": args}
        if _json(_read(root / _CONFIG, 64 * 1024)) != {"mcpServers": {"cobalt_game": expected}}:
            raise ValueError
        return root, exe, args, release
    except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
        raise ValueError(_INSTALL_ERROR) from None


def validate_install(folder: Path) -> Path:
    """Return the verified root without executing the interpreter or game."""
    return _install(folder)[0]


# Isolated mode omits the script directory from sys.path. Allow imports of
# the shipped rig modules only. In particular an extra file such as mcp.py
# cannot replace a dependency. -B alone would still read old .pyc files.
_BOOT = """
import importlib.util, pathlib, runpy, sys
sys.argv.pop(0)
root = pathlib.Path(sys.argv[0]).parent
sys.pycache_prefix = sys.executable
class RigModules:
    def find_spec(self, fullname, path=None, target=None):
        if fullname in {
            'attachment', 'combat_state', 'combat_assist', 'scene_state',
            'resolution_state', 'input_outcome', 'image_frames', 'text_economy',
            'map_text', 'rule_history', 'flight_stats', 'receipt_format',
            'rig_config', 'pilot_profile', 'pilot_journal', 'journal_tools',
        }:
            return importlib.util.spec_from_file_location(fullname, root / (fullname + '.py'))
sys.meta_path.insert(0, RigModules())
runpy.run_path(sys.argv[0], run_name='__main__')
"""


def _start(exe, args):
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "TMP", "TEMP") if k in os.environ}
    return subprocess.Popen(
        [str(exe), "-I", "-X", "utf8", args[0], "-c", _BOOT, *args[1:]],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        cwd=exe.parent, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _exchange(proc, wire, limit, *, timeout=None):
    # The timeout also covers a blocked pipe write. Never retry a request.
    replies = queue.Queue(maxsize=1)

    def transfer():
        try:
            proc.stdin.write(wire)
            proc.stdin.flush()
            line = proc.stdout.readline(limit + 1)
        except (OSError, ValueError):
            line = b""
        replies.put(line)

    threading.Thread(target=transfer, daemon=True).start()
    line = replies.get(timeout=_TIMEOUT if timeout is None else timeout)
    if len(line) > limit or not line.endswith(b"\n"):
        raise ValueError
    return _json(line)


def _inventory(result, allowed):
    tools = []
    if result.get("nextCursor") or len(result["tools"]) != len(allowed):
        raise ValueError
    for item in result["tools"]:
        name, schema = item["name"], item["inputSchema"]
        if (name not in allowed or schema["type"] != "object" or not isinstance(schema["properties"], dict) or
                set(schema["properties"]) != set(allowed[name]) or
                not isinstance(item["description"], str)):
            raise ValueError
        tools.append({"name": name, "description": item["description"],
                      "inputSchema": {**schema, "additionalProperties": False}})
    if {tool["name"] for tool in tools} != set(allowed):
        raise ValueError
    return tools


def _result(raw):
    # Keep game receipts and optional structured data, discard MCP metadata.
    blocks = raw["content"]
    error = raw.get("isError", False)
    if (type(error) is not bool or not isinstance(blocks, list) or len(blocks) not in (1, 2)
            or blocks[0]["type"] != "text" or not isinstance(blocks[0]["text"], str)):
        raise ValueError
    content = [{"type": "text", "text": blocks[0]["text"]}]
    if len(blocks) == 2:
        image = blocks[1]
        if (image["type"] != "image" or image["mimeType"] != "image/png" or
                not isinstance(image["data"], str)):
            raise ValueError
        content.append({key: image[key] for key in ("type", "mimeType", "data")})
    result = {"content": content, "isError": error}
    if "structuredContent" in raw:
        if not isinstance(raw["structuredContent"], dict):
            raise ValueError
        result["structuredContent"] = raw["structuredContent"]
    return result


class _StdioProcess:
    """Only the fixed, guest-selected game bridges use this MCP pipe."""
    _call_timeout = None

    def _rpc(self, method, params, *, initialized=False):
        self._seq += 1
        request = {"jsonrpc": "2.0", "id": self._seq, "method": method, "params": params}
        wire = json.dumps(request, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode() + b"\n"
        if initialized:
            wire = b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n' + wire
        reply = _exchange(self._proc, wire, _REPLY_LIMIT if method == "tools/call" else 1024 * 1024,
                          timeout=self._call_timeout if method == "tools/call" else None)
        if (reply["jsonrpc"] != "2.0" or type(reply["id"]) is not int or
                reply["id"] != self._seq or "error" in reply or not isinstance(reply["result"], dict)):
            raise ValueError
        return reply["result"]

    def close(self):
        proc, self._proc = self._proc, None
        if proc is None:
            return
        # Only the private stdio child is ours. Never inspect or kill a game.
        if not self._serial.locked():
            try:
                proc.stdin.close()
                proc.wait(timeout=1)
            except (OSError, subprocess.TimeoutExpired):
                pass
        try:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if proc.poll() is not None:
            for pipe in (proc.stdin, proc.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass


class CobaltGame(_StdioProcess):
    """One stateful bridge per relay session. A failed transport is terminal."""

    def __init__(self, folder: Path):
        _, exe, args, release = _install(folder)
        # The pinned release determines the schema. The bridge checks photo
        # permission and requires exactly one identifier for each lookup.
        recent = release in (("3.38", "0.3.38"), ("3.39", "0.3.39"),
                             ("3.40", "0.3.40"), ("3.41", "0.3.41"), ("3.42", "0.3.42"),
                             ("3.43", "0.3.43"), ("3.44", "0.3.44"), ("3.45", "0.3.45"),
                             ("3.46", "0.3.46"), ("3.47", "0.3.47"), ("3.48", "0.3.48"),
                             ("3.49", "0.3.49"), ("3.50", "0.3.50"))
        journal = _JOURNAL_RECENT if recent else _JOURNAL
        self._allowed = _GAME | (journal if "--pilot" in args else {})
        self._proc = None
        self._serial = threading.Lock()
        self._seq = 0
        try:
            self._proc = _start(exe, args)
            hello = self._rpc("initialize", {
                "protocolVersion": _VERSION, "capabilities": {},
                "clientInfo": {"name": "game-vm-relay", "version": VERSION},
            })
            if hello["protocolVersion"] != _VERSION or hello["serverInfo"]["name"] != "cobalt_game":
                raise ValueError
            self.instructions = hello.get("instructions", "")
            if not isinstance(self.instructions, str):
                raise ValueError
            self.tools = _inventory(self._rpc("tools/list", {}, initialized=True), self._allowed)
        except BaseException as exc:
            self.close()
            if not isinstance(exc, Exception):
                raise
            raise RuntimeError(_FAILURE) from None

    def call(self, name: str, arguments: dict) -> dict:
        with self._serial:
            if self._proc is None:
                raise RuntimeError(_FAILURE)
            try:
                params = {"name": name, "arguments": arguments}
                if (not isinstance(name, str) or name not in self._allowed or
                        not isinstance(arguments, dict) or set(arguments) - set(self._allowed[name]) or
                        len(json.dumps(params, ensure_ascii=False, allow_nan=False).encode()) > _REQUEST_LIMIT - 128):
                    raise ValueError
            except (TypeError, ValueError, RecursionError, OverflowError):
                raise ValueError("Invalid Cobalt tool or arguments.") from None
            try:
                return _result(self._rpc("tools/call", params))
            except BaseException as exc:
                self.close()
                if not isinstance(exc, Exception):
                    raise
                raise RuntimeError(_FAILURE) from None
