"""Bounded optional current-board descriptions; never an input authority.

The native producer supplies type-aware public semantics. This consumer checks
the display contract and matches rows to the current inventory. It neither runs
game actions nor predicts the state after a card or enemy phase.
"""
from __future__ import annotations


class DescriptionError(ValueError):
    pass


def _text(value, maximum=128):
    if type(value) is not str or not 0 < len(value) <= maximum or not value.isprintable():
        raise DescriptionError('invalid text')
    return value


def _int(value):
    if type(value) is not int or abs(value) > 1_000_000:
        raise DescriptionError('invalid integer')
    return value


def _bool(value):
    if type(value) is not bool:
        raise DescriptionError('invalid boolean')
    return value


def _list(value, maximum=128):
    if type(value) is not list or len(value) > maximum:
        raise DescriptionError('invalid list')
    return value


def _object(value, fields):
    if type(value) is not dict or set(value) - fields:
        raise DescriptionError('unknown description contract')
    return value


def _occupant(row):
    label = _text(row.get('k'))
    if label == 'SpaceMine' and row.get('bigMine') is True:
        label = 'SpaceMineBig'
    prefix = ''
    if label == 'Asteroid' and not row.get('friendly') and not row.get('hostile'):
        prefix = 'neutral '
    if row.get('up') is True:
        label += '+'
    # Native fromPlayer defaults true even in some enemy setup paths. These
    # are public flags, not ownership or provenance assertions.
    if type(row.get('fromPlayer')) is bool:
        label += '[fromPlayer=' + str(row['fromPlayer']).lower() + ']'
    for predicate in ('friendly', 'hostile'):
        if row.get(predicate) is True:
            label += '[' + predicate + '=true]'
    if row.get('bubble') is True:
        label += '[bubble]'
    return prefix + label


def _target(value):
    _object(value, {'side', 'x', 'part', 'trait', 'invincible', 'stun', 'effect'})
    side = value.get('side')
    if side not in ('you', 'enemy'):
        raise DescriptionError('unknown side')
    x, part = _int(value.get('x')), _text(value.get('part'))
    result = side + ':x' + str(x) + ':' + part
    invincible = _bool(value['invincible']) if 'invincible' in value else False
    if invincible:
        if part in ('miss', 'unknown'):
            raise DescriptionError('defense without a current part')
        result += '[invincible]'
    if 'trait' in value:
        trait = _text(value['trait'])
        if trait not in ('none', 'armor', 'weak', 'brittle'):
            raise DescriptionError('unknown visible trait')
        if trait != 'none':
            if invincible:
                raise DescriptionError('damage trait hidden by invincibility')
            result += '[' + trait + ' trait]'
    if 'stun' in value:
        stun = _text(value['stun'])
        if stun not in ('none', 'stunnable', 'unstunnable', 'breakable'):
            raise DescriptionError('unknown visible stun trait')
        if stun != 'none':
            if part in ('miss', 'unknown'):
                raise DescriptionError('stun trait without a current part')
            result += '[' + stun + ']'
    if 'effect' in value:
        effect = _text(value['effect'])
        if effect not in ('attack', 'shield', 'energy_if_player', 'conditional_copy'):
            raise DescriptionError('unknown beam effect')
        if effect not in ('attack', 'conditional_copy'):
            result += '[' + effect + ']'
    return result


