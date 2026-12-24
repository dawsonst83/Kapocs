"""Két egymás melletti panelnél a mappafa és az elérési út a panel aljáról nyílik felfelé."""
import os

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest

from test_fajlpanelek import folders, page, shot, wait  # noqa: F401
from test_mappafak import spot, two  # noqa: F401


def slide(drawer, up, monkeypatch):
    monkeypatch.setattr(drawer, "underMouse", lambda: up)
    drawer._slide(up)
    assert wait(lambda: drawer._h == (drawer.full() if up else drawer.NARROW))


def test_lentrol_nyilik(two, folders, monkeypatch):  # noqa: F811
    first, second = two.drawer, two.second.drawer
    for pane, drawer in ((two, first), (two.second, second)):
        assert drawer.isVisible() and not pane.crumb.isVisible()
        assert spot(two, drawer).bottom() <= spot(two, pane.frame).bottom()
        assert spot(two, drawer).top() > spot(two, pane.views).bottom()         # csukva semmit sem takar
        assert spot(two, pane.views).top() - spot(two, pane.frame).top() <= 6   # fent felszabadult a hely
        assert not spot(two, drawer).intersects(two.bin.geometry())
    assert first.handle.text() == "bal" and first.handle.toolTip() == folders.left
    shot(two, "99_utvonal_csukva")
    margins, bottom = list(two._margins), spot(two, first).bottom()
    slide(first, True, monkeypatch)
    shot(two, "99_utvonal_nyitva")
    assert two.crumb.isVisible() and spot(two, first).bottom() == bottom        # felfelé nő, az alja marad
    assert spot(two, first).contains(spot(two, two.crumb)) and spot(two, two.crumb).bottom() < spot(two, first.handle).top()
    assert not second.is_open() and first.behind is not None
    assert not spot(two, first).intersects(two.bin.geometry())                  # a Kuka arrébb megy előle
    assert not two.ftree.isVisible()                                            # oldalt nincs külön mappafa
    assert two.views.mask().boundingRect().height() == two.views.height() - first.covered(two.views)
    assert two._margins == margins                                              # a fájlok nem ugrálnak
    two.crumb.path_clicked.emit(os.path.dirname(folders.left))
    assert two.current() == os.path.dirname(folders.left) and two.second.current() == folders.right
    assert first.handle.text() == os.path.basename(os.path.dirname(folders.left))
    slide(first, False, monkeypatch)
    assert not two.crumb.isVisible() and two.views.mask().isEmpty()


def test_csak_egymas_mellett(two):  # noqa: F811
    def on_top():
        return two.crumb.parent() is two.frame and two.crumb.isVisible() and two.crumb.y() < two.views.y()
    two.b_rows.click()                                                          # egymás alatt marad felül
    QTest.qWait(80)
    assert on_top() and not two.drawer.isVisible() and not two.second.drawer.isVisible()
    two.b_rows.click()
    QTest.qWait(80)
    assert two.drawer.isVisible() and not on_top()
    two.b_split.click()
    QTest.qWait(80)
    assert on_top() and not two.drawer.isVisible()
    assert two.frame.layout().contentsMargins().bottom() == 5
    two.b_split.click()
    QTest.qWait(80)
    assert two.drawer.isVisible() and two.second.drawer.isVisible()


def test_kattintas_es_szerkesztes(two, folders, monkeypatch):  # noqa: F811
    drawer = two.drawer
    monkeypatch.setattr(drawer, "underMouse", lambda: False)
    assert two.pane() is two.second
    QTest.mouseClick(drawer.handle, Qt.MouseButton.LeftButton, pos=QPoint(30, 10))
    assert wait(lambda: drawer._h == drawer.full()) and two.pane() is two
    drawer.close_timer.start()
    assert wait(lambda: not drawer.is_open())
    two.window().activateWindow()
    two._focus_path()                                                           # Ctrl+L
    assert wait(lambda: drawer._h == drawer.full() and two.path.isVisible())
    assert wait(two.path.hasFocus)
    shot(two, "99_utvonal_szerkesztes")
    drawer._slide(False)
    QTest.qWait(400)
    assert drawer._h == drawer.full()                                           # gépelés közben nem csukódik be
    two.path.setText(os.path.join(folders.left, "Projekt"))
    QTest.keyClick(two.path, Qt.Key.Key_Return)
    assert two.current() == os.path.join(folders.left, "Projekt")
    assert wait(lambda: not drawer.is_open()) and drawer.handle.text() == "Projekt"


def test_meghajtovalaszto_es_kereses(two, monkeypatch):  # noqa: F811
    two.activate()
    two.drive_picker.toggle()
    assert wait(two.drive_picker.isVisible)
    QTest.qWait(60)
    assert not two.drive_picker.geometry().intersects(spot(two, two.drawer))
    slide(two.drawer, True, monkeypatch)
    assert not two.drive_picker.geometry().intersects(spot(two, two.drawer))
    slide(two.drawer, False, monkeypatch)
    two.drive_picker.dismiss()
    two.resize(860, 620)                                                        # kisebb ablakban is a helyén marad
    QTest.qWait(80)
    assert spot(two, two.frame).contains(spot(two, two.drawer))
    assert two.drawer.width() == two.frame.width() - 10


