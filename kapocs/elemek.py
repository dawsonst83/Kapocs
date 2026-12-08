"""Közös felületi elemek: oldalfejléc, kártyák, ráhúzható területek, oldalsáv-gomb."""
from .common import *  # noqa: F401,F403

# ================================================================ közös felületi elemek
def page_header(title: str, subtitle: str, lay: QVBoxLayout):
    t = QLabel(f"<h2 style='margin:0'>{title}</h2>")
    s = QLabel(subtitle)
    s.setWordWrap(True)
    s.setStyleSheet("color: palette(placeholder-text);")
    lay.addWidget(t)
    lay.addWidget(s)


def card_frame(w: QFrame):
    w.setFrameShape(QFrame.Shape.StyledPanel)
    w.setObjectName("card")
    w.setStyleSheet("QFrame#card { border: 1px solid palette(mid); border-radius: 8px; }")


class DropArea(QFrame):
    """Szaggatott keretes terület: ide lehet húzni, vagy rákattintva fájlt választani."""

    def __init__(self, text: str, on_drop, on_click=None, parent=None):
        super().__init__(parent)
        self.on_drop, self.on_click = on_drop, on_click
        self.setAcceptDrops(True)
        self.setMinimumHeight(110)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("drop")
        self._style(False)
        lay = QVBoxLayout(self)
        lbl = QLabel(text)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        lay.addWidget(lbl)

    def _style(self, hot: bool):
        color = "palette(highlight)" if hot else "palette(mid)"
        self.setStyleSheet(f"QFrame#drop {{ border: 2px dashed {color}; border-radius: 10px; }}")

    def mousePressEvent(self, event):
        if self.on_click and event.button() == Qt.MouseButton.LeftButton:
            self.on_click()

    def dragEnterEvent(self, event):
        if local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
            self._style(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._style(False)

    def dropEvent(self, event):
        self._style(False)
        paths = local_paths_from_mime(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.on_drop(paths)


class CardList(QScrollArea):
    """Görgethető lista az átvitelek kártyáinak (a legújabb felül)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.addStretch(1)
        self.setWidget(inner)
        self.hide()

    def add(self, card):
        self.box.insertWidget(0, card)
        card.destroyed.connect(self._update)
        self.show()

    def _update(self, *_):
        QTimer.singleShot(0, lambda: self.setVisible(self.box.count() > 1)
                          if not sip.isdeleted(self) else None)

    def cards(self):
        out = []
        for i in range(self.box.count()):
            w = self.box.itemAt(i).widget()
            if w is not None and not sip.isdeleted(w):
                out.append(w)
        return out


class SideButton(QToolButton):
    """Bal sávos ikon. Ha `on_drop` meg van adva, fájlt is lehet rá húzni."""

    def __init__(self, icon: QIcon, tooltip: str, on_drop=None, parent=None):
        super().__init__(parent)
        self.on_drop = on_drop
        self.setCheckable(True)
        self.setAutoRaise(True)
        self.setIcon(icon)
        self.setIconSize(QSize(32, 32))
        self.setFixedSize(44, 44)
        self.setToolTip(tooltip)
        self.setAcceptDrops(on_drop is not None)

    def dragEnterEvent(self, event):
        if self.on_drop and local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        paths = local_paths_from_mime(event.mimeData())
        if paths and self.on_drop:
            event.acceptProposedAction()
            self.on_drop(paths)


def confirm(parent, text: str) -> bool:
    ans = QMessageBox.question(parent, APP_NAME, text,
                               QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                               QMessageBox.StandardButton.No)
    return ans == QMessageBox.StandardButton.Yes


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
