import base64
import io
import json
import os
import threading
import tkinter as tk
from typing import Any, Callable, Dict, List, Optional, TypeVar

try:
    from PIL import Image

    HAS_PIL = True
except Exception:
    Image = None  # type: ignore[assignment]
    HAS_PIL = False

import presets
from version import APP_NAME, APP_VERSION
import win32_api

_T = TypeVar("_T")


class ZoneLockWebBridge:
    """Cầu nối JSON an toàn luồng giữa giao diện pywebview và ZoneLockApp (trên luồng Tk ẩn)."""

    def __init__(self, app: Any, controller: "WebUIController") -> None:
        self._app = app
        self._controller = controller
        self._icon_b64_cache: Dict[str, str] = {}
        self._app_icon_url: str = self._load_app_icon_data_url()
        self._author_logo_dark_url: str = self._load_asset_data_url(
            os.path.join("assets", "logo_clv_dark.png"), max_size=144
        )
        self._author_logo_light_url: str = self._load_asset_data_url(
            os.path.join("assets", "logo_clv.png"), max_size=144
        )

    def _load_asset_data_url(self, rel_path: str, max_size: int = 128) -> str:
        finder = getattr(self._app, "_find_resource_path", None)
        src = finder(rel_path) if callable(finder) else None
        if not src or not os.path.isfile(src):
            return ""
        try:
            if HAS_PIL and Image is not None:
                im = Image.open(src).convert("RGBA")
                im.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, format="PNG")
                return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        except Exception:
            pass
        return ""

    def _load_app_icon_data_url(self) -> str:
        icon_src = getattr(self._app, "icon_png_path", None) or getattr(
            self._app, "icon_path", None
        )
        if not icon_src or not os.path.isfile(icon_src):
            return ""
        try:
            if HAS_PIL and Image is not None:
                im = Image.open(icon_src).convert("RGBA").resize(
                    (56, 56), Image.Resampling.LANCZOS
                )
                buf = io.BytesIO()
                im.save(buf, format="PNG")
                return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        except Exception:
            pass
        return ""

    def _get_exe_icon_url(self, hwnd: int, exe_path: str) -> str:
        if not HAS_PIL or Image is None:
            return ""
        key = (exe_path or f"hwnd:{hwnd}").lower()
        if key in self._icon_b64_cache:
            return self._icon_b64_cache[key]
        try:
            res = win32_api.extract_app_icon_rgba(hwnd, exe_path, size=24)
            if res is not None:
                iw, ih, raw = res
                pil_im = Image.frombytes("RGBA", (iw, ih), raw)
                buf = io.BytesIO()
                pil_im.save(buf, format="PNG")
                url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
                self._icon_b64_cache[key] = url
                return url
        except Exception:
            pass
        self._icon_b64_cache[key] = ""
        return ""

    def _call_tk(self, fn: Callable[[], _T], timeout: float = 5.0) -> Optional[_T]:
        return self._controller.run_on_tk(fn, timeout=timeout)

    def build_state(self) -> Dict[str, Any]:
        """Tạo snapshot JSON đầy đủ trạng thái ứng dụng (PHẢI gọi trên luồng Tk)."""
        app = self._app
        keyword = app.search_var.get().strip().lower()
        selected_set = set(app.selected_hwnds)
        slot_pos_map = {h: idx + 1 for idx, h in enumerate(app.selected_hwnds)}
        locked_hwnds = app.lock_manager.get_locked_hwnds() if app.lock_manager.active else set()
        default_mid = (
            -1
            if app._is_span_mode()
            else (app._get_target_monitor().index if app.monitors else 1)
        )
        # Span monitor id in main.py is 0
        if app._is_span_mode():
            default_mid = 0

        ordered = [app.window_map[h] for h in app.selected_hwnds if h in app.window_map]
        unselected = [w for w in app.all_windows if w.hwnd not in selected_set]

        total_all = 0
        total_sel = 0
        total_free = 0
        win_items: List[Dict[str, Any]] = []
        for win in ordered + unselected:
            if keyword and (
                keyword not in win.process_name.lower()
                and keyword not in win.title.lower()
            ):
                continue
            is_sel = win.hwnd in selected_set
            is_free_win = win.hwnd in app.free_move_hwnds
            is_free_proc = app._is_process_free_move(win.process_name)
            is_free = is_free_win or is_free_proc
            total_all += 1
            if is_sel:
                total_sel += 1
            if is_free:
                total_free += 1

            if app.table_filter_mode == "selected" and not is_sel:
                continue
            if app.table_filter_mode == "free" and not is_free:
                continue

            mid = app.hwnd_monitor_map.get(win.hwnd, default_mid) if is_sel else default_mid
            mon_label = ""
            if is_sel:
                mon_label = "Span" if mid == 0 else f"Màn {mid}"

            win_items.append(
                {
                    "hwnd": win.hwnd,
                    "process_name": win.process_name,
                    "title": win.title,
                    "icon_url": self._get_exe_icon_url(win.hwnd, win.exe_path),
                    "is_selected": is_sel,
                    "is_free": is_free,
                    "is_free_win": is_free_win,
                    "is_free_proc": is_free_proc,
                    "is_locked": win.hwnd in locked_hwnds,
                    "is_minimized": win.is_minimized,
                    "slot_label": f"#{slot_pos_map[win.hwnd]}" if is_sel else "",
                    "monitor_label": mon_label,
                }
            )

        locked_slot_count = (
            sum(
                1
                for s in app.lock_manager.slots.values()
                if s.state in ("ACTIVE", "MAXIMIZED")
            )
            if app.lock_manager.active
            else 0
        )

        # Shield monitor items
        shield_monitors: List[Dict[str, Any]] = []
        span_active = (
            (app.lock_manager.active and app._active_span_mode)
            or (not app.lock_manager.active and app._is_span_mode())
        )
        if span_active and len(app.monitors) >= 2:
            shield_monitors.append(
                {"id": 0, "label": "Khiên Span", "enabled": 0 in app.shielded_monitors}
            )
        else:
            for m in app.monitors:
                shield_monitors.append(
                    {
                        "id": m.index,
                        "label": f"Khiên Màn {m.index}",
                        "enabled": m.index in app.shielded_monitors,
                    }
                )

        is_multi = app._is_multi_monitor_mode()
        mon_opts = list(app.monitor_combo["values"]) if hasattr(app, "monitor_combo") else []
        preset_opts = list(app.preset_combo["values"]) if hasattr(app, "preset_combo") else []
        scr_targets = (
            list(app.screen_target_combo["values"])
            if hasattr(app, "screen_target_combo")
            else []
        )
        saved_names = [p.name for p in app.saved_presets]
        can_apply = len(app.selected_hwnds) > 0 if is_multi else bool(preset_opts)
        can_edit = (can_apply or app.lock_manager.active) and not (
            app.lock_manager.active and app.layout_frozen_var.get()
        )

        return {
            "app_name": APP_NAME,
            "app_version": APP_VERSION,
            "app_icon_url": self._app_icon_url,
            "author_logo_dark_url": self._author_logo_dark_url,
            "author_logo_light_url": self._author_logo_light_url,
            "theme": getattr(app, "ui_theme", presets.get_ui_theme()),
            "is_admin": win32_api.is_running_as_admin(),
            "locked": app.lock_manager.active,
            "locked_slot_count": locked_slot_count,
            "status_text": app.status_var.get(),
            "filter_mode": app.table_filter_mode,
            "search": app.search_var.get(),
            "counts": {"all": total_all, "selected": total_sel, "free": total_free},
            "free_count": len(app.free_move_processes) + len(app.free_move_hwnds),
            "windows": win_items,
            "is_multi_mode": is_multi,
            "monitor_options": mon_opts,
            "monitor_var": app.monitor_var.get(),
            "preset_options": preset_opts,
            "preset_var": app.preset_var.get(),
            "gap": app.gap_var.get(),
            "screen_targets": scr_targets,
            "screen_target_var": app.screen_target_var.get(),
            "screen_orient_var": app.screen_orient_var.get(),
            "screen_pattern_var": app.screen_pattern_var.get(),
            "saved_presets": saved_names,
            "saved_preset_var": app.saved_preset_var.get(),
            "shield_monitors": shield_monitors,
            "options": {
                "layout_frozen": app.layout_frozen_var.get(),
                "auto_add": app.auto_add_var.get(),
                "show_floating_pill": app.show_floating_pill_var.get(),
                "auto_minimize": app.auto_minimize_var.get(),
                "auto_hide_panel": app.auto_hide_panel_var.get(),
                "autostart": app.autostart_var.get(),
                "prefer_admin": app.prefer_admin_var.get(),
            },
            "can_apply": can_apply,
            "can_edit": can_edit,
        }

    # --- API gọi trực tiếp từ JS ---
    def get_state(self) -> Dict[str, Any]:
        return self._call_tk(self.build_state) or {}

    def set_filter(self, mode: str) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app._set_table_filter(mode)
            return self.build_state()

        return self._call_tk(_do) or {}

    def set_search(self, query: str) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.search_var.set(query)
            return self.build_state()

        return self._call_tk(_do) or {}

    def toggle_hwnd(self, hwnd: int) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app._toggle_hwnd(hwnd)
            return self.build_state()

        return self._call_tk(_do) or {}

    def toggle_free_hwnd(self, hwnd: int) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.toggle_free_move_window(hwnd)
            return self.build_state()

        return self._call_tk(_do) or {}

    def toggle_free_process(self, proc_name: str) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.toggle_free_move_process(proc_name)
            return self.build_state()

        return self._call_tk(_do) or {}

    def select_all(self) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.select_all_visible()
            return self.build_state()

        return self._call_tk(_do) or {}

    def clear_selection(self) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.clear_selection()
            return self.build_state()

        return self._call_tk(_do) or {}

    def clear_free_all(self) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.clear_all_free_move_processes()
            return self.build_state()

        return self._call_tk(_do) or {}

    def _focus_hwnd_in_tree(self, hwnd: Optional[int]) -> None:
        if hwnd is None:
            return
        iid = str(hwnd)
        try:
            if self._app.tree.exists(iid):
                self._app.tree.focus(iid)
                self._app.tree.selection_set(iid)
        except Exception:
            pass

    def move_slot(self, delta: int, hwnd: Optional[int] = None) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._focus_hwnd_in_tree(hwnd)
            self._app.move_slot(delta)
            return self.build_state()

        return self._call_tk(_do) or {}

    def cycle_monitor(self, hwnd: Optional[int] = None) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            if hwnd is not None:
                self._app._cycle_window_monitor(hwnd)
            else:
                self._app._cycle_focused_window_monitor()
            return self.build_state()

        return self._call_tk(_do) or {}

    def refresh(self) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.refresh_all()
            return self.build_state()

        return self._call_tk(_do) or {}

    def set_monitor_mode(self, val: str) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.monitor_var.set(val)
            self._app._on_monitor_mode_changed()
            return self.build_state()

        return self._call_tk(_do) or {}

    def set_preset(self, val: str) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.preset_var.set(val)
            self._app._on_preset_combo_selected()
            return self.build_state()

        return self._call_tk(_do) or {}

    def set_gap(self, val: Any) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            try:
                num = int(float(val))
            except (TypeError, ValueError):
                num = 0
            clamped = max(0, min(32, num))
            self._app.gap_var.set(f"{clamped}")
            self._app._save_last_session()
            return self.build_state()

        return self._call_tk(_do) or {}

    def set_screen_target(self, val: str) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.screen_target_var.set(val)
            self._app._refresh_screen_pattern_suggestions()
            return self.build_state()

        return self._call_tk(_do) or {}

    def apply_custom_pattern(
        self, target: str, orient: str, pattern: str
    ) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.screen_target_var.set(target)
            self._app.screen_orient_var.set(orient)
            self._app.screen_pattern_var.set(pattern)
            self._app.apply_custom_screen_pattern()
            return self.build_state()

        return self._call_tk(_do) or {}

    def load_preset(self, name: str) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            if name:
                self._app.saved_preset_var.set(name)
                self._app.load_and_lock_preset()
            return self.build_state()

        return self._call_tk(_do, timeout=10.0) or {}

    def save_preset(self, name: str) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            clean = name.strip()
            if clean:
                self._app.save_current_preset(preset_name_override=clean)
            return self.build_state()

        return self._call_tk(_do) or {}

    def delete_preset(self, name: str, skip_confirm: bool = True) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            if name:
                self._app.saved_preset_var.set(name)
                self._app.delete_selected_preset(skip_confirm=skip_confirm)
            return self.build_state()

        return self._call_tk(_do) or {}

    def toggle_monitor_shield(self, mid: int) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app._toggle_monitor_shield(mid)
            return self.build_state()

        return self._call_tk(_do) or {}

    def set_option(self, key: str, value: bool) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            app = self._app
            if key == "layout_frozen":
                app.layout_frozen_var.set(value)
                app._on_freeze_checkbox_toggled()
            elif key == "auto_add":
                app.auto_add_var.set(value)
                app._on_auto_add_checkbox_toggled()
            elif key == "show_floating_pill":
                app.show_floating_pill_var.set(value)
                app._on_floating_pill_checkbox_toggled()
            elif key == "auto_minimize":
                app.auto_minimize_var.set(value)
                app._save_last_session()
            elif key == "auto_hide_panel":
                app.auto_hide_panel_var.set(value)
                app._on_auto_hide_toggled()
            elif key == "autostart":
                app.autostart_var.set(value)
                app._toggle_autostart()
            elif key == "prefer_admin":
                app.prefer_admin_var.set(value)
                app._toggle_prefer_admin()
            return self.build_state()

        return self._call_tk(_do) or {}

    def apply_tiling(self, lock: bool) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.apply_tiling(lock=lock)
            return self.build_state()

        return self._call_tk(_do, timeout=10.0) or {}

    def unlock_all(self) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.unlock_all()
            return self.build_state()

        return self._call_tk(_do) or {}

    def open_divider_editor(self) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            self._app.open_divider_editor()
            return self.build_state()

        return self._call_tk(_do) or {}

    def hide_to_tray(self) -> bool:
        self._controller.hide_window()
        return True

    def elevate_admin(self) -> bool:
        self._call_tk(self._app._elevate_admin)
        return True

    def open_author_zalo(self) -> bool:
        self._call_tk(self._app._open_author_zalo)
        return True

    def set_theme(self, theme: str) -> Dict[str, Any]:
        def _do() -> Dict[str, Any]:
            if theme in ("light", "dark"):
                if hasattr(self._app, "set_ui_theme"):
                    self._app.set_ui_theme(theme)
                else:
                    presets.set_ui_theme(theme)
                    if hasattr(self._app, "tray") and self._app.tray is not None:
                        self._app.tray.set_theme(theme)
            return self.build_state()

        return self._call_tk(_do) or {}


