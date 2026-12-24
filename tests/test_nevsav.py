"""Rámutatáskor a név alatt a fájl mérete (nevsav.py)."""
import os

from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent

from kapocs import nevsav
from kapocs.common import human_size
from test_fajlpanelek import folders, page, shot, wait  # noqa: F401
from test_fajluveg import lab  # noqa: F401


def point(view, index):
    """Az egér a felirat közepén."""
    strip = nevsav.layout(view.visualRect(index), view.fontMetrics(), index.data(Qt.ItemDataRole.DecorationRole),
                          view.iconSize().width())[1]
    pos = QPointF(strip.center())
    tag = view.itemDelegate().full_name
    tag.eventFilter(view.viewport(), QMouseEvent(QEvent.Type.MouseMove, pos, view.viewport().mapToGlobal(pos),
                                                 Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                                 Qt.KeyboardModifier.NoModifier))
    return tag, strip


def rest(view, path):
    """Rámutat, és megvárja, míg a címke a helyére csúszik. Ha közben frissül a mappa listája, a címke
    szándékosan eltűnik: ilyenkor újra rámutat."""
    for _ in range(20):
        tag, strip = point(view, view.model().index(path))
        if wait(lambda: not tag.isVisible() or tag.geometry() == tag.target) and tag.isVisible():
            return tag, strip
    raise AssertionError("a címke nem jelent meg tartósan")


def test_meret_a_nev_alatt(lab):  # noqa: F811
    page, view = lab.page, lab.page.icons  # noqa: F811
    long = "nagyon hosszú fájlnév, ami nem fér ki a feliratra sehogyan sem.bin"
    with open(lab.path(long), "wb") as f:
        f.write(b"x" * 3 * 1024 * 1024)
    lab()
    assert wait(lambda: page.model.index(lab.path(long)).isValid() and view.visualRect(page.model.index(lab.path(long))).isValid())
    # rövid név: csak a méret, a nevet nem takarja
    tag, strip = rest(view, lab.path("adat.bin"))
    assert tag.isVisible() and not tag.whole and tag.size == human_size(os.path.getsize(lab.path("adat.bin")))
    shot(page, "80_meret_rovid")
    assert tag.geometry() == tag.target and tag.target.top() > strip.center().y() + view.fontMetrics().height() // 2
    assert view.viewport().rect().contains(tag.target)
    # hosszú név: a teljes név, alatta a méret
    tag, strip = rest(view, lab.path(long))
    assert tag.isVisible() and tag.whole and tag.name == long and tag.size == "3,0 MB"
    shot(page, "81_meret_hosszu")
    assert tag.target.height() > strip.height() and view.viewport().rect().contains(tag.target)
    # mappánál nincs méret
    tag, _ = point(view, page.model.index(lab.path("Projekt")))
    assert not tag.isVisible() and tag.size_column == 1


def test_meret_a_keresesi_talalatoknal(lab):  # noqa: F811
    page, results = lab.page, lab.page.results  # noqa: F811
    model = results.icons.model()
    source = model.sourceModel() if hasattr(model, "sourceModel") else model
    column = results.icons.itemDelegate().full_name.size_column
    assert source.HEADERS[column] == "Méret"
