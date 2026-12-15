"""A 3.1.9 újdonságai: ütközés másoláskor, húzás mappába, üvegárnyalat, webkártya, felső könyvjelzők, túrbó."""
import os
import sqlite3
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QEvent, QMimeData, QPointF, QSettings, Qt, QUrl
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest


def _write(path, text="x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def _read(path):
    with open(path) as f:
        return f.read()


def _wait(app, test, seconds=8):
    end = time.time() + seconds
    while not test() and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    return test()


def _transfer(app, paths, dest, move, choice, every=False):
    from kapocs.fajlkezelo import FileOps
    from kapocs.utkozes import transfer
    ops, asked = FileOps(), []

    def ask(_parent, path, _dest, more):
        asked.append((os.path.basename(path), more))
        return choice, every
    started = transfer(ops, None, paths, dest, move, ask)
    assert _wait(app, lambda: not ops.busy)
    return started, asked


def test_betus_nev(tmp):
    from kapocs.utkozes import lettered_path
    os.makedirs(os.path.join(tmp, "Mappa 1"))
    assert lettered_path(tmp, "Mappa 1", True) == os.path.join(tmp, "Mappa 1a")
    os.makedirs(os.path.join(tmp, "Mappa 1a"))
    assert lettered_path(tmp, "Mappa 1", True) == os.path.join(tmp, "Mappa 1b")
    assert lettered_path(tmp, "kép.jpg").endswith("/képa.jpg")
    assert lettered_path(tmp, "mentés.tar.gz").endswith("/mentésa.tar.gz")
    assert lettered_path(tmp, "v1.2", True).endswith("/v1.2a")


def test_ugyanoda_masolas_atnevez_vagy_marad(app, tmp):
    folder = os.path.join(tmp, "Mappa 1")
    _write(os.path.join(folder, "a.txt"), "eredeti")
    assert _transfer(app, [folder], tmp, False, "rename") == (True, [("Mappa 1", 0)])
    assert _read(os.path.join(tmp, "Mappa 1a", "a.txt")) == "eredeti"
    _transfer(app, [folder], tmp, False, "overwrite")             # önmagára: nem sérülhet
    assert _read(os.path.join(folder, "a.txt")) == "eredeti"
    started, _ = _transfer(app, [folder], tmp, False, None)
    assert not started and sorted(os.listdir(tmp)) == ["Mappa 1", "Mappa 1a"]


@pytest.mark.parametrize("same_disk", (True, False))
@pytest.mark.parametrize("move", (True, False))
def test_felulirasnal_a_mappak_osszeolvadnak(app, tmp, monkeypatch, move, same_disk):
    from kapocs.fajlkezelo import FileOps
    monkeypatch.setattr(FileOps, "_same_fs", staticmethod(lambda a, b: same_disk))
    src, dest = os.path.join(tmp, "x", "M"), os.path.join(tmp, "cel")
    _write(os.path.join(src, "közös.txt"), "új")
    _write(os.path.join(src, "al", "b.txt"), "b")
    _write(os.path.join(dest, "M", "közös.txt"), "régi")
    _write(os.path.join(dest, "M", "marad.txt"), "marad")
    _transfer(app, [src], dest, move, "overwrite")
    out = os.path.join(dest, "M")
    assert _read(os.path.join(out, "közös.txt")) == "új" and _read(os.path.join(out, "al", "b.txt")) == "b"
    assert _read(os.path.join(out, "marad.txt")) == "marad"
    assert os.path.exists(src) is not move
    assert not [n for n in os.listdir(out) if n.startswith(".kapocs-")]


def test_felulirasnal_a_forrast_tartalmazo_mappa_vedett(app, tmp):
    inner = os.path.join(tmp, "X", "X")
    _write(os.path.join(inner, "a.txt"), "a")
    _transfer(app, [inner], tmp, True, "overwrite")
    assert _read(os.path.join(inner, "a.txt")) == "a"


def test_kihagyas_es_tobbire_is(app, tmp):
    dest = os.path.join(tmp, "cel")
    paths = []
    for name in ("a", "b", "c"):
        paths.append(os.path.join(tmp, name))
        _write(paths[-1], "új")
        if name != "c":
            _write(os.path.join(dest, name), "régi")
    _, asked = _transfer(app, paths, dest, False, "skip", every=True)
    assert asked == [("a", 1)]
    assert [_read(os.path.join(dest, n)) for n in "abc"] == ["régi", "régi", "új"]


def test_huzas_mappara(app, tmp):
    from PyQt6.QtWidgets import QTreeView
    from kapocs.fajlkezelo import HuFileModel
    from kapocs.utkozes import FolderDrop
    _write(os.path.join(tmp, "fajl.txt"))
    os.makedirs(os.path.join(tmp, "Cél"))
    view = QTreeView()
    model = HuFileModel(view)
    view.setModel(model)
    view.setRootIndex(model.setRootPath(tmp))
    view.resize(500, 300)
    view.show()
    folder, file = os.path.join(tmp, "Cél"), os.path.join(tmp, "fajl.txt")
    assert _wait(app, lambda: view.visualRect(model.index(file)).height() > 0 and model.rowCount(view.rootIndex()) == 2)
    calls = []
    drop = FolderDrop(view, model, lambda *args: calls.append(args))

    class Event:
        def __init__(self, kind, path, modifiers=Qt.KeyboardModifier.NoModifier):
            self.kind, self.mods, self.accepted = kind, modifiers, None
            self.pos = QPointF(view.visualRect(model.index(path)).center())
            self.mime = QMimeData()
            self.mime.setUrls([QUrl.fromLocalFile(file)])
        type = lambda self: self.kind
        source = lambda self: view
        mimeData = lambda self: self.mime
        position = lambda self: self.pos
        modifiers = lambda self: self.mods
        setDropAction = lambda self, action: None
        accept = lambda self: setattr(self, "accepted", True)
        ignore = lambda self: setattr(self, "accepted", False)

    T = QEvent.Type
    move = Event(T.DragMove, folder)
    assert drop.eventFilter(None, move) and move.accepted and drop.mark.isVisible()
    over_file = Event(T.DragMove, file)
    assert drop.eventFilter(None, over_file) and over_file.accepted is False
    drop.eventFilter(None, Event(T.Drop, folder))
    drop.eventFilter(None, Event(T.Drop, folder, Qt.KeyboardModifier.ControlModifier))
    drop.eventFilter(None, Event(T.Drop, file))
    assert calls == [([file], folder, True), ([file], folder, False)]
    assert drop.target(view.visualRect(model.index(folder)).center(), [folder])[0] == ""   # önmagába nem
    view.close()


def _contrast(a, b):
    def light(c):
        values = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
        return .2126 * values[0] + .7152 * values[1] + .0722 * values[2]
    first, second = sorted((light(a), light(b)), reverse=True)
    return (first + .05) / (second + .05)


def test_uveg_arnyalata_olvashato_marad():
    import re
    from PyQt6.QtGui import QColor
    from kapocs.common import glass_color, set_glass_shade
    from kapocs.kezdolap_elemek import home_style
    try:
        assert glass_color(28, 33, 40, 175, True).getRgb() == (28, 33, 40, 175)      # középen: az eredeti
        for dark in (True, False):
            base = (28, 33, 40, 175) if dark else (255, 255, 255, 150)
            shades = []
            for value in (0, 50, 100):
                set_glass_shade(value)
                glass = glass_color(*base, dark)
                shades.append(glass.lightness())
                muted = QColor(re.search(r'muted="true"\] \{ color: (#\w+)', home_style(True, dark)).group(1))
                solid = QColor(glass.red(), glass.green(), glass.blue())
                assert _contrast(solid, muted) >= 4.5, (dark, value)
            assert shades[0] >= shades[1] > shades[2]
        set_glass_shade("rossz")
        assert glass_color(1, 2, 3, 4, True).getRgb() == (1, 2, 3, 4)
    finally:
        set_glass_shade(50)


@pytest.fixture
def card(app, tmp_path):
    from PyQt6 import sip
    from kapocs.kezdolap_web import WebCard, new_webcard
    settings = QSettings(str(tmp_path / "kartya.ini"), QSettings.Format.IniFormat)
    c = WebCard(new_webcard("http://localhost:9"), settings=settings)
    c.resize(1000, 600)
    yield c
    c.shutdown()
    sip.delete(c)


def test_webkartya_lapok_szine_menuje_es_valtasa(card, app):
    second, third = card._new_tab(), card._new_tab()
    colors = [card.tabs.tabBar().color(i).name() for i in range(3)]
    assert len(set(colors)) == 3
    assert [a.text() for a in card.tab_menu(1).actions()] == ["Lap duplikálása", "Lap némítása", "Lap bezárása"]
    assert all(not a.icon().isNull() for a in card.tab_menu(1).actions())
    card.toggle_mute(1)
    assert second.page().isAudioMuted() and not third.page().isAudioMuted()
    assert card.tab_menu(1).actions()[1].text() == "Némítás feloldása"
    copy = card.duplicate_tab(0)
    assert card.tabs.indexOf(copy) == 1 and card.view is copy and card.tabs.count() == 4
    card.tabs.setCurrentIndex(3)
    card.step_tab(1)
    assert card.tabs.currentIndex() == 0
    card.step_tab(-1)
    assert card.tabs.currentIndex() == 3
    card.show()
    card.activateWindow()
    card.address.setFocus()
    app.processEvents()
    QTest.keyClick(card.address, Qt.Key.Key_PageDown, Qt.KeyboardModifier.ControlModifier)
    assert card.tabs.currentIndex() == 0
    QTest.keyClick(card.address, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    assert card.tabs.count() == 3


def test_webkartya_gombjai(card, app):
    from kapocs.kezdolap_web import DRIVE_URL
    row = card.home_btn.parentWidget()
    assert row is card.reload_btn.parentWidget()
    navigation = next(card.lay.itemAt(i).layout() for i in range(card.lay.count())
                      if card.lay.itemAt(i).layout() and card.lay.itemAt(i).layout().indexOf(card.home_btn) >= 0)
    at = navigation.indexOf(card.home_btn)
    assert navigation.indexOf(card.reload_btn) == at + 1
    names = [navigation.itemAt(at + 2 + i).widget().accessibleName() for i in range(3)]
    assert [n.split()[0] for n in names] == ["Gemini", "Claude", "ChatGPT"]
    assert card.menu_btn.text() == "Beállítások" and card.menu_btn.minimumWidth() >= 120
    assert card.bookmark_bar.add("hvg.hu", "HVG")              # a kártya tetején, a cím és a Beállítások között
    card.bookmark_bar.buttons[0].click()
    assert card.view.url().host() == "hvg.hu"
    before = card.tabs.count()
    card.assistant_btns["https://claude.ai/new"].click()
    assert card.tabs.count() == before + 1 and card.view.url().host() == "claude.ai"
    # a Drive gomb csak bejelentkezve látszik
    assert card.drive_btn.isHidden()
    card.settings.setValue("opt/gdrive", True)
    card._sync_drive()
    assert not card.drive_btn.isHidden()
    card.drive_btn.click()
    assert card.view.url().toString() == DRIVE_URL
    card._fill_menu()
    firefox = next(a for a in card.menu_btn.menu().actions() if a.text() == "Firefox").menu()
    firefox.actions()[0].trigger()
    assert card.view.url().host() == "accounts.firefox.com"


def test_google_bejelentkezes_a_sutikbol(app):
    from kapocs.weblapok import GoogleLogin
    login = GoogleLogin.__new__(GoogleLogin)
    cookie = lambda name, domain: SimpleNamespace(name=lambda: name, domain=lambda: domain)
    assert GoogleLogin._key(cookie(b"SID", ".google.com"))
    assert not GoogleLogin._key(cookie(b"SID", ".nemgoogle.com"))
    assert not GoogleLogin._key(cookie(b"NID", ".google.com"))
    del login


def test_cimsor_kattintasra_urul(card, app):
    card.show()
    app.processEvents()
    card.address.setText("https://example.org/")
    card.address.setModified(False)
    QTest.mouseClick(card.address, Qt.MouseButton.LeftButton)
    assert card.address.text() == "" and card.address.isModified()


def test_eger_oldalgomb_a_webkartyan_nem_valt_oldalt(shared_ctrl, app):
    w = shared_ctrl.window
    home = w.home_page
    web = home.add_webcard("http://localhost:9/lap", "Lap")
    try:
        w.select(w.downloads_index)
        w.select(w.home_index)
        app.processEvents()
        home.home_scroll.ensureWidgetVisible(web)
        app.processEvents()
        steps = []
        web.view.back = lambda: steps.append("vissza")
        web.view.forward = lambda: steps.append("előre")

        def press(widget, button):
            """A valódi esemény az ablakhoz (QWindow) érkezik, nem a felületelemhez."""
            handle = w.windowHandle()
            local = QPointF(widget.mapTo(w, widget.rect().center()))
            event = QMouseEvent(QEvent.Type.MouseButtonPress, local, w.mapToGlobal(local), button, button,
                                Qt.KeyboardModifier.NoModifier)
            return w.eventFilter(handle, event)

        assert press(web.address, Qt.MouseButton.BackButton)
        assert press(web.address, Qt.MouseButton.ForwardButton)
        assert steps == ["vissza", "előre"] and w.stack.currentIndex() == w.home_index
        # a bal oldali oldalon viszont a Kapocs oldalai között lép
        w.select(w.downloads_index)
        app.processEvents()
        assert w.web_panel.card is web
        press(web.address, Qt.MouseButton.BackButton)
        assert steps[-1] == "vissza" and w.stack.currentIndex() == w.downloads_index
        press(w.downloads_page.stats, Qt.MouseButton.BackButton)
        assert w.stack.currentIndex() == w.home_index
    finally:
        w.select(w.home_index)
        home.remove_webcard(web.data["id"])


def test_felso_konyvjelzok(app, tmp_path):
    from kapocs.konyvjelzo_sav import BookmarkBar, dropped_url, load
    settings = QSettings(str(tmp_path / "sav.ini"), QSettings.Format.IniFormat)
    opened = []
    bar = BookmarkBar(settings, opened.append)
    bar.resize(600, 40)
    bar.show()
    assert bar.hint.isVisible()
    mime = QMimeData()
    mime.setUrls([QUrl("https://hvg.hu/itthon")])
    mime.setData("application/x-kapocs-title", "Itthon – hírek".encode())
    assert dropped_url(mime) == ("https://hvg.hu/itthon", "Itthon – hírek")
    bad = QMimeData()
    bad.setUrls([QUrl("file:///etc/passwd")])
    assert dropped_url(bad) == ("", "")
    assert bar.add(*dropped_url(mime)) and bar.add("portfolio.hu") and not bar.add("https://hvg.hu/itthon")
    assert not bar.hint.isVisible()
    bar.buttons[1].click()
    assert opened == ["https://portfolio.hu"]
    assert bar.update_item(0, "javascript:alert(1)", "x") and bar.update_item(0, "portfolio.hu", "x")
    assert bar.update_item(0, "telex.hu", "Telex") == ""
    assert load(settings) == [{"url": "https://telex.hu", "title": "Telex"},
                              {"url": "https://portfolio.hu", "title": "portfolio.hu"}]
    assert [a.text() for a in bar.menu(0).actions()] == ["Megnyitás új lapon", "Szerkesztés…", "Törlés"]
    for n in range(20):
        bar.add(f"https://oldal{n}.hu")
    bar.resize(200, 40)
    app.processEvents()
    assert bar.more.isVisible() and sum(b.isVisible() for b in bar.buttons) == bar.shown < 22
    bar.remove(0)
    assert load(settings)[0]["title"] == "portfolio.hu"
    bar.close()


def test_firefox_profil_konyvjelzoi(tmp_path):
    from kapocs.firefox_import import newest_profile, read_profile
    profile = tmp_path / ".mozilla/firefox/abc.default"
    profile.mkdir(parents=True)
    path = str(profile / "places.sqlite")
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE moz_places (id INTEGER, url TEXT)")
    db.execute("CREATE TABLE moz_bookmarks (id INTEGER, type INTEGER, fk INTEGER, parent INTEGER, position INTEGER, title TEXT, guid TEXT)")
    db.executemany("INSERT INTO moz_places VALUES (?,?)", [(1, "https://hvg.hu/"), (2, "place:sort=8"), (3, "https://telex.hu/")])
    db.executemany("INSERT INTO moz_bookmarks VALUES (?,?,?,?,?,?,?)", [
        (1, 2, None, 0, 0, "", "root________"), (2, 2, None, 1, 0, "toolbar", "toolbar_____"),
        (3, 2, None, 2, 0, "Hírek", "aaaaaaaaaaaa"), (4, 1, 1, 3, 0, "HVG", "b"), (5, 1, 2, 2, 1, "Okos", "c"),
        (6, 2, None, 1, 1, "tags", "tags________"), (7, 2, None, 6, 0, "címke", "d"), (8, 1, 3, 7, 0, None, "e"),
        (9, 1, 3, 2, 2, "Telex", "f")])
    db.commit()
    db.close()
    assert newest_profile(str(tmp_path)) == path and newest_profile(str(tmp_path / "nincs")) == ""
    result = read_profile(path, ["https://telex.hu"])
    assert result.items == {"https://hvg.hu/": ("HVG", "Eszköztár/Hírek")}
    assert result.duplicates == 1 and result.skipped == 1


def test_utemezo_allapotanak_olvasasa():
    from kapocs.turbo import is_turbo, parse_status, restore_command
    assert parse_status("no scx scheduler running") == dict(sched="", mode="", args=[])
    gaming = parse_status("running Bpfland in Gaming mode")
    assert gaming == dict(sched="bpfland", mode="gaming", args=[])
    assert not is_turbo(gaming)                            # az új Gaming profil minden magot használ
    assert is_turbo(parse_status('running Bpfland with arguments "-m performance"'))
    assert is_turbo(parse_status("running Lavd in Gaming mode"))
    assert parse_status("running Flash with its own defaults") == dict(sched="flash", mode="", args=[])
    assert parse_status("valami más") is None
    assert restore_command({}) == ["stop"]
    assert restore_command(gaming) == ["switch", "--sched", "bpfland", "--mode", "gaming"]
    assert restore_command(dict(sched="flash", mode="", args=["-s", "20000"])) == [
        "switch", "--sched", "flash", "--args=-s,20000"]


def test_turbo_gomb(app, tmp_path, monkeypatch):
    from kapocs.turbo import CHOICE_KEY, TurboButton
    state, log = tmp_path / "allapot", tmp_path / "naplo"
    state.write_text("running Cosmos in Auto mode")
    tool = tmp_path / "scx"
    tool.write_text(f"""#!/bin/sh
if [ "$1" = get ]; then cat "{state}"; exit; fi
echo "$@" >> "{log}"
case "$*" in
  *hiba*) echo "nem megy" >&2; exit 1;;
  "stop") echo "no scx scheduler running" > "{state}";;
  *bpfland*) echo 'running Bpfland with arguments "-m performance"' > "{state}";;
  *lavd*) echo 'running Lavd with arguments "--performance"' > "{state}";;
  *cosmos*) echo "running Cosmos in Auto mode" > "{state}";;
esac
""")
    tool.chmod(0o755)
    settings = QSettings(str(tmp_path / "t.ini"), QSettings.Format.IniFormat)
    button = TurboButton(settings, "#333333", command=str(tool))
    button.click()
    assert _wait(app, lambda: button.isChecked())
    button._choose("lavd")                                  # bekapcsolva rögtön átvált
    assert _wait(app, lambda: button.status["sched"] == "lavd" and button.proc is None)
    button.click()
    assert _wait(app, lambda: not button.isChecked() and button.status["sched"] == "cosmos" and button.proc is None)
    assert log.read_text().splitlines() == [
        "switch --sched bpfland --args=-m,performance", "switch --sched lavd --args=--performance",
        "switch --sched cosmos --mode auto"]
    state.write_text("no scx scheduler running")
    button.click()
    assert _wait(app, lambda: button.isChecked() and button.proc is None)
    button.click()
    assert _wait(app, lambda: not button.isChecked() and button.proc is None)
    assert log.read_text().splitlines()[-2:] == ["start --sched lavd --args=--performance", "stop"]
    assert [a.isChecked() for a in button.menu_for_choice().actions()] == [False, True]
    assert settings.value(CHOICE_KEY) == "lavd"
    shown = []
    monkeypatch.setattr("kapocs.turbo.QMessageBox.information", lambda *args: shown.append(args))
    missing = TurboButton(settings, "#333333", command="nincs-ilyen-parancs")
    missing.click()
    assert shown and "scx-tools" in shown[0][2] and not missing.isChecked()


def test_szolgaltato_rovid_neve():
    from kapocs.tarhely_nev import provider
    name = lambda url, referrer="", page="": provider(SimpleNamespace(url=url, referrer=referrer, page=page))
    assert name("https://prx-12.cdn-kiszolgalo.example/x.zip", page="https://k2s.cc/file/abc") == "k2s"
    assert name("https://s5.example.net/x", referrer="https://www.fastfile.cc/f/1") == "fastfile"
    assert name("https://pr12.rapidgator.net/x") == "rapidgator" and name("https://rg.to/x") == "rapidgator"
    assert name("https://str-10.filestore.app/x", referrer="https://www.google.com/") == "filestore"
    assert name("https://letoltes.valami.co.uk/x") == "valami" and name("http://192.168.1.5/x") == "192.168.1.5"
    assert name("http://localhost/x") == "localhost" and name("") == ""


def test_szolgaltato_a_kartyan(app, tmp_path):
    from kapocs.letoltes import Download, DownloadManager, DownloadsPage
    manager = DownloadManager(store=str(tmp_path / "x.json"), autostart=False)
    manager.items = [Download(manager, id="a", url="https://cdn.example/x.zip", referrer="https://fastfile.cc/f/1",
                              state="running", done=10, total=100)]
    page = DownloadsPage(None, manager)
    assert page.cards_by_id["a"].detail.text().startswith("fastfile  ·  Hátra")
    page.deleteLater()
    manager.deleteLater()


def test_programablak_uvegkerete(app, monkeypatch):
    from PyQt6.QtCore import QRect
    from PyQt6.QtWidgets import QHBoxLayout, QWidget
    from kapocs.common import FRAME
    from kapocs.desktop import programablak
    monkeypatch.setattr(programablak, "QDBusConnection", SimpleNamespace(
        sessionBus=lambda: SimpleNamespace(registerObject=lambda *args: True, baseService=lambda: ":1.5",
                                           unregisterObject=lambda path: None),
        RegisterOption=SimpleNamespace(ExportAllSlots=0)))
    monkeypatch.setattr(programablak, "_unload", lambda name: None)
    scripts = []
    monkeypatch.setattr(programablak, "_run_script", lambda name, source: scripts.append(source) or True)
    window = QWidget()
    window.resize(900, 500)
    window.central, window.side = QWidget(window), QWidget(window)
    window.central.resize(900, 500)
    window.ctrl = SimpleNamespace(locked=False, opt=lambda key, default: default)
    window.home_page = SimpleNamespace(header_layout=QHBoxLayout(QWidget(window)))
    window.home_page.header_layout.addWidget(QWidget())
    window.show()
    manager = programablak.QuickWindows(window)
    try:
        pane = QRect(window.central.mapToGlobal(window.central.rect().center()), window.central.size() / 4)
        manager.arm(dict(kind="app", label="Minta", target="/nincs/minta.desktop"), pane)
        token = next(iter(manager.entries))
        assert f'"width": {pane.width() - 2 * FRAME}' in scripts[0] and "frameGeometryChanged" in scripts[0]
        manager.windowEvent(token, "open", "w1")
        assert manager.frame is None
        manager.windowEvent(token, "framed", "w1")
        assert manager.frame.isVisible() and manager.frame.size() == pane.size()
        assert manager.frame.mapToGlobal(manager.frame.rect().topLeft()) == pane.topLeft()
        manager.windowEvent(token, "unframed", "w1")        # elhúzták vagy kis méretűre tették
        assert not manager.frame.isVisible()
        manager.windowEvent(token, "framed", "w1")
        window.ctrl.locked = True
        manager.show_frame()
        assert not manager.frame.isVisible()
    finally:
        app.removeEventFilter(manager)
        app.aboutToQuit.disconnect(manager.close)
        window.close()


def test_torrent_szamai(app):
    from kapocs.torrent import TorrentItem, torrent_available
    if not torrent_available():
        pytest.skip("libtorrent nélkül")
    import libtorrent as lt
    from kapocs.torrent import TorrentEngine
    states = lt.torrent_status.states
    item = TorrentItem(None, state="running", name="Minta")
    status = SimpleNamespace(state=states.downloading, has_metadata=False, total_wanted=1000, total_wanted_done=400,
                             progress=0.4, flags=0, download_payload_rate=10, upload_payload_rate=5, num_seeds=3,
                             num_peers=5, num_complete=120, num_incomplete=-1, list_seeds=8, list_peers=30,
                             all_time_upload=250)
    TorrentEngine._update(None, item, status)
    assert (item.seeds, item.swarm_seeds, item.peers, item.swarm_peers) == (3, 120, 2, 22)
    assert item.uploaded == 250


def test_visszaosztasi_korlat_harminc(app, tmp_path):
    from kapocs.letoltes import DownloadManager, MAX_SEEDS
    QSettings("kapocs", "kapocs")
    manager = DownloadManager(store=str(tmp_path / "x.json"), autostart=False)
    assert manager.max_seeds == MAX_SEEDS == 30
    manager.deleteLater()


def test_programablak_azonositoi(tmp_path):
    from kapocs.desktop.programablak import _app_ids, placement_script
    from PyQt6.QtCore import QRect
    entry = tmp_path / "org.kde.dolphin.desktop"
    entry.write_text("[Desktop Entry]\nName=Dolphin\nExec=env QT=1 /usr/bin/dolphin-bin %u\n")
    assert _app_ids(str(entry)) == ["dolphin", "dolphin-bin", "org.kde.dolphin"]
    flat = tmp_path / "com.example.Player.desktop"
    flat.write_text("[Desktop Entry]\nExec=/usr/bin/flatpak run --branch=stable com.example.Player @@u %U @@\n")
    ids = _app_ids(str(flat))
    assert "com.example.player" in ids and "flatpak" not in ids and "run" not in ids
    script = placement_script(ids, QRect(1, 2, 3, 4), "", "/x", "t")
    assert "windowActivated.connect(reused)" in script


def test_uzenet_effekt(app, tmp_path, monkeypatch):
    from kapocs import szoveg_effekt
    from kapocs.szoveg_effekt import TextIn, TextOut
    from kapocs.tavoli import RemotePage
    monkeypatch.delenv("KAPOCS_NO_INTRO", raising=False)
    monkeypatch.setattr(szoveg_effekt, "DURATION_MS", 120)
    settings = QSettings(str(tmp_path / "chat.ini"), QSettings.Format.IniFormat)
    page = RemotePage(SimpleNamespace(settings=settings, locked=False, opt=lambda k, d: d))
    page.resize(900, 700)
    page.show()
    chat = page.chat
    app.processEvents()
    chat._add("a" * 32, "Szia, megjött a csomag!", True, 5)
    assert chat.findChildren(TextIn)
    assert _wait(app, lambda: not chat.findChildren(TextIn), 3)
    chat._remove("a" * 32)
    assert not chat.messages and chat.findChildren(TextOut)
    assert _wait(app, lambda: not chat.findChildren(TextOut), 3)
    page.close()


def test_atlatszo_kezdolap_torli_az_elozo_kepet(app):
    """Görgetéskor a régi kép nem maradhat az áttetsző kártyák alatt."""
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QColor, QImage, QPainter, QRegion
    from PyQt6.QtWidgets import QWidget
    from kapocs.desktop.asztali_uveg import TransparentDesktopCentral
    central = TransparentDesktopCentral()
    central.resize(60, 40)
    central.transparent_home = True
    image = QImage(60, 40, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("red"))                              # az előző képkocka
    painter = QPainter(image)
    central.render(painter, QPoint(), QRegion(0, 0, 30, 40), QWidget.RenderFlag.DrawChildren)
    painter.end()
    assert image.pixelColor(10, 10).alpha() == 0
    assert image.pixelColor(50, 10) == QColor("red")       # csak a kért területet törli
