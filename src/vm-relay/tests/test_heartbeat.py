"""Synchronous relay fault injection. No real clocks, shared files or pairing."""
import threading
import unittest
from unittest.mock import Mock, patch

from relay import channel
from relay.secure import Box, LinkError, UNCERTAIN


SID, PEER = "a" * 32, "b" * 32
STREAM = SID + "-" + PEER


def windows_error(code):
    error = OSError("synthetic Windows error")
    error.winerror = code
    return error


def connected():
    # Supply the state after a successful handshake without starting a thread.
    client = channel.Client.__new__(channel.Client)
    client.box = Mock(spec=Box)
    client.open = True
    client.stream = STREAM
    client.names = channel.BASE
    client.seq = 0
    client._pulse = None
    client._stop = threading.Event()
    return client


class HeartbeatTests(unittest.TestCase):
    def exercise(self, failure, *, conflicts=1, duration=0, interrupt=False):
        client = connected()
        now = 0.0
        starts = []

        def wait(delay):
            nonlocal now
            if interrupt and starts:
                client._stop.set()
            if not client._stop.is_set():
                self.assertGreater(delay, 0)
                now += delay
            return client._stop.is_set()

        def publish(name, packet, *, replace, limit):
            nonlocal now
            self.assertEqual(name, STREAM + ".alive")
            self.assertEqual(packet, {"sent": 1000 + now})
            self.assertIs(replace, True)
            self.assertEqual(limit, 256)
            starts.append(now)
            self.assertLess(len(starts), 200, "unbounded retry loop")
            now += duration
            if len(starts) <= conflicts:
                raise failure
            # Allow the next normal heartbeat too, then finish synchronously.
            if len(starts) == conflicts + 2:
                client._stop.set()

        client.box.write.side_effect = publish
        with patch.object(channel, "time") as clock, patch.object(client._stop, "wait", wait):
            clock.monotonic.side_effect = lambda: now
            clock.time.side_effect = lambda: 1000 + now
            client._heartbeat()
        self.assertEqual(client.seq, 0)
        return client, starts, now

    def test_transient_replacement_errors_recover_and_resume_normal_period(self):
        for error in (PermissionError(), windows_error(5), windows_error(32), windows_error(33)):
            with self.subTest(error=type(error), winerror=getattr(error, "winerror", None)):
                client, starts, _ = self.exercise(error, conflicts=2)
                self.assertTrue(client.open)
                self.assertEqual(len(starts), 4)
                self.assertLess(starts[0], starts[1])
                self.assertLess(starts[1], starts[2])
                self.assertLess(starts[2] - starts[0], 12)
                self.assertAlmostEqual(starts[3] - starts[2], channel.KEEPALIVE)

    def test_link_and_unrelated_io_errors_retire_without_retry(self):
        for error in (LinkError("invalid link"), OSError("other"), windows_error(112)):
            with self.subTest(error=type(error), winerror=getattr(error, "winerror", None)):
                client, starts, _ = self.exercise(error)
                self.assertFalse(client.open)
                self.assertEqual(len(starts), 1)

    def test_persistent_conflict_respects_deadline_even_with_slow_writes(self):
        for duration in (0, 2.5, 13):
            with self.subTest(duration=duration):
                client, starts, end = self.exercise(windows_error(32), conflicts=200, duration=duration)
                self.assertFalse(client.open)
                self.assertGreaterEqual(len(starts), 1 if duration > 12 else 2)
                self.assertLess(starts[-1] - starts[0], 12)
                self.assertLessEqual(end - starts[0], 12 + duration)
                with self.assertRaises(LinkError):
                    client.call("click", {}, timeout=0)
                self.assertEqual(client.seq, 0)

    def test_stop_interrupts_retry_wait(self):
        client, starts, _ = self.exercise(PermissionError(), interrupt=True)
        self.assertTrue(client._stop.is_set())
        self.assertEqual(len(starts), 1)

    def test_blocked_game_request_is_never_republished(self):
        client = connected()
        client.box.write.side_effect = windows_error(32)
        for _ in range(2):
            with self.assertRaises(LinkError) as error:
                client.call("click", {}, timeout=0)
            self.assertEqual(str(error.exception), UNCERTAIN)
        client.close()
        client.box.write.assert_called_once()
        self.assertEqual(client.box.write.call_args.args[0], STREAM + "-1.q")
        client.box.read.assert_not_called()

    def test_blocked_receipt_is_never_republished_or_redispatched(self):
        box = Mock(spec=Box)
        adapter = Mock(tools=[dict(name=n, description="fixture", inputSchema={}) for n in channel.BASE])
        adapter.call.return_value = {"content": []}
        packets = {
            "cobalt.ready": {"session": SID},
            SID + ".join": {"client": PEER, "mode": "play", "sent": 1000},
            STREAM + "-1.q": {"name": "click", "arguments": {}, "sent": 1000},
        }
        box.read.side_effect = lambda name, limit: packets[name]

        def publish(name, *args, **kwargs):
            if name.endswith(".r"):
                raise windows_error(32)

        box.write.side_effect = publish
        with patch.object(channel, "_nonce", return_value=SID), patch.object(channel, "time") as clock:
            clock.time.return_value = 1000
            clock.monotonic.return_value = 0
            with self.assertRaises(OSError):
                channel.serve_once(box, "cobalt", adapter, Mock(), join_timeout=0, idle=0)
        adapter.call.assert_called_once_with("click", {})
        self.assertEqual([c.args[0] for c in box.write.call_args_list if c.args[0].endswith(".r")],
                         [STREAM + "-1.r"])


