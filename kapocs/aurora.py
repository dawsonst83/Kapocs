"""Spirális auróra: áttetsző fényfüggöny csavarodik térben a két fájl között; zöldből kéken át lilába és rózsaszínbe megy, az éleinél és ahol élére
fordul, ott felizzik. Az ikonoknál függőlegesen áll, és minden sora ugyanabba a sorba érkezik, ahonnan elindult.

A közös része (az ikonok, a műveletek, a rajzoló) a fenyaram.py-ban van. Saját választható színe van, alapból a valódi auróra színei."""
import array
import math

from PyQt6.QtGui import QVector2D

from . import fenyaram, orveny, porszallas, villam
from .fenyaram import DOT, FIRST, NOISE, POINT, WAY, layer

COLOR_KEY = porszallas.AURORA_KEY              # a színe (porszallas.color_key)
COLORS = ((.05, 1., .38), (.04, .50, 1.), (.40, .10, 1.), (1., .10, .75))                        # az alap színek (fényként): zöld, kék, lila, rózsaszín
STOPS = (0., .40, .78, 1.)                     # és a helyük a színsorban
BANDS, JOINTS = 12, 560                        # a függöny ennyi csíkból áll keresztben, és ennyi szakaszból hosszában
BENDS = 1.65                                    # ennyit csavarodik a bemutató hosszán
SPARKS, DUST = 230, 88                         # ennyi szikra jön másodpercenként a fájlból, illetve lebeg körülötte

