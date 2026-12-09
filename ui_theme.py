import tkinter as tk
from tkinter import ttk
from typing import Dict, Tuple

# Bảng màu Dark Modern Slate dùng chung cho toàn bộ ZoneLock (UI chính, Dialog, Overlay)
THEME: Dict[str, str] = {
    "bg_root": "#0B1120",
    "bg_surface": "#111827",
    "bg_card": "#162033",
    "bg_card_alt": "#1A263C",
    "bg_input": "#0F172A",
    "bg_hover": "#1E293B",
    "bg_row_alt": "#131C2E",
    "bg_selected": "#163554",
    "bg_free_move": "#2B2110",
    "bg_minimized": "#0E1523",
    "border": "#263449",
    "border_strong": "#334155",
    "border_focus": "#38BDF8",
    "text_primary": "#F1F5F9",
    "text_secondary": "#94A3B8",
    "text_muted": "#64748B",
    "text_disabled": "#475569",
    "accent": "#0284C7",
    "accent_hover": "#0369A1",
    "accent_light": "#38BDF8",
    "accent_soft": "#0C2A44",
    "success": "#16A34A",
    "success_light": "#4ADE80",
    "success_bg": "#112A1F",
    "warning": "#D97706",
    "warning_light": "#FBBF24",
    "warning_text": "#FDE68A",
    "warning_bg": "#2B2110",
    "danger": "#DC2626",
    "danger_hover": "#B91C1C",
    "danger_light": "#F87171",
    "danger_bg": "#31151B",
}

_BUTTON_STYLES: Dict[str, Dict[str, str]] = {
    "primary": {
        "bg": THEME["accent"],
        "fg": "#FFFFFF",
        "hover": THEME["accent_hover"],
        "active": "#075985",
        "border": THEME["accent_light"],
        "disabled_fg": "#94A3B8",
    },
    "danger": {
        "bg": THEME["danger"],
        "fg": "#FFFFFF",
        "hover": THEME["danger_hover"],
        "active": "#991B1B",
        "border": THEME["danger_light"],
        "disabled_fg": "#94A3B8",
    },
    "secondary": {
        "bg": "#1E293B",
        "fg": THEME["text_primary"],
        "hover": "#2B3B53",
        "active": "#334155",
        "border": THEME["border_strong"],
        "disabled_fg": THEME["text_disabled"],
    },
    "subtle": {
        "bg": THEME["bg_card"],
        "fg": THEME["text_secondary"],
        "hover": "#1E2D45",
        "active": "#263754",
        "border": THEME["border"],
        "disabled_fg": THEME["text_disabled"],
    },
    "warning": {
        "bg": THEME["warning_bg"],
        "fg": THEME["warning_light"],
        "hover": "#3D2E15",
        "active": "#4A3818",
        "border": THEME["warning"],
        "disabled_fg": THEME["text_disabled"],
    },
    "chip": {
        "bg": THEME["bg_input"],
        "fg": THEME["text_secondary"],
        "hover": THEME["bg_hover"],
        "active": "#263449",
        "border": THEME["border"],
        "disabled_fg": THEME["text_disabled"],
    },
    "chip_active": {
        "bg": THEME["accent_soft"],
        "fg": THEME["accent_light"],
        "hover": "#103759",
        "active": "#14426B",
        "border": THEME["accent_light"],
        "disabled_fg": THEME["text_disabled"],
    },
}


