from PyQt6.QtWidgets import QMenu
from kapocs.fajlkezelo import FilesPage


def test_masolas_athelyezes_almenu(app, shared_ctrl, tmp_path, monkeypatch):
    src_dir = tmp_path / "Download"
    dst_root = tmp_path / "Samsung"
    sub_proj = dst_root / "2026_Project"
    src_dir.mkdir()
    sub_proj.mkdir(parents=True)
    sample = src_dir / "teszt.txt"
    sample.write_text("adat", encoding="utf-8")

    page = FilesPage(shared_ctrl)
    try:
        monkeypatch.setattr(page, "_transfer_roots", lambda: [("Samsung", str(dst_root))])
        calls = []
        monkeypatch.setattr(page.ops, "run", lambda paths, dest, move, policy=None: calls.append((list(paths), dest, move)) or True)

        root_menu = QMenu()
        page._bind_transfer_root_menu(root_menu, [str(sample)], False)
        root_menu.aboutToShow.emit()

        actions = [a for a in root_menu.actions() if a.text()]
        assert [a.text() for a in actions] == ["Samsung"]

        samsung_menu = actions[0].menu()
        assert samsung_menu is not None
        samsung_menu.aboutToShow.emit()

        sub_actions = [a for a in samsung_menu.actions() if not a.isSeparator()]
        assert sub_actions[0].text() == "Ide (ebbe a mappába)"
        assert sub_actions[1].text() == "2026_Project"

        proj_menu = sub_actions[1].menu()
        proj_menu.aboutToShow.emit()
        proj_actions = [a for a in proj_menu.actions() if not a.isSeparator()]
        proj_actions[0].trigger()

        assert calls == [([str(sample)], str(sub_proj), False)]
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()


def test_hosszu_mappalista_gorgetheto(app, shared_ctrl, tmp_path, monkeypatch):
    """Minden mappa elérhető, nyitott almenü mellett is görget, és a kiválasztott mappába másol."""
    from PyQt6.QtCore import QPoint, QPointF, Qt
    from PyQt6.QtGui import QWheelEvent
    from kapocs.gorgetheto_menu import ScrollMenu
    for i in range(120):
        (tmp_path / f"mappa {i:03}").mkdir()
    sample = tmp_path / "teszt.txt"
    sample.write_text("adat", encoding="utf-8")
    page = FilesPage(shared_ctrl)
    menu = ScrollMenu("Samsung")
    try:
        calls = []
        monkeypatch.setattr(page, "_transfer_to", lambda sel, dest, move: calls.append((sel, dest, move)))
        page._bind_transfer_folder_menu(menu, str(tmp_path), [str(sample)], True)
        menu.popup(QPoint(0, 0))
        app.processEvents()
        seen = lambda: [a.text() for a in menu.actions() if a.isVisible() and a.text().startswith("mappa")]
        assert seen()[0] == "mappa 000" and 8 <= len(seen()) <= 24 and menu.down.text().startswith("▼  még")
        height = menu.height()
        assert height <= menu.screen().availableGeometry().height()

        def wheel(turns):
            at = QPointF(menu.rect().center())
            app.sendEvent(menu.windowHandle(), QWheelEvent(
                at, QPointF(menu.mapToGlobal(at.toPoint())), QPoint(), QPoint(0, 120 * turns), Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
            app.processEvents()
        first = next(a for a in menu.actions() if a.text() == "mappa 000")
        menu.setActiveAction(first)
        first.menu().popup(QPoint(300, 0))                           # nyitott almenü mellett is
        app.processEvents()
        wheel(-1)
        assert seen()[0] == "mappa 003" and first.menu().isHidden() and menu.height() == height
        wheel(-100)
        assert seen()[-1] == "mappa 119" and menu.down.text() == "▼  a lista vége"
        last = next(a for a in menu.actions() if a.text() == "mappa 119").menu()
        last.aboutToShow.emit()
        last.actions()[0].trigger()
        assert calls == [([str(sample)], str(tmp_path / "mappa 119"), True)]
        wheel(100)
        assert seen()[0] == "mappa 000"
    finally:
        menu.close()
        menu.deleteLater()
        page.close()
        page.deleteLater()
        app.processEvents()
