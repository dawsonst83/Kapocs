"""Épülő homok: induláskor a Kezdőlap jobbról érkező homokból épül fel (a prizma.py kilencedik effektje).

Csak az a homok repül, amelyik a képet rakja össze. Minden szem a képernyő jobb széle mögül indul, a maga tempójában,
egy közös, hullámzó szélben, és a saját képpontjára ül le. A kártyák a helyükön, jobbról balra, csipkés szélben épülnek,
egymásba csúszva; kártya alakban semmi nem mozog. A frissen leért homok színes, egy másodperc alatt simul ki belőle a
kártya. A szemek helyét a videokártya számolja (Epites); ha nincs használható, a RajzoltEpites kevés, nagy szemmel
ugyanezt mutatja. Minden helyzet az eltelt időből számolódik; az u a törlés (szelfujas) ideje, csak 1-től 0-ig megy."""
import array
import math
import random
import time

from PyQt6.QtCore import QPointF, QRect, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QVector2D, QVector4D

from .homokfuvas import Homok, RajzoltHomok, _split, pixels
from .szelfujas import GONE, SAND, SILK, START, main_color

ALL = 700000                                   # ennél több szem egy kártyához nem kell
DENSE = 2.2                                    # képpontonként ennyi szem
SLOW = 9.5                                     # a leglassabb szem ennyi mp-ig van úton (a legfürgébb 1,7-ig)
SCATTER = .14                                  # a kártya első csíkja ennyire szétszórva gyűlik össze
NORMAL = 30                                    # ekkora hosszhoz vannak az idők megadva, mp
TALL = 1440                                    # és ilyen magas képernyőhöz a hullámok
LATE = .011                                    # ha a képek sorra ennél lassabbak (mp), ritkul a homok
DRAWN = 5000                                   # a processzorral rajzolt szemek száma

COMMON = """#version 120
uniform vec2 screen;
uniform vec4 box;                     // a kártya: x, y, szélesség, magasság képpontban
uniform float u, seed, reach, high, unit, grain, pale;  // reach, high: a szél hossza, a hullámai; pale: 1 világos háttéren
uniform vec4 silk[6];
const float START = %f, GONE = %f, SCATTER = %f, SLOW = %f;
float hash(vec2 p, float n) {
    vec3 q = fract(vec3(p.xyx) * vec3(.1031, .1030, .0973) + n * .1379 + seed);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}
float mixed(float n, float k, float a, float b) { return mix(a, b, hash(vec2(n, 5.), k)); }
float soft(float x) { x = clamp(x, 0., 1.); return x * x * (3. - 2. * x); }
vec3 shade(vec3 c) {                  // a pasztell homok világos háttéren elveszne: ott sötétebb és élénkebb
    c = min(c, 1.);
    return mix(c, clamp(mix(vec3(dot(c, vec3(.3, .59, .11))), c, 2.1) * .76, 0., 1.), pale);
}
vec4 place(vec2 at) { return vec4(at / screen * 2. - 1., 0., 1.); }
float when(vec2 part, vec2 cell) {    // mikor ér a helyére az itteni szem: jobbról balra, csipkés szélben
    float noise = (hash(cell, 1.) + hash(cell, 2.) + hash(cell, 3.) - 1.5) * .09;
    float ragged = .05 * sin(part.y * 11. + 1. + seed * 30.) + .03 * sin(part.y * 27. + seed * 50.) + noise;
    // az első csík lassan, helyben gyűlik össze, és a csipke kilógó csúcsai se egyszerre érjenek le
    float left = clamp((1.09 - mix(part.x + ragged, hash(cell, 21.), SCATTER)) / 1.18, 0., 1.);
    return START + (GONE - START) * (1. - mix(left, sqrt(left), .22));
}
vec2 span(float n) {                  // egy színsáv felső és alsó széle a kártyán
    float middle = .14 + .72 * (n + .5) / 6.;
    return vec2(middle - mixed(n, 1., .12, .34), middle + mixed(n, 2., .12, .34));
}
float wave(float n, float s, float f) {   // a sáv magassága képpontban, a kártya tetejétől
    vec2 edge = span(n);
    float grow = pow(max(s, 0.), .75) * (.45 + .9 * u), sum = mixed(n, 3., -.32, .26) * s * s * (.5 + u);
    sum += mixed(n, 4., .12, .24) * 1.5 * grow * sin(6.283 * mixed(n, 5., .6, 1.) * s - mixed(n, 6., 2., 3.4) * 2.2 * u + mixed(n, 7., 0., 6.3) + mixed(n, 8., .6, 1.7) * f * (.4 + s));
    sum += mixed(n, 9., .06, .13) * 1.5 * grow * sin(6.283 * mixed(n, 10., 1.4, 2.2) * s - mixed(n, 11., 3.5, 5.5) * 2.2 * u + mixed(n, 12., 0., 6.3) + mixed(n, 13., -2.6, 2.6) * f * (.4 + s));
    sum += mixed(n, 14., .015, .035) * 1.5 * grow * sin(6.283 * mixed(n, 15., 3.2, 4.6) * s - mixed(n, 16., 6., 9.) * 2.2 * u + mixed(n, 17., 0., 6.3) + mixed(n, 18., -4., 4.) * f * (.4 + s));
    return (edge.x + (edge.y - edge.x) * f * (1. - .25 * s)) * box.w + sum * high;
}
""" % (START, GONE, SCATTER, SLOW)

