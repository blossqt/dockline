"""Windows calls through ctypes: app bars, the taskbar, top-level windows, keys and glass."""

from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from dataclasses import dataclass, field

user32 = ctypes.WinDLL('user32', use_last_error=True)
shell32 = ctypes.WinDLL('shell32')
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
dwmapi = ctypes.WinDLL('dwmapi')

HWND = wintypes.HWND
LRESULT = ctypes.c_ssize_t

# ---------------------------------------------------------------- prototypes

user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
user32.RegisterWindowMessageW.restype = wintypes.UINT
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = HWND
user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
user32.IsWindowVisible.argtypes = [HWND]
user32.IsIconic.argtypes = [HWND]
user32.GetWindow.argtypes = [HWND, wintypes.UINT]
user32.GetWindow.restype = HWND
user32.GetWindowLongPtrW.argtypes = [HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetClassLongPtrW.argtypes = [HWND, ctypes.c_int]
user32.GetClassLongPtrW.restype = ctypes.c_size_t
user32.GetWindowTextLengthW.argtypes = [HWND]
user32.GetWindowTextW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetForegroundWindow.restype = HWND
user32.SetForegroundWindow.argtypes = [HWND]
user32.SwitchToThisWindow.argtypes = [HWND, wintypes.BOOL]
user32.BringWindowToTop.argtypes = [HWND]
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.PostMessageW.argtypes = [HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageTimeoutW.argtypes = [HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT,
                                       wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
user32.SendMessageTimeoutW.restype = LRESULT
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
dwmapi.DwmGetWindowAttribute.argtypes = [HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwmapi.DwmSetWindowAttribute.argtypes = [HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumChildWindows.argtypes = [HWND, WNDENUMPROC, wintypes.LPARAM]

# ---------------------------------------------------------------- app bars

class APPBARDATA(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('hWnd', HWND), ('uCallbackMessage', wintypes.UINT),
                ('uEdge', wintypes.UINT), ('rc', wintypes.RECT), ('lParam', wintypes.LPARAM)]


shell32.SHAppBarMessage.argtypes = [wintypes.DWORD, ctypes.POINTER(APPBARDATA)]
shell32.SHAppBarMessage.restype = ctypes.c_size_t

ABM_NEW, ABM_REMOVE, ABM_QUERYPOS, ABM_SETPOS, ABM_GETSTATE = 0, 1, 2, 3, 4
ABM_SETSTATE = 10
ABE_TOP, ABE_BOTTOM = 1, 3
ABN_STATECHANGE, ABN_POSCHANGED, ABN_FULLSCREENAPP = 0, 1, 2
ABS_AUTOHIDE, ABS_ALWAYSONTOP = 1, 2

APPBAR_MESSAGE = user32.RegisterWindowMessageW('DocklineAppBar')
# Windows' shell hook, as the taskbar gets it: windows created, destroyed, activated, flashing
SHELL_HOOK_MESSAGE = user32.RegisterWindowMessageW('SHELLHOOK')
HSHELL_WINDOWCREATED, HSHELL_WINDOWDESTROYED, HSHELL_WINDOWACTIVATED, HSHELL_REDRAW = 1, 2, 4, 6
HSHELL_RUDEAPPACTIVATED, HSHELL_FLASH = 0x8004, 0x8006
user32.RegisterShellHookWindow.argtypes = [HWND]
user32.DeregisterShellHookWindow.argtypes = [HWND]


class AppBar:
    """The dock as a Windows app bar: Windows keeps maximised windows clear of it and tells it
    when a program goes full screen."""

    def __init__(self, hwnd: int):
        self.hwnd = hwnd
        self.registered = False

    def _data(self) -> APPBARDATA:
        data = APPBARDATA()
        data.cbSize = ctypes.sizeof(APPBARDATA)
        data.hWnd = self.hwnd
        data.uCallbackMessage = APPBAR_MESSAGE
        return data

    def register(self) -> None:
        if not self.registered:
            self.registered = bool(shell32.SHAppBarMessage(ABM_NEW, ctypes.byref(self._data())))

    def remove(self) -> None:
        if self.registered:
            shell32.SHAppBarMessage(ABM_REMOVE, ctypes.byref(self._data()))
            self.registered = False

    def place(self, edge: int, screen: tuple[int, int, int, int], thickness: int) -> tuple[int, int, int, int]:
        """Reserve a band of the screen along an edge (physical pixels); returns the band given."""
        self.register()
        data = self._data()
        data.uEdge = edge
        left, top, right, bottom = screen
        data.rc = wintypes.RECT(left, top, right, bottom)
        if edge == ABE_TOP:
            data.rc.bottom = top + thickness
        else:
            data.rc.top = bottom - thickness
        shell32.SHAppBarMessage(ABM_QUERYPOS, ctypes.byref(data))
        if edge == ABE_TOP:
            data.rc.bottom = data.rc.top + thickness
        else:
            data.rc.top = data.rc.bottom - thickness
        shell32.SHAppBarMessage(ABM_SETPOS, ctypes.byref(data))
        return data.rc.left, data.rc.top, data.rc.right, data.rc.bottom


# ---------------------------------------------------------------- the Windows taskbar

def _class_name(hwnd) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def taskbars() -> list[int]:
    found = []
    main = user32.FindWindowW('Shell_TrayWnd', None)
    if main:
        found.append(main)

    def each(hwnd, _):
        if _class_name(hwnd) == 'Shell_SecondaryTrayWnd':
            found.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(each), 0)
    return found


def _taskbar_data() -> APPBARDATA:
    data = APPBARDATA()
    data.cbSize = ctypes.sizeof(APPBARDATA)
    data.hWnd = user32.FindWindowW('Shell_TrayWnd', None)
    return data


def taskbar_state() -> int:
    return int(shell32.SHAppBarMessage(ABM_GETSTATE, ctypes.byref(_taskbar_data())))


def set_taskbar_state(state: int) -> None:
    data = _taskbar_data()
    data.lParam = state
    shell32.SHAppBarMessage(ABM_SETSTATE, ctypes.byref(data))


def show_taskbars(show: bool) -> None:
    for hwnd in taskbars():
        user32.ShowWindow(hwnd, 5 if show else 0)


def taskbar_visible() -> bool:
    hwnd = user32.FindWindowW('Shell_TrayWnd', None)
    return bool(hwnd and user32.IsWindowVisible(hwnd))


START_CLASSES = {'Windows.UI.Core.CoreWindow', 'XamlExplorerHostIslandWindow', 'Shell_TrayWnd',
                 'Shell_SecondaryTrayWnd', 'NotifyIconOverflowWindow', 'TopLevelWindowForOverflowXamlIsland'}
# ShellHost's window, the size of the whole display and without a title bar, that newer Windows 11
# builds (26300) draw Search and the flyouts in. Taken for a full-screen game, it slid the bar away
# while Search was open (2026-12-03). Not in START_CLASSES: the hidden Windows taskbar stays hidden.
SHELL_FRAME_CLASSES = {'ShellUXFrameWindowClass'}


def shell_in_front() -> bool:
    """Start, search, quick settings or the taskbar itself is the foreground window."""
    hwnd = user32.GetForegroundWindow()
    return bool(hwnd) and _class_name(hwnd) in START_CLASSES


# The programs that draw Start, Search and the notification and quick settings panels (Windows 10 and 11)
SHELL_HOSTS = {'startmenuexperiencehost.exe', 'shellexperiencehost.exe', 'shellhost.exe', 'searchhost.exe',
               'searchapp.exe', 'searchui.exe'}
IMMERSIVE_CLASSES = {'Windows.UI.Core.CoreWindow', 'XamlExplorerHostIslandWindow'}
VK_ESCAPE = 0x1B


def window_rect(hwnd) -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def shell_over(hwnd) -> int:
    """Start, Search or another of Windows' own panels is the foreground window and covers hwnd: its
    window, or 0. Windows keeps those panels in a layer above every program's always-on-top windows,
    so nothing of the dock's can be shown over them."""
    front = foreground()
    if not front or not hwnd or front == hwnd:
        return 0
    return shell_covering(window_rect(hwnd))


def shell_covering(rect) -> int:
    """Start, Search or another of Windows' own panels is the foreground window over rect (left, top,
    right, bottom, on screen): its window, or 0. For a card or menu about to open there."""
    front = shell_panel(foreground())
    if not front:
        return 0
    a, b = window_rect(front), rect
    overlaps = max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])
    return front if overlaps else 0


def shell_program(path: str) -> bool:
    """The program at path draws Start, Search or the notification and quick settings panels."""
    return os.path.basename(path or '').lower() in SHELL_HOSTS


def shell_panel(hwnd) -> int:
    """hwnd is Start, Search or another of Windows' own panels (not the taskbar): hwnd, else 0."""
    if not hwnd:
        return 0
    program = os.path.basename(process_path(window_pid(hwnd))).lower()
    if shell_program(program) or (program == 'explorer.exe' and _class_name(hwnd) in IMMERSIVE_CLASSES):
        return hwnd
    return 0


def shell_gone(hwnd) -> bool:
    """Start or Search has been put away: Windows cloaks its window (about 165 ms after Esc here) and
    then plays its slide-away, which takes about as long again."""
    if not hwnd or not user32.IsWindowVisible(hwnd):
        return True
    cloaked = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), 4)
    return bool(cloaked.value)


