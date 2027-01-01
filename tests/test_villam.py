"""A Villám: másolás, áthelyezés, csomagolás, törlés és a kipróbálás (villam.py)."""
import os
import random
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import QWidget

from kapocs import forgoszel, porszallas, szelfujas, villam
from kapocs.fajlikonok import document_icon
from kapocs.szelfujas import Kep
from test_orveny import DOWN, LEFT, RIGHT, ZONE, Kartya, _calm, _ink, _sample
from test_porszallas import _zip, panels  # noqa: F401
from test_szelfujas import _fill, _wait

pytestmark = pytest.mark.usefixtures("app")                 # az ikonok rajzolásához kell


@pytest.fixture
def card(monkeypatch):
    """Úgy, mintha volna videokártya."""
    Kartya.broken, Kartya.seen = False, []
    monkeypatch.setattr(villam, "VillamGep", Kartya)
    monkeypatch.setattr(villam, "_USABLE", [True])
    monkeypatch.setattr(villam.VillamKep, "__init__", lambda self, _on: self.__dict__.update(on=True, engine=None, picture=None))
    return Kartya


@pytest.fixture
def fast(monkeypatch):
    for name, value in (("BRIEF", .4), ("CRUMBLE", .4), ("END", .9), ("GIVE", .5), ("CLEAR", .4), ("STRIKE", .3)):
        monkeypatch.setattr(villam, name, value)
    monkeypatch.setattr(villam.VillamTorles, "NOTE", .3)
    monkeypatch.setattr(villam.Villam, "CLEAR", .4)
    monkeypatch.setattr(porszallas, "WAIT", 0)


@pytest.fixture
def bolt(panels, card, fast, shared_ctrl):  # noqa: F811
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, "bolt")
    yield panels
    page = panels[0]
    page.dust.finished()
    for run in list(page.dust.runs):
        run.stop()
    shared_ctrl.settings.remove(porszallas.STYLE_KEY)


def _views(page):
    return [view for one in (page, page.second) for view in (one.icons, one.tree)]


def _quiet(page):
    """Semmi nem maradt a képernyőn, minden ikont megint a nézet rajzol, és semmi nincs a helyén tartva."""
    return _calm(page) and all(not view.bare and getattr(view, "held", None) is None for view in _views(page))


def _start(app, bolt, move, name="uj.iso"):
    """Egy félig kész hosszú művelet: (page, other, forrás, cél, a látvány)."""
    page, other, left, right, _sounds = bolt
    source, target = f"{left}/a.txt", f"{right}/{name}"
    page.dust.launched([source], right, move)
    _fill(right, [name])
    assert _wait(app, lambda: other.model.index(target).isValid())
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=40, src=source, move=move))
    stream = page.dust.stream
    assert type(stream) is villam.Villam and _wait(app, lambda: stream.isVisible() and stream.shown > .35)
    return page, other, source, target, stream


# --- a villám alakja
@pytest.mark.parametrize("src, dst", [(LEFT, RIGHT), (RIGHT, LEFT), (LEFT, DOWN), (LEFT, LEFT.translated(0, 200)), (None, RIGHT)])
def test_a_ket_fajlt_koti_ossze(src, dst):
    pix = Kep.from_icon(document_icon("pdf"), dst, 1.0).pix
    f = villam.ends((src, pix) if src else None, (dst, pix))
    first, last = f.road.points[0], f.road.points[3]
    assert dst.contains(last.toPoint()) and (src is None or src.contains(first.toPoint()))
    assert f.road.region().contains(dst.center()) and f.road.length > 20


def test_a_foag_vegig_vastag_a_mellekagak_folyamatosan_vekonyodnak():
    pix = Kep.from_icon(document_icon("pdf"), LEFT, 1.0).pix
    road = villam.ends((LEFT, pix), (RIGHT, pix)).road
    one, thick = villam.Csapas(random.Random(4), road, 0.), villam.THICK * road.u
    main = [seg for seg in one.segs if seg[6] == 0 and seg[9] > .28 * road.u]
    assert main[0][4] == 0 and abs(main[-1][5] - road.length) < .01
    assert all(.85 * thick < w < 1.15 * thick for seg in main for w in seg[7:9])
    for seed in range(20):
        limbs = villam.branch(random.Random(seed), .5, 90., 80., 2., 1.)
        assert all(w1 < w0 <= 2. and gone > 0 for _ax, _ay, _bx, _by, gone, w0, w1, _k0, _k1 in limbs)
        assert min(seg[6] for seg in limbs) < .3


