"""A webkártya felső sorának közepén lévő könyvjelzők: ide húzott webcímek ikonjai.

A webkártya címsorából, egy weblap hivatkozásáról vagy más böngészőből is ide húzható egy cím. Kattintásra
új lapon nyílik a kártyában; jobb gombbal szerkeszthető és törölhető. Húzással a sorrend is módosítható.
"""
import json

from PyQt6.QtCore import QMimeData, QSize, Qt, QUrl
from PyQt6.QtGui import QDrag
from PyQt6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                             QLineEdit, QMenu, QMessageBox, QSizePolicy, QToolButton, QWidget)

from . import webikonok
from .common import lucide_icon, plain_html

KEY = "home/top_bookmarks"
MAX_ITEMS = 40
BUTTON = 26


def load(settings) -> list:
    from .kezdolap_web import normalize_url, title_from_url
    try:
        data = json.loads(str(settings.value(KEY, "") or "[]"))
    except ValueError:
        data = []
    items, seen = [], set()
    for entry in data if isinstance(data, list) else []:
        if not isinstance(entry, dict):
            continue
        url = normalize_url(entry.get("url"))
        if url and url not in seen:
            seen.add(url)
            items.append({"url": url, "title": str(entry.get("title") or "").strip()[:80] or title_from_url(url)})
    return items[:MAX_ITEMS]


def dropped_url(mime) -> tuple:
    """(cím, név) egy ráhúzott hivatkozásból; ("", ""), ha nem http(s) webcím."""
    from .kezdolap_web import normalize_url
    candidates = []
    if mime.hasUrls():
        candidates += [url.toString() for url in mime.urls()]
    if mime.hasText():
        candidates += mime.text().splitlines()[:1]
    for value in candidates:
        url = normalize_url(value)
        if url and not QUrl(url).userInfo():
            title = bytes(mime.data("application/x-kapocs-title")).decode("utf-8", "replace")
            return url, title
    return "", ""


class _Button(QToolButton):
    def __init__(self, bar, index, item):
        super().__init__(bar)
        self.bar, self.index = bar, index
        self.press = None
        self.setAutoRaise(True)
        self.setFixedSize(BUTTON, BUTTON)
        self.setIconSize(QSize(18, 18))
        self.setIcon(webikonok.icon_for(item["url"], item["title"]))
        self.setToolTip(plain_html(f"{item['title']}\n{item['url']}\nJobb gomb: szerkesztés, törlés"))
        self.setAccessibleName(item["title"])
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("QToolButton { border: 0; border-radius: 8px; background: transparent; }"
                           "QToolButton:hover { background: rgba(67,117,204,60); }"
                           "QToolButton:focus { border: 1px solid #4874bd; }")
        self.clicked.connect(lambda: bar.open(index))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: bar.menu(index).exec(self.mapToGlobal(pos)))

    def mousePressEvent(self, event):
        self.press = event.position().toPoint() if event.button() == Qt.MouseButton.LeftButton else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self.press is not None
                and (event.position().toPoint() - self.press).manhattanLength() >= QApplication.startDragDistance()):
            self.press = None
            self.setDown(False)
            drag = QDrag(self.bar)
            mime = QMimeData()
            mime.setData("application/x-kapocs-bookmark", str(self.index).encode())
            drag.setMimeData(mime)
            drag.setPixmap(self.icon().pixmap(20, 20))
            drag.exec(Qt.DropAction.MoveAction)
            return
        super().mouseMoveEvent(event)


