import pytest
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QLabel, QPushButton


def test_home_current_tab(app, tmp_path, monkeypatch):
    from kapocs.kezdolap_web import WebCard, new_webcard
    card = WebCard(new_webcard("https://example.org"), settings=QSettings(str(tmp_path/"s.ini"), QSettings.Format.IniFormat))
    view = card._new_tab()
    calls = []
    monkeypatch.setattr(view, "setUrl", lambda url: calls.append(url.toString()))
    card.home_btn.click()
    assert calls == ["https://www.google.com"]
    assert not card.home_btn.icon().isNull()
    assert card.tabs.count() == 2 and card.data["url"] == "https://example.org"
    card.shutdown()
    card.deleteLater()


def test_vpn_response():
    from kapocs.vpn_probe import parse, command
    args = command(30981)
    assert args[1] == "--disable"
    assert args[args.index("--proxy")+1] == "socks5h://127.0.0.1:30981"
    assert args[args.index("--noproxy")+1] == ""
    assert parse(b"ip=8.8.8.8\nloc=HU\nkapocs_tls=1.221") == ("8.8.8.8","HU",1.221)
    assert parse(b"ip=1.1.1.1\nloc=XX\nkapocs_tls=0.1")[1] == ""
    for data in (b"", b"ip=127.0.0.1\nkapocs_tls=1", b"ip=1.1.1.1\nkapocs_tls=nan", b"<html>"):
        with pytest.raises(ValueError):
            parse(data)


def test_vpn_button(app, monkeypatch):
    from kapocs import vpn_probe, vpn
    from PyQt6.QtTest import QTest
    import sys
    label, button = QLabel(), QPushButton()
    probe = vpn.Probe(label, button)
    monkeypatch.setattr(vpn.shutil, "which", lambda _: sys.executable)
    for script, expected in (("print('ip=8.8.8.8\\nloc=HU\\nkapocs_tls=0.28')", "0.28 mp"),
                             ("raise SystemExit(4)", "Sikertelen")):
        monkeypatch.setattr(vpn_probe, "command", lambda _: [sys.executable, "-c", script])
        button.click()
        assert not button.isEnabled()
        for _ in range(150):
            if probe.proc is None:
                break
            QTest.qWait(20)
        assert button.isEnabled() and expected in label.text()
    monkeypatch.setattr(vpn_probe, "command", lambda _: [sys.executable, "-c", "import time; time.sleep(10)"])
    button.click()
    probe.cancel()
    assert button.isEnabled() and probe.proc is None


def test_firefox_import(app, tmp_path, monkeypatch):
    from kapocs.kezdolap_web import WebCard, new_webcard
    from PyQt6.QtWidgets import QFileDialog, QMessageBox
    card = WebCard(new_webcard("https://example.org"), settings=QSettings(str(tmp_path/"f.ini"), QSettings.Format.IniFormat))
    card._set_bookmark("https://example.org", "Régi")
    html = tmp_path / "bookmarks.html"
    html.write_text("""<!DOCTYPE NETSCAPE-Bookmark-file-1>
    <DL><p><DT><H3>Munka</H3><DL><p>
    <DT><A HREF="https://EXAMPLE.org/">Másik név</A>
    <DT><H3>Hírek</H3><DL><p>
    <DT><A HREF="https://example.com/a?q=1&amp;x=2">Ősz &amp; tél</A>
    <DT><A HREF="javascript:void(0)">Script</A>
    <DT><A HREF="https://user:pw@example.org/">Titkos</A>
    </DL></DL><DT><A HREF="http://example.net">Cím</A></DL>""")
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(html),""))
    monkeypatch.setattr(QMessageBox,"information",lambda *a:None)
    monkeypatch.setattr(QMessageBox,"question",lambda *a:QMessageBox.StandardButton.No)
    card.bookmarks.import_firefox()
    assert len(card._bookmarks()) == 1
    monkeypatch.setattr(QMessageBox,"question",lambda *a:QMessageBox.StandardButton.Yes)
    card.bookmarks.import_firefox()
    card.bookmarks.import_firefox()
    url = "https://example.com/a?q=1&x=2"
    assert card._bookmarks() == {"https://example.org":"Régi", url:"Ősz & tél","http://example.net/":"Cím"}
    assert card.bookmarks.folders() == {url:"Munka/Hírek"}
    card.shutdown()
    card.deleteLater()


def test_download_names():
    from kapocs.letoltes import download_name
    token = "https://example.com/3298fbb9839a4e912"
    assert download_name(token, "Őszi kép.jpg", "image/jpeg") == "Őszi kép.jpg"
    assert download_name(token + "?filename=Kis%20film.mkv") == "Kis film.mkv"
    assert download_name(token, mime="application/pdf") == "Letöltés.pdf"
    assert download_name(token, "Dokumentum", "application/pdf") == "Dokumentum.pdf"
    assert download_name(token, title="Film.mkv - FileJoker") == "Film.mkv"
    assert download_name(token, original="https://example.net/Kis%20film.mp4") == "Kis film.mp4"
    assert download_name(token, "Dokumentum.zip", "application/pdf") == "Dokumentum.zip"


def test_name_preview(app):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QInputDialog, QWidget, QLineEdit
    from PyQt6.QtTest import QTest
    from kapocs.letoltes import DownloadsPage

    class Server(BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''%C3%81rlista%202026.pdf")
            self.end_headers()

    class Page(QWidget):
        custom_name = staticmethod(DownloadsPage.custom_name)

    server = HTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for replace in (False, True):
            page = Page()
            captured = []
            tries = []
            def inspect():
                dialog = page.findChild(QInputDialog)
                tries.append(1)
                if not replace and dialog.textValue() != "Árlista 2026.pdf" and len(tries) < 200:
                    QTimer.singleShot(50, inspect)            # lassú gépen később jön meg a név
                    return
                captured.append((dialog.textValue(), dialog.findChild(QLineEdit).selectedText()))
                dialog.accept()
            def type_name():
                edit = page.findChild(QInputDialog).findChild(QLineEdit)
                edit.selectAll()
                QTest.keyClicks(edit, "Sajat")
            if replace:
                QTimer.singleShot(0, type_name)
            QTimer.singleShot(450, inspect)
            selected = DownloadsPage._ask_name(page, f"http://127.0.0.1:{server.server_port}/9cba2f124cbecfd")
            assert captured == ([("Sajat", "")] if replace else [("Árlista 2026.pdf", "Árlista 2026")])
            assert selected == ("Sajat.pdf" if replace else "")
    finally:
        server.shutdown()
        server.server_close()


def test_preserve_suffix():
    from kapocs.letoltes import download_name, safe_name
    assert safe_name("á"*300 + ".pdf").endswith(".pdf")
    assert download_name("https://example.com/download.php", mime="application/zip") == "Letöltés.zip"
