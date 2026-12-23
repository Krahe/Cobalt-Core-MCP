"""Offline example client. No game, model, network or filesystem needed."""
from copy import deepcopy
import json
import unittest

from map_text import map_checkpoint
from zone_handoff import HandoffPaused, Policy, ZoneHandoffs


def frame(zone='Lazuli Nebula', *, kind='zone_end', token='old-map-token', move=False):
    node, dest = 'node:3,9', ('node:3,10' if not move else 'node:4,10')
    here = 'boss' if kind == 'zone_end' else 'shop'
    there = {'route': 'fight', 'before_boss': 'boss', 'zone_end': 'exit'}[kind]
    visible = dict(zone=zone, route='MapRoute', ready=True, zone_source='localized_rule',
                   nodes=[dict(id=node, current=True, visited=True, enabled=False, reachable=False,
                               edges=[dest], type=here),
                          dict(id=dest, current=False, visited=False, enabled=True, reachable=True,
                               edges=[], type=there)])
    targets = [dict(id=dest, at=[350, 88])]
    return dict(kind='map', frame_token=token, map_targets=targets, state_seq=12,
                map_checkpoint={**map_checkpoint(visible, targets), "ref": "000000001234"},
                text=f'MAP {zone}\n{node} {here} [current,visited] -> {dest}\n{dest} {there} [reachable]')


def completed_request(board, *, tool='advance', override=None):
    current = {'frame': board} if tool != 'observe_text' else board
    if override:
        current.update(override)
    history = [
        dict(role='system', content='Original limits.'),
        dict(role='user', content='Play one game.'),
        dict(role='assistant', content='Earlier events and a picture.'),
        dict(role='user', name='cobalt_game_image', content=[dict(type='image_url', image_url=dict(url='old-picture'))]),
        dict(role='assistant', tool_calls=[dict(id='c1', type='function',
             function=dict(name=tool, arguments='{}'))]),
        dict(role='tool', tool_call_id='c1', content=json.dumps(current)),
    ]
    return dict(model='flight-model', messages=history, tools=[{'type': 'function'}],
                max_tokens=16000, reasoning={'effort': 'high'})


