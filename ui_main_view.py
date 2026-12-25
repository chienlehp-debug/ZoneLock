import os
import tkinter as tk
from tkinter import ttk

try:
    from PIL import Image, ImageTk

    HAS_PIL = True
except Exception:
    Image = None  # type: ignore[assignment]
    ImageTk = None  # type: ignore[assignment]
    HAS_PIL = False

from ui_theme import THEME, get_icon, make_button, make_search_box
from version import APP_NAME, APP_VERSION
import win32_api


def build_main_ui(app) -> None:
    """
    Giao diện ZoneLock phong cách Minimal Dark (Graphite / Swiss Style):
    1. Header thoáng với dấu chấm trạng thái + Admin + Ô tìm kiếm chìm + Quét lại
    2. Split Body: Bảng mở thoáng kèm underline filter tabs (trái) + Inspector phẳng 1 bề mặt (phải)
    3. Footer gọn: Trạng thái & phím tắt (trái) + Cụm hành động 1 accent chính #2563EB (phải)
    """
    t = THEME
    root = app.root
    root.configure(bg=t["bg_root"])

    # =========================================================================
    # 1. HEADER BAR
    # =========================================================================
    header_outer = tk.Frame(root, bg=t["bg_root"])
    header_outer.pack(fill=tk.X, side=tk.TOP)

    header = tk.Frame(header_outer, bg=t["bg_root"], padx=22, pady=12)
    header.pack(fill=tk.X)

    brand_wrap = tk.Frame(header, bg=t["bg_root"])
    brand_wrap.pack(side=tk.LEFT)

    app._header_icon_photo = None
    if HAS_PIL and Image is not None and ImageTk is not None:
        icon_src = app.icon_png_path or app.icon_path
        if icon_src and os.path.isfile(icon_src):
            try:
                im = Image.open(icon_src).convert("RGBA").resize(
                    (24, 24), Image.Resampling.LANCZOS
                )
                app._header_icon_photo = ImageTk.PhotoImage(im)
                tk.Label(
                    brand_wrap, image=app._header_icon_photo, bg=t["bg_root"]
                ).pack(side=tk.LEFT, padx=(0, 9))
            except Exception:
                pass

    tk.Label(
        brand_wrap,
        text=APP_NAME,
        bg=t["bg_root"],
        fg=t["text_primary"],
        font=("Segoe UI", 13, "bold"),
    ).pack(side=tk.LEFT)

    tk.Label(
        brand_wrap,
        text=APP_VERSION,
        bg=t["bg_root"],
        fg=t["text_muted"],
        font=("Segoe UI", 9),
    ).pack(side=tk.LEFT, padx=(6, 16), pady=(2, 0))

    # Dấu chấm trạng thái trực tiếp (tối giản, không viền hộp)
    app.lock_badge_lbl = tk.Label(
        brand_wrap,
        text="○ Sẵn sàng",
        bg=t["bg_root"],
        fg=t["text_secondary"],
        font=("Segoe UI", 9),
    )
    app.lock_badge_lbl.pack(side=tk.LEFT, padx=(0, 14))

    if win32_api.is_running_as_admin():
        tk.Label(
            brand_wrap,
            text="Admin",
            bg=t["success_bg"],
            fg=t["success_light"],
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=2,
        ).pack(side=tk.LEFT)
    else:
        make_button(
            brand_wrap,
            "Chạy Admin",
            app._elevate_admin,
            variant="card_subtle",
            font_size=8,
            padx=9,
            pady=3,
        ).pack(side=tk.LEFT)

    # Nhóm phải: Tìm kiếm + Quét lại
    search_wrap = tk.Frame(header, bg=t["bg_root"])
    search_wrap.pack(side=tk.RIGHT)

    search_box = make_search_box(search_wrap, app.search_var, width=22)
    search_box.pack(side=tk.LEFT, padx=(0, 8))

    make_button(
        search_wrap,
        "Quét lại",
        app.refresh_all,
        variant="secondary",
        font_size=8,
        padx=11,
        pady=5,
        icon="refresh",
        icon_color=t["text_secondary"],
        icon_size=12,
    ).pack(side=tk.LEFT)

    tk.Frame(header_outer, bg=t["border"], height=1).pack(fill=tk.X)

    # =========================================================================
    # 3. FOOTER ACTION BAR (pack BOTTOM trước, actions pack RIGHT trước)
    # =========================================================================
    footer_outer = tk.Frame(root, bg=t["bg_root"])
    footer_outer.pack(fill=tk.X, side=tk.BOTTOM)

    tk.Frame(footer_outer, bg=t["border"], height=1).pack(fill=tk.X)

    footer = tk.Frame(footer_outer, bg=t["bg_root"], padx=22, pady=11)
    footer.pack(fill=tk.X)

    actions = tk.Frame(footer, bg=t["bg_root"])
    actions.pack(side=tk.RIGHT, padx=(12, 0))

    app.edit_btn = make_button(
        actions,
        "Sửa vách ngăn",
        app.open_divider_editor,
        variant="secondary",
        font_size=9,
        padx=12,
        pady=6,
    )
    app.edit_btn.pack(side=tk.LEFT, padx=(0, 7))

    app.tile_only_btn = make_button(
        actions,
        "Chỉ chia",
        lambda: app.apply_tiling(lock=False),
        variant="secondary",
        font_size=9,
        padx=12,
        pady=6,
    )
    app.tile_only_btn.pack(side=tk.LEFT, padx=(0, 7))

    app.apply_btn = make_button(
        actions,
        "Chia & Khóa",
        lambda: app.apply_tiling(lock=True),
        variant="primary",
        bold=True,
        font_size=9,
        padx=16,
        pady=6,
    )
    app.apply_btn.pack(side=tk.LEFT, padx=(0, 7))

    app.unlock_btn = make_button(
        actions,
        "Mở khóa",
        app.unlock_all,
        variant="danger",
        bold=True,
        font_size=9,
        padx=12,
        pady=6,
        state=tk.DISABLED,
    )
    app.unlock_btn.pack(side=tk.LEFT)

    status_col = tk.Frame(footer, bg=t["bg_root"])
    status_col.pack(side=tk.LEFT, fill=tk.X, expand=True)

    status_top = tk.Frame(status_col, bg=t["bg_root"])
    status_top.pack(fill=tk.X)

    app.status_dot_lbl = tk.Label(
        status_top,
        text="●",
        bg=t["bg_root"],
        fg=t["text_muted"],
        font=("Segoe UI", 7),
    )
    app.status_dot_lbl.pack(side=tk.LEFT, padx=(0, 6))

    tk.Label(
        status_top,
        textvariable=app.status_var,
        bg=t["bg_root"],
        fg=t["text_secondary"],
        font=("Segoe UI", 9),
        width=1,
        anchor=tk.W,
        justify=tk.LEFT,
    ).pack(side=tk.LEFT, fill=tk.X, expand=True)

    hint_row = tk.Frame(status_col, bg=t["bg_root"])
    hint_row.pack(fill=tk.X, pady=(2, 0))

    tk.Label(
        hint_row,
        text="Khẩn cấp: Ctrl+Alt+Shift+R  ·  Chuột phải icon khay để mở menu nhanh",
        bg=t["bg_root"],
        fg=t["text_muted"],
        font=("Segoe UI", 8),
        width=1,
        anchor=tk.W,
    ).pack(fill=tk.X)

    # =========================================================================
    # 2. MAIN BODY: Bảng mở thoáng (trái) | Inspector phẳng 1 bề mặt (phải)
    # =========================================================================
    body = tk.Frame(root, bg=t["bg_root"])
    body.pack(fill=tk.BOTH, expand=True)

    # --- CỘT PHẢI: SINGLE-SURFACE INSPECTOR (1 đường kẻ dọc mảnh, cuộn an toàn) ---
    right_outer = tk.Frame(body, bg=t["bg_surface"], width=326)
    right_outer.pack(side=tk.RIGHT, fill=tk.Y)
    right_outer.pack_propagate(False)

    tk.Frame(body, bg=t["border"], width=1).pack(side=tk.RIGHT, fill=tk.Y)

    sb_canvas = tk.Canvas(
        right_outer,
        bg=t["bg_surface"],
        highlightthickness=0,
        bd=0,
        width=316,
    )
    sb_vscroll = ttk.Scrollbar(right_outer, orient=tk.VERTICAL, command=sb_canvas.yview)
    sb_inner = tk.Frame(sb_canvas, bg=t["bg_surface"], padx=20, pady=15)

    sb_window_id = sb_canvas.create_window((0, 0), window=sb_inner, anchor=tk.NW)
    sb_canvas.configure(yscrollcommand=sb_vscroll.set)
    sb_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def _sync_sidebar_scroll(_e=None) -> None:
        try:
            sb_canvas.configure(scrollregion=sb_canvas.bbox("all"))
            req_h = sb_inner.winfo_reqheight()
            vis_h = sb_canvas.winfo_height()
            if req_h > vis_h > 10:
                if not sb_vscroll.winfo_ismapped():
                    sb_vscroll.pack(side=tk.RIGHT, fill=tk.Y)
            else:
                if sb_vscroll.winfo_ismapped():
                    sb_vscroll.pack_forget()
                sb_canvas.yview_moveto(0)
        except tk.TclError:
            pass

    def _on_sb_canvas_cfg(event: tk.Event) -> None:
        try:
            sb_canvas.itemconfigure(sb_window_id, width=event.width)
            _sync_sidebar_scroll()
        except tk.TclError:
            pass

    def _on_sb_wheel(event: tk.Event) -> None:
        try:
            if not sb_vscroll.winfo_ismapped():
                return
            w_cls = event.widget.winfo_class() if event.widget else ""
            if w_cls in ("TCombobox", "Listbox", "TSpinbox"):
                return
            rx = right_outer.winfo_rootx()
            ry = right_outer.winfo_rooty()
            rw = right_outer.winfo_width()
            rh = right_outer.winfo_height()
            if rx <= event.x_root <= (rx + rw) and ry <= event.y_root <= (ry + rh):
                sb_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        except tk.TclError:
            pass

    sb_inner.bind("<Configure>", _sync_sidebar_scroll)
    sb_canvas.bind("<Configure>", _on_sb_canvas_cfg)
    root.bind("<MouseWheel>", _on_sb_wheel, add="+")

    # ---- SECTION 1: BỐ CỤC ----
    tk.Label(
        sb_inner,
        text="BỐ CỤC",
        bg=t["bg_surface"],
        fg=t["text_muted"],
        font=("Segoe UI", 7, "bold"),
    ).pack(anchor=tk.W, pady=(0, 6))

    tk.Label(
        sb_inner,
        text="Màn hình đích",
        bg=t["bg_surface"],
        fg=t["text_secondary"],
        font=("Segoe UI", 8),
    ).pack(anchor=tk.W)
    app.monitor_combo = ttk.Combobox(
        sb_inner, textvariable=app.monitor_var, state="readonly"
    )
    app.monitor_combo.pack(fill=tk.X, pady=(2, 8))
    app.monitor_combo.bind(
        "<<ComboboxSelected>>", lambda _: app._on_monitor_mode_changed()
    )

    tk.Label(
        sb_inner,
        text="Mẫu chia vùng",
        bg=t["bg_surface"],
        fg=t["text_secondary"],
        font=("Segoe UI", 8),
    ).pack(anchor=tk.W)
    app.preset_combo = ttk.Combobox(
        sb_inner, textvariable=app.preset_var, state="readonly"
    )
    app.preset_combo.pack(fill=tk.X, pady=(2, 8))
    app.preset_combo.bind(
        "<<ComboboxSelected>>", lambda _: app._on_preset_combo_selected()
    )

    gap_row = tk.Frame(sb_inner, bg=t["bg_surface"])
    gap_row.pack(fill=tk.X, pady=(0, 6))

    gap_left = tk.Frame(gap_row, bg=t["bg_surface"])
    gap_left.pack(side=tk.LEFT)
    tk.Label(
        gap_left,
        text="Khe hở",
        bg=t["bg_surface"],
        fg=t["text_secondary"],
        font=("Segoe UI", 8),
    ).pack(side=tk.LEFT, padx=(0, 5))
    ttk.Spinbox(gap_left, from_=0, to=32, textvariable=app.gap_var, width=4).pack(
        side=tk.LEFT
    )

    gap_right = tk.Frame(gap_row, bg=t["bg_surface"])
    gap_right.pack(side=tk.RIGHT)
    tk.Label(
        gap_right,
        text="Tỉ lệ:",
        bg=t["bg_surface"],
        fg=t["text_secondary"],
        font=("Segoe UI", 8),
    ).pack(side=tk.LEFT, padx=(0, 5))
    app.screen_target_combo = ttk.Combobox(
        gap_right, textvariable=app.screen_target_var, state="readonly", width=9
    )
    app.screen_target_combo.pack(side=tk.LEFT)
    app.screen_target_combo.bind(
        "<<ComboboxSelected>>", lambda _: app._refresh_screen_pattern_suggestions()
    )

    pat_row = tk.Frame(sb_inner, bg=t["bg_surface"])
    pat_row.pack(fill=tk.X)
    app.screen_orient_combo = ttk.Combobox(
        pat_row,
        textvariable=app.screen_orient_var,
        values=["Theo Hàng", "Theo Cột"],
        state="readonly",
        width=10,
    )
    app.screen_orient_combo.pack(side=tk.LEFT, padx=(0, 6))

    app.screen_pattern_combo = ttk.Combobox(
        pat_row, textvariable=app.screen_pattern_var, width=6
    )
    app.screen_pattern_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))

    make_button(
        pat_row,
        "Áp",
        app.apply_custom_screen_pattern,
        variant="secondary",
        font_size=8,
        padx=10,
        pady=4,
    ).pack(side=tk.RIGHT)

    tk.Frame(sb_inner, bg=t["border"], height=1).pack(fill=tk.X, pady=13)

    # ---- SECTION 2: WORKSPACE PRESET ----
    tk.Label(
        sb_inner,
        text="WORKSPACE PRESET",
        bg=t["bg_surface"],
        fg=t["text_muted"],
        font=("Segoe UI", 7, "bold"),
    ).pack(anchor=tk.W, pady=(0, 6))

    app.saved_preset_combo = ttk.Combobox(
        sb_inner, textvariable=app.saved_preset_var, state="readonly"
    )
    app.saved_preset_combo.pack(fill=tk.X, pady=(0, 8))

    preset_btns = tk.Frame(sb_inner, bg=t["bg_surface"])
    preset_btns.pack(fill=tk.X)

    app.load_preset_btn = make_button(
        preset_btns,
        "Nạp & Khóa",
        app.load_and_lock_preset,
        variant="accent",
        bold=True,
        font_size=8,
        padx=12,
        pady=4,
    )
    app.load_preset_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))

    make_button(
        preset_btns,
        "Lưu",
        app.save_current_preset,
        variant="secondary",
        font_size=8,
        padx=11,
        pady=4,
    ).pack(side=tk.LEFT, padx=(0, 6))

    app.delete_preset_btn = make_button(
        preset_btns,
        "Xóa",
        app.delete_selected_preset,
        variant="danger_subtle",
        font_size=8,
        padx=10,
        pady=4,
    )
    app.delete_preset_btn.pack(side=tk.LEFT)

    tk.Frame(sb_inner, bg=t["border"], height=1).pack(fill=tk.X, pady=13)

    # ---- SECTION 3: KHIÊN CHỈ XEM & TÙY CHỌN ----
    tk.Label(
        sb_inner,
        text="KHIÊN CHỈ XEM & TÙY CHỌN",
        bg=t["bg_surface"],
        fg=t["text_muted"],
        font=("Segoe UI", 7, "bold"),
    ).pack(anchor=tk.W, pady=(0, 5))

    app.shield_mon_row = tk.Frame(sb_inner, bg=t["bg_surface"])
    app.shield_mon_row.pack(fill=tk.X, pady=(0, 6))

    app.freeze_chk = ttk.Checkbutton(
        sb_inner,
        text="Khóa bố cục (chống co kéo)",
        variable=app.layout_frozen_var,
        command=app._on_freeze_checkbox_toggled,
    )
    app.freeze_chk.pack(anchor=tk.W, pady=(0, 2))

    ttk.Checkbutton(
        sb_inner,
        text="Tự thêm ô khi mở app mới",
        variable=app.auto_add_var,
        command=app._on_auto_add_checkbox_toggled,
    ).pack(anchor=tk.W, pady=(0, 2))

    ttk.Checkbutton(
        sb_inner,
        text="Hiện thanh điều khiển nổi",
        variable=app.show_floating_pill_var,
        command=app._on_floating_pill_checkbox_toggled,
    ).pack(anchor=tk.W, pady=(0, 2))

    ttk.Checkbutton(
        sb_inner,
        text="Tự thu khay khi khóa",
        variable=app.auto_minimize_var,
    ).pack(anchor=tk.W, pady=(0, 2))

    ttk.Checkbutton(
        sb_inner,
        text="Tự ẩn bảng chính khi di chuột ra xa",
        variable=app.auto_hide_panel_var,
        command=app._on_auto_hide_toggled,
    ).pack(anchor=tk.W, pady=(0, 2))

    ttk.Checkbutton(
        sb_inner,
        text="Khởi động cùng Windows",
        variable=app.autostart_var,
        command=app._toggle_autostart,
    ).pack(anchor=tk.W)

    tk.Frame(sb_inner, bg=t["border"], height=1).pack(fill=tk.X, pady=(14, 10))

    # Box Logo tác giả CLV (đồng bộ kiểu CNC LAN Transfer)
    author_box = tk.Frame(
        sb_inner,
        bg=t["bg_surface"],
        highlightbackground=t.get("danger_border", "#8F2330"),
        highlightthickness=1,
        padx=12,
        pady=7,
        cursor="hand2",
    )
    author_box.pack(fill=tk.X)

    author_inner = tk.Frame(author_box, bg=t["bg_surface"], cursor="hand2")
    author_inner.pack(anchor=tk.CENTER)

    app.logo_clv_photo = None
    logo_path = app._find_resource_path(os.path.join("assets", "logo_clv_dark.png"))
    if not logo_path or not os.path.exists(logo_path):
        logo_path = app._find_resource_path(os.path.join("assets", "logo_clv.png"))
    lbl_logo = None
    if (
        HAS_PIL
        and Image is not None
        and ImageTk is not None
        and logo_path
        and os.path.exists(logo_path)
    ):
        try:
            img = Image.open(logo_path).convert("RGBA")
            img.thumbnail((54, 54), Image.Resampling.LANCZOS)
            app.logo_clv_photo = ImageTk.PhotoImage(img)
            lbl_logo = tk.Label(
                author_inner,
                image=app.logo_clv_photo,
                bg=t["bg_surface"],
                cursor="hand2",
            )
            lbl_logo.pack(side=tk.LEFT, padx=(0, 10))
        except Exception:
            pass

    author_text = tk.Frame(author_inner, bg=t["bg_surface"], cursor="hand2")
    author_text.pack(side=tk.LEFT)

    lbl_author = tk.Label(
        author_text,
        text="Tạo bởi CLV",
        bg=t["bg_surface"],
        fg="#F87171",
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        anchor=tk.W,
    )
    lbl_author.pack(anchor=tk.W)

    lbl_zalo = tk.Label(
        author_text,
        text="0394096677",
        bg=t["bg_surface"],
        fg=t["text_secondary"],
        font=("Consolas", 9),
        cursor="hand2",
        anchor=tk.W,
    )
    lbl_zalo.pack(anchor=tk.W)

    bind_widgets = [author_box, author_inner, author_text, lbl_author, lbl_zalo]
    if lbl_logo is not None:
        bind_widgets.append(lbl_logo)
    for w in bind_widgets:
        w.bind("<Button-1>", lambda _e: app._open_author_zalo())

    # --- CỘT TRÁI: UNDERLINE TABS + BẢNG MỞ THOÁNG ---
    left_col = tk.Frame(body, bg=t["bg_root"], padx=22, pady=12)
    left_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    # Underline filter tabs + liên kết chữ Chọn hết / Bỏ chọn
    subbar = tk.Frame(left_col, bg=t["bg_root"])
    subbar.pack(fill=tk.X)

    app.filter_chip_btns = {}
    app.filter_tab_lines = {}
    for key, label in [
        ("all", "Tất cả"),
        ("selected", "Đã chọn"),
        ("free", "Tự do"),
    ]:
        is_active = key == app.table_filter_mode
        tcol = tk.Frame(subbar, bg=t["bg_root"])
        tcol.pack(side=tk.LEFT, padx=(0, 20))
        tab_btn = tk.Button(
            tcol,
            text=label,
            command=lambda m=key: app._set_table_filter(m),
            bg=t["bg_root"],
            fg=t["text_primary"] if is_active else t["text_muted"],
            activebackground=t["bg_root"],
            activeforeground=t["text_primary"],
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            padx=1,
            pady=6,
            font=("Segoe UI", 9, "bold" if is_active else "normal"),
            cursor="hand2",
        )
        tab_btn.pack()
        line = tk.Frame(
            tcol, bg=t["accent"] if is_active else t["bg_root"], height=2
        )
        line.pack(fill=tk.X)
        app.filter_chip_btns[key] = tab_btn
        app.filter_tab_lines[key] = line

    # Liên kết chữ nhẹ bên phải thanh tab
    clear_lbl = tk.Label(
        subbar,
        text="Bỏ chọn",
        bg=t["bg_root"],
        fg=t["text_muted"],
        font=("Segoe UI", 8),
        cursor="hand2",
        pady=6,
    )
    clear_lbl.pack(side=tk.RIGHT, padx=(14, 0))
    clear_lbl.bind("<Button-1>", lambda _e: app.clear_selection())
    clear_lbl.bind("<Enter>", lambda _e: clear_lbl.configure(fg=t["text_primary"]))
    clear_lbl.bind("<Leave>", lambda _e: clear_lbl.configure(fg=t["text_muted"]))

    sel_all_lbl = tk.Label(
        subbar,
        text="Chọn hết",
        bg=t["bg_root"],
        fg=t["text_secondary"],
        font=("Segoe UI", 8),
        cursor="hand2",
        pady=6,
    )
    sel_all_lbl.pack(side=tk.RIGHT)
    sel_all_lbl.bind("<Button-1>", lambda _e: app.select_all_visible())
    sel_all_lbl.bind("<Enter>", lambda _e: sel_all_lbl.configure(fg=t["text_primary"]))
    sel_all_lbl.bind("<Leave>", lambda _e: sel_all_lbl.configure(fg=t["text_secondary"]))

    app.count_label = tk.Label(
        subbar,
        text="Đã chọn: 0 ô",
        bg=t["bg_root"],
        fg=t["text_muted"],
        font=("Segoe UI", 8),
        pady=6,
    )
    app.count_label.pack(side=tk.RIGHT, padx=(0, 16))

    tk.Frame(left_col, bg=t["border"], height=1).pack(fill=tk.X)

    # Thanh thao tác dưới bảng (pack BOTTOM trước để không bị đẩy tràn)
    order_bar = tk.Frame(left_col, bg=t["bg_root"], pady=8)
    order_bar.pack(side=tk.BOTTOM, fill=tk.X)
    tk.Frame(left_col, bg=t["border"], height=1).pack(side=tk.BOTTOM, fill=tk.X)

    order_btns = tk.Frame(order_bar, bg=t["bg_root"])
    order_btns.pack(side=tk.LEFT)

    make_button(
        order_btns,
        "↑ Lên",
        lambda: app.move_slot(-1),
        variant="subtle",
        font_size=8,
        padx=9,
        pady=4,
    ).pack(side=tk.LEFT, padx=(0, 6))

    make_button(
        order_btns,
        "↓ Xuống",
        lambda: app.move_slot(1),
        variant="subtle",
        font_size=8,
        padx=9,
        pady=4,
    ).pack(side=tk.LEFT, padx=(0, 6))

    app.swap_mon_btn = make_button(
        order_btns,
        "⇄ Đổi màn",
        app._cycle_focused_window_monitor,
        variant="subtle",
        font_size=8,
        padx=9,
        pady=4,
    )
    app.swap_mon_btn.pack(side=tk.LEFT, padx=(0, 6))

    app.clear_free_btn = make_button(
        order_btns,
        "Bỏ tự do hết",
        app.clear_all_free_move_processes,
        variant="warning",
        font_size=8,
        padx=9,
        pady=4,
        state=tk.DISABLED,
    )
    app.clear_free_btn.pack(side=tk.LEFT)

    tray_link = tk.Label(
        order_bar,
        text="Thu khay",
        bg=t["bg_root"],
        fg=t["text_muted"],
        font=("Segoe UI", 8),
        cursor="hand2",
    )
    tray_link.pack(side=tk.RIGHT, padx=(12, 0))
    tray_link.bind("<Button-1>", lambda _e: app._hide_to_tray())
    tray_link.bind("<Enter>", lambda _e: tray_link.configure(fg=t["text_primary"]))
    tray_link.bind("<Leave>", lambda _e: tray_link.configure(fg=t["text_muted"]))

    tk.Label(
        order_bar,
        text="Click Khóa / Tự do · Chuột phải",
        bg=t["bg_root"],
        fg=t["text_muted"],
        font=("Segoe UI", 8),
        width=1,
        anchor=tk.E,
    ).pack(side=tk.RIGHT, fill=tk.X, expand=True)

    # Bảng cửa sổ phẳng không viền bao ngoài, giữ cột icon app (#0)
    tree_wrap = tk.Frame(left_col, bg=t["bg_root"])
    tree_wrap.pack(fill=tk.BOTH, expand=True, pady=(2, 0))

    columns = ("check", "free", "slot", "mon", "process", "title", "state")
    app.tree = ttk.Treeview(
        tree_wrap,
        columns=columns,
        show="tree headings" if HAS_PIL else "headings",
        selectmode="browse",
    )
    if HAS_PIL:
        app.tree.heading("#0", text="")
        app.tree.column("#0", width=40, minwidth=36, anchor=tk.CENTER, stretch=False)

    app.tree.heading("check", text="KHÓA")
    app.tree.heading("free", text="TỰ DO")
    app.tree.heading("slot", text="Ô")
    app.tree.heading("mon", text="MÀN")
    app.tree.heading("process", text="PHẦN MỀM")
    app.tree.heading("title", text="CỬA SỔ / TÀI LIỆU")
    app.tree.heading("state", text="TRẠNG THÁI")

    app.tree.column("check", width=54, minwidth=48, anchor=tk.CENTER, stretch=False)
    app.tree.column("free", width=60, minwidth=54, anchor=tk.CENTER, stretch=False)
    app.tree.column("slot", width=44, minwidth=38, anchor=tk.CENTER, stretch=False)
    app.tree.column("mon", width=60, minwidth=52, anchor=tk.CENTER, stretch=False)
    app.tree.column("process", width=130, minwidth=92, anchor=tk.W, stretch=False)
    app.tree.column("title", width=130, minwidth=100, anchor=tk.W, stretch=True)
    app.tree.column("state", width=90, minwidth=78, anchor=tk.CENTER, stretch=False)

    app.tree.tag_configure("selected", background=t["bg_selected"], foreground=t["text_primary"])
    app.tree.tag_configure("free_move", background=t["bg_free_move"], foreground=t["warning_text"])
    app.tree.tag_configure("minimized", background=t["bg_minimized"], foreground=t["text_muted"])
    app.tree.tag_configure("even", background=t["bg_root"], foreground=t["text_primary"])
    app.tree.tag_configure("odd", background=t["bg_row_alt"], foreground=t["text_primary"])

    app.tree.bind("<ButtonRelease-1>", app._on_tree_click)
    app.tree.bind("<Double-1>", app._on_tree_double_click)
    app.tree.bind("<space>", app._on_space_toggle)
    app.tree.bind("<Button-3>", lambda e: _open_tree_context_menu(app, e))

    tree_sb = ttk.Scrollbar(tree_wrap, orient=tk.VERTICAL, command=app.tree.yview)
    app.tree.configure(yscrollcommand=tree_sb.set)
    app.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    tree_sb.pack(side=tk.RIGHT, fill=tk.Y)


