"""Effekt a Meghajtók böngészésekor: mappák, meghajtók és a Meghajtók lap között, saját effekttel és színnel."""
import os

import pytest

from test_ferde_feny import win  # noqa: F401  – ugyanaz a főablak, visszaállított beállításokkal

STYLES = ("prism", "sweep", "flip", "carousel", "overview", "edge", "depth", "mirror", "radial", "polar", "focus", "colorfocus", "streaks")


@pytest.fixture
def files(win, app, tmp_path):  # noqa: F811
    from kapocs.fajlkezelo import Drive
    from kapocs.mappavaltas import COLOR_KEY, STYLE_KEY
    page, before = win.files_page, {key: win.settings.value(key) for key in (STYLE_KEY, COLOR_KEY)}
    here, history, future = page.drive, page.history[:], page.future[:]
    folder = page.current()
    for name in ("egy/bent", "ketto"):
        (tmp_path / "a" / name).mkdir(parents=True)
    (tmp_path / "b").mkdir()
    page.one, page.other = Drive("proba-a", str(tmp_path / "a"), "Első"), Drive("proba-b", str(tmp_path / "b"), "Másik")
    win.settings.setValue(STYLE_KEY, "focus")
    win.settings.remove(COLOR_KEY)
    win.stack.setCurrentIndex(win.files_index)
    page.drive_picker.dismiss()
    page.open_drive(page.one)
    app.processEvents()
    if page.slide is not None:
        page.slide.stop()
    yield page
    if page.slide is not None:
        page.slide.stop()
    page._left = None
    page.drive_picker.dismiss()
    if here is not None:
        page.open_drive(here, folder)
    if page.slide is not None:
        page.slide.stop()
    page.drive, page.history, page.future = here, history, future
    for key, value in before.items():
        win.settings.remove(key) if value is None else win.settings.setValue(key, value)


def rest(page):
    """Nyugalomban van: minden a helyén, semmi nincs eltakarva."""
    return page.slide is None and page._left is None and page.frame.mask().isEmpty() and page.drive_picker.mask().isEmpty()


@pytest.mark.parametrize("style", STYLES)
def test_mappavaltaskor_a_valasztott_effekt_fut_a_fajlok_helyen(win, files, style):  # noqa: F811
    from kapocs.mappavaltas import PACE, STYLE_KEY
    from kapocs.oldalvaltas import EFFECTS
    win.settings.setValue(STYLE_KEY, style)
    place = files.frame.geometry()
    files.go(files.one.path + "/egy")
    slide = files.slide
    slide.timer.stop()
    assert type(slide) is EFFECTS[style] and slide.way.pace == PACE > 1 and slide.way.forward
    assert slide.geometry() == files.effect_area() and getattr(win.stack, "slide", None) is None
    assert not files.frame.mask().intersects(files.frame.rect())
    for step in (.2, .5, .8):
        slide.frame(slide.seconds * step)
        assert not slide.grab().isNull() and files.frame.geometry() == place
    slide.frame(slide.seconds)
    assert rest(files) and files.frame.geometry() == place and files.views.mask().isEmpty()
    assert os.path.basename(files.current()) == "egy"


def test_kikapcsolva_es_csokkentett_mozgasnal_nem_fut(win, files):  # noqa: F811
    from kapocs.mappavaltas import NONE, STYLE_KEY, files_style
    win.settings.setValue(STYLE_KEY, NONE)
    files.go(files.one.path + "/egy")
    assert rest(files)
    files.back()
    assert rest(files)
    for value in ("", "ismeretlen", "slide"):
        win.settings.setValue(STYLE_KEY, value)
        assert files_style(win.settings) == "prism"
    win.settings.remove(STYLE_KEY)
    assert files_style(win.settings) == files.effect_style() == "prism"      # alapból ugyanaz, mint a lapoknál
    win.settings.setValue(STYLE_KEY, "focus")
    win.settings.setValue("glass/reduced", True)
    files.go(files.one.path + "/egy")
    assert rest(files)


def test_az_irany_a_mappakat_koveti(files):
    def way():
        files.slide.timer.stop()
        return files.slide.way.forward
    files.go(files.one.path + "/egy/bent")
    assert way()
    files.up()
    assert not way()
    files.back()                                             # vissza oda, ahonnan felment: kifelé visz, bár a mappa beljebb van
    assert not way()
    files.forward()
    assert way()
    files.go(files.one.path + "/ketto")
    assert way() and files.slide.way.panes[1].label == "ketto"
    files.open_drive(files.other)
    assert way() and files.slide.way.panes[1].label == "Másik"


def test_ugyanaz_a_mappa_es_a_frissites_nem_indit_effektet(files):
    files.go(files.one.path)
    assert rest(files)
    files.refresh()
    assert rest(files)
    files.go(files.one.path + "/nincs-ilyen")
    assert rest(files)


def test_a_meghajtok_lap_is_az_effekttel_nyilik_es_csukodik(win, files):  # noqa: F811
    picker = files.drive_picker
    picker.toggle()
    slide = files.slide
    slide.timer.stop()
    assert picker.isVisible() and not slide.way.forward and not picker.mask().intersects(picker.rect())
    slide.frame(slide.seconds)
    assert rest(files) and picker.isVisible()
    picker.toggle()
    slide = files.slide
    slide.timer.stop()
    assert not picker.isVisible() and slide.way.forward
    slide.frame(slide.seconds)
    assert rest(files) and files.views.mask().isEmpty()


