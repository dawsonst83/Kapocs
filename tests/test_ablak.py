"""A teljes program felületének indulása (főablak, Kezdőlap, Beállítások minden füllel, zár)."""
import os

import pytest


@pytest.fixture
def ctrl(shared_ctrl):
    return shared_ctrl                 # egy közös főablak a teljes futáshoz (conftest.py)


def test_fooldal_es_oldalak(ctrl, app):
    w = ctrl.window
    for idx in (w.home_index, w.remote_index, w.files_index, w.downloads_index):
        w.select(idx)
        app.processEvents()
    w.select(w.home_index)
    ctrl.window.home_page.tick()
    assert w.current_tab() == "home"


def test_letoltes_a_firefoxtol(ctrl, app, tmp):
    """A gazda üzenete (helyi socketen) a Letöltések listájára kerül."""
    from kapocs.letoltes import parse_download_command
    import json
    dl = parse_download_command(json.dumps({"cmd": "download", "dl": {
        "url": "http://127.0.0.1:9/nincs.bin", "folder": tmp}}).encode())
    n = len(ctrl.downloads.items)
    ctrl.handle_download(dl)
    assert len(ctrl.downloads.items) == n + 1
    item = ctrl.downloads.items[0]
    assert item.folder == tmp
    assert item.id in ctrl.window.downloads_page.cards_by_id
    ctrl.downloads.remove(item)
    app.processEvents()
    assert item.id not in ctrl.window.downloads_page.cards_by_id


@pytest.mark.parametrize("tab", ["general", "home", "messaging", "send", "drives", "about",
                                 "messenger", "remote", "nearby"])          # a régi nevek is működnek
def test_beallitasok_fulek(ctrl, app, tab):
    from kapocs.beallitasok import SettingsDialog
    d = SettingsDialog(ctrl, None, tab)
    d.show()
    app.processEvents()
    assert d.tabs.currentIndex() == SettingsDialog.TABS.index(SettingsDialog.TAB_ALIASES.get(tab, tab))
    d.reject()


def test_csevegok_kivalasztasa():
    from kapocs.common import QSettings, enabled_services, enabled_service_keys
    import tempfile, os
    st = QSettings(os.path.join(tempfile.mkdtemp(), "x.ini"), QSettings.Format.IniFormat)
    assert enabled_service_keys(st) == ["messenger", "gmail"]            # alapból a Messenger és a Gmail
    st.setValue("services/enabled", "whatsapp,nincsilyen,messenger")
    names = [d["name"] for d in enabled_services(st)]
    assert names == ["Messenger", "WhatsApp"]                             # a katalógus sorrendjében
    st.setValue("services/enabled", "")
    assert enabled_services(st) == []


def test_gmail_egyszer_bekapcsol_frissiteskor(app):
    from kapocs.common import QSettings, add_new_services, enabled_service_keys, SERVICE_CATALOG
    from kapocs.messenger import Service
    import tempfile, os
    st = QSettings(os.path.join(tempfile.mkdtemp(), "x.ini"), QSettings.Format.IniFormat)
    st.setValue("services/enabled", "messenger,whatsapp")                # régi beállítás, Gmail nélkül
    add_new_services(st)
    assert enabled_service_keys(st) == ["messenger", "whatsapp", "gmail"]
    st.setValue("services/enabled", "messenger")                          # utána kikapcsolta: úgy marad
    add_new_services(st)
    assert enabled_service_keys(st) == ["messenger"]
    fresh = QSettings(os.path.join(tempfile.mkdtemp(), "y.ini"), QSettings.Format.IniFormat)
    add_new_services(fresh)                                               # új telepítés: az alapérték marad
    assert fresh.value("services/enabled", None) is None
    gm = next(d for d in SERVICE_CATALOG if d["key"] == "gmail")
    svc = Service(**{k: v for k, v in gm.items() if k != "desc"})
    assert not svc.icon.isNull()
    from PyQt6.QtCore import QUrl
    assert svc.allowed(QUrl("https://accounts.google.com/signin")) and svc.allowed(QUrl("https://mail.google.com/"))
    assert svc.is_external(QUrl("https://www.google.com/url?q=https://hvg.hu"))   # levélben lévő link: böngésző
    assert svc.is_external(QUrl("https://hvg.hu/"))


