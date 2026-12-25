"""A 3.2.0 javításai: a kártyák nem csúsznak egymásra, a „Rejtett kártyák” felirata kifér."""
from PyQt6.QtCore import QRect, QSettings
from PyQt6.QtWidgets import QLabel


def _dash(tmp_path, cards, positions):
    from kapocs.desktop.szabad_racs import DesktopDashboard
    settings = QSettings(str(tmp_path / "racs.ini"), QSettings.Format.IniFormat)
    widgets = {}
    for cid, (w, h) in cards.items():
        widgets[cid] = QLabel(cid)
        widgets[cid].setFixedSize(w, h)
    dash = DesktopDashboard(settings, {c: (w, c) for c, w in widgets.items()}, {c: 4 for c in widgets})
    dash.resize(1300, 900)
    dash.viewport_height = 900
    dash.positions = dict(positions)
    return dash, widgets


def _layout(dash):
    dash.place(1300)
    dash.grid.setGeometry(QRect(0, 0, 1300, max(900, dash.minimumHeight())))


def _apart(widgets):
    rects = [w.geometry() for w in widgets.values()]
    return not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])


def test_kesobb_csatolt_meghajtok_nem_kerulnek_mas_kartya_ala(app, tmp_path):
    fixed = {"cpu": (0, 0), "gpu": (633, 0), "net": (0, 330), "history": (633, 330)}
    dash, widgets = _dash(tmp_path, {
        "cpu": (619, 316), "gpu": (619, 316), "disk:/a": (619, 110), "disk:/b": (619, 110),
        "net": (619, 300), "history": (619, 300)}, fixed)
    _layout(dash)
    assert _apart(widgets)
    assert {c: (widgets[c].x(), widgets[c].y()) for c in fixed} == fixed      # a helyükön maradnak
    before = {c: w.geometry() for c, w in widgets.items()}
    _layout(dash)
    assert {c: w.geometry() for c, w in widgets.items()} == before            # nem vándorolnak


def test_egymast_fedo_mentett_helyek_szetvalnak(app, tmp_path):
    dash, widgets = _dash(tmp_path, {"cpu": (600, 300), "mem": (600, 200)}, {"cpu": (0, 0), "mem": (0, 250)})
    _layout(dash)
    assert _apart(widgets)


def test_rejtett_kartyak_gomb_szovege_kifer(ctrl_home):
    home, app = ctrl_home
    home.edit_btn.setChecked(True)
    app.processEvents()
    try:
        b = home.hidden_btn
        assert b.width() >= b.fontMetrics().horizontalAdvance(b.text()) + 16
        assert b.menu() is not None
    finally:
        home.edit_btn.setChecked(False)
        app.processEvents()


