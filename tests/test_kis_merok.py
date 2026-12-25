"""Kis, lebegő mérők: méret, hely, mentés, húzás, beállítások és a kártya gombja."""
import json
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QPoint, QRect, QSize, Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtTest import QTest

from kapocs import kis_merok as km


@pytest.fixture
def minis(ctrl_home):
    home, _app = ctrl_home
    manager = home.minis
    yield manager
    for cid in list(manager.saved):
        manager.toggle(cid)
    manager.last.clear()
    manager.settings.remove(km.KEY)


def test_ket_es_fel_centi():
    screen = lambda dpi: SimpleNamespace(physicalDotsPerInch=lambda: dpi)
    assert km.side_px(screen(110), 2.5) == 108 and km.side_px(screen(110), 5.0) == 217
    assert km.side_px(screen(3), 2.5) == km.side_px(screen(96), 2.5) == 94              # hibás monitoradat


def test_szabad_hely_es_kepernyon_belul():
    size, taken = QSize(400, 300), []
    for _ in range(4):
        spot = km.free_spot(taken, 100, size)
        rect = QRect(spot, QSize(100, 100))
        assert QRect(QPoint(), size).contains(rect) and not any(rect.intersects(o) for o in taken)
        taken.append(rect)
    assert taken[0].topLeft() == QPoint(276, 64)
    assert km.clamp(QPoint(-50, 999), 100, size) == QPoint(0, 200)


def test_hibas_mentes_nem_baj():
    st = lambda text: SimpleNamespace(value=lambda *_: text)
    assert km.load(st("{hibás")) == {} and km.load(st("[1]")) == {}
    got = km.load(st(json.dumps({"cpu": {"level": 9, "cm": "x", "x": "1", "y": 2}, "net": 5,
                                 "gpu": {"level": 1, "cm": 3.5, "x": 10, "y": 20, "screen": "DP-1"}})))
    assert got == {"cpu": {"level": km.EVERYTHING, "cm": 2.5},
                   "gpu": {"level": 1, "cm": 3.5, "x": 10, "y": 20, "screen": "DP-1"}}


def test_kartya_gombja_teszi_ki_es_zarja_be(ctrl_home, minis):
    home, _app = ctrl_home
    try:
        home.set_editing(True)
        assert home.dash.overlays["weather"].mini_btn is None and home.dash.overlays["mem"].mini_btn is not None
        button = home.dash.overlays["cpu"].mini_btn
        button.click()
        window = minis.windows["cpu"]
        assert button.isChecked() and window.isVisible() and window.width() == window.height()
        assert window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint                 # alapból minden fölött
        assert minis.saved["cpu"]["level"] == km.EVERYTHING and "cpu" in km.load(minis.settings)
        button.click()
        assert not button.isChecked() and not minis.windows and not minis.timer.isActive()
        assert km.load(minis.settings) == {}
    finally:
        home.set_editing(False)


