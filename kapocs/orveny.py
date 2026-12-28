"""Örvény: a homok foszlányokban szakad le az ikonról, széles, hajladozó forgószélben kavarog át egyenesen az új helyére, és ott
ugyanígy, visszafelé áll össze. Másolás és áthelyezés (Orveny), be- és kicsomagolás (Csomagolo), rövid művelet (OrvenySzallo),
törlés (OrvenyTorles) és a Beállítások kipróbálása (OrvenyProba).

A szemek helyét a videokártya számolja (OrvenyGep, a homokcso.Cso alapjain). Ahol nincs használható videokártya (usable), ott a
Forgószél (forgoszel.py) megy helyette."""
import math
import os
import random
from types import SimpleNamespace

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QPainter, QRegion, QVector2D, QVector3D, QVector4D

from . import felulet, homokcso, porszallas
from .fajlikonok import document_icon
from .forgoszel import Forgoszel
from .homokcso import COMMON, DUNE, STEPS, _paces
from .szelfujas import STAGGER, Kep, Szelfujas, paint_note

TRIP = 2.45                                    # ennyi ideig úszik egy szem egy közepes, 640 képpontos úton (mp)
WAIT, TEAR = .25, 1.6                          # rövid műveletnél: várakozás, és ennyi idő alatt szakad szét egy ikon
SPREAD = 1.18                                  # a leglassabb szem útja az átlagoshoz képest
LEAST = 1.3                                    # legalább ennyi ideig szakad le a homok, akkor is, ha a művelet hamarabb kész
SAND = 46000                                   # ennyi szem jár egy közepes örvényben
DOTS = """#version 120
uniform float mist;
varying vec4 color;
varying float radius;
varying vec2 tangent;
void main() {
    vec2 delta = (gl_PointCoord - .5) * vec2(1., -1.) * (2. * radius + 1.);
    float along = dot(delta, tangent), across = dot(delta, vec2(-tangent.y, tangent.x));
    float d = along*along + across*across * (mist > .5 ? 2. : 5.);
    gl_FragColor = color * exp(-3.2 * d / (radius*radius + .08));
}
"""

EXTRA = """
uniform float clock, girth, unit;
float ragged(vec2 s) { return order(s, s.y); }
"""

BODY = (COMMON + EXTRA + """
attribute vec4 a;
varying vec2 at;
void main() { at = a.xy; gl_Position = place(src.xy + a.xy * src.zw); }
""", COMMON + EXTRA + """
uniform sampler2D image;
uniform float left;                    // 1: fogy (part: ennyi hiányzik), 0: épül (part: ennyi van kész)
varying vec2 at;
void main() {
    float when = ragged(at), rest = left > .5 ? when - (part * 1.04 - .02) : (part * 1.04 - .02) - when;
    if (rest <= 0.) discard;
    float loose = 1. - smoothstep(0., .22, rest);              // a szakadás széle lobog a szélben
    vec2 p = at + .10 * loose * vec2(cloud(at * 5. + clock * 5., 85.) - .5, cloud(at * 5. - clock * 5., 86.) - .5);
    vec4 c = texture2D(image, clamp(p, 0., 1.));
    c.a *= smoothstep(0., .035, rest) * fade;
    gl_FragColor = vec4(c.rgb * c.a, c.a);
}
""")

