"""Villám: a forrás fentről lefelé csillogó porrá mállik, vastag, elágazó villám köti össze az új hellyel, és ott a fájl lentről
fölfelé épül fel. Mindkettő fölött ugyanolyan fényszálak kavarognak. Hogy hol tart a művelet, azt a fogyó és az épülő fájl mutatja.

A villám nem hajladozik: mozdulatlanul áll, majd a forrásból új indul, kb. harmad másodperc alatt átfut a célig, és a régi mögötte
eltűnik. A főág végig vastag; minden mellékág a tövétől egyenletesen vékonyodik, és ami belőle ágazik ki, az már vékonyabban indul.
Másoláskor az eredeti a végén visszaépül.

Másolás és áthelyezés (Villam), be- és kicsomagolás (Csomagolo), rövid művelet (VillamSzallo), törlés (VillamTorles) és a Beállítások
kipróbálása (VillamProba); mindegyik ugyanazt rajzolja (Jelenet). A villám és a por képét a videokártya adja (VillamGep); ahol nincs
használható (usable), ott a Forgószél (forgoszel.py) megy helyette. A villámnak saját választható színe van (Szinek); alapból kék."""
import array
import bisect
import functools
import math
import os
import random
from types import SimpleNamespace

from PyQt6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QBrush, QColor, QPainter, QPixmap, QRadialGradient, QRegion, QVector2D, QVector3D, QVector4D
from PyQt6.QtWidgets import QStyleOptionViewItem

from . import homokcso, orveny, porszallas
from .fajlikonok import document_icon
from .szelfujas import STAGGER, Kep, Szelfujas

START, RUN, BEHIND = .05, .30, .13             # mikor indul az első villám, mennyi idő alatt ér át, mennyivel később tűnik el a régi (mp)
END = 1.9                                      # a művelet vége után ennyi ideig tart még a látvány
GIVE = END - .45                               # ekkor már a nézet rajzolja a kész ikont, ez a réteg pedig elhalványul fölötte
CLEAR = 1.35                                   # ekkorra tűnik el minden az elfogyott fájl helyéről
BRIEF = 3.2                                    # rövid műveletnél ennyi idő alatt fogy el, illetve épül fel egy ikon
CRUMBLE = 1.9                                  # törlésnél ennyi idő alatt fogy el
DROP, STRIKE = .20, .65                        # törlésnél ennyi idő alatt csap le a villám, és ennyivel a kezdet után mállik szét a fájl
DRIFT = .10                                    # a szivárvány színei ennyivel vándorolnak másodpercenként (1: a teljes sor)
THICK = .031                                   # a főág vastagsága az ikon magasságához képest
GRAINS = 12000                                 # ennyi porszem élhet egyszerre egy villám körül
CORNERS = ((0, -1), (1, -1), (1, 1), (0, -1), (1, 1), (0, 1))
WHITE, ICE, CYAN, BLUE, PURPLE, WARM, HAZE, FOAM, DIM, ASH = range(10)                          # a por színei, a Szinek szerint
COLD = ((.92, .97, 1.), (.70, .90, 1.), (.38, .82, 1.), (.34, .58, 1.), (.58, .52, 1.), (1., .84, .66), (.38, .74, .92), (.62, .86, 1.),
        (.30, .66, .84), (.85, .80, .78))      # az alap, kék villámhoz
COLOR_KEY = porszallas.BOLT_KEY                # a színe (porszallas.color_key)

# Egy szakasz: a: a két vége; b: vastagság elöl, hátul, a ragyogás sugara, melegség (0..1); c: sarok, fényerő elöl, hátul
BOLT = ("""#version 120
attribute vec4 a; attribute vec4 b; attribute vec4 c;
uniform vec2 screen, origin;
uniform float dpr, size, tones, drift;                       // size: az ikon magassága, tones: hány választott szín van (0: kék)
uniform vec3 tints[8];
varying vec2 p, one, two, power;
varying vec4 look;
varying vec3 tint;
void main() {
    one = (a.xy - origin) * dpr; two = (a.zw - origin) * dpr;
    vec2 d = two - one;
    float l = length(d);
    d = l > .001 ? d / l : vec2(1., 0.);
    look = vec4(b.xyz * dpr, b.w); power = c.zw;
    p = mix(one, two, c.x) + d * (c.x * 2. - 1.) * look.z + vec2(-d.y, d.x) * c.y * look.z;
    gl_Position = vec4(p / screen * 2. - 1., 0., 1.);
    tint = vec3(0.);
    if (tones > .5) {                                        // több szín a helye szerint megy át egymásba (Szinek.near)
        vec2 place = mix(a.xy, a.zw, c.x);
        float at = fract(place.x / (9. * size) + place.y / (5. * size) - drift) * tones, next = floor(at) + 1.;
        tint = mix(tints[int(floor(at))], tints[int(next < tones ? next : 0.)], smoothstep(.2, .8, fract(at)));
    }
}
""", """#version 120
varying vec2 p, one, two, power;
varying vec4 look;
varying vec3 tint;
uniform float tones;
uniform float now, u;                                        // now: a pislákoló fényerő
void main() {
    vec2 d = two - one;
    float t = clamp(dot(p - one, d) / max(dot(d, d), .001), 0., 1.), far = length(p - one - d * t);
    float h = .5 * mix(look.x, look.y, t), k = mix(power.x, power.y, t) * now, warm = clamp(look.w, 0., 1.);
    float thin = min(1., h / .60);                           // a képpontnál vékonyabb szál halványabb, nem szaggatott
    h = max(h, .60);
    float edge = min(1., (1. - clamp(far / look.z, 0., 1.)) * 1.8);
    edge *= edge * (3. - 2. * edge);
    float in1 = h * .66, core = (1. - smoothstep(in1 - .5, in1 + .5 + h * .50, far)) * thin * k;
    float rim = exp(-max(0., far - in1) / (h * .62 + .35)) * (1. - core) * thin * k, bright = smoothstep(.10, .75, k * thin);
    float glow = exp(-max(0., far - h * .4) / (look.z * .175)) * k * mix(thin * thin, 1., bright);
    glow *= smoothstep(.05, .6, k) * smoothstep(.005 * u, .022 * u, h * 2.);
    vec3 cold = mix(vec3(.40, .56, .64), vec3(.90, 1., 1.), bright) * core + vec3(.30, .74, .90) * rim * .72 + vec3(.20, .54, .86) * glow * .92;
    vec3 fire = mix(vec3(.80, .72, .66), vec3(1., .97, .92), bright) * core + vec3(.80, .62, .50) * rim * .6 + vec3(.62, .52, .50) * glow * .70;
    if (tones > .5) {
        cold = mix(mix(vec3(.60), tint, .40), mix(vec3(1.), tint, .10), bright) * core + mix(tint, vec3(1.), .12) * rim * .68 + tint * glow * .80;
        fire = mix(vec3(.74), vec3(1.), bright) * core + mix(tint, vec3(1.), .55) * rim * .5 + mix(tint, vec3(.6), .4) * glow * .5;
    }
    vec3 light = mix(cold, fire, warm) * edge;
    gl_FragColor = vec4(light, max(light.r, max(light.g, light.b)));
}
""")

# A porszemek a születésük óta eltelt időből tudják, hol járnak: a processzornak csak az újakat kell megadnia.
RISE, CROSS, SPARK, TWIST, SETTLE, NEAR = range(6)             # a porszemek fajtái
DUST = ("""#version 120
attribute vec4 a; attribute vec4 b; attribute vec4 c;       // hely, születés, élet | sebesség, méret, fajta | szín, mag
uniform vec2 screen, origin;
uniform float dpr, now, u;
uniform vec4 road1, road2, goal, swirl, goal2, swirl2;      // goal, swirl: a fényszálak az épülő fájl fölött; 2: a porladó fölött
varying vec4 color;
varying vec3 shape;
float any(float n) { return fract(sin(n * 91.345 + 13.7) * 47453.5453); }
vec2 way(float t) {
    float k = 1. - t;
    return road1.xy * k * k * k + 3. * road1.zw * k * k * t + 3. * road2.xy * k * t * t + road2.zw * t * t * t;
}
vec2 spiral(vec4 g, vec4 w, float phase, float h, float wide) {               // h: 0 a törésnél, 1 a tetején
    float turn = phase + h * w.y - now * w.z, r = g.z * wide * (.42 + .86 * sin(3.1416 * pow(h, .66))) * (1. - .36 * h);
    return vec2(g.x + cos(turn) * r, g.y - h * w.x + sin(turn) * r * .34);
}
void main() {
    float age = now - a.z, q = age / a.w, kind = floor(b.w + .5), s = c.w, slow = (1. - exp(-1.7 * age)) / 1.7, size = b.z;
    float k = smoothstep(0., .06, q) * (1. - smoothstep(.55, 1., q));
    vec2 p = a.xy;
    if (q < 0. || q >= 1.) { gl_Position = vec4(9.); gl_PointSize = 1.; return; }
    bool spark = kind > 1.5 && kind < 2.5;
    if (kind < .5 || spark) {                                // felszálló por, illetve lebegő szikra
        p += b.xy * slow + vec2(sin(age * (1.1 + 1.7 * s) + s * 40. + p.y * .02) * .10, -.09 * age) * u * age;
        p.x += sin(p.y * 6.283 / u * .8 + now * .9 + s * 1.5) * .05 * u * min(1., age);
    } else if (kind < 1.5) {                                 // a villámmal átjutó por: végig az úton, a fényszálakon le a törésre
        float off = any(s) - .5;
        if (q < .30) {
            float t = q / .30;
            p = mix(a.xy + b.xy * slow, road1.xy, t * t * t) + vec2(sin(t * 3.14 + s * 9.) * .06, -sin(t * 3.14) * .14) * u;
        } else if (q < .58) {
            float t = (q - .30) / .28, wave = t * distance(road1.xy, road2.zw) / u * 3.3 - now * 1.1 + floor(s * 2.) * 2.6;
            vec2 dir = normalize(way(min(1., t + .02)) - way(max(0., t - .02)) + vec2(.001, 0.));
            p = way(t) + vec2(-dir.y, dir.x) * u * sin(3.1416 * t) * (.17 * sin(wave) + off * .16);
        } else {
            float t = (q - .58) / .42, h = (.25 + .75 * any(s + 3.)) * (1. - t) * smoothstep(0., .3, t) * 1.3;
            vec2 land = vec2(goal.x + (any(s + 5.) * 2. - 1.) * goal.z * .95, 0.);
            land.y = goal.y + goal.w * (land.x - goal.x);
            p = mix(road2.zw, spiral(goal, swirl, floor(any(s + 7.) * 3.) * 2.094 + off, min(1., h), 1. + off * .3), smoothstep(0., .32, t));
            p = mix(p, land, smoothstep(.60, 1., t));
        }
        k = smoothstep(0., .05, q) * (1. - smoothstep(.93, 1., q)) * (1. - .72 * smoothstep(.12, .28, q) * (1. - smoothstep(.32, .46, q)));
    } else if (kind > 4.5) {                                 // a villámot kísérő finom fénypor
        p += b.xy * slow + vec2(sin(age * 3. + s * 40.), cos(age * 2.6 + s * 70.)) * .022 * u * min(1., age * 3.);
        k = smoothstep(0., .12, q) * (1. - smoothstep(.35, 1., q));
    } else if (kind < 3.5) {                                 // a fényszálakat követő por: a porladó fájlnál fölfelé, az épülőnél lefelé
        bool left = a.y > .5;
        p = spiral(left ? goal2 : goal, left ? swirl2 : swirl, a.x, left ? q : 1. - q, 1. + (any(s) - .5) * .30);
        p += (vec2(any(s + 1.), any(s + 2.)) - .5) * u * .13;
        k *= (left ? swirl2.w : swirl.w) * .75;
    } else {                                                 // a törésre leülő szemek
        float t = min(1., q * 1.25);
        p += vec2(b.x * (1. - t), -b.y * (1. - t * t));
        k = smoothstep(0., .1, q) * (1. - smoothstep(.8, 1., q));
    }
    float lit = .62 + .38 * sin(now * (5. + 15. * any(s + 9.)) + s * 60.);
    color = vec4(c.rgb * k * (spark ? .55 + .45 * lit : lit), 1.);
    shape = vec3(s * 6.283 + now * (any(s + 4.) - .5) * 5., spark ? 1. : 0., .25 + .75 * any(s + 6.));
    gl_PointSize = max(1.25, size * dpr);
    gl_Position = vec4((p - origin) * dpr / screen * 2. - 1., 0., 1.);
}
""", """#version 120
varying vec4 color;
varying vec3 shape;
void main() {
    vec2 q = gl_PointCoord * 2. - 1.;
    float c = cos(shape.x), s = sin(shape.x);
    vec2 r = vec2(c * q.x + s * q.y, c * q.y - s * q.x);
    if (shape.y > .5) {
        float d = length(r * vec2(1., mix(1.9, 1., step(.55, shape.z)))), g = max(0., 1. - d);
        vec3 light = color.rgb * (exp(-d * 3.6) * 1.15 * g + .12 * g * g) + vec3(max(color.r, max(color.g, color.b))) * exp(-d * d * 55.);
        gl_FragColor = vec4(min(vec3(1.), light), 1.);
    } else
        gl_FragColor = vec4(color.rgb * (1. - smoothstep(.45, 1., length(r / vec2(1., shape.z)))), 1.);
}
""")


