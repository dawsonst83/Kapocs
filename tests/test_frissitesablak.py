"""A rendszerfrissítések ablaka jobb oldalt, saját füllel."""
import os
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtTest import QTest

PKGS = ["linux-cachyos 7.4.0-1 -> 7.4.0-2", "mesa 26.3.1-1 -> 26.3.2-1", "flatpak: org.gimp.GIMP"] + [
    f"csomag{n} 1.{n}-1 -> 1.{n + 1}-1" for n in range(20)]


@pytest.fixture
def home(shared_ctrl, monkeypatch):
    page = shared_ctrl.window.home_page
    old = page.updates, page.upd_err
    checks = []
    monkeypatch.setattr(page, "check_updates", lambda: checks.append(1))
    page.checks = checks
    yield page
    if page.updates_window is not None:
        page.updates_window.close()
        page.updates_window.deleteLater()
        page.updates_window = None
    page._updates_done(old[0] or [], old[1])
    page.updates = old[0]


def save(widget, name):
    if os.environ.get("KAPOCS_KEPEK"):
        QTest.qWait(60)
        widget.grab().save(os.path.join(os.environ["KAPOCS_KEPEK"], name + ".png"))


def test_ablakos_modban_kulon_ablak(home, monkeypatch):
    home._updates_done(PKGS, "")
    home.upd.click()                                                            # a dátum melletti felirat
    window = home.updates_window
    assert window.isVisible() and window.isWindow() and window.upd_list.count() == len(PKGS) == home.upd_list.count()
    assert not window.windowFlags() & Qt.WindowType.FramelessWindowHint         # itt kell a rendszer címsora
    assert window.width() >= 600 and window.height() >= 500
    assert window.side.text() == f"{len(PKGS)} db" and window.upd_go.isVisible()
    save(window, "99_frissitesek")
    window.shut.click()
    assert not window.isVisible()
    QTest.mouseClick(home.c_upd, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))  # a kártya is ezt nyitja
    assert home.updates_window is not window and home.updates_window.isVisible()   # mindig új ablak, különben nincs füle
    window = home.updates_window
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert not window.isVisible()
    home.upd_list.itemClicked.emit(home.upd_list.item(0))
    window = home.updates_window
    assert window.isVisible() and window.upd_list.count() == len(PKGS)
    window.close()
    monkeypatch.setattr(home, "upd_busy", True)                                 # futó ellenőrzésnél se legyen üres
    home.show_updates()
    window = home.updates_window
    assert window.upd_list.count() == len(PKGS) and window.upd_status.text() == "Ellenőrzés…"
    monkeypatch.setattr(home, "upd_busy", False)
    home.show_updates()
    assert home.updates_window is window                                        # a nyitva lévőt nem cseréli le
    window.again.click()
    assert home.checks == [1] and window.upd_status.text() == home.upd_status.text() == "Ellenőrzés…"
    home._updates_done([], "")
    assert "naprakész" in window.upd_status.text() and not window.upd_go.isVisible() and window.upd_list.isHidden()
    home._updates_done([], "nincs hálózat")
    assert window.upd_status.text() == "⚠ nincs hálózat"


def test_zarolva_nem_nyilik(home, shared_ctrl, monkeypatch):
    monkeypatch.setattr(shared_ctrl, "locked", True)
    monkeypatch.setattr("kapocs.kezdolap.open_terminal", lambda *a: pytest.fail("zárolva nem indulhat"))
    home.show_updates()
    home.run_update()
    assert home.updates_window is None


