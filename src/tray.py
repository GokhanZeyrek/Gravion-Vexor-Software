"""Pure-ctypes Windows System Tray controller for Vexor 82 RGB Studio."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path
import threading
from typing import Callable, Optional

from .animations import SOFTWARE_ANIMATIONS

user32 = ctypes.windll.user32
shell32 = ctypes.windll.shell32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
wtsapi32 = ctypes.windll.wtsapi32

WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_WTSSESSION_CHANGE = 0x02B1
WM_APP = 0x8000
WM_TRAYICON = WM_APP + 1

WTS_SESSION_LOCK = 7
WTS_SESSION_UNLOCK = 8
NOTIFY_FOR_THIS_SESSION = 0

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

MF_STRING = 0x00000000
MF_CHECKED = 0x00000008
MF_POPUP = 0x00000010
MF_SEPARATOR = 0x00000800
TPM_RETURNCMD = 0x0100
TPM_NONOTIFY = 0x0080
TPM_RIGHTBUTTON = 0x0002
TPM_BOTTOMALIGN = 0x0020

IDC_ARROW = 32512
DIB_RGB_COLORS = 0
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
SM_CXSMICON = 49
SM_CYSMICON = 50

ID_OPEN_UI = 1001
ID_TOGGLE_LIVE = 1002
ID_TOGGLE_AUTO_USB = 1003
ID_TOGGLE_APP_RULES = 1004
ID_TOGGLE_IDLE_OFF = 1005
ID_TOGGLE_STARTUP = 1006
ID_EXIT = 1099
ID_ANIM_BASE = 2000

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HICON),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", wintypes.BYTE * 8),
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
        ("uTimeoutOrVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", _GUID),
        ("hBalloonIcon", wintypes.HICON),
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


class ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


def _setup_winapi() -> None:
    kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]

    user32.DefWindowProcW.restype = LRESULT
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.LoadCursorW.restype = wintypes.HICON
    user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR]
    user32.SetMenuDefaultItem.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.TrackPopupMenu.restype = wintypes.BOOL
    user32.TrackPopupMenu.argtypes = [
        wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, wintypes.HWND, ctypes.c_void_p,
    ]
    user32.CreateIconIndirect.restype = wintypes.HICON
    user32.CreateIconIndirect.argtypes = [ctypes.POINTER(ICONINFO)]
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]

    shell32.Shell_NotifyIconW.restype = wintypes.BOOL
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]

    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
    ]
    gdi32.CreateBitmap.restype = wintypes.HBITMAP
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]

    wtsapi32.WTSRegisterSessionNotification.restype = wintypes.BOOL
    wtsapi32.WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]
    wtsapi32.WTSUnRegisterSessionNotification.restype = wintypes.BOOL
    wtsapi32.WTSUnRegisterSessionNotification.argtypes = [wintypes.HWND]


def _create_tray_icon() -> wintypes.HICON:
    """Create a crisp 32x32 ARGB Vexor 82 tray icon with cyan-magenta keycap accent."""
    size = 32
    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = size
    bmi.biHeight = -size  # top-down
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0

    bits_ptr = ctypes.c_void_p()
    hbm_color = gdi32.CreateDIBSection(None, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits_ptr), None, 0)
    hbm_mask = gdi32.CreateBitmap(size, size, 1, 1, None)

    buf = (ctypes.c_uint32 * (size * size)).from_address(bits_ptr.value)
    for y in range(size):
        for x in range(size):
            # Rounded keycap badge shape
            dx = max(0, 4 - x, x - (size - 5))
            dy = max(0, 4 - y, y - (size - 5))
            if dx * dx + dy * dy > 18:
                buf[y * size + x] = 0x00000000
                continue

            is_border = x in (1, size - 2) or y in (1, size - 2)
            # 3x2 miniature glowing keycaps inside the badge
            in_grid = (
                (6 <= x <= 10 or 13 <= x <= 18 or 21 <= x <= 25)
                and (8 <= y <= 13 or 17 <= y <= 22)
            )
            if is_border:
                buf[y * size + x] = 0xFF363940
            elif in_grid:
                # Subtle cyan -> magenta RGB gradient across the mini keys
                t = (x - 6) / 19.0
                r = int(0 + 230 * t)
                g = int(229 - 185 * t)
                b = int(255 - 100 * t)
                buf[y * size + x] = (0xFF << 24) | (r << 16) | (g << 8) | b
            else:
                buf[y * size + x] = 0xFF191919

    ii = ICONINFO()
    ii.fIcon = True
    ii.hbmMask = hbm_mask
    ii.hbmColor = hbm_color
    hicon = user32.CreateIconIndirect(ctypes.byref(ii))
    gdi32.DeleteObject(hbm_color)
    gdi32.DeleteObject(hbm_mask)
    return hicon


def _load_tray_icon(icon_path: Optional[Path] = None) -> wintypes.HICON:
    """Load the DPI-scaled app.ico for the tray, falling back to a generated icon."""
    candidates = [icon_path] if icon_path else []
    candidates.append(Path(__file__).resolve().parent.parent / "ui" / "assets" / "app.ico")
    cx = max(16, user32.GetSystemMetrics(SM_CXSMICON) or 16)
    cy = max(16, user32.GetSystemMetrics(SM_CYSMICON) or 16)
    for p in candidates:
        if p and p.exists():
            h = user32.LoadImageW(None, str(p), IMAGE_ICON, cx, cy, LR_LOADFROMFILE)
            if h:
                return h
    return _create_tray_icon()


class SystemTray:
    """Manages a persistent Windows system tray icon and context menu."""

    def __init__(
        self,
        get_state: Callable[[], dict],
        on_open_ui: Callable[[], None],
        on_toggle_live: Callable[[], None],
        on_select_anim: Callable[[str], None],
        on_toggle_auto_usb: Callable[[], None],
        on_toggle_app_rules: Callable[[], None],
        on_toggle_idle_off: Callable[[], None],
        on_toggle_startup: Callable[[], None],
        on_session_lock: Callable[[bool], None],
        on_exit: Callable[[], None],
        icon_path: Optional[Path] = None,
    ) -> None:
        _setup_winapi()
        self._get_state = get_state
        self._on_open_ui = on_open_ui
        self._on_toggle_live = on_toggle_live
        self._on_select_anim = on_select_anim
        self._on_toggle_auto_usb = on_toggle_auto_usb
        self._on_toggle_app_rules = on_toggle_app_rules
        self._on_toggle_idle_off = on_toggle_idle_off
        self._on_toggle_startup = on_toggle_startup
        self._on_session_lock = on_session_lock
        self._on_exit = on_exit
        self._icon_path = icon_path

        self._hwnd: Optional[wintypes.HWND] = None
        self._hicon: Optional[wintypes.HICON] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._wndproc_ref = WNDPROC(self._wnd_proc)
        self._wm_taskbar = user32.RegisterWindowMessageW("TaskbarCreated")

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=2.0)

    def stop(self) -> None:
        if self._hwnd:
            self._remove_icon()
            user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        if self._hicon:
            user32.DestroyIcon(self._hicon)
            self._hicon = None

    def _add_icon(self) -> None:
        if not self._hwnd or not self._hicon:
            return
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = self._hicon
        nid.szTip = "Vexor 82 RGB Studio"
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

    def _remove_icon(self) -> None:
        if not self._hwnd:
            return
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = 1
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))

    def _show_menu(self) -> None:
        if not self._hwnd:
            return
        st = self._get_state()
        live_running = bool(st.get("live_running"))
        auto_usb = bool(st.get("auto_start_usb"))
        app_rules_on = bool(st.get("app_rules_enabled"))
        idle_off = bool(st.get("idle_auto_off"))
        startup_on = bool(st.get("startup_enabled"))
        cur_anim = str(st.get("selected_anim", ""))

        hmenu = user32.CreatePopupMenu()
        hsub = user32.CreatePopupMenu()
        try:
            user32.AppendMenuW(hmenu, MF_STRING, ID_OPEN_UI, "Vexor 82 RGB Studio'yu Aç")
            user32.SetMenuDefaultItem(hmenu, ID_OPEN_UI, False)
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)

            toggle_txt = "Canlı Animasyonu Durdur" if live_running else "Canlı Animasyonu Başlat"
            user32.AppendMenuW(hmenu, MF_STRING, ID_TOGGLE_LIVE, toggle_txt)

            for i, (aid, label) in enumerate(SOFTWARE_ANIMATIONS):
                flags = MF_STRING | (MF_CHECKED if aid == cur_anim else 0)
                user32.AppendMenuW(hsub, flags, ID_ANIM_BASE + i, label)
            user32.AppendMenuW(hmenu, MF_POPUP, ctypes.cast(hsub, ctypes.c_void_p).value or 0, "Hızlı Tema Seç")

            usb_flags = MF_STRING | (MF_CHECKED if auto_usb else 0)
            user32.AppendMenuW(hmenu, usb_flags, ID_TOGGLE_AUTO_USB, "USB-C Takılınca Otomatik Başlat")

            rules_flags = MF_STRING | (MF_CHECKED if app_rules_on else 0)
            user32.AppendMenuW(hmenu, rules_flags, ID_TOGGLE_APP_RULES, "Otomatik Uygulama Profilleri")

            idle_flags = MF_STRING | (MF_CHECKED if idle_off else 0)
            user32.AppendMenuW(hmenu, idle_flags, ID_TOGGLE_IDLE_OFF, "Kilitli / Boşta Işıkları Söndür")

            startup_flags = MF_STRING | (MF_CHECKED if startup_on else 0)
            user32.AppendMenuW(hmenu, startup_flags, ID_TOGGLE_STARTUP, "Windows Açılışında Başlat")

            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(hmenu, MF_STRING, ID_EXIT, "Çıkış")

            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(self._hwnd)
            cmd = user32.TrackPopupMenu(
                hmenu,
                TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON | TPM_BOTTOMALIGN,
                pt.x,
                pt.y,
                0,
                self._hwnd,
                None,
            )
            user32.PostMessageW(self._hwnd, WM_NULL, 0, 0)
            if cmd:
                self._handle_command(cmd)
        finally:
            user32.DestroyMenu(hmenu)

    def _handle_command(self, cmd: int) -> None:
        if cmd == ID_OPEN_UI:
            self._on_open_ui()
        elif cmd == ID_TOGGLE_LIVE:
            self._on_toggle_live()
        elif cmd == ID_TOGGLE_AUTO_USB:
            self._on_toggle_auto_usb()
        elif cmd == ID_TOGGLE_APP_RULES:
            self._on_toggle_app_rules()
        elif cmd == ID_TOGGLE_IDLE_OFF:
            self._on_toggle_idle_off()
        elif cmd == ID_TOGGLE_STARTUP:
            self._on_toggle_startup()
        elif cmd == ID_EXIT:
            self._on_exit()
        elif ID_ANIM_BASE <= cmd < ID_ANIM_BASE + len(SOFTWARE_ANIMATIONS):
            aid, _ = SOFTWARE_ANIMATIONS[cmd - ID_ANIM_BASE]
            self._on_select_anim(aid)

    def _wnd_proc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == self._wm_taskbar:
            self._add_icon()
            return 0
        if msg == WM_TRAYICON:
            ev = lparam & 0xFFFF
            if ev == WM_LBUTTONUP:
                self._on_open_ui()
            elif ev == WM_RBUTTONUP:
                self._show_menu()
            return 0
        if msg == WM_WTSSESSION_CHANGE:
            if wparam == WTS_SESSION_LOCK:
                self._on_session_lock(True)
            elif wparam == WTS_SESSION_UNLOCK:
                self._on_session_lock(False)
            return 0
        if msg == WM_CLOSE:
            user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            try:
                wtsapi32.WTSUnRegisterSessionNotification(hwnd)
            except Exception:
                pass
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _run_loop(self) -> None:
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "Vexor82TrayWindowClass"
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        self._hicon = _load_tray_icon(self._icon_path)
        self._hwnd = user32.CreateWindowExW(
            0, cls_name, "Vexor82Tray", 0, 0, 0, 0, 0, None, None, hinst, None
        )
        try:
            wtsapi32.WTSRegisterSessionNotification(self._hwnd, NOTIFY_FOR_THIS_SESSION)
        except Exception:
            pass
        self._add_icon()
        self._ready.set()

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
