from types import SimpleNamespace

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QVBoxLayout, QWidget
from PyQt6.QtWebEngineCore import QWebEnginePage

from kapocs.kezdolap_web import WebCard


class Page(QObject):
    findTextFinished = pyqtSignal(object)

    def findText(self, text, flags=QWebEnginePage.FindFlag(0)):
        self.last = text, flags
        self.findTextFinished.emit(SimpleNamespace(activeMatch=lambda: 1, numberOfMatches=lambda: 2))


class Card(QWidget):
    _setup_find = WebCard._setup_find
    _open_find = WebCard._open_find
    _find = WebCard._find
    _find_result = WebCard._find_result
    _close_find = WebCard._close_find
    _find_tab_changed = WebCard._find_tab_changed
    currentChanged = pyqtSignal(int)


def test_web_find(app):
    card = Card()
    card.lay = QVBoxLayout(card)
    card.tabs = card
    card.view = QWidget(card)
    card.lay.addWidget(card.view)
    page = Page(card)
    card.view.page = lambda: page
    page.findTextFinished.connect(card._find_result)
    card._setup_find()
    card.show()
    card.activateWindow()
    card.view.setFocus()
    QTest.qWait(50)
    QTest.keyClick(card.view, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    assert card.find_edit.hasFocus()
    QTest.keyClicks(card.find_edit, "alma")
    assert card.find_count.text() == "1/2"
    QTest.keyClick(card.find_edit, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert page.last == ("alma", QWebEnginePage.FindFlag.FindBackward)
    QTest.keyClick(card.find_edit, Qt.Key.Key_Return)
    assert page.last == ("alma", QWebEnginePage.FindFlag(0))
    QTest.keyClick(card.find_edit, Qt.Key.Key_Escape)
    assert card.find_bar.isHidden() and page.last[0] == ""
    card._open_find()
    card.find_edit.setText("alma")
    card.view.page = lambda: Page(card)
    card.currentChanged.emit(1)
    assert card.find_bar.isHidden() and page.last[0] == ""
    card.close()
