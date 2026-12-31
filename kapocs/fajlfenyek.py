"""Az ikonok mögötti fények a fájlkezelő ikonnézetében: színes derengés, vízfény és a napszak fénye.

Az ikon rajzolója (IconNameDelegate) hívja az ikon előtt, így a fény tényleg mögötte van. A derengés
állókép. A vízfény csak addig mozog, amíg az egér a fájlok között jár, utána megáll."""
import math
import time
from datetime import datetime

from PyQt6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
                         QRegion)

from . import extra_uveg, felulet
from .common import on_dark

KEYS = ("fAmb", "fCau", "fLoad", "fVers", "fFan", "fLens", "fDay", "fPeek", "fEtch", "fAuto", "fDeep", "fSize",
        "fFind", "fGhost", "fFresh", "fJoin", "fXray", "fLock",
        "fGrain", "fPane", "fSoap", "fRefr", "fRim", "fSplit", "fLami", "fDens", "fDew", "fWorn", "fObs", "fFog", "fSnow",
        "fAqua", "fVol", "fBreath", "fCast", "fWave", "fNeigh", "fIris", "fHeal",
        "fSlosh", "fSnap", "fTint", "fEvap", "fAfter",
        "fFloat", "fMag", "fDrift", "fTune", "fBrz", "fWsh", "fBridge", "fHeat", "fSync", "fStamp", "fWorkshop", "fComposition")
# A mappa fénye a tartalmáé; ha többféle fájl van benne azonos számban, az előrébb álló dönt
CONTENT = {"sheet": "#35e08a", "image": "#ff6fb5", "film": "#9a86ff", "music": "#c48bff", "pdf": "#ff5f52",
           "slides": "#ff8a3d", "globe": "#ffa24d", "code": "#45b4ff", "word": "#4d9bff", "zip": "#3ddc97",
           "disc": "#6f9bff", "package": "#d58bff", "settings": "#7fd0ff"}
# Óra, a fény színe és ereje: reggel narancs, délben fehér, este kék. Közte folyamatosan változik.
SUN = ((6, (255, 158, 92), .8), (8.5, (255, 206, 140), .95), (12, (255, 255, 255), 1.0), (15.5, (255, 238, 212), .95),
       (18, (172, 204, 255), .9), (22, (122, 158, 255), .72))
TINTS = {}                                     # a tartalmas mappaikonok fénye az ikon cacheKey-e szerint
SHEET = (256, 96)                              # a közös vízfény-lap; minden ikon egy másik részletét kapja
PART = (148, 66)
VARIANTS = 6


def icon_color(icon) -> QColor:
    """Az ikon vagy az előkép jellemző színe: az élénk képpontok átlaga, fényként is látható erősséggel."""
    image = icon.pixmap(QSize(48, 48)).toImage().scaled(16, 16, transformMode=Qt.TransformationMode.SmoothTransformation)
    total = [0.0, 0.0, 0.0]
    for y in range(image.height()):
        for x in range(image.width()):
            c = image.pixelColor(x, y)
            weight = c.alphaF() * (c.hsvSaturationF() ** 3 * c.valueF() + .0001)
            for n, part in enumerate((c.redF(), c.greenF(), c.blueF())):
                total[n] += part * weight
    top = max(total)
    if top <= 0:
        return QColor("#4db8ff")
    color = QColor.fromRgbF(*(part / top for part in total))
    if color.hsvSaturationF() < .25:                         # színtelen kép: halvány jégkék
        return QColor("#9bd8f5")
    return QColor.fromHsvF(max(0.0, color.hsvHueF()), min(1.0, color.hsvSaturationF() * 1.15), 1.0)


def daylight(hour):
    """(honnan jön: -1 balról … 1 jobbról, a fény színe, ereje). Éjjel az esti fény marad."""
    hour = hour if 6 <= hour <= 22 else 22
    for (a, first, weak), (b, second, strong) in zip(SUN, SUN[1:]):
        if hour <= b:
            break
    t = (hour - a) / (b - a)
    color = QColor(*(round(x + (y - x) * t) for x, y in zip(first, second)))
    return max(-1.0, min(1.0, (hour - 12) / 6.5)), color, weak + (strong - weak) * t


