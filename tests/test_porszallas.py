"""Áthelyezés, másolás, csomagolás: a fájl a porból a másik panelben áll össze (porszallas.py)."""
import os
import random
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QRect, QSettings, Qt
from PyQt6.QtGui import QImage, QPainter

from kapocs import porszallas
from kapocs.fajlikonok import document_icon
from kapocs.meghajtok import Drive
from kapocs.szelfujas import Kep
from test_szelfujas import _fill, _wait


def _shot(item, u, size=(900, 330)):
    image = QImage(*size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    item.u = u
    p = QPainter(image)
    item.paint(p)
    p.end()
    return image


def _ink(image, rect):
    return sum(image.pixelColor(x, y).alpha() for x in range(rect.left(), rect.right(), 3)
               for y in range(rect.top(), rect.bottom(), 3))


@pytest.mark.parametrize("way", [porszallas.Szallo, porszallas.CsoSzallo])
@pytest.mark.parametrize("kind", ["move", "back", "copy", "born"])
def test_egy_ikon_utja(app, kind, way):
    a, b = QRect(80, 110, 96, 96), QRect(720, 110, 96, 96)
    if kind == "back":
        a, b = b, a
    pix = Kep.from_icon(document_icon("pdf"), a, 1.0).pix
    item = way(pix, None if kind == "born" else a, b, random.Random(4), keep=kind == "copy")
    full = _ink(_shot(porszallas.Szallo(pix, a, b, random.Random(4)), 0.0), a)
    start, end = _shot(item, 0.0), _shot(item, 1.0)
    assert _ink(start, b) == 0 and _ink(end, b) > .97 * full                       # a végén ép ikon áll a célban
    assert _ink(start, a) == (full if kind in ("move", "back") else 0)             # másoláskor az eredetit a lista rajzolja
    assert _ink(end, a) == 0
    half = _shot(item, .7)
    near, far = QRect(b.left() + 12, b.top() + 8, 22, 80), QRect(b.right() - 34, b.top() + 8, 22, 80)
    if kind == "back":                                                             # jobbról balra fordítva áll össze
        near, far = far, near
    assert _ink(half, near) > 1.4 * _ink(half, far)
    assert _ink(_shot(item, 0.0), b) == 0                                          # visszatekerve sincs ott semmi


@pytest.fixture
def panels(app, shared_ctrl, monkeypatch, tmp_path):
    """Két panel két mappával: (első, második, bal mappa, jobb mappa, hangok)."""
    sounds = []
    monkeypatch.setattr(porszallas, "play_sound", sounds.append)
    # videokártya nélkül is ugyanúgy kell működnie; a videokártyás kép próbái a test_homokcso.py-ban vannak
    monkeypatch.setattr(porszallas.CsoKep, "__init__",
                        lambda self, _on: self.__dict__.update(on=False, engine=None, picture=None))
    monkeypatch.setattr(porszallas, "SEEN", .4)
    monkeypatch.setattr(porszallas, "LONG", .7)
    monkeypatch.setattr(porszallas, "SHORT", .6)
    monkeypatch.setattr(porszallas, "BORN", .5)
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, "tube")                     # ez a fájl a csövet és a szelet próbálja
    shared_ctrl.settings.setValue(porszallas.COLOR_KEY, "sand")                     # az alap Homokáram próbái a végén vannak
    left, right = str(tmp_path / "bal"), str(tmp_path / "jobb")
    _fill(left, ["a.txt", "b.txt", "c.pdf"])
    _fill(right, ["k.txt", "z.txt"])
    w = shared_ctrl.window
    w.resize(1300, 800)
    w.show()
    w.open_folder(left, "bal")
    page = w.files_page
    page.b_split.setChecked(True)
    page.second.open_drive(Drive(right, right, "jobb"), right)
    for one in (page, page.second):
        one.set_mode("icons")
    assert _wait(app, lambda: page.view.isVisible() and page.second.view.isVisible()
                 and page.model.index(f"{left}/c.pdf").isValid() and page.second.model.index(f"{right}/z.txt").isValid())
    assert page.dust.shot is None
    yield page, page.second, left, right, sounds
    for run in list(page.dust.runs):
        run.stop()
    page.b_split.setChecked(False)
    for one in (page, page.second):
        one.set_mode("icons")
    for key in ("opt/move_dust", porszallas.STYLE_KEY, porszallas.COLOR_KEY):
        shared_ctrl.settings.remove(key)


def _clean(page):
    return not page.dust.runs and all(not v.unborn and not v.growing and getattr(v, "held", None) is None
                                      for one in (page, page.second) for v in (one.icons, one.tree))


