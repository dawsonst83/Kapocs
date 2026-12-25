"""Homokfúvás: induláskor a Kezdőlap homokból áll össze (a prizma.py hetedik effektje).

Minden szem a képernyő bal szélén kívülről indul a szél fátylain (szelfujas.py). Minden első a saját képpontjára
érkezik, minden második átszáll a képen, és jobbra kimegy. A bal oldal épül fel először, a jobb szélső utoljára. Egy teljes képernyőhöz több százezer szem kell, ezért a videokártya
számolja ki a helyüket (Homok), ablak nélkül, egy képbe rajzolva. Ha nincs használható videokártya, a
RajzoltHomok kevés, nagy szemmel ugyanezt a QPainterrel mutatja. Minden helyzet az eltelt időből számolódik."""
import array
import math
import os
import random
import subprocess
import tempfile
import threading

from PyQt6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import (QColor, QImage, QOffscreenSurface, QOpenGLContext, QPainter, QPen, QPixmap, QSurfaceFormat,
                         QVector2D, QVector3D, QVector4D)

from . import intro
from .szelfujas import FLIGHT, GONE, SAND, SILK, START, _Veil, main_color, smooth, wind_samples

GRAINS = ("little", "big")
COLORS = ("sand", "color")                     # a fátylak színe
SECONDS = (5, 10, 15, 30, 60, 120)
DEFAULT = 60                                   # ennyi mp az alap
FRAMES = {"little": 100, "big": 60}            # képkocka másodpercenként
SIZE = {"little": 1, "big": 6}                 # a szem mérete a képernyő valódi képpontjaiban
MOST = 1500000                                 # ennél több szemet a videokártya sem kap
VEILS = 6
SHADES = [QColor(c) for c in ("#ecd0a2", "#f6e3c0", "#dcb981", "#e6c795", "#cfa76c", "#f1d9b0")]
FIRST, WHOLE = .02, 1.05                       # a darabok idejében: üres kép, illetve kiment az utolsó szem is
MOVES = GONE + FLIGHT * 1.65                    # ennél korábban egyetlen szem sincs még úton
THREADS, STEPS = 36, 32                        # egy fátyol szálai és azok töréspontjai
DRAWN = 2600                                   # a processzorral rajzolt szemek száma


def options(st):
    """(szemcse, másodperc) a beállításokból; hibás értéknél az alap."""
    grain = st.value("glass/sand_grain", GRAINS[0])
    try:
        seconds = int(st.value("glass/sand_seconds", DEFAULT))
    except (TypeError, ValueError):
        seconds = DEFAULT
    return grain if grain in GRAINS else GRAINS[0], seconds if seconds in SECONDS else DEFAULT


def veils(st):
    """A fátylak színe a beállításokból: homokszínű vagy színes."""
    value = st.value("glass/sand_veil", COLORS[0])
    return value if value in COLORS else COLORS[0]


def _vec(color):
    return QVector3D(color.redF(), color.greenF(), color.blueF())


class _Resz:
    """Egy darab a Kezdőlapból: a képe, a helye valódi képpontban, és hogy mikor, merről érkezik."""

    def __init__(self, n, last, rect, pix, size, dpr, rnd):
        self.pix = pix
        self.x, self.y = round(rect.x() * dpr), round(rect.y() * dpr)
        self.w, self.h = max(1, pix.width()), max(1, pix.height())
        wide, high = size.width(), size.height()
        self.down = n == 1                                   # a bal sáv felülről lefelé épül
        self.length = .573 if n < 2 else .59
        if n == 0:                                           # fejléc
            self.start, self.road, self.span = -.08, .75 * wide, .36 * high
        elif self.down:
            self.start, self.road, self.span = -.087, .3 * wide, self.h
        else:                                                # last: a jobb szélső kártya helye
            self.start = -.07 + .44 * min(1, max(0, self.x) / last) + .02 * self.y / high
            self.road = max(.3 * wide, self.x + .12 * wide)
            self.span = max(self.h, .34 * high)
        self.side = self.y + self.h / 2 - self.span / 2
        self.thin = self.span > 2 * self.h
        self.color = main_color(pix) if not pix.isNull() else QColor(SAND)
        self.veils = []
        colors = [self.color.lighter(125)] + rnd.sample(SILK, VEILS - 1)
        for i, color in enumerate(colors):
            middle = .14 + .72 * (i + .5) / VEILS
            self.veils.append(_Veil(rnd, color, middle - rnd.uniform(.12, .34), middle + rnd.uniform(.12, .34), False))
        rnd.shuffle(self.veils)
        self.shape = [QVector4D(veil.top, veil.low, veil.rise, veil.late) for veil in self.veils]
        self.twist = [QVector4D(*(wave[4] for wave in veil.waves), 0) for veil in self.veils]
        self.waves = [QVector4D(*wave[:4]) for veil in self.veils for wave in veil.waves]
        self.tones = [QVector4D(_vec(veil.color), 1) for veil in self.veils]
        self.streaks = [(rnd.uniform(0, .9), rnd.uniform(-.4, .4), rnd.uniform(.6, 1.2), rnd.uniform(0, 6.3),
                         i * .12 + rnd.uniform(0, .05)) for i in range(2)]

    def u(self, k):
        """A törlés ideje visszafelé: 1 fölött még csak úton a homok, START alatt a darab már kész."""
        return 1 - (FIRST + k * (WHOLE - FIRST) - self.start) / self.length


