"""Fájlkezelő: két panel, üvegkuka alul, bekapcsolható előnézet."""
import os
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QItemSelectionModel, QMimeData, QPointF, Qt, QUrl
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PyQt6.QtTest import QTest

from kapocs import fajlkezelo
from kapocs.meghajtok import Drive


def wait(fn, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QTest.qWait(30)
        if fn():
            return True
    return False


def choose(page, name):
    index = page.model.index(os.path.join(page.current(), name))
    assert index.isValid()
    page.view.setFocus()
    page.view.selectionModel().setCurrentIndex(index, QItemSelectionModel.SelectionFlag.ClearAndSelect)


def shot(widget, name):
    folder = os.environ.get("KAPOCS_KEPEK")
    if folder:
        image = QImage(widget.size(), QImage.Format.Format_RGB32)
        p = QPainter(image)
        sky = QLinearGradient(0, 0, widget.width(), widget.height())
        for at, color in ((0, "#17566a"), (.45, "#2a7f90"), (1, "#26352a")):
            sky.setColorAt(at, QColor(color))
        p.fillRect(image.rect(), sky)
        p.end()
        widget.render(image)
        image.save(os.path.join(folder, name + ".png"))


@pytest.fixture
def folders(tmp_path):
    left, right = tmp_path / "bal", tmp_path / "jobb"
    for folder, names in ((left, ("Projekt", "Számtan")), (right, ("Képek", "Mentés", "Média"))):
        for name in names:
            (folder / name).mkdir(parents=True)
    (left / "jegyzet.txt").write_text("Első sor\nMásodik sor: árvíztűrő\n", encoding="utf-8")
    (left / "adat.bin").write_bytes(b"\0\1\2" * 50)
    image = QImage(960, 540, QImage.Format.Format_RGB32)
    p = QPainter(image)
    sky = QLinearGradient(0, 0, 0, 540)
    sky.setColorAt(0, QColor("#23185a"))
    sky.setColorAt(1, QColor("#e88a5a"))
    p.fillRect(image.rect(), sky)
    p.end()
    image.save(str(left / "táj.png"))
    return SimpleNamespace(left=str(left), right=str(right))


@pytest.fixture
def page(shared_ctrl, folders):
    st = shared_ctrl.settings
    keys = ("opt/files_split", "opt/files_split_rows", "opt/files_preview", "files/split_place", "files/split_state",
            "files/view")
    old = {k: st.value(k) for k in keys if st.contains(k)}
    for k in keys:
        st.remove(k)
    page = fajlkezelo.FilesPage(shared_ctrl)
    page.resize(1080, 900)
    if os.environ.get("KAPOCS_KEPEK"):
        page.setStyleSheet("QLabel, QListView, QTreeView, QLineEdit { color: #f2fbff; background: transparent; }"
                           "QListView, QTreeView { border: 0; }")
    page.show()
    page.open_drive(Drive("bal", folders.left, "Samsung"))
    assert wait(lambda: page.model.rowCount(page.view.rootIndex()) == 5)
    yield page
    page.hide()
    page.deleteLater()
    for k in keys:
        st.remove(k)
    for k, v in old.items():
        st.setValue(k, v)


def test_eszkoztar_es_kuka(page, monkeypatch):
    shot(page, "1_egy_panel")
    bin_, area = page.bin, page.panes_rect()
    assert bin_.isVisible() and abs(bin_.geometry().center().x() - area.center().x()) <= 1
    assert area.contains(bin_.geometry()) and area.bottom() - bin_.geometry().bottom() < 20
    tips = [b.toolTip() for b in page.toolbar.findChildren(fajlkezelo.QToolButton)]
    assert not any("Kuka" in t or "Dolphin" in t for t in tips)
    assert page.crumb.parent() is page.frame                 # az elérési út a panelen belül
    calls = []
    monkeypatch.setattr(page.tools, "show_bin", lambda: calls.append(1))
    QTest.mouseClick(bin_, Qt.MouseButton.LeftButton)
    assert calls == [1]
    bin_.set_count(0)
    assert bin_.text() == "Kuka: üres"
    bin_.set_count(3)
    assert bin_.text() == "Kuka: 3 elem"


def test_kukara_ejtes(page, folders, monkeypatch):
    moved = []
    monkeypatch.setattr(fajlkezelo, "confirm", lambda *a, **k: True)
    monkeypatch.setattr(fajlkezelo, "move_to_trash", lambda path: moved.append(path) or True)
    monkeypatch.setattr(page, "_break", lambda *a, **k: None)
    path = os.path.join(folders.left, "adat.bin")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(path)])
    state = {}
    event = SimpleNamespace(mimeData=lambda: mime, accept=lambda: state.update(ok=True),
                            setDropAction=lambda a: state.update(action=a))
    page.bin.dragEnterEvent(event)
    assert page.bin.hot and state["ok"]
    page.bin.dropEvent(event)
    assert not page.bin.hot and state["action"] == Qt.DropAction.CopyAction
    assert wait(lambda: moved == [path])


def test_hosszu_lista_nem_marad_a_kuka_alatt(page, folders):
    assert page._margins[1] == 0
    for i in range(120):
        open(os.path.join(folders.left, f"fájl {i:03}.txt"), "w").close()
    assert wait(lambda: page.model.rowCount(page.view.rootIndex()) == 125)     # előbb minden fájl megjelenik
    for mode in ("icons", "details"):
        page.set_mode(mode)
        assert wait(lambda: page._margins[1] > page.bin.height())
        QTest.qWait(150)
        page.view.scrollToBottom()
        QTest.qWait(50)
        last = page.view.model().index(page.model.rowCount(page.view.rootIndex()) - 1, 0, page.view.rootIndex())
        rect = page.view.visualRect(last)
        bottom = page.view.viewport().mapTo(page, rect.bottomLeft()).y()
        assert bottom <= page.bin.geometry().top()


