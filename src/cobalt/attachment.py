"""Lazy game-lifetime attachment at explicit outer tool boundaries.

Only a fresh observation/status/focus entry may create a controller. Actions,
advance and their successor observations keep the exact controller they entered
with; a failed old attachment never discovers a replacement during execution.
"""
from __future__ import annotations

from contextlib import nullcontext
import threading
import weakref

from input_outcome import GuardError


class AttachmentManager:
    """Own one controller per verified process/window lifetime, without input.

    ``controller_factory`` retains the bridge's zero-argument injection seam.
    Alternatively ``backend_factory`` supplies a backend for a fresh standard
    controller. Construction of the manager itself does not inspect the game.
    Dispatchers may hold ``lock`` for the entire outer tool call; ``get`` uses
    the same reentrant lock so a competing call cannot transfer its attachment.
    """

    def __init__(self, controller_factory=None, backend_factory=None):
        self.controller_factory = controller_factory
        self.backend_factory = backend_factory
        self.lock = threading.RLock()
        self._controller = None
        self._identity = None
        self._retired = weakref.WeakSet()

    @staticmethod
    def _current_identity(controller):
        backend = controller.backend
        identity = getattr(backend, 'attachment_identity', None)
        if identity is not None:
            return identity()
        # Legacy injected backends expose an unguarded metadata snapshot. Do
        # not use controller.status/_ready: focus and visibility are readiness,
        # not evidence of a different game lifetime.
        from bridge import is_game_exe
        state = backend.snapshot()
        if not is_game_exe(state.exe) or state.pid <= 0 or state.hwnd <= 0:
            raise GuardError("The window does not belong to the exact Cobalt executable.")
        return state.identity

    def _alive(self):
        backend = self._controller.backend
        alive = getattr(backend, 'attachment_alive', None)
        if alive is not None and not alive():
            return False
        return self._current_identity(self._controller) == self._identity

    def _discard(self):
        old = self._controller
        self._controller = None
        self._identity = None
        if old is None:
            return
        # Invalidate even references held by tests/previous dispatchers before
        # releasing this lifetime. A replacement never inherits its display or
        # one-use receipt authority.
        with getattr(old, 'lock', nullcontext()):
            old.receipt = None
            reset = getattr(old, '_reset_display_history', None) or getattr(old, '_reset_text_history', None)
            if reset is not None:
                reset()
            old.bound_identity = None
        self._retired.add(old)

    def contains_active_token(self, text):
        """Check owner-provided text without attaching to a game or revealing a receipt."""
        with self.lock:
            receipt = getattr(self._controller, 'receipt', None)
            return bool(receipt and receipt.token and receipt.token in text)

    def get(self, allow_attach=True):
        """Return the current controller; only explicit entries may reattach."""
        with self.lock:
            if self._controller is not None:
                # A held control is global OS state, not game-lifetime state.
                # Retain its controller until explicit release recovery, even
                # when the original process exited; never silently reattach.
                if getattr(self._controller, 'pending_release', None) is not None:
                    return self._controller
                try:
                    alive = self._alive()
                except GuardError:
                    alive = False
                if alive:
                    return self._controller
                self._discard()
            if not allow_attach:
                raise GuardError("No current game attachment; observe again before any game action.")
            if self.controller_factory is not None:
                controller = self.controller_factory()
            else:
                from bridge import CobaltController, NativeBackend
                backend = (self.backend_factory or NativeBackend)()
                controller = CobaltController(backend)
            if controller in self._retired:
                raise GuardError("A new game lifetime requires a fresh controller; observe again.")
            identity = self._current_identity(controller)
            self._controller = controller
            self._identity = identity
            return controller