def dismiss_shell(front) -> bool:
    """Close Start or the like as Esc does, only while that same window is in front: the key must
    never reach anything else, such as a game behind it."""
    if not front or foreground() != front:
        return False
    press(VK_ESCAPE)
    return True


# ---------------------------------------------------------------- top-level windows

GWL_EXSTYLE, GWL_STYLE = -20, -16
WS_CAPTION = 0x00C00000
user32.IsZoomed.argtypes = [HWND]
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, WS_EX_NOACTIVATE = 0x80, 0x40000, 0x08000000
GW_OWNER = 4
DWMWA_CLOAKED = 14
SKIP_CLASSES = {'Progman', 'WorkerW', 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd'}


@dataclass
class Window:
    hwnd: int
    title: str
    pid: int
    path: str


@dataclass
class Group:
    """The windows of one program, as the taskbar groups them."""
    path: str
    windows: list[Window] = field(default_factory=list)
    pinned: bool = False
    app_id: str = ''          # set when the program's windows belong to several apps (Overwolf's): this one's
    web: bool = False         # a browser's web app (Homework Hub in Edge): its windows share the browser's process
    icon: tuple[str, int] = ('', 0)   # the icon its windows name for the taskbar (Git Bash's), if any
    name: str = ''            # the name its windows give for the taskbar ("Git Bash"), if any


def window_title(hwnd) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ''
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def window_pid(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


_paths: dict[int, str] = {}


def process_path(pid: int) -> str:
    if pid in _paths:
        return _paths[pid]
    handle = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    path = ''
    if handle:
        try:
            size = wintypes.DWORD(1024)
            buffer = ctypes.create_unicode_buffer(1024)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                path = buffer.value
        finally:
            kernel32.CloseHandle(handle)
    if len(_paths) > 512:
        _paths.clear()
    _paths[pid] = path
    return path


def _store_app_pid(hwnd, frame_pid: int) -> int:
    """A Store app's frame belongs to ApplicationFrameHost; the app itself owns a child window."""
    found = [frame_pid]

    def each(child, _):
        pid = window_pid(child)
        if pid != frame_pid:
            found[0] = pid
            return False
        return True

    user32.EnumChildWindows(hwnd, WNDENUMPROC(each), 0)
    return found[0]


_TITLE_ROOM = 512             # letters read of a title at once; a longer one is asked for its length
_APPS_FRESH = 0.5             # s a look at the open windows is good for, unless Windows said one changed
_apps_seen: tuple[float, int, list] = (-1.0, 0, [])


def forget_app_windows() -> None:
    """Windows told of a window opening, closing, coming to the front or changing title: the next
    app_windows() looks again."""
    global _apps_seen
    _apps_seen = (-1.0, 0, [])


def app_windows(own_pid: int) -> list[Window]:
    """The windows the taskbar would show, in Windows' z-order. Each display's bar asks every
    second: one look serves them all (a tenth of Dockline's time was this walk, 2026-12-01)."""
    global _apps_seen
    at, pid, seen = _apps_seen
    now = time.monotonic()
    if pid == own_pid and 0 <= now - at < _APPS_FRESH:
        return list(seen)
    found = _app_windows(own_pid)
    _apps_seen = (now, own_pid, found)
    return list(found)


def _app_windows(own_pid: int) -> list[Window]:
    """Asked of every window there is, hidden ones too (a few hundred), so its answers share one buffer
    and one number, and a title is read in one call."""
    found: list[Window] = []
    visible = user32.IsWindowVisible
    text = ctypes.create_unicode_buffer(_TITLE_ROOM)
    number = wintypes.DWORD()
    to_number = ctypes.byref(number)

    def each(hwnd, _):
        if not visible(hwnd):
            return True
        ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        app = ex & WS_EX_APPWINDOW
        if not app and (ex & WS_EX_TOOLWINDOW or ex & WS_EX_NOACTIVATE or user32.GetWindow(hwnd, GW_OWNER)):
            return True
        length = user32.GetWindowTextW(hwnd, text, _TITLE_ROOM)
        title = '' if length <= 0 else text.value if length < _TITLE_ROOM - 1 else window_title(hwnd)
        if not title:
            return True
        number.value = 0
        dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, to_number, 4)
        if number.value:
            return True
        text.value = ''
        user32.GetClassNameW(hwnd, text, _TITLE_ROOM)
        cls = text.value
        if cls in SKIP_CLASSES:
            return True
        number.value = 0
        user32.GetWindowThreadProcessId(hwnd, to_number)
        pid = number.value
        if pid == own_pid:
            return True
        if cls == 'ApplicationFrameWindow':
            pid = _store_app_pid(hwnd, pid)
        found.append(Window(hwnd, title, pid, process_path(pid)))
        return True

    user32.EnumWindows(WNDENUMPROC(each), 0)
    return found


def window_set_icon(hwnd) -> int:
    """The large icon a window was given (WM_SETICON), not its class's; 0 if none. A program whose
    file carries only a placeholder often sets its real icon this way."""
    result = ctypes.c_size_t()
    if user32.SendMessageTimeoutW(hwnd, 0x7F, 1, 0, 0x2, 50, ctypes.byref(result)):   # ICON_BIG
        return result.value
    return 0


def window_icon(hwnd) -> int:
    """The icon a window shows in its title bar (an HICON), or 0."""
    for kind in (1, 2, 0):                       # ICON_BIG, ICON_SMALL2, ICON_SMALL
        result = ctypes.c_size_t()
        if user32.SendMessageTimeoutW(hwnd, 0x7F, kind, 0, 0x2, 50, ctypes.byref(result)) and result.value:
            return result.value
    for index in (-14, -34):                     # GCLP_HICON, GCLP_HICONSM
        value = user32.GetClassLongPtrW(hwnd, index)
        if value:
            return value
    return 0


# -- an app's own icon, where its program file has none
#
# A program file with no icon in it gets the shell's blank "program" picture, and that is what a
# Store app (its .exe sits in WindowsApps, often without one) or a program that sets its icon only
# on its windows showed on the dock. The taskbar instead asks for the app by its AppUserModelID:
# a packaged app's logo comes from its package, through the shell's Apps folder.

shell32.ExtractIconExW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
shell32.ExtractIconExW.restype = wintypes.UINT
shell32.SHCreateItemFromParsingName.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                                ctypes.POINTER(ctypes.c_void_p)]
shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
shell32.SHGetPropertyStoreForWindow.argtypes = [HWND, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long
kernel32.GetApplicationUserModelId.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.UINT), wintypes.LPWSTR]
kernel32.GetApplicationUserModelId.restype = ctypes.c_long
_ole32 = ctypes.WinDLL('ole32')
_ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
_ole32.CoInitializeEx.restype = ctypes.c_long
_ole32.PropVariantClear.argtypes = [ctypes.c_void_p]
_gdi32 = ctypes.WinDLL('gdi32')
_gdi32.GetObjectW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p]
_gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HANDLE, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                             ctypes.c_void_p, wintypes.UINT]
_gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
user32.GetDC.argtypes = [HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [HWND, wintypes.HDC]


class _GUID(ctypes.Structure):
    _fields_ = [('Data1', wintypes.DWORD), ('Data2', wintypes.WORD), ('Data3', wintypes.WORD),
                ('Data4', ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text: str) -> '_GUID':
        import uuid
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [('fmtid', _GUID), ('pid', wintypes.DWORD)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [('vt', wintypes.WORD), ('reserved', wintypes.WORD * 3), ('pointer', ctypes.c_void_p),
                ('rest', ctypes.c_void_p)]


class _BITMAP(ctypes.Structure):
    _fields_ = [('bmType', wintypes.LONG), ('bmWidth', wintypes.LONG), ('bmHeight', wintypes.LONG),
                ('bmWidthBytes', wintypes.LONG), ('bmPlanes', wintypes.WORD), ('bmBitsPixel', wintypes.WORD),
                ('bmBits', ctypes.c_void_p)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG), ('biHeight', wintypes.LONG),
                ('biPlanes', wintypes.WORD), ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD),
                ('biSizeImage', wintypes.DWORD), ('biXPelsPerMeter', wintypes.LONG),
                ('biYPelsPerMeter', wintypes.LONG), ('biClrUsed', wintypes.DWORD), ('biClrImportant', wintypes.DWORD)]


_IID_IPropertyStore = _GUID.of('886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99')
_IID_IShellItemImageFactory = _GUID.of('BCC18B79-BA16-442F-80C4-8A59C30C463B')
_PKEY_AppUserModel_ID = _PROPERTYKEY(_GUID.of('9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3'), 5)
_PKEY_RelaunchCommand = _PROPERTYKEY(_GUID.of('9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3'), 2)
_PKEY_RelaunchIconResource = _PROPERTYKEY(_GUID.of('9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3'), 3)
_PKEY_RelaunchDisplayNameResource = _PROPERTYKEY(_GUID.of('9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3'), 4)
_VT_LPWSTR = 31


def _com(obj: ctypes.c_void_p, index: int, *args, argtypes=(), restype=ctypes.c_long):
    """Call method index of a COM object's vtable."""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtable[index])(obj, *args)


