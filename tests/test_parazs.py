"""A Parázs: másolás, áthelyezés, csomagolás, törlés, a színe és a kipróbálás (parazs.py)."""
import os
import random
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import QWidget

from kapocs import forgoszel, parazs, porszallas, szelfujas
from kapocs.fajlikonok import document_icon
from kapocs.szelfujas import Kep
from test_orveny import DOWN, LEFT, RIGHT, ZONE, Kartya, _ink, _sample
from test_porszallas import _zip, panels  # noqa: F401
from test_szelfujas import _fill, _wait
from test_villam import _quiet, _views

pytestmark = pytest.mark.usefixtures("app")                 # az ikonok rajzolásához kell


@pytest.fixture
def card(monkeypatch):
    """Úgy, mintha volna videokártya."""
    Kartya.broken, Kartya.seen = False, []
    monkeypatch.setattr(parazs, "ParazsGep", Kartya)
    monkeypatch.setattr(parazs, "_USABLE", [True])
    monkeypatch.setattr(parazs.ParazsKep, "__init__", lambda self, _on: self.__dict__.update(on=True, engine=None, picture=None))
    return Kartya


@pytest.fixture
def fast(monkeypatch):
    for name, value in (("BRIEF", .5), ("BURN", .5), ("TRIP", .3), ("COOL", .3), ("END", .9), ("GIVE", .6), ("CLEAR", .4), ("IGNITE", .1)):
        monkeypatch.setattr(parazs, name, value)
    monkeypatch.setattr(parazs.ParazsTorles, "NOTE", .3)
    monkeypatch.setattr(parazs.Parazs, "CLEAR", .4)
    monkeypatch.setattr(porszallas, "WAIT", 0)


@pytest.fixture
def ember(panels, card, fast, shared_ctrl):  # noqa: F811
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, "ember")
    yield panels
    page = panels[0]
    page.dust.finished()
    for run in list(page.dust.runs):
        run.stop()
    shared_ctrl.settings.remove(porszallas.STYLE_KEY)


def _start(app, ember, move, name="uj.iso"):
    """Egy félig kész hosszú művelet: (page, other, forrás, cél, a látvány)."""
    page, other, left, right, _sounds = ember
    source, target = f"{left}/a.txt", f"{right}/{name}"
    page.dust.launched([source], right, move)
    _fill(right, [name])
    assert _wait(app, lambda: other.model.index(target).isValid())
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=40, src=source, move=move))
    stream = page.dust.stream
    assert type(stream) is parazs.Parazs and _wait(app, lambda: stream.isVisible() and stream.shown > .35)
    return page, other, source, target, stream


def _pix(name="pdf", box=LEFT):
    return Kep.from_icon(document_icon(name), box, 1.0).pix


def _alive(item, now):
    """Az élő szikrák sorai."""
    rows = [item.sparks[i:i + 16] for i in range(0, len(item.sparks), 16)]
    return [row for row in rows if row[10] > 0 and 0 <= now - row[8] < row[9]]


