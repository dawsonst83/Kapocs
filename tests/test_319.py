"""A 3.1.9 újdonságai: ütközés másoláskor, húzás mappába, üvegárnyalat, webkártya, felső könyvjelzők, túrbó."""
import os
import sqlite3
import sys
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QEvent, QMimeData, QPoint, QPointF, QSettings, Qt, QUrl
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


def test_sajat_hatterkep_elesen(app, tmp_path):
    from PyQt6.QtGui import QColor, QImage, QPainter
    from kapocs.ablak import GlassCentral, background_blur
    path = str(tmp_path / "csikos.png")
    img = QImage(800, 400, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    for x in range(0, 800, 8):
        p.fillRect(x, 0, 4, 400, QColor("black"))
    p.end()
    assert img.save(path)
    central = GlassCentral()
    central.resize(800, 400)

    def spread():
        row = central.background().toImage()
        values = [row.pixelColor(x, 200).lightness() for x in range(200, 400)]
        return max(values) - min(values)
    central.configure(True, "image", image=path, blur=False)
    sharp = central.background()
    assert spread() > 180 and central.background() is sharp        # éles, és nem rajzolja újra feleslegesen
    central.configure(True, "image", image=path, blur=True)
    assert spread() < 40
    central.resize(300, 500)                                       # más arányú ablakot is kitölt
    central.configure(True, "image", image=path, blur=False)
    assert central.background().deviceIndependentSize().toSize() == central.size()
    settings = QSettings(str(tmp_path / "h.ini"), QSettings.Format.IniFormat)
    assert not background_blur(settings, "image") and background_blur(settings, "wallpaper")
    settings.setValue("glass/blur", True)
    assert background_blur(settings, "image")
    central.deleteLater()


def test_uveg_atlatszosaga(shared_ctrl, app):
    from kapocs.beallitasok import SettingsDialog
    from kapocs.common import GLASS_CLEAR_KEY, glass_clear, glass_color, set_glass_clear
    from kapocs.kezdolap_elemek import home_style
    try:
        assert glass_clear() == 0 and glass_color(28, 33, 40, 175, True).alpha() == 175
        set_glass_clear(50)
        assert glass_color(28, 33, 40, 175, True).alpha() == 88
        set_glass_clear(100)
        assert glass_color(28, 33, 40, 175, True).alpha() == 0
        assert glass_color(53, 56, 76, 195, True, solid=True).alpha() == 195     # a kinyíló sáv olvasható marad
        for dark in (True, False):
            assert ",0)" in home_style(True, dark) and "palette(base)" in home_style(False, dark)
        set_glass_clear("rossz")
        assert glass_clear() == 0
        dialog = SettingsDialog(shared_ctrl)
        dialog.clear_btn.click()
        assert dialog.glass_clear.value() == 100 and dialog.clear_label.text() == "100%"
        from PyQt6.QtTest import QTest
        QTest.qWait(150)
        assert glass_clear() == 100                        # azonnali előnézet
        dialog.reject()
        assert glass_clear() == 0                          # Mégse: vissza
        assert not shared_ctrl.settings.contains(GLASS_CLEAR_KEY)
        dialog.deleteLater()
    finally:
        set_glass_clear(0)
        shared_ctrl.window.apply_glass()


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
    assert navigation.indexOf(card.drive_btn) == at + 2 and navigation.indexOf(card.new_tab_btn) == at + 3
    # a címsor előtt csak a titkosítatlan oldalak jelzése van, ami itt nem látszik
    assert navigation.indexOf(card.insecure) == at + 4 and card.insecure.isHidden()
    assert navigation.indexOf(card.address) == at + 5
    assert navigation.indexOf(card.video_btn) > navigation.indexOf(card.address)
    assert card.menu_btn.text() == "Beállítások" and card.menu_btn.minimumWidth() >= 120
    assert card.bookmark_bar.add("hvg.hu", "HVG")              # a kártya tetején, a cím és a Beállítások között
    card.bookmark_bar.buttons[0].click()
    assert card.view.url().host() == "hvg.hu"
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


def test_cimsor_kattintasra_kijelolodik(card, app):
    card.show()
    app.processEvents()
    card.address.setText("https://example.org/")
    card.address.setModified(False)
    QTest.mouseClick(card.address, Qt.MouseButton.LeftButton)
    assert card.address.selectedText() == "https://example.org/" and not card.address.isModified()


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

        def reachable():
            """Lassú gépen a lapváltás még tarthat: addig nem a webkártya van a mutató alatt."""
            under = w.childAt(web.address.mapTo(w, web.address.rect().center()))
            return under is not None and (under is web or web.isAncestorOf(under))

        for _ in range(500):
            if reachable():
                break
            QTest.qWait(20)
        assert reachable()
        assert press(web.address, Qt.MouseButton.BackButton)
        assert press(web.address, Qt.MouseButton.ForwardButton)
        assert steps == ["vissza", "előre"] and w.stack.currentIndex() == w.home_index
        # a bal oldali oldalon viszont a Kapocs oldalai között lép
        w.select(w.downloads_index)
        app.processEvents()
        assert w.web_panel.card is web
        for _ in range(500):
            if reachable():
                break
            QTest.qWait(20)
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
        manager.windowEvent(token, "open", "w0")              # ideiglenes ablak helyett az igazi
        assert manager.entries[token]["id"] == "w0"
        manager.windowEvent(token, "open", "w1")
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


KWIN = """
function Signal() { this.list = []; }
Signal.prototype.connect = function (f) { this.list.push(f); };
Signal.prototype.disconnect = function (f) { this.list = this.list.filter(g => g !== f); };
Signal.prototype.emit = function () { for (const f of this.list.slice()) f.apply(null, arguments); };
var calls = [];
function callDBus(service, path, face, method, token, event, id) { calls.push(event + ":" + id); }
function QTimer() { this.timeout = new Signal(); QTimer.all.push(this); }
QTimer.all = [];
QTimer.prototype.start = function () { this.on = true; };
QTimer.prototype.stop = function () { this.on = false; };
function makeWindow(id, extra) {
    const w = Object.assign({internalId: id, normalWindow: true, fullScreen: false, desktopFileName: "", pid: 4242,
        resourceClass: "", caption: "", moveable: true, resizeable: true, minimized: false, transient: false,
        move: false, resize: false, setMaximize() {}, frameGeometryChanged: new Signal()}, extra);
    let box = w.tiny ? {x: 80, y: 40, width: 120, height: 80} : {x: 80, y: 40, width: 1690, height: 900};
    Object.defineProperty(w, "frameGeometry", {get() { return box; },
        set(v) { box = v; w.frameGeometryChanged.emit(); }});
    return w;
}
var windows = [];
var workspace = {windowAdded: new Signal(), windowActivated: new Signal(), windowRemoved: new Signal(),
    activeWindow: null, windowList: () => windows, stackingOrder: windows};
"""


def test_programablak_barmilyen_programot_a_helyere_tesz(app, tmp_path):
    """A KWin-szkript valódi futtatása (ugyanaz a JavaScript-motor), utánzott ablakkezelővel."""
    qml = pytest.importorskip("PyQt6.QtQml")
    from PyQt6.QtCore import QRect
    from kapocs.desktop.programablak import _app_ids, _app_title, placement_script
    entry = tmp_path / "doublecmd.desktop"
    entry.write_text("[Desktop Entry]\nName=Double Commander\nExec=doublecmd %F\n")
    ids, title = _app_ids(str(entry)), _app_title(str(entry))
    pane = QRect(1728, 100, 1696, 1320)

    def run(window, **options):
        engine = qml.QJSEngine()
        source = placement_script(ids, pane, ":1.5", "/x", "t", title=title, **options)
        for code in (KWIN + f"var w = makeWindow('w1', {window});" + ("windows.push(w);" if options else ""), source):
            result = engine.evaluate(code)
            assert not result.isError(), result.toString()
        value = lambda code: engine.evaluate(code).toVariant()
        if not options:
            engine.evaluate("workspace.windowAdded.emit(w)")
        return value
    box = "[w.frameGeometry.x, w.frameGeometry.y, w.frameGeometry.width, w.frameGeometry.height].join()"
    place = "1728,100,1696,1320"
    for window in ("{resourceClass: 'doublecmd'}", "{resourceClass: 'Double-Commander'}",
                   "{desktopFileName: '/usr/share/applications/doublecmd.desktop'}",
                   "{resourceClass: 'valami', caption: 'Double Commander 1.2.11~423'}"):
        value = run(window)
        assert value(box) == place and "geometry:w1|1728,100,1696,1320" in value("calls.join()"), window
    # visszaugrik a saját elmentett helyére: vissza a kijelöltre; ha a felhasználó húzza, nem szól bele
    value = run("{resourceClass: 'doublecmd'}")
    value("w.frameGeometry = {x: 80, y: 40, width: 1690, height: 900}")
    assert value(box) == place
    value("w.move = true; w.frameGeometry = {x: 5, y: 5, width: 600, height: 400}")
    assert value(box) == "5,5,600,400"
    # először ideiglenes ablak jön, az eltűnik, és csak utána az igazi: azt kell a helyére tenni
    second = """var w2 = makeWindow('w2', {resourceClass: 'doublecmd'}); windows.push(w2); workspace.windowAdded.emit(w2);
        [w2.frameGeometry.x, w2.frameGeometry.y, w2.frameGeometry.width, w2.frameGeometry.height].join()"""
    ticks = "QTimer.all.slice().forEach(t => { if (t.on) t.timeout.emit(); });"
    value = run("{resourceClass: 'doublecmd'}")
    value("workspace.windowRemoved.emit(w)")
    assert "closed" not in value("calls.join()")
    assert value(second) == place and "open:w2" in value("calls.join()") and "geometry:w2|1728,100,1696,1320" in value("calls.join()")
    value(ticks)
    assert "closed" not in value("calls.join()")                          # az ideiglenes nem számít bezárásnak
    # az ideiglenes ablak megmarad, de apró
    value = run("{resourceClass: 'doublecmd', tiny: true}")
    assert value(second) == place
    # rendes ablak mellé nyitott második: az elsőt követi tovább
    value = run("{resourceClass: 'doublecmd'}")
    assert value(second) == "80,40,1690,900"
    # utólagos mentés: a középen maradt ablakot is megtalálja
    assert run("{resourceClass: 'doublecmd'}", sweep=True)(box) == place
    assert run("{resourceClass: 'firefox'}", sweep=True)("calls.join()") == "missing:"
    # ha nem jön másik, a bezárás kis késéssel érvényes
    value = run("{resourceClass: 'doublecmd'}")
    value("workspace.windowRemoved.emit(w)")
    value(ticks)
    assert value("calls.join()").endswith("closed:w1")
    # ismeretlen nevű ablak: a Kapocs a folyamata alapján dönt, addig nem nyúl hozzá
    value = run("{resourceClass: 'mas', caption: 'Egyéb'}")
    assert value(box) == "80,40,1690,900" and value("calls.join()") == "candidate:w1|4242"
    assert run("{resourceClass: 'mas'}", window_id="w1")(box) == place
    # a Kapocs újraindulásakor a helyén lévő, más nevű ablakról is a folyamata dönt; a máshol lévőről nem kérdez
    inside = "{resourceClass: 'org.kde.konsole'}); w.frameGeometry = {x: 1728, y: 100, width: 900, height: 700}; void (0"
    assert run(inside, discover=True)("calls.join()") == "candidate:w1|4242,missing:"
    assert run("{resourceClass: 'org.kde.konsole'}", discover=True)("calls.join()") == "missing:"


def test_terminalos_program_is_a_helyere_kerul(app, tmp_path, monkeypatch):
    """btop: az ablak a Konsole-é. Késve induló programnál is, és a leosztás váltása után is megmarad."""
    from PyQt6.QtCore import QRect
    from PyQt6.QtWidgets import QHBoxLayout, QWidget
    from kapocs.desktop import programablak as B
    monkeypatch.setattr(B, "QDBusConnection", SimpleNamespace(
        sessionBus=lambda: SimpleNamespace(registerObject=lambda *args: True, baseService=lambda: ":1.5",
                                           unregisterObject=lambda path: None),
        RegisterOption=SimpleNamespace(ExportAllSlots=0)))
    monkeypatch.setattr(B, "_unload", lambda name: None)
    scripts, answers = [], [False, True]
    monkeypatch.setattr(B, "_run_script", lambda name, source: scripts.append((name, source)) or True)
    monkeypatch.setattr(B, "terminal_runs", lambda pid, ids: pid == 77 and answers.pop(0))
    entry = tmp_path / "btop.desktop"
    entry.write_text("[Desktop Entry]\nName=btop++\nExec=btop\nTerminal=true\n")
    window = QWidget()
    window.central, window.side = QWidget(window), QWidget(window)
    window.ctrl = SimpleNamespace(locked=False, opt=lambda key, default: default)
    window.home_page = SimpleNamespace(header_layout=QHBoxLayout(QWidget(window)))
    window.home_page.header_layout.addWidget(QWidget())
    manager = B.QuickWindows(window)
    try:
        manager.arm(dict(kind="app", label="btop++", target=str(entry)), QRect(800, 100, 900, 700))
        item = manager.entries[next(iter(manager.entries))]["item"]
        manager.entries[next(iter(manager.entries))]["framed"] = True
        manager.rescue(item)                                              # a helyén van: nincs teendő
        assert len(scripts) == 1
        manager.entries[next(iter(manager.entries))]["framed"] = False
        manager.rescue(item)
        assert len(manager.entries) == 2 and "const lost" in scripts[-1][1]
        manager.windowEvent(list(manager.entries)[1], "missing", "")       # még nem indult el: tovább vár rá
        assert _wait(app, lambda: len(manager.entries) == 1, 3)
        first = next(iter(manager.entries))
        manager.windowEvent(first, "candidate", "k1|12")                 # egy másik, közben nyíló ablak
        manager.windowEvent(first, "candidate", "k2|77")
        assert _wait(app, lambda: first not in manager.entries, 3)
        token = next(iter(manager.entries))
        assert len(manager.entries) == 1 and '=== "k2"' in scripts[-1][1]
        manager.windowEvent(token, "open", "k2")
        manager.resize_windows(QRect(600, 100, 1100, 700))               # leosztás váltása
        assert list(manager.entries) == [token] and manager.entries[token]["id"] == "k2"
        assert '"k2"' in scripts[-1][1] and '"width": 1086' in scripts[-1][1]
    finally:
        app.removeEventFilter(manager)
        app.aboutToQuit.disconnect(manager.close)
        window.close()


def test_kilepes_utan_a_programablak_idozitoi_nem_futnak(app, monkeypatch):
    """Kilépéskor a gombok már törlődtek; egy hátralévő időzítő korábban hibaablakot hozott fel."""
    from PyQt6 import sip
    from PyQt6.QtCore import QRect
    from PyQt6.QtWidgets import QHBoxLayout, QWidget
    from kapocs.desktop import programablak as B
    monkeypatch.setattr(B, "QDBusConnection", SimpleNamespace(
        sessionBus=lambda: SimpleNamespace(registerObject=lambda *args: True, baseService=lambda: ":1.5",
                                           unregisterObject=lambda path: None),
        RegisterOption=SimpleNamespace(ExportAllSlots=0)))
    monkeypatch.setattr(B, "_unload", lambda name: None)
    monkeypatch.setattr(B, "_run_script", lambda name, source: True)
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append(args))
    for quit_first in (True, False):
        window = QWidget()
        window.central, window.side = QWidget(window), QWidget(window)
        window.ctrl = SimpleNamespace(locked=False, opt=lambda key, default: default)
        window.home_page = SimpleNamespace(header_layout=QHBoxLayout(QWidget(window)))
        window.home_page.header_layout.addWidget(QWidget())
        manager = B.QuickWindows(window)
        for label in ("nyitva", "nem-jott"):
            manager.arm(dict(kind="app", label=label, target=f"/nincs/{label}.desktop"), QRect(0, 0, 500, 400))
        first, second = list(manager.entries)
        manager.windowEvent(first, "open", "w1")
        manager.later(30, lambda m=manager, t=second: m.expire(t))     # ez az, ami egy perc múlva jönne
        if quit_first:
            manager.close()
        app.aboutToQuit.disconnect(manager.close)
        app.removeEventFilter(manager)
        sip.delete(window)
        _wait(app, lambda: False, .15)
    assert not errors


