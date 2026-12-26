from PyQt6.QtCore import QRect, QSettings, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel


def test_web_meretezes(app, tmp_path):
    from kapocs.desktop.szabad_racs import DesktopDashboard

    class Probe(QLabel):
        def resizeEvent(self, event):
            sizes.append(event.size().width())
            super().resizeEvent(event)

    sizes = []
    web = Probe("web")
    st = QSettings(str(tmp_path / "racs.ini"), QSettings.Format.IniFormat)
    dash = DesktopDashboard(st, {"web-a": (web, "Web")}, {"web-a": 6})
    dash.positions = {"web-a": (50, 0)}
    dash.web_widths = {"web-a": 603}
    dash.resize(1000, 480)
    dash.place(1000)
    dash.show()
    app.processEvents()
    sizes.clear()
    for _ in range(100):
        dash.grid.invalidate()
        dash.grid.setGeometry(QRect(0, 0, 1000, 480))
    print("Átméretezések:", len(sizes), sizes[:6])
    assert web.width() == 603 and not sizes
    dash.close()


def test_cimsor_es_filejoker(app):
    from kapocs.kezdolap_web import AddressBar
    from kapocs.fajltarhely import is_hoster_url
    assert is_hoster_url("https://filejoker.net/abc")
    assert is_hoster_url("https://www.filejoker.net/abc")
    assert not is_hoster_url("https://filejoker.net.invalid/abc")
    bar = AddressBar()
    bar.restore = lambda: bar.setText("https://example.org")
    bar.restore()
    bar.show()
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton)
    assert bar.selectedText() == bar.text() == "https://example.org"
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton)          # a második kattintás már csak a kurzort teszi le
    assert not bar.hasSelectedText() and bar.text() == "https://example.org"
    bar.selectAll()
    QTest.keyClicks(bar, "pelda")                             # a gépelés lecseréli a kijelölt címet
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton)
    assert bar.text() == "pelda" and not bar.hasSelectedText()
    QTest.keyClick(bar, Qt.Key.Key_Escape)
    assert bar.text() == "https://example.org"
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton)
    assert bar.all_selected()
    bar.close()


def test_oldal_es_kozos_chat(shared_ctrl, app, tmp_path, monkeypatch):
    ctrl = shared_ctrl
    w = ctrl.window
    w.select(w.home_index)
    ctrl.show_settings("home")
    app.processEvents()
    assert w.stack.currentWidget() is w.settings_page
    assert w.settings_form.isVisible() and not w.settings_form.isWindow()
    w.settings_form.reject()
    assert w.stack.currentWidget() is w.home_page
    ctrl.show_settings("send")
    assert w.settings_form.tabs.currentIndex() == 3
    w.settings_form.accept()
    assert w.stack.currentWidget() is w.home_page
    dash = w.home_page.dash
    chat = w.remote_page.chat
    dash.hide_card("messages")                          # alapból rejtett, de egy korábbi próba megjeleníthette
    dash.show_card("messages")
    assert chat.parentWidget() is w.home_page.c_messages
    monkeypatch.setattr(ctrl, "_wormhole", lambda: "wormhole")
    monkeypatch.setattr(chat, "ready", True)
    path = tmp_path / "proba.txt"
    path.write_text("teszt")
    ctrl.send_path(str(path))
    assert chat.parentWidget() is w.remote_page and chat.attachment == (str(path), "")
    w.select(w.home_index)
    assert chat.parentWidget() is w.home_page.c_messages and chat.attachment[0] == str(path)
    chat._clear_attachment()
    dash.hide_card("messages")


def test_megosztott_memoria(tmp_path, monkeypatch):
    from kapocs.folyamatok import ProcessSampler
    import os
    root = str(os.getpid())
    sampler = ProcessSampler(proc=str(tmp_path), gpu=False)
    rows = {}
    for pid, comm, parent in [(root, "python3", "1"), ("99990", "QtWebEngineProc", root)]:
        path = tmp_path / pid
        path.mkdir()
        (path / "smaps_rollup").write_text("Rss: 4096 kB\nPss: 1536 kB\nPss_Anon: 512 kB\n")
        rows[pid] = dict(comm=comm, ppid=parent, app="other", ticks=1, rb=0, wb=0, rss=4194304)
    monkeypatch.setattr(sampler, "_scan", lambda: rows)
    entry, = sampler.sample()
    assert entry["rss"] == 8388608 and entry["mem"] == 3145728


def test_beallitasok_a_talca_menujebol(shared_ctrl, app):
    """A menüpont lapnév helyett a jelölt állapotát (False) adja át; ettől hiba jött, ha még nem volt nyitva."""
    from PyQt6.QtGui import QAction
    w = shared_ctrl.window
    w.select(w.home_index)
    if w.settings_form is not None:
        w.settings_form.reject()
        app.processEvents()
    action = QAction("Beállítások…")
    action.triggered.connect(shared_ctrl.show_settings)
    action.trigger()
    app.processEvents()                                    # a showEvent hibáját a conftest is elkapja
    assert w.settings_form.isVisible() and w.stack.currentIndex() == w.settings_index
    w.settings_form.reject()
    app.processEvents()
    assert w.settings_form is None and w.stack.currentIndex() == w.home_index