def test_ket_panel(page, folders, shared_ctrl):
    assert page.second is None and not page.b_rows.isEnabled()
    page.b_split.click()
    second = page.second
    assert second.isVisible() and page.panes() == [page, second] and page.pane() is second
    assert second.ops is page.ops and second.tools.stack is page.tools.stack
    assert not second.toolbar.isVisible() and not second.status_bar.isVisible() and second.bin is page.bin
    assert second.current() == page.current()                # először ugyanaz a mappa
    second.open_drive(Drive("jobb", folders.right, "Adat"))
    assert wait(lambda: second.model.rowCount(second.view.rootIndex()) == 3)
    assert "Adat" in page.title.text() and page.current() == folders.left
    QTest.qWait(100)
    shot(page, "2_ket_panel")
    assert abs(page.frame.width() - second.width()) < 60
    # az eszköztár az aktív panelre hat
    second.go(os.path.join(folders.right, "Képek"))
    assert page.b_back.isEnabled()
    page.b_back.click()
    assert second.current() == folders.right and page.current() == folders.left
    page.b_details.click()
    assert second.view is second.tree and page.view is page.icons
    page.b_icons.click()
    page.activate()
    assert page.pane() is page and "Samsung" in page.title.text() and not page.b_back.isEnabled()
    # keresés csak az aktív panelben; panelváltáskor törlődik
    page.search.setText("jegyzet")
    assert page.model.sourceModel().nameFilters() and not second.model.sourceModel().nameFilters()
    second.activate()
    assert not page.search.text() and not page.model.sourceModel().nameFilters()
    # elosztás
    page.b_rows.click()
    assert page.split.orientation() == Qt.Orientation.Vertical
    QTest.qWait(100)
    assert second.mapTo(page, second.rect().topLeft()).y() > page.frame.geometry().bottom()
    shot(page, "3_egymas_alatt")
    page.b_rows.click()
    assert page.split.orientation() == Qt.Orientation.Horizontal
    # visszazárás: minden az első panelre hat
    page.b_split.click()
    assert not second.isVisible() and page.pane() is page and page.panes() == [page]
    assert not page.b_rows.isEnabled() and not shared_ctrl.opt("files_split", True)
    page.b_split.click()
    assert page.second is second and second.current() == folders.right


def test_masodik_panel_ujrainditas_utan(page, folders, shared_ctrl):
    page.b_split.click()
    page.second.open_drive(Drive("jobb", folders.right, "Adat"))
    again = fajlkezelo.FilesPage(shared_ctrl)
    try:
        assert again.b_split.isChecked()
        again.resize(900, 700)
        again.show()
        again.open_drive(Drive("bal", folders.left, "Samsung"))
        assert again.second.current() == folders.right and again.current() == folders.left
        assert again.pane() is again                         # a bal sáv az első panelbe nyit
        again.drive_removed("jobb")
        assert not again.b_split.isChecked()
    finally:
        again.hide()
        again.deleteLater()


def test_huzas_a_masik_panelre(page, folders, monkeypatch):
    from PyQt6.QtCore import QEvent
    page.b_split.click()
    second = page.second
    second.open_drive(Drive("jobb", folders.right, "Adat"))
    assert wait(lambda: second.model.rowCount(second.view.rootIndex()) == 3)
    calls = []
    drop = second.icons.folder_drop
    monkeypatch.setattr(drop, "start", lambda *a: calls.append(a))
    path = os.path.join(folders.left, "jegyzet.txt")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(path)])
    state = {}

    def event(source, keys=Qt.KeyboardModifier.NoModifier, where=QPointF(400, 500)):
        return SimpleNamespace(type=lambda: QEvent.Type.Drop, source=lambda: source, mimeData=lambda: mime,
                               position=lambda: where, modifiers=lambda: keys, setDropAction=lambda a: None,
                               accept=lambda: state.update(ok=True), ignore=lambda: state.update(ok=False))
    port = second.icons.viewport()
    assert drop.eventFilter(port, event(page.icons)) and state["ok"]
    assert calls.pop() == ([path], folders.right, True)      # a húzás mindig áthelyez
    drop.eventFilter(port, event(page.icons, Qt.KeyboardModifier.ControlModifier))
    assert calls.pop() == ([path], folders.right, False)
    assert not drop.eventFilter(port, event(object()))       # idegen forrást nem vesz át
    second.go(folders.left)
    drop.eventFilter(port, event(page.icons, where=QPointF(400, 700)))
    assert not calls and state["ok"] is False                # ugyanabba a mappába nincs értelme


