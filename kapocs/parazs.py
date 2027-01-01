"""Parázs: a forrás izzó peremmel ég el, apró szikrái íven szállnak át, és az új helyen az izzásból hűl ki a fájl.

Az izzó perem a valódi haladást mutatja: a forrásból mindig annyi égett el, amennyi a műveletből kész, az új elem pedig annyival később
épül, amennyi idő alatt a szikrák átérnek (TRIP). Másoláskor és csomagoláskor az eredeti ép marad, csak a széle parázslik.

Másolás és áthelyezés (Parazs), be- és kicsomagolás (Csomagolo), rövid művelet (ParazsSzallo), törlés (ParazsTorles) és a Beállítások
kipróbálása (ParazsProba); mindegyik ugyanazt rajzolja (Jelenet). Az egész képet, az ikonokkal együtt, a videokártya adja (ParazsGep);
ahol nincs használható (usable), ott a Forgószél (forgoszel.py) megy helyette. Saját választható színe van, alapból izzó narancs."""
import array
import bisect
import functools
import math
import random
from collections import deque
from types import SimpleNamespace

from PyQt6.QtCore import QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QImage, QRegion, QVector2D, QVector3D, QVector4D

from . import homokcso, orveny, porszallas, villam
from .szelfujas import STAGGER
from .villam import ease

TRIP = 1.5                                     # átlagosan ennyi idő alatt ér át egy szikra (mp); ennyivel később épül az új elem
COOL = .9                                      # az új elem ennyi idő alatt hűl ki, miután az utolsó szikra is megjött
END = TRIP + COOL + .35                        # a művelet vége után ennyi ideig tart még a látvány
GIVE = TRIP + COOL                             # ekkor már a nézet rajzolja a kész ikont
CLEAR = .95                                    # ekkorra tűnik el minden az elégett fájl helyéről
IGNITE = .45                                   # ennyi idő alatt kap lángra
BRIEF = 3.2                                    # rövid műveletnél ennyi idő alatt ég el egy ikon
BURN = 2.9                                     # törlésnél ennyi idő alatt
DRIFT = .08                                    # a szivárvány színei ennyivel vándorolnak másodpercenként (1: a teljes sor)
SPARKS, RATE = 6000, 1500                      # ennyi szikra élhet egyszerre egy fájl körül, és ennyi születik másodpercenként
FLAKES = 48                                    # ennyi elégett papírpernye
PERIOD = 200 * math.pi                         # ennyi idő után kezdődik elölről a videokártya órája; a szikrák mozgása ebben egész számú
SIDE, FINE = 40, 96                            # az égés sorrendjének, illetve az ikon alakjának rácsa
AMBER = (1., .5, 0.)                           # az alap szín
COLOR_KEY = porszallas.EMBER_KEY               # a színe (porszallas.color_key)

