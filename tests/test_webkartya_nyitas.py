"""A webkártya egy lépésben nyílik meg a jobb oldalon: közben a bal lap se fele, se teljes szélességű ne legyen."""
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize("honnan", ("nyitott lap mellé", "Kezdőlapról"))
def test_webkartya_egy_lepesben_nyilik(app, honnan):
    from PyQt6.QtWidgets import QFrame, QHBoxLayout, QWidget

    from kapocs.common import GAP
    from kapocs.webpanel import WebPanel, split_line
    widths = []

    class Lap(QFrame):
        def resizeEvent(self, event):
            widths.append(event.size().width())

    central = QWidget()
    central.resize(3440, 1440)
    outer = QHBoxLayout(central)
    outer.setContentsMargins(58, 0, 0, 0)
    row = QHBoxLayout()
    row.setSpacing(0)
    outer.addLayout(row)
    page, panel, space = Lap(), QFrame(), QWidget()
    for part in (page, panel, space):
        row.addWidget(part, 0 if part is space else 1)
    beside = honnan == "nyitott lap mellé"
    row.setContentsMargins(4 if beside else 0, 0, 0, GAP if beside else 0)
    space.setFixedWidth(1892)                                # a megnyitott programok helye
    space.setVisible(beside)
    panel.hide()
    panel.owner = SimpleNamespace(central=central, desktop_content_row=row, desktop_page_frame=page,
                                  desktop_right_space=space, desktop_page_margins=(4, 0, GAP, GAP))
    central.show()
    app.processEvents()
    widths.clear()
    WebPanel._apply_split_ratio(panel, SimpleNamespace(data={"panel_pct": 55}), show=True)
    app.processEvents()
    target = split_line(3440, 55) - 62
    assert page.width() == target and panel.isVisible() and not space.isVisible()
    assert panel.geometry().getRect()[::2] == (62 + target, 3440 - GAP - 62 - target)
    assert set(widths) <= {target}                           # nem volt közbenső szélesség
    central.close()
