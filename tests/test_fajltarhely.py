"""Fájltárhely-letöltő: felismerés, reklámszűrés, a böngészőmotor letöltése, folytatás újraindítás után."""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

DATA = bytes(range(256)) * 2048          # 512 KB


class _Handler(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        type(self).seen.append(dict(path=self.path, range=self.headers.get("Range"),
                                    cookie=self.headers.get("Cookie")))
        if self.path.startswith("/lejart"):
            self.send_error(404)
            return
        if self.path.startswith("/html"):                # lejárt link: 200 + a letöltőoldal HTML-je
            body = b"<html><body>Download page</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/oldal"):
            body = (b"<html><body><h1>film.bin</h1>"
                    b"<a id='dl' href='/fajl/film.bin'>Letoltes</a>"
                    b"<script>document.cookie='sess=abc123; path=/';"
                    b"setTimeout(function(){document.getElementById('dl').click()}, 300);</script>"
                    b"</body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/ureslap"):          # window.open("") – a címet csak később kapja
            body = (b"<html><body><script>setTimeout(function(){var w = window.open('', '_blank');"
                    b"setTimeout(function(){w.location.href = '/oldal';}, 300);}, 200);"
                    b"</script></body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/felugro"):
            body = (b"<html><body><script>setTimeout(function(){window.open('/oldal')}, 200);"
                    b"</script></body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/lassuoldal"):
            body = (b"<html><body><a id='dl' href='/lassufajl/film.bin'>x</a>"
                    b"<script>setTimeout(function(){document.getElementById('dl').click()}, 200);"
                    b"</script></body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/lassufajl"):       # lassan csorog: kilépés közben is fut
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="film.bin"')
            self.send_header("Content-Length", str(len(DATA)))
            self.end_headers()
            try:
                for i in range(0, len(DATA), 16384):
                    self.wfile.write(DATA[i:i + 16384])
                    self.wfile.flush()
                    time.sleep(0.25)
            except OSError:
                pass
            return
        if self.path.startswith("/nofolytatas"):     # Range-et figyelmen kívül hagyja: 200 + a teljes fájl
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(DATA)))
            self.end_headers()
            self.wfile.write(DATA)
            return
        start = 0
        rng = self.headers.get("Range")
        if rng:
            start = int(rng.split("=")[1].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(DATA) - 1}/{len(DATA)}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", 'attachment; filename="film.bin"')
        self.send_header("Content-Length", str(len(DATA) - start))
        self.end_headers()
        self.wfile.write(DATA[start:])


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture(autouse=True)
def _ablakok_lebontasa(app):
    """Minden teszt után: a nyitva maradt fájltárhely-ablakok bezárása és a halasztott törlések
    elvégzése – így egy esetleges hiba ennél a tesztnél derül ki, nem egy későbbinél."""
    yield
    from PyQt6.QtCore import QCoreApplication, QEvent
    from kapocs.fajltarhely import session
    for w in list(session().windows):
        w.close()
    for _ in range(3):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        app.processEvents()


def _wait(app, cond, secs=15):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def test_felismeres():
    from kapocs.fajltarhely import is_hoster_url, is_ad_url, same_site
    assert is_hoster_url("https://rapidgator.net/file/abc/film.mkv.html")
    assert is_hoster_url("https://www.rapidgator.net/file/abc")
    assert is_hoster_url("https://rg.to/file/abc")
    assert is_hoster_url("https://1fichier.com/?xyz")
    assert not is_hoster_url("https://example.com/rapidgator.net")
    assert not is_hoster_url("https://notrapidgator.net/file")
    assert not is_hoster_url("magnet:?xt=urn:btih:abc")
    assert not is_hoster_url("")
    assert is_ad_url("https://pagead2.googlesyndication.com/x.js")
    assert is_ad_url("https://a.popads.net/pop.js")
    assert not is_ad_url("https://rapidgator.net/")
    assert same_site("https://pr12.rapidgator.net/dl/x", "https://rapidgator.net/file/abc")
    assert not same_site("https://evil.com/", "https://rapidgator.net/")


