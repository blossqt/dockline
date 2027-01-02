"""suitetheme: the suite's look in a Qt app - its pink, check boxes, colours, fonts and cards,
its glass and its animations.

SHARED FILE - the same file sits in the ui folder of the suite's Qt apps
(Keytap, Dropshift, Grabbit). This copy, in Hanami, is the original: change
it here and copy it over; Hanami's tests/check_copies.py says whether they match.

Each app's own ui/theme.py takes everything from here (`from .suitetheme
import *`) and adds what only that app needs - a few more colours, by
subclassing Colors - so the app's modules go on using `theme.<name>`.

The highlight is the suite's blossom pink, ACCENT - the colour of every suite
app's icon tile - rather than the Windows accent, which on this kind of
machine follows the wallpaper and could be any colour at all. It is too pale
for white text or for lines on white: text on it is ON_ACCENT, and the pink as
text or a line on the window is ink().

Glass: every window of the suite is a pane of glass, as Windows 11's own are.
An app calls frost(window) once, before the window is first shown. A framed
window then takes Windows' Acrylic alone (the glass is always at 100%
transparency, glass_clear(); the veil of the suite's own that thinner choices
put over it is none there), drawn by Windows, so it follows the window
perfectly as it is dragged; a
frameless one (a card, a menu, a toast, a shelf) draws its glass itself, from
the screen behind it (see "glass from the screen"), with Windows' rounded
corners and shadow - so it paints no shadow of its own (glass_on() says
which). colors() turns see-through to match, and paint_glass() draws the pane.
Glass needs Windows 11 22H2 and Windows' transparency effects on (Settings >
Personalisation > Colours); without them everything stays solid, as before.

The glass is frosted: clear glass that softens what is behind it, and gathers
a little of what lies beyond a window's edges in at its rim. (A second look,
Liquid glass, was removed on 2026-11-20 at the user's wish; look() is always
'frosted'.)

frost() also brings the suite's animations, unless they are off (motion_on()):
pop-ups fade in, and out again when closed with fade_out(); a window's parts
rise into place one after another as it opens (stagger_in), and a stacked
page's as it comes up; progress bars glide to each new value;
and check boxes tick (switches spring across) smoothly - all moving on once
a frame, at the fastest screen's refresh rate (frame_interval). A style sheet
made from this module's colours should be set with restyle(), so it follows
the look and Windows' light or dark as they change.
"""

from __future__ import annotations

import collections
import ctypes
import itertools
import json
import math
import os
import queue
import re
import sys
import threading
import time
import weakref
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass, replace
from functools import wraps

from PySide6.QtCore import (QAbstractAnimation, QEasingCurve, QEvent, QObject, QPoint, QPointF, QPropertyAnimation,
                            QRect, QRectF, QSize, QSizeF, Qt, QSequentialAnimationGroup, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QFontDatabase, QGuiApplication, QImage, QImageIOHandler, QImageReader, QLinearGradient,
                           QFontMetricsF, QPaintDevice, QPaintEngine, QPainter, QPainterPath, QPalette, QPen, QPixmap, QRegion,
                           QTextLayout, QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QAbstractSpinBox, QApplication, QCheckBox,
                               QComboBox, QSlider,
                               QDialog, QFrame, QGraphicsEffect, QLabel,
                               QGraphicsOpacityEffect, QLineEdit, QMainWindow, QMenuBar, QProgressBar, QProxyStyle,
                               QPushButton, QScrollArea, QStackedWidget, QStatusBar, QStyle, QStyleOption, QStyleOptionButton, QStyleOptionComboBox,
                               QStyleOptionSpinBox, QStyleOptionToolButton,
                               QToolBar, QToolButton, QVBoxLayout, QWidget)

__all__ = ['KEYED', 'keyed_face', 'ACCENT', 'ACCENT_HOVER', 'ON_ACCENT', 'ROSE', 'SuiteStyle', 'install', 'Colors', 'is_dark', 'mode_of', 'in_mode', 'FLOWER_READ', 'veil',
           'colors', 'ink', 'Words', 'words', 'draw_words', 'forget_words', 'colors_at', 'font', 'serif', 'paint_shadow', 'card_style', 'primary_ink', 'panel_css', 'panel_fill', 'GLASS_RADIUS',
           'glass_on', 'frost', 'paint_glass', 'css', 'fade_in', 'LOOKS', 'look',
           'glass_clear', 'CLEAR_DEFAULT', 'CLEAR_FORMER_MOST',
           'motion_on', 'forget_retired_choices', 'MODES', 'mode', 'set_mode', 'app_mode', 'restyle',
           'on_restyle', 'light_up', 'BACKDROP_OPACITY', 'fade_out', 'stagger_in',
           'game_downloads', 'game_in_front',
           'quiet_now', 'on_game', 'prepare_glass', 'frame_interval', 'animate', 'stop_animation', 'leave', 'walled', 'closes_on_escape', 'ESCAPE_CLOSES', 'TYPE', 'SPACE', 'QUICK', 'STEADY', 'GENTLE', 'text', 'Label', 'Pages', 'Rolling', 'rise', 'baseline', 'line_rect', 'draw_line']

ACCENT = '#ffd1dc'         # the suite's blossom pink: buttons, ticks, highlights
ACCENT_HOVER = '#ffe0e8'
ON_ACCENT = '#a61e4d'      # text and ticks drawn on ACCENT, which is too pale for white
KEYED_ACCENT = '#f9a8c1'   # ACCENT under a control the keyboard is on (see KEYED)
ROSE = '#c2255c'           # the mark on the icons: the pink as text or a line on white
# The suite's scale (2026-11-01): every window takes its text sizes, gaps and timings from these,
# so the apps feel like one. Text in points; title and page are Geist Serif (serif()).
# Since 2026-11-02 its lower steps are Windows 11's (caption 12 px, body 14 px) and steps are a
# clear 1-2 px apart: 8.5 pt notes under 9.5 pt labels were too small and read as a mistake.
# small (13 px) is a line about something: a setting's description, a card's.
# heading (15 px) is a section's title, in Segoe UI Semibold.
TYPE = {'tiny': 8, 'caption': 9, 'small': 9.75, 'body': 10.5, 'strong': 10.5,
        'heading': 11.25, 'title': 17, 'page': 21}
SPACE = (4, 8, 12, 16, 24, 32)     # px: gaps and margins are these (a 1-2 px nudge aside)
QUICK, STEADY, GENTLE = 90, 140, 180     # ms: a press or fade, a slide, a panel or toast coming in

GLASS_RADIUS = 8           # the corners Windows 11 rounds a frameless glass window to


_INDICATOR_WIDTH, _INDICATOR_HEIGHT = QStyle.PM_IndicatorWidth, QStyle.PM_IndicatorHeight


_rises: dict = {}         # how far a line's letters stand over its baseline, by font and text


def rise(metrics: QFontMetricsF, text: str) -> float:
    """How far a line's letters stand over its baseline: its capitals' height (or its tallest
    letter's), or the x-height of a line with none. Descenders aren't counted: they hang below."""
    key = (metrics.height(), metrics.ascent(), metrics.capHeight(), text)
    found = _rises.get(key)
    if found is None:
        if len(_rises) > 2000:
            _rises.clear()
        letters = text.replace('&', '')
        if any(c.isupper() or c.isdigit() or c in 'bdfhklt' for c in letters):
            found = metrics.capHeight()             # a font's own measure: a glyph's ink box is rounded out
        elif any(c.isalpha() for c in letters):
            found = metrics.xHeight()
        else:
            found = max(0.0, -metrics.tightBoundingRect(letters.strip() or 'x').top())
        _rises[key] = found
    return found


def baseline(metrics: QFontMetricsF, text: str, top: float, height: float) -> float:
    """The baseline that centres a line in a height as the eye sees it: the middle of its letters
    from their top to the baseline is the middle of the height, the descenders hanging below
    (CSS's text-box-trim: cap alphabetic). Centring the line's box, as Qt does, leaves the letters
    a pixel or two high or low by font (Segoe UI's box has more room above its capitals than
    under its baseline), and centring its ink lifts a line with a g or a y (the user, 2026-11-27,
    of "Settings" by its icon: "text not centered")."""
    return top + (height + rise(metrics, text)) / 2


def line_rect(metrics: QFontMetricsF, rect, flags, text: str):
    """For one line drawn centred in rect's height (flags with AlignVCenter or AlignCenter): the
    rectangle and flags to draw it with so that its letters are centred (baseline()), not its
    line's box. Anything else - top or bottom aligned, wrapped, more than a line - as it was."""
    flags = int(flags)
    if not flags & int(Qt.AlignVCenter) or flags & int(Qt.TextWordWrap) or '\n' in text or not text:
        return rect, flags
    base = baseline(metrics, text, rect.top(), rect.height())
    flags = (flags & ~int(Qt.AlignVertical_Mask)) | int(Qt.AlignTop)
    return QRectF(rect.left(), base - metrics.ascent(), rect.width(), metrics.ascent() + metrics.descent() + 1), flags


def draw_line(painter: QPainter, rect, flags, text: str) -> None:
    """One line of text in rect, aligned across as flags say, its letters centred in rect's height
    (baseline()) whatever flags say of the height."""
    flags = (int(flags) & ~int(Qt.AlignVertical_Mask)) | int(Qt.AlignVCenter)
    draw_text(painter, *line_rect(QFontMetricsF(painter.font()), QRectF(rect), flags, text), text)


_told: list | None = None     # the texts asked for while a button's drawing is written down (_draw_once())
_laid: dict = {}          # text broken into lines and shaped, by text, font, flags and width (draw_text())
_LAID_MOST = 400          # a kilobyte or two each
_WRAP, _ONE_LINE = int(Qt.TextWordWrap), int(Qt.TextSingleLine)
_RIGHT, _MIDDLE, _HALFWAY = int(Qt.AlignRight), int(Qt.AlignHCenter), int(Qt.AlignVCenter)
_LAID_FLAGS = (int(Qt.AlignLeft) | _RIGHT | _MIDDLE | int(Qt.AlignTop) | _HALFWAY | _WRAP | _ONE_LINE
               | int(Qt.AlignAbsolute) | int(Qt.TextForceLeftToRight) | int(Qt.TextExpandTabs))
_RIGHT_TO_LEFT = re.compile('[\u0590-\u08ff\u200f\u202b\u202e\u2067\ufb1d-\ufdff\ufe70-\ufeff\U00010800-\U00010fff\U0001e800-\U0001efff]').search
_MNEMONICS = int(Qt.TextShowMnemonic) | int(Qt.TextHideMnemonic)


def draw_text(painter: QPainter, rect: QRectF, flags: int, text: str) -> None:
    """painter.drawText(rect, flags, text), its lines kept from the last time. Qt breaks a text into
    lines and shapes it anew at each drawText, three quarters of the time that takes, and the words
    over the flower are drawn ten times a second. Drawn here at the very places drawText draws
    them; what this doesn't know (other flags, '&' marking a letter) is left to it."""
    if _told is not None:
        _told.append((QRectF(rect), flags, text, painter.font(), painter.pen()))
        return
    key = (text, painter.font(), flags, rect.width() if flags & _WRAP else 0)
    kept = _laid.get(key)
    if kept is None:
        if len(_laid) >= _LAID_MOST:
            _laid.clear()
        kept = _laid[key] = _lay_out(painter, rect, flags, text)
    layout, width, height, lines = kept
    if layout is None:
        painter.drawText(rect, flags, text)
        return
    left, top = _beside(flags, rect.width() - width, rect.height() - height)
    x, y = rect.x() + left, rect.y() + top
    inside = rect.contains(QRectF(x, y, width, height))
    if not inside:
        painter.save()
        painter.setClipRect(rect, Qt.IntersectClip)
    if lines is None:
        layout.draw(painter, QPointF(x, y))
    else:                           # each in the middle, or at the right, by its own width
        for line, across in lines:
            line.draw(painter, QPointF(rect.x() + _beside(flags, rect.width() - across, 0)[0], y))
    if not inside:
        painter.restore()


def _lay_out(painter: QPainter, rect: QRectF, flags: int, text: str) -> tuple:
    """A text's lines as drawText lays them out, their width and height, and, for words not at the
    left, each line with its own width; no lines where drawText has to draw it."""
    left_to_qt = None, 0, 0, None
    if not text or flags & ~(_LAID_FLAGS | _MNEMONICS) or flags & _MNEMONICS and '&' in text \
            or '\x9c' in text or '\t' in text or not text.isascii() and _RIGHT_TO_LEFT(text):
        return left_to_qt
    font = painter.font()
    lines = text.replace('\r', ' ').replace('\n', ' ' if flags & _ONE_LINE else '\u2028')
    layout = QTextLayout(lines, font)
    option = layout.textOption()
    option.setTextDirection(Qt.LeftToRight)
    layout.setTextOption(option)
    layout.setCacheEnabled(True)
    leading = QFontMetricsF(font).leading()
    width, height, each = 0.0, -leading, []
    layout.beginLayout()
    while (line := layout.createLine()).isValid():
        line.setLineWidth(rect.width() if flags & _WRAP else 0x01000000)
        height = math.ceil(height + leading)
        line.setPosition(QPointF(0, height))
        height += line.ascent() + line.descent()
        width = max(width, line.naturalTextWidth())
        each.append((line, line.horizontalAdvance()))
    layout.endLayout()
    for spare in (0, 1):            # laid out from right to left, or by a Qt that does it otherwise: its to draw
        room = QRectF(0, 0, rect.width(), rect.height() + spare)
        at = _beside(flags, room.width() - width, room.height() - height)
        if painter.boundingRect(room, flags, text) != QRectF(*at, width, height):
            return left_to_qt
    return layout, width, height, each if flags & (_RIGHT | _MIDDLE) else None


def forget_words() -> None:
    """Let go of every text kept so as to be drawn again quickly: an app's that was locked, say."""
    _laid.clear()
    _rises.clear()


def _beside(flags: int, across: float, down: float) -> tuple[float, float]:
    """How much of the room beside a text and under it goes at its left and over it, by its flags."""
    return (across if flags & _RIGHT else across / 2 if flags & _MIDDLE else 0,
            down / 2 if flags & _HALFWAY else 0)


_COMBO, _SPIN = QStyle.CC_ComboBox, QStyle.CC_SpinBox
_COMBO_SIZE, _SPIN_SIZE = QStyle.CT_ComboBox, QStyle.CT_SpinBox


