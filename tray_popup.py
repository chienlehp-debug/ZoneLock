import os
import tkinter as tk
from typing import Any, Callable, Dict, List, Optional, Tuple

from version import APP_NAME, APP_VERSION
import win32_api

_PALETTES: Dict[str, Dict[str, str]] = {
    "light": {
        "bg": "#FFFFFF",
        "header_bg": "#F5F5F7",
        "header_locked_bg": "#A81426",
        "header_locked_fg": "#FFFFFF",
        "fg": "#141517",
        "fg_sub": "#5A5D64",
        "fg_disabled": "#A3A6AE",
        "border": "#DCDDE2",
        "sep": "#EAEBEF",
        "hover_bg": "#FBECEF",
        "hover_fg": "#8F1020",
        "danger_hover_bg": "#A81426",
        "danger_hover_fg": "#FFFFFF",
        "accent": "#A81426",
        "dot_idle": "#9CA3AF",
        "dot_locked": "#FFFFFF",
    },
    "dark": {
        "bg": "#18181C",
        "header_bg": "#212126",
        "header_locked_bg": "#A81426",
        "header_locked_fg": "#FFFFFF",
        "fg": "#F4F4F5",
        "fg_sub": "#9E9EA7",
        "fg_disabled": "#5A5A63",
        "border": "#313139",
        "sep": "#2A2A31",
        "hover_bg": "#2E181D",
        "hover_fg": "#FECDD3",
        "danger_hover_bg": "#B91C2E",
        "danger_hover_fg": "#FFFFFF",
        "accent": "#F43F5E",
        "dot_idle": "#6B7280",
        "dot_locked": "#FFFFFF",
    },
}


