"""Account for attempted game input without claiming the game consumed it.

This module calls only closures supplied by its caller. It does not access the
OS, inject input, observe a game, retry an action, or issue observation tokens.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Callable, Iterator, Any
from flight_stats import record_input


class GuardError(RuntimeError):
    """An operation could not remain within the caller's game-input guards."""


class KnownInputRejection(GuardError):
    """The native API reported that this operation accepted no input."""


class InputInterrupted(GuardError):
    """Input was attempted before an error; inspect the recorded API outcome."""

    def __init__(self, outcome: dict):
        self.outcome = outcome
        accepted = outcome['input_api_accepted']
        progress = outcome['input_progress']
        if accepted is True:
            account = 'The input API accepted the action; its game effect is unverified.'
        elif accepted is None:
            account = 'Acceptance of the requested action input is unknown.'
        else:
            operations = (
                ('pointer_move_attempted', 'pointer_move_api_accepted'),
                ('button_or_key_down_attempted', 'button_or_key_down_api_accepted'),
                ('release_attempted', 'release_api_accepted'),
                ('wheel_attempted', 'wheel_api_accepted'),
            )
            if all(not progress.get(attempted, False) or progress.get(status) is False
                   for attempted, status in operations):
                account = 'No attempted input API operation was accepted.'
            else:
                account = ('The requested action input was not accepted; pointer movement '
                           'and release activity are recorded separately.')
        next_step = (' Resolve the unreleased control before any further action; observing alone cannot recover it. '
                     if outcome.get('input_recovery_required') else ' Observe again before retrying. ')
        super().__init__(account + next_step + outcome['action_error'])


class _InputProgress:
    def __init__(self, action: str):
        self.action = action
        self.pointer_move_attempted = False
        self.pointer_move_api_accepted: bool | None = False
        self.button_or_key_down_attempted = False
        self.button_or_key_down_api_accepted: bool | None = False
        self.release_attempted = False
        self.release_api_accepted: bool | None = False
        # A wheel event is instantaneous: acceptance can be unknown, but there
        # is no held control and therefore no matching release/recovery latch.
        self.wheel_attempted = False
        self.wheel_api_accepted: bool | None = False
        self.primary_exception: Exception | None = None
        self.release_exception: Exception | None = None

    @property
    def attempted(self) -> bool:
        return (self.pointer_move_attempted or self.button_or_key_down_attempted
                or self.release_attempted or self.wheel_attempted)

    @property
    def release_unresolved(self) -> bool:
        """An accepted/unknown down has no confirmed matching up."""
        return (self.button_or_key_down_attempted
                and self.button_or_key_down_api_accepted is not False
                and self.release_api_accepted is not True)

    def pointer(self, operation: Callable[[], Any]) -> Any:
        self.pointer_move_attempted = True
        self.pointer_move_api_accepted = None
        try:
            result = operation()
        except KnownInputRejection as error:
            self.pointer_move_api_accepted = False
            self.primary_exception = error
            raise
        except Exception as error:
            self.primary_exception = error
            raise
        self.pointer_move_api_accepted = True
        return result

    def down(self, operation: Callable[[], Any]) -> Any:
        self.button_or_key_down_attempted = True
        self.button_or_key_down_api_accepted = None
        try:
            result = operation()
        except KnownInputRejection as error:
            self.button_or_key_down_api_accepted = False
            self.primary_exception = error
            raise
        except Exception as error:
            self.primary_exception = error
            raise
        self.button_or_key_down_api_accepted = True
        return result

    def release(self, operation: Callable[[], Any]) -> Any:
        """Attempt cleanup, recording its failure without masking a body error."""
        self.release_attempted = True
        self.release_api_accepted = None
        try:
            result = operation()
        except KnownInputRejection as error:
            self.release_api_accepted = False
            self.release_exception = error
            return None
        except Exception as error:
            self.release_exception = error
            return None
        self.release_api_accepted = True
        return result

    def wheel(self, operation: Callable[[], Any]) -> Any:
        """Account one atomic wheel event without inventing a held button."""
        self.wheel_attempted = True
        self.wheel_api_accepted = None
        try:
            result = operation()
        except KnownInputRejection as error:
            self.wheel_api_accepted = False
            self.primary_exception = error
            raise
        except Exception as error:
            self.primary_exception = error
            raise
        self.wheel_api_accepted = True
        return result

    def outcome(self) -> dict:
        primary = str(self.primary_exception) if self.primary_exception is not None else None
        release = str(self.release_exception) if self.release_exception is not None else None
        errors = []
        if primary is not None:
            errors.append(primary)
        if release is not None:
            errors.append('Release failed: ' + release)
        accepted = (self.pointer_move_api_accepted if self.action == 'hover'
                    else self.wheel_api_accepted if self.action == 'scroll'
                    else self.button_or_key_down_api_accepted)
        result = {
            'action': self.action,
            'input_attempted': self.attempted,
            'input_api_accepted': accepted,
            'game_effect_verified': False,
            'action_error': '; '.join(errors),
            'input_progress': {
                'pointer_move_attempted': self.pointer_move_attempted,
                'pointer_move_api_accepted': self.pointer_move_api_accepted,
                'button_or_key_down_attempted': self.button_or_key_down_attempted,
                'button_or_key_down_api_accepted': self.button_or_key_down_api_accepted,
                'release_attempted': self.release_attempted,
                'release_api_accepted': self.release_api_accepted,
                'primary_error': primary,
                'release_error': release,
            },
            'retry_requires_observation': True,
        }
        if self.action == 'scroll':
            result['input_progress'].update(wheel_attempted=self.wheel_attempted,
                                           wheel_api_accepted=self.wheel_api_accepted)
        if self.release_unresolved:
            result['input_recovery_required'] = True
        return result


def _interrupted(progress: _InputProgress, on_interrupted: Callable[[], Any]) -> InputInterrupted:
    outcome = progress.outcome()
    # Timestamp/receipt invalidation should not conceal an already-accounted input
    # failure if the caller's bookkeeping itself fails. Never retry this callback.
    try:
        on_interrupted()
    except Exception as error:
        outcome['action_error'] += '; Interruption callback failed: ' + str(error)
    return InputInterrupted(outcome)


@contextmanager
def input_transaction(action: str, on_interrupted: Callable[[], Any]) -> Iterator[_InputProgress]:
    """Record one action's operations and preserve primary plus cleanup errors.

    The zero-argument callback runs exactly once for an interrupted transaction
    with any attempted operation. Pre-input exceptions propagate unchanged.
    Non-Exception termination signals are not converted or swallowed.
    """
    progress = _InputProgress(action)
    try:
        yield progress
    except Exception as error:
        progress.primary_exception = error
        if not progress.attempted:
            raise
        raise _interrupted(progress, on_interrupted) from error
    else:
        if progress.primary_exception is not None or progress.release_exception is not None:
            error = progress.primary_exception or progress.release_exception
            raise _interrupted(progress, on_interrupted) from error
    finally:
        # Passive per-outer-call telemetry also observes successful transactions.
        # Instrumentation failure must never alter cleanup or input accounting.
        try:
            record_input(action, progress)
        except Exception:
            pass
