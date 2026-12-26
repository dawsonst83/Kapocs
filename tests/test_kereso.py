"""Kapocs kereső: egyeztetés, számológép, programok, élő fájlkeresés, sorrend, billentyűk, beállítások."""
import json
import os
import threading
import time

import pytest
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from kapocs import kereso, rejtett


def wait(app, ready, seconds=10):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        app.processEvents()
        time.sleep(.01)
    assert ready()


def tree(root, *paths):
    for path in paths:
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if path.endswith("/"):
            os.makedirs(full, exist_ok=True)
        else:
            open(full, "w").close()


@pytest.fixture(params=["fd", "sajat"])
def way(request, monkeypatch):
    """Mindkét úton: az fd programmal és nélküle."""
    if request.param == "sajat":
        monkeypatch.setattr(kereso, "fd_program", lambda: "")
    elif not kereso.fd_program():
        pytest.skip("nincs fd")


@pytest.fixture
def search(shared_ctrl, app, tmp, monkeypatch):
    st = shared_ctrl.settings
    root = os.path.join(tmp, "hely")
    os.makedirs(root)
    st.setValue(kereso.PLACES, json.dumps([root]))
    monkeypatch.setattr(kereso, "installed_apps", lambda *_: [
        kereso.App("Firefox", "/usr/share/applications/firefox.desktop", "firefox", "böngésző web"),
        kereso.App("KCalc", "/usr/share/applications/kcalc.desktop", "", "Tudományos számológép")])
    monkeypatch.setattr(type(shared_ctrl.window.files_page), "current", lambda self: root)
    made = []

    def build():
        dialog = kereso.SearchDialog(shared_ctrl.extras)
        dialog.show()
        made.append(dialog)
        wait(app, lambda: any(r.kind == "Program" for r in dialog.rows) or "apps" in dialog.off)
        return dialog
    build.root = root
    yield build
    for dialog in made:
        dialog.reject()
        dialog.deleteLater()
    st.remove(kereso.PLACES)
    st.remove(kereso.OFF)


def titles(dialog):
    return [dialog.results.item(n).data(Qt.ItemDataRole.UserRole).title for n in range(dialog.results.count())]


# ---------------------------------------------------------------- egyeztetés, számolás
def test_ekezet_es_nagybetu_nem_szamit():
    assert kereso.fold("ÁRVÍZTŰRŐ Tükörfúrógép") == "arvizturo tukorfurogep"
    assert kereso.score("Képek", ["kepek"]) == 0 and kereso.score("Képek 2025.zip", ["kepek"]) == 1
    assert kereso.score("Régi képek.txt", ["kepek"]) == 2 and kereso.score("Fényképek", ["kepek"]) == 3
    assert kereso.score("Nyári képek", ["kepek", "nyari"]) == 2 and kereso.score("Képek", ["kepek", "x"]) is None


@pytest.mark.parametrize("text,result", [
    ("12*7+3", "87"), ("1200*27%", "324"), ("1 250 000 / 4", "312500"), ("2,5*4", "10"), ("(2+3)^2", "25"), ("gyök(81)", "9"),
    ("10/4", "2,5"), ("0,1+0,2", "0,3"), ("5-5", "0"), ("=42", "42"), ("12×3", "36"),
    ("1/0", None), ("9^99999", None), ("9^9^9^9", None), ("2026-12-26.txt", None), ("alma", None), ("2024", None), ("", None),
    ("__import__('os')", None), ("-", None), ("5+", None), ("(-8)^0,5", None)])
def test_szamologep(text, result):
    assert kereso.calculate(text) == result


# ---------------------------------------------------------------- programok
def test_programok_listaja(tmp, monkeypatch):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    a, b = os.path.join(tmp, "sajat"), os.path.join(tmp, "rendszer")
    entry = "[Desktop Entry]\nType=Application\nName=Files\nName[hu]=Fájlok\nKeywords[hu]=mappa;lemez;\nIcon=x\n{}\n[Desktop Action a]\nName=Más\n"
    for folder, name, more in ((a, "rejtett.desktop", "NoDisplay=true"), (b, "rejtett.desktop", ""), (b, "jo.desktop", ""),
                               (b, "gnome.desktop", "OnlyShowIn=GNOME;"), (b, "nem.desktop", "NotShowIn=KDE;"),
                               (b, "nincs.desktop", "TryExec=/nincs/ilyen"), (b, "al/mappa.desktop", "")):
        os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write(entry.format(more))
    found = kereso.installed_apps("hu", [a, b])
    assert sorted(os.path.basename(x.path) for x in found) == ["jo.desktop", "mappa.desktop"]
    assert found[0].name == "Fájlok" and "lemez" in found[0].words and "Files" in found[0].words
    assert kereso.installed_apps("en", [b])[0].name == "Files"


# ---------------------------------------------------------------- fájlok
def look(app, text, roots, excluded=()):
    search, rows, over = kereso.FileSearch(), {}, []
    search.found.connect(lambda _n, found: rows.update((r[3], r) for r in found))
    search.ended.connect(over.append)
    search.start(kereso.fold(text).split(), roots, excluded)
    wait(app, lambda: over)
    return [r[3] for r in sorted(rows.values())], {r[3]: r[4] for r in rows.values()}


