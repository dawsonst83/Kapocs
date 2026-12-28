"""Ferde fény: a bal oldali lapváltásnál a fény mögött már az új lap él, előtte még a régi képe látszik."""
import pytest


@pytest.fixture
def win(shared_ctrl, app):
    win = shared_ctrl.window
    keys = ("glass/reduced", "glass/slide_pages", "glass/slide_style", "glass/slide_color", "glass/slide_web")
    before = {key: win.settings.value(key) for key in keys}
    start = win.stack.currentIndex()
    win.settings.setValue("glass/reduced", False)
    win.settings.setValue("glass/slide_pages", True)
    for key in keys[2:]:
        win.settings.remove(key)
    win.show()
    win.select(win.home_index)
    app.processEvents()
    yield win
    if getattr(win.stack, "slide", None) is not None:
        win.stack.slide.stop()
    for key, value in before.items():
        win.settings.remove(key) if value is None else win.settings.setValue(key, value)
    win.select(start)


@pytest.fixture
def sweep(win):
    win.settings.setValue("glass/slide_style", "sweep")


def test_a_feny_mogott_az_uj_lap_latszik(win, sweep):
    from PyQt6.QtCore import QPoint

    from kapocs.oldalvaltas import SLANT, SWEEP_SECONDS, Sweep
    win.downloads_btn.click()
    slide, page = win.stack.slide, win.downloads_page
    slide.timer.stop()
    assert type(slide) is Sweep and page.y() == 0
    slide.frame(0)
    assert not page.mask().isEmpty()                      # üres maszknál az egész lap rögtön látszana
    assert not page.mask().intersects(page.rect())
    w, h = win.stack.width(), win.stack.height()
    seen = []
    for step in range(1, 10):
        slide.frame(SWEEP_SECONDS * step / 10)
        for y in (2, h // 2, h - 3):
            edge = slide.front - y * SLANT
            for x in range(3, w, 40):
                if abs(x - edge) > 4:
                    assert page.mask().contains(QPoint(x, y)) is (x < edge), (step, x, y, edge)
        seen.append(slide.front)
        assert not slide.grab().isNull()
    assert seen == sorted(seen) and seen[0] > 0 and seen[-1] < w + h * SLANT
    slide.frame(SWEEP_SECONDS)
    assert win.stack.slide is None and page.mask().isEmpty()


def test_gyors_valtas_es_kikapcsolas_utan_nem_marad_takaras(win, sweep):
    from kapocs.oldalvaltas import EFFECTS, Slide, Sweep
    win.downloads_btn.click()
    win.stack.slide.frame(.4)
    win.clean_btn.click()
    assert win.downloads_page.mask().isEmpty() and type(win.stack.slide) is Sweep
    win.stack.slide.frame(.4)
    win.select(win.home_index)                            # nem a bal sávról, például billentyűvel
    assert win.stack.slide is None
    assert win.clean_page.mask().isEmpty() and win.home_page.mask().isEmpty()
    win.settings.setValue("glass/slide_style", "slide")
    win.downloads_btn.click()
    assert type(win.stack.slide) is Slide and win.downloads_page.mask().isEmpty()
    win.stack.slide.stop()
    win.settings.setValue("glass/slide_style", "ismeretlen")
    win.clean_btn.click()
    assert type(win.stack.slide) is EFFECTS["prism"]      # ismeretlen helyett az alapértelmezett
    win.settings.setValue("glass/slide_pages", False)
    win.home_btn.click()
    assert win.stack.slide is None and win.clean_page.mask().isEmpty()


def test_a_meg_nem_latszo_reszre_kattintva_rogton_kesz(win, sweep, app):
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    win.downloads_btn.click()
    slide = win.stack.slide
    slide.timer.stop()
    slide.frame(.2)
    spot = QPoint(win.stack.width() - 8, win.stack.height() // 2)
    assert win.stack.childAt(spot) is None
    QTest.mouseClick(win.stack, Qt.MouseButton.LeftButton, pos=spot)
    assert win.stack.slide is None and win.downloads_page.mask().isEmpty()


def test_az_animaciok_sebessege_a_fenyre_is_hat(win, monkeypatch):
    from kapocs import felulet
    from kapocs.oldalvaltas import SWEEP_SECONDS
    assert SWEEP_SECONDS == 1.5
    win.downloads_btn.click()
    slide = win.stack.slide
    slide.timer.stop()
    monkeypatch.setattr(slide, "elapsed", type("Ora", (), {"elapsed": lambda self: 800})())
    monkeypatch.setitem(felulet.VALUES, "motion", 100)
    slide.tick()
    assert win.stack.slide is slide and abs(slide.t - .8) < 1e-6
    monkeypatch.setitem(felulet.VALUES, "motion", 200)
    slide.tick()
    assert win.stack.slide is None


def test_beallitas_valaszto(win, shared_ctrl):
    from PyQt6.QtCore import QSettings

    from kapocs.mappavaltas import files_style
    from kapocs.oldalvaltas import STYLES, slide_style
    st = QSettings("kapocs-teszt", "lapvaltas")
    st.clear()
    assert slide_style(st) == "prism" and files_style(st) == "prism"      # alapból mindkettő a Színszóródás
    from kapocs.beallitasok import SettingsDialog
    dialog = SettingsDialog(shared_ctrl)
    try:
        box = dialog.slide_style
        assert [box.itemData(i) for i in range(box.count())] == [key for key, _ in STYLES]
        assert box.currentData() == "prism" and box.isEnabled()
        assert dialog.slide_color.itemText(0) == "Szivárványos (alap)"
        dialog.slide_pages.setChecked(False)
        assert not box.isEnabled()
    finally:
        dialog.deleteLater()
