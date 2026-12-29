"""Lapváltási effektek a bal oldalsáv belső oldalain és a jobb oldali webkártyákon.

A Slide a közös alap: az új lapra ráterített réteg. A Ferde fény és a Fényél az élő új lapot tárja fel (maszkkal), a többi
(Scene) a régi és az új lap képét mozgatja, közben az élő lap láthatatlanul vár a helyén."""

import math

from . import felulet
from PyQt6 import sip
from PyQt6.QtCore import QEasingCurve, QElapsedTimer, QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygon, QPolygonF, QRegion, QTransform
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QWidget

from .common import on_dark
from .nyelv import tr
from .prizma_inditas import smooth, snapshot


SLIDE_MS = 540
TAB_SLIDE_MS = 160
SHINE_START = 0.43
SHINE_SECONDS = 1.44
SWEEP_SECONDS = 1.5
SLANT = 0.55                     # ennyit dől a fény: lefelé haladva a magasság ekkora részével van balrább
HOLD = 0.6                       # kipróbáláskor ennyi ideig áll a mintalap, mielőtt visszatér a Beállítások
LARGE, COARSE = 3_000_000, .6    # ennyi képponttól rajzol a nehezebb effekt mozgás közben 60%-os felbontásban
THUMB = 480                      # a többi lap kis képe legfeljebb ilyen széles (képpont)
STYLE_KEY, COLOR_KEY, WEB_KEY = "glass/slide_style", "glass/slide_color", "glass/slide_web"
STYLES = (("prism", "Színszóródás"),                         # az első az alapértelmezett
          ("sweep", "Ferde fény hozza be az új lapot"), ("flip", "Üveglap-átfordítás"), ("carousel", "Üveglap-karusszel"),
          ("overview", "Áttekintő nézet"), ("edge", "Fényél húzza elő az új lapot"), ("depth", "Mélység: a régi hátralép, az új előrejön"),
          ("mirror", "Tükörfényes átváltozás"), ("radial", "Körkörös prizmasöprés"),
          ("polar", "Polarizált üveg-interferencia"), ("focus", "Elmosódik, majd az új lap élesedik ki"),
          ("colorfocus", "Színes elmosódás"), ("streaks", "Fénycsíkok"),
          ("slide", "Alulról csúszik be, utána fénysáv"))
WITH_PANES = ("carousel", "overview")                        # ezeknél a többi lap is látszik


NOWHERE = QRegion(-2, -2, 1, 1)                              # egy lapon kívüli pont: az üres maszk nem takarna semmit
HIDDEN = QWidget.RenderFlag.DrawChildren | QWidget.RenderFlag.IgnoreMask     # a láthatatlanul várakozó lap képe is teljes legyen


def mix(a, b, k):
    return a + (b - a) * k


def part(t, a, b):
    """Hol tart a mozgás a és b időpont között (0..1), lágy indulással és érkezéssel."""
    return smooth((t - a) / (b - a))


def colors():
    from .porszallas import EMBER_COLORS
    return (("ice", "Jégkék (alap)", ()), *EMBER_COLORS[1:])


