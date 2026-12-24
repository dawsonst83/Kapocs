"""Újraindítás / leállítás a Kezdőlapról: előtte a Kapocs frissítése, ha a beállítás kéri."""
import os

import pytest


@pytest.fixture
def power(shared_ctrl, monkeypatch):
    from kapocs import kezdolap, main
    c, home, done, asked = shared_ctrl, shared_ctrl.window.home_page, [], []
    monkeypatch.setattr(main, "power_action", lambda action: done.append(action) or True)
    monkeypatch.setattr(main, "is_installed_copy", lambda: True)
    monkeypatch.setattr(kezdolap, "confirm", lambda _w, text: asked.append(text) or True)
    monkeypatch.setattr(c.updater, "check", lambda install: done.append(("check", install)))
    monkeypatch.setattr(c, "_restart_if_idle", lambda: None)
    c.settings.setValue("opt/update_on_exit", True)
    home.set_app_update("99.0.0")
    yield c, home, done, asked
    c.settings.remove("opt/update_on_exit")
    home.set_app_update(None)
    c.restart_pending, c.power_after = False, ""


@pytest.mark.parametrize("action", ["reboot", "shutdown"])
def test_elobb_frissit_aztan_hajtja_vegre(power, action):
    c, home, done, asked = power
    home._power(action)
    assert "99.0.0" in asked[0] and done == [("check", True)]             # a gép még nem áll le
    home._power(action)                                                   # türelmetlen második kattintás
    c.quit()
    assert done == [("check", True)] and not c.quitting
    c.on_update_result("installed", "99.0.0", "")
    assert done == [("check", True), action] and not c.power_after
    home._power(action)                                                   # már fent van: nem telepíti újra
    assert done[2:] == [action] and "99.0.0" not in asked[-1]


@pytest.mark.parametrize("state", ["error", "waiting", "blocked", "latest"])
def test_sikertelen_frissites_nem_tartja_vissza(power, state):
    c, home, done, _asked = power
    home._power("shutdown")
    c.on_update_result(state, "99.0.0", "nincs internet")
    assert done == [("check", True), "shutdown"] and not c.restart_pending


def test_idotullepes(power, monkeypatch):
    c, home, done, _asked = power
    home._power("shutdown")
    monkeypatch.setattr(c.updater, "cancel", lambda: False)               # már cseréli a fájlokat: meg kell várni
    c._power_wait_over()
    assert done == [("check", True)]
    monkeypatch.setattr(c.updater, "cancel", lambda: True)
    c._power_wait_over()
    assert done == [("check", True), "shutdown"]
    c._power_wait_over()
    assert len(done) == 2


def test_mikor_nem_frissit(power, monkeypatch):
    from kapocs import main
    c, home, done, asked = power
    home._power("lock")
    home._power("logout")
    c.settings.setValue("opt/update_on_exit", False)
    home._power("shutdown")
    c.settings.setValue("opt/update_on_exit", True)
    monkeypatch.setattr(main, "is_installed_copy", lambda: False)         # a projektmappából futó példány
    home._power("shutdown")
    monkeypatch.setattr(main, "is_installed_copy", lambda: True)
    home.set_app_update(None)
    home._power("reboot")
    assert done == ["lock", "logout", "shutdown", "shutdown", "reboot"] and not any("99.0.0" in a for a in asked)


def test_megszakitas_csak_a_csere_elott(app, monkeypatch):
    from kapocs import frissites as F
    installed, results = [], []
    monkeypatch.setattr(F, "latest_commit", lambda: "x")
    monkeypatch.setattr(F, "remote_version", lambda sha: "99.0.0")
    monkeypatch.setattr(F, "ci_status", lambda sha: "zold")
    monkeypatch.setattr(F, "is_installed_copy", lambda: True)
    u = F.Updater()
    monkeypatch.setattr(u, "_emit", lambda *a: results.append(a))
    monkeypatch.setattr(F, "_signed_release", lambda v: u.cancel() and b"")
    monkeypatch.setattr(F, "_install_from_tarball", lambda data, expected_version: installed.append(u.cancel()) or "99.0.0")
    u._work(True)
    assert not installed and not results and not u.busy                   # letöltés közben eldobható
    monkeypatch.setattr(F, "_signed_release", lambda v: b"")
    u._cancelled = False
    u._work(True)
    assert installed == [False] and results == [("installed", "99.0.0", "")]      # csere közben már nem


