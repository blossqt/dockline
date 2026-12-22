"""Timers that ring until they are answered.

When a timer widget's time is up it calls ring(): a ringtone plays on a loop and a card comes up
by the widget, glass like its other cards, saying what ended and offering what comes next (the
Pomodoro's next phase, the timer's "Again"). Two steps, as the user asked (2026-12-07): a click on the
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


VOLUME = 40                        # percent, Settings > General > Timers (cfg alarm_volume)


def gain(volume: float) -> float:
    """How loud a volume in percent plays the ringtone: on a loudness curve, as Windows' own sliders
    feel, so 40% sounds about half as loud as 100% rather than barely quieter."""
    return max(0.0, min(1.0, volume / 100.0)) ** 2


def scaled(source: str, volume: float, into: str) -> str:
    """The ringtone at a volume, as a WAV file written once beside Dockline's settings. Windows plays
    it at the speakers' own volume; this is how much of that it takes. The original if it can't be
    read (not plain PCM)."""
    import array
    import wave
    target = os.path.join(into, f'ringtone-{round(volume)}.wav')
    if os.path.isfile(target):
        return target
    try:
        with wave.open(source, 'rb') as reader:
            params = reader.getparams()
            frames = reader.readframes(params.nframes)
        width = params.sampwidth
        factor = gain(volume)
        if width == 1:                                       # unsigned 8-bit
            data = bytes(max(0, min(255, round((b - 128) * factor + 128))) for b in frames)
        elif width in (2, 4):
            samples = array.array('h' if width == 2 else 'i', frames)
            top = 2 ** (8 * width - 1) - 1
            for i, value in enumerate(samples):
                samples[i] = max(-top - 1, min(top, round(value * factor)))
            data = samples.tobytes()
        elif width == 3:
            out = bytearray(len(frames))
            for i in range(0, len(frames) - 2, 3):
                value = int.from_bytes(frames[i:i + 3], 'little', signed=True)
                out[i:i + 3] = max(-2 ** 23, min(2 ** 23 - 1, round(value * factor))).to_bytes(3, 'little', signed=True)
            data = bytes(out)
        else:
            return source
        os.makedirs(into, exist_ok=True)
        for old in os.listdir(into):                         # one volume kept: the last one chosen
            if old.startswith('ringtone-') and old.endswith('.wav'):
                try:
                    os.remove(os.path.join(into, old))
                except OSError:
                    pass
        with wave.open(target + '.part', 'wb') as writer:
            writer.setparams(params)
            writer.writeframes(data)
        os.replace(target + '.part', target)
        return target
    except (OSError, EOFError, wave.Error, ValueError):
        return source


def _sound_file() -> str:
    path = ringtone()
    if not path:
        return ''
    from .config import folder
    return scaled(path, VOLUME, str(folder() / 'sounds'))


def _play(on: bool, loop: bool = True) -> None:
    """The ringtone at VOLUME on a loop (or once, as Settings' preview), or silence. Windows plays it on
    the default speakers or headphones, as Dockline's own sound in its volume mixer."""
    import winsound
    if not on:
        winsound.PlaySound(None, 0)
        return
    flags = winsound.SND_ASYNC | (winsound.SND_LOOP if loop else 0)
    if VOLUME <= 0:
        winsound.PlaySound(None, 0)
        return
    path = _sound_file()
    if path:
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_NODEFAULT | flags)
    else:
        winsound.PlaySound(FALLBACK, winsound.SND_ALIAS | flags)


def set_volume(volume: int) -> None:
    """Settings' slider moved: a ringing alarm takes the new volume at once."""
    global VOLUME
    VOLUME = max(0, min(100, int(volume)))
    if _sounding:
        try:
            play(True)
        except (RuntimeError, OSError, ImportError):
            pass


def preview() -> None:
    """Settings' Play: the ringtone once at the chosen volume (unless an alarm is ringing)."""
    if not _sounding:
        try:
            _play(True, loop=False)
        except (RuntimeError, OSError, ImportError):
            pass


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
    global VOLUME
    VOLUME = int(tile.dock.cfg.get('alarm_volume', VOLUME))
    _ringing[tile] = card
    _heard.discard(tile)
    _resound()
    dock = tile.dock
    dock.alert()                                # a hidden dock comes out, and stays while it rings (busy)
    if not dock.testing:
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