GRAIN = (COMMON + EXTRA + """
attribute float a;
uniform sampler2D image, image2;       // a forrás és az új elem képe
uniform vec2 way[4], arc[%d];
uniform vec3 tones[8];
uniform float span, last, once, air, side, mist, partD, trip;       // span: az út hossza; last: eddig szakadnak le szemek; once: egyszer, nem folyamatosan
varying vec4 color;
varying float radius;
varying vec2 tangent;
vec2 spot(float t) {
    float k = 1. - t;
    return way[0] * k * k * k + way[1] * 3. * k * k * t + way[2] * 3. * k * t * t + way[3] * t * t * t;
}
float along(float s) {
    float n = clamp(s, 0., 1.) * %d.;
    int i = int(min(n, %d.));
    return mix(arc[i].x, arc[i + 1].x, n - float(i));
}
float spread(vec2 c, float n) { return (hash(c, n) + hash(c, n + 1.) + hash(c, n + 2.)) / 1.5 - 1.; }
vec2 front(vec2 c, float n, float much) {                      // ott, ahol épp fogy vagy épül az ikon
    return clamp(vec2(.5) + dir * (.5 - much + .13 * spread(c, n)) + vec2(-dir.y, dir.x) * (hash(c, n + 4.) - .5) * .95, .04, .96);
}
void main() {
    gl_Position = vec4(2., 2., 2., 1.);
    gl_PointSize = 1.;
    color = vec4(0.);
    radius = 1.;
    tangent = vec2(1., 0.);
    vec2 c = vec2(mod(a, 512.), floor(a / 512.));
    vec3 tone = tones[int(min(7., hash(c, 8.) * 8.))] * mix(.90, 1.18, hash(c, 9.));
    float loose = once > .5 ? 1. : .52, kind = hash(c, 1.), now = clock, k, s, r, angle, alpha = 1., way_ = 1., wild = 0., q, ends = 0.;
    vec2 shift = vec2(0.);                                     // eltérés az út mentén (x), és hogy melyik ikonhoz mennyire tartozik
    vec2 T0 = normalize(way[1] - way[0]), T1 = normalize(way[3] - way[2]);
    if (kind < .13) {                                          // maga a forgószél: por, ami végig kereng az úton
        float life = mix(.9, 1.7, hash(c, 63.));
        q = hash(c, 64.);
        k = fract(now / life + hash(c, 65.));
        s = .03 + .90 * hash(c, 66.) + .07 * k;
        float head = now / trip - s * .9, tail = (now - last) / trip - s * .9;
        r = mix(30., 58., pow(abs(2. * s - 1.), 2.)) * (.5 + .9 * q) * unit * girth;
        if (land < .5) r *= 1. + 1.2 * s;
        if (air > .5) r *= 2.2 - 1.2 * s;
        angle = 6.2832 * hash(c, 67.) + 7.5 / (.55 + q) * now;
        alpha = .55 * sin(3.1416 * k) * smoothstep(0., .15, head) * (1. - smoothstep(0., .15, tail)) * (land < .5 ? 1. - smoothstep(.45, .95, s) : 1.) * (air > .5 ? smoothstep(0., .4, s) : 1.);
        if (alpha < .01) return;
    } else {
        // a homok foszlányokban szakad le: egy foszlány szemei egy helyről, egyszerre indulnak, és útközben porlanak szét
        vec2 home, goal, j = vec2(floor(hash(c, 2.) * 54.), 7.);
        float life, age, cyc = 0.;
        vec2 off = vec2(spread(c, 21.), spread(c, 24.));
        if (once > .5) {
            home = goal = vec2(hash(c, 61.), hash(c, 62.));
            life = trip * mix(.80, 1.18, .5 * cloud(home * 3., 64.) + .5 * hash(c, 65.));
            age = now - .25 - %f * ragged(home) - .07 * hash(c, 63.);
            q = .70 * cloud(home * 5.5, 66.) + .30 * hash(c, 67.);
        } else {
            bool lone = kind > .80;                            // a foszlányok közt egyenként szálló szemek
            if (lone) j = c + 600.;
            life = trip * mix(.82, 1.18, hash(j, 3.));
            float turn = now / life + hash(j, 4.), late = lone ? 0. : .16 * pow(hash(c, 5.), 1.6) * trip;
            cyc = floor(turn);
            age = fract(turn) * life - late;
            if (now - age < 0. || now - age > last) return;
            life *= .84;
            if (lone) life *= 1.19;
            j.y += 40. * mod(cyc, 97.);
            home = (keep > .5 ? vec2(.10) + .80 * vec2(hash(j, 11.), hash(j, 12.)) : front(j, 71., part)) + off * vec2(.17, .12);
            goal = front(j, 61., partD) + off.yx * vec2(.16, .12);
            home = clamp(home, .02, .98);
            goal = clamp(goal, .02, .98);
            q = mix(hash(j, 13.), hash(c, 67.), .34);
        }
        k = age / life;
        if (k <= 0. || k >= 1.) return;
        vec4 skin = texture2D(image, home), skin2 = texture2D(image2, goal);
        if (skin.a <= .25 && air < .5) return;
        if (land > .5 && skin2.a <= .25) alpha *= 1. - smoothstep(.70, .92, k);
        vec2 h = (home - .5) * src.zw, g = (goal - .5) * dst.zw, N0 = vec2(-T0.y, T0.x), N1 = vec2(-T1.y, T1.x);
        float a0 = dot(h, N0), a1 = dot(g, N1), near_ = smoothstep(0., .26, k), far_ = land > .5 ? smoothstep(.74, 1., k) : 0.;
        way_ = near_ * (1. - far_);
        wild = smoothstep(.10, .50, k) * (land > .5 ? 1. - smoothstep(.55, .92, k) : 1.);
        s = mix(k, k * k * (3. - 2. * k), .72);
        r = mix(once > .5 ? 30. : 41., 66., pow(abs(2. * s - 1.), 2.2)) * (.40 + .95 * q) * unit * girth;
        if (land < .5) r *= 1. + 1.3 * s;
        if (air > .5) r *= 2.2 - 1.2 * s;
        r = mix(mix(abs(a0), r, near_), abs(a1), far_) * (1. + (hash(c, 72.) - .5) * .7 * wild * loose);
        // pontosan a helyéről indul, és egész fordulatok után pontosan a helyére ér
        float from = a0 < 0. ? 3.1416 : 0., to = a1 < 0. ? 3.1416 : 0., raw = (3.0 + span / (300. * unit)) / (.55 + q);
        angle = from + (6.2832 * floor(raw * .62 + .5) + to - from) * mix(k, k * k * (3. - 2. * k), .5) + (hash(c, 71.) - .5) * 1.7 * wild * loose;
        shift.x = dot(h, T0) * (1. - smoothstep(0., .34, k)) + dot(g, T1) * (land > .5 ? smoothstep(.66, 1., k) : 0.) + spread(c, 73.) * 26. * wild * unit * loose;
        float veil = cloud(vec2(angle * .9 - 2.2 * now, s * span / (34. * unit)), 68.);
        alpha *= mix(1., mix(once > .5 ? .26 : .14, 1., smoothstep(.30, .60, veil)), way_);
        float dusty = (air > .5 ? 1. : smoothstep(.10, .42, k)) * (land > .5 ? 1. - smoothstep(.70, .95, k) : 1.);
        tone = mix(k < .56 || land < .5 ? skin.rgb : skin2.rgb, tone, dusty);
        if (air > .5) alpha *= smoothstep(0., .45, k);
        else if (keep > .5) alpha *= smoothstep(0., .07, k);        // az eredeti ott marad: csak fokozatosan válik el tőle
        if (land < .5) alpha *= 1. - smoothstep(.50, 1., k);   // törléskor szétoszlik a levegőben
    }
    // A középső szakaszon közös spirálokra simulnak a szemek.
    float silk = smoothstep(.02, .34, s) * (1. - smoothstep(.67, .99, s));
    float lane = floor(hash(c, 81.) * 6.);
    float turns = clamp(1.3 + span / (650. * unit), 1.6, 3.8);
    float phase = 6.28318 * (turns*s + lane/6.) - 2.7*now + .19*spread(c, 82.);
    float bundle = unit*girth*(33. + 5.*sin(lane*2.1) + 4.*spread(c, 87.));
    float silkY = bundle*cos(phase);
    float z = mix(sin(angle), sin(phase), silk);
    if ((side > .5) == (z < 0.)) return;
    float t = along(s);
    vec2 mid = spot(t), T = normalize(spot(min(1., t + .01)) - spot(max(0., t - .01))), N = vec2(-T.y, T.x);
    // a tengelye hajladozik, ahogy a valódi porördögé
    float bend = smoothstep(0., .28, s) * (land > .5 ? 1. - smoothstep(.72, 1., s) : 1.);
    mid += N * bend * unit * girth * (20. * sin(now * 1.4 - s * 5.) + 16. * (cloud(vec2(now * .9, s * 3.2), 69.) - .5));
    float slope = -bundle * sin(phase) * 6.28318 * turns / max(span, 1.);
    tangent = normalize(T + N * slope * silk);
    vec2 at = mid + N * mix(r*cos(angle), silkY, silk)
            + T * (shift.x + .30 * r * z * way_) * (1. - .94*silk);
    if (land < .5) at += vec2(150., -46.) * unit * girth * pow(s, 3.) * (.5 + hash(c, 74.));
    float swirl = 90. * unit;
    at += way_ * .16 * swirl * girth * vec2(cloud(at / swirl + now * .8, 51.) - .5, cloud(at / swirl - now * .8, 52.) - .5);
    tone *= mix(1., mix(.46, 1.18, .5 + .5 * z) - .10 * cos(angle), way_);        // hátul árnyékban, elöl és balról fényben
    tone = mix(tone, vec3(1., .97, .90), .16 * way_);
    radius = max(.85, unit * mix(1.45, 2.35, hash(c, 10.)));
    alpha *= mix(.86, .48, silk);
    if (mist > .5) {
        radius = 10. * unit;
        alpha *= .028 * way_;
    }
    gl_PointSize = 2. * radius + 1.;
    gl_Position = place(at);
    alpha *= fade;
    color = vec4(clamp(tone, 0., 1.) * alpha, alpha);
}
""" % (STEPS + 1, STEPS, STEPS - 1, TEAR), DOTS)


