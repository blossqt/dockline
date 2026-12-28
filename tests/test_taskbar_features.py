"""Dockline 0.2.0's taskbar features, with stand-ins: no real windows are touched, nothing is started.

    python tests\test_taskbar_features.py
"""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))

from PySide6.QtCore import QMimeData, QUrl            # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel    # noqa: E402
from PySide6.QtCore import QRectF                    # noqa: E402
from PySide6.QtGui import QColor                     # noqa: E402
from PySide6.QtWidgets import QWidget                # noqa: E402

from dockline import ai, shortcuts, win                # noqa: E402
from dockline.config import Config                     # noqa: E402

APP = QApplication.instance() or QApplication([])
SYSTEM_PINS = Path(os.environ.get('ProgramData', r'C:\ProgramData')) / 'Microsoft' / 'Windows' / 'Start Menu' / 'Programs'


def some_shortcut() -> Path:
    """A real shortcut to a program on this PC, to copy."""
    for path in sorted(SYSTEM_PINS.rglob('*.lnk')):
        if shortcuts.program_of(str(path)):
            return path
    raise unittest.SkipTest('no program shortcut found')


class Temp(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='dockline-test-'))
        self.saved_appdata = os.environ.get('APPDATA')
        os.environ['APPDATA'] = str(self.folder)

    def tearDown(self):
        if self.saved_appdata is not None:
            os.environ['APPDATA'] = self.saved_appdata
        shutil.rmtree(self.folder, ignore_errors=True)


class ShortcutTests(Temp):
    def test_reads_target_and_arguments(self):
        source = some_shortcut()
        found = shortcuts.read(str(source))
        self.assertTrue(found.target.lower().endswith('.exe'), found)
        self.assertTrue(os.path.exists(found.target), found)

    def test_plain_paths_are_their_own_target(self):
        self.assertEqual(shortcuts.read(r'C:\x\y.exe').target, r'C:\x\y.exe')
        self.assertEqual(shortcuts.program_of(r'C:\x\y.txt'), '')

    def test_explorer_pin(self):
        empty = self.folder / 'File Explorer.lnk'
        empty.write_bytes(b'\0' * 10)
        self.assertEqual(shortcuts.program_of(str(empty)), shortcuts.EXPLORER.lower())

    def test_taskbar_pins_and_keep(self):
        pins = shortcuts.pins_folder()
        pins.mkdir(parents=True)
        source = some_shortcut()
        shutil.copy(source, pins / 'B app.lnk')
        shutil.copy(source, pins / 'A app.lnk')
        (pins / 'desktop.ini').write_text('x')
        found = shortcuts.taskbar_pins()
        self.assertEqual([Path(p).name for p in found], ['A app.lnk', 'B app.lnk'])
        kept = shortcuts.keep(found[0])
        self.assertTrue(kept.startswith(str(self.folder / 'Dockline' / 'Pins')), kept)
        self.assertEqual(shortcuts.keep(kept), kept)               # already kept: as it is
        self.assertEqual(shortcuts.keep(found[0]), kept)           # the same file again: the same copy

    def test_quote(self):
        self.assertEqual(shortcuts.quote('a.txt'), 'a.txt')
        self.assertEqual(shortcuts.quote(r'C:\My files\a.txt'), r'"C:\My files\a.txt"')


class DockTests(Temp):
    def setUp(self):
        super().setUp()
        self.real_windows = win.app_windows
        win.app_windows = lambda pid: []                       # no real windows in the strip

    def tearDown(self):
        win.app_windows = self.real_windows
        super().tearDown()

    def make(self):
        from dockline.dock import Dock
        cfg = Config(None)
        cfg['widgets'] = ['start', 'apps', 'language', 'clock']
        return Dock(cfg, testing=True)

    def apps(self, dock):
        return next(t for t in dock.tiles if t.ID == 'apps')

    def test_import_pins_once_and_without_doubles(self):
        pins = shortcuts.pins_folder()
        pins.mkdir(parents=True)
        source = some_shortcut()
        shutil.copy(source, pins / 'Tool.lnk')
        dock = self.make()
        self.assertEqual(dock.import_taskbar_pins(), 1)
        self.assertTrue(dock.cfg['pins_imported'])
        self.assertEqual(dock.import_taskbar_pins(), 0)          # already there
        self.assertEqual(len(dock.cfg['pinned']), 1)

    def test_windows_join_their_shortcut_pin(self):
        source = some_shortcut()
        program = shortcuts.read(str(source)).target
        dock = self.make()
        dock.cfg['pinned'] = [str(source)]
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, program), win.Window(102, 'Two', 7, program),
                                       win.Window(103, 'Other', 8, r'C:\other\other.exe')]
        tile = self.apps(dock)
        tile.refresh()
        self.assertEqual(len(tile.groups), 2, [g.path for g in tile.groups])
        self.assertEqual(tile.groups[0].path, str(source))
        self.assertEqual([w.hwnd for w in tile.groups[0].windows], [101, 102])

    def test_drop_opens_files_in_the_app_and_pins_programs(self):
        source = some_shortcut()
        program = shortcuts.read(str(source)).target
        dock = self.make()
        dock.cfg['pinned'] = [str(source)]
        tile = self.apps(dock)
        tile.refresh()
        started = []
        real = win.shell_open
        win.shell_open = lambda prog, line='', folder=None: started.append((prog.lower(), line)) or True
        try:
            self.assertTrue(tile.open_with(tile.groups[0], [r'C:\My files\a.txt', r'C:\b.txt']))
        finally:
            win.shell_open = real
        self.assertEqual(started[0][0], program.lower())
        self.assertTrue(started[0][1].endswith(r'"C:\My files\a.txt" C:\b.txt'), started)
        self.assertTrue(tile.all_programs([r'C:\a.exe', r'C:\b.lnk']))
        self.assertFalse(tile.all_programs([r'C:\a.exe', r'C:\b.txt']))
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(r'C:\a b\c.txt')])
        self.assertEqual(tile.dragged_files(mime), [r'C:\a b\c.txt'])

    def test_app_menu_has_only_the_app(self):
        from PySide6.QtWidgets import QMenu
        source = some_shortcut()
        program = shortcuts.read(str(source)).target
        dock = self.make()
        dock.cfg['pinned'] = [str(source)]
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, program)]
        tile = self.apps(dock)
        tile.refresh()
        tile.resize(tile.sizeHint())
        centre = tile.rects()[0].center().toPoint()
        self.assertTrue(tile.owns_menu(centre))
        menu = QMenu()
        tile.menu(menu, centre)
        words = [a.text() for a in menu.actions() if not a.isSeparator()]
        self.assertEqual(words, [source.stem, 'Run as administrator', 'Open file location', 'Unpin from dock',
                                 'Close window', 'End task'])
        self.assertFalse(tile.owns_menu(centre + type(centre)(tile.width() + 50, 0)))

    def test_media_card_scrolls_through_sources(self):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        dock = self.make()
        dock.cfg['widgets'] = ['media']
        dock.rebuild()
        tile = next(t for t in dock.tiles if t.ID == 'media')
        self.assertEqual(tile.width(), tile.height())              # a small button now
        tile.click(tile.rect().center())
        carousel = tile.carousel
        self.assertFalse(carousel.isWindow())                     # never a blank window of its own, even for a moment
        self.assertFalse(tile.empty.isWindow())
        self.assertEqual([p.session.app for p in carousel.pages], ['Music', 'Browser'])
        wheel = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(), QPoint(0, -120), Qt.NoButton,
                            Qt.NoModifier, Qt.NoScrollPhase, False)
        carousel.wheelEvent(wheel)
        self.assertEqual(carousel.index, 1)
        carousel.wheelEvent(wheel)
        self.assertEqual(carousel.index, 1)                        # the last one stays
        self.assertFalse(carousel.pages[1].buttons['next'].isEnabled())
        tile.card.close()

    def test_clock_card_shows_seconds(self):
        """The clock's card has the time with seconds, kept current while it is open."""
        dock = self.make()
        tile = next(t for t in dock.tiles if t.ID == 'clock')
        tile.click(tile.rect().center())
        self.assertRegex(tile.big.text(), r'^\d{1,2}:\d\d:\d\d [AP]M$')
        self.assertTrue(tile.seconds.isActive())
        self.assertLessEqual(tile.seconds.remainingTime(), 1005)
        dock.cfg['clock24'] = True
        tile.next_second()
        self.assertRegex(tile.big.text(), r'^\d\d:\d\d:\d\d$')
        tile.card.close()
        tile.card_closed()
        self.assertIsNone(tile.big)
        self.assertFalse(tile.seconds.isActive())

    def test_closed_card_is_deleted_by_qt_alone(self):
        import shiboken6
        from dockline.card import Card
        dock = self.make()
        tile = next(t for t in dock.tiles if t.ID == 'clock')
        tile.click(tile.rect().center())
        card = tile.card
        tile.card = None                                       # the tile lets go, as card_closed does
        card.close()
        self.assertIn(card, Card.closing)                     # still held: Python can't free it
        self.assertTrue(shiboken6.isValid(card))
        for _ in range(5):
            APP.processEvents()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertFalse(shiboken6.isValid(card))             # Qt deleted it, from its own loop
        Card.release_closed()
        self.assertNotIn(card, Card.closing)

    def test_magnified_apps_follow_the_dock(self):
        """The magnifier's layer was placed once, as it showed: with the dock still sliding up, or
        widening later, the grown icons ran past its top edge and were cut off."""
        from dockline import motion
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, r'C:\a\one.exe'),
                                       win.Window(102, 'Two', 8, r'C:\b\two.exe')]
        dock = self.make()
        dock.show()
        tile = self.apps(dock)
        tile.refresh()
        dock.layout().activate()
        layer = motion.Magnifier(tile)
        tile._magnifier = layer
        layer.follow(0.5)
        self.assertTrue(layer.isVisible())

        def expected():
            side, up = layer.margin()
            corner = tile.mapToGlobal(tile.rect().topLeft())
            return (corner.x() - side, corner.y() - up)

        self.assertEqual((layer.x(), layer.y()), expected())
        dock.move(dock.x() + 37, dock.y() - 23)                # the dock slides up and along
        for _ in range(3):
            APP.processEvents()
        self.assertEqual((layer.x(), layer.y()), expected())
        layer.step()                                            # and each frame keeps it there
        self.assertEqual((layer.x(), layer.y()), expected())
        layer.drop()
        dock.hide()

    def test_open_tray_keeps_the_dock(self):
        """Auto-hide: the pointer away from the dock - in Windows' hidden-icons panel - and the dock
        stays while that panel is open; it goes as before once the panel has closed."""
        import time as clock
        from unittest import mock
        from PySide6.QtCore import QPoint
        from dockline import dock as dock_module, veil
        dock = self.make()
        dock.show()
        far = QPoint(dock.x() + dock.width() // 2, dock.y() - 400)          # well above it: in the tray panel
        tray = [4242]
        with mock.patch.object(dock_module.QCursor, 'pos', staticmethod(lambda: far)),                 mock.patch.object(veil, 'panel_window', lambda: tray[0]),                 mock.patch.object(dock, 'autohide', lambda: True),                 mock.patch.object(dock, 'keep_in_place', lambda: None),                 mock.patch.object(dock, 'slide', lambda coming, then=None: setattr(dock, 'slid', coming)):
            dock.testing = False                                   # tray_open looks only in a real dock
            try:
                for _ in range(3):
                    dock.watch_pointer()
                    dock.away_since = clock.monotonic() - 1 if dock.away_since else None
                self.assertFalse(dock.tucked)
                tray[0] = 0                                        # a click elsewhere closed the panel
                dock.watch_pointer()
                dock.away_since = clock.monotonic() - 1
                dock.watch_pointer()
                self.assertTrue(dock.tucked)
            finally:
                dock.testing = True
        dock.hide()

    def test_settings_export_and_import(self):
        from dockline import config
        source = some_shortcut()
        kept = shortcuts.keep(str(source))                       # a pin Dockline keeps in its Pins folder
        cfg = Config(None)
        cfg['pinned'] = [kept, r'C:\Tools\tool.exe']
        cfg['widgets'] = ['start', 'apps', 'clock']
        cfg['look'] = 'midnight'
        cfg['taskbar_saved'] = 3
        out = self.folder / 'export.json'
        config.export_settings(cfg, out)
        Path(kept).unlink()                                       # a new PC: the Pins folder is empty
        fresh = Config(None)
        config.import_settings(fresh, out)
        self.assertEqual(fresh['widgets'], ['start', 'apps', 'clock'])
        self.assertEqual(fresh['look'], 'midnight')
        self.assertIsNone(fresh['taskbar_saved'])                # this PC's own state is never taken
        self.assertTrue(Path(fresh['pinned'][0]).exists())        # the shortcut was put back
        self.assertEqual(fresh['pinned'][1], r'C:\Tools\tool.exe')
        self.assertTrue(fresh['pins_imported'])
        wrong = self.folder / 'other.json'
        wrong.write_text('{"look": "black"}', 'utf-8')
        with self.assertRaises(config.ImportError_):
            config.import_settings(fresh, wrong)

    def test_previews_sit_low_and_peek(self):
        from unittest import mock
        from dockline import previews
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, r'C:\a\one.exe'),
                                       win.Window(102, 'Two', 7, r'C:\a\one.exe')]
        dock = self.make()
        dock.show()
        tile = self.apps(dock)
        tile.refresh()
        dock.layout().activate()
        panel = previews.Previews(tile)
        peeks = []
        with mock.patch.object(previews, 'peek', lambda on, hwnd=0, keep=0: peeks.append((on, hwnd))):
            panel.show_for(0)
            self.assertEqual(panel.y() + panel.height(), dock.mapToGlobal(dock.rect().topLeft()).y() - previews.ABOVE)
            panel.hover = 1
            panel.start_peek()                                    # resting on the second window's preview
            self.assertEqual(peeks[-1], (True, 102))
            panel.close_now()
            self.assertEqual(peeks[-1], (False, 0))
        dock.hide()

    def test_previews_have_media_buttons_for_a_playing_app(self):
        """A window playing music (Spotify) gets previous, play/pause and next under its picture, as the
        taskbar's thumbnail toolbar; a click sends the app its command and the panel stays. Another
        app's session gives no buttons."""
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from dockline import previews
        from dockline.media import Session
        win.app_windows = lambda pid: [win.Window(101, 'Spotify Premium', 7, r'C:\a\Spotify.exe')]
        dock = self.make()
        dock.show()
        tile = self.apps(dock)
        tile.refresh()
        panel = previews.Previews(tile)
        panel.test_sessions = [Session('Chrome', 'Google Chrome', 'A video', 'Channel', True, True, True, True)]
        panel.show_for(0)
        plain = panel.height()
        self.assertEqual(panel.media, {})                                  # not Spotify's: no buttons
        panel.close_now()
        panel.test_sessions.append(Session('Spotify.exe', 'Spotify', 'Song', 'Artist', False, True, True, False))
        panel.show_for(0)
        self.assertEqual(panel.height(), plain + previews.CONTROLS_H)      # a row deeper for the buttons
        self.assertEqual(list(panel.media), [101])

        def click(pos):
            for kind in (QEvent.MouseMove, QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
                buttons = Qt.LeftButton if kind != QEvent.MouseButtonRelease else Qt.NoButton
                event = QMouseEvent(kind, QPointF(pos), QPointF(panel.mapToGlobal(pos.toPoint())), Qt.LeftButton,
                                    buttons, Qt.NoModifier)
                {QEvent.MouseMove: panel.mouseMoveEvent, QEvent.MouseButtonPress: panel.mousePressEvent,
                 QEvent.MouseButtonRelease: panel.mouseReleaseEvent}[kind](event)

        from unittest import mock
        with mock.patch.object(previews, 'peek', lambda *a, **k: None), \
                mock.patch.object(win, 'activate', lambda hwnd: self.fail('a media button switched windows')):
            toggle = panel.control_rect(0, 'toggle').center()
            click(toggle)
            self.assertEqual(panel.on_control, 'toggle')
            panel.grab()                                                   # drawn lit, without errors
            click(panel.control_rect(0, 'previous').center())
            click(panel.control_rect(0, 'next').center())                 # Spotify can't skip on: not sent
        self.assertEqual(panel.sent, [('Spotify.exe', 'toggle'), ('Spotify.exe', 'previous')])
        self.assertTrue(panel.media[101].playing)                          # shown playing at once
        self.assertTrue(panel.isVisible())
        thumb = panel.box(0)
        self.assertLess(panel.control_rect(0, 'toggle').top(), thumb.bottom())
        self.assertGreater(panel.control_rect(0, 'toggle').top(), thumb.top() + previews.TITLE_H)
        panel.close_now()
        tile.retire()
        dock.hide()

    def test_previews_close_start_that_covers_them(self):
        """Start brought the dock up over a full-screen game and covers the previews: the panel takes
        the front (Start closes as on a click elsewhere), or, if Windows refuses, Esc goes to Start."""
        from unittest import mock
        from dockline import previews
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, r'C:\a\one.exe'),
                                       win.Window(102, 'Two', 7, r'C:\a\one.exe')]
        dock = self.make()
        dock.show()
        tile = self.apps(dock)
        tile.refresh()
        dock.layout().activate()
        panel = previews.Previews(tile)
        self.addCleanup(panel.deleteLater)
        START = 777
        state = {'front': START, 'granted': True, 'covers': True}
        activated, escaped = [], []

        def activate(hwnd):
            activated.append(hwnd)
            if state['granted']:
                state['front'] = hwnd

        with mock.patch.object(win, 'shell_over', lambda hwnd: START if state['covers'] and state['front'] == START else 0), \
                mock.patch.object(win, 'activate', activate), \
                mock.patch.object(win, 'foreground', lambda: state['front']), \
                mock.patch.object(win, 'dismiss_shell', lambda front: escaped.append(front) or True):
            dock.testing = False                                  # only a real dock clears Start away
            try:
                panel.show_for(0)
                self.assertEqual(activated, [int(panel.winId())])
                self.assertEqual(escaped, [])                     # the panel came to the front: no key
                panel.close_now()
                state.update(front=START, granted=False)
                activated.clear()
                panel.show_for(0)
                self.assertEqual(escaped, [START])                # refused: Esc, to Start alone
                panel.close_now()
                state.update(front=START, covers=False)           # Start on another screen
                activated.clear()
                escaped.clear()
                panel.show_for(0)
                self.assertEqual((activated, escaped), ([], []))
                panel.close_now()
            finally:
                dock.testing = True
        dock.hide()

    def test_dock_stays_while_previews_are_open_over_a_full_screen_app(self):
        """Start closed for the previews and the game is in front again: the dock goes once they close."""
        from unittest import mock
        dock = self.make()
        dock.show()
        open_ = [True]
        with mock.patch.object(win, 'full_screen_in_front', lambda pid, device=None: True), \
                mock.patch.object(dock, 'previews_open', lambda: open_[0]), \
                mock.patch.object(dock, 'slide', lambda coming, then=None: setattr(dock, 'slid', coming)):
            dock.check_full_screen()
            self.assertFalse(dock.full_screen)
            self.assertTrue(dock.full_later.isActive())
            open_[0] = False
            dock.check_full_screen()
            self.assertTrue(dock.full_screen)
            self.assertFalse(dock.slid)
        dock.full_watch.stop()
        dock.full_later.stop()
        dock.hide()

    def test_media_progress_and_jump(self):
        dock = self.make()
        dock.cfg['widgets'] = ['media']
        dock.rebuild()
        tile = next(t for t in dock.tiles if t.ID == 'media')
        tile.click(tile.rect().center())
        page = tile.carousel.pages[0]
        self.assertTrue(page.progress.isVisibleTo(page))
        self.assertTrue(page.progress.seekable())
        page.seek(100.0)                                          # testing: shown, nothing sent
        self.assertAlmostEqual(tile.carousel.pages[0].session.position, 100.0)
        self.assertFalse(tile.carousel.pages[1].progress.isVisibleTo(tile.carousel.pages[1]))   # no length given
        tile.card.close()

    def test_sound_card_lists_apps(self):
        dock = self.make()
        dock.cfg['widgets'] = ['volume']
        dock.rebuild()
        tile = next(t for t in dock.tiles if t.ID == 'volume')
        rows = tile.app_rows()
        names = [label.text() for label in rows.findChildren(QLabel)]
        self.assertIn('System sounds', names)
        self.assertIn('Music', names)

    def test_language_tile_draws(self):
        dock = self.make()
        tile = next(t for t in dock.tiles if t.ID == 'language')
        tile.tick()
        self.assertEqual(tile.shown, ('ENG', 'US'))
        self.assertFalse(tile.grab().isNull())

    # -- 0.5.10: the dock's motion
    def moving(self):
        """Animations on, whatever this PC's setting, for the rest of the test."""
        from unittest import mock
        from dockline import motion
        patch = mock.patch.object(motion, 'on', lambda: True)
        patch.start()
        self.addCleanup(patch.stop)

    @staticmethod
    def finish(strip, key, share: float) -> None:
        """Move key's change on to share of its time, then draw a frame."""
        start, low, high, ms = strip.changes[key]
        strip.changes[key] = (start - ms / 1000 * share, low, high, ms)
        strip.frame()

    def test_apps_grow_in_and_shrink_away_keeping_their_size(self):
        """A new app used to make every icon shrink for a moment (the strip had its room before the
        dock had widened), and one closing made those after it jump a whole place."""
        self.moving()
        shown = [win.Window(101, 'One', 7, r'C:\a\one.exe'), win.Window(102, 'Two', 8, r'C:\b\two.exe')]
        win.app_windows = lambda pid: list(shown)
        dock = self.make()
        dock.show()
        strip = self.apps(dock)
        strip.refresh()
        dock.fit_now()
        tile = float(dock.tile_height)
        shown.append(win.Window(103, 'Three', 9, r'C:\c\three.exe'))
        strip.refresh()
        new = r'c:\c\three.exe'
        self.assertEqual(strip.presence[new], 0.0)                 # coming: no room yet
        self.finish(strip, new, 0.4)
        self.assertTrue(0.0 < strip.presence[new] < 1.0)
        self.assertEqual(strip.slot, tile)                         # the others keep their size
        self.assertAlmostEqual(strip.width(), strip.wanted(strip.weight()), delta=2)
        self.finish(strip, new, 1.0)
        self.assertEqual(strip.presence, {})
        self.assertEqual(len(strip.rects()), 3)
        shown.pop(0)                                               # the first app closes
        strip.refresh()
        gone = r'c:\a\one.exe'
        self.assertIn(gone, strip.leaving)
        self.assertEqual([e.key for e in strip.display()][0], gone)     # shrinking where it was
        self.assertEqual(strip.display()[0].index, -1)
        self.assertEqual(len(strip.rects()), 2)                    # not an app to point at any more
        self.finish(strip, gone, 0.5)
        self.assertEqual(strip.slot, tile)
        self.finish(strip, gone, 1.0)
        self.assertEqual(strip.leaving, {})
        self.assertEqual([e.key for e in strip.display()], [r'c:\b\two.exe', new])
        strip.retire()
        dock.hide()

    def test_apps_jump_straight_to_their_places_without_animations(self):
        from unittest import mock
        from dockline import motion
        shown = [win.Window(101, 'One', 7, r'C:\a\one.exe')]
        win.app_windows = lambda pid: list(shown)
        dock = self.make()
        dock.show()
        strip = self.apps(dock)
        strip.refresh()
        with mock.patch.object(motion, 'on', lambda: False):
            shown.append(win.Window(102, 'Two', 8, r'C:\b\two.exe'))
            strip.refresh()
        self.assertEqual((strip.presence, strip.changes, strip.leaving), ({}, {}, {}))
        self.assertEqual(len(strip.display()), 2)
        dock.hide()

    def test_one_click_closes_start_and_opens_the_app(self):
        """Start was in front when an app was clicked: Esc goes to Start alone, and the app opens only
        once Windows has hidden Start (opened sooner, it stayed behind Start), or after waiting at most."""
        import time
        from unittest import mock
        from dockline import widgets
        source = some_shortcut()
        dock = self.make()
        dock.cfg['pinned'] = [str(source)]
        dock.show()
        strip = self.apps(dock)
        strip.refresh()
        START = 777
        state = {'gone': False}
        escaped, started, activated = [], [], []

        def settle(until):
            end = time.monotonic() + until
            while time.monotonic() < end:
                APP.processEvents()
                time.sleep(0.005)

        with mock.patch.object(win, 'foreground', lambda: START), \
                mock.patch.object(win, 'shell_panel', lambda hwnd: hwnd if hwnd == START else 0), \
                mock.patch.object(win, 'dismiss_shell', lambda front: escaped.append(front) or True), \
                mock.patch.object(win, 'shell_gone', lambda hwnd: state['gone']), \
                mock.patch.object(win, 'activate', activated.append), \
                mock.patch.object(widgets, '_open', started.append):
            dock.testing = False
            try:
                point = strip.rects()[0].center().toPoint()
                strip.front_at_press = win.foreground()
                strip.click(point)
                self.assertEqual(escaped, [START])
                settle(0.08)
                self.assertEqual(started, [])                     # Start still showing: not yet
                state['gone'] = True
                settle(0.08)
                self.assertEqual(started, [str(source)])
                self.assertIn(strip.keys[0], strip.launches)
                # Start never reported hidden: the app still opens, after SHELL_GONE_MOST
                started.clear()
                escaped.clear()
                state['gone'] = False
                strip.click(point)
                settle(0.2)
                self.assertEqual(started, [])
                settle(0.5)
                self.assertEqual(started, [str(source)])
                # Start not in front: straight away, no Esc
                started.clear()
                escaped.clear()
                strip.front_at_press = 0
                strip.click(point)
                self.assertEqual((escaped, started), ([], [str(source)]))
            finally:
                dock.testing = True
        dock.hide()

    def test_started_app_hops_and_breathes_until_its_window_shows(self):
        from dockline import motion, widgets
        self.moving()
        source = some_shortcut()
        program = shortcuts.read(str(source)).target
        shown = []
        win.app_windows = lambda pid: list(shown)
        dock = self.make()
        dock.cfg['pinned'] = [str(source)]
        dock.show()
        strip = self.apps(dock)
        strip.refresh()
        started = []
        real_open = widgets._open
        widgets._open = started.append
        try:
            strip.click(strip.rects()[0].center().toPoint())
        finally:
            widgets._open = real_open
        key = strip.keys[0]
        self.assertEqual(started, [str(source)])
        self.assertIn(key, strip.launches)
        self.assertIn(key, strip.hops)
        self.assertTrue(strip.animator.isActive())
        self.assertGreater(strip.grab().width(), 0)                # drawn mid-hop
        shown.append(win.Window(201, 'Its window', 5, program))
        strip.refresh()
        self.assertNotIn(key, strip.launches)                      # its window showed
        # started through a launcher: another program's new window comes to the front
        strip.launch(key)
        shown.append(win.Window(202, 'Launched', 6, r'C:\other\real.exe'))
        real_front = win.foreground
        win.foreground = lambda: 202
        try:
            strip.refresh()
        finally:
            win.foreground = real_front
        self.assertNotIn(key, strip.launches)
        # nothing shows: it stops after LAUNCH_MOST seconds
        strip.launch(key)
        strip.launches[key]['at'] -= motion.LAUNCH_MOST + 1
        strip.end_launches()
        self.assertEqual(strip.launches, {})
        strip.retire()
        dock.hide()

    def test_attention_pulses_then_holds(self):
        from dockline import motion
        self.moving()
        self.assertEqual(motion.pulse(0.0), 0.0)
        self.assertAlmostEqual(motion.pulse(motion.PULSE / 2), 1.0)
        self.assertEqual(motion.pulse(motion.PULSE * motion.PULSES + 5), 1.0)       # then held
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, r'C:\a\one.exe')]
        dock = self.make()
        dock.show()
        strip = self.apps(dock)
        strip.refresh()
        real_front = win.foreground
        win.foreground = lambda: 999
        try:
            strip.flash(101)
        finally:
            win.foreground = real_front
        self.assertIn(101, strip.flash_at)
        self.assertEqual(strip.animator.interval(), motion.PULSE_EVERY)              # pulses alone: slow frames
        strip.flash(101, False)
        self.assertNotIn(101, strip.flash_at)
        strip.retire()
        dock.hide()

    def test_glass_tint_keeps_text_readable_where_the_backdrop_is_bright(self):
        """A dark card half over a white page: the tint over the page is strong enough for white text,
        and over the dark half stays as clear as the glass is set. A light card does the opposite."""
        from PySide6.QtGui import QColor, QImage, QPixmap
        from dockline import look as L
        image = QImage(240, 240, QImage.Format_RGB32)
        image.fill(QColor(20, 20, 24))
        for y in range(120, 240):
            for x in range(240):
                image.setPixelColor(x, y, QColor(250, 250, 250))
        backdrop = QPixmap.fromImage(image)
        fill = QColor(0, 0, 0, 89)
        tint = L.readable_tint(backdrop, fill, dark=True).toImage()
        top, bottom = tint.pixelColor(10, 1).alpha(), tint.pixelColor(10, tint.height() - 1).alpha()
        self.assertEqual(top, 89)                                        # dark behind: as set
        under = 250 * (1 - bottom / 255)
        self.assertLessEqual(under, L.READ_DARK + 2)                     # white behind: dark enough to read
        light = L.readable_tint(backdrop, QColor(255, 255, 255, 80), dark=False).toImage()
        self.assertEqual(light.pixelColor(10, light.height() - 1).alpha(), 80)
        over = 20 + (255 - 20) * light.pixelColor(10, 1).alpha() / 255
        self.assertGreaterEqual(over, L.READ_LIGHT - 2)

    def test_cards_and_menus_close_start_covering_them_first(self):
        """Start in front over where a card or menu opens: it is closed first (Esc, only while it is in
        front), as the previews close it; elsewhere, nothing is pressed."""
        from unittest import mock
        from PySide6.QtCore import QRect
        from dockline import dock as dock_module
        dock = self.make()
        dock.testing = False
        front = [77]
        pressed = []
        with mock.patch.object(win, 'foreground', lambda: front[0]), \
                mock.patch.object(win, 'window_pid', lambda hwnd: 1), \
                mock.patch.object(win, 'process_path', lambda pid: r'C:\Windows\StartMenuExperienceHost.exe'), \
                mock.patch.object(win, 'window_rect', lambda hwnd: (0, 300, 700, 1040)), \
                mock.patch.object(win, 'press', lambda *keys: (pressed.append(keys), front.__setitem__(0, 5))), \
                mock.patch.object(dock_module, 'SHELL_FADE_MS', 1):
            try:
                dock.clear_shell_before(QRect(1200, 600, 300, 400))      # Start is elsewhere
                self.assertEqual(pressed, [])
                dock.clear_shell_before(QRect(400, 600, 300, 400))       # Start covers it
                self.assertEqual(pressed, [(win.VK_ESCAPE,)])
            finally:
                dock.testing = True
        dock.hide()

    def test_bar_glass_leaves_dockline_windows_out_of_its_picture(self):
        """The bar's glass paints Dockline's own windows (magnified icons, previews, cards) out of the
        screen picture it blurs, as it does dragged images: a window of this thread is found where it
        lies in a part of the screen, relative to it. (A real window, off every screen.)"""
        import ctypes
        from ctypes import wintypes
        from PySide6.QtCore import QRect
        from dockline import glassfix, suitetheme as theme
        user32 = ctypes.WinDLL('user32')
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                           wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        hwnd = user32.CreateWindowExW(0x08000080, 'STATIC', 'test', 0x90000000,     # tool, no-activate; popup, visible
                                      30000, 30000, 50, 30, None, None, None, None)
        self.assertTrue(hwnd)
        original = theme._drag_images
        try:
            glassfix.install()
            glassfix.install()                                           # once only, however often called
            self.assertIs(theme._drag_images.__closure__[0].cell_contents, original)
            found = theme._drag_images(QRect(29990, 29995, 100, 100))
            self.assertIn(QRect(10, 5, 50, 30), found)
            self.assertEqual(glassfix.own_windows(QRect(0, 0, 100, 100)), [])     # elsewhere: nothing
        finally:
            theme._drag_images = original
            user32.DestroyWindow(hwnd)

    def test_bar_glass_keeps_its_picture_while_a_card_is_open(self):
        """A card open just above the bar holds the bar's glass: no new picture of the screen (it would
        only catch the card, and thin the bar's tint); with the card gone, pictures are taken again."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QWidget
        from dockline import glassfix, suitetheme as theme
        dock = self.make()
        dock.setGeometry(400, 900, 600, 60)
        dock.show()
        card = QWidget(None, Qt.FramelessWindowHint | Qt.Tool)
        card.setGeometry(500, 600, 300, 280)                  # 20 px above the bar
        far = QWidget(None, Qt.FramelessWindowHint | Qt.Tool)
        far.setGeometry(1800, 100, 200, 200)
        taken = []
        original_capture, original_drag = theme._capture_later, theme._drag_images
        theme._capture_later = lambda window, final: taken.append(window) or True
        try:
            glassfix.install()
            far.show()
            self.assertTrue(theme._capture_later(dock, True))
            self.assertEqual(taken, [dock])                   # a window elsewhere: taken as before
            card.show()
            self.assertTrue(dock.glass_held())
            theme._capture_later(dock, True)
            self.assertEqual(taken, [dock])                   # held while the card is open
            card.hide()
            theme._capture_later(dock, True)
            self.assertEqual(taken, [dock, dock])
        finally:
            theme._capture_later, theme._drag_images = original_capture, original_drag
            card.close()
            far.close()
            dock.hide()

    def test_bar_glass_corners_and_sliding(self):
        """The bar keeps its own corners after the shared glass asks Windows for its own, and while it
        slides its glass waits to be pictured once it has settled."""
        from unittest import mock
        from dockline import glassfix, suitetheme as theme
        dock = self.make()
        dock.own_corners = True
        set_dwm, accents, taken = [], [], []
        originals = theme._apply_glass, theme._capture_later, theme._drag_images
        theme._capture_later = lambda window, final: taken.append(final) or True
        try:
            with mock.patch.object(theme, '_dwm', lambda hwnd, attribute, value: set_dwm.append((attribute, value))), \
                    mock.patch.object(theme, '_accent', lambda hwnd, state, color=0: accents.append(state)), \
                    mock.patch.object(theme, '_frameless', lambda window: True):
                glassfix.install()
                theme._apply_glass(dock)
            self.assertEqual(set_dwm[-1], (theme._DWMWA_WINDOW_CORNER_PREFERENCE, 1))   # not rounded by Windows
            self.assertEqual(accents[-1], theme._ACCENT_DISABLED)                      # nor blurred behind
            dock.sliding = True
            self.assertFalse(theme._capture_later(dock, False))      # along the slide: none
            self.assertTrue(theme._capture_later(dock, True))        # settled: one
            dock.sliding = False
            theme._capture_later(dock, False)
            self.assertEqual(taken, [True, False])
        finally:
            theme._apply_glass, theme._capture_later, theme._drag_images = originals
            dock.hide()

    def test_magnified_icons_rest_when_the_pointer_is_elsewhere(self):
        """Magnified with no word from Qt that the pointer left (a menu held it): the dock's own look at
        the pointer rests them; a menu or card opening rests them too."""
        from unittest import mock
        from PySide6.QtCore import QPoint
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, r'C:\a\one.exe')]
        dock = self.make()
        dock.show()
        strip = self.apps(dock)
        strip.refresh()
        followed = []
        layer = mock.Mock(want=1.0)
        strip._magnifier = layer
        with mock.patch.object(strip, 'follow_pointer', lambda pos: followed.append(pos)):
            inside = strip.mapToGlobal(QPoint(strip.width() // 2, strip.height() // 2))
            strip.check_pointer(inside)
            self.assertEqual(followed, [])                   # over the apps: still magnified
            strip.check_pointer(inside + QPoint(0, -400))
            self.assertEqual(followed, [None])               # elsewhere: back to rest
            layer.want = 0.0
            strip.check_pointer(inside + QPoint(0, -400))
            self.assertEqual(followed, [None])               # resting already: nothing to do
            dock.rest_icons()
            self.assertEqual(followed, [None, None])
        strip._magnifier = None
        strip.retire()
        dock.hide()

    def test_menus_open_above_the_bar(self):
        from unittest import mock
        from PySide6.QtCore import QPoint
        from dockline import dock as dock_module
        dock = self.make()
        dock.setGeometry(400, 1000, 700, 52)
        shown = []
        menu = dock.new_menu()
        menu.addAction('Task Manager')
        with mock.patch.object(dock_module.GlassMenu, 'exec', lambda m, where: shown.append(where)):
            dock.show_menu(menu, QPoint(600, 1030))
            dock.show_menu(menu, QPoint(600, 1030), above=False)
        size = menu.sizeHint()
        self.assertEqual(shown[0].y(), 1000 - dock_module.ABOVE_BAR - size.height())   # clear of the bar
        self.assertEqual(shown[1], QPoint(600, 1030))                                  # a preview's: at the pointer
        dock.hide()

    def test_menu_opens_task_manager(self):
        """The dock's right-click menu has Task Manager, as the Windows taskbar's has."""
        from unittest import mock
        from PySide6.QtCore import QPoint
        from dockline import dock as dock_module
        dock = self.make()
        shown, opened = [], []

        def exec_(menu, *_):
            shown.append([a.text() for a in menu.actions() if a.text()])
            next(a for a in menu.actions() if a.text() == 'Task Manager').trigger()

        with mock.patch.object(dock_module.GlassMenu, 'exec', exec_), \
                mock.patch.object(win, 'task_manager', lambda: opened.append(1)):
            dock.context_menu(None, QPoint(0, 0), QPoint(0, 0))
        self.assertEqual(shown[0][:2], ['Task Manager', 'Settings…'])
        self.assertEqual(opened, [1])
        dock.hide()

    def test_alerts_bring_a_hidden_dock_out_briefly(self):
        """An app requesting attention, a timer ending or a notification: a tucked dock comes out for a
        moment, once per request; never with alerts off, without auto-hide or over a full-screen app."""
        import time as clock
        from unittest import mock
        from dockline import dock as dock_module
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, r'C:\a\one.exe')]
        dock = self.make()
        dock.show()
        strip = self.apps(dock)
        strip.refresh()
        slides = []

        def tuck():
            dock.tucked, dock.away_since = True, None

        with mock.patch.object(dock, 'autohide', lambda: True), \
                mock.patch.object(dock, 'place', lambda: None), \
                mock.patch.object(dock, 'slide', lambda coming, then=None: slides.append(coming)), \
                mock.patch.object(win, 'foreground', lambda: 999):
            tuck()
            dock.shell_notice(win.HSHELL_FLASH, 101)
            self.assertFalse(dock.tucked)
            self.assertEqual(slides, [True])
            left = dock.away_since - clock.monotonic()
            self.assertAlmostEqual(left, dock_module.ALERT_SLIDE + dock_module.ALERT_HOLD, delta=0.1)
            tuck()
            dock.shell_notice(win.HSHELL_FLASH, 101)               # the same request flashing on: no more
            self.assertTrue(dock.tucked)
            dock.away_since = clock.monotonic() + 0.1              # out and about to go: held for a new one
            dock.tucked = False
            dock.notice_arrived()
            self.assertGreater(dock.away_since - clock.monotonic(), 1.0)
            self.assertEqual(len(slides), 1)
            tuck()
            from dockline.widgets import REGISTRY
            timer = REGISTRY['timer'](dock)
            timer.ends = clock.monotonic() - 1
            from dockline import alarm
            with mock.patch.object(alarm, 'play', lambda on: None):
                timer.tick()
                self.assertFalse(dock.tucked)                      # the timer's end brought it out
                alarm.stop(timer)
            tuck()
            dock.full_screen = True
            dock.notice_arrived()
            self.assertTrue(dock.tucked)
            dock.full_screen = False
            dock.cfg['alerts'] = False
            dock.notice_arrived()
            self.assertTrue(dock.tucked)
            dock.cfg['alerts'] = True
        dock.notice_arrived()                                      # auto-hide off (a test dock): nothing
        self.assertTrue(dock.tucked)
        strip.retire()
        dock.hide()

    def test_pinned_icon_dragged_off_the_dock_is_unpinned(self):
        from PySide6.QtCore import QPoint
        self.moving()
        source = some_shortcut()
        shown = [win.Window(101, 'One', 7, r'C:\a\one.exe')]
        win.app_windows = lambda pid: list(shown)
        dock = self.make()
        dock.cfg['pinned'] = [str(source)]
        dock.show()
        strip = self.apps(dock)
        strip.refresh()
        strip.settle_apps()                                        # the pin, in its place at once
        index = next(i for i, group in enumerate(strip.groups) if group.pinned)
        pinned_key = strip.keys[index]
        here = strip.rects()[index].center().toPoint()
        strip.press_index = index
        strip.begin_icon_drag(here)
        strip.drag_icon(QPoint(here.x(), -dock.tile_height * 3))  # well past the dock
        self.assertTrue(strip.torn)
        self.assertEqual(strip.changes[pinned_key][2], 0.0)       # its room closes
        strip.drag_icon(QPoint(here.x(), here.y()))                # back over the dock: it opens again
        self.assertFalse(strip.torn)
        self.assertEqual(strip.changes[pinned_key][2], 1.0)
        strip.drag_icon(QPoint(here.x(), -dock.tile_height * 3))
        strip.end_icon_drag()
        self.assertEqual(dock.cfg['pinned'], [])
        self.assertNotIn(pinned_key, strip.keys)
        # an open app that is not pinned stays in the row, however far it is pulled
        strip.settle_apps()
        index = strip.keys.index(r'c:\a\one.exe')
        strip.press_index = index
        here = strip.rects()[index].center().toPoint()
        strip.begin_icon_drag(here)
        strip.drag_icon(QPoint(here.x(), -dock.tile_height * 3))
        self.assertFalse(strip.torn)
        strip.end_icon_drag()
        self.assertIn(r'c:\a\one.exe', strip.keys)
        strip.retire()
        dock.hide()

    def test_gauges_glide_and_figures_roll(self):
        import time
        from dockline import motion
        self.moving()
        dock = self.make()
        dock.show()
        tile = self.apps(dock)
        self.assertEqual(tile.eased('x', 0.2), 0.2)                  # the first reading as it is
        self.assertEqual(tile.eased('x', 0.8), 0.2)                  # then a glide from there
        deadline = time.perf_counter() + 2
        while time.perf_counter() < deadline and abs(tile.eased('x', 0.8) - 0.8) > 1e-6:
            APP.processEvents()
        self.assertAlmostEqual(tile.eased('x', 0.8), 0.8, places=5)
        roll = tile.roll('figures')
        roll.set('37%')
        roll.set('42%')
        self.assertTrue(roll.up)
        self.assertEqual(roll.t, 0.0)
        countdown = tile.roll('timer')
        countdown.set('04:59')
        countdown.set('04:58')
        self.assertFalse(countdown.up)                               # a countdown rolls down
        self.assertEqual(motion._number('1:02:03'), 10203)
        dock.hide()

    def test_previews_glide_from_app_to_app(self):
        import time
        from unittest import mock
        from dockline import motion, previews
        self.moving()
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, r'C:\a\one.exe'),
                                       win.Window(102, 'Two', 8, r'C:\b\two.exe'),
                                       win.Window(103, 'Three', 8, r'C:\b\two.exe')]
        dock = self.make()
        dock.show()
        tile = self.apps(dock)
        tile.refresh()
        dock.layout().activate()
        panel = previews.Previews(tile)
        self.addCleanup(panel.deleteLater)
        dock.testing = False                                       # animate, as on screen
        try:
            with mock.patch.object(previews.Previews, 'clear_shell', lambda self: None), \
                    mock.patch.object(previews.Previews, 'take_band', lambda self, band: None):
                panel.show_for(0)
                first = panel.geometry()
                panel.show_for(1)                                    # along to the next app
                self.assertIsNotNone(panel._glide)
                self.assertEqual(panel.geometry().x(), first.x())  # from where it was
                self.assertLess(panel.reveal, 1.0)
                deadline = time.perf_counter() + 2
                while panel._glide is not None and time.perf_counter() < deadline:
                    APP.processEvents()
                self.assertEqual(panel.reveal, 1.0)
                self.assertGreater(panel.width(), first.width())   # two windows' previews
                panel.close_now()
                self.assertIsNone(panel.band)
        finally:
            dock.testing = True
        dock.hide()

    def test_previews_act_as_the_taskbars(self):
        """The close button turns red under the pointer and closes only on a release over it; a click
        counts only where it was pressed; the middle button closes; the right one opens the window's
        own menu, its items greyed as its state says."""
        from unittest import mock
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from dockline import previews
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, r'C:\a\one.exe'),
                                       win.Window(102, 'Two', 7, r'C:\a\one.exe')]
        dock = self.make()
        dock.show()
        tile = self.apps(dock)
        tile.refresh()
        panel = previews.Previews(tile)
        panel.show_for(0)
        closed, shown, menus = [], [], []

        def mouse(kind, pos, button=Qt.LeftButton):
            buttons = button if kind != QEvent.MouseButtonRelease else Qt.NoButton
            event = QMouseEvent(kind, QPointF(pos), QPointF(panel.mapToGlobal(pos.toPoint())), button, buttons,
                                Qt.NoModifier)
            {QEvent.MouseMove: panel.mouseMoveEvent, QEvent.MouseButtonPress: panel.mousePressEvent,
             QEvent.MouseButtonRelease: panel.mouseReleaseEvent}[kind](event)

        close = panel.close_box(1).center()
        thumb = QPointF(panel.box(0).center())
        with mock.patch.object(win, 'close', closed.append), \
                mock.patch.object(win, 'activate', shown.append), \
                mock.patch.object(win, 'window_commands', lambda hwnd: [('Restore', win.SC_RESTORE, False),
                                                                       ('Close', win.SC_CLOSE, True)]), \
                mock.patch.object(dock, 'show_menu', lambda menu, where, above=True: menus.append(
                    [(a.text(), a.isEnabled()) for a in menu.actions() if a.text()])), \
                mock.patch.object(previews, 'peek', lambda *a, **k: None):
            mouse(QEvent.MouseMove, close)
            self.assertTrue(panel.on_close)                                   # red under the pointer
            panel.grab()                                                      # and drawn so
            mouse(QEvent.MouseButtonPress, close)
            mouse(QEvent.MouseMove, thumb)
            mouse(QEvent.MouseButtonRelease, thumb)                           # let go elsewhere: nothing
            self.assertEqual((closed, shown), ([], []))
            self.assertFalse(panel.on_close)
            mouse(QEvent.MouseMove, close)
            mouse(QEvent.MouseButtonPress, close)
            mouse(QEvent.MouseButtonRelease, close)
            self.assertEqual(closed, [102])
            mouse(QEvent.MouseButtonPress, thumb, Qt.MiddleButton)
            mouse(QEvent.MouseButtonRelease, thumb, Qt.MiddleButton)
            self.assertEqual(closed, [102, 101])
            mouse(QEvent.MouseButtonPress, thumb, Qt.RightButton)
            mouse(QEvent.MouseButtonRelease, thumb, Qt.RightButton)
            self.assertEqual(menus, [[('Restore', False), ('Close', True)]])
            mouse(QEvent.MouseButtonPress, thumb)
            mouse(QEvent.MouseButtonRelease, thumb)
            self.assertEqual(shown, [101])
        panel.close_now()
        tile.retire()
        dock.hide()

    def test_window_menu_follows_the_windows_state(self):
        from unittest import mock
        style = win.WS_THICKFRAME | win.WS_MINIMIZEBOX | win.WS_MAXIMIZEBOX
        with mock.patch.object(win.user32, 'GetWindowLongPtrW', lambda hwnd, which: style), \
                mock.patch.object(win.user32, 'IsIconic', lambda hwnd: 0), \
                mock.patch.object(win.user32, 'IsZoomed', lambda hwnd: 1):
            items = {name: allowed for name, _, allowed in win.window_commands(5)}
        self.assertEqual(items, {'Restore': True, 'Move': False, 'Size': False, 'Minimize': True,
                                 'Maximize': False, 'Close': True})

    def test_display_change_lets_go_of_magnified_icons_and_previews(self):
        """Main monitor off and on (2026-12-12): the grown icons and a window's preview stayed over the
        bar, at the other display's scale. A display change closes them; they come back fresh."""
        from dockline import motion, previews
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, r'C:\a\one.exe'),
                                       win.Window(102, 'Two', 7, r'C:\a\one.exe')]
        dock = self.make()
        dock.show()
        tile = self.apps(dock)
        tile.refresh()
        dock.layout().activate()
        layer = motion.Magnifier(tile)
        tile._magnifier = layer
        layer.follow(0.5)
        panel = previews.Previews(tile)
        tile._previews = panel
        panel.show_for(0)
        tile.hover_index = 0
        self.assertTrue(layer.isVisible() and panel.isVisible())
        dock.screens_changed()
        self.assertFalse(layer.isVisible())
        self.assertFalse(panel.isVisible())
        self.assertIsNone(tile._magnifier)
        self.assertIsNone(tile._previews)
        self.assertEqual(tile.hover_index, -1)
        self.assertFalse(tile.magnified())
        dock.hide()

    def test_dock_that_goes_takes_its_pop_up_windows(self):
        """A second dock taken away (its display went, or became the main one) left its magnified
        icons and previews on screen, frozen: they have no parent to go with."""
        from PySide6.QtCore import QCoreApplication, QEvent
        from dockline import docks, motion, previews
        win.app_windows = lambda pid: [win.Window(101, 'One', 7, r'C:\a\one.exe')]
        dock = self.make()
        dock.show()
        tile = self.apps(dock)
        tile.refresh()
        dock.layout().activate()
        layer = motion.Magnifier(tile)
        tile._magnifier = layer
        layer.follow(0.5)
        panel = previews.Previews(tile)
        tile._previews = panel
        panel.show_for(0)
        dock.dispose()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        left = [w for w in APP.topLevelWidgets() if isinstance(w, (motion.Magnifier, previews.Previews))
                and w.isVisible()]
        self.assertEqual(left, [])
        # and one orphaned some other way is swept up
        other = self.make()
        strip = self.apps(other)
        stray = motion.Magnifier(strip)
        stray.show()
        other.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        docks.sweep()
        self.assertFalse(stray.isVisible())

    def test_frosted_band_leaves_out_the_magnified_icons(self):
        from PySide6.QtCore import QRect
        from dockline import look as L
        band = QRect(0, 100, 400, 120)
        whole = L.frosted_band(band)
        if whole is None:
            self.skipTest('no screen to take here')
        part = L.frosted_band(band, QRect(150, 180, 100, 90))        # the icons cover its foot
        self.assertIsNotNone(part)
        self.assertEqual(part.size(), whole.size())                 # carried over the rows left out
        self.assertIsNone(L.frosted_band(band, QRect(0, 90, 400, 200)))   # nothing left to take


