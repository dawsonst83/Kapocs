"""Két egymás alatti panelnél mindkét félnek saját, oldalt kinyíló mappafája van; egymás mellett csak alul nyílik."""
import os

import pytest
from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtTest import QTest

from kapocs.meghajtok import Drive
from test_fajlpanelek import folders, page, shot, wait  # noqa: F401
from test_meghajtovalaszto import places  # noqa: F401


@pytest.fixture
def two(page, folders, shared_ctrl):  # noqa: F811
    st, keys = shared_ctrl.settings, ("opt/files_tree", "opt/files_tree_pinned", "opt/files_tree_pinned_first")
    old = {key: st.value(key) for key in keys if st.contains(key)}
    for key in keys:
        st.remove(key)
    page.apply_tree_opt()
    page.b_split.click()
    page.second.open_drive(Drive("jobb", folders.right, "Adat"))
    assert wait(lambda: page.second.model.rowCount(page.second.view.rootIndex()) == 3)
    QTest.qWait(80)
    yield page
    for key in keys:
        st.remove(key)
    for key, value in old.items():
        st.setValue(key, value)


def spot(page, widget):  # noqa: F811
    return QRect(widget.mapTo(page, QPoint(0, 0)), widget.size())


def slide(tree, wide, monkeypatch):
    monkeypatch.setattr(tree, "underMouse", lambda: wide)
    tree._slide(wide)
    assert wait(lambda: tree._w == (tree.wide() if wide else tree.NARROW))


@pytest.fixture
def rows(two):
    """Egymás alatti panelek: itt van oldalsó mappafa."""
    two.b_rows.click()
    QTest.qWait(120)
    yield two
    if two._vertical():
        two.b_rows.click()


def test_egymas_alatt_mindket_felen_van(rows, folders, monkeypatch):  # noqa: F811
    first, second = rows.ftree, rows.second.ftree
    for pane, tree in ((rows, first), (rows.second, second)):
        assert tree.isVisible() and spot(rows, tree).right() == spot(rows, pane.views).right()
        assert spot(rows, pane.icons).right() < spot(rows, tree).left()         # csukva semmit sem takar
    slide(first, True, monkeypatch)
    slide(second, True, monkeypatch)
    shot(rows, "95_ket_mappafa")
    assert second.page.views.mask().boundingRect().width() == rows.second.views.width() - second._w
    assert not spot(rows, first).intersects(spot(rows, second))
    assert rows.views.mask().boundingRect().right() == rows.views.width() - first._w - 1        # az éles nevek nem látszanak alatta
    assert first.dmodel.filePath(first.tree.rootIndex()) == folders.left
    assert second.dmodel.filePath(second.tree.rootIndex()) == folders.right
    # mindegyik a saját paneljét lépteti, és az lesz az aktív
    assert rows.pane() is rows.second
    first._clicked(first.dmodel.index(os.path.join(folders.left, "Projekt")))
    assert rows.current() == os.path.join(folders.left, "Projekt") and rows.second.current() == folders.right
    assert rows.pane() is rows
    second._clicked(second.dmodel.index(os.path.join(folders.right, "Képek")))
    assert rows.second.current() == os.path.join(folders.right, "Képek") and rows.pane() is rows.second
    slide(first, False, monkeypatch)
    slide(second, False, monkeypatch)
    assert rows.views.mask().isEmpty() and rows.second.views.mask().isEmpty()


def test_kulon_rogzitheto(rows, shared_ctrl):
    first, second = rows.ftree, rows.second.ftree
    first.pin.click()
    QTest.qWait(80)
    assert first.pinned and not second.pinned
    assert shared_ctrl.opt("files_tree_pinned_first", False) and not shared_ctrl.opt("files_tree_pinned", False)
    assert first._w == first.wide() <= rows.views.width() // 2 + 1              # a fájloknak is marad hely
    assert spot(rows, rows.icons).right() < spot(rows, first).left()
    rows.b_split.click()                                                        # egy panel: a saját rögzítése szerint, csukva
    QTest.qWait(80)
    assert first.isVisible() and not first.pinned and wait(lambda: first._w == first.NARROW)
    rows.b_split.click()
    QTest.qWait(80)
    assert first.pinned and not second.pinned
    first.pin.click()