def share(length, side):
    """(vastagság, a szemek aránya) egy út hossza és az ikonja mérete szerint: kis ikonhoz és rövid úthoz kisebb örvény illik."""
    size = max(.42, min(1.6, side / 72))
    return size * max(.42, min(1., length / 420)), size * max(.45, min(1.5, length / 640))


class Ut:
    """Az örvény tengelye: a két ikon közepe közt hajló görbe. Egymás mellettieknél alul (ha ott nincs hely, fölül) kanyarodik át,
    egymás alattiaknál oldalra hajlik."""

    def __init__(self, a, b, area, side):
        a, b = QPointF(a), QPointF(b)
        dx, dy = b.x() - a.x(), b.y() - a.y()
        self._irany(a, b)
        if abs(dx) >= .7 * abs(dy):
            want = max(.95 * side, min(.40 * self.far, 3.2 * side))
            down, up = area.bottom() - 30 - max(a.y(), b.y()), min(a.y(), b.y()) - area.top() - 30
            deep = max(0., min(want, down)) if down >= .8 * want or down >= up else -min(want, up)
            one, two = a + QPointF(.10 * dx, 1.33 * deep), b + QPointF(-.10 * dx, 1.33 * deep)
        else:
            room = area.right() - 60 - max(a.x(), b.x())
            out = min(.42 * abs(dy), 2.6 * side) * (1 if room > 1.2 * side else -1)
            one, two = a + QPointF(out + .10 * dx, .42 * dy), b + QPointF(out - .10 * dx, -.42 * dy)
        self._gorbe(a, one, two, b)

    @classmethod
    def free(cls, box, area, tall=5.2, into=False):
        """Egy ikontól a levegőbe (vagy into: onnan az ikonhoz): lefelé, ha ott nincs hely, fölfelé; a szél irányába dőlve."""
        self, at, side = cls.__new__(cls), QPointF(box.center()), box.height()
        down, up = area.bottom() - 24 - at.y(), at.y() - area.top() - 24
        tall = max(.8 * side, min(tall * side, down)) if down > 1.5 * side or down >= up else -max(.8 * side, min(tall * side, up))
        lean = -1 if at.x() > area.x() + .75 * area.width() else 1
        away = QPointF(lean * .55 * side, tall)
        points = at, at + away * .36 - QPointF(.35 * lean * side, 0), at + away * .7 - QPointF(.18 * lean * side, 0), at + away
        self._irany(points[0], points[-1])
        self.way = QPointF(0, 1)
        self._gorbe(*(reversed(points) if into else points))
        return self

    def _irany(self, a, b):
        dx, dy = b.x() - a.x(), b.y() - a.y()
        self.far = max(1., math.hypot(dx, dy))
        self.way = QPointF(dx / self.far, dy / self.far)

    def _gorbe(self, *points):
        """A pontok és az egyenlő hosszú szakaszok határai, hogy a homok mindenütt egyformán haladjon."""
        self.points = points
        spots = [self.at(i / 64) for i in range(65)]
        long = [0.]
        for one, two in zip(spots, spots[1:]):
            long.append(long[-1] + math.hypot(two.x() - one.x(), two.y() - one.y()))
        self.length, self.arc, i = max(1., long[-1]), [], 0
        for n in range(STEPS + 1):
            want = long[-1] * n / STEPS
            while i < 63 and long[i + 1] < want:
                i += 1
            self.arc.append((i + (want - long[i]) / max(1e-6, long[i + 1] - long[i])) / 64)

    def at(self, t):
        a, b, c, d = self.points
        k = 1 - t
        return a * (k * k * k) + b * (3 * k * k * t) + c * (3 * k * t * t) + d * (t * t * t)

    def region(self, girth):
        """Amit az örvény érinthet: csak ezt kell kiszámolni és újrafesteni."""
        pad, spots, area = round(125 * girth) + 24, [self.at(i / 12).toPoint() for i in range(13)], QRegion()
        for a, b in zip(spots, spots[1:]):
            area += QRect(a, b).normalized().adjusted(-pad, -pad, pad, pad)
        return area

    def trip(self):
        return TRIP * max(.62, min(1.2, math.sqrt(self.length / 640)))