class ZoneTest(unittest.TestCase):
    def setUp(self):
        self.controller = ZoneHandoffs(Policy('zones'))
        self.used = 88000
        self.requests = []
        self.reads = []
        self.fresh = frame(token='new-map-token')

    def count(self, req):
        return self.used if any(m['role']=='tool' for m in req['messages']) else 9200

    def letter(self, req):
        self.requests.append(req)
        return dict(finish_reason='stop', message=dict(role='assistant',
                    content='Remember Riggs. Keep the odd little deck.'))

    def observe(self, *, full):
        self.reads.append(full)
        return self.fresh

    def checkpoint(self, req):
        return self.controller.between_turns(req, count_tokens=self.count,
                    complete_note=self.letter, observe_text=self.observe)

    def test_unchanged_by_default(self):
        def unexpected(*args):
            self.fail('Default policy called a callback')
        req = completed_request(frame())
        self.assertIs(ZoneHandoffs().between_turns(req, count_tokens=unexpected,
                      complete_note=unexpected, observe_text=unexpected), req)

    def test_end_before_exit_letter_receives_last_dialogue_and_fresh_map_replaces_old_tokens(self):
        evidence = frame()
        evidence['text'] = 'DIALOGUE (during advance)\nGoodbye!\n\nCURRENT\nMAP Lazuli Nebula [topology unchanged from seq 8]\nFLAGS unchanged since seq 8'
        req = completed_request(evidence)
        before = deepcopy(req)
        short = self.checkpoint(req)
        self.assertEqual(before, req)
        self.assertEqual(self.reads, [True])
        self.assertEqual(len(self.requests), 1)
        letter = self.requests[0]
        self.assertEqual(letter['tool_choice'], 'none')
        self.assertEqual(letter['max_tokens'], 8000)
        self.assertIn('your own voice', letter['messages'][-1]['content'])
        self.assertIn('what you actually saw change', letter['messages'][-1]['content'])
        self.assertIn('Carry forward earlier memories', letter['messages'][-1]['content'])
        self.assertIn('Goodbye!', str(letter['messages']))
        self.assertIn('exit is available', letter['messages'][-1]['content'])
        self.assertEqual(short['messages'][:2], before['messages'][:2])
        self.assertEqual(len(short['messages']), 3)
        self.assertIn('Remember Riggs', str(short))
        self.assertIn('new-map-token', str(short))
        for old in ('old-map-token', 'old-picture', 'Goodbye!', 'tool_call_id'):
            self.assertNotIn(old, str(short))
        for key in ('tools','model','max_tokens','reasoning'):
            self.assertEqual(short[key], req[key])

    def test_same_exit_only_once_even_when_token_changes(self):
        self.checkpoint(completed_request(frame()))
        repeat = completed_request(frame(token='later-token'), tool='observe_text')
        self.assertIs(self.checkpoint(repeat), repeat)
        self.fresh = frame('Sapphire Cluster', token='newer-token')
        self.checkpoint(completed_request(frame('Sapphire Cluster'), tool='click'))
        self.assertEqual(self.reads, [True, True])

    def test_no_compaction_on_the_wrong_screen_or_partial_exchange(self):
        for mutation in (dict(kind='combat'),dict(kind='menu'),dict(frame_token=''),
                         dict(map_targets=[]),dict(map_checkpoint=None),dict(view_only=True),
                         dict(input_recovery_required=True),dict(map_targets=[dict(id='untrusted')])):
            req = completed_request(dict(frame(), **mutation))
            self.assertIs(self.checkpoint(req),req)
        for extra in (dict(observation_status='accepted_pending'),dict(action_error='interrupted'),
                      dict(isError=True),dict(input_api_accepted=False),dict(post_observation_error='delay')):
            req = completed_request(frame(),override=extra)
            self.assertIs(self.checkpoint(req),req)
        req = completed_request(frame())
        req['messages'][-1]['tool_call_id'] = 'different'
        self.assertIs(self.checkpoint(req),req)
        req = completed_request(frame())
        req['messages'][-2]['tool_calls'] *= 2
        self.assertIs(self.checkpoint(req),req)
        req = completed_request(frame(),tool='read_journal')
        self.assertIs(self.checkpoint(req),req)
        self.assertFalse(self.requests)

    def test_fixed_skips_approach_guarded_moves_break_and_skips_short_followup(self):
        approach = completed_request(frame(kind='before_boss'))
        self.assertIs(self.checkpoint(approach),approach)
        self.controller = ZoneHandoffs(Policy('guarded', boss_at=55000, skip_recent_below=100000))
        self.used = 54999
        self.assertIs(self.checkpoint(approach),approach)
        self.used = 55000
        self.fresh = frame(kind='before_boss',token='fresh-approach')
        self.checkpoint(approach)
        self.assertEqual(self.reads,[True])
        self.assertIn('before a boss',self.requests[0]['messages'][-1]['content'])
        end = frame()
        end['map_checkpoint']['node']='node:3,11'
        self.assertIs(self.checkpoint(req := completed_request(end)),req)
        self.assertFalse(self.controller.paused)
        self.assertEqual(len(self.requests),1)

    def test_guarded_map_limit_and_no_midcombat_reset(self):
        self.controller = ZoneHandoffs(Policy('guarded', skip_recent_below=100000))
        req = completed_request(frame(kind='route'))
        self.fresh = frame(kind='route',token='new-route-token')
        self.used = 117999
        self.assertIs(self.checkpoint(req),req)
        self.used = 118000
        self.assertIsNot(self.checkpoint(req),req)
        self.used = 177000
        with self.assertRaises(HandoffPaused):
            self.checkpoint(completed_request(dict(frame(),kind='combat')))
        self.assertEqual(self.reads,[True])

    def test_never_drop_history_on_a_changed_map_or_failed_refresh(self):
        for bad in (frame(),frame(token='new',move=True),frame('Other',token='new'),
                    dict(frame(token='new'),text='MAP zone [topology unchanged from seq 9]')):
            self.controller = ZoneHandoffs(Policy('zones'))
            self.fresh = bad
            req = completed_request(frame())
            before = deepcopy(req)
            with self.assertRaises(HandoffPaused):self.checkpoint(req)
            self.assertEqual(before,req)
            self.assertTrue(self.controller.paused)
            with self.assertRaises(HandoffPaused):self.checkpoint(req)
        self.assertEqual(len(self.requests),4)

    def test_note_cannot_inject_tools_or_be_silently_truncated(self):
        for bad in [dict(finish_reason='length',message=dict(role='assistant',content='partial')),
                    dict(finish_reason='stop',message=dict(role='assistant',content='text',tool_calls=[{}])),
                    dict(finish_reason='stop',message=dict(role='assistant',content='old-map-token')),
                    dict(finish_reason='stop',message=dict(role='assistant',content='STOP'))]:
            self.controller = ZoneHandoffs(Policy('zones'))
            self.letter = lambda request: bad
            with self.assertRaises(HandoffPaused):self.checkpoint(completed_request(frame()))
        self.assertFalse(self.reads)

    def test_no_letter_if_full_history_would_overflow_the_request(self):
        self.used = 198000
        with self.assertRaises(HandoffPaused):
            self.checkpoint(completed_request(frame()))
        self.assertFalse(self.reads)
        self.assertFalse(self.requests)

    def test_explicit_cap_and_token_counter_protect_normal_play_and_summary(self):
        for key in ('max_tokens','max_completion_tokens'):
            req = completed_request(frame(kind='route'))
            req.pop('max_tokens')
            req[key] = 50000
            self.used = 175999
            with self.assertRaises(HandoffPaused):
                self.checkpoint(req)
            self.assertFalse(self.requests)
        with self.assertRaises(HandoffPaused):
            self.controller.between_turns(completed_request(frame()),
                count_tokens=lambda q: False if q.get('tool_choice')=='none' else 100000,
                complete_note=self.letter,observe_text=self.observe)
        self.assertFalse(self.requests)

    def test_two_resets_keep_operator_limits_but_drop_first_handoff_and_its_receipt(self):
        a = completed_request(frame())
        a['messages'].insert(4,dict(role='user',content='Stop at the next shop.'))
        a['messages'].insert(4,dict(role='developer',content='Save slot zero only.'))
        first = self.checkpoint(a)
        self.assertIn('Stop at the next shop.',str(first))
        self.assertIn('Save slot zero only.',str(first))
        self.assertNotIn('old-picture',str(first))
        second = completed_request(frame('Sapphire Cluster',token='second-exit-token'))
        second['messages'] = first['messages'] + second['messages'][-2:]
        self.fresh=frame('Sapphire Cluster',token='new-zone-token')
        self.letter=lambda r:dict(finish_reason='stop',message=dict(role='assistant',content='Keep the second memory.'))
        after=self.checkpoint(second)
        self.assertEqual(str(after).count('Stop at the next shop.'),1)
        self.assertIn('Keep the second memory.',str(after))
        for phrase in ('Remember Riggs','new-map-token','second-exit-token'):
            self.assertNotIn(phrase,str(after))

    def test_ambiguous_summary_submission_cannot_mutate_source_history_or_auto_retry(self):
        def fail(r):
            r['tools'].clear()
            r['messages'][0]['content']='changed'
            raise TimeoutError
        self.letter=fail
        req=completed_request(frame())
        before=deepcopy(req)
        with self.assertRaises(HandoffPaused):
            self.checkpoint(req)
        self.assertEqual(req,before)
        self.assertTrue(self.controller.paused)
        self.assertFalse(self.reads)

    def test_alternate_map_with_same_label_and_new_identity_halts(self):
        self.fresh['map_checkpoint']['ref']='123456789abc'
        with self.assertRaises(HandoffPaused):
            self.checkpoint(completed_request(frame()))
        self.assertTrue(self.controller.paused)

    def test_verbose_maps_and_trailing_game_picture(self):
        a=frame()
        del a['kind']
        a['observation']='live_map_text'
        req=completed_request(a)
        req['messages'].append(dict(role='user',name='cobalt_game_image',content=['picture']))
        out=self.checkpoint(req)
        self.assertIsNot(out,req)
        self.assertNotIn('picture',str(out))

    def test_long_boss_still_ends_its_zone_with_a_letter(self):
        self.controller=ZoneHandoffs(Policy('guarded', skip_recent_below=100000))
        self.used = 115000
        enter=frame(kind='before_boss')
        enter['map_checkpoint']['node']='node:2,8'
        self.fresh=deepcopy(enter)
        self.fresh['frame_token']='fresh-approach'
        self.checkpoint(completed_request(enter))
        self.used=101000
        self.fresh=frame(token='fresh-exit')
        self.checkpoint(completed_request(frame()))
        self.assertEqual(len(self.requests),2)
        self.assertIn('exit is available',self.requests[-1]['messages'][-1]['content'])

    def test_cannot_carry_forward_an_earlier_raw_frame_token(self):
        req=completed_request(frame())
        req['messages'][2:2]=completed_request(frame(token='very-old-receipt'))['messages'][-2:]
        self.letter=lambda r:dict(finish_reason='stop',message=dict(role='assistant',content='Use very-old-receipt now.'))
        with self.assertRaises(HandoffPaused):
            self.checkpoint(req)
        self.assertFalse(self.reads)

    def test_after_a_recent_safety_break_skip_only_a_short_exit(self):
        self.controller=ZoneHandoffs(Policy('guarded', skip_recent_below=100000))
        f=frame(kind='route')
        f['map_checkpoint']['node']='node:0,6'
        self.used=118000
        self.fresh=deepcopy(f)
        self.fresh['frame_token']='fresh-route'
        self.checkpoint(completed_request(f))
        self.used=52000
        exit_request=completed_request(frame())
        self.assertIs(self.checkpoint(exit_request), exit_request)
        self.assertEqual(len(self.requests),1)
        self.controller=ZoneHandoffs(Policy('zones'))
        self.fresh=frame(token='newest-token')
        self.assertIsNot(self.checkpoint(exit_request),exit_request)

    def test_two_short_sectors_are_distinct_with_same_node_and_label(self):
        initial=self.checkpoint(completed_request(frame()))
        new=frame(token='different-map-frame')
        new['map_checkpoint']['ref']='abcdef012345'
        self.fresh=deepcopy(new)
        self.fresh['frame_token']='refreshed-map'
        req=completed_request(new)
        req['messages']=initial['messages']+req['messages'][-2:]
        result=self.checkpoint(req)
        self.assertNotIn('new-map-token',str(result))
        self.assertEqual(len(self.requests),2)
        self.assertEqual(len(self.reads),2)

    def test_opt_in_every_exit_even_with_recent_break(self):
        self.controller = ZoneHandoffs(Policy('guarded', boss_at=55000, skip_recent_below=0))
        approach = frame(kind='before_boss')
        approach['map_checkpoint']['node'] = 'node:3,8'
        self.fresh = deepcopy(approach)
        self.fresh['frame_token'] = 'before-fight'
        self.checkpoint(completed_request(approach))
        self.used = 26000
        self.fresh = frame(token='after-fight')
        self.checkpoint(completed_request(frame()))
        self.assertEqual(len(self.requests), 2)
        self.assertIn('exit is available', self.requests[-1]['messages'][-1]['content'])

    def test_guarded_preserves_the_approach_when_it_fits_and_still_guards_long_ones(self):
        self.controller = ZoneHandoffs(Policy('guarded'))
        boss = frame('???', kind='before_boss')
        req = completed_request(boss)
        original = deepcopy(req)
        for self.used in (55000, 101510, 114999):
            self.assertIs(self.checkpoint(req), req)
        self.assertEqual(req, original)
        self.assertFalse(self.requests or self.reads)
        self.used = 115000
        self.fresh = frame('???', kind='before_boss', token='new')
        self.assertIsNot(self.checkpoint(req), req)
        self.assertEqual(len(self.requests), 1)

    def test_default_guarded_skips_only_a_small_exit_after_an_early_letter(self):
        self.controller = ZoneHandoffs(Policy('guarded'))
        early = frame(kind='route')
        early['map_checkpoint']['node'] = 'node:2,0'
        self.fresh = deepcopy(early)
        self.fresh['frame_token'] = 'fresh-early'
        self.used = 122915
        self.checkpoint(completed_request(early))
        end = completed_request(frame())
        self.used = 49999
        self.assertIs(self.checkpoint(end), end)
        self.used = 50000
        self.fresh = frame(token='new-end')
        self.assertIsNot(self.checkpoint(end), end)
        self.assertEqual(len(self.requests), 2)
        self.used = 16000
        second = completed_request(frame('Sapphire Cluster'))
        self.fresh = frame('Sapphire Cluster', token='second-end')
        self.assertIsNot(self.checkpoint(second), second)

    def test_expanded_letter_still_fits_actual_envelope_or_pauses_before_billing(self):
        self.used = 192001
        with self.assertRaises(HandoffPaused):
            self.checkpoint(completed_request(frame()))
        self.assertFalse(self.requests or self.reads)
        self.controller = ZoneHandoffs(Policy('zones', note_limit=6000))
        req = completed_request(frame())
        req['max_completion_tokens'] = req.pop('max_tokens')
        self.assertIsNot(self.checkpoint(req), req)
        self.assertEqual(self.requests[-1]['max_completion_tokens'], 6000)
