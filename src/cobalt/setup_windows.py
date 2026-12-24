"""Local setup and first-flight launcher. No model, MCP client or Steam settings are changed."""
import argparse
import csv
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import sysconfig

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))

try:
    import pilot_profile as profiles
    from nickel_setup import NickelError, URL, ZIP_NAME, ensure_nickel, verify_nickel
    from rig_config import explicit_combat_receipt_seconds, load_config, RigConfigError, validate_game_exe
except (ImportError, SyntaxError) as exc:
    sys.exit(f'Incomplete setup files ({exc}). Use Extract All on the original ZIP in a fresh folder.')

PYTHON = ROOT / '.venv/Scripts/python.exe'
MOD = Path('HuginStateExport')
DIST = ROOT / 'state-export-mod/dist' / MOD
DEPLOYED = ROOT / 'Nickel/ModLibrary' / MOD
MOD_FILES = ('HuginStateExport.dll', 'nickel.json')
PROFILE = ROOT / 'playtest-profile'
CONFIG = ROOT / 'rig-config.json'
CLIENT = ROOT / 'mcp.generated.json'
GAME_HELP = ('In Steam, right-click Cobalt Core, choose Manage > Browse local files, '
             'then use Copy as path on CobaltCore.exe.')


class Problem(Exception):
    pass


def report(message):
    print(message, flush=True)


def no_redirect(path):
    """Do not update or start a test profile through a symlink or junction."""
    if not path.is_relative_to(ROOT):
        raise Problem(f'Path outside the installation: {path}')
    while path != ROOT:
        if path.is_symlink() or path.is_junction():
            raise Problem(f'Found a redirected path: {path}\nUse a fresh folder for the preview.')
        path = path.parent