def test_gorgeteskor_ugyanaz_a_villam_megy_a_fajlokkal():
    pix = Kep.from_icon(document_icon("pdf"), LEFT, 1.0).pix
    scene = villam.Jelenet(3, True)
    for i in range(40):
        scene.step(i / 60, (LEFT, pix), (RIGHT, pix), .3)
    bolt, = scene.bolts
    before = bolt.segs
    scene.step(.67, (LEFT.translated(0, -30), pix), (RIGHT.translated(0, -30), pix), .3)
    assert scene.bolts == [bolt] and len(bolt.segs) == len(before)
    assert all(abs(new[1] - old[1] + 30) < .5 and abs(new[0] - old[0]) < .5 for new, old in zip(bolt.segs, before))


def test_az_ikon_fentrol_fogy_es_lentrol_epul():
    pix = Kep.from_icon(document_icon("pdf"), LEFT, 1.0).pix

    def halves(body):
        image, w, h = body.shape.toImage(), body.w, body.h
        return _ink(image, QRect(0, 0, w, h // 2)), _ink(image, QRect(0, h // 2, w, h // 2))
    full = _ink(pix.toImage(), pix.rect())
    old, new = villam.Morzsa(pix, True, 1), villam.Morzsa(pix, False, -1)
    assert sum(halves(old)) == full and sum(halves(new)) == 0
    for body in (old, new):
        body.set(.5)
        top, bottom = halves(body)
        assert top < .35 * bottom
        assert body.y0 <= body.edge(.5) <= body.y1
    old.set(1)
    new.set(1)
    assert sum(halves(old)) < .02 * full and sum(halves(new)) == full
    old.set(0)
    assert sum(halves(old)) == full                                                # a visszaépült eredeti hajszálra ugyanaz


def test_ures_ikonnal_sem_akad_el():
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    scene = villam.Jelenet(1, False)
    for i in range(30):
        item = scene.step(i / 10, (LEFT, pix), (RIGHT, pix), min(1., i / 20), i / 10 - 2.2 if i > 22 else -1.)
    assert item.segs is not None and len(item.dust) == 12 * villam.GRAINS


@pytest.mark.parametrize("keep", [False, True])
def test_mindket_fajl_folott_ugyanolyan_fenyszalak(keep):
    pix = Kep.from_icon(document_icon("pdf"), LEFT, 1.0).pix
    scene = villam.Jelenet(5, keep)
    for i in range(120):
        scene.step(i / 60, (LEFT, pix), (RIGHT, pix), i / 160)
    (left, twist), (right, other) = scene.now.swirl1, scene.now.swirl2
    assert twist == pytest.approx(other, abs=.03) and left[2] == pytest.approx(right[2]) and twist[3] > .95
    assert abs(left[0] - LEFT.center().x()) < 6 and abs(right[0] - RIGHT.center().x()) < 6


# --- melyik látvány megy
def test_videokartya_nelkul_a_forgoszel_megy(monkeypatch):
    monkeypatch.setattr(villam, "_USABLE", [False])
    assert porszallas.whirl_of("bolt") is forgoszel
    monkeypatch.setattr(villam, "_USABLE", [True])
    assert porszallas.whirl_of("bolt") is villam


def test_a_videokartyat_csak_egyszer_keresi(monkeypatch):
    tries = []

    def missing(*_):
        tries.append(1)
        raise RuntimeError("nincs OpenGL")
    monkeypatch.setattr(villam, "VillamGep", missing)
    monkeypatch.setattr(villam, "_USABLE", [])
    assert not villam.usable() and not villam.usable() and len(tries) == 1


# --- hosszú műveletek
@pytest.mark.parametrize("move", [False, True])
@pytest.mark.parametrize("look", ["icons", "details"])
def test_hosszu_masolas_es_athelyezes(app, bolt, card, move, look):
    for one in bolt[:2]:
        one.set_mode(look)
    page, other, source, target, stream = _start(app, bolt, move)
    assert page.view.bare == {source} and other.view.bare == {target}              # a két ikont most a villám rétege rajzolja
    assert not page.view.grab().isNull() and not stream.grab().isNull()
    scene, = stream.scenes
    assert scene.keep is not move and .3 < scene.now.shown < .45 and scene.now.left and scene.now.right
    if move:
        os.remove(source)
    page.dust.placed([(source, target)], move)
    assert stream.ending and page.dust.stream is None and not page.dust.runs       # nem kezdi elölről
    assert _wait(app, lambda: stream.given or stream._closed) and not other.view.bare
    assert _wait(app, lambda: _quiet(page))


def test_athelyezeskor_a_szomszed_megvarja_a_szikrakat(app, bolt):
    page, _other, left, _right, _sounds = bolt
    _page, other, source, target, stream = _start(app, bolt, True)
    view, neighbour = page.view, f"{left}/b.txt"
    if not hasattr(view, "places"):
        pytest.skip("ebben a nézetben nincs mit megtartani")

    def spot():
        return view.visualRect(page.model.index(neighbour)).topLeft()
    before = spot()
    os.remove(source)
    page.dust.placed([(source, target)], True)
    assert view.held is not None
    assert _wait(app, lambda: not page.model.index(source).isValid())
    seen = []
    assert _wait(app, lambda: seen.append((stream.t - stream.halt, spot())) or view.held is None)
    assert all(at == before for since, at in seen if since < villam.CLEAR - .1)
    assert _wait(app, lambda: _quiet(page)) and _wait(app, lambda: spot() != before)               # aztán mégis odacsúszik


@pytest.mark.parametrize("move", [False, True])
def test_hamar_kesz_muveletnel_is_vegigmegy(app, bolt, monkeypatch, move):
    """A másolás egy pillanat alatt kész, a látvány akkor is SEEN ideig tart."""
    page, other, left, right, _sounds = bolt
    monkeypatch.setattr(porszallas, "SEEN", 3.)
    source, target = f"{left}/a.txt", f"{right}/uj.iso"
    page.dust.launched([source], right, move)
    _fill(right, ["uj.iso"])
    assert _wait(app, lambda: other.model.index(target).isValid())
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=30, src=source, move=move))
    stream = page.dust.stream
    assert type(stream) is villam.Villam and _wait(app, lambda: stream.isVisible() and stream.lit > .3)
    begin = time.monotonic() - stream.lit
    if move:
        os.remove(source)
    page.dust.placed([(source, target)], move)
    assert stream.ending and stream.shown < .5 and not page.dust.runs and (page.view.held is not None) is move
    assert _wait(app, lambda: _quiet(page)) and page.view.held is None
    assert 2.5 < time.monotonic() - begin < 4.5