# --- az égés
@pytest.mark.parametrize("flip", [False, True])
def test_a_perem_a_haladast_mutatja(flip):
    """Ahol part rész kész, ott az ikonnak éppen ennyi része égett el; alulról, a cél felől indul."""
    shape = parazs.Alak(_pix(), False, 0, flip, False)
    whens, count = [one[0] for one in shape.cells], len(shape.cells)
    levels = [shape.level(i / 40) for i in range(41)]
    assert levels == sorted(levels) and levels[0] < whens[0] and levels[-1] > whens[-1]
    for part in (.25, .5, .75):
        assert abs(sum(when < shape.level(part) for when in whens) / count - part) < .12
    first, last = shape.cells[:count // 5], shape.cells[-count // 5:]
    assert sum(y for _, _, y in first) / len(first) > sum(y for _, _, y in last) / len(last) + .25
    left, right = (sum(x for _, x, _ in some) / len(some) for some in (last, first))
    assert (left < right) is not flip
    rnd = random.Random(4)
    assert all(-.05 <= q <= 1.05 for part in (0, .5, 1) for _ in range(50) for q in shape.front(rnd, part))


def test_masolaskor_csak_a_szele_parazslik():
    shape = parazs.Alak(_pix(), False, 0, False, True)
    side = parazs.FINE
    assert len(shape.depth) == side * side and max(shape.depth) == 0 and -.55 < min(shape.depth) < -.2
    alpha = parazs._alpha(_pix(), side)
    assert shape.rim and all(alpha[int(y * side) * side + int(x * side)] > 127 for x, y in shape.rim)
    assert shape.edge(random.Random(1)) in shape.rim


def test_a_melyseg_a_legkozelebbi_szeltol_szamit():
    alpha = [255 if 2 <= x < 10 and 3 <= y < 9 else 0 for y in range(12) for x in range(12)]
    out = parazs.depth(alpha, 12)
    assert out[0] == 0 and out[12 * 3 + 2] == pytest.approx(-.5 / 12) and out[12 * 5 + 5] == pytest.approx(-2.5 / 12)


@pytest.mark.parametrize("keep", [False, True])
@pytest.mark.parametrize("src, dst", [(LEFT, RIGHT), (RIGHT, LEFT), (LEFT, DOWN), (LEFT, LEFT.translated(90, 0)), (None, RIGHT), (LEFT, None)])
def test_a_szikrak_a_masik_fajlhoz_ernek(src, dst, keep):
    if keep and (src is None or dst is None):
        pytest.skip("nincs mit megtartani")
    scene, pix = parazs.Jelenet(3, keep), _pix()
    item = None
    for i in range(120):
        item = scene.step(i / 60, (src, pix) if src else None, (dst, pix) if dst else None, i / 180)
    live = _alive(item, item.now)
    across = [row for row in live if row[12] < .5]
    assert len(live) > 200 and bool(across) is (dst is not None)
    if dst is not None:
        around = dst.translated(-dst.topLeft()).adjusted(-3, -3, 3, 3)
        assert all(around.contains(round(row[6]), round(row[7])) for row in across)
        assert (item.goal.x(), item.goal.y()) == (dst.x(), dst.y())
    home = src or dst
    assert (item.home.x(), item.home.y()) == (home.x(), home.y()) and item.road.region().contains(home.center())


def test_az_uj_fajl_a_szikrak_utan_epul():
    scene, pix, seen = parazs.Jelenet(1, False), _pix(), {}
    for i in range(round(60 * (3 + parazs.END))):
        t = i / 60
        item = scene.step(t, (LEFT, pix), (RIGHT, pix), min(1., t / 3), t - 3 if t >= 3 else -1.)
        seen[i] = scene.now.coming, [(icon.mode, round(icon.heat, 3)) for icon in item.icons]
    late = round(60 * parazs.TRIP)
    assert seen[late - 5][0] == 0 and [mode for mode, _ in seen[late - 5][1]] == [0]
    assert seen[120][0] == pytest.approx((2 - parazs.TRIP) / 3, abs=.02)
    assert seen[180 + late + 2][0] == 1
    assert dict(seen[max(seen)][1])[1] == 0                                         # a végén már nem izzik
    assert not _alive(item, item.now)


def test_nagyon_hosszu_muveletnel_is_megy():
    """A videokártya órája időnként elölről kezdi: a szikrák ettől nem maradhatnak el."""
    scene, pix = parazs.Jelenet(1, True), _pix()
    scene.t = scene.last = 5 * parazs.PERIOD - .5
    for i in range(60):
        item = scene.step(5 * parazs.PERIOD - .5 + i / 60, (LEFT, pix), (RIGHT, pix), .5)
    assert 0 <= item.now < 1 and sum(row[8] > item.now for row in (item.sparks[n:n + 16] for n in range(0, len(item.sparks), 16))) > 100
    assert all(abs(k * parazs.PERIOD / 6.283185307179586 - round(k * parazs.PERIOD / 6.283185307179586)) < 1e-6
               for k in (2.1, 5.3, 11, 2.5, 6.1, 12, 31, 17))


def test_ures_ikonnal_sem_akad_el():
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    for keep in (False, True):
        scene = parazs.Jelenet(1, keep)
        for i in range(40):
            scene.step(i / 10, (LEFT, pix), (RIGHT, pix), min(1., i / 20), i / 10 - 2.2 if i > 22 else -1.)


def test_szunetben_minden_all():
    scene, pix = parazs.Jelenet(1, False), _pix()
    for i in range(60):
        item = scene.step(i / 60, (LEFT, pix), (RIGHT, pix), .3)
    before = item.sparks[:]
    for _ in range(20):
        item = scene.step(59 / 60, (LEFT, pix), (RIGHT, pix), .3, flow=False)
    assert item.sparks == before and item.dt == 0


# --- a színe
def test_szinek():
    assert parazs.Jelenet(1, False).tints == [parazs.AMBER]
    keys = [key for key, _label, _shades in porszallas.EMBER_COLORS]
    labels = [label for _key, label, _shades in porszallas.EMBER_COLORS]
    assert keys[0] == "glow" and "rainbow" in keys and len(set(labels)) == len(labels) and porszallas.tones("glow") == ()
    for key, _label, shades in porszallas.EMBER_COLORS[1:]:
        tints = parazs.Jelenet(1, False, shades=shades).tints
        assert len(tints) == (8 if key == "rainbow" else 1) and all(max(one) == 1 for one in tints)
    scene, pix = parazs.Jelenet(1, False, shades=porszallas.tones("rainbow")), _pix()
    for i in range(60):
        item = scene.step(i / 60, (LEFT, pix), (RIGHT, pix), i / 120)
    assert {row[13] for row in _alive(item, item.now)} == set(range(8))             # minden szikra más színű


# --- melyik látvány megy
def test_videokartya_nelkul_a_forgoszel_megy(monkeypatch):
    monkeypatch.setattr(parazs, "_USABLE", [False])
    assert porszallas.whirl_of("ember") is forgoszel and porszallas.color_key("ember") == porszallas.COLOR_KEY
    monkeypatch.setattr(parazs, "_USABLE", [True])
    assert porszallas.whirl_of("ember") is parazs and porszallas.color_key("ember") == porszallas.EMBER_KEY
    assert ("ember", "Parázs") in porszallas.STYLES


# --- hosszú műveletek
@pytest.mark.parametrize("move", [False, True])
@pytest.mark.parametrize("look", ["icons", "details"])
def test_hosszu_masolas_es_athelyezes(app, ember, card, move, look):
    for one in ember[:2]:
        one.set_mode(look)
    page, other, source, target, stream = _start(app, ember, move)
    assert page.view.bare == {source} and other.view.bare == {target}              # a két ikont most a parázs rétege rajzolja
    assert not page.view.grab().isNull() and not stream.grab().isNull()
    scene, = stream.scenes
    assert type(scene) is parazs.Jelenet and scene.keep is not move and .3 < scene.now.shown < .45
    assert _wait(app, lambda: [icon.mode for icon in card.seen[-1][0].icons] == [0 if move else 2, 1])
    if move:
        os.remove(source)
    page.dust.placed([(source, target)], move)
    assert stream.ending and page.dust.stream is None and not page.dust.runs       # nem kezdi elölről
    assert _wait(app, lambda: stream.given or stream._closed) and not other.view.bare
    assert _wait(app, lambda: _quiet(page))


@pytest.mark.parametrize("move", [False, True])
def test_hamar_kesz_muveletnel_is_vegigmegy(app, ember, monkeypatch, move):
    """A másolás egy pillanat alatt kész, a látvány akkor is SEEN ideig tart."""
    page, other, left, right, _sounds = ember
    monkeypatch.setattr(porszallas, "SEEN", 3.)
    source, target = f"{left}/a.txt", f"{right}/uj.iso"
    page.dust.launched([source], right, move)
    _fill(right, ["uj.iso"])
    assert _wait(app, lambda: other.model.index(target).isValid())
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=30, src=source, move=move))
    stream = page.dust.stream
    assert type(stream) is parazs.Parazs and _wait(app, lambda: stream.isVisible() and stream.lit > .3)
    begin = time.monotonic() - stream.lit
    if move:
        os.remove(source)
    page.dust.placed([(source, target)], move)
    assert stream.ending and stream.shown < .5 and not page.dust.runs and (page.view.held is not None) is move
    assert _wait(app, lambda: _quiet(page)) and page.view.held is None
    assert 2.5 < time.monotonic() - begin < 4.5


