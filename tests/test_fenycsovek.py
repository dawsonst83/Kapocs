"""A Fénycsövek: másolás, áthelyezés, csomagolás, törlés, a színe és a kipróbálás (fenycsovek.py)."""
import math
import os
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import QWidget

from kapocs import fenycsovek, forgoszel, porszallas, szelfujas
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
    monkeypatch.setattr(fenycsovek, "CsovesGep", Kartya)
    monkeypatch.setattr(fenycsovek, "_USABLE", [True])
    monkeypatch.setattr(fenycsovek.CsovesKep, "__init__", lambda self, _on: self.__dict__.update(on=True, engine=None, picture=None))
    return Kartya


@pytest.fixture
def fast(monkeypatch):
    for name, value in (("BRIEF", .5), ("BURN", .5), ("END", .9), ("GIVE", .6), ("CLEAR", .4), ("FIRST", .1)):
        monkeypatch.setattr(fenycsovek, name, value)
    monkeypatch.setattr(fenycsovek.CsovesTorles, "NOTE", .3)
    monkeypatch.setattr(fenycsovek.Fenycsovek, "CLEAR", .4)
    monkeypatch.setattr(porszallas, "WAIT", 0)


@pytest.fixture
def strands(panels, card, fast, shared_ctrl):  # noqa: F811
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, "strands")
    yield panels
    page = panels[0]
    page.dust.finished()
    for run in list(page.dust.runs):
        run.stop()
    shared_ctrl.settings.remove(porszallas.STYLE_KEY)


def _start(app, strands, move, name="uj.iso"):
    """Egy félig kész hosszú művelet: (page, other, forrás, cél, a látvány)."""
    page, other, left, right, _sounds = strands
    source, target = f"{left}/a.txt", f"{right}/{name}"
    page.dust.launched([source], right, move)
    _fill(right, [name])
    assert _wait(app, lambda: other.model.index(target).isValid())
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=40, src=source, move=move))
    stream = page.dust.stream
    assert type(stream) is fenycsovek.Fenycsovek and _wait(app, lambda: stream.isVisible() and stream.shown > .35)
    return page, other, source, target, stream


def _pix(name="pdf", box=LEFT):
    return Kep.from_icon(document_icon(name), box, 1.0).pix


def _play(scene, src, dst, long, until, seen=None):
    """Végigjátssza a jelenetet: a művelet long másodpercig tart; seen: minden képkocka után hívja (idő, elem)."""
    pix = _pix()
    for i in range(round(60 * until)):
        t = i / 60
        item = scene.step(t, (src, pix) if src else None, (dst, pix) if dst else None, min(1., t / long), t - long if t >= long else -1.)
        if seen is not None:
            seen(t, item)
    return item


WAYS = [(LEFT, RIGHT), (RIGHT, LEFT), (LEFT, DOWN), (LEFT, LEFT.translated(90, 0)), (None, RIGHT), (LEFT, None)]


# --- az út
@pytest.mark.parametrize("src, dst", WAYS)
def test_a_kigyo_vegigmegy_a_csoben(src, dst):
    road = fenycsovek.Ut(src and QRectF(src), dst and QRectF(dst), QRectF(ZONE))
    ages = [road.trip * i / 400 for i in range(401)]
    spots = [road.at(age) for age in ages]
    assert all(b > a for a, b in zip(spots, spots[1:])) and road.trip <= fenycsovek.TRIP                               # mindig csak előre
    assert max(b - a for a, b in zip(spots, spots[1:])) < 2.2 * (spots[-1] - spots[0]) / 400                             # sehol sem ugrik
    assert spots[0] < 0 if src else spots[0] == pytest.approx(0)
    assert spots[-1] > road.L + road.W2 if dst else spots[-1] == pytest.approx(road.L)
    x, y = road.along
    if src and dst:
        end = road.head + QPointF(x * road.L + road.cross[0] * road.D, y * road.L + road.cross[1] * road.D)
        assert QRectF(dst).adjusted(-1, -1, 1, 1).contains(end)
    assert road.region().contains((src or dst).center())


