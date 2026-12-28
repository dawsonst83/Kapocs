"""Fénycsövek: három átlátszó cső hullámzik a két fájl között, bennük színes fénykígyók siklanak; mindegyik egy sort visz át az ikonból.

A sorok a valódi haladást mutatják: a forrásból mindig annyi fogyott el, amennyi a műveletből kész, az új elem pedig annyival később
épül, amennyi idő alatt a kígyók átérnek (TRIP). Másoláskor és csomagoláskor az eredeti ép marad, csak végigfut rajta a fény.
A csövek vége mindig az utolsó kígyó mögött húzódik be, így egy sem lóg ki belőlük.

Másolás és áthelyezés (Fenycsovek), be- és kicsomagolás (Csomagolo), rövid művelet (CsovesSzallo), törlés (CsovesTorles) és a
Beállítások kipróbálása (CsovesProba); mindegyik ugyanazt rajzolja (Jelenet). Az egész képet, az ikonokkal együtt, a videokártya adja
(CsovesGep, a Parázs gépének eszközeivel); ahol nincs használható (usable), ott a Forgószél (forgoszel.py) megy helyette. Saját
választható színe van, alapból kék csövek és sokszínű kígyók."""
import array
import functools
import math
import random
from collections import deque
from types import SimpleNamespace

from PyQt6.QtCore import QPointF, QRectF, QSize
from PyQt6.QtGui import QColor, QRegion, QVector2D, QVector3D, QVector4D

from . import orveny, parazs, porszallas, villam
from .parazs import FULL, ICON, NOISE
from .villam import ease

TRIP = 2.25                                    # legfeljebb ennyi idő alatt ér át egy kígyó (mp); ennyivel később épül az új elem
SETTLE = .75                                   # az utolsó kígyó után ennyi idő alatt csillapodik le az új elem fénye
END = TRIP + SETTLE + .4                       # a művelet vége után ennyi ideig tart még a látvány
GIVE = TRIP + SETTLE                           # ekkor már a nézet rajzolja a kész ikont
CLEAR = 1.1                                    # ekkorra tűnik el minden az elvitt fájl helyéről
BRIEF = 3.4                                    # rövid műveletnél ennyi idő alatt fogy el egy ikon
BURN = 3.3                                     # törlésnél ennyi idő alatt
GROW = 1.05                                    # ennyi idő alatt nőnek ki a csövek
FIRST = .45                                    # az első kígyó: mire kiér az ikonból, a csöve már kész
SWEEP = .47                                    # ennyi idő alatt ér végig egy kígyó az ikonon
ROWS = 38                                      # ennyi sorra bomlik egy ikon
GAP, SPACE = .035, .15                         # két sor, illetve egy csőben két kígyó legalább ennyi idővel indul egymás után
HURRY = .5                                     # a művelet végén a maradék sorok ennyi idő alatt indulnak el
BATCH, JOINTS, STEPS = 32, 22, 180             # egyszerre rajzolt kígyók; egy kígyó, illetve egy cső ennyi szakaszból áll
SPECKS = 220                                   # ennyi fénypont a csövekben és körülöttük
PERIOD = 200 * math.pi                         # ennyi idő után kezdődik elölről a videokártya órája; a hullámzás ebben egész számú
BLUE = (.03, .46, 1.)                          # az alap cső színe és a kígyóké (fényként, nem képernyőszínként)
SNAKES = ((.42, .07, 1.), (1., .05, .24), (1., .30, .03), (1., .50, .06), (.03, 1., .16), (.60, .08, 1.), (1., .09, .12))
COLOR_KEY = porszallas.STRAND_KEY              # a színe (porszallas.color_key)
# A három cső: hol lép ki az ikonból, fél vastagság, kilengés, eltolás a hullámban, elhajlás középen, mennyire van elöl, késés a kinövéskor.
# A hosszak a 140 képpont magas ikon arányaival értendők.
TUBE_SCALE = .30  # A cső, a benne futó fényszál és annak kitérése együtt vékonyodik.
TUBES = ((-.29, 13., 56., .47, 14., .80, .14), (0., 14.5, 87., .14, -22., 1.12, 0.), (.29, 13.5, 70., .31, 22., .95, .07))