class OrvenyGep(homokcso.Cso):
    """image(zone, items): a zone (főablakbeli hely) képe. Egy elem: road, src, dst, pix, pix2 (a forrás és az új elem képe), shades, seed,
    clock (mp), last (eddig szakadnak le szemek), part (ennyi hiányzik a forrásból), done (ennyi áll az újból), keep, land, once (egyszer
    szakad szét, nem folyamatosan), air (a semmiből), trip, girth, count, fade, left, right (a fogyó, illetve az épülő ikont rajzolja-e)."""

    def _load(self):
        import array
        self._compile((("body", BODY), ("grain", GRAIN)))
        self._buffer("square", array.array("f", (0, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0)), 4)
        self._buffer("grains", array.array("f", range(homokcso.GRAINS)), 1)

    def _tell(self, name, zone, item, pix, box, part):
        program, dpr = self.programs[name], self.dpr
        program.bind()

        def place(rect):
            return QVector4D((rect.x() - zone.x()) * dpr, (rect.y() - zone.y()) * dpr, rect.width() * dpr, rect.height() * dpr)
        way = item.road.way
        key = pix.cacheKey(), round(way.x(), 1), round(way.y(), 1)
        if key not in self.rhythm:
            self.rhythm[key] = _paces(pix, way)
        for one, value in (("screen", QVector2D(self.size.width(), self.size.height())), ("cells", QVector2D(pix.width(), pix.height())),
                           ("dir", QVector2D(way)), ("src", place(box)), ("dst", place(item.dst)), ("seed", float(item.seed)),
                           ("part", float(part)), ("keep", float(item.keep)), ("land", float(item.land)), ("fade", float(item.fade)),
                           ("clock", float(item.clock)), ("girth", float(item.girth)), ("unit", float(dpr))):
            self._set(program, one, value)
        self._many(program, "even", self.rhythm[key])
        return program

    def _body(self, zone, item, left):
        pix, box, part = (item.pix, item.src, item.part) if left else (item.pix2, item.dst, item.done)
        self._picture(pix).bind(0)
        program = self._tell("body", zone, item, pix, box, part)
        program.setUniformValue(program.uniformLocation("image"), 0)
        self._set(program, "left", float(left))
        self._draw(program, "square")

    def _sand(self, zone, item, side):
        dpr = self.dpr
        self._picture(item.pix2).bind(1)
        self._picture(item.pix).bind(0)
        program = self._tell("grain", zone, item, item.pix, item.src, item.part)
        program.setUniformValue(program.uniformLocation("image"), 0)
        program.setUniformValue(program.uniformLocation("image2"), 1)
        tones = [QColor(c) for c in item.shades or DUNE][:8]
        self._many(program, "tones", [QVector3D(c.redF(), c.greenF(), c.blueF()) for c in (tones * 8)[:8]])
        self._many(program, "way", [QVector2D((q.x() - zone.x()) * dpr, (q.y() - zone.y()) * dpr) for q in item.road.points])
        self._many(program, "arc", item.road.arc)
        for name, value in (("span", item.road.length * dpr), ("last", item.last), ("once", item.once), ("air", item.air), ("partD", item.done), ("trip", item.trip),
                            ("side", side)):
            self._set(program, name, float(value))
        for mist, share in ((1, .12), (0, 1)):
            self._set(program, "mist", float(mist))
            self._draw(program, "grains", round(item.count * share))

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
            used = {pix.cacheKey() for item in items for pix in (item.pix, item.pix2)}
            for key in [one for one in self.pictures if one not in used]:
                texture = self.pictures.pop(key)
                self.textures.remove(texture)
                texture.destroy()
            if len(self.rhythm) > 64:
                self.rhythm.clear()
            for one in (0x0BE2, 0x8642, 0x8861):                                # keverés, a szemek mérete és kerek alakja
                gl.glEnable(one)
            gl.glDisable(0x0B71)
            gl.glBlendFunc(1, 0x0303)
            gl.glClearColor(0, 0, 0, 0)
            self.frame.bind()
            gl.glViewport(0, 0, size.width(), size.height())
            gl.glClear(0x4000)
            for item in items:
                self._sand(zone, item, 0)
            for item in items:
                for left, wanted in ((True, item.left), (False, item.right)):
                    if wanted:
                        self._body(zone, item, left)
            for item in items:
                self._sand(zone, item, 1)
            image = self.frame.toImage(False)
            self.frame.release()
        finally:
            self.context.doneCurrent()
        image.setDevicePixelRatio(self.dpr)
        return image


