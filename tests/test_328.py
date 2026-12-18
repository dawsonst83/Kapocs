"""A 3.2.8 újdonságai: csillogó üveg világos témában, egyszínű üvegfülek, kétsoros webkártya."""
import pytest
from PyQt6.QtCore import QRectF, QSettings, Qt
from PyQt6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap

RED_BLUE = [(232, 32, 58)] * 600 + [(34, 52, 143)] * 600 + [(255, 154, 46)] * 96
BRIGHT = [(195, 202, 203)] * 700 + [(223, 230, 234)] * 596


def _worst(samples, light, fill):
    from kapocs.csillogas import DARK_INK, LIGHT_INK, contrast
    k = fill.alpha() / 255
    ink = QColor(LIGHT_INK if light else DARK_INK).getRgb()[:3]
    layer = fill.getRgb()[:3]
    return min(contrast([c + (f - c) * k for c, f in zip(s, layer)], ink) for s in samples)


def test_a_betu_szine_a_hatterhez_igazodik():
    from kapocs.csillogas import choose
    light, fill = choose(RED_BLUE, 100)
    assert light and fill.lightness() < 60 and fill.alpha() < 200
    assert _worst(RED_BLUE, light, fill) >= 4.5
    light, fill = choose(BRIGHT, 100)
    assert not light and fill.alpha() < 163                      # vékonyabb a fehér réteg, mint eddig
    assert _worst(BRIGHT, light, fill) >= 4.5
    assert choose(RED_BLUE, 50) == (False, None)                 # félig átlátszó üvegen marad a sötét betű
    assert choose([], 100) == (False, None) and choose(RED_BLUE, 0) == (False, None)
    assert not choose(RED_BLUE, 100, "#101010")[0]               # a választott betűszín erősebb
    assert choose(BRIGHT, 100, "#ffffff")[0]


def test_csillogo_uveg_a_foablakban(shared_ctrl, app, monkeypatch):
    from kapocs import ablak, common as c
    w, st = shared_ctrl.window, shared_ctrl.settings
    picture = QPixmap(320, 180)
    picture.fill(QColor("#22348f"))
    monkeypatch.setattr(w.central, "configure", lambda *a, **k: None)
    monkeypatch.setattr(w.central, "source", picture, raising=False)
    monkeypatch.setattr(w.central, "blur", False)
    dark, clear = c.is_dark(), c.glass_clear()
    try:
        c.set_dark(False)
        c.set_glass_clear(100)
        w.apply_glass()
        assert c.crystal()["strength"] == 1 and c.on_dark() and not c.is_dark()
        assert QColor(c.page_ink()).lightness() > 200
        assert "rgba(0,0,0," in w.home_page.styleSheet()
        assert w.home_page.hello.palette().windowText().color().lightness() > 200
        c.set_glass_clear(0)                                     # a megszokott üveg
        w.apply_glass()
        assert c.crystal()["strength"] == 0 and not c.on_dark() and c.page_ink() == ""
        c.set_dark(True)                                         # sötét témában is csillog, a kártya színe marad
        c.set_glass_clear(100)
        w.apply_glass()
        assert c.crystal()["strength"] == 1 and not c.crystal()["light"]
        assert c.crystal()["fill"].getRgb()[:3] == (0, 0, 0)     # a kinyitott bal sávé
        assert "rgba(0,0,0," not in w.home_page.styleSheet().split("}")[0]
    finally:
        monkeypatch.undo()
        c.set_dark(dark)
        c.set_glass_clear(clear)
        w.apply_glass()
    assert c.crystal()["strength"] == 0


