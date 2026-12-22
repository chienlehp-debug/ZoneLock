import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
import queue
import threading
import time
from typing import Callable, Dict, List, Optional, Set, Tuple

import presets
import win32_api

HOTKEY_PANIC_ID = 9001
MAX_QUEUE_SIZE = 2048
MAX_EVENTS_PER_TICK = 400

_EVENT_PRIORITY = {
    "LOC": 1,
    "MOVESTART": 2,
    "MOVEEND": 3,
    "MIN_START": 4,
    "HIDE": 4,
    "CLOAKED": 4,
    "MIN_END": 4,
    "SHOW": 4,
    "UNCLOAKED": 4,
    "DESTROY": 5,
}


@dataclass
class LockedSlot:
    slot_index: int
    rect: win32_api.Rect
    hwnd: int
    process_name: str
    exe_path: str
    title: str
    state: str = "ACTIVE"  # "ACTIVE" | "MINIMIZED" | "MAXIMIZED" | "CLOSED"
    last_enforced_at: float = 0.0
    startup_grace_until: float = 0.0
    effective_min_w: int = 0
    effective_min_h: int = 0
    effective_max_w: int = 0
    effective_max_h: int = 0
    is_span: bool = False
    bounds: Optional[win32_api.Rect] = None
    wm_min_w: int = 0
    wm_min_h: int = 0
    last_actual_rect: Optional[win32_api.Rect] = None
    _enforce_stall_count: int = 0
    _enforce_backoff_until: float = 0.0
    _last_target_rect: Optional[win32_api.Rect] = None

    def reset_min_size_cache(self, clear_wm_min: bool = False) -> None:
        self.effective_min_w = 0
        self.effective_min_h = 0
        self.effective_max_w = 0
        self.effective_max_h = 0
        if clear_wm_min:
            self.wm_min_w = 0
            self.wm_min_h = 0
        self.last_actual_rect = None
        self._enforce_stall_count = 0
        self._enforce_backoff_until = 0.0
        self._last_target_rect = None

    def expected_size(self) -> Tuple[int, int]:
        expected_w = max(self.rect.width, self.effective_min_w)
        if self.effective_max_w > 0:
            expected_w = min(expected_w, self.effective_max_w)
        expected_h = max(self.rect.height, self.effective_min_h)
        if self.effective_max_h > 0:
            expected_h = min(expected_h, self.effective_max_h)
        return expected_w, expected_h

    def expected_rect(self) -> win32_api.Rect:
        exp_w, exp_h = self.expected_size()
        if self.bounds is not None and (
            exp_w > self.rect.width or exp_h > self.rect.height
        ):
            return win32_api.clamp_rect_to_bounds(self.rect, exp_w, exp_h, self.bounds)
        return win32_api.Rect(
            self.rect.left,
            self.rect.top,
            self.rect.left + exp_w,
            self.rect.top + exp_h,
        )

    def clamp_tuple(self) -> Tuple[int, int, int, int]:
        return (
            self.effective_min_w,
            self.effective_min_h,
            self.effective_max_w,
            self.effective_max_h,
        )

    def record_move_result(self, res: Optional[win32_api.MoveResult]) -> None:
        if not res or not res.success or res.actual_rect is None:
            return
        act = res.actual_rect
        prev_act = self.last_actual_rect
        self.last_actual_rect = act
        same_target = self._last_target_rect == self.rect
        self._last_target_rect = win32_api.Rect(
            self.rect.left, self.rect.top, self.rect.right, self.rect.bottom
        )

        clamped_for_act = win32_api.clamp_rect_to_bounds(
            self.rect, act.width, act.height, self.bounds
        )
        if (
            abs(act.left - clamped_for_act.left) <= 4
            and abs(act.top - clamped_for_act.top) <= 4
        ):
            self.effective_min_w = (
                act.width if act.width > self.rect.width + 4 else 0
            )
            self.effective_min_h = (
                act.height if act.height > self.rect.height + 4 else 0
            )
            self.effective_max_w = (
                act.width if 0 < act.width < self.rect.width - 4 else 0
            )
            self.effective_max_h = (
                act.height if 0 < act.height < self.rect.height - 4 else 0
            )
        else:
            self.effective_min_w = 0
            self.effective_min_h = 0
            self.effective_max_w = 0
            self.effective_max_h = 0

        exp_rect = self.expected_rect()
        matched = (
            abs(act.left - exp_rect.left) <= 4
            and abs(act.top - exp_rect.top) <= 4
            and abs(act.width - exp_rect.width) <= 4
            and abs(act.height - exp_rect.height) <= 4
        )
        if matched:
            self._enforce_stall_count = 0
            self._enforce_backoff_until = 0.0
        elif same_target and prev_act == act:
            self._enforce_stall_count += 1
            if self._enforce_stall_count >= 3:
                self._enforce_backoff_until = time.monotonic() + 5.0
        else:
            self._enforce_stall_count = 1
            self._enforce_backoff_until = 0.0


