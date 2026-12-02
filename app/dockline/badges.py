"""App badges: the small picture an app lays over the corner of its taskbar button (Windows'
ITaskbarList3::SetOverlayIcon) - Discord's unread count, a chat app's status - shown on the app's
icon in the dock, as the taskbar shows it.

Windows keeps no list of these that another program can read. An app's call goes, as a message, to
the window the taskbar names in its "TaskbandHWND" property; the dock names its own small hidden
window there instead, keeps a copy of each badge, and hands every message on to the taskbar's own
window unchanged, so the taskbar (shown again, or when the dock quits) is as it would have been.
Quitting - or, after a crash, the watcher - gives the property back."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap

user32 = ctypes.WinDLL('user32', use_last_error=True) if sys.platform == 'win32' else None

PROP = 'TaskbandHWND'
WM_USER = 0x400
FIRST, LAST = WM_USER + 50, WM_USER + 100     # the messages ITaskbarList sends the taskbar
SET_OVERLAY = WM_USER + 79                    # wParam: the window; lParam: the badge's HICON, or 0
SMTO_ABORTIFHUNG = 0x2

if user32 is not None:
    HWND, WPARAM, LPARAM = wintypes.HWND, ctypes.c_size_t, ctypes.c_ssize_t
    user32.GetPropW.argtypes = [HWND, wintypes.LPCWSTR]
    user32.GetPropW.restype = wintypes.HANDLE
    user32.SetPropW.argtypes = [HWND, wintypes.LPCWSTR, wintypes.HANDLE]
    user32.SetPropW.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = HWND
    user32.FindWindowExW.argtypes = [HWND, HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = HWND
    user32.SendMessageTimeoutW.argtypes = [HWND, wintypes.UINT, WPARAM, LPARAM, wintypes.UINT, wintypes.UINT,
                                           ctypes.POINTER(ctypes.c_size_t)]
    user32.SendMessageTimeoutW.restype = LPARAM
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    TASKBAR_CREATED = user32.RegisterWindowMessageW('TaskbarCreated')
    user32.DefWindowProcW.argtypes = [HWND, wintypes.UINT, WPARAM, LPARAM]
    user32.DefWindowProcW.restype = LPARAM
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.CreateWindowExW.restype = HWND
    user32.DestroyWindow.argtypes = [HWND]
    user32.RegisterClassW.restype = wintypes.ATOM
else:
    TASKBAR_CREATED = -1


class WNDCLASSW(ctypes.Structure):
    _fields_ = [('style', wintypes.UINT), ('lpfnWndProc', ctypes.c_void_p), ('cbClsExtra', ctypes.c_int),
                ('cbWndExtra', ctypes.c_int), ('hInstance', wintypes.HINSTANCE), ('hIcon', wintypes.HICON),
                ('hCursor', wintypes.HANDLE), ('hbrBackground', wintypes.HBRUSH),
                ('lpszMenuName', wintypes.LPCWSTR), ('lpszClassName', wintypes.LPCWSTR)]


def _tray() -> int:
    return int(user32.FindWindowW('Shell_TrayWnd', None) or 0) if user32 is not None else 0


def _alive(hwnd: int) -> bool:
    return bool(hwnd) and user32 is not None and bool(user32.IsWindow(hwnd))


def taskbars_own(tray: int = 0) -> int:
    """The taskbar's own window for these messages: the one inside it Windows names at sign-in."""
    tray = tray or _tray()
    if not tray:
        return 0
    found = int(user32.FindWindowExW(tray, None, 'ReBarWindow32', None) or 0)
    found = int(user32.FindWindowExW(found or tray, None, 'MSTaskSwWClass', None) or 0)
    return found


def give_back() -> None:
    """For the watcher, once the dock has gone: the property names the taskbar's own window again
    if it names one that no longer exists (the dock's)."""
    if user32 is None:
        return
    tray = _tray()
    if not tray:
        return
    named = int(user32.GetPropW(tray, PROP) or 0)
    if not _alive(named):
        own = taskbars_own(tray)
        if own:
            user32.SetPropW(tray, PROP, own)


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t) \
    if user32 is not None else None


_windows: dict[int, 'Badges'] = {}     # each hidden window's keeper, for the one window procedure
_class = ''


def _proc(hwnd, message, wparam, lparam):
    hub = _windows.get(int(hwnd or 0))
    try:
        if hub is not None and FIRST <= message <= LAST:
            return hub.taskbar_message(message, int(wparam or 0), int(lparam or 0))
        if hub is not None and message == TASKBAR_CREATED:   # Explorer started again: name ours once it has
            QTimer.singleShot(2000, hub.hook)
    except Exception as error:                               # never into Windows' hands
        print(f'badges: {error}', file=sys.stderr)
    return user32.DefWindowProcW(hwnd, message, wparam, lparam)


