"""A fájlkezelő útvonalsávja: keretes gombok, kattintásra ugrás."""
from PyQt6.QtWidgets import QLineEdit, QPushButton

from kapocs.fajlkezelo import PathBreadcrumbBar


def test_utvonal_keretes_gombokbol(app):
    bar = PathBreadcrumbBar(QLineEdit())
    went = []
    bar.path_clicked.connect(went.append)
    bar.set_path("/run/media/pezo/Zene & Film")
    buttons = bar._inner.findChildren(QPushButton)
    assert [b.text() for b in buttons] == ["/", "run", "media", "pezo", "Zene && Film"]    # a && egy & jelet rajzol
    assert all("border: 1px solid" in b.styleSheet() for b in buttons)
    assert "font-weight: 600" in buttons[-1].styleSheet() and "font-weight: 400" in buttons[0].styleSheet()
    buttons[2].click()
    buttons[-1].click()
    assert went == ["/run/media", "/run/media/pezo/Zene & Film"]
    bar.deleteLater()
