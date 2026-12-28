"""A fényből szőtt utak: Kék-arany fénysodrás, Spirális auróra, Hullámrácsos fényfüggöny (fenyaram.py, sodras.py, aurora.py, hullamracs.py)."""
import os
import re
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QRect, QRectF, Qt
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import QWidget

from kapocs import aurora, fenyaram, forgoszel, hullamracs, porszallas, sodras, szelfujas
from kapocs.fajlikonok import document_icon
from kapocs.szelfujas import Kep
from test_orveny import DOWN, LEFT, RIGHT, ZONE, Kartya, _ink, _sample
from test_porszallas import _zip, panels  # noqa: F401
from test_szelfujas import _fill, _wait
from test_villam import _quiet, _views

pytestmark = pytest.mark.usefixtures("app")                 # az ikonok rajzolásához kell
ALL = {"stream": sodras, "aurora": aurora, "mesh": hullamracs}
WAYS = [(LEFT, RIGHT), (RIGHT, LEFT), (LEFT, DOWN), (LEFT, LEFT.translated(90, 0)), (None, RIGHT), (LEFT, None)]


@pytest.fixture(params=list(ALL))
def style(request):
    return request.param


@pytest.fixture
def module(style):
    return ALL[style]


@pytest.fixture
def card(module, monkeypatch):
    """Úgy, mintha volna videokártya."""
    Kartya.broken, Kartya.seen = False, []
    monkeypatch.setattr(module.FAJTA, "engine", Kartya)
    monkeypatch.setattr(module.FAJTA, "known", [True])
    monkeypatch.setattr(fenyaram.AramKep, "__init__", lambda self, fajta: self.__dict__.update(on=True, engine=None, picture=None, fajta=fajta))
    return Kartya


@pytest.fixture
def fast(monkeypatch):
    for name, value in (("BRIEF", .5), ("BURN", .5), ("END", .9), ("GIVE", .6), ("CLEAR", .4), ("TRIP", .3)):
        monkeypatch.setattr(fenyaram, name, value)
    monkeypatch.setattr(fenyaram.AramTorles, "NOTE", .3)
    monkeypatch.setattr(fenyaram.Aram, "CLEAR", .4)
    monkeypatch.setattr(porszallas, "WAIT", 0)


@pytest.fixture
def lights(panels, card, fast, shared_ctrl, style):  # noqa: F811
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, style)
    yield panels
    page = panels[0]
    page.dust.finished()
    for run in list(page.dust.runs):
        run.stop()
    shared_ctrl.settings.remove(porszallas.STYLE_KEY)


def _start(app, lights, module, move, name="uj.iso"):
    """Egy félig kész hosszú művelet: (page, other, forrás, cél, a látvány)."""
    page, other, left, right, _sounds = lights
    source, target = f"{left}/a.txt", f"{right}/{name}"
    page.dust.launched([source], right, move)
    _fill(right, [name])
    assert _wait(app, lambda: other.model.index(target).isValid())
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=40, src=source, move=move))
    stream = page.dust.stream
    assert type(stream) is module.MASOLAS and _wait(app, lambda: stream.isVisible() and stream.shown > .35)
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


# --- az út és a haladás
@pytest.mark.parametrize("src, dst", WAYS)
def test_az_ut_a_ket_ikon_kozott(module, src, dst):
    road = module.Jelenet.ROAD(src and QRectF(src), dst and QRectF(dst), QRectF(ZONE))
    assert 0 < road.trip <= fenyaram.TRIP and road.L > 0
    if src and dst:
        end = road.head.x() + road.along[0] * road.L + road.cross[0] * road.D, road.head.y() + road.along[1] * road.L + road.cross[1] * road.D
        assert QRectF(dst).adjusted(-1, -1, 1, 1).contains(*end)
    for box in (src, dst):
        assert box is None or road.region().contains(box.center())


def test_a_haladast_mutatja(module):
    """A forrásból annyi fogyott el, amennyi a műveletből kész; az új fájl annyival később épül, amennyi idő alatt a fény átér."""
    scene, levels, coming = module.Jelenet(1, False), [], []
    item = _play(scene, LEFT, RIGHT, 4., 4 + fenyaram.END, lambda t, item: (levels.append(scene.now.level), coming.append(scene.now.coming)))
    for part in (.25, .5, .75):
        assert levels[round(240 * part)] == pytest.approx(part, abs=.02)
    late = round(60 * item.trip)
    assert coming[late - 5] < .02 and coming[120 + late] == pytest.approx(levels[120], abs=.02) and coming[-1] == 1
    assert max(b - a for a, b in zip(coming, coming[1:])) < .03                    # sehol sem ugrik
    done = item.icons[-1]
    assert done.mode == 1 and done.heat == 0 and done.rim == 0                     # a végén tiszta


