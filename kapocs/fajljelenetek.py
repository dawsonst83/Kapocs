"""Rövid jelenetek a fájlok fölött: pattanó üvegszál húzáskor, vágás törléskor, elpárolgó feliratok és szín-emlékezet
a mappa bezárásakor, és a fájl tegnapi neve rámutatáskor.

A GlassFx (fajleffektek.py) rajzrétegén futnak, az ő időzítőjével. Minden hely ennek a rétegnek a koordinátáiban van."""
import math
import os
import random
import time

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

from . import felulet
from .common import icon_style, on_dark

RETRACT = .38                                  # az elpattant szál két fele ennyi ideig ugrik vissza
CUT = .8
FADE = .3                                      # az elpárolgó felirat eltűnése; a pára tovább száll
VAPOR = 1.6
ECHO = .56
STAMP = 1.9                                    # a tegnapi név ennyi ideig látszik
PAUSE = 4.5                                    # és ennyi időn belül nem jön elő újra
MOST = 40                                      # ennél több felirat nem párolog el egyszerre


def companion(name, others):
    """A húzott fájl társai a többi név közül: ugyanaz a név vagy verziócsalád, ha nincs, ugyanaz a kiterjesztés."""
    from .fajlverziok import parse
    stem, ext = os.path.splitext(name.casefold())
    info = parse(name, False)
    close = [other for other in others if other != name and (
        os.path.splitext(other.casefold())[0] == stem
        or info is not None and (parse(other, False) or (None,))[0] == info[0])]
    return close or [other for other in others if other != name and ext and other.casefold().endswith(ext)]


def puff_pixmap() -> QPixmap:
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    cloud = QRadialGradient(QPointF(32, 32), 32)
    color = (232, 248, 255) if on_dark() else (96, 146, 170)
    for at, alpha in ((0, 120), (.5, 60), (1, 0)):
        cloud.setColorAt(at, QColor(*color, alpha))
    p.fillRect(QRectF(0, 0, 64, 64), cloud)
    p.end()
    return pix


