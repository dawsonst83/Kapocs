"""Bedugott meghajtó: kérdés a víruskeresésről, és a víruskeresés állása a Kezdőlap fejlécében."""
import json
import os
from types import SimpleNamespace

import pytest

from kapocs import biztonsag as sec, virusvizsgalat as av


class Store(dict):
    def value(self, key, default=None, type=None):
        return self.get(key, default)


@pytest.fixture
def ctrl(app, monkeypatch):
    from PyQt6.QtWidgets import QWidget
    monkeypatch.setattr(sec, "scanner", lambda: "/fake")
    monkeypatch.setattr(sec, "event", lambda text: None)
    monkeypatch.setattr(av.os.path, "ismount", lambda p: p != "/kihuzva")
    monkeypatch.setattr(av.ScanDialog, "begin", lambda self: setattr(self, "running", True))
    return SimpleNamespace(locked=False, window=QWidget(), app_icon=None, settings=Store(), _notify=lambda *a: None)


def test_csatolas_utan_egyszer_szol(app):
    from PyQt6.QtCore import QObject
    from kapocs.kulso_meghajtok import ExternalVolumes
    parent = QObject()
    ext, seen = ExternalVolumes(parent), []
    ext.ready.connect(seen.append)
    old, off, on = ("Régi", ("/m/regi",), "a"), ("USB", (), "b"), ("USB", ("/m/USB",), "b")
    ext._update({"/dev/sdy1": old})                                # induláskor már bent volt
    ext._update({"/dev/sdy1": old, "/dev/sdz1": off})              # bedugva, még nincs csatolva
    assert not seen
    ext._update({"/dev/sdy1": old, "/dev/sdz1": on})
    ext._update({"/dev/sdy1": old, "/dev/sdz1": off})
    ext._update({"/dev/sdy1": old, "/dev/sdz1": on})               # leválasztva és újracsatolva: nem új bedugás
    assert seen == ["/m/USB"]
    ext._update({"/dev/sdy1": old})
    ext._update({"/dev/sdy1": old, "/dev/sdz1": on})               # kihúzva, visszadugva
    assert seen == ["/m/USB"] * 2
    ext._update({"/dev/sdy1": old, "/dev/sdx1": off})
    ext._update({"/dev/sdy1": old})
    assert not ext.waiting                                         # csatolás nélkül kihúzták


def test_megkerdezi_igen_nem(ctrl):
    box = av.ask_start(ctrl, "/m/USB")
    assert box.name.text() == "USB" and (box.yes.text(), box.no.text()) == ("Igen", "Nem")
    box.no.click()
    assert not hasattr(ctrl, "manual_scan")
    av.ask_start(ctrl, "/m/USB").close()                           # bezárva: nem
    assert not hasattr(ctrl, "manual_scan")
    av.ask_start(ctrl, "/m/USB").yes.click()
    first = ctrl.manual_scan
    assert first.running and first.paths == ["/m/USB"] and not first.isVisible()
    ctrl.settings["security/scan_usb"] = False
    assert av.ask_start(ctrl, "/m/MASIK") is None


def test_zarolva_kesobb_kerdez(ctrl, monkeypatch):
    ctrl.locked = True
    for path in ("/m/USB", "/m/USB", "/kihuzva"):
        assert av.ask_start(ctrl, path) is None
    assert ctrl.scan_asks == ["/m/USB", "/kihuzva"]
    ctrl.locked, asked = False, []
    monkeypatch.setattr(av, "ask_start", lambda c, p: asked.append(p))
    av.ask_waiting(ctrl)
    assert asked == ["/m/USB"] and ctrl.scan_asks == []


def test_sorban_es_talalat_megmarad(ctrl, app):
    av.auto_start(ctrl, "/m/A")
    first = ctrl.manual_scan
    for path in ("/kihuzva", "/m/B", "/m/B"):
        av.auto_start(ctrl, path)
    assert ctrl.manual_scan is first and ctrl.scan_queue == ["/kihuzva", "/m/B"]
    ctrl.locked = True                                             # zárolva az ablak nem ugrik fel, de nem is vész el
    first.parse("/m/A/x.exe: Teszt FOUND")
    first.finish(1)
    app.processEvents()
    assert ctrl.manual_scan is not first and ctrl.manual_scan.paths == ["/m/B"]
    from PyQt6 import sip
    assert not sip.isdeleted(first) and first.found == 1 and not first.isVisible()


def test_levalasztas_elott_leall(ctrl, monkeypatch):
    av.auto_start(ctrl, "/m/USB")
    av.auto_start(ctrl, "/m/USB2")
    stopped = []
    monkeypatch.setattr(av.ScanDialog, "stop", lambda self: stopped.append(self.paths))
    av.stop_on(ctrl, "/m/USB2")
    assert ctrl.scan_queue == [] and not stopped                   # a másik meghajtó keresése fut tovább
    av.stop_on(ctrl, "")
    av.stop_on(ctrl, "/m/USB")
    assert stopped == [["/m/USB"]]


def test_fejlec_jelzes(shared_ctrl, app):
    home = shared_ctrl.window.home_page
    shared_ctrl.window.select(shared_ctrl.window.home_index)
    a, b = av.ScanDialog(shared_ctrl, ["/m/ESD-USB"]), av.ScanDialog(shared_ctrl, ["/m/B&C"])
    try:
        a.running = True
        a.refresh()
        assert home.scan_chip.isVisibleTo(home) and "ESD-USB · előkészítés" in home.scan_chip.text()
        a.count = 111
        a.refresh()
        assert home.scan_chip.text() == "Víruskeresés · ESD-USB · 111 fájl" and not home.scan_hide.isActive()
        a.running, a.found = False, 1
        a.refresh()
        b.running = True
        b.refresh()                                                # új keresés nem takarja el a találatot
        assert home.scan_chip.text() == "Fenyegetés: 1 · ESD-USB"
        home.open_scan()
        assert a.isVisible() and home.scan_chip.text().startswith("Víruskeresés · B&&C")
        b.running, b.count = False, 3
        b.refresh()
        assert home.scan_chip.text().startswith("Nincs fenyegetés") and home.scan_hide.isActive()
        home.open_scan()
        assert not home.scan_chip.isVisibleTo(home)
    finally:
        home.scan_dialog, home.scan_alerts = None, []
        home._draw_scan()
        for d in (a, b):
            d.running = False
            d.close()
            d.deleteLater()


def test_beallitas_es_forditas(shared_ctrl, app):
    from kapocs.beallitasok import SettingsDialog
    dlg = SettingsDialog(shared_ctrl, None, "security")
    check = dlg.security_checks["scan_usb"]
    for lang in ("en", "de"):
        path = os.path.join(os.path.dirname(sec.__file__), f"ui_{lang}.json")
        assert check.text() in json.load(open(path, encoding="utf-8"))
    dlg.reject()