def test_fajlok_keresese(app, tmp, way):
    tree(tmp, "Képek/nyár.jpg", "Dokumentumok/Régi képek/a.txt", "a/b/c/kepek.zip", ".rejtett/kepek.txt", "node_modules/kepek.js",
         "titok/kepek.txt", "KÉPEK.lnk", "más.txt")
    rejtett.mark(os.path.join(tmp, "titok"), True)
    found, folders = look(app, "kepek", [tmp], (".lnk",))
    assert found == [os.path.join(tmp, p) for p in ("Képek", "a/b/c/kepek.zip", "Dokumentumok/Régi képek")]
    assert folders[found[0]] and not folders[found[1]]
    assert look(app, "régi képek", [tmp])[0] == [os.path.join(tmp, "Dokumentumok/Régi képek")]
    assert look(app, "k[é]p.*", [tmp])[0] == []                       # a különleges jelek önmagukat jelentik


def test_kulonleges_nevek(app, tmp, way):
    names = ["sor\ntörés.txt", "-kötőjel törés.txt", "törés $(x) 'a'.txt"]
    tree(tmp, *names)
    assert sorted(look(app, "törés", [tmp])[0]) == sorted(os.path.join(tmp, n) for n in names)
    assert look(app, "$(x)", [tmp])[0] == [os.path.join(tmp, names[2])]


def test_beagyazott_es_hianyzo_helyek(app, tmp, way):
    tree(tmp, "a/valami.txt")
    assert look(app, "valami", [tmp, os.path.join(tmp, "a"), "/nincs/ilyen"])[0] == [os.path.join(tmp, "a/valami.txt")]
    assert look(app, "valami", [])[0] == []


def test_lassu_hely_nem_tart_fel(app, tmp, monkeypatch):
    tree(tmp, "valami.txt")
    release, old = threading.Event(), kereso.FileSearch._names

    def names(self, serial, terms, root):
        if root == "/nas":
            release.wait(10)
            return iter(())
        return old(self, serial, terms, root)
    monkeypatch.setattr(kereso.FileSearch, "_names", names)
    search, rows, over = kereso.FileSearch(), [], []
    search.found.connect(lambda _n, found: rows.extend(found))
    search.ended.connect(over.append)
    search.start(["valami"], [tmp, "/nas"])
    wait(app, lambda: rows)
    assert not over
    second = search.start(["valami"], [tmp])                          # az új keresés nem várja meg
    wait(app, lambda: second in over)
    release.set()


def test_talalatok_sorrendje():
    hit = lambda title, kind, points: kereso.Hit(title, kind, None, points=points)
    others = [hit("Wi-Fi kikapcsolása", "Parancs", 4), hit("Hálózat", "Parancs", 4), hit("Halvány", "Extra", 5)]
    files = [hit("wifi", "Mappa", 0), hit("wifi.svg", "Fájl", 0), hit("régi wifi", "Mappa", 2)]
    assert [h.title for h in kereso.blend(others, files)] == ["wifi", "Wi-Fi kikapcsolása", "Hálózat", "wifi.svg", "régi wifi",
                                                              "Halvány"]
    many = [hit(str(n), "Extra", 4) for n in range(12)]
    assert [h.title for h in kereso.blend(many, files)][6:8] == ["wifi.svg", "régi wifi"]


# ---------------------------------------------------------------- az ablak
def test_tobbfele_talalat_es_sorrend(search, app):
    tree(search.root, "Firefox/", "letöltött firefox.zip", "a/firefox beállítás.txt")
    dialog = search()
    assert "Kezdőlap" in titles(dialog)                               # üresen az oldalak és a parancsok
    QTest.keyClicks(dialog.field, "firefox")
    wait(app, lambda: len(titles(dialog)) >= 4 and not dialog.searching)
    assert titles(dialog)[:2] == ["Firefox", "Firefox"] and set(titles(dialog)[2:4]) == {
        "letöltött firefox.zip", "firefox beállítás.txt"}
    kinds = [dialog.results.item(n).data(Qt.ItemDataRole.UserRole).kind for n in range(2)]
    assert kinds == ["Program", "Mappa"] and "Ctrl+Enter" in dialog.state.text()
    dialog.field.setText("szamologep")
    assert "KCalc" in titles(dialog)                                  # kulcsszóra is
    dialog.field.setText("nincsilyensehol")
    wait(app, lambda: not dialog.searching)
    assert not titles(dialog) and dialog.state.text() == "Nincs találat"
    assert not dialog.grab().toImage().isNull()