@pytest.mark.parametrize("look", ["icons", "details", "rows", "wind"])
def test_athelyezes(app, panels, look, shared_ctrl):
    page, other, left, right, sounds = panels
    if look == "wind":                                                              # a régi, szeles út
        shared_ctrl.settings.setValue(porszallas.STYLE_KEY, "wind")
    if look == "details":
        for one in (page, other):
            one.set_mode("details")
    page.split.setOrientation(Qt.Orientation.Vertical if look == "rows" else Qt.Orientation.Horizontal)
    _wait(app, lambda: False, .1)
    try:
        page._transfer_to([f"{left}/b.txt"], right, True)
        assert _wait(app, lambda: page.dust.runs)
        run, = page.dust.runs
        item, = run.items
        assert type(item) is (porszallas.Szallo if look == "wind" else porszallas.CsoSzallo)
        assert os.path.exists(f"{right}/b.txt") and not os.path.exists(f"{left}/b.txt")      # a fájl már ott van
        assert other.view.unborn == {f"{right}/b.txt"}
        assert _wait(app, lambda: item.landed > 0)
        assert item.land and item.dst.top() >= other.view.viewport().mapTo(page.window(), other.view.rect().topLeft()).y() - 40
        if look == "rows":
            assert item.dst.top() > item.src.top()
        else:
            assert item.dst.left() > item.src.left()
        assert _wait(app, lambda: _clean(page)) and len(sounds) == 1
    finally:
        page.split.setOrientation(Qt.Orientation.Horizontal)


def test_masolas_az_eredeti_marad(app, panels):
    page, other, left, right, _sounds = panels
    page._transfer_to([f"{left}/a.txt", f"{left}/c.pdf"], right, False)
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert len(run.items) == 2 and all(item.keep and item.src is not None for item in run.items)
    assert page.view.held is None and not page.view.unborn                              # a forrásnál semmi nem mozdul
    assert _wait(app, lambda: _clean(page))
    assert sorted(os.listdir(left)) == ["a.txt", "b.txt", "c.pdf"] and os.path.exists(f"{right}/c.pdf")


def test_a_tobbi_ikon_megvarja_az_effektet(app, panels):
    """A művelet végén eltűnik az alsó folyamatsáv, és magasabb lesz a lista: a többi fájl ettől még nem ugorhat a megüresedett helyre."""
    page, _other, left, right, _sounds = panels
    assert _wait(app, lambda: f"{left}/b.txt" in page.view.places())                    # a lista már elrendezte
    page._transfer_to([f"{left}/a.txt"], right, True)
    assert _wait(app, lambda: page.dust.runs and page.view.held is not None)
    view, old = page.view, page.view.held[f"{left}/b.txt"]
    size = view.size()
    try:
        view.resize(size.width(), size.height() - 12)
        app.processEvents()
        assert view.held is not None and view.visualRect(view.model().index(f"{left}/b.txt")) == old
        view.resize(size.width() - 40, size.height())        # a szélességtől új sorokba rendeződik
        app.processEvents()
        assert view.held is None
    finally:
        view.resize(size)
    assert _wait(app, lambda: _clean(page))


def test_csomagolas_a_semmibol(app, panels):
    page, _other, left, _right, _sounds = panels
    page.ops.compress([f"{left}/a.txt"], f"{left}/csomag.zip", "zip")
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert run.targets == [f"{left}/csomag.zip"] and run.items[0].src is None
    assert _wait(app, lambda: run.items[0].landed > 0) and _wait(app, lambda: _clean(page))


def _zip(path, names):
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        for name in names:
            z.writestr(name, "x" * 2000)


def test_kicsomagolas_sajat_mappaba(app, panels):
    page, _other, left, _right, sounds = panels
    _zip(f"{left}/kepek.zip", ["egy.txt", "ketto.txt"])
    page.dust.unpacking((True, f"{left}/kepek.zip", f"{left}/kepek", True))                # amíg telik: halvány
    assert page.view.growing == {f"{left}/kepek"}
    page.dust.finished()
    assert not page.view.growing
    page.ops.extract([f"{left}/kepek.zip"], left, True)
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert run.targets == [f"{left}/kepek"] and run.items[0].src is None and run.items[0].ghost
    assert _wait(app, lambda: run.items[0].landed > 0) and _wait(app, lambda: _clean(page)) and len(sounds) == 1
    assert sorted(os.listdir(f"{left}/kepek")) == ["egy.txt", "ketto.txt"] and not page.view.growing


def test_kicsomagolas_helyben(app, panels):
    """Csak az új elemek állnak össze; ami már ott volt, az a helyén marad."""
    page, _other, left, _right, _sounds = panels
    _zip(f"{left}/ket.zip", ["uj1.txt", "uj2.txt"])
    page.ops.extract([f"{left}/ket.zip"], left, False)
    assert _wait(app, lambda: page.dust.runs)
    assert page.dust.runs[0].targets == [f"{left}/uj1.txt", f"{left}/uj2.txt"] and not page.view.growing
    assert _wait(app, lambda: _clean(page))
    with open(f"{left}/rossz.zip", "wb") as f:
        f.write(b"nem zip")
    page.ops.extract([f"{left}/rossz.zip"], left, False)                                   # sérült: nincs mit mutatni
    assert _wait(app, lambda: not page.ops.busy)
    _wait(app, lambda: False, .2)
    assert _clean(page)


