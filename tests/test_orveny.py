"""Az Örvény és a Forgószél: másolás, áthelyezés, csomagolás, törlés és a kipróbálás (orveny.py, forgoszel.py)."""
import os
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QPointF, QRect, QSize, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QWidget

from kapocs import forgoszel, orveny, porszallas, szelfujas
from kapocs.fajlikonok import document_icon
from kapocs.szelfujas import Kep
from test_porszallas import _clean, _zip, panels  # noqa: F401
from test_szelfujas import _fill, _wait

ZONE = QRect(0, 0, 900, 520)
LEFT, RIGHT, DOWN = QRect(80, 60, 80, 80), QRect(700, 90, 80, 80), QRect(200, 400, 80, 80)


class Kartya:
    """A videokártya helyett: feljegyzi, mit kellene rajzolnia."""
    broken = False
    seen = []

    def __init__(self, _dpr=1.0):
        pass

    def image(self, zone, items):
        if Kartya.broken:
            raise RuntimeError("elment a videokártya")
        Kartya.seen.append(items)
        image = QImage(max(1, zone.width()), max(1, zone.height()), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        return image

    def close(self):
        pass


@pytest.fixture
def card(monkeypatch):
    """Úgy, mintha volna videokártya."""
    Kartya.broken, Kartya.seen = False, []
    monkeypatch.setattr(orveny, "OrvenyGep", Kartya)
    monkeypatch.setattr(orveny, "_USABLE", [True])
    monkeypatch.setattr(orveny.OrvenyKep, "__init__", lambda self, _on: self.__dict__.update(on=True, engine=None, picture=None))
    return Kartya


@pytest.fixture
def fast(monkeypatch):
    for name, value in (("TRIP", .4), ("LEAST", .3), ("TEAR", .3), ("WAIT", .05)):
        monkeypatch.setattr(orveny, name, value)
    monkeypatch.setattr(orveny.OrvenyTorles, "NOTE", .3)
    monkeypatch.setattr(porszallas, "WAIT", 0)


@pytest.fixture
def vortex(panels, card, fast, shared_ctrl):  # noqa: F811
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, "vortex")
    yield panels
    page = panels[0]
    page.dust.finished()
    for run in list(page.dust.runs):
        run.stop()
    shared_ctrl.settings.remove(porszallas.STYLE_KEY)


def _calm(page):
    """Semmi nem maradt a képernyőn, és minden ikon rendesen látszik."""
    return _clean(page) and page.dust.stream is None and all(not v.leaving for one in (page, page.second) for v in (one.icons, one.tree)) \
        and not [x for x in page.findChildren(porszallas.Folyam) if x.isVisible()]


# --- az út
@pytest.mark.parametrize("a, b", [(LEFT, RIGHT), (RIGHT, LEFT), (LEFT, DOWN), (DOWN, LEFT), (LEFT, LEFT.translated(90, 0)), (LEFT, LEFT)])
def test_az_ut_a_ket_ikon_kozt_megy_es_a_lapon_marad(a, b):
    road = orveny.Ut(a.center(), b.center(), ZONE, 80)
    assert (road.at(0) - QPointF(a.center())).manhattanLength() < .01 and (road.at(1) - QPointF(b.center())).manhattanLength() < .01
    assert all(ZONE.contains(road.at(i / 50).toPoint()) for i in range(51))
    assert road.arc == sorted(road.arc) and 0 <= road.arc[0] and road.arc[-1] <= 1.001
    girth, much = orveny.share(road.length, 80)
    assert 0 < girth <= 1.6 and 0 < much <= 2.5 and road.region(girth).contains(a.center())


def test_ha_alul_nincs_hely_folul_kanyarodik():
    low = QRect(80, 420, 80, 80), QRect(700, 420, 80, 80)
    assert min(orveny.Ut(low[0].center(), low[1].center(), ZONE, 80).at(i / 20).y() for i in range(21)) < 400
    assert max(orveny.Ut(LEFT.center(), RIGHT.center(), ZONE, 80).at(i / 20).y() for i in range(21)) > 160


@pytest.mark.parametrize("box", [LEFT, DOWN, QRect(810, 430, 80, 80)])
def test_a_levegobe_es_a_levegobol(box):
    away, back = orveny.Ut.free(box, ZONE), orveny.Ut.free(box, ZONE, into=True)
    assert away.at(0) == QPointF(box.center()) == back.at(1) and ZONE.contains(away.at(1).toPoint())
    assert away.length > 60


