"""Homok a láthatatlan csőben: a fájl finom porrá mállik, a por egyenletes, ívelt csőben örvénylik át, és a másik oldalon
szemcsénként összeáll. A csövet semmi nem rajzolja ki, csak a homok adja ki az alakját.

A több tízezer szem helyét a videokártya számolja (Cso), ablak nélkül, egy képbe rajzolva, ahogy a homokfuvas.py. Ha
nincs használható videokártya, a porszallas.py kevesebb szemmel, ugyanezen az úton (Palya) rajzol."""
import array
import math
import random

from PyQt6.QtCore import QPointF, QSize
from PyQt6.QtGui import QColor, QVector2D, QVector3D, QVector4D

from .homokfuvas import Homok

LEAVE, FLY, TRIP, LANDF = 2.6, .85, 1.35, .90            # mállás, beszívás, út a csőben, leülepedés (mp)
FULL = FLY + TRIP + LANDF                               # ennyi ideig úszik egy szem
WHOLE = LEAVE + FULL                                    # a teljes hatás
END = .93                                               # az idő ekkora részénél (0..1) áll össze az utolsó szem
STEPS = 16                                              # ennyi szakaszon mérjük ki az út hosszát és a mállás ütemét
GRAINS = 84000                                          # ennyi szem kell egy 150 képpontos ikonhoz, .8 képpontos sugárral
MOST = 160000                                           # több fájlnál összesen
DUNE = ("#e2c08a", "#cfa76c", "#f0dcb0", "#b98f5a", "#f7ead0", "#d9b27a")          # a természetes homok árnyalatai


class Palya:
    """A cső tengelye a két ikon közt: felfelé ívelő görbe, a forrás szélétől a cél széléig."""

    def __init__(self, src, dst):
        a, b = QPointF(src.center()), QPointF(dst.center())
        self.far = max(1.0, math.hypot(b.x() - a.x(), b.y() - a.y()))
        self.size = max(16.0, (src.height() + dst.height()) / 2)
        self.way = way = QPointF((b.x() - a.x()) / self.far, (b.y() - a.y()) / self.far)
        up = QPointF(way.y(), -way.x())
        if up.y() > 0:                                       # jobbról balra is fölfelé ível
            up = -up
        self.wide = max(7.0, .127 * self.size)               # a cső sugara
        rise = min(1.05 * self.size + .05 * self.far, 1.25 * self.size + 30, .8 * self.far)
        first, last = a + way * min(.44 * src.width(), .3 * self.far), b - way * min(.44 * dst.width(), .3 * self.far)
        self.points = (first, first + way * (.2 * self.far) + up * rise, last - way * (.2 * self.far) + up * rise, last)
        # egyenlő hosszú szakaszok határai a görbén, hogy a homok mindenütt egyforma gyorsan haladjon
        spots = [self._spot(i / 64) for i in range(65)]
        long = [0.0]
        for one, two in zip(spots, spots[1:]):
            long.append(long[-1] + math.hypot(two.x() - one.x(), two.y() - one.y()))
        self.length, self.arc, i = max(1.0, long[-1]), [], 0
        for n in range(STEPS + 1):
            want = long[-1] * n / STEPS
            while i < 63 and long[i + 1] < want:
                i += 1
            self.arc.append((i + (want - long[i]) / max(1e-6, long[i + 1] - long[i])) / 64)

    def _spot(self, t):
        a, b, c, d = self.points
        k = 1 - t
        return a * (k * k * k) + b * (3 * k * k * t) + c * (3 * k * t * t) + d * (t * t * t)

    def at(self, s):
        """(hely, a cső oldaliránya) az út s részénél (0..1)."""
        n = max(0.0, min(1.0, s)) * STEPS
        i = min(STEPS - 1, int(n))
        t = self.arc[i] + (self.arc[i + 1] - self.arc[i]) * (n - i)
        one, two = self._spot(max(0.0, t - .01)), self._spot(min(1.0, t + .01))
        far = max(1e-6, math.hypot(two.x() - one.x(), two.y() - one.y()))
        return self._spot(t), QPointF((one.y() - two.y()) / far, (two.x() - one.x()) / far)