BODY = (COMMON + """
attribute vec4 a;
varying vec2 local;
void main() { local = a.xy * box.zw; gl_Position = place(box.xy + local); }
""", COMMON + """
uniform sampler2D image;
uniform vec4 sand;
uniform float fresh;                  // az u idejében mérve ennyi idő alatt simul ki a frissen leért homok
varying vec2 local;
void main() {
    vec4 own = texture2D(image, local / box.zw);
    vec2 cell = floor(local / grain);
    float here = when(local / box.zw, cell) - u;             // ennyi ideje van a helyén
    if (here < 0.) discard;
    float young = 1. - soft(here / fresh);
    vec4 c = vec4(own.rgb * own.a, own.a) * (1. - .6 * young);
    if (hash(cell, 7.) < .62 * young && own.a > .02) {
        float strand = clamp((local.y / box.w - .14) / .72 * 6. + (hash(cell, 8.) - .5) * 2.2, 0., 5.9);
        vec3 tint = hash(cell, 9.) < .5 ? sand.rgb : silk[int(strand)].rgb;
        c = mix(c, vec4(shade(tint * mix(.6, 1.1, hash(cell, 10.))), 1.), .3 + .55 * young);
    }
    gl_FragColor = c;
}
""")

GRAIN = (COMMON + """
attribute float a;
uniform float whole, take, begin, pace;      // az egész hossza, a kártyáé és a kezdete (mp); pace: az utak hosszának szorzója
uniform float over;                   // 1: a kártyák előtti, 0: a mögöttük menő szakasz
uniform sampler2D image;
uniform vec4 sand;
varying vec4 color;
void main() {
    gl_Position = vec4(2., 2., 2., 1.);
    color = vec4(0.);
    vec2 id = vec2(mod(a, 317.), floor(a / 317.));
    vec2 part = vec2(hash(id, 4.), hash(id, 5.)), cell = floor(part * box.zw / grain);
    float land = when(part, cell), slow = hash(id, 16.);
    float arrive = begin + take * (1. - land);               // ekkor ér a helyére, mp
    if (arrive < 1.1 * pace) return;                         // ennyi idő alatt még nem érhetne ide
    float trip = min(pace * mix(1.7, mix(SLOW, 3., soft((arrive - .68 * whole) / (.3 * whole))), pow(slow, 1.35)),
                     arrive - .75 * max(0., arrive - 1.3 * pace) * hash(id, 17.));
    float t = (u - land) * take / trip, beat = u * take / 11.5 / pace;
    if (t <= 0. || t >= 1.) return;
    float ahead = 1. - soft((t - .12) / .2), seen = over > .5 ? ahead : 1. - ahead;
    if (seen < .01) return;
    vec4 own = texture2DLod(image, part, 0.);
    if (own.a < .02) return;
    float n = clamp(floor((part.y - .14) / .72 * 6. + (hash(id, 6.) - .5) * 1.6), 0., 5.);
    vec2 edge = span(n);
    float f = clamp((part.y - edge.x) / (edge.y - edge.x), -.1, 1.1), stray = mix(-.09, .09, hash(id, 7.)), big = hash(id, 8.);
    // minden szem a jobb szél mögül indul; az út vége előtt lelassul, és puhán ér a helyére
    float way = max(screen.x + 30. - box.x - part.x * box.z, 1000. * unit) * mix(1., 1.45, hash(id, 9.));
    float brake = mix(.1, .42, hash(id, 18.)), gone = way * t * t * (1. + brake) / (t + brake);
    float far = gone / reach, calm = soft(t / .55);
    float y = part.y * box.w * (1. - calm) + (wave(n, min(1.2, far), f) + stray * t * 2. * high) * calm;
    float p = 6.283 * hash(id, 11.);                         // apró örvénylés, hogy egy szem se menjen egyenesen
    vec2 stir = unit * soft(t / .4) * vec2(8. * sin(17. * beat + p + y * .012 / unit), 8. * cos(15. * beat + p) + 4. * sin(41. * beat + 2. * p));
    vec2 at = box.xy + vec2(part.x * box.z + gone, y) + stir;
    float free = soft(t / mix(.16, .5, hash(id, 25.)));      // mennyire viszi még a szél (a helyén 0)
    // a szemek szétszórva, minden irányból érkeznek, hogy kártya alakban semmi ne mozogjon
    float now = (begin + take * (1. - u)) / pace, aside = hash(id, 22.) + hash(id, 23.) + hash(id, 24.) - 1.5, turn = 6.283 * hash(id, 26.);
    at += unit * mix(15., 120., hash(id, 27.)) * vec2(cos(turn), sin(turn)) * soft(t / .25);
    at.y += (300. * unit * aside + .15 * (.5 * screen.y - at.y)) * free;
    vec2 air = at / unit;                                    // a közös szél: puha fodrokba tereli a homokot
    float row = air.y + 46. * sin(air.x * .0016 + .55 * now) + 18. * sin(air.x * .0041 - .4 * now);
    float sway = 34. * sin(air.x * .0021 + 1.1 * now + air.y * .0013) + 13. * sin(air.x * .0052 + 1.9 * now - air.y * .003);
    at.y += unit * free * mix(1.15, .8, slow) * (sway + 44. * (hash(id, 20.) - .5) - mix(8., 50., hash(id, 19.)) * sin(row * .0195 + 1.5 * sin(air.y * .0041 + .23 * now) + .9 * sin(air.x * .0011 - .31 * now)));
    float tone = mod(row / 150. + .9 * sin(air.x * .0009 + .2 * now) + 60., 6.);   // útközben a hullám színe
    int one = int(tone), two = one == 5 ? 0 : one + 1;
    vec3 wind = mix(silk[int(n)].rgb, mix(silk[one].rgb, silk[two].rgb, soft(fract(tone))), free);
    gl_Position = place(at);
    gl_PointSize = (big < .7 ? 1.5 : big < .965 ? 2.2 : 3.2) * mix(1.25, .9, slow) * max(1., unit) * (grain > 1. ? 2. : 1.);
    vec3 tint = mix(own.rgb, sand.rgb, mix(.5, .95, hash(id, 12.)));
    if (hash(id, 13.) < .5) tint = wind;
    if (big > .99) tint = vec3(.97, .99, 1.);
    float light = mix(.95, .7, t) * mix(.55, 1., hash(id, 14.)) * mix(1.1, .72, slow) * seen;    // a fürge szem közelebb van
    color = vec4(shade(tint * mix(.8, 1.15, hash(id, 15.))) * light, light);
}
""", """#version 120
varying vec4 color;
void main() { gl_FragColor = color * smoothstep(.55, .3, length(gl_PointCoord - .5)); }
""")