class BookmarkBar(QWidget):
    def __init__(self, settings, opener, parent=None):
        super().__init__(parent)
        self.settings, self.opener = settings, opener
        self.items = load(settings)
        self.setAcceptDrops(True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("topBookmarks")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(150)
        self.setFixedHeight(BUTTON + 6)
        self.setAccessibleName("Könyvjelzők a webkártya tetején")
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(6, 3, 6, 3)
        self.row.setSpacing(3)
        self.buttons = []
        self.more = QToolButton(self)
        self.more.setText("»")
        self.more.setFixedSize(BUTTON, BUTTON)
        self.more.setToolTip("További könyvjelzők")
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more.setMenu(QMenu(self.more))
        self.more.menu().aboutToShow.connect(self._fill_more)
        self.hint = QLabel("Húzd ide a webcímet")
        self.hint.setProperty("muted", True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._highlight(False)
        webikonok.bus().changed.connect(self._icon_changed)
        self.rebuild()

    def _highlight(self, on):
        line = "rgba(45,105,215,210)" if on else "rgba(120,130,150,70)"
        fill = "rgba(67,117,204,50)" if on else "rgba(255,255,255,28)"
        self.setStyleSheet(f"QWidget#topBookmarks {{ background: {fill}; border: 1px dashed {line}; border-radius: 10px; }}")

    def rebuild(self):
        while self.row.count():
            self.row.takeAt(0)
        for button in self.buttons:
            button.hide()
            button.deleteLater()
        self.buttons = [_Button(self, i, item) for i, item in enumerate(self.items)]
        self.row.addStretch(1)
        self.row.addWidget(self.hint)
        for button in self.buttons:
            self.row.addWidget(button)
        self.row.addWidget(self.more)
        self.row.addStretch(1)
        self.hint.setVisible(not self.items)
        self._fit()

    def capacity(self):
        return max(1, (self.width() - 12) // (BUTTON + 3))

    def _fit(self):
        room = self.capacity()
        overflow = len(self.buttons) > room
        shown = room - 1 if overflow else len(self.buttons)
        for i, button in enumerate(self.buttons):
            button.setVisible(i < shown)
        self.more.setVisible(overflow)
        self.shown = shown

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fill_more(self):
        menu = self.more.menu()
        menu.clear()
        for i, item in enumerate(self.items[self.shown:], self.shown):
            sub = menu.addMenu(webikonok.icon_for(item["url"], item["title"]), item["title"].replace("&", "&&"))
            self._actions(sub, i)

    def _icon_changed(self, name):
        for button, item in zip(self.buttons, self.items):
            if webikonok.host(item["url"]) == name:
                button.setIcon(webikonok.icon_for(item["url"], item["title"]))

    def store(self):
        self.settings.setValue(KEY, json.dumps(self.items, ensure_ascii=False))
        self.rebuild()
        for bar in self.window().findChildren(BookmarkBar):      # a többi webkártyán is ugyanaz látszik
            if bar is not self:
                bar.items = load(bar.settings)
                bar.rebuild()

    # --- műveletek
    def open(self, index):
        self.opener(self.items[index]["url"])

    def _actions(self, menu, index):
        menu.addAction(lucide_icon("external-link", "#5D6166"), "Megnyitás új lapon", lambda: self.open(index))
        menu.addAction(lucide_icon("pencil", "#5D6166"), "Szerkesztés…", lambda: self.edit(index))
        menu.addAction(lucide_icon("trash-2", "#B23B3B"), "Törlés", lambda: self.remove(index))

    def menu(self, index):
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        self._actions(menu, index)
        return menu

    def add(self, url, title="", position=None):
        from .kezdolap_web import normalize_url, title_from_url
        url = normalize_url(url)
        if not url or any(item["url"] == url for item in self.items) or len(self.items) >= MAX_ITEMS:
            return False
        item = {"url": url, "title": title.strip()[:80] or title_from_url(url)}
        self.items.insert(len(self.items) if position is None else position, item)
        self.store()
        return True

    def remove(self, index):
        self.items.pop(index)
        self.store()

    def update_item(self, index, url, title):
        """A szerkesztés mentése. Hibaüzenettel tér vissza, ha a cím nem jó."""
        from .kezdolap_web import normalize_url, title_from_url
        target = normalize_url(url)
        if not target or QUrl(target).userInfo():
            return "Adj meg érvényes HTTP vagy HTTPS webcímet."
        if any(i != index and item["url"] == target for i, item in enumerate(self.items)):
            return "Ez a cím már szerepel a kártya könyvjelzői között."
        self.items[index] = {"url": target, "title": title.strip()[:80] or title_from_url(target)}
        self.store()
        return ""

    def edit(self, index):
        item = self.items[index]
        dialog = QDialog(self.window())
        dialog.setWindowTitle("Könyvjelző szerkesztése")
        dialog.setMinimumWidth(420)
        form = QFormLayout(dialog)
        title, address = QLineEdit(item["title"]), QLineEdit(item["url"])
        form.addRow("Név", title)
        form.addRow("Cím", address)
        buttons = QDialogButtonBox()
        buttons.addButton("Mégse", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.addButton("Mentés", QDialogButtonBox.ButtonRole.AcceptRole).setDefault(True)
        buttons.rejected.connect(dialog.reject)

        def commit():
            error = self.update_item(index, address.text(), title.text())
            if error:
                QMessageBox.warning(dialog, "Könyvjelző", error)
            else:
                dialog.accept()
        buttons.accepted.connect(commit)
        form.addRow(buttons)
        dialog.exec()
        dialog.deleteLater()

    # --- ráhúzás
    def _position(self, x):
        for i, button in enumerate(self.buttons[:self.shown]):
            if x < button.geometry().center().x():
                return i
        return self.shown

    def _accepts(self, mime):
        return mime.hasFormat("application/x-kapocs-bookmark") or bool(dropped_url(mime)[0])

    def dragEnterEvent(self, event):
        if not self._accepts(event.mimeData()):
            event.ignore()
            return
        self._highlight(True)
        self.dragMoveEvent(event)

    def dragMoveEvent(self, event):
        own = event.mimeData().hasFormat("application/x-kapocs-bookmark")
        event.setDropAction(Qt.DropAction.MoveAction if own else Qt.DropAction.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self._highlight(False)

    def dropEvent(self, event):
        self._highlight(False)
        mime = event.mimeData()
        position = self._position(event.position().x())
        if mime.hasFormat("application/x-kapocs-bookmark"):
            try:
                index = int(bytes(mime.data("application/x-kapocs-bookmark")))
                item = self.items.pop(index)
            except (ValueError, IndexError):
                event.ignore()
                return
            self.items.insert(position - (position > index), item)
            event.accept()
            self.store()
            return
        url, title = dropped_url(mime)
        if url:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.add(url, title, position)
