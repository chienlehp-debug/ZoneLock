import os
import sys
import tempfile
import time
import tkinter as tk
from typing import Any, List, Tuple
import unittest
from unittest import mock

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

import layout_engine
import lock_manager
import main as main_mod
import overlays
import presets
import tray_icon
import version
import win32_api


class _FakeTkRoot:
    """Minimal synchronous scheduler stub for testing LockManager without a GUI loop."""

    def __init__(self) -> None:
        self._next_id = 1
        self.scheduled: dict[str, tuple[int, object]] = {}

    def after(self, ms: int, fn):
        job_id = f"job_{self._next_id}"
        self._next_id += 1
        self.scheduled[job_id] = (ms, fn)
        return job_id

    def after_cancel(self, job_id: str) -> None:
        self.scheduled.pop(job_id, None)


class TestLayoutEngine(unittest.TestCase):
    def test_split_rects_clamping_tiny_area(self) -> None:
        area = win32_api.Rect(0, 0, 20, 15)
        tree = layout_engine.build_preset_tree(5)
        rects, _ = layout_engine.compute_tree_layout(tree, area, gap=8)
        self.assertEqual(len(rects), 5)
        for r in rects.values():
            self.assertGreaterEqual(r.width, 1)
            self.assertGreaterEqual(r.height, 1)

    def test_restore_hint_exact_two_child_custom_ratio(self) -> None:
        area = win32_api.Rect(0, 0, 1920, 1080)
        tree = layout_engine.SplitNode(
            "H", [0.70, 0.30], [layout_engine.LeafNode(0), layout_engine.LeafNode(1)]
        )
        hint = layout_engine.get_restore_hint(tree, 0)
        self.assertIsNotNone(hint)
        reduced = layout_engine.remove_slot_from_tree(tree, 0)
        restored = layout_engine.insert_slot_preserving_layout(
            reduced, 0, area, gap=0, restore_hint=hint
        )
        orig_rects, _ = layout_engine.compute_tree_layout(tree, area)
        rest_rects, _ = layout_engine.compute_tree_layout(restored, area)
        self.assertEqual(orig_rects[0], rest_rects[0])
        self.assertEqual(orig_rects[1], rest_rects[1])

    def test_restore_hint_exact_three_child_middle_slot(self) -> None:
        area = win32_api.Rect(0, 0, 1920, 1080)
        tree = layout_engine.SplitNode(
            "H",
            [0.25, 0.50, 0.25],
            [layout_engine.LeafNode(0), layout_engine.LeafNode(1), layout_engine.LeafNode(2)],
        )
        hint = layout_engine.get_restore_hint(tree, 1)
        self.assertIsNotNone(hint)
        reduced = layout_engine.remove_slot_from_tree(tree, 1)
        restored = layout_engine.insert_slot_preserving_layout(
            reduced, 1, area, gap=0, restore_hint=hint
        )
        orig_rects, _ = layout_engine.compute_tree_layout(tree, area)
        rest_rects, _ = layout_engine.compute_tree_layout(restored, area)
        for idx in (0, 1, 2):
            self.assertAlmostEqual(orig_rects[idx].left, rest_rects[idx].left, delta=1)
            self.assertAlmostEqual(orig_rects[idx].right, rest_rects[idx].right, delta=1)

    def test_nested_restore_hint_main_plus_two_right(self) -> None:
        area = win32_api.Rect(0, 0, 1920, 1080)
        tree = layout_engine.build_preset_tree(3, "1 Chính trái + 2 Phụ phải (55 / 45)")
        orig_rects, _ = layout_engine.compute_tree_layout(tree, area)

        # Hide main left slot (0) -> [1 / 2] expands to 100%, restore 0 -> exact full-height left column!
        hint0 = layout_engine.get_restore_hint(tree, 0)
        t_after_hide0 = layout_engine.remove_slot_from_tree(tree, 0)
        restored = layout_engine.insert_slot_preserving_layout(
            t_after_hide0, 0, area, restore_hint=hint0
        )
        rest_rects, _ = layout_engine.compute_tree_layout(restored, area)
        self.assertEqual(orig_rects, rest_rects)

        # Hide 0 then hide 1 -> restore 0 FIRST then 1 -> still reconstructs exact tree!
        hint1 = layout_engine.get_restore_hint(t_after_hide0, 1)
        t_only2 = layout_engine.remove_slot_from_tree(t_after_hide0, 1)
        r0 = layout_engine.insert_slot_preserving_layout(t_only2, 0, area, restore_hint=hint0)
        r01 = layout_engine.insert_slot_preserving_layout(r0, 1, area, restore_hint=hint1)
        r01_rects, _ = layout_engine.compute_tree_layout(r01, area)
        self.assertEqual(orig_rects, r01_rects)

    def test_nested_restore_with_new_app_opened_in_between(self) -> None:
        area = win32_api.Rect(0, 0, 1920, 1080)
        tree = layout_engine.build_preset_tree(3, "1 Chính trái + 2 Phụ phải (55 / 45)")
        hint0 = layout_engine.get_restore_hint(tree, 0)
        t_no0 = layout_engine.remove_slot_from_tree(tree, 0)
        # Open brand-new app #3 while slot 0 is hidden
        t_with3 = layout_engine.insert_slot_preserving_layout(t_no0, 3, area)
        # Restore slot 0 -> must reclaim its full-height 55% left column!
        t_restored = layout_engine.insert_slot_preserving_layout(
            t_with3, 0, area, restore_hint=hint0
        )
        rects, _ = layout_engine.compute_tree_layout(t_restored, area)
        self.assertEqual(rects[0], win32_api.Rect(0, 0, 1056, 1080))
        self.assertEqual(set(rects.keys()), {0, 1, 2, 3})

    def test_nested_2x2_out_of_order_restore(self) -> None:
        area = win32_api.Rect(0, 0, 1920, 1080)
        tree = layout_engine.build_preset_tree(4, "Lưới 2x2 đều nhau")
        hint0 = layout_engine.get_restore_hint(tree, 0)
        t1 = layout_engine.remove_slot_from_tree(tree, 0)
        hint1 = layout_engine.get_restore_hint(t1, 1)
        t2 = layout_engine.remove_slot_from_tree(t1, 1)
        # Restore 0 while 1 (its direct sibling) is also hidden -> fallback puts 0 on top half!
        r0 = layout_engine.insert_slot_preserving_layout(t2, 0, area, restore_hint=hint0)
        rects, _ = layout_engine.compute_tree_layout(r0, area)
        self.assertEqual(rects[0], win32_api.Rect(0, 0, 1920, 540))
        self.assertIsNotNone(hint1)

    def test_smart_insert_preserves_custom_ratios_and_adapts_aspect_ratio(self) -> None:
        area_16_9 = win32_api.Rect(0, 0, 1920, 1080)
        t2 = layout_engine.SplitNode(
            "H", [0.65, 0.35], [layout_engine.LeafNode(0), layout_engine.LeafNode(1)]
        )
        t3 = layout_engine.insert_slot_preserving_layout(t2, 2, area_16_9)
        rects3, _ = layout_engine.compute_tree_layout(t3, area_16_9)
        self.assertEqual(set(rects3.keys()), {0, 1, 2})
        self.assertEqual(rects3[1], win32_api.Rect(1248, 0, 1920, 1080))

        t2_eq = layout_engine.SplitNode(
            "H", [0.5, 0.5], [layout_engine.LeafNode(0), layout_engine.LeafNode(1)]
        )
        t3_eq = layout_engine.insert_slot_preserving_layout(t2_eq, 2, area_16_9)
        rects3_eq, _ = layout_engine.compute_tree_layout(t3_eq, area_16_9)
        self.assertEqual(rects3_eq[0], win32_api.Rect(0, 0, 960, 1080))
        self.assertEqual(rects3_eq[1], win32_api.Rect(960, 0, 1920, 540))
        self.assertEqual(rects3_eq[2], win32_api.Rect(960, 540, 1920, 1080))

        area_uw = win32_api.Rect(0, 0, 3440, 1440)
        t3_uw = layout_engine.insert_slot_preserving_layout(t2_eq, 2, area_uw)
        rects3_uw, _ = layout_engine.compute_tree_layout(t3_uw, area_uw)
        self.assertEqual(rects3_uw[1].height, 1440)
        self.assertEqual(rects3_uw[2].height, 1440)

    def test_divider_drag_window_resize_and_pattern_parser(self) -> None:
        area = win32_api.Rect(0, 0, 1000, 800)
        tree = layout_engine.build_preset_tree(2)
        rects, divs = layout_engine.compute_tree_layout(tree, area, gap=5)
        self.assertEqual(len(divs), 1)
        # Drag divider close to edge -> clamped by MIN_PANE_PX
        layout_engine.apply_divider_drag(divs[0], 10, gap=5)
        rects_clamped, _ = layout_engine.compute_tree_layout(tree, area, gap=5)
        self.assertGreaterEqual(rects_clamped[0].width, layout_engine.MIN_PANE_PX)

        # Resize window right edge with odd gap=5
        tree2 = layout_engine.build_preset_tree(2)
        old_rects, _ = layout_engine.compute_tree_layout(tree2, area, gap=5)
        new_r = win32_api.Rect(old_rects[0].left, old_rects[0].top, 650, old_rects[0].bottom)
        self.assertTrue(
            layout_engine.apply_window_resize_to_tree(tree2, area, 0, old_rects[0], new_r, gap=5)
        )
        updated_rects, _ = layout_engine.compute_tree_layout(tree2, area, gap=5)
        self.assertAlmostEqual(updated_rects[0].right, 650, delta=3)

        # Pattern parser & builder
        self.assertEqual(layout_engine.parse_split_pattern("1+2+1", 4), [1, 2, 1])
        self.assertIsNone(layout_engine.parse_split_pattern("1+2", 4))
        self.assertIsNone(layout_engine.parse_split_pattern("0+4", 4))
        pat_tree = layout_engine.build_pattern_tree([10, 20, 30], [1, 2], major_orientation="V")
        self.assertEqual(layout_engine.collect_tree_slots(pat_tree), [10, 20, 30])

    def test_merge_layout_trees_preserves_all_slots(self) -> None:
        t1 = layout_engine.build_preset_tree_for_slots([0, 1])
        t2 = layout_engine.build_preset_tree_for_slots([2, 3, 4])
        merged = layout_engine.merge_layout_trees([t1, t2])
        rects, _ = layout_engine.compute_tree_layout(merged, win32_api.Rect(0, 0, 1920, 1080))
        self.assertEqual(set(rects.keys()), {0, 1, 2, 3, 4})


class TestPresetsAndWin32Helpers(unittest.TestCase):
    def test_atomic_preset_and_session_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p_file = os.path.join(tmp, "presets.json")
            with mock.patch.object(presets, "get_presets_file_path", return_value=p_file):
                tree = layout_engine.build_preset_tree(3)
                preset = presets.WorkspacePreset(
                    name="Work",
                    monitor_device="DISPLAY1",
                    gap=6,
                    tree=tree,
                    slots=[
                        presets.PresetSlotRule(0, "code.exe", "", "VS Code", True, "DISPLAY1")
                    ],
                )
                presets.upsert_preset(preset)
                loaded = presets.load_all_presets()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0].name, "Work")
                self.assertEqual(loaded[0].gap, 6)

                presets.save_last_session({"version": "1.06", "was_locked": True})
                sess = presets.load_last_session()
                self.assertIsNotNone(sess)
                self.assertTrue(sess["was_locked"])

    def test_deserialize_tree_validation(self) -> None:
        with self.assertRaises(ValueError):
            presets.deserialize_tree({"type": "split", "orientation": "X", "weights": [1], "children": []})
        node = presets.deserialize_tree(
            {
                "type": "split",
                "orientation": "H",
                "weights": [0.5],
                "children": [{"type": "leaf", "slot_index": 0}, {"type": "leaf", "slot_index": 1}],
            }
        )
        self.assertIsInstance(node, layout_engine.SplitNode)
        self.assertEqual(len(node.weights), 2)

    def test_tileable_style_and_mutex(self) -> None:
        self.assertFalse(win32_api._is_tileable_style(win32_api.WS_CHILD, "Button"))
        self.assertFalse(win32_api._is_tileable_style(win32_api.WS_POPUP, "Chrome_WidgetWin_1"))
        self.assertFalse(win32_api._is_tileable_style(0, "#32770"))
        self.assertTrue(win32_api._is_tileable_style(win32_api.WS_POPUP | win32_api.WS_THICKFRAME, "Chrome_WidgetWin_1"))
        self.assertTrue(win32_api._is_tileable_style(win32_api.WS_CAPTION | win32_api.WS_THICKFRAME, "Notepad"))

        mname = f"ZoneLock_UnitTest_Mutex_{os.getpid()}"
        h1 = win32_api.acquire_single_instance_mutex(mname)
        self.assertIsNotNone(h1)
        h2 = win32_api.acquire_single_instance_mutex(mname)
        self.assertIsNone(h2)
        win32_api.release_single_instance_mutex(h1)
        h3 = win32_api.acquire_single_instance_mutex(mname)
        self.assertIsNotNone(h3)
        win32_api.release_single_instance_mutex(h3)

    def test_batch_move_detects_uipi_when_top_left_matches(self) -> None:
        # Target width=400, height=1080 at (0,0), but window stays width=960 at (0,0) and single SetWindowPos fails UIPI
        target = win32_api.Rect(0, 0, 400, 1080)
        fake_rect = win32_api.wintypes.RECT(0, 0, 960, 1080)

        def fake_get_rect(_hwnd, ptr):
            obj = win32_api.ctypes.cast(ptr, win32_api.ctypes.POINTER(win32_api.wintypes.RECT)).contents
            obj.left, obj.top, obj.right, obj.bottom = fake_rect.left, fake_rect.top, fake_rect.right, fake_rect.bottom
            return True

        with mock.patch.object(win32_api.user32, "IsWindow", return_value=True), \
             mock.patch.object(win32_api.user32, "IsWindowVisible", return_value=True), \
             mock.patch.object(win32_api.user32, "IsIconic", return_value=False), \
             mock.patch.object(win32_api.user32, "IsZoomed", return_value=False), \
             mock.patch.object(win32_api.user32, "MonitorFromWindow", return_value=1), \
             mock.patch.object(win32_api.user32, "MonitorFromRect", return_value=1), \
             mock.patch.object(win32_api, "get_invisible_border_offsets_cached", return_value=(0, 0, 0, 0)), \
             mock.patch.object(win32_api.user32, "BeginDeferWindowPos", return_value=123), \
             mock.patch.object(win32_api.user32, "DeferWindowPos", return_value=123), \
             mock.patch.object(win32_api.user32, "EndDeferWindowPos", return_value=True), \
             mock.patch.object(win32_api.user32, "GetWindowRect", side_effect=fake_get_rect), \
             mock.patch.object(win32_api, "_set_window_pos_checked", return_value=(False, "Cần chạy quyền Administrator (UIPI chặn)")):
            res = win32_api.batch_move_windows_quick([(8888, target)])
            self.assertFalse(res[8888].success)
            self.assertIn("Administrator", res[8888].error_reason)

    def test_autostart_command_does_not_corrupt_path(self) -> None:
        with mock.patch.object(sys, "frozen", False, create=True), \
             mock.patch.object(sys, "executable", r"C:\tools\python.exe_dir\python.exe"), \
             mock.patch("os.path.isfile", return_value=False):
            cmd = win32_api._get_autostart_command()
            self.assertIn(r"C:\tools\python.exe_dir\python.exe", cmd)

    def test_compute_span_rect_horizontal_vertical_and_empty(self) -> None:
        self.assertEqual(
            win32_api.compute_span_rect([], use_work_area=True),
            win32_api.Rect(0, 0, 1920, 1080),
        )
        m1 = win32_api.MonitorInfo(
            1, 1, "DISPLAY1",
            win32_api.Rect(0, 0, 1920, 1080),
            win32_api.Rect(0, 0, 1920, 1040),
            True, 100,
        )
        m2_left = win32_api.MonitorInfo(
            2, 2, "DISPLAY2",
            win32_api.Rect(-1920, -200, 0, 880),
            win32_api.Rect(-1920, -200, 0, 840),
            False, 100,
        )
        span_wa = win32_api.compute_span_rect([m1, m2_left], use_work_area=True)
        self.assertEqual(span_wa, win32_api.Rect(-1920, -200, 1920, 1040))
        span_full = win32_api.compute_span_rect([m1, m2_left], use_work_area=False)
        self.assertEqual(span_full, win32_api.Rect(-1920, -200, 1920, 1080))