def test_a_listarol_valasztott_meghajto_a_lista_kepebol_indul(win, files, monkeypatch):  # noqa: F811
    picker = files.drive_picker
    picker.open(effect=False)
    assert rest(files)
    monkeypatch.setattr(win, "open_any_drive", lambda drive: files.open_drive(drive))
    picker.choose(files.other)
    assert files.slide is not None and files.slide.way.forward and files.slide.way.panes[0].label == "Meghajtók" and files._left is None
    files.slide.stop()
    picker.open(effect=False)
    monkeypatch.setattr(win, "open_any_drive", lambda drive: None)       # nem nyílt meg: a képe nem marad a következő váltásra
    picker.choose(files.one)
    assert rest(files)


def test_mas_oldalrol_jovet_csak_a_lapvaltas_effektje_fut(win, files):  # noqa: F811
    win.home_btn.click()
    win.stack.slide.stop()
    win.drives_btn.click()
    assert win.stack.slide is not None and files.drive_picker.isVisible()
    assert rest(files)


def test_kozben_kattintva_rogton_a_fajloke_a_kattintas(win, files, app):  # noqa: F811
    from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication
    files.go(files.one.path + "/egy")
    files.slide.timer.stop()
    got = []
    target = files.views.currentWidget().viewport()
    spot = target.mapTo(files, QPoint(target.width() - 12, target.height() // 2))

    class Seen(QObject):
        def eventFilter(self, _watched, event):
            if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
                got.append(event.type())
            return False
    seen = Seen()
    target.installEventFilter(seen)
    press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(spot), QPointF(files.mapToGlobal(spot)), Qt.MouseButton.LeftButton,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(files, press)
    target.removeEventFilter(seen)
    assert rest(files) and got == [QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease]


def test_a_fajlok_folott_lebego_ablakra_kattintva_egyszer_kattint(files):
    """Az előnézetre kattintva a mozdulat a FilesPage-hez is továbbjut: nem szabad még egyszer elküldeni."""
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QWidget
    got = []

    class Floating(QWidget):
        def mousePressEvent(self, event):
            got.append(event.button())
            event.ignore()
    area = files.effect_area()
    files.go(files.one.path + "/egy")
    files.slide.timer.stop()
    top = Floating(files)
    top.setGeometry(area.center().x() - 40, area.center().y() - 40, 80, 80)
    top.show()
    try:
        QTest.mouseClick(top, Qt.MouseButton.LeftButton, pos=QPoint(40, 40))
        assert got == [Qt.MouseButton.LeftButton] and files.slide is not None    # az effekt közben nyugodtan fut tovább
    finally:
        top.setParent(None)
        top.deleteLater()


def test_a_lassan_betoltodo_mappat_ujra_lefenykepezi(files):
    files.go(files.one.path + "/egy")
    slide = files.slide
    slide.timer.stop()
    shots = slide.shots
    slide.frame(.3)
    first = slide.shots
    files.effect_news()                                      # elkészült egy előkép
    slide.frame(.6)
    assert slide.shots == first + 1 > shots
    slide.frame(.7)
    slide.frame(.95)
    assert slide.shots == first + 1                          # semmi nem változott: nem kell új kép


def test_a_beallitasokban_egy_effekt_es_egy_szin_valaszthato(win, files):  # noqa: F811
    from kapocs.mappavaltas import CHOICES, COLOR_KEY, STYLE_KEY, files_light
    if files.slide is not None:
        files.slide.stop()
    win.gear_btn.click()
    form = win.settings_form
    try:
        assert [form.files_style.itemData(n) for n in range(form.files_style.count())] == [key for key, _title in CHOICES] == ["none", *STYLES]
        assert form.files_style.currentData() == "focus"
        form.files_style.setCurrentIndex(0)
        assert not form.files_color.isEnabled() and not form.files_try.isEnabled()
        form.files_style.setCurrentIndex(form.files_style.findData("prism"))
        assert form.files_color.isEnabled() and form.files_color.itemText(0) == "Szivárványos (alap)"
        form.files_style.setCurrentIndex(form.files_style.findData("streaks"))
        assert form.files_color.itemText(0) == "Jégkék (alap)"
        form.files_color.setCurrentIndex(3)
        if win.stack.slide is not None:
            win.stack.slide.stop()
        form.files_try.click()
        assert win.stack.slide is not None and win.settings.value(STYLE_KEY) == "focus"      # a próba nem ment
        win.stack.slide.way.after = None
        win.stack.slide.stop()
        shade = form.files_color.currentData()
        form.save()
        assert win.settings.value(STYLE_KEY) == "streaks" and win.settings.value(COLOR_KEY) == shade and files_light(win.settings).tones
    finally:
        if win.settings_form is not None:
            win.settings_form.reject()


def test_a_mentes_nem_oltozteti_at_a_programot():
    from kapocs.main import Controller
    from kapocs.mappavaltas import COLOR_KEY, STYLE_KEY
    assert STYLE_KEY.startswith(Controller.EFFECT_KEYS) and COLOR_KEY.startswith(Controller.EFFECT_KEYS)
