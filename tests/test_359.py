"""A csengő menüje az ablak üvegbeállítását követi."""
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QSettings, Qt
from PyQt6.QtWidgets import QCheckBox, QListWidget, QPushButton

from kapocs import common
from kapocs.ertesitesek import NoticeButton, NoticeCenter


@pytest.mark.parametrize("dark", [False, True])
def test_notice_glass(app, tmp_path, monkeypatch, dark):
    monkeypatch.setitem(common._LOOK, "dark", dark)
    center = NoticeCenter(QSettings(str(tmp_path / "bell.ini"), QSettings.Format.IniFormat))
    button = NoticeButton(center, "#333333")
    button.side = SimpleNamespace(glass=False)
    plain = button.build_menu()
    assert not plain.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    button.side.glass = True
    empty = button.build_menu()
    assert not empty.findChild(QPushButton).isEnabled()
    center.add("Letöltés kész", "bemutató.zip")
    menu = button.build_menu()
    assert menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    image = menu.grab().toImage()
    assert image.pixelColor(0, 0).alpha() == 0
    assert 0 < image.pixelColor(image.width() - 18, 18).alpha() < 255
    assert menu.findChild(QListWidget).count() == 1
    menu.findChildren(QCheckBox)[0].click()
    assert center.dnd
    menu.findChild(QPushButton).click()
    assert not center.items
    button.deleteLater()
