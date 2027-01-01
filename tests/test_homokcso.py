"""Homok a láthatatlan csőben: az út, a videokártyás kép, és ami történik, ha nincs videokártya (homokcso.py)."""
import random
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QPointF, QRect, Qt
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtWidgets import QWidget

from kapocs import homokcso, porszallas
from kapocs.fajlikonok import document_icon
from kapocs.szelfujas import Kep

ZONE = QRect(20, 10, 900, 330)
LEFT, RIGHT = QRect(100, 200, 96, 96), QRect(740, 200, 96, 96)


class OpenGLCso(homokcso.Cso):
    """A shaderpróbák Mesa szoftveres OpenGL-lel is lefuthatnak."""
    require_hardware = False


@pytest.fixture
def tube(app):
    try:
        one = OpenGLCso()
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"nincs OpenGL: {error}")
    yield one
    one.close()


def _item(tau, src=LEFT, dst=RIGHT, **more):
    pix = Kep.from_icon(document_icon("pdf"), dst, 1.0).pix
    one = dict(pix=pix, src=src, dst=dst, shades=porszallas.tones("gold"), keep=False, land=True, seed=.4, tau=tau,
               grown=None, glow=1.0, bodies=(src is not None, True))
    one.update(more)
    if one["keep"]:
        one["bodies"] = (False, one["bodies"][1])
    return SimpleNamespace(**one)


def _ink(image, rect):
    """Ennyire van tele a főablak e része."""
    rect = rect.translated(-ZONE.topLeft()) & image.rect()
    return sum(image.pixelColor(x, y).alpha() for x in range(rect.left(), rect.right(), 2)
               for y in range(rect.top(), rect.bottom(), 2))


@pytest.mark.parametrize("src, dst", [(LEFT, RIGHT), (RIGHT, LEFT), (LEFT, QRect(100, 700, 96, 96)), (LEFT, LEFT.translated(40, 9))])
def test_a_cso_utja(src, dst):
    road = homokcso.Palya(src, dst)
    spots = [road.at(n / 40)[0] for n in range(41)]
    steps = [(b - a).manhattanLength() for a, b in zip(spots, spots[1:])]
    assert road.length >= road.far * .3 and min(steps) > 0
    assert src.adjusted(-4, -4, 4, 4).contains(spots[0].toPoint()) and dst.adjusted(-4, -4, 4, 4).contains(spots[-1].toPoint())
    if src.y() == dst.y():                                                          # vízszintesen fölfelé ível
        assert min(p.y() for p in spots) < src.center().y() - 40
        assert min(p.y() for p in spots) > src.top() - 1.5 * src.height() + 20      # elfér a fedőrétegen
        lengths = [((b - a).x() ** 2 + (b - a).y() ** 2) ** .5 for a, b in zip(spots, spots[1:])]
        assert max(lengths) < 1.15 * min(lengths)                                   # végig egyforma gyors