class TestLockManagerStateMachine(unittest.TestCase):
    def _make_lm(self):
        root = _FakeTkRoot()
        events_log: List[Tuple[Any, ...]] = []
        lm = lock_manager.LockManager(
            tk_root=root,
            on_slot_hidden=lambda s: events_log.append(("hidden", s.slot_index)),
            on_slot_unhidden=lambda s: events_log.append(("unhidden", s.slot_index)),
            on_slot_closed=lambda s: events_log.append(("closed", s.slot_index)),
            on_slot_maximized=lambda s: events_log.append(("max", s.slot_index)),
            on_slot_unmaximized=lambda s: events_log.append(("unmax", s.slot_index)),
            on_slot_resized=lambda s, r, live: events_log.append(("resized", s.slot_index, live)),
            on_slot_moved_monitor=lambda s, r: False,
            on_new_window_opened=lambda w: events_log.append(("new_single", w.hwnd)) or True,
            on_panic_unlock=lambda: events_log.append(("panic", 0)),
            on_status=lambda m: None,
            on_new_windows_opened=lambda ws: events_log.append(("new_batch", [w.hwnd for w in ws])) or [True] * len(ws),
        )
        return lm, root, events_log

    def test_pending_candidate_stabilization_and_batching(self) -> None:
        lm, _root, log = self._make_lm()
        lm.active = True
        lm.auto_add_enabled = True

        lm._queue.put(("CANDIDATE", 1001))
        lm._queue.put(("CANDIDATE", 1002))

        fake_win1 = win32_api.WindowInfo(1001, 10, "app1.exe", "", "App 1", "Cls", False)
        fake_win2 = win32_api.WindowInfo(1002, 11, "app2.exe", "", "App 2", "Cls", False)

        with mock.patch.object(win32_api, "is_left_mouse_down", return_value=False), \
             mock.patch.object(win32_api, "inspect_window_candidate") as m_inspect, \
             mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False):

            lm._process_events()
            self.assertEqual(len(lm._pending_candidates), 2)
            self.assertEqual(log, [])

            for k in list(lm._pending_candidates.keys()):
                lm._pending_candidates[k] = (0.0, 9999999999.0)
            m_inspect.side_effect = [("PENDING", None), ("READY", fake_win2)]
            lm._flush_pending_candidates()
            self.assertEqual(log, [("new_batch", [1002])])
            self.assertIn(1001, lm._pending_candidates)

            lm._pending_candidates[1001] = (0.0, 9999999999.0)
            m_inspect.side_effect = [("READY", fake_win1)]
            lm._flush_pending_candidates()
            self.assertEqual(log[-1], ("new_batch", [1001]))
            self.assertEqual(len(lm._pending_candidates), 0)

    def test_hide_and_unhide_transitions(self) -> None:
        lm, _root, log = self._make_lm()
        lm.active = True
        slot = lock_manager.LockedSlot(
            slot_index=0,
            rect=win32_api.Rect(0, 0, 960, 1080),
            hwnd=5001,
            process_name="zalo.exe",
            exe_path="",
            title="Zalo",
            state="ACTIVE",
        )
        lm.add_slot(slot)

        lm._queue.put(("HIDE", 5001))
        with mock.patch.object(win32_api, "is_left_mouse_down", return_value=False), \
             mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=False):
            lm._process_events()
            self.assertEqual(slot.state, "MINIMIZED")
            self.assertEqual(log, [("hidden", 0)])

        lm._queue.put(("SHOW", 5001))
        with mock.patch.object(win32_api, "is_left_mouse_down", return_value=False), \
             mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
             mock.patch.object(win32_api, "is_window_maximized", return_value=False):
            lm._process_events()
            self.assertEqual(slot.state, "ACTIVE")
            self.assertEqual(log[-1], ("unhidden", 0))

        # HIDE followed immediately by SHOW in same tick must NOT trigger phantom hidden!
        log.clear()
        lm._queue.put(("HIDE", 5001))
        lm._queue.put(("SHOW", 5001))
        with mock.patch.object(win32_api, "is_left_mouse_down", return_value=False), \
             mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
             mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
             mock.patch.object(win32_api, "get_extended_frame_rect", return_value=slot.rect):
            lm._process_events()
            self.assertEqual(slot.state, "ACTIVE")
            self.assertEqual(log, [])

    def test_min_size_constraint_prevents_infinite_enforcement(self) -> None:
        lm, _root, _log = self._make_lm()
        slot = lock_manager.LockedSlot(
            slot_index=0,
            rect=win32_api.Rect(0, 0, 300, 1080),
            hwnd=6001,
            process_name="settings.exe",
            exe_path="",
            title="Settings",
            state="ACTIVE",
        )
        lm.add_slot(slot)

        clamped_rect = win32_api.Rect(0, 0, 500, 1080)
        slot.record_move_result(
            win32_api.MoveResult(6001, True, min_size_warning=True, actual_rect=clamped_rect)
        )
        self.assertEqual(slot.effective_min_w, 500)

        with mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
             mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
             mock.patch.object(win32_api, "get_extended_frame_rect", return_value=clamped_rect), \
             mock.patch.object(win32_api, "move_window_exact") as m_move:
            lm._enforce_slot_rect(slot, force=False)
            m_move.assert_not_called()

    def test_cross_monitor_dpi_and_frozen_and_startup_grace(self) -> None:
        lm, _root, log = self._make_lm()
        lm.active = True
        slot = lock_manager.LockedSlot(
            slot_index=0,
            rect=win32_api.Rect(0, 0, 960, 1080),
            hwnd=7001,
            process_name="chrome.exe",
            exe_path="",
            title="Chrome",
            state="ACTIVE",
            startup_grace_until=time.monotonic() + 5.0,
        )
        lm.add_slot(slot)

        # 1) During startup grace, self-maximizing must enforce rect instead of entering MAXIMIZED
        lm._queue.put(("LOC", 7001))
        ok_res = win32_api.MoveResult(7001, True, actual_rect=slot.rect)
        with mock.patch.object(win32_api, "is_left_mouse_down", return_value=False), \
             mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
             mock.patch.object(win32_api, "is_window_maximized", return_value=True), \
             mock.patch.object(win32_api, "move_window_exact", return_value=ok_res) as m_move:
            lm._process_events()
            self.assertEqual(slot.state, "ACTIVE")
            m_move.assert_called_once()

        # 2) Cross-monitor DPI resize during drag must NOT distort old monitor's layout
        slot.startup_grace_until = 0.0
        slot.last_enforced_at = 0.0
        lm._queue.put(("LOC", 7001))
        dpi_scaled_rect = win32_api.Rect(2000, 100, 3440, 1720)
        with mock.patch.object(win32_api, "is_left_mouse_down", return_value=True), \
             mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
             mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
             mock.patch.object(win32_api, "get_extended_frame_rect", return_value=dpi_scaled_rect), \
             mock.patch.object(win32_api, "is_same_monitor_for_window_and_rect", return_value=False):
            lm._process_events()
            self.assertNotIn(("resized", 0, True), log)

        # 3) Layout frozen -> no live resize, snaps back on MOVEEND
        lm.layout_frozen = True
        lm._queue.put(("MOVEEND", 7001))
        with mock.patch.object(win32_api, "is_left_mouse_down", return_value=False), \
             mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
             mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
             mock.patch.object(win32_api, "get_extended_frame_rect", return_value=win32_api.Rect(0, 0, 700, 1080)), \
             mock.patch.object(win32_api, "move_window_exact", return_value=ok_res) as m_move:
            lm._process_events()
            m_move.assert_called_once()

        # 4) Relaunch timeout triggers on_slot_closed
        closed_slot = lock_manager.LockedSlot(
            slot_index=9, rect=win32_api.Rect(0, 0, 500, 500), hwnd=0,
            process_name="missing.exe", exe_path="", title="", state="CLOSED",
        )
        lm.add_slot(closed_slot)
        lm._relaunch_targets[9] = "missing.exe"
        lm._watch_relaunched_app(9, "missing.exe", set(), deadline=0.0)
        self.assertIn(("closed", 9), log)

    def test_span_live_resize_cross_monitor_and_max_size_clamp(self) -> None:
        lm, _root, log = self._make_lm()
        lm.active = True
        slot = lock_manager.LockedSlot(
            slot_index=0,
            rect=win32_api.Rect(0, 0, 3840, 1040),
            hwnd=7100,
            process_name="excel.exe",
            exe_path="",
            title="Excel",
            state="ACTIVE",
            is_span=True,
        )
        lm.add_slot(slot)

        # 1) Max-size clamp recorded by move result stops infinite enforcement loop
        max_clamped = win32_api.Rect(0, 0, 2560, 1040)
        slot.record_move_result(
            win32_api.MoveResult(7100, True, min_size_warning=False, actual_rect=max_clamped)
        )
        self.assertEqual(slot.effective_max_w, 2560)
        with mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
             mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
             mock.patch.object(win32_api, "get_extended_frame_rect", return_value=max_clamped), \
             mock.patch.object(win32_api, "move_window_exact") as m_move:
            lm._enforce_slot_rect(slot, force=False)
            m_move.assert_not_called()

        # 2) Live resize in Span mode works even when window center shifts to second monitor
        slot.reset_min_size_cache()
        slot.rect = win32_api.Rect(0, 0, 1920, 1040)
        lm._queue.put(("LOC", 7100))
        resized_rect = win32_api.Rect(0, 0, 2600, 1040)
        with mock.patch.object(win32_api, "is_left_mouse_down", return_value=True), \
             mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
             mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
             mock.patch.object(win32_api, "get_extended_frame_rect", return_value=resized_rect), \
             mock.patch.object(win32_api, "is_same_monitor_for_window_and_rect", return_value=False):
            lm._process_events()
            self.assertIn(("resized", 0, True), log)