def test_elonezet(page, folders, monkeypatch):
    panel = page.preview
    choose(page, "táj.png")
    QTest.qWait(250)
    assert not panel.isVisible() and not page.preview_info.text()      # alapból ki van kapcsolva
    page.b_preview.click()
    assert wait(panel.isVisible)
    assert page.preview_info.text().startswith("táj.png (960×540, ")
    assert page.panes_rect().contains(panel.geometry()) and not panel.geometry().intersects(page.bin.geometry())
    assert not panel.geometry().intersects(page.selected_rect())
    shot(page, "4_elonezet")
    choose(page, "jegyzet.txt")
    assert wait(lambda: isinstance(panel.content, str) and "árvíztűrő" in panel.content)
    shot(page, "5_szoveg")
    choose(page, "adat.bin")
    assert wait(lambda: page.preview_info.text().startswith("adat.bin") and not isinstance(panel.content, str))
    opened = []
    monkeypatch.setattr("kapocs.fajleszkozok.quicklook", lambda parent, path: opened.append(path))
    QTest.mouseClick(panel, Qt.MouseButton.LeftButton)
    assert opened == [os.path.join(folders.left, "adat.bin")]
    choose(page, "Projekt")
    assert wait(lambda: not panel.isVisible())
    choose(page, "táj.png")
    assert wait(panel.isVisible)
    page.b_preview.click()
    assert not panel.isVisible() and not page.preview_info.text()


def test_keskeny_ablak(page):
    assert page.free.isVisible() and page.title.isVisible()
    page.resize(620, 600)
    QTest.qWait(50)
    assert page.width() == 620 and not page.free.isVisible()
    assert page.b_split.isVisible() and page.b_split.mapTo(page, page.b_split.rect().topRight()).x() < 620
    page.resize(1080, 900)
    QTest.qWait(50)
    assert page.free.isVisible() and page.title.isVisible()


@pytest.mark.skipif(not os.path.isdir("/dev/shm"), reason="nincs második fájlrendszer")
def test_athelyezes_masik_meghajtora(page, folders, monkeypatch):
    """Valódi áthelyezés két fájlrendszer között, a második panelbe húzva."""
    import tempfile
    with tempfile.TemporaryDirectory(dir="/dev/shm") as other:
        if os.stat(other).st_dev == os.stat(folders.left).st_dev:
            pytest.skip("ugyanaz a fájlrendszer")
        page.b_split.click()
        second = page.second
        second.open_drive(Drive("masik", other, "Másik"))
        stats = []
        page.ops.sig_stats.connect(stats.append)
        source = os.path.join(folders.left, "jegyzet.txt")
        content = open(source, "rb").read()
        second.icons.folder_drop.start([source], other, True)
        target = os.path.join(other, "jegyzet.txt")
        assert wait(lambda: not page.ops.busy and not os.path.exists(source))
        assert open(target, "rb").read() == content
        assert second.transfer is page.transfer
        assert wait(lambda: page.tools.stack and page.tools.stack[-1][0][0] == "move")
        assert stats and stats[-1]["move"]                    # a közös átviteli ablak is kapja az állást
        # a Ctrl+Z másik meghajtóról is visszahozza, és ez nem kerül újra a visszavonási listára
        monkeypatch.setattr("kapocs.fajleszkozok.confirm", lambda *a, **k: True)
        assert wait(lambda: not page.ops.busy)
        page.tools.revert()
        assert wait(lambda: not page.ops.busy and os.path.exists(source) and not os.path.exists(target))
        QTest.qWait(150)
        assert open(source, "rb").read() == content and not page.tools.stack and not page.tools.returning
        page.go(folders.right)
        second.open_drive(Drive("jobb", folders.right, "Adat"))


def drag_event(kind, source, paths, where, keys=Qt.KeyboardModifier.NoModifier):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
    return SimpleNamespace(type=lambda: kind, source=lambda: source, mimeData=lambda: mime,
                           position=lambda: QPointF(where), modifiers=lambda: keys, setDropAction=lambda a: None,
                           accept=lambda: None, ignore=lambda: None)