@pytest.mark.parametrize("name, mode, column, down, seen", [
    ("aaa.zip", "icons", 0, False, True),                    # előbb a lista végére kerül, csak utána rendeződik előre
    ("aaa.zip", "details", 0, False, True),
    ("zzz.zip", "icons", 0, False, False),
    ("zzz.zip", "details", 0, False, False),
    ("zzz.zip", "details", 0, True, True),                   # fordított névsorban elöl van
    ("zzz.zip", "details", 3, True, True),                   # a legfrissebb elöl
    ("aaa.zip", "details", 1, False, None),                  # méret szerint: a hely előre nem tudható, de a homok biztosan fut
])
def test_csomagolas_sok_fajl_mellett(app, panels, name, mode, column, down, seen):
    """Ha az archívum nem látszana, a lista a helyén marad, és a panel közepén áll össze az ikonja."""
    page, _other, left, _right, sounds = panels
    page.b_split.setChecked(False)
    _fill(left, [f"m{n:03}.txt" for n in range(200)])
    page.set_mode(mode)
    page.tree.sortByColumn(column, Qt.SortOrder.DescendingOrder if down else Qt.SortOrder.AscendingOrder)
    try:
        assert _wait(app, lambda: page.model.rowCount(page.view.rootIndex()) == 203)
        _wait(app, lambda: False, .4)
        bar = page.view.verticalScrollBar()
        assert bar.maximum() > 0 and bar.value() == 0
        page.ops.compress([f"{left}/a.txt"], f"{left}/{name}", "zip")
        assert _wait(app, lambda: page.dust.runs)
        run, = page.dust.runs
        assert _wait(app, lambda: run.items[0].landed > 0) and run.items[0].land and len(sounds) == 1
        assert run.fixed == run.items[0].fade and seen in (None, not run.fixed)
        if run.fixed:
            port = page.view.viewport()
            assert run.items[0].dst.center() == port.mapTo(page.window(), port.rect().center())
        assert _wait(app, lambda: _clean(page)) and bar.value() == 0 and os.path.exists(f"{left}/{name}")
    finally:
        page.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)


@pytest.mark.parametrize("column, down", [(0, False), (3, True)])
def test_elobb_kerdezett_uj_fajl_is_a_helyere_kerul(app, panels, column, down):
    """Ha a homok hamarabb kérdez rá az új fájlra, mint a mappa figyelője, a Qt a lista végén hagyná."""
    page, _other, left, _right, _sounds = panels
    page.b_split.setChecked(False)
    _fill(left, [f"m{n:03}.txt" for n in range(200)])
    page.set_mode("details")
    page.tree.sortByColumn(column, Qt.SortOrder.DescendingOrder if down else Qt.SortOrder.AscendingOrder)
    try:
        assert _wait(app, lambda: page.model.rowCount(page.view.rootIndex()) == 203)
        _wait(app, lambda: False, 1.1)                                          # az új fájl dátuma későbbi legyen
        _fill(left, ["aaa.zip"])
        new = f"{left}/aaa.zip"
        assert page.model.index(new).row() == 203                               # ettől került a lista végére
        page.dust.placed([(None, new)], False)
        run, = page.dust.runs
        assert _wait(app, lambda: run.items[0].landed > 0) and not run.fixed
        assert page.model.index(new).row() == (1 if column == 0 else 0)         # a.txt után, illetve a legfrissebb elöl
        assert _wait(app, lambda: _clean(page))
        header = page.tree.header()
        assert header.sortIndicatorSection() == column                          # a rendezés jele nem változott
    finally:
        page.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)


def test_hosszu_masolas_halvany_amig_keszul(app, panels, monkeypatch):
    page, other, left, right, _sounds = panels
    monkeypatch.setattr(type(page.ops), "CHUNK", 1024)
    with open(f"{left}/nagy.iso", "wb") as f:
        f.write(b"x" * 1024 * 4000)                     # legyen idő szüneteltetni
    assert _wait(app, lambda: page.model.index(f"{left}/nagy.iso").isValid())
    page._transfer_to([f"{left}/nagy.iso"], right, False)
    page.ops.pause()
    assert _wait(app, lambda: page.ops._job.get("item"))
    page.dust.progress(dict(item=f"{right}/nagy.iso"))
    assert other.view.growing == {f"{right}/nagy.iso"}
    other.view.grab()
    page.ops.pause(False)
    assert _wait(app, lambda: page.dust.runs) and page.dust.runs[0].items[0].ghost and not other.view.growing
    assert _wait(app, lambda: _clean(page))
    page.ops.run([f"{left}/nagy.iso"], left, False)                                 # megszakítva nem marad halvány
    page.ops.pause()
    page.dust.progress(dict(item=f"{left}/nagy (2).iso"))
    assert page.view.growing
    page.ops.cancel()
    assert _wait(app, lambda: not page.ops.busy and _clean(page))


@pytest.mark.parametrize("look", ["icons", "details"])
def test_hosszu_muvelet_alatt_vegig_pereg(app, panels, monkeypatch, look):
    """A homok a művelet alatt végig látszik, annyit épít fel, amennyi kész, és a végén nem kezdi elölről."""
    page, other, left, right, _sounds = panels
    monkeypatch.setattr(porszallas, "WAIT", 0)
    other.set_mode(look)
    source, target = f"{left}/a.txt", f"{right}/uj.iso"
    with open(target, "w"):
        pass
    assert _wait(app, lambda: other.model.index(target).isValid())
    page.dust.launched([source], right, False)
    stats = dict(item=target, src=source, item_start=100, item_total=1000)
    page.dust.progress(dict(stats, done=350))
    stream = page.dust.stream
    assert stream.part == .25 and other.view.growing == {target}
    assert _wait(app, lambda: stream.isVisible() and stream.shown > .2 and stream.born.laid)
    assert stream.src is not None and stream.geometry().contains(stream.dst.center()) and stream.born.laid < .3 * len(stream.born.cells)
    assert not stream.grab().isNull()
    page.ops.pause()
    app.processEvents()
    before = stream.t
    _wait(app, lambda: False, .15)
    assert stream.t == before                                                       # szünetben a homok is áll
    page.ops.pause(False)
    other.go(left)                                                                  # a cél nem látszik: nem rajzol
    assert _wait(app, lambda: stream.isHidden())
    other.go(right)
    page.dust.progress(dict(stats, done=1090))
    assert _wait(app, lambda: stream.isVisible() and stream.shown > .7)
    page.dust.placed([(source, target)], False)
    assert page.dust.stream is None and not page.dust.runs and _clean(page)
    page.dust.launched([source], right, False)
    page.dust.progress(dict(stats, done=350))
    page.dust.finished()                                                            # megszakítva semmi nem marad ott
    assert page.dust.stream is None and _wait(app, lambda: _clean(page))