def test_sotet_es_vilagos_mod(ctrl, app):
    for mode in ("dark", "light", "system"):
        ctrl.settings.setValue("look/mode", mode)
        ctrl.apply_look()
        app.processEvents()


def test_zar(ctrl, app):
    from kapocs.zar import hash_password
    ctrl.settings.setValue("lock/hash", hash_password("titok"))
    ctrl.lock()
    assert ctrl.locked and not ctrl.window.stack.isVisible()
    ls = ctrl.window.lock_screen
    ls.pw.setText("rossz"); ls.try_unlock()
    assert ctrl.locked
    ls.pw.setText("titok"); ls.try_unlock()
    assert not ctrl.locked
    ctrl.settings.remove("lock/hash")


def test_parancssori_kuldes_ertelmezese(ctrl):
    from kapocs.main import parse_command
    assert parse_command(b'{"cmd": "send-remote", "paths": ["/a"]}') == ("send-remote", ["/a"])
    assert parse_command(b"show") == ("show", [])


def test_naptar_kartya(ctrl, app):
    from datetime import date, timedelta
    from kapocs.naptar import save_local_reminders
    hp = ctrl.window.home_page
    save_local_reminders(ctrl.settings, [dict(start=date.today() + timedelta(days=1), allday=True,
                                              title="Teszt emlékeztető", id="t1")])
    hp.refresh_calendar()
    texts = [hp.cal_list.item(i).text() for i in range(hp.cal_list.count())]
    assert any("Teszt emlékeztető" in t for t in texts) and "Holnap" in texts
    hp.month.shift(1); hp.month.shift(-1); hp.month.go_today()
    hp.check_reminders()


def test_helyi_socket_csak_a_sajat_felhasznaloe():
    import inspect
    from kapocs import main
    assert "UserAccessOption" in inspect.getsource(main.main)


def test_uj_verzio_a_kezdolapon(ctrl, app, monkeypatch):
    """Új Kapocs-verziónál a „rendszer naprakész” helyén: „új verzió … elérhető”."""
    h = ctrl.window.home_page
    h._updates_done([], "")                      # a rendszer naprakész
    assert not h.app_upd.isVisibleTo(h)
    ctrl.update_peek = True
    notices = []
    monkeypatch.setattr(ctrl, "_notify", lambda *args, **kwargs: notices.append(args))
    ctrl.on_update_result("available", "1.99", "")
    assert not notices and not h.app_upd.isVisibleTo(h)
    ctrl.update_peek = True
    ctrl.on_update_result("available", "99.0.0", "")
    assert len(notices) == 1
    assert h.app_upd.isVisibleTo(h) and h.app_upd.text() == "Frissítés · 99.0.0"
    assert not h.upd.isVisibleTo(h)              # a „naprakész” helyén
    h._updates_done(["firefox 1 -> 2"], "")      # ha rendszerfrissítés is van: mindkettő látszik
    assert h.upd.isVisibleTo(h) and h.app_upd.isVisibleTo(h)
    ctrl.update_peek = True
    ctrl.on_update_result("latest", "1.9.4", "")
    assert not h.app_upd.isVisibleTo(h)


def test_nem_elerheto_nas_kartya(ctrl, app):
    from kapocs.meghajtok import Drive, drive_icon_for
    from kapocs.kezdolap_lemezek import DiskCard
    d = Drive("/mnt/nas", "/mnt/nas", "nas", False, network="192.168.50.8", online=False)
    card = DiskCard(ctrl.window.home_page, d)
    card.refresh({})
    assert card.free.text() == "⚠ Nem elérhető" and "újracsatolás" in card.temp.text()
    assert "192.168.50.8" in card.model.text()
    assert not drive_icon_for(d).isNull()


