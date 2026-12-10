"""Jobb klikk: a letöltött .torrent fájl a Letöltések kártyáján és a fájlkezelőben is
felajánlja a letöltést torrentként."""
import os


def _actions(monkeypatch):
    from PyQt6.QtWidgets import QMenu
    seen = []

    def fake_exec(self, *a, **k):
        seen.extend(x.text() for x in self.actions())
        return None
    monkeypatch.setattr(QMenu, "exec", fake_exec)
    return seen


def test_letoltott_torrent_jobb_klikkre(app, tmp, monkeypatch):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QContextMenuEvent
    from kapocs.letoltes import DownloadManager, DownloadsPage, Download
    m = DownloadManager(store=os.path.join(tmp, "l.json"), autostart=False)
    path = os.path.join(tmp, "film.torrent")
    with open(path, "wb") as f:
        f.write(b"d4:infod4:name1:xee")
    item = Download(m, url="https://example.com/film.torrent", name="film.torrent", folder=tmp,
                    path=path, state="done", total=10, done=10)
    m._wrap(item)
    m.items.insert(0, item)
    page = DownloadsPage(None, m)
    card = page.cards_by_id[item.id]
    seen = _actions(monkeypatch)
    card.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(5, 5), QPoint(5, 5)))
    assert seen and seen[0] == "Letöltés torrentként…"
    seen.clear()
    card._menu()                                                    # a ⋯ gombon is ugyanez
    assert "Letöltés torrentként…" in seen
    other = Download(m, url="https://example.com/a.zip", name="a.zip", folder=tmp,
                     path=os.path.join(tmp, "a.zip"), state="done")
    m._wrap(other)
    m.items.insert(0, other)
    page._added(other)
    seen.clear()
    page.cards_by_id[other.id]._menu()
    assert "Letöltés torrentként…" not in seen                      # más fájlnál nincs ilyen
    m.shutdown()