@pytest.mark.parametrize("look", ["icons", "details"])
def test_hosszu_athelyezesnel_a_forras_lebomlik(app, panels, monkeypatch, look):
    """Amennyi a célban felépült, annyi hiányzik a forrásból; másoláskor és megszakítás után az eredeti ép."""
    page, other, left, right, _sounds = panels
    monkeypatch.setattr(porszallas, "WAIT", 0)
    page.set_mode(look)
    source, target = f"{left}/a.txt", f"{right}/uj.iso"
    with open(target, "w"):
        pass
    assert _wait(app, lambda: other.model.index(target).isValid())
    stats = dict(item=target, src=source, item_start=0, item_total=100, done=50)
    page.dust.launched([source], right, False)
    page.dust.progress(stats)
    assert _wait(app, lambda: page.dust.stream.isVisible() and page.dust.stream.shown > .4)
    assert page.dust.stream.left is None and not page.view.leaving                   # másolás: marad
    page.dust.launched([source], right, True)
    page.dust.progress(dict(stats, move=True))
    stream = page.dust.stream
    assert _wait(app, lambda: stream.isVisible() and stream.shown > .45)
    stream.grab()
    assert page.view.leaving == {source} and abs(stream.left.laid / len(stream.left.cells) - stream.shown) < .1
    image = stream.left.shape.toImage()
    high, low = QRect(0, 0, image.width(), image.height() * 3 // 10), QRect(0, image.height() * 7 // 10, image.width(), image.height() * 3 // 10)
    full = stream.left.pix.toImage()
    assert _ink(image, high) < .1 * _ink(full, high) and _ink(image, low) > .9 * _ink(full, low)      # felülről fogy
    page.view.grab()
    page.dust.finished()                                                            # megszakítva: megint ép
    assert not page.view.leaving and _clean(page)
    page.dust.launched([source], right, True)
    page.dust.progress(dict(stats, done=99, move=True))
    assert _wait(app, lambda: page.dust.stream.isVisible() and page.dust.stream.shown > .7)
    os.remove(source)
    page.dust.placed([(source, target)], True)
    assert not page.dust.runs and page.view.unborn == {source} and not page.view.leaving   # nem kezdi elölről
    assert not other.view.unborn and not other.view.growing                         # az új rögtön ép
    assert _wait(app, lambda: _clean(page))


@pytest.mark.parametrize("move", [False, True])
@pytest.mark.parametrize("style", ["tube", "wind", "whirl"])
def test_hamar_kesz_muveletnel_is_vegigmegy(app, panels, shared_ctrl, monkeypatch, style, move):
    """A másolás egy pillanat alatt kész, a látvány akkor is SEEN ideig tart, és nem kezdi elölről."""
    page, other, left, right, sounds = panels
    monkeypatch.setattr(porszallas, "WAIT", 0)
    monkeypatch.setattr(porszallas, "SEEN", 2.4)
    source, target, neighbour = f"{left}/a.txt", f"{right}/uj.iso", f"{left}/b.txt"
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, style)
    try:
        page.dust.launched([source], right, move)
        _fill(right, ["uj.iso"])
        assert _wait(app, lambda: other.model.index(target).isValid())
        page.dust.progress(dict(item=target, src=source, item_start=0, item_total=100, done=30, move=move))
        stream = page.dust.stream
        assert _wait(app, lambda: stream.isVisible() and stream.lit > .25)
        place = page.view.visualRect(page.model.index(neighbour))
        begin = time.monotonic() - stream.lit
        if move:
            os.remove(source)
        page.dust.placed([(source, target)], move)
        assert not page.dust.runs and stream.ending and not stream.over and other.view.leaving == {target} and len(sounds) == 1
        shown = stream.shown
        assert _wait(app, lambda: stream.shown > shown + .2) and not stream.grab().isNull()
        if move:                                                                    # a szomszéd addig nem csúszik a helyére
            assert not page.model.index(source).isValid() and page.view.visualRect(page.model.index(neighbour)) == place
        assert _wait(app, lambda: _clean(page) and not other.view.leaving) and page.view.held is None
        assert 1.9 < time.monotonic() - begin < 4
    finally:
        shared_ctrl.settings.remove(porszallas.STYLE_KEY)