def test_hatter_temak_valasztasa(ctrl, app):
    """Minden háttér kiválasztható és menthető (régen a téma előnézete összeakadt egy pipával)."""
    from kapocs.beallitasok import SettingsDialog
    from kapocs.elemek import BG_THEMES
    d = SettingsDialog(ctrl, None, "general")
    for i in range(d.bg_combo.count()):
        d.bg_combo.setCurrentIndex(i)
        app.processEvents()
    for name in BG_THEMES:
        d.bg_combo.setCurrentIndex(d.bg_combo.findText(name))
        assert not d.bg_preview.pixmap().isNull()
    d.reject()


def test_telefon_akkuja_a_felso_sorban(ctrl, app, monkeypatch):
    """A KDE Connecttel párosított telefon / tablet is chipet kap a billentyűzet és az egér mellett."""
    h = ctrl.window.home_page
    monkeypatch.setattr(ctrl.kdc, "devices", lambda: [
        dict(id="a", name="Pixel 8", type="smartphone", charge=76, charging=False),
        dict(id="b", name="Galaxy Tab", type="tablet", charge=12, charging=True),
        dict(id="c", name="Óra", type="smartphone", charge=-1, charging=False)])
    h._periph_done([dict(name="MX Keys S", kind="keyboard", pct=45, charging=False, full=False)])
    names = {d["name"]: d for d in h.periph_last}
    assert set(names) == {"MX Keys S", "Pixel 8", "Galaxy Tab"}
    assert names["Pixel 8"]["kind"] == "smartphone" and names["Galaxy Tab"]["kind"] == "tablet"
    assert "Pixel 8" in h.periph_chips
    # töltőre teszi: a felső chip a telefon-kártyával együtt (10 mp-en belül) frissül, nem csak percenként
    monkeypatch.setattr(ctrl.kdc, "devices", lambda: [
        dict(id="a", name="Pixel 8", type="smartphone", charge=77, charging=True)])
    h.kdc_tick = 0
    h.refresh_phone()
    names = {d["name"]: d for d in h.periph_last}
    assert names["Pixel 8"]["charging"] and "MX Keys S" in names and "Galaxy Tab" not in names
    assert "tölt" in h.periph_chips["Pixel 8"].toolTip()


def test_gmail_firefoxkent_mutatkozik_be(app):
    """A Google a beágyazott Chromiumot nem engedi bejelentkezni, a Firefoxot igen."""
    from datetime import date
    from kapocs.common import firefox_user_agent, make_firefox_profile, QWebEngineProfile
    assert firefox_user_agent(date(2025, 6, 24)).endswith("Firefox/140.0")
    assert "rv:153.0" in firefox_user_agent(date(2026, 6, 24))          # négyhetente egy új verzió
    ua = firefox_user_agent()
    assert "Gecko/20100101" in ua and "Chrome" not in ua and "QtWebEngine" not in ua
    prof = QWebEngineProfile("kapocs-teszt-firefox")
    try:
        make_firefox_profile(prof)
        assert prof.httpUserAgent() == ua
        if hasattr(prof, "clientHints"):
            assert not prof.clientHints().isAllClientHintsEnabled()
        assert any(s.name() == "kapocs-firefox" for s in prof.scripts().toList())
    finally:
        from PyQt6 import sip
        sip.delete(prof)


def test_vezerlo_gmail_profilja_firefox(ctrl):
    gm = [s for s in ctrl.services if s.key == "gmail"]
    if gm:
        assert "Firefox/" in gm[0].profile.httpUserAgent()
    for s in ctrl.services:
        if s.key == "messenger":
            assert "Firefox/" not in s.profile.httpUserAgent()        # a többi marad Chromium