class OrvenyKep(porszallas.CsoKep):
    def make(self, dpr):
        return OrvenyGep(dpr)

    def draw(self, zone, dpr, items) -> bool:
        """A Reteg a szálló ikonokat adja át (OrvenySzallo): azokból itt lesz örvény. Ha közben elmegy a videokártya, onnantól a
        Forgószél megy helyette."""
        was = self.on
        if was and not super().draw(zone, dpr, [one.item() if isinstance(one, OrvenySzallo) else one for one in items]):
            _USABLE[:] = [False]
        return self.on


_USABLE = []


def usable() -> bool:
    """Van-e videokártya, amely ezt ki tudja rajzolni. Csak egyszer nézi meg."""
    return porszallas.works(_USABLE, OrvenyGep)


class Orveny(Forgoszel):
    """Hosszú művelet: a forrás a valódi haladás szerint fogy (áthelyezés) vagy a helyén marad, az új elem pedig a megérkezett homokból
    épül föl, ezért a végén még annyi ideig tart, amíg az utolsó szemek is célba érnek."""
    MOST = 8                                                 # ennél több forrásból már nem indul külön örvény
    enough = property(lambda self: self.lit > .2)
    LIT = 0.                                                 # ha csak felvillant, a végét akkor is végigjátssza
    CLEAR = .3                                               # a vége után ennyivel tűnik el minden az elköltözött fájl helyéről (mp)

    def __init__(self, owner, source, target, move=False, sources=None, there=None):
        """there: a művelet már kész (rövid volt), az új elem ebben a panelben van: a látvány magától lefut."""
        super().__init__(owner, source, target, move)
        self.timer.setInterval(16)
        self.there, self.here, self.waited = there, None, 0.  # a Porhid.runs ezekből tudja, hol fut
        self.sources = list(sources or ([source] if source else []))[:self.MOST]
        self.skins = [self.left] if move else [porszallas.Szemcses(True) for _ in self.sources]
        self.tube, self.starts, self.past, self.halt = OrvenyKep(True), [], [(0., 0.)], 1e9
        self.spot = {}                                       # az épen maradó források közepe a végén: {útvonal: hely}
        self.names, self.visible = [], {}                    # a starts útvonalai, és amelyik ikonja látszik is: {útvonal: nézet}
        self.fog, self.zone, self.late = None, QRect(), TRIP
        if there is not None:
            there.view.leaving = there.view.leaving | {target}
            self.highlight = there.view
            if getattr(owner.page, "ctrl", None) is not None and owner.page.ctrl.opt("glass_break_sound", True):
                porszallas.play_sound(porszallas.SEEN)

    def _done(self):
        """Ennyi homok ért már célba: ami self.late másodperce szakadt le."""
        want, before = self.t - self.late, (0., 0.)
        for one in self.past:
            if one[0] > want:
                k = (want - before[0]) / max(1e-6, one[0] - before[0])
                return before[1] + (one[1] - before[1]) * max(0., min(1., k))
            before = one
        return before[1] if want > 0 else 0.

    def _area(self):
        """Ezen belül kanyarodhat: egy panelen belüli műveletnél a panel, különben az egész oldal."""
        folder = os.path.dirname(self.target)
        pane = self.owner._pane(folder) if self.source and os.path.dirname(self.source) == folder else None
        if pane is None:
            return self.owner.page.rect()
        port = pane.view.viewport()
        return QRect(port.mapTo(self.owner.page, QPoint(0, 0)), port.size()).adjusted(0, 0, 0, -20)

    def _items(self):
        area, starts, out = self._area(), self.starts or [(None, None)], []
        for n, (box, body) in enumerate(starts):
            road = Ut(box.center(), self.dst.center(), area, self.dst.height()) if box is not None else Ut.free(self.dst, area, into=True)
            girth, much = share(road.length, self.dst.height())
            many, turn = len(starts), .31 * n                # a sok örvény ne egyszerre lüktessen
            out.append(SimpleNamespace(
                road=road, src=box if box is not None else self.dst, dst=self.dst, pix=body.pix if body is not None else self.born.pix,
                pix2=self.born.pix, shades=self.shades, seed=(self.seed + .137 * n) % 1, clock=self.t + turn, last=self.halt + turn, part=self.shown,
                done=0., keep=self.left is None, land=self.seen or not self.target, once=False, air=box is None, trip=road.trip(),
                girth=girth * (1. if many == 1 else .72), fade=1., count=round(SAND * much / many ** .55),
                left=self.left is not None and self.whole and box is not None, right=n == 0 and (self.seen or not self.target)))
        self.late = .97 * sum(item.trip for item in out) / len(out)
        for item in out:
            item.done = self._done()
        return out

    def step(self):
        page, dt = self.owner.page, min(.1, self.clock.restart() / 1000) * felulet.speed()
        if not page.isVisible() or page.window().isMinimized():
            self._gone() if self.ending else self.hide()
            return
        if self.ending:
            if not self._finish(dt):
                self._gone()
                return
        elif not self._follow(dt):
            self._fading(None)
            self.hide()
            self.waited += dt
            if self.there is not None and self.waited > 2:   # nem jelent meg, vagy elnavigáltak
                self._gone()
            return
        if len(self.past) > 900:
            del self.past[:300]
        if self.geometry() != page.rect():
            self.setGeometry(page.rect())
        items, area = self._items(), QRegion(self.dst.adjusted(-30, -30, 30, 30))
        for item in items:
            area += item.road.region(item.girth) + QRegion(item.src.adjusted(-60, -60, 60, 60))
        self.zone = area.boundingRect() & page.rect()
        if not self.zone.isEmpty() and not self.tube.draw(self.zone, self.devicePixelRatioF(), items):
            self._gone()                                     # a videokártya közben elment
            return
        if self.isHidden():
            self.show()
            self.raise_()
            for name in ("bin", "ftree", "drawer", "preview", "drive_picker"):   # ezek a homok fölött vannak
                top = getattr(page, name, None)
                if top is not None and top.isVisible():
                    top.raise_()
        self.update(area + self.dirty)
        self.dirty = area
        if self.there is not None and not self.ending:       # rövid volt, már kész: innen a végét játssza
            self.stop()

    def _follow(self, dt) -> bool:
        """Hol tart a művelet; False, ha most nincs mit mutatni."""
        found = self.found()
        starts = [(at, body, path) for at, body, path in ((self.place(path, body), body, path) for path, body in zip(self.sources, self.skins)) if at]
        if not found or self.born.pix is None or self.left is not None and not starts and not self.starts:
            return False
        self.dst, self.seen, _view = found
        if starts:                                           # áthelyezés végén a forrás egy pillanattal előbb eltűnhet
            self.starts, self.src, self.whole = [(at[0], body) for at, body, _path in starts], starts[0][0][0], starts[0][0][1]
            self.names, self.visible = [path for _at, _body, path in starts], {path: at[2] for at, _body, path in starts if at[1]}
            self._fading(starts[0][0][2] if self.left is not None else None)
        if not self.owner.page.ops.paused or self.there is not None:
            self.t += dt
            self.lit += dt
        if self.there is None:
            self.shown += (self.part - self.shown) * min(1., dt * 4)
        self.past.append((self.t, self.shown))
        self._mind()
        return True

    def _finish(self, dt) -> bool:
        """A művelet kész: a maradék homok is leszakad és célba ér; False, ha már minden a helyén van."""
        self.t += dt
        self.ended += dt
        base, since = self.tail
        self.shown = max(self.shown, base + (1 - base) * min(1., (self.t - since) / max(.01, self.halt - since)))
        self.past.append((self.t, self.shown))
        if self.left is None:
            self._stay(dt)
        if self.t > self.halt + self.CLEAR:
            self._let_go()
        return self._drift(dt) and self.t < self.halt + SPREAD * self.late + .2

    def _stay(self, dt):
        """Az új elem beszúródása a megmaradó forrásokat is odébb tolhatja a listában: a látvány velük úszik."""
        for n, (name, (box, body)) in enumerate(zip(self.names, self.starts)):
            found = self.place(name)
            if found is not None:
                old = self.spot.get(name, QPointF(box.center()))
                self.spot[name] = old + (QPointF(found[0].center()) - old) * min(1., dt * 7)
                now = QRect(found[0])
                now.moveCenter(self.spot[name].toPoint())
                self.starts[n] = now, body
        if self.starts:
            self.src = self.starts[0][0]

    def _fading(self, view):
        """Mint a Folyamban, de a nézet többi halvány eleméhez nem nyúl: közben az előző elem még befejeződhet."""
        if view is self.view:
            return
        for one, change in ((self.view, frozenset.difference), (view, frozenset.union)):
            if one is not None:
                one.leaving = change(one.leaving, {self.source})
                one.viewport().update()
        self.view = view

    def stop(self):
        if self.there is not None:                           # rövid művelet: innen játssza le az egészet
            self.rest = porszallas.SEEN - self.lit
        if self.there is None and self.part < .97 or not self._finale(SPREAD * self.late + .2):
            self._gone()                                     # megszakadt, vagy nem is látszott
            return
        if not self.whole:
            self.visible = {}
        self.halt, self.tail = self.t + max(.25, LEAST - self.t, self.rest), (self.shown, self.t)
        self.fog, self.view = self.view, None                # az elköltözött ikon ne villanjon vissza, amíg a lista el nem felejti

    def _gone(self):
        if self._closed:
            return
        self._fading(None)
        if self.fog is not None:
            self.fog.leaving = self.fog.leaving - {self.source}
            self.fog.viewport().update()
        self.tube.close()
        super()._gone()
        if self in self.owner.runs:
            self.owner.runs.remove(self)
        if getattr(self.owner, "stream", None) is self:      # magától zárult be: a Porhid ne nyúljon többé hozzá
            self.owner.stream = None

    def paintEvent(self, _event):
        if self.tube.picture is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(self.zone.topLeft(), self.tube.picture)
        p.end()


