"""Build an allowlisted Windows preview archive without local/run data.

Only the files named in BUNDLE_FILES can enter the ZIP. Nickel, game binaries,
saves, local configuration, exports, backups, recorder logs and audit evidence
are deliberately absent. No build or game process is launched by this helper.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
from pathlib import Path
import zipfile


BUNDLE_FILES = (
    'bridge.py', 'attachment.py', 'combat_state.py', 'combat_assist.py', 'scene_state.py',
    'resolution_state.py', 'input_outcome.py', 'image_frames.py',
    'text_economy.py', 'map_text.py', 'rule_history.py', 'flight_stats.py', 'receipt_format.py',
    'flight_stats_report.py', 'rig_config.py', 'check_mcp.py',
    'zone_handoff.py', 'ZONE-HANDOFF.md',
    'state-export-mod/state_reader.py', 'state-export-mod/midrow_tactics.py',
    'state-export-mod/dist/HuginStateExport/HuginStateExport.dll',
    'state-export-mod/dist/HuginStateExport/nickel.json',
    'requirements.txt', 'Setup-Windows.ps1', 'Start-Cobalt.ps1',
    'QUICKSTART-WINDOWS.md', 'START-HERE.txt', 'Setup.cmd', 'Play-Test.cmd',
    'pilot_profile.py', 'pilot_journal.py', 'journal_tools.py', 'Choose-Pilot.cmd',
    'setup_windows.py', 'nickel_setup.py', 'requirements-windows.lock',
)


def _version(source):
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == 'BRIDGE_VERSION'
                for target in node.targets):
            if isinstance(node.value, ast.Constant) and type(node.value.value) is str:
                return node.value.value
    raise ValueError('No literal BRIDGE_VERSION in source.')


def build_preview(root, output):
    root, output = Path(root).resolve(), Path(output).resolve()
    if output.suffix.lower() != '.zip':
        raise ValueError('Preview output must be a ZIP file.')
    entries = {}
    for name in BUNDLE_FILES:
        source = root / name
        if not source.resolve().is_relative_to(root):
            raise ValueError(f'Bundle entry resolves outside installation: {name}')
        entries[name] = source.read_bytes()
    # Refuse known build metadata from Debug or revision-stamped binaries.
    # The alphabetic strings are portable PDB and CodeView signatures.
    dll = entries['state-export-mod/dist/HuginStateExport/HuginStateExport.dll']
    if b'MPDB' in dll or b'RSDS' in dll:
        raise ValueError('Exporter contains debug data. Rebuild in Release without symbols.')
    if re.search(rb'\d+\.\d+\.\d+\+[0-9a-fA-F]{40}', dll.replace(b'\x00', b'')):
        raise ValueError('Exporter contains a source revision. Rebuild in Release.')
    for key, blob in entries.items():
        if any(str(root).encode(codec).lower() in blob.lower() for codec in ('utf-8', 'utf-16-le')):
            raise ValueError(f'Local build directory found in {key}.')
    bridge_version = _version(entries['bridge.py'].decode('utf-8-sig'))
    mod = json.loads(entries['state-export-mod/dist/HuginStateExport/nickel.json'])
    if mod.get('UniqueName') != 'Hugin.StateExport' or mod.get('Version') != '0.' + bridge_version:
        raise ValueError('Bridge and exporter versions do not match.')
    manifest = {
        'schema': 'cobalt.windows_preview.v1',
        'bridge_version': bridge_version,
        'exporter_version': mod['Version'],
        'files': {name: {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
                  for name, data in entries.items()},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation preserves an existing reviewed archive.
    with zipfile.ZipFile(output, 'x', compression=zipfile.ZIP_DEFLATED) as bundle:
        # Use a fixed ZIP timestamp and platform for reproducible builds.
        entries['MANIFEST.json'] = json.dumps(manifest, indent=2).encode('utf-8')
        for name, data in entries.items():
            info = zipfile.ZipInfo(name, (2026, 12, 22, 0, 0, 0))
            info.create_system = 0
            bundle.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    manifest = build_preview(Path(__file__).resolve().parent, args.output)
    print(json.dumps({'archive': str(args.output.resolve()), 'files': len(manifest['files']),
                      'bridge_version': manifest['bridge_version'],
                      'sha256': hashlib.sha256(args.output.read_bytes()).hexdigest()}, indent=2))


if __name__ == '__main__':
    main()