def test_egymas_mellett_csak_alul(two, shared_ctrl, monkeypatch):
    """Egymás mellett a mappafa csak a panel alján van: az oldalsó fül nem látszik, és helyet sem foglal."""
    def only_below():
        return all(not pane.ftree.isVisible() and pane.drawer.isVisible() and pane._margins[0] == pane._margins[2] == 0
                   and pane.views.mask().isEmpty() for pane in (two, two.second))
    assert only_below()
    shot(two, "97_egymas_mellett")
    two.b_rows.click()
    QTest.qWait(80)
    slide(two.ftree, True, monkeypatch)                                         # nyitva és rögzítve hagyva sem marad ott
    two.second.ftree.pin.click()
    two.b_rows.click()
    QTest.qWait(300)
    assert only_below() and not two.second.ftree.pinned
    two.resize(two.width() - 40, two.height())
    QTest.qWait(80)
    assert only_below()
    two.b_rows.click()
    QTest.qWait(80)
    assert two.ftree.isVisible() and two.second.ftree.pinned                    # a rögzítést megjegyzi
    shared_ctrl.settings.setValue("opt/files_tree", False)
    two.apply_tree_opt()
    assert not two.ftree.isVisible() and not two.second.ftree.isVisible()
    assert two._margins[0] == two._margins[2] == 0 and two.second._margins[2] == 0
    two.b_rows.click()
    two.b_split.click()
    shared_ctrl.settings.remove("opt/files_tree")
    two.apply_tree_opt()
    assert two.ftree.isVisible()                                                # egy panelnél megmarad oldalt
    two.b_split.click()


@pytest.mark.parametrize("light", (True, False))
def test_a_ful_felirata_kifer(rows, light):
    """A „Mappák” szó nem lóghat le a keskeny fülről: a két szélén üres marad egy-egy képpont."""
    from PyQt6.QtGui import QColor, QImage, QRegion
    from PyQt6.QtWidgets import QWidget
    for tree in (rows.ftree, rows.second.ftree):
        handle, tree.light_ink = tree.handle, light                             # világos betű sötét üvegen és fordítva
        image = QImage(handle.size(), QImage.Format.Format_ARGB32)
        image.fill(QColor("#205060" if light else "#c8dde4"))
        handle.render(image, QPoint(), QRegion(), QWidget.RenderFlag(0))        # az ablak háttere nélkül
        if os.environ.get("KAPOCS_KEPEK"):
            image.copy(0, 0, image.width(), 110).scaledToWidth(200).save(
                os.path.join(os.environ["KAPOCS_KEPEK"], f"98_ful_{'vilagos' if light else 'sotet'}.png"))
        ink = QColor("#ffffff" if tree.light_ink else "#12303c")

        def near(x, y):
            c = image.pixelColor(x, y)
            return abs(c.red() - ink.red()) + abs(c.green() - ink.green()) + abs(c.blue() - ink.blue()) < 90
        columns = {x for x in range(image.width()) for y in range(30, 100) if near(x, y)}
        assert columns and 2 <= min(columns) and max(columns) <= image.width() - 3
        assert abs((min(columns) + max(columns)) / 2 - image.width() / 2) <= 3


# ---------------------------------------------------------------- a mappák fölött az összes meghajtó
def labels(rows):
    return [rows.topLevelItem(i).text(0) for i in range(rows.topLevelItemCount())]


def press(rows, n):
    rows.scrollToItem(rows.topLevelItem(n))
    QTest.mouseClick(rows.viewport(), Qt.MouseButton.LeftButton, pos=rows.visualItemRect(rows.topLevelItem(n)).center())


@pytest.fixture
def opener(page, monkeypatch):  # noqa: F811
    """Az ablak helyett: a kért meghajtó a próbaoldal aktív paneljében nyílik meg; ami nincs csatolva, az csak bekerül."""
    asked = []

    def open_any(drive, folder=""):
        asked.append(drive.label)
        if drive.usable:
            page.pane().open_drive(drive, folder)
    monkeypatch.setattr(page.ctrl.window, "open_any_drive", open_any)
    return asked


