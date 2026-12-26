"""Memóriahasználat: méretkorlátos képtárak, webes folyamat nélküli rejtett kártyák, elengedett háttérkép."""
import time

import pytest
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtTest import QTest


def _image(w, h, color=0):
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(color)
    return image


def test_keptar_a_legregebben_hasznaltat_dobja_ki(app):
    from kapocs.memoria import PictureCache
    one = 100 * 100 * 4
    cache = PictureCache(3 * one)
    for name in "abc":
        cache[name] = _image(100, 100)
    assert cache.get("a") is not None                            # az „a” így a legfrissebb
    cache["d"] = _image(100, 100)
    assert list(cache) == ["c", "a", "d"] and cache.used == 3 * one
    cache["a"] = _image(100, 100)                                # csere: nem számolja kétszer
    assert cache.used == 3 * one
    cache["nincs"] = None                                        # a nem rajzolható ikon nem foglal
    assert cache.pop("c") is not None and cache.pop("c", "x") == "x" and cache.used == 2 * one
    cache["nagy"] = _image(400, 400)                             # a korlátnál nagyobb is használható
    assert list(cache) == ["nagy"]
    cache.clear()
    assert cache.used == 0 and not cache


def test_elokepek_helye_korlatos(app, monkeypatch):
    from kapocs import elokep
    now = [1000.0]
    monkeypatch.setattr(elokep.time, "monotonic", lambda: now[0])
    size = 256 * 160 * 4
    loader = elokep.ThumbLoader(kept_bytes=4 * size)
    try:
        for n in range(8):                                       # egy képernyőn látszanak: a korlát fölött is maradnak
            loader._finish(f"/k/{n}.jpg", _image(256, 160))
        assert len(loader.icons) == 8
        now[0] += elokep.IN_USE + 1
        assert loader.get("/k/0.jpg") is not None                # ezt most is nézi valaki
        loader._finish("/k/uj.jpg", _image(256, 160))
        assert list(loader.icons) == ["/k/6.jpg", "/k/7.jpg", "/k/0.jpg", "/k/uj.jpg"]
        assert sum(loader.sizes.values()) == 4 * size
        loader.forget("/k/6.jpg")
        loader._finish("/k/rossz.jpg", None)
        assert "/k/6.jpg" not in loader.sizes and loader.known("/k/rossz.jpg")
    finally:
        loader.shutdown()


@pytest.mark.parametrize("inner", [False, True])
def test_uvegperem_kis_kepbol(app, inner):
    """A nagy lapok egy közös, kis képből rajzolódnak, és ugyanolyanok, mint egyben."""
    from kapocs import csillogas
    csillogas._cache.clear()
    for w, h, x, y in ((640, 360, 3, 5), (1500, 900, 2.5, 4.5), (301, 107, 0.5, 0.5)):
        whole, parts = _image(w + 10, h + 10), _image(w + 10, h + 10)
        p = QPainter(whole)
        p.drawPixmap(int(x + 0.5), int(y + 0.5), csillogas._pane(w, h, 14, True, inner))
        p.end()
        p = QPainter(parts)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        csillogas.paint(p, QRectF(x, y, w, h), 14, 1.0, True, inner)
        p.end()
        a, b = (i.constBits().asstring(i.sizeInBytes()) for i in (whole, parts))
        assert max(abs(s - t) for s, t in zip(a, b)) <= 6, (w, h)
    assert len(csillogas._cache) == 1 and csillogas._cache.used < 200 * 1024
    csillogas._cache.clear()


def test_rejtett_webkartya_nem_indit_folyamatot(app, tmp_path):
    import json
    from kapocs.common import QSettings
    from kapocs.csevego_uveg import encode
    from kapocs.kezdolap_web import TABS_KEY, WebCard, new_webcard
    from kapocs.webuveg import SCRIPT_NAME
    st = QSettings(str(tmp_path / "k.ini"), QSettings.Format.IniFormat)
    data = dict(new_webcard("http://localhost:9/egy"), glass=True)
    st.setValue(TABS_KEY + data["id"], json.dumps(dict(current=1, tabs=[
        dict(url="", title="", start=True), dict(url="http://localhost:9/ketto", title="Kettő", start=False)])))
    card = WebCard(data, settings=st)
    try:
        card.glass.look = (encode(_image(4, 4), 92), "#336699", True)      # az üveg a meg nem nyitott lapokat se ébressze
        for page in card.glass._pages():
            card.glass.dress(page)
        QTest.qWait(400)
        pages = [card.tabs.widget(n).page() for n in range(card.tabs.count())]
        assert len(pages) == 2 and [p.renderProcessPid() for p in pages] == [0, 0]
        assert not card.back_btn.isEnabled() and not card.forward_btn.isEnabled()
        card.resize(600, 500)
        card.show()                                              # megnyitva ugyanúgy betölt, mint eddig
        end = time.time() + 10
        while time.time() < end and not card.view.page().renderProcessPid():
            QTest.qWait(50)
        assert card.loaded and card.view.page().renderProcessPid() > 0
        assert card.view.page().scripts().find(SCRIPT_NAME)
    finally:
        card.shutdown()
        card.deleteLater()