def _split(parts, size, dpr, rnd):
    last = max([size.width() / 2] + [rect.x() * dpr for rect, _pix in parts[2:]])
    parts = [_Resz(n, last, rect, pix, size, dpr, rnd) for n, (rect, pix) in enumerate(parts)]
    return [part for part in parts if not part.pix.isNull()]


def leaving(k):
    """A legvégén elhalványulnak a még átszálló szemek."""
    return max(0.0, min(1.0, (1 - k) * (WHOLE - FIRST) / .03))


COMMON = """#version 120
uniform vec2 screen, origin, size;    // a kép, a darab helye és mérete képpontban
uniform float u, down, road, span, side, grain, seed;
uniform vec4 V[6], T[6], W[18];       // fátylak: (felső, alsó szél, emelkedés, késés), csavarodás, hullámok
const float START = %f, GONE = %f, FLIGHT = %f;
float hash(vec2 p, float n) {
    vec3 q = fract(vec3(p.xyx) * vec3(.1031, .1030, .0973) + n * .1379 + seed);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}
float when(vec2 local) {              // mikor ér a helyére az itteni szem
    vec2 cell = floor(local / grain);
    vec2 at = (cell + .5) * grain;
    float along = down > .5 ? at.y : at.x, across = down > .5 ? at.x : at.y;
    float far = down > .5 ? size.y : size.x;
    float noise = (hash(cell, 1.) + hash(cell, 2.) + hash(cell, 3.) - 1.5) * .09;
    float ragged = (.03 * sin(across * .019 + seed * 40.) + .02 * sin(across * .047 + seed * 90.)
                    + .009 * sin(across * .113)) * min(1., 300. / far + .35) + noise;
    return START + (GONE - START) * clamp(1. - along / far + ragged, 0., 1.);
}
float veil(int n, float s, float f) {
    float grow = pow(max(s, 0.), .75) * (.45 + .9 * u);
    float y = V[n].x + (V[n].y - V[n].x) * f * (1. - .25 * s) + V[n].z * s * s * (.5 + u);
    vec4 a = W[n * 3], b = W[n * 3 + 1], c = W[n * 3 + 2];
    y += a.x * 1.5 * grow * sin(6.283 * a.y * s - a.z * 2.2 * u + a.w + T[n].x * f * (.4 + s));
    y += b.x * 1.5 * grow * sin(6.283 * b.y * s - b.z * 2.2 * u + b.w + T[n].y * f * (.4 + s));
    y += c.x * 1.5 * grow * sin(6.283 * c.y * s - c.z * 2.2 * u + c.w + T[n].z * f * (.4 + s));
    return y;
}
vec4 place(float along, float across) { return vec4(vec2(along, across) / screen * 2. - 1., 0., 1.); }
""" % (START, GONE, FLIGHT)

BODY = (COMMON + """
attribute vec4 a;
varying vec2 local;
void main() { local = a.xy * size; gl_Position = vec4((origin + local) / screen * 2. - 1., 0., 1.); }
""", COMMON + """
uniform sampler2D image;
varying vec2 local;
void main() {
    if (u > START && when(local) < u) discard;
    vec4 c = texture2D(image, local / size);
    gl_FragColor = vec4(c.rgb * c.a, c.a);
}
""")

