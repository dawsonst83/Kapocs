"""A megjelenítés és az előnézet állapotváltásai."""
from types import SimpleNamespace
import pytest
from PyQt6.QtCore import QSettings
from kapocs import felulet


def test_settings(tmp_path, monkeypatch):
    st = QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(felulet, "VALUES", felulet.VALUES.copy())
    st.setValue("ui/buttons", 90)
    st.setValue("ui/bars", 100)
    st.setValue("ui/motion", 200)
    st.setValue("ui/cards", "invalid")
    felulet.load(st)
    assert felulet.alpha("buttons", 76) == 25
    assert felulet.alpha("bars", 128) == 0
    assert felulet.alpha("cards", 64) == 64
    assert felulet.duration(160) == 80


def test_download_states(app, monkeypatch):
    from kapocs import common
    from kapocs.letoltes import Download, DownloadCard
    from kapocs.letoltes_uveg import progress_color
    monkeypatch.setitem(common._ICON_STYLE, "value", "liquid")
    item = Download(None, url="https://example.org/a.zip")
    item.name, item.state, item.done, item.total = "a.zip", "running", 72, 100
    card = DownloadCard(SimpleNamespace(ctrl=None), item)
    card.resize(805, 90)
    card.show()
    try:
        for state, expected in (("running", "#00c65b"), ("paused", "#ff9428"),
                                ("error", "#ed414b"), ("done", None)):
            item.state = state
            card.refresh()
            assert progress_color(card) == expected
            assert not card.grab().isNull()
        item.state = "seeding"
        card._progress_style(True)
        assert progress_color(card) is None
    finally:
        card.close()


def test_preview(app, tmp_path):
    from PyQt6.QtWidgets import QWidget, QLabel
    from kapocs.desktop.elozet import Preview, thumbnail_source
    st = QSettings(str(tmp_path / "preview.ini"), QSettings.Format.IniFormat)
    owner = QWidget()
    owner.window = owner
    owner.ctrl = SimpleNamespace(locked=False, settings=st)
    tab = QLabel("Web", owner)
    tab.is_web = True
    owner.web_buttons = {"web:test": tab}
    card = SimpleNamespace(view=QLabel("Minta", owner), private_profile=None, loaded=True, firefox_mode=False)
    owner.home_page = SimpleNamespace(web_cards={"test": card})
    preview = Preview(owner)
    assert preview.show(tab)
    assert not preview.popup.pixmap().isNull()
    owner.ctrl.locked = True
    assert not preview.show(tab) and preview.popup is None
    owner.ctrl.locked = False
    card.private_profile = object()
    assert not preview.show(tab)
    with pytest.raises(ValueError):
        thumbnail_source('";', 0, 0)
    uid = "55ac5878-e6f3-4111-9817-8215100e322b"
    assert uid in thumbnail_source(uid, 12, 38)


@pytest.mark.parametrize("width", (1, 32, 580, 1920))
def test_shine_band(width):
    from kapocs.letoltes_uveg import shine_band
    first, radius = shine_band(width, 0)
    last, _ = shine_band(width, 1)
    assert first + radius == 0
    assert last - radius == width
    assert abs(shine_band(width, .5)[0] - width / 2) <= .5
