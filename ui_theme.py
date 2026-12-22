import tkinter as tk
from tkinter import ttk
from typing import Any, Callable, Dict, Literal, Optional, Tuple

try:
    from PIL import Image, ImageDraw, ImageTk

    HAS_PIL = True
except Exception:
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageTk = None  # type: ignore[assignment]
    HAS_PIL = False

# Bảng màu Minimal Dark (Graphite / Linear + Swiss Style)
# Đơn giản, trung tính, 1 màu nhấn chính (#2563EB). Độ tương phản >= 4.5:1 cho text chính.
THEME: Dict[str, str] = {
    "bg_root": "#0E0E11",
    "bg_surface": "#151519",
    "bg_card": "#151519",
    "bg_card_alt": "#1B1B21",
    "bg_input": "#0A0A0D",
    "bg_hover": "#1E1E24",
    "bg_row_alt": "#111115",
    "bg_selected": "#2A1519",
    "bg_free_move": "#1D1912",
    "bg_minimized": "#0E0E11",
    "border": "#26262C",
    "border_strong": "#34343C",
    "border_focus": "#E11D48",
    "text_primary": "#F4F4F5",
    "text_secondary": "#A1A1AA",
    "text_muted": "#7C7C86",
    "text_disabled": "#5C5C66",
    "accent": "#B91C2E",
    "accent_hover": "#CF2337",
    "accent_light": "#FDA4AF",
    "accent_text": "#FECDD3",
    "accent_soft": "#2A1519",
    "primary": "#B91C2E",
    "primary_hover": "#CF2337",
    "primary_active": "#8F1020",
    "primary_border": "#E11D48",
    "success": "#16A34A",
    "success_light": "#4ADE80",
    "success_bg": "#112218",
    "warning": "#D97706",
    "warning_light": "#FBBF24",
    "warning_text": "#FCD34D",
    "warning_bg": "#211A0E",
    "danger": "#B91C1C",
    "danger_hover": "#DC2626",
    "danger_light": "#FCA5A5",
    "danger_bg": "#2A1416",
}