def _open_tree_context_menu(app, event: tk.Event) -> None:
    """Menu chuột phải trực tiếp trên từng dòng trong bảng cửa sổ."""
    item_id = app.tree.identify_row(event.y)
    if not item_id:
        return
    app.tree.focus(item_id)
    app.tree.selection_set(item_id)
    hwnd = int(item_id)
    win = app.window_map.get(hwnd)
    if win is None:
        return

    t = THEME
    old_menu = getattr(app, "_row_context_menu", None)
    if old_menu is not None:
        try:
            old_menu.destroy()
        except Exception:
            pass
    menu = tk.Menu(
        app.root,
        tearoff=0,
        bg=t["bg_surface"],
        fg=t["text_primary"],
        activebackground=t["accent"],
        activeforeground="#FFFFFF",
        bd=1,
        font=("Segoe UI", 9),
    )
    app._row_context_menu = menu
    is_sel = hwnd in app.selected_hwnds
    is_free_win = hwnd in app.free_move_hwnds
    is_free_proc = app._is_process_free_move(win.process_name)

    menu.add_command(
        label="Bỏ chọn khóa cửa sổ này" if is_sel else "Chọn khóa cửa sổ này",
        command=lambda h=hwnd: app._toggle_hwnd(h),
    )
    menu.add_command(
        label=(
            "Tắt Tự do cho riêng cửa sổ này"
            if (is_free_win or is_free_proc)
            else "Bật Tự do cho riêng cửa sổ này"
        ),
        command=lambda h=hwnd: app.toggle_free_move_window(h),
    )
    menu.add_command(
        label=(
            f"Tắt Tự do cho cả phần mềm ({win.process_name})"
            if is_free_proc
            else f"Bật Tự do cho cả phần mềm ({win.process_name})"
        ),
        command=lambda p=win.process_name: app.toggle_free_move_process(p),
    )
    if is_sel:
        menu.add_separator()
        menu.add_command(label="Đẩy thứ tự lên", command=lambda: app.move_slot(-1))
        menu.add_command(label="Đẩy thứ tự xuống", command=lambda: app.move_slot(1))
        if app._is_multi_monitor_mode():
            menu.add_command(
                label="Chuyển sang màn hình khác",
                command=lambda h=hwnd: app._cycle_window_monitor(h),
            )

    try:
        menu.tk_popup(event.x_root, event.y_root)
    finally:
        menu.grab_release()
