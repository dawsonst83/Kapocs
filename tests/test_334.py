"""A helyi biztonsági központ és a vírusvizsgálat próbái."""
import gc
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QSettings, QUrl
from PyQt6.QtNetwork import QLocalServer
from PyQt6.QtWidgets import QMenu, QWidget

from kapocs import biztonsag as sec


def settings(tmp_path):
    return QSettings(str(tmp_path / "test.ini"), QSettings.Format.IniFormat)


def test_wallet_migration(app, tmp_path, monkeypatch):
    st = settings(tmp_path)
    st.setValue("coolercontrol/password", "teszt")
    values = {}
    def run(args, **kw):
        assert "teszt" not in args
        if "-w" in args:
            values["stored"] = kw["input"]
        return SimpleNamespace(stdout=values["stored"])
    monkeypatch.setattr(sec, "subprocess", SimpleNamespace(run=run, SubprocessError=subprocess.SubprocessError))
    assert sec.wallet(st) == "teszt"
    assert not st.contains("coolercontrol/password")
    assert sec.wallet(st) == "teszt"


@pytest.mark.skipif(not shutil.which("gpg"), reason="GnuPG hiányzik")
def test_backup(app, tmp_path):
    from kapocs.beallitasok import export_settings, import_settings
    path = tmp_path / "data.gpg"
    st = settings(tmp_path)
    st.setValue("home/name", "Kapocs teszt")
    st.setValue("security/unknown", True)
    export_settings(st, path, "próba 123456789")
    assert b"Kapocs teszt" not in path.read_bytes()
    st.clear()
    with pytest.raises(ValueError):
        import_settings(st, path, "hibás jelszó")
    assert not st.allKeys()
    import_settings(st, path, "próba 123456789")
    assert st.value("home/name") == "Kapocs teszt" and not st.contains("security/unknown")


def test_web(app, tmp_path):
    st = settings(tmp_path)
    assert sec.allowed_address(QUrl("https://accounts.google.com/"), st)
    for url in ("https://login@pelda.hu", "https://accounts.google.com.example.org", "https://аpple.example"):
        assert not sec.allowed_address(QUrl(url), st)
    st.setValue("security/phishing", False)
    assert sec.allowed_address(QUrl("https://login@pelda.hu"), st)


def test_expire(app, tmp_path, monkeypatch):
    st = settings(tmp_path)
    st.setValue("security/days", 7)
    entries = [{"t": 1}, {"t": time.time()}]
    monkeypatch.setattr(sec, "load_history", lambda: entries)
    monkeypatch.setattr(sec, "_save_history", lambda kept: entries.__setitem__(slice(None), kept))
    items = [SimpleNamespace(state=state, ended=1) for state in ("done", "paused", "running")]
    sec.expire(st, SimpleNamespace(items=items, remove=items.remove))
    assert len(entries) == 1 and [i.state for i in items] == ["paused", "running"]


@pytest.mark.parametrize("meanwhile", (None, lambda: time.sleep(2.6), gc.collect), ids=("sima", "foglalt", "takaritas"))
def test_ipc(app, socket_dir, monkeypatch, meanwhile):
    """Akkor is átadja az üzenetet, ha a kézfogás után a futó Kapocs épp nem ér rá, vagy lefut a szemétgyűjtő:
    az a kapcsolat kezelőjét is elvitte, és az üzenet válasz nélkül elveszett (ettől bukott el a GitHubon)."""
    from PyQt6.QtCore import QTimer
    from kapocs import helyi_kapcsolat as ipc
    real = ipc.mac

    def mac(key, data):
        if meanwhile and data[:1] == b"S":
            QTimer.singleShot(0, lambda: QTimer.singleShot(0, meanwhile))
        return real(key, data)

    monkeypatch.setattr(ipc, "mac", mac)
    monkeypatch.setenv("XDG_RUNTIME_DIR", socket_dir)
    server = QLocalServer()
    received = []
    ipc.listen(server, received.append, lambda: None)
    cmd = "from kapocs.helyi_kapcsolat import send; assert send(b'proba')"
    child = subprocess.Popen([sys.executable, "-B", "-c", cmd], cwd=Path(__file__).parents[1])
    limit = time.monotonic() + 30
    while child.poll() is None and time.monotonic() < limit:
        app.processEvents()
        time.sleep(0.005)
    server.close()
    assert child.wait(1) == 0 and received == [b"proba"]
    assert os.stat(ipc.directory() / "session").st_mode & 0o077 == 0


def test_scan_report(app, tmp_path, monkeypatch):
    from kapocs import virusvizsgalat as av
    calls = []
    ctrl = SimpleNamespace(locked=False, window=QWidget(), app_icon=None, _notify=lambda *a: calls.append(a))
    menu = QMenu()
    path = tmp_path / "fájl.txt"
    path.write_text("teszt")
    action = av.add_action(menu, ctrl, [str(path)])
    monkeypatch.setattr(sec, "scanner", lambda: "/fake")
    monkeypatch.setattr(av.ScanDialog, "begin", lambda self: setattr(self, "running", True))
    action.trigger()
    dlg = ctrl.manual_scan
    dlg.parse(str(path) + ": Test FOUND")
    dlg.parse("Scanned files: 1")
    dlg.finish(1)
    assert dlg.found == 1 and path.exists() and dlg.hits == {str(path)}
    assert len(calls) == 1 and "Találat: 1" in calls[0][1]
    assert str(path) not in calls[0][1]
    dlg.close()


def test_security_settings(shared_ctrl, app):
    from kapocs.beallitasok import SettingsDialog
    dlg = SettingsDialog(shared_ctrl, None, "security")
    dlg.show()
    app.processEvents()
    assert dlg.lock_box.isVisible() and dlg.backup_box.isVisible()
    assert dlg.tabs.tabText(dlg.tabs.currentIndex()) == "Biztonság"
    dlg.reject()
