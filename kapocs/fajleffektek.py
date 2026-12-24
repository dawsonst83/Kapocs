"""Az Extrák üvegeffektjei a fájlkezelő valódi ikonjain: buborék, összeolvadás, csattanás, névütközés,
fényszálak a kijelölt elemek között, fénykarika a mappára kattintáskor, súrlódási csík gyors húzáskor.

A rajzoló réteg (GlassFx) a fájlok fölött van, az egérnek átlátszó, és csak akkor dolgozik, ha van mit
mutatni. A húzás és az áthelyezés nélküle is ugyanúgy működik."""
import math
import os
import random
import time
from functools import partial

from PyQt6.QtCore import QMimeData, QModelIndex, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import (QColor, QDrag, QIcon, QLinearGradient, QPainter, QPainterPath, QPaintEvent, QPen, QPixmap,
                         QRadialGradient)
from PyQt6.QtWidgets import QListView, QTreeView, QWidget

from . import extra_uveg, felulet
from .common import on_dark
from .fajljelenetek import Scenes
from .porszallas import alone

GLIDE = .45                                    # törlés után a többi fájl ennyi idő alatt csúszik a helyére
AMBER = QColor("#FFA348")
DIVE = .42                                     # a belemerülés hossza másodpercben
TRAIL = .8                                     # a súrlódási csík ennyi másodpercig látszik a húzott fájl mögött


