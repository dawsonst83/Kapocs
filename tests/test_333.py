from types import SimpleNamespace

from PyQt6.QtCore import QSettings, QUrl


def test_firefox_card(app, tmp_path, monkeypatch):
    from kapocs.kezdolap_web import WebCard, new_webcard
    from kapocs import firefox_ablak as ff
    settings = QSettings(str(tmp_path / "web.ini"), QSettings.Format.IniFormat)
    settings.setValue("opt/web_browser", "firefox")
    settings.setValue("opt/firefox_align", False)
    calls = []
    monkeypatch.setattr(ff, "shutil", SimpleNamespace(which=lambda name: "/usr/bin/firefox"))
    monkeypatch.setattr(ff, "subprocess", SimpleNamespace(Popen=lambda args, **kw: calls.append(args)))
    card = WebCard(new_webcard("https://example.org"), settings=settings)
    try:
        card.show()
        app.processEvents()
        assert not card.loaded and not calls and not card.tabs.isVisible()
        card._fill_menu()
        card.address.setText("https://accounts.google.com/")
        card._open_address()
        assert calls == [["/usr/bin/firefox", "-new-window", "https://accounts.google.com/"]]
        card.bookmarks.open("https://example.org/test")
        assert calls[-1][-1] == "https://example.org/test"
        monkeypatch.setattr(ff.QMessageBox, "warning", lambda *a: None)
        card.open_url(QUrl("file:///etc/passwd"))
        assert len(calls) == 2
    finally:
        card.shutdown()
        card.close()


def test_download_switch(app, monkeypatch):
    from kapocs import firefox_host as host
    settings = QSettings("kapocs", "kapocs")
    calls = []
    monkeypatch.setattr(host, "send_to_kapocs", lambda data: calls.append(data) or True)
    msg = {"action": "download", "protocol": 2, "private": False, "url": "https://example.org/file"}
    try:
        settings.setValue("opt/firefox_downloads", False)
        assert not host.handle(msg)["ok"] and not calls
        settings.setValue("opt/firefox_downloads", True)
        assert host.handle(msg)["ok"] and len(calls) == 1
    finally:
        settings.remove("opt/firefox_downloads")