def test_lista_azonos_a_bovitmennyel():
    """A Python-lista és a Firefox-bővítmény szabalyok.js listája ugyanaz legyen."""
    import re
    from kapocs.fajltarhely import HOSTER_HOSTS
    js = open(os.path.join(os.path.dirname(__file__), "..", "kapocs", "firefox", "bovitmeny",
                           "szabalyok.js"), encoding="utf-8").read()
    block = js.split("ONE_SHOT_HOSTS = [", 1)[1].split("];", 1)[0]
    assert set(re.findall(r'"([^"]+)"', block)) == set(HOSTER_HOSTS)


@pytest.mark.parametrize("old_cookies", [True, False])
def test_mentes_es_folytatas_ujrainditas_utan(app, tmp, server, old_cookies):
    """Újraindítás után a félkész .part fájlt csak nyilvános címnél folytatjuk (Range)."""
    from kapocs.letoltes import DownloadManager
    from kapocs.fajltarhely import WebDownload
    store = os.path.join(tmp, "dl.json")
    path = os.path.join(tmp, "film.bin")
    with open(path + ".part", "wb") as f:
        f.write(DATA[:100000])
    entry = dict(url=server + "/fajl/film.bin", name="film.bin", folder=tmp, path=path, total=len(DATA),
                 done=100000, state="queued", source="fájltárhely", page="https://rapidgator.net/file/x",
                 cookies=[dict(name="sess", value="abc123", domain="127.0.0.1", path="/", hostOnly=True)],
                 web=True)
    if not old_cookies:
        entry["cookies"] = []
    with open(store, "w", encoding="utf-8") as f:
        json.dump([entry], f)
    _Handler.seen.clear()
    mgr = DownloadManager(store=store)
    item = mgr.items[0]
    assert isinstance(item, WebDownload) and item.page.endswith("/file/x")
    if old_cookies:
        app.processEvents()
        assert item.state == "error" and item.needs_link and not item.cookies
        assert not _Handler.seen
        with open(path + ".part", "rb") as part:
            assert part.read() == DATA[:100000]
        with open(store) as saved:
            assert "abc123" not in saved.read()
        mgr.shutdown()
        return
    assert _wait(app, lambda: item.state == "done")
    with open(path, "rb") as f:
        assert f.read() == DATA
    req = [s for s in _Handler.seen if s["path"].startswith("/fajl")][-1]
    assert req["range"] == "bytes=100000-"
    assert not req["cookie"]
    d = item.to_dict()
    assert d["web"] is True and d["page"]
    mgr.shutdown()


def test_lejart_link_hibauzenete(app, tmp, server):
    from kapocs.letoltes import DownloadManager
    from kapocs.fajltarhely import WebDownload
    mgr = DownloadManager(store=os.path.join(tmp, "dl.json"), autostart=False)
    item = WebDownload(mgr, url=server + "/lejart/film.bin", folder=tmp, page="https://rapidgator.net/file/x")
    mgr.add_item(item)
    assert _wait(app, lambda: item.state == "error")
    assert "lejárt" in item.error and "Fájltárhely-oldal" in item.error
    mgr.shutdown()


def test_ablak_letolt_es_bezarul(app, tmp, server):
    """Valódi böngészőmotorral: az oldalon a letöltés elindul → a Kapocs listájába kerül, kész lesz,
    az ablak bezárul."""
    from kapocs.letoltes import DownloadManager
    from kapocs.fajltarhely import open_hoster_window, session, WebDownload
    mgr = DownloadManager(store=os.path.join(tmp, "dl.json"), autostart=False)
    w = open_hoster_window(mgr, server + "/oldal", folder=tmp)
    assert _wait(app, lambda: mgr.items, 30)
    item = mgr.items[0]
    assert isinstance(item, WebDownload) and item.page == server + "/oldal"
    assert any(c["name"] == "sess" for c in item.cookies)      # a folytatáshoz (kész után törlődik)
    assert _wait(app, lambda: item.state == "done", 30), (item.state, item.error)
    with open(os.path.join(tmp, "film.bin"), "rb") as f:
        assert f.read() == DATA
    assert not os.path.exists(os.path.join(tmp, "film.bin.part"))
    assert _wait(app, lambda: w not in session().windows)
    mgr.shutdown()


def test_felugro_ablak_a_fo_ablakban_nyilik(app, tmp, server):
    """Ugyanarra a tárhelyre vivő felugró ablak nem jelenik meg külön: a fő ablakban nyílik meg."""
    from kapocs.letoltes import DownloadManager
    from kapocs.fajltarhely import open_hoster_window
    mgr = DownloadManager(store=os.path.join(tmp, "dl.json"), autostart=False)
    open_hoster_window(mgr, server + "/felugro", folder=tmp)
    assert _wait(app, lambda: mgr.items, 30)
    assert _wait(app, lambda: mgr.items[0].state == "done", 30)
    mgr.shutdown()