def apply_dark_theme(root: tk.Tk) -> ttk.Style:
    """Cấu hình toàn diện giao diện Dark Modern Slate cho Tkinter/ttk."""
    t = THEME
    root.configure(bg=t["bg_root"])

    # Styling dropdown Listbox của ttk.Combobox (không bị trắng chói trên nền tối)
    root.option_add("*TCombobox*Listbox.background", t["bg_input"])
    root.option_add("*TCombobox*Listbox.foreground", t["text_primary"])
    root.option_add("*TCombobox*Listbox.selectBackground", t["accent"])
    root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")
    root.option_add("*TCombobox*Listbox.font", ("Segoe UI", 9))

    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")

    style.configure(
        ".",
        background=t["bg_root"],
        foreground=t["text_primary"],
        fieldbackground=t["bg_input"],
        bordercolor=t["border"],
        darkcolor=t["bg_root"],
        lightcolor=t["border"],
        troughcolor=t["bg_surface"],
        focuscolor=t["accent_light"],
        font=("Segoe UI", 9),
    )

    style.configure("TFrame", background=t["bg_root"])
    style.configure("Surface.TFrame", background=t["bg_surface"])
    style.configure("Card.TFrame", background=t["bg_card"])

    style.configure(
        "TLabel",
        background=t["bg_root"],
        foreground=t["text_primary"],
        font=("Segoe UI", 9),
    )
    style.configure(
        "Card.TLabel",
        background=t["bg_card"],
        foreground=t["text_primary"],
        font=("Segoe UI", 9),
    )
    style.configure(
        "CardMuted.TLabel",
        background=t["bg_card"],
        foreground=t["text_secondary"],
        font=("Segoe UI", 8),
    )
    style.configure(
        "Surface.TLabel",
        background=t["bg_surface"],
        foreground=t["text_primary"],
        font=("Segoe UI", 9),
    )

    style.configure(
        "TEntry",
        fieldbackground=t["bg_input"],
        foreground=t["text_primary"],
        insertcolor=t["text_primary"],
        bordercolor=t["border_strong"],
        lightcolor=t["border_strong"],
        darkcolor=t["border_strong"],
        padding=(8, 5),
    )
    style.map(
        "TEntry",
        bordercolor=[("focus", t["border_focus"])],
        lightcolor=[("focus", t["border_focus"])],
    )

    style.configure(
        "TCombobox",
        fieldbackground=t["bg_input"],
        background=t["bg_hover"],
        foreground=t["text_primary"],
        arrowcolor=t["text_secondary"],
        bordercolor=t["border_strong"],
        lightcolor=t["border_strong"],
        darkcolor=t["border_strong"],
        selectbackground=t["bg_input"],
        selectforeground=t["text_primary"],
        padding=(6, 4),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", t["bg_input"]), ("disabled", t["bg_surface"])],
        foreground=[("readonly", t["text_primary"]), ("disabled", t["text_disabled"])],
        background=[("active", "#2B3B53"), ("pressed", "#334155")],
        arrowcolor=[("active", t["accent_light"]), ("disabled", t["text_disabled"])],
        bordercolor=[("focus", t["border_focus"])],
    )

    style.configure(
        "TSpinbox",
        fieldbackground=t["bg_input"],
        background=t["bg_hover"],
        foreground=t["text_primary"],
        arrowcolor=t["text_secondary"],
        insertcolor=t["text_primary"],
        bordercolor=t["border_strong"],
        padding=(6, 4),
    )
    style.map(
        "TSpinbox",
        bordercolor=[("focus", t["border_focus"])],
        arrowcolor=[("active", t["accent_light"])],
    )

    style.configure(
        "TCheckbutton",
        background=t["bg_card"],
        foreground=t["text_primary"],
        indicatorbackground=t["bg_input"],
        indicatorforeground="#FFFFFF",
        indicatordiameter=14,
        padding=(2, 3),
        font=("Segoe UI", 9),
    )
    style.map(
        "TCheckbutton",
        background=[("active", t["bg_card"])],
        foreground=[("disabled", t["text_disabled"]), ("active", "#FFFFFF")],
        indicatorcolor=[("selected", t["accent"]), ("!selected", t["bg_input"])],
    )

    style.configure(
        "Treeview",
        background=t["bg_surface"],
        fieldbackground=t["bg_surface"],
        foreground=t["text_primary"],
        bordercolor=t["border"],
        borderwidth=0,
        rowheight=34,
        font=("Segoe UI", 9),
    )
    style.map(
        "Treeview",
        background=[("selected", "#1E3A5F")],
        foreground=[("selected", "#FFFFFF")],
    )
    style.configure(
        "Treeview.Heading",
        background=t["bg_card"],
        foreground=t["text_secondary"],
        bordercolor=t["border"],
        relief="flat",
        padding=(6, 7),
        font=("Segoe UI", 9, "bold"),
    )
    style.map(
        "Treeview.Heading",
        background=[("active", t["bg_hover"])],
        foreground=[("active", t["text_primary"])],
    )

    style.configure(
        "Vertical.TScrollbar",
        background=t["border_strong"],
        troughcolor=t["bg_surface"],
        bordercolor=t["bg_surface"],
        arrowcolor=t["text_secondary"],
        relief="flat",
        width=11,
    )
    style.map(
        "Vertical.TScrollbar",
        background=[("active", "#475569"), ("pressed", t["accent"])],
    )

    return style