_BUTTON_STYLES: Dict[str, Dict[str, str]] = {
    "primary": {
        "bg": THEME["primary"],
        "fg": "#FFFFFF",
        "hover": THEME["primary_hover"],
        "active": THEME["primary_active"],
        "border": THEME["primary"],
        "disabled_fg": THEME["text_disabled"],
        "disabled_icon": THEME["text_disabled"],
    },
    "accent": {
        "bg": THEME["bg_root"],
        "fg": THEME["text_primary"],
        "hover": THEME["bg_hover"],
        "active": "#24242B",
        "border": THEME["border_strong"],
        "disabled_fg": THEME["text_disabled"],
        "disabled_icon": THEME["text_disabled"],
    },
    "danger": {
        "bg": THEME["danger"],
        "fg": "#FFFFFF",
        "hover": THEME["danger_hover"],
        "active": "#991B1B",
        "border": THEME["danger"],
        "disabled_fg": THEME["text_disabled"],
        "disabled_icon": THEME["text_disabled"],
    },
    "danger_subtle": {
        "bg": THEME["bg_root"],
        "fg": THEME["text_secondary"],
        "hover": THEME["danger_bg"],
        "active": "#38181B",
        "border": THEME["border"],
        "disabled_fg": THEME["text_disabled"],
        "disabled_icon": THEME["text_disabled"],
    },
    "secondary": {
        "bg": THEME["bg_root"],
        "fg": THEME["text_secondary"],
        "hover": THEME["bg_hover"],
        "active": "#24242B",
        "border": THEME["border"],
        "disabled_fg": THEME["text_disabled"],
        "disabled_icon": THEME["text_disabled"],
    },
    "subtle": {
        "bg": THEME["bg_root"],
        "fg": THEME["text_secondary"],
        "hover": THEME["bg_hover"],
        "active": "#24242B",
        "border": THEME["border"],
        "disabled_fg": THEME["text_disabled"],
        "disabled_icon": THEME["text_disabled"],
    },
    "card_subtle": {
        "bg": THEME["bg_surface"],
        "fg": THEME["text_secondary"],
        "hover": THEME["bg_hover"],
        "active": "#24242B",
        "border": THEME["border"],
        "disabled_fg": THEME["text_disabled"],
        "disabled_icon": THEME["text_disabled"],
    },
    "warning": {
        "bg": THEME["bg_root"],
        "fg": THEME["warning_light"],
        "hover": THEME["warning_bg"],
        "active": "#2E2312",
        "border": THEME["border"],
        "disabled_fg": THEME["text_disabled"],
        "disabled_icon": THEME["text_disabled"],
    },
    "chip": {
        "bg": THEME["bg_root"],
        "fg": THEME["text_muted"],
        "hover": THEME["bg_surface"],
        "active": THEME["bg_hover"],
        "border": THEME["bg_root"],
        "disabled_fg": THEME["text_disabled"],
        "disabled_icon": THEME["text_disabled"],
    },
    "chip_active": {
        "bg": THEME["bg_root"],
        "fg": THEME["text_primary"],
        "hover": THEME["bg_root"],
        "active": THEME["bg_root"],
        "border": THEME["bg_root"],
        "disabled_fg": THEME["text_disabled"],
        "disabled_icon": THEME["text_disabled"],
    },
}


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return (244, 244, 245, alpha)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def _draw_vector_icon(name: str, color: str, size: int = 14) -> Optional[Any]:
    """Vẽ icon vector nét mảnh bằng Pillow supersampling 4x."""
    if not HAS_PIL or Image is None or ImageDraw is None:
        return None
    scale = 4
    s = size * scale
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    c = _hex_to_rgba(color)
    w = max(2, round(s * 0.10))

    def p(x: float, y: float) -> Tuple[float, float]:
        return (x * s, y * s)

    if name == "lock":
        dr.rounded_rectangle(
            [s * 0.20, s * 0.45, s * 0.80, s * 0.88],
            radius=s * 0.10,
            outline=c,
            width=w,
        )
        dr.arc([s * 0.30, s * 0.14, s * 0.70, s * 0.62], 180, 360, fill=c, width=w)
        dr.line([p(0.30, 0.37), p(0.30, 0.46)], fill=c, width=w)
        dr.line([p(0.70, 0.37), p(0.70, 0.46)], fill=c, width=w)
        dr.ellipse([s * 0.44, s * 0.60, s * 0.56, s * 0.72], fill=c)
    elif name == "unlock":
        dr.rounded_rectangle(
            [s * 0.20, s * 0.46, s * 0.80, s * 0.88],
            radius=s * 0.10,
            outline=c,
            width=w,
        )
        dr.arc([s * 0.30, s * 0.12, s * 0.70, s * 0.56], 180, 330, fill=c, width=w)
        dr.line([p(0.30, 0.33), p(0.30, 0.47)], fill=c, width=w)
        dr.ellipse([s * 0.44, s * 0.61, s * 0.56, s * 0.73], fill=c)
    elif name == "shield":
        pts = [
            p(0.50, 0.11),
            p(0.84, 0.24),
            p(0.80, 0.58),
            p(0.50, 0.89),
            p(0.20, 0.58),
            p(0.16, 0.24),
        ]
        dr.polygon(pts, outline=c, width=w)
        dr.line([p(0.36, 0.50), p(0.47, 0.61), p(0.66, 0.40)], fill=c, width=w)
    elif name == "search":
        dr.ellipse([s * 0.16, s * 0.16, s * 0.68, s * 0.68], outline=c, width=w)
        dr.line([p(0.61, 0.61), p(0.85, 0.85)], fill=c, width=w)
    elif name == "refresh":
        dr.arc([s * 0.16, s * 0.16, s * 0.84, s * 0.84], 35, 315, fill=c, width=w)
        dr.polygon([p(0.76, 0.14), p(0.84, 0.37), p(0.62, 0.33)], fill=c)
    elif name == "x":
        dr.line([p(0.24, 0.24), p(0.76, 0.76)], fill=c, width=w)
        dr.line([p(0.76, 0.24), p(0.24, 0.76)], fill=c, width=w)
    elif name == "external":
        dr.line([p(0.46, 0.20), p(0.20, 0.20), p(0.20, 0.82), p(0.80, 0.82), p(0.80, 0.54)], fill=c, width=w)
        dr.line([p(0.54, 0.18), p(0.84, 0.18), p(0.84, 0.48)], fill=c, width=w)
        dr.line([p(0.46, 0.54), p(0.83, 0.19)], fill=c, width=w)
    elif name == "dot":
        dr.ellipse([s * 0.24, s * 0.24, s * 0.76, s * 0.76], fill=c)
    elif name == "dot_outline":
        dr.ellipse([s * 0.22, s * 0.22, s * 0.78, s * 0.78], outline=c, width=w)
    elif name == "save":
        dr.rounded_rectangle([s * 0.16, s * 0.16, s * 0.84, s * 0.84], radius=s * 0.08, outline=c, width=w)
        dr.rectangle([s * 0.30, s * 0.16, s * 0.68, s * 0.40], outline=c, width=max(2, w - 1))
        dr.rectangle([s * 0.28, s * 0.54, s * 0.72, s * 0.84], outline=c, width=max(2, w - 1))
    elif name == "layout":
        dr.rounded_rectangle([s * 0.13, s * 0.15, s * 0.87, s * 0.85], radius=s * 0.09, outline=c, width=w)
        dr.line([p(0.46, 0.15), p(0.46, 0.85)], fill=c, width=w)
        dr.line([p(0.46, 0.50), p(0.87, 0.50)], fill=c, width=w)
    elif name == "tile":
        dr.rounded_rectangle([s * 0.14, s * 0.14, s * 0.46, s * 0.46], radius=s * 0.06, outline=c, width=w)
        dr.rounded_rectangle([s * 0.54, s * 0.14, s * 0.86, s * 0.46], radius=s * 0.06, outline=c, width=w)
        dr.rounded_rectangle([s * 0.14, s * 0.54, s * 0.46, s * 0.86], radius=s * 0.06, outline=c, width=w)
        dr.rounded_rectangle([s * 0.54, s * 0.54, s * 0.86, s * 0.86], radius=s * 0.06, outline=c, width=w)
    elif name == "undo":
        dr.arc([s * 0.22, s * 0.26, s * 0.82, s * 0.82], 210, 20, fill=c, width=w)
        dr.polygon([p(0.14, 0.44), p(0.34, 0.22), p(0.36, 0.52)], fill=c)
    else:
        return None

    return im.resize((size, size), Image.Resampling.LANCZOS)


