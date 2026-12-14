"""Pure-ctypes Windows foreground application & open window enumerator."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from typing import Dict, List, Tuple

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
user32.GetLastInputInfo.restype = wintypes.BOOL
kernel32.GetTickCount.restype = wintypes.DWORD
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.LoadImageW.restype = wintypes.HANDLE
user32.LoadImageW.argtypes = [
    wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
    ctypes.c_int, ctypes.c_int, wintypes.UINT,
]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.GetSystemMetrics.argtypes = [ctypes.c_int]

WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
SM_CXICON = 11
SM_CYICON = 12
SM_CXSMICON = 49
SM_CYSMICON = 50
_ICON_CACHE: Dict[str, Tuple[int, int]] = {}

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

_IGNORED_EXES = {
    "textinputhost.exe",
    "shellexperiencehost.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "lockapp.exe",
    "systemsettings.exe",
}


def _get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


def _get_exe_for_hwnd(hwnd: int) -> str:
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not hproc:
        return ""
    try:
        size = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(512)
        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(hproc)
    return ""


def get_foreground_app() -> Tuple[str, str]:
    """Return (exe_name_lower, window_title) of the currently focused window."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ("", "")
    return (_get_exe_for_hwnd(hwnd), _get_window_title(hwnd))


def list_open_apps() -> List[Dict[str, str]]:
    """Return deduplicated list of visible top-level application windows."""
    seen: Dict[str, Dict[str, str]] = {}

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        title = _get_window_title(hwnd)
        if not title or "Vexor 82 Studio" in title:
            return True
        exe = _get_exe_for_hwnd(hwnd)
        if not exe or exe in _IGNORED_EXES:
            return True
        if exe not in seen:
            seen[exe] = {"exe": exe, "title": title}
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return sorted(seen.values(), key=lambda x: x["exe"])


def _get_cached_icons(ico_path: str) -> Tuple[int, int]:
    if ico_path in _ICON_CACHE:
        return _ICON_CACHE[ico_path]
    if not ico_path or not os.path.exists(ico_path):
        return (0, 0)
    cx_sm = max(16, user32.GetSystemMetrics(SM_CXSMICON) or 16)
    cy_sm = max(16, user32.GetSystemMetrics(SM_CYSMICON) or 16)
    cx_lg = max(32, user32.GetSystemMetrics(SM_CXICON) or 32)
    cy_lg = max(32, user32.GetSystemMetrics(SM_CYICON) or 32)
    h_sm = user32.LoadImageW(None, ico_path, IMAGE_ICON, cx_sm, cy_sm, LR_LOADFROMFILE) or 0
    h_lg = user32.LoadImageW(None, ico_path, IMAGE_ICON, cx_lg, cy_lg, LR_LOADFROMFILE) or 0
    if h_sm or h_lg:
        _ICON_CACHE[ico_path] = (h_sm, h_lg)
    return (h_sm, h_lg)


def apply_window_icon(ico_path: str) -> bool:
    """Apply the native .ico to any open Vexor 82 Studio window (taskbar + titlebar)."""
    h_sm, h_lg = _get_cached_icons(ico_path)
    if not (h_sm or h_lg):
        return False
    applied = False

    def _cb(hwnd: int, _lparam: int) -> bool:
        nonlocal applied
        if not user32.IsWindowVisible(hwnd):
            return True
        if "Vexor 82 Studio" in _get_window_title(hwnd):
            if h_sm:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, h_sm)
            if h_lg:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, h_lg)
            applied = True
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return applied


def focus_app_window(ico_path: str = "") -> bool:
    """Bring an existing Vexor 82 Studio window to the foreground if open."""
    found: list[int] = []

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        title = _get_window_title(hwnd)
        if "Vexor 82 Studio" in title:
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    if not found:
        return False
    hwnd = found[0]
    if ico_path:
        apply_window_icon(ico_path)
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    return True


def get_idle_seconds() -> float:
    """Return seconds elapsed since the last keyboard or mouse input."""
    lii = _LASTINPUTINFO(ctypes.sizeof(_LASTINPUTINFO), 0)
    if not user32.GetLastInputInfo(ctypes.byref(lii)):
        return 0.0
    elapsed_ms = (kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF
    return elapsed_ms / 1000.0
