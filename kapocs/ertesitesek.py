"""Értesítési központ: a legutóbbi értesítések listája és a Ne zavarjanak mód.

A lista csak a memóriában él: üzenetek részletei is lehetnek benne, ezért kilépéskor elvész,
lemezre nem kerül. Ne zavarjanak módban semmi nem ugrik fel, de a listában minden megmarad.
"""
from collections import deque
from datetime import datetime

from PyQt6.QtCore import QObject, QPoint, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen
from PyQt6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton,
                             QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from .common import HEADER_BUTTON, HEADER_ICON, glass_color, header_icon, on_dark
from .turbo import is_turbo

DND_KEY = "notices/dnd"
WITH_TURBO_KEY = "notices/with_turbo"
KEEP = 100
WIDTH = 360


class NoticeCenter(QObject):
    changed = pyqtSignal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.items = deque(maxlen=KEEP)          # a legújabb elöl
        self.unseen = 0
        self.turbo_status = lambda: None         # a Túrbó gomb állapota; a főablak köti be

    @property
    def dnd(self) -> bool:
        return self.settings.value(DND_KEY, False, type=bool)

    @property
    def with_turbo(self) -> bool:
        return self.settings.value(WITH_TURBO_KEY, False, type=bool)

    @property
    def quiet(self) -> bool:
        """Most hallgatni kell-e."""
        return self.dnd or (self.with_turbo and is_turbo(self.turbo_status()))

    def set_dnd(self, on):
        self.settings.setValue(DND_KEY, bool(on))
        self.changed.emit()

    def set_with_turbo(self, on):
        self.settings.setValue(WITH_TURBO_KEY, bool(on))
        self.changed.emit()

    def add(self, title, body, icon=None, action=None) -> bool:
        """Felveszi a listába. Igaz: fel is ugorhat az értesítés."""
        self.items.appendleft(dict(when=datetime.now(), title=str(title), body=str(body or ""),
                                   icon=icon, action=action))
        self.unseen += 1
        self.changed.emit()
        return not self.quiet

    def seen(self):
        if self.unseen:
            self.unseen = 0
            self.changed.emit()

    def clear(self):
        self.items.clear()
        self.unseen = 0
        self.changed.emit()


def _glass_menu(menu, box, view, hint):
    """Az értesítések mögött világos weboldalon is maradjon elég kontraszt."""
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    menu.setStyleSheet("QMenu { background: transparent; border: 0; padding: 0; }")
    dark = on_dark()
    ink, muted = ("#f5fbff", "#d0e6f4") if dark else ("#10283e", "#304963")
    tones = ((43, 87, 124), (16, 43, 71), (43, 38, 82)) if dark else (
        (231, 251, 255), (205, 230, 250), (225, 222, 250))
    stops = []
    for pos, rgb in zip(("0", "0.5", "1"), tones):
        c = glass_color(*rgb, 222, dark, least=198)
        stops.append(f"stop:{pos} rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})")
    box.setObjectName("noticeGlass")
    box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    box.setStyleSheet("""
        QWidget#noticeGlass {
            background: qlineargradient(x1:0,y1:0,x2:0.6,y2:1, %s);
            border: 1px solid rgba(146,218,250,195); border-radius: 15px;
            border-top-color: rgba(248,255,255,235);
        }
        #noticeGlass QLabel, #noticeGlass QCheckBox, #noticeGlass QListWidget {
            color: %s; background: transparent;
        }
        #noticeGlass QCheckBox::indicator {
            width: 14px; height: 14px; border-radius: 4px;
            border: 1px solid #78b9d1; background: rgba(36,81,106,135);
        }
        #noticeGlass QCheckBox::indicator:checked {
            background: #00a597; border: 3px solid #b5fff8; width: 10px; height: 10px;
        }
        #noticeGlass QPushButton {
            color: white; border-radius: 9px; border: 1px solid #78cede; padding: 5px 15px;
            background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #317180,stop:1 #123448);
        }
        #noticeGlass QPushButton:hover { background: #246582; }
        #noticeGlass QPushButton:pressed { background: #163d56; }
        #noticeGlass QPushButton:disabled { color: #b7c8ce; background: #465867; }
        #noticeGlass QListWidget { border: none; }
        #noticeGlass QListWidget::item { padding: 3px; border-radius: 7px; }
        #noticeGlass QListWidget::item:hover, #noticeGlass QListWidget::item:selected {
            background: rgba(62,157,221,85); color: %s;
        }
    """ % (", ".join(stops), ink, ink))
    view.viewport().setAutoFillBackground(False)
    hint.setStyleSheet(f"color: {muted}; font-size: 11px;")


