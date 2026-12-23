"""The same visible cannon lanes, compared at three hull positions."""
from copy import deepcopy
import unittest

from combat_assist import render_combat_assist
from test_gemini_assist import board as gemini_board


def board():
    # A five-part ship and the six visible cannons in a Crystal Boss volley.
    ship = dict(x=7, hull=9, shield=1, tempShield=0, evade=1, status={},
                parts=[dict(x=i, t=k) for i, k in enumerate(
                    ('wing', 'missiles', 'cannon', 'cockpit', 'wing'), 7)])
    enemy = dict(x=4, parts=[dict(x=x, t='wing') for x in range(4, 16)])
    for x, dmg in ((7, 1), (8, 3), (11, 1), (12, 3), (13, 1), (15, 1)):
        hit = ship['parts'][x - 7]['t'] if x <= 11 else 'miss'
        enemy['parts'][x - 4].update(t='cannon', i=dict(tx=x, k='attack', hit=hit, dmg=dmg))
    return dict(phase='player_turn', isPlayerTurn=True, player=ship, enemy=enemy,
                midrow=[], hand=[], _move_limits=(None, None))


class EvadeAssist(unittest.TestCase):
    def setUp(self):
        self.data = board()
        self.me = self.data['player']
        self.source = self.data['enemy']['parts'][4]
        self.shot = self.source['i']

    def show(self):
        before = deepcopy(self.data)
        text = render_combat_assist(self.data)
        self.assertEqual(before, self.data)
        return text

    def test_crystal_boss_evade_changes_which_parts_are_in_the_lanes(self):
        text = self.show()
        self.assertIn('INCOMING cannons now · 5 before shields · 0 temp + 1 shield · hull 9', text)
        self.assertIn('Evade 1 (cost 1, fixed cannon lanes) · L1 x6..10 → 4 dmg / R1 x8..12 → 7 dmg', text)
        self.assertIn('x8 → your missile bay, damage 3', text)
        self.assertIn('x12 outside ship', text)
        self.assertLess(text.index('7 dmg'), text.index('Per hit'))
        # An actual refreshed board must recompute without sticking to the preview.
        self.me.update(x=8, evade=0)
        for part in self.me['parts']:
            part['x'] += 1
        for p in self.data['enemy']['parts']:
            if 'i' in p:
                i = p['x'] - 8
                p['i']['hit'] = self.me['parts'][i]['t'] if 0 <= i < 5 else 'miss'
        self.assertIn('7 before shields · 0 temp + 1 shield · hull 9 · Evade 0', self.show())
        self.assertNotIn('cost 1', self.show())

    def test_multi_shot_and_visible_traits_apply_per_hit(self):
        self.me.update(shield=4, tempShield=2)
        self.me['parts'][1]['m'] = 'weak'
        self.shot.update(hits=3, dmg=2)
        self.source.update(t='empty')
        self.data['enemy']['status'] = dict(overdrive=9)
        text = self.show()
        self.assertIn('11 before shields · 2 temp + 4 shield', text)
        self.assertIn('attack from empty column', text)
        self.assertIn('L1 x6..10 → 8 dmg', text)
        self.assertIn('R1 x8..12 → 10 dmg', text)
        self.me['parts'][1]['m'] = 'brittle'
        self.assertIn('14 before shields', self.show())
        self.me['parts'][1]['invincible'] = True
        self.assertIn('2 before shields', self.show())

    def test_a_gap_or_a_miss_can_receive_an_attack_after_moving(self):
        self.me['parts'][1]['t'] = 'empty'
        self.shot['hit'] = 'miss'
        self.assertIn('2 before shields', self.show())
        self.assertIn('R1 x8..12 → 7 dmg', self.show())
        self.me['parts'][1]['t'] = 'missiles'
        self.assertIn('target uncertain', self.show())
        self.assertIn('R1 x8..12 → ? dmg', self.show())

    def test_uncertain_contact_does_not_contribute_a_fake_zero_or_partial_total(self):
        for change in [dict(dmgRaw=True), dict(blk='Missile'), dict(hit='wing'), dict(dmg=-1)]:
            with self.subTest(change=change):
                self.source['i'] = dict(self.shot, **change)
                text = self.show()
                self.assertIn('now · ? before shields', text)
                self.assertIn('R1 x8..12 → ? dmg', text)
                self.assertIn('x7 → your wing, damage 1', text)
        self.source['i'] = self.shot
        self.source['off'] = True
        self.assertIn('now · ? before shields', self.show())
        self.source.pop('off')
        self.shot['tx'] = 7
        self.shot['hit'] = 'wing'
        self.assertIn('now · ? before shields', self.show())

    def test_reactive_defenses_and_midrow(self):
        for key in ('autododgeLeft', 'autododgeRight', 'perfectShield'):
            self.me['status'] = {key: 1}
            self.assertIn('now · ? before shields', self.show())
        self.me['status'] = {}
        self.shot.update(blk='Missile')
        self.data['midrow'] = [dict(x=8, k='Missile')]
        self.assertIn('Missile in path', self.show())
        self.assertIn('now · ? before shields', self.show())

    def test_receiving_trait_can_make_only_one_position_uncertain(self):
        self.me['parts'][1]['m'] = 'armor'
        self.assertIn('now · ? before shields', self.show())
        self.assertIn('3−1=2 if nonpiercing', self.show())
        self.assertIn('R1 x8..12 → 7 dmg', self.show())
        self.me['parts'][1].update(m='none', stun='breakable')
        self.shot['hits'] = 2
        self.assertIn('now · ? before shields', self.show())
        self.assertIn('R1 x8..12 → 10 dmg', self.show())

    def test_hermes_and_walls_keep_requested_distance_separate_from_landing(self):
        self.me['status'] = {'hermes': 1}
        self.data['_move_limits'] = (7, 12)
        text = self.show()
        self.assertIn('L2 x7..11 → 5 dmg (wall)', text)
        self.assertIn('R2 x8..12 → 7 dmg (wall)', text)
        self.assertIn('cannon x10', text)
        self.assertNotIn('x9..13', text)

    def test_blocked_stalled_zero_and_unverified_movement(self):
        self.me['status'] = dict(engineStall=1, lockdown=1)
        self.data['hand'] = [dict(key='TrashAnchor')]
        self.assertIn('Evade blocked by Anchor (no spend)', self.show())
        self.data['hand'].clear()
        self.assertIn('Evade blocked by Lockdown (no spend)', self.show())
        self.me['status'].pop('lockdown')
        self.assertIn('spends 1 Evade and 1 Engine Stall', self.show())
        self.me['status'].clear()
        for limits in (None, (8, 11), (7, 10), (True, None)):
            self.data['_move_limits'] = limits
            self.assertNotIn('cost 1', self.show())
            self.assertIn('now · 5 before shields', self.show())

    def test_no_attacks_no_implied_safe_turn(self):
        for source in self.data['enemy']['parts']:
            source['i'] = dict(k='launch')
        self.assertNotIn('INCOMING', self.show())
        self.assertIn('L1 → ship x6..10', self.show())
        self.assertNotIn('0 dmg', self.show())
        self.data['isPlayerTurn'] = False
        self.assertEqual(self.show(), '')

    def test_busy_boards_keep_the_previous_guide_when_optional_detail_wont_fit(self):
        for gemini in (False, True):
            data = gemini_board() if gemini else board()
            data['_move_limits'] = (None, None)
            data['player'].update(hull=15, shield=3, tempShield=int(gemini), evade=int(gemini))
            parts = {p['x']: p['t'] for p in data['player']['parts']}
            xs = range(5, 58) if gemini else range(4, 73)
            rows = []
            for x in xs:
                intent = dict(k='attack', tx=x, hit=parts.get(x, 'miss'), dmg=2)
                if not gemini and x < 9:
                    intent['hits'] = 2
                rows.append(dict(x=x, t='cannon', i=intent))
            data['enemy'].update(x=xs.start, parts=rows)
            text = render_combat_assist(data)
            self.assertIn('AIM now', text)
            self.assertIn('INCOMING cannons now', text)
            self.assertIn(f'x{xs.stop - 1} outside ship', text)
            if gemini:
                self.assertIn('NEXT swap', text)
                self.assertIn('fixed cannon lanes', text)
            self.assertLessEqual(len(text), 3073)

    def test_long_hermes_preview_keeps_all_active_aims(self):
        self.me['status']['hermes'] = 1
        for part in self.me['parts']:
            part['t'] = 'cannon'
        self.data['enemy']['parts'] = [
            dict(x=x, t='missiles', m='brittle', stun='unstunnable') for x in range(4, 28)]
        text = self.show()
        self.assertIn('Evade L2', text)
        self.assertIn('R2 → ship', text)
        self.assertEqual(text.count('enemy missile bay'), 15)