def test_mappafa_is_feljon(two, folders, monkeypatch, shared_ctrl):  # noqa: F811
    first, second = two.drawer, two.second.drawer
    slide(first, True, monkeypatch)
    assert first.tree.isVisible() and first.tree.height() > 60
    assert abs(first._h - two.frame.height() / 4) <= 1                          # a panel negyede
    assert spot(two, first.folders).bottom() < spot(two, two.crumb).top()       # fölötte a mappák, alatta az út
    model = two.ftree.dmodel
    assert model.filePath(first.tree.rootIndex()) == folders.left
    assert wait(lambda: model.index(os.path.join(folders.left, "Projekt")).isValid())
    index = model.index(os.path.join(folders.left, "Projekt"))
    first.tree.clicked.emit(index)
    assert two.current() == os.path.join(folders.left, "Projekt") and two.second.current() == folders.right
    assert model.filePath(first.tree.currentIndex()) == two.current() and two.pane() is two
    slide(first, False, monkeypatch)
    # rögzítve nyitva marad, és a fájlok fölötte érnek véget
    slide(second, True, monkeypatch)
    second.pin.click()
    QTest.qWait(80)
    second._slide(False)
    QTest.qWait(300)
    assert second._h == second.full() and not first.pinned
    assert spot(two, two.second.views).bottom() < spot(two, second).top()
    assert two.second.views.mask().isEmpty() and not spot(two, second).intersects(two.bin.geometry())
    shot(two, "99_fiok_rogzitve")
    two.resize(two.width(), two.height() + 60)
    QTest.qWait(80)
    assert second._h == second.full() and spot(two, two.second.views).bottom() < spot(two, second).top()
    two.b_split.click()
    QTest.qWait(80)
    two.b_split.click()
    QTest.qWait(80)
    assert second.pinned and second.is_open() and second.pin.isChecked()        # megjegyzi
    monkeypatch.setattr(second, "underMouse", lambda: False)
    second.pin.click()
    assert wait(lambda: not second.is_open())
    assert spot(two, second).top() > spot(two, two.second.views).bottom()
    # kikapcsolt mappafánál csak az elérési út jön fel
    shared_ctrl.settings.setValue("opt/files_tree", False)
    two.apply_tree_opt()
    slide(first, True, monkeypatch)
    assert not first.folders.isVisible() and two.crumb.isVisible() and first.full() < 90
    slide(first, False, monkeypatch)
    for key in ("files_drawer_pinned", "files_drawer_pinned_first"):
        shared_ctrl.settings.remove("opt/" + key)


def test_huzassal_allithato(two, monkeypatch, shared_ctrl):  # noqa: F811
    first, second = two.drawer, two.second.drawer
    left = Qt.MouseButton.LeftButton
    try:
        slide(first, True, monkeypatch)
        high, bottom, at = first._h, spot(two, first).bottom(), QPoint(80, 4)
        QTest.mousePress(first.grip, left, pos=at)
        for step in (30, 60, 100):
            QTest.mouseMove(first.grip, at + QPoint(0, high + step - first._h))
            QTest.mouseMove(first.grip, at - QPoint(0, high + step - first._h))
        monkeypatch.setattr(first, "underMouse", lambda: False)
        first._slide(False)                                                     # húzás közben nem csukódik be
        QTest.qWait(250)
        assert first._h > high + 60 and spot(two, first).bottom() == bottom and first._h == first.full()
        QTest.mouseRelease(first.grip, left, pos=at)
        tall = first._h
        assert first.behind is not None and wait(lambda: not first.is_open())
        assert abs(shared_ctrl.settings.value("files/drawer_part", type=float) - tall / two.frame.height()) < .01
        slide(second, True, monkeypatch)                                        # a másik panelé is akkora
        assert abs(second._h - tall) <= 1
        first.resize_to(5000)
        assert first._h <= two.frame.height() * first.MOST + 1
        first.resize_to(1)
        assert first.tree_high() == first.LEAST
        QTest.mouseDClick(first.grip, left, pos=at)
        assert abs(first._h - two.frame.height() / 4) <= 1
        second.pin.click()                                                      # rögzítve a fájlok a húzással együtt mozdulnak
        second.resize_to(second._h + 80)
        QTest.qWait(60)
        assert spot(two, two.second.views).bottom() < spot(two, second).top()
        second.pin.click()
    finally:
        for key in ("files/drawer_part", "opt/files_drawer_pinned", "opt/files_drawer_pinned_first"):
            shared_ctrl.settings.remove(key)


def test_kis_ablak_nem_no_meg(two, monkeypatch, shared_ctrl):  # noqa: F811
    drawer = two.drawer
    two.resize(700, 460)
    QTest.qWait(80)
    try:
        slide(drawer, True, monkeypatch)
        drawer.pin.click()
        for part in (.4, .6, .9):
            drawer.resize_to(two.frame.height() * part)
            QTest.qWait(80)
            assert (two.width(), two.height()) == (700, 460)
            assert spot(two, two.views).bottom() < spot(two, drawer).top()
        drawer.pin.click()
    finally:
        for key in ("files/drawer_part", "opt/files_drawer_pinned_first"):
            shared_ctrl.settings.remove(key)
