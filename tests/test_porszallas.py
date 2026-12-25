"""Áthelyezés, másolás, csomagolás: a fájl a porból a másik panelben áll össze (porszallas.py)."""
import os
import random

import pytest
from PyQt6.QtCore import QRect, Qt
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


@pytest.mark.parametrize("kind", ["move", "back", "copy", "born"])
def test_egy_ikon_utja(app, kind):
    a, b = QRect(80, 110, 96, 96), QRect(720, 110, 96, 96)
    if kind == "back":
        a, b = b, a
    pix = Kep.from_icon(document_icon("pdf"), a, 1.0).pix
    item = porszallas.Szallo(pix, None if kind == "born" else a, b, random.Random(4), keep=kind == "copy")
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
    monkeypatch.setattr(porszallas, "LONG", .7)
    monkeypatch.setattr(porszallas, "SHORT", .6)
    monkeypatch.setattr(porszallas, "BORN", .5)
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
    shared_ctrl.settings.remove("opt/move_dust")


def _clean(page):
    return not page.dust.runs and all(not v.unborn and not v.growing and getattr(v, "held", None) is None
                                      for one in (page, page.second) for v in (one.icons, one.tree))


@pytest.mark.parametrize("look", ["icons", "details", "rows"])
def test_athelyezes(app, panels, look):
    page, other, left, right, sounds = panels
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


def test_mas_latvany_nem_fut_mellette(app, panels, shared_ctrl, monkeypatch):
    """Alapból csak a porhatás látszik; kikapcsolva visszajönnek a régi látványok."""
    from PyQt6.QtCore import QPoint
    page, other, left, right, _sounds = panels
    for part in (page.fx, page.fx.scenes, page.glass, other.glass, page.sync.light):
        monkeypatch.setattr(part, "on", lambda _key: True)
    page.glass.moved.clear()                                                             # az előző tesztek azonos nevű fájljai
    page.fx.dropped(page.icons, QPoint(20, 20), left, QRect(0, 0, 90, 90), [f"{left}/a.txt"], False)
    page._transfer_to([f"{left}/a.txt"], right, True)
    assert _wait(app, lambda: page.dust.runs) and _wait(app, lambda: _clean(page))
    assert not page.fx.flights and not page.fx.waiting and not page.fx.flashes
    assert not page.glass.ghosts and "done" not in page.sync.states.values()
    page.fx.scenes.prepare_cut(page, [f"{left}/b.txt"])
    assert not page.fx.scenes.ready                                                      # törléskor is csak a porrá válás
    shared_ctrl.settings.setValue("opt/move_dust", False)
    shared_ctrl.settings.setValue("opt/glass_break", False)
    try:
        page.fx.arrived([f"{right}/a.txt"])
        page.fx.scenes.prepare_cut(page, [f"{left}/b.txt"])
        assert page.fx.waiting and page.fx.scenes.ready
        page.fx.scenes.ready = []
    finally:
        page.fx.waiting = []
        shared_ctrl.settings.remove("opt/glass_break")
