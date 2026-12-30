"""Kapocs polc: elemek, meglétük, húzás, műveletek, azonos nevű fájlok, zárolás."""
import json
import os
import tarfile
import threading
import time
import zipfile
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QMimeData, QPoint, QPointF, QSettings, Qt, QUrl
from PyQt6.QtGui import QDragEnterEvent, QDropEvent
from PyQt6.QtTest import QTest

from kapocs import polc
from kapocs.archivum import make_archive
from kapocs.utkozes import distinct_names, transfer


def wait(app, ready, seconds=10):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        app.processEvents()
        time.sleep(.01)
    assert ready()


def make(folder, *names, text="tartalom"):
    os.makedirs(folder, exist_ok=True)
    out = []
    for name in names:
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        out.append(path)
    return out


@pytest.fixture
def items(app, tmp):
    st = QSettings(os.path.join(tmp, "polc.ini"), QSettings.Format.IniFormat)
    found = polc.ShelfList(st)
    yield found
    wait(app, lambda: not found.busy)


@pytest.fixture
def shelf(shared_ctrl, app):
    s = shared_ctrl.shelf
    s.list.remove(list(s.list.paths))
    s.settings.setValue("glass/reduced", True)
    from kapocs import felulet
    felulet.load(s.settings)
    s.settings.setValue("opt/shelf_tab", True)                        # a közös próbaablakban ki van kapcsolva (conftest.py)
    s.apply()
    yield s
    wait(app, lambda: not s.ops.busy and not s.list.busy)
    s.list.remove(list(s.list.paths))
    s.list.before = []
    s.page.tools.stack.clear()                                        # a másolások visszavonása ne maradjon a menüben
    s.drop_window()
    for key in ("glass/reduced", polc.SIDE, polc.PLACE, "opt/shelf"):
        s.settings.remove(key)
    s.settings.setValue("opt/shelf_tab", False)
    felulet.load(s.settings)
    s.apply()


# ---------------------------------------------------------------- az elemek
def test_utvonalak_tisztitasa():
    assert polc.clean(["/a/b/", "/a/b", "rossz", 5, None, "/", "/a/../c", "/x\0y"]) == ["/a/b", "/c"]
    assert polc.outermost(["/a", "/a/b/c", "/ab", "/d/e", "/d/e/f"]) == ["/a", "/ab", "/d/e"]
    st = lambda text: SimpleNamespace(value=lambda *_: text)
    assert polc.load(st("{hibás")) == [] and polc.load(st('{"a": 1}')) == []
    assert polc.load(st('["/a", 3, "/a", "/b"]')) == ["/a", "/b"]


def test_melyik_meghajton_van():
    points = sorted({"/", "/mnt/nas", "/mnt/nas/mely", "/mnt/n"}, key=len, reverse=True)
    assert polc.mount_of("/mnt/nas/mely/x", points) == "/mnt/nas/mely"
    assert polc.mount_of("/mnt/nas2/x", points) == "/" and polc.mount_of("/mnt/nas", points) == "/mnt/nas"


def test_felvetel_levetel_visszatetel_es_mentes(app, items, tmp):
    a, b = make(tmp, "a.txt", "b.txt")
    assert items.add([a, b, a]) == (2, 0) and items.add([a]) == (0, 0)
    assert polc.load(items.settings) == [a, b]                        # újraindítás után is megvan
    items.remove([a])
    assert items.paths == [b] and os.path.exists(a)                   # az eredeti fájl megmarad
    items.restore()
    assert items.paths == [a, b]
    items.remove(items.paths)
    assert items.settings.value(polc.ITEMS) is None


def test_legfeljebb_ennyi_elem(app, items, monkeypatch):
    monkeypatch.setattr(polc, "MOST", 3)
    assert items.add([f"/nincs/{n}" for n in range(5)]) == (3, 2) and len(items.paths) == 3


def test_eltunt_es_visszatert_fajl(app, items, tmp):
    a, = make(tmp, "a.txt")
    items.add([a, tmp])
    wait(app, lambda: len(items.states) == 2)
    assert items.states[a] == (polc.OK, False, 8) and items.states[tmp][:2] == (polc.OK, True)
    os.rename(a, a + "x")
    items.check()
    wait(app, lambda: not items.usable(a))
    assert items.states[a][0] == polc.MISSING and a in items.paths    # szól róla, de magától nem veszi le
    os.rename(a + "x", a)
    items.check()
    wait(app, lambda: items.usable(a))