def _drone(value, board):
    _object(value, {'x', 'k', 'key', 'known', 'behavior', 'base_damage', 'amount',
                    'targets', 'bubble', 'invincible', 'reason', 'immovable',
                    'displacement_per_damage', 'player_hit_dir', 'enemy_hit_dir',
                    'bubble_prevents_nonpiercing_kick', 'is_player_goal'})
    x, kind = _int(value.get('x')), _text(value.get('k'))
    if x not in board or board[x].get('k') != kind:
        raise DescriptionError('description does not match current board')
    _text(value.get('key'))
    known = _bool(value.get('known'))
    bubble = _bool(value.get('bubble'))
    invincible = _bool(value['invincible']) if 'invincible' in value else False
    if invincible != (known and kind in ('IndestructibleDrone', 'Football', 'FootballGoal')):
        raise DescriptionError('native invincibility classification disagrees')
    if bubble != (board[x].get('bubble') is True):
        raise DescriptionError('protection does not match current board')
    label = kind + ('+' if board[x].get('up') is True else '')
    protections = (['bubble'] if bubble else []) + (['invincible'] if invincible else [])
    if protections:
        label += '[' + ','.join(protections) + ']'
    targets = _list(value.get('targets'), 2)
    if not known:
        return label + ': behavior unavailable (' + _text(value.get('reason', 'unsupported')) + ')'
    behavior = _text(value.get('behavior'))
    amount = _int(value['amount']) if 'amount' in value else None
    expected = {'AttackDrone': 'attack_each_turn', 'CrystalDrone': 'attack_each_turn',
                'DualDrone': 'dual_attack_each_turn', 'ShieldDrone': 'shield_beam_each_turn',
                'EnergyDrone': 'energy_beam_each_turn', 'JupiterDrone': 'copies_player_attack',
                'RepairKit': 'heal_destroyer_on_destroy',
                'SpaceMine': 'damage_destroyer_on_destroy',
                'Geode': 'shard_player_on_destroy',
                'Football': 'block_then_kick', 'FootballGoal': 'football_goal',
                'IndestructibleDrone': 'no_autonomous_action', 'SevenDrone': 'no_autonomous_action'}
    if expected.get(kind) != behavior:
        raise DescriptionError('native type and behavior disagree')
    expected_key = 'AttackDrone+' if kind == 'AttackDrone' and board[x].get('up') is True else kind
    if kind == 'SpaceMine':
        big = _bool(board[x].get('bigMine'))
        if big:
            expected_key = 'SpaceMineBig'
            label = label.replace('SpaceMine', expected_key, 1)
        if ('up' in board[x] or targets or 'amount' in value
                or _int(value.get('base_damage')) != (3 if big else 2)):
            raise DescriptionError('mine variant, damage or destruction target disagrees')
    if value['key'] != expected_key:
        raise DescriptionError('native type and upgrade key disagree')
    if any(type(target) is not dict or target.get('x') != x for target in targets):
        raise DescriptionError('ray does not match current object column')
    if behavior == 'dual_attack_each_turn':
        if len(targets) != 2 or {target.get('side') for target in targets} != {'you', 'enemy'}:
            raise DescriptionError('dual drone needs both directions')
    elif behavior in ('attack_each_turn', 'shield_beam_each_turn', 'energy_beam_each_turn') and len(targets) != 1:
        raise DescriptionError('beam needs one described direction')
    if behavior == 'copies_player_attack' and len(targets) != 1:
        raise DescriptionError('triggered copy needs its conditional current ray')
    if behavior in ('attack_each_turn', 'shield_beam_each_turn', 'energy_beam_each_turn', 'copies_player_attack'):
        side = 'you' if board[x].get('toPlayer') is True else 'enemy'
        if targets[0].get('side') != side:
            raise DescriptionError('ray direction disagrees with current board')
    if behavior in ('attack_each_turn', 'dual_attack_each_turn'):
        expected_damage = 2 if kind == 'AttackDrone' and board[x].get('up') is True else 1
        if value.get('base_damage') != expected_damage or type(value.get('base_damage')) is not int:
            raise DescriptionError('native base damage disagrees')
    if behavior in ('shield_beam_each_turn', 'energy_beam_each_turn', 'heal_destroyer_on_destroy',
                    'shard_player_on_destroy') and amount is None:
        raise DescriptionError('effect amount unavailable')
    if behavior in ('shield_beam_each_turn', 'energy_beam_each_turn', 'heal_destroyer_on_destroy',
                    'shard_player_on_destroy'):
        if amount != (2 if behavior == 'heal_destroyer_on_destroy' else 1):
            raise DescriptionError('native effect amount disagrees')
    if behavior in ('attack_each_turn', 'dual_attack_each_turn'):
        detail = 'attack base' + str(_int(value.get('base_damage')))
    elif behavior == 'shield_beam_each_turn':
        detail = 'shield' + str(amount) + ' beam'
    elif behavior == 'energy_beam_each_turn':
        detail = 'energy' + str(amount) + ' beam (gain only when targeting player)'
    elif behavior == 'copies_player_attack':
        detail = 'copies a triggered player attack; no automatic shot'
    elif behavior == 'heal_destroyer_on_destroy':
        if targets:
            raise DescriptionError('destruction effect has no automatic ray')
        detail = 'on destruction heals destroyer hull' + str(amount)
    elif behavior == 'damage_destroyer_on_destroy':
        detail = ('on destruction -> destroyer takes base ' + str(value['base_damage'])
                  + ' normal damage if hit at this column (modifiers apply)')
    elif behavior == 'shard_player_on_destroy':
        if targets or 'base_damage' in value:
            raise DescriptionError('destruction effect has no automatic ray or attack damage')
        detail = ('no autonomous action; destroy -> YOU shard' + str(amount)
                  + ' (subject to shardMax cap); Catch removal is not destruction')
    elif behavior == 'no_autonomous_action':
        if targets:
            raise DescriptionError('inert object cannot certify a ray')
        detail = 'no automatic ray'
    elif behavior == 'block_then_kick':
        if (targets or 'base_damage' in value or 'amount' in value
                or _bool(value.get('immovable')) is not False
                or _int(value.get('displacement_per_damage')) != 1
                or _int(value.get('player_hit_dir')) != -1
                or _int(value.get('enemy_hit_dir')) != 1
                or _bool(value.get('bubble_prevents_nonpiercing_kick')) is not True):
            raise DescriptionError('native Football displacement contract disagrees')
        detail = ('blocks shot -> kicks by damage columns (player hit LEFT, enemy hit RIGHT)'
                  '; kick resolves before later queued shots, so can block again at new x'
                  '; nonpiercing bubble hit pops bubble without kick'
                  '; launch into ball destroys non-invincible spawn and kicks 2 columns'
                  ' (heavy missile 3, player LEFT, enemy RIGHT) even through bubble'
                  '; collisions/walls apply; no phase outcome forecast')
    elif behavior == 'football_goal':
        goal = _bool(value.get('is_player_goal'))
        if (targets or 'base_damage' in value or 'amount' in value
                or _bool(value.get('immovable')) is not True
                or type(board[x].get('isPlayerGoal')) is not bool
                or board[x]['isPlayerGoal'] != goal):
            raise DescriptionError('native FootballGoal identity contract disagrees')
        detail = ('immovable goal; isPlayerGoal=' + str(goal).lower()
                  + (' (ENEMY GOAL, score here in Sports)' if goal else ' (YOUR GOAL, defend in Sports)')
                  + '; no automatic ray')
    else:
        raise DescriptionError('unsupported native behavior')
    if targets:
        detail += ' -> ' + ' & '.join(_target(target) for target in targets)
    elif behavior in ('attack_each_turn', 'dual_attack_each_turn',
                       'shield_beam_each_turn', 'energy_beam_each_turn'):
        raise DescriptionError('beam has no described direction')
    return label + ': ' + detail


