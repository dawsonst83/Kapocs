"""Hullámrácsos fényfüggöny: két hullámzó, vonalakból és pontokból álló fényháló keresztezi egymást a két fájl között. A fájl apró négyzetekre
bomlik, azok végigfutnak a háló szálain, és a túloldalon mindegyik ugyanoda ér, ahonnan elindult.

A közös része (az ikonok, a műveletek, a rajzoló) a fenyaram.py-ban van. Saját választható színe van: két hálója alapból kékeszöld és lila."""
import array
import math
from types import SimpleNamespace

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QVector3D, QVector4D

from . import fenyaram, orveny, porszallas, villam
from .fenyaram import DOT, EDGE, FIRST, LINE, POINT, WAY, WIDTH, go, layer, strip_size, strips
from .villam import ease

COLOR_KEY = porszallas.MESH_KEY                # a színe (porszallas.color_key)
TEAL, BLUE, VIOLET, PINK = (.03, .85, .62), (.04, .42, 1.), (.36, .10, 1.), (.85, .12, .95)       # az alap színek (fényként)
THREADS, JOINTS = 23, 190                      # egy háló szálai, és ennyi szakaszból állnak
RUNGS, STEPS, STEP = 128, 36, 17.              # legfeljebb ennyi keresztszál, ennyi szakaszból, ilyen messze egymástól
CELL = 7.                                      # a fájl négyzeteinek oldala
SQUARES, DATA, TICKS = 78, 145, 10             # ennyi négyzet, futó adatpont és függőleges adatszál indul másodpercenként
MOST = 24                                      # egyszerre ennyi adatszál élhet

