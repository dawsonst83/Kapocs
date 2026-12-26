"""Az ikonnézet mozgásai: üvegrezgés, a szomszédok rezgése, szivárványszál és gyógyuló repedés kattintáskor;
a mappák folyadékának tehetetlensége és a feliratokon átderengő szín húzáskor; lebegés, mágneses vonzás,
félrehúzódó sor, hangvilla és a percenkénti széllökés.

A GlassDetails (fajluveg.py) hívja rajzoláskor, és az ő időzítője mozgatja. Csökkentett mozgásnál egyik sem indul el."""
import math
import os
import random
import time
import zlib

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

from . import felulet
from .common import on_dark
from .lathatosag import on_screen

WAVE = 1.16                                    # az utolsó gyűrű is ennyi másodperc alatt fut ki
SHAKE = .95                                    # a megkoccant szomszéd ennyi ideig rezeg
HAIR = 1.35                                    # végigfutó fény, majd a szivárványos hajszál
GROW, HOLD, HEAL = .13, .33, 1.25              # a repedés szétfut, megáll, összeforr
CALM = 12                                      # mozdulatlan egérnél a lebegés ennyi másodperc után megáll
SPILL = 58                                     # a húzott fájl színe ennyi képpontnyira dereng át a feliratokon
HARD = .4                                      # ennyi ideig nyomva tartva erős a kattintás
TUNE = 1.15                                    # a húr rezgése
REST = 1000                                    # ennyi ezredmásodperc várakozás után szólal meg
GUST = 60000                                   # percenként egy széllökés
SPEED = 620                                    # a szél útja másodpercenként, képpontban
SWING = 1.15                                   # egy ikon ennyi ideig leng utána
AWAKE = 300                                    # ennyi ideje mozdulatlan egérnél már nem fúj
RAINBOW = ("#ff8f80", "#ffd98a", "#c8ffb0", "#9fe9ff", "#a9b8ff", "#dcb0ff")


def crack_arms(rnd) -> list:
    """[(pontok, szint)] a találat körül; az egység az ikon szélessége. A 0. szint a fő ág, a többi az elágazás."""
    arms = []

    def walk(spot, angle, long, parts, deep):
        points = [spot]
        for n in range(parts):
            if n:
                angle += rnd.choice((-1, 1)) * rnd.uniform(.12, .42)
            spot = spot + QPointF(math.cos(angle), math.sin(angle)) * (long / parts)
            points.append(spot)
            if deep < 2 and 0 < n < parts - 1 and rnd.random() < .6:
                walk(spot, angle + rnd.choice((-1, 1)) * rnd.uniform(.6, 1.1), long * rnd.uniform(.3, .55), 2, deep + 1)
        arms.append((points, deep))
    turn = rnd.uniform(0, math.tau)
    for n in range(7):
        walk(QPointF(0, 0), turn + n * math.tau / 7 + rnd.uniform(-.25, .25), .34 * rnd.uniform(.6, 1.35), 4, 0)
    return arms


def part_of(points, k) -> tuple:
    """(a törött vonal eleje a k-ad részéig, a végpontja)."""
    steps = len(points) - 1
    whole = max(0.0, min(1.0, k)) * steps
    path, end = QPainterPath(points[0]), points[0]
    for n in range(steps):
        if whole <= n:
            break
        end = points[n] + (points[n + 1] - points[n]) * min(1.0, whole - n)
        path.lineTo(end)
    return path, end


def crack_state(t) -> tuple:
    """(mekkora része látszik, gyógyul-e már) a repedés t. másodpercében."""
    if t < GROW:
        return t / GROW, False
    if t < GROW + HOLD:
        return 1.0, False
    q = min(1.0, (t - GROW - HOLD) / HEAL)
    return 1 - q * q * (3 - 2 * q), True


def ease(state, goal, k) -> bool:
    """A [x, y] helyet a cél felé viszi. Hamis, ha már ott van."""
    state[0] += (goal[0] - state[0]) * k
    state[1] += (goal[1] - state[1]) * k
    if abs(goal[0] - state[0]) + abs(goal[1] - state[1]) < .06:
        state[:] = goal
        return False
    return True