class Light:
    """Az effekt fényének színe. Árnyalat nélkül jégkék; sok árnyalatnál (szivárvány) a fény mentén végigfutnak a színek."""

    def __init__(self, shades=()):
        self.tones = [QColor(shade) for shade in shades]
        self.several = len(self.tones) > 3

    def at(self, u, white=0.0, alpha=255):
        if not self.tones:
            rgb = (127, 230, 255)
        elif self.several:
            u = u % 1 * len(self.tones)
            a, b = self.tones[int(u) % len(self.tones)], self.tones[(int(u) + 1) % len(self.tones)]
            rgb = [mix(x, y, u % 1) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])]
        else:
            rgb = self.tones[0].getRgb()[:3]
        return QColor(*(round(mix(value, 255, white)) for value in rgb), max(0, min(255, round(alpha))))

    def along(self, a, b, white, alpha, shift=0.0):
        """Ecset, amely a és b között végigviszi a színeket."""
        if not self.several:
            return QBrush(self.at(0, white, alpha))
        g = QLinearGradient(a, b)
        for n in range(9):
            g.setColorAt(n / 8, self.at(n / 8 + shift, white, alpha))
        return QBrush(g)

    def beam(self, p, a, b, width, alpha, shift=0.0):
        """Ragyogó egyenes: halvány, széles udvar és fehéren izzó mag."""
        for wide, white, much in ((9, .1, .10), (4.6, .25, .20), (2.2, .5, .45), (1, .88, 1)):
            p.setPen(QPen(self.along(a, b, white, alpha * much, shift), width * wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(a, b)


class Pane:
    """Egy lap a karusszelben és az áttekintőben. pix: a kis képe, ha már járt ott a felhasználó; egyébként az ikonja és a neve látszik."""

    def __init__(self, label="", icon=None, pix=None):
        self.label, self.icon, self.pix = label, icon, pix


class Way:
    """Honnan hová megy a váltás. forward: a bal sávon lefelé. sample: kipróbáláskor az új lap képe, after: ami utána jön.
    pace: ennyiszer gyorsabb a szokásosnál."""

    def __init__(self, light=None, forward=True, panes=None, start=0, end=1, sample=None, after=None, pace=1.0):
        self.light = light or Light()
        self.forward = forward
        self.panes, self.start, self.end = panes or [Pane(), Pane()], start, end
        self.sample, self.after, self.pace = sample, after, pace


class Slide(QWidget):
    seconds = SHINE_START + SHINE_SECONDS

    def __init__(self, stack, previous, way=None):
        super().__init__(stack)
        self.stack = stack                                   # az oldalak helye, a webkártyák panelje vagy egy fájlpanel (mappavaltas.py)
        self.page = self._current()
        self.previous = previous
        self.way = way or Way()
        self.light, self.sample = self.way.light, self.way.sample
        self.resting = False
        self.elapsed = QElapsedTimer()
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.tick)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setGeometry(self._area())
        self.t = 0.0
        self.yoffset = self.height()  # A show() már az első tick előtt kirajzolhatja a lapot.
        self.prepare()
        self.show()
        self.raise_()
        stack.installEventFilter(self)
        self.elapsed.start()
        self.timer.start()
        self.tick()

    # --- hol fut: a lapok között vagy a jobb oldali webkártyánál
    def _current(self):
        return self.stack.card if hasattr(self.stack, "card") else self.stack.currentWidget()

    def _area(self):
        return self.stack.effect_area() if hasattr(self.stack, "card") else self.stack.rect()

    def prepare(self):
        """Az első kirajzolás előtti teendők."""
        if self.sample is not None:
            self.away()

    def away(self):
        """Az élő lap láthatatlanul vár a helyén, csak a képe mozog. Elvinni nem szabad: a weboldal a helye szerint kapja a hátterét."""
        self.mask(NOWHERE)

    def mask(self, region):
        """Az élő lapból csak ez a rész látszik."""
        self.page.setMask(region)
        if hasattr(self.stack, "effect_parts"):              # a fájlpanel fölött álló Meghajtók lap
            for one in self.stack.effect_parts():
                one.setMask(region.translated(self.page.mapToGlobal(QPoint()) - one.mapToGlobal(QPoint())))

    def tick(self):
        if self._current() is not self.page or not self.stack.isVisible():
            self.stop()
            return
        self.frame(self.elapsed.elapsed() * felulet.speed() * self.way.pace / 1000)

    def frame(self, t):
        if t >= self.seconds:
            if self.sample is not None and t < self.seconds + HOLD * self.way.pace:
                if not self.resting:
                    self.resting = True
                    self.update()
                return
            after = self.way.after
            self.stop()
            if after is not None:
                after()
            return
        self.t = t
        area = self._area()
        resized = self.geometry() != area
        if resized:
            self.setGeometry(area)
        self.step(resized)

    def step(self, _resized):
        self.yoffset = round(self.height() * (1 - smooth(self.t * 1000 / SLIDE_MS)))
        if self.sample is None:
            self.page.move(0, self.yoffset)
        self.update()

    def stop(self):
        self.timer.stop()
        self.stack.removeEventFilter(self)
        if not sip.isdeleted(self.page):
            self.page.clearMask()
            if hasattr(self.stack, "effect_done"):           # a fájlpanel az elrendezésében marad, nem kell a helyére tenni
                self.stack.effect_done()
            elif self._current() is self.page:
                self.page.move(self._area().topLeft())
            else:
                self.page.move(0, 0)
        if getattr(self.stack, "slide", None) is self:
            self.stack.slide = None
        self.hide()
        self.deleteLater()

    def eventFilter(self, watched, event):
        # a még nem látszó részre kattintva azonnal kész a lap, a kattintás nem vész a semmibe
        if watched is self.stack:
            through = getattr(self.stack, "effect_input", None)
            if through is not None:                          # fájlok között a kattintás rögtön érvényes is
                if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.Wheel) and self.stack.effect_hit(event):
                    self.stop()
                    through(event)
                    return True
            elif event.type() == QEvent.Type.MouseButtonPress:
                self.stop()
                return True
        return False

    def paintEvent(self, event):
        p = QPainter(self)
        if self.resting:
            p.drawPixmap(0, 0, self.sample)
        else:
            self.draw(p)
        p.end()

    def draw(self, p):
        self.paint(p)

    def paint(self, p):
        w, h = self.width(), self.height()
        if self.yoffset > 0:
            p.save()
            p.setClipRect(0, 0, w, self.yoffset)
            p.setOpacity(1 - smooth(self.t / 0.51))
            p.drawPixmap(0, self.yoffset - h, self.previous)
            p.restore()
        if self.sample is not None:
            p.drawPixmap(0, self.yoffset, self.sample)
        if self.t > SHINE_START:
            done = (self.t - SHINE_START) / SHINE_SECONDS
            x = (w + h * 0.55 + w * 0.4) * done - w * 0.2
            g = QLinearGradient(x - w * 0.15, 0, x + w * 0.15, w * 0.165)
            for pos, alpha in ((0, 0), (0.38, 15), (0.5, 68), (0.62, 28), (1, 0)):
                g.setColorAt(pos, self.light.at(done, .5, alpha * 1.3) if self.light.tones else QColor(225, 246, 255, alpha))
            p.fillRect(QRectF(self.rect()), g)