@pytest.mark.parametrize("src, dst", [(None, RIGHT), (None, LEFT), (LEFT, None), (RIGHT, None), (QRect(400, 10, 80, 80), None)])
def test_forras_vagy_cel_nelkul_is_a_kepernyon_marad(src, dst):
    """Ha nincs hova vagy honnan menni, a csövek arra indulnak, amerre hely van."""
    road = fenycsovek.Ut(src and QRectF(src), dst and QRectF(dst), QRectF(ZONE))
    far = road.head + QPointF(road.along[0] * road.L * (road.kind == 1), road.rise)
    assert ZONE.adjusted(-1, -1, 1, 1).contains(far.toPoint()) and road.L > 150


# --- a sorok
@pytest.mark.parametrize("many, tubes", [(1, 3), (2, 2), (3, 1), (8, 1)])
def test_harom_cso_es_mindegyikben_megy_kigyo(many, tubes):
    seen = []
    scene = fenycsovek.Jelenet(3, False, True, many)
    _play(scene, LEFT, RIGHT, 3., 3., lambda t, item: seen.append([len(tube.snakes) for tube in item.tubes]) if 1.5 < t < 3 else None)
    assert len(scene.tubes) == tubes and all(min(counts) > 0 for counts in seen)                                        # egy sem marad üresen
    parts = [sum(row.tube == tube.n for row in scene.rows) for tube in scene.tubes]
    assert sum(parts) == len(scene.rows) and min(parts) > .2 * len(scene.rows)


def test_a_sorok_a_haladast_mutatjak():
    """A forrásból annyi sor indult el, amennyi a műveletből kész; az új fájl akkor épül, amikor a kígyók átértek."""
    scene, gone, come = fenycsovek.Jelenet(1, False), {}, {}

    def look(t, item):
        gone[round(60 * t)], come[round(60 * t)] = sum(row.go is not None for row in scene.rows) / len(scene.rows), scene.now.coming
        assert {icon.mode for icon in item.icons} <= {0, 1}
    item = _play(scene, LEFT, RIGHT, 4., 4 + fenycsovek.END, look)
    for part in (.25, .5, .75):
        assert gone[round(240 * part)] == pytest.approx(part, abs=.05)
    assert gone[245] == 1 and come[round(60 * (item.trip - fenycsovek.SWEEP))] == 0 and come[180] < gone[180] and come[max(come)] == 1
    assert max(b - a for a, b in zip(list(come.values()), list(come.values())[1:])) < .05                                # soronként, nem egyszerre
    assert item.icons[1].heat == 0 and all(tube.drawn >= 1 and not tube.snakes for tube in item.tubes)                   # a végén tiszta


@pytest.mark.parametrize("many", [1, 2, 4])
def test_gyors_muveletnel_sem_torlodnak_ossze_a_kigyok(many):
    """Ami egyszerre készül el, az is sorban indul: egy csőben két sort vivő kígyó között mindig marad hely, és a végére minden átér."""
    scene, places = fenycsovek.Jelenet(2, True, True, many), []
    item = _play(scene, LEFT, RIGHT, .6, .6 + fenycsovek.GIVE)
    for tube in scene.tubes:
        goes = sorted(row.snake.go for row in scene.rows if row.tube == tube.n and row.snake is not None)
        assert len(goes) > 3 and min(b - a for a, b in zip(goes, goes[1:])) > .05
    goes = [row.go for row in scene.rows]
    assert max(goes) <= .6 + fenycsovek.HURRY + .05 and scene.now.coming == 1 and item.icons[1].heat < .3
    for row in sorted(scene.rows, key=lambda row: row.go)[:6]:
        places.append(row.at)
    assert max(places) - min(places) > .5                                           # nem egy helyen kezd fogyni


def test_tobb_forrasnal_csak_az_elso_kigyoi_mennek_vegig_a_celon():
    first, other = (_play(fenycsovek.Jelenet(1, True, main, 3), LEFT, RIGHT, 2., 1.) for main in (True, False))
    assert first.land > RIGHT.width() * .7 and other.land < first.land / 2 and len(first.icons) == 2 and len(other.icons) == 1