def test_gmail_belepes_a_kapocs_ablakaban(ctrl, app, monkeypatch):
    """A Gmail bejelentkezése ne külön ablakban nyíljon, és a reklámoldal helyett a belépés jöjjön."""
    from PyQt6.QtCore import QUrl
    from kapocs.common import QWebEnginePage
    gm = [s for s in ctrl.services if s.key == "gmail"]
    if not gm:
        return
    svc = gm[0]
    assert svc.opens_inline(QUrl("https://accounts.google.com/v3/signin/identifier?x=1"))
    assert svc.opens_inline(QUrl("https://mail.google.com/mail/u/0/"))
    assert not svc.opens_inline(QUrl("https://mail.google.com/mail/u/0/?view=cm&fs=1"))   # írásablak: külön
    assert not svc.opens_inline(QUrl("https://www.google.com/search?q=x"))
    assert svc.is_landing(QUrl("https://workspace.google.com/intl/hu/gmail/"))
    page = svc.view.page()
    loads = []                                         # a valódi betöltés helyett: mit kért (hálózat nélkül is)
    monkeypatch.setattr(page, "setUrl", lambda u: loads.append(u.host()))
    monkeypatch.setattr(svc.view, "setUrl", lambda u: loads.append(u.host()))
    nav = QWebEnginePage.NavigationType.NavigationTypeRedirect
    assert page.acceptNavigationRequest(QUrl("https://workspace.google.com/intl/hu/gmail/"), nav, True) is False
    for _ in range(20):
        app.processEvents()
    assert loads == ["accounts.google.com"]
    before = set(ctrl.popups)
    pop = ctrl.new_popup_page(svc)
    pop.setUrl(QUrl("https://accounts.google.com/v3/signin/identifier?continue=x"))
    for _ in range(20):
        app.processEvents()
    assert set(ctrl.popups) == before                                  # nem lett külön ablak
    assert loads == ["accounts.google.com", "accounts.google.com"]    # a Kapocs Gmail-nézetében nyílt
    m = [s for s in ctrl.services if s.key == "messenger"]
    if m:
        assert not m[0].opens_inline(QUrl("https://www.facebook.com/groupcall/x"))   # a hívásablak marad


def test_beallitasok_gorgetheto_es_elfer(ctrl, app):
    """Minden fül görgethető, és az ablak nem magasabb a képernyőnél (a Mentés gomb látszik)."""
    from PyQt6.QtWidgets import QScrollArea
    from kapocs.beallitasok import SettingsDialog
    d = SettingsDialog(ctrl, None, "general")
    assert all(isinstance(d.tabs.widget(i), QScrollArea) for i in range(d.tabs.count()))
    avail = app.primaryScreen().availableGeometry().height()
    assert d.height() <= avail
    d.reject()


def test_beallitasok_mentes_megse_es_fajlba(ctrl, app, tmp, monkeypatch):
    from kapocs.beallitasok import SettingsDialog
    from PyQt6.QtWidgets import QFileDialog, QMessageBox
    st = ctrl.settings
    old = st.value("home/name", "")
    try:
        d = SettingsDialog(ctrl, None, "general")
        d.home_name.setText("Mégse-teszt")
        d.reject()                                            # Mégse: nem ment
        assert st.value("home/name", "") == old
        d = SettingsDialog(ctrl, None, "general")
        d.home_name.setText("Mentés-teszt")
        d.accept()                                            # Mentés: maga ment
        assert st.value("home/name") == "Mentés-teszt"
        out = os.path.join(tmp, "b.json")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (out, "")))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
        d = SettingsDialog(ctrl, None, "general")
        d.home_name.setText("Fájl-teszt")
        d.show()
        d._export()                                           # mentés + bezárás + fájl
        assert not d.isVisible() and st.value("home/name") == "Fájl-teszt"
        import json as _json
        assert _json.load(open(out, encoding="utf-8"))["values"]["home/name"] == "Fájl-teszt"
    finally:
        st.setValue("home/name", old)