def test_uvegeffektek_huzaskor(page, folders, shared_ctrl, monkeypatch):
    from PyQt6.QtCore import QEvent
    from kapocs import extra_uveg
    from kapocs.fajleffektek import bubble_pixmap
    st = shared_ctrl.settings
    old = st.value(extra_uveg.KEY)
    st.remove(extra_uveg.KEY)
    st.setValue("opt/move_dust", False)                                         # porhatás mellett ezek nem futnak
    try:
        page.b_split.click()
        second, fx = page.second, page.fx
        second.open_drive(Drive("jobb", folders.right, "Adat"))
        assert wait(lambda: second.model.rowCount(second.view.rootIndex()) == 3) and second.fx is fx
        # buborék
        rows = [page.model.index(os.path.join(folders.left, n)) for n in ("Projekt", "jegyzet.txt", "táj.png")]
        icons = [i.data(Qt.ItemDataRole.DecorationRole) for i in rows]
        one, many = bubble_pixmap(icons[:1], 1), bubble_pixmap(icons, 7)
        assert many.width() > one.width() and many.toImage().pixelColor(2, 2).alpha() == 0
        if os.environ.get("KAPOCS_KEPEK"):
            many.save(os.path.join(os.environ["KAPOCS_KEPEK"], "6_buborek.png"))
        # összeolvadás a másik panel mappájával
        view, drop = second.icons, second.icons.folder_drop
        port, paths = view.viewport(), [os.path.join(folders.left, "táj.png")]
        started = []
        monkeypatch.setattr(drop, "start", lambda *a: started.append(a))
        QTest.qWait(200)
        rect = view.visualRect(second.model.index(os.path.join(folders.right, "Mentés")))
        # a panel üres részén a megnyitott mappa a cél
        free = type(rect.center())(200, 420)
        drop.eventFilter(port, drag_event(QEvent.Type.DragMove, page.icons, paths, free))
        assert wait(lambda: fx.whole and fx.k > .95, 30)
        # a saját panelben közelítve a mappa már előre a fájl felé nyúlik
        near = rect.center() + type(rect.center())(10, rect.height() * 3 // 4)
        own = [os.path.join(folders.right, "Képek")]
        drop.eventFilter(port, drag_event(QEvent.Type.DragMove, view, own, near))
        QTest.qWait(300)
        assert wait(lambda: not fx.whole and 0 < fx.k < 1 and not fx.clash and drop.mark.isHidden(), 30)
        shot(page, "7_kozelit")
        spot = rect.center() + type(rect.center())(26, 18)
        drop.eventFilter(port, drag_event(QEvent.Type.DragMove, page.icons, paths, spot))
        assert wait(lambda: fx.k > .95 and drop.mark.isHidden(), 30)
        shot(page, "8_osszeolvad")
        drop.eventFilter(port, drag_event(QEvent.Type.Drop, page.icons, paths, spot))
        assert fx.flights and started == [(paths, os.path.join(folders.right, "Mentés"), True)]
        assert wait(lambda: not fx.isVisible() and not fx.timer.isActive(), 30)     # utána nem dolgozik
        # névütközés: mappán és a panel üres részén is
        open(os.path.join(folders.right, "Mentés", "táj.png"), "w").close()
        drop.eventFilter(port, drag_event(QEvent.Type.DragMove, page.icons, paths, spot))
        QTest.qWait(300)
        assert fx.clash == 1
        shot(page, "9_nevutkozes")
        drop.eventFilter(port, drag_event(QEvent.Type.DragLeave, page.icons, paths, spot))
        assert wait(lambda: not fx.isVisible(), 30) and not fx.clash
        # megérkezés: valódi áthelyezés a másik panelbe
        monkeypatch.undo()
        page.ops.run([os.path.join(folders.left, "adat.bin")], folders.right, True)
        assert wait(lambda: fx.flashes, 30)
        QTest.qWait(130)
        shot(page, "10_csattanas")
        assert wait(lambda: not fx.isVisible(), 30)
        # kikapcsolva semmi nem rajzol, és a régi kijelölő keret jelzi a célt
        st.setValue(extra_uveg.KEY, '{"on": [], "sound": false}')
        drop.eventFilter(port, drag_event(QEvent.Type.DragMove, page.icons, paths, spot))
        assert not fx.isVisible() and not drop.mark.isHidden()
        drop.eventFilter(port, drag_event(QEvent.Type.DragLeave, page.icons, paths, spot))
        st.remove(extra_uveg.KEY)
        st.setValue("extra/eco", True)
        assert not fx.on("fBub")
    finally:
        st.remove("opt/move_dust")
        st.remove("extra/eco")
        st.remove(extra_uveg.KEY)
        if old is not None:
            st.setValue(extra_uveg.KEY, old)


def test_allapotfrissites_megszunik_az_oldallal(shared_ctrl, app):
    from PyQt6 import sip
    from PyQt6.QtCore import QEvent

    page = fajlkezelo.FilesPage(shared_ctrl)
    try:
        page._ops_done("Kész")
        timer = page._status_timer
        assert timer.isActive() and timer.isSingleShot()
        assert timer.interval() == 5000
    finally:
        page.deleteLater()
        app.sendPostedEvents(page, QEvent.Type.DeferredDelete)
    assert sip.isdeleted(timer)
    app.processEvents()


def test_fenyszalak(page, folders, shared_ctrl):
    import json
    from kapocs import extra_uveg
    st, fx = shared_ctrl.settings, page.fx
    old = st.value(extra_uveg.KEY)
    extra = [os.path.join(folders.left, f"kép {n}.jpg") for n in range(12)]
    for path in extra:
        open(path, "wb").close()
    assert wait(lambda: page.model.rowCount(page.view.rootIndex()) == 17)
    QTest.qWait(200)

    def select(*names):
        model = page.view.selectionModel()
        model.clearSelection()
        for name in names:
            index = page.model.index(os.path.join(folders.left, name))
            model.select(index, QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
    try:
        st.setValue(extra_uveg.KEY, json.dumps({"on": ["fBub"], "sound": False}))
        select("Projekt", "táj.png")
        QTest.qWait(200)
        assert not fx.nets and not fx.timer.isActive()                          # kikapcsolva nem dolgozik
        st.setValue(extra_uveg.KEY, json.dumps({"on": ["fThread"], "sound": False}))
        select("Projekt", "kép 3.jpg", "táj.png", "jegyzet.txt")
        assert wait(lambda: fx.glow == 1.0)
        icons, links = fx.nets[0][:2]
        assert len(icons) == 4 and len(links) == 3
        shot(page, "11_fenyszalak")
        fx.net_since -= 20                                                      # nyugalomban ritkán néz körül
        assert wait(lambda: fx.timer.interval() == 250) and fx.isVisible()
        page.set_mode("details")
        select("Projekt", "kép 3.jpg", "táj.png")
        assert wait(lambda: fx.glow == 1.0 and len(fx.nets[0][0]) == 3)
        shot(page, "12_fenyszalak_lista")
        select("Projekt")                                                       # egy elemhez nincs mit kötni
        assert wait(lambda: not fx.isVisible() and not fx.timer.isActive() and not fx.nets)
        page.set_mode("icons")
        page.view.selectAll()
        assert wait(lambda: fx.glow == 1.0) and len(fx.nets[0][0]) == 17
        start = time.perf_counter()
        for _ in range(20):
            page.grab(page.panes_rect())
        print("rajz ms", (time.perf_counter() - start) * 50)
        page.go(os.path.join(folders.left, "Projekt"))
        assert wait(lambda: not fx.isVisible())
    finally:
        st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)


def test_derenges_es_vizfeny(page, folders, shared_ctrl):
    import json
    from kapocs import extra_uveg, fajlfenyek
    from kapocs.fajlikonok import document_icon, folder_icon
    st, light = shared_ctrl.settings, page.light
    old = st.value(extra_uveg.KEY)
    red, green = fajlfenyek.icon_color(folder_icon("#eb4053")), fajlfenyek.icon_color(document_icon("xlsx"))
    assert red.red() > red.blue() + 60 and green.green() > green.red() + 60
    assert wait(lambda: page.model.rowCount(page.view.rootIndex()) == 5)

    def look(*on):
        st.setValue(extra_uveg.KEY, json.dumps({"on": list(on), "sound": False}))
        light.refresh()
        QTest.qWait(120)
        return page.icons.viewport().grab().toImage()
    try:
        page.icons.viewport().removeEventFilter(light)
        plain = look()
        assert not light.timer.isActive()                    # kikapcsolva nem dolgozik
        glow = look("fAmb")
        assert glow != plain and not light.timer.isActive()  # a derengés állókép
        look("fAmb", "fCau")
        assert light.timer.isActive()
        before = light.t
        QTest.qWait(500)
        assert light.t > before
        shot(page, "15_vizfeny")
        light.until = 0
        assert wait(lambda: not light.timer.isActive())      # nyugalomban megáll
        still = page.icons.viewport().grab().toImage()
        assert still != glow
    finally:
        page.icons.viewport().installEventFilter(light)
        st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)
        light.refresh()


