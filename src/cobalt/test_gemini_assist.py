"""Synthetic Gemini positions. No game, client or desktop access."""
from copy import deepcopy
from itertools import permutations
import unittest

from combat_assist import prepare_combat_assist, render_combat_assist


def board(red=True, booster=False, origin=7, layout=('rb', 'rc', 'gap', 'bc', 'bb')):
    colors = {'r': 'red', 'b': 'blue'}
    ports = {'c': 'cannon', 'b': 'bay'}
    view = dict(red_active=red, booster=booster)
    parts = []
    for x, key in enumerate(layout, origin):
        if key in ('gap', 'space'):
            parts.append(dict(x=x, t='cockpit' if key == 'gap' else 'empty'))
            continue
        view[colors[key[0]] + '_' + ports[key[1]]] = x
        part = dict(x=x, t='cannon' if key[1] == 'c' else 'missiles')
        if (key[0] == 'r') != red:
            part['off'] = True
        parts.append(part)
    arts = [dict(key='GeminiCore', known=True)]
    if booster:
        arts.append(dict(key='GeminiCoreBooster', known=True))
    return dict(phase='player_turn', isPlayerTurn=True, _visible_gemini=view,
                rules=dict(ship=dict(key='gemini', known=True), artifacts=arts),
                player=dict(x=origin, parts=parts, status={}),
                enemy=dict(x=5, parts=[dict(x=x, t=t) for x, t in enumerate(
                    ('wing', 'cockpit', 'cannon', 'missiles', 'wing'), 5)]),
                midrow=[], hand=[])


class GeminiAssist(unittest.TestCase):
    def test_firing_lanes_and_bays_swap_as_pairs(self):
        a = board()
        before = deepcopy(a)
        text = render_combat_assist(a)
        self.assertIn('AIM now · RED cannon x8 → enemy missile bay · bay x7 clear', text)
        self.assertIn('NEXT swap (same positions) · BLUE cannon x10 → outside enemy ship · bay x11 clear', text)
        self.assertIn('Evade moves without swapping', text)
        self.assertNotIn('Booster', text)
        self.assertEqual(text.count('AIM now'), 1)
        self.assertEqual(a, before)
        text = render_combat_assist(board(red=False))
        self.assertIn('AIM now · BLUE cannon x10', text)
        self.assertIn('NEXT swap (same positions) · RED cannon x8', text)

    def test_booster_label_follows_color_even_when_shuffled(self):
        for active in (False, True):
            for layout in permutations(('rb', 'rc', 'gap', 'bc', 'bb')):
                data = board(active, True, -3, layout)
                text = render_combat_assist(data)
                now, after = [l for l in text.splitlines() if l.startswith(('AIM now', 'NEXT swap'))]
                for red, line in [(active, now), (not active, after)]:
                    key = 'r' if red else 'b'
                    self.assertIn(f'cannon x{layout.index(key + "c") - 3} →', line)
                    self.assertIn(f'bay x{layout.index(key + "b") - 3} clear', line)
                    self.assertIn('Booster +1 damage' if red else 'Booster −1 damage, stun', line)

    def test_blockers_bays_and_empty_columns_are_independent(self):
        data = board(origin=6)
        data['midrow'] = [dict(x=6, k='AttackDrone'), dict(x=9, k='Missile')]
        data['enemy']['parts'][2]['m'] = 'weak'
        text = render_combat_assist(data)
        self.assertIn('x7 → enemy cannon(weak) · bay x6 occupied by AttackDrone', text)
        self.assertIn('x9 → midrow Missile · bay x10 clear', text)
        data['midrow'] = [dict(x=7, k='Asteroid')]
        data['enemy']['parts'][4]['t'] = 'empty'
        text = render_combat_assist(data)
        self.assertIn('x7 → midrow Asteroid · bay x6 clear', text)
        self.assertIn('x9 → empty enemy column', text)

    def test_admin_deploy_and_expanded_ship(self):
        data = board(layout=('rb', 'rc', 'space', 'space', 'space', 'bc', 'bb'))
        data['hand'] = [dict(key='AdminDeployCard')]
        text = render_combat_assist(data)
        self.assertIn('Admin Deploy swaps first', text)
        self.assertIn('BLUE cannon x12', text)
        data['hand'][0]['owner_missing'] = 'owner'
        self.assertNotIn('Admin Deploy', render_combat_assist(data))

    def test_no_second_booster_adjustment_or_hidden_rule(self):
        data = board(booster=True)
        data['_move_limits'] = (None, None)
        data['hand'] = [dict(key='Lunge', id=17, name='Lunge', effects_source='rendered',
                             effects_complete=True, effects=['moveR2','attack3'])]
        text = render_combat_assist(data)
        self.assertIn('Attack icons already include Booster', text)
        self.assertIn('attack3 after move', text)
        self.assertNotIn('attack4', text)
        self.assertNotIn('attack2', text)
        self.assertIn('R2 → ship x9..13 · cannon x10', text)

    def test_missing_ambiguous_or_mismatched_proof_keeps_normal_assist(self):
        mutations = [
            lambda d: d.pop('_visible_gemini'),
            lambda d: d['_visible_gemini'].update(red_cannon=True),
            lambda d: d['_visible_gemini'].update(red_cannon=9),
            lambda d: d['_visible_gemini'].update(red_active=1),
            lambda d: d['_visible_gemini'].update(booster='no'),
            lambda d: d['_visible_gemini'].update(extra='x'),
            lambda d: d['_visible_gemini'].update(blue_bay=7),
            lambda d: d['_visible_gemini'].update(blue_bay=99),
            lambda d: d['player']['parts'][4].update(off=False),
            lambda d: d['player']['parts'][2].update(t='missiles'),
            lambda d: d['rules']['ship'].update(key='ares'),
            lambda d: d['rules']['artifacts'].clear(),
            lambda d: d['rules']['artifacts'].append(dict(key='GeminiCoreBooster')),
            lambda d: d['rules']['artifacts'].append(dict(key='GeminiCore')),
            lambda d: d.update(rules=None),
            lambda d: d.update(_visible_gemini=None),
        ]
        for mutate in mutations:
            data = board()
            mutate(data)
            text = render_combat_assist(data)
            self.assertNotIn('GEMINI', text)
            self.assertNotIn('NEXT swap', text)
            self.assertIn('AIM now · your cannon x8', text)
        self.assertEqual(render_combat_assist(dict(board(), isPlayerTurn=False)), '')

    def test_oversized_optional_text_keeps_current_and_incoming(self):
        data = board()
        data['enemy']['parts'] = [dict(x=i, t='wing', i=dict(k='attack', tx=7, hit='missiles', dmg=2))
                                  for i in range(5, 43)]
        ordinary = dict(data)
        ordinary.pop('_visible_gemini')
        expected = render_combat_assist(ordinary)
        self.assertIn('INCOMING', expected)
        self.assertIn('AIM now', expected)
        self.assertEqual(render_combat_assist(data), expected)

    def test_repeat_order_elision_keeps_both_lanes(self):
        data = board(booster=True)
        data['enemy']['parts'][3]['m'] = 'armor'
        first, order = prepare_combat_assist(data)
        again, _ = prepare_combat_assist(data, order)
        self.assertIn('HIT ORDER', first)
        self.assertNotIn('HIT ORDER', again)
        self.assertIn('NEXT swap', again)
        self.assertIn('AIM now', again)