def test_csillogas_rajza_a_peremen_van():
    from kapocs import csillogas
    image = QImage(300, 200, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    csillogas.paint(p, QRectF(0, 0, 300, 200), 14, 1.0, True)
    p.end()
    assert 100 < image.pixelColor(150, 1).alpha() < 200          # halvány fénylő perem
    assert image.pixelColor(150, 100).alpha() < 12               # a közepe tiszta
    assert image.pixelColor(0, 0).alpha() < 60                   # a lekerekített sarkon kívül semmi


def test_egyszinu_uveg_a_fuleken(app):
    from kapocs import common as c
    from kapocs.desktop.programablak import HeaderTab
    before, dark = c.icon_style(), c.is_dark()
    icon = QPixmap(32, 32)
    icon.fill(QColor("#ff7139"))
    tab = HeaderTab("Firefox", QIcon(icon), None, lambda: None)
    tab.resize(220, 40)
    try:
        c.set_dark(False)
        for text in ("", "egy oldal"):
            tab.set_activity(text)
            c.set_icon_style("glass")
            mono = tab.grab().toImage().pixelColor(17, 20)
            c.set_icon_style("color")
            color = tab.grab().toImage().pixelColor(17, 20)
            assert mono.hslSaturation() < 60 and color.hslSaturation() > 200, text
    finally:
        c.set_icon_style(before)
        c.set_dark(dark)
        tab.deleteLater()


@pytest.fixture
def card(app, tmp_path):
    from PyQt6 import sip
    from kapocs.kezdolap_web import WebCard, new_webcard
    settings = QSettings(str(tmp_path / "kartya.ini"), QSettings.Format.IniFormat)
    c = WebCard(new_webcard("http://localhost:9"), settings=settings)
    c.resize(1000, 600)
    yield c
    c.shutdown()
    sip.delete(c)


def test_webkartya_ket_sorban(card, app):
    from kapocs.kezdolap_web import NAV_BUTTON
    card._new_tab()
    card.show()
    app.processEvents()
    top = lambda w: w.mapTo(card, w.rect().center())
    first = [card.tabs.tabBar(), card.plus_btn, card.bookmark_bar, card.menu_btn]
    second = [card.back_btn, card.home_btn, card.new_tab_btn, card.address, card.bookmarks.star]
    for row in (first, second):
        assert [top(w).x() for w in row] == sorted(top(w).x() for w in row)
        assert max(top(w).y() for w in row) - min(top(w).y() for w in row) <= 3
    assert top(first[0]).y() < top(second[0]).y() < top(card.tabs).y()
    buttons = [card.back_btn, card.reload_btn, card.new_tab_btn, card.bookmarks.star, *card.assistant_btns.values()]
    assert {(b.width(), b.height()) for b in buttons} == {(NAV_BUTTON, NAV_BUTTON)}
    assert len({b.iconSize().width() for b in (card.back_btn, *card.assistant_btns.values())}) == 1
    assert card.title.isHidden()
    count = card.tabs.count()
    card.plus_btn.click()
    assert card.tabs.count() == count + 1
    card.resize(420, 600)                                        # keskenyen is marad hely a füleknek
    app.processEvents()
    assert card.bookmark_bar.isHidden() and card.menu_btn.width() < 80 and card.tabs.tabBar().width() >= 160
    card.resize(1000, 600)
    app.processEvents()
    assert not card.bookmark_bar.isHidden() and card.menu_btn.minimumWidth() >= 120


def test_webkartya_lapjai_a_fulekkel_egyutt_mozognak(card, app):
    first, second, third = card.view, card._new_tab(), card._new_tab()
    seen = []
    card.tabs.currentChanged.connect(seen.append)
    assert card.view is third
    card.tabs.tabBar().moveTab(2, 0)
    assert [card.tabs.widget(i) for i in range(3)] == [third, first, second]
    assert card.view is third and card.tabs.currentIndex() == 0
    card.tabs.setCurrentIndex(1)
    assert card.view is first and card.tabs.currentIndex() == 1 and seen[-1] == 1
    assert super(type(card.tabs), card.tabs).currentWidget() is first     # tényleg az a lap látszik
    card._close_tab(0)
    assert card.view is first and card.tabs.count() == 2 and card.tabs.indexOf(second) == 1
    card._close_tab(0)
    assert card.view is second and super(type(card.tabs), card.tabs).currentWidget() is second


def test_torolt_kartya_utan_is_allithato_a_fulek_szelessege(app, tmp_path):
    from PyQt6 import sip
    from kapocs import weblapok
    from kapocs.kezdolap_web import WebCard, new_webcard
    settings = QSettings(str(tmp_path / "k.ini"), QSettings.Format.IniFormat)
    gone = WebCard(new_webcard("http://localhost:9"), settings=settings)
    bar = gone.tabs.tabBar()                                     # a Python-oldali hivatkozás megmarad
    gone.shutdown()
    sip.delete(gone)
    weblapok.set_tab_width(settings, 200)
    assert sip.isdeleted(bar) and weblapok.tab_width(settings) == 200


def test_masolas_es_tores_uvegenek_atlatszosaga(shared_ctrl, app):
    from kapocs import uveglap
    st = shared_ctrl.settings

    def middle():
        pix = QPixmap(300, 150)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        uveglap.paint_glass(p, 300, 150, 16)
        p.end()
        return pix.toImage().pixelColor(150, 75).alpha()
    try:
        assert uveglap.pane_clear() == 0 and middle() == 255
        uveglap.set_pane_clear(50)
        half = middle()
        uveglap.set_pane_clear(100)
        assert middle() < 80 < half < 220
        uveglap.set_pane_clear("rossz")
        assert uveglap.pane_clear() == 0
        shared_ctrl.show_settings("glass")
        form = shared_ctrl.window.settings_form
        app.processEvents()
        before = form.ink_sample.pixmap().toImage()
        form.pane_clear.setValue(100)
        assert form.ink_sample.pixmap().toImage() != before
        assert uveglap.pane_clear() == 0                         # a Mentésig csak a minta változik
        form._try_transfer(False)
        assert uveglap.pane_clear() == 100                       # a kipróbáláskor már látszik
        panel = form._demo_panel
        assert panel.grab().toImage().pixelColor(2, 2).alpha() < 60
        form._end_demo()
        assert uveglap.pane_clear() == 0
        form.accept()
        assert uveglap.pane_clear() == 100 and int(st.value(uveglap.CLEAR_KEY)) == 100
        shared_ctrl.show_settings("glass")
        app.processEvents()
        form = shared_ctrl.window.settings_form
        assert form.pane_clear.value() == 100
        form._reset_ink()
        form.accept()
        assert uveglap.pane_clear() == 0
    finally:
        for key in (uveglap.CLEAR_KEY, uveglap.TINT_KEY, uveglap.STRENGTH_KEY, uveglap.TEXT_KEY, uveglap.ICON_KEY):
            st.remove(key)
        uveglap.load_ink(st)


def test_nevjegy_felsorolja_a_felhasznalt_szoftvereket():
    from kapocs.frissites import CREDITS, about_html
    page = about_html()
    names = [name for _group, items in CREDITS for name, _url, _what in items]
    assert len(names) == len(set(names))
    for _group, items in CREDITS:
        for name, url, what in items:
            assert url.startswith("https://") and what and f"<a href='{url}'>{name}</a>" in page
    for name in ("Lucide", "xterm.js", "wireproxy"):             # ezek a programmal együtt érkeznek
        assert name in names


def test_csengo_szama_olvashato(app, tmp_path):
    from kapocs import common as c
    from kapocs.ertesitesek import NoticeButton, NoticeCenter
    center = NoticeCenter(QSettings(str(tmp_path / "e.ini"), QSettings.Format.IniFormat))
    button = NoticeButton(center, "#333333")
    before = c.icon_style()

    def red():
        image = button.grab().toImage()
        return sum(image.pixelColor(x, y).red() > 180 and image.pixelColor(x, y).green() < 90
                   for x in range(image.width()) for y in range(image.height()))
    try:
        for style in ("color", "glass"):                         # egyszínű üvegnél se kerüljön alá csempe
            c.set_icon_style(style)
            center.clear()
            assert red() == 0
            center.add("Üzenet", "")
            one = red()
            center.unseen = 28
            center.changed.emit()
            assert red() > one > 60
    finally:
        c.set_icon_style(before)
        button.deleteLater()


def test_fejlec_ikonjai(ctrl_home):
    from kapocs.common import HEADER_BUTTON, HEADER_ICON
    home, _app = ctrl_home
    buttons = [home.notice_btn, home.turbo_btn, home.edit_btn, *(b for b, _name in home._hdr_icons)]
    assert {(b.width(), b.iconSize().width()) for b in buttons} == {(HEADER_BUTTON, HEADER_ICON)}
    assert home.host.text() == "Created by Pezo"
