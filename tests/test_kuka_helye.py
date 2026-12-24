"""A fájlkezelő Kukájának áthelyezése és elrejtése."""
import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMenu

from kapocs.meghajtok import Drive
from test_fajlpanelek import folders, page, shot, wait  # noqa: F401


@pytest.fixture
def glass_bin(page, monkeypatch):  # noqa: F811
    opened = []
    monkeypatch.setattr(page.tools, "show_bin", lambda: opened.append(1))
    page.bin.opened = opened
    page.bin.reset_place()
    yield page.bin
    page.bin.reset_place()
    page.ctrl.settings.remove("opt/trash_preview")
    page.tools.apply()


def drag(widget, delta):
    start = QPoint(40, 30)
    origin = widget.mapToGlobal(start)
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=start)
    for n in range(1, 6):                                                       # a QTest egérmozgása nem viszi a gombot
        at = origin + delta * n / 5
        QApplication.sendEvent(widget, QMouseEvent(
            QEvent.Type.MouseMove, QPointF(widget.mapFromGlobal(at)), QPointF(at), Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, pos=start)


def test_athelyezes(page, glass_bin):  # noqa: F811
    home = glass_bin.pos()
    QTest.mouseClick(glass_bin, Qt.MouseButton.LeftButton)
    assert glass_bin.opened == [1] and glass_bin.pos() == home                  # a kattintás továbbra is megnyitja
    drag(glass_bin, QPoint(260, -300))
    assert glass_bin.pos() == home + QPoint(260, -300) and glass_bin.opened == [1]
    page.place_overlays()
    assert (glass_bin.pos() - home - QPoint(260, -300)).manhattanLength() <= 2  # újraelrendezés után is ott marad
    shot(page, "98_kuka_athelyezve")
    assert page._margins[1] == 0                                                # a lista alján már nem kell neki hely
    size = page.size()
    page.resize(size.width() - 250, size.height() - 200)
    QTest.qWait(40)
    assert page.panes_rect().contains(glass_bin.geometry())                     # kisebb ablaknál sem lóg ki
    page.resize(size)
    QTest.qWait(40)
    drag(glass_bin, QPoint(5000, 5000))
    assert page.panes_rect().contains(glass_bin.geometry())                     # a területről nem húzható ki
    glass_bin.reset_place()
    assert glass_bin.pos() == home and glass_bin.moved_to() is None


def test_ket_panelnel_es_hibas_adattal(page, folders, glass_bin):  # noqa: F811
    for bad in ("", "x;y", "nan;0.5", "1"):
        page.ctrl.settings.setValue(glass_bin.PLACE_KEY, bad)
        assert glass_bin.moved_to() is None
    page.ctrl.settings.setValue(glass_bin.PLACE_KEY, "7;-3")
    assert glass_bin.moved_to() == (1.0, 0.0)
    page.b_split.click()
    page.second.open_drive(Drive("jobb", folders.right, "Adat"))
    QTest.qWait(60)
    page.ctrl.settings.setValue(glass_bin.PLACE_KEY, "0.05;1")
    page.place_overlays()
    assert glass_bin.geometry().right() < page.second.x() + page.split.x() + 40
    assert page.second._moved_bin_room() == 0 < page._moved_bin_room()          # csak az a panel ad helyet, amelyiknél áll


def test_elrejtes_es_beallitas(page, glass_bin):  # noqa: F811
    menu = QMenu()
    glass_bin.fill_menu(menu)
    names = {a.text(): a for a in menu.actions() if a.text()}
    assert list(names) == ["Kuka megnyitása", "Vissza az alaphelyére", "Kuka elrejtése"]
    assert not names["Vissza az alaphelyére"].isEnabled()
    names["Kuka elrejtése"].trigger()
    assert glass_bin.isHidden() and not page.ctrl.opt("trash_preview", True) and "Meghajtók" in page.status.text()
    window = page.ctrl.window
    page.ctrl.show_settings("drives")
    form = window.settings_form
    assert form is not None and not form.files_bin.isChecked() and "trash_preview" not in form.comfort
    page.ctrl.settings.setValue("opt/trash_preview", True)
    page.tools.apply()
    assert not glass_bin.isHidden()
    glass_bin.hide_for_good()
    assert not form.files_bin.isChecked()
    form.files_bin.setChecked(True)
    form.accept()                                                               # Mentés: visszajön
    assert page.ctrl.opt("trash_preview", False) and not window.files_page.bin.isHidden()
    window.select(window.home_index)
