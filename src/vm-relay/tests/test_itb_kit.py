"""Offline kit, real stdio pipes, synthetic pilot data and a temporary exchange."""
from concurrent.futures import ThreadPoolExecutor
import base64
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from relay import app, channel, cobalt, itb, itb_kit as kit, secure


STUB = r'''
import json, os, sys, time
from pathlib import Path
assert sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.utf8_mode
assert len(sys.argv)==1 and 'RELAY_FIXTURE' not in os.environ
folder = Path(__file__).parent / "playroom"
scene = json.loads((folder / "fixture.json").read_bytes())
initialized = False
for msg in sys.stdin.buffer:
    request = json.loads(msg)
    method = request["method"]
    if method == "notifications/initialized":
        initialized = True
        continue
    params = request["params"]
    if method == "initialize":
        result = dict(protocolVersion=params["protocolVersion"], instructions="Check pilot first.",
                      serverInfo=dict(name="itb_game",version="0.1.1"))
    elif method == "tools/list":
        assert initialized
        result = dict(tools=scene["tools"])
    else:
        assert method == "tools/call"
        with (folder / "calls").open("a") as fp:
            print(json.dumps(params), file=fp)
        if scene["mode"] == "wait":
            time.sleep(10)
        if scene["mode"] == "wrong":
            request["id"] += 1
        blocks = [dict(type="text",text=json.dumps(params))]
        if params["name"] == "itb_photo":
            blocks.append(dict(type="image",mimeType="image/png",data=scene["image"]))
        result = dict(isError=False,content=blocks)
    print(json.dumps(dict(jsonrpc="2.0",id=request["id"],result=result)),flush=True)
'''


def image():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    png = (bytes.fromhex("89504e470d0a1a0a") +
           chunk(b"IHDR", struct.pack(">IIBBBBB", 768, 432, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes((768 * 3 + 1) * 432))) + chunk(b"IEND", b""))
    return base64.b64encode(png).decode()


def inventory(named=False, photos=False, inbox=False):
    def spec(name, fields="", required=()):
        return dict(name=name, description="Synthetic", inputSchema=dict(
            type="object", properties={key: {} for key in fields.split()},
            required=list(required), additionalProperties=False))
    tools = [spec("itb_status"), spec("itb_observe","view image"),
             spec("itb_preview","moment mech target origin slot",["moment","mech","target"]),
             spec("itb_act","view image moment actions wait",["moment","actions","wait"])]
    if named:
        tools += [spec("itb_note", "text kind" + (" photo_moment" if photos else ""), ["text"]),
                  spec("itb_journal","before")]
    if photos:
        tools.append(spec("itb_photo","entry",["entry"]))
    if inbox:
        tools.append(spec("itb_inbox","after"))
    return tools


class KitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.tmp / "Game & notes"
        self.play = self.root / "playroom"
        self.play.mkdir(parents=True)
        self.calls = self.play / "calls"
        venv = self.root / ".venv"
        self.exe = venv / "Scripts/python.exe"
        self.exe.parent.mkdir(parents=True)
        self.exe.touch()
        (venv / "Lib/site-packages").mkdir(parents=True)
        (venv / "pyvenv.cfg").write_text(f"home = {self.tmp}\n", "utf8")
        self.entry = dict(type="stdio", command=str(self.exe),
                          args=["-I","-B","-X","utf8",str(self.root / "bridge.py")])
        self.config = self.root / "mcp.generated.json"
        self.config.write_text(json.dumps({"mcpServers":{"itb_game":self.entry}}), "utf8")
        files = {}
        for name, data in [("bridge.py",STUB.encode()), ("itb_home.py",b"# synthetic"),
                           ("itb_wire.py",b"# example"), ("wheels/fixture.whl",b"abc")]:
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
            files[name] = hashlib.sha256(data).hexdigest()
        self.manifest = self.root / "MANIFEST.json"
        raw = json.dumps(dict(version="0.1.1",files=files)).encode()
        self.manifest.write_bytes(raw)
        self.enterContext(patch.object(kit, "ITB_MANIFEST", hashlib.sha256(raw).hexdigest()))
        self.enterContext(patch.dict(os.environ, {"RELAY_FIXTURE":"not inherited"}))
        launch = subprocess.Popen

        def child(cmd, **kw):
            self.assertEqual(cmd, [str(self.exe), *self.entry["args"]])
            self.assertFalse(kw.get("shell"))
            self.assertIs(kw["stderr"], subprocess.DEVNULL)
            self.assertEqual(kw["cwd"], self.root)
            self.child = launch([sys.executable, *cmd[1:]], **kw)
            return self.child

        self.started = self.enterContext(patch.object(subprocess, "Popen", side_effect=child))

    def game(self, tools=None, mode="ok", img=None):
        scene = dict(tools=tools or inventory(), mode=mode, image=image() if img is None else img)
        (self.play / "fixture.json").write_text(json.dumps(scene), "utf8")
        game = kit.ItbKitGame(self.root)
        self.addCleanup(game.close)
        return game

    def test_operator_chooses_kit_or_raw_flight(self):
        share = self.tmp / "exchange"
        share.mkdir()
        box = SimpleNamespace(directory=share)
        raw = self.tmp / "flight98z"
        raw.mkdir()
        (raw / "000.json").write_text(json.dumps(dict(
            pid=42,state="ready",campaign_schema="itb.campaign.v1")))
        with patch.object(app, "private_dir", return_value=self.tmp), patch("builtins.print"), \
                patch.object(app, "path_input", side_effect=[self.root, raw, self.root]):
            self.assertEqual(app.game_folder("itb", box), (self.root, kit.ItbKitGame))
            self.assertEqual(app.game_folder("itb", box), (raw, itb.ItbGame))
            box.directory = self.tmp
            with self.assertRaises(secure.LinkError):
                app.game_folder("itb", box)
        self.started.assert_not_called()

    def test_changed_or_extra_files_fail_before_launch(self):
        self.assertEqual(kit.validate_install(self.root), self.root)
        for path in [self.manifest, self.config, self.root/"bridge.py", self.root/"wheels/fixture.whl"]:
            old = path.read_bytes()
            path.write_bytes(old + b"!")
            with self.subTest(path=path.name), self.assertRaises(ValueError):
                kit.ItbKitGame(self.root)
            path.write_bytes(old)
        for name in ["private.py", "__pycache__", "wheels/extra"]:
            path = self.root / name
            path.touch()
            with self.subTest(name=name), self.assertRaises(ValueError):
                kit.ItbKitGame(self.root)
            path.unlink()
        for path in [self.manifest, self.config, self.root / "bridge.py", self.exe]:
            alias = self.tmp / "second"
            os.link(path, alias)
            with self.assertRaises(ValueError):
                kit.ItbKitGame(self.root)
            alias.unlink()
        self.started.assert_not_called()

    def test_exact_entry_only(self):
        for field, value in (("args", ["-c", "other"]), ("env", {}), ("command","other.exe")):
            self.config.write_text(json.dumps({"mcpServers":{"itb_game":self.entry | {field:value}}}))
            with self.assertRaises(ValueError):
                kit.ItbKitGame(self.root)
        self.started.assert_not_called()

    def test_linked_components_and_reparse_points_are_refused(self):
        original = Path.lstat
        for item in (self.tmp, self.root, self.root / "wheels", self.root / "bridge.py",
                     self.play, self.exe.parent, self.exe, self.config):
            for reparse in (False, True):
                def info(path):
                    result = original(path)
                    if path != item:
                        return result
                    return SimpleNamespace(
                        st_mode=result.st_mode if reparse else stat.S_IFLNK,
                        st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT if reparse else 0,
                        st_nlink=1)
                with self.subTest(item=item.name, reparse=reparse), \
                        patch.object(Path, "lstat", info), self.assertRaises(ValueError):
                    kit.ItbKitGame(self.root)
        self.started.assert_not_called()

    def test_all_five_permissions_and_150_second_call_budget(self):
        self.assertEqual(cobalt._TIMEOUT, 45)
        self.assertEqual(itb._FRESH, 300)
        with patch.object(cobalt, "_exchange", wraps=cobalt._exchange) as exchange:
            for settings in [(), (True,), (True,True), (True,False,True), (True,True,True)]:
                tools = inventory(*settings)
                game = self.game(tools)
                names = channel.valid_inventory("itb", game.tools)
                self.assertEqual(names, {t["name"] for t in tools})
                self.assertEqual(game.instructions, "Check pilot first.")
                self.assertEqual(game.tools, tools)
                result = game.call("itb_status", {})
                self.assertFalse(result["isError"])
                self.assertEqual(exchange.call_args.kwargs["timeout"], 150)
                if "itb_photo" not in names:
                    with self.assertRaises(ValueError):
                        game.call("itb_note", {"text":"hi", "photo_moment":"a"*32})
                game.close()
        self.assertEqual(len(self.calls.read_text().splitlines()),5)

    def test_inventory_requires_exact_optional_groups_and_arguments(self):
        tools = inventory(True,True,True)
        bad = [inventory(False,True), inventory(False,False,True), tools[:-1]+[tools[1]],
               [t for t in tools if t["name"] != "itb_photo"]]
        for key,value in [("required",[]), ("additionalProperties",True)]:
            changed = deepcopy(tools)
            changed[2]["inputSchema"][key] = value
            bad.append(changed)
        changed = deepcopy(tools)
        changed[2]["inputSchema"]["properties"]["path"] = {}
        bad.append(changed)
        bad.append(tools + [dict(name="other",description="",inputSchema={})])
        for candidate in bad:
            with self.assertRaises(secure.LinkError):
                channel.valid_inventory("itb", candidate)
            with self.assertRaises(RuntimeError):
                self.game(candidate)
        self.assertFalse(self.calls.exists())

    def test_argument_rejection_precedes_stdin(self):
        game = self.game(inventory(True, True, True))
        action = dict(moment="a"*32,actions=["h34"],wait=.5)
        for name,args in [
            ("other",{}), ("itb_status",{"program":"test"}), ("itb_observe",{"path":"somewhere"}),
            ("itb_observe",{"view":"other"}), ("itb_observe",{"image":1}),
            ("itb_act",action | {"actions":["F4"]}), ("itb_act",action | {"moment":"bad"}),
            ("itb_act",action | {"wait":16}), ("itb_act",action | {"actions":["768,432"]}),
            ("itb_note",{"text":"\n"}), ("itb_note",{"text":"ok","kind":"send"}),
            ("itb_inbox",{"after":True}), ("itb_journal",{"before":0}), ("itb_photo",{"entry":0})]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                game.call(name,args)
        self.assertFalse(self.calls.exists())

    def test_real_stdio_and_temporary_exchange(self):
        game = self.game(inventory(True, True, True))
        share = self.tmp / "exchange"
        share.mkdir()
        box = secure.Box(share, bytes(range(16)))
        box.write(secure.MARKER, {"format":1,"kit":"Game Relay"})
        calls = {"itb_status":{}, "itb_observe":{"view":"full","image":False},
                 "itb_preview":dict(moment="b"*32,mech=2,target="53",origin="33",slot=1),
                 "itb_act":dict(moment="b"*32,actions=["h380,216"],wait=0.5),
                 "itb_note":dict(kind="message",text="A good turn!",photo_moment="a"*32),
                 "itb_journal":dict(before=3), "itb_inbox":dict(after=0), "itb_photo":dict(entry=1)}
        with ThreadPoolExecutor(1) as pool:
            task = pool.submit(channel.serve_once, box, "itb", game, lambda _:None,
                               join_timeout=5, idle=5)
            client = channel.Client(box, "itb", timeout=5)
            try:
                for name, args in calls.items():
                    result = client.call(name, args, timeout=5)
                    self.assertFalse(result["isError"])
                    self.assertEqual(json.loads(result["content"][0]["text"]),
                                     {"name":name,"arguments":args})
                    if name == "itb_photo":
                        self.assertEqual(result["content"][1]["data"],image())
            finally:
                client.close()
            self.assertEqual(task.result(timeout=6), "closed")
        self.assertEqual(len(self.calls.read_text().splitlines()),8)

    def test_preview_is_strict_and_read_only(self):
        game=self.game(inventory())
        valid=dict(moment="b"*32,mech=0,target="26")
        for change in [dict(mech=True),dict(mech=-1),dict(mech=3),
                       dict(target="99"),dict(target=26),dict(origin=None),
                       dict(slot=True),dict(slot=0),dict(slot=3),dict(actions=["1"]),
                       dict(moment="old")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                game.call("itb_preview",valid | change)
        self.assertFalse(self.calls.exists())
        self.assertFalse(game.call("itb_preview",valid)["isError"])

    def test_transport_failure_is_terminal_without_replays(self):
        for mode in ("wrong", "wait", "image"):
            self.calls.unlink(missing_ok=True)
            game = self.game(inventory(True,True), mode, img="not a png")
            with patch.object(game, "_call_timeout", .5):
                for _ in range(2):
                    with self.assertRaises(RuntimeError):
                        game.call("itb_photo", {"entry":1})
            self.assertEqual(len(self.calls.read_text().splitlines()), 1)
            self.assertIsNotNone(self.child.poll())
