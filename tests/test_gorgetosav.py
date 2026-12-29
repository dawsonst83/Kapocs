"""A listák görgetősávja az üveges lapokon nem fekete. (A KDE Breeze stílusa a lista üres alapszínével festette ki.)"""
import subprocess
import sys
from pathlib import Path

import pytest

BREEZE = """
import sys
import PyQt6.QtWebEngineWidgets
from PyQt6.QtWidgets import (QApplication, QListWidget, QStyleFactory, QTableWidget, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)
from kapocs.ablak import glass_qss, keep_bar_ground
app = QApplication(["proba"])
if "Breeze" not in QStyleFactory.keys():
    sys.exit(77)
app.setStyle("Breeze")
for dark in (False, True):
    page = QWidget()
    page.setObjectName("page")
    page.setStyleSheet("QWidget#page { background: #40a0c0; }" + glass_qss(dark))
    views = [QListWidget(), QTreeWidget(), QTableWidget(80, 1)]
    layout = QVBoxLayout(page)
    for view in views:
        layout.addWidget(view)
    views[0].addItems([str(i) for i in range(80)])
    for i in range(80):
        QTreeWidgetItem(views[1], [str(i)])
    page.resize(400, 700)
    page.show()
    for view in views:
        keep_bar_ground(view)
    app.processEvents()
    image = page.grab().toImage()
    for view in views:
        bar = view.verticalScrollBar()
        corner = bar.mapTo(page, bar.rect().bottomLeft())
        print(dark, type(view).__name__, bar.isVisible(), image.pixelColor(corner.x() + 5, corner.y() - 6).name(),
              image.pixelColor(corner.x(), corner.y() - 1).name(), flush=True)
"""


def test_breeze_alatt_nem_fekete():
    result = subprocess.run([sys.executable, "-c", BREEZE], cwd=Path(__file__).parent.parent, capture_output=True,
                            text=True, timeout=60)
    if result.returncode == 77:
        pytest.skip("nincs Breeze stílus")
    rows = [line.split() for line in result.stdout.splitlines()]
    assert len(rows) == 6, result.stderr[-1500:]
    for row in rows:
        assert row[2] == "True" and "#000000" not in row[3:], row


def test_minden_lista_megkapja(shared_ctrl, app, tmp_path):
    """A főablak és a párbeszédablakok listáira is érvényes, és az üveg kikapcsolásakor eltűnik."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QAbstractItemView, QDialog, QHeaderView, QListWidget, QTreeWidget, QVBoxLayout
    from kapocs.ablak import BAR_GROUND
    window = shared_ctrl.window

    def lists(root):
        return [v for v in root.findChildren(QAbstractItemView) if v.isVisible() and v.window() is root.window()
                and not isinstance(v, QHeaderView)]

    def uncovered(root):
        return [v for v in lists(root) if not v.styleSheet()
                and v.viewport().palette().brush(v.viewport().backgroundRole()).style() == Qt.BrushStyle.NoBrush]

    window.show()
    window.open_folder(str(tmp_path))
    QTest.qWait(50)
    files = window.files_page
    assert lists(files) and uncovered(files) == []
    assert any(v.styleSheet() == BAR_GROUND for v in lists(files))
    shared_ctrl.show_settings("general")
    form, seen = window.settings_form, 0
    try:
        for tab in form.TABS:
            form.show_tab(tab)
            QTest.qWait(20)
            seen += len(lists(form))
            assert uncovered(form) == [], tab
        assert seen >= 5
    finally:
        form.reject()
    dialog = QDialog(window)
    layout = QVBoxLayout(dialog)
    own = QTreeWidget()
    own.setStyleSheet("QTreeWidget { background: transparent; }")
    for view in (QListWidget(), own):
        layout.addWidget(view)
    dialog.open()
    app.processEvents()
    assert uncovered(dialog) == [] and own.styleSheet() == "QTreeWidget { background: transparent; }"
    dialog.reject()
    dialog.deleteLater()
    window.stack.setCurrentIndex(window.files_index)
    before = window.settings.value("opt/glass")
    try:
        window.settings.setValue("opt/glass", False)
        window.apply_glass()
        assert [v for v in lists(files) if v.styleSheet() == BAR_GROUND] == []
        window.settings.setValue("opt/glass", True)
        window.apply_glass()
        assert uncovered(files) == [] and any(v.styleSheet() == BAR_GROUND for v in lists(files))
    finally:
        window.settings.remove("opt/glass") if before is None else window.settings.setValue("opt/glass", before)
        window.apply_glass()