def test_kezdolap_kartyai_elfernek_a_programablak_mellett():
    from PyQt6.QtCore import QRect
    from kapocs.desktop.szabad_racs import beside_rects
    rects = {"ido": QRect(0, 0, 860, 300), "naptar": QRect(868, 0, 844, 300), "cpu": QRect(0, 308, 600, 250),
             "mem": QRect(608, 308, 548, 250), "net": QRect(1164, 308, 548, 250), "web": QRect(1720, 0, 1660, 900)}
    tall = lambda cid, width: (200, 340 if cid == "naptar" and width < 700 else 100)
    assert beside_rects(rects, 1712, 3380, 8, tall) == {}                  # pontosan elfér: semmi nem mozdul
    places = beside_rects(rects, 1368, 3380, 8, tall)                      # 60%-os programablak
    assert set(places) == set(rects) - {"web"}
    assert max(r.x() + r.width() for r in places.values()) == 1368
    boxes = list(places.values())
    assert not any(a.intersects(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
    assert places["naptar"].height() == 340 and places["net"].y() == 348   # ami magasabb lett, lejjebb tolja
    assert places["cpu"].y() == 308 and places["naptar"].x() - places["ido"].right() - 1 == 8
    # a keskenyíthetetlen jobb szélső oszlop helyét a tőle balra lévők adják
    stiff = beside_rects(rects, 1368, 3380, 8, lambda cid, width: (500 if cid == "net" else 200, 100))
    assert stiff["net"].y() == 308 and stiff["net"].width() == 500 and stiff["mem"].right() + 9 == stiff["net"].x()
    wide = beside_rects(rects, 1368, 3380, 8, lambda cid, width: (700, 100))   # ha nem fér egymás mellé: alá
    boxes = list(wide.values())
    assert all(r.x() >= 0 and r.x() + r.width() <= 1368 for r in boxes)
    assert not any(a.intersects(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])


def test_kezdolap_visszaall_a_programablak_utan(app, tmp_path):
    from PyQt6.QtWidgets import QLabel
    from kapocs.desktop.szabad_racs import DesktopDashboard
    settings = QSettings(str(tmp_path / "b.ini"), QSettings.Format.IniFormat)
    settings.setValue("home/desktop_card_positions", '{"a": [0, 0], "b": [608, 0], "c": [1300, 0]}')
    cards = {cid: (QLabel(cid), cid) for cid in "abc"}
    for card, _title in cards.values():
        card.setFixedHeight(120)
    dash = DesktopDashboard(settings, cards, {"a": 4, "b": 4, "c": 4})
    dash.load_positions()
    dash.resize(1900, 600)
    dash.show()
    dash.place(1900)
    shape = lambda: {cid: card.geometry().getRect() for cid, (card, _t) in cards.items()}
    _wait(app, lambda: False, .2)
    before, saved = shape(), settings.value("home/desktop_card_positions")
    dash.set_beside(900)
    _wait(app, lambda: False, .2)
    after = shape()
    assert after["a"][2] < before["a"][2] and after["b"][0] + after["b"][2] == 900 and after["c"] == before["c"]
    runs = []
    original = dash.grid.arrange
    dash.grid.arrange = lambda geometry: runs.append(1) or original(geometry)
    _wait(app, lambda: False, .3)
    assert len(runs) < 3                                                  # megnyugszik, nem számol folyton
    dash.set_editing(True)
    assert shape() == before                                              # szerkesztéskor a valódi helyek
    dash.set_editing(False)
    assert shape() == after
    dash.set_beside(0)
    assert shape() == before and settings.value("home/desktop_card_positions") == saved
    dash.close()


def test_folyamat_alapjan_is_felismeri(tmp_path):
    from kapocs.desktop.programablak import process_belongs
    proc = tmp_path / "proc"

    def add(pid, parent, cmd, scope=""):
        base = proc / str(pid)
        base.mkdir(parents=True)
        (base / "cmdline").write_bytes(cmd.replace(" ", "\0").encode())
        (base / "status").write_text(f"Name:\tx\nPPid:\t{parent}\n")
        (base / "cgroup").write_text("0::/user.slice/" + scope + "\n")
    add(9999900, 1, "/usr/lib/doublecmd/doublecmd")
    add(9999901, 9999900, "/usr/bin/segito")
    add(9999902, 1, "/usr/bin/firefox")
    add(9999903, 1, "/app/bin/furcsa", "app-flatpak-org.pelda.Nezo-77.scope")
    add(9999904, 1, "/usr/bin/python3 /opt/minta/minta-program.py")
    from kapocs.desktop.programablak import runs_in_terminal, terminal_runs
    add(9999910, 1, "/usr/bin/konsole -e btop")
    add(9999911, 1, "/usr/bin/konsole")
    add(9999912, 9999911, "/bin/bash")
    add(9999913, 9999912, "btop")
    add(9999914, 1, "/usr/bin/konsole")
    for pid, expected in ((9999910, True), (9999911, True), (9999914, False), (9999902, False)):
        assert terminal_runs(pid, ["btop"], proc=str(proc)) is expected, pid
    entry = tmp_path / "btop.desktop"
    entry.write_text("[Desktop Entry]\nName=btop++\nExec=btop\nTerminal=true\n")
    assert runs_in_terminal(str(entry)) and not runs_in_terminal(str(tmp_path / "nincs.desktop"))
    check = lambda pid, *ids: process_belongs(pid, ids, proc=str(proc))
    assert check(9999900, "doublecmd") and check(9999901, "doublecmd") and not check(9999902, "doublecmd")
    assert check(9999903, "org.pelda.nezo") and check(9999904, "minta-program") and not check(77777, "doublecmd")


def test_uzenet_effekt(app, tmp_path, monkeypatch):
    from kapocs import szoveg_effekt
    from kapocs import szelfujas
    from kapocs.szelfujas import Szelfujas
    from kapocs.szoveg_effekt import TextIn
    from kapocs.tavoli import RemotePage
    monkeypatch.delenv("KAPOCS_NO_INTRO", raising=False)
    monkeypatch.setattr(szoveg_effekt, "DURATION_MS", 120)
    sounds, options = [], {}
    monkeypatch.setattr(szelfujas, "play_sound", sounds.append)
    monkeypatch.setattr(szelfujas, "LONG", .6)
    monkeypatch.setattr(szelfujas, "SHORT", .6)
    settings = QSettings(str(tmp_path / "chat.ini"), QSettings.Format.IniFormat)
    page = RemotePage(SimpleNamespace(settings=settings, locked=False, opt=lambda k, d: options.get(k, d)))
    page.resize(900, 700)
    page.show()
    chat = page.chat
    app.processEvents()
    chat._add("a" * 32, "Szia, megjött a csomag!", True, 5)
    assert chat.findChildren(TextIn)
    assert _wait(app, lambda: not chat.findChildren(TextIn), 3)
    # eltűnéskor ugyanaz a szélfújás, mint a végleges fájltörlésnél; a helye addig üresen marad
    chat._add("b" * 32, "Ez marad", True, 5)
    app.processEvents()
    place = chat.messages["a" * 32].bubble.mapTo(page, QPoint())
    below = chat.messages["b" * 32].widget
    before = below.y()
    chat._remove("a" * 32)
    effect = page.findChild(Szelfujas)
    assert list(chat.messages) == ["b" * 32] and len(sounds) == 1 and effect.glasses[0].kep.rect.topLeft() == place
    app.processEvents()
    assert below.y() == before
    assert _wait(app, lambda: not page.findChildren(Szelfujas), 5)
    assert _wait(app, lambda: below.y() < before, 3)
    # több üzenet egyszerre: egy effekt, egy hang; kikapcsolva egyszerűen eltűnnek
    chat._add("c" * 32, "Másik", False, 5)
    app.processEvents()
    chat._reset("Vége")
    assert not chat.messages and len(page.findChild(Szelfujas).glasses) == 2 and len(sounds) == 2
    chat.scroll.hide()                                          # másik oldalra lépve abbamarad
    chat.scroll.show()
    assert _wait(app, lambda: not page.findChildren(Szelfujas), .5)
    options["glass_break"] = False
    chat._add("d" * 32, "Csendben", True, 5)
    app.processEvents()
    chat._remove("d" * 32)
    assert not page.findChildren(Szelfujas) and len(sounds) == 2
    page.close()


@pytest.fixture
def chat_site():
    """Egy csevegőre hasonlító oldal, szigorú CSP-vel (mint a Facebooké)."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    body = b"""<!doctype html><meta charset=utf-8><link rel=stylesheet href=/s.css><body>
    <div id=app><nav id=lista><div class=sor>Minta Anna</div></nav>
    <main id=fal><div class=buborek>Szia!</div></main><div role=dialog id=ablak>Felugr\xc3\xb3</div></div>"""
    css = (b"html,body{margin:0;height:100%;background:#18191a;color:#eee;font:15px sans-serif}"
           b"#app{display:flex;height:100vh;background:#242526}#lista{width:260px;background:#242526}"
           b"#fal{flex:1;background:#18191a}.buborek{width:120px;margin:20px;padding:9px;background:#0a7cff}"
           b"#ablak{position:fixed;left:400px;top:150px;width:300px;height:260px;background:#333}"
           b".feher,.feher body,.feher #app,.feher #lista,.feher #fal{background:#fff}")

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            data, kind = (css, "text/css") if self.path == "/s.css" else (body, "text/html; charset=utf-8")
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; script-src 'none'")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass
    server = HTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


def test_csevego_atlatszo_hattere_es_sajat_stilusa(app, tmp_path, monkeypatch, chat_site):
    import json
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QColor, QImage
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from kapocs import csevego_uveg as U
    monkeypatch.setattr(U, "STYLE_DIR", str(tmp_path / "stilus"))
    settings = QSettings(str(tmp_path / "cs.ini"), QSettings.Format.IniFormat)
    profile = QWebEngineProfile()
    view = QWebEngineView()
    page = QWebEnginePage(profile, view)
    view.setPage(page)
    view.resize(900, 600)
    view.show()
    loaded = []
    page.loadFinished.connect(loaded.append)
    page.load(QUrl(chat_site))
    assert _wait(app, lambda: loaded, 15) and loaded[0]

    def look():
        got = []
        page.runJavaScript("""JSON.stringify(['html','body','#app','#lista','#fal','.buborek','#ablak'].map(
            q => getComputedStyle(document.querySelector(q)).backgroundColor).concat(
            getComputedStyle(document.querySelector('.buborek')).fontSize))""", got.append)
        assert _wait(app, lambda: got, 5)
        return json.loads(got[0])
    clear = "rgba(0, 0, 0, 0)"
    before = look()
    wall = str(tmp_path / "asztal.png")
    picture = QImage(1600, 900, QImage.Format.Format_RGB32)
    picture.fill(QColor("#ff0000"))
    assert picture.save(wall)
    glass = U.ChatGlass(view, "messenger", settings, lambda: wall)
    glass.apply(True)
    assert look() == before and not page.scripts().find(U.SCRIPT_NAME)          # kikapcsolva nem nyúl a laphoz
    settings.setValue(U.clear_key("messenger"), True)
    glass.refresh()
    assert _wait(app, lambda: look()[4] == clear, 5)
    html, body, root, side, wall, bubble, dialog, _size = look()
    assert body == root == side == wall == clear and html == "rgb(24, 25, 26)"
    assert bubble == "rgb(10, 124, 255)" and dialog == "rgb(51, 51, 51)"         # ezek tömörek maradnak

    def pixel():                                              # a háttérkép a fedéssel, a tartalom mögött
        got = []
        page.runJavaScript("""(() => { const c = document.querySelector('canvas[data-kapocs-hatter]');
            return c ? Array.from(c.getContext('2d').getImageData(5, 5, 1, 1).data).join() : ''; })()""", got.append)
        assert _wait(app, lambda: got, 5)
        return got[0]
    assert _wait(app, lambda: pixel(), 5)
    red, green, _blue, alpha = map(int, pixel().split(","))
    assert 40 < red < 60 and 18 < green < 30 and alpha == 255                     # 90% fedés: piros sejlik át
    page.runJavaScript("document.documentElement.className = 'feher'")           # témaváltás az oldalon
    assert _wait(app, lambda: pixel() and int(pixel().split(",")[1]) > 200 and look()[4] == clear, 8)
    page.runJavaScript("document.documentElement.className = ''")
    assert _wait(app, lambda: pixel() and int(pixel().split(",")[1]) < 60, 8)
    path = U.ensure_style("messenger", "Messenger")
    glass.refresh()
    with open(path, "w", encoding="utf-8") as f:
        f.write(".buborek{font-size:21px !important} /* </script> */")
    assert _wait(app, lambda: look()[7] == "21px", 8)                             # mentéskor azonnal
    loaded.clear()
    page.load(QUrl(chat_site + "masik"))                                          # új betöltésnél is
    assert _wait(app, lambda: loaded, 15)
    assert _wait(app, lambda: look()[4] == clear and look()[7] == "21px", 8)
    open(path, "w").close()
    glass.apply(False)                                                            # pl. ablakos mód
    assert _wait(app, lambda: look() == before, 8) and not pixel()
    view.close()
    view.deleteLater()


def test_minden_oldal_koveti_az_uveget(shared_ctrl, app):
    """A világosra tervezett oldalak sötét módban és átlátszó üvegnél is átszíneződnek, majd vissza."""
    from PyQt6.QtGui import QColor
    from kapocs.ablak import glass_qss
    from kapocs.atvitel_stilus import ink, restyle, solid, translate
    from kapocs.common import LIST_COVER, glass_color, is_dark, set_dark, set_glass_clear
    window, before = shared_ctrl.window, is_dark()
    page = window.downloads_page
    try:
        set_dark(False)
        set_glass_clear(0)
        window.apply_glass()
        light = page.styleSheet()
        assert "#212c3e" in light and "QWidget#downloads {background:transparent;}" in light
        assert translate("color:#212c3e;background:#f4f8fc;") == "color:#212c3e;background:#f4f8fc;"
        set_dark(True)
        set_glass_clear(100)
        window.apply_glass()
        assert "#212c3e" not in page.styleSheet() and page.styleSheet() != light
        assert translate("background:#f4f8fc;").endswith(",0);")                # teljesen átlátszó
        assert translate("background:#7543cf;color:white;") == "background:#7543cf;color:white;"
        for color in ("#212c3e", "#1E8449", "#DC2626", "#b45309", "#38576a"):
            assert _contrast(QColor("#14403F"), QColor(ink(color))) >= 4.5, color
        assert QColor(solid("#e0f7eb")).lightness() < 80                        # a buborék tömör, de sötét
        assert glass_color(24, 28, 34, 190, True, least=LIST_COVER).alpha() == LIST_COVER
        assert f",{LIST_COVER})" in glass_qss(True)
        restyle(False)                                                          # üveg nélkül tömör
        assert "transparent;}" not in page.styleSheet().split("QWidget#downloads", 1)[1].split("}")[0] + "}"
        set_dark(False)
        set_glass_clear(0)
        window.apply_glass()
        assert page.styleSheet() == light
    finally:
        set_dark(before)
        set_glass_clear(0)
        window.apply_glass()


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


def test_webkartya_video_es_felugro(card, app):
    import time
    from kapocs.kezdolap_web import WEB_OPTIONS, QUrl, QWebEngineSettings
    card.show()
    urls = []
    card.video_requested.connect(urls.append)
    card.view.setHtml('<video controls preload="none" src="data:video/mp4;base64,AAAA"></video><script>document.title=window.open("about:blank")?'
                      '"opened":"blocked"</script>', QUrl("https://example.org/test"))
    end = time.monotonic() + 15                                 # a cím és a videó jelzése külön érkezik
    while (card.video_mark.isHidden() or card.view.title() not in ("blocked", "opened")) and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    assert card.view.title() == "blocked" and card.tabs.count() == 1
    assert not card.video_mark.isHidden() and not urls
    card.video_btn.click()
    assert urls == ["https://example.org/test"]
    card.settings.setValue("web/detect", False)
    card.apply_web_options()
    assert card.video_mark.isHidden() and not card.video_btn.isHidden()
    for key, _ in WEB_OPTIONS:
        card.settings.setValue("web/" + key, False)
    card.apply_web_options()
    assert card.video_btn.isHidden() and not card._ads_enabled()
    assert card.view.settings().testAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows)


def test_ket_ful_gyors_atmeretezes(app, monkeypatch):
    from PyQt6.QtCore import QRect
    from PyQt6.QtQml import QJSEngine
    from PyQt6.QtWidgets import QHBoxLayout, QWidget
    from kapocs.desktop import programablak as mod
    monkeypatch.setattr(mod, "QDBusConnection", SimpleNamespace(
        sessionBus=lambda: SimpleNamespace(registerObject=lambda *args: False, unregisterObject=lambda path: None),
        RegisterOption=SimpleNamespace(ExportAllSlots=0)))
    engine = QJSEngine()
    assert not engine.evaluate(KWIN + """
        var a = makeWindow("firefox", {}), b = makeWindow("chatgpt", {});
        windows.push(a, b);
    """).isError()
    runs, timers = [], []

    def run(name, source):
        result = engine.evaluate("(function() {" + source + "})();")
        assert not result.isError(), result.toString()
        runs.append(source)
        return True

    monkeypatch.setattr(mod, "_run_script", run)
    monkeypatch.setattr(mod, "_unload", lambda name: None)
    w = QWidget()
    w.home_page = SimpleNamespace(header_layout=QHBoxLayout(w))
    w.ctrl = SimpleNamespace(locked=False)
    m = mod.QuickWindows(w)
    monkeypatch.setattr(m, "show_frame", lambda: None)
    monkeypatch.setattr(m, "later", lambda ms, fn: timers.append(fn) if ms < 1000 else None)
    try:
        for key in ("firefox", "chatgpt"):
            m.entries[key] = dict(item=dict(kind="app", target=key, label=key), button=None, id=None)
            m.windowEvent(key, "open", key)
        buttons = [e["button"] for e in m.entries.values()]
        timers.clear()
        m.active = "chatgpt"
        m.resize_windows(QRect(800, 100, 1200, 700))
        m.resize_windows(QRect(1200, 100, 800, 700))
        for key in m.entries:
            assert engine.evaluate(f"windows.find(w=>w.internalId==='{key}').frameGeometry.x").toInt() == 1207
            m.windowEvent(key, "geometry", key + "|1207,107,786,686")
        for fn in timers:
            fn()
        assert len(runs) == 2 and m.active == "chatgpt"
        assert [e["button"] for e in m.entries.values()] == buttons
        assert all(e["framed"] for e in m.entries.values())
    finally:
        app.removeEventFilter(m)
        app.aboutToQuit.disconnect(m.close)
        m.close()