class Sweep(Slide):
    """A ferde fény balról jobbra halad: mögötte már az új lap él, előtte még a régi képe látszik."""
    seconds = SWEEP_SECONDS
    front = 0.0

    def prepare(self):
        self.curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
        self.curve.addCubicBezierSegment(QPointF(0.3, 0.2), QPointF(0.6, 0.9), QPointF(1, 1))
        self.away()

    def _band(self, left, right):
        """A fénnyel párhuzamos sáv a lap tetején mért két hely között."""
        h = self.height()
        lean = h * SLANT
        return QRegion(QPolygon([QPoint(round(left), 0), QPoint(round(right), 0),
                                 QPoint(round(right - lean), h), QPoint(round(left - lean), h)]))

    def _glow(self):
        return self.width() * 0.26, max(14.0, self.width() * 0.03)

    def step(self, resized):
        before = self.front
        lean = self.height() * SLANT
        self.front = self.curve.valueForProgress(self.t / self.seconds) * (self.width() + lean)
        if self.front >= 1 and self.sample is None:
            self.mask(self._band(-1, self.front))
        if resized:
            self.update()
            return
        tail, glow = self._glow()
        self.update(self._band(min(before, self.front) - tail - 2, max(before, self.front) + glow + 2))

    def paint(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, x = self.width(), self.height(), self.front
        lean = h * SLANT
        rest = QPainterPath()
        rest.addPolygon(QPolygonF([QPointF(x, 0), QPointF(w + lean + 1, 0), QPointF(w + 1, h), QPointF(x - lean, h)]))
        rest.closeSubpath()
        if self.sample is not None:
            p.save()
            done = QPainterPath()
            done.addPolygon(QPolygonF([QPointF(-lean - 1, 0), QPointF(x, 0), QPointF(x - lean, h), QPointF(-lean - 1, h)]))
            done.closeSubpath()
            p.setClipPath(done, Qt.ClipOperation.IntersectClip)
            p.drawPixmap(0, 0, self.sample)
            p.restore()
        p.save()
        p.setClipPath(rest, Qt.ClipOperation.IntersectClip)
        p.drawPixmap(0, 0, self.previous)
        p.restore()
        fade = 1 - part(self.t / self.seconds, 0.85, 1)
        tail, glow = self._glow()
        length = (tail + glow) / (1 + SLANT * SLANT)
        edge = tail / (tail + glow)
        drift = self.t * .2
        strips = 40 if self.light.several else 1             # szivárványnál a színek a fény mentén váltakoznak
        for n in range(strips):
            top, bottom = h * n / strips, h * (n + 1) / strips
            u = (n + .5) / strips + drift
            tones = ((127, 230, 255), (127, 230, 255), (201, 246, 255), (110, 220, 250), (70, 200, 234)) if not self.light.tones else \
                [self.light.at(u, white).getRgb()[:3] for white in (.25, .25, .6, .2, 0)]
            g = QLinearGradient(x - tail, 0, x - tail + length, length * SLANT)
            for pos, tone, alpha in zip((0, edge * 0.45, edge, edge + (1 - edge) * 0.3, 1), tones, (0, 20, 120, 60, 0)):
                g.setColorAt(pos, QColor(*tone, round(alpha * fade)))
            area = QRectF(self.rect()) if strips == 1 else \
                QRectF(QRect(QPoint(int(x - tail - bottom * SLANT) - 1, round(top)), QPoint(int(x + glow - top * SLANT) + 1, round(bottom) - 1)))
            p.fillRect(area, g)
        a, b = QPointF(x, 0), QPointF(x - lean, h)
        p.setPen(QPen(self.light.along(a, b, .8, 245 * fade, drift) if self.light.tones else QColor(242, 254, 255, round(245 * fade)), 2.6))
        p.drawLine(a, b)


class Edge(Slide):
    """Vízszintes üvegél: a bal sávon lefelé haladva alulról fölfelé, visszafelé fölülről húzza elő az új lapot."""
    seconds = 1.0
    front = 0.0                                              # ennyi látszik már az új lapból (képpont)

    def prepare(self):
        self.away()

    def _new(self):
        w, h, front = self.width(), self.height(), round(self.front)
        return QRect(0, h - front, w, front) if self.way.forward else QRect(0, 0, w, front)

    def step(self, resized):
        before, h = self.front, self.height()
        self.front = h * smooth(self.t / self.seconds)
        if self.front >= 1 and self.sample is None:
            self.mask(QRegion(self._new()))
        if resized:
            self.update()
            return
        low, high = min(before, self.front) - 130, max(before, self.front) + 40
        self.update(QRect(0, int(h - high if self.way.forward else low), self.width(), int(high - low) + 2))

    def paint(self, p):
        w, h, new = self.width(), self.height(), self._new()
        if self.sample is not None:
            p.save()
            p.setClipRect(new)
            p.drawPixmap(0, 0, self.sample)
            p.restore()
        p.save()
        p.setClipRect(QRect(0, 0, w, new.top()) if self.way.forward else QRect(0, new.height(), w, h - new.height()))
        p.drawPixmap(0, 0, self.previous)
        p.restore()
        fade = min(1, self.t / .08) * (1 - part(self.t / self.seconds, .82, 1))
        y = h - self.front if self.way.forward else self.front
        back = 120 if self.way.forward else -120             # az üvegél fénye az új lapra esik
        drift, slots = self.t * .3, 24 if self.light.several else 1
        for n in range(slots):
            g = QLinearGradient(0, y, 0, y + back)
            for pos, white, alpha in ((0, .55, 120), (.16, .3, 62), (.5, .1, 22), (1, 0, 0)):
                g.setColorAt(pos, self.light.at((n + .5) / slots + drift, white, alpha * fade))
            left, right = round(w * n / slots), round(w * (n + 1) / slots)
            p.fillRect(QRectF(left, min(y, y + back), right - left, abs(back)), g)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.light.beam(p, QPointF(0, y), QPointF(w, y), 2.6, 245 * fade, drift)


class Scene(Slide):
    """A régi és az új lap képe mozog. Az élő lap addig láthatatlanul vár, a végén pontosan a képe helyén tűnik elő."""
    heavy = False                                            # sok pontot mozgat: nagy lapon mozgás közben kisebb felbontásban rajzol
    FRESH = .22                                              # ennyi időnként újra lefényképezi az új lapot, amíg egy weboldal kirajzolódik

    def prepare(self):
        self.web = self.sample is None and (isinstance(self.page, QWebEngineView) or self.page.findChild(QWebEngineView) is not None)
        self.taken, self.shots, self.corners, self.small = 0.0, 0, {}, None
        self._take()
        self.away()

    def _take(self):
        self.old = self._fit(self.previous)
        self._shoot()

    def _shoot(self):
        """Az új lap képe. blank: a weboldal még nem rajzolódott ki, addig a karusszelben a neve látszik."""
        picture = getattr(self.stack, "effect_picture", None)
        self.state = self.stack.effect_state() if picture is not None else None
        self.new = self._fit(self.sample if self.sample is not None else picture() if picture is not None else snapshot(self.page, HIDDEN))
        self.taken, self.shots = self.t, self.shots + 1
        small = self.new.scaled(16, 16).toImage() if self.web else None
        self.blank = small is not None and sum(small.pixelColor(x, y).alpha() > 200 for x in range(2, 16) for y in range(4, 16)) < 20

    def _fit(self, pix):
        """A lap képe a mostani méretben: a Kezdőlap szélesebb a többinél."""
        dpr = pix.devicePixelRatio()
        if pix.size() == self.size() * dpr:
            return pix
        out = QPixmap(self.size() * dpr)
        out.setDevicePixelRatio(dpr)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.drawPixmap(0, 0, pix)
        p.end()
        return out

    def step(self, resized):
        if resized:
            self._take()
        elif self.sample is None and self.shots < (6 if self.web else getattr(self.stack, "effect_shots", 2)) and self.t - self.taken >= self.FRESH:
            if self.state is None or self.state != self.stack.effect_state():
                self._shoot()
            else:
                self.taken = self.t
        self.update()

    def draw(self, p):
        w, h, done = self.width(), self.height(), self.t / self.seconds
        if not self.heavy or w * h * self.devicePixelRatioF() ** 2 < LARGE or not .12 < done < .88:
            self.paint(p)
            return
        size = (self.size() * self.devicePixelRatioF() * COARSE)
        if self.small is None or self.small.size() != size:
            self.small = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        self.small.fill(0)
        q = QPainter(self.small)
        q.setFont(self.font())
        q.scale(size.width() / w, size.height() / h)
        self.paint(q)
        q.end()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(0, 0, w, h), self.small, QRectF(self.small.rect()))

    def _place(self, x=0.0, y=0.0, scale=1.0, angle=0.0):
        """A lap helye a térben: középtől mért eltolás, méret és elfordulás a függőleges tengely körül. Élével felénk: None."""
        w, h = self.width(), self.height()
        if abs(angle) < .05:
            return QTransform(scale, 0, 0, scale, w / 2 + x - w / 2 * scale, h / 2 + y - h / 2 * scale)
        turn, far, corners = math.radians(angle), 3.2 * w, []
        if abs(math.cos(turn)) < .015:
            return None
        for cx, cy in ((-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5)):
            near = far / (far + cx * w * math.sin(turn) * scale)
            corners.append(QPointF(w / 2 + (x + cx * w * math.cos(turn) * scale) * near, h / 2 + (y + cy * h * scale) * near))
        flat = QPolygonF([QPointF(0, 0), QPointF(w, 0), QPointF(w, h), QPointF(0, h)])
        where = QTransform()
        return where if QTransform.quadToQuad(flat, QPolygonF(corners), where) else None

    def _pane(self, p, where, pix, glass=0.0, opacity=1.0, focus=0.0, shine=None, pane=None):
        """Egy üveglap. glass: mennyire üveg (0: maga a lap), focus: a körvonal ragyogása, shine: hol csillan meg (0..1)."""
        if where is None or opacity < .01:
            return
        w, h = self.width(), self.height()
        size = max(.05, math.hypot(where.m11(), where.m12()))
        flat = QPainterPath()
        flat.addRoundedRect(QRectF(0, 0, w, h).adjusted(1, 1, -1, -1), 16 / size, 16 / size)
        # Csak a lap képe van térben döntve; az üveg, a csillanás és a körvonal a már kivetített alakon síkban rajzolódik, az sokkal gyorsabb.
        shape = where.map(flat)
        a, b = where.map(QPointF(0, 0)), where.map(QPointF(w, h))
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if glass > 0:
            g = QLinearGradient(a, where.map(QPointF(w * .7, h)))
            dark = on_dark()
            for pos, dim, bright in ((0, (190, 235, 250, 84), (255, 255, 255, 190)), (.35, (34, 92, 122, 120), (232, 245, 250, 170)),
                                     (1, (14, 46, 74, 168), (205, 228, 238, 170))):
                g.setColorAt(pos, QColor(*(dim if dark else bright)))
            p.setOpacity(opacity * glass)
            p.fillPath(shape, g)
        p.setOpacity(opacity)
        if pix is not None or pane is not None:
            p.save()
            if glass > 0 and pix is not None and self._solid(pix):
                p.setClipPath(shape, Qt.ClipOperation.IntersectClip)           # a fehér weboldal sarka is kerek legyen
            p.setTransform(where, True)
            if pix is not None:
                p.drawPixmap(QRectF(0, 0, w, h), pix, QRectF(pix.rect()))
            else:
                self._title(p, pane, size)
            p.restore()
        if glass > 0:
            p.setOpacity(opacity * glass)
            if shine is not None:
                x = mix(-.3, 1.3, shine) * w
                left, right = where.map(QPointF(x - w * .16, 0)), where.map(QPointF(x + w * .16, w * .13))
                g = QLinearGradient(left, right)
                for pos, alpha in ((0, 0), (.36, 14), (.5, 96), (.6, 26), (1, 0)):
                    g.setColorAt(pos, self.light.at(shine, .75, alpha))
                # csak a csillanás ferde sávját tölti ki, nem az egész lapot
                start, wide, lean = x - w * .16, w * .3728, h * .40625
                corners = [(max(0.0, min(w, at)), y) for at, y in ((start, 0), (start + wide, 0), (start + wide - lean, h), (start - lean, h))]
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawPolygon(QPolygonF([where.map(QPointF(*corner)) for corner in corners]))
            p.setBrush(Qt.BrushStyle.NoBrush)
            if focus > .04:
                for wide, alpha in ((18, 42), (7, 110)):
                    p.setPen(QPen(self.light.along(a, b, .2, alpha * focus, self.t * .3), wide))
                    p.drawPath(shape)
            p.setPen(QPen(self.light.along(a, b, mix(.55, .85, focus), mix(150, 250, focus), self.t * .3), 2))
            p.drawPath(shape)
        p.restore()

    def _solid(self, pix):
        """Átlátszatlan-e a kép sarka (weboldal). A Kapocs saját lapjai áttetszőek, azokat nem kell körbevágni."""
        key = pix.cacheKey()
        if key not in self.corners:
            self.corners[key] = pix.copy(pix.width() - 3, pix.height() - 3, 1, 1).toImage().pixelColor(0, 0).alpha() > 200
        return self.corners[key]

    def _title(self, p, pane, size):
        w, h = self.width(), self.height()
        side = min(w, h) * .26
        if pane.icon is not None and not pane.icon.isNull():
            ratio = self.devicePixelRatioF()
            pix = pane.icon.pixmap(round(side * size * ratio) or 1, round(side * size * ratio) or 1)
            p.drawPixmap(QRectF((w - side) / 2, h * .46 - side / 2, side, side), pix, QRectF(pix.rect()))
        font = self.font()
        font.setPixelSize(max(1, round(17 / size)))
        p.setFont(font)
        p.setPen(self.palette().windowText().color())
        p.drawText(QRectF(0, h * .46 + side * .62, w, h * .3), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, pane.label)

    def _picture(self, n):
        way = self.way
        if n == way.end and not self.blank:
            return self.new
        return self.old if n == way.start else way.panes[n].pix


