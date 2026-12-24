"""Offline tests. A synthetic fixture speaks MCP over real pipes."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from relay import cobalt


class ReleaseTests(unittest.TestCase):
    def test_only_reviewed_windows_manifests(self):
        self.assertEqual(cobalt._MANIFESTS, {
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
        })
        for digest in cobalt._MANIFESTS:
            self.assertRegex(digest, r"^[0-9a-f]{64}$")


# Independent inventory. No SDK, game, installed rig, pilot files or UI needed.
_STUB = r'''
import json, os, pathlib, sys, time
root = pathlib.Path(__file__).parent
assert sys.flags.isolated and sys.flags.dont_write_bytecode
assert 'FAKE_RELAY_ENV' not in os.environ and str(root) not in sys.path
assert sys.argv[1:] in ([], ['--pilot', 'a' * 24])
from attachment import MARK
assert MARK == 'fixture'
fields = {
    'status': '', 'focus': '', 'recover_input': '',
    'advance': 'frame_token until max_steps receipts',
    'observe': 'detail crop assist', 'observe_text': 'mode full assist',
    'hover': 'frame_token x y', 'click': 'frame_token x y button target_id card_id',
    'key': 'frame_token name hold_ms', 'scroll': 'frame_token x y notches',
}
recent = json.loads((root / 'MANIFEST.json').read_bytes())['bridge_version'] in ('3.38', '3.39', '3.40', '3.41', '3.42', '3.43', '3.44', '3.45', '3.46', '3.47', '3.48', '3.49', '3.50')
if sys.argv[1:]:
    fields.update(read_journal='query kind before limit',
                  write_journal='text kind photo_id',
                  journal_photo='entry_id photo_id' if recent else 'entry_id')
mode = (root / 'mode').read_text()
initialized = False
for line in sys.stdin.buffer:
    msg = json.loads(line)
    op, params = msg['method'], msg.get('params')
    if op == 'initialize':
        result = dict(protocolVersion=params['protocolVersion'],
                      serverInfo=dict(name='cobalt_game'), instructions='Observe first.')
    elif op == 'notifications/initialized':
        initialized = True
        continue
    elif op == 'tools/list':
        assert initialized
        if mode == 'extra':
            fields['shell'] = 'cmd'
        if mode == 'wrong params':
            fields['click'] += ' cmd'
        if mode.startswith('photo fields '):
            fields['journal_photo'] = mode.removeprefix('photo fields ')
        if mode == 'extra read argument':
            fields['read_journal'] += ' photo_id'
        tools = [dict(name=k, description='desc', _meta='hidden', outputSchema={},
                      inputSchema=dict(type='object', properties={f: {} for f in v.split()}))
                 for k, v in fields.items()]
        if mode == 'duplicate':
            tools[-1] = tools[0]
        result = dict(tools=tools)
    else:
        assert op == 'tools/call'
        with (root / 'calls').open('a') as calls:
            print(json.dumps(params), file=calls)
        if mode == 'timeout':
            time.sleep(20)
        if mode == 'eof':
            sys.exit(2)
        if mode == 'wrong id':
            msg['id'] += 1
        if mode == 'malformed':
            print('untrusted-error', flush=True)
            break
        blocks = [dict(type='text', text='accepted_pending', _meta='hidden')]
        result = dict(content=blocks, _meta='hidden')
        if params['name'] == 'journal_photo' and recent and len(params['arguments']) != 1:
            result['isError'] = True
        elif params['name'] in ('observe', 'journal_photo'):
            blocks.append(dict(type='image', mimeType='image/png', data='iVBORw0KGgo=', _meta='hidden'))
        elif params['name'] == 'status':
            result['structuredContent'] = dict(bound=False, ready=False)
        elif params['name'] == 'key':
            result['isError'] = True
    print(json.dumps(dict(jsonrpc='2.0', id=msg['id'], result=result)), flush=True)
'''


_RECENT_PHOTO_BRIDGES = ("3.38", "3.39", "3.40", "3.41", "3.42", "3.43", "3.44", "3.45", "3.46", "3.47", "3.48", "3.49", "3.50")


class CobaltTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "test rig"
        venv = self.root / ".venv"
        (venv / "Scripts").mkdir(parents=True)
        (venv / "Lib/site-packages").mkdir(parents=True)
        self.exe = venv / "Scripts/python.exe"
        self.exe.touch()
        (venv / "pyvenv.cfg").write_text(f"home = {self.root}\n", "utf-8")
        (self.root / "state-export-mod").mkdir()
        self.mode = self.root / "mode"
        self.mode.write_text("normal")
        self.calls = self.root / "calls"
        self.selector = self.root / "active-pilot.json"
        self.config = self.root / "mcp.generated.json"
        self.manifest = self.root / "MANIFEST.json"
        files = {}
        for name, payload in (("bridge.py", _STUB), ("attachment.py", "MARK = 'fixture'"),
                              ("state-export-mod/state_reader.py", "# example")):
            data = payload.encode()
            (self.root / name).write_bytes(data)
            files[name] = dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        self.manifests = {}
        pins = {}
        for bridge, exporter in (("3.33", "0.3.33"), ("3.34", "0.3.34"), ("3.35", "0.3.35"),
                                 ("3.36", "0.3.36"), ("3.37", "0.3.37"), ("3.38", "0.3.38"),
                                 ("3.39", "0.3.39"), ("3.40", "0.3.40"), ("3.41", "0.3.41"),
                                 ("3.42", "0.3.42"), ("3.43", "0.3.43"), ("3.44", "0.3.44"),
                                 ("3.45", "0.3.45"), ("3.46", "0.3.46"), ("3.47", "0.3.47"),
                                 ("3.48", "0.3.48"), ("3.49", "0.3.49"), ("3.50", "0.3.50")):
            raw = json.dumps(dict(schema="cobalt.windows_preview.v1", bridge_version=bridge,
                                  exporter_version=exporter, files=files)).encode()
            self.manifests[bridge] = raw
            pins[hashlib.sha256(raw).hexdigest()] = (bridge, exporter)
        self.manifest.write_bytes(self.manifests["3.50"])
        self.enterContext(patch.object(cobalt, "_MANIFESTS", pins))
        self.entry = dict(type="stdio", command=str(self.exe),
                          args=["-B", str(self.root / "bridge.py")])
        self.write_config()
        self.enterContext(patch.dict(os.environ, {"FAKE_RELAY_ENV": "must not inherit"}))
        popen = subprocess.Popen

        def launch(cmd, **kwargs):
            self.assertEqual(cmd[0], str(self.exe))
            self.assertIs(kwargs["stderr"], subprocess.DEVNULL)
            self.assertFalse(kwargs.get("shell"))
            self.child = popen([sys.executable, *cmd[1:]], **kwargs)
            return self.child

        self.launch = self.enterContext(patch.object(subprocess, "Popen", side_effect=launch))

    def write_config(self):
        self.config.write_text(json.dumps({"mcpServers": {"cobalt_game": self.entry}}), "utf-8")

    def select_pilot(self, named, *, photos=False):
        self.entry["args"] = ["-B", str(self.root / "bridge.py")]
        if named:
            self.entry["args"] += ["--pilot", "a" * 24]
            self.selector.write_text(json.dumps(dict(id="b" * 24, binding="a" * 24, photos=photos)))
        else:
            self.selector.write_text('{"mode":"off"}')
        self.write_config()

    def game(self):
        game = cobalt.CobaltGame(self.config)
        self.addCleanup(game.close)
        return game

    def reject(self, path=None):
        with self.assertRaises(ValueError) as exc:
            cobalt.validate_install(path or self.root)
        self.assertEqual(str(exc.exception), cobalt._INSTALL_ERROR)
        self.launch.assert_not_called()

    def test_validate_only(self):
        self.assertEqual(cobalt.validate_install(self.root), self.root)
        self.selector.write_text('{"mode":"off"}')
        self.assertEqual(cobalt.validate_install(self.config), self.root)
        self.reject(self.root / "other.json")
        self.reject(Path("test rig"))
        self.reject(self.root / ".." / self.root.name)
        self.launch.assert_not_called()

    def test_all_releases_keep_pilot_tools_separate(self):
        for bridge, raw in reversed(self.manifests.items()):
            self.manifest.write_bytes(raw)
            for named in (False, True):
                with self.subTest(bridge=bridge, named=named):
                    self.select_pilot(named)
                    game = self.game()
                    self.assertEqual(len(game.tools), 13 if named else 10)
                    schemas = {t["name"]: t["inputSchema"] for t in game.tools}
                    journal = {"read_journal", "write_journal", "journal_photo"}
                    self.assertEqual(journal & schemas.keys(), journal if named else set())
                    if named:
                        ids = {"entry_id", "photo_id"} if bridge in _RECENT_PHOTO_BRIDGES else {"entry_id"}
                        self.assertEqual(set(schemas["journal_photo"]["properties"]), ids)
                        self.assertIs(schemas["journal_photo"]["additionalProperties"], False)
                        self.assertEqual(set(schemas["read_journal"]["properties"]),
                                         {"kind", "query", "limit", "before"})
                    if not named or bridge not in _RECENT_PHOTO_BRIDGES:
                        with self.assertRaises(ValueError):
                            game.call("journal_photo", {"photo_id": "temporary"})
                    with self.assertRaises(ValueError):
                        game.call("journal_photo", {"path": "other.png"})
                    with self.assertRaises(ValueError):
                        game.call("read_journal", {"photo_id": "temporary"})
                    self.assertFalse(self.calls.exists())
                    game.close()

    def test_photo_inventory_must_match_the_verified_release(self):
        self.select_pilot(True, photos=True)
        for bridge, raw in self.manifests.items():
            self.manifest.write_bytes(raw)
            if bridge in _RECENT_PHOTO_BRIDGES:
                modes = ("photo fields entry_id", "photo fields photo_id", "photo fields entry_id photo_id path",
                         "extra read argument")
            else:
                modes = ("photo fields entry_id photo_id",)
            for mode in modes:
                with self.subTest(bridge=bridge, mode=mode):
                    self.mode.write_text(mode)
                    with self.assertRaises(RuntimeError):
                        self.game()
                    self.assertIsNotNone(self.child.poll())
        self.assertFalse(self.calls.exists())

    def test_saved_and_temporary_photos_use_existing_pilot_tools(self):
        self.select_pilot(True, photos=True)
        for bridge in _RECENT_PHOTO_BRIDGES:
            with self.subTest(bridge=bridge):
                self.manifest.write_bytes(self.manifests[bridge])
                self.calls.unlink(missing_ok=True)
                game = self.game()
                expected = [{"name": "read_journal", "arguments": {"kind": "recent_photos"}}]
                self.assertFalse(game.call("read_journal", {"kind": "recent_photos"})["isError"])
                for arguments in ({"entry_id": 1}, {"photo_id": "temporary"}, {},
                                  {"entry_id": 1, "photo_id": "temporary"}):
                    expected.append({"name": "journal_photo", "arguments": arguments})
                    reply = game.call("journal_photo", arguments)
                    if len(arguments) == 1:
                        self.assertEqual(reply["content"][1]["mimeType"], "image/png")
                    else:
                        # The bridge enforces the one-ID rule and reports normal tool errors.
                        self.assertTrue(reply["isError"])
                self.assertEqual([json.loads(row) for row in self.calls.read_text().splitlines()], expected)
                game.close()
        self.manifest.write_bytes(self.manifests["3.37"])
        legacy = self.game()
        self.assertFalse(legacy.call("journal_photo", {"entry_id": 1})["isError"])
        with self.assertRaises(ValueError):
            legacy.call("journal_photo", {"photo_id": "temporary"})

    def test_unapproved_bytes_rejected_before_parsing_or_launch(self):
        unapproved = [raw + b" " for raw in self.manifests.values()]
        unapproved.append(self.manifests["3.50"].replace(b"3.50", b"3.51"))
        for raw in unapproved:
            self.manifest.write_bytes(raw)
            with patch.object(cobalt, "_json") as parse, self.assertRaises(ValueError) as exc:
                self.game()
            self.assertEqual(str(exc.exception), cobalt._INSTALL_ERROR)
            parse.assert_not_called()
            self.launch.assert_not_called()

    def test_pinned_version_must_match_bridge_and_exporter(self):
        for bridge, raw in self.manifests.items():
            self.manifest.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            for other in self.manifests.keys() - {bridge}:
                for versions in ((other, "0." + bridge), (bridge, "0." + other)):
                    with self.subTest(bridge=bridge, pin=versions), patch.dict(cobalt._MANIFESTS, {digest: versions}):
                        self.reject()

    def test_generated_command_is_not_a_general_launcher(self):
        original = self.entry
        for overrides in (dict(type="http"), dict(command="python"),
                          dict(args=original["args"] + ["--focus"]), dict(env={}),
                          dict(args=["-B", str(self.root / "other.py")])):
            with self.subTest(overrides=overrides):
                self.entry = original | overrides
                self.write_config()
                self.reject()
        self.entry = original
        self.write_config()
        self.config.write_text('{"mcpServers":{},' + self.config.read_text()[1:])
        self.reject()

    def test_payload_hashes_and_hardlinks_on_all_releases(self):
        payload = self.root / "state-export-mod/state_reader.py"
        original = payload.read_bytes()
        for bridge, raw in self.manifests.items():
            with self.subTest(bridge=bridge):
                self.manifest.write_bytes(raw)
                payload.write_bytes(original)
                (self.root / "alias").hardlink_to(payload)
                self.reject()
                (self.root / "alias").unlink()
                payload.write_bytes(b"# changed")
                self.reject()

    def test_local_settings_and_safe_paths(self):
        rig = self.root / "rig-config.json"
        game_path = str(self.root / "CobaltCore.exe")
        rig.write_text(json.dumps(dict(game_exe=game_path, combat_receipt_seconds=15)))
        self.assertEqual(cobalt.validate_install(self.config), self.root)
        for value in (dict(game_exe="CobaltCore.exe"), dict(game_exe=str(self.exe)),
                      dict(combat_receipt_seconds=True), dict(command="unexpected")):
            rig.write_text(json.dumps(value))
            self.reject()
        rig.unlink()
        home = self.root / ".venv/pyvenv.cfg"
        home.write_text("home = ..")
        self.reject()
        home.write_text(f"home = {self.root}\nhome = {self.root}\n", "utf-8")
        self.reject()

    def test_invalid_selector_cannot_enable_standard_mode(self):
        for body in ('{"mode":"off","mode":"off"}', '{}', '[]', '{"mode":null}', ' ' * 1025):
            self.selector.write_text(body)
            self.reject()

    def test_binding_and_named_inventory(self):
        self.entry["args"] += ["--pilot", "a" * 24]
        self.write_config()
        self.reject()
        pilot = dict(id="b" * 24, binding="a" * 24, photos=False)
        for overrides in (dict(binding="f" * 24), dict(id=".."), dict(photos=0), dict(extra="x")):
            self.selector.write_text(json.dumps(pilot | overrides))
            self.reject()
        self.selector.write_text(json.dumps(pilot))
        game = self.game()
        self.assertEqual(len(game.tools), 13)
        game.call("write_journal", {"kind": "plan", "text": "One ☀"})
        self.assertEqual(json.loads(self.calls.read_text())["arguments"]["text"], "One ☀")

    def test_stdio_inventory_media_and_normal_errors(self):
        game = self.game()
        self.assertEqual(len(game.tools), 10)
        self.assertEqual(game.instructions, "Observe first.")
        self.assertTrue(all(set(t) == {"name", "description", "inputSchema"} for t in game.tools))
        for name, args in (("shell", {}), ("write_journal", {}), ("click", {"command": "x"}),
                           ("status", None), ("observe", {"detail": "x" * 65536}),
                           ("scroll", {"x": float("inf")})):
            with self.assertRaises(ValueError):
                game.call(name, args)
        self.assertFalse(self.calls.exists())
        self.assertTrue(game.call("key", {"frame_token": "1", "name": "q"})["isError"])
        status = game.call("status", {})
        self.assertEqual(status["structuredContent"], {"bound": False, "ready": False})
        photo = game.call("observe", {"crop": [1, 2, 3, 4]})
        self.assertEqual(photo["content"][1], {"type": "image", "mimeType": "image/png",
                                               "data": "iVBORw0KGgo="})
        self.assertNotIn("hidden", str(photo))
        game.close()
        game.close()
        self.assertIsNotNone(self.child.poll())
        with self.assertRaises(RuntimeError):
            game.call("status", {})

    def test_wrong_inventory_retires_child(self):
        for mode in ("extra", "wrong params", "duplicate"):
            with self.subTest(mode=mode):
                self.mode.write_text(mode)
                with self.assertRaises(RuntimeError):
                    self.game()
                self.assertIsNotNone(self.child.poll())

    def test_lost_or_invalid_response_never_replays(self):
        for mode in ("timeout", "wrong id", "eof", "malformed", "oversize"):
            with self.subTest(mode=mode):
                self.mode.write_text(mode)
                self.calls.unlink(missing_ok=True)
                game = self.game()
                with patch.object(cobalt, "_TIMEOUT", 0.5), patch.object(
                        cobalt, "_REPLY_LIMIT", 64 if mode == "oversize" else 65536):
                    for _ in range(2):
                        with self.assertRaises(RuntimeError) as exc:
                            game.call("click", {"frame_token": "1", "card_id": 10})
                        self.assertEqual(str(exc.exception), cobalt._FAILURE)
                self.assertEqual(len(self.calls.read_text().splitlines()), 1)
                self.assertIsNotNone(self.child.poll())