SHEET = """uniform vec3 last;                       // a cél felé ebbe a színbe hajlik mindkét háló
// A j. háló egy pontja; row: -1..1, melyik szálon. Az ikonoknál a sorok magasságában fut, köztük hullámzik és csavarodik.
vec3 sheet(float j, float s, float row, out float u, out float k) {
    u = part(s);
    k = hold(u, .20, .20);
    float one = j < .5 ? 1. : -1., mid = one * big * much * (.36 * sin(6.40884 * u - .5 * sin(now * .5)) + .10 * sin(13.823 * u - now * 1.26 + j));
    float twist = 1.15 * sin(6.28318 * (.78 * u + .12 + j * .31) - now * .55) + .35 * sin(11.938 * u - now * .9), turn = 1.5708 * row + twist;
    float high = big * mix(much, 1., .3) * (.56 + .16 * sin(6.28318 * (1.1 * u + .15 + .4 * j) + now * .45)), wave = .055 * big * sin(19.478 * u + row * 3.4 - now * 2.1);
    return vec3(s + k * 15. * g * cos(turn) * one, drop(u) + (1. - k) * row * .485 * tall(u) + k * (mid + high * sin(turn) + wave), cos(turn));
}
vec3 shade(float j, float u, float row) {
    float x = sm((u + .16 * row - .1) / .85) * .35, m = .5 + .5 * sin(6.28318 * (.8 * u + .2 * row) + j * 2.), at = 2.99 * m;
    int i = int(at), n = int(j * 4. + .5);
    return mix(mix(tints[n + i], tints[n + i + 1], at - float(i)), last, x);
}
float glint(float n) { return fract(sin(n) * 43758.5453); }
uniform vec4 span;                                           // a háló eleje, vége, a feje; honnan nézve egységnyi az út
float lit(float s) { return sm((s - span.x) / (36. * g) + .35) * sm((span.y - s) / (60. * g) + .35) * seen(s); }
"""
THREAD = WAY + EDGE + SHEET + """
attribute vec4 a;                                            // hányadik szál, hol a hosszában, melyik széle
uniform float j, beat;
void main() {
    float s = mix(span.x - 14. * g, span.y + 24. * g, a.y), row = a.x / 11. - 1., ph = 6.283 * glint(a.x * 7.31 + j * 31.7 + 1.), u, k, u2, k2;
    vec3 at = sheet(j, s, row, u, k), next = sheet(j, s + 3. * g, row, u2, k2);
    float pulse = fract((s + W) / (L + W) * 1.3 - beat + ph) - .5, front = (span.y - s) / (34. * g);
    float run = .34 + .30 * (.5 + .5 * sin(s / (70. * g) - now * 6. + ph)) + 1.7 * exp(-pulse * pulse / .0012) + 1.6 * span.z * exp(-front * front);
    color = vec4(shade(j, u, row), lit(s) * run * (abs(row) > .99 ? 1.9 : 1.) * (.50 + .50 * at.z * k + .25 * (1. - k)) * 1.15);
    line(at.xy, next.xy - at.xy, .62 * fine, a.z);
}
"""
RUNG = WAY + EDGE + SHEET + """
attribute vec4 a;                                            // hányadik keresztszál, hol rajta, melyik széle
uniform float j, step_, shift;
void main() {
    float s = -W + a.x * step_ + shift, row = a.y * 2. - 1., u, k, u2, k2;
    vec3 at = sheet(j, s, row, u, k), next = sheet(j, s, row + .03, u2, k2);
    color = vec4(shade(j, u, row), lit(s) * k * (.30 + .30 * at.z) * .85);
    line(at.xy, next.xy - at.xy, .55 * fine, a.z);
}
"""
KNOT = """varying vec4 color;
""" + SHEET + """
attribute vec4 a;                                            // hányadik keresztszál, hányadik szál
uniform float j, step_, shift, base;                         // base: hányadik keresztszállal kezdődik a sor; ettől mindegyik a sajátja szerint csillog
void main() {
    float s = -W + a.x * step_ + shift, row = a.y / 11. - 1., u, k, tw = glint((a.x - base) * 92.615 + a.y * 78.233);
    vec3 at = sheet(j, s, row, u, k);
    float power = lit(s) * k * (.25 + .75 * (.5 + .5 * at.z)) * (tw > .80 ? 1.5 : .34) * (.6 + .4 * sin(now * 9. + tw * 40.)) * 1.15;
    color = vec4(shade(j, u, row), power);
    gl_Position = power > .02 ? place(at.xy) : vec4(2., 2., 2., 1.);
    gl_PointSize = max(2.5, 6. * (tw > .80 ? 1.05 : .62) * fine * dpr);
}
"""
# Adatpont a szálakon. a: születés, élet, melyik háló, melyik szál; b: méret, erő
DATUM = WAY + POINT + SHEET + """
void main() {
    float age, u, k;
    if (!born(age)) return;
    if (d.w > .5) return;                                    // ez négyzet (BOX)
    float s = L * age / a.y;
    vec3 at = sheet(a.z, s, a.w, u, k);
    color = vec4(shade(a.z, u, a.w) * .6 + .25, b.y * sm(age / .1) * sm((a.y - age) / .15) * seen(s) + 0. * c.x);
    dot_(at.xy, b.x);
}
"""
# A fájl egy négyzete. a: születés, élet, honnan, sor; b: melyik háló, méret, ütem; c: a színe; d: a négyzet oldala, -, -, 1
BOX = (WAY + POINT + SHEET + """
void main() {
    float age, u, k;
    if (!born(age)) return;
    if (d.w < .5) return;
    float s = haul(age / a.y), row = clamp(a.w * 2.06, -1., 1.), near = clamp(exp(-age / .16) + (kind > .5 && kind < 1.5 ? 0. : exp(-(a.y - age) / .16)), 0., 1.);
    vec3 at = sheet(b.x, s, row, u, k);
    color = vec4(mix(shade(b.x, u, row), c.rgb * .7 + shade(b.x, u, row) * .3, near * .7), (.55 + .35 * sin(now * 13. + b.z) * (1. - near * .7)) * seen(s));
    gl_Position = place(at.xy);
    gl_PointSize = max(3., 3. * mix(b.y * fine * 2., d.x, near) * dpr);
}
""", """#version 120
varying vec4 color;
void main() {
    vec2 q = (gl_PointCoord - .5) * 6., d = abs(q);
    float m = max(d.x, d.y), body = smoothstep(1.12, .88, m), line = exp(-pow((m - .95) / .16, 2.)), soft = exp(-dot(q, q) * .55) * smoothstep(3., 2.2, m);
    gl_FragColor = vec4((color.rgb * (body * .75 + soft * .35) + mix(color.rgb, vec3(1.), .5) * line * 1.3) * color.a, 0.);
}
""")
# Függőleges adatszál a háló egyik pontjából, néha oldalra törik; a végén fénypont.
TICK = SHEET + """
uniform vec4 tick[24], more[24];                             // hol az úton, melyik szál, magasság, oldalra; kor, élet, melyik háló, törik-e
vec2 spot(int i, float n, out float power, out vec3 tone) {
    vec4 t = tick[i], m = more[i];
    float s = L * t.x, u, k, up = t.z * g * sm(m.x / .45), side = m.w > .5 ? t.w * g * sm((m.x - .3) / .25) : 0.;
    vec3 at = sheet(m.z, s, t.y, u, k);
    power = sm(m.x / .2) * sm((m.y - m.x) / .4) * lit(s);
    tone = shade(m.z, u, t.y);
    float turn = up * .72 + sign(up) * abs(side);
    return at.xy + (n < .5 ? vec2(0.) : n < 1.5 ? vec2(0., up * .5) : n < 2.5 ? vec2(0., up * .72) : n < 3.5 ? vec2(side, turn) : vec2(side, max(abs(up), abs(turn)) * sign(up)));
}
"""
WIRE = WAY + EDGE + TICK + """
attribute vec4 a;
void main() {
    int i = int(a.x + .5);
    float n = floor(a.y * 4. + .5), power, p_;
    vec3 tone, t_;
    vec2 at = spot(i, n, power, tone), way = spot(i, min(4., n + 1.), p_, t_) - spot(i, max(0., n - 1.), p_, t_);
    color = vec4(tone, power * .8);
    line(at, way + vec2(0., 1e-3), .55 * fine, a.z);
}
"""
TIP = WAY + """varying vec4 color;
""" + TICK + """
attribute vec4 a;
void main() {
    float power;
    vec3 tone;
    vec2 at = spot(int(a.x + .5), 4., power, tone);
    color = vec4(tone * .7 + .2, power * 1.8);
    gl_Position = place(at);
    gl_PointSize = max(2.5, 7.5 * fine * dpr);
}
"""


