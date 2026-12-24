"""Fumes has an empty action list, yet playing a copy can exhaust it."""
from copy import deepcopy
from dataclasses import replace
import unittest

from combat_assist import render_combat_assist
from combat_state import _renderer_module
from test_radio_control import board, pair
from text_economy import CombatTextHistory


def fumes(ident):
    return dict(key='TrashFumes', name='Fumes', f='ET', cost=0, id=ident)


def face(ident):
    return dict(card_id=ident, card_deck='trash', effects_source='rendered',
                effects_complete=True, effects=['no card actions'])


def snapshot(ids=(7,)):
    d = board()
    d.update(hand=[fumes(i) for i in ids], combat_id='fixture', energy=0, midrow=[])
    return pair(d,[face(i) for i in set(ids)])


class Fumes(unittest.TestCase):
    def test_multiple_copies_one_assist_line_even_after_rule_elision(self):
        snap = snapshot((0,-1,222,555))
        original = deepcopy(snap.data)
        for mode in ('standard','compact','accessible'):
            h = CombatTextHistory()
            for i in range(3):
                curr = replace(snap, seq=snap.seq+i,
                               data=dict(snap.data, seq=snap.seq+i))
                msg = h.prepare(curr, context=(curr.session_id,'fixture'),
                                full=mode=='accessible', continuous=i>0,
                                now_ms=1, compact_intents=mode=='compact')
                self.assertEqual(msg.text.count('Fumes [0] exh,temp trash {exhausts on play}'), 4)
                self.assertNotIn('FUMES ×', msg.text)
                self.assertNotIn('no card actions',msg.text)
                h.commit(msg)
                text = render_combat_assist(curr.data)
                self.assertEqual(text.count('FUMES ×4'), 1)
                self.assertIn('0 energy', text)
                self.assertIn('reshuffle', text)
                self.assertIn('triggers', text)
        self.assertEqual(snap.data,original)
        self.assertEqual(snap.data['hand'][0]['effects'],['no card actions'])

    def test_single_copy_localized_and_empty_hand(self):
        d = board()
        d['hand'] = [dict(fumes(1), name='Localized card')]
        snap = pair(d,[face(1)])
        self.assertIn('Localized card [0] exh,temp trash {exhausts on play}', snap.text)
        self.assertIn('FUMES ×1',render_combat_assist(snap.data))
        d['hand'] = []
        self.assertNotIn('FUMES',render_combat_assist(d))
        self.assertEqual('',render_combat_assist(dict(snap.data, isPlayerTurn=False)))

    def test_no_guess_from_title_cost_or_generic_empty_icons(self):
        for change in [dict(key='ColorlessTrash'),dict(key='CustomFumes'),
                       dict(owner_missing='owner'),dict(desc='Replaced action'),
                       dict(cost=True),dict(cost=None),dict(cost=1),dict(cost=-1),dict(up='A'),
                       dict(f='T'),dict(f='EUT'),dict(f='ST'),dict(f='ETR')]:
            d = board()
            d['hand'] = [dict(fumes(7),**change)]
            snap = pair(d,[face(7)])
            self.assertNotIn('exhausts on play',snap.text,change)
            self.assertNotIn('FUMES',render_combat_assist(snap.data),change)
        d['hand']=[dict(fumes(7),key='ColorlessTrash')]
        self.assertIn('no card actions',pair(d,[face(7)]).text)

    def test_unmatched_incomplete_or_changed_face_is_preserved(self):
        d = board()
        d['hand'] = [fumes(7)]
        for rows in [[],[dict(face(7),card_deck='peri')],
                     [dict(face(7),effects_complete=False,effects_error='unsupported_action')],
                     [dict(face(7),effects=['draw1'])]]:
            snap = pair(d,rows)
            self.assertNotIn('exhausts on play',snap.text)
            self.assertNotIn('FUMES',render_combat_assist(snap.data))
        self.assertIn('draw1',snap.text)
        self.assertNotIn('FUMES',render_combat_assist(snapshot((7,7)).data))
        self.assertNotIn('exhausts on play',_renderer_module()._card(fumes(7)))

    def test_mixed_costs_suppress_the_collective_reminder(self):
        d = board()
        d['hand'] = [fumes(1),dict(fumes(2),cost=1)]
        snap = pair(d,[face(1),face(2)])
        self.assertEqual(snap.text.count('exhausts on play'),1)
        self.assertIn('Fumes [1]',snap.text)
        self.assertNotIn('FUMES',render_combat_assist(snap.data))
