import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
import queue
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from version import APP_NAME, APP_VERSION
import win32_api

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_SETTINGCHANGE = 0x001A
WM_DISPLAYCHANGE = 0x007E
SPI_SETWORKAREA = 0x002F
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20
WM_TRAY_UPDATE_TIP = WM_USER + 21

WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
IDI_APPLICATION = 32512

MF_STRING = 0x00000000
MF_GRAYED = 0x00000001
MF_DISABLED = 0x00000002
MF_CHECKED = 0x00000008
MF_POPUP = 0x00000010
MF_SEPARATOR = 0x00000800

TPM_RETURNCMD = 0x0100
TPM_NONOTIFY = 0x0080
TPM_RIGHTBUTTON = 0x0002

CMD_SHOW = 1001
CMD_EDIT = 1002
CMD_UNLOCK = 1003
CMD_EXIT = 1004
CMD_QUICK_LOCK = 1005
CMD_TOGGLE_FREEZE = 1006
CMD_TOGGLE_AUTO_ADD = 1007
CMD_TOGGLE_PILL = 1008
CMD_CLEAR_SHIELDS = 1009
CMD_CLEAR_FREE_MOVE = 1010
CMD_DYNAMIC_START = 2000


@dataclass(frozen=True)
class TrayShieldMonitorItem:
    mid: int
    label: str
    checked: bool


@dataclass(frozen=True)
class TrayShieldSlotItem:
    slot_index: int
    label: str
    checked: bool


@dataclass(frozen=True)
class TrayMenuState:
    """Ảnh chụp trạng thái bất biến (thread-safe) dùng để dựng menu chuột phải Taskbar."""

    is_locked: bool = False
    active_slot_count: int = 0
    has_selection: bool = False
    layout_frozen: bool = False
    auto_add_enabled: bool = True
    show_floating_pill: bool = False
    monitor_shields: Tuple[TrayShieldMonitorItem, ...] = ()
    slot_shields: Tuple[TrayShieldSlotItem, ...] = ()
    free_move_processes: Tuple[str, ...] = ()
    free_move_hwnds: Tuple[int, ...] = ()
    locked_processes: Tuple[str, ...] = ()
    locked_hwnds: Tuple[int, ...] = ()
    preset_names: Tuple[str, ...] = ()


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", wintypes.HICON),
    ]


WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE

user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wintypes.ATOM

user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
user32.UnregisterClassW.restype = wintypes.BOOL

user32.CreateWindowExW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    wintypes.LPVOID,
]
user32.CreateWindowExW.restype = wintypes.HWND

user32.DefWindowProcW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.DefWindowProcW.restype = ctypes.c_ssize_t

user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.DestroyWindow.restype = wintypes.BOOL

user32.PostMessageW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.PostMessageW.restype = wintypes.BOOL

user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.PostQuitMessage.restype = None

user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadIconW.restype = wintypes.HICON

user32.DestroyIcon.argtypes = [wintypes.HICON]
user32.DestroyIcon.restype = wintypes.BOOL

user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
user32.RegisterWindowMessageW.restype = wintypes.UINT

user32.LoadImageW.argtypes = [
    wintypes.HINSTANCE,
    wintypes.LPCWSTR,
    wintypes.UINT,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.LoadImageW.restype = wintypes.HANDLE

user32.CreatePopupMenu.argtypes = []
user32.CreatePopupMenu.restype = wintypes.HMENU

user32.AppendMenuW.argtypes = [
    wintypes.HMENU,
    wintypes.UINT,
    ctypes.c_size_t,
    wintypes.LPCWSTR,
]
user32.AppendMenuW.restype = wintypes.BOOL

user32.SetMenuDefaultItem.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
user32.SetMenuDefaultItem.restype = wintypes.BOOL

user32.TrackPopupMenu.argtypes = [
    wintypes.HMENU,
    wintypes.UINT,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    ctypes.c_void_p,
]
user32.TrackPopupMenu.restype = wintypes.UINT

user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.DestroyMenu.restype = wintypes.BOOL

user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL

user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int

user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL

user32.GetMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
]
user32.GetMessageW.restype = ctypes.c_int

user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.TranslateMessage.restype = wintypes.BOOL

user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = ctypes.c_ssize_t

shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = wintypes.BOOL