@pytest.mark.parametrize("src, dst", WAYS)
def test_a_cso_vege_az_utolso_kigyo_mogott_jar(src, dst):
    """Egy kígyó se lógjon ki a csőből, amikor az behúzódik; a behúzódás nem ugrik és nem fordul vissza."""
    last = {}

    def look(_t, item):
        a, b = item.road.ends
        for tube in item.tubes:
            assert tube.drawn >= last.get(tube.n, 0) - 1e-6 and tube.drawn - last.get(tube.n, 0) < .12
            last[tube.n] = tube.drawn
            for (s, long, _wide, power), _lane, _color in tube.snakes:
                if power > .9 and tube.drawn > 0 and s < item.road.L:
                    assert a + tube.drawn * (b - a) < s - .5 * long
    _play(fenycsovek.Jelenet(5, False, room=QRectF(ZONE)), src, dst, 2.5, 2.5 + fenycsovek.END, look)
    assert last and min(last.values()) >= 1


def test_masolaskor_az_eredeti_ep_marad():
    modes = set()
    _play(fenycsovek.Jelenet(1, True), LEFT, RIGHT, 2., 2 + fenycsovek.END, lambda _t, item: modes.add(item.icons[0].mode))
    assert modes == {2}


def test_nagyon_hosszu_muveletnel_is_megy():
    """A videokártya órája időnként elölről kezdi: a csövek ettől nem ugorhatnak, és a fénypontok sem maradhatnak el."""
    scene, pix = fenycsovek.Jelenet(1, True), _pix()
    scene.t = scene.last = 5 * fenycsovek.PERIOD - .5
    for i in range(60):
        item = scene.step(5 * fenycsovek.PERIOD - .5 + i / 60, (LEFT, pix), (RIGHT, pix), .5)
    specks = [item.specks[n:n + 12] for n in range(0, len(item.specks), 12)]
    assert 0 <= item.now < 1 and sum(row[0] > item.now for row in specks) > 10
    turns = [k * fenycsovek.PERIOD / (2 * math.pi) for k in (.8, .62, 9., 1.6)]
    assert all(abs(q - round(q)) < 1e-6 for q in turns)


def test_ures_ikonnal_sem_akad_el():
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    for keep in (False, True):
        scene = fenycsovek.Jelenet(1, keep)
        for i in range(60):
            scene.step(i / 10, (LEFT, pix), (RIGHT, pix), min(1., i / 20), i / 10 - 2.2 if i > 22 else -1.)


def test_szunetben_nem_indul_uj_kigyo():
    scene, pix = fenycsovek.Jelenet(1, False), _pix()
    for i in range(60):
        scene.step(i / 60, (LEFT, pix), (RIGHT, pix), .3)
    count, specks = len(scene.snakes), scene.specks[:]
    for _ in range(20):
        item = scene.step(59 / 60, (LEFT, pix), (RIGHT, pix), .6, flow=False)
    assert len(scene.snakes) == count and item.specks == specks and item.dt == 0


# --- a színe
def test_szinek():
    assert fenycsovek.colors_of(()) == ((fenycsovek.BLUE,), fenycsovek.SNAKES)
    keys = [key for key, _label, _shades in porszallas.STRAND_COLORS]
    labels = [label for _key, label, _shades in porszallas.STRAND_COLORS]
    assert keys[0] == "mixed" and "rainbow" in keys and len(set(labels)) == len(labels) and porszallas.tones("mixed") == ()
    for key, _label, shades in porszallas.STRAND_COLORS[1:]:
        scene = fenycsovek.Jelenet(1, False, shades=shades)
        assert len({tube.tone for tube in scene.tubes}) == (3 if key == "rainbow" else 1) and 4 <= len(scene.tints) <= 8
        assert all(max(one) == pytest.approx(1) for one in scene.tints)
    dark, = fenycsovek.colors_of(("#000000",))[0]
    assert dark == (1., 1., 1.)                                                     # a fekete nem világíthat: fehér lesz


# --- melyik látvány megy
def test_videokartya_nelkul_a_forgoszel_megy(monkeypatch):
    monkeypatch.setattr(fenycsovek, "_USABLE", [False])
    assert porszallas.whirl_of("strands") is forgoszel and porszallas.color_key("strands") == porszallas.COLOR_KEY
    monkeypatch.setattr(fenycsovek, "_USABLE", [True])
    assert porszallas.whirl_of("strands") is fenycsovek and porszallas.color_key("strands") == porszallas.STRAND_KEY
    assert ("strands", "Fénycsövek") in porszallas.STYLES