def test_nem_valaszolo_meghajto_nem_tart_fel(app, items, monkeypatch):
    """A megakadt NAS elemei megkapják a jelzést, a többi meghajtó fájljai közben használhatók."""
    release, started = threading.Event(), threading.Event()

    nas_checks = []

    def probe(path):
        if path.startswith("/nas"):
            nas_checks.append(path)
            started.set()
            assert release.wait(30)
        return polc.OK, path == "/usr", 0

    monkeypatch.setattr(polc, "mount_points", lambda: ["/nas", "/"])
    monkeypatch.setattr(polc, "state_of", probe)
    # A helyi ellenőrzés befejezése után járjon le az időzítő, a gép terhelésétől függetlenül.
    items.late.setInterval(30000)
    try:
        start = time.monotonic()
        items.add(["/nas/film.mkv", "/usr"])
        assert time.monotonic() - start < 1
        wait(app, lambda: started.is_set() and "/usr" in items.states)
        assert items.late.isActive() and items.usable("/usr")
        items.late.start(0)
        wait(app, lambda: items.states.get("/nas/film.mkv", ("",))[0] == polc.SILENT)
        assert items.usable("/usr") and not items.usable("/nas/film.mkv")
        items.check()
        assert "/nas" in items.busy
    finally:
        release.set()
    wait(app, lambda: not items.busy)
    assert items.usable("/nas/film.mkv") and nas_checks == ["/nas/film.mkv"]


def test_athelyezest_es_atnevezest_koveti(app, items):
    items.add(["/a/kep.jpg", "/a/mappa/x.txt", "/ab/y"])
    items.moved([("/a/kep.jpg", "/b/kep.jpg"), ("/a/mappa", "/c/uj"), ("", "/z")])
    assert items.paths == ["/b/kep.jpg", "/c/uj/x.txt", "/ab/y"]


# ---------------------------------------------------------------- azonos nevek
def test_azonos_nevek_az_archivumban(tmp):
    a, = make(os.path.join(tmp, "a"), "kep.jpg", text="első")
    b, = make(os.path.join(tmp, "b"), "kep.jpg", text="második")
    make(os.path.join(tmp, "c", "m"), "x", text="cx")
    make(os.path.join(tmp, "d", "m", "al"), "x", text="dx")
    sources = [a, b, os.path.join(tmp, "c", "m"), os.path.join(tmp, "d", "m")]
    z, t = os.path.join(tmp, "p.zip"), os.path.join(tmp, "p.tar.gz")
    make_archive(sources, z, "zip")
    make_archive(sources, t, "tar.gz")
    want = {"kep.jpg": "első", "kep (1).jpg": "második", "m/x": "cx", "m (1)/al/x": "dx"}
    with zipfile.ZipFile(z) as f:
        assert {n: f.read(n).decode() for n in f.namelist() if not n.endswith("/")} == want
    with tarfile.open(t) as f:
        assert {m.name: f.extractfile(m).read().decode() for m in f if m.isfile()} == want


def test_azonos_nevek_kulon_nevet_kapnak():
    assert distinct_names(["/a/k.jpg", "/b/k.jpg", "/c/k.jpg", "/d/kb.jpg"], "/z", False) == {
        "/b/k.jpg": "ka.jpg", "/c/k.jpg": "kc.jpg"}
    assert distinct_names(["/a/k.jpg", "/b/m.jpg"], "/z", True) == {}
    # áthelyezéskor a célban lévő a helyén marad, a másik kap új nevet
    assert distinct_names(["/b/k.jpg", "/z/k.jpg"], "/z", True) == {"/b/k.jpg": "ka.jpg"}


@pytest.mark.parametrize("move", [False, True])
def test_felulirasnal_sem_vesz_el_egyik_sem(app, tmp, move):
    """Két mappából jött, azonos nevű fájl felülírással: eddig a második a frissen átmásolt elsőt írta felül."""
    from kapocs.fajlkezelo import FileOps
    a, = make(os.path.join(tmp, "a"), "kep.jpg", text="első")
    b, = make(os.path.join(tmp, "b"), "kep.jpg", text="második")
    dest = os.path.join(tmp, "cel")
    make(dest, "kep.jpg", text="régi")
    ops = FileOps()
    assert transfer(ops, None, [a, b], dest, move, asker=lambda *_: ("overwrite", True))
    wait(app, lambda: not ops.busy)
    got = {n: open(os.path.join(dest, n), encoding="utf-8").read() for n in os.listdir(dest)}
    assert got == {"kep.jpg": "első", "kepa.jpg": "második"}
    assert os.path.exists(a) is not move


