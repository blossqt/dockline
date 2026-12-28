"""Colours, fonts, the icon and small drawing helpers shared by the dock, its cards and windows."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QIcon, QPainter,
                           QPainterPath, QPen, QPixmap)

from . import suitetheme

# Neutral colours (the person's wish): white on dark and near-black on light for what is chosen,
# rings and bars. The suite's pink stays in the app's icon only.
ICON_PINK = '#ffd1dc'
ICON_ROSE = '#c2255c'
LIGHT_INK = '#f4f4f5'
DARK_INK = '#18181b'
ICON_CORNER = 42 / 192

SIZES = {'S': 44, 'M': 52, 'L': 60}     # dock height in CSS-like pixels
MARGIN = 6                              # space between the dock and the screen's edges
GAP = 6                                 # space between tiles and inside the bar
TEXT = {'S': (13, 12), 'M': (15, 12), 'L': (17, 13)}   # main and small text, pixels


@dataclass(frozen=True)
class Look:
    name: str
    label: str
    dark: bool
    glass: bool
    bar: tuple
    edge: tuple
    tile: tuple
    hover: tuple
    text: str
    sub: tuple
    accent: str
    track: tuple
    panel: tuple

    def c(self, value) -> QColor:
        return QColor(value) if isinstance(value, str) else QColor(*value)


LOOKS = {
    'black': Look('black', 'Black', True, False, (10, 10, 10, 242), (255, 255, 255, 26), (255, 255, 255, 14),
                  (255, 255, 255, 34), '#fafafa', (255, 255, 255, 140), LIGHT_INK, (255, 255, 255, 40),
                  (24, 24, 27, 250)),
    'white': Look('white', 'White', False, False, (250, 250, 250, 242), (0, 0, 0, 26), (0, 0, 0, 10),
                  (0, 0, 0, 24), '#0a0a0a', (99, 99, 107, 255), DARK_INK, (0, 0, 0, 30), (250, 250, 250, 252)),
    'glass': Look('glass', 'Glass', True, True, (24, 24, 30, 70), (255, 255, 255, 40), (255, 255, 255, 0),
                  (255, 255, 255, 30), '#ffffff', (255, 255, 255, 160), LIGHT_INK, (255, 255, 255, 50),
                  (28, 28, 34, 246)),
    # the glass in light mode (Windows' or Hanami's): dark text on pale glass
    'glass_light': Look('glass_light', 'Glass', False, True, (255, 255, 255, 90), (0, 0, 0, 30), (0, 0, 0, 0),
                        (0, 0, 0, 20), '#0a0a0a', (60, 60, 68, 255), DARK_INK, (0, 0, 0, 34), (250, 250, 252, 246)),
    'midnight': Look('midnight', 'Midnight', True, False, (11, 26, 51, 242), (255, 255, 255, 28),
                     (255, 255, 255, 16), (255, 255, 255, 36), '#ffffff', (255, 255, 255, 140), LIGHT_INK,
                     (255, 255, 255, 44), (16, 33, 62, 250)),
}

STYLES = ['black', 'white', 'glass', 'midnight']    # the choices in Settings

_icon_family = None


def icon_family() -> str:
    """Windows 11's icon font, or Windows 10's, which has the same code points for these."""
    global _icon_family
    if _icon_family is None:
        families = set(QFontDatabase.families())
        _icon_family = 'Segoe Fluent Icons' if 'Segoe Fluent Icons' in families else 'Segoe MDL2 Assets'
    return _icon_family


_fonts: dict = {}              # each font made once: a copy keeps the font Windows found for it


def font(pixels: float, weight: int = 400) -> QFont:
    key = max(1, round(pixels)), int(weight)
    kept = _fonts.get(key)
    if kept is None:
        kept = QFont('Segoe UI Variable Text')
        kept.setPixelSize(key[0])
        kept.setWeight(QFont.Weight(weight))
        try:
            kept.setFeature(QFont.Tag.fromString('tnum'), 1)      # figures of one width
        except (AttributeError, TypeError):
            pass
        _fonts[key] = kept
    return QFont(kept)


_metrics: dict = {}


def metrics(pixels: float, weight: int = 400) -> QFontMetricsF:
    """font()'s measures, for figures measured on every frame they roll (motion.Roll)."""
    key = max(1, round(pixels)), int(weight)
    kept = _metrics.get(key)
    if kept is None:
        kept = _metrics[key] = QFontMetricsF(font(pixels, weight))
    return kept