NOISE = """#version 120
float h21(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
float h31(vec3 p) { p = fract(p * .1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
float vn(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3. - 2. * f);
    return mix(mix(h21(i), h21(i + vec2(1., 0.)), f.x), mix(h21(i + vec2(0., 1.)), h21(i + vec2(1.)), f.x), f.y);
}
float vn3(vec3 p) {
    vec3 i = floor(p), f = fract(p);
    f = f * f * (3. - 2. * f);
    return mix(mix(mix(h31(i), h31(i + vec3(1., 0., 0.)), f.x), mix(h31(i + vec3(0., 1., 0.)), h31(i + vec3(1., 1., 0.)), f.x), f.y),
               mix(mix(h31(i + vec3(0., 0., 1.)), h31(i + vec3(1., 0., 1.)), f.x), mix(h31(i + vec3(0., 1., 1.)), h31(i + vec3(1.)), f.x), f.y), f.z);
}
float fbm(vec2 p) { float a = .5, s = 0.; for (int i = 0; i < 5; i++) { s += a * vn(p); p = mat2(1.6, 1.2, -1.2, 1.6) * p + 17.3; a *= .5; } return s; }
float fbm3(vec3 p) { float a = .5, s = 0.; for (int i = 0; i < 4; i++) { s += a * vn3(p); p = p * 2.03 + 11.7; a *= .5; } return s * 1.03; }
"""
# Az izzás: a hőmérséklettel a mély színből a világoson át a fehéresig. A tones a választott színek száma; több szín a helye szerint megy át egymásba.
HEAT = """uniform vec3 tints[8];
uniform float tones, drift, tall0;
vec3 hot(float t, vec3 c) {
    c = clamp(c, 0., 1.);                                    // a kevert szín kerekítés miatt épp 1 fölé is mehet
    return (.30 + 1.2 * pow(c, vec3(1.6))) * pow(vec3(max(t, .0001)), 1. + 3. * pow(1. - c, vec3(1.58)));
}
vec3 tint(vec2 place) {                                      // place: a főablakban, tall0: egy ikon magassága
    if (tones < 1.5) return tints[0];
    float at = fract(place.x / (6. * tall0) + place.y / (3.5 * tall0) - drift) * tones;
    vec3 c = vec3(0.);
    for (int i = 0; i < 8; i++) {
        float far = abs(at - float(i));
        far = min(far, tones - far);
        if (float(i) < tones - .5) c += tints[i] * (1. - smoothstep(.2, .8, far));
    }
    return c;
}
"""
FULL = """#version 120
attribute vec4 a;
varying vec2 uv;
void main() { uv = a.xy; gl_Position = vec4(a.xy * 2. - 1., 0., 1.); }
"""
ICON = """#version 120
attribute vec4 a;
uniform vec4 box;                                            // az ikon helye a képen (képpont)
uniform vec2 screen;
varying vec2 uv;
void main() { uv = a.xy; gl_Position = vec4((box.xy + a.xy * box.zw) / screen * 2. - 1., 0., 1.); }
"""
# mode 0: elég; 1: az izzásból épül; 2: ép marad, csak a széle parázslik. Minden hossz a 160 képpontos ikon arányaival értendő.
COMMON = """varying vec2 uv;
uniform sampler2D pic, order, shape;
uniform vec4 box;
uniform vec2 origin;                                         // a kép sarka a főablakban
uniform float mode, level, heat, now, flip, tall, unit, dpr, veil;
float when(vec2 p) { return texture2D(order, vec2(flip > .5 ? 1. - uv.x : uv.x, uv.y)).r + .075 * (fbm(p / 4. + 9.) - .5); }
"""
BODY = NOISE + COMMON + """
void main() {
    vec4 c = texture2D(pic, uv);
    vec2 p = uv * box.zw / (unit * dpr);
    float a = c.a, grain = fbm(p / 2.6), patch = fbm(p / 7.);
    vec3 rgb = c.rgb;
    if (a < .004) discard;
    if (mode < .5) {
        float d = (when(p) - level) * 1.28 * tall + (grain - .5) * 5.;
        float brown = smoothstep(34., 5., d + (patch - .5) * 26.), black = smoothstep(10., 1.5, d);
        if (brown > 0.) {
            rgb = pow(rgb, vec3(2.2));
            rgb = mix(rgb, rgb * vec3(.34, .19, .10) + vec3(.012, .005, .002), brown);
            rgb = pow(mix(rgb, vec3(.006, .005, .005), black), vec3(1. / 2.2));
        }
        if (d < 0.) {                                        // a perem mögött széteső hamu
            rgb = vec3(.21, .20, .205);
            a *= .8 * smoothstep(-13. - 10. * patch, -1., d) * step(.47 - .012 * d, grain);
        }
    } else if (mode < 1.5) {
        float d = (level - when(p)) * 1.28 * tall + (grain - .5) * 4., cool = exp(-max(d, 0.) / 30.) * heat;
        a *= smoothstep(-.6, .6, d);
        if (cool > .002) rgb = pow(mix(pow(rgb, vec3(2.2)), vec3(.02, .008, .004), clamp(cool * 1.5, 0., .93)), vec3(1. / 2.2));
    } else if (heat > .002) {
        float s = texture2D(shape, uv).r * tall;
        rgb = pow(rgb, vec3(2.2));
        rgb = mix(rgb, rgb * vec3(.40, .24, .14), smoothstep(-22. - 16. * patch, 0., s) * heat * .8);
        rgb = pow(mix(rgb, vec3(.01), smoothstep(-5. - 5. * grain, 0., s) * heat * .9), vec3(1. / 2.2));
    }
    a *= veil;
    gl_FragColor = vec4(rgb * a, a);
}
"""
LIGHT = NOISE + HEAT + COMMON + """
void main() {                                                // rgb: az izzás fénye; alfa: ennyi lángot táplál
    float a = texture2D(pic, uv).a, feed = 0.;
    vec2 p = uv * box.zw / (unit * dpr);
    if (a < .004 || heat < .002) discard;
    vec3 e = vec3(0.), c = tint(origin + (box.xy + uv * box.zw) / dpr);
    float live = .45 + 2.09 * pow(fbm3(vec3(p / 17., now * 1.7)), 1.5), fine = .55 + .9 * vn3(vec3(p / 4.2, now * 5.));
    float grain = fbm(p / 2.6);
    if (mode < .5) {
        float d = (when(p) - level) * 1.28 * tall + (grain - .5) * 5.;
        float line = exp(-pow((d - .8) / 2.3, 2.)), wide = exp(-pow(max(d, 0.) / 9., 2.)) * step(0., d);
        float speck = step(.60, vn3(vec3(p / 2.3, now * 1.3))) * step(d, 0.) * smoothstep(-30., -1., d) * step(.44, grain);
        e = hot(live, c) * line * fine * 3. + hot(.62 * live, c) * wide * .55 + hot(.85 * live, c) * speck * 1.5;
        feed = exp(-pow(d / 7., 2.));
    } else if (mode < 1.5) {
        float d = (level - when(p)) * 1.28 * tall + (grain - .5) * 4., h = exp(-max(d, 0.) / 30.);
        float vein = .55 + .9 * pow(max(0., 1. - abs(2. * fbm(p / 9. + 3.7) - 1.)), 3.);
        e = hot(1.18 * h * (.75 + .35 * live), c) * vein * 1.05 + hot(.92, c) * exp(-pow(d / 2.4, 2.)) * 1.7 * live * fine;
        e *= smoothstep(-.6, .6, d);
        feed = .62 * exp(-pow((d - 3.) / 6., 2.));
    } else {
        float s = texture2D(shape, uv).r * tall, run = pow(fbm3(vec3(p / 30., now * .9)), 2.) * 4.2;
        e = hot(1.02 * live, c) * exp(-pow((s + 1.8) / 2.1, 2.)) * fine * 3. + hot(.55, c) * smoothstep(-13., 0., s) * .5;
        e *= min(run, 1.4);
        feed = .8 * exp(-pow((s + 3.) / 5., 2.)) * clamp(run - .35, 0., 1.);
    }
    gl_FragColor = vec4(e, feed) * a * heat;
}
"""
# A láng és a füst képe képkockánként továbbúszik fölfelé, örvényelve; a hőt az izzó perem adja hozzá. r: láng, g: füst
FIRE = NOISE + """varying vec2 uv;
uniform sampler2D before, light;
uniform vec4 zone, was;                                      // ennek és az előző képnek a helye a főablakban
uniform float now, dt, unit, burn, wind;
float curl(vec2 z) { return vn3(vec3(z / 40., now * 1.1)) * 40. + vn3(vec3(z / 17. + 31., now * 2.3)) * 11.; }
vec4 old(vec2 p) {
    vec2 q = (p - was.xy) / was.zw, in_ = step(vec2(0.), q) * step(q, vec2(1.));
    return texture2D(before, q) * in_.x * in_.y;
}
void main() {
    vec2 p = zone.xy + uv * zone.zw, z = p / unit + vec2(0., now * 95.);
    float mid = curl(z);
    vec2 turn = vec2(curl(z + vec2(0., 2.)) - mid, mid - curl(z + vec2(2., 0.))) * .5;
    float fire = old(p - (turn * 125. + vec2(wind, -185.)) * unit * dt).r, smoke = old(p - (turn * 80. + vec2(wind * 1.4, -95.)) * unit * dt).g;
    float heat = clamp(texture2D(light, uv).a, 0., 1.), tongue = smoothstep(.36, .62, fbm3(vec3(p / unit / 24., now * 2.2)));
    fire = max(fire - dt * (burn * (.65 + .8 * vn(z / 9.)) + 1.1 * fire), heat * tongue * 1.12);
    smoke = smoke * (1. - dt * .75) - dt * .02 + dt * heat * 1.5;
    gl_FragColor = vec4(fire, max(0., smoke), 0., 1.);
}
"""
FLAME = NOISE + HEAT + """varying vec2 uv;
uniform sampler2D fire;
uniform vec4 zone;
void main() {
    float t = texture2D(fire, uv).r;
    gl_FragColor = vec4(hot(pow(clamp(t * 1.25, 0., 1.3), .85), tint(zone.xy + uv * zone.zw)) * smoothstep(.04, .5, t) * 1.15, 0.);
}
"""
SMOKE = """#version 120
varying vec2 uv;
uniform sampler2D fire;
uniform vec2 rim;
void main() {
    vec2 edge = smoothstep(vec2(0.), rim, uv) * smoothstep(vec2(0.), rim, 1. - uv);
    float a = (1. - exp(-texture2D(fire, uv).g * .6)) * edge.x * edge.y;
    gl_FragColor = vec4(vec3(.26, .25, .255) * a, a);
}
"""
# A szikrák a születésük óta eltelt időből tudják, hol járnak: a processzornak csak az újakat kell megadnia.
SPARK = ("""#version 120
attribute vec4 a; attribute vec4 b; attribute vec4 c; attribute vec4 d;      // az ív négy pontja | születés, élet, méret, hő | fajta, szín, két véletlen
uniform vec2 screen, origin, home, goal;
uniform float dpr, now, unit, period;
uniform vec3 tints[8];
varying vec3 color;
varying vec4 shape;
vec2 spot(float age) {
    float u = clamp(age / c.y, 0., 1.), t = c.x + age;
    bool stray = d.x > .5;                                   // felszálló, kihunyó szikra; a többi átér a másik fájlhoz
    float w = stray ? u : u * .55 + .45 * u * u * (3. - 2. * u), k = 1. - w;
    vec2 far = stray ? home : goal;
    vec2 p = (home + a.xy) * k * k * k + 3. * (home + a.zw) * k * k * w + 3. * (far + b.xy) * k * w * w + (far + b.zw) * w * w * w;
    vec2 sway = vec2(sin(2.1 * t + d.z) * 16. + sin(5.3 * t + d.w) * 7. + sin(11. * t + d.z * 3.) * 2.5,
                     cos(2.5 * t + d.w) * 15. + sin(6.1 * t + d.z * 2.) * 6. + cos(12. * t + d.w * 3.) * 2.5);
    return p + sway * unit * (stray ? u : sin(3.1416 * u));
}
void main() {
    float age = now - c.x;
    if (age < -.5 * period) age += period;
    float u = age / max(c.y, .001);
    if (u < 0. || u >= 1. || c.z <= 0.) { gl_Position = vec4(9.); gl_PointSize = 1.; color = vec3(0.); shape = vec4(1.); return; }
    vec2 p = spot(age), way = p - spot(age - .014);
    float lit = .65 + .5 * sin(now * 31. + d.z * 9.) * sin(now * 17. + d.w * 5.), far = length(way) * dpr;
    float heat = c.w * (d.x > .5 ? 1.05 - .75 * u : 1.05 - .42 * sin(3.1416 * u));
    float power = 2.6 * lit * min(1., u * 14.) * (d.x > .5 ? clamp((1. - u) * 3., 0., 1.) : clamp((1. - u) * 16., 0., 1.));
    vec3 tone = tints[int(d.y)];
    color = (.30 + 1.2 * pow(tone, vec3(1.6))) * pow(vec3(max(heat, .0001)), 1. + 3. * pow(1. - tone, vec3(1.58))) * power;
    float r = max(.52, c.z * dpr), size = min(60., far + 5. * r);
    shape = vec4(far > .01 ? way * dpr / far : vec2(1., 0.), min(far, 50.) * .5 / r, size / r);
    gl_PointSize = size;
    gl_Position = vec4(((p - .5 * way) - origin) * dpr / screen * 2. - 1., 0., 1.);
}
""", """#version 120
varying vec3 color;
varying vec4 shape;
void main() {
    vec2 q = (gl_PointCoord - .5) * vec2(1., -1.) * shape.w;
    float d = length(vec2(max(abs(dot(q, shape.xy)) - shape.z, 0.), dot(q, vec2(-shape.y, shape.x))));
    gl_FragColor = vec4(color * exp(-d * d * 1.6), 0.);
}
""")
FLAKE = ("""#version 120
attribute vec4 a; attribute vec4 b; attribute vec4 c;       // hely, sebesség | méret, szög, forgás, lapultság | születés, élet, véletlen
uniform vec2 screen, origin, home;
uniform float dpr, now, unit, period;
varying vec4 look, turn;
void main() {
    float age = now - c.x;
    if (age < -.5 * period) age += period;
    float u = age / max(c.y, .001), s = c.z;
    if (u < 0. || u >= 1. || b.x <= 0.) { gl_Position = vec4(9.); gl_PointSize = 1.; look = turn = vec4(0.); return; }
    vec2 p = home + a.xy + (a.zw * age + vec2(15. * age * age + 13. * (sin(3. * age + s * 40.) - sin(s * 40.)),
                                             -10. * age * age + 9. * (cos(4. * age + s * 70.) - cos(s * 70.)))) * unit;
    float way = b.y + b.z * age;
    look = vec4(clamp(1. - u * 1.3, 0., 1.), clamp((1. - u) * 3., 0., 1.) * min(1., u * 10.), s, b.w * (.35 + .65 * abs(cos(now * 5. + s * 9.))));
    turn = vec4(cos(way), sin(way), 0., 0.);
    gl_PointSize = max(2., 2.1 * b.x * dpr);
    gl_Position = vec4((p - origin) * dpr / screen * 2. - 1., 0., 1.);
}
""", NOISE + HEAT + """varying vec4 look, turn;
uniform float glow;
void main() {
    vec2 q = (gl_PointCoord - .5) * vec2(2.1, -2.1);
    q = vec2(turn.x * q.x + turn.y * q.y, turn.x * q.y - turn.y * q.x) / vec2(1., max(.12, look.w));
    float r = length(q) + .75 * (vn(q * 2.3 + look.z * 90.) - .5), a = smoothstep(.72, .60, r) * look.y;
    gl_FragColor = glow < .5 ? vec4(vec3(.17, .165, .165) * a, a) : vec4(hot(look.x, tints[0]) * (.25 + .75 * smoothstep(.2, .7, r)) * a * 1.1, 0.);
}
""")
DOWN = """#version 120
varying vec2 uv;
uniform sampler2D from;
uniform vec2 px;
void main() {
    gl_FragColor = vec4((texture2D(from, uv).rgb * 4. + texture2D(from, uv + px).rgb + texture2D(from, uv - px).rgb
                         + texture2D(from, uv + px * vec2(-1., 1.)).rgb + texture2D(from, uv + px * vec2(1., -1.)).rgb) / 8., 1.);
}
"""
UP = """#version 120
varying vec2 uv;
uniform sampler2D from, near;
uniform vec2 px;
void main() {
    vec3 s = texture2D(from, uv).rgb * 4.;
    s += (texture2D(from, uv + vec2(1.5, 0.) * px).rgb + texture2D(from, uv - vec2(1.5, 0.) * px).rgb
          + texture2D(from, uv + vec2(0., 1.5) * px).rgb + texture2D(from, uv - vec2(0., 1.5) * px).rgb) * 2.;
    s += texture2D(from, uv + px * 1.2).rgb + texture2D(from, uv - px * 1.2).rgb
         + texture2D(from, uv + px * vec2(-1.2, 1.2)).rgb + texture2D(from, uv + px * vec2(1.2, -1.2)).rgb;
    gl_FragColor = vec4(texture2D(near, uv).rgb + s / 16. * .82, 1.);
}
"""
# A fény sötét háttéren hozzáadódik, világoson a saját színével takar: így fehér ablakon is látszik.
LAST = NOISE + """varying vec2 uv;
uniform sampler2D light, bloom;
uniform vec2 rim;
void main() {
    vec2 edge = smoothstep(vec2(0.), rim, uv) * smoothstep(vec2(0.), rim, 1. - uv);
    vec3 c = max(vec3(0.), texture2D(light, uv).rgb + texture2D(bloom, uv).rgb * .22 - .006) * edge.x * edge.y;
    float over = max(c.r, max(c.g, c.b));
    c += vec3(.25, .22, .3) * max(0., over - 2.5);           // a nagyon fényes rész kifehéredik
    c = (pow(.02 + .98 * (1. - exp(-c)), vec3(1. / 2.2)) - .169) / .831;
    c = clamp(c + (h21(gl_FragCoord.xy) - .5) / 255. * step(.002, over), 0., 1.);
    gl_FragColor = vec4(c, max(c.r, max(c.g, c.b)));
}
"""


