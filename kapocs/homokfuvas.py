"""Homokfúvás: induláskor a Kezdőlap homokból áll össze (a prizma.py hetedik effektje).

Minden szem a képernyő bal szélén kívülről indul, és végig vízszintesen, a saját sorában száll, mind egyforma
sebességgel. Minden első a saját képpontjára érkezik, minden második átszáll a képen, és jobbra kimegy; ezek az egész
képernyő magasságában fújnak, az elején sűrűsödnek, a végére elfogynak. A bal oldal épül fel először, a jobb szélső
utoljára. Egy teljes képernyőhöz több százezer szem kell, ezért a videokártya számolja ki a helyüket (Homok), ablak
nélkül, egy képbe rajzolva. Ha nincs használható videokártya, a RajzoltHomok kevés, nagy szemmel ugyanezt a QPainterrel
mutatja. A képernyővédőnél kérhető (settle), hogy egy szem se szálljon át: mind a
helyére érkezik. Kérésre homokszínű szélfátylak is úsznak a homokkal együtt. Minden helyzet az eltelt időből
számolódik."""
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
from .szelfujas import GONE, SAND, START, wind_samples

GRAINS = ("little", "big")
SECONDS = (5, 10, 15, 30, 60, 90, 120)
DEFAULT = 60                                   # ennyi mp az alap
FRAMES = {"little": 100, "big": 60}            # képkocka másodpercenként
SIZE = {"little": 1, "big": 6}                 # a szem mérete a képernyő valódi képpontjaiban
MOST = 1500000                                 # ennél több szemet a videokártya sem kap
FIRST, WHOLE = .02, 1.2                        # a darabok idejében: üres kép, illetve kiment az utolsó szem is
CROSS = .34                                    # ennyi idő alatt ér át egy szem a képernyőn
SPEED = 1.06 / CROSS                           # képernyőszélesség az idő egységében
SHADES = ("#ecd0a2", "#f6e3c0", "#dcb981", "#e6c795", "#cfa76c", "#f1d9b0")          # a szélfátylak színei
THREADS, STEPS = 36, 48                        # egy fátyol szálai és azok töréspontjai
DRAWN = 2600                                   # a processzorral rajzolt szemek száma


def options(st):
    """(szemcse, másodperc) a beállításokból; hibás értéknél az alap."""
    grain = st.value("glass/sand_grain", GRAINS[0])
    try:
        seconds = int(st.value("glass/sand_seconds", DEFAULT))
    except (TypeError, ValueError):
        seconds = DEFAULT
    return grain if grain in GRAINS else GRAINS[0], seconds if seconds in SECONDS else DEFAULT


def windy(st):
    """Kér-e szélfátylakat a homokhoz; alapból nem."""
    return str(st.value("glass/sand_wind", False)).lower() == "true"


def _vec(color):
    return QVector3D(color.redF(), color.greenF(), color.blueF())


class _Resz:
    """Egy darab a Kezdőlapból: a képe, a helye valódi képpontban, és hogy mikor épül fel."""

    def __init__(self, n, last, rect, pix, size, dpr):
        self.pix, self.n = pix, n                            # n: 0 a fejléc, 1 a bal sáv, a többi kártya
        self.x, self.y = round(rect.x() * dpr), round(rect.y() * dpr)
        self.w, self.h = max(1, pix.width()), max(1, pix.height())
        self.down = n == 1                                   # a bal sáv felülről lefelé épül
        self.length = .573 if n < 2 else .59
        if n < 2:                                            # fejléc, bal sáv
            self.start = -.087 if self.down else -.08
        else:                                                # last: a jobb szélső kártya helye
            self.start = -.07 + .44 * min(1, max(0, self.x) / last) + .02 * self.y / size.height()

    def u(self, k):
        """A törlés ideje visszafelé: 1 fölött még csak úton a homok, START alatt a darab már kész."""
        return 1 - (time_of(k) - self.start) / self.length


