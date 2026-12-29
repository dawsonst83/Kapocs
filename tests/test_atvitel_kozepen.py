"""A másolás / áthelyezés ablaka az oldal közepén nyílik, a füle akkora, mint a többi."""
import json
import shutil
import subprocess

import pytest

STATS = dict(verb="Áthelyezés", move=True, n=1, count=1, dest="/mnt/b", src="/mnt/a/x.mkv", dst="/mnt/b/x.mkv",
             done=53, total=100, speed=1, avg=1, eta=9)


def _distance(dialog, page):
    """Waylanden csak a kompozitor ismeri a két ablak közös koordinátáit."""
    import os
    from PyQt6.QtCore import QObject, QPoint, QRect, pyqtSlot
    from PyQt6.QtWidgets import QApplication
    if not QApplication.platformName().startswith("wayland"):
        area = QRect(page.mapToGlobal(QPoint()), page.size())
        return (dialog.geometry().center() - area.center()).manhattanLength()

    from PyQt6.QtDBus import QDBusConnection
    from PyQt6.QtTest import QTest
    from kapocs.desktop.programablak import _run_script, _unload

    class Probe(QObject):
        @pyqtSlot(str)
        def report(self, data):
            positions.extend(json.loads(data))

    positions = []
    probe = Probe()
    bus = QDBusConnection.sessionBus()
    path = "/KapocsTest"
    name = f"kapocs-test-{os.getpid()}"
    assert bus.registerObject(path, "local.Geometry", probe, QDBusConnection.RegisterOption.ExportAllSlots)
    try:
        QTest.qWait(150)  # a KWin 80 ms múlva még egyszer igazít
        source = f"""
const windows = workspace.windowList().filter(w => w.pid === {os.getpid()});
const data = windows.map(w => {{
    const c = w.clientGeometry, f = w.frameGeometry;
    return [c.x, c.y, c.width, c.height, f.x + f.width / 2, f.y + f.height / 2];
}});
callDBus("{bus.baseService()}", "{path}", "local.Geometry", "report", JSON.stringify(data));
"""
        assert _run_script(name, source)
        for _ in range(100):
            if positions:
                break
            QTest.qWait(10)
    finally:
        _unload(name)
        bus.unregisterObject(path)

    def geometry(widget):
        matches = [p for p in positions if abs(p[2] - widget.width()) <= 2 and abs(p[3] - widget.height()) <= 2]
        assert len(matches) == 1, (widget.size(), positions)
        return matches[0]

    main = page.window()
    x, y, *_ = geometry(main)
    cx, cy = geometry(dialog)[4:]
    origin = page.mapTo(main, QPoint())
    return abs(cx - x - origin.x() - page.width() / 2) + abs(cy - y - origin.y() - page.height() / 2)


@pytest.mark.parametrize("which", ["files", "ftp"])
def test_az_oldal_kozepen_nyilik(shared_ctrl, app, which):
    w = shared_ctrl.window
    if which == "files":
        page, panel = w.files_page, w.files_page.transfer
        w.stack.setCurrentWidget(page)
    else:
        page, panel = w.ftp_page, w.ftp_page.transfer_panel
        w.select(w.ftp_index)
    app.processEvents()
    panel.update_stats(STATS)
    panel._appear()
    assert not panel.isVisible()
    panel.to_front()
    app.processEvents()
    assert panel.isVisible()
    assert _distance(panel, page) <= 4
    panel.finish("⛔ Áthelyezés megszakítva")
    panel._hide_now()
    w.select(w.home_index)
    app.processEvents()


def test_a_kerdesek_is_az_oldal_kozepen(shared_ctrl, app, tmp_path):
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QMessageBox
    from kapocs.elemek import confirm
    from kapocs.utkozes import transfer
    from kapocs.uvegkerdes import GlassConfirm
    w = shared_ctrl.window
    w.select(w.ftp_index)
    app.processEvents()
    page, off = w.ftp_page, []                                    # a look() mindig a mostani oldalt nézi

    def look():
        box = next(x for x in QApplication.topLevelWidgets() if isinstance(x, (QMessageBox, GlassConfirm)) and x.isVisible())
        try:
            off.append(_distance(box, page))
        finally:
            QTest.keyClick(box, Qt.Key.Key_Escape)
    QTimer.singleShot(100, look)
    assert not confirm(w, "Áthelyezed ide: /run/media/valaki/Egy hosszabb nevű meghajtó/Filmek?", True, center=page)
    for folder in ("a", "b"):                                     # ütközésnél feltett kérdés
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "x.txt").write_text(folder)
    QTimer.singleShot(100, look)
    assert not transfer(page.ops, w, [str(tmp_path / "a" / "x.txt")], str(tmp_path / "b"), True)
    assert (tmp_path / "b" / "x.txt").read_text() == "b" and (tmp_path / "a" / "x.txt").exists()
    page = w.files_page                                           # a meghajtók fájlkezelőjében a törlés is
    w.stack.setCurrentWidget(page)
    page.go(str(tmp_path / "a"))
    app.processEvents()
    page.selected = lambda: [str(tmp_path / "a" / "x.txt")]
    try:
        for ask in (page.trash, page.delete_forever):
            QTimer.singleShot(100, look)
            ask()
    finally:
        del page.selected
    assert (tmp_path / "a" / "x.txt").exists()
    assert len(off) == 4 and max(off) <= 12
    w.select(w.home_index)
    app.processEvents()