# Az út: s a kilépéstől mért távolság (negatív: még a forrás ikonjában; L fölött: már a célban), oldalra a cső hullámzik.
PATH = """#version 120
uniform vec2 screen, origin, head, along, cross;             // head: a kilépés helye a főablakban; along, cross: merre visz az út, és merre oldalra
uniform float dpr, now, L, W, W2, H, H2, D, rise, kind, turns, g, phase;    // kind 0: két fájl közt; 1: nincs cél (törlés); 2: nincs forrás
uniform float land;                                          // ilyen mélyen látszik még egy kígyó a célban
uniform vec2 mouth;                                          // a cső helye a két ikon szélén
uniform vec4 swing;                                          // kilengés, eltolás, elhajlás, fél vastagság
float sm(float x) { x = clamp(x, 0., 1.); return x * x * (3. - 2. * x); }
float side(float s) {
    float u = clamp(s / L, 0., 1.), e = (kind > 1.5 ? 1. : sm(u / .24)) * (kind > .5 && kind < 1.5 ? 1. : sm((1. - u) / .24));
    float y = mix(mouth.x, mouth.y, sm(u)) + D * sm(u);
    y += e * (swing.z * sin(3.14159 * u) - swing.x * (.92 + .10 * sin(now * .8 + phase * 1.9))
              * sin(6.28318 * (turns * u - swing.y + .13 - .030 * sin(now * .62 + phase * 2.4))));
    if (kind > 1.5) y += rise * pow(1. - u, 1.5); else if (kind > .5) y += rise * pow(u, 1.5);
    return y;
}
// off: hely a csőben oldalra; row: az ikonban ebben a magasságban fut (9: végig a csőben), és még az ikonon belül kanyarodik a csőbe
vec2 spot(float s, float off, float row, float wig, float wf) {
    float d = 1.5 * g, y = side(s), slope = (side(s + d) - side(s - d)) / (2. * d), k = 1.;
    if (row < 5.) {
        if (kind < 1.5) k = sm((s + W * .55) / (W * .55));
        if (kind < .5 || kind > 1.5) k *= sm((L + W2 * .55 - s) / (W2 * .55));
        y = mix(s > L * .5 && kind != 1. ? row * H2 + D : row * H, y, k);
    }
    vec2 n = vec2(-slope, 1.) / sqrt(1. + slope * slope) * (off + wig * sin(s / (15. * g) - now * 9. + wf)) * k;
    return head + along * (s + n.x) + cross * (y + n.y);
}
vec4 place(vec2 p) { return vec4((p - origin) * dpr / screen * 2. - 1., 0., 1.); }
"""
TUBE = (PATH + """
attribute vec4 a;                                            // hol a cső mentén, melyik széle
uniform vec2 ends, reach;                                    // a cső két vége; meddig nőtt ki, és meddig húzódott be (0..1)
varying vec4 v;
void main() {
    float u = a.x, s = mix(ends.x, ends.y, u), wide = swing.w + 1.5 / dpr, d = 1.5 * g;
    vec2 way = normalize(spot(s + d, 0., 9., 0., 0.) - spot(s - d, 0., 9., 0., 0.));
    float seen = sm((reach.x - u) / .035) * sm((u - reach.y) / .05 + 1.);
    seen *= sm(u / (kind > 1.5 ? .5 : .06)) * sm((1. - u) / (kind > .5 && kind < 1.5 ? .5 : .06));
    v = vec4(a.y * wide * dpr, swing.w * dpr, s, seen);
    gl_Position = place(spot(s, 0., 9., 0., 0.) + vec2(-way.y, way.x) * a.y * wide);
}
""", """#version 120
varying vec4 v;
uniform vec3 tone;
uniform float glow, front, fat, now, g, phase;               // glow 0: az üveg teste, 1: a fénye; fat: egy egység képpontban
void main() {                                                // átlátszó cső: két éles, világos szél, közte alig látszó üveg
    float r = v.y, d = abs(v.x), body = smoothstep(r + .7, r - .7, d), x = v.x / r, f = clamp(d / r, 0., 1.);
    if (glow < .5) {
        float a = body * v.w * (.28 + .22 * f * f);
        gl_FragColor = vec4(pow(tone * .115 + .006, vec3(1. / 2.2)) * a, a);
        return;
    }
    float thin = max(.55, .62 * fat), rim = exp(-pow((d - r + .95 * thin) / thin, 2.)), wall = exp(-pow((d - r + 1.5 * fat) / (r * .24), 2.)) * body;
    float shine = exp(-pow((x + .5) / .13, 2.)) * (.6 + .4 * sin(v.z / (70. * g) - now * 1.6 + phase * 2.1)) * body;
    vec3 c = mix(tone, vec3(1.), .13) * .88 * rim + tone * (.23 * wall + .10 * body) + mix(tone, vec3(1.), .2) * .13 * shine;
    gl_FragColor = vec4(c * v.w * front, body * .42 * v.w);
}
""")
SNAKE = (PATH + """
attribute vec4 a;                                            // hányadik kígyó, hol a testén (0: a feje), melyik széle
uniform vec4 body[32], lane[32];                             // a feje helye, hossz, fél vastagság, fényerő; hely a csőben, sor, kígyózás, ütem
uniform vec3 skin[32];
varying vec4 v;
varying vec3 color;
void main() {
    int i = int(a.x + .5);
    vec4 b = body[i], l = lane[i];
    float s = b.x - b.y * a.y, d = 1.5 * g, wide = max(b.z * pow(1. - a.y, .8), .5 / dpr) + 1.5 / dpr, free = step(5., l.y);
    vec2 p = spot(s, l.x, l.y, l.z, l.w), way = normalize(spot(s + d, l.x, l.y, l.z, l.w) - spot(s - d, l.x, l.y, l.z, l.w) + along * 1e-4);
    float seen = clamp((s + mix(W + 3. * g, W * .25, free)) / (12. * g), 0., 1.) * clamp((L + mix(land, W2 * .2, free) - s) / (26. * g), 0., 1.);
    if (kind > 1.5) seen *= clamp(s / (L * .5), 0., 1.); else if (kind > .5) seen *= clamp((L - s) / (L * .5), 0., 1.);
    v = vec4(a.z * wide * dpr, (wide - 1.5 / dpr) * dpr, a.y, b.w * seen);
    color = skin[i];
    gl_Position = place(p + vec2(-way.y, way.x) * a.z * wide);
}
""", """#version 120
varying vec4 v;
varying vec3 color;
void main() {
    float x = abs(v.x) / v.y, u = v.z, edge = smoothstep(1. + .5 / v.y, .25, x) * pow(1. - u, 1.25);
    float pale = .30 * pow(1. - u, 3.2) * smoothstep(.8, 0., x);
    gl_FragColor = vec4(mix(color, vec3(1.), pale) * edge * 3.4 * v.w, .85 * edge * clamp(v.w, 0., 1.));
}
""")
HEAD = (PATH + """
attribute vec4 a;
uniform vec4 body[32], lane[32];
uniform vec3 skin[32];
varying vec4 color;
void main() {
    int i = int(a.x + .5);
    vec4 b = body[i], l = lane[i];
    float free = step(5., l.y), s = b.x;
    float seen = clamp((s + mix(W + 3. * g, W * .25, free)) / (12. * g), 0., 1.) * clamp((L + mix(land, W2 * .2, free) - s) / (26. * g), 0., 1.);
    if (kind > 1.5) seen *= clamp(s / (L * .5), 0., 1.); else if (kind > .5) seen *= clamp((L - s) / (L * .5), 0., 1.);
    color = vec4(skin[i], seen * b.w);
    gl_Position = b.w > .9 ? place(spot(s, l.x, l.y, l.z, l.w)) : vec4(2., 2., 2., 1.);         // a kis csíkoknak nincs fejük
    gl_PointSize = 6.12 * b.z * dpr;
}
""", """#version 120
varying vec4 color;
void main() {
    vec2 q = (gl_PointCoord - .5) * 6.;
    float d = dot(q, q), core = smoothstep(1.25, .75, sqrt(d)), soft = smoothstep(9., 6., d);
    gl_FragColor = vec4((mix(color.rgb, vec3(1.), .34) * core * 3.2 + color.rgb * exp(-d * .55) * 1.5 * soft) * color.a, 0.);
}
""")
# Fénypontok: a csövekben sorban futnak, körülöttük pedig néhány lassan lebeg.
SPECK = (PATH + """
attribute vec4 a, b, c;                                      // születés, élet, honnan, sebesség; oldalra, méret, fényerő, szín; cső, lebeg-e, ütem
uniform vec3 tints[8];
uniform float period;
varying vec4 color;
void main() {
    float age = now - a.x, much = b.z;
    if (age < 0.) age += period;
    gl_PointSize = 1.;
    color = vec4(0.);
    gl_Position = vec4(2., 2., 2., 1.);
    if (a.y <= 0. || age >= a.y || abs(c.x - phase) > .5) return;
    float s = a.z + a.w * age, off = b.x;
    if (c.y > .5) {
        much *= sin(3.14159 * age / a.y) * (.75 + .25 * sin(now * 9. + c.z));
        if (kind > .5) much *= clamp(1.2 - (kind > 1.5 ? 1. - s / L : s / L), 0., 1.);
    } else {
        off *= swing.w;
        much *= clamp(age / .1, 0., 1.) * clamp((L + W2 * .2 - s) / (26. * g), 0., 1.);
        if (kind > 1.5) much *= clamp(s / (L * .5), 0., 1.); else if (kind > .5) much *= clamp((L - s) / (L * .5), 0., 1.);
    }
    color = vec4(tints[int(b.w + .5)], much);
    gl_Position = place(spot(s, off, 9., 0., 0.));
    gl_PointSize = max(2.5, 6. * b.y * dpr);
}
""", HEAD[1])
# Az ikon soronként fogy és épül. mode 0: elfogy; 1: felépül; 2: ép marad, csak végigfut rajta a fény.
ROW = """varying vec2 uv;
uniform sampler2D pic;
uniform vec4 box;
uniform vec2 start, along, cross;                            // start: a látható rész sarka, ahonnan a sorok indulnak (képpont)
uniform float mode, heat, rim, veil, wide, high, unit, rows, now;            // unit: egy egység képpontban
uniform vec4 row[40];                                        // meddig ért a sor a forrásban és a célban; mennyire fénylik még utána
uniform vec3 hue[40];
void take(out vec4 c, out vec4 r, out vec3 col, out vec2 p) {
    c = texture2D(pic, uv);
    vec2 d = box.xy + uv * box.zw - start;
    p = vec2(dot(d, along), dot(d, cross)) / unit;
    float x = clamp((p.y + .9 * sin(p.x * .035 + 1.)) / high, 0., .9999) * rows;
    int k = int(clamp(floor(x + .30 * sin(x * 2.1 + 1.)), 0., rows - 1.));      // nem egyforma magasak
    r = row[k];
    col = hue[k];
}
"""
BODY = NOISE + ROW + """
void main() {
    vec4 c, r;
    vec3 col;
    vec2 p;
    take(c, r, col, p);
    float a = c.a;
    vec3 rgb = c.rgb;
    if (a < .004) discard;
    if (mode < .5) {
        float d = p.x - r.x;
        a *= smoothstep(-1.5, 1.5, d);
        rgb = mix(rgb, rgb * .62 + pow(col, vec3(1. / 2.2)) * .3, exp(-max(d, 0.) / 9.));
    } else if (mode < 1.5) {
        float d = r.y - p.x;
        a *= smoothstep(-1.5, 1.5, d);
        rgb = mix(rgb, vec3(.12, .23, .36), clamp(.85 * max(exp(-max(d, 0.) / 26.), r.w * .75), 0., .9) * heat);
    }
    a *= veil;
    gl_FragColor = vec4(rgb * a, a);
}
"""
LIGHT = NOISE + ROW + """
uniform vec3 tone;
float solid(vec2 at) { return smoothstep(.35, .80, texture2D(pic, at).a) * step(0., at.x) * step(at.x, 1.) * step(0., at.y) * step(at.y, 1.); }
void main() {
    vec4 c, r;
    vec3 col, e;
    vec2 p, w = max(1.4, 1.9 * unit) / box.zw;
    take(c, r, col, p);
    float full = solid(uv), near = min(min(solid(uv + vec2(w.x, 0.)), solid(uv - vec2(w.x, 0.))), min(solid(uv + vec2(0., w.y)), solid(uv - vec2(0., w.y))));
    near = min(near, min(min(solid(uv + w * .7), solid(uv - w * .7)), min(solid(uv + w * vec2(.7, -.7)), solid(uv + w * vec2(-.7, .7)))));
    float grain = .7 + .6 * vn(vec2(p.x / 5. - now * 26., p.y * .9));
    if (mode < .5) {
        float d = p.x - r.x;
        e = (col * 2.6 + .30) * exp(-pow(d / 4., 2.)) + mix(col, tone, .4) * .55 * exp(-max(d, 0.) / 20.) * step(0., d);
        e += tone * .85 * grain * r.z * smoothstep(1., -6., d) * (.35 + .65 * smoothstep(0., 1., p.x / wide));
    } else if (mode < 1.5) {
        float d = r.y - p.x, done = smoothstep(-1.5, 1.5, d);
        e = (col * 2.6 + .30) * exp(-pow(d / 4., 2.)) + done * (mix(col, tone, .35) * .95 * exp(-max(d, 0.) / 30.) + tone * .75 * grain * r.w);
    } else {
        float d = r.x - p.x, done = smoothstep(-1.5, 1.5, d);
        e = (col * 1.3 + .25) * exp(-pow(d / 5., 2.)) + done * (mix(col, tone, .5) * .55 * exp(-max(d, 0.) / 24.) + tone * .22 * grain * r.z);
    }
    e *= full * heat;
    e += tone * full * (1. - near) * .95 * rim * (.7 + .5 * vn(p / 26. - vec2(now * 1.5, 0.)));
    gl_FragColor = vec4(e * veil, 0.);
}
"""


