"""Optional lane and boss repair cues for a validated combat observation.

Use only public part labels and the current intent path. An evade balance does
not certify a move, and the exporter has no per-intent piercing observation.
"""
from __future__ import annotations

import re

from combat_state import _renderer_module, radio_control_cue


def _columns(rows):
    if type(rows) is not list:
        raise ValueError
    result = {}
    for row in rows:
        x = row['x']
        if type(x) is not int or x in result:
            raise ValueError
        result[x] = row
    return result


def _name(value):
    return (type(value) is str and len(value) <= 32 and value.isascii()
            and value.isidentifier() and value not in ('unknown', 'miss'))


def _target(ship, parts, x, *, enemy=False):
    """Return the expected producer hit and the public label at this x."""
    part = parts.get(x)
    if part is None:
        # Projection emits every part, including gaps. A missing interior row
        # or an unanchored layout cannot establish either a gap or an edge.
        origin = ship.get('x')
        if type(origin) is int and all(col == origin + i for i, col in enumerate(parts)):
            return 'miss', 'outside enemy ship' if enemy else 'outside ship'
        return None, 'target uncertain'
    if part['t'] == 'empty':
        return 'miss', 'empty enemy column' if enemy else 'empty'
    if not _name(part['t']):
        return None, 'target uncertain'
    if not part.get('invincible') and part.get('m', 'none') not in ('none', 'armor', 'weak', 'brittle'):
        label = part['t'] + ' (trait unknown)'
    else:
        # Use the same trait visibility and precedence as the parts row.
        label = _renderer_module()._parts({'parts': [part]}).partition(':')[2]
    if part['t'] == 'missiles' and label.startswith('missiles'):
        label = 'missile bay' + label[len('missiles'):]
    return part['t'], ('enemy ' if enemy else '→ your ') + label


def _strength(intent, part):
    # Return the per-hit label and a definite nominal value, if known. dmg
    # already includes bonuses. Count volley shots only in the subtotal.
    dmg = intent.get('dmg')
    if type(dmg) is not int or dmg < 0:
        return 'strength unknown', None
    if intent.get('dmgRaw'):
        return f'base {dmg}, strength unknown', None
    trait = part.get('m', 'none')
    if trait == 'none':
        return str(dmg), dmg
    if dmg > 0:
        if trait == 'weak':
            return f'{dmg}+1={dmg+1}', dmg + 1
        if trait == 'brittle':
            return f'{dmg}×2={dmg*2}', dmg * 2
        if trait == 'armor':
            # The exporter cannot certify piercing. Keep the conditional
            # arithmetic in the lane but never put it in a definite total.
            return f'{dmg}−1={dmg-1} if nonpiercing', None
    return 'adjustment unknown', None


def _incoming(source, intent, ship, parts, midrow, delta=0):
    """One fixed cannon lane against the current or translated ship."""
    x, hits = intent['tx'], intent.get('hits', 1)
    if type(x) is not int or type(hits) is not int or hits < 1:
        raise ValueError
    lane = f'x{x} ' + (f'({hits} shots) ' if hits > 1 else '')
    blocker = intent.get('blk')
    if x in midrow or 'blk' in intent:
        if x in midrow and _name(blocker) and blocker == midrow[x]['k']:
            return lane + blocker + ' in path, contact uncertain', None
        return lane + 'path uncertain', None
    current, label = _target(ship, parts, x)
    if current is None or current != intent.get('hit'):
        return lane + 'target uncertain', None
    # The producer's hit proof is for the original position only. Translating
    # the receiver never moves the source, shifts an object or changes aim.
    hit = current
    if delta:
        hit, label = _target(ship, parts, x - delta)
    if hit is None:
        return lane + 'target uncertain', None
    part = parts.get(x - delta)
    anchored = source['x'] == x and _name(source['t'])
    if hit == 'miss' or part.get('invincible'):
        return lane + label, 0 if anchored else None
    # An attack intent belongs to its source column even on an empty
    # part. Only the receiver's empty part establishes a gap in the path.
    if source['t'] == 'empty':
        label += ' (attack from empty column)'
        if source.get('off'):
            return lane + label + ' (marked off, contact uncertain)', None
    elif source.get('off'):
        return lane + label + ' (source inactive, contact uncertain)', None
    status = ship['status']
    if status.get('autododgeLeft', 0) > 0 or status.get('autododgeRight', 0) > 0:
        return lane + label + ' (autododge, contact uncertain)', None
    if status.get('perfectShield', 0) > 0:
        return lane + label + ' (perfectShield may block)', None
    if hits > 1 and part.get('stun') == 'breakable':
        return lane + label + ' (later contact uncertain)', None
    value, amount = _strength(intent, part)
    detail = lane + label + (', ' if 'unknown' in value else ', damage ') + value
    return detail, amount * hits if anchored and amount is not None else None


