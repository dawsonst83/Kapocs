"""A választható lapváltási effektek: átfordítás, karusszel, áttekintő, fényél, mélység; színük, kipróbálásuk és a webkártyák."""
import pytest

from test_ferde_feny import win  # noqa: F401  – ugyanaz a főablak, visszaállított beállításokkal

NEW = ("flip", "carousel", "overview", "edge", "depth", "prism", "mirror", "radial", "polar", "focus", "colorfocus", "streaks")


def pixels(slide):
    """Egy kirajzolt képkocka, az élő lapok nélkül."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QImage, QPainter
    image = QImage(slide.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    slide.draw(p)
    p.end()
    return image


@pytest.mark.parametrize("style", NEW)
def test_az_uj_lap_csak_a_vegen_kerul_a_helyere(win, style):  # noqa: F811
    from kapocs.oldalvaltas import EFFECTS, Scene
    win.settings.setValue("glass/slide_style", style)
    win.downloads_btn.click()
    slide, page = win.stack.slide, win.downloads_page
    slide.timer.stop()
    assert type(slide) is EFFECTS[style] and page.y() == 0 and not page.mask().intersects(page.rect())
    frames = []
    for step in range(1, 10):
        slide.frame(slide.seconds * step / 10)
        frames.append(pixels(slide))
        assert page.pos().isNull()                           # a helyéről nem megy el: a weboldal onnan kapja a hátterét
        if isinstance(slide, Scene):
            assert not page.mask().intersects(page.rect())
    assert sum(a != b for a, b in zip(frames, frames[1:])) >= 6      # az áttekintő közben egy kicsit áll
    slide.frame(slide.seconds)
    assert win.stack.slide is None and page.mask().isEmpty() and page.pos().isNull()


@pytest.mark.parametrize("style", NEW)
def test_gyors_valtas_utan_minden_lap_a_helyen(win, style):  # noqa: F811
    win.settings.setValue("glass/slide_style", style)
    for button in (win.downloads_btn, win.clean_btn, win.home_btn, win.downloads_btn):
        button.click()
        win.stack.slide.frame(.3)
    win.select(win.home_index)
    if win.stack.slide is not None:
        win.stack.slide.tick()
    assert win.stack.slide is None
    for n in range(win.stack.count()):
        if n not in win.stack._later:
            page = win.stack.widget(n)
            assert page.mask().isEmpty(), type(page).__name__


def test_iranya_a_bal_sav_sorrendje_szerint(win):  # noqa: F811
    win.settings.setValue("glass/slide_style", "edge")
    win.downloads_btn.click()
    slide = win.stack.slide
    slide.timer.stop()
    slide.frame(.5)
    h = win.stack.height()
    assert slide.way.forward and slide._new().bottom() == h - 1 and 0 < slide._new().top() < h      # lefelé: alulról jön
    win.home_btn.click()
    slide = win.stack.slide
    slide.timer.stop()
    slide.frame(.5)
    assert not slide.way.forward and slide._new().top() == 0 and 0 < slide._new().bottom() < h


def test_a_karusszel_lapjai(win):  # noqa: F811
    from kapocs.oldalvaltas import THUMB, _near
    win.settings.setValue("glass/slide_style", "carousel")
    win.downloads_btn.click()
    way = win.stack.slide.way
    names = [pane.label for pane in way.panes]
    assert names[way.start] == win.home_btn.text_label() and names[way.end] == win.downloads_btn.text_label() and len(names) <= 7
    win.clean_btn.click()
    way = win.stack.slide.way
    seen = {pane.label: pane.pix for pane in way.panes}
    home = win.stack.thumbs[win.home_index]
    assert 0 < home.width() <= THUMB
    assert seen[win.clean_btn.text_label()] is None           # ahol még nem járt, ott az ikon és a név látszik
    win.settings.setValue("glass/slide_style", "sweep")
    win.home_btn.click()
    assert not win.stack.thumbs                               # a többi effekthez nem kellenek a képek
    for count in range(2, 16):
        for start in range(count):
            for end in range(count):
                if start != end:
                    chosen = _near(count, start, end, 6)
                    assert {start, end} <= set(chosen) and chosen == sorted(set(chosen)) and len(chosen) == min(6, count)


def test_valaszthato_szinek(win, monkeypatch):  # noqa: F811
    from kapocs.oldalvaltas import Light, colors
    keys = [key for key, _label, _shades in colors()]
    assert keys[0] == "ice" and "rainbow" in keys
    assert Light().at(.3).getRgb()[:3] == (127, 230, 255)
    rainbow = Light(dict((key, shades) for key, _label, shades in colors())["rainbow"])
    assert rainbow.several and len({rainbow.at(n / 8).name() for n in range(8)}) == 8
    win.settings.setValue("glass/slide_color", "#ff0000")
    looks = {}
    for style in ("sweep", "slide", *NEW):
        for color in ("ice", "#ff0000", "rainbow"):
            win.settings.setValue("glass/slide_style", style)
            win.settings.setValue("glass/slide_color", color)
            win.select(win.home_index)
            win.downloads_btn.click()
            slide = win.stack.slide
            slide.timer.stop()
            slide.frame(slide.seconds * .45)
            looks[style, color] = pixels(slide)
        assert len({looks[style, color].constBits().asstring(looks[style, color].sizeInBytes()) for color in ("ice", "#ff0000", "rainbow")}) == 3, style


@pytest.fixture
def form(win):  # noqa: F811
    win.open_settings("glass")
    yield win.settings_form
    if win.settings_form is not None:
        win.settings_form.reject()


@pytest.mark.parametrize("style", ("sweep", "slide", *NEW))
def test_kiprobalas_oda_vissza_mentes_nelkul(win, form, app, style):  # noqa: F811
    from kapocs.oldalvaltas import EFFECTS, HOLD
    form.slide_style.setCurrentIndex(form.slide_style.findData(style))
    form.slide_color.setCurrentIndex(form.slide_color.findData("rainbow"))
    form.slide_try.click()
    slide, page = win.stack.slide, win.settings_page
    slide.timer.stop()
    assert type(slide) is EFFECTS[style] and slide.sample is not None and slide.light.several
    slide.frame(slide.seconds * .5)
    assert not page.mask().intersects(page.rect()) and not pixels(slide).isNull()
    slide.frame(slide.seconds + HOLD / 2)
    assert win.stack.slide is slide and slide.resting        # a mintalap kicsit áll
    slide.frame(slide.seconds + HOLD)
    back = win.stack.slide
    assert back is not slide and back.sample is None and type(back) is EFFECTS[style]
    back.timer.stop()
    back.frame(back.seconds)
    assert win.stack.slide is None and page.mask().isEmpty() and page.pos().isNull()
    assert win.stack.currentWidget() is page and win.settings.value("glass/slide_style") is None


def test_a_prizmas_effektek_alapszine(form):
    from kapocs.oldalvaltas import EFFECTS, STYLES
    from kapocs.prizmavaltas import SPECTRAL
    assert set(EFFECTS) == {key for key, _label in STYLES} and set(SPECTRAL) <= set(EFFECTS)
    for style, _label in STYLES:
        form.slide_style.setCurrentIndex(form.slide_style.findData(style))
        assert form.slide_color.itemText(0).startswith("Szivárványos" if style in SPECTRAL else "Jégkék") and form.slide_color.itemData(0) == "ice"


def test_a_prizma_szinei_fedesben_az_eredetit_adjak(win):  # noqa: F811
    from PyQt6.QtGui import QColor, QPixmap
    from kapocs.oldalvaltas import Light
    win.settings.setValue("glass/slide_style", "prism")
    win.downloads_btn.click()
    slide = win.stack.slide
    slide.timer.stop()
    pix = QPixmap(slide.size())
    pix.fill(QColor(200, 90, 40))
    parts = [image.pixelColor(5, 5).getRgb()[:3] for image in slide._ghosts(pix)]
    assert [sum(part[n] for part in parts) for n in range(3)] == [200, 90, 40]
    slide.light, slide.split = Light(("#00ff00",) * 3), {}
    assert len(slide._ghosts(pix)) == 3


def test_a_prizmas_kozepen_atfedes_van_sugar_nelkul(win):  # noqa: F811
    from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
    win.settings.setValue("glass/slide_style", "prism")
    win.downloads_btn.click()
    slide = win.stack.slide
    slide.timer.stop()

    def middle(old, new):
        """Az effekt közepe a megadott két lapképpel: milyen fényes a régi, az új és az üres része."""
        for name, color, left in (("old", old, .2), ("new", new, .6)):
            pix = QPixmap(slide.size())
            pix.fill(QColor(0, 0, 0, 0))
            if color:
                p = QPainter(pix)
                p.fillRect(round(slide.width() * left), round(slide.height() * .4), round(slide.width() * .2), round(slide.height() * .2), QColor(color))
                p.end()
            setattr(slide, name, pix)
        slide.split, slide.t = {}, slide.seconds * .5
        image = QImage(slide.size(), QImage.Format.Format_RGB32)
        image.fill(0)                                            # fekete alapon csak a fény látszik
        p = QPainter(image)
        slide.paint(p)
        p.end()
        return [image.pixelColor(round(slide.width() * x), round(slide.height() * .5)).lightness() for x in (.3, .7, .9)]
    assert middle(None, None) == [0, 0, 0]                       # nincs sugár: üres lapok között nem rajzol semmit középre
    old, new, empty = middle("white", "white")
    assert old > 60 and new > 60 and empty == 0                                 # egyszerre látszik a régi és az új lap


def test_elmosodik_majd_az_uj_lap_elesedik_ki(win):  # noqa: F811
    from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
    win.settings.setValue("glass/slide_style", "focus")
    win.downloads_btn.click()
    slide = win.stack.slide
    slide.timer.stop()

    def stripes(color):
        """Sűrű függőleges csíkok: élesen erős a szomszédos képpontok különbsége, elmosva eltűnik."""
        pix = QPixmap(slide.size())
        pix.fill(QColor("black"))
        p = QPainter(pix)
        for x in range(0, slide.width(), 8):
            p.fillRect(x, 0, 4, slide.height(), QColor(color))
        p.end()
        return pix
    slide.old, slide.new, slide.steps = stripes("#ff0000"), stripes("#0000ff"), {}

    def look(k):
        slide.t = slide.seconds * k
        image = QImage(slide.size(), QImage.Format.Format_RGB32)
        image.fill(0)
        p = QPainter(image)
        slide.paint(p)
        p.end()
        y, middle = slide.height() // 2, slide.width() // 2
        row = [image.pixelColor(x, y) for x in range(middle, middle + 64)]
        return max(c.red() for c in row), max(c.blue() for c in row), max(c.lightness() for c in row) - min(c.lightness() for c in row)
    red, blue, sharp = look(0)
    assert red > 240 and blue < 10 and sharp > 110                # a régi, élesen
    red, blue, sharp = look(.5)
    assert red > 15 and blue > 15 and sharp < 12                  # középen mindkettő, teljesen elmosva
    red, blue, sharp = look(1)
    assert red < 10 and blue > 240 and sharp > 110                # az új, élesen
    assert look(.25)[1] < 10 and look(.8)[0] < 10                 # homályosodáskor még csak a régi, élesedéskor már csak az új


@pytest.mark.parametrize("style", ("colorfocus", "streaks"))
def test_szines_elmosodas_es_fenycsikok(win, style):  # noqa: F811
    from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
    win.settings.setValue("glass/slide_style", style)
    win.downloads_btn.click()
    slide = win.stack.slide
    slide.timer.stop()

    def page(top):
        """Egy fehér négyzet a megadott magasságban."""
        pix = QPixmap(slide.size())
        pix.fill(QColor(0, 0, 0, 0))
        p = QPainter(pix)
        p.fillRect(slide.width() // 2 - 30, top, 60, 60, QColor("white"))
        p.end()
        return pix
    first, second = slide.height() // 4, slide.height() * 3 // 5
    slide.old, slide.new, slide.steps, slide.split = page(first), page(second), {}, {}

    def look(k, pix=None):
        slide.t = slide.seconds * k
        image = QImage(slide.size(), QImage.Format.Format_RGB32)
        image.fill(QColor("#204060"))
        p = QPainter(image)
        if pix is None:
            slide.paint(p)
        else:
            p.drawPixmap(0, 0, pix)
        p.end()
        return image
    row = lambda image, top: [image.pixelColor(x, top + 30) for x in range(20, slide.width() - 20)]  # noqa: E731
    assert row(look(0), first) == row(look(0, slide.old), first)          # az elején pontosan a régi, a végén pontosan az új lap
    assert row(look(1), second) == row(look(1, slide.new), second)
    assert row(look(0), second) == row(look(0, slide.old), second) and row(look(1), first) == row(look(1, slide.new), first)
    middle, base = look(.5), QColor("#204060")
    lit = {top: [c for c in row(middle, top) if c.lightness() > base.lightness() + 6] for top in (first, second)}
    assert len(lit[first]) > 60 and len(lit[second]) > 60                  # középen mindkét lap fénye látszik, szélesebben, mint élesen
    if style == "colorfocus":
        early = row(look(.36), first)
        assert any(c.red() > c.blue() + 40 for c in early) and any(c.blue() > c.red() + 90 for c in early)      # két oldalán más szín
        slide.new = QPixmap(slide.size())                                  # fehér weboldal: a szélén sem marad színes csík
        slide.new.fill(QColor("white"))
        slide.old = slide.new
        white = look(.5)
        for x in (24, slide.width() // 2, slide.width() - 24):
            c = white.pixelColor(x, slide.height() // 2)
            assert max(c.red(), c.green(), c.blue()) - min(c.red(), c.green(), c.blue()) < 40, (x, c.name())
    else:
        assert len(lit[first]) > slide.width() * .2
        assert abs(middle.pixelColor(slide.width() // 2, first - 20).lightness() - base.lightness()) < 4        # csak oldalra húzódik, felfelé nem


def test_kiprobalas_kattintasra_vege(win, form):  # noqa: F811
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    form.slide_style.setCurrentIndex(form.slide_style.findData("flip"))
    form.slide_try.click()
    QTest.mouseClick(win.stack, Qt.MouseButton.LeftButton, pos=QPoint(200, 200))
    assert win.stack.slide is None and win.settings_page.mask().isEmpty()


def test_beallitasok_mentese(win, form):  # noqa: F811
    form.slide_style.setCurrentIndex(form.slide_style.findData("slide"))
    assert not form.slide_web.isEnabled()                    # a becsúszásnak a jobb oldalon saját, rövid változata van
    form.slide_style.setCurrentIndex(form.slide_style.findData("overview"))
    assert form.slide_web.isEnabled() and form.slide_web.isChecked()
    form.slide_color.setCurrentIndex(form.slide_color.findData("gold"))
    form.slide_web.setChecked(False)
    form.slide_pages.setChecked(False)
    assert not any(one.isEnabled() for one in (form.slide_style, form.slide_color, form.slide_try, form.slide_web))


@pytest.mark.parametrize("style", ("sweep", *NEW))
def test_webkartyak_valtasa_a_jobb_oldalon(win, app, style):  # noqa: F811
    from PyQt6.QtCore import QPropertyAnimation

    from kapocs.oldalvaltas import EFFECTS
    home, panel = win.home_page, win.web_panel
    ids = [home.add_webcard(f"https://pelda{n}.hu", f"Kártya {n}").data["id"] for n in range(2)]
    try:
        for cid in ids:
            home.dash.show_card(cid)
        win.settings.setValue("glass/slide_style", style)
        win.settings.setValue("glass/slide_pages", False)
        win.downloads_btn.click()
        win.settings.setValue("glass/slide_pages", True)
        panel.selected = ids[0]
        panel.sync()
        app.processEvents()
        panel.choose(panel.choices.findData(ids[1]))
        slide, card = panel.slide, panel.card
        slide.timer.stop()
        assert type(slide) is EFFECTS[style] and card is home.web_cards[ids[1]]
        app.processEvents()
        assert slide.geometry() == panel.effect_area() == card.geometry()
        slide.frame(slide.seconds * .5)
        assert not pixels(slide).isNull()
        panel.choose(panel.choices.findData(ids[0]))         # közben megint váltott
        assert card.mask().isEmpty() and panel.slide is not slide
        panel.slide.timer.stop()
        panel.slide.frame(9)
        assert panel.slide is None and panel.card.mask().isEmpty()
        win.settings.setValue("glass/slide_web", False)
        panel.choose(panel.choices.findData(ids[1]))
        assert isinstance(panel.slide, QPropertyAnimation)
        win.select(win.home_index)
        assert all(home.web_cards[cid].mask().isEmpty() for cid in ids)
    finally:
        for cid in ids:
            home.remove_webcard(cid)
