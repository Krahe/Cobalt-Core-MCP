"""Fake-backend tests only: importing/running this file never controls an app."""
from dataclasses import replace
from contextlib import redirect_stdout, redirect_stderr
import hashlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image

from bridge import (
    CLICK_HOLD_SECONDS, CLICK_SETTLE_SECONDS,
    CobaltController, FRAME_TTL, GAME_EXE, NICKEL_EXE, GuardError,
    NativeBackend, State, is_game_exe, main,
)
from combat_state import CombatStateError
from scene_state import SceneStateError


class FakeBackend:
    def __init__(self):
        self.state = State(42, 1234, GAME_EXE, (100, 200, 900, 800), 1234)
        self.events = []
        self.point_ok = True
        output = io.BytesIO()
        Image.new("RGB", (800, 600), (12, 34, 56)).save(output, format="PNG")
        self.capture_value = output.getvalue()
        self.on_sleep = None
        self.fail_down = False
        self.after_capture = None
        self.pointer = (0, 0)
        self.sleeps = []
        self.focus_accepted = True
        self.focus_takes_effect = True

    @staticmethod
    def diagnostics():
        return {"platform": "fake", "input": "test-only simulated input; no Windows API calls"}

    def snapshot(self):
        return self.state

    def capture(self, state):
        self.events.append(("capture", state.rect))
        if self.after_capture:
            self.after_capture()
        return self.capture_value

    def target_matches(self, state, x, y):
        return self.point_ok

    def move(self, x, y):
        self.events.append(("move", x, y))
        self.pointer = (x, y)

    def pointer_position(self):
        return self.pointer

    def request_focus(self, state):
        self.events.append(("focus", state.pid, state.hwnd))
        if self.focus_accepted and self.focus_takes_effect:
            self.state = replace(self.state, foreground_hwnd=self.state.hwnd, minimized=False)
        return self.focus_accepted

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        if self.on_sleep:
            self.on_sleep()

    def mouse_down(self, button='left'):
        self.events.append(("mouse_down",) if button == 'left' else ("mouse_down", button))
        if self.fail_down:
            raise GuardError("simulated mouse down failure")

    def mouse_up(self, button='left'):
        self.events.append(("mouse_up",) if button == 'left' else ("mouse_up", button))

    def key_down(self, name):
        self.events.append(("key_down", name))
        if self.fail_down:
            raise GuardError("simulated key down failure")

    def key_up(self, name):
        self.events.append(("key_up", name))