def gust_wave(q) -> float:
    """A széltől meglendülő tárgy kitérése (-1–1) a lengés q (0–1) pillanatában."""
    return math.sin(q * 7.6) * math.exp(-2.7 * q) * (1 - q) * 1.6 if 0 < q < 1 else 0.0


class GlassMotion:
    """Egy panel ikonjainak mozgása."""
    def __init__(self, glass):
        self.glass, self.view = glass, glass.view
        self.waves = []                                      # (útvonal, hely a cellában, kezdet)
        self.shakes = {}                                     # útvonal → (kezdet, irány, erő)
        self.hairs, self.cracks = {}, {}                     # útvonal → kezdet; útvonal → (hely, ágak, kezdet)
        self.press = None                                    # a lenyomott egérgomb: (hely, idő)
        self.sway, self.scroll = [0.0, 0.0], None            # a görgetéstől lengő folyadék (dőlés, sebesség); utolsó hely
        self.kicks = {}                                      # a meglökött mappák: útvonal → [dőlés, sebesség]
        self.over_folder = ""                                # ami fölött épp húznak
        self.tint = None                                     # (hely, szín, ikon, a húzott elemek)
        self.hover = ""                                      # az egér alatti elem
        self.leans, self.lean = {}, (0.0, 0.0)               # mágnes: útvonal → [x, y]; az egér alatti ikon célja
        self.drifts, self.drift = {}, {}                     # félrehúzódó sor: a mostani és a kívánt helyek
        self.t, self.shift = 0.0, QPointF()                  # a lebegés ideje; a most rajzolt ikon elmozdulása
        self.tunes, self.still = {}, None                    # útvonal → kezdet; ahol az egér megállt
        self.wind = None
        self.rest = QTimer(glass, singleShot=True, interval=REST)
        self.rest.timeout.connect(self.tune)
        self.recall = QTimer(glass, singleShot=True, interval=140)      # a tegnapi név előbukkanása
        self.recall.timeout.connect(self._old_name)
        self.clock = QTimer(glass, interval=GUST)                       # az ikonnézet megjelenése indítja
        self.clock.timeout.connect(self.blow)

    def on(self, key) -> bool:
        return self.glass.on(key) and not felulet.quiet_motion()

    def reset(self):
        self.waves.clear()
        self.shakes.clear()
        self.hairs.clear()
        self.cracks.clear()
        self.kicks.clear()
        self.sway, self.scroll = [0.0, 0.0], None
        self.press = None
        self.over_folder, self.tint = "", None
        self.hover, self.lean, self.still, self.wind = "", (0.0, 0.0), None, None
        for state in (self.leans, self.drifts, self.drift, self.tunes):
            state.clear()
        self.rest.stop()
        self.recall.stop()

    # --- kattintás
    def pressed(self, pos):
        self.press = (pos, time.monotonic())

    def released(self, pos):
        """Hosszan nyomva tartott gomb: erős kattintás."""
        press, self.press = self.press, None
        if press and time.monotonic() - press[1] >= HARD and (pos - press[0]).manhattanLength() < 6:
            self.crack(pos)

    def crack(self, pos):
        index = self.view.indexAt(pos)
        if index.isValid() and self.on("fHeal"):
            spot = QPointF(pos - self.view.visualRect(index).topLeft())
            self.cracks[self.glass.info(index).path] = (spot, crack_arms(random.Random()), time.monotonic())
            self.glass.wake()

    def clicked(self, index, info, spot):
        """spot: a kattintás helye a cellában."""
        now = time.monotonic()
        if self.on("fWave"):
            self.waves = self.waves[-5:] + [(info.path, QPointF(spot), now)]
        if self.on("fIris") and now - self.hairs.get(info.path, 0) > .5:
            self.hairs[info.path] = now
        if self.on("fNeigh"):
            self._ring_out(index, now)
        if info.folder:
            self.kick(info.path, .8 if spot.x() < self.view.visualRect(index).width() / 2 else -.8)
        if self.waves or self.hairs or self.shakes:
            self.glass.wake()

    # --- az egér közelsége
    def pointer(self, pos):
        """pos: az egér helye lenyomott gomb nélkül, vagy None."""
        index = self.view.indexAt(pos) if pos is not None else None
        valid = index is not None and index.isValid()
        path = self.glass.info(index).path if valid else ""
        self.lean = self._attract(pos, index) if valid and self.on("fMag") else (0.0, 0.0)
        if path != self.hover:
            self.hover, self.still = path, None
            self.drift = self._make_room(index) if valid and self.on("fDrift") else {}
            self.recall.stop()
            if path and self.glass.page.traces.yesterday(path):
                self.recall.start()
            self.rest.stop()
        if valid and self.on("fTune") and self.still != "kész" and (
                self.still is None or (pos - self.still).manhattanLength() > 4):
            self.still = pos
            self.rest.start()
        if path and any(self.lean):
            self.leans.setdefault(path, [0.0, 0.0])
        for other in self.drift:
            self.drifts.setdefault(other, [0.0, 0.0])
        if self.leans or self.drifts or self.on("fFloat"):
            self.glass.wake()

    def _old_name(self):
        name = self.glass.page.traces.yesterday(self.hover) if self.hover else ""
        if name:
            self.glass.page.fx.scenes.old_name(self.glass.page, self.hover, name)

    def _attract(self, pos, index) -> tuple:
        cell = self.view.visualRect(index)
        way = QPointF(pos) - QPointF(cell.center().x(), cell.top() + 4 + self.view.iconSize().height() / 2)
        far, reach = math.hypot(way.x(), way.y()), cell.width() * .92
        if not 1 < far < reach:
            return 0.0, 0.0
        power = 4.5 * min(1.0, far / (cell.width() * .3)) * min(1.0, (reach - far) / (reach * .25))
        return way.x() / far * power, way.y() / far * power

    def _make_room(self, index) -> dict:
        """A sor többi eleme merre húzódik; a távolabbiak kevésbé."""
        here, step, port = self.view.visualRect(index), self.view.gridSize().width(), self.view.viewport().width()
        goals = {}
        for side in (-1, 1):
            for n in range(1, 8):
                x = here.center().x() + side * n * step
                other = self.view.indexAt(QPointF(x, here.center().y()).toPoint())
                if not 0 <= x < port or not other.isValid():
                    break
                k = math.exp(-(n - 1) * .75)
                goals[self.glass.info(other).path] = (side * 6.0 * k, 1.0 * k)
        return goals

    def tune(self):
        if self.hover and self.on("fTune") and self.hover not in self.glass.peeks:
            self.still = "kész"                              # ugyanott állva csak egyszer szólal meg
            self.tunes[self.hover] = time.monotonic()
            self.glass.wake()

    # --- széllökés
    def blow(self):
        from PyQt6.QtWidgets import QApplication
        if not self.view.isVisible():
            self.clock.stop()
            return
        if (not (self.on("fBrz") or self.on("fWsh")) or not on_screen(self.view)
                or QApplication.mouseButtons() != Qt.MouseButton.NoButton
                or time.monotonic() - self.glass.material.moved > AWAKE):
            return
        self.wind = time.monotonic()
        if self.on("fSlosh") and self.on("fBrz"):
            self.sway[1] = 3.0
        self.glass.wake()

    def _gust(self, cell) -> float:
        """A lengés állása (0–1) ennél az elemnél; 0, ha a szél még nem ért ide, vagy már elült."""
        if self.wind is None:
            return 0.0
        q = (time.monotonic() - self.wind - max(0, cell.left()) / SPEED - max(0, cell.top()) / 3750) / SWING
        return q if 0 < q < 1 else 0.0

    def shadow_sway(self, cell) -> float:
        return gust_wave(self._gust(cell)) if self.wind is not None and self.on("fWsh") else 0.0

    def paint_wind(self, view):
        """Halvány fénycsíkok a szél útján, az ikonok mögött."""
        if self.wind is None or not self.on("fBrz"):
            return
        t, port = time.monotonic() - self.wind, view.viewport().rect()
        color = (235, 252, 255) if on_dark() else (0, 122, 168)
        p = QPainter(view.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for n in range(4):
            head, long = (t - n * .09) * SPEED * 1.25, 240.0
            base = port.height() * (.1 + .2 * n)
            parts = 12
            for k in range(parts):
                a, b = head - long * (1 - k / parts), head - long * (1 - (k + 1) / parts)
                if b < 0 or a > port.width():
                    continue
                p.setPen(QPen(QColor(*color, round(105 * (k + 1) / parts)), 1.7, cap=Qt.PenCapStyle.FlatCap))
                p.drawLine(QPointF(a, base + 12 * math.sin(a / 95 + n)), QPointF(b, base + 12 * math.sin(b / 95 + n)))
        p.end()

    # --- a folyadék tehetetlensége
    def scrolled(self, value):
        old, self.scroll = self.scroll, value
        if old is not None and old != value and self.on("fSlosh"):
            self.sway[1] = max(-7.0, min(7.0, self.sway[1] + (value - old) * .02))
            self.glass.wake()

    def kick(self, path, power):
        if path and self.on("fSlosh"):
            self.kicks.setdefault(os.path.normpath(path), [0.0, 0.0])[1] += 2.4 * power
            self.glass.wake()

    def tilt(self, path) -> float:
        own = self.kicks.get(path)
        tilt = self.sway[0] + (own[0] if own else 0.0)
        return max(-.2, min(.2, tilt)) if abs(tilt) > .002 else 0.0

    @staticmethod
    def _swing(state, gone) -> bool:
        """Csillapított rugó, apró lépésekben. Hamis, ha megnyugodott."""
        for _ in range(4):
            state[1] += (-130 * state[0] - 6.2 * state[1]) * gone / 4
            state[0] += state[1] * gone / 4
        if abs(state[0]) < .003 and abs(state[1]) < .03:
            state[:] = [0.0, 0.0]
            return False
        return True

    # --- húzás a feliratok fölött
    def dragged_over(self, pos, folder, paths):
        """pos: a húzás helye ebben a nézetben, vagy None, ha nem itt jár."""
        folder = os.path.normpath(folder) if folder and pos is not None else ""
        if folder != self.over_folder:
            self.over_folder = folder
            self.kick(folder, .7)
        old, self.tint = self.tint, None
        if pos is not None and paths and self.on("fTint"):
            key = os.path.normpath(paths[0])
            if old and key in old[3]:
                color, icon, taken = old[1:]
            else:
                from .fajlikonok import document_icon, folder_icon
                icon = folder_icon() if os.path.isdir(key) else document_icon(key.rpartition(".")[2])
                color, taken = self.glass.light._color(icon), {os.path.normpath(path) for path in paths[:200]}
            self.tint = (QPointF(pos), color, icon, taken)
        for tint in (old, self.tint):
            if tint:
                r = SPILL + 4
                self.view.viewport().update(QRectF(tint[0] - QPointF(r, r), tint[0] + QPointF(r, r)).toAlignedRect())

    def _paint_tint(self, p, info, rect, shape):
        """A felirat mögé húzott fájl színe és elmosódó képe, a szöveg alatt."""
        spot, color, icon, taken = self.tint
        if info.path in taken or not rect.intersects(QRectF(spot - QPointF(SPILL, SPILL), spot + QPointF(SPILL, SPILL))):
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        glow = QRadialGradient(spot, SPILL)
        for at, alpha in ((0, 205), (.6, 130), (1, 0)):
            glow.setColorAt(at, QColor(color.red(), color.green(), color.blue(), alpha))
        p.fillRect(rect, glow)
        p.setOpacity(.34)
        picture = icon.pixmap(24, 24)                        # kicsiből felnagyítva: lágyan elmosódik
        p.drawPixmap(QRectF(spot - QPointF(38, 38), spot + QPointF(38, 38)), picture, QRectF(picture.rect()))
        p.restore()

    def _ring_out(self, index, now):
        """A három legközelebbi szomszéd megkoccan; a távolabbi később és gyengébben."""
        grid, center = self.view.gridSize(), self.view.visualRect(index).center()
        found = {}
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                other = self.view.indexAt(center + QRect(dx * grid.width(), dy * grid.height(), 1, 1).topLeft())
                if (dx or dy) and other.isValid() and other != index:
                    way = self.view.visualRect(other).center() - center
                    found[self.glass.info(other).path] = (math.hypot(way.x(), way.y()), way.x())
        near = sorted(found.items(), key=lambda item: item[1][0])[:3]
        for n, (path, (far, side)) in enumerate(near):
            self.shakes[path] = (now + .09 + .095 * far / max(1, grid.width()), 1 if side >= 0 else -1, 1 - n * .24)

    # --- mozgás
    def _dirty(self, path):
        """A mozgó elem kilóghat a cellájából."""
        index = self.glass.page.model.index(path)
        if index.isValid():
            self.view.viewport().update(self.view.visualRect(index).adjusted(-12, -12, 12, 12))

    def step(self, now, gone) -> bool:
        """Igaz, ha még mozog valami."""
        paths = {path for path, *_rest in self.waves} | set(self.shakes) | set(self.hairs) | set(self.cracks)
        self.waves = [wave for wave in self.waves if now - wave[2] < WAVE]
        self.shakes = {path: shake for path, shake in self.shakes.items() if now - shake[0] < SHAKE}
        self.hairs = {path: start for path, start in self.hairs.items() if now - start < HAIR}
        self.cracks = {path: crack for path, crack in self.cracks.items() if now - crack[2] < GROW + HOLD + HEAL}
        for path in paths:                                   # a most lejártat is, hogy ne maradjon nyoma
            self._dirty(path)
        for path in list(self.kicks):
            if not self._swing(self.kicks[path], gone):
                del self.kicks[path]
            self._dirty(path)
        rolling = any(self.sway)
        if rolling:
            rolling = self._swing(self.sway, gone)
            self.view.viewport().update()                    # megnyugváskor is, hogy vízszintesen maradjon
        moving = self._step_places(min(1.0, gone * 11))
        for path in list(self.tunes):
            if now - self.tunes[path] >= TUNE:
                del self.tunes[path]
            self._dirty(path)
        if self.wind is not None:
            port = self.view.viewport().rect()
            if now - self.wind > port.width() / SPEED + port.height() / 3750 + SWING:
                self.wind = None
            self.view.viewport().update()
        return bool(moving or rolling or self.kicks or self.waves or self.shakes or self.hairs or self.cracks
                    or self.tunes or self.wind is not None)

    def _step_places(self, k) -> bool:
        moving = False
        for places, goals in ((self.leans, {self.hover: self.lean}), (self.drifts, self.drift)):
            for path, place in list(places.items()):
                goal = goals.get(path, (0.0, 0.0))
                if tuple(place) != tuple(goal):
                    moving = ease(place, goal, k) or moving
                    self._dirty(path)
                if not any(place) and not any(goal):
                    del places[path]
        return moving

    def step_float(self, now, gone) -> bool:
        """A lebegés lassú; ha az egér rég nem járt itt, megáll."""
        if not self.on("fFloat") or now - self.glass.material.moved > CALM or not self.view.isVisible():
            return False
        self.t += gone
        self.view.viewport().update()
        return True

    # --- rajz
    def lift(self, p, info, box):
        """Csak az ikon elmozdulása (mágnes és lebegés); a drop állítja vissza."""
        lean = self.leans.get(info.path)
        self.shift = QPointF(*lean) if lean else QPointF()
        if self.on("fFloat"):
            self.shift += QPointF(0, 1.7 * math.sin(self.t * 1.3 + zlib.crc32(info.path.encode("utf-8", "replace")) % 63 / 10))
        if not self.shift.isNull():
            p.translate(self.shift)

    def drop(self, p):
        if not self.shift.isNull():
            p.translate(-self.shift)

    def place(self, p, index, cell):
        """Az egész elem elmozdulása és dőlése, minden más rajz előtt."""
        if self.drifts:
            place = self.drifts.get(self.glass.info(index).path)
            if place:
                p.translate(QPointF(*place))
        if self.wind is not None and self.on("fBrz"):
            swing = gust_wave(self._gust(cell))
            if swing:
                foot = QPointF(cell.center().x(), cell.bottom())
                p.translate(foot + QPointF(5 * swing, 0))
                p.rotate(3 * swing)
                p.translate(-foot)
        shake = self.shakes.get(self.glass.info(index).path) if self.shakes else None
        if shake:
            t = time.monotonic() - shake[0]
            if 0 < t < SHAKE:
                k = shake[2] * math.exp(-4.6 * t) * (1 - t / SHAKE)
                foot = QPointF(cell.center().x(), cell.bottom())
                p.translate(foot + QPointF(shake[1] * 2.4 * k * math.sin(t * 34), 0))
                p.rotate(shake[1] * 3.2 * k * math.sin(t * 34 + .5))
                p.translate(-foot)

    def _inside(self, p, icon, box, media, draw):
        """draw(festő, szélesség, magasság) az ikon alakjára vágva; minden képkockán újra készül."""
        if media:
            shape = QPainterPath()
            shape.addRoundedRect(QRectF(box), 10, 10)
            p.save()
            p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
            p.translate(QPointF(box.topLeft()))
            draw(p, box.width(), box.height())
            p.restore()
            return
        shape = icon.pixmap(box.size(), p.device().devicePixelRatioF())
        layer = QPixmap(shape.size())
        layer.setDevicePixelRatio(shape.devicePixelRatio())
        layer.fill(Qt.GlobalColor.transparent)
        size = layer.deviceIndependentSize()
        q = QPainter(layer)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw(q, size.width(), size.height())
        q.resetTransform()
        q.setOpacity(1)
        q.setClipping(False)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        q.drawPixmap(0, 0, shape)
        q.end()
        p.drawPixmap(QPointF(box.x() + (box.width() - size.width()) / 2, box.y() + (box.height() - size.height()) / 2), layer)

    def over(self, p, option, info, box, media):
        """Az ikonon, a felirat előtt."""
        now = time.monotonic()
        waves = [wave for wave in self.waves if wave[0] == info.path]
        crack, tune = self.cracks.get(info.path), self.tunes.get(info.path)
        gust = self._gust(option.rect) if self.wind is not None and self.on("fBrz") else 0.0
        if not waves and not crack and tune is None and not 0 < gust < .45:
            return
        shift = QPointF(option.rect.topLeft() - box.topLeft())

        def spot(at, w, h):
            at = at + shift
            return QPointF(max(w * .14, min(w * .86, at.x())), max(h * .2, min(h * .84, at.y())))

        def draw(q, w, h):
            for _path, at, start in waves:
                self._rings(q, spot(at, w, h), w, now - start)
            if crack:
                self._crack(q, spot(crack[0], w, h), w, crack[1], *crack_state(now - crack[2]))
            if tune is not None:
                self._string(q, w, h * (.64 if info.folder else .5), (now - tune) / TUNE)
            if 0 < gust < .45:                               # a szél fénye végigfut az üvegen
                x = w * (gust / .45 * 1.6 - .3)
                shine = QLinearGradient(x - w * .2, 0, x + w * .2, h * .16)
                for at, alpha in ((0, 0), (.5, 140), (1, 0)):
                    shine.setColorAt(at, QColor(245, 253, 255, alpha))
                q.fillRect(QRectF(0, 0, w, h), shine)
        self._inside(p, option.icon, box, media, draw)

    @staticmethod
    def _rings(q, center, w, t):
        q.setBrush(Qt.BrushStyle.NoBrush)
        for n, (width, power) in enumerate(((.064, 1), (.036, .85), (.021, .6))):
            k = (t - n * .13) / .9
            if 0 < k < 1:
                r = w * .74 * (1 - (1 - k) ** 2.4)
                for wide, color, alpha in ((2.2, (120, 226, 255), 90), (1, (244, 254, 255), 235)):
                    q.setPen(QPen(QColor(*color, round(alpha * power * (1 - k))), max(1.0, w * width * wide * (1 - k * .5))))
                    q.drawEllipse(center, r, r)

    @staticmethod
    def _string(q, w, y, t):
        """Az üvegen végigfutó, majd elhaló húr."""
        if not 0 < t < 1:
            return
        head, high = min(1.0, t * 2.6), w * .055 * math.exp(-3 * t) * min(1.0, t * 7)
        fade = 1.0 if t < .6 else (1 - t) / .4
        q.setBrush(Qt.BrushStyle.NoBrush)
        for waves, late, width, color in ((4, 0, w * .05, QColor(143, 236, 255, round(80 * fade))),
                                          (4, 0, max(1.0, w * .014), QColor(255, 255, 255, round(250 * fade))),
                                          (5, 1, max(.7, w * .009), QColor(223, 250, 255, round(150 * fade)))):
            path = QPainterPath(QPointF(w * .04, y))
            for n in range(1, round(36 * head) + 1):
                u = n / 36
                path.lineTo(w * (.04 + .92 * u),
                            y + math.sin(math.pi * u) * math.sin(u * math.pi * waves + late) * high * math.cos(t * 92 + late))
            q.setPen(QPen(color, width))
            q.drawPath(path)

    @staticmethod
    def _crack(q, center, w, arms, shown, healing):
        q.setBrush(Qt.BrushStyle.NoBrush)
        for points, deep in arms:
            long = min(1.0, shown * 1.5 - deep * (.3 if healing else .35))
            if long <= .01:
                continue
            path, end = part_of([center + point * w for point in points], long)
            thick = max(.7, w * .011) * (1, .75, .55)[deep]
            q.setPen(QPen(QColor(13, 58, 85, 150), thick * 1.6))
            q.drawPath(path.translated(.8, .9))
            q.setPen(QPen(QColor(255, 255, 255, 245), thick))
            q.drawPath(path)
            if healing and long < .995:                      # ahol épp összeforr, ott izzik
                q.setPen(Qt.PenStyle.NoPen)
                for r, alpha in ((3.4, 80), (1.7, 225)):
                    q.setBrush(QColor(143, 246, 255, alpha))
                    q.drawEllipse(end, thick * r, thick * r)
                q.setBrush(Qt.BrushStyle.NoBrush)

    def caption(self, p, info, rect, radius):
        """A névsáv üvegén, a szöveg alatt: végigfutó fény, a végén szivárványos hajszállal."""
        start = self.hairs.get(info.path)
        if start is None and self.tint is None:
            return
        shape = QPainterPath()
        shape.addRoundedRect(rect, radius, radius)
        if self.tint is not None:
            self._paint_tint(p, info, rect, shape)
        if start is None:
            return
        t = time.monotonic() - start
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        k = t / .62
        if k < 1:
            x = rect.left() + rect.width() * (1.5 * k * k - .25)
            shine = QLinearGradient(x - 16, rect.top(), x + 16, rect.top() + 7)
            for at, alpha in ((0, 0), (.5, 170), (1, 0)):
                shine.setColorAt(at, QColor(240, 253, 255, alpha))
            p.fillRect(rect, shine)
        k = (t - .42) / (HAIR - .42)
        if 0 < k < 1:
            h, right = rect.height(), rect.right()
            hair = QPainterPath(QPointF(right - h * .16, rect.top() + h * .2))
            hair.cubicTo(QPointF(right - h * .5, rect.top() + h * .62), QPointF(right - h * .95, rect.top() + h * .7),
                         QPointF(right - min(rect.width() * .46, h * 1.75), rect.top() + h * .86))
            tail, head = max(0.0, k * 1.5 - .5), min(1.0, k * 1.9)
            steps = 18
            p.setBrush(Qt.BrushStyle.NoBrush)
            for n in range(steps):                           # a hajszál a színein végighaladva rajzolódik ki
                a, b = tail + (head - tail) * n / steps, tail + (head - tail) * (n + 1) / steps
                color = QColor(RAINBOW[min(5, int((a + b) / 2 * 6))])
                color.setAlphaF(.95 * min(1.0, k * 5) * min(1.0, (1 - k) * 3))
                p.setPen(QPen(color, 1.9, cap=Qt.PenCapStyle.RoundCap))
                p.drawLine(hair.pointAtPercent(min(1.0, a)), hair.pointAtPercent(min(1.0, b)))
        p.restore()
