"""Attachment lifetime contracts using fake metadata only; never controls apps."""
from dataclasses import replace
from ctypes import wintypes
from types import SimpleNamespace
import unittest

from attachment import AttachmentManager
from bridge import CobaltController, GAME_EXE, NICKEL_EXE, NativeBackend, State
from input_outcome import GuardError
from test_bridge import FakeBackend


class FakeGameWorld:
    def __init__(self):
        self.windows = {}
        self.constructions = 0

    def launch(self, hwnd=1234, pid=42, ticks=10000001, exe=GAME_EXE, **changes):
        self.windows[hwnd] = State(pid, hwnd, exe, (100, 200, 900, 800), hwnd,
                                   process_started_ticks=ticks, **changes)

    def backend(self):
        self.constructions += 1
        candidates = [state for state in self.windows.values()
                      if state.exe in (GAME_EXE, NICKEL_EXE)]
        if len(candidates) != 1:
            raise GuardError('Expected exactly one owner-started Cobalt Core window; found '
                             + str(len(candidates)) + '.')
        return WorldBackend(self, candidates[0])


class WorldBackend(FakeBackend):
    def __init__(self, world, state):
        super().__init__()
        self.world = world
        self.state = state
        self.original_identity = state.identity

    def snapshot(self):
        current = self.world.windows.get(self.state.hwnd)
        if current is None:
            raise GuardError('The attached game exited.')
        return current

    def attachment_alive(self):
        current = self.world.windows.get(self.state.hwnd)
        return current is not None and current.identity == self.original_identity

    def attachment_identity(self):
        if not self.attachment_alive():
            raise GuardError('The attached game lifetime changed.')
        return self.original_identity


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.world = FakeGameWorld()
        self.manager = AttachmentManager(backend_factory=self.world.backend)

    def test_no_game_then_launch_attaches_without_recreating_manager(self):
        self.assertEqual(self.world.constructions, 0)
        with self.assertRaisesRegex(GuardError, 'found 0'):
            self.manager.get(allow_attach=True)
        self.world.launch()
        controller = self.manager.get(allow_attach=True)
        self.assertTrue(controller.status()['ready'])
        self.assertEqual(self.world.constructions, 2)
        self.assertEqual(controller.backend.events, [])

    def test_action_entry_never_discovers_even_when_game_is_available(self):
        self.world.launch()
        with self.assertRaisesRegex(GuardError, 'observe again'):
            self.manager.get(allow_attach=False)
        self.assertEqual(self.world.constructions, 0)

    def test_relaunch_rejects_old_receipt_then_observation_gets_fresh_controller(self):
        self.world.launch()
        old = self.manager.get(allow_attach=True)
        frame, _ = old.observe()
        old.text_history._context = ('producer', 'combat')
        old.text_history._cards = {12: 'old rules'}
        old._last_text_proof = object()
        self.world.windows.clear()
        self.world.launch(hwnd=5678, pid=43, ticks=20000002)
        with self.assertRaisesRegex(GuardError, 'observe again'):
            self.manager.get(allow_attach=False).key(frame['frame_token'], 'left')
        self.assertEqual(self.world.constructions, 1)
        self.assertIsNone(old.receipt)
        self.assertIsNone(old.text_history._context)
        self.assertEqual(old.text_history._cards, {})
        self.assertIsNone(old._last_text_proof)
        self.assertFalse(any(event[0] == 'key_down' for event in old.backend.events))
        fresh = self.manager.get(allow_attach=True)
        self.assertIsNot(fresh, old)
        self.assertEqual(fresh.frame_sequence, 0)
        self.assertEqual(fresh.coordinate_scale, 1)
        with self.assertRaises(GuardError):
            fresh.key(frame['frame_token'], 'left')
        self.assertEqual(fresh.backend.events, [])

    def test_observation_can_replace_dead_lifetime_directly(self):
        self.world.launch()
        old = self.manager.get(allow_attach=True)
        old.observe()
        self.world.launch(ticks=10000002)
        fresh = self.manager.get(allow_attach=True)
        self.assertIsNot(fresh, old)
        self.assertIsNone(old.receipt)
        self.assertEqual(fresh.backend.state.process_started_ticks, 10000002)

    def test_same_pid_and_hwnd_with_new_submillisecond_creation_is_new_lifetime(self):
        self.world.launch(ticks=10000001)
        old = self.manager.get(allow_attach=True)
        self.world.launch(ticks=10000002)
        with self.assertRaises(GuardError):
            self.manager.get(allow_attach=False)
        self.assertIsNot(self.manager.get(allow_attach=True), old)

    def test_focus_occlusion_minimization_and_geometry_do_not_reattach(self):
        self.world.launch()
        old = self.manager.get(allow_attach=True)
        original = self.world.windows[1234]
        self.world.windows[1234] = replace(original, foreground_hwnd=99,
                                            minimized=True, occluded=True,
                                            rect=(50, 100, 850, 700))
        self.assertIs(self.manager.get(allow_attach=True), old)
        self.assertFalse(old.status()['ready'])
        self.assertEqual(self.world.constructions, 1)
        self.assertEqual(old.backend.events, [])

    def test_ambiguity_refuses_initial_and_replacement_discovery(self):
        self.world.launch()
        old = self.manager.get(allow_attach=True)
        old.observe()
        self.world.launch(hwnd=5678, pid=43)
        # A second window does not invalidate the existing exact lifetime.
        self.assertIs(self.manager.get(allow_attach=True), old)
        self.world.windows.pop(1234)
        self.world.launch(hwnd=9012, pid=44)
        with self.assertRaisesRegex(GuardError, 'found 2'):
            self.manager.get(allow_attach=True)
        self.assertIsNone(old.receipt)
        self.assertEqual(self.world.constructions, 2)

    def test_legacy_injected_backend_identity_change_is_detected(self):
        backend = FakeBackend()
        controllers = []

        def controller_factory():
            controller = CobaltController(backend)
            controllers.append(controller)
            return controller

        manager = AttachmentManager(controller_factory=controller_factory)
        first = manager.get(allow_attach=True)
        backend.state = replace(backend.state, process_started_ticks=1234)
        with self.assertRaises(GuardError):
            manager.get(allow_attach=False)
        self.assertIsNot(manager.get(allow_attach=True), first)
        self.assertEqual(len(controllers), 2)

    def test_factory_cannot_reuse_retired_controller(self):
        backend = FakeBackend()
        controller = CobaltController(backend)
        manager = AttachmentManager(controller_factory=lambda: controller)
        manager.get(allow_attach=True)
        backend.state = replace(backend.state, pid=43)
        with self.assertRaisesRegex(GuardError, 'fresh controller'):
            manager.get(allow_attach=True)

    def test_injected_state_default_preserves_old_positional_fixtures(self):
        state = State(42, 1234, GAME_EXE, (0, 0, 100, 100), 1234)
        self.assertIsNone(state.process_started_ticks)
        self.assertNotEqual(state.identity, replace(state, process_started_ticks=1).identity)