def closed_game():
    # tasklist is part of Windows. No elevation, shell association or PowerShell needed.
    cmd = Path(os.environ['SystemRoot']) / 'System32/tasklist.exe'
    task = subprocess.run([str(cmd), '/fo', 'csv', '/nh'], capture_output=True,
                          timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    rows = list(csv.reader(task.stdout.decode('oem', 'replace').splitlines()))
    if task.returncode or not any(len(r) >= 2 and r[1].isdigit() for r in rows):
        raise Problem('Windows could not check for an open game. Close Cobalt Core and try again.')
    if any(r and r[0].casefold() in ('cobaltcore.exe', 'nickel.exe', 'nickellauncher.exe') for r in rows):
        raise Problem('Save and exit Cobalt Core and close Nickel first. An open game keeps its original save.')


def steam_roots():
    import winreg
    for hive, key, name in (
            (winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 'SteamPath'),
            (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Valve\Steam', 'InstallPath')):
        try:
            with winreg.OpenKey(hive, key) as h:
                yield Path(winreg.QueryValueEx(h, name)[0])
        except (OSError, TypeError):
            pass
    for key in ('ProgramFiles(x86)', 'ProgramFiles'):
        if os.environ.get(key):
            yield Path(os.environ[key]) / 'Steam'


def games(roots):
    """Read only the paths in Steam's local library index. No disk-wide scan."""
    libraries = set(roots)
    for home in tuple(libraries):
        try:
            index = (home / 'steamapps/libraryfolders.vdf').read_text('utf-8-sig')
        except (OSError, UnicodeError):
            continue
        for lib in re.findall(r'^\s*"path"\s+"([^"\r\n]+)"', index, re.M | re.I):
            libraries.add(Path(lib.replace('\\\\', '\\')))
    hits = set()
    for lib in libraries:
        if not lib.is_absolute() or str(lib).startswith('\\\\'):
            continue
        candidate = lib / 'steamapps/common/Cobalt Core/CobaltCore.exe'
        if candidate.is_file() and (candidate.parent / 'Data').is_dir():
            hits.add(candidate.resolve())
    return sorted(hits)


def game_path(value):
    path = Path(value.strip().strip('"'))
    if path.is_dir():
        path = path / 'CobaltCore.exe'
    if not path.is_absolute() or path.name.lower() != 'cobaltcore.exe' or not path.is_file():
        raise Problem(f'Could not find CobaltCore.exe at {path}.\n{GAME_HELP}')
    if not (path.parent / 'Data').is_dir():
        raise Problem(f'The game Data folder is missing next to {path}.\n{GAME_HELP}')
    return Path(validate_game_exe(str(path.resolve())))


def choose_game(value, interactive):
    # A replacement game path cannot fix invalid receipt settings. Fail before installation.
    explicit_combat_receipt_seconds(ROOT)
    if value:
        return game_path(value)
    if CONFIG.is_file():
        try:
            return game_path(load_config(ROOT).game_exe)
        except (RigConfigError, Problem, OSError) as e:
            report(f'Previous game location needs attention. {e}')
            if not interactive:
                raise Problem('Specify --game-exe to update the previous location.')
    else:
        found = games(steam_roots())
        if len(found) == 1:
            return found[0]
        if found:
            report('More than one Steam copy found.\n' + '\n'.join(map(str, found)))
    if not interactive:
        raise Problem('Specify --game-exe with the full path. ' + GAME_HELP)
    report(GAME_HELP)
    return game_path(input('Paste the path here and press Enter: '))


def check_payload():
    manifest = ROOT / 'MANIFEST.json'
    if not manifest.is_file():
        raise Problem('Missing MANIFEST.json. Extract the entire Windows preview ZIP into a new folder.')
    record = json.loads(manifest.read_text('utf-8-sig'))
    items = record['files']
    required = {'setup_windows.py', 'Setup.cmd', 'Play-Test.cmd', 'bridge.py', 'combat_assist.py', 'rig_config.py',
                'nickel_setup.py', 'requirements-windows.lock', 'check_mcp.py', 'Choose-Pilot.cmd',
                'pilot_profile.py', 'pilot_journal.py', 'journal_tools.py', 'receipt_format.py',
                *((DIST / k).relative_to(ROOT).as_posix() for k in MOD_FILES)}
    if (record['schema'] != 'cobalt.windows_preview.v1' or not required.issubset(items)
            or record['bridge_version'] != '3.50' or record['exporter_version'] != '0.3.50'):
        raise Problem('Mismatched preview files. Extract this ZIP into a new folder.')
    for name, entry in items.items():
        path = ROOT / name
        if '..' in Path(name).parts or Path(name).is_absolute():
            raise Problem('Invalid manifest path. Extract a fresh preview ZIP.')
        no_redirect(path)
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != entry['sha256']:
            raise Problem(f'Missing or changed preview file: {name}\nExtract the original ZIP into a fresh folder.')
    for path in (CONFIG, CLIENT, DEPLOYED, ROOT / 'setup-backups', PYTHON,
                 ROOT / 'setup-log.txt', ROOT / 'state.json', ROOT / '.venv/pyvenv.cfg',
                 ROOT / '.venv/Lib/site-packages', *(DEPLOYED / k for k in MOD_FILES)):
        no_redirect(path)


def loader(args):
    local = ROOT / ZIP_NAME
    if (args.interactive and not args.nickel_zip and not args.download_nickel
            and not (ROOT / 'Nickel').exists() and not local.exists()
            and not (ROOT / Path(ZIP_NAME).stem / 'Nickel/Nickel.exe').exists()):
        report('Nickel 1.21.3 is the mod loader that lets the bridge read the game.')
        report(f'The official Windows archive is about 38 MB.\n{URL}')
        if input('Download and verify Nickel here? [y/N] ').strip().lower() not in ('y', 'yes'):
            raise Problem(f'No download started. Put {ZIP_NAME} beside Setup.cmd and run it again.')
        args.download_nickel = True
    return ensure_nickel(ROOT, archive=args.nickel_zip, download=args.download_nickel,
                         check_only=args.check)


def run_step(command, log, hint, timeout=240):
    result = subprocess.run([str(f) for f in command], cwd=ROOT, capture_output=True,
                            text=True, encoding='utf-8', errors='replace', timeout=timeout)
    log.write(result.stdout + '\n' + result.stderr + '\n')
    log.flush()
    if result.returncode:
        tail = next((s for s in reversed(result.stderr.splitlines()) if s.strip()), '')
        raise Problem(hint + '\n' + tail[:380] + '\nSee setup-log.txt for details. Keep it private.')
    return result.stdout


def check_environment():
    if not (ROOT / '.venv').exists():
        return
    if not PYTHON.is_file() or not (ROOT / '.venv/pyvenv.cfg').is_file():
        raise Problem('Existing .venv is incomplete. Keep it and extract this preview to a new folder.')
    probe = (
        "import sys, sysconfig; from pathlib import Path; "
        "sys.exit(not (sys.prefix != sys.base_prefix and "
        "Path(sys.prefix).resolve() == Path(sys.argv[1]).resolve() and "
        "sys.implementation.name == 'cpython' and sys.version_info[:2] == (3, 14) and "
        "sysconfig.get_platform() == 'win-amd64' and not sysconfig.get_config_var('Py_GIL_DISABLED')))"
    )
    result = subprocess.run([str(PYTHON), '-I', '-B', '-X', 'utf8', '-c', probe, str(ROOT / '.venv')],
                            capture_output=True, timeout=20)
    if result.returncode:
        raise Problem('Cannot verify a local .venv with standard x64 Python 3.14. '
                      'It was preserved. Use a new folder.')


def dependencies(wheelhouse, log):
    if not (ROOT / '.venv').exists():
        run_step([sys.executable, '-I', '-X', 'utf8', '-m', 'venv', ROOT / '.venv'], log,
                 'Cannot create .venv. Use a writable folder and the full Python 3.14 installer.')
    check_environment()
    pip = [PYTHON, '-I', '-X', 'utf8', '-m', 'pip', '--isolated', '--require-virtualenv', '--disable-pip-version-check',
           '--no-input']
    origin = (['--no-index', '--find-links', wheelhouse] if wheelhouse else
              ['--index-url', 'https://pypi.org/simple'])
    run_step([*pip, 'install', '--progress-bar', 'off', '--only-binary=:all:', '--require-hashes',
              *origin, '-r', ROOT / 'requirements-windows.lock'], log,
             'Package install failed. Check your local wheel folder.' if wheelhouse else
             'Package install failed. Check internet access to PyPI and try again.')
    run_step([*pip, 'check'], log, 'Package check failed. Try a fresh extraction.')


def write_atomic(dest, body):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as stream:
        scratch = Path(stream.name)
        stream.write(body)
    try:
        os.replace(scratch, dest)
    finally:
        scratch.unlink(missing_ok=True)


def contents(game):
    def encoded(value):
        return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode('utf8')
    pilot = profiles.selected(ROOT)
    args = ['-B', str(ROOT / 'bridge.py')] + (pilot.args if pilot else [])
    entry = dict(type='stdio', command=str(PYTHON), args=args)
    no_redirect(CONFIG)
    settings = dict(game_exe=str(game))
    seconds = explicit_combat_receipt_seconds(ROOT)
    if seconds is not None:
        settings['combat_receipt_seconds'] = seconds
    return {**{DEPLOYED / k: (DIST / k).read_bytes() for k in MOD_FILES},
            CONFIG: encoded(settings),
            CLIENT: encoded(dict(mcpServers=dict(cobalt_game=entry)))}


def deploy(game, log):
    changes = {}
    backup = ROOT / 'setup-backups' / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    try:
        for dest, body in contents(game).items():
            no_redirect(dest)
            old = dest.read_bytes() if dest.exists() else None
            if old == body:
                continue
            if old is not None:
                copy = backup / dest.relative_to(ROOT)
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, copy)
            write_atomic(dest, body)
            changes[dest] = old
        if Path(load_config(ROOT).game_exe) != game:
            raise Problem('The saved game path did not pass validation.')
        reply = json.loads(run_step([PYTHON, '-B', '-X', 'utf8', ROOT / 'check_mcp.py'], log,
                                    'The local MCP check failed. Close the game and try setup again.', 65))
        state = json.loads(reply['status'][0])
        if (reply['mcp_handshake'] != 'PASS' or len(reply['tool_inventory']) != (13 if profiles.selected(ROOT) else 10)
                or state['bridge_version'] != '3.50' or state['ready'] or state['bound'] or 'found 0.' not in state['reason']
                or reply['inputs_requested'] or reply['screenshots_requested'] or reply['model_calls']):
            raise Problem('Unexpected helper status. Close the game, then run setup again. See setup-log.txt.')
    except BaseException:
        for path, old in reversed(changes.items()):
            if old is None:
                path.unlink(missing_ok=True)
            else:
                write_atomic(path, old)
        raise
    if backup.exists():
        report(f'Previous files backed up in {backup}')


def isolate_profile(pilot=None):
    target = pilot.directory / "playtest-profile" if pilot else PROFILE
    no_redirect(target)
    flag = target / '.cobalt-preview'
    no_redirect(flag)
    if target.resolve() == (Path(os.environ['APPDATA']) / 'CobaltCore').resolve():
        raise Problem('Choose a preview location outside your regular saves.')
    if target.exists():
        if not flag.is_file():
            raise Problem(f'Unrecognized playtest-profile folder. Keep it intact. Use a new preview folder.')
    else:
        # Publish the whole profile at once. Windows rename fails if another launcher
        # created the destination first. Never seed a previously used profile.
        with tempfile.TemporaryDirectory(dir=ROOT, prefix='.new-playtest-') as tmp:
            fresh = Path(tmp)
            (fresh / 'Settings.json').write_bytes(b'{"fullscreen":false}')
            (fresh / flag.name).write_text('Created by Play-Test.cmd for this separate save.\n',
                                          encoding='utf-8')
            # Nickel 1.21.3 reads each provider's own IsEnabled flag from
            # --privateModStoragePath. Only seed an unpublished profile.
            # Never touch a real account or merge into existing credentials.
            storage = fresh / 'Nickel' / 'PrivateModStorage'
            storage.mkdir(parents=True)
            for provider in ('GitHub', 'NexusMods'):
                config = storage / f'Nickel.UpdateChecks.{provider}.json'
                with config.open('xb') as f:
                    f.write(b'{"IsEnabled":false}\n')
            fresh.rename(target)
        report('New windowed test profile. Nickel GitHub and NexusMods update checks start off.')
        report('You can enable them in Mod Settings for this profile.')
    stack = [target]
    while stack:
        for child in stack.pop().iterdir():
            if child.is_junction() or child.is_symlink():
                raise Problem('Test profile contains a redirected path. Use a fresh preview folder.')
            if child.is_dir():
                stack.append(child)
    return target


def play_test():
    if not PYTHON.is_file() or not CONFIG.is_file():
        raise Problem('Run Setup.cmd first.')
    if not CLIENT.is_file():
        raise Problem('Missing mcp.generated.json. Please run Setup.cmd again.')
    game = game_path(load_config(ROOT).game_exe)
    if CLIENT.read_bytes() != contents(game)[CLIENT]:
        raise Problem('MCP paths have changed. Run Setup.cmd again and update your client.')
    verify_nickel(ROOT)
    for k in MOD_FILES:
        if not (DEPLOYED / k).is_file() or (DEPLOYED / k).read_bytes() != (DIST / k).read_bytes():
            raise Problem('Exporter is missing or out of date. Close the game and run Setup.cmd.')
    pilot = profiles.selected(ROOT)
    profile = isolate_profile(pilot)
    closed_game()
    profiles.require_current(ROOT, pilot)
    report('Local pilot: ' + (pilot.name if pilot else 'journal off'))
    report(f'Game: {game}\nTest save: {profile}\nSteam integration disabled for this launch.')
    launcher = ROOT / 'Nickel/NickelLauncher.exe'
    proc = subprocess.Popen([str(launcher), '--gamePath', str(game), '--savePath', str(profile),
                             '--initSteam', 'false',
                             '--modStoragePath', str(profile / 'Nickel/ModStorage'),
                             '--privateModStoragePath', str(profile / 'Nickel/PrivateModStorage'),
                             '--assemblyCachePath', str(profile / 'Nickel/Cache')], cwd=launcher.parent,
                            env={**os.environ, 'HUGIN_STATE_PATH': str(ROOT / 'state.json')},
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        code = proc.wait(timeout=1.0)
    except subprocess.TimeoutExpired:
        pass
    else:
        if code:
            raise Problem(f'Nickel launcher exited with code {code}. Check Nickel\\Logs.')
    report('Nickel launch requested. Look for Select Profile on the first launch. See START-HERE.txt.')


def choose_pilot():
    if not PYTHON.is_file() or not CONFIG.is_file() or not CLIENT.is_file():
        raise Problem('Run Setup.cmd first.')
    game = game_path(load_config(ROOT).game_exe)
    selector = ROOT / profiles.SELECTOR
    profiles.safe(selector)
    previous = selector.read_bytes() if selector.exists() else None
    pilot = profiles.choose(ROOT)
    closed_game()
    if (selector.read_bytes() if profiles.safe(selector).exists() else None) != previous:
        raise Problem('Pilot changed while choosing. Open Choose-Pilot.cmd again.')
    selection = pilot.selector() if pilot else {'mode': 'off'}
    new = (json.dumps(selection, indent=2) + '\n').encode()
    write_atomic(selector, new)
    try:
        # The selector and generated arguments must agree before a launch.
        # A stale client cannot read another pilot even across reconnections.
        profiles.require_current(ROOT, pilot)
        with (ROOT / 'setup-log.txt').open('a', encoding='utf8') as log:
            deploy(game, log)
    except BaseException:
        if previous is None:
            selector.unlink(missing_ok=True)
        else:
            write_atomic(selector, previous)
        raise
    report('Selected ' + (pilot.name if pilot else 'the original test profile, journal off'))
    report(f"PASS | Local bridge check connected {13 if pilot else 10} tools. Game closed.")
    report('Copy the entire updated cobalt_game entry from mcp.generated.json into your client.')
    report('Reconnect in a fresh chat and double-click Play-Test.cmd.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game-exe', help='Installed CobaltCore.exe or its folder')
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument('--nickel-zip', type=Path, help='Local Nickel 1.21.3 Windows archive')
    choice.add_argument('--download-nickel', action='store_true', help='Get the pinned official archive')
    parser.add_argument('--wheelhouse', type=Path, help='Local directory of the locked Python wheels')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Check prerequisites without writes or network')
    mode.add_argument('--interactive', action='store_true', help='Prompt for any missing prerequisites')
    mode.add_argument('--choose-pilot', action='store_true', help='Select a local journal and save')
    mode.add_argument('--play-test', action='store_true', help='Launch only the separate test profile')
    args = parser.parse_args()
    if (os.name != 'nt' or sys.version_info[:2] != (3, 14) or sys.implementation.name != 'cpython'
            or sysconfig.get_platform() != 'win-amd64' or sysconfig.get_config_var('Py_GIL_DISABLED')):
        raise Problem('Install standard x64 Python 3.14 on Windows. See https://www.python.org/downloads/windows/')
    if (args.play_test or args.choose_pilot) and (args.game_exe or args.nickel_zip or args.download_nickel or args.wheelhouse):
        raise Problem('Run setup separately. Test play always uses the saved game location.')
    check_payload()
    check_environment()
    closed_game()
    if args.choose_pilot:
        choose_pilot()
        return
    if args.play_test:
        play_test()
        return
    report('Cobalt Core MCP | Windows preview 3.50 | setup 2')
    report('Setup stays in this folder. It does not start a game, edit your MCP client or use a save.')
    if args.wheelhouse:
        args.wheelhouse = args.wheelhouse.resolve()
        if not args.wheelhouse.is_dir():
            raise Problem('Supply an existing folder of Windows wheels with --wheelhouse.')
    report(f'[1/5] Python {sys.version.split()[0]} (x64) and preview files OK')
    game = choose_game(args.game_exe, args.interactive)
    report(f'[2/5] Cobalt Core: {game}')
    if args.interactive:
        report('Setup will install the pinned Python packages from PyPI in .venv.' if not args.wheelhouse
               else 'Setup will install packages from your wheel folder in .venv.')
    report('[3/5] ' + loader(args))
    if args.check:
        report('Prerequisites checked. No downloads, installation or game launch performed.')
        return
    report('[4/5] Checking the local Python environment. First setup can take a few minutes.')
    with (ROOT / 'setup-log.txt').open('w', encoding='utf8') as log:
        dependencies(args.wheelhouse, log)
        closed_game()
        report('[5/5] Installing the exporter and checking the local MCP connection...')
        deploy(game, log)
    pilot = profiles.selected(ROOT)
    report(f'\nPASS | Local bridge check connected {13 if pilot else 10} tools. Game closed as expected.')
    report('Optional: run Choose-Pilot.cmd for a personal journal and save before connecting.')
    report(f'1. Add the cobalt_game entry from {CLIENT} to your MCP client.')
    report(f'   Local stdio command: {PYTHON}\n   Argument 1: -B\n   Argument 2: {ROOT / "bridge.py"}')
    if pilot:
        report(f'   Argument 3: --pilot\n   Argument 4: {pilot.binding}')
    report('2. Reconnect the client. Double-click Play-Test.cmd to start your separate test save.')
    report('3. Look for Select Profile on the first launch. See START-HERE.txt for the first prompt.')


if __name__ == '__main__':
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        sys.exit('\nStopped. No game started.')
    except (Problem, NickelError, RigConfigError, OSError, ValueError, KeyError, TypeError,
            subprocess.SubprocessError, IndexError) as exc:
        sys.exit(f'\nCould not continue. {exc}')