def _subtotal(lanes):
    """An unresolved lane cannot be silently counted as zero."""
    total = 0
    for _, damage in lanes:
        if damage is None:
            return '?'
        total += damage
    return str(total)


def _defense(ship):
    pools = [ship.get(k) for k in ('tempShield', 'shield', 'hull')]
    if any(type(n) is not int or n < 0 for n in pools):
        return ''
    empty = ' · Evade 0' if ship.get('evade') == 0 else ''
    return f' · {pools[0]} temp + {pools[1]} shield · hull {pools[2]}' + empty


def _hit_order(player, enemy):
    """Ordinary ship hits only. Never inspect hidden modifiers or simulate effects."""
    # Ship.NormalDamage applies ModifyDamageDueToParts before spending the
    # two pools. A part has one current damage modifier, even if the board
    # contains several. The exporter masks concealed and invincible traits.
    traits = {part.get('m') for ship in (player, enemy) for part in ship['parts']
              if part.get('t') != 'empty' and _name(part.get('t')) and not part.get('invincible')}
    labels = [label for name, label in (('weak', 'weak +1'), ('brittle', 'brittle ×2'),
                                        ('armor', 'armor −1 down to 0')) if name in traits]
    if not labels and not any(ship.get('tempShield', 0) > 0 and ship.get('shield', 0) > 0
                              for ship in (player, enemy)):
        return ''
    modifier = 'struck part (' + ' or '.join(labels) + ') → ' if labels else ''
    bypass = 'armor and ' if 'armor' in traits else ''
    return (f'HIT ORDER · Ordinary hit on either ship · {modifier}Temp Shield → Shield → hull. '
            f'Piercing skips {bypass}both shields.')


def _lane(enemy, other, midrow, x):
    if x in midrow:
        kind = midrow[x]['k']
        if kind == 'SpaceMine' and midrow[x].get('bigMine') is True:
            kind = 'SpaceMineBig'
        target = 'midrow ' + (kind if _name(kind) else 'object')
    else:
        target = _target(enemy, other, x, enemy=True)[1]
    return f'x{x} → {target}'


# Vanilla 1.2.9 Combat.DoDroneShift queues one ADroneMove for the whole
# midrow. Only FootballGoal overrides StuffBase.Immovable. An invincible
# object is not necessarily fixed. Never run a callback to find out.
_RAYS = {'AttackDrone', 'CrystalDrone', 'ShieldDrone', 'EnergyDrone', 'JupiterDrone'}
_SHIFT_KINDS = _RAYS | {'DualDrone', 'Asteroid', 'Missile', 'Geode', 'Football',
                        'FootballGoal', 'IndestructibleDrone', 'SevenDrone', 'SpaceMine', 'RepairKit'}