class AlarmTests(Temp):
    """Timers ring until answered: a click quiets them, a confirm starts what comes next."""

    def setUp(self):
        super().setUp()
        from dockline import alarm
        self.alarm = alarm
        self.sounds = []
        self.real_play = alarm.play
        alarm.play = self.sounds.append
        self.real_windows = win.app_windows
        win.app_windows = lambda pid: []

    def tearDown(self):
        for tile in list(self.alarm._ringing):
            self.alarm.stop(tile)
        self.alarm.play = self.real_play
        win.app_windows = self.real_windows
        super().tearDown()

    def dock(self):
        from dockline.dock import Dock
        cfg = Config(None)
        cfg['widgets'] = ['timer', 'pomodoro', 'stopwatch']
        return Dock(cfg, testing=True)

    def run_out(self, tile):
        import time
        tile.ends = time.monotonic() - 1
        tile.tick()

    def buttons(self, tile):
        from PySide6.QtWidgets import QPushButton
        return {b.text(): b for b in self.alarm._ringing[tile].findChildren(QPushButton)}

    def test_pomodoro_rings_until_heard_then_waits_for_confirm(self):
        dock = self.dock()
        pomodoro = next(t for t in dock.tiles if t.ID == 'pomodoro')
        pomodoro.toggle()
        self.run_out(pomodoro)
        self.assertEqual(self.sounds, [True])                     # ringing, on a loop
        self.assertEqual(pomodoro.phase, 'Break')
        self.assertIsNone(pomodoro.ends)                          # the break has not started
        self.assertTrue(dock.busy())                              # a tucked dock stays out for it
        pomodoro.tick()
        self.assertIsNone(pomodoro.ends)
        pomodoro.click_now(pomodoro.rect().center())              # a click on it: quiet, still waiting
        self.assertEqual(self.sounds, [True, False])
        self.assertTrue(self.alarm.ringing(pomodoro))
        self.assertIsNone(pomodoro.ends)
        self.assertIsNone(pomodoro.card)                          # its own card did not open over it
        self.buttons(pomodoro)['Start break'].click()             # confirmed: the break starts
        self.assertFalse(self.alarm.ringing(pomodoro))
        self.assertIsNotNone(pomodoro.ends)
        self.assertAlmostEqual(pomodoro.remaining(), pomodoro.BREAK, delta=2)
        self.run_out(pomodoro)                                    # and after the break, focus waits the same way
        self.assertEqual((pomodoro.phase, pomodoro.round, pomodoro.ends), ('Focus', 2, None))
        self.assertIn('Start focus', self.buttons(pomodoro))
        self.buttons(pomodoro)['Not yet'].click()                 # not yet: quiet, and focus waits, ready
        self.assertFalse(self.alarm.ringing(pomodoro))
        self.assertIsNone(pomodoro.ends)
        self.assertEqual(self.sounds[-1], False)

    def test_pressing_the_card_quiets_it_without_answering(self):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        dock = self.dock()
        pomodoro = next(t for t in dock.tiles if t.ID == 'pomodoro')
        pomodoro.toggle()
        self.run_out(pomodoro)
        card = self.alarm._ringing[pomodoro]
        press = QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(5, 5), QPointF(5, 5), Qt.LeftButton,
                            Qt.LeftButton, Qt.NoModifier)
        card.mousePressEvent(press)
        self.assertEqual(self.sounds, [True, False])
        self.assertTrue(self.alarm.ringing(pomodoro))
        self.assertIsNone(pomodoro.ends)

    def test_skip_and_reset_never_ring(self):
        dock = self.dock()
        pomodoro = next(t for t in dock.tiles if t.ID == 'pomodoro')
        pomodoro.toggle()
        pomodoro.skip()
        self.assertEqual(self.sounds, [])
        self.assertIsNotNone(pomodoro.ends)                       # skipped while running: runs on
        self.run_out(pomodoro)
        pomodoro.reset()                                          # reset while ringing: quiet
        self.assertFalse(self.alarm.ringing())
        self.assertEqual(self.sounds, [True, False])

    def test_reset_starts_the_card_over_from_round_one(self):
        from PySide6.QtWidgets import QPushButton
        dock = self.dock()
        pomodoro = next(t for t in dock.tiles if t.ID == 'pomodoro')
        pomodoro.toggle()
        for _ in range(4):                                        # focus, break, focus, break: round 3
            pomodoro.skip()
        self.assertEqual((pomodoro.phase, pomodoro.round), ('Focus', 3))
        pomodoro.click_now(pomodoro.rect().center())
        self.assertIn('round 3 of 4', pomodoro.phase_label.text())
        reset = next(b for b in pomodoro.card.findChildren(QPushButton) if b.text() == 'Reset')
        reset.click()
        self.assertEqual((pomodoro.phase, pomodoro.round, pomodoro.ends), ('Focus', 1, None))
        self.assertEqual(pomodoro.phase_label.text(), 'Focus · round 1 of 4')   # the open card shows it
        self.assertEqual(pomodoro.big.text(), '25:00')
        pomodoro.card.close()

    def test_timer_rings_and_again_restarts_it(self):
        dock = self.dock()
        timer = next(t for t in dock.tiles if t.ID == 'timer')
        timer.start(3)
        self.run_out(timer)
        self.assertTrue(self.alarm.ringing(timer))
        self.assertIsNone(timer.ends)
        self.assertEqual(set(self.buttons(timer)), {'Done', 'Again'})
        self.buttons(timer)['Again'].click()
        self.assertFalse(self.alarm.ringing(timer))
        self.assertAlmostEqual(timer.remaining(), 180, delta=2)
        self.run_out(timer)
        self.buttons(timer)['Done'].click()
        self.assertIsNone(timer.ends)
        self.assertEqual(self.sounds, [True, False, True, False])

    def test_one_sound_while_two_ring(self):
        dock = self.dock()
        timer = next(t for t in dock.tiles if t.ID == 'timer')
        pomodoro = next(t for t in dock.tiles if t.ID == 'pomodoro')
        timer.start(1)
        pomodoro.toggle()
        self.run_out(timer)
        self.run_out(pomodoro)
        self.assertEqual(self.sounds, [True])
        self.alarm.hush(timer)
        self.assertEqual(self.sounds, [True])                     # the Pomodoro is still unheard
        self.buttons(pomodoro)['Not yet'].click()
        self.assertEqual(self.sounds, [True, False])
        self.assertTrue(self.alarm.ringing(timer))                # heard, still waiting for its answer

    def test_timers_keep_time_behind_a_full_screen_game(self):
        dock = self.dock()
        timer = next(t for t in dock.tiles if t.ID == 'timer')
        timer.start(1)
        import time
        timer.ends = time.monotonic() - 1
        dock.full_screen = True
        dock.tick()
        self.assertTrue(self.alarm.ringing(timer))

    def test_taking_the_widget_off_stops_it(self):
        dock = self.dock()
        timer = next(t for t in dock.tiles if t.ID == 'timer')
        timer.start(1)
        self.run_out(timer)
        dock.cfg['widgets'] = ['stopwatch']
        dock.rebuild()
        self.assertFalse(self.alarm.ringing())
        self.assertEqual(self.sounds, [True, False])

    def test_volume_scales_the_ringtone(self):
        import array
        import wave
        source = self.folder / 'tone.wav'
        with wave.open(str(source), 'wb') as writer:
            writer.setnchannels(1)
            writer.setsampwidth(2)
            writer.setframerate(8000)
            writer.writeframes(array.array('h', [20000, -20000, 1000, 0]).tobytes())
        self.assertEqual(self.alarm.gain(100), 1.0)
        self.assertAlmostEqual(self.alarm.gain(40), 0.16)
        quieter = self.alarm.scaled(str(source), 40, str(self.folder / 'sounds'))
        with wave.open(quieter, 'rb') as reader:
            self.assertEqual(list(array.array('h', reader.readframes(4))), [3200, -3200, 160, 0])
        self.assertEqual(self.alarm.scaled(str(source), 40, str(self.folder / 'sounds')), quieter)
        other = self.alarm.scaled(str(source), 70, str(self.folder / 'sounds'))
        self.assertEqual(os.listdir(self.folder / 'sounds'), [os.path.basename(other)])   # one kept
        broken = self.folder / 'broken.wav'
        broken.write_bytes(b'not a wave')
        self.assertEqual(self.alarm.scaled(str(broken), 40, str(self.folder / 'sounds')), str(broken))

    def test_ringing_takes_the_volume_setting(self):
        dock = self.dock()
        self.assertEqual(dock.cfg['alarm_volume'], 40)                # softer by default
        dock.cfg['alarm_volume'] = 25
        timer = next(t for t in dock.tiles if t.ID == 'timer')
        timer.start(1)
        self.run_out(timer)
        self.assertEqual(self.alarm.VOLUME, 25)
        self.alarm.set_volume(60)                                     # Settings' slider while it rings
        self.assertEqual(self.sounds, [True, True])
        self.alarm.hush(timer)
        self.alarm.set_volume(30)
        self.assertEqual(self.sounds, [True, True, False])

    def test_settings_has_the_alarm_volume(self):
        from dockline.settings_window import SettingsWindow
        dock = self.dock()
        settings = SettingsWindow(dock)
        try:
            settings.alarm_volume.setValue(55)
            self.assertEqual(dock.cfg['alarm_volume'], 55)
            self.assertEqual(self.alarm.VOLUME, 55)
        finally:
            settings.close()

    def test_windows_has_a_ringtone(self):
        self.assertTrue(self.alarm.ringtone(), 'no Alarm01.wav or Ring01.wav in Windows\\Media')


