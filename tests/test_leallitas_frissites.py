"""A Kapocs csak induláskor keres frissítést, felajánlja, de kérés nélkül nem telepít; és a kilépés biztonsága."""
import os

import pytest


@pytest.fixture
def offer(shared_ctrl, app, monkeypatch):
    """(vezérlő, Kezdőlap, a kérdések, a telepítések, az értesítések, a válasz)"""
    from kapocs import kezdolap, main
    c, home, asked, done, notes, answer = shared_ctrl, shared_ctrl.window.home_page, [], [], [], [False]
    monkeypatch.setattr(main, "is_installed_copy", lambda: True)
    monkeypatch.setattr(kezdolap, "confirm", lambda _w, text: asked.append(text) or answer[0])
    monkeypatch.setattr(c.updater, "check", lambda install: done.append(install))
    monkeypatch.setattr(c, "_notify", lambda *a, **k: notes.append(a[0]))
    monkeypatch.setattr(c, "quitting", False)
    c.window.show()
    yield c, home, asked, done, notes, answer
    home.set_app_update(None)
    c.update_offer, c.restart_pending, c.locked = "", False, False
    c.update_manual = c.update_peek = c.update_confirmed = False


def _found(c, version="99.0.0"):
    c.peek_update()
    c.on_update_result("available", version, "")


def test_indulaskor_felajanlja_de_magatol_nem_telepit(offer):
    c, home, asked, done, notes, answer = offer
    _found(c)
    assert len(asked) == 1 and "99.0.0" in asked[0] and not notes
    assert done == [False]                                                # csak megnézte: a Nem után nem telepít
    assert home.app_version == "99.0.0"                                   # a gomb ott marad
    c.offer_update()
    assert len(asked) == 1                                                # indulásonként egyszer kérdez
    answer[0] = True
    _found(c)
    assert len(asked) == 2 and done == [False, False, True] and c.update_confirmed


def test_zarolva_es_elrejtve_nem_kerdez(offer):
    c, _home, asked, _done, notes, _answer = offer
    c.locked = True
    _found(c)
    assert not asked and c.update_offer == "99.0.0"
    c.locked = False
    c.window.hide()
    _found(c)
    assert not asked and len(notes) == 1
    c.window.show()
    c.offer_update()
    assert len(asked) == 1 and not c.update_offer


def test_nyitott_kerdes_utan_ajanlja_fel(offer, app):
    from PyQt6.QtWidgets import QDialog
    c, _home, asked, _done, _notes, _answer = offer
    dialog = QDialog(c.window)
    dialog.setModal(True)
    dialog.show()
    app.processEvents()
    try:
        _found(c)
        assert not asked and c.update_offer == "99.0.0"
    finally:
        dialog.close()
        dialog.deleteLater()
    c.offer_update()
    assert len(asked) == 1


@pytest.mark.parametrize("state", ["error", "waiting", "blocked", "latest"])
def test_indulaskori_hiba_nem_nyit_ablakot(offer, state):
    c, home, asked, _done, _notes, _answer = offer
    c.settings.setValue("update/blocked", "99.0.0")
    c.peek_update()
    c.on_update_result(state, "99.0.0", "nincs internet")
    c.settings.remove("update/blocked")
    assert not asked and not c.update_offer and home.app_version is None


def test_kilepes_es_leallitas_nem_telepit(offer, monkeypatch):
    from kapocs import kezdolap
    c, home, asked, done, _notes, answer = offer
    actions, ended = [], []
    monkeypatch.setattr(kezdolap, "power_action", lambda action: actions.append(action) or True)
    monkeypatch.setattr(c, "_finish_quit", lambda: ended.append(1))
    c.settings.setValue("opt/update_on_exit", True)                       # a régi beállítás már nem számít
    home.set_app_update("99.0.0")
    answer[0] = True
    try:
        home._power("shutdown")
        home._power("reboot")
        c.quit()
    finally:
        c.settings.remove("opt/update_on_exit")
    assert actions == ["shutdown", "reboot"] and ended == [1] and not done
    assert not any("99.0.0" in text for text in asked)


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


@pytest.mark.parametrize("folder, git, installed", [
    ("kapocs-app", None, True),
    ("kapocs-app", "üres mappa", True),               # más program hagyta ott: ettől még a telepített példány fut
    ("kapocs-app", "tároló", False),
    ("kapocs-app", "fájl", False),                    # git worktree: a .git ott egy fájl
    ("2026_Kapocs", None, False)])
def test_ures_git_mappa_mellett_is_telepitett_es_frissul(tmp_path, monkeypatch, folder, git, installed):
    from kapocs import frissites as f
    home = tmp_path / folder
    home.mkdir()
    if git == "fájl":
        (home / ".git").write_text("gitdir: /valahol\n")
    elif git:
        (home / ".git").mkdir()
        if git == "tároló":
            (home / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    monkeypatch.setattr(f, "APP_DIR", str(home))
    assert f.is_installed_copy() is installed

    # a kért frissítés a telepített példányt lecseréli, a forrásmappához nem nyúl
    monkeypatch.setattr(f, "latest_commit", lambda: "abc")
    monkeypatch.setattr(f, "remote_version", lambda _sha: "99.0.0")
    monkeypatch.setattr(f, "ci_status", lambda _sha: "zold")
    monkeypatch.setattr(f, "_signed_release", lambda _version: b"csomag")
    done, seen = [], []
    monkeypatch.setattr(f, "_install_from_tarball",
                        lambda data, expected_version=None: done.append(data) or expected_version)
    updater = f.Updater()
    monkeypatch.setattr(updater, "_emit", lambda *result: seen.append(result))
    updater._work(True)
    assert seen == [("installed" if installed else "available", "99.0.0", "")]
    assert done == ([b"csomag"] if installed else [])