class _WinEventHookThread(threading.Thread):
    def __init__(
        self,
        event_queue: "queue.Queue[Tuple[str, int]]",
        get_tracked_hwnds: Callable[[], Set[int]],
        get_ignored_hwnds: Callable[[], Set[int]],
        is_auto_add_on: Callable[[], bool],
    ) -> None:
        super().__init__(daemon=True, name="ZoneLock-HookThread")
        self._queue = event_queue
        self._get_tracked_hwnds = get_tracked_hwnds
        self._get_ignored_hwnds = get_ignored_hwnds
        self._is_auto_add_on = is_auto_add_on
        self._ready = threading.Event()
        self.native_tid: int = 0
        self.hotkey_ok: bool = False
        self._callback_ref: Optional[win32_api.WinEventProcType] = None
        self._last_loc_emit: Dict[int, float] = {}
        self._last_cand_emit: Dict[int, float] = {}
        self._last_err_log_at: float = 0.0

    def _prune_emit_cache(self, cache: Dict[int, float], now: float, max_age: float) -> None:
        if len(cache) <= 256:
            return
        cutoff = now - max_age
        for k in [hk for hk, ts in cache.items() if ts < cutoff]:
            cache.pop(k, None)
        if len(cache) > 512:
            cache.clear()

    def _safe_put(self, item: Tuple[str, int], critical: bool = False) -> None:
        if not critical and self._queue.qsize() >= MAX_QUEUE_SIZE:
            return
        self._queue.put(item)

    def _on_win_event(
        self,
        _hook: int,
        event: int,
        hwnd: int,
        id_object: int,
        id_child: int,
        _event_thread: int,
        _event_time: int,
    ) -> None:
        try:
            if id_object != win32_api.OBJID_WINDOW or id_child != win32_api.CHILDID_SELF:
                return
            if not hwnd:
                return

            hwnd_int = hwnd
            tracked = self._get_tracked_hwnds()
            if hwnd_int not in tracked:
                if (
                    event
                    in (
                        win32_api.EVENT_OBJECT_SHOW,
                        win32_api.EVENT_OBJECT_UNCLOAKED,
                        win32_api.EVENT_SYSTEM_FOREGROUND,
                        win32_api.EVENT_OBJECT_NAMECHANGE,
                    )
                    and self._is_auto_add_on()
                ):
                    if hwnd_int in self._get_ignored_hwnds():
                        return
                    now = time.monotonic()
                    min_gap = 0.25 if event == win32_api.EVENT_OBJECT_NAMECHANGE else 0.05
                    if (now - self._last_cand_emit.get(hwnd_int, 0.0)) < min_gap:
                        return
                    self._prune_emit_cache(self._last_cand_emit, now, 10.0)
                    self._last_cand_emit[hwnd_int] = now
                    self._safe_put(("CANDIDATE", hwnd_int))
                return

            if event == win32_api.EVENT_SYSTEM_MOVESIZESTART:
                self._safe_put(("MOVESTART", hwnd_int), critical=True)
            elif event == win32_api.EVENT_SYSTEM_MOVESIZEEND:
                self._safe_put(("MOVEEND", hwnd_int), critical=True)
            elif event == win32_api.EVENT_SYSTEM_MINIMIZESTART:
                self._safe_put(("MIN_START", hwnd_int), critical=True)
            elif event == win32_api.EVENT_SYSTEM_MINIMIZEEND:
                self._safe_put(("MIN_END", hwnd_int), critical=True)
            elif event == win32_api.EVENT_OBJECT_DESTROY:
                self._safe_put(("DESTROY", hwnd_int), critical=True)
            elif event == win32_api.EVENT_OBJECT_HIDE:
                self._safe_put(("HIDE", hwnd_int), critical=True)
            elif event == win32_api.EVENT_OBJECT_SHOW:
                self._safe_put(("SHOW", hwnd_int), critical=True)
            elif event == win32_api.EVENT_OBJECT_CLOAKED:
                self._safe_put(("CLOAKED", hwnd_int), critical=True)
            elif event == win32_api.EVENT_OBJECT_UNCLOAKED:
                self._safe_put(("UNCLOAKED", hwnd_int), critical=True)
            elif event == win32_api.EVENT_OBJECT_LOCATIONCHANGE:
                now = time.monotonic()
                if (now - self._last_loc_emit.get(hwnd_int, 0.0)) < 0.008:
                    return
                self._prune_emit_cache(self._last_loc_emit, now, 10.0)
                self._last_loc_emit[hwnd_int] = now
                self._safe_put(("LOC", hwnd_int))
        except Exception as exc:
            now = time.monotonic()
            if (now - self._last_err_log_at) >= 5.0:
                self._last_err_log_at = now
                presets.log_error("_WinEventHookThread._on_win_event", exc)

    def run(self) -> None:
        hooks: List[int] = []
        try:
            self.native_tid = int(win32_api.kernel32.GetCurrentThreadId())
            flags = win32_api.WINEVENT_OUTOFCONTEXT | win32_api.WINEVENT_SKIPOWNPROCESS
            self._callback_ref = win32_api.WinEventProcType(self._on_win_event)

            # Chỉ hook đúng các sự kiện cần thiết để giảm tải sự kiện OS vào Python
            ranges = (
                (win32_api.EVENT_SYSTEM_FOREGROUND, win32_api.EVENT_SYSTEM_FOREGROUND),
                (win32_api.EVENT_SYSTEM_MOVESIZESTART, win32_api.EVENT_SYSTEM_MOVESIZEEND),
                (win32_api.EVENT_SYSTEM_MINIMIZESTART, win32_api.EVENT_SYSTEM_MINIMIZEEND),
                (win32_api.EVENT_OBJECT_DESTROY, win32_api.EVENT_OBJECT_HIDE),
                (win32_api.EVENT_OBJECT_LOCATIONCHANGE, win32_api.EVENT_OBJECT_NAMECHANGE),
                (win32_api.EVENT_OBJECT_CLOAKED, win32_api.EVENT_OBJECT_UNCLOAKED),
            )
            hooks = [
                win32_api.user32.SetWinEventHook(
                    ev_min, ev_max, None, self._callback_ref, 0, 0, flags
                )
                for ev_min, ev_max in ranges
            ]
            if not any(hooks):
                presets.log_error("SetWinEventHook returned no valid hooks")

            self.hotkey_ok = bool(
                win32_api.user32.RegisterHotKey(
                    None,
                    HOTKEY_PANIC_ID,
                    win32_api.MOD_CONTROL
                    | win32_api.MOD_ALT
                    | win32_api.MOD_SHIFT
                    | win32_api.MOD_NOREPEAT,
                    win32_api.VK_R,
                )
            )
            if not self.hotkey_ok:
                presets.log_info("RegisterHotKey(Ctrl+Alt+Shift+R) failed — hotkey may be in use")
            self._ready.set()

            msg = wintypes.MSG()
            while win32_api.user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == win32_api.WM_HOTKEY and msg.wParam == HOTKEY_PANIC_ID:
                    self._queue.put(("PANIC_UNLOCK", 0))
                win32_api.user32.TranslateMessage(ctypes.byref(msg))
                win32_api.user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:
            presets.log_error("_WinEventHookThread.run", exc)
        finally:
            self._ready.set()
            if self.hotkey_ok:
                try:
                    win32_api.user32.UnregisterHotKey(None, HOTKEY_PANIC_ID)
                except Exception:
                    pass
                self.hotkey_ok = False
            for h in hooks:
                if h:
                    try:
                        win32_api.user32.UnhookWinEvent(h)
                    except Exception:
                        pass

    def wait_ready(self, timeout: float = 2.0) -> None:
        self._ready.wait(timeout)

    def stop(self) -> None:
        if self.native_tid:
            win32_api.user32.PostThreadMessageW(
                self.native_tid, win32_api.WM_QUIT, 0, 0
            )