# ---------------------------------------------------------------- a színek
class Szinek:
    """Egy választott szín a villámhoz; shades nélkül a kék. tints: a videokártyának, bowls: a por színei, választott színenként egy sor."""

    def __init__(self, shades=()):
        colors = [QColor(c) for c in shades]
        several = len(colors) > 3                            # szivárvány: az egész sor; egyébként az első a szín, a másik kettő az árnyalatai
        self.tints = [self._vivid(c) for c in (colors[:8] if several else colors[:1])]
        self.bowls = [COLD]
        if self.tints:
            deep = self.tints if several else [self._vivid(colors[-1])]
            self.bowls = [(self._pale(one, .90), self._pale(one, .55), self._pale(one, .15), low, self._pale(low, .30), self._pale(one, .72),
                           self._pale(one, .20), self._pale(one, .50), self._pale(one, .05), self._pale(one, .80)) for one, low in zip(self.tints, deep)]

    @staticmethod
    def _vivid(color):
        """Fényként: a sötét szín is világít, a fekete fehér lesz."""
        parts = color.redF(), color.greenF(), color.blueF()
        most = max(parts)
        return tuple(q / most for q in parts) if most > .02 else (1., 1., 1.)

    @staticmethod
    def _pale(color, k):
        return tuple(q + (1. - q) * k for q in color)

    def near(self, x, y, u, t):
        """A szín ezen a helyen, ugyanúgy, ahogy a videokártya számolja."""
        at = (x / (9 * u) + y / (5 * u) - t * DRIFT) % 1 * len(self.tints)
        n = min(len(self.tints) - 1, int(at))
        q = ease((at - n - .2) / .6)
        return tuple(a + (b - a) * q for a, b in zip(self.tints[n], self.tints[(n + 1) % len(self.tints)]))

    def glow(self, x, y, u, t, base) -> QColor:
        """A derengés színe; base: a kék villámé, a választott szín ugyanolyan erős lesz."""
        if not self.tints:
            return QColor(*base)
        most, light = max(base) / 255, min(base) / max(base)
        return QColor.fromRgbF(*(most * (light * .8 + (1 - light * .8) * q) for q in self.near(x, y, u, t)))


@functools.lru_cache(16)
def _colors(names):
    return Szinek(names)


def colors_of(shades) -> Szinek:
    return _colors(tuple(QColor(c).name() for c in shades))


# ---------------------------------------------------------------- a videokártya
def packed(segs):
    """A szakaszok táblája a videokártyának: mindegyik két háromszög."""
    data = []
    for one in segs:
        base, light = one[:8], one[8:]
        for corner in CORNERS:
            data += base
            data += corner
            data += light
    return array.array("f", data)


class VillamGep(homokcso.Cso):
    """image(zone, items): a zone (főablakbeli hely) képe. Egy elem: segs (ax, ay, bx, by, vastagság elöl, hátul, a ragyogás sugara,
    melegség, fényerő elöl, hátul), colors (Szinek), still (a mozdulatlan villámok kész táblái: packed), dust (a porszemek táblája), tell (a por
    programjának értékei), life (a fény pislákolása)."""

    def _load(self):
        self._compile((("bolt", BOLT), ("dust", DUST)))

    def _run(self, name, mode):
        program, (held, _width, count) = self.programs[name], self.buffers[name]
        held.bind()
        places = [program.attributeLocation(key) for key in "abc"]
        for n, at in enumerate(places):
            program.enableAttributeArray(at)
            program.setAttributeBuffer(at, 0x1406, 16 * n, 4, 48)
        self.gl.glDrawArrays(mode, 0, count)
        for at in places:
            program.disableAttributeArray(at)
        held.release()
        program.release()

    def _bolts(self, zone, items, screen):
        data = array.array("f")
        for item in items:
            for still in item.still:
                data += still
            data += packed(item.segs)
        if data:
            self._buffer("bolt", data, 12)
            program = self.programs["bolt"]
            program.bind()
            for name, value in (("screen", screen), ("origin", QVector2D(zone.x(), zone.y())), ("dpr", float(self.dpr)),
                                ("now", float(items[0].life)), ("u", items[0].tell["u"] * self.dpr)):
                self._set(program, name, value)
            tints = items[0].colors.tints
            for name, value in (("size", items[0].tell["u"]), ("tones", len(tints)), ("drift", items[0].tell["now"] * DRIFT % 1)):
                self._set(program, name, float(value))
            if tints:
                self._many(program, "tints", [QVector3D(*tints[n % len(tints)]) for n in range(8)])
            self._run("bolt", 4)

    def _dust(self, zone, item, screen):
        self._buffer("dust", item.dust, 12)
        program = self.programs["dust"]
        program.bind()
        for name, value in (*item.tell.items(), ("screen", screen), ("origin", QVector2D(zone.x(), zone.y())), ("dpr", float(self.dpr))):
            self._set(program, name, value)
        self._run("dust", 0)

    def image(self, zone, items):
        from PyQt6.QtOpenGL import QOpenGLFramebufferObject
        if self.context is None or not self.context.makeCurrent(self.surface):
            raise RuntimeError("az OpenGL már nem használható")
        gl = self.gl
        try:
            size = QSize(max(1, round(zone.width() * self.dpr)), max(1, round(zone.height() * self.dpr)))
            if self.frame is None or size != self.size:
                self.frame, self.size = QOpenGLFramebufferObject(size), size
                if not self.frame.isValid():
                    raise RuntimeError("nem fér el a kép")
            for one in (0x0BE2, 0x8642, 0x8861):                                # keverés, a szemek mérete és kerek alakja
                gl.glEnable(one)
            gl.glDisable(0x0B71)
            gl.glClearColor(0, 0, 0, 0)
            self.frame.bind()
            gl.glViewport(0, 0, size.width(), size.height())
            gl.glClear(0x4000)
            screen = QVector2D(size.width(), size.height())
            gl.glBlendFunc(1, 1)
            gl.glBlendEquation(0x8008)                                          # a legfényesebb marad: a töréseknél nincs világosabb pötty
            self._bolts(zone, items, screen)
            gl.glBlendEquation(0x8006)
            gl.glBlendFunc(1, 0x0301)                                           # a por ráfényesít, de nem ég ki
            for item in items:
                self._dust(zone, item, screen)
            image = self.frame.toImage(False)
            self.frame.release()
        finally:
            self.context.doneCurrent()
        image.setDevicePixelRatio(self.dpr)
        return image


class VillamKep(porszallas.CsoKep):
    MODE = QPainter.CompositionMode.CompositionMode_Plus     # fény: hozzáadódik ahhoz, ami alatta van

    def make(self, dpr):
        return VillamGep(dpr)

    def draw(self, zone, dpr, items) -> bool:
        """A Reteg a szálló ikonokat adja át (VillamSzallo). Ha közben elmegy a videokártya, onnantól a Forgószél megy helyette."""
        was = self.on
        if was and not super().draw(zone, dpr, [one.item() if isinstance(one, VillamSzallo) else one for one in items]):
            _USABLE[:] = [False]
        return self.on


_USABLE = []


def usable() -> bool:
    """Van-e videokártya, amely ezt ki tudja rajzolni. Csak egyszer nézi meg."""
    return porszallas.works(_USABLE, VillamGep)


# ---------------------------------------------------------------- segítségek
def ease(x):
    x = max(0., min(1., x))
    return x * x * (3 - 2 * x)


_TABLE = [random.Random(7 * i + 3).uniform(-1, 1) for i in range(4096)]