class SuiteStyle(QProxyStyle):
    """Windows' own style, with check boxes drawn in the suite's pink (as switches where asked).

    Windows 11's style loses a ticked box's fill once a style sheet is in
    play, leaving a bare tick that looks cut off. Drawing the box here keeps
    it whole, in any mode, whatever the accent colour of the day. A box that
    frost() wired up ticks smoothly (a switch springs across): its fill and
    tick follow _TICK, which its animation moves from 0 to 1.
    """

    SIZE = 18
    SWITCH = (34, 20)
    FIELD_INSET = 8
    FIELD = 32          # a box to choose from or step in is at least this high, near a text field's

    def pixelMetric(self, metric, option=None, widget=None):
        # Asked hundreds of times a frame (a list's header and rows), so the two it answers itself
        # are told apart by identity, not by == on enums, which Python spends far longer over.
        if metric is _INDICATOR_WIDTH:
            return self.SWITCH[0] if _switches(widget) else self.SIZE
        if metric is _INDICATOR_HEIGHT:
            return self.SWITCH[1] if _switches(widget) else self.SIZE
        return super().pixelMetric(metric, option, widget)

    def polish(self, target):
        out = super().polish(target)
        if isinstance(target, _WHEEL_VALUES):
            target.installEventFilter(_wheels())
        if hasattr(target, _ONCE):
            delattr(target, _ONCE)              # styled anew
        if isinstance(target, QAbstractScrollArea):
            # Listen only on viewports and value controls, not every widget in the app.
            try:
                target.viewport().installEventFilter(_wheels())
            except RuntimeError:                # one being put together or taken apart
                pass
        if isinstance(target, QWidget) and target.inherits('QComboBoxPrivateContainer'):
            target.installEventFilter(_popups())    # a box's list of choices: solid, see _Popups
            _make_solid(target)
        return out

    def drawItemText(self, painter, rect, flags, palette, enabled, text, role=QPalette.NoRole):
        """A button's, a box's or a check box's words: one line centred in its height has its
        letters centred (baseline()), not its line's box. Other words are drawn as Qt's styles do."""
        one_line = flags & _HALFWAY and not flags & _WRAP and '\n' not in text
        if text and (one_line or enabled):
            room = QRectF(rect)
            if one_line:
                # drawn here, at a fractional top: QCommonStyle's whole-pixel rectangle rounds the
                # baseline as much as a pixel off
                room, flags = line_rect(QFontMetricsF(painter.font()), room, flags, text.replace('&&', '&'))
            painter.save()
            if role != QPalette.NoRole:
                painter.setPen(QPen(palette.brush(role), painter.pen().widthF()))
            draw_text(painter, room, flags, text)
            painter.restore()
            return
        super().drawItemText(painter, rect, flags, palette, enabled, text, role)

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PE_FrameFocusRect:     # no focus outlines, dotted or otherwise (the user's wish)
            return
        if element == QStyle.PE_PanelLineEdit and widget is not None \
                and isinstance(widget.parentWidget(), (QAbstractSpinBox, QComboBox)):
            return                                      # _field has drawn the whole box
        if element != QStyle.PE_IndicatorCheckBox:
            super().drawPrimitive(element, option, painter, widget)
            return
        state = option.state
        partly = bool(state & QStyle.State_NoChange)
        step = widget.property(_TICK) if isinstance(widget, QCheckBox) else None
        moving = step is not None
        if not moving:
            step = 1.0 if state & QStyle.State_On or partly else 0.0
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        if not state & QStyle.State_Enabled:
            painter.setOpacity(0.45)
        with mode_of(widget):
            if _switches(widget):
                self._pill_switch(option, painter, float(step), _keyed(widget))
            else:
                self._box(option, painter, float(step), partly, _keyed(widget))
        painter.restore()

    def sizeFromContents(self, kind, option, size, widget=None):
        size = super().sizeFromContents(kind, option, size, widget)
        if kind is _COMBO_SIZE or kind is _SPIN_SIZE:
            # Keep the full native text area when subControlRect moves its leading edge.
            size.setWidth(size.width() + self.FIELD_INSET)
            size.setHeight(max(size.height(), self.FIELD))
        return size

    def subControlRect(self, control, option, part, widget=None):
        rect = super().subControlRect(control, option, part, widget)
        if (control is _COMBO and part == QStyle.SC_ComboBoxEditField
                or control is _SPIN and part == QStyle.SC_SpinBoxEditField):
            rect.setLeft(max(rect.left(), option.rect.left() + self.FIELD_INSET))      # its words clear of the round corner
        return rect

    def drawComplexControl(self, control, option, painter, widget=None):
        if control is _COMBO or control is _SPIN:
            if widget is not None and isinstance(option, (QStyleOptionComboBox, QStyleOptionSpinBox)) and option.frame:
                painter.save()
                painter.setRenderHint(QPainter.Antialiasing)
                with mode_of(widget):
                    self._field(control, option, painter, widget)
                painter.restore()
                return
        super().drawComplexControl(control, option, painter, widget)

    def _field(self, control, option, painter, widget):
        """A box to choose from or to step a number in, as the suite's text fields are: a rounded soft
        fill with a hairline, and chevrons of one weight. Its words are the control's own."""
        c = colors()
        state = option.state
        if not state & QStyle.State_Enabled:
            painter.setOpacity(0.5)
        hover = state & QStyle.State_MouseOver and state & QStyle.State_Enabled
        typing = state & QStyle.State_HasFocus and (control is _SPIN or option.editable)
        keyed = _keyed(widget) and not typing
        painter.setPen(QPen(c.edge if typing else c.dim if hover else c.border, 1))
        painter.setBrush(QColor(keyed_face()) if keyed else c.chip)
        painter.drawRoundedRect(QRectF(option.rect).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        painter.setBrush(Qt.NoBrush)
        if control is _COMBO:
            self._chevron(painter, self.subControlRect(control, option, QStyle.SC_ComboBoxArrow, widget), 4, 1, c.dim)
        elif option.buttonSymbols != QAbstractSpinBox.NoButtons:
            for part, able, way in ((QStyle.SC_SpinBoxUp, QAbstractSpinBox.StepUpEnabled, -1),
                                    (QStyle.SC_SpinBoxDown, QAbstractSpinBox.StepDownEnabled, 1)):
                painter.save()
                if not option.stepEnabled & able:
                    painter.setOpacity(painter.opacity() * 0.4)
                pressed = option.activeSubControls & part and state & QStyle.State_Sunken
                self._chevron(painter, self.subControlRect(control, option, part, widget), 3, way,
                              c.text if pressed else c.dim)
                painter.restore()

    @staticmethod
    def _chevron(painter, room, reach, way, color):
        middle = QRectF(room).center()
        rise = reach / 2 * way
        painter.setPen(QPen(color, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPolyline([QPointF(middle.x() - reach, middle.y() - rise), QPointF(middle.x(), middle.y() + rise),
                              QPointF(middle.x() + reach, middle.y() - rise)])

    def _pill_switch(self, option, painter, step, keyed=False):
        """A switch in the frosted look (21st.dev's HeroUI switch): a soft track that turns pink,
        and a wide white knob that slides across it - wider still while it is held down.
        Reached with the keyboard (keyed), its fill deepens: no outline."""
        c = colors()
        state = option.state
        width, height = self.SWITCH
        rect = QRectF(option.rect)
        track = QRectF(rect.x() + 0.5, rect.center().y() - height / 2 + 0.5, width - 1, height - 1)
        bend = track.height() / 2
        on = min(1.0, max(0.0, step))
        hover = state & QStyle.State_MouseOver and state & QStyle.State_Enabled
        painter.setPen(QPen(c.edge, 1) if hover else Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 80 if keyed else 34) if is_dark() else
                         QColor(0, 0, 0, 62 if keyed else 22))
        painter.drawRoundedRect(track, bend, bend)
        if on > 0:
            base = painter.opacity()
            painter.setOpacity(base * on)
            painter.setPen(QPen(c.edge, 1))
            painter.setBrush(QColor(KEYED_ACCENT if keyed else ACCENT))
            painter.drawRoundedRect(track, bend, bend)
            painter.setOpacity(base)
        size = track.height() - 4
        knob_width = size * 1.15 + (3 if state & QStyle.State_Sunken else 0)
        room = track.width() - 4 - knob_width
        knob = QRectF(track.x() + 2 + room * step, track.center().y() - size / 2, knob_width, size)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 28))
        painter.drawRoundedRect(knob.translated(0, 1), size / 2, size / 2)
        painter.setBrush(QColor(255, 255, 255))
        painter.drawRoundedRect(knob, size / 2, size / 2)

    def _box(self, option, painter, step, partly, keyed=False):
        c = colors()
        state = option.state
        base = painter.opacity()
        side = min(option.rect.width(), option.rect.height(), self.SIZE) - 1
        box = QRectF(0, 0, side, side)
        box.moveCenter(QRectF(option.rect).center())
        hover = state & QStyle.State_MouseOver and state & QStyle.State_Enabled
        painter.setPen(QPen(c.edge if hover or step > 0.5 else c.dim, 1))
        painter.setBrush(QColor(keyed_face()) if keyed else c.chip)
        painter.drawRoundedRect(box, side * 0.22, side * 0.22)
        if step <= 0:
            return
        # The pink fills in from the middle, then the tick draws itself.
        grow = 0.55 + 0.45 * min(1.0, step * 1.6)
        inner = QRectF(0, 0, side * grow, side * grow)
        inner.moveCenter(box.center())
        painter.setPen(QPen(c.edge, 1) if grow >= 1 else Qt.NoPen)
        painter.setBrush(QColor(KEYED_ACCENT if keyed else ACCENT))
        painter.setOpacity(base * min(1.0, step * 2))
        painter.drawRoundedRect(inner, inner.width() * 0.22, inner.width() * 0.22)
        painter.setOpacity(base)
        pen = QPen(QColor(ON_ACCENT), max(1.6, side * 0.12), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        x, y = box.x(), box.y()
        if partly:
            painter.drawLine(QPointF(x + side * 0.28, y + side / 2), QPointF(x + side * 0.72, y + side / 2))
        elif step > 0.35:
            tick = QPainterPath(QPointF(x + side * 0.26, y + side * 0.52))
            tick.lineTo(x + side * 0.43, y + side * 0.69)
            tick.lineTo(x + side * 0.75, y + side * 0.33)
            drawn = (step - 0.35) / 0.65
            painter.drawPath(tick if drawn >= 1 else _part_of(tick, drawn))


KEYED = 'keyed'      # a control's property while the keyboard is on it, reached with Tab: its fill
                     # shows where the keyboard is, as there are no focus outlines (the user's wish)


def _keyed(widget) -> bool:
    return widget is not None and bool(widget.property(KEYED))


def keyed_face() -> str:
    """The fill of a button, box or field the keyboard is on."""
    return '#64364d' if is_dark() else '#f6c9d8'


def _focus_moved(old, new) -> None:
    """The keyboard went from one control to another. Only what Tab or an arrow key reached is
    marked: a click shows for itself what it was on."""
    if old is not None and _keyed(old):
        _mark_keyed(old, False)
    if (new is not None and QApplication.mouseButtons() == Qt.NoButton
            and new.window().testAttribute(Qt.WA_KeyboardFocusChange)):
        _mark_keyed(new, True)


def _mark_keyed(widget, on: bool) -> None:
    try:
        widget.setProperty(KEYED, on)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()
        if isinstance(widget, QAbstractItemView):
            widget.viewport().update()
    except RuntimeError:            # deleted by Qt meanwhile
        pass


SWITCH = '_suite_switch'        # a check box's property: drawn as a switch (a setting's on/off)


def _switches(widget) -> bool:
    """Whether a check box is drawn as a switch: those marked SWITCH (settings)."""
    return isinstance(widget, QCheckBox) and bool(widget.property(SWITCH))


def _part_of(path: QPainterPath, share: float) -> QPainterPath:
    """The first share of a path's length, for a tick drawing itself."""
    out = QPainterPath(path.pointAtPercent(0))
    steps = 24
    for i in range(1, steps + 1):
        t = share * i / steps
        out.lineTo(path.pointAtPercent(path.percentAtLength(path.length() * t)))
    return out


_style = None
_watch = None
_wall_watch = None


def install(app) -> None:
    """Give the app the suite's style, right after making the QApplication.

    Kept here so Python never frees it under Qt. The suite's light or dark is
    taken now; Windows going light or dark, and the look, the animations or
    light or dark changing in Hanami, are followed from here on.
    """
    global _style, _watch, _wall_watch
    _style = SuiteStyle()
    app.setStyle(_style)
    app.focusChanged.connect(_focus_moved)
    # One family for every widget (2026-11-02): Windows gives buttons, boxes and menus its own
    # Segoe UI, beside the Segoe UI Variable of font() - two fonts side by side. At its own size.
    app.setFont(font(app.font().pointSizeF() if app.font().pointSizeF() > 0 else 9))
    _apply_mode(starting=True)
    app.styleHints().colorSchemeChanged.connect(lambda *_: _suite_changed())
    # The look is chosen in Hanami, for the whole suite: each app looks for a change now and then.
    _watch = QTimer(app)
    _watch.setInterval(2000)
    _watch.timeout.connect(_look_changed)
    _watch.start()
    _honour_timers()
    _frame_rate()
    _ui_effects()
    on_restyle(_ui_effects)
    app.screenAdded.connect(_screen_added)
    app.screenRemoved.connect(lambda *_: _frame_rate())
    for screen in app.screens():
        screen.refreshRateChanged.connect(lambda *_: _frame_rate())
    QTimer.singleShot(_WARM_AFTER, _warm_up)
    _wall_watch = QTimer(app)
    _wall_watch.setInterval(60_000)
    _wall_watch.timeout.connect(_look_at_wall)
    _wall_watch.start()
    QTimer.singleShot(_WARM_AFTER + 500, _look_at_wall)
    _watch_rest(app)


# --------------------------------------------------------------------------- memory at rest
#
# An app at rest - none of its windows in use, none opening or closing - gives Windows back the
# memory it is not using: what Python and Qt set up at start and never touch again, the pictures
# of windows since closed. Task Manager's Memory column fell from 25 MB to 3-8 MB for Hanami, Keytap
# and Dropshift (2026-12-01). Pages it touches again come back from memory Windows still holds, in
# microseconds each, so a window opening later opens as quickly.

_REST_LOOK = 10_000         # ms between looks at whether the app is at rest
_REST_AFTER = 30.0          # s at rest before its memory is given back
_REST_AGAIN = 600.0         # s, and again this often while it stays at rest
_rest_watch = None
_rest_state: dict = {}


def _in_use(app) -> tuple:
    """What says the app is being used, as a value that changes when that does: its active window,
    an open pop-up, and the windows it shows."""
    active, popup = app.activeWindow(), app.activePopupWidget()
    shown = frozenset(id(w) for w in app.topLevelWidgets() if w.isVisible())
    return (active is not None or popup is not None, shown)


def _watch_rest(app) -> None:
    global _rest_watch
    if os.environ.get('SUITE_TRIM') == '0' or QGuiApplication.platformName() != 'windows':
        return
    _rest_state.update(seen=None, since=time.monotonic(), trimmed=0.0)
    _rest_watch = QTimer(app)
    _rest_watch.setInterval(_REST_LOOK)
    _rest_watch.timeout.connect(lambda: _rest_tick(app))
    _rest_watch.start()


def _rest_tick(app, now: float | None = None) -> bool:
    """Give memory back when the app has been at rest long enough: True when it did."""
    now = time.monotonic() if now is None else now
    try:
        seen = _in_use(app)
    except RuntimeError:
        return False
    if seen != _rest_state.get('seen') or seen[0]:
        _rest_state.update(seen=seen, since=now, trimmed=0.0)
        return False
    if now - _rest_state['since'] < _REST_AFTER:
        return False
    if _rest_state['trimmed'] and now - _rest_state['trimmed'] < _REST_AGAIN:
        return False
    _rest_state['trimmed'] = now
    forget_shadows()
    give_back_memory()
    return True


def give_back_memory() -> None:
    """Hand Windows back the memory the app is not using now (its working set: it stays committed,
    and comes back on touch) - on a thread of its own, so the windows' thread never waits on it."""
    def trim() -> None:
        try:
            kernel = ctypes.WinDLL('kernel32')
            kernel.GetCurrentProcess.restype = wintypes.HANDLE
            kernel.SetProcessWorkingSetSize.argtypes = [wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t]
            kernel.SetProcessWorkingSetSize(kernel.GetCurrentProcess(), ctypes.c_size_t(-1), ctypes.c_size_t(-1))
        except (AttributeError, OSError):
            pass
    threading.Thread(target=trim, name='suite-rest', daemon=True).start()


def leave(code: int) -> int:
    """End the app's process once its event loop is over: settings waiting to be written are
    written, output flushed, and then the process ends there, before Python and PySide take Qt,
    COM and Windows' text readers apart. That teardown hung Hanami 0.1.49 with a core busy, and
    crashed Dropshift 0.1.27 inside Windows' OCR module (2026-11-01). TerminateProcess, not
    os._exit: that runs the DLLs' own teardown, and crashed with Qt still alive."""
    app = QApplication.instance()
    if app is not None:
        app.processEvents()                 # QSettings write themselves on a posted event
    for stream in (sys.stdout, sys.stderr):
        try:
            stream and stream.flush()
        except (OSError, ValueError):
            pass
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.TerminateProcess(ctypes.c_void_p(kernel32.GetCurrentProcess()), code)
    return code


_WARM_AFTER = 3000      # ms after an app starts: what Qt sets up for the first window it draws, done unseen


def _warm_up() -> None:
    """Draw a hidden window of the suite's parts once, soon after the app starts: Qt reads its fonts,
    style sheets and glyphs the first time it draws them, which made each app's first window open
    about 0.15 s slower than the next. Not while a game is in front: once it has gone."""
    if quiet_now():
        QTimer.singleShot(_WARM_AFTER, _warm_up)
        return
    sample = QWidget()
    sample.setAttribute(Qt.WA_DontShowOnScreen)
    layout = QVBoxLayout(sample)
    title = QLabel('Aa')
    title.setFont(serif(TYPE['page']))
    layout.addWidget(title)
    for role in ('caption', 'body', 'strong'):
        line = QLabel('Aa 0123')
        line.setFont(text(role))
        layout.addWidget(line)
    layout.addWidget(QPushButton('Aa'))
    layout.addWidget(QLineEdit('Aa'))
    layout.addWidget(QCheckBox('Aa'))
    restyle(sample, card_style)
    sample.grab()
    sample.deleteLater()


# Qt moves its animations on every 16 ms, 60 times a second, whatever the monitor - on a faster one
# they step where they should glide. Its animation timer (QUnifiedTimer, which PySide doesn't wrap,
# so it is reached in Qt's own DLL) is set to tick at least once a frame on the fastest screen, and
# set again when screens come, go or change their rate. Should that fail, they stay at 60.

_FRAME_CALLS = ('?instance@QUnifiedTimer@@SAPEAV1@XZ', '?setTimingInterval@QUnifiedTimer@@QEAAXH@Z')


def frame_interval() -> int:
    """How often, in whole ms, an animation moves on: at least once a frame on the fastest screen."""
    rate = max((screen.refreshRate() for screen in QGuiApplication.screens()), default=60.0)
    return max(1, int(1000 / max(rate, 1.0)))


def _frame_rate() -> None:
    try:
        kernel = ctypes.windll.kernel32
        kernel.GetModuleHandleW.restype = ctypes.c_void_p
        kernel.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        handle = kernel.GetModuleHandleW('Qt6Core.dll')
        if not handle:
            return
        core = ctypes.WinDLL('Qt6Core.dll', handle=handle)
        timer, set_interval = (getattr(core, name) for name in _FRAME_CALLS)
    except (AttributeError, OSError):
        return
    timer.restype, timer.argtypes = ctypes.c_void_p, []
    set_interval.restype, set_interval.argtypes = None, [ctypes.c_void_p, ctypes.c_int]
    unified = timer()                       # this thread's: the windows' own
    if unified:
        set_interval(unified, frame_interval())


class _Throttling(ctypes.Structure):
    _fields_ = [('version', wintypes.ULONG), ('control', wintypes.ULONG), ('state', wintypes.ULONG)]


_PROCESS_POWER_THROTTLING, _IGNORE_TIMER_RESOLUTION = 4, 0x4


def _honour_timers() -> None:
    """Windows 11 stops honouring a process's timer resolution while none of its windows can be
    seen - an app sat in the tray - and its fast timers then tick every 15.6 ms: a pop-up's
    animations ran at 64 frames a second until Windows saw the pop-up. Opted out of that, they
    keep to the frame from the first. (Timers that fine run only while something animates.)"""
    try:
        kernel = ctypes.WinDLL('kernel32')
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        state = _Throttling(1, _IGNORE_TIMER_RESOLUTION, 0)     # the choice is the app's: always honoured
        kernel.SetProcessInformation(kernel.GetCurrentProcess(), _PROCESS_POWER_THROTTLING, ctypes.byref(state),
                                     ctypes.sizeof(state))
    except (AttributeError, OSError):
        pass


def _screen_added(screen) -> None:
    screen.refreshRateChanged.connect(lambda *_: _frame_rate())
    _frame_rate()


@dataclass(frozen=True)
class Colors:
    card: QColor
    border: QColor
    text: QColor
    dim: QColor
    chip: QColor
    selected: QColor
    selected_text: QColor
    shadow: QColor
    error: QColor
    edge: QColor        # ACCENT as an outline: deeper on white, where the pale pink would vanish
    tile: QColor        # a card or panel sitting on the window, faintly pink


def is_dark() -> bool:
    """Whether things are drawn dark: as Windows is, or inside mode_of() as that window is."""
    return _system_dark() if _mode_now is None else _mode_now


def _system_dark() -> bool:
    app = QGuiApplication.instance()
    return app is not None and app.styleHints().colorScheme() == Qt.ColorScheme.Dark


_mode_now: bool | None = None       # the mode of the window being drawn or styled (mode_of)


@contextmanager
def mode_of(widget):
    """Within it, is_dark(), and so colors() and the style sheets, are those of the widget's window: a
    frost(own_mode=True) pop-up is light or dark by what is behind it, whatever Windows is in.
    Paint such a window, and anything on it, inside this."""
    global _mode_now
    window = widget.window() if isinstance(widget, QWidget) else None
    dark = getattr(window, '_suite_dark', None) if window is not None else None
    before, _mode_now = _mode_now, _mode_now if dark is None else dark
    try:
        yield
    finally:
        _mode_now = before


def in_mode(paint):
    """A widget's paintEvent (or any method of its), run inside its own mode_of()."""
    @wraps(paint)
    def run(self, *args, **kwargs):
        with mode_of(self):
            return paint(self, *args, **kwargs)
    return run


_GO_DARK, _GO_LIGHT, _MODE_STAYS = 0.45, 0.55, 0.05   # how bright what is behind is, and the change that flips it back


def _mode_over(mean: float, system: bool, now: bool | None) -> bool:
    """Whether a pop-up over something this bright (0 to 1) is dark: Windows' own mode, unless what is
    behind is plainly the other; and no flicker between them where it is near the line."""
    line = _GO_LIGHT if system else _GO_DARK
    if now is not None:
        line += _MODE_STAYS if now else -_MODE_STAYS
    return mean < line


def _choose_mode(window: QWidget) -> None:
    """Turn an own_mode window light or dark by its latest shot of what is behind it."""
    tone = getattr(window, '_suite_tone', None)
    if not window.property(_OWN_MODE) or tone is None:
        return
    now = getattr(window, '_suite_dark', None)
    dark = _mode_over(tone[0], _system_dark(), now)
    window._suite_dark = dark
    if dark != (_system_dark() if now is None else now):
        _remode(window)


def _remode(window: QWidget) -> None:
    """An own_mode window went light or dark: its style sheets are made again, and it is told
    (mode_changed(), if it has one: for icons it had coloured)."""
    for widget in list(_restyled):
        try:
            if widget.window() is window:
                _restyle_now(widget)
        except RuntimeError:                                # gone
            _restyled.discard(widget)
    changed = getattr(window, 'mode_changed', None)
    if changed is not None:
        with mode_of(window):
            changed()
    window.update()
    for child in window.findChildren(QWidget):
        child.update()


def colors() -> Colors:
    """The suite's colours for the mode Windows is in - see-through where they sit on glass. Kept
    for each: a window being resized asks for them thousands of times a second. They are shared,
    so copy one (QColor(c.text)) before changing it."""
    key = (is_dark(), glass_on())
    kept = _colors_kept.get(key)
    if kept is None:
        kept = _colors_kept[key] = _colors(*key)
    return kept


_colors_kept: dict = {}


def _colors(dark: bool, glass: bool) -> Colors:
    if dark:
        solid = Colors(card=QColor('#202127'), border=QColor(255, 255, 255, 30), text=QColor('#ececf1'),
                       dim=QColor('#9a9aa6'), chip=QColor('#2c2d35'),
                       selected=QColor(ACCENT), selected_text=QColor(ON_ACCENT),
                       shadow=QColor(0, 0, 0, 120), error=QColor('#ff8a80'),
                       edge=QColor(ACCENT), tile=QColor('#2b2a31'))
        if glass:
            return replace(solid, card=QColor(24, 22, 28, 70), chip=QColor(255, 255, 255, 22),
                           tile=QColor(255, 255, 255, 16), border=QColor(255, 255, 255, 40),
                           dim=QColor('#a9a8b4'))
        return solid
    solid = Colors(card=QColor('#ffffff'), border=QColor(0, 0, 0, 28), text=QColor('#1d1d22'),
                   dim=QColor('#6e6e7a'), chip=QColor('#f1f2f6'),
                   selected=QColor(ACCENT), selected_text=QColor(ON_ACCENT),
                   shadow=QColor(20, 24, 40, 70), error=QColor('#c62828'),
                   edge=QColor('#ee9fb5'), tile=QColor('#fff6f8'))
    if glass:
        return replace(solid, card=QColor(255, 255, 255, 36), chip=QColor(255, 255, 255, 64),
                       tile=QColor(255, 250, 252, 44), border=QColor(0, 0, 0, 24), dim=QColor('#5f5f6b'))
    return solid


def veil() -> QColor:
    """A framed glass window's own tint over Windows' Acrylic: enough that text stays easy to read
    whatever is behind the window; none from CLEAR_FORMER_MOST up, where the window is Acrylic
    alone. (Drawing its own glass from the screen there, to go clearer still, made it trail a
    frame behind as it was dragged; the user wanted it completely smooth, 2026-11-27. Acrylic
    alone, with nothing over it, shows what is behind in full colour.)"""
    # after canvasui.dev's cards: a plainer, lighter tint, so more of the blur shows
    return walled(QColor(10, 10, 12, _clear_scaled(112)) if is_dark() else QColor(250, 250, 252, _clear_scaled(64)))


def _acrylic_like() -> QColor:
    """Windows' Acrylic over the screen softened, near enough: mostly its tint, a little of what is
    behind showing through."""
    # The normal veil is painted over this too. Respect the transparency setting
    # instead of covering the blurred scene with a second nearly opaque layer.
    alpha = max(50, _clear_scaled(120 if is_dark() else 105))
    return walled(QColor(44, 44, 44, alpha) if is_dark() else QColor(250, 250, 250, alpha))


WALL_SHARE = 0.5          # how far the glass's tint leans to the wallpaper's hue, at its own lightness
_wall: QColor | None = None
_wall_seen: tuple = ()
_wall_asked = 0                 # counts the wallpapers looked at: only the newest's colour is taken
_wall_reader = None


def walled(color: QColor) -> QColor:
    """A glass tint leaning faintly to the wallpaper's colour (2026-11-01, the user's wish), so the
    glass changes with the day's wallpaper; as it is when the wallpaper isn't known."""
    if _wall is None:
        return color
    hue, saturation, _, _ = _wall.getHslF()
    lightness = color.lightnessF()
    lightness = min(lightness, 0.94) if lightness > 0.5 else max(lightness, 0.10)
    leaning = QColor.fromHslF(max(hue, 0.0), min(saturation, 0.5), lightness)
    mixed = QColor(round(color.red() + (leaning.red() - color.red()) * WALL_SHARE),
                   round(color.green() + (leaning.green() - color.green()) * WALL_SHARE),
                   round(color.blue() + (leaning.blue() - color.blue()) * WALL_SHARE))
    mixed.setAlpha(color.alpha())
    return mixed


def _wallpaper() -> str:
    """The desktop picture's file: Wallpaper Engine's picture of its wallpaper, when it is running
    with one chosen (it draws the desktop itself, and Windows' own setting stays the default
    picture), else Windows' ('' for a plain colour). Its config keeps naming a wallpaper after it
    is closed, when Windows' picture shows again (2026-12-01)."""
    engine = _engine_wallpaper() if _engine_running() else ''
    return engine or _windows_wallpaper()


def _windows_wallpaper() -> str:
    """Windows' own desktop picture's file ('' for a plain colour): the one chosen, or - gone, or a
    slideshow's - the copy Windows keeps of the picture it shows."""
    buffer = ctypes.create_unicode_buffer(520)
    try:
        ctypes.windll.user32.SystemParametersInfoW(0x0073, len(buffer), buffer, 0)    # SPI_GETDESKWALLPAPER
    except (AttributeError, OSError):
        return ''
    path = buffer.value
    if path and not os.path.isfile(path):
        kept = os.path.join(os.environ.get('APPDATA', ''), 'Microsoft', 'Windows', 'Themes', 'TranscodedWallpaper')
        path = kept if os.path.isfile(kept) else ''
    return path


_ENGINE_EXES = ('wallpaper32.exe', 'wallpaper64.exe')


_engine_seen: tuple = (-1e9, False)    # (when, running) - looked at no more than every few seconds


def _engine_running() -> bool:
    """Whether Wallpaper Engine is running (drawing the desktop)."""
    global _engine_seen
    if time.monotonic() - _engine_seen[0] < 5:
        return _engine_seen[1]
    running = _engine_process()
    _engine_seen = (time.monotonic(), running)
    return running


def _engine_process() -> bool:
    class Entry(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('usage', wintypes.DWORD), ('pid', wintypes.DWORD),
                    ('heap', ctypes.c_void_p), ('module', wintypes.DWORD), ('threads', wintypes.DWORD),
                    ('parent', wintypes.DWORD), ('priority', ctypes.c_long), ('flags', wintypes.DWORD),
                    ('exe', ctypes.c_wchar * 260)]
    try:
        kernel = ctypes.WinDLL('kernel32')
        kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    except (AttributeError, OSError):
        return False
    snap = kernel.CreateToolhelp32Snapshot(0x2, 0)                  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return False
    entry = Entry()
    entry.size = ctypes.sizeof(Entry)
    found = False
    try:
        more = kernel.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            if entry.exe.lower() in _ENGINE_EXES:
                found = True
                break
            more = kernel.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snap)
    return found


_desk_picture: tuple = ((), None)     # (path, when written), the picture as read
_DESK_PICTURE_FOR = 10_000           # ms the picture is kept after drawing a part: the parts are kept instead
_desk_parts: dict = {}               # a part of the desktop asked for -> (how it was drawn, the image)


def desktop_under(screen, native: QRect) -> QImage | None:
    """What Windows' desktop shows in a part of the screen (in Windows' own pixels), drawn from its
    picture and how it is placed (fill, fit, stretch, centre, span or tile) - whatever windows are
    over it, the bar itself included. A window nothing ever goes behind (kept clear: the docked
    Dockline) takes its glass from this, so it shows the wallpaper as it is now, not as it was when
    the window came in (a tan smear of a wallpaper long gone, 2026-12-01). None when it can't be
    known: Wallpaper Engine draws the desktop, or not on Windows."""
    if QGuiApplication.platformName() != 'windows' or native.isEmpty() or _engine_running():
        return None
    global _desk_picture
    path = _windows_wallpaper()
    try:
        seen = (path, os.path.getmtime(path)) if path else ('', 0)
    except OSError:
        seen = (path, 0)
    style, tiled, ground = '10', '0', None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Control Panel\Desktop') as key:
            style = str(winreg.QueryValueEx(key, 'WallpaperStyle')[0]).strip() or '10'
            tiled = str(winreg.QueryValueEx(key, 'TileWallpaper')[0]).strip() or '0'
    except (OSError, ImportError):
        pass
    try:
        bgr = ctypes.windll.user32.GetSysColor(1)                   # COLOR_DESKTOP, round the picture
        ground = QColor(bgr & 0xFF, (bgr >> 8) & 0xFF, (bgr >> 16) & 0xFF)
    except (AttributeError, OSError):
        ground = QColor(0, 0, 0)
    screens = tuple((_native(s, s.geometry()).getRect()) for s in QGuiApplication.screens())
    how = (seen, style, tiled, ground.rgb(), screens, screen.devicePixelRatio())
    key = native.getRect()
    kept = _desk_parts.get(key)
    if kept is not None and kept[0] == how:
        return kept[1]
    monitors = [QRect(*r) for r in screens]
    if _desk_picture[0] != seen:
        picture = None
        if path:
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            _read_small(reader, style, tiled, monitors)
            picture = reader.read()
            if picture.isNull():
                return None
        _desk_picture = (seen, picture)
        QTimer.singleShot(_DESK_PICTURE_FOR, _forget_desk_picture)
    part = _draw_desktop(_desk_picture[1], style, tiled, ground, monitors, native)
    part.setDevicePixelRatio(screen.devicePixelRatio())
    if len(_desk_parts) > 8:
        _desk_parts.clear()
    _desk_parts[key] = (how, part)
    return part


def _forget_desk_picture() -> None:
    """The whole picture, read, is let go once the bars have drawn their parts of it: kept, a photo
    wallpaper held 100 MB and more for nothing (Dockline 0.5.60, 2026-12-01)."""
    global _desk_picture
    _desk_picture = ((), None)


def _read_small(reader: QImageReader, style: str, tiled: str, monitors: list) -> None:
    """Read the picture no bigger than the screens show it (fill, fit, stretch, span): a 6K photo
    on 1440p screens is drawn at a quarter of its pixels anyway, and its glass is blurred."""
    size = reader.size()
    if tiled == '1' or style == '0' or not size.isValid() or not monitors \
            or reader.transformation() != QImageIOHandler.TransformationNone:
        return
    areas = list(monitors)
    if style == '22':
        whole = QRect(monitors[0])
        for m in monitors:
            whole = whole.united(m)
        areas = [whole]
    scale = max(max(a.width() / size.width(), a.height() / size.height()) for a in areas)
    if scale < 1.0:
        reader.setScaledSize(QSize(max(1, math.ceil(size.width() * scale)), max(1, math.ceil(size.height() * scale))))


def _draw_desktop(picture: QImage | None, style: str, tiled: str, ground: QColor, monitors: list,
                  native: QRect) -> QImage:
    """A part of the desktop (native, in Windows' pixels) as Windows draws its picture over the
    screens (monitors): WallpaperStyle 10 fill, 6 fit, 2 stretch, 0 centre, 22 span, or tiled from
    the main screen's corner; ground round it."""
    monitor = next((m for m in monitors if m.contains(native.center())), None) \
        or next((m for m in monitors if m.intersects(native)), native)
    part = QImage(native.size(), QImage.Format_RGB32)
    part.fill(ground)
    if picture is not None and not picture.isNull():
        painter = QPainter(part)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.translate(-native.x(), -native.y())
        size = QSizeF(picture.size())
        if tiled == '1':
            corner = QPoint(0, 0)                                   # tiles from the main screen's corner
            span = monitor.united(native)
            w, h = picture.width(), picture.height()
            x0 = corner.x() + math.floor((span.left() - corner.x()) / w) * w
            y0 = corner.y() + math.floor((span.top() - corner.y()) / h) * h
            for y in range(y0, span.bottom() + 1, h):
                for x in range(x0, span.right() + 1, w):
                    painter.drawImage(QPoint(x, y), picture)
        else:
            area = QRectF(monitor)
            if style == '22':                                       # span: across all the screens
                for m in monitors:
                    area = area.united(QRectF(m))
            if style == '2':                                        # stretch
                target = area
            elif style == '0':                                      # centre, at its own size
                target = QRectF(QPointF(0, 0), size)
            else:
                grow = min if style == '6' else max                 # fit: all of it shows; fill, span: no gaps
                scale = grow(area.width() / size.width(), area.height() / size.height())
                target = QRectF(QPointF(0, 0), size * scale)
            target.moveCenter(area.center())
            painter.setClipRect(QRectF(monitor) if style != '22' else area)
            painter.drawImage(target, picture)
        painter.end()
    return part


