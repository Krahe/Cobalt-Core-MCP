"""Only explicitly shipped code and documentation may enter the tester download."""
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from urllib.parse import unquote
import zipfile

import build
from relay import VERSION
from relay.packages import PINS


class BuildTests(unittest.TestCase):
    def test_clean_reproducible_kit_and_local_links(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            a=Path(folder)/'a.zip'
            b=Path(folder)/'b.zip'
            build.build(a)
            build.build(b)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            with self.assertRaises(FileExistsError):
                build.build(a)
            with zipfile.ZipFile(a) as z:
                self.assertIsNone(z.testzip())
                manifest=json.loads(z.read('MANIFEST.json'))
                self.assertEqual(manifest['version'], VERSION)
                for name in ('README.md', 'START HERE.html'):
                    self.assertIn('Game VM Relay ' + VERSION, z.read(name).decode('utf8'))
                self.assertEqual(set(z.namelist()),set(manifest['files'])|{'MANIFEST.json'})
                self.assertEqual({name for name in z.namelist() if name.endswith('.py')},
                    {'Relay.py','relay/__init__.py','relay/cobalt.py','relay/itb.py','relay/itb_kit.py','relay/app.py',
                     'relay/secure.py','relay/packages.py','relay/stdio.py','relay/channel.py'})
                for name,h in manifest['files'].items():
                    data=z.read(name)
                    self.assertEqual(hashlib.sha256(data).hexdigest(),h)
                    self.assertIn(Path(name).suffix, {'.py','.cmd','.md','.html'})
                    if name.endswith(('.md','.html')):
                        for link in re.findall(r'(?:\]\(|href=")([^"#)]+)',data.decode('utf8')):
                            if link.startswith("https://"):
                                continue
                            relative=(build.ROOT/Path(name).parent/unquote(link)).resolve().relative_to(build.ROOT)
                            self.assertIn(relative.as_posix(),z.namelist())

    def test_downloads_and_offline_guide_match(self):
        script=(build.ROOT/'Prepare Runtime.cmd').read_text('ascii')
        notices=(build.ROOT/'docs/OFFLINE.md').read_text('utf8')
        names=re.findall(r"@\('([^']+)','([a-f0-9]{64})',",script)
        self.assertEqual(len(names),4)
        self.assertEqual(dict(names),PINS)
        for name,expected in names:
            self.assertIn(name,notices)
            self.assertIn(expected,script)


if __name__=="__main__":
    unittest.main()