@pytest.mark.parametrize("many", [1, 4])
def test_a_hirtelen_kesz_muvelet_sem_ugrik(module, many):
    """Egy pillanat alatt kész másolás is végigfut az ikonon, és a látvány végére minden átér."""
    scene, levels = module.Jelenet(2, True, True, many), []
    item = _play(scene, LEFT, RIGHT, .1, .1 + fenyaram.GIVE, lambda t, item: levels.append(scene.now.level))
    assert max(b - a for a, b in zip(levels, levels[1:])) < .06 and scene.now.coming == 1 and item.icons[1].heat < .5


def test_minden_pont_ugyanoda_er(module):
    """A Rend adja a fogyást és az épülést is: a legkorábbi pont a cél felőli szélen van, a legkésőbbi a túlsón."""
    scene = module.Jelenet(1, False)
    _play(scene, LEFT, RIGHT, 2., .5)
    rend, side = scene.rend, fenyaram.SIDE
    if rend.cells:
        nx, ny = rend.cells
        first, last = (sum(rend.table[j * side + i] for j in range(ny)) / ny for i in (nx - 1, 0))
        assert len(scene.cells) > .4 * nx * ny and min(rend.table) >= 0
    else:
        first, last = (sum(rend.table[j * side + i] for j in range(side)) / side for i in (side - 1, 0))
        assert rend.front(0, 1.) == 1 and rend.front(1, 1.) == 0 and rend.front(1 - rend.lag, 0.) == 0
        assert all(0 <= rend.row(n / 50) <= 1 for n in range(51))
    assert first < .3 < .7 < last <= 1


@pytest.mark.parametrize("src, dst", WAYS)
@pytest.mark.parametrize("name", ["stream", "aurora"])
def test_a_szalak_nem_ugranak(name, src, dst):
    """Egy szál eleje a fogyó peremmel hátrál, aztán a cél felé megy, ugrás nélkül; a végére mind eltűnik."""
    scene, last = ALL[name].Jelenet(5, False, room=QRectF(ZONE)), {}

    def look(_t, item):
        f, long = scene.now, item.road.W + item.road.L + item.road.W2
        for n, one in enumerate(scene.strands if name == "stream" else scene.rows):
            now = scene.window(f, one)
            if now is not None and n in last:
                assert abs(now[0] - last[n][0]) < .05 * long and abs(now[1] - last[n][1]) < .05 * long
                assert one.out is None or f.t - one.out < .01 or now[0] >= last[n][0] - 1e-6
            if now is not None:
                last[n] = now
    _play(scene, src, dst, 2.5, 2.5 + fenyaram.END, look)
    assert len(last) == len(scene.strands if name == "stream" else scene.rows)
    assert all(scene.window(scene.now, one) is None for one in (scene.strands if name == "stream" else scene.rows))


def test_a_halo_egyben_jon_es_megy():
    scene, spans = hullamracs.Jelenet(1, False), []
    _play(scene, LEFT, RIGHT, 2.5, 2.5 + fenyaram.END, lambda t, item: spans.append(scene._span(scene.now)))
    live = [one for one in spans if one is not None]
    assert spans[-1] is None and len(live) > 180 and max(abs(b[0] - a[0]) for a, b in zip(live, live[1:])) < 40
    assert max(abs(b[1] - a[1]) for a, b in zip(live, live[1:])) < 40


def test_a_fajl_minden_negyzete_elindul():
    """Rövid műveletnél a fájl minden négyzete átmegy; hosszúnál közben is folyamatosan indulnak."""
    sent = []
    scene = hullamracs.Jelenet(1, False)
    real = scene._square
    scene._square = lambda f, cell: (sent.append(cell), real(f, cell))
    _play(scene, LEFT, RIGHT, 3.9, 4.5)
    assert scene.sent == len(scene.cells) and set(sent) == set(scene.cells)
    slow, pix, count = hullamracs.Jelenet(1, True), _pix(), []
    real_slow = slow._square
    slow._square = lambda f, cell: (count.append(f.t), real_slow(f, cell))
    for i in range(600):
        slow.step(i / 60, (LEFT, pix), (RIGHT, pix), .4)
    assert sum(t > 5 for t in count) > 150


