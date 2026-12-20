"""Az Extrák adatvédelmi és megjelenítési próbái."""
from pathlib import Path
from tempfile import TemporaryDirectory

from PyQt6.QtCore import QSettings
from PyQt6.QtGui import QColor
from kapocs import extra_adatok as data
from kapocs import extrak


def test_profilok():
    with TemporaryDirectory() as folder:
        st = QSettings(folder + "/test.ini", QSettings.Format.IniFormat)
        assert len(extrak.NAMES) == 12
        assert not any(extrak.enabled(st, k) for k in extrak.NAMES)
        for key in ("lock/hash", "security/log", "web/pin", "cal/ics"):
            st.setValue(key, "titok")
        for value in range(25):
            st.setValue("glass/clear", value)
            data.remember(st, "history")
        items = data.profiles(st, "history")
        assert len(items) == 20 and "titok" not in str(items)
        data.restore(st, "history", next(iter(items)))
        assert st.value("glass/clear", type=int) == 5
        assert st.value("lock/hash") == "titok"
        for kind, key in (("themes", "glass/clear"), ("spaces", "home/layout")):
            st.setValue(key, "1")
            data.remember(st, kind, "Munka")
            st.setValue(key, "2")
            data.restore(st, kind, "Munka")
            assert st.value(key) == "1"


def test_szef():
    original = data.DATA_DIR
    try:
        with TemporaryDirectory() as folder:
            data.DATA_DIR = folder
            source = Path(folder) / "árvíz.txt"
            source.write_bytes(b"bizalmas dokumentum")
            pw = "teszt jelszo 123"
            path = data.seal(source, pw)
            assert path.stat().st_mode & 0o777 == 0o600
            raw = path.read_bytes()
            assert source.name.encode() not in raw and source.read_bytes() not in raw
            assert data.unseal(path, pw) == (source.name, source.read_bytes())
            for content, password in ((raw, "rossz"), (raw[:-1], pw), (raw[:10], pw)):
                path.write_bytes(content)
                try:
                    data.unseal(path, password)
                except ValueError:
                    continue
                raise AssertionError("A sérült mentést el kell utasítani.")
            try:
                data.write_new(source, b"masik")
            except FileExistsError:
                assert source.read_bytes() == b"bizalmas dokumentum"
            else:
                raise AssertionError("Meglévő fájl nem írható felül.")
    finally:
        data.DATA_DIR = original


def test_kontraszt():
    fill = QColor(255, 255, 255, 0)
    assert extrak.light_ink([(0, 0, 0)], fill)
    assert not extrak.light_ink([(255, 255, 255)], fill)
    assert fill.alpha() == 0


def test_veszleallas(app):
    from kapocs.web import WebCompanion, _WebServer
    from types import SimpleNamespace
    from threading import Lock, Event
    import socket
    web = WebCompanion(SimpleNamespace(), "/tmp")
    web.bridge.suspended = True
    assert web.try_pin("localhost", "000000", "Próba")[0] is None
    assert web.check_session("teszt") is None
    events, done = [], Event()
    web.bridge._run((lambda: events.append(1), [], done))
    assert done.is_set() and not events
    conn = SimpleNamespace(shutdown=lambda flag: events.append(flag), close=lambda: events.append("closed"))
    server = SimpleNamespace(_open_lock=Lock(), connections=[conn])
    _WebServer.disconnect_all(server)
    assert events == [socket.SHUT_RDWR, "closed"] and server.stopping


def test_lebego_gombok():
    # A közös főablak elnyelheti az offscreen egéreseményeket.
    # Saját Qt-folyamatban a próbaablak az egyetlen egércélpont.
    import os
    import subprocess
    import sys
    subprocess.run([sys.executable, "-B", "-c", "import runpy; runpy.run_path('tests/test_extrak.py', run_name='__main__')"],
                   cwd=Path(__file__).resolve().parents[1], check=True, timeout=30,
                   env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})


def _lebego_gombok(app):
    from types import SimpleNamespace
    from PyQt6.QtCore import QPoint, QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QPushButton, QWidget, QToolButton, QLineEdit

    with TemporaryDirectory() as folder:
        st = QSettings(folder + "/test.ini", QSettings.Format.IniFormat)
        st.setValue("extra/lift", True)
        st.setValue("extra/rim", True)
        window = QWidget()
        window.resize(400, 200)
        card = QWidget(window)
        card.setGeometry(10, 10, 200, 150)
        dash = SimpleNamespace(cards={"clean": (card, "Tisztítás")}, editing=False)
        window.home_page = SimpleNamespace(timer=QTimer(), clock_timer=QTimer(), dash=dash)
        ctrl = SimpleNamespace(window=window, settings=st, locked=False)
        extras = extrak.Extras(ctrl)
        clean = QPushButton("Tisztítás", card)
        send = QPushButton("Fájlok küldése", window)
        icon = QToolButton(window)
        icon.setGeometry(350, 5, 38, 38)
        field = QLineEdit(window)
        field.setGeometry(240, 110, 140, 32)
        clean.move(20, 40)
        send.move(240, 50)
        window.show()
        app.processEvents()
        original = card.geometry(), clean.geometry()
        QTest.mouseMove(card, QPoint(15, 15))
        QTest.mouseMove(clean)
        QTest.qWait(180)
        assert isinstance(clean.graphicsEffect(), extrak.ButtonLift)
        assert clean.graphicsEffect().progress == 1
        assert extras.glow is not None and extras.glow.parentWidget() is card
        assert original == (card.geometry(), clean.geometry())
        clicks = []
        clean.clicked.connect(lambda: clicks.append(True))
        QTest.mouseClick(clean, Qt.MouseButton.LeftButton)
        assert clicks == [True]
        QTest.mouseMove(send)
        assert clean.graphicsEffect() is None
        assert isinstance(send.graphicsEffect(), extrak.ButtonLift)
        assert extras.glow is None
        QTest.mouseMove(icon)
        QTest.qWait(170)
        assert icon.graphicsEffect().progress == 1
        assert extras.control_glow.parentWidget() is icon
        QTest.mouseMove(field)
        assert icon.graphicsEffect() is None
        assert extras.control_glow.parentWidget() is field
        assert field.graphicsEffect() is None
        st.setValue("extra/eco", True)
        extras.refresh()
        QTest.mouseMove(clean)
        assert extras.glow is extras.control_glow is None
        assert send.graphicsEffect() is clean.graphicsEffect() is None
        window.close()


if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    _lebego_gombok(QApplication([]))