def test_mappa_fenye_a_tartalmae(page, folders):
    from kapocs import fajlfenyek
    green = fajlfenyek.CONTENT["sheet"]
    assert fajlfenyek.content_color(["lap.html", "adat.xlsx"]).name() == green      # egyenlőségnél a táblázat dönt
    assert fajlfenyek.content_color(["a.jpg", "b.png", "c.xlsx"]).name() == fajlfenyek.CONTENT["image"]
    assert fajlfenyek.content_color(["jegyzet", "x.txt"]) is None
    path = os.path.join(folders.left, "Számtan")
    for name in ("lap.html", "adat.xlsx"):
        open(os.path.join(path, name), "wb").close()
    page.tools.reset()
    page.view.viewport().update()
    assert wait(lambda: path in page.tools.cache)
    assert page.light._color(page.tools.cache[path]).name() == green
    page.tools.colors[path] = "#eb4053"                                             # a saját mappaszín erősebb
    page.tools.reset()
    page.tools.icon(path)
    assert wait(lambda: path in page.tools.cache)
    assert page.light._color(page.tools.cache[path]).name() == "#eb4053"
    page.tools.colors.clear()


def test_toltodo_felirat(page, folders, shared_ctrl, monkeypatch):
    import json
    from kapocs import extra_uveg
    st, fill = shared_ctrl.settings, page.fill
    old = st.value(extra_uveg.KEY)
    st.setValue(extra_uveg.KEY, json.dumps({"on": ["fLoad"], "sound": False}))
    page.light.refresh()
    big = os.path.join(folders.right, "Mentés", "nagy.iso")
    with open(big, "wb") as f:
        f.truncate(24 * 1024 * 1024)
    monkeypatch.setattr(page.ops, "CHUNK", 1024 * 1024)
    page.b_split.click()
    page.second.open_drive(Drive("jobb", folders.right, "Adat"))
    target = os.path.join(folders.left, "nagy.iso")
    try:
        assert wait(lambda: page.model.rowCount(page.view.rootIndex()) == 5)
        seen = []
        real = page.ops._tick

        def slow(verb, name):                                 # lassú meghajtó: 24 x 40 ms
            time.sleep(.04)
            real(verb, name)
        monkeypatch.setattr(page.ops, "_tick", slow)
        page.ops.run([big], folders.left, False)
        assert wait(lambda: target in fill.loads and .35 < fill.loads[target].now < .95)
        seen.append(fill.loads[target].now)
        index = page.model.index(target)
        assert wait(lambda: page.model.index(target).isValid(), 3)
        index = page.model.index(target)
        assert fill.state(index)[1] == 1.0
        shot(page, "18_toltodo")
        assert wait(lambda: not page.ops.busy)
        assert wait(lambda: not fill.loads and not fill.timer.isActive())           # a végén elhalványul, és nem dolgozik
        assert os.path.getsize(target) == 24 * 1024 * 1024
        # mappába másolva a látható célmappa telik; megszakításkor nem telik meg
        inner = os.path.join(folders.right, "Képek")
        page.ops.run([target], inner, False)
        assert wait(lambda: inner in fill.loads and fill.loads[inner].now > .2)
        page.ops.cancel()
        assert wait(lambda: not page.ops.busy and not fill.loads)
        # saját letöltés: a „.part” fájl, a végén a végleges név
        item = SimpleNamespace(state="running", total=100, done=40, path=target + "x", part=target + "x.part")
        fill.downloaded(item)
        assert fill.loads[item.part].want == .4
        item.state = "done"
        fill.downloaded(item)
        assert item.part not in fill.loads and item.path in fill.loads
        assert wait(lambda: not fill.loads)
        item.state = "error"
        fill.downloaded(item)
        assert not fill.loads
        # listás nézet
        page.set_mode("details")
        fill.set(target, .6)
        QTest.qWait(700)
        shot(page, "19_toltodo_lista")
        fill.drop(target)
    finally:
        st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)
        page.light.refresh()


