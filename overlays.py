import copy
import time
import tkinter as tk
from typing import Callable, Dict, List, Optional, Tuple

import layout_engine
import presets
from ui_theme import THEME, make_button
import win32_api


def _fmt_geometry(rect: win32_api.Rect) -> str:
    return f"{rect.width}x{rect.height}+{rect.left}+{rect.top}"


class EditLayoutOverlay:
    """GĐ 2+: Chỉnh vách ngăn, kéo thả đổi chỗ / chuyển màn hình (+1 ô) và xóa ô."""

    DIVIDER_HIT_HALF = 8
    DRAG_THRESHOLD_PX = 8
    MON_DROP_BANNER_H = 62

    def __init__(
        self,
        parent: tk.Tk,
        work_area: win32_api.Rect,
        layout_tree: layout_engine.LayoutNode,
        slot_labels: List[Tuple[str, str]],
        gap: int,
        on_confirm: Callable[[layout_engine.LayoutNode, List[int], bool], None],
        on_cancel: Callable[[], None],
        multi_monitors: Optional[
            Dict[int, Tuple[win32_api.Rect, Optional[layout_engine.LayoutNode]]]
        ] = None,
        on_confirm_multi: Optional[
            Callable[
                [
                    Dict[int, Optional[layout_engine.LayoutNode]],
                    Dict[int, int],
                    List[int],
                    bool,
                ],
                None,
            ]
        ] = None,
        allow_delete: bool = True,
        span_anchor_rect: Optional[win32_api.Rect] = None,
        span_monitor_rects: Optional[List[win32_api.Rect]] = None,
    ) -> None:
        self.parent = parent
        self.work_area = work_area
        self.tree: Optional[layout_engine.LayoutNode] = copy.deepcopy(layout_tree)
        self.slot_labels = list(slot_labels)
        self.slot_orig_map: Dict[int, int] = {i: i for i in range(len(slot_labels))}
        self.perm: List[int] = list(range(len(slot_labels)))
        self.deleted_orig_slots: List[int] = []
        self.allow_delete = allow_delete
        self.span_anchor_rect = span_anchor_rect
        self.span_monitor_rects = list(span_monitor_rects) if span_monitor_rects else None
        self.gap = gap
        self.on_confirm = on_confirm
        self.on_cancel = on_cancel
        self.on_confirm_multi = on_confirm_multi

        if multi_monitors:
            self.monitors_data: Dict[
                int, Tuple[win32_api.Rect, Optional[layout_engine.LayoutNode]]
            ] = {
                mid: (rect, copy.deepcopy(t) if t is not None else None)
                for mid, (rect, t) in multi_monitors.items()
            }
        else:
            self.monitors_data = {1: (work_area, self.tree)}

        self.initial_monitors_data: Dict[
            int, Tuple[win32_api.Rect, Optional[layout_engine.LayoutNode]]
        ] = {
            mid: (rect, copy.deepcopy(t) if t is not None else None)
            for mid, (rect, t) in self.monitors_data.items()
        }

        self.windows: Dict[int, tk.Toplevel] = {}
        self.canvases: Dict[int, tk.Canvas] = {}
        self.rects: Dict[int, win32_api.Rect] = {}
        self.slot_to_mon: Dict[int, int] = {}
        self.delete_btn_rects: Dict[int, Tuple[int, int, int, int]] = {}
        self.add_to_mon_rects: Dict[int, Tuple[int, int, int, int]] = {}
        self.dividers_by_mon: Dict[int, List[layout_engine.DividerInfo]] = {}

        self.active_divider: Optional[layout_engine.DividerInfo] = None
        self.active_divider_mon: Optional[int] = None
        self.swap_first_slot: Optional[int] = None

        # Trạng thái kéo thả ô để đổi chỗ hoặc chuyển sang màn hình khác (+1 ô)
        self.drag_slot_src: Optional[int] = None
        self.drag_start_root: Tuple[int, int] = (0, 0)
        self.is_dragging_slot: bool = False
        self.drag_hover_slot: Optional[int] = None
        self.drag_hover_mon: Optional[int] = None
        self._ghost_win: Optional[tk.Toplevel] = None
        self._ghost_lbl: Optional[tk.Label] = None
        self._ghost_slot_id: Optional[int] = None

        first_mid = sorted(self.monitors_data.keys())[0]
        self._first_mid = first_mid
        for mid in sorted(self.monitors_data.keys()):
            mon_rect, _ = self.monitors_data[mid]
            w = tk.Toplevel(parent)
            w.overrideredirect(True)
            w.attributes("-topmost", True)
            w.attributes("-alpha", 0.88)
            w.configure(bg=THEME["bg_root"])
            w.geometry(_fmt_geometry(mon_rect))

            c = tk.Canvas(w, bg=THEME["bg_root"], highlightthickness=0, bd=0)
            c.pack(fill=tk.BOTH, expand=True)

            self.windows[mid] = w
            self.canvases[mid] = c
            self._bind_events(mid, w, c)

        self.win = self.windows[first_mid]
        self.canvas = self.canvases[first_mid]
        self.mon_orientations: Dict[int, str] = {
            mid: "V" for mid in self.monitors_data.keys()
        }
        self._mon_pattern_bars: Dict[int, tk.Frame] = {}
        self._mon_pattern_vars: Dict[int, tk.StringVar] = {}
        self._mon_pattern_msg_lbls: Dict[int, tk.Label] = {}
        self._last_bar_state: Dict[int, Tuple[int, str]] = {}
        self._build_toolbar(self.win)
        self._build_all_monitor_pattern_bars()
        self._redraw(refresh_bars=True)
        self.win.focus_force()

    def _place_span_bar(self, mid: int, bar: tk.Frame, at_bottom: bool) -> None:
        if mid == 0 and self.span_anchor_rect is not None:
            mon_rect = self.monitors_data[mid][0]
            bar.update_idletasks()
            bw = max(200, bar.winfo_reqwidth())
            cx = (self.span_anchor_rect.left + self.span_anchor_rect.right) // 2 - mon_rect.left
            min_cx = min(mon_rect.width // 2, bw // 2 + 12)
            max_cx = max(min_cx, mon_rect.width - bw // 2 - 12)
            cx = max(min_cx, min(max_cx, cx))
            if at_bottom:
                cy = min(mon_rect.height - 12, (self.span_anchor_rect.bottom - mon_rect.top) - 12)
                bar.place(x=cx, y=cy, anchor=tk.S)
            else:
                cy = max(14, (self.span_anchor_rect.top - mon_rect.top) + 14)
                bar.place(x=cx, y=cy, anchor=tk.N)
        elif at_bottom:
            bar.place(relx=0.5, rely=1.0, y=-12, anchor=tk.S)
        else:
            bar.place(relx=0.5, y=14, anchor=tk.N)

    def _build_toolbar(self, host_win: tk.Toplevel) -> None:
        t = THEME
        bar = tk.Frame(
            host_win,
            bg=t["bg_surface"],
            padx=12,
            pady=8,
            highlightbackground=t["accent_light"],
            highlightthickness=1,
        )

        tk.Label(
            bar,
            text="CHỈNH SỬA  •  Kéo thanh xanh chỉnh tỉ lệ  |  Kéo thả ô đổi chỗ / sang màn khác  |  Bấm × xóa ô",
            bg=t["bg_surface"],
            fg=t["text_primary"],
            font=("Segoe UI", 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 12))

        make_button(
            bar,
            "Áp dụng & Khóa (Enter)",
            lambda: self._finish(lock=True),
            variant="primary",
            bold=True,
            font_size=8,
            padx=11,
            pady=4,
            icon="lock",
            icon_size=12,
        ).pack(side=tk.LEFT, padx=(0, 6))

        make_button(
            bar,
            "Chỉ áp dụng",
            lambda: self._finish(lock=False),
            variant="secondary",
            font_size=8,
            padx=10,
            pady=4,
            icon="tile",
            icon_size=12,
        ).pack(side=tk.LEFT, padx=(0, 6))

        make_button(
            bar,
            "Đặt lại",
            self._reset_ratios,
            variant="subtle",
            font_size=8,
            padx=10,
            pady=4,
            icon="undo",
            icon_size=12,
        ).pack(side=tk.LEFT, padx=(0, 6))

        make_button(
            bar,
            "Hủy (Esc)",
            self._cancel,
            variant="danger",
            font_size=8,
            padx=10,
            pady=4,
            icon="x",
            icon_size=12,
        ).pack(side=tk.LEFT)
        self._place_span_bar(self._first_mid, bar, at_bottom=False)

    def _build_all_monitor_pattern_bars(self) -> None:
        t = THEME
        for mid, win in self.windows.items():
            bar = tk.Frame(
                win,
                bg=t["bg_surface"],
                padx=11,
                pady=7,
                highlightbackground=t["accent_light"],
                highlightthickness=1,
            )
            self._mon_pattern_bars[mid] = bar
            self._mon_pattern_vars[mid] = tk.StringVar()
        self._refresh_monitor_pattern_bars()
        for mid, bar in self._mon_pattern_bars.items():
            self._place_span_bar(mid, bar, at_bottom=True)

    def _refresh_monitor_pattern_bars(self, force: bool = False) -> None:
        for mid, bar in self._mon_pattern_bars.items():
            _, mon_tree = self.monitors_data[mid]
            slot_ids = layout_engine.collect_tree_slots(mon_tree)
            k = len(slot_ids)
            orient = self.mon_orientations.get(mid, "V")
            state_key = (k, orient)
            if not force and self._last_bar_state.get(mid) == state_key:
                continue
            self._last_bar_state[mid] = state_key

            for child in bar.winfo_children():
                child.destroy()

            t = THEME
            mon_title = f"Span ({k} ô):" if mid == 0 else f"Màn {mid} ({k} ô):"
            tk.Label(
                bar,
                text=mon_title,
                bg=t["bg_surface"],
                fg=t["accent_light"],
                font=("Segoe UI", 9, "bold"),
            ).pack(side=tk.LEFT, padx=(0, 8))

            if k == 0:
                tk.Label(
                    bar,
                    text="Chưa có ô nào",
                    bg=t["bg_surface"],
                    fg=t["text_muted"],
                    font=("Segoe UI", 8, "italic"),
                ).pack(side=tk.LEFT)
                continue

            for code, label in [("V", "Theo Hàng"), ("H", "Theo Cột")]:
                is_on = orient == code
                make_button(
                    bar,
                    label,
                    lambda m=mid, c=code: self._set_monitor_orientation(m, c),
                    variant="chip_active" if is_on else "chip",
                    bold=is_on,
                    font_size=8,
                    padx=8,
                    pady=2,
                ).pack(side=tk.LEFT, padx=(0, 4))

            tk.Frame(bar, bg=t["border_strong"], width=1, height=18).pack(
                side=tk.LEFT, padx=(4, 7)
            )

            for pat in layout_engine.suggest_patterns_for_count(k):
                tk.Button(
                    bar,
                    text=pat,
                    bg=t["bg_card"],
                    fg=t["warning_light"],
                    activebackground=t["bg_hover"],
                    activeforeground=t["warning_text"],
                    highlightbackground=t["border"],
                    highlightthickness=1,
                    relief=tk.FLAT,
                    padx=7,
                    pady=2,
                    font=("Consolas", 8, "bold"),
                    cursor="hand2",
                    command=lambda m=mid, p=pat: self._apply_pattern_to_monitor(m, p),
                ).pack(side=tk.LEFT, padx=(0, 4))

            tk.Label(
                bar,
                text="Tùy chỉnh:",
                bg=t["bg_surface"],
                fg=t["text_secondary"],
                font=("Segoe UI", 8),
            ).pack(side=tk.LEFT, padx=(6, 4))

            pvar = self._mon_pattern_vars[mid]
            if not pvar.get() or layout_engine.parse_split_pattern(pvar.get(), k) is None:
                pvar.set(layout_engine.suggest_patterns_for_count(k)[0])
            ent = tk.Entry(
                bar,
                textvariable=pvar,
                width=8,
                bg=t["bg_input"],
                fg=t["text_primary"],
                insertbackground=t["accent_light"],
                highlightbackground=t["border_strong"],
                highlightcolor=t["border_focus"],
                highlightthickness=1,
                relief=tk.FLAT,
                font=("Consolas", 9, "bold"),
            )
            ent.pack(side=tk.LEFT, padx=(0, 5))
            ent.bind(
                "<Return>",
                lambda _e, m=mid: (
                    self._apply_pattern_to_monitor(m, self._mon_pattern_vars[m].get()),
                    "break",
                )[1],
            )

            make_button(
                bar,
                "Áp dụng",
                lambda m=mid: self._apply_pattern_to_monitor(
                    m, self._mon_pattern_vars[m].get()
                ),
                variant="accent",
                bold=True,
                font_size=8,
                padx=8,
                pady=2,
            ).pack(side=tk.LEFT)

            msg_lbl = tk.Label(
                bar,
                text="",
                bg=t["bg_surface"],
                fg=t["danger_light"],
                font=("Segoe UI", 8, "bold"),
            )
            msg_lbl.pack(side=tk.LEFT, padx=(6, 0))
            self._mon_pattern_msg_lbls[mid] = msg_lbl

    def _set_monitor_orientation(self, mid: int, orient: str) -> None:
        self.mon_orientations[mid] = orient
        cur_pat = self._mon_pattern_vars[mid].get().strip()
        _, mon_tree = self.monitors_data[mid]
        slot_ids = layout_engine.collect_tree_slots(mon_tree)
        if slot_ids and layout_engine.parse_split_pattern(cur_pat, len(slot_ids)):
            self._apply_pattern_to_monitor(mid, cur_pat)
        self._refresh_monitor_pattern_bars(force=True)

    def _apply_pattern_to_monitor(self, mid: int, pattern_str: str) -> bool:
        mon_rect, mon_tree = self.monitors_data[mid]
        slot_ids = layout_engine.collect_tree_slots(mon_tree)
        if not slot_ids:
            return False
        groups = layout_engine.parse_split_pattern(pattern_str, len(slot_ids))
        if groups is None:
            lbl = self._mon_pattern_msg_lbls.get(mid)
            if lbl:
                lbl.config(text=f"Tổng phải = {len(slot_ids)}")
            return False

        self._mon_pattern_vars[mid].set("+".join(str(g) for g in groups))
        orient = self.mon_orientations.get(mid, "V")
        new_tree = layout_engine.build_pattern_tree(
            slot_ids, groups, major_orientation=orient
        )
        self.monitors_data[mid] = (mon_rect, new_tree)
        self._redraw(only_mid=mid)
        lbl = self._mon_pattern_msg_lbls.get(mid)
        if lbl:
            lbl.config(text="")
        return True

    def _bind_events(
        self, mid: int, win: tk.Toplevel, canvas: tk.Canvas
    ) -> None:
        canvas.bind("<Motion>", lambda e, m=mid: self._on_motion(m, e))
        canvas.bind("<ButtonPress-1>", lambda e, m=mid: self._on_press(m, e))
        canvas.bind("<B1-Motion>", lambda e, m=mid: self._on_drag(m, e))
        canvas.bind("<ButtonRelease-1>", lambda e, m=mid: self._on_release(m, e))
        win.bind("<Escape>", lambda _: self._cancel())
        win.bind("<Return>", lambda _: self._finish(lock=True))

    @staticmethod
    def _to_local(mon_rect: win32_api.Rect, rect: win32_api.Rect) -> Tuple[int, int, int, int]:
        return (
            rect.left - mon_rect.left,
            rect.top - mon_rect.top,
            rect.right - mon_rect.left,
            rect.bottom - mon_rect.top,
        )

    def _hit_divider(
        self, mid: int, sx: int, sy: int
    ) -> Optional[layout_engine.DividerInfo]:
        pad = self.DIVIDER_HIT_HALF
        for d in self.dividers_by_mon.get(mid, []):
            r = d.bar_rect
            if d.orientation == "H":
                if (r.left - pad) <= sx <= (r.right + pad) and r.top <= sy <= r.bottom:
                    return d
            else:
                if r.left <= sx <= r.right and (r.top - pad) <= sy <= (r.bottom + pad):
                    return d
        return None

    def _hit_delete_btn(self, sx: int, sy: int) -> Optional[int]:
        for slot_idx, (x1, y1, x2, y2) in self.delete_btn_rects.items():
            if x1 <= sx <= x2 and y1 <= sy <= y2:
                return slot_idx
        return None

    def _hit_add_to_mon(self, sx: int, sy: int) -> Optional[int]:
        for mid, (x1, y1, x2, y2) in self.add_to_mon_rects.items():
            if x1 <= sx <= x2 and y1 <= sy <= y2:
                return mid
        return None

    def _hit_slot_global(self, sx: int, sy: int) -> Optional[int]:
        for slot_idx, r in self.rects.items():
            if r.left <= sx <= r.right and r.top <= sy <= r.bottom:
                return slot_idx
        return None

    def _delete_slot(self, slot_idx: int) -> None:
        mid = self.slot_to_mon.get(slot_idx)
        if mid is None:
            return
        mon_rect, mon_tree = self.monitors_data[mid]
        new_tree = layout_engine.remove_slot_from_tree(mon_tree, slot_idx)
        self.monitors_data[mid] = (mon_rect, new_tree)
        orig_idx = self.slot_orig_map.pop(slot_idx, None)
        if orig_idx is not None:
            self.deleted_orig_slots.append(orig_idx)
        if self.swap_first_slot == slot_idx:
            self.swap_first_slot = None

        # Nếu đã xóa hết toàn bộ ô ở tất cả màn hình -> kết thúc ngay
        has_any = any(t is not None for _, t in self.monitors_data.values())
        if not has_any:
            self._finish(lock=False)
            return
        self._redraw(refresh_bars=True)

    def _move_slot_to_monitor(self, slot_idx: int, dst_mid: int) -> None:
        src_mid = self.slot_to_mon.get(slot_idx)
        if src_mid is None or src_mid == dst_mid:
            return
        src_rect, src_tree = self.monitors_data[src_mid]
        dst_rect, dst_tree = self.monitors_data[dst_mid]
        self.monitors_data[src_mid] = (
            src_rect,
            layout_engine.remove_slot_from_tree(src_tree, slot_idx),
        )
        self.monitors_data[dst_mid] = (
            dst_rect,
            layout_engine.insert_slot_preserving_layout(
                dst_tree, slot_idx, dst_rect, gap=self.gap
            ),
        )

    def _show_ghost(self, slot_idx: int, rx: int, ry: int) -> None:
        orig_idx = self.slot_orig_map[slot_idx]
        proc, _ = self.slot_labels[orig_idx]
        text = f"⇄ Đang kéo Ô #{slot_idx + 1} ({proc})"
        if self._ghost_win is None:
            gw = tk.Toplevel(self.parent)
            gw.overrideredirect(True)
            gw.attributes("-topmost", True)
            gw.attributes("-alpha", 0.94)
            gw.configure(bg=THEME["bg_surface"])
            lbl = tk.Label(
                gw,
                text=text,
                bg=THEME["bg_surface"],
                fg=THEME["accent_light"],
                font=("Segoe UI", 9, "bold"),
                padx=11,
                pady=5,
                highlightbackground=THEME["accent_light"],
                highlightthickness=2,
            )
            lbl.pack()
            gw.update_idletasks()
            win32_api.configure_shield_overlay_hwnd(gw.winfo_id())
            win32_api.set_click_through(gw.winfo_id(), True)
            self._ghost_win = gw
            self._ghost_lbl = lbl
            self._ghost_slot_id = slot_idx
        elif self._ghost_lbl is not None and self._ghost_slot_id != slot_idx:
            self._ghost_lbl.config(text=text)
            self._ghost_slot_id = slot_idx
        self._ghost_win.geometry(f"+{rx + 14}+{ry + 14}")

    def _hide_ghost(self) -> None:
        self._ghost_slot_id = None
        if self._ghost_win is not None:
            try:
                self._ghost_win.destroy()
            except Exception:
                pass
            self._ghost_win = None
            self._ghost_lbl = None

    def _redraw(
        self, only_mid: Optional[int] = None, refresh_bars: bool = False
    ) -> None:
        target_mids = (
            [only_mid] if (only_mid is not None and only_mid in self.monitors_data) else sorted(self.monitors_data.keys())
        )
        if only_mid is None:
            self.rects.clear()
            self.slot_to_mon.clear()
            self.delete_btn_rects.clear()
            self.add_to_mon_rects.clear()
            self.dividers_by_mon.clear()
        else:
            for s_idx in [s for s, m in self.slot_to_mon.items() if m == only_mid]:
                self.rects.pop(s_idx, None)
                self.slot_to_mon.pop(s_idx, None)
                self.delete_btn_rects.pop(s_idx, None)
            self.add_to_mon_rects.pop(only_mid, None)
            self.dividers_by_mon[only_mid] = []

        is_multi = len(self.monitors_data) > 1

        # Xác định màn hình của ô đang được kéo trước khi vẽ lại
        drag_src_mon: Optional[int] = None
        if self.is_dragging_slot and self.drag_slot_src is not None:
            for mid, (_, mon_tree) in self.monitors_data.items():
                if self.drag_slot_src in layout_engine.collect_tree_slots(mon_tree):
                    drag_src_mon = mid
                    break

        for mid in target_mids:
            mon_rect, mon_tree = self.monitors_data[mid]
            canvas = self.canvases[mid]
            canvas.delete("all")

            if mon_tree is None:
                self.dividers_by_mon[mid] = []
                w, h = mon_rect.width, mon_rect.height
                is_hover_mon = self.is_dragging_slot and self.drag_hover_mon == mid
                if is_multi and self.is_dragging_slot and drag_src_mon != mid:
                    self.add_to_mon_rects[mid] = (
                        mon_rect.left,
                        mon_rect.top,
                        mon_rect.right,
                        mon_rect.bottom,
                    )
                canvas.create_rectangle(
                    8,
                    8,
                    w - 8,
                    h - 8,
                    fill=THEME["success_bg"] if is_hover_mon else THEME["bg_surface"],
                    outline=THEME["primary_border"] if is_hover_mon else THEME["border_strong"],
                    width=3 if is_hover_mon else 2,
                    dash=(8, 6),
                )
                msg = (
                    f"+ Thả vào đây để THÊM Ô vào Màn {mid}"
                    if is_hover_mon
                    else (
                        "Vùng Span đang trống"
                        if mid == 0
                        else (
                            f"Màn {mid} đang trống — Kéo ô từ màn khác sang đây để thêm ô"
                            if is_multi
                            else f"Màn {mid} đang trống"
                        )
                    )
                )
                canvas.create_text(
                    w // 2,
                    h // 2,
                    text=msg,
                    fill=THEME["success_light"] if is_hover_mon else THEME["text_muted"],
                    font=("Segoe UI", 14, "bold"),
                )
                continue

            m_rects, m_divs = layout_engine.compute_tree_layout(
                mon_tree, mon_rect, gap=self.gap
            )
            self.dividers_by_mon[mid] = m_divs

            for slot_idx, rect in m_rects.items():
                self.rects[slot_idx] = rect
                self.slot_to_mon[slot_idx] = mid

                x1, y1, x2, y2 = self._to_local(mon_rect, rect)
                is_drag_src = self.is_dragging_slot and self.drag_slot_src == slot_idx
                is_drag_dst = (
                    self.is_dragging_slot
                    and self.drag_hover_slot == slot_idx
                    and self.drag_hover_mon is None
                )
                is_swap_src = (not self.is_dragging_slot) and (self.swap_first_slot == slot_idx)

                if is_drag_dst:
                    fill, outline, width = THEME["success_bg"], THEME["primary_border"], 3
                elif is_drag_src:
                    fill, outline, width = THEME["bg_surface"], THEME["text_disabled"], 2
                elif is_swap_src:
                    fill, outline, width = THEME["accent_soft"], THEME["warning_light"], 3
                else:
                    fill, outline, width = THEME["bg_card"], THEME["border_strong"], 1

                canvas.create_rectangle(
                    x1 + 3, y1 + 3, x2 - 3, y2 - 3, fill=fill, outline=outline, width=width
                )

                cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
                orig_idx = self.slot_orig_map[slot_idx]
                proc, title = self.slot_labels[orig_idx]
                short_title = title if len(title) <= 44 else title[:41] + "..."
                prefix = "Span • " if mid == 0 else (f"Màn {mid} • " if is_multi else "")

                canvas.create_text(
                    cx,
                    cy - 28,
                    text=f"{prefix}Ô #{slot_idx + 1}",
                    fill="#4ADE80" if is_drag_dst else ("#FBBF24" if is_swap_src else "#38BDF8"),
                    font=("Segoe UI", 18, "bold"),
                )
                canvas.create_text(
                    cx, cy + 2, text=proc, fill="#F8FAFC", font=("Segoe UI", 12, "bold")
                )
                canvas.create_text(
                    cx, cy + 24, text=short_title, fill="#94A3B8", font=("Segoe UI", 9)
                )
                canvas.create_text(
                    cx,
                    cy + 46,
                    text=f"{rect.width} × {rect.height} px",
                    fill=THEME["text_muted"],
                    font=("Consolas", 9, "bold"),
                )
                if is_drag_dst and self.drag_slot_src is not None:
                    canvas.create_text(
                        cx,
                        cy + 70,
                        text=f"⇄ Thả vào đây để đổi chỗ với Ô #{self.drag_slot_src + 1}",
                        fill="#4ADE80",
                        font=("Segoe UI", 9, "bold"),
                    )
                elif is_drag_src:
                    canvas.create_text(
                        cx,
                        cy + 70,
                        text="Đang kéo sang ô khác / màn khác...",
                        fill="#94A3B8",
                        font=("Segoe UI", 9, "italic"),
                    )
                elif is_swap_src:
                    canvas.create_text(
                        cx,
                        cy + 70,
                        text="⇄ Click vào ô khác để đổi chỗ (hoặc click lại để hủy)",
                        fill="#FBBF24",
                        font=("Segoe UI", 9, "bold"),
                    )

                # Nút ✕ Xóa ô (thu nhỏ app và lấp đầy màn hình)
                if self.allow_delete and (x2 - x1) >= 120 and (y2 - y1) >= 90:
                    bx2, by1 = x2 - 12, y1 + 12
                    bx1, by2 = bx2 - 68, by1 + 26
                    canvas.create_rectangle(
                        bx1, by1, bx2, by2, fill="#7F1D1D", outline="#EF4444", width=1
                    )
                    canvas.create_text(
                        (bx1 + bx2) // 2,
                        (by1 + by2) // 2,
                        text="✕ Xóa ô",
                        fill="#FEE2E2",
                        font=("Segoe UI", 8, "bold"),
                    )
                    self.delete_btn_rects[slot_idx] = (
                        mon_rect.left + bx1,
                        mon_rect.top + by1,
                        mon_rect.left + bx2,
                        mon_rect.top + by2,
                    )

            for d in m_divs:
                x1, y1, x2, y2 = self._to_local(mon_rect, d.bar_rect)
                is_dragging = (
                    self.active_divider is not None
                    and self.active_divider.node is d.node
                    and self.active_divider.child_index == d.child_index
                )
                color = "#38BDF8" if is_dragging else "#0EA5E9"
                if d.orientation == "H":
                    mx = (x1 + x2) // 2
                    canvas.create_rectangle(
                        mx - 3, y1 + 4, mx + 3, y2 - 4, fill=color, outline=""
                    )
                    my = (y1 + y2) // 2
                    canvas.create_rectangle(
                        mx - 6, my - 26, mx + 6, my + 26, fill="#E0F2FE", outline=color, width=2
                    )
                else:
                    my = (y1 + y2) // 2
                    canvas.create_rectangle(
                        x1 + 4, my - 3, x2 - 4, my + 3, fill=color, outline=""
                    )
                    mx = (x1 + x2) // 2
                    canvas.create_rectangle(
                        mx - 26, my - 6, mx + 26, my + 6, fill="#E0F2FE", outline=color, width=2
                    )

            # Vùng thả "+1 ô" trên màn hình khác khi đang kéo ô từ màn hình kia sang
            if is_multi and self.is_dragging_slot and drag_src_mon is not None and drag_src_mon != mid:
                bw = min(560, mon_rect.width - 40)
                bx1 = (mon_rect.width - bw) // 2
                by1 = 68 if mid == self._first_mid else 10
                bx2 = bx1 + bw
                by2 = by1 + self.MON_DROP_BANNER_H
                self.add_to_mon_rects[mid] = (
                    mon_rect.left + bx1,
                    mon_rect.top + by1,
                    mon_rect.left + bx2,
                    mon_rect.top + by2,
                )
                is_hover_banner = self.drag_hover_mon == mid
                canvas.create_rectangle(
                    bx1,
                    by1,
                    bx2,
                    by2,
                    fill=THEME["primary"] if is_hover_banner else THEME["bg_surface"],
                    outline=THEME["success_light"] if is_hover_banner else THEME["accent_light"],
                    width=3,
                )
                canvas.create_text(
                    (bx1 + bx2) // 2,
                    (by1 + by2) // 2,
                    text=f"+ Thả vào đây để CHUYỂN sang Màn {mid} (+1 ô & tự chỉnh kích thước)",
                    fill="#FFFFFF" if is_hover_banner else "#38BDF8",
                    font=("Segoe UI", 10, "bold"),
                )

            if mid == 0 and self.span_monitor_rects:
                for m_idx, m_rect in enumerate(self.span_monitor_rects, start=1):
                    lx1, ly1, lx2, ly2 = self._to_local(mon_rect, m_rect)
                    canvas.create_rectangle(
                        lx1 + 1,
                        ly1 + 1,
                        lx2 - 1,
                        ly2 - 1,
                        outline="#38BDF8",
                        width=1,
                        dash=(6, 6),
                    )
                    canvas.create_text(
                        lx1 + 12,
                        ly2 - 14,
                        text=f"[Màn {m_idx}]",
                        anchor=tk.W,
                        fill="#38BDF8",
                        font=("Segoe UI", 8, "bold"),
                    )

        if refresh_bars and hasattr(self, "_mon_pattern_bars") and self._mon_pattern_bars:
            self._refresh_monitor_pattern_bars()

    def _on_motion(self, mid: int, event: tk.Event) -> None:
        mon_rect, _ = self.monitors_data[mid]
        sx, sy = mon_rect.left + event.x, mon_rect.top + event.y
        canvas = self.canvases[mid]
        if self._hit_delete_btn(sx, sy) is not None:
            canvas.config(cursor="hand2")
            return
        d = self._hit_divider(mid, sx, sy)
        if d is not None:
            cursor = "sb_h_double_arrow" if d.orientation == "H" else "sb_v_double_arrow"
            canvas.config(cursor=cursor)
        else:
            canvas.config(cursor="fleur")

    def _on_press(self, mid: int, event: tk.Event) -> None:
        mon_rect, _ = self.monitors_data[mid]
        sx, sy = mon_rect.left + event.x, mon_rect.top + event.y

        del_slot = self._hit_delete_btn(sx, sy)
        if del_slot is not None:
            self._delete_slot(del_slot)
            return

        d = self._hit_divider(mid, sx, sy)
        if d is not None:
            self.active_divider = d
            self.active_divider_mon = mid
            self.swap_first_slot = None
            self.drag_slot_src = None
            return

        slot_idx = self._hit_slot_global(sx, sy)
        if slot_idx is None:
            return

        self.drag_slot_src = slot_idx
        self.drag_start_root = (event.x_root, event.y_root)
        self.is_dragging_slot = False
        self.drag_hover_slot = None
        self.drag_hover_mon = None

    def _on_drag(self, _mid: int, event: tk.Event) -> None:
        if self.active_divider is not None:
            pos = event.x_root if self.active_divider.orientation == "H" else event.y_root
            layout_engine.apply_divider_drag(self.active_divider, pos, gap=self.gap)
            self._redraw(only_mid=self.active_divider_mon)
            return

        if self.drag_slot_src is not None:
            dx = event.x_root - self.drag_start_root[0]
            dy = event.y_root - self.drag_start_root[1]
            was_dragging = self.is_dragging_slot
            if not self.is_dragging_slot and (dx * dx + dy * dy) >= self.DRAG_THRESHOLD_PX ** 2:
                self.is_dragging_slot = True
                self.swap_first_slot = None

            if self.is_dragging_slot:
                self._show_ghost(self.drag_slot_src, event.x_root, event.y_root)
                new_mon = self._hit_add_to_mon(event.x_root, event.y_root)
                hover = (
                    None
                    if new_mon is not None
                    else self._hit_slot_global(event.x_root, event.y_root)
                )
                new_hover = (
                    hover if (hover is not None and hover != self.drag_slot_src) else None
                )
                if (
                    new_mon != self.drag_hover_mon
                    or new_hover != self.drag_hover_slot
                    or not was_dragging
                ):
                    self.drag_hover_mon = new_mon
                    self.drag_hover_slot = new_hover
                    self._redraw()

    def _on_release(self, _mid: int, event: tk.Event) -> None:
        if self.active_divider is not None:
            mon_done = self.active_divider_mon
            self.active_divider = None
            self.active_divider_mon = None
            self._redraw(only_mid=mon_done)
            return

        if self.drag_slot_src is not None:
            src = self.drag_slot_src
            was_dragging = self.is_dragging_slot
            dst_mon = self._hit_add_to_mon(event.x_root, event.y_root) if was_dragging else None
            dst_slot = (
                self._hit_slot_global(event.x_root, event.y_root)
                if (was_dragging and dst_mon is None)
                else None
            )

            self.drag_slot_src = None
            self.is_dragging_slot = False
            self.drag_hover_slot = None
            self.drag_hover_mon = None
            self._hide_ghost()

            if was_dragging:
                if dst_mon is not None:
                    self._move_slot_to_monitor(src, dst_mon)
                elif dst_slot is not None and dst_slot != src:
                    self.slot_orig_map[src], self.slot_orig_map[dst_slot] = (
                        self.slot_orig_map[dst_slot],
                        self.slot_orig_map[src],
                    )
            else:
                if self.swap_first_slot is None:
                    self.swap_first_slot = src
                elif self.swap_first_slot == src:
                    self.swap_first_slot = None
                else:
                    a, b = self.swap_first_slot, src
                    self.slot_orig_map[a], self.slot_orig_map[b] = (
                        self.slot_orig_map[b],
                        self.slot_orig_map[a],
                    )
                    self.swap_first_slot = None
            self._redraw(refresh_bars=was_dragging and dst_mon is not None)

    def _reset_ratios(self) -> None:
        self.monitors_data = {
            mid: (rect, copy.deepcopy(t) if t is not None else None)
            for mid, (rect, t) in self.initial_monitors_data.items()
        }
        self.slot_orig_map = {i: i for i in range(len(self.slot_labels))}
        self.deleted_orig_slots.clear()
        first_mid = sorted(self.monitors_data.keys())[0]
        self.tree = self.monitors_data[first_mid][1]
        self.swap_first_slot = None
        self._redraw(refresh_bars=True)

    def _finish(self, lock: bool) -> None:
        self._hide_ghost()
        self.destroy()
        trees_out = {mid: t for mid, (_, t) in self.monitors_data.items()}
        first_mid = sorted(trees_out.keys())[0]
        self.tree = trees_out[first_mid]
        self.perm = [self.slot_orig_map[k] for k in sorted(self.slot_orig_map.keys())]
        if self.on_confirm_multi is not None:
            self.on_confirm_multi(
                trees_out, dict(self.slot_orig_map), list(self.deleted_orig_slots), lock
            )
        elif self.tree is not None:
            self.on_confirm(self.tree, self.perm, lock)

    def _cancel(self) -> None:
        self._hide_ghost()
        self.destroy()
        self.on_cancel()

    def destroy(self) -> None:
        self._hide_ghost()
        for w in list(self.windows.values()):
            try:
                w.destroy()
            except Exception:
                pass
        self.windows.clear()
        self.canvases.clear()


class ReadOnlyShieldOverlay:
    """
    GĐ 4: Lớp kính chặn tương tác chuột/cuộn cho riêng 1 ô tham chiếu (Read-Only Shield).
    Smart Unlock: Giữ phím Alt để tạm xuyên chuột thao tác, thả Alt ra tự khóa lại tức thì.
    Tự động cho xuyên chuột khi con trỏ nằm trên bảng điều khiển của ZoneLock.
    """

    def __init__(
        self,
        parent: tk.Tk,
        slot_index: int,
        rect: win32_api.Rect,
        is_cursor_over_panel: Optional[Callable[[int, int], bool]] = None,
        managed_polling: bool = False,
    ) -> None:
        self.parent = parent
        self.slot_index = slot_index
        self.is_cursor_over_panel = is_cursor_over_panel
        self.managed_polling = managed_polling
        self._passthrough = False
        self._alt_visual = False
        self._alive = True
        self._poll_job: Optional[str] = None

        self.win = tk.Toplevel(parent)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.14)
        self.win.configure(bg="#0284C7")
        self.win.geometry(_fmt_geometry(rect))

        self.border = tk.Frame(
            self.win,
            bg="#0284C7",
            highlightbackground="#F59E0B",
            highlightthickness=3,
        )
        self.border.pack(fill=tk.BOTH, expand=True)

        self.badge = tk.Label(
            self.border,
            text=f"Ô #{slot_index + 1}  •  CHỈ XEM  (Giữ Alt để tạm bấm)",
            bg=THEME["bg_surface"],
            fg=THEME["warning_light"],
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=3,
            highlightbackground=THEME["warning"],
            highlightthickness=1,
        )
        self.badge.place(x=6, y=6)

        self.win.update_idletasks()
        win32_api.configure_shield_overlay_hwnd(self.win.winfo_id())
        if not self.managed_polling:
            self._poll_alt()

    def update_rect(self, rect: win32_api.Rect) -> None:
        if self._alive:
            try:
                self.win.geometry(_fmt_geometry(rect))
            except tk.TclError:
                self._alive = False

    def sync_state(self, alt_down: bool, over_panel: bool) -> None:
        if not self._alive:
            return
        try:
            passthrough = alt_down or over_panel
            if passthrough != self._passthrough:
                self._passthrough = passthrough
                win32_api.set_click_through(self.win.winfo_id(), passthrough)

            if alt_down != self._alt_visual:
                self._alt_visual = alt_down
                if alt_down:
                    self.win.attributes("-alpha", 0.05)
                    self.border.config(highlightbackground=THEME["primary_border"])
                    self.badge.config(
                        text=f"Ô #{self.slot_index + 1}  •  TẠM MỞ (Đang giữ Alt)",
                        fg=THEME["success_light"],
                        highlightbackground=THEME["primary_border"],
                    )
                else:
                    self.win.attributes("-alpha", 0.14)
                    self.border.config(highlightbackground=THEME["warning"])
                    self.badge.config(
                        text=f"Ô #{self.slot_index + 1}  •  CHỈ XEM  (Giữ Alt để tạm bấm)",
                        fg=THEME["warning_light"],
                        highlightbackground=THEME["warning"],
                    )
        except tk.TclError:
            self._alive = False
        except Exception as exc:
            presets.log_error("ReadOnlyShieldOverlay.sync_state", exc)

    def _poll_alt(self) -> None:
        if not self._alive:
            return
        try:
            alt_down = win32_api.is_alt_key_down()
            over_panel = False
            if self.is_cursor_over_panel is not None:
                try:
                    cx, cy = win32_api.get_cursor_pos()
                    over_panel = self.is_cursor_over_panel(cx, cy)
                except Exception:
                    over_panel = False

            self.sync_state(alt_down, over_panel)
        except Exception as exc:
            presets.log_error("ReadOnlyShieldOverlay._poll_alt", exc)
        finally:
            if self._alive:
                try:
                    self._poll_job = self.parent.after(40, self._poll_alt)
                except tk.TclError:
                    self._alive = False

    def destroy(self) -> None:
        self._alive = False
        if self._poll_job:
            try:
                self.parent.after_cancel(self._poll_job)
            except Exception:
                pass
            self._poll_job = None
        try:
            self.win.destroy()
        except Exception:
            pass


class LockStatusPill:
    """Thanh điều khiển nổi khi khóa cứng (tự ẩn tại đúng vị trí người dùng đặt)."""

    def __init__(
        self,
        parent: tk.Tk,
        work_area: win32_api.Rect,
        slot_count: int,
        get_slot_shield_states: Callable[[], List[Tuple[int, str, bool]]],
        on_toggle_shield: Callable[[int], None],
        on_edit: Callable[[], None],
        on_unlock: Callable[[], None],
        on_show_main: Callable[[], None],
        auto_add_enabled: bool = True,
        on_toggle_auto_add: Optional[Callable[[], bool]] = None,
        layout_frozen: bool = False,
        on_toggle_freeze: Optional[Callable[[], bool]] = None,
        auto_hide: bool = True,
        get_monitor_shield_states: Optional[Callable[[], List[Tuple[int, str, bool]]]] = None,
        on_toggle_monitor_shield: Optional[Callable[[int], None]] = None,
        on_clear_all_shields: Optional[Callable[[], None]] = None,
        get_monitors: Optional[Callable[[], List[win32_api.MonitorInfo]]] = None,
        initial_pos: Optional[Tuple[int, int, bool]] = None,
        on_pos_changed: Optional[Callable[[int, int, bool], None]] = None,
    ) -> None:
        self.parent = parent
        self.work_area = work_area
        self.slot_count = slot_count
        self.get_slot_shield_states = get_slot_shield_states
        self.on_toggle_shield = on_toggle_shield
        self.on_toggle_auto_add = on_toggle_auto_add
        self.on_toggle_freeze = on_toggle_freeze
        self.get_monitor_shield_states = get_monitor_shield_states
        self.on_toggle_monitor_shield = on_toggle_monitor_shield
        self.on_clear_all_shields = on_clear_all_shields
        self.get_monitors = get_monitors
        self.on_pos_changed = on_pos_changed

        self.auto_hide = auto_hide
        self.pinned = initial_pos[2] if initial_pos is not None else False
        self._collapsed = False
        self._dragging = False
        self._menu_open = False
        self._alive = True
        self._hover_job: Optional[str] = None
        self._shield_menu: Optional[tk.Menu] = None
        self._outside_since: Optional[float] = None
        self._grace_until: float = time.monotonic() + 1.4

        t = THEME
        self.win = tk.Toplevel(parent)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.96)
        self.win.configure(bg=t["bg_surface"])

        self.frame = tk.Frame(
            self.win,
            bg=t["bg_surface"],
            padx=9,
            pady=5,
            highlightbackground=t["border_strong"],
            highlightthickness=1,
        )
        self.frame.pack()

        self.drag_lbl = tk.Label(
            self.frame,
            text=f"● Khóa {slot_count} ô",
            bg=t["bg_surface"],
            fg=t["success_light"],
            font=("Segoe UI", 8, "bold"),
            cursor="fleur",
        )
        self.drag_lbl.pack(side=tk.LEFT, padx=(0, 8))

        self.shield_btn = make_button(
            self.frame,
            "Khiên ▾",
            self._open_shield_menu,
            variant="warning",
            bold=True,
            font_size=8,
            padx=7,
            pady=2,
            icon="shield",
            icon_size=12,
        )
        self.shield_btn.pack(side=tk.LEFT, padx=(0, 4))

        self.freeze_btn = tk.Button(
            self.frame,
            text="Khóa bố cục: BẬT" if layout_frozen else "Khóa bố cục: TẮT",
            bg=t["danger"] if layout_frozen else t["bg_card"],
            fg="#FFFFFF" if layout_frozen else t["text_secondary"],
            activebackground=t["danger_hover"] if layout_frozen else t["bg_hover"],
            activeforeground="#FFFFFF",
            highlightbackground="#EF4444" if layout_frozen else t["border_strong"],
            highlightthickness=1,
            relief=tk.FLAT,
            padx=7,
            pady=2,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
            command=self._toggle_freeze,
        )
        self.freeze_btn.pack(side=tk.LEFT, padx=(0, 4))

        self.auto_add_btn = tk.Button(
            self.frame,
            text=f"Tự thêm app: {'BẬT' if auto_add_enabled else 'TẮT'}",
            bg=t["bg_card"],
            fg=t["success_light"] if auto_add_enabled else t["text_secondary"],
            activebackground=t["bg_hover"],
            activeforeground="#FFFFFF",
            highlightbackground=t["border_strong"],
            highlightthickness=1,
            relief=tk.FLAT,
            padx=7,
            pady=2,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
            command=self._toggle_auto_add,
        )
        self.auto_add_btn.pack(side=tk.LEFT, padx=(0, 4))

        self.edit_btn = make_button(
            self.frame,
            "Sửa vách",
            on_edit,
            variant="secondary",
            font_size=8,
            padx=7,
            pady=2,
            state=tk.DISABLED if layout_frozen else tk.NORMAL,
        )
        self.edit_btn.pack(side=tk.LEFT, padx=(0, 4))

        make_button(
            self.frame,
            "Bảng chính",
            on_show_main,
            variant="secondary",
            font_size=8,
            padx=7,
            pady=2,
        ).pack(side=tk.LEFT, padx=(0, 4))

        self.pin_btn = tk.Button(
            self.frame,
            text="Đã ghim" if self.pinned else "Ghim",
            bg=t["accent"] if self.pinned else t["bg_card"],
            fg="#FFFFFF" if self.pinned else t["text_secondary"],
            activebackground=t["accent_hover"],
            activeforeground="#FFFFFF",
            highlightbackground=t["accent_light"] if self.pinned else t["border_strong"],
            highlightthickness=1,
            relief=tk.FLAT,
            padx=6,
            pady=2,
            font=("Segoe UI", 8, "bold" if self.pinned else "normal"),
            cursor="hand2",
            command=self._toggle_pin,
        )
        self.pin_btn.pack(side=tk.LEFT, padx=(0, 4))

        make_button(
            self.frame,
            "Mở khóa",
            on_unlock,
            variant="danger",
            bold=True,
            font_size=8,
            padx=8,
            pady=2,
            icon="unlock",
            icon_size=12,
        ).pack(side=tk.LEFT)

        # Thanh thu gọn khi di chuột ra xa
        self.tab_frame = tk.Frame(
            self.win,
            bg=t["bg_surface"],
            padx=12,
            pady=2,
            highlightbackground=t["border_strong"],
            highlightthickness=1,
        )
        self.tab_lbl = tk.Label(
            self.tab_frame,
            text=f"▾ ZoneLock • {slot_count} ô",
            bg=t["bg_surface"],
            fg=t["accent_light"],
            font=("Segoe UI", 7, "bold"),
        )
        self.tab_lbl.pack()

        self.win.update_idletasks()
        self._full_w = self.win.winfo_reqwidth()
        self._full_h = self.win.winfo_reqheight()
        if initial_pos is not None:
            self._center_x = initial_pos[0]
            self._anchor_y = initial_pos[1]
        else:
            self._center_x = work_area.left + work_area.width // 2
            self._anchor_y = work_area.top + 4
        px = self._center_x - self._full_w // 2
        px, self._anchor_y = self._clamp_to_nearest_monitor(
            px, self._anchor_y, self._full_w, self._full_h
        )
        self._center_x = px + self._full_w // 2
        self.win.geometry(f"{self._full_w}x{self._full_h}+{px}+{self._anchor_y}")
        win32_api.configure_floating_pill_hwnd(self.win.winfo_id())
        win32_api.raise_topmost(self.win.winfo_id())

        self._drag_start_root = (0, 0)
        self._drag_start_win = (px, self._anchor_y)
        self.drag_lbl.bind("<ButtonPress-1>", self._start_drag)
        self.drag_lbl.bind("<B1-Motion>", self._do_drag)
        self.drag_lbl.bind("<ButtonRelease-1>", self._end_drag)

        self._poll_hover()

    def set_auto_hide(self, enabled: bool) -> None:
        self.auto_hide = enabled
        if not enabled and self._collapsed:
            self._expand()

    def _toggle_pin(self) -> None:
        t = THEME
        self.pinned = not self.pinned
        self.pin_btn.config(
            text="Đã ghim" if self.pinned else "Ghim",
            bg=t["accent"] if self.pinned else t["bg_card"],
            fg="#FFFFFF" if self.pinned else t["text_secondary"],
            highlightbackground=t["accent_light"] if self.pinned else t["border_strong"],
            font=("Segoe UI", 8, "bold" if self.pinned else "normal"),
        )
        if self.pinned and self._collapsed:
            self._expand()
        if self.on_pos_changed:
            self.on_pos_changed(self._center_x, self._anchor_y, self.pinned)

    def _collapse(self) -> None:
        if self._collapsed or not self._alive:
            return
        self._collapsed = True
        self.frame.pack_forget()
        self.tab_frame.pack()
        self.win.update_idletasks()
        tw = max(136, self.tab_frame.winfo_reqwidth())
        th = max(16, self.tab_frame.winfo_reqheight())
        tx = self._center_x - tw // 2
        tx, ty = self._clamp_to_nearest_monitor(tx, self._anchor_y, tw, th)
        self.win.attributes("-alpha", 0.58)
        self.win.geometry(f"{tw}x{th}+{tx}+{ty}")
        win32_api.raise_topmost(self.win.winfo_id())

    def _expand(self) -> None:
        if not self._collapsed or not self._alive:
            return
        self._collapsed = False
        self._outside_since = None
        self.tab_frame.pack_forget()
        self.frame.pack()
        self.win.update_idletasks()
        self._full_w = self.win.winfo_reqwidth()
        self._full_h = self.win.winfo_reqheight()
        px = self._center_x - self._full_w // 2
        px, py = self._clamp_to_nearest_monitor(px, self._anchor_y, self._full_w, self._full_h)
        self._anchor_y = py
        self._center_x = px + self._full_w // 2
        self.win.attributes("-alpha", 0.94)
        self.win.geometry(f"{self._full_w}x{self._full_h}+{px}+{py}")
        win32_api.raise_topmost(self.win.winfo_id())

    def _poll_hover(self) -> None:
        if not self._alive:
            return
        try:
            cx, cy = win32_api.get_cursor_pos()
            wx = self.win.winfo_rootx()
            wy = self.win.winfo_rooty()
            ww = self.win.winfo_width()
            wh = self.win.winfo_height()

            if self._collapsed:
                pad_x, pad_y = 24, 14
                inside = (wx - pad_x) <= cx <= (wx + ww + pad_x) and (
                    (wy - pad_y) <= cy <= (wy + wh + pad_y)
                )
                if inside:
                    self._expand()
            else:
                pad = 16
                inside = (wx - pad) <= cx <= (wx + ww + pad) and (
                    (wy - pad) <= cy <= (wy + wh + pad)
                )
                now = time.monotonic()
                if (
                    inside
                    or self.pinned
                    or not self.auto_hide
                    or self._dragging
                    or self._menu_open
                    or now < self._grace_until
                ):
                    self._outside_since = None
                else:
                    if self._outside_since is None:
                        self._outside_since = now
                    elif (now - self._outside_since) >= 0.35:
                        self._collapse()
        except Exception:
            pass

        next_ms = (
            350
            if (self.pinned or not self.auto_hide) and not self._collapsed
            else 80
        )
        self._hover_job = self.parent.after(next_ms, self._poll_hover)

    def update_slot_count(self, slot_count: int) -> None:
        self.slot_count = slot_count
        try:
            self.drag_lbl.config(text=f"● Khóa {slot_count} ô")
            self.tab_lbl.config(text=f"▾ ZoneLock • {slot_count} ô")
        except Exception:
            pass

    def set_layout_frozen(self, frozen: bool) -> None:
        t = THEME
        try:
            self.freeze_btn.config(
                text="Khóa bố cục: BẬT" if frozen else "Khóa bố cục: TẮT",
                bg=t["danger"] if frozen else t["bg_card"],
                fg="#FFFFFF" if frozen else t["text_secondary"],
                highlightbackground="#EF4444" if frozen else t["border_strong"],
            )
            self.edit_btn.config(state=tk.DISABLED if frozen else tk.NORMAL)
        except Exception:
            pass

    def _toggle_freeze(self) -> None:
        if not self.on_toggle_freeze:
            return
        frozen = self.on_toggle_freeze()
        self.set_layout_frozen(frozen)

    def _toggle_auto_add(self) -> None:
        if not self.on_toggle_auto_add:
            return
        is_on = self.on_toggle_auto_add()
        self.auto_add_btn.config(
            text=f"Tự thêm app: {'BẬT' if is_on else 'TẮT'}",
            fg=THEME["success_light"] if is_on else THEME["text_secondary"],
        )

    def contains_point(self, cx: int, cy: int, pad: int = 8) -> bool:
        if not self._alive:
            return False
        if self._menu_open:
            return True
        try:
            wx = self.win.winfo_x()
            wy = self.win.winfo_y()
            ww = self.win.winfo_width()
            wh = self.win.winfo_height()
            return (wx - pad) <= cx <= (wx + ww + pad) and (
                (wy - pad) <= cy <= (wy + wh + pad)
            )
        except Exception:
            return False

    def _open_shield_menu(self) -> None:
        self._menu_open = True
        win32_api.raise_topmost(self.win.winfo_id())
        if self._shield_menu is not None:
            try:
                self._shield_menu.destroy()
            except Exception:
                pass
            self._shield_menu = None
        menu = tk.Menu(
            self.win,
            tearoff=0,
            bg=THEME["bg_card"],
            fg=THEME["text_primary"],
            activebackground=THEME["accent"],
            activeforeground="#FFFFFF",
            bd=0,
        )
        self._shield_menu = menu

        if self.get_monitor_shield_states and self.on_toggle_monitor_shield:
            mon_states = self.get_monitor_shield_states()
            if mon_states:
                for mid, mon_label, all_on in mon_states:
                    mark = "✔ " if all_on else "   "
                    menu.add_command(
                        label=f"{mark}Cả {mon_label}",
                        command=lambda m=mid: self.on_toggle_monitor_shield(m),
                    )
                menu.add_separator()

        for slot_idx, proc_name, is_on in self.get_slot_shield_states():
            mark = "✔ " if is_on else "   "
            menu.add_command(
                label=f"{mark}Ô #{slot_idx + 1} — {proc_name} (Khóa chuột)",
                command=lambda idx=slot_idx: self.on_toggle_shield(idx),
            )

        if self.on_clear_all_shields:
            menu.add_separator()
            menu.add_command(
                label="Tắt tất cả Khiên chỉ xem",
                command=self.on_clear_all_shields,
            )

        x = self.shield_btn.winfo_rootx()
        y = self.shield_btn.winfo_rooty() + self.shield_btn.winfo_height()
        try:
            menu.tk_popup(x, y)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass
            self._menu_open = False
            self._grace_until = time.monotonic() + 0.5

    def _start_drag(self, event: tk.Event) -> None:
        self._dragging = True
        self._drag_start_root = (event.x_root, event.y_root)
        self._drag_start_win = (self.win.winfo_x(), self.win.winfo_y())

    def _clamp_to_nearest_monitor(
        self, nx: int, ny: int, ww: int, wh: int
    ) -> Tuple[int, int]:
        mons = self.get_monitors() if self.get_monitors else []
        if not mons:
            return nx, ny
        cx = nx + ww // 2
        cy = ny + wh // 2
        target_mon = None
        for m in mons:
            if (
                m.full_rect.left <= cx <= m.full_rect.right
                and m.full_rect.top <= cy <= m.full_rect.bottom
            ):
                target_mon = m
                break
        if target_mon is None:
            target_mon = min(
                mons,
                key=lambda m: (
                    (cx - (m.full_rect.left + m.full_rect.right) // 2) ** 2
                    + (cy - (m.full_rect.top + m.full_rect.bottom) // 2) ** 2
                ),
            )
        wa = target_mon.work_area
        clamped_x = max(wa.left, min(nx, max(wa.left, wa.right - ww)))
        clamped_y = max(wa.top, min(ny, max(wa.top, wa.bottom - wh)))
        return clamped_x, clamped_y

    def _do_drag(self, event: tk.Event) -> None:
        dx = event.x_root - self._drag_start_root[0]
        dy = event.y_root - self._drag_start_root[1]
        nx = self._drag_start_win[0] + dx
        ny = self._drag_start_win[1] + dy
        ww = max(120, self.win.winfo_width())
        wh = max(20, self.win.winfo_height())

        # Giữ thanh bên trong màn hình gần nhất (tránh kẹt vào vùng trống hình chữ L)
        nx, ny = self._clamp_to_nearest_monitor(nx, ny, ww, wh)

        self._center_x = nx + ww // 2
        self._anchor_y = ny
        self.win.geometry(f"{self._full_w}x{self._full_h}+{nx}+{ny}")

    def _end_drag(self, _event: tk.Event) -> None:
        self._dragging = False
        self._outside_since = None
        self._grace_until = time.monotonic() + 0.8
        if self.on_pos_changed:
            self.on_pos_changed(self._center_x, self._anchor_y, self.pinned)

    def destroy(self) -> None:
        self._alive = False
        if self._shield_menu is not None:
            try:
                self._shield_menu.destroy()
            except Exception:
                pass
            self._shield_menu = None
        if self._hover_job:
            try:
                self.parent.after_cancel(self._hover_job)
            except Exception:
                pass
            self._hover_job = None
        try:
            self.win.destroy()
        except Exception:
            pass