def _refresh_kept_clear() -> None:
    """The wallpaper changed: windows that keep what they saw behind them (kept clear) look again."""
    for window in QApplication.topLevelWidgets():
        if window.property(_KEPT_CLEAR) and window.isVisible() and _screen_glass(window):
            _capture_later(window, True)


def _engine_wallpaper() -> str:
    """The preview picture of the wallpaper Wallpaper Engine shows on the first screen, from its
    config.json in Steam's folder; '' without it."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
            steam = winreg.QueryValueEx(key, 'SteamPath')[0]
        with open(os.path.join(steam, 'steamapps', 'common', 'wallpaper_engine', 'config.json'),
                  encoding='utf-8') as file:
            config = json.load(file)
    except (OSError, ValueError):
        return ''
    for user in config.values() if isinstance(config, dict) else ():
        general = user.get('general') if isinstance(user, dict) else None
        chosen = ((general or {}).get('wallpaperconfig') or {}).get('selectedwallpapers') or {}
        for monitor in sorted(chosen):
            folder = os.path.dirname(str((chosen[monitor] or {}).get('file', '')))
            for name in ('preview.jpg', 'preview.png', 'preview.gif'):
                if folder and os.path.isfile(os.path.join(folder, name)):
                    return os.path.join(folder, name)
    return ''


def _look_at_wall() -> None:
    """Take the wallpaper's colour again if its picture changed: every minute, never while a game
    is in front, and only on real screens. A change repaints the glass."""
    global _wall_seen, _wall_asked, _wall_reader
    if QGuiApplication.platformName() != 'windows' or os.environ.get('SUITE_WALL') == '0' or quiet_now():
        return
    path = _wallpaper()
    try:
        seen = (path, os.path.getmtime(path)) if path else ('', 0)
    except OSError:
        seen = (path, 0)
    if seen == _wall_seen:
        return
    first = not _wall_seen
    _wall_seen = seen
    if not first:
        _refresh_kept_clear()
    _wall_asked += 1
    if not path:
        bgr = ctypes.windll.user32.GetSysColor(1)        # COLOR_DESKTOP, a plain colour
        _set_wall(_wall_asked, QColor(bgr & 0xFF, (bgr >> 8) & 0xFF, (bgr >> 16) & 0xFF))
        return
    # Read on a thread of its own: decoding a big photo on the windows' thread was a stutter.
    if _wall_reader is None:
        _wall_reader = _WallReader()
    threading.Thread(target=_wall_reader.read, args=(_wall_asked, path), name='suite-wall', daemon=True).start()


def _wall_colour(path: str) -> QColor | None:
    """A picture's average colour, or None if it can't be read. Off the windows' thread: images only.
    Read small - a JPEG is then decoded small too; other formats are read whole, then shrunk."""
    reader = QImageReader(path)
    reader.setScaledSize(QSize(64, 64))
    picture = reader.read()
    if picture.isNull():
        return None
    return QColor(picture.scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).pixel(0, 0))


class _WallReader(QObject):
    """Hands a wallpaper's colour from the thread that read it to the windows' thread."""

    _done = Signal(int, object)

    def __init__(self):
        super().__init__()
        self._done.connect(_set_wall)

    def read(self, asked: int, path: str) -> None:
        try:
            colour = _wall_colour(path)
        except Exception:  # noqa: BLE001 - no colour, then
            colour = None
        try:
            self._done.emit(asked, colour)
        except RuntimeError:            # the app is closing
            pass


def _set_wall(asked: int, color: QColor | None) -> None:
    global _wall
    if asked != _wall_asked:
        return                          # a newer wallpaper's answer is on its way, or in already
    if color != _wall:
        _wall = color
        _suite_changed()


def css(color: QColor) -> str:
    """A colour as a style sheet takes it, keeping its see-through part."""
    return color.name(QColor.HexArgb) if color.alpha() < 255 else color.name()


def ink() -> str:
    """The pink as text, a line or an icon on the window: pale on dark, deep rose on white."""
    return ACCENT if is_dark() else ROSE


def font(point_size: float, weight: QFont.Weight = QFont.Normal) -> QFont:
    f = QFont('Segoe UI Variable Text')
    if not f.exactMatch():
        f = QFont('Segoe UI')
    f.setPointSizeF(point_size)
    f.setWeight(weight)
    _figures(f)
    return f


def _figures(f: QFont) -> None:
    """Every figure one width (OpenType tnum): a speed, a count or a code changing doesn't jitter.
    Segoe UI Variable's 1 is narrower than its other figures otherwise."""
    try:
        f.setFeature(QFont.Tag('tnum'), 1)
    except (AttributeError, TypeError):
        pass                    # a Qt before 6.7


SERIF_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'GeistSerif-Regular.ttf')
_serif: list[str] = []          # the family's name, once loaded ('' if the file is missing)




def _figure(text: str) -> float:
    found = re.search(r'-?\d+(?:\.\d+)?', text)
    return float(found.group()) if found else 0.0


class Rolling:
    """Figures that roll to a new value, like an odometer's digits (after Bencho's Rolling counter,
    2026-11-02): each character that changes slides out as its new one slides in - up when the
    value rises, down when it falls - and those that stay the same stay still. For a widget that
    paints its own text: set() the new text, paint() it right-aligned in a rectangle. Figures are
    one width (tnum), so the characters keep their places. Without animations, it simply changes."""

    def __init__(self, widget: QWidget, text: str = ''):
        self.widget, self.text, self.old = widget, text, text
        self.t, self.up = 1.0, True
        self._roll: QVariantAnimation | None = None

    def set(self, text: str) -> None:
        if text == self.text:
            return
        self.old, self.text = self.text, text
        self.up = _figure(text) >= _figure(self.old)
        stop_animation(self._roll)
        if not motion_on() or not self.widget.isVisible() or not self.old:
            self.t = 1.0
            self.widget.update()
            return
        roll = self._roll = QVariantAnimation(self.widget)
        roll.setDuration(STEADY)
        roll.setEasingCurve(QEasingCurve.OutCubic)
        roll.setStartValue(0.0)
        roll.setEndValue(1.0)
        roll.valueChanged.connect(lambda v: (setattr(self, 't', float(v)), self.widget.update()))
        self.t = 0.0
        animate(roll)

    def paint(self, painter: QPainter, rect: QRectF) -> None:
        """The text right-aligned in rect, centred in its height, mid-roll if it is rolling."""
        m = QFontMetricsF(painter.font())
        rolling = self.t < 1.0 and self.old != self.text
        n = max(len(self.old), len(self.text)) if rolling else len(self.text)
        new, old = self.text.rjust(n), (self.old.rjust(n) if rolling else self.text.rjust(n))
        travel = max(rect.height(), m.height())      # a whole line: out of sight at either end
        away = -1 if self.up else 1                 # rising: the old one goes up, the new comes from below
        painter.save()
        painter.setClipRect(rect, Qt.IntersectClip)
        x = rect.right()
        for a, b in zip(reversed(old), reversed(new)):
            width = max(m.horizontalAdvance(a), m.horizontalAdvance(b))
            x -= width
            slot = QRectF(x, rect.top(), width, rect.height())
            if a == b or not rolling:
                painter.drawText(slot, Qt.AlignRight | Qt.AlignVCenter, b)
                continue
            for char, shift, alpha in ((a, away * travel * self.t, 1 - self.t),
                                       (b, -away * travel * (1 - self.t), self.t)):
                if char.strip():
                    painter.setOpacity(alpha)
                    painter.drawText(slot.translated(0, shift), Qt.AlignRight | Qt.AlignVCenter, char)
            painter.setOpacity(1.0)
        painter.restore()


class Label(QLabel):
    """A label whose box is its ink (CSS's text-box-trim, 2026-11-02): from the top of its first
    line's letters - capitals, or the x-height of a line with none - to the bottom of its last
    line's. A font's box holds 3-8 px of nothing above and below them, so a gap set in a layout
    showed as anything from 12 to 20; with this it is the gap the eye sees, and spacing can be
    even (the user: "split all empty space evenly").

    Rich text (links, bold) is laid out and drawn by QLabel as ever - its links still answer - and
    cropped through negative contents margins (_fit_rich). Pictures are drawn whole."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._rich_margins = (0, 0)
        self._fit_rich()

    def _rich(self) -> bool:
        text = self.text()
        return self.textFormat() == Qt.RichText or (self.textFormat() == Qt.AutoText and '<' in text and '>' in text)

    def _ink(self, text: str, width: int | None) -> tuple[int, int]:
        """The room above the first line's letters and under the last line's, in this font, less a
        pixel each: at 125% or 150% the letters are drawn on the screen's own pixels and stand up to
        a pixel taller than measured, which cut the tops off "for" and "itself" on the user's laptop."""
        m = QFontMetricsF(self.font(), self)
        paragraphs = [p for p in text.replace('\u2028', '\n').replace('\u2029', '\n').split('\n')] or ['']
        lines = [paragraphs[0], paragraphs[-1]]
        if self.wordWrap() and width:
            wrapped = []
            # one paragraph (most labels) is wrapped once, not once for its first line and again
            # for its last: a resizing window asks every wrapped label at each new width
            for paragraph in ((paragraphs[0],) if len(paragraphs) == 1 else (paragraphs[0], paragraphs[-1])):
                layout = QTextLayout(paragraph, self.font())
                layout.beginLayout()
                parts = []
                while True:
                    line = layout.createLine()
                    if not line.isValid():
                        break
                    line.setLineWidth(width)
                    parts.append(paragraph[line.textStart():line.textStart() + line.textLength()])
                layout.endLayout()
                wrapped.append(parts or [''])
            lines = [wrapped[0][0], wrapped[-1][-1]]
        first = m.tightBoundingRect(lines[0].strip() or 'x')
        last = m.tightBoundingRect(lines[-1].strip() or 'x')
        return (max(0, math.floor(m.ascent() + first.top()) - 1),
                max(0, math.floor(m.descent() - last.bottom()) - 1))

    def _fit_rich(self) -> None:
        """Rich text's crop, as negative contents margins (QLabel lays it out within them)."""
        if not self._rich() or not self.text():
            margins = (0, 0)
        else:
            from PySide6.QtGui import QTextDocument
            document = QTextDocument()
            document.setHtml(self.text())
            width = self.width() if self.wordWrap() and self.width() > 1 else None
            margins = self._ink(document.toPlainText(), width)
        if margins != self._rich_margins:
            m = self.contentsMargins()
            old_top, old_bottom = self._rich_margins
            self._rich_margins = margins
            self.setContentsMargins(m.left(), m.top() + old_top - margins[0], m.right(),
                                    m.bottom() + old_bottom - margins[1])

    def setText(self, text: str) -> None:
        super().setText(text)
        self._fit_rich()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.wordWrap() and event.size().width() != event.oldSize().width():
            self._fit_rich()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.FontChange:
            self._fit_rich()

    def _trims(self, width: int | None = None) -> tuple[int, int]:
        text = self.text()
        if not text or self._rich() or not self.pixmap().isNull():
            return 0, 0
        key = (text, self.font().key(), width if self.wordWrap() else None, self.devicePixelRatioF())
        kept = self.__dict__.setdefault('_trims_kept', {})      # a layout asks a few widths in turn
        found = kept.get(key)
        if found is None:
            if len(kept) > 48:
                kept.clear()
            found = kept[key] = self._ink(text, width)
        return found

    def _one_line(self) -> bool:
        text = self.text()
        if '\n' in text or '\u2028' in text or '\u2029' in text:
            return False
        if not self.wordWrap():
            return True
        m = QFontMetricsF(self.font(), self)
        return m.horizontalAdvance(text) <= max(1, self.contentsRect().width())

    def _width(self) -> int | None:
        return self.contentsRect().width() if self.wordWrap() and self.width() > 1 else None

    def sizeHint(self):
        size = super().sizeHint()
        top, bottom = self._trims(self._width())
        return QSize(size.width(), size.height() - top - bottom)

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        top, bottom = self._trims(self._width())
        return QSize(size.width(), max(0, size.height() - top - bottom))

    def heightForWidth(self, width: int) -> int:
        height = super().heightForWidth(width)
        if height < 0:
            return height
        m = self.contentsMargins()
        top, bottom = self._trims(width - m.left() - m.right())
        return height - top - bottom

    def _down(self) -> int:
        """How far under the top of its room the line's ink starts, as painted."""
        top, bottom = self._trims(self._width())
        room = self.contentsRect()
        ink = self.heightForWidth(self.width()) if self.wordWrap() else self.sizeHint().height()
        m = self.contentsMargins()
        spare = room.height() - (ink - m.top() - m.bottom())     # a cell taller than its words
        if spare > 0 and self.alignment() & Qt.AlignVCenter and self._one_line():
            # one line in a taller cell (by an icon, a switch, a box): its letters centred, top to
            # baseline, not its ink - a g or a y lifted the line (baseline())
            metrics = QFontMetricsF(self.font(), self)
            line = self.text()
            base = baseline(metrics, line, room.top(), room.height())
            ink_h = metrics.ascent() + metrics.descent() - top - bottom      # its ink as drawn
            return min(max(0, math.floor(room.height() - ink_h)), max(0, round(base - metrics.ascent()) + top - room.top()))
        return spare // 2 if self.alignment() & Qt.AlignVCenter else spare if self.alignment() & Qt.AlignBottom else 0

    def _down_kept(self) -> int:
        """_down for painting, measured once for each text, font and size. Measuring a label whose
        text can be selected makes Qt ask for another paint, so measuring in every paint repainted
        it without end, at most of a processor core (Grabbit's settings, 2026-12-23)."""
        room = self.contentsRect()
        key = (self.text(), self.font().key(), self.devicePixelRatioF(), room.getRect(), self.width(),
               int(self.alignment()), self.wordWrap())
        if self.__dict__.get('_down_key') != key:
            self._down_at, self._down_key = self._down(), key
        return self._down_at

    def centring_height(self) -> int:
        """The least height in which a one-line label's letters can be centred (baseline()) with
        its descenders still inside: as far below the letters as they hang under the baseline."""
        metrics = QFontMetricsF(self.font(), self)
        line = self.text()
        depth = max(0.0, metrics.descent() - self._trims(self._width())[1])
        m = self.contentsMargins()
        return math.ceil(rise(metrics, line) + 2 * depth) + m.top() + m.bottom()

    def letters(self) -> tuple[float, float]:
        """Where a one-line label's letters are drawn, top and baseline (in its own coordinates)."""
        metrics = QFontMetricsF(self.font(), self)
        line = self.text()
        if self._rich() or not (self._trims(self._width())[0] or self._trims(self._width())[1]):
            room = self.contentsRect()
            base = baseline(metrics, line, room.top(), room.height()) if self.alignment() & Qt.AlignVCenter \
                else room.top() + metrics.ascent()
            return base - rise(metrics, line), base
        top = self._trims(self._width())[0]
        base = self.contentsRect().top() + self._down() - top + metrics.ascent()
        return base - rise(metrics, line), base

    def _painted_kept(self) -> tuple:
        """Where its lines are painted and with which flags (None: by QLabel), found once for each
        text, font and size: a paint asks for as little as it can, as the flower under a window's
        words has each painted ten times a second."""
        key = (self.text(), self.font(), self.contentsRect(), self.width(), self.alignment(), self.wordWrap(),
               self.textFormat(), self.devicePixelRatioF())
        if self.__dict__.get('_painted_key') != key:
            top, bottom = self._trims(self._width())
            if not (top or bottom):
                self._painted_at = None, 0
            else:
                flags = int(self.alignment() & ~Qt.AlignVertical_Mask) | int(Qt.AlignTop)
                if self.wordWrap():
                    flags |= int(Qt.TextWordWrap)
                self._painted_at = self.contentsRect().adjusted(0, self._down_kept() - top, 0, bottom), flags
            self._painted_key = key
        return self._painted_at

    def paintEvent(self, event):
        room, flags = self._painted_kept()
        if room is None:
            return super().paintEvent(event)
        painter = QPainter(self)
        if self.isEnabled():            # what drawItemText comes to: the painter has the label's own font and colour
            draw_text(painter, QRectF(room), flags, self.text())
        else:
            self.style().drawItemText(painter, room, flags, self.palette(), False, self.text(), self.foregroundRole())
        painter.end()


class Pages(QStackedWidget):
    """A stack of pages whose height for a width is the page in sight's. A QStackedWidget asks
    every page, hidden or not, and Qt asks the stack's layout itself, past any override of the
    stack's, so each page is given one of its own: hidden, it has none. Before, a window being
    resized laid out the words of every page frame after frame - 200 labels a frame on Hanami's
    eight settings pages, near half of each frame (2026-11-02, the user: resizing was "very
    laggy")."""

    def __init__(self, *args):
        super().__init__(*args)
        self.currentChanged.connect(lambda _: self.updateGeometry())

    def addWidget(self, widget: QWidget) -> int:
        _in_sight_only(self, widget)
        return super().addWidget(widget)

    def insertWidget(self, index: int, widget: QWidget) -> int:
        _in_sight_only(self, widget)
        return super().insertWidget(index, widget)


def _in_sight_only(stack: QStackedWidget, page: QWidget) -> None:
    """A page of a stack answers for its height only while it is the one in sight (-1 otherwise,
    which the stack's layout passes over). Set on the page itself: Qt calls it from C++."""
    stack_ref, page_ref, own = weakref.ref(stack), weakref.ref(page), type(page).heightForWidth

    def height_for_width(width: int) -> int:
        s, p = stack_ref(), page_ref()
        if p is None or (s is not None and s.currentWidget() is not p):
            return -1
        return own(p, width)
    page.heightForWidth = height_for_width


def text(role: str, weight: QFont.Weight = QFont.Normal) -> QFont:
    """A font from the suite's scale: TYPE's role, in Geist Serif for title and page. A heading
    is semibold unless asked otherwise."""
    if role in ('title', 'page'):
        return serif(TYPE[role])
    if role == 'heading' and weight == QFont.Normal:
        weight = QFont.DemiBold
    return font(TYPE[role], weight)


def serif(point_size: float) -> QFont:
    """Vercel's Geist Serif (SIL Open Font License, beside this file), for headings.

    It has one weight, so a heading in it stands out by size alone. Without the file it is
    font()'s Segoe UI at the weight a heading had."""
    if not _serif:
        loaded = QFontDatabase.addApplicationFont(SERIF_FILE) if os.path.isfile(SERIF_FILE) else -1
        families = QFontDatabase.applicationFontFamilies(loaded) if loaded >= 0 else []
        _serif.append(families[0] if families else '')
    if not _serif[0]:
        return font(point_size, QFont.DemiBold)
    f = QFont(_serif[0])
    f.setPointSizeF(point_size)
    f.setWeight(QFont.Normal)
    _figures(f)
    return f


def paint_shadow(painter, rect, radius: float, depth: int, color: QColor) -> None:
    """A soft shadow, as rings of fading rounded rectangles around rect - drawn once into a picture
    and kept (_SHADOWS), as the same shadow is asked for every frame: the edge panel's app buttons
    drew their six rings each, every frame of its slide, a quarter of its windows' thread's time on
    a laptop (2026-12-20). Drawn as before where a picture can't stand in for it exactly: a
    turned or sheared painter, or one drawing faint (the rings' overlaps add up otherwise)."""
    t = painter.deviceTransform()
    scale = t.m11()
    if t.type().value > QTransform.TransformationType.TxScale.value or scale <= 0 or abs(t.m22() - scale) > 1e-6 or painter.opacity() < 1.0 or depth <= 0:
        _draw_shadow(painter, rect, radius, depth, color)
        return
    box = t.mapRect(QRectF(rect))                   # in the device's pixels
    left, top = math.floor(box.x()), math.floor(box.y())
    fx, fy = round((box.x() - left) * 16) / 16, round((box.y() - top) * 16) / 16
    pad = math.ceil((depth + 3) * scale)            # the rings reach depth out, and 2 lower
    smooth = painter.testRenderHint(QPainter.Antialiasing)
    key = (round(box.width() * 16), round(box.height() * 16), round(radius * 64), depth, round(scale * 1000),
           color.rgba(), fx, fy, smooth)
    picture = _SHADOWS.pop(key, None)
    if picture is None:
        picture = QPixmap(math.ceil(box.width() + fx) + 2 * pad + 1, math.ceil(box.height() + fy) + 2 * pad + 1)
        picture.fill(Qt.transparent)
        p = QPainter(picture)
        p.setRenderHint(QPainter.Antialiasing, smooth)
        p.scale(scale, scale)
        _draw_shadow(p, QRectF((pad + fx) / scale, (pad + fy) / scale, box.width() / scale, box.height() / scale),
                     radius, depth, color)
        p.end()
        picture.setDevicePixelRatio(scale)
        global _shadow_bytes
        _shadow_bytes += picture.width() * picture.height() * 4
        while _SHADOWS and _shadow_bytes > _SHADOWS_MOST:
            _, old = _SHADOWS.popitem(last=False)
            _shadow_bytes -= old.width() * old.height() * 4
    _SHADOWS[key] = picture                         # the newest last: the oldest go first
    inverse, _ = t.inverted()
    painter.drawPixmap(inverse.map(QPointF(left - pad, top - pad)), picture)


_SHADOWS: 'collections.OrderedDict[tuple, QPixmap]' = collections.OrderedDict()
_SHADOWS_MOST = 4 << 20        # bytes of kept shadows; past this the longest unused go
_shadow_bytes = 0


def forget_shadows() -> None:
    """Let go of the kept shadow pictures (they are drawn again as asked for)."""
    global _shadow_bytes
    _SHADOWS.clear()
    _shadow_bytes = 0


def _draw_shadow(painter, rect, radius: float, depth: int, color: QColor) -> None:
    painter.save()
    painter.setPen(Qt.NoPen)
    for i in range(depth, 0, -1):
        shade = QColor(color)
        shade.setAlphaF(color.alphaF() * (1 - i / depth) ** 2 / depth * 2.2)
        painter.setBrush(shade)
        grown = QRectF(rect).adjusted(-i, -i + 2, i, i + 2)
        painter.drawRoundedRect(grown, radius + i, radius + i)
    painter.restore()


def paint_glass(painter, rect, radius: float = GLASS_RADIUS, fill: QColor | None = None) -> None:
    """A frameless window's pane of glass, made from the screen behind it (see "glass from the
    screen"). Should that fail, a veil (fill, else the card colour) over Windows' blur, light
    along its top edge and a bright rim."""
    window = painter.device()
    lens = _lens_for(window) if isinstance(window, QWidget) and _screen_glass(window) else None
    if lens is not None:
        _paint_frosted(painter, rect, radius, window, lens)
        return
    dark = is_dark()
    r = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.fillPath(path, fill if fill is not None else colors().card)
    sheen = QLinearGradient(r.topLeft(), r.bottomLeft())
    sheen.setColorAt(0.0, QColor(255, 255, 255, 30 if dark else 110))
    sheen.setColorAt(min(0.5, 36 / max(r.height(), 1)), QColor(255, 255, 255, 0))
    painter.fillPath(path, sheen)
    rim = QLinearGradient(r.topLeft(), r.bottomLeft())
    rim.setColorAt(0.0, QColor(255, 255, 255, 80 if dark else 230))
    rim.setColorAt(1.0, QColor(255, 255, 255, 18 if dark else 90))
    painter.setPen(QPen(QBrush(rim), 1))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(path)
    painter.restore()


def primary_ink() -> str:
    """Foreground for icons and labels on the primary button fill."""
    return '#701836'


def card_style() -> str:
    """Stylesheet for the inputs and buttons that sit on a card: with soft fills and a distinct primary action. Set it with
    restyle(), so it follows light or dark."""
    c = colors()
    text, dim, chip, border = c.text.name(), c.dim.name(), css(c.chip), css(c.border)
    edge = c.edge.name()
    dark = is_dark()
    face = '#413943' if dark else '#f1edf1'
    hover = '#55434f' if dark else '#f9dfe8'
    down = '#64364d' if dark else '#f6c9d8'
    keyed = keyed_face()
    action, label = ACCENT, primary_ink()
    action_hover = '#ffe5eb'
    action_down = '#f7b1c6'
    controls = f"""
        QLineEdit {{
            color: {text}; placeholder-text-color: {dim}; background: {chip}; border: 1px solid {border};
            border-radius: 8px; padding: 7px 10px; selection-background-color: {ACCENT};
            selection-color: {ON_ACCENT};
        }}
        QLineEdit:focus {{ border: 1px solid {edge}; }}
        QPushButton {{
            color: {text}; background: {face}; border: 1px solid transparent;
            border-radius: 14px; padding: 6px 16px;
        }}
        QPushButton:hover {{ background: {hover}; }}
        QPushButton:pressed {{ background: {down}; }}
        QPushButton[role="primary"] {{
            background: {action}; color: {label}; font-weight: 600;
        }}
        QPushButton[role="primary"]:hover {{ background: {action_hover}; }}
        QPushButton[role="primary"]:pressed {{ background: {action_down}; }}
        QPushButton:checked {{ color: #701836; background: {ACCENT}; font-weight: 600; }}
        QPushButton:disabled, QPushButton[role="primary"]:disabled {{
            background: {chip}; color: {dim}; border-color: {border};
        }}
        QToolButton {{ color: {dim}; background: transparent; border: 1px solid transparent;
                       border-radius: 10px; padding: 0px 8px 2px 8px; }}
        QToolButton:hover {{ color: {text}; background: {hover}; }}
        QToolButton:pressed {{ background: {down}; }}
        QPushButton[keyed="true"], QToolButton[keyed="true"] {{ background: {keyed}; }}
        QPushButton[keyed="true"]:checked {{ background: {KEYED_ACCENT}; }}
        QPushButton[role="primary"][keyed="true"] {{ background: {action_down}; }}
        QRadioButton[keyed="true"] {{ background: {keyed}; border-radius: 6px; }}
    """
    return f"""
        QLabel {{ color: {text}; background: transparent; }}
        QLabel[role="dim"] {{ color: {dim}; }}
        QLabel[role="error"] {{ color: {c.error.name()}; }}
        {controls}
        QProgressBar {{ background: {chip}; border: none; border-radius: 3px; max-height: 6px; }}
        QProgressBar::chunk {{ background: {edge}; border-radius: 3px; }}
        QToolButton::menu-indicator {{ image: none; width: 0; }}
        QCheckBox {{ color: {text}; background: transparent; spacing: 8px; }}
        QListView {{ background: transparent; border: none; outline: none; }}
        QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {border}; border-radius: 3px; min-height: 24px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    """


