"""A fájlkezelő jobb klikkes menüje: a tömörítés és a kibontás közvetlenül a Tulajdonságok előtt."""
import os


def test_tomorites_a_tulajdonsagok_elott(shared_ctrl, app, tmp, monkeypatch):
    from types import SimpleNamespace as N
    from PyQt6.QtTest import QTest
    from kapocs import fajlkezelo
    page, w = shared_ctrl.window.files_page, shared_ctrl.window
    for name in ("a.zip", "b.txt"):
        with open(os.path.join(tmp, name), "wb") as f:
            f.write(b"x")
    menus = []

    class Menu(fajlkezelo.QMenu):
        def exec(self, *_):
            menus.append(["-" if a.isSeparator() else a.text().split("\t")[0] for a in self.actions()])
    monkeypatch.setattr(fajlkezelo, "QMenu", Menu)
    old, index = page.drive, w.stack.currentIndex()
    try:
        page.open_drive(N(key=tmp, label="T", path=tmp, network="", usable=True, online=True))
        w.stack.setCurrentWidget(page)
        w.show()
        for name in ("a.zip", "b.txt"):
            # A háttérben betöltött lista rendezése érvénytelenítheti a korábbi indexet.
            path = os.path.join(tmp, name)
            for _ in range(100):
                QTest.qWait(20)
                item = page.model.index(path)
                if item.isValid() and page.view.visualRect(item).height() > 0:
                    break
            assert item.isValid() and page.view.visualRect(item).height() > 0
            from PyQt6.QtCore import QItemSelectionModel
            flags = QItemSelectionModel.SelectionFlag
            page.view.selectionModel().setCurrentIndex(item, flags.ClearAndSelect | flags.Rows)
            page._menu(page.view.visualRect(item).center())
        page.view.selectionModel().select(page.model.index(os.path.join(tmp, "a.zip")), flags.Select | flags.Rows)
        page._menu(page.view.visualRect(item).center())
        page._menu(page.view.viewport().rect().bottomRight())           # üres helyen nincs mit tömöríteni
        archive, text, multi, empty = menus
        assert "Víruskeresés a kijelölésen" in multi
        assert "Víruskeresés" in archive and "Víruskeresés" in text
        assert "Mappa vírusvizsgálata" in empty
        assert archive[-6:] == ["-", "Tömörítés", "Kibontás saját mappába", "Kibontás ide", "-", "Tulajdonságok"]
        assert text[-4:] == ["-", "Tömörítés", "-", "Tulajdonságok"]
        assert "Tömörítés" not in empty and empty[-2:] == ["-", "Tulajdonságok"]
        assert all(m.count("Tömörítés") <= 1 and ("-", "-") not in zip(m, m[1:]) for m in menus)
    finally:
        page.drive = old
        w.stack.setCurrentIndex(index)


def test_program_hozzarendelese_almenu(shared_ctrl, app, tmp, monkeypatch):
    from PyQt6.QtWidgets import QMenu
    from kapocs import fajlkezelo
    page, apps = shared_ctrl.window.files_page, os.path.join(tmp, "apps")
    os.makedirs(apps)

    def entry(name, title, mime="", extra=""):
        with open(os.path.join(apps, name), "w", encoding="utf-8") as f:
            f.write(f"[Desktop Entry]\nType=Application\nName={title}\nExec=x %f\nMimeType={mime}\n{extra}")
    entry("szoveg.desktop", "Editor", "text/plain;", "Name[hu]=Szöveg & kód\n")
    entry("python.desktop", "Python IDE", "text/x-python;text/x-python3;")
    entry("rejtett.desktop", "Rejtett", "text/plain;", "Hidden=true\n")
    entry("zene.desktop", "Zene", "audio/mpeg;")
    path = os.path.join(tmp, "a.py")
    with open(path, "w") as f:
        f.write("print(1)\n")
    default, calls = ["szoveg.desktop"], []
    monkeypatch.setattr(fajlkezelo, "_desktop_dirs", lambda: [apps])
    monkeypatch.setattr(fajlkezelo, "_default_desktop_id", lambda mime: default[0])
    from types import SimpleNamespace
    monkeypatch.setattr(fajlkezelo, "shutil", SimpleNamespace(which=lambda name: "/usr/bin/" + name))
    monkeypatch.setattr(fajlkezelo, "subprocess", SimpleNamespace(
        run=lambda cmd, **kw: (calls.append(cmd), default.__setitem__(0, cmd[2]))))

    def opened(target):
        menu = QMenu()
        sub = page._add_associate_menu(menu, target)
        sub.aboutToShow.emit()
        return menu, sub, [a.text() for a in sub.actions() if not a.isSeparator()]
    menu, sub, texts = opened(path)
    assert ".py" in texts[0] and texts[1:] == ["Python IDE", "Szöveg && kód   ✓ mostani", "Másik program…"]
    next(a for a in sub.actions() if a.text() == "Python IDE").trigger()
    assert len(calls) == 1 and calls[0][1:3] == ["default", "python.desktop"] and "python" in calls[0][3]
    _menu, _sub, texts = opened(path)
    assert "Python IDE   ✓ mostani" in texts and "Szöveg && kód" in texts
    default[0] = "zene.desktop"                                      # szokatlan mostani program is látszik
    assert "Zene   ✓ mostani" in opened(path)[2]
    unknown = os.path.join(tmp, "ismeretlen")
    with open(unknown, "wb") as f:
        f.write(bytes(range(256)))
    assert opened(unknown)[2] == ["A fájltípus nem azonosítható."]
