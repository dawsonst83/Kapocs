"""A program saját párbeszédablakai is üvegkeretesek: cím, bezárás, méretezés, olvasható feliratok."""
import os
from datetime import date

import pytest
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QColor, QMouseEvent, QPalette
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (QApplication, QColorDialog, QDialog, QFileDialog, QHBoxLayout, QLabel, QToolButton,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from kapocs import uveguzenet


def _files(folder):
    for name in ("nyaralás.txt", "számla.pdf", "zene.mp3"):
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write("próba " * 50)
    return [os.path.join(folder, name) for name in sorted(os.listdir(folder))]


def _check(ctrl, folder):
    from kapocs.onellenorzes import CheckDialog
    return CheckDialog(ctrl.window)


def _properties(ctrl, folder):
    from kapocs.tulajdonsagok import PropertiesDialog
    return PropertiesDialog(_files(folder)[:1], ctrl.window)


def _rename(ctrl, folder):
    from kapocs.atnevezes import BulkRenameDialog
    return BulkRenameDialog(_files(folder), ctrl.window)


def _password(ctrl, folder):
    from kapocs.zar import PasswordDialog
    dialog = PasswordDialog(ctrl, "change", ctrl.window)
    dialog.err.setText("A jelenlegi jelszó hibás.")
    return dialog


def _transfer(ctrl, folder):
    from kapocs.utkozes import TransferDialog
    return TransferDialog(ctrl.window, "Átmásolod", _files(folder)[0], "/mnt/Samsung")


def _reminder(ctrl, folder):
    from kapocs.kezdolap_naptar import ReminderDialog
    return ReminderDialog(date(2026, 12, 26), ctrl.window, google=True, error="Nem sikerült menteni.")


def _usage(ctrl, folder):
    from kapocs.helyfoglalas import UsageDialog
    _files(folder)
    return UsageDialog(folder, ctrl, ctrl.window)


def _server(ctrl, folder):
    from kapocs.ftp_oldal import ServerDialog
    return ServerDialog(ctrl.window)


def _calendar(ctrl, folder):
    from kapocs.naptar_iras import CalendarLinkDialog
    return CalendarLinkDialog(ctrl.window)


def _send(ctrl, folder):
    from kapocs.kuldes_valaszto import SendDialog
    dialog = SendDialog(None, None, "Melyik fájlt küldöd?", "files")
    _files(folder)
    dialog.setDirectory(folder)
    return dialog


def _pair(ctrl, folder):
    from kapocs.telefon_kepernyo import PairDialog
    return PairDialog(ctrl.window)


def _torrent(ctrl, folder):
    from kapocs.letoltes import TorrentFilesDialog
    return TorrentFilesDialog(ctrl.window, "Film", [(0, "film.mkv", 5 << 30), (1, "felirat.srt", 90000)], folder)


def _programs(ctrl, folder):
    from kapocs.kezdolap_programok import ProcFeed, ProgramsDialog
    feed = ProcFeed(gpu=False, parent=ctrl.window)
    feed.request = lambda: None
    return ProgramsDialog(ctrl.window, feed, show_gpu=False)


def _look(ctrl, folder):
    from kapocs.fajleszkozok import quicklook_dialog
    return quicklook_dialog(ctrl.window, _files(folder)[0])


def _color(ctrl, folder):
    dialog = QColorDialog(QColor("#22aa88"), ctrl.window)
    dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog)
    dialog.setWindowTitle("Betűszín")
    return dialog


MAKERS = [_check, _properties, _rename, _password, _transfer, _reminder, _usage, _server, _calendar, _send, _pair,
          _torrent, _programs, _look, _color]


