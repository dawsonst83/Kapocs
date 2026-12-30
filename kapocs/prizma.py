"""Prizma – a Kezdőlap és az előnézet közös belépőeffektjei."""

import math

from . import felulet
from PyQt6 import sip
from PyQt6.QtCore import QElapsedTimer, QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QRegion,
)
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from . import fenyszalak, homokepites, homokfuvas, homokvihar
from .elemek import paint_theme
from .intro import Szetcsuszas
from .nyelv import tr

EFFECTS = (
    "Fénycsík-söprés",
    "Fókuszba élesedés",
    "Lencse-nyílás",
    "Rétegzett csúszás",
    "Vízcsepp / Fagy",
    "Üvegkártyák érkezése",
    "Homokfúvás",
    "Fényszálak + Aurora",
    "Épülő homok",
    "Homokvihar",
    "Szélfútta homok",
)
SAND = EFFECTS[6]
FIBER = EFFECTS[7]
BUILD = EFFECTS[8]
STORM = EFFECTS[9]
GUST = EFFECTS[10]
SANDS = (SAND, BUILD, GUST)                          # ezeknek a szemcséje és a hossza állítható, nem a sebessége
LAYERED = EFFECTS[5:]                          # ezek a Kezdőlap darabjait külön-külön mozgatják
SPEEDS = (1.0, 0.5, 0.2, 0.1)
DURATION = 1560
SHINE = 1000                                   # a homok végén ennyi ms alatt fut végig a fény


def duration(effect, seconds=homokfuvas.DEFAULT):
    if effect in SANDS:
        return 1000 * seconds + SHINE
    return {EFFECTS[5]: 10000, FIBER: fenyszalak.LENGTH, STORM: homokvihar.LENGTH}.get(effect, DURATION)


def options(st, desktop=False):
    from .profil import active
    effect = st.value("glass/effect", EFFECTS[3])
    if desktop and not st.contains("glass/intro_choice"):
        effect = EFFECTS[5]
    speed = st.value("glass/speed", "1.0")
    return (
        effect if effect in EFFECTS else EFFECTS[3],
        next((v for v in SPEEDS if str(v) == str(speed)), 1.0),
        active(st) == "eco" or st.value("glass/reduced", False, type=bool),
    )


def sand_time(ms, seconds):
    """(a homok, a fény) ideje, mindkettő 0..1: a fény akkor indul, amikor a homok már összeállt."""
    return min(1.0, ms / (1000 * seconds)), max(0.0, ms / 1000 - seconds) * 1000 / SHINE


def sand_maker(effect, parts, size, dpr, grain, seconds, veils, bg):
    """A két homokos effekt rajzolója; bg: a mögötte látszó kép vagy szín."""
    if effect == BUILD:
        if isinstance(bg, QPixmap):
            bg = bg.scaled(1, 1, transformMode=Qt.TransformationMode.SmoothTransformation).toImage().pixelColor(0, 0)
        return homokepites.make(parts, size, dpr, grain, seconds, bg.lightness() > 150)
    if effect == GUST:
        return homokfuvas.make(parts, size, dpr, grain, veils, gust=True)
    return homokfuvas.make(parts, size, dpr, grain, veils)


def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def sections(w, h, side, top):
    return [QRectF(side, 0, w - side, top), QRectF(0, 0, side, h), QRectF(side, top, w - side, h - top)]


def sweep(p, w, h, a):
    """A képernyőn balról jobbra végigfutó fénycsík; a: hol tart (0..1)."""
    width = max(w * 0.13, 30)
    x = -width + (w + 0.56 * h + 2 * width) * a
    g = QLinearGradient(x - width, 0, x + width, width * 1.12)
    for pos, color in (
        (0, "#00ffffff"),
        (0.32, "#13a3dfff"),
        (0.46, "#45ffffff"),
        (0.50, "#56b4faff"),
        (0.54, "#38e6c6ff"),
        (0.58, "#28ffda96"),
        (0.64, "#1cffffff"),
        (1, "#00ffffff"),
    ):
        g.setColorAt(pos, QColor(color))
    p.fillRect(QRectF(0, 0, w, h), g)


