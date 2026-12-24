"""Llamadas Win32: cursor, ventanas visibles, atajo global, inicio con Windows."""

import ctypes
import logging
import sys
from ctypes import wintypes

from PyQt6.QtCore import QAbstractNativeEventFilter

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"
WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def enable_dpi_awareness():
    """Debe llamarse antes de crear QApplication."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()


def cursor_position():
    point = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def monitor_rects():
    """Rectángulos físicos (l, t, r, b) de cada monitor."""
    rects = []
    proc_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HANDLE, wintypes.HDC,
        ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def collect(_monitor, _dc, rect, _data):
        r = rect.contents
        rects.append((r.left, r.top, r.right, r.bottom))
        return True

    ctypes.windll.user32.EnumDisplayMonitors(None, None, proc_type(collect), 0)
    return rects


def window_rects(exclude_pid=None):
    """Rectángulos de las ventanas visibles, de arriba abajo en el orden Z."""
    if not IS_WINDOWS:
        return []
    user32, dwmapi = ctypes.windll.user32, ctypes.windll.dwmapi
    rects = []
    proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def collect(hwnd, _data):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        cloaked = wintypes.DWORD()
        dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        if cloaked.value:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        if pid.value == exclude_pid:
            return True
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(wintypes.HWND(hwnd), name, 64)
        if name.value in ("Progman", "WorkerW"):
            return True
        rect = wintypes.RECT()
        # DWMWA_EXTENDED_FRAME_BOUNDS: sin la sombra invisible de Windows 10/11.
        if dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(hwnd), 9, ctypes.byref(rect), ctypes.sizeof(rect)):
            user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
        if rect.right - rect.left > 24 and rect.bottom - rect.top > 24:
            rects.append((rect.left, rect.top, rect.right, rect.bottom))
        return True

    user32.EnumWindows(proc_type(collect), 0)
    return rects


class GlobalHotkey(QAbstractNativeEventFilter):
    """Atajo global con RegisterHotKey; los avisos llegan al hilo de la interfaz."""

    def __init__(self, app, callback, hotkey_id=0x5153):
        super().__init__()
        self._id = hotkey_id
        self._callback = callback
        self._registered = False
        app.installNativeEventFilter(self)

    def register(self, modifiers, key):
        self.unregister()
        if not IS_WINDOWS:
            return False
        self._registered = bool(ctypes.windll.user32.RegisterHotKey(
            None, self._id, modifiers | MOD_NOREPEAT, key))
        if not self._registered:
            log.warning("El atajo global está ocupado por otro programa")
        return self._registered

    def unregister(self):
        if self._registered:
            ctypes.windll.user32.UnregisterHotKey(None, self._id)
            self._registered = False

    def nativeEventFilter(self, event_type, message):  # noqa: N802
        if bytes(event_type) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == self._id:
                self._callback()
                return True, 0
        return False, 0


def _startup_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --tray'
    from config import BASE_DIR
    pythonw = sys.executable.replace("python.exe", "pythonw.exe")
    return f'"{pythonw}" "{BASE_DIR / "main.py"}" --tray'


def starts_with_windows():
    if not IS_WINDOWS:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, "QuickSnap")
        return True
    except OSError:
        return False


def set_start_with_windows(enabled):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                        winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, "QuickSnap", 0, winreg.REG_SZ, _startup_command())
        else:
            try:
                winreg.DeleteValue(key, "QuickSnap")
            except FileNotFoundError:
                pass