class LockManager:
    def __init__(
        self,
        tk_root,
        on_slot_hidden: Callable[[LockedSlot], None],
        on_slot_unhidden: Callable[[LockedSlot], None],
        on_slot_closed: Callable[[LockedSlot], None],
        on_slot_maximized: Callable[[LockedSlot], None],
        on_slot_unmaximized: Callable[[LockedSlot], None],
        on_slot_resized: Callable[[LockedSlot, win32_api.Rect, bool], None],
        on_slot_moved_monitor: Callable[[LockedSlot, win32_api.Rect], bool],
        on_new_window_opened: Callable[[win32_api.WindowInfo], bool],
        on_panic_unlock: Callable[[], None],
        on_status: Callable[[str], None],
        on_new_windows_opened: Optional[
            Callable[[List[win32_api.WindowInfo]], List[bool]]
        ] = None,
        on_slot_swap: Optional[
            Callable[[LockedSlot, Tuple[int, int]], bool]
        ] = None,
    ) -> None:
        self.root = tk_root
        self.on_slot_hidden = on_slot_hidden
        self.on_slot_unhidden = on_slot_unhidden
        self.on_slot_closed = on_slot_closed
        self.on_slot_maximized = on_slot_maximized
        self.on_slot_unmaximized = on_slot_unmaximized
        self.on_slot_resized = on_slot_resized
        self.on_slot_moved_monitor = on_slot_moved_monitor
        self.on_new_window_opened = on_new_window_opened
        self.on_new_windows_opened = on_new_windows_opened
        self.on_slot_swap = on_slot_swap
        self.on_panic_unlock = on_panic_unlock
        self.on_status = on_status

        self.active: bool = False
        self.paused: bool = False
        self.auto_add_enabled: bool = True
        self.layout_frozen: bool = False
        self.slots: Dict[int, LockedSlot] = {}
        self._hwnd_to_slot: Dict[int, int] = {}
        self._tracked_hwnds_snapshot: Set[int] = set()
        self._known_ignored_hwnds: Set[int] = set()
        self._free_move_processes: Set[str] = set()
        self._free_move_process_hwnds: Set[int] = set()
        self._free_move_hwnds: Set[int] = set()
        self._ignored_hwnds_snapshot: Set[int] = set()
        self._pending_candidates: Dict[int, Tuple[float, float]] = {}
        self._transient_ignored: Dict[int, float] = {}
        self._min_cand_cooldown: Dict[int, float] = {}
        self._relaunch_targets: Dict[int, str] = {}
        self.border_cache: Dict[Tuple[int, int], Tuple[int, int, int, int]] = {}

        self._active_drag_hwnd: Optional[int] = None
        self._drag_via_mouse: bool = False
        self._last_live_resize_at: float = 0.0
        self._last_new_scan_at: float = 0.0

        self._queue: "queue.Queue[Tuple[str, int]]" = queue.Queue()
        self._hook_thread: Optional[_WinEventHookThread] = None
        self._poll_job: Optional[str] = None
        self._watchdog_job: Optional[str] = None
        self._relaunch_jobs: Dict[int, str] = {}

    def _refresh_snapshot(self) -> None:
        self._hwnd_to_slot = {
            slot.hwnd: idx for idx, slot in self.slots.items() if slot.hwnd
        }
        self._tracked_hwnds_snapshot = set(self._hwnd_to_slot.keys())

    def _refresh_ignored_snapshot(self) -> None:
        self._ignored_hwnds_snapshot = (
            self._known_ignored_hwnds
            | self._free_move_hwnds
            | self._free_move_process_hwnds
        )

    def get_locked_hwnds(self) -> Set[int]:
        return self._tracked_hwnds_snapshot

    def get_ignored_hwnds(self) -> Set[int]:
        return self._ignored_hwnds_snapshot

    def is_process_free_move(self, process_name: str) -> bool:
        proc = (process_name or "").strip().lower()
        return bool(proc and proc in self._free_move_processes)

    def set_free_move_processes(self, processes: Set[str]) -> None:
        self._free_move_processes = {
            p.strip().lower() for p in processes if (p or "").strip()
        }
        # Chỉ xóa cache HWND theo process, giữ nguyên các cửa sổ được đánh dấu Tự do riêng lẻ
        self._free_move_process_hwnds.clear()
        self._refresh_ignored_snapshot()

    def set_free_move_hwnds(self, hwnds: Set[int]) -> None:
        self._free_move_hwnds = {h for h in hwnds if h}
        self._refresh_ignored_snapshot()

    def mark_free_move_hwnd(self, hwnd: int) -> None:
        if hwnd and hwnd not in self._free_move_hwnds:
            self._free_move_hwnds.add(hwnd)
            self._refresh_ignored_snapshot()

    def unmark_free_move_hwnd(self, hwnd: int) -> None:
        changed = False
        if hwnd in self._free_move_hwnds:
            self._free_move_hwnds.discard(hwnd)
            changed = True
        if hwnd in self._free_move_process_hwnds:
            self._free_move_process_hwnds.discard(hwnd)
            changed = True
        if changed:
            self._refresh_ignored_snapshot()

    def mark_ignored_hwnd(self, hwnd: int) -> None:
        if hwnd and hwnd not in self._known_ignored_hwnds:
            self._known_ignored_hwnds.add(hwnd)
            self._refresh_ignored_snapshot()

    def unmark_ignored_hwnd(self, hwnd: int) -> None:
        changed = False
        if hwnd in self._known_ignored_hwnds:
            self._known_ignored_hwnds.discard(hwnd)
            changed = True
        if hwnd in self._free_move_hwnds:
            self._free_move_hwnds.discard(hwnd)
            changed = True
        if hwnd in self._free_move_process_hwnds:
            self._free_move_process_hwnds.discard(hwnd)
            changed = True
        if changed:
            self._refresh_ignored_snapshot()

    def clear_hwnd_border_cache(self, hwnd: int) -> None:
        if not hwnd:
            return
        for key in [k for k in self.border_cache if k[0] == hwnd]:
            self.border_cache.pop(key, None)

    def clear_border_cache(self) -> None:
        self.border_cache.clear()

    def start_lock(
        self,
        slots: List[LockedSlot],
        auto_add_enabled: bool = True,
        layout_frozen: bool = False,
        extra_ignored_hwnds: Optional[Set[int]] = None,
        free_move_processes: Optional[Set[str]] = None,
        free_move_hwnds: Optional[Set[int]] = None,
    ) -> bool:
        self.stop_lock()
        self.auto_add_enabled = auto_add_enabled
        self.layout_frozen = layout_frozen
        if free_move_processes is not None:
            self._free_move_processes = {
                p.strip().lower() for p in free_move_processes if (p or "").strip()
            }
        self._free_move_process_hwnds.clear()
        self._free_move_hwnds = {h for h in free_move_hwnds if h} if free_move_hwnds else set()
        self.slots = {s.slot_index: s for s in slots}
        self._refresh_snapshot()

        # Chỉ bỏ qua các cửa sổ khác đang MỞ SẴN trên màn hình (không bỏ qua app đang thu nhỏ)
        my_pid = os.getpid()
        open_other = win32_api.scan_open_windows(
            exclude_pid=my_pid,
            skip_hwnds=self._tracked_hwnds_snapshot,
            include_minimized=False,
        )
        self._known_ignored_hwnds = set()
        for w in open_other:
            if w.hwnd in self._free_move_hwnds:
                continue
            if self.is_process_free_move(w.process_name):
                self._free_move_process_hwnds.add(w.hwnd)
            else:
                self._known_ignored_hwnds.add(w.hwnd)
        if extra_ignored_hwnds:
            self._known_ignored_hwnds.update(extra_ignored_hwnds)
        self._refresh_ignored_snapshot()

        self.active = True
        self.paused = False

        # Tách biệt auto_add khỏi layout_frozen: Khóa bố cục chỉ chống co kéo vách ngăn bằng tay
        self._hook_thread = _WinEventHookThread(
            self._queue,
            self.get_locked_hwnds,
            self.get_ignored_hwnds,
            lambda: self.auto_add_enabled and not self.paused,
        )
        self._hook_thread.start()
        self._hook_thread.wait_ready()

        now = time.monotonic()
        for slot in list(self.slots.values()):
            if slot.state == "CLOSED" or not slot.hwnd or not win32_api.is_window_alive(slot.hwnd):
                slot.state = "CLOSED"
            elif win32_api.is_window_minimized(slot.hwnd) or not win32_api.is_window_effectively_visible(slot.hwnd):
                slot.state = "MINIMIZED"
            elif win32_api.is_window_maximized(slot.hwnd) and now >= slot.startup_grace_until:
                slot.state = "MAXIMIZED"
            else:
                slot.state = "ACTIVE"

        self._schedule_loops()
        return self._hook_thread.hotkey_ok

    def add_slot(self, slot: LockedSlot) -> None:
        self.slots[slot.slot_index] = slot
        self.unmark_ignored_hwnd(slot.hwnd)
        self._pending_candidates.pop(slot.hwnd, None)
        self._refresh_snapshot()

    def remove_slot(self, slot_index: int) -> Optional[LockedSlot]:
        removed = self.slots.pop(slot_index, None)
        if removed and removed.hwnd:
            for key in [k for k in self.border_cache if k[0] == removed.hwnd]:
                self.border_cache.pop(key, None)
        self._refresh_snapshot()
        return removed

    def pause(self) -> None:
        self.paused = True
        self._active_drag_hwnd = None
        self._drag_via_mouse = False
        self._pending_candidates.clear()

    def resume(self, enforce: bool = True) -> None:
        self.paused = False
        if not self.active:
            return
        while not self._queue.empty():
            try:
                ev_type, _hwnd = self._queue.get_nowait()
                if ev_type == "PANIC_UNLOCK":
                    self.on_panic_unlock()
                    return
            except queue.Empty:
                break
        if enforce:
            for slot in self.slots.values():
                if (
                    slot.state == "ACTIVE"
                    and win32_api.is_window_effectively_visible(slot.hwnd)
                ):
                    self._enforce_slot_rect(slot, force=True)

    def update_rects(
        self,
        rects_by_slot: Dict[int, win32_api.Rect],
        bounds_by_slot: Optional[Dict[int, win32_api.Rect]] = None,
    ) -> None:
        self.clear_border_cache()
        to_move: List[Tuple[int, win32_api.Rect, LockedSlot]] = []
        for idx, slot in self.slots.items():
            if idx in rects_by_slot:
                slot.rect = rects_by_slot[idx]
                if bounds_by_slot is not None and idx in bounds_by_slot:
                    slot.bounds = bounds_by_slot[idx]
                slot.reset_min_size_cache(clear_wm_min=True)
                if (
                    slot.state == "ACTIVE"
                    and slot.hwnd
                    and win32_api.is_window_effectively_visible(slot.hwnd)
                    and not win32_api.is_window_minimized(slot.hwnd)
                    and not win32_api.is_window_maximized(slot.hwnd)
                ):
                    to_move.append((slot.hwnd, slot.rect, slot))

        if to_move:
            now = time.monotonic()
            bounds_map = {
                h: slot.bounds for h, _r, slot in to_move if slot.bounds is not None
            }
            results = win32_api.batch_move_windows_quick(
                [(h, r) for h, r, _ in to_move],
                border_cache=self.border_cache,
                skip_min_max=True,
                bounds_by_hwnd=bounds_map or None,
            )
            for h, _r, slot in to_move:
                slot.last_enforced_at = now
                slot.record_move_result(results.get(h))

    def update_slots_after_edit(self, updated_slots: List[LockedSlot]) -> None:
        self.slots = {s.slot_index: s for s in updated_slots}
        for s in self.slots.values():
            s.reset_min_size_cache(clear_wm_min=True)
        self._refresh_snapshot()
        to_move = [
            (slot.hwnd, slot.rect, slot)
            for slot in self.slots.values()
            if slot.state == "ACTIVE"
            and slot.hwnd
            and win32_api.is_window_effectively_visible(slot.hwnd)
            and not win32_api.is_window_minimized(slot.hwnd)
            and not win32_api.is_window_maximized(slot.hwnd)
        ]
        if to_move:
            now = time.monotonic()
            bounds_map = {
                h: slot.bounds for h, _r, slot in to_move if slot.bounds is not None
            }
            results = win32_api.batch_move_windows_quick(
                [(h, r) for h, r, _ in to_move],
                border_cache=self.border_cache,
                skip_min_max=True,
                bounds_by_hwnd=bounds_map or None,
            )
            for h, _r, slot in to_move:
                slot.last_enforced_at = now
                slot.record_move_result(results.get(h))

    def stop_lock(self) -> None:
        self.active = False
        self.paused = False
        self._active_drag_hwnd = None
        self._drag_via_mouse = False
        self._relaunch_targets.clear()
        self._pending_candidates.clear()
        self._transient_ignored.clear()
        self._min_cand_cooldown.clear()
        self.border_cache.clear()

        if self._poll_job:
            try:
                self.root.after_cancel(self._poll_job)
            except Exception:
                pass
            self._poll_job = None

        if self._watchdog_job:
            try:
                self.root.after_cancel(self._watchdog_job)
            except Exception:
                pass
            self._watchdog_job = None

        for job in list(self._relaunch_jobs.values()):
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
        self._relaunch_jobs.clear()

        if self._hook_thread is not None:
            self._hook_thread.stop()
            self._hook_thread.join(timeout=1.0)
            self._hook_thread = None

        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

        self.slots.clear()
        self._known_ignored_hwnds.clear()
        self._free_move_hwnds.clear()
        self._free_move_process_hwnds.clear()
        self._refresh_ignored_snapshot()
        self._refresh_snapshot()

    def launch_and_capture_for_slot(self, slot_index: int, timeout: float = 10.0) -> bool:
        """Mở file .exe của 1 ô trống và tự động thu bắt cửa sổ mới nạp vào ô."""
        slot = self.slots.get(slot_index)
        if not slot or not slot.exe_path:
            return False
        before_hwnds = {
            w.hwnd for w in win32_api.scan_open_windows(exclude_pid=os.getpid())
        }
        self._relaunch_targets[slot_index] = slot.process_name.lower()
        if not win32_api.launch_executable(slot.exe_path):
            self._relaunch_targets.pop(slot_index, None)
            return False
        self._watch_relaunched_app(
            slot_index,
            slot.process_name.lower(),
            before_hwnds,
            time.monotonic() + timeout,
        )
        return True

    def _watch_relaunched_app(
        self, slot_index: int, proc_lower: str, before_hwnds: Set[int], deadline: float
    ) -> None:
        if not self.active or slot_index not in self.slots:
            self._relaunch_targets.pop(slot_index, None)
            return
        slot = self.slots[slot_index]
        if slot.state == "ACTIVE":
            self._relaunch_targets.pop(slot_index, None)
            return

        current = win32_api.scan_open_windows(exclude_pid=os.getpid())
        locked = self.get_locked_hwnds()
        for w in current:
            if (
                w.hwnd not in before_hwnds
                and w.hwnd not in locked
                and w.process_name.lower() == proc_lower
            ):
                self._relaunch_jobs.pop(slot_index, None)
                self._relaunch_targets.pop(slot_index, None)
                self.assign_window_to_slot(slot_index, w)
                return

        if time.monotonic() < deadline:
            job = self.root.after(
                350,
                lambda: self._watch_relaunched_app(
                    slot_index, proc_lower, before_hwnds, deadline
                ),
            )
            self._relaunch_jobs[slot_index] = job
        else:
            self._relaunch_jobs.pop(slot_index, None)
            self._relaunch_targets.pop(slot_index, None)
            if slot.state == "CLOSED":
                self.on_slot_closed(slot)

    def assign_window_to_slot(
        self, slot_index: int, win_info: win32_api.WindowInfo
    ) -> None:
        slot = self.slots.get(slot_index)
        if not slot:
            return
        pending_job = self._relaunch_jobs.pop(slot_index, None)
        if pending_job:
            try:
                self.root.after_cancel(pending_job)
            except Exception:
                pass
        self._relaunch_targets.pop(slot_index, None)
        self._pending_candidates.pop(win_info.hwnd, None)

        slot.hwnd = win_info.hwnd
        slot.process_name = win_info.process_name
        slot.exe_path = win_info.exe_path
        slot.title = win_info.title
        slot.state = "ACTIVE"
        slot.startup_grace_until = time.monotonic() + 0.85
        slot.reset_min_size_cache()
        self.clear_hwnd_border_cache(win_info.hwnd)
        self.unmark_ignored_hwnd(win_info.hwnd)
        self._refresh_snapshot()

        self.on_slot_unhidden(slot)
        win32_api.bring_windows_forward([slot.hwnd])
        self.on_status(
            f"Đã gắn {win_info.process_name} vào Ô #{slot_index + 1} và khóa cứng."
        )

    def _schedule_loops(self) -> None:
        self._poll_job = self.root.after(20, self._process_events)
        self._watchdog_job = self.root.after(750, self._watchdog_check)

    def _finish_user_drag(self, hwnd: int) -> None:
        slot_idx = self._hwnd_to_slot.get(hwnd)
        if slot_idx is None:
            return
        slot = self.slots.get(slot_idx)
        if not slot or not win32_api.is_window_alive(hwnd):
            return

        if win32_api.is_window_minimized(hwnd) or not win32_api.is_window_effectively_visible(hwnd):
            if slot.state != "MINIMIZED":
                slot.state = "MINIMIZED"
                self.on_slot_hidden(slot)
            return

        if win32_api.is_window_maximized(hwnd):
            if time.monotonic() < slot.startup_grace_until:
                self._enforce_slot_rect(slot, force=True)
                return
            if slot.state != "MAXIMIZED":
                slot.state = "MAXIMIZED"
                self.on_slot_maximized(slot)
            return

        cur = win32_api.get_extended_frame_rect(hwnd)
        if cur is None:
            return

        # Luôn cho phép kéo thủ công cửa sổ sang màn hình khác (kể cả khi đang Khóa bố cục)
        if self.on_slot_moved_monitor(slot, cur):
            return

        exp_rect = slot.expected_rect()
        dw = abs(cur.width - exp_rect.width)
        dh = abs(cur.height - exp_rect.height)
        move_dx = abs(cur.left - exp_rect.left)
        move_dy = abs(cur.top - exp_rect.top)

        # Kéo app đè lên app khác trong cùng màn hình -> đổi vị trí 2 ô (kể cả khi Khóa bố cục)
        if (
            self.on_slot_swap is not None
            and max(move_dx, move_dy) >= 24
            and dw <= 24
            and dh <= 24
        ):
            drop_pos = win32_api.get_cursor_pos()
            if self.on_slot_swap(slot, drop_pos):
                return

        # Nếu đang bật Khóa bố cục: không cho phép đổi kích thước trên cùng màn hình
        if self.layout_frozen:
            self._enforce_slot_rect(slot, force=True)
            return

        if dw > 6 or dh > 6:
            # Người dùng vừa thay đổi kích thước cửa sổ trên cùng màn hình -> co kéo các ô khác theo
            self.on_slot_resized(slot, cur, False)
            return

        # Cùng màn hình & cùng kích thước -> kéo khít lại vị trí ô
        self._enforce_slot_rect(slot, force=True)

    def _enqueue_candidate(self, hwnd: int, delay: float = 0.14) -> None:
        if (
            not hwnd
            or hwnd in self._tracked_hwnds_snapshot
            or hwnd in self._ignored_hwnds_snapshot
        ):
            return
        now = time.monotonic()
        if now < self._transient_ignored.get(hwnd, 0.0):
            return
        if now < self._min_cand_cooldown.get(hwnd, 0.0):
            return
        if hwnd in self._pending_candidates:
            return
        self._pending_candidates[hwnd] = (now + delay, now + 3.0)

    def _flush_pending_candidates(self) -> None:
        if not self.auto_add_enabled or self.paused:
            self._pending_candidates.clear()
            return
        if not self._pending_candidates:
            return

        now = time.monotonic()
        if len(self._transient_ignored) > 256:
            self._transient_ignored = {
                h: t for h, t in self._transient_ignored.items() if t > now
            }
        if len(self._min_cand_cooldown) > 256:
            self._min_cand_cooldown = {
                h: t for h, t in self._min_cand_cooldown.items() if t > now
            }

        pending_procs = set(self._relaunch_targets.values())
        my_pid = os.getpid()
        ready_windows: List[win32_api.WindowInfo] = []
        ignored_added = False

        for hwnd, (ready_at, deadline) in list(self._pending_candidates.items()):
            if hwnd in self._tracked_hwnds_snapshot or hwnd in self._ignored_hwnds_snapshot:
                self._pending_candidates.pop(hwnd, None)
                continue
            if now < ready_at:
                continue

            status, win_info = win32_api.inspect_window_candidate(
                hwnd, exclude_pid=my_pid
            )
            if status == "IGNORE":
                self._pending_candidates.pop(hwnd, None)
                if not win32_api.is_window_alive(hwnd):
                    self._known_ignored_hwnds.add(hwnd)
                    ignored_added = True
                elif win32_api.is_window_minimized(hwnd):
                    self._min_cand_cooldown[hwnd] = now + 2.0
                else:
                    # Bỏ qua tạm 5s đề phòng app nặng (CAD/Electron) đổi style từ splash sang cửa sổ chính
                    self._transient_ignored[hwnd] = now + 5.0
                continue

            if status == "PENDING":
                if now >= deadline:
                    self._pending_candidates.pop(hwnd, None)
                else:
                    self._pending_candidates[hwnd] = (now + 0.14, deadline)
                continue

            if win_info is None:
                self._pending_candidates.pop(hwnd, None)
                continue

            if win_info.hwnd in self._free_move_hwnds:
                self._pending_candidates.pop(hwnd, None)
                continue

            if self.is_process_free_move(win_info.process_name):
                self._pending_candidates.pop(hwnd, None)
                self._free_move_process_hwnds.add(win_info.hwnd)
                ignored_added = True
                continue

            if win_info.process_name.lower() in pending_procs:
                if now >= deadline:
                    self._pending_candidates.pop(hwnd, None)
                else:
                    self._pending_candidates[hwnd] = (now + 0.18, deadline)
                continue

            self._pending_candidates.pop(hwnd, None)
            self._transient_ignored.pop(hwnd, None)
            self._min_cand_cooldown.pop(hwnd, None)
            ready_windows.append(win_info)

        if ready_windows:
            if self.on_new_windows_opened is not None:
                accepted = self.on_new_windows_opened(ready_windows)
                for w, ok in zip(ready_windows, accepted, strict=True):
                    if not ok:
                        self._known_ignored_hwnds.add(w.hwnd)
                        ignored_added = True
            else:
                for w in ready_windows:
                    if not self.on_new_window_opened(w):
                        self._known_ignored_hwnds.add(w.hwnd)
                        ignored_added = True

        if ignored_added:
            self._refresh_ignored_snapshot()

    def _scan_for_newly_opened_windows(self) -> None:
        if not self.auto_add_enabled or self.paused:
            return
        now = time.monotonic()
        if (now - self._last_new_scan_at) < 0.45:
            return
        self._last_new_scan_at = now

        # Bỏ qua mọi HWND đã khóa, đã loại trừ, hoặc đang chờ ổn định ngay trong EnumWindows
        active_transient = {h for h, t in self._transient_ignored.items() if t > now}
        skip_set = (
            self._tracked_hwnds_snapshot
            | self._ignored_hwnds_snapshot
            | active_transient
            | set(self._pending_candidates.keys())
        )
        pending_procs = set(self._relaunch_targets.values())
        my_pid = os.getpid()
        new_wins = win32_api.scan_open_windows(
            exclude_pid=my_pid,
            skip_hwnds=skip_set,
            include_minimized=False,
            auto_add_filter=True,
        )
        free_added = False
        for w in new_wins:
            if w.process_name.lower() in pending_procs:
                continue
            if w.hwnd in self._free_move_hwnds:
                continue
            if self.is_process_free_move(w.process_name):
                self._free_move_process_hwnds.add(w.hwnd)
                free_added = True
                continue
            self._enqueue_candidate(w.hwnd, delay=0.06)
        if free_added:
            self._refresh_ignored_snapshot()

    def _process_events(self) -> None:
        if not self.active:
            return

        busy = False
        try:
            latest_events: Dict[int, str] = {}
            panic_triggered = False
            candidate_hwnds: List[int] = []
            drained = 0

            while drained < MAX_EVENTS_PER_TICK:
                try:
                    ev_type, hwnd = self._queue.get_nowait()
                except queue.Empty:
                    break
                drained += 1
                if ev_type == "PANIC_UNLOCK":
                    panic_triggered = True
                    break
                if ev_type == "CANDIDATE":
                    candidate_hwnds.append(hwnd)
                    continue
                prev = latest_events.get(hwnd)
                if prev is None or _EVENT_PRIORITY.get(ev_type, 0) >= _EVENT_PRIORITY.get(prev, 0):
                    latest_events[hwnd] = ev_type

            if panic_triggered:
                self.on_panic_unlock()
                return

            if not self.paused:
                mouse_down = win32_api.is_left_mouse_down()
                now = time.monotonic()

                for ch in candidate_hwnds:
                    self._enqueue_candidate(ch, delay=0.14)

                for hwnd, ev_type in latest_events.items():
                    slot_idx = self._hwnd_to_slot.get(hwnd)
                    if slot_idx is None:
                        continue
                    slot = self.slots.get(slot_idx)
                    if not slot:
                        continue

                    if ev_type == "DESTROY" or not win32_api.is_window_alive(hwnd):
                        if self._active_drag_hwnd == hwnd:
                            self._active_drag_hwnd = None
                        if slot.state != "CLOSED":
                            slot.state = "CLOSED"
                            self.on_slot_closed(slot)
                        continue

                    if (
                        ev_type == "MIN_START"
                        or win32_api.is_window_minimized(hwnd)
                        or not win32_api.is_window_effectively_visible(hwnd)
                    ):
                        if self._active_drag_hwnd == hwnd:
                            self._active_drag_hwnd = None
                        if slot.state != "MINIMIZED":
                            slot.state = "MINIMIZED"
                            self.on_slot_hidden(slot)
                        continue

                    if ev_type in ("MIN_END", "SHOW", "UNCLOAKED") and slot.state == "MINIMIZED":
                        self.clear_hwnd_border_cache(hwnd)
                        if win32_api.is_window_maximized(hwnd) and now >= slot.startup_grace_until:
                            slot.state = "MAXIMIZED"
                            self.on_slot_unhidden(slot)
                            self.on_slot_maximized(slot)
                        else:
                            slot.state = "ACTIVE"
                            self.on_slot_unhidden(slot)
                        continue

                    # Đang bị phóng to toàn màn hình -> tôn trọng full màn hình (trừ app vừa bật mới)
                    if win32_api.is_window_maximized(hwnd):
                        if now < slot.startup_grace_until:
                            self._enforce_slot_rect(slot, force=True)
                            continue
                        if slot.state == "MINIMIZED":
                            self.on_slot_unhidden(slot)
                        if slot.state != "MAXIMIZED":
                            slot.state = "MAXIMIZED"
                            self.on_slot_maximized(slot)
                        continue

                    if slot.state == "MAXIMIZED":
                        slot.state = "ACTIVE"
                        self.on_slot_unmaximized(slot)
                        if not mouse_down:
                            self._enforce_slot_rect(slot, force=True)
                        continue

                    if slot.state == "MINIMIZED":
                        self.clear_hwnd_border_cache(hwnd)
                        slot.state = "ACTIVE"
                        self.on_slot_unhidden(slot)
                        continue

                    if ev_type == "MOVESTART":
                        self._active_drag_hwnd = hwnd
                        self._drag_via_mouse = mouse_down
                        continue

                    if ev_type == "MOVEEND":
                        if self._active_drag_hwnd == hwnd or not mouse_down:
                            self._active_drag_hwnd = None
                            self._drag_via_mouse = False
                            self._finish_user_drag(hwnd)
                        continue

                    # Sự kiện LOC: bỏ qua ngay sau khi ZoneLock tự chỉnh cửa sổ này
                    loc_cooldown = 0.05 if now < slot.startup_grace_until else 0.18
                    if (now - slot.last_enforced_at) < loc_cooldown:
                        continue

                    if mouse_down and not self.layout_frozen and (
                        self._active_drag_hwnd == hwnd or self._active_drag_hwnd is None
                    ):
                        if (now - self._last_live_resize_at) >= 0.016:
                            cur = win32_api.get_extended_frame_rect(hwnd)
                            same_scope = slot.is_span or win32_api.is_same_monitor_for_window_and_rect(
                                hwnd, slot.rect
                            )
                            if cur and same_scope:
                                exp_rect = slot.expected_rect()
                                dw = abs(cur.width - exp_rect.width)
                                dh = abs(cur.height - exp_rect.height)
                                if dw > 4 or dh > 4:
                                    # Trục có đổi kích thước phải giữ ít nhất 1 cạnh neo (tránh DPI scale lúc kéo ngang)
                                    h_anchored = (
                                        abs(cur.left - exp_rect.left) <= 24
                                        or abs(cur.right - exp_rect.right) <= 24
                                    )
                                    v_anchored = (
                                        abs(cur.top - exp_rect.top) <= 24
                                        or abs(cur.bottom - exp_rect.bottom) <= 24
                                    )
                                    if (dw <= 4 or h_anchored) and (dh <= 4 or v_anchored):
                                        self._active_drag_hwnd = hwnd
                                        self._drag_via_mouse = True
                                        self._last_live_resize_at = now
                                        self.on_slot_resized(slot, cur, True)
                    elif not mouse_down and self._active_drag_hwnd != hwnd:
                        self._enforce_slot_rect(slot, force=False)

                if (
                    self._active_drag_hwnd is not None
                    and self._drag_via_mouse
                    and not mouse_down
                ):
                    hwnd = self._active_drag_hwnd
                    self._active_drag_hwnd = None
                    self._drag_via_mouse = False
                    self._finish_user_drag(hwnd)

                self._flush_pending_candidates()

            busy = bool(
                self._active_drag_hwnd is not None
                or self._pending_candidates
                or latest_events
                or candidate_hwnds
                or drained >= MAX_EVENTS_PER_TICK
            )
        except Exception as exc:
            presets.log_error("LockManager._process_events", exc)
        finally:
            if self.active:
                next_ms = 16 if busy else 32
                try:
                    self._poll_job = self.root.after(next_ms, self._process_events)
                except Exception as exc:
                    presets.log_error("LockManager._process_events reschedule", exc)

    def _watchdog_check(self) -> None:
        if not self.active:
            return
        try:
            if not self.paused:
                mouse_down = win32_api.is_left_mouse_down()
                now = time.monotonic()
                for slot in list(self.slots.values()):
                    if not slot.hwnd or not win32_api.is_window_alive(slot.hwnd):
                        if slot.state != "CLOSED":
                            slot.state = "CLOSED"
                            self.on_slot_closed(slot)
                    elif (
                        win32_api.is_window_minimized(slot.hwnd)
                        or not win32_api.is_window_effectively_visible(slot.hwnd)
                    ):
                        if slot.state != "MINIMIZED":
                            slot.state = "MINIMIZED"
                            self.on_slot_hidden(slot)
                    elif win32_api.is_window_maximized(slot.hwnd):
                        if now < slot.startup_grace_until:
                            self._enforce_slot_rect(slot, force=True)
                        else:
                            if slot.state == "MINIMIZED":
                                self.on_slot_unhidden(slot)
                            if slot.state != "MAXIMIZED":
                                slot.state = "MAXIMIZED"
                                self.on_slot_maximized(slot)
                    else:
                        if slot.state == "MINIMIZED":
                            self.clear_hwnd_border_cache(slot.hwnd)
                            slot.state = "ACTIVE"
                            self.on_slot_unhidden(slot)
                        elif slot.state == "MAXIMIZED":
                            slot.state = "ACTIVE"
                            self.on_slot_unmaximized(slot)
                            if not mouse_down:
                                self._enforce_slot_rect(slot, force=True)
                        elif not mouse_down and self._active_drag_hwnd != slot.hwnd:
                            self._enforce_slot_rect(slot, force=False)

                self._scan_for_newly_opened_windows()
        except Exception as exc:
            presets.log_error("LockManager._watchdog_check", exc)
        finally:
            if self.active:
                try:
                    self._watchdog_job = self.root.after(750, self._watchdog_check)
                except Exception as exc:
                    presets.log_error("LockManager._watchdog_check reschedule", exc)

    def _enforce_slot_rect(self, slot: LockedSlot, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now < slot._enforce_backoff_until:
            return
        cooldown = 0.05 if now < slot.startup_grace_until else 0.14
        if not force and (now - slot.last_enforced_at) < cooldown:
            return
        if (
            not slot.hwnd
            or not win32_api.is_window_alive(slot.hwnd)
            or win32_api.is_window_minimized(slot.hwnd)
            or not win32_api.is_window_effectively_visible(slot.hwnd)
        ):
            return
        if win32_api.is_window_maximized(slot.hwnd) and now >= slot.startup_grace_until:
            return

        if not force:
            cur = win32_api.get_extended_frame_rect(slot.hwnd)
            if cur is not None:
                tol = 4
                exp_rect = slot.expected_rect()
                if (
                    abs(cur.left - exp_rect.left) <= tol
                    and abs(cur.top - exp_rect.top) <= tol
                    and abs(cur.width - exp_rect.width) <= tol
                    and abs(cur.height - exp_rect.height) <= tol
                ):
                    slot._enforce_stall_count = 0
                    slot._enforce_backoff_until = 0.0
                    return

        slot.last_enforced_at = now
        res = win32_api.move_window_exact(
            slot.hwnd, slot.rect, quick=True, bounds=slot.bounds
        )
        if not res.success:
            if not win32_api.is_window_alive(slot.hwnd):
                if slot.state != "CLOSED":
                    slot.state = "CLOSED"
                    self.on_slot_closed(slot)
            elif "Administrator" in res.error_reason:
                self.mark_ignored_hwnd(slot.hwnd)
                if slot.state != "CLOSED":
                    slot.state = "CLOSED"
                    self.on_slot_closed(slot)
                self.on_status(
                    f"Bỏ khóa {slot.process_name}: cần chạy ZoneLock quyền Admin."
                )
            return
        slot.record_move_result(res)