@pytest.mark.parametrize("suffix", ["", ".download", ".crdownload"])
def test_toltodo_felirat_bongeszomotor(page, folders, shared_ctrl, monkeypatch, suffix):
    """A böngészőmotor „.part.download” néven ír: a felirat azon is telik, és újra is rajzolódik."""
    import json
    from kapocs import extra_uveg
    st, fill = shared_ctrl.settings, page.fill
    old = st.value(extra_uveg.KEY)
    st.setValue(extra_uveg.KEY, json.dumps({"on": ["fLoad"], "sound": False}))
    page.light.refresh()
    final = os.path.join(folders.left, "film.mp4")
    shown, other = final + ".part" + suffix, os.path.join(folders.left, "mas.download")
    for name in (shown, other):
        open(name, "wb").close()
    item = SimpleNamespace(state="running", total=100, done=40, path=final, part=final + ".part")
    try:
        assert wait(lambda: page.model.index(shown).isValid() and page.model.index(other).isValid())
        drawn = []
        real = page.view.visualRect
        monkeypatch.setattr(page.view, "visualRect", lambda i: (drawn.append(page.model.filePath(i)), real(i))[1])
        fill.downloaded(item)
        assert wait(lambda: fill.loads[item.part].now == .4)
        assert fill.state(page.model.index(shown)) == (.4, 1.0)
        assert fill.state(page.model.index(other)) is None
        drawn.clear()                                         # a rendes kirajzolás hívásai nem számítanak
        fill._repaint([item.part])
        assert shown in drawn and other not in drawn
        os.rename(shown, final)
        item.state = "done"
        fill.downloaded(item)
        assert item.part not in fill.loads and final in fill.loads
        assert wait(lambda: not fill.loads)
    finally:
        fill.drop(item.part)
        st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)
        page.light.refresh()


def test_verziok_felismerese():
    from kapocs.fajlverziok import families, parse
    when = dict(zip(("Kapocs_V3", "Kapocs_V3.2.2"), (200, 100)))

    def older(*names, folder=False, times=None):
        got = families([(n, folder) for n in names], lambda n, _d: (times or when).get(n, 50))
        return {k: [row[0] for row in rows] for k, rows in got.items()}
    assert older("terv_v1.pdf", "terv_v10.pdf", "terv_v2.pdf") == {"terv_v10.pdf": ["terv_v2.pdf", "terv_v1.pdf"]}
    assert older("Kapocs_V3", "Kapocs_V3.2.2", folder=True) == {"Kapocs_V3": ["Kapocs_V3.2.2"]}       # itt az idő dönt
    assert older("Kapocs-3.4.2.tar.gz", "Kapocs-3.4.10.tar.gz") == {"Kapocs-3.4.10.tar.gz": ["Kapocs-3.4.2.tar.gz"]}
    assert older("levél.odt", "levél (1).odt", "levél.odt.bak") == {"levél.odt": ["levél (1).odt", "levél.odt.bak"]}
    # ami nem változat: sorszámozott képek, dátumok, más kiterjesztés, csak hasonló név
    assert not older("nyaralás (1).jpg", "nyaralás (2).jpg", "IMG_20261208.jpg", "IMG_20261209.jpg")
    assert not older("2026.12.08 terv", "2026.12.09 terv", folder=True)
    assert not older("terv_v1.pdf", "terv_v2.odt", "my file.txt", "my_file.txt")
    assert parse("v2.txt", False) is None


def test_verzioretegek(page, folders, shared_ctrl):
    import json
    from kapocs import extra_uveg, nevsav
    st, layers = shared_ctrl.settings, page.layers
    old = st.value(extra_uveg.KEY)
    st.setValue(extra_uveg.KEY, json.dumps({"on": ["fVers"], "sound": False}))
    page.light.refresh()
    for n in range(1, 6):
        path = os.path.join(folders.left, f"térkép_v{n}.pdf")
        open(path, "wb").close()
        os.utime(path, (1790000000 - (5 - n) * 1500000,) * 2)
    head = os.path.join(folders.left, "térkép_v5.pdf")
    try:
        assert wait(lambda: head in layers.found)
        assert len(layers.found) == 1 and len(layers.found[head]) == 4
        QTest.qWait(200)
        view, index = page.icons, page.model.index(head)
        strip = nevsav.layout(view.visualRect(index), view.fontMetrics(), index.data(Qt.ItemDataRole.DecorationRole),
                              view.iconSize().width())[1]
        layers._point(strip.center())
        fan = layers.fan
        assert fan.isVisible() and wait(lambda: fan.k == 1.0)
        shot(page, "20_verziok")
        assert fan.rows[0][1].startswith("v4 · ")
        # kattintás a második lapra: az a változat lesz kijelölve, a mappa tartalma nem változik
        target, before = fan.rows[1][0], sorted(os.listdir(folders.left))
        QTest.mouseClick(fan, Qt.MouseButton.LeftButton, pos=list(fan._rects())[1][1].center().toPoint())
        assert page.selected() == [target] and not fan.isVisible() and sorted(os.listdir(folders.left)) == before
        layers._point(strip.center())
        layers._point(strip.center() + type(strip.center())(0, 200))
        assert wait(lambda: not fan.isVisible() and not fan.timer.isActive())
        os.remove(target)
        assert wait(lambda: len(layers.found[head]) == 3)                     # a mappa változását követi
        st.setValue(extra_uveg.KEY, json.dumps({"on": [], "sound": False}))
        page.light.refresh()
        assert not layers.older(page.model.index(head))
    finally:
        st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)
        page.light.refresh()