COMMON = """#version 120
uniform vec2 screen, cells, dir;       // a kép mérete, az ikon képpontjai, merre száll a homok
uniform vec4 src, dst;                 // a két ikon helye és mérete képpontban
uniform float seed, tau, part, flow, born, keep, land, fade;
uniform vec2 even[%d];                 // csak az x: a PyQt számsort nem tud átadni, vektorokat igen
const float LEAVE = %f, FLY = %f, LANDF = %f, FULL = %f;
float hash(vec2 p, float n) {
    vec3 q = fract(vec3(p.xyx) * vec3(.1031, .1030, .0973) + n * .1379 + seed);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}
float cloud(vec2 p, float n) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3. - 2. * f);
    return mix(mix(hash(i, n), hash(i + vec2(1., 0.), n), f.x),
               mix(hash(i + vec2(0., 1.), n), hash(i + vec2(1., 1.), n), f.x), f.y);
}
float order(vec2 at, float down) {     // 0..1: hányadikként mállik le, illetve ülepedik le ez a pont
    float k = clamp(dot(at - .5, dir) + .5, 0., 1.);
    float x = .40 * (1. - k) + .14 * down + .18 * cloud(at * 9., 51.) + .12 * cloud(at * 21., 52.)
              + .22 * hash(floor(at * cells), 53.);
    for (int i = 0; i < %d; i++)       // időben egyenletesen, hogy a cső végig tele legyen
        if (x < even[i + 1].x)
            return (float(i) + clamp((x - even[i].x) / max(even[i + 1].x - even[i].x, 1e-5), 0., 1.)) / %d.;
    return 1.;
}
vec4 place(vec2 at) { return vec4(at / screen * 2. - 1., 0., 1.); }
""" % (STEPS + 1, LEAVE, FLY, LANDF, FULL, STEPS, STEPS)

BODY = (COMMON + """
attribute vec4 a;
uniform float left;                    // 1: a forrás, 0: a cél
varying vec2 at;
void main() {
    at = a.xy;
    vec4 box = left > .5 ? src : dst;
    gl_Position = place(box.xy + a.xy * box.zw);
}
""", COMMON + """
uniform sampler2D image;
uniform float left;
varying vec2 at;
void main() {
    float when = order(at, left > .5 ? at.y : 1. - at.y), seen;
    if (flow > .5) seen = left > .5 ? (when + .03 - part * 1.06) / .03 : (part * 1.03 - when) / .03;
    else seen = left > .5 ? (when * LEAVE - tau) / .08 + 1. : (tau - FULL - when * LEAVE) / .16 + .5;
    vec4 c = texture2D(image, at);
    float alpha = c.a * clamp(seen, 0., 1.) * (left > .5 ? 1. : fade);
    gl_FragColor = vec4(c.rgb * alpha, alpha);
}
""")