def test_megszakitva_nem_megy_tovabb(app, panels, monkeypatch):
    page, other, left, right, _sounds = panels
    monkeypatch.setattr(porszallas, "WAIT", 0)
    page.dust.launched([f"{left}/a.txt"], right, True)
    _fill(right, ["uj.iso"])
    assert _wait(app, lambda: other.model.index(f"{right}/uj.iso").isValid())
    page.dust.progress(dict(item=f"{right}/uj.iso", src=f"{left}/a.txt", item_start=0, item_total=100, done=30, move=True))
    assert _wait(app, lambda: page.dust.stream.isVisible() and page.dust.stream.lit > .25)
    page.dust.finished()
    assert _clean(page) and not page.view.leaving and not other.view.leaving and page.view.held is None


@pytest.mark.parametrize("move", [False, True])
@pytest.mark.parametrize("seen", [True, False])
def test_zart_mappaba_is_latszik(app, panels, move, seen):
    """A mappa ikonjára ejtve a fájl a mappába száll; ha a mappa sehol nem látszik, akkor a panel közepén tűnik el."""
    page, _other, left, _right, sounds = panels
    folder = f"{left}/mappa" if seen else os.path.join(os.path.dirname(left), "mashol", "mappa")
    os.makedirs(folder)
    if seen:
        assert _wait(app, lambda: page.model.index(folder).isValid() and not page.view.visualRect(page.model.index(folder)).isEmpty())
    page._transfer_to([f"{left}/a.txt", f"{left}/c.pdf"], folder, move)
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    port = page.view.viewport()
    assert _wait(app, lambda: run.items[0].u > .3) and len(run.items) == 2
    aim = page.view.visualRect(page.model.index(folder)) if seen else port.rect().adjusted(60, 60, -60, -60)
    aim = aim.translated(port.mapTo(page.window(), port.rect().topLeft()))
    assert all(item.fade and item.land and aim.contains(item.dst.center()) for item in run.items)
    assert _wait(app, lambda: _clean(page)) and len(sounds) == 1 and sorted(os.listdir(folder)) == ["a.txt", "c.pdf"]


def test_hosszu_csomagolas_alatt_is_pereg(app, panels, monkeypatch):
    page, _other, left, _right, _sounds = panels
    monkeypatch.setattr(porszallas, "WAIT", 0)
    half = f"{left}/uj.zip{porszallas.PART}"
    with open(half, "w"):
        pass
    assert _wait(app, lambda: page.model.index(half).isValid())
    page.dust.unpacking((False, f"{left}/uj.zip", left, (f"{left}/a.txt", False, 1)))
    page.dust.percent(40)
    assert page.dust.stream.part == .4 and page.view.growing == {half}
    assert _wait(app, lambda: page.dust.stream.isVisible() and page.dust.stream.shown > .3)
    page.dust.finished()
    assert page.dust.stream is None and _clean(page)


def test_hosszu_helyben_kibontas_alatt_is_pereg(app, panels, monkeypatch):
    page, _other, left, _right, _sounds = panels
    monkeypatch.setattr(porszallas, "WAIT", 0)
    page.dust.unpacking((True, f"{left}/a.txt", left, False, os.listdir(left)))
    page.dust.percent(10)
    stream = page.dust.stream
    assert stream is not None and not stream.target
    assert _wait(app, lambda: stream.isVisible() and stream.shown > .05)
    assert not page.view.growing
    with open(f"{left}/film.mkv", "w"):
        pass
    assert _wait(app, lambda: stream.target == f"{left}/film.mkv")                  # új százalék nélkül is átáll
    assert page.dust.stream.target == f"{left}/film.mkv" and page.dust.stream.part == .1
    assert page.view.growing == {f"{left}/film.mkv"}
    page.dust.finished()
    _wait(app, lambda: False, .1)
    assert page.dust.stream is None and _clean(page) and not page.dust.late.isActive()


def test_ha_nem_latszik_a_cel_a_panel_szeleig_szall(app, panels):
    page, other, left, right, _sounds = panels
    for n in range(120):
        open(f"{right}/m{n:03}.txt", "w").close()
    with open(f"{left}/zz.txt", "w"):
        pass
    assert _wait(app, lambda: other.model.index(f"{right}/m119.txt").isValid() and page.model.index(f"{left}/zz.txt").isValid())
    _wait(app, lambda: False, .2)
    page._transfer_to([f"{left}/zz.txt"], right, True)
    assert _wait(app, lambda: page.dust.runs and page.dust.runs[0].view.model().index(f"{right}/zz.txt").isValid())
    run = page.dust.runs[0]
    assert _wait(app, lambda: not run.items[0].land)
    port = other.view.viewport()
    assert run.items[0].dst.center().y() <= port.mapTo(page.window(), port.rect().bottomLeft()).y() + 2
    assert _wait(app, lambda: _clean(page))


def test_felbehagyva_is_latszik_a_fajl(app, panels, monkeypatch):
    page, other, left, right, _sounds = panels
    monkeypatch.setattr(porszallas, "LONG", 60)                                          # magától nem érhet véget
    page._transfer_to([f"{left}/a.txt"], right, True)
    assert _wait(app, lambda: page.dust.runs)
    other.go(left)                                                                       # közben másik mappa nyílt ott
    assert _wait(app, lambda: _clean(page))
    other.go(right)
    page._transfer_to([f"{left}/b.txt"], right, True)
    assert _wait(app, lambda: page.dust.runs)
    page._transfer_to([f"{right}/b.txt"], left, True)                                    # rögtön vissza
    assert _wait(app, lambda: os.path.exists(f"{left}/b.txt") and len(page.dust.runs) == 1)
    page.b_split.setChecked(False)
    assert _wait(app, lambda: _clean(page))