def _split(parts, size, dpr):
    last = max([size.width() / 2] + [rect.x() * dpr for rect, _pix in parts[2:]])
    parts = [_Resz(n, last, rect, pix, size, dpr) for n, (rect, pix) in enumerate(parts)]
    return [part for part in parts if not part.pix.isNull()]


def time_of(k):
    return FIRST + k * (WHOLE - FIRST)


def leaving(k):
    """A legvégén elhalványulnak a még átszálló szemek."""
    return max(0.0, min(1.0, (1 - k) * (WHOLE - FIRST) / .03))


COMMON = """#version 120
uniform vec2 screen, origin, size;    // a kép, a darab helye és mérete képpontban
uniform float u, down, grain, seed, now;
const float START = %f, GONE = %f, FIRST = %f, WHOLE = %f, CROSS = %f, SPEED = %f;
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
vec4 place(vec2 at) { return vec4(at / screen * 2. - 1., 0., 1.); }
""" % (START, GONE, FIRST, WHOLE, CROSS, SPEED)

BODY = (COMMON + """
attribute vec4 a;
varying vec2 local;
void main() { local = a.xy * size; gl_Position = place(origin + local); }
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
uniform float gust;
uniform float cols, step, leave, takes, settle;       // settle: 1, ha minden szem beépül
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
    vec4 own = texture2D(image, local / size);
    if (own.a < .06) return;
    float tint = hash(cell, 16.);
    bool second = mod(cell.x + cell.y, 2.) > .5;
    if (second && settle < .5) {                              // átszálló szem: mind a maga idejében indul
        float base = hash(cell, 21.);
        float pick = .8 * hash(cell, 23.) + .2 * hash(cell, 25.); // mire félig ér, teljes; a végén fordítva
        pick += 4. * pick * (1. - pick) * (.022 * sin(pick * 21. + base * 10.7) + .008 * sin(pick * 43. - base * 25.8));
        float s = (now - FIRST - pick * (WHOLE - FIRST - .01 - CROSS)) / CROSS;
        if (s <= 0. || s >= 1.) return;
        float x = s * 1.06 - .03, light = .95 * leave;
        float air = .044 * sin(11.*x - 26.*now + 7.*base) + .019 * sin(23.*x - 46.*now - 17.*base);
        gl_Position = place(vec2(x, base + gust * air) * screen);
        color = vec4(mix(own.rgb, sand * mix(.62, 1., hash(cell, 24.)), .7 + .3 * tint) * light, light);
        return;
    }
    vec2 home = origin + local;
    float left = (u - when(local)) * takes;                   // ennyi idő múlva ér a helyére
    float x = home.x - left * SPEED * screen.x;
    if (left <= 0. || x < 0. || x > (now - FIRST) * SPEED * screen.x) return;
    float air = .044 * sin(11.*x/screen.x - 26.*now + 7.*home.y/screen.y)
              + .019 * sin(23.*x/screen.x - 46.*now - 17.*home.y/screen.y);
    gl_Position = place(vec2(x, home.y + gust * screen.y * air * smoothstep(0., .15, left)));
    // messziről csak kevés látszik: különben a fejléc homokja sűrű csíkban jönne
    // ha mind beépül, minden második már messziről látszik, hogy átszállók nélkül se legyen üres a kép
    float seen = second ? .05 + .95 * hash(cell, 27.) : .015 + .85 * pow(hash(cell, 27.), 10.);
    float light = .94 * (1. - smoothstep(seen, seen * 1.5, (home.x - x) / screen.x)) * leave;
    color = vec4(mix(own.rgb, sand, .35 + .5 * tint) * light, light);
}
""", """#version 120
uniform float grain;
varying vec4 color;
void main() {
    if (grain > 2. && length(gl_PointCoord - .5) > .5) discard;
    gl_FragColor = color;
}
""")