# --- hosszú műveletek
@pytest.mark.parametrize("move", [False, True])
@pytest.mark.parametrize("look", ["icons", "details"])
def test_hosszu_masolas_es_athelyezes(app, strands, card, move, look):
    for one in strands[:2]:
        one.set_mode(look)
    page, other, source, target, stream = _start(app, strands, move)
    assert page.view.bare == {source} and other.view.bare == {target}              # a két ikont most a csövek rétege rajzolja
    assert not page.view.grab().isNull() and not stream.grab().isNull()
    scene, = stream.scenes
    assert type(scene) is fenycsovek.Jelenet and scene.keep is not move and .3 < scene.now.shown < .45
    assert _wait(app, lambda: [icon.mode for icon in card.seen[-1][0].icons] == [0 if move else 2, 1])
    if move:
        os.remove(source)
    page.dust.placed([(source, target)], move)
    assert stream.ending and page.dust.stream is None and not page.dust.runs       # nem kezdi elölről
    assert _wait(app, lambda: stream.given or stream._closed) and not other.view.bare
    assert _wait(app, lambda: _quiet(page))


@pytest.mark.parametrize("move", [False, True])
def test_hamar_kesz_muveletnel_is_vegigmegy(app, strands, monkeypatch, move):
    """A másolás egy pillanat alatt kész, a látvány akkor is SEEN ideig tart."""
    page, other, left, right, _sounds = strands
    monkeypatch.setattr(porszallas, "SEEN", 3.)
    source, target = f"{left}/a.txt", f"{right}/uj.iso"
    page.dust.launched([source], right, move)
    _fill(right, ["uj.iso"])
    assert _wait(app, lambda: other.model.index(target).isValid())
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=30, src=source, move=move))
    stream = page.dust.stream
    assert type(stream) is fenycsovek.Fenycsovek and _wait(app, lambda: stream.isVisible() and stream.lit > .3)
    begin = time.monotonic() - stream.lit
    if move:
        os.remove(source)
    page.dust.placed([(source, target)], move)
    assert stream.ending and stream.shown < .5 and not page.dust.runs and (page.view.held is not None) is move
    assert _wait(app, lambda: _quiet(page)) and page.view.held is None
    assert 2.5 < time.monotonic() - begin < 4.5


def test_megszakitva_azonnal_minden_rendes(app, strands):
    page, *_rest = _start(app, strands, True)
    page.dust.finished()
    assert _quiet(page)


def test_ha_kozben_elmegy_a_videokartya(app, strands, card):
    page, _other, source, target, stream = _start(app, strands, True)
    card.broken = True
    assert _wait(app, lambda: stream._closed) and not page.view.leaving and page.dust.stream is None
    assert not any(view.bare for view in _views(page)) and porszallas.whirl_of("strands") is forgoszel
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=60, src=source, move=True))
    assert type(page.dust.stream) is forgoszel.Forgoszel                            # onnantól ez viszi tovább
    _wait(app, lambda: False, .1)
    page.dust.placed([(source, target)], True)
    assert _wait(app, lambda: _quiet(page))


# --- rövid műveletek
@pytest.mark.parametrize("move", [False, True])
def test_rovid_masolas_es_athelyezes(app, strands, card, move, monkeypatch):
    page, _other, left, right, sounds = strands
    monkeypatch.setattr(porszallas, "WAIT", 5)
    page._transfer_to([f"{left}/a.txt", f"{left}/c.pdf"], right, move)
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert all(type(item) is fenycsovek.CsovesSzallo and item.many == 2 for item in run.items)
    assert page.view.bare == (frozenset() if move else {f"{left}/a.txt", f"{left}/c.pdf"})          # másoláskor az eredeti is a rétegé
    assert _wait(app, lambda: card.seen) and len(card.seen[-1]) == 2
    assert _wait(app, lambda: _quiet(page)) and len(sounds) == 1
    assert os.path.exists(f"{right}/c.pdf") and os.path.exists(f"{left}/c.pdf") is not move


def test_rovid_muveletnel_is_atveszi_a_cso(app, strands, card, monkeypatch):
    page, _other, left, right, _sounds = strands
    monkeypatch.setattr(porszallas, "WAIT", 5)
    card.broken = True
    page._transfer_to([f"{left}/a.txt"], right, False)
    assert _wait(app, lambda: page.dust.runs) and _wait(app, lambda: _quiet(page)) and os.path.exists(f"{right}/a.txt")