class DisplayTests(unittest.TestCase):
    """The main dock follows Windows' main display (stand-in displays and docks)."""

    def setUp(self):
        from dockline import docks

        class Screen:
            def __init__(self, name):
                self._name = name

            def name(self):
                return self._name

        class FakeDock:
            made = []

            def __init__(self, cfg, screen=None, main=True):
                self.target_screen, self.main, self.multi, self.tiles, self.others = screen, main, False, [], []
                self.alive = True
                self.stopped = False
                FakeDock.made.append(self)

            def screen_alive(self):
                return self.target_screen in docks_module.QGuiApplication.screens()

            def move_to(self, screen):
                self.target_screen = screen

            def start(self): pass
            def stop(self): self.stopped = True
            def dispose(self): self.stopped = True
            def screens_changed(self): self.settled = getattr(self, 'settled', 0) + 1

        class Gui:
            primary = None
            shown = []

            @classmethod
            def primaryScreen(cls):
                return cls.primary

            @classmethod
            def screens(cls):
                return list(cls.shown)

        docks_module = docks
        self.docks, self.Screen, self.Gui = docks, Screen, Gui
        self.saved = docks.Dock, docks.QGuiApplication, win.taskbar_settings
        docks.Dock, docks.QGuiApplication = FakeDock, Gui
        win.taskbar_settings = lambda: (True, 0)

    def tearDown(self):
        self.docks.Dock, self.docks.QGuiApplication, win.taskbar_settings = self.saved

    def test_main_monitor_off_and_back(self):
        dell, typec = self.Screen('DISPLAY1'), self.Screen('DISPLAY2')
        self.Gui.primary, self.Gui.shown = dell, [dell, typec]
        group = self.docks.Docks(Config(None))
        group.main.target_screen = dell
        group.sync()
        self.assertIs(group.main.target_screen, dell)
        self.assertEqual(list(group.extra), ['DISPLAY2'])
        second = group.extra['DISPLAY2']
        # the main monitor is turned off: Windows makes the other one main
        self.Gui.primary, self.Gui.shown = typec, [typec]
        group.sync()
        self.assertIs(group.main.target_screen, typec)          # the full dock, with its widgets, moved
        self.assertEqual(group.extra, {})
        self.assertTrue(second.stopped)
        # and back on
        self.Gui.primary, self.Gui.shown = dell, [dell, typec]
        group.sync()
        self.assertIs(group.main.target_screen, dell)
        self.assertEqual(list(group.extra), ['DISPLAY2'])
        group.displays_changed()                      # every dock lets go of its pop-ups first
        self.assertTrue(all(getattr(d, 'settled', 0) for d in group.all()))


class StyleTests(unittest.TestCase):
    def test_settings_colours_stay_valid_at_every_glass_opacity(self):
        """At 80% the panels' shade came to 264 of 255: Qt took the colour as invalid and drew them black."""
        import re
        from dockline import look as L
        for name in ('glass', 'glass_light'):
            for opacity in range(0, 101, 5):
                css = L.settings_css(L.LOOKS[name], opacity)
                for alpha in re.findall(r'rgba\(\d+,\s*\d+,\s*\d+,\s*(\d+)\)', css):
                    self.assertLessEqual(int(alpha), 255, (name, opacity))


class GlassWordsTests(unittest.TestCase):
    """On the Glass bar the words change colour to read over what is behind them (look.words_at), as
    Keytap's pop-up's do, and the glass keeps its own tint (2026-11-30: the weather's "Drizzle" and
    the date were faint on the bar)."""

    def bar(self, left: QColor, right: QColor):
        """A frosted window, half over left and half over right, with a tile in it painting the dark
        Glass look's main and dim text over each half."""
        from PySide6.QtCore import QPoint, QRectF
        from PySide6.QtGui import QImage, QPainter, QPixmap
        from PySide6.QtWidgets import QWidget
        from dockline import look as L, suitetheme as theme
        look = L.LOOKS['glass']
        L.ADAPT = {look.c(look.text).rgba(): 'text', look.c(look.sub).rgba(): 'dim'}
        self.addCleanup(setattr, L, 'ADAPT', {})
        saved = theme._glass
        theme._glass = True
        self.addCleanup(setattr, theme, '_glass', saved)
        window = QWidget()
        window.resize(400, 60)
        window.setProperty(theme._FROSTED, True)
        window.setProperty(theme._OWN_WORDS, True)
        image = QImage(400, 60, QImage.Format_RGB32)
        image.fill(left)
        for y in range(60):
            for x in range(200, 400):
                image.setPixelColor(x, y, right)
        window._suite_shot = QPixmap.fromImage(image)
        window._suite_shot_at = window.mapToGlobal(QPoint(0, 0))
        painted = {}

        class Tile(QWidget):
            def paintEvent(self, _):
                L.PAINTING = self                       # as the dock's tiles say (widgets.Tile.paintEvent)
                p = QPainter(self)
                for name, rect in (('left', QRectF(10, 0, 180, 30)), ('right', QRectF(210, 0, 180, 30)),
                                   ('both', QRectF(100, 0, 200, 30))):
                    for role, colour in (('text', look.c(look.text)), ('dim', look.c(look.sub)),
                                         ('chip', L.on_chip(look))):
                        painted[(name, role)] = L.words_at(p, rect, colour)
                    L.text(p, rect, 'Drizzle', look.c(look.sub), 13)
                p.end()
                L.PAINTING = None

        tile = Tile(window)
        tile.setGeometry(0, 10, 400, 40)
        canvas = QPixmap(400, 60)
        window.render(canvas)
        painted['fill'] = theme._frost_fill(window)                     # the glass's own tint, kept as it is
        window.deleteLater()
        return painted

    def test_words_take_the_colour_that_reads_over_what_is_behind(self):
        from dockline import suitetheme as theme
        painted = self.bar(QColor(250, 250, 250), QColor(12, 12, 16))
        fill = painted['fill']
        for side, light in (('left', False), ('right', True)):
            text, words = painted[(side, 'text')]
            dim, _ = painted[(side, 'dim')]
            self.assertIsNotNone(words)
            self.assertEqual(words.light, light, side)
            behind = QColor(250, 250, 250) if side == 'left' else QColor(12, 12, 16)
            a = fill.alphaF()
            glass = QColor(round(behind.red() * (1 - a) + fill.red() * a), round(behind.green() * (1 - a) + fill.green() * a),
                           round(behind.blue() * (1 - a) + fill.blue() * a))
            self.assertGreaterEqual(theme._contrast(theme._relative(text), theme._relative(glass)), theme.WORDS_READ)
            self.assertGreaterEqual(theme._contrast(theme._relative(dim), theme._relative(glass)), theme.DIM_READ)
            self.assertNotEqual(dim.rgb(), text.rgb())                                  # still plainly the lesser line
            self.assertEqual(dim.alpha(), 255)                                          # solid, not see-through white
        self.assertIsNotNone(painted[('both', 'text')][1].halo)                         # over both: a thin outline
        self.assertIsNone(painted[('left', 'text')][1].halo)                            # over one: none
        chip, words = painted[('left', 'chip')]
        self.assertIsNone(words)                                                        # other colours stay as they are

    def test_off_the_glass_bar_colours_stay(self):
        from dockline import look as L
        from PySide6.QtGui import QPainter, QPixmap
        look = L.LOOKS['glass']
        L.ADAPT = {look.c(look.text).rgba(): 'text'}
        self.addCleanup(setattr, L, 'ADAPT', {})
        pixmap = QPixmap(20, 20)
        p = QPainter(pixmap)
        colour, words = L.words_at(p, QRectF(0, 0, 20, 20), look.c(look.text))
        p.end()
        self.assertEqual(colour.rgba(), look.c(look.text).rgba())
        self.assertIsNone(words)

    def test_card_words_have_no_shadow_under_them(self):
        """The dark Glass bar's soft shadow (L.HALO) fell under every word painted on its cards too -
        the AI Limits card's "Session", "8%" and "4h 35m" - and blurred them (the user, 2026-12-01).
        Off the bar's own tiles, words are drawn as they are."""
        from PySide6.QtGui import QImage, QPainter
        from dockline import look as L
        saved = L.HALO, L.PAINTING
        self.addCleanup(setattr, L, 'HALO', saved[0])
        self.addCleanup(setattr, L, 'PAINTING', saved[1])

        def drawn(halo, painting) -> bytes:
            L.HALO, L.PAINTING = halo, painting
            image = QImage(80, 30, QImage.Format_ARGB32)
            image.fill(QColor(246, 246, 248))
            p = QPainter(image)
            L.text(p, QRectF(0, 0, 80, 30), 'Session', QColor('#18181b'), 12, 600)
            L.weather_mark(p, QRectF(50, 0, 30, 30), 'rain', QColor('#18181b'), 20)
            p.end()
            return bytes(image.constBits())

        plain = drawn(None, None)
        self.assertEqual(drawn(QColor(0, 0, 0, 110), None), plain)          # on a card: no shadow
        tile = QWidget()
        self.addCleanup(tile.deleteLater)
        self.assertNotEqual(drawn(QColor(0, 0, 0, 110), tile), plain)       # the bar's tile keeps it


    def test_words_never_ask_the_painter_for_its_device(self):
        """painter.device() on a widget gave PySide a second wrapper of it, and letting that go broke
        the real one: the next Python paintEvent crashed Dockline - every AI card opened on the Glass
        bar in 0.5.45 (the user, 2026-11-30). Only the tile being painted (L.PAINTING) is read."""
        from PySide6.QtGui import QPainter, QPixmap
        from dockline import look as L
        look = L.LOOKS['glass']
        L.ADAPT = {look.c(look.text).rgba(): 'text', look.c(look.sub).rgba(): 'dim'}
        self.addCleanup(setattr, L, 'ADAPT', {})

        class Watched(QPainter):
            def device(self):
                raise AssertionError('painter.device() asked')

        pixmap = QPixmap(40, 20)
        p = Watched(pixmap)
        try:
            for colour in (look.c(look.text), look.c(look.sub)):
                shade, words = L.words_at(p, QRectF(0, 0, 40, 20), colour)    # a card's ring, not a tile
                self.assertEqual(shade.rgba(), colour.rgba())
                self.assertIsNone(words)
                L.text(p, QRectF(0, 0, 40, 20), 'Weekly', colour, 12)
        finally:
            QPainter.end(p)


class TrayButtonTests(unittest.TestCase):
    def test_hidden_icons_button_found_by_its_changing_name(self):
        """Windows build 26300 names it 'Show Hidden Icons Hide'; it was 'Show Hidden Icons'."""
        from dockline import uia
        listed = ['Touch Keyboard', 'Show Desktop', 'Volume Headphones (Protocol Max): 20%',
                  'Tray Input Indicator English (United States)']
        for name in ('Show Hidden Icons Hide', 'Show Hidden Icons', 'show hidden icons',
                     '显示隐藏的图标'):
            buttons = [(None, n, 'SystemTray.NormalButton') for n in listed + [name]]
            self.assertEqual(uia._choose(buttons)[1], name)
        self.assertIsNone(uia._choose([(None, n, 'SystemTray.NormalButton') for n in listed]))


class UacRequestTests(unittest.TestCase):
    """A UAC prompt Windows parks on the taskbar ('Zen Installer is requesting your permission') did
    not come up from Dockline (2026-12-02). Dockline tries the usual way, then presses Explorer's own
    task button for it, with the hidden taskbar brought up see-through meanwhile."""

    def test_task_button_found_by_window_title(self):
        from dockline import uia
        title = 'Zen Installer is requesting your permission'
        buttons = [(None, n, 'Taskbar.TaskListButtonAutomationPeer') for n in
                   ('Zen Browser', 'Zen Installer is requesting', 'File Explorer - 2 running windows')]
        self.assertIsNone(uia.task_button(buttons, title))
        for name in (title, title + ' - 1 running window', '  Zen Installer is  requesting your permission'):
            found = uia.task_button(buttons + [(None, name, 'Taskbar.TaskListButtonAutomationPeer')], title)
            self.assertEqual(found[1], name)
        self.assertIsNone(uia.task_button(buttons, ''))
        grouped = buttons + [(None, 'Consent UI for administrative applications - 1 running window',
                              'Taskbar.TaskListButtonAutomationPeer')]          # Explorer groups by app
        self.assertEqual(uia.task_button(grouped, title, 'Consent UI for administrative applications')[1],
                         grouped[-1][1])

    def _bring_up(self, uac: bool, secure: bool = False, gone: bool = False):
        from unittest import mock
        from dockline import veil
        with mock.patch.object(win, 'activate') as activate, \
                mock.patch.object(win.user32, 'SwitchToThisWindow') as switch, \
                mock.patch.object(win, 'is_uac_request', return_value=uac), \
                mock.patch.object(win, 'window_title', return_value='Zen Installer is requesting your permission'), \
                mock.patch.object(win, 'program_name', return_value='Consent UI'), \
                mock.patch.object(win, 'secure_desktop_up', return_value=secure), \
                mock.patch.object(win.user32, 'IsWindow', return_value=not gone), \
                mock.patch.object(veil.QTimer, 'singleShot', side_effect=lambda ms, fn: fn()), \
                mock.patch.object(veil, 'TaskPress') as press:
            veil.bring_up('dock', 1234)
            if uac:                      # switched to while still minimised; never restored first
                switch.assert_called_once_with(1234, True)
                activate.assert_not_called()
            else:
                activate.assert_called_once_with(1234)
                switch.assert_not_called()
            return press

    def test_explorer_button_pressed_when_usual_way_fails(self):
        press = self._bring_up(True)
        press.assert_called_once_with('dock', ('Zen Installer is requesting your permission', 'Consent UI'))
        press.return_value.start.assert_called_once_with()

    def test_no_press_when_prompt_came_up_or_for_other_windows(self):
        self._bring_up(True, secure=True).assert_not_called()
        self._bring_up(True, gone=True).assert_not_called()
        self._bring_up(False).assert_not_called()

    def test_task_press_shows_hidden_taskbar_only_meanwhile(self):
        """With the taskbar hidden it comes up see-through for the press and goes back after."""
        from unittest import mock
        from PySide6.QtCore import QObject
        from dockline import veil
        QApplication.instance() or QApplication([])
        dock = QObject()
        dock.taskbar = mock.Mock()
        dock.cfg = {'hide_taskbar': True}
        calls = []
        with mock.patch.object(win, 'taskbar_visible', return_value=False), \
                mock.patch.object(veil, 'clear_taskbars', side_effect=lambda on: calls.append(('clear', on))), \
                mock.patch.object(win, 'show_taskbars', side_effect=lambda on: calls.append(('show', on))), \
                mock.patch.object(veil, 'bring_up_taskbar', side_effect=lambda: calls.append('up')), \
                mock.patch.object(win, 'secure_desktop_up', return_value=False), \
                mock.patch.object(veil.uia, 'press_task_button', side_effect=[False, True]) as press, \
                mock.patch.object(veil.QTimer, 'singleShot', side_effect=lambda ms, fn: fn()):
            task = veil.TaskPress(dock, ('Zen Installer is requesting your permission', 'Consent UI'))
            task.start()
            self.assertEqual(calls, [('clear', True), ('show', True), 'up'])
            task.step()
            self.assertEqual(len(calls), 3)              # not found yet: the taskbar stays up
            task.step()
            press.assert_called_with('Zen Installer is requesting your permission', 'Consent UI')
            self.assertEqual(calls[3:], [('show', False), ('clear', False)])
            task.step()                                  # done: nothing more
            self.assertEqual(press.call_count, 2)

    def test_only_consent_windows_are_uac_requests(self):
        from unittest import mock
        with mock.patch.object(win, 'process_path', return_value=r'C:\Windows\System32\consent.exe'):
            self.assertTrue(win.is_uac_request(1))
        with mock.patch.object(win, 'process_path', return_value=r'C:\Program Files\Zen\zen.exe'):
            self.assertFalse(win.is_uac_request(1))
        with mock.patch.object(win, 'process_path', return_value=''), \
                mock.patch.object(win, 'process_exe', return_value='consent.exe'):
            self.assertTrue(win.is_uac_request(1))          # its path refused: the process list's name
        with mock.patch.object(win, 'process_path', return_value=''), \
                mock.patch.object(win, 'process_exe', return_value=''):
            self.assertFalse(win.is_uac_request(1))
        self.assertEqual(win.process_exe(os.getpid()).lower(), os.path.basename(sys.executable).lower())


class TrayOpeningTests(unittest.TestCase):
    def test_taskbar_brought_up_without_keys(self):
        """Keys an ordinary program sends are dropped while an administrator's window (Task Manager)
        is in front: the taskbar is made the active window instead, Win+B only if that is refused."""
        from unittest import mock
        from dockline import veil
        pressed, front = [], [0]
        with mock.patch.object(win.user32, 'FindWindowW', lambda cls, title: 77),                 mock.patch.object(win, 'activate', lambda hwnd: front.__setitem__(0, hwnd)),                 mock.patch.object(win.user32, 'GetForegroundWindow', lambda: front[0]),                 mock.patch.object(win, 'press', lambda *keys: pressed.append(keys)):
            veil.bring_up_taskbar()
            self.assertEqual(pressed, [])
            front[0] = 0                                                         # an administrator's window in front
            with mock.patch.object(win, 'activate', lambda hwnd: None):        # refused
                veil.bring_up_taskbar()
            self.assertEqual(pressed, [(win.VK_LWIN, ord('B'))])


    def test_start_opened_without_keys(self):
        """The Start button asks the taskbar to open Start (keys are dropped while an administrator's
        window is in front); the Windows key only when there is no taskbar to ask."""
        from unittest import mock
        posted, pressed, tray = [], [], [77]
        with mock.patch.object(win.user32, 'FindWindowW', lambda cls, title: tray[0]), \
                mock.patch.object(win.user32, 'PostMessageW', lambda *a: posted.append(a) or 1), \
                mock.patch.object(win, 'press', lambda *keys: pressed.append(keys)):
            from dockline.widgets import StartTile
            StartTile.click(None, None)
            self.assertEqual(posted, [(77, win.WM_SYSCOMMAND, win.SC_TASKLIST, 0)])
            self.assertEqual(pressed, [])
            tray[0] = 0
            win.open_start()
            self.assertEqual(pressed, [(win.VK_LWIN,)])

    def test_shell_buttons_work_over_an_administrators_window(self):
        """Search, notifications, Task View and Task Manager press their keys as before, and take
        another way only while an administrator's window in front would drop them. Show desktop
        always asks the taskbar."""
        from unittest import mock
        pressed, opened, posted, dropped = [], [], [], [False]
        with mock.patch.object(win, 'keys_dropped', lambda: dropped[0]), \
                mock.patch.object(win, 'press', lambda *keys: pressed.append(keys)), \
                mock.patch.object(win, 'shell_open', lambda what, *a: opened.append(what) or True), \
                mock.patch.object(win.user32, 'FindWindowW', lambda cls, title: 77), \
                mock.patch.object(win.user32, 'PostMessageW', lambda *a: posted.append(a) or 1):
            actions = (win.windows_search, win.notification_center, win.task_manager)
            for action in actions:
                action()
            self.assertEqual(len(pressed), 3)
            self.assertEqual(opened, [])
            dropped[0] = True
            for action in actions:
                action()
            self.assertEqual(len(pressed), 3)
            self.assertEqual(opened, ['ms-search:', 'ms-actioncenter:', 'taskmgr.exe'])
            win.show_desktop()
            self.assertEqual(posted, [(77, 0x0111, 407, 0)])
            self.assertEqual(len(pressed), 3)

            # quick settings and Task View: the notification center first, the keys once it is in front
            opened.clear()
            queue = []
            win.through_notification_center((win.VK_LWIN, ord('A')), lambda ms, step: queue.append(step))
            self.assertEqual(opened, ['ms-actioncenter:'])
            queue.pop(0)()                                   # still behind the administrator's window
            self.assertEqual(len(pressed), 3)
            dropped[0] = False                               # the notification center is in front
            queue.pop(0)()
            queue.pop(0)()
            self.assertEqual(pressed[-1], (win.VK_LWIN, ord('A')))
            win.through_notification_center((win.VK_LWIN, 0x09), lambda ms, step: queue.append(step))
            self.assertEqual(pressed[-1], (win.VK_LWIN, 0x09))   # keys get through: pressed at once

class WindowsTests(unittest.TestCase):
    """Reads only: nothing on screen changes."""

    def test_keyboards_read(self):
        layouts = win.keyboards()
        self.assertTrue(layouts)
        self.assertTrue(win.locale_of(layouts[0]))

    def test_only_windows_own_panels_over_the_dock_are_closed(self):
        """Start, Search and the like are found by the program that draws them, and only where they
        cover the window asked about; Esc goes only to that same window."""
        from unittest import mock
        windows = {
            1: ('C:\\Windows\\SystemApps\\Microsoft.Windows.StartMenuExperienceHost_cw5n1h2txyewy\\'
                'StartMenuExperienceHost.exe', 'Windows.UI.Core.CoreWindow', (560, 200, 1360, 1030)),
            2: (r'C:\Riot Games\VALORANT\live\ShooterGame\Binaries\Win64\VALORANT-Win64-Shipping.exe',
                'VALORANTUnrealWindow', (0, 0, 1920, 1080)),
            3: (r'C:\Windows\explorer.exe', 'XamlExplorerHostIslandWindow', (0, 0, 1920, 1080)),
            4: (r'C:\Windows\explorer.exe', 'Shell_TrayWnd', (0, 1032, 1920, 1080)),
            5: (r'C:\Windows\SystemApps\MicrosoftWindows.Client.CBS_cw5n1h2txyewy\SearchHost.exe',
                'Windows.UI.Core.CoreWindow', (-1600, 100, -400, 900)),         # on the other screen
        }
        panel = (700, 850, 1160, 1020)
        front = [1]
        presses = []
        with mock.patch.object(win, 'foreground', lambda: front[0]), \
                mock.patch.object(win, 'window_pid', lambda hwnd: hwnd), \
                mock.patch.object(win, 'process_path', lambda pid: windows[pid][0]), \
                mock.patch.object(win, '_class_name', lambda hwnd: windows[hwnd][1]), \
                mock.patch.object(win, 'window_rect', lambda hwnd: panel if hwnd == 99 else windows[hwnd][2]), \
                mock.patch.object(win, 'press', lambda *keys: presses.append(keys)):
            found = {}
            for hwnd in windows:
                front[0] = hwnd
                found[hwnd] = win.shell_over(99)
            self.assertEqual(found, {1: 1, 2: 0, 3: 3, 4: 0, 5: 0})
            front[0] = 1
            self.assertTrue(win.dismiss_shell(1))
            front[0] = 2                                      # Start already gone: the game is in front
            self.assertFalse(win.dismiss_shell(1))
            self.assertEqual(presses, [(win.VK_ESCAPE,)])

    def test_maximised_window_is_not_full_screen(self):
        # Worked out from the window and display alone: the real foreground window (a game the user was
        # playing) once decided this test.
        whole, free, docked = (0, 0, 1920, 1080), (0, 0, 1920, 1080), (0, 0, 1920, 1028)
        bare, titled = 0x16000000, 0x16CF0000                 # WS_POPUP-like; WS_OVERLAPPEDWINDOW
        self.assertFalse(win.covers_display(bare, True, whole, whole, free), 'maximised Discord, nothing kept')
        self.assertTrue(win.covers_display(bare, True, whole, whole, docked), 'Edge video full screen, bar docked')
        self.assertFalse(win.covers_display(titled, True, docked, whole, docked), 'a maximised window')
        self.assertTrue(win.covers_display(bare, False, whole, whole, docked), 'a game')
        self.assertTrue(win.covers_display(bare, False, (-1920, 719, 0, 1919), (-1920, 719, 0, 1919),
                                           (-1920, 719, 0, 1854)), 'on the second display')
        self.assertFalse(win.covers_display(bare, False, (0, 0, 800, 600), whole, docked), 'a small pop-up')
        self.assertTrue(win.covers_display(bare, False, (0, 0, 1920, 1079), whole, docked),
                        'VALORANT windowed full screen while another display has the focus')
        self.assertFalse(win.covers_display(bare, False, (0, 0, 1920, 1000), whole, docked), 'well short')

    def test_search_is_not_a_full_screen_app(self):
        # Windows 11 26300 draws Search in ShellHost's display-sized window with no title bar: the bar
        # slid away while Search was open (2026-12-03). By its class, or by its program for the next one.
        from unittest import mock
        info = win._MonitorInfo()
        for cls, program in (('ShellUXFrameWindowClass', r'C:\Windows\System32\ShellHost.exe'),
                             ('Windows.UI.Some.NewFrame', r'C:\Windows\SystemApps\X\SearchHost.exe')):
            with mock.patch.object(win, 'front_on_display', return_value=(7, info)), \
                    mock.patch.object(win, '_class_name', return_value=cls), \
                    mock.patch.object(win, 'window_pid', return_value=1234), \
                    mock.patch.object(win, 'process_path', return_value=program):
                self.assertFalse(win.full_screen_in_front(1), cls)
        self.assertFalse(win.shell_program(r'C:\Program Files\Some Game\game.exe'))
        self.assertTrue(win.shell_program(r'C:\Windows\System32\ShellHost.exe'))


