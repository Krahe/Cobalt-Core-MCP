"""Offline Radio Control observations, including the retained card on later turns."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from bridge import CobaltController
from combat_assist import render_combat_assist
from combat_state import CombatSnapshot, _renderer_module
from scene_state import _menu_text


def radio_face():
    return dict(card_id=7, card_deck='goat', effects_source='rendered',
                effects_complete=False, effects_error='description_only', radio_control=True)


def card():
    return dict(key='DroneTurnCard', id=7, name='Radio Control', up='B', cost=1,
                f='R', desc='All drones and missiles instantly take a turn.')


def board():
    def ship():
        return dict(x=14, parts=[dict(x=14,t='missiles'),dict(x=15,t='comms'),dict(x=16,t='wing')],
                    hull=3,hullMax=14,shield=1,shieldMax=4,tempShield=0,evade=0,status={})
    return dict(phase='player_turn', isPlayerTurn=True, ms=1, energy=1, turn=6, seq=304,
                player=ship(), enemy=dict(ship(),name='BinaryBaddie'), hand=[card()],
                midrow=[dict(x=15,k='JupiterDrone',toPlayer=False,friendly=False),
                        dict(x=16,k='Missile',mt='heavy',dmg=3,toPlayer=True),
                        dict(x=20,k='Missile',mt='normal',dmg=2,toPlayer=True),
                        dict(x=21,k='Missile',mt='heavy',dmg=3,toPlayer=True)])


def pair(d, rows):
    raw = CombatSnapshot('',304,'test','test',1,1,data=d)
    scene = SimpleNamespace(data=dict(card_effects=rows))
    return CobaltController._with_rendered_effects(raw,scene)


class RadioControl(unittest.TestCase):
    cue = '[Enemy drones and missiles act now too]'

    def test_full_and_abbreviated_hand_including_retained_b(self):
        d = board()
        for up in (None, 'A', 'B'):
            d['hand'][0].update(up=up,cost=0 if up=='A' else 1, f='R' if up=='B' else '')
            raw = deepcopy(d)
            snap = pair(d, [radio_face()])
            self.assertEqual(d,raw)
            self.assertIn(self.cue,snap.text)
            self.assertIn('All drones and missiles instantly take a turn.',snap.text)
            first = _renderer_module().render(snap.data,now_ms=1,include_history=True)
            later = _renderer_module().render(snap.data,now_ms=1,seen_cards=first['cards'])
            self.assertIn(self.cue,later)
            self.assertIn('all rules unchanged',later)
            self.assertNotIn('instantly take a turn',later)
            if up=='B':
                self.assertIn('Radio Control B [1] ret',later)

    def test_replay_of_two_hostile_missiles_and_heavy_third(self):
        snap = pair(board(),[radio_face()])
        text = render_combat_assist(snap.data)
        self.assertIn('Activates incoming missiles (currently at x16, x20, x21).',text)
        self.assertIn('Jupiter Drones only fire by copying attacks.',text)
        snap.data['midrow'] = [dict(k='Missile', x=11, toPlayer=False, fromPlayer=False),
                               dict(k='Missile', x=13, toPlayer=True, fromPlayer=True, impactX=42)]
        self.assertIn('currently at x13)',render_combat_assist(snap.data))
        self.assertNotIn('x42',render_combat_assist(snap.data))
        snap.data['midrow'].pop()
        self.assertNotIn('RADIO CONTROL', render_combat_assist(snap.data))

    def test_no_alarm_for_lookalikes_missing_owner_or_unrendered_card(self):
        for change,faces in [
                ({'key':'AnotherCard'}, [radio_face()]),
                ({'owner_missing':'owner'}, [radio_face()]),
                ({'desc_truncated':True}, [radio_face()]),
                ({'desc':''}, [radio_face()]),
                ({}, []), ({}, [dict(radio_face(),radio_control=False)]),
                ({}, [dict(radio_face(),card_deck='peri')]),
                ({}, [dict(radio_face(),effects_error='not_rendered')])]:
            d = board()
            d['hand'][0].update(change)
            snap = pair(d,faces)
            self.assertNotIn(self.cue,snap.text)
            self.assertNotIn('RADIO CONTROL',render_combat_assist(snap.data))

    def test_reward_and_browse_use_the_current_native_face(self):
        for route in ('CardReward','CardBrowse'):
            item = dict(radio_face(),id='card:7', label='Localized name', enabled=True,
                        details='Localized rule', details_source='rendered',up='B')
            menu = dict(route=route,items=[item])
            self.assertIn(self.cue, _menu_text(menu,True))
            self.assertIn('Localized rule', _menu_text(menu,True))
            item.pop('radio_control')
            item['label']='Radio Control B'
            self.assertNotIn(self.cue, _menu_text(menu,True))
