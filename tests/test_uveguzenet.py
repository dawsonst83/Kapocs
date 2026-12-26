"""Az üzenet- és beviteli ablakok a Kapocs üvegkeretével jelennek meg, a válaszuk a régi marad."""
import os

import pytest
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QInputDialog, QLabel, QLineEdit, QMessageBox,
                             QPlainTextEdit, QSpinBox, QWidget)

from kapocs import uveguzenet

Std = QMessageBox.StandardButton


@pytest.fixture
def parent(shared_ctrl, monkeypatch):
    for cls, names in ((QMessageBox, ("exec", "open", "show", "information", "warning", "critical", "question")),
                       (QInputDialog, ("exec", "open", "show", "getText", "getItem", "getInt", "getMultiLineText"))):
        for name in names:                                   # a próba végén minden visszaáll
            monkeypatch.setattr(cls, name, getattr(cls, name))
    monkeypatch.setattr(QMessageBox, "kapocs_glass", False, raising=False)
    uveguzenet.install()
    widget = QWidget()
    widget.resize(700, 400)
    widget.show()
    yield widget
    widget.deleteLater()


def during(act, name=""):
    """Az ablak megjelenése után lefuttatja a teendőt; a hibát a próbába hozza vissza."""
    seen = []

    def go():
        box = QApplication.activeModalWidget()
        try:
            QTest.qWait(60)
            if name and os.environ.get("KAPOCS_KEPEK"):
                box.grab().save(os.path.join(os.environ["KAPOCS_KEPEK"], name + ".png"))
            act(box)
            seen.append(None)
        except BaseException as error:                       # noqa: BLE001 – az ablaknak mindenképp be kell záródnia
            seen.append(error)
            box.reject()
    QTimer.singleShot(0, go)
    return seen


def check(seen):
    assert seen, "az ablak nem jelent meg"
    if seen[0] is not None:
        raise seen[0]