@pytest.mark.parametrize("back", [False, True])
def test_a_fajl_szetmallik_atmegy_es_osszeall(tube, back):
    a, b = (RIGHT, LEFT) if back else (LEFT, RIGHT)
    road, middle = homokcso.Palya(a, b), QRect(0, 0, 60, 60)
    middle.moveCenter(road.at(.5)[0].toPoint())
    first = tube.image(ZONE, [_item(0, a, b)])
    assert first.size() == ZONE.size() and _ink(first, b) == 0 and _ink(first, middle) == 0
    full = _ink(first, a)
    far, near = QRect(a.left() + 14, a.top() + 20, 14, 56), QRect(a.right() - 28, a.top() + 20, 14, 56)
    if back:
        far, near = near, far
    start = tube.image(ZONE, [_item(1.0, a, b, shades=("#ff00ff",))])               # a cél felőli oldala mállik először
    pink = [sum(c.red() - c.green() > 90 for x in range(r.left(), r.right()) for y in range(r.top(), r.bottom())
                for c in [start.pixelColor(x - ZONE.x(), y - ZONE.y())]) for r in (far, near)]
    assert pink[1] > 40 and pink[1] > 4 * pink[0]
    busy = tube.image(ZONE, [_item(3.6, a, b)])
    assert _ink(busy, a) < .12 * full and _ink(busy, middle) > 0 and _ink(busy, b) > 0
    low = QRect(400, 250, 100, 60)                                                  # a cső alatt üres marad a kép
    assert _ink(busy, low) == 0
    last = tube.image(ZONE, [_item(homokcso.WHOLE + .1, a, b)])
    assert _ink(last, a) == 0 and _ink(last, middle) == 0 and abs(_ink(last, b) - full) < .02 * full
    want = QImage(ZONE.size(), QImage.Format.Format_ARGB32_Premultiplied)           # a végén képpontra az eredeti ikon
    want.fill(Qt.GlobalColor.transparent)
    p = QPainter(want)
    p.drawPixmap(b.topLeft() - ZONE.topLeft(), _item(0, a, b).pix)
    p.end()
    for x in range(b.left() + 6, b.right(), 9):
        for y in range(b.top() + 6, b.bottom(), 9):
            one, two = (image.pixelColor(x - ZONE.x(), y - ZONE.y()) for image in (last, want))
            assert abs(one.alpha() - two.alpha()) <= 4
            assert two.alpha() < 40 or abs(one.red() - two.red()) + abs(one.blue() - two.blue()) <= 16


def test_masolas_szin_es_nem_lathato_cel(tube):
    copy = tube.image(ZONE, [_item(0, keep=True)])
    assert _ink(copy, ZONE) == 0                                                    # az eredetit a lista rajzolja
    for name, low, high in (("gold", 25, 60), ("turquoise", 165, 200), ("purple", 250, 285)):
        image, hues = tube.image(ZONE, [_item(2.4, keep=True, shades=porszallas.tones(name))]), []
        for x in range(200, 700, 2):
            for y in range(0, 180, 2):
                c = image.pixelColor(x, y)
                if c.alpha() > 120 and c.hsvSaturation() > 110:
                    hues.append(c.hsvHue())
        assert len(hues) > 60 and sum(low <= h <= high for h in hues) > .9 * len(hues), name
    end = tube.image(ZONE, [_item(homokcso.WHOLE + .1, land=False, bodies=(True, False))])
    assert _ink(end, ZONE) == 0


def test_a_semmibol(tube):
    around = [_ink(tube.image(ZONE, [_item(tau, None)]), RIGHT) for tau in (0, 4.6, homokcso.WHOLE + .1)]
    whole = _ink(tube.image(ZONE, [_item(0, RIGHT, LEFT)]), RIGHT)
    assert around[0] == 0 < around[1] and abs(around[2] - whole) < .02 * whole


def test_hosszu_muvelet(tube, monkeypatch):
    """Annyi áll az ikonból, amennyi kész; a cső végig tele van, és a homok mozog."""
    def shot(grown, tau=20.0, **more):
        return tube.image(ZONE, [_item(tau, grown=grown, **more)])
    # A mozgó homok az áttetsző ikon elé is kerülhet, így a két réteg
    # együttes fedése nem arányos az elkészült ikon részarányával.
    with monkeypatch.context() as layers:
        layers.setattr(tube, "_sand", lambda *args: None)
        frames = [shot(g) for g in (0.0, .5, 1.0)]
    parts = [_ink(frame, RIGHT) for frame in frames]
    left = [_ink(frame, LEFT) for frame in frames]
    assert 0 == parts[0] < parts[1] < parts[2], parts
    assert left[0] > left[1] > left[2] == 0, left
    assert abs(parts[2] - left[0]) < .02 * left[0]
    # A teljes effektben külön ellenőrizzük a homok áramlását.
    road = homokcso.Palya(LEFT, RIGHT)
    busy = shot(.5, keep=True)
    for n in range(1, 10):
        spot = QRect(0, 0, 24, 24)
        spot.moveCenter(road.at(n / 10)[0].toPoint())
        assert _ink(busy, spot) > 0, n
    assert shot(.5, keep=True) == busy and shot(.5, 20.2, keep=True) != busy
    assert _ink(shot(.5, .01, keep=True, bodies=(False, False)), ZONE) < .02 * _ink(busy, ZONE)     # üresen indul
    assert _ink(shot(.5, glow=0.0, bodies=(False, False)), ZONE) == 0


