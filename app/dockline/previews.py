"""Live window previews above an app, as the Windows taskbar shows them on hover (or on a click on
an app with several windows): Windows itself (DWM) draws each window's live picture into the panel.
Resting on one shows that window on the screen, the rest dimmed, with the dock and the previews still
over it, as the taskbar's peek does; click it to switch to it, or its close button to close it.

Windows' own preview pop-up can't be used: it belongs to the taskbar, which Dockline hides. Nor can
Windows' own peek (DwmpActivateLivePreview): it draws the peeked window over every other one - the
dock and the previews included (seen on screen, 2026-11-17); only the taskbar itself is let through.
So the peek is drawn here (PeekLayer): a layer over the screen, under the dock and the previews, with
the screen dimmed and the window's live picture where the window is.

A window playing music or video (Spotify, a YouTube tab) gets previous, play/pause and next under its
picture, as the taskbar's thumbnail toolbar shows Spotify's. An app's own toolbar buttons live in
Explorer's taskbar and can't be read from another program, so these come from Windows' media
sessions (media.py, the ones its media flyout shows), matched to the window that plays.

Moving along the dock, the panel glides from one app to the next and the new previews fade in
(thumbnails through DWM's own opacity). In the Glass style it is frosted as the cards are: the
screen behind it blurred, taken once as a band across the screen before it shows, so it can slide."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QWidget

from . import look as L
from . import motion, rescale, win

dwmapi = ctypes.WinDLL('dwmapi')


class _ThumbProps(ctypes.Structure):
    _fields_ = [('dwFlags', wintypes.DWORD), ('rcDestination', wintypes.RECT), ('rcSource', wintypes.RECT),
                ('opacity', ctypes.c_ubyte), ('fVisible', wintypes.BOOL), ('fSourceClientAreaOnly', wintypes.BOOL)]


dwmapi.DwmRegisterThumbnail.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.POINTER(ctypes.c_void_p)]
dwmapi.DwmUnregisterThumbnail.argtypes = [ctypes.c_void_p]
dwmapi.DwmUpdateThumbnailProperties.argtypes = [ctypes.c_void_p, ctypes.POINTER(_ThumbProps)]
dwmapi.DwmQueryThumbnailSourceSize.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.SIZE)]
RECT_DESTINATION, OPACITY, VISIBLE, CLIENT_ONLY = 0x1, 0x4, 0x8, 0x10


class _Placement(ctypes.Structure):
    _fields_ = [('length', wintypes.UINT), ('flags', wintypes.UINT), ('showCmd', wintypes.UINT),
                ('ptMinPosition', wintypes.POINT), ('ptMaxPosition', wintypes.POINT),
                ('rcNormalPosition', wintypes.RECT)]


win.user32.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(_Placement)]
win.user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
HWND_TOPMOST = wintypes.HWND(-1)
SWP_KEEP = 0x0001 | 0x0002 | 0x0010            # no size, no move, no activation


def _shown_rect(hwnd: int) -> wintypes.RECT:
    """Where a window is on screen, in physical pixels - where it would be, if minimised."""
    rect = wintypes.RECT()
    if win.user32.IsIconic(hwnd):
        placement = _Placement()
        placement.length = ctypes.sizeof(_Placement)
        if win.user32.GetWindowPlacement(hwnd, ctypes.byref(placement)):
            rect = placement.rcNormalPosition
            if placement.flags & 0x2:                  # WPF_RESTORETOMAXIMIZED: its monitor's work area
                info = win._MonitorInfo()
                info.cbSize = ctypes.sizeof(info)
                monitor = win.user32.MonitorFromWindow(hwnd, 2)
                if monitor and win.user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                    rect = info.rcWork
        return rect
    win.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect


class PeekLayer(QWidget):
    """The peek: over the screen the window is on, the screen as it was dimmed and softened, and the
    window's live picture (DWM) where the window is. Ordinary (not layered): DWM draws thumbnails only
    into such windows. Takes no clicks and never the keyboard."""

    DIM = 150                                       # the black laid over the rest, of 255

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.backdrop: QPixmap | None = None
        self.thumb = ctypes.c_void_p()
        self.target = 0

    def show_window(self, hwnd: int, keep: list) -> None:
        """Peek at hwnd; keep (the dock, the previews; lowest first) stay over it."""
        rect = _shown_rect(hwnd)
        middle = QPoint((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
        screen = None
        for candidate in QGuiApplication.screens():         # the screen holding the window's middle
            g = candidate.geometry()
            ratio = candidate.devicePixelRatio()
            physical = QRect(g.x(), g.y(), round(g.width() * ratio),     # Qt keeps the corner in
                             round(g.height() * ratio))                     # Windows' pixels (dock.physical_screen)
            if physical.contains(middle):
                screen = candidate
        screen = screen or QGuiApplication.primaryScreen()
        if not self.isVisible() or self.screen() is not screen:
            shot = screen.grabWindow(0)                      # before the layer is on screen: never in it
            image = shot.toImage()
            size = image.size()
            soft = image.scaled(max(1, size.width() // 6), max(1, size.height() // 6), Qt.IgnoreAspectRatio,
                                Qt.SmoothTransformation)
            self.backdrop = QPixmap.fromImage(soft.scaled(size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
            self.setGeometry(screen.geometry())
        self.drop_thumb()
        self.target = hwnd
        if not self.isVisible():
            self.show()
        own = wintypes.HWND(int(self.winId()))
        thumb = ctypes.c_void_p()
        if dwmapi.DwmRegisterThumbnail(own, wintypes.HWND(hwnd), ctypes.byref(thumb)) == 0:
            corner = wintypes.RECT()
            win.user32.GetWindowRect(own, ctypes.byref(corner))
            props = _ThumbProps()
            props.dwFlags = RECT_DESTINATION | OPACITY | VISIBLE | CLIENT_ONLY
            props.rcDestination = wintypes.RECT(rect.left - corner.left, rect.top - corner.top,
                                                rect.right - corner.left, rect.bottom - corner.top)
            props.opacity = 255
            props.fVisible = True
            props.fSourceClientAreaOnly = False
            dwmapi.DwmUpdateThumbnailProperties(thumb, ctypes.byref(props))
            self.thumb = thumb
        for kept in keep:                                    # the dock, then the previews, back on top
            if kept:
                win.user32.SetWindowPos(wintypes.HWND(kept), HWND_TOPMOST, 0, 0, 0, 0, SWP_KEEP)
        self.update()

    def drop_thumb(self) -> None:
        if self.thumb:
            dwmapi.DwmUnregisterThumbnail(self.thumb)
        self.thumb = ctypes.c_void_p()

    def end(self) -> None:
        self.drop_thumb()
        self.target = 0
        self.backdrop = None
        self.hide()

    def paintEvent(self, _):
        painter = QPainter(self)
        if self.backdrop is not None:
            painter.drawPixmap(QRectF(self.rect()), self.backdrop, QRectF(self.backdrop.rect()))
        painter.fillRect(self.rect(), QColor(0, 0, 0, self.DIM))


_layer = None


def peek(on: bool, hwnd: int = 0, keep=()) -> None:
    """Show one window on the screen with the rest dimmed and keep over it (on), or end that."""
    global _layer
    if not on:
        if _layer is not None:
            _layer.end()
        return
    if _layer is None:
        _layer = PeekLayer()
    _layer.show_window(hwnd, list(keep or []))


BOX_W, BOX_H, TITLE_H, PAD, GAP = 216, 150, 28, 10, 8
MOST = 6
ABOVE = 8               # between the dock and the panel, as the taskbar's (the icons shrink back meanwhile)
PEEK_AFTER = 400        # ms resting on a preview before its window is shown alone
ICON = 16               # a window's icon beside its title
CLOSE_RED = QColor(196, 43, 28)        # Windows 11's close button under the pointer (#C42B1C)
CLOSE_PRESSED = QColor(163, 38, 24)    # and pressed
CONTROLS_H = 36                        # the media buttons' row under a playing window's picture
CONTROL_W, CONTROL_GAP = 40, 6
CONTROLS = ('previous', 'toggle', 'next')


class Previews(QWidget):
    """The panel of one app's windows. Not see-through: Windows draws live window pictures only
    into an ordinary (not layered) window. Its glass is painted (look.frosted_band)."""

    RADIUS = 8                                   # Windows' own rounded corners (DWMWCP_ROUND)

    def __init__(self, strip):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.strip = strip
        self.index = -1
        self.windows: list[win.Window] = []
        self.thumbs: list[ctypes.c_void_p] = []
        self.hover = -1
        self.on_close = False                     # the pointer on the hovered preview's close button
        self.pressed = None                       # (index, 'thumb' or 'close', button) while held
        self.icons: dict = {}                     # each window's icon, beside its title
        self.hide_soon = QTimer(self)
        self.hide_soon.setSingleShot(True)
        self.hide_soon.setInterval(350)
        self.hide_soon.timeout.connect(self.close_now)
        self.peeking = 0                          # the window shown alone now, if any
        self.peek_soon = QTimer(self)
        self.peek_soon.setSingleShot(True)
        self.peek_soon.setInterval(PEEK_AFTER)
        self.peek_soon.timeout.connect(self.start_peek)
        self.reveal = 1.0                         # how far the previews shown have faded in
        self.band: QPixmap | None = None          # the Glass style: the screen behind, along the panel's row
        self.band_at = QPoint()
        self._glide = None
        self.media: dict[int, object] = {}        # window -> the media session it plays (media.Session)
        self.on_control = ''                      # the media button under the pointer: 'previous', 'toggle', 'next'
        self.test_sessions: list = []             # in tests: the media sessions there are
        self.sent: list = []                      # in tests: the media commands sent (session id, kind)
        self._listening = False

    # -- showing
    def show_for(self, index: int) -> None:
        self.hide_soon.stop()
        if not 0 <= index < len(self.strip.groups):
            return
        windows = self.strip.groups[index].windows[:MOST]
        if not windows:
            self.close_now()
            return
        media = self.media_for(windows)
        if index == self.index and self.isVisible() and [w.hwnd for w in windows] == [w.hwnd for w in self.windows] \
                and bool(media) == bool(self.media):
            if media != self.media:
                self.media = media
                self.update()
            return
        self.listen()
        was = self.geometry() if self.isVisible() else None
        moving = was is not None and index != self.index
        self.drop_thumbs()
        self.index = index
        self.windows = windows
        self.media = media
        self.on_control = ''
        self.icons = {w.hwnd: self.icons[w.hwnd] for w in windows if w.hwnd in self.icons}
        count = len(windows)
        width = PAD * 2 + count * BOX_W + (count - 1) * GAP
        height = PAD * 2 + self.box_h()
        tile = self.strip.rects()[index] if index < len(self.strip.rects()) else QRectF(0, 0, 40, 40)
        centre = self.strip.mapToGlobal(QPoint(round(tile.center().x()), 0)).x()
        dock = self.strip.dock
        screen_obj = (dock.target_screen if dock.screen_alive() else None) or dock.screen() or QGuiApplication.primaryScreen()
        if screen_obj is None:
            return
        screen = screen_obj.geometry()
        x = max(screen.left() + 8, min(centre - width // 2, screen.right() - width - 8))
        top = dock.mapToGlobal(QPoint(0, 0)).y()
        y = top + dock.height() + ABOVE if dock.edge == 'top' else top - ABOVE - height
        target = QRect(x, y, width, height)
        self.stop_glide()
        if was is None:
            if getattr(self, '_clearing', False):
                return                                   # Start is being put away for the first: one at a time
            self._clearing = True
            try:
                dock.clear_shell_before(target)          # Start over it: gone before the band is pictured
            finally:
                self._clearing = False
            self.take_band(QRect(screen.left(), y, screen.width(), height))
        if was is None:
            rescale.keep_scale(self, target, screen_obj)
        if not moving:
            self.setGeometry(target)
        self.show()
        win.round_corners(int(self.winId()), True)
        animate = motion.on() and not dock.testing
        self.reveal = 0.0 if animate else 1.0
        self.register_thumbs()
        if animate:
            start = QRect(was) if moving else QRect(target)
            fade = 2.0 if moving else 1.0               # gliding to another app: in by halfway

            def step(progress):
                if moving:
                    self.setGeometry(QRect(round(start.x() + (target.x() - start.x()) * progress), target.y(),
                                           round(start.width() + (target.width() - start.width()) * progress),
                                           target.height()))
                self.set_reveal(min(1.0, progress * fade))

            def done():
                self._glide = None
                self.setGeometry(target)
                self.set_reveal(1.0)

            self._glide = motion.run(self, motion.SLIDE_MS if moving else motion.HOVER_MS, step, done)
        else:
            self.setGeometry(target)
        self.update()
        if not dock.testing:
            self.clear_shell()

    def stop_glide(self) -> None:
        if self._glide is not None:
            try:
                self._glide.stop()
            except RuntimeError:
                pass
            self._glide = None

    def set_reveal(self, reveal: float) -> None:
        """The previews' content faded in this far: titles drawn, and DWM's thumbnails, as clear."""
        self.reveal = reveal
        props = _ThumbProps()
        props.dwFlags = OPACITY
        props.opacity = round(255 * reveal)
        for thumb in self.thumbs:
            if thumb:
                dwmapi.DwmUpdateThumbnailProperties(thumb, ctypes.byref(props))
        self.update()

    def take_band(self, band: QRect) -> None:
        """Before the panel shows: the screen behind its row, blurred, without the dock's magnified
        icons (they shrink back as it opens)."""
        self.band = None
        look = self.strip.look
        if not look.glass or self.strip.dock.testing:
            return
        layer = getattr(self.strip, '_magnifier', None)
        keep_out = layer.geometry() if layer is not None and layer.isVisible() else None
        self.band = L.frosted_band(band, keep_out)
        self.band_at = band.topLeft()

    def clear_shell(self) -> None:
        """Start or Search is in front and covers the panel (Start opened to bring the dock up over a
        full-screen game). Windows keeps those over every always-on-top window, so the panel takes the
        front instead, which closes them as a click elsewhere does; a game behind then cannot take the
        pointer back while a window is chosen. If Windows refuses, Esc closes them."""
        own = int(self.winId())
        front = win.shell_over(own)
        if not front:
            return
        win.activate(own)
        if win.foreground() == front:
            win.dismiss_shell(front)

    def box_h(self) -> int:
        """Every preview as tall: a row deeper for the media buttons when any window plays."""
        return BOX_H + (CONTROLS_H if self.media else 0)

    def box(self, i: int) -> QRect:
        return QRect(PAD + i * (BOX_W + GAP), PAD, BOX_W, self.box_h())

    # -- media buttons
    def media_sessions(self) -> list:
        if self.strip.dock.testing:
            return list(self.test_sessions)
        from . import media
        return list(media.media().sessions) if media.AVAILABLE else []

    def media_for(self, windows) -> dict:
        """Which of these windows plays which media session: its app's window whose title holds what
        plays, else its app's front one; what plays first, one session to a window."""
        sessions = sorted(self.media_sessions(), key=lambda s: not s.playing)
        if not sessions or not windows:
            return {}
        ids: dict[int, str] = {}

        def id_of(window):
            if window.hwnd not in ids:
                try:
                    ids[window.hwnd] = win.app_id_of(window)[0] or ''
                except OSError:
                    ids[window.hwnd] = ''
            return ids[window.hwnd]

        found = {}
        for session in sessions:
            if not (session.can_toggle or session.can_previous or session.can_next):
                continue
            hwnd = win.pick_media_window(session.id, session.title, windows, id_of, strict=True)
            if hwnd and hwnd not in found:
                found[hwnd] = session
        return found

    def listen(self) -> None:
        """Follow the media sessions while open, so play/pause and what plays stay true."""
        if self._listening or self.strip.dock.testing:
            return
        from . import media
        if media.AVAILABLE:
            media.media().changed.connect(self.media_changed)
            self._listening = True

    def media_changed(self, _sessions=None) -> None:
        if not self.isVisible() or not self.windows:
            return
        media = self.media_for(self.windows)
        if bool(media) != bool(self.media):                # a row of buttons comes or goes: laid out again
            index = self.index
            self.close_now()
            self.show_for(index)
        elif media != self.media:
            self.media = media
            self.update()

    def control_rect(self, i: int, kind: str) -> QRectF:
        box = self.box(i)
        width = len(CONTROLS) * CONTROL_W + (len(CONTROLS) - 1) * CONTROL_GAP
        left = box.x() + (box.width() - width) / 2 + CONTROLS.index(kind) * (CONTROL_W + CONTROL_GAP)
        return QRectF(left, box.y() + box.height() - CONTROLS_H + 2, CONTROL_W, CONTROLS_H - 8)

    def control_at(self, i: int, pos) -> str:
        if not 0 <= i < len(self.windows) or self.windows[i].hwnd not in self.media:
            return ''
        for kind in CONTROLS:
            if self.control_rect(i, kind).contains(pos):
                return kind
        return ''

    def control_enabled(self, session, kind: str) -> bool:
        return {'previous': session.can_previous, 'toggle': session.can_toggle, 'next': session.can_next}[kind]

    def press_control(self, i: int, kind: str) -> None:
        """Send the app the button's command, as the taskbar's thumbnail toolbar does; play/pause
        shown at once, the next look at the sessions confirms it."""
        hwnd = self.windows[i].hwnd
        session = self.media.get(hwnd)
        if session is None or not self.control_enabled(session, kind):
            return
        if self.strip.dock.testing:
            self.sent.append((session.id, kind))
        else:
            from . import media
            media.media().command(session.id, kind)
        if kind == 'toggle':
            from dataclasses import replace
            self.media[hwnd] = replace(session, playing=not session.playing)
        self.update()

    def paint_controls(self, painter: QPainter, i: int, session, text: QColor, dark: bool) -> None:
        pressed = self.pressed is not None and self.pressed[0] == i
        for kind in CONTROLS:
            rect = self.control_rect(i, kind)
            ink = QColor(text)
            if not self.control_enabled(session, kind):
                ink.setAlpha(90)
            elif i == self.hover and self.on_control == kind:          # lit under the pointer, as Windows' own
                strength = 46 if pressed and self.pressed[1] == 'media:' + kind else 30
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(255, 255, 255, strength) if dark else QColor(0, 0, 0, strength - 8))
                painter.drawRoundedRect(rect, 5, 5)
            if kind != 'toggle':
                L.glyph(painter, rect, 'prev' if kind == 'previous' else 'next', ink, 13)
                continue
            painter.setPen(Qt.NoPen)                                  # play and pause drawn as shapes: crisp
            painter.setBrush(ink)
            side = 12.0
            middle = rect.center()
            if session.playing:
                bar = side * 0.32
                for x in (middle.x() - side / 2, middle.x() + side / 2 - bar):
                    painter.drawRoundedRect(QRectF(x, middle.y() - side / 2, bar, side), bar / 3, bar / 3)
            else:
                painter.drawPolygon(QPolygonF([QPointF(middle.x() - side * 0.38, middle.y() - side / 2),
                                               QPointF(middle.x() + side * 0.5, middle.y()),
                                               QPointF(middle.x() - side * 0.38, middle.y() + side / 2)]))

    def register_thumbs(self) -> None:
        ratio = self.devicePixelRatioF()
        own = wintypes.HWND(int(self.winId()))
        for i, window in enumerate(self.windows):
            thumb = ctypes.c_void_p()
            if dwmapi.DwmRegisterThumbnail(own, wintypes.HWND(window.hwnd), ctypes.byref(thumb)) != 0:
                self.thumbs.append(ctypes.c_void_p())
                continue
            size = wintypes.SIZE()
            dwmapi.DwmQueryThumbnailSourceSize(thumb, ctypes.byref(size))
            area = self.box(i).adjusted(6, TITLE_H, -6, -6 - (CONTROLS_H if self.media else 0))
            if size.cx > 0 and size.cy > 0:                 # keep the window's shape, centred in the box
                scale = min(area.width() / size.cx, area.height() / size.cy)
                w, h = size.cx * scale, size.cy * scale
                area = QRect(round(area.center().x() - w / 2), round(area.center().y() - h / 2), round(w), round(h))
            props = _ThumbProps()
            props.dwFlags = RECT_DESTINATION | OPACITY | VISIBLE | CLIENT_ONLY
            props.rcDestination = wintypes.RECT(round(area.left() * ratio), round(area.top() * ratio),
                                                round((area.right() + 1) * ratio), round((area.bottom() + 1) * ratio))
            props.opacity = round(255 * self.reveal)
            props.fVisible = True
            props.fSourceClientAreaOnly = False
            dwmapi.DwmUpdateThumbnailProperties(thumb, ctypes.byref(props))
            self.thumbs.append(thumb)

    def drop_thumbs(self) -> None:
        for thumb in self.thumbs:
            if thumb:
                dwmapi.DwmUnregisterThumbnail(thumb)
        self.thumbs = []

    def start_peek(self) -> None:
        if 0 <= self.hover < len(self.windows) and self.isVisible():
            self.peeking = self.windows[self.hover].hwnd
            peek(True, self.peeking, self.kept_over())

    def kept_over(self) -> list:
        """What stays over a peeked window, lowest first: every dock, the magnified icons, these previews."""
        dock = self.strip.dock
        found = [int(d.winId()) for d in [dock, *dock.others] if d.isVisible()]
        layer = getattr(self.strip, '_magnifier', None)
        if layer is not None and layer.isVisible():
            found.append(int(layer.winId()))
        found.append(int(self.winId()))
        return found

    def end_peek(self) -> None:
        self.peek_soon.stop()
        if self.peeking:
            self.peeking = 0
            peek(False)

    def close_now(self) -> None:
        self.stop_glide()
        self.end_peek()
        self.drop_thumbs()
        self.index = -1
        self.windows = []
        self.media = {}
        self.on_control = ''
        self.band = None
        self.hide()

    def leave_soon(self) -> None:
        if self.isVisible():
            self.hide_soon.start()

    # -- drawing
    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        look = self.strip.look
        dark = look.dark
        glass = self.band is not None and look.glass
        if glass:                                            # the cards' glass: the screen behind, frosted
            painter.fillRect(self.rect(), QColor(32, 32, 38) if dark else QColor(246, 246, 248))
            here = self.mapToGlobal(QPoint(0, 0)) - self.band_at
            ratio = self.band.devicePixelRatio()
            painter.drawPixmap(QRectF(self.rect()), self.band,
                               QRectF(here.x() * ratio, here.y() * ratio, self.width() * ratio, self.height() * ratio))
            pane = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            fill = self.strip.dock.panel_fill()
            key = (self.band.cacheKey(), fill.rgba(), dark)
            if getattr(self, '_tint_key', None) != key:          # the band's readable tint, once a band
                self._tint = L.readable_tint(self.band, fill, dark)
                self._tint_key = key
            cell = L.TINT_CELL                                   # its spots under this panel, where it is now
            part = QRectF(here.x() / cell, here.y() / cell, self.width() / cell, self.height() / cell)
            L.paint_clear_glass(painter, pane, self.RADIUS, fill, dark, self._tint, part)
            text = look.c(look.text)
        else:
            painter.fillRect(self.rect(), QColor(32, 32, 38) if dark else QColor(246, 246, 248))
            text = QColor('#f4f4f5' if dark else '#18181b')
        painter.setOpacity(self.reveal)
        halo = L.HALO
        if not glass:
            L.HALO = None                                    # solid ground here: no halo needed
        try:
            for i, window in enumerate(self.windows):
                box = QRectF(self.box(i))
                pressed = self.pressed is not None and self.pressed[0] == i
                if i == self.hover:                              # as the taskbar's: lit under the pointer,
                    painter.setPen(Qt.NoPen)                     # a touch more while pressed
                    strength = 34 if pressed and self.pressed[1] == 'thumb' else 22
                    painter.setBrush(QColor(255, 255, 255, strength) if dark else QColor(0, 0, 0, strength - 6))
                    painter.drawRoundedRect(box, 8, 8)
                icon = self.window_icon(window)
                title_x = box.x() + 8
                if icon is not None:
                    painter.drawPixmap(QRectF(title_x, box.y() + (TITLE_H - ICON) / 2, ICON, ICON), icon,
                                       QRectF(icon.rect()))
                    title_x += ICON + 8
                L.text(painter, QRectF(title_x, box.y() + 4, box.right() - 38 - title_x, TITLE_H - 6), window.title,
                       text, 12.5, 600, Qt.AlignLeft | Qt.AlignVCenter)
                if i == self.hover:
                    close = self.close_box(i)
                    if self.on_close:                            # Windows' close red, the cross white on it
                        painter.setPen(Qt.NoPen)
                        painter.setBrush(CLOSE_PRESSED if pressed and self.pressed[1] == 'close' else CLOSE_RED)
                        painter.drawRoundedRect(close, 4, 4)
                        L.glyph(painter, close, '\ue711', QColor(255, 255, 255), 12)
                    else:
                        L.glyph(painter, close, '\ue711', text, 12)
                controls = CONTROLS_H if self.media else 0
                if i < len(self.thumbs) and not self.thumbs[i]:
                    L.text(painter, box.adjusted(0, TITLE_H, 0, -controls), 'No preview', QColor(140, 140, 150), 12)
                session = self.media.get(window.hwnd)
                if session is not None:
                    self.paint_controls(painter, i, session, text, dark)
        finally:
            L.HALO = halo
        painter.setOpacity(1.0)
        if not glass:
            painter.setPen(QPen(QColor(255, 255, 255, 40) if dark else QColor(0, 0, 0, 30), 1))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))

    def close_box(self, i: int) -> QRectF:
        box = self.box(i)
        return QRectF(box.right() - 30, box.top() + 3, 26, TITLE_H - 6)

    def window_icon(self, window) -> QPixmap | None:
        """The window's own icon, as the taskbar's previews show beside each title; else its app's."""
        if window.hwnd not in self.icons:
            pixmap = None
            handle = win.window_icon(window.hwnd)
            if handle:
                image = QImage.fromHICON(handle)
                if not image.isNull():
                    pixmap = QPixmap.fromImage(image)
            if pixmap is None and 0 <= self.index < len(self.strip.groups):
                pixmap = self.strip.icon_for(self.strip.groups[self.index])
            self.icons[window.hwnd] = pixmap
        return self.icons[window.hwnd]

    # -- the pointer
    def index_at(self, pos) -> int:
        for i in range(len(self.windows)):
            if self.box(i).contains(pos):
                return i
        return -1

    def enterEvent(self, _):
        self.hide_soon.stop()

    def leaveEvent(self, _):
        self.hover = -1
        self.on_close = False
        self.on_control = ''
        self.end_peek()
        self.update()
        self.leave_soon()

    def mouseMoveEvent(self, event):
        pos = event.position()
        index = self.index_at(pos.toPoint())
        on_close = index >= 0 and self.close_box(index).contains(pos)
        control = self.control_at(index, pos)
        if on_close != self.on_close or control != self.on_control:
            self.on_close = on_close
            self.on_control = control
            self.update()
        if index != self.hover:
            self.hover = index
            self.update()
            if self.peeking:                               # already peeking: the next window at once
                self.peeking = 0
                if index >= 0:
                    self.start_peek()
                else:
                    peek(False)
            else:
                self.peek_soon.stop()
                if index >= 0:
                    self.peek_soon.start()

    def part_at(self, pos) -> tuple[int, str]:
        index = self.index_at(pos.toPoint())
        if index >= 0 and self.close_box(index).contains(pos):
            return index, 'close'
        control = self.control_at(index, pos)
        return index, ('media:' + control if control else 'thumb')

    def mousePressEvent(self, event):
        index, part = self.part_at(event.position())
        self.pressed = (index, part, event.button()) if index >= 0 else None
        self.update()

    def mouseReleaseEvent(self, event):
        """As the taskbar's previews: a click counts only where it was pressed (off the close button
        before letting go, nothing closes); the middle button closes, the right one opens the window's
        own menu."""
        pressed, self.pressed = self.pressed, None
        self.update()
        index, part = self.part_at(event.position())
        if index < 0 or pressed is None or pressed[:3] != (index, part, event.button()):
            return
        window = self.windows[index]
        if event.button() == Qt.LeftButton and part.startswith('media:'):    # the panel stays, as the taskbar's
            self.press_control(index, part[len('media:'):])
            return
        if event.button() == Qt.MiddleButton or (event.button() == Qt.LeftButton and part == 'close'):
            self.close_window(window.hwnd)
        elif event.button() == Qt.LeftButton:
            self.close_now()
            from .veil import bring_up
            bring_up(self.strip.dock, window.hwnd)
            QTimer.singleShot(150, self.strip.refresh)
        elif event.button() == Qt.RightButton:
            self.window_menu(window.hwnd, event.globalPosition().toPoint())

    def close_window(self, hwnd: int) -> None:
        self.end_peek()
        win.close(hwnd)                                      # as the taskbar's preview does
        QTimer.singleShot(250, self.strip.refresh)
        QTimer.singleShot(300, lambda: self.show_for(self.index) if self.isVisible() else None)

    def window_menu(self, hwnd: int, where: QPoint) -> None:
        """The window's own menu (its title bar's), as a right-click on the taskbar's preview opens."""
        self.end_peek()
        self.hide_soon.stop()
        dock = self.strip.dock
        menu = dock.new_menu()
        for name, command, allowed in win.window_commands(hwnd):
            if command == win.SC_CLOSE:
                menu.addSeparator()
            action = menu.addAction(name)
            action.setEnabled(allowed)
            if command == win.SC_CLOSE:
                action.triggered.connect(lambda _=False, h=hwnd: self.close_window(h))
            else:
                action.triggered.connect(lambda _=False, h=hwnd, c=command: (self.close_now(), win.window_command(h, c)))
        dock.show_menu(menu, where, above=False)
        menu.deleteLater()
        if not self.underMouse():
            self.leave_soon()