# ---------------------------------------------------------------- az ablak
def test_nyitas_zaras_es_a_ful(shelf, app):
    wait(app, lambda: shelf.ready)
    shelf.apply()
    assert shelf.tab is not None and shelf.tab.isVisible() and not shelf.is_open()
    screen = shelf.tab.screen().geometry()
    assert shelf.tab.geometry().right() == screen.right()
    QTest.mouseClick(shelf.tab, Qt.MouseButton.LeftButton)
    assert shelf.is_open() and shelf.timer.isActive()
    assert screen.contains(shelf.window.geometry()) and not shelf.window.geometry().intersects(shelf.tab.geometry())
    assert not shelf.window.grab().toImage().isNull() and not shelf.tab.grab().toImage().isNull()
    QTest.mouseClick(shelf.tab, Qt.MouseButton.LeftButton)
    assert not shelf.is_open() and not shelf.timer.isActive()         # zárva semmi nem jár
    shelf.open()
    shelf.set_place(polc.SIDE, "left")
    app.processEvents()
    assert shelf.tab.geometry().left() == screen.left() and shelf.is_open()
    assert shelf.window.geometry().left() > shelf.tab.geometry().right()


def test_kikapcsolas_es_a_ful_elrejtese(shelf, app):
    w = shelf.ctrl.window
    wait(app, lambda: shelf.ready)
    shelf.settings.setValue("opt/shelf_tab", False)
    shelf.apply()
    assert shelf.tab is None and not w.shelf_btn.isHidden()
    w.shelf_btn.click()
    assert shelf.is_open()
    shelf.settings.setValue("opt/shelf", False)
    w.update_sidebar()
    assert w.shelf_btn.isHidden() and shelf.window is None
    shelf.toggle()
    assert shelf.window is None


def test_csuszo_nyitas_es_zaras(shelf, app):
    from kapocs import felulet
    shelf.settings.remove("glass/reduced")
    felulet.load(shelf.settings)
    shelf.open()
    assert shelf.window.pane.x() > 0
    wait(app, lambda: shelf.window.pane.x() == 0)
    shelf.close()
    assert not shelf.is_open()
    wait(app, lambda: not shelf.window.isVisible())


def drop(widget, paths, source=None, actions=Qt.DropAction.CopyAction | Qt.DropAction.MoveAction):
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(p) for p in paths])
    mods, left = Qt.KeyboardModifier.NoModifier, Qt.MouseButton.LeftButton
    enter = QDragEnterEvent(QPoint(5, 5), actions, md, left, mods)
    widget.dragEnterEvent(enter)
    event = QDropEvent(QPointF(5, 5), actions, md, left, mods)
    event.setDropAction(Qt.DropAction.MoveAction)
    widget.dropEvent(event)
    return event


def test_ejteskor_az_eredeti_a_helyen_marad(shelf, app, tmp):
    a, b = make(tmp, "a.txt", "b.txt")
    wait(app, lambda: shelf.ready)
    shelf.apply()
    event = drop(shelf.tab, [a])
    assert event.isAccepted() and event.dropAction() == Qt.DropAction.CopyAction      # áthelyezésnél a küldő törölné
    shelf.open()
    drop(shelf.window.pane, [b])
    assert shelf.list.paths == [a, b] and os.path.exists(a) and os.path.exists(b)
    assert not drop(shelf.window.pane, [tmp], actions=Qt.DropAction.MoveAction).isAccepted()
    assert shelf.list.paths == [a, b]
    shelf.ctrl.window.shelf_btn.on_drop([tmp])
    assert shelf.list.paths == [a, b, tmp]


def test_dolphinbol_portal_nelkul(app):
    """A Dolphin szokásos listája üres, ha a rendszer portálja nem válaszol; a KDE saját listája akkor is megvan."""
    from kapocs.common import KDE_URLS, local_paths_from_mime
    md = QMimeData()
    md.setData(KDE_URLS, b"file:///a/k%C3%A9p%20egy.jpg\r\nhttps://pelda.hu/x\r\nfile:///b\r\n")
    assert local_paths_from_mime(md) == ["/a/kép egy.jpg", "/b"]
    md.setUrls([QUrl.fromLocalFile("/c")])
    assert local_paths_from_mime(md) == ["/c"] and local_paths_from_mime(QMimeData()) == []