class WebUIController:
    """Quản lý cửa sổ pywebview (luồng chính STA) kết nối an toàn với luồng Tk ẩn."""

    def __init__(self, html_path: str, start_minimized: bool = False) -> None:
        self.html_path = html_path
        self.start_minimized = start_minimized
        self._tk_root: Optional[tk.Tk] = None
        self._app: Any = None
        self._window: Any = None
        self._bridge: Optional[ZoneLockWebBridge] = None
        self._closing = False
        self._in_api_call = threading.local()
        self._push_lock = threading.Lock()
        self._push_pending_payload: Optional[str] = None
        self._push_worker_running = False

    def run_on_tk(self, fn: Callable[[], _T], timeout: float = 5.0) -> Optional[_T]:
        root = self._tk_root
        if root is None:
            return None
        done = threading.Event()
        holder: Dict[str, Any] = {}

        def _exec() -> None:
            self._in_api_call.active = True
            try:
                holder["val"] = fn()
            except Exception as exc:
                presets.log_error("WebUIController.run_on_tk", exc)
                holder["err"] = exc
            finally:
                self._in_api_call.active = False
                done.set()

        try:
            root.after(0, _exec)
        except Exception:
            return None
        if not done.wait(timeout):
            return None
        return holder.get("val")

    def _drain_push_worker(self) -> None:
        while not self._closing:
            with self._push_lock:
                payload = self._push_pending_payload
                self._push_pending_payload = None
                if payload is None:
                    self._push_worker_running = False
                    return
            win = self._window
            if win is None or self._closing:
                with self._push_lock:
                    self._push_worker_running = False
                return
            try:
                win.evaluate_js(
                    f"window.__zlApplyState && window.__zlApplyState({payload});"
                )
            except Exception:
                pass

    def push_state(self, force: bool = False) -> None:
        win = self._window
        bridge = self._bridge
        if win is None or bridge is None or self._closing:
            return
        # Các lời gọi js_api đã trả về state mới trực tiếp cho JS -> bỏ qua đẩy lặp
        if not force and getattr(self._in_api_call, "active", False):
            return
        try:
            payload = json.dumps(bridge.build_state(), ensure_ascii=False)
        except Exception:
            return
        with self._push_lock:
            self._push_pending_payload = payload
            if not self._push_worker_running:
                self._push_worker_running = True
                threading.Thread(
                    target=self._drain_push_worker,
                    name="ZoneLockWebPush",
                    daemon=True,
                ).start()

    def show_window(self) -> None:
        win = self._window
        if win is None or self._closing:
            return
        try:
            win.show()
            win.restore()
        except Exception:
            pass
        self.push_state(force=True)

    def hide_window(self) -> None:
        win = self._window
        if win is None or self._closing:
            return
        try:
            win.hide()
        except Exception:
            pass

    def destroy_window(self) -> None:
        self._closing = True
        with self._push_lock:
            self._push_pending_payload = None
        win = self._window
        if win is None:
            return
        try:
            win.destroy()
        except Exception:
            pass

    def run(self, tk_factory: Callable[["WebUIController"], Any]) -> None:
        import webview

        ready = threading.Event()

        def _tk_thread() -> None:
            app = tk_factory(self)
            self._app = app
            self._tk_root = app.root
            ready.set()
            app.root.mainloop()
            self.destroy_window()

        t = threading.Thread(target=_tk_thread, name="ZoneLockTkHost", daemon=True)
        t.start()
        if not ready.wait(timeout=10.0) or self._app is None:
            raise RuntimeError("Không thể khởi tạo luồng Tkinter nền cho ZoneLock.")

        initial_theme = presets.get_ui_theme()
        bg_hex = "#14161B" if initial_theme == "dark" else "#F2F4F8"

        self._bridge = ZoneLockWebBridge(self._app, self)
        win = webview.create_window(
            title=f"{APP_NAME} v{APP_VERSION}",
            url=self.html_path,
            width=1140,
            height=720,
            min_size=(960, 640),
            frameless=True,
            transparent=True,
            background_color=bg_hex,
            easy_drag=False,
            hidden=self.start_minimized,
            js_api=self._bridge,
        )
        if win is None:
            raise RuntimeError("Không thể tạo cửa sổ pywebview.")

        def _on_loaded() -> None:
            try:
                cur_theme = presets.get_ui_theme()
                win.evaluate_js(
                    f"document.body && document.body.setAttribute('data-theme', '{cur_theme}');"
                )
            except Exception:
                pass
            self.push_state(force=True)

        def _on_closing() -> bool:
            if self._closing:
                return True
            self.hide_window()
            return False

        win.events.loaded += _on_loaded
        win.events.closing += _on_closing
        self._window = win
        webview.start(gui="edgechromium")
        if self._app is not None and not self._app._exiting:
            self.run_on_tk(self._app._quit_app, timeout=3.0)
        t.join(timeout=2.0)