def _descriptions(drones, board):
    # Validate every row before factoring adjacent identical destruction effects.
    # The independent inventory retains all per-column flags and protections.
    items = []
    previous = None
    for row in drones:
        detail = _drone(row, board)
        column = str(row['x'])
        group = (row['k'], detail) if row['known'] and row['k'] in ('Geode', 'SpaceMine') else None
        if group is not None and group == previous:
            items[-1][0].append(column)
        else:
            items.append(([column], detail))
        previous = group
    return ['x' + (xs[0] if len(xs) == 1 else '[' + ','.join(xs) + ']') + ' ' + detail
            for xs, detail in items]


def _spawns(hand):
    active, errors = [], False
    for card in _list(hand or [], 512):
        if type(card) is not dict or 'spawns' not in card:
            continue
        try:
            for spawn in _list(card['spawns'], 64):
                _object(spawn, {'index', 'kind', 'from_player', 'from_x', 'offset',
                                'multi_bay_volley', 'disabled', 'native_kind', 'upgraded', 'bubble'})
                index = _int(spawn.get('index'))
                if index < 0:
                    raise DescriptionError('invalid action index')
                kind = _text(spawn.get('kind'))
                from_player = _bool(spawn.get('from_player'))
                offset = _int(spawn.get('offset'))
                explicit = spawn.get('from_x')
                if explicit is not None:
                    _int(explicit)
                multiple = _bool(spawn.get('multi_bay_volley'))
                disabled = _bool(spawn.get('disabled'))
                native = _bool(spawn.get('native_kind'))
                if 'upgraded' in spawn:
                    _bool(spawn['upgraded'])
                if native and kind == 'SpaceMine':
                    if 'upgraded' not in spawn:
                        kind = 'SpaceMine[size unknown]'
                    elif spawn['upgraded']:
                        kind = 'SpaceMineBig'
                if 'bubble' in spawn:
                    _bool(spawn['bubble'])
                if disabled:
                    continue
                ident = card.get('id', card.get('card_id', card.get('key', '?')))
                if type(ident) not in (int, str):
                    raise DescriptionError('invalid card identity')
                if type(ident) is str:
                    _text(ident)
                source = ('you' if from_player else 'enemy')
                source += (':part' + str(explicit) if explicit is not None else ':active bay')
                if offset:
                    source += ('+' if offset > 0 else '') + str(offset)
                if multiple:
                    source += ',single expanded volley bay'
                elif from_player:
                    source += ',bay expansion possible'
                if not native:
                    source += ',custom spawn'
                active.append(f'#{ident}/{index} {kind} from {source}')
        except (DescriptionError, TypeError, ValueError):
            errors = True
    return active, errors