def get_icon(
    widget: tk.Misc, name: str, color: str, size: int = 14
) -> Optional[Any]:
    """Lấy (hoặc tạo và cache trên root Tk) PhotoImage icon vector sắc nét."""
    if not HAS_PIL or ImageTk is None:
        return None
    try:
        root = widget.winfo_toplevel().nametowidget(".")
    except Exception:
        return None
    cache: Dict[Tuple[str, str, int], Any] = getattr(root, "_zl_icon_cache", None)  # type: ignore[assignment]
    if cache is None:
        cache = {}
        setattr(root, "_zl_icon_cache", cache)
    key = (name, color.lower(), size)
    if key in cache:
        return cache[key]
    pil_im = _draw_vector_icon(name, color, size=size)
    if pil_im is None:
        return None
    try:
        photo = ImageTk.PhotoImage(pil_im, master=root)
    except Exception:
        return None
    cache[key] = photo
    return photo


def apply_dark_theme(root: tk.Tk) -> ttk.Style:
    """Cấu hình toàn diện giao diện Minimal Dark (Graphite / Swiss Style) cho Tkinter/ttk."""
    t = THEME
    root.configure(bg=t["bg_root"])

    root.option_add("*TCombobox*Listbox.background", t["bg_surface"])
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
        focuscolor=t["border_focus"],
        font=("Segoe UI", 9),
    )

    style.configure("TFrame", background=t["bg_root"])
    style.configure("Surface.TFrame", background=t["bg_surface"])

    style.configure(
        "TLabel",
        background=t["bg_root"],
        foreground=t["text_primary"],
        font=("Segoe UI", 9),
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
        background=t["bg_surface"],
        foreground=t["text_primary"],
        arrowcolor=t["text_muted"],
        bordercolor=t["border"],
        lightcolor=t["border"],
        darkcolor=t["border"],
        selectbackground=t["bg_input"],
        selectforeground=t["text_primary"],
        padding=(8, 5),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", t["bg_input"]), ("disabled", t["bg_surface"])],
        foreground=[("readonly", t["text_primary"]), ("disabled", t["text_disabled"])],
        background=[("active", t["bg_hover"]), ("pressed", "#24242B")],
        arrowcolor=[("active", t["text_primary"]), ("disabled", t["text_disabled"])],
        bordercolor=[("focus", t["border_focus"]), ("active", t["border_strong"])],
        lightcolor=[("focus", t["border_focus"])],
    )

    style.configure(
        "TSpinbox",
        fieldbackground=t["bg_input"],
        background=t["bg_surface"],
        foreground=t["text_primary"],
        arrowcolor=t["text_muted"],
        insertcolor=t["text_primary"],
        bordercolor=t["border"],
        padding=(6, 4),
    )
    style.map(
        "TSpinbox",
        bordercolor=[("focus", t["border_focus"])],
        arrowcolor=[("active", t["text_primary"])],
    )

    style.configure(
        "TCheckbutton",
        background=t["bg_surface"],
        foreground=t["text_primary"],
        indicatorbackground=t["bg_input"],
        indicatorforeground="#FFFFFF",
        indicatordiameter=13,
        padding=(0, 2),
        font=("Segoe UI", 9),
    )
    style.map(
        "TCheckbutton",
        background=[("active", t["bg_surface"])],
        foreground=[("disabled", t["text_disabled"]), ("active", "#FFFFFF")],
        indicatorcolor=[("selected", t["accent"]), ("!selected", t["bg_input"])],
    )

    style.configure(
        "Shield.TCheckbutton",
        background=t["bg_surface"],
        foreground=t["text_primary"],
        indicatorbackground=t["bg_input"],
        indicatorforeground="#0E0E11",
        indicatordiameter=13,
        padding=(0, 2),
        font=("Segoe UI", 9),
    )
    style.map(
        "Shield.TCheckbutton",
        background=[("active", t["bg_surface"])],
        foreground=[("selected", t["warning_light"]), ("active", "#FFFFFF")],
        indicatorcolor=[("selected", t["warning_light"]), ("!selected", t["bg_input"])],
    )

    # Treeview phẳng tuyệt đối — bỏ khung viền ngoài kiểu Clam
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.configure(
        "Treeview",
        background=t["bg_root"],
        fieldbackground=t["bg_root"],
        foreground=t["text_primary"],
        bordercolor=t["bg_root"],
        lightcolor=t["bg_root"],
        darkcolor=t["bg_root"],
        borderwidth=0,
        rowheight=36,
        font=("Segoe UI", 9),
    )
    style.map(
        "Treeview",
        background=[("selected", "#1C2942")],
        foreground=[("selected", "#FFFFFF")],
    )
    style.configure(
        "Treeview.Heading",
        background=t["bg_root"],
        foreground=t["text_muted"],
        bordercolor=t["bg_root"],
        lightcolor=t["bg_root"],
        darkcolor=t["border"],
        relief="flat",
        padding=(6, 9),
        font=("Segoe UI", 8, "bold"),
    )
    style.map(
        "Treeview.Heading",
        background=[("active", t["bg_surface"])],
        foreground=[("active", t["text_primary"])],
    )

    style.configure(
        "Vertical.TScrollbar",
        background="#2A2A32",
        troughcolor=t["bg_root"],
        bordercolor=t["bg_root"],
        arrowcolor=t["text_muted"],
        relief="flat",
        width=9,
    )
    style.map(
        "Vertical.TScrollbar",
        background=[("active", "#3E3E4A"), ("pressed", t["accent"])],
        arrowcolor=[("active", t["text_primary"])],
    )

    return style