def _com_release(obj: ctypes.c_void_p) -> None:
    if obj:
        _com(obj, 2, restype=wintypes.ULONG)


_icon_counts: dict[str, bool] = {}


def has_own_icon(path: str) -> bool:
    """Whether a program file carries an icon of its own. One without gets the shell's blank one.
    Anything else (a shortcut, a document, a folder) is left to the shell, which shows it well."""
    if not path.lower().endswith(('.exe', '.dll', '.scr', '.cpl')):
        return True
    key = path.lower()
    if key not in _icon_counts:
        try:
            _icon_counts[key] = shell32.ExtractIconExW(path, -1, None, None, 0) > 0
        except OSError:
            _icon_counts[key] = True
    return _icon_counts[key]


def package_app_id(pid: int) -> str:
    """A packaged (Store or MSIX) app's AppUserModelID, from its process; '' for any other program."""
    handle = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ''
    try:
        length = wintypes.UINT(256)
        buffer = ctypes.create_unicode_buffer(256)
        if kernel32.GetApplicationUserModelId(handle, ctypes.byref(length), buffer) == 0:
            return buffer.value
        return ''
    finally:
        kernel32.CloseHandle(handle)


def window_app_id(hwnd) -> str:
    """The AppUserModelID a window gives itself (as the taskbar groups by), or ''."""
    return window_strings(hwnd, (_PKEY_AppUserModel_ID,))[0]


def window_strings(hwnd, keys) -> list[str]:
    """Text properties a window gives itself for the taskbar ('' for each it does not give)."""
    found = [''] * len(keys)
    _ole32.CoInitializeEx(None, 0x2)          # already so on Qt's thread, which is fine
    store = ctypes.c_void_p()
    if shell32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(_IID_IPropertyStore), ctypes.byref(store)) < 0:
        return found
    try:
        for index, key in enumerate(keys):
            value = _PROPVARIANT()
            if _com(store, 5, ctypes.byref(key), ctypes.byref(value),
                    argtypes=(ctypes.c_void_p, ctypes.c_void_p)) < 0:               # IPropertyStore::GetValue
                continue
            try:
                if value.vt == _VT_LPWSTR and value.pointer:
                    found[index] = ctypes.wstring_at(value.pointer)
            finally:
                _ole32.PropVariantClear(ctypes.byref(value))
        return found
    finally:
        _com_release(store)


@dataclass(frozen=True)
class Relaunch:
    """What a window tells the taskbar starts it, when that is not its own program: Git Bash's
    window is mintty.exe's, but names git-bash.exe, its icon and "Git Bash". The taskbar shows
    such a window as that app, not as the program that drew it."""
    program: str
    arguments: str = ''
    icon: str = ''
    icon_index: int = 0
    name: str = ''


def split_command(command: str) -> tuple[str, str]:
    """A command line's program and the rest. An unquoted program may have spaces in its path
    (mintty gives C:\\Program Files\\Git\\git-bash.exe so): the first .exe ends it."""
    command = os.path.expandvars(command.strip())
    if command.startswith('"'):
        end = command.find('"', 1)
        if end < 0:
            return command[1:].strip(), ''
        return command[1:end].strip(), command[end + 1:].strip()
    lower = command.lower()
    end = lower.find('.exe')
    if end >= 0 and (end + 4 == len(command) or command[end + 4].isspace()):
        return command[:end + 4], command[end + 4:].strip()
    program, _, rest = command.partition(' ')
    return program, rest.strip()


def icon_resource(text: str) -> tuple[str, int]:
    """An icon resource as the shell writes one: "path,index" (a negative index is a resource id),
    or a plain path (its first icon)."""
    text = os.path.expandvars(text.strip())
    path, comma, number = text.rpartition(',')
    if comma and number.strip().lstrip('-').isdigit():
        return path.strip().strip('"'), int(number)
    return text.strip('"'), 0


_shlwapi = ctypes.WinDLL('shlwapi')          # SHLoadIndirectString lives here, not in shell32
_shlwapi.SHLoadIndirectString.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.UINT, ctypes.c_void_p]
_shlwapi.SHLoadIndirectString.restype = ctypes.c_long


def indirect_text(text: str) -> str:
    """A name as the shell shows it: "@file,-id" resource strings looked up, others as they are."""
    if not text.startswith('@'):
        return text
    buffer = ctypes.create_unicode_buffer(512)
    if _shlwapi.SHLoadIndirectString(text, buffer, 512, None) == 0:
        return buffer.value
    return ''


def window_relaunch(hwnd, own_path: str = '') -> Relaunch | None:
    """The app a window says it belongs to, when it names one other than its own program
    (own_path). The taskbar heeds these only on a window that also gives its own AppUserModelID."""
    app_id, command, icon, name = window_strings(hwnd, (_PKEY_AppUserModel_ID, _PKEY_RelaunchCommand,
                                                        _PKEY_RelaunchIconResource,
                                                        _PKEY_RelaunchDisplayNameResource))
    if not app_id or not command:
        return None
    program, arguments = split_command(command)
    if not program.lower().endswith('.exe') or not os.path.isfile(program):
        return None
    icon_path, icon_index = icon_resource(icon) if icon else ('', 0)
    if icon_path and not os.path.isfile(icon_path):
        icon_path, icon_index = '', 0
    found = Relaunch(program, arguments, icon_path, icon_index, indirect_text(name.strip()))
    if os.path.normcase(program) == os.path.normcase(own_path):
        return None                            # its own program (a browser profile's window): shown as before
    return found


_relaunches: dict[int, tuple[float, Relaunch | None]] = {}


def window_relaunches(windows: list['Window']) -> dict[int, Relaunch]:
    """Each window's Relaunch, for those that give one. Kept per window while it is open; a window
    that gives none yet is asked again a little later (a program may set them just after showing it)."""
    alive = {w.hwnd for w in windows}
    for hwnd in [h for h in _relaunches if h not in alive]:
        del _relaunches[hwnd]
    now = time.monotonic()
    found: dict[int, Relaunch] = {}
    for window in windows:
        known = _relaunches.get(window.hwnd)
        if known is None or (known[1] is None and now - known[0] > 5.0):
            try:
                known = _relaunches[window.hwnd] = (now, window_relaunch(window.hwnd, window.path))
            except OSError:
                known = _relaunches[window.hwnd] = (now, None)
        if known[1] is not None:
            found[window.hwnd] = known[1]
    return found


shell32.SHGetPropertyStoreFromParsingName.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_int,
                                                     ctypes.c_void_p, ctypes.c_void_p]
shell32.SHGetPropertyStoreFromParsingName.restype = ctypes.c_long


def file_app_id(path: str) -> str:
    """The AppUserModelID a shortcut names (a pinned Store app's), or ''."""
    if not path:
        return ''
    _ole32.CoInitializeEx(None, 0x2)
    store = ctypes.c_void_p()
    if shell32.SHGetPropertyStoreFromParsingName(path, None, 0, ctypes.byref(_IID_IPropertyStore),
                                                 ctypes.byref(store)) < 0 or not store:
        return ''
    try:
        value = _PROPVARIANT()
        if _com(store, 5, ctypes.byref(_PKEY_AppUserModel_ID), ctypes.byref(value),
                argtypes=(ctypes.c_void_p, ctypes.c_void_p)) < 0:
            return ''
        try:
            return ctypes.wstring_at(value.pointer) if value.vt == _VT_LPWSTR and value.pointer else ''
        finally:
            _ole32.PropVariantClear(ctypes.byref(value))
    finally:
        _com_release(store)


