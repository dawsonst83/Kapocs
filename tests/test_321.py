"""A 3.2.1 javítása: a letöltések kártyája csatlakozott telefon mellett is látszik."""
import copy


def _telefon(home, app, monkeypatch, devices):
    monkeypatch.setattr(home.ctrl.kdc, "devices", lambda *a, **k: devices)
    home.kdc_tick = 0
    home.refresh_phone()
    app.processEvents()


def test_letoltesek_kartya_csatlakozott_telefon_mellett_is_latszik(ctrl_home, monkeypatch):
    home, app = ctrl_home
    layout = copy.deepcopy(home.dash.layout_data)
    phone = {"id": "t1", "name": "Teszt telefon", "type": "smartphone", "charge": 80, "charging": False}
    _telefon(home, app, monkeypatch, [])
    assert home.c_hist.isVisible() and not home.c_phone.isVisible()
    try:
        _telefon(home, app, monkeypatch, [phone])
        assert home.c_hist.isVisible() and home.c_phone.isVisible()
        assert not home.c_hist.geometry().intersects(home.c_phone.geometry())
        home.dash.reset()                       # alaphelyzet után is
        app.processEvents()
        assert home.c_hist.isVisible() and home.c_phone.isVisible()
    finally:
        home.dash.layout_data = layout          # a többi próba az eredeti elrendezést kapja
        home.dash._store()
        _telefon(home, app, monkeypatch, [])
    assert home.c_hist.isVisible() and not home.c_phone.isVisible()


def test_csevego_ertesitesi_engedelye_megvan(shared_ctrl, app):
    """Helyi lapokkal, internet nélkül: más címre lépés és visszatérés (bejelentkezés) után is."""
    import http.server
    import threading
    import time
    from types import SimpleNamespace
    from PyQt6.QtCore import QUrl
    from PyQt6.QtWebEngineCore import QWebEnginePermission as P, QWebEngineProfile
    from kapocs.main import Controller
    from kapocs.messenger import Page

    if not hasattr(QWebEngineProfile, "queryPermission"):
        return

    class Lap(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<title>lap</title>")

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Lap)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    own, login = (f"http://{host}:{server.server_port}/" for host in ("localhost", "127.0.0.1"))
    allowed = {"on": True}
    ctrl = SimpleNamespace(pages=set(), opt=lambda key, default: allowed["on"])
    ctrl.allow_notifications = lambda svc: Controller.allow_notifications(ctrl, svc)
    svc = SimpleNamespace(url=own, is_landing=lambda u: False, is_external=lambda u: False)
    svc.profile = QWebEngineProfile("proba-ertesites")
    svc.profile.setPersistentPermissionsPolicy(QWebEngineProfile.PersistentPermissionsPolicy.AskEveryTime)
    page = Page(svc, ctrl)

    def wait(got):
        end = time.time() + 20
        while not got and time.time() < end:
            app.processEvents()
            time.sleep(0.01)
        assert got
        return got[0]

    def visit(url):
        loaded, value = [], []
        page.loadFinished.connect(loaded.append)
        page.load(QUrl(url))
        assert wait(loaded)
        page.loadFinished.disconnect(loaded.append)
        page.runJavaScript("Notification.permission", value.append)
        return wait(value)

    try:
        assert visit(own) == "granted"
        assert visit(login) != "granted"                     # idegen cím nem kap engedélyt
        assert visit(own) == "granted" and visit(own + "masik") == "granted"
        camera = svc.profile.queryPermission(QUrl(own), P.PermissionType.MediaVideoCapture)
        assert camera.state() != P.State.Granted             # a kamera továbbra is kérdez
        allowed["on"] = False                                # a Beállításokban kikapcsolva nem adja ki újra
        visit(login)
        assert visit(own) != "granted"
    finally:
        server.shutdown()
        server.server_close()
        page.deleteLater()
        app.processEvents()


