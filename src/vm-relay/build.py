"""Assemble the lightweight kit from an exact public allowlist."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import re

ROOT=Path(__file__).resolve().parent
FILES=(
    "START HERE.html","README.md","SECURITY.md","docs/ITB.md","docs/OFFLINE.md","docs/TESTING.md",
    "Host Setup.cmd","Connect VM.cmd","Pair Again.cmd","Check Link.cmd","Prepare Runtime.cmd",
    "Relay.py","relay/__init__.py","relay/secure.py","relay/packages.py","relay/app.py","relay/channel.py",
    "relay/stdio.py","relay/cobalt.py","relay/itb.py","relay/itb_kit.py",
)

def build(target):
    entries={}
    for name in FILES:
        src=ROOT/name
        if not src.resolve(strict=True).is_relative_to(ROOT) or src.is_symlink():
            raise ValueError('Use ordinary local build files')
        data=src.read_bytes()
        txt=data.decode('utf8')
        if re.search(
            r"(?i)\b[a-z]:[\\/](?!/)|/(?:Users|home)/[^/\s]+/|\b(?:desktop|laptop)-[a-z0-9]{7,}\b"
            r"|sk-(?:or-|ant-|proj-)[a-z0-9_-]{12,}|github_pat_|gh[pousr]_[a-z0-9]{20,}"
            r"|-----BEGIN (?:[\w-]+ )*PRIVATE KEY-----", txt
        ):
            raise ValueError("Check private data in "+name)
        if name.endswith('.cmd') and b'\r\n' not in data:
            raise ValueError('Use Windows line endings '+name)
        if name.endswith('.py'):
            compile(txt,name,'exec')
        entries[name]=data
    version=re.search(r'VERSION = "([0-9.]+)"',entries['relay/__init__.py'].decode()).group(1)
    manifest={'version':version,'files':{f:sha256(d).hexdigest() for f,d in entries.items()}}
    entries['MANIFEST.json']=(json.dumps(manifest,indent=2)+'\n').encode()
    if target.suffix!='.zip':
        raise ValueError('Supply an unused .zip filename')
    with ZipFile(target,'x') as z:
        for name,b in entries.items():
            z.writestr(ZipInfo(name,(2026,1,1,0,0,0)),b,compress_type=ZIP_DEFLATED,compresslevel=9)
    with ZipFile(target) as z:
        assert z.testzip() is None and set(z.namelist())==set(entries)
        assert all(z.read(n)==data for n,data in entries.items())
    print(sha256(target.read_bytes()).hexdigest(),target.name,len(entries),'files',target.stat().st_size,'bytes')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output',type=Path)
    build(ap.parse_args().output)