def bubble_pixmap(icons, count, scale=1.0) -> QPixmap:
    """Üveggömb a húzott fájlokkal; kettőtől a darabszám is látszik."""
    side = 118 if count < 2 else min(168, 132 + 6 * count)
    pix = QPixmap(round(side * scale), round(side * scale))
    pix.setDevicePixelRatio(scale)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    ball = QRectF(4, 4, side - 8, side - 8)
    c, r = ball.center(), ball.width() / 2
    body = QRadialGradient(c, r)
    for at, color in ((0, QColor(150, 226, 248, 26)), (.72, QColor(120, 206, 236, 44)),
                      (.93, QColor(190, 242, 255, 120)), (1, QColor(236, 252, 255, 170))):
        body.setColorAt(at, color)
    p.setPen(QPen(QColor(255, 255, 255, 215), 1.6))
    p.setBrush(body)
    p.drawEllipse(ball)
    shown = icons[:5]
    size = {1: 62, 2: 50, 3: 46}.get(len(shown), 40)
    for i, icon in enumerate(shown):
        a = i * 2.4 - 1.2
        d = 0 if len(shown) == 1 else r * (.34 if len(shown) == 2 else .44)
        p.save()
        p.translate(c.x() + math.cos(a) * d, c.y() + math.sin(a) * d)
        p.rotate(0 if len(shown) == 1 else (-10, 8, -6, 11, -8)[i])
        icon.paint(p, QRect(-size // 2, -size // 2, size, size))
        p.restore()
    p.setPen(Qt.PenStyle.NoPen)
    shine = QRadialGradient(c.x() - r * .4, c.y() - r * .52, r * .36)
    shine.setColorAt(0, QColor(255, 255, 255, 220))
    shine.setColorAt(.35, QColor(255, 255, 255, 80))
    shine.setColorAt(1, QColor(255, 255, 255, 0))
    p.setBrush(shine)
    p.drawEllipse(ball)
    if count > 1:
        font = p.font()
        font.setBold(True)
        font.setPixelSize(15)
        p.setFont(font)
        text = str(count)
        width = max(28, p.fontMetrics().horizontalAdvance(text) + 16)
        badge = QRectF(side - width - 6, 8, width, 26)
        p.setBrush(QColor("#F4FDFF"))
        p.setPen(QPen(QColor(20, 60, 78, 90), 1))
        p.drawRoundedRect(badge, 13, 13)
        p.setPen(QColor("#12384C"))
        p.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    return pix


class _BubbleDrag:
    """A nézetek saját húzása: ugyanaz az adat, a kép egy üvegbuborék."""
    fx = None

    def startDrag(self, actions):
        fx = self.fx
        if fx is None or not fx.on("fBub"):
            try:
                super().startDrag(actions)
            finally:
                if fx is not None:
                    fx.leave()
            return
        rows = [i for i in self.selectedIndexes() if i.column() == 0]
        mime = self.model().mimeData(rows) if rows else None
        if not isinstance(mime, QMimeData):
            return
        icons = [icon for icon in (i.data(Qt.ItemDataRole.DecorationRole) for i in rows[:5]) if isinstance(icon, QIcon)]
        pix = bubble_pixmap(icons, len(rows), self.devicePixelRatioF())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(pix)
        side = pix.deviceIndependentSize()
        drag.setHotSpot(QPoint(round(side.width() / 2), round(side.height() / 2)))
        try:
            drag.exec(actions, Qt.DropAction.CopyAction)
        finally:
            fx.leave()


class IconView(_BubbleDrag, QListView):
    light = None                               # a napszak fénye (fajlfenyek.IconLight)
    glass = None                               # az elmozdított fájlok szellemképe (fajluveg.GlassDetails)
    held = None                                # {útvonal: hely}: törlés után a többi fájl egy ideig itt marad
    since = None                               # ekkor indultak el a végleges helyükre
    glide = None
    unborn = frozenset()                       # ezek még csak most állnak össze a porból (porszallas.py)
    growing = frozenset()                      # ezek még másolódnak: halványak, a végén állnak össze

    # --- törléskor üresen marad a hely, amíg az ikon porrá válik (szelfujas.py)
    def places(self) -> dict:
        """{útvonal: hely} a látható fájlokról és a következő sorokról."""
        model, root, out = self.model(), self.rootIndex(), {}
        port = self.viewport().rect()
        for row in range(model.rowCount(root)):
            index = model.index(row, 0, root)
            rect = super().visualRect(index)
            if rect.top() > port.bottom() + 2 * max(1, rect.height()):
                break
            if rect.bottom() >= port.top():
                out[model.filePath(index)] = rect
        return out

    def hold(self, places):
        if self.glide is None:
            self.glide = QTimer(self, interval=16)
            self.glide.timeout.connect(self._glide_on)
        self.glide.stop()
        self.held, self.since = places, None
        self.viewport().update()

    def release(self, smooth=True):
        """A többi fájl a helyére csúszik, vagy rögtön ott van."""
        if self.held is None:
            return
        if smooth and self.isVisible() and not felulet.quiet_motion():
            if self.since is None:
                self.since = time.monotonic()
                self.glide.start()
            return
        self.glide.stop()
        self.held = self.since = None
        self.viewport().update()

    def _glide_on(self):
        if self.since is None or time.monotonic() - self.since >= GLIDE:
            self.release(False)
        else:
            self.viewport().update()

    def visualRect(self, index):
        rect = super().visualRect(index)
        if self.held is None or not index.isValid():
            return rect
        old = self.held.get(self.model().filePath(index))
        if old is None or self.since is None:
            return rect if old is None else QRect(old)
        t = min(1.0, (time.monotonic() - self.since) / GLIDE)
        left = 1 - t * t * (3 - 2 * t)                       # ennyi van még hátra az útból
        return rect.translated(round((old.x() - rect.x()) * left), round((old.y() - rect.y()) * left))

    def indexAt(self, pos):
        if self.held is None:
            return super().indexAt(pos)
        for path, old in self.held.items():                  # az az elem, amelyik ott látszik
            if self.since is not None or old.contains(pos):
                index = self.model().index(path)
                if index.isValid() and index.parent() == self.rootIndex() and self.visualRect(index).contains(pos):
                    return index
        return QModelIndex()

    def mousePressEvent(self, event):
        if self.held is not None and not self.indexAt(event.position().toPoint()).isValid():
            self.release(False)                              # a kijelölőkeret a végleges helyekkel számol
        super().mousePressEvent(event)

    def scrollContentsBy(self, dx, dy):
        self.release(False)
        super().scrollContentsBy(dx, dy)

    def resizeEvent(self, event):
        self.release(False)
        super().resizeEvent(event)

    def setRootIndex(self, index):
        self.release(False)
        super().setRootIndex(index)

    def paintEvent(self, event):
        if self.held is not None:                            # a Qt a végleges helyek szerint válogatná ki, mit rajzoljon
            event = QPaintEvent(self.viewport().rect())
        start = time.perf_counter()
        if self.light is not None:
            self.light.paint_beam(self, event.region())
        if self.glass is not None:
            self.glass.motion.paint_wind(self)
            self.glass.paint_ghosts(self)
        super().paintEvent(event)
        if self.glass is not None:
            self.glass.painted((time.perf_counter() - start) * 1000)


class DetailView(_BubbleDrag, QTreeView):
    fill = None                                # töltődő felirat (fajltoltes.CaptionFill)
    unborn = growing = frozenset()             # mint az ikonnézetben

    def drawRow(self, painter, option, index):
        if self.unborn and self.model().filePath(index) in self.unborn:
            return
        super().drawRow(painter, option, index)
        if self.fill is not None and self.fill.loads:
            self.fill.paint_row(painter, self, option, index)


class GlassFx(QWidget):
    """A fájlok fölötti rajzoló réteg; a két panelé közös."""
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.goal = None                       # (terület, mappa ikonja vagy None, fölötte van-e, közelség 0–1)
        self.cursor = QPointF()
        self.k = 0.0                           # az összeolvadás mértéke
        self.clash, self.clash_key = 0, None
        self.flights, self.flashes, self.waiting = [], [], []
        self.rings = []                        # fénykarikák
        self.dives = []                        # belemerülés: (ikon, honnan, a panel területe, kezdet)
        self.trail, self.sparks = [], []       # súrlódási csík: (hely, idő, erő), és a szikrái
        self.pull = (QPointF(), 0.0, 0.0)      # a húzás utolsó helye, ideje és sebessége
        self.nets, self.glow = [], 0.0         # fényszálak: panelenként egy háló, és a fényük
        self.net_due = self.net_since = self.seen = 0.0
        self.phase, self.linked = 0.0, False
        self.dirty = QRect()
        self.scenes = Scenes(self)
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.step)
        self.hide()

    # --- kapcsolók
    def on(self, key) -> bool:
        # csökkentett mozgásnál csak az állóképek maradnak: a buborék és a figyelmeztetés
        return (extra_uveg.active(self.page.ctrl.settings, key)
                and (key in ("fBub", "fTense", "fThread", "fBridge", "fStamp") or not felulet.quiet_motion()))

    # --- húzás közben
    def _place(self, view, rect) -> QRectF:
        return QRectF(QRect(view.viewport().mapTo(self.page, rect.topLeft()) - self.pos(), rect.size()))

    def dragged(self, view, pos):
        """Húzás közben minden mozdulatnál: gyors mozgásnál fénycsík marad az elemek mögött."""
        if not self.on("fTrail"):
            return
        self.setGeometry(self.page.panes_rect())
        now = time.monotonic()
        spot = QPointF(view.viewport().mapTo(self.page, pos) - self.pos())
        last, then, speed = self.pull
        way, gone = math.hypot(spot.x() - last.x(), spot.y() - last.y()), max(.001, now - then)
        if gone > .14:                                       # megállt, vagy új húzás kezdődött
            speed = 0.0
            self.trail.clear()
        else:
            speed += (way / gone - speed) * min(1.0, gone / .04)
        self.pull = (spot, now, speed)
        power = max(0.0, min(1.0, (speed - 600) / 1200))
        if not power:
            return
        self.trail.append((spot, now, power))
        for _ in range(min(2 + int(way / 26), 150 - len(self.sparks))):
            at = spot + (last - spot) * random.random() + QPointF(random.uniform(-37, 37), random.uniform(-37, 37))
            self.sparks.append((at, now, random.uniform(.56, 1.32), random.uniform(.7, 2.1), power))
        self.wake()

    def _paint_trail(self, p, now):
        dark, points = on_dark(), self.trail
        if len(points) > 2:
            power = max(a * max(0.0, 1 - (now - t) / TRAIL) for _spot, t, a in points)
            soft, core = ((150, 226, 244), (240, 254, 255)) if dark else ((0, 140, 184), (0, 104, 150))
            for wide, alpha, color in ((46, .16, soft), (30, .2, soft), (3, .6, core)):
                one, other = [], []
                for n, (spot, t, _a) in enumerate(points):
                    way = points[min(len(points) - 1, n + 1)][0] - points[max(0, n - 1)][0]
                    long = math.hypot(way.x(), way.y()) or 1
                    half = wide * math.sqrt(max(0.0, 1 - (now - t) / TRAIL)) / long
                    side = QPointF(-way.y() * half, way.x() * half)
                    one.append(spot + side)
                    other.append(spot - side)
                path = QPainterPath(one[0])
                for spot in one[1:] + other[::-1]:
                    path.lineTo(spot)
                path.closeSubpath()
                path.setFillRule(Qt.FillRule.WindingFill)
                light = QLinearGradient(points[0][0], points[-1][0])
                light.setColorAt(0, QColor(*color, 0))
                light.setColorAt(1, QColor(*color, round(255 * alpha * power)))
                p.fillPath(path, light)
        p.setPen(Qt.PenStyle.NoPen)
        for spot, t, life, size, a in self.sparks:
            left = 1 - (now - t) / life
            if left > 0:
                p.setBrush(QColor(*((238, 252, 255) if dark else (0, 104, 150)), round(217 * left * a)))
                p.drawEllipse(spot, size, size)

    def _nearest(self, view, model, pos):
        """A legközelebbi mappa az ikonnézetben: (index, közelség)."""
        grid = view.gridSize()
        best, near = None, 0.0
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                index = view.indexAt(pos + QPoint(dx * grid.width(), dy * grid.height()))
                if not index.isValid() or not os.path.isdir(model.filePath(index)):
                    continue
                c = view.visualRect(index).center()
                gone = math.hypot(c.x() - pos.x(), c.y() - pos.y()) / max(1, grid.width())
                k = max(0.0, min(1.0, (1.25 - gone) / .75))
                if k > near:
                    best, near = index, k
        return best, near

    def hover(self, view, model, pos, folder, rect, paths, whole) -> bool:
        """Húzás a nézet fölött. whole: a panel üres részén, vagyis a megnyitott mappába kerülne.
        Igaz, ha a célt ez a réteg jelöli, és nem kell a kijelölő keret."""
        melt, tense = self.on("fMelt"), self.on("fTense")
        self.setGeometry(self.page.panes_rect())             # a helyek ehhez képest értendők
        self.cursor = QPointF(view.viewport().mapTo(self.page, pos) - self.pos())
        self.scenes.pull(paths)
        self._tell_glass(view, pos, folder if not whole else "", paths)
        if not melt and not tense:
            return False
        goal = None
        if folder:
            icon = None
            if not whole and isinstance(view, QListView):
                icon = (view.indexAt(pos).data(Qt.ItemDataRole.DecorationRole), view.iconSize())
            goal = (self._place(view, rect), icon, True, 1.0)
        elif melt and isinstance(view, QListView):
            index, near = self._nearest(view, model, pos)
            path = os.path.normpath(model.filePath(index)) if index is not None else ""
            if index is not None and path not in map(os.path.normpath, paths):
                goal = (self._place(view, view.visualRect(index)),
                        (index.data(Qt.ItemDataRole.DecorationRole), view.iconSize()), False, near)
        self.goal = goal if melt or folder else None
        self.clash = self._clashes(folder, paths) if tense and folder else 0
        self.melt = melt
        self.whole = whole
        self.wake()
        return bool(folder) and (melt or bool(self.clash))

    def _clashes(self, folder, paths) -> int:
        """Hány ugyanilyen nevű elem van már a célban. Egy célhoz egyszer nézi meg."""
        key = (folder, tuple(paths[:200]))
        if key != self.clash_key:
            self.clash_key = key
            self.clash_count = sum(os.path.lexists(os.path.join(folder, os.path.basename(os.path.normpath(p))))
                                   for p in paths[:200])
        return self.clash_count

    def _tell_glass(self, view, pos, folder, paths):
        """A húzott elem színe átdereng a feliratokon, és a célmappában megmozdul a folyadék."""
        for page in self.page.panes():
            page.glass.motion.dragged_over(pos if view is page.icons else None, folder, paths)

    def leave(self):
        self.goal, self.clash, self.clash_key = None, 0, None
        self.scenes.dragged_out()
        for page in self.page.panes():
            page.glass.motion.dragged_over(None, "", ())
        self.wake()

    def dropped(self, view, pos, folder, rect, paths, whole):
        """Elengedés: a fájlok ívben a mappába hullanak."""
        dust = alone(self.page.ctrl)                         # akkor csak a porhatás fut (porszallas.py)
        for page in self.page.panes():
            if view is page.icons and not whole and not dust:
                page.glass.motion.kick(folder, 1.6)
        if self.on("fMelt") and not whole and not self.clash and not dust:
            from .fajlikonok import document_icon, folder_icon
            start = QPointF(view.viewport().mapTo(self.page, pos) - self.pos())
            end = self._place(view, rect)
            now = time.monotonic()
            for n, path in enumerate(paths[:6]):
                icon = folder_icon() if os.path.isdir(path) else document_icon(path.rpartition(".")[2])
                self.flights.append((icon, start + QPointF((n - 2) * 9, -6), QPointF(end.center().x(), end.top() + 26),
                                     now + n * .07, end))
        self.leave()

    # --- megérkezés
    def arrived(self, paths):
        """Az elkészült másolás vagy áthelyezés elemei: amelyik látszik, arra üvegkeret villan."""
        if paths and self.on("fGlint") and not alone(self.page.ctrl):
            self.setGeometry(self.page.panes_rect())
            self.waiting = [(path, time.monotonic() + 2.5) for path in paths[:24]]
            self.wake()

    def _look_for_arrivals(self, now):
        left = []
        for path, until in self.waiting:
            for page in self.page.panes():
                if os.path.dirname(path) != os.path.normpath(page.current()):
                    continue
                index = page.model.index(path)
                rect = page.view.visualRect(index) if index.isValid() else QRect()
                if rect.isValid() and page.view.viewport().rect().intersects(rect):
                    if isinstance(page.view, QTreeView):
                        rect.setLeft(0)
                        rect.setRight(page.view.viewport().width() - 1)
                    self.flashes.append((self._place(page.view, rect), now + min(.5, len(self.flashes) * .06)))
                    break
            else:
                if now < until:
                    left.append((path, until))
        self.waiting = left

    # --- belemerülés
    def dive(self, page, path):
        """Mappa megnyitásakor az ikonja ránk nő és eltűnik; alatta már az új mappa látszik."""
        view = page.icons
        if not self.on("fDive") or page.view is not view or not view.isVisible():
            return
        index = page.model.index(path)
        rect = view.visualRect(index) if index.isValid() else QRect()
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if not rect.isValid() or not rect.intersects(view.viewport().rect()) or not isinstance(icon, QIcon):
            return
        self.setGeometry(self.page.panes_rect())
        side = view.iconSize().width()
        cell = self._place(view, rect)
        box = QRectF(cell.center().x() - side / 2, cell.top() + 4, side, side)
        self.dives = [(icon, box, self._place(view, view.viewport().rect()), time.monotonic())]
        self.wake()

    def _paint_dive(self, p, dive, now):
        icon, box, port, start = dive
        t = (now - start) / DIVE
        if not 0 <= t < 1:
            return
        u = t * t * (3 - 2 * t)
        side = box.width() + (max(port.width(), port.height()) * 1.5 - box.width()) * u ** 1.6
        c = box.center() + (port.center() - box.center()) * u
        p.save()
        p.setClipRect(port)
        p.setOpacity(.9 * (1 - t) ** 1.3)
        p.drawPixmap(QRectF(c.x() - side / 2, c.y() - side / 2, side, side), icon.pixmap(QSize(256, 256)),
                     QRectF(icon.pixmap(QSize(256, 256)).rect()))
        p.restore()

    # --- fénykarika
    def clicked(self, view, index):
        """Mappára kattintva három fényhullám fut szét, szikrákkal. Megnyitás után a mappa tartalma fölött fut tovább."""
        from PyQt6.QtWidgets import QApplication
        page = next((page for page in self.page.panes() if view in (page.icons, page.tree)), None)
        if (page is None or not index.isValid() or not self.on("fHalo") or QApplication.keyboardModifiers()
                or not os.path.isdir(page.model.filePath(index))):
            return
        self.setGeometry(self.page.panes_rect())
        cell = self._place(view, view.visualRect(index.siblingAtColumn(0)))
        size = view.iconSize()
        if isinstance(view, QTreeView):
            center, unit = QPointF(cell.left() + 12, cell.center().y()), .62
        else:
            center = QPointF(cell.center().x(), cell.top() + 4 + size.height() / 2)
            unit = max(.75, min(1.3, size.width() / 78))
        icon = index.siblingAtColumn(0).data(Qt.ItemDataRole.DecorationRole)
        tint = self.page.light._color(icon) if isinstance(icon, QIcon) else QColor("#8FE8FF")
        sparks = [(n / 96 * math.tau + random.uniform(-.025, .025), random.uniform(-6, 6),
                   .5 + random.random() ** 2 * 1.5, random.uniform(.4, 1)) for n in range(96)]
        clip = QPainterPath()
        clip.addRect(self._place(view, view.viewport().rect()))
        for box in self._covers(page):
            hole = QPainterPath()
            hole.addRect(box)
            clip = clip.subtracted(hole)
        self.rings = self.rings[-2:] + [(center, time.monotonic(), sparks, unit, tint, clip)]
        self.wake()

    def _paint_ring(self, p, ring, now):
        center, start, sparks, unit, tint, clip = ring
        dark = on_dark()
        core = QColor(240, 253, 255) if dark else QColor(0, 104, 150)
        p.save()
        p.setClipPath(clip)
        for k, weight in enumerate((1, .62, .36)):
            t = (now - start - k * .17) / 1.45
            if not 0 < t < 1:
                continue
            r = (60 + 250 * (1 - (1 - t) ** 2.1)) * unit
            shine = (1 - t) ** 1.25 * weight
            p.setBrush(Qt.BrushStyle.NoBrush)
            for color, alpha, width in ((tint, .2, 13), (tint, .42, 5), (core, .7, 1.2)):
                p.setPen(QPen(QColor(color.red(), color.green(), color.blue(), round(255 * alpha * shine)),
                              width * unit * (1 - t * .6)))
                p.drawEllipse(center, r, r)
            p.setPen(Qt.PenStyle.NoPen)
            for angle, off, size, light in sparks:
                d = r + off * unit * (1 + t)
                p.setBrush(QColor(core.red(), core.green(), core.blue(), round(255 * shine * light)))
                p.drawEllipse(center + QPointF(math.cos(angle + k * .03) * d, math.sin(angle + k * .03) * d),
                              size * unit, size * unit)
        p.restore()

    # --- fényszálak a kijelölt elemek között
    def watch(self, view):
        """A nézet kijelölésének, kattintásainak és görgetésének követése."""
        view.clicked.connect(partial(self.clicked, view))
        view.selectionModel().selectionChanged.connect(self.recheck)
        for bar in (view.verticalScrollBar(), view.horizontalScrollBar()):
            bar.valueChanged.connect(self.recheck)

    def recheck(self, *_):
        self.net_due = 0.0
        self.wake()

    @staticmethod
    def _visible_rows(view):
        """A nézetben éppen látható elemek; nagy mappában sem járja végig az összeset."""
        port = view.viewport().rect()
        if isinstance(view, QTreeView):
            index = view.indexAt(QPoint(4, 1))
            while index.isValid() and view.visualRect(index).top() < port.bottom():
                yield index.siblingAtColumn(0)
                index = view.indexBelow(index)
            return
        grid, seen = view.gridSize(), set()
        if grid.width() < 8 or grid.height() < 8:
            return
        for y in range(grid.height() // 4, port.height() + grid.height() // 2, grid.height() // 2):
            for x in range(grid.width() // 4, port.width() + grid.width() // 2, grid.width() // 2):
                index = view.indexAt(QPoint(x, y))
                if index.isValid() and index.row() not in seen:
                    seen.add(index.row())
                    yield index

    def _find_nets(self) -> list:
        """Panelenként a látható kijelölt ikonok helye, a legrövidebb összekötő szálak és a rajz határa."""
        nets, threads, bridge = [], self.on("fThread"), self.on("fBridge")
        if not threads and not bridge:
            return nets
        for page in self.page.panes():
            view = page.view
            picked = view.selectionModel().selection()       # tartományok: sok ezer fájlnál is gyors
            count = sum(picked[n].height() for n in range(min(3, len(picked))))
            if not view.isVisible() or count < 2 or not threads and count > 2:
                continue
            chosen, size = view.selectionModel(), view.iconSize()
            icons = []
            for index in self._visible_rows(view):
                if chosen.isSelected(index):
                    cell = self._place(view, view.visualRect(index))
                    if isinstance(view, QTreeView):
                        side = size.height() if size.isValid() and size.height() > 0 else 22
                        icons.append(QRectF(cell.left() + 3, cell.center().y() - side / 2, side, side))
                    else:
                        icons.append(QRectF(cell.center().x() - size.width() / 2, cell.top() + 4,
                                            size.width(), size.height()))
                    if len(icons) == 90:
                        break
            if len(icons) > 1:
                port = self._place(view, view.viewport().rect())
                tints = None                                 # két kijelölt elem között híd: a két végének a színe
                if bridge and count == 2:
                    ends = [i for i in self._visible_rows(view) if chosen.isSelected(i)]
                    tints = [self.page.light._color(i.data(Qt.ItemDataRole.DecorationRole)).name() for i in ends]
                nets.append((icons, self._links([box.center() for box in icons]), port, self._covers(page), tints))
        return nets

    def _covers(self, page) -> list:
        """Ami a fájlok fölött van: a szál ezek alatt fut."""
        tops = [page.ftree, page.drawer, self.page.preview, self.page.drive_picker]
        return [QRectF(QRect(top.mapTo(self.page, QPoint(0, 0)) - self.pos(), top.size()))
                for top in tops if top is not None and top.isVisible()]

    @staticmethod
    def _links(points) -> list:
        """A pontokat összekötő legrövidebb háló (Prim)."""
        first = points[0]
        left = {i: (math.hypot(p.x() - first.x(), p.y() - first.y()), 0) for i, p in enumerate(points) if i}
        links = []
        while left:
            near = min(left, key=left.get)
            links.append((left.pop(near)[1], near))
            c = points[near]
            for i, (d, _from) in left.items():
                new = math.hypot(points[i].x() - c.x(), points[i].y() - c.y())
                if new < d:
                    left[i] = (new, near)
        return links

    def _step_nets(self, now) -> bool:
        """Igaz, ha a szálakat újra kell rajzolni. Nyugalomban 12 másodperc után megállnak, hogy ne terheljék a gépet."""
        gone, self.seen = min(.1, now - self.seen), now
        if now >= self.net_due:
            self.net_due = now + .25
            area = self.page.panes_rect()
            if self.geometry() != area:
                self.setGeometry(area)
            found = self._find_nets()
            self.linked = bool(found)
            if found and found != self.nets:
                self.nets, self.net_since = found, now
        want = 1.0 if self.linked and not self.goal else 0.0
        was = self.glow
        self.glow += (want - self.glow) * min(1.0, gone * 7)
        if abs(want - self.glow) < .01:
            self.glow = want
        if not self.glow and not want:
            self.nets = [] if not self.linked else self.nets
        rest = 12 - (now - self.net_since)
        moving = rest > 0 and self.glow > 0 and not felulet.quiet_motion()
        if moving:
            self.phase += gone * min(1.0, rest / 3)
        return moving or was != self.glow or self.net_since == now

    def _paint_net(self, p, net):
        icons, links, port, covers, tints = net
        if tints:
            self._paint_bridge(p, net)
            return
        k, t = self.glow, self.phase
        clip = QPainterPath()
        clip.addRect(port)
        behind = QPainterPath()
        for box in icons:                                    # a szál az ikon mögül indul
            inset = box.width() * .13
            behind.addRoundedRect(box.adjusted(inset, inset, -inset, -inset), 6, 6)
        for box in covers:
            behind.addRect(box)
        behind.setFillRule(Qt.FillRule.WindingFill)
        p.save()
        p.setClipPath(clip.subtracted(behind))
        dark = on_dark()
        if dark:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        edge, core = (QColor(110, 214, 246), QColor(226, 252, 255)) if dark else (QColor(0, 122, 168), QColor(0, 164, 204))

        def ink(color, alpha):
            return QColor(color.red(), color.green(), color.blue(), max(0, min(255, round(255 * alpha))))
        for box in icons:
            r = max(18.0, box.width() * .8)
            halo = QRadialGradient(box.center(), r)
            halo.setColorAt(.3, ink(edge, .34 * k))
            halo.setColorAt(1, ink(edge, 0))
            p.fillRect(QRectF(box.center() - QPointF(r, r), box.center() + QPointF(r, r)), halo)
        p.setBrush(Qt.BrushStyle.NoBrush)
        most = 34.0 if icons[0].width() >= 30 else 7.0       # a listában ne takarja a neveket
        strands = (0, 1, 2) if len(links) <= 14 else (1,)
        for n, (i, j) in enumerate(links):
            a, b = icons[i].center(), icons[j].center()
            d = max(1.0, math.hypot(b.x() - a.x(), b.y() - a.y()))
            along, side = (b - a) / 3, QPointF(-(b.y() - a.y()) / d, (b.x() - a.x()) / d)
            wide = min(most, d * .16)
            for s in strands:
                bend = wide * (s - 1) * 1.1
                sway = min(most * .3, d * .07)
                c1 = a + along + side * (bend + sway * math.sin(t * .9 + s * 2.1 + n))
                c2 = b - along + side * (bend + sway * math.sin(t * 1.3 + s * 1.7 + n * 1.9 + 2))
                path = QPainterPath(a)
                path.cubicTo(c1, c2, b)
                for color, alpha, width in ((edge, .15, 8), (core, .95 if s == 1 else .55, 1.9 if s == 1 else 1.2)):
                    p.setPen(QPen(ink(color, alpha * k), width, cap=Qt.PenCapStyle.RoundCap))
                    p.drawPath(path)
                if felulet.quiet_motion():
                    continue
                u = (t * .17 + s * .34 + n * .21) % 1.0      # végigfutó fénypont
                v = 1 - u
                spot = a * v ** 3 + c1 * (3 * v * v * u) + c2 * (3 * v * u * u) + b * u ** 3
                r = 9 * math.sin(math.pi * u) + .5
                light = QRadialGradient(spot, r)
                light.setColorAt(0, ink(QColor("white") if dark else edge, k))
                light.setColorAt(1, ink(core, 0))
                p.fillRect(QRectF(spot - QPointF(r, r), spot + QPointF(r, r)), light)
        p.restore()

    @staticmethod
    def _bridge_line(a, b, unit) -> tuple:
        """(a híd ívének teteje, a közepének fél vastagsága): minél messzebb a két elem, annál vékonyabb."""
        far = max(1.0, math.hypot(b.x() - a.x(), b.y() - a.y()))
        side = QPointF(-(b.y() - a.y()) / far, (b.x() - a.x()) / far)
        if side.y() > 0 or side.y() == 0 and side.x() < 0:
            side = -side                                     # mindig fölfelé ível
        return (a + b) / 2 + side * (34 * unit + far * .1) * 1.5, max(1.0, 12 * math.exp(-far / (230 * unit))) * unit

    def _paint_bridge(self, p, net):
        icons, _links, port, covers, tints = net
        unit, k = max(.35, min(1.4, icons[0].width() / 78)), self.glow
        a, b = (box.center() - QPointF(0, box.height() * .22) for box in icons)
        top, thin = self._bridge_line(a, b, unit)
        one, other = [], []
        for n in range(41):
            u = n / 40
            v = 1 - u
            way = (top - a) * (2 * v) + (b - top) * (2 * u)
            long = math.hypot(way.x(), way.y()) or 1
            half = thin + (9 * unit - thin) * abs(2 * u - 1) ** 3.2
            side, spot = QPointF(-way.y() / long, way.x() / long) * half, a * v * v + top * (2 * v * u) + b * u * u
            one.append(spot + side)
            other.append(spot - side)
        path = QPainterPath(one[0])
        for spot in one[1:] + other[::-1]:
            path.lineTo(spot)
        path.closeSubpath()
        clip, holes = QPainterPath(), QPainterPath()
        clip.addRect(port)
        for box in covers:
            holes.addRect(box)
        p.save()
        p.setClipPath(clip.subtracted(holes))
        p.setPen(Qt.PenStyle.NoPen)
        for n in range(3):                                   # lágy árnyék
            p.setBrush(QColor(0, 18, 30, round(26 * k)))
            p.drawPath(path.translated(3 * unit, (5 + 3 * n) * unit))
        glass = QLinearGradient(a, b)
        for at, color in ((0, QColor(tints[0])), (.5, QColor("#d8f8ff")), (1, QColor(tints[-1]))):
            color.setAlphaF(.62 * k)
            glass.setColorAt(at, color)
        p.setBrush(glass)
        p.setPen(QPen(QColor(239, 252, 255, round(240 * k)) if on_dark() else QColor(0, 122, 168, round(200 * k)), 1.3))
        p.drawPath(path)
        if not felulet.quiet_motion():                       # ide-oda sikló fény
            u = (math.sin(self.phase * 1.1) + 1) / 2
            v, r = 1 - u, 14 * unit
            spot = a * v * v + top * (2 * v * u) + b * u * u
            light = QRadialGradient(spot, r)
            light.setColorAt(0, QColor(255, 255, 255, round(255 * k)))
            light.setColorAt(1, QColor(200, 246, 255, 0))
            p.fillRect(QRectF(spot - QPointF(r, r), spot + QPointF(r, r)), light)
        p.restore()

    # --- működés
    def wake(self):
        if self.timer.isActive():
            if self.timer.interval() != 16:                  # a nyugvó szálak ritkán néznek körül
                self.timer.setInterval(16)
            return
        if (self.goal or self.k > 0 or self.flights or self.waiting or self.flashes or self.rings or self.dives or self.sparks or self.glow or self.scenes.active()
                or (not self.net_due and self.page.isVisible() and (self.on("fThread") or self.on("fBridge")))):
            self.show()
            self.raise_()
            self.page.bin.raise_()
            self.timer.start(16)

    def step(self):
        now = time.monotonic()
        want = self.goal[3] if self.goal else 0.0
        self.k += (want - self.k) * .24
        if self.goal:
            self.last = self.goal
        elif self.k < .02:
            self.k = 0.0
        if self.waiting:
            self._look_for_arrivals(now)
        self.flights = [f for f in self.flights if now < f[3] + .42]
        self.flashes = [f for f in self.flashes if now < f[1] + .62]
        self.rings = [ring for ring in self.rings if now < ring[1] + 1.8]
        self.dives = [dive for dive in self.dives if now < dive[3] + DIVE]
        self.trail = [point for point in self.trail if now < point[1] + TRAIL]
        self.sparks = [spark for spark in self.sparks if now < spark[1] + spark[2]]
        self.scenes.step(now)
        redraw = self._step_nets(now)
        busy = bool(self.scenes.active() or self.goal or self.k or self.flights or self.waiting or self.flashes or self.rings
                    or self.dives or self.trail or self.sparks)
        if not busy and not self.glow and not self.linked:
            self.timer.stop()
            self.hide()
            return
        pace = 16 if busy else 33 if redraw else 250
        if self.timer.interval() != pace:
            self.timer.setInterval(pace)
        if not busy and not redraw:
            return
        area = self._area()
        self.update(area.united(self.dirty))
        self.dirty = area

    def _area(self) -> QRect:
        """Csak a változó részt kell újrarajzolni."""
        area = self.scenes.area()
        if self.k:
            area = area.united(self.last[0]).united(QRectF(self.cursor - QPointF(90, 90), self.cursor + QPointF(90, 90)))
        for _icon, a, b, _t, end in self.flights:
            area = area.united(QRectF(a, b).normalized()).united(end)
        for rect, _t in self.flashes:
            area = area.united(rect)
        for spot, *_rest in self.trail + self.sparks:
            area = area.united(QRectF(spot - QPointF(4, 4), spot + QPointF(4, 4)))
        for center, _start, _sparks, unit, _tint, _clip in self.rings:
            reach = 270 * unit
            area = area.united(QRectF(center - QPointF(reach, reach), center + QPointF(reach, reach)))
        for _icon, _box, port, _start in self.dives:
            area = area.united(port)
        if self.glow:
            for icons, _links, port, _covers, tints in self.nets:
                for box in icons:
                    area = area.united(box)
                if tints:                                    # a híd az ikonok fölé ível
                    unit = max(.35, min(1.4, icons[0].width() / 78))
                    top, _thin = self._bridge_line(icons[0].center(), icons[1].center(), unit)
                    area = area.united(QRectF(top - QPointF(20, 40), top + QPointF(20, 40)))
        return area.adjusted(-60, -90, 60, 60).toAlignedRect().intersected(self.rect())

    def paintEvent(self, _event):
        now = time.monotonic()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.glow:
            for net in self.nets:
                self._paint_net(p, net)
        if self.trail or self.sparks:
            self._paint_trail(p, now)
        self.scenes.paint(p, now)
        for ring in self.rings:
            self._paint_ring(p, ring, now)
        for dive in self.dives:
            self._paint_dive(p, dive, now)
        if self.k:
            self._paint_goal(p, now)
        for icon, a, b, start, _end in self.flights:
            t = (now - start) / .4
            if 0 <= t <= 1:
                u = t * t * (3 - 2 * t)
                top = QPointF((a.x() + b.x()) / 2, min(a.y(), b.y()) - 70)
                spot = a * (1 - u) ** 2 + top * (2 * u * (1 - u)) + b * u * u
                side = round(46 * (1 - .72 * u))
                p.setOpacity(1 - max(0, t - .75) * 4)
                icon.paint(p, QRect(round(spot.x()) - side // 2, round(spot.y()) - side // 2, side, side))
        p.setOpacity(1)
        for rect, start in self.flashes:
            t = (now - start) / .6
            if 0 <= t <= 1:
                self._paint_flash(p, rect, t)
        p.end()

    def _paint_goal(self, p, now):
        rect, icon, over, _near = self.last
        k = self.k
        tint = AMBER if self.clash else QColor("#8FE8FF")
        box = rect.adjusted(2, 2, -2, -2)
        if self.whole:
            path = QPainterPath()
            path.addRoundedRect(box, 10, 10)
        elif self.melt and icon is not None:
            path = self._blob(box, k)
        else:
            path = QPainterPath()
            path.addRoundedRect(box, 9, 9)
        pulse = .5 + .5 * math.sin(now * 6.5) if self.clash else 1.0
        fill = QLinearGradient(path.boundingRect().topLeft(), path.boundingRect().bottomLeft())
        weight = .35 if self.whole else 1.0
        fill.setColorAt(0, QColor(tint.red(), tint.green(), tint.blue(), round(120 * k * weight)))
        fill.setColorAt(.5, QColor(tint.red(), tint.green(), tint.blue(), round(52 * k * weight)))
        fill.setColorAt(1, QColor(tint.red(), tint.green(), tint.blue(), round(96 * k * weight)))
        p.fillPath(path, fill)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for width, alpha in ((9, 34), (5, 70), (1.8, 235)):
            p.setPen(QPen(QColor(tint.red(), tint.green(), tint.blue(), round(alpha * k * (.35 + .65 * pulse))), width))
            p.drawPath(path)
        p.setPen(QPen(QColor(255, 255, 255, round(210 * k)), 1))
        p.drawPath(path)
        if icon is not None and isinstance(icon[0], QIcon) and self.melt:      # a célmappa a fájl elé jön
            size = icon[1].width() * (1 + .2 * k)
            c = QPointF(box.center().x(), rect.top() + icon[1].height() / 2 + 4 - 5 * k)
            p.setOpacity(k)
            icon[0].paint(p, QRectF(c.x() - size / 2, c.y() - size / 2, size, size).toRect())
            p.setOpacity(1)
        if self.clash and over:
            self._paint_tag(p, box, k)

    def _paint_tag(self, p, box, k):
        from .nyelv import tr
        text = tr("Már van benne ilyen nevű") if self.clash == 1 else f"{self.clash} " + tr("ilyen nevű már van benne")
        width = p.fontMetrics().horizontalAdvance(text) + 24
        x = max(6.0, min(self.width() - width - 6.0, box.center().x() - width / 2))
        y = box.top() + 14 if self.whole else (box.top() - 30 if box.top() > 36 else box.bottom() + 6)
        tag = QRectF(x, y, width, 26)
        p.setPen(QPen(QColor(255, 196, 140, round(255 * k)), 1.2))
        p.setBrush(QColor(74, 38, 10, round(236 * k)))
        p.drawRoundedRect(tag, 13, 13)
        p.setPen(QColor(255, 232, 205, round(255 * k)))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, text)

    def _blob(self, box, k) -> QPainterPath:
        """A mappa és a húzott buborék közös, folyékony körvonala."""
        a, b = box.center(), self.cursor
        path = QPainterPath()
        path.addRoundedRect(box, 14, 14)
        r = 40 * k
        ball = QPainterPath()
        ball.addEllipse(b, r, r)
        d = math.hypot(b.x() - a.x(), b.y() - a.y())
        if d < 6 or box.contains(QRectF(b.x() - r, b.y() - r, 2 * r, 2 * r)):
            return path
        nx, ny = -(b.y() - a.y()) / d, (b.x() - a.x()) / d
        wide, neck = min(box.width(), box.height()) * .42, r * (.25 + .6 * k)
        mid = QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)
        n = QPointF(nx, ny)
        bridge = QPainterPath(a + n * wide)
        bridge.quadTo(mid + n * neck, b + n * r * .92)
        bridge.lineTo(b - n * r * .92)
        bridge.quadTo(mid - n * neck, a - n * wide)
        bridge.closeSubpath()
        return path.united(bridge).united(ball)

    def _paint_flash(self, p, rect, t):
        k = min(1.0, t / .14) * (1 - max(0.0, t - .4) / .6)
        grow = 7 * max(0.0, 1 - t / .16)
        box = rect.adjusted(1 - grow, 1 - grow, grow - 1, grow - 1)
        path = QPainterPath()
        path.addRoundedRect(box, 12, 12)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for width, alpha in ((7, 60), (1.6, 245)):
            p.setPen(QPen(QColor(214, 246, 255, round(alpha * k)), width))
            p.drawPath(path)
        # két fényfolt fut körbe a kereten
        head = min(1.0, t / .8) * .5
        for half in (0, .5):
            at = path.pointAtPercent((half + head) % 1.0)
            light = QRadialGradient(at, 26)
            light.setColorAt(0, QColor(255, 255, 255, round(235 * k)))
            light.setColorAt(1, QColor(190, 240, 255, 0))
            p.setPen(QPen(light, 4))
            p.drawPath(path)
