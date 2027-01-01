"""Áthelyezéskor a fájl ikonja a helyén porrá válik, a szél átviszi a másik panelbe, és ott a porból újra összeáll.

Tizenegyféle úton mehet (STYLES): láthatatlan csőben (homokcso.py), széllel és fátyolokkal, vékony forgószéllel (forgoszel.py), széles
örvénnyel (orveny.py), villámmal (villam.py), parázsként (parazs.py), fénycsövekben (fenycsovek.py), kék-arany fénysodrásban
(sodras.py), spirális auróraként (aurora.py) homokáramban vagy hullámrácsos fényfüggönyként (hullamracs.py); mindnek választható a színe.
Ugyanez az összeállás jó a másoláshoz (keep: az eredeti ikon a helyén marad), a be- és a kicsomagoláshoz (nincs
forrás: a por a semmiből, körbe gyűlik össze). Minden helyzet az eltelt időből számolódik. Amíg az új ikon nem állt össze, a nézet
nem rajzolja ki (unborn); ha az effekt bármiért abbamarad, a fájl azonnal látszik."""
import math
import os
import random

from PyQt6.QtCore import QElapsedTimer, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QImage, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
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
PART = ".resz"                                 # a készülő archívum végződése (archivum.make_archive)
WAIT = .5                                      # ennél rövidebb műveletnél nem indul el a folyamatos homok
SEEN = 5.0                                     # az effekt akkor is látszik ennyi ideig, ha maga a művelet rövidebb (mp)
LIT = 1.0                                      # helyben kibontásnál ennyi ideig kell látszania, hogy a végén már ne kelljen másik
STYLE_KEY, COLOR_KEY = "opt/dust_style", "opt/dust_color"
BOLT_KEY, EMBER_KEY, STRAND_KEY = "opt/bolt_color", "opt/ember_color", "opt/strand_color"       # ezeknek az utaknak saját színe van
STREAM_KEY, AURORA_KEY, MESH_KEY = "opt/stream_color", "opt/aurora_color", "opt/mesh_color"      # és ezeknek is
SWITCHED_KEY = "opt/dust_flow_default"         # az egyszeri átállás megtörtént (take_new_default)
STYLES = (("sandflow", "Homokáram (alap)"),    # a homok útja; az első az alapértelmezett
          ("tube", "Láthatatlan csőben"), ("wind", "Széllel, fátyollal"), ("whirl", "Forgószél"),
          ("vortex", "Örvény"), ("bolt", "Villám"), ("ember", "Parázs"), ("strands", "Fénycsövek"),
          ("stream", "Kék-arany fénysodrás"), ("aurora", "Spirális auróra"), ("mesh", "Hullámrácsos fényfüggöny"))
WHIRLS = ("whirl", "vortex", "bolt", "ember", "strands", "stream", "aurora", "mesh", "sandflow")                 # ezek a be- és kicsomagolásnál és a törlésnél is másként mennek
# A választható színek: (kulcs, név, árnyalatok). Árnyalat nélkül az ikon színeiből és homokszínből kever.
SHADES = (("gold", "Arany", ("#ffb300", "#ffd24a", "#e08a00")),
          ("turquoise", "Türkiz", ("#00b8c4", "#22e0dc", "#00838f")),
          ("emerald", "Smaragdzöld", ("#12b76a", "#4be08f", "#067a45")),
          ("purple", "Lila", ("#8b3dff", "#b98aff", "#5b16c9")),
          ("pink", "Rózsaszín", ("#ff2f92", "#ff86c0", "#c2136a")),
          ("ember", "Parázs", ("#ff3b1f", "#ff8a1f", "#c21807")),
          ("rainbow", "Szivárvány", ("#ff3b30", "#ff9500", "#ffd60a", "#30c759", "#00b8d9", "#2f6bff", "#8b3dff", "#ff2f92")))
COLORS = (("rainbow", "Szivárvány (alap)", SHADES[-1][2]), ("sand", "Homokszín", ()), *SHADES[:-1])      # a homoké; az első az alap
BOLT_COLORS = (("blue", "Kék (alap)", ()), *SHADES)                              # a villám választható színei
EMBER_COLORS = (("glow", "Izzó narancs (alap)", ()), *((key, "Vörös" if key == "ember" else label, shades) for key, label, shades in SHADES))
STRAND_COLORS = (("mixed", "Kék, színes fényekkel (alap)", ()), *EMBER_COLORS[1:])
STREAM_COLORS = (("mixed", "Türkizből arany (alap)", ()), *EMBER_COLORS[1:])
AURORA_COLORS = (("mixed", "Zöld, kék és lila (alap)", ()), *EMBER_COLORS[1:])
MESH_COLORS = (("mixed", "Kékeszöld és lila (alap)", ()), *EMBER_COLORS[1:])
SETTLE = .4                                    # az új fájl előbb a lista végére kerül, ennyi idő alatt rendeződik a helyére


def tones(key) -> tuple:
    """Egy választható szín árnyalatai; ismeretlen vagy üres kulcsnál az alap (üres)."""
    if isinstance(key, str) and key.startswith("#") and len(key) == 7 and QColor.isValidColor(key):
        color = QColor(key)
        return color.name(), color.lighter(130).name(), color.darker(125).name()
    return next((shades for name, _label, shades in COLORS if name == key), ())


def chosen(ctrl) -> tuple:
    """A Beállításokban választott homokszín árnyalatai; ha a választott útnak saját színe van, akkor azé."""
    settings, key = getattr(ctrl, "settings", None), color_key(dust_style(ctrl))
    saved = str(settings.value(key, "") or "") if settings is not None else ""
    return tones(saved or (COLORS[0][0] if key == COLOR_KEY else ""))


def color_key(style) -> str:
    """Melyik beállítás adja ennek az útnak a színét. Videokártya nélkül mindegyik helyett homok megy, a homok színével."""
    return getattr(whirl_of(style), "COLOR_KEY", COLOR_KEY)


def dust_style(ctrl):
    settings = getattr(ctrl, "settings", None)
    value = settings.value(STYLE_KEY, "") if settings is not None else ""
    return value if any(value == key for key, _ in STYLES) else STYLES[0][0]


def take_new_default(settings):
    """Egyszeri átállás a szivárványszínű Homokáramra. A Beállítások mentése az érintetlen értékeket is kiírja, ezért a régi alap
    (cső, homokszínnel) nem választás: az is átáll. Aki mást állított be, annál semmi sem változik."""
    if settings.value(SWITCHED_KEY, False, type=bool):
        return
    settings.setValue(SWITCHED_KEY, True)
    style, color = (str(settings.value(key, "") or "") for key in (STYLE_KEY, COLOR_KEY))
    if style in ("", "tube") and color in ("", "sand"):
        settings.remove(STYLE_KEY)
        settings.remove(COLOR_KEY)
    elif not color:                                          # saját út, szín nélkül: maradjon a megszokott homokszín
        settings.setValue(COLOR_KEY, "sand")


def tubed(ctrl) -> bool:
    # Rövid, illetve egyetlen panelt érintő művelethez a cső marad.
    return dust_style(ctrl) != "wind"


def whirl_of(style):
    """A WHIRLS egyikének modulja (MASOLAS, CSOMAGOLAS, TORLES, PROBA, SZALLO), vagy None. A forgószélen kívül mindhez videokártya
    kell, nélküle a forgószél megy."""
    if style == "sandflow":
        from . import homokaram
        return homokaram
    if style not in WHIRLS:
        return None
    from . import aurora, fenycsovek, forgoszel, hullamracs, orveny, parazs, sodras, villam
    module = {"vortex": orveny, "bolt": villam, "ember": parazs, "strands": fenycsovek, "stream": sodras, "aurora": aurora, "mesh": hullamracs}.get(style)
    return module if module is not None and module.usable() else forgoszel


