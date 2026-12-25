"""Áthelyezéskor a fájl ikonja a helyén porrá válik, a szél átviszi a másik panelbe, és ott a porból újra összeáll.

Ugyanez az összeállás jó a másoláshoz (keep: az eredeti ikon a helyén marad), a be- és a kicsomagoláshoz (nincs
forrás: a por a semmiből, körbe gyűlik össze). Minden helyzet az eltelt időből számolódik. Amíg az új ikon nem állt össze, a nézet
nem rajzolja ki (unborn); ha az effekt bármiért abbamarad, a fájl azonnal látszik."""
import math
import os
import random

from PyQt6.QtCore import QElapsedTimer, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import QTreeView, QWidget

from . import felulet
from .fajlikonok import document_icon, folder_icon
from .nevsav import layout
from .szelfujas import MAX_TILES, SAND, SILK, STAGGER, Kep, TorlesKepe, main_color, play_sound, smooth

LONG, SHORT = 6.2, 5.0                         # egy, illetve több ikon útja (mp)
BORN = 4.2                                     # összeállás a semmiből
LEAVE = (.03, .42)                             # a porladás kezdete és vége (0..1)
LAND = (.47, .93)                              # az összeállásé
FAINT = .3                                     # ennyire látszik a készülő másolat
FIND = 1.5                                     # ennyi ideig várja, hogy az új fájl megjelenjen a másik panelben
SETTLE = .4                                    # az új fájl előbb a lista végére kerül, ennyi idő alatt rendeződik a helyére