def test_nem_nyitott_ablakbol_jovo_letoltes_elmarad(app, tmp):
    from kapocs.fajltarhely import session

    class FakeReq:
        cancelled = False

        def page(self):
            return None

        def url(self):
            from PyQt6.QtCore import QUrl
            return QUrl("https://example.com/x.exe")

        def cancel(self):
            self.cancelled = True
    r = FakeReq()
    session()._download_requested(r)
    assert r.cancelled


def _part_entry(tmp, url, web):
    path = os.path.join(tmp, "film.bin")
    with open(path + ".part", "wb") as f:
        f.write(DATA[:100000])
    d = dict(url=url, name="film.bin", folder=tmp, path=path, total=len(DATA), done=100000,
             state="queued", source="fájltárhely" if web else "kézi")
    if web:
        d.update(web=True, page="https://rapidgator.net/file/x")
    return d, path


@pytest.mark.parametrize("web", [True, False])
def test_folytatasnal_html_valasz_nem_irja_felul_a_part_fajlt(app, tmp, server, web):
    """Ha folytatáskor a szerver 200 + HTML-t küld (lejárt link), az hiba; a félkész adat megmarad."""
    from kapocs.letoltes import DownloadManager
    store = os.path.join(tmp, "dl.json")
    entry, path = _part_entry(tmp, server + "/html/film.bin", web)
    with open(store, "w", encoding="utf-8") as f:
        json.dump([entry], f)
    mgr = DownloadManager(store=store)
    item = mgr.items[0]
    assert _wait(app, lambda: item.state == "error")
    assert "weboldalt" in item.error
    if web:
        assert "lejárt" in item.error
    with open(path + ".part", "rb") as f:
        assert f.read() == DATA[:100000]
    assert not os.path.exists(path)
    mgr.shutdown()


def test_navigacio_a_tarhelyen_marad():
    from PyQt6.QtCore import QUrl
    from PyQt6.QtWebEngineCore import QWebEnginePage
    from kapocs.fajltarhely import allowed_navigation
    T = QWebEnginePage.NavigationType
    start = "https://rg.to/file/abc"
    ok = lambda u, t=T.NavigationTypeOther, main=True: allowed_navigation(QUrl(u), t, main, start)  # noqa: E731
    assert ok("https://rapidgator.net/file/abc")                       # rg.to → rapidgator.net
    assert ok("https://pr12.rg.to/download/x")
    assert not ok("https://rotating-ad-xyz.click/landing")             # reklám-átirányítás JS-ből
    assert not ok("https://rotating-ad-xyz.click/", T.NavigationTypeLinkClicked)
    assert ok("https://cdn-xyz.example/files/film.rar", T.NavigationTypeLinkClicked)   # fájlra mutat
    assert not ok("https://cdn-xyz.example/go.php", T.NavigationTypeLinkClicked)
    assert ok("https://cdn-xyz.example/x", T.NavigationTypeRedirect)  # a szerver irányít át
    assert ok("https://challenges.cloudflare.com/turnstile/x", main=False)   # captcha keretben
    assert not ok("https://a.popads.net/x", main=False)
    assert not ok("https://a.popads.net/x", T.NavigationTypeRedirect)


def test_dupla_kattintas_csak_egy_letoltes(app, tmp, server):
    from kapocs.letoltes import DownloadManager
    from kapocs.fajltarhely import HosterWindow

    class FakeReq:
        cancelled = False

        def cancel(self):
            self.cancelled = True
    mgr = DownloadManager(store=os.path.join(tmp, "dl.json"), autostart=False)
    w = HosterWindow(mgr, server + "/semmi", tmp)
    w.taken = object()                       # az első kattintás letöltése már átvéve
    r = FakeReq()
    w.take_download(r)
    assert r.cancelled and not mgr.items
    w.close()
    mgr.shutdown()


