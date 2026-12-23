"""Test generated host config, offline cache and local-only entry points in isolation."""
from pathlib import Path
import json
import hashlib
import tempfile
from unittest.mock import patch
import unittest

from relay import app, secure


class SetupTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.local = folder / 'Kit & private 鸦'
        self.local.mkdir()
        self.share = folder / 'Shared folder'
        self.share.mkdir()
        self.enterContext(patch.object(app,'LOCAL', self.local))
        self.enterContext(patch.multiple(secure,LOCAL=self.local,STATE=self.local/'private'))
        self.enterContext(patch('builtins.print'))

    def test_configs_have_only_fixed_argv_and_no_pairing(self):
        app.config_files()
        app.config_files()
        for game in ('cobalt','itb'):
            cfg=json.loads((self.local/(game+'-vm.json')).read_bytes())
            self.assertEqual(cfg,{'mcpServers':{game+'_vm':dict(
                type='stdio',command=str(self.local/'runtime/python.exe'),
                args=['-I','-B','-X','utf8',str(self.local/'Relay.py'),'host',game])}})
        file=self.local/'cobalt-vm.json'
        file.write_bytes(b'{}')
        with self.assertRaises(secure.LinkError):
            app.config_files()
        self.assertEqual(file.read_bytes(), b'{}')

    def test_only_exact_pinned_archives_are_shared(self):
        cache=self.local/'packages'
        cache.mkdir()
        (cache/'other.txt').write_bytes(b'local')
        (cache/'file.whl').write_bytes(b'official')
        with patch.object(app,'PINS', {'file.whl':hashlib.sha256(b'official').hexdigest()}):
            self.assertTrue(app.share_packages(self.share))
            self.assertTrue(app.share_packages(self.share))
            public=self.share/'packages'
            self.assertEqual([p.name for p in public.iterdir()],['file.whl'])
            self.assertEqual((public/'file.whl').read_bytes(),b'official')
            (public/'file.whl').write_bytes(b'corrupt')
            with self.assertRaises(secure.LinkError):
                app.share_packages(self.share)
            self.assertEqual((public/'file.whl').read_bytes(),b'corrupt')
            (cache/'file.whl').write_bytes(b'changed')
            with self.assertRaises(secure.LinkError):
                app.share_packages(self.share)

    def test_nonempty_share_refused_before_key_creation(self):
        (self.share/'personal.txt').write_text('leave alone')
        with patch.object(app,'path_input',return_value=self.share), self.assertRaises(secure.LinkError):
            app.host_setup()
        self.assertEqual([p.name for p in self.share.iterdir()],['personal.txt'])
        self.assertFalse((self.local/'private/host.dat').exists())

    def test_guest_cannot_use_exchange_for_game_data(self):
        trial=self.share/'flight12'
        trial.mkdir()
        channel=secure.Box(self.share,bytes(range(16)))
        with patch.object(app,'adapter',return_value=(lambda p:p, None)), patch.object(
                 app,'path_input',return_value=trial), self.assertRaises(secure.LinkError):
            app.game_folder('itb',channel)

    def test_no_dynamic_launcher(self):
        for label in ('maint','terminal','guest_desktop','host','../cobalt'):
            with self.assertRaises(secure.LinkError):
                app.adapter(label)
        with patch.object(app,'guest') as start:
            self.assertNotEqual(app.main(['guest','--','any-executable']),0)
            start.assert_not_called()