class Szallo:
    """Egy ikon útja. src: honnan (None: a semmiből), dst: hová. land: ott össze is áll (False: a cél nem látszik,
    a por a panel széléig száll). keep: másolás, az eredeti ép marad. ghost: a halvány készülő másolat helyén áll össze.
    fade: nincs ott a fájl, amely átvenné a helyét, ezért a végén elhalványul."""

    def __init__(self, pix, src, dst, rnd, delay=0.0, light=False, keep=False):
        self.pix, self.src, self.dst, self.delay, self.keep = pix, src, dst, delay, keep
        self.u, self.land, self.ghost, self.fade = 0.0, True, False, False
        home = src or dst
        self.unit = max(.6, min(2.0, home.height() / 110))
        self.back = src is not None and dst.center().x() < src.center().x() - 20
        colors = [main_color(pix).lighter(125)] + rnd.sample(SILK, 3 if light else 5)
        u = rnd.uniform
        self.silks = [(QColor(c), -.42 + .84 * (i + .5) / len(colors) + u(-.08, .08), u(.16, .34), u(0, 6.3), u(.8, 1.5),
                       u(0, .06), u(0, 6.3)) for i, c in enumerate(colors)]
        self.streaks = [(u(-.5, .5), u(.7, 1.3), u(0, 6.3), .05 + i * .12 + u(0, .05), u(.8, 1.4))
                        for i in range(3 if light else 6)]
        self.threads, self.steps = (10, 20) if light else (22, 34)
        self._sand(rnd, 520 if light else 4200, 6000 if light else 14000)

    def _sand(self, rnd, most, fine):
        image = self.pix.toImage()
        width, height = image.width(), image.height()
        side = max(1, round(1.4 * (self.pix.devicePixelRatio() or 1)), round(math.sqrt(width * height / fine)))
        self.going, self.coming, seeds = [], [], []
        for x in range(0, width, side):
            for y in range(0, height, side):
                color = image.pixelColor(min(width - 1, x + side // 2), min(height - 1, y + side // 2))
                if color.alpha() < 12:
                    continue
                k, v = x / width, y / height
                order = (1 - k if self.back else k) + .05 * math.sin(v * 11 + 1) + .03 * math.sin(v * 27)
                off, on = (a + (b - a) * max(0.0, min(1.0, order + rnd.gauss(0, .05))) for a, b in (LEAVE, LAND))
                cell = QRect(x, y, side, side)
                self.going.append((off, cell))
                self.coming.append((on, cell))
                if color.alpha() > 60:
                    seeds.append((off, on, k, v, color))
        self.going.sort(key=lambda one: one[0])
        self.coming.sort(key=lambda one: one[0])
        self.grains = {}
        for off, on, k, v, color in rnd.sample(seeds, min(most, len(seeds))):
            silk = min(range(len(self.silks)), key=lambda i: abs(self.silks[i][1] + .5 - v) + rnd.uniform(0, .3))
            mix, tint = rnd.uniform(.25, .7), self.silks[silk][0] if rnd.random() < .35 else SAND
            key = tuple(round((a * (1 - mix) + b * mix) / 24) * 24 for a, b in
                        zip((color.red(), color.green(), color.blue()), (tint.red(), tint.green(), tint.blue())))
            if self.src is None:                             # a semmiből: körben, távolabbról gyűlik össze
                angle, far = rnd.uniform(0, 6.283), rnd.uniform(1.0, 2.4)
                start = (math.cos(angle) * far, math.sin(angle) * far * .8)
                off = max(0.0, on - rnd.uniform(.3, .5))
            else:
                start = None
            self.grains.setdefault(key, []).append((off, on, k, v, silk, rnd.gauss(0, .5), rnd.uniform(.85, 1.2),
                                                    rnd.random() < .3, start))
        self.left, self.erased, self.born, self.landed, self.last = None, 0, None, 0, 0.0

    # --- a két ikon
    def _bodies(self, p, u):
        if self.left is None or u < self.last:
            self.left, self.erased = QPixmap(self.pix), 0
            self.born, self.landed = QPixmap(self.pix.size()), 0
            self.born.setDevicePixelRatio(self.pix.devicePixelRatio())
            self.born.fill(Qt.GlobalColor.transparent)
        self.last = u
        if self.src is not None and not self.keep:
            end = self.erased
            while end < len(self.going) and self.going[end][0] <= u:
                end += 1
            if end > self.erased:
                q = QPainter(self.left)
                q.scale(1 / self.left.devicePixelRatio(), 1 / self.left.devicePixelRatio())
                q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
                q.setPen(Qt.PenStyle.NoPen)
                q.setBrush(Qt.GlobalColor.black)
                q.drawRects([cell for _when, cell in self.going[self.erased:end]])
                q.end()
                self.erased = end
            if end < len(self.going):
                p.drawPixmap(QPointF(self.src.topLeft()), self.left)
        if self.ghost and u < .35:
            p.setOpacity(FAINT * (1 - smooth(u / .35)))
            p.drawPixmap(self.dst, self.pix)
            p.setOpacity(1.0)
        if not self.land:
            return
        end = self.landed
        while end < len(self.coming) and self.coming[end][0] <= u:
            end += 1
        if end > self.landed:
            q = QPainter(self.born)
            ratio = self.born.devicePixelRatio()
            for _when, cell in self.coming[self.landed:end]:
                q.drawPixmap(QRectF(cell.x() / ratio, cell.y() / ratio, cell.width() / ratio, cell.height() / ratio),
                             self.pix, QRectF(cell))
            q.end()
            self.landed = end
        if end:
            p.setOpacity(1 - smooth((u - .95) / .05) if self.fade else 1.0)
            p.drawPixmap(self.dst, self.born)
            p.setOpacity(1.0)

    # --- az út a két ikon közt
    def _road(self):
        """(kezdet, irány, oldalirány, hossz): a szél útja a két ikon közepe közt."""
        a = QPointF(self.src.center())
        b = QPointF(self.dst.center())
        far = max(1.0, math.hypot(b.x() - a.x(), b.y() - a.y()))
        way = QPointF((b.x() - a.x()) / far, (b.y() - a.y()) / far)
        return a, way, QPointF(-way.y(), way.x()), far

    def _wave(self, silk, s, f, u, least=0.0):
        """A fátyol kitérése oldalra, képpontban. s: hol tart az úton (0..1), f: hányadik szál (-1..1),
        least: ennyire nyitott a két végén (a homokszemeké 0, mert azok pontosan a helyükre érnek)."""
        _c, lane, wide, phase, turns, _late, twist = self.silks[silk]
        open_ = math.sin(math.pi * max(0.0, min(1.0, s))) ** .75
        open_ = least + (1 - least) * open_
        size = self.src.height() if self.src is not None else self.dst.height()
        wave = .34 * math.sin(6.283 * turns * s - 9 * u + phase) + .13 * math.sin(6.283 * 2.3 * s - 14 * u + twist)
        fold = wide * f * math.cos(2.6 * s * turns + twist + 3 * u)
        return size * open_ * (lane * 1.1 + wave + fold * 1.5 + .1 * math.sin(3 * f + 7 * s - 8 * u))

    def _silk(self, p, u):
        if self.src is None:
            return
        a, way, side, far = self._road()
        reach = 1.5 * self.src.height() + 20
        ends = QRectF(a, a + way * far).normalized().adjusted(-reach, -reach, reach, reach)
        zoom = min(1.0, .5 / max(.6, self.unit ** .5))
        soft = QImage(max(1, round(ends.width() * zoom)), max(1, round(ends.height() * zoom)),
                      QImage.Format.Format_ARGB32_Premultiplied)
        soft.fill(Qt.GlobalColor.transparent)
        q = QPainter(soft)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.scale(soft.width() / ends.width(), soft.height() / ends.height())
        q.translate(-ends.topLeft())
        rims, share = [], .32 * self.src.width() / far
        for n, (color, _lane, wide, _phase, _turns, late, _twist) in enumerate(self.silks):
            head = smooth((u - .05 - late) / .5) * (1 + share) - share * .4
            tail = smooth((u - .4 - late) / .5) * (1 + share) - share * .4
            power = smooth((u - .05 - late) / .15) * (1 - smooth((u - .78) / .17))
            if power <= 0 or head - tail < .01:
                continue

            def brush(tone, alpha, tail=tail, head=head):
                line = QLinearGradient(a + way * far * tail, a + way * far * head)
                for at, k in ((0, 0), (.2, .55), (.5, 1), (.8, .6), (1, 0)):
                    line.setColorAt(at, QColor(tone.red(), tone.green(), tone.blue(), round(255 * alpha * k)))
                return line
            thick = max(1.3 / zoom, 4.2 * self.src.height() * wide / self.threads)
            pens = [QPen(brush(tone, .1 * power), thick, cap=Qt.PenCapStyle.FlatCap)
                    for tone in (color.darker(160), color.darker(118), color, color.lighter(125), color, color.darker(118))]
            for t in range(self.threads):
                f = 2 * t / (self.threads - 1) - 1
                line = QPolygonF([a + way * (far * s) + side * self._wave(n, s, f, u, .4) for s in
                                  (tail + (head - tail) * i / self.steps for i in range(self.steps + 1))])
                q.setPen(pens[int(t * 18 / self.threads) % 6])
                q.drawPolyline(line)
                if t in (0, self.threads - 1):
                    rims.append((QPen(brush(color.lighter(118), .34 * power), 1.1 * min(1.4, self.unit)), line))
        q.end()
        p.drawImage(ends, soft)
        for pen, line in rims:
            p.setPen(pen)
            p.drawPolyline(line)

    def _grains(self, p, u):
        size = max(1.0, 1.15 * self.unit ** .5)
        if self.src is not None:
            _a, _way, side, _far = self._road()
            sx, sy, sw, sh = self.src.x(), self.src.y(), self.src.width(), self.src.height()
            nx, ny = side.x(), side.y()
        dx, dy, dw, dh = self.dst.x(), self.dst.y(), self.dst.width(), self.dst.height()
        for color, grains in self.grains.items():
            layers = {}
            for off, on, k, v, silk, stray, pace, big, start in grains:
                t = (u - off) / (on - off)
                if not 0 < t < 1:
                    continue
                bx, by = dx + k * dw, dy + v * dh
                if start is None:
                    s = t ** (1.35 * pace)
                    s = s * s * (3 - 2 * s)                  # lassan indul, és puhán ér oda
                    away = self._wave(silk, s, stray, u)
                    x, y = sx + k * sw, sy + v * sh
                    x, y = x + (bx - x) * s + nx * away, y + (by - y) * s + ny * away
                else:
                    s, turn = (1 - t) ** 1.7, 1.3 * (1 - t)
                    ox, oy = start[0] * math.cos(turn) - start[1] * math.sin(turn), \
                        start[0] * math.sin(turn) + start[1] * math.cos(turn)
                    x, y = bx + ox * dw * s, by + oy * dh * s
                rise = min(1.0, t / .08) if start is None and not self.keep else min(1.0, t / .3)
                level = 2 if rise > .8 else 1 if rise > .4 else 0
                if not self.land and t > .7:             # nincs hol összeállnia: a végén elfogy
                    level = 1 if t < .85 else 0
                layers.setdefault((level, big), []).append(QPointF(x, y))
            for (level, big), points in layers.items():
                p.setPen(QPen(QColor(*(min(255, c) for c in color), (70, 150, 235)[level]), size * (1.55 if big else 1),
                              cap=Qt.PenCapStyle.RoundCap))
                p.drawPoints(points)

    def _wind(self, p, u):
        """Fehér széllökések, végig a két panel közt."""
        if self.src is None:
            return
        a, way, side, far = self._road()
        for level, turns, phase, late, thick in self.streaks:
            t = (u - late) / .42
            if not 0 < t < 1:
                continue
            head, tail = min(1.0, t * 1.45), max(0.0, t * 1.45 - .45)
            points = []
            for i in range(25):
                s = tail + (head - tail) * i / 24
                y = (level + .3 * math.sin(6.283 * turns * s + phase + u * 3)) * (.35 + math.sin(math.pi * s))
                points.append(a + way * (far * (s * 1.1 - .05)) + side * (self.src.height() * y))
            line, glow = QLinearGradient(points[0], points[-1]), math.sin(math.pi * t)
            for width, alpha in ((9, 14), (5, 22), (2.2, 52), (.9, 105)):
                for at, k in ((0, 0), (.45, .7), (.8, 1), (1, 0)):
                    line.setColorAt(at, QColor(238, 250, 252, round(alpha * k * glow)))
                p.setPen(QPen(line, width * thick * self.unit, cap=Qt.PenCapStyle.FlatCap, join=Qt.PenJoinStyle.RoundJoin))
                p.drawPolyline(QPolygonF(points))

    def paint(self, p):
        self._bodies(p, self.u)
        if 0 < self.u < 1:
            self._silk(p, self.u)
            self._grains(p, self.u)
            self._wind(p, self.u)


class Reteg(QWidget):
    """Fedőréteg a főablakon a két ikon közt; a kattintás átmegy rajta."""

    def __init__(self, window, items, length, tick):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.items, self.length, self.tick = items, length, tick
        self.ready = False                                   # az idő csak akkor indul, ha van mit mutatni
        self.fit()
        self.clock = QElapsedTimer()
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self._step)

    def fit(self):
        zone = QRect()
        for item in self.items:
            for rect in (item.src, item.dst):
                if rect is None:
                    continue
                side = round(1.5 * rect.height()) + 24
                zone = zone.united(rect.adjusted(-side, -side, side, side))
        zone &= self.parentWidget().rect()
        if zone != self.geometry():
            self.setGeometry(zone)

    def start(self):
        self.show()
        self.raise_()
        self.timer.start()

    def now(self) -> float:
        return self.clock.elapsed() * felulet.speed() / 1000

    def _step(self):
        now = self.now() if self.ready else 0.0
        for item in self.items:
            item.u = max(0.0, min(1.0, (now - item.delay) / self.length))
        self.tick(now)
        self.update()

    def go(self):
        self.ready = True
        self.clock.restart()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(-self.pos())                             # minden hely a főablakban értendő
        for item in self.items if self.ready else ():
            item.paint(p)
        p.end()


def alone(ctrl) -> bool:
    """Bekapcsolt porhatásnál másoláskor, áthelyezéskor, be- és kicsomagoláskor más látvány nem fut mellette."""
    return hasattr(ctrl, "opt") and ctrl.opt("move_dust", True)


def _icon_box(view, rect, icon) -> QRect:
    """Az ikon helye a fájl celláján vagy során belül."""
    if isinstance(view, QTreeView):
        size = max(36, min(70, 2 * rect.height()))
        return QRect(6, rect.center().y() - size // 2, size, size)
    return layout(rect, view.fontMetrics(), icon, max(32, view.iconSize().width()))[0]


def _hold(view, places):
    if places and hasattr(view, "hold"):                     # a listanézetben a sorok rögtön a helyükre kerülnek
        view.hold(places)


def _release(view):
    if hasattr(view, "release"):
        view.release()


class Porhid(QObject):
    """Figyeli a fájlkezelő műveleteit, és ami új fájlt tesz egy látható panelbe, ahhoz elindítja az effektet."""

    def __init__(self, page):
        super().__init__(page)
        self.page, self.shot, self.runs, self.grown, self.faint = page, None, [], set(), None
        ops = page.ops
        ops.sig_launch.connect(self.launched)
        ops.sig_stats.connect(self.progress)
        ops.sig_archive.connect(self.unpacking)
        ops.sig_placed.connect(self.placed)
        ops.sig_done.connect(self.finished)

    def on(self) -> bool:
        return alone(self.page.ctrl) and not felulet.quiet_motion()

    def _pane(self, folder, but=None):
        for page in self.page.panes():
            if page is not but and page.view.isVisible() and os.path.normpath(page.current()) == folder:
                return page
        return None

    def packs(self, path) -> bool:
        """Csomagolás indul: az archívum porból áll-e majd össze. Ha nem látszana, a régi csomagolási animáció fut."""
        there = self._pane(os.path.dirname(os.path.normpath(path)))
        return there is not None and will_show(there, path)

    def launched(self, paths, dest, move):
        """A művelet indulásakor, amíg a fájlok még a helyükön vannak."""
        self.finished()
        there = self._pane(os.path.normpath(dest)) if paths and self.on() else None
        if there is None:
            return
        here = self._pane(os.path.dirname(os.path.normpath(paths[0])))
        pic = None
        if here is not None:
            pic = TorlesKepe(here.view, paths, sizes=False).picture()
        seen = pic is not None and bool(pic.rects)
        self.shot = (there, here if seen else None, pic if seen else None, self._places(there.view))

    @staticmethod
    def _places(view):
        return view.places() if hasattr(view, "places") else None

    def progress(self, stats):
        """Hosszabb másolásnál a készülő fájl halványan látszik; akkor áll össze, amikor tényleg kész."""
        item = stats.get("item")
        if self.shot is None or not item or item in self.grown:
            return
        there = self.shot[0]
        if os.path.dirname(item) == os.path.normpath(there.current()):
            self._grow(there.view, item)

    def _grow(self, view, path):
        self.grown.add(path)
        self.faint = view
        view.growing = frozenset(self.grown)
        view.viewport().update()

    def unpacking(self, job):
        """Kicsomagoláskor a saját mappa már az elején létrejön: amíg telik, halványan látszik."""
        if job and job[0] and job[3] and self.on():
            there = self._pane(os.path.dirname(os.path.normpath(job[2])))
            if there is not None:
                self._grow(there.view, os.path.normpath(job[2]))

    def finished(self, _text=""):
        """Vége (vagy megszakadt): ami még halvány lenne, az rendesen látszik."""
        view, self.faint, self.shot, self.grown = self.faint, None, None, set()
        if view is not None and view.growing:
            view.growing = frozenset()
            view.viewport().update()

    def placed(self, pairs, move):
        shot, grown = self.shot, self.grown
        self.finished()
        if shot is None:                                     # be- vagy kicsomagolás: nincs előzménye
            if not self.on() or any(a for a, _b in pairs):
                return
            there = self._pane(os.path.dirname(pairs[0][1]))
            if there is None:
                return
            shot = (there, None, None, self._places(there.view))
        there, here, pic, before = shot
        folder = os.path.normpath(there.current())
        pairs = [(a, b) for a, b in pairs if os.path.dirname(b) == folder and (pic is None or a in pic.rects)
                 and not (move and os.path.lexists(a))]
        if not pairs or not there.view.isVisible() or here is not None and not here.view.isVisible():
            return
        if pic is not None:
            pairs.sort(key=lambda pair: (pic.rects[pair[0]].y(), pic.rects[pair[0]].x()))
        for run in list(self.runs):                          # egy nézetben egyszerre egy: az előző rögtön a végére ugrik
            if run.there is there or here is not None and here in (run.here, run.there) or run.here is there:
                run.stop()
        self.runs.append(Atkoltozes(self, there, here, pic, before, pairs[:MAX_TILES], move, grown))


class Atkoltozes:
    """Egy művelet effektje: legfeljebb MAX_TILES ikon, a két nézet közt vagy egyetlen nézetben."""

    def __init__(self, owner, there, here, pic, before, pairs, move, grown):
        self.owner, self.there, self.here = owner, there, here
        self.view, self.from_view = there.view, here.view if here is not None else None
        self.targets, self.folder = [b for _a, b in pairs], there.current()
        self.source = here.current() if here is not None else ""
        window, rnd, one = self.view.window(), random.Random(), len(pairs) == 1
        ratio, port = window.devicePixelRatioF(), self.view.viewport()
        self.icons, self.items, self.starts = [], [], []
        self.scroll = self.from_view.verticalScrollBar().value() if here is not None else 0
        for n, (a, b) in enumerate(pairs):
            if pic is not None:
                icon, src = pic.icons[a], pic.rects[a].translated(self.from_view.viewport().mapTo(window, QPoint(0, 0)))
                size = src.size()
            else:
                icon, src = folder_icon() if os.path.isdir(b) else document_icon(os.path.splitext(b)[1][1:]), None
                side = max(48, self.view.iconSize().width())
                size = QSize(side, side)
            guess = QRect(QPoint(), size)
            guess.moveCenter(port.mapTo(window, port.rect().center()))
            pix = Kep.from_icon(icon, guess, ratio).pix
            item = Szallo(pix, src, guess, rnd, n * STAGGER, not one, keep=not move)
            item.ghost = b in grown
            self.icons.append(icon)
            self.items.append(item)
            self.starts.append(src)
        self.fixed = False                                   # a panel közepén áll össze, mert a fájl nem látszik
        self.length = BORN if pic is None else LONG if one else SHORT
        self.view.unborn = frozenset(self.targets)
        self.held = move and pic is not None and bool(pic.places)
        if self.held:
            _hold(self.from_view, pic.places)
        self.opening = bool(before) and self.view is not self.from_view
        if self.opening:                                     # a cél fájljai is szép lassan nyitnak helyet
            _hold(self.view, before)
        self.since = QElapsedTimer()
        self.since.start()
        self.layer = Reteg(window, self.items, self.length, self.tick)
        if pic is not None:
            self._go()
        self.layer.start()

    def _go(self):
        self.layer.go()
        if self.owner.page.ctrl.opt("glass_break_sound", True):
            play_sound(self.length)

    def _middle(self):
        """A lista nem gördül el: az első új ikon a panel közepén áll össze, aztán elhalványul."""
        item, port = self.items[0], self.view.viewport()
        item.dst.moveCenter(port.mapTo(self.view.window(), port.rect().center()))
        item.land = item.fade = self.fixed = True
        self.items = self.layer.items = [item]
        self.view.unborn = frozenset()
        self.layer.fit()
        self._go()

    def _seat(self, path, icon):
        """(hely, látszik-e) a cél panelben; None, ha a fájl még nem jelent meg benne."""
        view = self.view
        index = self.there.model.index(path)
        rect = view.visualRect(index) if index.isValid() else QRect()
        if rect.isEmpty():
            return None
        box = _icon_box(view, rect, icon)
        port = view.viewport().rect()
        seen = port.contains(box.center())
        if not seen:                                         # a látszó részen kívül van: a panel széléig száll
            middle = box.center()
            box.moveCenter(QPoint(max(port.left(), min(port.right(), middle.x())),
                                  max(port.top(), min(port.bottom(), middle.y()))))
        return box.translated(view.viewport().mapTo(view.window(), QPoint(0, 0))), seen

    def _lost(self) -> bool:
        """Másik mappa vagy nézet van már ott: nincs mit folytatni."""
        if not self.view.isVisible() or self.there.view is not self.view or self.there.current() != self.folder:
            return True
        return self.here is not None and (not self.from_view.isVisible() or self.here.view is not self.from_view
                                          or self.here.current() != self.source)

    def tick(self, now):
        if self._lost() or now >= self.length + self.items[-1].delay:
            self.stop()
            return
        if self.fixed:
            return
        seats = [self._seat(path, icon) for path, icon in zip(self.targets, self.icons)]
        waiting = None in seats
        if waiting and self.since.elapsed() > 1000 * FIND and not self.layer.ready:
            self._middle()                                   # nem jelent meg (például rejtett fájl)
            return
        late = self.since.elapsed() > 1000 * FIND
        for item, seat in zip(self.items, seats):
            if seat is not None:
                item.dst, item.land = seat
            elif late:
                item.land = False
        if self.from_view is not None:
            down = self.scroll - self.from_view.verticalScrollBar().value()
            for item, start in zip(self.items, self.starts):
                item.src = start.translated(0, down)
        if not waiting and not self.layer.ready:
            if not any(item.land for item in self.items):
                if self.since.elapsed() > 1000 * SETTLE:     # a semmiből, a látszó részen kívül
                    self._middle()
                return
            self._go()
        if self.opening and (not waiting or late):
            self.opening = False
            _release(self.view)
        if self.held and all(item.u > LEAVE[1] + .02 for item in self.items):
            self.held = False
            _release(self.from_view)
        ready = {path for item, path in zip(self.items, self.targets) if item.u > LAND[1] + .02}
        if ready & self.view.unborn:                         # ami összeállt, azt a nézet rajzolja tovább, felirattal
            self.view.unborn -= ready
            self.view.viewport().update()
        self.layer.fit()

    def stop(self):
        if self not in self.owner.runs:
            return
        self.owner.runs.remove(self)
        self.layer.timer.stop()
        self.layer.hide()
        self.layer.deleteLater()
        for view in filter(None, (self.from_view, self.view)):
            _release(view)
        self.view.unborn = frozenset()
        self.view.viewport().update()


class Proba(Reteg):
    """Kipróbálás a Beállításokból egy mintaképen, fájlhoz nem nyúl. how: "copy", "move" vagy "pack"."""
    finished = pyqtSignal()

    def __init__(self, window, center, how):
        size = max(64, min(150, window.width() // 6, window.height() // 4))
        away = min(2 * size, max(size, window.width() // 2 - size))
        dst = QRect(0, 0, size, size)
        dst.moveCenter(center if how == "pack" else center + QPoint(away, 0))
        src = None if how == "pack" else dst.translated(-2 * away, 0)
        pix = Kep.from_icon(document_icon("zip" if how == "pack" else "mp4"), dst, window.devicePixelRatioF()).pix
        super().__init__(window, [Szallo(pix, src, dst, random.Random(), keep=how == "copy")],
                         BORN if how == "pack" else LONG, self._at)
        self._over = False

    @classmethod
    def play(cls, window, center, how, sound=True):
        layer = cls(window, center, how)
        layer.start()
        layer.go()
        if sound:
            play_sound(layer.length)
        return layer

    def _at(self, now):
        if now >= self.length + .5:                          # a kész kép még egy pillanatig látszik
            self.stop()

    def stop(self):
        if self._over:
            return
        self._over = True
        self.timer.stop()
        self.hide()
        self.finished.emit()
        self.deleteLater()