GRAIN = (COMMON + """
attribute float a;
uniform sampler2D image;
uniform float cols, step, thin, leave;
uniform vec3 sand;
varying vec4 color;
void main() {
    gl_PointSize = grain;
    gl_Position = vec4(2., 2., 2., 1.);
    color = vec4(0.);
    float row = floor((a + .5) / cols);
    vec2 cell = vec2(a - row * cols, row);
    vec2 local = floor((cell + vec2(hash(cell, 4.), hash(cell, 5.))) * step) + .5;
    if (local.x > size.x || local.y > size.y) return;
    vec2 home = origin + local;
    float at = when(local);           // t: 1-nél indul, 0-nál ér a helyére, alatta már túlszállt rajta
    float t = u > at ? (u - at) / (FLIGHT * (.35 + 1.3 * home.x / screen.x)) : (u - at) / FLIGHT;
    if (t >= 1. || (t <= 0. && mod(cell.x + cell.y, 2.) < .5)) return;
    vec4 own = texture2DLod(image, local / size, 0.);
    if (own.a < .06) return;
    float v = (home.y - side) / span, best = 9.;
    int n = 0;
    for (int i = 0; i < 6; i++) {
        float d = abs((V[i].x + V[i].y) * .5 - v) + hash(cell, 6. + float(i)) * .25;
        if (d < best) { best = d; n = i; }
    }
    float f = clamp((v - V[n].x) / (V[n].y - V[n].x), -.1, 1.1);
    f += thin * (hash(cell, 12.) + hash(cell, 13.) - 1.) * .85;
    float past = abs(t), gone = .25 * past + .75 * pow(past, 1.7), spread = hash(cell, 14.);
    float moved = t > 0. ? -gone * (home.x + screen.x * (.01 + .1 * spread)) : gone * screen.x * (.25 + .2 * spread);
    float y = veil(n, min(1.4, abs(moved) / road), f) + (hash(cell, 15.) - .5) * .36 * min(past, 1.5);
    gl_Position = place(home.x + moved, mix(home.y, side + span * y, smoothstep(0., .55, past)));
    float mixed = .35 + .5 * hash(cell, 16.);
    float light = .94 * (1. - .35 * smoothstep(.3, 1., past)) * leave;
    color = vec4(mix(own.rgb, sand, mixed) * light, light);
}
""", """#version 120
uniform float grain;
varying vec4 color;
void main() {
    if (grain > 2. && length(gl_PointCoord - .5) > .5) discard;
    gl_FragColor = color;
}
""")

SILKS = (COMMON + """
attribute vec4 a;                     // hol tart hosszában, hányadik szál, melyik széle, 4 * fátyol + árnyalat
uniform vec4 P[6], C[6];              // fátylanként: (eleje, vége, erősség, szálvastagság) és a színe
uniform float begin, wide, rim;
varying vec3 at, tone;
varying float power;
void main() {
    float s = a.x, e = .01;
    int which = int(floor(a.w / 4.));
    float tail = P[which].x, head = P[which].y, thick = rim > 0. ? 5. : P[which].w;
    power = P[which].z * (rim > 0. ? rim : .075);
    tone = C[which].rgb;
    gl_Position = vec4(2., 2., 2., 1.);
    at = vec3(0.);
    if (power <= 0.) return;
    float slope = (veil(which, s + e, a.y) - veil(which, s - e, a.y)) * span / (2. * e * max(1., head - tail));
    float x = tail + (head - tail) * s, y = side + span * veil(which, s, a.y);
    vec2 across = vec2(-slope, 1.) / sqrt(1. + slope * slope) * a.z * thick * .5;
    at = vec3(s, a.z, a.w - 4. * float(which));
    gl_Position = place(2. * begin + wide - x - across.x, y + across.y);
}
""", """#version 120
uniform float rim;
varying vec3 at, tone;
varying float power;
void main() {
    float s = at.x;
    float k = s < .15 ? s / .15 * .1 : s < .42 ? mix(.1, .8, (s - .15) / .27) : s < .6 ? mix(.8, 1., (s - .42) / .18)
            : s < .82 ? mix(1., .45, (s - .6) / .22) : mix(.45, 0., (s - .82) / .18);
    float edge = rim > 0. ? 1. - abs(at.y) : smoothstep(1., .55, abs(at.y));
    float alpha = max(0., k) * power * edge;
    vec3 c = clamp(tone * (rim > 0. ? 1.18 : at.z), 0., 1.);
    gl_FragColor = vec4(c * alpha, alpha);
}
""")