# The ordinary collision rule does not predict queued destruction effects.
# Only use already matched, rendered, native drone descriptors. No names or
# assumptions about what an unseen card, effect or object will do.
_DRONES = frozenset(('AttackDrone', 'ShieldDrone', 'EnergyDrone', 'CrystalDrone',
                     'DualDrone', 'JupiterDrone', 'IndestructibleDrone', 'SevenDrone'))


def _collision_outcome(incoming, resident):
    """Native 1.2.9 ASpawn.GetCollisionOutcome, in its original priority order."""
    if incoming['kind'] == 'IndestructibleDrone':
        result = 'incoming survives, occupant destroyed'
    elif resident['invincible']:
        result = 'occupant survives, incoming destroyed'
    elif incoming['bubble'] == resident['bubble']:
        result = 'both destroyed, even on the same side'
    elif incoming['bubble']:
        result = 'incoming survives, occupant destroyed'
    else:
        result = 'occupant survives, incoming destroyed'
    if incoming['bubble'] or resident['bubble']:
        result += ' · bubbles pop'
    return result


def _drone_launches(card, origin, bay):
    # A move, swap, earlier non-spawn action, conditional cost or another
    # launch into the same slot can invalidate a simple lane comparison.
    if (card.get('effects_source') != 'rendered' or card.get('effects_complete') is not True
            or 'effects_error' in card or 'owner_missing' in card or card.get('catches')):
        return {}
    effects = _list(card.get('effects'), 64)
    spawns = _list(card.get('spawns'), 64)
    if len(effects) != len(spawns):
        return {}
    positions = {}
    for index, (effect, spawn) in enumerate(zip(effects, spawns)):
        # Types/fields validated by _spawns. Do not conflate absent flags
        # with evidence of an unprotected drone.
        kind = spawn['kind']
        if (spawn['index'] != index or not spawn['native_kind'] or not spawn['from_player']
                or spawn['disabled'] or spawn['multi_bay_volley'] or kind not in _DRONES
                or type(spawn.get('bubble')) is not bool or 'from_x' not in spawn):
            return {}
        label = 'spawn ' + kind
        if kind == 'AttackDrone':
            if _bool(spawn.get('upgraded')):
                label += ' upgraded'
        elif 'upgraded' in spawn:
            return {}
        if spawn['bubble']:
            label += ' bubble'
        offset = spawn['offset']
        if offset:
            label += ' offset' + ('R' if offset > 0 else 'L') + str(abs(offset))
        x = bay
        if spawn['from_x'] is not None:
            x = origin + spawn['from_x']
            label += ' fromPart' + str(spawn['from_x'])
        if effect not in (label, label+' iconDirection=up', label+' iconDirection=down'):
            return {}
        x += offset  # The rendered offset already includes any flip.
        if x in positions:
            return {}
        positions[x] = spawn
    return positions


