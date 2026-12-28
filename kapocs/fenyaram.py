"""A fényből szőtt utak közös alapja: Kék-arany fénysodrás (sodras.py), Spirális auróra (aurora.py), Hullámrácsos fényfüggöny (hullamracs.py).

A fájl ikonja a cél felőli szélétől fogy, és minden darabkája ugyanoda ér a túloldalon, ahonnan elindult: az új ikon ezért a túlsó szélétől
épül. Mindkettő a valódi haladást mutatja (Rend: mikor kerül sor az ikon egyes pontjaira), köztük folyamatosan megy a fény. Másoláskor és
csomagoláskor az eredeti ép marad, csak végigfut rajta a fény; törléskor az út fölfelé ívelve elhalványul.

Itt van az út (Ut), az ikonok fogyása és épülése, a jelenetek közös része (Jelenet), a videokártyás rajzoló (AramGep, a Parázs gépének
eszközeivel) és a műveletek (Aram, Csomagolo, AramSzallo, AramTorles); az egyes modulok azt adják hozzá, ami az úton megy. Ahol nincs
használható videokártya, ott a Forgószél (forgoszel.py) megy helyettük."""
import array
import itertools
import math
import random
from collections import deque
from types import SimpleNamespace

from PyQt6.QtCore import QPointF, QRectF, QSize
from PyQt6.QtGui import QColor, QRegion, QVector2D, QVector3D, QVector4D

from . import fenycsovek, parazs, porszallas, villam
from .parazs import FULL, ICON, NOISE
from .villam import ease

TRIP = 1.45                                    # legfeljebb ennyi idő alatt ér át a fény (mp); ennyivel később épül az új elem
SETTLE = .8                                    # ennyi idő alatt csillapodik le a kész új elem fénye
RUSH, LATEST = .7, .5                          # a kép ennyi idő alatt futhat be a semmitől a készig; a művelet vége után legkésőbb ekkorra
GIVE = TRIP + 1.05                             # ekkor már a nézet rajzolja a kész ikont
END = GIVE + .45                               # a művelet vége után ennyi ideig tart még a látvány
CLEAR = 1.0                                    # ekkorra tűnik el minden az elvitt fájl helyéről
BRIEF, BURN = 4.2, 3.9                         # rövid műveletnél, illetve törlésnél ennyi idő alatt fogy el egy ikon
FIRST = .3                                     # ekkor indul az első szál
SPAN = 3.9                                     # a perem fényének szélessége ekkora időhöz tartozik (egy ikon elfogyása a bemutatón)
SIDE = 64                                      # a Rend táblája
POINTS, WIDTH = 1200, 16                       # ennyi fénypont élhet egyszerre egy fájl körül, és ennyi szám ír le egyet
BATCH = 32                                     # egyszerre rajzolt szálak
PERIOD = 200 * math.pi                         # ennyi idő után kezdődik elölről a videokártya órája; a hullámzás ebben egész számú