SPACE = """uniform float bends;
// A függöny egy pontja a térben; row: -1..1 a szélességében, o: a második réteg eltolása.
vec3 space(float s, float row, float o, out float u, out float k) {
    u = part(s);
    // Hosszabb átmenet az ikonoknál, a perem ne forduljon vissza rövid úton sem.
    k = hold(u, .28, .28);
    float stretch = min(1., .82 * L / (g * (445. + 6.28318 * bends * 83.)));
    float f = 6.28318 * bends * u - now * 1.9 + .4 + o, r = big * much * .37 * k * (.94 + .10 * sin(5. * u + now * .8)), q = .76 + .22 * sin(f + 1.1);
    float wide = 50. * g * (o > 0. ? .65 : 1.) * (.93 + .07 * sin(2. * f));
    return vec3(s + stretch * k * g * much * (22.5 * sin(2. * f) + 10. * sin(f + .4)), drop(u) - r * cos(f) + .10 * big * much * k * sin(6.28318 * u - now * .6), .8 * r * sin(f))
           + row * vec3(stretch * k * cos(q) * wide, (1. - k) * .485 * tall(u) + k * sin(q) * wide, k * cos(f + .3) * 26. * g);
}
"""
CURTAIN = (WAY + SPACE + """
attribute vec4 a;                                            // hol a hosszában, a szélességében, melyik sor
uniform vec2 ends[13];                                       // soronként: a függöny eleje és vége
uniform float layer_, lead;
varying vec4 v, k_;
void main() {
    float s = mix(-W - 6. * g, L + W2 + 6. * g, a.x), e = 1.5 * g, u, k, x_, y_;
    vec2 end = ends[int(a.z + .5)];
    vec3 at = space(s, a.y, layer_, u, k), along_ = (space(s + e, a.y, layer_, x_, y_) - at) / e, across = (space(s, a.y + .02, layer_, x_, y_) - at) / .02;
    vec3 n = vec3(along_.y * across.z - along_.z * across.y, along_.z * across.x - along_.x * across.z, along_.x * across.y - along_.y * across.x);
    float vis = end.y > end.x ? sm((s - end.x) / (34. * g) + .35) * sm((end.y - s) / (46. * g) + .35) : 0., head_ = (end.y - s) / (40. * g);
    float depth = .5 + .5 * clamp(at.z / (big * .45), -1., 1.) * k + .3 * (1. - k);
    v = vec4(u + (layer_ > 0. ? .33 : 0.), a.y, s / g, depth);
    k_ = vec4(vis * seen(s) * (1.05 + 1.2 * lead * exp(-head_ * head_)) * (.42 + .58 * k) * (layer_ > 0. ? .42 * k : 1.), abs(n.z) / (length(n) + 1e-5), 0., 0.);
    gl_Position = place(at.xy);
}
""", NOISE + """varying vec4 v, k_;
uniform vec3 tints[8];
uniform float now;
float vp(vec2 p) { return max(vn(p), 1e-5); }                // hatvány alá: egy épp nulla alatti érték az egész képet elrontaná
vec3 pal(float x) {
    float at = clamp(x, 0., 1.) * 7.;
    vec3 c = tints[0];
    for (int i = 1; i < 8; i++) c = mix(c, tints[i], clamp(at - float(i - 1), 0., 1.));
    return c;
}
void main() {
    float u = v.x, x = v.y, s = v.z, far = 1. - abs(x);
    float fine = pow(vp(vec2(x * 17. + 3., s / 240. - now * .55)), 2.6) * 2.0, thin = pow(vp(vec2(x * 46., s / 330. - now * .9)), 4.) * 2.6;
    float soft = .35 + .65 * vn(vec2(x * 3.2 - now * .25, s / 120. - now * .8));
    float edge = exp(-pow(far / .045, 2.)) * 1.5 + exp(-pow(far / .16, 2.)) * .35, run = .75 + .55 * pow(.5 + .5 * sin(s / 62. - now * 7. + x * 1.4), 4.);
    float hue = .47 + .40 * x * sin(u * 7.5 - now * .5 + .6) + .26 * sin(u * 5.2 - now * .35 + 2.1);
    float much = (soft * .34 + fine * .42 + thin * .30 + edge * .55) * run * (1. - smoothstep(.98, 1.02, abs(x)));
    gl_FragColor = vec4(mix(pal(hue), vec3(1.), .10 + .064 * edge) * much * k_.x * (.30 + .70 * v.w) * 1.75 / (k_.y + .24), 0.);
}
""")
# a: születés, élet, honnan, sor; b: eltérés, méret, erő, ütem; c: szín, sodródás; d: a fájl színe, lebeg-e
SPARK = WAY + POINT + SPACE + """
void main() {
    float age, u, k;
    if (!born(age)) return;
    if (d.w < .5) {
        float s = haul(age / a.y), fresh = exp(-age / .12);
        vec3 at = space(s, clamp(a.w * 2.06, -1., 1.), 0., u, k);
        color = vec4(mix(pal(c.x), d.rgb, fresh), b.z * (.6 + .4 * sin(now * 15. + b.w)) * sm(age / .10) * sm((a.y - age) / .10) * .9 * seen(s));
        dot_(at.xy + vec2(0., b.x * big * k), b.y);
    } else {
        float s = a.z * L + 12. * g * age;
        color = vec4(pal(c.x), sin(3.14159 * age / a.y) * (.6 + .4 * sin(now * 10. + b.w)) * .6 * seen(s));
        dot_(vec2(s, drop(part(s)) + b.x * big * max(much, .4) + c.y * g * age), b.y);
    }
}
"""


def ramp(x) -> tuple:
    """Az alap színsor egy pontja."""
    for (a, p), (b, q) in zip(zip(STOPS, COLORS), zip(STOPS[1:], COLORS[1:])):
        if x <= b:
            return fenyaram.mixed(p, q, villam.ease((x - a) / (b - a)))
    return COLORS[-1]


class AuroraGep(fenyaram.AramGep):
    PARTS = (("curtain", CURTAIN), ("spark", (SPARK, DOT)))

    def meshes(self):
        out = []
        for m in range(BANDS):
            line = [(n / JOINTS, 2 * row / BANDS - 1, row, 0) for n in range(JOINTS + 1) for row in (m, m + 1)]
            out += [line[0], *line, line[-1]]
        return {"sheet": array.array("f", [q for one in out for q in one])}


class Ut(fenyaram.Ut):
    reach = 130