class Csomagolo(Orveny):
    """Be- és kicsomagolás: minden forrásból külön örvény indul, és a készülő elem előtt összefonódnak. A források a helyükön maradnak."""

    def __init__(self, owner, sources, target, there=None):
        super().__init__(owner, sources[0], target, False, sources, there)


class OrvenySzallo(porszallas.CsoSzallo):
    """Rövid művelet: egy ikon egyszer szakad szét, és az új helyén összeáll (src nélkül a semmiből). Ha közben elmegy a videokártya,
    a paint() a csőben viszi tovább."""
    PACE = .84                                               # ennyivel rövidebb, mint a csőben
    pix2 = None
    area = None

    @staticmethod
    def screen():
        return OrvenyKep(True)

    def item(self):
        area = self.area or QRect(self.dst.adjusted(-900, -500, 900, 500))
        road = Ut(self.src.center(), self.dst.center(), area, self.dst.height()) if self.src is not None else Ut.free(self.dst, area, into=True)
        trip, (girth, much) = road.trip(), share(road.length, self.dst.height())
        now = min(1., self.u / .94) * (WAIT + TEAR + SPREAD * trip)
        part, done = (now - WAIT) / TEAR, (now - WAIT - .99 * trip) / TEAR
        if self.u >= .94:
            done = 1.
        return SimpleNamespace(
            road=road, src=self.src if self.src is not None else self.dst, dst=self.dst, pix=self.pix, pix2=self.pix2 or self.pix, shades=self.shades,
            seed=self.seed, clock=now, last=WAIT + TEAR, part=max(0., min(1., part)), done=max(0., min(1., done)), keep=self.keep, land=self.land,
            once=True, air=self.src is None, trip=trip, girth=girth * self.thin, count=round(SAND * much * self.thin), fade=self.glow,
            left=self.src is not None and not self.keep and part < 1, right=self.land and done > 0)

    thin = 1.                                                # több ikonnál vékonyabb örvények mennek

    def zone(self):
        one = self.item()
        return super().zone().united(one.road.region(one.girth).boundingRect())