WIND = ("""#version 120
attribute vec4 a;                     // hol tart a képen, hányadik szál, melyik széle, 4 * fátyol + árnyalat
uniform vec2 screen;
uniform float now, thick, power;
uniform vec4 V[6], A[6], B[6], C[6];  // fátyol: (felső, alsó szél, lökések száma, fázisa), két hullám, szín
const float FIRST = %f, LAST = %f, SPEED = %f, HALF = %f;
varying vec3 tone;
varying float light, side;
float height(int n, float s, float f) {   // s: a homokkal együtt úszó hely, ezért a fátyol is vele halad
    return V[n].x + (V[n].y - V[n].x) * f + A[n].x * sin(6.283 * A[n].y * s + A[n].z + A[n].w * f)
           + B[n].x * sin(6.283 * B[n].y * s + B[n].z + B[n].w * f);
}
void main() {
    int n = int(floor(a.w / 4.));
    float x = a.x * 1.04 - .02, s = x - now * SPEED, born = now - x / SPEED;   // born: mikor lépett be a bal szélen
    float gust = smoothstep(-.8, .7, sin(6.283 * V[n].z * s + V[n].w));
    light = power * (.15 + .85 * gust) * smoothstep(FIRST, FIRST + HALF, born)
            * (1. - smoothstep(LAST - HALF, LAST, born));
    side = a.z;
    tone = clamp(C[n].rgb * (a.w - 4. * float(n)), 0., 1.);
    float slope = (height(n, s + .01, a.y) - height(n, s - .01, a.y)) * screen.y / (.02 * screen.x);
    vec2 at = vec2(x, height(n, s, a.y)) * screen + vec2(-slope, 1.) / sqrt(1. + slope * slope) * a.z * thick * .5;
    gl_Position = vec4(at / screen * 2. - 1., 0., 1.);
}
""" % (FIRST, WHOLE - .01 - CROSS, SPEED, CROSS / 2), """#version 120
varying vec3 tone;
varying float light, side;
void main() {
    float alpha = light * smoothstep(1., .4, abs(side));
    gl_FragColor = vec4(tone * alpha, alpha);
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


# A por a szélfátylak kis felbontású pufferében készül, a szemcsék órájával.
CLOUD = (COPY[0], """#version 120
varying vec2 at;
uniform float progress;
float randomCell(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * vec3(.1031, .1030, .0973));
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}
float field(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f*f*(3.-2.*f);
    return mix(mix(randomCell(i), randomCell(i+vec2(1.,0.)), f.x),
               mix(randomCell(i+vec2(0.,1.)), randomCell(i+vec2(1.)), f.x), f.y);
}
void main() {
    float t = progress;
    vec2 p = vec2(4.*at.x - 14.7*t, 8.*at.y);
    p.y += .8*sin(p.x*1.6 + at.y*7. + t*8.) + .42*sin(p.x*3.1 - t*3.);
    p += vec2(field(p+vec2(t*4.,0.)),field(p*.78-vec2(0.,t*3.))) * 1.4;
    float dust = .53*field(p)+.27*field(p*2.15)+.14*field(p*4.4)+.06*field(p*9.);
    float edge = 1.56*t-.28-at.x+.12*sin(12.*at.y+8.*t);
    float alpha = (.12+.44*exp(-16.*edge*edge))*smoothstep(.38,.84,dust);
    alpha *= smoothstep(0.,.11,t)*(1.-smoothstep(.78,1.,t));
    vec3 tint = mix(vec3(.58,.31,.12), vec3(1.,.86,.55),dust);
    gl_FragColor = vec4(tint*alpha,alpha);
}
""")


def _breeze():
    """Hat fátyol az egész képernyő magasságában: → a WIND négy tömbje."""
    u, out = random.uniform, ([], [], [], [])
    for i, color in enumerate(random.sample(SHADES, len(SHADES))):
        middle, wide = (i + .5) / len(SHADES), u(.07, .16)
        color = QColor(color)
        for one, values in zip(out, ((middle - wide, middle + wide, u(.5, .9), u(0, 6.3)),
                                     (u(.04, .08), u(.5, .9), u(0, 6.3), u(.8, 1.9)),
                                     (u(.012, .03), u(1.3, 2.1), u(0, 6.3), u(-2.8, 2.8)),
                                     (color.redF(), color.greenF(), color.blueF(), 1))):
            one.append(QVector4D(*values))
    return out


class Homok:
    """A videokártyával rajzolt homok. image(k): a kész kép (0 ≤ k < 1), átlátszó háttérrel."""

    require_hardware = True  # A programban a szoftveres OpenGL helyett a RajzoltHomok gyorsabb.

    def __init__(self, parts, size, dpr=1.0, grain="little", wind=False, settle=False, gust=False):
        self.gust = gust
        self.settle = settle
        self.context = self.surface = None
        self.frame = self.soft = None
        self.wind = _breeze() if wind else None              # átrendeződés után is ugyanazok a fátylak
        self.textures, self.programs, self.buffers, self.places = [], {}, {}, {}
        self.size = pixels(size, dpr)
        self.dpr, self.grain = dpr, SIZE.get(grain, 1)
        self.parts = _split(parts, self.size, self.dpr)
        try:
            self._open()
        except Exception:
            self.close()
            raise

    def spare(self, parts):
        """Ugyanez videokártya nélkül."""
        return RajzoltHomok(parts, self.size / self.dpr, self.dpr, grain="little" if self.grain == 1 else "big", settle=self.settle, gust=self.gust)

    def move(self, parts):
        """Közben átrendeződtek a kártyák: új képek és helyek, a többi marad."""
        if not self.context.makeCurrent(self.surface):
            raise RuntimeError("az OpenGL már nem használható")
        try:
            for texture in self.textures:
                texture.destroy()
            self.parts = _split(parts, self.size, self.dpr)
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
            if self.require_hardware and any(name in self.renderer.lower() for name in ("llvmpipe", "softpipe", "swrast", "software")):
                raise RuntimeError("csak processzorral számolt OpenGL van")
            self._load()
        finally:
            self.context.doneCurrent()

    def _compile(self, sources):
        """sources: (név, (csúcsok, képpontok programja)) párok."""
        from PyQt6.QtOpenGL import QOpenGLShader, QOpenGLShaderProgram
        for name, (vertex, fragment) in sources:
            program = QOpenGLShaderProgram()
            if not (program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, vertex)
                    and program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, fragment)):
                raise RuntimeError(program.log())
            program.bindAttributeLocation("a", 0)
            if not program.link():
                raise RuntimeError(program.log())
            self.programs[name] = program

    def _load(self):
        from PyQt6.QtOpenGL import QOpenGLFramebufferObject
        sources = (("body", BODY), ("grain", GRAIN), ("wind", WIND), ("copy", COPY))
        if self.wind is not None and self.gust:
            sources += (("cloud", CLOUD),)
        self._compile(sources[:2] if self.wind is None else sources)
        self.frame = QOpenGLFramebufferObject(self.size)
        if not self.frame.isValid():
            raise RuntimeError("nem fér el a kép")
        square = array.array("f", (0, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0))
        self._buffer("square", square, 4)
        if self.wind is not None:
            self._load_wind()
        self._load_parts()

    def _load_wind(self):
        from PyQt6.QtOpenGL import QOpenGLFramebufferObject
        self.soft = QOpenGLFramebufferObject(self.size / (2 if self.grain == 1 and not self.gust else 4))      # ettől selymesek
        if not self.soft.isValid():
            raise RuntimeError("nem fér el a kép")
        tones = (1 / 1.4, 1 / 1.15, 1.0, 1.2, 1.0, 1 / 1.15)
        threads = array.array("f")
        for which in range(len(SHADES)):
            for n in range(THREADS):
                f, tone = n / (THREADS - 1), 4 * which + tones[int(n * 18 / THREADS) % 6]
                for i in range(STEPS):
                    s, e = i / STEPS, (i + 1) / STEPS
                    threads.extend((s, f, -1, tone, e, f, -1, tone, e, f, 1, tone,
                                    s, f, -1, tone, e, f, 1, tone, s, f, 1, tone))
        self._buffer("threads", threads, 4)

    def _blow(self, now):
        """A fátylak kisebb képre kerülnek, és onnan simítva a homok alá."""
        gl, program = self.gl, self.programs["wind"]
        self.soft.bind()
        gl.glViewport(0, 0, self.soft.width(), self.soft.height())
        gl.glClear(0x4000)
        if self.gust:
            cloud = self.programs["cloud"]
            cloud.bind()
            self._set(cloud, "progress", (now - FIRST) / (WHOLE - FIRST))
            self._draw(cloud, "square")
        program.bind()
        for name, value in (("screen", QVector2D(self.size.width(), self.size.height())), ("now", now),
                            ("thick", self.size.height() * .02), ("power", .07)):
            self._set(program, name, value)
        for name, values in zip("VABC", self.wind):
            key = program, name
            if key not in self.places:
                self.places[key] = program.uniformLocation(name)
            program.setUniformValueArray(self.places[key], values)
        self._draw(program, "threads")
        self.frame.bind()
        gl.glViewport(0, 0, self.size.width(), self.size.height())
        gl.glBindTexture(0x0DE1, self.soft.texture())
        gl.glTexParameteri(0x0DE1, 0x2801, 0x2601)
        gl.glTexParameteri(0x0DE1, 0x2800, 0x2601)
        program = self.programs["copy"]
        program.bind()
        self._draw(program, "square")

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

    def _use(self, name, part, u, now):
        program = self.programs[name]
        program.bind()
        n = self.parts.index(part)
        for key, value in (("u", u), ("now", now), ("down", float(part.down)), ("grain", float(self.grain)),
                           ("seed", n * .173), ("screen", QVector2D(self.size.width(), self.size.height())),
                           ("origin", QVector2D(part.x, part.y)), ("size", QVector2D(part.w, part.h))):
            self._set(program, key, value)
        return program

    def _draw(self, program, name, count=None):
        buffer, width, whole = self.buffers[name]
        buffer.bind()
        program.enableAttributeArray(0)
        program.setAttributeBuffer(0, 0x1406, 0, width)
        self.gl.glDrawArrays(0 if name == "grains" else 4, 0, whole if count is None else min(count, whole))
        program.disableAttributeArray(0)
        buffer.release()

    def image(self, k):
        if self.context is None or not self.context.makeCurrent(self.surface):
            raise RuntimeError("az OpenGL már nem használható")
        gl, now = self.gl, time_of(k)
        try:
            live = [(part, part.u(k), texture) for part, texture in zip(self.parts, self.textures)]
            gl.glDisable(0x0B71)                                                # mélység
            gl.glEnable(0x0BE2)                                                 # keverés
            gl.glBlendFunc(1, 0x0303)
            gl.glEnable(0x8642)                                                 # a szemek mérete és kerek alakja
            gl.glEnable(0x8861)
            gl.glClearColor(0, 0, 0, 0)
            self.frame.bind()
            gl.glViewport(0, 0, self.size.width(), self.size.height())
            gl.glClear(0x4000)
            gl.glActiveTexture(0x84C0)
            for part, u, texture in sorted(live, key=lambda one: one[0].down):  # a kinyílt bal sáv a kártyák fölött van
                if u < GONE:
                    texture.bind()
                    self._draw(self._use("body", part, u, now), "square")
            if self.wind is not None and 0 < k < 1:
                self._blow(now)
            leave = leaving(k)
            for (part, u, texture), (cols, rows) in zip(live, self.counts):
                if leave > 0:
                    texture.bind()
                    program = self._use("grain", part, u, now)
                    self._set(program, "cols", float(cols))
                    self._set(program, "step", float(self.step))
                    self._set(program, "leave", leave)
                    self._set(program, "gust", float(self.gust))
                    self._set(program, "settle", float(self.settle))
                    self._set(program, "takes", part.length)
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
    """Ugyanez videokártya nélkül: kevés, nagy szem, hogy lassú gépen se akadjon."""

    def __init__(self, parts, size, dpr=1.0, grain="big", settle=False, gust=False):
        self.gust = gust
        self.settle = settle
        self.size = pixels(size, dpr)
        self.dpr = dpr
        rnd = random.Random()
        self.parts = _split(parts, self.size, dpr)
        area = sum(part.w * part.h for part in self.parts)
        self.cell = max(4, round(math.sqrt(area / 24000)))
        self.grain = SIZE[grain] if gust else max(3.0, self.cell * .5)
        if gust:
            self.cell = max(2, round(math.sqrt(area / 48000)))
        drawn = 16000 if gust else DRAWN
        for part in self.parts:
            self._sand(part, rnd, max(12, round(drawn * part.w * part.h / max(1, area))))
        self.count = sum(len(part.grains) for part in self.parts)

    def spare(self, parts):
        return RajzoltHomok(parts, self.size / self.dpr, self.dpr, grain="little" if self.grain == 1 else "big", settle=self.settle, gust=self.gust)

    def move(self, parts):
        self.__init__(parts, self.size / self.dpr, self.dpr, grain="little" if self.grain == 1 else "big", settle=self.settle, gust=self.gust)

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
            second = len(part.grains) % 2
            if second and not self.settle:                   # átszálló szem: (mikor indul, milyen magasan)
                pick = .8 * rnd.random() + .2 * rnd.random()  # mire félig ér, teljes erejű; a végén fordítva
                part.grains.append((FIRST + pick * (WHOLE - FIRST - .01 - CROSS), None, rnd.random(), 0, tone))
            else:
                seen = .05 + .95 * rnd.random() if second else .03 + .85 * rnd.random() ** 10    # messziről kevés látszik
                part.grains.append((when, part.x + x, part.y + y, seen, tone))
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
        layers, wide, high = {}, self.size.width(), self.size.height()
        shade, now = leaving(k), time_of(k)

        def drift(x, y):
            return high * (.044 * math.sin(11*x - 26*now + 7*y) + .019 * math.sin(23*x - 46*now - 17*y))

        for part in sorted(self.parts, key=lambda one: one.down):               # a bal sáv a kártyák fölött van
            u = part.u(k)
            if u < GONE:
                self._body(p, part, u)
            if not shade:
                continue
            for when, along, across, seen, tone in part.grains:
                if along is None:
                    s = (now - when) / CROSS
                    if 0 < s < 1:
                        x = s * 1.06 - .03
                        y = across * high + (drift(x, across) if self.gust else 0)
                        layers.setdefault(tone, []).append(QPointF(x * wide, y))
                    continue
                left = (u - when) * part.length * SPEED * wide                  # ennyire van még a helyétől
                if 0 < left < seen * wide and 0 < along - left < (now - FIRST) * SPEED * wide:
                    if self.gust:
                        f = min(1., left / (.15 * SPEED * wide))
                        across += drift((along-left)/wide, across/high) * f*f*(3-2*f)
                    layers.setdefault(tone, []).append(QPointF(along - left, across))
        for tone, points in layers.items():
            p.setPen(QPen(QColor(*tone, round(240 * shade)), self.grain, cap=Qt.PenCapStyle.RoundCap))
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


def make(parts, size, dpr=1.0, grain="little", wind=False, settle=False, gust=False):
    """A videokártyás homok, vagy ha az nem megy, a rajzolt. settle: minden szem beépül, egy sem száll át a képen."""
    try:
        return Homok(parts, size, dpr, grain, wind, settle, gust=gust)
    except Exception:                                        # noqa: BLE001 – régi kártya, hiányzó QtOpenGL csomag
        return RajzoltHomok(parts, size, dpr, grain=grain, settle=settle, gust=gust)


def again(sand, parts=None):
    """A videokártya közben elveszett (pl. frissült a meghajtója): a rajzolt homok folytatja."""
    if parts is None:
        dpr = sand.dpr
        parts = [(QRectF(one.x / dpr, one.y / dpr, one.w / dpr, one.h / dpr), one.pix) for one in sand.parts]
    sand.close()
    return sand.spare(parts)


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