def apply_button_variant(btn: tk.Button, variant: str) -> None:
    spec = _BUTTON_STYLES.get(variant, _BUTTON_STYLES["secondary"])
    btn._zl_variant = variant  # type: ignore[attr-defined]
    btn._zl_bg = spec["bg"]  # type: ignore[attr-defined]
    btn._zl_hover = spec["hover"]  # type: ignore[attr-defined]
    btn._zl_border = spec["border"]  # type: ignore[attr-defined]
    btn.configure(
        bg=spec["bg"],
        fg=spec["fg"],
        activebackground=spec["active"],
        activeforeground=spec["fg"],
        disabledforeground=spec["disabled_fg"],
        highlightbackground=spec["border"],
        highlightcolor=spec["border"],
    )


def set_button_enabled(btn: tk.Button, enabled: bool) -> None:
    """Chuyển trạng thái bật/tắt của nút phẳng với màu nền dịu khi vô hiệu."""
    variant = getattr(btn, "_zl_variant", "secondary")
    spec = _BUTTON_STYLES.get(variant, _BUTTON_STYLES["secondary"])
    if enabled:
        btn._zl_bg = spec["bg"]  # type: ignore[attr-defined]
        btn.configure(
            state=tk.NORMAL,
            bg=spec["bg"],
            fg=spec["fg"],
            highlightbackground=spec["border"],
            cursor="hand2",
        )
    else:
        muted_bg = THEME["bg_card"]
        btn._zl_bg = muted_bg  # type: ignore[attr-defined]
        btn.configure(
            state=tk.DISABLED,
            bg=muted_bg,
            fg=THEME["text_disabled"],
            highlightbackground=THEME["border"],
            cursor="arrow",
        )


def make_button(
    parent: tk.Misc,
    text: str,
    command,
    variant: str = "secondary",
    bold: bool = False,
    font_size: int = 9,
    padx: int = 11,
    pady: int = 5,
    width: int = 0,
    state: str = tk.NORMAL,
) -> tk.Button:
    """Tạo nút phẳng chuẩn Dark Modern Slate có hiệu ứng hover mượt."""
    font = ("Segoe UI", font_size, "bold" if bold else "normal")
    kwargs = {
        "text": text,
        "command": command,
        "relief": tk.FLAT,
        "bd": 0,
        "highlightthickness": 1,
        "padx": padx,
        "pady": pady,
        "font": font,
        "cursor": "hand2",
        "state": state,
    }
    if width > 0:
        kwargs["width"] = width
    btn = tk.Button(parent, **kwargs)
    apply_button_variant(btn, variant)
    if state == tk.DISABLED:
        set_button_enabled(btn, False)

    def _on_enter(_e: tk.Event) -> None:
        if str(btn.cget("state")) != tk.DISABLED:
            btn.configure(bg=getattr(btn, "_zl_hover", THEME["bg_hover"]))

    def _on_leave(_e: tk.Event) -> None:
        btn.configure(bg=getattr(btn, "_zl_bg", THEME["bg_hover"]))

    btn.bind("<Enter>", _on_enter)
    btn.bind("<Leave>", _on_leave)
    return btn


def make_card(
    parent: tk.Misc, title: str, badge_text: str = ""
) -> Tuple[tk.Frame, tk.Frame]:
    """Tạo thẻ Card bo viền tinh tế có tiêu đề section rõ ràng cho Sidebar."""
    t = THEME
    outer = tk.Frame(
        parent,
        bg=t["bg_card"],
        highlightbackground=t["border"],
        highlightthickness=1,
    )
    header = tk.Frame(outer, bg=t["bg_card"], padx=10, pady=6)
    header.pack(fill=tk.X)

    tk.Label(
        header,
        text=title,
        bg=t["bg_card"],
        fg=t["accent_light"],
        font=("Segoe UI", 9, "bold"),
    ).pack(side=tk.LEFT)

    if badge_text:
        tk.Label(
            header,
            text=badge_text,
            bg=t["bg_input"],
            fg=t["text_secondary"],
            font=("Segoe UI", 7, "bold"),
            padx=6,
            pady=1,
        ).pack(side=tk.RIGHT)

    tk.Frame(outer, bg=t["border"], height=1).pack(fill=tk.X)

    body = tk.Frame(outer, bg=t["bg_card"], padx=10, pady=8)
    body.pack(fill=tk.BOTH, expand=True)
    return outer, body
