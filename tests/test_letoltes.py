"""Letöltéskezelő: letöltés, folytatás megszakadás után, fájlnevek, Firefox-gazda."""
import io
import json
import os
import shutil
import struct
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

DATA = bytes(range(256)) * 4096          # 1 MB


class _Handler(BaseHTTPRequestHandler):
    cut_after = None                      # ennyi bájt után bontja a kapcsolatot (egyszer)
    no_range = False
    slow = False
    hold = None                           # threading.Event: 256 KB után megáll, amíg a teszt el nem engedi
    seen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        cls = type(self)
        cls.seen.append(dict(path=self.path, range=self.headers.get("Range"),
                             cookie=self.headers.get("Cookie"), referer=self.headers.get("Referer")))
        if self.path.startswith("/nincs"):
            self.send_error(404)
            return
        start = 0
        rng = self.headers.get("Range")
        if rng and not cls.no_range:
            start = int(rng.split("=")[1].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(DATA) - 1}/{len(DATA)}")
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(len(DATA) - start))
        if self.path.startswith("/nevvel"):
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''%C3%A1rv%C3%ADz%20t%C5%B1r%C5%91.bin")
        self.end_headers()
        body = DATA[start:]
        if cls.cut_after is not None:
            n, cls.cut_after = cls.cut_after, None
            self.wfile.write(body[:n])
            self.wfile.flush()
            self.connection.shutdown(2)
            return
        if cls.slow:
            try:
                for i in range(0, len(body), 32768):
                    if i >= 262144 and cls.hold is not None:
                        cls.hold.wait(15)             # nem időzítésen múlik: a teszt dönti el, mikor menjen tovább
                    self.wfile.write(body[i:i + 32768])
                    self.wfile.flush()
                    time.sleep(0.002)
            except (BrokenPipeError, ConnectionResetError):
                pass                                  # a kliens közben megszakította (szünet / kilépés)
            return
        self.wfile.write(body)


@pytest.fixture
def server():
    _Handler.cut_after, _Handler.no_range, _Handler.slow, _Handler.seen = None, False, False, []
    _Handler.hold = None
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    if _Handler.hold is not None:
        _Handler.hold.set()                           # a várakozó kiszolgáló-szálak se ragadjanak bent
    srv.shutdown()