# --- melyik látvány megy
def test_videokartya_nelkul_a_forgoszel_megy(monkeypatch):
    monkeypatch.setattr(orveny, "_USABLE", [False])
    assert porszallas.whirl_of("vortex") is forgoszel is porszallas.whirl_of("whirl")
    monkeypatch.setattr(orveny, "_USABLE", [True])
    assert porszallas.whirl_of("vortex") is orveny and porszallas.whirl_of("whirl") is forgoszel
    assert porszallas.whirl_of("tube") is None and porszallas.whirl_of("wind") is None


def test_a_videokartyat_csak_egyszer_keresi(monkeypatch):
    tries = []

    def missing(*_):
        tries.append(1)
        raise RuntimeError("nincs OpenGL")
    monkeypatch.setattr(orveny, "OrvenyGep", missing)
    monkeypatch.setattr(orveny, "_USABLE", [])
    assert not orveny.usable() and not orveny.usable() and len(tries) == 1


# --- hosszú műveletek
@pytest.mark.parametrize("move", [False, True])
@pytest.mark.parametrize("look", ["icons", "details"])
def test_hosszu_masolas_es_athelyezes(app, vortex, card, move, look):
    page, other, left, right, _sounds = vortex
    for one in (page, other):
        one.set_mode(look)
    source, target = f"{left}/a.txt", f"{right}/uj.iso"
    page.dust.launched([source], right, move)
    _fill(right, ["uj.iso"])
    assert _wait(app, lambda: other.model.index(target).isValid())
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=40, src=source, move=move))
    stream = page.dust.stream
    assert type(stream) is orveny.Orveny
    assert _wait(app, lambda: stream.isVisible() and stream.shown > .35)
    item, = card.seen[-1]
    assert item.keep is not move and item.left is move and item.right and item.land and not item.air and not item.once
    assert (source in page.view.leaving) is move and not stream.grab().isNull()
    assert _wait(app, lambda: stream._items()[0].done > .3)                        # annyi áll az újból, amennyi homok odaért
    assert stream._items()[0].done <= stream.shown
    if move:
        os.remove(source)
    page.dust.placed([(source, target)], move)
    assert stream.ending and target in other.view.leaving and page.dust.stream is None and not page.dust.runs    # nem kezdi elölről
    assert _wait(app, lambda: card.seen[-1][0].done > .99)
    assert _wait(app, lambda: _calm(page))


def test_egymas_utan_tobb_elem(app, vortex):
    """Az előző elem vége és a következő eleje egyszerre látszik; egyik sem rontja el a másik ikonját."""
    page, other, left, right, _sounds = vortex
    page.dust.launched([f"{left}/a.txt", f"{left}/b.txt"], right, True)
    _fill(right, ["egy.iso", "ketto.iso"])
    assert _wait(app, lambda: other.model.index(f"{right}/ketto.iso").isValid())
    streams = []
    for name, new in (("a.txt", "egy.iso"), ("b.txt", "ketto.iso")):
        page.dust.progress(dict(item=f"{right}/{new}", item_start=0, item_total=100, done=50, src=f"{left}/{name}", move=True))
        streams.append(page.dust.stream)
        assert _wait(app, lambda: streams[-1].isVisible() and streams[-1].lit > .1)
        streams[-1].part = 1.0
    assert streams[0].ending and not streams[1].ending
    assert page.view.leaving == {f"{left}/a.txt", f"{left}/b.txt"}
    page.dust.placed([(f"{left}/a.txt", f"{right}/egy.iso"), (f"{left}/b.txt", f"{right}/ketto.iso")], True)
    assert _wait(app, lambda: _calm(page)) and not page.dust.runs


@pytest.mark.parametrize("move", [False, True])
def test_hamar_kesz_muveletnel_is_vegigmegy(app, vortex, monkeypatch, move):
    """A másolás egy pillanat alatt kész, a látvány akkor is SEEN ideig tart."""
    page, other, left, right, _sounds = vortex
    monkeypatch.setattr(porszallas, "SEEN", 3.)
    source, target = f"{left}/a.txt", f"{right}/uj.iso"
    page.dust.launched([source], right, move)
    _fill(right, ["uj.iso"])
    assert _wait(app, lambda: other.model.index(target).isValid())
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=30, src=source, move=move))
    stream = page.dust.stream
    assert type(stream) is orveny.Orveny and _wait(app, lambda: stream.isVisible() and stream.lit > .3)
    begin = time.monotonic() - stream.lit
    if move:
        os.remove(source)
    page.dust.placed([(source, target)], move)
    assert stream.ending and stream.shown < .5 and not page.dust.runs and (page.view.held is not None) is move
    assert _wait(app, lambda: _calm(page)) and page.view.held is None
    assert 2.5 < time.monotonic() - begin < 4.5


