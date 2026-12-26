import copy
import os
import sys
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import webbrowser

try:
    from PIL import Image, ImageDraw, ImageTk

    HAS_PIL = True
except Exception:
    HAS_PIL = False

import layout_engine
from lock_manager import LockedSlot, LockManager
import overlays
import presets
from tray_icon import (
    SystemTrayController,
    TrayMenuState,
    TrayShieldMonitorItem,
    TrayShieldSlotItem,
)
from ui_dialogs import PresetNameDialog
from ui_main_view import build_main_ui
from ui_theme import (
    THEME,
    apply_dark_theme,
    get_icon,
    set_button_enabled,
)
from version import APP_TITLE, SESSION_SCHEMA_VERSION
import win32_api

MULTI_MONITOR_TAG = "__MULTI__"
SPAN_MONITOR_TAG = "__SPAN__"
SPAN_MONITOR_ID = 0

# Alias giữ tương thích ngược cho bộ kiểm thử hiện có
_PresetNameDialog = PresetNameDialog


def _get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _find_resource(rel_path: str) -> Optional[str]:
    candidates = [os.path.join(_get_app_dir(), rel_path)]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.insert(0, os.path.join(meipass, rel_path))
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _remap_layout_tree(
    node: Optional[layout_engine.LayoutNode], id_map: Dict[int, int]
) -> Optional[layout_engine.LayoutNode]:
    """Ánh xạ lại slot_index trong cây bố cục theo bảng chuyển đổi id_map."""
    if node is None:
        return None
    if isinstance(node, layout_engine.LeafNode):
        if node.slot_index not in id_map:
            return None
        return layout_engine.LeafNode(id_map[node.slot_index])
    kids: List[layout_engine.LayoutNode] = []
    weights: List[float] = []
    for child, w in zip(node.children, node.weights, strict=True):
        remapped = _remap_layout_tree(child, id_map)
        if remapped is not None:
            kids.append(remapped)
            weights.append(w)
    if not kids:
        return None
    if len(kids) == 1:
        return kids[0]
    return layout_engine.SplitNode(node.orientation, weights, kids)