def test_megszakitva_azonnal_minden_rendes(app, ember):
    page, *_rest = _start(app, ember, True)
    page.dust.finished()
    assert _quiet(page)


def test_ha_kozben_elmegy_a_videokartya(app, ember, card):
    page, _other, source, target, stream = _start(app, ember, True)
    card.broken = True
    assert _wait(app, lambda: stream._closed) and not page.view.leaving and page.dust.stream is None
    assert not any(view.bare for view in _views(page)) and porszallas.whirl_of("ember") is forgoszel
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=60, src=source, move=True))
    assert type(page.dust.stream) is forgoszel.Forgoszel                            # onnantól ez viszi tovább
    _wait(app, lambda: False, .1)
    page.dust.placed([(source, target)], True)
    assert _wait(app, lambda: _quiet(page))


# --- rövid műveletek
@pytest.mark.parametrize("move", [False, True])
def test_rovid_masolas_es_athelyezes(app, ember, card, move, monkeypatch):
    page, _other, left, right, sounds = ember
    monkeypatch.setattr(porszallas, "WAIT", 5)
    page._transfer_to([f"{left}/a.txt", f"{left}/c.pdf"], right, move)
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert all(type(item) is parazs.ParazsSzallo and item.many == 2 for item in run.items)
    assert page.view.bare == (frozenset() if move else {f"{left}/a.txt", f"{left}/c.pdf"})          # másoláskor az eredeti is a rétegé
    assert _wait(app, lambda: card.seen) and len(card.seen[-1]) == 2
    assert _wait(app, lambda: _quiet(page)) and len(sounds) == 1
    assert os.path.exists(f"{right}/c.pdf") and os.path.exists(f"{left}/c.pdf") is not move