def panel_fill() -> QColor:
    """The solid ground panel_css puts under what is read, as one colour: for panes that run edge
    to edge (a vault's sidebar and list) rather than floating as a rounded panel."""
    if not glass_on():
        return QColor(colors().tile)
    return QColor(16, 15, 20, _panel_alpha(175)) if is_dark() else QColor(255, 255, 255, _panel_alpha(190))


PANEL_CLEAREST = 0.4      # a panel's tint at 100% transparency, as a share of its own


def _panel_alpha(alpha: int) -> int:
    """A panel's tint: as it has always been up to CLEAR_FORMER_MOST, then thinner, to
    PANEL_CLEAREST of it at 100% - enough still that what is read on it stays readable over
    Acrylic. Past 50%, the panels are what grows clearer on a framed window (Acrylic itself can't)."""
    return round(alpha * (1 - _beyond() * (1 - PANEL_CLEAREST)))


def panel_css(selector: str, radius: int = 12) -> str:
    """Style sheet for a panel sitting on a window (an app's card, a box of settings): on glass,
    canvasui.dev's cards - a plain, mostly solid tint, a hairline and rounder corners - so what is
    read sits on solid ground (2026-11-02, the user: "a huge problem is readability")."""
    c = colors()
    if glass_on():
        fill, line = (QColor(16, 15, 20, _panel_alpha(175)), QColor(255, 255, 255, 26)) if is_dark() else \
            (QColor(255, 255, 255, _panel_alpha(190)), QColor(0, 0, 0, 20))
        return (f'{selector} {{ background: {css(fill)}; border: 1px solid {css(line)}; '
                f'border-radius: {radius + 6}px; }}')
    return (f'{selector} {{ background: {css(c.tile)}; border: 1px solid {css(c.border)}; '
            f'border-radius: {radius}px; }}')


# --------------------------------------------------------------------------- glass

_glass: bool | None = None
_TICK = '_suite_tick'          # a check box's step through its animation, 0 to 1
_FROSTED = '_suite_frosted'
_OWN_WORDS = '_suite_own_words'      # frost(own_words=True): words(), not the tint, keep it readable
_OWN_MODE = '_suite_own_mode'        # frost(own_mode=True): light or dark by what is behind it
_KEPT_CLEAR = '_suite_kept_clear'    # frost(kept_clear=True): no window ever goes behind it


def glass_on() -> bool:
    """Whether the suite's windows are glass here: Windows 11 22H2 or later, with transparency
    effects on, in a real window (not offscreen, as tests are). SUITE_GLASS=0 turns it off."""
    global _glass
    if _glass is None:
        _glass = _glass_possible()
    return _glass


def _glass_possible() -> bool:
    if sys.platform != 'win32' or os.environ.get('SUITE_GLASS') == '0':
        return False
    if os.environ.get('QT_QPA_PLATFORM', 'windows').split(':')[0] not in ('', 'windows'):
        return False
    if sys.getwindowsversion().build < 22621:           # DWM's system backdrops came with 22H2
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
            return bool(winreg.QueryValueEx(key, 'EnableTransparency')[0])
    except OSError:
        return True


# --------------------------------------------------------------------------- the suite's choices

LOOKS = {'frosted': 'Frosted'}
MODES = {'system': 'Follow Windows', 'light': 'Light', 'dark': 'Dark'}
_LOOK_KEY = r'Software\blossqt\Suite'
_motion: bool | None = None
_mode: str | None = None
_app_mode = 'system'


def look() -> str:
    """The suite's glass: always 'frosted' (Liquid glass was removed on 2026-11-20)."""
    return 'frosted'


def _suite_value(name: str):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _LOOK_KEY) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _set_suite_value(name: str, kind: int, value) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _LOOK_KEY) as key:
        winreg.SetValueEx(key, name, 0, kind, value)


CLEAR_DEFAULT = 100         # the glass's transparency: fixed at the clearest since 2026-12-04
CLEAR_AS_ALWAYS = 25        # where its tint is as it was before it could be chosen (the scale's reference)
CLEAR_FORMER_MOST = 50      # the clearest it could be chosen until 2026-11-26 (then shown as 100%)
_CLEAR_NAME = 'GlassTransparency'     # 0 to 100, on this scale: what the slider chose, while there was one
_CLEAR_FORMER_NAME = 'GlassClear'     # twice it, up to 100: the scale before, still read by older copies
_clear_value: int | None = None


def glass_clear() -> int:
    """How see-through the frosted glass is, 0 to 100: always CLEAR_DEFAULT, the clearest (the user
    took the Transparency slider out on 2026-12-04 and asked for 100% throughout). On its scale, 25
    is the tint as it always was; 50 none of its own (once the clearest it went, shown as 100%:
    the user found that "about 60%" see-through, 2026-11-26); past that, thinner still - the
    readable tint, the panels and a framed window's frosting too - to 100."""
    global _clear_value
    if _clear_value is None:
        _clear_value = _read_clear()
        _settle_saved()
    return _clear_value


def _read_clear() -> int:
    value = os.environ.get('SUITE_GLASS_CLEAR')            # screenshots, and tests of the scale
    try:
        return max(0, min(100, int(value))) if value is not None else CLEAR_DEFAULT
    except ValueError:
        return CLEAR_DEFAULT


def _settle_saved() -> None:
    """A transparency the slider once saved becomes the fixed one, so that a copy of an app from
    before (which still reads it) shows the same glass as the rest: GlassClear at its most."""
    try:
        import winreg
        if _suite_value(_CLEAR_NAME) not in (None, CLEAR_DEFAULT):
            _set_suite_value(_CLEAR_NAME, winreg.REG_DWORD, CLEAR_DEFAULT)
        if _suite_value(_CLEAR_FORMER_NAME) not in (None, 100):
            _set_suite_value(_CLEAR_FORMER_NAME, winreg.REG_DWORD, 100)
    except (ImportError, OSError, TypeError, ValueError):
        pass


def _beyond() -> float:
    """How far the glass is chosen clearer than it could be before 2026-11-26: 0 up to
    CLEAR_FORMER_MOST, 1 at 100."""
    return max(0.0, (glass_clear() - CLEAR_FORMER_MOST) / (100 - CLEAR_FORMER_MOST))


READABLE_SHARE = 0.8      # how much of the tint text behind brings stays, up to CLEAR_FORMER_MOST
READABLE_CLEAREST = 0.5   # and at 100%


def _clear_scaled(base: float, lift: float = 0.0, most: float = 255.0) -> int:
    """A glass tint (0 to 255) as thick as the transparency chosen makes it: base, the tint over a
    calm backdrop, thinned or thickened in step with it; lift, what text or detail behind adds so
    the window's own words stay readable, thinned only to READABLE_SHARE of itself (at the former
    85% the user once saw the text behind a window read as clearly as its own) up to
    CLEAR_FORMER_MOST, then on to READABLE_CLEAREST at 100%. Up to most, unless chosen thicker than
    it has always been."""
    share = max(0.0, (CLEAR_FORMER_MOST - glass_clear()) / (CLEAR_FORMER_MOST - CLEAR_AS_ALWAYS))  # 1 as always, 0 clear
    if share >= 1:
        return int(min(255.0, min(most, base + lift) * share))
    readable = READABLE_SHARE - _beyond() * (READABLE_SHARE - READABLE_CLEAREST)
    return int(max(0.0, min(most, base * share + lift * max(share, readable))))


def motion_on() -> bool:
    """Whether the suite animates: always, unless Windows' animation effects are off (Settings >
    Accessibility > Visual effects). Hanami's own Animations switch was removed on 2026-12-18."""
    global _motion
    if _motion is None:
        _motion = _read_motion()
    return _motion


def _read_motion() -> bool:
    if os.environ.get('SUITE_MOTION') in ('0', '1'):
        return os.environ['SUITE_MOTION'] == '1'
    if sys.platform == 'win32':
        on = wintypes.BOOL(1)
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0) and not on.value:
            return False                                    # SPI_GETCLIENTAREAANIMATION
    return True


# Choices Hanami's settings no longer offer (2026-12-18): the Animations switch and the Games page.
# Copies of this file from before still read them, so Hanami takes them away (forget_retired_choices)
# and those copies fall back to the same: animations on, quiet for games, Grabbit slowing down.
_RETIRED = ('Motion', 'GameQuiet', 'GameDownloads')


def forget_retired_choices() -> None:
    """Take away what was chosen in settings that are gone, so every copy of the suite does as is
    now fixed (Hanami does, as it starts)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _LOOK_KEY, 0, winreg.KEY_SET_VALUE) as key:
            for name in _RETIRED:
                try:
                    winreg.DeleteValue(key, name)
                except OSError:
                    pass
    except OSError:
        pass


def mode() -> str:
    """Light or dark for the whole suite, as chosen in Hanami: 'system' (as Windows is), 'light'
    or 'dark'."""
    global _mode
    if _mode is None:
        _mode = _read_mode()
    return _mode


def _read_mode() -> str:
    if os.environ.get('SUITE_MODE') in MODES:
        return os.environ['SUITE_MODE']
    value = _suite_value('Mode')
    return value if value in MODES else 'system'


def set_mode(name: str) -> None:
    """Choose light or dark for the whole suite (Hanami's settings do); every suite app running
    takes it within a couple of seconds."""
    import winreg
    _set_suite_value('Mode', winreg.REG_SZ, name if name in MODES else 'system')
    _look_changed()


def app_mode(name: str) -> None:
    """An app's own choice of light or dark, over the suite's ('system' leaves it to the suite)."""
    global _app_mode
    _app_mode = name if name in MODES else 'system'
    _apply_mode()


def _scheme() -> Qt.ColorScheme:
    """Light or dark as chosen - the app's own choice, else the suite's; as Windows is (its own
    setting, read here: _windows_scheme), or Unknown where that can't be read."""
    chosen = _app_mode if _app_mode != 'system' else mode()
    scheme = {'light': Qt.ColorScheme.Light, 'dark': Qt.ColorScheme.Dark}.get(chosen)
    return scheme if scheme is not None else _windows_scheme()


def _windows_scheme() -> Qt.ColorScheme:
    """Windows' own light or dark for apps (Settings > Personalisation > Colours), from its setting.
    Qt's own idea of it can go wrong and stay wrong: after a full-screen game closed, Dockline's bar
    turned to the light glass with dark words while Windows stayed dark (2026-12-03)."""
    if QGuiApplication.platformName() != 'windows':
        return Qt.ColorScheme.Unknown
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
            light = winreg.QueryValueEx(key, 'AppsUseLightTheme')[0]
    except (OSError, ImportError):
        return Qt.ColorScheme.Unknown
    return Qt.ColorScheme.Light if light else Qt.ColorScheme.Dark


def _apply_mode(starting: bool = False) -> None:
    """Show the app light or dark, as chosen, or as Windows is. Qt then says the scheme changed,
    and everything restyles (install). As the app starts, nothing known leaves Qt as it is."""
    app = QGuiApplication.instance()
    scheme = _scheme()
    if app is None or (starting and scheme == Qt.ColorScheme.Unknown):
        return
    if app.styleHints().colorScheme() != scheme or scheme == Qt.ColorScheme.Unknown:
        app.styleHints().setColorScheme(scheme)


def _keep_scheme() -> None:
    """Every couple of seconds: light or dark is still as chosen (or as Windows is). Put back at
    once, whatever turned it - Windows going light or dark, or Qt losing track of it."""
    app = QGuiApplication.instance()
    scheme = _scheme()
    if app is not None and scheme != Qt.ColorScheme.Unknown and app.styleHints().colorScheme() != scheme:
        app.styleHints().setColorScheme(scheme)


def _look_changed() -> None:
    """The look, the animations or light or dark may have changed (in Hanami, or Windows): if so,
    take them."""
    global _motion, _mode, _clear_value
    now = (_read_motion(), _read_mode(), _read_clear())
    if now != (_motion, _mode, _clear_value):
        mode_changed = now[1] != _mode
        _motion, _mode, _clear_value = now
        if mode_changed:
            _apply_mode()
        _suite_changed()
        return
    _keep_scheme()


# --------------------------------------------------------------------------- games
#
# While a full-screen game is in front, the suite keeps out of its way: the glass stops looking at
# the screen, Hanami holds notifications back until the game is left, and Grabbit slows its downloads
# (game_downloads()). This is always so since 2026-12-18 (Hanami's Games page was removed). A game is
# a program Windows knows as one - those Game Bar has recognised, listed under GameConfigStore -
# whose window fills its screen, borderless or exclusive.

_GAMES_KEY = r'System\GameConfigStore\Children'
_GAMES_FOR = 60.0           # s: how long the list of games is kept before it is read again
_GAME_EVERY = 1500          # ms: how often the window in front is looked at
_games: tuple[float, frozenset] = (0.0, frozenset())
_programs: dict[int, str] = {}
_game_quiet = False
_game_watch = None
_game_callbacks: list = []


def game_downloads() -> str:
    """What Grabbit does with its downloads while a game is in front: always 'slow' (1 MB/s down,
    64 KB/s up)."""
    return 'slow'


def _known_games() -> frozenset:
    """The programs Windows knows as games, as full paths (os.path.normcase)."""
    global _games
    at, games = _games
    if at and time.monotonic() - at < _GAMES_FOR:
        return games
    found = set()
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _GAMES_KEY) as key:
            for index in itertools.count():
                try:
                    name = winreg.EnumKey(key, index)
                except OSError:
                    break
                try:
                    with winreg.OpenKey(key, name) as child:
                        path = winreg.QueryValueEx(child, 'MatchedExeFullPath')[0]
                except OSError:
                    continue
                if isinstance(path, str) and path:
                    found.add(os.path.normcase(path))
    except OSError:
        pass
    _games = (time.monotonic(), frozenset(found))
    return _games[1]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT), ('rcWork', wintypes.RECT),
                ('dwFlags', wintypes.DWORD)]


_game_dlls = None


def _game_calls():
    """user32 and kernel32 for looking at the window in front - copies of their own, so the types
    set on them here touch no other code's."""
    global _game_dlls
    if _game_dlls is None:
        user32, kernel32 = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32')
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        kernel32.OpenProcess.argtypes, kernel32.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL,
                                                                       wintypes.DWORD], wintypes.HANDLE
        kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                        ctypes.POINTER(wintypes.DWORD)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        _game_dlls = user32, kernel32
    return _game_dlls


def _program_of(pid: int) -> str:
    """The full path (normcase) of the program a process runs, or ''."""
    if pid in _programs:
        return _programs[pid]
    kernel32 = _game_calls()[1]
    path = ''
    handle = kernel32.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
    if handle:
        buffer = ctypes.create_unicode_buffer(1024)
        length = wintypes.DWORD(len(buffer))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
            path = os.path.normcase(buffer.value)
        kernel32.CloseHandle(handle)
    if len(_programs) > 64:
        _programs.clear()
    _programs[pid] = path
    return path


def game_in_front() -> bool:
    """Whether the window in front is a game's, filling its screen."""
    if sys.platform != 'win32':
        return False
    u = _game_calls()[0]
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return False
    rect = wintypes.RECT()
    info = _MonitorInfo()
    info.cbSize = ctypes.sizeof(info)
    monitor = u.MonitorFromWindow(hwnd, 2)                          # MONITOR_DEFAULTTONEAREST
    if not u.GetWindowRect(hwnd, ctypes.byref(rect)) or not u.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return False
    screen = info.rcMonitor
    if rect.left > screen.left or rect.top > screen.top or rect.right < screen.right or rect.bottom < screen.bottom:
        return False
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    program = _program_of(pid.value)
    return bool(program) and program in _known_games()


def quiet_now() -> bool:
    """Whether the suite keeps quiet now: a full-screen game is in front."""
    _watch_games()
    return _game_quiet


def on_game(callback) -> None:
    """Call callback(quiet) whenever a full-screen game comes to the front, or leaves it."""
    _game_callbacks.append(callback)
    _watch_games()


def _watch_games() -> None:
    global _game_watch
    app = QApplication.instance()
    if _game_watch is None and app is not None:
        _game_watch = QTimer(app)
        _game_watch.setInterval(_GAME_EVERY)
        _game_watch.timeout.connect(_check_game)
        _game_watch.start()
        _check_game()


def _check_game() -> None:
    global _game_quiet
    try:
        quiet = game_in_front()
    except OSError:
        quiet = False
    if quiet == _game_quiet:
        return
    _game_quiet = quiet
    for callback in list(_game_callbacks):
        try:
            callback(quiet)
        except Exception:                               # one app's part failing leaves the rest be
            import traceback
            traceback.print_exc()


# --------------------------------------------------------------------------- following changes

_restyled: weakref.WeakSet = weakref.WeakSet()
_callbacks: list = []


def restyle(widget: QWidget, make) -> None:
    """Give a widget the style sheet make() returns - now, and again whenever the look, the
    animations or Windows' light or dark change."""
    widget._suite_restyle = make
    _restyled.add(widget)
    _restyle_now(widget)


def _restyle_now(widget: QWidget) -> None:
    before = [(part, part.font()) for part in widget.findChildren(QWidget)]
    with mode_of(widget):
        widget.setStyleSheet(widget._suite_restyle())
    _keep_fonts(before)


def _keep_fonts(before: list) -> None:
    """Styled a second time, a widget takes the app's font (9 pt) and no longer its window's (10 pt
    in most): Qt lets one with a style sheet inherit none. All words shrank so about two seconds after
    each start, as the wallpaper's colour came in (2026-12-28). Each whose font changed is given the
    one it had inherited, every time, as Qt takes it away again with the next; what its style sheet
    says of the font still goes before it."""
    for part, was in before:
        try:
            now = part.font()
            if now.families() == was.families() and now.pointSizeF() == was.pointSizeF():
                continue
            above = part
            while not above.isWindow() and not above.testAttribute(Qt.WA_SetFont):
                above = above.parentWidget()
            if above is not part and above.testAttribute(Qt.WA_SetFont):
                part.setFont(above.font())
        except RuntimeError:            # gone meanwhile
            continue


def on_restyle(callback) -> None:
    """Call callback() whenever the look, the animations or Windows' light or dark change - for an
    app that styles itself (a style sheet for the whole app, say)."""
    _callbacks.append(callback)


def _suite_changed() -> None:
    """The look, the animations or Windows' light or dark changed: style sheets are made again,
    check boxes become switches (or back), and glass windows take the new glass."""
    for window in QApplication.topLevelWidgets():
        if window.property(_OWN_MODE):
            window._suite_dark = None
            _choose_mode(window)
            _remode(window)
    for widget in list(_restyled):
        try:
            _restyle_now(widget)
        except RuntimeError:                                # gone
            _restyled.discard(widget)
    for callback in list(_callbacks):
        callback()
    app = QApplication.instance()
    if app is not None:
        for widget in app.allWidgets():
            if isinstance(widget, QCheckBox):
                widget.updateGeometry()
                widget.update()
    _refrost_all()


# --------------------------------------------------------------------------- windows

class _Margins(ctypes.Structure):
    _fields_ = [('left', ctypes.c_int), ('right', ctypes.c_int), ('top', ctypes.c_int), ('bottom', ctypes.c_int)]


class _Accent(ctypes.Structure):
    _fields_ = [('state', ctypes.c_int), ('flags', ctypes.c_int), ('color', ctypes.c_uint), ('animation', ctypes.c_int)]


class _CompositionData(ctypes.Structure):
    _fields_ = [('attribute', ctypes.c_int), ('data', ctypes.c_void_p), ('size', ctypes.c_size_t)]


_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWA_SYSTEMBACKDROP_TYPE = 38
_DWMWCP_ROUND, _DWMSBT_NONE, _DWMSBT_TRANSIENTWINDOW = 2, 1, 3     # rounded corners; no backdrop; Acrylic
_WCA_ACCENT_POLICY = 19
_ACCENT_DISABLED, _ACCENT_ENABLE_TRANSPARENTGRADIENT, _ACCENT_ENABLE_ACRYLICBLURBEHIND = 0, 2, 4


def _dwm(hwnd: int, attribute: int, value: int) -> None:
    v = ctypes.c_int(value)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attribute, ctypes.byref(v), ctypes.sizeof(v))


def _frameless(window: QWidget) -> bool:
    return bool(window.windowFlags() & Qt.FramelessWindowHint)


def _tint() -> int:
    """The frameless glass's tint, as Windows takes it (alpha, blue, green, red), should it fall
    back to Windows' blur: a deep plum on dark, a pinkish white on light."""
    color, alpha = (QColor('#221e27'), 0xA6) if is_dark() else (QColor('#fbf5f8'), 0xB4)
    return (alpha << 24) | (color.blue() << 16) | (color.green() << 8) | color.red()


def _accent(hwnd: int, state: int, color: int = 0) -> None:
    accent = _Accent(state, 2, color, 0)
    data = _CompositionData(_WCA_ACCENT_POLICY, ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p),
                            ctypes.sizeof(accent))
    ctypes.windll.user32.SetWindowCompositionAttribute(wintypes.HWND(hwnd), ctypes.byref(data))


def _apply_glass(window: QWidget) -> None:
    with mode_of(window):
        _glass_as_it_is(window)


def _glass_as_it_is(window: QWidget) -> None:
    hwnd = int(window.winId())
    _dwm(hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if is_dark() else 0)
    if _frameless(window):
        # A frameless window draws its glass itself, from the screen behind it; should it have none
        # (the shot failed), Windows' older blur behind (its Acrylic stays solid on these).
        _dwm(hwnd, _DWMWA_WINDOW_CORNER_PREFERENCE, _DWMWCP_ROUND)
        drawn = getattr(window, '_suite_shot', None) is not None
        _accent(hwnd, _ACCENT_DISABLED if drawn else _ACCENT_ENABLE_ACRYLICBLURBEHIND, _tint())
    else:
        _accent(hwnd, _ACCENT_DISABLED)
        _dwm(hwnd, _DWMWA_SYSTEMBACKDROP_TYPE, _DWMSBT_TRANSIENTWINDOW)
        ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(_Margins(-1, -1, -1, -1)))


def _popup_palette(palette: QPalette) -> QPalette:
    """A box's list of choices: solid, in the window's mode. The list is a window of its own that
    Windows draws no glass under, so the see-through colours a glass window's boxes take
    (_glass_palette) came out black - the choices dark words on black, unreadable (2026-11-28)."""
    c = _colors(is_dark(), False)
    out = QPalette(palette)
    for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
        for role in (QPalette.Window, QPalette.Base, QPalette.Button):
            out.setColor(group, role, c.card)
        out.setColor(group, QPalette.AlternateBase, c.tile)
        words = c.dim if group == QPalette.Disabled else c.text
        for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
            out.setColor(group, role, words)
        out.setColor(group, QPalette.Highlight, QColor(ACCENT))
        out.setColor(group, QPalette.HighlightedText, QColor(ON_ACCENT))
    return out


class _Popups(QObject):
    """Each box's list of choices: solid colours (_popup_palette) from the moment it is made, and
    again whenever the box hands it the box's own (light or dark changed) and as it opens. Not
    only as it opens: Qt's slide-open takes a picture of the list before showing it, and a list
    still in the box's see-through colours slid open black (2026-11-28)."""

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Show, QEvent.PaletteChange) and isinstance(obj, QWidget):
            _make_solid(obj)
        return False


def _make_solid(popup: QWidget) -> None:
    palette = _popup_palette(popup.palette())
    if palette != popup.palette():          # unchanged: no PaletteChange again
        popup.setPalette(palette)
    for view in popup.findChildren(QAbstractItemView):
        if view.palette() != palette:
            view.setPalette(palette)
        view.viewport().setAutoFillBackground(True)


_popups_filter = None


def _popups() -> _Popups:
    global _popups_filter
    if _popups_filter is None:
        _popups_filter = _Popups()
    return _popups_filter


def _glass_palette(palette: QPalette) -> QPalette:
    """A framed window's palette on glass: the veil for its background, see-through boxes and lists."""
    c = colors()
    out = QPalette(palette)
    for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
        out.setColor(group, QPalette.Window, veil())
        out.setColor(group, QPalette.Base, c.chip)
        out.setColor(group, QPalette.AlternateBase, c.tile)
        out.setColor(group, QPalette.Button, c.chip)
    return out