class NoticesTests(Temp):
    def store(self):
        """A stand-in for Windows' notification store, with its tables' real column names."""
        import sqlite3
        path = str(self.folder / 'wpndatabase.db')
        db = sqlite3.connect(path)
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('CREATE TABLE Notification (Id INTEGER PRIMARY KEY, HandlerId INTEGER, Type TEXT, '
                   'Tag TEXT, "Group" TEXT)')
        db.execute('CREATE TABLE NotificationHandler (RecordId INTEGER PRIMARY KEY, PrimaryId TEXT)')
        db.execute('CREATE TABLE HandlerSettings (HandlerId INTEGER, SettingKey TEXT, Value INTEGER)')
        db.executemany('INSERT INTO NotificationHandler VALUES (?, ?)', [
            (1, 'Claude_pzs8sxrjxfjjc!Claude'), (2, 'Microsoft.ScreenSketch_8wekyb3d8bbwe!App'),
            (3, 'com.quiet.app'), (4, 'com.discord'),
            (5, 'Microsoft.YourPhone_8wekyb3d8bbwe!YourPhoneNotifications_com.instagram.android'),
            (6, 'MicrosoftWindows.CrossDevice_cw5n1h2txyewy!NewPhotoToast_1')])
        db.executemany('INSERT INTO HandlerSettings VALUES (?, ?, ?)', [
            (1, 's:banner', 1), (3, 's:banner', 0)])
        db.executemany('INSERT INTO Notification VALUES (?, ?, ?, ?, ?)', [
            (5, 1, 'toast', 'idle-a', 'session-a'), (6, 1, 'tile', '', ''), (7, 1, 'badge', '', '')])
        db.commit()
        return path, db

    def add(self, db, *row):
        db.execute('INSERT INTO Notification VALUES (?, ?, ?, ?, ?)', row)
        db.commit()

    def test_new_toasts_are_noticed_once(self):
        """What is there at start is no news; a new toast is, once; tiles, badges and removals are not;
        nor a toast replacing one already seen (Claude's per-session status at each turn's end), a
        screenshot confirmation, or an app whose banners are off in Windows Settings."""
        from dockline.notices import Notices
        path, db = self.store()
        notices = Notices(path=path)
        heard = []
        notices.arrived.connect(heard.append)
        notices.start()
        self.assertEqual((notices.newest, heard), (5, []))
        notices.look()
        self.assertEqual(heard, [])                                # nothing changed: not even read
        self.add(db, 8, 1, 'tile', '', '')
        notices.look()
        self.assertEqual(heard, [])
        db.execute('DELETE FROM Notification WHERE Id = 5')
        self.add(db, 9, 1, 'toast', 'idle-a', 'session-a')         # the same status, replaced
        notices.look()
        self.assertEqual(heard, [])
        self.add(db, 10, 2, 'toast', '', '')                       # "Screenshot copied to clipboard"
        self.add(db, 11, 3, 'toast', 't', '')                      # banners off for this app
        notices.look()
        self.assertEqual(heard, [])
        self.add(db, 14, 5, 'toast', 'p1', '')                     # the phone's, through Phone Link
        self.add(db, 15, 6, 'toast', 'p2', '')                     # a new photo on the phone
        notices.look()
        self.assertEqual(heard, [])
        self.add(db, 16, 4, 'toast', 'm1', '')                     # a message in an app on this PC
        self.add(db, 17, 1, 'toast', 'idle-b', 'session-b')        # another session's first
        notices.look()
        self.assertEqual(heard, ['com.discord'])                   # once a look, however many
        db.execute('DELETE FROM Notification WHERE Id = 17')       # dismissed: no news
        db.commit()
        notices.look()
        self.assertEqual((len(heard), notices.newest), (1, 17))
        notices.stop()
        db.close()

    def test_notifications_bring_the_dock_out_at_most_once_a_minute(self):
        from unittest import mock
        from dockline import dock as dock_module
        from dockline.dock import Dock
        cfg = Config(None)
        cfg['widgets'] = ['start', 'apps', 'clock']
        dock = Dock(cfg, testing=True)
        shown = []
        clock = [1000.0]
        with mock.patch.object(dock, 'alert', lambda **kw: shown.append(kw)), \
                mock.patch.object(dock_module.time, 'monotonic', lambda: clock[0]):
            dock.notice_arrived('a')
            dock.notice_arrived('b')
            clock[0] += dock_module.NOTICE_GAP + 1
            dock.notice_arrived('c')
        self.assertEqual(shown, [{'setting': 'alert_notices'}] * 2)
        dock.hide()

    def test_no_store_is_quiet(self):
        from dockline.notices import Notices
        notices = Notices(path=str(self.folder / 'missing.db'))
        notices.start()
        notices.look()
        self.assertIsNone(notices.newest)
        notices.stop()