def test_megszakitva_azonnal_minden_rendes(app, bolt):
    page, *_rest = _start(app, bolt, True)
    page.dust.finished()
    assert _quiet(page)


def test_ha_kozben_elmegy_a_videokartya(app, bolt, card):
    page, _other, source, target, stream = _start(app, bolt, True)
    card.broken = True
    assert _wait(app, lambda: stream._closed) and not page.view.leaving and page.dust.stream is None
    assert not any(view.bare for view in _views(page)) and porszallas.whirl_of("bolt") is forgoszel
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=60, src=source, move=True))
    assert type(page.dust.stream) is forgoszel.Forgoszel                            # onnantól ez viszi tovább
    _wait(app, lambda: False, .1)
    page.dust.placed([(source, target)], True)
    assert _wait(app, lambda: _quiet(page))


def test_ismeretlen_helyrol_a_levegobol_csap_le(app, bolt, card):
    page, other, _left, right, _sounds = bolt
    page.dust.launched(["/nincs/ilyen/a.txt"], right, False)
    _fill(right, ["uj.iso"])
    assert _wait(app, lambda: other.model.index(f"{right}/uj.iso").isValid())
    page.dust.progress(dict(item=f"{right}/uj.iso", item_start=0, item_total=100, done=30, src="/nincs/ilyen/a.txt", move=False))
    stream = page.dust.stream
    assert type(stream) is villam.Villam and _wait(app, lambda: card.seen)
    assert stream.scenes[0].now.here is None and stream.scenes[0].now.road is not None
    page.dust.placed([("/nincs/ilyen/a.txt", f"{right}/uj.iso")], False)
    assert _wait(app, lambda: _quiet(page))