def frost(window: QWidget, fade: bool = True, backdrop: str | None = None, own_words: bool = False,
          kept_clear: bool = False, own_mode: bool = False) -> None:
    """Make a window glass, with the suite's animations - call before it is first shown. A
    frameless window then paints itself with paint_glass() and no shadow when glass_on(), and
    opens with an animation - unless not fade, for one that sees to its own opacity. A framed one
    can have a backdrop: a picture (a file) laid faintly over it, under its contents. own_words: a
    frameless window that paints its own words in words()' colours - its glass then keeps one
    tint, and the words, not the glass, change to stay readable over what is behind. kept_clear:
    a frameless window Windows keeps other windows from going under (Dockline's bar with auto-hide
    off, an app bar): what is behind it changes only when it moves, so its glass keeps what it
    last saw there rather than make it up from what is around it - the windows beside it, which
    came out as streaks of them stretched across it (Dockline 0.5.47). own_mode: a frameless window
    of ordinary widgets, or painted in colors(), that turns light or dark as a whole by what is
    behind it; it paints itself, and what is on it, inside mode_of()."""
    window.installEventFilter(_frosting())
    window.setProperty(_FROSTED, True)
    window.setProperty(_OWN_WORDS, own_words)
    window.setProperty(_KEPT_CLEAR, kept_clear)
    window.setProperty(_OWN_MODE, own_mode)
    window.setProperty('_suite_fade', fade)
    window._suite_backdrop = backdrop
    if glass_on():
        window.setAttribute(Qt.WA_TranslucentBackground)
        if not _frameless(window):
            window.setPalette(_glass_palette(window.palette()))


def _refrost_all() -> None:
    """Windows went light or dark, or the look changed: the glass windows take the new tint,
    title bar, palette and glass, and their parts the new shapes."""
    if not glass_on():
        return
    for window in QApplication.topLevelWidgets():
        if window.property(_FROSTED) and window.isVisible():
            if not _frameless(window):
                window.setPalette(_glass_palette(window.palette()))
            if _screen_glass(window) and _painted(window):
                _follow(window)
                _watch_around(window, start=True)
            else:
                _stop_live(window)
                _watch_around(window, stop=True)
            _apply_glass(window)
            _animate_parts(window)
            window.update()


class _Frosting(QObject):
    """Watches the glass windows: glass as each is shown, then its animations - and, under a framed
    one's contents, the veil, which Qt leaves unpainted on a see-through window. A frameless one's
    glass is taken from the screen as it opens, and follows it as it moves or changes size; of a
    framed one's the screen is taken once, as it opens, for the glass it opens over (_bridge)."""

    def eventFilter(self, obj, event):
        kind = event.type()
        if not isinstance(obj, QWidget) or not obj.isWindow():
            return False
        if kind == QEvent.KeyPress and event.key() == Qt.Key_Escape and not event.modifiers() \
                and obj.property(ESCAPE_CLOSES) and not isinstance(obj, QDialog):
            obj.close()                 # a dialog does this itself; a window says it should (closes_on_escape)
            return True
        if kind == QEvent.Paint and not _frameless(obj):
            if glass_on():
                painter = QPainter(obj)
                painter.setClipRegion(event.region())    # the parts asked for: a rim repaint is its band, not the whole window
                tint = veil()
                if not _paint_veiled_bridge(painter, obj, tint):
                    _paint_bridge(painter, obj)
                    painter.fillRect(event.rect(), tint)   # frosted: Windows' blur under a plain tint, no rim
                painter.end()
            if getattr(obj, '_suite_backdrop', None):
                return _paint_backdrop(obj, event)
        elif kind == QEvent.Show:
            _place(obj)
            _stop_unpainted(obj)
            # A framed window back from the taskbar is on screen already: a shot would show the window
            # itself, and for over a second it lay over that rather than its glass (2026-12-28)
            restored = event.spontaneous() and not _frameless(obj)
            if _screen_glass(obj) and not restored:
                _capture(obj)                       # not on screen yet: what is behind it, as it is
                if _painted(obj):
                    _watch_around(obj, start=True)
            if glass_on() and not _frameless(obj) and not restored:
                _bridge(obj)
            if glass_on():
                _apply_glass(obj)
            _animate_parts(obj)
            if _frameless(obj) and obj.property('_suite_fade'):
                if _screen_glass(obj) and motion_on() and _unpainted_behind(obj):
                    _wait_for_paint(obj)            # the program behind hasn't drawn its first frame yet
                else:
                    obj.setWindowOpacity(1.0)
                    _open(obj)
            elif not _frameless(obj):
                _settle_in(obj)
        elif kind == QEvent.Hide:
            _stop_unpainted(obj)
            _remember_place(obj)
            _stop_live(obj)
            _watch_around(obj, stop=True)
            _let_go(obj)
        elif kind in (QEvent.Move, QEvent.Resize) and obj.isVisible() and _painted(obj) and _screen_glass(obj):
            gliding = getattr(obj, '_suite_gliding', False)
            if not gliding and not _waiting_for_paint(obj):
                _follow(obj)
            # A gliding window keeps the glass it had, drawn from its own corner, so a move alone
            # changes nothing in it: repainting it whole each frame of the glide only made frames late.
            if not (gliding and kind == QEvent.Move):
                obj.update()
        elif kind == QEvent.ChildAdded and obj.isVisible():
            QTimer.singleShot(0, obj, lambda: _animate_parts(obj))
        return False


_HELD_PICTURES = ('_suite_shot', '_suite_clean', '_suite_lens', '_suite_bridge', '_suite_veiled', '_suite_backdrop_pixmap')


def _let_go(window: QWidget) -> None:
    """A window put away keeps none of its glass's pictures: the screen behind it (with its margins,
    and a clean copy), its cut glass, its opening bridge and its scaled backdrop - a few MB a window,
    held by every hidden settings window, card and panel. Each is taken or made again as it shows."""
    for name in _HELD_PICTURES:
        if getattr(window, name, None) is not None:
            setattr(window, name, None)
    window._suite_lens_key = None
    window._suite_backdrop_key = None


_BRIDGE_HOLD, _BRIDGE_FADE = 1200, 350    # ms: how long a frosted window's own glass stays, then fades


def _bridge(window: QWidget) -> None:
    """Windows takes about a second to bring a newly shown frosted window's Acrylic up, and until
    then the window is only its veil over what is behind - far too clear. So it opens over frosted
    glass of its own, made from the shot of the screen behind it taken as it opened (before it was
    on screen: _capture), which fades away as the Acrylic comes. The shot is let go here: nothing
    else of a framed window is made from it, and it is some 5 MB for as long as the window is open."""
    shot = getattr(window, '_suite_shot', None)
    if shot is None:
        return
    window._suite_shot = None
    g, at, dpr = window.geometry(), window._suite_shot_at, shot.devicePixelRatio()
    part = shot.copy(QRect(round((g.x() - at.x()) * dpr), round((g.y() - at.y()) * dpr),
                           round(g.width() * dpr), round(g.height() * dpr)))
    if not part.isNull():
        _bridge_from(window, part)


def _bridge_from(window: QWidget, shot: QPixmap) -> None:
    """_bridge, from a shot of what is behind the window: blurred and tinted as Acrylic is (mostly
    its tint, a little of what is behind showing through), kept while Windows brings its own up,
    then faded out."""
    glass = _soften(shot, 16)
    painter = QPainter(glass)
    painter.fillRect(QRectF(0, 0, glass.width(), glass.height()), _acrylic_like())
    painter.end()
    window._suite_bridge = glass
    window._suite_veiled = None
    window._suite_bridge_opacity = 1.0
    ref = weakref.ref(window)

    def fade() -> None:
        w = ref()
        if w is None or getattr(w, '_suite_bridge', None) is not glass:
            return
        if not motion_on():
            done(w)
            return
        animation = QVariantAnimation(w)
        animation.setDuration(_BRIDGE_FADE)
        animation.setStartValue(1.0)
        animation.setEndValue(0.0)
        animation.setEasingCurve(QEasingCurve.InOutQuad)
        animation.valueChanged.connect(lambda value: (setattr(w, '_suite_bridge_opacity', float(value)),
                                                      w.update()))
        animation.finished.connect(lambda: done(w))
        _keep(animation)
        animation.start()

    def done(w) -> None:
        if getattr(w, '_suite_bridge', None) is glass:
            w._suite_bridge = None
            w._suite_veiled = None
            w.update()

    # A window reopened from the tray already has its DWM backdrop. Avoid holding
    # a still image over it for the entire cold-start interval.
    warm = getattr(window, '_suite_bridge_shown', False)
    window._suite_bridge_shown = True
    QTimer.singleShot(80 if warm else _BRIDGE_HOLD, fade)


def _paint_veiled_bridge(painter, window: QWidget, tint: QColor) -> bool:
    """The bridge and the veil over it as one picture, while the bridge is at full strength (its
    first 1.2 s): each paint then is one blit, not a blit and a blend over the same pixels - paints
    of a window opening, as its parts rise, were 40% of the windows' thread on a laptop on battery
    (2026-12-20). False (nothing drawn) when the bridge is gone or fading: drawn as ever."""
    glass = getattr(window, '_suite_bridge', None)
    if glass is None or window._suite_bridge_opacity < 1.0:
        return False
    key = (id(glass), tint.rgba(), glass.width(), glass.height())
    kept = getattr(window, '_suite_veiled', None)
    if kept is None or kept[0] != key:
        picture = glass.copy()
        picture.setDevicePixelRatio(glass.devicePixelRatio())
        over = QPainter(picture)
        over.fillRect(QRectF(picture.rect()), tint)
        over.end()
        kept = window._suite_veiled = (key, picture)
    painter.drawPixmap(0, 0, kept[1])
    return True


def _paint_bridge(painter, window: QWidget) -> None:
    """A frosted window's own glass, while it opens (_bridge), under its veil."""
    glass = getattr(window, '_suite_bridge', None)
    if glass is not None:
        painter.setOpacity(window._suite_bridge_opacity)
        painter.drawPixmap(0, 0, glass)
        painter.setOpacity(1.0)


BACKDROP_OPACITY = 0.10       # a backdrop picture is this faint, so text over it reads as well as ever


def _paint_backdrop(window: QWidget, event) -> bool:
    """A window as it paints itself, then its backdrop over that, faintly - its contents paint
    after, on top. The picture covers the window, cropped to fit, and is kept scaled to its size."""
    try:
        type(window).paintEvent(window, event)
    except (AttributeError, RuntimeError, TypeError):
        return False
    dpr = window.devicePixelRatioF()
    key = (window.width(), window.height(), dpr)
    kept = getattr(window, '_suite_backdrop_pixmap', None)
    now = time.perf_counter()
    if getattr(window, '_suite_backdrop_key', None) != key and kept is not None \
            and now - getattr(window, '_suite_backdrop_at', -math.inf) < _BACKDROP_SETTLE:
        # Being resized: the last picture stretched to fit - at a tenth, nobody sees it - and
        # scaled again once the size settles. Scaling it took 1.7 ms of every frame.
        window._suite_backdrop_at = now
        _backdrop_later(window)
        painter = QPainter(window)
        painter.setClipRegion(event.region())
        painter.setOpacity(BACKDROP_OPACITY)
        kw, kh = kept.width() / kept.devicePixelRatio(), kept.height() / kept.devicePixelRatio()
        if abs(kw - window.width()) <= 48 and abs(kh - window.height()) <= 48:
            painter.drawPixmap(0, 0, kept)          # a little off: as it is (stretching took 1.7 ms)
        else:
            painter.drawPixmap(QRectF(window.rect()), kept, QRectF(kept.rect()))
        painter.end()
        return True
    if getattr(window, '_suite_backdrop_key', None) != key:
        window._suite_backdrop_at = now
        source = QPixmap(window._suite_backdrop)
        if source.isNull():
            window._suite_backdrop = None
            return True
        width, height = round(window.width() * dpr), round(window.height() * dpr)
        scaled = source.scaled(width, height, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        picture = scaled.copy((scaled.width() - width) // 2, (scaled.height() - height) // 2, width, height)
        picture.setDevicePixelRatio(dpr)
        window._suite_backdrop_pixmap = picture
        window._suite_backdrop_key = key
    painter = QPainter(window)
    painter.setClipRegion(event.region())
    painter.setOpacity(BACKDROP_OPACITY)
    painter.drawPixmap(0, 0, window._suite_backdrop_pixmap)
    painter.end()
    return True


_BACKDROP_SETTLE = 0.15    # s: a backdrop is scaled to a window's new size once it has kept it this long


def _backdrop_later(window: QWidget) -> None:
    timer = getattr(window, '_suite_backdrop_timer', None)
    if timer is None:
        timer = window._suite_backdrop_timer = QTimer(window)
        timer.setSingleShot(True)
        timer.setInterval(int(_BACKDROP_SETTLE * 1000) + 20)
        ref = weakref.ref(window)
        timer.timeout.connect(lambda: (w := ref()) is not None and w.update())
    timer.start()


_frosting_filter = None


ESCAPE_CLOSES = '_suite_escape'
_PLACED = '_suite_placed'
_PLACES_KEY = _LOOK_KEY + r'\Windows'


def closes_on_escape(window: QWidget) -> None:
    """Esc closes this (frosted) window, as it does a dialog: for a pop-up or a side window, never
    a main window or one holding unsaved work."""
    window.setProperty(ESCAPE_CLOSES, True)


def _place_name(window: QWidget) -> str | None:
    """Under what name a framed window's size and place are kept, or None for one that isn't: a
    pop-up, one that places itself (property _suite_place False), or with no real screens."""
    if _frameless(window) or window.property('_suite_place') is False or os.environ.get('SUITE_PLACES') == '0' \
            or QGuiApplication.platformName() != 'windows':
        return None
    return f'{QGuiApplication.applicationName() or "app"}.{window.objectName() or type(window).__name__}'


def _place(window: QWidget) -> None:
    """A framed window opens where it was last, at the size it had - once, as it is first shown, and
    only if that place is still on a screen."""
    name = _place_name(window)
    if name is None or window.property(_PLACED):
        return
    window.setProperty(_PLACED, True)
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PLACES_KEY) as key:
            saved = bytes(winreg.QueryValueEx(key, name)[0])
    except OSError:
        return
    before = window.geometry()
    if not window.restoreGeometry(saved):
        return
    frame = window.frameGeometry()
    screens = [s.availableGeometry() for s in QGuiApplication.screens()]
    if not any(room.intersects(frame) for room in screens):
        window.setGeometry(before)      # its screen is gone
    elif window.property('_suite_fit_saved_height') and not (window.isMaximized() or window.isFullScreen()):
        room = max(screens, key=lambda r: r.intersected(frame).width() * r.intersected(frame).height())
        _fit_saved_height(window, room)


def _fit_saved_height(window: QWidget, room: QRect) -> None:
    """Recover an oversized frame saved on a taller screen, retaining its monitor and width."""
    frame = window.frameGeometry()
    if frame.height() <= room.height():
        return
    chrome = max(0, frame.height() - window.height())
    window.resize(window.width(), max(window.minimumHeight(), room.height() - chrome))
    window.move(frame.left(), room.top())


def _remember_place(window: QWidget) -> None:
    name = _place_name(window)
    if name is None or not window.property(_PLACED):
        return
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _PLACES_KEY) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_BINARY, bytes(window.saveGeometry()))
    except OSError:
        pass


def _frosting() -> _Frosting:
    global _frosting_filter
    if _frosting_filter is None:
        _frosting_filter = _Frosting()
    return _frosting_filter


# --------------------------------------------------------------------------- glass from the screen
#
# Windows' own materials only frost, and not frameless windows at all. So a frameless window draws
# its glass from the screen behind it: taken just before it opens, a little beyond its edges, then
# softened and bent - each ring in from the rim gathering light from a little further out, as a
# lens's edge does, so what lies just beyond each edge shows inside it.
#
# The glass follows the window: while it moves or changes size, the screen behind is taken again
# and again, the glass made from the last shot, shifted, in between; and a still window looks now
# and then at what is around it, and takes the screen again when that changed. Those shots catch
# the window itself, so where it is (and its shadow) is filled in from its last shot, which had
# none of it (_clean): the first was taken before it was on screen. Windows can leave a window out
# of shots itself (SetWindowDisplayAffinity), but is never asked to: while any window is left
# out, desktop recorders (NVIDIA's) refuse to record at all. So what is right behind a still
# window is as it was when the window last moved off it.
#
# Those later shots are taken on a thread of the glass's own (_Grabber): Windows takes several
# milliseconds over each, which a window being dragged would otherwise spend waiting, frame after
# frame, and its dragging would stutter.
#
# All of that is a frameless window's. A framed one has Windows' Acrylic, and nothing of it is drawn
# from the screen but the glass it opens over (_bridge): the screen is taken once, as it opens. It
# was watched and followed too, for a rim and a tint it no longer has: over a wallpaper that moves
# that was some ten shots a second, each blurred and gauged, for a picture nobody saw (2026-12-27).
#
# Something being dragged (a file, say) has its image drawn by Windows under the cursor, above
# everything, and a shot catches it: the glass would show a copy of it frozen, then trailing the
# real one. So shots have it taken out (_heal), and a still window's glass waits while a mouse
# button is held (_button_down).

_MARGIN = 56              # how far beyond a window's edges its shot of the screen reaches
_MARGIN_FRAMELESS = 160   # a pop-up's, further: one dragged fast stays within its last shot until the next comes
# canvasui.dev's frosted cards (the user's wish, 2026-11-01): what is behind, flat and well blurred
# (its backdrop-filter: blur(12px))
_BLUR = 12
_LIVE_MS = 33             # how often a moving window takes the screen behind it again
_SETTLE = 0.35            # and for how long after it stops
_SHADOW = 24              # px around a pop-up that Windows' shadow for it can darken in a shot
_WATCH_MS = 600           # how often a still window looks at what is around it


def _painted(window: QWidget) -> bool:
    """Whether a window draws its glass from the screen itself: a frameless one (a framed one has
    Windows' Acrylic). Its shots then leave the window itself out (_clean), and it repaints whole
    as it moves."""
    return _frameless(window)


def _screen_glass(window: QWidget) -> bool:
    """Whether a window's glass is made from the screen: a frameless one's (_painted), all the while
    it is open, and the glass a framed one opens over (_bridge)."""
    return glass_on() and bool(window.property(_FROSTED))


def _where(window: QWidget, frame: QRect | None = None):
    """Where a window's shot of the screen is taken from: its screen, the part of the screen wanted
    (the window - or there, frame - and a margin around it), the part of that on the screen - None
    if none is - and the margin."""
    g = window.frameGeometry() if frame is None else frame
    screen = QGuiApplication.screenAt(g.center()) or window.screen() or QGuiApplication.primaryScreen()
    margin = _MARGIN_FRAMELESS if _painted(window) else _MARGIN
    want = g.adjusted(-margin, -margin, margin, margin)
    got = want.intersected(screen.geometry())
    return None if got.isEmpty() else (screen, got, want, margin)


_PREPARED_FOR = 0.4       # s: how long glass made ahead (prepare_glass) is good for


def prepare_glass(window: QWidget, frame: QRect, hidden: QRect | None = None) -> None:
    """Make a frameless pop-up's glass ahead, on the glass's own thread, for where it is about to
    open (frame, its frame on screen): it then opens with its glass made, not first taking the
    screen and softening it on the windows' thread as it shows. hidden: a part of the screen
    behind it that will be gone by then (the edge panel's tab), healed from around it. Glass made
    more than _PREPARED_FOR before it opens, or for somewhere else, is let go."""
    if not _screen_glass(window) or not _frameless(window) or quiet_now():
        return
    where = _where(window, frame)
    if where is None:
        return
    screen, got, want, margin = where
    native = _native(screen, got)
    asked = time.monotonic()
    ref = weakref.ref(window)

    def make(image):
        clean = _clean(image, got, want, _drag_images(native), hidden)
        return _made(clean, want, want, _BLUR, False, True, margin), clean

    def then(made):
        w = ref()
        if w is not None and made is not None:
            w._suite_prepared = (asked, want, made)
    _grabber().take(('prepare', id(window)), native, screen.devicePixelRatio(), make, then)


def _prepared(window: QWidget, want: QRect):
    """The glass made ahead for a window opening there (prepare_glass), if it is still good - let go either way."""
    prepared = getattr(window, '_suite_prepared', None)
    window._suite_prepared = None
    if prepared is None:
        return None
    asked, made_for, made = prepared
    return made if made_for == want and time.monotonic() - asked <= _PREPARED_FOR else None


def _capture(window: QWidget) -> None:
    """Take what is behind a window, a little beyond its edges, for its glass - now, as it opens
    (or made ahead: prepare_glass). Later shots are taken on the glass's own thread: _capture_later.
    None while a game is in front: the glass is then plain."""
    where = None if quiet_now() else _where(window)
    if where is None:
        return
    screen, got, want, margin = where
    made = _prepared(window, want) if _frameless(window) else None
    if made is not None:
        window._suite_box = window.frameGeometry()
        glass, clean = made
        _took(window, *glass, clean=clean, fresh=True)
        return
    area = screen.geometry()
    shot = screen.grabWindow(0, got.x() - area.x(), got.y() - area.y(), got.width(), got.height())
    if not shot.isNull():
        framed = not _painted(window)
        window._suite_box = window.frameGeometry()
        image = shot.toImage()
        desktop, covered = None, None
        if window.property(_KEPT_CLEAR) and not framed:
            desktop = desktop_under(screen, _native(screen, got))
            if desktop is not None and desktop.size() != image.size():
                desktop = desktop.scaled(image.size())
                desktop.setDevicePixelRatio(image.devicePixelRatio())
            covered = window.frameGeometry().adjusted(-_SHADOW, -_SHADOW, _SHADOW, _SHADOW)
        clean = _clean(image, got, want, _drag_images(_native(screen, got)), covered,
                       kept_clear=desktop is not None, desktop=desktop)
        _took(window, *_made(clean, want, want, _BLUR, framed, not framed, margin),    # Acrylic: no tint to gauge
              clean=None if framed else clean)


def _heal_in(shot: QImage, origin: QPoint, rects) -> QImage:
    dpr = shot.devicePixelRatio()
    parts = []
    for r in rects:
        c = r.translated(-origin)
        parts.append(QRect(round(c.x() * dpr), round(c.y() * dpr), round(c.width() * dpr), round(c.height() * dpr)))
    return _heal(shot, parts) if parts else shot


def _clean(shot, got: QRect, want: QRect, dragged: list = (), covered: QRect | None = None,
           before: QImage | None = None, before_at: QPoint | None = None, kept_clear: bool = False,
           desktop: QImage | None = None) -> QImage:
    """A shot of the screen (a QImage), on any thread, as the glass wants it: the images of anything
    being dragged taken out (dragged, in its pixels: _heal), where the window is on screen (covered,
    with its shadow) filled in from its last clean shot (before, of the screen from before_at) - or
    healed from around it when the scene behind changed meanwhile (never, kept_clear: nothing goes
    behind that window, whatever comes and goes around it) - and only then made up past any
    screen edge to the size wanted (so the window itself is never stretched beyond the edge).
    desktop: kept clear, what the desktop shows there (desktop_under, as big as shot), which
    fills it in rather than the last shot."""
    if dragged:
        shot = _heal(shot, dragged)
    if covered is not None:
        on_screen = covered.intersected(got)
        if not on_screen.isEmpty() and kept_clear and desktop is not None \
                and desktop.size() == shot.size():
            painter = QPainter(shot)
            painter.setClipRect(QRectF(on_screen.translated(-got.topLeft())))
            painter.drawImage(QPointF(0, 0), desktop)
            painter.end()
        elif not on_screen.isEmpty():
            reused = QRect()
            if before is not None and before_at is not None:
                b_dpr = before.devicePixelRatio()
                before_box = QRect(before_at.x(), before_at.y(),
                                   round(before.width() / b_dpr), round(before.height() / b_dpr))
                reused = on_screen.intersected(before_box)
            if not reused.isEmpty() and (kept_clear or
                                         not _scene_changed(shot, got.topLeft(), before, before_at, covered, got)):
                painter = QPainter(shot)
                painter.setClipRect(QRectF(reused.translated(-got.topLeft())))
                painter.drawImage(QPointF(before_at.x() - got.x(), before_at.y() - got.y()), before)
                painter.end()
                if reused != on_screen:
                    shot = _heal_in(shot, got.topLeft(), QRegion(on_screen).subtracted(QRegion(reused)))
            else:
                shot = _heal_in(shot, got.topLeft(), (on_screen,))
    if got != want:
        shot = _fill_out(shot, got, want)
    return shot


def _scene_changed(shot: QImage, shot_at: QPoint, before: QImage, before_at: QPoint, covered: QRect,
                   bounds: QRect | None = None) -> bool:
    """Whether what lies just outside covered in shot differs from before - the window behind
    repainted, scrolled or gave way to another since before was taken, so before no longer holds
    what is under the pop-up."""
    s_dpr, b_dpr = shot.devicePixelRatio(), before.devicePixelRatio()
    shot_box = bounds if bounds is not None else QRect(
        shot_at.x(), shot_at.y(), round(shot.width() / s_dpr), round(shot.height() / s_dpr))
    before_box = QRect(before_at.x(), before_at.y(), round(before.width() / b_dpr), round(before.height() / b_dpr))
    strip = _AROUND[1]
    outer = covered.adjusted(-strip, -strip, strip, strip).intersected(shot_box).intersected(before_box)
    if outer.isEmpty():
        return True
    now = _around_from(shot, shot_at, outer, covered, gap=0)
    was = _around_from(before, before_at, outer, covered, gap=0)
    if not now or not was or len(now) != len(was):
        return True
    return sum(abs(a - b) for a, b in zip(now, was)) / len(now) > 0.05