def test_a_spiral_hajlasai_felere_vannak_veve():
    """A felhasználó kérése: a bemutató hajlásainak (az ikon magasságának .74-szerese) a fele."""
    assert "big * much * .37 * k" in aurora.SPACE and "22.5 * sin(2. * f) + 10. * sin(f + .4)" in aurora.SPACE


def test_masolaskor_az_eredeti_ep_marad(module):
    modes = set()
    item = _play(module.Jelenet(1, True), LEFT, RIGHT, 2., 2 + fenyaram.END, lambda _t, item: modes.add(item.icons[0].mode))
    assert modes == {2} and item.icons[0].veil == 1 and item.icons[0].heat == 0


def test_tobb_forrasnal_ritkabb_a_feny(module):
    one, many, other = module.Jelenet(1, True), module.Jelenet(1, True, True, 6), module.Jelenet(1, True, False, 6)
    a, b, c = (_play(scene, LEFT, RIGHT, 2., 1.) for scene in (one, many, other))
    assert len(a.icons) == len(b.icons) == 2 and len(c.icons) == 1 and c.inside[1] < b.inside[1]

    def points(scene):
        return sum(scene.points[n + 1] > 0 for n in range(0, len(scene.points), fenyaram.WIDTH))
    assert points(many) < .5 * points(one)


def test_nagyon_hosszu_muveletnel_is_megy(module):
    """A videokártya órája időnként elölről kezdi: a hullámok ettől nem ugorhatnak, és a pontok sem maradhatnak el."""
    scene, pix = module.Jelenet(1, True), _pix()
    scene.t = scene.last = 5 * fenyaram.PERIOD - .5
    for i in range(60):
        item = scene.step(5 * fenyaram.PERIOD - .5 + i / 60, (LEFT, pix), (RIGHT, pix), .5)
    born = [scene.points[n] for n in range(0, len(scene.points), fenyaram.WIDTH) if scene.points[n + 1] > 0]
    assert 0 <= item.now < 1 and sum(one > item.now for one in born) > 5
    sources = "".join(part for _name, pair in module.FAJTA.engine.PARTS for part in pair)
    turns = [float(k) for k in re.findall(r"now \* (\d*\.?\d+)", sources)]
    assert len(turns) > 5 and all(abs(100 * k - round(100 * k)) < 1e-9 for k in turns)                                  # 200π alatt egész számú hullám


def test_ures_ikonnal_sem_akad_el(module):
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    for keep in (False, True):
        scene = module.Jelenet(1, keep)
        for i in range(60):
            scene.step(i / 10, (LEFT, pix), (RIGHT, pix), min(1., i / 20), i / 10 - 2.2 if i > 22 else -1.)


def test_szunetben_all(module):
    scene, pix = module.Jelenet(1, False), _pix()
    for i in range(60):
        scene.step(i / 60, (LEFT, pix), (RIGHT, pix), .3)
    points, level = scene.points[:], scene.level
    for _ in range(20):
        item = scene.step(59 / 60, (LEFT, pix), (RIGHT, pix), .6, flow=False)
    assert scene.points == points and scene.level == level and item.dt == 0


# --- a színe
def test_szinek(style, module):
    options = {"stream": porszallas.STREAM_COLORS, "aurora": porszallas.AURORA_COLORS, "mesh": porszallas.MESH_COLORS}[style]
    labels = [label for _key, label, _shades in options]
    assert options[0][0] == "mixed" and "rainbow" in [key for key, *_ in options] and len(set(labels)) == len(labels)
    seen = {tuple(module.Jelenet(1, False).tints)}
    for _key, _label, shades in options[1:]:
        tints = module.Jelenet(1, False, shades=shades).tints
        assert len(tints) == 8 and all(0 <= q <= 1 for one in tints for q in one)
        seen.add(tuple(tints))
    assert len(seen) == len(options)                                               # mindegyik más
    assert all(min(one) > .99 for one in module.Jelenet(1, False, shades=("#000000",)).tints)                          # a fekete nem világíthat


# --- melyik látvány megy
def test_videokartya_nelkul_a_forgoszel_megy(style, module, monkeypatch):
    monkeypatch.setattr(module.FAJTA, "known", [False])
    assert porszallas.whirl_of(style) is forgoszel and porszallas.color_key(style) == porszallas.COLOR_KEY
    monkeypatch.setattr(module.FAJTA, "known", [True])
    assert porszallas.whirl_of(style) is module and porszallas.color_key(style) == module.COLOR_KEY
    assert style in dict(porszallas.STYLES) and style in porszallas.WHIRLS


