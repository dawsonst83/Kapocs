"""Ismert adathalász webhelyek listái: beolvasás, keresés, frissítés és a webkártya figyelmeztetése."""
import json
import time
import urllib.error

import pytest
from PyQt6.QtCore import QSettings, QUrl

FILLER = "\n".join(f"kitolto{n}.invalid" for n in range(1200))
LIST = FILLER + "\ncsalo.invalid\nalcim.weebly.com\nsites.google.com\n10.20.30.40\n Nagybetus.INVALID. \nrossz sor?x=1\n%20a.hu\n"


@pytest.fixture
def lists(tmp_path, monkeypatch):
    from kapocs import adathalasz
    monkeypatch.setattr(adathalasz, "FOLDER", tmp_path / "listak")
    monkeypatch.setattr(adathalasz, "_lists", None)
    monkeypatch.setattr(adathalasz, "_opened", set())
    monkeypatch.setattr(adathalasz, "event", lambda _label: None)
    return adathalasz


@pytest.fixture
def st(tmp_path):
    return QSettings(str(tmp_path / "a.ini"), QSettings.Format.IniFormat)


def test_mit_tilt(lists, st):
    assert lists.listed(QUrl("https://csalo.invalid/"), st) == ""             # még nincs lista
    assert lists.update(lambda url, etag: (LIST, "")) and lists.status().count("webhely") == 2

    def bad(url):
        return lists.listed(QUrl(url), st)
    for url in ("https://csalo.invalid/x", "http://www.csalo.invalid/", "https://CSALO.invalid./", "https://a.b.csalo.invalid",
                "https://alcim.weebly.com/", "http://10.20.30.40/", "https://nagybetus.invalid"):
        assert bad(url) == "CERT Polska", url
    for url in ("https://nemcsalo.invalid/", "https://masik.weebly.com/", "https://weebly.com", "https://sites.google.com/view/x",
                "http://1.20.30.40/", "https://invalid/", "about:blank", "", "https://pelda.hu/?u=csalo.invalid"):
        assert bad(url) == "", url
    lists.open_anyway(QUrl("https://csalo.invalid/x"))
    assert bad("https://csalo.invalid/y") == "" and bad("https://www.csalo.invalid/")      # csak a jóváhagyott név
    st.setValue(lists.KEY, False)
    assert bad("https://alcim.weebly.com/") == ""


def test_frissites(lists, st, monkeypatch):
    calls = []

    def download(answer):
        def run(url, etag):
            calls.append((url, etag))
            if isinstance(answer, Exception):
                raise answer
            return answer
        return run

    def later(hours):
        for key in lists.SOURCES:
            path = lists.FOLDER / f"{key}.json"
            meta = json.loads(path.read_text())
            path.write_text(json.dumps({**meta, "tried": meta["tried"] - hours * 3600}))

    assert lists.update(download((LIST, '"egy"'))) and len(calls) == 2
    assert not lists.update(download((LIST, ""))) and len(calls) == 2          # még nem esedékes
    later(7)
    assert lists.update(download((None, '"egy"')))                             # nem változott
    assert calls[2:] == [(lists.SOURCES["cert"][1], '"egy"')]                  # a másikat naponta csak egyszer kéri
    # hiba, hibaoldal vagy csonka válasz: a régi lista marad, és nem próbálkozik rögtön újra
    for answer in (urllib.error.HTTPError("x", 403, "x", {}, None), OSError("nincs net"), ("<html>hiba</html>", "")):
        later(25)
        before = len(calls)
        assert not lists.update(download(answer)) and len(calls) == before + 2
        assert not lists.update(download(answer)) and len(calls) == before + 2
        assert lists.listed(QUrl("https://csalo.invalid/"), st)
    monkeypatch.setattr(lists, "_lists", None)                                 # újraindítás után a lemezről
    assert lists.listed(QUrl("https://csalo.invalid/"), st) == "CERT Polska"
    now = time.time()
    monkeypatch.setattr(lists.time, "time", lambda: now + 31 * 24 * 3600)      # az elavult lista már nem tilt
    assert lists.listed(QUrl("https://csalo.invalid/"), st) == ""


def test_serult_fajl_nem_akadaly(lists, st):
    lists.FOLDER.mkdir(parents=True)
    (lists.FOLDER / "cert.bin").write_bytes(b"123")
    (lists.FOLDER / "cert.json").write_text("[1")
    assert lists.listed(QUrl("https://csalo.invalid/"), st) == ""
    assert lists.update(lambda url, etag: (LIST, "")) and lists.listed(QUrl("https://csalo.invalid/"), st)


def test_webkartya_figyelmeztet(app, lists, st):
    from PyQt6 import sip
    from PyQt6.QtTest import QTest
    from PyQt6.QtWebEngineCore import QWebEnginePage
    from kapocs.kezdolap_web import WebCard, new_webcard

    lists.update(lambda url, etag: (LIST, ""))
    card = WebCard(new_webcard("http://localhost:9"), settings=st)
    link = QWebEnginePage.NavigationType.NavigationTypeLinkClicked
    url = QUrl("https://csalo.invalid/belepes")
    try:
        page, opened = card.view.page(), []
        assert card.warning.isHidden()
        assert page.acceptNavigationRequest(url, link, False)                  # beágyazott keret: nem ez a lap címe
        assert not page.acceptNavigationRequest(url, link, True)
        QTest.qWait(20)
        assert not card.warning.isHidden()
        assert "csalo.invalid" in card.warning_text.text() and "CERT Polska" in card.warning_text.text()
        card._loaded(card.view, False)
        assert card.side.text() == ""                                          # ne írja ki kétszer, hogy nem nyílt meg
        first = card.view
        second = card._new_tab()                                               # a figyelmeztetés a saját lapjáé
        assert card.warning.isHidden()
        card.tabs.setCurrentWidget(first)
        assert not card.warning.isHidden()
        assert page.acceptNavigationRequest(QUrl("https://pelda.invalid/"), link, True)
        QTest.qWait(20)
        assert card.warning.isHidden()                                         # továbblépett
        page.acceptNavigationRequest(url, link, True)
        QTest.qWait(20)
        card.warning_close.click()
        assert card.warning.isHidden()
        page.acceptNavigationRequest(url, link, True)
        QTest.qWait(20)
        first.setUrl = opened.append
        card.warning_open.click()
        assert opened == [url] and page.acceptNavigationRequest(url, link, True)
        assert second.property("phishing") is None
    finally:
        card.shutdown()
        sip.delete(card)