def _drop(dash, cid, x, y):
    from PyQt6.QtCore import QMimeData, QPointF, Qt
    from PyQt6.QtGui import QDropEvent
    from kapocs.kezdolap_racs import MIME
    card = dash.cards[cid][0]
    mime = QMimeData()
    mime.setData(MIME, cid.encode())
    dash.dropEvent(QDropEvent(QPointF(x + card.width() // 2, y + 20), Qt.DropAction.MoveAction, mime,
                              Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier))


def test_rogzitett_kartya_a_helyen_marad(app, tmp_path):
    dash, widgets = _dash(tmp_path, {"cpu": (400, 200), "mem": (400, 200), "net": (400, 200)},
                          {"cpu": (0, 0), "mem": (500, 0), "net": (0, 400)})
    dash.show()
    _layout(dash)
    dash.set_pinned("mem")
    dash.set_editing(True)
    assert dash.overlays["mem"].pin_btn.text() == "Rögzítve" and dash.overlays["cpu"].pin_btn.text() == "Rögzítés"
    _drop(dash, "mem", 100, 600)                       # rögzítve nem húzható el
    _layout(dash)
    assert widgets["mem"].pos().x() == 500 and widgets["mem"].pos().y() == 0
    _drop(dash, "cpu", 480, 20)                        # rá sem lehet tenni, a húzott kártya tér ki
    _layout(dash)
    assert (widgets["mem"].x(), widgets["mem"].y()) == (500, 0) and _apart(widgets)
    dash.load_positions()                              # újraindítás után is rögzítve van
    assert dash.pinned == ["mem"]
    dash.set_pinned("mem", False)
    _drop(dash, "mem", 100, 600)
    _layout(dash)
    assert (widgets["mem"].x(), widgets["mem"].y()) == (100, 600)
    dash.set_pinned("cpu")
    dash.reset()
    assert dash.pinned == []
    dash.hide()


def _mouse(overlay, kind, x, y):
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication
    point = QPointF(x, y)
    QApplication.sendEvent(overlay, QMouseEvent(getattr(QEvent.Type, kind), point, overlay.mapToGlobal(point),
                                                Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                                Qt.KeyboardModifier.NoModifier))


def test_rogzitett_kartya_jelzi_miert_nem_mozdul(app, tmp_path):
    from PyQt6.QtTest import QTest
    dash, widgets = _dash(tmp_path, {"cpu": (400, 200), "mem": (400, 110)}, {"cpu": (0, 0), "mem": (500, 0)})
    dash.show()
    _layout(dash)
    dash.set_pinned("mem")
    dash.set_editing(True)
    QTest.qWait(50)                                                # a gombok végleges helye és stílusa
    overlay = dash.overlays["mem"]
    calm = overlay.grab().toImage()
    _mouse(overlay, "MouseButtonPress", 60, 60)
    _mouse(overlay, "MouseMove", 63, 62)
    _mouse(overlay, "MouseButtonRelease", 63, 62)
    assert not overlay.notice.isActive()                           # egy sima kattintásra nem szól
    for x, y in ((60, 60), (overlay.width() - 3, overlay.height() - 3)):          # húzás, majd méretezés
        overlay.notice.setInterval(100)
        _mouse(overlay, "MouseButtonPress", x, y)
        _mouse(overlay, "MouseMove", x - 30, y)
        assert overlay.notice.isActive() and overlay.blink.isActive() and overlay.grab().toImage() != calm
        _mouse(overlay, "MouseButtonRelease", x - 30, y)
        assert (widgets["mem"].x(), widgets["mem"].y()) == (500, 0) and overlay.resize_origin is None
        QTest.qWait(250)
        assert not overlay.blink.isActive() and overlay.grab().toImage() == calm          # magától eltűnik
    dash.hide()


def test_huzas_kozben_latszik_a_leendo_hely(app, tmp_path):
    from PyQt6.QtCore import QMimeData, QPoint, Qt
    from PyQt6.QtGui import QDragLeaveEvent, QDragMoveEvent
    from kapocs.kezdolap_racs import MIME
    dash, widgets = _dash(tmp_path, {"cpu": (640, 440), "gpu": (640, 440), "mem": (640, 440), "net": (640, 440)},
                          {"cpu": (0, 0), "gpu": (660, 0), "mem": (0, 460), "net": (660, 460)})
    dash.show()
    _layout(dash)
    dash.set_editing(True)
    mime = QMimeData()
    mime.setData(MIME, b"cpu")

    def drag(x, y):
        dash.dragMoveEvent(QDragMoveEvent(QPoint(x + 320, y + 20), Qt.DropAction.MoveAction, mime,
                                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier))
    drag(600, 400)                                                 # szabad kártyák: azok térnek ki
    assert dash.mark.isVisible() and not dash.mark.blocked and dash.mark.pos() == QPoint(600, 400)
    dash.dragLeaveEvent(QDragLeaveEvent())
    assert not dash.mark.isVisible()
    for cid in ("gpu", "mem", "net"):
        dash.set_pinned(cid)
    _layout(dash)
    dash.set_editing(True)
    drag(600, 400)                                                 # minden szomszéd rögzített: csak a régi helye szabad
    assert dash.mark.isVisible() and dash.mark.blocked
    promised = dash.mark.geometry()
    _drop(dash, "cpu", 600, 400)
    assert not dash.mark.isVisible() and widgets["cpu"].geometry() == promised
    assert {c for c, o in dash.overlays.items() if o.notice.isActive()} == {"gpu", "mem", "net"}
    dash.hide()


def test_minden_kartya_feloldasa(app, tmp_path):
    dash, widgets = _dash(tmp_path, {"cpu": (400, 200), "mem": (400, 200), "net": (400, 200)},
                          {"cpu": (0, 0), "mem": (403, 0), "net": (0, 400)})         # a mem szorosan a cpu mellett
    dash.show()
    _layout(dash)
    for cid in widgets:
        dash.set_pinned(cid)
    _layout(dash)
    before = {c: w.geometry() for c, w in widgets.items()}
    dash.unpin_all()
    _layout(dash)
    assert dash.pinned == [] and {c: w.geometry() for c, w in widgets.items()} == before
    dash.load_positions()                                          # újraindítás után sem rögzített
    assert dash.pinned == []
    dash.set_editing(True)
    assert all(o.pin_btn.text() == "Rögzítés" for o in dash.overlays.values())
    _drop(dash, "net", 800, 600)
    assert (widgets["net"].x(), widgets["net"].y()) == (800, 600)
    dash.hide()


def test_feloldo_gomb_a_savban(ctrl_home):
    home, app = ctrl_home
    home.edit_btn.setChecked(True)
    app.processEvents()
    try:
        assert not home.unpin_btn.isEnabled()                      # nincs mit feloldani
        home.dash.set_pinned("cpu")
        assert home.unpin_btn.isEnabled()
        home.unpin_btn.click()
        assert home.dash.pinned == [] and not home.unpin_btn.isEnabled()
    finally:
        home.edit_btn.setChecked(False)
        home.dash.reset()


def test_rendezes_utan_a_tobbi_kartya_nem_vandorol(app, tmp_path):
    dash, widgets = _dash(tmp_path, {"cpu": (400, 200), "mem": (400, 200), "net": (400, 200)}, {})
    dash.show()
    _layout(dash)
    dash.set_editing(True)
    _drop(dash, "net", 800, 600)
    _layout(dash)
    places = {c: (w.x(), w.y()) for c, w in widgets.items()}
    assert dash.positions == places                    # nem csak a húzott kártya helye van meg
    widgets["cpu"].setFixedSize(400, 180)              # egy kártya mérete változik: a többi marad
    _layout(dash)
    assert {c: (w.x(), w.y()) for c, w in widgets.items()} == places
    dash.hide()


def test_meretezes_a_rogzitett_szomszedig(app, tmp_path):
    dash, widgets = _dash(tmp_path, {"weather": (400, 200), "cpu": (400, 200), "gpu": (400, 200)},
                          {"weather": (0, 0), "cpu": (0, 300), "gpu": (500, 0)})
    dash.show()
    _layout(dash)
    dash.set_pinned("cpu")
    dash.set_pinned("gpu")
    _layout(dash)
    dash.resize_card("weather", height=600)
    assert dash.height_of("weather") == 300 - dash.grid.spacing()
    span, _ = dash.fit_to_pinned("weather", 12, None)
    assert 1 <= span < 12
    _layout(dash)
    assert (widgets["weather"].x(), widgets["weather"].y()) == (0, 0) and _apart(widgets)
    dash.hide()


def test_meret_menu_megmondja_mi_nem_fer_el(app, tmp_path, monkeypatch):
    from kapocs import kezdolap_racs as racs
    monkeypatch.setattr(racs, "COLS", 48)
    monkeypatch.setattr(racs, "SIZES", tuple((label, n * 4) for label, n in racs.SIZES))
    monkeypatch.setattr(racs, "SNAP", tuple(range(1, 49)))
    dash, widgets = _dash(tmp_path, {"weather": (500, 200), "gpu": (400, 200)}, {"weather": (0, 0), "gpu": (640, 0)})
    dash.resize(3360, 1300)
    dash.show()
    dash.layout_data["span"]["weather"] = 9
    monkeypatch.setattr(dash, "width", lambda: 3360)
    dash.set_editing(True)

    def sizes():
        dash.overlays["weather"]._fill_sizes()
        actions = dash.overlays["weather"].size_btn.menu().actions()
        return {a.text().split(" –")[0]: a for a in actions}
    assert sizes()["Kicsi (¼)"].isEnabled()                    # szabad szomszéd: az igazodik
    dash.set_pinned("gpu")
    now = sizes()
    for label in ("Kicsi (¼)", "Fél (½)", "Teljes szélesség"):
        assert not now[label].isEnabled() and "rögzített" in now[label].text()
    assert now["Keskeny (⅙)"].isEnabled()
    now["Keskeny (⅙)"].trigger()
    assert dash.layout_data["span"]["weather"] == 8
    dash.hide()


def test_egyseges_hezag_a_kartyak_kozott():
    from kapocs.desktop.szabad_racs import even_gaps
    rects = {"weather": QRect(0, 4, 619, 325), "calendar": QRect(633, 4, 619, 326),
             "cpu": QRect(0, 343, 619, 316), "gpu": QRect(633, 343, 619, 316), "far": QRect(2000, 700, 300, 200)}
    places = even_gaps(rects, 8)
    assert places["weather"] == (0, 0) and places["calendar"] == (627, 0)
    assert places["cpu"] == (0, 333) and places["gpu"] == (627, 334)
    assert places["far"] == (2000, 700)                # a szándékos nagy üres hely megmarad


def test_regi_elrendezes_egyszer_igazodik(app, tmp_path):
    dash, widgets = _dash(tmp_path, {"cpu": (400, 200), "mem": (400, 200)}, {"cpu": (0, 4), "mem": (0, 218)})
    dash.show()
    _layout(dash)
    dash.even_out()
    _layout(dash)
    assert widgets["mem"].y() - widgets["cpu"].geometry().bottom() - 1 == 8
    dash.positions["mem"] = (0, 220)
    dash.even_out()                                    # csak egyszer fut le, utána a felhasználóé
    assert dash.positions["mem"] == (0, 220)
    dash.hide()


PACMAN_SS = """cachyos-v3/obs-studio 32.0-1 [installed]
    Free, open source software for live streaming and recording
extra/obs-studio 31.9-1
    Régebbi változat
extra/tenacity 1.3-4 (audio)
    An easy-to-use <b>multi-track</b> audio editor
extra/libtenacity 1.0-1 [installed: 0.9-1]
    Hangkönyvtár
"""


def test_kereses_a_teljes_taroloban():
    from kapocs.programok import parse_repo_search, repo_query
    assert parse_repo_search(PACMAN_SS, "tenacity")[0][0] == "tenacity"
    assert dict((n, i) for n, _d, i in parse_repo_search(PACMAN_SS, "obs"))["obs-studio"] is True
    assert len(parse_repo_search(PACMAN_SS, "x")) == 3 and parse_repo_search("", "x") == []
    assert repo_query("--noconfirm") == ["pacman", "-Ss", "--", r"\-\-noconfirm"]
    assert repo_query("c++ lib")[3:] == [r"c\+\+", "lib"] and repo_query("  ") == []


def test_talalatok_a_programok_oldalon(app, monkeypatch):
    from kapocs import programok as P
    monkeypatch.setattr(P, "search_repo", lambda text: P.parse_repo_search(PACMAN_SS, text))
    monkeypatch.setattr(P, "installed_packages", lambda fam, pkgs: {"obs-studio", "libtenacity"} & set(pkgs))
    page = P.ProgramsPage(None, osr={"ID": "cachyos", "ID_LIKE": "arch"})
    page.resize(1000, 700)
    page.show()
    started = []
    monkeypatch.setattr(page, "toggle", lambda a: started.append(a.pkg))
    page.search.setText("tenacity")
    from PyQt6.QtTest import QTest
    for _ in range(40):
        QTest.qWait(50)
        if page.found_cards:
            break
    cards = {c.app.name: c for c in page.found_cards}
    assert set(cards) == {"tenacity", "libtenacity"}         # az OBS a válogatott listában már benne van
    assert page.found_box.isVisible() and cards["tenacity"].btn.text() == "Telepítés"
    cards["tenacity"].btn.click()
    assert started == ["tenacity"]
    QTest.qWait(100)
    assert not cards["libtenacity"].btn.isVisible()          # telepített csomag innen nem törölhető
    page.search.clear()
    assert page.found_cards == [] and not page.found_box.isVisible()
    page.close()
    page.deleteLater()


def test_programok_szelessege(app, tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    from PyQt6.QtWidgets import QMenu
    from kapocs.desktop import programablak as B
    settings = QSettings(str(tmp_path / "sz.ini"), QSettings.Format.IniFormat)
    screen = NS(geometry=lambda: QRect(0, 0, 3440, 1440), availableGeometry=lambda: QRect(0, 0, 3440, 1440))
    header = NS(height=lambda: 84, mapToGlobal=lambda p: p)
    resized = []
    window = NS(ctrl=NS(settings=settings), windowHandle=lambda: NS(screen=lambda: screen),
                home_page=NS(header_glass=header), _quick_windows=NS(resize_windows=resized.append))
    monkeypatch.setattr(B, "webcard_column", lambda w: None)
    assert B.quick_width(window) == 0 and B._quick_pane(window).x() == 1728
    menu = QMenu()
    B.fill_width_menu(menu, window)
    next(a for a in menu.actions() if a.text() == B.split_label(40)).trigger()
    assert B.quick_width(window) == 40
    pane = B._quick_pane(window)
    assert pane.x() == 3440 - 1376 + 8 and pane.right() == 3440 - 8 - 1 and resized == [pane]
    settings.setValue(B.QUICK_WIDTH_KEY, "hibás")
    assert B.quick_width(window) == 0


def test_solaar_es_openoffice(app, monkeypatch):
    from kapocs import programok as P
    monkeypatch.setattr(P, "installed_packages", lambda fam, pkgs: set())
    page = P.ProgramsPage(None, osr={"ID": "cachyos", "ID_LIKE": "arch"})
    page.show()
    cards = {c.app.key: c for c in page.cards}
    assert cards["solaar"].btn.text() == "Telepítés" and cards["solaar"].app.pkg == "solaar"
    opened = []
    monkeypatch.setattr(page, "open_store", lambda: opened.append(P.QApplication.clipboard().text()))
    office = cards["openoffice"]
    assert office.btn.text() == "Csomagtelepítő" and "AUR" in office.status.text() and not office.btn.isHidden()
    office.btn.click()
    assert opened == ["openoffice-bin"]
    page._on_checked({"openoffice-bin"})
    assert office.status.text() == "✓ Telepítve" and office.btn.isHidden()
    page.close()
    page.deleteLater()


def test_valtas_a_programok_kozott_mindenhonnan(app, tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    from PyQt6.QtWidgets import QHBoxLayout, QToolButton, QWidget
    from kapocs.desktop import programablak as B
    monkeypatch.setattr(B, "QDBusConnection", NS(
        sessionBus=lambda: NS(registerObject=lambda *a: True, baseService=lambda: ":1.5",
                              unregisterObject=lambda *a: None),
        RegisterOption=NS(ExportAllSlots=0)))
    ran, gone, forgot = [], [], []
    monkeypatch.setattr(B, "_run_script", lambda name, source: ran.append((name, source)) or True)
    monkeypatch.setattr(B, "_unload", gone.append)
    monkeypatch.setattr(B, "_forget_shortcut", forgot.append)
    settings = QSettings(str(tmp_path / "b.ini"), QSettings.Format.IniFormat)
    window = QWidget()
    window.ctrl = NS(locked=False, settings=settings)
    window.home_page = NS(header_layout=QHBoxLayout(window))
    manager = B.QuickWindows(window)
    monkeypatch.setattr(manager, "show_frame", lambda: None)
    try:
        manager.bind_shortcuts()
        manager.bind_shortcuts()                       # változatlanul nem fut újra
        assert len(ran) == 1 and '"Ctrl+Alt+PgDown"' in ran[0][1] and '"Ctrl+Alt+PgUp"' in ran[0][1]
        settings.setValue("desktop/quick_next", "Meta+N")
        settings.setValue("desktop/quick_previous", "")
        manager.bind_shortcuts()
        assert gone == [ran[0][0]] and len(forgot) == 2
        assert '"Meta+N"' in ran[1][1] and "KapocsElozoProgram" not in ran[1][1]
        manager.entries["a"] = {"item": {}, "id": "a", "button": QToolButton(manager.panel)}
        manager.windowEvent("shortcut", "next", "")     # egy programnál azt hozza előre
        assert manager.active == "a" and "workspace.activeWindow = window;" in ran[-1][1]
        manager.entries["b"] = {"item": {}, "id": "b", "button": QToolButton(manager.panel)}
        manager.windowEvent("shortcut", "next", "")
        assert manager.active == "b"
        manager.windowEvent("shortcut", "previous", "")
        assert manager.active == "a"
        window.ctrl.locked = True
        manager.windowEvent("shortcut", "next", "")
        assert manager.active == "a"                   # zárolva nem vált
    finally:
        app.removeEventFilter(manager)
        app.aboutToQuit.disconnect(manager.close)
        window.deleteLater()


def test_programok_beallitasai(shared_ctrl, app):
    from kapocs.beallitasok import SettingsDialog
    from PyQt6.QtGui import QKeySequence
    st = shared_ctrl.settings
    d = SettingsDialog(shared_ctrl, None, "general")
    try:
        assert d.quick_width.currentData() == 0
        assert d.quick_keys["desktop/quick_next"].keySequence() == QKeySequence("Ctrl+Alt+PgDown")
        d.quick_keys["desktop/quick_next"].setKeySequence(QKeySequence("Meta+N"))
        d.quick_width.setCurrentIndex(d.quick_width.findData(40))
        d.accept()
        assert st.value("desktop/quick_next") == "Meta+N" and int(st.value("desktop/quick_width")) == 40
    finally:
        for key in ("desktop/quick_next", "desktop/quick_previous", "desktop/quick_width"):
            st.remove(key)


def test_webkartyak_a_felso_sorban(ctrl_home, monkeypatch):
    from types import SimpleNamespace as NS
    from PyQt6.QtWidgets import QToolButton
    from kapocs.desktop import programablak as B
    home, app = ctrl_home
    window = home.ctrl.window
    monkeypatch.setattr(B, "QDBusConnection", NS(
        sessionBus=lambda: NS(registerObject=lambda *a: False, unregisterObject=lambda *a: None),
        RegisterOption=NS(ExportAllSlots=0)))
    ran = []
    monkeypatch.setattr(B, "_run_script", lambda name, source: ran.append(source) or True)
    monkeypatch.setattr(B, "_unload", lambda name: None)
    one = home.add_webcard("https://egy.example", "Egy")
    two = home.add_webcard("https://ketto.example", "Kettő")
    manager = B.QuickWindows(window)
    monkeypatch.setattr(manager, "show_frame", lambda: None)
    a, b = "web:" + one.data["id"], "web:" + two.data["id"]
    try:
        assert [x.text() for x in manager.web_buttons.values()][-2:] == ["Egy", "Kettő"]
        button = QToolButton(manager.panel)
        manager.row.addWidget(button)
        manager.entries["p"] = {"item": {}, "id": "77", "button": button}
        manager.web_buttons[b].click()
        assert manager.active == b and "window.minimized = true" in ran[-1] and '"77"' in ran[-1]
        manager.windowEvent("p", "active", "77")       # a félreállás közbeni jelzés nem viszi el
        assert manager.active == b
        manager.windowEvent("shortcut", "next", "")
        assert manager.active == "p" and "window.minimized = false" in ran[-1]
        manager.windowEvent("shortcut", "previous", "")
        assert manager.active == b and window.web_panel.selected == two.data["id"]
        home.remove_webcard(two.data["id"])
        assert b not in manager.web_buttons and a in manager.web_buttons and manager.active is None
    finally:
        for card in (one, two):
            home.remove_webcard(card.data["id"])
        app.removeEventFilter(manager)
        app.aboutToQuit.disconnect(manager.close)
        home.dash.changed.disconnect(manager.sync_web)
        home.web_title_changed.disconnect(manager.sync_web)
        manager.panel.hide()
        manager.panel.deleteLater()
        manager.deleteLater()