class NativeMetadataFixture:
    """Run actual discovery/liveness methods with fake Win32 metadata APIs."""
    def __init__(self):
        self.windows = {}
        self.enumeration_ok = True
        self.backend = object.__new__(NativeBackend)
        self.backend.user = SimpleNamespace(
            IsWindowVisible=lambda hwnd: self.windows[hwnd]['visible'],
            GetWindow=lambda hwnd, command: self.windows[hwnd]['owner'],
            IsWindow=lambda hwnd: hwnd in self.windows,
        )
        self.backend._pid = lambda hwnd: self.windows[hwnd]['pid']

        def details(pid):
            for item in self.windows.values():
                if item['pid'] == pid:
                    if item.get('unverifiable'):
                        raise GuardError('unverifiable process')
                    return item['exe'], item['ticks']
            raise GuardError('no process')

        self.backend._process_details = details

        def enumerate_windows(visit):
            for hwnd in self.windows:
                if not visit(hwnd, 0):
                    break
            return self.enumeration_ok

        self.backend._enum = enumerate_windows

    def window(self, hwnd=1234, pid=42, exe=GAME_EXE, ticks=10000001,
               visible=True, owner=0, **extra):
        self.windows[hwnd] = dict(pid=pid, exe=exe, ticks=ticks,
                                  visible=visible, owner=owner, **extra)