def app_id_of(window: 'Window') -> tuple[str, bool]:
    """A window's app as the taskbar knows it: its AppUserModelID, and whether that is a package's."""
    packaged = package_app_id(window.pid)
    if packaged:
        return packaged, True
    return window_app_id(window.hwnd), False


def app_id_image(app_id: str, size: int) -> tuple[bytes, int, int] | None:
    """The icon the shell's Apps folder shows for an AppUserModelID, about size pixels square, as
    top-down premultiplied BGRA rows (bytes, width, height); None when the shell has no such app."""
    if not app_id or size <= 0:
        return None
    _ole32.CoInitializeEx(None, 0x2)
    factory = ctypes.c_void_p()
    if shell32.SHCreateItemFromParsingName('shell:AppsFolder\\' + app_id, None,
                                           ctypes.byref(_IID_IShellItemImageFactory),
                                           ctypes.byref(factory)) < 0 or not factory:
        return None
    bitmap = wintypes.HANDLE()
    try:
        wanted = wintypes.SIZE(size, size)
        if _com(factory, 3, wanted, 0x4, ctypes.byref(bitmap),          # GetImage(SIIGBF_ICONONLY)
                argtypes=(wintypes.SIZE, ctypes.c_int, ctypes.c_void_p)) < 0 or not bitmap:
            return None
    finally:
        _com_release(factory)
    try:
        info = _BITMAP()
        if not _gdi32.GetObjectW(bitmap, ctypes.sizeof(info), ctypes.byref(info)):
            return None
        width, height = info.bmWidth, abs(info.bmHeight)
        if width <= 0 or height <= 0:
            return None
        header = _BITMAPINFOHEADER(ctypes.sizeof(_BITMAPINFOHEADER), width, -height, 1, 32, 0)
        pixels = ctypes.create_string_buffer(width * height * 4)
        dc = user32.GetDC(None)
        try:
            rows = _gdi32.GetDIBits(dc, bitmap, 0, height, pixels, ctypes.byref(header), 0)   # DIB_RGB_COLORS
        finally:
            user32.ReleaseDC(None, dc)
        if rows != height:
            return None
        data = pixels.raw
        if not any(data[3::4]):                # no alpha at all: an opaque picture, not a cut-out icon
            opaque = bytearray(data)
            opaque[3::4] = b'\xff' * (width * height)
            data = bytes(opaque)
        elif not _premultiplied(data):
            data = _premultiply(data)          # its see-through edges came out as stray colours (2026-11-27)
        return data, width, height
    finally:
        _gdi32.DeleteObject(bitmap)


def _premultiplied(data: bytes) -> bool:
    """Whether BGRA pixels are premultiplied: then no colour is brighter than its pixel's alpha."""
    return all(data[n] <= a and data[n + 1] <= a and data[n + 2] <= a
               for n, a in zip(range(0, len(data), 4), data[3::4]) if a < 255)


def _premultiply(data: bytes) -> bytes:
    out = bytearray(data)
    for n in range(0, len(out), 4):
        a = out[n + 3]
        if a < 255:
            out[n] = out[n] * a // 255
            out[n + 1] = out[n + 1] * a // 255
            out[n + 2] = out[n + 2] * a // 255
    return bytes(out)


shell32.SHDefExtractIconW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.UINT, ctypes.c_void_p,
                                      ctypes.c_void_p, wintypes.UINT]
shell32.SHDefExtractIconW.restype = ctypes.c_long
user32.DestroyIcon.argtypes = [wintypes.HANDLE]


def file_icon(path: str, index: int, size: int) -> int:
    """Icon number index (or resource id, if negative) of a program, library or .ico file, drawn at
    size pixels: an HICON the caller destroys with destroy_icon, or 0."""
    large = wintypes.HANDLE()
    try:
        if shell32.SHDefExtractIconW(path, index, 0, ctypes.byref(large), None, size & 0xFFFF) != 0:
            return 0
    except OSError:
        return 0
    return large.value or 0


def destroy_icon(handle: int) -> None:
    if handle:
        user32.DestroyIcon(handle)


def icon_beside(path: str, dark: bool = False) -> str:
    """An .ico file next to a program and named as it is (ask-browser.ico by ask_browser.exe), or '';
    in dark mode its -dark one if it ships one, as such a program shows on its windows then.
    Some programs carry only a placeholder icon in the file and ship their real one this way."""
    folder, name = os.path.split(path)

    def plain(text: str) -> str:
        return text.lower().replace('-', '_').replace(' ', '_')
    stem = plain(os.path.splitext(name)[0])
    try:
        icons = {plain(os.path.splitext(other)[0]): other for other in os.listdir(folder)
                 if other.lower().endswith('.ico')}
    except OSError:
        return ''
    for wanted in ((stem + '_dark', stem) if dark else (stem,)):
        if wanted in icons:
            return os.path.join(folder, icons[wanted])
    return ''


# -- the program behind a local web app
#
# A program can show its window as a browser's web app on a page it serves itself (Homework Hub
# opens Edge with --app=http://127.0.0.1:<port>/). Such a window gives only the page's small
# icon; the program's own file has the large one, and starting the program opens the app again.
# The browser holds a connection to the program's port: that tells which program it is.

class _TCPROW(ctypes.Structure):
    _fields_ = [('state', wintypes.DWORD), ('local_addr', wintypes.DWORD), ('local_port', wintypes.DWORD),
                ('remote_addr', wintypes.DWORD), ('remote_port', wintypes.DWORD), ('pid', wintypes.DWORD)]


def tcp_connections() -> list[tuple[int, int, int, int, int, int]]:
    """Every IPv4 TCP connection and listener: (state, local address, local port, remote address,
    remote port, owning process). Addresses as their first byte first, ports as numbers."""
    iphlpapi = ctypes.WinDLL('iphlpapi')
    size = wintypes.DWORD(0)
    iphlpapi.GetExtendedTcpTable(None, ctypes.byref(size), False, 2, 5, 0)    # AF_INET, OWNER_PID_ALL
    for _ in range(3):
        buffer = ctypes.create_string_buffer(size.value + 4096)
        size = wintypes.DWORD(len(buffer))
        if iphlpapi.GetExtendedTcpTable(buffer, ctypes.byref(size), False, 2, 5, 0) == 0:
            break
    else:
        return []
    count = ctypes.c_uint32.from_buffer(buffer).value
    rows = (_TCPROW * count).from_buffer(buffer, 4)

    def port(value: int) -> int:
        return ((value & 0xFF) << 8) | ((value >> 8) & 0xFF)
    return [(r.state, r.local_addr, port(r.local_port), r.remote_addr, port(r.remote_port), r.pid) for r in rows]


def _letters(text: str) -> str:
    return ''.join(c for c in text.lower() if c.isalnum())


def local_server(browser: str, title: str = '', connections=None) -> str:
    """The program serving the pages a browser has open on this PC's own address (127.x): its file,
    or '' when there is none or no telling which (several, none named like the window's title).
    The browser drops its connection once the page is idle; then the one program listening on
    this PC that is named like the window's title (HomeworkHub.exe, "Homework Hub") is taken.
    Browsers and Windows' own services are never it."""
    if connections is None:
        try:
            connections = tcp_connections()
        except OSError:
            return ''
    browser = browser.lower()
    listening = {}
    for state, local_addr, local_port, _remote, _rport, pid in connections:
        if state == 2 and (local_addr & 0xFF) in (0, 127):                     # MIB_TCP_STATE_LISTEN
            listening.setdefault(local_port, pid)
    windows_folder = os.environ.get('WINDIR', r'C:\Windows').lower() + '\\'

    def server_at(port: int) -> str:
        server = process_path(listening[port])
        if not server or server.lower() == browser or listening[port] == os.getpid() \
                or os.path.basename(server).lower() in _NOT_SERVERS or server.lower().startswith(windows_folder):
            return ''
        return server

    def named(found: set) -> set:
        stems = {f: _letters(os.path.splitext(os.path.basename(f))[0]) for f in found}
        hits = [f for f, stem in stems.items() if len(stem) >= 4 and stem in _letters(title)]
        return set(hits) if len(hits) == 1 else set()

    found = set()
    for state, _local, _lport, remote_addr, remote_port, pid in connections:
        if state != 5 or remote_addr & 0xFF != 127 or remote_port not in listening:   # ESTABLISHED
            continue
        if process_path(pid).lower() == browser and server_at(remote_port):
            found.add(server_at(remote_port))
    if not found:                                      # the page is idle: by name alone
        found = named({s for s in map(server_at, listening) if s})
    elif len(found) > 1:
        found = named(found)
    return found.pop() if found else ''


_NOT_SERVERS = {'msedge.exe', 'chrome.exe', 'brave.exe', 'firefox.exe', 'opera.exe', 'vivaldi.exe',
                'msedgewebview2.exe', 'svchost.exe', 'system'}
