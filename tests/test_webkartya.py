"""Kezdőlap – weblap-kártyák: cím ellenőrzése, mentés, több kártya, méret és magasság, törlés."""


def test_cim_ellenorzese():
    from kapocs.kezdolap_web import normalize_url, title_from_url
    assert normalize_url("hvg.hu") == "https://hvg.hu"
    assert normalize_url(" https://www.portfolio.hu/ ") == "https://www.portfolio.hu/"
    assert normalize_url("http://localhost:8080/x") == "http://localhost:8080/x"
    for bad in ("", "   ", "hvg", "ftp://hvg.hu", "javascript:alert(1)", "file:///etc/passwd",
                "hvg .hu", None):
        assert normalize_url(bad) == "", bad
    assert title_from_url("https://www.portfolio.hu/x") == "portfolio.hu"


def test_mentes_es_betoltes(app):
    from kapocs.common import QSettings
    from kapocs.kezdolap_web import load_webcards, save_webcards, new_webcard, WEB_KEY
    st = QSettings("kapocs-teszt-web", "x")
    st.clear()
    a = new_webcard("hvg.hu")
    b = new_webcard("https://portfolio.hu", "Tőzsde")
    assert a["id"] != b["id"] and a["title"] == "hvg.hu" and b["title"] == "Tőzsde"
    save_webcards(st, [a, b])
    got = load_webcards(st)
    assert [g["id"] for g in got] == [a["id"], b["id"]]
    assert got[1]["url"] == "https://portfolio.hu" and got[0]["height"] > 0
    st.setValue(WEB_KEY, '[{"id": "web-x", "url": "nem jó"}, {"id": "rossz", "url": "hvg.hu"}, 5, '
                         '{"id": "web-y", "url": "hvg.hu", "height": "abc", "refresh": 7, "panel_pct": 95}]')
    got = load_webcards(st)                                   # a hibás bejegyzések kimaradnak
    assert [g["id"] for g in got] == ["web-y"] and got[0]["refresh"] == 0 and got[0]["panel_pct"] == 80
    st.setValue(WEB_KEY, "{nem json")
    assert load_webcards(st) == []
    st.clear()
    import pytest
    with pytest.raises(ValueError):
        new_webcard("nem weblap")


def test_tobb_weblap_kartya_a_kezdolapon(ctrl_home):
    from kapocs.kezdolap_web import WebCard, load_webcards, HEIGHTS
    from kapocs.kezdolap_racs import load_layout
    h, app = ctrl_home
    st = h.ctrl.settings
    a = h.add_webcard("http://localhost:9/egy", "Első")
    b = h.add_webcard("http://localhost:9/ketto")
    app.processEvents()
    ida, idb = a.data["id"], b.data["id"]
    assert isinstance(a, WebCard) and ida in h.dash.cards and idb in h.dash.cards
    assert h.dash.visible_ids()[-2:] == [ida, idb]               # a végére kerülnek
    assert [d["id"] for d in load_webcards(st)][-2:] == [ida, idb]
    assert a.loaded                                               # látszik: betöltötte
    # szélesség (a rács Méret gombja) és magasság (a kártya menüje)
    h.dash.resize_card(ida, 12)
    app.processEvents()
    assert h.dash.row_of(ida)[2] == 12
    tall = HEIGHTS[-1][1]
    a._set(height=tall, zoom=75, title="Átnevezve")
    assert a.height() == tall and abs(a.view.zoomFactor() - 0.75) < 0.01
    assert h.dash.cards[ida][1] == "Átnevezve"
    saved = {d["id"]: d for d in load_webcards(st)}
    assert saved[ida]["height"] == tall and saved[ida]["title"] == "Átnevezve"
    assert load_layout(st, {**h.dash_defaults, ida: 6, idb: 6})["span"][ida] == 12   # újraindítás után is
    # szerkesztés módban a weblap-kártyák is kapnak réteget (és osztott nézet arányt)
    h.edit_btn.setChecked(True)
    app.processEvents()
    assert ida in h.dash.overlays
    ov = h.dash.overlays[ida]
    ov._fill_sizes()
    split_act = next(act for act in ov.size_btn.menu().actions() if act.text() == "Osztott nézet aránya")
    p30 = next(act for act in split_act.menu().actions() if act.text().startswith("30%"))
    p30.trigger()
    assert a.data["panel_pct"] == 30
    assert h.dash.web_widths[ida] == round(h.dash.width() * .30)
    assert {d["id"]: d for d in load_webcards(st)}[ida]["panel_pct"] == 30
    h.edit_btn.setChecked(False)
    # törlés
    h.remove_webcard(ida)
    h.remove_webcard(idb)
    app.processEvents()
    assert ida not in h.dash.cards and idb not in h.dash.cards
    assert ida not in h.dash.layout_data["order"]
    assert all(d["id"] not in (ida, idb) for d in load_webcards(st))


def test_webkartya_cimsor_cimet_vagy_keresest_nyit():
    from PyQt6.QtCore import QUrlQuery
    from kapocs.kezdolap_web import address_url

    assert address_url(" hvg.hu ").toString() == "https://hvg.hu"
    assert address_url("http://localhost:8080/a").toString() == "http://localhost:8080/a"
    assert QUrlQuery(address_url("időjárás Sopron")).queryItemValue("q").replace("+", " ") == "időjárás Sopron"
    assert address_url("javascript:alert(1)").scheme() == "https"
    assert address_url(" ").isEmpty()


def test_webkartya_lapok_megnyitasa_es_bezarasa(app):
    from PyQt6.QtWebEngineCore import QWebEnginePage
    from kapocs.kezdolap_web import WebCard, new_webcard

    card = WebCard(new_webcard("http://localhost:9"))
    try:
        first = card.view
        assert card.tabs.count() == 1
        assert not card.back_btn.isEnabled() and not card.forward_btn.isEnabled()

        foreground = first.page().createWindow(QWebEnginePage.WebWindowType.WebBrowserTab)
        assert card.tabs.count() == 2 and card.view.page() is foreground
        background = foreground.createWindow(QWebEnginePage.WebWindowType.WebBrowserBackgroundTab)
        assert card.tabs.count() == 3 and card.view.page() is foreground
        assert card.tabs.widget(2).page() is background

        card._set(zoom=110)
        assert all(card.tabs.widget(i).zoomFactor() == 1.1 for i in range(3))
        card._close_tab(0)
        assert card.tabs.count() == 2 and card.start_view is card.tabs.widget(0)
        card._close_tab(1)
        card._close_tab(0)
        assert card.tabs.count() == 1 and card.view.page() is foreground
    finally:
        from PyQt6 import sip
        card.shutdown()
        sip.delete(card)