class Jelenet(fenyaram.Jelenet):
    ROAD = Ut
    BASE = tuple(ramp(n / 7) for n in range(8))
    NEAR = (2, 3, 6, 5)

    def palette(self, shades):
        return fenyaram.eight(shades, self.BASE, lambda color: [fenyaram.turned(color, -38 + 12 * n, .22 * abs(n - 3) / 4) for n in range(8)])

    def prepare(self, f):
        rnd = self.rnd
        tiny, base = fenyaram.waves(rnd, (1., 4.5)), rnd.uniform(-.3, .3)
        rows = [max(0., min(1., .5 + .4 * math.sin(n / 11.5 + .7 + base) + .2 * (tiny[n] - .5))) for n in range(fenyaram.SIDE)]
        self.rend = fenyaram.Rend(rows, .22)
        self.rows = []
        for n in range(BANDS + 1):
            at = n / BANDS - .5
            row = self.rend.row(.5 + .97 * at)
            self.rows.append(fenyaram.Szal(at, row, FIRST + .45 * row))

    def spawn(self, f, dt):
        rnd, small = self.rnd, max(.35, min(1., f.road.g * 1.2))
        if f.alive and f.level < 1:
            for _ in self._due("spark", SPARKS * small, dt):
                crumb = self.crumb(f)
                if crumb is not None:
                    x, y, color = crumb
                    self.throw(f.t, f.road.trip, x, y - .5, rnd.gauss(0, .13), rnd.uniform(1.6, 2.5) if rnd.random() < .06 else rnd.uniform(.55, 1.3), rnd.uniform(.3, 1.1),
                               rnd.uniform(0, 6.283), rnd.random(), 0., 0., 0., *color, 0.)
        if f.open:
            lit = min(1., (f.t - FIRST) / f.road.trip)
            for _ in self._due("dust", DUST * small, dt):
                u = rnd.uniform(.03, .97)
                if u < lit:
                    self.throw(f.t, rnd.uniform(1., 2.4), u, 0., rnd.gauss(0, .45), rnd.uniform(.5, 1.4), 1., rnd.uniform(0, 6.283),
                               rnd.random(), rnd.gauss(-6, 12), 0., 0., 0., 0., 0., 1.)

    def layers(self, f):
        windows, out = [self.window(f, one) or (0., 0., 0.) for one in self.rows], []
        if any(hi > lo for lo, hi, _lead in windows):
            ends, bends = [QVector2D(lo, hi) for lo, hi, _lead in windows], max(.7, min(2.8, BENDS * f.road.turns / 1.52))
            for shift in (.62, 0.):
                out.append(layer("curtain", "sheet", BANDS * (2 * JOINTS + 4), {"layer_": shift, "lead": max(one[2] for one in windows), "bends": bends}, {"ends": ends}))
            out.append(layer("spark", data=self.points, values={"bends": bends}))
        elif self.full is None or f.t < self.full + 3:
            out.append(layer("spark", data=self.points, values={"bends": BENDS}))
        return out


FAJTA = fenyaram.Fajta(AuroraGep, Jelenet)
usable = FAJTA.usable


class Aurora(fenyaram.Aram):
    """Hosszú művelet."""
    FAJTA = FAJTA


class Csomagolo(Aurora):
    """Be- és kicsomagolás: minden forrásból külön függöny megy a készülő elembe. A források épek maradnak."""

    def __init__(self, owner, sources, target, there=None):
        super().__init__(owner, sources[0], target, False, sources, there)


class AuroraSzallo(fenyaram.AramSzallo):
    """Rövid művelet."""
    FAJTA = FAJTA


class AuroraTorles(fenyaram.AramTorles):
    """Végleges törlés."""
    FAJTA = FAJTA


class AuroraProba(villam.VillamProba):
    """Kipróbálás a Beállításokból; csomagoláskor három mintafájlból készül egy archívum."""
    KIND = AuroraSzallo


MASOLAS, CSOMAGOLAS, TORLES, PROBA, SZALLO = Aurora, Csomagolo, AuroraTorles, AuroraProba, AuroraSzallo
reaches = orveny.reaches