GRAIN = (COMMON + """
attribute float a;
uniform sampler2D image;
uniform vec2 way[4];
uniform vec3 tones[8];
uniform vec2 arc[%d];
uniform float many, wide, unit, span, dot_, side, mist;     // unit: a videó mértékegysége képpontban, span: a cső hossza
varying vec4 color;
varying float radius;
vec2 spot(float t) {
    float k = 1. - t;
    return way[0] * k * k * k + way[1] * 3. * k * k * t + way[2] * 3. * k * t * t + way[3] * t * t * t;
}
float along(float s) {
    float n = clamp(s, 0., 1.) * %d.;
    int i = int(min(n, %d.));
    return mix(arc[i].x, arc[i + 1].x, n - float(i));
}
float wave(vec2 c, float n) { return (hash(c, n) + hash(c, n + 1.) + hash(c, n + 2.) - 1.5) * 2.; }   // kb. normális
float ease(float x) { x = clamp(x, 0., 1.); return x * x * (3. - 2. * x); }
vec2 front(vec2 c, float n) {          // hosszú műveletnél: ott, ahol épp fogy vagy épül az ikon
    vec2 at = vec2(.5) + dir * (.5 - part + .10 * wave(c, n)) + vec2(-dir.y, dir.x) * (hash(c, n + 4.) - .5) * .8;
    return clamp(at, .08, .92);
}
void main() {
    gl_Position = vec4(2., 2., 2., 1.);
    gl_PointSize = 1.;
    color = vec4(0.);
    radius = 1.;
    vec2 c = vec2(mod(a, 512.), floor(a / 512.));
    float wob = hash(c, 1.), on, off, age, birth;
    vec2 home, goal;
    vec4 own, there;
    if (flow > .5) {
        float turn = tau / FULL + hash(c, 2.);
        age = fract(turn) * FULL;
        birth = tau - age;
        if (birth < 0.) return;
        c.y += 512. * mod(floor(turn), 64.);                 // minden körben máshonnan máshová
        off = birth;
        on = birth + FULL;
        goal = front(c, 61.);
        home = keep > .5 ? vec2(hash(c, 11.), hash(c, 12.)) : front(c, 71.);
        own = texture2DLod(image, home, 0.);
        there = texture2DLod(image, goal, 0.);
        if (keep > .5 && born < .5 && own.a < .25) return;
    } else {
        own = vec4(0.);
        for (int i = 0; i < 4; i++) {
            home = (floor(vec2(hash(c, 11. + float(i) * 2.), hash(c, 12. + float(i) * 2.)) * cells) + .5) / cells;
            own = texture2DLod(image, home, 0.);
            if (own.a > .25) break;
        }
        if (own.a <= .25) return;
        goal = home;
        there = own;
        off = order(home, home.y) * LEAVE;
        on = FULL + order(home, 1. - home.y) * LEAVE;
        if (born > .5) off = max(0., on - 1.7 - 1.1 * hash(c, 23.));
        age = tau - off;
        birth = off;
        if (tau <= off || tau >= on) return;
    }
    vec3 d = vec3(wave(c, 31.), wave(c, 34.), wave(c, 37.));
    float ph = 6.2832 * hash(c, 3.), pick = hash(c, 4.);
    float rho = pick < .74 ? .86 + .14 * hash(c, 5.) : .9 * sqrt(hash(c, 5.));
    // csavarodó színes szalagok, amelyekbe a többi szín szemei is belekeverednek
    float band = floor((ph / 3.1416 + .55 * sin(birth * 3.1) + .30 * sin(birth * 7.3 + ph) + birth * .35) * many / 2.
                       + .34 * wave(c, 41.));
    if (hash(c, 6.) > .87) band = floor(hash(c, 7.) * many);
    vec3 tone = tones[int(mod(band, many))] * mix(.86, 1.16, hash(c, 8.)) + .03 * hash(c, 9.);

    float take = FLY * (1. + .35 * wob), trip = max(on - off - take - LANDF, .5);
    float f1 = clamp(age / take, 0., 1.), f2 = clamp((tau - on + LANDF) / LANDF, 0., 1.), g = 1. - f2;
    vec2 at, target = dst.xy + goal * dst.zw;
    float sn = 0., cs = 0., pipe = 0., s = 0.;
    if (born > .5) {                                         // nincs honnan jönnie: körben, a semmiből gyűlik össze
        float t = clamp(age / (on - off), 0., 1.), turn = 6.2832 * wob + 1.3 * (1. - t);
        at = target + vec2(cos(turn), .8 * sin(turn)) * (1. + 1.2 * pick) * dst.zw * pow(1. - t, 1.7);
        f1 = clamp(t / .3, 0., 1.);
        g = clamp((1. - t) / .35, 0., 1.);
    } else {
        float y = clamp((age - take) / trip, 0., 1.);
        y = clamp(y + .05 * sin(y * 3.1416) * d.z, 0., 1.);
        s = y * span;
        float t = along(y);
        vec2 mid = spot(t), on_ = normalize(spot(min(1., t + .01)) - spot(max(0., t - .01)));
        float an = ph - s * .016 + tau * 4.6 + .55 * sin(s / 46. - tau * 3.4 + rho * 2.) + .25 * sin(s / 19. + tau * 5. + wob * 2.5);
        float r = wide * clamp(rho + .05 * sin(tau * 6. + wob * 6.3), 0., 1.);
        sn = sin(an);
        cs = cos(an);
        at = mid + vec2(-on_.y, on_.x) * r * sn - on_ * r * cs * .30;
        sn *= r / wide;
        vec2 gust;
        if (f1 < 1.) {                                       // a helyéről a cső szájába
            vec2 start = src.xy + home * src.zw;
            gust = dir * (18. * pow(f1, 1.4) * (1. + .5 * d.x) + 4. * sin(tau * 7. + home.y * 11.) * f1)
                   + vec2(0., -7. * f1 * (1. + d.y) + 5. * sin(tau * 6. + home.x * 13. + d.z) * f1);
            at = mix(start + gust * unit, at, pow(f1, 2.1));
        }
        if (f2 > 0.) {                                       // a cső végéből a helyére
            gust = -dir * (18. * pow(g, 1.4) * (1. + .5 * d.y) - 4. * sin(tau * 7. + goal.y * 11.) * g)
                   + vec2(0., -7. * g * (1. + d.x) + 5. * sin(tau * 6. + goal.x * 13. + d.z) * g);
            at = mix(target + gust * unit, at, pow(g, 2.1));
        }
        pipe = ease((f1 - .85) / .15) * (1. - ease(f2 / .15));
    }
    if ((cs < 0.) != (side < .5) && mist < .5) return;       // előbb a cső hátulja, aztán az eleje
    bool last = g < 1. && (born > .5 ? g < f1 : f2 > 0.);
    vec4 body = last ? there : own;
    float k = last ? ease(g) : ease(f1), much = last ? ease(g / .5) : ease(f1 / .45);
    if (body.a < .25) body.rgb = tone;
    float lines = (.09 * sin(s / 15. + 2.4 * sn - tau * 9.) + .05 * sin(s / 7. + 3.1 * sn - tau * 14.)) * (cs > 0. ? 1. : .35);
    float shade = born > .5 ? 1. : 1. + k * (.02 - .46 * abs(sn * sn * sn) - .12 * sn + .05 * cs + lines);
    vec3 rgb = clamp(mix(body.rgb, tone, much) * shade, 0., 1.);
    float shine = cs > -.2 ? pipe * (.60 * exp(-pow((sn + .52) / .10, 2.)) + .20 * exp(-pow((sn - .70) / .07, 2.))) : 0.;
    rgb += (1. - rgb) * shine;
    float alpha = (1. - .35 * k * (cs < 0. ? 1. : 0.)) * (.72 + .28 * much);
    if (keep > .5 && born < .5) alpha *= min(1., f1 / .3);   // az eredeti ott marad: csak fokozatosan válik el tőle
    if (born > .5) alpha *= f1;
    if (land < .5) alpha *= g;                               // nincs hol összeállnia: a végén elfogy
    radius = dot_ * mix(.72, 1.28, hash(c, 10.));
    if (mist > .5) {
        radius = 7. * unit;
        alpha *= .05 * k * (1. - .75 * pipe);
    }
    gl_PointSize = 2. * radius + 1.;
    gl_Position = place(at);
    color = vec4(rgb * alpha, alpha) * fade;
}
""" % (STEPS + 1, STEPS, STEPS - 1), """#version 120
uniform float mist;
varying vec4 color;
varying float radius;
void main() {
    float far = length(gl_PointCoord - .5) * (2. * radius + 1.);
    gl_FragColor = color * (mist > .5 ? exp(-4. * far * far / (radius * radius)) : clamp(radius + .5 - far, 0., 1.));
}
""")