class AIUsageTests(Temp):
    def write_claude(self, token: str, expires_in: float) -> Path:
        import json
        import time
        path = self.folder / '.claude' / '.credentials.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({'claudeAiOauth': {
            'accessToken': token, 'refreshToken': 'r', 'subscriptionType': 'pro',
            'expiresAt': int((time.time() + expires_in) * 1000)}}), 'utf-8')
        return path

    def test_expired_claude_sign_in_is_renewed_by_the_cli(self):
        """Claude Code in the desktop app never renews ~/.claude/.credentials.json, so its token
        expires 8 hours after the CLI's last use: the CLI renews it, and the usage is read again."""
        from dockline import ai
        usage = {'five_hour': {'utilization': 12, 'resets_at': '2030-01-01T00:00:00Z'},
                 'seven_day': {'utilization': 45, 'resets_at': '2030-01-05T00:00:00Z'}}
        sent, renewals = [], []

        def opener(url, headers=None, **_):
            sent.append(headers['Authorization'])
            if headers['Authorization'] != 'Bearer new':
                raise ai._HttpStatus(401)
            return usage

        def renew(works=True):
            def go():
                renewals.append(1)
                if works:
                    self.write_claude('new', 8 * 3600)
                return works
            return go

        self.write_claude('old', -3600)                     # expired an hour ago
        state = ai.fetch_claude(self.folder, opener, renew())
        self.assertTrue(state['connected'])
        self.assertEqual((sent, len(renewals)), (['Bearer new'], 1))     # renewed before asking
        self.assertEqual([w['used'] for w in state['windows']], [12, 45])

        sent.clear(), renewals.clear()
        self.write_claude('old', 3600)                      # not expired by its clock, refused by the server
        state = ai.fetch_claude(self.folder, opener, renew())
        self.assertTrue(state['connected'])
        self.assertEqual((sent, len(renewals)), (['Bearer old', 'Bearer new'], 1))

        sent.clear(), renewals.clear()
        self.write_claude('old', -3600)                     # the CLI could not renew it (signed out)
        state = ai.fetch_claude(self.folder, opener, renew(False))
        self.assertFalse(state['connected'])
        self.assertTrue(state['signed_in'])
        self.assertEqual(state['error'], ai.CLAUDE_EXPIRED)
        self.assertEqual(len(renewals), 1)                  # tried once, not again on the refusal

    def test_claude_renewal_uses_claude_codes_refresh_grant_under_its_locks(self):
        """An expired sign-in renewed as Claude Code renews it: its refresh grant, its locks held while
        asking, the new tokens written back with the rest of the file kept; a refusal waits the gap,
        and a lock Claude Code holds now leaves the renewal to it."""
        import json
        import time
        from unittest import mock
        from dockline import ai
        path = self.write_claude('old', -3600)
        raw = json.loads(path.read_text('utf-8'))
        raw['claudeAiOauth'].update(refreshToken='r1', scopes=['user:inference', 'user:profile'],
                                    subscriptionType='pro', rateLimitTier='default_claude_ai')
        path.write_text(json.dumps(raw, separators=(',', ':')), 'utf-8')
        asked, agents = [], []
        answers = [ai._HttpStatus(400)]

        def post(url, method='GET', headers=None, body=None, timeout=8):
            asked.append((url, method, dict(body), [lock.is_dir() for lock in ai._claude_locks(path)]))
            agents.append(headers['User-Agent'])
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        with mock.patch.dict(ai._claude_renewal, {'at': -1e9, 'mtime': -1.0}):
            self.assertFalse(ai._refresh_claude_cli_token(path, post))          # refused: signed out
            self.assertEqual(asked[0][:3], (ai.CLAUDE_TOKEN_URL, 'POST', {
                'grant_type': 'refresh_token', 'refresh_token': 'r1', 'client_id': ai.CLAUDE_CLIENT_ID,
                'scope': 'user:inference user:profile'}))
            self.assertEqual(asked[0][3], [True, True])                        # under Claude Code's locks
            # as Claude Code itself: the sign-in server answers any other client with 429
            self.assertRegex(agents[0], r'^claude-cli/\d+\.\d+\.\d+ \(external, cli\)$')
            self.assertEqual([lock.exists() for lock in ai._claude_locks(path)], [False, False])
            self.assertFalse(ai._refresh_claude_cli_token(path, post))          # too soon: not asked again
            self.assertEqual(len(asked), 1)

            _claude_lock = ai._claude_locks(path)[0]
            _claude_lock.mkdir()                                                # Claude Code renewing now
            os.utime(path, (1e9, 1e9))                                          # the file changed: try again
            self.assertFalse(ai._refresh_claude_cli_token(path, post))
            self.assertEqual(len(asked), 1)
            self.assertTrue(_claude_lock.is_dir())                              # its lock left alone
            os.utime(_claude_lock, (time.time() - 120, time.time() - 120))      # its holder ended long ago
            os.utime(path, (1e9 + 1, 1e9 + 1))
            answers.append({'access_token': 'new', 'refresh_token': 'r2', 'expires_in': 28800,
                            'scope': 'user:inference user:profile'})
            self.assertTrue(ai._refresh_claude_cli_token(path, post))
            oauth = json.loads(path.read_text('utf-8'))['claudeAiOauth']
            self.assertEqual((oauth['accessToken'], oauth['refreshToken']), ('new', 'r2'))
            self.assertAlmostEqual(oauth['expiresAt'] / 1000, time.time() + 28800, delta=5)
            self.assertEqual((oauth['subscriptionType'], oauth['rateLimitTier']), ('pro', 'default_claude_ai'))
            self.assertEqual([lock.exists() for lock in ai._claude_locks(path)], [False, False])
            self.assertFalse(path.with_name(path.name + '.dockline').exists())

    def test_expired_claude_sign_in_is_said_not_read_as_a_rate_limit(self):
        """Not renewed and expired: the card says so, with no request (the server answers it with 429).
        A reading kept through rate limits for long says why it is not newer."""
        import time
        from dockline import ai
        self.write_claude('old', -3600)
        asked = []
        state = ai.fetch_claude(self.folder, lambda *a, **k: asked.append(1), lambda: False)
        self.assertEqual((state['error'], asked), (ai.CLAUDE_EXPIRED, []))

        tracker = ai.AIUsage(Config(None), testing=True, home=self.folder)
        tracker.latest = {'claude': {'connected': True, 'signed_in': True, 'plan': 'Pro', 'error': '',
                                     'windows': [{'key': 'weekly', 'label': 'Weekly', 'used': 55.0,
                                                  'resets_at': None}],
                                     'updated_at': time.time() - 3600}}

        def limited(**_):
            raise ai._RateLimited(600)

        real = ai.FETCHERS['claude']
        ai.FETCHERS['claude'] = limited
        try:
            got = tracker._collect(force=True, providers=['claude'])
        finally:
            ai.FETCHERS['claude'] = real
        self.assertEqual(got['claude']['error'], ai.RATE_LIMITED)
        self.assertEqual(got['claude']['windows'][0]['used'], 55.0)

    def test_reply_cost_at_api_prices(self):
        """A reply priced as the API would bill it: input, output, both cache writes (1.25x and 2x the
        input price) and cache reads at the model's own rate; fast mode twice; unknown models none."""
        from dockline import ai
        usage = {'input_tokens': 1_000_000, 'output_tokens': 1_000_000, 'cache_read_input_tokens': 1_000_000,
                 'cache_creation_input_tokens': 2_000_000,
                 'cache_creation': {'ephemeral_5m_input_tokens': 1_000_000, 'ephemeral_1h_input_tokens': 1_000_000}}
        # Opus 5.5: $4 in, $20 out, $0.20 read, $5 5-minute write, $8 1-hour write
        self.assertAlmostEqual(ai.claude_reply_cost('claude-opus-5-5', usage), 4 + 20 + 0.2 + 5 + 8)
        self.assertAlmostEqual(ai.claude_reply_cost('claude-opus-5-5', {**usage, 'speed': 'fast'}), 2 * 37.2)
        self.assertAlmostEqual(ai.claude_reply_cost('claude-opus-5', usage), 5 + 25 + 0.5 + 6.25 + 10)
        self.assertAlmostEqual(ai.claude_reply_cost('claude-sonnet-5-5', {'input_tokens': 1_000_000,
                                                                          'cache_creation_input_tokens': 1_000_000}),
                               2 + 2.5)                                  # no split given: 5-minute writes
        self.assertIsNone(ai.claude_reply_cost('<synthetic>', usage))

    def test_claude_code_cost_by_plan_window(self):
        """Replies read from the transcripts once each (a streamed reply's last line counts), only what
        was added on later looks, and summed from each window's start (its reset less its length)."""
        import json
        import time
        from dockline import ai
        projects = self.folder / '.claude' / 'projects' / 'p'
        projects.mkdir(parents=True)
        log = projects / 's.jsonl'
        now = time.time()

        def reply(mid, hours_ago, out):
            return json.dumps({'type': 'assistant', 'timestamp': now - hours_ago * 3600,
                               'message': {'id': mid, 'model': 'claude-opus-5-5',
                                           'usage': {'input_tokens': 0, 'output_tokens': out}}}) + '\n'

        log.write_text(reply('a', 1, 10_000) + reply('a', 1, 50_000) + reply('b', 30, 100_000)
                       + reply('c', 300, 100_000) + '{"type": "user"}\n', 'utf-8')
        costs = ai.ClaudeCosts(self.folder / '.claude' / 'projects')
        windows = [{'key': 'session', 'resets_at': now + 3600}, {'key': 'weekly', 'resets_at': now + 86400}]
        self.assertEqual(costs.estimate(windows, now), {'session': 1.0, 'weekly': 3.0})   # $20 a million out
        with open(log, 'a', encoding='utf-8') as handle:
            handle.write(reply('d', 0.5, 50_000) + '{"partial')
        self.assertEqual(costs.estimate(windows, now), {'session': 2.0, 'weekly': 4.0})
        self.assertEqual(costs.read_to[str(log)][0], log.stat().st_size - len('{"partial'))

    def test_plan_rates_price_the_whole_bar(self):
        """The plan bar counts claude.ai and cloud use too: a point is priced from climbs with Claude Code
        at work on this PC, a climb with nothing spent here is left out, and the price is kept on disk."""
        from dockline import ai
        path = self.folder / 'rates.json'
        rates = ai.PlanRates(path)
        now, resets = 1_800_000_000.0, 1_800_010_000.0

        def read(at, used, cost):
            rates.observe([{'key': 'session', 'used': used, 'resets_at': resets}], {'session': cost}, now + at)

        read(0, 10, 0.0)
        read(60, 14, 0.0)                     # cloud use: four points, nothing here
        self.assertIsNone(rates.per_point('session'))
        read(120, 14, 2.0)                    # Claude Code here: $2 before the bar moves
        read(180, 15, 3.0)
        read(240, 17, 3.0)                    # the bar catching up, within RATE_LAG
        self.assertAlmostEqual(rates.per_point('session'), 1.0)        # $3 over 3 points
        self.assertEqual(rates.whole([{'key': 'session', 'used': 20, 'resets_at': resets}], {'session': 3.0}),
                         {'session': 20.0})
        self.assertEqual(rates.whole([{'key': 'weekly', 'used': 5, 'resets_at': resets}], {'weekly': 3.0}), {})
        read(2000, 18, 3.0)                   # past RATE_LAG with nothing spent: other use, not counted
        self.assertAlmostEqual(rates.per_point('session'), 1.0)
        rates.observe([{'key': 'session', 'used': 0, 'resets_at': resets + 18000}], {'session': 0.0}, now + 2100)
        self.assertEqual(ai.PlanRates(path).per_point('session'), 1.0)  # kept for the next start
        self.assertEqual(ai.PlanRates(path).whole([{'key': 'session', 'used': 0}], {'session': 0.0}),
                         {'session': 0.0})

    def test_claude_costs_search_all_folders_only_now_and_then(self):
        """Between full searches for transcripts (every COST_LIST_EVERY), a look finds a new session's
        transcript in the newest folders without walking every folder again."""
        import json
        import time
        from unittest import mock
        from dockline import ai
        root = self.folder / '.claude' / 'projects'
        (root / 'old').mkdir(parents=True)
        now = time.time()

        def reply(mid, out):
            return json.dumps({'type': 'assistant', 'timestamp': now - 60,
                               'message': {'id': mid, 'model': 'claude-opus-5-5',
                                           'usage': {'input_tokens': 0, 'output_tokens': out}}}) + '\n'

        (root / 'old' / 'a.jsonl').write_text(reply('a', 50_000), 'utf-8')
        costs = ai.ClaudeCosts(root)
        windows = [{'key': 'session', 'resets_at': now + 3600}]
        searches = []
        full = costs._files
        with mock.patch.object(costs, '_files', lambda: searches.append(1) or full()):
            self.assertEqual(costs.estimate(windows, now), {'session': 1.0})
            (root / 'new').mkdir()
            (root / 'new' / 'b.jsonl').write_text(reply('b', 50_000), 'utf-8')
            self.assertEqual(costs.estimate(windows, now), {'session': 2.0})
            self.assertEqual(len(searches), 1)
            costs._listed_at -= ai.COST_LIST_EVERY
            self.assertEqual(costs.estimate(windows, now), {'session': 2.0})
            self.assertEqual(len(searches), 2)

    def test_gemini_reply_cost_and_transcripts(self):
        """Antigravity transcripts are priced per model (Gemini and Claude) and summed per window."""
        import json
        import time
        from dockline import ai
        usage = {'input_tokens': 1_000_000, 'cache_read_tokens': 1_000_000, 'output_tokens': 1_000_000}
        self.assertAlmostEqual(ai.gemini_reply_cost('gemini-4-hydrogen-medium', usage), 1.50 + 0.075 + 7.50)
        self.assertAlmostEqual(ai.gemini_reply_cost('gemini-4-carbon-high', usage), 4.0 + 0.20 + 20.0)
        self.assertAlmostEqual(ai.gemini_reply_cost('claude-opus-4-6-thinking', usage), 5.0 + 0.50 + 25.0)
        self.assertIsNone(ai.gemini_reply_cost('unknown-model', usage))

        logs = self.folder / '.gemini' / 'antigravity' / 'brain' / 'c1' / '.system_generated' / 'logs'
        logs.mkdir(parents=True)
        cli_logs = self.folder / '.gemini' / 'antigravity-cli' / 'brain' / 'c2' / '.system_generated' / 'logs'
        cli_logs.mkdir(parents=True)
        now = time.time()

        def step(idx, hours_ago, model, out):
            return json.dumps({'step_index': idx, 'created_at': now - hours_ago * 3600,
                               'model': model, 'input_tokens': 0, 'cache_read_tokens': 0,
                               'output_tokens': out}) + '\n'

        (logs / 'transcript.jsonl').write_text(
            step(1, 1, 'gemini-4-hydrogen-medium', 100_000)
            + step(1, 1, 'gemini-4-hydrogen-medium', 200_000)
            + step(2, 30, 'gemini-4-carbon-high', 100_000)
            + '{"step_index": 0, "type": "USER_INPUT"}\n',
            'utf-8',
        )
        (cli_logs / 'transcript.jsonl').write_text(step(1, 0.5, 'claude-opus-4-6-thinking', 40_000), 'utf-8')
        costs = ai.gemini_costs(self.folder)
        windows = [{'key': 'session', 'resets_at': now + 3600}, {'key': 'weekly', 'resets_at': now + 86400}]
        # 200k hydrogen out ($1.50) + 40k opus-4-6 out ($1.00) = $2.50 session; + 100k carbon out ($2.00) = $4.50 weekly
        self.assertEqual(costs.estimate(windows, now), {'session': 2.5, 'weekly': 4.5})

    def test_activate_falls_back_to_switch_to_this_window(self):
        """When SetForegroundWindow cannot focus a window (e.g. UAC or elevated), SwitchToThisWindow runs."""
        from unittest import mock
        from dockline import win
        switched = []
        with mock.patch.object(win.user32, 'IsIconic', return_value=False), \
                mock.patch.object(win.user32, 'SetForegroundWindow', return_value=0), \
                mock.patch.object(win.user32, 'GetForegroundWindow', return_value=0), \
                mock.patch.object(win.user32, 'SwitchToThisWindow', lambda h, alt: switched.append((h, alt))):
            win.activate(12345)
        self.assertEqual(switched, [(12345, True)])

    def test_usage_credits_and_cost_lines(self):
        from dockline import ai, widgets
        spend = ai.parse_claude_spend({'spend': {'used': {'amount_minor': 1234, 'currency': 'USD', 'exponent': 2},
                                                 'limit': {'amount_minor': 5000, 'currency': 'USD', 'exponent': 2},
                                                 'enabled': True}})
        self.assertEqual(spend, {'used': 12.34, 'limit': 50.0, 'enabled': True, 'currency': 'USD'})
        off = ai.parse_claude_spend({'spend': {'used': {'amount_minor': 0, 'currency': 'USD', 'exponent': 2},
                                               'limit': None, 'enabled': False}})
        lines = widgets._cost_lines({'spend': off, 'estimate': {'session': 15.7382, 'weekly': 1218.7}})
        self.assertEqual(lines, ['Estimated API cost: $15.74 this session, $1,218.70 this week. '
                                 'Claude Code on this PC, at API prices.',
                                 "claude.ai and cloud sessions aren't in it yet: they're priced once Claude Code "
                                 'here has moved the bar a few points.',
                                 'Usage credits: Off ($0.00 used this month)'])
        whole = widgets._cost_lines({'estimate': {'session': 0.0, 'weekly': 1.1612},
                                     'estimate_whole': {'session': 12.3, 'weekly': 41.0}})
        self.assertEqual(whole, ['Estimated API cost: about $12.30 this session, $41.00 this week, all Claude use.',
                                 'From the plan bar, priced by Claude Code on this PC ($0.00 / $1.16 of it).'])
        agy = widgets._cost_lines({'estimate': {'session': 6.6068, 'weekly': 23.4735}, 'estimate_source': 'Antigravity'})
        self.assertEqual(agy, ['Estimated API cost: $6.61 this session, $23.47 this week. '
                               'Antigravity on this PC, at API prices.'])
        self.assertEqual(widgets._cost_lines({'spend': spend}), ['Usage credits: $12.34 of $50.00 used this month'])
        self.assertEqual(widgets._cost_lines({}), [])

    def test_parsers_and_reset_timers(self):
        import json
        import time
        from dockline import ai

        now = 1_800_000_000.0
        claude = ai.parse_claude_usage({
            'five_hour': {'utilization': 37.0, 'resets_at': '2027-01-15T06:00:00+00:00'},
            'seven_day': {'utilization': 12.0, 'resets_at': '2027-01-20T00:00:00Z'},
            'seven_day_sonnet': {'utilization': 5.0, 'resets_at': '2027-01-20T00:00:00Z'},
            'seven_day_opus': None,
        })
        self.assertEqual([w['label'] for w in claude], ['Session', 'Weekly', 'Sonnet'])
        self.assertEqual(ai.shown_value(claude[0], show_used=False, now=claude[0]['resets_at'] - 3600)[:1], (63,))
        self.assertEqual(ai.shown_value(claude[0], show_used=True, now=claude[0]['resets_at'] - 3600)[:1], (37,))
        # once the reset timestamp has passed, remaining allowance returns to 100%
        self.assertEqual(ai.shown_value(claude[0], show_used=False, now=claude[0]['resets_at'] + 5)[:1], (100,))

        self.assertEqual(ai.format_reset(now + 42 * 60, now=now), '42m')
        self.assertEqual(ai.format_reset(now + 2 * 3600 + 14 * 60, now=now), '2h 14m')
        self.assertEqual(ai.format_reset(now - 5, now=now), 'now')

        chatgpt, plan = ai.parse_chatgpt_usage({
            'plan_type': 'plus',
            'rate_limit': {
                'primary_window': {'used_percent': 25, 'reset_after_seconds': 5400},
                'secondary_window': {'used_percent': 40, 'reset_at': now + 3 * 86400},
            },
        }, now=now)
        self.assertEqual(plan, 'Plus')
        self.assertEqual([(w['label'], w['used']) for w in chatgpt], [('Session', 25.0), ('Weekly', 40.0)])

        gemini = ai.parse_gemini_quota({
            'buckets': [
                {'modelId': 'gemini-2.5-pro', 'remainingFraction': 0.82, 'resetTime': '2027-01-15T12:00:00Z'},
                {'modelId': 'gemini-3-pro', 'remainingFraction': 0.64, 'resetTime': '2027-01-15T12:00:00Z'},
                {'modelId': 'gemini-2.5-flash', 'remainingFraction': 0.91, 'resetTime': '2027-01-15T12:00:00Z'},
            ],
        })
        self.assertEqual([(w['label'], w['used']) for w in gemini], [('Pro', 36.0), ('Flash', 9.0)])

        sessions = self.folder / '.codex' / 'sessions' / '2026' / '11' / '17'
        sessions.mkdir(parents=True)
        rollout = sessions / 'rollout-1.jsonl'
        rollout.write_text(json.dumps({
            'timestamp': now,
            'type': 'event_msg',
            'payload': {
                'type': 'token_count',
                'rate_limits': {
                    'plan_type': 'pro',
                    'primary': {'used_percent': 19.0, 'resets_at': now + 7200},
                    'secondary': {'used_percent': 8.0, 'resets_at': now + 200000},
                },
            },
        }) + '\n', 'utf-8')
        local_wins, local_plan, _ = ai.latest_codex_session_limits(self.folder / '.codex' / 'sessions')
        self.assertEqual(local_plan, 'Pro')
        self.assertEqual(local_wins[0]['used'], 19.0)

    def test_fetch_cache_rate_limit_backoff_and_low_warning(self):
        import json
        import time
        from dockline import ai

        home = self.folder / 'home'
        (home / '.claude').mkdir(parents=True)
        secret_token = 'sk-ant-oat01-super-secret-never-persisted'
        (home / '.claude' / '.credentials.json').write_text(json.dumps({
            'claudeAiOauth': {'accessToken': secret_token, 'subscriptionType': 'max'}
        }), 'utf-8')
        (home / '.gemini').mkdir(parents=True)
        (home / '.gemini' / 'oauth_creds.json').write_text(json.dumps({
            'access_token': 'ya29.secret-gemini-token'
        }), 'utf-8')

        reset_future = time.time() + 3600

        def fake_opener(url, method='GET', headers=None, body=None, timeout=8):
            if 'anthropic.com' in url:
                return {'five_hour': {'utilization': 88.0, 'resets_at': reset_future},
                        'seven_day': {'utilization': 45.0, 'resets_at': reset_future + 86400}}
            if 'retrieveUserQuota' in url:
                return {'buckets': [{'modelId': 'gemini-2.5-pro', 'remainingFraction': 0.75,
                                     'resetTime': reset_future}]}
            return {}

        cfg = Config(None)
        coord = ai.AIUsage(cfg, testing=False, home=home, opener=fake_opener)
        alerts = []
        coord.low_allowance.connect(lambda p, lbl, left: alerts.append((p, lbl, round(left))))
        snap = coord.refresh_sync()

        self.assertTrue(snap['claude']['connected'])
        self.assertTrue(snap['gemini']['connected'])
        self.assertFalse(snap['chatgpt']['connected'])
        # Claude is at 88% used -> 12% left (<= 15%), so low_allowance fires once for this window
        self.assertEqual(alerts, [('Claude', 'Session', 12)])
        coord.refresh_sync()
        self.assertEqual(alerts, [('Claude', 'Session', 12)])     # never repeated for the same reset window

        # Cache file keeps usage numbers for fast startup, never any secret token
        cached_raw = coord.cache_path().read_text('utf-8')
        self.assertNotIn(secret_token, cached_raw)
        self.assertNotIn('ya29.', cached_raw)
        self.assertIn('"claude"', cached_raw)

        # HTTP 429 keeps the last good reading instead of blanking the dock tile
        def throttled_opener(url, method='GET', headers=None, body=None, timeout=8):
            raise ai._RateLimited()

        coord.opener = throttled_opener
        snap_after_429 = coord.refresh_sync(force=True)
        self.assertTrue(snap_after_429['claude']['connected'])
        self.assertEqual(snap_after_429['claude']['windows'][0]['used'], 88.0)

    def test_ai_tiles_single_provider_fallback_and_cards(self):
        import time
        from dockline.dock import Dock

        cfg = Config(None)
        cfg['widgets'] = ['ai_limits', 'claude', 'chatgpt', 'gemini']
        dock = Dock(cfg, testing=True)
        ai_tile = next(t for t in dock.tiles if t.ID == 'ai_limits')

        # With sample_snapshot (3 connected), AI Limits shows preferred pair (Claude + ChatGPT)
        rows = ai_tile.chosen_rows(ai_tile.snapshot())
        self.assertEqual([r[1] for r in rows], ['Claude', 'ChatGPT'])

        # When only one provider is signed in, AI Limits fills both rows with its Session & Weekly windows
        single_snap = {
            'claude': {
                'connected': True, 'signed_in': True, 'plan': 'Pro',
                'windows': [
                    {'key': 'session', 'label': 'Session', 'used': 20.0, 'resets_at': time.time() + 3600},
                    {'key': 'weekly', 'label': 'Weekly', 'used': 50.0, 'resets_at': time.time() + 86400},
                ],
                'updated_at': time.time(), 'error': '',
            },
            'chatgpt': {'connected': False, 'signed_in': False, 'plan': '', 'windows': [], 'updated_at': None, 'error': ''},
            'gemini': {'connected': False, 'signed_in': False, 'plan': '', 'windows': [], 'updated_at': None, 'error': ''},
        }
        rows_single = ai_tile.chosen_rows(single_snap)
        self.assertEqual([r[1] for r in rows_single], ['Session', 'Weekly'])

        # Every AI tile opens a card cleanly and updates Remaining/Used mode live
        ai_tiles = [t for t in dock.tiles if t.ID in ('ai_limits', 'claude', 'chatgpt', 'gemini')]
        self.assertEqual(len(ai_tiles), 4)
        for tile in ai_tiles:
            tile.click(tile.rect().center())
            self.assertIsNotNone(tile.card, tile.ID)
            tile.set_show_used(True)
            self.assertTrue(dock.cfg['ai_show_used'])
            tile.set_show_used(False)
            tile.card.close()
        dock.deleteLater()


    def test_gemini_windows_credential_manager_and_403_fallback(self):
        import json
        from dockline import ai

        utf8_blob = json.dumps({'token': {'access_token': 'cred-mgr-token', 'expiry': '2027-01-15T12:00:00-05:00'}}).encode('utf-8')
        utf16_blob = json.dumps({'access_token': 'keytar-token', 'expiry_date': 1800000000000}).encode('utf-16-le')
        self.assertEqual(ai._extract_gemini_token(ai._decode_cred_blob(utf8_blob))[0], 'cred-mgr-token')
        self.assertEqual(ai._extract_gemini_token(ai._decode_cred_blob(utf16_blob))[0], 'keytar-token')

        def fake_opener(url, method='GET', headers=None, body=None, timeout=8):
            ua = (headers or {}).get('User-Agent', '')
            if ua != 'antigravity/1.0':
                raise ai._HttpStatus(403, 'license check')
            return {
                'buckets': [
                    {'modelId': 'tab_flash_lite_preview', 'remainingFraction': 1.0},
                    {'modelId': 'gemini-2.5-pro', 'remainingFraction': 0.85, 'resetTime': '2027-01-15T12:00:00Z'},
                    {'modelId': 'gemini-3-flash', 'remainingFraction': 1.0, 'resetTime': '2027-01-15T12:00:00Z'},
                ]
            }

        empty_home = self.folder / 'no-files-home'
        empty_home.mkdir()
        state = ai.fetch_gemini(
            home=empty_home,
            opener=fake_opener,
            cred_reader=lambda: [('gemini-cli-oauth', 'keytar-token', None, 100.0)],
        )
        self.assertTrue(state['connected'])
        self.assertEqual([(w['label'], w['used'], w['resets_at'] is not None) for w in state['windows']],
                         [('Pro', 15.0, True), ('Flash', 0.0, True)])


    def test_ai_settings_dropdown_and_hiding_services(self):
        from PySide6.QtWidgets import QPushButton
        from dockline.dock import Dock

        cfg = Config(None)
        cfg['widgets'] = ['ai_limits']
        dock = Dock(cfg, testing=True)
        ai_tile = next(tile for tile in dock.tiles if tile.ID == 'ai_limits')
        ai_tile.click(ai_tile.rect().center())
        card = ai_tile.card
        toggle = next(b for b in card.findChildren(QPushButton) if 'Settings' in b.text())
        # Settings drawer starts collapsed
        svc_chatgpt = next(b for b in card.findChildren(QPushButton) if b.text() == 'ChatGPT')
        self.assertTrue(svc_chatgpt.parentWidget().isHidden())
        toggle.click()
        self.assertFalse(svc_chatgpt.parentWidget().isHidden())

        # Turning off ChatGPT removes it from enabled_providers, card rows, and bar rows
        svc_chatgpt.click()
        self.assertEqual(cfg['ai_enabled'], ['claude', 'gemini'])
        self.assertEqual([r[1] for r in ai_tile.chosen_rows(ai_tile.snapshot())], ['Claude', 'Gemini'])
        self.assertNotIn('chatgpt', {prov for prov, _, _ in ai_tile._card_rows})

        toggle.click()
        self.assertTrue(svc_chatgpt.parentWidget().isHidden())
        card.close()
        dock.deleteLater()

    def test_widget_resize_handles_and_reset(self):
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from dockline.dock import Dock

        cfg = Config(None)
        cfg['widgets'] = ['start', 'weather', 'clock']
        dock = Dock(cfg, testing=True)
        dock.set_editing(True)
        start_tile = next(tile for tile in dock.tiles if tile.ID == 'start')
        weather_tile = next(tile for tile in dock.tiles if tile.ID == 'weather')
        self.assertFalse(start_tile.resizable())
        self.assertTrue(weather_tile.resizable())

        default_w = weather_tile.width()
        grip_pt = weather_tile.handle_rect().center()
        press = QMouseEvent(QEvent.MouseButtonPress, grip_pt, QPointF(200, 20), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        move = QMouseEvent(QEvent.MouseMove, grip_pt + QPointF(24, 0), QPointF(224, 20), Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
        release = QMouseEvent(QEvent.MouseButtonRelease, grip_pt + QPointF(24, 0), QPointF(224, 20), Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
        weather_tile.mousePressEvent(press)
        weather_tile.mouseMoveEvent(move)
        weather_tile.mouseReleaseEvent(release)

        self.assertEqual(weather_tile.width(), default_w + 24)
        self.assertIn('weather', cfg['widget_widths'])

        # Rebuilding the dock preserves the saved custom width, and reset_width restores default
        dock.rebuild()
        weather_tile = next(tile for tile in dock.tiles if tile.ID == 'weather')
        self.assertEqual(weather_tile.width(), default_w + 24)
        weather_tile.reset_width()
        self.assertEqual(weather_tile.width(), default_w)
        self.assertNotIn('weather', cfg['widget_widths'])
        dock.deleteLater()


    def test_ai_card_stays_on_screen_when_toggling_services(self):
        """Showing or hiding an AI service inside an open card must grow/shrink upward from the dock
        rather than letting Qt push the bottom of the card below the dock or off the screen."""
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QApplication, QPushButton
        from dockline import motion
        from dockline.card import Card
        from dockline.dock import Dock

        real_motion = motion.on
        motion.on = lambda: False
        try:
            cfg = Config(None)
            cfg['ai_enabled'] = ['claude', 'gemini']
            cfg['widgets'] = ['ai_limits']
            dock = Dock(cfg, testing=True)
            dock.testing = False
            dock.ai.stop()
            dock.ai.latest['chatgpt'] = {'connected': False, 'signed_in': False, 'plan': '', 'windows': [],
                                         'updated_at': None, 'error': ''}
            screen = QGuiApplication.primaryScreen().geometry()
            dock_y = screen.bottom() - 58
            dock.setGeometry(QRect(screen.center().x() - 200, dock_y, 400, 52))
            dock.show()
            QApplication.processEvents()

            tile = next(t for t in dock.tiles if t.ID == 'ai_limits')
            tile.click(tile.rect().center())
            card = tile.card
            QApplication.processEvents()
            initial_bottom = card.geometry().bottom()
            self.assertLessEqual(initial_bottom, dock_y - 7)
            self.assertLessEqual(initial_bottom, screen.bottom())

            toggle = next(b for b in card.findChildren(QPushButton) if 'Settings' in b.text())
            toggle.click()
            QApplication.processEvents()
            self.assertEqual(card.geometry().bottom(), initial_bottom)

            # Toggle ChatGPT ON (adds wrapped multi-line hint + On bar row) and process deferred LayoutRequest
            chatgpt_btn = [b for b in card.findChildren(QPushButton) if b.text() == 'ChatGPT'][0]
            chatgpt_btn.click()
            QApplication.processEvents()
            self.assertLessEqual(card.geometry().bottom(), initial_bottom)
            self.assertGreaterEqual(card.geometry().top(), screen.top())

            # Toggle ChatGPT OFF again
            chatgpt_btn.click()
            QApplication.processEvents()
            self.assertEqual(card.geometry().bottom(), initial_bottom)

            from dockline.card import Card
            card.close()
            dock.stop()
            dock.testing = True
            dock.close()
            dock.deleteLater()
            QApplication.processEvents()
            QApplication.processEvents()
            Card.release_closed()
        finally:
            motion.on = real_motion


    def test_antigravity_quota_endpoint_and_ring_widget_styles(self):
        from PySide6.QtWidgets import QPushButton
        from dockline import ai
        from dockline.dock import Dock

        urls = []

        def fake_agy_opener(url, method='GET', headers=None, body=None, timeout=8):
            urls.append(url)
            if 'loadCodeAssist' in url:
                return {'cloudaicompanionProject': 'agy-proj-1'}
            if 'daily-cloudcode-pa.googleapis.com' in url:
                return {
                    'buckets': [
                        {'modelId': 'gemini-4-hydrogen-sonar', 'remainingFraction': 0.72, 'resetTime': '2027-01-15T12:00:00Z'},
                        {'modelId': 'gemini-3-flash', 'remainingFraction': 0.72, 'resetTime': '2027-01-15T12:00:00Z'},
                        {'modelId': 'claude-sonnet-4-6', 'remainingFraction': 0.90, 'resetTime': '2027-01-15T14:00:00Z'},
                    ]
                }
            return {'buckets': []}

        empty_home = self.folder / 'agy-home'
        empty_home.mkdir()
        state = ai.fetch_gemini(
            home=empty_home,
            opener=fake_agy_opener,
            cred_reader=lambda: [('gemini:antigravity', 'agy-tok', None, 100.0)],
        )
        self.assertTrue(state['connected'])
        self.assertEqual(state['plan'], 'Antigravity')
        self.assertTrue(any('daily-cloudcode-pa.googleapis.com' in u for u in urls))
        self.assertEqual([(w['label'], w['used']) for w in state['windows']],
                         [('Pro', 28.0), ('Flash', 28.0), ('Claude (AGY)', 10.0)])

        cfg = Config(None)
        cfg['widgets'] = ['ai_limits']
        dock = Dock(cfg, testing=True)
        tile = next(t for t in dock.tiles if t.ID == 'ai_limits')
        self.assertEqual(tile._tile_style(), 'rings')
        tile.grab()

        tile.click(tile.rect().center())
        card = tile.card
        toggle = next(b for b in card.findChildren(QPushButton) if 'Settings' in b.text())
        toggle.click()
        for style_word, expected in (('Gauges', 'gauges'), ('Bars', 'bars'), ('Rings', 'rings')):
            btn = next(b for b in card.findChildren(QPushButton) if b.text() == style_word)
            btn.click()
            self.assertEqual(cfg['ai_tile_style'], expected)
            tile.grab()
        card.close()
        dock.deleteLater()


    def test_usage_rings_stay_visible_as_tile_compacts(self):
        """Compacting empty space must never hide the usage status circles while shrinking the tile."""
        from PySide6.QtCore import QRectF
        from dockline import look as L
        from dockline.dock import Dock

        cfg = Config(None)
        cfg['widgets'] = ['ai_limits']
        dock = Dock(cfg, testing=True)
        tile = next(t for t in dock.tiles if t.ID == 'ai_limits')

        real_ring = L.ring
        for width in (210, 175, 136, 108, 78):
            tile.setFixedWidth(width)
            ring_calls = []

            def spy_ring(painter, rect, *rest, out=ring_calls):
                out.append(QRectF(rect))
                return real_ring(painter, rect, *rest)

            L.ring = spy_ring
            try:
                tile.grab()
            finally:
                L.ring = real_ring
            self.assertEqual(len(ring_calls), 2, f'expected 2 rings at width={width}, got {len(ring_calls)}')
        dock.deleteLater()

    def test_widget_resize_handles_and_reset(self):
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from dockline.dock import Dock

        cfg = Config(None)
        cfg['widgets'] = ['start', 'weather', 'clock']
        dock = Dock(cfg, testing=True)
        dock.set_editing(True)
        start_tile = next(tile for tile in dock.tiles if tile.ID == 'start')
        weather_tile = next(tile for tile in dock.tiles if tile.ID == 'weather')
        self.assertFalse(start_tile.resizable())
        self.assertTrue(weather_tile.resizable())

        default_w = weather_tile.width()
        grip_pt = weather_tile.handle_rect().center()
        press = QMouseEvent(QEvent.MouseButtonPress, grip_pt, QPointF(200, 20), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        move = QMouseEvent(QEvent.MouseMove, grip_pt + QPointF(24, 0), QPointF(224, 20), Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
        release = QMouseEvent(QEvent.MouseButtonRelease, grip_pt + QPointF(24, 0), QPointF(224, 20), Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
        weather_tile.mousePressEvent(press)
        weather_tile.mouseMoveEvent(move)
        weather_tile.mouseReleaseEvent(release)

        self.assertEqual(weather_tile.width(), default_w + 24)
        self.assertIn('weather', cfg['widget_widths'])

        # Rebuilding the dock preserves the saved custom width, and reset_width restores default
        dock.rebuild()
        weather_tile = next(tile for tile in dock.tiles if tile.ID == 'weather')
        self.assertEqual(weather_tile.width(), default_w + 24)
        weather_tile.reset_width()
        self.assertEqual(weather_tile.width(), default_w)
        self.assertNotIn('weather', cfg['widget_widths'])
        dock.deleteLater()


    def test_ai_card_stays_on_screen_when_toggling_services(self):
        """Showing or hiding an AI service inside an open card must grow/shrink upward from the dock
        rather than letting Qt push the bottom of the card below the dock or off the screen."""
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QApplication, QPushButton
        from dockline import motion
        from dockline.card import Card
        from dockline.dock import Dock

        real_motion = motion.on
        motion.on = lambda: False
        try:
            cfg = Config(None)
            cfg['ai_enabled'] = ['claude', 'gemini']
            cfg['widgets'] = ['ai_limits']
            dock = Dock(cfg, testing=True)
            dock.testing = False
            dock.ai.stop()
            dock.ai.latest['chatgpt'] = {'connected': False, 'signed_in': False, 'plan': '', 'windows': [],
                                         'updated_at': None, 'error': ''}
            screen = QGuiApplication.primaryScreen().geometry()
            dock_y = screen.bottom() - 58
            dock.setGeometry(QRect(screen.center().x() - 200, dock_y, 400, 52))
            dock.show()
            QApplication.processEvents()

            tile = next(t for t in dock.tiles if t.ID == 'ai_limits')
            tile.click(tile.rect().center())
            card = tile.card
            QApplication.processEvents()
            initial_bottom = card.geometry().bottom()
            self.assertLessEqual(initial_bottom, dock_y - 7)
            self.assertLessEqual(initial_bottom, screen.bottom())

            toggle = next(b for b in card.findChildren(QPushButton) if 'Settings' in b.text())
            toggle.click()
            QApplication.processEvents()
            self.assertEqual(card.geometry().bottom(), initial_bottom)

            # Toggle ChatGPT ON (adds wrapped multi-line hint + On bar row) and process deferred LayoutRequest
            chatgpt_btn = [b for b in card.findChildren(QPushButton) if b.text() == 'ChatGPT'][0]
            chatgpt_btn.click()
            QApplication.processEvents()
            self.assertLessEqual(card.geometry().bottom(), initial_bottom)
            self.assertGreaterEqual(card.geometry().top(), screen.top())

            # Toggle ChatGPT OFF again
            chatgpt_btn.click()
            QApplication.processEvents()
            self.assertEqual(card.geometry().bottom(), initial_bottom)

            card.close()
            dock.testing = True
            dock.close()
            dock.deleteLater()
            QApplication.processEvents()
        finally:
            motion.on = real_motion


    def test_antigravity_quota_endpoint_and_ring_widget_styles(self):
        from PySide6.QtWidgets import QPushButton
        from dockline import ai
        from dockline.dock import Dock

        urls = []

        def fake_agy_opener(url, method='GET', headers=None, body=None, timeout=8):
            urls.append(url)
            if 'loadCodeAssist' in url:
                return {'cloudaicompanionProject': 'agy-proj-1'}
            if 'daily-cloudcode-pa.googleapis.com' in url:
                return {
                    'buckets': [
                        {'modelId': 'gemini-4-hydrogen-sonar', 'remainingFraction': 0.72, 'resetTime': '2027-01-15T12:00:00Z'},
                        {'modelId': 'gemini-3-flash', 'remainingFraction': 0.72, 'resetTime': '2027-01-15T12:00:00Z'},
                        {'modelId': 'claude-sonnet-4-6', 'remainingFraction': 0.90, 'resetTime': '2027-01-15T14:00:00Z'},
                    ]
                }
            return {'buckets': []}

        empty_home = self.folder / 'agy-home'
        empty_home.mkdir()
        state = ai.fetch_gemini(
            home=empty_home,
            opener=fake_agy_opener,
            cred_reader=lambda: [('gemini:antigravity', 'agy-tok', None, 100.0)],
        )
        self.assertTrue(state['connected'])
        self.assertEqual(state['plan'], 'Antigravity')
        self.assertTrue(any('daily-cloudcode-pa.googleapis.com' in u for u in urls))
        self.assertEqual([(w['label'], w['used']) for w in state['windows']],
                         [('Pro', 28.0), ('Flash', 28.0), ('Claude (AGY)', 10.0)])

        cfg = Config(None)
        cfg['widgets'] = ['ai_limits']
        dock = Dock(cfg, testing=True)
        tile = next(t for t in dock.tiles if t.ID == 'ai_limits')
        self.assertEqual(tile._tile_style(), 'rings')
        tile.grab()

        tile.click(tile.rect().center())
        card = tile.card
        toggle = next(b for b in card.findChildren(QPushButton) if 'Settings' in b.text())
        toggle.click()
        for style_word, expected in (('Gauges', 'gauges'), ('Bars', 'bars'), ('Rings', 'rings')):
            btn = next(b for b in card.findChildren(QPushButton) if b.text() == style_word)
            btn.click()
            self.assertEqual(cfg['ai_tile_style'], expected)
            tile.grab()
        card.close()
        dock.deleteLater()

    def test_visible_dock_stays_centred_on_rebuild_and_window_open(self):
        """Rebuilding a visible dock (e.g. changing style/size in Settings) must never collapse resting
        width to 12 px, and new windows must not force an uncentred layout resize before fit() runs."""
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QApplication
        from dockline import motion, win
        from dockline.dock import Dock

        real_motion = motion.on
        real_windows = win.app_windows
        fake_windows = [win.Window(101, 'One', 1, r'C:\a\one.exe')]
        motion.on = lambda: False
        win.app_windows = lambda _pid=0: list(fake_windows)
        try:
            cfg = Config(None)
            cfg['autohide'] = True
            cfg['widgets'] = ['start', 'apps', 'ai_limits', 'clock']
            dock = Dock(cfg, testing=True)
            self.assertFalse(dock.isVisible())
            dock.testing = False
            dock.ai.stop()
            screen = QGuiApplication.primaryScreen().geometry()
            dock.show()
            dock.place()
            QApplication.processEvents()
            full_w = dock.resting.width()
            self.assertGreater(full_w, 200)
            self.assertEqual(dock.geometry(), dock.resting)

            # Changing look/size calls apply() -> rebuild() -> place() while dock is visible:
            # resting width must never collapse to 2 * L.GAP (12 px).
            cfg['look'] = 'midnight'
            dock.apply()
            self.assertGreater(dock.resting.width(), 200)
            self.assertEqual(dock.geometry(), dock.resting)
            QApplication.processEvents()
            self.assertEqual(dock.geometry(), dock.resting)

            # Opening new windows increases AppsTile.sizeHint; Qt's layout must NOT resize the top-level
            # Dock window at its old x before fit_later runs.
            before = QRect(dock.geometry())
            fake_windows.extend([
                win.Window(102, 'Two', 2, r'C:\b\two.exe'),
                win.Window(103, 'Three', 3, r'C:\c\three.exe'),
            ])
            apps = next(t for t in dock.tiles if t.ID == 'apps')
            apps.refresh()
            dock.fit_later.stop()
            QApplication.processEvents()
            self.assertEqual(dock.geometry(), before)

            # Once fit() runs, the dock widens and re-centres cleanly.
            dock.fit()
            self.assertGreater(dock.geometry().width(), before.width())
            self.assertEqual(dock.geometry(), dock.resting)
            self.assertAlmostEqual(dock.geometry().center().x(), dock.band.center().x(), delta=2)

            dock.testing = True
            dock.stop()
            dock.close()
            dock.deleteLater()
            QApplication.processEvents()
        finally:
            motion.on = real_motion
            win.app_windows = real_windows

    def test_open_cards_recentre_and_shrink_on_style_and_stopwatch_changes(self):
        """Switching AI widget style re-centres the open card over the resized tile, and Stopwatch
        laps/reset grow and shrink the open card upward from the dock."""
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QApplication, QPushButton
        from dockline import motion
        from dockline.card import Card
        from dockline.dock import Dock

        real_motion = motion.on
        motion.on = lambda: False
        try:
            cfg = Config(None)
            cfg['autohide'] = True
            cfg['widgets'] = ['ai_limits', 'stopwatch']
            dock = Dock(cfg, testing=True)
            dock.testing = False
            dock.ai.stop()
            screen = QGuiApplication.primaryScreen().geometry()
            dock.show()
            dock.place()
            QApplication.processEvents()

            ai_tile = next(t for t in dock.tiles if t.ID == 'ai_limits')
            ai_tile.click(ai_tile.rect().center())
            card = ai_tile.card
            QApplication.processEvents()
            toggle = next(b for b in card.findChildren(QPushButton) if 'Settings' in b.text())
            toggle.click()
            bars_btn = next(b for b in card.findChildren(QPushButton) if b.text() == 'Bars')
            bars_btn.click()
            QApplication.processEvents()
            tile_mid = ai_tile.mapToGlobal(ai_tile.rect().center()).x()
            self.assertAlmostEqual(card.geometry().center().x(), tile_mid, delta=3)
            card.close()
            QApplication.processEvents()

            Card.closed_at = 0.0
            sw_tile = next(t for t in dock.tiles if t.ID == 'stopwatch')
            sw_tile.click(sw_tile.rect().center())
            sw_card = sw_tile.card
            QApplication.processEvents()
            base_h = sw_card.height()
            base_bottom = sw_card.geometry().bottom()
            sw_tile.toggle()
            sw_tile.lap()
            sw_tile.lap()
            QApplication.processEvents()
            self.assertGreater(sw_card.height(), base_h)
            self.assertEqual(sw_card.geometry().bottom(), base_bottom)
            sw_tile.reset()
            QApplication.processEvents()
            self.assertEqual(sw_card.height(), base_h)
            self.assertEqual(sw_card.geometry().bottom(), base_bottom)

            sw_card.close()
            dock.testing = True
            dock.stop()
            dock.close()
            dock.deleteLater()
            QApplication.processEvents()
        finally:
            motion.on = real_motion

    def test_live_activity_watching_codex_instant_and_targeted_polling(self):
        import json
        import os
        import time
        from dockline import ai

        home = self.folder / 'live-home'
        (home / '.claude' / 'projects' / 'demo').mkdir(parents=True)
        (home / '.claude' / '.credentials.json').write_text(json.dumps({
            'claudeAiOauth': {'accessToken': 'claude-tok', 'subscriptionType': 'pro'}
        }), 'utf-8')
        (home / '.gemini' / 'antigravity-cli' / 'brain' / 'conv-1' / '.system_generated' / 'logs').mkdir(parents=True)
        (home / '.gemini' / 'oauth_creds.json').write_text(json.dumps({
            'access_token': 'gem-tok'
        }), 'utf-8')
        codex_day = home / '.codex' / 'sessions' / '2026' / '11' / '18'
        codex_day.mkdir(parents=True)

        claude_used = [20.0]
        gem_rem = [0.80]
        calls: list[str] = []
        reset_future = time.time() + 3600

        def fake_opener(url, method='GET', headers=None, body=None, timeout=8):
            if 'anthropic.com' in url:
                calls.append('claude')
                return {'five_hour': {'utilization': claude_used[0], 'resets_at': reset_future}}
            if 'retrieveUserQuota' in url:
                calls.append('gemini')
                return {'buckets': [{'modelId': 'gemini-2.5-pro', 'remainingFraction': gem_rem[0],
                                     'resetTime': reset_future}]}
            return {}

        cfg = Config(None)
        self.assertEqual(cfg['ai_refresh'], 'live')
        self.assertEqual(ai.poll_interval_for('live', card_open=False), 45)
        self.assertEqual(ai.poll_interval_for('live', card_open=True), 20)
        self.assertEqual(ai.poll_interval_for('30s', card_open=False), 30)
        self.assertEqual(ai.format_age(100.0, now=105.0), 'Updated just now')
        self.assertEqual(ai.format_age(100.0, now=123.0), 'Updated 20s ago')

        coord = ai.AIUsage(cfg, testing=False, home=home, opener=fake_opener)
        dispatched: list[tuple[set[str], float | None]] = []

        def sync_fetch(force=False, providers=None, now_mono=None):
            dispatched.append((set(providers or ()), now_mono))
            coord.refresh_sync(force=force, providers=providers, now_mono=now_mono)
            coord.changed.emit(dict(coord.latest))

        coord.fetch = sync_fetch
        coord.refresh_sync(now_mono=10.0)
        calls.clear()
        dispatched.clear()

        # 1. Local Codex rollout log updates ChatGPT allowance immediately with zero network traffic
        rollout = codex_day / 'rollout-live.jsonl'
        rollout.write_text(json.dumps({
            'timestamp': time.time(),
            'type': 'event_msg',
            'payload': {
                'type': 'token_count',
                'rate_limits': {
                    'plan_type': 'plus',
                    'primary': {'used_percent': 41.0, 'resets_at': reset_future},
                },
            },
        }) + '\n', 'utf-8')
        os.utime(rollout, (time.time() + 2, time.time() + 2))
        changed_events = []
        coord.changed.connect(lambda snap: changed_events.append(snap))
        coord.watch_files(now_mono=15.0)
        self.assertTrue(coord.latest['chatgpt']['connected'])
        self.assertEqual(coord.latest['chatgpt']['windows'][0]['used'], 41.0)
        self.assertGreaterEqual(len(changed_events), 1)
        self.assertEqual(calls, [])     # no Claude or Gemini HTTP requests made

        # 2. Claude Code turn writes a session JSONL -> debounced, then polls ONLY Claude (not Gemini)
        claude_used[0] = 35.0
        turn_file = home / '.claude' / 'projects' / 'demo' / 'session-1.jsonl'
        turn_file.write_text('{"type":"assistant"}\n', 'utf-8')
        os.utime(turn_file, (time.time() + 5, time.time() + 5))
        coord.watch_files(now_mono=24.0)
        self.assertEqual(calls, [])     # still debouncing at t=24.0 (0s quiet)
        coord.step(now_mono=26.0)       # 2.0s quiet (>= 1.5s debounce) and >= 12s since t=10.0 poll
        self.assertEqual(calls, ['claude'])
        self.assertEqual(coord.latest['claude']['windows'][0]['used'], 35.0)

        # 3. Antigravity CLI transcript update polls ONLY Gemini once quiet
        calls.clear()
        gem_rem[0] = 0.62
        agy_log = home / '.gemini' / 'antigravity-cli' / 'brain' / 'conv-1' / '.system_generated' / 'logs' / 'transcript.jsonl'
        agy_log.write_text('{"step_index":1}\n', 'utf-8')
        os.utime(agy_log, (time.time() + 10, time.time() + 10))
        coord.watch_files(now_mono=28.0)
        self.assertEqual(calls, [])
        coord.step(now_mono=30.0)
        self.assertEqual(calls, ['gemini'])
        self.assertEqual(coord.latest['gemini']['windows'][0]['used'], 38.0)

        # 4. Expired reset window triggers automatic rollover refresh
        calls.clear()
        claude_used[0] = 2.0
        coord.latest['claude']['windows'][0]['resets_at'] = time.time() - 1.0
        coord.step(now_mono=40.0)
        self.assertIn('claude', calls)
        self.assertEqual(coord.latest['claude']['windows'][0]['used'], 2.0)
        coord.stop()

    def test_updates_mode_selector_and_open_card_live_connection(self):
        import time
        from PySide6.QtWidgets import QApplication, QMenu, QPushButton
        from dockline import motion
        from dockline.dock import Dock

        real_motion = motion.on
        motion.on = lambda: False
        try:
            cfg = Config(None)
            cfg['widgets'] = ['ai_limits']
            dock = Dock(cfg, testing=True)
            tile = next(t for t in dock.tiles if t.ID == 'ai_limits')
            tile.click(tile.rect().center())
            card = tile.card
            self.assertIn('Live', tile._mode_sub.text())

            toggle = next(b for b in card.findChildren(QPushButton) if 'Settings' in b.text())
            toggle.click()
            for label, mode_key in (('30s', '30s'), ('1m', '1m'), ('5m', '5m'), ('Live', 'live')):
                btn = next(b for b in card.findChildren(QPushButton) if b.text() == label)
                btn.click()
                self.assertEqual(cfg['ai_refresh'], mode_key)

            # Right-click menu offers 'Live updates' shortcut when switched away from live
            tile.set_refresh_mode('5m')
            menu = QMenu()
            tile.menu(menu, tile.rect().center())
            actions = [a.text() for a in menu.actions() if a.text()]
            self.assertIn('Live updates', actions)
            next(a for a in menu.actions() if a.text() == 'Live updates').trigger()
            self.assertEqual(cfg['ai_refresh'], 'live')
            from dockline.card import Card
            card.close()
            Card.closed_at = 0.0

            # Dynamic card connection: opening card while unconnected then receiving live data populates rows
            dock.testing = False
            dock.ai.stop()
            dock.ai.testing = False
            dock.ai.latest = {
                p: {'connected': False, 'signed_in': False, 'plan': '', 'windows': [], 'updated_at': None, 'error': ''}
                for p in ('claude', 'chatgpt', 'gemini')
            }
            tile.click(tile.rect().center())
            card = tile.card
            self.assertIsNotNone(card)
            QApplication.processEvents()
            self.assertEqual(len(tile._card_rows), 0)

            dock.ai.latest['claude'] = {
                'connected': True, 'signed_in': True, 'plan': 'Pro',
                'windows': [{'key': 'session', 'label': 'Session', 'used': 24.0, 'resets_at': time.time() + 3600}],
                'updated_at': time.time(), 'error': '',
            }
            dock.ai.changed.emit(dict(dock.ai.latest))
            QApplication.processEvents()
            self.assertEqual(len(tile._card_rows), 1)

            card.close()
            dock.testing = True
            dock.close()
            dock.deleteLater()
            QApplication.processEvents()
        finally:
            motion.on = real_motion

    def test_open_card_survives_readings_changing_shape_over_and_over(self):
        """Antigravity at work re-reads Gemini every few seconds; each time the reading's shape
        changed (connected, an error, more windows) the open card rebuilt its rows, and the old
        rows were freed at once, outside Qt (the user, 2026-11-30: Dockline crashed on opening the
        AI card with Antigravity running). Old rows now stay in the card until Qt deletes them."""
        import time
        import shiboken6
        from PySide6.QtWidgets import QApplication
        from dockline import motion, suitesettings
        from dockline.card import Card
        from dockline.dock import Dock

        real_motion = motion.on
        motion.on = lambda: False
        try:
            cfg = Config(None)
            cfg['widgets'] = ['ai_limits', 'gemini']
            dock = Dock(cfg, testing=True)
            dock.testing = False
            dock.ai.stop()
            dock.ai.testing = False
            soon = time.time() + 3600
            shapes = [
                {'connected': True, 'signed_in': True, 'plan': 'Antigravity', 'updated_at': time.time(), 'error': '',
                 'windows': [{'key': 'session', 'label': 'Session', 'used': 30.0, 'resets_at': soon}],
                 'estimate': {'session': 1.25}, 'estimate_source': 'Antigravity'},
                {'connected': False, 'signed_in': True, 'plan': '', 'windows': [], 'updated_at': None,
                 'error': 'Rate-limited.'},
                {'connected': True, 'signed_in': True, 'plan': 'Antigravity', 'updated_at': time.time(),
                 'error': ai.READ_FAILED,
                 'windows': [{'key': 'session', 'label': 'Session', 'used': 31.0, 'resets_at': soon},
                             {'key': 'weekly', 'label': 'Weekly', 'used': 12.0, 'resets_at': soon + 86400}]},
            ]
            for tile_id in ('ai_limits', 'gemini'):
                tile = next(t for t in dock.tiles if t.ID == tile_id)
                dock.ai.latest = {p: ai._empty_state(False) for p in ai.PROVIDERS}
                dock.ai.latest['gemini'] = shapes[0]
                Card.closed_at = 0.0
                tile.click(tile.rect().center())
                card = tile.card
                self.assertIsNotNone(card, tile_id)
                host = tile._providers_box.parentWidget()
                old_rows = []
                for turn in range(30):
                    old_rows += [host.layout().itemAt(i).widget() for i in range(host.layout().count())]
                    dock.ai.latest = {**dock.ai.latest, 'gemini': shapes[turn % len(shapes)]}
                    dock.ai.changed.emit(dict(dock.ai.latest))
                    tile._tick_open_card()
                    for row in old_rows:
                        if shiboken6.isValid(row):     # never a window of its own on the way out
                            self.assertFalse(row.isWindow(), tile_id)
                    QApplication.processEvents()
                self.assertTrue(shiboken6.isValid(card), tile_id)
                self.assertTrue(card.isVisible(), tile_id)
                self.assertEqual(suitesettings.misaligned(card), [], tile_id)
                card.close()
                QApplication.processEvents()
            dock.testing = True
            dock.close()
            dock.deleteLater()
            QApplication.processEvents()
        finally:
            motion.on = real_motion

    def test_one_service_failing_keeps_the_others(self):
        import time
        cfg = Config(None)
        coord = ai.AIUsage(cfg, testing=False, home=self.folder)
        soon = time.time() + 3600
        good = {'connected': True, 'signed_in': True, 'plan': 'Pro', 'updated_at': time.time(), 'error': '',
                'windows': [{'key': 'session', 'label': 'Session', 'used': 10.0, 'resets_at': soon}]}
        real = dict(ai.FETCHERS)
        calls = {'n': 0}

        def gemini(**_):
            calls['n'] += 1
            if calls['n'] > 1:
                raise ValueError('half-written transcript')
            return dict(good)

        try:
            ai.FETCHERS.update(claude=lambda **_: dict(good), chatgpt=lambda **_: None, gemini=gemini)
            first = coord.refresh_sync()
            self.assertTrue(first['gemini']['connected'])
            self.assertFalse(first['chatgpt']['connected'])
            self.assertEqual(first['chatgpt']['error'], ai.READ_FAILED)
            second = coord.refresh_sync()
            self.assertTrue(second['claude']['connected'])
            self.assertTrue(second['gemini']['connected'])            # the last reading is kept
            self.assertEqual(second['gemini']['error'], ai.READ_FAILED)
        finally:
            ai.FETCHERS.clear()
            ai.FETCHERS.update(real)
            coord.stop()

    def test_credentials_and_folders_read_from_two_threads_at_once(self):
        """The poller's thread and the dock's both read the saved sign-ins and scan the CLIs'
        folders; with Antigravity busy they did so at the same moment."""
        import threading
        cfg = Config(None)
        coord = ai.AIUsage(cfg, testing=False, home=self.folder)
        (self.folder / '.gemini' / 'antigravity-cli' / 'brain' / 'a' / '.system_generated' / 'logs').mkdir(parents=True)
        errors = []

        def hammer():
            try:
                for _ in range(40):
                    ai.read_windows_gemini_credentials()
                    coord._scan_local_state()
                    coord._save_cache()
            except Exception as error:             # noqa: BLE001
                errors.append(error)

        threads = [threading.Thread(target=hammer) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        coord.stop()
        self.assertEqual(errors, [])
        self.assertFalse(any(thread.is_alive() for thread in threads))

    def test_gemini_weekly_summary_and_circular_card_gauges(self):
        from PySide6.QtCore import QRectF
        from dockline import ai, look as L
        from dockline.card import Card
        from dockline.dock import Dock

        seen_uas = []

        def fake_summary_opener(url, method='GET', headers=None, body=None, timeout=8):
            seen_uas.append((headers or {}).get('User-Agent', ''))
            if 'loadCodeAssist' in url:
                return {'cloudaicompanionProject': 'agy-proj-weekly'}
            if 'retrieveUserQuotaSummary' in url:
                return {
                    'groups': [
                        {
                            'displayName': 'Gemini Models',
                            'buckets': [
                                {'bucketId': 'gemini-weekly', 'window': 'weekly',
                                 'remainingFraction': 0.89, 'resetTime': '2027-01-22T00:00:00Z'},
                                {'bucketId': 'gemini-5h', 'window': '5h',
                                 'remainingFraction': 0.84, 'resetTime': '2027-01-15T10:00:00Z'},
                            ],
                        },
                        {
                            'displayName': 'Claude and GPT models',
                            'buckets': [
                                {'bucketId': '3p-weekly', 'window': 'weekly',
                                 'remainingFraction': 0.95, 'resetTime': '2027-01-22T00:00:00Z'},
                                {'bucketId': '3p-5h', 'window': '5h',
                                 'remainingFraction': 1.0, 'resetTime': '2027-01-15T12:00:00Z'},
                            ],
                        },
                    ]
                }
            return {}

        empty_home = self.folder / 'agy-weekly-home'
        empty_home.mkdir()
        state = ai.fetch_gemini(
            home=empty_home,
            opener=fake_summary_opener,
            cred_reader=lambda: [('gemini:antigravity', 'agy-weekly-tok', None, 100.0)],
        )
        self.assertTrue(state['connected'])
        self.assertEqual(state['plan'], 'Antigravity')
        self.assertTrue(any('hub/2.' in ua or 'acp/' in ua for ua in seen_uas))
        self.assertEqual(
            [(w['label'], w['used']) for w in state['windows']],
            [('Session', 16.0), ('Weekly', 11.0), ('Claude 5h', 0.0), ('Claude Wk', 5.0)],
        )

        # Open AI Limits card and verify each window renders as a circular progress ring in a horizontal grid
        Card.closed_at = 0.0
        cfg = Config(None)
        cfg['ai_enabled'] = ['claude', 'gemini']
        cfg['widgets'] = ['ai_limits']
        dock = Dock(cfg, testing=True)
        tile = next(t for t in dock.tiles if t.ID == 'ai_limits')
        tile.click(tile.rect().center())
        card = tile.card
        self.assertIsNotNone(card)
        # 2 Claude windows + 4 Gemini Antigravity windows = 6 circular ring cells
        self.assertEqual(len(tile._card_rows), 6)

        real_ring = L.ring
        drawn_rings = []

        def spy_ring(painter, rect, *rest):
            drawn_rings.append(QRectF(rect))
            return real_ring(painter, rect, *rest)

        L.ring = spy_ring
        try:
            card.grab()
        finally:
            L.ring = real_ring
        self.assertEqual(len(drawn_rings), 6)

        card.close()
        dock.deleteLater()


class AppIconTests(Temp):
    """Apps whose program file has no icon: Store apps and programs that set one only on their windows."""

    def setUp(self):
        super().setUp()
        self.patched(app_windows=lambda pid: [])               # no real windows in the strip

    make = DockTests.make
    apps = DockTests.apps

    def blank_program(self) -> str:
        path = self.folder / 'NoIcon.exe'
        path.write_bytes(b'MZ' + b'\0' * 510)                # a program file with no icon in it
        return str(path)

    def patched(self, **stand_ins):
        saved = {name: getattr(win, name) for name in stand_ins}
        for name, value in stand_ins.items():
            setattr(win, name, value)
        self.addCleanup(lambda: [setattr(win, name, value) for name, value in saved.items()])

    def test_program_files_with_and_without_icons(self):
        explorer = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'explorer.exe')
        self.assertTrue(win.has_own_icon(explorer))
        self.assertFalse(win.has_own_icon(self.blank_program()))
        self.assertTrue(win.has_own_icon(str(some_shortcut())))       # shortcuts are left to the shell
        self.assertEqual(win.package_app_id(os.getpid()), '')         # Python is not a packaged app

    def test_apps_folder_gives_a_packaged_apps_logo(self):
        found = win.app_id_image('windows.immersivecontrolpanel_cw5n1h2txyewy!microsoft.windows.immersivecontrolpanel', 64)
        if found is None:
            self.skipTest('Settings is not in the Apps folder here')
        data, width, height = found
        self.assertGreaterEqual(width, 32)
        self.assertEqual(len(data), width * height * 4)
        self.assertTrue(any(data[3::4]), 'the logo is see-through everywhere')
        self.assertIsNone(win.app_id_image('No.Such.App_0000000000000!App', 64))

    def test_store_app_shows_its_package_logo(self):
        red = bytes([0, 0, 255, 255]) * 16                           # BGRA
        self.patched(app_id_of=lambda window: ('Some.App_x!App', True),
                     app_id_image=lambda app_id, size: (red, 4, 4))
        dock = self.make()
        tile = self.apps(dock)
        group = win.Group(r'C:\Program Files\WindowsApps\Some.App_x\App.exe', [win.Window(201, 'Store', 9, '')])
        pixmap = tile.icon_for(group)
        self.assertIsNotNone(pixmap)
        self.assertEqual(pixmap.toImage().pixelColor(1, 1).red(), 255)
        dock.deleteLater()

    def test_program_without_an_icon_shows_its_windows(self):
        from PySide6.QtGui import QColor, QImage
        image = QImage(16, 16, QImage.Format_ARGB32)
        image.fill(QColor(0, 200, 0))
        asked = []

        def window_icon(hwnd):
            asked.append(hwnd)
            return 0
        self.patched(app_id_of=lambda window: ('', False), window_icon=window_icon)
        dock = self.make()
        tile = self.apps(dock)
        blank = self.blank_program()
        pixmap = tile.icon_for(win.Group(blank, [win.Window(301, 'Settings', 9, blank)]))
        self.assertEqual(asked, [301], 'the window was not asked for its icon')
        self.assertIsNotNone(pixmap)                                  # the blank picture, for now
        self.assertIn(blank.lower(), tile.blank_icons)                # and it looks again later
        explorer = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'explorer.exe')
        asked.clear()
        self.assertIsNotNone(tile.icon_for(win.Group(explorer, [win.Window(302, 'Files', 9, explorer)])))
        self.assertEqual(asked, [], 'a program with its own icon shows that')
        dock.deleteLater()

    def test_program_icon_comes_from_its_file_not_the_shells_cache(self):
        # The shell's cached icon for a program can be another's: Discord Canary showed Siemens NX
        # 2306's on the test PC (2026-12-10), mintty.exe Snipping Tool's. The dock reads the file itself.
        from PySide6.QtGui import QColor, QIcon, QPixmap
        from dockline import widgets
        stale = QPixmap(256, 256)
        stale.fill(QColor(255, 0, 0))

        class Stale:
            def icon(self, info):
                return QIcon(stale)
        self.patched(app_id_of=lambda window: ('', False))
        dock = self.make()
        tile = self.apps(dock)
        tile.provider = Stale()
        explorer = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'explorer.exe')
        pixmap = tile.icon_for(win.Group(explorer, [win.Window(311, 'Files', 9, explorer)]))
        self.assertIsNotNone(pixmap)
        image = pixmap.toImage()
        centre = image.pixelColor(image.width() // 2, image.height() // 2)
        self.assertNotEqual((centre.red(), centre.green(), centre.blue()), (255, 0, 0),
                            'the shell\'s stale cached icon was shown')
        self.assertIsNone(widgets.program_pixmap(str(some_shortcut()), 20, 1.0))     # shortcuts: the shell's
        self.assertIsNotNone(widgets.program_pixmap(explorer, 20, 1.0))
        dock.deleteLater()

    def test_icons_are_made_smaller_ahead_with_smooth_edges(self):
        from PySide6.QtGui import QColor, QPixmap
        dock = self.make()
        tile = self.apps(dock)
        big = QPixmap(256, 256)
        big.fill(QColor(200, 30, 30))
        small = tile.sized_icon(big, 40.4)
        self.assertEqual((small.width(), small.height()), (40, 40))
        self.assertIs(tile.sized_icon(big, 40), small)                 # kept, not made again
        self.assertIs(tile.sized_icon(big, 300), big)                   # never made bigger
        dock.deleteLater()

    def test_straight_alpha_logos_are_premultiplied(self):
        straight = bytes([200, 100, 50, 128, 0, 0, 0, 255, 255, 255, 255, 0])
        self.assertFalse(win._premultiplied(straight))
        self.assertEqual(list(win._premultiply(straight)), [100, 50, 25, 128, 0, 0, 0, 255, 0, 0, 0, 0])
        self.assertTrue(win._premultiplied(bytes([100, 50, 25, 128, 9, 9, 9, 255])))

    def shortcut_with_icon(self, name: str, icon: str, index: int = 0) -> str:
        """A shortcut file that names no target, only where its icon is (as File Explorer's pin)."""
        import struct
        text = icon.encode('utf-16-le')
        header = bytearray(0x4C)
        struct.pack_into('<I', header, 0, 0x4C)
        struct.pack_into('<I', header, 20, 0x40 | 0x80)                 # HasIconLocation, IsUnicode
        struct.pack_into('<i', header, 0x38, index)
        path = self.folder / name
        path.write_bytes(bytes(header) + struct.pack('<H', len(icon)) + text + b'\0\0\0\0')
        return str(path)

    def test_shortcuts_tell_where_their_icon_is(self):
        path = self.shortcut_with_icon('Files.lnk', '%windir%\\explorer.exe', 3)
        found = shortcuts.read(path)
        self.assertEqual(found.icon.lower(), os.path.expandvars('%windir%\\explorer.exe').lower())
        self.assertEqual(found.icon_index, 3)

    def test_pinned_shortcut_shows_its_icon_large_and_without_an_arrow(self):
        path = self.shortcut_with_icon('File Explorer.lnk', '%windir%\\explorer.exe')
        dock = self.make()
        tile = self.apps(dock)
        pixmap = tile.icon_for(win.Group(path, pinned=True))
        self.assertIsNotNone(pixmap)
        from dockline import motion
        wanted = round(round(dock.tile_height * motion.MAGNIFY * tile.ICON) * tile.devicePixelRatioF())
        self.assertEqual(pixmap.width(), wanted)          # the shell's own was 32 px with an arrow
        dock.deleteLater()

    def test_an_ico_beside_a_program_is_found(self):
        program = self.folder / 'ask_browser.exe'
        program.write_bytes(b'MZ')
        (self.folder / 'ask-browser.ico').write_bytes(b'')
        (self.folder / 'other.ico').write_bytes(b'')
        self.assertEqual(win.icon_beside(str(program)).lower(), str(self.folder / 'ask-browser.ico').lower())
        self.assertEqual(win.icon_beside(str(self.folder / 'none.exe')), '')
        (self.folder / 'ask-browser-dark.ico').write_bytes(b'')
        self.assertEqual(win.icon_beside(str(program), dark=True).lower(),
                         str(self.folder / 'ask-browser-dark.ico').lower())
        self.assertEqual(win.icon_beside(str(program)).lower(), str(self.folder / 'ask-browser.ico').lower())

    def test_apps_inside_one_program_get_tiles_of_their_own(self):
        host = r'C:\Program Files (x86)\Overwolf\Overwolf.exe'
        windows = [win.Window(501, 'Overwolf', 5, host), win.Window(502, 'Tracker', 5, host),
                   win.Window(503, 'Overwolf 2', 5, host), win.Window(504, 'Edge', 6, r'C:\e\msedge.exe')]
        ids = {501: '', 502: 'overwolf.tracker', 503: '', 504: 'MSEdge'}
        self.patched(window_app_ids=lambda found: {w.hwnd: ids[w.hwnd] for w in found},
                     app_windows=lambda pid: windows)
        dock = self.make()
        tile = self.apps(dock)
        self.assertEqual(tile.app_ids_apart(windows), {502: 'overwolf.tracker'})
        tile.refresh()
        apart = [g for g in tile.groups if g.app_id]
        self.assertEqual([[w.hwnd for w in g.windows] for g in apart], [[502]])
        self.assertEqual(len(tile.groups), 3)
        dock.deleteLater()

    EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'

    def edge_windows(self, ids):
        windows = [win.Window(hwnd, f'Window {hwnd}', 40, self.EDGE) for hwnd in ids]
        self.patched(window_app_ids=lambda found: {w.hwnd: ids[w.hwnd] for w in found},
                     app_windows=lambda pid: windows,
                     taskbar_settings=lambda: (True, 0),       # pins show on every dock, whatever this PC's setting
                     web_app_server=lambda window, app_id: '')  # not this PC's real Homework Hub
        real = shortcuts.web_app_shortcut
        shortcuts.web_app_shortcut = lambda app_id: ''        # nothing from this PC's Start menu
        self.addCleanup(setattr, shortcuts, 'web_app_shortcut', real)

    def test_web_app_ids(self):
        self.assertTrue(shortcuts.web_app_id('MSEdge.127.0.0.1_/'))       # Edge --app=<url> (Homework Hub)
        self.assertTrue(shortcuts.web_app_id('MSEdge._crx_abcdefgh'))     # an installed web app
        self.assertTrue(shortcuts.web_app_id('Chrome._crx_abcdefgh.UserData.Profile1'))
        self.assertFalse(shortcuts.web_app_id('MSEdge'))                  # the browser itself
        self.assertFalse(shortcuts.web_app_id('MSEdge.Profile1'))
        self.assertFalse(shortcuts.web_app_id('overwolf.tracker'))
        self.assertFalse(shortcuts.web_app_id(''))

    def test_a_web_app_keeps_its_own_tile_beside_the_browser(self):
        self.edge_windows({701: 'MSEdge.127.0.0.1_/', 702: 'MSEdge', 703: 'MSEdge'})
        dock = self.make()
        dock.cfg['pinned'] = [self.EDGE]
        tile = self.apps(dock)
        tile.refresh()
        pin = next(g for g in tile.groups if g.pinned)
        web = next(g for g in tile.groups if g.web)
        self.assertEqual(len(tile.groups), 2)
        self.assertEqual([w.hwnd for w in pin.windows], [702, 703])
        self.assertEqual([w.hwnd for w in web.windows], [701])
        self.assertEqual(tile.name_of(tile.groups.index(web)), 'Window 701')
        dock.deleteLater()

    def test_a_web_app_never_takes_over_the_browsers_pin(self):
        self.edge_windows({701: 'MSEdge.127.0.0.1_/'})                    # Edge itself closed
        dock = self.make()
        dock.cfg['pinned'] = [self.EDGE]
        tile = self.apps(dock)
        tile.refresh()
        self.assertEqual(len(tile.groups), 2)
        pin = next(g for g in tile.groups if g.pinned)
        web = next(g for g in tile.groups if g.web)
        self.assertEqual(pin.windows, [])                                  # Edge's pin: still Edge, closed
        self.assertEqual([w.hwnd for w in web.windows], [701])
        dock.deleteLater()

    def test_a_web_apps_windows_join_its_own_pinned_shortcut(self):
        pin = str(self.folder / 'Homework Hub.lnk')
        real = shortcuts.read
        shortcuts.read = lambda path: (shortcuts.Shortcut(path, self.EDGE, '--app=http://127.0.0.1:5000/')
                                       if path == pin else real(path))
        self.addCleanup(setattr, shortcuts, 'read', real)
        self.edge_windows({701: 'MSEdge.127.0.0.1_/', 702: 'MSEdge'})
        dock = self.make()
        dock.cfg['pinned'] = [self.EDGE, pin]
        tile = self.apps(dock)
        tile.refresh()
        by_path = {g.path.lower(): [w.hwnd for w in g.windows] for g in tile.groups}
        self.assertEqual(by_path, {self.EDGE.lower(): [702], pin.lower(): [701]})
        self.assertTrue(shortcuts.web_app_matches(pin, 'MSEdge.127.0.0.1_/'))
        self.assertFalse(shortcuts.web_app_matches(pin, 'MSEdge.127.0.0.2_/'))
        self.assertFalse(shortcuts.web_app_matches(pin, 'MSEdge'))
        dock.deleteLater()

    def test_the_program_serving_a_local_web_app_is_found(self):
        server = r'C:\Users\me\homework-hub\dist\HomeworkHub.exe'
        other = r'C:\Tools\devserver.exe'
        paths = {40: self.EDGE, 41: self.EDGE, 50: server, 60: other, 4: r'C:\Windows\System32\svchost.exe'}
        self.patched(process_path=lambda pid: paths.get(pid, ''))
        ip = 127 | (1 << 24)                                  # 127.0.0.1, first byte first
        listen = [(2, ip, 5000, 0, 0, 50), (2, ip, 135, 0, 0, 4), (2, ip, 8080, 0, 0, 60)]
        edge_to = lambda port, pid=41: (5, ip, 60000 + port % 1000, ip, port, pid)    # noqa: E731
        self.assertEqual(win.local_server(self.EDGE, 'Homework Hub', listen + [edge_to(5000)]), server)
        self.assertEqual(win.local_server(self.EDGE, 'Some page', listen + [edge_to(135)]), '')   # Windows'
        self.assertEqual(win.local_server(self.EDGE, 'Homework Hub', listen), server)     # idle page: by name
        self.assertEqual(win.local_server(self.EDGE, 'Some page', listen), '')            # no name to go by
        both = listen + [edge_to(5000), edge_to(8080)]
        self.assertEqual(win.local_server(self.EDGE, 'Homework Hub', both), server)       # named like the title
        self.assertEqual(win.local_server(self.EDGE, 'Some page', both), '')              # no telling which
        self.assertEqual(win.local_server(self.EDGE, 'x', listen + [edge_to(5000, pid=60)]), '')  # not Edge's

    def test_a_local_web_app_sits_on_its_programs_tile_with_its_icon(self):
        explorer = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'explorer.exe')   # stands in for the server
        self.edge_windows({701: 'MSEdge.127.0.0.1_/', 702: 'MSEdge'})
        self.patched(web_app_server=lambda window, app_id: explorer)
        dock = self.make()
        dock.cfg['pinned'] = [self.EDGE, explorer]
        tile = self.apps(dock)
        tile.refresh()
        by_path = {g.path.lower(): [w.hwnd for w in g.windows] for g in tile.groups}
        self.assertEqual(by_path, {self.EDGE.lower(): [702], explorer.lower(): [701]})
        group = next(g for g in tile.groups if g.web)
        self.assertFalse(tile.browser_only(group))
        self.assertEqual(tile.app_name(group), 'Window 701')
        self.patched(app_id_of=lambda window: ('MSEdge.127.0.0.1_/', False), app_id_image=lambda app_id, size: None,
                     window_icon=lambda hwnd: 0)
        pixmap = tile.icon_for(group)
        from dockline import motion
        wanted = round(round(dock.tile_height * motion.MAGNIFY * tile.ICON) * tile.devicePixelRatioF())
        self.assertEqual(pixmap.width(), wanted)          # the program's large icon, not the page's 32 px one
        dock.deleteLater()

    def test_a_web_app_shows_its_windows_icon_not_the_browsers(self):
        import ctypes
        from PySide6.QtGui import QImage
        handle = ctypes.windll.user32.LoadIconW(None, ctypes.c_void_p(32516))     # IDI_INFORMATION
        self.patched(app_id_of=lambda window: ('MSEdge.127.0.0.1_/', False), app_id_image=lambda app_id, size: None,
                     window_icon=lambda hwnd: handle)
        dock = self.make()
        tile = self.apps(dock)
        explorer = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'explorer.exe')   # stands in for Edge
        group = win.Group(explorer, [win.Window(701, 'Homework Hub', 9, explorer)], app_id='MSEdge.127.0.0.1_/',
                          web=True)
        pixmap = tile.icon_for(group)
        self.assertEqual(pixmap.toImage(), QImage.fromHICON(handle))      # small as it may be: the app's own
        dock.deleteLater()

    def test_an_app_inside_another_program_shows_its_windows_large_icon(self):
        explorer = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'explorer.exe')
        handle = win.file_icon(explorer, 0, 64)
        self.addCleanup(win.destroy_icon, handle)
        self.patched(app_id_of=lambda window: ('overwolf.tracker', False), app_id_image=lambda app_id, size: None,
                     window_icon=lambda hwnd: handle)
        dock = self.make()
        tile = self.apps(dock)
        pixmap = tile.icon_for(win.Group(explorer, [win.Window(601, 'Tracker', 9, explorer)]))
        self.assertEqual(pixmap.width(), 64)              # the window's, not the program file's
        dock.deleteLater()

    def test_only_small_icons_are_told_apart(self):
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
        from dockline import widgets

        def icon(side, filled):
            pixmap = QPixmap(side, side)
            pixmap.fill(QColor(0, 0, 0, 0))
            painter = QPainter(pixmap)
            painter.fillRect(QRect(0, 0, filled, filled), QColor(20, 20, 20))
            painter.end()
            return QIcon(pixmap)
        self.assertTrue(widgets.small_only(icon(32, 32)))           # nothing bigger than 32
        self.assertTrue(widgets.small_only(icon(256, 48)))          # a 48 in the corner of a 256
        self.assertFalse(widgets.small_only(icon(256, 220)))        # a real large icon

    def test_relaunch_commands_and_icon_resources_are_read(self):
        self.assertEqual(win.split_command(r'C:\Program Files\Git\git-bash.exe'),
                         (r'C:\Program Files\Git\git-bash.exe', ''))           # unquoted, as mintty writes it
        self.assertEqual(win.split_command(r'"C:\a b\app.exe" --profile 2'), (r'C:\a b\app.exe', '--profile 2'))
        self.assertEqual(win.split_command(r'C:\Over wolf\launcher.exe -launchapp x'),
                         (r'C:\Over wolf\launcher.exe', '-launchapp x'))
        self.assertEqual(win.icon_resource(r'C:\Program Files\Git\git-bash.exe'),
                         (r'C:\Program Files\Git\git-bash.exe', 0))
        self.assertEqual(win.icon_resource(r'"C:\x\shell32.dll",-27'), (r'C:\x\shell32.dll', -27))
        self.assertEqual(win.icon_resource(r'C:\x\app.ico,3'), (r'C:\x\app.ico', 3))
        self.assertEqual(win.indirect_text('Git Bash'), 'Git Bash')
        self.assertTrue(win.indirect_text("@shell32.dll,-21769"))   # a resource name is looked up (Desktop)
        self.assertIsNone(win.window_relaunch(0))                    # no such window

    def git_bash(self, pinned=()):
        """Git Bash as it runs: mintty.exe's windows, naming git-bash.exe (here stood in by explorer.exe
        and notepad.exe, programs every PC has) as what starts them, with its icon and name."""
        system = os.environ.get('SystemRoot', r'C:\Windows')
        mintty, launcher = os.path.join(system, 'notepad.exe'), os.path.join(system, 'explorer.exe')
        windows = [win.Window(801, 'ubuntu@host: ~', 30, mintty), win.Window(802, 'MINGW64:/c', 31, mintty)]
        relaunch = win.Relaunch(launcher, '', launcher, 0, 'Git Bash')
        self.patched(app_windows=lambda pid: windows, window_app_ids=lambda found: {w.hwnd: '' for w in found},
                     window_relaunches=lambda found: {w.hwnd: relaunch for w in found},
                     taskbar_settings=lambda: (True, 0))
        dock = self.make()
        dock.cfg['pinned'] = list(pinned)
        tile = self.apps(dock)
        tile.refresh()
        return dock, tile, launcher

    def test_a_window_naming_its_launcher_shows_as_that_app(self):
        dock, tile, launcher = self.git_bash()
        self.assertEqual(len(tile.groups), 1)
        group = tile.groups[0]
        self.assertEqual(group.path, launcher)                             # starts, pins and opens as git-bash.exe
        self.assertEqual([w.hwnd for w in group.windows], [801, 802])
        self.assertEqual(group.icon, (launcher, 0))
        self.assertEqual(tile.app_name(group), 'Git Bash')
        self.patched(app_id_of=lambda window: ('GitForWindows.Bash', False), app_id_image=lambda app_id, size: None,
                     window_icon=lambda hwnd: 0)
        pixmap = tile.icon_for(group)
        expected = tile.file_pixmap(launcher, 0, round(dock.tile_height * __import__('dockline.motion').motion.MAGNIFY
                                                         * tile.ICON), tile.devicePixelRatioF())
        self.assertEqual(pixmap.toImage(), expected.toImage())           # the launcher's icon, not the window program's
        dock.deleteLater()

    def test_a_window_naming_its_launcher_joins_the_launchers_pin(self):
        system = os.environ.get('SystemRoot', r'C:\Windows')
        dock, tile, launcher = self.git_bash(pinned=[os.path.join(system, 'explorer.exe')])
        self.assertEqual(len(tile.groups), 1)
        self.assertTrue(tile.groups[0].pinned)
        self.assertEqual([w.hwnd for w in tile.groups[0].windows], [801, 802])
        dock.deleteLater()

    def test_a_relaunch_with_arguments_keeps_its_own_tile(self):
        system = os.environ.get('SystemRoot', r'C:\Windows')
        mintty, launcher = os.path.join(system, 'notepad.exe'), os.path.join(system, 'explorer.exe')
        windows = [win.Window(811, 'Tracker', 30, mintty)]
        relaunch = win.Relaunch(launcher, '-launchapp tracker', launcher, 0, 'Tracker')
        self.patched(app_windows=lambda pid: windows, window_app_ids=lambda found: {w.hwnd: '' for w in found},
                     window_relaunches=lambda found: {w.hwnd: relaunch for w in found},
                     taskbar_settings=lambda: (True, 0))
        dock = self.make()
        tile = self.apps(dock)
        tile.refresh()
        group = tile.groups[0]
        self.assertEqual(group.path, mintty)              # opening the launcher bare would not start this app
        self.assertEqual(group.icon, (launcher, 0))       # but it still shows the app's own icon and name
        self.assertEqual(tile.app_name(group), 'Tracker')
        dock.deleteLater()

    def test_placeholder_program_icon_gives_way_to_the_windows_own(self):
        import ctypes
        from dockline import widgets
        handle = ctypes.windll.user32.LoadIconW(None, ctypes.c_void_p(32516))     # IDI_INFORMATION
        self.patched(app_id_of=lambda window: ('', False), window_set_icon=lambda hwnd: handle)
        real_small_only = widgets.small_only
        widgets.small_only = lambda icon: True
        self.addCleanup(setattr, widgets, 'small_only', real_small_only)
        dock = self.make()
        tile = self.apps(dock)
        explorer = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'explorer.exe')
        pixmap = tile.icon_for(win.Group(explorer, [win.Window(401, 'Ask', 9, explorer)]))
        from PySide6.QtGui import QImage
        self.assertEqual(pixmap.toImage(), QImage.fromHICON(handle))
        dock.deleteLater()


class CentredTextTests(Temp):
    """Every line of text on every settings page has its letters centred on the icon, switch,
    button or box beside it - "Settings" by the logo too (the user, 2026-11-27: "Text not
    centered man check all the text check all the spacing")."""

    def test_every_settings_page(self):
        from PySide6.QtCore import QEventLoop, QTimer
        from dockline import suitesettings
        from dockline.dock import Dock
        from dockline.settings_window import SettingsWindow
        cfg = Config(None)
        cfg['widgets'] = ['start', 'apps', 'language', 'clock']
        dock = Dock(cfg, testing=True)
        window = SettingsWindow(dock)
        window.show()
        try:
            for index, title in enumerate(window.nav.titles()):
                window.nav.choose(index)
                loop = QEventLoop()
                QTimer.singleShot(400, loop.quit)
                loop.exec()
                self.assertEqual(suitesettings.misaligned(window), [], title)
        finally:
            window.close()
            dock.close()
            dock.deleteLater()


class SettingsPagesTests(Temp):
    """Settings' pages in order, each setting kept, and what depends on auto-hide."""

    def setUp(self):
        super().setUp()
        from dockline.dock import Dock
        from dockline.settings_window import SettingsWindow
        cfg = Config(None)
        cfg['widgets'] = ['start', 'clock']
        self.dock = Dock(cfg, testing=True)
        self.window = SettingsWindow(self.dock)

    def tearDown(self):
        self.window.close()
        self.dock.close()
        self.dock.deleteLater()
        super().tearDown()

    def switch(self, name):
        from PySide6.QtWidgets import QCheckBox
        return next(box for box in self.window.findChildren(QCheckBox) if box.text() == name)

    def test_pages_in_order_and_widgets_opened_by_name(self):
        self.assertFalse(self.window.picker.samples, 'opening General should not draw widget previews')
        self.assertEqual(self.window.nav.titles(), ['General', 'Dock', 'Widgets', 'Time and weather', 'About'])
        self.window.open_page('widgets')                       # as Dock.open_picker
        self.assertIs(self.dock.picker, self.window.picker)
        self.assertTrue(self.dock.editing)
        self.window.open_page('time and weather')
        self.assertIsNone(self.dock.picker)
        self.assertFalse(self.dock.editing)

    def test_previews_follow_the_visible_cards(self):
        from PySide6.QtTest import QTest
        from dockline.widgets import WIDGETS
        self.window.show()
        self.window.open_page('widgets')
        picker = self.window.picker
        QTest.qWait(200)
        first = set(picker.samples)
        self.assertIn(WIDGETS[0].ID, first)
        self.assertNotIn(WIDGETS[-1].ID, first)
        bar = picker.area.verticalScrollBar()
        bar.setValue(bar.maximum())
        QTest.qWait(200)
        self.assertIn(WIDGETS[-1].ID, picker.samples)
        self.assertTrue(first < set(picker.samples))
        picker.search.setText('no widget matches this phrase')
        picker.search.clear()
        self.window.open_page('general')
        QTest.qWait(20)

    def test_a_click_never_blanks_the_previews(self):
        from unittest import mock
        from PySide6.QtTest import QTest
        from dockline import picker as pages
        self.window.show()
        self.window.open_page('widgets')
        picker = self.window.picker
        QTest.qWait(200)
        first, paint = {}, pages._Choice.paintEvent

        def seen(card, event):
            first.setdefault(card.key, not card.picture.pixmap().isNull() or card.picture.isHidden())
            paint(card, event)
        with mock.patch.object(pages._Choice, 'paintEvent', seen):
            for change in (lambda: picker.toggle('notes', True), self.dock.rebuild,
                           lambda: picker.toggle('notes', False)):
                first.clear()
                change()                                       # each makes every card anew
                QTest.qWait(50)
                self.assertTrue(first and all(first.values()), first)

    def test_a_preview_that_fails_leaves_no_gap(self):
        from unittest import mock
        from PySide6.QtTest import QTest
        from dockline import picker as pages
        picker = self.window.picker
        with mock.patch.object(pages.WIDGETS[0], 'setup', side_effect=OSError):
            self.window.show()
            self.window.open_page('widgets')
            QTest.qWait(200)
        self.assertIsNone(picker.samples[pages.WIDGETS[0].ID])
        card = picker.findChild(pages._Choice)
        self.assertTrue(card.picture.isHidden())
        picker.refresh()                                       # known to fail: hidden from the start
        self.assertTrue(picker.area.widget().findChild(pages._Choice).picture.isHidden())

    def test_every_choice_is_kept(self):
        from unittest import mock
        from PySide6.QtWidgets import QPushButton
        cfg = self.dock.cfg
        with mock.patch.object(self.dock, 'changed'):          # kept, without doing it to this PC
            for name, key in (('Start with Windows', 'startup'), ('App badges', 'app_badges'),
                              ('Hide the Windows taskbar', 'hide_taskbar'), ('Show the dock for alerts', 'alerts'),
                              ('Show the dock for notifications', 'alert_notices'),
                              ('Hide the dock automatically', 'autohide')):
                before = cfg[key]
                self.switch(name).click()
                self.assertEqual(cfg[key], not before, name)
            for words, key, value in (('Midnight', 'look', 'midnight'), ('Large', 'size', 'L'), ('Top', 'edge', 'top'),
                                      ('24-hour', 'clock24', True), ('Fahrenheit', 'fahrenheit', True)):
                next(b for b in self.window.findChildren(QPushButton, 'segment') if b.text() == words).click()
                self.assertEqual(cfg[key], value, words)

    def test_alerts_wait_for_auto_hide_and_keep_their_value(self):
        shown = [self.switch('Show the dock for alerts'), self.switch('Show the dock for notifications')]
        self.assertTrue(all(box.isEnabled() for box in shown))
        self.window.autohide_box.click()
        self.assertFalse(any(box.isEnabled() for box in shown))
        self.assertTrue(all(box.isChecked() for box in shown))
        self.assertTrue(self.dock.cfg['alerts'] and self.dock.cfg['alert_notices'])
        self.window.autohide_box.click()
        self.assertTrue(all(box.isEnabled() for box in shown))


class PreviewTests(Temp):
    """The Widgets page's samples: no word cut, and apps to see with none open or pinned."""

    def setUp(self):
        super().setUp()
        from dockline.dock import Dock
        from dockline.picker import Picker
        cfg = Config(None)
        cfg['widgets'], cfg['pinned'] = ['start'], []
        self.dock = Dock(cfg, testing=True)
        self.picker = Picker(self.dock, embedded=True)
        self.picker.samples.clear()

    def tearDown(self):
        self.picker.deleteLater()
        self.dock.close()
        self.dock.deleteLater()
        super().tearDown()

    def test_size_change_redraws_cached_widget_samples(self):
        from dockline.settings_window import SettingsWindow
        from dockline.widgets import StartTile
        window = SettingsWindow(self.dock)
        self.addCleanup(window.deleteLater)
        for size in ('S', 'L', 'S'):
            with self.subTest(size):
                window.set('size', size, 'size')
                picture = window.picker.preview(StartTile)
                self.assertIsNotNone(picture)
                self.assertEqual(round(picture.height() / picture.devicePixelRatio()), self.dock.bar_height)
                self.assertIs(picture, window.picker.preview(StartTile))

    def test_samples_have_no_remove_badge_or_handle(self):
        from dockline import widgets
        self.dock.set_editing(False)
        plain = [self.picker.preview(tile).toImage() for tile in (widgets.StartTile, widgets.WeatherTile)]
        self.picker.samples.clear()
        self.dock.set_editing(True)                              # as while the Widgets page is open
        for tile, image in zip((widgets.StartTile, widgets.WeatherTile), plain):
            self.assertEqual(self.picker.preview(tile).toImage(), image, tile.ID)

    def test_words_are_not_cut(self):
        from unittest import mock
        from dockline import look, sysinfo, widgets
        shown, text = [], look.text

        def kept(painter, rect, value, color, pixels, weight=400, *args, **kwargs):
            painter.setFont(look.font(pixels, weight))
            shown.append((value, painter.fontMetrics().horizontalAdvance(value) <= int(rect.width())))
            text(painter, rect, value, color, pixels, weight, *args, **kwargs)
        with mock.patch.object(sysinfo, 'battery', return_value=(57, True)), mock.patch.object(look, 'text', kept):
            for tile in (widgets.BatteryTile, widgets.WeatherTile):
                shown.clear()
                self.assertIsNotNone(self.picker.preview(tile))
                last = dict(shown)                               # as last drawn, once wide enough
                self.assertTrue(last and all(last.values()), last)

    def test_apps_with_none_open_or_pinned(self):
        from unittest import mock
        from dockline import widgets
        folder = self.folder / 'Windows'
        (folder / 'System32').mkdir(parents=True)
        for name in widgets.AppsTile.SAMPLES:
            folder.joinpath(*name).write_bytes(b'')
        with mock.patch.object(win, 'app_windows', return_value=[]), mock.patch.dict(os.environ, SystemRoot=str(folder)):
            picture = self.picker.preview(widgets.AppsTile)
        self.assertGreater(picture.width() / picture.devicePixelRatio(), 3 * self.dock.tile_height)
        self.assertEqual(self.dock.cfg['pinned'], [])            # only drawn, never pinned


class PaceTests(unittest.TestCase):
    """A paced window is drawn at most once a frame, however often it is asked (a 1000 Hz mouse over
    the apps asked hundreds of times a second: 65-88% of a core, 2026-12-13)."""

    def test_asked_without_end_drawn_once_a_frame(self):
        import time
        from PySide6.QtCore import QTimer
        from dockline import pace

        class Counted(QWidget):
            drawn = 0

            def paintEvent(self, _):
                Counted.drawn += 1

        def drawn_in_a_second(paced: bool) -> int:
            widget = Counted()
            Counted.drawn = 0
            if paced:
                pace.install(widget)
            widget.resize(200, 50)
            widget.show()
            asking = QTimer()
            asking.timeout.connect(widget.update)
            asking.start(0)
            end = time.perf_counter() + 1.0
            while time.perf_counter() < end:
                APP.processEvents()
            asking.stop()
            for _ in range(30):
                APP.processEvents()
                time.sleep(0.002)
            widget.close()
            return Counted.drawn

        frames = 1 / pace.frame_seconds()
        drawn = drawn_in_a_second(True)
        self.assertLessEqual(drawn, frames * 1.25 + 3)
        self.assertGreaterEqual(drawn, frames * 0.5)          # still drawn every frame, not starved
        self.assertGreater(drawn_in_a_second(False), drawn * 3)


class PlacementTests(Temp):
    """Where the bar goes with auto-hide off. The user's second display (2026-11-30) is 1920x1200 at
    125%, left of and lower than the 100% main one: Windows puts it at (-1920, 719); Qt, keeping the
    corner and scaling the size, at (-1920, 719, 1536x960)."""

    def test_second_display_in_windows_pixels(self):
        from PySide6.QtCore import QRect
        from dockline.dock import physical_screen, to_logical
        g = QRect(-1920, 719, 1536, 960)
        self.assertEqual(physical_screen(g, 1.25), (-1920, 719, 0, 1919))
        given = physical_screen(g, 1.25, ((-1920, 719, 0, 1919), (-1920, 719, 0, 1919)))
        self.assertEqual(given, (-1920, 719, 0, 1919))
        band = to_logical((-1920, 1919 - 65, 0, 1919), g, given, 1.25)    # a 52 px band, at 125%
        self.assertEqual(band, QRect(-1920, 719 + 908, 1536, 52))
        self.assertEqual(band.bottom(), g.bottom())                      # on the display's own bottom

    def test_main_display_unchanged(self):
        from PySide6.QtCore import QRect
        from dockline.dock import physical_screen, to_logical
        g = QRect(0, 0, 1920, 1080)
        self.assertEqual(physical_screen(g, 1.0), (0, 0, 1920, 1080))
        self.assertEqual(to_logical((0, 1028, 1920, 1080), g, (0, 0, 1920, 1080), 1.0), QRect(0, 1028, 1920, 52))

    def test_usable_area_is_windows_own_not_qts_kept_one(self):
        """A laptop at 125% (1920x1080, Qt 1536x864): Qt kept the work area from before the taskbar was
        hidden (816 high), and the auto-hidden bar rested a taskbar above the bottom (2026-12-13)."""
        from PySide6.QtCore import QRect
        from dockline.dock import usable_area
        g, stale = QRect(0, 0, 1536, 864), QRect(0, 0, 1536, 816)
        whole = (0, 0, 1920, 1080)
        self.assertEqual(usable_area(g, 1.25, (whole, whole), stale, 'bottom', False).bottom(), g.bottom())
        # the taskbar shown, and kept: the bar stays above it
        shown = (whole, (0, 0, 1920, 1020))
        self.assertEqual(usable_area(g, 1.25, shown, stale, 'bottom', False), QRect(0, 0, 1536, 816))
        # hidden by Dockline but Windows still keeps its band: the screen's own bottom
        self.assertEqual(usable_area(g, 1.25, shown, stale, 'bottom', True).bottom(), g.bottom())
        self.assertEqual(usable_area(g, 1.25, None, stale, 'bottom', True).bottom(), g.bottom())
        self.assertEqual(usable_area(g, 1.25, None, stale, 'bottom', False), stale)
        # on top, a taskbar at the top is let go of the same way
        top = (whole, (0, 60, 1920, 1080))
        self.assertEqual(usable_area(g, 1.25, top, stale, 'top', True).top(), 0)
        self.assertEqual(usable_area(g, 1.25, top, stale, 'top', False).top(), 48)

    def test_usable_area_on_a_scaled_second_display(self):
        from PySide6.QtCore import QRect
        from dockline.dock import usable_area
        g = QRect(-1920, 719, 1536, 960)                   # 1920x1200 at 125%, left of and lower than main
        whole = (-1920, 719, 0, 1919)
        room = usable_area(g, 1.25, (whole, (-1920, 719, 0, 1859)), QRect(g), 'bottom', False)
        self.assertEqual(room, QRect(-1920, 719, 1536, 912))
        self.assertEqual(usable_area(g, 1.25, (whole, (-1920, 719, 0, 1859)), QRect(g), 'bottom', True).bottom(),
                         g.bottom())
        # 150% and 175% laptops: the bottom always lands on the display's own
        for ratio, size in ((1.5, (1280, 720)), (1.75, (1097, 617))):
            g = QRect(0, 0, *size)
            whole = (0, 0, round(size[0] * ratio), round(size[1] * ratio))
            self.assertEqual(usable_area(g, ratio, (whole, whole), QRect(0, 0, size[0], 600), 'bottom', False).bottom(),
                             g.bottom())

    def test_docked_bar_fills_the_band_with_its_widgets_in_the_middle(self):
        from PySide6.QtCore import QRect
        from dockline import look as L
        from dockline.dock import Dock
        cfg = Config(None)
        cfg['widgets'] = ['start', 'apps', 'clock']
        dock = Dock(cfg, testing=True)
        try:
            dock.docked = lambda: True
            band = QRect(0, 1028, 1920, dock.bar_height)
            target = dock.compact(band)
            self.assertEqual(target, band)
            side = dock.sides_for(target.width())
            dock.set_sides(side)
            dock.setGeometry(target)
            dock.relayout()
            left = min(t.geometry().left() for t in dock.tiles)
            right = max(t.geometry().right() for t in dock.tiles)
            self.assertLessEqual(abs(left - (target.width() - 1 - right)), 2)
            self.assertGreater(side, L.GAP)
            dock.docked = lambda: False                                    # auto-hide again: a pill
            pill = dock.compact(QRect(0, 1016, 1920, dock.bar_height + 2 * L.MARGIN))
            self.assertLess(pill.width(), 1920)
            self.assertEqual(dock.row.contentsMargins().left(), L.GAP)
        finally:
            dock.close()
            dock.deleteLater()


class InkTests(Temp):
    """Every mark on the glass bar follows what is behind it, as its words do (the user,
    2026-11-30: an empty AI ring and the media bars were all but invisible)."""

    def test_greys_follow_the_words_and_colours_stay(self):
        from types import SimpleNamespace
        from PySide6.QtGui import QPainter, QPixmap
        from dockline import look as L
        saved = L.ADAPT, L._words_behind
        L.ADAPT = {QColor('#0a0a0a').rgba(): 'text', QColor(60, 60, 68).rgba(): 'dim'}
        L._words_behind = lambda painter, rect: SimpleNamespace(text=QColor('#f4f4f7'), dim=QColor('#c0c0c8'))
        canvas = QPixmap(10, 10)
        painter = QPainter(canvas)
        try:
            spot = QRectF(0, 0, 10, 10)
            self.assertEqual(L.ink(painter, spot, QColor('#0a0a0a')).name(), '#f4f4f7')          # the text
            track = L.ink(painter, spot, QColor(0, 0, 0, 34))                                    # a ring's track
            self.assertEqual(track.name(), '#f4f4f7')
            self.assertGreaterEqual(track.alphaF(), L.TRACK_READ - 0.01)
            self.assertEqual(L.ink(painter, spot, QColor('#18181b')).name(), '#f4f4f7')          # the Start logo
            self.assertEqual(L.ink(painter, spot, QColor('#e08a1e')).name(), '#e08a1e')          # amber: kept
            L.ADAPT = {}
            self.assertEqual(L.ink(painter, spot, QColor('#0a0a0a')).name(), '#0a0a0a')          # solid looks
        finally:
            painter.end()
            L.ADAPT, L._words_behind = saved


class CardLookTests(Temp):
    """A card opened from the Glass bar takes the glass that suits what is behind it, and is built
    in that look throughout (the user, 2026-11-30: white pages beside a dark bar)."""

    def test_a_click_builds_its_card_in_the_card_look(self):
        from dockline import look as L
        from dockline.dock import Dock
        cfg = Config(None)
        cfg['widgets'] = ['start', 'clock']
        dock = Dock(cfg, testing=True)
        try:
            tile = dock.tiles[-1]
            seen = []
            tile.click = lambda pos: seen.append(tile.look)
            dock.card_look = lambda t: L.LOOKS['glass']
            tile.click_now(None)
            self.assertIs(seen[0], L.LOOKS['glass'])
            self.assertIs(tile.look, dock.look, 'the bar itself keeps its own look')
            dark = dock.panel_fill(L.LOOKS['glass'])
            light = dock.panel_fill(L.LOOKS['glass_light'])
            self.assertEqual((dark.red(), light.red()), (0, 255), 'black tint on the dark glass, white on the light')
        finally:
            dock.close()
            dock.deleteLater()


class MediaAndAppLinksTests(Temp):
    """The media card's title opens the player, the AI Limits card's names their apps, and the media
    card's glass rim is thin (the user, 2026-11-30)."""

    def dock_with(self, widgets):
        from dockline.dock import Dock
        cfg = Config(None)
        cfg['widgets'] = widgets
        dock = Dock(cfg, testing=True)
        self.addCleanup(dock.deleteLater)
        self.addCleanup(dock.close)
        return dock

    def test_the_window_playing_is_found_by_app_and_by_what_plays(self):
        from dockline.win import Window, pick_media_window
        spotify = Window(1, 'Spotify Premium', 10, r'C:\Users\x\AppData\Roaming\Spotify\Spotify.exe')
        edge_a = Window(2, 'Inbox - Outlook - Microsoft Edge', 11, r'C:\Program Files\Edge\msedge.exe')
        edge_b = Window(3, 'Lofi beats - YouTube - Microsoft Edge', 11, r'C:\Program Files\Edge\msedge.exe')
        store = Window(4, 'Media Player', 12, r'C:\Program Files\WindowsApps\Microsoft.ZuneMusic\Music.exe')
        windows = [edge_a, spotify, edge_b, store]
        ids = {4: 'Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic'}
        id_of = lambda w: ids.get(w.hwnd, '')
        self.assertEqual(pick_media_window('Spotify.exe', 'Some song', windows, id_of), 1)
        self.assertEqual(pick_media_window('MSEdge', 'Lofi beats', windows, id_of), 3, 'the tab that plays')
        self.assertEqual(pick_media_window('Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic', 'x',
                                           windows, id_of), 4)
        self.assertEqual(pick_media_window('Chrome', 'Nothing', windows, id_of), 0)

    def test_the_start_menus_shortcut_is_found_by_name(self):
        from dockline.win import start_menu_shortcut
        folder = self.folder / 'Programs' / 'Anthropic'
        folder.mkdir(parents=True)
        (folder / 'Claude.lnk').write_bytes(b'')
        self.assertTrue(start_menu_shortcut('claude', [str(self.folder / 'Programs')]).endswith('Claude.lnk'))
        self.assertEqual(start_menu_shortcut('Antigravity', [str(self.folder / 'Programs')]), '')

    def test_the_media_cards_title_is_serif_and_opens_the_player(self):
        from PySide6.QtCore import QPointF
        from dockline import look as L, widgets
        dock = self.dock_with(['start', 'media'])
        tile = next(t for t in dock.tiles if isinstance(t, widgets.MediaTile))
        tile.click(QPointF(0, 0))
        margins = tile.card.layout().contentsMargins()
        self.assertEqual(margins.left(), widgets.MEDIA_PAD)
        self.assertLess(widgets.MEDIA_PAD, 16, 'a thinner rim than the other cards')
        tile.card.refit()
        tile.card.layout().activate()
        content = tile.card.content.geometry()
        self.assertEqual(content.left(), widgets.MEDIA_PAD)
        self.assertEqual(tile.card.width() - content.right() - 1, widgets.MEDIA_PAD,
                         'the same rim on the right as on the left, not the other cards\' 16 px')
        page = tile.carousel.pages[0]
        page.resize(328, widgets._MediaPage.HEIGHT)
        words = page.title_words()
        self.assertTrue(words.contains(words.center()))
        self.assertLess(words.width(), page.width() - 28, 'only the words take the click, not the whole line')
        tile.carousel.bring_up(page.session)
        self.assertEqual(tile.carousel.brought, 'sample.music')
        self.assertTrue(L.serif_family())

    def test_an_ai_name_opens_its_app(self):
        from dockline import widgets
        dock = self.dock_with(['start', 'ai_limits'])
        tile = next(t for t in dock.tiles if isinstance(t, widgets.AILimitsTile))
        tile.open_provider('gemini')
        self.assertEqual(tile.opened, 'gemini')
        from dockline import win
        self.assertEqual(win.AI_APPS['gemini'][1], 'Antigravity')

    def test_the_antigravity_cli_runs_rarely_hidden_and_without_its_updater(self):
        """agy's background updater opened Windows Terminal for a moment, taking the focus from a game
        once an hour (2026-12-01)."""
        from dockline import ai
        runs = []

        class Done:
            returncode, _handle = 1, 0

            def __init__(self, args, **kwargs):
                runs.append(kwargs)

            def communicate(self, timeout=None):
                return b'', b''

        old = ai.shutil.which, ai.subprocess.Popen, ai._full_screen_anywhere, ai._held_in
        ai.shutil.which = lambda name: 'agy.exe'
        ai.subprocess.Popen = Done
        ai._held_in = lambda job, proc: True
        ai._agy_renewal['at'] = -1e9
        try:
            ai._full_screen_anywhere = lambda: True
            ai._refresh_antigravity_cli_token()
            self.assertEqual(runs, [], 'never over a game')
            ai._full_screen_anywhere = lambda: False
            ai._refresh_antigravity_cli_token()
            ai._refresh_antigravity_cli_token()
        finally:
            ai.shutil.which, ai.subprocess.Popen, ai._full_screen_anywhere, ai._held_in = old
            ai._agy_renewal['at'] = -1e9
        self.assertEqual(len(runs), 1, 'once, not on every look')
        self.assertEqual(runs[0]['creationflags'], ai.CREATE_NO_WINDOW | ai.CREATE_SUSPENDED, 'paused until in its job')
        self.assertEqual(runs[0]['env']['AGY_CLI_DISABLE_AUTO_UPDATE'], '1')
        # for real: a process in the job can't start one of its own
        import ctypes, sys
        job = ai._closing_job()
        self.assertTrue(job)
        python = getattr(sys, '_base_executable', sys.executable)   # a venv's python.exe is a launcher
        child = ai.subprocess.Popen([python, '-c', 'import subprocess,sys\n'
                                     'try:\n subprocess.run([sys.executable,"-c","0"],creationflags=0x08000000)\n'
                                     ' print("started")\nexcept OSError:\n print("refused")'],
                                    stdout=ai.subprocess.PIPE, creationflags=ai.CREATE_NO_WINDOW | ai.CREATE_SUSPENDED)
        try:
            self.assertTrue(ai._held_in(job, child))
            out, _ = child.communicate(timeout=20)
        finally:
            ctypes.windll.kernel32.CloseHandle(job)
        self.assertIn(b'refused', out)


    def test_each_display_is_asked_for_its_own_front_window(self):
        from dockline import win
        for device in [None, *win.monitors()]:
            hwnd, info = win.front_on_display(os.getpid(), device)
            self.assertIsInstance(win.full_screen_in_front(os.getpid(), device), bool)
            if hwnd:
                self.assertIsNotNone(info, 'a front window comes with its display')

    def test_desktop_in_focus_on_another_display_keeps_full_screen_hidden(self):
        """A click on the other display's desktop: the desktop spans every display and Windows puts it
        on the biggest, so it became the game's display's front window and the bar came up over the
        game (2026-12-02). Every display is tried: a full-screen window there, the desktop in focus."""
        import subprocess
        from unittest import mock
        desktop = win.user32.FindWindowW('Progman', None)
        self.assertTrue(desktop, 'the desktop window')
        cover = ('import ctypes,sys,time\n'
                 'from ctypes import wintypes\n'
                 'u=ctypes.windll.user32\n'
                 'u.CreateWindowExW.restype=wintypes.HWND\n'
                 'u.CreateWindowExW.argtypes=[wintypes.DWORD,wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.DWORD,'
                 'ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,wintypes.HWND,wintypes.HMENU,wintypes.HINSTANCE,wintypes.LPVOID]\n'
                 'l,t,r,b=map(int,sys.argv[1:5])\n'
                 'h=u.CreateWindowExW(8,"STATIC","cover",0x90000000,l,t,r-l,b-t,None,None,None,None)\n'
                 'print(h,flush=True)\n'
                 'time.sleep(30)\n')
        for device, (whole, _work) in win.monitors().items():
            with self.subTest(device=device):
                child = subprocess.Popen([sys.executable, '-c', cover, *map(str, whole)], stdout=subprocess.PIPE,
                                         creationflags=0x08000000)
                try:
                    hwnd = int(child.stdout.readline())
                    self.assertTrue(hwnd)
                    with mock.patch.object(win.user32, 'GetForegroundWindow', lambda: desktop):
                        front, _info = win.front_on_display(os.getpid(), device)
                        self.assertEqual(front, hwnd, 'the full-screen window is in front, not the desktop')
                        self.assertTrue(win.full_screen_in_front(os.getpid(), device))
                finally:
                    child.kill()
                    child.wait()
                    child.stdout.close()


class DesktopGlassTests(unittest.TestCase):
    """The docked bar's glass is drawn from the wallpaper as Windows places it, not a shot that can
    go stale (a tan smear of an old wallpaper under the bar, 2026-12-01)."""

    def picture(self):
        from PySide6.QtGui import QImage
        image = QImage(400, 200, QImage.Format_RGB32)       # left half red, right half blue
        image.fill(QColor('red'))
        for x in range(200, 400):
            for y in range(200):
                image.setPixelColor(x, y, QColor('blue'))
        return image

    def test_fill_on_each_monitor(self):
        """Fill: each screen gets the picture over all of it, centred - the second (125%) screen too."""
        from PySide6.QtCore import QRect
        from dockline import suitetheme as theme
        monitors = [QRect(0, 0, 1920, 1080), QRect(-1920, 719, 1920, 1200)]
        ground = QColor('black')
        for monitor in monitors:
            band = QRect(monitor.x(), monitor.bottom() - 47, monitor.width(), 48)
            part = theme._draw_desktop(self.picture(), '10', '0', ground, monitors, band)
            self.assertEqual(part.size(), band.size())
            self.assertEqual(part.pixelColor(5, 20).name(), '#ff0000')
            self.assertEqual(part.pixelColor(band.width() - 5, 20).name(), '#0000ff')

    def test_fit_leaves_the_ground(self):
        from PySide6.QtCore import QRect
        from dockline import suitetheme as theme
        monitors = [QRect(0, 0, 1000, 1000)]
        part = theme._draw_desktop(self.picture(), '6', '0', QColor('lime'), monitors, QRect(0, 950, 1000, 50))
        self.assertEqual(part.pixelColor(500, 20).name(), '#00ff00')     # below the fitted picture

    def test_wallpaper_read_no_bigger_than_the_screens_show_it(self):
        """A big photo is read at the size fill needs on the largest screen, not all its pixels; a
        centred or tiled one at its own size. The whole picture is not kept past drawing."""
        import os
        import tempfile
        from PySide6.QtCore import QRect, QSize
        from PySide6.QtGui import QImage, QImageReader
        from dockline import suitetheme as theme
        path = os.path.join(tempfile.mkdtemp(), 'wall.png')
        QImage(6000, 3000, QImage.Format_RGB32).save(path)
        monitors = [QRect(0, 0, 2560, 1440), QRect(-1920, 719, 1920, 1200)]
        reader = QImageReader(path)
        theme._read_small(reader, '10', '0', monitors)
        self.assertEqual(reader.read().size(), QSize(2880, 1440))      # fills 2560 x 1440 with no gap
        for style, tiled in (('0', '0'), ('10', '1')):
            reader = QImageReader(path)
            theme._read_small(reader, style, tiled, monitors)
            self.assertEqual(reader.read().size(), QSize(6000, 3000))
        theme._desk_picture = (('x', 1), QImage(10, 10, QImage.Format_RGB32))
        theme._forget_desk_picture()
        self.assertIsNone(theme._desk_picture[1])

    def test_kept_clear_glass_takes_the_desktop(self):
        """Kept clear, what is under the bar comes from the desktop, not the last shot (which held an
        old wallpaper)."""
        from PySide6.QtCore import QRect, QPoint
        from PySide6.QtGui import QImage
        from dockline import suitetheme as theme
        got = QRect(0, 900, 800, 100)
        shot = QImage(800, 100, QImage.Format_RGB32)
        shot.fill(QColor('white'))
        stale = QImage(800, 100, QImage.Format_RGB32)
        stale.fill(QColor('#c8a060'))                                    # the old tan wallpaper
        desktop = QImage(800, 100, QImage.Format_RGB32)
        desktop.fill(QColor('#102030'))
        covered = QRect(100, 940, 600, 60)
        clean = theme._clean(shot, got, got, (), covered, stale, QPoint(0, 900), True, desktop)
        self.assertEqual(clean.pixelColor(400, 70).name(), '#102030')
        self.assertEqual(clean.pixelColor(10, 10).name(), '#ffffff')     # outside it: the shot
        clean = theme._clean(shot.copy(), got, got, (), covered, stale, QPoint(0, 900), True)
        self.assertEqual(clean.pixelColor(400, 70).name(), '#c8a060')    # no desktop known: as before


class BadgeTests(unittest.TestCase):
    """App badges (ITaskbarList3::SetOverlayIcon), as Discord lays its unread count over its button."""

    NOTEPAD = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'notepad.exe')

    def window(self) -> int:
        """A real top-level window (a Qt one is no real window off screen)."""
        from dockline import badges
        hwnd = int(badges.user32.CreateWindowExW(0x80, 'STATIC', 'Dockline badge test', 0x80000000,
                                                 0, 0, 10, 10, None, None, None, None) or 0)
        self.assertTrue(hwnd)
        return hwnd

    def gone(self, hwnd: int) -> None:
        from dockline import badges
        badges.user32.DestroyWindow(hwnd)

    def icon(self, size=16):
        handle = win.file_icon(self.NOTEPAD, 0, size)
        if not handle:
            raise unittest.SkipTest('no icon to use as a badge')
        return handle

    def test_badge_kept_then_taken_off(self):
        from dockline import badges
        hub = badges.Badges()
        hwnd = self.window()
        seen = []
        hub.changed.connect(lambda: seen.append(1))
        icon = self.icon()
        try:
            hub.set_badge(hwnd, icon)
        finally:
            win.destroy_icon(icon)                       # copied: the app may free its icon at once
        found = hub.badge([12345, hwnd])
        self.assertIsNotNone(found)
        self.assertFalse(found.isNull())
        hub.set_badge(hwnd, 0)
        self.assertIsNone(hub.badge([hwnd]))
        self.assertEqual(len(seen), 2)
        hub.set_badge(hwnd, 0)                           # nothing to take off: no repaint
        self.assertEqual(len(seen), 2)
        self.gone(hwnd)

    def test_closed_windows_lose_their_badges(self):
        from dockline import badges
        hub = badges.Badges()
        hwnd = self.window()
        icon = self.icon()
        hub.set_badge(hwnd, icon)
        win.destroy_icon(icon)
        self.assertIsNotNone(hub.badge([hwnd]))
        self.gone(hwnd)
        hub.prune()
        self.assertEqual(hub.badges, {})

    def test_badge_sits_over_the_icons_lower_right(self):
        from PySide6.QtGui import QImage, QPainter, QPixmap
        from dockline.dock import Dock
        cfg = Config(None)
        cfg['widgets'] = ['apps']
        real = win.app_windows
        win.app_windows = lambda pid: []
        try:
            dock = Dock(cfg, testing=True)
        finally:
            win.app_windows = real
        strip = next(t for t in dock.tiles if t.ID == 'apps')
        red = QPixmap(16, 16)
        red.fill(QColor('#ff0000'))
        image = QImage(100, 100, QImage.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        strip.paint_badge(painter, red, QRectF(20, 20, 50, 50))
        painter.end()
        self.assertEqual(image.pixelColor(65, 65).name(), '#ff0000')      # over the icon's corner
        self.assertEqual(image.pixelColor(30, 30).alpha(), 0)             # the icon's middle left clear
        self.assertEqual(image.pixelColor(74, 74).name(), '#ff0000')      # a little past it, as a badge
        dock.stop()

    def test_store_badges_read_from_windows_notification_store(self):
        """Packaged apps' badges (WhatsApp, Phone Link) as Windows keeps them: a count, a glyph, none."""
        import sqlite3
        import tempfile
        import time as _time
        from dockline import badges
        folder = tempfile.mkdtemp(prefix='dockline-badges-')
        path = os.path.join(folder, 'wpndatabase.db')
        db = sqlite3.connect(path)
        db.execute('CREATE TABLE NotificationHandler (RecordId INTEGER, PrimaryId TEXT)')
        db.execute('CREATE TABLE Notification (Id INTEGER, HandlerId INTEGER, Type TEXT, Payload BLOB, ExpiryTime INTEGER)')
        later = int((_time.time() + 11644473600 + 3600) * 10_000_000)
        gone = int((_time.time() + 11644473600 - 3600) * 10_000_000)
        rows = [(1, 'Microsoft.YourPhone_8wekyb3d8bbwe!App', 'badge', b'<badge value="9"/>', later),
                (2, '5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App', 'badge', b'<badge value="newMessage"/>', 0),
                (3, 'Old.App!App', 'badge', b'<badge value="3"/>', gone),
                (4, 'Cleared.App!App', 'badge', b'<badge value="none"/>', 0),
                (5, 'Toast.App!App', 'toast', b'<toast/>', 0)]
        for record, app, kind, payload, expiry in rows:
            db.execute('INSERT INTO NotificationHandler VALUES (?, ?)', (record, app))
            db.execute('INSERT INTO Notification VALUES (?, ?, ?, ?, ?)', (record, record, kind, payload, expiry))
        db.commit()
        db.close()
        found = badges.store_badges(path)
        self.assertEqual(found, {'microsoft.yourphone_8wekyb3d8bbwe!app': '9',
                                 '5319275a.whatsappdesktop_cv1g1gvanyjgm!app': 'newMessage'})
        hub = badges.Badges()
        hub.store = found
        self.assertEqual(hub.store_badge(['', 'Microsoft.YourPhone_8wekyb3d8bbwe!App']), '9')
        self.assertEqual(hub.store_badge(['Other!App']), '')
        hub.store['microsoft.gamingapp_8wekyb3d8bbwe!microsoft.xbox.appl'] = '4'     # as on the test PC
        self.assertEqual(hub.store_badge(['Microsoft.GamingApp_8wekyb3d8bbwe!Microsoft.Xbox.App']), '4')
        self.assertIsNone(badges.store_badges(os.path.join(folder, 'missing.db')))
        shutil.rmtree(folder, ignore_errors=True)

    def test_store_badge_drawn_as_a_count_or_a_dot(self):
        from PySide6.QtGui import QImage, QPainter
        from dockline.dock import Dock
        cfg = Config(None)
        cfg['widgets'] = ['apps']
        real = win.app_windows
        win.app_windows = lambda pid: []
        try:
            dock = Dock(cfg, testing=True)
        finally:
            win.app_windows = real
        strip = next(t for t in dock.tiles if t.ID == 'apps')
        for value in ('9', '123', 'away'):
            image = QImage(100, 100, QImage.Format_ARGB32_Premultiplied)
            image.fill(0)
            painter = QPainter(image)
            strip.paint_count(painter, value, QRectF(20, 20, 50, 50))
            painter.end()
            self.assertEqual(image.pixelColor(30, 30).alpha(), 0, value)          # the icon's middle clear
            corner = image.pixelColor(68, 68)
            self.assertGreater(corner.alpha(), 200, value)                        # over its lower right
        group = win.Group('', app_id='Microsoft.YourPhone_8wekyb3d8bbwe!App')
        self.assertIn('Microsoft.YourPhone_8wekyb3d8bbwe!App', strip.badge_ids(group))
        dock.stop()

    def test_an_apps_real_call_reaches_the_dock_and_the_taskbar_keeps_it(self):
        """Through Windows itself: ITaskbarList3::SetOverlayIcon on a window comes to the dock's hidden
        window, which keeps the badge and hands the call on; stopping gives the property back."""
        import ctypes
        from ctypes import wintypes
        from dockline import badges
        tray = badges._tray()
        if not tray:
            self.skipTest('no Windows taskbar')
        user32 = badges.user32
        before = int(user32.GetPropW(tray, badges.PROP) or 0)
        hub = badges.Badges()
        hub.start()
        try:
            self.assertTrue(hub.hooked)
            self.assertEqual(int(user32.GetPropW(tray, badges.PROP) or 0), hub.own())
            self.assertTrue(hub.taskbar and hub.taskbar != hub.own())
            hwnd = self.window()

            ole32 = ctypes.OleDLL('ole32')
            ole32.CoInitialize(None)

            class GUID(ctypes.Structure):
                _fields_ = [('a', ctypes.c_uint32), ('b', ctypes.c_uint16), ('c', ctypes.c_uint16),
                            ('d', ctypes.c_ubyte * 8)]

            def guid(text):
                found = GUID()
                ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(found))
                return found

            clsid = guid('{56FDF344-FD6D-11d0-958A-006097C9A090}')
            iid = guid('{ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf}')
            taskbar = ctypes.c_void_p()
            ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(taskbar))
            table = ctypes.cast(ctypes.cast(taskbar, ctypes.POINTER(ctypes.c_void_p))[0],
                                ctypes.POINTER(ctypes.c_void_p))

            def call(index, *types):
                return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[index])

            call(3)(taskbar)                                                      # HrInit
            overlay = call(18, wintypes.HWND, wintypes.HANDLE, wintypes.LPCWSTR)  # SetOverlayIcon
            icon = self.icon()
            try:
                overlay(taskbar, hwnd, icon, '3 unread messages')
            finally:
                win.destroy_icon(icon)
            APP.processEvents()
            self.assertIsNotNone(hub.badge([hwnd]), 'the badge never reached the dock')
            overlay(taskbar, hwnd, None, None)
            APP.processEvents()
            self.assertIsNone(hub.badge([hwnd]))
            call(2)(taskbar)                                                      # Release
            self.gone(hwnd)
        finally:
            hub.close()
        self.assertEqual(int(user32.GetPropW(tray, badges.PROP) or 0), before or badges.taskbars_own(tray))

    def test_watcher_gives_the_property_back_after_a_crash(self):
        from dockline import badges
        tray = badges._tray()
        if not tray:
            self.skipTest('no Windows taskbar')
        user32 = badges.user32
        before = int(user32.GetPropW(tray, badges.PROP) or 0)
        gone = self.window()
        try:
            user32.SetPropW(tray, badges.PROP, gone)
            self.gone(gone)                                                        # the dock crashed
            badges.give_back()
            self.assertEqual(int(user32.GetPropW(tray, badges.PROP) or 0), badges.taskbars_own(tray))
        finally:
            user32.SetPropW(tray, badges.PROP, before or badges.taskbars_own(tray))