def test_tobb_fajl_es_uj_meret(tube):
    few = tube.image(ZONE, [_item(2.4), _item(2.0, LEFT.translated(0, -90), RIGHT.translated(0, -90))])
    assert few.size() == ZONE.size()
    wide = ZONE.adjusted(0, 0, 200, 40)
    assert tube.image(wide, [_item(2.4)]).size() == wide.size()
    assert len(tube.pictures) == 1                                                  # ami már nem kell, azt felszabadítja


def _layer(window, monkeypatch, engine):
    monkeypatch.setattr(homokcso, "Cso", engine)
    pix = Kep.from_icon(document_icon("pdf"), LEFT, 1.0).pix
    item = porszallas.CsoSzallo(pix, LEFT, RIGHT, random.Random(2))
    layer = porszallas.Reteg(window, [item], 5.0, lambda _now: None)
    layer.start()
    layer.go()
    layer.timer.stop()
    item.u = .4
    layer._render()
    return layer, item


def _grab(layer):
    image = QImage(layer.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    layer.render(image, flags=QWidget.RenderFlag(0))
    return image


def test_a_fedoreteg_a_videokartyaval(app, tube, monkeypatch):
    window = QWidget()
    window.resize(1000, 500)
    window.show()
    layer, item = _layer(window, monkeypatch, OpenGLCso)
    assert layer.tube.on and layer.tube.picture is not None and item.grains is None     # a processzornak nem kell számolnia
    assert not _grab(layer).allGray()
    layer.hide()
    assert layer.tube.engine is None                                                # a videokártya memóriája felszabadul
    window.deleteLater()


def test_videokartya_nelkul_a_reteg_rajzol(app, monkeypatch):
    """Ha nincs használható videokártya, vagy közben elveszik, a homok a processzorral megy tovább."""
    def none(_dpr):
        raise RuntimeError("nincs OpenGL")
    window = QWidget()
    window.resize(1000, 500)
    window.show()
    layer, item = _layer(window, monkeypatch, none)
    assert not layer.tube.on
    image = _grab(layer)
    assert item.grains and not image.allGray()
    layer.hide()

    class Rossz:
        closed = False

        def __init__(self, _dpr):
            pass

        def image(self, _zone, _items):
            raise RuntimeError("elveszett")

        def close(self):
            Rossz.closed = True
    layer, item = _layer(window, monkeypatch, Rossz)
    assert not layer.tube.on and Rossz.closed and not _grab(layer).allGray()
    layer.hide()
    window.deleteLater()


def test_szemek_a_csoben(app):
    road = homokcso.Palya(LEFT, RIGHT)
    a, b = QPointF(LEFT.center()), QPointF(RIGHT.center())
    assert porszallas.in_tube(road, a, b, 0.0, .3, 0.0)[0] == a
    assert (porszallas.in_tube(road, a, b, 1.0, .3, 0.0)[0] - b).manhattanLength() < .01
    middle = road.at(.5)[0]
    for turn in range(20):
        off = porszallas.in_tube(road, a, b, .5, turn / 20, 0.0)[0] - middle
        assert (off.x() ** 2 + off.y() ** 2) ** .5 <= road.wide + .01


def test_hosszu_masolas_vege_elhalvanyul(app, tube, monkeypatch):
    monkeypatch.setattr(homokcso, "Cso", OpenGLCso)
    page = QWidget()
    page.resize(1000, 500)
    page.ctrl = SimpleNamespace(settings=SimpleNamespace(value=lambda key, default="": ""))
    page.ops = SimpleNamespace(paused=False)
    page.bin = page.ftree = page.drawer = page.preview = page.drive_picker = None
    page.show()
    stream = porszallas.Folyam(SimpleNamespace(page=page), "a", "b")
    stream.timer.stop()
    monkeypatch.setattr(stream, "place", lambda path, body=None: (
        body is not None and body.fit(document_icon("pdf"), LEFT.size(), 1.0), (LEFT if path == "a" else RIGHT, True, None))[1])
    stream.part = .5
    stream.step()
    assert stream.isVisible() and stream.tube.on and stream.tube.picture is not None and stream.tubed
    stream.stop()
    assert stream.ending and stream.bodies == (False, False)                        # az ikonokat már a nézetek rajzolják
    stream.fade = 0.0
    stream.step()
    assert stream.isHidden() and stream.tube.engine is None
    page.deleteLater()


def test_a_homok_utja_a_beallitasokban(app, shared_ctrl):
    shared_ctrl.settings.remove(porszallas.STYLE_KEY)
    assert porszallas.dust_style(shared_ctrl) == "sandflow"                         # ez az alap
    before = "sandflow"
    try:
        for style, kind in (("wind", porszallas.Szallo), ("tube", porszallas.CsoSzallo)):
            shared_ctrl.show_settings("glass")
            form = shared_ctrl.window.settings_form
            app.processEvents()
            box = form.dust_style
            offered = [box.itemData(i) for i in range(box.count())]
            assert offered == [key for key, _label in porszallas.STYLES] and len(set(offered)) == len(offered)       # mind választható
            assert box.currentData() == before
            before = style
            form.transfer_glass.setChecked(False)
            form.move_dust.setChecked(False)
            assert box.isEnabled() == (box.currentData() in porszallas.WHIRLS)      # ezek a törlésre is érvényesek
            form.transfer_glass.setChecked(True)
            form.move_dust.setChecked(True)
            box.setCurrentIndex(box.findData(style))
            form.move_try.click()                                                   # mentés előtt is az új út
            effect = shared_ctrl.window.findChild(porszallas.Proba)
            assert type(effect.items[0]) is kind
            effect.stop()
            effect.setParent(None)
            form.accept()
            assert porszallas.tubed(shared_ctrl) == (style == "tube")
    finally:
        for key in (porszallas.STYLE_KEY, porszallas.COLOR_KEY, "opt/move_dust", "opt/glass_break", "opt/glass_break_sound"):
            shared_ctrl.settings.remove(key)


def test_forgoszel_proba(app):
    from kapocs.forgoszel import ForgoszelProba
    from PyQt6.QtCore import QCoreApplication, QEvent
    window = QWidget()
    window.resize(980, 600)
    window.show()
    layer = ForgoszelProba.play(window, window.rect().center(), "move", False)
    try:
        layer.timer.stop()
        for seconds in (0, 1, 3, 5.5, 6.5):
            layer.at(seconds)
            assert not layer.grab().isNull()
            if seconds == 3:
                assert layer.left.laid == len(layer.left.cells) and not layer.born.laid
                assert layer.particles and .4 < layer.shown < .6
        assert layer.born.laid == len(layer.born.cells) > 0
    finally:
        layer.stop()
        QCoreApplication.sendPostedEvents(layer, QEvent.Type.DeferredDelete)
        window.close()


def test_forgoszel_felkor():
    from kapocs.forgoszel import semicircle
    a, b = QPointF(300, 140), QPointF(600, 140)
    for i in range(101):
        t = i / 100
        x, y = semicircle(a, b, t, 900, 448, 120)
        assert abs((x - 450)**2 + (y - 140)**2 - 150**2) < .001
        assert 140 <= y <= 290
        assert (x, y) == pytest.approx(semicircle(b, a, 1 - t, 900, 448, 120))
        _, low = semicircle(QPointF(0, 390), QPointF(900, 390), t, 900, 448, 120)
        assert low + 120 * .65 < 410
