"""Nonfinal boss reward projections using only the verified scene inputs."""
from copy import deepcopy
from itertools import product
import unittest

from combat_assist import render_boss_repair, render_combat_assist
from test_gemini_assist import board


def boss(hull=5, cap=11, *, harder=False, plating=0, booster=0, nano=0):
    data = board()
    data['player'].update(hull=hull, hullMax=cap)
    data['enemy'].update(hull=30)
    for key, count in [('AdaptivePlating', plating), ('HealBooster', booster),
                       ('NanofiberHull', nano)]:
        if count:
            data['rules']['artifacts'].append(dict(key=key, known=True))
    data['_visible_boss_repair'] = dict(hull=hull, hull_max=cap, max_gain=(1 if harder else 2) + plating,
                                        plating=plating, booster=booster, nanofiber=nano)
    return data


class BossRepairAssist(unittest.TestCase):
    def test_normal_and_hard_use_current_max_and_cap_actual_healing(self):
        self.assertEqual(render_boss_repair(boss()),
                         'BOSS REWARD · +2 max hull, then repair up to 8 hull. Win at 5/11 → 13/13.')
        self.assertIn('Win at 1/11 → 9/13.', render_boss_repair(boss(1)))
        self.assertIn('Win at 11/11 → 13/13.', render_boss_repair(boss(11)))
        self.assertIn('up to 9 hull. Win at 8/12 → 14/14.', render_boss_repair(boss(8, 12)))

    def test_harder_and_hardest_do_not_apply_difficulty_twice(self):
        self.assertIn('+1 max hull, then repair up to 4 hull. Win at 4/5 → 6/6.',
                      render_boss_repair(boss(4, 5, harder=True)))
        self.assertIn('up to 4 hull. Win at 2/6 → 6/7.',
                      render_boss_repair(boss(2, 6, harder=True)))

    def test_plating_already_in_native_gain_and_booster_affects_only_repairs(self):
        data = boss(1, 11, plating=1, booster=1)
        before = deepcopy(data)
        self.assertEqual(render_boss_repair(data),
                         'BOSS REWARD · +3 max hull, then repair up to 11 hull. Win at 1/11 → 12/14. '
                         'Includes Adaptive Plating and Heal Booster.')
        self.assertEqual(before, data)
        self.assertIn('up to 9 hull. Win at 2/11 → 11/13.',
                      render_boss_repair(boss(2, 11, harder=True, plating=1, booster=1)))
        self.assertIn('up to 10 hull. Win at 1/11 → 11/14.',
                      render_boss_repair(boss(1, 11, plating=1)))

    def test_nanofiber_gets_its_own_booster_and_uses_old_cap(self):
        data = boss(1, 20, booster=1, nano=1)
        text = render_boss_repair(data)
        self.assertIn('Nanofiber Hull repairs up to 2 first.', text)
        self.assertIn('up to 14 hull. Win at 1/20 → 17/22. Includes Heal Booster.', text)
        self.assertIn('Win at 20/20 → 22/22.', render_boss_repair(boss(20, 20, nano=1, booster=1)))

    def test_all_hull_totals_and_modifier_combinations(self):
        for cap, hard, plate, boost, nano in product(range(1, 26), *([range(2)] * 4)):
            for h in range(1, cap + 1):
                d = boss(h, cap, harder=hard, plating=plate, booster=boost, nano=nano)
                total = cap + 2 - hard + plate
                after_nano = h + min(cap - h, nano * (1 + boost))
                missing = total - after_nano
                restored = min(missing, total - cap + total // 2 + boost)
                self.assertIn(f'Win at {h}/{cap} → {after_nano + restored}/{total}.',
                              render_boss_repair(d))

    def test_stale_malformed_or_unverified_rewards_cannot_override_live_hull(self):
        for change in (dict(hull=1), dict(hull_max=10), dict(max_gain=0), dict(max_gain=-1),
                       dict(max_gain=True), dict(nanofiber='0'), dict(booster=True),
                       dict(plating=1), dict(booster=1), dict(nanofiber=1), dict(extra='junk')):
            d = boss()
            d['_visible_boss_repair'].update(change)
            text = render_combat_assist(d)
            self.assertNotIn('BOSS REWARD', text)
            self.assertIn('NEXT swap', text)
        for mutate in (lambda d: d.pop('_visible_boss_repair'), lambda d: d.update(rules=None),
                       lambda d: d['rules'].update(artifacts=[{}]),
                       lambda d: d.update(phase='enemy_turn'), lambda d: d.update(isPlayerTurn=False),
                       lambda d: d['player'].update(hull=0), lambda d: d['enemy'].update(hull=0)):
            d = boss()
            mutate(d)
            self.assertEqual(render_boss_repair(d), '')

    def test_native_key_only_and_no_inference_from_names(self):
        data = boss()
        data['enemy']['name'] = 'AsteroidBoss'
        data['rules']['artifacts'].append(dict(key='Other', name='Heal Booster', known=False))
        text = render_combat_assist(data)
        self.assertEqual(text.count('BOSS REWARD'), 1)
        self.assertNotIn('Includes Heal Booster', text)
        self.assertIn('GEMINI', text)
        self.assertNotIn('BOSS REWARD', render_combat_assist(board()))
