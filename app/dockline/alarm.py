"""Timers that ring until they are answered.

When a timer widget's time is up it calls ring(): a ringtone plays on a loop and a card comes up
by the widget, glass like its other cards, saying what ended and offering what comes next (the
Pomodoro's next phase, the timer's "Again"). Two steps, as H asked (2026-12-07): a click on the
card (or on the ringing widget) stops the ringing, and the card stays; nothing goes on until one
of its buttons is pressed, which closes it and does what it says. Clicking elsewhere does not close
it. Several can ring at once (the timer and the Pomodoro ending together): one sound plays while
any is still unheard.

Every widget that keeps time goes through here, so each of them rings the same way."""

from __future__ import annotations

import os
from typing import Callable, NamedTuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .card import Card

# Windows' own alarm and ring tones (Clock's "Alarm" and "Ring"), first one found
RINGTONES = ('Alarm01.wav', 'Ring01.wav', 'Alarm02.wav', 'Ring02.wav')
FALLBACK = 'SystemExclamation'      # a sound every Windows has, if its Media folder lacks those


class Answer(NamedTuple):
    label: str
    then: Callable[[], None] | None = None
    primary: bool = False


def ringtone() -> str:
    media = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'Media')
    for name in RINGTONES:
        path = os.path.join(media, name)
        if os.path.isfile(path):
            return path
    return ''


def _play(on: bool) -> None:
    """The ringtone on a loop, or silence. Windows plays it on the default speakers or headphones."""
    import winsound
    if not on:
        winsound.PlaySound(None, 0)
        return
    path = ringtone()
    if path:
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP
                           | winsound.SND_NODEFAULT)
    else:
        winsound.PlaySound(FALLBACK, winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_LOOP)


play = _play                       # tests listen here instead
_ringing: dict = {}                # tile -> its AlarmCard, until answered
_heard: set = set()                # tiles whose ringing was clicked quiet, still waiting for an answer
_sounding = False


def _sound(on: bool) -> None:
    global _sounding
    if on != _sounding:
        _sounding = on
        try:
            play(on)
        except (RuntimeError, OSError, ImportError):
            pass


def _resound() -> None:
    _sound(any(tile not in _heard for tile in _ringing))


def ringing(tile=None) -> bool:
    """Waiting for an answer (still sounding, or clicked quiet)."""
    return bool(_ringing) if tile is None else tile in _ringing


def sounding(tile) -> bool:
    return tile in _ringing and tile not in _heard


def hush(tile) -> None:
    """Heard: the widget's ringing stops; its card stays for the answer."""
    if tile in _ringing and tile not in _heard:
        _heard.add(tile)
        _resound()
        tile.update()


def ring(tile, title: str, line: str, answers: list[Answer]) -> None:
    """Ring for a widget until one of answers is pressed; a widget ringing again replaces its card."""
    stop(tile)
    if tile.card is not None:                   # its own card, if open, gives way to this one
        try:
            tile.card.close()
        except RuntimeError:
            pass
    content = QWidget()
    layout = QVBoxLayout(content)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(12)
    heading = QLabel(title)
    heading.setObjectName('title')
    heading.setWordWrap(True)
    layout.addWidget(heading)
    if line:
        words = QLabel(line)
        words.setObjectName('sub')
        words.setWordWrap(True)
        layout.addWidget(words)
    row = QHBoxLayout()
    row.setSpacing(8)
    for answer in answers:
        button = QPushButton(answer.label)
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.NoFocus)
        if answer.primary:
            button.setObjectName('primary')
        button.pressed.connect(lambda: hush(tile))        # the press itself is the click that quiets it
        button.clicked.connect(lambda _=False, a=answer: _answered(tile, a))
        row.addWidget(button)
    layout.addLayout(row)
    card = AlarmCard(tile, content, 300)
    _ringing[tile] = card
    _heard.discard(tile)
    _resound()
    dock = tile.dock
    if not dock.testing:
        dock.alert()                            # a hidden dock comes out, and stays while it rings (busy)
        card.open()
    tile.update()


def _answered(tile, answer: Answer) -> None:
    stop(tile)
    if answer.then is not None:
        answer.then()
    tile.update()


def stop(tile) -> None:
    """The widget stops ringing (answered, reset, or taken off the dock)."""
    card = _ringing.pop(tile, None)
    _heard.discard(tile)
    if card is not None:
        try:
            card.close()
        except RuntimeError:
            pass
    _resound()


def clicked(tile) -> None:
    """The ringing widget was clicked on the dock: quiet, and its card back in front."""
    hush(tile)
    card = _ringing.get(tile)
    if card is not None and not tile.dock.testing:
        try:
            card.raise_()
        except RuntimeError:
            pass


class AlarmCard(Card):
    """The widget's card, but staying until it is answered: not closed by a click elsewhere, kept above
    other windows (a full-screen game too), and shown without taking the keyboard from what is typed in."""
    FLAGS = Qt.Tool | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint | Qt.WindowStaysOnTopHint
    TAKES_FOCUS = False

    def __init__(self, tile, content, width=300):
        super().__init__(tile, content, width)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

    def _anchor_y(self, height: int, screen) -> int:
        """Above (or below) where the dock rests, even while it is tucked away or hidden for a game."""
        dock = self.tile.dock
        rest = dock.resting
        if rest.isNull():
            return super()._anchor_y(height, screen)
        y = rest.bottom() + 1 + 8 if dock.edge == 'top' else rest.top() - height - 8
        from . import look as L
        return max(screen.top() + L.MARGIN, min(y, screen.bottom() - L.MARGIN - height))

    def mousePressEvent(self, event):
        hush(self.tile)
        super().mousePressEvent(event)

    def closeEvent(self, event):
        if _ringing.get(self.tile) is self:      # closed by Windows, not answered
            _ringing.pop(self.tile, None)
            _heard.discard(self.tile)
            _resound()
        super().closeEvent(event)

    def let_go(self) -> None:
        self.tile.update()