def _collisions(player, ports, drones, board, hand):
    """Describe an occupied destination now, never choose or execute a card."""
    try:
        if not player or len(ports) != 1 or not drones:
            return []
        origin = _int(player.get('x'))
        parts = _list(player.get('parts'), 256)
        # Compare the launch metadata with the actual active parts. Multiple
        # bays can expand one action into a volley and change bubble assignment.
        active = [part['x'] for part in parts
                  if part['t'] == 'missiles' and not _bool(part.get('off', False))]
        if (active != ports or any(_int(p['x']) != origin+i for i,p in enumerate(parts))):
            return []
        residents = {v['x']: v for v in drones if v['known'] and v['k'] in _DRONES
                     and type(v.get('invincible')) is bool
                     and type(board[v['x']].get('bubble', False)) is bool
                     and type(board[v['x']].get('up', False)) is bool
                     and (v['k'] == 'AttackDrone' or 'up' not in board[v['x']])}
        if not residents:
            return []
        ids = [c.get('id') for c in hand if type(c) is dict]
        groups = {}
        for card in hand:
            if type(card) is not dict or not card.get('spawns'):
                continue
            ident = card.get('id')
            if type(ident) is not int or not 0 <= ident <= 0x7fffffff or ids.count(ident) != 1:
                continue
            for x, spawn in _drone_launches(card, origin, ports[0]).items():
                if x not in residents:
                    continue
                old = residents[x]
                incoming = spawn['kind'] + ('+' if spawn.get('upgraded') else '')
                existing = old['k'] + ('+' if board[x].get('up') else '')
                if spawn['bubble']:
                    incoming += '[bubble]'
                if old['bubble']:
                    existing += '[bubble]'
                text = f'{incoming} → x{x} occupied by {existing} · ' + _collision_outcome(spawn, old)
                groups.setdefault(text, []).append('#' + str(ident))
                if len(groups) > 12:
                    return ['COLLISION details unavailable (display budget)']
        return ['COLLISION if unchanged · ' + ', '.join(names) + ' ' + text
                for text, names in groups.items()]
    except (DescriptionError, TypeError, ValueError, KeyError, AttributeError):
        return []  # Keep the existing deployment descriptions independent.


def _render_drone_deploy(info, midrow, hand, player=None):
    """Return bounded descriptive lines; malformed optional data stays optional."""
    if info is None:
        return []
    try:
        _object(info, {'source', 'scope', 'launch_ports', 'drones', 'unavailable', 'truncated'})
        if info.get('unavailable'):
            raise DescriptionError('producer descriptions unavailable')
        if info.get('source') != 'native_rules_current_geometry':
            raise DescriptionError('unsupported source')
        if 'scope' in info:
            _text(info['scope'], 256)
        rows = _list(midrow, 1024)
        if any(type(row) is not dict or type(row.get('x')) is not int for row in rows):
            raise DescriptionError('invalid board')
        board = {row['x']: row for row in rows}
        if len(board) != len(rows):
            raise DescriptionError('ambiguous columns')
        drones = _list(info.get('drones'))
        if len({row.get('x') for row in drones if type(row) is dict}) != len(drones):
            raise DescriptionError('ambiguous descriptions')
        descriptions = _descriptions(drones, board)
        lines = []
        if descriptions:
            heading = 'DRONES NOW' if all('Drone' in row['k'] for row in drones) else 'MIDROW EFFECTS NOW'
            lines.append(heading + ' (current geometry; base effects, not phase outcomes): ' + '; '.join(descriptions))
        active, errors = _spawns(hand)
        if active:
            ports = _object(info.get('launch_ports'), {'you', 'enemy'})
            port_labels = []
            for side in ('you', 'enemy'):
                xs = _list(ports.get(side), 256)
                if len(set(_int(x) for x in xs)) != len(xs):
                    raise DescriptionError('duplicate launch ports')
                # Ports() exports active PType.missiles only. A cannon
                # can still have a launch intent (e.g. WideCruiserAlt).
                absent = 'none' if side == 'you' else 'none (other parts can launch, see intents)'
                port_labels.append(side + ' ' + (', '.join(
                    f'x{x} [' + (_occupant(board[x]) if x in board else 'clear') + ']'
                    for x in xs) or absent))
            lines.append('DEPLOY LANES NOW: active missile bays — ' + '; '.join(port_labels) +
                         ' | rendered spawns: ' + '; '.join(active) +
                         ' (current context; earlier actions can change launch positions)')
        if errors:
            lines.append('DEPLOY details unavailable (malformed optional metadata)')
        if info.get('truncated'):
            lines.append('MIDROW/DEPLOY descriptions incomplete (bounded metadata)')
        if sum(map(len, lines)) > 8192:
            return ['MIDROW/DEPLOY descriptions unavailable (display budget)']
        if active and not errors and info.get('truncated', False) is False:
            cues = _collisions(player, ports['you'], drones, board, hand)
            if sum(map(len, cues)) <= min(2048, 8192 - sum(map(len, lines))):
                lines.extend(cues)
        return lines
    except (DescriptionError, TypeError, ValueError, KeyError):
        return ['MIDROW/DEPLOY descriptions unavailable (optional metadata)']


