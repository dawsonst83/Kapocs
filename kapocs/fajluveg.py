"""A „Letisztult” csomag üveghatásai az ikonnézetben: a felirat üvege (gravírozás, vastagság, önállító sötétítés,
összeolvadó kijelölés, frissességi csík), és az ikoné (kinyíló mappa, méret, zár, röntgen, üveg-emlékezet, keresés).

Az ikon rajzolója (IconNameDelegate) hívja. Panelenként egy van belőle. A mappák tartalmát háttérszál olvassa ki,
az időzítő pedig csak addig fut, amíg tényleg mozog valami."""
import math
import os
import threading
import time
from collections import namedtuple

from PyQt6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPixmap, QRadialGradient

from . import felulet, nevsav
from .common import human_size, icon_style
from .fajlanyag import GlassMaterial, survey
from .fajlmozgas import GlassMotion
from .fajlnaplo import paint_cold, paint_heat
from .porszallas import alone

DAY = 86400
GHOST = 9.0                                    # az üveg-emlékezet ennyi másodperc alatt halványul el
THAW = .9
MOST = 5000                                    # nagyobb mappából csak ennyi elemet néz meg
Info = namedtuple("Info", "path folder size changed locked")


def thickness(size) -> float:
    """Az üveg vastagsága 0–1: 1 KB-ig vékony, 1 GB-tól a legvastagabb."""
    return max(0.0, min(1.0, math.log10(max(1, size) / 1024) / 6)) if size > 0 else 0.0


def freshness(changed, now) -> float:
    """1: most módosult, 0: legalább egy napos (vagy jövőbeli, hibás dátumú)."""
    gone = now - changed
    if not changed or gone < -60 or gone >= DAY:
        return 0.0
    return 1 - math.log1p(max(0.0, gone) / 300) / math.log1p(DAY / 300)


def darken(light_text, brightness) -> float:
    """Mennyi sötét kell a világos betű alá; brightness: a háttér fényessége 0–1, vagy None, ha nem ismert."""
    if not light_text or brightness is None:
        return 0.0
    return max(0.0, min(.82, (brightness - .34) * 1.75))


def largest(folder) -> tuple:
    """A mappában közvetlenül lévő három legnagyobb fájl: ((név, méret), …), és néhány név a lapokhoz."""
    sizes, names = [], []
    try:
        with os.scandir(folder) as entries:
            for n, entry in enumerate(entries):
                if n >= MOST:
                    break
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_file(follow_symlinks=False):
                        sizes.append((entry.stat(follow_symlinks=False).st_size, entry.name))
                        if len(names) < 3:
                            names.append(entry.name)
                except OSError:
                    continue
    except OSError:
        return (), ()
    return tuple((name, size) for size, name in sorted(sizes, reverse=True)[:3] if size), tuple(names)


def tiles(box, sizes) -> list:
    """A legnagyobb fájlok méretarányos téglalapjai az ikonon belül."""
    if not sizes:
        return []
    x, y, w, h = box.x(), box.y(), box.width(), box.height()
    if len(sizes) == 1:
        return [QRectF(box)]
    first = max(.34, min(.72, sizes[0] / sum(sizes)))
    result = [QRectF(x, y, w * first - 1, h)]
    left, wide = x + w * first + 1, w * (1 - first) - 1
    if len(sizes) == 2:
        return result + [QRectF(left, y, wide, h)]
    second = max(.35, min(.65, sizes[1] / (sizes[1] + sizes[2])))
    return result + [QRectF(left, y, wide, h * second - 1), QRectF(left, y + h * second + 1, wide, h * (1 - second) - 1)]