def _drone_shift(data, you, other, midrow):
    """Compare Q/E on this board only, before any hit, trigger or phase."""
    player, enemy = data['player'], data['enemy']
    stock, limits = player.get('droneShift'), data.get('_move_limits')
    if (type(stock) is not int or stock <= 0 or not midrow or limits is None
            or data.get('isPlayerTurn') is not True):
        return ''
    for ship, parts in ((player, you), (enemy, other)):
        origin = ship.get('x')
        if type(origin) is not int or any(x != origin + i for i, x in enumerate(parts)):
            return ''
    left, right = limits
    if (left is not None and (type(left) is not int or left > min(you))
            or right is not None and (type(right) is not int or right < max(you))):
        return ''
    info = data.get('midrow_info')
    if (type(info) is not dict or info.get('source') != 'native_rules_current_geometry'
            or info.get('truncated') or info.get('unavailable')):
        return ''
    # The exporter omits ordinary rocks and missiles from the descriptions.
    # Its boolean friendly flag exists only for native assembly types.
    proofs = _columns(info.get('drones'))
    if set(proofs) != {x for x, item in midrow.items() if item['k'] not in ('Missile', 'Asteroid')}:
        return ''
    fixed, moving = {}, {}
    tactics = _renderer_module()._tactical_module()
    for x, item in sorted(midrow.items()):
        kind = item['k']
        if (kind not in _SHIFT_KINDS or type(item.get('friendly')) is not bool
                or type(item.get('toPlayer')) is not bool):
            return ''
        if x in proofs:
            proof = proofs[x]
            if (proof.get('known') is not True or proof.get('k') != kind
                    or proof.get('immovable', False) is not (kind == 'FootballGoal')):
                return ''
            # Reuse the existing type, variant, ray and direction checks.
            # Validate the old targets here, before projecting new ones.
            tactics._drone(proof, midrow)
            for target in proof['targets']:
                ship, parts = (player, you) if target['side'] == 'you' else (enemy, other)
                if _target(ship, parts, x)[0] != target['part']:
                    return ''
        if kind in _RAYS:
            ship, parts = (player, you) if item['toPlayer'] else (enemy, other)
            current = _target(ship, parts, x)[0]
            if current is None or item.get('hit') != current:
                return ''
        (fixed if kind == 'FootballGoal' else moving)[x] = item
    if not moving:
        return ''
    guns = [x for x, p in you.items() if p['t'] == 'cannon' and not p.get('off')]

    def ray(x, toward_player):
        ship, parts = (player, you) if toward_player else (enemy, other)
        hit, label = _target(ship, parts, x, enemy=not toward_player)
        if hit == 'miss':
            return 'miss you' if toward_player else 'miss enemy'
        return label.removeprefix('→ ')

    def branch(key, delta):
        shifted = dict(fixed)
        effects, cargo = [], {}
        for x, item in moving.items():
            dest, kind = x + delta, item['k']
            if (left is not None and dest < left) or (right is not None and dest > right):
                return f'{key} · wall contact x{dest}, outcome uncertain', []
            if dest in fixed:
                return f'{key} · goal contact x{dest}, outcome uncertain', []
            # Simultaneous translation. Never reuse the old hit or impactX.
            if kind == 'SpaceMine' and item.get('bigMine'):
                kind = 'SpaceMineBig'
            shifted[dest] = {'k': kind}
            if kind in _RAYS or kind == 'DualDrone':
                name = kind + ('+' if kind == 'AttackDrone' and item.get('up') else '')
                target = (ray(dest, False) + ' & ' + ray(dest, True) if kind == 'DualDrone'
                          else ray(dest, item['toPlayer']))
                if kind == 'JupiterDrone':
                    target = 'if triggered, ' + target
                effects.append(f'{name} x{x}→{dest} {target}')
            else:
                # Positions only. In particular, a seeker's old impact column
                # says nothing about its aim after the layout changes.
                cargo.setdefault(kind, []).append(str(dest))
        for kind, destinations in cargo.items():
            if len(destinations) == 1:
                effects.append(f'{kind} at x{destinations[0]}')
            elif len(destinations) <= 8:
                effects.append(f'{kind} at x[{",".join(destinations)}]')
            else:
                effects.append(f'{len(destinations)} {kind} positions omitted')
        aim = ' · '.join(_lane(enemy, other, shifted, x) for x in guns)
        label = 'cannon' if len(guns) == 1 else 'cannons'
        return key + (f' · {label} ' + aim if aim else ''), effects

    options = [branch('Q left', -1), branch('E right', 1)]
    head = f'DRONE SHIFT {stock} (cost 1) · all movable midrow ±1 · ships stay · visible walls only'
    # Keep both choices together. Large fields still get the cannon comparison.
    if not guns and not any(rays for _, rays in options):
        return ''
    for count in range(min(4, max(len(rays) for _, rays in options)), -1, -1):
        rows = [head]
        for title, rays in options:
            shown = rays[:count]
            if len(rays) > count:
                shown.append(f'{len(rays)-count} details omitted')
            rows.append('  ' + ' · '.join([title, *shown]))
        preview = '\n'.join(rows)
        if len(preview) <= 640:
            return preview
    return ''