def test_kilepes_kozben_erkezo_jelzes_mar_nem_nyul_az_ablakhoz(shared_ctrl, app, monkeypatch):
    """A közeli eszközök jelzései más szálról jönnek, és az ablak törlése után is sorra kerülhetnek."""
    import threading
    page, seen = shared_ctrl.window.nearby_page, []
    monkeypatch.setattr(page, "set_status", seen.append)
    monkeypatch.setattr(page, "clear_devices", lambda: seen.append("ürítés"))
    monkeypatch.setattr(page, "scan_done", lambda: seen.append("kész"))

    def tell():
        b = shared_ctrl.ls_bridge
        thread = threading.Thread(target=lambda: (b.status("keres"), b.devices_cleared(), b.scan_done()))
        thread.start()
        thread.join()
    tell()
    app.processEvents()
    assert seen == ["keres", "ürítés", "kész"]
    tell()
    monkeypatch.setattr(shared_ctrl, "closing", True)                 # a sorban álló jelzés közben elkezdődött a kilépés
    app.processEvents()
    assert len(seen) == 3


HATTERMUNKA = '''
import sys, threading
from types import SimpleNamespace
from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QObject, pyqtSignal
from kapocs import fajluveg, telefon_kepernyo, tisztitas

app = QCoreApplication([])
threads, start = [], threading.Thread.start
threading.Thread.start = lambda self: (threads.append(self), start(self))[1]


class Page(QObject):
    ready = pyqtSignal(str, tuple)
    _paired = pyqtSignal(str)
    asked, inside, on = {"/x"}, {}, lambda self, key: False
    pair_btn = SimpleNamespace(setEnabled=print, setText=print)
    window = lambda self: None


class Dialog:
    exec, values, deleteLater = lambda s: telefon_kepernyo.QDialog.DialogCode.Accepted, lambda s: (), lambda s: None


telefon_kepernyo.PairDialog = lambda parent: Dialog()
for i in range(60):
    started, gone = threading.Event(), threading.Event()

    def slow(*args, result=()):
        started.set()
        gone.wait()
        return result
    if sys.argv[1] == "meres":
        obj, tisztitas.measure = tisztitas.Cleaner(), lambda: slow(result=[])
        obj.measure()
    elif sys.argv[1] == "mappa":
        obj, fajluveg.largest, fajluveg.survey = Page(), slow, lambda *a: ()
        fajluveg.GlassDetails._ask(obj)
    else:
        obj, telefon_kepernyo.pair_and_connect = Page(), lambda *a: slow(result="")
        telefon_kepernyo.ScreenCard.pair(obj)
    assert started.wait(10)
    sip.delete(obj)                                     # az ablak törlése munka közben
    junk = [bytearray(b"fu" * n) for n in range(1, 120)]
    gone.set()
    threads.pop().join(10)
    app.processEvents()
print("rendben")
'''


@pytest.mark.parametrize("what", ["meres", "mappa", "parositas"])
def test_munka_kozben_torolt_ablaktol_nem_omlik_ossze(what):
    """A háttérszál csak a munka végén veheti elő a jelzést. Külön folyamatban fut, mert a hiba azt leállítaná."""
    import subprocess
    import sys
    done = subprocess.run([sys.executable, "-c", HATTERMUNKA, what], capture_output=True, text=True, timeout=120,
                          cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert done.returncode == 0 and "rendben" in done.stdout, done.stderr[-1500:]
    assert "Traceback" not in done.stderr, done.stderr[-1500:]