def _wait(app, cond, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def _mgr(tmp):
    from kapocs.letoltes import DownloadManager
    return DownloadManager(store=os.path.join(tmp, "dl.json"))


def test_letoltes_es_nev(app, tmp, server):
    m = _mgr(tmp)
    d = m.add(server + "/nevvel/x?y=1", folder=tmp)
    assert _wait(app, lambda: d.state == "done"), d.error
    assert d.name == "árvíz tűrő.bin"
    assert open(d.path, "rb").read() == DATA
    assert not os.path.exists(d.path + ".part")
    d2 = m.add(server + "/nevvel/x", folder=tmp)
    assert _wait(app, lambda: d2.state == "done")
    assert d2.name == "árvíz tűrő (1).bin"


def test_folytatas_megszakadas_utan(app, tmp, server, monkeypatch):
    import kapocs.letoltes as L
    monkeypatch.setattr(L, "RETRY_DELAYS", (0.05,))
    _Handler.cut_after = 300_000
    m = _mgr(tmp)
    d = m.add(server + "/fajl.bin", folder=tmp, referrer="https://pelda.hu/oldal",
              cookies=[{"name": "sess", "value": "abc", "domain": "127.0.0.1", "path": "/",
                        "hostOnly": True}])
    assert _wait(app, lambda: d.state == "done"), d.error
    assert open(d.path, "rb").read() == DATA
    assert len(_Handler.seen) >= 2                            # (lassú gépen egy újrapróbálás több is lehet)
    assert _Handler.seen[0]["range"] is None
    # folytatta, nem elölről: minden újabb kérés Range-dzsel, a már lemezen lévő rész után
    assert all(s["range"] and 0 < int(s["range"][6:-1]) <= 300_000 for s in _Handler.seen[1:]), [s["range"] for s in _Handler.seen]
    assert _Handler.seen[1]["range"] == "bytes=300000-" or len(_Handler.seen) > 2
    assert _Handler.seen[0]["cookie"] == "sess=abc"
    assert _Handler.seen[0]["referer"] == "https://pelda.hu/oldal"


def test_szunet_mentes_es_ujrainditas_utan(app, tmp, server):
    from kapocs.letoltes import DownloadManager
    _Handler.slow, _Handler.hold = True, threading.Event()
    m = _mgr(tmp)
    d = m.add(server + "/nagy.bin", folder=tmp)
    assert _wait(app, lambda: d.done > 100_000)
    assert d.state == "running"                   # a szerver itt vár: biztosan nem ért még véget
    m.shutdown()                                  # „kilépés” futás közben
    saved = json.load(open(os.path.join(tmp, "dl.json")))
    assert saved[0]["state"] == "queued" and 0 < saved[0]["done"] < len(DATA)
    _Handler.slow = False
    _Handler.hold.set()
    m2 = DownloadManager(store=os.path.join(tmp, "dl.json"))     # „újraindítás”: magától folytatja
    d2 = m2.items[0]
    assert _wait(app, lambda: d2.state == "done"), d2.error
    assert open(d2.path, "rb").read() == DATA
    assert _Handler.seen[-1]["range"] is not None             # folytatta, nem elölről


def test_szunet_es_folytatas(app, tmp, server):
    _Handler.slow, _Handler.hold = True, threading.Event()
    m = _mgr(tmp)
    d = m.add(server + "/lassu.bin", folder=tmp)
    assert _wait(app, lambda: d.done > 100_000)
    assert d.state == "running"
    d.pause()
    assert d.state == "paused" and d.reply is None
    _Handler.slow = False
    _Handler.hold.set()
    d.resume_()
    assert _wait(app, lambda: d.state == "done"), d.error
    assert open(d.path, "rb").read() == DATA


def test_ha_a_szerver_nem_tud_folytatni(app, tmp, server, monkeypatch):
    import kapocs.letoltes as L
    monkeypatch.setattr(L, "RETRY_DELAYS", (0.05,))
    _Handler.cut_after, _Handler.no_range = 200_000, True
    m = _mgr(tmp)
    d = m.add(server + "/f.bin", folder=tmp)
    assert _wait(app, lambda: d.state == "done"), d.error
    assert open(d.path, "rb").read() == DATA                 # elölről, de hibátlanul
    assert "elölről" in d.note


def test_http_hiba(app, tmp, server):
    m = _mgr(tmp)
    d = m.add(server + "/nincs.bin", folder=tmp)
    assert _wait(app, lambda: d.state == "error")
    assert "404" in d.error
    assert not [n for n in os.listdir(tmp) if n.endswith(".part")]


def test_firefoxbol_jott_elhasznalt_link(app, tmp, server):
    m = _mgr(tmp)
    d = m.add(server + "/nincs.bin", folder=tmp, source="firefox")
    assert _wait(app, lambda: d.state == "error")
    assert "404" in d.error and "egyszer használatos" in d.error
    d2 = m.add(server + "/nincs2.bin", folder=tmp)          # kézzel beillesztett: nincs Firefoxos tanács
    assert _wait(app, lambda: d2.state == "error")
    assert "Firefox" not in d2.error


@pytest.mark.skipif(not shutil.which("node"), reason="nincs Node.js")
def test_bovitmeny_szabalyai():
    from kapocs.letoltes import FIREFOX_DIR
    script = os.path.join(os.path.dirname(__file__), "bovitmeny_szabalyok.js")
    lib = os.path.join(FIREFOX_DIR, "bovitmeny", "szabalyok.js")
    r = subprocess.run(["node", script, lib], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr


def test_bovitmeny_szabalyai_betoltodnek():
    from kapocs.letoltes import FIREFOX_DIR
    man = json.load(open(os.path.join(FIREFOX_DIR, "bovitmeny", "manifest.json"), encoding="utf-8"))
    assert man["background"]["scripts"] == ["szabalyok.js", "hatter.js"]
    assert "webRequest" in man["permissions"]


def test_rossz_link(app, tmp):
    m = _mgr(tmp)
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "", "ftp://x/y"):
        with pytest.raises(ValueError):
            m.add(bad)


def test_fajlnevek():
    from kapocs.letoltes import filename_from_disposition, name_from_url, safe_name
    assert filename_from_disposition('attachment; filename="a b.zip"') == "a b.zip"
    assert filename_from_disposition("attachment; filename=../../evil.sh") == "evil.sh"
    assert name_from_url("https://x.hu/mappa/k%C3%A9p.jpg?s=1") == "kép.jpg"
    assert safe_name("..\\..\\x\n.txt") == "x.txt"


def test_parancs_ertelmezese():
    from kapocs.letoltes import parse_download_command
    ok = parse_download_command(json.dumps({"cmd": "download", "dl": {
        "url": "https://x.hu/a.zip", "filename": "../a.zip", "cookies": [{"name": "a"}, "rossz"]}}).encode())
    assert ok["url"] == "https://x.hu/a.zip" and ok["name"] == "a.zip" and ok["cookies"] == [{"name": "a"}]
    assert parse_download_command(b'{"cmd": "download", "dl": {"url": "file:///etc/passwd"}}') is None
    assert parse_download_command(b'{"cmd": "show", "paths": []}') is None
    assert parse_download_command(b"show") is None


def test_firefox_gazda_uzenet():
    from kapocs import firefox_host as H
    buf = io.BytesIO()
    H.write_message(buf, {"action": "download", "url": "https://x.hu/f"})
    raw = buf.getvalue()
    assert struct.unpack("@I", raw[:4])[0] == len(raw) - 4
    assert H.read_message(io.BytesIO(raw)) == {"action": "download", "url": "https://x.hu/f"}
    assert H.handle({"action": "ping"}) == {"ok": True}
    assert H.handle({"action": "download", "url": "data:text/plain,x"})["ok"] is False
    c = H.clean_download({"url": "https://x.hu/f", "folder": "relativ", "cookies": [{"name": "a", "domain": "x.hu", "extra": 1}]})
    assert c["folder"] == "" and c["cookies"] == [{"name": "a", "value": None, "domain": "x.hu",
                                                   "path": None, "secure": None, "hostOnly": None}]


def test_firefox_gazda_bejegyzese(tmp):
    from kapocs.letoltes import install_firefox_host, EXTENSION_ID
    d = os.path.join(tmp, "nmh")
    assert install_firefox_host(data_dir=tmp, dirs=[d]) == ""
    man = json.load(open(os.path.join(d, "kapocs.json")))
    assert man["name"] == "kapocs" and man["type"] == "stdio"
    assert man["allowed_extensions"] == [EXTENSION_ID]
    assert os.access(man["path"], os.X_OK)
    mtime = os.path.getmtime(man["path"])
    time.sleep(0.01)
    install_firefox_host(data_dir=tmp, dirs=[d])            # változás nélkül nem ír újra
    assert os.path.getmtime(man["path"]) == mtime


def test_bovitmeny_azonosito_egyezik():
    from kapocs.letoltes import EXTENSION_ID, FIREFOX_DIR
    man = json.load(open(os.path.join(FIREFOX_DIR, "bovitmeny", "manifest.json"), encoding="utf-8"))
    gecko = man["browser_specific_settings"]["gecko"]
    assert gecko["id"] == EXTENSION_ID
    assert gecko["data_collection_permissions"] == {"required": ["none"]}
    assert "nativeMessaging" in man["permissions"]


def test_letoltesi_mappa_csak_biztonsagos(tmp):
    from kapocs.letoltes import safe_download_folder
    ok = os.path.join(tmp, "Letöltések")
    os.makedirs(ok)
    assert safe_download_folder(ok) == os.path.realpath(ok)
    hidden = os.path.join(tmp, ".config", "autostart")
    os.makedirs(hidden)
    assert safe_download_folder(hidden) == ""                 # rejtett mappa: soha
    link = os.path.join(tmp, "ártatlan")
    os.symlink(hidden, link)
    assert safe_download_folder(link) == ""                   # linkkel sem csapható be
    for bad in ("/etc", "/usr/bin", "/", "/run/user", "relativ/ut", "", os.path.join(tmp, "nincs-ilyen")):
        assert safe_download_folder(bad) == "", bad


def test_rossz_mappa_helyett_mentesi_mappa(app, tmp):
    from kapocs.letoltes import save_dir
    m = _mgr(tmp)
    hidden = os.path.join(tmp, ".config", "autostart")
    os.makedirs(hidden)
    d = m.add("http://127.0.0.1:9/x.desktop", folder=hidden)
    assert d.folder == save_dir()
    m.remove(d)
    assert d.name == "" or not d.name.startswith(".")
    from PyQt6.QtTest import QTest
    QTest.qWait(100)                     # a kérés még a kezelő élete alatt záruljon le (különben összeomlik a Qt)


def test_rejtett_fajlnev_nem_lesz_rejtett():
    from kapocs.letoltes import safe_name
    assert safe_name(".bashrc") == "bashrc"
    assert safe_name("..profile") == "profile"


def test_ellenorzoosszeg_ertelmezese():
    from kapocs.letoltes import parse_checksum
    h = "A" * 64
    assert parse_checksum(h) == "sha256:" + "a" * 64
    assert parse_checksum(f"sha256:{h}") == "sha256:" + "a" * 64
    assert parse_checksum(f"{h.lower()}  demo-24.04.iso") == "sha256:" + "a" * 64
    assert parse_checksum("d41d8cd98f00b204e9800998ecf8427e") == "md5:d41d8cd98f00b204e9800998ecf8427e"
    assert parse_checksum("b" * 128).startswith("sha512:")
    assert parse_checksum("nem hash") == "" and parse_checksum("abc123") == ""


def test_ellenorzes_a_vegen(app, tmp, server):
    import hashlib
    m = _mgr(tmp)
    good = hashlib.sha256(DATA).hexdigest()
    d = m.add(server + "/jo.bin", folder=tmp)
    assert d.set_checksum(f"SHA256 ({good})")
    assert _wait(app, lambda: d.verify in ("ok", "bad", "error")), d.state
    assert d.verify == "ok"
    seen = []
    m.verified.connect(lambda it: seen.append(it.verify))
    assert d.set_checksum("0" * 64)                       # rossz összeg: kész fájlnál azonnal ellenőriz
    assert _wait(app, lambda: d.verify in ("bad", "ok", "error"))
    assert d.verify == "bad" and seen == ["bad"]
    m.save()
    saved = json.load(open(os.path.join(tmp, "dl.json")))
    assert saved[0]["checksum"] == "sha256:" + "0" * 64 and saved[0]["verify"] == "bad"


def test_ellenorzoosszeg_kartya(app, tmp, server):
    from kapocs.letoltes import DownloadsPage
    m = _mgr(tmp)
    page = DownloadsPage(None, m)
    d = m.add(server + "/k.bin", folder=tmp)
    d.set_checksum("1" * 64)
    assert _wait(app, lambda: d.verify == "bad")
    app.processEvents()
    card = page.cards_by_id[d.id]
    assert card.check.text().startswith("✖ SHA256 NEM egyezik")


def test_egyszerre_futo_letoltesek_szama(app, tmp):
    from kapocs.common import QSettings, APP_ID
    from kapocs.letoltes import PARALLEL_KEY, DownloadManager
    m = _mgr(tmp)
    m.set_max_parallel(5)
    assert m.max_parallel == 5 and int(QSettings(APP_ID, APP_ID).value(PARALLEL_KEY)) == 5
    m.set_max_parallel(99)
    assert m.max_parallel == 10
    m.set_max_parallel("x")
    assert m.max_parallel == 3
    m.set_max_parallel(2)
    m2 = DownloadManager(store=os.path.join(tmp, "dl2.json"), autostart=False)
    assert m2.max_parallel == 2
    m2.deleteLater()
    m.set_max_parallel(3)


def test_kezi_link_neve():
    from kapocs.letoltes import DownloadsPage
    f = DownloadsPage.custom_name
    assert f("", "film.mkv") == ""                    # üres: automatikus név
    assert f("film.mkv", "film.mkv") == ""            # változatlan: automatikus név
    assert f("Lara Croft", "13892eb9.mkv") == "Lara Croft.mkv"   # a kiterjesztést pótolja
    assert f("Lara Croft.mp4", "13892eb9.mkv") == "Lara Croft.mp4"
    assert f("al/mappa/nev.zip", "x") == "nev.zip"    # mappát nem engedünk
    assert f("Valami", "13892eb9cec35") == "Valami"


def test_link_sugo_rovid():
    from kapocs.letoltes import url_tooltip
    long = "https://dl.example.com/files/Big%20Film.mp4?token=" + "%2Cowner_id%3A941395" * 40
    tip = url_tooltip(long)
    first = tip.split("\n")[0]
    assert first == "dl.example.com/files/Big Film.mp4?…" and "Link másolása" in tip
    assert len(url_tooltip("https://h.net/" + "a" * 300 + ".mkv").split("\n")[0]) <= 90
    assert url_tooltip("") == ""


def test_letoltes_kozbeni_atnevezes_mentes_es_utkozes(app, tmp_path):
    from pathlib import Path
    from kapocs.letoltes import Download, DownloadManager

    store = str(tmp_path / "downloads.json")
    manager = DownloadManager(store=store, autostart=False)
    item = Download(manager, url="https://example.com/file.mp4", name="eredeti.mp4",
                    folder=str(tmp_path), path=str(tmp_path / "eredeti.mp4"), state="running")
    manager.items.append(item)
    Path(item.part).write_bytes(b"partial download")
    assert item.rename_on_completion("uj.mp4")
    assert Path(item.part).read_bytes() == b"partial download"

    restored = DownloadManager(store=store, autostart=False).items[0]
    assert restored.final_name == "uj.mp4"
    assert restored.part == item.part
    existing = tmp_path / "uj.mp4"
    existing.write_bytes(b"existing file")
    restored._complete()
    assert existing.read_bytes() == b"existing file"
    assert restored.name == "uj (1).mp4"
    assert Path(restored.path).read_bytes() == b"partial download"


def test_download_statistics_filters_and_handles_unknown_size(app, tmp_path):
    from kapocs.letoltes import Download, DownloadManager, DownloadsPage

    manager = DownloadManager(store=str(tmp_path / "downloads.json"), autostart=False)
    for state, done, total in (("running", 2**30, 0), ("queued", 0, 2**30),
                               ("done", 2**30, 2**30)):
        manager.items.append(Download(manager, id=state, url="https://example.com/file",
                                      state=state, done=done, total=total))
    page = DownloadsPage(None, manager)
    try:
        assert page.stats.ring.counts == (1, 1, 0, 0)          # a sorban álló nincs a gyűrűben
        assert [b.text() for b in page.stats.buttons] == ["Folyamatban", "Kész", "Összesen"]
        assert page.stats.values[2][0].text() == "3 db"        # a sorban álló is beleszámít
        assert page.stats.values[0][2].text() == "1,00 GB"
        assert page.stats.values[0][3].text() == "0,00 GB + ?"
        assert page.cards_by_id["running"].bar.percentage() is None
        page.stats.buttons[1].click()
        assert not page.cards_by_id["done"].isHidden()
        assert page.cards_by_id["running"].isHidden()
        page.stats.buttons[2].click()
        assert not page.cards_by_id["running"].isHidden()
    finally:
        page.close()
        page.deleteLater()


def test_az_atnevezo_ablak_haromszor_olyan_szeles(app, tmp_path):
    from types import SimpleNamespace
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication, QInputDialog, QWidget
    from kapocs.letoltes import DownloadCard

    class Card(QWidget):                          # csak az átnevezéshez kellő részek
        _rename = DownloadCard._rename
    names, seen = [], []
    card = Card()
    card.item = SimpleNamespace(final_name="", name="regi.mp4", url="", folder=str(tmp_path), path="",
                                mgr=SimpleNamespace(reserved=set()),
                                rename_on_completion=lambda name: names.append(name) or True)
    card.page = SimpleNamespace(custom_name=lambda text, _current: text)

    def answer(accept):
        dialog = QApplication.activeModalWidget()
        seen.append((dialog.width(), dialog.sizeHint().width(), dialog.textValue()))
        dialog.setTextValue("uj.mp4")
        dialog.accept() if accept else dialog.reject()
    for accept in (False, True):
        QTimer.singleShot(50, lambda accept=accept: answer(accept))
        card._rename()
    limit = card.screen().availableGeometry().width() * 9 // 10
    assert all(w == min(3 * hint, limit) and w > 2 * hint and text == "regi.mp4" for w, hint, text in seen), seen
    assert names == ["uj.mp4"]                    # a Mégse nem nevez át


@pytest.fixture(params=[7, 9, 13])                          # más gépen más a betű: ne fix szélességtől függjön
def betu(app, request):
    from PyQt6.QtGui import QFont
    old = app.font()
    font = QFont(old)
    font.setPointSize(request.param)
    app.setFont(font)
    yield request.param
    app.setFont(old)


def test_kartya_maga_a_folyamatjelzo(app, betu, monkeypatch):
    from kapocs import common
    # Az egyszínű folyamatjelző és az egysoros fejléc a hagyományos téma része.
    monkeypatch.setitem(common._ICON_STYLE, "value", "color")
    from types import SimpleNamespace
    from PyQt6.QtGui import QColor
    from kapocs.letoltes import Download, DownloadCard, contrast, readable
    item = Download(None, url="https://pelda.hu/x")
    item.name, item.state, item.done, item.total = "Nagyon.Hosszu.Fajlnev." * 12 + "rar", "running", 40, 100
    card = DownloadCard(SimpleNamespace(ctrl=None), item)
    card.show()
    app.processEvents()
    one_row_from = card.ONE_ROW * card.fontMetrics().averageCharWidth()      # ekkora hasznos szélességtől egy sor
    roomy_from = round(4.7 * card.close_btn.width())                         # és ekkorától fér a típus a gombokhoz
    for width in (1000, one_row_from - 10, roomy_from - 10, 1000):
        width = width if width == 1000 else width + 22
        card.resize(width, card.sizeHint().height())
        app.processEvents()
        inner = card.contentsRect().width() - 22
        one_row, roomy = inner >= one_row_from, inner >= roomy_from
        title, detail, badge = card.title.geometry(), card.detail.geometry(), card.badge.geometry()
        assert (abs(title.center().y() - detail.center().y()) <= 2) == one_row, width
        assert (abs(badge.center().y() - card.pause_btn.geometry().center().y()) <= 1) == roomy, width
        assert detail.right() <= card.width() and badge.right() <= card.width()
        # a technikai adat teljes, csak a név rövidül
        assert card.detail.width() >= card.detail.fontMetrics().horizontalAdvance(card.detail.text()), width
        assert card.title.width() < card.title.sizeHint().width()
    assert card.folder_btn.x() < card.badge.x() < card.close_btn.x() and card.badge.text() == "HTTP"
    assert card.fill_width() == 400 and "40%" in card.info.text() and card.info.x() < card.pause_btn.x()
    picture = card.grab().toImage()
    ratio = picture.width() / card.width()
    track, fill = card.colors()
    at = lambda x: picture.pixelColor(round(x * ratio), round(3 * ratio))
    assert at(395) == fill and at(405) == track
    item.state, item.done = "done", 100
    card.refresh()
    assert card.fill_width() == 1000 and card.info.text() == "" and card.colors()[1] != fill
    card.hide()
    # a felirat minden alapon olvasható, akkor is, ha a választott betűszín beleolvadna
    for own in ("#000000", "#ffffff", "#fdeebb"):
        for back in ("#fdeebb", "#4a70d0", "#f3b58a", "#cfebd9", "#22543f"):
            assert contrast(QColor(back), readable(QColor(back), QColor(own))) >= 4.5


def test_a_ket_oszlop_vegig_egy_vonalban(app, tmp_path):
    from PyQt6.QtCore import QPoint
    from kapocs.letoltes import Download, DownloadManager, DownloadsPage
    mgr = DownloadManager(store=str(tmp_path / "dl.json"), autostart=False)
    page = DownloadsPage(None, mgr)
    try:
        for n in range(2):
            mgr.items.append(Download(mgr, url="https://pelda.hu/x", name=f"{n}.bin", state="paused", total=10))
            page._added(mgr.items[-1])
        page.show()
        narrow = max(1120, 2 * page.stats.minimumSizeHint().width() + 40)        # széles betűvel több hely kell
        for width in (narrow + 600, narrow, narrow + 600):
            page.resize(width, 800)
            page._update_summary()
            for _ in range(5):
                app.processEvents()
            place = lambda w: (w.mapTo(page, QPoint(0, 0)).x(), w.width())
            rows = [[place(box.itemAt(i).widget()) for i in range(2)] for box in (page.overview, page.input_panels)]
            rows.append(sorted(place(card) for card in page.cards_by_id.values()))
            assert rows[0] == rows[1] == rows[2] and rows[0][0][1] == rows[0][1][1], (width, rows)
        assert len(page.stats.values[0]) == 4                  # az Összesen oszlop kikerült, a sor maradt
    finally:
        mgr.shutdown()
        page.deleteLater()


def test_http_torrent_szuro(app, tmp_path):
    from kapocs.letoltes import Download, DownloadManager, DownloadsPage, TorrentItem, VideoItem
    manager = DownloadManager(store=str(tmp_path / "downloads.json"), autostart=False)
    for cls, key, url in ((Download, "a.zip", "http://example.org/a.zip"),
                          (Download, "b.mp4", "https://example.org/b.mp4"),
                          (TorrentItem, "torrent", "https://example.org/a.torrent"),
                          (VideoItem, "video", "https://vimeo.com/123")):
        manager.items.append(cls(manager, id=key, name=key, url=url, state="paused", folder=str(tmp_path)))
    page = DownloadsPage(None, manager)
    try:
        buttons = {b.text(): b for b in page.tools.filters.buttons()}
        for label, expected in (("HTTP", {"a.zip", "b.mp4"}), ("Torrent", {"torrent"}),
                                ("Archívum", {"a.zip"}), ("Videó", {"b.mp4", "video"}),
                                ("Összes", {"a.zip", "b.mp4", "torrent", "video"})):
            buttons[label].click()
            assert {k for k, card in page.cards_by_id.items() if not card.isHidden()} == expected
            assert page.stats.values[2][0].text() == f"{len(expected)} db"
    finally:
        page.close()
        page.deleteLater()


def test_cookie_separation(app, tmp, server):
    m = _mgr(tmp)
    first = m.add(server + "/one.bin", folder=tmp, cookies=[
        dict(name="session", value="only-first", domain="127.0.0.1", hostOnly=True, path="/")])
    second = m.add(server + "/two.bin", folder=tmp)
    assert _wait(app, lambda: first.finished and second.finished)
    assert sorted(x["cookie"] or "" for x in _Handler.seen) == ["", "session=only-first"]
    assert first.nam is second.nam is None


def test_private_history(app, tmp):
    store = os.path.join(tmp, "dl.json")
    with open(store, "w") as f:
        json.dump([dict(url="https://user:secret@example.org/key?token=secret#secret",
                        cookies=[dict(value="secret")], referrer="https://secret/",
                        source="firefox", state="queued")], f)
    m = _mgr(tmp)
    item = m.items[0]
    item.resume_()
    assert item.state == "error" and not item.cookies and item.url == "https://example.org/"
    with open(store) as f:
        assert "secret" not in f.read()
    assert _mgr(tmp).items[0].needs_link


def test_firefox_consent(app, monkeypatch, tmp_path):
    from kapocs import firefox_host as host
    from PyQt6 import QtCore
    settings = QtCore.QSettings(str(tmp_path / "policy.ini"), QtCore.QSettings.Format.IniFormat)
    monkeypatch.setattr(QtCore, "QSettings", lambda *args: settings)
    sent = []
    monkeypatch.setattr(host, "send_to_kapocs", lambda data: sent.append(data) or True)
    msg = dict(action="download", url="https://example.org/a", cookies=[dict(name="id", domain="example.org")])
    assert not host.handle(msg)["ok"]
    msg.update(protocol=2, private=False, withCookies=True)
    assert not host.handle(msg)["ok"]
    settings.setValue("opt/firefox_cookies", True)
    assert not host.handle(dict(msg, private=True))["ok"]
    assert not host.handle(dict(msg, withCookies=False))["ok"]
    assert not host.handle(dict(msg, url="http://example.org/a"))["ok"]
    assert not sent and host.handle(msg)["ok"] and len(sent) == 1


@pytest.mark.skipif(not shutil.which("node"), reason="nincs Node.js")
def test_firefox_private_windows():
    from kapocs.letoltes import FIREFOX_DIR
    with open(os.path.join(FIREFOX_DIR, "bovitmeny", "manifest.json")) as f:
        assert json.load(f)["incognito"] == "not_allowed"
    script = os.path.join(os.path.dirname(__file__), "firefox_adatvedelem.js")
    subprocess.run(["node", script], check=True, timeout=30)


def test_private_restart_wallet(app, tmp, server, monkeypatch):
    from kapocs import letoltes as dl, biztonsag
    wallet = {}
    monkeypatch.setattr(biztonsag, "wallet_entry", lambda k, v=None: wallet.setdefault(k, v))
    monkeypatch.setattr(dl, "DL_STORE", os.path.join(tmp, "dl.json"))
    m = _mgr(tmp)
    _Handler.slow, _Handler.hold = True, threading.Event()
    d = m.add(server + "/nagy.bin?secret=hidden", folder=tmp, source="telefon")
    try:
        assert _wait(app, lambda: d.done > 100000)
        m.shutdown()
        saved = open(dl.DL_STORE).read()
        assert "hidden" not in saved and "resume_box" in saved
    finally:
        _Handler.slow = False
        _Handler.hold.set()
    m2 = dl.DownloadManager(store=dl.DL_STORE)
    d2 = m2.items[0]
    assert _wait(app, lambda: d2.state == "done"), d2.error
    assert open(d2.path, "rb").read() == DATA
    assert _Handler.seen[-1]["range"]
    assert "resume_box" not in open(dl.DL_STORE).read()


def test_replacement_checks_partial(app, tmp, server):
    from kapocs.letoltes import Download
    m = _mgr(tmp)
    path = os.path.join(tmp, "test.bin")
    d = Download(m, state="error", needs_link=True, path=path, total=len(DATA), folder=tmp)
    m.items.append(d)
    with open(d.part, "wb") as f:
        f.write(b"x" * 150000)
    d.replace_link(server + "/test.bin")
    assert _wait(app, lambda: d.state == "error")
    assert open(d.part, "rb").read() == b"x" * 150000
    with open(d.part, "wb") as f:
        f.write(DATA[:150000])
    d.replace_link(server + "/test.bin")
    assert _wait(app, lambda: d.state == "done"), d.error
    assert open(path, "rb").read() == DATA


# --- a félkész fájlhoz a meghajtón (a Kapocson kívül) nyúlnak
def _half(app, tmp, server):
    _Handler.slow, _Handler.hold = True, threading.Event()
    m = _mgr(tmp)
    d = m.add(server + "/nagy.bin", folder=tmp)
    assert _wait(app, lambda: d.done > 100_000) and d.state == "running"
    return m, d


def _go():
    _Handler.slow = False
    _Handler.hold.set()


@pytest.mark.parametrize("new, result", [("masnev.bin", "masnev.bin"), ("masnev.bin.part", "masnev.bin"),
                                         ("al/masnev.bin", "al/masnev.bin")])
def test_meghajton_atnevezett_felkesz_fajlt_koveti(app, tmp, server, new, result):
    os.mkdir(os.path.join(tmp, "al"))
    m, d = _half(app, tmp, server)
    old = d.path
    os.rename(d.part, os.path.join(tmp, new))
    _go()
    assert _wait(app, lambda: d.finished) and d.state == "done", d.error
    assert d.path == os.path.join(tmp, result) and d.name == "masnev.bin"
    assert open(d.path, "rb").read() == DATA
    assert not os.path.lexists(old) and not os.path.lexists(old + ".part")        # nincs mellette üres fájl
    assert not os.path.lexists(d.part) and not m.reserved


def test_szunetben_atnevezett_felkesz_fajlt_folytatja(app, tmp, server):
    m, d = _half(app, tmp, server)
    d.pause()
    _go()
    os.rename(d.part, os.path.join(tmp, "masnev.bin"))
    d.resume_()
    assert _wait(app, lambda: d.finished) and d.state == "done", d.error
    assert d.path == os.path.join(tmp, "masnev.bin") and open(d.path, "rb").read() == DATA
    assert _Handler.seen[-1]["range"]                                             # folytatta, nem elölről


def test_letoltes_kozben_torolt_fajl_nem_lesz_kesz(app, tmp, server):
    m, d = _half(app, tmp, server)
    os.remove(d.part)
    _go()
    assert _wait(app, lambda: d.finished)
    assert d.state == "error" and "eltűnt" in d.error and not os.path.lexists(d.path)
    d.resume_()                                                                   # elölről újra letölthető
    assert _wait(app, lambda: d.finished) and d.state == "done", d.error
    assert open(d.path, "rb").read() == DATA


def test_a_foglalt_nevet_nem_irja_felul(app, tmp, server):
    m, d = _half(app, tmp, server)
    other = os.path.join(tmp, "masnev.bin.part")
    open(other, "wb").write(b"mas")
    os.rename(d.part, os.path.join(tmp, "masnev.bin"))
    _go()
    assert _wait(app, lambda: d.finished) and d.state == "done", d.error
    assert open(other, "rb").read() == b"mas" and open(d.path, "rb").read() == DATA


@pytest.mark.parametrize("filename,stem", [
    ("1080p.mp4", "1080p"), ("film.2026.mkv", "film.2026"), ("README", "README"),
    (".rejtett", ".rejtett"), ("🎬 film.mp4", "🎬 film")])
def test_letoltes_atnevezes_kijeloles(app, tmp_path, filename, stem):
    from types import SimpleNamespace
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication, QLineEdit, QWidget
    from kapocs.letoltes import DownloadCard
    class Card(QWidget):
        _rename = DownloadCard._rename
    card = Card()
    card.item = SimpleNamespace(final_name="", name=filename, url="")
    seen = []
    def answer():
        dialog = QApplication.activeModalWidget()
        edit = dialog.findChild(QLineEdit)
        seen.append(edit.selectedText())
        edit.insert("uj")
        seen.append(edit.text())
        dialog.reject()
    QTimer.singleShot(60, answer)
    card._rename()
    assert seen == [stem, "uj" + filename[len(stem):]]


def test_telefon_adatkimaradas(app, tmp, server, monkeypatch):
    import kapocs.letoltes as L
    from kapocs.web import start_download, download_rows
    monkeypatch.setitem(globals(), "DATA", DATA * 24)
    monkeypatch.setattr(L, "STALL_TIMEOUT_MS", 1000)
    monkeypatch.setattr(L, "RETRY_DELAYS", (0.25,))
    stop = 22 * 1024 * 1024
    original = _Handler.do_GET
    _Handler.hold = threading.Event()

    def stall(self):
        if self.path != "/stall.bin" or self.headers.get("Range"):
            return original(self)
        self.send_response(200)
        self.send_header("Content-Length", str(len(DATA)))
        self.end_headers()
        self.wfile.write(DATA[:stop])
        self.wfile.flush()
        _Handler.hold.wait(15)

    monkeypatch.setattr(_Handler, "do_GET", stall)
    mgr = _mgr(tmp)
    add = mgr.add
    monkeypatch.setattr(mgr, "add", lambda url, **kw: add(url, folder=tmp, **kw))
    assert not start_download(mgr, server + "/stall.bin")[1]
    d = mgr.items[0]
    assert _wait(app, lambda: d.done == stop, 5)
    other = add(server + "/other.bin", folder=tmp)
    assert _wait(app, lambda: d.state == "waiting", 4), d.error
    assert "időtúllépés" in d.error, d.error
    assert any(d.error in row["text"] for row in download_rows(mgr))
    assert _wait(app, lambda: d.state == other.state == "done", 5), d.error
    assert any(r["range"] == f"bytes={stop}-" for r in _Handler.seen)
    assert open(d.path, "rb").read() == DATA


def test_atviteli_uveg_valodi_hatar_es_szunet(app, tmp_path, monkeypatch):
    from kapocs import atviteli_uveg as glass, common, felulet
    from kapocs.letoltes import Download, DownloadManager, DownloadsPage
    monkeypatch.setitem(common._ICON_STYLE, "value", "liquid")
    monkeypatch.setitem(felulet.VALUES, "quiet", False)
    mgr = DownloadManager(store=str(tmp_path / "demo.json"), autostart=False)
    item = Download(mgr, id="demo", name="demo.zip", url="https://example.com/demo.zip",
                    state="running", done=52, total=100)
    mgr.items.append(item)
    page = DownloadsPage(None, mgr)
    try:
        page.resize(880, 600)
        page.show()
        app.processEvents()
        card = page.cards_by_id["demo"]
        card.grab()
        assert card.fill_width() == round(card.width() * .52)
        assert card.flow.timer.isActive()
        card.flow.changed = glass.monotonic() - 6
        card.grab()
        assert not card.flow.timer.isActive()
        item.done = 60
        card.refresh()
        card.grab()
        assert card.flow.timer.isActive()
        item.state = "paused"
        card.refresh()
        card.grab()
        assert not card.flow.timer.isActive()
        assert card.fill_width() == round(card.width() * .60)
        item.state, item.total = "running", 0
        card.refresh()
        card.grab()
        assert card.fill_width() == 0 and not card.flow.timer.isActive()
    finally:
        page.close()
        page.deleteLater()


def test_atviteli_uveg_stilusok_es_csendes_mod(app, monkeypatch):
    from kapocs import felulet, porszallas
    from kapocs.atviteli_uveg import TransferBar
    bar = TransferBar(None)
    try:
        bar.resize(320, 32)
        bar.setValue(52)
        bar.show()
        monkeypatch.setitem(felulet.VALUES, "quiet", False)
        for style, _ in porszallas.STYLES:
            bar.flow.preview = lambda key=style: (key, (), [100, 100, 55, 75])
            assert not bar.grab().isNull()
            assert bar.flow.timer.isActive()
        monkeypatch.setitem(felulet.VALUES, "quiet", True)
        bar.grab()
        assert not bar.flow.timer.isActive()
        assert bar.value() == 52
    finally:
        bar.close()
        bar.deleteLater()