# --- rövid műveletek
@pytest.mark.parametrize("move", [False, True])
def test_rovid_masolas_es_athelyezes(app, bolt, card, move, monkeypatch):
    page, _other, left, right, sounds = bolt
    monkeypatch.setattr(porszallas, "WAIT", 5)
    page._transfer_to([f"{left}/a.txt", f"{left}/c.pdf"], right, move)
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert all(type(item) is villam.VillamSzallo and item.many == 2 for item in run.items)
    assert page.view.bare == (frozenset() if move else {f"{left}/a.txt", f"{left}/c.pdf"})          # másoláskor az eredeti is a rétegé
    assert _wait(app, lambda: card.seen) and len(card.seen[-1]) == 2
    assert _wait(app, lambda: _quiet(page)) and len(sounds) == 1
    assert os.path.exists(f"{right}/c.pdf") and os.path.exists(f"{left}/c.pdf") is not move


def test_rovid_muveletnel_is_atveszi_a_cso(app, bolt, card, monkeypatch):
    page, _other, left, right, _sounds = bolt
    monkeypatch.setattr(porszallas, "WAIT", 5)
    card.broken = True
    page._transfer_to([f"{left}/a.txt"], right, False)
    assert _wait(app, lambda: page.dust.runs) and _wait(app, lambda: _quiet(page)) and os.path.exists(f"{right}/a.txt")


def test_rovid_csomagolas_es_kicsomagolas(app, bolt, monkeypatch):
    page, _other, left, _right, _sounds = bolt
    monkeypatch.setattr(porszallas, "WAIT", 5)
    page.ops.compress([f"{left}/a.txt", f"{left}/b.txt"], f"{left}/csomag.zip", "zip")
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert type(run) is villam.Csomagolo and run.sources == [f"{left}/a.txt", f"{left}/b.txt"]
    assert _wait(app, lambda: run.isVisible() and len(run.scenes) == 2) and [one.main for one in run.scenes] == [True, False]
    assert _wait(app, lambda: _quiet(page), 12)
    _zip(f"{left}/kepek.zip", ["egy.txt"])
    page.ops.extract([f"{left}/kepek.zip"], left, True)
    assert _wait(app, lambda: page.dust.runs) and type(page.dust.runs[0]) is villam.Csomagolo
    assert _wait(app, lambda: _quiet(page), 12) and os.listdir(f"{left}/kepek") == ["egy.txt"]


def test_hosszu_csomagolas(app, bolt, card):
    page, _other, left, _right, _sounds = bolt
    names = tuple(f"{left}/{n}" for n in ("a.txt", "b.txt", "c.pdf"))
    page.dust.unpacking((False, f"{left}/uj.zip", "", (left, True, 3, names)))
    _fill(left, ["uj.zip.resz"])
    assert _wait(app, lambda: page.model.index(f"{left}/uj.zip.resz").isValid())
    page.dust.percent(50)
    stream = page.dust.stream
    assert type(stream) is villam.Csomagolo and _wait(app, lambda: stream.isVisible() and stream.shown > .4)
    assert len(card.seen[-1]) == 3 and not page.view.leaving and page.view.bare == {*names, f"{left}/uj.zip.resz"}
    os.rename(f"{left}/uj.zip.resz", f"{left}/uj.zip")
    page.dust.placed([(None, f"{left}/uj.zip")], False)
    assert stream.ending and stream.target == f"{left}/uj.zip" and not page.dust.runs and f"{left}/uj.zip" in page.view.bare
    assert _wait(app, lambda: _quiet(page))


# --- törlés
@pytest.mark.parametrize("usable, kind", [(True, villam.VillamTorles), (False, forgoszel.ForgoszelTorles)])
def test_torles(app, card, fast, monkeypatch, usable, kind):
    monkeypatch.setattr(villam, "_USABLE", [usable])
    window, done = QWidget(), []
    window.resize(900, 600)
    window.show()
    ctrl = SimpleNamespace(settings=SimpleNamespace(value=lambda key, default=None: "bolt" if key == porszallas.STYLE_KEY else default))
    try:
        effect = szelfujas.play_break(ctrl, window, [_sample(window)], False, QRect(0, 0, 900, 500))
        assert type(effect) is kind
        effect.finished.connect(lambda: done.append(1))
        effect.settled.connect(lambda: done.append(0))
        assert window.rect().contains(effect.geometry()) and not effect.grab().isNull()
        if usable:
            assert _wait(app, lambda: done == [0, 1]) and card.seen
            assert all(item.road is None for items in card.seen for item in items)  # nincs másik fájl, ahová átcsapna
        else:
            effect.stop()
            assert done == [1]
    finally:
        window.close()


