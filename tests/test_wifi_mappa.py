"""A wifin érkezett fájl mappája a Kapocsban nyílik meg, nem a rendszer fájlkezelőjében."""
import os
import time

import pytest

from kapocs import kozeli


@pytest.fixture
def opened(monkeypatch):
    out = []
    monkeypatch.setattr(kozeli, "open_file", out.append)
    return out


def _card(ctrl, dest, results):
    card = kozeli.LocalCard(ctrl, "receive", "Telefon", "két fájl", 10)
    card.dest, card.results = dest, results
    card.on_finished(True, "")
    return card


def _wait(app, cond, secs=6):
    end = time.monotonic() + secs
    while not cond() and time.monotonic() < end:
        app.processEvents()
        time.sleep(.005)
    return cond()


@pytest.mark.parametrize("on_drive", [True, False])
def test_kapocsban_nyilik(shared_ctrl, app, tmp, opened, monkeypatch, on_drive):
    from kapocs import ablak
    from kapocs.meghajtok import Drive
    monkeypatch.setattr(kozeli, "record_transfer", lambda *a: None)
    monkeypatch.setattr(ablak, "mounted_drives", lambda: [Drive(tmp, tmp, "Próba", True)] if on_drive else [])
    for name in ("cloud_drives", "ftp_drives"):
        monkeypatch.setattr(ablak, name, lambda: [])
    folder = os.path.join(tmp, "Letöltések")
    os.makedirs(folder)
    first, second = (os.path.join(folder, n) for n in ("a.mp4", "b.mp4"))
    for path in (first, second):
        open(path, "w").close()
    window = shared_ctrl.window
    window.select(window.home_index)
    card = _card(shared_ctrl, folder, [first, second])
    assert not card.open_btn.isHidden()
    card.open_btn.click()
    page = window.files_page.pane()
    assert window.stack.currentIndex() == window.files_index and page.current() == folder and not opened
    assert _wait(app, lambda: page.selected() == [first])
    os.remove(first)                                                    # az első már nincs meg: a következő
    os.remove(second)
    window.select(window.home_index)
    card.open_btn.click()                                               # egyik sincs: a mappa
    assert window.stack.currentIndex() == window.files_index and page.current() == folder and not opened
    card.deleteLater()
    window.select(window.home_index)


def test_zarolva_nem_nyit_a_kapocsban(opened, tmp):
    class Window:
        class ctrl:
            locked = True

        def show_in_files(self, _path):
            return False
    kozeli.show_inside(Window(), tmp)
    kozeli.show_inside(None, os.path.join(tmp, "x"))
    assert opened == [tmp, tmp]


def test_kezdolap_elozmenye(ctrl_home, tmp, monkeypatch):
    from types import SimpleNamespace
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtWidgets import QMenu
    home, _app = ctrl_home
    path = os.path.join(tmp, "a.mp4")
    open(path, "w").close()
    shown = []
    monkeypatch.setattr(home.window(), "show_in_files", lambda p: shown.append(p) or True)
    entry = SimpleNamespace(data=lambda _role=Qt.ItemDataRole.UserRole: ("done", path, 0))
    monkeypatch.setattr(home.hist_list, "itemAt", lambda _pos: entry)
    monkeypatch.setattr(QMenu, "exec", lambda menu, *_a: next(
        a for a in menu.actions() if a.text() == "Mappa megnyitása").trigger())
    home._hist_menu(QPoint())
    os.remove(path)
    home._hist_menu(QPoint())
    assert shown == [path, tmp]