def test_megszakitva_azonnal_minden_rendes(app, vortex):
    page, other, left, right, _sounds = vortex
    page.dust.launched([f"{left}/a.txt"], right, True)
    _fill(right, ["fel.iso"])
    assert _wait(app, lambda: other.model.index(f"{right}/fel.iso").isValid())
    page.dust.progress(dict(item=f"{right}/fel.iso", item_start=0, item_total=100, done=30, src=f"{left}/a.txt", move=True))
    assert _wait(app, lambda: page.dust.stream.isVisible())
    page.dust.finished()
    assert _calm(page)


@pytest.mark.parametrize("later", [False, True])
def test_ha_kozben_elmegy_a_videokartya(app, vortex, card, later):
    page, other, left, right, _sounds = vortex
    page.dust.launched([f"{left}/a.txt"], right, True)
    _fill(right, ["uj.iso"])
    assert _wait(app, lambda: other.model.index(f"{right}/uj.iso").isValid())
    page.dust.progress(dict(item=f"{right}/uj.iso", item_start=0, item_total=100, done=30, src=f"{left}/a.txt", move=True))
    stream = page.dust.stream
    assert _wait(app, lambda: stream.isVisible())
    card.broken = True
    assert _wait(app, lambda: stream._closed) and not page.view.leaving and page.dust.stream is None
    _wait(app, lambda: False, .1)                                                   # a bezárt réteg már törlődött is
    if later:
        page.dust.progress(dict(item=f"{right}/uj.iso", item_start=0, item_total=100, done=60, src=f"{left}/a.txt", move=True))
        assert type(page.dust.stream) is forgoszel.Forgoszel                        # onnantól ez viszi tovább
        _wait(app, lambda: False, .1)
    page.dust.placed([(f"{left}/a.txt", f"{right}/uj.iso")], True)
    assert _wait(app, lambda: _calm(page))


def test_ismeretlen_helyrol_a_semmibol_gyulik(app, vortex, card):
    page, other, _left, right, _sounds = vortex
    page.dust.launched(["/nincs/ilyen/a.txt"], right, False)
    _fill(right, ["uj.iso"])
    assert _wait(app, lambda: other.model.index(f"{right}/uj.iso").isValid())
    page.dust.progress(dict(item=f"{right}/uj.iso", item_start=0, item_total=100, done=30, src="/nincs/ilyen/a.txt", move=False))
    assert type(page.dust.stream) is orveny.Orveny and _wait(app, lambda: card.seen)
    assert card.seen[-1][0].air and not card.seen[-1][0].left
    page.dust.placed([("/nincs/ilyen/a.txt", f"{right}/uj.iso")], False)
    assert _wait(app, lambda: _calm(page))


# --- rövid műveletek
@pytest.mark.parametrize("move", [False, True])
def test_rovid_masolas_es_athelyezes(app, vortex, card, move, monkeypatch):
    page, other, left, right, sounds = vortex
    monkeypatch.setattr(porszallas, "WAIT", 5)
    page._transfer_to([f"{left}/a.txt", f"{left}/c.pdf"], right, move)
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert all(type(item) is orveny.OrvenySzallo for item in run.items)
    assert _wait(app, lambda: card.seen and card.seen[-1][0].done > .5)
    assert len(card.seen[-1]) == 2 and all(item.once and item.keep is not move for item in card.seen[-1])
    assert _wait(app, lambda: _calm(page)) and len(sounds) == 1
    assert os.path.exists(f"{right}/c.pdf") and os.path.exists(f"{left}/c.pdf") is not move


@pytest.mark.parametrize("style, kind", [("vortex", orveny.Csomagolo), ("whirl", forgoszel.Csomagolo)])
def test_rovid_csomagolas_es_kicsomagolas(app, vortex, shared_ctrl, monkeypatch, style, kind):
    page, _other, left, _right, _sounds = vortex
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, style)
    monkeypatch.setattr(porszallas, "WAIT", 5)
    page.ops.compress([f"{left}/a.txt", f"{left}/b.txt"], f"{left}/csomag.zip", "zip")
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert type(run) is kind and run.sources == [f"{left}/a.txt", f"{left}/b.txt"]
    assert _wait(app, lambda: run.isVisible() and len(run.starts) == 2)
    assert _wait(app, lambda: _calm(page), 12)
    _zip(f"{left}/kepek.zip", ["egy.txt"])
    page.ops.extract([f"{left}/kepek.zip"], left, True)
    assert _wait(app, lambda: page.dust.runs) and type(page.dust.runs[0]) is kind
    assert _wait(app, lambda: _calm(page), 12) and os.listdir(f"{left}/kepek") == ["egy.txt"]