STREAK = (COMMON + """
attribute vec4 a;
uniform vec4 line;                    // magasság, lejtés, hullámok száma, fázis
uniform float from, to, left, wide, thick;
varying vec2 at;
float path(float s) { return line.x + line.y * s + .22 * sin(6.283 * line.z * s + line.w + u * 3.) * (.4 + s); }
void main() {
    float s = from + (to - from) * a.x;
    at = vec2(1. - a.x, a.z);
    gl_Position = place(left + wide * (1. - s), side + span * path(s) + a.z * thick);
}
""", """#version 120
uniform float glow;
varying vec2 at;
void main() {
    float k = at.x < .2 ? at.x / .2 : 1. - (at.x - .2) / .8;
    float d = abs(at.y), alpha = k * glow * (.3 * exp(-d * d * 90.) + .1 * exp(-d * d * 9.)) * (1. - d);
    gl_FragColor = vec4(vec3(.93, .98, .99) * alpha, alpha);
}
""")

COPY = ("""#version 120
attribute vec4 a;
varying vec2 at;
void main() { at = a.xy; gl_Position = vec4(a.xy * 2. - 1., 0., 1.); }
""", """#version 120
uniform sampler2D image;
varying vec2 at;
void main() { gl_FragColor = texture2D(image, at); }
""")