def _sync_button_icon(btn: tk.Button, fg_color: str, show: bool = True) -> None:
    icon_name = getattr(btn, "_zl_icon_name", None)
    if not icon_name:
        return
    base_text = getattr(btn, "_zl_base_text", "")
    if not show:
        btn.configure(image="", compound=tk.NONE, text=base_text)
        return
    icon_size = getattr(btn, "_zl_icon_size", 14)
    img = get_icon(btn, icon_name, fg_color, size=icon_size)
    if img is not None:
        btn._zl_icon_ref = img  # type: ignore[attr-defined]
        display_text = f" {base_text}" if base_text else ""
        btn.configure(image=img, compound=tk.LEFT, text=display_text)


def apply_button_variant(btn: tk.Button, variant: str) -> None:
    spec = _BUTTON_STYLES.get(variant, _BUTTON_STYLES["secondary"])
    btn._zl_variant = variant  # type: ignore[attr-defined]
    btn._zl_bg = spec["bg"]  # type: ignore[attr-defined]
    btn._zl_hover = spec["hover"]  # type: ignore[attr-defined]
    btn._zl_border = spec["border"]  # type: ignore[attr-defined]
    custom_icon_color = getattr(btn, "_zl_custom_icon_color", None)
    if str(btn.cget("state")) == tk.DISABLED:
        _sync_button_icon(btn, spec["disabled_icon"], show=False)
        return
    btn.configure(
        bg=spec["bg"],
        fg=spec["fg"],
        activebackground=spec["active"],
        activeforeground=spec["fg"],
        disabledforeground=spec["disabled_fg"],
        highlightbackground=spec["border"],
        highlightcolor=spec["border"],
    )
    icon_color = (
        custom_icon_color
        if (custom_icon_color and variant not in ("chip_active", "primary", "danger"))
        else spec["fg"]
    )
    _sync_button_icon(btn, icon_color, show=True)


