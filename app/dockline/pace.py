"""Redraws kept to the screen's own frame rate.

Every move of the pointer over the bar asked its windows to redraw, and Qt drew each ask as it came:
with a mouse reporting 500-1000 times a second, the bar and the magnified icons were drawn hundreds
of times a second - more than any screen shows - and hovering the icons took 65-88% of a core, on
the PC and the laptop alike (2026-12-13). A paced window draws at most once a frame: an ask that
comes sooner waits for the next frame, with everything asked meanwhile drawn together then.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer
from PySide6.QtWidgets import QWidget

from . import suitetheme as theme


def frame_seconds() -> float:
    """How long a frame lasts on the fastest screen (at least once a frame there)."""
    try:
        return max(1, theme.frame_interval()) / 1000
    except Exception:                       # noqa: BLE001 - no screens yet
        return 1 / 60


class _Pacer(QObject):
    def eventFilter(self, obj, event):
        if event.type() != QEvent.UpdateRequest or not isinstance(obj, QWidget):
            return False
        now = time.perf_counter()
        due = getattr(obj, '_paced_at', 0.0) + frame_seconds() - 0.0015   # a little early: never a frame late
        if now >= due:
            obj._paced_at = now
            return False
        if not getattr(obj, '_paced_waiting', False):
            obj._paced_waiting = True
            QTimer.singleShot(max(1, round((due - now) * 1000)), obj, lambda o=obj: _draw(o))
        return True                          # drawn at the next frame, all it was asked meanwhile with it


def _draw(widget: QWidget) -> None:
    widget._paced_waiting = False
    try:
        QCoreApplication.postEvent(widget, QEvent(QEvent.UpdateRequest))
    except RuntimeError:                     # it went meanwhile
        pass


_pacer: _Pacer | None = None


def install(window: QWidget) -> None:
    """Pace a top-level window's redraws (its own filter: never one on every event of the app)."""
    global _pacer
    if _pacer is None:
        _pacer = _Pacer()
    window.installEventFilter(_pacer)
