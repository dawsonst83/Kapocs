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