def build_free_move_menu_entries(
    state: TrayMenuState,
    live_windows: List[win32_api.WindowInfo],
) -> List[Tuple[str, str, bool]]:
    """
    Tổng hợp danh sách app cho submenu 'App di chuyển tự do':
    Trả về danh sách (proc_lower, label, is_free) đã sắp xếp:
    1. App đang bật Tự do (có dấu ✓)
    2. App đang bị khóa trong lưới
    3. App khác đang mở trên máy
    """
    free_set = {p.lower() for p in state.free_move_processes if p}
    locked_set = {p.lower() for p in state.locked_processes if p}
    live_display: Dict[str, str] = {}
    for w in live_windows:
        proc_raw = (w.process_name or "").strip()
        proc_l = proc_raw.lower()
        if not proc_l or proc_l == "unknown":
            continue
        if proc_l not in live_display:
            live_display[proc_l] = proc_raw

    all_procs = set(live_display.keys()) | free_set | locked_set
    entries: List[Tuple[int, str, str, str, bool]] = []
    for proc_l in all_procs:
        display = live_display.get(proc_l, proc_l)
        is_free = proc_l in free_set
        is_open = proc_l in live_display
        is_locked = proc_l in locked_set

        if is_free:
            suffix = "  [Tự do]" if is_open else "  [Tự do • chưa mở]"
            group = 0
        elif is_locked:
            suffix = "  [Đang khóa]"
            group = 1
        else:
            suffix = ""
            group = 2

        entries.append((group, proc_l, proc_l, f"{display}{suffix}", is_free))

    entries.sort(key=lambda x: (x[0], x[1]))
    return [(proc_l, label, is_free) for _, _, proc_l, label, is_free in entries]


def build_free_move_window_entries(
    state: TrayMenuState,
    live_windows: List[win32_api.WindowInfo],
) -> List[Tuple[str, Any, str, bool]]:
    """
    Tổng hợp danh sách từng cửa sổ cho submenu 'Di chuyển tự do':
    Trả về danh sách (action, target, label, is_free) để chọn riêng từng cửa sổ
    kể cả khi một phần mềm có nhiều cửa sổ đang mở.
    """
    free_proc_set = {p.lower() for p in state.free_move_processes if p}
    free_hwnd_set = {int(h) for h in state.free_move_hwnds if h}
    locked_proc_set = {p.lower() for p in state.locked_processes if p}
    locked_hwnd_set = {int(h) for h in state.locked_hwnds if h}

    proc_counts: Dict[str, int] = {}
    valid_wins: List[win32_api.WindowInfo] = []
    for w in live_windows:
        proc_raw = (w.process_name or "").strip()
        proc_l = proc_raw.lower()
        if not proc_l or proc_l == "unknown":
            continue
        valid_wins.append(w)
        proc_counts[proc_l] = proc_counts.get(proc_l, 0) + 1

    open_procs: Set[str] = set()
    entries: List[Tuple[int, str, str, int, str, Any, str, bool]] = []
    for w in valid_wins:
        proc_raw = (w.process_name or "").strip()
        proc_l = proc_raw.lower()
        open_procs.add(proc_l)
        is_free = (w.hwnd in free_hwnd_set) or (proc_l in free_proc_set)
        is_locked = (
            (w.hwnd in locked_hwnd_set)
            if locked_hwnd_set
            else (proc_l in locked_proc_set)
        )

        title_clean = (w.title or "").strip().replace("\r", " ").replace("\n", " ")
        short_title = title_clean[:34] + ("…" if len(title_clean) > 34 else "")
        if proc_counts.get(proc_l, 0) > 1 and short_title:
            display = f"{proc_raw} — {short_title}"
        elif short_title and short_title.lower() != proc_l:
            display = f"{proc_raw} ({short_title})"
        else:
            display = proc_raw

        if is_free:
            suffix = "  [Tự do]"
            group = 0
        elif is_locked:
            suffix = "  [Đang khóa]"
            group = 1
        else:
            suffix = ""
            group = 2

        entries.append(
            (
                group,
                proc_l,
                title_clean.lower(),
                w.hwnd,
                "TOGGLE_FREE_MOVE_HWND",
                w.hwnd,
                f"{display}{suffix}",
                is_free,
            )
        )

    for proc_l in sorted(free_proc_set - open_procs):
        entries.append(
            (
                0,
                proc_l,
                "",
                0,
                "TOGGLE_FREE_MOVE",
                proc_l,
                f"{proc_l}  [Tự do • chưa mở]",
                True,
            )
        )

    entries.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
    return [(act, arg, label, is_free) for _, _, _, _, act, arg, label, is_free in entries]