def test_fajltarhelynel_a_nem_206_folytatas_hiba_a_part_megmarad(app, tmp, server):
    """Fájltárhelyes letöltésnél a 200-as (nem folytatott) válasz nem kezdi elölről: hiba, a .part marad."""
    from kapocs.letoltes import DownloadManager
    store = os.path.join(tmp, "dl.json")
    entry, path = _part_entry(tmp, server + "/nofolytatas/film.bin", True)
    with open(store, "w", encoding="utf-8") as f:
        json.dump([entry], f)
    mgr = DownloadManager(store=store)
    item = mgr.items[0]
    assert _wait(app, lambda: item.state == "error")
    assert "nem engedte a folytatást" in item.error and "lejárt" in item.error
    with open(path + ".part", "rb") as f:
        assert f.read() == DATA[:100000]
    mgr.shutdown()


def test_rendes_letoltesnel_a_nem_206_folytatas_elolrol_kezd(app, tmp, server):
    from kapocs.letoltes import DownloadManager
    store = os.path.join(tmp, "dl.json")
    entry, path = _part_entry(tmp, server + "/nofolytatas/film.bin", False)
    with open(store, "w", encoding="utf-8") as f:
        json.dump([entry], f)
    mgr = DownloadManager(store=store)
    item = mgr.items[0]
    assert _wait(app, lambda: item.state == "done")
    with open(path, "rb") as f:
        assert f.read() == DATA
    mgr.shutdown()


def test_ures_felugro_ablak_kivarja_a_cimet(app, tmp, server):
    from kapocs.letoltes import DownloadManager
    from kapocs.fajltarhely import open_hoster_window
    mgr = DownloadManager(store=os.path.join(tmp, "dl.json"), autostart=False)
    open_hoster_window(mgr, server + "/ureslap", folder=tmp)
    assert _wait(app, lambda: mgr.items, 30)
    assert _wait(app, lambda: mgr.items[0].state == "done", 30)
    mgr.shutdown()


@pytest.mark.parametrize("hardlink", [True, False])
def test_kilepeskor_a_bongeszomotor_letoltese_megmarad(app, tmp, server, monkeypatch, hardlink):
    if not hardlink:                                   # FAT / exFAT / SMB: nincs hard link
        from kapocs import fajltarhely
        monkeypatch.setattr(fajltarhely.os, "link", lambda a, b: (_ for _ in ()).throw(OSError(1, "nem")))
    """Kilépés futó böngészőmotoros letöltés közben: a .part megmarad, a lista „sorban áll”-ként menti,
    és a következő indításkor a rendes letöltő folytatja."""
    from kapocs.letoltes import DownloadManager
    from kapocs.fajltarhely import open_hoster_window
    store = os.path.join(tmp, "dl.json")
    mgr = DownloadManager(store=store, autostart=False)
    open_hoster_window(mgr, server + "/lassuoldal", folder=tmp)
    assert _wait(app, lambda: mgr.items and mgr.items[0].done > 40000, 30)
    item = mgr.items[0]
    assert item.req is not None
    mgr.shutdown()
    part = os.path.join(tmp, "film.bin.part")
    _wait(app, lambda: False, 1)                 # a Chromium a megszakítás után törölne
    assert os.path.exists(part) and os.path.getsize(part) > 0
    assert item.req is None and item.state == "queued"
    assert not os.path.exists(part + ".megtart")
    with open(part, "rb") as f:
        assert DATA.startswith(f.read())
    with open(store, encoding="utf-8") as f:
        saved = json.load(f)[0]
    assert saved["web"] and saved["state"] == "queued"
    # újraindítás: a rendes letöltő folytatja (Range) – a lassú szerver nem tud folytatni,
    # ezért az /fajl/ címre tesszük át, ami tud
    saved["url"] = server + "/fajl/film.bin"
    with open(store, "w", encoding="utf-8") as f:
        json.dump([saved], f)
    _Handler.seen.clear()
    mgr2 = DownloadManager(store=store)
    it2 = mgr2.items[0]
    assert _wait(app, lambda: it2.state == "done", 20), (it2.state, it2.error)
    with open(os.path.join(tmp, "film.bin"), "rb") as f:
        assert f.read() == DATA
    rngs = [x["range"] for x in _Handler.seen if x["path"].startswith("/fajl")]
    assert rngs and rngs[-1] and rngs[-1].startswith("bytes=")
    mgr2.shutdown()