def set_button_enabled(btn: tk.Button, enabled: bool) -> None:
    """Chuyển trạng thái bật/tắt của nút phẳng tối giản."""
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
        custom_icon_color = getattr(btn, "_zl_custom_icon_color", None)
        icon_color = (
            custom_icon_color
            if (custom_icon_color and variant not in ("chip_active", "primary", "danger"))
            else spec["fg"]
        )
        _sync_button_icon(btn, icon_color, show=True)
    else:
        muted_bg = THEME["bg_surface"] if variant not in ("card_subtle",) else THEME["bg_root"]
        btn._zl_bg = muted_bg  # type: ignore[attr-defined]
        btn.configure(
            state=tk.DISABLED,
            bg=muted_bg,
            fg=THEME["text_disabled"],
            highlightbackground=THEME["border"],
            cursor="arrow",
        )
        _sync_button_icon(btn, spec["disabled_icon"], show=False)


def make_button(
    parent: tk.Misc,
    text: str,
    command: Any,
    variant: str = "secondary",
    bold: bool = False,
    font_size: int = 9,
    padx: int = 11,
    pady: int = 5,
    width: int = 0,
    state: Literal["normal", "active", "disabled"] = tk.NORMAL,
    icon: Optional[str] = None,
    icon_color: Optional[str] = None,
    icon_size: int = 14,
) -> tk.Button:
    """Tạo nút phẳng chuẩn Minimal Dark với viền mảnh 1px và hiệu ứng hover mượt."""
    font = ("Segoe UI", font_size, "bold" if bold else "normal")
    display_text = f" {text}" if (icon and HAS_PIL and text) else text
    btn = tk.Button(
        parent,
        text=display_text,
        command=command,
        relief=tk.FLAT,
        bd=0,
        highlightthickness=1,
        padx=padx,
        pady=pady,
        font=font,
        cursor="hand2",
        state=state,
    )
    if width > 0:
        btn.configure(width=width)
    btn._zl_base_text = text  # type: ignore[attr-defined]
    btn._zl_icon_name = icon  # type: ignore[attr-defined]
    btn._zl_icon_size = icon_size  # type: ignore[attr-defined]
    btn._zl_custom_icon_color = icon_color  # type: ignore[attr-defined]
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