class NoticeButton(QToolButton):
    """Harang a fejlécben: kattintásra a lista és a Ne zavarjanak kapcsoló."""

    def __init__(self, center, color, locked=lambda: False, parent=None):
        super().__init__(parent)
        self.center, self.color, self.locked = center, color, locked
        self.setIconSize(QSize(HEADER_ICON, HEADER_ICON))
        self.setFixedSize(HEADER_BUTTON, HEADER_BUTTON)
        self.setCheckable(True)
        self.setAccessibleName("Értesítések")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("QToolButton { border: 0; border-radius: 8px; background: transparent; }"
                           "QToolButton:hover, QToolButton:checked { background: qlineargradient("
                           "x1:0, y1:0, x2:1, y2:1, stop:0 #C4B5FD, stop:1 #8B5CF6); }")
        self.clicked.connect(self._open)
        center.changed.connect(self.sync)
        self.sync()

    def set_color(self, color):
        self.color = color
        self.sync()

    def sync(self):
        quiet = self.center.quiet
        self.setChecked(quiet)
        self.setIcon(header_icon("bell-off" if quiet else "bell", "#FFFFFF" if quiet else self.color, 64))
        count = self.center.unseen
        self.update()
        self.setToolTip(("Ne zavarjanak: az értesítések nem ugranak fel." if quiet else "Értesítések")
                        + (f"\n{count} új" if count else ""))

    def paintEvent(self, event):
        """A szám a gombra kerül, nem az ikonba: így a saját méretében, olvashatóan látszik."""
        super().paintEvent(event)
        count = self.center.unseen
        if not count:
            return
        text = str(count) if count < 100 else "99+"
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setBold(True)
        height = 16
        width = max(height, QFontMetrics(font).horizontalAdvance(text) + 8)
        box = QRectF(self.width() - width - 1, 1, width, height)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255), 1.2))
        p.setBrush(QColor("#D92D3A"))
        p.drawRoundedRect(box.adjusted(0.6, 0.6, -0.6, -0.6), height / 2 - 0.6, height / 2 - 0.6)
        p.setFont(font)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        p.end()

    def _open(self):
        self.sync()                                  # a gomb a mód állapotát mutatja, nem a kattintást
        if self.locked():
            return
        menu = self.build_menu()
        corner = self.mapToGlobal(self.rect().bottomRight())     # jobbra igazítva, hogy ne lógjon ki
        menu.popup(QPoint(corner.x() - menu.sizeHint().width(), corner.y() + 4))
        self.center.seen()

    def build_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.aboutToHide.connect(lambda: QTimer.singleShot(0, menu.deleteLater))
        box = QWidget()
        box.setFixedWidth(WIDTH)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)
        dnd = QCheckBox("Ne zavarjanak")
        dnd.setToolTip("Semmi nem ugrik fel, de itt a listában minden megmarad")
        dnd.setChecked(self.center.dnd)
        dnd.toggled.connect(self.center.set_dnd)
        turbo = QCheckBox("Túrbó közben is hallgasson")
        turbo.setChecked(self.center.with_turbo)
        turbo.toggled.connect(self.center.set_with_turbo)
        lay.addWidget(dnd)
        lay.addWidget(turbo)
        view = QListWidget()
        view.setWordWrap(True)
        view.setIconSize(QSize(20, 20))
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        today = datetime.now().date()
        for entry in self.center.items:
            when = entry["when"]
            stamp = f"{when:%H:%M}" if when.date() == today else f"{when:%m.%d. %H:%M}"
            body = " ".join(entry["body"].split())
            if len(body) > 160:
                body = body[:157] + "…"
            item = QListWidgetItem(f"{stamp}  {entry['title']}" + (f"\n{body}" if body else ""))
            if isinstance(entry["icon"], QIcon):
                item.setIcon(entry["icon"])
            item.setData(Qt.ItemDataRole.UserRole, entry["action"])
            view.addItem(item)

        def chosen(item):
            action = item.data(Qt.ItemDataRole.UserRole)
            menu.close()
            if callable(action):
                QTimer.singleShot(0, action)
        view.itemClicked.connect(chosen)
        view.setFixedHeight(min(340, 12 + 40 * max(1, len(self.center.items))))
        lay.addWidget(view)
        empty = QLabel("Még nem volt értesítés.")
        empty.setVisible(not self.center.items)
        view.setVisible(bool(self.center.items))
        lay.addWidget(empty)
        row = QHBoxLayout()
        hint = QLabel("A lista kilépéskor törlődik.")
        hint.setStyleSheet("color: palette(placeholder-text); font-size: 11px;")
        row.addWidget(hint, 1)
        clear = QPushButton("Törlés")
        clear.setEnabled(bool(self.center.items))
        clear.clicked.connect(lambda: (self.center.clear(), menu.close()))
        row.addWidget(clear)
        lay.addLayout(row)
        if getattr(getattr(self.window(), "side", None), "glass", False):
            _glass_menu(menu, box, view, hint)
            view.setFixedHeight(min(340, 8 + sum(view.sizeHintForRow(i) for i in range(view.count()))))
        holder = QWidgetAction(menu)
        holder.setDefaultWidget(box)
        menu.addAction(holder)
        return menu
