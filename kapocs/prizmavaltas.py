"""Fénytörésre épülő lapváltási effektek: prizmás színszóródás, tükörfényes átváltozás, körkörös prizmasöprés, polarizált üveg.

A közös alapjuk az oldalvaltas.py; ez a modul a végén oda jegyzi be magát (EFFECTS)."""

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QConicalGradient, QGradient, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
                         QRadialGradient, QTransform)

from .oldalvaltas import EFFECTS, LARGE, Scene, mix, part

SPECTRUM = tuple(QColor(code) for code in ("#ff3048", "#ff9a2e", "#f4e04a", "#3fe08a", "#35c8ff", "#5a6cff", "#b04dff"))
PLUS = QPainter.CompositionMode.CompositionMode_Plus         # fény: hozzáadódik ahhoz, ami alatta van


def hues(light):
    """A megtört fény színei. Alapból és szivárványnál a teljes színkép; egy választott színnél annak az árnyalatai."""
    if light.tones and not light.several:
        return [light.at(0, white) for white in (0, .2, .4, .6, .4, .2, 0)]
    return list(SPECTRUM)


def faded(color, alpha):
    return QColor(color.red(), color.green(), color.blue(), max(0, min(255, round(alpha))))


class Glass(Scene):
    """A lap a helyén marad, csak az üvege változik."""

    def shape(self):
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.width(), self.height()).adjusted(1, 1, -1, -1), 16, 16)
        return path

    def rim(self, p, shape, much, shine):
        """Felragyogó körvonal és egy ferdén átvonuló csillanás."""
        if much < .02:
            return
        w, h = self.width(), self.height()
        x = mix(-.3, 1.3, shine) * w
        g = QLinearGradient(x - w * .13, 0, x + w * .13, w * .1)
        for pos, alpha in ((0, 0), (.4, 22), (.5, 130), (.58, 34), (1, 0)):
            g.setColorAt(pos, self.light.at(shine, .8, alpha * much))
        reach, lean = w * .2, h * .4
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawPolygon(QPolygonF([QPointF(max(0.0, min(w, at)), y) for at, y in
                                 ((x - reach, 0), (x + reach + lean, 0), (x + reach, h), (x - reach - lean, h))]))
        p.setBrush(Qt.BrushStyle.NoBrush)
        a, b = QPointF(0, 0), QPointF(w, h)
        for wide, white, alpha in ((16, .2, 40), (6, .4, 100), (2, .85, 240)):
            p.setPen(QPen(self.light.along(a, b, white, alpha * much, self.t * .3), wide))
            p.drawPath(shape)

    def lay(self, p, pix, opacity):
        if opacity > .004:
            p.setOpacity(min(1.0, opacity))
            p.drawPixmap(0, 0, pix)
            p.setOpacity(1)