@pytest.mark.parametrize("make", MAKERS, ids=lambda make: make.__name__.strip("_"))
def test_sajat_ablak_uveges(shared_ctrl, tmp, make):
    dialog = make(shared_ctrl, tmp)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
    dialog.show()
    QTest.qWait(150)
    try:
        if os.environ.get("KAPOCS_KEPEK"):
            dialog.grab().save(os.path.join(os.environ["KAPOCS_KEPEK"], make.__name__.strip("_") + ".png"))
        assert dialog.property("kapocsUveg") and dialog.windowFlags() & Qt.WindowType.FramelessWindowHint
        image = dialog.grab().toImage()
        assert image.pixelColor(1, 1).alpha() == 0
        close = dialog.findChild(QToolButton, "glassClose")
        assert close.isVisible() and dialog.rect().contains(close.geometry())
        for child in dialog.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if child is not close and child.isVisible() and not child.isWindow():       # a címre és a ✕-re semmi nem lóg
                assert not child.geometry().intersects(close.geometry()), child
        assert dialog.palette().color(QPalette.ColorRole.WindowText).lightness() > 200
        for label in dialog.findChildren(QLabel):            # egyetlen szöveg sincs levágva
            if label.isVisible() and label.wordWrap():
                assert label.height() >= label.heightForWidth(label.width()), label.text()
        if make is _check:                                   # futás közben az első bezárás csak leállítja a vizsgálatot
            dialog.stop("Leállítva")
        QTest.mouseClick(close, Qt.MouseButton.LeftButton)
        assert not dialog.isVisible() and dialog.result() == 0
    finally:
        dialog.close()
        dialog.deleteLater()


def test_meret_es_szelek(shared_ctrl):
    """A megadott méret a tartalomé marad; a szélénél méretezhető, középen húzható."""
    dialog = QDialog(shared_ctrl.window)
    dialog.setWindowTitle("Könyvjelzők – Kapocs")
    lay = QVBoxLayout(dialog)
    lay.setContentsMargins(9, 9, 9, 9)
    tree = QTreeWidget()
    tree.addTopLevelItem(QTreeWidgetItem(["egy"]))
    lay.addWidget(tree)
    row = QHBoxLayout()
    row.addWidget(QLabel("szöveg"))
    lay.addLayout(row)
    dialog.resize(500, 300)
    dialog.show()
    QTest.qWait(50)
    assert uveguzenet.title_of(dialog) == "Könyvjelzők"
    assert abs(tree.width() - 482) <= 2 and dialog.width() > 500
    edge, middle = Qt.Edge, dialog.rect().center()
    assert uveguzenet.edges_at(dialog, QPointF(3, 3)) == edge.LeftEdge | edge.TopEdge
    assert uveguzenet.edges_at(dialog, QPointF(dialog.width() - 5, middle.y())) == edge.RightEdge
    assert uveguzenet.edges_at(dialog, QPointF(middle)) == edge(0)
    spot, none = QPointF(dialog.width() - 6, middle.y()), Qt.MouseButton.NoButton
    QApplication.sendEvent(dialog, QMouseEvent(QEvent.Type.MouseMove, spot, spot, none, none,
                                               Qt.KeyboardModifier.NoModifier))
    assert dialog.cursor().shape() == Qt.CursorShape.SizeHorCursor and tree.cursor().shape() == Qt.CursorShape.ArrowCursor
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.isVisible()
    dialog.deleteLater()


def test_ami_kimarad(shared_ctrl):
    """A rendszer saját fájlválasztója és az oldalba épített Beállítások érintetlen."""
    native = QFileDialog(shared_ctrl.window)
    assert uveguzenet.dress(native) is native and not native.property("kapocsUveg")
    native.deleteLater()
    holder = QWidget()
    inside = QDialog(holder)
    inside.setWindowFlags(Qt.WindowType.Widget)
    uveguzenet.dress(inside)
    assert not inside.property("kapocsUveg")
    holder.deleteLater()


def test_lenyilo_lista_olvashato(shared_ctrl, tmp):
    """A lenyíló lista külön ablak: a világos betű alatt sötét, tömör háttér kell."""
    dialog = _reminder(shared_ctrl, tmp)
    dialog.show()
    try:
        dialog.target.showPopup()
        QTest.qWait(80)
        view = dialog.target.view()
        cell = view.visualRect(view.model().index(1, 0))
        image = view.viewport().grab(cell).toImage()
        tones = sorted(image.pixelColor(x, y).lightness() for x in range(image.width()) for y in range(image.height()))
        assert tones[len(tones) // 2] < 90 and tones[-1] > 190
        dialog.target.hidePopup()
    finally:
        dialog.close()
        dialog.deleteLater()
