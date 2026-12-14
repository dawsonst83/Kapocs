from types import SimpleNamespace
from PyQt6.QtWidgets import QApplication, QPushButton
from kapocs.letoltes import Download, DownloadManager, DownloadsPage
from kapocs.torrent import TorrentItem


def test_separate_queues(app, tmp_path):
    mgr = DownloadManager(store=str(tmp_path / "queue.json"), autostart=False)
    mgr.max_parallel = 10
    mgr.max_seeds = 1
    class Handle:
        paused = False

        def pause(self):
            self.paused = True

        def resume(self):
            self.paused = False

    seeds = [TorrentItem(mgr, state="seeding") for _ in range(2)]
    for item in seeds:
        item.handle = Handle()
    running = [Download(mgr, state="running") for _ in range(9)]
    queued = [TorrentItem(mgr, state="queued") for _ in range(2)]
    mgr._torrents = SimpleNamespace(resume=lambda item: setattr(item, "state", "running"))
    mgr.items = [*queued, *running, *seeds]
    mgr.schedule()
    assert len(mgr.running()) == 10 and queued[0].state == "queued"
    assert seeds[0].state == "seed_wait" and seeds[0].handle.paused and seeds[0].complete
    assert seeds[1].state == "seeding"
    seeds[1].state = "done"
    queued[1].state = "seeding"
    queued[1].handle = Handle()
    mgr.schedule()
    assert len(mgr.running()) == 10 and queued[0].state == "running"
    assert seeds[0].state == "seed_wait" or queued[1].state == "seed_wait"
    mgr.max_seeds = 2
    mgr.schedule()
    assert not seeds[0].handle.paused and seeds[0].state == "seeding"
    mgr._torrents = None
    mgr.deleteLater()


def test_filters_and_clipboard(app, tmp_path):
    mgr = DownloadManager(store=str(tmp_path / "filters.json"), autostart=False)
    torrent = TorrentItem(mgr, state="seeding", name="Minta")
    torrent.seeds, torrent.peers = 4, 7
    mgr.items = [torrent, Download(mgr, name="teszt.zip", state="done")]
    page = DownloadsPage(None, mgr)
    try:
        card = page.cards_by_id[torrent.id]
        assert "Feltöltők: 4" in card.peer_counts.text() and "Letöltők: 7" in card.peer_counts.text()
        page.tools.filters.button(2).click()
        assert card.isHidden() and not page.cards_by_id[mgr.items[1].id].isHidden()
        page.tools.filters.button(3).click()
        assert not card.isHidden()
        clip = QApplication.clipboard()
        clip.setText("https://example.com/teszt.zip")
        page.tools.clip.click()
        assert page.link.text() == clip.text()
        clip.setText("https://example.com/masik.zip")
        assert page.link.text().endswith("teszt.zip") and len(mgr.items) == 2
        page.tools.clip.click()
        clip.clear()
    finally:
        page.deleteLater()
        mgr.deleteLater()


def test_local_card_send(app, monkeypatch):
    from kapocs.kozeli import NearbyPage
    from kapocs.localsend import LSDevice
    devices = {k: LSDevice(dict(alias=k, fingerprint=k), "127.0.0.1") for k in ("A", "B")}
    ctrl = SimpleNamespace(ls_core=SimpleNamespace(devices=devices), ls_alias=lambda: "Teszt",
                           trusted_devices=lambda: {})
    page = NearbyPage(ctrl)
    for dev in devices.values():
        page.add_device(dev)
    sent = []
    monkeypatch.setattr(page, "send_files", lambda: sent.append(page.selected_device()))
    page.list.itemWidget(page.list.item(1)).findChild(QPushButton).click()
    assert sent == [devices["B"]]
    page.clear_devices()
    assert page.list.isHidden()
    page.deleteLater()


def test_sender_and_receive_code(app, tmp_path):
    from kapocs.tavoli import RemotePage, TransferCard
    ctrl = SimpleNamespace()
    page = RemotePage(ctrl)
    card = TransferCard(ctrl, "wormhole", "send", path=str(tmp_path / "example.txt"))
    page.add_sender(card)
    code_row = page.out_codes.itemAt(0).widget()
    assert code_row.isHidden()
    card.show_code("8-apple-banana")
    assert not code_row.isHidden()
    page._paste_code()
    assert page.code.text() == "8-apple-banana"
    card.abort()
    assert code_row.isHidden()
    QApplication.clipboard().clear()
    page.deleteLater()