_servers: dict[tuple[str, int], tuple[float, str]] = {}


def web_app_server(window: 'Window', app_id: str) -> str:
    """local_server() for a web app's window on a page of this PC's own (an AppUserModelID such as
    MSEdge.127.0.0.1_/ or MSEdge.localhost_/). Once found it is kept for that window; while not
    found it is looked for again at most every 20 seconds."""
    host = app_id.lower().partition('.')[2]
    if not (host.startswith('127.') or host.startswith('localhost_')):
        return ''
    now = time.monotonic()
    key = (app_id.lower(), window.hwnd)
    known = _servers.get(key)
    if known is None or (not known[1] and now - known[0] > 20):
        if len(_servers) > 64:
            _servers.clear()
        known = _servers[key] = (now, local_server(window.path, window.title))
    return known[1]


_window_ids: dict[int, str] = {}


def window_app_ids(windows: list['Window']) -> dict[int, str]:
    """Each window's own AppUserModelID ('' when it sets none), kept per window while it is open."""
    alive = {w.hwnd for w in windows}
    for hwnd in [h for h in _window_ids if h not in alive]:
        del _window_ids[hwnd]
    for window in windows:
        if window.hwnd not in _window_ids:
            try:
                _window_ids[window.hwnd] = window_app_id(window.hwnd)
            except OSError:
                _window_ids[window.hwnd] = ''
    return {w.hwnd: _window_ids[w.hwnd] for w in windows}


def foreground() -> int:
    return user32.GetForegroundWindow() or 0


def is_minimised(hwnd) -> bool:
    return bool(user32.IsIconic(hwnd))


UAC_PROGRAM = 'consent.exe'


def is_uac_request(hwnd) -> bool:
    """A UAC prompt waiting on the taskbar ('Zen Installer is requesting your permission'): Windows
    parks one there when the program asking was not in front. Its window is consent.exe's."""
    pid = window_pid(hwnd)
    path = process_path(pid)
    name = os.path.basename(path) if path else process_exe(pid)      # SYSTEM's may refuse its path
    return name.lower() == UAC_PROGRAM


class _ProcessEntry(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('usage', wintypes.DWORD), ('pid', wintypes.DWORD),
                ('heap', ctypes.c_void_p), ('module', wintypes.DWORD), ('threads', wintypes.DWORD),
                ('parent', wintypes.DWORD), ('priority', ctypes.c_long), ('flags', wintypes.DWORD),
                ('exe', ctypes.c_wchar * 260)]


_toolhelp = ctypes.WinDLL('kernel32')
_toolhelp.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_toolhelp.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_toolhelp.Process32FirstW.argtypes = _toolhelp.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
_toolhelp.CloseHandle.argtypes = [wintypes.HANDLE]


def process_exe(pid: int) -> str:
    """A process's file name ('consent.exe') from the process list, which any program may read, even
    for a process whose path it may not open; '' if it is gone."""
    snap = _toolhelp.CreateToolhelp32Snapshot(0x2, 0)                 # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return ''
    entry = _ProcessEntry()
    entry.size = ctypes.sizeof(_ProcessEntry)
    try:
        more = _toolhelp.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            if entry.pid == pid:
                return entry.exe
            more = _toolhelp.Process32NextW(snap, ctypes.byref(entry))
    finally:
        _toolhelp.CloseHandle(snap)
    return ''


user32.IsWindow.argtypes = [HWND]
user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
user32.OpenInputDesktop.restype = wintypes.HANDLE
user32.CloseDesktop.argtypes = [wintypes.HANDLE]


def secure_desktop_up() -> bool:
    """True while the secure desktop (a UAC prompt, Ctrl+Alt+Del) has the screen: no ordinary program
    may open the desktop taking input then."""
    desk = user32.OpenInputDesktop(0, False, 0x0001)           # DESKTOP_READOBJECTS
    if not desk:
        return True
    user32.CloseDesktop(desk)
    return False


def activate(hwnd) -> None:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)               # SW_RESTORE
    if user32.SetForegroundWindow(hwnd):
        return
    front = user32.GetForegroundWindow()
    other = user32.GetWindowThreadProcessId(front, None) if front else 0
    mine = kernel32.GetCurrentThreadId()
    if other and other != mine:
        user32.AttachThreadInput(mine, other, True)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(mine, other, False)
    if user32.GetForegroundWindow() != hwnd:
        user32.SwitchToThisWindow(hwnd, True)


def minimise(hwnd) -> None:
    user32.ShowWindow(hwnd, 6)                   # SW_MINIMIZE


def close(hwnd) -> None:
    user32.PostMessageW(hwnd, 0x10, 0, 0)        # WM_CLOSE


SC_SIZE, SC_MOVE, SC_MINIMIZE, SC_MAXIMIZE, SC_CLOSE, SC_RESTORE = 0xF000, 0xF010, 0xF020, 0xF030, 0xF060, 0xF120
WS_THICKFRAME, WS_MINIMIZEBOX, WS_MAXIMIZEBOX = 0x40000, 0x20000, 0x10000


def window_commands(hwnd) -> list[tuple[str, int, bool]]:
    """A window's own menu (its title bar's, as the taskbar's previews show it on a right-click): each
    item's name, its command (WM_SYSCOMMAND) and whether the window's state allows it now. Restore,
    Move and Size are greyed while it is as it was; Minimize and Maximize follow its title-bar buttons."""
    style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
    iconic, zoomed = bool(user32.IsIconic(hwnd)), bool(user32.IsZoomed(hwnd))
    normal = not iconic and not zoomed
    return [('Restore', SC_RESTORE, not normal), ('Move', SC_MOVE, normal),
            ('Size', SC_SIZE, normal and bool(style & WS_THICKFRAME)),
            ('Minimize', SC_MINIMIZE, not iconic and bool(style & WS_MINIMIZEBOX)),
            ('Maximize', SC_MAXIMIZE, not zoomed and bool(style & WS_MAXIMIZEBOX)),
            ('Close', SC_CLOSE, True)]


def window_command(hwnd, command: int) -> None:
    """Carry out an item of a window's own menu, as choosing it there does. Move and Size work with the
    keyboard on the window, so it comes to the front first; Minimize and Close need no focus."""
    if command in (SC_MOVE, SC_SIZE, SC_RESTORE, SC_MAXIMIZE):
        activate(hwnd)
    user32.PostMessageW(hwnd, 0x0112, command, 0)    # WM_SYSCOMMAND


def no_activate(hwnd) -> None:
    ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)


# ---------------------------------------------------------------- keys

VK_LWIN, VK_SHIFT = 0x5B, 0x10
VK_MEDIA_NEXT, VK_MEDIA_PREV, VK_MEDIA_PLAY_PAUSE = 0xB0, 0xB1, 0xB3
_EXTENDED = {VK_LWIN, VK_MEDIA_NEXT, VK_MEDIA_PREV, VK_MEDIA_PLAY_PAUSE}


VK_CONTROL = 0x11


WM_SYSCOMMAND, SC_TASKLIST = 0x0112, 0xF130


def open_start() -> None:
    """Open Start, or close it if it is open, as the Windows key does. Asked of the taskbar itself
    rather than by pressing the key: Windows drops keys an ordinary program sends while an
    administrator's window (Task Manager) is in front, and the taskbar still answers while hidden."""
    tray = user32.FindWindowW('Shell_TrayWnd', None)
    if not tray or not user32.PostMessageW(tray, WM_SYSCOMMAND, SC_TASKLIST, 0):
        press(VK_LWIN)


advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD)]
TOKEN_QUERY, TOKEN_ELEVATION = 0x0008, 20


def elevated(pid: int) -> bool:
    """A program runs as administrator. Any program may ask this of another, admin or not."""
    handle = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(token)):
            return False
        try:
            value, size = wintypes.DWORD(), wintypes.DWORD()
            if not advapi32.GetTokenInformation(token, TOKEN_ELEVATION, ctypes.byref(value), 4, ctypes.byref(size)):
                return False
            return bool(value.value)
        finally:
            kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(handle)


_self_elevated: bool | None = None


def keys_dropped() -> bool:
    """Keys the dock sends would be dropped: Windows keeps an ordinary program's keys from a window
    running as administrator (Task Manager, as a rule), and that window is in front."""
    global _self_elevated
    if _self_elevated is None:
        _self_elevated = elevated(os.getpid())
    front = foreground()
    return bool(front) and not _self_elevated and elevated(window_pid(front))


def _keys_or(keys: tuple[int, ...], other) -> None:
    """Press keys as before; the other way only while they would be dropped, or if it fails."""
    if not keys_dropped() or not other():
        press(*keys)


