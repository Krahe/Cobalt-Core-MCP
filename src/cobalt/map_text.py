"""Transactional prose compression for already validated, visible map graphs.

This module never supplies an input target or changes a snapshot. The controller
must retain the complete current native receipt, geometry and target list. Call
``commit`` only after the prepared text has successfully passed the final serve
check. Maps may be separated by any number of combat or dialogue observations.
"""
from __future__ import annotations

from dataclasses import dataclass, field


_MAP_FIELDS = frozenset(('route', 'ready', 'map_id', 'topology_id', 'zone', 'zone_source', 'nodes', 'reason'))
_NODE_FIELDS = frozenset(('id', 'x', 'y', 'type', 'current', 'visited', 'reachable',
                          'enabled', 'rect', 'edges'))
_FLAGS = ('current', 'visited', 'reachable', 'enabled')


@dataclass(frozen=True)
class _MapFrame:
    identity: tuple
    sequence: int
    topology_sequence: int
    topology: tuple
    flags: tuple


@dataclass(frozen=True)
class PreparedMapText:
    text: str
    full: bool
    reason: str
    source_chars: int
    output_chars: int
    _owner: object = field(repr=False)
    _generation: int = field(repr=False)
    _frame: _MapFrame | None = field(repr=False)


def map_checkpoint(value, targets):
    """Describe a settled map choice. This hint grants no input authority."""
    if (type(value) is not dict or value.get('ready') is not True
            or value.get('route') != 'MapRoute' or value.get('reason')
            or value.get('zone_source') != 'localized_rule' or not targets):
        return None
    zone = value.get('zone')
    if type(zone) is not str or not zone.strip() or zone.strip().lower() == 'unknown' or not zone.isprintable():
        return None
    # Work from the verified graph, before prose shortening. The same map
    # can be reached by an advance with several preceding dialogue lines.
    nodes = value['nodes']
    current = [n for n in nodes if n['current']]
    if len(current) != 1 or not current[0]['visited']:
        return None
    here = current[0]
    choices = [n for n in nodes if n['enabled']]
    ids = {n['id'] for n in choices}
    if (not ids or {t['id'] for t in targets} != ids or len(ids) != len(targets)
            or not ids.issubset(here['edges'])
            or any(not n['reachable'] or n['visited'] for n in choices)):
        return None
    # A future exit elsewhere in the graph, a wormhole, a boss reward menu
    # or an unavailable target does not establish the end of a zone.
    kinds = {n['type'] for n in choices}
    if here['type'] == 'boss' and kinds == {'exit'}:
        kind = 'zone_end'
    elif 'boss' in kinds:
        kind = 'before_boss'
    else:
        kind = 'route'
    return {'zone': zone, 'node': here['id'], 'kind': kind}


def _known_frame(snapshot, context):
    """Copy the known display contract into immutable values, or decline reuse.

    The SceneStateReader remains the validation authority. These additional
    conservative checks ensure an incomplete fake/legacy or extended payload
    cannot prime a partial display baseline. Pixel geometry is deliberately
    absent from the prose key; it stays in the controller's fresh receipt.
    """
    from scene_state import MAP_TYPES, _map_text

    data = getattr(snapshot, 'data', None)
    seq = getattr(snapshot, 'seq', None)
    session = getattr(snapshot, 'session_id', None)
    # _read_combat preserves the validated native data inside a CombatSnapshot
    # wrapper, whose convenience attributes omit .ready. Direct SceneSnapshots
    # expose it; both forms must still have native data.ready == True.
    ready = getattr(snapshot, 'ready', data.get('ready') if type(data) is dict else None)
    if (getattr(snapshot, 'kind', None) != 'map'
            or ready is not True
            or type(data) is not dict or data.get('ready') is not True
            or data.get('kind') != 'map' or data.get('route') != 'MapRoute'
            or type(seq) is not int or seq < 0
            or type(session) is not str or not session):
        return None
    pid = data.get('producer_pid')
    value = data.get('map')
    if (type(pid) is not int or pid < 1 or type(value) is not dict
            or set(value) - _MAP_FIELDS or value.get('route') != 'MapRoute'
            or value.get('ready') is not True or value.get('reason')):
        return None
    map_id, zone = value.get('map_id'), value.get('zone')
    identity_kind = 'topology_id' if 'topology_id' in value else 'map_id'
    identity_value = value.get(identity_kind)
    if (type(map_id) is not str or not map_id or not map_id.isprintable()
            or type(identity_value) is not str or not identity_value
            or len(identity_value) > 128 or not identity_value.isprintable()
            or type(zone) is not str or not zone.strip() or not zone.isprintable()
            or zone.strip().lower() == 'unknown' or value.get('zone_source') != 'localized_rule'
            or type(context) is not tuple or context != (session, identity_value)):
        return None
    nodes = value.get('nodes')
    if type(nodes) is not list or not 1 <= len(nodes) <= 96:
        return None
    topology, flags, seen = [], [], set()
    for node in nodes:
        if type(node) is not dict or set(node) != _NODE_FIELDS:
            return None
        ident, node_type, edges = node['id'], node['type'], node['edges']
        if (type(ident) is not str or not ident or not ident.isprintable() or ident in seen
                or type(node_type) is not str or node_type not in MAP_TYPES - {'unknown'}
                or any(type(node[c]) is not int for c in ('x', 'y'))
                or any(type(node[f]) is not bool for f in _FLAGS)
                or (node['enabled'] and not node['reachable'])
                or type(edges) is not list
                or any(type(edge) is not str for edge in edges)
                or len(set(edges)) != len(edges)):
            return None
        seen.add(ident)
        topology.append((ident, node['x'], node['y'], node_type, tuple(edges)))
        flags.append((ident, *(node[f] for f in _FLAGS)))
    if (sum(row[1] for row in flags) > 1 or not any(row[4] for row in flags)
            or any(edge not in seen for row in topology for edge in row[4])):
        return None
    # Forward changes to the renderer must remain fully visible until this
    # compressor explicitly supports the new prose contract.
    if getattr(snapshot, 'text', None) != _map_text(value, True):
        return None
    identity = (pid, session, 'MapRoute', (identity_kind, identity_value), zone, value['zone_source'])
    return _MapFrame(identity, seq, seq, tuple(topology), tuple(flags))