@pytest.mark.parametrize("place", [(400, 330), (2, 90), (815, 4), (300, 500)])
def test_torleskor_elobb_belecsap_a_villam(app, card, place):
    """Föntről lecsap, a fájl felvillan, és csak azután kezd mállani, amikor a villám már eltűnőben van."""
    window = QWidget()
    window.resize(900, 600)
    pix = Kep.from_icon(document_icon("pdf"), QRect(*place, 84, 96), 1.0)
    effect = villam.VillamTorles(window, [pix], 5)
    try:
        (scene,), (strike,) = effect.scenes, effect.strikes
        start, goal, struck = strike.road.points[0], strike.goal, villam.START + villam.DROP
        assert start.y() < goal.y() - 20 or place[1] < 20
        assert pix.rect.contains(goal.toPoint()) and effect.zone.contains(start.toPoint()) and window.rect().contains(effect.zone)
        assert strike.road.length > 1.5 * strike.u                                  # a sarokban is van honnan lecsapnia
        seen = {}
        for i in range(round(60 * (effect.clean + .1))):
            t = i / 60
            assert effect._advance(t) == (t > effect.clean)
            item = card.seen[-1][0]
            seen[i] = strike.flash, scene.now.here.laid, len(item.segs) + len(item.still)
            assert not effect.grab().isNull()
        before = [one for i, one in seen.items() if villam.START + .02 < i / 60 < struck]
        after = [one for i, one in seen.items() if struck + .02 < i / 60 < villam.STRIKE]
        assert before and all(not flash and not gone and segs for flash, gone, segs in before)                 # már jön, a fájl még ép
        assert max(flash for flash, _, _ in after) > .7 and not any(gone for _, gone, _ in after)              # becsapott, még mindig ép
        assert seen[round(60 * (villam.STRIKE + .5))][1] > 0 and seen[round(60 * (villam.STRIKE + villam.CRUMBLE))][1] == len(scene.now.here.cells)
        assert seen[round(60 * effect.clean)][0] == 0 and strike.shift.isNull()
    finally:
        effect.stop()
        window.close()


def test_torles_a_listabol(app, bolt, shared_ctrl):
    page, _other, left, _right, _sounds = bolt
    shot = szelfujas.list_break(shared_ctrl, page.view, [f"{left}/a.txt", f"{left}/c.pdf"])
    look = [villam.VillamSzallo.picture(page.view, shot.icons[p], shot.rects[p], page.window().devicePixelRatioF()).toImage()
            for p in shot.paths]
    for name in ("a.txt", "c.pdf"):
        os.remove(f"{left}/{name}")
    effect = shot.play(False)
    assert type(effect) is villam.VillamTorles and len(effect.scenes) == 2
    assert all(any(kep.pix.toImage() == one for one in look) for kep in effect.kepek)          # ugyanolyan színű, mint a listában volt
    done = []
    effect.finished.connect(lambda: done.append(1))
    assert _wait(app, lambda: done) and _wait(app, lambda: _quiet(page))


