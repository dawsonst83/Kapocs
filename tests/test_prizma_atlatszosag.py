"""Az asztali üveg fedésének ellenőrzése ténylegesen kirajzolt képpontokon."""
from types import SimpleNamespace

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QVBoxLayout

from kapocs import common as c
from kapocs.ablak import GlassSidebar
from kapocs.atvitel_stilus import panel, _GLASS
from kapocs.desktop.kompakt_kartyak import DesktopHeaderGlass
from kapocs.kezdolap_elemek import GlassFrame, home_style


def test_prizma_savok(app):
    saved = c.is_dark(), c.glass_clear(), c.desktop_prism(), c.crystal().copy(), _GLASS["on"]
    try:
        c.set_desktop_prism(True)
        _GLASS["on"] = True
        side = GlassSidebar()
        QVBoxLayout(side)
        side.set_glass(True)
        head = DesktopHeaderGlass(SimpleNamespace(opt=lambda key, default: True))
        root = QFrame()
        root.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        root.resize(200, 120)
        frame = GlassFrame(root)
        frame.resize(200, 120)
        frame.setObjectName("desktopPageFrame")
        child = QFrame(frame)
        child.setGeometry(20, 20, 160, 80)
        for widget in (side, head, root):
            widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            widget.resize(200, 120)
        for dark in (False, True):
            c.set_dark(dark)
            for value in (0, 65, 70, 80, 90, 100, 50):
                c.set_glass_clear(value)
                c.set_crystal(.26, False, c.prism_stops()[1][1], framed=True)
                frame.setStyleSheet(home_style(True).replace("#hcard", "#desktopPageFrame"))
                panel(child)
                expected = round(255 * (100 - value) / 100)
                for widget in (side, head, root):
                    image = widget.grab().toImage()
                    alpha = image.pixelColor(image.width() // 2, image.height() // 2).alpha()
                    assert abs(alpha - expected) <= 1, (type(widget), value, alpha, expected)
    finally:
        dark, clear, prism, crystal, glass = saved
        c.set_dark(dark)
        c.set_glass_clear(clear)
        c.set_desktop_prism(prism)
        c.set_crystal(**crystal)
        _GLASS["on"] = glass