def test_rovid_muveletnel_is_atveszi_a_cso(app, ember, card, monkeypatch):
    page, _other, left, right, _sounds = ember
    monkeypatch.setattr(porszallas, "WAIT", 5)
    card.broken = True
    page._transfer_to([f"{left}/a.txt"], right, False)
    assert _wait(app, lambda: page.dust.runs) and _wait(app, lambda: _quiet(page)) and os.path.exists(f"{right}/a.txt")


def test_legalabb_ot_masodpercig_latszik():
    assert porszallas.LONG * parazs.ParazsSzallo.PACE >= porszallas.SEEN and parazs.BURN + parazs.CLEAR + parazs.ParazsTorles.NOTE >= porszallas.SEEN


def test_rovid_csomagolas_es_kicsomagolas(app, ember, monkeypatch):
    page, _other, left, _right, _sounds = ember
    monkeypatch.setattr(porszallas, "WAIT", 5)
    page.ops.compress([f"{left}/a.txt", f"{left}/b.txt"], f"{left}/csomag.zip", "zip")
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert type(run) is parazs.Csomagolo and run.sources == [f"{left}/a.txt", f"{left}/b.txt"]
    assert _wait(app, lambda: run.isVisible() and len(run.scenes) == 2) and [one.main for one in run.scenes] == [True, False]
    assert _wait(app, lambda: _quiet(page), 12)
    _zip(f"{left}/kepek.zip", ["egy.txt"])
    page.ops.extract([f"{left}/kepek.zip"], left, True)
    assert _wait(app, lambda: page.dust.runs) and type(page.dust.runs[0]) is parazs.Csomagolo
    assert _wait(app, lambda: _quiet(page), 12) and os.listdir(f"{left}/kepek") == ["egy.txt"]


