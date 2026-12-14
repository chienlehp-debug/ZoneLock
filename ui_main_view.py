import os
import tkinter as tk
from tkinter import ttk
from typing import Dict

try:
    from PIL import Image, ImageTk

    HAS_PIL = True
except Exception:
    HAS_PIL = False

from ui_theme import THEME, make_button, make_card
from version import APP_NAME, APP_VERSION
import win32_api


def build_main_ui(app) -> None:
    """
    Xây dựng giao diện chính ZoneLock v3.0 theo phong cách Dark Modern Slate 3 vùng:
    1. Top Header Bar: Thương hiệu + Badge trạng thái trực tiếp + Admin + Lọc nhanh
    2. Main Split Body: Danh sách cửa sổ rộng bên trái (có cột Khóa & Tự do) + Sidebar Card gọn bên phải
    3. Bottom Footer Bar: Trạng thái hệ thống + Bộ nút hành động phân cấp màu rõ ràng
    """
    t = THEME
    root = app.root
    root.configure(bg=t["bg_root"])

    # =========================================================================
    # 1. HEADER BAR
    # =========================================================================
    header_outer = tk.Frame(root, bg=t["bg_surface"])
    header_outer.pack(fill=tk.X, side=tk.TOP)

    header = tk.Frame(header_outer, bg=t["bg_surface"], padx=14, pady=9)
    header.pack(fill=tk.X)

    # Nhóm trái: Icon + Tên + Version + Badge trạng thái + Quyền Admin
    brand_wrap = tk.Frame(header, bg=t["bg_surface"])
    brand_wrap.pack(side=tk.LEFT)

    app._header_icon_photo = None
    if HAS_PIL:
        icon_src = app.icon_png_path or app.icon_path
        if icon_src and os.path.isfile(icon_src):
            try:
                im = Image.open(icon_src).convert("RGBA").resize(
                    (26, 26), Image.Resampling.LANCZOS
                )
                app._header_icon_photo = ImageTk.PhotoImage(im)
                tk.Label(
                    brand_wrap, image=app._header_icon_photo, bg=t["bg_surface"]
                ).pack(side=tk.LEFT, padx=(0, 8))
            except Exception:
                pass

    tk.Label(
        brand_wrap,
        text=APP_NAME,
        bg=t["bg_surface"],
        fg=t["text_primary"],
        font=("Segoe UI", 13, "bold"),
    ).pack(side=tk.LEFT)

    tk.Label(
        brand_wrap,
        text=f"v{APP_VERSION}",
        bg=t["accent_soft"],
        fg=t["accent_light"],
        font=("Segoe UI", 8, "bold"),
        padx=6,
        pady=2,
    ).pack(side=tk.LEFT, padx=(7, 10))

    app.lock_badge_lbl = tk.Label(
        brand_wrap,
        text="○ SẴN SÀNG",
        bg=t["bg_hover"],
        fg=t["text_secondary"],
        font=("Segoe UI", 8, "bold"),
        padx=9,
        pady=3,
    )
    app.lock_badge_lbl.pack(side=tk.LEFT, padx=(0, 8))

    if win32_api.is_running_as_admin():
        tk.Label(
            brand_wrap,
            text="🛡 Admin ✓",
            bg=t["success_bg"],
            fg=t["success_light"],
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=3,
        ).pack(side=tk.LEFT)
    else:
        make_button(
            brand_wrap,
            "🛡 Chạy Admin",
            app._elevate_admin,
            variant="warning",
            bold=True,
            font_size=8,
            padx=8,
            pady=2,
        ).pack(side=tk.LEFT)

    # Nhóm phải: Tìm kiếm + Nút thao tác nhanh
    search_wrap = tk.Frame(header, bg=t["bg_surface"])
    search_wrap.pack(side=tk.RIGHT)

    tk.Label(
        search_wrap,
        text="🔍",
        bg=t["bg_surface"],
        fg=t["text_secondary"],
        font=("Segoe UI", 10),
    ).pack(side=tk.LEFT, padx=(0, 4))

    search_ent = ttk.Entry(search_wrap, textvariable=app.search_var, width=22)
    search_ent.pack(side=tk.LEFT, padx=(0, 10))

    make_button(
        search_wrap,
        "Chọn hết",
        app.select_all_visible,
        variant="subtle",
        font_size=8,
        padx=9,
        pady=4,
    ).pack(side=tk.LEFT, padx=(0, 5))

    make_button(
        search_wrap,
        "Bỏ chọn",
        app.clear_selection,
        variant="subtle",
        font_size=8,
        padx=9,
        pady=4,
    ).pack(side=tk.LEFT, padx=(0, 5))

    make_button(
        search_wrap,
        "↻ Quét lại (F5)",
        app.refresh_all,
        variant="secondary",
        bold=True,
        font_size=8,
        padx=10,
        pady=4,
    ).pack(side=tk.LEFT)

    tk.Frame(header_outer, bg=t["border"], height=1).pack(fill=tk.X)

    # =========================================================================
    # 3. FOOTER ACTION BAR (pack BOTTOM trước để body chiếm trọn phần giữa)
    # =========================================================================
    footer_outer = tk.Frame(root, bg=t["bg_surface"])
    footer_outer.pack(fill=tk.X, side=tk.BOTTOM)

    tk.Frame(footer_outer, bg=t["border"], height=1).pack(fill=tk.X)

    footer = tk.Frame(footer_outer, bg=t["bg_surface"], padx=14, pady=9)
    footer.pack(fill=tk.X)

    status_col = tk.Frame(footer, bg=t["bg_surface"])
    status_col.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 12))

    tk.Label(
        status_col,
        textvariable=app.status_var,
        bg=t["bg_surface"],
        fg=t["text_primary"],
        font=("Segoe UI", 9),
        width=1,
        anchor=tk.W,
        justify=tk.LEFT,
    ).pack(fill=tk.X)

    tk.Label(
        status_col,
        text="Mở khóa khẩn: Ctrl+Alt+Shift+R  •  Điều khiển nhanh: Chuột phải icon Taskbar",
        bg=t["bg_surface"],
        fg=t["text_muted"],
        font=("Segoe UI", 8),
        width=1,
        anchor=tk.W,
    ).pack(fill=tk.X, pady=(1, 0))

    actions = tk.Frame(footer, bg=t["bg_surface"])
    actions.pack(side=tk.RIGHT)

    make_button(
        actions,
        "Thu xuống khay",
        app._hide_to_tray,
        variant="subtle",
        font_size=9,
        padx=10,
        pady=6,
    ).pack(side=tk.LEFT, padx=(0, 6))

    app.edit_btn = make_button(
        actions,
        "📐 Sửa vách ngăn",
        app.open_divider_editor,
        variant="secondary",
        font_size=9,
        padx=11,
        pady=6,
    )
    app.edit_btn.pack(side=tk.LEFT, padx=(0, 6))

    app.tile_only_btn = make_button(
        actions,
        "Chỉ chia",
        lambda: app.apply_tiling(lock=False),
        variant="secondary",
        font_size=9,
        padx=11,
        pady=6,
    )
    app.tile_only_btn.pack(side=tk.LEFT, padx=(0, 6))

    app.apply_btn = make_button(
        actions,
        "🔒 Chia & Khóa cứng",
        lambda: app.apply_tiling(lock=True),
        variant="primary",
        bold=True,
        font_size=9,
        padx=14,
        pady=6,
    )
    app.apply_btn.pack(side=tk.LEFT, padx=(0, 6))

    app.unlock_btn = make_button(
        actions,
        "🔓 Mở khóa",
        app.unlock_all,
        variant="danger",
        bold=True,
        font_size=9,
        padx=12,
        pady=6,
        state=tk.DISABLED,
    )
    app.unlock_btn.pack(side=tk.LEFT)

    # =========================================================================
    # 2. MAIN 2-COLUMN BODY (Trái: Danh sách cửa sổ | Phải: Sidebar Card)
    # =========================================================================
    body = tk.Frame(root, bg=t["bg_root"], padx=12, pady=10)
    body.pack(fill=tk.BOTH, expand=True)

    # --- CỘT TRÁI: QUẢN LÝ CỬA SỔ ---
    left_col = tk.Frame(body, bg=t["bg_root"])
    left_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 12))

    # Thanh chip lọc nhanh + đếm số lượng
    subbar = tk.Frame(left_col, bg=t["bg_root"])
    subbar.pack(fill=tk.X, pady=(0, 7))

    app.filter_chip_btns: Dict[str, tk.Button] = {}
    for key, label in [
        ("all", "Tất cả"),
        ("selected", "☑ Đã chọn khóa"),
        ("free", "🕊 Di chuyển tự do"),
    ]:
        is_active = key == app.table_filter_mode
        chip = make_button(
            subbar,
            label,
            lambda m=key: app._set_table_filter(m),
            variant="chip_active" if is_active else "chip",
            bold=is_active,
            font_size=8,
            padx=9,
            pady=3,
        )
        chip.pack(side=tk.LEFT, padx=(0, 6))
        app.filter_chip_btns[key] = chip

    app.count_label = tk.Label(
        subbar,
        text="Đã chọn: 0 ô",
        bg=t["bg_root"],
        fg=t["accent_light"],
        font=("Segoe UI", 9, "bold"),
    )
    app.count_label.pack(side=tk.RIGHT)

    # Khung bảng Treeview có viền rõ nét
    tree_card = tk.Frame(
        left_col,
        bg=t["bg_surface"],
        highlightbackground=t["border"],
        highlightthickness=1,
    )
    tree_card.pack(fill=tk.BOTH, expand=True)

    columns = ("check", "free", "slot", "mon", "process", "title", "state")
    app.tree = ttk.Treeview(
        tree_card,
        columns=columns,
        show="tree headings" if HAS_PIL else "headings",
        selectmode="browse",
    )
    if HAS_PIL:
        app.tree.heading("#0", text="Icon")
        app.tree.column("#0", width=46, anchor=tk.CENTER, stretch=False)

    app.tree.heading("check", text="Khóa")
    app.tree.heading("free", text="Tự do")
    app.tree.heading("slot", text="Ô")
    app.tree.heading("mon", text="Màn")
    app.tree.heading("process", text="Phần mềm")
    app.tree.heading("title", text="Tiêu đề cửa sổ / Tên file")
    app.tree.heading("state", text="Trạng thái")

    app.tree.column("check", width=48, minwidth=44, anchor=tk.CENTER, stretch=False)
    app.tree.column("free", width=52, minwidth=48, anchor=tk.CENTER, stretch=False)
    app.tree.column("slot", width=40, minwidth=36, anchor=tk.CENTER, stretch=False)
    app.tree.column("mon", width=58, minwidth=52, anchor=tk.CENTER, stretch=False)
    app.tree.column("process", width=124, minwidth=90, anchor=tk.W, stretch=False)
    app.tree.column("title", width=120, minwidth=100, anchor=tk.W, stretch=True)
    app.tree.column("state", width=80, minwidth=72, anchor=tk.CENTER, stretch=False)

    app.tree.tag_configure("selected", background=t["bg_selected"], foreground="#FFFFFF")
    app.tree.tag_configure("free_move", background=t["bg_free_move"], foreground=t["warning_text"])
    app.tree.tag_configure("minimized", background=t["bg_minimized"], foreground=t["text_muted"])
    app.tree.tag_configure("even", background=t["bg_surface"], foreground=t["text_primary"])
    app.tree.tag_configure("odd", background=t["bg_row_alt"], foreground=t["text_primary"])

    app.tree.bind("<ButtonRelease-1>", app._on_tree_click)
    app.tree.bind("<Double-1>", app._on_tree_double_click)
    app.tree.bind("<space>", app._on_space_toggle)
    app.tree.bind("<Button-3>", lambda e: _open_tree_context_menu(app, e))

    tree_sb = ttk.Scrollbar(tree_card, orient=tk.VERTICAL, command=app.tree.yview)
    app.tree.configure(yscrollcommand=tree_sb.set)
    app.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    tree_sb.pack(side=tk.RIGHT, fill=tk.Y)

    # Thanh công cụ phụ dưới bảng (đẩy thứ tự, đổi màn, bỏ tự do)
    order_bar = tk.Frame(left_col, bg=t["bg_root"], pady=7)
    order_bar.pack(fill=tk.X)

    make_button(
        order_bar,
        "↑ Đẩy lên",
        lambda: app.move_slot(-1),
        variant="subtle",
        font_size=8,
        padx=9,
        pady=3,
    ).pack(side=tk.LEFT, padx=(0, 5))

    make_button(
        order_bar,
        "↓ Đẩy xuống",
        lambda: app.move_slot(1),
        variant="subtle",
        font_size=8,
        padx=9,
        pady=3,
    ).pack(side=tk.LEFT, padx=(0, 5))

    app.swap_mon_btn = make_button(
        order_bar,
        "⇄ Đổi màn (1↔2)",
        app._cycle_focused_window_monitor,
        variant="subtle",
        font_size=8,
        padx=9,
        pady=3,
    )
    app.swap_mon_btn.pack(side=tk.LEFT, padx=(0, 5))

    app.clear_free_btn = make_button(
        order_bar,
        "↺ Bỏ tự do hết",
        app.clear_all_free_move_processes,
        variant="warning",
        font_size=8,
        padx=9,
        pady=3,
        state=tk.DISABLED,
    )
    app.clear_free_btn.pack(side=tk.LEFT)

    tk.Label(
        order_bar,
        text="Click Khóa / Tự do • Chuột phải dòng",
        bg=t["bg_root"],
        fg=t["text_muted"],
        font=("Segoe UI", 8),
        width=1,
        anchor=tk.E,
    ).pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(8, 0))

    # --- CỘT PHẢI: SIDEBAR CARD CÓ CUỘN AN TOÀN CHO MÀN NHỎ / DPI CAO ---
    right_outer = tk.Frame(body, bg=t["bg_root"], width=326)
    right_outer.pack(side=tk.RIGHT, fill=tk.Y)
    right_outer.pack_propagate(False)

    sb_canvas = tk.Canvas(
        right_outer,
        bg=t["bg_root"],
        highlightthickness=0,
        bd=0,
        width=314,
    )
    sb_vscroll = ttk.Scrollbar(right_outer, orient=tk.VERTICAL, command=sb_canvas.yview)
    sb_inner = tk.Frame(sb_canvas, bg=t["bg_root"])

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

    # ---- CARD 1: KHÔNG GIAN & BỐ CỤC ----
    card_layout, body_layout = make_card(sb_inner, "📐 Không gian & Bố cục")
    card_layout.pack(fill=tk.X, pady=(0, 8))

    tk.Label(
        body_layout, text="Màn hình đích", bg=t["bg_card"], fg=t["text_secondary"], font=("Segoe UI", 8)
    ).pack(anchor=tk.W)
    app.monitor_combo = ttk.Combobox(
        body_layout, textvariable=app.monitor_var, state="readonly"
    )
    app.monitor_combo.pack(fill=tk.X, pady=(2, 7))
    app.monitor_combo.bind(
        "<<ComboboxSelected>>", lambda _: app._on_monitor_mode_changed()
    )

    tk.Label(
        body_layout, text="Mẫu bố cục", bg=t["bg_card"], fg=t["text_secondary"], font=("Segoe UI", 8)
    ).pack(anchor=tk.W)
    app.preset_combo = ttk.Combobox(
        body_layout, textvariable=app.preset_var, state="readonly"
    )
    app.preset_combo.pack(fill=tk.X, pady=(2, 7))
    app.preset_combo.bind(
        "<<ComboboxSelected>>", lambda _: app._on_preset_combo_selected()
    )

    gap_row = tk.Frame(body_layout, bg=t["bg_card"])
    gap_row.pack(fill=tk.X, pady=(0, 7))
    tk.Label(
        gap_row, text="Khe hở (px):", bg=t["bg_card"], fg=t["text_secondary"], font=("Segoe UI", 8)
    ).pack(side=tk.LEFT)
    ttk.Spinbox(
        gap_row, from_=0, to=32, textvariable=app.gap_var, width=5
    ).pack(side=tk.LEFT, padx=(6, 12))

    tk.Label(
        gap_row, text="Chỉnh 1 màn:", bg=t["bg_card"], fg=t["text_secondary"], font=("Segoe UI", 8)
    ).pack(side=tk.LEFT)
    app.screen_target_combo = ttk.Combobox(
        gap_row, textvariable=app.screen_target_var, state="readonly", width=10
    )
    app.screen_target_combo.pack(side=tk.RIGHT)
    app.screen_target_combo.bind(
        "<<ComboboxSelected>>", lambda _: app._refresh_screen_pattern_suggestions()
    )

    pat_row = tk.Frame(body_layout, bg=t["bg_card"])
    pat_row.pack(fill=tk.X)
    app.screen_orient_combo = ttk.Combobox(
        pat_row,
        textvariable=app.screen_orient_var,
        values=["Theo Hàng", "Theo Cột"],
        state="readonly",
        width=10,
    )
    app.screen_orient_combo.pack(side=tk.LEFT, padx=(0, 5))

    app.screen_pattern_combo = ttk.Combobox(
        pat_row, textvariable=app.screen_pattern_var, width=9
    )
    app.screen_pattern_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))

    make_button(
        pat_row,
        "Áp dụng",
        app.apply_custom_screen_pattern,
        variant="secondary",
        bold=True,
        font_size=8,
        padx=9,
        pady=3,
    ).pack(side=tk.RIGHT)

    # ---- CARD 2: WORKSPACE PRESET ----
    card_preset, body_preset = make_card(sb_inner, "📂 Workspace Preset")
    card_preset.pack(fill=tk.X, pady=(0, 8))

    app.saved_preset_combo = ttk.Combobox(
        body_preset, textvariable=app.saved_preset_var, state="readonly"
    )
    app.saved_preset_combo.pack(fill=tk.X, pady=(0, 7))

    preset_btns = tk.Frame(body_preset, bg=t["bg_card"])
    preset_btns.pack(fill=tk.X)

    app.load_preset_btn = make_button(
        preset_btns,
        "⚡ Nạp & Khóa",
        app.load_and_lock_preset,
        variant="primary",
        bold=True,
        font_size=8,
        padx=10,
        pady=4,
    )
    app.load_preset_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))

    make_button(
        preset_btns,
        "Lưu...",
        app.save_current_preset,
        variant="secondary",
        font_size=8,
        padx=10,
        pady=4,
    ).pack(side=tk.LEFT, padx=(0, 5))

    app.delete_preset_btn = make_button(
        preset_btns,
        "Xóa",
        app.delete_selected_preset,
        variant="subtle",
        font_size=8,
        padx=10,
        pady=4,
    )
    app.delete_preset_btn.pack(side=tk.LEFT)

    # ---- CARD 3: ĐIỀU KHIỂN & TÙY CHỌN ----
    card_opts, body_opts = make_card(sb_inner, "⚙ Điều khiển & Khiên")
    card_opts.pack(fill=tk.X, pady=(0, 8))

    app.shield_mon_row = tk.Frame(body_opts, bg=t["bg_card"])
    app.shield_mon_row.pack(fill=tk.X, pady=(0, 6))

    tk.Frame(body_opts, bg=t["border"], height=1).pack(fill=tk.X, pady=(0, 6))

    app.freeze_chk = ttk.Checkbutton(
        body_opts,
        text="🔒 Khóa bố cục (Chống co kéo)",
        variable=app.layout_frozen_var,
        command=app._on_freeze_checkbox_toggled,
    )
    app.freeze_chk.pack(anchor=tk.W, pady=(0, 2))

    ttk.Checkbutton(
        body_opts,
        text="➕ Tự thêm ô khi mở app mới",
        variable=app.auto_add_var,
        command=app._on_auto_add_checkbox_toggled,
    ).pack(anchor=tk.W, pady=(0, 2))

    ttk.Checkbutton(
        body_opts,
        text="📌 Hiện thanh điều khiển nổi trên màn hình",
        variable=app.show_floating_pill_var,
        command=app._on_floating_pill_checkbox_toggled,
    ).pack(anchor=tk.W, pady=(0, 2))

    ttk.Checkbutton(
        body_opts,
        text="Tự thu gọn xuống khay khi khóa",
        variable=app.auto_minimize_var,
    ).pack(anchor=tk.W, pady=(0, 2))

    ttk.Checkbutton(
        body_opts,
        text="Tự ẩn bảng chính khi di chuột ra xa",
        variable=app.auto_hide_panel_var,
        command=app._on_auto_hide_toggled,
    ).pack(anchor=tk.W, pady=(0, 2))

    ttk.Checkbutton(
        body_opts,
        text="Khởi động cùng Windows",
        variable=app.autostart_var,
        command=app._toggle_autostart,
    ).pack(anchor=tk.W, pady=(0, 2))

    ttk.Checkbutton(
        body_opts,
        text="🛡 Tự nâng quyền Admin khi mở",
        variable=app.prefer_admin_var,
        command=app._toggle_prefer_admin,
    ).pack(anchor=tk.W)

    # ---- CARD 4: TÁC GIẢ CLV ----
    author_card = tk.Frame(
        sb_inner,
        bg=t["bg_card"],
        highlightbackground=t["border"],
        highlightthickness=1,
        padx=10,
        pady=7,
        cursor="hand2",
    )
    author_card.pack(fill=tk.X)

    app.logo_clv_photo = None
    logo_path = app._find_resource_path(os.path.join("assets", "logo_clv.png"))
    if HAS_PIL and logo_path and os.path.exists(logo_path):
        try:
            img = Image.open(logo_path).resize((40, 40), Image.Resampling.LANCZOS)
            app.logo_clv_photo = ImageTk.PhotoImage(img)
            lbl_logo = tk.Label(
                author_card, image=app.logo_clv_photo, bg=t["bg_card"], cursor="hand2"
            )
            lbl_logo.pack(side=tk.LEFT, padx=(0, 10))
            lbl_logo.bind("<Button-1>", lambda _e: app._open_author_zalo())
        except Exception:
            pass

    author_info = tk.Frame(author_card, bg=t["bg_card"], cursor="hand2")
    author_info.pack(side=tk.LEFT, fill=tk.X, expand=True)

    lbl_a1 = tk.Label(
        author_info,
        text="Tạo bởi CLV",
        bg=t["bg_card"],
        fg="#F87171",
        font=("Segoe UI", 9, "bold"),
        anchor=tk.W,
        cursor="hand2",
    )
    lbl_a1.pack(fill=tk.X)

    lbl_a2 = tk.Label(
        author_info,
        text="Liên hệ Zalo: 0394 096 677 ↗",
        bg=t["bg_card"],
        fg=t["accent_light"],
        font=("Segoe UI", 8),
        anchor=tk.W,
        cursor="hand2",
    )
    lbl_a2.pack(fill=tk.X)

    for w in (author_card, author_info, lbl_a1, lbl_a2):
        w.bind("<Button-1>", lambda _e: app._open_author_zalo())
        w.bind(
            "<Enter>",
            lambda _e: author_card.configure(highlightbackground=t["border_focus"]),
        )
        w.bind(
            "<Leave>",
            lambda _e: author_card.configure(highlightbackground=t["border"]),
        )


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
        bg=t["bg_card"],
        fg=t["text_primary"],
        activebackground=t["accent"],
        activeforeground="#FFFFFF",
        bd=1,
    )
    app._row_context_menu = menu
    is_sel = hwnd in app.selected_hwnds
    is_free = app._is_window_free_move(hwnd, win.process_name)
    proc_l = win.process_name.strip().lower()
    same_proc_wins = [
        w for w in app.all_windows if w.process_name.strip().lower() == proc_l
    ]
    same_proc_cnt = len(same_proc_wins)

    menu.add_command(
        label="☐ Bỏ chọn khóa cửa sổ này" if is_sel else "☑ Chọn khóa cửa sổ này",
        command=lambda h=hwnd: app._toggle_hwnd(h),
    )
    menu.add_command(
        label=(
            "✓ Tắt Di chuyển tự do cửa sổ này"
            if is_free
            else "🕊 Bật Di chuyển tự do cửa sổ này"
        ),
        command=lambda h=hwnd: app.toggle_free_move_hwnd(h),
    )
    if same_proc_cnt > 1:
        all_proc_free = app._is_process_free_move(win.process_name) or all(
            app._is_window_free_move(w.hwnd, w.process_name) for w in same_proc_wins
        )
        menu.add_command(
            label=(
                f"✓ Tắt Tự do tất cả ({win.process_name} • {same_proc_cnt})"
                if all_proc_free
                else f"🕊 Bật Tự do tất cả ({win.process_name} • {same_proc_cnt})"
            ),
            command=lambda p=win.process_name: app.toggle_free_move_process(p),
        )
    if is_sel:
        menu.add_separator()
        menu.add_command(label="↑ Đẩy thứ tự lên", command=lambda: app.move_slot(-1))
        menu.add_command(label="↓ Đẩy thứ tự xuống", command=lambda: app.move_slot(1))
        if app._is_multi_monitor_mode():
            menu.add_command(
                label="⇄ Chuyển sang màn hình khác",
                command=lambda h=hwnd: app._cycle_window_monitor(h),
            )

    try:
        menu.tk_popup(event.x_root, event.y_root)
    finally:
        menu.grab_release()