def test_a_ful_akkora_mint_a_tobbi(app):
    from PyQt6.QtGui import QIcon
    from kapocs.atvitel import TransferPanel, TransferTab
    from kapocs.desktop.programablak import HeaderTab
    panel = TransferPanel()
    tab, other = TransferTab(panel), HeaderTab("Google", QIcon())
    seen = []
    tab.appeared.connect(lambda: seen.append(not tab.isHidden()))
    for width in (220, 100):
        tab.set_width(width)
        other.set_width(width)
        assert tab.size() == other.size()
    panel.update_stats(STATS)
    panel._appear()
    assert seen == [True] and tab.text() == "53%" and tab.accessibleName() == "Áthelyezés 53%"
    tab.set_width(220)
    assert tab.text() == "Áthelyezés 53%"
    panel.finish("⛔ Áthelyezés megszakítva")
    panel._hide_now()
    assert seen == [True, False]
    for x in (tab, other, panel):
        x.deleteLater()


@pytest.mark.skipif(not shutil.which("node"), reason="nincs Node.js")
@pytest.mark.parametrize("mode", ["szulo", "lista", "kepernyo"])
def test_kwin_szkript_kozepre_tesz(mode):
    from kapocs.desktop.programablak import center_script
    source = center_script(7, "Áthelyezés", dict(width=1000, height=800), dict(x=100, y=50, width=600, height=700),
                           dict(x=20, y=30, width=1000, height=800) if mode == "kepernyo" else None)
    fake = """
const handlers = [];
const main = {pid: 7, caption: "Kapocs", frameGeometry: {x: 20, y: 10, width: 1000, height: 820},
              clientGeometry: {x: 20, y: 30, width: 1000, height: 800}};
const dialog = {pid: 7, caption: "Áthelyezés – 5% — Kapocs", transientFor: MODE === "szulo" ? main : null,
                frameGeometry: {x: 0, y: 0, width: 400, height: 300}};
const other = {pid: 8, caption: "Áthelyezés", frameGeometry: {x: 1, y: 1, width: 5, height: 5}};
const workspace = {windowList: () => MODE === "lista" ? [other, main, dialog] : [other, dialog],
    windowAdded: {connect: f => handlers.push(f), disconnect: f => handlers.splice(handlers.indexOf(f), 1)}};
""".replace("MODE", json.dumps(mode))
    end = "\nfor (const w of [other, dialog]) handlers.slice().forEach(f => f(w));" \
          "\nconsole.log(JSON.stringify([other.frameGeometry.x, dialog.frameGeometry, handlers.length]));"
    r = subprocess.run(["node", "-e", fake + source + end], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [1, dict(x=220, y=280, width=400, height=300), 0]


def test_sebesseggorbe_a_kezdolap_stilusaban(app, monkeypatch):
    from kapocs import kezdolap_elemek as ke
    from kapocs.atvitel import SpeedGraph
    g, bubbles = SpeedGraph(), []
    g.resize(591, g.height())
    monkeypatch.setattr(SpeedGraph, "_bubble", lambda self, p, pt, text, *a: bubbles.append((round(pt.x()), text)))
    monkeypatch.setattr(ke, "FANCY_CHARTS", [True])
    g.grab()                                                       # adat nélkül sem hibázik
    for i in range(300):
        g.push(90e6 if 100 <= i < 130 else 40e6, 45e6)
    g.push(10e6)
    assert len(g.curve()) == g.SMOOTH and g.curve()[-1] == 10e6
    g.grab()
    assert len(bubbles) == 2 and bubbles[0][0] < bubbles[1][0] and bubbles[0][1] != bubbles[1][1]
    bubbles.clear()
    g.clear()
    for v in (1e6, 2e6, 3e6):                                      # a csúcs a mostani érték: egy buborék elég
        g.push(v)
    g.grab()
    assert len(bubbles) == 1
    monkeypatch.setattr(ke, "FANCY_CHARTS", [False])               # kikapcsolt lágy grafikonoknál az egyszerű vonal
    g.grab()
    assert len(bubbles) == 1
    g.deleteLater()
