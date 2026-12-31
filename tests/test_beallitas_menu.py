"""Az új navigáció, keresés és mentés visszafordítható ellenőrzése."""
from unittest.mock import patch
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox
from PyQt6.QtTest import QTest
from kapocs.beallitasok import SettingsDialog


def test_search_navigation(shared_ctrl, app):
    form = SettingsDialog(shared_ctrl)
    try:
        form.resize(1120, 700)
        form.show()
        app.processEvents()
        menu = form.menu
        assert menu.list.isVisible()
        assert form.settings_footer.isAncestorOf(menu.search)
        buttons = [menu.list.itemWidget(menu.list.item(i)) for i in range(5)]
        for i in (1, 2, 3, 2):
            b = buttons[i]
            QTest.mouseMove(form.windowHandle(), b.mapTo(form, b.rect().center()))
            QTest.qWait(40)
        QTest.qWait(350)
        assert [b.whole.level if b.whole else None for b in buttons] == [None, .46, 1., .46, None]
        QTest.mouseClick(buttons[2], Qt.MouseButton.LeftButton)
        assert menu.list.currentRow() == 2
        QTest.keyClick(form, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        assert menu.search.hasFocus()
        menu.categories["downloads"].setChecked(False)
        assert not any(key == "downloads" for key, _ in menu.targets)
        menu.search.setText("torrent")
        app.processEvents()
        assert menu.targets[0][0] == "downloads" and menu.targets[0][1].isVisible()
        with patch.object(form, "_save_checked", return_value=False) as save:
            QTest.keyClick(menu.search, Qt.Key.Key_Return)
            save.assert_not_called()
        menu.search.setText("jelszo")
        assert menu.targets[0][0] == "security"
        menu.search.setText("xyzabcxyz")
        assert menu.empty.isVisible()
        form.show_tab("vpn")
        assert not menu.search.text() and form.vpn_box.isVisible()
        form.resize(790, 550)
        app.processEvents()
        assert menu.compact.isVisible() and not menu.list.isVisible()
    finally:
        form.reject()


def test_glass_and_apply(shared_ctrl, app):
    form = SettingsDialog(shared_ctrl, None, "system")
    try:
        form.show()
        form.glass.setChecked(True)
        form.performance.setCurrentIndex(form.performance.findData("normal"))
        assert "qlineargradient" in form.menu.list.styleSheet()
        form.performance.setCurrentIndex(form.performance.findData("eco"))
        assert "qlineargradient" not in form.menu.list.styleSheet()
        with patch.object(form, "save") as save:
            form.apply_changes()
            save.assert_called_once()
            assert form.isVisible()
        form.show_tab("updates")
        form.auto_update.setChecked(False)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            form.menu.defaults()
            assert not form.auto_update.isChecked()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            form.menu.defaults()
            assert form.auto_update.isChecked()
    finally:
        form.reject()
