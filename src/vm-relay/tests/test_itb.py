"""Synthetic local campaign flights only. No runner import or VM required."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import struct
import tempfile
import time
import unittest
from unittest.mock import patch
import zlib

from relay.itb import ItbGame, validate_install


PRIVATE = "PRIVATE_TEST_VALUE"
READY = {"state": "ready", "campaign_schema": "itb.campaign.v1", "pid": 5819,
         "home": PRIVATE, "before": {"save": PRIVATE}, "trial": 42}


def chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))


def png(width=768, extra=b"", raw=None):
    header = struct.pack(">IIBBBBB", width, 432, 8, 2, 0, 0, 0)
    if raw is None:
        raw = (bytes(1) + bytes.fromhex("1e4962") * width) * 432
    return (bytes.fromhex("89504e470d0a1a0a") + chunk(b"IHDR", header) + extra
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


IMAGE = png()


def moment(result):
    return json.loads(result["content"][0]["text"])["moment"]


def act(token, actions=None, wait=0.5):
    return {"moment": token, "actions": ["h34"] if actions is None else actions, "wait": wait}


class Flight(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / "flight42a"
        self.folder.mkdir()
        self.startup = self.folder / "000.json"
        self.startup.write_text(json.dumps(READY))
        (self.folder / "000-s.png").write_bytes(IMAGE)
        (self.folder / "player.json").write_text(PRIVATE)
        self.game = None
        self.index = 0

    def open(self):
        self.game = ItbGame(self.folder)
        self.addCleanup(self.game.close)

    def exchange(self, args=None, *, changes=None, image=IMAGE, partial=False, tamper=False):
        """Read exactly one new request and publish a response as the runner would."""
        self.index += 1
        stem = self.folder / f"{self.index:03}"
        path = stem.with_suffix(".req")
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(self.game.call, "itb_observe" if args is None else "itb_act",
                                 {} if args is None else args)
            deadline = time.monotonic() + 3
            while not path.exists() and time.monotonic() < deadline:
                if result.done():
                    result.result()
                    self.fail("Missing request")
                time.sleep(0.005)
            req = json.loads(path.read_bytes())
            self.assertEqual(set(req), {"n", "pid", "at", "actions", "wait", "board", "campaign"})
            self.assertEqual((req["n"], req["pid"]), (self.index, READY["pid"]))
            self.assertIs(req["board"], True)
            self.assertIs(req["campaign"], True)
            self.assertEqual(req["actions"], args["actions"] if args else [])
            self.assertEqual(req["wait"], args["wait"] if args else 0)
            if tamper:
                path.write_text(json.dumps(dict(req, pid=3)))
            reply = dict(n=self.index, attempted=req["actions"], delivered=req["actions"],
                         started=time.time(), ui={"screen": "battle", "title": PRIVATE},
                         probe={"board": {"turn": 2, "busy": False, "player_turn": True, "id": PRIVATE}},
                         campaign={"history": [PRIVATE]}, finished=time.time())
            reply.update(changes or {})
            small = self.folder / (stem.name + "-s.png")
            if image is not None:
                small.write_bytes(image)
            else:
                os.link(self.folder / "000-s.png", small)
            with stem.with_suffix(".json").open("xb") as stream:
                if partial:
                    stream.write(b"{")
                    stream.flush()
                    time.sleep(0.15)
                    stream.write(json.dumps(reply).encode()[1:])
                else:
                    stream.write(json.dumps(reply).encode())
            return result.result(timeout=4)

    def test_claim_is_exclusive_and_clean_close_without_requests_releases(self):
        original = set(self.folder.iterdir())
        self.assertEqual(validate_install(self.folder), self.folder)
        self.assertEqual(set(self.folder.iterdir()), original)
        self.open()
        with self.assertRaises(ValueError):
            ItbGame(self.folder)
        self.game.close()
        self.assertEqual(set(self.folder.iterdir()), original)
        self.open()
        self.exchange()
        self.game.close()
        with self.assertRaises(ValueError):
            ItbGame(self.folder)

    def test_invalid_install_and_occupied_flight(self):
        for change in [dict(state="loading"), dict(pid=True), dict(pid=0), dict(campaign_schema="v0")]:
            self.startup.write_text(json.dumps(dict(READY, **change)))
            with self.assertRaises(ValueError) as ctx:
                validate_install(self.folder)
            self.assertNotIn(self.temp.name, str(ctx.exception))
        self.startup.write_text(json.dumps(READY))
        for name in ("done.json", "002.req", "001.json", "001-s.png", "003.pending", "foreign.req"):
            stale = self.folder / name
            stale.touch()
            with self.assertRaises(ValueError):
                ItbGame(self.folder)
            stale.unlink()
        with self.assertRaises(ValueError):
            validate_install(self.folder / ".." / self.folder.name)
        with self.assertRaises(ValueError):
            validate_install(self.folder.parent)
        os.link(self.startup, self.folder / "other")
        with self.assertRaises(ValueError):
            validate_install(self.folder)

    def test_redirected_directory(self):
        alias = self.folder.parent / "flight42b"
        if os.name == "nt":
            # Windows junctions need no developer mode or symlink privilege.
            import _winapi
            _winapi.CreateJunction(str(self.folder), str(alias))
            self.addCleanup(alias.rmdir)
        else:
            alias.symlink_to(self.folder, target_is_directory=True)
        with self.assertRaises(ValueError):
            validate_install(alias)

    def test_image_first_projection_and_one_use_moment(self):
        self.open()
        self.assertEqual([tool["name"] for tool in self.game.tools], ["itb_observe", "itb_act"])
        first = self.exchange(partial=True)
        self.assertNotIn(PRIVATE, json.dumps(first))
        text, image = first["content"]
        self.assertEqual(json.loads(text["text"]), {"moment": moment(first), "screen": "battle",
            "board": {"turn": 2, "busy": False, "player_turn": True}})
        self.assertEqual((image["type"], image["mimeType"]), ("image", "image/png"))
        self.assertEqual(base64.b64decode(image["data"], validate=True), IMAGE)
        second = self.exchange(changes={"ui": {"screen": PRIVATE}})
        self.assertEqual(json.loads(second["content"][0]["text"]), {"screen": "unknown", "moment": moment(second)})
        with self.assertRaises(ValueError):
            self.game.call("itb_act", act(moment(first)))
        args = act(moment(second), ["uibattle", "ready077", "1", "r34", "h767,431",
            "d0,0,767,431", "w8000", "w", "at100", "spent2", "check2", "73,53", "turn3"], 10)
        third = self.exchange(args)
        self.assertNotEqual(moment(third), moment(second))
        fourth = self.exchange(act(moment(third), ["22"], 15))
        with self.assertRaises(ValueError):
            self.game.call("itb_act", args)
        with patch("relay.itb.time.monotonic", return_value=time.monotonic() + 301):
            with self.assertRaises(ValueError):
                self.game.call("itb_act", act(moment(fourth)))
        self.assertFalse((self.folder / "005.req").exists())

    def test_five_minutes_only_for_deciding(self):
        self.open()
        self.assertIn("within 300 seconds", self.game.tools[1]["description"])
        with patch("relay.itb.time", wraps=time) as clock:
            clock.monotonic.return_value = 1000
            one = moment(self.exchange())
            self.assertEqual(self.game._expires, 1300)
            clock.monotonic.return_value = 1299.99
            two = moment(self.exchange(act(one)))
            with self.assertRaises(ValueError):
                self.game.call("itb_act", act(one))
            with self.assertRaisesRegex(ValueError, "Split long batches"):
                self.game.call("itb_act", act(two, ["ready077"] * 14))
            clock.monotonic.return_value = 1599.99
            with self.assertRaisesRegex(ValueError, "Observe first"):
                self.game.call("itb_act", act(two))
        self.assertFalse((self.folder / "003.req").exists())

    def test_controls_cannot_escape_player_grammar(self):
        self.open()
        with self.assertRaises(ValueError):
            self.game.call("itb_act", act("invented"))
        token = moment(self.exchange())
        bad = [[], ["1"] * 31, [True], [{}], ["focus"], ["F4"], ["uigame"], ["turn1", "1"],
               ["at300"], ["78"], ["768,0"], ["d1,2,3,432"], ["w8001"], ["w8000"] * 3,
               ["w-1"], ["h2,3\n"], ["spent0"] * 30, ["check0"], ["03", "../" + PRIVATE]]
        for args in ([act(token, actions) for actions in bad]
                     + [act(token, wait=w) for w in [True, -1, 16, float("nan"), float("inf"), "1"]]
                     + [dict(act(token), path=PRIVATE), {}]):
            with self.subTest(args=args), self.assertRaises(ValueError) as ctx:
                self.game.call("itb_act", args)
            self.assertNotIn(PRIVATE, str(ctx.exception))
        with self.assertRaises(ValueError):
            self.game.call("itb_observe", {"path": PRIVATE})
        with self.assertRaises(ValueError):
            self.game.call("shell", {})
        self.assertFalse((self.folder / "002.req").exists())

    def test_confirmed_stop_requires_observation_and_hides_local_error(self):
        self.open()
        args = act(moment(self.exchange()), ["1", "22", "r"])
        result = self.exchange(args, changes=dict(error=PRIVATE, attempted=["1", "22"], delivered=["1"]))
        self.assertIs(result["isError"], True)
        self.assertNotIn(PRIVATE, json.dumps(result))
        with self.assertRaises(ValueError):
            self.game.call("itb_act", args)
        self.assertNotEqual(moment(self.exchange()), args["moment"])

    def test_timeout_then_late_receipt_never_retries_or_reopens(self):
        self.open()
        args = act(moment(self.exchange()))
        with patch("relay.itb._TIMEOUT", 0.01), self.assertRaises(RuntimeError) as ctx:
            self.game.call("itb_act", args)
        self.assertNotIn(self.temp.name, str(ctx.exception))
        self.assertTrue((self.folder / "002.req").exists())
        (self.folder / "002.json").write_text(json.dumps(dict(n=2)))
        for name, arguments in (("itb_observe", {}), ("itb_act", args)):
            with self.assertRaises(RuntimeError):
                self.game.call(name, arguments)
        self.game.close()
        with self.assertRaises(ValueError):
            ItbGame(self.folder)
        self.assertFalse((self.folder / "003.req").exists())

    def test_overlapping_calls_do_not_queue_and_close_cancels_wait(self):
        self.open()
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.game.call, "itb_observe", {})
            deadline = time.monotonic() + 2
            try:
                while not (self.folder / "001.req").exists() and time.monotonic() < deadline:
                    time.sleep(0.005)
                self.assertTrue((self.folder / "001.req").exists())
                with self.assertRaises(ValueError):
                    self.game.call("itb_observe", {})
            finally:
                self.game.close()
            with self.assertRaises(RuntimeError):
                first.result(timeout=1)
        self.assertFalse((self.folder / "002.req").exists())
        self.assertFalse((self.folder / "done.json").exists())

    def test_changed_flight_stops_before_publish(self):
        self.open()
        token = moment(self.exchange())
        self.startup.write_text(json.dumps(dict(READY, pid=4)))
        with self.assertRaises(RuntimeError):
            self.game.call("itb_act", act(token))
        self.assertFalse((self.folder / "002.req").exists())

    def test_altered_thumbnail_invalidates_its_moment(self):
        self.open()
        token = moment(self.exchange())
        (self.folder / "001-s.png").write_bytes(png(raw=bytes(432 * (3 * 768 + 1))))
        with self.assertRaises(RuntimeError):
            self.game.call("itb_act", act(token))
        self.assertFalse((self.folder / "002.req").exists())

    def test_bad_receipts_and_unsafe_images_stop_permanently(self):
        cases = [dict(changes=change) for change in [
            {"n": True}, {"started": 0}, {"exited": True}, {"delivered": ["1"]},
            {"error": PRIVATE, "attempted": ["1"]}, {"capture_error": PRIVATE}]]
        cases += [dict(tamper=True)] + [dict(image=image) for image in [
            None, IMAGE + b"extra", IMAGE[:-1], b"garbage", png(width=767),
            png(extra=chunk(b"tEXt", PRIVATE.encode())), png(raw=bytes(2_000_000))]]
        for i, kwargs in enumerate(cases):
            with self.subTest(i=i):
                self.folder = Path(self.temp.name) / f"flight{i:02}z"
                self.folder.mkdir()
                (self.folder / "000.json").write_text(json.dumps(READY))
                (self.folder / "000-s.png").write_bytes(IMAGE)
                self.index = 0
                self.open()
                with self.assertRaises(RuntimeError) as ctx:
                    self.exchange(**kwargs)
                self.assertNotIn(PRIVATE, str(ctx.exception))
                with self.assertRaises(RuntimeError):
                    self.game.call("itb_observe", {})