class Prism(Glass):
    """A régi lap színeire bomlik, a sugarak szétnyílnak, majd az új lapba fókuszálódnak."""
    seconds = 1.4

    def _take(self):
        self.split = {}
        super()._take()

    def tints(self):
        """Vörös, zöld és kék: fedésben pontosan a lap eredeti színeit adják ki. Választott színnél annak három árnyalata."""
        if self.light.tones and not self.light.several:
            return [QColor(*(value * 5 // 12 for value in self.light.at(0, white).getRgb()[:3])) for white in (0, .35, .7)]
        return [QColor(255, 0, 0), QColor(0, 255, 0), QColor(0, 0, 255)]

    def _ghosts(self, pix):
        """A lap három színre bontott, fél méretű képe."""
        key = pix.cacheKey()
        if key not in self.split:
            if len(self.split) > 2:
                self.split.clear()
            # fekete alapon: ami a lapon átlátszó, az a fényhez semmit nem ad hozzá
            small = QImage(max(1, self.width() // 2), max(1, self.height() // 2), QImage.Format.Format_RGB32)
            small.fill(0)
            q = QPainter(small)
            q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            q.drawPixmap(QRectF(small.rect()), pix, QRectF(pix.rect()))
            q.end()
            images = []
            for tone in self.tints():
                image = QImage(small)
                q = QPainter(image)
                q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
                q.fillRect(image.rect(), tone)
                q.end()
                images.append(image)
            self.split[key] = images
        return self.split[key]

    def paint(self, p):
        w, h, k, way = self.width(), self.height(), self.t / self.seconds, 1 if self.way.forward else -1
        out, back = part(k, 0, .52), 1 - part(k, .46, 1)
        self.lay(p, self.old, 1 - part(k, .02, .24))
        self.lay(p, self.new, part(k, .74, .98))
        # a színekre bontott képek fél méretű rétegen adódnak össze, és egyszerre kerülnek a lapra
        size = self._ghosts(self.old)[0].size()
        if self.small is None or self.small.size() != size:
            self.small = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        self.small.fill(0)
        q = QPainter(self.small)
        q.setCompositionMode(PLUS)
        for pix, apart, much, side in ((self.old, out, part(k, .02, .2) * (1 - part(k, .38, .62)), 1),
                                       (self.new, back, part(k, .38, .62) * (1 - part(k, .78, .98)), -1)):
            if much < .01:
                continue
            q.setOpacity(much)
            for n, image in enumerate(self._ghosts(pix)):
                away = n - 1
                q.drawImage(QPointF(way * (away * .035 + side * .02) * apart * size.width(), away * .012 * apart * size.height()), image)
        q.end()
        p.save()
        p.setCompositionMode(PLUS)
        p.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing)
        p.drawImage(QRectF(0, 0, w, h), self.small, QRectF(self.small.rect()))
        burst = min(out, back) * math.sin(math.pi * min(1.0, k)) ** .5
        if burst > .01:
            tones = hues(self.light)
            start = QPointF(0 if way > 0 else w, h / 2)
            wide = math.degrees(math.atan2(h * .62 * burst, w))      # ennyi fokra nyílik szét a legyező a két oldalán
            g = QConicalGradient(start, (0 if way > 0 else 180) - wide)
            g.setColorAt(0, faded(tones[-1], 0))
            for n, tone in enumerate(tones):
                g.setColorAt((n + 1) / (len(tones) + 1) * 2 * wide / 360, faded(tone, 112 * burst))
            g.setColorAt(2 * wide / 360, faded(tones[-1], 0))
            g.setColorAt(1, faded(tones[-1], 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)      # fehér lapon is színes maradjon, ne égjen ki
            end = w if way > 0 else 0
            p.drawPolygon(QPolygonF([start, QPointF(end, h * (.5 - .62 * burst)), QPointF(end, h * (.5 + .62 * burst))]))
            p.setBrush(Qt.BrushStyle.NoBrush)
            outline = self.shape()
            for n, tone in enumerate(tones):                 # az üveg széle is színekre válik szét
                away = (n - 3) / 3
                p.setPen(QPen(faded(tone, 190 * burst), 3))
                p.drawPath(outline.translated(away * .022 * w * burst, away * .008 * h * burst))
        p.restore()


class Mirror(Glass):
    """Az üveg egy pillanatra tükörré válik, és a tükörkép az új lap tartalmába tűnik át."""
    seconds = 1.3
    STEEL = ((0, 232), (.16, 128), (.31, 250), (.46, 160), (.6, 226), (.78, 112), (1, 232))

    def _shoot(self):
        super()._shoot()
        # a tükörkép elmosódott: erősen lekicsinyítve, majd rajzoláskor simítva visszanagyítva
        far = self.new.toImage().scaled(max(2, self.width() // 14), max(2, self.height() // 14), Qt.AspectRatioMode.IgnoreAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation)
        far.setDevicePixelRatio(1)
        self.image, self.mirrored = far, far.transformed(QTransform.fromScale(-1, 1))

    def paint(self, p):
        w, h, k = self.width(), self.height(), self.t / self.seconds
        much = part(k, 0, .36) * (1 - part(k, .56, 1))
        self.lay(p, self.old, 1 - part(k, .26, .46))
        self.lay(p, self.new, part(k, .44, .72))
        p.save()
        p.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing)
        shape = self.shape()
        glide = k * w * .9 * (1 if self.way.forward else -1)
        g = QLinearGradient(glide, 0, glide + w * .8, h * .55)
        g.setSpread(QGradient.Spread.RepeatSpread)
        for pos, bright in self.STEEL:
            tone = self.light.at(pos, .55)
            g.setColorAt(pos, QColor(*(round(mix(bright, value * bright / 255, .5 if self.light.tones else .28)) for value in tone.getRgb()[:3])))
        p.setOpacity(.93 * much)
        p.fillPath(shape, g)
        turn = part(k, .4, .74)                              # a tükörkép közben a helyes állásába fordul át
        for image, opacity in ((self.mirrored, 1 - turn), (self.image, turn)):
            if opacity * much > .01:
                p.setOpacity(.5 * much * opacity)
                p.drawImage(QRectF(0, 0, w, h), image, QRectF(image.rect()))
        p.setOpacity(1)
        self.rim(p, shape, much, k if self.way.forward else 1 - k)
        p.restore()


class Radial(Scene):
    """Prizmás fénysugár fordul körbe a lap közepén, mint egy forgó kristály. Mögötte már az új lap látszik."""
    seconds = 1.6
    START = -62.0                                            # innen indul a sugár (fok, a vízszintestől az óramutató járása szerint)
    TAIL, AHEAD = 46, 9                                      # ennyi fokon szóródik szét mögötte és dereng előtte a fény
    turned = 0.0

    def _wedges(self, a, b):
        """A két szemközti körcikk a és b fok között."""
        cx, cy, far = self.width() / 2, self.height() / 2, math.hypot(self.width(), self.height())
        steps = max(1, math.ceil((b - a) / 30))
        out = []
        for half in (0, 180):
            points = [QPointF(cx, cy)]
            for n in range(steps + 1):
                angle = math.radians(a + (b - a) * n / steps + half)
                points.append(QPointF(cx + far * 1.2 * math.cos(angle), cy + far * 1.2 * math.sin(angle)))
            out.append(QPolygonF(points))
        return out

    def _span(self):
        side = 1 if self.way.forward else -1
        return side, self.START * side

    def _between(self, a, b):
        """A sugár által a és b fokos elfordulás között súrolt rész; visszafelé lapozva tükrözve."""
        side, start = self._span()
        return self._wedges(*sorted((start + side * a, start + side * b)))

    def step(self, resized):
        k = self.t / self.seconds
        self.turned = 180 * (.35 * k + .65 * part(k, 0, 1))
        super().step(resized)

    def _part(self, p, pix, a, b):
        """A lap képéből csak a két körcikk; mintázott kitöltésként sokkal gyorsabb, mint kivágással."""
        brush = QBrush(pix)
        brush.setTransform(QTransform.fromScale(1 / pix.devicePixelRatio(), 1 / pix.devicePixelRatio()))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brush)
        for wedge in self._between(a, b):
            p.drawPolygon(wedge)

    def paint(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, k = self.width(), self.height(), self.t / self.seconds
        if self.turned > 179.9:
            p.drawPixmap(0, 0, self.new)
        else:
            self._part(p, self.old, self.turned, 180)
            if self.turned > .1:
                self._part(p, self.new, 0, self.turned)
        fade = min(1.0, k / .06) * (1 - part(k, .86, 1))
        if fade < .01:
            return
        side, start = self._span()
        far, tones = math.hypot(w, h) * .6, hues(self.light)
        tail = min(self.TAIL, self.turned + 4)
        g = QConicalGradient(0, 0, 0)                        # az állása a sugárhoz képest, az óramutatóval szemben
        g.setColorAt(0, faded(QColor("white"), 170 * fade))
        for n, tone in enumerate(tones):
            g.setColorAt((n + .6) / len(tones) * tail / 360, faded(tone, mix(165, 45, n / (len(tones) - 1)) * fade))
        g.setColorAt(tail * 1.12 / 360, faded(tones[-1], 0))
        g.setColorAt(1 - self.AHEAD / 360, faded(tones[0], 0))
        g.setColorAt(1, faded(QColor("white"), 90 * fade))
        fan = QPolygonF([QPointF(0, 0)] + [QPointF(far * 1.25 * math.cos(math.radians(angle)), far * 1.25 * math.sin(math.radians(angle)))
                                           for angle in (self.AHEAD, 0, -tail * .4, -tail * .8, -tail * 1.12)])
        turn = QTransform().translate(w / 2, h / 2).rotate(start + side * self.turned).scale(1, side)      # visszafelé tükrözve
        large = w * h > LARGE                                # széles lapon a puha fény fél méretű rétegre kerül
        q = p
        if large:
            layer = QImage(w // 2, h // 2, QImage.Format.Format_ARGB32_Premultiplied)
            layer.fill(0)
            q = QPainter(layer)
            q.scale(.5, .5)
        q.save()
        q.setCompositionMode(PLUS)
        q.setTransform(turn, True)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(g)
        for _arm in range(2):
            q.drawPolygon(fan)
            q.rotate(180)
        q.restore()
        p.save()
        p.setCompositionMode(PLUS)
        if large:
            q.end()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(QRectF(0, 0, w, h), layer, QRectF(layer.rect()))
        p.setTransform(turn, True)
        self.light.beam(p, QPointF(-far, 0), QPointF(far, 0), 2.4, 235 * fade, self.t * .2)
        # a forgó kristály a közepén
        size = min(w, h) * .055
        glow = QRadialGradient(0, 0, size * 3.4)
        for pos, alpha in ((0, 210), (.25, 90), (1, 0)):
            glow.setColorAt(pos, faded(QColor("white"), alpha * fade))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(0, 0), size * 3.4, size * 3.4)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.rotate(self.turned * 1.5)
        corners = [QPointF(size * (1.25 if n % 3 == 0 else .82) * math.cos(math.tau * n / 6), size * (1.25 if n % 3 == 0 else .82) * math.sin(math.tau * n / 6))
                   for n in range(6)]
        for n in range(6):
            p.setPen(QPen(faded(QColor("white"), 220 * fade), 1.4))
            p.setBrush(faded(tones[n], 150 * fade))
            p.drawPolygon(QPolygonF([QPointF(0, 0), corners[n], corners[(n + 1) % 6]]))
        p.restore()


_STRESS = []


def stress(w=176, h=104):
    """A feszültség képe az üvegben (0..255), és a sarkított fény sötét keresztje. Egyszer számolja ki."""
    if not _STRESS:
        rows, cross = [], bytearray()
        for j in range(h):
            y = 2 * (j + .5) / h - 1
            for i in range(w):
                x = 2 * (i + .5) / w - 1
                pull = sum(strong * math.exp(-1.35 * math.hypot((x - cx) * 1.25, y - cy))
                           for cx, cy, strong in ((-1.05, -1.1, 1.0), (1.08, -1.02, .86), (-1.02, 1.06, .9), (1.05, 1.1, 1.05)))
                pull += .16 * math.exp(-7 * (x * .55 + y * .6) ** 2) + .05 * math.sin(3.1 * x + 1.7 * y) * math.cos(2.3 * y - .8 * x)
                rows.append(pull)
                cross.append(round(255 * (.42 + .58 * abs(math.sin(2 * math.atan2(y, x * 1.3) + 1.6 * pull)) ** .8)))
        low, high = min(rows), max(rows)
        level = bytes(round(255 * (one - low) / (high - low)) for one in rows)
        _STRESS.extend((QImage(level, w, h, w, QImage.Format.Format_Indexed8).copy(), QImage(bytes(cross), w, h, w, QImage.Format.Format_Alpha8).copy()))
    return _STRESS


class Polar(Glass):
    """Sarkított fény a feszülő üvegben: színes interferenciacsíkok futnak be a sarkokból, majd az új lapba simulnak."""
    seconds = 1.5
    WAVES = (640, 540, 450)                                  # a vörös, a zöld és a kék hullámhossza (nm)

    def _table(self, orders, shift):
        """A feszültség egyes szintjeinek színe: két keresztezett polárszűrő között ennyi jut át az egyes színekből."""
        plain = self.light.tones and not self.light.several
        out = []
        for n in range(256):
            path = (n / 255 * orders + shift) * 550
            r, g, b = (math.sin(math.pi * path / wave) ** 2 for wave in self.WAVES)
            grey = (r + g + b) / 3
            r, g, b = (mix(grey, value, .72) * .82 + .06 for value in (r, g, b))      # lágyabb, üveges színek
            if plain:
                bright = (r + g + b) / 3
                r, g, b = (value / 255 * (.35 + .65 * bright) for value in self.light.at(0, .75 * bright ** 2).getRgb()[:3])
            out.append(0xff000000 | round(255 * r) << 16 | round(255 * g) << 8 | round(255 * b))
        return out

    def paint(self, p):
        w, h, k = self.width(), self.height(), self.t / self.seconds
        much = part(k, 0, .34) * (1 - part(k, .58, 1))
        self.lay(p, self.old, 1 - part(k, .26, .5))
        self.lay(p, self.new, part(k, .44, .74))
        if much < .005:
            return
        level, cross = stress()
        level.setColorTable(self._table(.8 + 3.1 * math.sin(math.pi * k), .1 + k * .7))
        image = level.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        q = QPainter(image)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        q.drawImage(0, 0, cross)
        q.end()
        p.save()
        p.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing)
        shape = self.shape()
        p.setOpacity(.86 * much)
        brush = QBrush(image)
        brush.setTransform(QTransform.fromScale(w / image.width(), h / image.height()))
        p.fillPath(shape, brush)
        p.setOpacity(1)
        self.rim(p, shape, much, k if self.way.forward else 1 - k)
        p.restore()


SPECTRAL = ("prism", "radial", "polar")                      # ezek alapból a teljes színképet mutatják
EFFECTS.update(prism=Prism, mirror=Mirror, radial=Radial, polar=Polar)