def draw(p, pix, panels, t, effect, sidebar=None):
    scale = pix.devicePixelRatio()
    w, h = pix.width() / scale, pix.height() / scale
    if t >= 1:
        p.drawPixmap(0, 0, pix)
        if sidebar is not None:
            p.drawPixmap(0, 0, sidebar)
        return
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if effect == EFFECTS[3]:
        for i in (0, 2, 1):
            rect = panels[i]
            a = ease((t - i * 0.12) / 0.34)
            if i == 1 and sidebar is not None:
                p.setOpacity(1)
                p.drawPixmap(QPointF(-sidebar.deviceIndependentSize().width() * (1 - a), 0), sidebar)
                continue
            dx, dy = ((0, -rect.height()), (-rect.width(), 0), (0, h * 0.38))[i]
            dest = rect.translated(dx * (1 - a), dy * (1 - a))
            p.setOpacity(a)
            p.drawPixmap(
                dest,
                pix,
                QRectF(rect.x() * scale, rect.y() * scale, rect.width() * scale, rect.height() * scale),
            )
            if a < 1:
                p.setPen(QPen(QColor(255, 255, 255, 130), 1))
                p.drawRoundedRect(dest.adjusted(1, 1, -1, -1), 14, 14)
    elif effect == EFFECTS[1]:
        a = ease(t / 0.85)
        if a < 1:
            small = pix.scaledToWidth(
                max(8, round(w / (1 + 27 * (1 - a)))), Qt.TransformationMode.SmoothTransformation
            )
            p.setOpacity(ease(t * 5))
            p.drawPixmap(QRectF(0, 0, w, h), small, QRectF(small.rect()))
        p.setOpacity(a)
        p.drawPixmap(0, 0, pix)
    elif effect in (EFFECTS[2], EFFECTS[4]):
        center = QPointF(w / 2, h / 2)
        r = math.hypot(w, h) * 0.54 * ease(t / 0.94)
        path = QPainterPath()
        path.addEllipse(center, r, r)
        p.save()
        p.setClipPath(path)
        p.drawPixmap(0, 0, pix)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(4 if effect == EFFECTS[4] else 1):
            radius = r - i * h * 0.045
            if radius > 0:
                p.setPen(QPen(QColor(172, 238, 255, round(165 * (1 - t) / (i + 1))), 2 + i))
                p.drawEllipse(center, radius, radius)
    else:
        p.setOpacity(ease(t * 6))
        p.drawPixmap(0, 0, pix)
    p.setOpacity(1)
    if effect in (EFFECTS[0], EFFECTS[3]):
        a = t if effect == EFFECTS[0] else (t - 0.55) / 0.39
        if 0 < a < 1:
            sweep(p, w, h, a)
        for i, rect in enumerate(panels):
            amount = ease((t - i * 0.12) * 3) * ease((1 - t) * 5)
            pt = QPointF(rect.left() + rect.width() * (0.5 + 0.45 * math.sin(5 * t + i)), rect.top() + 6)
            glow = QRadialGradient(pt, min(32.0, h * 0.055))
            glow.setColorAt(0, QColor(255, 255, 255, int(245 * amount)))
            glow.setColorAt(0.2, QColor(183, 223, 255, int(110 * amount)))
            glow.setColorAt(1, QColor(137, 200, 255, 0))
            p.fillRect(QRectF(pt.x() - 32, pt.y() - 32, 64, 64), glow)
    p.restore()