# made once and kept for good: Windows calls it for as long as any such window lives
_PROC = WNDPROC(_proc) if WNDPROC is not None else None


def _make_window(hub: 'Badges') -> int:
    """The hidden window the apps' taskbar messages come to: a plain Windows one, never shown, its
    messages handled as Qt's loop dispatches them (a Qt window is no real window off screen)."""
    global _class
    kernel32 = ctypes.WinDLL('kernel32')
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    instance = kernel32.GetModuleHandleW(None)
    if not _class:
        info = WNDCLASSW()
        info.lpfnWndProc = ctypes.cast(_PROC, ctypes.c_void_p)
        info.hInstance = instance
        info.lpszClassName = 'DocklineBadges'
        user32.RegisterClassW(ctypes.byref(info))
        _class = 'DocklineBadges'
    hwnd = int(user32.CreateWindowExW(0x80, _class, 'Dockline badges', 0x80000000,      # tool, popup
                                      0, 0, 0, 0, None, None, instance, None) or 0)
    if hwnd:
        _windows[hwnd] = hub
    return hwnd


class Badges(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.badges: dict[int, QPixmap] = {}       # window -> the badge its app laid over its button
        self.hwnd = 0                              # the hidden window
        self.taskbar = 0                           # the taskbar's own window, which every message goes on to
        self.hooked = False
        self.keeper = QTimer(self)                 # Explorer may take its property back: name ours again
        self.keeper.setInterval(10000)
        self.keeper.timeout.connect(self.check)

    # -- the property
    def own(self) -> int:
        return self.hwnd

    def start(self) -> None:
        if user32 is None:
            return
        if not self.hwnd:
            self.hwnd = _make_window(self)
        self.hook()
        self.keeper.start()

    def hook(self) -> None:
        tray = _tray()
        own = self.own()
        if not tray or not own:
            return
        named = int(user32.GetPropW(tray, PROP) or 0)
        if named == own:
            self.hooked = True
            return
        # the taskbar's window, or one before ours (another copy, a test); a gone one: the taskbar's own
        self.taskbar = named if _alive(named) else taskbars_own(tray)
        self.hooked = bool(user32.SetPropW(tray, PROP, own))

    def check(self) -> None:
        self.prune()
        if self.hooked:
            self.hook()

    def stop(self) -> None:
        self.keeper.stop()
        if user32 is None or not self.hooked:
            return
        self.hooked = False
        tray = _tray()
        if tray and int(user32.GetPropW(tray, PROP) or 0) == self.own():
            back = self.taskbar if _alive(self.taskbar) else taskbars_own(tray)
            if back:
                user32.SetPropW(tray, PROP, back)

    def close(self) -> None:
        """Given back, and the hidden window gone."""
        self.stop()
        if self.hwnd:
            _windows.pop(self.hwnd, None)
            user32.DestroyWindow(self.hwnd)
            self.hwnd = 0

    # -- the messages
    def taskbar_message(self, message: int, wparam: int, lparam: int) -> int:
        if message == SET_OVERLAY:
            self.set_badge(wparam, lparam)       # copied now: the app may free its icon once answered
        return self.hand_on(message, wparam, lparam)

    def hand_on(self, message: int, wparam: int, lparam: int) -> int:
        target = self.taskbar
        if not _alive(target) or target == self.own():
            target = self.taskbar = taskbars_own()
        if not target:
            return 0
        result = ctypes.c_size_t()
        user32.SendMessageTimeoutW(target, message, wparam, lparam, SMTO_ABORTIFHUNG, 1000, ctypes.byref(result))
        return ctypes.c_ssize_t(result.value).value

    def set_badge(self, hwnd: int, icon: int) -> None:
        pixmap = None
        if icon:
            try:
                image = QImage.fromHICON(icon)
            except Exception:                    # an icon gone already
                image = QImage()
            if not image.isNull():
                pixmap = QPixmap.fromImage(image)
        if pixmap is None:
            if self.badges.pop(hwnd, None) is None:
                return
        else:
            self.badges[hwnd] = pixmap
        self.prune()
        self.changed.emit()

    def prune(self) -> None:
        gone = [hwnd for hwnd in self.badges if not _alive(hwnd)]
        for hwnd in gone:
            del self.badges[hwnd]
        if gone:
            self.changed.emit()

    def badge(self, hwnds) -> QPixmap | None:
        """The badge on the first of these windows that has one."""
        for hwnd in hwnds:
            found = self.badges.get(hwnd)
            if found is not None:
                return found
        return None


_hub: Badges | None = None


def hub() -> Badges:
    global _hub
    if _hub is None:
        _hub = Badges()
    return _hub