class LessWorkTests(Temp):
    """The bar's regular work done once, not over again, with nothing to be seen of it (2026-12-27)."""

    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, win, 'app_windows', win.app_windows)
        self.addCleanup(setattr, win, 'window_strings', win.window_strings)
        win.window_strings = lambda hwnd, keys: [''] * len(keys)       # no real windows are asked

    def strip(self, titles=('One', 'Two', 'Three')):
        self.open = {101 + i: title for i, title in enumerate(titles)}
        self.looks = 0

        def look(pid):
            self.looks += 1
            return [win.Window(hwnd, title, hwnd, rf'C:\a\{hwnd}.exe') for hwnd, title in self.open.items() if title]
        win.app_windows = look
        from dockline.dock import Dock
        cfg = Config(None)
        cfg['widgets'] = ['apps']
        dock = Dock(cfg, testing=True)
        strip = next(tile for tile in dock.tiles if tile.ID == 'apps')
        strip.refresh()
        self.looks = 0
        return dock, strip

    def titles(self, strip):
        return [window.title for group in strip.groups for window in group.windows]

    def test_a_title_alone_is_read_alone(self):
        from unittest import mock
        dock, strip = self.strip()
        with mock.patch.object(win, 'foreground', lambda: strip.front), \
                mock.patch.object(win, 'window_title', lambda hwnd: self.open.get(hwnd, '')):
            kept = strip.groups[1].windows[0]
            self.open[102] = 'Two, further on'
            dock.shell_notice(win.HSHELL_REDRAW, 102)
            strip.soon.timeout.emit()
            self.assertEqual((self.titles(strip), self.looks), (['One', 'Two, further on', 'Three'], 0))
            self.assertEqual(kept.title, 'Two')                    # open previews keep the title they came with
            self.open[102] = ''                                    # its title gone: it leaves the strip
            dock.shell_notice(win.HSHELL_REDRAW, 102)
            strip.soon.timeout.emit()
            self.assertEqual((self.titles(strip), self.looks), (['One', 'Three'], 1))
            self.open[104] = 'New'                                 # one the strip has not, and one that opens
            dock.shell_notice(win.HSHELL_REDRAW, 104)
            strip.soon.timeout.emit()
            self.open[101], self.open[105] = 'One more', 'Newer'
            dock.shell_notice(win.HSHELL_WINDOWCREATED, 105)
            dock.shell_notice(win.HSHELL_REDRAW, 101)
            strip.soon.timeout.emit()
            self.assertEqual((self.titles(strip), self.looks), (['One more', 'Three', 'New', 'Newer'], 3))

    def test_one_app_moving_paints_its_tile_alone(self):
        from unittest import mock
        dock, strip = self.strip()
        dock.fit()
        dock.show()
        APP.processEvents()
        painted = []
        entry = strip.paint_entry
        with mock.patch.object(strip, 'paint_entry', lambda p, e, r, lifted=False: (painted.append(e.key), entry(p, e, r))):
            strip.launch(strip.keys[1])
            strip.animator.stop()
            strip.repaint()
            strip.hops.clear()
            painted.clear()
            strip.update_apps({strip.keys[1]})
            strip.repaint(strip.rects()[1].toAlignedRect())
            self.assertEqual(set(painted), {strip.keys[1]})
            painted.clear()
            strip.repaint()
            self.assertEqual(painted, strip.keys)

    def test_fonts_kept_are_not_shared(self):
        from dockline import look
        first = look.font(13, 600)
        first.setPixelSize(40)
        first.setItalic(True)
        again = look.font(13, 600)
        self.assertEqual((again.pixelSize(), again.italic(), int(again.weight())), (13, False, 600))


if __name__ == '__main__':
    unittest.main()
