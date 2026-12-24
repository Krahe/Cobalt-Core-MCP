"""Interactive local setup and the two fixed game endpoints."""
from __future__ import annotations

from contextlib import contextmanager
import os
from hashlib import sha256
from pathlib import Path
import re
import sys

from . import VERSION
from .channel import Client, GAMES, serve_once
from .packages import PINS
from .secure import (Box, LinkError, LOCAL, MARKER, SHARE_NAME, UNCERTAIN, atomic,
                     check_path, checked_directory, code, decode, encode, load_config, local_drive,
                     parse_code, private_dir, read_bounded, save_config)

DEFAULT_SHARE = Path(r"\\vmware-host\Shared Folders") / SHARE_NAME


def path_input(label, default=None):
    answer = input(label + (f"\n  Enter for {default}" if default else "") + "\n> ").strip()
    if answer.startswith('"') and answer.endswith('"'):
        answer = answer[1:-1]
    if not answer and default:
        return Path(default)
    if not answer:
        raise LinkError("Cancelled. No folder selected.")
    return Path(answer)


@contextmanager
def exclusive(label):
    import msvcrt
    try:
        path=private_dir()/(label+'.lock')
        if os.path.lexists(path):
            check_path(path)
        fp=path.open('a+b')
    except OSError:
        raise LinkError("Choose a writable local installation folder.") from None
    with fp:
        fp.seek(0)
        try:
            msvcrt.locking(fp.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            raise LinkError("This side is already in use. Close the previous relay or client first.") from None
        try:
            yield
        finally:
            fp.seek(0)
            msvcrt.locking(fp.fileno(),msvcrt.LK_UNLCK,1)


def config_files():
    for game in GAMES:
        entry = dict(type='stdio',command=str(LOCAL/'runtime/python.exe'),
                     args=['-I','-B','-X','utf8',str(LOCAL/'Relay.py'),'host',game])
        path = LOCAL/(game+'-vm.json')
        if os.path.lexists(path):
            check_path(path)
            if decode(read_bounded(path,8192)) != {'mcpServers':{game+'_vm':entry}}:
                raise LinkError(f'{path.name} changed or the installation moved. Use a new local extraction.')
        else:
            import json
            atomic(path,(json.dumps({'mcpServers':{game+'_vm':entry}},indent=2)+'\n').encode('utf8'))


def share_packages(directory):
    """Let an offline guest get exactly the same four verified runtime archives."""
    src=LOCAL/'packages'
    if not src.exists():
        return False
    check_path(src,folder=True)
    dest=directory/'packages'
    dest.mkdir(exist_ok=True)
    check_path(dest,folder=True)
    for filename,expected in PINS.items():
        path=src/filename
        if not path.exists():
            return False
        blob=read_bounded(path,16*1024*1024)
        if sha256(blob).hexdigest()!=expected:
            raise LinkError("Local package mismatch. Check docs/OFFLINE.md.")
        output=dest/filename
        if os.path.lexists(output):
            if sha256(read_bounded(output,16*1024*1024)).hexdigest()!=expected:
                raise LinkError("Unexpected package in the share. Check the pairing folder.")
        else:
            atomic(output,blob)
    return True


def host_setup():
    print("HOST  /  Pair a Windows VM\n")
    if (private_dir()/'host.dat').exists():
        record,box = load_config('host')
        key = bytes.fromhex(record['key'])
        directory = box.directory
        print("Reusing this PC's pairing. Close this window after copying the code.")
    else:
        print("Pick a new, empty folder to share with the VM. Do not share this kit or a drive.")
        chosen=path_input("Shared folder on this computer",Path.home()/SHARE_NAME)
        if not local_drive(chosen) or '..' in chosen.parts:
            raise LinkError('Use an absolute local path with an existing parent folder.')
        if not chosen.exists():
            if not chosen.parent.is_dir():
                raise LinkError("Choose a folder one level below an existing local directory.")
            for parent in [*reversed(chosen.parents)]:
                if parent != Path(parent.anchor):
                    check_path(parent,folder=True)
            if chosen.is_relative_to(LOCAL):
                raise LinkError('Choose a folder outside the kit.')
            chosen.mkdir()
        directory = checked_directory(chosen,host=True)
        if any(directory.iterdir()):
            raise LinkError("For privacy, select a new empty folder. Its contents have been left alone.")
        key=os.urandom(16)
        box=Box(directory,key)
        box.write(MARKER,{'format':1,'kit':'Game Relay'},limit=256)
        save_config('host',directory,key)
    config_files()
    if share_packages(directory):
        print("VM runtime packages ready in the shared folder. No VM download needed.")
    print(f"\n1  In VMware, share only this folder read/write as {SHARE_NAME}\n   {directory}")
    print("\n2  In the VM, run Connect VM.cmd from its separate copy of this kit.")
    print("   Enter this private code there. Keep the code out of chat and logs.\n")
    print('   '+code(key))
    print("\n3  Wait for READY in the VM. Test with Check Link.cmd here before connecting.")
    print("   Copy one generated entry into your host MCP client. Leave other entries in place.")
    print(f"   Cobalt Core       {LOCAL/'cobalt-vm.json'}")
    print(f"   Into the Breach   {LOCAL/'itb-vm.json'}   (separate ITB kit or campaign runner)")


def pair_vm():
    print("VM  /  Pair this computer\n")
    entered_folder=os.environ.get('GAME_RELAY_VM_SHARE','').strip().strip('"')
    folder=checked_directory(Path(entered_folder) if entered_folder else
                             path_input("Folder shared by your host PC",DEFAULT_SHARE))
    print("Enter the code from Host Setup. You can paste it even if it is hidden.")
    if sys.stdin.isatty():
        import getpass
        entered=getpass.getpass("Pairing code > ")
    else:
        entered=input()
    key=parse_code(entered)
    box=Box(folder,key)
    box.require_marker()
    # Both sides must be able to create and read files here.
    import secrets
    label='test-'+secrets.token_hex(12)
    box.write(label,{'check':True})
    try:
        if box.read(label)!={'check':True}:
            raise LinkError('Could not verify shared folder.')
    finally:
        box.clear(label)
    save_config('guest',folder,key)
    print("Paired. Windows will remember this pairing for your account.")


def choose():
    print("\n1  Cobalt Core MCP 3.33 through 3.48\n2  Into the Breach (Windows kit or raw flight)")
    v=input("Game [1] > ").strip()
    if v in ('1',''):
        return 'cobalt'
    if v=='2':
        return 'itb'
    raise LinkError("Choose 1 or 2.")


def host_check(game):
    _,box=load_config('host')
    client=Client(box,game,probe=True)
    print(f"\nPASS  |  {GAMES[game]}  |  {len(client.tools)} tools. No input sent.")
    print(f"Use the entry from {game}-vm.json on this computer. Keep Connect VM open in the VM.")


def adapter(game):
    if game=='cobalt':
        from .cobalt import validate_install,CobaltGame
        return validate_install,CobaltGame
    if game=='itb':
        from .itb import validate_install,ItbGame
        return validate_install,ItbGame
    raise LinkError('Unknown game.')


def game_folder(game,box):
    validate,make=adapter(game)
    default=None
    last=private_dir()/'cobalt-location.json'
    if game=='cobalt':
        print("\nUse a trusted Cobalt Core MCP installation on the VM (3.33 through 3.48).")
        print("Run its Setup.cmd first. If using Choose-Pilot.cmd, choose the pilot first.")
        if last.exists():
            previous=decode(read_bounded(last,8192)).get('folder')
            if isinstance(previous,str) and Path(previous).is_absolute():
                default=previous
        path=path_input("Paste the path to mcp.generated.json or its folder",default)
    else:
        print("\nFull ITB: run the ITB kit's Setup.cmd and Play-Test.cmd in the VM.")
        print("Choose its local installation folder containing MANIFEST.json and mcp.generated.json.")
        print("Two tools only: use Play-VM.cmd or an existing runner and choose a fresh flight with 000.json.")
        path=path_input("Paste the ITB installation folder or raw flight folder path")
        if not re.fullmatch("flight[0-9a-z]+", path.name) or os.path.lexists(path/'MANIFEST.json'):
            from .itb_kit import validate_install, ItbKitGame
            validate,make=validate_install,ItbKitGame
    root=validate(path).resolve(strict=True)
    share=box.directory
    if (root.is_relative_to(share) or share.is_relative_to(root) or
            any(p.samefile(share) for p in (root,*root.parents) if p!=Path(root.anchor)) or
            any(p.samefile(root) for p in share.parents if p!=Path(share.anchor))):
        raise LinkError("The game and its files must be outside the exchange folder.")
    if game=='cobalt' and root!=default:
        if last.exists():
            check_path(last)
        atomic(last,encode({'folder':str(root)}),replace=True)
    return root,make


def guest():
    if not (private_dir()/'guest.dat').exists():
        pair_vm()
    _,box=load_config('guest')
    game=choose()
    folder,make=game_folder(game,box)
    print("\nKeep this window open. Give the game the foreground inside the VM.")
    print("To stop, disconnect the host first. Use Ctrl+C here when idle.\n")
    app=make(folder)
    try:
        if game=='cobalt':
            if len(app.tools)==13:
                print("Named pilot enabled. Your client can read and write this pilot's journal.")
                print("Check the pilot name and photo preference with status before acting.")
            else:
                print("Journals off. Use Play-Test.cmd in the selected installation.")
        elif len(app.tools)>2:
            print("ITB kit connected. Verify the pilot and permissions with itb_status before playing.")
            if len(app.tools)>4:
                print("Named pilot journal enabled. The host can use the selected journal tools.")
        else:
            print("Raw flight connected. Only itb_observe and itb_act are available.")
        while True:
            kind=serve_once(box,game,app,lambda s:print(s,flush=True))
            if kind=='probe':
                continue
            if game=='itb':
                print('Session finished. Check the runner before reconnecting.')
                return
            # Fresh Cobalt bridge means action receipts cannot transfer. Never
            # silently follow a changed owner selection to a different save.
            break
    finally:
        app.close()
    print("For another MCP connection, run Connect VM.cmd again.")


def main(args):
    automation = args[:1]==['host']
    try:
        if os.name!='nt' or sys.maxsize <= 2**32:
            raise LinkError('Use 64-bit Windows.')
        if not local_drive(LOCAL) or any(d.is_junction() or d.is_symlink() for d in (LOCAL,*LOCAL.parents)):
            raise LinkError('Extract this kit on the local Windows disk, away from shared folders.')
        if automation and len(args)==2 and args[1] in GAMES:
            from .stdio import run
            with exclusive('host'):
                _,box=load_config('host')
                return run(box,args[1])
        print(f"\nGame VM Relay  {VERSION}\n")
        if args==['setup']:
            with exclusive('host'):
                host_setup()
        elif args==['pair']:
            with exclusive('guest'):
                pair_vm()
        elif args==['check']:
            with exclusive('host'):
                host_check(choose())
        elif args==['guest']:
            with exclusive('guest'):
                guest()
        else:
            raise LinkError("Use Host Setup, Check Link or Connect VM.")
        return 0
    except (KeyboardInterrupt,EOFError):
        print("Stopped. Check the game before deciding on another input.",file=sys.stderr)
    except (LinkError,ValueError,RuntimeError) as exc:
        print('Game VM Relay: '+(str(exc) if not automation or isinstance(exc,LinkError)
              else 'Verify the pairing and guest session.'),file=sys.stderr)
    except Exception:
        print('Game VM Relay: Check folder access, the selected game and both relay windows. '
              'If an input was pending, observe before trying anything else.',file=sys.stderr)
    return 2