# ---------------------------------------------------------------- a színek
def _light(color):
    """Egy képernyőszín fényként, teljes erővel; a sötét szín is világít, a fekete fehér lesz."""
    parts = [q ** 2.2 for q in (color.redF(), color.greenF(), color.blueF())]
    most = max(parts)
    return tuple(q / most for q in parts) if most > .002 else (1., 1., 1.)


def _pale(color, k):
    return tuple(q + (1. - q) * k for q in color)


@functools.lru_cache(16)
def _colors(names):
    if not names:
        return (BLUE,), SNAKES
    lights = tuple(_light(QColor(name)) for name in names[:8])
    if len(lights) > 3:                                      # szivárvány: minden cső más színű, és minden kígyó is
        return lights, lights
    return lights[:1], (*lights, *(_pale(one, .4) for one in lights), _pale(lights[0], .7))


def colors_of(shades):
    """(a csövek színei, a kígyók színei) a választott árnyalatokhoz; nélkülük kék csövek és sokszínű kígyók."""
    return _colors(tuple(QColor(c).name() for c in shades))


# ---------------------------------------------------------------- a videokártya
class CsovesGep(parazs.ParazsGep):
    """image(zone, items): a zone (főablakbeli hely) képe. Egy elem (Jelenet.step): icons (az ikonok és a soraik), tubes (a csövek és a
    bennük járó kígyók), specks (a fénypontok táblája), road (Ut), row, hue (a sorok állása és színe), now, tints."""

    def _load(self):
        self._compile((("body", (ICON, BODY)), ("light", (ICON, LIGHT)), ("tube", TUBE), ("snake", SNAKE), ("head", HEAD), ("speck", SPECK),
                       ("down", (FULL, parazs.DOWN)), ("up", (FULL, parazs.UP)), ("last", (FULL, parazs.LAST))))
        self._buffer("square", array.array("f", (0, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0)), 4)
        self._buffer("band", array.array("f", [q for n in range(STEPS) for m, one in ((n, -1), (n, 1), (n + 1, -1), (n + 1, -1), (n, 1), (n + 1, 1))
                                               for q in (m / STEPS, one, 0, 0)]), 4)
        self._buffer("snakes", array.array("f", [q for i in range(BATCH) for n in range(JOINTS)
                                                 for m, one in ((n, -1), (n, 1), (n + 1, -1), (n + 1, -1), (n, 1), (n + 1, 1))
                                                 for q in (i, m / JOINTS, one, 0)]), 4)
        self._buffer("grains", array.array("f", [q for i in range(BATCH) for q in (i, 0, 0, 0)]), 4)
        self.tables, self.light, self.chain, self.fires, self.was = {}, None, [], [None, None], None
        self._sheet(QSize(8, 8))                             # ha a kártya nem tud ilyen képre rajzolni, itt derüljön ki

    def _tidy(self, items):
        wanted = {icon.pix.cacheKey() for item in items for icon in item.icons}
        for key in [one for one in self.pictures if one not in wanted]:
            texture = self.pictures.pop(key)
            self.textures.remove(texture)
            texture.destroy()

    def _specks(self, item, values):
        """A cső fénypontjai; a tábla képkockánként egyszer megy föl."""
        program = self._start("speck", None, {**values, "period": PERIOD}, item.tints)
        held, width, count = self.buffers["speck"]
        held.bind()
        places = [program.attributeLocation(key) for key in "abc"]
        for n, at in enumerate(places):
            program.enableAttributeArray(at)
            program.setAttributeBuffer(at, 0x1406, 16 * n, 4, 4 * width)
        self.gl.glDrawArrays(0, 0, count)
        for at in places:
            program.disableAttributeArray(at)
        held.release()

    def _crowd(self, snakes, values):
        """A cső kígyói: előbb a testük, amely takarja a cső fényét, aztán a fejük."""
        gl = self.gl
        for n in range(0, len(snakes), BATCH):
            some = snakes[n:n + BATCH]
            lists = ("body", [QVector4D(*one[0]) for one in some]), ("lane", [QVector4D(*one[1]) for one in some]), ("skin", [QVector3D(*one[2]) for one in some])
            for name, table, each, add in (("snake", "snakes", 6 * JOINTS, 0x0303), ("head", "grains", 1, 1)):
                gl.glBlendFunc(1, add)
                program = self._start(name, None, values)
                for key, value in lists:
                    self._many(program, key, value)
                self._draw(program, table, each * len(some))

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
            looks, pipes = [], []
            for item in items:
                road, tone = item.road, QVector3D(*item.tone)
                ways = {"along": QVector2D(*road.along), "cross": QVector2D(*road.cross)}
                for icon in item.icons:
                    corner, wide, high = road.corner(icon.seen)
                    look = {"pic": self._picture(icon.pix).textureId(), "screen": screen, "tone": tone, "now": item.now, **ways,
                            "box": QVector4D((icon.box.x() - zone.x()) * dpr, (icon.box.y() - zone.y()) * dpr, icon.box.width() * dpr, icon.box.height() * dpr),
                            "start": QVector2D((corner.x() - zone.x()) * dpr, (corner.y() - zone.y()) * dpr), "mode": float(icon.mode), "heat": float(icon.heat),
                            "rim": float(icon.rim), "veil": float(icon.veil), "wide": wide / icon.unit, "high": high / icon.unit, "unit": icon.unit * dpr,
                            "rows": float(len(item.row))}
                    looks.append((look, item))
                base = {"screen": screen, "origin": origin, "head": QVector2D(road.head), "dpr": dpr, "now": item.now, "fat": road.g * dpr, **ways,
                        **{key: float(getattr(road, key)) for key in ("L", "W", "W2", "H", "H2", "D", "rise", "kind", "turns", "g")}}
                for tube in item.tubes:
                    pipes.append((tube, item, {**base, "mouth": QVector2D(*tube.mouth), "swing": QVector4D(*tube.swing), "phase": float(tube.n), "land": item.land},
                                  {"ends": QVector2D(*road.ends), "reach": QVector2D(tube.grown, tube.drawn), "front": float(tube.front),
                                   "tone": QVector3D(*tube.tone)}))
            # a fény: a csövek hátulról előre, bennük a pontok és a kígyók, aztán az ikonok fénye
            self.light.bind()
            gl.glClear(0x4000)
            gl.glEnable(0x0BE2)
            uploaded = None
            for tube, item, values, own in pipes:
                gl.glBlendFunc(1, 0x0303)
                if tube.drawn < 1:
                    self._draw(self._start("tube", self.light, {**values, **own, "glow": 1.}), "band")
                if uploaded is not item:
                    self._buffer("speck", item.specks, 12)
                    uploaded = item
                gl.glBlendFunc(1, 1)
                self._specks(item, values)
                self._crowd(tube.snakes, values)
            gl.glBlendFunc(1, 1)
            for look, item in looks:
                if look["veil"] > 0 and (look["heat"] > .002 or look["rim"] > .002):
                    self._icon("light", self.light, look, item)
            gl.glDisable(0x0BE2)
            bloom = self._bloom()
            # a csövek üvege, fölötte az ikonok, legfelül a fény
            rim = QVector2D(*(min(.2, 48 * dpr / one) for one in (self.size.width(), self.size.height())))
            self.frame.bind()
            gl.glClear(0x4000)
            gl.glEnable(0x0BE2)
            gl.glBlendFunc(1, 0x0303)
            for tube, _item, values, own in pipes:
                if tube.drawn < 1:
                    self._draw(self._start("tube", self.frame, {**values, **own, "glow": 0.}), "band")
            for look, item in looks:
                if look["veil"] > 0:
                    self._icon("body", self.frame, look, item)
            self._whole("last", self.frame, {"light": self.light.texture(), "bloom": bloom.texture(), "rim": rim})
            image = self.frame.toImage(False)
            self.frame.release()
        finally:
            self.context.doneCurrent()
        image.setDevicePixelRatio(self.dpr)
        return image

    def _icon(self, name, into, look, item):
        program = self._start(name, into, look)
        self._many(program, "row", [QVector4D(*one) for one in item.row])
        self._many(program, "hue", [QVector3D(*one) for one in item.hue])
        self._draw(program, "square")


