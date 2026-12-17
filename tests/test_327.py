"""A 3.2.7 újdonságai: Kuka és megtartandó mappa, kibontás, típus szerinti mappák, Megnyitás ezzel, telefon képernyője."""
import os
import time
import zipfile
from types import SimpleNamespace as N

import pytest


def _wait(app, cond, secs=10):
    end = time.monotonic() + secs
    while time.monotonic() < end and not cond():
        app.processEvents()
        time.sleep(0.01)
    return cond()


def _file(path, data=b"x", when=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    if when:
        os.utime(path, (when, when))
    return path


# ---------------------------------------------------------------- duplikátumok
def test_melyik_mappaban_maradjon_es_kuka(shared_ctrl, app, tmp, monkeypatch):
    from kapocs import duplikatum
    card = shared_ctrl.window.clean_page.dup
    monkeypatch.setattr(duplikatum, "load_thumb", lambda p: None)
    old = [_file(f"{tmp}/Mentes/a.jpg", b"a" * 50, 1_600_000_000), _file(f"{tmp}/Kepek/a.jpg", b"a" * 50),
           _file(f"{tmp}/Kepek/a2.jpg", b"a" * 50)]
    other = [_file(f"{tmp}/Mentes/b.jpg", b"b" * 60, 1_600_000_000), _file(f"{tmp}/Mentes/b2.jpg", b"b" * 60)]
    cuts = [_file(f"{tmp}/Mentes/v.mp4", b"v"), _file(f"{tmp}/Kepek/v.mp4", b"vv")]
    card.searched = [f"{tmp}/Mentes", f"{tmp}/Kepek"]
    card.tree.clear()
    card.keep_folder, card.notes = "", {p: "vágott" for p in cuts}
    asked = []
    monkeypatch.setattr(duplikatum, "confirm", lambda _w, text: asked.append(text) or True)
    try:
        card._done([old, other, cuts])
        assert set(card._checked()) == {old[1], old[2], other[1]}              # alapból a legrégebbi marad
        card.keep.setCurrentIndex(card.keep.findData(f"{tmp}/Kepek"))
        card._keep_chosen(card.keep.currentIndex())
        # a Képekből is csak egy marad; ahol nincs ott példány, ott a legrégebbi; a vágott videóhoz nem nyúl
        assert set(card._checked()) == {old[0], old[2], other[1]}
        assert not card._all_checked_groups()
        # „Kepek2” nem a „Kepek” része
        card.keep_folder = f"{tmp}/Kep"
        card._apply_keep()
        assert set(card._checked()) == {old[1], old[2], other[1]}
        binned = []
        monkeypatch.setattr(duplikatum.QFile, "moveToTrash", lambda p: (binned.append(p), os.remove(p), True)[-1])
        card.trash_btn.click()
        assert set(binned) == {old[1], old[2], other[1]} and "Kukába" in asked[0] and "VÉGLEG" not in asked[0]
        assert "Kuka ürítésekor" in card.status.text() and not card.del_btn.isHidden()
    finally:
        card.keep_folder, card.notes = "", {}
        card._stop_breaking()
        card.tree.clear()
        card._hide_if_empty()
        card.build_gallery()


# ---------------------------------------------------------------- letöltések
@pytest.fixture
def downloads(app, tmp):
    from kapocs.letoltes import DownloadManager, DownloadsPage
    mgr = DownloadManager(store=f"{tmp}/dl.json", autostart=False)
    page = DownloadsPage(None, mgr)
    yield mgr, page
    mgr.shutdown()
    page.deleteLater()


def _done_item(mgr, path):
    from kapocs.letoltes import Download
    item = Download(mgr, url="https://pelda.hu/x", name=os.path.basename(path), folder=os.path.dirname(path),
                    path=path, state="done", total=5, done=5)
    return mgr.add_item(item)


def test_kibontas_a_kartyarol(app, tmp, downloads, monkeypatch):
    from kapocs import letoltes
    mgr, page = downloads
    with zipfile.ZipFile(f"{tmp}/csomag.zip", "w") as z:
        z.writestr("belul/szoveg.txt", "szia")
    item = _done_item(mgr, f"{tmp}/csomag.zip")
    text = _done_item(mgr, _file(f"{tmp}/kep.jpg"))
    card = page.cards_by_id[item.id]
    card.resize(1000, 90)
    card._fit_head()
    assert not card.extract_btn.isHidden()
    plain = page.cards_by_id[text.id]
    plain.resize(1000, 90)
    plain._fit_head()
    assert plain.extract_btn.isHidden()                                # ami nem archívum, azon nincs gomb
    card.resize(380, 90)
    card._fit_head()
    assert card.extract_btn.isHidden()                                 # keskenyen nem fér el (a menüben ott van)
    page.extract(item)
    assert not card.extract_btn.isEnabled()
    assert _wait(app, lambda: page._extracting is None)
    assert open(f"{tmp}/csomag/belul/szoveg.txt").read() == "szia" and os.path.exists(item.path)
    assert card.extract_btn.isEnabled() and card.extract_btn.text() == "Kibontás"
    # sérült archívum: érthető hiba, nem ragad be
    bad, shown = _done_item(mgr, _file(f"{tmp}/rossz.zip", b"nem zip")), []
    monkeypatch.setattr(letoltes.QMessageBox, "warning", lambda _p, _t, text: shown.append(text))
    page.extract(bad)
    assert _wait(app, lambda: page._extracting is None and shown) and "nem sikerült" in shown[0]


def test_jelszavas_archivum_a_kartyarol(app, tmp, downloads, monkeypatch):
    from kapocs import archivum, fajlkezelo, letoltes
    mgr, page = downloads
    item, used, asked = _done_item(mgr, _file(f"{tmp}/titok.rar")), [], []

    def extract(path, dest, password=None, progress=None):
        used.append(password)
        if password != "jo":
            raise archivum.PasswordNeeded()
        os.makedirs(dest, exist_ok=True)
    monkeypatch.setattr(fajlkezelo, "extract_archive", extract)
    answers = [("rossz", True), ("jo", True)]
    monkeypatch.setattr(letoltes.QInputDialog, "getText", lambda _p, _t, text, _m: asked.append(text) or answers.pop(0))
    page.extract(item)
    assert _wait(app, lambda: len(used) == 3 and page._extracting is None)
    assert used == [None, "rossz", "jo"] and "jelszóval védett" in asked[0] and "Hibás jelszó" in asked[1]


def test_tipus_szerinti_mappak(app, tmp, monkeypatch):
    from kapocs import letoltes_vezerlok as V
    from kapocs.common import APP_ID, QSettings
    st = QSettings(APP_ID, APP_ID)
    main, films, packs, custom = (f"{tmp}/{n}" for n in ("Letoltesek", "Filmek", "Csomagok", "Sajat"))
    for d in (main, films, packs, custom):
        os.makedirs(d)
    monkeypatch.setattr(V, "save_dir", lambda: main)
    try:
        st.setValue("save/type/video", films)
        st.setValue("save/type/archive", packs)
        assert V.sorted_folder(main, "film.mkv") == main                  # alapból kikapcsolva
        st.setValue(V.BY_TYPE_KEY, True)
        assert V.sorted_folder(main, "Film.MKV") == films and V.sorted_folder(main, "a.tar.gz") == packs
        assert V.sorted_folder(main, "szamla.pdf") == main and V.type_folder("Torrent") == ""
        assert V.sorted_folder(custom, "film.mkv") == custom              # a külön megadott hely marad
        os.rmdir(films)                                                   # lecsatolt meghajtó: az általánosba
        assert V.sorted_folder(main, "film.mkv") == main
        st.setValue("save/type/video", f"{tmp}/.rejtett")
        assert V.type_folder("Videó") == ""
    finally:
        for key in (V.BY_TYPE_KEY, "save/type/video", "save/type/archive"):
            st.remove(key)


def test_tipus_szerinti_mappa_valodi_letoltesnel_es_a_beallitasokban(shared_ctrl, app, tmp, downloads, monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from kapocs import beallitasok, letoltes, letoltes_vezerlok as V

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "4")
            self.end_headers()
            self.wfile.write(b"film")

        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    main, films = f"{tmp}/Letoltesek", f"{tmp}/Filmek"
    os.makedirs(main)
    os.makedirs(films)
    for module in (V, letoltes):
        monkeypatch.setattr(module, "save_dir", lambda: main)
    st, (mgr, _page) = shared_ctrl.settings, downloads
    d = beallitasok.SettingsDialog(shared_ctrl)
    try:
        assert not d.by_type.isChecked() and d.type_box.isHidden()
        d.by_type.setChecked(True)
        assert not d.type_box.isHidden()
        d.type_dirs["save/type/video"].setText(films)
        d.save()
        st.sync()
        item = mgr.add(f"http://127.0.0.1:{server.server_port}/uj.mkv", name="uj.mkv")
        assert _wait(app, lambda: item.state == "done")
        assert item.path == f"{films}/uj.mkv" and item.folder == films and open(item.path).read() == "film"
    finally:
        server.shutdown()
        d.deleteLater()
        for key in [V.BY_TYPE_KEY] + [k for _n, k in V.TYPE_FOLDERS]:
            st.remove(key)


# ---------------------------------------------------------------- Megnyitás ezzel
def test_megnyitas_ezzel(shared_ctrl, app, tmp, monkeypatch):
    from PyQt6.QtWidgets import QMenu
    from kapocs import fajlkezelo
    from kapocs.fajlkezelo import open_with_command
    apps = f"{tmp}/apps"
    launcher = _file(f"{apps}/nezo.desktop", "[Desktop Entry]\nType=Application\nName=Néző\nExec=nezo --uj %U\n"
                     "MimeType=text/plain;\n".encode())
    has = lambda *names: (lambda n: "/usr/bin/" + n if n in names else None)
    assert open_with_command(launcher, ["/a b.txt", "/c"], has("gio")) == ["gio", "launch", launcher, "/a b.txt", "/c"]
    assert open_with_command(launcher, ["/a b.txt", "/c"], has("nezo")) == ["nezo", "--uj", "/a b.txt", "/c"]
    assert open_with_command(launcher, ["/a"], has()) == [] and open_with_command(f"{tmp}/nincs", ["/a"], has("x")) == []
    page, started, changed = shared_ctrl.window.files_page, [], []
    monkeypatch.setattr(fajlkezelo, "_desktop_dirs", lambda: [apps])
    monkeypatch.setattr(fajlkezelo, "_default_desktop_id", lambda mime: "nezo.desktop")
    monkeypatch.setattr(page, "_open_with", lambda path, files: started.append((path, files)))
    monkeypatch.setattr(page, "_set_default_app", lambda *a: changed.append(a))
    files = [_file(f"{tmp}/a.txt", b"szoveg"), _file(f"{tmp}/b.txt", b"szoveg")]
    menu = QMenu()
    sub = page._add_open_with_menu(menu, files)
    sub.aboutToShow.emit()
    texts = [a.text() for a in sub.actions() if not a.isSeparator()]
    assert texts == ["Néző   (alapértelmezett)", "Másik program…"] and not sub.actions()[0].isSeparator()
    sub.actions()[0].trigger()
    assert started == [(launcher, files)] and not changed                 # az alapértelmezett nem változik


# ---------------------------------------------------------------- a telefon képernyője
DEVICES = """* daemon started successfully
List of devices attached
1A2B3C4D               device usb:1-2 product:panther model:Pixel_7 device:panther transport_id:1
adb-99-abc._adb-tls-connect._tcp device product:x model:SM_S911B device:dm1q transport_id:2
192.168.1.20:5555      offline transport_id:3
77777                  unauthorized usb:1-3 transport_id:4

"""


def test_adb_eszkozok_es_parancs():
    from kapocs.telefon_kepernyo import ADDRESS, parse_devices, screen_command
    found = parse_devices(DEVICES)
    assert [(d["name"], d["state"], d["wifi"]) for d in found] == [
        ("Pixel 7", "device", False), ("SM S911B", "device", True), ("Telefon", "offline", True),
        ("Telefon", "unauthorized", False)]
    assert parse_devices("List of devices attached\n\n") == []
    assert parse_devices("9988  no permissions (missing udev rules); see [http://x] usb:1-2")[0]["state"] == "unauthorized"
    assert screen_command("S", "Pixel 7") == ["scrcpy", "--serial=S", "--window-title=Pixel 7", "--stay-awake"]
    assert screen_command("S", "P", 1280, False, True, "/v.mp4")[4:] == [
        "--max-size=1280", "--no-audio", "--turn-screen-off", "--record=/v.mp4"]
    assert ADDRESS.fullmatch("192.168.1.20:37123") and not ADDRESS.fullmatch("-s:1") and not ADDRESS.fullmatch("1.2.3.4")


def test_wifis_parositas():
    from kapocs.telefon_kepernyo import pair_and_connect
    calls = []

    def run(args, text=None, timeout=20):
        calls.append((args, text))
        return True, "Successfully paired to x" if args[0] == "pair" else "connected to x"
    assert pair_and_connect("1.2.3.4:5", "123456", "1.2.3.4:6", run) == ""
    assert calls == [(["pair", "1.2.3.4:5"], "123456\n"), (["connect", "1.2.3.4:6"], None)]     # a kód nem argumentum
    assert "párosítás nem" in pair_and_connect("1.2.3.4:5", "1", "1.2.3.4:6", lambda *a: (True, "Failed: Wrong code"))
    assert "csatlakozás nem" in pair_and_connect("", "", "1.2.3.4:6", lambda *a: (True, "failed to connect to x"))


def test_parosito_ablak_ellenoriz(app):
    from kapocs.telefon_kepernyo import PairDialog
    d = PairDialog()
    for pair, code, connect, ok in (("", "", "", False), ("1.2.3.4", "123456", "", False), ("1.2.3.4:5", "12", "", False),
                                    ("1.2.3.4:5", "123456", "", True), ("", "", "1.2.3.4:6", True)):
        d.setResult(0)
        d.pair.setText(pair)
        d.code.setText(code)
        d.connect_to.setText(connect)
        d._check()
        assert bool(d.result()) == ok, (pair, code, connect)
    d.deleteLater()


def test_telefon_kepernyoje_kartya(shared_ctrl, app, tmp, monkeypatch):
    """Ál-adb és ál-scrcpy programmal, a valódi folyamatkezeléssel."""
    from kapocs import telefon_kepernyo as T
    lay = shared_ctrl.window.phone_page.lay
    assert lay.indexOf(shared_ctrl.window.phone_page.screen_card) < lay.indexOf(shared_ctrl.window.phone_page.web_card)
    bin_dir = f"{tmp}/bin"
    _file(f"{bin_dir}/lista", DEVICES.encode())
    _file(f"{bin_dir}/adb", f"#!/bin/sh\ncat '{bin_dir}/lista'\n".encode())
    _file(f"{bin_dir}/scrcpy", f"#!/bin/sh\necho \"$@\" > '{tmp}/args'\n[ -f '{tmp}/hiba' ] && echo 'ERROR: Nincs telefon' "
                               "&& exit 1\nexec sleep 30\n".encode())
    for name in ("adb", "scrcpy"):
        os.chmod(f"{bin_dir}/{name}", 0o755)
    st = shared_ctrl.settings
    monkeypatch.setattr(T.shutil, "which", lambda name: None)
    card = T.ScreenCard(shared_ctrl)
    assert card.body.isHidden() and not card.install_btn.isHidden()
    monkeypatch.undo()
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    looks = []
    monkeypatch.setattr(card, "_look", lambda: looks.append(1))
    card._poll()
    assert not looks                                                      # magától nem indít adb-t
    monkeypatch.delattr(card, "_look")
    try:
        card.find()
        assert _wait(app, lambda: len(card.devices) == 4) and st.value(T.USED_KEY, type=bool)
        assert card.start_btn.isEnabled() and "Pixel 7 csatlakozik (USB)" in card.state.text() and card.help.isHidden()
        card.choice.setCurrentIndex(3)
        assert not card.start_btn.isEnabled() and "engedélyezd" in card.state.text()
        card.choice.setCurrentIndex(0)
        card.start_btn.click()
        assert _wait(app, lambda: os.path.exists(f"{tmp}/args")) and card.start_btn.text() == "Bezárás"
        assert "--serial=1A2B3C4D" in open(f"{tmp}/args").read()
        card.start_btn.click()
        assert _wait(app, lambda: card.proc is None) and "⚠" not in card.state.text()     # a saját bezárás nem hiba
        _file(f"{tmp}/hiba")
        card.start()
        assert _wait(app, lambda: card.proc is None) and "Nincs telefon" in card.state.text()
        os.remove(f"{tmp}/hiba")
        card.start()
        assert _wait(app, lambda: card.proc is not None and card.proc.processId())
        card.stop(wait=True)
        assert _wait(app, lambda: card.proc is None)
    finally:
        card.stop(wait=True)
        card.deleteLater()
        for key in st.allKeys():
            if key.startswith("phone/screen"):
                st.remove(key)


def test_webkartya_gombjainak_sorrendje(app, tmp):
    from kapocs.common import QSettings
    from kapocs.kezdolap_web import WebCard, new_webcard
    card = WebCard(new_webcard("https://example.org", "Próba"),
                   settings=QSettings(f"{tmp}/kartya.ini", QSettings.Format.IniFormat))
    try:
        row = next(card.lay.itemAt(i).layout() for i in range(card.lay.count())
                   if card.lay.itemAt(i).layout() is not None and card.lay.itemAt(i).layout().indexOf(card.reload_btn) >= 0)
        at = row.indexOf(card.reload_btn)
        assert row.itemAt(at + 1).widget() is card.drive_btn and row.itemAt(at + 2).widget() is card.new_tab_btn
    finally:
        card.close()
        card.deleteLater()