def test_hosszu_csomagolas(app, vortex, card):
    page, _other, left, _right, _sounds = vortex
    names = tuple(f"{left}/{n}" for n in ("a.txt", "b.txt", "c.pdf"))
    page.dust.unpacking((False, f"{left}/uj.zip", "", (left, True, 3, names)))
    _fill(left, ["uj.zip.resz"])
    assert _wait(app, lambda: page.model.index(f"{left}/uj.zip.resz").isValid())
    page.dust.percent(50)
    stream = page.dust.stream
    assert type(stream) is orveny.Csomagolo and _wait(app, lambda: stream.isVisible() and stream.shown > .4)
    assert len(card.seen[-1]) == 3 and [item.right for item in card.seen[-1]] == [True, False, False] and not page.view.leaving
    os.rename(f"{left}/uj.zip.resz", f"{left}/uj.zip")
    page.dust.placed([(None, f"{left}/uj.zip")], False)
    assert stream.ending and stream.target == f"{left}/uj.zip" and not page.dust.runs
    assert _wait(app, lambda: _calm(page))


# --- törlés
def _sample(window):
    return Kep.sample(window, window.rect().center())


@pytest.mark.parametrize("style, usable, kind", [("vortex", True, orveny.OrvenyTorles), ("vortex", False, forgoszel.ForgoszelTorles),
                                                 ("whirl", True, forgoszel.ForgoszelTorles), ("wind", True, szelfujas.Szelfujas)])
def test_torles(app, card, fast, monkeypatch, style, usable, kind):
    monkeypatch.setattr(orveny, "_USABLE", [usable])
    window, done = QWidget(), []
    window.resize(900, 600)
    window.show()
    ctrl = SimpleNamespace(settings=SimpleNamespace(value=lambda key, default=None: style if key == porszallas.STYLE_KEY else default))
    try:
        effect = szelfujas.play_break(ctrl, window, [_sample(window)], False, QRect(0, 0, 900, 500))
        assert type(effect) is kind
        effect.finished.connect(lambda: done.append(1))
        effect.settled.connect(lambda: done.append(0))
        assert window.rect().contains(effect.geometry()) and not effect.grab().isNull()
        if kind is orveny.OrvenyTorles:
            assert _wait(app, lambda: done == [0, 1])
            first, last = card.seen[0][0], card.seen[-1][0]
            assert first.once and not first.land and first.left and first.part == 0 and not last.left and last.part >= 1
        else:
            effect.stop()
            assert done == [1]
    finally:
        window.close()


def test_torles_a_listabol(app, vortex, shared_ctrl):
    page, _other, left, _right, _sounds = vortex
    shot = szelfujas.list_break(shared_ctrl, page.view, [f"{left}/a.txt", f"{left}/c.pdf"])
    for name in ("a.txt", "c.pdf"):
        os.remove(f"{left}/{name}")
    effect = shot.play(False)
    assert type(effect) is orveny.OrvenyTorles and len(effect.whirls) == 2
    done = []
    effect.finished.connect(lambda: done.append(1))
    assert _wait(app, lambda: done) and _wait(app, lambda: _calm(page))


# --- a Beállítások kipróbálógombjai
@pytest.mark.parametrize("style", ["vortex", "whirl"])
def test_kiprobalas_a_beallitasokban(app, shared_ctrl, card, fast, monkeypatch, style):
    keys = (porszallas.STYLE_KEY, porszallas.COLOR_KEY, "opt/move_dust", "opt/glass_break", "opt/glass_break_sound")
    monkeypatch.setattr(porszallas, "LONG", .6)
    monkeypatch.setattr(porszallas, "BORN", .5)
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    try:
        form.glass_break_sound.setChecked(False)
        form.dust_style.setCurrentIndex(form.dust_style.findData(style))
        form.dust_color.setCurrentIndex(form.dust_color.findData("ember"))
        for button, kind in ((form.copy_try, "PROBA"), (form.move_try, "PROBA"), (form.pack_try, "PROBA"), (form.break_try, "TORLES")):
            button.click()
            effect, done = form._demo_effect, []
            module = orveny if style == "vortex" else forgoszel
            wanted = forgoszel.CsomagoloProba if (style, button) == ("whirl", form.pack_try) else getattr(module, kind)
            assert type(effect) is wanted and effect.isVisible() and not effect.grab().isNull()
            effect.finished.connect(lambda: done.append(1))
            if style == "whirl":
                if kind == "PROBA":
                    for now in (.2, 1.5, 3, 4.6, 6):
                        effect.at(now)
                        assert not effect.grab().isNull()
                effect.stop()
            assert _wait(app, lambda: done == [1])
        form.transfer_glass.setChecked(False)
        form.move_dust.setChecked(False)
        assert form.dust_style.isEnabled()                                          # a törlésre is ez érvényes
        form.glass_break.setChecked(False)
        assert not form.dust_style.isEnabled() and not form.dust_color.isEnabled()
        form.glass_break.setChecked(True)
        form.transfer_glass.setChecked(True)
        form.move_dust.setChecked(True)
        form.accept()
        assert porszallas.dust_style(shared_ctrl) == style
    finally:
        for key in keys:
            shared_ctrl.settings.remove(key)