class GlassDetails(QObject):
    """Egy panel ikonnézetének üveghatásai."""
    ready = pyqtSignal(str, tuple)

    def __init__(self, page, light, ops):
        super().__init__(page)
        self.page, self.light, self.view = page, light, page.icons
        self.infos, self.inside, self.asked = {}, {}, set()
        self.folder, self.writable = None, True
        self.over, self.peeks = "", {}                       # az egér alatti mappa, és a nyíló mappák állása
        self.xray = False
        self.thaws = {}                                      # felolvasztott elemek: útvonal → (hely, idő)
        self.visited = None                                  # az imént elhagyott almappa: (útvonal, idő)
        self.lost, self.moved, self.ghosts = [], {}, []
        self.cells = {}                                      # a kirajzolt elemek helye és ikonja, a szellemképhez
        self.shapes = {}
        self.sky, self.sky_key, self.star = None, None, None
        self.material = GlassMaterial(self)
        self.motion = GlassMotion(self)
        self.last, self.cost = 0.0, 0.0
        self.timer = QTimer(self, interval=33)
        self.timer.timeout.connect(self.step)
        self.ready.connect(self._read)
        model = page.model
        for signal in (model.dataChanged, model.rowsInserted, model.rowsRemoved, model.modelReset, model.layoutChanged):
            signal.connect(self._forget)
        model.rowsAboutToBeRemoved.connect(self._leaving)
        ops.sig_arrived.connect(self.arrived)
        self.view.clicked.connect(self.clicked)
        self.view.selectionModel().selectionChanged.connect(self._selected)
        self.view.verticalScrollBar().valueChanged.connect(self.motion.scrolled)
        self.view.installEventFilter(self)
        self.view.viewport().installEventFilter(self)

    def on(self, key) -> bool:
        return self.light.on(key)

    def _forget(self, *_):
        self.infos.clear()

    def info(self, index) -> Info:
        """Az elem adatai a fájlmodellből; a következő változásig megjegyzi."""
        model = index.model()
        path = os.path.normpath(model.filePath(index))
        found = self.infos.get(path)
        if found is None:
            data = model.sourceModel().fileInfo(model.mapToSource(index))
            folder = data.isDir()
            stamp = data.lastModified()
            found = self.infos[path] = Info(path, folder, 0 if folder else data.size(),
                                            stamp.toSecsSinceEpoch() if stamp.isValid() else 0,
                                            data.exists() and not data.isSymLink() and not data.isWritable())
        return found

    def entered(self, old, new):
        """Mappaváltáskor."""
        self.folder, self.writable = new, os.access(new, os.W_OK)
        self.over, self.xray = "", False
        self.peeks.clear()
        self.thaws.clear()
        self.lost.clear()
        self.cells.clear()
        self.ghosts.clear()
        self.inside.clear()
        self.asked.clear()
        self.visited = None
        self.material.reset()
        self.motion.reset()
        if old and old != new and os.path.dirname(old) == new and self.on("fGhost"):
            self.visited = (old, time.monotonic())
            self.wake()

    # --- a mappák tartalma
    def contents(self, path):
        """((legnagyobb fájlok), (nevek), kép és videó-e, összes méret) vagy None, amíg a háttérszál olvassa."""
        known = self.inside.get(path)
        if known and known[3] is None and self.on("fVol"):   # a teljes méret csak a folyadékhoz kell
            del self.inside[path]
            self.asked.discard(path)
        if path not in self.inside and path not in self.asked:
            self.asked.add(path)
            if len(self.asked) == 1 or not getattr(self, "reading", False):
                self.reading = True
                QTimer.singleShot(0, self._ask)
        return self.inside.get(path)

    def _ask(self):
        paths, deep = [path for path in self.asked if path not in self.inside], self.on("fVol")

        def read():
            for path in paths:
                found = largest(path) + survey(path, deep)   # a jelzés csak utána: közben törlődhet az oldal
                try:
                    self.ready.emit(path, found)
                except RuntimeError:                         # közben bezárult az oldal
                    return
            try:
                self.ready.emit("", ())
            except RuntimeError:
                pass
        threading.Thread(target=read, daemon=True).start()

    def _read(self, path, found):
        if not path:
            self.reading = False
            if any(path not in self.inside for path in self.asked):
                self.reading = True
                self._ask()
            return
        if path in self.asked:                               # mappaváltás után a régi válasz már nem kell
            self.inside[path] = found
            self._repaint(path)

    # --- események
    def eventFilter(self, obj, event):
        kind = event.type()
        if obj is self.view:
            if kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Alt and not event.isAutoRepeat():
                self.set_xray(True)
            elif (kind == QEvent.Type.KeyRelease and event.key() == Qt.Key.Key_Alt and not event.isAutoRepeat()
                    or kind in (QEvent.Type.FocusOut, QEvent.Type.Hide)):
                self.set_xray(False)
        elif kind == QEvent.Type.MouseMove:
            self.material.pointer(event.position().toPoint())
            self.point(None if event.buttons() else event.position().toPoint())
        elif kind in (QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.MouseButtonPress):
            self.point(None)
            if kind != QEvent.Type.MouseButtonPress:
                self.material.pointer(None)
            elif event.button() == Qt.MouseButton.LeftButton:
                self.motion.pressed(event.position().toPoint())
        elif kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            self.motion.released(event.position().toPoint())
        elif kind == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
            self.motion.crack(event.position().toPoint())
        elif kind == QEvent.Type.Resize:
            self.ghosts.clear()                              # az elrendezés megváltozott, a régi hely már nem igaz
        return False

    def set_xray(self, on):
        on = bool(on and self.on("fXray") and icon_style() == "liquid")
        if on != self.xray:
            self.xray = on
            self.view.viewport().update()

    def point(self, pos):
        self.motion.pointer(pos)
        over = ""
        if pos is not None and self.on("fPeek") and icon_style() == "liquid":
            index = self.view.indexAt(pos)
            if index.isValid() and self.info(index).folder:
                over = self.info(index).path
        if over != self.over:
            self.over = over
            if over:
                self.peeks.setdefault(over, 0.0)
                self.contents(over)
            self.wake()

    def clicked(self, index):
        info = self.info(index)
        self.material.clicked(info)
        cell = self.view.visualRect(index)
        spot = self.view.viewport().mapFromGlobal(self.view.cursor().pos())
        spot = spot if cell.contains(spot) else cell.center()
        self.motion.clicked(index, info, spot - cell.topLeft())
        if self.frozen(info) and info.path not in self.thaws:
            self.thaws[info.path] = (QPointF(spot - cell.topLeft()), time.monotonic())
            self.wake()

    def _selected(self, *_):
        if self.on("fJoin"):                                 # a szomszéd felirata is változik
            self.view.viewport().update()

    # --- üveg-emlékezet
    def _leaving(self, parent, first, last):
        """Az eltűnő elemek helye. Hogy áthelyezés volt-e, a művelet végén derül ki."""
        if (not self.on("fGhost") or icon_style() != "liquid" or not self.view.isVisible()
                or parent != self.view.rootIndex() or self.page.main.search.text()):
            return
        now, shift = time.monotonic(), self.view.verticalScrollBar().value()
        port = self.view.viewport().rect()
        for row in range(first, min(last + 1, first + 600)):
            name = self.page.model.fileName(self.page.model.index(row, 0, parent))
            rect, icon = self.cells.pop(name, (QRect(), None))      # a nézet ilyenkor már nem tudja a helyét
            if icon is not None and rect.translated(0, -shift).intersects(port):
                self.lost.append((name, icon, rect, now))
        self._match(now)

    def arrived(self, paths):
        now = time.monotonic()
        if self.on("fGhost") and not alone(self.page.ctrl):
            self.moved.update((os.path.basename(path), now) for path in paths[:200]
                              if os.path.dirname(path) != self.folder)
            self._match(now)

    def _match(self, now):
        self.moved = {name: when for name, when in self.moved.items() if now - when < 10}
        left = []
        for name, icon, rect, when in self.lost:
            if name in self.moved:
                self.ghosts.append((icon, rect, now))
            elif now - when < 10:
                left.append((name, icon, rect, when))
        self.lost = left[-120:]
        self.ghosts = self.ghosts[-60:]
        if self.ghosts:
            self.wake()

    def paint_ghosts(self, view):
        """Az elmozdított fájlok szellemképe, minden ikon mögött."""
        if not self.ghosts:
            return
        now, shift = time.monotonic(), view.verticalScrollBar().value()
        p = QPainter(view.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for icon, rect, start in self.ghosts:
            k = max(0.0, 1 - (now - start) / GHOST)
            cell = rect.translated(0, -shift)
            side = view.iconSize().width()
            box = QRect(0, 0, side, side)
            box.moveCenter(cell.center())
            box.moveTop(cell.top() + 6)
            p.setOpacity(.3 * k)
            icon.paint(p, box)
            p.setOpacity(k)
            self._ring(p, QRectF(cell).adjusted(4, 3, -4, -3), .5)
        p.end()

    @staticmethod
    def _ring(p, rect, power):
        p.setBrush(QColor(170, 232, 250, round(26 * power)))
        p.setPen(QPen(QColor(200, 244, 255, round(190 * power)), 1.2, Qt.PenStyle.DashLine))
        p.drawRoundedRect(rect, 13, 13)

    # --- mozgás
    def wake(self):
        if not self.timer.isActive():
            self.last = time.monotonic()
            self.timer.start()

    def _repaint(self, path):
        index = self.page.model.index(path)
        if index.isValid():
            self.view.viewport().update(self.view.visualRect(index).adjusted(-3, -3, 3, 3))

    def step(self):
        now = time.monotonic()
        gone, self.last = min(.1, now - self.last), now
        quiet, moving = felulet.quiet_motion(), False
        for path, k in list(self.peeks.items()):
            want = 1.0 if path == self.over else 0.0
            new = want if quiet else k + (want - k) * min(1.0, gone * 11)
            if abs(want - new) < .01:
                new = want
            if new != k:
                self._repaint(path)
            if new or want:
                self.peeks[path] = new
            else:
                del self.peeks[path]
            moving = moving or new != want
        for path, (_spot, start) in self.thaws.items():
            if now - start < THAW + .1:
                moving = True
                self._repaint(path)
        if self.visited:
            self._repaint(self.visited[0])
            if now - self.visited[1] >= GHOST:
                self.visited = None
        if self.ghosts:
            self.ghosts = [ghost for ghost in self.ghosts if now - ghost[2] < GHOST]
            self.view.viewport().update()
        fast, drift = self.material.step(now, gone)
        drift = self.motion.step_float(now, gone) or drift
        moving, slow = self.motion.step(now, gone) or moving or fast, bool(self.visited or self.ghosts or drift)
        if not moving and not slow:
            self.timer.stop()
        else:
            pace = self.pace(moving)
            if self.timer.interval() != pace:
                self.timer.setInterval(pace)

    def painted(self, ms):
        """Egy kirajzolás ideje; lassan követi, hogy egy-egy kiugró érték ne számítson."""
        self.cost += (ms - self.cost) * .2

    def pace(self, moving) -> int:
        """Két képkocka között ennyi ezredmásodperc. Ha a rajz sokáig tart, ritkul: gyors mozgásnál az idő
        legfeljebb kétharmada, lassúnál az ötöde megy el vele."""
        return round(min(120, max(33, self.cost * 1.5)) if moving else min(400, max(90, self.cost * 5)))

    # --- keresés
    def query(self) -> str:
        page = self.page
        return page.main.search.text().strip().casefold() if page.main.pane() is page and self.on("fFind") else ""

    # --- az ikon
    def begin(self, p, option, index, box, media) -> QRect:
        """Az ikon előtt: ami mögé kerül. Az ikon helyét adja vissza."""
        info, cell = self.info(index), QRectF(option.rect)
        if self.on("fGhost"):
            if len(self.cells) > 2000:
                self.cells.clear()
            self.cells[os.path.basename(info.path)] = (
                option.rect.translated(0, self.view.verticalScrollBar().value()), QIcon(option.icon))
        query = self.query()
        if query:
            if query in (index.data() or "").casefold():
                glow = QRadialGradient(cell.center(), cell.width() * .62)
                glow.setColorAt(0, QColor(190, 242, 255, 105))
                glow.setColorAt(1, QColor(150, 230, 255, 20))
                p.setBrush(glow)
                p.setPen(QPen(QColor(226, 252, 255, 215), 1.4))
                p.drawRoundedRect(cell.adjusted(1.5, 1.5, -1.5, -1.5), 14, 14)
            else:
                p.setOpacity(.35)
        if self.visited and self.visited[0] == info.path:
            p.save()
            p.setOpacity(max(0.0, 1 - (time.monotonic() - self.visited[1]) / GHOST))
            self._ring(p, cell.adjusted(2, 2, -2, -2), 1.0)
            p.restore()
        self.motion.lift(p, info, box)
        k = self.peeks.get(info.path, 0.0) if info.folder and self.on("fPeek") else 0.0
        if k:
            box = self._open_folder(p, info, box, k)
        self.material.behind(p, option.icon, box, media, option.rect)
        if self.on("fSize") and not info.folder:
            self._thick(p, option.icon, box, thickness(info.size), media)
        if self.xray:
            p.setOpacity(p.opacity() * .36)
        return box

    def _open_folder(self, p, info, box, k) -> QRect:
        """A mappa kicsit összehúzódik és lejjebb ül, mögüle kiemelkednek a benne lévő lapok."""
        from .fajlikonok import document_icon
        side = box.width()
        low = QRectF(box.x() + side * .05 * k, box.y() + side * .14 * k, side * (1 - .1 * k), side * (1 - .1 * k)).toRect()
        found = self.inside.get(info.path)
        names = found[1] if found else ()
        page = round(side * .52)
        for n, name in enumerate(names):
            turn = (n - (len(names) - 1) / 2)
            p.save()
            p.translate(box.center().x() + turn * side * .2 * k, low.y() + side * (.34 - .2 * k))
            p.rotate(turn * 13 * k)
            p.setOpacity(p.opacity() * min(1.0, k * 1.6))
            document_icon(name.rpartition(".")[2]).paint(p, QRect(-page // 2, -page // 2, page, page))
            p.restore()
        return low

    def _shape(self, icon, size, ratio) -> QPixmap:
        key = (icon.cacheKey(), size.width(), size.height(), ratio)
        shape = self.shapes.get(key)
        if shape is None:
            shape = icon.pixmap(size, ratio)
            q = QPainter(shape)
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            q.fillRect(QRectF(0, 0, size.width(), size.height()), QColor(22, 86, 116))
            q.end()
            if len(self.shapes) > 300:
                self.shapes.clear()
            self.shapes[key] = shape
        return shape

    def _thick(self, p, icon, box, t, media):
        deep = round(t * max(3.0, box.width() * .085))
        if not deep:
            return
        p.save()
        if media:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(22, 86, 116, 215))
            p.drawRoundedRect(QRectF(box).translated(0, deep), 10, 10)
        else:
            shape = self._shape(icon, box.size(), p.device().devicePixelRatioF())
            size = shape.deviceIndependentSize()
            at = QPointF(box.x() + (box.width() - size.width()) / 2, box.y() + (box.height() - size.height()) / 2)
            p.setOpacity(p.opacity() * .85)
            for n in range(deep, 0, -1):
                p.drawPixmap(at + QPointF(0, n), shape)
        p.restore()

    def finish(self, p, option, index, box, media):
        """Az ikon után, a felirat előtt."""
        info = self.info(index)
        if self.on("fHeat"):
            self._paint_use(p, option.icon, info, box, media)
        self.material.over(p, option, info, box, media)
        self.motion.over(p, option, info, box, media)
        if self.xray:
            p.setOpacity(1)
            if info.folder:
                self._paint_xray(p, info, box)
        if self.frozen(info):
            self._paint_ice(p, info, option, box)
        self.motion.drop(p)

    def _paint_use(self, p, icon, info, box, media):
        """Hőtérkép: a sokat használt elem izzik, a rég nem használt kihűl."""
        heat = round(self.page.traces.heat(info.path) * 10) / 10
        if heat:
            key = ("heat", heat)

            def draw(q, w, h):
                paint_heat(q, w, h, heat)
        elif self.page.traces.cold(info):
            key, draw = "cold", paint_cold
        else:
            return
        if media:
            self.motion._inside(p, icon, box, True, draw)
        else:
            self.material._put(p, self.material.layer(key, icon, box, p.device().devicePixelRatioF(), draw), box)

    def _paint_xray(self, p, info, box):
        found = self.contents(info.path)
        rows = found[0] if found else ()
        side = box.width()
        area = QRectF(box.x() + side * .1, box.y() + side * .36, side * .8, side * .46)
        p.save()
        font = QFont(p.font())
        font.setPixelSize(max(8, round(side * .13)))
        font.setBold(True)
        p.setFont(font)
        for (name, size), tile in zip(rows, tiles(area, [size for _name, size in rows])):
            p.setPen(QPen(QColor(178, 244, 255, 240), 1.2))
            p.setBrush(QColor(12, 66, 90, 150))
            p.drawRect(tile)
            text = human_size(size)
            if p.fontMetrics().horizontalAdvance(text) <= tile.width() - 2 and tile.height() >= font.pixelSize():
                p.setPen(QColor("white"))
                p.drawText(tile, Qt.AlignmentFlag.AlignCenter, text)
        p.restore()

    # --- zár
    def frozen(self, info) -> bool:
        """Csak olvasható elem egy írható mappában. Rendszermappában minden ilyen volna, ott nem jelöl semmit."""
        return info.locked and self.writable and self.on("fLock")

    def _paint_ice(self, p, info, option, box):
        area = QRectF(box).adjusted(1, 1, -1, -1)
        ice = QPainterPath()
        ice.addRoundedRect(area, box.width() * .16, box.width() * .16)
        thaw = self.thaws.get(info.path)
        if thaw is not None:
            t = (time.monotonic() - thaw[1]) / THAW
            if t >= 1 or felulet.quiet_motion():
                return
            r = t * math.hypot(option.rect.width(), option.rect.height())
            hole = QPainterPath()
            hole.addEllipse(QPointF(option.rect.topLeft()) + thaw[0], r, r)
            ice = ice.subtracted(hole)
        p.save()
        frost = QLinearGradient(area.topLeft(), area.bottomRight())
        for at, alpha in ((0, 190), (.45, 92), (1, 170)):
            frost.setColorAt(at, QColor(226, 246, 255, alpha))
        p.fillPath(ice, frost)
        p.setClipPath(ice, Qt.ClipOperation.IntersectClip)
        p.setPen(QPen(QColor(255, 255, 255, 215), 1))
        for corner, turn in ((area.topLeft(), 45), (area.topRight(), 135), (area.bottomRight(), 225),
                             (area.bottomLeft(), 315)):
            for off, long in ((-32, .3), (0, .46), (32, .3)):        # jégtűk a sarkokból
                a = math.radians(turn + off)
                end = corner + QPointF(math.cos(a), math.sin(a)) * box.width() * long
                p.drawLine(corner, end)
                for part in (.45, .7):
                    root = corner + (end - corner) * part
                    for side in (-55, 55):
                        b = math.radians(turn + off + side)
                        p.drawLine(root, root + QPointF(math.cos(b), math.sin(b)) * box.width() * .08)
        p.setPen(QPen(QColor(246, 253, 255, 235), 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(ice)
        p.restore()

    # --- a felirat
    def backdrop(self) -> tuple:
        """(a Kapocs saját hátterének kicsinyített képe, a háttér widgetje); (None, None), ha az asztal látszik át."""
        central = getattr(self.view.window(), "central", None)
        if central is None or not getattr(central, "enabled", False):
            return None, None
        picture = central.background()
        key = (picture.cacheKey(), central.width(), central.height())
        if key != self.sky_key:
            self.sky_key, self.star = key, None
            self.sky = picture.toImage().scaled(64, 36, transformMode=Qt.TransformationMode.SmoothTransformation)
        if self.sky.isNull() or not central.width() or not central.height():
            return None, None
        return self.sky, central

    def brightness(self, strip):
        """A háttér fényessége a felirat mögött, 0–1; None, ha nem ismert."""
        sky, central = self.backdrop()
        if sky is None:
            return None
        at = self.view.viewport().mapTo(central, strip.center())
        x = max(0, min(sky.width() - 1, at.x() * sky.width() // central.width()))
        y = max(0, min(sky.height() - 1, at.y() * sky.height() // central.height()))
        color = sky.pixelColor(x, y)
        return (.2126 * color.redF() + .7152 * color.greenF() + .0722 * color.blueF()) if color.alpha() > 200 else None

    def _joined(self, index, cell) -> tuple:
        """(balra, jobbra) kijelölt szomszéd van-e ugyanabban a sorban."""
        chosen, step = self.view.selectionModel(), self.view.gridSize().width()
        found = []
        for side in (-step, step):
            other = self.view.indexAt(cell.center() + QPointF(side, 0).toPoint())
            found.append(other.isValid() and other != index and chosen.isSelected(other)
                         and abs(self.view.visualRect(other).top() - cell.top()) < 4)
        return tuple(found)

    def caption(self, p, index, strip, light, selected, cell):
        """A névsáv üvege, a szöveg nélkül."""
        from .folyekony_uveg import caption
        rect = QRectF(strip)
        radius = min(15, rect.height() / 2)
        deep = self.on("fDeep")
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        if deep:
            for grow, alpha in ((3, 22), (1.5, 38), (0, 62)):
                p.setBrush(QColor(0, 20, 32, alpha))
                p.drawRoundedRect(rect.adjusted(-grow, 2, grow, 3 + grow), radius + grow, radius + grow)
        if self.on("fAuto"):
            dark = darken(light, self.brightness(strip))
            if dark:
                p.setBrush(QColor(10, 34, 50, round(255 * dark)))
                p.drawRoundedRect(rect, radius, radius)
        p.restore()
        self.material.under_caption(p, rect, radius)
        left, right = self._joined(index, cell) if selected and self.on("fJoin") else (False, False)
        if left or right:
            self._paint_band(p, rect, radius, left, right, cell)
        else:
            caption(p, strip, light, selected)
        self.material.over_caption(p, self.info(index), index.data(Qt.ItemDataRole.DecorationRole), rect, radius, light)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(rect, radius, radius)
        p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        if deep:
            foot = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            foot.setColorAt(.55, QColor(0, 9, 20, 0))
            foot.setColorAt(1, QColor(0, 9, 20, 120 if light else 48))
            p.fillRect(rect, foot)
            p.setPen(QPen(QColor(255, 255, 255, 205), 1.2))
            p.drawLine(QPointF(rect.left() + radius * .7, rect.top() + 1.2), QPointF(rect.right() - radius * .7, rect.top() + 1.2))
        self.motion.caption(p, self.info(index), rect, radius)
        fresh = freshness(self.info(index).changed, time.time()) if self.on("fFresh") else 0.0
        if fresh:
            for high, alpha in ((7, 90), (2.6, 255)):
                line = QLinearGradient(rect.topLeft(), rect.topRight())
                for at, k in ((0, 0), (.2, 1), (.8, 1), (1, 0)):
                    line.setColorAt(at, QColor(150, 246, 255, round(alpha * k * (.25 + .75 * fresh))))
                p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), high), line)
        p.restore()
        if self.page.sync.states:
            self.page.sync.paint(p, self.info(index).path, rect, radius)

    def _layout(self, index) -> tuple:
        view, icon = self.view, index.data(Qt.ItemDataRole.DecorationRole)
        return nevsav.layout(view.visualRect(index), view.fontMetrics(), icon if isinstance(icon, QIcon) else QIcon(),
                             view.iconSize().width())

    def icon_box(self, index) -> QRect:
        """Az ikon helye a nézetben."""
        return self._layout(index)[0]

    def caption_pixmap(self, index) -> tuple:
        """(az elem névsávja szöveggel együtt képként, a helye a nézetben)"""
        view, fm = self.view, self.view.fontMetrics()
        strip, ratio = self._layout(index)[1], view.devicePixelRatioF()
        pix = QPixmap(round(strip.width() * ratio), round(strip.height() * ratio))
        pix.setDevicePixelRatio(ratio)
        pix.fill(Qt.GlobalColor.transparent)
        selected = view.selectionModel().isSelected(index)
        light = selected or self.on("fObs") or view.palette().color(QPalette.ColorRole.Text).lightness() > 128
        p = QPainter(pix)
        p.translate(-strip.x(), -strip.y())
        p.setFont(view.font())
        self.caption(p, index, strip, light, selected, view.visualRect(index))
        p.setPen(QColor("#ffffff" if light else "#102f46"))
        lines = nevsav.label_lines((index.data() or "").replace("\n", " ").replace("\r", " "), fm, strip.width() - 10)
        y = strip.y() + (strip.height() - len(lines) * fm.height()) // 2
        for line in lines:
            self.text(p, QRect(strip.x(), y, strip.width(), fm.height()), line, light)
            y += fm.height()
        p.end()
        return pix, strip

    def _paint_band(self, p, rect, radius, left, right, cell):
        """A kijelölt felirat a szomszédja felé nyúlik; a két fél a cellák között középen ér össze."""
        half = self.view.gridSize().width() / 2
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        middle, neck = cell.center().x() + .5, rect.height() * .3
        for there, side in ((left, -1), (right, 1)):
            if not there:
                continue
            edge = rect.center().x() + side * (rect.width() / 2 - radius)
            end, y = middle + side * (half + 6), rect.center().y()
            arm = QPainterPath(QPointF(edge, rect.top()))
            arm.cubicTo(QPointF((edge + end) / 2, rect.top()), QPointF((edge + end) / 2, y - neck), QPointF(end, y - neck))
            arm.lineTo(end, y + neck)
            arm.cubicTo(QPointF((edge + end) / 2, y + neck), QPointF((edge + end) / 2, rect.bottom()), QPointF(edge, rect.bottom()))
            arm.closeSubpath()
            path = path.united(arm)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipRect(QRectF(middle - half, rect.top() - 4, 2 * half, rect.height() + 8), Qt.ClipOperation.IntersectClip)
        glass = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        glass.setColorAt(0, QColor("#ec186983"))
        glass.setColorAt(1, QColor("#eb0b4562"))
        p.setBrush(glass)
        p.setPen(QPen(QColor("#b5e7ff"), 1))
        p.drawPath(path.simplified())
        p.restore()

    def text(self, p, area, line, light):
        """A felirat egy sora a keresett rész kiemelésével és a gravírozás árnyékával."""
        flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine
        query = self.query()
        at = line.casefold().find(query) if query else -1
        if at >= 0 and len(line.casefold()) == len(line):
            fm = p.fontMetrics()
            x = area.x() + (area.width() - fm.horizontalAdvance(line)) / 2 + fm.horizontalAdvance(line[:at])
            p.save()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 196, 84, 150))
            p.drawRoundedRect(QRectF(x - 1, area.y() + 1, fm.horizontalAdvance(line[at:at + len(query)]) + 2,
                                     area.height() - 2), 3, 3)
            p.restore()
        ink = p.pen()
        if self.on("fEtch"):
            soft = QColor(110, 216, 250, 46) if light else QColor(255, 255, 255, 90)
            p.setPen(soft)
            for dx, dy in ((-1, 0), (1, 0), (0, 1), (0, 2)):
                p.drawText(area.translated(dx, dy), flags, line)
            p.setPen(QColor(0, 16, 28, 190) if light else QColor(8, 40, 60, 70))
            p.drawText(area.translated(0, -1), flags, line)
            p.setPen(ink)
        p.drawText(area, flags, line)