class Flip(Scene):
    """A lap megfordul a függőleges tengelye körül: a hátoldalán az új lap van. Félúton az élével néz felénk, és felfénylik."""
    seconds, heavy = 1.2, True

    def paint(self, p):
        k = smooth(self.t / self.seconds)
        angle, high = 180 * k, math.sin(math.pi * k)
        way = 1 if self.way.forward else -1
        scale, glass = 1 - .17 * high, min(1.0, 2.4 * high)
        first = angle < 90
        self._pane(p, self._place(scale=scale, angle=way * (angle if first else angle - 180)), self.old if first else self.new,
                   glass, focus=high ** 3, shine=k if way > 0 else 1 - k)
        light = max(0.0, 1 - abs(math.cos(math.radians(angle))) / .3) ** 2
        if light > .01:
            w, h = self.width(), self.height()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            half = h / 2 * scale
            self.light.beam(p, QPointF(w / 2, h / 2 - half), QPointF(w / 2, h / 2 + half), 5, 250 * light, self.t * .3)


class Carousel(Scene):
    """Üveglapok sora a térben: a mostani hátralép közéjük, a sor elgördül az új lapig, az pedig előrejön."""
    seconds, heavy = 1.6, True

    def paint(self, p):
        w, h, T, way = self.width(), self.height(), self.seconds, self.way
        s = part(self.t, 0, T * .27) * (1 - part(self.t, T * .72, T))
        centre = mix(way.start, way.end, part(self.t, T * .16, T * .8))
        order = sorted(range(len(way.panes)), key=lambda n: -abs(n - centre))
        for n in order:
            off = n - centre
            near, far = max(-1.0, min(1.0, off)), abs(off)
            if far > 3.6:
                continue
            x = (near * .36 + (off - near) * .13) * w * mix(1.9, 1, s)
            scale = mix(1, .62 - .10 * abs(near) - .035 * max(0.0, far - 1), s)
            shown = 1.0 if far < .5 else s * max(0.0, 1 - max(0.0, far - 1) * .36)
            self._pane(p, self._place(x, 0, scale, 46 * near * s), self._picture(n), s, shown,
                       focus=s * max(0.0, 1 - far * 1.6), shine=.5 + off * .35, pane=way.panes[n])
        if s > .02:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            count = len(way.panes)
            for n in range(count):
                here = max(0.0, 1 - abs(n - centre))
                p.setBrush(self.light.at(n / count, mix(.6, .9, here), mix(90, 250, here) * s))
                p.drawEllipse(QPointF(w / 2 + (n - (count - 1) / 2) * 20, h - 22), 4 + here * 1.5, 4 + here * 1.5)