def _render_catches(info, midrow, hand):
    """Describe each captured native player Catch against this board only.

    An explicit world_x has already been resolved by the native producer.
    Otherwise native Catch uses the FIRST active player bay; unlike ASpawn it
    does not expand across bays and ignores its inherited offset field.
    """
    active, errors = [], False
    try:
        cards = _list(hand or [], 512)
    except DescriptionError:
        return ['CATCH details unavailable (malformed optional metadata)']
    for card in cards:
        if type(card) is not dict or 'catches' not in card:
            continue
        try:
            ident = card.get('id', card.get('card_id', card.get('key', '?')))
            if type(ident) not in (int, str):
                raise DescriptionError('invalid card identity')
            if type(ident) is str:
                _text(ident)
            catches, indices, captured = _list(card['catches'], 64), set(), []
            for catch in catches:
                _object(catch, {'index', 'from_player', 'world_x', 'disabled'})
                index = _int(catch.get('index'))
                if index < 0 or index in indices:
                    raise DescriptionError('invalid or duplicate action index')
                indices.add(index)
                if _bool(catch.get('from_player')) is not True or 'world_x' not in catch:
                    raise DescriptionError('unsupported Catch source')
                world_x = catch['world_x']
                if world_x is not None:
                    _int(world_x)
                disabled = _bool(catch.get('disabled'))
                if not disabled:
                    captured.append((index, world_x))
            if not captured:
                continue
            rows = _list(midrow, 1024)
            if any(type(row) is not dict or type(row.get('x')) is not int for row in rows):
                raise DescriptionError('invalid board')
            board = {row['x']: row for row in rows}
            if len(board) != len(rows):
                raise DescriptionError('ambiguous board columns')
            ports = None
            if any(world_x is None for _, world_x in captured):
                if (type(info) is not dict or info.get('unavailable')
                        or info.get('source') != 'native_rules_current_geometry'):
                    raise DescriptionError('current player bays unavailable')
                launch = _object(info.get('launch_ports'), {'you', 'enemy'})
                ports = _list(launch.get('you'), 256)
                if len({_int(x) for x in ports}) != len(ports):
                    raise DescriptionError('ambiguous player bays')
            current = []
            for index, world_x in captured:
                if world_x is None:
                    if not ports:
                        current.append(f'#{ident}/{index} first port: no active port -> no object (empty play allowed)')
                        continue
                    world_x, source = ports[0], 'first port '
                else:
                    source = 'world '
                target = _occupant(board[world_x]) if world_x in board else 'empty (play allowed)'
                current.append(f'#{ident}/{index} {source}x{world_x} -> {target}')
            active.extend(current)
        except (DescriptionError, TypeError, ValueError, KeyError):
            errors = True
    lines = []
    if active:
        lines.append('CATCH NOW: ' + '; '.join(active) +
                     ' (current context; earlier actions/later Catch B geometry not forecast; removal is not destruction)')
    if errors:
        lines.append('CATCH details unavailable (malformed optional metadata)')
    if sum(map(len, lines)) > 8192:
        return ['CATCH details unavailable (display budget)']
    return lines


def render_midrow_info(info, midrow, hand, player=None):
    """Keep independent optional Catch and drone/deploy failures visible."""
    return _render_catches(info, midrow, hand) + _render_drone_deploy(info, midrow, hand, player)
