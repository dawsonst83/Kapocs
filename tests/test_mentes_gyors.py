"""A Beállítások mentése változatlan kinézetnél nem öltözteti át az egész programot, témaváltáskor viszont igen."""
import pytest


@pytest.fixture
def look(shared_ctrl, app, monkeypatch):
    """A vezérlő, ismert (világos) rendszertémával, és hogy az apply_look mit állított át az egész programon."""
    ctrl, calls = shared_ctrl, []
    st, before = ctrl.settings, {key: ctrl.settings.value(key) for key in ctrl.settings.allKeys()}
    ctrl.test_system_dark = False
    monkeypatch.setattr(ctrl, "_system_scheme", lambda: ctrl.test_system_dark, raising=False)
    for name in ("setStyle", "setPalette", "setStyleSheet"):
        real = getattr(app, name)
        monkeypatch.setattr(app, name, lambda *a, _n=name, _r=real: (calls.append(_n), _r(*a))[1], raising=False)

    def run():
        calls.clear()
        ctrl.apply_look()
        app.processEvents()
        return list(calls)
    run()
    yield ctrl, st, run
    for key in st.allKeys():
        if key not in before:
            st.remove(key)
    for key, value in before.items():
        st.setValue(key, value)
    monkeypatch.undo()
    ctrl.apply_look()


def test_valtozatlan_kinezetnel_nem_oltoztet_at(look):
    from kapocs.common import is_dark
    ctrl, st, run = look
    st.setValue("look/mode", "dark")                             # világos rendszeren sötét Kapocs: ez volt a leglassabb
    assert "setStyle" in run() and ctrl._forced and is_dark()
    assert run() == [] and run() == [] and ctrl._forced and is_dark()


def test_az_effektek_mentese_nem_oltoztet_at(look):
    ctrl, st, run = look
    st.setValue("look/mode", "dark")
    run()
    for key, value in {"glass/slide_style": "polar", "glass/slide_color": "rainbow", "glass/slide_web": False, "glass/effect": "Homokvihar",
                       "glass/speed": "0.5", "glass/sand_seconds": 90, "glass/classic_intro": True, "ui/motion": 50}.items():
        st.setValue(key, value)
        assert run() == [], key


def test_a_fajlbol_olvasott_logikai_ertek_ugyanaz(look):
    _ctrl, st, run = look
    st.setValue("extra/dynamic", "true")
    run()
    st.setValue("extra/dynamic", True)
    assert run() == []
    st.setValue("extra/dynamic", False)
    assert "setStyleSheet" in run()


def test_a_temavaltas_mindig_vegigfut(look):
    from kapocs.common import is_dark
    ctrl, st, run = look
    for mode, dark, forced in (("dark", True, True), ("light", False, False), ("dark", True, True), ("system", False, False), ("dark", True, True)):
        st.setValue("look/mode", mode)
        assert "setStyleSheet" in run() and (is_dark(), ctrl._forced) == (dark, forced), mode
        assert (ctrl.app.palette().window().color().lightness() < 128) == dark or not forced


def test_a_rendszer_temavaltasat_is_koveti(look):
    from kapocs.common import is_dark
    ctrl, st, run = look
    st.setValue("look/mode", "system")
    run()
    ctrl.test_system_dark = True
    assert "setStyleSheet" in run() and is_dark() and not ctrl._forced
    st.setValue("look/mode", "dark")
    run()
    ctrl.test_system_dark = False                                # sötét Kapocs alatt vált világosra a KDE
    assert "setStyle" in run() and is_dark() and ctrl._forced
    assert run() == []


@pytest.mark.parametrize("key, value", [("glass/shade", 71), ("glass/clear", 33), ("glass/icon_style", "color"), ("ui/buttons", 20), ("glass/theme", "Lila")])
def test_mas_kinezetnel_vegigfut(look, key, value):
    _ctrl, st, run = look
    run()
    st.setValue(key, value)
    assert "setStyleSheet" in run() and run() == []


def test_az_elonezet_utan_visszaall_a_stiluslap(look, app):
    ctrl, _st, run = look
    right = app.styleSheet()
    app.setStyleSheet("QPushButton { color: red; }")
    assert "setStyleSheet" in run() and app.styleSheet() == right


def test_ismeretlen_rendszertemanal_a_regi_ut_fut(look):
    ctrl, st, run = look
    st.setValue("look/mode", "light" if ctrl.app.palette().window().color().lightness() < 128 else "dark")
    run()
    ctrl.test_system_dark = None
    run()
    if ctrl._forced:
        assert ctrl._look_state() is None and "setStyle" in run()