def test_kikapcsolva(app, panels, shared_ctrl):
    page, _other, left, right, sounds = panels
    shared_ctrl.settings.setValue("opt/move_dust", False)
    page._transfer_to([f"{left}/a.txt"], right, True)
    assert _wait(app, lambda: os.path.exists(f"{right}/a.txt") and not page.ops.busy)
    _wait(app, lambda: False, .2)
    assert _clean(page) and not sounds


@pytest.mark.parametrize("dust", [True, False])
def test_mas_latvany_nincs(app, panels, shared_ctrl, monkeypatch, dust):
    """A fájlműveleteknek csak a homok a látványa: minden üveghatást bekapcsolva sem fut más, homok nélkül sem."""
    page, other, left, right, _sounds = panels
    for part in (page.fx, page.fx.scenes, page.glass, other.glass, page.sync.light):
        monkeypatch.setattr(part, "on", lambda key: key not in ("fThread", "fBridge"))  # ezek a kijelölést mutatják
    monkeypatch.setattr(other.tools, "remember", lambda *_: None)
    shared_ctrl.settings.setValue("opt/move_dust", dust)
    shared_ctrl.settings.setValue("opt/glass_break", False)
    drawn = []
    monkeypatch.setattr(page.fx, "wake", lambda: drawn.append(1))
    try:
        page._transfer_to([f"{left}/a.txt"], right, True)
        assert _wait(app, lambda: os.path.exists(f"{right}/a.txt") and not page.ops.busy)
        assert not dust or _wait(app, lambda: page.dust.runs)
        page._delete_paths([f"{left}/b.txt"])
        assert _wait(app, lambda: _clean(page)) and not os.path.exists(f"{left}/b.txt")
        _wait(app, lambda: False, .2)
        assert not drawn and not page.fx.isVisible()
        assert not page.sync.states and not page.fill.loads
    finally:
        shared_ctrl.settings.remove("opt/glass_break")


def _hues(image):
    """A jól látható, élénk képpontok színárnyalatai (0–359)."""
    out = []
    for x in range(200, 700, 2):
        for y in range(0, image.height(), 2):
            c = image.pixelColor(x, y)
            if c.alpha() > 120 and c.hsvSaturation() > 110:
                out.append(c.hsvHue())
    return out


