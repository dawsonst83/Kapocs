"""A telepített asztali indító és a korábbi elrendezések átvétele."""

from types import SimpleNamespace

import pytest

from kapocs import kezdolap, kezdolap_racs
from kapocs.desktop import configure_desktop_cards, desktop_arguments, saved_desktop_area
from kapocs.desktop.szabad_racs import DesktopDashboard
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QLabel


@pytest.mark.parametrize("area", ["teljes", "bal", "jobb", "alul", "szabad"])
def test_desktop_arguments_preserve_other_arguments(area):
    assert desktop_arguments([f"--desktop={area}", "--hidden"]) == (area, ["--hidden"])
    assert desktop_arguments(["--desktop"]) == ("szabad", [])
    assert desktop_arguments(["--window", "--hidden"]) == (None, ["--hidden"])
    assert desktop_arguments(["--send-nearby", "test"]) == (None, ["--send-nearby", "test"])


def test_invalid_desktop_area():
    with pytest.raises(ValueError):
        desktop_arguments(["--desktop=unknown"])


def test_desktop_layout_migrates_width_but_preserves_position(app, tmp_path, monkeypatch):
    old_values = (kezdolap.COLS, kezdolap_racs.COLS, kezdolap_racs.SIZES, kezdolap_racs.SNAP)
    settings = QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat)
    settings.setValue("home/layout", '{"order":["mem"],"span":{"mem":3},"height":{"mem":148}}')
    settings.setValue("home/desktop_card_positions", '{"mem":[84,100]}')
    monkeypatch.setattr("PyQt6.QtCore.QSettings", lambda *_: settings)
    dashboard = DesktopDashboard(settings, {"mem": (QLabel("Memória"), "Memória")}, {"mem": 3})
    try:
        configure_desktop_cards(SimpleNamespace(dash=dashboard, home_scroll=None), 3440)
        assert kezdolap_racs.COLS == 48
        assert dashboard.positions["mem"] == (84, 100)
        assert dashboard.layout_data["span"]["mem"] == 12
        assert dashboard.height_of("mem") == 148
        assert settings.value("home/layout_columns", type=int) == 48
    finally:
        kezdolap.COLS, kezdolap_racs.COLS, kezdolap_racs.SIZES, kezdolap_racs.SNAP = old_values


def test_update_check_runs_only_at_startup(shared_ctrl):
    """Futás közben semmi nem kérdezi a GitHubot: nincs ismétlődő időzítő, csak az indításkori egyszeri."""
    import inspect
    from kapocs import main
    source = inspect.getsource(main)
    assert not hasattr(shared_ctrl, "peek_timer")
    assert source.count("self.peek_update") == 1 and "QTimer.singleShot(10000, self.peek_update)" in source


def test_disabled_startup_check():
    from unittest.mock import Mock
    from kapocs.main import Controller
    ctrl = Mock(restart_pending=False)
    ctrl.updater.busy = False
    ctrl.opt.return_value = False
    Controller.peek_update(ctrl)
    ctrl.opt.assert_called_once_with("auto_update", True)
    ctrl.updater.check.assert_not_called()
    ctrl.opt.return_value = True
    Controller.peek_update(ctrl)
    ctrl.updater.check.assert_called_once_with(install=False)


def test_saved_desktop_area_preferred_over_full(monkeypatch, tmp_path):
    def profile(_program, name):
        return QSettings(str(tmp_path / (name + ".ini")), QSettings.Format.IniFormat)

    monkeypatch.setattr("PyQt6.QtCore.QSettings", profile)
    assert saved_desktop_area() is None
    profile("kapocs", "kapocs-desktop-preview").setValue("home/layout", '{"order":["mem"]}')
    assert saved_desktop_area() == "teljes"
    profile("kapocs", "kapocs-desktop-preview-szabad").setValue("home/desktop_card_positions", '{"mem":[84,100]}')
    assert saved_desktop_area() == "szabad"


