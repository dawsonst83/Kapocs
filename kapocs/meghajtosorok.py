"""A mappafák fölött (a panel alján nyíló fióknál mellettük) az összes meghajtó: egy kattintás megnyitja, és alatta
már az ő mappái látszanak."""
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import QFrame, QSizePolicy, QTreeWidget, QTreeWidgetItem

from .meghajtok import drive_icon_for
from .nyelv import tr


class DriveRows(QTreeWidget):
    """Meghajtónként egy sor, a panelben megnyitott kijelölve. Mappafa-szerű, így a mappák stílusát kapja."""
    LEAST = 3                                                # kevés helyen is ennyi sor látszik, a többihez görgetni kell

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page, self.sig = page, None
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setUniformRowHeights(True)
        self.setIconSize(QSize(18, 18))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.viewport().setProperty("kapocsFileItems", True)
        self.itemClicked.connect(self._clicked)

    def refresh(self):
        """Nyitáskor és meghajtó csatolásakor, leválasztásakor; változás nélkül a sorok maradnak."""
        picker = getattr(self.page.main, "drive_picker", None)
        if picker is None or getattr(self.page.ctrl, "window", None) is None:      # az oldal még épül
            return
        drives = picker.drives()
        sig = [(d.key, d.label, d.path, d.usable) for d in drives]
        if sig != self.sig:
            self.sig = sig
            self.clear()
            for drive in drives:
                row = QTreeWidgetItem(self, [tr(drive.label)])
                row.setIcon(0, drive_icon_for(drive))
                row.setToolTip(0, drive.describe())
                row.setData(0, Qt.ItemDataRole.UserRole, drive)
            self.updateGeometry()
        self.mark()

    def mark(self):
        """A panelben megnyitott meghajtó sora van kijelölve; mappaként megnyitott helynél egyik sem."""
        key = self.page.drive.key if self.page.drive is not None else None
        row = next((r for r in map(self.topLevelItem, range(self.topLevelItemCount()))
                    if r.data(0, Qt.ItemDataRole.UserRole).key == key), None)
        self.setCurrentItem(row)
        if row is None:
            self.clearSelection()
        else:
            self.scrollToItem(row)

    def _clicked(self, row, _column):
        self.page.activate()                                 # a saját paneljében nyílik meg
        self.page.main.drive_picker.choose(row.data(0, Qt.ItemDataRole.UserRole))
        self.mark()                                          # ami még csak csatolódik, az ne látsszon megnyitottnak

    def high(self, rows) -> int:
        return rows * max(1, self.sizeHintForRow(0)) + 2 * self.frameWidth() + 6

    def sizeHint(self):
        return QSize(120, self.high(self.topLevelItemCount()))

    def minimumSizeHint(self):
        return QSize(60, self.high(1))

    def cap(self, room):
        """A mappáknak is maradjon hely: legfeljebb a hely fele."""
        self.setMaximumHeight(max(self.high(self.LEAST), room // 2))