def test_a_homok_szinei(app):
    """Az alap képpontra a régi, az ismeretlen szín is az; a többinél a szemek a választott árnyalatúak."""
    a, b = QRect(80, 110, 96, 96), QRect(720, 110, 96, 96)
    pix = Kep.from_icon(document_icon("pdf"), a, 1.0).pix

    def shot(shades):
        return _shot(porszallas.Szallo(pix, a, b, random.Random(4), shades=shades), .45)
    keys = [key for key, _label, _shades in porszallas.COLORS]
    assert keys[:2] == ["rainbow", "sand"] and len(set(keys)) == 8 and porszallas.tones("sand") == porszallas.tones("nincs ilyen") == ()
    assert shot(()) == _shot(porszallas.Szallo(pix, a, b, random.Random(4)), .45)
    for key, low, high in (("gold", 25, 60), ("turquoise", 165, 200), ("emerald", 135, 170), ("purple", 250, 285)):
        hues = _hues(shot(porszallas.tones(key)))
        assert len(hues) > 100 and sum(low <= h <= high for h in hues) > .95 * len(hues), key
    rainbow = _hues(shot(porszallas.tones("rainbow")))
    assert len({h // 60 for h in rainbow}) >= 5


def test_a_valasztott_szin_a_valodi_muveleteknel(app, panels, shared_ctrl, monkeypatch):
    page, other, left, right, _sounds = panels
    monkeypatch.setattr(porszallas, "WAIT", 0)
    gold = list(porszallas.tones("gold"))
    source, target = f"{left}/a.txt", f"{right}/uj.iso"
    stats = dict(item=target, src=source, item_start=0, item_total=100, done=50)
    with open(target, "w"):
        pass
    assert _wait(app, lambda: other.model.index(target).isValid())

    def stream():
        page.dust.launched([source], right, False)
        page.dust.progress(stats)
        assert _wait(app, lambda: page.dust.stream.isVisible() and page.dust.stream.born.laid)
        inks = {c.name() for c in page.dust.stream.inks}
        assert not page.dust.stream.grab().isNull()
        page.dust.finished()
        return inks
    try:
        assert not stream() & set(gold)                                             # homokszínnel
        shared_ctrl.settings.setValue(porszallas.COLOR_KEY, "gold")
        assert stream() == set(gold)
        page._transfer_to([f"{left}/b.txt"], right, True)
        assert _wait(app, lambda: page.dust.runs)
        assert [c.name() for c in page.dust.runs[0].items[0].shades] == gold
        assert _wait(app, lambda: _clean(page))
    finally:
        shared_ctrl.settings.remove(porszallas.COLOR_KEY)


@pytest.mark.parametrize("down", [False, True])
def test_hosszu_muvelet_fatyla(app, down):
    """A fátyol a két ikon közt végig látszik, a választott színben, elfér a rajzterületen, és mozog."""
    from types import SimpleNamespace
    from PyQt6.QtWidgets import QWidget
    page = QWidget()
    page.ctrl = SimpleNamespace(settings=SimpleNamespace(value=lambda key, default="": "gold"))
    stream = porszallas.Folyam(SimpleNamespace(page=page), "a", "b")
    stream.timer.stop()
    stream.src = QRect(200, 100, 80, 80)
    stream.dst = QRect(200, 700, 80, 80) if down else QRect(800, 100, 80, 80)
    assert len(stream.grains) == 1500

    def veil(t):
        stream.t = t
        image = QImage(1100, 900, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        stream._veil(p)
        p.end()
        return image
    first = veil(3.0)
    seen = [(x, y) for x in range(0, 1100, 4) for y in range(0, 900, 4) if first.pixelColor(x, y).alpha() > 25]
    zone = QRect(stream.src).united(stream.dst).adjusted(-94, -94, 94, 94)          # ekkora a homok rajzterülete (step)
    assert seen and all(zone.contains(x, y) for x, y in seen)
    along = {(y if down else x) // 50 for x, y in seen}
    assert along >= set(range(7, 13)) | ({14} if down else {15})                    # nem szakad meg félúton
    assert all(25 <= first.pixelColor(x, y).hsvHue() <= 60 for x, y in seen[::7] if first.pixelColor(x, y).alpha() > 60)
    assert veil(3.0) == first and veil(3.4) != first
    # A stream az owneren át a szülőre is hivatkozik. A szülő bontsa le
    # a gyerekét, különben a gyerek törlése közben a szülő is felszabadulhat.
    page.deleteLater()


def test_homokszin_a_beallitasokban(app, shared_ctrl):
    shared_ctrl.settings.remove(porszallas.COLOR_KEY)
    shared_ctrl.settings.setValue(porszallas.STYLE_KEY, "tube")
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    app.processEvents()
    box = form.dust_color
    assert box.count() == 9 and box.currentData() == "rainbow"                      # ez az alap
    assert porszallas.tones("#26aabb")[0] == "#26aabb"
    form.transfer_glass.setChecked(False)
    form.move_dust.setChecked(False)
    assert not box.isEnabled()
    form.transfer_glass.setChecked(True)
    form.move_dust.setChecked(True)
    box.setCurrentIndex(box.findData("ember"))
    form.copy_try.click()                                                           # mentés előtt is az új szín
    effect = shared_ctrl.window.findChild(porszallas.Proba)
    assert [c.name() for c in effect.items[0].shades] == list(porszallas.tones("ember"))
    assert not shared_ctrl.settings.value(porszallas.COLOR_KEY, "")
    effect.stop()
    form.accept()
    try:
        assert porszallas.chosen(shared_ctrl) == porszallas.tones("ember")
    finally:
        for key in (porszallas.STYLE_KEY, porszallas.COLOR_KEY, "opt/move_dust", "opt/glass_break", "opt/glass_break_sound"):
            shared_ctrl.settings.remove(key)


@pytest.mark.parametrize("lit, expected", [(0.1, 1), (porszallas.LIT, 0)])
def test_helyben_kibontas_meglevo_mappaba(app, panels, monkeypatch, lit, expected):
    page, _other, left, _right, _sounds = panels
    monkeypatch.setattr(porszallas, "WAIT", 0)
    dust = page.dust
    dust.unpacking((True, f"{left}/a.txt", left, False, os.listdir(left)))
    dust.percent(90)
    stream = dust.stream
    assert _wait(app, lambda: stream.isVisible())
    stream.lit, stream.shown = lit, .9
    dust.placed([], False)
    assert len(dust.runs) == expected
    assert all(run.fixed for run in dust.runs)
    assert not page.view.unborn


def test_darabok_es_hibas_kibontas_jelzese(app, tmp_path, monkeypatch):
    from kapocs import fajlkezelo
    ops = fajlkezelo.FileOps()
    monkeypatch.setattr(ops, "_start", lambda work: work())
    parts = [tmp_path / f"film.part{i}.rar" for i in (1, 2)]
    for part in parts:
        part.touch()
    calls, events = [], []
    ops.sig_placed.connect(lambda pairs, move: events.append(pairs))

    def extract(path, dest, password, progress):
        calls.append(path)
        if len(calls) > 1:
            (tmp_path / "felkesz").touch()
            raise ValueError("hibás archívum")

    monkeypatch.setattr(fajlkezelo, "extract_archive", extract)
    ops.extract(list(map(str, parts)), str(tmp_path), False)
    assert calls == [str(parts[0])] and events == [[]]
    ops.extract([str(parts[1])], str(tmp_path), False)
    assert calls == [str(parts[0])] * 2 and events == [[]]


def test_egyeni_forgoszel_szin(app, shared_ctrl, monkeypatch):
    from kapocs.forgoszel import ForgoszelProba
    settings = shared_ctrl.settings
    keys = (porszallas.STYLE_KEY, porszallas.COLOR_KEY, "opt/move_dust", "opt/glass_break_sound")
    saved = {k: settings.value(k) for k in keys}
    try:
        shared_ctrl.show_settings("glass")
        form = shared_ctrl.window.settings_form
        form.move_dust.setChecked(True)
        form.glass_break_sound.setChecked(False)
        form.dust_style.setCurrentIndex(form.dust_style.findData("whirl"))
        box = form.dust_color
        monkeypatch.setattr(form, "_ask_color", lambda *_: "#26aabb")
        box.setCurrentIndex(box.count() - 1)
        box.activated.emit(box.currentIndex())
        form.copy_try.click()
        effect = form._demo_effect
        assert isinstance(effect, ForgoszelProba)
        assert effect.shades[0].name() == "#26aabb"
        effect.stop()
        form.accept()
        assert porszallas.dust_style(shared_ctrl) == "whirl"
        assert porszallas.chosen(shared_ctrl)[0] == "#26aabb"
    finally:
        for key, value in saved.items():
            if value is None:
                settings.remove(key)
            else:
                settings.setValue(key, value)


# ---------------------------------------------------------------- az alap: szivárványszínű Homokáram
@pytest.mark.parametrize("saved, style, color", [
    ({}, "sandflow", "rainbow"),                                         # friss telepítés
    ({"style": "tube", "color": "sand"}, "sandflow", "rainbow"),         # a régi alap, ahogy a Beállítások kiírta
    ({"style": "tube"}, "sandflow", "rainbow"),
    ({"color": "sand"}, "sandflow", "rainbow"),
    ({"style": "tube", "color": "gold"}, "tube", "gold"),                # saját választás: marad
    ({"style": "whirl", "color": "sand"}, "whirl", "sand"),
    ({"style": "wind"}, "wind", "sand"),                                 # szín nélkül is a megszokott homokszín marad
    ({"style": "sandflow", "color": "sand"}, "sandflow", "sand"),
    ({"color": "#204060"}, "sandflow", "#204060")])
def test_uj_alap_a_szivarvanyos_homokaram(tmp_path, saved, style, color):
    settings = QSettings(str(tmp_path / "beallitas.ini"), QSettings.Format.IniFormat)
    keys = {"style": porszallas.STYLE_KEY, "color": porszallas.COLOR_KEY}
    for name, value in saved.items():
        settings.setValue(keys[name], value)
    porszallas.take_new_default(settings)
    ctrl = SimpleNamespace(settings=settings)
    assert porszallas.dust_style(ctrl) == style and porszallas.chosen(ctrl) == porszallas.tones(color)
    # az átállás egyszeri: aki utána visszaválasztja a csövet és a homokszínt, annál az marad
    settings.setValue(porszallas.STYLE_KEY, "tube")
    settings.setValue(porszallas.COLOR_KEY, "sand")
    porszallas.take_new_default(settings)
    assert porszallas.dust_style(ctrl) == "tube" and porszallas.chosen(ctrl) == ()


def test_az_alap_a_valasztokban_is_az_elso():
    assert porszallas.STYLES[0] == ("sandflow", "Homokáram (alap)") and porszallas.COLORS[0][:2] == ("rainbow", "Szivárvány (alap)")
    assert len(porszallas.tones("rainbow")) == 8 and porszallas.tones("sand") == ()
    for name, own in vars(porszallas).items():                           # mindenhol egy alap van, és minden szín egyszer szerepel
        if name == "STYLES" or name.endswith("COLORS"):
            assert [label.endswith("(alap)") for _key, label, *_ in own] == [True] + [False] * (len(own) - 1), name
            assert len({key for key, *_ in own}) == len(own), name


def test_alapbol_homokarammal_megy_minden(app, panels, shared_ctrl, monkeypatch):
    """Beállítás nélkül a másolás, az áthelyezés, a be- és kicsomagolás és a törlés is a szivárványos Homokáram."""
    from kapocs import homokaram, szelfujas
    page, other, left, right, _sounds = panels
    monkeypatch.setattr(porszallas, "WAIT", 5)
    monkeypatch.setattr(szelfujas, "play_sound", lambda *_a: None)
    for key in (porszallas.STYLE_KEY, porszallas.COLOR_KEY):
        shared_ctrl.settings.remove(key)
    rainbow = list(porszallas.tones("rainbow"))

    def names(shades):
        return [shade.name() for shade in shades]
    for name, move in (("a.txt", False), ("b.txt", True)):
        page._transfer_to([f"{left}/{name}"], right, move)
        assert _wait(app, lambda: page.dust.runs)
        item, = page.dust.runs[0].items
        assert type(item) is homokaram.SZALLO and names(item.shades) == rainbow
        assert _wait(app, lambda: _clean(page), 12)
        assert os.path.exists(f"{right}/{name}") and os.path.exists(f"{left}/{name}") is not move
    page.ops.compress([f"{left}/a.txt"], f"{left}/csomag.zip", "zip")
    assert _wait(app, lambda: page.dust.runs)
    pack = page.dust.runs[0]
    assert type(pack) is homokaram.CSOMAGOLAS and names(pack.shades) == rainbow
    assert _wait(app, lambda: _clean(page), 12)
    _zip(f"{left}/kepek.zip", ["egy.txt"])
    page.ops.extract([f"{left}/kepek.zip"], left, True)
    assert _wait(app, lambda: page.dust.runs) and type(page.dust.runs[0]) is homokaram.CSOMAGOLAS
    assert _wait(app, lambda: _clean(page), 12) and os.listdir(f"{left}/kepek") == ["egy.txt"]
    page._delete_paths([f"{left}/a.txt"])
    gone, = page.window().findChildren(homokaram.TORLES)
    assert names(gone.shades) == rainbow and not os.path.exists(f"{left}/a.txt")
    gone.stop()