# ---------------------------------------------------------------- az ikon égése
_LATTICE = [random.Random(11 * i + 5).random() for i in range(4096)]


def _smooth_noise(x, y, seed):
    i, j = math.floor(x), math.floor(y)
    p, q = x - i, y - j
    p, q = p * p * (3 - 2 * p), q * q * (3 - 2 * q)

    def at(m, n):
        return _LATTICE[(m * 57 + n * 1301 + seed * 389) & 4095]
    top, low = at(i, j) + (at(i + 1, j) - at(i, j)) * p, at(i, j + 1) + (at(i + 1, j + 1) - at(i, j + 1)) * p
    return top + (low - top) * q


@functools.lru_cache(16)
def order(build, seed) -> array.array:
    """Mikor ér az ikon egyes pontjaihoz a perem (0..1), SIDE × SIDE rácson: égéskor alulról és a cél felől indul, épüléskor alulról."""
    dx, dy = (.10, -1.) if build else (-.42, -.9)
    out = array.array("f")
    for row in range(SIDE):
        for column in range(SIDE):
            x, y = (column + .5) / SIDE, (row + .5) / SIDE
            big = (_smooth_noise(4.7 * x, 4.7 * y, seed) * 4 + _smooth_noise(9.4 * x, 9.4 * y, seed + 1) * 2 + _smooth_noise(18.8 * x, 18.8 * y, seed + 2)) / 7
            small = _smooth_noise(14.5 * x, 14.5 * y, seed + 3)
            way = ((x - .5) * dx + (y - .5) * dy) / (abs(dx) + abs(dy)) + .5
            out.append(max(0., min(1., way * .74 + (.70 * big + .30 * small - .5) * .62 + .13)))
    return out