class ZoneLockApp:
    APP_ICON_SIZE = 22

    # Khai báo kiểu cho các widget được tạo bên ui_main_view.build_main_ui
    _header_icon_photo: Any
    lock_badge_lbl: tk.Label
    status_dot_lbl: tk.Label
    edit_btn: tk.Button
    tile_only_btn: tk.Button
    apply_btn: tk.Button
    unlock_btn: tk.Button
    filter_chip_btns: Dict[str, tk.Button]
    filter_tab_lines: Dict[str, tk.Frame]
    count_label: tk.Label
    tree: ttk.Treeview
    swap_mon_btn: tk.Button
    clear_free_btn: tk.Button
    monitor_combo: ttk.Combobox
    preset_combo: ttk.Combobox
    screen_target_combo: ttk.Combobox
    screen_orient_combo: ttk.Combobox
    screen_pattern_combo: ttk.Combobox
    saved_preset_combo: ttk.Combobox
    load_preset_btn: tk.Button
    delete_preset_btn: tk.Button
    shield_mon_row: tk.Frame
    freeze_chk: ttk.Checkbutton
    logo_clv_photo: Any

    def __init__(
        self,
        root: tk.Tk,
        start_minimized: bool = False,
        instance_mutex: Optional[int] = None,
        web_ui_controller: Optional[Any] = None,
    ) -> None:
        self.root = root
        self._start_minimized = start_minimized
        self._instance_mutex = instance_mutex
        self._web_ui: Optional[Any] = web_ui_controller
        self.root.report_callback_exception = self._on_tk_callback_exception
        if start_minimized or web_ui_controller is not None:
            self.root.withdraw()
        self.root.title(APP_TITLE)
        self.root.geometry("1160x730")
        self.root.minsize(960, 620)

        self.icon_path = _find_resource("app.ico") or _find_resource(
            os.path.join("assets", "app_icon.ico")
        )
        self.icon_png_path = _find_resource(os.path.join("assets", "app_icon.png"))
        self._app_icon_photo = None
        self._apply_window_icon()

        self.monitors: List[win32_api.MonitorInfo] = []
        self._monitor_index_to_device: Dict[int, str] = {}
        self.all_windows: List[win32_api.WindowInfo] = []
        self.window_map: Dict[int, win32_api.WindowInfo] = {}
        self.selected_hwnds: List[int] = []
        self.hwnd_monitor_map: Dict[int, int] = {}  # hwnd -> monitor.index
        self.free_move_processes: Set[str] = set()  # process_name.lower() di chuyển tự do
        self.free_move_hwnds: Set[int] = set()  # từng cửa sổ (hwnd) di chuyển tự do
        self.table_filter_mode: str = "all"  # "all" | "selected" | "free"
        self._was_multi_mode: bool = False
        self.saved_presets: List[presets.WorkspacePreset] = []

        # Cache icon chính của app & cache phiên cuối trong RAM (tránh đọc đĩa thừa khi lưu)
        self._app_icon_cache: Dict[str, object] = {}
        self._fallback_row_icon = None
        self._build_fallback_row_icon()
        self._last_session_trees_cache: Dict[str, Any] = {}
        self._last_session_slots_cache: List[Dict[str, Any]] = []

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.render_tree())
        self.monitor_var = tk.StringVar()
        self.preset_var = tk.StringVar()
        self.saved_preset_var = tk.StringVar()
        self.gap_var = tk.StringVar(value="0")
        self.auto_minimize_var = tk.BooleanVar(value=True)
        self.auto_add_var = tk.BooleanVar(value=True)
        self.auto_hide_panel_var = tk.BooleanVar(value=True)
        self.layout_frozen_var = tk.BooleanVar(value=False)
        self.show_floating_pill_var = tk.BooleanVar(value=False)
        self.screen_target_var = tk.StringVar()
        self.screen_orient_var = tk.StringVar(value="Theo Hàng")
        self.screen_pattern_var = tk.StringVar()
        self.custom_screen_patterns: Dict[int, Tuple[str, str]] = {}
        self.autostart_var = tk.BooleanVar(value=win32_api.is_autostart_enabled())
        pref_admin = presets.get_prefer_admin()
        self.prefer_admin_var = tk.BooleanVar(
            value=win32_api.is_running_as_admin() if pref_admin is None else pref_admin
        )
        self.ui_theme: str = presets.get_ui_theme()
        self.status_var = tk.StringVar(
            value="Click cột 'Khóa' để chia ô hoặc cột 'Tự do' để cho phép app di chuyển tự do."
        )

        # Trạng thái khóa & lớp phủ
        self.current_monitor_trees: Dict[int, Optional[layout_engine.LayoutNode]] = {}
        self.slot_monitor_map: Dict[int, int] = {}
        self._active_span_mode: bool = False
        self.slot_restore_hints: Dict[int, layout_engine.RestoreHint] = {}
        self._free_move_restore_hints: Dict[int, Tuple[int, Optional[layout_engine.RestoreHint]]] = {}
        self._unlocked_custom_trees: Optional[Dict[int, Optional[layout_engine.LayoutNode]]] = None
        self._unlocked_custom_slots: Optional[List[LockedSlot]] = None
        self._unlocked_custom_mon_map: Optional[Dict[int, int]] = None
        self.next_slot_id: int = 0
        self.current_gap: int = 0
        self.shielded_slots: Set[int] = set()
        self.shielded_monitors: Set[int] = set()
        self.monitor_shield_vars: Dict[int, tk.BooleanVar] = {}
        self._restoring_session: bool = False
        self.shield_overlays: Dict[int, overlays.ReadOnlyShieldOverlay] = {}
        self.pill: Optional[overlays.LockStatusPill] = None
        self._pill_pos_state: Optional[Tuple[int, int, bool]] = None
        self.edit_overlay: Optional[overlays.EditLayoutOverlay] = None
        self._modal_dialog_depth: int = 0
        self._main_hover_job: Optional[str] = None
        self._shield_poll_job: Optional[str] = None
        self._save_session_job: Optional[str] = None
        self._display_change_job: Optional[str] = None
        self._boot_restore_job: Optional[str] = None
        self._pending_boot_data: Optional[Dict[str, Any]] = None
        self._main_outside_since: Optional[float] = None
        self._main_hover_grace_until: float = 0.0
        self._exiting: bool = False

        self.lock_manager = LockManager(
            tk_root=self.root,
            on_slot_hidden=self._on_slot_hidden,
            on_slot_unhidden=self._on_slot_unhidden,
            on_slot_closed=self._on_slot_closed,
            on_slot_maximized=self._on_slot_maximized,
            on_slot_unmaximized=self._on_slot_unmaximized,
            on_slot_resized=self._on_slot_resized,
            on_slot_moved_monitor=self._on_slot_moved_monitor,
            on_new_window_opened=self._on_new_window_opened,
            on_new_windows_opened=self._on_new_windows_opened,
            on_slot_swap=self._on_slot_swap,
            on_panic_unlock=self._on_panic_unlock,
            on_status=lambda msg: self.status_var.set(msg),
        )

        self.tray = SystemTrayController(
            tk_root=self.root,
            on_show=self._show_main_window,
            on_edit=self._open_edit_overlay_from_lock,
            on_unlock=self.unlock_all,
            on_exit=self._quit_app,
            on_display_change=self._on_display_change,
            icon_path=self.icon_path,
            on_quick_lock=lambda: self.apply_tiling(lock=True),
            on_toggle_freeze=self._toggle_freeze_from_tray,
            on_toggle_auto_add=self._toggle_auto_add_from_tray,
            on_toggle_floating_pill=self._toggle_floating_pill_from_tray,
            on_toggle_monitor_shield=self._toggle_monitor_shield,
            on_toggle_slot_shield=self._toggle_slot_shield,
            on_clear_all_shields=self._clear_all_shields,
            on_toggle_free_move=self.toggle_free_move_process,
            on_toggle_free_move_hwnd=self.toggle_free_move_window,
            on_clear_all_free_move=self.clear_all_free_move_processes,
            on_load_preset=self._load_preset_by_name,
        )

        self._setup_styles()
        self._build_ui()
        self._bind_shortcuts()
        self.root.protocol("WM_DELETE_WINDOW", self._hide_to_tray)

        self.root.update_idletasks()
        win32_api.set_dark_titlebar(self.root.winfo_id(), True)

        self.tray.set_theme(self.ui_theme)
        self.tray.start()
        self.refresh_all()
        self._refresh_saved_presets()
        self._restore_last_session_on_startup()
        self._sync_tray_state()

        if start_minimized:
            self._hide_to_tray()

    def _on_tk_callback_exception(self, exc_type, exc_val, exc_tb) -> None:
        presets.log_error("Tkinter callback exception", exc_val)
        try:
            self.status_var.set(f"Lỗi nội bộ (đã ghi log): {exc_val}")
        except Exception:
            pass

    @staticmethod
    def _find_resource_path(rel_path: str) -> Optional[str]:
        return _find_resource(rel_path)

    def _apply_window_icon(self) -> None:
        if self.icon_path:
            try:
                self.root.iconbitmap(default=self.icon_path)
            except Exception:
                try:
                    self.root.iconbitmap(self.icon_path)
                except Exception:
                    pass
        if HAS_PIL:
            src = self.icon_png_path or self.icon_path
            if src and os.path.isfile(src):
                try:
                    im = Image.open(src).convert("RGBA").resize(
                        (64, 64), Image.Resampling.LANCZOS
                    )
                    self._app_icon_photo = ImageTk.PhotoImage(im)
                    self.root.iconphoto(True, self._app_icon_photo)  # type: ignore[arg-type]
                except Exception:
                    pass

    def _build_fallback_row_icon(self) -> None:
        if not HAS_PIL:
            return
        s = self.APP_ICON_SIZE
        im = Image.new("RGBA", (s, s), (30, 41, 59, 255))
        dr = ImageDraw.Draw(im)
        dr.rectangle([0, 0, s - 1, s - 1], outline=(100, 116, 139, 255), width=1)
        dr.rectangle([4, 5, s - 5, s - 5], outline=(148, 163, 184, 255), width=1)
        self._fallback_row_icon = ImageTk.PhotoImage(im)

    def _setup_styles(self) -> None:
        self._style = apply_dark_theme(self.root)

    def _build_ui(self) -> None:
        build_main_ui(self)

    def _bind_shortcuts(self) -> None:
        self.root.bind("<F5>", lambda _: self.refresh_all())
        self.root.bind("<Control-Return>", lambda _: self.apply_tiling(lock=True))

    def _open_author_zalo(self) -> None:
        """Mở đường dẫn Zalo liên hệ của CLV."""
        zalo_url = "https://zalo.me/0394096677"
        try:
            webbrowser.open_new_tab(zalo_url)
        except Exception:
            messagebox.showinfo(
                "Liên hệ tác giả",
                f"Zalo / Hotline: 0394096677 (CLV)\nĐường dẫn: {zalo_url}",
            )

    def _is_main_window_visible(self) -> bool:
        try:
            return self.root.state() in ("normal", "zoomed")
        except Exception:
            return False

    def _show_messagebox(self, fn, *args, **kwargs):
        self._modal_dialog_depth += 1
        if self.shield_overlays:
            alt_down = win32_api.is_alt_key_down()
            for ov in list(self.shield_overlays.values()):
                ov.sync_state(alt_down, True)
        try:
            if self._web_ui is not None:
                title = str(args[0]) if len(args) > 0 else "ZoneLock"
                msg = str(args[1]) if len(args) > 1 else ""
                kind = "info"
                if fn is messagebox.showwarning:
                    kind = "warning"
                elif fn is messagebox.askyesno:
                    kind = "askyesno"
                return win32_api.show_topmost_messagebox(title, msg, kind=kind)
            return fn(*args, **kwargs)
        finally:
            self._modal_dialog_depth = max(0, self._modal_dialog_depth - 1)

    def set_ui_theme(self, theme: str) -> str:
        """Đổi và lưu bền vững giao diện Sáng / Tối ('light' | 'dark')."""
        norm = "light" if str(theme).strip().lower() == "light" else "dark"
        self.ui_theme = norm
        presets.set_ui_theme(norm)
        if hasattr(self, "tray") and self.tray is not None:
            self.tray.set_theme(norm)
        return norm

    def _elevate_admin(self, preserve_minimized: bool = False) -> bool:
        prev_pref = presets.get_prefer_admin()
        presets.set_prefer_admin(True)
        if self._instance_mutex:
            win32_api.release_single_instance_mutex(self._instance_mutex)
            self._instance_mutex = None
        if win32_api.restart_as_admin(preserve_minimized=preserve_minimized):
            if self._web_ui is not None:
                self.root.after(80, self._quit_app)
            else:
                self._quit_app()
            return True
        presets.set_prefer_admin(False if prev_pref is None else prev_pref)
        self._instance_mutex = win32_api.acquire_single_instance_mutex()
        self._show_messagebox(
            messagebox.showwarning,
            "Không thể nâng quyền",
            "Không thể khởi động lại với quyền Administrator.",
            parent=self.root,
        )
        return False

    def _toggle_prefer_admin(self) -> None:
        desired = self.prefer_admin_var.get()
        presets.set_prefer_admin(desired)
        if desired:
            if not win32_api.is_running_as_admin():
                if not self._elevate_admin():
                    self.prefer_admin_var.set(False)
                    presets.set_prefer_admin(False)
                return
            if self.autostart_var.get():
                win32_api.set_autostart_windows(True, as_admin=True)
            self.status_var.set(
                "Đã bật tự nâng quyền Administrator (lưu qua các lần khởi động lại)."
            )
            return
        if self.autostart_var.get() and win32_api.is_autostart_task_admin():
            if win32_api.is_running_as_admin():
                win32_api.set_autostart_windows(True, as_admin=False)
            else:
                self.status_var.set(
                    "Đã tắt tự nâng quyền. Bỏ & bật lại 'Khởi động cùng Windows' với Admin nếu muốn hạ quyền khởi động."
                )
                return
        self.status_var.set("Đã tắt tự nâng quyền Administrator khi mở.")

    def _toggle_autostart(self) -> None:
        desired = self.autostart_var.get()
        if desired and self.prefer_admin_var.get() and not win32_api.is_running_as_admin():
            # Không âm thầm hạ cấp Task Scheduler Admin xuống khóa HKCU\Run thường
            self.autostart_var.set(win32_api.is_autostart_enabled())
            self.status_var.set(
                "Cần chạy quyền Admin để bật khởi động cùng Windows ở chế độ Admin."
            )
            self._show_messagebox(
                messagebox.showwarning,
                "Cần quyền Administrator",
                "Đang bật 'Luôn chạy quyền Admin'. Hãy bấm 'Chạy Admin' trước khi bật khởi động cùng Windows để giữ quyền Admin sau khi khởi động lại máy.",
                parent=self.root,
            )
            return
        as_admin = win32_api.is_running_as_admin() and self.prefer_admin_var.get()
        if not win32_api.set_autostart_windows(desired, as_admin=as_admin):
            self.autostart_var.set(win32_api.is_autostart_enabled())
            self._show_messagebox(
                messagebox.showwarning,
                "Lỗi khởi động cùng Windows",
                "Không thể cập nhật thiết lập khởi động cùng Windows.",
                parent=self.root,
            )

    # =========================================================================
    # QUẢN LÝ APP DI CHUYỂN TỰ DO (FREE-MOVE) & BỘ LỌC BẢNG
    # =========================================================================

    def _is_process_free_move(self, process_name: str) -> bool:
        norm = presets.normalize_process_name(process_name)
        return bool(norm and norm in self.free_move_processes)

    def _is_window_free_move(self, hwnd: int, process_name: str = "") -> bool:
        if hwnd and hwnd in self.free_move_hwnds:
            return True
        proc = process_name
        if not proc and hwnd in self.window_map:
            proc = self.window_map[hwnd].process_name
        return self._is_process_free_move(proc)

    def _release_locked_slots_to_free_move(
        self, target_slots: List[LockedSlot], mark_individual: bool = False
    ) -> int:
        released_count = 0
        affected_mids: Set[int] = set()
        for slot in target_slots:
            mid = self.slot_monitor_map.pop(slot.slot_index, None)
            ov = self.shield_overlays.pop(slot.slot_index, None)
            if ov:
                ov.destroy()
            self.shielded_slots.discard(slot.slot_index)
            self.slot_restore_hints.pop(slot.slot_index, None)
            if mid is not None and mid in self.current_monitor_trees:
                cur_tree = self.current_monitor_trees[mid]
                hint = layout_engine.get_restore_hint(cur_tree, slot.slot_index)
                if slot.hwnd:
                    self._free_move_restore_hints[slot.hwnd] = (mid, hint)
                self.current_monitor_trees[mid] = layout_engine.remove_slot_from_tree(
                    cur_tree, slot.slot_index
                )
                affected_mids.add(mid)
            self.lock_manager.remove_slot(slot.slot_index)
            if slot.hwnd:
                if mark_individual:
                    self.lock_manager.mark_free_move_hwnd(slot.hwnd)
                else:
                    self.lock_manager._free_move_process_hwnds.add(slot.hwnd)
                    self.lock_manager._refresh_ignored_snapshot()
            released_count += 1

        if released_count:
            for mid in sorted(affected_mids):
                self._reflow_monitor(mid)
            self._sync_monitor_shield_checkboxes()
        return released_count

    def _remove_hwnd_from_selection(self, hwnd: int) -> None:
        if hwnd in self.selected_hwnds:
            self._clear_unlocked_custom_layout()
            self.selected_hwnds = [h for h in self.selected_hwnds if h != hwnd]
            self.hwnd_monitor_map.pop(hwnd, None)

    def _lookup_window_info(self, hwnd: int) -> Optional[win32_api.WindowInfo]:
        win = self.window_map.get(hwnd)
        if win is not None:
            return win
        for slot in self.lock_manager.slots.values():
            if slot.hwnd == hwnd:
                return win32_api.WindowInfo(
                    hwnd=hwnd,
                    pid=0,
                    process_name=slot.process_name,
                    exe_path=slot.exe_path,
                    title=slot.title,
                    class_name="",
                    is_minimized=(slot.state == "MINIMIZED"),
                )
        for w in win32_api.scan_open_windows(exclude_pid=os.getpid()):
            if w.hwnd == hwnd:
                self.window_map[hwnd] = w
                return w
        return None

    def toggle_free_move_window(self, hwnd: int) -> bool:
        """Bật/tắt chế độ Di chuyển tự do cho riêng 1 cửa sổ (HWND), không ảnh hưởng cửa sổ khác cùng app."""
        if not hwnd:
            return False
        win = self._lookup_window_info(hwnd)
        if win is None:
            self.status_var.set("Không tìm thấy cửa sổ này để đổi chế độ Tự do.")
            return False
        self.window_map.setdefault(hwnd, win)

        proc_l = presets.normalize_process_name(win.process_name)
        title_short = (win.title or win.process_name).strip()
        if len(title_short) > 40:
            title_short = title_short[:39] + "…"

        # 1) Đang Tự do riêng cửa sổ này -> tắt Tự do riêng cửa sổ này
        if hwnd in self.free_move_hwnds:
            self.free_move_hwnds.discard(hwnd)
            self.lock_manager.unmark_free_move_hwnd(hwnd)
            if (
                self.lock_manager.active
                and not self._is_process_free_move(win.process_name)
                and win32_api.is_window_alive(hwnd)
                and not win32_api.is_window_minimized(hwnd)
            ):
                self._reclaim_free_move_windows([win])
            self._update_controls()
            self.render_tree()
            self._sync_tray_state()
            self.status_var.set(f"Đã tắt Di chuyển tự do cho cửa sổ '{title_short}'.")
            self._save_last_session()
            return False

        # 2) Đang Tự do theo cả phần mềm -> tách riêng cửa sổ này ra, giữ các cửa sổ khác cùng app Tự do
        if proc_l and proc_l in self.free_move_processes:
            other_wins = win32_api.scan_open_windows(exclude_pid=os.getpid())
            for ow in other_wins:
                if ow.hwnd != hwnd and ow.process_name.lower() == proc_l:
                    self.free_move_hwnds.add(ow.hwnd)
            for known_h, known_w in self.window_map.items():
                if known_h != hwnd and known_w.process_name.lower() == proc_l:
                    self.free_move_hwnds.add(known_h)
            self.free_move_processes.discard(proc_l)
            self.lock_manager.set_free_move_hwnds(self.free_move_hwnds)
            self.lock_manager.set_free_move_processes(self.free_move_processes)
            self.lock_manager.unmark_ignored_hwnd(hwnd)
            if (
                self.lock_manager.active
                and win32_api.is_window_alive(hwnd)
                and not win32_api.is_window_minimized(hwnd)
            ):
                self._reclaim_free_move_windows([win])
            self._update_controls()
            self.render_tree()
            self._sync_tray_state()
            self.status_var.set(
                f"Đã tắt Tự do riêng cho '{title_short}' (các cửa sổ khác của {win.process_name} vẫn Tự do)."
            )
            self._save_last_session()
            return False

        # 3) Bật Tự do chỉ cho riêng cửa sổ này
        self.free_move_hwnds.add(hwnd)
        self.lock_manager.mark_free_move_hwnd(hwnd)
        self._remove_hwnd_from_selection(hwnd)

        released_count = 0
        if self.lock_manager.active:
            target_slots = [
                s for s in list(self.lock_manager.slots.values()) if s.hwnd == hwnd
            ]
            released_count = self._release_locked_slots_to_free_move(
                target_slots, mark_individual=True
            )

        self._update_controls()
        self.render_tree()
        self._sync_tray_state()
        extra = " (đã thả khỏi lưới & lấp đầy phần còn lại)" if released_count else ""
        self.status_var.set(
            f"Đã bật Di chuyển tự do riêng cho '{title_short}'{extra}."
        )
        self._save_last_session()
        return True

    def _set_table_filter(self, mode: str) -> None:
        if mode not in ("all", "selected", "free"):
            mode = "all"
        self.table_filter_mode = mode
        lines = getattr(self, "filter_tab_lines", {})
        for key, btn in getattr(self, "filter_chip_btns", {}).items():
            is_on = key == mode
            btn.configure(
                fg=THEME["text_primary"] if is_on else THEME["text_muted"],
                font=("Segoe UI", 9, "bold" if is_on else "normal"),
            )
            if key in lines:
                lines[key].configure(
                    bg=THEME["accent"] if is_on else THEME["bg_root"]
                )
        self.render_tree()

    def _reclaim_free_move_windows(self, wins: List[win32_api.WindowInfo]) -> None:
        """Đưa các cửa sổ vừa bỏ chế độ Tự do quay lại lưới đang khóa (ưu tiên đúng vị trí cũ)."""
        if not wins or not self.lock_manager.active:
            return

        restored_any = False
        unmatched: List[win32_api.WindowInfo] = []
        valid_mids = self._valid_monitor_ids()
        now = time.monotonic()
        reflow_hwnds_by_mon: Dict[int, Set[int]] = {}

        for win in wins:
            if self._is_window_free_move(win.hwnd, win.process_name):
                continue
            self.lock_manager.unmark_ignored_hwnd(win.hwnd)
            saved = self._free_move_restore_hints.pop(win.hwnd, None)
            if saved is None:
                unmatched.append(win)
                continue

            saved_mid, hint = saved
            if self._active_span_mode and len(self.monitors) >= 2:
                dst_mid = SPAN_MONITOR_ID
            elif saved_mid in valid_mids and saved_mid != SPAN_MONITOR_ID:
                dst_mid = saved_mid
            else:
                dst_mid = self.monitors[0].index

            mon = self._get_monitor_by_index(dst_mid)
            new_idx = self.next_slot_id
            self.next_slot_id += 1
            new_slot = LockedSlot(
                slot_index=new_idx,
                rect=mon.work_area,
                hwnd=win.hwnd,
                process_name=win.process_name,
                exe_path=win.exe_path,
                title=win.title,
                state="ACTIVE",
                startup_grace_until=now + 0.85,
                is_span=(dst_mid == SPAN_MONITOR_ID),
                bounds=mon.work_area,
            )
            self.lock_manager.add_slot(new_slot)
            self.slot_monitor_map[new_idx] = dst_mid
            if dst_mid in self.shielded_monitors:
                self.shielded_slots.add(new_idx)
            self.current_monitor_trees[dst_mid] = layout_engine.insert_slot_preserving_layout(
                self.current_monitor_trees.get(dst_mid),
                new_idx,
                mon.work_area,
                gap=self.current_gap,
                restore_hint=hint,
            )
            reflow_hwnds_by_mon.setdefault(dst_mid, set()).add(win.hwnd)
            if win.hwnd not in self.selected_hwnds:
                self.selected_hwnds.append(win.hwnd)
            self.hwnd_monitor_map[win.hwnd] = dst_mid
            restored_any = True

        if reflow_hwnds_by_mon:
            all_restored_hwnds: List[int] = []
            for dst_mid, hwnds in sorted(reflow_hwnds_by_mon.items()):
                self._reflow_monitor(dst_mid, force_hwnds=hwnds)
                all_restored_hwnds.extend(sorted(hwnds))
            win32_api.bring_windows_forward(all_restored_hwnds)

        if unmatched:
            accepted = self._on_new_windows_opened(unmatched)
            for w, ok in zip(unmatched, accepted, strict=True):
                if ok and w.hwnd not in self.selected_hwnds:
                    self.selected_hwnds.append(w.hwnd)
                    sid = self.lock_manager._hwnd_to_slot.get(w.hwnd)
                    if sid is not None:
                        self.hwnd_monitor_map[w.hwnd] = self.slot_monitor_map.get(
                            sid, self.monitors[0].index
                        )
        elif restored_any:
            self._raise_control_panels()
            self._sync_monitor_shield_checkboxes()

    def toggle_free_move_process(self, process_name: str) -> bool:
        """Bật/tắt chế độ Di chuyển tự do cho một phần mềm (.exe), lưu bền vững qua các phiên."""
        proc_l = presets.normalize_process_name(process_name)
        if not proc_l:
            self.status_var.set("Không thể xác định tên tiến trình (.exe) cho cửa sổ này.")
            return False

        display_name = process_name.strip() or proc_l
        if proc_l not in self.free_move_processes:
            # --- BẬT DI CHUYỂN TỰ DO ---
            self.free_move_processes.add(proc_l)
            self.free_move_hwnds = {
                h
                for h in self.free_move_hwnds
                if not (
                    h in self.window_map
                    and self.window_map[h].process_name.lower() == proc_l
                )
            }
            self.lock_manager.set_free_move_hwnds(self.free_move_hwnds)
            self.lock_manager.set_free_move_processes(self.free_move_processes)

            # Bỏ khỏi danh sách chọn trước khi khóa
            removed_sel = [
                h
                for h in self.selected_hwnds
                if h in self.window_map
                and self.window_map[h].process_name.lower() == proc_l
            ]
            if removed_sel:
                self._clear_unlocked_custom_layout()
                removed_set = set(removed_sel)
                self.selected_hwnds = [h for h in self.selected_hwnds if h not in removed_set]
                for h in removed_sel:
                    self.hwnd_monitor_map.pop(h, None)

            # Nếu đang khóa cứng -> thả ngay mọi ô của tiến trình này ra khỏi lưới & reflow
            released_count = 0
            if self.lock_manager.active:
                target_slots = [
                    s
                    for s in list(self.lock_manager.slots.values())
                    if s.process_name.lower() == proc_l
                ]
                released_count = self._release_locked_slots_to_free_move(
                    target_slots, mark_individual=False
                )

            self._update_controls()
            self.render_tree()
            self._sync_tray_state()
            extra = (
                f" (đã thả {released_count} ô & lấp đầy phần còn lại)"
                if released_count
                else ""
            )
            self.status_var.set(
                f"Đã bật Di chuyển tự do cho {display_name}{extra}."
            )
            self._save_last_session()
            return True

        # --- TẮT DI CHUYỂN TỰ DO ---
        self.free_move_processes.discard(proc_l)
        self.lock_manager.set_free_move_processes(self.free_move_processes)

        if self.lock_manager.active:
            open_now = win32_api.scan_open_windows(
                exclude_pid=os.getpid(),
                skip_hwnds=self.lock_manager.get_locked_hwnds(),
                include_minimized=False,
            )
            matching = [
                w
                for w in open_now
                if w.process_name.lower() == proc_l
                and w.hwnd not in self.free_move_hwnds
            ]
            for w in matching:
                self.lock_manager.unmark_ignored_hwnd(w.hwnd)
            if matching:
                self._reclaim_free_move_windows(matching)

        self._update_controls()
        self.render_tree()
        self._sync_tray_state()
        self.status_var.set(f"Đã tắt Di chuyển tự do cho {display_name}.")
        self._save_last_session()
        return False

    def clear_all_free_move_processes(self) -> None:
        if not self.free_move_processes and not self.free_move_hwnds:
            return
        count = len(self.free_move_processes) + len(self.free_move_hwnds)
        self.free_move_processes.clear()
        self.free_move_hwnds.clear()
        self._free_move_restore_hints.clear()
        self.lock_manager.set_free_move_hwnds(set())
        self.lock_manager.set_free_move_processes(set())
        self._update_controls()
        self.render_tree()
        self._sync_tray_state()
        self.status_var.set(f"Đã hủy chế độ Di chuyển tự do ({count} mục).")
        self._save_last_session()

    # =========================================================================
    # ĐỒNG BỘ TRẠNG THÁI MENU CHUỘT PHẢI TASKBAR (THREAD-SAFE SNAPSHOT)
    # =========================================================================

    def _build_tray_state(self) -> TrayMenuState:
        is_locked = self.lock_manager.active
        active_cnt = sum(
            1
            for s in self.lock_manager.slots.values()
            if s.state in ("ACTIVE", "MAXIMIZED")
        )
        mon_shields = tuple(
            TrayShieldMonitorItem(mid=mid, label=label, checked=all_on)
            for mid, label, all_on in self._get_monitor_shield_states()
        )
        slot_shields = tuple(
            TrayShieldSlotItem(slot_index=idx, label=label, checked=is_on)
            for idx, label, is_on in self._get_slot_shield_states()
        )
        locked_procs = tuple(
            sorted(
                {
                    s.process_name.lower()
                    for s in self.lock_manager.slots.values()
                    if s.process_name and s.state != "CLOSED"
                }
            )
        )
        locked_hwnds = tuple(
            sorted(
                s.hwnd
                for s in self.lock_manager.slots.values()
                if s.hwnd and s.state != "CLOSED"
            )
        )
        return TrayMenuState(
            is_locked=is_locked,
            active_slot_count=active_cnt,
            has_selection=bool(self.selected_hwnds),
            layout_frozen=self.layout_frozen_var.get(),
            auto_add_enabled=self.auto_add_var.get(),
            show_floating_pill=self.show_floating_pill_var.get(),
            monitor_shields=mon_shields,
            slot_shields=slot_shields,
            free_move_processes=tuple(sorted(self.free_move_processes)),
            locked_processes=locked_procs,
            free_move_hwnds=tuple(sorted(self.free_move_hwnds)),
            locked_hwnds=locked_hwnds,
            preset_names=tuple(p.name for p in self.saved_presets),
        )

    def _sync_tray_state(self) -> None:
        if hasattr(self, "tray") and self.tray is not None:
            self.tray.update_state(self._build_tray_state())
        self._update_header_badge()
        if getattr(self, "_web_ui", None) is not None:
            self._web_ui.push_state()  # type: ignore[union-attr]

    def _update_header_badge(self) -> None:
        lbl = getattr(self, "lock_badge_lbl", None)
        dot_lbl = getattr(self, "status_dot_lbl", None)
        if lbl is None:
            return
        try:
            if self.lock_manager.active:
                cnt = sum(
                    1
                    for s in self.lock_manager.slots.values()
                    if s.state in ("ACTIVE", "MAXIMIZED")
                )
                dot_img = get_icon(lbl, "dot", THEME["success_light"], size=10)
                lbl.configure(
                    text=f" Đang khóa {cnt} ô" if dot_img is not None else f"● Đang khóa {cnt} ô",
                    bg=THEME["bg_root"],
                    fg=THEME["success_light"],
                )
                if dot_img is not None:
                    lbl._zl_icon_ref = dot_img  # type: ignore[attr-defined]
                    lbl.configure(image=dot_img, compound=tk.LEFT)
                if dot_lbl is not None:
                    dot_lbl.configure(fg=THEME["success_light"])
            else:
                dot_img = get_icon(lbl, "dot_outline", THEME["text_muted"], size=10)
                lbl.configure(
                    text=" Sẵn sàng" if dot_img is not None else "○ Sẵn sàng",
                    bg=THEME["bg_root"],
                    fg=THEME["text_secondary"],
                )
                if dot_img is not None:
                    lbl._zl_icon_ref = dot_img  # type: ignore[attr-defined]
                    lbl.configure(image=dot_img, compound=tk.LEFT)
                if dot_lbl is not None:
                    dot_lbl.configure(fg=THEME["text_muted"])
        except Exception:
            pass

    def _toggle_freeze_from_tray(self) -> None:
        new_val = self._toggle_freeze_from_pill()
        if self.pill is not None:
            self.pill.set_layout_frozen(new_val)

    def _toggle_auto_add_from_tray(self) -> None:
        new_val = self._toggle_auto_add_from_pill()
        if self.pill is not None:
            try:
                self.pill.auto_add_btn.config(
                    text=f"Tự thêm app: {'BẬT' if new_val else 'TẮT'}",
                    fg=THEME["success_light"] if new_val else THEME["text_secondary"],
                )
            except Exception:
                pass

    def _on_auto_add_checkbox_toggled(self) -> None:
        new_val = self.auto_add_var.get()
        self.lock_manager.auto_add_enabled = new_val
        if not new_val:
            self._cancel_boot_restore()
        if self.pill is not None:
            try:
                self.pill.auto_add_btn.config(
                    text=f"Tự thêm app: {'BẬT' if new_val else 'TẮT'}",
                    fg=THEME["success_light"] if new_val else THEME["text_secondary"],
                )
            except Exception:
                pass
        self._sync_tray_state()
        self._save_last_session()

    def _toggle_floating_pill_from_tray(self) -> None:
        self.show_floating_pill_var.set(not self.show_floating_pill_var.get())
        self._on_floating_pill_checkbox_toggled()

    def _on_floating_pill_checkbox_toggled(self) -> None:
        enabled = self.show_floating_pill_var.get()
        self._build_pill()
        self._sync_tray_state()
        self.status_var.set(
            "Đã bật thanh điều khiển nổi trên màn hình."
            if enabled
            else "Đã tắt thanh điều khiển nổi (điều khiển bằng chuột phải icon dưới Taskbar)."
        )
        self._save_last_session()

    def _load_preset_by_name(self, name: str) -> None:
        if not name:
            return
        self.saved_preset_var.set(name)
        self.load_and_lock_preset()

    # =========================================================================
    # MÀN HÌNH & QUÉT CỬA SỔ
    # =========================================================================

    def _multi_monitor_label(self) -> str:
        return f"Cả {len(self.monitors)} màn hình (Chia song song)"

    def _span_monitor_label(self) -> str:
        return f"Cả {len(self.monitors)} màn hình (Mở rộng Span)"

    def _is_multi_monitor_mode(self) -> bool:
        return len(self.monitors) >= 2 and self.monitor_var.get() == self._multi_monitor_label()

    def _is_span_mode(self) -> bool:
        return len(self.monitors) >= 2 and self.monitor_var.get() == self._span_monitor_label()

    def _get_span_monitor_info(self) -> win32_api.MonitorInfo:
        dpi = self.monitors[0].dpi_percent if self.monitors else 100
        return win32_api.MonitorInfo(
            hmonitor=0,
            index=SPAN_MONITOR_ID,
            device_name=SPAN_MONITOR_TAG,
            full_rect=win32_api.compute_span_rect(self.monitors, use_work_area=False),
            work_area=win32_api.compute_span_rect(self.monitors, use_work_area=True),
            is_primary=True,
            dpi_percent=dpi,
        )

    def _get_monitor_by_index(self, idx: int) -> win32_api.MonitorInfo:
        if idx == SPAN_MONITOR_ID:
            return self._get_span_monitor_info()
        for m in self.monitors:
            if m.index == idx:
                return m
        return self.monitors[0]

    def _get_monitor_device_for_id(self, mid: int) -> str:
        if mid == SPAN_MONITOR_ID:
            return SPAN_MONITOR_TAG
        return self._get_monitor_by_index(mid).device_name

    def _valid_monitor_ids(self) -> Set[int]:
        ids = {m.index for m in self.monitors}
        if len(self.monitors) >= 2:
            ids.add(SPAN_MONITOR_ID)
        return ids

    def _get_target_monitor(self) -> win32_api.MonitorInfo:
        idx = self.monitor_combo.current()
        if 0 <= idx < len(self.monitors):
            return self.monitors[idx]
        return self.monitors[0]

    def _find_monitor_by_device(self, device_name: str) -> win32_api.MonitorInfo:
        if device_name == SPAN_MONITOR_TAG and len(self.monitors) >= 2:
            return self._get_span_monitor_info()
        for m in self.monitors:
            if m.device_name == device_name:
                return m
        return self._get_target_monitor()

    def _build_monitor_resolution_map(
        self, saved_devices: Sequence[str]
    ) -> Dict[str, win32_api.MonitorInfo]:
        """Ánh xạ tên màn hình đã lưu sang màn hình hiện tại:
        ưu tiên khớp chính xác device_name; với tên DISPLAY# cũ đã bị Windows đánh số lại,
        phân bổ 1-1 vào các màn hình trống trước khi dồn chung khi thiếu màn hình.
        """
        mapping: Dict[str, win32_api.MonitorInfo] = {}
        used_indices: Set[int] = set()
        unresolved: List[str] = []

        unique_devs: List[str] = []
        for dev in saved_devices:
            if dev and dev not in unique_devs:
                unique_devs.append(dev)

        for dev in unique_devs:
            if dev == SPAN_MONITOR_TAG:
                mapping[dev] = (
                    self._get_span_monitor_info()
                    if len(self.monitors) >= 2
                    else self.monitors[0]
                )
                continue
            matched = next((m for m in self.monitors if m.device_name == dev), None)
            if matched is not None:
                mapping[dev] = matched
                used_indices.add(matched.index)
            else:
                unresolved.append(dev)

        unused_mons = [m for m in self.monitors if m.index not in used_indices]
        for dev in unresolved:
            if unused_mons:
                picked = unused_mons.pop(0)
                mapping[dev] = picked
                used_indices.add(picked.index)
            else:
                mapping[dev] = self._get_target_monitor()

        return mapping

    def refresh_all(self) -> None:
        self._refresh_monitors()
        self.refresh_windows()

    def _refresh_monitors(self) -> None:
        prev_label = self.monitor_var.get()
        was_span = prev_label.startswith("Cả ") and "Span" in prev_label
        was_multi = (
            prev_label.startswith("Cả ")
            and "màn hình" in prev_label
            and not was_span
        )
        self.monitors = win32_api.enumerate_monitors()
        self._monitor_index_to_device = {m.index: m.device_name for m in self.monitors}
        labels = [m.display_label for m in self.monitors]
        if len(self.monitors) >= 2:
            labels.append(self._multi_monitor_label())
            labels.append(self._span_monitor_label())
        self.monitor_combo["values"] = labels

        if was_span and len(self.monitors) >= 2:
            self.monitor_var.set(self._span_monitor_label())
        elif was_multi and len(self.monitors) >= 2:
            self.monitor_var.set(self._multi_monitor_label())
        elif prev_label in labels:
            self.monitor_var.set(prev_label)
        elif labels:
            self.monitor_var.set(labels[0])

        scr_labels = [f"Màn {m.index}" for m in self.monitors]
        if len(self.monitors) >= 2:
            scr_labels.append("Span (Tất cả)")
        self.screen_target_combo["values"] = scr_labels
        if self.screen_target_var.get() not in scr_labels and scr_labels:
            self.screen_target_var.set(scr_labels[0])

        self._rebuild_monitor_shield_checkboxes()

    def _rebuild_monitor_shield_checkboxes(self) -> None:
        if not hasattr(self, "shield_mon_row"):
            return
        for child in self.shield_mon_row.winfo_children():
            child.destroy()

        t = THEME
        chk_wrap = tk.Frame(self.shield_mon_row, bg=t["bg_surface"])
        chk_wrap.pack(fill=tk.X)

        new_vars: Dict[int, tk.BooleanVar] = {}
        span_active = (
            (self.lock_manager.active and self._active_span_mode)
            or (not self.lock_manager.active and self._is_span_mode())
        )
        if span_active and len(self.monitors) >= 2:
            is_on = SPAN_MONITOR_ID in self.shielded_monitors
            var = tk.BooleanVar(value=is_on)
            new_vars[SPAN_MONITOR_ID] = var
            ttk.Checkbutton(
                chk_wrap,
                text="Khiên vùng Span",
                variable=var,
                style="Shield.TCheckbutton",
                command=lambda: self._on_monitor_shield_checkbox(SPAN_MONITOR_ID),
            ).pack(side=tk.LEFT, padx=(0, 12))
        else:
            for m in self.monitors:
                is_on = m.index in self.shielded_monitors
                var = tk.BooleanVar(value=is_on)
                new_vars[m.index] = var
                ttk.Checkbutton(
                    chk_wrap,
                    text=f"Khiên Màn {m.index}",
                    variable=var,
                    style="Shield.TCheckbutton",
                    command=lambda mid=m.index: self._on_monitor_shield_checkbox(mid),
                ).pack(side=tk.LEFT, padx=(0, 12))
        self.monitor_shield_vars = new_vars

    def _get_screen_editor_monitor_index(self) -> int:
        raw = self.screen_target_var.get().strip()
        if raw == "Span (Tất cả)" and len(self.monitors) >= 2:
            return SPAN_MONITOR_ID
        for m in self.monitors:
            if raw == f"Màn {m.index}":
                return m.index
        return self._get_target_monitor().index

    def _get_slot_count_for_screen(self, mid: int) -> int:
        if self.lock_manager.active and mid in self.current_monitor_trees:
            return len(layout_engine.collect_tree_slots(self.current_monitor_trees[mid]))
        if self._is_span_mode():
            return len(self.selected_hwnds) if mid == SPAN_MONITOR_ID else 0
        if self._is_multi_monitor_mode():
            return sum(
                1 for h in self.selected_hwnds if self.hwnd_monitor_map.get(h) == mid
            )
        if self._get_target_monitor().index == mid:
            return len(self.selected_hwnds)
        return 0

    def _refresh_screen_pattern_suggestions(self) -> None:
        if self.lock_manager.active:
            if self._active_span_mode and len(self.monitors) >= 2:
                self.screen_target_var.set("Span (Tất cả)")
            else:
                active_mids = sorted(
                    mid
                    for mid, t in self.current_monitor_trees.items()
                    if t is not None and mid != SPAN_MONITOR_ID
                )
                if len(active_mids) == 1:
                    self.screen_target_var.set(f"Màn {active_mids[0]}")
                elif active_mids and self._get_screen_editor_monitor_index() not in active_mids:
                    self.screen_target_var.set(f"Màn {active_mids[0]}")
        elif self._is_span_mode():
            self.screen_target_var.set("Span (Tất cả)")
        elif self._is_multi_monitor_mode():
            valid_scr = {f"Màn {m.index}" for m in self.monitors}
            if self.screen_target_var.get().strip() not in valid_scr:
                used_mids = sorted(
                    {
                        self.hwnd_monitor_map.get(h, self.monitors[0].index)
                        for h in self.selected_hwnds
                    }
                )
                first_mid = used_mids[0] if used_mids else self.monitors[0].index
                self.screen_target_var.set(f"Màn {first_mid}")
        else:
            target_mid = self._get_target_monitor().index
            self.screen_target_var.set(f"Màn {target_mid}")

        mid = self._get_screen_editor_monitor_index()
        cnt = self._get_slot_count_for_screen(mid)
        sugs = layout_engine.suggest_patterns_for_count(cnt)
        self.screen_pattern_combo["values"] = sugs
        if mid in self.custom_screen_patterns:
            orient, pat = self.custom_screen_patterns[mid]
            self.screen_orient_var.set("Theo Hàng" if orient == "V" else "Theo Cột")
            self.screen_pattern_var.set(pat)
        elif sugs:
            if self.screen_pattern_var.get() not in sugs:
                self.screen_pattern_var.set(sugs[0])
        else:
            self.screen_pattern_var.set("")

    def apply_custom_screen_pattern(self) -> None:
        if self.lock_manager.active and self.layout_frozen_var.get():
            self.status_var.set(
                "Đang bật 'Khóa bố cục' — hãy tắt Khóa bố cục trước khi đổi mẫu màn hình."
            )
            return

        mid = self._get_screen_editor_monitor_index()
        scr_name = "vùng Span" if mid == SPAN_MONITOR_ID else f"Màn {mid}"
        cnt = self._get_slot_count_for_screen(mid)
        if cnt <= 0:
            self.status_var.set(f"{scr_name} hiện chưa có ô cửa sổ nào.")
            return

        pat_raw = self.screen_pattern_var.get().strip()
        groups = layout_engine.parse_split_pattern(pat_raw, cnt)
        if groups is None:
            self._show_messagebox(
                messagebox.showwarning,
                "Mẫu chia ô chưa khớp",
                f"{scr_name} hiện có {cnt} ô, nhưng mẫu '{pat_raw}' không cộng đủ {cnt}.\n"
                f"Ví dụ hợp lệ cho {cnt} ô: {', '.join(layout_engine.suggest_patterns_for_count(cnt))}",
                parent=self.root,
            )
            return

        orient = "V" if self.screen_orient_var.get() == "Theo Hàng" else "H"
        norm_pat = "+".join(str(g) for g in groups)
        self.screen_pattern_var.set(norm_pat)
        self.custom_screen_patterns[mid] = (orient, norm_pat)
        self._clear_unlocked_custom_layout()

        if self.lock_manager.active and mid in self.current_monitor_trees:
            slot_ids = layout_engine.collect_tree_slots(self.current_monitor_trees[mid])
            if slot_ids:
                self.current_monitor_trees[mid] = layout_engine.build_pattern_tree(
                    slot_ids, groups, major_orientation=orient
                )
                self._reflow_monitor(mid)
                self.status_var.set(
                    f"Đã chia lại {scr_name} theo {self.screen_orient_var.get()}: {norm_pat}."
                )
                self._save_last_session()
                return

        self.status_var.set(
            f"Đã đặt mẫu cho {scr_name}: {self.screen_orient_var.get()} ({norm_pat}). Bấm 'Chia & Khóa cứng' để áp dụng."
        )
        self._save_last_session()

    def _remember_unlocked_custom_layout(
        self,
        trees: Dict[int, Optional[layout_engine.LayoutNode]],
        slots: List[LockedSlot],
        slot_mon_map: Dict[int, int],
    ) -> None:
        self._unlocked_custom_trees = {
            mid: copy.deepcopy(t) for mid, t in trees.items() if t is not None
        }
        self._unlocked_custom_slots = [copy.copy(s) for s in slots]
        self._unlocked_custom_mon_map = dict(slot_mon_map)

    def _clear_unlocked_custom_layout(self) -> None:
        self._unlocked_custom_trees = None
        self._unlocked_custom_slots = None
        self._unlocked_custom_mon_map = None

    def _sync_monitor_mode_from_trees(
        self, trees: Dict[int, Optional[layout_engine.LayoutNode]]
    ) -> None:
        if trees.get(SPAN_MONITOR_ID) is not None and len(self.monitors) >= 2:
            self.monitor_var.set(self._span_monitor_label())
            self._was_multi_mode = False
            return
        active_mids = sorted(
            mid for mid, t in trees.items() if t is not None and mid != SPAN_MONITOR_ID
        )
        if len(active_mids) >= 2 and len(self.monitors) >= 2:
            self.monitor_var.set(self._multi_monitor_label())
            self._was_multi_mode = True
        elif len(active_mids) == 1:
            m = self._get_monitor_by_index(active_mids[0])
            self.monitor_var.set(m.display_label)
            self._was_multi_mode = False

    def _on_preset_combo_selected(self) -> None:
        self._clear_unlocked_custom_layout()
        if self._is_span_mode():
            if SPAN_MONITOR_ID in self.custom_screen_patterns:
                self.custom_screen_patterns.pop(SPAN_MONITOR_ID, None)
                self._refresh_screen_pattern_suggestions()
                self._debounced_save_last_session()
        elif not self._is_multi_monitor_mode():
            target_mid = self._get_target_monitor().index
            if target_mid in self.custom_screen_patterns:
                self.custom_screen_patterns.pop(target_mid, None)
                self._refresh_screen_pattern_suggestions()
                self._debounced_save_last_session()

    def _on_monitor_mode_changed(self) -> None:
        self._clear_unlocked_custom_layout()
        is_multi = self._is_multi_monitor_mode()
        is_span = self._is_span_mode()
        if is_multi and not self._was_multi_mode:
            self.hwnd_monitor_map.clear()
        self._was_multi_mode = is_multi
        self._reconcile_hwnd_monitors()
        self._rebuild_monitor_shield_checkboxes()
        self._update_controls()
        self.render_tree()
        if is_span:
            self.status_var.set(
                f"Chế độ Mở rộng Span: các app đã chọn sẽ mở rộng phủ tất cả {len(self.monitors)} màn hình."
            )
        self._save_last_session()

    def _reconcile_hwnd_monitors(self) -> None:
        valid_mids = {m.index for m in self.monitors}
        if self._is_span_mode():
            for h in self.selected_hwnds:
                self.hwnd_monitor_map[h] = SPAN_MONITOR_ID
            return
        if not self._is_multi_monitor_mode():
            target_mid = self._get_target_monitor().index
            for h in self.selected_hwnds:
                self.hwnd_monitor_map[h] = target_mid
            return

        counts = {m.index: 0 for m in self.monitors}
        for h in self.selected_hwnds:
            mid = self.hwnd_monitor_map.get(h)
            if mid not in valid_mids:
                best_mid = min(counts.keys(), key=lambda k: (counts[k], k))
                self.hwnd_monitor_map[h] = best_mid
                mid = best_mid
            counts[mid] += 1

    def _parse_safe_gap(self) -> int:
        raw = self.gap_var.get().strip()
        try:
            val = int(raw)
        except ValueError:
            val = 0
        return max(0, min(32, val))

    def _get_safe_gap(self) -> int:
        val = self._parse_safe_gap()
        self.gap_var.set(str(val))
        return val

    def _get_row_app_icon(self, win: win32_api.WindowInfo) -> Optional[object]:
        if not HAS_PIL:
            return None
        exe_lower = win.exe_path.lower() if win.exe_path else ""
        if exe_lower and os.path.basename(exe_lower) != "applicationframehost.exe":
            cache_key = f"exe:{exe_lower}"
        else:
            cache_key = f"hwnd:{win.hwnd}"

        if cache_key in self._app_icon_cache:
            return self._app_icon_cache[cache_key]

        photo = None
        extracted = win32_api.extract_app_icon_rgba(
            win.hwnd, win.exe_path, size=self.APP_ICON_SIZE
        )
        if extracted is not None:
            w, h, rgba = extracted
            try:
                im = Image.frombytes("RGBA", (w, h), rgba)
                photo = ImageTk.PhotoImage(im)
            except Exception:
                photo = None

        if photo is None:
            photo = self._fallback_row_icon

        if photo is not None:
            self._app_icon_cache[cache_key] = photo
        return photo

    def refresh_windows(self) -> None:
        my_pid = os.getpid()
        self.all_windows = win32_api.scan_open_windows(exclude_pid=my_pid)
        self.window_map = {w.hwnd: w for w in self.all_windows}

        self.selected_hwnds = [
            h
            for h in self.selected_hwnds
            if h in self.window_map
            and not self._is_window_free_move(h, self.window_map[h].process_name)
        ]
        self.free_move_hwnds = {h for h in self.free_move_hwnds if h in self.window_map}
        self.lock_manager.set_free_move_hwnds(self.free_move_hwnds)
        self.hwnd_monitor_map = {
            h: m for h, m in self.hwnd_monitor_map.items() if h in self.window_map
        }
        self._free_move_restore_hints = {
            h: v for h, v in self._free_move_restore_hints.items() if h in self.window_map
        }
        self._reconcile_hwnd_monitors()

        alive_hwnd_keys = {f"hwnd:{w.hwnd}" for w in self.all_windows}
        for k in list(self._app_icon_cache.keys()):
            if k.startswith("hwnd:") and k not in alive_hwnd_keys:
                self._app_icon_cache.pop(k, None)

        self._update_controls()
        self.render_tree()
        self._sync_tray_state()
        self.status_var.set(
            f"Đã quét thấy {len(self.all_windows)} cửa sổ trên {len(self.monitors)} màn hình."
        )

    def _refresh_saved_presets(self, select_name: Optional[str] = None) -> None:
        self.saved_presets = presets.load_all_presets()
        names = [p.name for p in self.saved_presets]
        self.saved_preset_combo["values"] = names
        if select_name and select_name in names:
            self.saved_preset_var.set(select_name)
        elif self.saved_preset_var.get() not in names:
            self.saved_preset_var.set(names[0] if names else "")

        has_presets = bool(names)
        set_button_enabled(self.load_preset_btn, has_presets)
        set_button_enabled(self.delete_preset_btn, has_presets)
        self._sync_tray_state()

    def render_tree(self) -> None:
        focused_iid = self.tree.focus()
        try:
            y_top = self.tree.yview()[0]
        except Exception:
            y_top = 0.0
        self.tree.delete(*self.tree.get_children())

        keyword = self.search_var.get().strip().lower()
        slot_pos_map = {h: idx + 1 for idx, h in enumerate(self.selected_hwnds)}
        ordered_windows = [
            self.window_map[h] for h in self.selected_hwnds if h in self.window_map
        ]
        selected_set = set(self.selected_hwnds)
        unselected_windows = [w for w in self.all_windows if w.hwnd not in selected_set]

        locked_hwnds = self.lock_manager.get_locked_hwnds() if self.lock_manager.active else set()
        default_mid = (
            SPAN_MONITOR_ID
            if self._is_span_mode()
            else (self._get_target_monitor().index if self.monitors else 1)
        )

        row_idx = 0
        total_all = 0
        total_sel = 0
        total_free = 0
        for win in ordered_windows + unselected_windows:
            if keyword and (
                keyword not in win.process_name.lower()
                and keyword not in win.title.lower()
            ):
                continue

            is_sel = win.hwnd in selected_set
            is_free_win = win.hwnd in self.free_move_hwnds
            is_free_proc = self._is_process_free_move(win.process_name)
            is_free = is_free_win or is_free_proc
            total_all += 1
            if is_sel:
                total_sel += 1
            if is_free:
                total_free += 1

            if self.table_filter_mode == "selected" and not is_sel:
                continue
            if self.table_filter_mode == "free" and not is_free:
                continue

            check_icon = "●" if is_sel else "○"
            free_icon = "⇄" if is_free else "·"
            slot_text = f"#{slot_pos_map[win.hwnd]}" if is_sel else ""
            if is_sel:
                mid = self.hwnd_monitor_map.get(win.hwnd, default_mid)
                mon_text = "Span" if mid == SPAN_MONITOR_ID else f"Màn {mid}"
            else:
                mon_text = ""

            if is_free_win:
                state_text = "Tự do"
                tag = "free_move"
            elif is_free_proc:
                state_text = "Tự do (App)"
                tag = "free_move"
            elif win.hwnd in locked_hwnds:
                state_text = "Đang khóa"
                tag = "selected"
            elif is_sel:
                state_text = "Thu nhỏ" if win.is_minimized else "Đã chọn"
                tag = "selected"
            elif win.is_minimized:
                state_text = "Thu nhỏ"
                tag = "minimized"
            else:
                state_text = "Đang mở"
                tag = "even" if (row_idx % 2 == 0) else "odd"

            kwargs: Dict[str, Any] = {}
            if HAS_PIL:
                app_icon = self._get_row_app_icon(win)
                if app_icon is not None:
                    kwargs["image"] = app_icon

            self.tree.insert(
                "",
                tk.END,
                iid=str(win.hwnd),
                values=(
                    check_icon,
                    free_icon,
                    slot_text,
                    mon_text,
                    win.process_name,
                    win.title,
                    state_text,
                ),
                tags=(tag,),
                **kwargs,
            )
            row_idx += 1

        tab_btns = getattr(self, "filter_chip_btns", {})
        for key, lbl_text in (
            ("all", f"Tất cả  {total_all}"),
            ("selected", f"Đã chọn  {total_sel}"),
            ("free", f"Tự do  {total_free}"),
        ):
            if key in tab_btns:
                tab_btns[key].configure(text=lbl_text)

        if focused_iid and self.tree.exists(focused_iid):
            self.tree.focus(focused_iid)
            self.tree.selection_set(focused_iid)
        if y_top > 0.0:
            try:
                self.tree.yview_moveto(y_top)
            except Exception:
                pass

    def _toggle_hwnd(self, hwnd: int) -> None:
        self._clear_unlocked_custom_layout()
        win = self.window_map.get(hwnd)
        if hwnd in self.selected_hwnds:
            self.selected_hwnds.remove(hwnd)
            self.hwnd_monitor_map.pop(hwnd, None)
        else:
            if hwnd in self.free_move_hwnds:
                self.free_move_hwnds.discard(hwnd)
                self.lock_manager.unmark_free_move_hwnd(hwnd)
                label = win.process_name if win is not None else "cửa sổ này"
                self.status_var.set(
                    f"Đã bỏ chế độ Tự do riêng và tích chọn khóa {label}."
                )
                self._debounced_save_last_session()
            elif win is not None and self._is_process_free_move(win.process_name):
                proc_l = presets.normalize_process_name(win.process_name)
                self.free_move_processes.discard(proc_l)
                self.lock_manager.set_free_move_processes(self.free_move_processes)
                self.status_var.set(
                    f"Đã bỏ chế độ Tự do và tích chọn khóa {win.process_name}."
                )
                self._debounced_save_last_session()
            self.selected_hwnds.append(hwnd)
            self._reconcile_hwnd_monitors()

        self._update_controls()
        self.render_tree()
        self._sync_tray_state()
        if self.tree.exists(str(hwnd)):
            self.tree.focus(str(hwnd))
            self.tree.selection_set(str(hwnd))

    def _cycle_window_monitor(self, hwnd: int) -> None:
        if hwnd not in self.selected_hwnds or len(self.monitors) < 2:
            return
        self._clear_unlocked_custom_layout()
        if not self._is_multi_monitor_mode():
            self.status_var.set(
                "Hãy chọn 'Cả 2 màn hình (Chia song song)' ở mục Màn hình đích để gán riêng từng màn."
            )
            return

        cur_mid = self.hwnd_monitor_map.get(hwnd, self.monitors[0].index)
        mids = [m.index for m in self.monitors]
        cur_pos = mids.index(cur_mid) if cur_mid in mids else 0
        next_mid = mids[(cur_pos + 1) % len(mids)]

        self.hwnd_monitor_map[hwnd] = next_mid
        self.render_tree()
        if self.tree.exists(str(hwnd)):
            self.tree.focus(str(hwnd))
            self.tree.selection_set(str(hwnd))
        self.status_var.set(f"Đã chuyển cửa sổ sang Màn hình {next_mid}.")

    def _cycle_focused_window_monitor(self) -> None:
        focused = self.tree.focus()
        if focused:
            self._cycle_window_monitor(int(focused))

    def _on_tree_click(self, event: tk.Event) -> None:
        item_id = self.tree.identify_row(event.y)
        col_id = self.tree.identify_column(event.x)
        if not item_id:
            return
        hwnd = int(item_id)
        if col_id == "#1":
            self._toggle_hwnd(hwnd)
        elif col_id == "#2":
            self.toggle_free_move_window(hwnd)
            if self.tree.exists(item_id):
                self.tree.focus(item_id)
                self.tree.selection_set(item_id)
        elif col_id == "#4":
            self._cycle_window_monitor(hwnd)

    def _on_tree_double_click(self, event: tk.Event) -> None:
        item_id = self.tree.identify_row(event.y)
        col_id = self.tree.identify_column(event.x)
        if item_id and col_id not in ("#1", "#2", "#4"):
            self._toggle_hwnd(int(item_id))

    def _on_space_toggle(self, _event: tk.Event) -> str:
        focused = self.tree.focus()
        if focused:
            self._toggle_hwnd(int(focused))
        return "break"

    def move_slot(self, delta: int) -> None:
        focused = self.tree.focus()
        if not focused:
            return
        hwnd = int(focused)
        if hwnd not in self.selected_hwnds:
            self.status_var.set("Chỉ có thể đổi thứ tự các cửa sổ đã tích chọn.")
            return

        self._clear_unlocked_custom_layout()
        idx = self.selected_hwnds.index(hwnd)
        new_idx = idx + delta
        if 0 <= new_idx < len(self.selected_hwnds):
            self.selected_hwnds[idx], self.selected_hwnds[new_idx] = (
                self.selected_hwnds[new_idx],
                self.selected_hwnds[idx],
            )
            self.render_tree()
            self.tree.focus(str(hwnd))
            self.tree.selection_set(str(hwnd))

    def select_all_visible(self) -> None:
        self._clear_unlocked_custom_layout()
        keyword = self.search_var.get().strip().lower()
        selected_set = set(self.selected_hwnds)
        for win in self.all_windows:
            if self._is_window_free_move(win.hwnd, win.process_name):
                continue
            if keyword and (
                keyword not in win.process_name.lower()
                and keyword not in win.title.lower()
            ):
                continue
            if win.hwnd not in selected_set:
                self.selected_hwnds.append(win.hwnd)
                selected_set.add(win.hwnd)
        self._reconcile_hwnd_monitors()
        self._update_controls()
        self.render_tree()
        self._sync_tray_state()

    def clear_selection(self) -> None:
        self._clear_unlocked_custom_layout()
        self.selected_hwnds.clear()
        self.hwnd_monitor_map.clear()
        self._update_controls()
        self.render_tree()
        self._sync_tray_state()

    def _update_controls(self) -> None:
        count = len(self.selected_hwnds)
        free_cnt = len(self.free_move_processes) + len(self.free_move_hwnds)
        free_suffix = f"  •  Tự do: {free_cnt}" if free_cnt > 0 else ""
        self.count_label.config(
            text=(
                f"Đã chọn: {count} ô{free_suffix}"
                if count > 0
                else f"Đã chọn: 0 ô{free_suffix}"
            )
        )
        if hasattr(self, "clear_free_btn"):
            set_button_enabled(self.clear_free_btn, free_cnt > 0)

        is_multi = self._is_multi_monitor_mode()
        set_button_enabled(self.swap_mon_btn, is_multi)

        if is_multi:
            msg = "Tự động theo số app mỗi màn (Sửa vách ngăn để chỉnh)"
            self.preset_combo["values"] = [msg]
            self.preset_var.set(msg)
            has_sel = count > 0
            set_button_enabled(self.apply_btn, has_sel)
            set_button_enabled(self.tile_only_btn, has_sel)
            set_button_enabled(self.edit_btn, has_sel or self.lock_manager.active)
        else:
            presets_list = layout_engine.get_presets_for_count(count)
            self.preset_combo["values"] = presets_list
            if presets_list:
                if self.preset_var.get() not in presets_list:
                    self.preset_var.set(presets_list[0])
                set_button_enabled(self.apply_btn, True)
                set_button_enabled(self.tile_only_btn, True)
                set_button_enabled(self.edit_btn, True)
            else:
                self.preset_var.set("")
                set_button_enabled(self.apply_btn, False)
                set_button_enabled(self.tile_only_btn, False)
                set_button_enabled(self.edit_btn, self.lock_manager.active)

        set_button_enabled(self.unlock_btn, self.lock_manager.active)
        if self.lock_manager.active and self.layout_frozen_var.get():
            set_button_enabled(self.edit_btn, False)
        self._refresh_screen_pattern_suggestions()
        self._update_header_badge()

    def _on_freeze_checkbox_toggled(self) -> None:
        frozen = self.layout_frozen_var.get()
        self.lock_manager.layout_frozen = frozen
        if self.pill is not None:
            self.pill.set_layout_frozen(frozen)
        self._update_controls()
        self._sync_tray_state()
        self.status_var.set(
            "Đã KHÓA BỐ CỤC: không thể co kéo hay thay đổi kích thước ô."
            if frozen
            else "Đã MỞ khóa bố cục: có thể co kéo trực tiếp và chỉnh vách ngăn."
        )
        self._save_last_session()

    def _toggle_freeze_from_pill(self) -> bool:
        new_val = not self.layout_frozen_var.get()
        self.layout_frozen_var.set(new_val)
        self.lock_manager.layout_frozen = new_val
        self._update_controls()
        self._sync_tray_state()
        self.status_var.set(
            "Đã KHÓA BỐ CỤC: không thể co kéo hay thay đổi kích thước ô."
            if new_val
            else "Đã MỞ khóa bố cục: có thể co kéo trực tiếp và chỉnh vách ngăn."
        )
        self._save_last_session()
        return new_val

    def _clear_overlays(self, keep_shield_flags: bool = False) -> None:
        self._stop_shield_poll()
        for ov in list(self.shield_overlays.values()):
            ov.destroy()
        self.shield_overlays.clear()
        if not keep_shield_flags:
            self.shielded_slots.clear()

        if self.pill is not None:
            self.pill.destroy()
            self.pill = None

    def _on_pill_pos_changed(self, cx: int, ay: int, pinned: bool) -> None:
        self._pill_pos_state = (cx, ay, pinned)

    def _build_pill(self) -> None:
        if self.pill is not None:
            self.pill.destroy()
            self.pill = None
        if not self.lock_manager.active or not self.show_floating_pill_var.get():
            return
        active_mids = [mid for mid, t in self.current_monitor_trees.items() if t is not None]
        first_mid = sorted(active_mids)[0] if active_mids else self.monitors[0].index
        pill_mid = self.monitors[0].index if first_mid == SPAN_MONITOR_ID else first_mid
        pill_area = self._get_monitor_by_index(pill_mid).work_area
        active_cnt = sum(
            1 for s in self.lock_manager.slots.values() if s.state in ("ACTIVE", "MAXIMIZED")
        )
        self.pill = overlays.LockStatusPill(
            parent=self.root,
            work_area=pill_area,
            slot_count=active_cnt,
            get_slot_shield_states=self._get_slot_shield_states,
            on_toggle_shield=self._toggle_slot_shield,
            on_edit=self._open_edit_overlay_from_lock,
            on_unlock=self.unlock_all,
            on_show_main=self._show_main_window,
            auto_add_enabled=self.auto_add_var.get(),
            on_toggle_auto_add=self._toggle_auto_add_from_pill,
            layout_frozen=self.layout_frozen_var.get(),
            on_toggle_freeze=self._toggle_freeze_from_pill,
            auto_hide=self.auto_hide_panel_var.get(),
            get_monitor_shield_states=self._get_monitor_shield_states,
            on_toggle_monitor_shield=self._toggle_monitor_shield,
            on_clear_all_shields=self._clear_all_shields,
            get_monitors=lambda: self.monitors,
            initial_pos=self._pill_pos_state,
            on_pos_changed=self._on_pill_pos_changed,
        )
        self._raise_control_panels()

    def _on_auto_hide_toggled(self) -> None:
        enabled = self.auto_hide_panel_var.get()
        if self.pill is not None:
            self.pill.set_auto_hide(enabled)
        if enabled and self.lock_manager.active and self._is_main_window_visible():
            self._schedule_main_hover()
        self._save_last_session()

    def _toggle_auto_add_from_pill(self) -> bool:
        new_val = not self.auto_add_var.get()
        self.auto_add_var.set(new_val)
        self.lock_manager.auto_add_enabled = new_val
        self._sync_tray_state()
        self.status_var.set(
            "Đã BẬT tự động thêm ô khi mở phần mềm mới."
            if new_val
            else "Đã TẮT tự động thêm ô khi mở phần mềm mới."
        )
        self._save_last_session()
        return new_val

    # =========================================================================
    # KHIÊN CHỈ XEM (READ-ONLY SHIELD)
    # =========================================================================

    def _get_monitor_shield_states(self) -> List[Tuple[int, str, bool]]:
        out: List[Tuple[int, str, bool]] = []
        span_slots = [
            idx
            for idx in self.lock_manager.slots
            if self.slot_monitor_map.get(idx) == SPAN_MONITOR_ID
        ]
        if span_slots or SPAN_MONITOR_ID in self.shielded_monitors:
            all_on = SPAN_MONITOR_ID in self.shielded_monitors or (
                bool(span_slots)
                and all(idx in self.shielded_slots for idx in span_slots)
            )
            out.append((SPAN_MONITOR_ID, "Vùng Span", all_on))
        for m in self.monitors:
            slots_on_mon = [
                idx
                for idx in self.lock_manager.slots
                if self.slot_monitor_map.get(idx) == m.index
            ]
            if not slots_on_mon and not self.lock_manager.active:
                continue
            if slots_on_mon or m.index in self.shielded_monitors:
                all_on = (
                    m.index in self.shielded_monitors
                    or (
                        bool(slots_on_mon)
                        and all(idx in self.shielded_slots for idx in slots_on_mon)
                    )
                )
                out.append((m.index, f"Màn {m.index}", all_on))
        return out

    def _sync_monitor_shield_checkboxes(self) -> None:
        for mid, var in self.monitor_shield_vars.items():
            var.set(mid in self.shielded_monitors)

    def _on_monitor_shield_checkbox(self, mid: int) -> None:
        var = self.monitor_shield_vars.get(mid)
        desired = var.get() if var is not None else False
        mon_label = "vùng Span (tất cả màn)" if mid == SPAN_MONITOR_ID else f"Màn {mid}"
        if desired:
            self.shielded_monitors.add(mid)
            for idx in self.lock_manager.slots:
                if self.slot_monitor_map.get(idx) == mid:
                    self.shielded_slots.add(idx)
            self.status_var.set(
                f"Đã bật Khiên chỉ xem cho toàn bộ {mon_label} (không che bảng điều khiển)."
            )
        else:
            self.shielded_monitors.discard(mid)
            for idx in list(self.shielded_slots):
                if self.slot_monitor_map.get(idx) == mid:
                    self.shielded_slots.discard(idx)
            self.status_var.set(f"Đã tắt Khiên chỉ xem cho {mon_label}.")
        self._sync_active_shields()
        self._sync_tray_state()
        self._save_last_session()

    def _toggle_monitor_shield(self, mid: int) -> None:
        mon_label = "vùng Span" if mid == SPAN_MONITOR_ID else f"Màn {mid}"
        slots_on_mon = [
            idx
            for idx in self.lock_manager.slots
            if self.slot_monitor_map.get(idx) == mid
        ]
        all_slots_on = bool(slots_on_mon) and all(
            idx in self.shielded_slots for idx in slots_on_mon
        )
        if mid in self.shielded_monitors or all_slots_on:
            self.shielded_monitors.discard(mid)
            for idx in list(self.shielded_slots):
                if self.slot_monitor_map.get(idx) == mid:
                    self.shielded_slots.discard(idx)
            self.status_var.set(f"Đã tắt Khiên chỉ xem cho {mon_label}.")
        else:
            self.shielded_monitors.add(mid)
            for idx in self.lock_manager.slots:
                if self.slot_monitor_map.get(idx) == mid:
                    self.shielded_slots.add(idx)
            self.status_var.set(
                f"Đã bật Khiên chỉ xem cho toàn bộ {mon_label} (Giữ Alt để tạm bấm)."
            )
        self._sync_monitor_shield_checkboxes()
        self._sync_active_shields()
        self._sync_tray_state()
        self._save_last_session()

    def _clear_all_shields(self) -> None:
        self.shielded_monitors.clear()
        self.shielded_slots.clear()
        self._sync_monitor_shield_checkboxes()
        self._sync_active_shields()
        self._sync_tray_state()
        self.status_var.set("Đã tắt toàn bộ Khiên chỉ xem.")
        self._save_last_session()

    def _get_slot_shield_states(self) -> List[Tuple[int, str, bool]]:
        def _loc(idx: int) -> str:
            mid = self.slot_monitor_map.get(idx, 1)
            return "Span" if mid == SPAN_MONITOR_ID else f"Màn {mid}"

        return [
            (
                idx,
                f"{_loc(idx)} • {slot.process_name}",
                idx in self.shielded_slots,
            )
            for idx, slot in sorted(self.lock_manager.slots.items())
        ]

    def _toggle_slot_shield(self, slot_idx: int) -> None:
        slot = self.lock_manager.slots.get(slot_idx)
        if not slot:
            return
        mid = self.slot_monitor_map.get(slot_idx)
        if slot_idx in self.shielded_slots:
            self.shielded_slots.remove(slot_idx)
            if mid is not None:
                self.shielded_monitors.discard(mid)
            ov = self.shield_overlays.pop(slot_idx, None)
            if ov:
                ov.destroy()
            self.status_var.set(f"Đã tắt Khiên chỉ xem cho Ô #{slot_idx + 1}.")
        else:
            self.shielded_slots.add(slot_idx)
            if slot.state == "ACTIVE":
                self._ensure_shield_overlay(slot_idx, slot.rect)
            self.status_var.set(
                f"Đã bật Khiên chỉ xem cho Ô #{slot_idx + 1} (Giữ Alt để tạm bấm/cuộn)."
            )
        self._sync_monitor_shield_checkboxes()
        self._raise_control_panels()
        self._sync_tray_state()
        self._save_last_session()

    def _is_cursor_over_control_panel(self, cx: int, cy: int) -> bool:
        if self.edit_overlay is not None or self._modal_dialog_depth > 0:
            return True
        if self.pill is not None and self.pill.contains_point(cx, cy, pad=10):
            return True
        try:
            if self._is_main_window_visible():
                if self.root.grab_current() is not None:
                    return True
                rx = self.root.winfo_rootx() - 8
                ry = self.root.winfo_rooty() - 36
                rx2 = self.root.winfo_rootx() + self.root.winfo_width() + 8
                ry2 = self.root.winfo_rooty() + self.root.winfo_height() + 8
                if rx <= cx <= rx2 and ry <= cy <= ry2:
                    return True
        except Exception:
            pass
        return False

    def _raise_control_panels(self) -> None:
        try:
            if self._is_main_window_visible() and self.lock_manager.active:
                self.root.attributes("-topmost", True)
                win32_api.raise_topmost(self.root.winfo_id())
        except Exception:
            pass
        if self.pill is not None and self.pill._alive:
            try:
                self.pill.win.attributes("-topmost", True)
                win32_api.raise_topmost(self.pill.win.winfo_id())
            except Exception:
                pass

    def _stop_shield_poll(self) -> None:
        if self._shield_poll_job:
            try:
                self.root.after_cancel(self._shield_poll_job)
            except Exception:
                pass
            self._shield_poll_job = None

    def _ensure_shield_poll(self) -> None:
        if self.shield_overlays and not self._shield_poll_job and not self._exiting:
            self._shield_poll_job = self.root.after(35, self._poll_shields)
        elif not self.shield_overlays:
            self._stop_shield_poll()

    def _poll_shields(self) -> None:
        self._shield_poll_job = None
        if self._exiting or not self.shield_overlays:
            return
        try:
            alt_down = win32_api.is_alt_key_down()
            cx, cy = win32_api.get_cursor_pos()
            over_panel = self._is_cursor_over_control_panel(cx, cy)
            for slot_idx, ov in list(self.shield_overlays.items()):
                ov.sync_state(alt_down, over_panel)
                if not ov._alive:
                    self.shield_overlays.pop(slot_idx, None)
        except Exception as exc:
            presets.log_error("ZoneLockApp._poll_shields", exc)
        finally:
            if not self._exiting and self.shield_overlays:
                try:
                    self._shield_poll_job = self.root.after(35, self._poll_shields)
                except Exception as exc:
                    presets.log_error("ZoneLockApp._poll_shields reschedule", exc)

    def _ensure_shield_overlay(self, slot_idx: int, rect: win32_api.Rect) -> None:
        existing = self.shield_overlays.get(slot_idx)
        if existing is not None:
            existing.update_rect(rect)
            self._ensure_shield_poll()
            return
        self.shield_overlays[slot_idx] = overlays.ReadOnlyShieldOverlay(
            self.root,
            slot_idx,
            rect,
            is_cursor_over_panel=self._is_cursor_over_control_panel,
            managed_polling=True,
        )
        self._ensure_shield_poll()

    def _sync_active_shields(self) -> None:
        for slot_idx in self.lock_manager.slots:
            mid = self.slot_monitor_map.get(slot_idx)
            if mid in self.shielded_monitors:
                self.shielded_slots.add(slot_idx)

        for slot_idx in list(self.shield_overlays.keys()):
            slot = self.lock_manager.slots.get(slot_idx)
            if (
                slot_idx not in self.shielded_slots
                or not slot
                or slot.state != "ACTIVE"
            ):
                ov = self.shield_overlays.pop(slot_idx, None)
                if ov:
                    ov.destroy()

        for slot_idx in sorted(self.shielded_slots):
            slot = self.lock_manager.slots.get(slot_idx)
            if slot and slot.state == "ACTIVE":
                self._ensure_shield_overlay(slot_idx, slot.rect)

        self._ensure_shield_poll()
        self._raise_control_panels()

    def _update_pill_count(self) -> None:
        active_cnt = sum(
            1
            for s in self.lock_manager.slots.values()
            if s.state in ("ACTIVE", "MAXIMIZED")
        )
        if self.pill is not None:
            self.pill.update_slot_count(active_cnt)
        self._sync_tray_state()

    # =========================================================================
    # REFLOW & SỰ KIỆN LOCK MANAGER
    # =========================================================================

    def _collect_slot_min_sizes(
        self,
        slot_ids: Sequence[int],
        slots_by_id: Optional[Dict[int, LockedSlot]] = None,
        query_win32: bool = True,
    ) -> Dict[int, Tuple[int, int]]:
        src = slots_by_id if slots_by_id is not None else self.lock_manager.slots
        mins: Dict[int, Tuple[int, int]] = {}
        for sid in slot_ids:
            slot = src.get(sid)
            if slot is None or slot.state != "ACTIVE":
                continue
            if query_win32 and slot.wm_min_w == 0 and slot.wm_min_h == 0 and slot.hwnd:
                if (
                    win32_api.is_window_alive(slot.hwnd)
                    and not win32_api.is_window_minimized(slot.hwnd)
                    and win32_api.is_window_effectively_visible(slot.hwnd)
                ):
                    mw, mh = win32_api.get_window_min_track_size(
                        slot.hwnd, self.lock_manager.border_cache
                    )
                    if mw > 0:
                        slot.wm_min_w = mw
                    if mh > 0:
                        slot.wm_min_h = mh
            min_w = max(slot.effective_min_w, slot.wm_min_w)
            min_h = max(slot.effective_min_h, slot.wm_min_h)
            if min_w > 0 or min_h > 0:
                mins[sid] = (min_w, min_h)
        return mins

    def _reflow_monitor(
        self,
        mid: int,
        skip_hwnd: Optional[int] = None,
        force_hwnd: Optional[int] = None,
        force_hwnds: Optional[Set[int]] = None,
        return_failed: bool = False,
        _in_cleanup: bool = False,
        _allow_min_rebalance: bool = True,
    ) -> List[LockedSlot]:
        tree = self.current_monitor_trees.get(mid)
        if tree is None:
            self._sync_active_shields()
            self._update_pill_count()
            return []

        mon = self._get_monitor_by_index(mid)
        tree_slot_ids = layout_engine.collect_tree_slots(tree)
        min_sizes = self._collect_slot_min_sizes(tree_slot_ids, query_win32=True)
        rects_map, _ = layout_engine.compute_tree_layout(
            tree, mon.work_area, gap=self.current_gap, min_sizes=min_sizes or None
        )
        now = time.monotonic()
        batch_moves: List[Tuple[int, win32_api.Rect, LockedSlot]] = []
        failed_slots: List[LockedSlot] = []
        discovered_new_min = False

        for slot_idx, new_rect in rects_map.items():
            slot = self.lock_manager.slots.get(slot_idx)
            if not slot:
                continue
            slot.rect = new_rect
            slot.bounds = mon.work_area
            slot.reset_min_size_cache(clear_wm_min=False)
            is_forced = (
                (force_hwnd is not None and slot.hwnd == force_hwnd)
                or (force_hwnds is not None and slot.hwnd in force_hwnds)
            )
            if not (
                slot.state == "ACTIVE"
                and slot.hwnd
                and slot.hwnd != skip_hwnd
                and win32_api.is_window_alive(slot.hwnd)
                and not win32_api.is_window_minimized(slot.hwnd)
                and win32_api.is_window_effectively_visible(slot.hwnd)
                and (is_forced or not win32_api.is_window_maximized(slot.hwnd))
            ):
                continue

            if is_forced:
                slot.last_enforced_at = now
                res = win32_api.move_window_exact(
                    slot.hwnd, new_rect, quick=False, bounds=slot.bounds
                )
                if not res.success:
                    failed_slots.append(slot)
                else:
                    slot.record_move_result(res)
                    if slot.effective_min_w > slot.wm_min_w:
                        slot.wm_min_w = slot.effective_min_w
                        discovered_new_min = True
                    if slot.effective_min_h > slot.wm_min_h:
                        slot.wm_min_h = slot.effective_min_h
                        discovered_new_min = True
            else:
                cur = win32_api.get_extended_frame_rect(slot.hwnd)
                if cur is not None and (
                    abs(cur.left - new_rect.left) <= 2
                    and abs(cur.top - new_rect.top) <= 2
                    and abs(cur.right - new_rect.right) <= 2
                    and abs(cur.bottom - new_rect.bottom) <= 2
                ):
                    continue
                batch_moves.append((slot.hwnd, new_rect, slot))

        if batch_moves:
            clamps = {slot.hwnd: slot.clamp_tuple() for _, _, slot in batch_moves}
            bounds_map = {
                h: slot.bounds for h, _r, slot in batch_moves if slot.bounds is not None
            }
            results = win32_api.batch_move_windows_quick(
                [(h, r) for h, r, _ in batch_moves],
                border_cache=self.lock_manager.border_cache,
                known_clamps=clamps,
                bounds_by_hwnd=bounds_map or None,
            )
            for h, _r, slot in batch_moves:
                res = results.get(h)
                if res is None or not res.success:
                    failed_slots.append(slot)
                else:
                    slot.last_enforced_at = now
                    slot.record_move_result(res)
                    if slot.effective_min_w > slot.wm_min_w:
                        slot.wm_min_w = slot.effective_min_w
                        discovered_new_min = True
                    if slot.effective_min_h > slot.wm_min_h:
                        slot.wm_min_h = slot.effective_min_h
                        discovered_new_min = True

        if failed_slots and not return_failed and not _in_cleanup and skip_hwnd is None:
            for f_slot in failed_slots:
                if f_slot.hwnd and win32_api.is_window_alive(f_slot.hwnd):
                    self.lock_manager.mark_ignored_hwnd(f_slot.hwnd)
                self.slot_restore_hints.pop(f_slot.slot_index, None)
                self.shielded_slots.discard(f_slot.slot_index)
                self.lock_manager.remove_slot(f_slot.slot_index)
                self.slot_monitor_map.pop(f_slot.slot_index, None)
                self.current_monitor_trees[mid] = layout_engine.remove_slot_from_tree(
                    self.current_monitor_trees.get(mid), f_slot.slot_index
                )
            self._reflow_monitor(mid, _in_cleanup=True, _allow_min_rebalance=False)
            return []

        if (
            discovered_new_min
            and _allow_min_rebalance
            and not _in_cleanup
            and skip_hwnd is None
            and not failed_slots
        ):
            return self._reflow_monitor(
                mid,
                force_hwnd=None,
                force_hwnds=None,
                return_failed=return_failed,
                _in_cleanup=_in_cleanup,
                _allow_min_rebalance=False,
            )

        if skip_hwnd is not None:
            for s_idx, ov in self.shield_overlays.items():
                if s_idx in rects_map:
                    ov.update_rect(rects_map[s_idx])
            return failed_slots

        self._sync_active_shields()
        self._update_pill_count()
        return failed_slots

    def _on_slot_hidden(self, slot: LockedSlot) -> None:
        shield_ov = self.shield_overlays.pop(slot.slot_index, None)
        if shield_ov:
            shield_ov.destroy()

        mid = self.slot_monitor_map.get(slot.slot_index)
        if mid is not None and mid in self.current_monitor_trees:
            cur_tree = self.current_monitor_trees[mid]
            hint = layout_engine.get_restore_hint(cur_tree, slot.slot_index)
            if hint is not None:
                self.slot_restore_hints[slot.slot_index] = hint
            self.current_monitor_trees[mid] = layout_engine.remove_slot_from_tree(
                cur_tree, slot.slot_index
            )
            self._reflow_monitor(mid)
            loc_name = "vùng Span" if mid == SPAN_MONITOR_ID else f"Màn {mid}"
            self.status_var.set(
                f"Đã ẩn {slot.process_name}: các ô còn lại trên {loc_name} đã tự lấp đầy."
            )
            self._debounced_save_last_session()

    def _on_slot_unhidden(self, slot: LockedSlot) -> None:
        self.lock_manager.clear_hwnd_border_cache(slot.hwnd)
        valid_mids = self._valid_monitor_ids()
        mid = self.slot_monitor_map.get(slot.slot_index, self.monitors[0].index)
        if mid not in valid_mids:
            mid = self.monitors[0].index
        self.slot_monitor_map[slot.slot_index] = mid
        slot.is_span = mid == SPAN_MONITOR_ID
        if mid in self.shielded_monitors:
            self.shielded_slots.add(slot.slot_index)

        mon = self._get_monitor_by_index(mid)
        hint = self.slot_restore_hints.pop(slot.slot_index, None)
        self.current_monitor_trees[mid] = layout_engine.insert_slot_preserving_layout(
            self.current_monitor_trees.get(mid),
            slot.slot_index,
            mon.work_area,
            gap=self.current_gap,
            restore_hint=hint,
        )
        self._reflow_monitor(mid, force_hwnd=slot.hwnd)
        if slot.slot_index in self.shielded_slots and slot.state == "ACTIVE":
            self._ensure_shield_overlay(slot.slot_index, slot.rect)
        loc_name = "vùng Span" if mid == SPAN_MONITOR_ID else f"Màn {mid}"
        self.status_var.set(
            f"Đã mở lại {slot.process_name}: tự động thêm lại vào {loc_name}."
        )
        self._debounced_save_last_session()

    def _on_slot_closed(self, slot: LockedSlot) -> None:
        shield_ov = self.shield_overlays.pop(slot.slot_index, None)
        if shield_ov:
            shield_ov.destroy()

        if slot.slot_index in self.lock_manager._relaunch_targets:
            return

        self.slot_restore_hints.pop(slot.slot_index, None)
        if slot.hwnd:
            self._free_move_restore_hints.pop(slot.hwnd, None)
            self.free_move_hwnds.discard(slot.hwnd)
            self.lock_manager.unmark_free_move_hwnd(slot.hwnd)
        self.shielded_slots.discard(slot.slot_index)
        self.lock_manager.remove_slot(slot.slot_index)
        mid = self.slot_monitor_map.pop(slot.slot_index, None)
        if mid is not None and mid in self.current_monitor_trees:
            cur_tree = self.current_monitor_trees[mid]
            was_in_tree = slot.slot_index in layout_engine.collect_tree_slots(cur_tree)
            if was_in_tree:
                self.current_monitor_trees[mid] = layout_engine.remove_slot_from_tree(
                    cur_tree, slot.slot_index
                )
                self._reflow_monitor(mid)
            else:
                self._sync_active_shields()
                self._update_pill_count()
            self._sync_monitor_shield_checkboxes()
            self.status_var.set(
                f"Đã đóng {slot.process_name}: các ô còn lại đã tự lấp đầy."
            )
            if any(t is not None for t in self.current_monitor_trees.values()):
                self._debounced_save_last_session()

    def _on_slot_maximized(self, slot: LockedSlot) -> None:
        shield_ov = self.shield_overlays.pop(slot.slot_index, None)
        if shield_ov:
            shield_ov.destroy()
        self._update_pill_count()
        self.status_var.set(f"{slot.process_name} đang phóng to toàn màn hình.")

    def _on_slot_unmaximized(self, slot: LockedSlot) -> None:
        if slot.slot_index in self.shielded_slots and slot.state == "ACTIVE":
            self._ensure_shield_overlay(slot.slot_index, slot.rect)
        self._raise_control_panels()
        self._update_pill_count()

    def _on_slot_resized(
        self, slot: LockedSlot, new_rect: win32_api.Rect, live: bool
    ) -> None:
        mid = self.slot_monitor_map.get(slot.slot_index)
        if mid is None:
            return
        tree = self.current_monitor_trees.get(mid)
        if tree is None:
            return
        mon = self._get_monitor_by_index(mid)
        changed = layout_engine.apply_window_resize_to_tree(
            tree, mon.work_area, slot.slot_index, slot.rect, new_rect, gap=self.current_gap
        )
        if changed:
            self._reflow_monitor(mid, skip_hwnd=slot.hwnd if live else None)
        elif not live:
            self.lock_manager._enforce_slot_rect(slot, force=True)

    def _find_monitor_for_rect(self, rect: win32_api.Rect) -> win32_api.MonitorInfo:
        cx = (rect.left + rect.right) // 2
        cy = (rect.top + rect.bottom) // 2
        for m in self.monitors:
            if (
                m.full_rect.left <= cx <= m.full_rect.right
                and m.full_rect.top <= cy <= m.full_rect.bottom
            ):
                return m
        best = self.monitors[0]
        best_dist = float("inf")
        for m in self.monitors:
            mx = (m.full_rect.left + m.full_rect.right) // 2
            my = (m.full_rect.top + m.full_rect.bottom) // 2
            d = (cx - mx) ** 2 + (cy - my) ** 2
            if d < best_dist:
                best_dist = d
                best = m
        return best

    def _on_slot_moved_monitor(
        self, slot: LockedSlot, new_rect: win32_api.Rect
    ) -> bool:
        if len(self.monitors) < 2:
            return False
        src_mid = self.slot_monitor_map.get(slot.slot_index)
        if src_mid == SPAN_MONITOR_ID:
            return False
        dst_mon = self._find_monitor_for_rect(new_rect)
        if src_mid is None or dst_mon.index == src_mid:
            return False

        self.slot_restore_hints.pop(slot.slot_index, None)
        self.lock_manager.clear_hwnd_border_cache(slot.hwnd)
        slot.reset_min_size_cache(clear_wm_min=True)
        slot.bounds = dst_mon.work_area
        slot.startup_grace_until = time.monotonic() + 0.85
        self.current_monitor_trees[src_mid] = layout_engine.remove_slot_from_tree(
            self.current_monitor_trees.get(src_mid), slot.slot_index
        )
        self.slot_monitor_map[slot.slot_index] = dst_mon.index
        if slot.hwnd:
            self.hwnd_monitor_map[slot.hwnd] = dst_mon.index
        if dst_mon.index in self.shielded_monitors:
            self.shielded_slots.add(slot.slot_index)
        elif src_mid in self.shielded_monitors:
            self.shielded_slots.discard(slot.slot_index)

        self.current_monitor_trees[dst_mon.index] = layout_engine.insert_slot_preserving_layout(
            self.current_monitor_trees.get(dst_mon.index),
            slot.slot_index,
            dst_mon.work_area,
            gap=self.current_gap,
        )

        self._reflow_monitor(src_mid)
        self._reflow_monitor(dst_mon.index, force_hwnd=slot.hwnd)
        self._sync_monitor_mode_from_trees(self.current_monitor_trees)
        self._sync_monitor_shield_checkboxes()
        self._sync_tray_state()
        self.status_var.set(
            f"Đã chuyển {slot.process_name} từ Màn {src_mid} sang Màn {dst_mon.index} & tự chỉnh kích thước."
        )
        self._debounced_save_last_session()
        return True

    def _on_slot_swap(self, src_slot: LockedSlot, drop_pos: Tuple[int, int]) -> bool:
        mid = self.slot_monitor_map.get(src_slot.slot_index)
        if mid is None:
            return False
        tree = self.current_monitor_trees.get(mid)
        if tree is None:
            return False

        px, py = drop_pos
        dst_slot: Optional[LockedSlot] = None
        for idx, cand in self.lock_manager.slots.items():
            if idx == src_slot.slot_index or cand.state != "ACTIVE":
                continue
            if self.slot_monitor_map.get(idx) != mid:
                continue
            r = cand.rect
            if r.left <= px <= r.right and r.top <= py <= r.bottom:
                dst_slot = cand
                break

        if dst_slot is None:
            return False

        self.current_monitor_trees[mid] = layout_engine.swap_slots_in_tree(
            tree, src_slot.slot_index, dst_slot.slot_index
        )
        now = time.monotonic()
        src_slot.startup_grace_until = now + 0.85
        dst_slot.startup_grace_until = now + 0.85
        self._reflow_monitor(mid, force_hwnds={src_slot.hwnd, dst_slot.hwnd})
        self._sync_tray_state()
        self.status_var.set(
            f"Đã đổi vị trí {src_slot.process_name} ⇄ {dst_slot.process_name}."
        )
        self._debounced_save_last_session()
        return True

    def _on_new_windows_opened(
        self, wins: List[win32_api.WindowInfo]
    ) -> List[bool]:
        results: List[bool] = [True] * len(wins)
        affected_mids: Set[int] = set()
        new_hwnds_by_mon: Dict[int, Set[int]] = {}
        created_by_hwnd: Dict[int, Tuple[int, LockedSlot, int]] = {}
        now = time.monotonic()
        in_span_mode = self._active_span_mode and len(self.monitors) >= 2

        for i, win in enumerate(wins):
            if self._is_window_free_move(win.hwnd, win.process_name):
                results[i] = False
                continue

            if in_span_mode and len(self.monitors) >= 2:
                dst_mon = self._get_monitor_by_index(SPAN_MONITOR_ID)
            else:
                ext = win32_api.get_extended_frame_rect(win.hwnd)
                dst_mon = self._find_monitor_for_rect(ext) if ext else self.monitors[0]

            new_idx = self.next_slot_id
            self.next_slot_id += 1

            new_slot = LockedSlot(
                slot_index=new_idx,
                rect=dst_mon.work_area,
                hwnd=win.hwnd,
                process_name=win.process_name,
                exe_path=win.exe_path,
                title=win.title,
                state="ACTIVE",
                startup_grace_until=now + 0.85,
                is_span=(dst_mon.index == SPAN_MONITOR_ID),
                bounds=dst_mon.work_area,
            )
            self.lock_manager.add_slot(new_slot)
            self.slot_monitor_map[new_idx] = dst_mon.index
            if dst_mon.index in self.shielded_monitors:
                self.shielded_slots.add(new_idx)
            self.current_monitor_trees[dst_mon.index] = layout_engine.insert_slot_preserving_layout(
                self.current_monitor_trees.get(dst_mon.index),
                new_idx,
                dst_mon.work_area,
                gap=self.current_gap,
            )
            affected_mids.add(dst_mon.index)
            new_hwnds_by_mon.setdefault(dst_mon.index, set()).add(win.hwnd)
            created_by_hwnd[win.hwnd] = (i, new_slot, dst_mon.index)

        rollback_mids: Set[int] = set()
        for mid in sorted(affected_mids):
            failed_slots = self._reflow_monitor(
                mid,
                force_hwnds=new_hwnds_by_mon.get(mid),
                return_failed=True,
            )
            for f_slot in failed_slots:
                if f_slot.hwnd in created_by_hwnd:
                    pos, _, f_mid = created_by_hwnd[f_slot.hwnd]
                    results[pos] = False
                else:
                    f_mid = mid
                    if f_slot.hwnd and win32_api.is_window_alive(f_slot.hwnd):
                        self.lock_manager.mark_ignored_hwnd(f_slot.hwnd)
                self.shielded_slots.discard(f_slot.slot_index)
                self.lock_manager.remove_slot(f_slot.slot_index)
                self.slot_monitor_map.pop(f_slot.slot_index, None)
                self.current_monitor_trees[f_mid] = layout_engine.remove_slot_from_tree(
                    self.current_monitor_trees.get(f_mid), f_slot.slot_index
                )
                rollback_mids.add(f_mid)

        for r_mid in sorted(rollback_mids):
            self._reflow_monitor(r_mid, _in_cleanup=True)

        accepted_entries = [
            (wins[i], created_by_hwnd[wins[i].hwnd][1], created_by_hwnd[wins[i].hwnd][2])
            for i in range(len(wins))
            if results[i] and wins[i].hwnd in created_by_hwnd
        ]
        if accepted_entries:
            win32_api.bring_windows_forward([w.hwnd for w, _, _ in accepted_entries])
            self._raise_control_panels()
            self._sync_monitor_shield_checkboxes()
            self._sync_tray_state()
            if len(accepted_entries) == 1:
                w0, s0, m0 = accepted_entries[0]
                loc_name = "vùng Span" if m0 == SPAN_MONITOR_ID else f"Màn {m0}"
                self.status_var.set(
                    f"Đã tự thêm {w0.process_name} vào Ô #{s0.slot_index + 1} trên {loc_name}."
                )
            else:
                self.status_var.set(
                    f"Đã tự thêm {len(accepted_entries)} cửa sổ mới vào bố cục."
                )
            self._debounced_save_last_session()
        elif any(
            not ok and not self._is_window_free_move(wins[idx].hwnd, wins[idx].process_name)
            for idx, ok in enumerate(results)
        ):
            self.status_var.set(
                "Bỏ qua cửa sổ mới (bị UIPI/Admin chặn hoặc đã đóng — hãy chạy ZoneLock quyền Admin nếu cần khóa)."
            )
        return results

    def _on_new_window_opened(self, win: win32_api.WindowInfo) -> bool:
        return self._on_new_windows_opened([win])[0]

    def _on_panic_unlock(self) -> None:
        self.unlock_all()
        self._show_main_window()
        self.status_var.set("Đã mở khóa khẩn cấp bằng phím tắt Ctrl+Alt+Shift+R.")

    # =========================================================================
    # CHIA Ô, KHÓA CỨNG & MỞ KHÓA
    # =========================================================================

    def _compute_rects_from_monitor_trees(
        self,
        monitor_trees: Dict[int, Optional[layout_engine.LayoutNode]],
        gap: int,
        min_sizes: Optional[Dict[int, Tuple[int, int]]] = None,
    ) -> Tuple[Dict[int, win32_api.Rect], Dict[int, int]]:
        rects_map: Dict[int, win32_api.Rect] = {}
        slot_mon_map: Dict[int, int] = {}
        for mid, tree in monitor_trees.items():
            if tree is None:
                continue
            mon = self._get_monitor_by_index(mid)
            m_rects, _ = layout_engine.compute_tree_layout(
                tree, mon.work_area, gap=gap, min_sizes=min_sizes
            )
            for s_idx, r in m_rects.items():
                rects_map[s_idx] = r
                slot_mon_map[s_idx] = mon.index
        return rects_map, slot_mon_map

    def _build_single_monitor_tree(
        self,
        mid: int,
        slot_ids: List[int],
        preset_name: str = "",
    ) -> layout_engine.LayoutNode:
        custom = self.custom_screen_patterns.get(mid)
        if custom and (groups := layout_engine.parse_split_pattern(custom[1], len(slot_ids))):
            return layout_engine.build_pattern_tree(
                slot_ids, groups, major_orientation=custom[0]
            )

        if slot_ids == list(range(len(slot_ids))):
            return layout_engine.build_preset_tree(len(slot_ids), preset_name)
        return layout_engine.build_preset_tree_for_slots(slot_ids, preset_name)

    def _build_monitor_trees_from_selection(
        self,
    ) -> Tuple[Dict[int, layout_engine.LayoutNode], Dict[int, int]]:
        self._reconcile_hwnd_monitors()
        if self._is_span_mode():
            cnt = len(self.selected_hwnds)
            tree = self._build_single_monitor_tree(
                SPAN_MONITOR_ID, list(range(cnt)), self.preset_var.get()
            )
            slot_mon = {i: SPAN_MONITOR_ID for i in range(cnt)}
            return {SPAN_MONITOR_ID: tree}, slot_mon

        if not self._is_multi_monitor_mode():
            target_mon = self._get_target_monitor()
            cnt = len(self.selected_hwnds)
            tree = self._build_single_monitor_tree(
                target_mon.index, list(range(cnt)), self.preset_var.get()
            )
            slot_mon = {i: target_mon.index for i in range(cnt)}
            return {target_mon.index: tree}, slot_mon

        by_mon: Dict[int, List[int]] = {}
        for slot_idx, hwnd in enumerate(self.selected_hwnds):
            mid = self.hwnd_monitor_map.get(hwnd, self.monitors[0].index)
            by_mon.setdefault(mid, []).append(slot_idx)

        mon_trees: Dict[int, layout_engine.LayoutNode] = {}
        slot_mon: Dict[int, int] = {}
        for mid, slot_ids in sorted(by_mon.items()):
            mon_trees[mid] = self._build_single_monitor_tree(mid, slot_ids)
            for sid in slot_ids:
                slot_mon[sid] = mid
        return mon_trees, slot_mon

    def _apply_trees_and_lock(
        self,
        monitor_trees: Dict[int, Optional[layout_engine.LayoutNode]],
        gap: int,
        slots: List[LockedSlot],
        lock: bool,
        shielded: Optional[Set[int]] = None,
        keep_monitor_shields: bool = False,
    ) -> None:
        self.unlock_all(silent=True)
        self._clear_unlocked_custom_layout()
        if not keep_monitor_shields:
            self.shielded_monitors.clear()
            self._sync_monitor_shield_checkboxes()
        self.slot_restore_hints.clear()
        self._free_move_restore_hints.clear()

        self.current_monitor_trees = {
            mid: (copy.deepcopy(t) if t is not None else None)
            for mid, t in monitor_trees.items()
        }
        self._active_span_mode = bool(
            lock and slots and SPAN_MONITOR_ID in self.current_monitor_trees and len(self.monitors) >= 2
        )
        self.current_gap = gap
        self.shielded_slots = set(shielded) if shielded else set()
        self.next_slot_id = max((s.slot_index for s in slots), default=-1) + 1

        slots_by_id = {s.slot_index: s for s in slots}
        initial_mins = self._collect_slot_min_sizes(
            list(slots_by_id.keys()), slots_by_id=slots_by_id, query_win32=True
        )
        rects_map, slot_mon_map = self._compute_rects_from_monitor_trees(
            self.current_monitor_trees, gap, min_sizes=initial_mins or None
        )
        self.slot_monitor_map = slot_mon_map

        errors: List[str] = []
        min_warnings: List[str] = []
        active_hwnds: List[int] = []
        failed_slots: List[LockedSlot] = []
        rebalance_mids: Set[int] = set()

        for slot in slots:
            if slot.slot_index not in rects_map:
                slot.state = "MINIMIZED"
                slot.is_span = (
                    self.slot_monitor_map.get(slot.slot_index) == SPAN_MONITOR_ID
                )
                slot.bounds = None
                continue
            rect = rects_map[slot.slot_index]
            mid_s = self.slot_monitor_map.get(slot.slot_index, self.monitors[0].index)
            slot.rect = rect
            slot.bounds = self._get_monitor_by_index(mid_s).work_area
            slot.is_span = mid_s == SPAN_MONITOR_ID
            slot.reset_min_size_cache(clear_wm_min=False)
            if slot.hwnd and win32_api.is_window_alive(slot.hwnd):
                res = win32_api.move_window_exact(
                    slot.hwnd, rect, bounds=slot.bounds
                )
                now_mv = time.monotonic()
                slot.last_enforced_at = now_mv
                slot.startup_grace_until = now_mv + 0.9
                slot.record_move_result(res)
                if not res.success:
                    errors.append(
                        f"- #{slot.slot_index + 1} {slot.process_name}: {res.error_reason}"
                    )
                    slot.state = "CLOSED"
                    failed_slots.append(slot)
                else:
                    slot.state = "ACTIVE"
                    active_hwnds.append(slot.hwnd)
                    if slot.effective_min_w > slot.wm_min_w:
                        slot.wm_min_w = slot.effective_min_w
                        rebalance_mids.add(mid_s)
                    if slot.effective_min_h > slot.wm_min_h:
                        slot.wm_min_h = slot.effective_min_h
                        rebalance_mids.add(mid_s)
                    if res.min_size_warning:
                        min_warnings.append(
                            f"- #{slot.slot_index + 1} {slot.process_name}"
                        )
            else:
                slot.state = "CLOSED"

        if rebalance_mids and not failed_slots:
            updated_mins = self._collect_slot_min_sizes(
                list(slots_by_id.keys()), slots_by_id=slots_by_id, query_win32=False
            )
            rects_map, slot_mon_map = self._compute_rects_from_monitor_trees(
                self.current_monitor_trees, gap, min_sizes=updated_mins or None
            )
            self.slot_monitor_map = slot_mon_map
            for slot in slots:
                if (
                    slot.state == "ACTIVE"
                    and slot.slot_index in rects_map
                    and self.slot_monitor_map.get(slot.slot_index) in rebalance_mids
                ):
                    new_r = rects_map[slot.slot_index]
                    if new_r != slot.rect:
                        slot.rect = new_r
                        slot.reset_min_size_cache(clear_wm_min=False)
                        res = win32_api.move_window_exact(
                            slot.hwnd, new_r, quick=True, bounds=slot.bounds
                        )
                        slot.record_move_result(res)

        extra_ignored: Set[int] = set()
        if failed_slots:
            failed_ids = {s.slot_index for s in failed_slots}
            extra_ignored = {s.hwnd for s in failed_slots if s.hwnd}
            slots = [s for s in slots if s.slot_index not in failed_ids]
            self.shielded_slots.difference_update(failed_ids)
            for f_id in failed_ids:
                mid_f = self.slot_monitor_map.pop(f_id, None)
                if mid_f is not None and mid_f in self.current_monitor_trees:
                    self.current_monitor_trees[mid_f] = layout_engine.remove_slot_from_tree(
                        self.current_monitor_trees[mid_f], f_id
                    )
            alive_by_id = {s.slot_index: s for s in slots}
            retry_mins = self._collect_slot_min_sizes(
                list(alive_by_id.keys()), slots_by_id=alive_by_id, query_win32=False
            )
            rects_map, slot_mon_map = self._compute_rects_from_monitor_trees(
                self.current_monitor_trees, gap, min_sizes=retry_mins or None
            )
            self.slot_monitor_map.update(slot_mon_map)
            for slot in slots:
                if slot.slot_index in rects_map and slot.state == "ACTIVE":
                    slot.rect = rects_map[slot.slot_index]
                    mid_s = self.slot_monitor_map.get(slot.slot_index, self.monitors[0].index)
                    slot.bounds = self._get_monitor_by_index(mid_s).work_area
                    slot.reset_min_size_cache(clear_wm_min=False)
                    res = win32_api.move_window_exact(
                        slot.hwnd, slot.rect, quick=True, bounds=slot.bounds
                    )
                    slot.record_move_result(res)

        win32_api.bring_windows_forward(active_hwnds)
        active_mids = [mid for mid, t in self.current_monitor_trees.items() if t is not None]
        if SPAN_MONITOR_ID in active_mids:
            mon_desc = f"vùng Span ({len(self.monitors)} màn hình)"
        elif len(active_mids) > 1:
            mon_desc = f"{len(active_mids)} màn hình"
        else:
            mon_desc = f"Màn hình {active_mids[0] if active_mids else 1}"

        if lock and slots:
            if self.auto_minimize_var.get():
                self._hide_to_tray()
            else:
                try:
                    self.root.attributes("-topmost", True)
                except Exception:
                    pass
            hotkey_ok = self.lock_manager.start_lock(
                slots,
                auto_add_enabled=self.auto_add_var.get(),
                layout_frozen=self.layout_frozen_var.get(),
                extra_ignored_hwnds=extra_ignored,
                free_move_processes=self.free_move_processes,
                free_move_hwnds=self.free_move_hwnds,
            )
            self._build_pill()
            self._sync_active_shields()
            self._sync_monitor_shield_checkboxes()
            self._update_controls()
            self.render_tree()
            self._sync_tray_state()
            hk_note = (
                ""
                if hotkey_ok
                else " (Lưu ý: phím nóng Ctrl+Alt+Shift+R đang bị app khác chiếm)"
            )
            self.status_var.set(
                f"Đang khóa {len(slots)} vùng trên {mon_desc}.{hk_note}"
            )
            self._save_last_session(was_locked=True)
        elif lock:
            self._active_span_mode = False
            self._update_controls()
            self._sync_tray_state()
            self.status_var.set("Không có cửa sổ hợp lệ nào để khóa.")
            self._save_last_session(was_locked=False)
        else:
            self._active_span_mode = False
            self._sync_monitor_mode_from_trees(self.current_monitor_trees)
            self._remember_unlocked_custom_layout(
                self.current_monitor_trees, slots, self.slot_monitor_map
            )
            self._update_controls()
            self.render_tree()
            self._sync_tray_state()
            self.status_var.set(f"Đã chia {len(slots)} vùng trên {mon_desc}.")
            self._save_last_session(
                was_locked=False,
                explicit_trees=self.current_monitor_trees,
                explicit_slots=slots,
                explicit_slot_mon_map=dict(self.slot_monitor_map),
                explicit_shielded=self.shielded_slots,
            )

        if errors:
            for err in errors:
                presets.log_error(f"_apply_trees_and_lock move error: {err}")
            if self._restoring_session and self._start_minimized:
                self.status_var.set(
                    f"Cảnh báo khi khôi phục phiên: {len(errors)} cửa sổ bị bỏ qua (xem zonelock.log)."
                )
            else:
                self._show_main_window()
                self._show_messagebox(
                    messagebox.showwarning,
                    "Cảnh báo khi chia vùng",
                    "Một số cửa sổ không thể điều khiển:\n"
                    + "\n".join(errors)
                    + "\n\nGợi ý: Bấm 'Chạy Admin' nếu phần mềm mục tiêu đang chạy quyền Administrator.",
                    parent=self.root,
                )
        elif min_warnings:
            self.status_var.set(
                self.status_var.get()
                + f" ({len(min_warnings)} app chạm giới hạn kích thước tối thiểu.)"
            )

    def apply_tiling(self, lock: bool = True) -> None:
        self._cancel_boot_restore()
        # Lọc sạch mọi cửa sổ thuộc diện Di chuyển tự do trước khi chia
        self.selected_hwnds = [
            h
            for h in self.selected_hwnds
            if h not in self.window_map
            or not self._is_window_free_move(h, self.window_map[h].process_name)
        ]
        count = len(self.selected_hwnds)
        if count == 0:
            self.status_var.set("Chưa có phần mềm nào được chọn.")
            return

        gap = self._get_safe_gap()
        mon_trees_built, _ = self._build_monitor_trees_from_selection()
        mon_trees: Dict[int, Optional[layout_engine.LayoutNode]] = dict(mon_trees_built)
        rects_map, _ = self._compute_rects_from_monitor_trees(mon_trees, gap)

        slots: List[LockedSlot] = []
        for idx, hwnd in enumerate(self.selected_hwnds):
            win = self.window_map.get(hwnd)
            slots.append(
                LockedSlot(
                    slot_index=idx,
                    rect=rects_map[idx],
                    hwnd=hwnd,
                    process_name=win.process_name if win else "Unknown",
                    exe_path=win.exe_path if win else "",
                    title=win.title if win else "",
                )
            )

        self._apply_trees_and_lock(
            monitor_trees=mon_trees,
            gap=gap,
            slots=slots,
            lock=lock,
            shielded=set(),
            keep_monitor_shields=bool(lock and self.shielded_monitors),
        )

    def unlock_all(self, silent: bool = False) -> None:
        if not silent:
            self._cancel_boot_restore()
        was_active = self.lock_manager.active
        if not silent and was_active and self.current_monitor_trees and self.lock_manager.slots:
            self._remember_unlocked_custom_layout(
                self.current_monitor_trees,
                list(self.lock_manager.slots.values()),
                self.slot_monitor_map,
            )
        self.lock_manager.stop_lock()
        if self.edit_overlay is not None:
            try:
                self.edit_overlay.destroy()
            except Exception:
                pass
            self.edit_overlay = None
        self._active_span_mode = False
        self.current_monitor_trees.clear()
        self.slot_monitor_map.clear()
        self._clear_overlays(keep_shield_flags=False)
        self.slot_restore_hints.clear()
        self._free_move_restore_hints.clear()
        if not silent:
            self.shielded_monitors.clear()
            self._rebuild_monitor_shield_checkboxes()
        self._update_controls()
        if not silent:
            self.render_tree()
        self._sync_tray_state()
        if self._is_main_window_visible():
            try:
                self.root.attributes("-topmost", False)
            except Exception:
                pass
        if not silent and was_active:
            self.status_var.set("Đã mở khóa toàn bộ vùng làm việc.")
        if not silent:
            self._save_last_session(was_locked=False)

    # =========================================================================
    # CHỈNH VÁCH NGĂN & ĐỔI CHỖ OVERLAY
    # =========================================================================

    def open_divider_editor(self) -> None:
        if self.lock_manager.active:
            self._open_edit_overlay_from_lock()
            return

        count = len(self.selected_hwnds)
        if count == 0:
            self.status_var.set("Chọn ít nhất 1 cửa sổ để sửa vách ngăn.")
            return

        gap = self._get_safe_gap()
        mon_trees, _ = self._build_monitor_trees_from_selection()
        is_span_edit = self._is_span_mode()
        if is_span_edit:
            span_mon = self._get_span_monitor_info()
            multi_spec: Dict[int, Tuple[win32_api.Rect, Optional[layout_engine.LayoutNode]]] = {
                SPAN_MONITOR_ID: (span_mon.work_area, mon_trees.get(SPAN_MONITOR_ID))
            }
        else:
            multi_spec = {
                m.index: (m.work_area, mon_trees.get(m.index))
                for m in self.monitors
            }
        active_mids = [mid for mid, (_, t) in multi_spec.items() if t is not None]
        first_mid = sorted(active_mids)[0] if active_mids else self.monitors[0].index
        first_area, first_tree = multi_spec[first_mid]
        if first_tree is None:
            self.status_var.set("Không tìm thấy cây bố cục hợp lệ để chỉnh sửa.")
            return

        orig_hwnds = list(self.selected_hwnds)
        labels: List[Tuple[str, str]] = []
        for hwnd in orig_hwnds:
            w = self.window_map.get(hwnd)
            labels.append((w.process_name, w.title) if w else ("Unknown", ""))

        if self._is_main_window_visible():
            self._hide_to_tray()

        def _on_confirm_multi(
            trees_out: Dict[int, Optional[layout_engine.LayoutNode]],
            slot_orig_map: Dict[int, int],
            deleted_orig: List[int],
            lock: bool,
        ) -> None:
            self.edit_overlay = None
            for d_orig in deleted_orig:
                if 0 <= d_orig < len(orig_hwnds):
                    d_hwnd = orig_hwnds[d_orig]
                    self.hwnd_monitor_map.pop(d_hwnd, None)
                    win32_api.minimize_window(d_hwnd)

            rects_map, slot_mon = self._compute_rects_from_monitor_trees(trees_out, gap)
            new_selected: List[int] = []
            slots: List[LockedSlot] = []
            old_to_new: Dict[int, int] = {}

            for new_idx, old_slot_idx in enumerate(sorted(slot_orig_map.keys())):
                orig_idx = slot_orig_map[old_slot_idx]
                if not (0 <= orig_idx < len(orig_hwnds)):
                    continue
                hwnd = orig_hwnds[orig_idx]
                old_to_new[old_slot_idx] = new_idx
                new_selected.append(hwnd)
                self.hwnd_monitor_map[hwnd] = slot_mon[old_slot_idx]
                w = self.window_map.get(hwnd)
                slots.append(
                    LockedSlot(
                        slot_index=new_idx,
                        rect=rects_map[old_slot_idx],
                        hwnd=hwnd,
                        process_name=w.process_name if w else "Unknown",
                        exe_path=w.exe_path if w else "",
                        title=w.title if w else "",
                    )
                )

            remapped_trees: Dict[int, Optional[layout_engine.LayoutNode]] = {
                mid: _remap_layout_tree(t, old_to_new)
                for mid, t in trees_out.items()
                if t is not None
            }

            self.selected_hwnds = new_selected
            self._sync_monitor_mode_from_trees(remapped_trees)
            self._update_controls()
            self.render_tree()

            if not slots:
                self.unlock_all(silent=True)
                return

            self._apply_trees_and_lock(
                monitor_trees=remapped_trees,
                gap=gap,
                slots=slots,
                lock=lock,
                shielded=set(),
            )

        def _on_cancel() -> None:
            self.edit_overlay = None
            self._show_main_window()

        self.edit_overlay = overlays.EditLayoutOverlay(
            parent=self.root,
            work_area=first_area,
            layout_tree=first_tree,
            slot_labels=labels,
            gap=gap,
            on_confirm=lambda t, p, l: _on_confirm_multi(
                {first_mid: t}, {i: v for i, v in enumerate(p)}, [], l
            ),
            on_cancel=_on_cancel,
            multi_monitors=multi_spec,
            on_confirm_multi=_on_confirm_multi,
            span_anchor_rect=self.monitors[0].work_area if is_span_edit else None,
            span_monitor_rects=[m.work_area for m in self.monitors] if is_span_edit else None,
        )

    def _open_edit_overlay_from_lock(self) -> None:
        if not self.lock_manager.active:
            self.status_var.set("Hiện chưa có không gian nào đang khóa.")
            return
        if self.layout_frozen_var.get():
            self.status_var.set(
                "Đang bật 'Khóa bố cục' — hãy tắt Khóa bố cục trước khi sửa vách ngăn."
            )
            return
        if self.edit_overlay is not None:
            return

        if self._is_main_window_visible():
            self._hide_to_tray()

        self.lock_manager.pause()
        saved_shields = set(self.shielded_slots)
        self._clear_overlays(keep_shield_flags=True)

        active_slots_by_old_idx: Dict[int, LockedSlot] = {}
        for t in self.current_monitor_trees.values():
            for s_idx in layout_engine.collect_tree_slots(t):
                if s_idx in self.lock_manager.slots:
                    active_slots_by_old_idx[s_idx] = self.lock_manager.slots[s_idx]

        hidden_slots = [
            s
            for idx, s in self.lock_manager.slots.items()
            if idx not in active_slots_by_old_idx
        ]

        if not active_slots_by_old_idx:
            self.lock_manager.resume()
            self._build_pill()
            return

        sorted_old_ids = sorted(active_slots_by_old_idx.keys())
        old_to_temp = {old_id: i for i, old_id in enumerate(sorted_old_ids)}
        ordered_slots = [active_slots_by_old_idx[old_id] for old_id in sorted_old_ids]
        labels = [(s.process_name, s.title) for s in ordered_slots]
        gap = self.current_gap

        is_span_edit = self._active_span_mode and len(self.monitors) >= 2
        if is_span_edit:
            span_mon = self._get_span_monitor_info()
            multi_spec: Dict[int, Tuple[win32_api.Rect, Optional[layout_engine.LayoutNode]]] = {
                SPAN_MONITOR_ID: (
                    span_mon.work_area,
                    _remap_layout_tree(
                        self.current_monitor_trees.get(SPAN_MONITOR_ID), old_to_temp
                    ),
                )
            }
        else:
            multi_spec = {
                m.index: (
                    m.work_area,
                    _remap_layout_tree(
                        self.current_monitor_trees.get(m.index), old_to_temp
                    ),
                )
                for m in self.monitors
            }
        active_mids = [mid for mid, (_, t) in multi_spec.items() if t is not None]
        first_mid = sorted(active_mids)[0] if active_mids else self.monitors[0].index
        first_area, first_tree = multi_spec[first_mid]
        if first_tree is None:
            self.shielded_slots = saved_shields
            self.lock_manager.resume()
            self._build_pill()
            self._sync_active_shields()
            return

        def _on_confirm_multi(
            trees_out: Dict[int, Optional[layout_engine.LayoutNode]],
            slot_orig_map: Dict[int, int],
            deleted_orig: List[int],
            lock: bool,
        ) -> None:
            self.edit_overlay = None
            rects_map, slot_mon_map = self._compute_rects_from_monitor_trees(trees_out, gap)

            kept_all_slots: List[LockedSlot] = list(hidden_slots)
            for d_orig in deleted_orig:
                old_slot = ordered_slots[d_orig]
                win32_api.minimize_window(old_slot.hwnd)
                old_slot.state = "MINIMIZED"
                kept_all_slots.append(old_slot)

            new_slots_active: List[LockedSlot] = []
            new_shields: Set[int] = set(
                s.slot_index for s in hidden_slots if s.slot_index in saved_shields
            )

            temp_to_final_id: Dict[int, int] = {}
            for temp_slot_idx in sorted(slot_orig_map.keys()):
                orig_idx = slot_orig_map[temp_slot_idx]
                old_slot = ordered_slots[orig_idx]
                final_id = old_slot.slot_index
                temp_to_final_id[temp_slot_idx] = final_id

                cloned = LockedSlot(
                    slot_index=final_id,
                    rect=rects_map[temp_slot_idx],
                    hwnd=old_slot.hwnd,
                    process_name=old_slot.process_name,
                    exe_path=old_slot.exe_path,
                    title=old_slot.title,
                    state="ACTIVE" if old_slot.state == "MAXIMIZED" else old_slot.state,
                    is_span=(slot_mon_map[temp_slot_idx] == SPAN_MONITOR_ID),
                    bounds=self._get_monitor_by_index(
                        slot_mon_map[temp_slot_idx]
                    ).work_area,
                )
                new_slots_active.append(cloned)
                self.slot_monitor_map[final_id] = slot_mon_map[temp_slot_idx]
                if (
                    old_slot.slot_index in saved_shields
                    or slot_mon_map[temp_slot_idx] in self.shielded_monitors
                ):
                    new_shields.add(final_id)

            self.current_monitor_trees = {
                mid: _remap_layout_tree(t, temp_to_final_id)
                for mid, t in trees_out.items()
                if t is not None
            }
            self.next_slot_id = max(
                [s.slot_index for s in kept_all_slots + new_slots_active] + [-1]
            ) + 1
            self.shielded_slots = new_shields

            if not lock:
                saved_trees: Dict[int, Optional[layout_engine.LayoutNode]] = {
                    mid: copy.deepcopy(t)
                    for mid, t in self.current_monitor_trees.items()
                    if t is not None
                }
                saved_slot_mon = dict(self.slot_monitor_map)
                self.unlock_all(silent=True)
                self.shielded_monitors.clear()
                self._sync_monitor_shield_checkboxes()
                self._sync_monitor_mode_from_trees(saved_trees)
                self.selected_hwnds = [
                    s.hwnd
                    for s in new_slots_active
                    if s.hwnd and win32_api.is_window_alive(s.hwnd)
                ]
                self.hwnd_monitor_map = {
                    s.hwnd: saved_slot_mon.get(s.slot_index, self.monitors[0].index)
                    for s in new_slots_active
                    if s.hwnd and s.hwnd in self.selected_hwnds
                }
                for s in new_slots_active:
                    if s.hwnd and win32_api.is_window_alive(s.hwnd):
                        win32_api.move_window_exact(s.hwnd, s.rect)
                self.render_tree()
                self._update_controls()
                self._sync_tray_state()
                self._remember_unlocked_custom_layout(
                    saved_trees, new_slots_active, saved_slot_mon
                )
                self._save_last_session(
                    was_locked=False,
                    explicit_trees=saved_trees,
                    explicit_slots=new_slots_active,
                    explicit_slot_mon_map=saved_slot_mon,
                    explicit_shielded=set(),
                )
                self.status_var.set("Đã cập nhật bố cục và mở khóa.")
                return

            self.lock_manager.update_slots_after_edit(kept_all_slots + new_slots_active)
            self.lock_manager.resume(enforce=False)
            self._sync_monitor_mode_from_trees(self.current_monitor_trees)
            self.hwnd_monitor_map = {
                s.hwnd: self.slot_monitor_map.get(s.slot_index, self.monitors[0].index)
                for s in new_slots_active
                if s.hwnd
            }
            self._update_controls()
            self.render_tree()
            self._build_pill()
            self._sync_active_shields()
            self._sync_monitor_shield_checkboxes()
            self._sync_tray_state()
            self._debounced_save_last_session()
            self.status_var.set(
                f"Đã cập nhật bố cục ({len(new_slots_active)} ô hoạt động"
                + (f", {len(deleted_orig)} ô thu nhỏ)." if deleted_orig else ").")
            )

        def _on_cancel() -> None:
            self.edit_overlay = None
            self.shielded_slots = saved_shields
            self.lock_manager.resume()
            self._build_pill()
            self._sync_active_shields()

        self.edit_overlay = overlays.EditLayoutOverlay(
            parent=self.root,
            work_area=first_area,
            layout_tree=first_tree,
            slot_labels=labels,
            gap=gap,
            on_confirm=lambda t, p, l: _on_confirm_multi(
                {first_mid: t}, {i: v for i, v in enumerate(p)}, [], l
            ),
            on_cancel=_on_cancel,
            multi_monitors=multi_spec,
            on_confirm_multi=_on_confirm_multi,
            span_anchor_rect=self.monitors[0].work_area if is_span_edit else None,
            span_monitor_rects=[m.work_area for m in self.monitors] if is_span_edit else None,
        )

    # =========================================================================
    # WORKSPACE PRESET
    # =========================================================================

    def save_current_preset(self, preset_name_override: Optional[str] = None) -> None:
        if self.lock_manager.active and self.current_monitor_trees:
            gap = self.current_gap
            mon_trees_by_dev = {
                self._get_monitor_device_for_id(mid): copy.deepcopy(t)
                for mid, t in self.current_monitor_trees.items()
                if t is not None
            }
            if not mon_trees_by_dev:
                self._show_messagebox(
                    messagebox.showinfo,
                    "Chưa có ô hiển thị",
                    "Không có ô nào đang hiển thị để lưu Preset.",
                    parent=self.root,
                )
                return
            is_multi = len(mon_trees_by_dev) > 1
            mon_device = (
                MULTI_MONITOR_TAG if is_multi else next(iter(mon_trees_by_dev.keys()))
            )
            first_tree = next(iter(mon_trees_by_dev.values()))
            rules: List[presets.PresetSlotRule] = []
            active_ids = {
                s_idx
                for t in mon_trees_by_dev.values()
                for s_idx in layout_engine.collect_tree_slots(t)
            }
            for idx in sorted(active_ids):
                s = self.lock_manager.slots.get(idx)
                if not s:
                    continue
                mid = self.slot_monitor_map.get(idx, 1)
                dev = self._get_monitor_device_for_id(mid)
                rules.append(
                    presets.PresetSlotRule(
                        slot_index=idx,
                        process_name=s.process_name,
                        exe_path=s.exe_path,
                        title_hint=s.title[:40],
                        read_only=(idx in self.shielded_slots),
                        monitor_device=dev,
                    )
                )
        else:
            count = len(self.selected_hwnds)
            if count == 0:
                self._show_messagebox(
                    messagebox.showinfo,
                    "Chưa có dữ liệu",
                    "Hãy tích chọn cửa sổ hoặc đang ở trạng thái Khóa để lưu Preset.",
                    parent=self.root,
                )
                return
            gap = self._get_safe_gap()
            mon_trees, slot_mon = self._build_monitor_trees_from_selection()
            mon_trees_by_dev = {
                self._get_monitor_device_for_id(mid): t
                for mid, t in mon_trees.items()
            }
            is_multi = len(mon_trees_by_dev) > 1
            mon_device = (
                MULTI_MONITOR_TAG if is_multi else next(iter(mon_trees_by_dev.keys()))
            )
            first_tree = next(iter(mon_trees_by_dev.values()))
            rules = []
            for idx, hwnd in enumerate(self.selected_hwnds):
                w = self.window_map.get(hwnd)
                mid = slot_mon.get(idx, 1)
                dev = self._get_monitor_device_for_id(mid)
                rules.append(
                    presets.PresetSlotRule(
                        slot_index=idx,
                        process_name=w.process_name if w else "Unknown",
                        exe_path=w.exe_path if w else "",
                        title_hint=w.title[:40] if w else "",
                        read_only=(mid in self.shielded_monitors),
                        monitor_device=dev,
                    )
                )

        default_name = (
            self.saved_preset_var.get().strip() or f"Preset {len(self.saved_presets) + 1}"
        )
        if preset_name_override is not None:
            preset_name = preset_name_override.strip()
            if not preset_name:
                return
        else:
            dlg = _PresetNameDialog(self.root, default_name=default_name)
            if not dlg.result:
                return
            preset_name = dlg.result

        new_preset = presets.WorkspacePreset(
            name=preset_name,
            monitor_device=mon_device,
            gap=gap,
            tree=first_tree,
            slots=rules,
            monitor_trees=mon_trees_by_dev if is_multi else None,
            free_move_processes=sorted(self.free_move_processes) if self.free_move_processes else None,
        )
        presets.upsert_preset(new_preset)
        self._refresh_saved_presets(select_name=new_preset.name)
        self.status_var.set(f"Đã lưu Workspace Preset '{new_preset.name}'.")

    def load_and_lock_preset(self) -> None:
        name = self.saved_preset_var.get().strip()
        target_preset = next(
            (p for p in self.saved_presets if p.name == name), None
        )
        if not target_preset:
            self.status_var.set("Không tìm thấy Preset đã chọn.")
            return

        self._refresh_monitors()
        mon_trees_grouped: Dict[int, List[layout_engine.LayoutNode]] = {}
        if target_preset.monitor_device == MULTI_MONITOR_TAG and target_preset.monitor_trees:
            dev_map = self._build_monitor_resolution_map(list(target_preset.monitor_trees.keys()))
            for dev, tree in target_preset.monitor_trees.items():
                mon = dev_map[dev]
                mon_trees_grouped.setdefault(mon.index, []).append(copy.deepcopy(tree))
            if len(self.monitors) >= 2:
                self.monitor_var.set(self._multi_monitor_label())
        elif target_preset.monitor_device == SPAN_MONITOR_TAG:
            if len(self.monitors) >= 2:
                self.monitor_var.set(self._span_monitor_label())
                mon_trees_grouped.setdefault(SPAN_MONITOR_ID, []).append(
                    copy.deepcopy(target_preset.tree)
                )
            else:
                mon = self.monitors[0]
                self.monitor_var.set(mon.display_label)
                mon_trees_grouped.setdefault(mon.index, []).append(
                    copy.deepcopy(target_preset.tree)
                )
        else:
            mon = self._find_monitor_by_device(target_preset.monitor_device)
            mon_trees_grouped.setdefault(mon.index, []).append(copy.deepcopy(target_preset.tree))
            self.monitor_var.set(mon.display_label)

        mon_trees: Dict[int, Optional[layout_engine.LayoutNode]] = {
            mid: layout_engine.merge_layout_trees(trees_list)
            for mid, trees_list in mon_trees_grouped.items()
            if trees_list
        }

        # Nếu Preset có lưu danh sách app Tự do thì đồng bộ vào phiên hiện tại
        if target_preset.free_move_processes is not None:
            preset_slots_procs = {
                presets.normalize_process_name(r.process_name)
                for r in target_preset.slots
            }
            self.free_move_processes.update(
                p for p in target_preset.free_move_processes if p and p not in preset_slots_procs
            )
            self.lock_manager.set_free_move_processes(self.free_move_processes)

        self.gap_var.set(str(target_preset.gap))
        rects_map, _ = self._compute_rects_from_monitor_trees(
            mon_trees, target_preset.gap
        )

        open_windows = win32_api.scan_open_windows(exclude_pid=os.getpid())
        matched = presets.match_windows_to_preset(target_preset, open_windows)

        slots: List[LockedSlot] = []
        shielded: Set[int] = set()
        missing_rules: List[presets.PresetSlotRule] = []
        drop_from_tree_ids: List[int] = []

        for rule in sorted(target_preset.slots, key=lambda r: r.slot_index):
            if rule.slot_index not in rects_map:
                continue
            win = matched.get(rule.slot_index)
            if win is not None:
                if rule.read_only:
                    shielded.add(rule.slot_index)
                slots.append(
                    LockedSlot(
                        slot_index=rule.slot_index,
                        rect=rects_map[rule.slot_index],
                        hwnd=win.hwnd,
                        process_name=win.process_name,
                        exe_path=win.exe_path or rule.exe_path,
                        title=win.title,
                    )
                )
            elif rule.exe_path and os.path.isfile(rule.exe_path):
                if rule.read_only:
                    shielded.add(rule.slot_index)
                slots.append(
                    LockedSlot(
                        slot_index=rule.slot_index,
                        rect=rects_map[rule.slot_index],
                        hwnd=0,
                        process_name=rule.process_name,
                        exe_path=rule.exe_path,
                        title=rule.title_hint,
                        state="CLOSED",
                    )
                )
                missing_rules.append(rule)
            else:
                drop_from_tree_ids.append(rule.slot_index)

        if drop_from_tree_ids:
            for mid in list(mon_trees.keys()):
                t = mon_trees[mid]
                for drop_id in drop_from_tree_ids:
                    t = layout_engine.remove_slot_from_tree(t, drop_id)
                if t is None:
                    mon_trees.pop(mid, None)
                else:
                    mon_trees[mid] = t

        _, slot_mon_loaded = self._compute_rects_from_monitor_trees(
            mon_trees, target_preset.gap
        )
        self.selected_hwnds = [
            s.hwnd for s in slots if s.hwnd and win32_api.is_window_alive(s.hwnd)
        ]
        self.hwnd_monitor_map = {
            s.hwnd: slot_mon_loaded.get(s.slot_index, self.monitors[0].index)
            for s in slots
            if s.hwnd and win32_api.is_window_alive(s.hwnd)
        }
        self._was_multi_mode = self._is_multi_monitor_mode()
        self.render_tree()

        self._apply_trees_and_lock(
            monitor_trees=mon_trees,
            gap=target_preset.gap,
            slots=slots,
            lock=True,
            shielded=shielded,
        )
        if extra_dropped := [
            h for h in self.selected_hwnds if h not in self.lock_manager.get_locked_hwnds()
        ]:
            active_set = {
                s.hwnd for s in self.lock_manager.slots.values() if s.hwnd
            }
            self.selected_hwnds = [h for h in self.selected_hwnds if h in active_set]
            for h in extra_dropped:
                self.hwnd_monitor_map.pop(h, None)
            self.render_tree()

        relaunched = 0
        for rule in missing_rules:
            if rule.slot_index in self.lock_manager.slots:
                if self.lock_manager.launch_and_capture_for_slot(
                    rule.slot_index, timeout=10.0
                ):
                    relaunched += 1
                else:
                    self._on_slot_closed(self.lock_manager.slots[rule.slot_index])

        if relaunched:
            self.status_var.set(
                f"Đã nạp Preset '{target_preset.name}': đang tự mở lại {relaunched} app thiếu..."
            )
        else:
            self.status_var.set(f"Đã nạp & khóa Preset '{target_preset.name}'.")

    def delete_selected_preset(self, skip_confirm: bool = False) -> None:
        name = self.saved_preset_var.get().strip()
        if not name:
            return
        if skip_confirm or self._show_messagebox(
            messagebox.askyesno,
            "Xác nhận xóa Preset",
            f"Bạn có chắc muốn xóa Preset '{name}'?",
            parent=self.root,
        ):
            presets.delete_preset(name)
            self._refresh_saved_presets()
            self.status_var.set(f"Đã xóa Preset '{name}'.")

    # =========================================================================
    # THAY ĐỔI MÀN HÌNH & LƯU / KHÔI PHỤC PHIÊN LÀM VIỆC
    # =========================================================================

    def _on_display_change(self) -> None:
        if self._exiting:
            return
        if self._display_change_job:
            try:
                self.root.after_cancel(self._display_change_job)
            except Exception:
                pass
            self._display_change_job = None
        self._display_change_job = self.root.after(250, self._apply_display_change)

    def _apply_display_change(self) -> None:
        self._display_change_job = None
        if self._exiting:
            return
        if self.edit_overlay is not None:
            try:
                self.edit_overlay.destroy()
            except Exception:
                pass
            self.edit_overlay = None
            if self.lock_manager.active:
                self.lock_manager.resume(enforce=False)
            self.status_var.set("Màn hình thay đổi — đã đóng trình sửa vách ngăn để cập nhật bố cục.")

        old_idx_to_dev = dict(self._monitor_index_to_device)
        self._refresh_monitors()
        new_dev_to_idx = {m.device_name: m.index for m in self.monitors}
        self.lock_manager.clear_border_cache()
        valid_mids = self._valid_monitor_ids()
        fallback_mon = self.monitors[0]

        def _remap_mid(old_mid: int) -> int:
            if old_mid == SPAN_MONITOR_ID:
                return SPAN_MONITOR_ID if SPAN_MONITOR_ID in valid_mids else fallback_mon.index
            old_dev = old_idx_to_dev.get(old_mid)
            if old_dev and old_dev in new_dev_to_idx:
                return new_dev_to_idx[old_dev]
            if not old_dev and old_mid in valid_mids:
                return old_mid
            return fallback_mon.index

        self.shielded_monitors = {
            _remap_mid(mid)
            for mid in self.shielded_monitors
            if (mid == SPAN_MONITOR_ID and SPAN_MONITOR_ID in valid_mids)
            or (old_idx_to_dev.get(mid) in new_dev_to_idx)
            or (mid not in old_idx_to_dev and mid in valid_mids)
        }
        remapped_pats: Dict[int, Tuple[str, str]] = {}
        for mid, pat_pair in self.custom_screen_patterns.items():
            if (
                (mid == SPAN_MONITOR_ID and SPAN_MONITOR_ID in valid_mids)
                or (old_idx_to_dev.get(mid) in new_dev_to_idx)
                or (mid not in old_idx_to_dev and mid in valid_mids)
            ):
                remapped_pats[_remap_mid(mid)] = pat_pair
        self.custom_screen_patterns = remapped_pats
        self._sync_monitor_shield_checkboxes()
        self._refresh_screen_pattern_suggestions()

        def _remap_tree_dict(
            trees: Dict[int, Optional[layout_engine.LayoutNode]],
            mon_map: Optional[Dict[int, int]],
        ) -> Tuple[Dict[int, Optional[layout_engine.LayoutNode]], Set[int]]:
            grouped: Dict[int, List[layout_engine.LayoutNode]] = {}
            updated_slots: Set[int] = set()
            for old_mid, tree in trees.items():
                if tree is None:
                    continue
                new_mid = _remap_mid(old_mid)
                grouped.setdefault(new_mid, []).append(tree)
                if mon_map is not None:
                    for s_idx in layout_engine.collect_tree_slots(tree):
                        mon_map[s_idx] = new_mid
                        updated_slots.add(s_idx)
            return (
                {
                    mid: layout_engine.merge_layout_trees(t_list)
                    for mid, t_list in grouped.items()
                    if t_list
                },
                updated_slots,
            )

        if not self.lock_manager.active or not self.current_monitor_trees:
            if self._unlocked_custom_trees:
                self._unlocked_custom_trees, updated_u = _remap_tree_dict(
                    self._unlocked_custom_trees, self._unlocked_custom_mon_map
                )
                if self._unlocked_custom_mon_map is not None:
                    for s_idx, mid in list(self._unlocked_custom_mon_map.items()):
                        if s_idx not in updated_u:
                            self._unlocked_custom_mon_map[s_idx] = _remap_mid(mid)
            self.hwnd_monitor_map = {
                h: _remap_mid(m) for h, m in self.hwnd_monitor_map.items()
            }
            self._reconcile_hwnd_monitors()
            self._update_controls()
            self.render_tree()
            self._sync_tray_state()
            self._debounced_save_last_session()
            return

        self.current_monitor_trees, updated_slots = _remap_tree_dict(
            self.current_monitor_trees, self.slot_monitor_map
        )
        for s_idx, mid in list(self.slot_monitor_map.items()):
            if s_idx not in updated_slots:
                self.slot_monitor_map[s_idx] = _remap_mid(mid)
        if SPAN_MONITOR_ID not in valid_mids:
            self._active_span_mode = False
        for slot in self.lock_manager.slots.values():
            slot.is_span = (
                self.slot_monitor_map.get(slot.slot_index) == SPAN_MONITOR_ID
            )
        self._sync_monitor_mode_from_trees(self.current_monitor_trees)
        self._rebuild_monitor_shield_checkboxes()

        rects_map, slot_mon_disp = self._compute_rects_from_monitor_trees(
            self.current_monitor_trees, self.current_gap
        )
        bounds_map = {
            s_idx: self._get_monitor_by_index(mid).work_area
            for s_idx, mid in slot_mon_disp.items()
        }
        self.lock_manager.update_rects(rects_map, bounds_by_slot=bounds_map)
        self._build_pill()
        self._sync_active_shields()
        self._sync_tray_state()
        self._debounced_save_last_session()

    def _debounced_save_last_session(self, delay_ms: int = 350) -> None:
        if getattr(self, "_restoring_session", False) or getattr(self, "_exiting", False):
            return
        if self._save_session_job:
            try:
                self.root.after_cancel(self._save_session_job)
            except Exception:
                pass
            self._save_session_job = None
        self._save_session_job = self.root.after(delay_ms, self._flush_debounced_save)

    def _flush_debounced_save(self) -> None:
        self._save_session_job = None
        self._save_last_session()

    def _serialize_slots_for_session(
        self,
        slots_list: List[LockedSlot],
        slot_mon_map: Dict[int, int],
        shielded_set: Set[int],
        valid_mids: Set[int],
    ) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for slot in sorted(slots_list, key=lambda s: s.slot_index):
            mid = slot_mon_map.get(slot.slot_index, self.monitors[0].index)
            if mid not in valid_mids:
                mid = self.monitors[0].index
            out.append(
                {
                    "slot_index": slot.slot_index,
                    "monitor_device": self._get_monitor_device_for_id(mid),
                    "process_name": slot.process_name,
                    "exe_path": slot.exe_path,
                    "title": slot.title,
                    "shielded": slot.slot_index in shielded_set,
                }
            )
        return out

    def _save_last_session(
        self,
        was_locked: Optional[bool] = None,
        explicit_trees: Optional[Dict[int, Optional[layout_engine.LayoutNode]]] = None,
        explicit_slots: Optional[List[LockedSlot]] = None,
        explicit_slot_mon_map: Optional[Dict[int, int]] = None,
        explicit_shielded: Optional[Set[int]] = None,
    ) -> None:
        if self._save_session_job:
            try:
                self.root.after_cancel(self._save_session_job)
            except Exception:
                pass
            self._save_session_job = None
        if getattr(self, "_restoring_session", False):
            return
        if not getattr(self, "monitors", None):
            return

        locked_flag = self.lock_manager.active if was_locked is None else was_locked
        if not locked_flag and getattr(self, "_pending_boot_data", None) is not None and was_locked is None:
            locked_flag = True

        if self._is_span_mode():
            mon_mode = "span"
        elif self._is_multi_monitor_mode():
            mon_mode = "multi"
        else:
            mon_mode = self._get_target_monitor().device_name
        valid_mids = self._valid_monitor_ids()
        custom_pats = {
            self._get_monitor_device_for_id(mid): [ori, pat]
            for mid, (ori, pat) in self.custom_screen_patterns.items()
            if mid in valid_mids
        }
        shielded_mon_devs = [
            self._get_monitor_device_for_id(mid)
            for mid in sorted(self.shielded_monitors)
            if mid in valid_mids
        ]

        trees_payload: Dict[str, Any] = self._last_session_trees_cache
        slots_payload: List[Dict[str, Any]] = self._last_session_slots_cache

        if explicit_trees is not None and explicit_slots is not None:
            s_mon_map = (
                explicit_slot_mon_map
                if explicit_slot_mon_map is not None
                else self.slot_monitor_map
            )
            sh_set = (
                explicit_shielded
                if explicit_shielded is not None
                else self.shielded_slots
            )
            trees_payload = {
                self._get_monitor_device_for_id(mid): presets.serialize_tree(t)
                for mid, t in explicit_trees.items()
                if t is not None and mid in valid_mids
            }
            slots_payload = self._serialize_slots_for_session(
                explicit_slots, s_mon_map, sh_set, valid_mids
            )
        elif self.lock_manager.active and any(
            t is not None for t in self.current_monitor_trees.values()
        ):
            trees_payload = {
                self._get_monitor_device_for_id(mid): presets.serialize_tree(t)
                for mid, t in self.current_monitor_trees.items()
                if t is not None and mid in valid_mids
            }
            slots_payload = self._serialize_slots_for_session(
                list(self.lock_manager.slots.values()),
                self.slot_monitor_map,
                self.shielded_slots,
                valid_mids,
            )
        elif self._unlocked_custom_trees is not None and self._unlocked_custom_slots:
            s_mon_map = (
                self._unlocked_custom_mon_map
                if self._unlocked_custom_mon_map is not None
                else self.slot_monitor_map
            )
            trees_payload = {
                self._get_monitor_device_for_id(mid): presets.serialize_tree(t)
                for mid, t in self._unlocked_custom_trees.items()
                if t is not None and mid in valid_mids
            }
            slots_payload = self._serialize_slots_for_session(
                self._unlocked_custom_slots, s_mon_map, set(), valid_mids
            )
        elif self.selected_hwnds:
            mon_trees, slot_mon = self._build_monitor_trees_from_selection()
            trees_payload = {
                self._get_monitor_device_for_id(mid): presets.serialize_tree(t)
                for mid, t in mon_trees.items()
                if t is not None
            }
            slots_payload = []
            default_mid = (
                SPAN_MONITOR_ID
                if self._is_span_mode()
                else self._get_target_monitor().index
            )
            for idx, hwnd in enumerate(self.selected_hwnds):
                w = self.window_map.get(hwnd)
                mid = slot_mon.get(idx, default_mid)
                slots_payload.append(
                    {
                        "slot_index": idx,
                        "monitor_device": self._get_monitor_device_for_id(mid),
                        "process_name": w.process_name if w else "Unknown",
                        "exe_path": w.exe_path if w else "",
                        "title": w.title if w else "",
                        "shielded": False,
                    }
                )

        self._last_session_trees_cache = trees_payload
        self._last_session_slots_cache = slots_payload

        free_move_windows_payload: List[Dict[str, str]] = []
        for fh in sorted(self.free_move_hwnds):
            fw = self.window_map.get(fh)
            if fw is not None and fw.process_name:
                free_move_windows_payload.append(
                    {"process_name": fw.process_name, "title": fw.title}
                )

        payload = {
            "version": SESSION_SCHEMA_VERSION,
            "monitor_mode": mon_mode,
            "gap": self._parse_safe_gap(),
            "auto_minimize": self.auto_minimize_var.get(),
            "auto_add": self.auto_add_var.get(),
            "auto_hide_panel": self.auto_hide_panel_var.get(),
            "layout_frozen": self.layout_frozen_var.get(),
            "show_floating_pill": self.show_floating_pill_var.get(),
            "free_move_processes": sorted(self.free_move_processes),
            "free_move_windows": free_move_windows_payload,
            "custom_screen_patterns": custom_pats,
            "shielded_monitor_devices": shielded_mon_devs,
            "was_locked": locked_flag,
            "monitor_trees": trees_payload,
            "slots": slots_payload,
        }
        presets.save_last_session(payload)

    def _restore_last_session_on_startup(self) -> None:
        data = presets.load_last_session()
        if not data:
            return

        self._restoring_session = True
        try:
            self.gap_var.set(str(max(0, min(32, _safe_int(data.get("gap", 0), 0)))))
            self.auto_minimize_var.set(bool(data.get("auto_minimize", True)))
            self.auto_add_var.set(bool(data.get("auto_add", True)))
            self.auto_hide_panel_var.set(bool(data.get("auto_hide_panel", True)))
            self.layout_frozen_var.set(bool(data.get("layout_frozen", False)))
            self.show_floating_pill_var.set(bool(data.get("show_floating_pill", False)))
            self.free_move_processes = set(
                presets.sanitize_free_move_processes(data.get("free_move_processes", []))
            )
            self.free_move_hwnds = set()
            raw_fm_wins = data.get("free_move_windows", [])
            if isinstance(raw_fm_wins, list):
                matched_fm: Set[int] = set()
                for entry in raw_fm_wins:
                    if not isinstance(entry, dict):
                        continue
                    fp_l = presets.normalize_process_name(str(entry.get("process_name", "")))
                    ft_s = str(entry.get("title", ""))
                    if not fp_l:
                        continue
                    for w in self.all_windows:
                        if w.hwnd in matched_fm:
                            continue
                        if w.process_name.lower() == fp_l and w.title == ft_s:
                            matched_fm.add(w.hwnd)
                            break
                self.free_move_hwnds = matched_fm
            self.lock_manager.set_free_move_hwnds(self.free_move_hwnds)
            self.lock_manager.set_free_move_processes(self.free_move_processes)

            mon_mode = str(data.get("monitor_mode", ""))
            if mon_mode == "span" and len(self.monitors) >= 2:
                self.monitor_var.set(self._span_monitor_label())
            elif mon_mode == "multi" and len(self.monitors) >= 2:
                self.monitor_var.set(self._multi_monitor_label())
            elif mon_mode:
                matched_mon = next(
                    (m for m in self.monitors if m.device_name == mon_mode), None
                )
                if matched_mon:
                    self.monitor_var.set(matched_mon.display_label)
            self._was_multi_mode = self._is_multi_monitor_mode()
            self._rebuild_monitor_shield_checkboxes()

            # Khôi phục mẫu chia từng màn
            self.custom_screen_patterns.clear()
            raw_pats = data.get("custom_screen_patterns", {})
            if isinstance(raw_pats, dict):
                for dev_name, pair in raw_pats.items():
                    if dev_name == SPAN_MONITOR_TAG:
                        m_idx: Optional[int] = (
                            SPAN_MONITOR_ID
                            if len(self.monitors) >= 2
                            else self.monitors[0].index
                        )
                    else:
                        m = next(
                            (mm for mm in self.monitors if mm.device_name == dev_name),
                            None,
                        )
                        m_idx = m.index if m else None
                    if (
                        m_idx is not None
                        and isinstance(pair, (list, tuple))
                        and len(pair) == 2
                    ):
                        self.custom_screen_patterns[m_idx] = (
                            str(pair[0]),
                            str(pair[1]),
                        )

            # Khôi phục Khiên chỉ xem theo từng màn
            self.shielded_monitors.clear()
            raw_sh_devs = data.get("shielded_monitor_devices", [])
            if isinstance(raw_sh_devs, list):
                for dev_name in raw_sh_devs:
                    if dev_name == SPAN_MONITOR_TAG:
                        if len(self.monitors) >= 2:
                            self.shielded_monitors.add(SPAN_MONITOR_ID)
                        else:
                            self.shielded_monitors.add(self.monitors[0].index)
                    else:
                        m = next(
                            (mm for mm in self.monitors if mm.device_name == dev_name),
                            None,
                        )
                        if m:
                            self.shielded_monitors.add(m.index)
            self._sync_monitor_shield_checkboxes()

            saved_trees_raw = data.get("monitor_trees", {})
            saved_slots_raw = data.get("slots", [])
            if not isinstance(saved_trees_raw, dict):
                saved_trees_raw = {}
            if not isinstance(saved_slots_raw, list):
                saved_slots_raw = []
            self._last_session_trees_cache = saved_trees_raw
            self._last_session_slots_cache = saved_slots_raw

            # Loại bỏ các cửa sổ thuộc danh sách Di chuyển tự do ngay từ bước khôi phục
            open_visible = [
                w
                for w in self.all_windows
                if not w.is_minimized
                and not self._is_window_free_move(w.hwnd, w.process_name)
            ]

            if not saved_trees_raw and not saved_slots_raw:
                if not (bool(data.get("was_locked", False)) and self.auto_add_var.get()):
                    self._update_controls()
                    self.render_tree()
                    return
                if not open_visible:
                    self._update_controls()
                    self.render_tree()
                    self._schedule_boot_restore(data)
                    return

            all_saved_devs = list(saved_trees_raw.keys()) + [
                str(s.get("monitor_device", ""))
                for s in saved_slots_raw
                if isinstance(s, dict)
            ]
            dev_map = self._build_monitor_resolution_map(all_saved_devs)

            mon_trees_grouped: Dict[int, List[layout_engine.LayoutNode]] = {}
            for dev_name, tree_dict in saved_trees_raw.items():
                if not isinstance(tree_dict, dict):
                    continue
                m = dev_map.get(dev_name) or self._find_monitor_by_device(dev_name)
                try:
                    mon_trees_grouped.setdefault(m.index, []).append(
                        presets.deserialize_tree(tree_dict)
                    )
                except Exception as exc:
                    presets.log_error("restore_last_session deserialize_tree", exc)
            mon_trees: Dict[int, Optional[layout_engine.LayoutNode]] = {
                mid: layout_engine.merge_layout_trees(trees_list)
                for mid, trees_list in mon_trees_grouped.items()
                if trees_list
            }

            if not open_visible:
                self._update_controls()
                self.render_tree()
                if bool(data.get("was_locked", False)) and self.auto_add_var.get():
                    self._schedule_boot_restore(data)
                return

            used_hwnds: Set[int] = set()
            slot_to_win: Dict[int, win32_api.WindowInfo] = {}
            slot_to_mon: Dict[int, int] = {}
            saved_shielded: Set[int] = set()
            vacant_slots: List[Tuple[int, int, bool]] = []

            saved_slot_items = sorted(
                [s for s in saved_slots_raw if isinstance(s, dict)],
                key=lambda x: _safe_int(x.get("slot_index", 0), 0),
            )

            # Lượt 1: Khớp theo process_name + title
            for s_item in saved_slot_items:
                s_idx = _safe_int(s_item.get("slot_index", 0), 0)
                dev_name = str(s_item.get("monitor_device", ""))
                m = dev_map.get(dev_name) or self._find_monitor_by_device(dev_name)
                proc_l = str(s_item.get("process_name", "")).lower()
                title_s = str(s_item.get("title", ""))
                slot_to_mon[s_idx] = m.index
                if s_item.get("shielded"):
                    saved_shielded.add(s_idx)

                found = None
                if proc_l:
                    for w in open_visible:
                        if w.hwnd in used_hwnds:
                            continue
                        if w.process_name.lower() == proc_l and w.title == title_s:
                            found = w
                            break
                if found:
                    used_hwnds.add(found.hwnd)
                    slot_to_win[s_idx] = found

            # Lượt 2: Khớp theo process_name
            for s_item in saved_slot_items:
                s_idx = _safe_int(s_item.get("slot_index", 0), 0)
                if s_idx in slot_to_win:
                    continue
                proc_l = str(s_item.get("process_name", "")).lower()
                found = None
                for w in open_visible:
                    if w.hwnd in used_hwnds:
                        continue
                    if proc_l and w.process_name.lower() == proc_l:
                        found = w
                        break
                if found:
                    used_hwnds.add(found.hwnd)
                    slot_to_win[s_idx] = found
                else:
                    vacant_slots.append(
                        (s_idx, slot_to_mon.get(s_idx, self.monitors[0].index), bool(s_item.get("shielded")))
                    )

            extra_wins = [w for w in open_visible if w.hwnd not in used_hwnds]
            allow_extra = self.auto_add_var.get()

            # Chỉ lấp app mới vào ô trống / thêm ô mới khi người dùng bật 'Tự thêm ô'
            for v_idx, v_mid, v_shield in vacant_slots:
                if (
                    allow_extra
                    and extra_wins
                    and (v_idx in layout_engine.collect_tree_slots(mon_trees.get(v_mid)))
                ):
                    w = extra_wins.pop(0)
                    slot_to_win[v_idx] = w
                    slot_to_mon[v_idx] = v_mid
                    used_hwnds.add(w.hwnd)
                    if v_shield or v_mid in self.shielded_monitors:
                        saved_shielded.add(v_idx)
                else:
                    if v_mid in mon_trees:
                        mon_trees[v_mid] = layout_engine.remove_slot_from_tree(
                            mon_trees[v_mid], v_idx
                        )

            if allow_extra and extra_wins:
                max_id = max(
                    list(slot_to_win.keys())
                    + [
                        idx
                        for t in mon_trees.values()
                        if t is not None
                        for idx in layout_engine.collect_tree_slots(t)
                    ]
                    + [-1]
                )
                next_id = max_id + 1
                for w in extra_wins:
                    if self._is_span_mode():
                        dst_mid = SPAN_MONITOR_ID
                    elif self._is_multi_monitor_mode():
                        ext = win32_api.get_extended_frame_rect(w.hwnd)
                        dst_mon = self._find_monitor_for_rect(ext) if ext else self.monitors[0]
                        dst_mid = dst_mon.index
                    else:
                        dst_mid = self._get_target_monitor().index

                    slot_to_win[next_id] = w
                    slot_to_mon[next_id] = dst_mid
                    dst_mon_obj = self._get_monitor_by_index(dst_mid)
                    mon_trees[dst_mid] = layout_engine.insert_slot_preserving_layout(
                        mon_trees.get(dst_mid),
                        next_id,
                        dst_mon_obj.work_area,
                        gap=self._get_safe_gap(),
                    )
                    if dst_mid in self.shielded_monitors:
                        saved_shielded.add(next_id)
                    next_id += 1

            for mid in list(mon_trees.keys()):
                for leaf_idx in list(layout_engine.collect_tree_slots(mon_trees[mid])):
                    if leaf_idx not in slot_to_win:
                        mon_trees[mid] = layout_engine.remove_slot_from_tree(
                            mon_trees[mid], leaf_idx
                        )
                if mon_trees[mid] is None:
                    mon_trees.pop(mid, None)

            if not slot_to_win:
                self._update_controls()
                self.render_tree()
                if bool(data.get("was_locked", False)) and self.auto_add_var.get():
                    self._schedule_boot_restore(data)
                return

            self.selected_hwnds = []
            self.hwnd_monitor_map.clear()
            for s_idx in sorted(slot_to_win.keys()):
                w = slot_to_win[s_idx]
                self.selected_hwnds.append(w.hwnd)
                self.hwnd_monitor_map[w.hwnd] = slot_to_mon[s_idx]

            for s_idx in sorted(slot_to_win.keys()):
                mid = slot_to_mon[s_idx]
                if s_idx not in layout_engine.collect_tree_slots(mon_trees.get(mid)):
                    mon_obj = self._get_monitor_by_index(mid)
                    mon_trees[mid] = layout_engine.insert_slot_preserving_layout(
                        mon_trees.get(mid),
                        s_idx,
                        mon_obj.work_area,
                        gap=self._get_safe_gap(),
                    )
                if mid in self.shielded_monitors:
                    saved_shielded.add(s_idx)

            gap = self._get_safe_gap()
            rects_map, _ = self._compute_rects_from_monitor_trees(mon_trees, gap)
            slots: List[LockedSlot] = []
            for s_idx in sorted(slot_to_win.keys()):
                if s_idx not in rects_map:
                    continue
                w = slot_to_win[s_idx]
                slots.append(
                    LockedSlot(
                        slot_index=s_idx,
                        rect=rects_map[s_idx],
                        hwnd=w.hwnd,
                        process_name=w.process_name,
                        exe_path=w.exe_path,
                        title=w.title,
                    )
                )

            self.render_tree()
            self._update_controls()
            if slots:
                was_locked = bool(data.get("was_locked", False))
                self._apply_trees_and_lock(
                    monitor_trees=mon_trees,
                    gap=gap,
                    slots=slots,
                    lock=was_locked,
                    shielded=saved_shielded,
                    keep_monitor_shields=True,
                )
                self.status_var.set(
                    f"Đã khôi phục phiên cuối & tự chia {len(slots)} phần mềm đang mở."
                )
        except Exception as exc:
            presets.log_error("_restore_last_session_on_startup", exc)
            self.status_var.set("Không thể khôi phục phiên cuối (đã bỏ qua & ghi log).")
        finally:
            self._restoring_session = False

    # =========================================================================
    # TỰ ẨN BẢNG CHÍNH, THU XUỐNG KHAY & THOÁT
    # =========================================================================

    def _cancel_main_hover(self) -> None:
        if self._main_hover_job:
            try:
                self.root.after_cancel(self._main_hover_job)
            except Exception:
                pass
            self._main_hover_job = None
        self._main_outside_since = None

    def _schedule_main_hover(self) -> None:
        self._cancel_main_hover()
        self._main_hover_grace_until = time.monotonic() + 1.4
        self._main_hover_job = self.root.after(140, self._poll_main_hover)

    def _poll_main_hover(self) -> None:
        self._main_hover_job = None
        if (
            self._exiting
            or not self.lock_manager.active
            or not self.auto_hide_panel_var.get()
            or not self._is_main_window_visible()
        ):
            self._main_outside_since = None
            return

        try:
            if self.root.grab_current() is not None or self.edit_overlay is not None:
                self._main_outside_since = None
            else:
                cx, cy = win32_api.get_cursor_pos()
                wx = self.root.winfo_rootx() - 10
                wy = self.root.winfo_rooty() - 34
                wx2 = wx + self.root.winfo_width() + 20
                wy2 = self.root.winfo_rooty() + self.root.winfo_height() + 14
                inside = wx <= cx <= wx2 and wy <= cy <= wy2
                now = time.monotonic()
                if inside or now < self._main_hover_grace_until:
                    self._main_outside_since = None
                else:
                    if self._main_outside_since is None:
                        self._main_outside_since = now
                    elif (now - self._main_outside_since) >= 0.55:
                        self._hide_to_tray()
                        return
        except Exception:
            pass

        self._main_hover_job = self.root.after(140, self._poll_main_hover)

    def _hide_to_tray(self) -> None:
        self._cancel_main_hover()
        if self._web_ui is not None:
            self._web_ui.hide_window()
            return
        try:
            self.root.attributes("-topmost", False)
        except Exception:
            pass
        self.root.withdraw()

    def _show_main_window(self) -> None:
        if self._web_ui is not None:
            self.refresh_windows()
            self._web_ui.show_window()
            return
        self.root.deiconify()
        self.root.lift()
        self.root.update_idletasks()
        try:
            win32_api.set_dark_titlebar(self.root.winfo_id(), True)
            self.root.attributes("-topmost", self.lock_manager.active)
            if self.lock_manager.active:
                win32_api.raise_topmost(self.root.winfo_id())
        except Exception:
            pass
        self.root.focus_force()
        self.refresh_windows()
        if self.lock_manager.active and self.auto_hide_panel_var.get():
            self._schedule_main_hover()

    def _cancel_boot_restore(self) -> None:
        self._pending_boot_data = None
        job = getattr(self, "_boot_restore_job", None)
        if job:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
            self._boot_restore_job = None

    def _schedule_boot_restore(self, data: Dict[str, Any]) -> None:
        self._cancel_boot_restore()
        self._pending_boot_data = copy.deepcopy(data)
        self.status_var.set("Chờ phần mềm mở để tự chia & khóa...")
        try:
            self._boot_restore_job = self.root.after(1500, self._poll_boot_restore)
        except Exception:
            self._boot_restore_job = None

    def _poll_boot_restore(self) -> None:
        self._boot_restore_job = None
        data = self._pending_boot_data
        if (
            data is None
            or self._exiting
            or self.lock_manager.active
            or not self.auto_add_var.get()
        ):
            self._pending_boot_data = None
            return
        try:
            my_pid = os.getpid()
            live = win32_api.scan_open_windows(exclude_pid=my_pid)
            open_visible = [
                w
                for w in live
                if not w.is_minimized
                and not self._is_window_free_move(w.hwnd, w.process_name)
            ]
            if open_visible:
                self.all_windows = live
                self.window_map = {w.hwnd: w for w in live}
                self._pending_boot_data = None
                presets.log_info(
                    f"Boot restore triggered with {len(open_visible)} open windows."
                )
                self._restore_last_session_on_startup()
                self._sync_tray_state()
                return
        except Exception as exc:
            presets.log_error("_poll_boot_restore", exc)
        if not self._exiting and self._pending_boot_data is not None:
            try:
                self._boot_restore_job = self.root.after(1500, self._poll_boot_restore)
            except Exception:
                self._boot_restore_job = None

    def _quit_app(self) -> None:
        if self._exiting:
            return
        was_boot_waiting = self._pending_boot_data is not None
        self._save_last_session(was_locked=self.lock_manager.active or was_boot_waiting)
        self._cancel_boot_restore()
        self._exiting = True
        self._cancel_main_hover()
        self._stop_shield_poll()
        if self._display_change_job:
            try:
                self.root.after_cancel(self._display_change_job)
            except Exception:
                pass
            self._display_change_job = None
        self.unlock_all(silent=True)
        self.tray.stop()
        row_menu = getattr(self, "_row_context_menu", None)
        if row_menu is not None:
            try:
                row_menu.destroy()
            except Exception:
                pass
            self._row_context_menu = None
        win32_api.release_single_instance_mutex(self._instance_mutex)
        self._instance_mutex = None
        if self._web_ui is not None:
            try:
                self._web_ui.destroy_window()
            except Exception:
                pass
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass


def _global_excepthook(exc_type, exc_value, exc_tb) -> None:
    presets.log_error("Unhandled exception", exc_value)
    sys.__excepthook__(exc_type, exc_value, exc_tb)


def main() -> None:
    sys.excepthook = _global_excepthook
    if "--install-autostart" in sys.argv:
        if win32_api.is_running_as_admin():
            win32_api.set_autostart_windows(True, as_admin=True)
            presets.set_prefer_admin(True)
        else:
            win32_api.set_autostart_windows(True, as_admin=False)
        return
    if "--uninstall-autostart" in sys.argv:
        win32_api.set_autostart_windows(False)
        return

    win32_api.enable_dpi_awareness()
    mutex = win32_api.acquire_single_instance_mutex()
    if mutex is None:
        for _ in range(12):
            time.sleep(0.1)
            mutex = win32_api.acquire_single_instance_mutex()
            if mutex is not None:
                break
    if mutex is None:
        if win32_api.broadcast_show_existing_instance():
            return
        root_tmp = tk.Tk()
        root_tmp.withdraw()
        messagebox.showinfo(
            "ZoneLock đang chạy",
            "ZoneLock đã được mở sẵn dưới khay hệ thống (System Tray).",
        )
        root_tmp.destroy()
        return

    no_elevate = "--no-elevate" in sys.argv
    is_admin = win32_api.is_running_as_admin()
    prefer_admin_before = presets.get_prefer_admin()
    presets.log_info(
        f"Startup: admin={is_admin}, prefer_admin={prefer_admin_before}, theme={presets.get_ui_theme()}, argv={sys.argv}"
    )
    if is_admin:
        if prefer_admin_before is None:
            presets.set_prefer_admin(True)
        win32_api.sync_elevated_autostart_if_needed()
    elif not no_elevate:
        prefer_admin = prefer_admin_before
        if prefer_admin is None or prefer_admin is True:
            win32_api.release_single_instance_mutex(mutex)
            if win32_api.restart_as_admin(preserve_minimized=True):
                presets.log_info("Elevated restart requested via ShellExecuteW(runas).")
                return
            presets.log_error("restart_as_admin failed or was cancelled.")
            if prefer_admin is None:
                presets.set_prefer_admin(False)
            mutex = win32_api.acquire_single_instance_mutex()

    start_minimized = "--minimized" in sys.argv
    use_tk = "--tk" in sys.argv
    html_path = _find_resource(os.path.join("web_ui", "index.html"))
    if not use_tk and html_path and os.path.isfile(html_path):
        try:
            from ui_web_bridge import WebUIController

            ctrl = WebUIController(html_path=html_path, start_minimized=start_minimized)
            ctrl.run(
                lambda c: ZoneLockApp(
                    tk.Tk(),
                    start_minimized=True,
                    instance_mutex=mutex,
                    web_ui_controller=c,
                )
            )
            return
        except Exception as exc:
            presets.log_error("WebUI fallback to Tkinter", exc)

    root = tk.Tk()
    ZoneLockApp(root, start_minimized=start_minimized, instance_mutex=mutex)
    root.mainloop()


if __name__ == "__main__":
    main()
