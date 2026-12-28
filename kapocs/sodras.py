"""Kék-arany fénysodrás: sok vékony, selymes szál egyetlen hullámzó sodrásban; a forrásnál türkiz, középen fehéren izzik, a célnál aranyba vált,
körülötte szikrák. Minden szál az ikon egy sorából indul, és a túloldalon ugyanabba a sorba érkezik.

A közös része (az ikonok, a műveletek, a rajzoló) a fenyaram.py-ban van. Saját választható színe van, alapból türkizből arany."""
import math

from PyQt6.QtGui import QVector4D

from . import fenyaram, orveny, porszallas, villam
from .fenyaram import BATCH, DOT, EDGE, FIRST, LINE, NOISE, POINT, WAY, layer, strip_size, strips

COLOR_KEY = porszallas.STREAM_KEY              # a színe (porszallas.color_key)
CYAN, GOLD = (.04, .52, 1.), (1., .46, .08)    # az alap színek (fényként)
STRANDS, VEILS = 150, 13                       # ennyi szál és széles, áttetsző fátyol
JOINTS = 170                                   # ennyi szakaszból áll egy szál
SPARKS, DUST = 390, 160                        # ennyi szikra jön másodpercenként a fájlból, illetve lebeg a sodrás körül

# A sodrás közepe hullámzik, a szálak körülötte csavarodnak; az ikonoknál mindegyik a saját sorában fut.
TRACK = """
float middle(float s) {
    float u = part(s);
    // A két végen vízszintesen csatlakozó, folytonos S-ív.
    float arc = sin(3.14159265 * u);
    float wave = -1.65 * cos(3.14159265 * u) + .09 * sin(6.28318 * u - now * .7);
    return drop(u) + big * much * arc * arc * wave;
}
vec4 track(float s, float row, float rho, float th, float loose) {                               // hol, u, mennyire van elöl
    float u = part(s), y = middle(s), e = 2. * g, d = (middle(s + e) - middle(s - e)) / (2. * e), len = sqrt(1. + d * d), k = hold(u, .30, .30);
    float turn = th + 5.969 * u - now * .55, o = big * mix(much, 1., .3) * (.205 + .045 * sin(6.28318 * (1.35 * u + .08) - now * .5)) * rho * cos(turn);
    o += loose * big * hold(u, .30, .30);
    return vec4(s - min(.55, L / (1800. * g)) * d / len * o * k, y + row * tall(u) * (1. - k) + o * k / len, u, sin(turn));
}
vec3 tone(float u, float shift, float gold) { return mix(pal(u + shift), tints[7], gold); }
"""
STRAND = WAY + EDGE + TRACK + """
attribute vec4 a;                                            // hányadik szál, hol a hosszában, melyik széle
uniform vec4 lane[32], look[32], ends[32];                   // sor, sugár, szög, vastagság; erő, ütem, színeltolás, arany; tól, ig, a feje
uniform float beat;
void main() {
    int i = int(a.x + .5);
    vec4 l = lane[i], k = look[i], e = ends[i];
    float s = mix(e.x - 8. * g, e.y + 14. * g, a.y), step_ = 3. * g;
    vec4 at = track(s, l.x, l.y, l.z, 0.), next = track(s + step_, l.x, l.y, l.z, 0.);
    float q = s / (1.27 * big), way = (s + W) / (L + W);
    float glow = .30 + .42 * (.5 + .5 * sin(q * 2.9 - now * 13. + k.y)) * (.5 + .5 * sin(q * .88 - now * 5.2 + k.y * 1.7));
    float pulse = fract(way * 1.5 - beat + k.y) - .5;
    glow += 1.5 * exp(-pulse * pulse / .0022);
    float vis = sm((s - e.x) / (26. * g) + .4) * sm((e.y - s) / (40. * g) + .4), front = (e.y - s) / (26. * g);
    color = vec4(tone(at.z, k.z, k.w), k.x * vis * seen(s) * (glow * (.62 + .38 * at.w) + 2.4 * e.z * exp(-front * front)) * .50);
    line(at.xy, next.xy - at.xy, l.w * fine * (.85 + .25 * at.w), a.z);
}
"""
VEIL = (WAY + TRACK + """
attribute vec4 a;
uniform vec4 lane[32], ends[32];                             // sor, sugár, szög, vastagság; tól, ig, a feje, a mintája
varying vec3 v;
varying vec4 color;
void main() {
    int i = int(a.x + .5);
    vec4 l = lane[i], e = ends[i];
    float s = mix(e.x - 10. * g, e.y + 10. * g, a.y);
    vec4 at = track(s, l.x, l.y, l.z, 0.), next = track(s + 3. * g, l.x, l.y, l.z, 0.);
    float u = at.z, k = min(1., min(kind > 1.5 ? 1. : u / .30, kind > .5 && kind < 1.5 ? 1. : (1. - u) / .30));
    float vis = sm((s - e.x) / (60. * g) + .3) * sm((e.y - s) / (60. * g) + .3);
    vec2 way = normalize(next.xy - at.xy + vec2(1e-5, 0.));
    color = vec4(tone(u, 0., 0.), vis * seen(s) * (.23 + .14 * at.w) * (.55 + .45 * k));
    v = vec3(a.z, s / g, e.w);
    gl_Position = place(at.xy + vec2(-way.y, way.x) * a.z * l.w * g * (.35 + .65 * k));
}
""", NOISE + """varying vec3 v;
varying vec4 color;
uniform float now;
float vp(vec2 p) { return max(vn(p), 1e-5); }                // hatvány alá: egy épp nulla alatti érték az egész képet elrontaná
void main() {
    float x = v.x, silk = pow(vp(vec2(x * 5. + v.z * 7., v.y / 210. - now * .9)), 2.) * 1.5 + pow(vp(vec2(x * 17. + v.z * 3., v.y / 320. - now * 1.5)), 3.) * 2.2;
    gl_FragColor = vec4(color.rgb * color.a * silk * pow(max(1e-5, 1. - x * x), 1.2), 0.);
}
""")
# a: születés, élet, honnan, sor; b: sugár, szög, eltérés, méret; c: erő, ütem, színeltolás, arany; d: a fájl színe, lebeg-e
SPARK = WAY + POINT + TRACK + """
void main() {
    float age;
    if (!born(age)) return;
    float power = c.x;
    if (d.w < .5) {
        float s = haul(age / a.y), fresh = exp(-age / .12);
        vec4 at = track(s, a.w, b.x, b.y, b.z);
        power *= (.65 + .35 * sin(now * 17. + c.y)) * sm(age / .10) * sm((a.y - age) / .10) * .95 * seen(s);
        color = vec4(mix(tone(at.z, c.z, c.w), d.rgb * .8 + tints[0] * .4, fresh), power);
        dot_(at.xy, b.w);
    } else {
        float s = a.z * L + b.x * g * age;
        power *= sin(3.14159 * age / a.y) * (.6 + .4 * sin(now * 11. + c.y)) * .85 * seen(s);
        color = vec4(tone(part(s), c.z, 0.), power);
        dot_(vec2(s, middle(s) + b.z * big * max(much, .4) + b.y * g * age), b.w);
    }
}
"""