_glyph_fonts: dict = {}


def glyph_font(pixels: float) -> QFont:
    size = max(1, round(pixels))
    kept = _glyph_fonts.get(size)
    if kept is None:
        kept = _glyph_fonts[size] = QFont(icon_family())
        kept.setPixelSize(size)
    return kept


def rgba(value) -> str:
    color = QColor(value) if isinstance(value, (str, QColor)) else QColor(*value)
    return f'rgba({color.red()},{color.green()},{color.blue()},{color.alpha()})'


# Fluent icon code points
G = {
    'search': '', 'bin': '', 'volume': '', 'mute': '', 'mic': '',
    'prev': '', 'next': '', 'play': '', 'pause': '', 'stopwatch': '',
    'timer': '', 'note': '', 'camera': '', 'drive': '', 'sun': '',
    'moon': '', 'cloud': '', 'desktop': '', 'bell': '', 'settings': '',
    'down': '', 'up': '', 'left': '', 'right': '', 'toggles': '',
    'rain': '', 'snow': '', 'storm': '', 'focus': '', 'calendar': '',
}
G['keyboard'] = '\ue765'         # Fluent's KeyboardClassic
G['chevron_up'] = ''           # the tray's "show hidden icons"
G['refresh'] = '\ue72c'         # refresh AI limits


PICKED, ON_PICKED = '#ffd1dc', '#a61e4d'    # the suite's blossom pink (suitetheme.ACCENT), for what is chosen
                                            # in Settings and the dock's cards, rather than solid black


def chip(look) -> QColor:
    """What is chosen or highlighted: white on a dark look, near-black on a light one."""
    return QColor(LIGHT_INK if look.dark else DARK_INK)


def on_chip(look) -> QColor:
    return QColor('#111114' if look.dark else '#fafafa')


# Over clear glass, the bar's text and icons get a soft halo of the opposite tone, so they read over
# any wallpaper or window behind, until words_at knows what is behind them. Set by the dock for the
# Glass style (None: no halo). Only ever on the bar's own tiles (PAINTING set): a card, a menu or the
# window previews has its own ground, and the shadow under its words only blurred them (the user,
# 2026-12-01: "the shadow on the text makes it look blurry", on the AI Limits card).
HALO: QColor | None = None


def _halo_color() -> QColor | None:
    return HALO if PAINTING is not None else None


def _halo(painter: QPainter, rect: QRectF, flags, value: str) -> None:
    halo = _halo_color()
    if halo is None:
        return
    pen = painter.pen()
    painter.setPen(halo)
    painter.drawText(rect.translated(0, 1), flags, value)
    painter.setPen(pen)


# On the Glass style's bar, words take a colour that reads over what is behind that very spot
# (suitetheme.words), as Keytap's pop-up's do, and the glass keeps its own tint: the look's text
# colour becomes light or dark words, its dim colour (the weather's "Drizzle", the date) a dim line
# that still reads, with a thin outline only where a line sits over light and dark at once. Set by
# the dock: {the look's text colour: 'text', its dim colour: 'dim'}; empty for the solid looks.
ADAPT: dict = {}
# The bar's tile being painted (set by Tile.paintEvent): the widget words_at reads behind. Not
# painter.device(): for a widget, PySide wrapped the QPaintDevice it returns as a second wrapper of
# the same widget, and letting it go broke the real one - the next Python paintEvent crashed Dockline
# (every AI card opened on the Glass bar in 0.5.45, 2026-11-30).
PAINTING = None


def words_at(painter: QPainter, rect: QRectF, color: QColor):
    """The colour words in color take at rect, and suitetheme.Words for their outline - or color as
    it is, and None, off the glass bar (a card, a menu, a solid look) or for any other colour (a chip's,
    the accent)."""
    role = ADAPT.get(QColor(color).rgba()) if ADAPT else None
    if role is None:
        return color, None
    return _shade(painter, rect, color, role)


# What is under PAINTING (ground), looked up once as Tile.paintEvent begins rather than for each of the
# tile's words and marks (every app has two); None: looked up as it is asked for.
GROUND: tuple | None = None
_WORDS_KEPT = 600              # places whose words are kept, for the glass as it is


