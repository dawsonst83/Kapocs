"""A grafikus diagnosztika indítása és a személyes adatok nélküli jelentés."""
from PyQt6.QtGui import QIcon
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QDialog, QFileDialog

from kapocs.onellenorzes import CheckDialog, check_logo


def test_logo_es_jelentes(app, tmp_path, monkeypatch):
    parent = QDialog()
    check_logo(parent, QIcon()).click()
    dialog = parent.findChild(CheckDialog)
    for count, mode in ((6, "quick"), (13, "full")):
        if mode == "full":
            dialog.modes[mode].click()
        for _ in range(300):
            if not dialog.running:
                break
            QTest.qWait(50)
        assert not dialog.running
        assert dialog.table.topLevelItemCount() == count
        assert dialog.progress.value() == count
        assert not any(row[1] == "Hiba" for row in dialog.rows), dialog.report()
    file = tmp_path / "report.txt"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(file), ""))
    dialog.save.click()
    report = file.read_text()
    assert "Helyi fájlküldés" in report and str(tmp_path) not in report
    dialog.modes["perf"].click()
    assert dialog.measurement.timer.isActive()
    dialog.button.click()
    assert dialog.measurement is None and not dialog.running
    dialog.modes["quick"].click()
    dialog.button.click()
    assert not dialog.running and dialog.process is None
    dialog.reject()