def test_legalabb_ot_masodpercig_latszik():
    assert porszallas.LONG * fenycsovek.CsovesSzallo.PACE >= porszallas.SEEN and fenycsovek.BURN + fenycsovek.CLEAR + fenycsovek.CsovesTorles.NOTE >= porszallas.SEEN


def test_rovid_csomagolas_es_kicsomagolas(app, strands, monkeypatch):
    page, _other, left, _right, _sounds = strands
    monkeypatch.setattr(porszallas, "WAIT", 5)
    page.ops.compress([f"{left}/a.txt", f"{left}/b.txt"], f"{left}/csomag.zip", "zip")
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert type(run) is fenycsovek.Csomagolo and run.sources == [f"{left}/a.txt", f"{left}/b.txt"]
    assert _wait(app, lambda: run.isVisible() and len(run.scenes) == 2) and [one.main for one in run.scenes] == [True, False]
    assert _wait(app, lambda: _quiet(page), 12)
    _zip(f"{left}/kepek.zip", ["egy.txt"])
    page.ops.extract([f"{left}/kepek.zip"], left, True)
    assert _wait(app, lambda: page.dust.runs) and type(page.dust.runs[0]) is fenycsovek.Csomagolo
    assert _wait(app, lambda: _quiet(page), 12) and os.listdir(f"{left}/kepek") == ["egy.txt"]


def test_ha_a_lista_kozben_atrendezodik(app, strands, monkeypatch):
    """Az új elem a források elé is kerülhet: a források ikonja ilyenkor velük úszik, nem marad a régi helyén."""
    page, _other, left, _right, _sounds = strands
    monkeypatch.setattr(porszallas, "WAIT", 5)
    page.ops.compress([f"{left}/a.txt", f"{left}/b.txt"], f"{left}/0.zip", "zip")
    assert _wait(app, lambda: page.dust.runs and page.dust.runs[0].isVisible() and page.dust.runs[0].ending)
    run, = page.dust.runs
    real, seen = run.place, []

    def moved(path, body=None):                                                     # mintha minden odébb csúszott volna a listában
        found = real(path, body)
        return found and (found[0].translated(70, 0), *found[1:])

    def far():
        seen.append(max(abs(box.center().x() - moved(name)[0].center().x()) for name, (box, _body) in zip(run.names, run.starts)))
        return seen[-1]
    monkeypatch.setattr(run, "place", moved)
    assert _wait(app, lambda: not run._closed and far() < 2)
    assert len({n for n in seen if 4 < n < 66}) > 3                                 # nem ugrik, hanem átúszik
    assert _wait(app, lambda: _quiet(page), 12)


# --- törlés
@pytest.mark.parametrize("usable, kind", [(True, fenycsovek.CsovesTorles), (False, forgoszel.ForgoszelTorles)])
def test_torles(app, card, fast, monkeypatch, usable, kind):
    monkeypatch.setattr(fenycsovek, "_USABLE", [usable])
    window, done = QWidget(), []
    window.resize(900, 600)
    window.show()
    ctrl = SimpleNamespace(settings=SimpleNamespace(value=lambda key, default=None: "strands" if key == porszallas.STYLE_KEY else default))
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


def test_torles_a_listabol(app, strands, shared_ctrl):
    page, _other, left, _right, _sounds = strands
    shot = szelfujas.list_break(shared_ctrl, page.view, [f"{left}/a.txt", f"{left}/c.pdf"])
    for name in ("a.txt", "c.pdf"):
        os.remove(f"{left}/{name}")
    effect = shot.play(False)
    assert type(effect) is fenycsovek.CsovesTorles and len(effect.scenes) == 2
    done = []
    effect.finished.connect(lambda: done.append(1))
    assert _wait(app, lambda: done) and _wait(app, lambda: _quiet(page))