def _gemini_aim(data, you, other, midrow):
    """Compare one swap on this board. Never infer a side from left/right order."""
    view = data.get('_visible_gemini')
    columns = ('red_cannon', 'red_bay', 'blue_cannon', 'blue_bay')
    if (type(view) is not dict or set(view) != {*columns, 'red_active', 'booster'}
            or type(view['red_active']) is not bool or type(view['booster']) is not bool):
        return []
    rc, rb, bc, bb = xs = tuple(view[key] for key in columns)
    if (any(type(x) is not int or abs(x) > 2048 for x in xs) or len(set(xs)) != 4
            or {x for x, p in you.items() if p['t'] in ('cannon', 'missiles')} != set(xs)):
        return []
    red = view['red_active']
    for x, kind, inactive in ((rc, 'cannon', not red), (rb, 'missiles', not red),
                              (bc, 'cannon', red), (bb, 'missiles', red)):
        if you[x]['t'] != kind or you[x].get('off', False) is not inactive:
            return []

    # The identity, inventory and part rows must agree with the same scene.
    # Read keys rather than prose, which can be abbreviated or localized.
    rules = data.get('rules')
    if (type(rules) is not dict or rules.get('unavailable')
            or (rules.get('ship') or {}).get('key') != 'gemini'):
        return []
    artifacts = rules.get('artifacts')
    if type(artifacts) is not list or len(artifacts) > 96:
        return []
    keys = [item.get('key') for item in artifacts]
    if keys.count('GeminiCore') != 1 or keys.count('GeminiCoreBooster') != int(view['booster']):
        return []

    def pair(color, gun, bay):
        lane = _lane(data['enemy'], other, midrow, gun)
        port = 'clear'
        if bay in midrow:
            kind = midrow[bay].get('k')
            port = 'occupied by ' + (kind if _name(kind) else 'object')
        line = f'{color} cannon {lane} · bay x{bay} {port}'
        if view['booster']:
            line += ' · Booster ' + ('+1 damage' if color == 'RED' else '−1 damage, stun')
        return line

    now, after = pair('RED', rc, rb), pair('BLUE', bc, bb)
    if not red:
        now, after = after, now
    rule = 'GEMINI · Swaps after each card, even free cards. Evade moves without swapping.'
    if view['booster']:
        rule += ' Attack icons already include Booster.'
    lines = [rule, 'AIM now · ' + now, 'NEXT swap (same positions) · ' + after]
    if any(card.get('key') == 'AdminDeployCard' and not card.get('owner_missing')
           for card in data.get('hand', ())):
        lines.append('Admin Deploy swaps first. A successful free play swaps again.')
    return lines


def _first_move(card):
    # These are tokens emitted by RenderedCardEffects.Describe, never prose.
    # X=heat is a display hint. The following icon already includes signed
    # heat, flip state and any Hermes bonus, including the zero-heat case.
    if (card.get('effects_source') != 'rendered' or card.get('effects_complete') is not True
            or 'effects_error' in card or 'owner_missing' in card):
        return None
    effects = card.get('effects')
    if (type(effects) is not list or not 1 <= len(effects) <= 64
            or not all(type(effect) is str and 0 < len(effect) <= 1024 for effect in effects)):
        return None
    index = int(effects[0] == 'X=heat')
    if index >= len(effects):
        return None
    # Reject enemy movement, teleports, special RandomLeft, disabled,
    # conditional and shard-funded moves, and moves after other actions.
    match = re.fullmatch(r'move(L|R|Random)([0-9]{1,3})(?: \[xHint=[0-9]{1,3}\])?', effects[index])
    if match:
        return match[1], int(match[2]), index
    return None


