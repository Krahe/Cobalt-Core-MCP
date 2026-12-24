"""Keep an attached push on its own shot through the public display paths."""
from copy import deepcopy
import unittest

from combat_assist import render_combat_assist
from combat_state import _renderer_module
from scene_state import _menu_text


class ShipHit(unittest.TestCase):
    def test_hand_and_reward_keep_the_hit_condition(self):
        shot = 'attack1 moveEnemyL2 (on ship hit)'
        card = dict(name='Shift Shot', key='ShiftShot', id=41, cost=1,
                    effects_source='rendered', effects_complete=True, effects=[shot])
        self.assertIn('{' + shot + '}', _renderer_module()._card(card))
        for route in ('CardReward', 'CardBrowse'):
            item = dict(id='card:41', card_id=41, label=card['name'], enabled=True,
                        effects_source='rendered', effects=[shot], effects_complete=True)
            self.assertIn(shot, _menu_text(dict(route=route, items=[item]), True))
        card['effects'] = ['attack1', 'moveEnemyL2']
        self.assertIn('{attack1 > moveEnemyL2}', _renderer_module()._card(card))
        self.assertNotIn('on ship hit', _renderer_module()._card(card))

    def test_move_preview_keeps_shot_order_and_never_invents_a_push(self):
        shot = 'attack1 moveEnemyR1 (on ship hit)'
        card = dict(name='Lazy Barrage', key='LazyBarrage', up='B', id=42, cost=2,
                    _move_flip=False, effects_source='rendered', effects_complete=True,
                    effects=['moveL2', shot, shot, 'attack1'])
        board = dict(phase='player_turn', isPlayerTurn=True, _move_limits=(None, None),
                     player=dict(x=2, parts=[dict(x=2,t='cannon')], status={}),
                     enemy=dict(x=0, parts=[dict(x=0,t='wing')]), midrow=[], hand=[card])
        before = deepcopy(board)
        text = render_combat_assist(board)
        self.assertIn(shot + ' > ' + shot + ' > attack1 after move', text)
        self.assertIn('L2 → ship x0..0', text)
        self.assertEqual(text.count('on ship hit'), 2)
        self.assertEqual(board, before)
        card['effects'] = ['moveL2', 'attack1', 'moveEnemyR1']
        self.assertNotIn('on ship hit', render_combat_assist(board))
        card['effects'] = ['moveL2', 'attack1 moveEnemyL1 (on ship hit) [unverified]']
        self.assertIn('other icons', render_combat_assist(board))
