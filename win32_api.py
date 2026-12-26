import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
import subprocess
import sys
import tempfile
import time
from typing import Dict, List, Optional, Set, Tuple
import winreg
from xml.sax.saxutils import escape as _xml_escape

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

try:
    shcore = ctypes.WinDLL("shcore", use_last_error=True)
except OSError:
    shcore = None

# --- Win32 Constants ---
GWL_STYLE = -16
GWL_EXSTYLE = -20
GW_OWNER = 4
GA_ROOT = 2

WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

WS_CHILD = 0x40000000
WS_POPUP = 0x80000000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_MAXIMIZEBOX = 0x00010000

SW_RESTORE = 9
SW_SHOWMINNOACTIVE = 7
SW_MINIMIZE = 6

HWND_TOP = 0
HWND_BOTTOM = 1
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040

SPI_GETWORKAREA = 0x0030
MONITOR_DEFAULTTONEAREST = 0x00000002
MONITORINFOF_PRIMARY = 0x00000001
MDT_EFFECTIVE_DPI = 0

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1 = 19
DWMWA_USE_IMMERSIVE_DARK_MODE = 20

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_ACCESS_DENIED = 5
ERROR_ALREADY_EXISTS = 183

# WinEvent & Hotkey constants
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002

EVENT_SYSTEM_FOREGROUND = 0x0003
EVENT_SYSTEM_MOVESIZESTART = 0x000A
EVENT_SYSTEM_MOVESIZEEND = 0x000B
EVENT_SYSTEM_MINIMIZESTART = 0x0016
EVENT_SYSTEM_MINIMIZEEND = 0x0017
EVENT_OBJECT_DESTROY = 0x8001
EVENT_OBJECT_SHOW = 0x8002
EVENT_OBJECT_HIDE = 0x8003
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
EVENT_OBJECT_NAMECHANGE = 0x800C
EVENT_OBJECT_CLOAKED = 0x8017
EVENT_OBJECT_UNCLOAKED = 0x8018

OBJID_WINDOW = 0
CHILDID_SELF = 0

WM_QUIT = 0x0012
WM_GETMINMAXINFO = 0x0024
WM_HOTKEY = 0x0312
WM_GETICON = 0x007F
ICON_SMALL = 0
ICON_BIG = 1
ICON_SMALL2 = 2
SMTO_ABORTIFHUNG = 0x0002
GCLP_HICON = -14
GCLP_HICONSM = -34
SHGFI_ICON = 0x000000100
SHGFI_LARGEICON = 0x000000000
DI_NORMAL = 0x0003
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
VK_LBUTTON = 0x01
VK_MENU = 0x12  # Phím Alt cho Smart Unlock
VK_R = 0x52

AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE_NAME = "ZoneLock"
AUTOSTART_TASK_NAME = "ZoneLock"

IGNORED_CLASSES = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow",
    "ApplicationManager_ImmersiveShellWindow",
    "EdgeUiInputTopWndClass",
    "NativeHWNDHost",
    "Xaml_WindowedPopupClass",
    "ForegroundStaging",
    "TaskListThumbnailWnd",
    "MultitaskingViewFrame",
    "Shell_InputSwitchTopLevelWindow",
    "NarratorHelperWindow",
    "tooltips_class32",
    "SysShadow",
    "IME",
    "MSCTFIME UI",
    "#32768",
    "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland",
    "Windows.UI.Input.InputSite.WindowClass",
    "OperationStatusWindow",
}


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class SHFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("hIcon", wintypes.HICON),
        ("iIcon", ctypes.c_int),
        ("dwAttributes", wintypes.DWORD),
        ("szDisplayName", wintypes.WCHAR * 260),
        ("szTypeName", wintypes.WCHAR * 80),
    ]


class MINMAXINFO(ctypes.Structure):
    _fields_ = [
        ("ptReserved", wintypes.POINT),
        ("ptMaxSize", wintypes.POINT),
        ("ptMaxPosition", wintypes.POINT),
        ("ptMinTrackSize", wintypes.POINT),
        ("ptMaxTrackSize", wintypes.POINT),
    ]


# --- Khai báo kiểu 64-bit chuẩn ---
EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
MonitorEnumProc = ctypes.WINFUNCTYPE(
    wintypes.BOOL,
    wintypes.HMONITOR,
    wintypes.HDC,
    ctypes.POINTER(wintypes.RECT),
    wintypes.LPARAM,
)
WinEventProcType = ctypes.WINFUNCTYPE(
    None,
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.HWND,
    wintypes.LONG,
    wintypes.LONG,
    wintypes.DWORD,
    wintypes.DWORD,
)

user32.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL

user32.EnumDisplayMonitors.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(wintypes.RECT),
    MonitorEnumProc,
    wintypes.LPARAM,
]
user32.EnumDisplayMonitors.restype = wintypes.BOOL

user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL

user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL

user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL

user32.IsZoomed.argtypes = [wintypes.HWND]
user32.IsZoomed.restype = wintypes.BOOL

user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long

user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long

user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND

user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND

user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int

user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int

user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int

user32.GetWindowThreadProcessId.argtypes = [
    wintypes.HWND,
    ctypes.POINTER(wintypes.DWORD),
]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD

user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL

user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC

user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int

user32.DrawIconEx.argtypes = [
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HICON,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
    wintypes.HBRUSH,
    wintypes.UINT,
]
user32.DrawIconEx.restype = wintypes.BOOL

user32.DestroyIcon.argtypes = [wintypes.HICON]
user32.DestroyIcon.restype = wintypes.BOOL

user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_size_t),
]
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t

_get_class_long_ptr = getattr(user32, "GetClassLongPtrW", user32.GetClassLongW)
_get_class_long_ptr.argtypes = [wintypes.HWND, ctypes.c_int]
_get_class_long_ptr.restype = ctypes.c_size_t

shell32.SHGetFileInfoW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.POINTER(SHFILEINFOW),
    wintypes.UINT,
    wintypes.UINT,
]
shell32.SHGetFileInfoW.restype = ctypes.c_size_t

gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC

gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(BITMAPINFOHEADER),
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP

gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ

gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL

gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteDC.restype = wintypes.BOOL

user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL

user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL

user32.BeginDeferWindowPos.argtypes = [ctypes.c_int]
user32.BeginDeferWindowPos.restype = wintypes.HANDLE

