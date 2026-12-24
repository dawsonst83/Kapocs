"""A 3.4.3 újdonságai: webkártya a bal sávban, a programokéval egyforma üvegfül."""
import pytest


@pytest.fixture
def pinned(shared_ctrl, app):
    from kapocs.kezdolap_gyors import QUICK_ACTIONS_KEY
    window, st = shared_ctrl.window, shared_ctrl.settings
    old = st.value(QUICK_ACTIONS_KEY, [], type=list)
    st.setValue(QUICK_ACTIONS_KEY, [])
    window.rebuild_quick_actions()
    card = window.home_page.add_webcard("https://egy.example", "Egy & <Kettő>")
    yield window, card
    window.home_page.remove_webcard(card.data["id"])
    st.setValue(QUICK_ACTIONS_KEY, old)
    window.rebuild_quick_actions()
    window.select(window.home_index)


def labels(window):
    col = window.quick_actions_col
    return [col.itemAt(i).widget().text_label() for i in range(col.count())]


def test_webkartya_a_bal_savban(pinned, app):
    window, card = pinned
    cid, home = card.data["id"], window.home_page
    window.add_web_action(cid)
    window.add_web_action(cid)                                    # kétszer nem kerül fel
    assert labels(window) == ["Egy & <Kettő>"]
    card._set(title="Új név")                                     # az átnevezés a sávban is látszik
    assert labels(window) == ["Új név"]

    button = window.quick_actions_col.itemAt(0).widget()
    home.dash.hide_card(cid)                                      # a fülén az X csak elrejti: a sávban marad
    assert labels(window) == ["Új név"] and cid not in home.dash.visible_ids()
    window.select(window.settings_index)
    button.click()
    assert cid in home.dash.visible_ids() and window.web_panel.card is card

    home.remove_webcard(cid)                                      # a törölt kártya a sávból is lekerül
    assert labels(window) == [] and window.web_in_side(cid) is None
    assert not window.open_webcard(cid)


def test_menubol_felveheto_es_leveheto(pinned, app):
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QMenu
    window, card = pinned
    cid = card.data["id"]
    for text, expected in (("Hozzáadás a bal sávhoz", 1), ("Eltávolítás a bal sávból", 0)):
        menu = QMenu()
        window.fill_web_side_menu(menu, cid)
        assert [a.text() for a in menu.actions()] == [text]
        menu.actions()[0].trigger()
        QTest.qWait(20)
        assert len(labels(window)) == expected
    card._fill_menu()
    assert "Hozzáadás a bal sávhoz" in [a.text() for a in card.menu_btn.menu().actions()]


def test_beallitasokbol_felveheto(pinned, app):
    from PyQt6.QtWidgets import QMenu
    from kapocs.beallitasok import SettingsDialog
    window, card = pinned
    dialog = SettingsDialog(window.ctrl, None, "home")
    try:
        quick, menu = dialog.quick_actions, QMenu()
        quick._fill_web(menu)
        next(a for a in menu.actions() if a.text() == "Egy && <Kettő>").trigger()
        assert labels(window) == ["Egy & <Kettő>"]
        opened = []
        original, window.open_webcard = window.open_webcard, lambda cid: opened.append(cid) or True
        try:
            quick.favorites.open.click()
        finally:
            window.open_webcard = original
        assert opened == [card.data["id"]]
        quick.favorites.remove.click()
        assert labels(window) == []
    finally:
        dialog.reject()


@pytest.mark.parametrize("checked", (False, True))
def test_a_webkartya_fule_olyan_mint_a_programe(app, checked):
    from PyQt6.QtGui import QIcon
    from kapocs.desktop.programablak import HeaderTab
    images = []
    for web in (False, True):
        tab = HeaderTab("Név", QIcon(), None, lambda: None)
        tab.is_web = web
        tab.setChecked(checked)
        tab.set_activity("Megnyitott lap")
        images.append(tab.grab().toImage())
    assert images[0] == images[1]