def test_fastfile_and_webcard_download_go_to_kapocs(app, tmp, server, monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace
    from kapocs import main
    from kapocs.fajltarhely import WebDownload, is_hoster_url
    from kapocs.kezdolap_web import WebCard, new_webcard
    from kapocs.letoltes import DownloadManager

    assert is_hoster_url("https://fastfile.cc/file/example")
    assert is_hoster_url("https://cdn.fastfile.cc/example")
    assert not is_hoster_url("https://fastfile.cc.example.org/example")
    monkeypatch.setattr(main, "save_dir", lambda: tmp)
    manager = DownloadManager(store=os.path.join(tmp, "dl.json"), autostart=False)
    controller = SimpleNamespace(downloads=manager)
    card = WebCard(new_webcard(server + "/oldal"))
    other = WebCard(new_webcard(server + "/semmi"))
    other_requests, asked = [], []
    monkeypatch.setattr(WebCard, "_may_download", lambda self, request: not asked.append(self))   # Igen
    other.download_requested.connect(other_requests.append)
    card.download_requested.connect(lambda request: main.Controller.on_download(controller, request))
    try:
        card.show()
        assert _wait(app, lambda: len(manager.items) == 1 and manager.items[0].state == "done", 20)
        item = manager.items[0]
        assert isinstance(item, WebDownload)
        assert Path(item.path).read_bytes() == DATA
        assert any(row["path"] == "/fajl/film.bin" and "sess=abc123" in (row["cookie"] or "")
                   for row in _Handler.seen)
        assert not other_requests
        assert asked == [card]                               # egyszer kérdez, és csak az a kártya, amelyik letölt
    finally:
        from PyQt6 import sip
        card.shutdown()
        other.shutdown()
        card.close()
        other.close()
        sip.delete(card)
        sip.delete(other)
        manager.shutdown()


def test_bongeszomotor_felkesz_fajljat_atnevezik_a_meghajton(app, tmp, server, monkeypatch):
    from kapocs.letoltes import DownloadManager
    from kapocs.fajltarhely import open_hoster_window
    data = DATA[:200_000]
    monkeypatch.setitem(globals(), "DATA", data)
    mgr = DownloadManager(store=os.path.join(tmp, "dl.json"))
    open_hoster_window(mgr, server + "/lassuoldal", folder=tmp)
    assert _wait(app, lambda: mgr.items and mgr.items[0].done > 40000, 30)
    item = mgr.items[0]
    assert item.req is not None
    os.rename(item._temp_file(), os.path.join(tmp, "masnev.bin"))
    asked = len(_Handler.seen)
    assert _wait(app, lambda: item.finished, 30) and item.state == "done", item.error
    assert item.path == os.path.join(tmp, "masnev.bin") and open(item.path, "rb").read() == data
    assert len(_Handler.seen) == asked                                   # nem töltötte le még egyszer
    assert sorted(n for n in os.listdir(tmp) if n != "dl.json") == ["masnev.bin"]
    mgr.shutdown()


def test_oldal_altal_keszitett_fajl_jelzese_takaritaskor_sem_vesz_el(app, tmp, monkeypatch):
    """A böngésző letöltésére csak a kezelője hivatkozott, ezért a szemétgyűjtő a „kész” jelzéssel együtt elvitte."""
    import gc
    from types import SimpleNamespace
    from PyQt6.QtCore import QUrl
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
    from kapocs import main
    monkeypatch.setattr(main, "save_dir", lambda: tmp)
    scanned, told = [], []
    ctrl = SimpleNamespace(scanner=SimpleNamespace(submit=scanned.append), app_icon=None, page_downloads=set(),
                           _notify=lambda *args: told.append(args[0]))
    profile = QWebEngineProfile()
    page = QWebEnginePage(profile)
    # a lambda nem ad vissza és nem őriz meg semmit: a kérésre innentől csak a program hivatkozik
    profile.downloadRequested.connect(lambda request: main.Controller.on_download(ctrl, request))
    page.setHtml("<a id=a download='jegyzet.txt'>x</a><script>a.href=URL.createObjectURL(new Blob(['tej']))</script>")
    end = time.monotonic() + 20
    page.loadFinished.connect(lambda _ok: page.runJavaScript("document.getElementById('a').click()"))
    while not told and time.monotonic() < end:
        app.processEvents()
        gc.collect()
        time.sleep(.005)
    page.deleteLater()
    app.processEvents()
    assert told == ["Letöltés kész"] and scanned == [os.path.join(tmp, "jegyzet.txt")] and not ctrl.page_downloads