class Scenes:
    def __init__(self, fx):
        self.fx = fx
        self.strand = None                                   # (a társ közepe, a pattanás hossza)
        self.strand_key = None                               # amelyik húzáshoz a társat már kereste
        self.snaps = []                                      # (a társ közepe, az egér helye, kezdet)
        self.ready, self.cuts = [], []                       # törlés előtti feliratok; (kép, hely, kezdet, dőlés)
        self.mists, self.puffs, self.puff = [], [], None     # (kép, hely, kezdet); (hely, sebesség, sugár, kezdet, élet)
        self.waiting, self.echoes = [], []                   # bezárt mappa: (panel, útvonal, határidő); (kép, hely, kezdet)
        self.stamps, self.shown = [], {}                     # (szöveg, a felirat helye, kezdet); útvonal → mikor látszott

    def on(self, key) -> bool:
        return self.fx.on(key)

    def active(self) -> bool:
        return bool(self.strand or self.snaps or self.cuts or self.mists or self.puffs or self.waiting or self.echoes
                    or self.stamps)

    def _start(self):
        self.fx.setGeometry(self.fx.page.panes_rect())
        self.fx.wake()

    # --- pattanó szál
    def pull(self, paths):
        """Húzás közben minden mozdulatnál, a kurzor új helye után."""
        if not paths or not self.on("fSnap"):
            return
        key = tuple(paths[:20])
        if key != self.strand_key:
            self.strand_key = key
            self.strand = self._find_companion(paths)
        if self.strand:
            spot, limit = self.strand
            way = self.fx.cursor - spot
            if math.hypot(way.x(), way.y()) > limit:
                self.release()
            else:
                self._start()

    def _find_companion(self, paths):
        first = os.path.normpath(paths[0])
        for page in self.fx.page.panes():
            view = page.icons
            if (page.view is not view or not view.isVisible() or os.path.isdir(first)
                    or os.path.dirname(first) != os.path.normpath(page.current())):
                continue
            taken = {os.path.basename(os.path.normpath(path)) for path in paths}
            rows = {}
            for index in self.fx._visible_rows(view):
                name = page.model.fileName(index)
                if name not in taken and not os.path.isdir(page.model.filePath(index)):
                    rows[name] = view.visualRect(index)
            names = companion(os.path.basename(first), rows)
            if not names:
                return None
            start = view.visualRect(page.model.index(first)).center()
            near = min(names, key=lambda name: (rows[name].center() - start).manhattanLength())
            cell, size = self.fx._place(view, rows[near]), view.iconSize()
            far = (rows[near].center() - start).manhattanLength()
            return QPointF(cell.center().x(), cell.top() + 4 + size.height() / 2), far + 2.2 * view.gridSize().width()
        return None

    def release(self):
        """A szál elpattan: a két fele visszaugrik, és szikrát hány."""
        if self.strand:
            spot, now = self.strand[0], time.monotonic()
            end, self.strand = QPointF(self.fx.cursor), None
            self.snaps = self.snaps[-2:] + [(spot, end, now)]
            middle = (spot + end) / 2
            for _ in range(18):
                at = middle + QPointF(random.uniform(-16, 16), random.uniform(-16, 16))
                self.fx.sparks.append((at, now, random.uniform(.25, .7), random.uniform(.7, 1.9), 1.0))
            self._start()

    def dragged_out(self):
        """A húzás vége, vagy az egér elhagyta a panelt."""
        self.release()
        self.strand_key = None

    def _paint_strand(self, p, a, b, slack, power):
        """Két végén vastagabb, középen elvékonyodó, megereszkedő üvegszál."""
        way = b - a
        long = math.hypot(way.x(), way.y())
        if long < 2:
            return
        middle = (a + b) / 2 + QPointF(0, slack)
        path = QPainterPath(a)
        path.quadTo(middle, b)
        core, edge = ((236, 253, 255), (110, 214, 246)) if on_dark() else ((0, 132, 178), (0, 110, 156))
        thin = max(.9, 3.4 - long / 130)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for width, color, alpha in ((thin + 6, edge, 46), (thin + 1.4, edge, 120), (thin, core, 235)):
            p.setPen(QPen(QColor(*color, round(alpha * power)), width, cap=Qt.PenCapStyle.RoundCap))
            p.drawPath(path)

    # --- vágás törléskor
    def prepare_cut(self, page, paths):
        """A törlés előtt: a látható törlendők felirata képként."""
        self.ready = []
        dust = hasattr(page.ctrl, "opt") and page.ctrl.opt("glass_break", True)      # akkor csak a porrá válás látszik
        if not dust and self.on("fCut") and page.view is page.icons and icon_style() == "liquid":
            self.ready = [(path, *shot) for path in paths[:200]
                          if (shot := self._caption(page, page.model.index(path)))][:24]

    def cut(self):
        """A törlés után: ami tényleg eltűnt, annak a feliratát fénylő vágás szeli ketté."""
        ready, self.ready = self.ready, []
        now = time.monotonic()
        gone = [(pix, rect) for path, pix, rect in ready if not os.path.lexists(path)]
        for n, (pix, rect) in enumerate(gone):
            self.cuts.append((pix, rect, now + min(.5, n * .05), random.uniform(-.32, .32)))
        if gone:
            self._start()

    def _caption(self, page, index):
        """(a felirat képe, a helye) vagy None, ha nem látszik."""
        view = page.icons
        cell = view.visualRect(index) if index.isValid() else QRect()
        if not cell.isValid() or not cell.intersects(view.viewport().rect()):
            return None
        self.fx.setGeometry(self.fx.page.panes_rect())
        pix, strip = page.glass.caption_pixmap(index)
        return pix, self.fx._place(view, strip)

    def _paint_cut(self, p, pix, rect, start, slope, now):
        t = (now - start) / CUT
        if t >= 1:
            return
        if t < 0:
            p.drawPixmap(rect.topLeft(), pix)
            return
        left = QPointF(rect.left() - 8, rect.center().y() + slope * rect.height())
        right = QPointF(rect.right() + 8, rect.center().y() - slope * rect.height())
        apart = max(0.0, (t - .24) / .76) ** 1.6
        for side in (-1, 1):
            half = QPainterPath(left)
            half.lineTo(right)
            half.lineTo(right.x(), rect.center().y() + side * 2 * rect.height())
            half.lineTo(left.x(), rect.center().y() + side * 2 * rect.height())
            half.closeSubpath()
            p.save()
            p.translate(side * 5 * apart, side * 15 * apart)
            p.translate(rect.center())
            p.rotate(side * 5 * apart)
            p.translate(-rect.center())
            p.setClipPath(half, Qt.ClipOperation.IntersectClip)
            p.setOpacity(1 - apart)
            p.drawPixmap(rect.topLeft(), pix)
            p.restore()
        head = min(1.0, t / .24)
        glow = max(0.0, 1 - max(0.0, t - .24) / .4)
        tip = left + (right - left) * head
        line = QLinearGradient(left, right)
        for at, k in ((0, 0), (.14, 1), (.84, 1), (1, 0)):
            line.setColorAt(at, QColor(240, 254, 255, round(255 * k * glow)))
        for width, power in ((7, .22), (3.6, .4), (1.5, 1)):
            p.setOpacity(power)
            p.setPen(QPen(line, width))
            p.drawLine(left, tip)
        p.setOpacity(1)
        if head < 1:
            light = QRadialGradient(tip, 13)
            light.setColorAt(0, QColor(255, 255, 255, 245))
            light.setColorAt(1, QColor(160, 236, 255, 0))
            p.fillRect(QRectF(tip - QPointF(13, 13), tip + QPointF(13, 13)), light)

    # --- a mappa bezárása
    def closing(self, page, new):
        """A mappa elhagyása fölfelé, még a váltás előtt."""
        old, new = os.path.normpath(page.current() or ""), os.path.normpath(new)
        root = new if new.endswith(os.sep) else new + os.sep
        view = page.icons
        if (old == new or not old.startswith(root) or page.view is not view or not view.isVisible()
                or icon_style() != "liquid"):
            return
        now = time.monotonic()
        if self.on("fEvap"):
            for index in self.fx._visible_rows(view):
                shot = self._caption(page, index)
                if shot:
                    self.mists.append((*shot, now))
                    self._steam(shot[1], now)
                if len(self.mists) >= MOST:
                    break
        if self.on("fAfter"):
            child = os.path.join(new, old[len(root):].split(os.sep)[0])
            self.waiting = [(page, child, now + 2)]
        if self.active():
            self._start()

    def _steam(self, rect, now):
        if self.puff is None or self.puff[0] != on_dark():
            self.puff = (on_dark(), puff_pixmap())
        for _ in range(7):
            u = random.random()
            self.puffs.append((QPointF(rect.left() + rect.width() * u, rect.top() + rect.height() * random.uniform(.15, .85)),
                               QPointF(random.uniform(-14, 14), random.uniform(-62, -26)), random.uniform(7, 19),
                               now + u * .17, random.uniform(.8, VAPOR - .2)))

    def _look_for_closed(self, now):
        left = []
        for page, path, until in self.waiting:
            if os.path.dirname(path) != os.path.normpath(page.current()) or page.view is not page.icons:
                continue
            view, index = page.icons, page.model.index(path)
            cell = view.visualRect(index) if index.isValid() else QRect()
            icon = index.data(Qt.ItemDataRole.DecorationRole) if cell.isValid() else None
            if isinstance(icon, QIcon) and cell.intersects(view.viewport().rect()):
                box = page.glass.icon_box(index)
                self.echoes = [(self._complement(icon, box, view.devicePixelRatioF()), self.fx._place(view, box), now)]
            elif now < until:
                left.append((page, path, until))
        self.waiting = left

    def _complement(self, icon, box, ratio) -> QPixmap:
        """Az ikon alakja a színének az ellentettjével."""
        color = self.fx.page.light._color(icon)
        pix = icon.pixmap(box.size(), ratio)
        q = QPainter(pix)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        q.fillRect(QRectF(QPointF(0, 0), pix.deviceIndependentSize()),
                   QColor(255 - color.red(), 255 - color.green(), 255 - color.blue()))
        q.end()
        return pix

    # --- tegnapi utókép
    def old_name(self, page, path, name):
        now, index = time.monotonic(), page.model.index(path)
        if (not self.on("fStamp") or now - self.shown.get(path, -PAUSE) < PAUSE or page.view is not page.icons
                or not index.isValid() or icon_style() != "liquid"):
            return
        self.shown = {key: when for key, when in self.shown.items() if now - when < PAUSE}
        self.shown[path] = now
        from .nyelv import tr
        self.fx.setGeometry(self.fx.page.panes_rect())
        self.stamps = [(f"{tr('tegnap')}: {name}", self.fx._place(page.icons, page.glass._layout(index)[1]), now)]
        self._start()

    def _paint_stamp(self, p, text, strip, start, now):
        t = (now - start) / STAMP
        if not 0 <= t < 1:
            return
        rise, power = (.92, .92) if felulet.quiet_motion() else (
            (.9 * t / .22, t / .22) if t < .22 else (.9 + .24 * (t - .22) / .78, min(1.0, (1 - t) / .32)))
        fm = p.fontMetrics()
        text = fm.elidedText(text, Qt.TextElideMode.ElideMiddle, 300)
        wide, high = fm.horizontalAdvance(text) + 22, fm.height() + 8
        x = max(4.0, min(self.fx.width() - wide - 4.0, strip.center().x() - wide / 2 + 3 * min(1.0, t * 4)))
        tag = QRectF(x, strip.center().y() - high / 2 - rise * strip.height(), wide, high)
        p.save()
        p.setOpacity(.95 * power)
        glass = QLinearGradient(tag.topLeft(), tag.bottomLeft())
        glass.setColorAt(0, QColor(34, 78, 100, 238))
        glass.setColorAt(1, QColor(14, 44, 62, 238))
        p.setBrush(glass)
        p.setPen(QPen(QColor(190, 238, 255, 210), 1.1, Qt.PenStyle.DashLine))
        p.drawRoundedRect(tag, high / 2, high / 2)
        p.setPen(QColor(232, 250, 255))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine, text)
        p.restore()

    # --- működés
    def step(self, now):
        if self.waiting:
            self._look_for_closed(now)
        self.snaps = [snap for snap in self.snaps if now - snap[2] < RETRACT]
        self.cuts = [cut for cut in self.cuts if now - cut[2] < CUT]
        self.mists = [mist for mist in self.mists if now - mist[2] < FADE]
        self.puffs = [puff for puff in self.puffs if now - puff[3] < puff[4]]
        self.echoes = [echo for echo in self.echoes if now - echo[2] < ECHO]
        self.stamps = [stamp for stamp in self.stamps if now - stamp[2] < STAMP]

    def area(self) -> QRectF:
        area = QRectF()
        if self.strand:
            area = area.united(QRectF(self.strand[0], self.fx.cursor).normalized().adjusted(-8, -8, 8, 40))
        for a, b, _start in self.snaps:
            area = area.united(QRectF(a, b).normalized().adjusted(-8, -8, 8, 40))
        for rect in [cut[1] for cut in self.cuts] + [mist[1] for mist in self.mists] + [echo[1] for echo in self.echoes]:
            area = area.united(rect.adjusted(-20, -20, 20, 40))
        for _text, strip, _start in self.stamps:
            area = area.united(strip.adjusted(-170, -2 * strip.height(), 170, 10))
        for spot, speed, r, _start, life in self.puffs:
            area = area.united(QRectF(spot, spot + speed * life).normalized().adjusted(-2 * r, -2 * r, 2 * r, 2 * r))
        return area

    def paint(self, p, now):
        if self.strand:
            a, b = self.strand[0], self.fx.cursor
            tight = min(1.0, math.hypot(b.x() - a.x(), b.y() - a.y()) / self.strand[1])
            hum = 2.2 * tight ** 3 * math.sin(now * 46)      # pattanás előtt a megfeszült szál rezeg
            self._paint_strand(p, a, b, 34 * (1 - tight) + hum, .55 + .45 * tight)
        for a, b, start in self.snaps:
            k = (now - start) / RETRACT
            if 0 <= k < 1:
                left, middle = (1 - k) ** 2, (a + b) / 2
                self._paint_strand(p, a, a + (middle - a) * left, 22 * k, 1 - k)
                self._paint_strand(p, b, b + (middle - b) * left, 22 * k, 1 - k)
        for pix, rect, start in self.mists:
            k = (now - start) / FADE
            if 0 <= k < 1:
                p.setOpacity((1 - k) ** 1.4)
                grow = 1 + .1 * k
                p.drawPixmap(QRectF(rect.center().x() - rect.width() * grow / 2, rect.center().y() - rect.height() * grow / 2 - 9 * k,
                                    rect.width() * grow, rect.height() * grow), pix, QRectF(pix.rect()))
        for spot, speed, r, start, life in self.puffs:
            k = (now - start) / life
            if 0 < k < 1:
                p.setOpacity(math.sin(math.pi * min(1.0, k * 1.15)) * .8 if k < .87 else 0)
                at = spot + speed * (now - start) + QPointF(5 * math.sin(k * 6 + r), 0)
                size = r * (1 + k)
                p.drawPixmap(QRectF(at.x() - size, at.y() - size, 2 * size, 2 * size), self.puff[1], QRectF(0, 0, 64, 64))
        p.setOpacity(1)
        for cut in self.cuts:
            self._paint_cut(p, *cut, now)
        for pix, rect, start in self.echoes:
            k = (now - start) / ECHO
            if 0 <= k < 1:
                p.setOpacity(.8 * (1 - k * .4 if k < .45 else .82 * (1 - k) / .55))
                grow = 1.07 + .07 * k
                size = pix.deviceIndependentSize() * grow
                p.drawPixmap(QRectF(rect.center().x() - size.width() / 2, rect.center().y() - size.height() / 2,
                                    size.width(), size.height()), pix, QRectF(pix.rect()))
        p.setOpacity(1)
        for stamp in self.stamps:
            self._paint_stamp(p, *stamp, now)
