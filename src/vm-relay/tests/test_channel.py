"""Exercise both ends with a temporary exchange and a synthetic adapter."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from relay import channel
from relay.secure import Box, LinkError, MARKER, UNCERTAIN


# Fixed identities for the scripted peer tests only.
SID = "a" * 32
CLIENT = "b" * 32
STREAM = SID + "-" + CLIENT
RESULT = {"content": [{"type": "text", "text": "synthetic turn"}]}


def tool(name):
    return {"name": name, "description": "fixture", "inputSchema": {"type": "object"}}


class ChannelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.host = Box(self.folder, bytes(range(16)))
        self.vm = Box(self.folder, bytes(range(16)))
        self.vm.write(MARKER, {"format": 1, "kit": "Game Relay"})
        self.adapter = SimpleNamespace(
            tools=[tool("itb_observe"), tool("itb_act")],
            instructions="Observe first.", call=Mock(return_value=RESULT))

    def serve(self, timeout=0):
        return channel.serve_once(self.vm, "itb", self.adapter, report=lambda _: None,
                                  join_timeout=timeout, idle=timeout)

    def test_real_handshake_call_refusal_and_close(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            server = pool.submit(self.serve, 4)
            client = channel.Client(self.host, "itb", timeout=4)
            try:
                self.assertEqual(client.instructions, self.adapter.instructions)
                for name, args in (("click", {}), ("unknown", {}), ("itb_act", [])):
                    self.assertTrue(client.call(name, args, timeout=4)["isError"])
                self.assertEqual(client.seq, 0)
                self.assertEqual(client.call("itb_observe", {}, timeout=4), RESULT)
            finally:
                client.close()
            self.assertEqual(server.result(timeout=5), "closed")
        self.adapter.call.assert_called_once_with("itb_observe", {})
        self.assertEqual(list(self.folder.iterdir()), [self.folder / MARKER])

    def test_probe_never_dispatches(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            server = pool.submit(self.serve, 4)
            client = channel.Client(self.host, "itb", probe=True, timeout=4)
            self.assertEqual(server.result(timeout=5), "probe")
        with self.assertRaises(LinkError):
            client.call("itb_act", {}, timeout=0)
        self.adapter.call.assert_not_called()

    def test_unknown_game_wrong_pair_and_unexpected_inventory_refused(self):
        with self.assertRaises(LinkError):
            channel.Client(self.host, "unknown", timeout=0)
        with self.assertRaisesRegex(LinkError, "verified"):
            channel.Client(Box(self.folder, bytes(16)), "itb", timeout=0)
        for extra in ("itb_act", "unknown", "click"):
            with self.subTest(extra=extra), self.assertRaises(LinkError):
                channel.valid_inventory("itb", self.adapter.tools + [tool(extra)])
        self.assertEqual(list(self.folder.iterdir()), [self.folder / MARKER])

    def join(self, sent):
        self.host.write(SID + ".join", {"client": CLIENT, "mode": "play", "sent": sent})

    def test_expired_join_vacates_invitation(self):
        self.join(time.time() - channel.MAX_AGE - 1)
        with patch.object(channel, "_nonce", return_value=SID), self.assertRaises(LinkError):
            self.serve()
        self.adapter.call.assert_not_called()
        self.assertEqual(list(self.folder.iterdir()), [self.folder / MARKER])

    def test_server_rejects_stale_future_and_unknown_without_dispatch(self):
        now = time.time()
        self.join(now)
        checks = [("itb_act", now - channel.MAX_AGE - 5),
                  ("itb_act", now + channel.MAX_AGE + 5), ("unknown", now)]
        for seq, (name, sent) in enumerate(checks, 1):
            self.host.write(f"{STREAM}-{seq}.q", dict(name=name, arguments={}, sent=sent))
        self.host.write(STREAM + "-4.q", {"close": True})
        with patch.object(channel, "_nonce", return_value=SID):
            self.assertEqual(self.serve(), "closed")
        for seq in range(1, 4):
            reply = self.host.read(f"{STREAM}-{seq}.r")
            self.assertIs(reply["fatal"], False)
            self.assertTrue(reply["result"]["isError"])
        self.adapter.call.assert_not_called()

    def test_command_removed_before_dispatch_and_replay_ignored(self):
        self.join(time.time())
        first = self.folder / (STREAM + "-1.q")
        self.host.write(first.name, dict(name="itb_act", arguments={}, sent=time.time()))
        saved = first.read_bytes()
        self.host.write(STREAM + "-2.q", {"close": True})

        def dispatch(name, args):
            self.assertFalse(first.exists())
            first.write_bytes(saved)  # Reappearance of an already consumed sequence.
            return RESULT

        self.adapter.call.side_effect = dispatch
        with patch.object(channel, "_nonce", return_value=SID):
            self.assertEqual(self.serve(), "closed")
        self.adapter.call.assert_called_once_with("itb_act", {})
        self.assertEqual(self.host.read(STREAM + "-1.r")["result"], RESULT)
        self.assertEqual(first.read_bytes(), saved)

    def test_timeout_after_publication_closes_client_and_never_resends(self):
        self.vm.write("itb.ready", dict(session=SID, game="itb"))
        self.vm.write(STREAM + ".welcome", dict(game="itb", tools=self.adapter.tools,
                                                  instructions=self.adapter.instructions))
        with patch.object(channel, "_nonce", return_value=CLIENT):
            client = channel.Client(self.host, "itb", timeout=0)
        with self.assertRaises(LinkError) as error:
            client.call("itb_act", {}, timeout=0)
        self.assertEqual(str(error.exception), UNCERTAIN)
        self.assertFalse(client.open)
        self.assertEqual(self.vm.read(STREAM + "-1.q")["name"], "itb_act")
        self.vm.clear(STREAM + "-1.q")
        self.vm.write(STREAM + "-1.r", dict(result=RESULT, fatal=False))
        with self.assertRaises(LinkError):
            client.call("itb_act", {}, timeout=0)
        client.close()
        self.assertEqual(list(self.folder.glob("*.q")), [])
        self.assertEqual(client.seq, 1)

    def test_adapter_failure_is_fatal_and_does_not_expose_exception(self):
        self.join(time.time())
        self.host.write(STREAM + "-1.q", dict(name="itb_act", arguments={}, sent=time.time()))
        self.adapter.call.side_effect = RuntimeError("private fixture detail")
        with patch.object(channel, "_nonce", return_value=SID), self.assertRaises(LinkError) as error:
            self.serve()
        self.assertEqual(str(error.exception), UNCERTAIN)
        reply = self.host.read(STREAM + "-1.r")
        self.assertIs(reply["fatal"], True)
        self.assertEqual(reply["result"]["content"][0]["text"], UNCERTAIN)
        self.adapter.call.assert_called_once()
