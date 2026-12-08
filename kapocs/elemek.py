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


# ---------------------------------------------------------------- saját hátterek
from PyQt6.QtGui import QRadialGradient as _QRadialGradient
from PyQt6.QtCore import QPointF as _QPointF

BG_THEMES = {        # saját, kóddal rajzolt hátterek: (alapszín, [(x, y, sugár, szín), …])
    "Lagúna": ("#E4F2EF", [(0.0, 0.05, 0.6, "#7EC8E3"), (0.97, 0.05, 0.55, "#A8D5A2"),
                          (0.5, 1.1, 0.6, "#7FD6C2"), (0.8, 0.9, 0.35, "#9FC9F5")]),
    "Levendula": ("#ECEAF3", [(0.05, 0.0, 0.55, "#F7B7CF"), (0.95, 0.15, 0.5, "#9FC9F5"), (0.5, 1.05, 0.55, "#C9B6F2")]),
    "Hajnal": ("#FDE9E4", [(0.05, 0.0, 0.6, "#F9A8B8"), (0.9, 0.1, 0.55, "#FFC98B"), (0.55, 1.05, 0.6, "#E9B8F0")]),
    "Óceán": ("#E3F1F7", [(0.0, 0.1, 0.6, "#7EC8E3"), (0.95, 0.0, 0.55, "#9FB8F5"), (0.5, 1.1, 0.6, "#7FD6C2")]),
    "Erdő": ("#E8F1E6", [(0.0, 0.0, 0.6, "#A8D5A2"), (0.95, 0.2, 0.5, "#D9E6A0"), (0.45, 1.1, 0.6, "#8FCBB8")]),
    "Homok": ("#F5EFE6", [(0.1, 0.0, 0.6, "#F2D3A8"), (0.9, 0.1, 0.5, "#E8C1A0"), (0.5, 1.1, 0.6, "#F5E1B8")]),
    "Grafit": ("#E6E8EC", [(0.05, 0.0, 0.6, "#B8C2D1"), (0.95, 0.1, 0.5, "#C9D3E0"), (0.5, 1.1, 0.6, "#A9B4C4")]),
}
DEFAULT_THEME = "Lagúna"


def _mix(c1: str, c2: str, t: float) -> QColor:
    a, b = QColor(c1), QColor(c2)
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


def paint_theme(p, w, h, theme, dark=None):
    """A saját háttér; sötét módban ugyanaz a színvilág, esti (mély) változatban."""
    if dark is None:
        dark = is_dark()
    base, blobs = BG_THEMES.get(theme, BG_THEMES[DEFAULT_THEME])
    if dark:
        base = _mix(base, "#0E1216", 0.9).name()
        blobs = [(x, y, r, _mix(c, "#0E1216", 0.55).name()) for x, y, r, c in blobs]
    p.fillRect(0, 0, w, h, QColor(base))
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    for fx, fy, fr, c in blobs:
        r = fr * max(w, h)
        g = _QRadialGradient(_QPointF(fx * w, fy * h), r)
        col = QColor(c)
        g.setColorAt(0, col)
        col = QColor(c)
        col.setAlpha(0)
        g.setColorAt(1, col)
        p.setBrush(g)
        p.drawEllipse(_QPointF(fx * w, fy * h), r, r)


def theme_preview(theme, w=150, h=56, dark=None) -> QPixmap:
    pm = QPixmap(w, h)
    p = QPainter(pm)
    paint_theme(p, w, h, theme, dark)
    p.end()
    return pm



# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
