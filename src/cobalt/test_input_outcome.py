"""Input accounting contracts only: every operation is a Python closure, never OS input."""
import json
import unittest

from input_outcome import GuardError, InputInterrupted, KnownInputRejection, input_transaction


def raises(error):
    def operation():
        raise error
    return operation


class InputOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.notifications = 0

    def notify(self):
        self.notifications += 1

    def interrupted(self, action, program):
        with self.assertRaises(InputInterrupted) as caught:
            with input_transaction(action, self.notify) as progress:
                program(progress)
        self.assertEqual(self.notifications, 1)
        return caught.exception

    def test_preinput_guard_error_remains_original_without_notification(self):
        original = GuardError('foreground before any input')
        with self.assertRaises(GuardError) as caught:
            with input_transaction('click', self.notify):
                raise original
        self.assertIs(caught.exception, original)
        self.assertNotIsInstance(caught.exception, InputInterrupted)
        self.assertEqual(self.notifications, 0)

    def test_preinput_unexpected_error_remains_original(self):
        original = ValueError('invalid target setup')
        with self.assertRaises(ValueError) as caught:
            with input_transaction('key', self.notify):
                raise original
        self.assertIs(caught.exception, original)
        self.assertEqual(self.notifications, 0)

    def test_successful_operations_return_values_and_do_not_notify(self):
        results = [object(), object(), object()]
        with input_transaction('click', self.notify) as progress:
            self.assertIs(progress.pointer(lambda: results[0]), results[0])
            self.assertIs(progress.down(lambda: results[1]), results[1])
            self.assertIs(progress.release(lambda: results[2]), results[2])
        self.assertEqual(self.notifications, 0)
        self.assertTrue(progress.pointer_move_api_accepted)
        self.assertTrue(progress.button_or_key_down_api_accepted)
        self.assertTrue(progress.release_api_accepted)

    def test_hover_moved_then_focus_loss_reports_accepted(self):
        def program(progress):
            progress.pointer(lambda: None)
            raise GuardError('foreground lost after movement')
        error = self.interrupted('hover', program)
        self.assertTrue(error.outcome['input_api_accepted'])
        self.assertFalse(error.outcome['input_progress']['button_or_key_down_attempted'])
        self.assertIn('foreground lost', error.outcome['action_error'])

    def test_click_pointer_moved_then_settle_guard_failure_has_no_down(self):
        def program(progress):
            progress.pointer(lambda: None)
            raise GuardError('Shift held during settling')
        outcome = self.interrupted('click', program).outcome
        self.assertFalse(outcome['input_api_accepted'])
        self.assertTrue(outcome['input_progress']['pointer_move_api_accepted'])
        self.assertFalse(outcome['input_progress']['button_or_key_down_attempted'])
        self.assertFalse(outcome['input_progress']['release_attempted'])

    def test_known_zero_pointer_rejection_is_known_false(self):
        error = self.interrupted('hover', lambda p: p.pointer(raises(KnownInputRejection('SetCursorPos returned zero'))))
        self.assertFalse(error.outcome['input_api_accepted'])
        self.assertTrue(error.outcome['input_progress']['pointer_move_attempted'])
        self.assertIn('No attempted input API operation was accepted', str(error))

    def test_unknown_pointer_failure_is_unknown_for_hover(self):
        error = self.interrupted('hover', lambda p: p.pointer(raises(RuntimeError('pointer callback failed unexpectedly'))))
        self.assertIsNone(error.outcome['input_api_accepted'])
        self.assertIsNone(error.outcome['input_progress']['pointer_move_api_accepted'])
        self.assertIn('unknown', str(error))

    def test_known_zero_down_failure_still_records_successful_cleanup(self):
        def program(progress):
            try:
                progress.down(raises(KnownInputRejection('SendInput accepted 0 of 1')))
            finally:
                progress.release(lambda: None)
        error = self.interrupted('key', program)
        outcome = error.outcome
        self.assertFalse(outcome['input_api_accepted'])
        self.assertTrue(outcome['input_progress']['button_or_key_down_attempted'])
        self.assertTrue(outcome['input_progress']['release_api_accepted'])
        self.assertIsInstance(error.__cause__, KnownInputRejection)
        self.assertNotIn('No attempted input API operation was accepted', str(error))

    def test_unknown_down_failure_never_claims_known_refusal(self):
        def program(progress):
            try:
                progress.down(raises(RuntimeError('down failed without a native result')))
            finally:
                progress.release(lambda: None)
        error = self.interrupted('click', program)
        self.assertIsNone(error.outcome['input_api_accepted'])
        self.assertTrue(error.outcome['input_progress']['release_api_accepted'])
        self.assertIn('unknown', str(error))

    def test_down_accepted_then_focus_guard_error_reports_accepted_and_released(self):
        primary = GuardError('Cobalt Core must already be foreground')
        def program(progress):
            try:
                progress.down(lambda: None)
                raise primary
            finally:
                progress.release(lambda: None)
        error = self.interrupted('key', program)
        self.assertTrue(error.outcome['input_api_accepted'])
        self.assertTrue(error.outcome['input_progress']['release_api_accepted'])
        self.assertEqual(error.outcome['input_progress']['primary_error'], str(primary))
        self.assertIs(error.__cause__, primary)

    def test_down_accepted_then_unexpected_body_failure_is_also_accounted(self):
        def program(progress):
            try:
                progress.down(lambda: None)
                raise ValueError('unexpected held-input failure')
            finally:
                progress.release(lambda: None)
        error = self.interrupted('click', program)
        self.assertTrue(error.outcome['input_api_accepted'])
        self.assertIsInstance(error.__cause__, ValueError)

    def test_known_release_failure_without_body_error_is_an_interruption(self):
        def program(progress):
            progress.down(lambda: None)
            progress.release(raises(KnownInputRejection('release accepted zero')))
        outcome = self.interrupted('key', program).outcome
        self.assertTrue(outcome['input_api_accepted'])
        self.assertIsNone(outcome['input_progress']['primary_error'])
        self.assertEqual(outcome['input_progress']['release_error'], 'release accepted zero')
        self.assertFalse(outcome['input_progress']['release_api_accepted'])

    def test_unknown_release_failure_is_not_reported_as_released(self):
        def program(progress):
            progress.down(lambda: None)
            progress.release(raises(RuntimeError('no release result')))
        outcome = self.interrupted('click', program).outcome
        self.assertTrue(outcome['input_api_accepted'])
        self.assertIsNone(outcome['input_progress']['release_api_accepted'])

    def test_release_does_not_mask_primary_error_and_preserves_both(self):
        primary = GuardError('foreground lost during hold')
        def program(progress):
            try:
                progress.down(lambda: None)
                raise primary
            finally:
                # This call must return so Python re-raises the body error.
                progress.release(raises(KnownInputRejection('cleanup up rejected')))
        error = self.interrupted('click', program)
        self.assertEqual(error.outcome['input_progress']['primary_error'], str(primary))
        self.assertEqual(error.outcome['input_progress']['release_error'], 'cleanup up rejected')
        self.assertIn(str(primary), error.outcome['action_error'])
        self.assertIn('cleanup up rejected', error.outcome['action_error'])
        self.assertIs(error.__cause__, primary)

    def test_caught_operation_failure_cannot_turn_transaction_into_success(self):
        def program(progress):
            try:
                progress.down(raises(KnownInputRejection('down rejected')))
            except KnownInputRejection:
                pass
        outcome = self.interrupted('key', program).outcome
        self.assertFalse(outcome['input_api_accepted'])

    def test_bookkeeping_failure_cannot_mask_primary_or_cleanup_failure(self):
        def bad_notification():
            self.notifications += 1
            raise RuntimeError('timestamp bookkeeping failed')
        with self.assertRaises(InputInterrupted) as caught:
            with input_transaction('key', bad_notification) as progress:
                try:
                    progress.down(lambda: None)
                    raise GuardError('focus lost')
                finally:
                    progress.release(raises(KnownInputRejection('release refused')))
        self.assertEqual(self.notifications, 1)
        self.assertEqual(caught.exception.outcome['input_progress']['primary_error'], 'focus lost')
        self.assertEqual(caught.exception.outcome['input_progress']['release_error'], 'release refused')
        self.assertIn('timestamp bookkeeping failed', caught.exception.outcome['action_error'])

    def test_outcome_is_json_data_without_frame_token_or_delivery_claim(self):
        def program(progress):
            progress.down(lambda: None)
            raise GuardError('held by coach')
        outcome = self.interrupted('key', program).outcome
        self.assertEqual(set(outcome), {'action', 'input_attempted', 'input_api_accepted',
                         'game_effect_verified', 'action_error', 'input_progress',
                         'retry_requires_observation', 'input_recovery_required'})
        self.assertEqual(json.loads(json.dumps(outcome)), outcome)
        self.assertFalse(outcome['game_effect_verified'])
        self.assertTrue(outcome['retry_requires_observation'])
        self.assertTrue(outcome['input_attempted'])
        self.assertTrue(outcome['input_recovery_required'])
        self.assertNotIn('frame', outcome)
        self.assertNotIn('frame_token', outcome)
        self.assertNotIn('delivered', outcome)


if __name__ == '__main__':
    unittest.main()