def _flag_text(row):
    flags = [name for name, active in zip(_FLAGS[:3], row[1:4]) if active]
    if row[3] and not row[4]:
        flags.append('disabled')
    return '[' + ','.join(flags) + ']'


class MapTextHistory:
    """One controller's last successfully served map, with bounded memory.

    ``context`` is native (session_id, topology_id), or (session_id, map_id)
    for legacy exporters lacking topology_id; never a Python logging session.
    topology_id identifies the map object across recreated MapRoutes. map_id
    still binds the controller's complete fresh route/geometry/input receipt.
    Producer PID and zone provenance are independently bound.
    Calling prepare never mutates history, including when full=True. Preparing
    a full non-map observation schedules a map reset for that successful serve.
    Ordinary non-map observations preserve the previous map.
    """
    def __init__(self):
        self._owner = object()
        self._generation = 0
        self._frame = None

    def reset(self) -> None:
        """Invalidate pending plans and forget the map on attachment changes."""
        self._generation += 1
        self._frame = None

    def prepare(self, snapshot, *, context=None, full: bool = False) -> PreparedMapText:
        if type(full) is not bool:
            raise ValueError('full must be a boolean.')
        source = getattr(snapshot, 'text', None)
        if type(source) is not str:
            raise ValueError('A snapshot must provide full text.')
        frame = None
        result, reason, is_full = source, 'full-request' if full else 'first-map', True
        if getattr(snapshot, 'kind', None) != 'map':
            frame = None if full else self._frame
            reason = 'full-reset' if full else 'not-map'
        else:
            frame = _known_frame(snapshot, context)
            previous = self._frame
            if frame is None:
                reason = 'unknown-map-contract'
            elif full:
                pass
            elif previous is None:
                pass
            elif frame.identity != previous.identity:
                reason = 'map-identity-changed'
            elif frame.topology != previous.topology:
                reason = 'topology-changed'
            elif frame.sequence < previous.sequence:
                reason = 'sequence-regressed'
            elif frame.sequence == previous.sequence and frame.flags != previous.flags:
                reason = 'same-sequence-changed'
            else:
                changes = [row for row, prior in zip(frame.flags, previous.flags) if row != prior]
                header = (f'MAP {frame.identity[4]} '
                          f'[topology unchanged from seq {previous.topology_sequence}]')
                if changes:
                    types = {row[0]: row[3] for row in frame.topology}
                    lines = [header, f'FLAGS since seq {previous.sequence}:']
                    lines.extend(f'{row[0]} {types[row[0]]} {_flag_text(row)}' for row in changes)
                    compact = '\n'.join(lines)
                else:
                    compact = header + f'\nFLAGS unchanged since seq {previous.sequence}'
                if len(compact) < len(source):
                    result, reason, is_full = compact, 'flags-delta' if changes else 'unchanged', False
                    frame = _MapFrame(frame.identity, frame.sequence, previous.topology_sequence,
                                      frame.topology, frame.flags)
                else:
                    reason = 'not-shorter'
        return PreparedMapText(result, is_full, reason, len(source), len(result),
                               self._owner, self._generation, frame)

    def commit(self, prepared: PreparedMapText) -> None:
        if (type(prepared) is not PreparedMapText or prepared._owner is not self._owner
                or prepared._generation != self._generation):
            raise ValueError('Display plan is stale or belongs to another controller.')
        self._frame = prepared._frame
        self._generation += 1