class CsovesKep(porszallas.CsoKep):
    def make(self, dpr):
        return CsovesGep(dpr)

    def draw(self, zone, dpr, items) -> bool:
        """A Reteg a szálló ikonokat adja át (CsovesSzallo). Ha közben elmegy a videokártya, onnantól a Forgószél megy helyette."""
        was = self.on
        if was and not super().draw(zone, dpr, [one.item() if isinstance(one, CsovesSzallo) else one for one in items]):
            _USABLE[:] = [False]
        return self.on


_USABLE = []


def usable() -> bool:
    """Van-e videokártya, amely ezt ki tudja rajzolni. Csak egyszer nézi meg."""
    return porszallas.works(_USABLE, CsovesGep)


# ---------------------------------------------------------------- egy fájl útja
class Ut:
    """Merre mennek a csövek a két ikon (a látható részük) között. Egymás mellett vízszintesen, egymás alatt függőlegesen; ha nincs cél
    (törlés), fölfelé elhalványulnak, ha nincs forrás, a semmiből jönnek. room: a hely, amin belül ilyenkor el kell férniük."""

    def __init__(self, src, dst, room=None):
        one = src if src is not None else dst
        self.kind = 0 if src is not None and dst is not None else 1 if dst is None else 2
        flat, way = True, 1
        if self.kind == 0:
            far = dst.center() - src.center()
            flat = abs(far.x()) - (src.width() + dst.width()) / 2 >= abs(far.y()) - (src.height() + dst.height()) / 2
            way = 1 if (far.x() if flat else far.y()) >= 0 else -1
        self.along, self.cross = ((way, 0), (0, 1)) if flat else ((0, way), (1, 0))
        high = max(12., one.height() if flat else one.width())
        self.unit, self.g = max(.2, high / 140), max(36., high) / 140                              # az ikoné, illetve a csöveké (listanézetben sem hajszálak)
        self.rise = 0.
        if self.kind:
            long, up = 860 * self.g, 185 * self.g
            left, right = (one.left() - room.left(), room.right() - one.right()) if room is not None else (one.left(), 1e9)
            want = right if self.kind == 1 else left         # a törölt fájlból jobbra mennek, a semmiből balról jönnek, ha arra van hely
            if want < long and (left if self.kind == 1 else right) > want:
                self.along, want = (-1, 0), left if self.kind == 1 else right
            long = max(240 * self.g, min(long, want))
            top = one.center().y() - (room.top() if room is not None else 0)
            self.rise = up if top < up + 90 * self.g else -up
        self.W, self.H = self._size(src) if src is not None else (0., high)
        self.W2, self.H2 = self._size(dst) if dst is not None else (0., high)
        if self.kind == 0:
            self.head = self._edge(src, 1)
            gap = self._edge(dst, -1) - self.head
            self.L, self.D = max(4., gap.x() * self.along[0] + gap.y() * self.along[1]), gap.x() * self.cross[0] + gap.y() * self.cross[1]
        else:
            self.L, self.D = long, 0.
            self.head = self._edge(src, 1) if self.kind == 1 else self._edge(dst, -1) - QPointF(self.along[0] * long, 0)
        self.length = self.L
        far = self.L / (1007 * self.g)                       # a bemutató útjához képest
        self.turns = max(.5, min(2.6, 1.52 * math.sqrt(far)))
        self.much = max(.22, min(1., self.L / (448 * self.g)))                                     # rövid úton kisebbet hullámzik
        self.ends = -self.W * .5, self.L + self.W2 * .5
        go = max(.45, min(1.31, 1.31 * math.sqrt(far))) if self.kind == 0 else 1.3                 # ennyi ideig van egy kígyó a csőben
        first, last = 0. if self.kind == 2 else SWEEP, 0. if self.kind == 1 else SWEEP
        self.first, self.trip = first, first + go + last
        # a kígyó helye az idő szerint: az ikonban lassabb, a csőben száguld (törés nélküli görbe a négy ponton át)
        spots = [(0., -self.W - 14 * self.unit), (first, 0.), (first + go, self.L), (self.trip, self.L + self.W2 + 22 * self.unit)]
        self.spots = [one for n, one in enumerate(spots) if not (self.kind == 2 and n == 0 or self.kind == 1 and n == 3)]
        rates = [(b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(self.spots, self.spots[1:])]
        self.pace = [rates[0], *(2 * a * b / (a + b) for a, b in zip(rates, rates[1:])), rates[-1]]
        self.fast = max(rates)

    def _size(self, box):
        w, h = box.width(), box.height()
        return (w, h) if self.along[0] else (h, w)

    def _edge(self, box, one):
        """A doboz szélének közepe az úton előre (1) vagy hátrafelé (-1)."""
        x, y = self.along
        return QPointF(box.center().x() + one * x * box.width() / 2, box.center().y() + one * y * box.height() / 2)

    def corner(self, box):
        """Az ikon sarka, ahonnan a sorai indulnak, a hossza az út mentén és keresztben."""
        x, y = self.along
        return (QPointF(box.right() if x < 0 else box.left(), box.bottom() if y < 0 else box.top()), *self._size(box))

    def at(self, age):
        """Hol jár az a kígyó, amelyik ennyi ideje indult."""
        spots, pace = self.spots, self.pace
        n = 0
        while n < len(spots) - 2 and age > spots[n + 1][0]:
            n += 1
        (a, p), (b, q) = spots[n], spots[n + 1]
        if age >= b:
            return q + pace[n + 1] * (age - b)
        t, h = max(0., (age - a) / (b - a)), b - a
        return (p * (1 + 2 * t) + h * pace[n] * t) * (1 - t) ** 2 + (q * (3 - 2 * t) - h * pace[n + 1] * (1 - t)) * t * t

    def region(self, _girth=1.):
        g, (x, y) = self.g, self.along
        a, b = -self.W - 46 * g, self.L + self.W2 + 46 * g
        low, high = min(0., self.D, self.rise) - max(self.H, self.H2) / 2 - 155 * g * max(.45, self.much), max(0., self.D, self.rise) + max(self.H, self.H2) / 2 + 155 * g * max(.45, self.much)
        one = QPointF(self.head.x() + x * a + self.cross[0] * low, self.head.y() + y * a + self.cross[1] * low)
        two = QPointF(self.head.x() + x * b + self.cross[0] * high, self.head.y() + y * b + self.cross[1] * high)
        return QRegion(QRectF(one, two).normalized().toAlignedRect())


class Jelenet:
    """Egy forrás, a csövei és az új elem. keep: a forrás ép marad; main: ő rajzolja az épülő elemet (sok forrásnál csak az első); many: hány
    ilyen fut egyszerre, több mellett kevesebb a cső; room: ezen belül maradnak a csövek, ha nincs forrás vagy cél. A step minden
    képkockánál egyszer hívandó, az eredményéből a CsovesGep rajzol; a paint azért van, mert a közös rétegek (villam.py) hívják."""

    def __init__(self, seed, keep, main=True, many=1, shades=(), room=None):
        rnd = self.rnd = random.Random(seed)
        self.keep, self.main, self.room, self.much = keep, main, room, 1. / max(1, many) ** .7
        tones, self.tints = colors_of(shades)
        self.tints = list(self.tints)
        shift = rnd.randrange(8) if len(tones) > 1 else 0
        count = 3 if many == 1 else 2 if many == 2 else 1
        places = {3: (-.29, 0., .29), 2: (-.2, .2), 1: (0.,)}[count]
        kinds = {3: (0, 1, 2), 2: (0, 1), 1: (1,)}[count]
        self.tubes = [SimpleNamespace(n=n, place=at, wide=wide * TUBE_SCALE, amp=amp, lag=lag + (0. if many == 1 else rnd.uniform(-.08, .08)), bend=bend, front=front, late=late, last=-1.,
                                      tone=tones[(shift + 3 * n) % len(tones)])
                      for n, (at, (_place, wide, amp, lag, bend, front, late)) in enumerate(zip(places, (TUBES[k] for k in kinds)))]
        self.rows, self.left, self.gone = [], [], 0
        self.next, self.hurried = 0., False                  # mikor indulhat a következő sor
        self.snakes, self.specks, self.slot = deque(), array.array("f", (0.,) * 12) * SPECKS, 0
        self.rest, self.last, self.t, self.now = {}, 0., 0., None

    def _split(self, high):
        """Az ikon sorai és az indulásuk rendje: felváltva jutnak a csövekbe, mindegyikébe föntről lefelé. Ha csak egy cső van, akkor is
        három helyen fogy az ikon, és mindegyik forrásnál más sorrendben, hogy a célnál ne egy pontban gyűljön a fény."""
        rnd, count = self.rnd, max(8, min(ROWS, round(high)))
        for n in range(count):
            at = (n + .5) / count - .5
            tube = min(self.tubes, key=lambda one: abs(one.place - at)).n
            self.rows.append(SimpleNamespace(n=n, at=at, tube=tube, go=None, snake=None, color=rnd.choice(self.tints)))
        order, parts, alone = [], len(self.tubes), len(self.tubes) == 1
        if alone:
            parts = 3
        turn, way = (rnd.randrange(parts), rnd.choice((-1, 1))) if alone else (0, 1)
        for part in range(parts):
            own = [row for row in self.rows if (min(parts - 1, int((row.at + .5) * parts)) if alone else row.tube) == part]
            own.sort(key=lambda row: way * row.at + rnd.uniform(0, .1))
            order += [((n + (part + turn) % parts / parts) / len(own), row.n, row) for n, row in enumerate(own)]
        self.left = [row for _when, _n, row in sorted(order, key=lambda one: one[:2])]

    def _due(self, name, rate, dt) -> range:
        """Ennyi új jut erre a képkockára, ha másodpercenként rate kell."""
        n = self.rest.get(name, 0.) + rate * dt * self.much
        self.rest[name] = n - int(n)
        return range(int(n))

    def step(self, t, src, dst, shown, since=-1., flow=True, left=True, right=True, veil=1.):
        """t: az eltelt idő; src, dst: (hely, kép) vagy None; shown: ennyi van kész (0..1); since: ennyi ideje kész (-1: még nem);
        flow: megy-e; left, right: látszik-e a két ikon; veil: ennyire látszik a végén a kész ikon."""
        dt, self.last, self.t = max(0., min(.1, t - self.last)), t, t
        here, there = (villam.solid(*one) if one is not None else None for one in (src, dst))
        road = Ut(here, there, self.room)
        if not self.rows:
            self._split(road.H)
        self._launch(t, shown, since, flow)
        if dt > 0 and flow and since < 0 and t >= FIRST and shown < .995:
            self._spawn(road, dt)
        f = self.now = SimpleNamespace(t=t, shown=shown, since=since, road=road, icons=[], coming=0.)
        row, landed = [], 0.
        for one in self.rows:
            if one.go is None or t < one.go:
                row.append((-60., -60., 0., 1.))
                continue
            age = t - one.go
            s = road.at(age)
            front, after = (s + road.W) / road.unit, math.exp(-max(0., age - road.first) / .35)
            over = (s - road.L) / road.unit if age < road.trip else 1e4
            landed += max(0., min(1., (s - road.L) / max(1., road.W2))) if dst is not None else 0.
            row.append((front if s < 8 * road.unit else 1e4, over if s > road.L - 40 * road.unit else -60., after,
                        1. if age < road.trip else math.exp((road.trip - age) / .55)))
        f.coming = landed / len(self.rows)
        begin = ease((t - .1) / .6)
        if src is not None and left:
            fade = 1. - ease((since + .3) / .8) if since >= 0 else 1.
            f.icons.append(SimpleNamespace(pix=src[1], box=QRectF(src[0]), seen=here, unit=road.unit, mode=2 if self.keep else 0, heat=1., rim=begin * fade * (.75 if self.keep else 1.),
                                           veil=veil if self.keep else 1. - ease((since - .8) / .3)))
        if dst is not None and right and self.main:
            calm = 1. - ease((since - road.trip) / SETTLE)
            f.icons.append(SimpleNamespace(pix=dst[1], box=QRectF(dst[0]), seen=there, unit=max(.2, road.H2 / 140), mode=1, heat=calm, rim=ease((t - .75) / .7) * calm, veil=veil))
        snakes = self._crawl(road, t)
        tubes = []
        for tube in self.tubes:
            reach = max(0., min(1.05, 1.35 * (t - .05) / GROW - tube.late))
            drawn, k, g = self._drawn(road, t, tube.n) if since >= 0 else 0., road.much, road.g
            tail = 1.7 if road.kind else 1.
            base = max(road.H, 27.) * tube.place, max(road.H2, 27.) * tube.place
            mouth = (base[0] * (tail if road.kind == 2 else 1.), base[1] * (tail if road.kind == 1 else 1.))
            tubes.append(SimpleNamespace(n=tube.n, mouth=mouth, swing=(tube.amp * g * k, tube.lag, tube.bend * g * k, tube.wide * g), front=tube.front, tone=tube.tone,
                                         grown=reach, drawn=drawn, snakes=snakes[tube.n]))
        tubes.sort(key=lambda one: one.front)
        box, goal = ((src or dst)[0], (dst or src)[0])
        return SimpleNamespace(road=road, girth=1., src=QRectF(box).toAlignedRect(), dst=QRectF(goal).toAlignedRect(), icons=f.icons, tubes=tubes, specks=self.specks,
                               land=road.W2 + 8 * road.g if self.main else .4 * road.W2, row=row, hue=[one.color for one in self.rows], tone=self.tubes[0].tone, tints=self.tints, now=t % PERIOD, dt=dt, trip=road.trip, done=0.)

    def _launch(self, t, shown, since, flow):
        """A kész résznek megfelelő sorok elindulnak. Ami egyszerre lenne esedékes, sorban egymás után, hogy a kígyók ne torlódjanak
        össze; ha a sorok sűrűn jönnek, nem mindegyiknek jut külön kígyó."""
        if since < 0 and (not flow or t < FIRST):
            return
        want = len(self.rows) if since >= 0 or shown > .995 else int(shown * len(self.rows) + .5)
        fresh, rnd = self.left[:max(0, want - self.gone)], self.rnd
        del self.left[:len(fresh)]
        for row in fresh:
            row.go = self.next = max(t, self.next + GAP)
            tube = self.tubes[row.tube]
            if row.go - tube.last >= SPACE:
                wide, tube.last = tube.wide, row.go
                row.snake = SimpleNamespace(go=row.go, tube=row.tube, row=row.at, off=rnd.uniform(-.1, .1) * wide, long=rnd.uniform(105, 175),
                                            wide=wide * rnd.uniform(.38, .50), power=1., wig=.24 * wide, wf=rnd.uniform(0, 6.283), color=row.color)
                self.snakes.append(row.snake)
            self.gone += 1
        if since >= 0 and not self.hurried:                  # a maradék is férjen bele a hátralévő időbe
            self.hurried = True
            late = [row for row in self.rows if row.go is not None and row.go > t]
            k = min(1., HURRY / max(.01, self.next - t))
            for row in late:
                row.go = t + (row.go - t) * k
                if row.snake is not None:
                    row.snake.go = row.go

    def _spawn(self, road, dt):
        """A kis csíkok és fénypontok a csövekben, néhány további kígyó, és a csövek körül lebegő pontok."""
        rnd, t = self.rnd, self.t
        lead = road.first * .8                               # már az ikon szélénél járnak
        for name, rate in (("dash", 34), ("snake", 1.2)):
            for _ in self._due(name, rate, dt):
                tube, big = rnd.choice(self.tubes), name == "snake"
                off = rnd.uniform(-.1, .1) if big else rnd.choice((-1, 1)) * rnd.uniform(.22, .58)
                self.snakes.append(SimpleNamespace(
                    go=t - lead, tube=tube.n, row=9., off=off * tube.wide, long=rnd.uniform(90, 170) if big else rnd.uniform(12, 46),
                    wide=tube.wide * rnd.uniform(.36, .50) if big else max(.8, min(2., tube.wide * rnd.uniform(.10, .17))), power=.95 if big else rnd.uniform(.35, .8),
                    wig=.24 * tube.wide if big else 0., wf=rnd.uniform(0, 6.283), color=rnd.choice(self.tints)))
        pace, start = road.L / max(.2, road.trip - 2 * SWEEP * (road.kind == 0) - SWEEP * (road.kind > 0)), -.2 * road.W
        colors = min(8, len(self.tints))
        for _ in self._due("bead", 64, dt):
            self._speck(t, (road.L + .4 * max(road.W, road.W2)) / pace, start, pace, rnd.uniform(-.35, .35), rnd.uniform(.45, .8) * road.g, rnd.uniform(.17, .44),
                        rnd.randrange(colors), rnd.choice(self.tubes).n, 0., 0.)
        for _ in self._due("dust", 13, dt):
            self._speck(t, rnd.uniform(1., 2.2), rnd.uniform(.05, .95) * road.L, rnd.uniform(8, 36) * road.g, rnd.choice((-1, 1)) * rnd.uniform(18, 95) * road.g * road.much,
                        rnd.uniform(.6, 1.2) * road.g, .5, rnd.randrange(colors), rnd.choice(self.tubes).n, 1., rnd.uniform(0, 6.283))

    def _speck(self, born, life, start, pace, off, size, power, color, tube, free, wf):
        at, self.slot = 12 * self.slot, (self.slot + 1) % SPECKS
        self.specks[at:at + 12] = array.array("f", (born % PERIOD, life, start, pace, off, size, power, float(color), float(tube), free, wf, 0.))

    def _crawl(self, road, t):
        """A csövenként élő kígyók a videokártyának: (test, hely a csőben, szín). Amelyik átért, azt elengedi."""
        out, g, end = {tube.n: [] for tube in self.tubes}, road.g, road.L + (road.W2 + 8 * road.unit if road.kind != 1 else 0.)
        for _ in range(len(self.snakes)):
            one = self.snakes.popleft()
            age = t - one.go
            s = road.at(age) if age > 0 else 0.
            slow = max(0., min(1., (road.at(age + .02) - s) / .02 / road.fast)) if age > 0 else 0.
            long = min(one.long * g, .5 * road.L + 30 * g) * (.45 + .55 * slow)
            if s - long > end:
                continue
            self.snakes.append(one)
            if age > 0:
                front = .55 + .45 * min(1., self.tubes[one.tube].front)
                fade = min(1., (t - one.go - (road.first * .8 if one.row > 5 else 0.)) / .1 + .1)
                out[one.tube].append(((s, long, one.wide * g, one.power * fade if one.power > .9 and fade >= 1 else one.power * front * fade),
                                      (one.off * g, one.row, one.wig * g, one.wf), one.color))
        return out

    def _drawn(self, road, t, tube) -> float:
        """Meddig húzódott be a cső (0..1): mindig az utolsó kígyója mögött jár."""
        last = max((one.go for one in self.rows if one.tube == tube and one.go is not None), default=t)
        last = max([last, *(one.go for one in self.snakes if one.tube == tube)])
        age = t - last
        rear = road.at(age) + 620 * road.g * max(0., age - road.trip) - min(200 * road.g, .5 * road.L + 50 * road.g)
        a, b = road.ends
        return max(0., min(1.05, (rear - a) / max(1., b - a)))

    def paint(self, _p):
        """Az ikonokat is a videokártya rajzolja, ide nem marad semmi."""


# ---------------------------------------------------------------- a műveletek
class Fenycsovek(villam.Villam):
    """Hosszú művelet: a sorok a valódi haladást mutatják. Az úton lévő ikonokat ez rajzolja, a nézetek addig csak a nevüket (bare)."""
    CLEAR = CLEAR

    @staticmethod
    def screen():
        return CsovesKep(True)

    @staticmethod
    def times():
        return END, GIVE

    def scene(self, n, many):
        return Jelenet(self.seed + n, self.left is None, not n, many, self.shades, QRectF(self.parentWidget().rect()))


class Csomagolo(Fenycsovek):
    """Be- és kicsomagolás: minden forrásból csövek vezetnek a készülő elembe. A források épek maradnak."""

    def __init__(self, owner, sources, target, there=None):
        super().__init__(owner, sources[0], target, False, sources, there)


class CsovesSzallo(parazs.ParazsSzallo):
    """Rövid művelet: ugyanez magától lefut (src nélkül a semmiből jönnek a csövek)."""
    PACE = (BRIEF + END) / porszallas.LONG
    FREE = (BRIEF + CLEAR) / (BRIEF + END)                   # ekkor csúszhatnak a többiek a megüresedett helyre

    @staticmethod
    def screen():
        return CsovesKep(True)

    @staticmethod
    def times():
        return BRIEF, END

    def make(self):
        return Jelenet(self.seed, self.keep, self.main, self.many, self.shades)

    @staticmethod
    def road(src, dst, _u):
        return Ut(src, dst)


class CsovesTorles(parazs.ParazsTorles):
    """Végleges törlés: a kígyók ugyanúgy elviszik a sorokat, de a csövek fölfelé ívelnek, és velük együtt elhalványulnak."""
    LINGER = 1.3                                             # a csövek még ennyi ideig húzódnak be
    screen = staticmethod(lambda: CsovesKep(True))

    @staticmethod
    def times():
        return BURN, CLEAR

    def scene(self, seed, many):
        return Jelenet(seed, False, False, many, self.shades, QRectF(self.parentWidget().rect()))

    def road(self, box):
        return Ut(QRectF(box), None, QRectF(self.parentWidget().rect()))


class CsovesProba(villam.VillamProba):
    """Kipróbálás a Beállításokból; csomagoláskor három mintafájlból készül egy archívum."""
    KIND = CsovesSzallo


MASOLAS, CSOMAGOLAS, TORLES, PROBA, SZALLO = Fenycsovek, Csomagolo, CsovesTorles, CsovesProba, CsovesSzallo
reaches = orveny.reaches
