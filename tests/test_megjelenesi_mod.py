"""Háttérként vagy ablakban futó Kapocs: a választás a Beállításokban, és a visszatérés a monitor elalvása után."""
import os
from types import SimpleNamespace


def test_melyik_modban_indul(monkeypatch):
    from kapocs import desktop
    from kapocs.desktop import choose_area
    monkeypatch.setattr(desktop, "saved_desktop_area", lambda: "teljes")
    # nincs választás: minden a régi
    assert choose_area(None, False, "", True) == ("teljes", False)
    assert choose_area("bal", False, "", True) == ("bal", True)
    assert choose_area(None, False, "", True, "send-nearby") == (None, False)
    assert choose_area(None, False, "", False) == (None, False)
    # a választás erősebb az indítóban lévő kapcsolónál
    assert choose_area("szabad", False, "window", True) == (None, False)
    assert choose_area(None, False, "desktop", True, "send-nearby") == ("teljes", False)
    assert choose_area("jobb", False, "desktop", True) == ("jobb", False)
    monkeypatch.setattr(desktop, "saved_desktop_area", lambda: None)
    assert choose_area(None, False, "desktop", True) == ("szabad", False)
    assert choose_area(None, False, "desktop", False) == (None, False)         # nem KDE / Wayland: ablakban
    assert choose_area("szabad", True, "desktop", True) == (None, False)       # --window mindig érvényes


def test_ujrainditas_a_regi_kapcsolo_nelkul():
    from kapocs.frissites import restart_command
    argv = ["/usr/bin/kapocs", "--desktop=szabad", "--window", "--desktop", "--valami"]
    assert restart_command(True, argv)[2:] == argv[1:]
    assert restart_command(False, argv, drop_mode=True)[2:] == ["--valami", "--hidden"]


def test_valasztas_a_beallitasokban(shared_ctrl, app, tmp, monkeypatch):
    from kapocs import beallitasok, main
    from kapocs.desktop import RUN_MODE_KEY
    st, asked, restarts = shared_ctrl.settings, [], []
    monkeypatch.setattr(beallitasok, "confirm", lambda _w, text: asked.append(text) or False)
    auto = f"{tmp}/kapocs.desktop"
    monkeypatch.setattr(main, "AUTOSTART_FILE", auto)
    monkeypatch.setattr(shared_ctrl, "restart_after_settings", lambda: restarts.append(1))
    d = beallitasok.SettingsDialog(shared_ctrl)
    assert not d.run_mode.isEnabled() and d.run_mode.currentData() == "window"     # itt nincs KDE Wayland
    d.save()
    assert not asked and st.value(RUN_MODE_KEY) is None
    d.deleteLater()
    monkeypatch.setattr(shared_ctrl, "desktop_possible", lambda: True)
    try:
        d = beallitasok.SettingsDialog(shared_ctrl)
        d.run_mode.setCurrentIndex(d.run_mode.findData("desktop"))
        d.save()
        assert st.value(RUN_MODE_KEY) == "desktop" and "háttérként" in asked[0] and shared_ctrl.mode_changed
        assert not restarts                                                       # a Nem válasznál nem indul újra
        d.deleteLater()
        monkeypatch.setattr(shared_ctrl, "desktop_area", "szabad")
        shared_ctrl.set_autostart(True, False)
        assert "--desktop" not in open(auto, encoding="utf-8").read()             # a választás dönt, nem a kapcsoló
        st.remove(RUN_MODE_KEY)
        shared_ctrl.set_autostart(True, False)
        assert "--desktop=szabad" in open(auto, encoding="utf-8").read()
    finally:
        st.remove(RUN_MODE_KEY)
        shared_ctrl.mode_changed = False


def test_monitor_elalvasa_utan_visszajon(shared_ctrl, app, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from kapocs.desktop import ebredes
    monkeypatch.setattr(ebredes, "QDBusConnection", None)
    ready = [False]
    monkeypatch.setattr(ebredes, "screen_ready", lambda: ready[0])
    w = shared_ctrl.window
    w.show()
    w.desktop_resume = watcher = ebredes.DesktopResumeWatcher(w)
    try:
        w.close()                                              # így zárja be a rendszer a háttérréteget
        assert not w.isVisible() and watcher.return_timer.isActive() and not shared_ctrl.quitting
        watcher.come_back()
        assert not w.isVisible()                               # amíg nincs kijelző, vár
        ready[0] = True
        watcher.come_back()
        assert w.isVisible() and not watcher.return_timer.isActive()
        w.hide()                                               # amit a tálcaikonnal rejtettek el, rejtve marad
        assert not watcher.return_timer.isActive()
    finally:
        del w.desktop_resume
        watcher.return_timer.stop()
        watcher.deleteLater()
    # tálcára tétel után is működnek az egér oldalsó gombjai
    w.show()
    w.close()
    w.show()
    pressed = []
    monkeypatch.setattr(w, "_handle_mouse_nav", lambda _obj, button: pressed.append(button) or True)
    QTest.mouseClick(w.central, Qt.MouseButton.BackButton)
    assert pressed and set(pressed) == {Qt.MouseButton.BackButton}


def test_kijelzo_felismerese(monkeypatch):
    from PyQt6.QtCore import QRect
    from kapocs.desktop import ebredes
    screen = lambda name, w: SimpleNamespace(name=lambda: name, geometry=lambda: QRect(0, 0, w, w))
    for screens, expected in (([], False), ([screen("", 1920)], False), ([screen("DP-1", 0)], False),
                              ([screen("", 10), screen("DP-1", 3440)], True)):
        monkeypatch.setattr(ebredes, "QGuiApplication", SimpleNamespace(screens=lambda s=screens: s))
        assert ebredes.screen_ready() == expected


def test_a_probak_nem_irjak_a_valodi_automatikus_inditast():
    """A beállítások OK gombja a bejelentkezéskori indítást is menti: a próbákból ez nem érhet a felhasználóéhoz."""
    from kapocs.common import AUTOSTART_FILE
    assert AUTOSTART_FILE.startswith(os.environ["XDG_CONFIG_HOME"] + os.sep)
    assert not AUTOSTART_FILE.startswith(os.path.expanduser("~/.config"))