user32.DeferWindowPos.argtypes = [
    wintypes.HANDLE,
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.DeferWindowPos.restype = wintypes.HANDLE

user32.EndDeferWindowPos.argtypes = [wintypes.HANDLE]
user32.EndDeferWindowPos.restype = wintypes.BOOL

user32.SystemParametersInfoW.argtypes = [
    wintypes.UINT,
    wintypes.UINT,
    ctypes.c_void_p,
    wintypes.UINT,
]
user32.SystemParametersInfoW.restype = wintypes.BOOL

user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR

user32.MonitorFromRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
user32.MonitorFromRect.restype = wintypes.HMONITOR

user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
user32.GetMonitorInfoW.restype = wintypes.BOOL

user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL

user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short

user32.SetWinEventHook.argtypes = [
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HMODULE,
    WinEventProcType,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
]
user32.SetWinEventHook.restype = wintypes.HANDLE

user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
user32.UnhookWinEvent.restype = wintypes.BOOL

user32.RegisterHotKey.argtypes = [
    wintypes.HWND,
    ctypes.c_int,
    wintypes.UINT,
    wintypes.UINT,
]
user32.RegisterHotKey.restype = wintypes.BOOL

user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL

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

user32.PostThreadMessageW.argtypes = [
    wintypes.DWORD,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
user32.PostThreadMessageW.restype = wintypes.BOOL

dwmapi.DwmGetWindowAttribute.argtypes = [
    wintypes.HWND,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

dwmapi.DwmSetWindowAttribute.argtypes = [
    wintypes.HWND,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
]
dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long

kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE

kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

kernel32.CreateMutexW.argtypes = [
    ctypes.c_void_p,
    wintypes.BOOL,
    wintypes.LPCWSTR,
]
kernel32.CreateMutexW.restype = wintypes.HANDLE

kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
kernel32.ReleaseMutex.restype = wintypes.BOOL

shell32.IsUserAnAdmin.argtypes = []
shell32.IsUserAnAdmin.restype = wintypes.BOOL

shell32.ShellExecuteW.argtypes = [
    wintypes.HWND,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    ctypes.c_int,
]
shell32.ShellExecuteW.restype = ctypes.c_void_p

if shcore is not None:
    shcore.GetDpiForMonitor.argtypes = [
        wintypes.HMONITOR,
        ctypes.c_int,
        ctypes.POINTER(wintypes.UINT),
        ctypes.POINTER(wintypes.UINT),
    ]
    shcore.GetDpiForMonitor.restype = ctypes.c_long
    shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
    shcore.SetProcessDpiAwareness.restype = ctypes.c_long


@dataclass
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


@dataclass
class MonitorInfo:
    hmonitor: int
    index: int
    device_name: str
    full_rect: Rect
    work_area: Rect
    is_primary: bool
    dpi_percent: int

    @property
    def display_label(self) -> str:
        tag = " (Chính)" if self.is_primary else ""
        return (
            f"Màn hình {self.index}{tag} — "
            f"{self.full_rect.width}x{self.full_rect.height} ({self.dpi_percent}%)"
        )


@dataclass
class WindowInfo:
    hwnd: int
    pid: int
    process_name: str
    exe_path: str
    title: str
    class_name: str
    is_minimized: bool


@dataclass
class MoveResult:
    hwnd: int
    success: bool
    error_reason: str = ""
    min_size_warning: bool = False
    actual_rect: Optional[Rect] = None


def acquire_single_instance_mutex(name: str = "ZoneLock_SingleInstance_Mutex_v1") -> Optional[int]:
    """Tạo Mutex toàn cục để tránh mở trùng 2 tiến trình ZoneLock tranh chấp WinEventHook."""
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        return None
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    return int(handle)


def release_single_instance_mutex(handle: Optional[int]) -> None:
    if handle:
        try:
            kernel32.CloseHandle(handle)
        except Exception:
            pass


def enable_dpi_awareness() -> None:
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        if shcore is not None and shcore.SetProcessDpiAwareness(2) == 0:
            return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def is_running_as_admin() -> bool:
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def restart_as_admin(preserve_minimized: bool = False) -> bool:
    """Khởi động lại ZoneLock với quyền Administrator để điều khiển app chạy Admin."""
    extra_args = [
        a
        for a in sys.argv[1:]
        if a not in ("--install-autostart", "--uninstall-autostart", "--no-elevate")
        and (preserve_minimized or a != "--minimized")
    ]
    if getattr(sys, "frozen", False):
        exe = sys.executable
        params = " ".join(f'"{a}"' for a in extra_args)
        workdir = os.path.dirname(exe)
    else:
        exe = sys.executable
        script = os.path.abspath(sys.argv[0])
        params = " ".join([f'"{script}"'] + [f'"{a}"' for a in extra_args])
        workdir = os.path.dirname(script)

    res = shell32.ShellExecuteW(None, "runas", exe, params, workdir, 1)
    ok = bool(res and int(res) > 32)
    return ok


def show_topmost_messagebox(
    title: str,
    message: str,
    kind: str = "info",
) -> bool:
    """Hiển thị hộp thoại Win32 nổi trên cùng (an toàn khi Tk root đang ẩn trong chế độ WebUI)."""
    MB_OK = 0x00000000
    MB_YESNO = 0x00000004
    MB_ICONWARNING = 0x00000030
    MB_ICONINFORMATION = 0x00000040
    MB_ICONQUESTION = 0x00000020
    MB_TOPMOST = 0x00040000
    MB_SETFOREGROUND = 0x00010000
    IDYES = 6

    if kind == "warning":
        flags = MB_OK | MB_ICONWARNING | MB_TOPMOST | MB_SETFOREGROUND
    elif kind == "askyesno":
        flags = MB_YESNO | MB_ICONQUESTION | MB_TOPMOST | MB_SETFOREGROUND
    else:
        flags = MB_OK | MB_ICONINFORMATION | MB_TOPMOST | MB_SETFOREGROUND

    try:
        user32.MessageBoxW.argtypes = [
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.UINT,
        ]
        user32.MessageBoxW.restype = ctypes.c_int
        res = int(user32.MessageBoxW(None, str(message), str(title), flags))
        if kind == "askyesno":
            return res == IDYES
        return True
    except Exception:
        return False


def broadcast_show_existing_instance() -> bool:
    """Đánh thức cửa sổ ZoneLock đang chạy sẵn qua Registered Window Message."""
    try:
        msg_id = user32.RegisterWindowMessageW("ZoneLock_ShowMainWindow")
        if not msg_id:
            return False
        found = [0]

        def _cb(hwnd: int, _lparam: int) -> bool:
            cls = get_class_name(hwnd)
            if cls.startswith("ZoneLockTrayHiddenClass_"):
                user32.PostMessageW(hwnd, msg_id, 0, 0)
                found[0] += 1
            return True

        user32.EnumWindows(EnumWindowsProc(_cb), 0)
        return found[0] > 0
    except Exception:
        return False


def _get_autostart_target() -> Tuple[str, str, str]:
    """Trả về (executable, arguments, working_dir) cho tác vụ khởi động cùng Windows."""
    if getattr(sys, "frozen", False):
        exe = sys.executable
        return (exe, "--minimized", os.path.dirname(exe))
    exe_dir, exe_name = os.path.split(sys.executable)
    pythonw = (
        os.path.join(exe_dir, "pythonw.exe")
        if exe_name.lower() == "python.exe"
        else sys.executable
    )
    if not os.path.isfile(pythonw):
        pythonw = sys.executable
    script = os.path.abspath(sys.argv[0])
    return (pythonw, f'"{script}" --minimized', os.path.dirname(script))


def _get_autostart_command() -> str:
    exe, args, _ = _get_autostart_target()
    return f'"{exe}" {args}'


def _get_current_user_id() -> str:
    user = os.environ.get("USERNAME", "").strip()
    domain = os.environ.get("USERDOMAIN", "").strip()
    if domain and user:
        return f"{domain}\\{user}"
    return user


def _build_autostart_task_xml(
    exe_path: str,
    arguments: str,
    working_dir: str,
    run_as_admin: bool,
    user_id: str,
) -> str:
    run_level = "HighestAvailable" if run_as_admin else "LeastPrivilege"
    u_xml = _xml_escape(user_id)
    e_xml = _xml_escape(exe_path)
    a_xml = _xml_escape(arguments)
    w_xml = _xml_escape(working_dir or os.path.dirname(exe_path))
    user_block = f"      <UserId>{u_xml}</UserId>\r\n" if user_id else ""
    return (
        '<?xml version="1.0" encoding="UTF-16"?>\r\n'
        '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\r\n'
        "  <RegistrationInfo>\r\n"
        "    <Description>ZoneLock auto-start at Windows logon</Description>\r\n"
        "  </RegistrationInfo>\r\n"
        "  <Triggers>\r\n"
        "    <LogonTrigger>\r\n"
        "      <Enabled>true</Enabled>\r\n"
        f"{user_block}"
        "    </LogonTrigger>\r\n"
        "  </Triggers>\r\n"
        "  <Principals>\r\n"
        '    <Principal id="Author">\r\n'
        f"{user_block}"
        "      <LogonType>InteractiveToken</LogonType>\r\n"
        f"      <RunLevel>{run_level}</RunLevel>\r\n"
        "    </Principal>\r\n"
        "  </Principals>\r\n"
        "  <Settings>\r\n"
        "    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>\r\n"
        "    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\r\n"
        "    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\r\n"
        "    <AllowHardTerminate>false</AllowHardTerminate>\r\n"
        "    <StartWhenAvailable>true</StartWhenAvailable>\r\n"
        "    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>\r\n"
        "    <AllowStartOnDemand>true</AllowStartOnDemand>\r\n"
        "    <Enabled>true</Enabled>\r\n"
        "    <Hidden>false</Hidden>\r\n"
        "    <RunOnlyIfIdle>false</RunOnlyIfIdle>\r\n"
        "    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>\r\n"
        "    <Priority>5</Priority>\r\n"
        "  </Settings>\r\n"
        '  <Actions Context="Author">\r\n'
        "    <Exec>\r\n"
        f"      <Command>{e_xml}</Command>\r\n"
        f"      <Arguments>{a_xml}</Arguments>\r\n"
        f"      <WorkingDirectory>{w_xml}</WorkingDirectory>\r\n"
        "    </Exec>\r\n"
        "  </Actions>\r\n"
        "</Task>\r\n"
    )


def _run_schtasks(args: List[str]) -> Tuple[int, str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        proc = subprocess.run(
            ["schtasks.exe", *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=flags,
            timeout=8,
        )
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except Exception as exc:
        return -1, str(exc)


def _is_registry_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, AUTOSTART_VALUE_NAME)
            return bool(val)
    except OSError:
        return False


def _set_registry_autostart(enable: bool) -> bool:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enable:
                winreg.SetValueEx(
                    key, AUTOSTART_VALUE_NAME, 0, winreg.REG_SZ, _get_autostart_command()
                )
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def _get_autostart_task_xml() -> Optional[str]:
    rc, out = _run_schtasks(["/Query", "/TN", AUTOSTART_TASK_NAME, "/XML"])
    if rc == 0 and out.strip():
        return out
    return None


def is_autostart_task_enabled() -> bool:
    rc, _ = _run_schtasks(["/Query", "/TN", AUTOSTART_TASK_NAME])
    return rc == 0


def is_autostart_task_admin() -> bool:
    xml_text = _get_autostart_task_xml()
    return bool(xml_text and "<RunLevel>HighestAvailable</RunLevel>" in xml_text)


def is_autostart_enabled() -> bool:
    return is_autostart_task_enabled() or _is_registry_autostart_enabled()


def set_autostart_windows(enable: bool, as_admin: Optional[bool] = None) -> bool:
    if not enable:
        reg_ok = _set_registry_autostart(False)
        task_ok = True
        if is_autostart_task_enabled():
            rc, _ = _run_schtasks(["/Delete", "/TN", AUTOSTART_TASK_NAME, "/F"])
            task_ok = rc == 0
        return reg_ok and task_ok

    running_admin = is_running_as_admin()
    want_admin = running_admin if as_admin is None else as_admin

    if want_admin:
        if not running_admin:
            return False
        exe_path, arguments, working_dir = _get_autostart_target()
        xml_content = _build_autostart_task_xml(
            exe_path=exe_path,
            arguments=arguments,
            working_dir=working_dir,
            run_as_admin=True,
            user_id=_get_current_user_id(),
        )
        tmp_path: Optional[str] = None
        try:
            fd, tmp_path = tempfile.mkstemp(
                prefix="zl_task_", suffix=".xml", dir=tempfile.gettempdir()
            )
            with os.fdopen(fd, "w", encoding="utf-16") as f:
                f.write(xml_content)
            rc, _ = _run_schtasks(
                ["/Create", "/TN", AUTOSTART_TASK_NAME, "/XML", tmp_path, "/F"]
            )
            if rc == 0:
                _set_registry_autostart(False)
                return True
            return False
        except OSError:
            return False
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    # Chế độ thường (không Admin): gỡ Task nâng cao (nếu có) và ghi khóa Run
    if is_autostart_task_enabled():
        _run_schtasks(["/Delete", "/TN", AUTOSTART_TASK_NAME, "/F"])
    return _set_registry_autostart(True)


def sync_elevated_autostart_if_needed() -> bool:
    """
    Khi đang chạy quyền Admin, tự động nâng cấp khóa HKCU\\Run cũ (hoặc Task cũ khác đường dẫn)
    sang Task Scheduler RunLevel=HighestAvailable để lần khởi động lại sau không cần UAC.
    """
    if not is_running_as_admin():
        return False
    reg_on = _is_registry_autostart_enabled()
    xml_text = _get_autostart_task_xml()
    if not reg_on and xml_text is None:
        return False

    exe_path, _, _ = _get_autostart_target()
    escaped_exe = _xml_escape(exe_path)
    needs_update = (
        reg_on
        or xml_text is None
        or "<RunLevel>HighestAvailable</RunLevel>" not in xml_text
        or f"<Command>{escaped_exe}</Command>" not in xml_text
    )
    if needs_update:
        return set_autostart_windows(True, as_admin=True)
    return True


def _get_monitor_dpi_percent(hmon: int) -> int:
    if shcore is None or not hmon:
        return 100
    dpi_x = wintypes.UINT(96)
    dpi_y = wintypes.UINT(96)
    try:
        hr = shcore.GetDpiForMonitor(
            hmon, MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)
        )
        if hr == 0 and dpi_x.value > 0:
            return round(dpi_x.value * 100 / 96)
    except Exception:
        pass
    return 100


def enumerate_monitors() -> List[MonitorInfo]:
    raw_list: List[MonitorInfo] = []

    def _cb(hmon: int, _hdc: int, _lprect: object, _lparam: int) -> bool:
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            m = mi.rcMonitor
            w = mi.rcWork
            raw_list.append(
                MonitorInfo(
                    hmonitor=hmon,
                    index=0,
                    device_name=mi.szDevice,
                    full_rect=Rect(m.left, m.top, m.right, m.bottom),
                    work_area=Rect(w.left, w.top, w.right, w.bottom),
                    is_primary=bool(mi.dwFlags & MONITORINFOF_PRIMARY),
                    dpi_percent=_get_monitor_dpi_percent(hmon),
                )
            )
        return True

    user32.EnumDisplayMonitors(None, None, MonitorEnumProc(_cb), 0)
    raw_list.sort(key=lambda x: (not x.is_primary, x.full_rect.left, x.full_rect.top))
    for i, mon in enumerate(raw_list, start=1):
        mon.index = i

    if not raw_list:
        rect = wintypes.RECT()
        user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
        fallback = Rect(rect.left, rect.top, rect.right, rect.bottom)
        raw_list.append(MonitorInfo(0, 1, "PRIMARY", fallback, fallback, True, 100))

    return raw_list


def compute_span_rect(
    monitors: List[MonitorInfo], use_work_area: bool = True
) -> Rect:
    """Tính vùng chữ nhật hợp nhất bao phủ tất cả các màn hình (chế độ Mở rộng Span)."""
    if not monitors:
        return Rect(0, 0, 1920, 1080)
    rects = [m.work_area if use_work_area else m.full_rect for m in monitors]
    return Rect(
        left=min(r.left for r in rects),
        top=min(r.top for r in rects),
        right=max(r.right for r in rects),
        bottom=max(r.bottom for r in rects),
    )


def is_window_alive(hwnd: int) -> bool:
    return bool(hwnd and user32.IsWindow(hwnd))


def is_window_visible(hwnd: int) -> bool:
    return bool(hwnd and user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd))


def is_window_effectively_visible(hwnd: int) -> bool:
    return bool(
        hwnd
        and user32.IsWindow(hwnd)
        and user32.IsWindowVisible(hwnd)
        and not is_cloaked(hwnd)
    )


def is_same_monitor_for_window_and_rect(hwnd: int, rect: Rect) -> bool:
    """Kiểm tra cửa sổ hiện tại và rect mục tiêu có cùng nằm trên 1 màn hình không."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    src_mon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    dst_w = wintypes.RECT(rect.left, rect.top, rect.right, rect.bottom)
    dst_mon = user32.MonitorFromRect(ctypes.byref(dst_w), MONITOR_DEFAULTTONEAREST)
    return bool(src_mon and dst_mon and src_mon == dst_mon)


def is_window_minimized(hwnd: int) -> bool:
    return bool(hwnd and user32.IsWindow(hwnd) and user32.IsIconic(hwnd))


def is_window_maximized(hwnd: int) -> bool:
    return bool(hwnd and user32.IsWindow(hwnd) and user32.IsZoomed(hwnd))


def is_left_mouse_down() -> bool:
    return bool(user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)


def is_alt_key_down() -> bool:
    return bool(user32.GetAsyncKeyState(VK_MENU) & 0x8000)


def get_cursor_pos() -> Tuple[int, int]:
    pt = wintypes.POINT()
    if user32.GetCursorPos(ctypes.byref(pt)):
        return (pt.x, pt.y)
    return (0, 0)


def restore_window(hwnd: int) -> None:
    if is_window_alive(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)


def minimize_window(hwnd: int) -> None:
    """Thu nhỏ cửa sổ mà không cướp focus khỏi overlay hiện tại."""
    if is_window_alive(hwnd) and not is_window_minimized(hwnd):
        user32.ShowWindow(hwnd, SW_SHOWMINNOACTIVE)


def get_root_hwnd(widget_hwnd: int) -> int:
    root = user32.GetAncestor(widget_hwnd, GA_ROOT)
    return int(root) if root else widget_hwnd


def configure_shield_overlay_hwnd(widget_hwnd: int) -> None:
    """Cấu hình lớp Khiên Read-Only không cướp focus và ẩn khỏi Taskbar."""
    if not widget_hwnd:
        return
    hwnd = get_root_hwnd(widget_hwnd)
    if not is_window_alive(hwnd):
        return
    ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    new_style = ex_style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
    user32.SetWindowPos(
        hwnd,
        0,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )


def configure_floating_pill_hwnd(widget_hwnd: int) -> None:
    """Ẩn thanh điều khiển nổi khỏi danh sách Alt+Tab (WS_EX_TOOLWINDOW)."""
    try:
        hwnd = get_root_hwnd(widget_hwnd)
        if not is_window_alive(hwnd):
            return
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        new_style = ex_style | WS_EX_TOOLWINDOW
        if new_style != ex_style:
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
            user32.SetWindowPos(
                hwnd,
                0,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
    except Exception:
        pass


def set_dark_titlebar(widget_hwnd: int, enabled: bool = True) -> None:
    """Bật thanh tiêu đề tối bản địa Windows 10/11 (DWM Immersive Dark Mode)."""
    try:
        if not widget_hwnd:
            return
        hwnd = get_root_hwnd(widget_hwnd)
        if not is_window_alive(hwnd):
            return
        val = ctypes.c_int(1 if enabled else 0)
        hr = dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(val),
            ctypes.sizeof(val),
        )
        if hr != 0:
            dwmapi.DwmSetWindowAttribute(
                hwnd,
                DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1,
                ctypes.byref(val),
                ctypes.sizeof(val),
            )
    except Exception:
        pass


def set_click_through(widget_hwnd: int, click_through: bool) -> None:
    """Bật/tắt xuyên chuột (WS_EX_TRANSPARENT) phục vụ Smart Unlock khi giữ phím Alt."""
    if not widget_hwnd:
        return
    hwnd = get_root_hwnd(widget_hwnd)
    if not is_window_alive(hwnd):
        return
    ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    if click_through:
        new_style = ex_style | WS_EX_TRANSPARENT | WS_EX_LAYERED
    else:
        new_style = (ex_style & ~WS_EX_TRANSPARENT) | WS_EX_LAYERED
    if new_style != ex_style:
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
        user32.SetWindowPos(
            hwnd,
            0,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )


def bring_windows_forward(hwnds: List[int]) -> None:
    for hwnd in hwnds:
        if is_window_alive(hwnd) and not is_window_minimized(hwnd):
            user32.SetWindowPos(
                hwnd,
                HWND_TOP,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
            )


def raise_topmost(widget_hwnd: int) -> None:
    """Đưa cửa sổ điều khiển của ZoneLock nổi trên mọi lớp Khiên phủ."""
    if not widget_hwnd:
        return
    hwnd = get_root_hwnd(widget_hwnd)
    if is_window_alive(hwnd):
        user32.SetWindowPos(
            hwnd,
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )


def launch_executable(exe_path: str) -> bool:
    if not exe_path or not os.path.isfile(exe_path):
        return False
    try:
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
        subprocess.Popen(
            [exe_path],
            cwd=os.path.dirname(exe_path) or None,
            close_fds=True,
            creationflags=flags,
        )
        return True
    except Exception:
        return False


def is_cloaked(hwnd: int) -> bool:
    cloaked = wintypes.DWORD(0)
    hr = dwmapi.DwmGetWindowAttribute(
        hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
    )
    return hr == 0 and cloaked.value != 0


def get_process_info(pid: int) -> Tuple[str, str]:
    h_proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h_proc:
        return ("Unknown", "")
    try:
        buf_size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(buf_size.value)
        if kernel32.QueryFullProcessImageNameW(
            h_proc, 0, buf, ctypes.byref(buf_size)
        ):
            exe_path = buf.value
            return (os.path.basename(exe_path), exe_path)
    finally:
        kernel32.CloseHandle(h_proc)
    return ("Unknown", "")


def get_window_text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


def get_class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def get_extended_frame_rect(hwnd: int) -> Optional[Rect]:
    if not is_window_alive(hwnd):
        return None
    ext_rect = wintypes.RECT()
    hr = dwmapi.DwmGetWindowAttribute(
        hwnd,
        DWMWA_EXTENDED_FRAME_BOUNDS,
        ctypes.byref(ext_rect),
        ctypes.sizeof(ext_rect),
    )
    if hr == 0:
        return Rect(ext_rect.left, ext_rect.top, ext_rect.right, ext_rect.bottom)

    win_rect = wintypes.RECT()
    if user32.GetWindowRect(hwnd, ctypes.byref(win_rect)):
        return Rect(win_rect.left, win_rect.top, win_rect.right, win_rect.bottom)
    return None


def _get_hicon_for_app(hwnd: int, exe_path: str = "") -> Tuple[int, bool]:
    """
    Lấy HICON chính của app. Trả về (hicon, owns_hicon).
    Nếu owns_hicon=True thì caller phải gọi DestroyIcon sau khi dùng.
    """
    exe_lower = os.path.basename(exe_path).lower() if exe_path else ""
    if exe_path and exe_lower != "applicationframehost.exe" and os.path.exists(exe_path):
        shfi = SHFILEINFOW()
        if shell32.SHGetFileInfoW(
            exe_path, 0, ctypes.byref(shfi), ctypes.sizeof(shfi), SHGFI_ICON | SHGFI_LARGEICON
        ):
            if shfi.hIcon:
                return (shfi.hIcon, True)

    if hwnd and is_window_alive(hwnd):
        res = ctypes.c_size_t(0)
        for icon_type in (ICON_BIG, ICON_SMALL2, ICON_SMALL):
            if user32.SendMessageTimeoutW(
                hwnd,
                WM_GETICON,
                icon_type,
                0,
                SMTO_ABORTIFHUNG,
                50,
                ctypes.byref(res),
            ) and res.value:
                return (res.value, False)

        for idx in (GCLP_HICON, GCLP_HICONSM):
            h = _get_class_long_ptr(hwnd, idx)
            if h:
                return (int(h), False)

    if exe_path and os.path.exists(exe_path):
        shfi = SHFILEINFOW()
        if shell32.SHGetFileInfoW(
            exe_path, 0, ctypes.byref(shfi), ctypes.sizeof(shfi), SHGFI_ICON | SHGFI_LARGEICON
        ):
            if shfi.hIcon:
                return (shfi.hIcon, True)

    return (0, False)


def extract_app_icon_rgba(
    hwnd: int, exe_path: str = "", size: int = 24
) -> Optional[Tuple[int, int, bytes]]:
    """Trích xuất icon chính của ứng dụng dưới dạng (width, height, RGBA bytes)."""
    hicon, owns_hicon = _get_hicon_for_app(hwnd, exe_path)
    if not hicon:
        return None

    hdc_screen = user32.GetDC(None)
    if not hdc_screen:
        if owns_hicon:
            user32.DestroyIcon(hicon)
        return None

    hdc_mem = None
    hbmp = None
    old_obj = None
    try:
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        if not hdc_mem:
            return None

        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = size
        bmi.biHeight = -size  # top-down DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0  # BI_RGB

        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(
            hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0
        )
        if not hbmp or not bits.value:
            return None

        old_obj = gdi32.SelectObject(hdc_mem, hbmp)
        size_bytes = size * size * 4

        # Vẽ trên nền đen
        ctypes.memset(bits.value, 0, size_bytes)
        if not user32.DrawIconEx(hdc_mem, 0, 0, hicon, size, size, 0, None, DI_NORMAL):
            return None
        black_buf = (ctypes.c_ubyte * size_bytes)()
        ctypes.memmove(black_buf, bits.value, size_bytes)

        # Vẽ trên nền trắng để khôi phục kênh alpha chính xác cho mọi loại icon
        ctypes.memset(bits.value, 255, size_bytes)
        if not user32.DrawIconEx(hdc_mem, 0, 0, hicon, size, size, 0, None, DI_NORMAL):
            return None
        white_buf = (ctypes.c_ubyte * size_bytes)()
        ctypes.memmove(white_buf, bits.value, size_bytes)

        rgba = bytearray(size_bytes)
        has_visible = False
        for i in range(0, size_bytes, 4):
            bb, gb, rb = black_buf[i], black_buf[i + 1], black_buf[i + 2]
            bw, gw, rw = white_buf[i], white_buf[i + 1], white_buf[i + 2]
            diff = (rw - rb + gw - gb + bw - bb) // 3
            alpha = 255 - (0 if diff < 0 else (255 if diff > 255 else diff))
            if alpha <= 0:
                continue
            has_visible = True
            if alpha >= 255:
                rgba[i] = rb
                rgba[i + 1] = gb
                rgba[i + 2] = bb
                rgba[i + 3] = 255
            else:
                rgba[i] = min(255, (rb * 255) // alpha)
                rgba[i + 1] = min(255, (gb * 255) // alpha)
                rgba[i + 2] = min(255, (bb * 255) // alpha)
                rgba[i + 3] = alpha

        if not has_visible:
            return None
        return (size, size, bytes(rgba))
    except Exception:
        return None
    finally:
        if old_obj and hdc_mem:
            gdi32.SelectObject(hdc_mem, old_obj)
        if hbmp:
            gdi32.DeleteObject(hbmp)
        if hdc_mem:
            gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(None, hdc_screen)
        if owns_hicon:
            user32.DestroyIcon(hicon)


def _is_tileable_style(style: int, class_name: str) -> bool:
    if style & WS_CHILD:
        return False
    # Bỏ qua cửa sổ popup/splash/dialog không thể thay đổi kích thước
    if (style & WS_POPUP) and not (style & WS_THICKFRAME):
        return False
    if class_name == "#32770" and not (style & WS_THICKFRAME):
        return False
    return True


def inspect_window_candidate(
    hwnd: int,
    exclude_pid: int = 0,
    min_width: int = 220,
    min_height: int = 140,
) -> Tuple[str, Optional[WindowInfo]]:
    """
    Kiểm tra 1 HWND ứng viên mở mới.
    Trả về (status, WindowInfo | None):
    - 'READY': hợp lệ, sẵn sàng thêm vào ô
    - 'PENDING': mới khởi tạo (chưa có title hoặc còn nhỏ/cloaked), nên chờ ổn định
    - 'IGNORE': cửa sổ hệ thống / popup / thuộc process hiện tại / đã đóng
    """
    if not hwnd or not user32.IsWindow(hwnd):
        return ("IGNORE", None)
    if user32.GetWindow(hwnd, GW_OWNER):
        return ("IGNORE", None)

    ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    if (ex_style & WS_EX_TOOLWINDOW) or (ex_style & WS_EX_NOACTIVATE):
        return ("IGNORE", None)

    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if exclude_pid and pid.value == exclude_pid:
        return ("IGNORE", None)

    if user32.IsIconic(hwnd):
        return ("IGNORE", None)

    class_name = get_class_name(hwnd)
    if class_name in IGNORED_CLASSES:
        return ("IGNORE", None)

    if not user32.IsWindowVisible(hwnd):
        return ("PENDING", None)

    style = user32.GetWindowLongW(hwnd, GWL_STYLE)
    if not _is_tileable_style(style, class_name):
        return ("IGNORE", None)

    if is_cloaked(hwnd):
        return ("PENDING", None)

    ext = get_extended_frame_rect(hwnd)
    if ext is None or ext.width < min_width or ext.height < min_height:
        return ("PENDING", None)

    title = get_window_text(hwnd)
    if not title:
        return ("PENDING", None)

    proc_name, exe_path = get_process_info(pid.value)
    return (
        "READY",
        WindowInfo(
            hwnd=hwnd,
            pid=pid.value,
            process_name=proc_name,
            exe_path=exe_path,
            title=title,
            class_name=class_name,
            is_minimized=False,
        ),
    )


def scan_open_windows(
    exclude_pid: int = 0,
    skip_hwnds: Optional[Set[int]] = None,
    include_minimized: bool = True,
    auto_add_filter: bool = False,
) -> List[WindowInfo]:
    results: List[WindowInfo] = []
    pid_cache: Dict[int, Tuple[str, str]] = {}

    def _callback(hwnd: int, _lparam: int) -> bool:
        if skip_hwnds and hwnd in skip_hwnds:
            return True
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindow(hwnd, GW_OWNER):
            return True

        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if (ex_style & WS_EX_TOOLWINDOW) or (ex_style & WS_EX_NOACTIVATE):
            return True

        minimized = bool(user32.IsIconic(hwnd))
        if not include_minimized and minimized:
            return True

        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if exclude_pid and pid.value == exclude_pid:
            return True

        if not minimized:
            rect = wintypes.RECT()
            min_w = 220 if auto_add_filter else 120
            min_h = 140 if auto_add_filter else 80
            if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                if (rect.right - rect.left) < min_w or (rect.bottom - rect.top) < min_h:
                    return True

        class_name = get_class_name(hwnd)
        if class_name in IGNORED_CLASSES:
            return True

        if auto_add_filter:
            style = user32.GetWindowLongW(hwnd, GWL_STYLE)
            if not _is_tileable_style(style, class_name):
                return True

        title = get_window_text(hwnd)
        if not title:
            return True

        if is_cloaked(hwnd):
            return True

        info = pid_cache.get(pid.value)
        if info is None:
            info = get_process_info(pid.value)
            pid_cache[pid.value] = info
        proc_name, exe_path = info

        results.append(
            WindowInfo(
                hwnd=hwnd,
                pid=pid.value,
                process_name=proc_name,
                exe_path=exe_path,
                title=title,
                class_name=class_name,
                is_minimized=minimized,
            )
        )
        return True

    user32.EnumWindows(EnumWindowsProc(_callback), 0)
    results.sort(key=lambda w: (w.process_name.lower(), w.title.lower()))
    return results


def _get_invisible_border_offsets(hwnd: int) -> Tuple[int, int, int, int]:
    win_rect = wintypes.RECT()
    ext_rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(win_rect)):
        return (0, 0, 0, 0)

    hr = dwmapi.DwmGetWindowAttribute(
        hwnd,
        DWMWA_EXTENDED_FRAME_BOUNDS,
        ctypes.byref(ext_rect),
        ctypes.sizeof(ext_rect),
    )
    if hr != 0:
        return (0, 0, 0, 0)

    pad_left = ext_rect.left - win_rect.left
    pad_top = ext_rect.top - win_rect.top
    pad_right = win_rect.right - ext_rect.right
    pad_bottom = win_rect.bottom - ext_rect.bottom

    if any(abs(p) > 32 for p in (pad_left, pad_top, pad_right, pad_bottom)):
        return (0, 0, 0, 0)
    return (pad_left, pad_top, pad_right, pad_bottom)


def get_invisible_border_offsets_cached(
    hwnd: int, cache: Optional[Dict[Tuple[int, int], Tuple[int, int, int, int]]]
) -> Tuple[int, int, int, int]:
    if cache is None:
        return _get_invisible_border_offsets(hwnd)
    hmon = int(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST) or 0)
    key = (hwnd, hmon)
    cached = cache.get(key)
    if cached is not None:
        return cached
    pads = _get_invisible_border_offsets(hwnd)
    cache[key] = pads
    return pads


def get_window_min_track_size(
    hwnd: int,
    border_cache: Optional[Dict[Tuple[int, int], Tuple[int, int, int, int]]] = None,
) -> Tuple[int, int]:
    """Đọc kích thước tối thiểu thực tế (khung hiển thị DWM) qua WM_GETMINMAXINFO."""
    if not hwnd or not is_window_alive(hwnd):
        return (0, 0)
    mmi = MINMAXINFO()
    res = ctypes.c_size_t(0)
    try:
        ok = user32.SendMessageTimeoutW(
            hwnd,
            WM_GETMINMAXINFO,
            0,
            ctypes.addressof(mmi),
            SMTO_ABORTIFHUNG,
            50,
            ctypes.byref(res),
        )
    except Exception:
        return (0, 0)
    if not ok:
        return (0, 0)
    raw_w = int(mmi.ptMinTrackSize.x)
    raw_h = int(mmi.ptMinTrackSize.y)
    if raw_w <= 0 and raw_h <= 0:
        return (0, 0)
    if raw_w > 16384 or raw_h > 16384:
        return (0, 0)
    pad_l, pad_t, pad_r, pad_b = get_invisible_border_offsets_cached(hwnd, border_cache)
    vis_w = max(0, raw_w - pad_l - pad_r) if raw_w > 0 else 0
    vis_h = max(0, raw_h - pad_t - pad_b) if raw_h > 0 else 0
    return (vis_w, vis_h)


def clamp_rect_to_bounds(
    target: Rect, actual_w: int, actual_h: int, bounds: Optional[Rect]
) -> Rect:
    """Kẹp vị trí góc trên-trái để cửa sổ chạm min_size không tràn ra ngoài vùng màn hình."""
    left = target.left
    top = target.top
    if bounds is not None:
        if actual_w > target.width:
            if left + actual_w > bounds.right:
                left = bounds.right - actual_w
            if left < bounds.left:
                left = bounds.left
        if actual_h > target.height:
            if top + actual_h > bounds.bottom:
                top = bounds.bottom - actual_h
            if top < bounds.top:
                top = bounds.top
    return Rect(left, top, left + actual_w, top + actual_h)


def _wait_until_restored(hwnd: int, timeout: float = 0.25) -> None:
    if not user32.IsIconic(hwnd) and not user32.IsZoomed(hwnd):
        return
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not user32.IsIconic(hwnd) and not user32.IsZoomed(hwnd):
            return
        time.sleep(0.012)


def _set_window_pos_checked(
    hwnd: int, x: int, y: int, w: int, h: int, flags: int
) -> Tuple[bool, str]:
    ok = user32.SetWindowPos(hwnd, None, x, y, w, h, flags)
    if ok:
        return (True, "")
    err = ctypes.get_last_error()
    msg = (
        "Cần chạy quyền Administrator (UIPI chặn)"
        if err == ERROR_ACCESS_DENIED
        else f"Lỗi Win32 ({err})"
    )
    return (False, msg)


def batch_move_windows_quick(
    items: List[Tuple[int, Rect]],
    border_cache: Optional[Dict[Tuple[int, int], Tuple[int, int, int, int]]] = None,
    skip_min_max: bool = False,
    known_clamps: Optional[Dict[int, Tuple[int, int, int, int]]] = None,
    bounds_by_hwnd: Optional[Dict[int, Rect]] = None,
) -> Dict[int, MoveResult]:
    """
    Di chuyển & thay đổi kích thước đồng thời nhiều cửa sổ trong 1 frame DWM bằng DeferWindowPos.
    Giúp thao tác co kéo vách ngăn / auto-add cực mượt, tránh giật cục từng cửa sổ.
    """
    results: Dict[int, MoveResult] = {}
    if not items:
        return results

    prepared: List[Tuple[int, Rect, int, int, int, int]] = []
    flags = SWP_NOZORDER | SWP_NOACTIVATE

    for hwnd, target in items:
        if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd):
            results[hwnd] = MoveResult(hwnd, False, "Cửa sổ không hiển thị hoặc đã đóng")
            continue
        if user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):
            if skip_min_max:
                continue
            b_rect = bounds_by_hwnd.get(hwnd) if bounds_by_hwnd else None
            results[hwnd] = move_window_exact(hwnd, target, quick=True, bounds=b_rect)
            continue

        src_mon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        dst_rect_w = wintypes.RECT(target.left, target.top, target.right, target.bottom)
        dst_mon = user32.MonitorFromRect(ctypes.byref(dst_rect_w), MONITOR_DEFAULTTONEAREST)
        if src_mon != dst_mon:
            b_rect = bounds_by_hwnd.get(hwnd) if bounds_by_hwnd else None
            results[hwnd] = move_window_exact(hwnd, target, quick=True, bounds=b_rect)
            continue

        pad_l, pad_t, pad_r, pad_b = get_invisible_border_offsets_cached(hwnd, border_cache)
        adj_x = target.left - pad_l
        adj_y = target.top - pad_t
        adj_w = target.width + pad_l + pad_r
        adj_h = target.height + pad_t + pad_b
        prepared.append((hwnd, target, adj_x, adj_y, adj_w, adj_h))

    if not prepared:
        return results

    hdwp = user32.BeginDeferWindowPos(len(prepared))
    defer_ok = bool(hdwp)
    if defer_ok:
        for hwnd, _target, ax, ay, aw, ah in prepared:
            hdwp = user32.DeferWindowPos(hdwp, hwnd, None, ax, ay, aw, ah, flags)
            if not hdwp:
                defer_ok = False
                break
        if defer_ok and hdwp:
            defer_ok = bool(user32.EndDeferWindowPos(hdwp))

    if defer_ok:
        for hwnd, target, ax, ay, aw, ah in prepared:
            win_r = wintypes.RECT()
            actual_obj: Optional[Rect] = target
            min_warn = False
            b_rect = bounds_by_hwnd.get(hwnd) if bounds_by_hwnd else None
            if user32.GetWindowRect(hwnd, ctypes.byref(win_r)):
                pl, pt, pr, pb = get_invisible_border_offsets_cached(hwnd, border_cache)
                actual_obj = Rect(
                    win_r.left + pl,
                    win_r.top + pt,
                    win_r.right - pr,
                    win_r.bottom - pb,
                )
                exp_w = target.width
                exp_h = target.height
                if known_clamps and hwnd in known_clamps:
                    min_w, min_h, max_w, max_h = known_clamps[hwnd]
                    exp_w = max(exp_w, min_w)
                    if max_w > 0:
                        exp_w = min(exp_w, max_w)
                    exp_h = max(exp_h, min_h)
                    if max_h > 0:
                        exp_h = min(exp_h, max_h)
                exp_rect = clamp_rect_to_bounds(target, exp_w, exp_h, b_rect)
                # Nếu EndDeferWindowPos trả True nhưng vị trí/kích thước không đổi (UIPI chặn âm thầm)
                if (
                    abs(actual_obj.left - exp_rect.left) > 4
                    or abs(actual_obj.top - exp_rect.top) > 4
                    or abs(actual_obj.width - exp_w) > 6
                    or abs(actual_obj.height - exp_h) > 6
                ):
                    retry_rect = clamp_rect_to_bounds(
                        target, actual_obj.width, actual_obj.height, b_rect
                    )
                    if (
                        actual_obj.width > target.width + 4
                        or actual_obj.height > target.height + 4
                    ) and (
                        retry_rect.left != target.left or retry_rect.top != target.top
                    ):
                        ok_single, err_single = _set_window_pos_checked(
                            hwnd,
                            retry_rect.left - pl,
                            retry_rect.top - pt,
                            actual_obj.width + pl + pr,
                            actual_obj.height + pt + pb,
                            flags,
                        )
                    else:
                        ok_single, err_single = _set_window_pos_checked(
                            hwnd, ax, ay, aw, ah, flags
                        )
                    if not ok_single:
                        results[hwnd] = MoveResult(hwnd, False, error_reason=err_single)
                        continue
                    actual_obj = get_extended_frame_rect(hwnd) or actual_obj
                if b_rect is not None and (
                    actual_obj.width > target.width + 4
                    or actual_obj.height > target.height + 4
                ):
                    clamped = clamp_rect_to_bounds(
                        target, actual_obj.width, actual_obj.height, b_rect
                    )
                    if (
                        abs(clamped.left - actual_obj.left) > 1
                        or abs(clamped.top - actual_obj.top) > 1
                    ):
                        ok_cl, _err_cl = _set_window_pos_checked(
                            hwnd,
                            clamped.left - pl,
                            clamped.top - pt,
                            actual_obj.width + pl + pr,
                            actual_obj.height + pt + pb,
                            flags,
                        )
                        if ok_cl:
                            actual_obj = get_extended_frame_rect(hwnd) or clamped
                if (actual_obj.width > target.width + 6) or (
                    actual_obj.height > target.height + 6
                ):
                    min_warn = True
            results[hwnd] = MoveResult(
                hwnd, True, min_size_warning=min_warn, actual_rect=actual_obj
            )
        return results

    # Fallback an toàn nếu có cửa sổ Elevated (UIPI) trộn chung khiến EndDeferWindowPos thất bại
    for hwnd, target, ax, ay, aw, ah in prepared:
        b_rect = bounds_by_hwnd.get(hwnd) if bounds_by_hwnd else None
        ok, err_msg = _set_window_pos_checked(hwnd, ax, ay, aw, ah, flags)
        actual_obj = get_extended_frame_rect(hwnd) if ok else None
        if (
            ok
            and actual_obj is not None
            and b_rect is not None
            and (
                actual_obj.width > target.width + 4
                or actual_obj.height > target.height + 4
            )
        ):
            clamped = clamp_rect_to_bounds(
                target, actual_obj.width, actual_obj.height, b_rect
            )
            if (
                abs(clamped.left - actual_obj.left) > 1
                or abs(clamped.top - actual_obj.top) > 1
            ):
                pl, pt, pr, pb = get_invisible_border_offsets_cached(hwnd, border_cache)
                if _set_window_pos_checked(
                    hwnd,
                    clamped.left - pl,
                    clamped.top - pt,
                    actual_obj.width + pl + pr,
                    actual_obj.height + pt + pb,
                    flags,
                )[0]:
                    actual_obj = get_extended_frame_rect(hwnd) or clamped
        min_warn = bool(
            actual_obj
            and (
                actual_obj.width > target.width + 6
                or actual_obj.height > target.height + 6
            )
        )
        results[hwnd] = MoveResult(
            hwnd, ok, error_reason=err_msg, min_size_warning=min_warn, actual_rect=actual_obj
        )
    return results


def move_window_exact(
    hwnd: int,
    target: Rect,
    quick: bool = False,
    bounds: Optional[Rect] = None,
) -> MoveResult:
    if not user32.IsWindow(hwnd):
        return MoveResult(hwnd, False, "Cửa sổ đã bị đóng")

    was_restored = False
    if user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        _wait_until_restored(hwnd, timeout=0.14 if quick else 0.30)
        was_restored = True

    flags = SWP_NOZORDER | SWP_NOACTIVATE
    if was_restored:
        flags |= SWP_SHOWWINDOW

    src_mon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    dst_rect_w = wintypes.RECT(target.left, target.top, target.right, target.bottom)
    dst_mon = user32.MonitorFromRect(ctypes.byref(dst_rect_w), MONITOR_DEFAULTTONEAREST)
    cross_monitor = bool(src_mon != dst_mon)

    if was_restored or cross_monitor:
        ok, err_msg = _set_window_pos_checked(
            hwnd, target.left, target.top, target.width, target.height, flags
        )
        if not ok:
            return MoveResult(hwnd, False, err_msg)

    pad_l, pad_t, pad_r, pad_b = _get_invisible_border_offsets(hwnd)
    adj_x = target.left - pad_l
    adj_y = target.top - pad_t
    adj_w = target.width + pad_l + pad_r
    adj_h = target.height + pad_t + pad_b

    ok, err_msg = _set_window_pos_checked(hwnd, adj_x, adj_y, adj_w, adj_h, flags)
    if not ok:
        return MoveResult(hwnd, False, err_msg)

    actual_ext = wintypes.RECT()
    hr = dwmapi.DwmGetWindowAttribute(
        hwnd,
        DWMWA_EXTENDED_FRAME_BOUNDS,
        ctypes.byref(actual_ext),
        ctypes.sizeof(actual_ext),
    )
    if hr == 0 and cross_monitor:
        if (
            abs(actual_ext.left - target.left) > 3
            or abs(actual_ext.top - target.top) > 3
            or abs(actual_ext.right - target.right) > 3
            or abs(actual_ext.bottom - target.bottom) > 3
        ):
            if not quick:
                time.sleep(0.025)
            pad_l, pad_t, pad_r, pad_b = _get_invisible_border_offsets(hwnd)
            _set_window_pos_checked(
                hwnd,
                target.left - pad_l,
                target.top - pad_t,
                target.width + pad_l + pad_r,
                target.height + pad_t + pad_b,
                flags,
            )
            hr = dwmapi.DwmGetWindowAttribute(
                hwnd,
                DWMWA_EXTENDED_FRAME_BOUNDS,
                ctypes.byref(actual_ext),
                ctypes.sizeof(actual_ext),
            )

    min_size_warn = False
    actual_rect_obj: Optional[Rect] = None
    if hr == 0:
        actual_rect_obj = Rect(
            actual_ext.left, actual_ext.top, actual_ext.right, actual_ext.bottom
        )
        # Nếu cửa sổ chạm min_size khiến vượt biên màn hình -> kéo lùi vào trong bounds
        if bounds is not None and (
            actual_rect_obj.width > target.width + 4
            or actual_rect_obj.height > target.height + 4
        ):
            clamped = clamp_rect_to_bounds(
                target, actual_rect_obj.width, actual_rect_obj.height, bounds
            )
            if (
                abs(clamped.left - actual_rect_obj.left) > 1
                or abs(clamped.top - actual_rect_obj.top) > 1
            ):
                ok_cl, _err_cl = _set_window_pos_checked(
                    hwnd,
                    clamped.left - pad_l,
                    clamped.top - pad_t,
                    actual_rect_obj.width + pad_l + pad_r,
                    actual_rect_obj.height + pad_t + pad_b,
                    flags,
                )
                if ok_cl:
                    actual_rect_obj = get_extended_frame_rect(hwnd) or clamped
        actual_w = actual_rect_obj.width
        actual_h = actual_rect_obj.height
        if (actual_w > target.width + 6) or (actual_h > target.height + 6):
            min_size_warn = True

    return MoveResult(
        hwnd,
        True,
        min_size_warning=min_size_warn,
        actual_rect=actual_rect_obj,
    )