def rough(i, seed):
    """Az i. véletlen szám -1 és 1 között; ugyanarra mindig ugyanaz."""
    return _TABLE[(int(i) * 73 + int(seed) * 1931 + 17) & 4095]


def wavy(x, seed):
    """Sima véletlen hullámzás -1 és 1 között."""
    i = math.floor(x)
    a, b = rough(i, seed), rough(i + 1, seed)
    return a + (b - a) * ease(x - i)


def rounded(points):
    """A sarkok enyhe lekerekítése: (x, y, ...) pontsor."""
    if len(points) < 3:
        return points
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        out += [tuple(.76 * p + .24 * q for p, q in zip(a, b)), tuple(.24 * p + .76 * q for p, q in zip(a, b))]
    return out + [points[-1]]


_FRAMES = {}


def solid(box, pix) -> QRectF:
    """Az ikon tényleges helye: az átlátszó szélei nélkül."""
    box, key = QRectF(box), pix.cacheKey()
    if key not in _FRAMES:
        if len(_FRAMES) > 300:
            _FRAMES.clear()
        image = pix.toImage()
        w, h = max(1, image.width()), max(1, image.height())
        spots = [(x, y) for x in range(0, w, 2) for y in range(0, h, 2) if image.pixelColor(x, y).alpha() > 150]
        xs, ys = [x for x, _ in spots] or [0, w - 2], [y for _, y in spots] or [0, h - 2]
        _FRAMES[key] = min(xs) / w, min(ys) / h, (max(xs) + 2) / w, (max(ys) + 2) / h
    a, b, c, d = _FRAMES[key]
    return QRectF(box.x() + a * box.width(), box.y() + b * box.height(), (c - a) * box.width(), (d - b) * box.height())


def dressed(view, icon, pix, box) -> QPixmap:
    """Az ikon úgy, ahogy a nézet rajzolja: az alján derengő színes fénnyel és a napszak fényével."""
    under = getattr(view.itemDelegate(), "under", None)
    if under is None or QSize(256, 160) in icon.availableSizes():                # a képek előnézetén nincs ilyen
        return pix
    full, place = QPixmap(pix), QRect(0, 0, box.width(), box.height())
    p = QPainter(full)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    under.paint_inside(p, QStyleOptionViewItem(), icon, place)
    under.paint_sun(p, icon, place)
    p.end()
    return full


class Morzsa:
    """Egy ikon, amely kerek szemcsénként fogy fentről lefelé (erode) vagy épül lentről fölfelé; mindkettő vissza is játszható.
    side: merre van a villám (1: jobbra); arrafelé mélyebb a törés."""

    def __init__(self, pix, erode, side):
        self.erode, self.side, self.laid = erode, side, 0
        self.pix = QPixmap(pix)
        self.pix.setDevicePixelRatio(1)
        self.image = image = self.pix.toImage()
        self.w, self.h = w, h = max(1, image.width()), max(1, image.height())
        rnd, g = random.Random(7), max(1.4, h / 66)
        cells, xs, ys = [], [], []
        for row in range(math.ceil(h / g)):
            for column in range(math.ceil(w / g)):
                x, y = column * g, row * g
                if image.pixelColor(min(w - 1, int(x + g / 2)), min(h - 1, int(y + g / 2))).alpha() > 150:
                    xs.append(x)
                    ys.append(y)
                stray = rnd.random()                         # a törésnél szórt lyukak és magányos szemek
                when = (y / h if erode else 1 - y / h) - self._bend(x / w) + rnd.gauss(0, .020)
                when += rnd.uniform(-.11, -.02) if stray < .09 else rnd.uniform(.02, .07) if stray > .92 else 0
                cells.append((when, x + g / 2 + rnd.uniform(-.2, .2) * g, y + g / 2 + rnd.uniform(-.2, .2) * g, g * rnd.uniform(1.02, 1.25)))
        self.cells, xs, ys = sorted(cells), xs or [0, w - g], ys or [0, h - g]
        self.x0, self.x1, self.y0, self.y1 = min(xs) / w, (max(xs) + g) / w, min(ys) / h, (max(ys) + g) / h
        self.shape = QPixmap(self.pix)
        if not erode:
            self.shape.fill(Qt.GlobalColor.transparent)

    def _bend(self, x):
        """Ennyivel jár előbbre a törés ennél az oszlopnál."""
        z = x if self.side > 0 else 1 - x
        if self.erode:
            return .16 * ease((z - .22) / .30) + .08 * ease((z - .74) / .14) + .030 * math.sin(z * 17) + .020 * math.sin(z * 41 + 1)
        return .12 * (1 - z) ** 1.3 + .035 * math.sin(z * 11 + 4) + .018 * math.sin(z * 29)

    def edge(self, x):
        """A törés magassága ennél az oszlopnál (0..1, fentről)."""
        y = self.cells[min(len(self.cells) - 1, self.laid)][0] + self._bend(x)
        return max(self.y0, min(self.y1, y if self.erode else 1 - y))

    def set(self, part):
        want = round(len(self.cells) * max(0., min(1., part)))
        if want == self.laid:
            return
        if want == (0 if self.erode else len(self.cells)):   # a teljes ikon hajszálra az eredeti
            self.shape, self.laid = QPixmap(self.pix), want
            return
        clear = (want > self.laid) == self.erode
        q = QPainter(self.shape)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(Qt.PenStyle.NoPen)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear if clear else QPainter.CompositionMode.CompositionMode_SourceOver)
        q.setBrush(QBrush(Qt.GlobalColor.black) if clear else QBrush(self.pix))
        for _when, x, y, r in self.cells[min(want, self.laid):max(want, self.laid)]:
            q.drawEllipse(QPointF(x, y), r, r)
        q.end()
        self.laid = want

    def color(self, x, y):
        c = self.image.pixelColor(max(0, min(self.w - 1, int(x * self.w))), max(0, min(self.h - 1, int(y * self.h))))
        return (c.redF(), c.greenF(), c.blueF()) if c.alpha() > 60 else (.55, .75, .95)


class Ut:
    """A villám tengelye a és d közt; u: az ikon magassága. out: merre indul, into: merről érkezik; egy szám: vízszintesen."""

    def __init__(self, a, d, out, into, u):
        self.u, far = u, math.hypot(d.x() - a.x(), d.y() - a.y())
        flat = abs(d.x() - a.x()) > 1.4 * abs(d.y() - a.y())
        hand = .30 * far if flat else max(.7 * u, .34 * far)
        out, into = (way if isinstance(way, QPointF) else QPointF(way, 0) for way in (out, into))
        self.points = a, b, c, d = a, a + out * hand, d + into * hand, d
        self.spots, self.at = [], [0.]
        for i in range(65):
            t, k = i / 64, 1 - i / 64
            q = a * (k * k * k) + b * (3 * k * k * t) + c * (3 * k * t * t) + d * (t * t * t)
            self.spots.append((q.x(), q.y()))
        for (x, y), (z, w) in zip(self.spots, self.spots[1:]):
            self.at.append(self.at[-1] + math.hypot(z - x, w - y))
        self.length = max(1., self.at[-1])

    def spot(self, s, off=0.):
        """(x, y, az irány szöge) s-nél, a tengelytől off távolságra."""
        i = max(1, min(len(self.at) - 1, bisect.bisect_left(self.at, s)))
        (x, y), (z, w), long = self.spots[i - 1], self.spots[i], self.at[i] - self.at[i - 1]
        q, dx, dy = (s - self.at[i - 1]) / long if long else 0., z - x, w - y
        n = math.hypot(dx, dy) or 1.
        return x + dx * q - dy / n * off, y + dy * q + dx / n * off, math.atan2(dy, dx)

    def region(self, _girth=1.):
        xs, ys, pad = [x for x, _ in self.spots], [y for _, y in self.spots], 2.2 * self.u
        return QRegion(QRectF(min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad).toAlignedRect())


def ends(src, dst):
    """A villám két vége. src, dst: (hely, kép); src None: a levegőből csap le, dst None (törlés): nincs villám.
    → u (az ikon magassága), a, b (a két ikon tényleges helye), out, into (merre néz a villám a két végén), road."""
    a, b = solid(*src) if src else None, solid(*dst) if dst else None
    u = max(20., (b or a).height())
    if b is None:
        return SimpleNamespace(u=u, a=a, b=b, out=1, into=-1, road=None)
    way = 1 if a is None or b.center().x() >= a.center().x() else -1
    below = a is not None and abs(b.center().x() - a.center().x()) < .8 * a.width()                # egymás alatt: ugyanarról az oldalról
    out, into = (way, way) if below else (way, -way)
    goal = QPointF(b.center().x() + into * .30 * b.width(), b.top() + .44 * b.height())
    if a is None:
        start = QPointF(max(8., b.center().x() - 3 * u), max(8., b.top() - 2.2 * u))
    else:
        start = QPointF(a.center().x() + out * .30 * a.width(), a.top() + .30 * a.height())
    return SimpleNamespace(u=u, a=a, b=b, out=out, into=into, road=Ut(start, goal, out, into, u))


# ---------------------------------------------------------------- a villám alakja
def trunk(rnd, L, u):
    """A főág törései, (út, eltérés) párok: nagy hullám, amelyen meredek és lapos apró szakaszok váltják egymást."""
    size, wave, phase, seed = rnd.uniform(.13, .22) * u, rnd.uniform(1.4, 2.1) * u, rnd.uniform(0, 6.283), rnd.randrange(4000)

    def big(s):
        off = size * .72 * math.asin(.97 * math.sin(6.283 * s / wave + phase)) + .075 * u * wavy(s / (.85 * u), seed)
        return off * ease(s / (.45 * u)) * ease((L - s) / (.45 * u))
    s, off, steep, out = 0., 0., rnd.random() < .5, [(0., 0.)]
    while s < L - .11 * u:
        step, ahead = rnd.uniform(.040, .105) * u, min(.20 * u, L - s)
        way = (big(s + ahead) - off) / ahead
        if steep:
            slope = way * rnd.uniform(1.6, 2.5) + rnd.choice((-1, 1)) * rnd.uniform(.12, .42)
        else:
            slope = way * rnd.uniform(-.3, .3) + rnd.gauss(0, .10)
        steep = not steep if rnd.random() < .84 else steep
        s += step
        off += max(-1.7, min(1.7, slope)) * step
        out.append((s, off))
    return rounded(out + [(L, 0.)])


