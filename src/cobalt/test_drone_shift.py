"""Offline shift geometry, independent of the live game and input driver."""
from copy import deepcopy
import unittest

from combat_assist import render_combat_assist


def board():
    def ship(x, kinds):
        return dict(x=x, status={}, parts=[dict(x=x+i, t=t) for i, t in enumerate(kinds.split())])
    return dict(phase='player_turn', isPlayerTurn=True, hand=[], _move_limits=(None, None),
                player=dict(ship(5,'wing missiles cannon cockpit wing'), droneShift=1),
                enemy=ship(8,'wing cockpit cannon missiles wing'), midrow=[],
                midrow_info=dict(source='native_rules_current_geometry', drones=[]))


def add(d, x, kind='AttackDrone', toward=False):
    def target(player):
        parts = d['player' if player else 'enemy']['parts']
        t = next((p['t'] for p in parts if p['x']==x), 'miss')
        return dict(x=x, side='you' if player else 'enemy', part='miss' if t=='empty' else t)
    item = dict(k=kind, x=x, toPlayer=toward, friendly=False, hit=target(toward)['part'])
    d['midrow'].append(item)
    if kind in ('Asteroid','Missile'):
        return item, None
    proof = dict(k=kind, x=x, known=True, key=kind, bubble=False, targets=[])
    d['midrow_info']['drones'].append(proof)
    if kind=='FootballGoal':
        item['isPlayerGoal']=True
        proof.update(behavior='football_goal', immovable=True, invincible=True, is_player_goal=True)
    elif kind=='SpaceMine':
        item['bigMine']=True
        proof.update(behavior='damage_destroyer_on_destroy', key='SpaceMineBig', base_damage=3)
    elif kind=='DualDrone':
        proof.update(behavior='dual_attack_each_turn', base_damage=1, targets=[target(False),target(True)])
    elif kind=='ShieldDrone':
        proof.update(behavior='shield_beam_each_turn', base_damage=0, amount=1, targets=[target(toward)])
    elif kind=='JupiterDrone':
        proof.update(behavior='copies_player_attack', targets=[target(toward)])
    else:
        proof.update(behavior='attack_each_turn', base_damage=1, targets=[target(toward)])
    return item, proof


class Shift(unittest.TestCase):
    def show(self, d):
        original = deepcopy(d)
        text = render_combat_assist(d)
        self.assertEqual(d, original)
        return text

    def test_artemis_after_clearing_cannon_the_ship_can_still_miss(self):
        d = board()
        add(d,7)
        add(d,9)
        text = self.show(d)
        self.assertIn('AIM now · your cannon x7 → midrow AttackDrone', text)
        self.assertIn('DRONE SHIFT 1 (cost 1)', text)
        self.assertIn('Q left · cannon x7 → outside enemy ship · AttackDrone x7→6 miss enemy', text)
        self.assertIn('E right · cannon x7 → outside enemy ship · AttackDrone x7→8 enemy wing · AttackDrone x9→10 enemy cannon', text)

    def test_adjacent_move_together_and_do_not_hit_another_midrow(self):
        d = board()
        add(d,6)
        add(d,7)
        add(d,8,'Asteroid')
        self.assertIn('Q left · cannon x7 → midrow Asteroid', self.show(d))
        self.assertIn('E right · cannon x7 → midrow AttackDrone', self.show(d))
        d['enemy']['parts'][0]['t']='empty'
        self.assertIn('AttackDrone x7→8 miss enemy', self.show(d))

    def test_targets_follow_direction_including_dual_and_conditional(self):
        d = board()
        add(d,6,'ShieldDrone',True)
        add(d,7,'DualDrone')
        add(d,9,'JupiterDrone')
        t = self.show(d)
        self.assertIn('ShieldDrone x6→7 your cannon',t)
        self.assertIn('DualDrone x7→8 enemy wing & your cockpit',t)
        self.assertIn('JupiterDrone x9→10 if triggered, enemy cannon',t)

    def test_upgraded_drone_and_inactive_gun(self):
        d = board()
        item, proof = add(d,7)
        item['up']=True
        proof.update(key='AttackDrone+',base_damage=2)
        d['player']['parts'][1]['t']='cannon'
        d['player']['parts'][1]['off']=True
        t = self.show(d)
        self.assertIn('AttackDrone+ x7→8 enemy wing',t)
        self.assertNotIn('cannon x6',t)
        d['player']['parts'][1]['off']=False
        self.assertIn('E right · cannons x6 → outside enemy ship · x7 → outside enemy ship',self.show(d))

    def test_private_or_stale_evidence_never_removes_existing_aim(self):
        for alter in (lambda d,p:p.update(known=False), lambda d,p:p.update(targets=[]),
                      lambda d,p:p['targets'][0].update(part='cannon'),
                      lambda d,p:p['targets'][0].update(side='you'),
                      lambda d,p:p.update(key='AttackDrone+'),
                      lambda d,p:d['midrow'][0].update(hit='cannon'),
                      lambda d,p:d['midrow'][0].pop('friendly'),
                      lambda d,p:d['midrow_info'].update(truncated=True),
                      lambda d,p:d.pop('midrow_info'), lambda d,p:d.pop('_move_limits')):
            d = board()
            _,p = add(d,7)
            alter(d,p)
            self.assertEqual(self.show(d),'AIM now · your cannon x7 → midrow AttackDrone')

    def test_walls_do_not_clamp_and_goal_stays_fixed(self):
        d = board()
        add(d,6,'FootballGoal')
        self.assertNotIn('DRONE SHIFT', self.show(d))
        add(d,7)
        add(d,9,'Missile',True)
        d['_move_limits']=(None,9)
        text = self.show(d)
        self.assertIn('Q left · goal contact x6, outcome uncertain',text)
        self.assertIn('E right · wall contact x10, outcome uncertain',text)
        self.assertNotIn('x7→6',text)
        d['_move_limits']=(None,None)
        self.assertIn('E right · cannon x7 → outside enemy ship',self.show(d))

    def test_mine_identity_and_missile_position_without_stale_impact(self):
        d = board()
        add(d,6,'SpaceMine')
        add(d,8,'Missile',True)[0].update(seeking=True,impactX=42)
        text = self.show(d)
        self.assertIn('E right · cannon x7 → midrow SpaceMineBig',text)
        self.assertIn('Q left · cannon x7 → midrow Missile',text)
        self.assertIn('Missile at x9',text)
        self.assertNotIn('42',text)
        shifted = board()
        add(shifted,7,'SpaceMine')
        self.assertIn('AIM now · your cannon x7 → midrow SpaceMineBig',self.show(shifted))

    def test_silent_without_a_verified_shift(self):
        d = board()
        self.assertNotIn('DRONE SHIFT',self.show(d))
        add(d,7)
        for n in (True, None, 0, -1, '1'):
            d['player']['droneShift']=n
            self.assertNotIn('DRONE SHIFT',self.show(d))
        d['player']['droneShift']=1
        add(d,5,'Unsupported')
        self.assertNotIn('DRONE SHIFT',self.show(d))
        d['isPlayerTurn']=False
        self.assertEqual(self.show(d),'')

    def test_dense_field_is_bounded_and_both_directions_survive(self):
        d = board()
        for x in range(-8,16):
            add(d,x)
        t = self.show(d)
        self.assertIn('details omitted',t)
        self.assertIn('Q left',t)
        self.assertIn('E right',t)
        self.assertLessEqual(len(t[t.index('DRONE SHIFT'):]),640)
