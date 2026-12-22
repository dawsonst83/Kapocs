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


def test_kapott_rejtett_nev_lathato_lesz(app, tmp, monkeypatch):
    from PyQt6.QtCore import QProcess
    from kapocs.tavoli import TransferCard
    c = TransferCard(None, "/bin/false", "receive", code="7-a-b")
    c.downloads, c.tmpdir = os.path.join(tmp, "le"), os.path.join(tmp, "ideig")
    os.makedirs(c.downloads)
    os.makedirs(c.tmpdir)
    open(os.path.join(c.tmpdir, ".bash_profile"), "w").close()
    monkeypatch.setattr(c, "_succeed", lambda: None)
    c._finished(0, QProcess.ExitStatus.NormalExit)
    assert os.listdir(c.downloads) == ["_bash_profile"]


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
    chat.last_activity = 1000
    chat.peer_seen = 1000
    assert (chat._minutes(), live.read_minutes(0), live.read_minutes(90)) == (5, 5, 60)
    settings.setValue(live.READ_MINUTES_KEY, 20)
    chat.text.setPlainText("Próbaüzenet")
    chat._send()
    sent = records[-1]
    message = chat.messages[sent["id"]]
    assert sent["minutes"] == 20
    assert not message.read and message.expires == 2200
    chat._packet(dict(type="read", id=sent["id"], minutes=7))
    assert message.read and message.expires == 1420 and message.status.text() == "Olvasva"

    # Olvasatlan elküldött és beérkezett üzenet is törlődik a megadott idő után
    settings.setValue(live.READ_MINUTES_KEY, 5)
    chat.text.setPlainText("Olvasatlan küldött")
    chat._send()
    unread_sent_id = records[-1]["id"]
    unread_recv_id = "a" * 32
    chat._packet(dict(type="text", id=unread_recv_id, text="Olvasatlan beérkezett", minutes=5))
    assert unread_sent_id in chat.messages and unread_recv_id in chat.messages
    monkeypatch.setattr(live.time, "monotonic", lambda: 1301)
    chat._tick()
    assert unread_sent_id not in chat.messages and unread_recv_id not in chat.messages
    assert sent["id"] in chat.messages

    monkeypatch.setattr(live.time, "monotonic", lambda: 1421)
    chat._tick()
    assert not chat.messages
    settings.sync()
    assert "Próbaüzenet" not in open(settings.fileName(), encoding="utf-8").read()
    chat.stop()
    page.deleteLater()