class SodrasGep(fenyaram.AramGep):
    PARTS = (("strand", (STRAND, LINE)), ("veil", VEIL), ("spark", (SPARK, DOT)))

    def meshes(self):
        return {"strands": strips(BATCH, JOINTS), "veils": strips(VEILS, 90)}


class Jelenet(fenyaram.Jelenet):
    BASE = (*(CYAN,) * 5, *(fenyaram.mixed(CYAN, GOLD, k) for k in (.62, 1.)), GOLD)
    NEAR = (0, 0, 7, 7)

    def palette(self, shades):
        def spread(color):
            turn = -30 if 35 <= color.hsvHue() <= 80 else 42                                         # az arany ne zöldbe, hanem narancsba menjen
            first, last = fenyaram.light(color), fenyaram.turned(color, turn, .30)
            return (*(first,) * 4, *(fenyaram.mixed(first, last, k) for k in (.2, .7, 1.)), last)
        return fenyaram.eight(shades, self.BASE, spread)

    def prepare(self, f):
        rnd = self.rnd
        self.rend = fenyaram.Rend(fenyaram.waves(rnd, (.62, 10.5), (.38, .95)))
        count, half = max(16, round(STRANDS * f.dense)), .47
        rows = [-half + 2 * half * n / (count - 1) for n in range(count)]
        rnd.shuffle(rows)
        self.strands, self.veils = [], []
        for n, at in enumerate(rows):
            far, power, wide = math.sqrt(rnd.random()) * 1.22, rnd.uniform(.35, 1.), rnd.uniform(.55, 1.25)
            if rnd.random() < .20:                           # néhány elszabadul a többitől
                far, power = rnd.uniform(1.3, 2.5), power * .75
            if n < 8 * f.dense:                              # és néhány vastagabb
                wide, power = rnd.uniform(1.7, 2.3), 1.
            row = self.rend.row(at + .5)
            self.strands.append(fenyaram.Szal(at, row, FIRST + .85 * row, (
                QVector4D(at, far, rnd.uniform(0, 6.283), wide), QVector4D(power, rnd.uniform(0, 100), rnd.gauss(0, .07), float(rnd.random() < .13)))))
        count = max(3, round(VEILS * min(1., self.much ** .6)))
        for n in range(count):
            at = -.40 + .80 * n / max(1, count - 1)
            row = self.rend.row(at + .5)
            self.veils.append(fenyaram.Szal(at, row, FIRST + .85 * row, (
                QVector4D(at, rnd.uniform(.25, .85), 6.283 * n / count + rnd.uniform(-.2, .2), rnd.uniform(11, 24)), rnd.uniform(0, 9))))

    def spawn(self, f, dt):
        rnd, small = self.rnd, max(.35, min(1., f.road.g * 1.2))
        if f.alive and f.level < 1:
            for _ in self._due("spark", SPARKS * small, dt):
                crumb = self.crumb(f)
                if crumb is None:
                    continue
                x, y, color = crumb
                size, power = rnd.uniform(.6, 1.45), rnd.uniform(.35, 1.3)
                if rnd.random() < .07:
                    size, power = rnd.uniform(1.7, 2.9), power * .8
                self.throw(f.t, f.road.trip, x, y - .5, rnd.gauss(0, .75), rnd.uniform(0, 6.283), rnd.gauss(0, .27) if rnd.random() < .65 else 0., size,
                           power, rnd.uniform(0, 6.283), rnd.gauss(0, .10), float(rnd.random() < .22), *color, 0.)
        if f.open:
            lit = min(1., (f.t - FIRST) / f.road.trip)       # csak ott, ahova a fény már elért
            for _ in self._due("dust", DUST * small, dt):
                u, off = rnd.uniform(.02, .98), rnd.gauss(0, .33)
                if u < lit:
                    self.throw(f.t, rnd.uniform(.9, 2.2), u, 0., rnd.uniform(10, 60), rnd.gauss(0, 14), off + math.copysign(.06, off), rnd.uniform(.5, 1.5),
                               1., rnd.uniform(0, 6.283), off * .2, 0., 0., 0., 0., 1.)

    def layers(self, f):
        out = []
        for name, program, group, joints in (("strands", "strand", self.strands, JOINTS), ("veils", "veil", self.veils, 90)):
            live = [(one, window) for one, window in ((one, self.window(f, one)) for one in group) if window is not None]
            for n in range(0, len(live), BATCH):
                some = live[n:n + BATCH]
                lists = {"lane": [one.looks[0] for one, _w in some]}
                if program == "strand":
                    lists["look"], lists["ends"] = [one.looks[1] for one, _w in some], [QVector4D(*window, 0.) for _one, window in some]
                else:
                    lists["ends"] = [QVector4D(*window, one.looks[1]) for one, window in some]
                out.append(layer(program, name, strip_size(len(some), joints), {"beat": f.t * 1.05 % 1.} if program == "strand" else {}, lists))
        out.append(layer("spark", data=self.points))
        return out


FAJTA = fenyaram.Fajta(SodrasGep, Jelenet)
usable = FAJTA.usable


class Sodras(fenyaram.Aram):
    """Hosszú művelet."""
    FAJTA = FAJTA


class Csomagolo(Sodras):
    """Be- és kicsomagolás: minden forrásból külön sodrás megy a készülő elembe. A források épek maradnak."""

    def __init__(self, owner, sources, target, there=None):
        super().__init__(owner, sources[0], target, False, sources, there)


class SodrasSzallo(fenyaram.AramSzallo):
    """Rövid művelet."""
    FAJTA = FAJTA


class SodrasTorles(fenyaram.AramTorles):
    """Végleges törlés."""
    FAJTA = FAJTA


class SodrasProba(villam.VillamProba):
    """Kipróbálás a Beállításokból; csomagoláskor három mintafájlból készül egy archívum."""
    KIND = SodrasSzallo


MASOLAS, CSOMAGOLAS, TORLES, PROBA, SZALLO = Sodras, Csomagolo, SodrasTorles, SodrasProba, SodrasSzallo
reaches = orveny.reaches