def test_a_terminal_jele(tmp_path, monkeypatch):
    """A jel a parancssorba kerül, a parancsot nem módosítja; erről ismeri fel a Kapocs az ablakot."""
    from kapocs import rendszer
    from kapocs.desktop import programablak as pa
    from kapocs.frissitesablak import TERMINAL
    started = []
    monkeypatch.setattr(rendszer.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(rendszer.QProcess, "startDetached", lambda *a: started.append(a) or True)
    assert rendszer.open_terminal("echo szia") and rendszer.open_terminal("echo szia", TERMINAL["target"])
    plain, marked = started[0][1], started[1][1]
    assert marked == plain + [TERMINAL["target"]]
    out = subprocess.run(marked[1:], input="\n", capture_output=True, text=True, timeout=10)
    assert out.stdout.startswith("szia") and out.returncode == 0
    ids = pa._app_ids(TERMINAL["target"])
    for pid, parent, words in ((900, 1, ["konsole"]), (901, 900, marked[1:]), (910, 1, ["konsole"]),
                               (911, 910, ["bash"]), (920, 1, ["konsole"] + marked)):
        base = tmp_path / str(pid)
        base.mkdir()
        (base / "cmdline").write_bytes("\0".join(words).encode())
        (base / "status").write_text(f"PPid:\t{parent}\n")
    found = [pid for pid in (900, 910, 920) if pa.terminal_runs(pid, ids, proc=str(tmp_path), depth=None)]
    assert found == [900, 920]                                                  # az egyfolyamatos Konsole is


def fake_manager(monkeypatch, pa, w):
    monkeypatch.setattr(pa, "QDBusConnection", SimpleNamespace(
        sessionBus=lambda: SimpleNamespace(registerObject=lambda *a: False, unregisterObject=lambda *a: None),
        RegisterOption=SimpleNamespace(ExportAllSlots=0)))
    scripts = []
    monkeypatch.setattr(pa, "_run_script", lambda name, source, **k: scripts.append(source) or True)
    monkeypatch.setattr(pa, "_unload", lambda name: None)
    monkeypatch.setattr(pa, "_quick_pane", lambda window: QRect(1000, 80, 900, 900))
    return scripts


def test_jobb_oldalt_sajat_fullel(app, monkeypatch):
    from PyQt6.QtWidgets import QHBoxLayout, QWidget
    from kapocs.desktop import programablak as pa
    from kapocs.frissitesablak import TERMINAL, WINDOW
    w = QWidget()
    w.resize(1600, 100)
    w.ctrl = SimpleNamespace(locked=False)
    w.home_page = SimpleNamespace(header_layout=QHBoxLayout(w))
    w.home_page.header_layout.addStretch(1)
    own = QWidget()
    own.setWindowTitle("Rendszerfrissítések • Kapocs")
    scripts = fake_manager(monkeypatch, pa, w)
    assert not pa.dock_own_window(w, own, WINDOW) and not scripts               # ablakos mód: nincs jobb oldal
    w.desktop_content_row = None
    try:
        assert pa.dock_own_window(w, own, WINDOW)
        m = w._quick_windows
        (token, entry), = m.entries.items()
        assert '"rendszerfrissítésekkapocs"' in scripts[0].replace("\\u00ed", "í").replace("\\u00e9", "é")
        own.show()
        m.windowEvent(token, "open", "sajat")
        assert entry["button"].label == "Frissítések" and not entry["button"].icon().isNull() and m.active == token
        assert pa.dock_own_window(w, own, WINDOW) and len(m.entries) == 1       # nyitva van: csak előhozza
        own.close()
        assert pa.dock_own_window(w, own, WINDOW)                               # bezárás után új füllel
        assert len(m.entries) == 1 and token not in m.entries
        assert not pa.arm_quick_launch(w, TERMINAL)                             # a terminál külön fül
        other = next(t for t, e in m.entries.items() if e["item"] is TERMINAL)
        m.windowEvent(other, "open", "terminal")
        assert pa.arm_quick_launch(w, TERMINAL) and len(m.entries) == 2         # kétszer nem indul el
    finally:
        m = w._quick_windows
        app.removeEventFilter(m)
        app.aboutToQuit.disconnect(m.close)
        m.closed = True
        own.deleteLater()
        w.deleteLater()


def _kwin(monkeypatch, loaded):
    """A KWin szkriptkezelője helyett: loaded = [(név, szám)]; visszaadja az elindított szkriptek nevét."""
    from kapocs.desktop import programablak as pa
    from PyQt6.QtDBus import QDBusMessage
    ran = []

    def reply(value):
        return SimpleNamespace(type=lambda: QDBusMessage.MessageType.ReplyMessage, arguments=lambda: [value])

    def call(path, _interface, method, *args):
        if method == "Introspect":
            return reply("<node>%s</node>" % "".join(f'<node name="Script{own}"/>' for own in {own for _, own in loaded}))
        if method == "loadScript":
            assert args[1] not in dict(loaded)
            loaded.append((args[1], len(loaded)))
            return reply(loaded[-1][1])
        if method == "unloadScript":
            loaded[:] = [row for row in loaded if row[0] != args[0]]
            return reply(True)
        number = int(path.rsplit("Script", 1)[1])
        ran.append(next(name for name, own in loaded if own == number))         # az azonos számúból az első
        return reply(None)
    monkeypatch.setattr(pa, "_kwin_call", call)
    monkeypatch.setattr(pa, "_numbers", {})
    return pa, ran


def test_a_kwin_foglalt_szamot_is_kioszthat(monkeypatch):
    """A KWin a szkript számát a darabszámból képezi: egy bezárt program után egy futóét adta, és az új nem indult el."""
    loaded = []                                                                 # [(név, szám)], mint a KWinben
    pa, ran = _kwin(monkeypatch, loaded)
    for name in ("a", "b", "c"):
        assert pa._run_script(name, "")
    pa._unload("a")
    pa._unload("b")
    for name in ("d", "e", "f"):
        assert pa._run_script(name, "")
    assert ran == ["a", "b", "c", "d", "e", "f"]                                # mindig a frissen betöltött indul
    assert sorted(name for name, _ in loaded) == ["c", "d", "e", "f"]           # töltelék nem marad
    numbers = [own for _name, own in loaded]
    assert len(set(numbers)) == len(numbers)


def test_idegen_szkriptek_mellett_is_a_friss_indul(monkeypatch):
    """Újraindítás után az előző Kapocs bent maradt szkriptjei fogták a számot: a bal sávból nyitott Firefox nem a jobb oldalra került."""
    left = [("regi-1", 1), ("regi-2", 3), ("regi-3", 4), ("regi-4", 5)]         # négy van bent, tehát a 4-es jönne
    loaded = list(left)
    pa, ran = _kwin(monkeypatch, loaded)
    assert pa._run_script("firefox", "") and pa._run_script("dolphin", "")
    assert ran == ["firefox", "dolphin"]
    assert loaded[:4] == left and [name for name, _ in loaded[4:]] == ["firefox", "dolphin"]       # a másét nem bántja


def test_a_kozepre_igazito_szkript_nem_marad_bent(app, monkeypatch):
    """A 3 másodpercen belül bezárt párbeszédablak magával vitte az időzítőt, és a szkript a KWinben maradt."""
    from PyQt6 import sip
    from PyQt6.QtCore import QRect, QTimer
    from PyQt6.QtWidgets import QDialog, QWidget
    loaded = []
    pa, ran = _kwin(monkeypatch, loaded)
    main = QWidget()
    dialog = QDialog(main)
    dialog.setWindowTitle("Próba ablak")
    pa.center_dialog(dialog, main, QRect(0, 0, 100, 100))
    assert len(ran) == len(loaded) == 1
    sip.delete(dialog)
    timer = main.findChild(QTimer)
    assert timer is not None and timer.interval() == 3000
    timer.timeout.emit()
    assert not loaded and not pa._numbers
    sip.delete(main)