def _made(shot, got: QRect, want: QRect, blur: int, framed: bool, tone: bool, margin: int = _MARGIN,
          dragged: list = ()) -> tuple:
    """A shot of the screen made into glass, on any thread (a QImage away from the windows' own):
    the images of anything being dragged taken out of it (dragged, in its pixels: _heal), made up
    to the size wanted, softened, and - if tone - with how bright and busy what is behind the window
    is. What is behind a frameless window is in the shot; a framed one's isn't (the window itself
    is there), so its tint goes by what is around it."""
    if dragged:
        shot = _heal(shot, dragged)
    if got != want:
        shot = _fill_out(shot, got, want)
    told = None
    if tone:
        inside = QRectF(margin, margin, want.width() - 2 * margin, want.height() - 2 * margin)
        told = _tone_around(shot, inside) if framed else _tone(shot, inside)
    return _soften(shot, blur), want.topLeft(), told


def _drag_images(native: QRect) -> list:
    """Where the images of things being dragged lie in a part of the screen (in Windows' own
    pixels), relative to it. Windows draws each in a window of its own, which follows the cursor
    above everything."""
    user32 = _gdi()[0]
    found, hwnd = [], None
    for _ in range(8):
        hwnd = user32.FindWindowExW(None, hwnd, 'SysDragImage', None)
        if not hwnd:
            break
        box = wintypes.RECT()
        if user32.IsWindowVisible(hwnd) and user32.GetWindowRect(hwnd, ctypes.byref(box)):
            part = QRect(box.left, box.top, box.right - box.left, box.bottom - box.top).intersected(native)
            if not part.isEmpty():
                found.append(part.translated(-native.topLeft()))
    return found