def test_a_hatterkep_eredetije_nem_marad_bent(app, tmp_path):
    from kapocs.ablak import GlassCentral
    path = str(tmp_path / "kep.png")
    assert _image(400, 200, QColor("#336699")).save(path)
    central = GlassCentral()
    try:
        central.resize(400, 200)
        central.configure(True, "image", image=path, blur=False)
        assert central._source is None                           # csak akkor olvassa be, amikor rajzolni kell
        ready = central.background()
        assert central._source is not None and central.drop.isActive()
        central._drop_source()
        assert central._source is None and central.background() is ready
        central.resize(200, 300)                                 # átméretezéskor megint a képből készül
        assert central.background().size() == central.size()
        assert central.background().toImage().pixelColor(100, 150).blue() > 120
        central.configure(True, "image", image=str(tmp_path / "nincs.png"), blur=False)
        assert central.source is None and not central.background().isNull()
    finally:
        central.deleteLater()


def test_atlatszo_asztalnal_a_kesz_hatter_sem_marad_bent(app, tmp_path):
    from kapocs.desktop.asztali_uveg import TransparentDesktopCentral
    path = str(tmp_path / "kep.png")
    assert _image(400, 200, QColor("#336699")).save(path)
    central = TransparentDesktopCentral()
    try:
        central.resize(400, 200)
        central.configure(True, "image", image=path, blur=False)
        central.background()
        central._drop_source()
        assert central.cache is not None
        central.transparent_home = True
        central._drop_source()
        assert central.cache is None and not central.background().isNull()      # a képernyővédő újra kérheti
    finally:
        central.deleteLater()


def test_nyugalomban_visszaadja_a_memoriat(app, monkeypatch):
    from kapocs import memoria
    calls = []
    monkeypatch.setattr(memoria, "give_back", lambda: calls.append(1))
    monkeypatch.setattr(memoria.Tidy, "QUIET", 150)
    tidy = memoria.Tidy()
    for _ in range(4):                                           # gyors lapozás közben nem, csak utána, egyszer
        tidy.later(3)
        QTest.qWait(40)
    assert not calls
    QTest.qWait(300)
    assert calls == [1] and tidy.seldom.isActive()
    tidy.seldom.stop()


def test_visszaadas_hibatlan(app):
    from kapocs.memoria import give_back
    pictures = [QIcon(QPixmap.fromImage(_image(300, 300, 7))) for _ in range(20)]
    del pictures
    assert give_back() in (True, False)


def test_a_belso_gombok_stiluslapja_nem_hizik(app):
    """A lapfülek görgetőnyilait a Qt készíti, Python-objektumuk nem marad meg: a stílusuk mégse fűződjön újra."""
    import gc
    from PyQt6.QtWidgets import QTabBar, QToolButton, QVBoxLayout, QWidget
    from kapocs.common import icon_style, set_icon_style
    from kapocs.folyekony_uveg import install_controls
    before = icon_style()
    set_icon_style("liquid")
    install_controls(app)
    box = QWidget()
    try:
        bar = QTabBar(box)
        QVBoxLayout(box).addWidget(bar)
        for n in range(30):
            bar.addTab(f"Hosszú nevű lap {n}")
        box.resize(200, 60)
        box.show()
        app.processEvents()

        def lengths():
            gc.collect()
            return [len(b.styleSheet()) for b in bar.findChildren(QToolButton)]
        first = lengths()
        assert len(first) == 2 and all(first)
        for n in range(6):
            box.setStyleSheet("QLabel { color: red; }" if n % 2 else "")
            app.processEvents()
        assert lengths() == first
    finally:
        set_icon_style(before)
        box.deleteLater()