def content_color(names):
    """A mappából kiolvasott néhány fájlnév alapján a fény színe, vagy None."""
    from .fajlikonok import TYPES
    order, count = list(CONTENT), {}
    for name in names:
        shape = TYPES.get(name.rpartition(".")[2].lower(), ("",))[0]
        if shape in CONTENT:
            count[shape] = count.get(shape, 0) + 1
    if not count:
        return None
    return QColor(CONTENT[min(count, key=lambda shape: (-count[shape], order.index(shape)))])


def remember_tint(icon, names, own=None):
    """Mappaikon készült: own a felhasználó által adott mappaszín, az erősebb a tartalomnál."""
    color = QColor(own) if own else content_color(names)
    if color is not None and color.isValid():
        if len(TINTS) > 2000:
            TINTS.clear()
        TINTS[icon.cacheKey()] = color


def _curves(t):
    """A víz fénytörésének vonalai: három hullámzó vonalsereg; ahol kereszteződnek, ott a legfényesebb."""
    across, down = SHEET[0] * .085, SHEET[1] * .17

    def u(x, y):
        return x + .8 * math.sin(y * .8 + t) + .5 * math.sin(x * .6 - t * .7)

    def w(x, y):
        return y + .8 * math.sin(x * .7 - t * .8) + .4 * math.sin(y * .9 + t * .5)

    def line(points):
        path = QPainterPath(points[0])
        for a, b in zip(points[1:], points[2:]):
            path.quadTo(a, (a + b) / 2)
        path.lineTo(points[-1])
        return path

    def spot(x, y):
        return QPointF(x / .085, y / .17)
    strong, weak = [], []
    for n in range(0, math.ceil((across * .9 + down * .35) / math.pi) + 2):
        points = []
        for step in range(17):
            y = down * step / 16
            x = (n * math.pi - .35 * y) / .9
            for _ in range(3):
                x -= (u(x, y) * .9 + w(x, y) * .35 - n * math.pi) / .9
            points.append(spot(x, y))
        strong.append(line(points))
    for lines, a, b, c in ((strong, .95, -.4, 1.3), (weak, -.75, .55, t * .35)):
        ends = [a * y + b * x + c for x in (0, across) for y in (0, down)]
        for n in range(math.floor(min(ends) / math.pi) - 1, math.ceil(max(ends) / math.pi) + 2):
            points = []
            for step in range(25):
                x = across * step / 24
                y = (n * math.pi - c - b * x) / a
                for _ in range(3):
                    y -= (w(x, y) * a + u(x, y) * b + c - n * math.pi) / a
                points.append(spot(x, y))
            lines.append(line(points))
    return strong, weak


def water_parts(t, dark) -> list:
    """A vízfény egy pillanata, a szélein elhalványuló részletekre vágva."""
    sheet = QPixmap(*SHEET)
    sheet.fill(Qt.GlobalColor.transparent)
    p = QPainter(sheet)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    soft, bright = ((120, 226, 255), (232, 253, 255)) if dark else ((0, 132, 178), (0, 104, 150))
    strong, weak = _curves(t)
    for paths, k in ((weak, .55), (strong, 1.0)):
        for width, color, alpha in ((7, soft, 34), (3.4, soft, 80), (1.3, bright, 190)):
            p.setPen(QPen(QColor(*color, round(alpha * k)), width))
            for path in paths:
                p.drawPath(path)
    p.end()
    parts = []
    for n in range(VARIANTS):
        part = sheet.copy(QRect((n * 37) % 108, (n * 13) % 30, *PART))
        p = QPainter(part)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.translate(PART[0] / 2, PART[1] / 2)
        p.scale(1, PART[1] / PART[0])
        fade = QRadialGradient(QPointF(0, 0), PART[0] / 2)
        fade.setColorAt(.25, QColor(0, 0, 0, 255))
        fade.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(-PART[0], -PART[0], 2 * PART[0], 2 * PART[0]), fade)
        p.end()
        parts.append(part)
    return parts