class GuardTests(unittest.TestCase):
    def setUp(self):
        # Keep CLI and Nickel checks independent of any local pilot or snapshots.
        self.enterContext(patch("bridge.profiles.selected", return_value=None))
        self.enterContext(patch("bridge.SceneStateReader.read", side_effect=SceneStateError("no scene")))
        self.enterContext(patch("bridge.CombatStateReader.read", side_effect=CombatStateError("no combat")))
        self.backend = FakeBackend()
        self.now = 10.0
        self.controller = CobaltController(self.backend, clock=lambda: self.now)

    def token(self):
        metadata, png = self.controller.observe(detail="full")
        self.assertEqual(metadata["width"], 800)
        self.assertEqual(metadata["height"], 600)
        self.assertTrue(png.startswith(b"\x89PNG"))
        return metadata["frame_token"]

    def test_exact_two_executable_allowlist(self):
        self.assertTrue(is_game_exe(GAME_EXE))
        self.assertTrue(is_game_exe(NICKEL_EXE))
        self.assertTrue(is_game_exe(NICKEL_EXE.upper()))
        nickel = Path(NICKEL_EXE)
        for path in (
            r"C:\Temp\Nickel.exe",
            str(nickel.parent.with_name("nickel-other") / nickel.name),
            str(nickel.with_name("Other.exe")),
            str(nickel.parent / "subdir" / nickel.name),
            "Nickel.exe",
        ):
            with self.subTest(path=path):
                self.assertFalse(is_game_exe(path))

    def test_nickel_at_exact_path_can_bind_observe_and_act(self):
        self.backend.state = replace(self.backend.state, exe=NICKEL_EXE)
        result = self.controller.status()
        self.assertTrue(result["bound"])
        self.assertTrue(result["ready"])
        self.controller.key(self.token(), "left")
        self.assertEqual(self.backend.events[-2:], [("key_down", "left"), ("key_up", "left")])

    def test_nickel_at_wrong_path_is_rejected(self):
        self.backend.state = replace(self.backend.state, exe=r"C:\Temp\Nickel.exe")
        self.assertFalse(self.controller.status()["bound"])
        with self.assertRaisesRegex(GuardError, "exact Cobalt"):
            self.token()
        self.assertEqual(self.backend.events, [])

    def test_exact_nickel_can_be_explicitly_focused(self):
        self.backend.state = replace(self.backend.state, exe=NICKEL_EXE, foreground_hwnd=99)
        self.assertTrue(self.controller.focus()["ready"])
        self.assertEqual(self.backend.events, [("focus", 42, 1234)])

    def test_swap_between_allowlisted_executables_fails_closed(self):
        for initial, replacement in ((GAME_EXE, NICKEL_EXE), (NICKEL_EXE, GAME_EXE)):
            with self.subTest(initial=initial):
                backend = FakeBackend()
                backend.state = replace(backend.state, exe=initial)
                controller = CobaltController(backend)
                metadata, _ = controller.observe()
                backend.state = replace(backend.state, exe=replacement)
                with self.assertRaisesRegex(GuardError, "bound game changed"):
                    controller.key(metadata["frame_token"], "left")
                self.assertEqual(backend.events, [("capture", (100, 200, 900, 800))])

    def test_status_does_not_capture_or_send_input(self):
        result = self.controller.status()
        self.assertTrue(result["ready"])
        self.assertEqual(self.backend.events, [])
        self.assertEqual(result["backend"]["platform"], "fake")
        self.assertEqual(result["click_settle_ms"], 500)
        self.assertEqual(result["click_hold_ms"], 300)
        self.assertEqual(result["last_observation_sequence"], 0)

    def test_explicit_focus_only_targets_bound_game(self):
        self.backend.state = replace(self.backend.state, foreground_hwnd=99)
        result = self.controller.focus()
        self.assertTrue(result["ready"])
        self.assertEqual(self.backend.events, [("focus", 42, 1234)])

    def test_focus_restores_bound_minimized_game(self):
        self.backend.state = replace(self.backend.state, foreground_hwnd=99, minimized=True)
        result = self.controller.focus()
        self.assertTrue(result["ready"])
        self.assertEqual(self.backend.events, [("focus", 42, 1234)])

    def test_focus_on_already_foreground_game_sends_no_request(self):
        self.assertTrue(self.controller.focus()["ready"])
        self.assertEqual(self.backend.events, [])

    def test_focus_rejects_wrong_executable_before_request(self):
        self.backend.state = replace(self.backend.state, exe=r"C:\Other\app.exe", foreground_hwnd=99)
        with self.assertRaisesRegex(GuardError, "exact Cobalt"):
            self.controller.focus()
        self.assertEqual(self.backend.events, [])

    def test_focus_rejects_replaced_binding(self):
        self.controller.status()
        self.backend.state = replace(self.backend.state, pid=43, foreground_hwnd=99)
        with self.assertRaisesRegex(GuardError, "bound game changed"):
            self.controller.focus()
        self.assertEqual(self.backend.events, [])

    def test_focus_rejects_modifiers_before_request(self):
        self.backend.state = replace(self.backend.state, modifiers=("Ctrl",), foreground_hwnd=99)
        with self.assertRaisesRegex(GuardError, "modifier keys"):
            self.controller.focus()
        self.assertEqual(self.backend.events, [])

    def test_focus_refusal_is_loud_and_never_sends_input(self):
        self.backend.state = replace(self.backend.state, foreground_hwnd=99)
        self.backend.focus_accepted = False
        with self.assertRaisesRegex(GuardError, "Windows refused"):
            self.controller.focus()
        self.assertEqual(self.backend.events, [("focus", 42, 1234)])

    def test_focus_verification_timeout_is_bounded(self):
        self.backend.state = replace(self.backend.state, foreground_hwnd=99)
        self.backend.focus_takes_effect = False
        self.backend.on_sleep = lambda: setattr(self, "now", self.now + 0.01)
        with self.assertRaisesRegex(GuardError, "within 500ms"):
            self.controller.focus()
        self.assertLessEqual(sum(self.backend.sleeps), 0.500001)
        self.assertEqual(self.backend.events, [("focus", 42, 1234)])

    def test_focus_poll_rechecks_binding(self):
        self.backend.state = replace(self.backend.state, foreground_hwnd=99)
        self.backend.focus_takes_effect = False
        self.backend.on_sleep = lambda: setattr(self.backend, "state", replace(self.backend.state, pid=43))
        with self.assertRaisesRegex(GuardError, "bound game changed"):
            self.controller.focus()
        self.assertEqual(self.backend.events, [("focus", 42, 1234)])

    def test_focus_poll_rechecks_physical_modifiers(self):
        self.backend.state = replace(self.backend.state, foreground_hwnd=99)
        self.backend.focus_takes_effect = False
        self.backend.on_sleep = lambda: setattr(self.backend, "state", replace(self.backend.state, modifiers=("Alt",)))
        with self.assertRaisesRegex(GuardError, "modifier keys"):
            self.controller.focus()
        self.assertEqual(self.backend.events, [("focus", 42, 1234)])

    def test_focus_invalidates_existing_receipt_even_if_already_foreground(self):
        token = self.token()
        self.controller.focus()
        with self.assertRaisesRegex(GuardError, "unused"):
            self.controller.key(token, "left")

    def test_refused_focus_also_invalidates_receipt(self):
        token = self.token()
        self.backend.state = replace(self.backend.state, foreground_hwnd=99)
        self.backend.focus_accepted = False
        with self.assertRaises(GuardError):
            self.controller.focus()
        self.backend.state = replace(self.backend.state, foreground_hwnd=1234)
        with self.assertRaisesRegex(GuardError, "unused"):
            self.controller.key(token, "left")

    def test_focus_does_not_bypass_occlusion_guard(self):
        self.backend.state = replace(self.backend.state, foreground_hwnd=99, occluded=True)
        result = self.controller.focus()
        self.assertFalse(result["ready"])
        self.assertTrue(result["foreground"])
        self.assertTrue(result["occluded"])
        with self.assertRaisesRegex(GuardError, "overlaps"):
            self.controller.observe()

    def test_cli_focus_uses_same_guard_and_returns_json(self):
        self.backend.state = replace(self.backend.state, foreground_hwnd=99)
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["--focus"], controller_factory=lambda: self.controller)
        result = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(result["operation"], "focus")
        self.assertTrue(result["ready"])
        self.assertIn("observe again", result["next"])
        self.assertEqual(self.backend.events, [("focus", 42, 1234)])
        self.assertIsNone(self.controller.receipt)

    def test_cli_focus_refusal_returns_exit2_without_game_input(self):
        self.backend.state = replace(self.backend.state, foreground_hwnd=99)
        self.backend.focus_accepted = False
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["--focus"], controller_factory=lambda: self.controller)
        result = json.loads(output.getvalue())
        self.assertEqual(code, 2)
        self.assertTrue(result["bound"])
        self.assertFalse(result["ready"])
        self.assertIn("Windows refused", result["reason"])
        self.assertEqual(self.backend.events, [("focus", 42, 1234)])

    def test_cli_status_remains_read_only(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["--status"], controller_factory=lambda: self.controller)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["operation"], "status")
        self.assertEqual(self.backend.events, [])

    def test_cli_focus_and_status_are_mutually_exclusive(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                main(["--status", "--focus"], controller_factory=lambda: self.controller)
        self.assertEqual(raised.exception.code, 2)
        self.assertEqual(self.backend.events, [])

    def test_native_diagnostics_name_actual_apis_without_instantiation(self):
        result = NativeBackend.diagnostics()
        self.assertEqual(result["platform"], "windows")
        self.assertIn("SendInput", result["mouse_buttons"])
        self.assertIn("SendInput", result["keyboard"])
        self.assertIn("scan-code", result["keyboard"])
        self.assertNotIn("PostMessage", str(result))

    def test_frame_diagnostics_distinguish_identical_and_changed_captures(self):
        first, png = self.controller.observe()
        self.assertEqual(first["frame_sequence"], 1)
        self.assertEqual(first["png_sha256"], hashlib.sha256(png).hexdigest())
        self.assertIsNone(first["same_as_previous"])
        second, _ = self.controller.observe()
        self.assertEqual(second["frame_sequence"], 2)
        self.assertTrue(second["same_as_previous"])
        self.assertIn("do not establish", second["comparison_note"])
        self.assertIn("windowed mode", second["comparison_note"])
        self.assertIn("Never replay", second["comparison_note"])
        output = io.BytesIO()
        Image.new("RGB", (800, 600), (13, 35, 57)).save(output, format="PNG")
        self.backend.capture_value = output.getvalue()
        third, _ = self.controller.observe()
        self.assertEqual(third["frame_sequence"], 3)
        self.assertFalse(third["same_as_previous"])
        self.assertNotEqual(third["png_sha256"], second["png_sha256"])

    def test_failed_capture_does_not_advance_frame_sequence(self):
        self.token()
        self.backend.capture_value = b""
        with self.assertRaises(GuardError):
            self.controller.observe()
        self.assertEqual(self.controller.frame_sequence, 1)

    def test_observe_only_captures_client_region(self):
        self.token()
        self.assertEqual(self.backend.events, [("capture", (100, 200, 900, 800))])

    def test_wrong_process_refuses_observation(self):
        self.backend.state = replace(self.backend.state, exe=r"C:\Chrome\chrome.exe")
        with self.assertRaisesRegex(GuardError, "exact Cobalt"):
            self.token()
        self.assertEqual(self.backend.events, [])

    def test_foreground_required_before_capture(self):
        self.backend.state = replace(self.backend.state, foreground_hwnd=99)
        with self.assertRaisesRegex(GuardError, "foreground"):
            self.token()
        self.assertEqual(self.backend.events, [])

    def test_occlusion_refuses_capture(self):
        self.backend.state = replace(self.backend.state, occluded=True)
        with self.assertRaisesRegex(GuardError, "overlaps.*transparent overlays") as error:
            self.token()
        self.assertEqual(self.backend.events, [])
        reason = self.controller._pending_reason(error.exception)
        self.assertEqual(reason['code'], 'window_guard')
        self.assertFalse(reason['input_replay_allowed'])

    def test_minimized_refuses_capture(self):
        self.backend.state = replace(self.backend.state, minimized=True)
        with self.assertRaisesRegex(GuardError, "Restore"):
            self.token()

    def test_capture_focus_race_discards_image_and_receipt(self):
        self.backend.after_capture = lambda: setattr(self.backend, "state", replace(self.backend.state, foreground_hwnd=88))
        with self.assertRaisesRegex(GuardError, "foreground"):
            self.token()
        self.assertIsNone(self.controller.receipt)

    def test_bad_capture_does_not_issue_receipt(self):
        self.backend.capture_value = b""
        with self.assertRaisesRegex(GuardError, "capture failed"):
            self.token()
        self.assertIsNone(self.controller.receipt)

    def test_click_has_client_coordinates_and_releases(self):
        token = self.token()
        result = self.controller.click(token, 20, 30)
        self.assertEqual(self.backend.events[1:], [("move", 120, 230), ("mouse_down",), ("mouse_up",)])
        self.assertEqual(self.backend.sleeps[0], CLICK_SETTLE_SECONDS)
        self.assertAlmostEqual(sum(self.backend.sleeps[1:]), CLICK_HOLD_SECONDS)
        self.assertEqual(result["settle_ms"], 500)
        self.assertEqual(result["hold_ms"], 300)
        self.assertTrue(result["input_api_accepted"])
        self.assertFalse(result["game_effect_verified"])
        self.assertNotIn("input_backend", result)

    def test_key_reply_reports_injection_not_game_success(self):
        result = self.controller.key(self.token(), "a", 100)
        self.assertEqual(result["hold_ms"], 100)
        self.assertTrue(result["input_api_accepted"])
        self.assertFalse(result["game_effect_verified"])
        self.assertIn("do not prove", result["delivery_note"])

    def test_hover_reply_reports_api_acceptance_not_game_success(self):
        result = self.controller.hover(self.token(), 1, 1)
        self.assertTrue(result["input_api_accepted"])
        self.assertFalse(result["game_effect_verified"])

    def test_hover_never_presses(self):
        self.controller.hover(self.token(), 20, 30)
        self.assertEqual(self.backend.events[1:], [("move", 120, 230)])

    def test_out_of_bounds_refuses_before_move(self):
        for x, y in [(-1, 0), (800, 0), (0, 600), (0, -1)]:
            token = self.token()
            before = len(self.backend.events)
            with self.assertRaisesRegex(GuardError, "inside"):
                self.controller.click(token, x, y)
            self.assertEqual(len(self.backend.events), before)

    def test_noninteger_point_refuses(self):
        for x in [True, 1.0, "2"]:
            with self.assertRaisesRegex(GuardError, "integer"):
                self.controller.click(self.token(), x, 0)

    def test_other_hit_target_refuses_before_move(self):
        token = self.token()
        self.backend.point_ok = False
        with self.assertRaisesRegex(GuardError, "another window"):
            self.controller.click(token, 1, 1)
        self.assertEqual(len(self.backend.events), 1)

    def test_expired_receipt_refuses(self):
        token = self.token()
        self.now += FRAME_TTL + 0.01
        with self.assertRaisesRegex(GuardError, "expired"):
            self.controller.click(token, 1, 1)

    def test_receipt_is_one_use(self):
        token = self.token()
        self.controller.key(token, "left")
        with self.assertRaisesRegex(GuardError, "unused"):
            self.controller.key(token, "right")

    def test_wrong_receipt_invalidates_real_receipt(self):
        token = self.token()
        with self.assertRaises(GuardError):
            self.controller.key("wrong", "left")
        with self.assertRaises(GuardError):
            self.controller.key(token, "left")

    def test_new_observation_invalidates_old_receipt(self):
        first = self.token()
        self.token()
        with self.assertRaises(GuardError):
            self.controller.key(first, "left")

    def test_changed_process_refuses(self):
        token = self.token()
        self.backend.state = replace(self.backend.state, pid=43)
        with self.assertRaisesRegex(GuardError, "bound game changed"):
            self.controller.key(token, "left")

    def test_changed_window_refuses(self):
        token = self.token()
        self.backend.state = replace(self.backend.state, hwnd=4321, foreground_hwnd=4321)
        with self.assertRaisesRegex(GuardError, "bound game changed"):
            self.controller.key(token, "left")

    def test_changed_geometry_refuses(self):
        token = self.token()
        self.backend.state = replace(self.backend.state, rect=(100, 200, 1000, 800))
        with self.assertRaisesRegex(GuardError, "window changed"):
            self.controller.key(token, "left")

    def test_unknown_key_and_modifiers_refuse(self):
        for key in ["win", "ctrl", "alt+tab", "vk:0x5b", "type hello"]:
            token = self.token()
            before = len(self.backend.events)
            with self.assertRaisesRegex(GuardError, "Unsupported"):
                self.controller.key(token, key)
            self.assertEqual(len(self.backend.events), before)

    def test_hold_bounds_refuse(self):
        for hold in [29, 201, True, 30.0, -1, 10000]:
            with self.assertRaisesRegex(GuardError, "30 to 200"):
                self.controller.key(self.token(), "left", hold)

    def test_unknown_key_consumes_receipt(self):
        token = self.token()
        with self.assertRaises(GuardError):
            self.controller.key(token, "not a key")
        with self.assertRaises(GuardError):
            self.controller.key(token, "left")

    def test_key_down_failure_always_releases(self):
        token = self.token()
        self.backend.fail_down = True
        with self.assertRaisesRegex(GuardError, "key down failure"):
            self.controller.key(token, "left")
        self.assertEqual(self.backend.events[-2:], [("key_down", "left"), ("key_up", "left")])

    def test_mouse_down_failure_always_releases(self):
        token = self.token()
        self.backend.fail_down = True
        with self.assertRaisesRegex(GuardError, "mouse down failure"):
            self.controller.click(token, 1, 1)
        self.assertEqual(self.backend.events[-2:], [("mouse_down",), ("mouse_up",)])

    def test_focus_loss_after_settle_prevents_click_down(self):
        token = self.token()
        self.backend.on_sleep = lambda: setattr(self.backend, "state", replace(self.backend.state, foreground_hwnd=9))
        with self.assertRaisesRegex(GuardError, "foreground"):
            self.controller.click(token, 1, 1)
        self.assertEqual(self.backend.events[1:], [("move", 101, 201)])

    def test_focus_loss_during_key_hold_releases(self):
        token = self.token()
        self.backend.on_sleep = lambda: setattr(self.backend, "state", replace(self.backend.state, foreground_hwnd=9))
        with self.assertRaisesRegex(GuardError, "foreground"):
            self.controller.key(token, "left")
        self.assertEqual(self.backend.events[-2:], [("key_down", "left"), ("key_up", "left")])

    def test_occlusion_after_settle_prevents_click_down(self):
        token = self.token()
        self.backend.on_sleep = lambda: setattr(self.backend, "state", replace(self.backend.state, occluded=True))
        with self.assertRaisesRegex(GuardError, "overlaps"):
            self.controller.click(token, 1, 1)
        self.assertEqual(self.backend.events[1:], [("move", 101, 201)])

    def test_pointer_drift_after_settle_prevents_click_down(self):
        token = self.token()
        self.backend.on_sleep = lambda: setattr(self.backend, "pointer", (50, 50))
        with self.assertRaisesRegex(GuardError, "pointer moved"):
            self.controller.click(token, 1, 1)
        self.assertEqual(self.backend.events[1:], [("move", 101, 201)])

    def test_modifier_keys_refuse_observation(self):
        self.backend.state = replace(self.backend.state, modifiers=("Alt",))
        with self.assertRaisesRegex(GuardError, "modifier keys"):
            self.token()
        self.assertEqual(self.backend.events, [])

    def test_modifier_keys_refuse_actions(self):
        for action in ("key", "click", "hover"):
            self.backend.state = replace(self.backend.state, modifiers=())
            token = self.token()
            self.backend.state = replace(self.backend.state, modifiers=("Ctrl",))
            before = len(self.backend.events)
            with self.assertRaisesRegex(GuardError, "modifier keys"):
                if action == "key":
                    self.controller.key(token, "tab")
                else:
                    getattr(self.controller, action)(token, 1, 1)
            self.assertEqual(len(self.backend.events), before)

    def test_modifier_during_settle_prevents_click_down(self):
        token = self.token()
        self.backend.on_sleep = lambda: setattr(self.backend, "state", replace(self.backend.state, modifiers=("Left Windows",)))
        with self.assertRaisesRegex(GuardError, "modifier keys"):
            self.controller.click(token, 1, 1)
        self.assertEqual(self.backend.events[1:], [("move", 101, 201)])

    def test_modifier_during_held_key_releases(self):
        token = self.token()
        self.backend.on_sleep = lambda: setattr(self.backend, "state", replace(self.backend.state, modifiers=("Alt",)))
        with self.assertRaisesRegex(GuardError, "modifier keys"):
            self.controller.key(token, "tab")
        self.assertEqual(self.backend.events[-2:], [("key_down", "tab"), ("key_up", "tab")])

    def test_modifier_during_held_click_releases(self):
        token = self.token()
        sleeps = [0]
        def changed():
            sleeps[0] += 1
            if sleeps[0] > 1:  # First sleep is pointer settling, then button hold.
                self.backend.state = replace(self.backend.state, modifiers=("Shift",))
        self.backend.on_sleep = changed
        with self.assertRaisesRegex(GuardError, "modifier keys"):
            self.controller.click(token, 1, 1)
        self.assertEqual(self.backend.events[-2:], [("mouse_down",), ("mouse_up",)])


if __name__ == "__main__":
    unittest.main()
