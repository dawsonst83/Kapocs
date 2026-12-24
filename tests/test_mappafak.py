"""Két panelnél mindkét félnek saját, a külső szélen kinyíló mappafája van."""
import os

import pytest
from PyQt6.QtCore import QPoint, QRect
from PyQt6.QtTest import QTest

from kapocs.meghajtok import Drive
from test_fajlpanelek import folders, page, shot, wait  # noqa: F401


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


def test_mindket_felen_van(two, folders, monkeypatch):  # noqa: F811
    first, second = two.ftree, two.second.ftree
    assert first.isVisible() and second.isVisible() and first.left and not second.left
    assert spot(two, first).left() == spot(two, two.views).left()
    assert spot(two, second).right() == spot(two, two.second.views).right()
    assert spot(two, two.icons).left() > spot(two, first).right()               # csukva semmit sem takar
    slide(first, True, monkeypatch)
    slide(second, True, monkeypatch)
    shot(two, "95_ket_mappafa")
    assert spot(two, first).left() == spot(two, two.views).left() and first.behind is not None
    assert two.views.mask().boundingRect().left() == first._w                   # az éles nevek nem látszanak alatta
    assert not spot(two, first).intersects(spot(two, second))
    assert first.dmodel.filePath(first.tree.rootIndex()) == folders.left
    assert second.dmodel.filePath(second.tree.rootIndex()) == folders.right
    # mindegyik a saját paneljét lépteti, és az lesz az aktív
    assert two.pane() is two.second
    first._clicked(first.dmodel.index(os.path.join(folders.left, "Projekt")))
    assert two.current() == os.path.join(folders.left, "Projekt") and two.second.current() == folders.right
    assert two.pane() is two
    second._clicked(second.dmodel.index(os.path.join(folders.right, "Képek")))
    assert two.second.current() == os.path.join(folders.right, "Képek") and two.pane() is two.second
    slide(first, False, monkeypatch)
    slide(second, False, monkeypatch)
    assert two.views.mask().isEmpty() and two.second.views.mask().isEmpty()


def test_kulon_rogzitheto(two, shared_ctrl):
    first, second = two.ftree, two.second.ftree
    first.pin.click()
    QTest.qWait(80)
    assert first.pinned and not second.pinned
    assert shared_ctrl.opt("files_tree_pinned_first", False) and not shared_ctrl.opt("files_tree_pinned", False)
    assert first._w == first.wide() <= two.views.width() // 2 + 1               # a fájloknak is marad hely
    assert spot(two, two.icons).left() > spot(two, first).right()
    shot(two, "96_bal_rogzitve")
    two.split.setSizes([300, 700])
    two._panes_moved()
    QTest.qWait(80)
    assert first._w == first.wide() and spot(two, two.icons).left() > spot(two, first).right()
    two.b_split.click()                                                         # egy panel: megint jobb oldalt, csukva
    QTest.qWait(80)
    assert not first.left and not first.pinned and two._margins[2] == 0
    assert spot(two, first).right() == spot(two, two.views).right()
    two.b_split.click()
    QTest.qWait(80)
    assert first.left and first.pinned and not second.pinned
    first.pin.click()


def test_egymas_alatt_es_kikapcsolva(two, shared_ctrl):
    two.b_rows.click()
    QTest.qWait(120)
    first, second = two.ftree, two.second.ftree
    assert first.isVisible() and second.isVisible() and not first.left and not second.left
    assert spot(two, first).right() == spot(two, two.views).right() and two._margins[2] == 0
    shot(two, "97_egymas_alatt")
    two.b_rows.click()
    QTest.qWait(80)
    assert first.left
    shared_ctrl.settings.setValue("opt/files_tree", False)
    two.apply_tree_opt()
    assert not first.isVisible() and not second.isVisible()
    assert two._margins[0] == two._margins[2] == 0 and two.second._margins[0] == 0


@pytest.mark.parametrize("light", (True, False))
def test_a_ful_felirata_kifer(two, light):
    """A „Mappák” szó nem lóghat le a keskeny fülről: a két szélén üres marad egy-egy képpont."""
    from PyQt6.QtGui import QColor, QImage, QRegion
    from PyQt6.QtWidgets import QWidget
    for tree in (two.ftree, two.second.ftree):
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