class TestAppMultiMonitorPresetAndEditIntegration(unittest.TestCase):
    @staticmethod
    def _cleanup_app(app) -> None:
        if app is None:
            return
        try:
            lock_mgr = getattr(app, "lock_manager", None)
            if lock_mgr is not None and getattr(lock_mgr, "active", False):
                app.unlock_all(silent=True)
        finally:
            tray = getattr(app, "tray", None)
            if tray is not None:
                tray.stop()

    def test_multi_monitor_preset_fallback_merges_without_overwriting(self) -> None:
        # Build a 2-monitor preset (slot 0 on DISPLAY1, slot 1 on DISPLAY2)
        t1 = layout_engine.LeafNode(0)
        t2 = layout_engine.LeafNode(1)
        preset = presets.WorkspacePreset(
            name="Dual",
            monitor_device=main_mod.MULTI_MONITOR_TAG,
            gap=0,
            tree=t1,
            monitor_trees={"DISPLAY1": t1, "DISPLAY2": t2},
            slots=[
                presets.PresetSlotRule(0, "a.exe", "", "A", False, "DISPLAY1"),
                presets.PresetSlotRule(1, "b.exe", "", "B", False, "DISPLAY2"),
            ],
        )

        root = tk.Tk()
        root.withdraw()
        try:
            only_mon = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            fake_wins = [
                win32_api.WindowInfo(101, 10, "a.exe", "", "A", "Cls", False),
                win32_api.WindowInfo(102, 11, "b.exe", "", "B", "Cls", False),
            ]
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[only_mon]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=fake_wins), \
                 mock.patch.object(presets, "load_all_presets", return_value=[preset]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.saved_preset_var.set("Dual")
                    app.load_and_lock_preset()
                    # Both slots 0 and 1 MUST survive in monitor 1's merged tree!
                    slots_in_tree = layout_engine.collect_tree_slots(app.current_monitor_trees[1])
                    self.assertEqual(set(slots_in_tree), {0, 1})
                    self.assertEqual(set(app.lock_manager.slots.keys()), {0, 1})
                    app.unlock_all(silent=True)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_edit_overlay_preserves_slot_ids_and_restore_hints_with_minimized_slot(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            only_mon = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            fake_wins = [
                win32_api.WindowInfo(201, 10, "a.exe", "", "A", "Cls", False),
                win32_api.WindowInfo(202, 11, "b.exe", "", "B", "Cls", False),
                win32_api.WindowInfo(203, 12, "c.exe", "", "C", "Cls", False),
            ]
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[only_mon]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=fake_wins), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
                 mock.patch.object(win32_api, "get_extended_frame_rect", return_value=None):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.selected_hwnds = [201, 202, 203]
                    app.apply_tiling(lock=True)
                    app._toggle_slot_shield(0)

                    # Hide slot 2 (C) -> saves restore_hint referencing (0, 1)
                    slot2 = app.lock_manager.slots[2]
                    slot2.state = "MINIMIZED"
                    app._on_slot_hidden(slot2)
                    self.assertIn(2, app.slot_restore_hints)

                    # Open EditLayoutOverlay -> swap slot 0 and slot 1, then confirm
                    app._open_edit_overlay_from_lock()
                    self.assertIsNotNone(app.edit_overlay)
                    ov = app.edit_overlay
                    ov.slot_orig_map[0], ov.slot_orig_map[1] = ov.slot_orig_map[1], ov.slot_orig_map[0]
                    ov._finish(lock=True)

                    # Original slot IDs 0 and 1 MUST be preserved (not renumbered to 3, 4)!
                    self.assertEqual(set(app.lock_manager.slots.keys()), {0, 1, 2})
                    self.assertIn(0, app.shielded_slots)
                    self.assertEqual(set(layout_engine.collect_tree_slots(app.current_monitor_trees[1])), {0, 1})
                    # Restore slot 2 -> hint must cleanly re-insert slot 2 without KeyError!
                    slot2_now = app.lock_manager.slots[2]
                    slot2_now.state = "ACTIVE"
                    app._on_slot_unhidden(slot2_now)
                    self.assertEqual(set(layout_engine.collect_tree_slots(app.current_monitor_trees[1])), {0, 1, 2})

                    app.unlock_all(silent=True)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_auto_add_uipi_blocked_app_rolls_back_and_ignores_hwnd(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            only_mon = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            win_normal = win32_api.WindowInfo(301, 10, "notepad.exe", "", "Notepad", "Cls", False)
            win_admin = win32_api.WindowInfo(302, 11, "admin_tool.exe", "", "Admin Tool", "Cls", False)

            def fake_move(hwnd, r, quick=False, **_kw):
                if hwnd == 302:
                    return win32_api.MoveResult(hwnd, False, "Cần chạy quyền Administrator (UIPI chặn)")
                return win32_api.MoveResult(hwnd, True, actual_rect=r)

            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[only_mon]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[win_normal]), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=fake_move), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
                 mock.patch.object(win32_api, "get_extended_frame_rect", return_value=win32_api.Rect(0, 0, 800, 600)):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.selected_hwnds = [301]
                    app.apply_tiling(lock=True)

                    # Simulate auto-add encountering elevated Admin window 302
                    app.lock_manager._pending_candidates[302] = (0.0, 9999999999.0)
                    with mock.patch.object(win32_api, "inspect_window_candidate", return_value=("READY", win_admin)):
                        app.lock_manager._flush_pending_candidates()

                    # Slot for 302 must be rolled back, tree stays [0], and 302 added to ignored!
                    self.assertEqual(layout_engine.collect_tree_slots(app.current_monitor_trees[1]), [0])
                    self.assertEqual(set(app.lock_manager.slots.keys()), {0})
                    self.assertIn(302, app.lock_manager.get_ignored_hwnds())

                    app.unlock_all(silent=True)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_unplug_monitor_cleans_shields_and_patterns_before_session_save(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            mon2 = win32_api.MonitorInfo(
                2, 2, "DISPLAY2", win32_api.Rect(1920, 0, 3840, 1080), win32_api.Rect(1920, 0, 3840, 1040), False, 100
            )
            saved_payloads = []
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1, mon2]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[]), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session", side_effect=lambda p: saved_payloads.append(p)):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.custom_screen_patterns[1] = ("V", "1+1")
                    app.custom_screen_patterns[2] = ("H", "2+1")
                    app.shielded_monitors.add(2)

                    # Unplug mon2
                    with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]):
                        app._apply_display_change()
                        app._save_last_session(was_locked=False)

                    self.assertNotIn(2, app.shielded_monitors)
                    self.assertNotIn(2, app.custom_screen_patterns)
                    self.assertEqual(app.custom_screen_patterns.get(1), ("V", "1+1"))
                    self.assertEqual(saved_payloads[-1]["shielded_monitor_devices"], [])
                    self.assertEqual(saved_payloads[-1]["custom_screen_patterns"], {"DISPLAY1": ["V", "1+1"]})
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_edit_apply_only_preserves_custom_tree_and_clears_shields(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            only_mon = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            fake_wins = [
                win32_api.WindowInfo(401, 10, "a.exe", "", "A", "Cls", False),
                win32_api.WindowInfo(402, 11, "b.exe", "", "B", "Cls", False),
            ]
            saved_payloads = []
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[only_mon]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=fake_wins), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session", side_effect=lambda p: saved_payloads.append(p)), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.selected_hwnds = [401, 402]
                    app.apply_tiling(lock=True)
                    app._toggle_monitor_shield(1)

                    # Open Edit -> drag divider to ~70/30 -> click "Chỉ áp dụng" (lock=False)
                    app._open_edit_overlay_from_lock()
                    ov = app.edit_overlay
                    assert ov is not None
                    layout_engine.apply_divider_drag(ov.dividers_by_mon[1][0], 1344, gap=0)
                    ov._finish(lock=False)

                    self.assertFalse(app.lock_manager.active)
                    self.assertEqual(len(app.shielded_monitors), 0)
                    self.assertFalse(saved_payloads[-1]["was_locked"])
                    saved_tree = saved_payloads[-1]["monitor_trees"]["DISPLAY1"]
                    self.assertAlmostEqual(saved_tree["weights"][0], 0.70, delta=0.02)

                    # Simulating _quit_app calling _save_last_session() without explicit_* must STILL preserve 70/30!
                    app._save_last_session(was_locked=False)
                    quit_tree = saved_payloads[-1]["monitor_trees"]["DISPLAY1"]
                    self.assertAlmostEqual(quit_tree["weights"][0], 0.70, delta=0.02)

                    # Picking standard preset clears stale custom_screen_patterns & unlocked custom trees
                    app.custom_screen_patterns[1] = ("V", "1+1")
                    app._on_preset_combo_selected()
                    self.assertNotIn(1, app.custom_screen_patterns)
                    self.assertIsNone(app._unlocked_custom_trees)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_edit_move_slot_to_second_monitor_syncs_multi_mode(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            mon2 = win32_api.MonitorInfo(
                2, 2, "DISPLAY2", win32_api.Rect(1920, 0, 3840, 1080), win32_api.Rect(1920, 0, 3840, 1040), False, 100
            )
            fake_wins = [
                win32_api.WindowInfo(501, 10, "a.exe", "", "A", "Cls", False),
                win32_api.WindowInfo(502, 11, "b.exe", "", "B", "Cls", False),
            ]
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1, mon2]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=fake_wins), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.monitor_var.set(mon1.display_label)
                    app._on_monitor_mode_changed()
                    app.selected_hwnds = [501, 502]
                    app.apply_tiling(lock=True)

                    app._open_edit_overlay_from_lock()
                    ov = app.edit_overlay
                    assert ov is not None
                    ov._move_slot_to_monitor(1, 2)
                    ov._finish(lock=False)

                    self.assertTrue(app._is_multi_monitor_mode())
                    self.assertEqual(app.hwnd_monitor_map[502], 2)
                    app.refresh_windows()
                    self.assertEqual(app.hwnd_monitor_map[502], 2)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_span_mode_single_app_autoadd_preset_session_and_unplug(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            mon2 = win32_api.MonitorInfo(
                2, 2, "DISPLAY2", win32_api.Rect(1920, 0, 3840, 1080), win32_api.Rect(1920, 0, 3840, 1040), False, 100
            )
            win1 = win32_api.WindowInfo(601, 10, "code.exe", "", "VS Code", "Cls", False)
            win2 = win32_api.WindowInfo(602, 11, "chrome.exe", "", "Chrome", "Cls", False)
            saved_payloads = []
            saved_presets_store = []

            def fake_upsert(p):
                saved_presets_store[:] = [x for x in saved_presets_store if x.name != p.name] + [p]
                return list(saved_presets_store)

            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1, mon2]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[win1]), \
                 mock.patch.object(presets, "load_all_presets", side_effect=lambda: list(saved_presets_store)), \
                 mock.patch.object(presets, "upsert_preset", side_effect=fake_upsert), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session", side_effect=lambda p: saved_payloads.append(p)), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
                 mock.patch.object(win32_api, "get_extended_frame_rect", return_value=win32_api.Rect(0, 0, 1920, 1040)):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.monitor_var.set(app._span_monitor_label())
                    app._on_monitor_mode_changed()
                    self.assertTrue(app._is_span_mode())

                    # 1) Single app spans across all monitors (0..3840)
                    app.selected_hwnds = [601]
                    app.apply_tiling(lock=True)
                    slot0 = app.lock_manager.slots[0]
                    self.assertEqual(slot0.rect, win32_api.Rect(0, 0, 3840, 1040))
                    self.assertTrue(slot0.is_span)
                    self.assertEqual(app.slot_monitor_map[0], main_mod.SPAN_MONITOR_ID)
                    self.assertEqual(saved_payloads[-1]["monitor_mode"], "span")
                    self.assertIn(main_mod.SPAN_MONITOR_TAG, saved_payloads[-1]["monitor_trees"])

                    # Dragging across monitor boundary must NOT split out of Span mode
                    self.assertFalse(
                        app._on_slot_moved_monitor(slot0, win32_api.Rect(1920, 0, 3840, 1040))
                    )

                    # 2) Auto-add second app inserts into the unified Span tree
                    app.lock_manager._pending_candidates[602] = (0.0, 9999999999.0)
                    with mock.patch.object(win32_api, "inspect_window_candidate", return_value=("READY", win2)):
                        app.lock_manager._flush_pending_candidates()
                    self.assertEqual(
                        set(layout_engine.collect_tree_slots(app.current_monitor_trees[main_mod.SPAN_MONITOR_ID])),
                        {0, 1},
                    )
                    self.assertTrue(app.lock_manager.slots[1].is_span)

                    # 3) Save and reload Span preset
                    fake_dlg = mock.Mock(result="SpanWork")
                    with mock.patch.object(main_mod, "_PresetNameDialog", return_value=fake_dlg):
                        app.save_current_preset()
                    self.assertEqual(saved_presets_store[-1].monitor_device, main_mod.SPAN_MONITOR_TAG)

                    with mock.patch.object(win32_api, "scan_open_windows", return_value=[win1, win2]):
                        app.saved_preset_var.set("SpanWork")
                        app.load_and_lock_preset()
                    self.assertTrue(app._is_span_mode())
                    self.assertIn(main_mod.SPAN_MONITOR_ID, app.current_monitor_trees)
                    self.assertEqual(set(app.lock_manager.slots.keys()), {0, 1})

                    # 4) Unplugging mon2 collapses Span layout safely onto mon1
                    with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]):
                        app._apply_display_change()
                    self.assertNotIn(main_mod.SPAN_MONITOR_ID, app.current_monitor_trees)
                    self.assertEqual(set(layout_engine.collect_tree_slots(app.current_monitor_trees[1])), {0, 1})
                    self.assertFalse(app.lock_manager.slots[0].is_span)

                    app.unlock_all(silent=True)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_restore_last_session_in_span_mode(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            mon2 = win32_api.MonitorInfo(
                2, 2, "DISPLAY2", win32_api.Rect(1920, 0, 3840, 1080), win32_api.Rect(1920, 0, 3840, 1040), False, 100
            )
            win1 = win32_api.WindowInfo(651, 10, "code.exe", "", "VS Code", "Cls", False)
            session_data = {
                "version": "1.06",
                "monitor_mode": "span",
                "gap": 0,
                "was_locked": True,
                "custom_screen_patterns": {},
                "shielded_monitor_devices": [main_mod.SPAN_MONITOR_TAG],
                "monitor_trees": {main_mod.SPAN_MONITOR_TAG: {"type": "leaf", "slot_index": 0}},
                "slots": [
                    {
                        "slot_index": 0,
                        "monitor_device": main_mod.SPAN_MONITOR_TAG,
                        "process_name": "code.exe",
                        "exe_path": "",
                        "title": "VS Code",
                        "shielded": True,
                    }
                ],
            }
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1, mon2]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[win1]), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=session_data), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    self.assertTrue(app._is_span_mode())
                    self.assertTrue(app.lock_manager.active)
                    self.assertEqual(app.lock_manager.slots[0].rect, win32_api.Rect(0, 0, 3840, 1040))
                    self.assertIn(main_mod.SPAN_MONITOR_ID, app.shielded_monitors)
                    self.assertIn(0, app.shielded_slots)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_span_minimize_all_then_autoadd_and_unlock_shield_reset(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            mon2 = win32_api.MonitorInfo(
                2, 2, "DISPLAY2", win32_api.Rect(1920, 0, 3840, 1080), win32_api.Rect(1920, 0, 3840, 1040), False, 100
            )
            win1 = win32_api.WindowInfo(701, 10, "a.exe", "", "A", "Cls", False)
            win2 = win32_api.WindowInfo(702, 11, "b.exe", "", "B", "Cls", False)
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1, mon2]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[win1]), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
                 mock.patch.object(win32_api, "get_extended_frame_rect", return_value=win32_api.Rect(0, 0, 1920, 1040)):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.monitor_var.set(app._span_monitor_label())
                    app._on_monitor_mode_changed()
                    app.selected_hwnds = [701]
                    app.apply_tiling(lock=True)

                    # Hide the only slot -> Span tree becomes None, _active_span_mode stays True
                    slot0 = app.lock_manager.slots[0]
                    slot0.state = "MINIMIZED"
                    app._on_slot_hidden(slot0)
                    self.assertIsNone(app.current_monitor_trees[main_mod.SPAN_MONITOR_ID])

                    # Auto-add new window must still target SPAN_MONITOR_ID (0), NOT mon1 (1)!
                    app.lock_manager._pending_candidates[702] = (0.0, 9999999999.0)
                    with mock.patch.object(win32_api, "inspect_window_candidate", return_value=("READY", win2)):
                        app.lock_manager._flush_pending_candidates()
                    self.assertNotIn(1, app.current_monitor_trees)
                    self.assertEqual(app.slot_monitor_map[1], main_mod.SPAN_MONITOR_ID)
                    self.assertTrue(app.lock_manager.slots[1].is_span)

                    # Unhide slot 0 -> both 0 and 1 live inside Span tree without overlap!
                    slot0.state = "ACTIVE"
                    app._on_slot_unhidden(slot0)
                    self.assertEqual(
                        set(layout_engine.collect_tree_slots(app.current_monitor_trees[main_mod.SPAN_MONITOR_ID])),
                        {0, 1},
                    )

                    # Unlock and switch to mon1 -> shield checkboxes must reset from Span to {1, 2}
                    app.unlock_all(silent=False)
                    app.monitor_var.set(mon1.display_label)
                    app._on_monitor_mode_changed()
                    self.assertEqual(set(app.monitor_shield_vars.keys()), {1, 2})
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_span_uipi_rollback_and_single_monitor_preset_fallback(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            mon2 = win32_api.MonitorInfo(
                2, 2, "DISPLAY2", win32_api.Rect(1920, 0, 3840, 1080), win32_api.Rect(1920, 0, 3840, 1040), False, 100
            )
            win1 = win32_api.WindowInfo(711, 10, "a.exe", "", "A", "Cls", False)
            win_admin = win32_api.WindowInfo(712, 11, "admin.exe", "", "Admin", "Cls", False)

            span_preset = presets.WorkspacePreset(
                name="SpanPreset",
                monitor_device=main_mod.SPAN_MONITOR_TAG,
                gap=0,
                tree=layout_engine.LeafNode(0),
                slots=[presets.PresetSlotRule(0, "a.exe", "", "A", False, main_mod.SPAN_MONITOR_TAG)],
            )

            def fake_move(hwnd, r, quick=False, **_kw):
                if hwnd == 712:
                    return win32_api.MoveResult(hwnd, False, "Cần chạy quyền Administrator (UIPI chặn)")
                return win32_api.MoveResult(hwnd, True, actual_rect=r)

            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1, mon2]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[win1]), \
                 mock.patch.object(presets, "load_all_presets", return_value=[span_preset]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=fake_move), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
                 mock.patch.object(win32_api, "get_extended_frame_rect", return_value=win32_api.Rect(0, 0, 800, 600)):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.monitor_var.set(app._span_monitor_label())
                    app._on_monitor_mode_changed()
                    app.selected_hwnds = [711]
                    app.apply_tiling(lock=True)

                    app.lock_manager._pending_candidates[712] = (0.0, 9999999999.0)
                    with mock.patch.object(win32_api, "inspect_window_candidate", return_value=("READY", win_admin)):
                        app.lock_manager._flush_pending_candidates()
                    self.assertEqual(
                        layout_engine.collect_tree_slots(app.current_monitor_trees[main_mod.SPAN_MONITOR_ID]),
                        [0],
                    )
                    self.assertIn(712, app.lock_manager.get_ignored_hwnds())

                    # Load __SPAN__ preset when only 1 monitor is connected -> falls back to mon1 & syncs selected_hwnds
                    app.unlock_all(silent=True)
                    app.selected_hwnds = []
                    with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]):
                        app.saved_preset_var.set("SpanPreset")
                        app.load_and_lock_preset()
                    self.assertFalse(app._is_span_mode())
                    self.assertIn(1, app.current_monitor_trees)
                    self.assertEqual(app.selected_hwnds, [711])
                    self.assertEqual(app.hwnd_monitor_map.get(711), 1)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_pattern_selector_sync_and_unplug_preserves_span_ratios(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            mon2 = win32_api.MonitorInfo(
                2, 2, "DISPLAY2", win32_api.Rect(1920, 0, 3840, 1080), win32_api.Rect(1920, 0, 3840, 1040), False, 100
            )
            win1 = win32_api.WindowInfo(721, 10, "a.exe", "", "A", "Cls", False)
            win2 = win32_api.WindowInfo(722, 11, "b.exe", "", "B", "Cls", False)
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1, mon2]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[win1, win2]), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    # Switching Span -> Multi resets screen_target_var away from "Span (Tất cả)"
                    app.monitor_var.set(app._span_monitor_label())
                    app._on_monitor_mode_changed()
                    self.assertEqual(app.screen_target_var.get(), "Span (Tất cả)")

                    app.monitor_var.set(app._multi_monitor_label())
                    app._on_monitor_mode_changed()
                    self.assertNotEqual(app.screen_target_var.get(), "Span (Tất cả)")

                    # Lock on mon2 only -> screen_target_var tracks Màn 2
                    app.monitor_var.set(mon2.display_label)
                    app._on_monitor_mode_changed()
                    app.selected_hwnds = [721]
                    app.apply_tiling(lock=True)
                    self.assertEqual(app.screen_target_var.get(), "Màn 2")
                    app.unlock_all(silent=True)

                    # Lock 2 apps in Span with 70/30 ratio -> unplug mon2 -> preserves 70/30 on mon1
                    app.monitor_var.set(app._span_monitor_label())
                    app._on_monitor_mode_changed()
                    app.selected_hwnds = [721, 722]
                    app.preset_var.set("Chính - Phụ ngang (70 / 30)")
                    app.apply_tiling(lock=True)
                    with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]):
                        app._apply_display_change()
                    mon1_tree = app.current_monitor_trees[1]
                    self.assertIsInstance(mon1_tree, layout_engine.SplitNode)
                    self.assertAlmostEqual(mon1_tree.weights[0], 0.70, delta=0.01)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()


