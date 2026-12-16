"""A webkártyák hirdetésszűrője: mit tilt, mit hagy, és kártyánként kapcsolható."""
import time

from PyQt6.QtCore import QSettings, QUrl

HTML = """<body><ins class="adsbygoogle" style="display:block">x</ins><p id="p">szoveg</p>
<img src="https://ad.hirdetes.invalid/%d.gif"></body>"""


def _wait(app, cond, secs=15):
    end = time.monotonic() + secs
    while not cond() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    return cond()


def test_mit_tilt():
    from kapocs.webszuro import blocked
    assert blocked("securepubads.g.doubleclick.net", "hvg.hu") and blocked("HU.AdOcean.pl.", "index.hu")
    assert not blocked("doubleclick.net", "", main_frame=True)        # amit kézzel nyitnak meg, az megnyílik
    assert not blocked("widgets.outbrain.com", "www.outbrain.com")      # a saját webhelyén maradhat
    for fine in ("hvg.hu", "notdoubleclick.net", "googletagmanager.com", "connect.facebook.net", "accounts.google.com",
                 "imasdk.googleapis.com", "net", ""):
        assert not blocked(fine, "hvg.hu"), fine


def test_kartya_szuroje_es_kapcsoloja(app, tmp_path, monkeypatch):
    from kapocs import webszuro
    # nem létező cím, és minden betöltéskor másik kép: se a hálózat, se a böngésző gyorsítótára ne szóljon bele
    monkeypatch.setattr(webszuro, "AD_HOSTS", frozenset({"hirdetes.invalid"}))
    from kapocs.kezdolap_web import WebCard, _clean, new_webcard
    data = new_webcard("https://example.org", "Próba")
    assert data["adblock"] is True and _clean(dict(data, adblock=False))["adblock"] is False
    settings = QSettings(str(tmp_path / "web.ini"), QSettings.Format.IniFormat)
    card, saved = WebCard(data, settings=settings), []
    card.changed.connect(saved.append)
    try:
        page = card.view.page()
        loads, shown, number = [], [], iter(range(100))
        page.loadFinished.connect(loads.append)

        def load():
            loads.clear()
            shown.clear()
            page.setHtml(HTML % next(number), QUrl("https://example.org/"))
            assert _wait(app, lambda: loads)
            page.runJavaScript("getComputedStyle(document.querySelector('ins')).display + '|' + "
                               "getComputedStyle(document.querySelector('#p')).display", shown.append)
            assert _wait(app, lambda: shown)
            return shown[0]
        assert load() == "none|block" and card.ads_blocked >= 1
        count = card.ads_blocked
        card._fill_menu()
        item = next(a for a in card.menu_btn.menu().actions() if a.text().startswith("Hirdetésszűrő"))
        assert item.isChecked() and "kiszűrve" in item.text()
        item.setChecked(False)                                        # a kártya menüjéből
        assert saved[-1]["adblock"] is False
        assert load() == "block|block" and card.ads_blocked == count
        card.set_adblock(True)
        assert load() == "none|block" and card.ads_blocked > count
    finally:
        card.shutdown()
        card.deleteLater()
        app.processEvents()