def ground(device) -> tuple:
    """The bar's window, the tile's place on it and the words found so far for its glass as it is
    (its picture, its tint, light or dark: any of them changed, they are found again)."""
    window = device.window()
    if not window.property(suitetheme._OWN_WORDS) or getattr(window, '_suite_shot', None) is None:
        return None, 0, 0, None
    corner = device.mapTo(window, QPoint(0, 0))
    lens = suitetheme._lens_for(window) if suitetheme._screen_glass(window) else None
    if lens is None:
        return window, corner.x(), corner.y(), {}
    glass = lens.cacheKey(), suitetheme._frost_fill(window).rgba(), suitetheme.is_dark()
    kept = getattr(window, '_words_kept', None)
    if kept is None or kept[0] != glass or len(kept[1]) > _WORDS_KEPT:
        kept = window._words_kept = (glass, {})
    return window, corner.x(), corner.y(), kept[1]


def _words_behind(painter: QPainter, rect: QRectF):
    """suitetheme.Words for rect of the bar's tile being painted - None off the glass bar."""
    if PAINTING is None:
        return None
    window, x, y, kept = GROUND or ground(PAINTING)
    if window is None:
        return None
    seen = painter.transform().mapRect(QRectF(rect))
    seen.translate(x, y)
    place = seen.getRect()
    words = kept.get(place)
    if words is None:
        words = kept[place] = suitetheme.words(window, seen)
    return words


TRACK_READ = 0.24     # how strong an empty ring's or bar's track shows on the glass bar, at the least


def _shade(painter: QPainter, rect: QRectF, color: QColor, role: str):
    words = _words_behind(painter, rect)
    if words is None:
        return color, None
    base = QColor(color)
    if role == 'track':                   # a ring's or bar's empty part, a faint line: the words' tone, faint
        shade = QColor(words.text)
        shade.setAlphaF(max(base.alphaF(), TRACK_READ))
        return shade, words
    shade = QColor(words.dim if role == 'dim' else words.text)
    shade.setAlphaF(base.alphaF() if role == 'text' else 1.0)
    return shade, words


def ink(painter: QPainter, rect: QRectF, color: QColor) -> QColor:
    """The colour a widget's marks in color - an icon, the equaliser's bars, a ring and its track,
    the Start logo - take at rect on the glass bar, so they read over what is behind as its words do
    (the user, 2026-11-30: "visibility color change should apply to all widgets"). The look's own
    colours and any grey (black or white, faint or not) follow; a colour (a ring's green, amber or
    red, a flashing app's orange) stays. As it is off the glass bar."""
    if not ADAPT:
        return color
    base = QColor(color)
    role = ADAPT.get(base.rgba())
    if role is None:
        if max(base.red(), base.green(), base.blue()) - min(base.red(), base.green(), base.blue()) > 16:
            return color                  # a colour of its own: kept
        role = 'text' if base.alphaF() >= 0.5 else 'track'
    return _shade(painter, rect, base, role)[0]


_OUTLINE = ((-1, 0), (1, 0), (0, -1), (0, 1), (-0.7, -0.7), (0.7, -0.7), (-0.7, 0.7), (0.7, 0.7))


def _outline(painter: QPainter, rect: QRectF, flags, value: str, words) -> None:
    """The halo round words: words' own (only where no one colour reads) on the glass bar, else
    HALO's soft shadow."""
    if words is None:
        _halo(painter, rect, flags, value)
        return
    if words.halo is None:
        return
    pen = painter.pen()
    painter.setPen(words.halo)
    for dx, dy in _OUTLINE:
        painter.drawText(rect.translated(dx, dy), flags, value)
    painter.setPen(pen)


DRAWN = {'rain', 'snow', 'storm'}    # weather Windows' icon font has no glyph for: drawn (weather_mark)


