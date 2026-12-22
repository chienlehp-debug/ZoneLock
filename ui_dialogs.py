import tkinter as tk
from tkinter import ttk
from typing import Optional

from ui_theme import THEME, make_button
import win32_api


class PresetNameDialog:
    """Hộp thoại nhập tên Preset tối giản nền Graphite, luôn nổi trên cùng."""

    def __init__(self, parent: tk.Tk, default_name: str = "") -> None:
        self.result: Optional[str] = None
        t = THEME

        self.win = tk.Toplevel(parent)
        self.win.title("Lưu Workspace Preset")
        self.win.configure(bg=t["bg_surface"])
        self.win.attributes("-topmost", True)
        self.win.resizable(False, False)
        self.win.transient(parent)
        self.win.grab_set()

        frame = tk.Frame(self.win, bg=t["bg_surface"], padx=22, pady=18)
        frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            frame,
            text="Lưu Workspace Preset",
            bg=t["bg_surface"],
            fg=t["text_primary"],
            font=("Segoe UI", 11, "bold"),
            anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 3))

        tk.Label(
            frame,
            text="Lưu tỉ lệ vách ngăn, danh sách app, Khiên chỉ xem & Tự do.",
            bg=t["bg_surface"],
            fg=t["text_secondary"],
            font=("Segoe UI", 9),
            anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 12))

        tk.Label(
            frame,
            text="TÊN PRESET",
            bg=t["bg_surface"],
            fg=t["text_muted"],
            font=("Segoe UI", 7, "bold"),
            anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 4))

        self.name_var = tk.StringVar(value=default_name)
        entry = ttk.Entry(frame, textvariable=self.name_var, width=42)
        entry.pack(fill=tk.X, pady=(0, 16))
        entry.select_range(0, tk.END)
        entry.focus_set()

        btns = tk.Frame(frame, bg=t["bg_surface"])
        btns.pack(fill=tk.X)

        make_button(
            btns, "Hủy", self._cancel, variant="card_subtle", padx=13, pady=5
        ).pack(side=tk.RIGHT)
        make_button(
            btns,
            "Lưu Preset",
            self._ok,
            variant="primary",
            bold=True,
            padx=15,
            pady=5,
        ).pack(side=tk.RIGHT, padx=(0, 8))

        self.win.bind("<Return>", lambda _: self._ok())
        self.win.bind("<Escape>", lambda _: self._cancel())
        self.win.update_idletasks()
        win32_api.set_dark_titlebar(self.win.winfo_id(), True)

        px = parent.winfo_rootx() + max(
            0, (parent.winfo_width() - self.win.winfo_reqwidth()) // 2
        )
        py = parent.winfo_rooty() + max(
            0, (parent.winfo_height() - self.win.winfo_reqheight()) // 2
        )
        self.win.geometry(f"+{px}+{py}")
        parent.wait_window(self.win)

    def _ok(self) -> None:
        name = self.name_var.get().strip()
        if not name:
            return
        self.result = name
        self.win.destroy()

    def _cancel(self) -> None:
        self.result = None
        self.win.destroy()