def test_legyezo_gorgovel(page, folders, shared_ctrl):
    import json
    import shutil
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QWheelEvent
    from kapocs import extra_uveg
    from kapocs.fajllegyezo import contents
    st, fan, view = shared_ctrl.settings, page.fan, page.icons
    old = st.value(extra_uveg.KEY)
    st.setValue(extra_uveg.KEY, json.dumps({"on": ["fFan"], "sound": False}))
    page.light.refresh()
    inner, empty = os.path.join(folders.left, "Projekt"), os.path.join(folders.left, "Számtan")
    for n, name in enumerate(("terv.pdf", "adat.xlsx", "zene.mp3", "kód.py", "levél.odt", ".rejtett")):
        path = os.path.join(inner, name)
        open(path, "wb").close()
        os.utime(path, (1790000000 - n * 1000,) * 2)
    shutil.copy(os.path.join(folders.left, "táj.png"), inner)
    os.mkdir(os.path.join(inner, "Almappa"))
    rows, total = contents(inner)
    assert total == 7 and [os.path.basename(p) for p, _d in rows][:3] == ["táj.png", "terv.pdf", "adat.xlsx"]
    assert rows[-1][1] and os.path.basename(rows[-1][0]) == "Almappa"

    def spot(path, dy=-20):
        return view.visualRect(page.model.index(path)).center() + QPoint(0, dy)

    def wheel(pos, delta=-120, keys=Qt.KeyboardModifier.NoModifier):
        event = QWheelEvent(QPointF(pos), QPointF(view.viewport().mapToGlobal(pos)), QPoint(), QPoint(0, delta),
                            Qt.MouseButton.NoButton, keys, Qt.ScrollPhase.NoScrollPhase, False)
        return page.wheel_fan.eventFilter(view.viewport(), event)
    try:
        assert wait(lambda: page.model.rowCount(view.rootIndex()) == 5)
        QTest.qWait(200)
        assert not wheel(spot(inner), keys=Qt.KeyboardModifier.ControlModifier)         # az ikonméreté
        assert not wheel(spot(inner, 60)) and not wheel(spot(os.path.join(folders.left, "táj.png")))   # felirat, fájl
        assert wheel(spot(inner)) and wait(lambda: fan.isVisible() and fan.k > .99)
        for _ in range(3):
            assert wheel(spot(inner))
        assert wait(lambda: fan.pos_ == 3.0 and not fan.timer.isActive())               # megállva nem dolgozik
        shot(page, "22_legyezo")
        for _ in range(12):
            wheel(spot(inner))
        assert wait(lambda: fan.pos_ == 6.0)                                            # a végén megáll
        fan.leaving.start()
        assert wait(lambda: not fan.isVisible() and not fan.folder)
        # üres mappán nem nyílik ki semmi
        wheel(spot(empty))
        QTest.qWait(200)
        assert not fan.isVisible() and not fan.want
        # görgethető listában a frissen odaért egér görget, nem legyezőt nyit
        for n in range(150):
            open(os.path.join(folders.left, f"x{n}.txt"), "wb").close()
        assert wait(lambda: view.verticalScrollBar().maximum() > 0)
        QTest.qWait(100)
        page.wheel_fan.under, page.wheel_fan.since = inner, time.monotonic()
        assert not wheel(spot(inner))
        page.wheel_fan.since -= 2
        page.wheel_fan.scrolled -= 2
        assert wheel(spot(inner)) and wait(lambda: fan.isVisible())
        view.verticalScrollBar().setValue(40)
        assert not fan.isVisible()
        st.setValue(extra_uveg.KEY, json.dumps({"on": [], "sound": False}))
        page.light.refresh()
        assert not wheel(spot(inner))
    finally:
        fan.shut(now=True)
        st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)
        page.light.refresh()


def test_fenykarika(page, folders, shared_ctrl):
    import json
    from kapocs import extra_uveg
    st, fx, view = shared_ctrl.settings, page.fx, page.icons
    old = st.value(extra_uveg.KEY)
    st.setValue(extra_uveg.KEY, json.dumps({"on": ["fHalo"], "sound": False}))
    try:
        assert wait(lambda: page.model.rowCount(view.rootIndex()) == 5)
        QTest.qWait(200)

        def click(name, keys=Qt.KeyboardModifier.NoModifier):
            rect = view.visualRect(page.model.index(os.path.join(folders.left, name)))
            QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, keys, rect.center())
        click("táj.png")
        assert not fx.rings                                                     # csak mappánál
        click("Számtan")
        assert len(fx.rings) == 1 and fx.isVisible()
        QTest.qWait(420)
        shot(page, "23_fenykarika")
        page.go(os.path.join(folders.left, "Számtan"))                          # megnyitás közben sem akad el
        assert wait(lambda: not fx.rings and not fx.isVisible() and not fx.timer.isActive())
        page.go(folders.left)
        page.set_mode("details")
        QTest.qWait(200)
        fx.clicked(page.tree, page.model.index(os.path.join(folders.left, "Projekt")))
        assert len(fx.rings) == 1
        assert wait(lambda: not fx.rings)
        st.setValue(extra_uveg.KEY, json.dumps({"on": [], "sound": False}))
        fx.clicked(page.tree, page.model.index(os.path.join(folders.left, "Projekt")))
        assert not fx.rings
    finally:
        st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)


