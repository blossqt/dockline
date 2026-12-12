"""Dockline's own windows drawn at the scale Windows gives the display they show on.

A display turned off and on again (H's main monitor, 2026-12-12) moves windows between displays
of different scales (100% and 125% on the test PC) while Dockline keeps running. Qt can then keep a
window's old scale - Keytap's long-lived pop-up came out zoomed that way (keytap#22) - so a pop-up
window is checked as it is shown, and made afresh when Qt's scale and Windows' differ."""

from __future__ import annotations

import shiboken6
from PySide6.QtCore import QRect
from PySide6.QtGui import QGuiApplication

from . import win


def alive(obj) -> bool:
    """Its Qt side still exists (not deleted along with a dock that went)."""
    try:
        return obj is not None and shiboken6.isValid(obj)
    except (TypeError, RuntimeError):
        return False


def windows_scale(geometry: QRect, screen=None) -> float | None:
    """The scale Windows gives the display a rectangle in Qt's pixels is on. Qt keeps a display's
    top-left corner in Windows' pixels and scales only from there."""
    screen = screen or QGuiApplication.screenAt(geometry.center())
    if screen is None:
        return None
    try:
        corner, ratio = screen.geometry().topLeft(), screen.devicePixelRatio()
    except RuntimeError:
        return None
    centre = geometry.center()
    return win.scale_at(corner.x() + round((centre.x() - corner.x()) * ratio),
                        corner.y() + round((centre.y() - corner.y()) * ratio))


def keep_scale(window, geometry: QRect, screen=None) -> bool:
    """Before a pop-up window shows at geometry: on that display, at its scale. True when its
    native window had a stale scale and was made afresh."""
    if QGuiApplication.platformName() != 'windows':
        return False                               # tests draw off screen, where Windows' scale isn't theirs
    screen = screen or QGuiApplication.screenAt(geometry.center()) or QGuiApplication.primaryScreen()
    if screen is None:
        return False
    window.winId()
    handle = window.windowHandle()
    if handle is not None and handle.screen() is not screen:
        if window.isVisible():
            window.hide()                          # moved while hidden: no frame at the old scale
        handle.setScreen(screen)
    scale = windows_scale(geometry, screen)
    if scale is None or abs(window.devicePixelRatioF() - scale) <= 0.01:
        return False
    window.hide()
    window.destroy()                               # its native window, with the stale scale
    window.winId()                                 # a new one, which asks Windows its scale
    handle = window.windowHandle()
    if handle is not None:
        handle.setScreen(screen)
    return True
