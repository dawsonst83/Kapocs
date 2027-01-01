"""Az áttetsző ikonok és a stílusváltás ellenőrzése."""


def test_pasztell_ikonok(app):
    from kapocs import common
    from kapocs.fajlikonok import document_icon, folder_icon

    previous = common.icon_style()
    try:
        assert common.DEFAULT_ICON_STYLE == "pastel"
        common.set_icon_style("pastel")
        folder = folder_icon()
        assert folder_icon(name="Zene").cacheKey() != folder.cacheKey()
        for icon in (folder, document_icon("pdf"), common.mac_tile_icon("house")):
            image = icon.pixmap(96, 96).toImage()
            assert not image.isNull() and image.pixelColor(0, 0).alpha() == 0
            assert 0 < image.pixelColor(image.width() * 3 // 4, image.height() * 3 // 8).alpha() < 150
        home = common.lucide_pixmap("house", 48)
        common.set_icon_style("liquid")
        assert folder_icon().cacheKey() != folder.cacheKey()
        assert common.lucide_pixmap("house", 48).cacheKey() != home.cacheKey()
        common.set_icon_style("pastel")
        assert common.lucide_pixmap("house", 48).cacheKey() == home.cacheKey()
    finally:
        common.set_icon_style(previous)


def test_kozos_mappak(app):
    from kapocs import common
    from kapocs.fajlikonok import document_icon, folder_icon

    previous = common.icon_style()
    try:
        folders, docs, buttons = {}, set(), set()
        for style in common.PASTEL_STYLES:
            common.set_icon_style(style)
            folders[style] = tuple(folder_icon(name=n).cacheKey() for n in ("", "Zene", "Lakat", "src", "Letöltések"))
            docs.add(document_icon("pdf").cacheKey())
            buttons.add(common.mac_tile_icon("house").cacheKey())
        assert folders["pastel"] == folders["crystal"] == folders["midnight"]
        assert folders["porcelain"] != folders["pastel"]
        assert folders["porcelain_glass"] == folders["pastel"]
        assert len(docs) == len(buttons) == len(common.PASTEL_STYLES)
    finally:
        common.set_icon_style(previous)


def test_ikonvalaszto_mentes(app, tmp_path):
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QComboBox
    from kapocs import common, extra_uveg

    path = str(tmp_path / "stilus.ini")
    st = QSettings(path, QSettings.Format.IniFormat)
    lab = extra_uveg.GlassLab(st)
    combo = QComboBox()
    for key, label in common.ICON_STYLES:
        combo.addItem(label, key)
    lab.add_icon_picker(combo)
    try:
        assert lab.view is None
        for i, (key, _) in enumerate(common.ICON_STYLES):
            old = st.value(common.ICON_STYLE_KEY)
            combo.setCurrentIndex(i)
            assert st.value(common.ICON_STYLE_KEY) == old
            lab.save()
            st.sync()
            assert QSettings(path, QSettings.Format.IniFormat).value(common.ICON_STYLE_KEY) == key
        assert not st.contains(extra_uveg.KEY)
    finally:
        lab.deleteLater()
