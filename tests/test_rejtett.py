"""Mappa elrejtése átnevezés nélkül: a szülőmappa .hidden listája (rejtett.py)."""
import os

import pytest
from PyQt6.QtTest import QTest

from kapocs import rejtett
from test_fajlpanelek import folders, page, wait  # noqa: F401


def shown(page):  # noqa: F811
    root = page.view.rootIndex()
    return sorted(page.model.fileName(page.model.index(i, 0, root)) for i in range(page.model.rowCount(root)))


def test_lista(tmp_path):
    root, listed = str(tmp_path), tmp_path / ".hidden"
    a, b = str(tmp_path / "egyik mappa"), str(tmp_path / "másik")
    listed.write_text("idegen\n")
    listed.chmod(0o600)
    rejtett.mark(a, True)
    rejtett.mark(a, True)
    rejtett.mark(b, True)
    assert listed.read_text().split("\n") == ["idegen", "egyik mappa", "másik", ""]
    assert listed.stat().st_mode & 0o777 == 0o600 and rejtett.hidden(a) and rejtett.hidden(b + "/")
    rejtett.mark(a, False)
    assert not rejtett.hidden(a) and rejtett.names(root) == {"idegen", "másik"}         # a többi sor marad
    listed.unlink()
    assert not rejtett.hidden(b)                                                        # más is módosíthatja
    rejtett.mark(b, True)
    rejtett.mark(b, False)
    assert os.listdir(root) == []                                                       # üres lista nem marad ott
    (tmp_path / "cel").write_text("fontos")
    listed.symlink_to(tmp_path / "cel")
    with pytest.raises(OSError):
        rejtett.mark(a, True)
    assert (tmp_path / "cel").read_text() == "fontos"


def test_tulajdonsagok_kapcsolo(app, tmp_path):
    from kapocs.tulajdonsagok import PropertiesDialog
    folder, dotted, file = tmp_path / "mappa", tmp_path / ".pont", tmp_path / "a.txt"
    folder.mkdir()
    dotted.mkdir()
    file.write_text("x")
    dlg = PropertiesDialog([str(folder)])
    assert dlg.hide_box.isEnabled() and not dlg.hide_box.isChecked()
    dlg.hide_box.setChecked(True)
    dlg.reject()
    assert not rejtett.hidden(str(folder))                                              # a Mégse nem ment
    for on in (True, False):
        dlg = PropertiesDialog([str(folder)])
        assert dlg.hide_box.isChecked() is not on
        dlg.hide_box.setChecked(on)
        dlg.accept()
        assert rejtett.hidden(str(folder)) is on and folder.is_dir()
    dlg = PropertiesDialog([str(dotted)])
    assert dlg.hide_box.isChecked() and not dlg.hide_box.isEnabled()
    dlg.reject()
    for paths in ([str(file)], [str(folder), str(dotted)]):
        dlg = PropertiesDialog(paths)
        assert dlg.hide_box is None
        dlg.reject()


def test_fajlkezeloben(page, folders, monkeypatch):  # noqa: F811
    from kapocs import fajlkezelo
    from kapocs.almappa_kereso import walk
    secret = os.path.join(folders.left, "Projekt")
    open(os.path.join(secret, "titok.txt"), "w").close()
    assert wait(lambda: "Projekt" in shown(page))

    class Dialog(fajlkezelo.PropertiesDialog):
        def exec(self):
            self.hide_box.setChecked(not self.hide_box.isChecked())
            self.accept()
            return self.result()
    monkeypatch.setattr(fajlkezelo, "PropertiesDialog", Dialog)
    try:
        page.properties([secret])
        assert "Projekt" not in shown(page) and "jegyzet.txt" in shown(page)
        assert not page.ftree.dmodel.index(secret).isValid()                             # a mappafából is
        assert not list(walk(folders.left, "titok")) and list(walk(folders.left, "titok", True))
        page.view.selectAll()
        assert secret not in page.selected()                                            # Ctrl+A sem éri el
        page.view.clearSelection()
        # megnyitva (útvonallal, gyorsműveletből) rendesen látszik a tartalma, visszalépve megint rejtett
        page.go(secret)
        assert page.current() == secret and page.model.filePath(page.view.rootIndex()) == secret
        assert wait(lambda: "titok.txt" in shown(page))
        page.go(folders.left)
        assert page.model.filePath(page.view.rootIndex()) == folders.left
        assert wait(lambda: "Projekt" not in shown(page))
        page.b_hidden.setChecked(True)
        assert wait(lambda: "Projekt" in shown(page))
        page.b_hidden.setChecked(False)
        assert wait(lambda: "Projekt" not in shown(page))
        # új néven is rejtett marad
        page.b_hidden.setChecked(True)
        page.view.setCurrentIndex(page.model.index(secret))
        monkeypatch.setattr(page, "selected", lambda: [secret])
        monkeypatch.setattr(fajlkezelo, "ask_name", lambda *a, **k: ("Munka", True))
        page.rename()
        assert rejtett.names(folders.left) == {"Munka"}
        page.b_hidden.setChecked(False)
        assert wait(lambda: "Munka" not in shown(page) and "Projekt" not in shown(page))
        page.properties([os.path.join(folders.left, "Munka")])
        assert wait(lambda: "Munka" in shown(page)) and not os.path.exists(os.path.join(folders.left, ".hidden"))
    finally:
        page.b_hidden.setChecked(False)
        QTest.qWait(30)