def test_olvasatlan_novekedeserol_egyszer_szol(shared_ctrl, monkeypatch):
    c = shared_ctrl
    svc = next(s for s in c.services if s.key == "messenger")
    sent = []
    monkeypatch.setattr(c, "_notify", lambda title, body, *a, **k: sent.append((title, body)))
    monkeypatch.setattr(svc, "announced", 0)
    monkeypatch.setattr(svc, "last_web_note", -100.0)
    try:
        c.on_title(svc, "(1) Messenger")
        c._announce_unread(svc)
        assert sent == [("Messenger", "1 olvasatlan beszélgetés")]
        c.on_title(svc, "Anna üzenetet küldött")             # villogó cím: nem szól újra
        c.on_title(svc, "(1) Messenger")
        c._announce_unread(svc)
        assert len(sent) == 1
        import time
        svc.last_web_note = time.monotonic()                 # az oldal már szólt: nincs dupla értesítés
        c.on_title(svc, "(2) Messenger")
        c._announce_unread(svc)
        assert len(sent) == 1
        c.on_title(svc, "Messenger")                         # elolvasva: a következő újra jelez
        c._lower_announced(svc, 0)
        svc.last_web_note = -100.0
        c.on_title(svc, "(1) Messenger")
        c._announce_unread(svc)
        assert len(sent) == 2
    finally:
        c.on_title(svc, "Messenger")


def test_gmail_csak_az_uj_levelrol_szol(shared_ctrl, monkeypatch):
    from types import SimpleNamespace
    from PyQt6.QtCore import QUrl
    c = shared_ctrl
    svc = next(s for s in c.services if s.key == "gmail")
    sent, where = [], ["inbox"]
    monkeypatch.setattr(c, "_notify", lambda title, body, *a, **k: sent.append(body))
    monkeypatch.setattr(svc, "announced", None)
    monkeypatch.setattr(svc, "last_web_note", -100.0)
    monkeypatch.setattr(svc, "view", SimpleNamespace(url=lambda: QUrl("https://mail.google.com/mail/u/0/#" + where[0])))

    def title(text):
        c.on_title(svc, text)
        if svc.announced is not None:
            c._announce_unread(svc)
    try:
        title("Gmail")                                       # még tölt
        title("Beérkező levelek (40) - en@example.com - Gmail")
        assert sent == []                                    # a régi olvasatlanokról nem
        title("Beérkező levelek (41) - en@example.com - Gmail")
        assert sent == ["41 olvasatlan levél"]
        where[0] = "spam"
        title("Spam (90) - en@example.com - Gmail")          # más mappa száma nem új levél
        assert len(sent) == 1
    finally:
        c.on_title(svc, "Gmail")


def test_esemeny_ertesitese_eloterben_is_megjon(shared_ctrl, monkeypatch):
    c = shared_ctrl
    sent = []
    monkeypatch.setattr(c, "_notify", lambda title, *a, **k: sent.append(title))
    monkeypatch.setattr(c.window, "isActiveWindow", lambda: True)
    c.notify("Fájl megérkezett", "kep.png")
    assert sent == ["Fájl megérkezett"]


def test_letoltesi_gyuru_negy_resze(app):
    from types import SimpleNamespace as N
    from kapocs.letoltes_statisztika import DownloadStatistics
    stats = DownloadStatistics(lambda _s: None)
    item = lambda kind, state, done=1: N(kind=kind, done=done, total=done, state=state)
    stats.refresh([], None)
    assert stats.ring.counts == (0, 0, 0, 0)
    # a darabszám számít, a méret nem; a videó is HTTP-letöltés
    stats.refresh([item("", "running"), item("video", "done"), item("", "done"),
                   item("torrent", "running", 10**12), item("torrent", "seeding", 10**12),
                   item("torrent", "seed_wait"), item("torrent", "seeding")], None)
    assert stats.ring.counts == (1, 2, 1, 3)
    assert "2 fut éppen" in stats.heading.text()
    for part in ("HTTP folyamatban <b>1 db", "HTTP kész <b>2 db", "Torrent folyamatban <b>1 db", "Torrent seed <b>3 db"):
        assert part in stats.legend.text()
    stats.grab()                                 # a kirajzolás sem hibázik
    # ami egyik részbe sem illik, az kimarad
    stats.refresh([item(k, s) for k in ("", "torrent") for s in ("queued", "paused", "error", "cancelled")]
                  + [item("torrent", "done")], None)
    assert stats.ring.counts == (0, 0, 0, 0) and "0 fut éppen" in stats.heading.text()


