"""Duplikátumkereső: tartalom szerint, hard link és eltérő tartalom nélkül, a legrégebbi elöl."""
import os
import shutil


def _w(path, data, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    if mtime:
        os.utime(path, (mtime, mtime))


def test_duplikatumok(tmp):
    from kapocs.duplikatum import find_duplicates, IMAGE_EXT, VIDEO_EXT
    a = os.urandom(200_000)
    b = os.urandom(200_000)                                  # ugyanakkora, de más tartalom
    _w(f"{tmp}/Nyaralas/balaton.mp4", a, 1_600_000_000)
    _w(f"{tmp}/Mentes/masolat.mp4", a)
    _w(f"{tmp}/Mentes/mas.mp4", b)
    os.link(f"{tmp}/Mentes/mas.mp4", f"{tmp}/Mentes/hardlink.mp4")   # ugyanaz a fájl, nem másolat
    _w(f"{tmp}/Nyaralas/jegyzet.txt", a)                     # nem kép/videó
    groups = find_duplicates(tmp, IMAGE_EXT | VIDEO_EXT)
    assert groups == [[f"{tmp}/Nyaralas/balaton.mp4", f"{tmp}/Mentes/masolat.mp4"]]
    # „Minden fájl” módban a .txt is benne van
    allg = find_duplicates(tmp, None, 1)
    assert len(allg) == 1 and len(allg[0]) == 3


def test_vegleges_torles(tmp):
    from kapocs.duplikatum import trash_or_delete
    _w(f"{tmp}/x.jpg", b"123")
    ok, freed, errs = trash_or_delete([f"{tmp}/x.jpg", f"{tmp}/nincs.jpg"], permanent=True)
    assert ok == 1 and freed == 3 and len(errs) == 1 and not os.path.exists(f"{tmp}/x.jpg")


def test_megallitas(tmp):
    import threading
    from kapocs.duplikatum import find_duplicates
    _w(f"{tmp}/a.jpg", b"x" * 10)
    shutil.copy(f"{tmp}/a.jpg", f"{tmp}/b.jpg")
    ev = threading.Event()
    ev.set()
    assert find_duplicates(tmp, None, 1, stop=ev) == []


def test_kulso_lemezre_nem_lep_at_de_a_btrfs_alkotetre_igen():
    from kapocs.duplikatum import foreign_mounts
    mounts = [("/dev/nvme0n1p2", "/", "btrfs", ""), ("/dev/nvme0n1p2", "/home", "btrfs", "subvol=/@home"),
              ("/dev/sdb1", "/mnt/backup", "ext4", ""), ("/dev/sdc1", "/run/media/x/PENDRIVE", "vfat", ""),
              ("/dev/sdb1", "/mnt/backup/regi", "ext4", ""), ("tmpfs", "/tmp", "tmpfs", "")]
    f = foreign_mounts("/", mounts)
    assert "/home" not in f and {"/mnt/backup", "/run/media/x/PENDRIVE", "/tmp"} <= f
    # a külső lemezen belül keresve ugyanaz az eszköz nem „idegen”
    assert foreign_mounts("/mnt/backup", mounts) == set()
    assert foreign_mounts("/home/x", mounts) == set()


def test_elonezet_kattintas_tordeles_es_fejlec(shared_ctrl, app, tmp, monkeypatch):
    from PyQt6.QtCore import Qt
    from kapocs import duplikatum
    card = shared_ctrl.window.clean_page.dup
    data = os.urandom(5000)
    paths = [os.path.join(tmp, f"m{i}.jpg") for i in range(6)]
    for i, p in enumerate(paths):
        _w(p, data, 1_600_000_000 + i)
    monkeypatch.setattr(duplikatum, "load_thumb", lambda p: None)
    card._done([paths])
    top = card.tree.topLevelItem(0)
    assert top.text(0).startswith("6 példány")
    # 6 másolat: két sorba tördelve (soronként TILE_COLS)
    assert len(card.tiles) == 6
    g = card.tile_by_path[paths[0]].parentWidget().layout().itemAt(1).layout()
    assert g.rowCount() == 2 and g.columnCount() >= duplikatum.TILE_COLS
    # egy kattintás: csak az az egy csempe frissül, és a méret a lemez nélkül jön
    calls = []
    for t in card.tiles:
        monkeypatch.setattr(t, "refresh", lambda t=t: calls.append(t.path))
    monkeypatch.setattr(duplikatum.os.path, "getsize", lambda p: (_ for _ in ()).throw(AssertionError("lemez")))
    top.child(0).setCheckState(0, Qt.CheckState.Checked)
    assert calls == [paths[0]]
    assert "6 fájl" in card.sel.text()
    monkeypatch.undo()
    # részleges törlés: a fejléc darabszáma frissül
    for j in range(top.childCount()):
        top.child(j).setCheckState(0, Qt.CheckState.Checked if j in (1, 2) else Qt.CheckState.Unchecked)
    monkeypatch.setattr(duplikatum, "confirm", lambda *a: True)
    card.remove(True)
    top = card.tree.topLevelItem(0)
    assert top.childCount() == 4 and top.text(0).startswith("4 példány")
    # egyik sem kell: az összes törölhető, de a kérdés kimondja, hogy egy sem marad
    for j in range(top.childCount()):
        top.child(j).setCheckState(0, Qt.CheckState.Checked)
    asked = []
    monkeypatch.setattr(duplikatum, "confirm", lambda _w, text: asked.append(text) and False)
    card.remove()
    assert "EGY PÉLDÁNY SEM" in asked[0] and "VÉGLEG" in asked[0] and os.path.exists(paths[0])       # Nem: marad
    monkeypatch.setattr(duplikatum, "confirm", lambda *a: True)
    card.remove()
    assert not any(os.path.exists(p) for p in paths) and card.tree.topLevelItemCount() == 0


def test_kereses_mas_oldalon_is_fut_es_szol(shared_ctrl, app, tmp, monkeypatch):
    import time
    from kapocs import duplikatum
    w = shared_ctrl.window
    card, told, start = w.clean_page.dup, [], w.stack.currentIndex()
    _w(f"{tmp}/a.jpg", b"x" * 500)
    shutil.copy(f"{tmp}/a.jpg", f"{tmp}/b.jpg")
    real = duplikatum.find_duplicates

    def slow(*args):
        time.sleep(0.4)
        return real(*args)
    monkeypatch.setattr(duplikatum, "find_duplicates", slow)
    monkeypatch.setattr(duplikatum, "load_thumb", lambda p: None)
    monkeypatch.setattr(shared_ctrl, "notify", lambda title, body: told.append(body))
    w.stack.setCurrentWidget(w.clean_page)
    app.processEvents()
    card.path.setText(tmp)
    card.kind.setCurrentText("Képek")

    def wait():
        end = time.monotonic() + 10
        while not card.go.isEnabled() and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
    try:
        card.start()
        wait()
        assert card.tree.topLevelItemCount() == 1 and not told         # ott maradt: nem kell értesítés
        card.start()
        w.select(w.home_index)                                        # átmegy egy másik oldalra
        wait()
        assert card.tree.topLevelItemCount() == 1 and len(told) == 1 and "1 csoportot" in told[0]
    finally:
        card.tree.clear()
        card.tree.hide()
        card.actions.hide()
        card.build_gallery()
        w.stack.setCurrentIndex(start)


def test_tobb_mappa_egyszerre(tmp, monkeypatch):
    from kapocs import duplikatum
    from kapocs.duplikatum import collect_files, find_duplicates
    _w(f"{tmp}/egy/a.jpg", b"x" * 900, 1_600_000_000)
    _w(f"{tmp}/ketto/mely/b.jpg", b"x" * 900)
    _w(f"{tmp}/harom/c.jpg", b"x" * 900)                     # ezt a mappát nem választottuk ki
    assert find_duplicates([f"{tmp}/egy", f"{tmp}/ketto"]) == [[f"{tmp}/egy/a.jpg", f"{tmp}/ketto/mely/b.jpg"]]
    # egymásba eső vagy kétszer megadott helyek: egy fájl nem lehet a saját másolata, bármi a sorrend
    for roots in ([tmp, f"{tmp}/ketto"], [f"{tmp}/ketto/mely", f"{tmp}/ketto/", tmp], [tmp, tmp]):
        assert sorted(f[0] for f in collect_files(roots)) == [
            f"{tmp}/egy/a.jpg", f"{tmp}/harom/c.jpg", f"{tmp}/ketto/mely/b.jpg"]
    os.symlink(f"{tmp}/egy", f"{tmp}/link")
    assert find_duplicates([f"{tmp}/egy", f"{tmp}/link"]) == []
    # a külső lemez kimarad a szülőjéből, de külön kiválasztva sorra kerül
    monkeypatch.setattr(duplikatum, "foreign_mounts", lambda r: {f"{tmp}/ketto"} if r == tmp else set())
    assert len(collect_files([tmp])) == 2 and len(collect_files([tmp, f"{tmp}/ketto"])) == 3


def test_mappalista_a_kartyan(shared_ctrl, app, tmp, monkeypatch):
    import time
    from PyQt6.QtWidgets import QPushButton
    from kapocs import duplikatum
    card = shared_ctrl.window.clean_page.dup
    a, b, c = (f"{tmp}/{n}" for n in ("egy", "ketto", "harom"))
    for d in (a, b, c):
        _w(f"{d}/kep.jpg", b"y" * 700)
    monkeypatch.setattr(duplikatum, "load_thumb", lambda p: None)
    card.kind.setCurrentText("Képek")
    try:
        card._set_places([])
        monkeypatch.setattr(duplikatum, "pick_folders", lambda *_a: [a, b])
        card._browse()
        card._browse()                                       # másodszor sem kerül be kétszer
        assert card.places == [a, b] and card.path.text() == "" and not card.places_box.isHidden()
        monkeypatch.setattr(duplikatum, "pick_folders", lambda *_a: [])
        card._browse()                                       # Mégse: semmi nem változik
        assert card.places == [a, b]
        card.path.setText(c)                                 # a mezőbe írt mappa is számít
        card.start()
        end = time.monotonic() + 10
        while not card.go.isEnabled() and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
        assert card.tree.topLevelItemCount() == 1 and card.tree.topLevelItem(0).childCount() == 3
        card.path.setText(f"{tmp}/nincs")
        card.start()
        assert f"{tmp}/nincs" in card.status.text() and card.go.isEnabled()
        card.path.setText(c)
        card.path.returnPressed.emit()
        assert card.places == [a, b, c] and card.path.text() == ""
        card.places_lay.itemAt(0).widget().findChild(QPushButton).click()
        assert card.places == [b, c] and os.path.exists(f"{a}/kep.jpg")
        card._set_places([])
        assert card.places_box.isHidden() and card.path.text() == os.path.expanduser("~")
    finally:
        card._set_places([])
        card.tree.clear()
        card.tree.hide()
        card.actions.hide()
        card.build_gallery()


def test_mappavalaszto_tobbet_is_enged(app, tmp):
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QFileDialog, QListView, QTreeView
    from kapocs.duplikatum import pick_folders
    for n in ("egy", "ket to", "harom"):
        os.makedirs(f"{tmp}/{n}")

    def choose():
        dialog = QApplication.activeModalWidget()
        view = dialog.findChild(QListView, "listView")
        shown = view if view.isVisible() else dialog.findChild(QTreeView, "treeView")
        root = view.rootIndex()
        model = view.model()
        rows = [model.index(i, 0, root) for i in range(model.rowCount(root))]
        if len(rows) < 3:                                    # a mappát háttérszál olvassa be
            QTimer.singleShot(50, choose)
            return
        for index in rows:                                   # valódi Ctrl+kattintás a látható nézetben
            if index.data() != "harom":
                shown.scrollTo(index)
                QTest.mouseClick(shown.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier,
                                 shown.visualRect(index).center())
        QFileDialog.accept(dialog)
    QTimer.singleShot(100, choose)
    assert sorted(pick_folders(None, "Próba", tmp)) == [f"{tmp}/egy", f"{tmp}/ket to"]


def test_harom_sor_latszik_gorgetes_nelkul(shared_ctrl, app, tmp, monkeypatch):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtTest import QTest
    from kapocs import duplikatum
    w = shared_ctrl.window
    card, start = w.clean_page.dup, w.stack.currentIndex()
    monkeypatch.setattr(duplikatum, "load_thumb", lambda p: None)

    def groups(n, copies=2):
        out = []
        for i in range(n):
            out.append([f"{tmp}/{n}-{copies}/csoport{i}/egy hosszabb nevu kep {j}.jpg" for j in range(copies)])
            for p in out[-1]:
                _w(p, b"k" * (100 + i))
        return out

    def rows_seen():
        """Hány képsor fér ki teljes magasságában, és mennyi üres hely marad alattuk."""
        view = card.prev_scroll.viewport()
        bottoms = sorted({t.mapTo(card.prev_body, QPoint(0, t.height())).y() for t in card.tiles})
        seen = [b for b in bottoms if b <= view.height()]
        return len(seen), view.height() - seen[-1]
    w.show()
    w.stack.setCurrentWidget(w.clean_page)
    try:
        for n, copies, expected, scrolls in ((5, 2, 3, True), (3, 2, 3, False), (1, 2, 1, False), (1, 18, 3, True)):
            card.tree.clear()                                # a keresés indítása is ezzel kezd
            card._done(groups(n, copies))
            QTest.qWait(80)
            seen, spare = rows_seen()
            assert seen == expected and spare <= 12, (n, copies, seen, spare)
            assert (card.prev_scroll.verticalScrollBar().maximum() > 0) == scrolls
            if copies == 2:
                last = card.tree.topLevelItem(min(n, 3) - 1).child(1)
                assert card.tree.visualItemRect(last).bottom() <= card.tree.viewport().height()
    finally:
        card.tree.clear()
        card.tree.hide()
        card.actions.hide()
        card.build_gallery()
        w.stack.setCurrentIndex(start)