class TestOverlaysHeadlessSmoke(unittest.TestCase):
    def test_edit_overlay_drag_does_not_recreate_toolbar_widgets(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            area = win32_api.Rect(0, 0, 1280, 720)
            tree = layout_engine.build_preset_tree(2)
            ov = overlays.EditLayoutOverlay(
                parent=root,
                work_area=area,
                layout_tree=tree,
                slot_labels=[("a.exe", "A"), ("b.exe", "B")],
                gap=0,
                on_confirm=lambda t, p, l: None,
                on_cancel=lambda: None,
            )
            bar_children_before = list(ov._mon_pattern_bars[1].winfo_children())
            ov.active_divider = ov.dividers_by_mon[1][0]
            ov.active_divider_mon = 1
            fake_ev = mock.Mock(x_root=800, y_root=360)
            ov._on_drag(1, fake_ev)
            bar_children_after = list(ov._mon_pattern_bars[1].winfo_children())
            self.assertEqual(bar_children_before, bar_children_after)
            ov.destroy()
        finally:
            root.destroy()

    def test_edit_overlay_span_mode_renders_and_anchors(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            m1 = win32_api.Rect(0, 0, 640, 480)
            m2 = win32_api.Rect(640, 0, 1280, 480)
            span_area = win32_api.Rect(0, 0, 1280, 480)
            tree = layout_engine.build_preset_tree(1)
            ov = overlays.EditLayoutOverlay(
                parent=root,
                work_area=span_area,
                layout_tree=tree,
                slot_labels=[("a.exe", "A")],
                gap=0,
                on_confirm=lambda t, p, l: None,
                on_cancel=lambda: None,
                multi_monitors={0: (span_area, tree)},
                span_anchor_rect=m1,
                span_monitor_rects=[m1, m2],
            )
            self.assertIn(0, ov.windows)
            self.assertEqual(ov.rects[0], span_area)
            ov.destroy()
        finally:
            root.destroy()

    def test_edit_overlay_span_drag_pattern_and_delete(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            m1 = win32_api.Rect(0, 0, 960, 1040)
            m2 = win32_api.Rect(960, 0, 1920, 1040)
            span_area = win32_api.Rect(0, 0, 1920, 1040)
            tree = layout_engine.build_preset_tree(3)
            confirmed = []
            ov = overlays.EditLayoutOverlay(
                parent=root,
                work_area=span_area,
                layout_tree=tree,
                slot_labels=[("a.exe", "A"), ("b.exe", "B"), ("c.exe", "C")],
                gap=0,
                on_confirm=lambda t, p, l: None,
                on_cancel=lambda: None,
                multi_monitors={0: (span_area, tree)},
                on_confirm_multi=lambda trees, orig_map, deleted, lock: confirmed.append(
                    (trees, orig_map, deleted, lock)
                ),
                span_anchor_rect=m1,
                span_monitor_rects=[m1, m2],
            )
            self.assertTrue(ov._apply_pattern_to_monitor(0, "1+2"))
            ov.active_divider = ov.dividers_by_mon[0][0]
            ov.active_divider_mon = 0
            ov._on_drag(0, mock.Mock(x_root=960, y_root=400))
            ov._on_release(0, mock.Mock(x_root=960, y_root=400))
            ov._delete_slot(2)
            ov._finish(lock=True)

            self.assertEqual(len(confirmed), 1)
            trees_out, orig_map, deleted, lock = confirmed[0]
            self.assertEqual(deleted, [2])
            self.assertTrue(lock)
            self.assertEqual(set(layout_engine.collect_tree_slots(trees_out[0])), {0, 1})
            self.assertEqual(set(orig_map.keys()), {0, 1})
        finally:
            root.destroy()

    def test_shield_overlay_pill_and_tray_smoke(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            with mock.patch.object(win32_api, "configure_shield_overlay_hwnd"), \
                 mock.patch.object(win32_api, "set_click_through") as m_ct:
                sh = overlays.ReadOnlyShieldOverlay(
                    root, 0, win32_api.Rect(0, 0, 400, 300), managed_polling=True
                )
                sh.sync_state(alt_down=False, over_panel=False)
                sh.sync_state(alt_down=True, over_panel=False)
                m_ct.assert_called_with(sh.win.winfo_id(), True)
                sh.sync_state(alt_down=False, over_panel=True)
                sh.sync_state(alt_down=False, over_panel=False)
                m_ct.assert_called_with(sh.win.winfo_id(), False)
                sh.destroy()

            m1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            m2 = win32_api.MonitorInfo(
                2, 2, "DISPLAY2", win32_api.Rect(1920, 0, 3200, 720), win32_api.Rect(1920, 0, 3200, 680), False, 100
            )
            with mock.patch.object(win32_api, "raise_topmost"), \
                 mock.patch.object(win32_api, "get_cursor_pos", return_value=(0, 0)):
                pill = overlays.LockStatusPill(
                    parent=root,
                    work_area=m1.work_area,
                    slot_count=2,
                    get_slot_shield_states=lambda: [],
                    on_toggle_shield=lambda _: None,
                    on_edit=lambda: None,
                    on_unlock=lambda: None,
                    on_show_main=lambda: None,
                    get_monitors=lambda: [m1, m2],
                )
                cx, cy = pill._clamp_to_nearest_monitor(2500, 900, 300, 30)
                self.assertLessEqual(cy, 680 - 30)
                pill.destroy()

            called = []
            fake_root = _FakeTkRoot()
            tc = tray_icon.SystemTrayController(
                tk_root=fake_root,
                on_show=lambda: called.append("SHOW"),
                on_edit=lambda: called.append("EDIT"),
                on_unlock=lambda: called.append("UNLOCK"),
                on_exit=lambda: called.append("EXIT"),
                on_display_change=lambda: called.append("DISPLAY"),
            )
            tc._running = True
            tc._queue.put("SHOW")
            tc._queue.put("EXIT")
            tc._poll_queue()
            tc._running = False
            self.assertEqual(called, ["SHOW", "EXIT"])
        finally:
            root.destroy()


class TestFreeMoveTrayAndV3Upgrades(unittest.TestCase):
    @staticmethod
    def _cleanup_app(app) -> None:
        if app is None:
            return
        try:
            lock_mgr = getattr(app, "lock_manager", None)
            if lock_mgr is not None and getattr(lock_mgr, "active", False):
                app.unlock_all(silent=True)
        finally:
            tray = getattr(app, "tray", None)
            if tray is not None:
                tray.stop()

    def test_free_move_normalization_and_preset_roundtrip(self) -> None:
        self.assertEqual(presets.normalize_process_name("  Zalo.EXE "), "zalo.exe")
        self.assertEqual(presets.normalize_process_name("Unknown"), "")
        self.assertEqual(presets.normalize_process_name(""), "")
        self.assertEqual(
            presets.sanitize_free_move_processes(["Zalo.exe", "zalo.exe", "", "Unknown", "Calc.exe"]),
            ["calc.exe", "zalo.exe"],
        )

        with tempfile.TemporaryDirectory() as tmp:
            p_file = os.path.join(tmp, "presets.json")
            with mock.patch.object(presets, "get_presets_file_path", return_value=p_file):
                p = presets.WorkspacePreset(
                    name="CNC",
                    monitor_device="DISPLAY1",
                    gap=4,
                    tree=layout_engine.build_preset_tree(2),
                    slots=[
                        presets.PresetSlotRule(0, "sketchup.exe", "", "SketchUp", False, "DISPLAY1"),
                        presets.PresetSlotRule(1, "aspire.exe", "", "Aspire", False, "DISPLAY1"),
                    ],
                    free_move_processes=["Zalo.exe", "CalculatorApp.exe"],
                )
                presets.upsert_preset(p)
                loaded = presets.load_all_presets()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0].free_move_processes, ["calculatorapp.exe", "zalo.exe"])

    def test_lock_manager_skips_free_move_and_re_enables(self) -> None:
        root = _FakeTkRoot()
        added_batches = []
        lm = lock_manager.LockManager(
            tk_root=root,
            on_slot_hidden=lambda s: None,
            on_slot_unhidden=lambda s: None,
            on_slot_closed=lambda s: None,
            on_slot_maximized=lambda s: None,
            on_slot_unmaximized=lambda s: None,
            on_slot_resized=lambda s, r, live: None,
            on_slot_moved_monitor=lambda s, r: False,
            on_new_window_opened=lambda w: True,
            on_panic_unlock=lambda: None,
            on_status=lambda m: None,
            on_new_windows_opened=lambda ws: added_batches.append([w.hwnd for w in ws]) or [True] * len(ws),
        )
        lm.active = True
        lm.auto_add_enabled = True
        lm.set_free_move_processes({"Zalo.exe"})

        zalo_win = win32_api.WindowInfo(9101, 20, "Zalo.exe", "", "Zalo", "Cls", False)
        chrome_win = win32_api.WindowInfo(9102, 21, "chrome.exe", "", "Chrome", "Cls", False)

        lm._pending_candidates[9101] = (0.0, 9999999999.0)
        lm._pending_candidates[9102] = (0.0, 9999999999.0)
        with mock.patch.object(
            win32_api,
            "inspect_window_candidate",
            side_effect=[("READY", zalo_win), ("READY", chrome_win)],
        ):
            lm._flush_pending_candidates()

        self.assertEqual(added_batches, [[9102]])
        self.assertIn(9101, lm.get_ignored_hwnds())

        # Bỏ Zalo khỏi danh sách Tự do -> _free_move_hwnds được giải phóng
        lm.set_free_move_processes(set())
        self.assertNotIn(9101, lm.get_ignored_hwnds())

    def test_tray_controller_v3_dispatch_and_free_move_menu_entries(self) -> None:
        state = tray_icon.TrayMenuState(
            is_locked=True,
            active_slot_count=2,
            has_selection=True,
            layout_frozen=False,
            auto_add_enabled=True,
            show_floating_pill=False,
            free_move_processes=("zalo.exe", "calc.exe"),
            locked_processes=("sketchup.exe",),
            preset_names=("CNC", "Render"),
        )
        tip = tray_icon.format_tray_tooltip(state)
        self.assertIn(version.APP_VERSION, tip)
        self.assertIn("2 ô", tip)
        self.assertLessEqual(len(tip), 127)

        live_wins = [
            win32_api.WindowInfo(1, 10, "SketchUp.exe", "", "Model", "Cls", False),
            win32_api.WindowInfo(2, 11, "Zalo.exe", "", "Zalo", "Cls", False),
            win32_api.WindowInfo(3, 12, "Chrome.exe", "", "Chrome", "Cls", False),
        ]
        entries = tray_icon.build_free_move_menu_entries(state, live_wins)
        procs_order = [e[0] for e in entries]
        # Free-move apps đầu tiên (calc.exe, zalo.exe), sau đó app đang khóa (sketchup.exe), cuối cùng app mở khác (chrome.exe)
        self.assertEqual(procs_order, ["calc.exe", "zalo.exe", "sketchup.exe", "chrome.exe"])
        self.assertTrue(entries[0][2])
        self.assertIn("chưa mở", entries[0][1])
        self.assertTrue(entries[1][2])
        self.assertIn("[Tự do]", entries[1][1])
        self.assertFalse(entries[2][2])
        self.assertIn("[Đang khóa]", entries[2][1])

        events: List[Tuple[str, Any]] = []
        fake_root = _FakeTkRoot()
        tc = tray_icon.SystemTrayController(
            tk_root=fake_root,
            on_show=lambda: events.append(("SHOW", None)),
            on_edit=lambda: events.append(("EDIT", None)),
            on_unlock=lambda: events.append(("UNLOCK", None)),
            on_exit=lambda: events.append(("EXIT", None)),
            on_display_change=lambda: events.append(("DISPLAY", None)),
            on_quick_lock=lambda: events.append(("QUICK_LOCK", None)),
            on_toggle_freeze=lambda: events.append(("FREEZE", None)),
            on_toggle_auto_add=lambda: events.append(("AUTO_ADD", None)),
            on_toggle_floating_pill=lambda: events.append(("PILL", None)),
            on_toggle_monitor_shield=lambda mid: events.append(("MON_SHIELD", mid)),
            on_toggle_slot_shield=lambda sid: events.append(("SLOT_SHIELD", sid)),
            on_clear_all_shields=lambda: events.append(("CLEAR_SHIELDS", None)),
            on_toggle_free_move=lambda p: events.append(("FREE_MOVE", p)),
            on_clear_all_free_move=lambda: events.append(("CLEAR_FREE", None)),
            on_load_preset=lambda n: events.append(("LOAD_PRESET", n)),
        )
        tc._running = True
        tc._queue.put(("QUICK_LOCK", None))
        tc._queue.put(("TOGGLE_FREEZE", None))
        tc._queue.put(("TOGGLE_AUTO_ADD", None))
        tc._queue.put(("TOGGLE_PILL", None))
        tc._queue.put(("TOGGLE_MON_SHIELD", 1))
        tc._queue.put(("TOGGLE_SLOT_SHIELD", 0))
        tc._queue.put(("CLEAR_SHIELDS", None))
        tc._queue.put(("TOGGLE_FREE_MOVE", "zalo.exe"))
        tc._queue.put(("CLEAR_FREE_MOVE", None))
        tc._queue.put(("LOAD_PRESET", "CNC"))
        tc._poll_queue()
        tc._running = False

        self.assertEqual(
            events,
            [
                ("QUICK_LOCK", None),
                ("FREEZE", None),
                ("AUTO_ADD", None),
                ("PILL", None),
                ("MON_SHIELD", 1),
                ("SLOT_SHIELD", 0),
                ("CLEAR_SHIELDS", None),
                ("FREE_MOVE", "zalo.exe"),
                ("CLEAR_FREE", None),
                ("LOAD_PRESET", "CNC"),
            ],
        )

    def test_app_free_move_live_release_reclaim_and_pill_default_off(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1",
                win32_api.Rect(0, 0, 1920, 1080),
                win32_api.Rect(0, 0, 1920, 1040),
                True, 100,
            )
            w_su = win32_api.WindowInfo(801, 10, "SketchUp.exe", "", "House.skp", "Cls", False)
            w_ch = win32_api.WindowInfo(802, 11, "chrome.exe", "", "Chrome", "Cls", False)
            w_zl = win32_api.WindowInfo(803, 12, "Zalo.exe", "", "Zalo", "Cls", False)
            saved_payloads = []

            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[w_su, w_ch, w_zl]), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session", side_effect=lambda p: saved_payloads.append(p)), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
                 mock.patch.object(win32_api, "get_extended_frame_rect", return_value=win32_api.Rect(0, 0, 960, 1040)), \
                 mock.patch.object(win32_api, "raise_topmost"), \
                 mock.patch.object(win32_api, "configure_floating_pill_hwnd"), \
                 mock.patch.object(win32_api, "get_cursor_pos", return_value=(0, 0)):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)

                    # 1) Bật Tự do cho Zalo trước khi chọn hết -> Chọn hết phải bỏ qua Zalo
                    self.assertTrue(app.toggle_free_move_process("Zalo.exe"))
                    self.assertIn("zalo.exe", app.free_move_processes)
                    app.select_all_visible()
                    self.assertEqual(set(app.selected_hwnds), {801, 802})

                    # Kiểm tra bộ lọc chip bảng cửa sổ
                    app._set_table_filter("free")
                    self.assertEqual(list(app.tree.get_children()), ["803"])
                    app._set_table_filter("selected")
                    self.assertEqual(set(app.tree.get_children()), {"801", "802"})
                    app._set_table_filter("all")
                    self.assertEqual(len(app.tree.get_children()), 3)

                    # 2) Khóa cứng -> Thanh điều khiển nổi (pill) phải TẮT mặc định!
                    app.apply_tiling(lock=True)
                    self.assertTrue(app.lock_manager.active)
                    self.assertFalse(app.show_floating_pill_var.get())
                    self.assertIsNone(app.pill)
                    self.assertEqual(app.tray._state.active_slot_count, 2)
                    self.assertEqual(app.tray._state.free_move_processes, ("zalo.exe",))

                    # 3) Bật/tắt thanh nổi qua menu Tray
                    app._toggle_floating_pill_from_tray()
                    self.assertTrue(app.show_floating_pill_var.get())
                    self.assertIsNotNone(app.pill)
                    app._toggle_floating_pill_from_tray()
                    self.assertFalse(app.show_floating_pill_var.get())
                    self.assertIsNone(app.pill)

                    # 4) Thả Chrome sang Tự do ngay khi đang khóa -> SketchUp tự giãn đầy 100%
                    self.assertTrue(app.toggle_free_move_process("chrome.exe"))
                    self.assertEqual(len(app.lock_manager.slots), 1)
                    remaining = next(iter(app.lock_manager.slots.values()))
                    self.assertEqual(remaining.hwnd, 801)
                    self.assertEqual(remaining.rect, win32_api.Rect(0, 0, 1920, 1040))
                    self.assertEqual(saved_payloads[-1]["free_move_processes"], ["chrome.exe", "zalo.exe"])

                    # 5) Tắt Tự do cho Chrome khi đang khóa -> tự động nhận lại Chrome vào lưới (2 ô)
                    self.assertFalse(app.toggle_free_move_process("chrome.exe"))
                    self.assertEqual(len(app.lock_manager.slots), 2)
                    self.assertIn(802, app.lock_manager.get_locked_hwnds())

                    # 6) Bỏ tự do hết
                    app.clear_all_free_move_processes()
                    self.assertEqual(app.free_move_processes, set())
                    self.assertEqual(app.tray._state.free_move_processes, ())
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_session_restore_respects_free_move_and_auto_add_disabled(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1",
                win32_api.Rect(0, 0, 1920, 1080),
                win32_api.Rect(0, 0, 1920, 1040),
                True, 100,
            )
            w_code = win32_api.WindowInfo(901, 10, "code.exe", "", "VS Code", "Cls", False)
            w_zalo = win32_api.WindowInfo(902, 11, "Zalo.exe", "", "Zalo", "Cls", False)
            w_note = win32_api.WindowInfo(903, 12, "notepad.exe", "", "Notes", "Cls", False)

            session_data = {
                "version": "3.0",
                "monitor_mode": "DISPLAY1",
                "gap": 0,
                "auto_add": False,
                "show_floating_pill": False,
                "free_move_processes": ["Zalo.exe"],
                "was_locked": True,
                "custom_screen_patterns": {},
                "shielded_monitor_devices": [],
                "monitor_trees": {"DISPLAY1": {"type": "leaf", "slot_index": 0}},
                "slots": [
                    {
                        "slot_index": 0,
                        "monitor_device": "DISPLAY1",
                        "process_name": "code.exe",
                        "exe_path": "",
                        "title": "VS Code",
                        "shielded": False,
                    }
                ],
            }

            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[w_code, w_zalo, w_note]), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=session_data), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    self.assertTrue(app.lock_manager.active)
                    self.assertEqual(app.free_move_processes, {"zalo.exe"})
                    # Chỉ khóa code.exe; KHÔNG kéo Zalo (Tự do) hay Notepad (auto_add=False)!
                    self.assertEqual(set(app.lock_manager.get_locked_hwnds()), {901})
                    self.assertIsNone(app.pill)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_save_preset_unlocked_preserves_monitor_shield_flag(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1",
                win32_api.Rect(0, 0, 1920, 1080),
                win32_api.Rect(0, 0, 1920, 1040),
                True, 100,
            )
            w1 = win32_api.WindowInfo(951, 10, "a.exe", "", "A", "Cls", False)
            saved_presets_store = []

            def fake_upsert(p):
                saved_presets_store.append(p)
                return list(saved_presets_store)

            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[w1]), \
                 mock.patch.object(presets, "load_all_presets", side_effect=lambda: list(saved_presets_store)), \
                 mock.patch.object(presets, "upsert_preset", side_effect=fake_upsert), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.selected_hwnds = [951]
                    app.shielded_monitors.add(1)
                    fake_dlg = mock.Mock(result="ShieldedUnlocked")
                    with mock.patch.object(main_mod, "_PresetNameDialog", return_value=fake_dlg):
                        app.save_current_preset()
                    self.assertEqual(len(saved_presets_store), 1)
                    self.assertTrue(saved_presets_store[0].slots[0].read_only)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_free_move_reclaim_exact_ratio_and_toggle_hwnd_clears_free_move(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1",
                win32_api.Rect(0, 0, 1920, 1080),
                win32_api.Rect(0, 0, 1920, 1040),
                True, 100,
            )
            w1 = win32_api.WindowInfo(961, 10, "Code.exe", "", "VS Code", "Cls", False)
            w2 = win32_api.WindowInfo(962, 11, "Zalo.exe", "", "Zalo", "Cls", False)

            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[w1, w2]), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
                 mock.patch.object(win32_api, "get_extended_frame_rect", return_value=win32_api.Rect(0, 0, 1344, 1040)):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.selected_hwnds = [961, 962]
                    app.preset_var.set("Chính - Phụ ngang (70 / 30)")
                    app.apply_tiling(lock=True)

                    # Bật Tự do cho Zalo -> thả slot, Code chiếm 100%, lưu hint 30%
                    app.toggle_free_move_process("Zalo.exe")
                    self.assertEqual(app.lock_manager.slots[0].rect.width, 1920)
                    # Tắt Tự do cho Zalo -> khôi phục đúng tỉ lệ 30% bên phải
                    app.toggle_free_move_process("Zalo.exe")
                    zalo_slot = next(s for s in app.lock_manager.slots.values() if s.hwnd == 962)
                    self.assertAlmostEqual(zalo_slot.rect.width, round(1920 * 0.30), delta=2)

                    # Bật lại Tự do khi đã mở khóa rồi click trực tiếp vào cột Khóa -> tự gỡ Tự do
                    app.unlock_all(silent=True)
                    app.toggle_free_move_process("Zalo.exe")
                    self.assertIn("zalo.exe", app.free_move_processes)
                    app._toggle_hwnd(962)
                    self.assertNotIn("zalo.exe", app.free_move_processes)
                    self.assertIn(962, app.selected_hwnds)
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()

    def test_dark_ui_geometry_and_button_states_at_minsize(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1",
                win32_api.Rect(0, 0, 1920, 1080),
                win32_api.Rect(0, 0, 1920, 1040),
                True, 100,
            )
            w1 = win32_api.WindowInfo(971, 10, "SketchUp.exe", "", "Cabinet.skp", "Cls", False)
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[w1]), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    root.geometry("960x620")
                    root.update_idletasks()
                    self.assertIn("free", app.tree["columns"])
                    self.assertGreater(app.apply_btn.winfo_reqwidth(), 60)
                    self.assertEqual(str(app.unlock_btn.cget("state")), "disabled")
                    self.assertEqual(str(app.apply_btn.cget("state")), "disabled")
                    app._toggle_hwnd(971)
                    self.assertEqual(str(app.apply_btn.cget("state")), "normal")
                finally:
                    self._cleanup_app(app)
        finally:
            root.destroy()