def test_elo_chat_finomitasok(app, tmp, monkeypatch):
    from types import SimpleNamespace
    from PyQt6.QtCore import QSettings, Qt, QUrlQuery
    from PyQt6.QtTest import QTest
    from kapocs import elo_beszelgetes as live
    from kapocs.tavoli import RemotePage

    now = [1000.0]
    monkeypatch.setattr(live.time, "monotonic", lambda: now[0])
    settings = QSettings(os.path.join(tmp, "chat2.ini"), QSettings.Format.IniFormat)
    notices = []
    ctrl = SimpleNamespace(
        settings=settings,
        locked=False,
        opt=lambda k, d: True,
        _notify=lambda title, body, *a, **kw: notices.append((title, body)),
    )
    page = RemotePage(ctrl)
    page.show()
    app.processEvents()
    chat = page.chat
    records = []
    monkeypatch.setattr(chat, "_write", lambda packet: records.append(packet) or True)

    # 1. Bezárás gomb a bal oldalon + megerősítő kérdés
    header_layout = chat.layout().itemAt(0).layout()
    assert header_layout.itemAt(0).widget() is chat.end_button

    # 2. Kód küldése e-mailben
    opened_urls = []
    monkeypatch.setattr(live, "open_external", lambda url: opened_urls.append(url) or True)
    monkeypatch.setattr(live, "mail_program", lambda: "thunderbird.desktop")
    chat.code.setText("7-alpha-beta")
    chat.email_input.setText("rossz-cim")
    chat.email_send.click()
    assert not opened_urls and "érvényes e-mail" in chat.connection.text()
    chat.email_input.setText("partner@example.com")
    chat.email_send.click()
    assert len(opened_urls) == 1
    assert opened_urls[0].scheme() == "mailto" and opened_urls[0].path() == "partner@example.com"
    assert "7-alpha-beta" in QUrlQuery(opened_urls[0]).queryItemValue("body")
    monkeypatch.setattr(live, "mail_program", lambda: "")       # nincs levelezőprogram: Gmail
    chat.email_send.click()
    assert opened_urls[1].host() == "mail.google.com" and "Gmail" in chat.connection.text()
    assert "7-alpha-beta" in opened_urls[1].toString() and "partner%40example.com" in opened_urls[1].toString()

    # 3. Csatlakozás, online státusz, szerkeszthető partnernév és Enter küldés
    chat.partial = b'{"event":"connected"}\n'
    chat._receive()
    assert chat.ready and chat.peer_online and "Online" in chat.online_badge.text()
    assert any("csatlakozott" in body for _, body in notices)

    chat._packet(dict(type="hello", id="1" * 32, name="Peti"))
    assert chat.peer_name.text() == "Peti"
    chat.peer_name.setText("Péter")
    chat.peer_name.textEdited.emit("Péter")
    chat._packet(dict(type="hello", id="2" * 32, name="Más"))
    assert chat.display_peer_name() == "Péter"

    # Shift+Enter új sor, sima Enter elküldi
    chat.text.setFocus()
    QTest.keyClicks(chat.text, "Elso sor")
    QTest.keyClick(chat.text, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClicks(chat.text, "Masodik")
    assert len(chat.messages) == 0
    QTest.keyClick(chat.text, Qt.Key.Key_Return)
    assert any(p.get("type") == "text" and "Elso sor\nMasodik" in p.get("text", "") for p in records)

    # 4. Értesítés beérkező üzenetkor + olvasatlan számláló
    chat._packet(dict(type="text", id="3" * 32, text="Szia Péter!", minutes=10))
    assert chat.unread_count() == 1
    assert any("Péter" in title and "Szia Péter!" in body for title, body in notices)

    # 5. Offline jelzés válasz nélkül, ping/pong nem nullázza a tétlenséget
    now[0] += live.PEER_OFFLINE_SECONDS + 1
    chat._tick()
    assert not chat.peer_online and "Offline" in chat.online_badge.text()
    chat._packet(dict(type="ping", id="4" * 32))
    assert chat.peer_online and any(p.get("type") == "pong" for p in records)

    # 6. Megerősítés Nem -> marad nyitva; Igen -> lezár
    monkeypatch.setattr(live, "confirm", lambda *a: False)
    chat.end_button.click()
    assert chat.ready and chat.messages
    monkeypatch.setattr(live, "confirm", lambda *a: True)
    chat.end_button.click()
    assert not chat.ready and not chat.messages

    # Újraaktíválás a tétlenségi és kilépési próbákhoz
    chat.partial = b'{"event":"connected"}\n'
    chat._receive()
    chat._packet(dict(type="text", id="4a" + "0" * 30, text="Aktív", minutes=10))

    # 7. 15 perc tétlenség után bezárás
    now[0] = chat.last_activity + live.INACTIVITY_SECONDS
    chat._tick()
    assert not chat.ready and not chat.messages
    assert any("15 perc tétlenség" in body for _, body in notices)

    # 8. Ha a másik fél kilép, az üzenetek azonnal törlődnek és értesítés megy
    chat.ready = True
    chat.peer_online = True
    chat._packet(dict(type="text", id="5" * 32, text="Eltűnő", minutes=10))
    assert len(chat.messages) == 1
    chat._packet(dict(type="close", id="6" * 32))
    assert not chat.ready and not chat.messages
    assert any("kilépett" in body for _, body in notices)

    chat.stop()
    page.close()
    page.deleteLater()


def test_elo_chat_talca_es_oldalsav_jelzes(shared_ctrl, app):
    chat = shared_ctrl.window.remote_page.chat
    chat.ready = True
    chat.peer_online = True
    chat._packet(dict(type="text", id="b" * 32, text="Új üzenet", minutes=10))
    shared_ctrl.refresh_counts()
    assert chat.unread_count() == 1
    assert "(1)" in shared_ctrl.window.windowTitle()
    assert "1 olvasatlan" in shared_ctrl.window.send_btn.toolTip()
    chat.stop()
    shared_ctrl.refresh_counts()
    assert "(1)" not in shared_ctrl.window.windowTitle()