def is_glass(box):
    assert box.property("kapocsUveg") and box.windowFlags() & Qt.WindowType.FramelessWindowHint
    image = box.grab().toImage()
    assert image.pixelColor(1, 1).alpha() == 0                                  # a kereten kívül átlátszó
    assert image.pixelColor(image.width() // 2, image.height() - 20).alpha() > 0


def test_figyelmeztetes(parent):
    def act(box):
        is_glass(box)
        label = box.findChild(QLabel, "qt_msgbox_label")
        image = label.grab().toImage()
        assert max(image.pixelColor(x, y).lightness() for x in range(image.width())
                   for y in range(image.height())) > 200
        assert box.findChild(QLabel, "qt_msgboxex_icon_label").width() >= 58
        button = box.button(Std.Ok)
        image = button.grab().toImage()                      # a gomb felirata is világos
        assert max(image.pixelColor(x, y).lightness() for x in range(20, image.width() - 20)
                   for y in range(8, image.height() - 8)) > 200
        QTest.keyClick(box, Qt.Key.Key_Return)
    seen = during(act, "figyelmeztetes")
    answer = QMessageBox.warning(parent, "Kapocs", "Nem sikerült elérni a telefon fájljait.\n\n"
                                 "Permissions missing: filesystem access")
    check(seen)
    assert answer == Std.Ok


def test_tajekoztatas_cimmel(parent):
    def act(box):
        is_glass(box)
        assert uveguzenet.title_of(box) == "Egy hosszabb cím az ablak tetején"
        box.button(Std.Ok).click()
    seen = during(act, "tajekoztatas")
    assert QMessageBox.information(parent, "Egy hosszabb cím az ablak tetején", "Kész.") == Std.Ok
    check(seen)


def test_hosszu_nev_nem_vagodik_le(parent):
    name = "/mnt/Samsung/" + "nagyon_hosszu_fajlnev_szokozok_nelkul_" * 5 + ".mkv"

    def act(box):
        label = box.findChild(QLabel, "qt_msgbox_label")
        assert label.text().replace("\u200b", "") == "Nem található:\n" + name
        assert label.width() >= label.minimumSizeHint().width() and box.width() < 640
        assert label.height() >= label.heightForWidth(label.width()) > 4 * label.fontMetrics().height()
        box.accept()
    seen = during(act, "hosszu")
    QMessageBox.warning(parent, "Kapocs", "Nem található:\n" + name)
    check(seen)


def test_kerdes_valaszai(parent):
    for key, default, expected in ((Qt.Key.Key_Escape, Std.Yes, Std.No), (Qt.Key.Key_Return, Std.No, Std.No),
                                   (Qt.Key.Key_Return, Std.Yes, Std.Yes)):
        def act(box, key=key, default=default):
            is_glass(box)
            assert box.button(default).isDefault()
            assert [box.button(b).text() for b in (Std.Yes, Std.No)] == ["Igen", "Nem"]
            QTest.keyClick(box, key)
        seen = during(act, "kerdes")
        assert QMessageBox.question(parent, "Kapocs", "Törlöd a kiválasztott mentést?",
                                    Std.Yes | Std.No, default) == expected
        check(seen)


def test_sajat_uzenetablak(parent):
    box = QMessageBox(QMessageBox.Icon.Question, "Kapocs", "A cél már létezik.", parent=parent)
    box.setInformativeText("Mi legyen vele?")
    every = QCheckBox("A többinél is ugyanígy")              # a hívó tartja életben, mint a programban
    box.setCheckBox(every)
    keep = box.addButton("Mindkettő maradjon", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole)

    def act(shown):
        is_glass(shown)
        keep.click()
    seen = during(act, "sajat")
    box.exec()
    check(seen)
    assert box.clickedButton() is keep
    box.deleteLater()


def test_beviteli_ablakok(parent):
    def text(box):
        is_glass(box)
        edit = box.findChild(QLineEdit)
        assert edit.echoMode() == QLineEdit.EchoMode.Password
        edit.setText("titok")
        box.accept()
    seen = during(text, "jelszo")
    assert QInputDialog.getText(parent, "Jelszavas archívum", "Jelszó:", QLineEdit.EchoMode.Password) == ("titok", True)
    check(seen)

    def item(box):
        is_glass(box)
        combo = box.findChild(QComboBox)
        assert combo.currentText() == "b" and not combo.isEditable()
        combo.setCurrentIndex(2)
        box.accept()
    seen = during(item, "lista")
    assert QInputDialog.getItem(parent, "Kapocs", "Melyik eszközre?", ["a", "b", "c"], 1, False) == ("c", True)
    check(seen)

    def number(box):
        is_glass(box)
        spin = box.findChild(QSpinBox)
        assert (spin.minimum(), spin.maximum(), spin.singleStep(), spin.value()) == (10, 90, 5, 40)
        spin.setValue(55)
        box.accept()
    seen = during(number, "szam")
    assert QInputDialog.getInt(parent, "Arány", "Szélesség (%):", 40, 10, 90, 5) == (55, True)
    check(seen)

    def lines(box):
        is_glass(box)
        box.findChild(QPlainTextEdit).setPlainText("első\nmásodik")
        box.accept()
    seen = during(lines, "tobbsoros")
    assert QInputDialog.getMultiLineText(parent, "Szöveg", "Az üzenet:") == ("első\nmásodik", True)
    check(seen)


def test_megse_a_beviteli_ablakon(parent):
    for ask, expected in ((lambda: QInputDialog.getText(parent, "a", "b", text="x"), ("", False)),
                          (lambda: QInputDialog.getItem(parent, "a", "b", ["1", "2"], 1, False), ("2", False)),
                          (lambda: QInputDialog.getInt(parent, "a", "b", 7, 1, 9), (7, False))):
        seen = during(lambda box: QTest.keyClick(box, Qt.Key.Key_Escape))
        assert ask() == expected
        check(seen)