def test_kulon_szinuk_van():
    keys = [porszallas.COLOR_KEY, porszallas.BOLT_KEY, porszallas.EMBER_KEY, porszallas.STRAND_KEY, *(one.COLOR_KEY for one in ALL.values())]
    assert len(set(keys)) == len(keys)


# --- hosszú műveletek
@pytest.mark.parametrize("move", [False, True])
@pytest.mark.parametrize("look", ["icons", "details"])
def test_hosszu_masolas_es_athelyezes(app, lights, module, card, move, look):
    for one in lights[:2]:
        one.set_mode(look)
    page, other, source, target, stream = _start(app, lights, module, move)
    assert page.view.bare == {source} and other.view.bare == {target}              # a két ikont most a fény rétege rajzolja
    assert not page.view.grab().isNull() and not stream.grab().isNull()
    scene, = stream.scenes
    assert type(scene) is module.Jelenet and scene.keep is not move and .3 < scene.now.shown < .45
    assert _wait(app, lambda: [icon.mode for icon in card.seen[-1][0].icons] == [0 if move else 2, 1])
    if move:
        os.remove(source)
    page.dust.placed([(source, target)], move)
    assert stream.ending and page.dust.stream is None and not page.dust.runs       # nem kezdi elölről
    assert _wait(app, lambda: stream.given or stream._closed) and not other.view.bare
    assert _wait(app, lambda: _quiet(page))


@pytest.mark.parametrize("move", [False, True])
def test_hamar_kesz_muveletnel_is_vegigmegy(app, lights, module, monkeypatch, move):
    """A másolás egy pillanat alatt kész, a látvány akkor is SEEN ideig tart."""
    page, other, left, right, _sounds = lights
    monkeypatch.setattr(porszallas, "SEEN", 3.)
    source, target = f"{left}/a.txt", f"{right}/uj.iso"
    page.dust.launched([source], right, move)
    _fill(right, ["uj.iso"])
    assert _wait(app, lambda: other.model.index(target).isValid())
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=30, src=source, move=move))
    stream = page.dust.stream
    assert type(stream) is module.MASOLAS and _wait(app, lambda: stream.isVisible() and stream.lit > .3)
    begin = time.monotonic() - stream.lit
    if move:
        os.remove(source)
    page.dust.placed([(source, target)], move)
    assert stream.ending and stream.shown < .5 and not page.dust.runs and (page.view.held is not None) is move
    assert _wait(app, lambda: _quiet(page)) and page.view.held is None
    assert 2.5 < time.monotonic() - begin < 4.5


def test_megszakitva_azonnal_minden_rendes(app, lights, module):
    page, *_rest = _start(app, lights, module, True)
    page.dust.finished()
    assert _quiet(page)


def test_ha_kozben_elmegy_a_videokartya(app, lights, style, module, card):
    page, _other, source, target, stream = _start(app, lights, module, True)
    card.broken = True
    assert _wait(app, lambda: stream._closed) and not page.view.leaving and page.dust.stream is None
    assert not any(view.bare for view in _views(page)) and porszallas.whirl_of(style) is forgoszel
    page.dust.progress(dict(item=target, item_start=0, item_total=100, done=60, src=source, move=True))
    assert type(page.dust.stream) is forgoszel.Forgoszel                            # onnantól ez viszi tovább
    _wait(app, lambda: False, .1)
    page.dust.placed([(source, target)], True)
    assert _wait(app, lambda: _quiet(page))


# --- rövid műveletek
@pytest.mark.parametrize("move", [False, True])
def test_rovid_masolas_es_athelyezes(app, lights, module, card, move, monkeypatch):
    page, _other, left, right, sounds = lights
    monkeypatch.setattr(porszallas, "WAIT", 5)
    page._transfer_to([f"{left}/a.txt", f"{left}/c.pdf"], right, move)
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert all(type(item) is module.SZALLO and item.many == 2 for item in run.items)
    assert page.view.bare == (frozenset() if move else {f"{left}/a.txt", f"{left}/c.pdf"})          # másoláskor az eredeti is a rétegé
    assert _wait(app, lambda: card.seen) and len(card.seen[-1]) == 2
    assert _wait(app, lambda: _quiet(page)) and len(sounds) == 1
    assert os.path.exists(f"{right}/c.pdf") and os.path.exists(f"{left}/c.pdf") is not move