@pytest.fixture
def quick(shared_ctrl, app, monkeypatch):
    """Egy megnyitott, a helyén álló program a főablak mellett; a KWin-szkriptek csak gyűlnek."""
    from types import SimpleNamespace as NS
    from PyQt6.QtCore import QRect
    from PyQt6.QtTest import QTest
    from kapocs.common import FRAME
    from kapocs.desktop import programablak as B
    window = shared_ctrl.window
    monkeypatch.setattr(B, "QDBusConnection", NS(
        sessionBus=lambda: NS(registerObject=lambda *a: False, unregisterObject=lambda *a: None),
        RegisterOption=NS(ExportAllSlots=0)))
    ran = []
    monkeypatch.setattr(B, "_run_script", lambda name, source: ran.append(source) or True)
    monkeypatch.setattr(B, "_unload", lambda name: None)
    m = B.QuickWindows(window)
    monkeypatch.setattr(window, "_quick_windows", m, raising=False)

    def pane(win):                                               # a próbaképernyőn nincs asztali fejléc
        full = win.windowHandle().screen().geometry()
        split = full.x() + B.split_line(full.width(), B.quick_width(win))
        return B.right_pane(full, 60, split_x=split, gap=B.GAP)
    monkeypatch.setattr(B, "_quick_pane", pane)
    shared_ctrl.settings.setValue(B.QUICK_WIDTH_KEY, 50)
    m.frame_pane = B._quick_pane(window)
    m.entries["p"] = {"item": {"label": "Claude", "target": "claude", "kind": "app"}, "id": None, "button": None}
    m.windowEvent("p", "open", "7")

    def shape(rect, end=False):
        m.windowEvent("p", "geometry", "7|" + ",".join(map(str, rect.getRect())))
        QTest.qWait(30)
        if end:
            m.windowEvent("p", "dragged", "7")
            app.processEvents()
    inner = QRect(m.frame_pane).adjusted(FRAME, FRAME, -FRAME, -FRAME)
    shape(inner)
    yield NS(m=m, window=window, st=shared_ctrl.settings, shape=shape, inner=inner, ran=ran, B=B)
    m.close()
    app.removeEventFilter(m)
    app.aboutToQuit.disconnect(m.close)
    home = window.home_page
    home.dash.changed.disconnect(m.sync_web)
    home.web_title_changed.disconnect(m.sync_web)
    home.web_page_changed.disconnect(m.show_web_pages)
    shared_ctrl.settings.remove(B.QUICK_WIDTH_KEY)
    for w in (m.panel, m.frame, m.split):
        if w is not None:
            w.hide()
            w.deleteLater()
    m.deleteLater()


def frame_on_screen(m):
    from PyQt6.QtCore import QRect
    assert m.frame.isVisible()
    return QRect(m.window.central.mapToGlobal(m.frame.pos()), m.frame.size())


def test_uvegkeret_koveti_az_ablakot(quick, app):
    from kapocs.common import FRAME, GAP
    m, grow = quick.m, (-FRAME, -FRAME, FRAME, FRAME)
    assert frame_on_screen(m) == m.frame_pane and m.split.isVisible()
    assert m.split.x() + GAP == m.frame.x()                      # a két üveg közötti hézagban
    narrow = quick.inner.adjusted(60, 0, 0, 0)
    quick.shape(narrow)                                          # húzás közben is ott a keret
    assert frame_on_screen(m) == narrow.adjusted(*grow) and m.split.x() + GAP == m.frame.x()
    moved = quick.inner.adjusted(-90, 40, -60, -30)
    quick.shape(moved, end=True)                                 # szabadon arrébb vitt ablak
    assert frame_on_screen(m) == moved.adjusted(*grow) and not m.split.isVisible()
    assert quick.B.quick_width(quick.window) == 50               # a leosztáshoz ez nem nyúl
    m.windowEvent("p", "geometry", "7|hidden")
    m.show_frame()
    assert not m.frame.isVisible()


def test_program_szelenek_huzasa_a_leosztast_allitja(quick, app):
    full = quick.window.windowHandle().screen().geometry()
    quick.shape(quick.inner.adjusted(round(full.width() * 0.10), 0, 0, 0), end=True)
    assert quick.B.quick_width(quick.window) == 40
    assert quick.m.frame_pane == quick.B._quick_pane(quick.window)
    count = len(quick.ran)
    quick.shape(quick.m.frame_pane.adjusted(7, 7, -7, -7), end=True)      # a helyére állt: nincs újabb kör
    assert quick.B.quick_width(quick.window) == 40 and len(quick.ran) == count


