"""Folyékony üveg – állapotváltás és a letöltési kártyák beállításai."""


def test_liquid_cards(app, tmp_path, monkeypatch):
    from PyQt6.QtCore import QSettings
    from types import SimpleNamespace
    from kapocs import common
    from kapocs.letoltes import Download, DownloadManager, DownloadsPage
    monkeypatch.setitem(common._ICON_STYLE, "value", "liquid")
    settings = QSettings(str(tmp_path / "look.ini"), QSettings.Format.IniFormat)
    mgr = DownloadManager(store=str(tmp_path / "dl.json"), autostart=False)
    item = Download(mgr, url="https://example.org/a", name="a", state="paused", total=100, done=40)
    mgr.items.append(item)
    page = DownloadsPage(SimpleNamespace(settings=settings), mgr)
    try:
        page.show()
        page.glass_toggle.click()
        app.processEvents()
        panel = page.card_glass
        assert panel.isVisible()
        panel.presets.button(2).click()
        panel.cover.setValue(32)
        assert settings.value("downloads/glass/preset", type=int) == 2
        assert settings.value("downloads/glass/cover", type=int) == 32
        card = page.cards_by_id[item.id]
        assert card.fill_width() == round(card.width() * .4)
        assert card.detail.y() > card.title.y()
        assert not card.grab().isNull()
    finally:
        page.close()
        page.deleteLater()


def test_glass_preview(app):
    from PyQt6.QtGui import QImage, QColor
    from kapocs.elokep import glass_preview
    for w, h in ((80, 120), (160, 90)):
        img = QImage(w, h, QImage.Format.Format_RGB32)
        img.fill(QColor("#234566"))
        photo = glass_preview(img)
        video = glass_preview(img, video=True)
        assert photo.width() == 256 and photo.height() == 160
        assert photo.pixelColor(0, 0).alpha() == 0
        assert video.pixelColor(128, 80).lightness() > photo.pixelColor(128, 80).lightness()
