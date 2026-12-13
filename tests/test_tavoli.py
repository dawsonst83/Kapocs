"""Fájlküldés neten (Magic Wormhole): a kártya címe, a kód előtöltése, a parancssor, a Mappa gomb."""
import os


def test_cim_html_karakterekkel(app, tmp):
    from kapocs.tavoli import TransferCard
    p = os.path.join(tmp, "Fotók & <Videók> terv<2>.pdf")
    open(p, "w").close()
    c = TransferCard(None, "/bin/false", "send", path=p)
    assert "Fotók &amp; &lt;Videók&gt; terv&lt;2&gt;.pdf" in c.title.text()
    from PyQt6.QtGui import QTextDocument
    doc = QTextDocument()
    doc.setHtml(c.title.text())
    assert doc.toPlainText().endswith("Fotók & <Videók> terv<2>.pdf")     # így látszik


def test_kuldes_teljes_uttal(app, tmp, monkeypatch):
    """A „-” kezdetű fájlnév se lehessen a wormhole kapcsolója: teljes út megy át."""
    from kapocs.tavoli import TransferCard
    monkeypatch.chdir(tmp)
    open("-v.txt", "w").close()
    c = TransferCard(None, "/bin/false", "send", path="-v.txt")
    seen = []
    monkeypatch.setattr(c.proc, "start", lambda exe, args: seen.append(args))
    c.start()
    assert seen == [["send", os.path.join(tmp, "-v.txt")]]


def test_felhasznalt_kod_nem_kerul_vissza(shared_ctrl, app):
    from PyQt6.QtWidgets import QApplication
    page = shared_ctrl.window.remote_page
    started = []
    orig = shared_ctrl.start_receive
    shared_ctrl.start_receive = started.append
    try:
        QApplication.clipboard().setText("7-crossover-clockwork")
        page.code.clear()
        page.prefill()
        assert page.code.text() == "7-crossover-clockwork"
        page.receive()
        assert started == ["7-crossover-clockwork"] and page.code.text() == ""
        page.prefill()                                   # ugyanaz van még a vágólapon
        assert page.code.text() == ""
        QApplication.clipboard().setText("8-apple-banana")
        page.prefill()
        assert page.code.text() == "8-apple-banana"
    finally:
        shared_ctrl.start_receive = orig
        page.code.clear()


def test_mappa_gomb_kijeloli_az_elso_fogadott_elemet(app, tmp, monkeypatch):
    from kapocs import tavoli
    from kapocs.tavoli import TransferCard
    got = os.path.join(tmp, "kapott.zip")
    open(got, "w").close()

    class Win:
        shown = []

        def show_in_files(self, path):
            self.shown.append(path)
            return True

    class Ctrl:
        window = Win()
    c = TransferCard(Ctrl(), "/bin/false", "receive", code="7-a-b")
    c.results = [got, os.path.join(tmp, "masik")]
    opened = []
    monkeypatch.setattr(tavoli, "open_file", opened.append)
    c.open_folder()
    assert Win.shown == [got] and not opened
    c.results = []                                       # nincs mit kijelölni: csak a mappa
    c.open_folder()
    assert opened == [c.downloads]


def test_elo_chat_olvasas_es_eltunes(app, tmp, monkeypatch):
    from types import SimpleNamespace
    from PyQt6.QtCore import QSettings
    from kapocs import elo_beszelgetes as live
    from kapocs.tavoli import RemotePage

    settings = QSettings(os.path.join(tmp, "chat.ini"), QSettings.Format.IniFormat)
    page = RemotePage(SimpleNamespace(settings=settings, locked=False))
    chat = page.chat
    records = []
    monkeypatch.setattr(chat, "_write", lambda packet: records.append(packet) or True)
    monkeypatch.setattr(live.time, "monotonic", lambda: 1000)
    chat.ready = True
    assert (chat._minutes(), live.read_minutes(0), live.read_minutes(90)) == (5, 5, 60)
    settings.setValue(live.READ_MINUTES_KEY, 20)
    chat.text.setPlainText("Próbaüzenet")
    chat._send()
    sent = records[-1]
    message = chat.messages[sent["id"]]
    assert sent["minutes"] == 20
    assert message.expires == 0
    chat._packet(dict(type="read", id=sent["id"], minutes=7))
    assert message.expires == 1420 and message.status.text() == "Olvasva"
    monkeypatch.setattr(live.time, "monotonic", lambda: 1421)
    chat._tick()
    assert not chat.messages
    settings.sync()
    assert "Próbaüzenet" not in open(settings.fileName(), encoding="utf-8").read()
    chat.stop()
    page.deleteLater()