def task_manager() -> None:
    """Open Task Manager as the taskbar's menu does: Ctrl+Shift+Esc, which Windows answers itself, so
    no elevation prompt and no second copy if it is open already. While an administrator's window is in
    front, Task Manager is started instead, which brings an open one forward, again with no prompt."""
    _keys_or((VK_CONTROL, VK_SHIFT, VK_ESCAPE), lambda: shell_open('taskmgr.exe'))


def show_desktop() -> None:
    """Minimise every window, or bring them back, as Win+D does: asked of the taskbar, which answers
    whatever is in front."""
    tray = user32.FindWindowW('Shell_TrayWnd', None)
    if not tray or not user32.PostMessageW(tray, 0x0111, 407, 0):     # WM_COMMAND, show the desktop
        press(VK_LWIN, ord('D'))


def notification_center() -> None:
    _keys_or((VK_LWIN, ord('N')), lambda: shell_open('ms-actioncenter:'))


def windows_search() -> None:
    _keys_or((VK_LWIN, ord('S')), lambda: shell_open('ms-search:'))


def through_notification_center(keys: tuple[int, ...], later) -> None:
    """Keys with no other way in (Win+A, Win+Tab), while an administrator's window in front would drop
    them: the notification center is opened first (that needs no keys), and once it, not that window,
    is in front the keys reach Windows, about 0.15 s after the click. later(ms, step) runs step after ms."""
    if not keys_dropped() or not shell_open('ms-actioncenter:'):
        press(*keys)
        return
    tries = [0]

    def wait():
        tries[0] += 1
        if keys_dropped() and tries[0] < 60:           # in front within ~30 ms here; up to a second
            later(16, wait)
        elif not keys_dropped():
            later(100, lambda: press(*keys))           # a margin: none was needed here (18 of 18)

    later(16, wait)


def press(*keys: int) -> None:
    """Press keys together, then let them go in reverse order."""
    for key in keys:
        user32.keybd_event(key, 0, 1 if key in _EXTENDED else 0, 0)
    for key in reversed(keys):
        user32.keybd_event(key, 0, (1 if key in _EXTENDED else 0) | 2, 0)


# ---------------------------------------------------------------- glass and corners

class _AccentPolicy(ctypes.Structure):
    _fields_ = [('AccentState', ctypes.c_int), ('AccentFlags', ctypes.c_int),
                ('GradientColor', ctypes.c_uint), ('AnimationId', ctypes.c_int)]


class _CompositionData(ctypes.Structure):
    _fields_ = [('Attribute', ctypes.c_int), ('Data', ctypes.c_void_p), ('SizeOfData', ctypes.c_size_t)]


def acrylic(hwnd: int, on: bool, tint_abgr: int = 0x30141418) -> bool:
    """Windows' acrylic blur behind a window (on), or none."""
    try:
        function = user32.SetWindowCompositionAttribute
    except AttributeError:
        return False
    function.argtypes = [HWND, ctypes.POINTER(_CompositionData)]
    accent = _AccentPolicy(4 if on else 0, 2 if on else 0, tint_abgr, 0)
    data = _CompositionData(19, ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p), ctypes.sizeof(accent))
    return bool(function(hwnd, ctypes.byref(data)))


def round_corners(hwnd: int, on: bool) -> None:
    value = ctypes.c_int(2 if on else 1)         # DWMWCP_ROUND, DWMWCP_DONOTROUND
    dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(value), 4)


def glass_available() -> bool:
    import sys
    return sys.getwindowsversion().build >= 17134


# ---------------------------------------------------------------- the end of the process

def terminate(code: int) -> None:
    """End at once, as the suite's apps do: Qt's teardown can hang or crash."""
    kernel32.TerminateProcess(kernel32.GetCurrentProcess(), code)
    os._exit(code)


# ---------------------------------------------------------------- full-screen apps

class _MonitorInfo(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT), ('rcWork', wintypes.RECT),
                ('dwFlags', wintypes.DWORD)]


user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(wintypes.RECT)]
user32.MonitorFromWindow.argtypes = [HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MonitorInfo)]

DESKTOP_CLASSES = {'Progman', 'WorkerW', 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd'}


def _on_display(hwnd, device: str | None):
    """The display's info if the window is on it (the main one for None), else None."""
    info = _MonitorInfo()
    info.cbSize = ctypes.sizeof(info)
    monitor = user32.MonitorFromWindow(hwnd, 2)              # MONITOR_DEFAULTTONEAREST
    if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    if device is None and not info.dwFlags & 1:
        return None
    if device is not None and monitor_name(hwnd) != device:
        return None
    return info


WS_EX_TRANSPARENT = 0x20
OVERLAY_CLASSES = {'#32768', 'tooltips_class32'}             # menus and tips over a game


def front_on_display(own_pid: int, device: str | None):
    """The window in front on a display, by Windows' z-order: the foreground one when it is there,
    else the topmost app window there (the game left full screen on one display while the pointer
    works on another, the user 2026-12-01). Overlays that let clicks through (a game overlay, a
    frame counter), tool windows, owned pop-ups and minimised or hidden windows don't count; the
    desktop, Start and the dock's own windows are not full screen. (hwnd, info), or (0, None)."""
    hwnd = user32.GetForegroundWindow()
    # The desktop spans every display, and Windows puts it on the biggest one: a click on the other
    # display's desktop made it the "front" window of the game's display, and the bar came up over
    # the game (2026-12-02). With the desktop in focus, the z-order says what is in front.
    if hwnd and _class_name(hwnd) not in DESKTOP_CLASSES:
        info = _on_display(hwnd, device)
        if info is not None:
            return hwnd, info
    found = [0, None]

    def each(candidate, _):
        if not user32.IsWindowVisible(candidate) or user32.IsIconic(candidate):
            return True
        ex = user32.GetWindowLongPtrW(candidate, GWL_EXSTYLE)
        if ex & (WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE) or user32.GetWindow(candidate, GW_OWNER):
            return True
        if _class_name(candidate) in OVERLAY_CLASSES | DESKTOP_CLASSES or window_pid(candidate) == own_pid:
            return True
        cloaked = wintypes.DWORD()
        dwmapi.DwmGetWindowAttribute(candidate, DWMWA_CLOAKED, ctypes.byref(cloaked), 4)
        if cloaked.value:
            return True
        info = _on_display(candidate, device)
        if info is None:
            return True
        found[0], found[1] = candidate, info
        return False

    user32.EnumWindows(WNDENUMPROC(each), 0)
    return found[0], found[1]


def full_screen_in_front(own_pid: int, device: str | None = None) -> bool:
    """A window covering a whole screen is in front on the main display, or the display named - a
    game or a video, not the desktop, Start or one of the dock's own windows - even while another
    display has the focus."""
    hwnd, info = front_on_display(own_pid, device)
    if not hwnd or info is None:
        return False
    cls = _class_name(hwnd)
    if cls in DESKTOP_CLASSES | START_CLASSES | SHELL_FRAME_CLASSES or window_pid(hwnd) == own_pid:
        return False
    if shell_program(process_path(window_pid(hwnd))):
        return False                     # Windows' own Start, Search or a flyout, whatever its window's class
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    box = lambda r: (r.left, r.top, r.right, r.bottom)
    return covers_display(user32.GetWindowLongPtrW(hwnd, GWL_STYLE), bool(user32.IsZoomed(hwnd)), box(rect),
                          box(info.rcMonitor), box(info.rcWork))


def covers_display(style: int, zoomed: bool, rect, whole, work) -> bool:
    """Whether a window (its style, maximised or not, its rect) is full screen on a display (whole, and
    its work area; each left, top, right, bottom): a game or a video."""
    if style & WS_CAPTION == WS_CAPTION:
        return False                     # a window with a title bar is not a game or a full-screen video
    if zoomed and tuple(work) == tuple(whole):
        return False                     # maximised (Discord, without a title bar): with nothing keeping
                                         # screen space it also covers the screen, but the dock must still
                                         # come up over it. Where a docked bar keeps its band, a maximised
                                         # window stops above it, so one covering the screen is full screen:
                                         # a browser maximised, then put full screen for a video, stays
                                         # "maximised", and the docked bar stayed over the video (0.5.52).
    # A pixel or two short counts: VALORANT in windowed full screen shrinks to 1920x1079 while another
    # display has the focus (Unreal does it so Windows doesn't take it for a real full-screen app), and
    # the bar came up over the game (2026-12-02).
    slack = FULL_SLACK
    return rect[0] <= whole[0] + slack and rect[1] <= whole[1] + slack and rect[2] >= whole[2] - slack \
        and rect[3] >= whole[3] - slack


FULL_SLACK = 2   # px a full-screen window may fall short of each edge of its display


kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD


def wait_for_exit(pid: int) -> bool:
    """Wait until a process ends; False if it could not be watched."""
    handle = kernel32.OpenProcess(0x00100000, False, pid)      # SYNCHRONIZE
    if not handle:
        return False
    try:
        kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
        return True
    finally:
        kernel32.CloseHandle(handle)


def remove_app_bar(hwnd: int) -> None:
    """Give back the screen band a dock that ended without quitting had reserved."""
    data = APPBARDATA()
    data.cbSize = ctypes.sizeof(APPBARDATA)
    data.hWnd = hwnd
    shell32.SHAppBarMessage(ABM_REMOVE, ctypes.byref(data))


# ---------------------------------------------------------------- monitors and Windows' own taskbar settings

class _MonitorInfoEx(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT), ('rcWork', wintypes.RECT),
                ('dwFlags', wintypes.DWORD), ('szDevice', ctypes.c_wchar * 32)]


MONITORENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                     wintypes.LPARAM)
user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), MONITORENUMPROC, wintypes.LPARAM]


def monitors() -> dict[str, tuple[tuple[int, int, int, int], tuple[int, int, int, int]]]:
    """Every display by Windows' device name (as Qt names its screens): its whole area and its work
    area, in Windows' own pixels (left, top, right, bottom)."""
    found = {}

    def each(monitor, _dc, _rect, _):
        info = _MonitorInfoEx()
        info.cbSize = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(monitor, ctypes.cast(ctypes.pointer(info), ctypes.POINTER(_MonitorInfo))):
            m, w = info.rcMonitor, info.rcWork
            found[info.szDevice] = ((m.left, m.top, m.right, m.bottom), (w.left, w.top, w.right, w.bottom))
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(each), 0)
    return found


def monitor_name(hwnd) -> str:
    """The display a window is on, by Windows' device name (as Qt names its screens)."""
    monitor = user32.MonitorFromWindow(hwnd, 2)
    info = _MonitorInfoEx()
    info.cbSize = ctypes.sizeof(info)
    if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.cast(ctypes.pointer(info), ctypes.POINTER(_MonitorInfo))):
        return ''
    return info.szDevice


_ADVANCED = r'Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced'


_settings_cache: list = [0.0, (True, 0)]


def taskbar_settings() -> tuple[bool, int]:
    """taskbar_settings_now(), read again at most every 3 seconds (it is asked for every window)."""
    import time
    if time.monotonic() - _settings_cache[0] > 3:
        _settings_cache[:] = [time.monotonic(), taskbar_settings_now()]
    return _settings_cache[1]


def taskbar_settings_now() -> tuple[bool, int]:
    """Windows' Settings > Personalization > Taskbar > Taskbar behaviors: whether the taskbar shows on
    all displays, and where its apps show - 0 all taskbars, 1 the main taskbar and the one where the
    window is open, 2 the taskbar where the window is open."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _ADVANCED) as key:
            def value(name, default):
                try:
                    return int(winreg.QueryValueEx(key, name)[0])
                except OSError:
                    return default
            return bool(value('MMTaskbarEnabled', 1)), value('MMTaskbarMode', 0)   # unset means on, as Windows 11's default
    except OSError:
        return True, 0


def left_button_down() -> bool:
    return bool(user32.GetAsyncKeyState(0x01) & 0x8000)


def dragging_files() -> bool:
    """A file is being dragged somewhere on screen: Windows draws its picture in a window of its own."""
    hwnd = user32.FindWindowW('SysDragImage', None)
    return bool(hwnd and user32.IsWindowVisible(hwnd)) and left_button_down()


# ---------------------------------------------------------------- starting and ending programs

shell32.ShellExecuteW.argtypes = [HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                  ctypes.c_int]
shell32.ShellExecuteW.restype = ctypes.c_ssize_t


def shell_open(program: str, arguments: str = '', folder: str | None = None, verb: str = 'open') -> bool:
    """Start a program (or open a file) with arguments, as Explorer would ('runas': as administrator)."""
    return shell32.ShellExecuteW(None, verb, program, arguments or None, folder or None, 1) > 32


def _short(value: str) -> str:
    """An app's name to match by: its file's name without .exe, or an AppUserModelID's first part."""
    name = os.path.basename((value or '').replace('/', '\\')).lower()
    if name.endswith('.exe'):
        name = name[:-4]
    return name.split('!')[0].split('_')[0].split('.')[0]


def pick_media_window(app_id: str, title: str, windows: list, id_of=lambda w: '', strict: bool = False) -> int:
    """The window playing a media session: one of its app's (by AppUserModelID, else by program
    name, as Windows names a desktop app's session 'Spotify.exe' and a browser's 'MSEdge' or
    'Chrome'), the one whose title holds what plays if there is one (the browser tab in front);
    else any window whose title holds it (not when strict: then only its app's). 0 if none.
    windows are win.Window, front first."""
    wanted, short, song = (app_id or '').lower(), _short(app_id), (title or '').strip().lower()
    mine = [w for w in windows if wanted and id_of(w).lower() == wanted]
    if not mine and short:
        mine = [w for w in windows if _short(w.path) == short or (len(short) >= 4 and short in _short(w.path))]
    if strict and not mine:
        return 0
    named = [w for w in (mine or windows) if song and song in w.title.lower()]
    if named:
        return named[0].hwnd
    return mine[0].hwnd if mine else 0


def bring_up_media_app(app_id: str, title: str = '') -> bool:
    """Bring up the window playing a media session, or start its app (which, running, shows itself):
    a packaged app through the shell's Apps folder, a desktop one by its running program's file."""
    windows = app_windows(os.getpid())

    def id_of(window):
        try:
            return app_id_of(window)[0]
        except OSError:
            return ''

    hwnd = pick_media_window(app_id, title, windows, id_of)
    if hwnd:
        activate(hwnd)
        return True
    if '!' in (app_id or ''):
        return shell_open('explorer.exe', 'shell:AppsFolder\\' + app_id)
    short = _short(app_id)
    found = ['']

    def each(hwnd, _):                       # its windows are hidden (closed to the tray): start it again
        path = process_path(window_pid(hwnd))
        if path and _short(path) == short:
            found[0] = path
            return False
        return True

    if short:
        user32.EnumWindows(WNDENUMPROC(each), 0)
    return bool(found[0]) and shell_open(found[0])


# The apps the AI Limits card's names open: (their programs, Start menu shortcut, link scheme, web page)
AI_APPS = {
    'claude': (('claude.exe',), 'Claude', 'claude', 'https://claude.ai'),
    'chatgpt': (('chatgpt.exe',), 'ChatGPT', 'chatgpt', 'https://chatgpt.com'),
    'gemini': (('antigravity.exe',), 'Antigravity', 'antigravity', 'https://gemini.google.com'),
}
# Store (MSIX) installs have no Start menu shortcut: their AppUserModelIDs, started from the Apps folder
AI_PACKAGES = {
    'claude': 'Claude_pzs8sxrjxfjjc!Claude',
    'chatgpt': 'OpenAI.ChatGPT-Desktop_2p2nqsd0c76g0!ChatGPT',
}


def apps_folder_has(app_id: str) -> bool:
    """The shell's Apps folder knows this AppUserModelID (the app is installed)."""
    _ole32.CoInitializeEx(None, 0x2)
    item = ctypes.c_void_p()
    if shell32.SHCreateItemFromParsingName('shell:AppsFolder\\' + app_id, None,
                                           ctypes.byref(_IID_IShellItemImageFactory), ctypes.byref(item)) < 0 \
            or not item:
        return False
    _com_release(item)
    return True


def start_menu_shortcut(name: str, folders=None) -> str:
    """The Start menu's shortcut called name (Claude.lnk), the user's or everyone's; '' if none."""
    if folders is None:
        folders = [os.path.join(os.environ.get(root, ''), 'Microsoft', 'Windows', 'Start Menu', 'Programs')
                   for root in ('APPDATA', 'PROGRAMDATA')]
    wanted = name.lower() + '.lnk'
    for folder in folders:
        if not folder or not os.path.isdir(folder):
            continue
        for here, _dirs, files in os.walk(folder):
            for file in files:
                if file.lower() == wanted:
                    return os.path.join(here, file)
    return ''


def _has_link_scheme(scheme: str) -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, scheme) as key:
            winreg.QueryValueEx(key, 'URL Protocol')
        return True
    except (OSError, ImportError):
        return False