class OrvenyTorles(Szelfujas):
    """Végleges törlés: ugyanez a forgószél tépi szét az ikonokat, de nincs hová vinnie a homokot: szétoszlik a levegőben."""
    NOTE = 2.4                                               # a felszabadult hely felirata (mp)

    def __init__(self, window, kepek, seed=None, shades=(), area=None):
        self.shades, self.here = [QColor(c) for c in shades], area if area is not None else window.rect()
        super().__init__(window, kepek, seed)

    def _make(self, kepek, rnd):
        self.kepek, self.now, self.seed, self.whirls, region = kepek, 0., rnd.random(), [], QRegion()
        for k in kepek:
            road = Ut.free(k.rect, self.here)
            girth, much = share(1.3 * road.length, k.rect.height())
            self.whirls.append((k, road, girth, much))
            region += road.region(1.25 * girth) + QRegion(k.rect.adjusted(-60, -60, 180, 60))
        self.zone = region.boundingRect() & self.here & self.parentWidget().rect()
        self.setGeometry(self.zone.adjusted(-20, -60, 20, 20) & self.parentWidget().rect())
        end = (len(kepek) - 1) * STAGGER + WAIT + TEAR
        self.clean, self.length = end + .1, max(end + SPREAD * TRIP, end + .3 + self.NOTE)
        self.tube = OrvenyKep(True)

    def _advance(self, now):
        self.now, items = now, []
        for n, (k, road, girth, much) in enumerate(self.whirls):
            t = max(0., now - n * STAGGER)
            items.append(SimpleNamespace(
                road=road, src=k.rect, dst=k.rect, pix=k.pix, pix2=k.pix, shades=self.shades, seed=(self.seed + .137 * n) % 1, clock=t, last=WAIT + TEAR,
                part=max(0., (t - WAIT) / TEAR), done=0., keep=False, land=False, once=True, air=False, trip=TRIP * (.75 + .25 * min(1., girth)),
                girth=girth, fade=1., count=round(SAND * much / len(self.whirls) ** .6), left=t < WAIT + TEAR, right=False))
        self.tube.draw(self.zone, self.devicePixelRatioF(), items)
        return now > self.clean

    def stop(self):
        self.tube.close()
        super().stop()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(-self.pos())
        if self.tube.picture is not None:
            p.drawImage(self.zone.topLeft(), self.tube.picture)
        paint_notes(p, self, self.kepek)
        p.end()