def _paces(pix, way):
    """A mállás üteme: ennél a nyers értéknél jár a pontok 0, 1/16, 2/16 … része. A videokártya eszerint adagolja."""
    image, rnd, out = pix.toImage(), random.Random(3), []
    width, height = max(1, image.width()), max(1, image.height())
    for n in range(40 * 40):
        x, y = (n % 40 + .5) / 40, (n // 40 + .5) / 40
        if image.pixelColor(min(width - 1, int(x * width)), min(height - 1, int(y * height))).alpha() < 64:
            continue
        k = max(0.0, min(1.0, (x - .5) * way.x() + (y - .5) * way.y() + .5))
        # a két zaj eloszlását a szomszédos véletlenek átlaga közelíti
        out.append(.40 * (1 - k) + .14 * y + .18 * (rnd.random() + rnd.random()) / 2 + .12 * (rnd.random() + rnd.random()) / 2
                   + .22 * rnd.random())
    out = sorted(out) or [0.0, 1.0]
    return [out[round((len(out) - 1) * n / STEPS)] for n in range(STEPS + 1)]


class Cso(Homok):
    """A videokártyával rajzolt cső. image(zone, items): a zone (főablakbeli hely) képe, benne az összes úton lévő fájl.

    Egy elem (item) tulajdonságai: pix, src (None: a semmiből), dst, shades, keep, land, seed, tau (mp), grown (None: rövid
    művelet; egyébként ennyi van kész a hosszúból), glow (0..1: mennyire látszik), bodies: a (forrás, cél) ikonját rajzolja-e."""

    def __init__(self, dpr=1.0):                             # noqa: super().__init__ – más képet rajzol, a környezet közös
        self.context = self.surface = self.frame = self.soft = None
        self.textures, self.programs, self.buffers, self.places = [], {}, {}, {}
        self.pictures, self.rhythm = {}, {}
        self.dpr, self.size = dpr, QSize()
        try:
            self._open()
        except Exception:
            self.close()
            raise

    def _load(self):
        self._compile((("body", BODY), ("grain", GRAIN)))
        self._buffer("square", array.array("f", (0, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0)), 4)
        self._buffer("grains", array.array("f", range(GRAINS)), 1)

    def _picture(self, pix):
        """Az ikon a videokártyán; amelyik már nem kell, azt az image() törli."""
        from PyQt6.QtOpenGL import QOpenGLTexture
        key = pix.cacheKey()
        if key not in self.pictures:
            texture = QOpenGLTexture(pix.toImage(), QOpenGLTexture.MipMapGeneration.DontGenerateMipMaps)
            texture.setMinMagFilters(QOpenGLTexture.Filter.Linear, QOpenGLTexture.Filter.Linear)
            texture.setWrapMode(QOpenGLTexture.WrapMode.ClampToEdge)
            self.pictures[key] = texture
            self.textures.append(texture)
        return self.pictures[key]

    def _many(self, program, name, values):
        key = program, name
        if key not in self.places:
            self.places[key] = program.uniformLocation(name)
        program.setUniformValueArray(self.places[key], [QVector2D(v, 0) if isinstance(v, float) else v for v in values])

    def _tell(self, name, zone, item, road):
        """Egy elem közös paraméterei; road: a cső útja (None: a semmiből)."""
        program, dpr = self.programs[name], self.dpr
        program.bind()

        def box(rect):
            return QVector4D((rect.x() - zone.x()) * dpr, (rect.y() - zone.y()) * dpr, rect.width() * dpr, rect.height() * dpr)
        way = road.way if road is not None else QPointF(0, 1)           # a semmiből alulról fölfelé épül
        key = item.pix.cacheKey(), round(way.x(), 1), round(way.y(), 1)
        if key not in self.rhythm:
            self.rhythm[key] = _paces(item.pix, way)
        flow = item.grown is not None
        for one, value in (("screen", QVector2D(self.size.width(), self.size.height())),
                           ("cells", QVector2D(item.pix.width(), item.pix.height())), ("dir", QVector2D(way)),
                           ("src", box(item.src if item.src is not None else item.dst)), ("dst", box(item.dst)),
                           ("seed", float(item.seed)), ("tau", float(item.tau)), ("part", float(item.grown or 0.0)),
                           ("flow", float(flow)), ("born", float(road is None)), ("keep", float(item.keep)),
                           ("land", float(item.land)), ("fade", float(item.glow))):
            self._set(program, one, value)
        self._many(program, "even", self.rhythm[key])
        return program

    def _body(self, zone, item, road, left):
        self._picture(item.pix).bind()
        program = self._tell("body", zone, item, road)
        self._set(program, "left", float(left))
        self._draw(program, "square")

    def _sand(self, zone, item, road, most):
        dpr = self.dpr
        size = (road.size if road is not None else item.dst.height()) * dpr
        unit = size / 150
        fine = .53 * unit                                    # ekkora volna a szem a videó arányaival
        dot = max(.66, fine)                                 # ennél kisebb szem nem látszana: inkább kevesebb
        # hosszabb úton arányosan több szem kell, hogy a cső ugyanolyan sűrű maradjon
        share = .6 if road is None else max(1.0, 1.35 * road.length * dpr / unit / 1000)
        count = min(most, GRAINS, max(3000, round(GRAINS * min(1.0, (fine / dot) ** 2) * share)))
        self._picture(item.pix).bind()
        program = self._tell("grain", zone, item, road)
        tones = [QColor(c) for c in item.shades or DUNE][:8]
        self._many(program, "tones", [QVector3D(c.redF(), c.greenF(), c.blueF()) for c in (tones * 8)[:8]])
        if road is not None:
            self._many(program, "way", [QVector2D((q.x() - zone.x()) * dpr, (q.y() - zone.y()) * dpr) for q in road.points])
            self._many(program, "arc", road.arc)
        for name, value in (("many", float(len(tones))), ("wide", (road.wide if road is not None else 1.0) * dpr),
                            ("unit", unit), ("span", road.length * dpr / unit if road is not None else 1.0), ("dot_", dot)):
            self._set(program, name, float(value))
        for mist, side, share in ((1, 0, .1), (0, 0, 1), (0, 1, 1)):          # köd, a cső hátulja, eleje
            self._set(program, "mist", float(mist))
            self._set(program, "side", float(side))
            self._draw(program, "grains", round(count * share))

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
            keep = {item.pix.cacheKey() for item in items}
            for key in [one for one in self.pictures if one not in keep]:
                texture = self.pictures.pop(key)
                self.textures.remove(texture)
                texture.destroy()
            if len(self.rhythm) > 64:
                self.rhythm.clear()
            gl.glDisable(0x0B71)                                                # mélység
            gl.glEnable(0x0BE2)                                                 # keverés
            gl.glBlendFunc(1, 0x0303)
            gl.glEnable(0x8642)                                                 # a szemek mérete és kerek alakja
            gl.glEnable(0x8861)
            gl.glClearColor(0, 0, 0, 0)
            self.frame.bind()
            gl.glViewport(0, 0, size.width(), size.height())
            gl.glClear(0x4000)
            gl.glActiveTexture(0x84C0)
            roads = [Palya(item.src, item.dst) if item.src is not None else None for item in items]
            for item, road in zip(items, roads):
                for left, wanted in zip((True, False), item.bodies):
                    if wanted:
                        self._body(zone, item, road, left)
            for item, road in zip(items, roads):
                if item.glow > 0 and (item.grown is not None or 0 < item.tau < WHOLE):
                    self._sand(zone, item, road, MOST // max(1, len(items)))
            image = self.frame.toImage(False)                                   # fejjel lefelé rajzoltuk: így áll jól
            self.frame.release()
        finally:
            self.context.doneCurrent()
        image.setDevicePixelRatio(self.dpr)
        return image

    def close(self):
        super().close()
        self.pictures = {}