def _heal(shot, parts: list) -> QImage:
    """A shot with parts of it (in its own pixels) painted over from just around each, as though
    nothing were there: the image of something being dragged, which caught in a shot would sit
    frozen in the glass, then trail the real one about. Each part takes its edges blended across
    it, side to side and top to bottom. (Of a QPixmap, or on any thread a QImage.)"""
    image = (shot.toImage() if isinstance(shot, QPixmap) else QImage(shot)).convertToFormat(QImage.Format_RGB32)
    dpr = image.devicePixelRatio()
    image.setDevicePixelRatio(1.0)
    whole = image.rect()
    painter = QPainter(image)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    for part in parts:
        part = part.adjusted(-2, -2, 2, 2).intersected(whole)              # and its soft edge
        if part.isEmpty():
            continue
        xs = [x for x in (part.left() - 1, part.right() + 1) if whole.left() <= x <= whole.right()]
        ys = [y for y in (part.top() - 1, part.bottom() + 1) if whole.top() <= y <= whole.bottom()]
        blends = []
        if xs:
            span_y = max(1, round(part.height() / 20))
            across = QImage(2, span_y, QImage.Format_RGB32)
            edges = QPainter(across)
            edges.drawImage(0, 0, image.copy(xs[0], part.top(), 1, part.height()).scaled(
                1, span_y, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
            edges.drawImage(1, 0, image.copy(xs[-1], part.top(), 1, part.height()).scaled(
                1, span_y, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
            edges.end()
            blends.append(across)
        if ys:
            span_x = max(1, round(part.width() / 20))
            down = QImage(span_x, 2, QImage.Format_RGB32)
            edges = QPainter(down)
            edges.drawImage(0, 0, image.copy(part.left(), ys[0], part.width(), 1).scaled(
                span_x, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
            edges.drawImage(0, 1, image.copy(part.left(), ys[-1], part.width(), 1).scaled(
                span_x, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
            edges.end()
            blends.append(down)
        for n, blend in enumerate(blends):
            painter.setOpacity(1.0 / (n + 1))                               # the two, evenly
            painter.drawImage(QRectF(part), blend)
        painter.setOpacity(1.0)
    painter.end()
    image.setDevicePixelRatio(dpr)
    return image


def _took(window: QWidget, shot, at: QPoint, tone: tuple | None, clean: QImage | None = None,
          fresh: bool = False) -> None:
    """A window has a new shot for its glass (a framed one, for the glass it opens over: _bridge,
    which lets it go). A pop-up keeps the shot as it was before it was softened
    (clean), to fill its next one in from where it is (_clean)."""
    if isinstance(shot, QImage):
        shot = QPixmap.fromImage(shot)
    window._suite_shot = shot
    window._suite_shot_at = at
    if not getattr(window, '_suite_gliding', False):
        window._suite_shot_corner = window.mapToGlobal(QPoint(0, 0))     # where it was: _lens_for
    if clean is not None:
        window._suite_clean, window._suite_clean_at = clean, at
    framed = not _painted(window)
    if tone is not None:
        old = getattr(window, '_suite_tone', None)
        if old is not None and (_live(window) or framed) and not fresh:
            tone = tuple(0.6 * a + 0.4 * b for a, b in zip(old, tone))
        window._suite_tone = tone
        _choose_mode(window)
    if not framed:
        window.update()                     # a framed one's veil doesn't show its shot


def _logical_window(hwnd: int, origin: QPoint, dpr: float) -> QRect | None:
    """Where hwnd sits on screen now, in Qt's logical coordinates - read on any thread."""
    if not hwnd:
        return None
    user32 = _gdi()[0]
    box = wintypes.RECT()
    if not user32.IsWindowVisible(hwnd) or not user32.GetWindowRect(hwnd, ctypes.byref(box)):
        return None
    if box.right <= box.left or box.bottom <= box.top:
        return None
    return QRect(origin.x() + math.floor((box.left - origin.x()) / dpr),
                 origin.y() + math.floor((box.top - origin.y()) / dpr),
                 math.ceil((box.right - box.left) / dpr) + 1,
                 math.ceil((box.bottom - box.top) / dpr) + 1)


def _capture_later(window: QWidget, final: bool) -> bool:
    """Take what is behind a frameless window again, on the glass's own thread, and show it when it
    comes. False if a shot for the window is on its way already. (Never a framed one's: it shows
    nothing of the screen once it is open.)"""
    where = None if quiet_now() else _where(window)
    if where is None:
        if final:
            _stop_live(window)
        return True
    screen, got, want, margin = where
    dpr, origin = screen.devicePixelRatio(), screen.geometry().topLeft()
    native = _native(screen, got)
    hwnd = int(window.winId())
    now_box = window.frameGeometry()
    prev_box = getattr(window, '_suite_box', None) or now_box
    window._suite_box = now_box
    box = prev_box.united(now_box)
    before, before_at = getattr(window, '_suite_clean', None), getattr(window, '_suite_clean_at', None)
    kept_clear = bool(window.property(_KEPT_CLEAR))
    desktop = desktop_under(screen, native) if kept_clear else None
    # One that keeps a single tint, its words changing instead (own_words), has nothing to gauge for.
    tone = not window.property(_OWN_WORDS) or bool(window.property(_OWN_MODE))
    ref = weakref.ref(window)

    def make(image):
        live_box = _logical_window(hwnd, origin, dpr)
        both = box.united(live_box) if live_box is not None else box
        covered = both.adjusted(-_SHADOW, -_SHADOW, _SHADOW, _SHADOW)
        clean = _clean(image, got, want, _drag_images(native), covered, before, before_at, kept_clear, desktop)
        return _made(clean, want, want, _BLUR, False, tone, margin), clean

    def then(made):
        w = ref()
        if w is None or not w.isVisible():
            return
        if made is not None:
            _took(w, *made[0], clean=made[1], fresh=final)
        if final and not _live(w):
            _stop_live(w)

    return _grabber().take(('shot', id(window)), native, screen.devicePixelRatio(), make, then)


def _native(screen, rect: QRect) -> QRect:
    """A part of a screen in Windows' own pixels: Qt's are scaled by the screen's DPI from its corner."""
    dpr = screen.devicePixelRatio()
    origin = screen.geometry().topLeft()
    return QRect(origin.x() + round((rect.x() - origin.x()) * dpr), origin.y() + round((rect.y() - origin.y()) * dpr),
                 round(rect.width() * dpr), round(rect.height() * dpr))


class _BitmapHeader(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('width', wintypes.LONG), ('height', wintypes.LONG),
                ('planes', wintypes.WORD), ('bit_count', wintypes.WORD), ('compression', wintypes.DWORD),
                ('image_size', wintypes.DWORD), ('x_ppm', wintypes.LONG), ('y_ppm', wintypes.LONG),
                ('used', wintypes.DWORD), ('important', wintypes.DWORD)]


_SRCCOPY, _CAPTUREBLT = 0x00CC0020, 0x40000000
_gdi_calls = None


def _gdi():
    """user32 and gdi32 for taking shots of the screen - copies of their own, so the types set on
    them here touch no other code's."""
    global _gdi_calls
    if _gdi_calls is None:
        user32, gdi32 = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')
        user32.GetDC.argtypes, user32.GetDC.restype = [wintypes.HWND], wintypes.HDC
        user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowExW.restype = wintypes.HWND
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetAsyncKeyState.argtypes, user32.GetAsyncKeyState.restype = [ctypes.c_int], ctypes.c_short
        gdi32.CreateCompatibleDC.argtypes, gdi32.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
        gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                           ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
        gdi32.CreateDIBSection.restype = wintypes.HBITMAP
        gdi32.SelectObject.argtypes, gdi32.SelectObject.restype = [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ
        gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HDC,
                                 ctypes.c_int, ctypes.c_int, wintypes.DWORD]
        gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        gdi32.DeleteDC.argtypes = [wintypes.HDC]
        _gdi_calls = user32, gdi32
    return _gdi_calls


def _screen_image(rect: QRect) -> QImage | None:
    """A part of the screen (in Windows' own pixels) as it is shown, as Qt's grabWindow takes it -
    on any thread."""
    width, height = rect.width(), rect.height()
    if width <= 0 or height <= 0:
        return None
    user32, gdi32 = _gdi()
    screen = user32.GetDC(None)
    if not screen:
        return None
    memory = gdi32.CreateCompatibleDC(screen)
    header = _BitmapHeader(ctypes.sizeof(_BitmapHeader), width, -height, 1, 32)     # top row first
    bits = ctypes.c_void_p()
    bitmap = gdi32.CreateDIBSection(screen, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    image = None
    if bitmap and bits.value:
        old = gdi32.SelectObject(memory, bitmap)
        if gdi32.BitBlt(memory, 0, 0, width, height, screen, rect.x(), rect.y(), _SRCCOPY | _CAPTUREBLT):
            # Read where Windows put it, and copied once, by Qt: through a Python bytes first, the
            # copy held Python's lock 3 ms a shot, and a window being dragged waited on it.
            view = memoryview((ctypes.c_char * (width * height * 4)).from_address(bits.value)).cast('B')
            image = QImage(view, width, height, width * 4, QImage.Format_RGB32).copy()
            del view
        gdi32.SelectObject(memory, old)
    if bitmap:
        gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(None, screen)
    return image


class _Grabber(QObject):
    """The glass's own thread: it takes shots of the screen, makes them into glass (make, given
    the shot as a QImage) and hands that back to the windows' thread (then) - one shot at a time
    for each key."""

    _done = Signal(object, object)

    def __init__(self):
        super().__init__()
        self._jobs = queue.SimpleQueue()
        self._waiting: dict = {}            # token: (key, then)
        self._busy: set = set()
        self._tokens = itertools.count()
        self._done.connect(self._finish)
        threading.Thread(target=self._work, name='suite-glass', daemon=True).start()

    def take(self, key, rect: QRect, dpr: float, make, then) -> bool:
        if key in self._busy:
            return False
        token = next(self._tokens)
        self._busy.add(key)
        self._waiting[token] = (key, then)
        self._jobs.put((token, rect, dpr, make))
        return True

    def _work(self) -> None:
        while True:
            token, rect, dpr, make = self._jobs.get()
            try:
                made = _screen_image(rect)
                if made is not None:
                    made.setDevicePixelRatio(dpr)
                    made = make(made)
            except Exception:                   # noqa: BLE001 - no shot this time: the glass keeps the last
                made = None
            try:
                self._done.emit(token, made)
            except RuntimeError:                # the app is closing
                return

    def _finish(self, token, made) -> None:
        key, then = self._waiting.pop(token, (None, None))
        self._busy.discard(key)
        if then is not None:
            try:
                then(made)
            except RuntimeError as error:       # the window it was for was deleted while its shot was
                if 'already deleted' not in str(error):     # on its way: nothing to give it
                    raise


_grabber_thread = None


def _grabber() -> _Grabber:
    global _grabber_thread
    if _grabber_thread is None:
        _grabber_thread = _Grabber()
    return _grabber_thread


def _fill_out(shot, got: QRect, want: QRect):
    """A shot cut short by the screen's edge, made up to the size wanted: beyond each edge, what is
    right at that edge of the screen. (A QPixmap, or on any thread a QImage.)"""
    dpr = shot.devicePixelRatio()
    ww, wh = max(1, round(want.width() * dpr)), max(1, round(want.height() * dpr))
    gx, gy = round((got.x() - want.x()) * dpr), round((got.y() - want.y()) * dpr)
    gw, gh = shot.width(), shot.height()
    image = isinstance(shot, QImage)
    full = QImage(ww, wh, QImage.Format_RGB32) if image else QPixmap(ww, wh)
    full.setDevicePixelRatio(1.0)
    source = QImage(shot) if image else QPixmap(shot)
    source.setDevicePixelRatio(1.0)
    painter = QPainter(full)
    draw = painter.drawImage if image else painter.drawPixmap
    draw(QPointF(gx, gy), source)
    if gw > 0 and gh > 0:
        if gx > 0:
            draw(QRectF(0, gy, gx, gh), source, QRectF(0, 0, 1, gh))
        if gx + gw < ww:
            draw(QRectF(gx + gw, gy, ww - gx - gw, gh), source, QRectF(gw - 1, 0, 1, gh))
        painter.end()
        if gy > 0 or gy + gh < wh:
            band = full.copy(0, max(0, min(gy, wh - 1)), ww, min(gh, wh))
            painter = QPainter(full)
            if gy > 0:
                draw = painter.drawImage if image else painter.drawPixmap
                draw(QRectF(0, 0, ww, gy), band, QRectF(0, 0, ww, 1))
            if gy + gh < wh:
                draw = painter.drawImage if image else painter.drawPixmap
                draw(QRectF(0, gy + gh, ww, wh - gy - gh), band, QRectF(0, band.height() - 1, ww, 1))
            painter.end()
    else:
        painter.end()
    full.setDevicePixelRatio(dpr)
    return full


def _soften(shot, factor: int):
    """A shot blurred by about factor pixels: made that much smaller, then large again - by way of
    a size between for a strong blur, so it comes out smooth rather than in soft squares."""
    if factor <= 1:
        return shot
    small = shot.scaled(max(1, shot.width() // factor), max(1, shot.height() // factor), Qt.IgnoreAspectRatio,
                        Qt.SmoothTransformation)
    if factor >= 8:
        small = small.scaled(max(1, small.width() * 3), max(1, small.height() * 3), Qt.IgnoreAspectRatio,
                             Qt.SmoothTransformation)
        small = small.scaled(max(1, small.width() // 2), max(1, small.height() // 2), Qt.IgnoreAspectRatio,
                             Qt.SmoothTransformation)
    soft = small.scaled(shot.width(), shot.height(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    soft.setDevicePixelRatio(shot.devicePixelRatio())
    return soft


def _tone(shot, inner: QRectF) -> tuple[float, float, float, float]:
    """How bright what is behind the window is (0 to 1), how busy (how much it changes from one
    spot to the next), and how bright its darker and its brighter parts are (TONE_SPREAD in from
    either end) - so the glass's tint can keep text on it easy to read even where only part of
    it lies over a dark window, say. (Of a QPixmap, or on any thread a QImage.)"""
    dpr = shot.devicePixelRatio()
    part = shot.copy(QRect(round(inner.x() * dpr), round(inner.y() * dpr), max(1, round(inner.width() * dpr)),
                           max(1, round(inner.height() * dpr))))
    n = 32
    whole = part.toImage() if isinstance(part, QPixmap) else part

    def lum(transform) -> list:
        image = whole.scaled(n, n, Qt.IgnoreAspectRatio, transform).convertToFormat(QImage.Format_RGB32)
        raw, line = image.constBits(), image.bytesPerLine()      # blue, green, red, - for each spot
        return [[(0.0722 * raw[i] + 0.7152 * raw[i + 1] + 0.2126 * raw[i + 2]) / 255
                 for i in range(y * line, y * line + 4 * n, 4)] for y in range(n)]

    smooth = sorted(value for row in lum(Qt.SmoothTransformation) for value in row)
    mean = sum(smooth) / (n * n)
    # Busy from single pixels, not averages: averaging blurred lines of small text - the hardest
    # thing to read over - into a calm grey, and the tint stayed near 100 over a page of text.
    spots = lum(Qt.FastTransformation)
    busy = sum(abs(spots[y][x] - spots[y][x + 1]) + abs(spots[y][x] - spots[y + 1][x])
               for y in range(n - 1) for x in range(n - 1)) / ((n - 1) ** 2)
    edge = int(len(smooth) * TONE_SPREAD)
    return mean, busy, smooth[edge], smooth[-1 - edge]


TONE_SPREAD = 0.03      # the darker and brighter parts behind a window: this share in from either end


def _tone_around(shot: QPixmap, inside: QRectF) -> tuple[float, float, float, float]:
    """_tone of the strips of a shot around the window in it, as a guess at what is behind it."""
    width, height = shot.width() / shot.devicePixelRatio(), shot.height() / shot.devicePixelRatio()
    strips = [QRectF(0, 0, width, inside.top()), QRectF(0, inside.bottom(), width, height - inside.bottom()),
              QRectF(0, inside.top(), inside.left(), inside.height()),
              QRectF(inside.right(), inside.top(), width - inside.right(), inside.height())]
    parts = [(strip.width() * strip.height(), _tone(shot, strip)) for strip in strips
             if strip.width() >= 2 and strip.height() >= 2]
    total = sum(area for area, _ in parts) or 1
    return tuple(sum(area * tone[k] for area, tone in parts) / total for k in range(4))


def _lens_for(window: QWidget) -> QPixmap | None:
    """A pop-up's glass for where it is now, made again only when it moved, changed size or took a
    new shot."""
    shot = getattr(window, '_suite_shot', None)
    if shot is None:
        return None
    at = window._suite_shot_at
    # A gliding window (the edge panel sliding out) is not repainted as it moves, so its glass is cut
    # for where its shot was taken - where it comes to rest - and every part of it repainted on the
    # way (an icon, the dots) matches the rest. Cut for each place as it went, those parts showed as
    # bands of other glass across it (Hanami 0.1.90-0.1.91).
    held = getattr(window, '_suite_shot_corner', None) if getattr(window, '_suite_gliding', False) else None
    corner = held if held is not None else window.mapToGlobal(QPoint(0, 0))
    key = (window.width(), window.height(), corner.x() - at.x(), corner.y() - at.y(), shot.cacheKey())
    if getattr(window, '_suite_lens_key', None) != key:
        window._suite_lens = _lens(shot, key[2], key[3], window.width(), window.height())
        window._suite_lens_key = key
    return window._suite_lens


def _lens(shot: QPixmap, x: float, y: float, width: int, height: int) -> QPixmap:
    """Glass width x height, for a window at (x, y) in the shot: what is behind it (the caller clips
    it to the window's shape)."""
    dpr = shot.devicePixelRatio()
    room_x, room_y = shot.width() / dpr, shot.height() / dpr
    x = min(max(x, 0.0), max(0.0, room_x - width))      # kept inside the shot
    y = min(max(y, 0.0), max(0.0, room_y - height))
    out = QPixmap(max(1, round(width * dpr)), max(1, round(height * dpr)))
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.transparent)
    painter = QPainter(out)
    painter.drawPixmap(QRectF(0, 0, width, height), shot, QRectF(x * dpr, y * dpr, width * dpr, height * dpr))
    painter.end()
    return out


def _live(window: QWidget) -> bool:
    timer = getattr(window, '_suite_live', None)
    return timer is not None and timer.isActive()


def _follow(window: QWidget) -> None:
    """The window moved, changed size, or what is behind it changed: take the screen behind it
    again and again until it settles."""
    window._suite_settle = time.monotonic() + _SETTLE
    timer = getattr(window, '_suite_live', None)
    if timer is None:
        timer = window._suite_live = QTimer(window)
        timer.setInterval(_LIVE_MS)
        ref = weakref.ref(window)
        timer.timeout.connect(lambda: (w := ref()) is not None and _live_frame(w))
    if not timer.isActive():
        timer.start()


def _live_frame(window: QWidget) -> None:
    if not window.isVisible():
        _stop_live(window)
        return
    final = time.monotonic() >= window._suite_settle
    if _capture_later(window, final) and final:
        window._suite_live.stop()


_UNPAINTED_MS, _UNPAINTED_TRIES = 60, 6


def _unpainted_behind(window: QWidget) -> bool:
    """Whether the shot behind a newly opened pop-up caught only an unpainted black surface (a
    program that gave a box the keyboard a moment before its first frame reached the screen)."""
    tone = getattr(window, '_suite_tone', None)
    return tone is not None and tone[0] < 0.015 and tone[1] < 0.002


def _waiting_for_paint(window: QWidget) -> bool:
    timer = getattr(window, '_suite_paint_wait', None)
    return timer is not None and timer.isActive()


def _stop_unpainted(window: QWidget) -> None:
    timer = getattr(window, '_suite_paint_wait', None)
    if timer is not None and timer.isActive():
        timer.stop()
        window.setWindowOpacity(1.0)


def _wait_for_paint(window: QWidget) -> None:
    """Keep a pop-up unseen for up to a third of a second while the window behind it paints its
    first frame, taking the shot again each tick, then fade it in over the real page."""
    window.setWindowOpacity(0.0)
    window._suite_paint_tries = 0
    timer = getattr(window, '_suite_paint_wait', None)
    if timer is None:
        timer = window._suite_paint_wait = QTimer(window)
        timer.setInterval(_UNPAINTED_MS)
        ref = weakref.ref(window)

        def tick() -> None:
            w = ref()
            if w is None or not w.isVisible():
                timer.stop()
                return
            w._suite_paint_tries += 1
            _capture(w)
            if not _unpainted_behind(w) or w._suite_paint_tries >= _UNPAINTED_TRIES:
                timer.stop()
                _watch_around(w, start=True)
                _apply_glass(w)
                w.setWindowOpacity(1.0)
                _open(w)
        timer.timeout.connect(tick)
    timer.start()


def _stop_live(window: QWidget) -> None:
    timer = getattr(window, '_suite_live', None)
    if timer is not None:
        timer.stop()
    window._suite_around = _window_around(window)


def _around_of(window: QWidget) -> tuple | None:
    g = window.frameGeometry()
    screen = QGuiApplication.screenAt(g.center()) or window.screen() or QGuiApplication.primaryScreen()
    gap, strip = _AROUND
    outer = g.adjusted(-gap - strip, -gap - strip, gap + strip, gap + strip).intersected(screen.geometry())
    return None if outer.isEmpty() else (screen, outer, g)


def _around_from(clean: QImage, at: QPoint, outer: QRect, g: QRect, gap: int | None = None) -> list | None:
    dpr = clean.devicePixelRatio()
    box = QRect(at.x(), at.y(), round(clean.width() / dpr), round(clean.height() / dpr))
    if not box.contains(outer):
        return None
    piece = clean.copy(QRect(round((outer.x() - at.x()) * dpr), round((outer.y() - at.y()) * dpr),
                             round(outer.width() * dpr), round(outer.height() * dpr)))
    piece.setDevicePixelRatio(dpr)
    return _around(piece, outer, g, gap=gap)


def _window_around(window: QWidget) -> list | None:
    clean, at = getattr(window, '_suite_clean', None), getattr(window, '_suite_clean_at', None)
    found = _around_of(window) if clean is not None and at is not None else None
    return _around_from(clean, at, found[1], found[2]) if found is not None else None


def _watch_around(window: QWidget, start: bool = False, stop: bool = False) -> None:
    """Now and then a still frameless window looks at the strips of screen around it; when they change,
    what is behind it most likely did too (another window came up, a page scrolled), and it takes
    the screen behind it again."""
    timer = getattr(window, '_suite_watch', None)
    if stop:
        if timer is not None:
            timer.stop()
        return
    if start:
        ref = weakref.ref(window)
        if timer is None:
            timer = window._suite_watch = QTimer(window)
            timer.setInterval(_WATCH_MS)
            timer.timeout.connect(lambda: (w := ref()) is not None and _watch_around(w))
        window._suite_around = _window_around(window)
        timer.start()
        QTimer.singleShot(300, window, lambda: (w := ref()) is not None and _watch_around(w))
        return
    if not window.isVisible() or _live(window) or _waiting_for_paint(window) \
            or getattr(window, '_suite_gliding', False) or window.windowOpacity() < 0.99 \
            or not _screen_glass(window) or _button_down() or quiet_now() \
            or window.property(_KEPT_CLEAR):          # what changes around it is never behind it
        return
    found = _around_of(window)
    if found is None:
        return
    screen, outer, g = found
    ref = weakref.ref(window)

    def then(now):
        w = ref()
        if w is None or not w.isVisible() or _live(w) or getattr(w, '_suite_gliding', False):
            return
        last = getattr(w, '_suite_around', None)
        w._suite_around = now
        if now and last and len(now) == len(last) \
                and sum(abs(a - b) for a, b in zip(now, last)) / len(now) > 0.025:
            _follow(w)

    _grabber().take(('around', id(window)), _native(screen, outer), screen.devicePixelRatio(),
                    lambda shot: _around(shot, outer, g), then)


_AROUND = _SHADOW, 12   # the strips a still window watches: outside its shadow, and how wide


def _button_down() -> bool:
    """Whether a mouse button is held: something being dragged about, most likely, near the
    window - which a still window's glass leaves out, rather than chase it with shots that would
    each show it a moment late. Once the button is let go, the glass catches up."""
    keys = _gdi()[0].GetAsyncKeyState
    return any(keys(key) & 0x8000 for key in (0x01, 0x02, 0x04))      # left, right, middle


def _around(shot, outer: QRect, g: QRect, gap: int | None = None) -> list:
    """The colours of the strips of screen just around a window (g), a few of each, from a shot of
    outer - on any thread."""
    if gap is None:
        gap = _AROUND[0]
    dpr = shot.devicePixelRatio()
    x0, y0 = g.x() - outer.x(), g.y() - outer.y()
    parts = [QRect(0, 0, outer.width(), y0 - gap),                                     # above
             QRect(0, y0 + g.height() + gap, outer.width(), outer.height() - y0 - g.height() - gap),
             QRect(0, 0, x0 - gap, outer.height()),                                    # left
             QRect(x0 + g.width() + gap, 0, outer.width() - x0 - g.width() - gap, outer.height())]
    values = []
    for part in parts:
        if part.width() < 2 or part.height() < 2:
            continue
        piece = shot.copy(QRect(round(part.x() * dpr), round(part.y() * dpr), round(part.width() * dpr),
                                round(part.height() * dpr)))
        wide = part.width() >= part.height()
        image = (piece.toImage() if isinstance(piece, QPixmap) else piece).scaled(
            8 if wide else 1, 1 if wide else 8, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        for i in range(8):
            color = image.pixelColor(i if wide else 0, 0 if wide else i)
            values += [color.redF(), color.greenF(), color.blueF()]
    return values


READ_LIGHT, READ_DARK = 150 / 255, 95 / 255    # what is behind a pop-up's words: at least / at most, as Dockline's


def _frost_tint(window: QWidget) -> int:
    """How much frosted glass tints what is behind it (0 to 255): canvasui.dev's quarter (black at
    25%, on dark), and more only where text on it would be hard to read - over what is bright
    under light text, or dark under dark text, or busy."""
    if window.property(_OWN_WORDS):
        # Its words take a colour that reads over what is behind (words()), so the glass keeps
        # canvasui.dev's quarter wherever it opens. Thickened for the words instead, it turned a
        # milky grey over a dark program, under faint dark words (Keytap's pop-up over Discord,
        # 2026-11-30); the user wanted the words to change, not the glass.
        return _clear_scaled(64 if is_dark() else 56)
    tone = getattr(window, '_suite_tone', None) or (0.5, 0.05)
    mean, busy = tone[0], tone[1]
    read = getattr(window, '_suite_read', DIM_READ)
    low, high = (tone[2], tone[3]) if len(tone) > 3 else (mean, mean)
    # Enough tint to bring the darker part behind up to READ_LIGHT under dark text (the brighter part
    # down to READ_DARK under light text), whatever transparency is chosen. The old lift went by the
    # average alone, with the base tint assumed: over half a dark window and half a white page, at
    # full transparency, dark words sat on a 24% veil over the dark half (Keytap's picker, 2026-11-23).
    if is_dark():
        need = 255 * (1 - READ_DARK / high) if high > READ_DARK else 0.0
        return max(_clear_scaled(64, max(150 * max(0.0, mean - 0.4), need) + 400 * busy, 170), _least_tint(low, high, read))
    need = 255 * (READ_LIGHT - low) / (1 - low) if low < READ_LIGHT else 0.0
    return max(_clear_scaled(56, max(130 * max(0.0, 0.6 - mean), need) + 400 * busy, 160), _least_tint(low, high, read))


def _least_tint(low: float, high: float, read: float) -> int:
    """The least tint the window's dimmest words (colors().dim) can be read over, from the darkest
    (low) to the brightest (high) of what is behind it, at a contrast of read: never thinned, however clear the glass.
    Thinned to half at full transparency, a light card over a dark sign-in page came out a middling
    grey its dim lines could not be seen on (Keytap's picker, 2026-12-25)."""
    dark = is_dark()
    c = _colors(dark, True)
    dim = _relative(c.dim)
    if dark:
        limit = _shown((dim + 0.05) / read - 0.05)
        chip = c.chip.alphaF()                   # what lies in a box, on its paler ground, too
        limit, worst = (limit - chip) / (1 - chip), high
    else:
        limit, worst = _shown((dim + 0.05) * read - 0.05), low
    if (worst <= limit) if dark else (worst >= limit):
        return 0
    fill = walled(QColor(0, 0, 0) if dark else QColor(255, 255, 255))
    ground = _shown(_relative(fill))
    return min(255, math.ceil(255 * (worst - limit) / (worst - ground)))


def _shown(light: float) -> float:
    """The grey (0 to 1, as a screen is given it) that looks this bright (_relative, reversed)."""
    light = max(0.0, light)
    return light * 12.92 if light <= 0.0031308 else 1.055 * light ** (1 / 2.4) - 0.055


def _paint_frosted(painter, rect, radius: float, window: QWidget, lens: QPixmap) -> None:
    """Frosted glass, as canvasui.dev's cards are: what is behind, flat and well blurred, under a
    plain tint - dark on dark, light on light - with a hairline round its edge. No glow, and no
    rim of light."""
    dark = is_dark()
    r = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    dpr = lens.devicePixelRatio()
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.setClipPath(path)
    painter.drawPixmap(QRectF(0, 0, lens.width() / dpr, lens.height() / dpr), lens, QRectF(lens.rect()))
    painter.setClipping(False)
    painter.fillPath(path, _frost_fill(window))
    painter.setPen(QPen(QColor(255, 255, 255, 26) if dark else QColor(0, 0, 0, 22), 1))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(path)
    painter.restore()


def _frost_fill(window: QWidget) -> QColor:
    """The tint frosted glass lays over what is behind it."""
    alpha = _frost_tint(window)
    return walled(QColor(0, 0, 0, alpha) if is_dark() else QColor(255, 255, 255, alpha))


@dataclass(frozen=True)
class Words:
    """Colours for words painted on glass, and for what sits among them: text, dim (a line under
    it), chip (a little pill behind a word), whether they are light (on something dark), and a
    halo to draw round them (draw_words) where no one colour reads over all that is behind - a
    line half over a dark program and half over a white page."""
    text: QColor
    dim: QColor
    chip: QColor
    light: bool
    halo: QColor | None = None


LIGHT_WORDS, DARK_WORDS = QColor('#f4f4f7'), QColor('#16161b')
WORDS_READ = 4.5          # the contrast words keep with what is behind them, as WCAG asks of text
DIM_READ = 3.6            # and a dim line under them, still easy to read but plainly the lesser
FLOWER_READ = 4.6         # ...on the bare glass of a pop-up with a flower on it, which takes some of that away (window._suite_read)
_WORDS_LEAN = 1.15        # the mode's own colour stays unless the other reads this much better


def _relative(color: QColor) -> float:
    """How bright a colour looks (WCAG's relative luminance, 0 to 1)."""
    def linear(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * linear(color.redF()) + 0.7152 * linear(color.greenF()) + 0.0722 * linear(color.blueF())


def _contrast(a: float, b: float) -> float:
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _mix(a: QColor, b: QColor, share: float) -> QColor:
    """a, share of the way to b."""
    return QColor(round(a.red() + (b.red() - a.red()) * share), round(a.green() + (b.green() - a.green()) * share),
                  round(a.blue() + (b.blue() - a.blue()) * share))


def _words_for(behind: list[QColor], dark: bool) -> Words:
    """Words' colours over the spots of glass behind them: light or dark, whichever keeps the most
    contrast with the spot it reads worst on (each spot, not their average: over half a dark
    program and half a white page, the average is a grey both would read on), and a dim colour
    as far towards the glass as it can go and still read."""
    shades = [_relative(spot) for spot in behind]
    worst_light = min(_contrast(_relative(LIGHT_WORDS), shade) for shade in shades)
    worst_dark = min(_contrast(_relative(DARK_WORDS), shade) for shade in shades)
    if dark:
        light = worst_light * _WORDS_LEAN >= worst_dark
    else:
        light = worst_light > worst_dark * _WORDS_LEAN
    text = QColor(LIGHT_WORDS if light else DARK_WORDS)
    middle = QColor(round(sum(s.red() for s in behind) / len(behind)),
                    round(sum(s.green() for s in behind) / len(behind)),
                    round(sum(s.blue() for s in behind) / len(behind)))
    dim = QColor(text)
    for share in (0.5, 0.42, 0.34, 0.26, 0.18, 0.1):
        tried = _mix(text, middle, share)
        if min(_contrast(_relative(tried), shade) for shade in shades) >= DIM_READ:
            dim = tried
            break
    chip = QColor(255, 255, 255, 34) if light else QColor(0, 0, 0, 22)
    halo = None
    if (worst_light if light else worst_dark) < WORDS_READ:
        halo = QColor(DARK_WORDS if light else LIGHT_WORDS)
        halo.setAlpha(90)
    return Words(text, dim, chip, light, halo)


def colors_at(widget: QWidget, rect=None) -> Colors:
    """colors(), for a widget on a frost(own_words=True) window: its text, dim, chip and border
    made to read over what is behind that widget (words(); rect: a part of it, in its own
    coordinates) - so every slider, button and label on such a window changes with what it is
    over, not only its hand-painted lines. On any other window, colors() as they are. The edge
    panel's slider names were all but gone in light grey over a white page (Hanami, 2026-12-17)."""
    c = colors()
    window = widget.window()
    if not (window.property(_OWN_WORDS) and _screen_glass(window)):
        return c
    w = words(widget, QRectF(widget.rect()) if rect is None else rect)
    border = QColor(255, 255, 255, 40) if w.light else QColor(0, 0, 0, 28)
    return replace(c, text=w.text, dim=w.dim, chip=w.chip, border=border)


_HALO = ((-1, 0), (1, 0), (0, -1), (0, 1), (-0.7, -0.7), (0.7, -0.7), (-0.7, 0.7), (0.7, 0.7))


def draw_words(painter: QPainter, rect, flags, text: str, color: QColor, words: Words | None = None) -> None:
    """draw_line() in color, with words' halo round it where it has one (words())."""
    if words is not None and words.halo is not None:
        r = QRectF(rect)
        painter.setPen(words.halo)
        for dx, dy in _HALO:
            draw_line(painter, r.translated(dx, dy), flags, text)
    painter.setPen(color)
    draw_line(painter, rect, flags, text)


_WORD_SPOTS = 12          # spots taken along a line of words (and 3 down it)


def words(painter, rect) -> Words:
    """Colours for words a frameless pop-up paints at rect (frost(own_words=True)): light or dark
    by what is behind that very line, so they read whatever the pop-up opens over - a dark
    program, a white page, or part of each. Without glass from the screen, the mode's own.
    painter: the one painting the pop-up, or the pop-up itself - or one painting a part of it (a
    widget on it), or that part itself, rect then in the part's own coordinates."""
    window = painter if isinstance(painter, QWidget) else painter.device()
    r = QRectF(rect)
    if isinstance(window, QWidget) and not window.isWindow():
        top = window.window()                   # the glass is the pop-up's: rect where it is on that
        r.translate(QPointF(window.mapTo(top, QPoint(0, 0))))
        window = top
    c = colors()
    lens = None
    if isinstance(window, QWidget) and window.property(_OWN_WORDS) and _screen_glass(window):
        lens = _lens_for(window)
    if lens is None:
        return Words(c.text, c.dim, c.chip, is_dark())
    dark = is_dark()
    fill = _frost_fill(window)
    key = (lens.cacheKey(), round(r.x()), round(r.y()), round(r.width()), round(r.height()),
           fill.rgba(), dark)
    kept = getattr(window, '_suite_words', None)
    if kept is None or kept[0] != lens.cacheKey():
        kept = window._suite_words = (lens.cacheKey(), {}, [])
    found = kept[1].get(key)
    if found is not None:
        return found
    if not kept[2]:                         # the glass as an image once, not once for every line on it
        kept[2].append(lens.toImage())
    dpr = lens.devicePixelRatio()
    part = QRect(round(r.x() * dpr), round(r.y() * dpr), max(1, round(r.width() * dpr)),
                 max(1, round(r.height() * dpr))).intersected(QRect(0, 0, lens.width(), lens.height()))
    if part.isEmpty():
        return Words(c.text, c.dim, c.chip, dark)
    image = kept[2][0].copy(part).scaled(_WORD_SPOTS, 3, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    a = fill.alphaF()
    behind = []
    for y in range(image.height()):
        for x in range(image.width()):
            spot = image.pixelColor(x, y)
            behind.append(QColor(round(spot.red() * (1 - a) + fill.red() * a),
                                 round(spot.green() * (1 - a) + fill.green() * a),
                                 round(spot.blue() * (1 - a) + fill.blue() * a)))
    found = kept[1][key] = _words_for(behind, dark)
    return found


# --------------------------------------------------------------------------- light and shape

_LIGHT = '_suite_light'


def light_up(widget: QWidget, radius: float | None = None) -> None:
    """Let a widget (a button, say) brighten as the pointer comes onto it and dim as it is pressed,
    in a moment rather than at once (_fades); radius: its corners, as its style sheet's are."""
    widget._suite_light_radius = radius
    _light(widget)


def _light(widget: QWidget) -> None:
    if getattr(widget, '_suite_lit', False):
        return
    if widget.metaObject().className() != type(widget).__name__:
        return              # one Qt made of its own kind (a text box's clear button, say): it paints itself
    widget._suite_lit = True
    widget.setAttribute(Qt.WA_Hover)
    widget.installEventFilter(_lights())


class _Light(QObject):
    """A button's hover and press, faded in and out (_paint_fade), and its give as it is pressed
    (_sink)."""

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Paint:
            return self._paint(obj, event) or _paint_once(obj, event.region())
        if kind in _NEW_LOOK and hasattr(obj, _ONCE):
            delattr(obj, _ONCE)
        if kind == QEvent.MouseButtonPress and _fades(obj):
            self._after_menu(obj)
        if not motion_on() or isinstance(obj, QLineEdit) or not _fades(obj):
            return False
        elif kind in (QEvent.HoverEnter, QEvent.HoverMove):
            self._state(obj)['at'] = event.position()
            if kind == QEvent.HoverEnter:
                self._to(obj, 'hover', 1.0, 160)
            obj.update()
        elif kind == QEvent.HoverLeave:
            self._to(obj, 'hover', 0.0, 380)
        elif kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._state(obj)['at'] = event.position()
            _sink(obj, True)
            self._to(obj, 'press', 1.0, 110)
        elif kind == QEvent.MouseButtonRelease:
            self._to(obj, 'press', 0.0, 480)
        return False

    def _after_menu(self, button) -> None:
        """A button whose press opens its menu (a ⋯ button) never hears its release, which the menu
        takes, nor the pointer leaving while the menu is open: it stayed pressed and lit after the
        menu closed. Now, once its menu closes, it eases back as if let go, and lets go of the
        hover unless the pointer is on it still."""
        menu = button.menu() if hasattr(button, 'menu') else None
        if menu is None or getattr(button, '_suite_menu_watched', None) is menu:
            return
        button._suite_menu_watched = menu
        ref = weakref.ref(button)

        def closed():
            b = ref()
            if b is None:
                return
            try:
                over = b.rect().contains(b.mapFromGlobal(QCursor.pos()))
                if not over:
                    b.setAttribute(Qt.WA_UnderMouse, False)     # Qt's own :hover, for its style sheet
                if motion_on() and getattr(b, _LIGHT, None):
                    self._to(b, 'press', 0.0, 480)
                    if not over:
                        self._to(b, 'hover', 0.0, 380)
                b.update()
            except RuntimeError:            # the button went with its window
                pass
        menu.aboutToHide.connect(closed)

    @staticmethod
    def _state(obj) -> dict:
        state = getattr(obj, _LIGHT, None)
        if state is None:
            state = {'hover': 0.0, 'press': 0.0, 'at': QPointF(), 'moving': {}}
            setattr(obj, _LIGHT, state)
        return state

    def _to(self, obj, which: str, value: float, ms: int) -> None:
        state = self._state(obj)
        stop_animation(state['moving'].get(which))
        animation = QVariantAnimation(obj)
        animation.setDuration(ms)
        animation.setStartValue(float(state[which]))
        animation.setEndValue(value)
        animation.setEasingCurve(QEasingCurve.OutCubic)

        def step(v):
            state[which] = float(v)
            obj.update()
        animation.valueChanged.connect(step)
        if which == 'press' and value == 0.0:
            animation.finished.connect(lambda: _sink(obj, False))      # eased back: drawn as it is again
        state['moving'][which] = animation
        _keep(animation)
        animation.start()

    def _paint(self, obj, event) -> bool:
        state = getattr(obj, _LIGHT, None)
        if not state or (state['hover'] < 0.01 and state['press'] < 0.01):
            return False
        if not _fades(obj):
            return False
        try:
            type(obj).paintEvent(obj, event)                # the widget as it paints itself, then the light
        except (AttributeError, RuntimeError, TypeError):
            return False
        return _paint_fade(obj, state, QPainter(obj))


# A style sheet's button or card is drawn from thirteen shapes: its ground, four edges and two arcs at
# each corner, every one a path cut into spans, though all that changes from one frame of the flower
# under it to the next is what is behind it. At rest it is drawn from kept pictures of them: laid over
# each other in as many pictures as have no pixel in common, not in one, as blending two see-through
# layers first and the ground after rounds otherwise than one by one. Compared once, on noise, with
# what its style draws: one that differs in a single pixel is left to the style.

_ONCE = '_suite_once'       # a widget's look, how often and since when it was painted so, and its steps and words
_NEW_LOOK = {QEvent.StyleChange, QEvent.FontChange, QEvent.PaletteChange, QEvent.EnabledChange,
             QEvent.LayoutDirectionChange, QEvent.Hide}
_ONCE_AFTER = 3, 0.5        # paints alike, and s, before its pictures are made: not for a look just passing by
_ONCE_EVERY = 0.05          # s between one widget's pictures being made (a millisecond or two) and the next's
_SPOTS = bytes([0]) + bytes([255]) * 255
_BARE = Qt.WA_NoSystemBackground
_once_made = 0.0
_kinds: dict = {}           # by class: which of Qt's widgets it is painted as (_paint_once())
_pixels: dict = {}          # by scale: what has a painter draw on the screen's own pixels


def _kind_once(cls):
    """Which of Qt's widgets one of this class is painted as, if it is one to keep: not one that
    paints itself (a card may: this is its ground)."""
    kind = next((k for k in (QPushButton, QCheckBox, QToolButton) if issubclass(cls, k)), None)
    if kind is not None:
        return kind if cls.paintEvent is kind.paintEvent else None
    return QFrame if issubclass(cls, QFrame) else None


def _paint_once(obj, region: QRegion) -> bool:
    """Paint a button or a box (True), or a card's ground, from its kept pictures, if it is one to
    keep and at rest."""
    cls = type(obj)
    kind = _kinds.get(cls, 0)
    if kind == 0:
        kind = _kinds[cls] = _kind_once(cls)
    if kind is None:
        return False
    # Qt has painted a card's ground before this is asked: once it is kept, Qt is told not to
    card = kind is QFrame
    if card and (obj.isWindow() or obj.autoFillBackground()):
        return False
    bare = card and obj.testAttribute(_BARE)
    ratio = obj.devicePixelRatioF()
    painter = QPainter(obj)
    pixels = _pixels.get(ratio)
    if pixels is None:
        pixels = _pixels[ratio] = QTransform.fromScale(1 / ratio, 1 / ratio)
    painter.setWorldTransform(pixels)
    place = painter.deviceTransform()
    x, y, scale = place.dx(), place.dy(), place.m11()
    look = (x, y, scale, ratio, obj.size(), obj.isEnabled(), obj.underMouse(), obj.hasFocus(), obj.isActiveWindow())
    if not card:
        icon = kind.icon(obj)           # asked of Qt's class: an app's own button may keep a part under that name
        look += (kind.text(obj), obj.isDown(), obj.isChecked(), None if icon.isNull() else (icon.cacheKey(), obj.iconSize()))
        if kind is QPushButton:
            look += obj.isDefault(), obj.isFlat(), kind.menu(obj) is None
        elif kind is QToolButton:
            look += obj.toolButtonStyle(), obj.arrowType(), kind.menu(obj) is None, obj.autoRaise()
        elif kind is QCheckBox:
            with mode_of(obj):
                look += obj.property(_TICK), obj.checkState(), is_dark(), glass_on(), _switches(obj)    # drawn by SuiteStyle
    kept = getattr(obj, _ONCE, None)
    if kept is None or kept[0] != look:
        kept = [look, 0, time.perf_counter(), None]
        setattr(obj, _ONCE, kept)
    drawn = kept[3]
    if drawn is None:
        kept[1] += 1
        now = time.perf_counter()
        if kept[1] >= _ONCE_AFTER[0] and now - kept[2] > _ONCE_AFTER[1] and now - _once_made > _ONCE_EVERY:
            kept[3] = ()                        # left to its style, if this fails too
            try:
                if scale == 1 == place.m22():
                    drawn = kept[3] = _draw_once(obj, kind, ratio, x, y)
            except Exception:  # noqa: BLE001 - only a quicker way to the same picture
                import traceback
                traceback.print_exc()
    if drawn and (bare or not card):
        _lay(painter, *drawn, _AS_IS, region)
    elif bare:
        painter.resetTransform()
        _as_styled(obj, kind, painter)
    painter.end()
    if card and bare != bool(drawn):
        obj.setAttribute(_BARE, not bare)
    return bool(drawn) and not card


_AS_IS = QTransform()


def _lay(painter: QPainter, steps: list, words: list, back: QTransform, region: QRegion | None = None) -> None:
    for within, pictures in steps:
        if region is None or within is None or region.intersects(within):
            for at, picture in pictures:
                if isinstance(picture, QPixmap):
                    painter.drawPixmap(at, picture)
                else:
                    painter.fillRect(at, picture)
    painter.setWorldTransform(back)
    for rect, flags, text, letters, pen in words:
        painter.setFont(letters)
        painter.setPen(pen)
        draw_text(painter, rect, flags, text)


class _Strokes(QPaintEngine):
    """Writes down what is drawn on it, shape by shape, to be drawn again."""

    def __init__(self):
        super().__init__(QPaintEngine.AllFeatures)
        self.shapes, self.strange = [], False       # strange: something it can't draw again

    def begin(self, _device) -> bool:
        return True

    def end(self) -> bool:
        return True

    def type(self):
        return QPaintEngine.User

    def updateState(self, _state) -> None:
        pass

    def _note(self, draw) -> None:
        p = self.painter()
        self.strange |= p.hasClipping() or bool(_told)      # words are drawn last
        ways = [(p.pen(), p.brush())]
        if p.pen().style() != Qt.NoPen and p.brush().style() != Qt.NoBrush:
            ways = [(QPen(Qt.NoPen), p.brush()), (p.pen(), QBrush())]           # Qt fills it, then lays its line over
        for pen, brush in ways:
            self.shapes.append((draw, pen, brush, p.brushOrigin(), p.renderHints(), p.opacity(), p.worldTransform()))

    def drawPath(self, path) -> None:
        path = QPainterPath(path)
        self._note(lambda p: p.drawPath(path))

    def drawRects(self, rects, *_) -> None:
        rects = [type(r)(r) for r in rects]
        self._note(lambda p: p.drawRects(rects))

    def drawPixmap(self, rect, pixmap, part) -> None:
        rect, pixmap, part = QRectF(rect), QPixmap(pixmap), QRectF(part)
        self._note(lambda p: p.drawPixmap(rect, pixmap, part))

    def _other(self, *_) -> None:
        self.strange = True

    drawEllipse = drawImage = drawLines = drawPoints = drawPolygon = drawTextItem = drawTiledPixmap = _other


class _Paper(QPaintDevice):
    """A page for _Strokes, as a widget's own."""

    def __init__(self, widget: QWidget):
        super().__init__()
        self.engine, self._widget = _Strokes(), widget

    def paintEngine(self):
        return self.engine

    def metric(self, which) -> int:
        return self._widget.metric(which)


def _as_styled(widget, kind, painter: QPainter, size: QSize | None = None) -> None:
    """What Qt's own paintEvent of a button or a box does, or Qt for a card's ground, on any painter:
    set as Qt sets a widget's own (words beside an icon, and the icon itself, come out otherwise)."""
    painter.setLayoutDirection(widget.layoutDirection())
    painter.setRenderHint(QPainter.SmoothPixmapTransform, kind is not QFrame)       # QStylePainter's
    painter.setFont(widget.font())
    painter.setPen(QPen(widget.palette().brush(widget.foregroundRole()), 1))
    if kind is QToolButton:
        option = QStyleOptionToolButton()
        widget.initStyleOption(option)
        widget.style().drawComplexControl(QStyle.CC_ToolButton, option, painter, widget)
        return
    if kind is QFrame:
        option = QStyleOption()
        option.initFrom(widget)
        option.rect = QRect(QPoint(0, 0), size or widget.size())
        widget.style().drawPrimitive(QStyle.PE_Widget, option, painter, widget)
        return
    option = QStyleOptionButton()
    widget.initStyleOption(option)
    widget.style().drawControl(QStyle.CE_CheckBox if kind is QCheckBox else QStyle.CE_PushButton, option, painter, widget)


def _draw_once(widget, kind, ratio: float, x: float, y: float) -> tuple:
    """What to draw a widget with as it is now, x and y pixels into its window: steps and words.
    Nothing if its shapes can't be told apart, or don't come to what the style draws."""
    global _told, _once_made
    _once_made = time.perf_counter()
    size = tried = widget.size()
    if kind is QFrame and ratio * 4 % 1:
        return ()               # a scale of one's own, 110% say: a small card's far edges fall otherwise than a large one's
    if kind is QFrame:          # a card's middle is all alike: drawn small, and compared at a size that is quick to
        size, tried = _small(size), _small(size, 40)        # (a large one whole took a tenth of a second)
    paper = _Paper(widget)
    painter = QPainter(paper)
    QWidget.initPainter(widget, painter)    # a style sheet's bold is the painter's first font made bold: else the app's, not its own
    _told = words = []
    try:
        _as_styled(widget, kind, painter, size)
    finally:
        _told = None
        painter.end()
    if not paper.engine.shapes or paper.engine.strange or any('&' in text for _, _, text, _, _ in words):     # Alt underlines a letter
        return ()
    # Drawn where it is in the window, as Qt rounds a gradient by that too: on a page as large as the
    # window as far as there, of which only the part under the button is ever touched
    left, top = math.floor(x), math.floor(y)
    moved = QTransform.fromTranslate(round(x / ratio), round(y / ratio))

    def covered(of: QSize) -> QRect:
        width, height = math.ceil(of.width() * ratio) + 2, math.ceil(of.height() * ratio) + 2
        return QRect(left, top, width + -width % 4, height)     # no bytes at a line's end that belong to no pixel
    whole = covered(tried)
    page = QImage(left + whole.width(), top + whole.height(), QImage.Format_ARGB32_Premultiplied)
    if page.isNull():                   # all of it outside the window
        return ()

    def on_page(part: QRect, draw, ground=None) -> QImage:
        page.setDevicePixelRatio(1)
        p = QPainter(page)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(part, Qt.transparent)
        if ground is not None:
            p.drawImage(part.topLeft(), ground)
        p.end()
        page.setDevicePixelRatio(ratio)
        p = QPainter(page)
        QWidget.initPainter(widget, p)
        p.setWorldTransform(moved)
        draw(p)
        p.end()
        return page.copy(part)

    layers = []                         # each a picture, and where it has a pixel drawn
    for shape in paper.engine.shapes:
        def draw(p):
            again, pen, brush, origin, hints, opacity, turned = shape
            p.setPen(pen)
            p.setBrush(brush)
            p.setBrushOrigin(origin)
            p.setRenderHints(hints)
            p.setOpacity(opacity)
            p.setWorldTransform(turned * moved)
            again(p)
        picture = on_page(covered(size), draw)
        picture.setDevicePixelRatio(1)
        cover = picture.convertToFormat(QImage.Format_Alpha8)
        spots = int.from_bytes(bytes(cover.constBits()).translate(_SPOTS))
        if not spots:
            continue
        above = max((n + 1 for n, (_, taken) in enumerate(layers) if taken & spots), default=0)
        if above == len(layers):
            layers.append((picture, spots))
        else:
            p = QPainter(layers[above][0])
            p.drawImage(0, 0, picture)
            p.end()
            layers[above] = layers[above][0], layers[above][1] | spots
    if not layers and kind is QFrame:   # what is drawn is outside the window: a card scrolled away
        return ()
    layers = [picture for picture, _ in layers]
    at = QPointF(left - x, top - y)

    def steps(of: QSize) -> list:
        if of == size:
            return [(None, [(at, QPixmap.fromImage(picture)) for picture in layers])]
        return _in_parts(layers, paper.engine.shapes[0][2].color(), at, size, of, ratio)

    def ours(p):
        p.setWorldTransform(QTransform.fromScale(1 / ratio, 1 / ratio) * moved)
        _lay(p, steps(tried), words, moved)
    dots = os.urandom(whole.width() * whole.height() * 4)       # held: a picture made of bytes only borrows them
    noise = QImage(dots, whole.width(), whole.height(), QImage.Format_ARGB32).convertToFormat(QImage.Format_ARGB32_Premultiplied)
    same = on_page(whole, ours, noise) == on_page(whole, lambda p: _as_styled(widget, kind, p, tried), noise)
    return (steps(widget.size()), words) if same else ()


_CORNER = 23                # how much of a card's corner is a picture: its bend is 18 at most


def _small(size: QSize, room: int = 0) -> QSize:
    """A card as small as its corners allow, and that much room, its far edges between the screen's
    pixels as they are."""
    least = 2 * _CORNER + 6 + room
    return QSize(*(n if n < least + 4 else least + (n - least) % 4 for n in (size.width(), size.height())))


def _in_parts(layers: list, ground: QColor, at: QPointF, small: QSize, size: QSize, ratio: float) -> list:
    """A card's steps, from its small self: its corners as they are, its edges stretched, and its
    ground, one colour, filled in between (a picture of it all is a megabyte and more). A card that
    isn't so fails the comparison."""
    near, edge = math.ceil(_CORNER * ratio), math.ceil(ratio) + 1
    spans = []                          # along and down: where each part is in the small one, and in the card
    for less, whole, end in ((small.width(), size.width(), layers[0].width()), (small.height(), size.height(), layers[0].height())):
        more, last = round((whole - less) * ratio), math.floor((less - 1) * ratio) - 1
        spans.append({'corner': ((0, near), (0, near)), 'far corner': ((near + 2, end), (near + 2 + more, end + more)),
                      'edge': ((0, edge), (0, edge)), 'far edge': ((last, end), (last + more, end + more)),
                      'middle': ((near, near + 1), (near, near + 2 + more)),
                      'inside': (None, (edge, last + more)), 'over': (None, (edge, near)), 'under': (None, (near + 2 + more, last + more))})
    steps = []
    for along, down in (('middle', 'over'), ('inside', 'middle'), ('middle', 'under'),
                        ('corner', 'corner'), ('far corner', 'corner'), ('corner', 'far corner'), ('far corner', 'far corner'),
                        ('middle', 'edge'), ('middle', 'far edge'), ('edge', 'middle'), ('far edge', 'middle')):
        (source_x, x), (source_y, y) = spans[0][along], spans[1][down]
        place = QRect(QPoint(x[0], y[0]), QPoint(x[1] - 1, y[1] - 1))
        if place.isEmpty():
            continue
        there = QRectF(at + place.topLeft(), place.size())
        pictures = [(there, ground)]
        if source_x and source_y:
            source = QRect(QPoint(source_x[0], source_y[0]), QPoint(source_x[1] - 1, source_y[1] - 1))
            pictures = []
            for layer in layers:
                part = layer.copy(source).scaled(place.size())
                if not part.isNull() and any(bytes(part.constBits())):
                    pictures.append((there.topLeft(), QPixmap.fromImage(part)))
        within = QRectF(there.x() / ratio, there.y() / ratio, there.width() / ratio, there.height() / ratio)
        steps.append((within.toAlignedRect(), pictures))
    return steps


def _fades(obj) -> bool:
    """A button brightens as the pointer comes onto it and dims as it is
    pressed, in a moment rather than at once; a panel doesn't."""
    return isinstance(obj, (QPushButton, QToolButton))


PRESS_SINK = 3.0                    # px a pressed button shrinks by, at most, along its longer side


class _Sink(QGraphicsEffect):
    """A pressed button gives under the finger: drawn as it painted itself (its light too), a touch
    smaller. Set only while it is pressed or easing back (_Light), and taken off after. Until
    0.1.53 the button drew itself into a picture from inside its own paint, which Qt can't do:
    pressed buttons lost their text, or showed a square behind the capsule."""

    def __init__(self, button: QWidget):
        super().__init__(button)
        self._button = button

    def scale(self) -> float:
        state = getattr(self._button, _LIGHT, None) or {}
        b = self._button
        return 1 - state.get('press', 0.0) * min(0.04, PRESS_SINK * 2 / max(b.width(), b.height(), 1))

    def draw(self, painter):
        scale = self.scale()
        if scale > 0.999:
            self.drawSource(painter)
            return
        image = self.sourcePixmap(Qt.LogicalCoordinates, QPoint(), QGraphicsEffect.NoPad)
        if image.isNull():
            return
        ratio = image.devicePixelRatio() or 1.0
        centre = QPointF(image.width() / ratio / 2, image.height() / ratio / 2)
        painter.save()
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.translate(centre)
        painter.scale(scale, scale)
        painter.translate(-centre)
        painter.drawPixmap(QPointF(0, 0), image)
        painter.restore()


def _sink(obj, on: bool) -> None:
    """Put a button's _Sink on as it is pressed, and take it off once it has eased back."""
    if not isinstance(obj, (QPushButton, QToolButton)):
        return
    effect = obj.graphicsEffect()
    if on and effect is None and motion_on():
        obj.setGraphicsEffect(_Sink(obj))
    elif not on and isinstance(effect, _Sink):
        obj.setGraphicsEffect(None)


def _paint_fade(obj, state: dict, painter: QPainter) -> bool:
    """The Frosted look's hover and press, over a button as it painted itself: a soft lightening
    under the pointer, a shade as it is pressed."""
    painter.setRenderHint(QPainter.Antialiasing)
    r = QRectF(obj.rect()).adjusted(1, 1, -1, -1)
    radius = getattr(obj, '_suite_light_radius', None)
    radius = min(8.0, r.height() / 2) if radius is None else radius
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    with mode_of(obj):
        dark = is_dark()
    hover, press = state['hover'], state['press']
    if hover > 0.01:
        painter.fillPath(path, QColor(255, 255, 255, int((22 if dark else 70) * hover)))
    if press > 0.01:
        painter.fillPath(path, QColor(0, 0, 0, int((40 if dark else 22) * press)))
    painter.end()
    return True


_lights_filter = None


def _lights() -> _Light:
    global _lights_filter
    if _lights_filter is None:
        _lights_filter = _Light()
    return _lights_filter


# --------------------------------------------------------------------------- animations

_running: set = set()          # animations under way, kept from Python's collector until they stop


def _keep(animation) -> None:
    """Hold an animation while it runs, and let it go once it stops, finished or not. Qt keeps an
    animation made with a parent until that parent goes, and the suite's windows live as long as
    their apps: each hover, tick and fade left one more behind (until 2026-10-26)."""
    _running.add(animation)

    def stopped(state, _=None) -> None:
        if state == QAbstractAnimation.State.Stopped:
            _running.discard(animation)
            try:
                animation.deleteLater()
            except RuntimeError:            # its widget went first, and took it along
                pass
    animation.stateChanged.connect(stopped)


def animate(animation) -> None:
    """Start an animation that is let go once it stops (_keep). One kept to be stopped later is
    stopped with stop_animation, as it may be gone by then."""
    _keep(animation)
    animation.start()


def stop_animation(animation) -> None:
    """Stop an animation if it is still there: the suite's are deleted once they stop."""
    if animation is None:
        return
    try:
        animation.stop()
    except RuntimeError:                    # gone already
        pass


# --------------------------------------------------------------------------- smooth scrolling

SCROLL_MS = 150              # a wheel notch's scroll glides this long (the next one picks it up from where it is)


_WHEEL_VALUES = (QSlider, QAbstractSpinBox, QComboBox)


def _on_a_scrolled_page(control: QWidget) -> bool:
    """Whether the wheel over this slider, number or drop-down is meant for the page under it: anywhere in
    Settings (its own window, or a page of the launcher), or on any page with more than fits."""
    parent = control
    while parent is not None:
        if parent.objectName() == 'settings':
            return True
        if isinstance(parent, QScrollArea) and parent.verticalScrollBar().maximum() > parent.verticalScrollBar().minimum():
            return True
        if parent.isWindow():
            return False
        parent = parent.parentWidget()
    return False


class _Wheels(QObject):
    """Every scroll area's mouse wheel, gliding: Qt jumps a notch's 60 px at once. The distance is
    Qt's own (lines a notch times the bar's step); only the getting there is animated. A touchpad's
    scrolling is smooth already and is left to Qt, as is Ctrl with the wheel (zoom), and anything
    with nothing to scroll that way - the wheel then goes on to what holds it, as it would."""

    def eventFilter(self, obj, event):
        if event.type() != QEvent.Wheel:
            return False
        if isinstance(obj, _WHEEL_VALUES):
            if not _on_a_scrolled_page(obj):
                return False
            # Skip the control's wheelEvent even after a click gave it focus.
            # Qt passes an ignored wheel to the parent with its original deltas.
            # An open combo's list has its own viewport and still scrolls.
            event.ignore()
            return True
        if not motion_on():
            return False
        area = obj.parent() if isinstance(obj, QWidget) else None
        if not isinstance(area, QAbstractScrollArea) or obj is not area.viewport():
            return False
        if not event.pixelDelta().isNull() or event.modifiers() & Qt.ControlModifier:
            return False
        delta = event.angleDelta()
        sideways = abs(delta.x()) > abs(delta.y()) or bool(event.modifiers() & Qt.ShiftModifier)
        notches = (delta.x() or delta.y() if sideways else delta.y()) / 120
        if not notches:
            return False
        if isinstance(area, QAbstractItemView) and _by_pixel(area):
            area.updateGeometries()                 # its bar's step a row's height now, not 1
        bar = area.horizontalScrollBar() if sideways else area.verticalScrollBar()
        if bar is None or bar.maximum() <= bar.minimum():
            return False
        glide = getattr(bar, '_suite_glide', None)
        start = bar.value()
        target = glide['to'] if glide and glide['running'] else start
        step = QApplication.wheelScrollLines() * bar.singleStep()
        target = max(bar.minimum(), min(bar.maximum(), round(target - notches * step)))
        if target == start and not (glide and glide['running']):
            return False                            # at its end already: as Qt leaves it
        _glide_bar(bar, target)
        event.accept()
        return True


def _by_pixel(view: QAbstractItemView) -> bool:
    """A list or table scrolled by the pixel, so a glide doesn't step a row at a time (a notch still
    goes three rows, as before). True if it wasn't yet."""
    changed = False
    if view.verticalScrollMode() != QAbstractItemView.ScrollPerPixel:
        view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        changed = True
    if view.horizontalScrollMode() != QAbstractItemView.ScrollPerPixel:
        view.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        changed = True
    return changed


def _glide_bar(bar, target: int) -> None:
    """Scroll a bar to target, easing out - stopping if anything else moves it meanwhile (the bar
    dragged, a jump to an item)."""
    glide = getattr(bar, '_suite_glide', None)
    if glide is None:
        glide = bar._suite_glide = {'running': False, 'to': bar.value(), 'set': None, 'animation': None}
        bar.sliderPressed.connect(lambda: stop_animation(glide['animation']))
    stop_animation(glide['animation'])
    animation = QVariantAnimation(bar)
    animation.setDuration(SCROLL_MS)
    animation.setStartValue(float(bar.value()))
    animation.setEndValue(float(target))
    animation.setEasingCurve(QEasingCurve.OutCubic)
    glide.update(running=True, to=target, set=bar.value(), animation=animation)

    def step(value):
        if bar.value() != glide['set']:
            animation.stop()                        # moved elsewhere meanwhile
            return
        glide['set'] = round(value)
        bar.setValue(glide['set'])

    def stopped(state, _=None):
        if state == QAbstractAnimation.State.Stopped:
            glide['running'] = False
    animation.valueChanged.connect(step)
    animation.stateChanged.connect(stopped)
    _keep(animation)
    animation.start()


_wheels_filter = None


def _wheels() -> _Wheels:
    global _wheels_filter
    if _wheels_filter is None:
        _wheels_filter = _Wheels()
    return _wheels_filter


def _ui_effects() -> None:
    """Qt's own animations - menus and drop-down lists sliding open, tooltips fading - with the
    suite's: on while Animations is on."""
    on = motion_on()
    for effect in (Qt.UI_General, Qt.UI_AnimateMenu, Qt.UI_FadeMenu, Qt.UI_AnimateCombo, Qt.UI_AnimateTooltip,
                   Qt.UI_FadeTooltip):
        QApplication.setEffectEnabled(effect, on)


def fade_in(widget: QWidget, ms: int = QUICK, window: bool = False) -> None:
    """Fade a widget in: a window by its opacity, a page inside one by an opacity effect (left
    alone if it holds video or OpenGL, which such effects break). Not when animations are off."""
    if not motion_on():
        return
    if window:
        widget.setWindowOpacity(0.0)
        animation = QPropertyAnimation(widget, b'windowOpacity', widget)
    else:
        if widget.graphicsEffect() is not None or _holds_video(widget):
            return
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.0)
        widget.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b'opacity', widget)
        animation.finished.connect(lambda: widget.setGraphicsEffect(None))
    animation.setDuration(ms)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    _keep(animation)
    animation.start()


def _open(window: QWidget) -> None:
    """A frameless window opening: it fades in."""
    if motion_on():
        fade_in(window, 170, window=True)


def _animate_parts(window: QWidget) -> None:
    """Once per window part: its stacked pages fade in as they change, its check boxes tick
    smoothly, and its buttons fade their hover and press."""
    for stack in window.findChildren(QStackedWidget):
        if not stack.property('_suite_fades'):
            stack.setProperty('_suite_fades', True)
            stack.currentChanged.connect(lambda _, s=stack: s.isVisible() and s.currentWidget() is not None
                                         and _page_in(s.currentWidget()))
    for box in window.findChildren(QCheckBox):
        if not box.property('_suite_ticks'):
            box.setProperty('_suite_ticks', True)
            box.toggled.connect(lambda on, b=box: _tick(b, on))
            box.installEventFilter(_lights())
    for kind in (QPushButton, QToolButton, QLineEdit):
        for widget in window.findChildren(kind):
            _light(widget)
    for card in window.findChildren(QFrame):
        if not isinstance(card, (QLabel, QAbstractScrollArea, QStackedWidget)) and not card.property('_suite_kept') \
                and not card.testAttribute(_BARE):
            card.setProperty('_suite_kept', True)
            card.installEventFilter(_lights())
    for view in window.findChildren(QAbstractItemView):
        _by_pixel(view)
    for bar in window.findChildren(QProgressBar):
        if not bar.property('_suite_glides'):
            bar.setProperty('_suite_glides', True)
            _glide_progress(bar)


def _page_in(page: QWidget) -> None:
    """A page coming up in a stack: its sections rise into place one after another (or, without
    any, it fades in)."""
    if not motion_on():
        return
    sections = _sections(page)
    if sections:
        stagger_in(sections)
    else:
        fade_in(page)


def _tick(box: QCheckBox, on: bool) -> None:
    if not box.isVisible() or not motion_on():
        return
    animation = QVariantAnimation(box)
    start = box.property(_TICK)
    animation.setStartValue(float(start) if start is not None else (0.0 if on else 1.0))
    animation.setEndValue(1.0 if on else 0.0)
    animation.setDuration(QUICK)
    animation.setEasingCurve(QEasingCurve.OutCubic)

    def step(value):
        box.setProperty(_TICK, float(value))
        box.update()

    def done():
        box.setProperty(_TICK, None)
        box.update()
    animation.valueChanged.connect(step)
    animation.finished.connect(done)
    _keep(animation)
    animation.start()


def _holds_video(widget: QWidget) -> bool:
    """Whether a widget is, or holds, video or OpenGL, which graphics effects break."""
    kinds = ('QOpenGLWidget', 'QVideoWidget', 'QQuickWidget')
    return any(w.inherits(kind) for w in (widget, *widget.findChildren(QWidget)) for kind in kinds)


class _Rise(QGraphicsEffect):
    """A part of a window coming in: drawn faint, and a little below where it is, nearer and
    clearer as step goes from 0 to 1. Only drawn so: the part itself never moves, so its layout
    and the pointer's aim are left alone."""

    def __init__(self, parent, by: int):
        super().__init__(parent)
        self.step = 0.0
        self.by = by
        self._shot = None       # the part as it looks, drawn once for its whole rise

    def boundingRectFor(self, rect):
        return rect.adjusted(0, 0, 0, self.by)

    def draw(self, painter):
        if self.step >= 1.0:
            self._shot = None
            self.drawSource(painter)
            return
        # The part is drawn once and that picture moved: drawing it anew each frame laid out all
        # its words again every frame, and a window's sections rising took a fifth of the windows'
        # thread as it opened on a laptop (2026-12-20). A part changing meanwhile shows so at the
        # end of its rise, a few frames later; one that changes size is drawn again.
        size = self.sourceBoundingRect(Qt.LogicalCoordinates).size().toSize()
        pixmap = self._shot
        if pixmap is None or pixmap.isNull() or (pixmap.deviceIndependentSize().toSize() != size):
            pixmap = self._shot = self.sourcePixmap(Qt.LogicalCoordinates, QPoint(), QGraphicsEffect.NoPad)
        painter.save()
        painter.setOpacity(painter.opacity() * self.step)
        painter.drawPixmap(QPointF(0, self.by * (1.0 - self.step)), pixmap)
        painter.restore()


_STAGGER_GAP = 16       # ms between one part's rising and the next's
_STAGGER_MOST = 4       # parts after this many come in with the last


def stagger_in(widgets, by: int = 8, ms: int = QUICK) -> None:
    """Parts of a window coming in one after another: each fades in as it rises the last few
    pixels into place. Not when animations are off, nor for a part with video or an effect of
    its own."""
    if not motion_on():
        return
    for index, widget in enumerate(widgets):
        if widget.graphicsEffect() is not None or _holds_video(widget):
            continue
        effect = _Rise(widget, by)
        widget.setGraphicsEffect(effect)
        rise = QVariantAnimation(widget)
        rise.setDuration(ms)
        rise.setStartValue(0.0)
        rise.setEndValue(1.0)
        rise.setEasingCurve(QEasingCurve.OutCubic)

        def step(value, e=effect):
            e.step = float(value)
            e.update()

        def done(w=widget, e=effect):
            try:
                if w.graphicsEffect() is e:
                    w.setGraphicsEffect(None)
            except RuntimeError:                    # gone meanwhile
                pass
        rise.valueChanged.connect(step)
        rise.finished.connect(done)
        sequence = QSequentialAnimationGroup(widget)
        sequence.addPause(_STAGGER_GAP * min(index, _STAGGER_MOST))
        sequence.addAnimation(rise)
        _keep(sequence)
        sequence.start()


def _sections(root: QWidget) -> list:
    """The panels a page is made of (QFrame#section), as they show."""
    return [w for w in root.findChildren(QFrame, 'section') if w.isVisibleTo(root)][:12]


def _settle_in(window: QWidget) -> None:
    """A framed window opening: its sections - or else the parts it is made of - rise into place
    one after another."""
    if not motion_on():
        return
    root = window.centralWidget() if isinstance(window, QMainWindow) else window
    if root is None:
        return
    parts = _sections(root) or [w for w in root.findChildren(QWidget, options=Qt.FindDirectChildrenOnly)
                                if w.isVisibleTo(window) and not w.isWindow()
                                and not isinstance(w, (QStatusBar, QMenuBar, QToolBar))]
    if 0 < len(parts) <= 12:
        stagger_in(parts)


def fade_out(window: QWidget, then=None, ms: int = QUICK) -> QPropertyAnimation | None:
    """Close a frameless window softly: it fades away, then then() (else it hides). At once when
    animations are off. Returns the fading, which stopping (as the window is wanted again) leaves
    the window up - its opacity is then for the caller to put back - or None."""
    finish = then or window.hide
    if getattr(window, '_suite_closing', False):
        return None
    if not motion_on() or not window.isVisible():
        finish()
        return None
    window._suite_closing = True
    fade = QPropertyAnimation(window, b'windowOpacity', window)
    fade.setDuration(ms)
    fade.setStartValue(window.windowOpacity())
    fade.setEndValue(0.0)
    fade.setEasingCurve(QEasingCurve.InCubic)

    def done():
        window._suite_closing = False
        finish()
        try:
            window.setWindowOpacity(1.0)            # ready to be shown again
        except RuntimeError:
            pass
    fade.finished.connect(done)
    _keep(fade)
    fade.start()
    return fade


def _glide_progress(bar: QProgressBar) -> None:
    """A progress bar's fill glides to each new value rather than jumping - forward, that is: one
    going back, or busy (no range), or hidden, goes at once. Meanwhile value() says where the fill
    is, on its way."""
    state = {'shown': bar.value(), 'own': False, 'moving': None}

    def put(value: int) -> None:
        state['own'] = True
        bar.setValue(value)
        state['own'] = False
        state['shown'] = value

    def changed(value: int) -> None:
        if state['own']:
            return
        stop_animation(state['moving'])
        start = state['shown']
        if not motion_on() or not bar.isVisible() or bar.maximum() <= bar.minimum() or value <= start \
                or start < bar.minimum():
            state['shown'] = value
            return
        put(start)
        glide = QVariantAnimation(bar)
        glide.setDuration(GENTLE)
        glide.setStartValue(float(start))
        glide.setEndValue(float(value))
        glide.setEasingCurve(QEasingCurve.OutCubic)
        glide.valueChanged.connect(lambda v: put(int(round(v))))
        state['moving'] = glide
        _keep(glide)
        glide.start()
    bar.valueChanged.connect(changed)
