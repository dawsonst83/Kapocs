"""A fejlécben a megnyitott gyorsműveletek fülei: szélesség, bezáró X."""
from types import SimpleNamespace


def test_megnyitott_program_fule_bezarhato(app, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QHBoxLayout, QWidget
    from kapocs.desktop import programablak as pa

    monkeypatch.setattr(pa, "QDBusConnection", SimpleNamespace(
        sessionBus=lambda: SimpleNamespace(registerObject=lambda *a: False, unregisterObject=lambda *a: None),
        RegisterOption=SimpleNamespace(ExportAllSlots=0)))
    scripts = []
    monkeypatch.setattr(pa, "_run_script", lambda name, source: scripts.append(source) or True)
    monkeypatch.setattr(pa, "_unload", lambda name: None)
    w = QWidget()
    w.resize(1600, 100)
    w.ctrl = SimpleNamespace(locked=False)
    w.home_page = SimpleNamespace(header_layout=QHBoxLayout(w))
    w.home_page.header_layout.addStretch(1)
    m = pa.QuickWindows(w)
    try:
        for token in ("a", "b"):
            m.entries[token] = {"item": {"label": "Firefox", "target": "firefox", "kind": "app"},
                                "id": None, "button": None}
            m.windowEvent(token, "open", "ablak-" + token)
        w.show()
        app.processEvents()
        tab = m.entries["b"]["button"]
        x = tab.close_button
        assert tab.width() == pa.TAB_WIDTH and tab.text() == "Firefox"
        assert x.geometry().right() >= tab.width() - 4 and x.y() <= 3          # a jobb felső sarokban
        QTest.mouseClick(x, Qt.MouseButton.LeftButton)
        assert len(scripts) == 1 and "ablak-b" in scripts[0] and "closeWindow()" in scripts[0]
        assert m.active == "a" and "b" in m.entries          # nem vált rá; a fül az ablakkal együtt tűnik el
        QTest.mouseClick(tab, Qt.MouseButton.MiddleButton)
        assert len(scripts) == 2
        m.windowEvent("b", "closed", "ablak-b")
        QTest.qWait(20)
        assert "b" not in m.entries
        w.ctrl.locked = True
        m.close_window("a")
        assert len(scripts) == 2
        assert m.header_button("Webkártya", m.entries["a"]["button"].icon()).close_button is None
        w.resize(600, 100)
        m.fit_tabs()
        assert m.entries["a"]["button"].width() == pa.TAB_WIDTH
        w.resize(300, 100)
        m.fit_tabs()
        assert m.entries["a"]["button"].width() == 120
    finally:
        app.removeEventFilter(m)
        app.aboutToQuit.disconnect(m.close)
        m.closed = True