class NativeAttachmentTests(unittest.TestCase):
    def test_image_and_full_creation_ticks_share_one_process_handle(self):
        backend = object.__new__(NativeBackend)
        backend.w = wintypes
        calls = []
        expected_ticks = 134082000001234567

        def image(handle, flags, text, size):
            calls.append(('image', handle))
            text.value = GAME_EXE
            return True

        def times(handle, created, exited, kernel, user):
            calls.append(('times', handle))
            created._obj.dwHighDateTime = expected_ticks >> 32
            created._obj.dwLowDateTime = expected_ticks & 0xFFFFFFFF
            return True

        backend.kernel = SimpleNamespace(
            OpenProcess=lambda access, inherit, pid: calls.append(('open', pid)) or 900,
            QueryFullProcessImageNameW=image,
            GetProcessTimes=times,
            CloseHandle=lambda handle: calls.append(('close', handle)),
        )
        self.assertEqual(backend._process_details(42), (GAME_EXE, expected_ticks))
        self.assertEqual(calls, [('open', 42), ('image', 900), ('times', 900), ('close', 900)])
        backend.kernel.GetProcessTimes = lambda *args: False
        with self.assertRaisesRegex(GuardError, 'start time'):
            backend._process_details(42)
        self.assertEqual(calls[-1], ('close', 900))

    def test_discovery_requires_unique_visible_unowned_exact_executable(self):
        fixture = NativeMetadataFixture()
        fixture.window(exe=NICKEL_EXE)
        fixture.window(hwnd=2, pid=2, visible=False)
        fixture.window(hwnd=3, pid=3, owner=99)
        fixture.window(hwnd=4, pid=4, exe=r'C:\Temp\Nickel.exe')
        fixture.window(hwnd=5, pid=5, unverifiable=True)
        fixture.backend._discover()
        self.assertEqual(fixture.backend.hwnd, 1234)
        self.assertEqual(fixture.backend.process_started_ticks, 10000001)
        self.assertTrue(fixture.backend.attachment_alive())

    def test_native_ambiguity_or_incomplete_enumeration_fails_closed(self):
        fixture = NativeMetadataFixture()
        fixture.window()
        fixture.window(hwnd=2, pid=2)
        with self.assertRaisesRegex(GuardError, 'found 2'):
            fixture.backend._discover()
        fixture.windows.pop(2)
        fixture.enumeration_ok = False
        with self.assertRaisesRegex(GuardError, 'enumerate'):
            fixture.backend._discover()

    def test_native_liveness_refuses_pid_hwnd_path_and_creation_reuse(self):
        for change in ('removed', 'pid', 'exe', 'ticks'):
            with self.subTest(change=change):
                fixture = NativeMetadataFixture()
                fixture.window()
                fixture.backend._discover()
                if change == 'removed':
                    fixture.windows.clear()
                else:
                    fixture.windows[1234][change] = {
                        'pid': 43, 'exe': NICKEL_EXE, 'ticks': 10000002,
                    }[change]
                self.assertFalse(fixture.backend.attachment_alive())
                with self.assertRaises(GuardError):
                    fixture.backend.attachment_identity()

    def test_native_liveness_does_not_check_foreground_or_capture_readiness(self):
        fixture = NativeMetadataFixture()
        fixture.window()
        fixture.backend._discover()
        fixture.windows[1234].update(visible=False, owner=99)
        # The fake user has no foreground/minimized/occlusion APIs. Only live
        # HWND/PID/image/creation metadata is needed, and none can send input.
        self.assertTrue(fixture.backend.attachment_alive())
        self.assertEqual(fixture.backend.process_started_ms(42),
                         10000001 // 10000 - 11644473600000)


if __name__ == '__main__':
    unittest.main()