def test_surlodasi_csik(page, folders, shared_ctrl):
    import json
    from PyQt6.QtCore import QEvent
    from kapocs import extra_uveg
    st, fx, view = shared_ctrl.settings, page.fx, page.icons
    old = st.value(extra_uveg.KEY)
    drop, port, paths = view.folder_drop, view.viewport(), [os.path.join(folders.left, "táj.png")]

    def pull(step, count=18):
        for n in range(count):
            drop.eventFilter(port, drag_event(QEvent.Type.DragMove, view, paths,
                                              QPointF(60 + n * step, 420 + 60 * ((n * step / 300) % 1)).toPoint()))
            QTest.qWait(12)
    try:
        st.setValue(extra_uveg.KEY, json.dumps({"on": ["fTrail"], "sound": False}))
        pull(2)
        assert not fx.trail and not fx.sparks                                   # lassú húzásnál nincs
        QTest.qWait(200)
        pull(40)
        assert len(fx.trail) > 3 and fx.sparks and fx.isVisible()
        shot(page, "25_surlodas")
        assert wait(lambda: not fx.trail and not fx.sparks and not fx.isVisible() and not fx.timer.isActive(), 2)
        st.setValue(extra_uveg.KEY, json.dumps({"on": [], "sound": False}))
        pull(40)
        assert not fx.trail
    finally:
        fx.leave()
        st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)


def test_nagyito_elonezet(page, folders, shared_ctrl):
    import json
    from PyQt6.QtCore import QPoint
    from kapocs import extra_uveg
    st, lens, view = shared_ctrl.settings, page.lens, page.icons
    old = st.value(extra_uveg.KEY)
    st.setValue(extra_uveg.KEY, json.dumps({"on": ["fLens"], "sound": False}))
    page.light.refresh()
    with open(os.path.join(folders.left, "jegyzet.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(f"{n}. sor: árvíztűrő tükörfúrógép, hosszabb szöveg a nagyítóhoz" for n in range(1, 60)))

    def spot(name, dx=0, dy=-20):
        return view.visualRect(page.model.index(os.path.join(folders.left, name))).center() + QPoint(dx, dy)
    try:
        assert wait(lambda: page.model.rowCount(view.rootIndex()) == 5)
        QTest.qWait(200)
        page.lens_watch._moved(spot("Projekt"))
        assert not lens.path                                                    # mappán nincs nagyító
        page.lens_watch._moved(spot("táj.png"))
        assert lens.path and not lens.isVisible()                               # csak várakozás után nyílik
        assert wait(lambda: lens.isVisible() and lens.k == 1.0 and not lens.timer.isActive())
        assert lens.span.width() > lens.width()
        page.lens_watch._moved(spot("táj.png", 20))
        assert wait(lambda: lens.look.x() > .65 and not lens.timer.isActive())  # az egérrel bejárható
        shot(page, "26_nagyito_kep")
        page.lens_watch._moved(spot("táj.png", 0, 60))                          # a feliraton becsukódik
        assert wait(lambda: not lens.isVisible() and lens.content is None)
        page.lens_watch._moved(spot("jegyzet.txt", -6, -34))
        assert wait(lambda: lens.isVisible() and lens.k == 1.0)
        assert lens.look.y() == 0 and lens.span.height() > lens.height()        # a szöveg az elejével kezdődik
        shot(page, "27_nagyito_szoveg")
        page.lens_watch._moved(spot("jegyzet.txt", -6, -14))
        assert wait(lambda: lens.look.y() > .4)
        QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=spot("jegyzet.txt"))
        assert not lens.isVisible()
        QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=spot("jegyzet.txt"))
        page.lens_watch._moved(spot("adat.bin"))                                # amiről nincs mit mutatni
        QTest.qWait(1300)
        assert not lens.isVisible()
        lens.shut(now=True)
        st.setValue(extra_uveg.KEY, json.dumps({"on": [], "sound": False}))
        page.light.refresh()
        page.lens_watch._moved(spot("táj.png"))
        QTest.qWait(1100)
        assert not lens.isVisible()
    finally:
        lens.shut(now=True)
        st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)
        page.light.refresh()


def test_napszak_fenye(page, folders, shared_ctrl):
    import json
    from kapocs import extra_uveg
    from kapocs.fajlfenyek import daylight
    side, color, power = daylight(7)
    assert side < -.7 and color.red() > color.blue() + 100                      # reggel balról, narancs
    side, color, power = daylight(12)
    assert side == 0 and color.name() == "#ffffff" and power == 1
    side, color, power = daylight(20)
    assert side == 1 and color.blue() > color.red() + 60                        # este jobbról, kék
    assert daylight(23.5) == daylight(2) == daylight(22)
    st, light = shared_ctrl.settings, page.light
    old = st.value(extra_uveg.KEY)
    try:
        assert wait(lambda: page.model.rowCount(page.view.rootIndex()) == 5)

        def look(hour, *on):
            st.setValue(extra_uveg.KEY, json.dumps({"on": list(on), "sound": False}))
            light.sun = daylight(hour)
            light.days.clear()
            light.refresh()
            QTest.qWait(100)
            return page.icons.viewport().grab().toImage()
        plain, noon, evening = look(12), look(12, "fDay"), look(20, "fDay")
        assert plain != noon and noon != evening and not light.timer.isActive()  # állókép, nem animál
        light._clock()                                                          # visszaáll a valódi órára
        now = time.localtime()
        assert light.sun == daylight((now.tm_hour * 60 + now.tm_min) // 5 / 12)
    finally:
        st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)
        light.refresh()