class IconLight(QObject):
    """A fények állapota; a két panel közös."""
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.views, self.colors, self.fills = [], {}, {}
        self.flags, self.checked = frozenset(), 0.0
        self.t, self.until, self.last = 3.0, 0.0, 0.0
        self.parts, self.parts_key = [], None
        self.sun, self.days = None, {}
        self.clock = QTimer(self, interval=60000)            # a napszak fénye percenként néz az órára, amíg látszik
        self.clock.timeout.connect(self._clock)
        self._clock()
        self.timer = QTimer(self, interval=80)
        self.timer.timeout.connect(self.step)

    def watch(self, view):
        self.views.append(view)
        view.itemDelegate().under = self
        view.viewport().installEventFilter(self)

    def on(self, key) -> bool:
        now = time.monotonic()
        if now - self.checked > .5:                          # ikononként hívják, ne olvassa mindig a beállítást
            self.checked = now
            self.flags = frozenset(k for k in KEYS if extra_uveg.active(self.page.ctrl.settings, k))
        return key in self.flags

    def refresh(self):
        """A beállítások mentése után."""
        self.checked = 0.0
        for view in self.views:
            view.viewport().update()
        self.wake()

    # --- a napszak fénye
    def _clock(self):
        if not any(view.isVisible() for view in self.views):
            self.clock.stop()
        now = datetime.now()
        sun = daylight((now.hour * 60 + now.minute) // 5 / 12)           # ötpercenként változik
        if sun != self.sun:
            self.sun = sun
            self.days.clear()
            if self.on("fDay"):
                for view in self.views:
                    view.viewport().update()

    def paint_beam(self, view, region):
        """A nap iránya az egész panelen: halvány fény a megfelelő felső sarok felől."""
        if not self.on("fDay"):
            return
        side, color, power = self.sun
        port = view.viewport().rect()
        p = QPainter(view.viewport())
        p.setClipRegion(region)
        reach = max(port.width(), port.height()) * .85
        beam = QRadialGradient(QPointF(port.width() * (.5 + side * .5), -reach * .12), reach)
        strength = power * (42 if on_dark() else 80)
        for at, k in ((0, 1.0), (.4, .5), (1, 0)):
            beam.setColorAt(at, QColor(color.red(), color.green(), color.blue(), round(strength * k)))
        p.fillRect(port, beam)
        p.end()

    def _day_layer(self, icon, box, ratio) -> QPixmap:
        """A nap felőli oldal megvilágítva, ferde fénycsík és napfolt az üvegben, az ikon alakjára vágva."""
        key = (icon.cacheKey(), box.width(), box.height(), ratio)
        layer = self.days.get(key)
        if layer is not None:
            return layer
        side, color, power = self.sun
        shape = icon.pixmap(box.size(), ratio)
        layer = QPixmap(shape.size())
        layer.setDevicePixelRatio(shape.devicePixelRatio())
        layer.fill(Qt.GlobalColor.transparent)
        size = layer.deviceIndependentSize()
        w, h = size.width(), size.height()

        def ink(alpha):
            return QColor(color.red(), color.green(), color.blue(), round(255 * alpha * power))
        p = QPainter(layer)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        wash = QLinearGradient(w * (.5 + side * .45), 0, w * (.5 - side * .4), h * .95)
        for at, shade in ((0, ink(.62)), (.42, ink(.2)), (.62, QColor(0, 20, 34, 0)), (1, QColor(0, 20, 34, 74))):
            wash.setColorAt(at, shade)
        p.fillRect(QRectF(0, 0, w, h), wash)
        p.setPen(Qt.PenStyle.NoPen)
        p.save()                                             # a fénycsík dőlése és helye is a napot követi
        p.translate(w * (.5 + side * .16), h * .3)
        p.shear(-math.tan(math.radians(40 * side)), 0)
        p.setBrush(ink(.24))
        p.drawRect(QRectF(-w * .14, -h, w * .2, 2 * h))
        p.drawRect(QRectF(w * .12, -h, w * .05, 2 * h))
        p.restore()
        spot = QPointF(w * (.5 + side * .28), h * .42)
        for r, alpha in ((.12, .24), (.065, .5), (.028, 1)):
            p.setBrush(ink(alpha))
            p.drawEllipse(spot, w * r, w * r)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.drawPixmap(0, 0, shape)
        p.end()
        if len(self.days) > 400:
            self.days.clear()
        self.days[key] = layer
        return layer

    def paint_sun(self, p, icon, box, shift=QPointF()):
        """Az ikon üvegére eső fény."""
        if not self.on("fDay"):
            return
        layer = self._day_layer(icon, box, p.device().devicePixelRatioF())
        size = layer.deviceIndependentSize()
        p.drawPixmap(shift + QPointF(box.x() + (box.width() - size.width()) / 2,
                                     box.y() + (box.height() - size.height()) / 2), layer)

    def paint_day(self, p, icon, box, strip, light_text, shift=QPointF()):
        """Az ikon üvegére és a feliratra eső fény, a névsáv megrajzolása után, a szöveg előtt."""
        if not self.on("fDay"):
            return
        side, color, power = self.sun
        p.save()
        if icon is not None:
            self.paint_sun(p, icon, box, shift)
        area = QRectF(strip).adjusted(1, 1, 0, 0)
        shape = QPainterPath()
        shape.addRoundedRect(area, min(14, area.height() / 2), min(14, area.height() / 2))
        p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        p.translate(area.center().x() + side * area.width() / 2, area.top())
        reach = area.width() * .75
        p.scale(1, area.height() * 1.2 / reach)
        glare = QRadialGradient(QPointF(0, 0), reach)
        glare.setColorAt(0, QColor(color.red(), color.green(), color.blue(), round((130 if light_text else 190) * power)))
        glare.setColorAt(.8, QColor(color.red(), color.green(), color.blue(), 0))
        p.fillRect(QRectF(-2 * area.width(), -reach, 4 * area.width(), 2 * reach), glare)
        p.restore()

    # --- rajz
    @staticmethod
    def _water_rect(cell, box) -> QRect:
        width = min(cell.width(), round(box.width() * 1.48))
        height = round(width * PART[1] / PART[0])
        top = min(box.top() + round(box.height() * .7), cell.bottom() + 1 - height)
        return QRect(box.center().x() - width // 2, top, width, height)

    def paint(self, p, option, index, icon, box):
        amb, water, day = self.on("fAmb"), self.on("fCau"), self.on("fDay")
        if not amb and not water and not day:
            return
        cell, dark = option.rect, on_dark()
        p.save()
        p.setClipRect(cell, Qt.ClipOperation.IntersectClip)
        if day:                                              # az árnyék a nappal ellentétes oldalra nyúlik
            p.save()
            p.translate(box.center().x() - self.sun[0] * box.width() * .17, box.bottom() - box.height() * .03)
            p.scale(1, .2)
            shade = QRadialGradient(QPointF(0, 0), box.width() * .56)
            shade.setColorAt(0, QColor(0, 18, 30, 120))
            shade.setColorAt(1, QColor(0, 18, 30, 0))
            p.fillRect(QRectF(-box.width(), -box.width(), 2 * box.width(), 2 * box.width()), shade)
            p.restore()
        if amb:
            color = self._color(icon)
            over = bool(option.state & option.state.State_MouseOver)
            reach = min(cell.width() / 2, box.width() * .84)
            strength = (1.0 if over else .85) * (1.0 if dark else .8)
            middle, foot = box.center().y(), box.bottom() - box.height() * .04
            for y, ry, k in ((middle, box.height() * .72, .4), (foot, box.height() * .5, .92)):
                p.save()                                     # udvar az ikon körül, és erős fény a talpa alatt
                p.translate(box.center().x() + .5, y)
                p.scale(1, ry / reach)
                glow = QRadialGradient(QPointF(0, 0), reach)
                for at, part in ((0, 1.0), (.5, .72), (.78, .28), (1, 0)):
                    glow.setColorAt(at, QColor(color.red(), color.green(), color.blue(),
                                               round(255 * strength * k * part)))
                p.fillRect(QRectF(-reach, -reach, 2 * reach, 2 * reach), glow)
                p.restore()
        if water:
            key = (self.t, dark)
            if key != self.parts_key:
                self.parts, self.parts_key = water_parts(self.t, dark), key
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.setOpacity(.8 if dark else .6)
            p.drawPixmap(self._water_rect(cell, box), self.parts[index.row() % VARIANTS])
        p.restore()

    def _color(self, icon) -> QColor:
        key = icon.cacheKey()
        color = TINTS.get(key) or self.colors.get(key)
        if color is None:
            from .fajlikonok import document_icon
            if len(self.colors) > 800:
                self.colors.clear()
            zipped = key == document_icon("zip").cacheKey()
            color = self.colors[key] = QColor(CONTENT["zip"]) if zipped else icon_color(icon)
        return color

    def paint_inside(self, p, option, icon, box):
        """A derengés az ikon üvegében: a szín alulról felfelé halványul, az ikon alakjára vágva."""
        if not self.on("fAmb"):
            return
        color, ratio = self._color(icon), p.device().devicePixelRatioF()
        key = (icon.cacheKey(), box.width(), box.height(), ratio, color.rgb())
        fill = self.fills.get(key)
        if fill is None:
            fill = icon.pixmap(box.size(), ratio)
            q = QPainter(fill)
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            size = fill.deviceIndependentSize()
            light = QLinearGradient(0, size.height() * .88, 0, size.height() * .24)
            for at, alpha in ((0, 235), (.35, 150), (.7, 45), (1, 0)):
                light.setColorAt(at, QColor(color.red(), color.green(), color.blue(), alpha))
            q.fillRect(QRectF(0, 0, size.width(), size.height()), light)
            q.end()
            if len(self.fills) > 400:
                self.fills.clear()
            self.fills[key] = fill
        size = fill.deviceIndependentSize()
        p.save()
        p.setOpacity(.95 if option.state & option.state.State_MouseOver else .74)
        p.drawPixmap(QPointF(box.x() + (box.width() - size.width()) / 2, box.y() + (box.height() - size.height()) / 2), fill)
        p.restore()

    # --- mozgás
    def eventFilter(self, _obj, event):
        if event.type() == QEvent.Type.Show and not self.clock.isActive():
            self.clock.start()
            self._clock()
        if event.type() in (QEvent.Type.MouseMove, QEvent.Type.Enter, QEvent.Type.Wheel, QEvent.Type.Show):
            self.wake()
        return False

    def wake(self):
        self.until = time.monotonic() + 8
        if not self.timer.isActive() and self.on("fCau") and not felulet.quiet_motion():
            self.last = time.monotonic()
            self.timer.start(80)

    def step(self):
        now = time.monotonic()
        shown = [view for view in self.views if view.isVisible() and not view.window().isMinimized()
                 and (not view.window().windowHandle() or view.window().windowHandle().isExposed())]
        left = self.until - now
        if left <= 0 or not shown or not self.on("fCau") or felulet.quiet_motion():
            self.timer.stop()
            return
        self.t += min(.15, now - self.last) * .85 * min(1.0, left / 2)       # a végén lassulva áll meg
        self.last = now
        start = time.perf_counter()
        for view in shown:
            region = self._region(view)
            if not region.isEmpty():
                view.viewport().repaint(region)
        cost = (time.perf_counter() - start) * 1000
        self.timer.setInterval(round(min(400, max(80, cost * 6))))           # legfeljebb az idő hatoda

    def _region(self, view) -> QRegion:
        """Csak az ikonok alja változik."""
        from .fajleffektek import GlassFx
        region, size = QRegion(), view.iconSize()
        for index in GlassFx._visible_rows(view):
            cell = view.visualRect(index)
            box = QRect(0, 0, size.width(), size.height())
            box.moveCenter(cell.center())
            box.moveTop(cell.top() + 4)
            region += QRect(cell.left(), box.center().y(), cell.width(), cell.bottom() + 1 - box.center().y())
        return region