# --- a valódi kép
class OpenGL(orveny.OrvenyGep):
    require_hardware = False


@pytest.fixture
def engine(app):
    try:
        one = OpenGL()
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"nincs OpenGL: {error}")
    yield one
    one.close()


def _icon_samples(plain):
    """A pasztell ikon belseje is lehet egyetlen alfaértékkel a teljes fedés alatt."""
    spots = [(x, y) for x in range(8, plain.width() - 8) for y in range(8, plain.height() - 8)
             if plain.pixelColor(x, y).alpha() >= 254]
    assert spots, "A referenciaikonon nincs 254–255 alfájú belső képpont"
    return spots


def _ink(image, rect):
    rect = rect & image.rect()
    return sum(image.pixelColor(x, y).alpha() for x in range(rect.left(), rect.right(), 2) for y in range(rect.top(), rect.bottom(), 2))


@pytest.mark.parametrize("src, dst, keep", [(LEFT, RIGHT, False), (LEFT, RIGHT, True), (RIGHT, LEFT, False), (LEFT, DOWN, False), (None, RIGHT, False)])
def test_egyszeri_ut_a_videokartyan(engine, src, dst, keep):
    import random
    pix = Kep.from_icon(document_icon("pdf"), dst, 1.0).pix
    one = orveny.OrvenySzallo(pix, src, dst, random.Random(3), keep=keep)
    one.area, ink = ZONE, {}
    for u in (0., .3, .6, 1.):
        one.u = u
        image = engine.image(ZONE, [one.item()])
        assert image.size() == ZONE.size()
        ink[u] = (_ink(image, src) if src is not None else 0, _ink(image, dst), _ink(image, ZONE))
    full = ink[1.][1]
    assert full > 100000 and ink[0.][1] == 0                                       # a végén ép ikon áll a célban
    assert ink[1.][2] < full * 1.02                                                # és máshol semmi nem marad
    if src is not None:
        assert ink[1.][0] == 0 and (ink[0.][0] > .9 * full) is not keep
    assert ink[.3][2] > 0 and 0 < ink[.6][2]


def test_ket_kulonbozo_kep_es_a_torles(engine):
    a, b = (Kep.from_icon(document_icon(kind), LEFT, 1.0).pix for kind in ("pdf", "zip"))
    road = orveny.Ut(LEFT.center(), RIGHT.center(), ZONE, 80)
    base = dict(road=road, src=LEFT, dst=RIGHT, pix=a, pix2=b, shades=[], seed=.3, clock=4., last=1e9, part=.5, done=.4, keep=True, land=True, once=False,
                air=False, trip=road.trip(), girth=1., fade=1., count=orveny.SAND, left=False, right=True)
    image = engine.image(ZONE, [SimpleNamespace(**base)])
    assert _ink(image, RIGHT) > 0 and _ink(image, QRect(300, 60, 200, 400)) > 0                 # a homok úton van a két ikon közt
    out = orveny.Ut.free(LEFT, ZONE)
    gone = dict(base, road=out, dst=LEFT, pix2=a, land=False, once=True, keep=False, right=False, last=orveny.WAIT + orveny.TEAR)
    assert _ink(engine.image(ZONE, [SimpleNamespace(**dict(gone, clock=1.2, part=.6, left=True))]), ZONE) > 0
    assert _ink(engine.image(ZONE, [SimpleNamespace(**dict(gone, clock=9., part=1., left=False))]), ZONE) == 0
    assert QSize(engine.size) == ZONE.size()