def test_letoltesi_statisztika_feltoltve(app):
    from types import SimpleNamespace as N
    from kapocs.letoltes_statisztika import DownloadStatistics
    stats = DownloadStatistics(lambda _s: None)
    gib = 1024**3
    http = N(kind="", done=gib, total=gib, state="done")               # a http-letöltés nem tölt fel
    seed = N(kind="torrent", done=2 * gib, total=2 * gib, state="seeding", uploaded=3 * gib)
    run = N(kind="torrent", done=gib, total=4 * gib, state="running", uploaded=gib // 2)
    stats.refresh([http, seed, run], None)
    texts = [[field.text() for field in row] for row in stats.values]
    assert texts == [["1 db", "0,50 GB", "1,00 GB", "3,00 GB"],
                     ["2 db", "3,00 GB", "3,00 GB", "0,00 GB"],
                     ["3 db", "3,50 GB", "4,00 GB", "3,00 GB"]]


def test_letoltesek_oldal_felkepernyore_huzhato(app, tmp_path):
    """Széles elrendezésből is a keskeny a legkisebb méret (50/50-es ablakosztás)."""
    from PyQt6.QtWidgets import QBoxLayout, QStackedWidget
    from kapocs.letoltes import DownloadManager, DownloadsPage
    page = DownloadsPage(None, DownloadManager(store=str(tmp_path / "d.json"), autostart=False))
    window = QStackedWidget()                  # a programban is egy ilyenben van az oldal
    window.addWidget(page)
    try:
        window.show()
        window.resize(1800, 800)
        app.processEvents()
        assert page.overview.direction() == QBoxLayout.Direction.LeftToRight
        wide_min = page.minimumSizeHint().width()
        assert wide_min < page._needed_width(side_by_side=True)
        window.resize(wide_min, 800)
        app.processEvents()
        assert page.width() == wide_min
        assert page.overview.direction() == QBoxLayout.Direction.TopToBottom
        assert page.minimumSizeHint().width() == wide_min
    finally:
        page.speed_timer.stop()
        window.close()
        window.deleteLater()


def _atvitel(done=40, move=False):
    return dict(verb="Áthelyezés" if move else "Másolás", move=move, n=2, count=4, dest="/mnt/Mentés",
                src="/mnt/Filmek/balaton.mkv", dst="/mnt/Mentés/balaton.mkv", done=done * 2**20,
                total=100 * 2**20, speed=70 * 2**20, avg=72 * 2**20, eta=9)


def test_masolas_fule_es_hatterbe_tetele(ctrl_home, monkeypatch):
    home, app = ctrl_home
    w = home.ctrl.window
    panel, tab = w.files_page.transfer, w.transfer_tab
    told, cancelled = [], []
    monkeypatch.setattr(home.ctrl, "_notify", lambda title, body, *a, **k: told.append(body))
    panel.cancel_requested.connect(lambda: cancelled.append(1))
    assert tab.isHidden()
    panel.update_stats(_atvitel())
    assert tab.isHidden() and not panel.isVisible()          # fél másodpercnél rövidebbnél semmi sem villan
    panel._appear()                                          # hosszabbnál a füle látszik, az ablak nem ugrik fel
    assert not panel.isVisible() and tab.isVisible() and not tab.isChecked() and tab.text() == "Másolás 40%"
    assert not panel.strip.isHidden() and "40%" in panel.strip_text.text() and "9 mp van hátra" in panel.strip_text.text()
    panel.finish("✅ Másolás kész (4 elem).")                 # értesítés sem kell róla: a homok mutatja
    assert tab.isHidden() and not panel.isVisible() and not told
    panel.update_stats(_atvitel())
    panel._appear()
    tab.click()
    assert panel.isVisible() and tab.isChecked()
    panel.close()                                            # az X nem szakítja meg
    assert panel.active and not cancelled and tab.isVisible() and not tab.isChecked()
    panel.update_stats(_atvitel(60))
    assert not panel.isVisible() and tab.text() == "Másolás 60%"
    tab.click()
    assert panel.isVisible() and tab.isChecked()
    panel.back_btn.click()
    panel.finish("✅ Másolás kész (4 elem).")
    assert tab.isHidden() and told == ["✅ Másolás kész (4 elem)."]
    panel.update_stats(_atvitel())
    panel._appear()
    panel.finish("⚠ Másolás: 1 elem nem sikerült.")           # a hiba csukott ablaknál sem vész el
    assert not panel.isVisible() and told[1:] == ["⚠ Másolás: 1 elem nem sikerült."]


def test_masolas_hiba_nyitva_marad_es_zarolva_nem_latszik(ctrl_home, monkeypatch):
    home, app = ctrl_home
    panel = home.ctrl.window.files_page.transfer
    panel.update_stats(_atvitel(move=True))
    panel._appear()
    panel.to_front()
    panel.finish("⚠ Áthelyezés: 1 elem nem sikerült.")
    assert panel.isVisible() and not panel._hider.isActive() and panel.cancel_btn.text() == "Bezárás"
    panel.cancel_btn.click()
    assert not panel.isVisible() and home.ctrl.window.transfer_tab.isHidden()
    monkeypatch.setattr(home.ctrl, "locked", True)           # a fájlnevek zárolva nem látszhatnak
    panel.update_stats(_atvitel())
    panel._appear()
    assert panel.active and not panel.isVisible()
    panel.to_front()
    assert not panel.isVisible()
    monkeypatch.setattr(home.ctrl, "locked", False)
    monkeypatch.setattr(home.ctrl, "_notify", lambda *a, **k: None)
    panel.finish("⛔ Másolás megszakítva – a félkész fájl törölve, az eredeti megmaradt.")
    assert not panel.isVisible()


def test_webkartya_fulek_fix_szelessege(app, tmp_path):
    from PyQt6 import sip
    from PyQt6.QtCore import QSettings
    from kapocs import weblapok
    from kapocs.kezdolap_web import WebCard, new_webcard
    settings = QSettings(str(tmp_path / "kartya.ini"), QSettings.Format.IniFormat)
    card = WebCard(new_webcard("http://localhost:9"), settings=settings)
    try:
        card.resize(1000, 600)
        card.show()
        for _ in range(2):
            card._new_tab()
        bar = card.tabs.tabBar()
        card.tabs.setTabText(0, "A")
        card.tabs.setTabText(1, "Egy nagyon hosszú oldalcím, amely sosem férne ki a fülre " * 2)

        def widths():
            app.processEvents()
            return {bar.tabRect(i).width() for i in range(bar.count())}
        assert widths() == {160}
        weblapok.set_tab_width(settings, 200)                # a nyitott kártyán azonnal látszik
        assert widths() == {200}
        for _ in range(6):                                   # ha nem fér ki: görget, nem zsugorít
            card._new_tab()
        assert widths() == {200}
        weblapok.set_tab_width(settings, 0)
        assert len(widths()) > 1
        assert weblapok.tab_width(settings) == 0
        weblapok.set_tab_width(settings, 5)
        assert weblapok.tab_width(settings) == 80
    finally:
        card.shutdown()
        sip.delete(card)


def test_webkartya_megjegyzi_a_nyitott_lapokat(app, tmp_path):
    from PyQt6 import sip
    from PyQt6.QtCore import QSettings, QUrl
    from kapocs.beallitasok import _skip
    from kapocs.kezdolap_web import KEEP_TABS_KEY, TABS_KEY, WebCard, load_tabs, new_webcard
    settings = QSettings(str(tmp_path / "kartya.ini"), QSettings.Format.IniFormat)
    data = new_webcard("http://localhost:9")

    def make():
        card = WebCard(data, settings=settings)
        card.resize(900, 500)
        return card

    def drop(card):
        card.shutdown()
        sip.delete(card)

    def urls(card):
        return [card._tab_url(card.tabs.widget(i)) for i in range(card.tabs.count())]
    card = make()
    card.show()
    app.processEvents()
    for name in ("egy", "ketto"):
        view = card._new_tab()
        view.setProperty("pending_url", f"http://localhost:9/{name}")
        card._update_tab_title(view, f"{name} & társa")
    card._new_tab()                                           # üres lap: nem kell megjegyezni
    card.tabs.tabBar().moveTab(card.tabs.indexOf(card.start_view), 1)
    card.tabs.widget(0).setProperty("pending_url", "http://localhost:9/egy")
    card.tabs.widget(2).setProperty("pending_url", "http://localhost:9/ketto")
    card.tabs.blockSignals(True)
    card.tabs.setCurrentIndex(2)
    card.tabs.blockSignals(False)
    drop(card)
    entries, current = load_tabs(settings, data["id"])
    assert [(e["url"], e["start"]) for e in entries] == [
        ("http://localhost:9/egy", False), ("", True), ("http://localhost:9/ketto", False)] and current == 2

    card = make()                                             # „újraindítás”
    assert card.tabs.count() == 3 and card.tabs.indexOf(card.start_view) == 1 and card.tabs.currentIndex() == 2
    assert card.tabs.tabText(0) == "egy && társa"
    assert card.tabs.widget(0).url().isEmpty()
    card.show()
    app.processEvents()
    assert card.tabs.widget(2).property("pending_url") is None     # csak az aktív töltődik
    assert card.tabs.widget(0).property("pending_url") == "http://localhost:9/egy"
    card._close_tab(1)                                        # az első lap bezárva: a helyére lépő címe is megmarad
    assert card.start_view is card.tabs.widget(0) and card.start_replaced
    drop(card)
    card = make()
    assert card.start_url == "http://localhost:9/egy"
    drop(card)

    assert _skip(TABS_KEY + data["id"])                       # a beállítások mentésébe nem kerülnek címek
    card = make()
    card._keep_tabs(False)
    assert not any(k.startswith(TABS_KEY) for k in settings.allKeys())
    drop(card)
    assert settings.value(KEEP_TABS_KEY, type=bool) is False
    assert not any(k.startswith(TABS_KEY) for k in settings.allKeys())
    settings.setValue(KEEP_TABS_KEY, True)
    for broken in ("[]", "{", '{"tabs": [1]}', '{"tabs": [{"url": "x y"}]}'):
        settings.setValue(TABS_KEY + data["id"], broken)
        assert load_tabs(settings, data["id"]) == ([], 0)


def test_ne_zavarjanak_es_ertesitesi_lista(app, tmp_path):
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QListWidget
    from kapocs.ertesitesek import NoticeButton, NoticeCenter
    center = NoticeCenter(QSettings(str(tmp_path / "e.ini"), QSettings.Format.IniFormat))
    button = NoticeButton(center, "#333333")
    ran = []
    assert center.add("Letöltés kész", "film.mkv", None, lambda: ran.append(1)) is True
    center.set_dnd(True)
    assert center.add("Messenger", "Szia!") is False and button.isChecked()
    assert center.unseen == 2 and [i["title"] for i in center.items] == ["Messenger", "Letöltés kész"]
    center.set_dnd(False)
    turbo = dict(sched="bpfland", mode="", args=["-m", "performance"])
    center.turbo_status = lambda: turbo
    assert not center.quiet                                   # alapból független a Túrbótól
    center.set_with_turbo(True)
    assert center.quiet and center.add("x", "") is False
    center.turbo_status = lambda: None
    assert not center.quiet
    menu = button.build_menu()
    view = menu.findChild(QListWidget)
    assert view.count() == 3
    view.itemClicked.emit(view.item(2))
    app.processEvents()
    assert ran == [1]
    center.clear()
    assert center.unseen == 0 and not center.items
    for i in range(150):
        center.add(str(i), "")
    assert len(center.items) == 100


def test_masolasi_sor_az_ablakban_es_az_ftp_oldalon(ctrl_home):
    home, app = ctrl_home
    w = home.ctrl.window
    panel, tab = w.ftp_page.transfer_panel, w.ftp_transfer_tab
    panel.update_stats(_atvitel())
    panel._appear()
    panel.to_front()
    panel.set_queue(2)
    assert panel.queue_row.isVisible() and "2 művelet" in panel.queue_text.text() and "2 művelet" in tab.toolTip()
    assert tab.isVisible() and w.transfer_tab.isHidden()
    panel.to_background()
    panel.finish("✅ Másolás kész (1 elem).")
    panel.set_queue(1)
    panel.update_stats(_atvitel(10))                          # a sor következője is a háttérben marad
    assert not panel.isVisible() and tab.isVisible()
    panel.to_front()
    panel.set_queue(0)
    assert panel.isVisible() and panel.queue_row.isHidden()
    panel.finish("⛔ Másolás megszakítva – a félkész fájl törölve, az eredeti megmaradt.")
    panel._hide_now()
    assert tab.isHidden()


def test_ertesites_utja_a_rendszerig(shared_ctrl, app, monkeypatch):
    from types import SimpleNamespace
    c, shown = shared_ctrl, []
    monkeypatch.setattr(c, "tray", SimpleNamespace(supportsMessages=lambda: True,
                                                   showMessage=lambda title, *a: shown.append(title)))
    opened = []
    monkeypatch.setattr(c, "show_window", lambda page=None: opened.append(page))
    c.notices.clear()
    try:
        c.real_notify("Első", "a", c.app_icon, 1000, page=3)
        c.notices.set_dnd(True)
        c.real_notify("Második", "b", c.app_icon, 1000)
        c.real_notify("Próba", "c", c.app_icon, 1000, force=True)
        assert shown == ["Első", "Próba"]
        assert [i["title"] for i in c.notices.items] == ["Próba", "Második", "Első"]
        c.notices.items[-1]["action"]()
        assert opened == [3] and c.notices.items[0]["action"] is None
    finally:
        c.notices.set_dnd(False)
        c.notices.clear()
