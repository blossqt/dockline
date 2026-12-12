"""One dock per display, as Windows' "Show my taskbar on all displays" says: the main display's dock
has the widgets and Settings; the others have Start, their apps and the clock."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QGuiApplication

from . import win
from .dock import Dock


class Docks(QObject):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.main = Dock(cfg)
        self.extra: dict[str, Dock] = {}
        self.timer = QTimer(self)                 # Windows' setting changed, or a display came or went
        self.timer.setInterval(4000)
        self.timer.timeout.connect(self.check)

    def check(self) -> None:
        self.sync()
        sweep()

    def all(self) -> list[Dock]:
        return [self.main, *self.extra.values()]

    def start(self) -> None:
        self.main.start()
        self.sync()
        self.timer.start()
        app = QGuiApplication.instance()
        app.screenAdded.connect(lambda _: QTimer.singleShot(600, self.displays_changed))
        app.screenRemoved.connect(lambda _: QTimer.singleShot(0, self.displays_changed))
        app.primaryScreenChanged.connect(lambda _: QTimer.singleShot(0, self.displays_changed))

    def displays_changed(self) -> None:
        """A monitor turned off or on: every dock lets go of what it showed off its bar, then each
        display gets its dock."""
        for dock in self.all():
            dock.screens_changed()
        self.sync()
        sweep()

    def sync(self) -> None:
        """The main dock on Windows' main display - whichever that is now: with the main monitor turned
        off, Windows makes another one main, and the full dock goes there - and a second dock on each
        other display."""
        enabled, _ = win.taskbar_settings()
        primary = QGuiApplication.primaryScreen()
        if primary is None:
            return
        screens = {s.name(): s for s in QGuiApplication.screens()}
        want = {name: s for name, s in screens.items() if s is not primary} if enabled else {}
        for name in list(self.extra):                # first the second docks that no longer belong, so
            if name not in want or self.extra[name].target_screen is not want[name] \
                    or not self.extra[name].screen_alive():                 # the main one finds the room free
                self.extra.pop(name).dispose()
        if self.main.target_screen is not primary or not self.main.screen_alive():
            self.main.move_to(primary)
        for name, screen in want.items():
            if name not in self.extra:
                dock = Dock(self.cfg, screen=screen, main=False)
                self.extra[name] = dock
                dock.multi = True
                dock.start()
        multi = bool(self.extra)
        self.main.others = list(self.extra.values())
        for dock in self.all():
            if dock.multi != multi:
                dock.multi = multi
                for tile in dock.tiles:
                    if tile.ID == 'apps':
                        tile.refresh()

    def stop(self) -> None:
        self.timer.stop()
        for dock in self.all():
            dock.stop()


def sweep() -> None:
    """Any magnified icons, dragged icon or previews whose apps strip has gone (with its dock)
    are closed: left over, they stayed frozen on screen."""
    from PySide6.QtWidgets import QApplication
    from . import rescale
    from .motion import Lift, Magnifier
    from .previews import Previews
    for window in QApplication.topLevelWidgets():
        if isinstance(window, (Magnifier, Lift, Previews)) and not rescale.alive(getattr(window, 'strip', None)):
            if isinstance(window, Previews):
                try:
                    window.drop_thumbs()
                except Exception:
                    pass
            window.hide()
            window.deleteLater()