def _move_label(card, index):
    """Keep the active rendered icons separate from the landing calculation."""
    name = card.get('name') or card.get('key')
    if type(name) is not str or not name.isprintable() or not name.strip():
        return None
    if len(name) > 48:
        name = name[:47] + '…'
    upgrade = card.get('up')
    if upgrade in ('A', 'B'):
        name += ' ' + upgrade
    elif upgrade not in (None, ''):
        return None

    # A face flag alone is not proof of a currently usable right-click.
    flip = card.get('_move_flip')
    face = card.get('flipped')
    if flip is True and type(face) is bool:
        detail = 'flip=flipped' if face else 'flip=base'
    elif flip is False:
        detail = 'fixed'
    else:
        detail = 'flip unverified'
        if type(face) is bool and (card.get('flippable') is True or card.get('floppable') is True):
            detail = ('flipped' if face else 'base') + ' · ' + detail

    # Repeat short, direct follow-up icons verbatim, including separate
    # attacks. A conditional, other face or special action is not a promise
    # that the current cannon will fire or that a shield will be gained.
    icons = []
    for effect in card['effects'][index + 1:]:
        if effect == 'flip divider (no action)':
            break
        if effect.startswith('disabled('):
            continue
        if len(icons) >= 3 or not re.fullmatch(
                r'attack[0-9]{1,4}(?: (?:piercing|beam|stun|weaken|brittle|armorize)){0,6}'
                r'(?: moveEnemy[LR][1-9][0-9]{0,3} \(on ship hit\))?'
                r'|(?:shield|tempShield|heat|evade|droneShift|draw|energy)[+-]?[0-9]{1,4}', effect):
            icons.append('other icons')
            break
        icons.append(effect)
    if icons:
        detail += ' · ' + ' > '.join(icons) + ' after move'
    return f'{name} [{detail}]'


def _movement(data, you, other, midrow, attacks):
    """Project one visible displacement only. Do not predict card resolution."""
    limits = data.get('_move_limits')
    if limits is None:
        return '', ''
    player, hand = data['player'], data['hand']
    origin, end = min(you), max(you)
    if (player.get('x') != origin or not 1 <= len(you) <= 256
            or list(you) != list(range(origin, end + 1)) or type(hand) is not list):
        return '', ''
    guns = [x for x, part in you.items() if part['t'] == 'cannon' and not part.get('off')]
    left, right = limits
    if (left is not None and (type(left) is not int or left > origin)
            or right is not None and (type(right) is not int or right < end)):
        return '', ''
    status = player['status']
    hermes, stall, lock = (status.get(k, 0) for k in ('hermes', 'engineStall', 'lockdown'))
    if any(type(v) is not int or v < 0 for v in (hermes, stall, lock)):
        return '', ''
    block = 'Anchor' if any(card['key'] == 'TrashAnchor' for card in hand) else 'Lockdown' if lock else ''

    def project(direction, magnitude, *, evade=False):
        step = direction + str(magnitude)
        if magnitude and (block or stall):
            return step + ' → stay (' + (block or 'spends 1 Engine Stall') + ')'
        delta = -magnitude if direction == 'L' else magnitude
        requested = delta
        if left is not None:
            delta = max(delta, left - origin)
        if right is not None:
            delta = min(delta, right - end)
        span = f'x{origin + delta}..{end + delta}'
        if evade and attacks:
            total = _subtotal(_incoming(p, p['i'], player, you, midrow, delta) for p in attacks)
            row = f'{step} {span} → {total} dmg'
        else:
            row = f'{step} → ship {span}'
        if delta != requested:
            row += ' (wall)'
        if guns and (not evade or not attacks or hermes or left is not None or right is not None):
            row += (' · cannon ' if len(guns) == 1 else ' · cannons ') + ' · '.join(
                _lane(data['enemy'], other, midrow, x + delta) for x in guns)
        return row

    ids = [card.get('id') for card in hand]
    moves = {}
    flip_available = False
    for card, ident in zip(hand, ids):
        move = _first_move(card)
        if move and type(ident) is int and ids.count(ident) == 1:
            direction, magnitude, index = move
            label = _move_label(card, index)
            if label is not None:
                # A shared destination is not enough to merge two choices.
                flip_available |= card.get('_move_flip') is True and type(card.get('flipped')) is bool
                group = (direction, magnitude, label, card.get('name'), tuple(card['effects']))
                moves.setdefault(group, []).append(f'#{ident}')
    rows = []
    for (direction, magnitude, label, _, _), names in moves.items():
        if direction == 'Random':
            value = 'random ' + ' / '.join(project(d, magnitude) for d in ('L', 'R'))
        else:
            value = project(direction, magnitude)
        rows.append('  ' + ', '.join(names) + ' ' + label + ' ' + value)
    evade = ''
    stock = player.get('evade')
    if type(stock) is int and stock > 0:
        if block:
            evade = f'Evade blocked by {block} (no spend)'
        elif stall:
            evade = 'Evade → stay (spends 1 Evade and 1 Engine Stall)'
        else:
            options = ' / '.join(project(d, 1 + hermes, evade=True) for d in ('L', 'R'))
            if attacks:
                evade = f'Evade {stock} (cost 1, fixed cannon lanes) · ' + options
            else:
                evade = f'Evade {options} (cost 1 of {stock})'
        if not attacks and evade and (block or stall or hermes or left is not None or right is not None):
            rows.append('  ' + evade)
            evade = ''
    if not rows:
        return evade, ''
    header = 'MOVE now · first move, current lanes before triggers'
    if flip_available:
        header += ' · flip via right-click'
    text = '\n'.join([header, *rows])
    if len(text) <= 1536:
        return evade, text
    # Never cut a random move between its two alternatives.
    notice = '\n  More moves omitted (display limit).'
    text = header
    for row in rows:
        if len(text) + 1 + len(row) + len(notice) <= 1536:
            text += '\n' + row
    return evade, text + notice