def plan(parts, size, seconds):
    """Darabonként (mikor kezd, meddig tart) mp-ben, az u idejéhez; az első kártya jobbra fent, az utolsó balra lent."""
    cards = [part for part in parts if part.n > 1]
    right = max((part.x + part.w for part in cards), default=1)
    order = {part: .55 * (1 - (part.x + part.w) / right) + .45 * part.y / size.height() for part in cards}
    most = max(order.values(), default=0) or 1
    out = []
    for part in parts:
        k = max(0.0, order.get(part, 0)) / most
        # itt ér le az első és az utolsó szeme; a fejléc végig épül, a bal sáv a végén
        first, last = (.2, 21) if part.n == 0 else (17, 28.7) if part.down else (-.5 + 4.2 * k, 19.5 + 9.2 * k)
        take = (last - first) * seconds / NORMAL / (GONE - START)
        out.append((first * seconds / NORMAL - take * (1 - GONE), take))
    return out


def pace(seconds):
    """Rövidebb építésnél a szemek is gyorsabbak; hosszabbnál csak kicsit lassabbak, hogy ne álljon meg a szél."""
    return seconds / NORMAL if seconds < NORMAL else (seconds / NORMAL) ** .5


def _air(color):
    return QVector4D(color.redF(), color.greenF(), color.blueF(), 1)