class TestStabilityAndBugFixes(unittest.TestCase):
    def test_layout_frozen_does_not_block_auto_add(self) -> None:
        root = _FakeTkRoot()
        added: List[int] = []
        lm = lock_manager.LockManager(
            tk_root=root,
            on_slot_hidden=lambda s: None,
            on_slot_unhidden=lambda s: None,
            on_slot_closed=lambda s: None,
            on_slot_maximized=lambda s: None,
            on_slot_unmaximized=lambda s: None,
            on_slot_resized=lambda s, r, live: None,
            on_slot_moved_monitor=lambda s, r: False,
            on_new_window_opened=lambda w: added.append(w.hwnd) or True,
            on_panic_unlock=lambda: None,
            on_status=lambda m: None,
        )
        lm.active = True
        lm.auto_add_enabled = True
        lm.layout_frozen = True
        lm._pending_candidates[3001] = (0.0, 9999999999.0)
        new_win = win32_api.WindowInfo(3001, 10, "notepad.exe", "", "Untitled", "Notepad", False)
        with mock.patch.object(win32_api, "inspect_window_candidate", return_value=("READY", new_win)):
            lm._flush_pending_candidates()
        self.assertEqual(added, [3001])

        lm._last_new_scan_at = 0.0
        scanned_win = win32_api.WindowInfo(3002, 11, "calc.exe", "", "Calc", "ApplicationFrameWindow", False)
        with mock.patch.object(win32_api, "scan_open_windows", return_value=[scanned_win]):
            lm._scan_for_newly_opened_windows()
        self.assertIn(3002, lm._pending_candidates)

    def test_min_size_clamped_window_does_not_trigger_phantom_live_resize(self) -> None:
        root = _FakeTkRoot()
        resized: List[int] = []
        lm = lock_manager.LockManager(
            tk_root=root,
            on_slot_hidden=lambda s: None,
            on_slot_unhidden=lambda s: None,
            on_slot_closed=lambda s: None,
            on_slot_maximized=lambda s: None,
            on_slot_unmaximized=lambda s: None,
            on_slot_resized=lambda s, r, live: resized.append(s.slot_index),
            on_slot_moved_monitor=lambda s, r: False,
            on_new_window_opened=lambda w: True,
            on_panic_unlock=lambda: None,
            on_status=lambda m: None,
        )
        lm.active = True
        slot = lock_manager.LockedSlot(
            slot_index=0,
            rect=win32_api.Rect(0, 0, 400, 1000),
            hwnd=4001,
            process_name="settings.exe",
            exe_path="",
            title="Settings",
            state="ACTIVE",
        )
        clamped = win32_api.Rect(0, 0, 500, 1000)
        slot.record_move_result(win32_api.MoveResult(4001, True, min_size_warning=True, actual_rect=clamped))
        lm.add_slot(slot)
        lm._queue.put(("LOC", 4001))
        with mock.patch.object(win32_api, "is_left_mouse_down", return_value=True), \
             mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
             mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
             mock.patch.object(win32_api, "is_same_monitor_for_window_and_rect", return_value=True), \
             mock.patch.object(win32_api, "get_extended_frame_rect", return_value=clamped):
            lm._process_events()
        self.assertEqual(resized, [])

    def test_enforce_stall_backoff_and_polling_survives_exceptions(self) -> None:
        root = _FakeTkRoot()
        lm = lock_manager.LockManager(
            tk_root=root,
            on_slot_hidden=lambda s: None,
            on_slot_unhidden=lambda s: None,
            on_slot_closed=lambda s: None,
            on_slot_maximized=lambda s: None,
            on_slot_unmaximized=lambda s: None,
            on_slot_resized=lambda s, r, live: None,
            on_slot_moved_monitor=lambda s, r: False,
            on_new_window_opened=lambda w: True,
            on_panic_unlock=lambda: None,
            on_status=lambda m: None,
        )
        lm.active = True
        slot = lock_manager.LockedSlot(
            slot_index=0,
            rect=win32_api.Rect(0, 0, 800, 600),
            hwnd=4100,
            process_name="stubborn.exe",
            exe_path="",
            title="Stubborn",
            state="ACTIVE",
        )
        stuck = win32_api.Rect(10, 10, 810, 610)
        for _ in range(3):
            slot.record_move_result(win32_api.MoveResult(4100, True, actual_rect=stuck))
        self.assertGreater(slot._enforce_backoff_until, time.monotonic())

        # Exception inside _process_events must still reschedule root.after
        lm._queue.put(("LOC", 4100))
        lm.add_slot(slot)
        scheduled_before = len(root.scheduled)
        with mock.patch.object(win32_api, "is_left_mouse_down", side_effect=RuntimeError("boom")), \
             mock.patch.object(presets, "log_error"):
            lm._process_events()
        self.assertGreater(len(root.scheduled), scheduled_before)

        # Exception inside tray _poll_queue must still reschedule root.after
        def _boom() -> None:
            raise RuntimeError("tray boom")

        tc = tray_icon.SystemTrayController(
            tk_root=root,
            on_show=_boom,
            on_edit=lambda: None,
            on_unlock=lambda: None,
            on_exit=lambda: None,
            on_display_change=lambda: None,
        )
        tc._running = True
        tc._queue.put("SHOW")
        tray_before = len(root.scheduled)
        with mock.patch.object(presets, "log_error"):
            tc._poll_queue()
        self.assertGreater(len(root.scheduled), tray_before)

    def test_transient_ignore_expires_for_slow_starting_apps(self) -> None:
        root = _FakeTkRoot()
        lm = lock_manager.LockManager(
            tk_root=root,
            on_slot_hidden=lambda s: None,
            on_slot_unhidden=lambda s: None,
            on_slot_closed=lambda s: None,
            on_slot_maximized=lambda s: None,
            on_slot_unmaximized=lambda s: None,
            on_slot_resized=lambda s, r, live: None,
            on_slot_moved_monitor=lambda s, r: False,
            on_new_window_opened=lambda w: True,
            on_panic_unlock=lambda: None,
            on_status=lambda m: None,
        )
        lm.active = True
        lm.auto_add_enabled = True
        lm._pending_candidates[5100] = (0.0, 9999999999.0)
        with mock.patch.object(win32_api, "inspect_window_candidate", return_value=("IGNORE", None)), \
             mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False):
            lm._flush_pending_candidates()
        self.assertNotIn(5100, lm._known_ignored_hwnds)
        self.assertIn(5100, lm._transient_ignored)

    def test_presets_corrupt_json_never_overwrites_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p_file = os.path.join(tmp, "presets.json")
            with open(p_file, "w", encoding="utf-8") as f:
                f.write("{corrupt json")
            with mock.patch.object(presets, "get_presets_file_path", return_value=p_file), \
                 mock.patch.object(presets, "log_error"):
                loaded, ok = presets.load_all_presets_checked()
                self.assertFalse(ok)
                self.assertEqual(loaded, [])
                new_p = presets.WorkspacePreset("Safe", "DISPLAY1", 0, layout_engine.LeafNode(0), [])
                presets.upsert_preset(new_p)
                presets.delete_preset("Safe")
            with open(p_file, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), "{corrupt json")

            # NaN/negative weights must sanitize cleanly
            tree = presets.deserialize_tree({
                "type": "split",
                "orientation": "H",
                "weights": [float("nan"), -2.0],
                "children": [
                    {"type": "leaf", "slot_index": 0},
                    {"type": "leaf", "slot_index": 1},
                ],
            })
            assert isinstance(tree, layout_engine.SplitNode)
            self.assertEqual(tree.weights, [0.5, 0.5])

    def test_renumbered_monitors_and_corrupt_session_and_display_remap(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            # Current monitors are DISPLAY2 (primary, index 1) and DISPLAY1 (secondary, index 2)
            mon1 = win32_api.MonitorInfo(
                1, 1, r"\\.\DISPLAY2", win32_api.Rect(0, 0, 1920, 1200), win32_api.Rect(0, 0, 1920, 1170), True, 100
            )
            mon2 = win32_api.MonitorInfo(
                2, 2, r"\\.\DISPLAY1", win32_api.Rect(-1920, 0, 0, 1200), win32_api.Rect(-1920, 0, 0, 1170), False, 100
            )
            preset_renumbered = presets.WorkspacePreset(
                name="Preset 1",
                monitor_device=main_mod.MULTI_MONITOR_TAG,
                gap=0,
                tree=layout_engine.LeafNode(0),
                monitor_trees={
                    r"\\.\DISPLAY28": layout_engine.LeafNode(0),
                    r"\\.\DISPLAY27": layout_engine.SplitNode(
                        "H", [0.6, 0.4], [layout_engine.LeafNode(1), layout_engine.LeafNode(2)]
                    ),
                },
                slots=[
                    presets.PresetSlotRule(0, "SketchUp.exe", "", "SKP", False, r"\\.\DISPLAY28"),
                    presets.PresetSlotRule(1, "msedge.exe", "", "Edge", False, r"\\.\DISPLAY27"),
                    presets.PresetSlotRule(2, "Zalo.exe", "", "Zalo", False, r"\\.\DISPLAY27"),
                ],
            )
            wins = [
                win32_api.WindowInfo(601, 1, "SketchUp.exe", "", "SKP", "Cls", False),
                win32_api.WindowInfo(602, 2, "msedge.exe", "", "Edge", "Cls", False),
                win32_api.WindowInfo(603, 3, "Zalo.exe", "", "Zalo", "Cls", False),
            ]
            corrupt_session = {
                "gap": "not_a_number",
                "layout_frozen": True,
                "auto_add": True,
                "was_locked": False,
                "monitor_trees": {},
                "slots": [{"slot_index": None, "process_name": "bad.exe"}],
            }
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1, mon2]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=wins), \
                 mock.patch.object(presets, "load_all_presets", return_value=[preset_renumbered]), \
                 mock.patch.object(presets, "load_last_session", return_value=corrupt_session), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(presets, "log_error"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    # Corrupt session did NOT crash startup
                    self.assertEqual(app.gap_var.get(), "0")
                    self.assertTrue(app.layout_frozen_var.get())
                    self.assertTrue(app.auto_add_var.get())

                    # Loading preset with renumbered DISPLAY28/DISPLAY27 stays split across 2 monitors!
                    app.saved_preset_var.set("Preset 1")
                    app.load_and_lock_preset()
                    self.assertEqual(app.slot_monitor_map[0], 1)
                    self.assertEqual(app.slot_monitor_map[1], 2)
                    self.assertEqual(app.slot_monitor_map[2], 2)

                    # Monitor index swap in _apply_display_change preserves trees by device_name
                    swapped1 = win32_api.MonitorInfo(
                        1, 1, r"\\.\DISPLAY1", mon2.full_rect, mon2.work_area, True, 100
                    )
                    swapped2 = win32_api.MonitorInfo(
                        2, 2, r"\\.\DISPLAY2", mon1.full_rect, mon1.work_area, False, 100
                    )
                    with mock.patch.object(win32_api, "enumerate_monitors", return_value=[swapped1, swapped2]):
                        app._apply_display_change()
                    self.assertEqual(app.slot_monitor_map[0], 2)
                    self.assertEqual(app.slot_monitor_map[1], 1)
                    self.assertEqual(app.slot_monitor_map[2], 1)

                    # unlock_all destroys any active edit_overlay (fixes Panic Unlock stuck overlay)
                    app.layout_frozen_var.set(False)
                    app._open_edit_overlay_from_lock()
                    self.assertIsNotNone(app.edit_overlay)
                    app.unlock_all(silent=True)
                    self.assertIsNone(app.edit_overlay)
                finally:
                    TestAppMultiMonitorPresetAndEditIntegration._cleanup_app(app)
        finally:
            root.destroy()

    def test_open_divider_editor_snapshots_selected_hwnds(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, "DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            wins = [
                win32_api.WindowInfo(701, 1, "a.exe", "", "A", "Cls", False),
                win32_api.WindowInfo(702, 2, "b.exe", "", "B", "Cls", False),
            ]
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=wins), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.selected_hwnds = [701, 702]
                    app.open_divider_editor()
                    ov = app.edit_overlay
                    assert ov is not None
                    # Mutating selected_hwnds while overlay is open must NOT crash confirm!
                    app.selected_hwnds = []
                    ov._finish(lock=False)
                    self.assertEqual(app.selected_hwnds, [701, 702])
                finally:
                    TestAppMultiMonitorPresetAndEditIntegration._cleanup_app(app)
        finally:
            root.destroy()

    def test_start_lock_respects_startup_grace_for_slow_restoring_maximized_window(self) -> None:
        root = _FakeTkRoot()
        lm = lock_manager.LockManager(
            tk_root=root,
            on_slot_hidden=lambda s: None,
            on_slot_unhidden=lambda s: None,
            on_slot_closed=lambda s: None,
            on_slot_maximized=lambda s: None,
            on_slot_unmaximized=lambda s: None,
            on_slot_resized=lambda s, r, live: None,
            on_slot_moved_monitor=lambda s, r: False,
            on_new_window_opened=lambda w: True,
            on_panic_unlock=lambda: None,
            on_status=lambda m: None,
        )
        slot = lock_manager.LockedSlot(
            slot_index=0,
            rect=win32_api.Rect(0, 0, 960, 1080),
            hwnd=8801,
            process_name="edge.exe",
            exe_path="",
            title="Edge",
            state="ACTIVE",
            startup_grace_until=time.monotonic() + 5.0,
        )
        with mock.patch.object(win32_api, "scan_open_windows", return_value=[]), \
             mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
             mock.patch.object(win32_api, "is_window_maximized", return_value=True), \
             mock.patch.object(lock_manager, "_WinEventHookThread") as m_thr:
            m_thr.return_value.hotkey_ok = True
            lm.start_lock([slot])
            self.assertEqual(slot.state, "ACTIVE")
            lm.stop_lock()

    def test_manual_drag_cross_monitor_allowed_when_layout_frozen(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, r"\\.\DISPLAY2", win32_api.Rect(0, 0, 1920, 1200), win32_api.Rect(0, 0, 1920, 1170), True, 100
            )
            mon2 = win32_api.MonitorInfo(
                2, 2, r"\\.\DISPLAY1", win32_api.Rect(-1920, 0, 0, 1200), win32_api.Rect(-1920, 0, 0, 1170), False, 100
            )
            wins = [
                win32_api.WindowInfo(9101, 1, "a.exe", "", "A", "Cls", False),
                win32_api.WindowInfo(9102, 2, "b.exe", "", "B", "Cls", False),
            ]
            dropped_on_mon2 = win32_api.Rect(-1500, 100, -500, 900)
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1, mon2]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=wins), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
                 mock.patch.object(win32_api, "get_extended_frame_rect", return_value=dropped_on_mon2):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.monitor_var.set(mon1.display_label)
                    app._on_monitor_mode_changed()
                    app.layout_frozen_var.set(True)
                    app.selected_hwnds = [9101, 9102]
                    app.apply_tiling(lock=True)

                    app.lock_manager._finish_user_drag(9102)
                    self.assertEqual(app.slot_monitor_map[0], 1)
                    self.assertEqual(app.slot_monitor_map[1], 2)
                    self.assertEqual(app.hwnd_monitor_map[9102], 2)
                    self.assertTrue(app._is_multi_monitor_mode())
                finally:
                    TestAppMultiMonitorPresetAndEditIntegration._cleanup_app(app)
        finally:
            root.destroy()

    def test_manual_drag_swap_within_same_monitor_even_when_frozen(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, r"\\.\DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            wins = [
                win32_api.WindowInfo(9201, 1, "left.exe", "", "Left", "Cls", False),
                win32_api.WindowInfo(9202, 2, "right.exe", "", "Right", "Cls", False),
            ]
            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=wins), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session"), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.layout_frozen_var.set(True)
                    app.selected_hwnds = [9201, 9202]
                    app.preset_var.set("Chính - Phụ ngang (70 / 30)")
                    app.apply_tiling(lock=True)

                    slot_a = app.lock_manager.slots[0]
                    slot_b = app.lock_manager.slots[1]
                    orig_a_rect = win32_api.Rect(slot_a.rect.left, slot_a.rect.top, slot_a.rect.right, slot_a.rect.bottom)
                    orig_b_rect = win32_api.Rect(slot_b.rect.left, slot_b.rect.top, slot_b.rect.right, slot_b.rect.bottom)

                    # 1) Small nudge (<24px) must NOT swap
                    nudge_rect = win32_api.Rect(10, 5, orig_a_rect.width + 10, orig_a_rect.height + 5)
                    with mock.patch.object(win32_api, "get_extended_frame_rect", return_value=nudge_rect), \
                         mock.patch.object(win32_api, "get_cursor_pos", return_value=(orig_b_rect.left + 100, 200)):
                        app.lock_manager._finish_user_drag(9201)
                    self.assertEqual(slot_a.rect.left, orig_a_rect.left)

                    # 2) Pure resize (>24px width change) must NOT swap
                    resized_rect = win32_api.Rect(100, 0, orig_a_rect.width, orig_a_rect.height)
                    with mock.patch.object(win32_api, "get_extended_frame_rect", return_value=resized_rect), \
                         mock.patch.object(win32_api, "get_cursor_pos", return_value=(orig_b_rect.left + 100, 200)):
                        app.lock_manager._finish_user_drag(9201)
                    self.assertEqual(slot_a.rect.left, orig_a_rect.left)

                    # 3) Real drag onto slot B swaps both positions while preserving 70/30 ratio!
                    dragged_rect = win32_api.Rect(1000, 20, 1000 + orig_a_rect.width, 20 + orig_a_rect.height)
                    with mock.patch.object(win32_api, "get_extended_frame_rect", return_value=dragged_rect), \
                         mock.patch.object(win32_api, "get_cursor_pos", return_value=(orig_b_rect.left + 100, 200)):
                        app.lock_manager._finish_user_drag(9201)
                    self.assertEqual(slot_b.rect, orig_a_rect)
                    self.assertEqual(slot_a.rect, orig_b_rect)
                finally:
                    TestAppMultiMonitorPresetAndEditIntegration._cleanup_app(app)
        finally:
            root.destroy()

    def test_min_size_rebalance_and_bounds_clamp_prevent_cross_monitor_overflow(self) -> None:
        # 1) Exact real-world scenario: DISPLAY1 [-1920, 0, 0, 1170] with 3 horizontal columns 50/25/25
        area = win32_api.Rect(-1920, 0, 0, 1170)
        tree = layout_engine.SplitNode(
            "H",
            [0.50, 0.25, 0.25],
            [layout_engine.LeafNode(0), layout_engine.LeafNode(1), layout_engine.LeafNode(2)],
        )
        mins = {0: (500, 300), 1: (552, 681), 2: (502, 401)}
        rects, _ = layout_engine.compute_tree_layout(tree, area, gap=0, min_sizes=mins)
        self.assertEqual(rects[0].width, 866)
        self.assertEqual(rects[1].width, 552)
        self.assertEqual(rects[2].width, 502)
        self.assertEqual(rects[0].right, rects[1].left)
        self.assertEqual(rects[1].right, rects[2].left)
        self.assertEqual(rects[2].right, 0)
        # Original tree weights stay untouched
        self.assertEqual(tree.weights, [0.50, 0.25, 0.25])

        # 2) Vertical overflow (Zalo min_h=681 on 1170px tall screen split 50/50)
        v_tree = layout_engine.SplitNode("V", [0.5, 0.5], [layout_engine.LeafNode(0), layout_engine.LeafNode(1)])
        v_rects, _ = layout_engine.compute_tree_layout(v_tree, area, gap=0, min_sizes={0: (0, 300), 1: (0, 681)})
        self.assertEqual(v_rects[0].height, 489)
        self.assertEqual(v_rects[1].height, 681)
        self.assertEqual(v_rects[1].bottom, 1170)

        # 3) Impossible total min_w > screen width: clamp_rect_to_bounds & LockedSlot avoid overflow + loop
        clamped = win32_api.clamp_rect_to_bounds(win32_api.Rect(-400, 0, 0, 1170), 502, 1170, area)
        self.assertEqual(clamped, win32_api.Rect(-502, 0, 0, 1170))
        slot = lock_manager.LockedSlot(
            slot_index=2,
            rect=win32_api.Rect(-400, 0, 0, 1170),
            hwnd=999,
            process_name="Antigravity.exe",
            exe_path="",
            title="AG",
            state="ACTIVE",
            bounds=area,
        )
        slot.record_move_result(win32_api.MoveResult(999, True, min_size_warning=True, actual_rect=clamped))
        self.assertEqual(slot.effective_min_w, 502)
        self.assertEqual(slot.expected_rect(), clamped)
        self.assertEqual(slot._enforce_stall_count, 0)

        root = _FakeTkRoot()
        lm = lock_manager.LockManager(
            tk_root=root,
            on_slot_hidden=lambda s: None,
            on_slot_unhidden=lambda s: None,
            on_slot_closed=lambda s: None,
            on_slot_maximized=lambda s: None,
            on_slot_unmaximized=lambda s: None,
            on_slot_resized=lambda s, r, live: None,
            on_slot_moved_monitor=lambda s, r: False,
            on_new_window_opened=lambda w: True,
            on_panic_unlock=lambda: None,
            on_status=lambda m: None,
        )
        with mock.patch.object(win32_api, "is_window_alive", return_value=True), \
             mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
             mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
             mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
             mock.patch.object(win32_api, "get_extended_frame_rect", return_value=clamped), \
             mock.patch.object(win32_api, "move_window_exact") as m_mv:
            lm._enforce_slot_rect(slot, force=False)
            m_mv.assert_not_called()

    def test_move_window_exact_clamps_overflow_into_bounds(self) -> None:
        bounds = win32_api.Rect(-1920, 0, 0, 1170)
        target = win32_api.Rect(-400, 0, 0, 1170)
        overflow_ext = win32_api.Rect(-400, 0, 102, 1170)
        clamped_ext = win32_api.Rect(-502, 0, 0, 1170)
        swp_calls: List[Tuple[int, int, int, int]] = []

        def fake_swp(hwnd, x, y, w, h, flags):
            swp_calls.append((x, y, w, h))
            return (True, "")

        def fake_dwm(_hwnd, _attr, ptr, _sz):
            obj = win32_api.ctypes.cast(ptr, win32_api.ctypes.POINTER(win32_api.wintypes.RECT)).contents
            obj.left, obj.top, obj.right, obj.bottom = overflow_ext.left, overflow_ext.top, overflow_ext.right, overflow_ext.bottom
            return 0

        with mock.patch.object(win32_api.user32, "IsWindow", return_value=True), \
             mock.patch.object(win32_api.user32, "IsIconic", return_value=False), \
             mock.patch.object(win32_api.user32, "IsZoomed", return_value=False), \
             mock.patch.object(win32_api.user32, "MonitorFromWindow", return_value=1), \
             mock.patch.object(win32_api.user32, "MonitorFromRect", return_value=1), \
             mock.patch.object(win32_api, "_get_invisible_border_offsets", return_value=(7, 0, 7, 7)), \
             mock.patch.object(win32_api, "_set_window_pos_checked", side_effect=fake_swp), \
             mock.patch.object(win32_api.dwmapi, "DwmGetWindowAttribute", side_effect=fake_dwm), \
             mock.patch.object(win32_api, "get_extended_frame_rect", return_value=clamped_ext):
            res = win32_api.move_window_exact(1234, target, bounds=bounds)

        self.assertTrue(res.success)
        self.assertTrue(res.min_size_warning)
        self.assertEqual(res.actual_rect, clamped_ext)
        self.assertEqual(len(swp_calls), 2)
        self.assertEqual(swp_calls[-1], (-502 - 7, 0, 502 + 14, 1170 + 7))

    def test_free_move_individual_window_and_split_from_process_free_move(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                1, 1, r"\\.\DISPLAY1", win32_api.Rect(0, 0, 1920, 1080), win32_api.Rect(0, 0, 1920, 1040), True, 100
            )
            w_e1 = win32_api.WindowInfo(1001, 10, "msedge.exe", "", "Gemini", "Cls", False)
            w_e2 = win32_api.WindowInfo(1002, 10, "msedge.exe", "", "MakerWorld", "Cls", False)
            w_su = win32_api.WindowInfo(1003, 11, "SketchUp.exe", "", "Model", "Cls", False)
            saved_payloads: List[dict[str, Any]] = []

            with mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]), \
                 mock.patch.object(win32_api, "scan_open_windows", return_value=[w_e1, w_e2, w_su]), \
                 mock.patch.object(presets, "load_all_presets", return_value=[]), \
                 mock.patch.object(presets, "load_last_session", return_value=None), \
                 mock.patch.object(presets, "save_last_session", side_effect=lambda p: saved_payloads.append(p)), \
                 mock.patch.object(win32_api, "move_window_exact", side_effect=lambda h, r, quick=False, **_kw: win32_api.MoveResult(h, True, actual_rect=r)), \
                 mock.patch.object(win32_api, "batch_move_windows_quick", side_effect=lambda items, border_cache=None, **_kw: {h: win32_api.MoveResult(h, True, actual_rect=r) for h, r in items}), \
                 mock.patch.object(win32_api, "bring_windows_forward"), \
                 mock.patch.object(win32_api, "is_window_alive", return_value=True), \
                 mock.patch.object(win32_api, "is_window_minimized", return_value=False), \
                 mock.patch.object(win32_api, "is_window_effectively_visible", return_value=True), \
                 mock.patch.object(win32_api, "is_window_maximized", return_value=False), \
                 mock.patch.object(win32_api, "get_extended_frame_rect", return_value=win32_api.Rect(0, 0, 640, 1040)):
                app = None
                try:
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    app.selected_hwnds = [1001, 1002, 1003]
                    app.apply_tiling(lock=True)

                    # 1) Free only Edge window #1001 while locked -> #1002 stays locked!
                    self.assertTrue(app.toggle_free_move_window(1001))
                    self.assertIn(1001, app.free_move_hwnds)
                    self.assertNotIn("msedge.exe", app.free_move_processes)
                    self.assertEqual(app.lock_manager.get_locked_hwnds(), {1002, 1003})
                    self.assertIn(1001, app.lock_manager.get_ignored_hwnds())
                    self.assertEqual(
                        saved_payloads[-1]["free_move_windows"],
                        [{"process_name": "msedge.exe", "title": "Gemini"}],
                    )

                    # Changing free_move_processes must NOT wipe manual individual free_move_hwnds
                    app.toggle_free_move_process("SketchUp.exe")
                    self.assertIn(1001, app.free_move_hwnds)
                    app.toggle_free_move_process("SketchUp.exe")
                    self.assertIn(1001, app.free_move_hwnds)

                    # Filter chip "free" shows only #1001 (not #1002)
                    app._set_table_filter("free")
                    self.assertEqual(list(app.tree.get_children()), ["1001"])
                    app._set_table_filter("all")

                    # Re-enable #1001 only -> rejoins locked grid
                    self.assertFalse(app.toggle_free_move_window(1001))
                    self.assertNotIn(1001, app.free_move_hwnds)
                    self.assertEqual(app.lock_manager.get_locked_hwnds(), {1001, 1002, 1003})

                    # 2) Free whole msedge.exe, then unfree only #1001 -> #1002 stays free individually!
                    self.assertTrue(app.toggle_free_move_process("msedge.exe"))
                    self.assertEqual(app.lock_manager.get_locked_hwnds(), {1003})
                    self.assertFalse(app.toggle_free_move_window(1001))
                    self.assertNotIn("msedge.exe", app.free_move_processes)
                    self.assertIn(1002, app.free_move_hwnds)
                    self.assertEqual(app.lock_manager.get_locked_hwnds(), {1001, 1003})

                    # 3) Clear all clears both process-level and window-level exemptions
                    app.clear_all_free_move_processes()
                    self.assertEqual(app.free_move_hwnds, set())
                    self.assertEqual(app.free_move_processes, set())

                    # 4) Session restore respects per-window free_move_windows
                    sess = {
                        "version": "3.1",
                        "monitor_mode": r"\\.\DISPLAY1",
                        "gap": 0,
                        "auto_add": True,
                        "was_locked": True,
                        "free_move_processes": [],
                        "free_move_windows": [{"process_name": "msedge.exe", "title": "Gemini"}],
                        "monitor_trees": {},
                        "slots": [],
                    }
                    app.unlock_all(silent=True)
                    with mock.patch.object(presets, "load_last_session", return_value=sess):
                        app._restore_last_session_on_startup()
                    self.assertEqual(app.free_move_hwnds, {1001})
                    self.assertNotIn(1002, app.free_move_hwnds)
                finally:
                    TestAppMultiMonitorPresetAndEditIntegration._cleanup_app(app)
        finally:
            root.destroy()

    def test_tray_free_move_window_menu_entries_and_dispatch(self) -> None:
        state = tray_icon.TrayMenuState(
            is_locked=True,
            active_slot_count=1,
            free_move_hwnds=(1001,),
            locked_hwnds=(1002,),
        )
        live = [
            win32_api.WindowInfo(1001, 1, "msedge.exe", "", "Gemini", "Cls", False),
            win32_api.WindowInfo(1002, 1, "msedge.exe", "", "MakerWorld", "Cls", False),
            win32_api.WindowInfo(1003, 2, "Zalo.exe", "", "Zalo", "Cls", False),
        ]
        entries = tray_icon.build_free_move_window_menu_entries(state, live)
        self.assertEqual([e[0] for e in entries], [1001, 1002, 1003])
        self.assertTrue(entries[0][2])
        self.assertIn("Gemini", entries[0][1])
        self.assertIn("[Tự do]", entries[0][1])
        self.assertFalse(entries[1][2])
        self.assertIn("MakerWorld", entries[1][1])
        self.assertIn("[Đang khóa]", entries[1][1])

        events: List[Tuple[str, Any]] = []
        fake_root = _FakeTkRoot()
        tc = tray_icon.SystemTrayController(
            tk_root=fake_root,
            on_show=lambda: None,
            on_edit=lambda: None,
            on_unlock=lambda: None,
            on_exit=lambda: None,
            on_display_change=lambda: None,
            on_toggle_free_move_hwnd=lambda h: events.append(("WIN", h)),
        )
        tc._running = True
        tc._queue.put(("TOGGLE_FREE_MOVE_HWND", 1001))
        tc._poll_queue()
        tc._running = False
        self.assertEqual(events, [("WIN", 1001)])

    def test_persistent_admin_elevation_and_task_scheduler_autostart(self) -> None:
        xml_text = win32_api._build_autostart_task_xml(
            exe_path=r"C:\Program Files\ZoneLock\ZoneLock.exe",
            arguments="--minimized",
            working_dir=r"C:\Program Files\ZoneLock",
            run_as_admin=True,
            user_id=r"PC\Admin",
        )
        self.assertIn("<RunLevel>HighestAvailable</RunLevel>", xml_text)
        self.assertIn("<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>", xml_text)
        self.assertIn("<LogonType>InteractiveToken</LogonType>", xml_text)
        self.assertIn(r"<Command>C:\Program Files\ZoneLock\ZoneLock.exe</Command>", xml_text)

        with mock.patch.object(win32_api, "is_running_as_admin", return_value=True), \
             mock.patch.object(win32_api, "_is_registry_autostart_enabled", return_value=True), \
             mock.patch.object(win32_api, "_get_autostart_task_xml", return_value=None), \
             mock.patch.object(win32_api, "set_autostart_windows", return_value=True) as mock_set:
            self.assertTrue(win32_api.sync_elevated_autostart_if_needed())
            mock_set.assert_called_once_with(True, as_admin=True)

        with tempfile.TemporaryDirectory() as td:
            settings_path = os.path.join(td, "settings.json")
            with mock.patch.object(presets, "get_settings_file_path", return_value=settings_path), \
                 mock.patch.object(sys, "argv", ["ZoneLock.exe"]), \
                 mock.patch.object(win32_api, "enable_dpi_awareness"), \
                 mock.patch.object(win32_api, "acquire_single_instance_mutex", return_value=123), \
                 mock.patch.object(win32_api, "release_single_instance_mutex") as mock_rel, \
                 mock.patch.object(win32_api, "is_running_as_admin", return_value=False), \
                 mock.patch.object(win32_api, "restart_as_admin", return_value=True) as mock_elev:
                main_mod.main()
                mock_rel.assert_called_once_with(123)
                mock_elev.assert_called_once_with(preserve_minimized=True)

            with mock.patch.object(presets, "get_settings_file_path", return_value=settings_path), \
                 mock.patch.object(sys, "argv", ["ZoneLock.exe", "--tk"]), \
                 mock.patch.object(win32_api, "enable_dpi_awareness"), \
                 mock.patch.object(win32_api, "acquire_single_instance_mutex", return_value=456), \
                 mock.patch.object(win32_api, "release_single_instance_mutex"), \
                 mock.patch.object(win32_api, "is_running_as_admin", return_value=False), \
                 mock.patch.object(win32_api, "restart_as_admin", return_value=False), \
                 mock.patch.object(main_mod.tk, "Tk") as mock_tk, \
                 mock.patch.object(main_mod, "ZoneLockApp"):
                main_mod.main()
                self.assertFalse(presets.get_prefer_admin())
                mock_tk.assert_called_once()

            with mock.patch.object(presets, "get_settings_file_path", return_value=settings_path), \
                 mock.patch.object(sys, "argv", ["ZoneLock.exe", "--install-autostart"]), \
                 mock.patch.object(win32_api, "is_running_as_admin", return_value=True), \
                 mock.patch.object(win32_api, "set_autostart_windows", return_value=True) as mock_inst:
                main_mod.main()
                mock_inst.assert_called_once_with(True, as_admin=True)
                self.assertTrue(presets.get_prefer_admin())

    def test_theme_persistence_and_webui_bridge_and_autostart_guard(self) -> None:
        from ui_web_bridge import ZoneLockWebBridge

        with tempfile.TemporaryDirectory() as td:
            settings_path = os.path.join(td, "settings.json")
            with mock.patch.object(presets, "get_settings_file_path", return_value=settings_path):
                # Default when missing is dark
                self.assertEqual(presets.get_ui_theme(), "dark")
                self.assertTrue(presets.set_ui_theme("light"))
                self.assertEqual(presets.get_ui_theme(), "light")
                self.assertTrue(presets.set_ui_theme("dark"))
                self.assertEqual(presets.get_ui_theme(), "dark")
                # Invalid value falls back safely
                with open(settings_path, "w", encoding="utf-8-sig") as f:
                    f.write('{"theme": "invalid", "prefer_admin": true}')
                self.assertEqual(presets.get_ui_theme(), "dark")
                self.assertTrue(presets.get_prefer_admin())

                # Verify WebUI bridge persists theme & exposes prefer_admin
                root = tk.Tk()
                root.withdraw()
                try:
                    app = mock.MagicMock()
                    app.ui_theme = "dark"
                    app.search_var = tk.StringVar(root, value="")
                    app.status_var = tk.StringVar(root, value="Sẵn sàng")
                    app.monitor_var = tk.StringVar(root, value="Màn 1")
                    app.preset_var = tk.StringVar(root, value="")
                    app.gap_var = tk.StringVar(root, value="0")
                    app.screen_target_var = tk.StringVar(root, value="Màn 1")
                    app.screen_orient_var = tk.StringVar(root, value="Theo Hàng")
                    app.screen_pattern_var = tk.StringVar(root, value="")
                    app.saved_preset_var = tk.StringVar(root, value="")
                    app.layout_frozen_var = tk.BooleanVar(root, value=False)
                    app.auto_add_var = tk.BooleanVar(root, value=True)
                    app.show_floating_pill_var = tk.BooleanVar(root, value=False)
                    app.auto_minimize_var = tk.BooleanVar(root, value=True)
                    app.auto_hide_panel_var = tk.BooleanVar(root, value=True)
                    app.autostart_var = tk.BooleanVar(root, value=False)
                    app.prefer_admin_var = tk.BooleanVar(root, value=True)
                    app.selected_hwnds = []
                    app.all_windows = []
                    app.window_map = {}
                    app.free_move_hwnds = set()
                    app.free_move_processes = set()
                    app.table_filter_mode = "all"
                    app.hwnd_monitor_map = {}
                    app.monitors = []
                    app.saved_presets = []
                    app.shielded_monitors = set()
                    app._active_span_mode = False
                    app._is_span_mode.return_value = False
                    app._is_multi_monitor_mode.return_value = False
                    app.lock_manager.active = False
                    app.lock_manager.slots = {}
                    app.lock_manager.get_locked_hwnds.return_value = set()
                    app.monitor_combo = {"values": ["Màn 1"]}
                    app.preset_combo = {"values": []}
                    app.screen_target_combo = {"values": ["Màn 1"]}

                    def _set_theme(t: str) -> str:
                        app.ui_theme = t
                        presets.set_ui_theme(t)
                        app.tray.set_theme(t)
                        return t

                    app.set_ui_theme.side_effect = _set_theme

                    ctrl = mock.MagicMock()
                    ctrl.run_on_tk.side_effect = lambda fn, timeout=5.0: fn()
                    bridge = ZoneLockWebBridge(app, ctrl)

                    st = bridge.get_state()
                    self.assertEqual(st["theme"], "dark")
                    self.assertTrue(st["options"]["prefer_admin"])

                    st2 = bridge.set_theme("light")
                    self.assertEqual(st2["theme"], "light")
                    self.assertEqual(presets.get_ui_theme(), "light")
                    app.tray.set_theme.assert_called_with("light")

                    st3 = bridge.set_gap("not-a-number")
                    self.assertEqual(st3["gap"], "0")
                    st4 = bridge.set_gap(99)
                    self.assertEqual(st4["gap"], "32")

                    # Autostart guard: refuse to silently downgrade when prefer_admin=True & not admin
                    real_app = main_mod.ZoneLockApp.__new__(main_mod.ZoneLockApp)
                    real_app.root = root
                    real_app.autostart_var = tk.BooleanVar(root, value=True)
                    real_app.prefer_admin_var = tk.BooleanVar(root, value=True)
                    real_app.status_var = tk.StringVar(root, value="")
                    real_app._show_messagebox = mock.MagicMock()
                    with mock.patch.object(win32_api, "is_running_as_admin", return_value=False), \
                         mock.patch.object(win32_api, "is_autostart_enabled", return_value=False), \
                         mock.patch.object(win32_api, "set_autostart_windows") as mock_auto:
                        real_app._toggle_autostart()
                        mock_auto.assert_not_called()
                        self.assertFalse(real_app.autostart_var.get())
                        real_app._show_messagebox.assert_called_once()
                finally:
                    root.destroy()

        html_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "web_ui",
            "index.html",
        )
        with open(html_path, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn('data-opt="prefer_admin"', html)
        self.assertIn('id="delPresetModal"', html)
        self.assertIn("--free-card-bg: #F59E0B", html)
        self.assertIn("--lock-card-bg: #B91C2E", html)
        # Ensure pywebviewready does NOT overwrite saved theme before get_state
        ready_idx = html.index('addEventListener("pywebviewready"')
        ready_block = html[ready_idx : ready_idx + 120]
        self.assertIn("get_state", ready_block)
        self.assertNotIn("set_theme", ready_block)

    def test_boot_restore_watcher_and_empty_tree_save_guard(self) -> None:
        self.assertIn("OperationStatusWindow", win32_api.IGNORED_CLASSES)

        root = tk.Tk()
        root.withdraw()
        try:
            mon1 = win32_api.MonitorInfo(
                hmonitor=1,
                index=1,
                device_name=r"\\.\DISPLAY1",
                full_rect=win32_api.Rect(0, 0, 1920, 1080),
                work_area=win32_api.Rect(0, 0, 1920, 1040),
                is_primary=True,
                dpi_percent=100,
            )
            with tempfile.TemporaryDirectory() as td:
                sess_path = os.path.join(td, "last_session.json")
                with mock.patch.object(presets, "get_last_session_file_path", return_value=sess_path), \
                     mock.patch.object(win32_api, "enumerate_monitors", return_value=[mon1]), \
                     mock.patch.object(win32_api, "scan_open_windows", return_value=[]):
                    app = main_mod.ZoneLockApp(root, start_minimized=True)
                    # Seed valid cached session
                    valid_tree = {r"\\.\DISPLAY1": {"type": "leaf", "slot_index": 0}}
                    valid_slots = [{"slot_index": 0, "monitor_device": r"\\.\DISPLAY1", "process_name": "app.exe", "exe_path": "", "title": "App", "shielded": False}]
                    app._last_session_trees_cache = valid_tree
                    app._last_session_slots_cache = valid_slots
                    app.lock_manager.active = True
                    app.current_monitor_trees = {1: None}  # all closed during shutdown
                    app._save_last_session()
                    saved = presets.load_last_session()
                    self.assertIsNotNone(saved)
                    assert saved is not None
                    self.assertEqual(saved["monitor_trees"], valid_tree)
                    self.assertEqual(saved["slots"], valid_slots)

                    # Boot with empty windows, was_locked=True, auto_add=True -> arms watcher
                    app.lock_manager.active = False
                    app.all_windows = []
                    app.window_map = {}
                    app.auto_add_var.set(True)
                    empty_boot_data = {
                        "version": "3.1",
                        "monitor_mode": r"\\.\DISPLAY1",
                        "gap": 0,
                        "auto_minimize": True,
                        "auto_add": True,
                        "auto_hide_panel": False,
                        "layout_frozen": False,
                        "show_floating_pill": False,
                        "free_move_processes": [],
                        "free_move_windows": [],
                        "custom_screen_patterns": {},
                        "shielded_monitor_devices": [],
                        "was_locked": True,
                        "monitor_trees": {},
                        "slots": [],
                    }
                    presets.save_last_session(empty_boot_data)
                    app._restore_last_session_on_startup()
                    self.assertIsNotNone(app._pending_boot_data)
                    self.assertIsNotNone(app._boot_restore_job)

                    # Once an app opens, _poll_boot_restore restores & locks it instead of looping
                    w1 = win32_api.WindowInfo(
                        hwnd=501,
                        pid=5010,
                        process_name="msedge.exe",
                        exe_path=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                        title="Edge",
                        class_name="Chrome_WidgetWin_1",
                        is_minimized=False,
                    )
                    with mock.patch.object(win32_api, "scan_open_windows", return_value=[w1]), \
                         mock.patch.object(app, "_apply_trees_and_lock") as mock_apply:
                        app._poll_boot_restore()
                        self.assertIsNone(app._pending_boot_data)
                        mock_apply.assert_called_once()
                        kwargs = mock_apply.call_args.kwargs
                        self.assertTrue(kwargs["lock"])
                        self.assertEqual(len(kwargs["slots"]), 1)
                        self.assertEqual(kwargs["slots"][0].hwnd, 501)

                    # Cancelling via unlock_all clears pending boot watcher
                    app._schedule_boot_restore(empty_boot_data)
                    self.assertIsNotNone(app._pending_boot_data)
                    app.unlock_all()
                    self.assertIsNone(app._pending_boot_data)
                    self.assertIsNone(app._boot_restore_job)
                    app._quit_app()
        finally:
            try:
                root.destroy()
            except Exception:
                pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