def test_osztovonal_huzasa(quick, pinned, app):
    import time
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    window, card = pinned
    split, left = quick.m.split, Qt.MouseButton.LeftButton
    step = round(window.central.width() * 0.15)
    start = QPoint(4, 100)
    count = len(quick.ran)
    QTest.mousePress(split, left, pos=start)
    QTest.mouseMove(split, start - QPoint(step, 0))
    end = time.monotonic() + 10                                  # már húzás közben igazodnak az ablakok
    while quick.B.quick_width(window) != 65 and time.monotonic() < end:
        QTest.qWait(20)
    assert quick.B.quick_width(window) == 65
    assert any('const ids = ["7"]' in source for source in quick.ran[count:])     # közben más művelet is futhat
    QTest.mouseRelease(split, left, pos=start - QPoint(step, 0))
    assert not split.dragging
    assert card.data["panel_pct"] == quick.B.quick_width(window)          # a webkártya is ugyanolyan széles


def test_webkartya_osztovonala_a_programot_is_meretezi(quick):
    quick.B.panel_resized(quick.window, 35)
    assert quick.B.quick_width(quick.window) == 35
    assert quick.m.frame_pane == quick.B._quick_pane(quick.window)


def test_mappak_panel_tejuveg(shared_ctrl, app, tmp_path, monkeypatch):
    from PyQt6.QtTest import QTest
    for i in range(80):
        (tmp_path / f"fajl{i:02}.txt").touch()
    window = shared_ctrl.window
    window.open_folder(str(tmp_path), "Próba")
    QTest.qWait(300)
    page, panel = window.files_page, window.files_page.ftree
    try:
        if panel.pinned:
            panel.set_pinned(False)
        monkeypatch.setattr(panel, "underMouse", lambda: True)
        panel._slide(True)
        QTest.qWait(400)
        # nyitva: az éles fájlnevek nem látszanak alatta, csak az elmosott képük
        assert panel._w == panel.WIDE and panel.behind is not None
        assert page.views.mask().boundingRect().width() == page.views.width() - panel.WIDE
        assert not panel.grab().isNull()
        monkeypatch.setattr(panel, "underMouse", lambda: False)
        panel._slide(False)
        QTest.qWait(400)
        assert panel._w == panel.NARROW and page.views.mask().isEmpty()
        panel.set_pinned(True)                       # rögzítve a fájlok mellé kerül: nincs mit elmosni
        assert page.views.mask().isEmpty()
    finally:
        panel.set_pinned(False)
        window.select(window.home_index)


def test_kuka_uvegablak(shared_ctrl, app):
    from PyQt6.QtWidgets import QLabel, QListWidget
    from kapocs.uvegkerdes import GlassDialog
    tools = shared_ctrl.window.files_page.tools
    for files, hidden in ((["/x/kep.png", "/x/jegyzet.txt"], False), ([], True)):
        dialog = tools.bin_dialog(files)
        listing = dialog.findChild(QListWidget)
        assert isinstance(dialog, GlassDialog) and listing.count() == len(files)
        assert listing.isHidden() is hidden
        assert any(label.text() == "Nincs megjeleníthető elem." for label in dialog.findChildren(QLabel)) is hidden
        assert not dialog.grab().isNull()
        dialog.deleteLater()


def test_webkartya_a_program_mellett_nem_porog(ctrl_home):
    """Programablak mellett a webkártya elrendezése véget ér: korábban végtelen kör lett belőle, és lefagyott az ablak."""
    from PyQt6.QtTest import QTest
    home, app = ctrl_home
    dash = home.dash
    if not hasattr(dash, "set_beside"):
        import pytest
        pytest.skip("csak az asztali rácsban")
    card = home.add_webcard("http://localhost:9/egy", "Próba")
    grid, calls = dash.grid, []
    real = grid.settle

    def counted(geometry):
        calls.append(geometry)
        assert len(calls) < 60, "az elrendezés önmagát hívogatja"
        real(geometry)
    grid.settle = counted
    try:
        QTest.qWait(200)
        for limit in (700, 420, 900, 0):
            calls.clear()
            dash.set_beside(limit)
            QTest.qWait(300)
            assert len(calls) < 20
        dash.set_beside(700)
        for _ in range(10):                                   # az átállás után teljesen megnyugszik, gyors gépen is
            calls.clear()
            QTest.qWait(300)
            if not calls:
                break
        assert not calls
        cid = next(c for c in dash.visible_ids() if c != card.data["id"] and dash.cards[c][0].x() < 300)
        other = dash.cards[cid][0]
        least = other.minimumHeight()
        other.setMinimumHeight(other.height() + 40)           # a kártya tartalma nőtt: ezt követnie kell
        QTest.qWait(100)
        assert calls and other.height() >= other.minimumHeight()
        other.setMinimumHeight(least)
    finally:
        del grid.settle
        dash.set_beside(0)
        home.remove_webcard(card.data["id"])
        app.processEvents()