def _guide(aim, order, incoming, player, evade, movement):
    """Fit the original aim and per-hit guide before adding optional detail."""
    base = list(aim)
    if order:
        base.append(order)
    detail = []
    headers = ['']
    if incoming:
        head = f'INCOMING cannons now · {_subtotal(incoming)} before shields'
        headers = [head + _defense(player), head]
        detail = ['  Per hit · ' + ' · '.join(label for label, _ in incoming)]
    for header in headers:
        lines = base + ([header] if header else [])
        plain = '\n'.join(lines + detail)
        if len(plain) > 1536:
            continue
        if evade:
            if len(plain) + 1 + len(evade) <= 1536:
                plain = '\n'.join(lines + [evade] + detail)
            elif len(evade) + 1 + len(movement) <= 1536:
                # A busy board can still fit Evade in the movement allowance.
                movement = '\n'.join(filter(None, (evade, movement)))
        return '\n'.join(filter(None, (plain, movement)))
    return None


def render_boss_repair(data: dict | None) -> str:
    """Preview the ordinary nonfinal boss reward if the current hull holds."""
    if (type(data) is not dict or data.get('phase') != 'player_turn'
            or data.get('isPlayerTurn') is not True or any(str(k).startswith('err_') for k in data)):
        return ''
    fields = ('hull', 'hull_max', 'max_gain', 'plating', 'booster', 'nanofiber')
    reward = data.get('_visible_boss_repair')
    if (type(reward) is not dict or set(reward) != set(fields)
            or any(type(reward[k]) is not int for k in fields)):
        return ''
    hull, cap, gain, plating, booster, nano = (reward[k] for k in fields)
    ship, enemy = data.get('player'), data.get('enemy')
    if (type(ship) is not dict or type(enemy) is not dict
            or type(ship.get('hull')) is not int or ship['hull'] != hull
            or type(ship.get('hullMax')) is not int or ship['hullMax'] != cap
            or type(enemy.get('hull')) is not int or enemy['hull'] <= 0
            or not 0 < hull <= cap <= 1_000_000 or not 0 < gain <= 1_000_000
            or any(not 0 <= n <= 96 for n in (plating, booster, nano))):
        return ''
    # A rule is listed once per artifact key even if multiple copies are held.
    # Never parse a translated description or infer ownership from old text.
    rules = data.get('rules')
    artifacts = rules.get('artifacts') if type(rules) is dict else None
    if (type(artifacts) is not list or len(artifacts) > 96 or rules.get('unavailable')
            or any(type(row) is not dict or type(row.get('key')) is not str for row in artifacts)):
        return ''
    keys = {row['key'] for row in artifacts}
    counts = (('AdaptivePlating', plating), ('HealBooster', booster), ('NanofiberHull', nano))
    if any((name in keys) != bool(n) for name, n in counts):
        return ''

    # In 1.2.9 Nanofiber heals against the OLD cap. AHullMax then changes
    # the cap without healing. Each AHeal independently gets Heal Booster.
    # Native max_gain already accounts for difficulty and Adaptive Plating.
    first = nano * (1 + booster)
    new_cap = cap + gain
    repair = gain + new_cap // 2 + booster
    projected = min(new_cap, min(cap, hull + first) + repair)
    line = 'BOSS REWARD · '
    if first:
        line += f'Nanofiber Hull repairs up to {first} first. '
    line += f'+{gain} max hull, then repair up to {repair} hull. Win at {hull}/{cap} → {projected}/{new_cap}.'
    included = [name for name, n in (('Adaptive Plating', plating), ('Heal Booster', booster)) if n]
    if included:
        line += ' Includes ' + ' and '.join(included) + '.'
    return line