# --- törlés
@pytest.mark.parametrize("usable, kind", [(True, parazs.ParazsTorles), (False, forgoszel.ForgoszelTorles)])
def test_torles(app, card, fast, monkeypatch, usable, kind):
    monkeypatch.setattr(parazs, "_USABLE", [usable])
    window, done = QWidget(), []
    window.resize(900, 600)
    window.show()
    ctrl = SimpleNamespace(settings=SimpleNamespace(value=lambda key, default=None: "ember" if key == porszallas.STYLE_KEY else default))
    try:
        effect = szelfujas.play_break(ctrl, window, [_sample(window)], False, QRect(0, 0, 900, 500))
        assert type(effect) is kind
        effect.finished.connect(lambda: done.append(1))
        effect.settled.connect(lambda: done.append(0))
        assert window.rect().contains(effect.geometry()) and not effect.grab().isNull()
        if usable:
            assert _wait(app, lambda: done == [0, 1]) and card.seen
            assert all([icon.mode for icon in item.icons] == [0] for items in card.seen for item in items)       # nincs új fájl
        else:
            effect.stop()
            assert done == [1]
    finally:
        window.close()


def test_torles_a_listabol(app, ember, shared_ctrl):
    page, _other, left, _right, _sounds = ember
    shot = szelfujas.list_break(shared_ctrl, page.view, [f"{left}/a.txt", f"{left}/c.pdf"])
    for name in ("a.txt", "c.pdf"):
        os.remove(f"{left}/{name}")
    effect = shot.play(False)
    assert type(effect) is parazs.ParazsTorles and len(effect.scenes) == 2
    done = []
    effect.finished.connect(lambda: done.append(1))
    assert _wait(app, lambda: done) and _wait(app, lambda: _quiet(page))


# --- a Beállítások
def test_kiprobalas_a_beallitasokban(app, shared_ctrl, card, fast, monkeypatch):
    keys = (porszallas.STYLE_KEY, porszallas.COLOR_KEY, porszallas.BOLT_KEY, porszallas.EMBER_KEY, "opt/move_dust", "opt/glass_break",
            "opt/glass_break_sound")
    monkeypatch.setattr(porszallas, "LONG", .6)
    monkeypatch.setattr(porszallas, "BORN", .5)
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    boxes = form.dust_color, form.bolt_color, form.ember_color
    try:
        form.glass_break_sound.setChecked(False)
        assert form.ember_color.currentData() == "glow"
        for style, own in (("tube", 0), ("vortex", 0), ("ember", 2)):
            form.dust_style.setCurrentIndex(form.dust_style.findData(style))
            if style != "vortex":
                assert [box.isEnabled() for box in boxes] == [n == own for n in range(3)]                            # mindig egy él
        form.dust_color.setCurrentIndex(form.dust_color.findData("gold"))
        form.ember_color.setCurrentIndex(form.ember_color.findData("turquoise"))
        tints = parazs.Jelenet(1, False, shades=porszallas.tones("turquoise")).tints
        for button, kind in ((form.copy_try, "PROBA"), (form.move_try, "PROBA"), (form.pack_try, "PROBA"), (form.break_try, "TORLES")):
            button.click()
            effect, done = form._demo_effect, []
            assert type(effect) is getattr(parazs, kind) and effect.isVisible() and not effect.grab().isNull()
            assert _wait(app, lambda: card.seen) and all(item.tints == tints for item in card.seen[-1])             # mentés előtt is
            card.seen.clear()
            if kind == "PROBA":
                assert len(effect.items) == (3 if button is form.pack_try else 1) and [one.main for one in effect.items].count(True) == 1
            effect.finished.connect(lambda: done.append(1))
            assert _wait(app, lambda: done == [1])
        form.accept()
        assert porszallas.dust_style(shared_ctrl) == "ember" and porszallas.chosen(shared_ctrl) == porszallas.tones("turquoise")
        monkeypatch.setattr(parazs, "_USABLE", [False])                             # helyette homok megy: a homok színével
        assert porszallas.chosen(shared_ctrl) == porszallas.tones("gold")
    finally:
        for key in keys:
            shared_ctrl.settings.remove(key)