def open_ai_app(provider: str) -> bool:
    """Bring up an AI app (Claude, ChatGPT, Antigravity for Gemini) or start it: its window if it is
    open, else its Start menu shortcut, else its Store package, else its link scheme, else its web page.
    Started through the shell, as Explorer starts things: never a console window."""
    known = AI_APPS.get(provider)
    if known is None:
        return False
    programs, shortcut, scheme, web = known
    for window in app_windows(os.getpid()):
        if os.path.basename(window.path).lower() in programs:
            activate(window.hwnd)
            return True
    link = start_menu_shortcut(shortcut)
    if link:
        return shell_open(link)
    package = AI_PACKAGES.get(provider, '')
    if package and apps_folder_has(package):
        return shell_open('explorer.exe', 'shell:AppsFolder\\' + package)
    if _has_link_scheme(scheme):
        return shell_open(scheme + '://')
    return shell_open(web)


def toggle_on_screen_keyboard() -> bool:
    """Windows' On-Screen Keyboard: open it, or close it when it is open already. True if it opened."""
    hwnd = user32.FindWindowW('OSKMainClass', None)
    if hwnd and user32.IsWindowVisible(hwnd):
        user32.PostMessageW(hwnd, 0x0112, 0xF060, 0)        # WM_SYSCOMMAND, SC_CLOSE
        return False
    return shell_open('osk.exe')                            # it asks for UI access: ShellExecute, not CreateProcess


def end_process(pid: int) -> bool:
    """End a program at once (the taskbar's End task)."""
    handle = kernel32.OpenProcess(0x0001, False, pid)          # PROCESS_TERMINATE
    if not handle:
        return False
    try:
        return bool(kernel32.TerminateProcess(handle, 1))
    finally:
        kernel32.CloseHandle(handle)


# ---------------------------------------------------------------- keyboard languages and input methods

imm32 = ctypes.WinDLL('imm32')
imm32.ImmGetDefaultIMEWnd.argtypes = [HWND]
imm32.ImmGetDefaultIMEWnd.restype = HWND
user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
user32.GetKeyboardLayout.restype = ctypes.c_void_p
user32.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
user32.GetKeyboardLayoutList.restype = ctypes.c_int
kernel32.LCIDToLocaleName.argtypes = [wintypes.DWORD, wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD]
kernel32.GetLocaleInfoEx.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPWSTR, ctypes.c_int]

WM_INPUTLANGCHANGEREQUEST, WM_IME_CONTROL = 0x50, 0x283
IMC_GETCONVERSIONMODE, IMC_SETCONVERSIONMODE, IMC_GETOPENSTATUS, IMC_SETOPENSTATUS = 1, 2, 5, 6
LOCALE_SLOCALIZEDDISPLAYNAME, LOCALE_SISO639LANGNAME2, LOCALE_SISO3166CTRYNAME = 0x2, 0x67, 0x5A
LOCALE_SNATIVELANGUAGENAME = 0x4


def keyboard_of(hwnd) -> int:
    """The keyboard layout (HKL) a window's thread types with."""
    thread = user32.GetWindowThreadProcessId(hwnd, None) if hwnd else 0
    return int(user32.GetKeyboardLayout(thread) or 0)


def keyboards() -> list[int]:
    """Every keyboard layout set up in Windows, in its order."""
    count = user32.GetKeyboardLayoutList(0, None)
    if count <= 0:
        return []
    found = (ctypes.c_void_p * count)()
    count = user32.GetKeyboardLayoutList(count, found)
    return [int(value or 0) for value in found[:count]]


def locale_of(hkl: int) -> str:
    """The language a layout is for, as a locale name ('en-US', 'zh-CN')."""
    buffer = ctypes.create_unicode_buffer(85)
    if kernel32.LCIDToLocaleName(hkl & 0xFFFF, buffer, 85, 0):
        return buffer.value
    return ''


def locale_info(name: str, kind: int) -> str:
    buffer = ctypes.create_unicode_buffer(128)
    if name and kernel32.GetLocaleInfoEx(name, kind, buffer, 128):
        return buffer.value
    return ''


def _ime_ask(ime, what: int, value: int = 0):
    result = ctypes.c_size_t()
    if not user32.SendMessageTimeoutW(ime, WM_IME_CONTROL, what, value, 0x2, 60, ctypes.byref(result)):
        return None
    return int(result.value)


def ime_native(hwnd) -> bool | None:
    """Whether a window's input method types its own language (Chinese) rather than Latin letters
    (English mode); None when it has no input method that says."""
    ime = imm32.ImmGetDefaultIMEWnd(hwnd) if hwnd else None
    if not ime:
        return None
    opened = _ime_ask(ime, IMC_GETOPENSTATUS)
    mode = _ime_ask(ime, IMC_GETCONVERSIONMODE)
    if opened is None or mode is None:
        return None
    return bool(opened) and bool(mode & 1)                    # IME_CMODE_NATIVE


def set_ime_native(hwnd, native: bool) -> None:
    ime = imm32.ImmGetDefaultIMEWnd(hwnd) if hwnd else None
    if not ime:
        return
    mode = _ime_ask(ime, IMC_GETCONVERSIONMODE) or 0
    if native:
        _ime_ask(ime, IMC_SETOPENSTATUS, 1)
    _ime_ask(ime, IMC_SETCONVERSIONMODE, (mode | 1) if native else (mode & ~1))


def switch_keyboard(hwnd, hkl: int) -> None:
    """Ask a window to type with another layout, as the language switcher does."""
    if hkl >= 1 << 63:
        hkl -= 1 << 64                                        # LPARAM is signed
    user32.PostMessageW(hwnd, WM_INPUTLANGCHANGEREQUEST, 0, hkl)


# ---------------------------------------------------------------- a framed window's look

class _Margins(ctypes.Structure):
    _fields_ = [('left', ctypes.c_int), ('right', ctypes.c_int), ('top', ctypes.c_int), ('bottom', ctypes.c_int)]


dwmapi.DwmExtendFrameIntoClientArea.argtypes = [HWND, ctypes.POINTER(_Margins)]


def framed_look(hwnd: int, dark: bool, blur: bool) -> None:
    """A framed window's title bar dark or light, and (blur) Windows' acrylic behind all of it."""
    value = ctypes.c_int(1 if dark else 0)
    dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), 4)          # DWMWA_USE_IMMERSIVE_DARK_MODE
    if blur:
        margins = _Margins(-1, -1, -1, -1)
        dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))
        kind = ctypes.c_int(3)                                               # DWMSBT_TRANSIENTWINDOW: acrylic
        dwmapi.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(kind), 4)       # DWMWA_SYSTEMBACKDROP_TYPE


# ---------------------------------------------------------------- a program's own name

_version = ctypes.WinDLL('version')
_version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
_version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
_version.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                    ctypes.POINTER(wintypes.UINT)]
_descriptions: dict[str, str] = {}


def program_name(path: str) -> str:
    """A program's name as it gives it (its file description: 'Steam', 'Microsoft Edge'), or its file
    name's stem."""
    if path in _descriptions:
        return _descriptions[path]
    name = ''
    try:
        size = _version.GetFileVersionInfoSizeW(path, None)
        if size:
            data = ctypes.create_string_buffer(size)
            if _version.GetFileVersionInfoW(path, 0, size, data):
                pointer, length = ctypes.c_void_p(), wintypes.UINT()
                languages = []
                if _version.VerQueryValueW(data, r'\VarFileInfo\Translation', ctypes.byref(pointer),
                                           ctypes.byref(length)) and length.value >= 4:
                    words = (ctypes.c_ushort * (length.value // 2)).from_address(pointer.value)
                    languages = [f'{words[i]:04x}{words[i + 1]:04x}' for i in range(0, len(words) - 1, 2)]
                for language in languages + ['040904b0', '040904e4']:
                    if _version.VerQueryValueW(data, '\\StringFileInfo\\' + language + '\\FileDescription',
                                               ctypes.byref(pointer), ctypes.byref(length)) and length.value > 1:
                        name = ctypes.wstring_at(pointer.value, length.value - 1).strip()
                        if name:
                            break
    except OSError:
        name = ''
    if not name:
        stem = os.path.splitext(os.path.basename(path))[0]
        name = stem[:1].upper() + stem[1:]
    if len(_descriptions) > 256:
        _descriptions.clear()
    _descriptions[path] = name
    return name


user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HANDLE


def scale_at(x: int, y: int) -> float | None:
    """How much Windows scales the display holding a point in its own pixels (1.25 at 125%), or
    None if it can't say."""
    try:
        monitor = user32.MonitorFromPoint(wintypes.POINT(x, y), 2)     # MONITOR_DEFAULTTONEAREST
        dpi_x, dpi_y = wintypes.UINT(), wintypes.UINT()
        if not monitor or ctypes.windll.shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)):
            return None
        return dpi_x.value / 96
    except (OSError, AttributeError, ValueError):
        return None