def test_rovid_muveletnel_is_atveszi_a_cso(app, lights, card, monkeypatch):
    page, _other, left, right, _sounds = lights
    monkeypatch.setattr(porszallas, "WAIT", 5)
    card.broken = True
    page._transfer_to([f"{left}/a.txt"], right, False)
    assert _wait(app, lambda: page.dust.runs) and _wait(app, lambda: _quiet(page)) and os.path.exists(f"{right}/a.txt")


def test_legalabb_ot_masodpercig_latszik(module):
    assert porszallas.LONG * module.SZALLO.PACE >= porszallas.SEEN and fenyaram.BURN + fenyaram.CLEAR + module.TORLES.NOTE >= porszallas.SEEN


def test_rovid_csomagolas_es_kicsomagolas(app, lights, module, monkeypatch):
    page, _other, left, _right, _sounds = lights
    monkeypatch.setattr(porszallas, "WAIT", 5)
    page.ops.compress([f"{left}/a.txt", f"{left}/b.txt"], f"{left}/csomag.zip", "zip")
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert type(run) is module.CSOMAGOLAS and run.sources == [f"{left}/a.txt", f"{left}/b.txt"]
    assert _wait(app, lambda: run.isVisible() and len(run.scenes) == 2) and [one.main for one in run.scenes] == [True, False]
    assert _wait(app, lambda: _quiet(page), 12)
    _zip(f"{left}/kepek.zip", ["egy.txt"])
    page.ops.extract([f"{left}/kepek.zip"], left, True)
    assert _wait(app, lambda: page.dust.runs) and type(page.dust.runs[0]) is module.CSOMAGOLAS
    assert _wait(app, lambda: _quiet(page), 12) and os.listdir(f"{left}/kepek") == ["egy.txt"]


# --- törlés
@pytest.mark.parametrize("usable", [True, False])
def test_torles(app, card, fast, monkeypatch, style, module, usable):
    monkeypatch.setattr(module.FAJTA, "known", [usable])
    window, done = QWidget(), []
    window.resize(900, 600)
    window.show()
    ctrl = SimpleNamespace(settings=SimpleNamespace(value=lambda key, default=None: style if key == porszallas.STYLE_KEY else default))
    try:
        effect = szelfujas.play_break(ctrl, window, [_sample(window)], False, QRect(0, 0, 900, 500))
        assert type(effect) is (module.TORLES if usable else forgoszel.ForgoszelTorles)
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


def test_torles_a_listabol(app, lights, module, shared_ctrl):
    page, _other, left, _right, _sounds = lights
    shot = szelfujas.list_break(shared_ctrl, page.view, [f"{left}/a.txt", f"{left}/c.pdf"])
    for name in ("a.txt", "c.pdf"):
        os.remove(f"{left}/{name}")
    effect = shot.play(False)
    assert type(effect) is module.TORLES and len(effect.scenes) == 2
    done = []
    effect.finished.connect(lambda: done.append(1))
    assert _wait(app, lambda: done) and _wait(app, lambda: _quiet(page))


# --- a Beállítások
def test_kiprobalas_a_beallitasokban(app, shared_ctrl, style, module, card, fast, monkeypatch):
    own = module.COLOR_KEY
    monkeypatch.setattr(porszallas, "LONG", .6)
    monkeypatch.setattr(porszallas, "BORN", .5)
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    try:
        form.glass_break_sound.setChecked(False)
        assert len(form.dust_boxes) == 7 and form.dust_boxes[own].currentData() == "mixed"
        for name, key in (("tube", porszallas.COLOR_KEY), (style, own)):
            form.dust_style.setCurrentIndex(form.dust_style.findData(name))
            assert [one for one, box in form.dust_boxes.items() if box.isEnabled()] == [key]                          # mindig egy él
        form.dust_color.setCurrentIndex(form.dust_color.findData("gold"))
        form.dust_boxes[own].setCurrentIndex(form.dust_boxes[own].findData("turquoise"))
        tints = module.Jelenet(1, False, shades=porszallas.tones("turquoise")).tints
        for button, kind in ((form.copy_try, "PROBA"), (form.move_try, "PROBA"), (form.pack_try, "PROBA"), (form.break_try, "TORLES")):
            button.click()
            effect, done = form._demo_effect, []
            assert type(effect) is getattr(module, kind) and effect.isVisible() and not effect.grab().isNull()
            assert _wait(app, lambda: card.seen) and all(item.tints == tints for item in card.seen[-1])             # mentés előtt is
            card.seen.clear()
            if kind == "PROBA":
                assert len(effect.items) == (3 if button is form.pack_try else 1) and [one.main for one in effect.items].count(True) == 1
            effect.finished.connect(lambda: done.append(1))
            assert _wait(app, lambda: done == [1])
        form.accept()
        assert porszallas.dust_style(shared_ctrl) == style and porszallas.chosen(shared_ctrl) == porszallas.tones("turquoise")
        monkeypatch.setattr(module.FAJTA, "known", [False])                             # helyette homok megy: a homok színével
        assert porszallas.chosen(shared_ctrl) == porszallas.tones("gold")
    finally:
        for key in (porszallas.STYLE_KEY, "opt/move_dust", "opt/glass_break", "opt/glass_break_sound", *form.dust_boxes):
            shared_ctrl.settings.remove(key)


