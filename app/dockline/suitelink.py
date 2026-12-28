"""suitelink: one suite app's line to Hanami, which keeps the suite's one tray icon.

SHARED FILE - the same file sits in every suite app (Keytap, Dropshift,
Grabbit, Homework Hub). This copy, in Hanami, is the original: change it here
and copy it over; Hanami's tests/check_copies.py says whether they match.

Standard library only (ctypes for the pipe), so an app needs no Qt to use it.

An app makes a SuiteLink and keeps telling it its tray menu. While Hanami is
running, the menu shows as a submenu of Hanami's cherry-blossom icon, clicks
come back through on_click, and the app hides its own tray icon (on_state
says when). When Hanami is not running - or quits - on_state(False) tells the
app to show its own icon again. The link keeps trying to reach Hanami in the
background, so starting Hanami later folds the app in.

The menu is a list of dicts:
    {'id': 'lock', 'text': 'Lock'}                  a command
    {'id': 'pause', 'text': 'Pause', 'checkable': True, 'checked': False}
    {'text': 'Locked', 'enabled': False}           a line of status
    {'separator': True}
    'default': True on one item makes it bold (what clicking the app's icon does)

The link's thread sleeps until something happens: Hanami sends a click, or the
app queues a menu or a notification. Nothing is polled, so a click reaches the
app as soon as Hanami writes it (overlapped pipe I/O and WaitForMultipleObjects).

Callbacks run on the link's own thread; a Qt app should hand them to its UI
thread (a signal does that).

Wire format: one JSON object per line over the named pipe
\\\\.\\pipe\\hanami-tray-<user>.
    app -> Hanami   {"t": "hello", "app", "pid", "icon": base64 PNG}
                    {"t": "menu", "items": [...], "tooltip"}
                    {"t": "notify", "title", "body"}, and if wanted "click" (the id sent back when the
                    card is clicked), "button" (words for a button that does so) and "error" (true)
    Hanami -> app   {"t": "welcome", "clicks": true}   after hello: a notify's click comes back
                    {"t": "click", "id"}
A side ignores a "t" it doesn't know, so a newer one can talk to an older one.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import threading
import time
from collections.abc import Callable
from ctypes import wintypes

# HANAMI_PIPE lets tests run a Hanami of their own beside the real one.
PIPE_NAME = os.environ.get('HANAMI_PIPE') or f'hanami-tray-{os.environ.get("USERNAME", "user")}'
PIPE_PATH = '\\\\.\\pipe\\' + PIPE_NAME
VERSION = 1

_kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)


class _Overlapped(ctypes.Structure):
    _fields_ = [('Internal', ctypes.c_size_t), ('InternalHigh', ctypes.c_size_t),
                ('Offset', wintypes.DWORD), ('OffsetHigh', wintypes.DWORD), ('hEvent', wintypes.HANDLE)]


_LPOVERLAPPED = ctypes.POINTER(_Overlapped)
_kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                  wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                               ctypes.POINTER(wintypes.DWORD), _LPOVERLAPPED]
_kernel32.ReadFile.restype = wintypes.BOOL
_kernel32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                                ctypes.POINTER(wintypes.DWORD), _LPOVERLAPPED]
_kernel32.WriteFile.restype = wintypes.BOOL
_kernel32.GetOverlappedResult.argtypes = [wintypes.HANDLE, _LPOVERLAPPED, ctypes.POINTER(wintypes.DWORD),
                                          wintypes.BOOL]
_kernel32.GetOverlappedResult.restype = wintypes.BOOL
_kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, _LPOVERLAPPED]
_kernel32.CancelIoEx.restype = wintypes.BOOL
_kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CreateEventW.restype = wintypes.HANDLE
_kernel32.SetEvent.argtypes = [wintypes.HANDLE]
_kernel32.SetEvent.restype = wintypes.BOOL
_kernel32.WaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL,
                                             wintypes.DWORD]
_kernel32.WaitForMultipleObjects.restype = wintypes.DWORD
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL

_GENERIC_READ, _GENERIC_WRITE = 0x80000000, 0x40000000
_OPEN_EXISTING = 3
_FILE_FLAG_OVERLAPPED = 0x40000000
_INVALID_HANDLE = wintypes.HANDLE(-1).value
_INFINITE = 0xFFFFFFFF
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 258
_LAST_WRITES = 0.3          # seconds to write what is queued once stop() is asked
_STOP_WAIT = 0.5            # seconds stop() waits for the link's thread, at most
_ERROR_MORE_DATA, _ERROR_IO_PENDING = 234, 997
_READ_SIZE = 64 * 1024


class SuiteLink:
    def __init__(self, app: str, icon_png: bytes = b'', on_click: Callable[[str], None] | None = None,
                 on_state: Callable[[bool], None] | None = None, poll: float = 0.1, retry: float = 2.0):
        # poll is kept so older callers still work; nothing is polled any more.
        self.app = app
        self._icon = base64.b64encode(icon_png).decode('ascii') if icon_png else ''
        self._on_click = on_click or (lambda _id: None)
        self._on_state = on_state or (lambda _up: None)
        self._retry = retry
        self._menu: dict | None = None
        self._outbox: list[str] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        # Wakes the link's thread when the app queues something or stops it (auto-reset).
        self._wake = _kernel32.CreateEventW(None, False, False, None)
        self.connected = False
        self.passes_clicks = False          # Hanami has said a card's click comes back

    def __del__(self):
        if getattr(self, '_wake', None):
            _kernel32.CloseHandle(self._wake)
            self._wake = None

    # ------------------------------------------------------------------ the app's side

    def start(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop = threading.Event()      # its own: one left behind by stop() still sees its
            self._thread = threading.Thread(target=self._run, args=(self._stop,),
                                            name=f'suitelink-{self.app}', daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Leave Hanami's menu (on quit, or when the app hides from the tray). What is queued is
        sent first; this never takes much more than half a second."""
        self._stop.set()
        _kernel32.SetEvent(self._wake)
        if self._thread is not None:
            self._thread.join(_STOP_WAIT)
            self._thread = None

    def set_menu(self, items: list[dict], tooltip: str = '') -> None:
        message = {'t': 'menu', 'items': items, 'tooltip': tooltip or self.app}
        with self._lock:
            if message == self._menu:
                return
            self._menu = message
            if not self.connected:
                return
            self._outbox.append(json.dumps(message))
        _kernel32.SetEvent(self._wake)

    def notify(self, title: str, body: str = '', click: str = '', button: str = '', error: bool = False) -> bool:
        """Have Hanami show a card in the corner; False if Hanami isn't there to show it. click: what
        comes back through on_click if the card, or its button (named so), is clicked."""
        with self._lock:
            if not self.connected:
                return False
            message = {'t': 'notify', 'title': title, 'body': body}
            message |= {k: v for k, v in (('click', click), ('button', button), ('error', error)) if v}
            self._outbox.append(json.dumps(message))
        _kernel32.SetEvent(self._wake)
        return True

    # ------------------------------------------------------------------ the link's thread

    def _run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                handle = _kernel32.CreateFileW(PIPE_PATH, _GENERIC_READ | _GENERIC_WRITE, 0, None,
                                               _OPEN_EXISTING, _FILE_FLAG_OVERLAPPED, None)
                if not handle or handle == _INVALID_HANDLE:
                    stop.wait(self._retry)                  # Hanami isn't running (yet)
                    continue
                try:
                    self._session(handle, stop)
                finally:
                    _kernel32.CloseHandle(handle)
                    if self.connected:
                        with self._lock:
                            self.connected = self.passes_clicks = False
                        self._call(self._on_state, False)
            except Exception:  # noqa: BLE001 - a Windows hiccup must not end the link
                import traceback
                traceback.print_exc()
            try:
                stop.wait(self._retry)
            except OSError:
                pass

    def _session(self, handle, stop: threading.Event) -> None:
        hello = {'t': 'hello', 'app': self.app, 'pid': os.getpid(), 'icon': self._icon, 'v': VERSION}
        with self._lock:
            self._outbox = [json.dumps(hello)] + ([json.dumps(self._menu)] if self._menu else [])
            self.passes_clicks = False
            self.connected = True
        self._call(self._on_state, True)
        read_event = _kernel32.CreateEventW(None, True, False, None)
        write_event = _kernel32.CreateEventW(None, True, False, None)
        if not read_event or not write_event:
            for event in (read_event, write_event):
                if event:
                    _kernel32.CloseHandle(event)
            return
        chunk = ctypes.create_string_buffer(_READ_SIZE)
        reading = _Overlapped(hEvent=read_event)
        pending = False
        waits = (wintypes.HANDLE * 2)(read_event, self._wake)
        buffer = b''
        try:
            while not stop.is_set():
                with self._lock:
                    outgoing, self._outbox = self._outbox, []
                for line in outgoing:
                    if not _write(handle, (line + '\n').encode('utf-8'), write_event, stop):
                        return
                if not pending:
                    if not _kernel32.ReadFile(handle, chunk, _READ_SIZE, None, ctypes.byref(reading)) \
                            and ctypes.get_last_error() not in (_ERROR_IO_PENDING, _ERROR_MORE_DATA):
                        return                          # Hanami went away
                    pending = True                      # done now or later, read_event says when
                woke = _kernel32.WaitForMultipleObjects(2, waits, False, _INFINITE)
                if woke != _WAIT_OBJECT_0:
                    if woke == _WAIT_OBJECT_0 + 1:
                        continue                        # the app queued something, or stop()
                    return                              # the wait itself failed
                got = wintypes.DWORD()
                ok = _kernel32.GetOverlappedResult(handle, ctypes.byref(reading), ctypes.byref(got), False)
                pending = False
                if not ok and ctypes.get_last_error() != _ERROR_MORE_DATA:
                    return                              # Hanami went away
                if not got.value and not ok:
                    return
                buffer += chunk.raw[:got.value]
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    self._received(line)
            with self._lock:                            # queued just before stop(): still sent
                outgoing, self._outbox = self._outbox, []
            deadline = time.monotonic() + _LAST_WRITES
            for line in outgoing:
                if not _write(handle, (line + '\n').encode('utf-8'), write_event, stop, deadline):
                    return
        finally:
            if pending:                                 # the kernel must be done with chunk first
                _kernel32.CancelIoEx(handle, ctypes.byref(reading))
                _kernel32.GetOverlappedResult(handle, ctypes.byref(reading), ctypes.byref(wintypes.DWORD()), True)
            _kernel32.CloseHandle(read_event)
            _kernel32.CloseHandle(write_event)

    def _received(self, line: bytes) -> None:
        try:
            message = json.loads(line.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return
        if message.get('t') == 'click' and isinstance(message.get('id'), str):
            self._call(self._on_click, message['id'])
        elif message.get('t') == 'welcome':
            self.passes_clicks = message.get('clicks') is True

    @staticmethod
    def _call(callback, value) -> None:
        try:
            callback(value)
        except Exception:  # noqa: BLE001 - the app's problem must not end the link
            import traceback
            traceback.print_exc()


def _write(handle, data: bytes, event, stop: threading.Event, deadline: float | None = None) -> bool:
    """Write it all. A Hanami that isn't reading is waited for until stop() is asked, and then
    only until the deadline."""
    written = wintypes.DWORD()
    view = ctypes.create_string_buffer(data, len(data))
    writing = _Overlapped(hEvent=event)
    if not _kernel32.WriteFile(handle, view, len(data), None, ctypes.byref(writing)) \
            and ctypes.get_last_error() != _ERROR_IO_PENDING:
        return False
    while _kernel32.WaitForSingleObject(event, 50) == _WAIT_TIMEOUT:
        if stop.is_set():
            deadline = deadline or time.monotonic() + _LAST_WRITES
            if time.monotonic() >= deadline:
                _kernel32.CancelIoEx(handle, ctypes.byref(writing))
                break                                   # the result below waits for that
    return bool(_kernel32.GetOverlappedResult(handle, ctypes.byref(writing), ctypes.byref(written), True)) \
        and written.value == len(data)