class WebCover:
    """Átlátszó réteg alatt eltünteti a webkártyák lapjait.

    A böngésző képét a Qt külön, az ablak többi része alá teszi, ezért ahol a réteg átlátszó, ott a weblap átlátszana
    rajta. Elrejteni nem lehet, mert attól a kártya átrendeződne és a lap leállna: a helyéről csúszik ki, a szülője
    pedig levágja."""

    def __init__(self, home, loaded):
        self.home, self.loaded = home, loaded
        self.away, self.seen = {}, set()       # nézet: az eredeti helye; amelyeknek már figyeljük a betöltését

    def hide(self):
        """Többször is hívható: az új lapot és az elrendezéstől visszakerült nézetet is elviszi."""
        for card in self.home.web_cards.values():
            view = card.view
            if view is None or not view.isVisible() or view.x() <= -view.width():
                continue
            if view not in self.seen:
                self.seen.add(view)
                view.loadFinished.connect(self.loaded)
            self.away[view] = view.pos()
            view.move(-view.width() - 10, view.y())

    def show(self):
        away, self.away = self.away, {}
        for view, pos in away.items():
            if not sip.isdeleted(view) and view.x() <= -view.width():
                view.move(pos)


class GlassIntro(Szetcsuszas):
    def __init__(self, window, settings):
        super().__init__(window, window.central, False)
        self.effect, self.speed, _ = options(settings, bool(getattr(window.ctrl, "desktop_area", None)))
        self.grain, self.seconds = homokfuvas.options(settings)
        self.veils = homokfuvas.windy(settings)
        if self.effect in SANDS:
            self.speed = 1.0
            self._timer.setTimerType(Qt.TimerType.PreciseTimer)
            self._timer.setInterval(1000 // homokfuvas.FRAMES[self.grain])
        self.storm = None
        if self.effect == STORM:
            self._timer.setTimerType(Qt.TimerType.PreciseTimer)
            self._timer.setInterval(33)
        self.sand = self.wind = None
        self.speed *= felulet.speed()
        self.audio_enabled = settings.value("opt/intro_sound", True, type=bool)
        self.audio = None
        self.parts = []
        self.free = bool(getattr(self.target, "transparent_home", False))
        self.soft = None
        self.t = 0.0
        self.bg = None
        self.sidebar = None
        self.refit = QTimer(self, interval=60, singleShot=True)
        self.refit.timeout.connect(self._begin)
        self.fresh = QTimer(self, interval=500, singleShot=True)     # a betöltött lap képe kicsit később készül el
        self.fresh.timeout.connect(self.refit.start)
        self.cover = None
        if self.free and self.effect in LAYERED:
            self.cover = WebCover(window.home_page, self._web_loaded)
            self.cover.hide()

    def _web_loaded(self, _ok):
        """Az induláskor még üres webkártya a betöltött lappal épüljön fel."""
        self.fresh.start()

    def _begin(self):
        if self.isVisible():
            self.setGeometry(self.target.geometry())
            self.bg = self.target.background() if self.target.enabled else None
            win = self.window()
            side = win.side
            if self.effect in LAYERED:
                from .prizma_inditas import capture, card_layout, start_audio

                self.layout_state = card_layout(win)
                if self.cover is not None:
                    self.cover.show()                        # a pillanatképen legyen rajta a weblap
                try:
                    self.parts = capture(win)
                finally:
                    if self.cover is not None:
                        self.cover.hide()
                self.next_layout_check = self._clock.elapsed() + 100 if self._timer.isActive() else 100
                if self.free and self.target.source is not None:
                    self.bg = self.target.source.scaled(
                        self.size(),
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    self.bg = self.bg.copy(
                        (self.bg.width() - self.width()) // 2,
                        (self.bg.height() - self.height()) // 2,
                        self.width(),
                        self.height(),
                    )
                if self.effect == STORM and self.storm is None:
                    self.storm = homokvihar.Storm()
                if self.effect in SANDS:
                    self._sand()
                elif self.effect == EFFECTS[5] and self.bg is not None:
                    self.soft = self.bg.scaledToWidth(18, Qt.TransformationMode.SmoothTransformation)
                self.pix = self.bg if self.bg is not None else QPixmap()
                if self._timer.isActive():
                    self.update()
                    return
                self.setFocus()
                self._clock.start()
                self._timer.start()
                if self.audio_enabled and self.effect == STORM:
                    self.wind = homokfuvas.Szel(homokvihar.LENGTH / (1000 * self.speed))
                elif self.audio_enabled and self.effect in SANDS:
                    self.wind = homokfuvas.Szel(self.seconds / self.speed)
                elif self.audio_enabled and self.speed == 1 and self.effect == EFFECTS[5]:
                    self.audio = start_audio(self)
                self.update()
                return
            if self.effect == EFFECTS[3] and side.isVisible() and side.parentWidget() is self.target:
                # A pillanatkép hátterét nem visszük magunkkal az elmozduló sávban.
                dpr = side.devicePixelRatioF()
                self.sidebar = QPixmap(side.size() * dpr)
                self.sidebar.setDevicePixelRatio(dpr)
                self.sidebar.fill(Qt.GlobalColor.transparent)
                side.render(self.sidebar, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
                side.hide()
                try:
                    super()._begin()
                finally:
                    side.show()
                    side.raise_()
                    self.raise_()
            else:
                super()._begin()

    def _sand(self):
        dpr = self.devicePixelRatioF()
        if self.sand is not None and self.sand.size == homokfuvas.pixels(self.size(), dpr):
            try:
                self.sand.move(self.parts)
            except Exception:                                # noqa: BLE001 – elveszett videokártya
                self.sand = homokfuvas.again(self.sand, self.parts)
            return
        if self.sand is not None:
            self.sand.close()
        self.sand = sand_maker(self.effect, self.parts, self.size(), dpr, self.grain, self.seconds, self.veils,
                               self.bg if self.bg is not None else self.palette().window().color())
        if isinstance(self.sand, homokfuvas.RajzoltHomok):
            self._timer.setInterval(1000 // homokfuvas.FRAMES["big"])

    def _tick(self):
        win = self.window()
        if win.ctrl.locked or win.stack.currentWidget() is not win.home_page:
            self.finish()
            return
        if self.cover is not None:
            self.cover.hide()
        elapsed = self._clock.elapsed()
        if self.effect in LAYERED and elapsed >= self.next_layout_check:
            from .prizma_inditas import card_layout
            self.next_layout_check = elapsed + 100
            if card_layout(win) != self.layout_state and not self.refit.isActive():
                self.refit.start()
        self.t = elapsed * self.speed / duration(self.effect, self.seconds)
        if self.t >= 1:
            self.wind = None                                 # a szél a végén magától csendesedik el
            self.finish(False)
        else:
            self.update()

    def finish(self, cut_sound=True):
        if self.audio is not None:
            self.audio.kill()
            self.audio.waitForFinished(100)
            self.audio = None
        if self.wind is not None:
            self.wind.stop()
            self.wind = None
        self.fresh.stop()
        self.refit.stop()
        super().finish(cut_sound=False)
        if self.cover is not None:
            self.cover.show()
            self.cover = None
        if self.sand is not None:
            self.sand.close()
            self.sand = None

    def eventFilter(self, obj, ev):
        if ev.type() == ev.Type.Resize and self.pix is not None and self.effect in LAYERED:
            self.setGeometry(self.target.geometry())
            self.refit.start()
        elif ev.type() == ev.Type.Hide or (self.pix is not None and ev.type() == ev.Type.Resize):
            self.finish(False)
        return False

    def paintEvent(self, event):
        p = QPainter(self)
        if self.effect in LAYERED:
            from .prizma_inditas import layers

            seconds = self.t * 10
            if self.free:
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
                p.fillRect(self.rect(), Qt.GlobalColor.transparent)
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            else:
                p.fillRect(self.rect(), self.palette().window())
                if self.bg is not None:
                    p.drawPixmap(0, 0, self.bg)
            if self.soft is not None and seconds < 1.5:
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                p.setOpacity(1 - ease(seconds / 1.5))
                p.drawPixmap(self.rect(), self.soft)
                p.setOpacity(1)
            if self.effect in (STORM, GUST):
                wall = getattr(self.target, "desktop_wall", None)
                if self.free and wall is not None:
                    p.drawPixmap(-self.target.mapTo(self.window(), self.target.rect().topLeft()), wall)
            if self.effect == STORM:
                if self.storm is not None:
                    self.storm.paint(p, self.parts, self.t)
            elif self.effect == EFFECTS[5]:
                layers(p, self.parts, self.width(), self.height(), seconds)
            elif self.effect == FIBER:
                fenyszalak.paint(p, self.parts, self.width(), self.height(), self.t)
            elif self.sand is not None:
                k, light = sand_time(self.t * duration(self.effect, self.seconds), self.seconds)
                self.sand = homokfuvas.paint(p, self.sand, k)
                if self.effect == GUST and self.veils and isinstance(self.sand, homokfuvas.RajzoltHomok):
                    if self.storm is None:
                        self.storm = homokvihar.Storm()
                    self.storm.haze(p, k)
                if 0 < light < 1:
                    sweep(p, self.width(), self.height(), light)
            p.end()
            return
        p.fillRect(self.rect(), self.palette().window())
        if self.bg is not None:
            p.drawPixmap(0, 0, self.bg)
        if self.pix is not None:
            win = self.window()
            w, h = self.width(), self.height()
            side = min(w, win.side_space.width())
            top = min(h, max(1, win.home_page.header_layout.geometry().bottom() + 8))
            draw(p, self.pix, sections(w, h, side, top), self.t, self.effect, self.sidebar)
        p.end()


def play_home(window, settings):
    layer = GlassIntro(window, settings)
    layer.show()
    layer.raise_()
    QTimer.singleShot(50, layer._begin)
    return layer


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(172)
        self.dark = True
        self.effect = EFFECTS[3]
        self.time = DURATION
        self.cache = None
        self.grain, self.seconds = homokfuvas.GRAINS[0], homokfuvas.DEFAULT
        self.veils = False
        self.storm = None
        self.sand, self.sand_key = None, None

    def drop(self):
        """A homok a videokártya memóriáját foglalja: csak addig él, amíg látszik."""
        if self.sand is not None:
            self.sand.close()
        self.storm = None
        self.sand = self.sand_key = None

    def hideEvent(self, event):
        self.drop()
        super().hideEvent(event)

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        key = (w, h, self.dark)
        panels = sections(w, h, round(w * 0.24), 54)
        if key != self.cache:
            self.cache = key
            self.bg = QPixmap(w, h)
            p = QPainter(self.bg)
            paint_theme(p, w, h, "Prizma", self.dark)
            p.end()
            self.pix = self.bg.copy()
            p = QPainter(self.pix)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            body = panels[-1]
            half = body.width() / 2
            rects = panels[:2] + [body.adjusted(0, 0, -half, 0), body.adjusted(half, 0, 0, 0)]
            for rect, label in zip(
                rects,
                (
                    "Szép napot!",
                    "Kapocs\n\nKezdőlap\nLetöltések",
                    "Időjárás\n\n18 °C\nTiszta ég",
                    "Memória\n\n12%\n7,3 GB",
                ),
            ):
                rect = rect.adjusted(5, 5, -5, -5)
                p.setPen(QColor(255, 255, 255, 85 if self.dark else 220))
                p.setBrush(QColor(255, 255, 255, 32 if self.dark else 135))
                p.drawRoundedRect(rect, 13, 13)
                p.setPen(QColor("#f8faff" if self.dark else "#132340"))
                p.drawText(rect.adjusted(14, 0, -5, 0), Qt.AlignmentFlag.AlignVCenter, tr(label))
            p.end()
            self.parts = [(r, self.pix.copy(r.toRect())) for r in rects]
        p = QPainter(self)
        p.drawPixmap(0, 0, self.bg)
        if self.effect == STORM:
            if self.storm is None:
                self.storm = homokvihar.Storm()
            self.storm.paint(p, self.parts, self.time / homokvihar.LENGTH)
            p.end()
            return
        if self.effect == EFFECTS[5]:
            from .prizma_inditas import layers

            layers(p, self.parts, w, h, self.time / 1000)
            p.end()
            return
        if self.effect == FIBER:
            t = self.time / fenyszalak.LENGTH
            if t < 1:
                fenyszalak.paint(p, self.parts, w, h, t)
            else:
                p.drawPixmap(0, 0, self.pix)
            p.end()
            return
        if self.effect in SANDS:
            k, light = sand_time(self.time, self.seconds)
            if k >= 1:
                p.drawPixmap(0, 0, self.pix)
                if 0 < light < 1:
                    sweep(p, w, h, light)
            else:
                key = (key, self.effect, self.grain, self.veils, self.seconds)
                if key != self.sand_key:
                    self.drop()
                    self.sand = sand_maker(self.effect, self.parts, self.size(), 1.0, self.grain, self.seconds, self.veils,
                                           self.bg)
                    self.sand_key = key
                self.sand = homokfuvas.paint(p, self.sand, k)
                if self.effect == GUST and self.veils and isinstance(self.sand, homokfuvas.RajzoltHomok):
                    if self.storm is None:
                        self.storm = homokvihar.Storm()
                    self.storm.haze(p, k)
            p.end()
            return
        draw(p, self.pix, panels, self.time / DURATION, self.effect)
        p.end()


class EffectPanel(QWidget):
    def __init__(self, st, desktop=False):
        super().__init__()
        effect, speed, reduced = options(st, desktop)
        self.preview = Preview()
        self.preview.effect = effect
        self.clock = QElapsedTimer()
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.tick)
        self.setObjectName("prizma")
        self.surface = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(QLabel("Kezdőlapi üveg • Belépési effektek"))
        grid = QGridLayout()
        self.effects = QButtonGroup(self)
        for i, name in enumerate(EFFECTS):
            b = QPushButton("  " + name)
            b.setIconSize(QSize(30, 30))
            b.setObjectName("effect")
            b.setCheckable(True)
            b.setChecked(name == effect)
            b.setMinimumHeight(50)
            self.effects.addButton(b, i)
            if name == GUST:
                grid.addWidget(b, 0, 0, 1, 2)
            else:
                grid.addWidget(b, i // 2 + 1, i % 2)
        self.effects.idClicked.connect(self.choose)
        layout.addLayout(grid)
        row = QHBoxLayout()
        self.replay = QPushButton("↻  Újrajátszás")
        self.replay.setObjectName("replay")
        self.replay.clicked.connect(self.restart)
        row.addWidget(self.replay)
        self.speeds = QButtonGroup(self)
        for i, v in enumerate(SPEEDS):
            b = QPushButton(f"{v:g}×")
            b.setCheckable(True)
            b.setChecked(speed == v)
            self.speeds.addButton(b, i)
            row.addWidget(b)
        row.addStretch()
        self.reduced = QCheckBox("Mozgás csökkentése")
        self.reduced.setObjectName("reduce")
        self.reduced.setToolTip("A Kapocs indításakor kihagyja az animációt.")
        self.reduced.setChecked(reduced)
        row.addWidget(self.reduced)
        layout.addLayout(row)
        self.sand_row = QWidget()
        rows = QVBoxLayout(self.sand_row)
        rows.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        rows.addLayout(row)
        self.preview.grain, self.preview.seconds = homokfuvas.options(st)
        self.grains, self.lengths = QButtonGroup(self), QButtonGroup(self)
        for i, (grain, title, tip) in enumerate((
                ("big", "Big homokszemcsék", "Nagyobb szemek, gyengébb gépekhez"),
                ("little", "Little homokszemcsék", "Egyetlen képpontos, finom homok"))):
            b = QPushButton(title)
            b.setToolTip(tip)
            b.setCheckable(True)
            b.setChecked(grain == self.preview.grain)
            b.setProperty("grain", grain)
            font = b.font()
            font.setBold(True)                 # kijelölve vastag betűs: akkor is férjen ki
            b.setMinimumWidth(QFontMetrics(font).horizontalAdvance(tr(title)) + 34)
            self.grains.addButton(b, i)
            row.addWidget(b)
        row.addStretch()
        row.addWidget(QLabel("Hossz:"))
        for i, seconds in enumerate(homokfuvas.SECONDS):
            b = QPushButton(f"{seconds} mp")
            b.setCheckable(True)
            b.setChecked(seconds == self.preview.seconds)
            self.lengths.addButton(b, i)
            row.addWidget(b)
        self.grains.idClicked.connect(self._sand_changed)
        self.lengths.idClicked.connect(self._sand_changed)
        self.veils = QCheckBox("Szélfátylak")
        self.veils.setToolTip("Homokszínű fátylak úsznak a homokkal; a képernyővédőnél is ez érvényes")
        self.preview.veils = homokfuvas.windy(st)
        self.veils.setChecked(self.preview.veils)
        self.veils.toggled.connect(self._sand_changed)
        rows.addWidget(self.veils)
        layout.addWidget(self.sand_row)
        self._show_sand()
        row = QHBoxLayout()
        self.pause = QPushButton("Lejátszás")
        self.pause.clicked.connect(self.toggle)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("Effekt idővonala")
        self.slider.setRange(0, duration(self.preview.effect, self.preview.seconds))
        self.slider.sliderPressed.connect(self.stop)
        self.slider.valueChanged.connect(self.seek)
        self.elapsed = QLabel()
        self.percent = QLabel()
        for b in (self.pause, self.elapsed, self.slider, self.percent):
            row.addWidget(b)
        layout.addLayout(row)
        layout.addWidget(self.preview)
        self.slider.setValue(self.slider.maximum())
        self.set_dark(True)

    def paintEvent(self, event):
        key = (self.size(), self.preview.dark)
        if self.surface is None or self.surface[0] != key:
            bg = QPixmap(self.size())
            bg.fill(Qt.GlobalColor.transparent)
            p = QPainter(bg)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            mask = QPainterPath()
            mask.addRoundedRect(QRectF(self.rect()), 16, 16)
            p.setClipPath(mask)
            paint_theme(p, self.width(), self.height(), "Prizma", self.preview.dark)
            p.end()
            self.surface = key, bg
        p = QPainter(self)
        p.drawPixmap(0, 0, self.surface[1])
        p.end()

    def set_dark(self, dark):
        self.preview.dark = dark
        self.preview.update()
        self.update()
        fg, edge = ("#f6f7ff", 45) if dark else ("#142340", 215)
        colors = (
            ("#5dedff", "#ddb1ff", "#ff9cdd", "#ffda62", "#76ffb6", "#92ceff", "#ecd0a2", "#8dffcf", "#ffc46b", "#ffdf95", "#ffda8f")
            if dark
            else ("#006678", "#663bb2", "#932562", "#8a5000", "#036a51", "#075c8f", "#7a5510", "#0a6b4c", "#8a4a00", "#905112", "#774600")
        )
        for i, color in enumerate(colors):
            icon = QPixmap(60, 60)
            icon.fill(Qt.GlobalColor.transparent)
            p = QPainter(icon)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 32 if dark else 155))
            p.drawRoundedRect(icon.rect(), 18, 18)
            p.setPen(QColor(color))
            font = p.font()
            font.setPixelSize(28)
            font.setBold(True)
            p.setFont(font)
            p.drawText(icon.rect(), Qt.AlignmentFlag.AlignCenter, "★" if EFFECTS[i] == GUST else str(i + 1))
            p.end()
            self.effects.button(i).setIcon(QIcon(icon))
        self.setStyleSheet(f"""
            #prizma QCheckBox::indicator {{width:20px;height:20px;border:1px solid {fg};border-radius:10px;background:rgba(127,132,147,80);}}
            #prizma QCheckBox::indicator:checked {{background:#00b4ac;border:4px solid {fg};width:14px;height:14px;border-radius:10px;}}
            #prizma QLabel, #prizma QCheckBox {{color:{fg};background:transparent;}}
            #prizma QPushButton {{background:rgba(255,255,255,{20 if dark else 100});color:{fg};
                border:1px solid rgba(255,255,255,{edge});border-radius:10px;padding:7px;}}
            #prizma QPushButton#effect {{text-align:left;}}
            #prizma QPushButton:hover, #prizma QPushButton:checked {{background:rgba(255,255,255,{55 if dark else 210});
                border:1px solid {fg};font-weight:bold;}}
            #prizma QPushButton#replay {{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #0784a6,stop:1 #8050dd);color:white;}}
        """)

    def _show_sand(self):
        """A homokos effekteknek szemcséje és hossza van, a többinek sebessége."""
        sand = self.preview.effect in SANDS
        self.sand_row.setVisible(sand)
        self.veils.setVisible(self.preview.effect in (SAND, GUST))
        for b in self.speeds.buttons():
            b.setVisible(not sand)
        self.timer.setInterval(1000 // homokfuvas.FRAMES[self.preview.grain] if sand else 33 if self.preview.effect == STORM else 16)

    def _sand_changed(self, _i):
        self.preview.grain = self.grains.checkedButton().property("grain")
        self.preview.seconds = homokfuvas.SECONDS[self.lengths.checkedId()]
        self.preview.veils = self.veils.isChecked()
        self.choose(EFFECTS.index(self.preview.effect))

    def choose(self, i):
        self.preview.effect = EFFECTS[i]
        if self.preview.effect not in SANDS:
            self.preview.drop()
        self._show_sand()
        self.slider.setMaximum(duration(self.preview.effect, self.preview.seconds))
        if self.reduced.isChecked():
            self.stop()
            self.slider.setValue(self.slider.maximum())
        else:
            self.restart()

    def seek(self, ms):
        self.preview.time = ms
        self.preview.update()
        self.elapsed.setText(f"{ms:4d} ms")
        self.percent.setText(f"{round(100 * ms / self.slider.maximum())}%")

    def tick(self):
        speed = 1 if self.preview.effect in SANDS else SPEEDS[self.speeds.checkedId()]
        self.position += self.clock.restart() * felulet.speed() * speed
        self.slider.setValue(min(self.slider.maximum(), round(self.position)))
        if self.slider.value() >= self.slider.maximum():
            self.stop()

    def stop(self):
        self.timer.stop()
        self.pause.setText("Lejátszás")

    def restart(self):
        self.stop()
        self.slider.setValue(0)
        self.toggle()

    def toggle(self):
        if self.timer.isActive():
            self.stop()
        else:
            if self.slider.value() == self.slider.maximum():
                self.slider.setValue(0)
            self.position = self.slider.value()
            self.clock.start()
            self.timer.start()
            self.pause.setText("Szünet")

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)

    def save(self, st):
        st.setValue("glass/intro_choice", True)
        st.setValue("glass/effect", self.preview.effect)
        st.setValue("glass/speed", str(SPEEDS[self.speeds.checkedId()]))
        st.setValue("glass/reduced", self.reduced.isChecked())
        st.setValue("glass/sand_grain", self.preview.grain)
        st.setValue("glass/sand_seconds", self.preview.seconds)
        st.setValue("glass/sand_wind", self.preview.veils)