# --- a valódi kép
@pytest.fixture
def engine(app, module, monkeypatch):
    kind = type("OpenGL", (module.FAJTA.engine,), {"require_hardware": False})
    try:
        one = kind()
    except Exception as error:  # noqa: BLE001
        if "nincs OpenGL" in str(error) or "nem használható" in str(error):
            pytest.skip(f"nincs OpenGL: {error}")
        raise
    yield one
    one.close()


@pytest.mark.parametrize("keep", [False, True])
@pytest.mark.parametrize("src, dst", [(LEFT, RIGHT), (RIGHT, LEFT), (None, RIGHT)])
def test_a_feny_a_videokartyan(engine, module, src, dst, keep):
    pix = _pix()
    scene, seen = module.Jelenet(3, keep), {}
    ends, end = (((src, pix) if src else None), (dst, pix)), 1.5 + fenyaram.GIVE + 1.6
    for i in range(round(60 * (end + .2))):
        t = i / 60
        item = scene.step(t, *ends, max(0., min(1., (t - .2) / 1.3)), t - 1.5 if t > 1.5 else -1.)
        if i in (1, 90, round(60 * (end + .2)) - 1):
            image = seen[len(seen)] = engine.image(ZONE, [item])
            assert image.size() == ZONE.size() and image.format() == QImage.Format.Format_ARGB32_Premultiplied
    plain, first, middle, last = pix.toImage(), *(seen[n] for n in range(3))
    assert _ink(middle, ZONE) > 1.4 * _ink(first, ZONE)
    for image, box in ((first, src), (last, dst), (last, src if keep else None)):                                    # az ép ikon az eredeti
        if box is not None:
            spots = [(x, y) for x in range(8, 72, 6) for y in range(8, 72, 6) if plain.pixelColor(x, y).alpha() == 255]
            far = [max(abs(a - b) for a, b in zip(plain.pixelColor(x, y).getRgb(), image.pixelColor(box.x() + x, box.y() + y).getRgb()))
                   for x, y in spots]
            assert spots and sum(far) / len(far) < 6
    if src is not None and not keep:
        assert _ink(last, src) < .02 * _ink(first, src)                             # nem maradt semmi


@pytest.mark.parametrize("key", ["mixed", "rainbow"])
def test_nincs_hibas_folt_a_kepen(engine, module, key):
    """Egy kerekítési hiba egyszer fekete foltot, máskor egyetlen színt hagyott az egész képen."""
    pix, scene = _pix(), module.Jelenet(3, False, shades=porszallas.tones(key))
    for i in range(80):
        item = scene.step(i / 60, (LEFT, pix), (RIGHT, pix), i / 130)
    image = engine.image(ZONE, [item])
    colors = [image.pixelColor(x, y) for x in range(60, 800, 3) for y in range(0, ZONE.height(), 3)]
    assert not any(c.alpha() > 200 and max(c.getRgb()[:3]) < 20 for c in colors)
    lit = [c for c in colors if c.alpha() > 70]
    assert len(lit) > 60 and len({max(range(3), key=lambda n: c.getRgb()[n]) for c in lit}) >= 2


def test_ha_atmeretezik_kozben(engine, module):
    pix, scene = _pix(), module.Jelenet(3, False)
    for i in range(50):
        zone = ZONE if i < 25 else ZONE.adjusted(0, 0, -100, -40)
        item = scene.step(i / 60, (LEFT, pix), (RIGHT, pix), i / 100)
        if i % 8 == 0:
            assert engine.image(zone, [item]).size() == zone.size()