def works(known, engine) -> bool:
    """Elindul-e ez a videokártyás rajzoló; a választ a known listában jegyzi meg."""
    if not known:
        try:
            engine().close()
            known.append(True)
        except Exception:                                    # noqa: BLE001 – régi kártya, hiányzó csomag
            known.append(False)
    return known[0]


class Szallo:
    """Egy ikon útja. src: honnan (None: a semmiből), dst: hová. land: ott össze is áll (False: a cél nem látszik,
    a por a panel széléig száll). keep: másolás, az eredeti ép marad. ghost: a halvány készülő másolat helyén áll össze.
    fade: nincs ott a fájl, amely átvenné a helyét, ezért a végén elhalványul. shades: a homok és a fátyol választott
    árnyalatai (üres: az ikon színe és homokszín)."""
    PACE = 1.0                                               # az effekt hossza a szokásoshoz képest
    FREE = LEAVE[1] + .02                                    # áthelyezésnél ekkor csúszhatnak a többiek a megüresedett helyre (0..1)
    BORROWS = False                                          # másoláskor az eredeti ikont is ő rajzolja-e
    thin, area = 1.0, None                                   # az örvény vastagsága, és ezen belül kanyarodhat

    @staticmethod
    def screen():
        """A réteg képét rajzoló videokártya."""
        return CsoKep(False)

    @staticmethod
    def picture(_view, icon, box, ratio):
        """Az ikon képe, amely az úton megy."""
        return Kep.from_icon(icon, box, ratio).pix

    def zone(self):
        """Ekkora hely kell neki a főablakon."""
        zone = QRect()
        for rect in filter(None, (self.src, self.dst)):
            side = round(1.5 * rect.height()) + 24
            zone = zone.united(rect.adjusted(-side, -side, side, side))
        return zone

    def __init__(self, pix, src, dst, rnd, delay=0.0, light=False, keep=False, shades=()):
        self.shades = [QColor(c) for c in shades]
        self.pix, self.src, self.dst, self.delay, self.keep = pix, src, dst, delay, keep
        self.u, self.land, self.ghost, self.fade = 0.0, True, False, False
        home = src or dst
        self.unit = max(.6, min(2.0, home.height() / 110))
        self.back = src is not None and dst.center().x() < src.center().x() - 20
        silk = (tuple(shades) * 8)[:8] or SILK
        colors = [self.shades[0] if shades else main_color(pix).lighter(125)] + rnd.sample(silk, 3 if light else 5)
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
        coverage = 0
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
                coverage += color.alpha()
                if color.alpha() > 60:
                    seeds.append((off, on, k, v, color))
        # A helyben összeálló üvegikon áttetsző részeit ne takarják el a még repülő szemcsék.
        self.grain_opacity = coverage / (255 * max(1, len(self.coming))) if self.src is None else 1.
        self.going.sort(key=lambda one: one[0])
        self.coming.sort(key=lambda one: one[0])
        self.grains = {}
        for off, on, k, v, color in rnd.sample(seeds, min(most, len(seeds))):
            silk = min(range(len(self.silks)), key=lambda i: abs(self.silks[i][1] + .5 - v) + rnd.uniform(0, .3))
            mix, tint = rnd.uniform(.25, .7), self.silks[silk][0] if rnd.random() < .35 else SAND
            key = tuple(round((a * (1 - mix) + b * mix) / 24) * 24 for a, b in
                        zip((color.red(), color.green(), color.blue()), (tint.red(), tint.green(), tint.blue())))
            if self.shades:
                key = rnd.choice(self.shades).getRgb()[:3]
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
        self.shade(p, u)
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

    def shade(self, p, u):
        """Az eddig halványan látszó, készülő másolat elhalványul."""
        if self.ghost and u < .35:
            p.setOpacity(FAINT * (1 - smooth(u / .35)))
            p.drawPixmap(self.dst, self.pix)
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

    def _grains(self, p, u, fine=False):
        size = 0 if fine else max(1.0, 1.15 * self.unit ** .5)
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
                p.setPen(QPen(QColor(*(min(255, c) for c in color), round(self.grain_opacity * (70, 150, 235)[level])), size * (1.55 if big else 1),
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


class CsoSzallo(Szallo):
    """Ugyanez a láthatatlan csőben. A képét a videokártya rajzolja (homokcso.Cso); ha az nem megy, a paint() kevesebb
    szemmel, ugyanazon az úton. Ezért a szemei csak akkor készülnek el, ha tényleg ő rajzol."""

    def __init__(self, pix, src, dst, rnd, delay=0.0, light=False, keep=False, shades=()):
        self.seed, self.grains, self.landed = rnd.random(), None, 0
        super().__init__(pix, src, dst, rnd, delay, light, keep, shades)
        self.grown, self._wish = None, (random.Random(rnd.random()), 900 if light else 4200, 6000 if light else 14000)

    @staticmethod
    def screen():
        return CsoKep(True)

    def _sand(self, rnd, most, fine):
        pass

    @property
    def tau(self):
        from .homokcso import END, WHOLE
        return self.u / END * WHOLE

    @property
    def glow(self):
        return 1 - smooth((self.u - .95) / .05) if self.fade else 1.0

    @property
    def bodies(self):
        return self.src is not None and not self.keep, self.land

    def paint(self, p):
        if self.grains is None:
            super()._sand(*self._wish)
        self._bodies(p, self.u)
        if 0 < self.u < 1:
            self._grains(p, self.u)

    def _grains(self, p, u):
        if self.src is None:
            super()._grains(p, u)
            return
        from .homokcso import DUNE, Palya
        road, tones = Palya(self.src, self.dst), self.shades or [QColor(c) for c in DUNE]
        size, layers = max(1.2, 1.3 * self.unit ** .5), {}
        for grains in self.grains.values():
            for off, on, k, v, silk, stray, pace, big, _start in grains:
                t = (u - off) / (on - off)
                if 0 < t < 1:
                    here = QPointF(self.src.x() + k * self.src.width(), self.src.y() + v * self.src.height())
                    there = QPointF(self.dst.x() + k * self.dst.width(), self.dst.y() + v * self.dst.height())
                    at, shade = in_tube(road, here, there, t, 9 * k + 17 * v + stray, 26 * u)
                    level = 2 if t > .12 or not self.keep else 0
                    if not self.land and t > .7:             # nincs hol összeállnia: a végén elfogy
                        level = 1 if t < .85 else 0
                    layers.setdefault((int(silk + 5 * pace + 3 * stray) % len(tones), shade, level, big), []).append(at)
        draw_grains(p, layers, tones, size)


def in_tube(road, here, there, t, turn, now):
    """(hely, árnyék) egy szemnek a csőben: t: hol tart az útján (0..1), turn: hol van a cső falán, now: az örvénylés."""
    into, out = min(1.0, t / .28), max(0.0, (t - .72) / .28)
    middle, side = road.at((t - .2) / .6)
    level = math.sin(turn * 6.283 - 5 * t + now)
    at = middle + side * (road.wide * level)
    if into < 1:
        at = here + (at - here) * into ** 2.1
    if out > 0:
        at = there + (at - there) * (1 - out) ** 2.1
    return at, 1 if abs(level) > .8 and into == 1 and not out else 0


def draw_grains(p, layers, tones, size):
    """layers: (hányadik szín, árnyékos-e, erősség, nagy-e) → a szemek helye."""
    for (tone, shade, level, big), points in layers.items():
        color = tones[tone].darker(150) if shade else QColor(tones[tone])
        color.setAlpha((70, 150, 235)[level])
        p.setPen(QPen(color, size * (1.4 if big else 1), cap=Qt.PenCapStyle.RoundCap))
        p.drawPoints(points)


class CsoKep:
    """Egy fedőréteg csöve: a videokártya képe, amíg az megy; utána (vagy nélküle) a réteg maga rajzol."""
    MODE = QPainter.CompositionMode.CompositionMode_SourceOver

    def __init__(self, on):
        self.on, self.engine, self.picture = on, None, None

    def draw(self, zone, dpr, items) -> bool:
        """Elkészíti a zone képét; False, ha a rétegnek magának kell rajzolnia."""
        if not self.on:
            return False
        try:
            if self.engine is None:
                self.engine = self.make(dpr)
            self.picture = self.engine.image(zone, items)
        except Exception:                                    # noqa: BLE001 – régi kártya, hiányzó csomag, frissült meghajtó
            self.close()
            self.on = False
        return self.on

    def make(self, dpr):
        from .homokcso import Cso
        return Cso(dpr)

    def close(self):
        engine, self.engine, self.picture = self.engine, None, None
        if engine is not None:
            engine.close()


class Szemcses:
    """Egy ikon, amely szemcsénként épül fel (alulról) vagy bomlik le (felülről); part: ennyi van meg az útból (0..1)."""

    def __init__(self, erode):
        self.erode, self.key, self.pix, self.shape, self.cells, self.laid = erode, None, None, None, [], 0

    def fit(self, icon, size, ratio) -> list:
        """Új ikonnál vagy méretnél (nagyítás, listanézet) elölről kezdi, és az ikon színeit adja vissza."""
        key = (icon.cacheKey(), size.width(), size.height(), ratio)
        if key == self.key:
            return []
        pix = Kep.from_icon(icon, QRect(QPoint(), size), ratio).pix
        image, rnd, cells, colors = pix.toImage(), random.Random(7), [], []
        width, height = image.width(), image.height()
        side = max(1, round(math.sqrt(width * height / 9000)))
        for x in range(0, width, side):
            for y in range(0, height, side):
                color = image.pixelColor(min(width - 1, x + side // 2), min(height - 1, y + side // 2))
                if color.alpha() < 12:
                    continue
                at = (y / height if self.erode else 1 - y / height) + .05 * math.sin(x / width * 9) + rnd.gauss(0, .025)
                cells.append((at, QRect(x, y, side, side)))
                if color.alpha() > 60:
                    colors.append(color)
        cells.sort(key=lambda one: one[0])
        self.key, self.pix, self.cells, self.laid = key, pix, [cell for _at, cell in cells], 0
        self.shape = QPixmap(pix)
        if not self.erode:
            self.shape.fill(Qt.GlobalColor.transparent)
        return colors

    def paint(self, p, box, part):
        want = round(len(self.cells) * max(0.0, min(1.0, part)))
        if want > self.laid:
            q, ratio = QPainter(self.shape), self.shape.devicePixelRatio()
            if self.erode:
                q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            for cell in self.cells[self.laid:want]:
                area = QRectF(cell.x() / ratio, cell.y() / ratio, cell.width() / ratio, cell.height() / ratio)
                if self.erode:
                    q.fillRect(area, Qt.GlobalColor.black)
                else:
                    q.drawPixmap(area, self.pix, QRectF(cell))
            q.end()
            self.laid = want
        p.drawPixmap(box, self.shape)


class Folyam(QWidget):
    """Hosszú művelet közben végig pereg a homok a forrás ikonjáról, és alulról fölfelé felépíti belőle az újat: annyi áll
    belőle, amennyi már kész. Áthelyezéskor (move) a forrás ikonja ugyanennyit fogy, felülről lefelé. A helyeket minden képkockánál újra megkeresi, így görgetéskor és mappaváltáskor is jó
    helyen van; ha a cél nem látszik, nem rajzol. Ha a forrás nem látszik, a homok körbe gyűlik össze. Ha a művelet hamar kész, akkor
    is végigmegy: a stop() után még rest másodpercig tart, a két ikont addig ez rajzolja."""
    GRAINS = 1500
    FADE = .5                                            # a legvégén ennyi idő alatt tűnik el (mp)
    LIT = LIT
    BANDS, LINES, STEPS, ZOOM = 5, 8, 22, .4             # a fátyol szalagjai, szálai, törései; kicsiben rajzolva lágy és gyors

    def __init__(self, owner, source, target, move=False):
        super().__init__(owner.page)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.owner, self.source, self.target = owner, source, target
        self.part, self.shown = 0.0, 0.0                     # ennyi van kész, és ennyi látszik belőle (0..1)
        self.src = self.dst = None
        self.born, self.left = Szemcses(False), Szemcses(True) if move else None
        self.ending = False                                  # kész: a csőben maradt homok még elhalványul
        self.rest = 0.0                                      # a stop() előtt kapja: ennyi ideig kell még látszania
        self.highlight = None                                # a rest alatt ez a nézet rajzolja halványan az új elemet
        self.glide, self.sorts = QPointF(), 0                # az új elem közepe, és hányszor kellett a helyére rendezni
        self.spots, self.held, self.looked = None, None, -1e9            # áthelyezéskor a forrás mellett álló fájlok helye
        self._closed = False
        self.seen = self.whole = False                       # látszik-e a cél, illetve a forrás ikonja
        self.view = None                                     # ez a nézet rajzolja halványan a fogyó ikont
        self.lit = 0.0                                       # ennyi ideig látszott eddig (mp)
        self.t, self.fade = 0.0, 0.0                         # a pergés ideje (szünetben áll), és a beúszása
        rnd = random.Random()
        u = rnd.uniform
        self.grains = [(u(0, 1), u(2.3, 4.2), u(0, 1), u(0, 1), rnd.gauss(0, .42), u(0, 6.283), u(0, 6.283), u(1.0, 2.3),
                        rnd.random() < .3, rnd.randrange(8)) for _ in range(self.GRAINS)]
        ctrl = getattr(owner.page, "ctrl", None)
        self.tubed = tubed(ctrl)
        self.tube, self.seed = CsoKep(self.tubed), rnd.random()
        self.shades = [QColor(c) for c in chosen(ctrl)]
        self.inks = [self.shades[i % len(self.shades)] if self.shades else SAND for i in range(8)]
        silk = self.shades or [QColor(c) for c in SILK]
        self.bands = [(silk[i % len(silk)], -.42 + .84 * (i + .5) / self.BANDS + u(-.08, .08), u(.16, .34), u(0, 6.283),
                       u(.8, 1.5), u(0, 6.283)) for i in range(self.BANDS)]
        self.clock = QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self, interval=16 if self.tubed else 33)
        self.timer.timeout.connect(self.step)
        self.timer.start()
        self.hide()

    def place(self, path, body=None):
        """(az ikon helye a fájlkezelőben, látszik-e) vagy None, ha ez a mappa most nincs nyitva."""
        pane = self.owner._pane(os.path.dirname(path)) if path else None
        index = pane.model.index(path) if pane is not None else None
        if index is None or not index.isValid():
            return None
        view = pane.view
        rect, picture = view.visualRect(index), _icon(view, index)
        if path.endswith(PART):                              # a készülő archívum már a végleges ikonjával épül
            picture = document_icon(path[:-len(PART)].rpartition(".")[2])
        if rect.isEmpty():
            return None
        own = _own_box(view, rect)
        if own is not None:
            box = own
        elif isinstance(view, QTreeView):                    # a listában a sor saját kis ikonja
            side = max(14, min(rect.height() - 2, view.iconSize().height() if view.iconSize().height() > 0 else 22))
            box = QRect(rect.x() + 3, rect.center().y() - side // 2, side, side)
        else:
            box = _icon_box(view, rect, picture)
        port = view.viewport().rect()
        seen, middle = port.contains(box.center()), box.center()
        box.moveCenter(QPoint(max(port.left(), min(port.right(), middle.x())),
                              max(port.top(), min(port.bottom(), middle.y()))))
        if body is not None and isinstance(picture, QIcon):
            colors = body.fit(picture, box.size(), self.devicePixelRatioF())
            if colors and body is self.born and not self.shades:      # a homok az új ikon színeiből és homokszínből kever
                self.inks = [QColor(*(round(a * .45 + b * .55) for a, b in
                                      zip(random.choice(colors).getRgb()[:3], SAND.getRgb()[:3]))) for _ in range(8)]
        return box.translated(view.viewport().mapTo(self.owner.page, QPoint(0, 0))), seen, view

    def found(self):
        """Hol készül az új elem: mint a place, de helyben kibontáskor a panel közepe is lehet."""
        found = self.place(self.target, self.born)
        if (found is None or not found[1]) and self.owner.fresh is not None:
            # Helyben kibontásnál nincs mindig új, látható ikon (például meglévő mappánál).
            pane = self.owner._pane(self.owner.fresh[1])
            if pane is not None:
                port = pane.view.viewport()
                side = min(72, port.width(), port.height())
                if side > 0:
                    box = QRect(0, 0, side, side)
                    box.moveCenter(port.mapTo(self.owner.page, port.rect().center()))
                    self.born.fit(document_icon("zip"), box.size(), self.devicePixelRatioF())
                    found = box, False, pane.view
        return found

    enough = property(lambda self: self.lit > .2 or self.shown > .6)     # ennyi már látszott: a végét ez játssza le, nem kell másik
    over = property(lambda self: self.ending and self.rest <= 0)         # a két ikont már a nézetek rajzolják

    def step(self):
        page = self.owner.page
        gone = min(.1, self.clock.restart() / 1000)
        if not page.isVisible() or page.window().isMinimized():
            return
        if self.over:
            self.t, self.fade = self.t + gone * felulet.speed(), self.fade - gone / self.FADE
            if self.fade <= 0 or not self.tube.draw(self.geometry(), self.devicePixelRatioF(), [self]):
                self._gone()
            self.update()
            return
        if self.ending:
            self.t += gone * felulet.speed()
            if not self._drift(gone) or not self._ripen(gone) and not self._hand_over():
                self._gone()
                return
        else:
            found = self.found()
            if found is None:                                # máshol járnak a fájlkezelőben, vagy még nem jelent meg
                self.hide()
                self._fading(None)
                self.fade = 0.0
                return
            if not page.ops.paused:
                self.t += gone * felulet.speed()
            self.dst, self.seen, _view = found
            self._mind()
            start = self.place(self.source, self.left)
            if start is not None or self.held is None:       # ami épp most költözött el, az a helyén fogy el
                self.src, self.whole, view = start or (None, False, None)
                self._fading(view if self.left is not None else None)
            self.shown += (self.part - self.shown) * min(1.0, gone * 4)
        self.fade = min(1.0, self.fade + gone / .8)
        self.lit += gone * self.fade
        zone = QRect()
        for rect in (self.src, self.dst):
            if rect is not None:
                side = max(60, rect.height()) + 14
                zone = zone.united(rect.adjusted(-side, -side, side, side))
        zone &= page.rect()
        if zone != self.geometry():
            self.setGeometry(zone)
        if self.tube.on and not zone.isEmpty() and self.born.pix is not None:
            if not self.tube.draw(zone, self.devicePixelRatioF(), [self]):
                self.timer.setInterval(33)                   # a processzornak elég ennyi kép
        if self.isHidden():
            self.show()
            self.raise_()
            for name in ("bin", "ftree", "drawer", "preview", "drive_picker"):   # ezek a homok fölött vannak
                top = getattr(page, name, None)              # a NAS-oldalon nincs mindegyik
                if top is not None and top.isVisible():
                    top.raise_()
        self.update()

    def _way(self):
        a, b = QPointF(self.src.center()), QPointF(self.dst.center())
        far = max(1.0, math.hypot(b.x() - a.x(), b.y() - a.y()))
        return QPointF(-(b.y() - a.y()) / far, (b.x() - a.x()) / far), max(34.0, min(90.0, self.src.height() * .9))

    def paintEvent(self, _e):
        if self.dst is None or self.born.shape is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.tube.on:
            if self.tube.picture is not None:
                p.drawImage(0, 0, self.tube.picture)
            p.end()
            return
        p.translate(-self.pos())
        if self.seen:
            self.born.paint(p, self.dst, self.shown)
        if self.whole and self.left is not None and self.left.shape is not None:
            self.left.paint(p, self.src, self.shown)
        p.setOpacity(self.fade)
        if self.src is not None and self.tubed:
            self._flow(p)
            p.end()
            return
        if self.src is not None:
            self._veil(p)
        self._pour(p)
        p.end()

    # --- amit a videokártyás cső (homokcso.Cso.image) kérdez
    pix = property(lambda self: self.born.pix)
    keep = property(lambda self: self.left is None)
    land = property(lambda self: self.seen)
    tau = property(lambda self: self.t)
    grown = property(lambda self: self.shown)
    glow = property(lambda self: self.fade)
    bodies = property(lambda self: (self.src is not None and self.whole and self.left is not None and not self.over,
                                    self.seen and not self.over))

    def _flow(self, p):
        """A cső videokártya nélkül: ugyanazok a szemek, a láthatatlan cső falán."""
        from .homokcso import DUNE, Palya
        road, tones, layers = Palya(self.src, self.dst), self.shades or [QColor(c) for c in DUNE], {}
        src, dst, level = self.src, self.dst, self.dst.bottom() - self.dst.height() * min(.97, self.shown)
        for late, life, k, v, lane, phase, _angle, _reach, big, ink in self.grains:
            s = (self.t / life + late) % 1.0
            y = src.y() + (.1 + .8 * v) * src.height() if self.left is None else src.y() + src.height() * min(.94, self.shown + .16 * v)
            at, shade = in_tube(road, QPointF(src.x() + (.1 + .8 * k) * src.width(), y),
                                QPointF(dst.x() + (.12 + .76 * k) * dst.width(), level), s, phase + lane, 4.6 * self.t)
            shine = min(1.0, s / .12, (1 - s) / .06)
            layers.setdefault((ink % len(tones), shade, 2 if shine > .8 else 1 if shine > .4 else 0, big), []).append(at)
        draw_grains(p, layers, tones, max(1.5, min(2.4, dst.height() / 52)))

    def _veil(self, p):
        """Széles, áttetsző szalagok a homok közt, mint a rövid műveleteknél, de megállás nélkül hullámzanak."""
        side, wide = self._way()
        a, b, t = QPointF(self.src.center()), QPointF(self.dst.center()), self.t
        reach = 1.7 * wide + 10
        ends = QRectF(a, b).normalized().adjusted(-reach, -reach, reach, reach)
        soft = QImage(max(1, round(ends.width() * self.ZOOM)), max(1, round(ends.height() * self.ZOOM)),
                      QImage.Format.Format_ARGB32_Premultiplied)
        soft.fill(Qt.GlobalColor.transparent)
        q = QPainter(soft)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.scale(soft.width() / ends.width(), soft.height() / ends.height())
        q.translate(-ends.topLeft())
        road = []                                            # (hely az úton, s, mennyire nyitott ott a fátyol)
        for n in range(self.STEPS + 1):
            s = n / self.STEPS
            road.append((a + (b - a) * s, s, wide * (.25 + .75 * math.sin(math.pi * s) ** .75)))
        rims = []
        for color, lane, broad, phase, turns, twist in self.bands:
            glow = (t * .12 + phase) % 1.0                   # egy fényesebb rész vonul végig a szalagon

            def brush(tone, alpha, glow=glow):
                line = QLinearGradient(a, b)
                for at in (0, .12, .3, .5, .7, .88, 1):
                    near = max(0.0, 1 - 2.2 * min(abs(at - glow), 1 - abs(at - glow)))
                    line.setColorAt(at, QColor(tone.red(), tone.green(), tone.blue(), round(
                        255 * alpha * (.5 + .5 * near) * math.sin(math.pi * max(.03, min(.97, at))))))
                return line
            thick = max(1.3 / self.ZOOM, 5.2 * wide * broad / self.LINES)
            pens = [QPen(brush(tone, .15), thick, cap=Qt.PenCapStyle.FlatCap)
                    for tone in (color.darker(150), color.darker(115), color, color.lighter(125), color, color.darker(115))]
            bend = [(at, open_ * (lane * 1.1 + .34 * math.sin(6.283 * turns * s - 1.5 * t + phase)
                                  + .13 * math.sin(14.45 * s - 2.3 * t + twist)),
                     open_ * 1.5 * broad * math.cos(2.6 * s * turns + twist + .5 * t)) for at, s, open_ in road]
            for n in range(self.LINES):
                f = 2 * n / (self.LINES - 1) - 1
                line = QPolygonF([at + side * (middle + f * fold) for at, middle, fold in bend])
                q.setPen(pens[int(n * 18 / self.LINES) % 6])
                q.drawPolyline(line)
                if n in (0, self.LINES - 1):
                    rims.append((QPen(brush(color.lighter(112), .5), 1.1), line))
        q.end()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawImage(ends, soft)
        for pen, line in rims:
            p.setPen(pen)
            p.drawPolyline(line)

    def _pour(self, p):
        dst, src, t = self.dst, self.src, self.t
        side, wide = self._way() if src is not None else (None, 0.0)
        level = dst.bottom() - dst.height() * min(.97, self.shown)          # idáig ér a kész rész: oda hullik
        layers = {}
        for late, life, k, v, lane, phase, angle, reach, big, ink in self.grains:
            s = (t / life + late) % 1.0
            bx, by = dst.x() + (.12 + .76 * k) * dst.width(), level
            if src is not None:
                e = s * s * (3 - 2 * s)
                x, y = src.x() + (.1 + .8 * k) * src.width(), src.y() + (.1 + .8 * v) * src.height()
                if self.left is not None:                    # a fogyó ikon tetejéről indul
                    y = src.y() + src.height() * min(.94, self.shown + .16 * v)
                away = wide * math.sin(math.pi * s) ** .8 * (lane + .3 * math.sin(6.283 * s * 1.1 - 1.7 * t + phase * .35))
                x, y = x + (bx - x) * e + side.x() * away, y + (by - y) * e + side.y() * away
            else:
                left, turn = (1 - s) ** 1.6, angle + 1.4 * (1 - s)
                size = max(40, dst.height())
                x, y = bx + math.cos(turn) * reach * size * left, by + math.sin(turn) * reach * size * .7 * left
            shine = min(1.0, s / .12, (1 - s) / .06)
            layers.setdefault((ink, 2 if shine > .8 else 1 if shine > .4 else 0, big), []).append(QPointF(x, y))
        size = max(1.5, min(2.4, dst.height() / 52))
        for (ink, power, big), points in layers.items():
            color = self.inks[ink]
            p.setPen(QPen(QColor(color.red(), color.green(), color.blue(), (70, 150, 235)[power]), size * (1.55 if big else 1),
                          cap=Qt.PenCapStyle.RoundCap))
            p.drawPoints(points)

    def _fading(self, view):
        """A forrás nézete a fogyó ikont csak halványan rajzolja; None: megint rendesen."""
        if self.view is not None and self.view is not view:
            self.view.leaving = frozenset()
            self.view.viewport().update()
        if view is not None and self.view is not view:
            view.leaving = frozenset((self.source,))
            view.viewport().update()
        self.view = view

    # --- ha a művelet hamarabb kész, mint az effekt
    def _mind(self):
        """Áthelyezéskor megjegyzi, hol állnak a többiek, és ha a forrás már elköltözött, ott is tartja őket (_keep)."""
        pane = self.owner._pane(os.path.dirname(self.source)) if self.left is not None and self.source else None
        if pane is None or not hasattr(pane.view, "places"):
            return
        if not pane.model.index(self.source).isValid():
            self._keep()
        elif self.t - self.looked > .3 or self.spots is None or self.spots[2] != pane.view.verticalScrollBar().value():
            self.looked, self.spots = self.t, (pane.view, pane.view.places(), pane.view.verticalScrollBar().value())

    def _keep(self):
        """A többi fájl csak akkor csúszik az üres helyre, amikor ott már nincs mit látni."""
        if self.held is None and self.spots is not None and self.spots[0].isVisible() and self.spots[0].held is None:
            self.held = self.spots
            self.held[0].hold(self.held[1])

    def _let_go(self):
        held, self.held, self.spots = self.held, None, None
        if held is not None and held[0].held is held[1]:     # ha közben más rendezte át, ahhoz nem nyúl
            held[0].release()

    def _drift(self, dt) -> bool:
        """Az új elem a sorban máshová is kerülhet: a látvány vége vele úszik. False, ha már nem az a mappa van nyitva."""
        if not self.target:
            return True
        pane = self.owner._pane(os.path.dirname(self.target))
        if pane is None or pane.view is not self.highlight:
            return False
        if self.sorts < 6 and settle(pane, self.target):
            self.sorts += 1
        found = self.place(self.target)
        if found:
            self.glide += (QPointF(found[0].center()) - self.glide) * min(1., dt * 7)
            self.dst = QRect(found[0])
            self.dst.moveCenter(self.glide.toPoint())
        return True

    def _ripen(self, dt) -> bool:
        """A művelet kész, a látvány egyenletesen ér a végére; False, ha letelt az ideje."""
        self.shown += (1 - self.shown) * min(1., dt / max(dt, self.rest))
        self.rest -= dt
        return self.rest > 0

    def _finale(self, tail) -> bool:
        """A művelet elkészült: innentől a látvány vége megy (tail: ennyi ideig tart az utolsó része). False, ha nincs mit mutatni."""
        self.target = self.target.removesuffix(PART)
        pane = self.owner._pane(os.path.dirname(self.target)) if self.target else None
        if self.ending or not self.isVisible() or self.target and pane is None:
            return False
        self.ending, self.glide, self.rest = True, QPointF(self.dst.center()), self.rest - tail
        if self.left is not None:
            self.looked = -1e9                               # a lista az utolsó pillanatban is átrendeződhetett
            self._mind()
            self._keep()
            self.whole = self.whole and self.spots is not None         # listában a következő sor már ott áll a helyén
        if pane is not None:
            self.highlight = pane.view
            self.highlight.leaving = self.highlight.leaving | {self.target}
            self.highlight.viewport().update()
        return True

    def _hand_over(self) -> bool:
        """Az új ikont innentől a nézet rajzolja; True, ha a homok még elhalványul."""
        view, self.highlight = self.highlight, None
        if view is not None:
            view.leaving = view.leaving - {self.target}
            view.viewport().update()
        self._let_go()
        return self.tube.on and self.tube.picture is not None

    def stop(self):
        self._fading(None)
        tail = self.FADE if self.tube.on else 0.             # videokártya nélkül nincs elhalványulás
        if self.rest > tail and self.born.pix is not None and self._finale(tail):
            return
        self.rest = 0.0
        if self.ending or not self.isVisible() or not self._hand_over():
            self._gone()
        self.ending = True

    def _gone(self):
        if self._closed:
            return
        self._closed = True
        self._hand_over()
        self.timer.stop()
        self.tube.close()
        self.hide()
        self.deleteLater()


def settle(pane, path) -> bool:
    """A Qt az átnevezett új elemet a lista végére teszi, és ott hagyja: ilyenkor rögtön a helyére rendezi."""
    tree, model, root = getattr(pane, "tree", None), pane.model, pane.view.rootIndex()
    rows = model.rowCount(root)
    if tree is None or rows < 2 or model.filePath(model.index(rows - 1, 0, root)) != path:
        return False
    column, order = tree.header().sortIndicatorSection(), tree.header().sortIndicatorOrder()
    model.sort(2 if column != 2 else 0, order)               # ugyanarra az oszlopra kérve nem rendez újra
    model.sort(column, order)
    return True


class Reteg(QWidget):
    """Fedőréteg a főablakon a két ikon közt; a kattintás átmegy rajta."""

    def __init__(self, window, items, length, tick):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.items, self.length, self.tick = items, length, tick
        self.tube = items[0].screen() if items else CsoKep(False)
        self.ready = False                                   # az idő csak akkor indul, ha van mit mutatni
        self.fit()
        self.clock = QElapsedTimer()
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self._step)

    def fit(self):
        zone = QRect()
        for item in self.items:
            zone = zone.united(item.zone())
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
        if self.ready and self.timer.isActive():
            self._render()
        self.update()

    def _render(self):
        if not self.width() or not self.height():
            return
        self.tube.draw(self.geometry(), self.devicePixelRatioF(), self.items)

    def hideEvent(self, e):
        self.tube.close()                                    # vége, vagy eltakarták: a következő kép újranyitja
        super().hideEvent(e)

    def go(self):
        self.ready = True
        self._render()                                       # a videokártya megnyitása ne az első mozdulatból menjen el
        self.clock.restart()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(-self.pos())                             # minden hely a főablakban értendő
        for item in self.items if self.ready else ():
            if self.tube.on:
                item.shade(p, item.u)
            else:
                item.paint(p)
        if self.ready and self.tube.on and self.tube.picture is not None:
            p.setCompositionMode(self.tube.MODE)
            p.drawImage(self.pos(), self.tube.picture)
        p.end()


def alone(ctrl) -> bool:
    """Be van-e kapcsolva a porhatás. A fájlműveleteknek más látványa nincs."""
    return hasattr(ctrl, "opt") and ctrl.opt("move_dust", True)


def _own_box(view, rect):
    """A nézet saját képének helye a sorban (a NAS-oldal bélyegképes listája), vagy None."""
    return view.sand_box(rect) if hasattr(view, "sand_box") else None


def _icon(view, index):
    """Amit a nézet ennél a fájlnál ikonként mutat."""
    own = view.sand_icon(index) if hasattr(view, "sand_icon") else None
    return own if own is not None else index.data(Qt.ItemDataRole.DecorationRole)


def _icon_box(view, rect, icon) -> QRect:
    """Az ikon helye a fájl celláján vagy során belül."""
    own = _own_box(view, rect)
    if own is not None:
        return own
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
        self.stream, self.built, self.packing = None, set(), None      # a folyamatos homok, és ami abból már felépült
        self.inside = ()                                     # be- és kicsomagoláskor amikből a homok jön
        self.before = 0.0                                    # ennyi ideig látszottak a művelet korábbi elemei (mp)
        self.fresh, self.pct = None, 0                       # helyben kibontás: (archívum, mappa, a régi elemek); százalék
        self.since = QElapsedTimer()
        self.since.start()
        self.late = QTimer(self, singleShot=True, interval=round(1000 * WAIT) + 20)      # hosszú csomagolás százalék nélkül is
        self.late.setTimerType(Qt.TimerType.PreciseTimer)
        self.late.timeout.connect(self._late)
        self.empty = None                                    # ebben a nézetben nem látszik az épp elköltözött elem
        self.tidy = QTimer(self, singleShot=True, interval=1200)
        self.tidy.timeout.connect(self._forget)
        ops = page.ops
        ops.sig_launch.connect(self.launched)
        ops.sig_stats.connect(self.progress)
        ops.sig_percent.connect(self.percent)
        ops.sig_archive.connect(self.unpacking)
        ops.sig_placed.connect(self.placed)
        ops.sig_done.connect(self.finished)

    def on(self) -> bool:
        return alone(self.page.ctrl) and not felulet.quiet_motion()

    def whirls(self) -> bool:
        return bool(self.inside and self.inside[0]) and whirl_of(dust_style(self.page.ctrl)) is not None

    def _pane(self, folder, but=None):
        for page in self.page.panes():
            if page is not but and page.view.isVisible() and os.path.normpath(page.current()) == folder:
                return page
        return None

    def launched(self, paths, dest, move):
        """A művelet indulásakor, amíg a fájlok még a helyükön vannak."""
        self.finished()
        self._forget()
        self.since.restart()
        if not paths or not self.on():
            return
        there = self._pane(os.path.normpath(dest))           # None: a célmappa nincs nyitva, például a mappa ikonjára ejtették
        here = self._pane(os.path.dirname(os.path.normpath(paths[0])))
        pic = None
        if here is not None:
            pic = TorlesKepe(here.view, paths, sizes=False).picture()
        seen = pic is not None and bool(pic.rects)
        if there is not None or seen:
            self.shot = (there, here if seen else None, pic if seen else None, self._places(there.view) if there is not None else None)

    @staticmethod
    def _places(view):
        return view.places() if hasattr(view, "places") else None

    def progress(self, stats):
        """Hosszabb másolásnál a készülő fájl halványan látszik, és a folyamatosan pergő homokból épül föl."""
        item = stats.get("item")
        if item and stats.get("item_total"):
            self._pour(stats.get("root_folder") or stats.get("src", ""), item,
                       (stats.get("done", 0) - stats["item_start"]) / stats["item_total"], bool(stats.get("move")))
        if self.shot is None or self.shot[0] is None or not item or item in self.grown:
            return
        there = self.shot[0]
        if os.path.dirname(item) == os.path.normpath(there.current()):
            self._grow(there.view, item)

    def _grow(self, view, path):
        self.grown.add(path)
        self.faint = view
        view.growing = frozenset(self.grown - self.built)
        view.viewport().update()

    def _pour(self, source, item, part, move=False):
        """A művelet itt tart (0..1): ha már elég régóta tart, pereg a homok."""
        if self.since.elapsed() < 1000 * WAIT or not self.on():
            return
        if self.stream is None or self.stream.target != item:
            if part >= 1:                                    # az utolsó pillanatban már nem kezd bele
                return
            if self.stream is not None:                      # az előző elem kész
                self.built.add(self.stream.target)
                self.before += self.stream.lit
                self.stream.stop()
                if self.faint is not None:
                    self.faint.growing = frozenset(self.grown - self.built)
                    self.faint.viewport().update()
            kind, whirl = Folyam, whirl_of(dust_style(self.page.ctrl))
            if source and item and whirl is not None:
                if whirl.reaches(self._pane(os.path.dirname(source)), self._pane(os.path.dirname(item))):
                    kind = whirl.MASOLAS
            if source and self.inside and whirl is not None:
                self.stream = whirl.CSOMAGOLAS(self, self.inside, item)
            else:
                self.stream = kind(self, os.path.normpath(source) if source else "", item, move)
        self.stream.part = max(0.0, min(1.0, part))

    def percent(self, value):
        """Be- és kicsomagolás közben csak a százalék jön."""
        self.pct = max(0, value)
        if self.packing is None and self.fresh is not None:
            archive, folder, old = self.fresh
            there = self._pane(folder)
            new = min(self._names(there) - old, default="") if there is not None else ""
            if new:                                          # az első kibontott elem már megjelent
                self.packing = (archive, os.path.join(folder, new))
                if self.stream is not None and not self.stream.target:
                    self.stream.target = self.packing[1]
            elif there is not None and value >= 0:
                self._pour(archive, "", value / 100)
        if self.packing is not None and value >= 0:
            source, item = self.packing
            self._pour(source, item, value / 100)
            there = self._pane(os.path.dirname(item)) if self.stream is not None and item not in self.grown else None
            if there is not None:
                self._grow(there.view, item)

    def _vanish(self, view, paths):
        self._forget()
        self.empty = view
        view.unborn = frozenset(paths)
        view.viewport().update()
        self.tidy.start()

    def _forget(self):
        view, self.empty = self.empty, None
        if view is not None:
            view.unborn = frozenset()
            view.viewport().update()

    def _late(self):
        """Ritkán jön százalék (például egyetlen nagy fájlnál): magától is elkezd peregni."""
        self.percent(self.pct)
        if self.packing is None and self.fresh is not None:
            self.late.start()

    @staticmethod
    def _names(pane) -> set:
        """A panelben most látszó elemek nevei, a lemez olvasása nélkül."""
        model, root = pane.model, pane.view.rootIndex()
        return {model.fileName(model.index(row, 0, root)) for row in range(model.rowCount(root))}

    def _remember_stream(self):
        stream = self.stream
        if stream is None or not stream.enough or stream.isHidden():
            return False
        if not stream.target and stream.lit < stream.LIT:    # helyben kibontás, és nem tudni, mi lesz belőle: kell a zárókép
            return False
        if stream.target:
            self.built.add(stream.target.removesuffix(PART))
        return True

    def unpacking(self, job):
        """Kicsomagoláskor a saját mappa már az elején létrejön: amíg telik, halványan látszik."""
        self._remember_stream()
        self.late.stop()
        self.packing, self.fresh, self.pct, self.inside = None, None, 0, ()
        if job:                                              # amikből a homok jön: a becsomagoltak, illetve az archívum
            self.inside = tuple(map(os.path.normpath, (job[1],) if job[0] else job[3][3] if len(job[3]) > 3 else job[3][:1]))
        if job and job[0] and job[3]:                        # kibontás saját mappába
            self.packing = (job[1], os.path.normpath(job[2]))
        elif job and job[0]:                                 # kibontás helyben: az új elem neve még nem ismert
            self.fresh = (job[1], os.path.normpath(job[2]), set(job[4]))
        elif job and not job[0]:
            self.packing = (self.inside[0] if self.whirls() else job[3][0], os.path.normpath(job[1]) + PART)
        if self.stream is not None:
            self.stream.stop()
            self.stream = None
        self.since.restart()
        if self.packing is not None or self.fresh is not None:
            self.late.start()
        if job and job[0] and job[3] and self.on():
            there = self._pane(os.path.dirname(os.path.normpath(job[2])))
            if there is not None:
                self._grow(there.view, os.path.normpath(job[2]))

    def finished(self, _text=""):
        """Vége (vagy megszakadt): ami még halvány lenne, az rendesen látszik."""
        view, self.faint, self.shot, self.grown = self.faint, None, None, set()
        self.built, self.packing, self.fresh, self.inside, self.before = set(), None, None, (), 0.0
        self.late.stop()
        if self.stream is not None:
            self.stream.stop()
            self.stream = None
        if view is not None and view.growing:
            view.growing = frozenset()
            view.viewport().update()

    def placed(self, pairs, move):
        shot, grown, built = self.shot, self.grown, self.built
        # ami épp csak felvillant (egy-másfél másodperces kicsomagolás), annál a záró effekt nem maradhat el
        stream, fresh = self.stream, self.fresh
        inside = self.inside if self.whirls() else ()
        if stream is not None and (self.inside or any(b == stream.target for _a, b in pairs)):
            stream.part, stream.rest = 1.0, SEEN - self.before - stream.lit          # hibánál nincs placed: ez tényleg elkészült
        shown = self._remember_stream()
        if stream is not None and not shown:                 # alig látszott: a záró effekt az egészet megmutatja
            stream.part = stream.rest = 0.0
        elif shown and stream.rest > 1 and self.page.ctrl.opt("glass_break_sound", True):
            play_sound(stream.rest)
        self.finished()
        middle = not pairs
        if middle:
            if not fresh or shown or not self.on():
                return
            there = self._pane(fresh[1])
            if there is None:
                return
            # A panel közepén a mappa ikonja áll össze, a lista elemeihez nem nyúlunk.
            shot = (there, None, None, None)
        elif shown and not stream.target and fresh:
            return
        if shot is None:                                     # be- vagy kicsomagolás: nincs előzménye
            if not self.on() or any(a for a, _b in pairs):
                return
            there = self._pane(os.path.dirname(pairs[0][1]))
            if there is None:
                return
            if inside and not shown:                         # rövid művelet: a forgószél utólag mutatja meg
                whirl = whirl_of(dust_style(self.page.ctrl))
                self.runs.append(whirl.CSOMAGOLAS(self, inside, os.path.normpath(pairs[0][1]), there))
                return
            shot = (there, None, None, self._places(there.view))
        there, here, pic, before = shot
        if there is None and pairs:
            there = self._pane(os.path.dirname(pairs[0][1]))
            if there is None:
                self._into(here, pic, pairs, move)
                return
            here, pic = None, None                           # közben odaléptek
        folder = os.path.normpath(there.current())
        pairs = [(a, b) for a, b in pairs if os.path.dirname(b) == folder and (pic is None or a in pic.rects)]
        if (not pairs and not middle) or not there.view.isVisible() or here is not None and not here.view.isVisible():
            return
        if built and not middle:                             # ami közben már felépült, az nem száll át még egyszer
            if move and here is not None:                    # a lista még egy pillanatig ismeri az elfogyott ikont
                self._vanish(here.view, {a for a, b in pairs if b in built})
            pairs = [(a, b) for a, b in pairs if b not in built]
            if not pairs:
                return
        if pic is not None:
            pairs.sort(key=lambda pair: (pic.rects[pair[0]].y(), pic.rects[pair[0]].x()))
        self._one(there, here)
        self.runs.append(Atkoltozes(self, there, here, pic, before, pairs[:MAX_TILES], move, grown))

    def _one(self, there, here):
        """Egy nézetben egyszerre egy: az előző rögtön a végére ugrik."""
        for run in list(self.runs):
            if run.there is there or here is not None and here in (run.here, run.there) or run.here is there:
                run.stop()

    def _into(self, here, pic, pairs, move):
        """A célmappa nincs nyitva: ami odakerült, az a mappa ikonjába száll."""
        pairs = [(a, b) for a, b in pairs if a in pic.rects]
        if not pairs or not here.view.isVisible() or os.path.normpath(here.current()) != os.path.dirname(pairs[0][0]):
            return
        pairs.sort(key=lambda pair: (pic.rects[pair[0]].y(), pic.rects[pair[0]].x()))
        self._one(here, here)
        self.runs.append(Atkoltozes(self, here, here, pic, None, pairs[:MAX_TILES], move, set(), os.path.dirname(pairs[0][1])))


class Atkoltozes:
    """Egy művelet effektje: legfeljebb MAX_TILES ikon, a két nézet közt vagy egyetlen nézetben. into: a célmappa, ha nincs nyitva:
    az ikonok abba szállnak, és ott elhalványulnak."""

    def __init__(self, owner, there, here, pic, before, pairs, move, grown, into=""):
        self.owner, self.there, self.here, self.into = owner, there, here, into
        self.view, self.from_view = there.view, here.view if here is not None else None
        self.targets, self.folder = [b for _a, b in pairs], there.current()
        self.source = here.current() if here is not None else ""
        window, rnd, one = self.view.window(), random.Random(), len(pairs) == 1
        ratio, port = window.devicePixelRatioF(), self.view.viewport()
        shades, whirl = chosen(owner.page.ctrl), whirl_of(dust_style(owner.page.ctrl))
        kind = whirl.SZALLO if whirl is not None else CsoSzallo if tubed(owner.page.ctrl) else Szallo
        self.icons, self.items, self.starts = [], [], []
        self.scroll = self.from_view.verticalScrollBar().value() if here is not None else 0
        for n, (a, b) in enumerate(pairs or [("", self.folder)]):
            if pic is not None:
                icon, src = pic.icons[a], pic.rects[a].translated(self.from_view.viewport().mapTo(window, QPoint(0, 0)))
                size = src.size()
            else:
                icon, src = folder_icon() if os.path.isdir(b) else document_icon(os.path.splitext(b)[1][1:]), None
                side = max(48, self.view.iconSize().width())
                size = QSize(side, side)
            guess = QRect(QPoint(), size)
            guess.moveCenter(port.mapTo(window, port.rect().center()))
            pix = kind.picture(self.from_view or self.view, icon, guess, ratio)
            item = kind(pix, src, guess, rnd, n * STAGGER, not one, keep=not move, shades=shades)
            item.ghost, item.fade, item.main = b in grown, bool(into), not into or n == 0
            item.thin, item.area, item.many = 1.0 if one else .7, window.rect(), len(pairs)
            self.icons.append(icon)
            self.items.append(item)
            self.starts.append(src)
        self.sorted = False                                  # megnéztük-e, hogy a helyére rendeződött-e
        self.fixed = False                                   # a panel közepén áll össze, mert a fájl nem látszik
        self.length = max(SEEN, kind.PACE * (BORN if pic is None else LONG if one else SHORT))
        self.view.unborn = frozenset(self.targets)
        self.lent = frozenset(a for a, _b in pairs) if kind.BORROWS and not move and pic is not None else frozenset()
        if self.lent:
            self.from_view.bare |= self.lent
        self.free = kind.FREE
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
        if not pairs:
            self._middle()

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
        if self.into:
            return self._nest(), True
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

    def _nest(self) -> QRect:
        """A célmappa ikonja, ha valamelyik panelben látszik, különben a panel közepe."""
        pane = self.owner._pane(os.path.dirname(self.into))
        index = pane.model.index(self.into) if pane is not None else None
        if index is not None and index.isValid():
            view, port = pane.view, pane.view.viewport()
            rect = view.visualRect(index)
            box = _icon_box(view, rect, _icon(view, index)) if not rect.isEmpty() else QRect()
            if port.rect().contains(box.center()) and not box.isEmpty():
                return box.translated(port.mapTo(view.window(), QPoint(0, 0)))
        port, box = self.view.viewport(), QRect(self.items[0].src)
        box.moveCenter(port.mapTo(self.view.window(), port.rect().center()))
        return box

    def _sort_again(self):
        """Ha mi kérdeztük meg előbb az új fájlt, és nem a mappa figyelője vette észre, a Qt a lista végére teszi, és
        ott is hagyja. Ugyanarra az oszlopra kérve nem rendez újra, ezért előbb egy másikra kell."""
        model, tree = self.there.model, getattr(self.there, "tree", None)
        rows = model.rowCount(self.view.rootIndex())
        if tree is None or rows < 2 or model.filePath(model.index(rows - 1, 0, self.view.rootIndex())) not in self.targets:
            return
        header = tree.header()
        column, order = header.sortIndicatorSection(), header.sortIndicatorOrder()
        model.sort(2 if column != 2 else 0, order)
        model.sort(column, order)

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
        if not waiting and not self.sorted and self.since.elapsed() > 500 * SETTLE:
            self.sorted = True
            self._sort_again()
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
        if self.held and all(item.u > self.free for item in self.items):
            self.held = False
            _release(self.from_view)
        ready = {path for item, path in zip(self.items, self.targets) if item.u > LAND[1] + .02}
        if ready & self.view.unborn:                         # ami összeállt, azt a nézet rajzolja tovább, felirattal
            self.view.unborn -= ready
            self.view.viewport().update()
        if self.lent and len(ready) == len(self.items):
            self._give_back()
        self.layer.fit()

    def _give_back(self):
        """A visszaépült eredetiket megint a nézet rajzolja."""
        lent, self.lent = self.lent, frozenset()
        if lent:
            self.from_view.bare -= lent
            self.from_view.viewport().update()

    def stop(self):
        if self not in self.owner.runs:
            return
        self.owner.runs.remove(self)
        self._give_back()
        self.layer.timer.stop()
        self.layer.hide()
        self.layer.deleteLater()
        for view in filter(None, (self.from_view, self.view)):
            _release(view)
        self.view.unborn = frozenset()
        self.view.viewport().update()


class Proba(Reteg):
    """Kipróbálás a Beállításokból egy mintaképen, fájlhoz nem nyúl. how: "copy", "move" vagy "pack";
    shades: a kipróbált szín árnyalatai; tube: csőben vagy széllel (vagy maga a Szallo-osztály)."""
    finished = pyqtSignal()

    def __init__(self, window, center, how, shades=(), tube=True):
        size = max(64, min(150, window.width() // 6, window.height() // 4))
        away = min(2 * size, max(size, window.width() // 2 - size))
        dst = QRect(0, 0, size, size)
        dst.moveCenter(center if how == "pack" else center + QPoint(away, 0))
        src = None if how == "pack" else dst.translated(-2 * away, 0)
        pix = Kep.from_icon(document_icon("zip" if how == "pack" else "mp4"), dst, window.devicePixelRatioF()).pix
        kind = tube if isinstance(tube, type) else CsoSzallo if tube else Szallo
        item = kind(pix, src, dst, random.Random(), keep=how == "copy", shades=shades)
        item.area = window.rect()
        super().__init__(window, [item], kind.PACE * (BORN if how == "pack" else LONG), self._at)
        self._over = False

    @classmethod
    def play(cls, window, center, how, sound=True, shades=(), tube=True):
        layer = cls(window, center, how, shades, tube)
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