def branch(rnd, way, length, u, wide, power, depth=0, before=0.):
    """Egy mellékág: [(x0, y0, x1, y1, a tőtől mért út, vastagság elöl, hátul, fény elöl, hátul)]. A tövétől a hegyéig egyenletesen
    fogy; a belőle kinövő ág legfeljebb olyan vastag, mint ő azon a helyen, és onnan ugyanígy fogy tovább."""
    count = rnd.choice((1, 2, 2, 3)) if depth == 0 and length > .55 * u else rnd.choice((0, 1)) if depth < 2 else 0
    forks, kids = sorted(rnd.uniform(.18, .70) for _ in range(count)), []
    points, x, y, gone, flat, bend = [(0., 0., 0.)], 0., 0., 0., rnd.random() < .5, rnd.uniform(-.55, .55)
    while gone < length:
        step = min(rnd.uniform(.035, .095) * u, length - gone + .01)
        dev = (rnd.uniform(.25, .85) if flat else -rnd.uniform(.05, .60)) + rnd.gauss(0, .12)
        flat = not flat if rnd.random() < .80 else flat
        at = way + bend * gone / length + dev * (.9 if depth == 0 else 1.)
        x, y, gone = x + math.cos(at) * step, y + math.sin(at) * step, gone + step
        points.append((x, y, gone))
        while forks and gone >= forks[0] * length:
            forks.pop(0)
            side = rnd.choice((-1, 1))
            kids.append((x, y, gone, side))
            way -= side * rnd.uniform(.08, .28)

    def thick(g):
        return wide * (.10 + .90 * max(0., 1 - g / length))

    def bright(g):
        return power * (.34 + .66 * max(0., 1 - g / length)) * min(1., max(0., (length - g) / (.22 * length)))
    fine = rounded(points)
    out = [(ax, ay, bx, by, before + h, thick(g), thick(h), bright(g), bright(h)) for (ax, ay, g), (bx, by, h) in zip(fine, fine[1:])]
    for x, y, g, side in kids:
        turn, long = way + side * rnd.uniform(.50, 1.05), max(1., (length - g) * rnd.uniform(.55, 1.05))
        out += [(a + x, b + y, c + x, d + y, *rest)
                for a, b, c, d, *rest in branch(rnd, turn, long, u, thick(g) * .82, bright(g) * .92, depth + 1, before + g)]
    return out


def off_axis(nodes, s):
    """A főág eltérése a tengelytől s-nél."""
    i = max(1, min(len(nodes) - 1, bisect.bisect_left(nodes, (s,))))
    (a, p), (b, q) = nodes[i - 1], nodes[i]
    return p + (q - p) * ((s - a) / (b - a) if b > a else 0.)