# --- a Beállítások
def test_kiprobalas_a_beallitasokban(app, shared_ctrl, card, fast, monkeypatch):
    keys = (porszallas.STYLE_KEY, porszallas.COLOR_KEY, porszallas.BOLT_KEY, porszallas.EMBER_KEY,
            porszallas.STRAND_KEY, "opt/move_dust", "opt/glass_break",
            "opt/glass_break_sound")
    monkeypatch.setattr(porszallas, "LONG", .6)
    monkeypatch.setattr(porszallas, "BORN", .5)
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    boxes = form.dust_color, form.bolt_color, form.ember_color, form.strand_color
    try:
        form.glass_break_sound.setChecked(False)
        assert form.strand_color.currentData() == "mixed"
        for style, own in (("tube", 0), ("vortex", 0), ("bolt", 1), ("ember", 2), ("strands", 3)):
            form.dust_style.setCurrentIndex(form.dust_style.findData(style))
            if style in ("tube", "strands"):
                assert [box.isEnabled() for box in boxes] == [n == own for n in range(4)]                         # mindig egy él
        form.dust_color.setCurrentIndex(form.dust_color.findData("gold"))
        form.strand_color.setCurrentIndex(form.strand_color.findData("turquoise"))
        tints = fenycsovek.Jelenet(1, False, shades=porszallas.tones("turquoise")).tints
        for button, kind in ((form.copy_try, "PROBA"), (form.move_try, "PROBA"), (form.pack_try, "PROBA"), (form.break_try, "TORLES")):
            button.click()
            effect, done = form._demo_effect, []
            assert type(effect) is getattr(fenycsovek, kind) and effect.isVisible() and not effect.grab().isNull()
            assert _wait(app, lambda: card.seen) and all(item.tints == tints for item in card.seen[-1])             # mentés előtt is
            card.seen.clear()
            if kind == "PROBA":
                assert len(effect.items) == (3 if button is form.pack_try else 1) and [one.main for one in effect.items].count(True) == 1
            effect.finished.connect(lambda: done.append(1))
            assert _wait(app, lambda: done == [1])
        form.accept()
        assert porszallas.dust_style(shared_ctrl) == "strands" and porszallas.chosen(shared_ctrl) == porszallas.tones("turquoise")
        monkeypatch.setattr(fenycsovek, "_USABLE", [False])                             # helyette homok megy: a homok színével
        assert porszallas.chosen(shared_ctrl) == porszallas.tones("gold")
    finally:
        for key in keys:
            shared_ctrl.settings.remove(key)


def test_egyeni_szin(app, shared_ctrl, card, monkeypatch):
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, "strands")
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    box, answers = form.strand_color, ["", "#204060"]
    monkeypatch.setattr(form, "_ask_color", lambda start, title: answers.pop(0))
    try:
        for want in ("mixed", "#204060"):                                            # előbb mégse, aztán egy sötét szín
            box.setCurrentIndex(box.count() - 1)
            box.activated.emit(box.count() - 1)
            assert box.currentData() == want
        form.accept()
        assert porszallas.chosen(shared_ctrl)[0] == "#204060"
        assert not any(str(shared_ctrl.settings.value(key, "")).startswith("#") for key in (porszallas.COLOR_KEY, porszallas.EMBER_KEY))
    finally:
        for key in (porszallas.STYLE_KEY, porszallas.COLOR_KEY, porszallas.BOLT_KEY, porszallas.EMBER_KEY, porszallas.STRAND_KEY):
            shared_ctrl.settings.remove(key)


# --- a valódi kép
class OpenGL(fenycsovek.CsovesGep):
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
def test_a_csovek_a_videokartyan(engine, src, dst, keep):
    pix = _pix()
    scene, seen = fenycsovek.Jelenet(3, keep), {}
    ends, end = (((src, pix) if src else None), (dst, pix)), 1.5 + fenycsovek.GIVE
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
    pix, scene = _pix(), fenycsovek.Jelenet(3, False, shades=porszallas.tones("rainbow"))
    for i in range(80):
        image = engine.image(ZONE, [scene.step(i / 60, (LEFT, pix), (RIGHT, pix), i / 130)])
    colors = [image.pixelColor(x, y) for x in range(100, 760, 3) for y in range(0, 200, 3)]
    colors = [c for c in colors if c.alpha() > 120]
    assert len(colors) > 60
    for part in ("red", "green", "blue"):
        assert sum(getattr(c, part)() == max(c.getRgb()[:3]) for c in colors) > .08 * len(colors)


def test_ha_atmeretezik_kozben(engine):
    pix, scene = _pix(), fenycsovek.Jelenet(3, False)
    for i in range(50):
        zone = ZONE if i < 25 else ZONE.adjusted(0, 0, -100, -40)
        image = engine.image(zone, [scene.step(i / 60, (LEFT, pix), (RIGHT, pix), i / 100)])
        assert image.size() == zone.size()