class ReadLockedShare:
    """In-memory guest view. A guest heartbeat read blocks host replacement until deletion."""

    alive = STREAM + ".alive"

    def __init__(self):
        self.now = 0
        self.files = {SID + ".join": {"client": PEER, "mode": "play", "sent": self.now}}
        self.locked = False
        self.samples = []
        self.releases = []
        self.receipts = []

    def require_marker(self):
        pass

    def read(self, name, limit):
        if name not in self.files:
            raise FileNotFoundError
        if name == self.alive:
            self.locked = True
            self.samples.append((self.files[name]["sent"], limit))
        return self.files[name]

    def clear(self, name):
        if name == self.alive and self.locked:
            self.releases.append(self.now)
            self.locked = False
        self.files.pop(name, None)

    def write(self, name, packet, *, replace=False, limit=None):
        if name == self.alive and replace and self.locked:
            raise windows_error(5)
        if name.endswith(".r"):
            self.receipts.append(name)
            self.files[STREAM + "-2.q"] = {"close": True}
        self.files[name] = packet

    # The real polling loop advances this clock instead of sleeping.
    def time(self):
        return self.now

    monotonic = time

    def sleep(self, delay):
        self.now += delay
        if self.now > 4 * channel.PEER_TIMEOUT:
            raise AssertionError("Guest failed to stop or accept the command")


class GuestHeartbeatTests(unittest.TestCase):
    def test_default_idle_loop_releases_each_read_before_next_host_replacement(self):
        share = ReadLockedShare()
        adapter = Mock(tools=[dict(name=n, description="fixture", inputSchema={}) for n in channel.BASE])
        adapter.call.return_value = {"content": []}
        next_pulse = channel.KEEPALIVE
        send_at = 3 * channel.PEER_TIMEOUT + channel.KEEPALIVE
        advance = share.sleep

        def tick(delay):
            nonlocal next_pulse
            advance(delay)
            if share.now >= next_pulse:
                share.write(share.alive, {"sent": share.now}, replace=True, limit=256)
                next_pulse += channel.KEEPALIVE
            if share.now >= send_at:
                share.files[STREAM + "-1.q"] = {"name": "click", "arguments": {}, "sent": share.now}

        with patch.object(channel, "_nonce", return_value=SID), patch.object(channel, "time", share), \
                patch.object(share, "sleep", tick):
            self.assertEqual(channel.serve_once(share, "cobalt", adapter, Mock()), "closed")
        self.assertEqual(len(share.releases), 3)
        self.assertEqual([limit for _, limit in share.samples], [256] * 3)
        self.assertEqual(len({sent for sent, _ in share.samples}), 3)
        adapter.call.assert_called_once_with("click", {})
        self.assertEqual(share.receipts, [STREAM + "-1.r"])
        self.assertNotIn(share.alive, share.files)

    def test_missing_stale_or_future_heartbeat_stops_at_first_idle_check(self):
        for sent in (None, -1, 2 * channel.PEER_TIMEOUT + 1):
            with self.subTest(sent=sent):
                share = ReadLockedShare()
                if sent is not None:
                    share.files[share.alive] = {"sent": sent}
                with patch.object(channel, "time", share), self.assertRaises(LinkError) as error:
                    channel._receive(share, STREAM, STREAM + "-1", None)
                self.assertEqual(str(error.exception), UNCERTAIN)
                self.assertAlmostEqual(share.now, channel.PEER_TIMEOUT, delta=channel._POLL)
                self.assertNotIn(share.alive, share.files)

    def test_one_good_heartbeat_cannot_cover_another_idle_interval(self):
        share = ReadLockedShare()
        share.files[share.alive] = {"sent": channel.KEEPALIVE}
        with patch.object(channel, "time", share), self.assertRaises(LinkError) as error:
            channel._receive(share, STREAM, STREAM + "-1", None)
        self.assertEqual(str(error.exception), UNCERTAIN)
        self.assertAlmostEqual(share.now, 2 * channel.PEER_TIMEOUT, delta=2 * channel._POLL)
        self.assertEqual(share.samples, [(channel.KEEPALIVE, 256)])
        self.assertEqual(len(share.releases), 1)