class RacsGep(fenyaram.AramGep):
    PARTS = (("thread", (THREAD, LINE)), ("rung", (RUNG, LINE)), ("knot", (WAY + KNOT, DOT)), ("datum", (DATUM, DOT)), ("box", BOX), ("wire", (WIRE, LINE)), ("tip", (TIP, DOT)))

    def meshes(self):
        return {"threads": strips(THREADS, JOINTS), "rungs": strips(RUNGS, STEPS), "wires": strips(MOST, 4),
                "knots": array.array("f", [q for i in range(RUNGS) for m in range(THREADS) for q in (i, m, 0, 0)]),
                "tips": array.array("f", [q for i in range(MOST) for q in (i, 0, 0, 0)])}


class Ut(fenyaram.Ut):
    reach = 235


class Jelenet(fenyaram.Jelenet):
    ROAD = Ut
    BASE = (*(fenyaram.mixed(TEAL, BLUE, .55 * n / 3) for n in range(4)), *(fenyaram.mixed(VIOLET, PINK, .55 * n / 3) for n in range(4)))
    NEAR = (1, 2, 4, 4)

    def palette(self, shades):
        return fenyaram.eight(shades, self.BASE, lambda color: [fenyaram.turned(color, turn, pale) for turn, pale in (
            (0, 0.), (6, .05), (12, .12), (18, .2), (-26, .10), (-34, .15), (-42, .22), (-50, .3))])

    def prepare(self, f):
        """Az ikon négyzetei: a cél felőliekkel kezd, de mindegyik sorban kicsit más rendben."""
        rnd, road = self.rnd, f.road
        wide, high = (road.W, road.H) if f.src is not None else (road.W2, road.H2)
        side = max(3.2, CELL * road.g)
        nx, ny = max(4, min(fenyaram.SIDE, round(wide / side))), max(4, min(fenyaram.SIDE, round(high / side)))
        when = {(i, j): (1 - (i + .5) / nx) * .70 + .30 * rnd.random() for i in range(nx) for j in range(ny)}
        self.rend = fenyaram.Rend(cells=(nx, ny), values=when)
        box, pix = f.src or f.dst
        skin = colors = fenyaram.colors(pix, QRectF(box), road, nx, ny)
        self.cells = sorted((when[at], (at[0] + .5) / nx, (at[1] + .5) / ny - .5, colors[at]) for at in skin)
        self.sent, self.side, self.ticks = 0, wide / nx, []
        self.whole = fenyaram.Szal(0., 0., FIRST)            # az egész háló egyszerre indul és egyszerre ér véget
        end = self.tints[4]
        self.ending = QVector3D(*(fenyaram.mixed(end, BLUE, .3) if self.tints == list(self.BASE) else fenyaram.mixed(self.tints[0], end, .5)))

    def spawn(self, f, dt):
        rnd, road, small = self.rnd, f.road, max(.4, min(1., f.road.g * 1.2))
        due = len(self._due("square", SQUARES * max(.6, small), dt)) if f.alive else 0
        while self.sent < len(self.cells) and self.cells[self.sent][0] <= f.level * 1.04 - .02:                    # amelyikhez most ért a perem
            if due > 0 or self.many == 1:
                self._square(f, self.cells[self.sent])
            due, self.sent = due - 1, self.sent + 1
        if self.cells and f.level < 1:                       # hosszú műveletnél a perem környékéről indulnak továbbiak
            for _ in range(max(0, due)):
                self._square(f, self.cells[max(0, min(len(self.cells) - 1, self.sent + rnd.randint(-6, 14)))])
        if f.open and (self.full is None or f.t < self.full):
            for _ in self._due("datum", DATA * small, dt):
                self.throw(f.t, rnd.uniform(.9, 1.5) * road.trip / fenyaram.TRIP, float(rnd.randrange(2)), rnd.randrange(THREADS) / 11 - 1, rnd.uniform(.7, 1.5), rnd.uniform(.4, 1.1))
        self.ticks = [one for one in self.ticks if f.t - one.born < one.life]
        if f.open and f.t > FIRST + .6 * road.trip:
            for _ in self._due("tick", TICKS, dt):
                if len(self.ticks) < MOST:
                    self.ticks.append(SimpleNamespace(born=f.t, life=rnd.uniform(.9, 1.7), look=QVector4D(
                        rnd.uniform(.05, .95), rnd.choice((-1., -.7, .7, 1.)), rnd.uniform(34, 105) * rnd.choice((-1, 1)) * max(.5, road.much), rnd.choice((-1, 1)) * rnd.uniform(6, 20)),
                        mesh=float(rnd.randrange(2)), bend=float(rnd.random() < .45)))

    def _square(self, f, cell):
        rnd, (_when, x, y, color) = self.rnd, cell
        self.throw(f.t, f.road.trip, x, y, float(rnd.randrange(2)), rnd.uniform(1.9, 3.4), rnd.uniform(0, 6.283), 0., *color, 0., self.side, 0., 0., 1.)

    def _span(self, f):
        """Honnan meddig ég a háló: a forrás fogyó peremétől a cél épülő pereméig."""
        road, age = f.road, f.t - self.whole.start
        if age <= 0:
            return None
        end = road.L + road.W2
        hi = min(go(age / road.trip) * end, end - road.W2 * ease(f.coming))
        lo = -road.W * f.level if self.full is None else -road.W + (road.L + road.W) * 1.06 * go((f.t - self.full) / road.trip)
        return (lo, hi, float(age < road.trip), 0.) if hi > lo else None

    def layers(self, f):
        out, road, span, t = [], f.road, self._span(f), f.t
        ending = {"last": self.ending}
        if span is not None:
            whole = {**ending, "span": QVector4D(*span)}
            step = max(STEP * road.g, (road.W + road.L + road.W2) / (RUNGS - 2))
            run = 58 * road.g * t                            # a keresztszálak a hálóval együtt haladnak a cél felé
            count = min(RUNGS, math.ceil((road.W + road.L + road.W2) / step) + 1)
            for j in (1., 0.):
                net = {**whole, "j": j, "step_": step, "shift": run % step, "base": float(int(run // step) % 911), "beat": t * .85 % 1.}
                out.append(layer("thread", "threads", strip_size(THREADS, JOINTS), {key: net[key] for key in ("last", "span", "j", "beat")}))
                out.append(layer("rung", "rungs", strip_size(count, STEPS), {key: net[key] for key in ("last", "span", "j", "step_", "shift")}))
                out.append(layer("knot", "knots", count * THREADS, {key: net[key] for key in ("last", "span", "j", "step_", "shift", "base")}, points=True))
            if self.ticks:
                lists = {"tick": [one.look for one in self.ticks], "more": [QVector4D(t - one.born, one.life, one.mesh, one.bend) for one in self.ticks]}
                out.append(layer("wire", "wires", strip_size(len(self.ticks), 4), whole, lists))
                out.append(layer("tip", "tips", len(self.ticks), whole, lists, points=True))
        out += [layer("datum", data=self.points, values=ending), layer("box", data=self.points, values=ending)]
        return out


FAJTA = fenyaram.Fajta(RacsGep, Jelenet)
usable = FAJTA.usable


class Racs(fenyaram.Aram):
    """Hosszú művelet."""
    FAJTA = FAJTA


class Csomagolo(Racs):
    """Be- és kicsomagolás: minden forrásból külön háló megy a készülő elembe. A források épek maradnak."""

    def __init__(self, owner, sources, target, there=None):
        super().__init__(owner, sources[0], target, False, sources, there)


class RacsSzallo(fenyaram.AramSzallo):
    """Rövid művelet."""
    FAJTA = FAJTA


class RacsTorles(fenyaram.AramTorles):
    """Végleges törlés."""
    FAJTA = FAJTA


class RacsProba(villam.VillamProba):
    """Kipróbálás a Beállításokból; csomagoláskor három mintafájlból készül egy archívum."""
    KIND = RacsSzallo


MASOLAS, CSOMAGOLAS, TORLES, PROBA, SZALLO = Racs, Csomagolo, RacsTorles, RacsProba, RacsSzallo
reaches = orveny.reaches