def test_bal_sav_gorgetheto_a_fogaskerek_lent_marad(ctrl, app):
    """Alacsony ablakban a sáv ikonjai görgethetők, a Beállítások gombja mindig látszik alul."""
    w = ctrl.window
    old = w.size()
    try:
        w.resize(1100, 420)
        for _ in range(10):
            app.processEvents()
        side = w.side
        gear = w.gear_btn.geometry()
        assert gear.bottom() <= side.height() and gear.top() > side.height() // 2
        assert w.side_scroll.verticalScrollBar().maximum() > 0       # nem fér ki: görgethető
    finally:
        w.resize(old)
        app.processEvents()


def test_bal_sav_huzas_kozben_nem_csukodik(ctrl, app, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication
    w = ctrl.window
    monkeypatch.setattr(QApplication, "mouseButtons", staticmethod(lambda: Qt.MouseButton.LeftButton))
    w.side_close_timer.stop()
    w._slide_side(False)
    assert w.side_close_timer.isActive()                 # később újra megnézi
    w.side_close_timer.stop()


def test_mappa_gomb_felhos_meghajton(ctrl, app, tmp, monkeypatch):
    """A Google Drive / FTP mappában lévő fájlt is a Kapocs fájlkezelőjében jelöli ki."""
    from kapocs import ablak
    from kapocs.meghajtok import Drive
    cloud = os.path.join(tmp, "GoogleDrive")
    os.makedirs(cloud)
    f = os.path.join(cloud, "a.pdf")
    open(f, "w").close()
    monkeypatch.setattr(ablak, "mounted_drives", lambda: [])
    monkeypatch.setattr(ablak, "cloud_drives", lambda: [Drive(cloud, cloud, "Google Drive", True, cloud=True)])
    monkeypatch.setattr(ablak, "ftp_drives", lambda: (_ for _ in ()).throw(OSError("nincs")))
    assert ctrl.window.show_in_files(f)
    assert ctrl.window.files_page.current() == cloud


def test_fajlkuldes_egyesitett_oldala(ctrl, app, monkeypatch):
    w = ctrl.window
    opt = ctrl.opt
    monkeypatch.setattr(ctrl, "opt", lambda name, default=None:
                        True if name in ("show_remote", "show_nearby") else opt(name, default))
    w.update_sidebar()
    try:
        w.send_btn.click()
        app.processEvents()
        assert w.send_btn.text_label() == "Fájlküldés"
        assert w.stack.currentWidget() is w.send_scroll
        assert w.send_scroll.widget().layout().indexOf(w.nearby_page) < w.send_scroll.widget().layout().indexOf(w.remote_page)
        assert w.send_scroll.verticalScrollBar().value() == 0

        w.select(w.remote_index)
        app.processEvents()
        assert w.stack.currentWidget() is w.send_scroll
        scrollbar = w.send_scroll.verticalScrollBar()
        assert scrollbar.value() == min(w.remote_page.y(), scrollbar.maximum())
        assert w.send_btn.isChecked()
    finally:
        w.select(w.home_index)
        monkeypatch.undo()
        w.update_sidebar()


def test_gyorsmuvelet_ikonja_frissul_a_bal_savban(ctrl, app, tmp_path, monkeypatch):
    from kapocs.beallitasok import SettingsDialog
    from kapocs.kezdolap_gyors import QUICK_ACTIONS_KEY

    window = ctrl.window
    dialog = SettingsDialog(ctrl, None, "home")
    favorites = dialog.quick_actions.favorites
    old_entries = favorites.entries[:]
    folder = {"kind": "folder", "label": "Próbamappa", "target": str(tmp_path)}
    opened = []
    monkeypatch.setattr(window, "open_folder", lambda *args: opened.append(args))
    try:
        favorites.add(folder)
        button = window.quick_actions_col.itemAt(window.quick_actions_col.count() - 1).widget()
        assert button.text_label() == folder["label"]
        button.click()
        assert opened == [(folder["target"], folder["label"])]
        favorites.remove.click()
        assert ctrl.settings.value(QUICK_ACTIONS_KEY, [], type=list) == old_entries
        assert window.quick_actions_col.count() == len(old_entries)
    finally:
        ctrl.settings.setValue(QUICK_ACTIONS_KEY, old_entries)
        window.rebuild_quick_actions()
        dialog.reject()


def _side_drag(app, button, target, below):
    """A gomb húzása valódi egéreseményekkel a target gomb közepén túlra."""
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    start = QPointF(button.mapToGlobal(button.rect().center()))
    end = QPointF(target.mapToGlobal(target.rect().center())) + QPointF(0, 4 if below else -4)

    def send(kind, at, held):
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        app.sendEvent(button, QMouseEvent(kind, QPointF(button.mapFromGlobal(at)), at,
                                          none if kind == QEvent.Type.MouseMove else left,
                                          left if held else none, Qt.KeyboardModifier.NoModifier))
    send(QEvent.Type.MouseButtonPress, start, True)
    for step in range(1, 11):
        send(QEvent.Type.MouseMove, start + (end - start) * (step / 10), True)
    send(QEvent.Type.MouseButtonRelease, end, False)
    app.processEvents()


def test_sorrend_osszefesulese():
    from kapocs.elemek import merge_order
    assert merge_order([], ["a", "b"]) == ["a", "b"]
    assert merge_order(["c", "a"], ["a", "b", "c"]) == ["c", "a", "b"]        # az új elem az elődje mellé
    assert merge_order(["b"], ["a", "b"]) == ["a", "b"]


def test_bal_sav_huzassal_atrendezheto(shared_ctrl, app, monkeypatch):
    from kapocs.kezdolap_gyors import QUICK_ACTIONS_KEY
    w, st = shared_ctrl.window, shared_ctrl.settings
    launched = []
    monkeypatch.setattr(w, "_launch_quick_action", lambda item: launched.append(item["label"]))
    old = st.value(QUICK_ACTIONS_KEY, [], type=list)
    items = [dict(kind="folder", label=n, target="/nincs/" + n) for n in ("Egy", "Kettő", "Három")]
    labels = lambda: [b.order_key["label"] for b in w.quick_order.buttons()]
    try:
        st.setValue(QUICK_ACTIONS_KEY, items)
        w.rebuild_quick_actions()
        w.show()
        app.processEvents()
        first, _second, third = w.quick_order.buttons()
        _side_drag(app, first, third, True)
        assert labels() == ["Kettő", "Három", "Egy"] and not launched         # a húzás nem indít el semmit
        assert [e["label"] for e in st.value(QUICK_ACTIONS_KEY, [], type=list)] == labels()
        w.rebuild_quick_actions()
        app.processEvents()
        assert labels() == ["Kettő", "Három", "Egy"]
        last = w.quick_order.buttons()[-1]
        _side_drag(app, last, w.quick_order.buttons()[0], False)
        assert labels() == ["Egy", "Kettő", "Három"]
        last.click()
        assert launched == ["Egy"]
        # a meghajtók és az oldalak közös csoportban vannak; a sorrend az újraépítés után is marad
        page = w.stack.currentIndex()
        _side_drag(app, w.clean_btn, w.phone_btn, False)
        keys = [b.order_key for b in w.place_order.buttons()]
        assert keys.index("oldal:clean") < keys.index("oldal:phone") and w.stack.currentIndex() == page
        w.rebuild_drives(force=True)
        app.processEvents()
        assert [b.order_key for b in w.place_order.buttons()] == keys
        assert w.clean_btn.y() < w.phone_btn.y()
        _side_drag(app, w.clean_btn, w.quick_order.buttons()[-1], True)       # a csoportjából nem lép ki
        assert w.place_order.buttons()[-1] is w.clean_btn and labels() == ["Egy", "Kettő", "Három"]
    finally:
        st.remove("side/order_places")
        st.setValue(QUICK_ACTIONS_KEY, old)
        w.rebuild_quick_actions()
        w.rebuild_drives(force=True)
