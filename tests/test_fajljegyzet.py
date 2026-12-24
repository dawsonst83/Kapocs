"""Szöveges fájl a kis előnézetben: kijelölés, másolás, törlés, és biztonságos mentés."""
import os
import stat

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QTextCursor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from kapocs import fajljegyzet, fajlpanelek
from kapocs.fajljegyzet import Changed, read_text, write_text
from test_fajlpanelek import choose, folders, page, shot, wait  # noqa: F401


@pytest.mark.parametrize("raw", (
    "egy\nkettő árvíztűrő\n".encode(), "egy\r\nkettő\r\n".encode(), b"\xef\xbb\xbfbom\n", "nem\u00a0törhető\tés 🎄".encode(),
    b"nincs a vegen sorveg", b"\n\n\n", b""))
def test_a_fajl_bajtra_ugyanaz_marad(tmp_path, shared_ctrl, raw):
    """Megnyitás és mentés módosítás nélkül egyetlen bájtot sem változtathat."""
    path = tmp_path / "a.txt"
    path.write_bytes(raw)
    path.chmod(0o640)
    pad = fajljegyzet.TextPad(None)
    pad.open(read_text(str(path)))
    assert not pad.file.note and not pad.dirty()
    write_text(pad.file, pad.text())
    assert path.read_bytes() == raw and stat.S_IMODE(path.stat().st_mode) == 0o640
    assert os.listdir(tmp_path) == ["a.txt"]                                    # ideiglenes fájl nem marad
    pad.deleteLater()


def test_ami_nem_szerkesztheto(tmp_path, monkeypatch):
    path = tmp_path / "a.txt"

    def note(raw):
        path.write_bytes(raw)
        file = read_text(str(path))
        return file and file.note
    assert "Vegyes" in note(b"a\r\nb\nc") and "Vegyes" in note("a\u2028b".encode())
    assert "eleje" in note(b"sor\n" * 200_000) and len(read_text(str(path)).text) <= fajljegyzet.HEAD_BYTES
    assert "eleje" in note(b"x" * 30_000)
    assert note(b"\0\1") is None and note("latin ő".encode("latin2")) is None
    path.write_bytes(b"x")
    monkeypatch.setattr(fajljegyzet.os, "access", lambda *_a: False)
    assert read_text(str(path)).note == "Csak olvasható fájl"


def test_mentes_kozben_semmi_nem_vesz_el(tmp_path, monkeypatch):
    path, link, twin = tmp_path / "a.txt", tmp_path / "link.txt", tmp_path / "iker.txt"
    path.write_text("régi")
    link.symlink_to(path)
    file = write_text(read_text(str(link)), "új")
    assert link.is_symlink() and path.read_text() == "új"                       # a link link marad
    path.write_text("más program írta")
    with pytest.raises(Changed):
        write_text(file, "enyém")
    assert path.read_text() == "más program írta"
    file = write_text(file, "enyém", force=True)
    os.link(path, twin)
    file = write_text(read_text(str(path)), "rövid")
    assert twin.read_text() == "rövid" and path.stat().st_nlink == 2            # a másik neve is ugyanaz a fájl marad

    os.unlink(twin)
    file = read_text(str(path))
    monkeypatch.setattr(fajljegyzet.os, "replace", lambda *_a: (_ for _ in ()).throw(OSError(28, "Megtelt a lemez")))
    with pytest.raises(OSError):
        write_text(file, "sose kerül be")
    assert path.read_text() == "rövid" and sorted(os.listdir(tmp_path)) == ["a.txt", "link.txt"]
    os.unlink(path)
    with pytest.raises(FileNotFoundError):
        write_text(file, "x")
    assert not path.exists()                                                    # a törölt fájlt nem hozza vissza


@pytest.fixture
def pad(page, folders):  # noqa: F811
    choose(page, "jegyzet.txt")
    page.b_preview.click()
    assert wait(lambda: page.preview.isVisible() and page.preview.pad.isVisible())
    page.window().activateWindow()
    page.preview.pad.path = os.path.join(folders.left, "jegyzet.txt")
    yield page.preview.pad
    page.preview.pad.shut()


def read(path):
    with open(path, encoding="utf-8") as stream:
        return stream.read()