def make_search_box(
    parent: tk.Misc,
    textvariable: tk.StringVar,
    width: int = 20,
    on_clear: Optional[Callable[[], None]] = None,
) -> tk.Frame:
    """Ô tìm kiếm chìm tối giản có icon kính lúp, viền sáng khi focus và nút Xóa nhanh."""
    t = THEME
    box = tk.Frame(
        parent,
        bg=t["bg_input"],
        highlightbackground=t["border"],
        highlightthickness=1,
        padx=9,
        pady=4,
    )

    search_img = get_icon(box, "search", t["text_muted"], size=13)
    if search_img is not None:
        ic_lbl = tk.Label(box, image=search_img, bg=t["bg_input"])
        ic_lbl._zl_icon_ref = search_img  # type: ignore[attr-defined]
        ic_lbl.pack(side=tk.LEFT, padx=(0, 6))
    else:
        tk.Label(
            box,
            text="⌕",
            bg=t["bg_input"],
            fg=t["text_muted"],
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, padx=(0, 6))

    ent = tk.Entry(
        box,
        textvariable=textvariable,
        width=width,
        bg=t["bg_input"],
        fg=t["text_primary"],
        insertbackground=t["text_primary"],
        selectbackground=t["accent"],
        selectforeground="#FFFFFF",
        relief=tk.FLAT,
        bd=0,
        font=("Segoe UI", 9),
    )
    ent.pack(side=tk.LEFT, fill=tk.Y)

    def _clear() -> None:
        textvariable.set("")
        if on_clear is not None:
            on_clear()
        ent.focus_set()

    clear_btn = tk.Label(
        box,
        text="×",
        bg=t["bg_input"],
        fg=t["text_muted"],
        font=("Segoe UI", 11, "bold"),
        padx=2,
        cursor="hand2",
    )
    clear_img = get_icon(box, "x", t["text_secondary"], size=11)
    if clear_img is not None:
        clear_btn._zl_icon_ref = clear_img  # type: ignore[attr-defined]
        clear_btn.configure(image=clear_img, text="", padx=2)
    clear_btn.bind("<Button-1>", lambda _e: _clear())
    clear_btn.bind("<Enter>", lambda _e: clear_btn.configure(bg=t["bg_hover"]))
    clear_btn.bind("<Leave>", lambda _e: clear_btn.configure(bg=t["bg_input"]))

    def _sync_clear(*_args: Any) -> None:
        try:
            if textvariable.get():
                if not clear_btn.winfo_ismapped():
                    clear_btn.pack(side=tk.RIGHT, padx=(4, 0))
            else:
                if clear_btn.winfo_ismapped():
                    clear_btn.pack_forget()
        except tk.TclError:
            pass

    ent.bind("<FocusIn>", lambda _e: box.configure(highlightbackground=t["border_focus"]))
    ent.bind("<FocusOut>", lambda _e: box.configure(highlightbackground=t["border"]))
    ent.bind("<Escape>", lambda _e: _clear())
    textvariable.trace_add("write", _sync_clear)
    _sync_clear()

    return box
