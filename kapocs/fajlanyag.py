"""Az üveg anyaga és fényei az ikonnézetben: szemcse, szappanhártya, buborékok, vízcseppek, karcok, fekete üveg,
prizmatörés, peremfény a feliraton; pára, hó, akvárium, folyadék, árnyék és lélegző keret az ikonon.

A GlassDetails (fajluveg.py) hívja rajzoláskor, és az ő időzítője mozgatja. A minták a fájl nevéből számolódnak,
így egy elem mindig ugyanúgy néz ki."""
import math
import os
import random
import time
import zlib

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                         QRadialGradient)

from . import felulet

DAY = 86400
FOGGY = 90 * DAY                               # ennyi ideje változatlan mappa párásodik be
SNOWY = 30 * DAY
NEW = 600                                      # eddig számít újnak vagy frissen megnyitottnak
REACH = 230                                    # az egér fénye eddig ér el
FALL = .9                                      # a cseppek és a hó távozása másodpercben
SHALLOW = .16                                  # a lötyögő folyadék szintje, ha a Telítettség hatás nem mér
CALM = 12                                      # ennyi mozdulatlan másodperc után a lassú mozgások is megállnak
MEDIA = ("image", "film")
PALE, DEEP = QColor(226, 250, 255), QColor(18, 82, 112)      # a rajzolat színe sötét és világos üvegen


def survey(folder, deep, stop=1.5, most=4000) -> tuple:
    """(többségében kép és videó-e, összes méret vagy None). Háttérszálon fut; deep: az almappákkal együtt.
    Nagy mappánál legfeljebb most elemet néz meg, és stop másodperc után abbahagyja."""
    from .fajlikonok import TYPES
    media = files = total = seen = 0
    end, todo = time.monotonic() + stop, [folder]
    while todo:
        here = todo.pop()
        try:
            with os.scandir(here) as entries:
                for entry in entries:
                    seen += 1
                    if seen > most or time.monotonic() > end:
                        return media * 2 > files, total if deep else None
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if deep:
                                todo.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            if here == folder and not entry.name.startswith("."):
                                files += 1
                                media += TYPES.get(entry.name.rpartition(".")[2].lower(), ("",))[0] in MEDIA
                            if deep:
                                total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return media * 2 > files, total if deep else None


def level(total) -> float:
    """A folyadék szintje 0–1: üres mappában nincs, 100 KB-tól emelkedik, 100 GB-nál van tele."""
    return max(.08, min(1.0, math.log10(max(1, total) / 1e5) / 6)) if total else 0.0


def dice(name) -> random.Random:
    return random.Random(zlib.crc32(name.encode("utf-8", "replace")))


def tone(light, alpha) -> QColor:
    """Világos üvegen a fehér rajzolat nem látszana, ott sötétebb kell."""
    color = QColor(PALE if light else DEEP)
    color.setAlpha(max(0, min(255, round(alpha))))
    return color


def _grain(light) -> QPixmap:
    k = 1.0 if light else .42                                # világos üvegen a sötét szemcse zavarná a betűket
    image, rnd = QImage(64, 64, QImage.Format.Format_ARGB32_Premultiplied), random.Random(7)
    image.fill(Qt.GlobalColor.transparent)
    for y in range(64):
        for x in range(64):
            v = rnd.random()
            if v > .45:
                image.setPixelColor(x, y, QColor(255, 255, 255, round(62 * v)) if v > .72 else QColor(0, 16, 28, round(90 * v * k)))
    return QPixmap.fromImage(image)