def format_tray_tooltip(state: TrayMenuState) -> str:
    if state.is_locked:
        tip = f"{APP_NAME} v{APP_VERSION} — Đang khóa {state.active_slot_count} ô (Chuột phải để điều khiển)"
    else:
        tip = f"{APP_NAME} v{APP_VERSION} — Sẵn sàng (Chuột phải để điều khiển)"
    return tip[:127]


class SystemTrayController:
    """
    Quản lý biểu tượng System Tray thuần Win32 + menu ngữ cảnh điều khiển đầy đủ
    + bắt sự kiện WM_DISPLAYCHANGE.
    Giao tiếp với Tkinter qua queue.Queue & snapshot bất biến TrayMenuState.
    """

    def __init__(
        self,
        tk_root,
        on_show: Callable[[], None],
        on_edit: Callable[[], None],
        on_unlock: Callable[[], None],
        on_exit: Callable[[], None],
        on_display_change: Callable[[], None],
        icon_path: Optional[str] = None,
        on_quick_lock: Optional[Callable[[], Any]] = None,
        on_toggle_freeze: Optional[Callable[[], Any]] = None,
        on_toggle_auto_add: Optional[Callable[[], Any]] = None,
        on_toggle_floating_pill: Optional[Callable[[], Any]] = None,
        on_toggle_monitor_shield: Optional[Callable[[int], Any]] = None,
        on_toggle_slot_shield: Optional[Callable[[int], Any]] = None,
        on_clear_all_shields: Optional[Callable[[], Any]] = None,
        on_toggle_free_move: Optional[Callable[[str], Any]] = None,
        on_toggle_free_move_hwnd: Optional[Callable[[int], Any]] = None,
        on_clear_all_free_move: Optional[Callable[[], Any]] = None,
        on_load_preset: Optional[Callable[[str], Any]] = None,
    ) -> None:
        self.root = tk_root
        self.callbacks: Dict[str, Callable[..., None]] = {
            "SHOW": on_show,
            "EDIT": on_edit,
            "UNLOCK": on_unlock,
            "EXIT": on_exit,
            "DISPLAY_CHANGE": on_display_change,
        }
        if on_quick_lock is not None:
            self.callbacks["QUICK_LOCK"] = on_quick_lock
        if on_toggle_freeze is not None:
            self.callbacks["TOGGLE_FREEZE"] = on_toggle_freeze
        if on_toggle_auto_add is not None:
            self.callbacks["TOGGLE_AUTO_ADD"] = on_toggle_auto_add
        if on_toggle_floating_pill is not None:
            self.callbacks["TOGGLE_PILL"] = on_toggle_floating_pill
        if on_toggle_monitor_shield is not None:
            self.callbacks["TOGGLE_MON_SHIELD"] = on_toggle_monitor_shield
        if on_toggle_slot_shield is not None:
            self.callbacks["TOGGLE_SLOT_SHIELD"] = on_toggle_slot_shield
        if on_clear_all_shields is not None:
            self.callbacks["CLEAR_SHIELDS"] = on_clear_all_shields
        if on_toggle_free_move is not None:
            self.callbacks["TOGGLE_FREE_MOVE"] = on_toggle_free_move
        if on_toggle_free_move_hwnd is not None:
            self.callbacks["TOGGLE_FREE_MOVE_HWND"] = on_toggle_free_move_hwnd
        if on_clear_all_free_move is not None:
            self.callbacks["CLEAR_FREE_MOVE"] = on_clear_all_free_move
        if on_load_preset is not None:
            self.callbacks["LOAD_PRESET"] = on_load_preset

        self.icon_path = icon_path
        self._state: TrayMenuState = TrayMenuState()
        self._last_tip_key: Tuple[bool, int] = (False, 0)
        self._queue: queue.Queue[Union[str, Tuple[str, Any]]] = queue.Queue()
        self._hwnd: Optional[int] = None
        self._wndproc_ref: Optional[WNDPROC] = None
        self._ready = threading.Event()
        self._poll_job: Optional[str] = None
        self._thread: Optional[threading.Thread] = None
        self._running = False

    def update_state(self, state: TrayMenuState) -> None:
        """Cập nhật snapshot trạng thái mới từ luồng UI chính (an toàn đa luồng)."""
        self._state = state
        tip_key = (state.is_locked, state.active_slot_count)
        if tip_key != self._last_tip_key:
            self._last_tip_key = tip_key
            if self._hwnd:
                try:
                    user32.PostMessageW(self._hwnd, WM_TRAY_UPDATE_TIP, 0, 0)
                except Exception:
                    pass

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(
            target=self._run_loop, daemon=True, name="ZoneLock-TrayThread"
        )
        self._thread.start()
        self._ready.wait(timeout=2.0)
        self._poll_queue()

    def stop(self) -> None:
        self._running = False
        if self._poll_job:
            try:
                self.root.after_cancel(self._poll_job)
            except Exception:
                pass
            self._poll_job = None
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
        if self._thread:
            self._thread.join(timeout=1.5)
            self._thread = None

    def _poll_queue(self) -> None:
        if not self._running:
            return
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, tuple):
                action, arg = item
                cb = self.callbacks.get(action)
                if cb:
                    if arg is None:
                        cb()
                    else:
                        cb(arg)
            else:
                cb = self.callbacks.get(item)
                if cb:
                    cb()
        if self._running:
            self._poll_job = self.root.after(100, self._poll_queue)

    def _load_icon(self) -> Tuple[int, bool]:
        if self.icon_path and os.path.isfile(self.icon_path):
            cx = max(16, user32.GetSystemMetrics(49))  # SM_CXSMICON
            cy = max(16, user32.GetSystemMetrics(50))  # SM_CYSMICON
            h = user32.LoadImageW(
                None, self.icon_path, IMAGE_ICON, cx, cy, LR_LOADFROMFILE
            )
            if h:
                return int(h), True
        return int(user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))), False

    def _show_context_menu(self, hwnd: int) -> None:
        state = self._state
        hmenu = user32.CreatePopupMenu()
        if not hmenu:
            return

        unattached_submenus: List[int] = []
        cmd_map: Dict[int, Tuple[str, Any]] = {}
        next_dyn_id = CMD_DYNAMIC_START

        def _alloc_cmd(action: str, arg: Any = None) -> int:
            nonlocal next_dyn_id
            cid = next_dyn_id
            next_dyn_id += 1
            cmd_map[cid] = (action, arg)
            return cid

        def _create_sub() -> Optional[int]:
            sub = user32.CreatePopupMenu()
            if sub:
                unattached_submenus.append(int(sub))
                return int(sub)
            return None

        def _attach_sub(parent_menu: int, sub_menu: int, title: str) -> None:
            if user32.AppendMenuW(parent_menu, MF_POPUP, sub_menu, title):
                if sub_menu in unattached_submenus:
                    unattached_submenus.remove(sub_menu)

        try:
            # --- 1. Dòng tiêu đề trạng thái ---
            status_text = (
                f"🔒 {APP_NAME} v{APP_VERSION} — Đang khóa {state.active_slot_count} ô"
                if state.is_locked
                else f"○ {APP_NAME} v{APP_VERSION} — Chưa khóa"
            )
            user32.AppendMenuW(hmenu, MF_STRING | MF_GRAYED, 0, status_text)
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)

            # --- 2. Điều khiển nhanh ---
            user32.AppendMenuW(
                hmenu, MF_STRING, CMD_SHOW, "🖥 Mở bảng điều khiển ZoneLock"
            )
            user32.SetMenuDefaultItem(hmenu, CMD_SHOW, 0)

            if not state.is_locked:
                ql_flags = MF_STRING if state.has_selection else (MF_STRING | MF_GRAYED)
                user32.AppendMenuW(hmenu, ql_flags, CMD_QUICK_LOCK, "⚡ Chia & Khóa ngay")

            edit_enabled = state.is_locked and not state.layout_frozen
            edit_flags = MF_STRING if edit_enabled else (MF_STRING | MF_GRAYED)
            user32.AppendMenuW(
                hmenu, edit_flags, CMD_EDIT, "📐 Sửa vách ngăn & Đổi chỗ"
            )

            unlock_flags = MF_STRING if state.is_locked else (MF_STRING | MF_GRAYED)
            user32.AppendMenuW(
                hmenu,
                unlock_flags,
                CMD_UNLOCK,
                "🔓 Mở khóa toàn bộ (Ctrl+Alt+Shift+R)",
            )
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)

            # --- 3. Tùy chọn trạng thái (Checkmark) ---
            freeze_flags = MF_STRING | (MF_CHECKED if state.layout_frozen else 0)
            user32.AppendMenuW(
                hmenu,
                freeze_flags,
                CMD_TOGGLE_FREEZE,
                "🔒 Khóa bố cục (Chống co kéo)",
            )

            auto_flags = MF_STRING | (MF_CHECKED if state.auto_add_enabled else 0)
            user32.AppendMenuW(
                hmenu,
                auto_flags,
                CMD_TOGGLE_AUTO_ADD,
                "➕ Tự thêm ô khi mở app mới",
            )

            # --- 4. Submenu Khiên chỉ xem ---
            sub_shield = _create_sub()
            if sub_shield:
                has_any_shield = False
                if state.monitor_shields:
                    for item in state.monitor_shields:
                        if item.checked:
                            has_any_shield = True
                        flags = MF_STRING | (MF_CHECKED if item.checked else 0)
                        cid = _alloc_cmd("TOGGLE_MON_SHIELD", item.mid)
                        user32.AppendMenuW(
                            sub_shield, flags, cid, f"🛡 Cả {item.label}"
                        )
                    if state.slot_shields:
                        user32.AppendMenuW(sub_shield, MF_SEPARATOR, 0, None)

                if state.slot_shields:
                    for s_item in state.slot_shields:
                        if s_item.checked:
                            has_any_shield = True
                        flags = MF_STRING | (MF_CHECKED if s_item.checked else 0)
                        cid = _alloc_cmd("TOGGLE_SLOT_SHIELD", s_item.slot_index)
                        user32.AppendMenuW(
                            sub_shield,
                            flags,
                            cid,
                            f"Ô #{s_item.slot_index + 1} — {s_item.label}",
                        )

                if not state.monitor_shields and not state.slot_shields:
                    user32.AppendMenuW(
                        sub_shield,
                        MF_STRING | MF_GRAYED,
                        0,
                        "(Chưa có ô nào đang khóa)",
                    )
                else:
                    user32.AppendMenuW(sub_shield, MF_SEPARATOR, 0, None)
                    clr_flags = (
                        MF_STRING if has_any_shield else (MF_STRING | MF_GRAYED)
                    )
                    user32.AppendMenuW(
                        sub_shield,
                        clr_flags,
                        CMD_CLEAR_SHIELDS,
                        "🧹 Tắt tất cả Khiên chỉ xem",
                    )
                _attach_sub(hmenu, sub_shield, "🛡 Khiên chỉ xem")

            # --- 5. Submenu Cửa sổ / App di chuyển tự do ---
            sub_free = _create_sub()
            if sub_free:
                try:
                    live_wins = win32_api.scan_open_windows(exclude_pid=os.getpid())
                except Exception:
                    live_wins = []
                fm_entries = build_free_move_window_entries(state, live_wins)
                checked_cnt = sum(1 for _, _, _, is_free in fm_entries if is_free)
                has_free_rules = bool(
                    state.free_move_processes or state.free_move_hwnds or checked_cnt > 0
                )
                if fm_entries:
                    for action, arg, label, is_free in fm_entries:
                        flags = MF_STRING | (MF_CHECKED if is_free else 0)
                        cid = _alloc_cmd(action, arg)
                        user32.AppendMenuW(sub_free, flags, cid, label)
                    if has_free_rules:
                        user32.AppendMenuW(sub_free, MF_SEPARATOR, 0, None)
                        clear_cnt = checked_cnt or (
                            len(state.free_move_hwnds) + len(state.free_move_processes)
                        )
                        user32.AppendMenuW(
                            sub_free,
                            MF_STRING,
                            CMD_CLEAR_FREE_MOVE,
                            f"↺ Bỏ tự do tất cả ({clear_cnt})",
                        )
                else:
                    user32.AppendMenuW(
                        sub_free,
                        MF_STRING | MF_GRAYED,
                        0,
                        "(Không tìm thấy cửa sổ nào đang mở)",
                    )
                badge_cnt = checked_cnt or (
                    len(state.free_move_hwnds) + len(state.free_move_processes)
                )
                free_title = (
                    f"🕊 Di chuyển tự do ({badge_cnt})"
                    if badge_cnt > 0
                    else "🕊 Di chuyển tự do"
                )
                _attach_sub(hmenu, sub_free, free_title)

            # --- 6. Submenu Workspace Preset ---
            sub_preset = _create_sub()
            if sub_preset:
                if state.preset_names:
                    for pname in state.preset_names:
                        cid = _alloc_cmd("LOAD_PRESET", pname)
                        user32.AppendMenuW(sub_preset, MF_STRING, cid, pname)
                else:
                    user32.AppendMenuW(
                        sub_preset,
                        MF_STRING | MF_GRAYED,
                        0,
                        "(Chưa có Workspace Preset nào)",
                    )
                _attach_sub(hmenu, sub_preset, "📂 Nạp nhanh Workspace Preset")

            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)

            # --- 7. Tùy chọn thanh điều khiển nổi & Thoát ---
            pill_flags = MF_STRING | (MF_CHECKED if state.show_floating_pill else 0)
            user32.AppendMenuW(
                hmenu,
                pill_flags,
                CMD_TOGGLE_PILL,
                "📌 Hiện thanh điều khiển nổi trên màn hình",
            )
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(hmenu, MF_STRING, CMD_EXIT, "❌ Thoát hẳn ZoneLock")

            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            cmd = int(
                user32.TrackPopupMenu(
                    hmenu,
                    TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON,
                    pt.x,
                    pt.y,
                    0,
                    hwnd,
                    None,
                )
            )
            user32.PostMessageW(hwnd, WM_NULL, 0, 0)

            if cmd == CMD_SHOW:
                self._queue.put("SHOW")
            elif cmd == CMD_QUICK_LOCK:
                self._queue.put(("QUICK_LOCK", None))
            elif cmd == CMD_EDIT:
                self._queue.put("EDIT")
            elif cmd == CMD_UNLOCK:
                self._queue.put("UNLOCK")
            elif cmd == CMD_TOGGLE_FREEZE:
                self._queue.put(("TOGGLE_FREEZE", None))
            elif cmd == CMD_TOGGLE_AUTO_ADD:
                self._queue.put(("TOGGLE_AUTO_ADD", None))
            elif cmd == CMD_TOGGLE_PILL:
                self._queue.put(("TOGGLE_PILL", None))
            elif cmd == CMD_CLEAR_SHIELDS:
                self._queue.put(("CLEAR_SHIELDS", None))
            elif cmd == CMD_CLEAR_FREE_MOVE:
                self._queue.put(("CLEAR_FREE_MOVE", None))
            elif cmd == CMD_EXIT:
                self._queue.put("EXIT")
            elif cmd in cmd_map:
                self._queue.put(cmd_map[cmd])
        finally:
            for sub in unattached_submenus:
                user32.DestroyMenu(sub)
            user32.DestroyMenu(hmenu)

    def _run_loop(self) -> None:
        hinst = kernel32.GetModuleHandleW(None)
        class_name = f"ZoneLockTrayHiddenClass_{os.getpid()}"
        wm_taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        nid = NOTIFYICONDATAW()
        custom_hicon = False
        loaded_icon = 0
        icon_added = False

        def _register_tray_icon() -> None:
            nonlocal icon_added
            if self._hwnd:
                nid.szTip = format_tray_tooltip(self._state)
                shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
                icon_added = True

        def _update_tray_tooltip() -> None:
            if icon_added and self._hwnd:
                nid.szTip = format_tray_tooltip(self._state)
                shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

        def _remove_tray_icon() -> None:
            nonlocal icon_added
            if icon_added and self._hwnd:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                icon_added = False

        def _wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_TRAYICON:
                ev = lparam & 0xFFFF
                if ev == WM_LBUTTONDBLCLK:
                    self._queue.put("SHOW")
                elif ev == WM_RBUTTONUP:
                    self._show_context_menu(hwnd)
                return 0
            if msg == WM_TRAY_UPDATE_TIP:
                _update_tray_tooltip()
                return 0
            if wm_taskbar_created and msg == wm_taskbar_created:
                _register_tray_icon()
                return 0
            if msg == WM_DISPLAYCHANGE:
                self._queue.put("DISPLAY_CHANGE")
                return 0
            if msg == WM_SETTINGCHANGE and wparam == SPI_SETWORKAREA:
                self._queue.put("DISPLAY_CHANGE")
                return 0
            if msg == WM_CLOSE:
                _remove_tray_icon()
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                _remove_tray_icon()
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(_wnd_proc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        user32.RegisterClassExW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(
            0, class_name, "ZoneLockTrayHost", 0, 0, 0, 0, 0, None, None, hinst, None
        )
        self._hwnd = int(hwnd) if hwnd else None

        if self._hwnd:
            loaded_icon, custom_hicon = self._load_icon()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self._hwnd
            nid.uID = 1
            nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            nid.uCallbackMessage = WM_TRAYICON
            nid.hIcon = loaded_icon
            nid.szTip = format_tray_tooltip(self._state)
            _register_tray_icon()

        self._ready.set()

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        _remove_tray_icon()
        self._hwnd = None
        if custom_hicon and loaded_icon:
            user32.DestroyIcon(loaded_icon)
        user32.UnregisterClassW(class_name, hinst)
