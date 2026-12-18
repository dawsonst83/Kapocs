"""A 3.2.9 újdonságai: színtelen üveg, átlátszó bal sáv, türkiz aktív fül."""
import pytest
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QIcon, QImage, QPainter


def _image(w, h):
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    return image


def test_az_uvegen_nincs_szin(app):
    from kapocs import csillogas
    image = _image(300, 200)
    p = QPainter(image)
    csillogas.paint(p, QRectF(0, 0, 300, 200), 14, 1.0, True)
    p.end()
    for x in range(0, 300, 3):
        for y in range(0, 200, 3):
            c = image.pixelColor(x, y)
            if c.alpha() > 8:
                assert max(c.getRgb()[:3]) - min(c.getRgb()[:3]) <= 4, (x, y)


@pytest.mark.parametrize("style", ["glass", "color", "tinted"])
@pytest.mark.parametrize("dark", [False, True])
def test_az_aktiv_ful_turkiz_a_tobbi_atlatszo(app, style, dark):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QRegion
    from PyQt6.QtWidgets import QWidget
    from kapocs import common as c
    from kapocs.desktop.programablak import HeaderTab
    before, was_dark = c.icon_style(), c.is_dark()
    tab = HeaderTab("Google", QIcon(), None, lambda: None)
    try:
        c.set_dark(dark)
        c.set_icon_style(style)
        for checked in (False, True):
            tab.setChecked(checked)
            image = _image(tab.width(), tab.height())
            tab.render(image, QPoint(), QRegion(), QWidget.RenderFlag(0))
            pixel = image.pixelColor(tab.width() - 40, tab.height() // 2)
            assert pixel == QColor(c.TAB_ACTIVE) if checked else pixel.alpha() == 0
    finally:
        c.set_icon_style(before)
        c.set_dark(was_dark)
        tab.deleteLater()


@pytest.mark.parametrize("fill", [(0, 0, 0, 80), (255, 255, 255, 120)])
def test_a_kinyitott_sav_uvege_a_kartyake(app, monkeypatch, fill):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QRegion
    from PyQt6.QtWidgets import QVBoxLayout, QWidget
    from kapocs import ablak, common as c
    from kapocs.desktop.asztali_uveg import DesktopSidebar
    old = c.crystal()
    bar = DesktopSidebar()
    QVBoxLayout(bar)
    bar.resize(ablak.SIDE_WIDE, 400)
    bar.set_glass(True)
    try:
        c.set_crystal(1.0, fill[0] == 0, QColor(*fill))
        image = _image(bar.width(), bar.height())
        bar.render(image, QPoint(), QRegion(), QWidget.RenderFlag(0))
        assert image.pixelColor(115, 200).alpha() == fill[3]
    finally:
        c.set_crystal(**old)
        bar.deleteLater()


def test_a_tracker_valasza():
    from kapocs.torrent import tracker_state
    ok = dict(start_sent=True, fails=0, message="")
    new = dict(start_sent=False, fails=0, message="")
    bad = dict(start_sent=False, fails=1, message="Your client is not allowed")
    wrap = lambda *tries: [{"endpoints": [{"info_hashes": [t]} for t in tries]}]
    assert tracker_state([]) == ("", "")
    assert tracker_state(wrap(new)) == ("wait", "")
    assert tracker_state(wrap(bad, ok)) == ("ok", "")            # az egyik hálózaton sikerült
    assert tracker_state(wrap(bad, new)) == ("error", "Your client is not allowed")


def test_ujrajelentkezes_a_trackernel(app, tmp_path):
    """Valódi (helyi) tracker: az elutasítás látszik a kártyán, a gomb újra jelentkezik, és a siker is látszik."""
    import http.server
    import threading
    import time
    from urllib.parse import parse_qs, urlsplit
    lt = pytest.importorskip("libtorrent")
    from kapocs.common import APP_ID
    from kapocs.letoltes import DownloadManager, DownloadsPage
    from kapocs.torrent import PORT_KEY, SEED_MODE_KEY
    from PyQt6.QtCore import QSettings
    seen, refuse = [], [True]

    class Tracker(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(parse_qs(urlsplit(self.path).query, encoding="latin1").get("left"))
            body = {b"failure reason": b"Not allowed"} if refuse[0] else \
                {b"interval": 1800, b"min interval": 900, b"complete": 1, b"incomplete": 0, b"peers": b""}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(lt.bencode(body))

        def log_message(self, *_a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Tracker)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp_path / "a.iso").write_bytes(b"kapocs" * 20000)
    storage = lt.file_storage()
    lt.add_files(storage, str(tmp_path / "a.iso"))
    made = lt.create_torrent(storage)
    made.add_tracker(f"http://127.0.0.1:{server.server_port}/announce")
    lt.set_piece_hashes(made, str(tmp_path))
    (tmp_path / "a.torrent").write_bytes(lt.bencode(made.generate()))
    st = QSettings(APP_ID, APP_ID)
    st.setValue(SEED_MODE_KEY, "always")
    st.setValue(PORT_KEY, 0)

    def wait(cond):
        end = time.time() + 25
        while time.time() < end and not cond():
            app.processEvents()
            time.sleep(0.05)
        return cond()
    m = DownloadManager(store=str(tmp_path / "dl.json"), autostart=False)
    page = DownloadsPage(None, m)
    try:
        item = m.add_torrent(str(tmp_path / "a.torrent"), str(tmp_path))
        assert wait(lambda: item.state == "seeding" and item.tracker == "error"), (item.state, item.tracker)
        card = page.cards_by_id[item.id]
        card.refresh()
        assert "nem fogadja" in card.detail.text() and "Not allowed" in card.detail.toolTip()
        refuse[0] = False
        assert item.announce() and not item.announce()           # percenként egyszer
        assert wait(lambda: item.tracker == "ok")
        card.refresh()
        assert "Kész, feltölt" in card.detail.text() and seen[-1] == ["0"]
    finally:
        m.shutdown()
        server.shutdown()
        st.remove(SEED_MODE_KEY)
        st.remove(PORT_KEY)


def test_kereses_az_almappakban(shared_ctrl, app, tmp_path):
    import os
    import time
    from kapocs.almappa_kereso import walk
    deep = tmp_path / "egy" / "kettő"
    deep.mkdir(parents=True)
    (deep / "Nyári VIDEÓ.mp4").write_text("x")
    (tmp_path / "videó itt.txt").write_text("x")
    (tmp_path / ".rejtett").mkdir()
    (tmp_path / ".rejtett" / "videó.txt").write_text("x")
    os.symlink(tmp_path, deep / "kor")                               # körbe mutató link: ne akadjon el
    hit = str(deep / "Nyári VIDEÓ.mp4")
    assert list(walk(str(tmp_path), "videó")) == [hit]               # a saját mappáét a nézet mutatja
    assert list(walk(str(tmp_path), "*.mp4")) == [hit]
    assert len(list(walk(str(tmp_path), "videó", hidden=True))) == 2
    page = shared_ctrl.window.files_page

    def wait(cond):
        end = time.time() + 10
        while time.time() < end and not cond():
            app.processEvents()
            time.sleep(0.02)
        return cond()
    before = page.current()
    try:
        page.go(str(tmp_path))
        page.search.setText("videó")
        assert wait(lambda: page.results.list.count() == 1 and "1 találat" in page.results.title.text())
        page.results.list.itemClicked.emit(page.results.list.item(0))
        assert page.current() == str(deep) and page.search.text() == "" and page.results.isHidden()
        assert wait(lambda: page.model.filePath(page.view.currentIndex()) == hit)
        page.go(str(tmp_path))
        page.search.setText("ilyen nincs")
        assert wait(lambda: page.results.title.text() == "Nincs találat az almappákban.")
    finally:
        page.go(before)