class Epites(Homok):
    """A videokártyával rajzolt építés; image(k): a kész kép (0 ≤ k ≤ 1), átlátszó háttérrel."""

    def __init__(self, parts, size, dpr=1.0, grain="little", seconds=NORMAL, light=False):
        self.seconds, self.light = float(seconds), light
        self.thin, self.lag, self.ease = 1.0, 0, 0           # a szemek ekkora része látszik; egymás utáni lassú, illetve gyors képek
        super().__init__(parts, size, dpr, grain, False)

    def spare(self, parts):
        return RajzoltEpites(parts, self.size / self.dpr, self.dpr, self.seconds, self.light)

    def _load(self):
        from PyQt6.QtOpenGL import QOpenGLFramebufferObject
        self._compile((("body", BODY), ("grain", GRAIN)))
        self.frame = QOpenGLFramebufferObject(self.size)
        if not self.frame.isValid():
            raise RuntimeError("nem fér el a kép")
        self._buffer("square", array.array("f", (0, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0)), 4)
        self.wind = [_air(QColor(color)) for color in SILK] + [_air(SAND)]
        self._load_parts()

    def _load_parts(self):
        from PyQt6.QtOpenGL import QOpenGLTexture
        self.textures, self.colors, rnd = [], [], random.Random(11)
        for part in self.parts:
            texture = QOpenGLTexture(part.pix.toImage(), QOpenGLTexture.MipMapGeneration.DontGenerateMipMaps)
            texture.setMinMagFilters(QOpenGLTexture.Filter.Linear, QOpenGLTexture.Filter.Linear)
            texture.setWrapMode(QOpenGLTexture.WrapMode.ClampToEdge)
            self.textures.append(texture)
            own = main_color(part.pix).lighter(125)          # a kártya saját színe is a homokjába kerül
            five = [QColor(color) for color in rnd.sample(SILK, 5)]
            five.insert(rnd.randrange(6), own if own.lightness() > 90 else SAND)
            self.colors.append([_air(color) for color in five])
        self.times = plan(self.parts, self.size, self.seconds)
        dense = DENSE / (1 if self.grain == 1 else 7)
        self.counts = [(max(30000 if self.grain == 1 else 4000, min(ALL, int(part.w * part.h * dense))), 1)
                       for part in self.parts]
        most = max((count for count, _one in self.counts), default=1)
        if "grains" not in self.buffers or self.buffers["grains"][2] < most:
            self._buffer("grains", array.array("f", range(most)), 1)

    def _paint(self, name, n, u, **more):
        program, part = self.programs[name], self.parts[n]
        unit = self.size.height() / TALL
        program.bind()
        for key, value in {"screen": QVector2D(self.size.width(), self.size.height()),
                           "box": QVector4D(part.x, part.y, part.w, part.h), "u": u, "seed": n * .173 + .031,
                           "reach": float(max(1000 * unit, self.size.width() - part.x)), "unit": unit,
                           "high": float(max(190 * unit, min(380 * unit, part.h))), "sand": _air(SAND),
                           "grain": float(min(3, self.grain)), "pale": float(self.light), **more}.items():
            self._set(program, key, value)
        key = program, "silk"
        if key not in self.places:
            self.places[key] = program.uniformLocation("silk")
        program.setUniformValueArray(self.places[key], self.wind if name == "grain" else self.colors[n])
        self.textures[n].bind()
        return program

    def image(self, k):
        if self.context is None or not self.context.makeCurrent(self.surface):
            raise RuntimeError("az OpenGL már nem használható")
        began, gl, now = time.perf_counter(), self.gl, k * self.seconds
        try:
            gl.glDisable(0x0B71)                                                # mélység
            gl.glEnable(0x0BE2)                                                 # keverés
            gl.glBlendFunc(1, 0x0303)
            gl.glEnable(0x8642)                                                 # a szemek mérete és kerek alakja
            gl.glEnable(0x8861)
            gl.glClearColor(0, 0, 0, 0)
            gl.glActiveTexture(0x84C0)
            self.frame.bind()
            gl.glViewport(0, 0, self.size.width(), self.size.height())
            gl.glClear(0x4000)
            speed, us = pace(self.seconds), [1 - (now - start) / take for start, take in self.times]
            flying = [n for n, (u, (_start, take)) in enumerate(zip(us, self.times)) if 0 < u < GONE + SLOW * speed / take]

            def fly(over):
                for n in flying:
                    start, take = self.times[n]
                    program = self._paint("grain", n, us[n], whole=self.seconds, take=take, begin=start, pace=speed, over=over)
                    self._draw(program, "grains", int(self.counts[n][0] * self.thin))
            fly(0.0)                                                            # a messzi homok a kész kártyák mögött megy
            for n in sorted(range(len(self.parts)), key=lambda n: self.parts[n].down):      # a kinyílt bal sáv a kártyák fölött
                if us[n] < GONE:
                    program = self._paint("body", n, us[n], fresh=min(1, self.seconds / NORMAL) / self.times[n][1])
                    self._draw(program, "square")
            fly(1.0)
            image = self.frame.toImage(False)                                   # fejjel lefelé rajzoltuk: így áll jól
            self.frame.release()
        finally:
            self.context.doneCurrent()
        image.setDevicePixelRatio(self.dpr)
        # gyengébb videokártyán ritkább a homok, hogy ne akadjon a kép
        took = time.perf_counter() - began
        self.lag = self.lag + 1 if flying and took > LATE else 0
        self.ease = self.ease + 1 if took < LATE * .45 else 0
        if self.lag >= 8 and self.thin > .1:
            self.thin, self.lag = self.thin * .7, 0
        elif self.ease >= 40 and self.thin < 1:              # csak a gép volt elfoglalva: visszajön a sűrű homok
            self.thin, self.ease = min(1.0, self.thin / .7), 0
        return image