def test_nyilak_es_a_kijeloles_megmaradasa(search, app):
    tree(search.root, "alma 1.txt", "alma 2.txt", "alma 3.txt")
    dialog = search()
    dialog.field.setText("alma")
    wait(app, lambda: len(titles(dialog)) == 3)
    QTest.keyClick(dialog.field, Qt.Key.Key_Down)
    assert dialog.current().title == "alma 2.txt"
    dialog._found(dialog.files.serial, [(0, 1, "alma", os.path.join(search.root, "alma"), True)])      # közben jobb találat jön
    assert titles(dialog)[0] == "alma" and dialog.current().title == "alma 2.txt"
    QTest.keyClick(dialog.field, Qt.Key.Key_Up)
    QTest.keyClick(dialog.field, Qt.Key.Key_Up)
    QTest.keyClick(dialog.field, Qt.Key.Key_Up)
    assert dialog.current().title == "alma 3.txt"                     # felül túlérve az aljára ugrik


def test_enter_es_ctrl_enter(search, app, monkeypatch):
    tree(search.root, "alma.txt")
    opened, shown = [], []
    dialog = search()
    monkeypatch.setattr(type(dialog.w.files_page.pane()), "_open_path", lambda self, p: opened.append(p))
    monkeypatch.setattr(type(dialog.extras), "show_file", lambda self, p: shown.append(p))
    for modifier in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ControlModifier):
        dialog.show()
        dialog.field.setText("alma" if modifier == Qt.KeyboardModifier.NoModifier else "alma.")
        wait(app, lambda: titles(dialog) == ["alma.txt"])
        QTest.keyClick(dialog.field, Qt.Key.Key_Return, modifier)
        assert not dialog.isVisible()
        dialog.chosen()
    assert opened == [os.path.join(search.root, "alma.txt")] == shown


def test_szamolas_az_ablakban(search, app):
    dialog = search()
    dialog.field.setText("1200*27%")
    assert titles(dialog)[0] == "= 324"
    dialog.finish()
    dialog.chosen()
    assert QApplication.clipboard().text() == "324"


def test_konyvjelzo(search, app, monkeypatch):
    from kapocs.konyvjelzok import BOOKMARKS_KEY
    dialog = search()
    st = dialog.st
    old = st.value(BOOKMARKS_KEY, {}, type=dict)
    st.setValue(BOOKMARKS_KEY, {"https://pelda.hu/recept": "Pogácsa", "javascript:x": "Rossz"})
    try:
        dialog = search()
        dialog.field.setText("recept")
        assert "Pogácsa" in titles(dialog)
        dialog.field.setText("rossz")
        assert "Rossz" not in titles(dialog)
    finally:
        st.setValue(BOOKMARKS_KEY, old)


def test_wifi_parancs(search, app, monkeypatch):
    started = []
    monkeypatch.setattr(kereso, "later", lambda *args: started.append(args))
    dialog = search()
    dialog.rows = [r for r in dialog.rows if "Wi-Fi" not in r.title]
    dialog._add_wifi("enabled")
    dialog.field.setText("wifi")
    hit = next(dialog.results.item(n).data(Qt.ItemDataRole.UserRole) for n in range(dialog.results.count())
               if "Wi-Fi" in titles(dialog)[n])
    hit.act()
    assert hit.title == "Wi-Fi kikapcsolása" and started == [("nmcli", "radio", "wifi", "off")]


def test_kikapcsolt_forrasok(search, app, shared_ctrl):
    tree(search.root, "firefox.txt")
    shared_ctrl.settings.setValue(kereso.OFF, "files,apps,commands,settings,marks,downloads,notes")
    dialog = search()
    dialog.field.setText("firefox")
    QTest.qWait(300)
    assert titles(dialog) == [] and dialog.rows == []
    dialog.field.setText("2+2")
    assert titles(dialog) == []


def test_beallitasok_mentese(shared_ctrl, tmp, monkeypatch):
    st = shared_ctrl.settings
    st.remove(kereso.PLACES)
    assert kereso.places(st) == [os.path.expanduser("~")]             # alapból csak a saját mappa
    form = kereso.SearchSettings(shared_ctrl)
    monkeypatch.setattr(kereso.QFileDialog, "getExistingDirectory", lambda *_: tmp)
    form._choose()
    form._choose()                                                    # kétszer sem kerül be kétszer
    form.sources["apps"].setChecked(False)
    form.save()
    try:
        assert kereso.places(st) == [os.path.expanduser("~"), tmp] and kereso.switched_off(st) == {"apps"}
        form.list.item(0).setCheckState(Qt.CheckState.Unchecked)
        form.save()
        assert kereso.places(st) == [tmp]
        st.setValue(kereso.PLACES, "{hibás")
        assert kereso.places(st) == [os.path.expanduser("~")]
    finally:
        st.remove(kereso.PLACES)
        st.remove(kereso.OFF)
        form.deleteLater()


def test_inditas_gombbal_es_parancssorbol(shared_ctrl, app):
    from kapocs.main import command_from_argv
    assert command_from_argv(["--kereses"]) == ("search", [])
    seen = []

    def close():
        dialog = QApplication.activeModalWidget()
        seen.append(type(dialog).__name__)
        dialog.field.setText("Letöltések")
        dialog.finish()
    QTimer.singleShot(200, close)
    shared_ctrl.window.home_page.search_btn.click()
    assert seen == ["SearchDialog"] and shared_ctrl.window.stack.currentIndex() == shared_ctrl.window.downloads_index
    shared_ctrl.window.select(shared_ctrl.window.home_index)