def test_egyeni_szin(app, shared_ctrl, card, monkeypatch):
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, "ember")
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    box, answers = form.ember_color, ["", "#204060"]
    monkeypatch.setattr(form, "_ask_color", lambda start, title: answers.pop(0))
    try:
        for want in ("glow", "#204060"):                                            # előbb mégse, aztán egy sötét szín
            box.setCurrentIndex(box.count() - 1)
            box.activated.emit(box.count() - 1)
            assert box.currentData() == want
        form.accept()
        assert porszallas.chosen(shared_ctrl)[0] == "#204060"
        assert not any(str(shared_ctrl.settings.value(key, "")).startswith("#") for key in (porszallas.COLOR_KEY, porszallas.BOLT_KEY))
    finally:
        for key in (porszallas.STYLE_KEY, porszallas.COLOR_KEY, porszallas.BOLT_KEY, porszallas.EMBER_KEY):
            shared_ctrl.settings.remove(key)


# --- a valódi kép
class OpenGL(parazs.ParazsGep):
    require_hardware = False


@pytest.fixture
def engine(app):
    try:
        one = OpenGL()
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"nincs OpenGL: {error}")
    yield one
    one.close()


@pytest.mark.parametrize("keep", [False, True])
@pytest.mark.parametrize("src, dst", [(LEFT, RIGHT), (RIGHT, LEFT), (None, RIGHT)])
def test_a_parazs_a_videokartyan(engine, src, dst, keep):
    pix = _pix()
    scene, seen = parazs.Jelenet(3, keep), {}
    ends, end = (((src, pix) if src else None), (dst, pix)), 1.5 + parazs.GIVE
    for i in range(round(60 * (end + .2))):
        t = i / 60
        item = scene.step(t, *ends, max(0., min(1., (t - .2) / 1.3)), t - 1.5 if t > 1.5 else -1.)
        image = engine.image(ZONE, [item])
        if i in (1, 90, round(60 * (end + .2)) - 1):
            assert image.size() == ZONE.size() and image.format() == QImage.Format.Format_ARGB32_Premultiplied
            seen[len(seen)] = image
    plain, first, middle, last = pix.toImage(), *(seen[n] for n in range(3))
    assert _ink(middle, ZONE) > 1.4 * _ink(first, ZONE)
    for image, box in ((first, src), (last, dst), (last, src if keep else None)):                                    # az ép ikon az eredeti
        if box is not None:
            spots = [(x, y) for x in range(8, 72, 6) for y in range(8, 72, 6) if plain.pixelColor(x, y).alpha() == 255]
            far = [max(abs(a - b) for a, b in zip(plain.pixelColor(x, y).getRgb(), image.pixelColor(box.x() + x, box.y() + y).getRgb()))
                   for x, y in spots]
            assert spots and sum(far) / len(far) < 6
    if src is not None and not keep:
        assert _ink(last, src) < .02 * _ink(first, src)                             # elégett, nem maradt semmi


def test_szivarvanynal_sincs_hibas_szin(engine):
    """A színek határán a kerekítés miatt egyszer elromlott a kép: minden zöld lett."""
    pix, scene = _pix(), parazs.Jelenet(3, False, shades=porszallas.tones("rainbow"))
    for i in range(80):
        image = engine.image(ZONE, [scene.step(i / 60, (LEFT, pix), (RIGHT, pix), i / 130)])
    colors = [image.pixelColor(x, y) for x in range(100, 760, 3) for y in range(0, 200, 3)]
    colors = [c for c in colors if c.alpha() > 120]
    assert len(colors) > 60
    for part in ("red", "green", "blue"):
        assert sum(getattr(c, part)() == max(c.getRgb()[:3]) for c in colors) > .08 * len(colors)


def test_ha_atmeretezik_kozben(engine):
    pix, scene = _pix(), parazs.Jelenet(3, False)
    for i in range(50):
        zone = ZONE if i < 25 else ZONE.adjusted(0, 0, -100, -40)
        image = engine.image(zone, [scene.step(i / 60, (LEFT, pix), (RIGHT, pix), i / 100)])
        assert image.size() == zone.size()