def paint_notes(p, layer, kepek):
    """A felszabadult hely táblái a törlés végén; a panel szélén is kiférnek."""
    room = QRectF(layer.geometry())
    for kep in kepek:
        box = QRectF(kep.rect)
        box.moveCenter(QPointF(max(room.left() + 72., min(room.right() - 72., box.center().x())), box.center().y()))
        paint_note(p, kep, box, (layer.now - layer.length + layer.NOTE + .1) / layer.NOTE)


class OrvenyProba(porszallas.Proba):
    """Kipróbálás a Beállításokból; csomagoláskor három mintafájlból készül egy archívum."""
    KIND = OrvenySzallo

    def __init__(self, window, center, how, shades=(), tube=True):
        super().__init__(window, center, how, shades, self.KIND)
        self.stay = []                                       # amik a helyükön maradnak
        if how == "pack":
            one, side = self.items[0], self.items[0].dst.height()
            one.dst.translate(round(1.5 * side), 0)
            self.items = [self.KIND(Kep.from_icon(document_icon(kind), one.dst, window.devicePixelRatioF()).pix,
                                       one.dst.translated(round(-3.4 * side), round(1.15 * (n - 1) * side)), QRect(one.dst), random.Random(),
                                       n * STAGGER, keep=True, shades=shades) for n, kind in enumerate(("pdf", "mp4", "docx"))]
            for item in self.items:
                item.pix2, item.thin, item.area = one.pix, .72, window.rect()
            self.length = porszallas.LONG * self.KIND.PACE
            self.fit()
        self.stay = [item for item in self.items if item.keep]

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(-self.pos())
        for item in self.stay:
            p.drawPixmap(item.src, item.pix)
        p.end()
        super().paintEvent(event)


MASOLAS, CSOMAGOLAS, TORLES, PROBA, SZALLO = Orveny, Csomagolo, OrvenyTorles, OrvenyProba, OrvenySzallo


def reaches(here, there) -> bool:
    """Két panel közt, egy panelen belül, és ha a forrás nem látszik (akkor a semmiből gyűlik össze) is ez megy."""
    return there is not None