def test_a_mappak_folott_minden_meghajto(page, places, folders, opener, monkeypatch):  # noqa: F811
    tree, rows = page.ftree, page.ftree.drives
    slide(tree, True, monkeypatch)
    QTest.qWait(60)
    shot(page, "96_meghajtok_a_mappak_folott")
    assert labels(rows) == ["Saját mappa", "Samsung", "Kingston", "PENDRIVE", "KINGSTON 64"]
    assert rows.currentItem().text(0) == "Samsung" and [r.text(0) for r in rows.selectedItems()] == ["Samsung"]
    assert spot(page, rows).bottom() < spot(page, tree.tree).top() and tree.tree.height() >= tree.body.height() // 3
    assert rows.verticalScrollBar().maximum() == 0                              # ennyi meghajtónál mind kifér
    press(rows, 2)                                                              # egy másik: az ő mappái jönnek
    assert opener == ["Kingston"] and page.current() == folders.right
    assert tree.dmodel.filePath(tree.tree.rootIndex()) == folders.right and rows.currentItem().text(0) == "Kingston"
    assert wait(lambda: tree.dmodel.rowCount(tree.tree.rootIndex()) == 3)
    tree._clicked(tree.dmodel.index(os.path.join(folders.right, "Képek")))
    assert page.current() == os.path.join(folders.right, "Képek") and rows.currentItem().text(0) == "Kingston"
    press(rows, 4)                                                              # még nincs csatolva: a kijelölés marad
    assert opener[-1] == "KINGSTON 64" and page.current() == os.path.join(folders.right, "Képek")
    assert rows.currentItem().text(0) == "Kingston"
    press(rows, 2)                                                              # a megnyitotté a gyökerébe visz
    assert page.current() == folders.right
    slide(tree, False, monkeypatch)


def test_a_meghajtosorok_kovetik_a_csatolast(page, places, opener, monkeypatch):  # noqa: F811
    tree, rows = page.ftree, page.ftree.drives
    slide(tree, True, monkeypatch)
    old = rows.topLevelItem(0)
    rows.refresh()
    assert rows.topLevelItem(0) is old                                          # változás nélkül nem épül újra
    gone = places.pop(3)
    page.drives_changed(places)                                                 # nyitva kihúzták a pendrive-ot
    assert gone.label not in labels(rows) and len(labels(rows)) == 4 and rows.currentItem().text(0) == "Samsung"
    slide(tree, False, monkeypatch)
    places.append(gone)
    page.drives_changed(places)
    assert len(labels(rows)) == 4                                               # csukva nem dolgozik, nyitáskor frissül
    slide(tree, True, monkeypatch)
    assert labels(rows)[-1] == "PENDRIVE"
    for n in range(30):
        places.append(Drive(f"/mnt/{n}", "/", f"Lemez {n}"))
    rows.refresh()
    QTest.qWait(60)
    assert rows.height() <= tree.height() // 2 + 1 and tree.tree.height() > 100  # sok meghajtónál görgethető
    assert rows.verticalScrollBar().maximum() > 0
    page.drive = Drive("mappa:/x", "/x", "Megnyitott mappa")
    rows.mark()
    assert rows.currentItem() is None and not rows.selectedItems()
    slide(tree, False, monkeypatch)


def test_ket_panelnel_a_sajatjaban_nyilik(two, places, folders, opener, monkeypatch):  # noqa: F811
    """Egymás mellett az alul nyíló sávban a mappák mellett van a lista; mindkét panel a sajátját nyitja."""
    first, second = two.drawer, two.second.drawer
    for drawer in (first, second):
        monkeypatch.setattr(drawer, "underMouse", lambda: True)
        drawer._slide(True)
        assert wait(lambda d=drawer: d._h == d.full())
    QTest.qWait(60)
    shot(two, "97_meghajtok_a_fiokban")
    assert labels(first.drives) == labels(second.drives) and len(labels(first.drives)) == 5
    assert first.drives.currentItem().text(0) == "Samsung" and second.drives.currentItem() is None
    assert spot(two, first.drives).right() < spot(two, first.tree).left()
    assert first.drives.height() == first.tree.height()
    assert two.pane() is two.second
    press(first.drives, 2)
    assert two.current() == folders.right and two.pane() is two and two.second.current() == folders.right
    assert first.drives.currentItem().text(0) == "Kingston"
    assert two.ftree.dmodel.filePath(first.tree.rootIndex()) == folders.right
    press(second.drives, 1)
    assert two.second.current() == folders.left and two.current() == folders.right and two.pane() is two.second
    for drawer in (first, second):
        monkeypatch.setattr(drawer, "underMouse", lambda: False)
        drawer._slide(False)
        assert wait(lambda d=drawer: d._h == d.NARROW)