def test_kijeloles_es_a_gombok(shelf, app, tmp):
    a, b = make(tmp, "a.txt", "b.txt")
    shelf.open()
    pane = shelf.window.pane
    assert not any(button.isEnabled() for button in pane.actions) and shelf.target_menu(False) is None
    shelf.add([a, b])
    wait(app, lambda: len(shelf.list.states) == 2)
    assert shelf.chosen() == [a, b] and all(button.isEnabled() for button in pane.actions)
    pane.view.item(1).setSelected(True)
    assert shelf.chosen() == [b] and pane.count.text().startswith("1 / 2")
    assert [u.toLocalFile() for u in pane.view.mime().urls()] == [b]
    os.remove(b)
    shelf.list.check()
    wait(app, lambda: not shelf.list.usable(b))
    assert shelf.chosen() == [] and not pane.view.mime().urls()
    pane.view.startDrag(Qt.DropAction.CopyAction)                    # üres húzás nem indul
    pane.view.clearSelection()
    assert shelf.chosen() == [a]
    pane.view.grab()


def test_kereszt_leveszi_es_az_urites_visszavonhato(shelf, app, tmp):
    a, b = make(tmp, "a.txt", "b.txt")
    shelf.open()
    shelf.add([a, b])
    app.processEvents()
    view = shelf.window.pane.view
    cross = polc.ShelfRow.cross(view.visualItemRect(view.item(0))).center()
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=cross)
    assert shelf.list.paths == [b] and os.path.exists(a)
    shelf.window.pane.empty.click()
    assert shelf.list.paths == [] and "href" in shelf.window.pane.note.text()
    shelf.window.pane.note.linkActivated.emit("#")
    assert shelf.list.paths == [b]


def test_masolas_es_athelyezes(shelf, app, tmp):
    a, = make(os.path.join(tmp, "a"), "a.txt")
    make(os.path.join(tmp, "m"), "belul.txt")
    folder, dest, other = os.path.join(tmp, "m"), os.path.join(tmp, "cel"), os.path.join(tmp, "masik")
    os.makedirs(dest)
    os.makedirs(other)
    shelf.open()
    shelf.add([a, folder, os.path.join(folder, "belul.txt")])
    shelf.start([a], dest, False)
    wait(app, lambda: not shelf.ops.busy and os.path.exists(os.path.join(dest, "a.txt")))
    app.processEvents()
    assert os.path.exists(a) and a in shelf.list.paths
    assert "kész" in shelf.window.pane.note.text()
    shelf.start(list(shelf.list.paths), other, True)                  # a mappa és a benne lévő külön is fel van véve
    wait(app, lambda: not shelf.ops.busy and shelf.list.paths[0] == os.path.join(other, "a.txt"))
    assert sorted(os.listdir(other)) == ["a.txt", "m"] and os.listdir(os.path.join(other, "m")) == ["belul.txt"]
    assert shelf.list.paths == [os.path.join(other, n) for n in ("a.txt", "m", "m/belul.txt")]


def test_celmenu_a_nyitott_mappaval(shelf, app, tmp, monkeypatch):
    a, = make(tmp, "a.txt")
    shelf.open()
    shelf.add([a])
    monkeypatch.setattr(type(shelf), "here", lambda self: "/tmp")
    started = []
    monkeypatch.setattr(type(shelf), "start", lambda self, *args: started.append(args))
    menu = shelf.target_menu(True)
    menu.aboutToShow.emit()
    first = [x for x in menu.actions() if not x.isSeparator()]
    assert "/tmp" in first[0].text() and len(first) > 1
    first[0].trigger()
    sub = first[1].menu()
    sub.aboutToShow.emit()
    sub.actions()[0].trigger()
    assert started == [([a], "/tmp", True), ([a], os.path.normpath(os.path.expanduser("~")), True)]
    menu.deleteLater()


def test_tomorites(shelf, app, tmp, monkeypatch):
    a, = make(os.path.join(tmp, "a"), "kep.jpg", text="első")
    b, = make(os.path.join(tmp, "b"), "kep.jpg", text="második")
    shelf.open()
    shelf.add([a, b])
    target = os.path.join(tmp, "Polc")
    monkeypatch.setattr(polc.QFileDialog, "getSaveFileName", lambda *args: (target, ""))
    shelf.pack(shelf.chosen(), "zip")
    wait(app, lambda: os.path.exists(target + ".zip") and not shelf.ops.busy)
    with zipfile.ZipFile(target + ".zip") as f:
        assert sorted(f.namelist()) == ["kep (1).jpg", "kep.jpg"]


