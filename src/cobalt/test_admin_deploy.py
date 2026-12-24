"""Offline Admin Deploy previews from the current hand and rendered faces."""
from copy import deepcopy
from dataclasses import replace
import unittest

from combat_assist import render_combat_assist
from test_radio_control import board, pair
from text_economy import CombatTextHistory


def deploy(up=None, ident=9880):
    card = dict(key='AdminDeployCard', name='Admin Deploy', id=ident,
                cost=0 if up == 'A' else 1, flipped=False, flippable=False, floppable=False,
                desc=('Choose a card in your hand. Play it for free.' if up == 'B' else
                      'Play your leftmost card for free, then exhaust it.'))
    if up:
        card['up'] = up
    return card


def target(ident=17, **changes):
    card = dict(key='TestCard', name='Test', id=ident, cost=3,
                flipped=False, flippable=False, floppable=False)
    return dict(card, **changes)


def snapshot(*hand):
    data = board()
    data.update(hand=list(hand), combat_id='fixture', midrow=[],
                piles=dict(draw=3, discard=2, exhaust=9))
    # Keep an unrelated guide line so a dropped cue cannot hide a broken overlay.
    data['player']['parts'][0]['t'] = 'cannon'
    rows = []
    for card in hand:
        row = dict(card_id=card['id'], effects_source='rendered')
        if card['key'] == 'AdminDeployCard':
            row.update(card_deck='hacker', effects_complete=False, effects_error='description_only')
        else:
            row.update(card_deck='peri', effects_complete=True, effects=['attack1'])
        rows.append(row)
    return pair(data, rows)


class AdminDeploy(unittest.TestCase):
    def test_base_and_a_use_first_other_card_even_with_recycle_or_infinite(self):
        for up in (None, 'A'):
            for flags in ('', 'Y', 'I', 'E'):
                with self.subTest(up=up, flags=flags):
                    source, first, last = deploy(up), target(-1, up='B', f=flags), target(0)
                    for hand in ((source, first, last), (first, source, last), (first, last, source)):
                        text = render_combat_assist(snapshot(*hand).data)
                        self.assertIn('Test B #-1', text)
                        self.assertNotIn('#0', text)
                        self.assertIn('If played free', text)
                        self.assertIn('exhausted', text)
                        self.assertIn('8→7', text)

    def test_current_face_and_single_use(self):
        for flipped, flags, outcome, absent in [(False, 'Y', 'exhausted', 'consumed'),
                                                (True, 'TS', 'consumed', 'exhausted')]:
            card = target(floppable=True, flipped=flipped, f=flags)
            snap = snapshot(card, deploy('A'))
            self.assertIn('flip=flipped' if flipped else 'flip=base', snap.text)
            text = render_combat_assist(snap.data)
            self.assertIn(outcome, text)
            self.assertNotIn(absent, text)
            self.assertIn('7→6', text)

    def test_b_chooses_without_forcing_exhaust_and_alone_has_no_target(self):
        text = render_combat_assist(snapshot(target(f='S'), deploy('B')).data)
        self.assertIn('Choose', text)
        self.assertIn('no exhaust', text)
        for token in ('#17', 'Leftmost', 'consumed', '7→6'):
            self.assertNotIn(token, text)
        for up in (None, 'A', 'B'):
            text = render_combat_assist(snapshot(deploy(up)).data)
            self.assertIn('No other card', text)
            self.assertNotIn('6→5', text)

    def test_each_source_is_identified_and_only_the_first_free_play_is_previewed(self):
        data = snapshot(deploy('A', 4), deploy(None, 2), target()).data
        lines = [line for line in render_combat_assist(data).splitlines()
                 if line.startswith('ADMIN DEPLOY')]
        self.assertEqual(len(lines), 2)
        self.assertRegex(lines[0], r'A #4 .*Admin Deploy #2')
        self.assertRegex(lines[1], r'#2 .*Admin Deploy A #4')
        self.assertNotIn('#17', ''.join(lines))

    def test_order_changes_even_when_repeated_rules_are_abbreviated(self):
        snap = snapshot(deploy(), target(), target(42))
        original = deepcopy(snap.data)
        for mode in ('standard', 'compact', 'accessible'):
            history = CombatTextHistory()
            for i, cards in enumerate((snap.data['hand'], list(reversed(snap.data['hand'])))):
                seq = snap.seq + i
                current = replace(snap, seq=seq, data=dict(snap.data, seq=seq, hand=cards))
                msg = history.prepare(current, context=(snap.session_id, 'fixture'),
                                      continuous=i > 0, full=mode == 'accessible',
                                      compact_intents=mode == 'compact', now_ms=1)
                self.assertEqual(deploy()['desc'] in msg.text, i == 0 or mode == 'accessible')
                history.commit(msg)
                text = render_combat_assist(current.data)
                self.assertEqual(text.count('ADMIN DEPLOY'), 1)
                self.assertIn('#42' if i else '#17', text)
                self.assertNotIn('#17' if i else '#42', text)
        self.assertEqual(snap.data, original)

    def test_count_excludes_exhaust_and_requires_reliable_piles_and_no_trash_override(self):
        data = snapshot(deploy(), target()).data
        data['piles'].update(draw=0, discard=0)
        self.assertIn('2→1', render_combat_assist(data))
        for piles in ({}, dict(draw=1), dict(draw=True, discard=0), dict(draw=3, discard=-1),
                      dict(draw=0, discard=1_000_001)):
            text = render_combat_assist(dict(data, piles=piles))
            self.assertIn('Test #17', text)
            self.assertNotRegex(text, r'\d→\d')
        trash = target(42, key='TrashExhaustOthers')
        text = render_combat_assist(snapshot(deploy(), target(), trash).data)
        self.assertIn('Test #17', text)
        self.assertNotRegex(text, r'\d→\d')

    def test_missing_or_ambiguous_proof_drops_only_this_cue(self):
        data = snapshot(deploy(), target(), target(42)).data
        self.assertIn('ADMIN DEPLOY', render_combat_assist(data))
        common = [dict(owner_missing='owner'), dict(effects_source='unavailable'),
                  dict(up='C'), dict(f='?'), dict(id=42), dict(id=True), dict(id=1 << 31)]
        for index, changes in enumerate((
                [dict(key='Lookalike'), dict(_visible_card_deck='peri'), dict(desc=' '),
                 dict(desc_truncated=True), dict(effects_error='unsupported_action'),
                 dict(effects_complete=True), dict(effects=['attack1']), dict(f='S')],
                [dict(_visible_card_deck=None), dict(name='bad\nlabel'), dict(name='x' * 65)])):
            for change in common + changes:
                altered = deepcopy(data)
                altered['hand'][index].update(change)
                text = render_combat_assist(altered)
                self.assertIn('AIM now', text, change)
                self.assertNotIn('ADMIN DEPLOY', text, change)
            for field in ('flippable', 'floppable'):
                altered = deepcopy(data)
                altered['hand'][index].pop(field)
                self.assertNotIn('ADMIN DEPLOY', render_combat_assist(altered))
                altered['hand'][index][field] = 0
                self.assertNotIn('ADMIN DEPLOY', render_combat_assist(altered))
        self.assertNotIn('ADMIN DEPLOY', render_combat_assist(dict(data, isPlayerTurn=False)))