# Az út: s a kilépéstől mért távolság (negatív: még a forrás ikonjában; L fölött: már a célban), oldalra az y.
WAY = NOISE + """uniform vec2 screen, origin, head, along, cross, inside;      // inside: ennyire látszik a fény a forrás és a cél fölött
uniform float dpr, now, L, W, W2, H, H2, D, rise, kind, g, big, much, fine, period;             // kind 0: két fájl közt; 1: nincs cél; 2: nincs forrás
uniform vec3 tints[8];
float sm(float x) { x = clamp(x, 0., 1.); return x * x * (3. - 2. * x); }
float part(float s) { return clamp(s / L, 0., 1.); }
float hold(float u, float a, float b) { return (kind > 1.5 ? 1. : sm(u / a)) * (kind > .5 && kind < 1.5 ? 1. : sm((1. - u) / b)); }
float drop(float u) { return D * sm(u) + (kind > 1.5 ? rise * pow(1. - u, 1.5) : kind > .5 ? rise * pow(max(u, 1e-5), 1.5) : 0.); }
float tall(float u) { return mix(H, H2, sm(u)); }
float seen(float s) {                                        // a szabad végén elhalványul; az ikonok fölött halványabb lehet
    float k = kind > 1.5 ? clamp(s / (L * .5), 0., 1.) : kind > .5 ? clamp((L - s) / (L * .5), 0., 1.) : 1.;
    return k * (s < 0. ? mix(inside.x, 1., sm(1. + s / (18. * g))) : s > L ? mix(1., inside.y, sm((s - L) / (18. * g))) : 1.);
}
float ride(float q) { return q - .09 * sin(6.28318 * q); }   // puhán indul és érkezik
vec4 place(vec2 p) { return vec4((head + along * p.x + cross * p.y - origin) * dpr / screen * 2. - 1., 0., 1.); }
vec3 pal(float x) {
    float at = clamp(x, 0., 1.) * 7.;
    int i = int(min(at, 6.99));
    return mix(tints[i], tints[i + 1], at - float(i));
}
"""
LINE = """#version 120
varying vec3 v;                                              // hol a vonal szélességében, a fél vastagsága (képpont)
varying vec4 color;
void main() { float x = v.x / v.y; gl_FragColor = vec4(color.rgb * color.a * exp(-x * x * 2.2), 0.); }
"""
# A vonal csúcsa: at a helye, way az iránya, half a fél vastagsága (egység), side: melyik széle.
EDGE = """varying vec3 v;
varying vec4 color;
void line(vec2 at, vec2 way, float half_, float side) {
    float r = max(half_ * dpr, .55), wide = r * 1.45 + .6;
    way = normalize(way + vec2(1e-5, 0.));
    v = vec3(side * wide, r, 0.);
    color.a *= min(1., half_ * dpr / r);
    gl_Position = place(at + vec2(-way.y, way.x) * side * wide / dpr);
}
"""
DOT = """#version 120
varying vec4 color;
void main() {
    vec2 q = (gl_PointCoord - .5) * 6.;
    float d = dot(q, q);
    gl_FragColor = vec4((mix(color.rgb, vec3(1.), .4) * exp(-d * 2.2) * 2.2 + color.rgb * exp(-d * .7) * .7 * smoothstep(9., 6., d)) * color.a, 0.);
}
"""
# Egy pont: a = születés, élet, honnan, sor; a többit a modulok osztják be. A born() megmondja, él-e, és mióta.
POINT = """attribute vec4 a, b, c, d;
varying vec4 color;
bool born(out float age) {
    age = now - a.x;
    if (age < 0.) age += period;
    color = vec4(0.);
    gl_PointSize = 1.;
    gl_Position = vec4(2., 2., 2., 1.);
    return a.y > 0. && age < a.y;
}
void dot_(vec2 at, float size) { gl_Position = place(at); gl_PointSize = max(2.5, 6. * size * fine * dpr); }
float haul(float q) { return mix(-W + a.z * W, L + a.z * W2, ride(q)); }                         // a fájl egy darabkájának útja
"""
# Az ikon fogyása és épülése. mode 0: elfogy; 1: felépül; 2: ép marad, csak végigfut rajta a fény. age: mióta járt ott a perem.
TAKE = """varying vec2 uv;
uniform sampler2D pic, order;
uniform vec4 box;
uniform vec2 start, along, cross, cells;                     // start: a látható rész sarka, ahonnan az út indul; cells: ennyi négyzetből áll (0: folytonos)
uniform float mode, level, heat, rim, veil, wide, high, unit, now;
uniform vec3 near1, near2;
void take(out vec4 c, out float age, out vec2 p) {
    c = texture2D(pic, uv);
    vec2 d = box.xy + uv * box.zw - start;
    p = vec2(dot(d, along) / wide, dot(d, cross) / high);
    vec2 at = cells.x > .5 ? (floor(clamp(p, 0., .9999) * cells) + .5) / 64. : clamp(p, .008, .992);
    age = (level * 1.04 - .02 - texture2D(order, at).x) * 3.9;
}
"""
BODY = NOISE + TAKE + """
void main() {
    vec4 c;
    float age;
    vec2 p;
    take(c, age, p);
    float a = c.a;
    vec3 rgb = c.rgb, glow = pow(max(near1, vec3(1e-4)), vec3(1. / 2.2));
    if (a < .004) discard;
    if (mode < .5) {
        a *= smoothstep(.02, -.02, age);
        rgb = mix(rgb, rgb * .62 + glow * .3, exp(min(age, 0.) / .16));
    } else if (mode < 1.5) {
        a *= smoothstep(-.02, .02, age);
        rgb = mix(rgb, glow * .30 + rgb * .45, .85 * exp(-max(age, 0.) / .55) * heat);
    }
    a *= veil;
    gl_FragColor = vec4(rgb * a, a);
}
"""
LIGHT = NOISE + TAKE + """
float solid(vec2 at) { return smoothstep(.35, .80, texture2D(pic, at).a) * step(0., at.x) * step(at.x, 1.) * step(0., at.y) * step(at.y, 1.); }
void main() {
    vec4 c;
    float age;
    vec2 p, w = max(1.4, 1.9 * unit) / box.zw;
    take(c, age, p);
    float full = solid(uv), inner = min(min(solid(uv + vec2(w.x, 0.)), solid(uv - vec2(w.x, 0.))), min(solid(uv + vec2(0., w.y)), solid(uv - vec2(0., w.y))));
    inner = min(inner, min(min(solid(uv + w * .7), solid(uv - w * .7)), min(solid(uv + w * vec2(.7, -.7)), solid(uv + w * vec2(-.7, .7)))));
    float edge = exp(-abs(age) / .035), before = exp(min(age, 0.) / .16) * step(age, 0.), after = max(age, 0.);
    vec3 e, pale = mix(near1, vec3(1.), .37);
    if (mode < .5) e = pale * 2.3 * edge + near1 * .75 * before;
    else if (mode < 1.5) e = pale * 2.5 * edge + mix(near1, near2, smoothstep(0., .6, age)) * 1.1 * exp(-after / .34) * step(0., age);
    else e = pale * 1.4 * edge + near1 * (.40 * before + .30 * exp(-after / .5) * step(0., age));
    e *= full * heat;
    e += near2 * full * (1. - inner) * 1.1 * rim * (.7 + .5 * vn(p * 5. + vec2(-now * 1.5, 0.)));
    gl_FragColor = vec4(e * veil, 0.);
}
"""