def test_ertekek_es_rajz(ctrl_home, minis, monkeypatch):
    home, _app = ctrl_home
    monkeypatch.setattr(minis.cpu, "sample", lambda: 37.4)
    monkeypatch.setattr(km, "cpu_temp", lambda: 57.0)
    monkeypatch.setattr(minis.net, "sample", lambda: (1_000_000, 50_000))
    minis.toggle("cpu")
    minis.toggle("net")
    minis.tick()
    minis.tick()
    cpu, net = minis.windows["cpu"], minis.windows["net"]
    assert (cpu.value, cpu.note) == ("37%", "57 °C") and list(cpu.lines[0])[-1] == 37.4 and not cpu.hot
    assert net.value == ("↓ 8 Mbps", "↑ 400 Kbps") and list(net.lines[1])[-1] == 50_000
    assert not QRect(cpu.spot, cpu.size()).intersects(QRect(net.spot, net.size()))
    for window in (cpu, net):
        picture = window.grab().toImage()
        assert picture.pixelColor(picture.width() // 2, picture.height() // 2).alpha() > 0


def test_memoria_kis_meroje(ctrl_home, minis, monkeypatch):
    gb, state = 1024 ** 3, {}
    monkeypatch.setattr(km, "memory", lambda: state["now"])
    state["now"] = (64 * gb, 16 * gb, 8 * gb)
    minis.toggle("mem")
    minis.tick()
    window = minis.windows["mem"]
    assert (window.title, window.value, window.note, window.hot) == ("RAM", "25%", "16,0 / 64,0 GB", False)
    assert list(window.lines[0])[-1] == 25 and not window.lines[1] and window.bar is None        # görbe, nem csík
    state["now"] = (64 * gb, 60 * gb, gb)
    minis.tick()
    assert window.value == "94%" and window.hot
    state["now"] = (2048 * gb, 16 * gb, gb)                                             # eltérő mértékegység
    minis.tick()
    assert window.note == "16,0 GB / 2,0 TB"
    state["now"] = (0, 0, 0)                                                            # nem olvasható: marad az előző
    minis.tick()
    assert window.note == "16,0 GB / 2,0 TB"
    window.grab()


def test_atallitas_megtartja_az_erteket_es_nem_takar(ctrl_home, minis, monkeypatch):
    monkeypatch.setattr(minis.cpu, "sample", lambda: 12.0)
    minis.toggle("cpu")
    minis.toggle("net")
    minis.tick()
    small = minis.windows["cpu"].width()
    minis.set_option("cpu", cm=5.0)
    cpu, net = minis.windows["cpu"], minis.windows["net"]
    assert cpu.width() > 1.8 * small and cpu.value == "12%"
    assert not QRect(cpu.spot, cpu.size()).intersects(QRect(net.spot, net.size()))
    minis.set_option("cpu", level=km.DESKTOP)
    assert not minis.windows["cpu"].windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert km.load(minis.settings)["cpu"]["level"] == km.DESKTOP


def test_huzas_utan_megjegyzi_a_helyet(ctrl_home, minis):
    minis.toggle("cpu")
    window = minis.windows["cpu"]
    start, left = QPoint(window.spot), Qt.MouseButton.LeftButton
    QTest.mousePress(window, left, pos=QPoint(20, 20))
    QTest.mouseMove(window, QPoint(-180, 220))
    assert window.ghost is not None and window.spot == start                            # maga a mérő a végéig marad
    QTest.mouseMove(window, QPoint(-280, 320))
    QTest.mouseRelease(window, left, pos=QPoint(-280, 320))
    assert window.ghost is None and window.spot == start + QPoint(-300, 300)
    saved = km.load(minis.settings)["cpu"]
    assert (saved["x"], saved["y"]) == (window.spot.x(), window.spot.y())
    assert saved["screen"] == QGuiApplication.primaryScreen().name()
    minis.rebuild()                                                                     # képernyőváltás után is ott lesz
    assert minis.windows["cpu"].spot == QPoint(saved["x"], saved["y"])


def test_masik_merohoz_igazodik(ctrl_home, minis):
    minis.toggle("cpu")
    minis.toggle("net")
    cpu, net = minis.windows["cpu"], minis.windows["net"]
    minis.moved(cpu, QPoint(300, 300))
    beside = QPoint(300 + cpu.width() + km.GAP, 300)
    assert minis.fit(net, beside + QPoint(5, 4)) == beside
    assert minis.fit(net, beside + QPoint(5, 4), snap=False) == beside + QPoint(5, 4)


def test_kihuzott_meghajto_meroje_visszajon(ctrl_home, minis, monkeypatch):
    home, _app = ctrl_home
    from PyQt6.QtWidgets import QLabel
    card = SimpleNamespace(drive=SimpleNamespace(label="Samsung", usable=True), pct=91.0,
                           free=QLabel("83,1 GB szabad / 915 GB"), refresh=lambda temps: None)
    cards = {"próba": card}
    monkeypatch.setattr(home, "_disk_by_key", cards)
    monkeypatch.setattr(home, "rebuild_disks", lambda force=False: None)
    minis.toggle("disk:próba")
    minis.tick()
    window = minis.windows["disk:próba"]
    assert (window.title, window.value, window.note, window.bar, window.hot) == (
        "Samsung", "91%", "83,1 GB szabad", 91.0, True)
    window.grab()
    cards.clear()
    minis.tick()
    assert not minis.windows and minis.has("disk:próba") and minis.timer.isActive()
    cards["próba"] = card
    minis.tick()
    assert "disk:próba" in minis.windows


def test_asztali_modban_a_kapocs_ablakaban_van(ctrl_home, minis, monkeypatch):
    """Az „asztalon” beállítás asztali módban a Kapocs ablakába teszi, így kattintásra sem kerül alá."""
    window = minis.ctrl.window
    size = window.size()
    try:
        monkeypatch.setattr(minis.ctrl, "desktop_area", "szabad", raising=False)
        window.resize(window.screen().geometry().size())
        minis.toggle("cpu")
        assert minis.windows["cpu"].isWindow()
        minis.set_option("cpu", level=km.DESKTOP)
        meter = minis.windows["cpu"]
        assert not meter.isWindow() and meter.parentWidget() is window and meter.pos() == meter.spot
        minis.moved(meter, QPoint(40, 50))
        assert meter.pos() == QPoint(40, 50)
    finally:
        minis.toggle("cpu")
        window.resize(size)