# --- a Beállítások kipróbálógombjai
def test_kiprobalas_a_beallitasokban(app, shared_ctrl, card, fast, monkeypatch):
    keys = (porszallas.STYLE_KEY, porszallas.COLOR_KEY, porszallas.BOLT_KEY, "opt/move_dust", "opt/glass_break", "opt/glass_break_sound")
    monkeypatch.setattr(porszallas, "LONG", .6)
    monkeypatch.setattr(porszallas, "BORN", .5)
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    try:
        form.glass_break_sound.setChecked(False)
        form.dust_style.setCurrentIndex(form.dust_style.findData("tube"))
        assert form.dust_color.isEnabled() and not form.bolt_color.isEnabled()
        assert form.bolt_color.currentData() == "blue"
        form.dust_style.setCurrentIndex(form.dust_style.findData("bolt"))
        assert form.dust_style.isEnabled() and not form.dust_color.isEnabled() and form.bolt_color.isEnabled()      # saját színe van
        form.dust_color.setCurrentIndex(form.dust_color.findData("rainbow"))
        form.bolt_color.setCurrentIndex(form.bolt_color.findData("ember"))
        ember = villam.colors_of(porszallas.tones("ember"))
        for button, kind in ((form.copy_try, "PROBA"), (form.move_try, "PROBA"), (form.pack_try, "PROBA"), (form.break_try, "TORLES")):
            button.click()
            effect, done = form._demo_effect, []
            assert type(effect) is getattr(villam, kind) and effect.isVisible() and not effect.grab().isNull()
            assert _wait(app, lambda: card.seen) and all(item.colors is ember for item in card.seen[-1])            # mentés előtt is
            card.seen.clear()
            if kind == "PROBA":
                assert len(effect.items) == (3 if button is form.pack_try else 1) and [one.main for one in effect.items].count(True) == 1
            effect.finished.connect(lambda: done.append(1))
            assert _wait(app, lambda: done == [1])
        form.transfer_glass.setChecked(False)
        form.move_dust.setChecked(False)
        assert form.dust_style.isEnabled()                                          # a törlésre is ez érvényes
        form.glass_break.setChecked(False)
        assert not form.dust_style.isEnabled()
        form.glass_break.setChecked(True)
        form.transfer_glass.setChecked(True)
        form.move_dust.setChecked(True)
        form.accept()
        assert porszallas.dust_style(shared_ctrl) == "bolt"
        assert porszallas.chosen(shared_ctrl) == porszallas.tones("ember")
        monkeypatch.setattr(villam, "_USABLE", [False])                             # helyette homok megy: a homok színével
        assert porszallas.chosen(shared_ctrl) == porszallas.tones("rainbow")
        monkeypatch.setattr(villam, "_USABLE", [True])
        shared_ctrl.settings.setValue(porszallas.STYLE_KEY, "tube")
        assert porszallas.chosen(shared_ctrl) == porszallas.tones("rainbow")
    finally:
        for key in keys:
            shared_ctrl.settings.remove(key)


def test_egyeni_szin(app, shared_ctrl, card, monkeypatch):
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, "bolt")
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    box, answers = form.bolt_color, ["", "#204060"]
    monkeypatch.setattr(form, "_ask_color", lambda start, title: answers.pop(0))
    try:
        for want in ("blue", "#204060"):                                            # előbb mégse, aztán egy sötét szín
            box.setCurrentIndex(box.count() - 1)
            box.activated.emit(box.count() - 1)
            assert box.currentData() == want
        form.accept()
        assert porszallas.chosen(shared_ctrl)[0] == "#204060" and not shared_ctrl.settings.value(porszallas.COLOR_KEY, "").startswith("#")
    finally:
        for key in (porszallas.STYLE_KEY, porszallas.COLOR_KEY, porszallas.BOLT_KEY):
            shared_ctrl.settings.remove(key)


def test_szinek():
    blue, dark, black = villam.colors_of(()), villam.colors_of(("#204060",)), villam.colors_of(("#000000",))
    assert not blue.tints and blue.bowls == [villam.COLD] and blue.glow(5, 5, 80, 1, (56, 128, 180)).getRgb()[:3] == (56, 128, 180)
    assert max(dark.tints[0]) == 1 and dark.tints[0][2] > dark.tints[0][1] > dark.tints[0][0]                   # a sötét szín is világít
    assert black.tints == [(1., 1., 1.)]
    for key, _label, shades in porszallas.BOLT_COLORS[1:]:
        one = villam.colors_of(shades)
        assert len(one.tints) == len(one.bowls) == (8 if key == "rainbow" else 1)
        assert all(len(bowl) == len(villam.COLD) and all(0 <= q <= 1 for tone in bowl for q in tone) for bowl in one.bowls)
        assert all(0 <= q <= 1 for x in range(-900, 2000, 70) for q in one.near(x, 300, 80., 2.))
    rainbow = villam.colors_of(porszallas.tones("rainbow"))
    assert len({tuple(round(q, 1) for q in rainbow.near(x, 300, 80., 0.)) for x in range(0, 720, 60)}) > 6