class RajzoltEpites(RajzoltHomok):
    """Ugyanez videokártya nélkül: kevés, nagy szem, hogy lassú gépen se akadjon."""

    def __init__(self, parts, size, dpr=1.0, seconds=NORMAL, light=False):
        self.settle, self.seconds, self.light = True, float(seconds), light
        self.size, self.dpr = pixels(size, dpr), dpr
        rnd = random.Random(11)
        self.parts = _split(parts, self.size, dpr)
        area = sum(part.w * part.h for part in self.parts)
        self.cell = max(4, round(math.sqrt(area / 24000)))
        self.grain = max(3.0, self.cell * .5)
        self.times = plan(self.parts, self.size, self.seconds)
        for part, (start, take) in zip(self.parts, self.times):
            self._sand(part, rnd, max(12, round(DRAWN * part.w * part.h / max(1, area))), start, take)
        self.count = sum(len(part.grains) for part in self.parts)

    def spare(self, parts):
        return RajzoltEpites(parts, self.size / self.dpr, self.dpr, self.seconds, self.light)

    def move(self, parts):
        self.__init__(parts, self.size / self.dpr, self.dpr, self.seconds, self.light)

    def _sand(self, part, rnd, most, start, take):
        part.plain = QPixmap(part.pix)
        part.plain.setDevicePixelRatio(1)
        image, cell, unit, speed = part.plain.toImage(), self.cell, self.size.height() / TALL, pace(self.seconds)
        part.cells = []
        for y in range(0, part.h, cell):
            edge = .05 * math.sin(y / part.h * 11 + 1 + 5 * part.n) + .03 * math.sin(y / part.h * 27 + 9 * part.n)
            for x in range(0, part.w, cell):
                left = max(0.0, min(1.0, (1.09 - x / part.w - edge - rnd.gauss(0, .045)) / 1.18))
                part.cells.append((START + (GONE - START) * (1 - .78 * left - .22 * math.sqrt(left)), QRect(x, y, cell, cell)))
        part.cells.sort(key=lambda one: -one[0])
        part.grains = []
        silk = [QColor(color) for color in SILK]
        solid = []                                           # az átlátszó üveghez nem kell homok
        for when, place in part.cells:
            x, y, arrive = place.x() + cell / 2, place.y() + cell / 2, start + take * (1 - when)
            color = image.pixelColor(min(part.w - 1, int(x)), min(part.h - 1, int(y)))
            if color.alpha() > 14 and arrive > .8 * speed:
                solid.append((arrive, x, y, color))
        for arrive, x, y, color in rnd.sample(solid, min(most, len(solid))):
            to, mix = (rnd.choice(silk), .9) if rnd.random() < .5 else (SAND, rnd.uniform(.5, .95))
            tone = [a * (1 - mix) + b * mix for a, b in
                    zip((color.red(), color.green(), color.blue()), (to.red(), to.green(), to.blue()))]
            if self.light:
                gray = sum(tone) / 3
                tone = [(gray + 2.1 * (one - gray)) * .76 for one in tone]
            tone = tuple(max(0, min(255, round(one / 40) * 40)) for one in tone)
            trip = min(speed * rnd.uniform(1.7, SLOW * .8), arrive)
            way = max(self.size.width() + 30 - part.x - x, 1000 * unit) * rnd.uniform(1, 1.3)
            part.grains.append((arrive, trip, part.x + x, part.y + y, way, unit * rnd.gauss(0, 150), rnd.uniform(0, 6.283), tone))
        part.born, part.landed = None, 0

    def image(self, k):
        image = QImage(self.size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        layers, now, unit = {}, k * self.seconds, self.size.height() / TALL
        turn = now / pace(self.seconds)
        for part, (start, take) in sorted(zip(self.parts, self.times), key=lambda one: one[0].down):
            u = 1 - (now - start) / take
            if u < GONE:
                self._body(p, part, u)
            for arrive, trip, x, y, way, aside, phase, tone in part.grains:
                t = (arrive - now) / trip
                if 0 < t < 1:
                    free = min(1.0, t * 2.5)
                    x += way * t * t * 1.25 / (t + .25)
                    y += free * (aside + unit * (40 * math.sin(x / unit * .0021 + 1.1 * turn) + 14 * math.sin(3 * turn + phase)))
                    layers.setdefault(tone, []).append(QPointF(x, y))
        for tone, points in layers.items():
            p.setPen(QPen(QColor(*tone, 225), self.grain, cap=Qt.PenCapStyle.RoundCap))
            p.drawPoints(points)
        p.end()
        image.setDevicePixelRatio(self.dpr)
        return image


def make(parts, size, dpr=1.0, grain="little", seconds=NORMAL, light=False):
    """A videokártyás építés, vagy ha az nem megy, a rajzolt. light: világos-e a háttér."""
    try:
        return Epites(parts, size, dpr, grain, seconds, light)
    except Exception:                                        # noqa: BLE001 – régi kártya, hiányzó QtOpenGL csomag
        return RajzoltEpites(parts, size, dpr, seconds, light)
