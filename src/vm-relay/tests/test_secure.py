"""Synthetic pairing and file tests. Never use the installed relay's state."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from relay import secure
from relay.secure import Box, LinkError, MARKER


KEY = bytes(range(16))
MARK = {"format": 1, "kit": "Game Relay"}


class PairingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        local = root / "local"
        local.mkdir()
        self.state = local / "private"
        self.enterContext(patch.multiple(secure, LOCAL=local, STATE=self.state))
        self.share = root / "exchange ☃"
        self.share.mkdir()
        self.box = Box(self.share, KEY)

    def test_code_accepts_spacing_and_case_but_rejects_transcription_errors(self):
        code = secure.code(KEY)
        self.assertEqual(secure.parse_code(code), KEY)
        self.assertEqual(secure.parse_code(" \t" + code.lower().replace("-", " ") + "\n"), KEY)
        for bad in ("", code[:-1], "0" + code[1:], code + "=", "A" * 25 + "B"):
            with self.subTest(bad=bad), self.assertRaises(LinkError):
                secure.parse_code(bad)

    def test_marker_must_match_pair_and_kit(self):
        with self.assertRaises(LinkError):
            self.box.require_marker()
        self.box.write(MARKER, {"format": 2, "kit": "Other"})
        with self.assertRaises(LinkError):
            self.box.require_marker()
        self.box.write(MARKER, MARK, replace=True)
        self.box.require_marker()
        with self.assertRaises(LinkError):
            Box(self.share, bytes(16)).require_marker()

    def test_corrupt_truncated_or_renamed_messages_rejected(self):
        self.box.write("1.q", {"name": "status"})
        path = self.share / "1.q"
        data = path.read_bytes()
        (self.share / "1.r").write_bytes(data)
        with self.assertRaises(LinkError):
            self.box.read("1.r")
        for bad in (data[:12], data[:-1] + bytes([data[-1] ^ 1])):
            path.write_bytes(bad)
            with self.assertRaises(LinkError):
                self.box.read("1.q")

    def test_publish_once_and_enforce_limits(self):
        self.box.write("1.q", {"n": 1})
        with self.assertRaises(FileExistsError):
            self.box.write("1.q", {"n": 2})
        self.assertEqual(self.box.read("1.q"), {"n": 1})
        with self.assertRaises(LinkError):
            self.box.write("2.q", {"n": 2}, limit=2)
        with self.assertRaises(LinkError):
            self.box.read("1.q", limit=2)
        self.assertEqual(list(self.share.iterdir()), [self.share / "1.q"])

    def test_invalid_labels_and_ambiguous_json_rejected(self):
        for name in ("", "../other", "a/b", "a\\b", ".tmp-1", "a:other"):
            with self.subTest(name=name), self.assertRaises(LinkError):
                self.box.write(name, {})
        for raw in (b'[]', b'{"a":{"x":1,"x":2}}', b'{"x":NaN}', b'{"x":1e999}',
                    b'{"x":"\\ud800"}', b'\xff'):
            with self.subTest(raw=raw), self.assertRaises(LinkError):
                secure.decode(raw)

    @unittest.skipUnless(os.name == "nt", "Windows user protection")
    def test_local_settings_are_protected_role_bound_and_recheck_marker(self):
        self.box.write(MARKER, MARK)
        secure.save_config("host", self.share, KEY, note="synthetic only")
        blob = (self.state / "host.dat").read_bytes()
        self.assertNotIn(KEY.hex().encode(), blob)
        self.assertNotIn(b"synthetic only", blob)
        self.assertEqual(list(self.share.iterdir()), [self.share / MARKER])
        item, box = secure.load_config("host")
        self.assertEqual(item["note"], "synthetic only")
        self.assertEqual(box.directory, self.share)
        (self.state / "vm.dat").write_bytes(blob)
        with self.assertRaises(LinkError):
            secure.load_config("vm")
        self.box.clear(MARKER)
        with self.assertRaises(LinkError):
            secure.load_config("host")
        self.box.write(MARKER, MARK)
        (self.state / "host.dat").write_bytes(blob[:12])
        with self.assertRaises(LinkError):
            secure.load_config("host")