def test_kijeloles_masolas_torles(page, pad):  # noqa: F811
    old = read(pad.path)
    assert pad.text() == old and not pad.keep.isVisible() and not page.preview.toolTip()
    pad.edit.setFocus()
    assert wait(pad.edit.hasFocus)
    pad.edit.moveCursor(QTextCursor.MoveOperation.Start)
    QTest.keyClick(pad.edit, Qt.Key.Key_End, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(pad.edit, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QApplication.clipboard().text() == "Első sor"
    QTest.keyClick(pad.edit, Qt.Key.Key_Delete)
    assert pad.text() == old.removeprefix("Első sor") and pad.keep.isVisible() and pad.drop.isVisible()
    assert os.path.exists(pad.path) and read(pad.path) == old                   # a Del a szöveget törli, nem a fájlt
    shot(page, "A1_szoveg_szerkesztes")
    field = pad.edit.viewport().grab().toImage()
    assert field.pixelColor(field.width() - 20, field.height() - 20).lightness() < 90        # sötét üveg, világos betű
    QTest.keyClick(pad.edit, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert pad.text() == old and not pad.dirty() and not pad.keep.isVisible()
    pad.edit.insertPlainText("x")
    pad.drop.click()
    assert pad.text() == old and not pad.dirty() and read(pad.path) == old
    pad.edit.insertPlainText("Új: ")
    pad.edit.setFocus()
    QTest.keyClick(pad.edit, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert read(pad.path) == "Új: " + old and not pad.dirty() and pad.note.text() == "Mentve"
    QTest.keyClick(pad.edit, Qt.Key.Key_Escape)
    assert page.view.hasFocus()


def test_mentetlen_szoveg_kint_marad(page, pad, monkeypatch):  # noqa: F811
    asked, answer = [], [False]
    monkeypatch.setattr("kapocs.elemek.confirm", lambda _p, text, **_k: asked.append(text) or answer[0])
    pad.edit.insertPlainText("Fontos ")
    choose(page, "táj.png")
    QTest.qWait(300)
    assert pad.isVisible() and pad.text().startswith("Fontos ") and page.preview.unsaved() == "jegyzet.txt"
    page.b_preview.click()                                                      # kikapcsolás előtt kérdez
    assert "jegyzet.txt" in asked[-1] and page.b_preview.isChecked() and pad.dirty()
    pad.save()
    assert read(pad.path).startswith("Fontos ")
    assert wait(lambda: page.preview_info.text().startswith("táj.png")) and not pad.isVisible()
    choose(page, "jegyzet.txt")
    assert wait(pad.isVisible)
    pad.edit.insertPlainText("eldobom")
    answer[0] = True
    page.b_preview.click()
    assert not page.b_preview.isChecked() and not page.preview.isVisible() and "eldobom" not in read(pad.path)


def test_kozben_megvaltozott_vagy_eltunt(page, pad, monkeypatch):  # noqa: F811
    asked, answer = [], [False]
    monkeypatch.setattr(fajljegyzet, "confirm", lambda _p, text: asked.append(text) or answer[0])
    pad.edit.insertPlainText("Enyém ")
    with open(pad.path, "w") as stream:
        stream.write("idegen szöveg")
    assert not pad.save() and asked and read(pad.path) == "idegen szöveg" and pad.dirty()
    answer[0] = True
    assert pad.save() and read(pad.path).startswith("Enyém ")
    pad.edit.insertPlainText("még ")
    os.unlink(pad.path)
    assert not pad.save() and pad.dirty() and "nincs a helyén" in pad.note.text()
    assert not os.path.exists(pad.path)


def test_kilepes_elott_kerdez(shared_ctrl, monkeypatch):
    preview, asked = shared_ctrl.window.files_page.preview, []
    monkeypatch.setattr(fajlpanelek.PreviewPanel, "unsaved", lambda _s: "jegyzet.txt")
    monkeypatch.setattr("kapocs.elemek.confirm", lambda _p, text, **_k: asked.append(text) and False)
    monkeypatch.setattr(shared_ctrl, "quitting", False)                         # egy korábbi teszt így hagyhatta
    monkeypatch.setattr(shared_ctrl, "_finish_quit", lambda: asked.append("kilép"))
    assert shared_ctrl._busy() and not preview.may_leave()
    asked.clear()
    shared_ctrl.quit()
    assert len(asked) == 1 and "jegyzet.txt" in asked[0]