def _radio_control(data, midrow):
    """Remind the pilot of current objects without promising any impacts."""
    if not midrow or not any(card.get('key') == 'DroneTurnCard' and radio_control_cue(card)
                             for card in data.get('hand', ())):
        return ''
    missiles = sorted(x for x, obj in midrow.items()
                      if obj.get('k') == 'Missile' and obj.get('toPlayer') is True)
    notes = []
    if missiles:
        lanes = ', '.join(f'x{x}' for x in missiles[:6])
        if len(missiles) > 6:
            lanes += f' +{len(missiles)-6} more'
        notes.append(f'Activates incoming missiles (currently at {lanes}).')
    if any(obj.get('k') == 'JupiterDrone' and type(obj.get('friendly')) is bool
           for obj in midrow.values()):
        notes.append('Jupiter Drones only fire by copying attacks.')
    return 'RADIO CONTROL · ' + ' '.join(notes) if notes else ''


def _admin_deploy(data):
    """Project just Deploy's own removal from the visible circulating cards.

    Vanilla queues APlayOtherCard at hand position zero after the source
    leaves the hand. B opens a picker instead. Don't simulate the free
    card's actions, further Deploys, or triggers that can change the hand.
    """
    hand = data.get('hand')
    if type(hand) is not list or data.get('isPlayerTurn') is not True:
        return ''
    deploys = [c for c in hand if c.get('key') == 'AdminDeployCard']
    if not deploys:
        return ''
    ids = [c.get('id') for c in hand]
    if (any(type(i) is not int or not -(1 << 31) <= i < (1 << 31) for i in ids)
            or len(set(ids)) != len(ids)):
        return ''
    piles = data.get('piles') or {}
    counts = [piles.get(k) for k in ('draw', 'discard')]
    count = ''
    if (all(type(n) is int and 0 <= n <= 1_000_000 for n in counts)
            and not any(c.get('key') == 'TrashExhaustOthers' for c in hand)):
        total = len(hand) + sum(counts)
        count = f' · In circulation {total}→{total-1} from this alone (includes Deploy)'
    # Projection.Hand only sets both booleans after reading the card data.
    # Otherwise missing flags could just mean that the data lookup failed.
    def has_traits(card):
        return all(type(card.get(k)) is bool for k in ('flippable', 'floppable'))

    cues = []
    for source in deploys:
        up = source.get('up')
        if (up not in (None, 'A', 'B') or 'owner_missing' in source or not has_traits(source)
                or source.get('_visible_card_deck') != 'hacker'
                or source.get('effects_source') != 'rendered'
                or source.get('effects_error') != 'description_only'
                or source.get('effects_complete') is not False
                or 'effects' in source or source.get('desc_truncated')
                or not isinstance(source.get('desc'), str) or not source['desc'].strip()
                or not re.fullmatch(r'R?Y?T?B?', source.get('f', ''))):
            continue
        title = 'ADMIN DEPLOY' + (f' {up}' if up else '')
        if len(deploys) > 1:
            title += f" #{source['id']}"
        if len(hand) == 1:
            cue = 'No other card in hand to play.'
        elif up == 'B':
            cue = 'Choose a free play. B adds no exhaust. Other effects still apply.'
        else:
            target = hand[1] if hand[0] is source else hand[0]
            flags = target.get('f', '')
            if ('owner_missing' in target or not has_traits(target) or target.get('effects_source') != 'rendered'
                    or not target.get('_visible_card_deck') or not re.fullmatch(r'E?R?Y?I?U?T?S?B?', flags)
                    or target.get('up') not in (None, 'A', 'B')):
                continue
            name = target.get('name') or target.get('key')
            if not isinstance(name, str) or not name.isprintable() or not 1 <= len(name) <= 64:
                continue
            if target.get('up'):
                name += ' ' + target['up']
            effect = ('consumed (single use)' if 'S' in flags
                      else 'exhausted for this fight, out of reshuffles')
            cue = f"Leftmost other card now → {name} #{target['id']} · If played free, {effect}." + count
        cues.append(title + ' · ' + cue)
    return '\n'.join(cues)