class TrayPopupMenu:
    """Menu chuột phải hiện đại cho System Tray, đồng bộ tông Crimson Red (Light/Dark) nền đặc."""

    MENU_MIN_WIDTH = 278
    SUB_MIN_WIDTH = 248

    def __init__(
        self,
        root: tk.Tk,
        theme: str = "light",
    ) -> None:
        self.root = root
        self.theme = theme if theme in _PALETTES else "light"
        self._win: Optional[tk.Toplevel] = None
        self._sub_win: Optional[tk.Toplevel] = None
        self._sub_sub_win: Optional[tk.Toplevel] = None
        self._watch_job: Optional[str] = None
        self._open_grace_until = 0.0
        self._sub_hide_job: Optional[str] = None

    def set_theme(self, theme: str) -> None:
        if theme in _PALETTES:
            self.theme = theme

    def close(self) -> None:
        if self._watch_job:
            try:
                self.root.after_cancel(self._watch_job)
            except Exception:
                pass
            self._watch_job = None
        if self._sub_hide_job:
            try:
                self.root.after_cancel(self._sub_hide_job)
            except Exception:
                pass
            self._sub_hide_job = None
        self._close_sub(level=1)
        if self._win is not None:
            try:
                self._win.destroy()
            except Exception:
                pass
            self._win = None

    def _close_sub(self, level: int = 1) -> None:
        if level <= 2 and self._sub_sub_win is not None:
            try:
                self._sub_sub_win.destroy()
            except Exception:
                pass
            self._sub_sub_win = None
        if level <= 1 and self._sub_win is not None:
            try:
                self._sub_win.destroy()
            except Exception:
                pass
            self._sub_win = None

    def _cancel_sub_hide(self) -> None:
        if self._sub_hide_job:
            try:
                self.root.after_cancel(self._sub_hide_job)
            except Exception:
                pass
            self._sub_hide_job = None

    def _schedule_sub_hide(self) -> None:
        self._cancel_sub_hide()
        try:
            self._sub_hide_job = self.root.after(220, self._maybe_hide_sub)
        except Exception:
            pass

    def _point_in_win(self, win: Optional[tk.Toplevel], cx: int, cy: int) -> bool:
        if win is None:
            return False
        try:
            wx = win.winfo_rootx()
            wy = win.winfo_rooty()
            ww = win.winfo_width()
            wh = win.winfo_height()
            return wx <= cx <= (wx + ww) and wy <= cy <= (wy + wh)
        except Exception:
            return False

    def _maybe_hide_sub(self) -> None:
        self._sub_hide_job = None
        try:
            cx, cy = win32_api.get_cursor_pos()
            if self._point_in_win(self._sub_sub_win, cx, cy):
                return
            if self._point_in_win(self._sub_win, cx, cy):
                self._close_sub(level=2)
                return
            self._close_sub(level=1)
        except Exception:
            pass

    def _clamp_pos(self, x: int, y: int, w: int, h: int, prefer_above: bool = True) -> Tuple[int, int]:
        try:
            mons = win32_api.enumerate_monitors()
        except Exception:
            mons = []
        target_wa = None
        for m in mons:
            if m.full_rect.left <= x <= m.full_rect.right and m.full_rect.top <= y <= m.full_rect.bottom:
                target_wa = m.work_area
                break
        if target_wa is None and mons:
            target_wa = mons[0].work_area
        if target_wa is None:
            return max(0, x), max(0, y - h if prefer_above else y)
        px = min(max(target_wa.left + 6, x - w + 18), max(target_wa.left + 6, target_wa.right - w - 6))
        if prefer_above:
            py = y - h - 6
            if py < target_wa.top + 6:
                py = min(y + 6, target_wa.bottom - h - 6)
        else:
            py = y
            if py + h > target_wa.bottom - 6:
                py = max(target_wa.top + 6, target_wa.bottom - h - 6)
        return px, max(target_wa.top + 6, py)

    def _add_separator(self, parent: tk.Frame, pal: Dict[str, str]) -> None:
        tk.Frame(parent, bg=pal["sep"], height=1).pack(fill=tk.X, padx=8, pady=4)

    def _add_item(
        self,
        parent: tk.Frame,
        pal: Dict[str, str],
        label: str,
        command: Optional[Callable[[], None]] = None,
        shortcut: str = "",
        checked: Optional[bool] = None,
        enabled: bool = True,
        bold: bool = False,
        danger: bool = False,
        arrow: bool = False,
        on_hover: Optional[Callable[[tk.Widget], None]] = None,
    ) -> tk.Frame:
        row = tk.Frame(parent, bg=pal["bg"], padx=10, pady=6, cursor="hand2" if enabled else "arrow")
        row.pack(fill=tk.X, padx=4, pady=0)

        mark_txt = ""
        mark_fg = pal["accent"]
        if checked is not None:
            mark_txt = "✓" if checked else ""
        mark_lbl = tk.Label(
            row,
            text=mark_txt,
            bg=pal["bg"],
            fg=mark_fg,
            font=("Segoe UI", 9, "bold"),
            width=2,
            anchor=tk.W,
        )
        mark_lbl.pack(side=tk.LEFT)

        txt_fg = pal["fg"] if enabled else pal["fg_disabled"]
        txt_lbl = tk.Label(
            row,
            text=label,
            bg=pal["bg"],
            fg=txt_fg,
            font=("Segoe UI", 9, "bold" if bold else "normal"),
            anchor=tk.W,
        )
        txt_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)

        right_txt = "▸" if arrow else shortcut
        right_lbl = tk.Label(
            row,
            text=right_txt,
            bg=pal["bg"],
            fg=pal["fg_sub"] if enabled else pal["fg_disabled"],
            font=("Consolas", 8) if (shortcut and not arrow) else ("Segoe UI", 9),
            anchor=tk.E,
        )
        if right_txt:
            right_lbl.pack(side=tk.RIGHT, padx=(10, 0))

        widgets: List[tk.Misc] = [row, mark_lbl, txt_lbl, right_lbl]

        def _set_hover(on: bool) -> None:
            if not enabled:
                return
            if on:
                bg = pal["danger_hover_bg"] if danger else pal["hover_bg"]
                fg = pal["danger_hover_fg"] if danger else pal["hover_fg"]
                r_fg = fg if danger else pal["fg_sub"]
            else:
                bg = pal["bg"]
                fg = txt_fg
                r_fg = pal["fg_sub"]
            row.configure(bg=bg)
            mark_lbl.configure(bg=bg, fg=fg if (on and danger) else pal["accent"])
            txt_lbl.configure(bg=bg, fg=fg)
            right_lbl.configure(bg=bg, fg=r_fg)

        def _on_enter(_e: tk.Event) -> None:
            _set_hover(True)
            if on_hover is not None:
                self._cancel_sub_hide()
                on_hover(row)
            else:
                self._schedule_sub_hide()

        def _on_leave(_e: tk.Event) -> None:
            _set_hover(False)

        def _on_click(_e: tk.Event) -> None:
            if not enabled:
                return
            if on_hover is not None:
                self._cancel_sub_hide()
                on_hover(row)
                return
            self.close()
            if command is not None:
                command()

        for w in widgets:
            w.bind("<Enter>", _on_enter)
            w.bind("<Leave>", _on_leave)
            w.bind("<Button-1>", _on_click)
        return row

    def _open_submenu(
        self,
        anchor_widget: tk.Widget,
        items: List[Dict[str, Any]],
        level: int = 1,
    ) -> None:
        self._close_sub(level=level)
        pal = _PALETTES[self.theme]
        sub = tk.Toplevel(self.root)
        sub.overrideredirect(True)
        sub.attributes("-topmost", True)
        sub.configure(bg=pal["border"])
        body = tk.Frame(sub, bg=pal["bg"], pady=4)
        body.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)

        if level == 1:
            self._sub_win = sub
        else:
            self._sub_sub_win = sub

        for it in items:
            kind = it.get("type", "item")
            if kind == "sep":
                self._add_separator(body, pal)
            elif kind == "submenu":
                sub_items = it["items"]
                self._add_item(
                    body,
                    pal,
                    label=it["label"],
                    arrow=True,
                    on_hover=lambda w, si=sub_items: self._open_submenu(w, si, level=2),
                )
            else:
                self._add_item(
                    body,
                    pal,
                    label=it["label"],
                    command=it.get("command"),
                    checked=it.get("checked"),
                    enabled=it.get("enabled", True),
                    danger=it.get("danger", False),
                )

        sub.update_idletasks()
        sw = max(self.SUB_MIN_WIDTH, sub.winfo_reqwidth())
        sh = sub.winfo_reqheight()
        aw_x = anchor_widget.winfo_rootx()
        aw_y = anchor_widget.winfo_rooty()
        aw_w = anchor_widget.winfo_width()

        # Ưu tiên mở sang trái nếu gần cạnh phải màn hình (vị trí khay hệ thống thường ở góc dưới phải)
        sx = aw_x - sw - 2
        if sx < 8:
            sx = aw_x + aw_w + 2
        try:
            mons = win32_api.enumerate_monitors()
        except Exception:
            mons = []
        target_wa = mons[0].work_area if mons else None
        for m in mons:
            if m.full_rect.left <= aw_x <= m.full_rect.right and m.full_rect.top <= aw_y <= m.full_rect.bottom:
                target_wa = m.work_area
                break
        sy = aw_y - 4
        if target_wa is not None:
            if sx < target_wa.left + 6:
                sx = aw_x + aw_w + 2
            if sx + sw > target_wa.right - 6:
                sx = max(target_wa.left + 6, target_wa.right - sw - 6)
            if sy + sh > target_wa.bottom - 6:
                sy = max(target_wa.top + 6, target_wa.bottom - sh - 6)
        sub.geometry(f"{sw}x{sh}+{sx}+{sy}")
        sub.bind("<Enter>", lambda _e: self._cancel_sub_hide())
        win32_api.raise_topmost(sub.winfo_id())

    def show(
        self,
        x: int,
        y: int,
        state: Any,
        dispatch: Callable[[str, Any], None],
        win_entries: List[Tuple[int, str, bool]],
        proc_entries: List[Tuple[str, str, bool]],
    ) -> None:
        self.close()
        pal = _PALETTES[self.theme]

        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=pal["border"])
        self._win = win

        container = tk.Frame(win, bg=pal["bg"])
        container.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)

        # Header banner (Crimson khi đang khóa, xám sạch khi rảnh)
        hdr_bg = pal["header_locked_bg"] if state.is_locked else pal["header_bg"]
        hdr_fg = pal["header_locked_fg"] if state.is_locked else pal["fg"]
        dot_fg = pal["dot_locked"] if state.is_locked else pal["dot_idle"]
        hdr = tk.Frame(container, bg=hdr_bg, padx=12, pady=9)
        hdr.pack(fill=tk.X)

        tk.Label(hdr, text="●", bg=hdr_bg, fg=dot_fg, font=("Segoe UI", 8)).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        tk.Label(
            hdr,
            text=f"{APP_NAME} v{APP_VERSION}",
            bg=hdr_bg,
            fg=hdr_fg,
            font=("Segoe UI", 9, "bold"),
        ).pack(side=tk.LEFT)
        status_pill_txt = (
            f"Đang khóa {state.active_slot_count} ô"
            if state.is_locked
            else "Chưa khóa"
        )
        tk.Label(
            hdr,
            text=status_pill_txt,
            bg=hdr_bg,
            fg=hdr_fg if state.is_locked else pal["fg_sub"],
            font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT)

        body = tk.Frame(container, bg=pal["bg"], pady=5)
        body.pack(fill=tk.BOTH, expand=True)

        # 1. Hành động chính
        self._add_item(
            body, pal, "Mở bảng điều khiển", lambda: dispatch("SHOW", None), bold=True
        )
        if not state.is_locked:
            self._add_item(
                body,
                pal,
                "Chia & Khóa ngay",
                lambda: dispatch("QUICK_LOCK", None),
                enabled=state.has_selection,
            )
        self._add_item(
            body,
            pal,
            "Sửa vách ngăn & Đổi chỗ",
            lambda: dispatch("EDIT", None),
            enabled=(state.is_locked and not state.layout_frozen),
        )
        self._add_item(
            body,
            pal,
            "Mở khóa toàn bộ",
            lambda: dispatch("UNLOCK", None),
            shortcut="Ctrl+Alt+Shift+R",
            enabled=state.is_locked,
        )

        self._add_separator(body, pal)

        # 2. Checkmark toggles
        self._add_item(
            body,
            pal,
            "Khóa bố cục (chống co kéo)",
            lambda: dispatch("TOGGLE_FREEZE", None),
            checked=state.layout_frozen,
        )
        self._add_item(
            body,
            pal,
            "Tự thêm ô khi mở app mới",
            lambda: dispatch("TOGGLE_AUTO_ADD", None),
            checked=state.auto_add_enabled,
        )
        self._add_item(
            body,
            pal,
            "Hiện thanh điều khiển nổi",
            lambda: dispatch("TOGGLE_PILL", None),
            checked=state.show_floating_pill,
        )

        self._add_separator(body, pal)

        # 3. Submenu: Khiên chỉ xem
        shield_items: List[Dict[str, Any]] = []
        has_any_shield = False
        for item in state.monitor_shields:
            has_any_shield = has_any_shield or item.checked
            shield_items.append(
                {
                    "label": f"Cả {item.label}",
                    "checked": item.checked,
                    "command": lambda mid=item.mid: dispatch("TOGGLE_MON_SHIELD", mid),
                }
            )
        if state.monitor_shields and state.slot_shields:
            shield_items.append({"type": "sep"})
        for s_item in state.slot_shields:
            has_any_shield = has_any_shield or s_item.checked
            shield_items.append(
                {
                    "label": f"Ô #{s_item.slot_index + 1} — {s_item.label}",
                    "checked": s_item.checked,
                    "command": lambda idx=s_item.slot_index: dispatch("TOGGLE_SLOT_SHIELD", idx),
                }
            )
        if shield_items:
            shield_items.append({"type": "sep"})
            shield_items.append(
                {
                    "label": "Tắt tất cả Khiên chỉ xem",
                    "enabled": has_any_shield,
                    "command": lambda: dispatch("CLEAR_SHIELDS", None),
                }
            )
        else:
            shield_items.append({"label": "Chưa có ô nào đang khóa", "enabled": False})

        self._add_item(
            body,
            pal,
            "Khiên chỉ xem",
            arrow=True,
            on_hover=lambda w: self._open_submenu(w, shield_items, level=1),
        )

        # 4. Submenu: Di chuyển tự do
        free_items: List[Dict[str, Any]] = []
        if win_entries:
            for whwnd, wlabel, is_free in win_entries:
                free_items.append(
                    {
                        "label": wlabel,
                        "checked": is_free,
                        "command": lambda h=whwnd: dispatch("TOGGLE_FREE_MOVE_HWND", h),
                    }
                )
        else:
            free_items.append({"label": "Không có cửa sổ nào đang mở", "enabled": False})

        if proc_entries:
            free_items.append({"type": "sep"})
            proc_sub = [
                {
                    "label": label,
                    "checked": is_free,
                    "command": lambda p=proc_l: dispatch("TOGGLE_FREE_MOVE", p),
                }
                for proc_l, label, is_free in proc_entries
            ]
            free_items.append(
                {"type": "submenu", "label": "Áp dụng cả phần mềm (.exe)", "items": proc_sub}
            )

        free_total = len(state.free_move_processes) + len(state.free_move_hwnds)
        if free_total:
            free_items.append({"type": "sep"})
            free_items.append(
                {
                    "label": f"Bỏ tự do tất cả ({free_total})",
                    "command": lambda: dispatch("CLEAR_FREE_MOVE", None),
                }
            )
        free_title = f"Di chuyển tự do ({free_total})" if free_total else "Di chuyển tự do"
        self._add_item(
            body,
            pal,
            free_title,
            arrow=True,
            on_hover=lambda w: self._open_submenu(w, free_items, level=1),
        )

        # 5. Submenu: Workspace Preset
        preset_items: List[Dict[str, Any]] = []
        if state.preset_names:
            for pname in state.preset_names:
                preset_items.append(
                    {
                        "label": pname,
                        "command": lambda n=pname: dispatch("LOAD_PRESET", n),
                    }
                )
        else:
            preset_items.append({"label": "Chưa có Workspace Preset", "enabled": False})
        self._add_item(
            body,
            pal,
            "Nạp nhanh Workspace Preset",
            arrow=True,
            on_hover=lambda w: self._open_submenu(w, preset_items, level=1),
        )

        self._add_separator(body, pal)
        self._add_item(
            body,
            pal,
            "Thoát ZoneLock",
            lambda: dispatch("EXIT", None),
            danger=True,
        )

        win.update_idletasks()
        mw = max(self.MENU_MIN_WIDTH, win.winfo_reqwidth())
        mh = win.winfo_reqheight()
        px, py = self._clamp_pos(x, y, mw, mh, prefer_above=True)
        win.geometry(f"{mw}x{mh}+{px}+{py}")
        win.bind("<Escape>", lambda _e: self.close())
        win.focus_force()
        win32_api.raise_topmost(win.winfo_id())

        import time

        self._open_grace_until = time.monotonic() + 0.25
        self._poll_dismiss()

    def _poll_dismiss(self) -> None:
        if self._win is None:
            return
        import time

        try:
            if time.monotonic() >= self._open_grace_until:
                # Đóng menu nếu click chuột trái/phải bên ngoài menu và submenu
                user32 = win32_api.user32
                l_down = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
                r_down = bool(user32.GetAsyncKeyState(0x02) & 0x8000)
                if l_down or r_down:
                    cx, cy = win32_api.get_cursor_pos()
                    inside = (
                        self._point_in_win(self._win, cx, cy)
                        or self._point_in_win(self._sub_win, cx, cy)
                        or self._point_in_win(self._sub_sub_win, cx, cy)
                    )
                    if not inside:
                        self.close()
                        return
        except Exception:
            pass
        try:
            self._watch_job = self.root.after(45, self._poll_dismiss)
        except Exception:
            pass
