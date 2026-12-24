"""Never launch a game or use an existing Nickel profile for these tests."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import setup_windows as setup


PROVIDERS = ('Nickel.UpdateChecks.GitHub.json', 'Nickel.UpdateChecks.NexusMods.json')


class UpdateDefaults(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.regular = base / 'AppData' / 'CobaltCore'
        self.regular.mkdir(parents=True)
        self.root = base / 'Cobalt test'
        self.root.mkdir()
        self.target = self.root / 'playtest-profile'
        self.enterContext(patch.dict(os.environ, APPDATA=str(self.regular.parent)))
        self.enterContext(patch.multiple(setup, ROOT=self.root, PROFILE=self.target))
        self.enterContext(patch.object(setup, 'report'))

    def check_new(self, path):
        store = path / 'Nickel/PrivateModStorage'
        self.assertEqual(set(p.name for p in store.iterdir()), set(PROVIDERS))
        for file in PROVIDERS:
            self.assertEqual(json.loads((store/file).read_bytes()), {'IsEnabled': False})
        self.assertEqual(json.loads((path/'Settings.json').read_bytes()), {'fullscreen': False})
        self.assertTrue((path/'.cobalt-preview').is_file())
        self.assertEqual(list(self.regular.iterdir()), [])
        return store

    def test_new_named_and_unnamed_profiles_are_independent(self):
        first = self.check_new(setup.isolate_profile())
        (first/PROVIDERS[0]).write_bytes(b'{"IsEnabled":true}')
        for name in ('First', 'Second'):
            pilot = SimpleNamespace(directory=self.root/'pilots'/name)
            pilot.directory.mkdir(parents=True)
            folder = setup.isolate_profile(pilot)
            self.assertEqual(folder, pilot.directory/'playtest-profile')
            self.check_new(folder)
        self.assertEqual((first/PROVIDERS[0]).read_bytes(), b'{"IsEnabled":true}')

    def test_existing_settings_even_missing_or_invalid_are_never_rewritten(self):
        store = self.check_new(setup.isolate_profile())
        for name in PROVIDERS:
            file = store / name
            for blob in (b'{"IsEnabled": true, "extra":42}', b'bad data', b''):
                file.write_bytes(blob)
                self.assertEqual(setup.isolate_profile(), self.target)
                self.assertEqual(file.read_bytes(), blob)
            file.unlink()
            setup.isolate_profile()
            self.assertFalse(file.exists())
        store.rmdir()
        store.parent.rmdir()
        setup.isolate_profile()
        self.assertFalse(store.parent.exists())

    def test_failed_second_write_never_publishes_half_a_profile(self):
        original = Path.open
        def fail_second(path, *args, **kwargs):
            if path.name == PROVIDERS[1]:
                raise PermissionError('simulated interruption')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'open', fail_second), self.assertRaises(PermissionError):
            setup.isolate_profile()
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.root.glob('.new-playtest-*')))
        self.check_new(setup.isolate_profile())

    def test_competing_creator_keeps_its_own_profile(self):
        original = Path.rename
        def before_rename(path, dest):
            dest.mkdir()
            (dest/'owner').write_bytes(b'existing')
            return original(path, dest)
        with patch.object(Path, 'rename', before_rename), self.assertRaises(OSError):
            setup.isolate_profile()
        self.assertEqual(list(self.target.iterdir()), [self.target/'owner'])
        self.assertFalse(list(self.root.glob('.new-playtest-*')))

    def test_unmarked_profile_untouched(self):
        self.target.mkdir()
        with self.assertRaises(setup.Problem):
            setup.isolate_profile()
        self.assertEqual(list(self.target.iterdir()), [])
        self.assertEqual(list(self.regular.iterdir()), [])