def _alpha(pix, side):
    """Az égés alakmaszkja side × side rácson (0..255)."""
    image = pix.toImage().scaled(side, side, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    image = image.convertToFormat(QImage.Format.Format_Alpha8)
    raw, wide = image.constBits().asstring(image.sizeInBytes()), image.bytesPerLine()
    from .common import icon_style
    if icon_style() not in ("pastel", "crystal"):
        return [raw[wide * row + column] for row in range(side) for column in range(side)]
    # Az üveg belseje áttetsző, a halvány külső árnyék nem része az ikonnak.
    # A két perem között csak a ténylegesen fedett képpontok parázslanak.
    mask = []
    for row in range(side):
        line = raw[wide * row:wide * row + side]
        edges = [i for i, a in enumerate(line) if a >= 64]
        if edges:
            left, right = edges[0], edges[-1]
            mask.extend(255 if a and left <= i <= right else 0 for i, a in enumerate(line))
        else:
            mask.extend([0] * side)
    return mask


def depth(alpha, side) -> array.array:
    """Milyen mélyen van egy pont az ikon szélétől befelé, az ikon magasságához képest (negatív; kívül 0)."""
    wide = side + 2                                          # körben egy üres keret
    far = [0.] * (wide * wide)
    for row in range(side):
        at = wide * (row + 1) + 1
        far[at:at + side] = [1e6 if a > 127 else 0. for a in alpha[side * row:side * (row + 1)]]
    slant = math.sqrt(2)
    for spots, one in ((range(wide + 1, wide * wide - wide - 1), -1), (range(wide * wide - wide - 2, wide, -1), 1)):
        up, left, right = one * wide, one * (wide + 1), one * (wide - 1)
        for i in spots:
            if far[i]:
                far[i] = min(far[i], far[i + one] + 1, far[i + up] + 1, far[i + left] + slant, far[i + right] + slant)
    return array.array("f", [-max(0., far[wide * (row + 1) + 1 + column] - .5) / side for row in range(side) for column in range(side)])


class Alak:
    """Egy ikon alakja: hol jár rajta a perem, és honnan pattannak a szikrák. flip: a cél balra van, ezért onnan ég."""

    def __init__(self, pix, build, seed, flip, rim):
        self.key, self.flip = (build, seed), flip
        self.order = order(build, seed)
        alpha, cells = _alpha(pix, SIDE), []
        for i, when in enumerate(self.order):
            row, column = divmod(i, SIDE)
            column = SIDE - 1 - column if flip else column
            if alpha[SIDE * row + column] > 127:
                cells.append((when, (column + .5) / SIDE, (row + .5) / SIDE))
        self.cells = sorted(cells) or [(.5, .5, .5)]         # üres ikonnál a közepe
        self.depth, self.rim = None, []
        if rim:
            self.depth = depth(_alpha(pix, FINE), FINE)
            self.rim = [((i % FINE + .5) / FINE, (i // FINE + .5) / FINE) for i, d in enumerate(self.depth) if -1.6 / FINE < d < 0]

    def level(self, part) -> float:
        """Eddig ért a perem, ha az ikon part része (0..1) égett el vagy épült fel."""
        at = max(0., min(1., part)) * (len(self.cells) - 1)
        i = min(len(self.cells) - 2, int(at))
        low, high = self.cells[max(0, i)][0], self.cells[i + 1][0]
        return low + (high - low) * (at - i) - .05 + .10 * part

    def front(self, rnd, part):
        """A perem egy véletlen pontja, az ikon arányában."""
        at = bisect.bisect_left(self.cells, (self.level(part) + rnd.gauss(0, .012),)) + rnd.randint(-12, 12)
        _when, x, y = self.cells[max(0, min(len(self.cells) - 1, at))]
        return x + rnd.uniform(-.5, .5) / SIDE, y + rnd.uniform(-.5, .5) / SIDE

    def edge(self, rnd):
        """Az ikon szélének egy véletlen pontja."""
        return rnd.choice(self.rim) if self.rim else (rnd.random(), rnd.random())


_SHAPES = {}


def shape_of(pix, build, seed, flip, rim) -> Alak:
    key = pix.cacheKey(), build, seed, flip, rim
    if key not in _SHAPES:
        if len(_SHAPES) > 60:
            _SHAPES.clear()
        _SHAPES[key] = Alak(pix, build, seed, flip, rim)
    return _SHAPES[key]


# ---------------------------------------------------------------- a videokártya
class ParazsGep(homokcso.Cso):
    """image(zone, items): a zone (főablakbeli hely) képe. Egy elem (Jelenet.step): icons (az ikonok és az égésük), sparks, flakes (a szikrák
    és a pernyék táblája), home, goal (ezekhez képest értendő a helyük), unit, tall, now, dt, burn, wind, tints."""

    def _load(self):
        self._compile((("body", (ICON, BODY)), ("light", (ICON, LIGHT)), ("fire", (FULL, FIRE)), ("flame", (FULL, FLAME)), ("smoke", (FULL, SMOKE)),
                       ("spark", SPARK), ("flake", FLAKE), ("down", (FULL, DOWN)), ("up", (FULL, UP)), ("last", (FULL, LAST))))
        self._buffer("square", array.array("f", (0, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0)), 4)
        self.tables, self.light, self.chain, self.fires, self.was = {}, None, [], [None, None], None
        self._sheet(QSize(8, 8))                             # ha a kártya nem tud ilyen képre rajzolni, itt derüljön ki

    def _sheet(self, size):
        """Egy kép a videokártyán, amelyen a fény a fehérnél erősebb is lehet."""
        from PyQt6.QtOpenGL import QOpenGLFramebufferObject
        sheet = QOpenGLFramebufferObject(size, QOpenGLFramebufferObject.Attachment.NoAttachment, 0x0DE1, 0x881A)
        if not sheet.isValid():
            raise RuntimeError("nem fér el a kép")
        gl = self.gl
        gl.glBindTexture(0x0DE1, sheet.texture())
        for name, value in ((0x2801, 0x2601), (0x2800, 0x2601), (0x2802, 0x812F), (0x2803, 0x812F)):
            gl.glTexParameteri(0x0DE1, name, value)
        return sheet

    def _table(self, key, values, side):
        """Egy négyzetes számtábla a videokártyán."""
        from PyQt6.QtOpenGL import QOpenGLTexture
        from PyQt6.sip import voidptr
        if key not in self.tables:
            texture = QOpenGLTexture(QOpenGLTexture.Target.Target2D)
            texture.setFormat(QOpenGLTexture.TextureFormat.R32F)
            texture.setSize(side, side)
            texture.setMipLevels(1)
            texture.allocateStorage(QOpenGLTexture.PixelFormat.Red, QOpenGLTexture.PixelType.Float32)
            raw = values.tobytes()
            texture.setData(QOpenGLTexture.PixelFormat.Red, QOpenGLTexture.PixelType.Float32, voidptr(raw))
            texture.setMinMagFilters(QOpenGLTexture.Filter.Linear, QOpenGLTexture.Filter.Linear)
            texture.setWrapMode(QOpenGLTexture.WrapMode.ClampToEdge)
            self.tables[key] = texture
            self.textures.append(texture)
        return self.tables[key]

    def _start(self, name, into, values, tints=None):
        """A name program indul az into képre; values: a paraméterei, a képek (szám, hogy melyik: a textúra azonosítója) is."""
        gl, program, unit = self.gl, self.programs[name], 0
        if into is not None:
            into.bind()
            gl.glViewport(0, 0, into.width(), into.height())
        program.bind()
        for key, value in values.items():
            if isinstance(value, int):
                gl.glActiveTexture(0x84C0 + unit)
                gl.glBindTexture(0x0DE1, value)
                self._set(program, key, unit)
                unit += 1
            else:
                self._set(program, key, value)
        gl.glActiveTexture(0x84C0)
        if tints:
            self._many(program, "tints", [QVector3D(*tints[n % len(tints)]) for n in range(8)])
        return program

    def _whole(self, name, into, values, tints=None):
        self._draw(self._start(name, into, values, tints), "square")

    def _points(self, name, data, width, values, tints):
        """Egy tábla minden sora egy pont."""
        program = self._start(name, None, values, tints)
        self._buffer(name, data, width)
        held, _width, count = self.buffers[name]
        held.bind()
        places = [program.attributeLocation(key) for key in "abcd"[:width // 4]]
        for n, at in enumerate(places):
            program.enableAttributeArray(at)
            program.setAttributeBuffer(at, 0x1406, 16 * n, 4, 4 * width)
        self.gl.glDrawArrays(0, 0, count)
        for at in places:
            program.disableAttributeArray(at)
        held.release()

    def _sizes(self, zone):
        """A képek a zone méretéhez."""
        from PyQt6.QtOpenGL import QOpenGLFramebufferObject
        size = QSize(max(8, round(zone.width() * self.dpr)), max(8, round(zone.height() * self.dpr)))
        if self.frame is None or self.light is None or size != self.size:
            self.frame, self.light, self.size, self.chain = QOpenGLFramebufferObject(size), self._sheet(size), size, []
            if not self.frame.isValid():
                raise RuntimeError("nem fér el a kép")
            w, h = size.width(), size.height()
            for _ in range(5):
                w, h = max(2, w // 2), max(2, h // 2)
                self.chain.append((self._sheet(QSize(w, h)), self._sheet(QSize(w, h))))

    def _hearth(self, zone):
        """A láng két képe; a régi megmarad, amíg a következő abból készül."""
        half = QSize(max(4, self.size.width() // 2), max(4, self.size.height() // 2))
        if self.fires[1] is None or self.fires[1].size() != half:
            self.fires[1] = self._sheet(half)
        if self.fires[0] is None:
            self.fires[0], self.was = self._sheet(half), zone
            self.fires[0].bind()
            self.gl.glClear(0x4000)

    def _tidy(self, items):
        """Ami kép és tábla már nem kell, azt elengedi."""
        icons = [icon for item in items for icon in item.icons]
        for held, wanted in ((self.pictures, {icon.pix.cacheKey() for icon in icons}),
                             (self.tables, {key for icon in icons for key in (icon.shape.key, icon.pix.cacheKey())})):
            for key in [one for one in held if one not in wanted]:
                texture = held.pop(key)
                self.textures.remove(texture)
                texture.destroy()

    def _bloom(self):
        """A fény elmosva, egyre nagyobb körben: a ragyogás. → a kész kép"""
        last = self.light
        for down, _up in self.chain:
            self._whole("down", down, {"from": last.texture(), "px": QVector2D(1 / last.width(), 1 / last.height())})
            last = down
        for down, up in reversed(self.chain[:-1]):
            self._whole("up", up, {"from": last.texture(), "near": down.texture(), "px": QVector2D(1 / last.width(), 1 / last.height())})
            last = up
        return last

    def image(self, zone, items):
        if self.context is None or not self.context.makeCurrent(self.surface):
            raise RuntimeError("az OpenGL már nem használható")
        gl, dpr = self.gl, float(self.dpr)
        try:
            for one in (0x0B71, 0x0BE2):                     # mélység, keverés
                gl.glDisable(one)
            for one in (0x8642, 0x8861):                     # a szemek mérete és kerek alakja
                gl.glEnable(one)
            gl.glClearColor(0, 0, 0, 0)
            self._sizes(zone)
            self._hearth(zone)
            self._tidy(items)
            head = items[0]
            screen, origin = QVector2D(self.size.width(), self.size.height()), QVector2D(zone.x(), zone.y())
            place, was = (QVector4D(z.x(), z.y(), z.width(), z.height()) for z in (zone, self.was))
            tone = {"tones": float(len(head.tints)), "drift": head.now * DRIFT % 1, "tall0": float(head.tall)}
            looks = []
            for item in items:
                for icon in item.icons:
                    box = QVector4D((icon.box.x() - zone.x()) * dpr, (icon.box.y() - zone.y()) * dpr, icon.box.width() * dpr, icon.box.height() * dpr)
                    shape = icon.shape
                    look = {"pic": self._picture(icon.pix).textureId(), "order": self._table(shape.key, shape.order, SIDE).textureId(),
                            "box": box, "screen": screen, "origin": origin, "mode": float(icon.mode), "level": float(icon.level), "heat": float(icon.heat),
                            "now": item.now, "flip": float(shape.flip), "tall": icon.box.height() / item.unit, "unit": float(item.unit), "dpr": dpr,
                            "veil": float(icon.veil)}
                    look["shape"] = look["order"] if shape.depth is None else self._table(icon.pix.cacheKey(), shape.depth, FINE).textureId()
                    looks.append((look, item.tints))
            # a fény: az izzó perem, a láng, a szikrák
            self.light.bind()
            gl.glClear(0x4000)
            gl.glEnable(0x0BE2)
            gl.glBlendFunc(1, 1)
            for look, tints in looks:
                if look["heat"] > .002 and look["veil"] > 0:
                    self._whole("light", self.light, {**look, **tone}, tints)
            gl.glDisable(0x0BE2)
            if head.dt > 0:
                self._whole("fire", self.fires[1], {"before": self.fires[0].texture(), "light": self.light.texture(), "zone": place, "was": was,
                                                    "now": head.now, "dt": float(head.dt), "unit": float(head.unit), "burn": float(head.burn),
                                                    "wind": float(head.wind)})
                self.fires.reverse()
                self.was = QRect(zone)
                was = place
            gl.glEnable(0x0BE2)
            fire = {"fire": self.fires[0].texture(), "zone": place}
            if was == place:                                 # szünetben elmozdult kép: a régi láng már nincs a helyén
                self._whole("flame", self.light, {**fire, **tone}, head.tints)
            self.light.bind()
            gl.glViewport(0, 0, self.size.width(), self.size.height())
            for item in items:
                spots = {"screen": screen, "origin": origin, "home": item.home, "dpr": dpr, "now": item.now, "unit": float(item.unit), "period": PERIOD}
                self._points("spark", item.sparks, 16, {**spots, "goal": item.goal}, item.tints)
                if item.flakes is not None:
                    self._points("flake", item.flakes, 12, {**spots, **tone, "glow": 1.}, item.tints)
            gl.glDisable(0x0BE2)
            bloom = self._bloom()
            # az ikonok, fölöttük a füst és a pernye, legfelül a fény
            rim = QVector2D(*(min(.2, 48 * dpr / side) for side in (self.size.width(), self.size.height())))
            self.frame.bind()
            gl.glClear(0x4000)
            gl.glEnable(0x0BE2)
            gl.glBlendFunc(1, 0x0303)
            for look, _tints in looks:
                if look["veil"] > 0:
                    self._whole("body", self.frame, look)
            if was == place:
                self._whole("smoke", self.frame, {"fire": self.fires[0].texture(), "rim": rim})
            for item in items:
                if item.flakes is not None:
                    self._points("flake", item.flakes, 12, {"screen": screen, "origin": origin, "home": item.home, "dpr": dpr, "now": item.now,
                                                            "unit": float(item.unit), "period": PERIOD, "glow": 0.}, item.tints)
            self._whole("last", self.frame, {"light": self.light.texture(), "bloom": bloom.texture(), "rim": rim})
            image = self.frame.toImage(False)
            self.frame.release()
        finally:
            self.context.doneCurrent()
        image.setDevicePixelRatio(self.dpr)
        return image

    def close(self):
        super().close()
        self.tables, self.light, self.chain, self.fires = {}, None, [], [None, None]


class ParazsKep(porszallas.CsoKep):
    def make(self, dpr):
        return ParazsGep(dpr)

    def draw(self, zone, dpr, items) -> bool:
        """A Reteg a szálló ikonokat adja át (ParazsSzallo). Ha közben elmegy a videokártya, onnantól a Forgószél megy helyette."""
        was = self.on
        if was and not super().draw(zone, dpr, [one.item() if isinstance(one, ParazsSzallo) else one for one in items]):
            _USABLE[:] = [False]
        return self.on


_USABLE = []


def usable() -> bool:
    """Van-e videokártya, amely ezt ki tudja rajzolni. Csak egyszer nézi meg."""
    return porszallas.works(_USABLE, ParazsGep)


# ---------------------------------------------------------------- egy fájl útja
class Ut:
    """Ekkora helyen járnak a szikrák és a láng a két ikon körül."""

    def __init__(self, src, dst, u):
        self.zone = QRectF(src if src is not None else dst).united(QRectF(dst if dst is not None else src))
        far = 0. if src is None or dst is None else math.hypot(dst.center().x() - src.center().x(), dst.center().y() - src.center().y())
        self.length, self.u = max(1., far), u
        self.zone.adjust(-1.5 * u - 20, -2.1 * u - 20, 1.5 * u + 20, 1.1 * u + 30)

    def region(self, _girth=1.):
        return QRegion(self.zone.toAlignedRect())


class Jelenet:
    """Egy forrás, a szikrái és az új elem. keep: a forrás ép marad, csak a széle parázslik; main: ő rajzolja az épülő elemet (sok forrásnál
    csak az első); many: hány ilyen fut egyszerre, sok mellett kevesebb a szikra. A step minden képkockánál egyszer hívandó, az eredményéből a
    ParazsGep rajzol; a paint azért van, mert a közös rétegek (villam.py) hívják."""

    def __init__(self, seed, keep, main=True, many=1, shades=()):
        self.rnd, self.keep, self.main, self.much = random.Random(seed), keep, main, max(.35, many ** -.5)
        self.tints = villam.colors_of(shades).tints or [AMBER]
        self.look = self.rnd.randrange(3), 3 + self.rnd.randrange(3)             # melyik égési és épülési mintát kapja
        self.sparks, self.slot = array.array("f", (0.,) * 16) * SPARKS, 0
        self.flakes, self.leaf = None if keep else array.array("f", (0.,) * 12) * FLAKES, 0
        self.past, self.rest, self.last, self.t, self.now = deque(maxlen=900), {}, 0., 0., None

    def _due(self, name, rate, dt) -> range:
        """Ennyi új jut erre a képkockára, ha másodpercenként rate kell."""
        n = self.rest.get(name, 0.) + rate * dt * self.much
        self.rest[name] = n - int(n)
        return range(int(n))

    def _late(self, t, shown):
        """Ennyi volt kész TRIP másodperce: ennyi szikra ért már át."""
        self.past.append((t, shown))
        want, before = t - TRIP, (0., 0.)
        while len(self.past) > 2 and self.past[1][0] <= want:
            self.past.popleft()
        for one in self.past:
            if one[0] > want:
                k = (want - before[0]) / max(1e-6, one[0] - before[0])
                return before[1] + (one[1] - before[1]) * max(0., min(1., k))
            before = one
        return before[1]

    def step(self, t, src, dst, shown, since=-1., flow=True, left=True, right=True, veil=1.):
        """t: az eltelt idő; src, dst: (hely, kép) vagy None; shown: ennyi van kész (0..1); since: ennyi ideje kész (-1: még nem);
        flow: megy-e; left, right: látszik-e a két ikon; veil: ennyire látszik a végén a kész ikon."""
        dt, self.last, self.t = max(0., min(.1, t - self.last)), t, t
        home, goal = QRectF((src or dst)[0]), QRectF((dst or src)[0])
        u = max(16., home.height())
        way = 1 if dst is None or src is None or goal.center().x() >= home.center().x() - .3 * u else -1
        f = self.now = SimpleNamespace(
            t=t, dt=dt, u=u, unit=max(.4, u / 160), way=way, home=home, goal=goal, shown=shown, since=since, flow=flow and since < 0, icons=[],
            begin=ease((t - .05) / IGNITE), here=None, there=None, coming=self._late(t, shown), road=Ut(src and home, dst and goal, u))
        if src is not None:
            f.here = shape_of(src[1], False, self.look[0], way < 0, self.keep)
            heat = f.begin * (1. - ease(since / (.7 if self.keep else .8)) if since >= 0 else 1.)
            level = f.here.level(shown) - .28 * (1. - f.begin) + .16 * ease(since / .7)
            if left:
                f.icons.append(SimpleNamespace(pix=src[1], box=home, shape=f.here, mode=2 if self.keep else 0, level=level, heat=heat,
                                               veil=veil if self.keep else 1. - ease((since - .55) / .35)))
        if dst is not None:
            f.there = shape_of(dst[1], True, self.look[1], False, False)
            if right and self.main and f.coming > 0:
                f.icons.append(SimpleNamespace(pix=dst[1], box=goal, shape=f.there, mode=1, heat=1. - ease((since - TRIP + .1) / COOL),
                                               level=f.there.level(f.coming) + .14 * ease((since - TRIP + .2) / .5), veil=veil))
        if dt > 0:
            self._spray(f, dst is not None, src is None)
            if self.flakes is not None and src is not None and f.flow and 0 < shown < .97:
                self._scatter(f)
        return SimpleNamespace(
            road=f.road, girth=1., src=home.toAlignedRect(), dst=goal.toAlignedRect(), icons=f.icons, sparks=self.sparks,
            flakes=self.flakes, home=QVector2D(home.x(), home.y()), goal=QVector2D(goal.x(), goal.y()), unit=f.unit, tall=u, now=t % PERIOD, dt=dt,
            burn=2.1 if self.keep else 1.5, wind=(70. if dst is not None else 25.) * way, tints=self.tints, trip=TRIP, done=0.)

    def _spray(self, f, across, air):
        """Az ekkor születő szikrák. across: van hová átszállni; air: nincs látható forrás, körben a levegőből gyűlnek."""
        rnd, u, k = self.rnd, f.u, f.unit
        rand, gauss = rnd.uniform, rnd.gauss
        small = min(1., .25 + .75 * u / 100)                 # kis ikonhoz (listanézet) kevesebb kell
        apart = f.road.length
        if f.flow and (self.keep or f.shown < .995) and f.begin > .25:
            dx, dy = f.goal.center().x() - f.home.center().x(), f.goal.center().y() - f.home.center().y()
            flat, arch = abs(dx) / max(1., apart), .45 + .55 * min(1., apart / (3 * u))
            for _ in self._due("spark", RATE * small * (1. if across else .62) * max(1., min(1.7, apart / (5 * u))), f.dt):
                if air:                                      # a lap felől, tágabb körből
                    turn, far = rand(0, 6.283), rand(.9, 1.9) * u
                    x, y = .5 * u + math.cos(turn) * far, .5 * u + math.sin(turn) * far * .7 + .2 * u
                else:
                    x, y = f.here.edge(rnd) if self.keep else f.here.front(rnd, f.shown)
                    x, y = x * f.home.width(), y * f.home.height()
                fine = rnd.random() < .72
                if across and (air or rnd.random() > .30):
                    p, q = f.there.front(rnd, f.shown)
                    p, q = p * f.goal.width(), q * f.goal.height()
                    lift, land = rand(.40, 2.0) * u * arch, rand(.12, 1.25) * u * arch
                    on, off = rand(.06, .42), rand(.12, .46)
                    side = (1. - flat) * gauss(.55 * f.way, .55) * u * arch                                       # egymás alatt: oldalra is kihajlik
                    row = (x, y, x + on * dx + side, y + on * dy * flat - lift * (.35 + .65 * flat),
                           p - off * dx + side, q - off * dy - land * (.25 + .75 * flat), p, q)
                    life, stray = TRIP * rand(.82, 1.25), 0.
                else:
                    ex, ey = x + gauss(.80 if across else .30, .44) * u * f.way, y - rand(.55, 2.05) * u * (1. if across else .85)
                    row = (x, y, x + (ex - x) * .3 + gauss(0, .14) * u, y + (ey - y) * .3 + gauss(0, .14) * u,
                           x + (ex - x) * .7 + gauss(0, .21) * u, y + (ey - y) * .7 + gauss(0, .21) * u, ex, ey)
                    life, stray = rand(.5, 1.7), 1.
                size = (rand(.45, .80) if fine else rand(.85, 1.65)) * max(.5, k)
                self._throw(row, life, size, rand(.5, .85) if fine else rand(.8, 1.12), stray)
        if f.there and self.main and across and 0 < f.coming < .995 and f.since < TRIP:                            # az épülő peremről is pattan néhány
            for _ in self._due("crackle", 130 * small, f.dt if f.flow or f.since >= 0 else 0.):
                x, y = f.there.front(rnd, f.coming)
                x, y = f.goal.x() - f.home.x() + x * f.goal.width(), f.goal.y() - f.home.y() + y * f.goal.height()
                ex, ey = x + gauss(0, .40) * u, y - rand(.15, 1.0) * u
                self._throw((x, y, x + gauss(0, .1) * u, y + (ey - y) * .4, x + (ex - x) * .8, y + (ey - y) * .8, ex, ey), rand(.4, 1.1),
                            rand(.45, 1.0) * max(.5, k), rand(.55, .95), 1.)

    def _throw(self, row, life, size, heat, stray):
        at, self.slot = 16 * self.slot, (self.slot + 1) % SPARKS
        rnd = self.rnd
        self.sparks[at:at + 16] = array.array("f", (*row, self.t % PERIOD, life, size, heat, stray, float(rnd.randrange(min(8, len(self.tints)))),
                                                    rnd.uniform(0, 100), rnd.uniform(0, 100)))

    def _scatter(self, f):
        """Az égő szélről leváló, izzó szélű papírpernyék."""
        rnd = self.rnd
        for _ in self._due("flake", 30, f.dt):
            x, y = f.here.front(rnd, f.shown)
            at, self.leaf = 12 * self.leaf, (self.leaf + 1) % FLAKES
            self.flakes[at:at + 12] = array.array("f", (
                x * f.home.width(), y * f.home.height(), rnd.uniform(20, 70) * f.way, -rnd.uniform(70, 150), rnd.uniform(3, 9) * f.unit, rnd.uniform(0, 6),
                rnd.uniform(-4, 4), rnd.uniform(.4, .9), self.t % PERIOD, rnd.uniform(1.2, 2.3), rnd.random(), 0.))

    def paint(self, _p):
        """Az ikonokat is a videokártya rajzolja, ide nem marad semmi."""


# ---------------------------------------------------------------- a műveletek
class Parazs(villam.Villam):
    """Hosszú művelet: az izzó perem a valódi haladást mutatja. Az úton lévő ikonokat ez rajzolja, a nézetek addig csak a nevüket (bare)."""
    CLEAR = CLEAR

    @staticmethod
    def screen():
        return ParazsKep(True)

    @staticmethod
    def times():
        return END, GIVE

    def scene(self, n, many):
        return Jelenet(self.seed + n, self.left is None, not n, many, self.shades)


class Csomagolo(Parazs):
    """Be- és kicsomagolás: minden forrásból szikrák szállnak a készülő elembe. A források épek maradnak."""

    def __init__(self, owner, sources, target, there=None):
        super().__init__(owner, sources[0], target, False, sources, there)


class ParazsSzallo(villam.VillamSzallo):
    """Rövid művelet: ugyanez magától lefut (src nélkül a szikrák a levegőből gyűlnek)."""
    PACE = (BRIEF + END) / porszallas.LONG
    FREE = (BRIEF + CLEAR) / (BRIEF + END)                   # ekkor csúszhatnak a többiek a megüresedett helyre

    @staticmethod
    def screen():
        return ParazsKep(True)

    # --- a Fénycsövek (fenycsovek.py) ezeket cseréli le
    @staticmethod
    def times():
        """Ennyi ideig fogy az ikon, és utána ennyi ideig tart még a látvány."""
        return BRIEF, END

    def make(self):
        return Jelenet(self.seed, self.keep, self.main, self.many, self.shades)

    @staticmethod
    def road(src, dst, u):
        return Ut(src, dst, u)

    def item(self):
        if self.scene is None:
            self.scene = self.make()
        brief, end = self.times()
        now = self.u * (brief + end)
        shown, since = max(0., min(1., (now - .3) / (brief - .35))), now - brief if now >= brief else -1.
        veil = self.glow if self.fade else 1. if self.stays else 1. - ease((self.u - .955) / .04)
        return self.scene.step(now, *self._ends(), shown, since, right=self.land, veil=veil)

    def zone(self):
        zone = porszallas.CsoSzallo.zone(self)
        src, dst = self._ends()
        return zone.united(self.road(src and QRectF(src[0]), QRectF(dst[0]), max(16., (src or dst)[0].height())).region().boundingRect())


class ParazsTorles(villam.VillamTorles):
    """Végleges törlés: ugyanúgy ég el, de a szikrák fölszállnak és kihunynak."""
    LINGER = 1.2                                             # a füst még ennyi ideig száll

    # --- a Fénycsövek (fenycsovek.py) ezeket cseréli le
    screen = staticmethod(lambda: ParazsKep(True))

    @staticmethod
    def times():
        """Ennyi ideig fogy a fájl, és utána ennyi idővel üres a helye."""
        return BURN, CLEAR

    def scene(self, seed, many):
        return Jelenet(seed, False, False, many, self.shades)

    def road(self, box):
        return Ut(QRectF(box), None, max(16., box.height()))

    def _make(self, kepek, rnd):
        self.kepek, self.now, zone, many = kepek, 0., QRect(), len(kepek)
        self.scenes, self.strikes = [self.scene(rnd.random(), many) for _ in kepek], []
        for k in kepek:
            zone = zone.united(self.road(k.rect).region().boundingRect())
        self.zone = zone & self.parentWidget().rect()
        self.setGeometry(self.zone.adjusted(-20, -20, 20, 20) & self.parentWidget().rect())
        burn, clear = self.times()
        last = (many - 1) * STAGGER + burn
        self.clean, self.length = last + clear, last + clear + .1 + self.NOTE
        self.tube = self.screen()

    def _advance(self, now):
        self.now, burn = now, self.times()[0]
        if now <= self.clean + self.LINGER:
            items = []
            for n, (k, scene) in enumerate(zip(self.kepek, self.scenes)):
                t = max(0., now - n * STAGGER)
                items.append(scene.step(t, (k.rect, k.pix), None, max(0., min(1., (t - .3) / (burn - .35))), t - burn if t >= burn else -1.))
            if items:
                self.tube.draw(self.zone, self.devicePixelRatioF(), items)
        else:
            self.scenes = []
            self.tube.close()
        return now > self.clean


class ParazsProba(villam.VillamProba):
    """Kipróbálás a Beállításokból; csomagoláskor három mintafájlból készül egy archívum."""
    KIND = ParazsSzallo


MASOLAS, CSOMAGOLAS, TORLES, PROBA, SZALLO = Parazs, Csomagolo, ParazsTorles, ParazsProba, ParazsSzallo
reaches = orveny.reaches