class Csapas:
    """Egy villám a road mentén: egyszer megrajzolva, utána mozdulatlan. much: az ágak sűrűsége."""

    def __init__(self, rnd, road, born, much=1.):
        self.born, self.over, self.tail, self.hit, self.road = born, 1e9, 0., False, road
        u, L, w = road.u, road.length, THICK * road.u
        # egy szakasz: ax, ay, bx, by, honnan, meddig a főágon, milyen messze az ágon, vastagság elöl, hátul, sugár, fény elöl, hátul
        self.nodes, self.segs = nodes, segs = trunk(rnd, L, u), []
        points, glow = [(*road.spot(s, off)[:2], s) for s, off in nodes], .29 * u
        for (ax, ay, s), (bx, by, e) in zip(points, points[1:]):
            segs.append((ax, ay, bx, by, s, e, 0., w * (1 + .10 * rough(s, 5)), w * (1 + .10 * rough(e, 5)), glow, 1., 1.))
        roots, side = [], rnd.choice((-1, 1))                # mellékágak: a törzs sarkaiból, felváltva fel és le
        inner = [i for i, (s, _off) in enumerate(nodes) if .62 * u < s < L - .62 * u]
        rnd.shuffle(inner)
        for i in inner:
            s, off = nodes[i]
            if len(roots) >= much * min(20, 2 + L / (.36 * u)) or any(abs(s - q) < .17 * u for q in roots):
                continue
            roots.append(s)
            side, big = -side if rnd.random() < .75 else side, rnd.random() < .50
            turn = side * rnd.uniform(.40, .95)
            turn = turn if s < 1.5 * u or rnd.random() < .62 else math.pi - turn                    # az ág a fájlokra ne fusson rá
            room = .30 * u + .75 * (s if abs(turn) > 1.571 else L - s)
            long = min(u * (rnd.uniform(.65, 1.35) if big else rnd.uniform(.22, .55)), room)
            limbs = branch(rnd, turn, long, u, w * (rnd.uniform(.46, .60) if big else rnd.uniform(.28, .42)), .95 if big else .78)
            x, y, at = road.spot(s, off)
            c, d = math.cos(at), math.sin(at)
            segs += [(x + c * ax - d * ay, y + d * ax + c * ay, x + c * bx - d * by, y + d * bx + c * by, s, s, gone, w0, w1,
                      (.035 + .24 * min(1., w0 / w) * k0) * u, k0, k1) for ax, ay, bx, by, gone, w0, w1, k0, k1 in limbs]
        for _ in range(round(much * (L / (2.3 * u) + rnd.uniform(-.4, .8)))):
            self._loop(rnd, road, u, L, w)
        self.whole = packed(self.visible(1e9, 0))

    def _loop(self, rnd, road, u, L, w):
        """A főágról leváló, majd elvékonyodva visszatérő szál."""
        long = min(.7 * L, rnd.uniform(.6, 1.5) * u)
        low, bulge = rnd.uniform(.04 * L, max(.05 * L, .96 * L - long)), rnd.choice((-1, 1)) * rnd.uniform(.12, .24) * u
        n, line = max(6, round(long / (.075 * u))), []
        for i in range(n + 1):
            q, jitter = i / n, .035 * u * (1 if i % 2 else -1) * rnd.uniform(.2, 1.)
            out = math.sin(math.pi * q) ** .7 * (bulge + jitter + .05 * u * wavy(q * 4, i // 5)) if 0 < i < n else 0.
            line.append((low + q * long, off_axis(self.nodes, low + q * long) + out))
        line = rounded(line)
        for (s, o), (e, r) in zip(line, line[1:]):
            q0, q1 = (s - low) / long, (e - low) / long
            (ax, ay, _), (bx, by, _), k0, k1 = road.spot(s, o), road.spot(e, r), .95 - .50 * q0, .95 - .50 * q1
            self.segs.append((ax, ay, bx, by, s, e, 0., w * (.46 - .32 * q0), w * (.46 - .32 * q1), (.05 + .12 * k0 * (1 - q0)) * u, k0, k1))

    def move(self, road):
        """Görgetéskor, átrendeződéskor a villám is megy a két ikonnal: ugyanaz az alak, elforgatva és nyújtva."""
        old, self.road = self.road, road
        a, d, e, f = (complex(p.x(), p.y()) for p in (old.points[0], old.points[3], road.points[0], road.points[3]))
        turn, k = (f - e) / (d - a) if abs(d - a) > 1 else 1, road.length / old.length

        def moved(one):
            p, q = e + (complex(one[0], one[1]) - a) * turn, e + (complex(one[2], one[3]) - a) * turn
            return p.real, p.imag, q.real, q.imag
        self.segs = [(*moved(one), one[4] * k, one[5] * k, *one[6:]) for one in self.segs]
        self.whole = packed(self.visible(1e9, 0))
        self.nodes = [(s * k, off) for s, off in self.nodes]

    def visible(self, head, tail):
        """A head és a tail közti rész; az ágak a főág hegye mögött nőnek ki, és a vége előtt halványulnak el."""
        u, L, out = self.road.u, self.road.length, []
        for a, b, c, d, s, e, gone, w0, w1, glow, k0, k1 in self.segs:
            if s > head or e < tail or gone > max(0., head - s) * 1.25:
                continue
            f = 1.
            if gone > 0:
                f = 1 - ease((tail - s + .30 * u) / (.30 * u)) if tail > 0 else 1.
            else:
                if head < L:
                    q = min(1., max(.14, (head - s) / (.30 * u)))
                    w0, w1 = w0 * q, w1 * q
                if tail > 0:
                    f = min(1., (s - tail) / (.40 * u) + .12)
                    w0, w1 = w0 * (.3 + .7 * f), w1 * (.3 + .7 * f)
            if f > .03:
                out.append((a, b, c, d, w0, w1, glow, 0, k0 * f, k1 * f))
        return out


# ---------------------------------------------------------------- egy fájl útja
class Jelenet:
    """Egy forrás, a villáma és az új elem. keep: a forrás megmarad, ezért a végén visszaépül; main: ő rajzolja az épülő elemet (sok
    forrásnál csak az első); many: hány ilyen fut egyszerre, sok mellett kevesebb a por és az ág. A step minden képkockánál egyszer
    hívandó, utána a paint a két ikont és a fényeket festi; a villámot és a port a VillamGep rajzolja a step eredményéből."""

    def __init__(self, seed, keep, main=True, many=1, shades=()):
        self.colors = colors_of(shades)
        self.rnd, self.keep, self.main, self.much = random.Random(seed), keep, main, max(.35, many ** -.5)
        self.steps, self.room, self.small = 40 if many < 3 else 22, round(GRAINS * self.much), 1.
        self.dust, self.slot = array.array("f", (0., 0., -99., 1.) + (0.,) * 8) * self.room, 0
        self.t = self.last = 0.
        self.road = self.now = None
        self.bodies, self.rest, self.roots, self.twigs, self.bolts = {}, {}, {}, [], []
        self.next, self.sprout, self.struck, self.count, self.done = START, 0., -9., 0, False
        self.wait = 0.                                       # ennyi ideig még ép a fájl (törléskor előbb belecsap a villám)

    # --- apróságok
    def _tone(self, *kinds):
        """Egy porszem színe ezek közül; több választott színnél mindegyik szem másikat kap."""
        bowls = self.colors.bowls
        return (bowls[0] if len(bowls) == 1 else self.rnd.choice(bowls))[self.rnd.choice(kinds)]

    def _throw(self, x, y, vx, vy, life, size, kind, color, k=1.):
        at, self.slot = 12 * self.slot, (self.slot + 1) % self.room
        size = size if kind == SPARK else size * self.small
        self.dust[at:at + 12] = array.array("f", (x, y, self.t, life, vx, vy, size, kind, *(k * c for c in color), self.rnd.random()))

    def _twist(self, left):
        """Egy szem az egyik fényszálon; left: a porladó fájl fölött (1.) vagy az épülő fölött (0.)."""
        rnd = self.rnd
        self._throw(rnd.randrange(3) * 2.094, left, 0, 0, rnd.uniform(1.2, 2.2), rnd.uniform(1.1, 1.9), TWIST,
                    self._tone(ICE, CYAN, WHITE, WARM), rnd.uniform(.30, .85))

    def _due(self, name, rate, dt) -> range:
        """Ennyi új szem jut erre a képkockára, ha másodpercenként rate kell."""
        n = self.rest.get(name, 0.) + rate * dt * self.much * self.small ** 2
        self.rest[name] = n - int(n)
        return range(int(n))

    def _body(self, pix, erode, side) -> Morzsa:
        key = pix.cacheKey(), side
        if self.bodies.get(erode, (None,))[0] != key:
            self.bodies[erode] = key, Morzsa(pix, erode, side)
        return self.bodies[erode][1]

    # --- egy képkocka
    def step(self, t, src, dst, shown, since=-1., flow=True, left=True, right=True, veil=1.):
        """t: az eltelt idő; src, dst: (hely, kép) vagy None; shown: ennyi van kész (0..1); since: ennyi ideje kész (-1: még nem);
        flow: megy-e (szünetben áll a por); left, right: látszik-e a két ikon; veil: ennyire látszanak a végén."""
        dt, self.last, self.t = max(0., min(.1, t - self.last)), t, t
        f = self.now = ends(src, dst)
        self.small = max(.45, min(1., f.u / 80))             # kis ikonhoz (listanézet) kevesebb és finomabb por kell
        f.t, f.dt, f.shown, f.since, f.flow, f.veil, f.segs, f.still = t, dt, shown, since, flow and since < 0, veil, [], []
        f.left, f.right = left and src is not None, right and self.main and dst is not None
        f.full1, f.full2 = QRectF(src[0]) if src else None, QRectF(dst[0]) if dst else None
        f.hit = t - START - RUN                              # ennyi ideje ért át az első villám
        f.begin, f.live = ease((t - self.wait) / .10), 1. if since < 0 else 1. - ease((since - .30) / .25)
        f.boom = math.exp(-since / .18) if since >= 0 and dst else 0.
        f.here = self._body(src[1], True, f.out) if src else None
        f.there = self._body(dst[1], False, f.into) if dst else None
        if f.here:
            f.here.set(shown if since < 0 else 1 - ease((since - .35) / .75) if self.keep else 1.)
        if f.there:
            f.there.set(1. if since >= 0 else ease(f.hit / .2) * shown)
        f.first = 0.
        if f.road is not None:
            self._bolts(f)
        self._roots(f)
        f.edge = 0.
        if f.right:
            self._crack(f)
        self._twigs(f)
        fade = 1. - ease((since - .25) / .85) if since >= 0 else 1.
        f.spin1, f.spin2 = f.left * ease((t - self.wait - .05) / .6) * fade, f.right * ease((f.hit - .05) / .6) * fade
        f.swirl1 = self._spiral(f, f.here, f.full1, f.a, f.spin1, 40) if f.here else None
        f.swirl2 = self._spiral(f, f.there, f.full2, f.b, f.spin2, 90) if f.there else None
        self._ring(f)
        self._grains(f)
        nowhere = QVector4D(), QVector4D()
        points = f.road.points if f.road is not None else (QPointF(),) * 4
        tell = {"now": float(t), "u": float(f.u), "road1": QVector4D(points[0].x(), points[0].y(), points[1].x(), points[1].y()),
                "road2": QVector4D(points[2].x(), points[2].y(), points[3].x(), points[3].y())}
        for tail, swirl in (("", f.swirl2), ("2", f.swirl1)):
            tell["goal" + tail], tell["swirl" + tail] = (QVector4D(*swirl[0]), QVector4D(*swirl[1])) if swirl else nowhere
        return SimpleNamespace(road=f.road, girth=1., src=(f.a or f.b).toAlignedRect(), dst=(f.b or f.a).toAlignedRect(), segs=f.segs, still=f.still, colors=self.colors,
                               dust=self.dust, tell=tell, done=0., trip=END, life=1 + .05 * wavy(t * 13, 21) + .04 * wavy(t * 31, 22))

    def _bolts(self, f):
        """Új villám indul, és a régi mögötte eltűnik."""
        rnd, t, u, old = self.rnd, f.t, f.u, self.road
        a, d = f.road.points[0], f.road.points[3]
        if old is None or abs(old.u - u) > .5:               # az első kép, vagy átméretezték az ikonokat
            self.road, self.bolts = f.road, [Csapas(rnd, f.road, one.born, self.much) for one in self.bolts[-1:]]
        elif (old.points[0] - a).manhattanLength() + (old.points[3] - d).manhattanLength() > .5:
            self.road = f.road
            for one in self.bolts:
                one.move(f.road)
        road = self.road
        L = road.length
        if f.since < 0 and t >= self.next:
            if self.bolts:
                self.bolts[-1].over = t + BEHIND
            self.bolts.append(Csapas(rnd, road, t, self.much))
            self.next = t + (rnd.uniform(.50, .75) if rnd.random() < .7 else rnd.uniform(.8, 1.2))
            self.count += 1
        if f.since >= 0 and self.bolts and self.bolts[-1].over > 1e8:
            self.bolts[-1].over = max(t + .06, self.bolts[-1].born + RUN + .04)
        for one in self.bolts:
            go = (t - one.born) / RUN
            head = L * (.75 * go + .25 * go * go) if go < 1 else L
            before, one.tail = one.tail, L * max(0., (t - one.over) / (RUN * 1.05))
            if go >= 1 and not one.hit:                      # becsapódik
                one.hit, self.struck = True, t
                for _ in range(9):
                    way, far = rnd.uniform(0, 6.283), u * rnd.uniform(.3, 1.3)
                    self._throw(d.x(), d.y(), math.cos(way) * far, math.sin(way) * far, rnd.uniform(.35, .8), u * rnd.uniform(.05, .13), SPARK,
                                self._tone(CYAN, ICE, BLUE))
            if go > 2 and one.tail <= 0:                     # már a legkülső ágak is kinőttek: innentől mozdulatlan
                f.still.append(one.whole)
            elif one.tail < L + .4 * u:
                f.segs += one.visible(head if go < 1 else L * go, one.tail)
            for _ in self._due("trace", max(0., min(L, one.tail) - before) / u * 26, 1.):           # a helyén még egy pillanatig fénylő por
                s = rnd.uniform(before, min(L, one.tail))
                x, y, way = road.spot(s, off_axis(one.nodes, s) + rnd.gauss(0, .02) * u)
                self._throw(x, y, math.cos(way) * u * .10, rnd.gauss(.02, .05) * u, rnd.uniform(.25, .85),
                            rnd.uniform(1.2, 2.) if rnd.random() < .85 else rnd.uniform(2.4, 3.6), NEAR,
                            self._tone(HAZE, FOAM), rnd.uniform(.5, 1.))
        self.bolts = [one for one in self.bolts if one.tail < L + .4 * u]
        f.first = math.exp(-(t - self.struck) / .12)
        if self.bolts and f.hit > 0 and f.since < .1:        # a főág mentén sodródó finom fénypor
            one = self.bolts[-1]
            reach = L * min(1., (t - one.born) / RUN)
            for _ in self._due("near", 210 * reach / u, f.dt):
                s, off, far = rnd.uniform(0, reach), rnd.gauss(0, .055 if rnd.random() < .75 else .14) * u, u * rnd.uniform(.2, 1.2)
                x, y, way = road.spot(s, off_axis(one.nodes, s) + off)
                self._throw(x, y, math.cos(way) * far + rnd.gauss(0, .06) * u, math.sin(way) * far + rnd.gauss(0, .06) * u, rnd.uniform(.35, 1.),
                            rnd.uniform(1.1, 1.6) if rnd.random() < .94 else rnd.uniform(2., 3.), NEAR,
                            self._tone(DIM, HAZE, FOAM, ASH),
                            (.30 + .70 * math.exp(-abs(off) / (.10 * u))) * rnd.uniform(.40, .95))

    @staticmethod
    def _at(body, box, x, whole=True) -> QPointF:
        """A törés egy pontja; x: 0..1 az ikon szélességében (whole: az átlátszó széle nélkül)."""
        x = body.x0 + x * (body.x1 - body.x0) if whole else x
        return QPointF(box.x() + x * box.width(), box.y() + body.edge(x) * box.height())

    def _roots(self, f):
        """A villám két vége egy helyben áll; ha a törés alattuk jár, gyökérszerű szálak kötik össze őket. A végeken fényes pont."""
        if f.road is None:
            return
        u, segs, start, goal = f.u, f.segs, f.road.points[0], f.road.points[3]
        if f.here:
            low, k = self._at(f.here, f.full1, .5).y() - start.y(), f.begin * f.live
            self._root("src", start, f.here, f.full1, ease((low - .06 * u) / (.16 * u)) * k, f)
            segs.append((start.x() - .5, start.y(), start.x() + .5, start.y(), .058 * u, .058 * u, .30 * u, 0, k, k))
        low, k = self._at(f.there, f.full2, .5).y() - goal.y(), ease(f.hit / .05)
        if self.main:
            self._root("dst", goal, f.there, f.full2, ease((low - .06 * u) / (.16 * u)) * k * (f.since < 0), f)
        k *= f.live * (.80 + .4 * f.first)
        segs.append((goal.x() - .5, goal.y(), goal.x() + .5, goal.y(), .058 * u, .058 * u, (.30 + .14 * f.first) * u, 0, k, k))

    def _root(self, name, start, body, box, k, f):
        rnd, t, u, w = self.rnd, f.t, f.u, THICK * f.u
        live = self.roots.setdefault(name, [])
        if k > .05 and (not live or t > live[-1].next):
            segs = []                                        # a start ponthoz képest: (…, ekkor ér oda, vastagság, sugár, fény)
            for foot in sorted(rnd.uniform(.06, .94) for _ in range(rnd.choice((2, 2, 3)))):
                end = self._at(body, box, foot) - start
                n, points = max(4, round(math.hypot(end.x(), end.y()) / (.065 * u))), []
                for i in range(n + 1):
                    q, p = i / n, 1 - i / n
                    j = .030 * u * math.sin(math.pi * q) ** .5 * (1 if i % 2 else -1) * rnd.uniform(.1, 1.) if 0 < i < n else 0.
                    x = end.x() * (2.25 * p * p * q + 3 * p * q * q + q ** 3)
                    y = -.09 * u * p * p * q + end.y() * (1.35 * p * q * q + q ** 3)
                    points.append((x + j, y + .4 * j, q))
                fine = rounded(points)
                segs += [(ax, ay, bx, by, q, w * (.62 - .30 * q), w * (.62 - .30 * r), .17 * u, 1., .95)
                         for (ax, ay, q), (bx, by, r) in zip(fine, fine[1:])]
                for _ in range(rnd.choice((1, 2, 2))):       # a tövénél szétágazik
                    x, y, q = last = points[rnd.randrange(len(points) // 3, max(len(points) // 3 + 1, len(points) - 2))]
                    aim = self._at(body, box, max(.02, min(.98, foot + rnd.uniform(-.20, .20)))) - start
                    if aim.y() - y < .05 * u:
                        continue
                    m = max(3, round((aim.y() - y) / (.06 * u)))
                    for j in range(1, m + 1):
                        h, g = j / m, (j - 1) / m
                        side = .022 * u * (1 if j % 2 else -1) * rnd.random() if j < m else 0
                        now = x + (aim.x() - x) * h ** .8 + side, y + (aim.y() - y) * h, q + (1 - q) * h
                        segs.append((*last[:2], *now[:2], last[2], w * (.40 - .22 * g), w * (.40 - .22 * h), .10 * u, .95 - .30 * g, .95 - .30 * h))
                        last = now
            if live:
                live[-1].over = t + .05
            live.append(SimpleNamespace(born=t, next=t + rnd.uniform(.22, .55), segs=segs, over=1e9))
        live[:] = [one for one in live if t < one.over + .14]
        x, y = start.x(), start.y()
        for one in live:
            grown, dim = (t - one.born) / .09, k * (1 - ease((t - one.over) / .14))
            if dim > .03:
                f.segs += [(ax + x, ay + y, bx + x, by + y, w0, w1, r, 0, k0 * dim, k1 * dim)
                           for ax, ay, bx, by, q, w0, w1, r, k0, k1 in one.segs if q <= grown]

    def _broken(self, f, q, jag=1.):
        """Az épülő fájl törésének egy pontja a villám felőli szélétől (q: 0..1)."""
        near, far = f.there.x0 + .02, f.there.x1 - .02
        x = far + (near - far) * q if f.into > 0 else near + (far - near) * q
        o = self._at(f.there, f.full2, x, False)
        free = ease(q * 6) * ease((1 - q) * 6)
        return o.x(), o.y() + f.u * (jag * free * .040 * rough(int(q * 18 + .5), 700 + self.count) - .008)

    def _crack(self, f):
        """Az épülő fájl törésén végigfutó villám."""
        t, u = f.t, f.u
        f.edge = ease(f.hit / .12) * (1. if f.since < 0 else 1. - ease(f.since / .40))
        if f.edge <= .02:
            return
        points = rounded([self._broken(f, i / 18) for i in range(19)])
        for i, (one, two) in enumerate(zip(points, points[1:])):
            q = i / (len(points) - 1)
            k = f.edge * (.78 + .16 * wavy(q * 6 - t * 1.5, 72) + .2 * f.first)
            f.segs.append((*one, *two, .017 * u, .017 * u, .12 * u, max(0., 1 - abs(q - .55) / .28) * .85, k, k))
        for i, (x, y) in enumerate((points[0], points[-1])):
            k = f.edge * (.75 + .25 * wavy(t * 5, 80 + i))
            f.segs.append((x - .5, y, x + .5, y, .036 * u, .036 * u, .20 * u, 0, k, k))

    def _twigs(self, f):
        """A két törésből hajtó, gyorsan elhaló szálak."""
        rnd, t, u = self.rnd, f.t, f.u
        self.twigs = [one for one in self.twigs if t < one.dies]
        self.sprout -= f.dt
        if f.since < 0 and self.sprout <= 0 and len(self.twigs) < 9:
            left = f.here is not None and (f.there is None or rnd.random() < .45) and .12 < f.shown < .96
            down = not left and rnd.random() < .45
            if left or f.edge > .5:
                long = u * (rnd.uniform(.18, .40) if down else rnd.uniform(.20, .55))
                self.twigs.append(SimpleNamespace(
                    left=left, at=rnd.random() if left or rnd.random() < .6 else rnd.choice((0., 1.)), long=long,
                    born=t, dies=t + rnd.uniform(.35, .95), warm=.8 * (not left and rnd.random() < .35),
                    limbs=branch(rnd, (math.pi / 2 if down else -math.pi / 2) + rnd.uniform(-.45, .45), long, .75 * u, .013 * u, .85, 1)))
            self.sprout = rnd.uniform(.03, .13) / self.much
        for one in self.twigs:
            if one.left:
                o, k = self._at(f.here, f.full1, one.at), f.live
                x, y = o.x(), o.y()
            else:
                (x, y), k = self._broken(f, one.at), f.edge
            k, reach = k * ease((one.dies - t) / .16) * .9, one.long * 2.2 * min(1., (t - one.born) / .07)
            f.segs += [(x + ax, y + ay, x + bx, y + by, w0, w1, (.04 + .06 * k0) * u, one.warm, k * k0, k * k1)
                       for ax, ay, bx, by, gone, w0, w1, k0, k1 in one.limbs if gone < reach]

    def _spiral(self, f, body, box, real, spin, seed):
        """A törés fölött kavargó fényszálak, a porladó és az épülő fájlnál egyformán. A por is ezt követi, ezért a helyüket adja vissza:
        ((közép x, y, sugár, dőlés), (magasság, csavarodás, sebesség, erő))."""
        t, u = f.t, f.u
        mid, a, b = self._at(body, box, .5), self._at(body, box, body.x0 + .05, False), self._at(body, box, body.x1 - .05, False)
        x0, y0, wide = mid.x(), (a.y() + b.y()) / 2 - .02 * u, real.width() / 2
        high, turns, speed = 1.45 * u * (.35 + .65 * spin), 6.0, 1.35
        for n, (phase, warm, top, thin) in enumerate(((0., 0., .98, 1.), (2.094, .95, .86, .9), (4.189, .1, .74, .75)) if spin > .02 else ()):
            last = None
            for i in range(self.steps + 1):
                h = top * i / self.steps
                turn = phase + h * turns - t * speed + .22 * wavy(h * 4 + t * .4, seed + n)
                r = wide * (.42 + .86 * math.sin(math.pi * h ** .66)) * (1 - .36 * h) * (1 + .13 * wavy(h * 3.3 - t * .5, seed + 5 + n))
                x, y, front = x0 + math.cos(turn) * r, y0 - h * high + math.sin(turn) * r * .34, math.sin(turn)
                run = .5 + .5 * math.sin(h * 7.5 + t * 2.6 + n * 2.1)
                k = .95 * spin * (.40 + .60 * run ** 1.4) * (.62 + .38 * front) * ease((top - h) / .40) * ease((h + .02) / .06)
                w = u * .020 * thin * (1 - .70 * h / top) * (.75 + .25 * front)
                if last:
                    f.segs.append((last[0], last[1], x, y, last[2], w, (.05 + .08 * k) * u, warm, last[3], k))
                last = x, y, w, k
        return (x0, y0, wide, (b.y() - a.y()) / max(1., b.x() - a.x())), (high, turns, speed, spin)

    def _ring(self, f):
        """Fénylő gyűrű és halvány füst az elfogyott fájl helyén."""
        f.ring = f.smoke = 0.
        if f.here and f.left:
            f.ring = ease((f.shown - .90) / .10) * (1. if f.since < 0 else 1 - ease((f.since - .55) / .75))
            f.smoke = ease((f.shown - .80) / .20) * (1. if f.since < 0 else 1 - ease((f.since - .5) / .8))
        if f.ring <= .02:
            return
        u, a = f.u, f.a
        rounds = [(a.center().x() + math.cos(v) * .50 * a.width(), a.bottom() - .02 * u + math.sin(v) * .085 * a.width(), math.sin(v))
                  for v in (math.pi * i / 24 for i in range(49))]
        for (ax, ay, _), (bx, by, front) in zip(rounds, rounds[1:]):
            k = f.ring * (.80 + .15 * front)
            f.segs.append((ax, ay, bx, by, .016 * u, .016 * u, .13 * u, 0, k, k))

    def _grains(self, f):
        """Az ekkor születő porszemek."""
        rnd, u, dt = self.rnd, f.u, f.dt
        rand, gauss, choice, tone = rnd.uniform, rnd.gauss, rnd.choice, self._tone
        if f.here:
            here, box, a = f.here, f.full1, f.a

            def spot(down=0.):
                """(hol az ikonban, x, y): a törés egy véletlen pontja, down: ennyivel lejjebb"""
                x = rand(here.x0, here.x1)
                y = here.edge(x)
                return x, y, box.x() + x * box.width(), box.y() + (y + down) * box.height()
            if f.flow and f.left and f.shown < .995:
                grow = f.begin * (.30 + .70 * ease(f.shown / .06))
                for _ in self._due("dust", 1900 * grow, dt):
                    x, y, px, py = spot(rand(-.03, .05))
                    g, light = .25 + .60 * rnd.random(), tone(WHITE, ICE, ICE, CYAN)
                    self._throw(px, py, (x - .5) * u * rand(.3, 1.9) + gauss(0, .22) * u, -u * (.12 + .68 * rnd.expovariate(1.)), rand(.7, 2.5),
                                rand(1.1, 2.0) if rnd.random() < .86 else rand(2.2, 3.8), RISE,
                                [q + (e - q) * g for q, e in zip(here.color(x, y + .03), light)], rand(.30, .90))
                for _ in self._due("cross", 360 * grow if f.road is not None else 0., dt):
                    x, y, px, py = spot()
                    self._throw(px, py, gauss(0, .2) * u, -rand(.1, .6) * u, rand(.85, 1.35), rand(1.2, 2.2), CROSS,
                                [q * .3 + e * .7 for q, e in zip(here.color(x, y + .03), tone(ICE, WHITE, CYAN, WARM))], rand(.4, .9))
                for _ in self._due("ember", 150 * grow, dt):
                    _x, _y, px, py = spot(gauss(.01, .035))
                    self._throw(px, py, 0, -.05 * u, rand(.3, .9), u * rand(.05, .095), SPARK, tone(CYAN, ICE, CYAN), rand(.5, 1.))
                for _ in self._due("spark", 20 * f.begin, dt):
                    x, _y, px, py = spot(-rand(0, .25))
                    self._throw(px, py, (x - .5) * u * rand(.4, 2.2), -u * rand(.15, 1.5), rand(.9, 2.2),
                                u * choice((rand(.09, .17), rand(.09, .17), rand(.20, .32))), SPARK, tone(CYAN, CYAN, BLUE, BLUE, ICE, WARM))
            if f.flow and f.left:
                for _ in self._due("twist1", 380 * f.spin1, dt):
                    self._twist(1.)
            if f.left and f.shown > .82 and f.since < .45:   # a végén lehulló szikrák
                for _ in self._due("fall", 130 * ease((f.shown - .82) / .15), dt):
                    self._throw(a.center().x() + rand(-.5, .5) * a.width(), a.bottom() - rand(0, .10) * u, gauss(0, .16) * u,
                                u * rand(.35, 1.5), rand(.5, 1.3), u * rand(.035, .085), NEAR if rnd.random() < .4 else SPARK,
                                tone(CYAN, ICE, CYAN, WARM), .9)
            if self.keep and f.left and .35 < f.since < 1.1:                     # az eredeti visszaépül
                for _ in self._due("back", 450, dt):
                    _x, _y, px, py = spot()
                    self._throw(px, py, gauss(0, .05) * u, rand(.03, .25) * u, rand(.25, .5), rand(1.4, 3.), SETTLE,
                                tone(ICE, WHITE), rand(.4, .9))
        if not f.there or not self.main:
            return
        if f.flow and f.hit > 0:
            for _ in self._due("twist2", 380 * f.spin2, dt):
                self._twist(0.)
            for _ in self._due("settle", 330 * f.edge, dt):
                x, y = self._broken(f, rnd.random(), 0.)
                self._throw(x, y - rand(0, .05) * u, gauss(0, .06) * u, rand(.05, .34) * u, rand(.45, .95), rand(1.6, 3.8), SETTLE,
                            tone(ICE, WHITE, CYAN), rand(.35, .85))
            for _ in self._due("ember2", 90 * f.edge, dt):
                x, y = self._broken(f, rnd.random(), 0.)
                self._throw(x, y + gauss(0, .03) * u, 0, 0, rand(.3, .8), u * rand(.05, .09), SPARK, tone(CYAN, ICE), rand(.5, 1.))
            for _ in self._due("spark2", 20 * f.edge, dt):
                x, y = self._broken(f, rnd.random(), 0.)
                self._throw(x, y - rand(0, .9) * u, gauss(0, .75) * u, -u * rand(0, .75), rand(.8, 1.9),
                            u * choice((rand(.08, .16), rand(.08, .16), rand(.18, .30))), SPARK, tone(CYAN, CYAN, BLUE, PURPLE, WARM, WARM, ICE))
        if f.since >= 0 and f.right and not self.done:       # kész: szétpattanó szikrák
            self.done = True
            middle = f.b.center()
            for _ in range(40):
                way, far = rand(0, 6.283), u * rand(.5, 2.4)
                self._throw(middle.x() + math.cos(way) * f.b.width() * .4, middle.y() + math.sin(way) * u * .4,
                            math.cos(way) * far, math.sin(way) * far, rand(.5, 1.25), u * rand(.05, .18), SPARK, tone(CYAN, ICE, BLUE, WARM))

    def glow(self, p, x, y, r, k, base=(56, 128, 180)):
        """Kerek derengés x, y körül."""
        if k <= .004:
            return
        light, color = QRadialGradient(QPointF(x, y), r), self.colors.glow(x, y, self.now.u, self.t, base)
        for at, share in ((0, 1.), (.18, .62), (.42, .25), (.7, .07), (1, 0)):
            color.setAlphaF(max(0., min(1., k * share)))
            light.setColorAt(at, color)
        p.fillRect(QRectF(x - r, y - r, 2 * r, 2 * r), light)

    def paint(self, p):
        """A két ikon és a körülöttük derengő fény; a villám és a por ezek fölé kerül."""
        f = self.now
        if f is None:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        full, u = p.opacity(), f.u
        p.setOpacity(full * f.veil)
        for body, box, seen in ((f.here, f.full1, f.left), (f.there, f.full2, f.right)):
            if seen:
                p.drawPixmap(box, body.shape, QRectF(body.shape.rect()))
        p.setOpacity(full)
        p.setCompositionMode(VillamKep.MODE)

        def glow(*look):
            self.glow(p, *look)
        if f.smoke > .02:                                    # halvány füst a gyűrű fölött
            for i in range(7):
                q = (f.t * .22 + i * .143) % 1
                glow(f.a.center().x() + (.32 * wavy(i * 3.7 + f.t * .35, 61) + .10 * (i % 3 - 1)) * u, f.a.bottom() - (.05 + 1.05 * q) * u,
                     (.26 + .30 * q) * u, .34 * f.smoke * math.sin(math.pi * q), (70, 100, 116))
        if f.road is not None:
            start, goal = f.road.points[0], f.road.points[3]
            glow(start.x(), start.y(), .80 * u, .36 * f.begin * f.live * bool(f.here))
            glow(goal.x(), goal.y(), .85 * u, .26 * f.edge + .34 * f.first * (f.since < .4))
        for swirl in filter(None, (f.swirl1, f.swirl2)):
            (x, y, _wide, _lean), (high, _turns, _speed, spin) = swirl
            glow(x, y - .35 * high, 1.15 * u, .16 * spin)
        if f.right:
            glow(f.b.center().x(), f.b.center().y(), 2.1 * u, .55 * f.boom)
            if f.since >= 0:                                 # a kész ikon felvillan
                p.setOpacity(full * min(1., .50 * math.exp(-f.since / .30)))
                p.drawPixmap(f.full2, f.there.pix, QRectF(f.there.pix.rect()))
        p.restore()


class Becsapas:
    """Törléskor előbb ez csap a fájlba: föntről lecsap, megáll benne, végigfut rajta, a fájl felvillan és megrándul. A step a jelenet
    step-je után hívandó, az elemét egészíti ki; a paint a jeleneté helyett. room: ezen belül kell elférnie."""

    def __init__(self, scene, box, pix, room):
        rnd, a = scene.rnd, solid(box, pix)
        self.scene, self.box, self.pix, self.u = scene, QRectF(box), pix, max(20., a.height())
        u, self.flash, self.shift, self.hit, self.lit = self.u, 0., QPointF(), False, None
        goal = QPointF(a.center().x() + rnd.uniform(-.12, .12) * a.width(), a.top() + .10 * u)
        up = max(.3 * u, min(3.4 * u, goal.y() - room.top() - 6))                # a felső sorban kevés a hely fölötte: oldalról csap le
        side = max(.55 * u, math.sqrt(max(0., (2.8 * u) ** 2 - up * up))) * (1 if room.right() - goal.x() > goal.x() - room.left() else -1)
        start = QPointF(max(room.left() + 6., min(room.right() - 6., goal.x() + side)), goal.y() - up)
        self.goal, self.road = goal, Ut(start, goal, QPointF(-.45 if side > 0 else .45, .9), QPointF(.25 if side > 0 else -.25, -.97), u)
        self.bolt = bolt = Csapas(rnd, self.road, START, scene.much)
        bolt.segs = [(*one[:7], one[7] * k, one[8] * k, one[9] * (.4 + .6 * k), one[10] * k, one[11] * k)                     # a semmiből erősödik föl
                     for one in bolt.segs for k in (.04 + .96 * ease(one[4] / (1.3 * u)),)]
        bolt.whole = packed(bolt.visible(1e9, 0))
        inside = a.adjusted(-.03 * u, -.05 * u, .03 * u, .04 * u)
        self.veins = [[(goal.x() + ax, goal.y() + ay, goal.x() + bx, goal.y() + by, gone, w0, w1, k0, k1)
                       for lean in (-.62, -.18, .22, .66)
                       for ax, ay, bx, by, gone, w0, w1, k0, k1 in branch(rnd, math.pi / 2 - lean + rnd.uniform(-.16, .16), u * rnd.uniform(.75, 1.15),
                                                                         u, THICK * u * .62, .95)
                       if inside.contains(QPointF(goal.x() + bx, goal.y() + by))] for _ in range(2)]

    def step(self, t, item):
        u, scene, rnd, L, since = self.u, self.scene, self.scene.rnd, self.road.length, t - START - DROP
        go, tail, self.flash, self.shift = (t - START) / DROP, L * max(0., (t - STRIKE) / .30), 0., QPointF()
        if go <= 0 or tail >= L + .4 * u and since > 1.2:
            return
        if go > 2 and tail <= 0:
            item.still.append(self.bolt.whole)
        elif tail < L + .4 * u:
            item.segs += self.bolt.visible(L * (.75 * go + .25 * go * go) if go < 1 else L * go, tail)
        if since < 0:
            return
        x, y = self.goal.x(), self.goal.y()
        self.flash = min(1., math.exp(-since / .13) + (.6 * math.exp(-(since - .19) / .10) if since > .19 else 0.))            # kétszer villan
        jolt = math.exp(-since / .09) * .030 * u
        self.shift = QPointF(jolt * math.sin(since * 90), .6 * jolt * abs(math.cos(since * 70)))
        if not self.hit:
            self.hit = True
            for _ in range(round(46 * max(.5, scene.much))):
                way, far = rnd.uniform(0, 6.283), u * rnd.uniform(.4, 2.2)
                scene._throw(x, y, math.cos(way) * far, math.sin(way) * far - .3 * u, rnd.uniform(.35, 1.0), u * rnd.uniform(.05, .16), SPARK,
                             scene._tone(CYAN, ICE, BLUE, WHITE, WARM))
        end = 1. - ease((t - STRIKE) / .22)                  # innentől a mállásé a szerep
        for veins, k in zip(self.veins, (1. - ease((since - .17) / .06), ease((since - .17) / .03))):
            k *= end * (.80 + .20 * self.flash)
            if k > .03:
                reach = 1.3 * u * since / .09
                item.segs += [(ax, ay, bx, by, w0, w1, (.05 + .10 * k0) * u, 0, k * k0, k * k1)
                              for ax, ay, bx, by, gone, w0, w1, k0, k1 in veins if gone <= reach]
        k = end * (.75 + .25 * self.flash)
        if k > .03:
            item.segs.append((x - .5, y, x + .5, y, .07 * u, .07 * u, (.32 + .30 * self.flash) * u, 0, k, k))

    def paint(self, p):
        p.save()
        p.translate(self.shift)
        self.scene.paint(p)
        if self.flash > .02:
            if self.lit is None:                             # az ikon alakja csupa fényből
                self.lit = QPixmap(self.pix)
                q = QPainter(self.lit)
                q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                q.fillRect(self.lit.rect(), self.scene.colors.glow(self.goal.x(), self.goal.y(), self.u, 0., (176, 220, 255)))
                q.end()
            p.setCompositionMode(VillamKep.MODE)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            self.scene.glow(p, self.goal.x(), self.goal.y(), 1.9 * self.u, .75 * self.flash)
            p.setOpacity(p.opacity() * .62 * self.flash)
            p.drawPixmap(self.box, self.lit, QRectF(self.lit.rect()))
        p.restore()


# ---------------------------------------------------------------- hosszú művelet
class Villam(orveny.Orveny):
    """A fogyó és az épülő fájl a valódi haladást mutatja. Az úton lévő ikonokat ez rajzolja, a nézetek addig csak a nevüket (bare)."""
    CLEAR = CLEAR

    def __init__(self, owner, source, target, move=False, sources=None, there=None):
        super().__init__(owner, source, target, move, sources, there)
        self.tube, self.scenes, self.pictures = self.screen(), [], {}
        self.lent, self.given = {}, False
        self.late = (self.times()[0] - .2) / orveny.SPREAD   # az Orveny ebből tudja, meddig tart a vége

    # --- a Parázs (parazs.py) ezeket cseréli le
    @staticmethod
    def screen():
        return VillamKep(True)

    @staticmethod
    def times():
        """A művelet vége után ennyi ideig tart a látvány, és ekkortól rajzolja a nézet a kész ikont."""
        return END, GIVE

    def scene(self, n, many):
        """Az n. forrás jelenete."""
        return Jelenet(self.seed + n, self.left is None, not n, many, self.shades)

    def _picture(self, path, pix, box):
        key = pix.cacheKey()
        if key not in self.pictures:
            pane = self.owner._pane(os.path.dirname(path)) if path else None
            if len(self.pictures) > 24:
                self.pictures.clear()
            icon = None
            if path.endswith(porszallas.PART):               # a készülő archívum már a végleges ikonjával épül
                icon = document_icon(path[:-len(porszallas.PART)].rpartition(".")[2])
            elif pane is not None:
                icon = porszallas._icon(pane.view, pane.model.index(path))
            self.pictures[key] = dressed(pane.view, icon, pix, box) if pane is not None else pix
        return self.pictures[key]

    def _items(self):
        since, give = self.t - self.halt if self.ending else -1., self.times()[1]
        if since > give and not self.given:
            self._give()
        starts = list(zip(self.starts, self.names)) or [((None, None), "")]
        flow, veil = self.there is not None or not self.owner.page.ops.paused, 1. - ease((since - give - .05) / .36)
        dst, out = (self.dst, self._picture(self.target, self.born.pix, self.dst)), []
        while len(self.scenes) < len(starts):
            self.scenes.append(self.scene(len(self.scenes), len(starts)))
        for scene, ((box, body), name) in zip(self.scenes, starts):
            src = (box, self._picture(name, body.pix or self.born.pix, box)) if box is not None else None
            out.append(scene.step(self.t, src, dst, self.shown, since, flow, name in self.visible, self.seen or not self.target, veil))
        return out

    # --- amit a nézetek addig nem rajzolnak
    def _borrow(self, wanted):
        """wanted: {útvonal: nézet}: ezeknek az ikonját most ez a réteg rajzolja."""
        for old, new, change in ((self.lent, wanted, frozenset.difference), (wanted, self.lent, frozenset.union)):
            for path, view in old.items():
                if new.get(path) is not view:
                    view.bare = change(view.bare, {path})
                    view.viewport().update()
        self.lent = dict(wanted)

    def _give(self):
        """A kész ikonokat innentől a nézet rajzolja, ez a réteg pedig elhalványul fölöttük."""
        self.given = True
        for path, view in self.lent.items():
            view.leaving = view.leaving - {path}
        self._borrow({})

    def _follow(self, dt) -> bool:
        if not super()._follow(dt):
            self._borrow({})
            return False
        self.visible = {path: view for path, view in self.visible.items() if self.owner._pane(os.path.dirname(path)) is not None}
        wanted = dict(self.visible)
        pane = self.owner._pane(os.path.dirname(self.target)) if self.target and self.seen else None
        if pane is not None:
            wanted[self.target] = pane.view
        self._borrow(wanted)
        return True

    def stop(self):
        was, old = self.ending, self.target
        super().stop()
        if self.ending and not was and old in self.lent and old != self.target:                    # a készülő archívum megkapta a nevét
            self._borrow({self.target if path == old else path: view for path, view in self.lent.items()})

    def _gone(self):
        if not self._closed:
            self._borrow({})
        super()._gone()

    def paintEvent(self, _event):
        if self.tube.picture is None:
            return
        p = QPainter(self)
        for scene in self.scenes:
            scene.paint(p)
        p.setCompositionMode(self.tube.MODE)
        p.drawImage(self.zone.topLeft(), self.tube.picture)
        p.end()


class Csomagolo(Villam):
    """Be- és kicsomagolás: minden forrásból külön villám indul a készülő elembe. A források a végén visszaépülnek."""

    def __init__(self, owner, sources, target, there=None):
        super().__init__(owner, sources[0], target, False, sources, there)


# ---------------------------------------------------------------- rövid művelet, törlés, kipróbálás
class VillamSzallo(porszallas.CsoSzallo):
    """Rövid művelet: ugyanez magától lefut (src nélkül a levegőből csap le). Ha közben elmegy a videokártya, a paint() a csőben viszi tovább."""
    PACE = (BRIEF + END) / porszallas.LONG
    FREE = (BRIEF + CLEAR) / (BRIEF + END)                   # ekkor csúszhatnak a többiek a megüresedett helyre
    BORROWS = True
    pix2, scene, many = None, None, 1
    main = True                                              # ő rajzolja-e az épülő elemet
    stays = False                                            # a végén is ez a réteg mutatja, nincs alatta a kész fájl

    @staticmethod
    def screen():
        return VillamKep(True)

    @staticmethod
    def picture(view, icon, box, ratio):
        return dressed(view, icon, Kep.from_icon(icon, box, ratio).pix, box)

    def _ends(self):
        return (self.src, self.pix) if self.src is not None else None, (self.dst, self.pix2 or self.pix)

    def item(self):
        if self.scene is None:
            self.scene = Jelenet(self.seed, self.keep, self.main, self.many, self.shades)
        now = self.u * (BRIEF + END)
        shown, since = min(1., now / (BRIEF - .1)), now - BRIEF if now >= BRIEF else -1.
        veil = self.glow if self.fade else 1. if self.stays else 1. - ease((self.u - .955) / .04)
        return self.scene.step(now, *self._ends(), shown, since, right=self.land, veil=veil)

    def shade(self, p, _u):
        if self.scene is not None:
            self.scene.paint(p)

    def zone(self):
        return super().zone().united(ends(*self._ends()).road.region().boundingRect())


class VillamTorles(Szelfujas):
    """Végleges törlés: a villám föntről belecsap a fájlba, és az utána ugyanúgy mállik porrá, mint áthelyezéskor."""
    NOTE = 2.4                                               # a felszabadult hely felirata (mp)

    def __init__(self, window, kepek, seed=None, shades=(), area=None):
        self.shades = shades
        super().__init__(window, kepek, seed)

    def _make(self, kepek, rnd):
        self.kepek, self.now, zone, many = kepek, 0., QRect(), len(kepek)
        self.scenes, self.strikes, room = [Jelenet(rnd.random(), False, False, many, self.shades) for _ in kepek], [], self.parentWidget().rect()
        for k, scene in zip(kepek, self.scenes):
            pad, scene.wait = round(2.2 * k.rect.height()), STRIKE
            strike = Becsapas(scene, k.rect, k.pix, room)
            self.strikes.append(strike)
            far = strike.road.points[0]
            zone = zone.united(k.rect.adjusted(-pad, -pad, pad, pad // 2)).united(QRect(round(far.x()) - pad // 3, round(far.y()) - 12, 2 * (pad // 3), 24))
        self.zone = zone & room
        self.setGeometry(self.zone.adjusted(-20, -20, 20, 20) & room)
        last = (many - 1) * STAGGER + STRIKE + CRUMBLE
        self.clean, self.length = last + CLEAR, last + CLEAR + .1 + self.NOTE
        self.tube = VillamKep(True)

    def _advance(self, now):
        self.now = now
        if now <= self.clean + .5:
            items = []
            for n, (k, scene, strike) in enumerate(zip(self.kepek, self.scenes, self.strikes)):
                t = max(0., now - n * STAGGER)
                q = t - STRIKE                               # ennyi ideje mállik
                items.append(scene.step(t, (k.rect, k.pix), None, max(0., min(1., q / (CRUMBLE - .1))), q - CRUMBLE if q >= CRUMBLE else -1., q > 0))
                strike.step(t, items[-1])
            self.tube.draw(self.zone, self.devicePixelRatioF(), items)
        else:
            self.scenes, self.strikes = [], []
            self.tube.close()
        return now > self.clean

    def stop(self):
        self.tube.close()
        super().stop()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(-self.pos())
        for strike in self.strikes:
            strike.paint(p)
        if self.tube.picture is not None:
            p.setCompositionMode(self.tube.MODE)
            p.drawImage(self.zone.topLeft(), self.tube.picture)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        orveny.paint_notes(p, self, self.kepek)
        p.end()


class VillamProba(orveny.OrvenyProba):
    """Kipróbálás a Beállításokból; csomagoláskor három mintafájlból készül egy archívum."""
    KIND = VillamSzallo

    def __init__(self, window, center, how, shades=(), tube=True):
        super().__init__(window, center, how, shades, tube)
        self.stay = []                                       # az eredetit is a jelenet rajzolja
        for n, item in enumerate(self.items):
            item.stays, item.main, item.many = True, not n, len(self.items)


MASOLAS, CSOMAGOLAS, TORLES, PROBA, SZALLO = Villam, Csomagolo, VillamTorles, VillamProba, VillamSzallo
reaches = orveny.reaches
