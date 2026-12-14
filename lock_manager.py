import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
import queue
import threading
import time
from typing import Callable, Dict, List, Optional, Set, Tuple

import win32_api

HOTKEY_PANIC_ID = 9001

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

    def reset_min_size_cache(self) -> None:
        self.effective_min_w = 0
        self.effective_min_h = 0
        self.effective_max_w = 0
        self.effective_max_h = 0

    def record_move_result(self, res: Optional[win32_api.MoveResult]) -> None:
        if not res or not res.success or res.actual_rect is None:
            return
        act = res.actual_rect
        if abs(act.left - self.rect.left) <= 3 and abs(act.top - self.rect.top) <= 3:
            self.effective_min_w = (
                act.width if act.width > self.rect.width + 6 else 0
            )
            self.effective_min_h = (
                act.height if act.height > self.rect.height + 6 else 0
            )
            self.effective_max_w = (
                act.width if 0 < act.width < self.rect.width - 6 else 0
            )
            self.effective_max_h = (
                act.height if 0 < act.height < self.rect.height - 6 else 0
            )
        else:
            self.effective_min_w = 0
            self.effective_min_h = 0
            self.effective_max_w = 0
            self.effective_max_h = 0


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
        if id_object != win32_api.OBJID_WINDOW or id_child != win32_api.CHILDID_SELF:
            return
        if not hwnd:
            return

        hwnd_int = int(hwnd)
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
                if (now - self._last_cand_emit.get(hwnd_int, 0.0)) < 0.05:
                    return
                if len(self._last_cand_emit) > 256:
                    self._last_cand_emit.clear()
                self._last_cand_emit[hwnd_int] = now
                self._queue.put(("CANDIDATE", hwnd_int))
            return

        if event == win32_api.EVENT_SYSTEM_MOVESIZESTART:
            self._queue.put(("MOVESTART", hwnd_int))
        elif event == win32_api.EVENT_SYSTEM_MOVESIZEEND:
            self._queue.put(("MOVEEND", hwnd_int))
        elif event == win32_api.EVENT_SYSTEM_MINIMIZESTART:
            self._queue.put(("MIN_START", hwnd_int))
        elif event == win32_api.EVENT_SYSTEM_MINIMIZEEND:
            self._queue.put(("MIN_END", hwnd_int))
        elif event == win32_api.EVENT_OBJECT_DESTROY:
            self._queue.put(("DESTROY", hwnd_int))
        elif event == win32_api.EVENT_OBJECT_HIDE:
            self._queue.put(("HIDE", hwnd_int))
        elif event == win32_api.EVENT_OBJECT_SHOW:
            self._queue.put(("SHOW", hwnd_int))
        elif event == win32_api.EVENT_OBJECT_CLOAKED:
            self._queue.put(("CLOAKED", hwnd_int))
        elif event == win32_api.EVENT_OBJECT_UNCLOAKED:
            self._queue.put(("UNCLOAKED", hwnd_int))
        elif event == win32_api.EVENT_OBJECT_LOCATIONCHANGE:
            now = time.monotonic()
            if (now - self._last_loc_emit.get(hwnd_int, 0.0)) < 0.008:
                return
            if len(self._last_loc_emit) > 256:
                self._last_loc_emit.clear()
            self._last_loc_emit[hwnd_int] = now
            self._queue.put(("LOC", hwnd_int))

    def run(self) -> None:
        self.native_tid = int(win32_api.kernel32.GetCurrentThreadId())
        flags = win32_api.WINEVENT_OUTOFCONTEXT | win32_api.WINEVENT_SKIPOWNPROCESS
        self._callback_ref = win32_api.WinEventProcType(self._on_win_event)

        # Chỉ hook đúng các sự kiện cần thiết để giảm >95% tải sự kiện OS vào Python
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
        self._ready.set()

        msg = wintypes.MSG()
        while win32_api.user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == win32_api.WM_HOTKEY and msg.wParam == HOTKEY_PANIC_ID:
                self._queue.put(("PANIC_UNLOCK", 0))
            win32_api.user32.TranslateMessage(ctypes.byref(msg))
            win32_api.user32.DispatchMessageW(ctypes.byref(msg))

        if self.hotkey_ok:
            win32_api.user32.UnregisterHotKey(None, HOTKEY_PANIC_ID)
        for h in hooks:
            if h:
                win32_api.user32.UnhookWinEvent(h)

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
        self._process_free_move_hwnds: Set[int] = set()
        self._explicit_free_move_hwnds: Set[int] = set()
        self._ignored_hwnds_snapshot: Set[int] = set()
        self._pending_candidates: Dict[int, Tuple[float, float]] = {}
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
            | self._process_free_move_hwnds
            | self._explicit_free_move_hwnds
        )

    def get_locked_hwnds(self) -> Set[int]:
        return self._tracked_hwnds_snapshot

    def get_ignored_hwnds(self) -> Set[int]:
        return self._ignored_hwnds_snapshot

    def is_process_free_move(self, process_name: str) -> bool:
        proc = str(process_name or "").strip().lower()
        return bool(proc and proc in self._free_move_processes)

    def is_window_free_move(self, hwnd: int, process_name: str = "") -> bool:
        if hwnd and hwnd in self._explicit_free_move_hwnds:
            return True
        return self.is_process_free_move(process_name)

    def set_free_move_processes(self, processes: Set[str]) -> None:
        self._free_move_processes = {
            str(p).strip().lower() for p in processes if str(p or "").strip()
        }
        # Xóa cache HWND theo tên tiến trình để app vừa bỏ 'Tự do' có thể được nhận lại ngay
        self._process_free_move_hwnds.clear()
        self._refresh_ignored_snapshot()

    def set_free_move_hwnds(self, hwnds: Set[int]) -> None:
        self._explicit_free_move_hwnds = {int(h) for h in hwnds if h}
        self._refresh_ignored_snapshot()

    def mark_free_move_hwnd(self, hwnd: int) -> None:
        if hwnd and hwnd not in self._explicit_free_move_hwnds:
            self._explicit_free_move_hwnds.add(hwnd)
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
        if hwnd in self._process_free_move_hwnds:
            self._process_free_move_hwnds.discard(hwnd)
            changed = True
        if hwnd in self._explicit_free_move_hwnds:
            self._explicit_free_move_hwnds.discard(hwnd)
            changed = True
        if changed:
            self._refresh_ignored_snapshot()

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
                str(p).strip().lower() for p in free_move_processes if str(p or "").strip()
            }
        if free_move_hwnds is not None:
            self._explicit_free_move_hwnds = {int(h) for h in free_move_hwnds if h}
        self._process_free_move_hwnds.clear()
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
            if w.hwnd in self._explicit_free_move_hwnds:
                continue
            if self.is_process_free_move(w.process_name):
                self._process_free_move_hwnds.add(w.hwnd)
            else:
                self._known_ignored_hwnds.add(w.hwnd)
        if extra_ignored_hwnds:
            self._known_ignored_hwnds.update(extra_ignored_hwnds)
        self._refresh_ignored_snapshot()

        self.active = True
        self.paused = False

        self._hook_thread = _WinEventHookThread(
            self._queue,
            self.get_locked_hwnds,
            self.get_ignored_hwnds,
            lambda: self.auto_add_enabled and not self.paused and not self.layout_frozen,
        )
        self._hook_thread.start()
        self._hook_thread.wait_ready()

        for slot in list(self.slots.values()):
            if slot.state == "CLOSED" or not slot.hwnd or not win32_api.is_window_alive(slot.hwnd):
                slot.state = "CLOSED"
            elif win32_api.is_window_minimized(slot.hwnd) or not win32_api.is_window_effectively_visible(slot.hwnd):
                slot.state = "MINIMIZED"
            elif win32_api.is_window_maximized(slot.hwnd):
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

    def update_rects(self, rects_by_slot: Dict[int, win32_api.Rect]) -> None:
        self.clear_border_cache()
        to_move: List[Tuple[int, win32_api.Rect, LockedSlot]] = []
        for idx, slot in self.slots.items():
            if idx in rects_by_slot:
                slot.rect = rects_by_slot[idx]
                slot.reset_min_size_cache()
                if (
                    slot.state == "ACTIVE"
                    and win32_api.is_window_effectively_visible(slot.hwnd)
                ):
                    to_move.append((slot.hwnd, slot.rect, slot))

        if to_move:
            now = time.monotonic()
            results = win32_api.batch_move_windows_quick(
                [(h, r) for h, r, _ in to_move], border_cache=self.border_cache
            )
            for h, _r, slot in to_move:
                slot.last_enforced_at = now
                slot.record_move_result(results.get(h))

    def update_slots_after_edit(self, updated_slots: List[LockedSlot]) -> None:
        self.slots = {s.slot_index: s for s in updated_slots}
        for s in self.slots.values():
            s.reset_min_size_cache()
        self._refresh_snapshot()
        to_move = [
            (slot.hwnd, slot.rect, slot)
            for slot in self.slots.values()
            if slot.state == "ACTIVE" and win32_api.is_window_effectively_visible(slot.hwnd)
        ]
        if to_move:
            now = time.monotonic()
            results = win32_api.batch_move_windows_quick(
                [(h, r) for h, r, _ in to_move], border_cache=self.border_cache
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
        self._process_free_move_hwnds.clear()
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

        # Nếu đang bật Khóa bố cục: không cho phép đổi kích thước hay kéo sang màn khác
        if self.layout_frozen:
            self._enforce_slot_rect(slot, force=True)
            return

        # Ưu tiên kiểm tra kéo sang màn hình khác trước (vì qua màn hình khác DPI kích thước cũng đổi)
        if self.on_slot_moved_monitor(slot, cur):
            return

        dw = abs(cur.width - slot.rect.width)
        dh = abs(cur.height - slot.rect.height)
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
        if hwnd in self._pending_candidates:
            return
        now = time.monotonic()
        self._pending_candidates[hwnd] = (now + delay, now + 1.8)

    def _flush_pending_candidates(self) -> None:
        if not self.auto_add_enabled or self.paused or self.layout_frozen:
            self._pending_candidates.clear()
            return
        if not self._pending_candidates:
            return

        now = time.monotonic()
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
                if win32_api.is_window_alive(hwnd) and not win32_api.is_window_minimized(hwnd):
                    self._known_ignored_hwnds.add(hwnd)
                    ignored_added = True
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

            if win_info.hwnd in self._explicit_free_move_hwnds:
                self._pending_candidates.pop(hwnd, None)
                continue

            if self.is_process_free_move(win_info.process_name):
                self._pending_candidates.pop(hwnd, None)
                self._process_free_move_hwnds.add(win_info.hwnd)
                ignored_added = True
                continue

            if win_info.process_name.lower() in pending_procs:
                if now >= deadline:
                    self._pending_candidates.pop(hwnd, None)
                else:
                    self._pending_candidates[hwnd] = (now + 0.18, deadline)
                continue

            self._pending_candidates.pop(hwnd, None)
            ready_windows.append(win_info)

        if ready_windows:
            if self.on_new_windows_opened is not None:
                accepted = self.on_new_windows_opened(ready_windows)
                for w, ok in zip(ready_windows, accepted):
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
        if not self.auto_add_enabled or self.paused or self.layout_frozen:
            return
        now = time.monotonic()
        if (now - self._last_new_scan_at) < 0.45:
            return
        self._last_new_scan_at = now

        # Bỏ qua mọi HWND đã khóa, đã loại trừ, hoặc đang chờ ổn định ngay trong EnumWindows
        skip_set = (
            self._tracked_hwnds_snapshot
            | self._ignored_hwnds_snapshot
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
            if w.hwnd in self._explicit_free_move_hwnds:
                continue
            if w.process_name.lower() in pending_procs:
                continue
            if self.is_process_free_move(w.process_name):
                self._process_free_move_hwnds.add(w.hwnd)
                free_added = True
                continue
            self._enqueue_candidate(w.hwnd, delay=0.06)
        if free_added:
            self._refresh_ignored_snapshot()

    def _process_events(self) -> None:
        if not self.active:
            return

        latest_events: Dict[int, str] = {}
        panic_triggered = False
        candidate_hwnds: List[int] = []

        while True:
            try:
                ev_type, hwnd = self._queue.get_nowait()
            except queue.Empty:
                break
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
                    self._enforce_slot_rect(slot, force=True)
                    continue

                if slot.state == "MINIMIZED":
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
                    self._active_drag_hwnd = hwnd
                    self._drag_via_mouse = True
                    if (now - self._last_live_resize_at) >= 0.016:
                        cur = win32_api.get_extended_frame_rect(hwnd)
                        same_scope = slot.is_span or win32_api.is_same_monitor_for_window_and_rect(
                            hwnd, slot.rect
                        )
                        if cur and same_scope:
                            dw = abs(cur.width - slot.rect.width)
                            dh = abs(cur.height - slot.rect.height)
                            if dw > 4 or dh > 4:
                                # Trục có đổi kích thước phải giữ ít nhất 1 cạnh neo (tránh DPI scale lúc kéo ngang)
                                h_anchored = (
                                    abs(cur.left - slot.rect.left) <= 24
                                    or abs(cur.right - slot.rect.right) <= 24
                                )
                                v_anchored = (
                                    abs(cur.top - slot.rect.top) <= 24
                                    or abs(cur.bottom - slot.rect.bottom) <= 24
                                )
                                if (dw <= 4 or h_anchored) and (dh <= 4 or v_anchored):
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
        )
        next_ms = 16 if busy else 32
        self._poll_job = self.root.after(next_ms, self._process_events)

    def _watchdog_check(self) -> None:
        if not self.active:
            return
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
                        slot.state = "ACTIVE"
                        self.on_slot_unhidden(slot)
                    elif slot.state == "MAXIMIZED":
                        slot.state = "ACTIVE"
                        self.on_slot_unmaximized(slot)
                        self._enforce_slot_rect(slot, force=True)
                    elif not mouse_down and self._active_drag_hwnd != slot.hwnd:
                        self._enforce_slot_rect(slot, force=False)

            self._scan_for_newly_opened_windows()

        self._watchdog_job = self.root.after(750, self._watchdog_check)

    def _enforce_slot_rect(self, slot: LockedSlot, force: bool = False) -> None:
        now = time.monotonic()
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
                tol = 3
                expected_w = max(slot.rect.width, slot.effective_min_w)
                if slot.effective_max_w > 0:
                    expected_w = min(expected_w, slot.effective_max_w)
                expected_h = max(slot.rect.height, slot.effective_min_h)
                if slot.effective_max_h > 0:
                    expected_h = min(expected_h, slot.effective_max_h)
                if (
                    abs(cur.left - slot.rect.left) <= tol
                    and abs(cur.top - slot.rect.top) <= tol
                    and abs(cur.width - expected_w) <= tol
                    and abs(cur.height - expected_h) <= tol
                ):
                    return

        slot.last_enforced_at = now
        res = win32_api.move_window_exact(slot.hwnd, slot.rect, quick=True)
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