def weather_mark(painter: QPainter, rect: QRectF, kind: str, color: QColor, pixels: float) -> None:
    """Rain, snow or a thunderstorm, as the icon font's own line icons are drawn: its cloud, a size
    smaller and raised, over slanted drops, flakes or a bolt, in a stroke of its weight. (Segoe Fluent
    Icons has no glyph for them, and each showed as an empty box.)"""
    centre = rect.center()
    f = glyph_font(pixels * 0.86)
    cloud = QRectF(rect).translated(0, -pixels * 0.17)
    stroke = max(1.0, pixels * 0.075)
    marks = QPainterPath()
    top, foot = centre.y() + pixels * 0.24, centre.y() + pixels * 0.5
    if kind == 'rain':
        for dx in (-0.26, 0.0, 0.26):
            x = centre.x() + dx * pixels
            marks.moveTo(x + pixels * 0.05, top)
            marks.lineTo(x - pixels * 0.05, foot)
    elif kind == 'snow':
        for dx, dy in ((-0.26, 0.0), (0.0, 0.14), (0.26, 0.0)):
            spot = QPointF(centre.x() + dx * pixels, top + pixels * 0.08 + dy * pixels)
            marks.addEllipse(spot, stroke * 0.75, stroke * 0.75)
    else:                                                      # a bolt
        x = centre.x()
        marks.moveTo(x + pixels * 0.06, top - pixels * 0.04)
        marks.lineTo(x - pixels * 0.08, top + pixels * 0.15)
        marks.lineTo(x + pixels * 0.07, top + pixels * 0.15)
        marks.lineTo(x - pixels * 0.06, foot + pixels * 0.02)
    color, words = words_at(painter, rect, color)
    halo = _halo_color() if words is None else words.halo
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setFont(f)
    _outline(painter, cloud, Qt.AlignCenter, G['cloud'], words)
    painter.setPen(color)
    painter.drawText(cloud, Qt.AlignCenter, G['cloud'])
    pen = QPen(color, stroke, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    if halo is not None:
        painter.strokePath(marks, QPen(halo, stroke + 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.strokePath(marks, pen)
    if kind == 'snow':
        painter.fillPath(marks, color)
    painter.restore()


def glyph(painter: QPainter, rect: QRectF, name: str, color: QColor, pixels: float) -> None:
    if name in DRAWN:
        weather_mark(painter, rect, name, color, pixels)
        return
    painter.setFont(glyph_font(pixels))
    color, words = words_at(painter, rect, color)
    _outline(painter, rect, Qt.AlignCenter, G.get(name, name), words)
    painter.setPen(color)
    painter.drawText(rect, Qt.AlignCenter, G.get(name, name))


def _line(painter: QPainter, rect: QRectF, value: str, align) -> tuple:
    """A line of words laid out in rect in the painter's font: the words that fit, where they go
    and the space their letters take, and how much wider rect should be for all of them."""
    metrics = painter.fontMetrics()
    shown = metrics.elidedText(value, Qt.ElideRight, int(rect.width()))
    short = metrics.horizontalAdvance(value) + 1 - int(rect.width()) if shown != value else 0
    # centred in its height by its letters, not its line's box (suitetheme.baseline)
    metrics = QFontMetricsF(painter.font())
    rect, align = suitetheme.line_rect(metrics, QRectF(rect), align, shown)
    return shown, rect, align, metrics.boundingRect(rect, int(align), shown), short


_lines: dict = {}              # the bar's own lines as last laid out: a tile's gauge or bars moving paints
_LINES_KEPT = 300              # the same words in the same place on every frame


def text(painter: QPainter, rect: QRectF, value: str, color: QColor, pixels: float, weight: int = 400,
         align=Qt.AlignCenter, family: str = '') -> None:
    """A line of words; family: another typeface (serif_family(), a title's) than the dock's own."""
    chosen = font(pixels, weight)
    if family:
        chosen.setFamily(family)
    painter.setFont(chosen)
    if PAINTING is None or family:
        shown, rect, align, letters, short = _line(painter, rect, value, align)
    else:
        key = value, rect.getRect(), chosen.pixelSize(), int(weight), int(align)
        line = _lines.get(key)
        if line is None:
            if len(_lines) >= _LINES_KEPT:
                _lines.clear()
            line = _lines[key] = _line(painter, rect, value, align)
        shown, rect, align, letters, short = line
    if short and getattr(PAINTING, '_preview', False):          # a sample on the Widgets page: made wider
        PAINTING._short = max(PAINTING._short, short)
    color, words = words_at(painter, letters, color)            # what is behind its letters
    _outline(painter, rect, align, shown, words)
    painter.setPen(color)
    painter.drawText(rect, align, shown)


def ring(painter: QPainter, rect: QRectF, share: float, color: QColor, track: QColor, width: float) -> None:
    inset = rect.adjusted(width / 2, width / 2, -width / 2, -width / 2)
    track, color = ink(painter, rect, track), ink(painter, rect, color)
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(track, width, Qt.SolidLine, Qt.RoundCap))
    painter.drawEllipse(inset)
    if share > 0.002:
        painter.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(inset, 90 * 16, -round(min(1.0, share) * 360 * 16))


def bar(painter: QPainter, rect: QRectF, share: float, color: QColor, track: QColor) -> None:
    radius = rect.height() / 2
    track, color = ink(painter, rect, track), ink(painter, rect, color)
    painter.setPen(Qt.NoPen)
    painter.setBrush(track)
    painter.drawRoundedRect(rect, radius, radius)
    if share > 0:
        filled = QRectF(rect.x(), rect.y(), max(rect.height(), rect.width() * min(1.0, share)), rect.height())
        painter.setBrush(color)
        painter.drawRoundedRect(filled, radius, radius)


def windows_logo(painter: QPainter, rect: QRectF, color: QColor) -> None:
    side = min(rect.width(), rect.height())
    gap = side * 0.08
    cell = (side - gap) / 2
    left = rect.center().x() - side / 2
    top = rect.center().y() - side / 2
    painter.setPen(Qt.NoPen)
    painter.setBrush(ink(painter, rect, color))
    for row in range(2):
        for column in range(2):
            painter.drawRoundedRect(QRectF(left + column * (cell + gap), top + row * (cell + gap), cell, cell),
                                    side * 0.06, side * 0.06)


def play_pause(painter: QPainter, rect: QRectF, color: QColor) -> None:
    """A combined play and pause mark: the dock cannot tell which state the player is in."""
    side = min(rect.width(), rect.height())
    x = rect.center().x() - side / 2
    y = rect.center().y() - side / 2
    path = QPainterPath()
    path.moveTo(QPointF(x, y + side * 0.1))
    path.lineTo(QPointF(x + side * 0.5, y + side * 0.5))
    path.lineTo(QPointF(x, y + side * 0.9))
    path.closeSubpath()
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawPath(path)
    for offset in (0.62, 0.84):
        painter.drawRoundedRect(QRectF(x + side * offset, y + side * 0.12, side * 0.13, side * 0.76),
                                side * 0.05, side * 0.05)


# ---------------------------------------------------------------- the app's icon

def render_app_icon(size: int) -> QPixmap:
    """The suite's tile: pink, corners at 42/192, a deep-rose mark of a dock holding three tiles."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(size / 64.0, size / 64.0)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(ICON_PINK))
    corner = 64 * ICON_CORNER
    painter.drawRoundedRect(QRectF(0, 0, 64, 64), corner, corner)
    painter.setBrush(QColor(ICON_ROSE))
    if size <= 24:                                   # bolder at small sizes
        painter.drawRoundedRect(QRectF(13, 38, 38, 8), 4, 4)
        for i in range(3):
            painter.drawRoundedRect(QRectF(15 + i * 12, 22, 10, 11), 2.5, 2.5)
    else:
        painter.drawRoundedRect(QRectF(14, 39, 36, 7), 3.5, 3.5)
        for i in range(3):
            painter.drawRoundedRect(QRectF(16 + i * 11.5, 24, 9, 10), 2.5, 2.5)
    painter.end()
    return pixmap


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 256):
        icon.addPixmap(render_app_icon(size))
    return icon


# ---------------------------------------------------------------- style sheets

READ_DARK = 95          # dark styles: under the tint, what is behind is at most this light (white text)
READ_LIGHT = 150        # light styles: at least this light (dark text)
READ_MOST = 0.82        # the tint never quite hides what is behind
TINT_CELL = 12          # px of a pane to a spot of its readable tint


def readable_tint(backdrop, fill: QColor, dark: bool) -> QPixmap | None:
    """The tint for a pane over a frosted backdrop (frosted_behind), spot by spot: as clear as the
    glass is set where what is behind is dark enough (or, in a light style, light enough) to read the
    pane's text over, and as much stronger as it needs to be where it is not - a page of white
    behind a dark card. Each spot also takes its neighbours' need, so text at the edge of a bright
    patch is covered too. Drawn scaled up smoothly, it shades from one to the next."""
    if backdrop is None or backdrop.isNull():
        return None
    from PySide6.QtGui import QImage
    ratio = backdrop.devicePixelRatio() or 1.0
    cols = max(1, round(backdrop.width() / ratio / TINT_CELL))
    rows = max(1, round(backdrop.height() / ratio / TINT_CELL))
    image = backdrop.toImage().scaled(cols, rows, Qt.IgnoreAspectRatio, Qt.SmoothTransformation) \
        .convertToFormat(QImage.Format_RGB32)
    raw, line = image.constBits(), image.bytesPerLine()
    base = fill.alphaF()
    shade = fill.red()                                   # the tint is black or white
    need = []
    for y in range(rows):
        row = []
        for x in range(cols):
            i = y * line + 4 * x
            lum = 0.0722 * raw[i] + 0.7152 * raw[i + 1] + 0.2126 * raw[i + 2]
            if dark:
                wanted = 1 - READ_DARK / lum if lum > READ_DARK else 0.0
            else:
                wanted = (READ_LIGHT - lum) / max(1.0, 255 - lum) if lum < READ_LIGHT else 0.0
            row.append(min(READ_MOST, max(base, wanted)))
        need.append(row)
    tint = QImage(cols, rows, QImage.Format_ARGB32)
    for y in range(rows):
        for x in range(cols):
            near = max(need[j][i] for j in range(max(0, y - 1), min(rows, y + 2))
                       for i in range(max(0, x - 1), min(cols, x + 2)))
            tint.setPixelColor(x, y, QColor(shade, shade, shade, round(near * 255)))
    return QPixmap.fromImage(tint)


def paint_clear_glass(painter: QPainter, rect: QRectF, radius: float, fill: QColor, dark: bool,
                      tint=None, tint_from: QRectF | None = None) -> None:
    """The Glass style's pane, for everything that opens from the dock: the suite's frosted glass - a
    tint over what is behind, blurred (paint_backdrop), and a hairline round its edge, as the suite's
    pop-ups have (suitetheme._paint_frosted). No rim of light. With a readable_tint, the tint is that
    one (its part tint_from, in the tint's own spots, for a pane over part of a band), not even."""
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    if tint is not None and not tint.isNull():
        painter.save()
        painter.setClipPath(path)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(rect, tint, tint_from if tint_from is not None else QRectF(tint.rect()))
        painter.restore()
    else:
        painter.fillPath(path, fill)
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, 26) if dark else QColor(0, 0, 0, 22), 1))
    painter.drawPath(path)