def _fumes(hand):
    """Explain disposal once for the whole hand, without recommending a play."""
    copies = [c for c in hand if c.get('key') == 'TrashFumes']
    if not copies or not all(_renderer_module().is_exhaustible_fumes(c) for c in copies):
        return ''
    ids = [c.get('id') for c in hand]
    if any(ids.count(c['id']) != 1 for c in copies):
        return ''
    return (f'FUMES ×{len(copies)} · Play for 0 energy to exhaust a copy. '
            'Discarded copies can return on a reshuffle. Play triggers still apply.')


def render_combat_assist(data: dict | None) -> str:
    """Return the complete overlay for a single isolated observation."""
    return '\n'.join(filter(None, (prepare_combat_assist(data)[0], render_boss_repair(data))))


def prepare_combat_assist(data: dict | None, previous_order: str = '') -> tuple[str, str]:
    """Return the current guide and the exact reminder to remember on delivery."""
    if (type(data) is not dict or data.get('phase') != 'player_turn'
            or data.get('isPlayerTurn', True) is not True or any(str(k).startswith('err_') for k in data)):
        return '', ''
    try:
        player, enemy = data['player'], data['enemy']
        you, other = _columns(player['parts']), _columns(enemy['parts'])
        midrow = _columns(data['midrow'])
        if not you or not other:
            return '', ''
        aim = []
        for x, part in sorted(you.items()):
            if part['t'] != 'cannon' or part.get('off'):
                continue
            aim.append(_lane(enemy, other, midrow, x))
        attacks = [p for p in other.values() if p.get('i', {}).get('k') == 'attack']
        incoming = [_incoming(p, p['i'], player, you, midrow) for p in attacks]
        try:
            evade, movement = _movement(data, you, other, midrow, attacks)
        except (AttributeError, KeyError, TypeError, ValueError):
            evade = movement = ''
        lines = []
        if aim:
            guns = 'cannon' if len(aim) == 1 else 'cannons'
            lines.append('AIM now · your ' + guns + ' ' + ' · '.join(aim))
        order = _hit_order(player, enemy)
        reminder = order if order != previous_order else ''
        def with_optional_cues(guide):
            try:
                shift = _drone_shift(data, you, other, midrow)
                if shift and len(guide) + 1 + len(shift) <= 3073:
                    guide = '\n'.join(filter(None, (guide, shift)))
            except (AttributeError, ImportError, OSError, KeyError, TypeError, ValueError):
                pass
            try:
                radio = _radio_control(data, midrow)
                if radio and len(guide) + 1 + len(radio) <= 3073:
                    guide = '\n'.join(filter(None, (guide, radio)))
            except (AttributeError, KeyError, TypeError, ValueError):
                pass
            try:
                fumes = _fumes(data.get('hand', ()))
                if fumes and len(guide) + 1 + len(fumes) <= 3073:
                    guide = '\n'.join(filter(None, (guide, fumes)))
            except (AttributeError, KeyError, TypeError, ValueError):
                pass
            try:
                deploy = _admin_deploy(data)
                if deploy and len(guide) + 1 + len(deploy) <= 3073:
                    guide = '\n'.join(filter(None, (guide, deploy)))
            except (AttributeError, KeyError, TypeError, ValueError):
                pass
            return guide

        # Replace only the current aim line. Missing or inconsistent optional
        # data must never suppress ordinary aim, incoming damage or movement.
        if aim and data.get('_visible_gemini') is not None:
            try:
                pair = _gemini_aim(data, you, other, midrow)
                if pair:
                    text = _guide(pair, reminder, incoming, player, evade, movement)
                    if text is not None:
                        return with_optional_cues(text), order
            except (AttributeError, KeyError, TypeError, ValueError):
                pass
        text = _guide(lines, reminder, incoming, player, evade, movement)
        return (with_optional_cues(text), order) if text is not None else ('', '')
    except (AttributeError, KeyError, TypeError, ValueError):
        return '', ''