# --- a valódi kép
class OpenGL(villam.VillamGep):
    require_hardware = False


@pytest.fixture
def engine(app):
    try:
        one = OpenGL()
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"nincs OpenGL: {error}")
    yield one
    one.close()


@pytest.mark.parametrize("src, dst", [(LEFT, RIGHT), (RIGHT, LEFT), (LEFT, DOWN), (None, RIGHT)])
def test_a_villam_a_videokartyan(engine, src, dst):
    pix = Kep.from_icon(document_icon("pdf"), dst, 1.0).pix
    scene, ink = villam.Jelenet(3, False), {}
    ends = ((src, pix) if src else None), (dst, pix)
    for i in range(60 * 5):
        t = i / 60
        item = scene.step(t, *ends, min(1., t / 1.4), t - 1.5 if t > 1.5 else -1.)
        if i in (0, 60, 299):
            image = engine.image(ZONE, [item])
            assert image.size() == ZONE.size() and image.format() == QImage.Format.Format_ARGB32_Premultiplied
            ink[i] = _ink(image, ZONE), _ink(image, dst.adjusted(-10, -60, 10, 10))
    assert ink[60][0] > ink[60][1] > 10000 and ink[299][0] < .01 * ink[60][0]       # a végén nem marad semmi


def test_tobb_villam_egy_kepen(engine):
    pix = Kep.from_icon(document_icon("zip"), LEFT, 1.0).pix
    scenes = [villam.Jelenet(n, True, not n, 3) for n in range(3)]
    for i in range(50):
        items = [one.step(i / 60, (LEFT.translated(0, 150 * n), pix), (RIGHT, pix), .4) for n, one in enumerate(scenes)]
    image = engine.image(ZONE, items)
    for n in range(3):
        assert _ink(image, QRect(170, 60 + 150 * n, 60, 90)) > 1000


def test_a_nezet_semmit_nem_hagy_az_ikon_helyen(app, bolt):
    """Az ikont ilyenkor csak a villám rétege rajzolja: a nézetben a fénye és a tükröződése sem maradhat ott."""
    page, _other, left, _right, _sounds = bolt
    view, index = page.icons, page.model.index(f"{left}/c.pdf")
    delegate, icon = view.itemDelegate(), porszallas._icon(view, index)
    drawn = []
    real = delegate.under.paint_sun
    delegate.under.paint_sun = lambda p, one, *rest: drawn.append(one.cacheKey()) or real(p, one, *rest)
    try:
        view.grab()
        assert icon.cacheKey() in drawn or not delegate.under.on("fDay")
        view.bare = frozenset({f"{left}/c.pdf"})
        count = len(drawn)
        box = porszallas._icon_box(view, view.visualRect(index), icon)
        empty = view.grab(box).toImage()
        assert len(drawn) - count <= 2                                              # a másik két fájl
        view.bare = frozenset()
        assert view.grab(box).toImage() != empty
    finally:
        view.bare = frozenset()
        del delegate.under.paint_sun


@pytest.mark.parametrize("key, strong, weak", [("blue", 2, 0), ("ember", 0, 2), ("emerald", 1, 0), ("rainbow", None, None)])
def test_a_valasztott_szin_a_kepen(engine, key, strong, weak):
    pix = Kep.from_icon(document_icon("pdf"), LEFT, 1.0).pix
    scene = villam.Jelenet(3, False, shades=porszallas.tones(key))
    for i in range(70):
        item = scene.step(i / 60, (LEFT, pix), (RIGHT, pix), .5)
    image = engine.image(ZONE, [item])
    between = QRect(LEFT.right() + 40, LEFT.top() - 40, RIGHT.left() - LEFT.right() - 80, LEFT.height() + 80)
    lit = [image.pixelColor(x, y).getRgb()[:3] for x in range(between.left(), between.right(), 2) for y in range(between.top(), between.bottom(), 2)]
    lit = [one for one in lit if max(one) > 60]
    assert len(lit) > 200
    if strong is not None:
        assert sum(one[strong] for one in lit) > 1.4 * sum(one[weak] for one in lit)
    else:                                                    # az út mentén végigmegy a színeken
        assert len({max(range(3), key=one.__getitem__) for one in lit if max(one) - min(one) > 60}) == 3