class Overview(Scene):
    """Áttekintő: minden lap kis üveglapként látszik, a választott felragyog, majd kinyílik."""
    seconds = 1.9

    def _spot(self, n):
        count = len(self.way.panes)
        cols = 2 if count <= 4 else 3
        rows = -(-count // cols)
        row, col = divmod(n, cols)
        wide = min(cols, count - row * cols)                 # a hiányos utolsó sor középre kerül
        step = .47 if cols == 2 else .325
        return (col - (wide - 1) / 2) * step * self.width(), (row - (rows - 1) / 2) * step * self.height(), step * .9

    def paint(self, p):
        T, way = self.seconds, self.way
        out, back = part(self.t, 0, T * .25), part(self.t, T * .72, T)
        for n in sorted(range(len(way.panes)), key=lambda n: (n == way.start) + 2 * (n == way.end)):
            x, y, size = self._spot(n)
            if n == way.end and back > 0:
                self._pane(p, self._place(x * (1 - back), y * (1 - back), mix(size, 1, back)), self.new, 1 - back, focus=1 - back)
            elif n == way.start:
                self._pane(p, self._place(x * out, y * out, mix(1, size, out)), self.old, min(1.0, out * 1.4), 1 - back)
            else:
                come = part(self.t, T * (.07 + .02 * n), T * (.25 + .02 * n))
                glow = part(self.t, T * .42, T * .56) if n == way.end else 0
                self._pane(p, self._place(x, y, size * mix(.7, 1, come) * (1 + .06 * glow)), self._picture(n), 1, come * (1 - back),
                           focus=glow, pane=way.panes[n])


class Depth(Scene):
    """A régi lap hátralép és elhalványul, az új közelről ereszkedik a helyére."""
    seconds, heavy = .9, True

    def paint(self, p):
        T, way = self.seconds, 1 if self.way.forward else -1
        gone, come = part(self.t, 0, T * .62), part(self.t, T * .2, T)
        self._pane(p, self._place(scale=1 - .12 * gone), self.old, min(1.0, gone * 3), 1 - gone, focus=.5 * gone)
        self._pane(p, self._place(0, way * .06 * self.height() * (1 - come), 1 + .07 * (1 - come)), self.new, 1 - come, come,
                   focus=1 - come, shine=come if way > 0 else 1 - come)


EFFECTS = {"sweep": Sweep, "flip": Flip, "carousel": Carousel, "overview": Overview, "edge": Edge, "depth": Depth, "slide": Slide}


def slide_style(settings):
    style = settings.value(STYLE_KEY, STYLES[0][0])
    return style if style in EFFECTS else STYLES[0][0]


def slide_light(settings):
    from .porszallas import tones
    return Light(tones(str(settings.value(COLOR_KEY, "") or "")))


def slides_enabled(settings):
    from .profil import active
    return (active(settings) != "eco" and settings.value("glass/slide_pages", True, type=bool)
            and not settings.value("glass/reduced", False, type=bool))


def _drive_view(win):
    """A meghajtólista és a meghajtók ugyanazon a lapon osztoznak."""
    files = getattr(win, "files_page", None)
    if files is None or win.stack.currentWidget() is not files:
        return None
    if files.drive_picker.isVisible():
        return ("list",)
    drive = files.pane().drive
    return ("drive", drive.key if drive is not None else None)


def _spot(win):
    """Melyik ikonhoz tartozik a bal sávon az, ami most látszik (a gombcsoport száma)."""
    view = _drive_view(win)
    if view is not None and view[0] == "drive":
        return next((n for n, drive in win.drive_ids.items() if drive.key == view[1]), win.files_index)
    return win.stack.currentIndex()


def _icons(win):
    """A bal sáv látható ikonjai fentről lefelé: (szám, gomb)."""
    buttons = [button for button in win.group.buttons() if not button.isHidden()]
    buttons.sort(key=lambda button: button.mapTo(win.side, QPoint()).y())
    return [(win.group.id(button), button) for button in buttons]


def _near(count, start, end, most):
    """Legfeljebb most darab hely: a két végpont, ami közte van, és a szomszédjaik."""
    low, high = min(start, end), max(start, end)
    between = list(range(low + 1, high))
    keep = max(0, most - 2 - min(2, count - (high - low + 1)))
    if len(between) > keep:                                  # hosszú útnál egyenletesen kihagy közülük
        between = [between[round((n + .5) * len(between) / keep - .5)] for n in range(keep)] if keep else []
    chosen = {start, end, *between}
    for step in range(1, count):
        for n in (low - step, high + step):
            if 0 <= n < count and len(chosen) < most:
                chosen.add(n)
    return sorted(chosen)


def _way(win, style, start, end, light, **more):
    icons = _icons(win)
    ids = [n for n, _button in icons]
    a, b = (ids.index(n) if n in ids else len(ids) for n in (start, end))        # ami nincs a sávon (Beállítások), az a végén van
    way = Way(light, b >= a, **more)
    if style in WITH_PANES:
        thumbs = getattr(win.stack, "thumbs", {})
        panes = [Pane(button.text_label().split("  ")[0], button.icon(), thumbs.get(_thumb_key(win, n))) for n, button in icons]
        panes.append(Pane())
        if a == b:
            b = a + 1 if a + 1 < len(panes) else a - 1
        chosen = [n for n in _near(len(panes), a, b, 6 if style == "overview" else 7) if n < len(ids) or n in (a, b)]
        way.panes, way.start, way.end = [panes[n] for n in chosen], chosen.index(a), chosen.index(b)
    return way


def _thumb_key(win, n):
    drive = win.drive_ids.get(n)
    return ("drive", drive.key) if drive is not None else n


def _remember(win, n, pix):
    """A most elhagyott lap kis képe: a karusszelben és az áttekintőben legközelebb így látszik. Csak a memóriában van meg."""
    if not hasattr(win.stack, "thumbs"):
        win.stack.thumbs = {}
    if pix.width() > THUMB:
        pix = pix.scaledToWidth(THUMB, Qt.TransformationMode.SmoothTransformation)
        pix.setDevicePixelRatio(1)
    win.stack.thumbs[_thumb_key(win, n)] = pix


def select_side(win, index):
    stack = win.stack
    if getattr(stack, "slide", None):
        stack.slide.stop()
    enabled = (
        not (index == win.home_index == stack.currentIndex())
        and stack.isVisible()
        and not win.ctrl.locked
        and slides_enabled(win.settings)
    )
    old = stack.currentWidget()
    outgoing = snapshot(old) if enabled and old is not None else None
    previous_view = _drive_view(win) if outgoing is not None else None
    start = _spot(win) if outgoing is not None else None
    win.select(win.first_send_index() if index == win.remote_index else index)
    if outgoing is None or win.ctrl.locked:
        return
    files = getattr(win, "files_page", None)
    if stack.currentWidget() is old is files and files.pane().slide is not None:
        return                                               # a meghajtók között a saját effektjük fut (mappavaltas.py)
    if stack.currentWidget() is not old or previous_view != _drive_view(win):
        style = slide_style(win.settings)
        way = _way(win, style, start, _spot(win), slide_light(win.settings))
        if style in WITH_PANES:
            _remember(win, start, outgoing)
        else:
            stack.thumbs = {}
        stack.slide = EFFECTS[style](stack, outgoing, way)


def switch_card(panel, outgoing, cards, before):
    """A jobb oldali webkártya váltása ugyanazzal az effekttel. Igaz, ha elindult. outgoing: a régi kártya képe."""
    settings = panel.owner.settings
    style = slide_style(settings)
    if outgoing is None or style == "slide" or not settings.value(WEB_KEY, True, type=bool):
        return False
    ids = [cid for cid, _title in cards]
    if before not in ids or panel.selected not in ids or before == panel.selected:
        return False
    start, end = ids.index(before), ids.index(panel.selected)
    chosen = _near(len(ids), start, end, 6 if style == "overview" else 7)
    way = Way(slide_light(settings), end > start, [Pane(cards[n][1]) for n in chosen], chosen.index(start), chosen.index(end))
    panel.slide = EFFECTS[style](panel, outgoing, way)
    return True


# ---------------------------------------------------------------- kipróbálás a Beállításokból
def sample_page(widget, size):
    """Mintalap a kipróbáláshoz, a lapok üvegkártyáival."""
    dpr = widget.devicePixelRatioF()
    pix = QPixmap(size * dpr)
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    w, h, gap = size.width(), size.height(), 12
    ink = widget.palette().windowText().color()
    glass = QColor(20, 62, 92, 190) if on_dark() else QColor(255, 255, 255, 190)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    def card(x, y, wide, high):
        p.setPen(QPen(QColor(200, 240, 250, 120), 1.2))
        p.setBrush(glass)
        p.drawRoundedRect(QRectF(x, y, wide, high), 14, 14)

    def line(x, y, wide, alpha):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ink.red(), ink.green(), ink.blue(), alpha))
        p.drawRoundedRect(QRectF(x, y, wide, 9), 4.5, 4.5)

    top = max(80.0, h * .1)
    card(gap, gap, w - 2 * gap, top)
    font = widget.font()
    font.setPixelSize(max(16, round(top * .32)))
    font.setBold(True)
    p.setFont(font)
    p.setPen(ink)
    p.drawText(QRectF(gap * 3, gap, w - 6 * gap, top), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, tr("Mintalap"))
    cols, rows = (3, 2) if w > h * 1.4 else (2, 3)
    wide, high = (w - gap * (cols + 1)) / cols, (h - top - gap * (rows + 2)) / rows
    for n in range(cols * rows):
        x, y = gap + n % cols * (wide + gap), top + 2 * gap + n // cols * (high + gap)
        card(x, y, wide, high)
        line(x + 20, y + 22, wide * .45, 210)
        for row in range(max(0, int((high - 70) / 26))):
            line(x + 20, y + 54 + row * 26, wide * (.72 - .13 * ((row + n) % 4)), 80)
    p.end()
    return pix


def try_effect(win, style, shades, pace=1.0):
    """A Beállítások Kipróbálás gombja: a választott effekttel egy mintalapra vált, majd vissza. Semmit nem ment, és nem lapoz el."""
    stack = win.stack
    if getattr(stack, "slide", None):
        stack.slide.stop()
    if stack.currentWidget() is not win.settings_page or not stack.isVisible() or win.ctrl.locked:
        return False
    effect, light = EFFECTS[style], Light(shades)
    here, home = snapshot(win.settings_page), win.home_index
    minta = sample_page(win.settings_page, stack.size())

    def back():
        if stack.currentWidget() is win.settings_page and stack.isVisible():
            stack.slide = effect(stack, minta, _way(win, style, home, win.settings_index, light, pace=pace))

    stack.slide = effect(stack, here, _way(win, style, win.settings_index, home, light, sample=minta, after=back, pace=pace))
    return True


from . import prizmavaltas  # noqa: E402,F401  – a végén: a fentiekre épül, és az EFFECTS-be jegyzi be a fénytöréses effekteket