@pytest.mark.parametrize("width,height,free_position", [(3440, 1440, True), (1920, 1080, False)])
def test_initial_desktop_layout_preserves_existing_edits(app, tmp_path, monkeypatch, width, height, free_position):
    original_globals = kezdolap.COLS, kezdolap_racs.COLS, kezdolap_racs.SIZES, kezdolap_racs.SNAP
    settings = QSettings(str(tmp_path / "new-desktop.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr("PyQt6.QtCore.QSettings", lambda *_: settings)
    keys = ("weather", "calendar", "mem", "disk:/", "disk:/demo/a")

    def page():
        cards = {key: (QLabel(key), key) for key in keys}
        dash = DesktopDashboard(settings, cards, dict.fromkeys(keys, 3))
        return SimpleNamespace(dash=dash, home_scroll=None)

    try:
        initial = page()
        configure_desktop_cards(initial, width, "szabad", height)
        assert initial.dash.layout_data["order"][:2] == ["weather", "calendar"]
        assert initial.dash.height_of("disk:/") == 214
        assert initial.dash.height_of("disk:/demo/a") == 152
        if free_position:
            assert initial.dash.positions["calendar"] == (636, 0)
            assert "disk:/demo/a" not in initial.dash.layout_data["hidden"]
            assert initial.dash.positions["disk:/demo/a"] == (639, 794)
        else:
            assert initial.dash.positions == {}

        settings.setValue("home/desktop_card_positions", '{"calendar":[88,77]}')
        settings.sync()
        reopened = page()
        configure_desktop_cards(reopened, width, "szabad", height)
        assert reopened.dash.positions == {"calendar": (88, 77)}
    finally:
        kezdolap.COLS, kezdolap_racs.COLS, kezdolap_racs.SIZES, kezdolap_racs.SNAP = original_globals


def test_ultrawide_pages_use_left_half(app):
    from PyQt6.QtCore import QPoint, QRect
    from PyQt6.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QScrollArea, QWidget
    from kapocs.desktop import configure_desktop_presentation
    from kapocs.desktop.asztali_uveg import TransparentDesktopCentral

    window = QWidget()
    window.resize(3440, 1440)
    window.central = TransparentDesktopCentral(window)
    window.central.resize(window.size())
    row = QHBoxLayout(window.central)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    side = window.side = QWidget(window.central)
    side.setFixedWidth(54)
    window.side_space = QWidget()
    window.side_space.setFixedWidth(54)
    row.addWidget(window.side_space)
    window.stack = QStackedWidget()
    row.addWidget(window.stack, 1)
    window.home_page = QWidget()
    home_layout = QVBoxLayout(window.home_page)
    window.home_page.home_scroll = QScrollArea()
    home_layout.addWidget(window.home_page.home_scroll)
    body = QWidget()
    window.home_page.home_scroll.setWidget(body)
    window.home_page.home_body_layout = QVBoxLayout(body)
    window.home_page.home_body_layout.setContentsMargins(26, 0, 26, 0)
    header = window.home_page.header_glass = QWidget()
    header.setFixedHeight(64)
    window.home_page.home_body_layout.addWidget(header)
    detail = QWidget()
    window.stack.addWidget(window.home_page)
    window.stack.addWidget(detail)
    window.ctrl = SimpleNamespace(locked=False, opt=lambda _key, default: default)
    geometry = QRect(0, 0, 3440, 1440)
    masks = []
    handle = SimpleNamespace(screen=lambda: SimpleNamespace(geometry=lambda: geometry), setMask=masks.append)
    timer = configure_desktop_presentation(window, handle, "teljes")

    window.stack.setCurrentWidget(detail)
    window.show()
    app.processEvents()
    assert window.stack.parentWidget().geometry() == QRect(58, 80, 1662, 1352)
    assert window.stack.geometry() == QRect(8, 8, 1646, 1336)
    assert "desktopPageFrame" in window.stack.parentWidget().styleSheet()
    assert header.isVisible() and header.width() > window.stack.width()
    from PyQt6.QtTest import QTest

    def settled(boundary):                                   # lassú gépen az elrendezés időzítője később jut szóhoz
        QTest.qWait(280)
        for _ in range(200):
            if window.central.page_boundary == boundary:
                break
            QTest.qWait(50)
        app.processEvents()
        return window.central.page_boundary == boundary
    assert settled(1720)
    assert masks[-1].contains(header.mapTo(window, header.rect().bottomRight()))
    # túl széles tartalomnál se nőjön az ablak: a fejléc eddig negyedmásodpercenként jobbra csúszott
    wide = QWidget()
    wide.setMinimumWidth(1900)
    QVBoxLayout(detail).addWidget(wide)
    QTest.qWait(900)
    assert window.width() == 3440 and window.stack.parentWidget().geometry() == QRect(58, 80, 1662, 1352)
    detail.layout().removeWidget(wide)
    wide.setParent(None)
    # választott háttérrel mindkét fél egyforma, a jobb fele mégis átkattintható
    window.central.configure(True, "theme")
    assert settled(None)
    shot = window.central.grab().toImage()
    assert shot.pixelColor(3300, 1300).alpha() == 255 and shot.pixelColor(1705, 1300).alpha() == 255
    assert not masks[-1].contains(window.rect().center() + QPoint(900, 300))
    window.central.configure(False)
    assert settled(1720)
    side.setFixedWidth(230)
    window.sync_desktop_sidebar_overlay()
    app.processEvents()
    frame = window.stack.parentWidget()
    assert frame.geometry() == QRect(58, 80, 1662, 1352)
    # a sáv üvege 4 képponttal a széle előtt véget ér: az oldal pontosan ott kezdődjön, csík nélkül
    assert frame.mask().boundingRect() == QRect(168, 0, 1494, 1352)
    # átlátszó üvegnél az oldal is látszik a sáv mögött, a webnézet viszont nem rajzolhat alá
    from PyQt6.QtGui import QColor
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from kapocs import common
    old = common.crystal()
    try:
        common.set_crystal(1.0, False, QColor(255, 255, 255, 120))
        window.sync_desktop_sidebar_overlay()
        assert frame.mask().isEmpty()
        view = QWebEngineView(detail)
        window.sync_desktop_sidebar_overlay()
        assert frame.mask().isEmpty() != view.isVisibleTo(detail)
        view.show()
        window.sync_desktop_sidebar_overlay()
        assert not frame.mask().isEmpty()
    finally:
        common.set_crystal(**old)
    side.setFixedWidth(54)
    window.sync_desktop_sidebar_overlay()
    assert frame.mask().isEmpty()

    window.stack.setCurrentWidget(window.home_page)
    row.activate()
    assert window.stack.width() == 3386
    assert not window.stack.parentWidget().styleSheet()
    assert header.isVisible()
    assert masks[-1].isEmpty()
    timer.stop()
    del window.sync_desktop_sidebar_overlay
    from PyQt6.QtCore import QCoreApplication, QEvent
    window.close()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize("pct", (25, 40, 50, 65))
def test_webkartya_es_programablak_kozos_osztasvonala(app, pct):
    """A bal oldali oldal ne lógjon a megnyitott program alá, ha mellette webkártya is van."""
    from PyQt6.QtCore import QRect
    from PyQt6.QtWidgets import QFrame, QHBoxLayout, QWidget
    from kapocs.common import GAP
    from kapocs.desktop.programablak import right_pane
    from kapocs.webpanel import WebPanel, split_line
    central = QWidget()
    central.resize(2576, 1078)
    outer = QHBoxLayout(central)
    outer.setContentsMargins(58, 0, 0, 0)                    # a bal sáv helye
    row = QHBoxLayout()
    row.setSpacing(0)
    row.setContentsMargins(4, 0, GAP, GAP)
    outer.addLayout(row)
    page, panel = QFrame(), QFrame()
    row.addWidget(page, 1)
    row.addWidget(panel, 1)
    panel.owner = SimpleNamespace(central=central, desktop_content_row=row, desktop_page_frame=page)
    central.show()
    app.processEvents()
    WebPanel._apply_split_ratio(panel, SimpleNamespace(data={"panel_pct": pct}))
    app.processEvents()
    pane = right_pane(QRect(0, 0, 2576, 1078), 80, split_x=split_line(2576, pct), gap=GAP)
    assert abs(page.geometry().right() + 1 + GAP - pane.x()) <= 1      # köztük pontosan egy hézag
    assert abs(panel.geometry().right() - pane.right()) <= 1
    central.close()


def test_wifi_card_shows_connection_details(app, tmp_path):
    from kapocs.kezdolap_halozat import NetworkCard, parse_wifi_link, parse_wifi_ssid

    output = "Connected\n\tSSID: Test <network>\n\tfreq: 5500\n\tsignal: -62 dBm\n"
    settings = QSettings(str(tmp_path / "wifi.ini"), QSettings.Format.IniFormat)
    card = NetworkCard(settings)
    card._show_wifi_link(*parse_wifi_link(output), ssid=parse_wifi_ssid(output))
    assert card.wifi_ssid.text() == "Test <network>"
    assert card.wifi_signal.toolTip() == "-62 dBm"
    assert card.wifi_frequency.text() == "5,50 GHz"
    card._show_wifi_link(None, None)
    assert card.wifi_ssid.text() == card.wifi_signal.text() == card.wifi_frequency.text() == "–"


def test_webcard_keeps_gap_next_to_positioned_cards(app, tmp_path):
    from PyQt6.QtCore import QRect

    settings = QSettings(str(tmp_path / "cards.ini"), QSettings.Format.IniFormat)
    disk = QLabel("Meghajtó")
    web = QLabel("Weblap")
    disk.setFixedSize(200, 150)
    web.setFixedSize(400, 400)
    dashboard = DesktopDashboard(settings, {"disk:test": (disk, "Meghajtó"), "web-test": (web, "Weblap")},
                                 {"disk:test": 3, "web-test": 6})
    dashboard.resize(640, 480)
    dashboard.viewport_height = 480
    dashboard.positions = {"disk:test": (0, 0), "web-test": (198, 0)}
    dashboard.place(640)
    dashboard.grid.setGeometry(QRect(0, 0, 640, 480))

    assert disk.x() == 0
    assert web.x() == disk.width() + dashboard.grid.spacing()
    assert web.y() == 0
    assert dashboard.positions["web-test"] == (198, 0)


def test_webcard_can_move_below_when_no_gap_is_wide_enough():
    from PyQt6.QtCore import QPoint, QRect
    from kapocs.desktop.szabad_racs import free_card_position

    target = QRect(0, 0, 500, 300)
    occupied = [QRect(0, 0, 500, 450)]
    assert free_card_position(target, occupied, QRect(0, 0, 500, 600), 14) == QPoint(0, 464)



def test_cooling_keeps_the_openrgb_buttons_clear(app, tmp_path):
    from PyQt6.QtCore import QRect

    settings = QSettings(str(tmp_path / "cards.ini"), QSettings.Format.IniFormat)
    rgb, cooling = QLabel("OpenRGB"), QLabel("Hűtés")
    rgb.setFixedSize(330, 246)
    cooling.setFixedSize(330, 210)
    dashboard = DesktopDashboard(settings, {"openrgb": (rgb, "OpenRGB"), "cooling": (cooling, "Hűtés")},
                                 {"openrgb": 4, "cooling": 4})
    dashboard.resize(1160, 620)
    dashboard.viewport_height = 620
    dashboard.positions = {"openrgb": (160, 43), "cooling": (152, 255)}
    dashboard.place(1160)
    dashboard.grid.setGeometry(QRect(0, 0, 1160, 620))

    assert rgb.y() == 43
    assert cooling.y() == rgb.y() + rgb.height() + dashboard.grid.spacing()
    assert cooling.x() == 152


def test_signed_update_rejects_modified_archive(tmp_path, monkeypatch):
    import shutil
    import subprocess
    from kapocs import frissites

    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("OpenSSL nem érhető el")
    key = tmp_path / "private.pem"
    public = tmp_path / "update-public.pem"
    payload = tmp_path / "package.tar.gz"
    signature = tmp_path / "package.sig"
    payload.write_bytes(b"Kapocs test archive")
    subprocess.run([openssl, "genpkey", "-algorithm", "ED25519", "-out", str(key)], check=True)
    subprocess.run([openssl, "pkey", "-in", str(key), "-pubout", "-out", str(public)], check=True)
    subprocess.run([openssl, "pkeyutl", "-sign", "-inkey", str(key), "-rawin", "-in", str(payload),
                    "-out", str(signature)], check=True)
    monkeypatch.setattr(frissites, "PKG_DIR", str(tmp_path))
    monkeypatch.setattr(frissites, "_get", lambda url, **_: (signature if url.endswith(".sig") else payload).read_bytes())
    assert frissites._signed_release("3.0.4") == payload.read_bytes()
    payload.write_bytes(b"Changed archive")
    with pytest.raises(ValueError, match="aláírása"):
        frissites._signed_release("3.0.4")


def test_new_version_button_displays_available_version(app):
    from PyQt6.QtWidgets import QPushButton

    button = QPushButton()
    home = SimpleNamespace(app_upd=button, upd=QPushButton(), app_version="3.0.6",
                           updates=[], upd_err=False, ctrl=SimpleNamespace(opt=lambda _key, default: default))
    kezdolap.HomePage._place_app_update(home)
    assert not button.isHidden()
    assert button.text() == "Frissítés · 3.0.6"

    home.app_version = None
    kezdolap.HomePage._place_app_update(home)
    assert button.isHidden()


def test_quick_launch_places_windows_in_the_usable_right_pane():
    from PyQt6.QtCore import QRect
    from kapocs.desktop.programablak import right_pane

    available = QRect(2560, 40, 3440, 1380)
    assert right_pane(available, 115) == QRect(4290, 125, 1700, 1285)
    assert right_pane(QRect(2620, 40, 3380, 1380), 115, split_x=4280) == QRect(4290, 125, 1700, 1285)
    assert right_pane(available, 0).y() == 50



def test_system_uptime(tmp_path):
    from kapocs.rendszer import fmt_uptime, system_uptime

    uptime = tmp_path / "uptime"
    uptime.write_text("90062.5 0.1")
    assert fmt_uptime(system_uptime(uptime)) == "1 nap · 01:01"


def test_desktop_resume_restores_home_and_respects_lock(app, monkeypatch):
    from PyQt6.QtWidgets import QWidget
    from kapocs.desktop import ebredes

    monkeypatch.setattr(ebredes, "QDBusConnection", None)
    window = QWidget()
    window.central = QWidget(window)
    window.home_index = 7
    window.ctrl = SimpleNamespace(locked=False, quitting=False)
    selections = []
    window.select = selections.append
    watcher = ebredes.DesktopResumeWatcher(window)

    watcher.prepare_for_sleep(True)
    watcher.prepare_for_sleep(False)
    assert not watcher.restore_timer.isActive()

    window.show()
    watcher.prepare_for_sleep(True)
    window.hide()
    watcher.prepare_for_sleep(False)
    assert watcher.restore_timer.isActive()
    watcher.restore_timer.stop()
    watcher.restore()
    assert window.isVisible() and selections == [7]

    window.ctrl.locked = True
    watcher.prepare_for_sleep(True)
    watcher.restore()
    assert selections == [7]
    window.close()


def test_webcard_horizontal_resize_reaches_edge_without_moving(app, tmp_path):
    from PyQt6.QtCore import QPoint, QRect
    from kapocs.desktop.szabad_racs import DesktopDashboard, DesktopEditOverlay

    settings = QSettings(str(tmp_path / "web-width.ini"), QSettings.Format.IniFormat)
    disk, web = QLabel("Disk"), QLabel("Web")
    disk.setFixedSize(180, 100)
    web.setMinimumSize(120, 100)
    dash = DesktopDashboard(settings, {"disk:test": (disk, "Disk"), "web-test": (web, "Web")},
                            {"disk:test": 10, "web-test": 14})
    dash.resize(640, 480)
    dash.positions = {"disk:test": (0, 0), "web-test": (194, 0)}
    dash.place(640)
    dash.grid.setGeometry(QRect(0, 0, 640, 480))
    anchor = web.pos()
    overlay = DesktopEditOverlay(web, "web-test", "Web", dash)
    overlay.resize_axes = (True, False)
    overlay.resize_origin = QPoint(0, 0)
    position = QPoint(640, 0)
    preview = overlay._preview_geometry(position)
    assert preview.topLeft() == anchor
    assert preview.right() == 639
    overlay._commit_resize(position)

    dash.load_positions()
    dash.place(640)
    dash.grid.setGeometry(QRect(0, 0, 640, 480))
    assert web.pos() == anchor
    assert web.geometry().right() == 639


def test_quick_windows_callback_is_exported_on_kwin_interface():
    from kapocs.desktop.programablak import QuickWindows, QUICK_WINDOWS_INTERFACE

    meta = QuickWindows.staticMetaObject
    exported_interface = meta.indexOfClassInfo("D-Bus Interface")
    assert exported_interface >= 0
    assert meta.classInfo(exported_interface).value() == QUICK_WINDOWS_INTERFACE
    assert meta.indexOfSlot(b"windowEvent(QString,QString,QString)") >= 0


def test_quick_window_shortcuts_take_priority_over_tabs_inside_kapocs(app, monkeypatch):
    from types import SimpleNamespace
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QHBoxLayout, QLabel, QTabWidget, QToolButton, QWidget
    from kapocs.desktop import programablak

    monkeypatch.setattr(programablak, "QDBusConnection", SimpleNamespace(
        sessionBus=lambda: SimpleNamespace(registerObject=lambda *args: False),
        RegisterOption=SimpleNamespace(ExportAllSlots=0),
    ))
    kapocs = QWidget()
    tabs = QTabWidget(kapocs)
    tabs.addTab(QLabel(), "Első")
    tabs.addTab(QLabel(), "Második")
    kapocs.ctrl = SimpleNamespace(locked=False)
    kapocs.home_page = SimpleNamespace(header_layout=QHBoxLayout(kapocs))
    kapocs.home_page.header_layout.addWidget(tabs)
    manager = programablak.QuickWindows(kapocs)
    for token in ("first", "second", "third"):
        manager.entries[token] = {"id": token, "button": QToolButton(manager.panel)}
        manager.row.addWidget(manager.entries[token]["button"])
    manager.active = "first"
    switched = []
    monkeypatch.setattr(programablak, "_unload", lambda name: None)

    def run_script(name, source):
        switched.append(source)
        return True

    monkeypatch.setattr(programablak, "_run_script", run_script)
    try:
        QTest.keyClick(tabs, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
        assert manager.active == "second"
        QTest.keyClick(tabs, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
        assert manager.active == "third"
        QTest.keyClick(tabs, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
        assert manager.active == "first"
        QTest.keyClick(tabs, Qt.Key.Key_Backtab,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        assert manager.active == "third"
        assert len(switched) == 4
        assert all("workspace.raiseWindow(window);" in source for source in switched)
        assert tabs.currentIndex() == 0
        QTest.keyClick(QLabel(), Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
        assert len(switched) == 4
        manager.activate("first")
        assert "workspace.activeWindow = window;" in switched[-1]
    finally:
        app.removeEventFilter(manager)
        app.aboutToQuit.disconnect(manager.close)


@pytest.mark.parametrize("drives,clean_y", [(0, 794), (1, 954), (2, 1119)])
def test_kezdoelrendezes_es_alaphelyzet(app, tmp_path, drives, clean_y):
    """Az első indítás és az Alaphelyzet gomb ugyanazt az átfedés nélküli elrendezést adja."""
    import json
    from pathlib import Path
    from kapocs import desktop
    from kapocs.desktop.default_layout import apply_initial_layout
    from kapocs.desktop.szabad_racs import fit_grid_to_width

    preset = json.loads((Path(desktop.__file__).parent / "default-layout.json").read_text(encoding="utf-8"))
    assert not [k for k in preset["order"] if k.startswith(("web-", "disk:"))]        # személyes kártya nincs benne
    original = kezdolap.COLS, kezdolap_racs.COLS, kezdolap_racs.SIZES, kezdolap_racs.SNAP
    try:
        settings = QSettings(str(tmp_path / "uj.ini"), QSettings.Format.IniFormat)
        cards = {key: (QLabel(key), key) for key in preset["order"] if "drive" not in key}
        cards["disk:/"] = (QLabel("rendszer"), "rendszer")
        for i in range(drives):
            cards[f"disk:/demo/{i}"] = (QLabel("teszt"), "teszt")
        dash = DesktopDashboard(settings, cards, {key: 3 for key in cards})
        columns = fit_grid_to_width(dash, 3440)
        dash.initial = lambda: apply_initial_layout(dash, settings, columns, 3440, 1440)
        dash.initial()
        dash.load_positions()
        dash.resize(3374, 1330)
        dash.show()
        dash.place(3374)
        app.processEvents()

        def shape():
            return {key: cards[key][0].geometry().getRect() for key in dash.visible_ids()}
        first = shape()
        expected = {key: pos for key, pos in preset["positions"].items() if key in cards}
        expected["clean"] = [639, clean_y]
        for i in range(drives):
            expected[f"disk:/demo/{i}"] = [639, (794, 954)[i]]
        assert set(first) == set(expected) and "disk:/" in dash.layout_data["hidden"]
        assert all(list(first[key][:2]) == expected[key] for key in first)
        assert "clean" in dash.pinned
        boxes = [cards[key][0].geometry() for key in first]
        assert not any(a.intersects(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
        dash.positions["weather"] = (1700, 600)
        dash.layout_data["hidden"].append("cpu")
        dash.save_positions()
        dash._store()
        dash.reset()
        dash.place(3374)
        dash.grid.activate()
        app.processEvents()
        assert shape() == first
        dash.close()
    finally:
        kezdolap.COLS, kezdolap_racs.COLS, kezdolap_racs.SIZES, kezdolap_racs.SNAP = original


def test_szunetnel_is_jar_az_ora(ctrl_home, tmp_path):
    """A háttér szüneteltetése a gépadatokat megállítja, az órát nem."""
    import time
    from kapocs.desktop import add_pause_button
    page, app = ctrl_home
    icons = page._hdr_icons
    button = add_pause_button(page, tmp_path / "futas", live_page=True)
    try:
        button.click()
        assert not page.timer.isActive()
        assert page.clock_timer.isActive() and page.clock_timer.remainingTime() <= 60020
        page.date.setText("régi")
        page.clock_timer.start(1)                               # percváltás
        end = time.monotonic() + 4
        while page.date.text() == "régi" and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
        assert "hét" in page.date.text() and page.clock_timer.isActive()
        button.click()
        assert page.timer.isActive()
    finally:
        page._hdr_icons = icons                                 # a Kezdőlap közös: ne maradjon benne a törölt gomb
        button.parentWidget() and button.hide()
        button.deleteLater()


def test_right_slide(app, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from PyQt6.QtCore import QRect, QSettings
    from PyQt6.QtQml import QJSEngine
    from kapocs.desktop import programablak as mod

    settings = QSettings(str(tmp_path / "slide.ini"), QSettings.Format.IniFormat)
    pane = QRect(800, 100, 800, 720)
    d = mod.FRAME
    manager = SimpleNamespace(window=SimpleNamespace(ctrl=SimpleNamespace(settings=settings, locked=False)),
                              frame_pane=pane.adjusted(-d, -d, d, d))
    scripts = []
    monkeypatch.setattr(mod, "_run_script", lambda name, script: scripts.append(script))
    mod.QuickWindows.slide_from_right(manager, "second")
    settings.setValue("glass/reduced", True)
    mod.QuickWindows.slide_from_right(manager, "first")
    script, = scripts
    engine = QJSEngine()
    result = engine.evaluate("""
        var clock=0, tick;
        Date.now = function(){return clock;};
        function QTimer(){this.timeout={connect:function(cb){tick=cb;}};
            this.start=function(){}; this.stop=function(){};}
        var w={internalId:'second',moveable:true,output:{geometry:{y:0}},
               frameGeometry:{x:800,y:100,width:800,height:720}};
        // A Qt élő geometriaobjektumot is visszaadhat.
        var rect=w.frameGeometry;
        Object.defineProperty(w, "frameGeometry", {
            get:function(){return rect;},
            set:function(next){Object.assign(rect,next);}
        });
        var workspace={windowList:function(){return [w];}};
    """ + script)
    assert not result.isError(), result.toString()
    from kapocs.oldalvaltas import TAB_SLIDE_MS, smooth
    assert 0 < TAB_SLIDE_MS <= 200
    assert engine.evaluate("w.frameGeometry.x").toInt() == 1600
    for ms in sorted({*range(16, TAB_SLIDE_MS, 16), TAB_SLIDE_MS // 2, TAB_SLIDE_MS}):
        current = engine.evaluate(f"clock={ms}; tick(); w.frameGeometry.x").toInt()
        assert engine.evaluate("w.frameGeometry.y").toInt() == 100
        assert abs(current - (800 + 800 * (1 - smooth(ms / TAB_SLIDE_MS)))) <= 0.51
    assert current == 800
    # Új váltás, az ablakkezelő közben levágja az eltolást.
    result = engine.evaluate("(function() {" + script + "})();")
    assert not result.isError(), result.toString()
    engine.evaluate("clock=600; w.frameGeometry.x=1200; tick()")
    assert engine.evaluate("w.frameGeometry.y").toInt() == 100
    assert engine.evaluate("w.frameGeometry.x").toInt() == 800
    # A jobb oldali kijelző előtt csak 12 képpont szabad hely van.
    engine.evaluate("workspace.screens=[{geometry:{x:1612,y:0,width:1920,height:1080}}]")
    result = engine.evaluate("(function() {" + script + "})();")
    assert not result.isError(), result.toString()
    assert engine.evaluate("w.frameGeometry.x").toInt() == 812
    assert engine.evaluate("clock=1140; tick(); w.frameGeometry.x").toInt() == 800
    engine.evaluate("workspace.screens[0].geometry.x=1600")
    result = engine.evaluate("(function() {" + script + "})();")
    assert not result.isError(), result.toString()
    assert engine.evaluate("w.frameGeometry.x").toInt() == 800