class Homok:
    """A videokártyával rajzolt homok. image(k): a kész kép (0 ≤ k < 1), átlátszó háttérrel."""

    def __init__(self, parts, size, dpr=1.0, grain="little", veil="sand"):
        self.context = self.surface = None
        self.frame = self.soft = None
        self.textures, self.programs, self.buffers, self.places = [], {}, {}, {}
        self.size = pixels(size, dpr)
        self.dpr, self.grain = dpr, SIZE.get(grain, 1)
        self.veil, self.seed = veil, random.random()
        self._split(parts)
        try:
            self._open()
        except Exception:
            self.close()
            raise

    def _split(self, parts):
        self.parts = _split(parts, self.size, self.dpr, random.Random(self.seed))   # újramérés után is ugyanaz a szél
        if self.veil == "sand":
            for n, part in enumerate(self.parts):
                part.tones = [QVector4D(_vec(SHADES[(n + i) % len(SHADES)]), 1) for i in range(VEILS)]

    def move(self, parts):
        """Közben átrendeződtek a kártyák: új képek és helyek, a többi marad."""
        if not self.context.makeCurrent(self.surface):
            raise RuntimeError("az OpenGL már nem használható")
        try:
            for texture in self.textures:
                texture.destroy()
            self._split(parts)
            self._load_parts()
        finally:
            self.context.doneCurrent()

    def _open(self):
        from PyQt6.QtOpenGL import QOpenGLVersionFunctionsFactory, QOpenGLVersionProfile
        form = QSurfaceFormat()
        form.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
        form.setVersion(2, 1)
        self.context = QOpenGLContext()
        self.context.setFormat(form)
        if not self.context.create() or self.context.isOpenGLES():
            raise RuntimeError("nincs OpenGL")
        self.surface = QOffscreenSurface()
        self.surface.setFormat(self.context.format())
        self.surface.create()
        if not self.context.makeCurrent(self.surface):
            raise RuntimeError("az OpenGL nem használható")
        try:
            profile = QOpenGLVersionProfile()
            profile.setVersion(2, 1)
            self.gl = QOpenGLVersionFunctionsFactory.get(profile, self.context)
            if self.gl is None:
                raise RuntimeError("nincs OpenGL 2.1")
            self.renderer = str(self.gl.glGetString(0x1F01))
            if any(name in self.renderer.lower() for name in ("llvmpipe", "softpipe", "swrast", "software")):
                raise RuntimeError("csak processzorral számolt OpenGL van")
            self._load()
        finally:
            self.context.doneCurrent()

    def _load(self):
        from PyQt6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLShader, QOpenGLShaderProgram
        for name, (vertex, fragment) in (("body", BODY), ("grain", GRAIN), ("silk", SILKS), ("streak", STREAK),
                                         ("copy", COPY)):
            program = QOpenGLShaderProgram()
            if not (program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, vertex)
                    and program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, fragment)):
                raise RuntimeError(program.log())
            program.bindAttributeLocation("a", 0)
            if not program.link():
                raise RuntimeError(program.log())
            self.programs[name] = program
        self.frame = QOpenGLFramebufferObject(self.size)
        part = 2 if self.grain == 1 else 4                   # a fátylak kisebb képre kerülnek: ettől selymesek
        self.soft = QOpenGLFramebufferObject(self.size / part)
        if not self.frame.isValid() or not self.soft.isValid():
            raise RuntimeError("nem fér el a kép")
        tones = (1 / 1.65, 1 / 1.2, 1.0, 1.25, 1.0, 1 / 1.2)
        threads, rims = array.array("f"), array.array("f")
        for which in range(VEILS):
            for n in range(THREADS):
                f, tone = n / (THREADS - 1), 4 * which + tones[int(n * 18 / THREADS) % 6]
                strip = array.array("f")
                for i in range(STEPS):
                    s, e = i / STEPS, (i + 1) / STEPS
                    strip.extend((s, f, -1, tone, e, f, -1, tone, e, f, 1, tone,
                                  s, f, -1, tone, e, f, 1, tone, s, f, 1, tone))
                threads.extend(strip)
                if n in (0, THREADS // 2, THREADS - 1):
                    rims.extend(strip)
        square = array.array("f", (0, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0))
        self._buffer("square", square, 4)
        self._buffer("threads", threads, 4)
        self._buffer("rims", rims, 4)
        self._load_parts()

    def _buffer(self, name, data, width):
        from PyQt6.QtOpenGL import QOpenGLBuffer
        old = self.buffers.pop(name, None)
        if old is not None:
            old[0].destroy()
        buffer, raw = QOpenGLBuffer(), data.tobytes()
        buffer.create()
        buffer.bind()
        buffer.allocate(raw, len(raw))
        buffer.release()
        self.buffers[name] = (buffer, width, len(data) // width)

    def _load_parts(self):
        from PyQt6.QtOpenGL import QOpenGLTexture
        self.textures = []
        for part in self.parts:
            texture = QOpenGLTexture(part.pix.toImage(), QOpenGLTexture.MipMapGeneration.DontGenerateMipMaps)
            texture.setMinMagFilters(QOpenGLTexture.Filter.Nearest, QOpenGLTexture.Filter.Nearest)
            texture.setWrapMode(QOpenGLTexture.WrapMode.ClampToEdge)
            self.textures.append(texture)
        # minden szemnek csak a sorszáma kell, a többit a videokártya számolja ki belőle
        area = sum(part.w * part.h for part in self.parts)
        self.step = max(self.grain, math.ceil(math.sqrt(area / MOST)))
        self.counts = [(part.w // self.step + 1, part.h // self.step + 1) for part in self.parts]
        most = max((c * r for c, r in self.counts), default=1)
        if "grains" not in self.buffers or self.buffers["grains"][2] < most:
            self._buffer("grains", array.array("f", range(most)), 1)

    @property
    def count(self):
        return sum(c * r for c, r in self.counts)

    def _set(self, program, name, value):
        """A név szerinti keresés lassú, ezért a paraméterek helyét megjegyzi."""
        key = program, name
        if key not in self.places:
            self.places[key] = program.uniformLocation(name)
        program.setUniformValue(self.places[key], value)

    def _set_all(self, program, name, values):
        key = program, name
        if key not in self.places:
            self.places[key] = program.uniformLocation(name)
        program.setUniformValueArray(self.places[key], values)

    def _use(self, name, part=None, u=0.0):
        program = self.programs[name]
        program.bind()
        if part is None:
            return program
        n = self.parts.index(part)
        for key, value in (("u", u), ("down", float(part.down)), ("road", float(part.road)), ("span", float(part.span)),
                           ("side", float(part.side)), ("grain", float(self.grain)), ("seed", n * .173),
                           ("screen", QVector2D(self.size.width(), self.size.height())),
                           ("origin", QVector2D(part.x, part.y)), ("size", QVector2D(part.w, part.h))):
            self._set(program, key, value)
        if name in ("grain", "silk"):
            self._set_all(program, "V", part.shape)
            self._set_all(program, "T", part.twist)
            self._set_all(program, "W", part.waves)
        return program

    def _draw(self, program, name, count=None):
        buffer, width, whole = self.buffers[name]
        buffer.bind()
        program.enableAttributeArray(0)
        program.setAttributeBuffer(0, 0x1406, 0, width)
        self.gl.glDrawArrays(0 if name == "grains" else 4, 0, whole if count is None else min(count, whole))
        program.disableAttributeArray(0)
        buffer.release()

    def _silk(self, part, u):
        """A törlés fátylai (szelfujas._paint_veil): ugyanazok a szélek, erősség és redők."""
        front = 1 - (u - START) / (GONE - START)
        wide, reach = part.w, part.road
        x, now = part.x, []
        for veil in part.veils:
            age = (u - START - veil.late) / (1 - START)
            power = smooth(age / .25) * (1 - smooth((u - .62) / .32)) if age > 0 else 0
            tail = (x + wide * max(.62, min(1.0, 1 - front - .1 + veil.late))
                    + reach * (.2 + veil.late * 2) * smooth((u - GONE + .06) / .46))
            head = (x + wide * .6 + reach * veil.length * (1 - (1 - min(1, age * 1.7)) ** 2)
                    + reach * .3 * smooth((u - .45) / .5))
            now.append(QVector4D(tail, head, power if head - tail >= 4 else 0,
                                 max(4.0, 3.6 * part.span * (veil.low - veil.top) / THREADS)))
        if not any(one.z() > 0 for one in now):
            return
        program = self._use("silk", part, u)
        self._set(program, "begin", float(x))
        self._set(program, "wide", float(wide))
        self._set_all(program, "P", now)
        self._set_all(program, "C", part.tones)
        self._set(program, "rim", 0.0)
        self._draw(program, "threads")
        self._set(program, "rim", .34 if self.parts.index(part) < 2 else .16)
        self._draw(program, "rims")

    def _streaks(self, part, u):
        program = None
        for level, slope, turns, phase, late in part.streaks:
            t = (u - late) / .55
            if not 0 < t < 1:
                continue
            if program is None:
                program = self._use("streak", part, u)
                self._set(program, "left", float(part.x - part.road))
                self._set(program, "wide", float(part.road + 1.6 * part.w))
                self._set(program, "thick", 9.0 * self.dpr)
            self._set(program, "line", QVector4D(level, slope, turns, phase))
            self._set(program, "from", max(0.0, t * 1.5 - .5))
            self._set(program, "to", min(1.0, t * 1.5))
            self._set(program, "glow", math.sin(math.pi * t))
            self._draw(program, "rims", STEPS * 6)

    def image(self, k):
        if self.context is None or not self.context.makeCurrent(self.surface):
            raise RuntimeError("az OpenGL már nem használható")
        gl = self.gl
        try:
            live = [(part, part.u(k), texture) for part, texture in zip(self.parts, self.textures)]
            gl.glDisable(0x0B71)                                                # mélység
            gl.glEnable(0x0BE2)                                                 # keverés
            gl.glBlendFunc(1, 0x0303)
            gl.glEnable(0x8642)                                                 # a szemek mérete és kerek alakja
            gl.glEnable(0x8861)
            gl.glClearColor(0, 0, 0, 0)
            self.soft.bind()
            gl.glViewport(0, 0, self.soft.width(), self.soft.height())
            gl.glClear(0x4000)
            for part, u, _texture in live:
                if START < u < 1 and not part.down:
                    self._silk(part, u)
            self.frame.bind()
            gl.glViewport(0, 0, self.size.width(), self.size.height())
            gl.glClear(0x4000)
            gl.glActiveTexture(0x84C0)
            for part, u, texture in sorted(live, key=lambda one: one[0].down):  # a kinyílt bal sáv a kártyák fölött van
                if u < GONE:
                    texture.bind()
                    self._draw(self._use("body", part, u), "square")
            gl.glBindTexture(0x0DE1, self.soft.texture())
            gl.glTexParameteri(0x0DE1, 0x2801, 0x2601)
            gl.glTexParameteri(0x0DE1, 0x2800, 0x2601)
            self._draw(self._use("copy"), "square")
            for part, u, _texture in live[2:]:
                if START < u < 1:
                    self._streaks(part, u)
            leave = leaving(k)
            for (part, u, texture), (cols, rows) in zip(live, self.counts):
                if u < MOVES and leave > 0:
                    texture.bind()
                    program = self._use("grain", part, u)
                    self._set(program, "cols", float(cols))
                    self._set(program, "step", float(self.step))
                    self._set(program, "thin", float(part.thin))
                    self._set(program, "leave", leave)
                    self._set(program, "sand", _vec(SAND))
                    self._draw(program, "grains", cols * rows)
            image = self.frame.toImage(False)                                   # fejjel lefelé rajzoltuk: így áll jól
            self.frame.release()
        finally:
            self.context.doneCurrent()
        image.setDevicePixelRatio(self.dpr)
        return image

    def close(self):
        """A videokártya memóriáját csak a saját környezetében lehet felszabadítani."""
        context, self.context = self.context, None
        if context is None:
            return
        current = self.surface is not None and context.isValid() and context.makeCurrent(self.surface)
        if current:
            for texture in self.textures:
                texture.destroy()
            for buffer, _width, _count in self.buffers.values():
                buffer.destroy()
            for program in self.programs.values():
                program.removeAllShaders()
        self.textures, self.buffers, self.programs, self.places = [], {}, {}, {}
        self.frame = self.soft = None
        if current:
            context.doneCurrent()


class RajzoltHomok:
    """Ugyanez videokártya nélkül: nagy szemek, fátylak nélkül, hogy lassú gépen se akadjon."""

    def __init__(self, parts, size, dpr=1.0, grain="big"):
        self.size = pixels(size, dpr)
        self.dpr = dpr
        rnd = random.Random()
        self.parts = _split(parts, self.size, dpr, rnd)
        area = sum(part.w * part.h for part in self.parts)
        self.cell = max(4, round(math.sqrt(area / 24000)))
        self.grain = max(3.0, self.cell * .5)
        for part in self.parts:
            self._sand(part, rnd, max(12, round(DRAWN * part.w * part.h / max(1, area))))
        self.count = sum(len(part.grains) for part in self.parts)

    def move(self, parts):
        self.__init__(parts, self.size / self.dpr, self.dpr)

    def _sand(self, part, rnd, most):
        part.plain = QPixmap(part.pix)
        part.plain.setDevicePixelRatio(1)
        image, cell = part.plain.toImage(), self.cell
        part.cells, seeds = [], []
        for y in range(0, part.h, cell):
            for x in range(0, part.w, cell):
                k = (y / part.h) if part.down else (x / part.w)
                when = START + (GONE - START) * max(0.0, min(1.0, 1 - k + rnd.gauss(0, .045)))
                part.cells.append((when, QRect(x, y, cell, cell)))
                seeds.append((when, x + cell / 2, y + cell / 2))
        part.cells.sort(key=lambda one: -one[0])
        part.grains = []
        for when, x, y in rnd.sample(seeds, min(most, len(seeds))):
            color = image.pixelColor(min(part.w - 1, int(x)), min(part.h - 1, int(y)))
            if color.alpha() < 15:
                continue
            mix = rnd.uniform(.35, .85)
            tone = tuple(min(255, round((a * (1 - mix) + b * mix) / 40) * 40) for a, b in
                         zip((color.red(), color.green(), color.blue()), (SAND.red(), SAND.green(), SAND.blue())))
            veil = rnd.choice(part.veils)
            across = part.y + y
            f = max(-.1, min(1.1, ((across - part.side) / part.span - veil.top) / (veil.low - veil.top)))
            part.grains.append((when, part.x + x, across, veil, f, rnd.random(), tone, len(part.grains) % 2))
        part.born, part.landed = None, 0

    def _body(self, p, part, u):
        if u <= START:
            p.drawPixmap(part.x, part.y, part.plain)
            return
        if part.born is None:
            part.born, part.landed = QPixmap(part.w, part.h), 0
            part.born.fill(Qt.GlobalColor.transparent)
        end = part.landed
        while end and part.cells[end - 1][0] < u:            # szétporladáskor visszafelé fogynak a kockák
            end -= 1
        if end < part.landed:
            q = QPainter(part.born)
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            for _when, cell in part.cells[end:part.landed]:
                q.fillRect(cell, Qt.GlobalColor.black)
            q.end()
            part.landed = end
        while end < len(part.cells) and part.cells[end][0] >= u:
            end += 1
        if end > part.landed:
            q = QPainter(part.born)
            for _when, cell in part.cells[part.landed:end]:
                q.drawPixmap(cell, part.plain, cell)
            q.end()
            part.landed = end
        if end:
            p.drawPixmap(part.x, part.y, part.born)

    def image(self, k):
        image = QImage(self.size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        layers, wide = {}, self.size.width()
        shade = leaving(k)
        for part in sorted(self.parts, key=lambda one: one.down):               # a bal sáv a kártyák fölött van
            u = part.u(k)
            if u < GONE:
                self._body(p, part, u)
            if u >= MOVES or not shade:
                continue
            for when, along, across, veil, f, spread, tone, on in part.grains:
                t = (u - when) / (FLIGHT * (.35 + 1.3 * along / wide) if u > when else FLIGHT)
                if t >= 1 or (t <= 0 and not on):
                    continue
                past = abs(t)
                gone, calm = .25 * past + .75 * past ** 1.7, smooth(past / .55)
                moved = -gone * (along + wide * (.01 + .1 * spread)) if t > 0 else gone * wide * (.25 + .2 * spread)
                if along + moved > wide:
                    continue
                y = part.side + part.span * veil.y(min(1.4, abs(moved) / part.road), f, u)
                layers.setdefault((tone, past < .6), []).append(QPointF(along + moved, across * (1 - calm) + y * calm))
        for (tone, near), points in layers.items():
            p.setPen(QPen(QColor(*tone, round((240 if near else 160) * shade)), self.grain,
                          cap=Qt.PenCapStyle.RoundCap))
            p.drawPoints(points)
        p.end()
        image.setDevicePixelRatio(self.dpr)
        return image

    def close(self):
        self.parts = []


def pixels(size, dpr):
    return QSize(max(1, round(size.width() * dpr)), max(1, round(size.height() * dpr)))


def paint(p, sand, k):
    """→ a homok, amelyik legközelebb rajzol: hiba után már a rajzolt"""
    try:
        image = sand.image(k)
    except Exception:                                        # noqa: BLE001
        sand = again(sand)
        image = sand.image(k)
    p.drawImage(0, 0, image)
    return sand


def make(parts, size, dpr=1.0, grain="little", veil="sand"):
    """A videokártyás homok, vagy ha az nem megy, a rajzolt."""
    try:
        return Homok(parts, size, dpr, grain, veil)
    except Exception:                                        # noqa: BLE001 – régi kártya, hiányzó QtOpenGL csomag
        return RajzoltHomok(parts, size, dpr)


def again(sand, parts=None):
    """A videokártya közben elveszett (pl. frissült a meghajtója): a rajzolt homok folytatja."""
    if parts is None:
        dpr = sand.dpr
        parts = [(QRectF(one.x / dpr, one.y / dpr, one.w / dpr, one.h / dpr), one.pix) for one in sand.parts]
    sand.close()
    return RajzoltHomok(parts, sand.size / sand.dpr, sand.dpr)


class Szel:
    """A szél hangja: a háttérben készül el, és bármikor elhallgattatható."""

    def __init__(self, seconds):
        self.seconds, self.proc = seconds, None
        self.stopped, self.lock = threading.Event(), threading.Lock()
        self.player = intro.player()
        if self.player:
            threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        path = ""
        try:
            # sűrűn átadja a helyet, hogy a kép ne akadjon; amíg készül, a homok már fúj, ezért kicsit rövidebb
            rate = intro.SR // (3 if self.seconds > 30 else 1)
            samples = wind_samples(self.seconds * .93, rate, rest=400)
            if self.stopped.is_set():
                return
            fd, path = tempfile.mkstemp(prefix="kapocs-szel-", suffix=".wav")
            os.close(fd)
            intro.write_wav(path, samples, rate)
            with self.lock:
                if self.stopped.is_set():
                    return
                self.proc = subprocess.Popen(self.player + [path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.proc.wait(timeout=self.seconds + 5)
        except Exception:                                    # noqa: BLE001 – hang nélkül is megy tovább
            self.stop()
        finally:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass

    def stop(self):
        self.stopped.set()
        with self.lock:
            if self.proc is not None and self.proc.poll() is None:
                self.proc.terminate()