class GlassMaterial:
    """Egy panel üvegének anyaga."""
    def __init__(self, glass):
        self.glass, self.view = glass, glass.view
        self.mouse, self.moved = None, 0.0
        self.t = 0.0                                         # a lassú mozgások közös ideje
        self.layers, self.grain = {}, {}
        self.falls, self.wiped = {}, {}                      # leperegtetett cseppek és hó; letörölt pára
        self.opened = {}                                     # a Kapocsból megnyitott elemek
        self.breathing, self.soapy = {}, False

    def on(self, key) -> bool:
        return self.glass.on(key)

    def reset(self):
        self.falls.clear()
        self.wiped.clear()
        self.breathing.clear()
        self.mouse = None

    # --- egér és kattintás
    def pointer(self, pos):
        old, self.mouse = self.mouse, pos
        self.moved = time.monotonic()
        if self.breathing or self.on("fSoap"):
            self.glass.wake()
        if pos is not None and self.on("fFog"):
            self._wipe(pos)
        if self.on("fRim") or self.on("fWorn"):              # csak a fény környéke változik
            for spot in (old, pos):
                if spot is not None:
                    self.view.viewport().update(QRect(spot.x() - REACH, spot.y() - REACH, 2 * REACH, 2 * REACH))

    def clicked(self, info):
        if info.path not in self.falls and (self.on("fDew") or info.folder and self.on("fSnow") and self.snowy(info)):
            self.falls[info.path] = time.monotonic()
            self.glass.wake()

    def opened_now(self, path):
        self.opened = {p: when for p, when in self.opened.items() if time.time() - when < NEW}
        self.opened[os.path.normpath(path)] = time.time()

    def _wipe(self, pos):
        index = self.view.indexAt(pos)
        if not index.isValid():
            return
        info = self.glass.info(index)
        if info.folder and self.foggy(info):
            spots = self.wiped.setdefault(info.path, [])
            spot = QPointF(pos - self.view.visualRect(index).topLeft())
            if len(spots) < 160 and (not spots or (spots[-1] - spot).manhattanLength() > 3):
                spots.append(spot)
                self.glass._repaint(info.path)

    @staticmethod
    def foggy(info) -> bool:
        return 0 < info.changed < time.time() - FOGGY

    @staticmethod
    def snowy(info) -> bool:
        return 0 < info.changed < time.time() - SNOWY

    def _fall(self, path) -> float:
        """0: még a helyén van, 1: már lepergett."""
        start = self.falls.get(path)
        if start is None:
            return 0.0
        return 1.0 if felulet.quiet_motion() else min(1.0, (time.monotonic() - start) / FALL)

    def step(self, now, gone) -> tuple:
        """(gyors, lassú) mozgás van-e még."""
        falling = [path for path, start in self.falls.items() if now - start < FALL + .1]
        for path in falling:
            self.glass._repaint(path)
        slow = now - self.moved < CALM and not felulet.quiet_motion() and self.view.isVisible()
        if slow:
            self.t += gone
            if self.on("fSoap"):
                self.view.viewport().update()
            elif self.breathing and self.on("fBreath"):
                for path in list(self.breathing):
                    self.glass._repaint(path)
            else:
                slow = False
        return bool(falling), slow

    # --- közös rajz
    def layer(self, key, icon, box, ratio, draw) -> QPixmap:
        """draw(festő, szélesség, magasság) az ikon alakjára vágva, gyorsítótárazva."""
        key = (key, icon.cacheKey(), box.width(), box.height(), ratio)
        found = self.layers.get(key)
        if found is None:
            shape = icon.pixmap(box.size(), ratio)
            found = QPixmap(shape.size())
            found.setDevicePixelRatio(shape.devicePixelRatio())
            found.fill(Qt.GlobalColor.transparent)
            size = found.deviceIndependentSize()
            q = QPainter(found)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            draw(q, size.width(), size.height())
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            q.setOpacity(1)
            q.drawPixmap(0, 0, shape)
            q.end()
            if len(self.layers) > 400:
                self.layers.clear()
            self.layers[key] = found
        return found

    @staticmethod
    def _put(p, layer, box):
        size = layer.deviceIndependentSize()
        p.drawPixmap(QPointF(box.x() + (box.width() - size.width()) / 2,
                             box.y() + (box.height() - size.height()) / 2), layer)

    def _light(self, center):
        """(irány az egértől kifelé, erő 0–1), vagy None, ha messze van."""
        if self.mouse is None:
            return None
        way = center - QPointF(self.mouse)
        far = math.hypot(way.x(), way.y())
        if far >= REACH - 40:
            return None
        return (way / far if far > 1 else QPointF(0, 1)), 1 - far / (REACH - 40)

    # --- az ikon mögött
    def behind(self, p, icon, box, media, cell):
        sway = self.glass.motion.shadow_sway(cell)
        if not self.on("fCast") and not sway:
            return
        way = self.shade_way(QPointF(box.center())) + QPointF(.9 * sway, 0)
        p.save()
        p.setOpacity(p.opacity() * (.1 if self.on("fCast") else min(.1, abs(sway) * .3)))                        # több halvány réteg: lágy szélű árnyék
        reach = box.width() * .13
        if media:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 16, 28))
            for k in (.4, .6, .8, 1.0):
                p.drawRoundedRect(QRectF(box).translated(way * reach * k), 10, 10)
        else:
            shade = self.layer("shade", icon, box, p.device().devicePixelRatioF(),
                               lambda q, w, h: q.fillRect(QRectF(0, 0, w, h), QColor(0, 16, 28)))
            p.setClipRect(cell, Qt.ClipOperation.IntersectClip)
            for k in (.2, .4, .6, .8, 1.0, 1.15):
                p.save()
                p.translate(way * reach * k)
                self._put(p, shade, box)
                p.restore()
        p.restore()

    def shade_way(self, spot) -> QPointF:
        """Merre dől az árnyék: a háttér legfényesebb pontjától elfelé. Ismeretlen háttérnél a fény balról, fentről jön."""
        sky, central = self.glass.backdrop()
        if sky is None:
            return QPointF(.6, .8)
        if self.glass.star is None:
            best = max(((sky.pixelColor(x, y).lightness(), -y, -x) for y in range(0, sky.height(), 2)
                        for x in range(0, sky.width(), 2)))
            self.glass.star = QPointF(-best[2] / sky.width(), -best[1] / sky.height())
        star = self.glass.star
        at = QPointF(self.view.viewport().mapTo(central, spot.toPoint()))
        way = at - QPointF(star.x() * central.width(), star.y() * central.height())
        far = math.hypot(way.x(), way.y())
        return way / far if far > 1 else QPointF(0, 1)

    # --- az ikonon
    def over(self, p, option, info, box, media):
        icon, ratio = option.icon, p.device().devicePixelRatioF()
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.on("fObs") and not media:
            self._put(p, self.layer("obs", icon, box, ratio, self._obsidian), box)
        if info.folder:
            self._folder(p, info, icon, box, ratio)
        if self.on("fWorn") and not media:
            self._scratches(p, info.path, QRectF(box), 9)
        if info.folder and self.on("fFog") and self.foggy(info):
            self._fog(p, info, icon, box, ratio, option.rect)
        if info.folder and self.on("fSnow") and self.snowy(info):
            self._snow(p, info, box)
        if self.on("fBreath"):
            self._breath(p, info, option.rect)
        p.restore()

    @staticmethod
    def _obsidian(q, w, h):
        dark = QLinearGradient(0, 0, w, h)
        for at, color in ((0, QColor(26, 44, 54, 200)), (.42, QColor(4, 12, 18, 232)), (.5, QColor(60, 92, 106, 190)),
                          (.58, QColor(5, 14, 20, 232)), (1, QColor(14, 30, 40, 214))):
            dark.setColorAt(at, color)
        q.fillRect(QRectF(0, 0, w, h), dark)

    def _folder(self, p, info, icon, box, ratio):
        aqua, volume, sway = self.on("fAqua"), self.on("fVol"), self.glass.motion.on("fSlosh")
        found = self.glass.contents(info.path) if aqua or volume else None
        if aqua and found and found[2]:
            self._put(p, self.layer("aqua", icon, box, ratio, self._water), box)
        high = round(level(found[3]) * 24) / 24 if volume and found and found[3] else SHALLOW if sway and not volume else 0
        tilt = self.glass.motion.tilt(info.path) if sway and high else 0.0
        if tilt:                                             # mozgás közben minden képkockán más
            self.glass.motion._inside(p, icon, box, False, lambda q, w, h: self._liquid(q, w, h, high, tilt))
        elif high:
            self._put(p, self.layer(("vol", high), icon, box, ratio, lambda q, w, h: self._liquid(q, w, h, high)), box)

    @staticmethod
    def _water(q, w, h):
        deep = QLinearGradient(0, h * .2, 0, h)
        for at, color in ((0, QColor(90, 226, 240, 60)), (.4, QColor(8, 110, 160, 170)), (1, QColor(2, 28, 78, 235))):
            deep.setColorAt(at, color)
        q.fillRect(QRectF(0, 0, w, h), deep)
        q.setPen(Qt.PenStyle.NoPen)
        for x, wide in ((.24, .1), (.46, .06), (.66, .12)):  # fénysugarak a mélybe
            ray = QPainterPath(QPointF(w * x, h * .3))
            ray.lineTo(w * (x + wide * .5), h * .3)
            ray.lineTo(w * (x + wide * 1.5 - .1), h * .9)
            ray.lineTo(w * (x - .1 - wide * .5), h * .9)
            glow = QLinearGradient(0, h * .3, 0, h * .85)
            glow.setColorAt(0, QColor(206, 252, 255, 130))
            glow.setColorAt(1, QColor(206, 252, 255, 0))
            q.fillPath(ray, glow)
        q.setBrush(QColor(226, 252, 255, 170))
        for x, y, r in ((.3, .7, .022), (.36, .58, .015), (.7, .64, .02), (.62, .76, .013)):
            q.drawEllipse(QPointF(w * x, h * y), w * r, w * r)

    @staticmethod
    def _liquid(q, w, h, high, tilt=0.0):
        """tilt: a felszín dőlése, a bal széle ennyivel van följebb (az ikon magasságának arányában)."""
        top = h * (.86 - .5 * high)

        def at(x, wave):
            return QPointF(w * x, top + h * (wave * (1 + 3 * abs(tilt)) - tilt * (.5 - x) * 2))
        wave = QPainterPath(at(0, 0))
        wave.cubicTo(at(.25, -.035), at(.3, .035), at(.5, 0))
        wave.cubicTo(at(.7, -.035), at(.75, .035), at(1, 0))
        body = QPainterPath(wave)
        body.lineTo(w, h)
        body.lineTo(0, h)
        body.closeSubpath()
        fill = QLinearGradient(0, top, 0, h)
        fill.setColorAt(0, QColor(70, 240, 214, 190))
        fill.setColorAt(1, QColor(0, 108, 132, 225))
        q.fillPath(body, fill)
        q.setPen(QPen(QColor(232, 255, 250, 235), max(1.0, h * .02)))
        q.drawPath(wave)

    def _fog(self, p, info, icon, box, ratio, cell):
        def draw(q, w, h):
            q.fillRect(QRectF(0, 0, w, h), QColor(232, 244, 250, 176))
            rnd = random.Random(3)
            q.setPen(Qt.PenStyle.NoPen)
            for _ in range(70):
                q.setBrush(QColor(255, 255, 255, rnd.randint(26, 96)))
                r = w * rnd.uniform(.008, .026)
                q.drawEllipse(QPointF(rnd.random() * w, rnd.random() * h), r, r)
        fog, spots = self.layer("fog", icon, box, ratio, draw), self.wiped.get(info.path)
        if spots:
            fog = QPixmap(fog)
            size = fog.deviceIndependentSize()
            shift = QPointF(cell.x() - box.x() - (box.width() - size.width()) / 2,
                            cell.y() - box.y() - (box.height() - size.height()) / 2)
            q = QPainter(fog)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QColor(0, 0, 0, 235))
            for spot in spots:
                q.drawEllipse(spot + shift, box.width() * .13, box.width() * .13)
            q.end()
        self._put(p, fog, box)

    def _snow(self, p, info, box):
        gone, rnd, side = self._fall(info.path), dice(info.path), box.width()
        if gone >= 1:
            return
        p.setPen(Qt.PenStyle.NoPen)
        for n in range(26):                                  # hókupac a mappa felső peremén, a füllel együtt
            x = .1 + .8 * n / 25
            y = .19 if x < .46 else .27
            r = side * rnd.uniform(.028, .055)
            fly = QPointF(gone * side * rnd.uniform(.5, 1.3), -math.sin(gone * 3) * side * rnd.uniform(.02, .3))
            p.setBrush(QColor(250, 254, 255, round(240 * (1 - gone))))
            p.drawEllipse(QPointF(box.x() + side * x, box.y() + side * y) + fly, r * 1.25, r * (1 - .5 * gone))

    def _breath(self, p, info, cell):
        now = time.time()
        young = now - info.changed < NEW or now - self.opened.get(info.path, 0) < NEW
        if not young:
            self.breathing.pop(info.path, None)
            return
        if info.path not in self.breathing:
            self.breathing[info.path] = True
            self.glass.wake()
        k = .62 + .38 * math.sin(self.t * 2.1)
        p.setBrush(Qt.BrushStyle.NoBrush)
        frame = QRectF(cell).adjusted(3, 3, -3, -3)
        for width, alpha in ((5, 52), (1.5, 225)):
            p.setPen(QPen(QColor(142, 236, 255, round(alpha * k)), width))
            p.drawRoundedRect(frame, 13, 13)

    def _scratches(self, p, name, rect, count, light=True):
        lamp = self._light(rect.center())
        near, rnd = lamp[1] if lamp else 0.0, dice(name)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for n in range(count):
            a, long = rnd.uniform(0, math.pi), rect.width() * rnd.uniform(.06, .24)
            spot = QPointF(rect.x() + rect.width() * rnd.uniform(.24, .76), rect.y() + rect.height() * rnd.uniform(.3, .8))
            alpha = round(26 + 215 * near * rnd.uniform(.4, 1))
            p.setPen(QPen(tone(light, alpha), rnd.uniform(.5, 1.0)))
            if n % 3:
                p.drawLine(spot, spot + QPointF(math.cos(a), math.sin(a)) * long)
            else:                                            # porszem
                p.drawEllipse(spot, .7, .7)

    # --- a felirat
    def under_caption(self, p, rect, radius):
        if self.on("fPane"):                                 # a hátsó üveglap kilátszik az első mögül
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(190, 236, 250, 210), 1))
            p.setBrush(QColor(70, 136, 162, 150))
            p.drawRoundedRect(rect.adjusted(3.5, -3.5, 3.5, -3.5), radius, radius)
            p.restore()

    def over_caption(self, p, info, icon, rect, radius, light):
        """A névsáv üvege fölött, a szöveg alatt."""
        shape = QPainterPath()
        shape.addRoundedRect(rect, radius, radius)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.save()
        p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        if self.on("fObs"):
            self._black(p, rect)
        if self.on("fSplit"):
            self._split(p, icon, rect)
        if self.on("fSoap"):
            self._soap(p, info.path, rect)
        if self.on("fGrain"):
            if light not in self.grain:
                self.grain[light] = _grain(light)
            p.fillRect(rect, QBrush(self.grain[light]))
        if self.on("fLami"):
            self._bubbles(p, info.path, rect, radius, light)
        if self.on("fDens") and not info.folder:
            self._density(p, info, rect, light)
        if self.on("fWorn"):
            self._scratches(p, info.path + "/", rect, 7, light)
        p.restore()
        if self.on("fRefr"):
            p.setBrush(Qt.BrushStyle.NoBrush)
            for shift, color in ((-1.5, (255, 70, 90)), (0, (120, 255, 170)), (1.5, (90, 120, 255))):
                p.setPen(QPen(QColor(*color, 190), 1.3))
                p.save()                                     # csak a két szélen bomlik fel a fény
                sides = QPainterPath()
                sides.addRect(QRectF(rect.left() - 4, rect.top() - 4, radius + 4, rect.height() + 8))
                sides.addRect(QRectF(rect.right() - radius, rect.top() - 4, radius + 4, rect.height() + 8))
                p.setClipPath(sides, Qt.ClipOperation.IntersectClip)
                p.drawRoundedRect(rect.translated(shift, 0), radius, radius)
                p.restore()
        lamp = self._light(rect.center()) if self.on("fRim") else None
        if lamp:
            way, power = lamp
            half = rect.width() / 2
            rim = QLinearGradient(rect.center() - way * half, rect.center() + way * half)
            color = QColor(236, 253, 255) if light else QColor(0, 158, 214)
            for at, k in ((.35, 0), (1, min(1.0, power * 1.6))):
                color.setAlphaF(k)
                rim.setColorAt(at, color)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(rim, 2.4))
            p.drawPath(shape)
        if self.on("fDew"):
            self._dew(p, info.path, rect, radius)
        p.restore()

    @staticmethod
    def _black(p, rect):
        stone = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        for at, color in ((0, QColor(66, 92, 104, 250)), (.12, QColor(18, 32, 40, 250)), (.5, QColor(4, 10, 15, 252)),
                          (1, QColor(12, 26, 34, 250))):
            stone.setColorAt(at, color)
        p.fillRect(rect, stone)
        w = rect.width()
        band = QPainterPath(QPointF(rect.left() + w * .56, rect.top()))
        for x, y in ((.8, rect.top()), (.6, rect.bottom()), (.36, rect.bottom())):
            band.lineTo(rect.left() + w * x, y)
        p.fillPath(band, QColor(190, 226, 240, 34))

    @staticmethod
    def _split(p, icon, rect):
        """Bal fele közelre lát (nagyított részlet), jobb fele távolra (kicsi, teljes kép)."""
        if not isinstance(icon, QIcon):
            return
        half, picture = rect.width() / 2, icon.pixmap(192, 192)
        source = QRectF(picture.rect())
        p.save()
        p.setClipRect(QRectF(rect.left(), rect.top(), half, rect.height()), Qt.ClipOperation.IntersectClip)
        p.setOpacity(p.opacity() * .3)
        big = rect.height() * 2.6
        p.drawPixmap(QRectF(rect.left() + half / 2 - big / 2, rect.center().y() - big * .56, big, big), picture, source)
        p.restore()
        p.save()
        p.setOpacity(p.opacity() * .3)
        small = min(half, rect.height()) * .74
        p.drawPixmap(QRectF(rect.left() + half * 1.5 - small / 2, rect.center().y() - small / 2, small, small), picture, source)
        p.restore()
        p.setPen(QPen(QColor(226, 250, 255, 150), 1))
        p.drawLine(QPointF(rect.center().x(), rect.top()), QPointF(rect.center().x(), rect.bottom()))

    def _soap(self, p, name, rect):
        start = dice(name).random() + self.t * .035
        film = QLinearGradient(rect.topLeft(), rect.bottomRight())
        for n in range(9):
            hue = (start + n * .16 + .05 * math.sin(self.t * .5 + n)) % 1
            film.setColorAt(n / 8, QColor.fromHsvF(hue, .62, 1.0, .1 + .22 * (.5 + .5 * math.sin(n * 2.2 + self.t * .4))))
        p.fillRect(rect, film)

    @staticmethod
    def _bubbles(p, name, rect, radius, light):
        rnd = dice(name + "|")
        for _ in range(13):
            edge = rnd.random()
            x = rect.left() + rnd.uniform(3, radius) if edge < .5 else rect.right() - rnd.uniform(3, radius)
            y, r = rect.top() + rect.height() * rnd.uniform(.14, .86), rnd.uniform(.8, 2.3)
            p.setPen(QPen(tone(light, 190), .7))
            p.setBrush(tone(light, 44))
            p.drawEllipse(QPointF(x, y), r, r)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 230))
            p.drawEllipse(QPointF(x - r * .3, y - r * .35), r * .28, r * .28)

    @staticmethod
    def _density(p, info, rect, light):
        """A nehéz fájl buborékjai lent, a könnyűé fent lebegnek."""
        from .fajluveg import thickness
        rnd, y = dice(info.path + "="), rect.top() + rect.height() * (.16 + .68 * thickness(info.size))
        line = QLinearGradient(rect.topLeft(), rect.topRight())
        for at, alpha in ((0, 0), (.3, 120), (.7, 120), (1, 0)):
            line.setColorAt(at, tone(light, alpha))
        p.fillRect(QRectF(rect.left(), y, rect.width(), 1), line)
        p.setPen(QPen(tone(light, 200), .8))
        p.setBrush(tone(light, 64))
        for n in range(8):
            r = rnd.uniform(1.0, 2.5)
            p.drawEllipse(QPointF(rect.left() + rect.width() * (.1 + .8 * (n + rnd.random() * .7) / 8),
                                  y + rnd.uniform(-2, 2)), r, r)

    def _dew(self, p, path, rect, radius):
        gone, rnd = self._fall(path), dice(path + "~")
        if gone >= 1:
            return
        for _ in range(4):
            x = rnd.uniform(rect.left() + radius * .7, rect.right() - radius * .7)
            r, late = rnd.uniform(1.8, 3.2), rnd.uniform(0, .25)
            k = max(0.0, (gone - late) / (1 - late))
            spot = QPointF(x, rect.bottom() - r * .5 + k * k * 26)
            drop = QRadialGradient(spot + QPointF(-r * .3, -r * .4), r * 1.7)
            alpha = 1 - k
            drop.setColorAt(0, QColor(255, 255, 255, round(250 * alpha)))
            drop.setColorAt(.4, QColor(176, 232, 250, round(200 * alpha)))
            drop.setColorAt(1, QColor(20, 84, 116, round(220 * alpha)))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(drop)
            p.drawEllipse(spot, r, r * (1.2 + k))