def test_kuldes_menuje(shelf, app, tmp, monkeypatch):
    a, = make(tmp, "a.txt")
    shelf.open()
    shelf.add([a, tmp])
    wait(app, lambda: len(shelf.list.states) == 2)
    shared, sent = [], []
    monkeypatch.setattr(shelf.ctrl.kdc, "devices", lambda: [{"id": "x1", "name": "Telefon"}])
    monkeypatch.setattr(shelf.ctrl.kdc, "share", lambda *args: shared.append(args))
    monkeypatch.setattr(shelf.ctrl, "handle_command", lambda *args: sent.append(args))
    menu = shelf.send_menu()
    for action in menu.actions():
        action.trigger()
    assert shared == [("x1", [a])] and ("send-remote", [a, tmp]) in sent             # mappát a KDE Connect nem küld
    menu.deleteLater()


def test_elokep_kicsiben_marad_meg(shelf, app, tmp):
    from PyQt6.QtGui import QImage
    path = os.path.join(tmp, "kep.png")
    image = QImage(800, 600, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.red)
    image.save(path)
    shelf.open()
    shelf.add([path])
    wait(app, lambda: path in shelf.pictures)
    assert max(shelf.pictures[path].availableSizes()[0].width(), 1) <= 144 and not shelf.loader.icons
    shelf.drop_window()
    assert not shelf.pictures and shelf.loader is None


def test_zarolaskor_eltunik(shelf, app, tmp, monkeypatch):
    a, = make(tmp, "titkos.txt")
    wait(app, lambda: shelf.ready)
    shelf.apply()
    shelf.add([a], show=True)
    monkeypatch.setattr(shelf.ctrl, "locked", True)
    shelf.apply()
    assert shelf.tab is None and shelf.window is None
    shelf.command([])
    shelf.add([tmp])
    assert shelf.window is None and shelf.list.paths == [a]
    monkeypatch.setattr(shelf.ctrl, "locked", False)
    shelf.apply()
    assert shelf.tab is not None


def test_parancssor(tmp, shelf):
    from kapocs.main import command_from_argv
    a, = make(tmp, "a.torrent")
    assert command_from_argv(["--polc"]) == ("shelf", [])
    assert command_from_argv(["--polc", a, "/nincs/ilyen"]) == ("shelf", [a])
    shelf.ctrl.handle_command("shelf", [a])
    assert shelf.is_open() and shelf.list.paths == [a]
    shelf.ctrl.handle_command("shelf", [])
    assert not shelf.is_open()


def test_atnevezes_a_fajlkezeloben(shelf, tmp):
    a, = make(tmp, "a.txt")
    shelf.add([a])
    os.rename(a, os.path.join(tmp, "b.txt"))
    shelf.page.traces.renamed([(a, os.path.join(tmp, "b.txt"))])
    assert shelf.list.paths == [os.path.join(tmp, "b.txt")]


def test_a_polc_tartalma_nem_kerul_a_beallitasmentesbe(shelf, tmp):
    from kapocs.beallitasok import export_settings
    a, = make(tmp, "a.txt")
    shelf.add([a])
    target = os.path.join(tmp, "mentes.json")
    export_settings(shelf.settings, target)
    with open(target, encoding="utf-8") as f:
        assert polc.ITEMS not in json.load(f)["values"]


@pytest.mark.parametrize("shift", [False, True])
def test_polcrol_a_fajlkezelobe(shelf, app, tmp, shift):
    """A polcról alapból másol, Shifttel áthelyez; a két panel közti húzás marad, ahogy volt."""
    from PyQt6.QtCore import QEvent
    from kapocs.utkozes import FolderDrop
    from kapocs.fajlkezelo import FileTypeFilter
    from PyQt6.QtWidgets import QTreeView
    a, = make(os.path.join(tmp, "a"), "a.txt")
    dest = os.path.join(tmp, "cel")
    os.makedirs(dest)
    shelf.open()
    shelf.add([a])
    view, model, started = QTreeView(), FileTypeFilter(), []
    view.setModel(model)
    handler = FolderDrop(view, model, lambda *args: started.append(args), lambda: [], lambda: dest)
    md = shelf.window.pane.view.mime()
    shelf.window.pane.view.item(0).setSelected(True)
    md = shelf.window.pane.view.mime()
    mods = Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier

    class Drop(QDropEvent):
        def source(self):
            return shelf.window.pane.view
    event = Drop(QPointF(5, 5), Qt.DropAction.CopyAction, md, Qt.MouseButton.LeftButton, mods, QEvent.Type.Drop)
    assert handler.eventFilter(view.viewport(), event)
    assert started == [([a], dest, shift)]
    view.deleteLater()