# ---------------------------------------------------------------- a színek
def light(color) -> tuple:
    """Egy képernyőszín fényként, teljes erővel; a fekete fehér lesz."""
    return fenycsovek._light(QColor(color))


def turned(color, turn, pale=0.) -> tuple:
    """Ugyanez a fény a színkörön turn fokkal odébb és halványabban; a szürkének nincs merre fordulnia."""
    one = QColor(color)
    if one.hsvHue() >= 0:
        one = QColor.fromHsv(int(one.hsvHue() + turn) % 360, one.hsvSaturation(), max(1, one.value()))
    return tuple(q + (1. - q) * pale for q in light(one))


def mixed(a, b, k) -> tuple:
    return tuple(p + (q - p) * k for p, q in zip(a, b))


def eight(shades, base, spread) -> list:
    """A nyolc árnyalat, amelyből a videokártya kever: választás nélkül a base, egy színből a spread (szín → nyolc), sokszínűnél maguk a színek."""
    if not shades:
        return list(base)
    if len(shades) > 3:
        lights = [light(one) for one in shades]
        return [lights[n * len(lights) // 8] for n in range(8)]
    return list(spread(QColor(shades[0])))


# ---------------------------------------------------------------- az út
class Ut(fenycsovek.Ut):
    """Ugyanaz az egyenes két ikon között, mint a Fénycsöveké; reach: ennyire tér ki oldalra (a 140 képpontos ikon arányaival)."""
    reach = 175

    def __init__(self, src, dst, room=None):
        super().__init__(src, dst, room)
        far = self.L / (1007 * self.g)
        self.trip = TRIP * max(.5, min(1., math.sqrt(far))) if self.kind == 0 else TRIP
        self.big = 140 * self.g

    def region(self, _girth=1.):
        g, (x, y), more = self.g, self.along, self.reach * self.g * max(.45, self.much)
        a, b = -self.W - 46 * g, self.L + self.W2 + 46 * g
        half = max(self.H, self.H2) / 2 + 24 * g
        low, high = min(0., self.D, self.rise) - max(half, more), max(0., self.D, self.rise) + max(half, more)
        one = QPointF(self.head.x() + x * a + self.cross[0] * low, self.head.y() + y * a + self.cross[1] * low)
        two = QPointF(self.head.x() + x * b + self.cross[0] * high, self.head.y() + y * b + self.cross[1] * high)
        return QRegion(QRectF(one, two).normalized().toAlignedRect())


def go(age) -> float:
    """0..1 út: puhán indul és érkezik."""
    a = max(0., min(1., age))
    return a - .09 * math.sin(2 * math.pi * a)


_KEYS = itertools.count(1)


class Rend:
    """Mikor kerül sor az ikon egyes pontjaira (0..1); x az út mentén, y keresztben. rows: soronként (0..1) mikor indul a fogyás, lag: ennyi
    az első és az utolsó sor indulása között. cells: (oszlop, sor) négyzetek, ilyenkor values adja mindegyik idejét."""

    def __init__(self, rows=None, lag=.24, cells=None, values=None):
        self.key, self.rows, self.lag, self.cells = ("rend", next(_KEYS)), rows, lag, cells
        table = array.array("f", (1.,) * (SIDE * SIDE))
        if cells is None:
            for j in range(SIDE):
                base = lag * rows[j]
                for i in range(SIDE):
                    table[j * SIDE + i] = base + (1 - lag) * (1 - (i + .5) / SIDE)
        else:
            for (i, j), value in values.items():
                table[j * SIDE + i] = value
        self.table = table

    def row(self, y) -> float:
        at = max(0., min(SIDE - 1.001, y * SIDE - .5))
        n = int(at)
        return self.rows[n] + (self.rows[n + 1] - self.rows[n]) * (at - n)

    def front(self, level, row) -> float:
        """Meddig ér még ez a sor: 1 ép, 0 elfogyott."""
        return 1 - max(0., min(1., (level - self.lag * row) / (1 - self.lag)))


def waves(rnd, *parts) -> list:
    """SIDE darab 0..1 közötti érték sima zajból; parts: (erő, hány érték széles egy hullám)."""
    out = [0.] * SIDE
    for power, step in parts:
        knots = [rnd.random() for _ in range(int(SIDE / step) + 3)]
        for n in range(SIDE):
            i = int(n / step)
            f = ease(n / step - i)
            out[n] += power * (knots[i] + (knots[i + 1] - knots[i]) * f)
    low, high = min(out), max(out)
    return [(q - low) / max(1e-6, high - low) for q in out]


def colors(pix, box, road, nx, ny) -> dict:
    """Az ikon látható részének színei nx × ny rácson, fényként: {(oszlop, sor): szín}; ahol átlátszó, ott nincs."""
    image, out = pix.toImage(), {}
    corner, wide, high = road.corner(villam.solid(box, pix))
    kx, ky = image.width() / max(1., box.width()), image.height() / max(1., box.height())
    for i in range(nx):
        for j in range(ny):
            p, q = (i + .5) / nx * wide, (j + .5) / ny * high
            x = (corner.x() + road.along[0] * p + road.cross[0] * q - box.x()) * kx
            y = (corner.y() + road.along[1] * p + road.cross[1] * q - box.y()) * ky
            if 0 <= x < image.width() and 0 <= y < image.height():
                color = image.pixelColor(int(x), int(y))
                if color.alpha() > 110:
                    out[i, j] = color.redF() ** 2.2, color.greenF() ** 2.2, color.blueF() ** 2.2
    return out


# ---------------------------------------------------------------- a jelenet
class Szal:
    """Egy fényszál: melyik sorból jön (row 0..1: mikor kerül rá a sor), mikor indul, mikor fogyott el mögötte a sora."""

    def __init__(self, at, row, start, looks=()):
        self.at, self.row, self.start, self.out, self.looks = at, row, start, None, looks


class Jelenet:
    """Egy forrás, a belőle induló fény és az új elem. keep: a forrás ép marad; main: ő rajzolja az épülő elemet (sok forrásnál csak az első);
    many: hány ilyen fut egyszerre, több mellett ritkább a fény; room: ezen belül marad, ha nincs forrás vagy cél. A step minden
    képkockánál egyszer hívandó, az eredményéből az AramGep rajzol; a paint azért van, mert a közös rétegek (villam.py) hívják.

    A modulok ezeket adják meg: palette(shades), prepare(f): az első képkockán, spawn(f, dt): az ekkor születő pontok, layers(f): mit rajzoljon."""
    ROAD = Ut
    BASE = ((1., 1., 1.),) * 8                               # a nyolc alap árnyalat
    NEAR = (0, 1, 7, 6)                                      # a forrás és a cél peremének színe a nyolc közül

    def __init__(self, seed, keep, main=True, many=1, shades=(), room=None):
        self.rnd, self.keep, self.main, self.room, self.many = random.Random(seed), keep, main, room, max(1, many)
        self.much, self.tints = 1. / self.many ** .7, self.palette(shades)
        self.level, self.full, self.past = 0., None, deque(maxlen=1200)
        self.rend, self.points, self.slot = None, array.array("f", (0.,) * WIDTH) * POINTS, 0
        self.rest, self.last, self.t, self.now, self.skin = {}, 0., 0., None, {}

    def palette(self, shades) -> list:
        return eight(shades, self.BASE, lambda color: [light(color)] * 8)

    def _due(self, name, rate, dt) -> range:
        """Ennyi új jut erre a képkockára, ha másodpercenként rate kell."""
        n = self.rest.get(name, 0.) + rate * dt * self.much
        self.rest[name] = n - int(n)
        return range(int(n))

    def throw(self, t, life, *values, table=None):
        """Egy új pont a tábla következő helyére."""
        at, self.slot = WIDTH * self.slot, (self.slot + 1) % POINTS
        row = (t % PERIOD, life, *values)
        self.points[at:at + WIDTH] = array.array("f", row + (0.,) * (WIDTH - len(row)))

    def _advance(self, t, dt, shown, since, trip):
        """A kép a valódi haladást követi, de nem ugrik: a hirtelen megugró művelet is végigfut az ikonon."""
        want, rate = max(self.level, 1. if since >= 0 else shown), 1 / RUSH
        if since >= 0:
            rate = max(rate, (1 - self.level) / max(.02, LATEST - since))
        self.level = min(want, self.level + rate * dt)
        if self.level >= 1 and self.full is None:
            self.full = t
        self.past.append((t, self.level))
        late, before = t - trip, (0., 0.)
        while len(self.past) > 2 and self.past[1][0] <= late:
            self.past.popleft()
        for one in self.past:
            if one[0] > late:
                k = (late - before[0]) / max(1e-6, one[0] - before[0])
                return before[1] + (one[1] - before[1]) * max(0., min(1., k)) if late > 0 else 0.
            before = one
        return before[1]

    def step(self, t, src, dst, shown, since=-1., flow=True, left=True, right=True, veil=1.):
        """t: az eltelt idő; src, dst: (hely, kép) vagy None; shown: ennyi van kész (0..1); since: ennyi ideje kész (-1: még nem);
        flow: megy-e; left, right: látszik-e a két ikon; veil: ennyire látszik a végén a kész ikon."""
        dt, self.last, self.t = max(0., min(.1, t - self.last)), t, t
        here, there = (villam.solid(*one) if one is not None else None for one in (src, dst))
        road = self.ROAD(here, there, self.room)
        coming = self._advance(t, dt, max(0., min(1., shown)), since, road.trip)
        f = self.now = SimpleNamespace(
            t=t, dt=dt, road=road, shown=shown, since=since, level=self.level, coming=coming, icons=[], first=self.rend is None, src=src, dst=dst,
            thick=max(.6, min(1.25, math.sqrt(road.g))), dense=self.much * max(.45, min(1.15, math.sqrt(road.g) * 1.08)),
            alive=flow and since < LATEST and self.full is None and t >= FIRST, open=flow and (self.full is None or t < self.full + .6 * road.trip) and t >= FIRST)
        if self.rend is None:
            self.prepare(f)
        if dt > 0:
            self.spawn(f, dt)
        done = t - self.full if self.full is not None else -9.
        near = [QVector3D(*self.tints[n]) for n in self.NEAR]
        if src is not None and left:
            heat = ease((t - .1) / .5) * (1 - ease(done / .7))
            f.icons.append(SimpleNamespace(pix=src[1], box=QRectF(src[0]), seen=here, unit=road.unit, mode=2 if self.keep else 0, level=self.level, heat=heat, near=near[:2],
                                           rim=ease((t - .05) / .6) * (1 - ease((done + .3) / .7)) * (.7 if self.keep else 1.), veil=veil if self.keep else 1. - ease((done - .2) / .3), rend=self.rend))
        if dst is not None and right and self.main:
            calm = 1 - ease((done - road.trip) / SETTLE)
            f.icons.append(SimpleNamespace(pix=dst[1], box=QRectF(dst[0]), seen=there, unit=max(.2, road.H2 / 140), mode=1, level=coming, heat=calm, near=near[2:],
                                           rim=ease((t - .5) / .7) * calm, veil=veil, rend=self.rend))
        box, goal = ((src or dst)[0], (dst or src)[0])
        return SimpleNamespace(road=road, girth=1., src=QRectF(box).toAlignedRect(), dst=QRectF(goal).toAlignedRect(), icons=f.icons, layers=self.layers(f), tints=self.tints,
                               now=t % PERIOD, dt=dt, trip=road.trip, done=0., fine=f.thick,
                               inside=(.32 if self.keep else 1., 1. if self.main else .25))

    # --- amit a modulok közösen használnak
    def window(self, f, one):
        """Honnan meddig ég a szál (s): a forrás fogyó peremétől a cél épülő pereméig; a végén a cél beszívja. None: nem látszik."""
        road, age = f.road, f.t - one.start
        if age <= 0:
            return None
        if one.out is None and f.level >= 1 - self.rend.lag * (1 - one.row):
            one.out = f.t
        hi = min(go(age / road.trip) * (road.L + road.W2), road.L + road.W2 * self.rend.front(f.coming, one.row))
        if one.out is None:
            lo = -road.W * (1 - self.rend.front(f.level, one.row))
        else:
            lo = -road.W + (road.L + road.W) * 1.04 * go((f.t - one.out) / road.trip)
        return (lo, hi, float(age < road.trip)) if hi > lo else None

    def crumb(self, f, tries=4):
        """Egy darabka az ikon fogyó pereméről: (hol az út mentén 0..1, melyik sorból 0..1, a színe), vagy None."""
        for _ in range(tries):
            y = self.rnd.random()
            x = self.rend.front(f.level, self.rend.row(y))
            if x <= 0 and f.road.kind != 2:
                continue
            x = self.rnd.random() if f.road.kind == 2 else x
            color = self.color(f, x, y)
            if color is not None:
                return x, y, color
        return None

    def color(self, f, x, y):
        """Az ikon színe ezen a helyen, vagy None, ha ott átlátszó."""
        box, pix = f.src or f.dst
        key = pix.cacheKey()
        if key not in self.skin:
            self.skin = {key: colors(pix, QRectF(box), f.road, 20, 20)}
        return self.skin[key].get((min(19, int(x * 20)), min(19, int(y * 20))))

    def prepare(self, f):
        self.rend = Rend(waves(self.rnd, (1., 11.)))

    def spawn(self, f, dt):
        pass

    def layers(self, f) -> list:
        return []

    def paint(self, _p):
        """Az ikonokat is a videokártya rajzolja, ide nem marad semmi."""


# ---------------------------------------------------------------- a videokártya
def strips(count, joints) -> array.array:
    """count szalag, mindegyik joints szakaszból: (hányadik, hol a hosszában 0..1, melyik széle). Egyetlen háromszögsorként rajzolható."""
    out = []
    for i in range(count):
        line = [(i, n / joints, side, 0) for n in range(joints + 1) for side in (-1, 1)]
        out += [line[0], *line, line[-1]]                    # a szélső csúcs ismétlése láthatatlanul köti össze a szalagokat
    return array.array("f", [q for one in out for q in one])


def strip_size(count, joints) -> int:
    return count * (2 * joints + 4)


def layer(program, buffer=None, count=0, values=None, lists=None, data=None, points=False):
    """Amit a rajzoló egy lépésben fölrak: egy kész szalag (buffer, ennyi csúcsa, a saját paramétereivel), vagy egy tábla pontjai (data)."""
    return SimpleNamespace(program=program, buffer=buffer, count=count, values=values or {}, lists=lists or {}, data=data, points=points)


class AramGep(parazs.ParazsGep):
    """image(zone, items): a zone (főablakbeli hely) képe. Egy elem (Jelenet.step): icons (az ikonok), layers (a fény rétegei), road (Ut),
    now, tints, inside, fine. A fény mind összeadódik, ezért a sorrendje nem számít."""
    PARTS = ()                                               # a modul programjai: (név, (csúcsok, képpontok))

    def _load(self):
        self._compile((("body", (ICON, BODY)), ("light", (ICON, LIGHT)), *self.PARTS,
                       ("down", (FULL, parazs.DOWN)), ("up", (FULL, parazs.UP)), ("last", (FULL, parazs.LAST))))
        self._buffer("square", array.array("f", (0, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0)), 4)
        for name, data in self.meshes().items():
            self._buffer(name, data, 4)
        self.tables, self.light, self.chain, self.fires, self.was = {}, None, [], [None, None], None
        self._sheet(QSize(8, 8))                             # ha a kártya nem tud ilyen képre rajzolni, itt derüljön ki

    def meshes(self) -> dict:
        return {}

    def _tidy(self, items):
        icons = [icon for item in items for icon in item.icons]
        for held, wanted in ((self.pictures, {icon.pix.cacheKey() for icon in icons}), (self.tables, {icon.rend.key for icon in icons})):
            for key in [one for one in held if one not in wanted]:
                texture = held.pop(key)
                self.textures.remove(texture)
                texture.destroy()

    def _lay(self, one, item, values):
        """Egy réteg fénye."""
        values = {**values, **one.values}
        if one.data is not None:
            self._points(one.program, one.data, WIDTH, values, item.tints)
            return
        program = self._start(one.program, None, values, item.tints)
        for key, value in one.lists.items():
            self._many(program, key, value)
        held, width, _count = self.buffers[one.buffer]
        held.bind()
        program.enableAttributeArray(0)
        program.setAttributeBuffer(0, 0x1406, 0, 4, 4 * width)
        self.gl.glDrawArrays(0 if one.points else 5, 0, one.count)
        program.disableAttributeArray(0)
        held.release()

    def image(self, zone, items):
        if self.context is None or not self.context.makeCurrent(self.surface):
            raise RuntimeError("az OpenGL már nem használható")
        gl, dpr = self.gl, float(self.dpr)
        try:
            for one in (0x0B71, 0x0BE2):                     # mélység, keverés
                gl.glDisable(one)
            for one in (0x8642, 0x8861):                     # a pontok mérete és kerek alakja
                gl.glEnable(one)
            gl.glClearColor(0, 0, 0, 0)
            self._sizes(zone)
            self._tidy(items)
            screen, origin = QVector2D(self.size.width(), self.size.height()), QVector2D(zone.x(), zone.y())
            looks = []
            for item in items:
                for icon in item.icons:
                    corner, wide, high = item.road.corner(icon.seen)
                    looks.append({
                        "pic": self._picture(icon.pix).textureId(), "order": self._table(icon.rend.key, icon.rend.table, SIDE).textureId(), "screen": screen, "now": item.now,
                        "along": QVector2D(*item.road.along), "cross": QVector2D(*item.road.cross), "cells": QVector2D(*(icon.rend.cells or (0, 0))),
                        "box": QVector4D((icon.box.x() - zone.x()) * dpr, (icon.box.y() - zone.y()) * dpr, icon.box.width() * dpr, icon.box.height() * dpr),
                        "start": QVector2D((corner.x() - zone.x()) * dpr, (corner.y() - zone.y()) * dpr), "wide": max(1., wide * dpr), "high": max(1., high * dpr),
                        "mode": float(icon.mode), "level": float(icon.level), "heat": float(icon.heat), "rim": float(icon.rim), "veil": float(icon.veil),
                        "unit": icon.unit * dpr, "near1": icon.near[0], "near2": icon.near[1]})
            self.light.bind()
            gl.glViewport(0, 0, self.size.width(), self.size.height())
            gl.glClear(0x4000)
            gl.glEnable(0x0BE2)
            gl.glBlendFunc(1, 1)
            for item in items:
                road = item.road
                values = {"screen": screen, "origin": origin, "head": QVector2D(road.head), "along": QVector2D(*road.along), "cross": QVector2D(*road.cross), "dpr": dpr,
                          "now": item.now, "period": PERIOD, "inside": QVector2D(*item.inside), "fine": float(item.fine),
                          **{key: float(getattr(road, key)) for key in ("L", "W", "W2", "H", "H2", "D", "rise", "kind", "g", "big", "much")}}
                for one in item.layers:
                    if one.count or one.data is not None:
                        self._lay(one, item, values)
            for look in looks:
                if look["veil"] > 0 and (look["heat"] > .002 or look["rim"] > .002):
                    self._whole("light", self.light, look)
            gl.glDisable(0x0BE2)
            bloom = self._bloom()
            rim = QVector2D(*(min(.2, 48 * dpr / one) for one in (self.size.width(), self.size.height())))
            self.frame.bind()
            gl.glClear(0x4000)
            gl.glEnable(0x0BE2)
            gl.glBlendFunc(1, 0x0303)
            for look in looks:
                if look["veil"] > 0:
                    self._whole("body", self.frame, look)
            self._whole("last", self.frame, {"light": self.light.texture(), "bloom": bloom.texture(), "rim": rim})
            image = self.frame.toImage(False)
            self.frame.release()
        finally:
            self.context.doneCurrent()
        image.setDevicePixelRatio(self.dpr)
        return image


class Fajta:
    """Egy effekt: a rajzolója, a jelenete, és hogy van-e hozzá videokártya (csak egyszer nézi meg)."""

    def __init__(self, engine, scene):
        self.engine, self.scene, self.known = engine, scene, []

    def usable(self) -> bool:
        return porszallas.works(self.known, self.engine)


class AramKep(porszallas.CsoKep):
    def __init__(self, fajta):
        super().__init__(True)
        self.fajta = fajta

    def make(self, dpr):
        return self.fajta.engine(dpr)

    def draw(self, zone, dpr, items) -> bool:
        """A Reteg a szálló ikonokat adja át (AramSzallo). Ha közben elmegy a videokártya, onnantól a Forgószél megy helyette."""
        was = self.on
        if was and not super().draw(zone, dpr, [one.item() if isinstance(one, AramSzallo) else one for one in items]):
            self.fajta.known[:] = [False]
        return self.on


# ---------------------------------------------------------------- a műveletek; a FAJTA mondja meg, melyik effekt az
class Aram(villam.Villam):
    """Hosszú művelet: a két ikon a valódi haladást mutatja. Az úton lévő ikonokat ez rajzolja, a nézetek addig csak a nevüket (bare)."""
    FAJTA, CLEAR = None, CLEAR

    @classmethod
    def screen(cls):
        return AramKep(cls.FAJTA)

    @staticmethod
    def times():
        return END, GIVE

    def scene(self, n, many):
        return self.FAJTA.scene(self.seed + n, self.left is None, not n, many, self.shades, QRectF(self.parentWidget().rect()))


class AramSzallo(parazs.ParazsSzallo):
    """Rövid művelet: ugyanez magától lefut (src nélkül a semmiből jön a fény)."""
    FAJTA = None
    PACE = (BRIEF + END) / porszallas.LONG
    FREE = (BRIEF + CLEAR) / (BRIEF + END)                   # ekkor csúszhatnak a többiek a megüresedett helyre

    @classmethod
    def screen(cls):
        return AramKep(cls.FAJTA)

    @staticmethod
    def times():
        return BRIEF, END

    def make(self):
        return self.FAJTA.scene(self.seed, self.keep, self.main, self.many, self.shades)

    @classmethod
    def road(cls, src, dst, _u):
        return cls.FAJTA.scene.ROAD(src, dst)


class AramTorles(parazs.ParazsTorles):
    """Végleges törlés: a fájl ugyanúgy fénnyé válik, de az út fölfelé ível, és ott elhalványul."""
    FAJTA = None
    LINGER = 1.4                                             # a fény még ennyi ideig húzódik el

    @classmethod
    def screen(cls):
        return AramKep(cls.FAJTA)

    @staticmethod
    def times():
        return BURN, CLEAR

    def scene(self, seed, many):
        return self.FAJTA.scene(seed, False, False, many, self.shades, QRectF(self.parentWidget().rect()))

    def road(self, box):
        return self.FAJTA.scene.ROAD(QRectF(box), None, QRectF(self.parentWidget().rect()))