def frosted_behind(where) -> QPixmap | None:
    """The screen behind a pop-up about to show (global rect), blurred: what the Glass style's cards
    and menus are drawn over. Windows' own blur can't be used for them on this PC's Windows: the
    acrylic accent comes out flat dark grey, and the system backdrop flat light grey for a window
    that is not the active one. Taken before the pop-up is on screen, so it is never in it."""
    from PySide6.QtGui import QGuiApplication
    screen = QGuiApplication.screenAt(where.center()) or QGuiApplication.primaryScreen()
    if screen is None or where.width() <= 0 or where.height() <= 0:
        return None
    area = screen.geometry()
    shot = screen.grabWindow(0, where.x() - area.x(), where.y() - area.y(), where.width(), where.height())
    if shot.isNull():
        return None
    return _frost(shot.toImage(), shot.devicePixelRatio())


def _frost(image, ratio: float) -> QPixmap:
    size = image.size()
    small = image.scaled(max(1, size.width() // 4), max(1, size.height() // 4), Qt.IgnoreAspectRatio,
                         Qt.SmoothTransformation)
    small = small.scaled(max(1, size.width() // 14), max(1, size.height() // 14), Qt.IgnoreAspectRatio,
                         Qt.SmoothTransformation)
    blurred = QPixmap.fromImage(small.scaled(size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
    blurred.setDevicePixelRatio(ratio)
    return blurred


def frosted_band(where, keep_out=None) -> QPixmap | None:
    """frosted_behind for a band across the screen (global rect), for a pop-up that moves along it
    (the previews, sliding from app to app): taken once, before the pop-up is on screen. The rows
    keep_out covers (a layer of the dock's own over part of the band: the magnified icons and their
    name) are left out, and the rows beside them carried over them, so the blur never holds them."""
    from PySide6.QtGui import QGuiApplication, QImage
    screen = QGuiApplication.screenAt(where.center()) or QGuiApplication.primaryScreen()
    if screen is None or where.width() <= 0 or where.height() <= 0:
        return None
    top, bottom = where.top(), where.top() + where.height()          # rows taken: [top, bottom)
    if keep_out is not None and keep_out.isValid() and keep_out.top() < bottom and keep_out.bottom() + 1 > top:
        if keep_out.top() > top:
            bottom = keep_out.top()                                  # it covers the band's foot
        else:
            top = keep_out.bottom() + 1                              # or its head
        if bottom - top < 4:
            return None
    area = screen.geometry()
    shot = screen.grabWindow(0, where.x() - area.x(), top - area.y(), where.width(), bottom - top)
    if shot.isNull():
        return None
    ratio = shot.devicePixelRatio()
    taken = shot.toImage()
    if (top, bottom) == (where.top(), where.top() + where.height()):
        return _frost(taken, ratio)
    whole = QImage(round(where.width() * ratio), round(where.height() * ratio), QImage.Format_ARGB32_Premultiplied)
    whole.fill(Qt.transparent)
    painter = QPainter(whole)
    offset = round((top - where.top()) * ratio)
    painter.drawImage(0, offset, taken)
    edge_row = 0 if offset > 0 else taken.height() - 1               # the row next to what was left out
    edge = taken.copy(0, edge_row, taken.width(), 1)
    if offset > 0:
        painter.drawImage(QRectF(0, 0, whole.width(), offset), edge)
    else:
        rest = taken.height()
        painter.drawImage(QRectF(0, rest, whole.width(), whole.height() - rest), edge)
    painter.end()
    return _frost(whole, ratio)


def paint_backdrop(painter: QPainter, rect: QRectF, radius: float, backdrop) -> None:
    """A frosted backdrop (frosted_behind) inside a pane's rounded shape."""
    if backdrop is None or backdrop.isNull():
        return
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    painter.save()
    painter.setClipPath(path)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.drawPixmap(rect, backdrop, QRectF(backdrop.rect()))
    painter.restore()


def serif_family() -> str:
    """Geist Serif, the suite's titles (as Hanami's), or Segoe UI where its file is missing."""
    from . import suitetheme
    return suitetheme.serif(13).family()


def card_css(look: Look) -> str:
    fg = look.text
    PINK, ON_PINK = PICKED, ON_PICKED
    return f"""
    QWidget {{ color: {fg}; font-family: 'Segoe UI Variable Text'; font-size: 14px; }}
    QLabel {{ background: transparent; }}
    QLabel#title {{ font-family: '{serif_family()}'; font-size: 13pt; font-weight: 400; }}
    QLabel#big {{ font-size: 30px; font-weight: 600; }}
    QLabel#sub {{ color: {rgba(look.sub)}; font-size: 13px; }}
    QPushButton {{ background: {rgba(look.tile)}; border: 1px solid transparent; border-radius: 14px; padding: 5px 11px;
                   min-height: 20px; }}
    QPushButton:hover {{ background: {rgba(look.hover)}; }}
    QPushButton:focus {{ border-color: {fg}; }}
    QPushButton:pressed {{ background: {PINK}; color: {ON_PINK}; }}
    QPushButton:checked, QPushButton#primary {{ background: {PINK}; color: {ON_PINK}; }}
    QPushButton#icon {{ font-family: '{icon_family()}'; font-size: 14px; padding: 6px; min-width: 20px; }}
    QPushButton#row {{ text-align: left; padding: 8px 10px; }}
    QLineEdit, QPlainTextEdit {{ background: {rgba(look.tile)}; border: 1px solid {rgba(look.edge)};
                   border-radius: 8px; padding: 6px 8px; selection-background-color: {PINK};
                   selection-color: {ON_PINK}; }}
    QSlider::groove:horizontal {{ height: 4px; background: {rgba(look.track)}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {look.accent}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {fg}; width: 14px; height: 14px; margin: -5px 0;
                   border-radius: 7px; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ width: 6px; background: transparent; }}
    QScrollBar::handle:vertical {{ background: {rgba(look.track)}; border-radius: 3px; min-height: 24px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    """


# Settings (and the widget picker) in the dock's style. Each: window ground, page ground, text, quieter
# text, fields, lines, hover, panels (ground, line), buttons.
WINDOW_STYLES = {
    'black': ('#111113', '#111113', '#fafafa', '#9a9aa3', '#1c1c20', '#2c2c32', '#26262b', ('#18181b', '#2a2a30'),
              '#1c1c20'),
    'white': ('#f7f7f8', '#f7f7f8', '#0a0a0a', '#63636b', '#ffffff', '#e2e2e6', '#ececef', ('#ffffff', '#e4e4e8'),
              '#ffffff'),
    'midnight': ('#0b1a33', '#0b1a33', '#ffffff', 'rgba(255,255,255,150)', '#12264a', '#22406e', '#1a3360',
                 ('#10223f', '#22406e'), '#12264a'),
}


def settings_css(look: 'Look', opacity: int = 18) -> str:
    """The Settings window in the dock's style: Black, White and Midnight in their solid colours;
    Glass see-through to Windows' blur behind the window, tinted as the dock is (Dock.glass_percent), with
    its panels on firmer ground so what is read stays readable."""
    if look.glass:
        share = max(0, min(100, int(opacity))) / 100
        if look.dark:
            tint = f'rgba(16,16,22,{round(255 * share)})'
            styles = (tint, 'transparent', '#ffffff', 'rgba(255,255,255,170)', 'rgba(255,255,255,18)',
                      'rgba(255,255,255,40)', 'rgba(255,255,255,30)',
                      (f'rgba(16,16,22,{min(255, max(150, round(255 * share) + 60))})', 'rgba(255,255,255,30)'),
                      'rgba(255,255,255,16)')
        else:
            tint = f'rgba(255,255,255,{round(255 * share)})'
            styles = (tint, 'transparent', '#0a0a0a', '#4a4a52', 'rgba(255,255,255,150)', 'rgba(0,0,0,28)',
                      'rgba(0,0,0,16)', (f'rgba(255,255,255,{min(255, max(185, round(255 * share) + 60))})', 'rgba(0,0,0,22)'),
                      'rgba(255,255,255,130)')
    else:
        styles = WINDOW_STYLES.get(look.name, WINDOW_STYLES['black' if look.dark else 'white'])
    root, page, fg, sub, field, line, hover, panel, button = styles
    PINK, ON_PINK = PICKED, ON_PICKED
    window = root
    return f"""
    QWidget#window {{ background: {window}; }}
    QWidget#root, QScrollArea, QScrollArea > QWidget > QWidget, QStackedWidget {{ background: {page}; }}
    QWidget {{ color: {fg}; font-family: 'Segoe UI Variable Text'; font-size: 14px; }}
    QLabel, QCheckBox {{ background: transparent; }}
    QLabel#heading {{ font-size: 13px; font-weight: 600; color: {sub}; }}
    QLabel#title {{ font-size: 15px; font-weight: 600; }}
    QLabel#name {{ font-weight: 600; }}
    QLabel#sub {{ color: {sub}; font-size: 13px; }}
    QPushButton {{ background: {button}; border: 1px solid {line}; border-radius: 14px; padding: 7px 14px; }}
    QPushButton:hover {{ background: {hover}; }}
    QPushButton:pressed, QPushButton:checked {{ background: {PINK}; color: {ON_PINK}; border-color: {PINK}; }}
    QPushButton:focus {{ border-color: {fg}; }}
    QLineEdit {{ background: {button}; border: 1px solid {line}; border-radius: 8px; padding: 7px 10px;
                 selection-background-color: {PINK}; selection-color: {ON_PINK}; }}
    QCheckBox {{ spacing: 10px; }}
    QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {line};
                 background: {button}; }}
    QCheckBox::indicator:checked {{ background: {PINK}; border-color: {PINK}; image: none; }}
    QListWidget {{ background: {panel[0]}; border: 1px solid {panel[1]}; border-radius: 12px; outline: none;
                   padding: 6px; }}
    QListWidget::item {{ padding: 8px 10px; border-radius: 8px; color: {fg}; }}
    QListWidget::item:selected {{ background: {PINK}; color: {ON_PINK}; }}
    QListWidget::item:hover:!selected {{ background: {hover}; }}
    QScrollArea {{ border: none; }}
    QSlider::groove:horizontal {{ height: 4px; background: {line}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {PINK}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {fg}; width: 16px; height: 16px; margin: -6px 0;
                 border-radius: 8px; }}
    QFrame#section {{ background: {panel[0]}; border: 1px solid {panel[1]}; border-radius: 12px; }}
    QFrame#choice {{ background: {panel[0]}; border: 1px solid {panel[1]}; border-radius: 12px; }}
    QFrame#choice:hover {{ border-color: {sub}; }}
    QFrame#choice[on="true"] {{ border-color: {fg}; }}
    QScrollBar:vertical {{ width: 8px; background: transparent; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {line}; border-radius: 3px; min-height: 32px; }}
    QScrollBar::handle:vertical:hover {{ background: {sub}; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
        height: 0; background: transparent; }}
    QScrollBar:horizontal {{ height: 0; }}
    """
