"""Az FTP / NAS oldal megjelenése: színek, útvonalsáv, bélyegképes lista, gyors elérés, előnézet."""
import os
import re
import threading

from PyQt6.QtCore import QModelIndex, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QColor, QFont, QIcon, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                         QPolygonF)
from PyQt6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QStyle,
                             QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from .common import LIST_COVER, glass_css, human_size, on_dark, lucide_icon, lucide_pixmap
from .elokep import ThumbLoader, kind_of
from .ftp_fotok import exif_info, gps_text, gps_url
from .nyelv import date_form, tr
from .sajat_fajlok import separate_files

ROW_H = 52                                # egy sor magassága a bélyegképes listában
THUMB = QSize(48, 36)


# ---------------------------------------------------------------- színek
def tones(dark: bool = None) -> dict:
    """Az oldal színei: sötétben mély türkiz, világosban ugyanez világos változatban."""
    if on_dark() if dark is None else dark:
        return dict(text="#EEF6F6", muted="#9DB3B6", line="rgba(170,215,215,52)", edge="rgba(170,215,215,82)",
                    button="rgba(150,190,195,30)", hover="rgba(150,205,208,56)", field="rgba(8,20,24,120)",
                    accent="#2BC4C0", fill="#12807F", fill_hover="#17989A", on_fill="#FFFFFF",
                    select="rgba(24,140,140,120)", icon="#CFE0E1", off="#6E8487", danger="#F0A3A3")
    return dict(text="#17323A", muted="#55707A", line="rgba(20,70,80,42)", edge="rgba(20,70,80,70)",
                button="rgba(255,255,255,170)", hover="rgba(200,235,236,230)", field="rgba(255,255,255,200)",
                accent="#0E8C8A", fill="#128381", fill_hover="#0E9896", on_fill="#FFFFFF",
                select="rgba(90,200,198,95)", icon="#31525B", off="#93A6AB", danger="#B42318")


def page_qss() -> str:
    c, dark = tones(), on_dark()
    if dark:
        ground = [glass_css(*rgb, 205, True) for rgb in ((18, 32, 38), (15, 58, 62), (14, 26, 32))]
        card, head = glass_css(38, 54, 60, 150, True, LIST_COVER), "rgba(170,215,215,20)"
    else:
        ground = [glass_css(*rgb, 190, False) for rgb in ((233, 244, 246), (205, 234, 234), (236, 244, 247))]
        card, head = glass_css(255, 255, 255, 165, False, LIST_COVER), "rgba(20,110,115,18)"
    b = "QWidget#ftpBody "
    return f"""
QWidget#ftpBody {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {ground[0]}, stop:0.55 {ground[1]},
  stop:1 {ground[2]}); border-radius: 12px; }}
{b}QLabel {{ color: {c['text']}; background: transparent; }}
{b}QLabel[muted="true"] {{ color: {c['muted']}; }}
{b}QFrame#ftpHead, {b}QFrame#ftpTools {{ background: transparent; border: 0; border-bottom: 1px solid {c['line']}; }}
{b}QFrame#ftpFoot {{ background: transparent; border: 0; border-top: 1px solid {c['line']}; }}
{b}QFrame#ftpSide {{ background: transparent; border: 0; border-right: 1px solid {c['line']}; }}
{b}QFrame#ftpLine {{ background: {c['line']}; border: 0; }}
{b}QFrame#card {{ background: {card}; border: 1px solid {c['line']}; border-radius: 10px; }}
{b}QFrame#card[activePanel="true"] {{ border-color: {c['edge']}; }}
{b}QFrame#ftpPreview {{ background: transparent; border: 0; border-left: 1px solid {c['line']}; }}
{b}QPushButton, {b}QToolButton {{ background: {c['button']}; color: {c['text']}; border: 1px solid {c['line']};
  border-radius: 6px; padding: 4px 10px; min-height: 18px; }}
{b}QToolButton {{ padding: 4px; }}
{b}QToolButton#sortButton {{ padding: 4px 22px 4px 8px; }}
{b}QToolButton#sortButton::menu-indicator {{ subcontrol-position: right center; right: 6px; }}
{b}QPushButton:hover, {b}QToolButton:hover {{ background: {c['hover']}; }}
{b}QPushButton:focus, {b}QToolButton:focus {{ border-color: {c['accent']}; }}
{b}QPushButton:disabled, {b}QToolButton:disabled {{ color: {c['off']}; background: transparent; }}
{b}QPushButton[primary="true"], {b}QPushButton[segment="true"]:checked, {b}QToolButton:checked {{
  background: {c['fill']}; color: {c['on_fill']}; border-color: {c['accent']}; }}
{b}QPushButton[primary="true"]:hover {{ background: {c['fill_hover']}; }}
{b}QPushButton[primary="true"]:disabled {{ background: transparent; color: {c['off']}; border-color: {c['line']}; }}
{b}QPushButton[side="true"] {{ text-align: left; background: transparent; border: 0; border-left: 3px solid transparent;
  padding: 6px 8px; }}
{b}QPushButton[side="true"]:hover {{ background: {c['button']}; }}
{b}QPushButton[side="true"]:checked {{ background: {c['hover']}; color: {c['text']}; border-left-color: {c['accent']}; }}
{b}QPushButton[crumb="true"] {{ padding: 2px 8px; min-height: 18px; }}
{b}QPushButton[crumb="true"]:checked {{ border-color: {c['edge']}; background: {c['hover']};
  color: {c['text']}; }}
{b}QComboBox {{ padding: 0 8px; min-height: 26px; }}
{b}QComboBox, {b}QLineEdit {{ background: {c['field']}; color: {c['text']}; border: 1px solid {c['line']};
  border-radius: 6px; selection-background-color: {c['fill']}; }}
{b}QComboBox:focus, {b}QLineEdit:focus {{ border-color: {c['accent']}; }}
{b}QTreeView, {b}QListView {{ background: transparent; color: {c['text']}; border: 0; border-radius: 0;
  alternate-background-color: {head}; selection-color: {c['text']}; outline: 0; }}
{b}QScrollBar {{ background: transparent; border: 0; width: 10px; height: 10px; margin: 2px; }}
{b}QScrollBar::handle {{ background: {c['edge']}; border-radius: 3px; min-height: 28px; min-width: 28px; }}
{b}QScrollBar::add-line, {b}QScrollBar::sub-line {{ width: 0; height: 0; }}
{b}QScrollBar::add-page, {b}QScrollBar::sub-page {{ background: transparent; }}
{b}QTreeView::item:selected, {b}QListView::item:selected {{ background: {c['select']}; color: {c['text']}; }}
{b}QTreeView::item:focus:!selected, {b}QListView::item:focus:!selected {{ background: {c['button']};
  border: 1px solid {c['accent']}; }}
{b}QTreeView[rows="true"]::item, {b}QTreeView[rows="true"]::item:focus, {b}QTreeView[rows="true"]::item:selected {{ background: transparent;
  border: 0; }}
{b}QHeaderView {{ background: transparent; }}
{b}QHeaderView::section {{ background: {head}; color: {c['text']}; border: 0; border-bottom: 1px solid {c['line']};
  padding: 5px 8px; }}
{b}QListWidget {{ background: {c['field']}; border-radius: 6px; }}
{b}QProgressBar {{ background: {c['button']}; border: 0; border-radius: 3px; }}
{b}QProgressBar::chunk {{ border-radius: 3px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
  stop:0 {c['fill']}, stop:1 {'#4FE6E0' if dark else '#24B5B1'}); }}
{b}QSplitter::handle {{ background: transparent; }}
{b}QScrollArea, {b}QWidget#clear {{ background: transparent; border: 0; }}
"""


def line(vertical=False) -> QFrame:
    f = QFrame()
    f.setObjectName("ftpLine")
    if vertical:
        f.setFixedSize(1, 24)
    else:
        f.setFixedHeight(1)
    return f


class Themed:
    """Gombok és képek, amelyek ikonja témaváltáskor újraszíneződik."""

    def __init__(self):
        self._items = []

    def icon(self, widget, name, px=18, white=False):
        self._items.append((widget, name, px, white))
        self._paint(widget, name, px, white)
        return widget

    @staticmethod
    def _paint(widget, name, px, white):
        color = "#FFFFFF" if white else tones()["icon"]
        if isinstance(widget, QLabel):
            pm = lucide_pixmap(name, px * 2, color, 1.8)
            if pm is not None:
                pm = QPixmap(pm)
                pm.setDevicePixelRatio(2)
                widget.setPixmap(pm)
            return
        icon = lucide_icon(name, color)
        if not white:                          # kijelölt (türkiz) gombon fehér
            pm = lucide_pixmap(name, 48, "#FFFFFF" if not widget.property("side") else color)
            if pm is not None:
                icon.addPixmap(pm, QIcon.Mode.Normal, QIcon.State.On)
        off = lucide_pixmap(name, 48, tones()["off"])
        if off is not None:
            icon.addPixmap(off, QIcon.Mode.Disabled, QIcon.State.Off)
        widget.setIcon(icon)
        widget.setIconSize(QSize(px, px))

    def forget(self, widget):
        """Egy eltávolított gombot ne színezzen újra."""
        self._items = [item for item in self._items if item[0] is not widget]

    def refresh(self):
        for item in self._items:
            self._paint(*item)


# ---------------------------------------------------------------- útvonalsáv
def crumb_nodes(path: str, root: str = "", root_name: str = "", home: str = "") -> list:
    """[(felirat, útvonal)] – az első a kezdőpont: a szerver gyökere, a saját mappa vagy a „/”."""
    path = os.path.normpath(path)
    home = os.path.normpath(home or os.path.expanduser("~"))
    for base, name in ((os.path.normpath(root) if root else "", root_name), (home, "Saját gép"), ("/", "Rendszer")):
        if base and (path == base or path.startswith(base.rstrip("/") + "/")):
            nodes, at = [(name or os.path.basename(base) or "/", base)], base
            for part in os.path.relpath(path, base).split("/"):
                if part != ".":
                    at = os.path.join(at, part)
                    nodes.append((part, at))
            return nodes
    return [(path, path)]


class Crumbs(QWidget):
    """Kattintható útvonal; ha nem fér ki, az elejét hagyja el. Üres részre kattintva kézzel szerkeszthető."""
    chosen = pyqtSignal(str)
    edit = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.nodes = []
        self._shown = None
        self.setMinimumWidth(60)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setToolTip("Kattints az üres részre az útvonal beírásához")
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(3)

    def set_nodes(self, nodes):
        self.nodes, self._shown = list(nodes), None
        self._build()

    def _bold(self) -> QFont:
        f = QFont(self.font())
        f.setWeight(QFont.Weight.DemiBold)
        return f

    def _fit(self) -> int:
        """Hányadik elemtől fér ki a vége."""
        fm, room = self.fontMetrics(), self.width() - 44
        first = len(self.nodes)
        while first > 0:
            room -= min(190, fm.horizontalAdvance(self.nodes[first - 1][0]) + 8) + 38
            if room < 0 and first < len(self.nodes):
                break
            first -= 1
        return first

    def _build(self):
        first = self._fit()
        if self._shown == (first, self.width() // 40, on_dark()):
            return
        self._shown = (first, self.width() // 40, on_dark())
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        if not self.nodes:
            return
        home = QPushButton()
        home.setIcon(lucide_icon("house", tones()["icon"]))
        self._button(home, self.nodes[0][1], False)
        self.lay.addWidget(home)
        if first:
            self._arrow()
            more = QPushButton("…")
            self._button(more, self.nodes[first - 1][1], False)
            self.lay.addWidget(more)
        for i in range(first, len(self.nodes)):
            self._arrow()
            name, path = self.nodes[i]
            b = QPushButton()
            b.setText(self.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle,
                                                    min(190, max(40, self.width() - 110))).replace("&", "&&"))
            self._button(b, path, i == len(self.nodes) - 1)
            self.lay.addWidget(b)
        self.lay.addStretch(1)

    def _arrow(self):
        a = QLabel("›")
        a.setProperty("muted", True)
        self.lay.addWidget(a)

    def _button(self, b, path, last):
        b.setProperty("crumb", True)
        b.setCheckable(last)
        b.setChecked(last)
        if last:
            b.setFont(self._bold())
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setToolTip(path)
        b.clicked.connect(lambda _=False, p=path, btn=b, on=last: (btn.setChecked(on), self.chosen.emit(p)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._build()

    def refresh_look(self):
        self._shown = None
        self._build()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.edit.emit()


# ---------------------------------------------------------------- bélyegképek
class PhotoLoader(ThumbLoader):
    """Mint a fájlkezelőé, de a kép a saját arányában marad (nem négyzetbe foglalva)."""

    def finish(self, img, path):
        return img


def cover(pm: QPixmap, size: QSize) -> QRectF:
    """A kép közepéből az a rész, amely torzítás nélkül kitölti a megadott méretet."""
    w, h = pm.width(), pm.height()
    scale = min(w / size.width(), h / size.height())
    cw, ch = size.width() * scale, size.height() * scale
    return QRectF((w - cw) / 2, (h - ch) / 2, cw, ch)


def draw_folder(p: QPainter, r: QRectF):
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#2F8FC4"))
    back = QPainterPath()
    back.addRoundedRect(QRectF(r.x(), r.y(), r.width() * 0.46, r.height() * 0.5), 3, 3)
    back.addRoundedRect(QRectF(r.x(), r.y() + r.height() * 0.13, r.width(), r.height() * 0.7), 3, 3)
    back.setFillRule(Qt.FillRule.WindingFill)
    p.drawPath(back)
    g = QLinearGradient(r.topLeft(), r.bottomLeft())
    g.setColorAt(0, QColor("#7CCBF5"))
    g.setColorAt(1, QColor("#4FADE2"))
    p.setBrush(g)
    p.drawRoundedRect(QRectF(r.x(), r.y() + r.height() * 0.24, r.width(), r.height() * 0.76), 3, 3)
    p.restore()


class RowDelegate(QStyledItemDelegate):
    """Egy sor: bélyegkép, alatta-felette a név és „4,2 MB  2026.12.16. 01:50”."""

    def sizeHint(self, option, index):
        return QSize(120, ROW_H)

    def paint(self, p, option, index):
        model, c = index.model(), tones()
        path, folder = model.filePath(index), model.isDir(index)
        r = QRectF(option.rect)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected or option.state & QStyle.StateFlag.State_MouseOver:
            fill = QColor(c["accent"])
            fill.setAlpha(82 if selected else 26)
            p.setBrush(fill)
            p.setPen(QPen(QColor(c["accent"]), 1) if selected else QPen(Qt.PenStyle.NoPen))
            p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), 6, 6)
        else:
            rule = QColor(c["text"])
            rule.setAlpha(28)
            p.setPen(QPen(rule, 1))
            p.drawLine(QPointF(r.left() + 8, r.bottom()), QPointF(r.right() - 8, r.bottom()))
        if option.state & QStyle.StateFlag.State_HasFocus and not selected:      # itt áll a kurzor (szóközös kijelölés)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(c["accent"]), 1, Qt.PenStyle.DashLine))
            p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), 6, 6)
        box = self.picture_box(r)
        self.picture(p, box, index)
        left = int(box.right()) + 10
        room = int(r.right()) - left - 8
        bold = QFont(option.font)
        bold.setWeight(QFont.Weight.DemiBold)
        p.setFont(bold)
        p.setPen(QColor(c["text"]))
        top = QRect(left, int(r.top()) + 7, room, 20) if not folder else QRect(left, int(r.top()), room, int(r.height()))
        p.drawText(top, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   p.fontMetrics().elidedText(model.fileName(index), Qt.TextElideMode.ElideMiddle, room))
        if not folder:
            p.setFont(option.font)
            p.setPen(QColor(c["muted"]))
            text = human_size(model.size(index)) + "   " + model.lastModified(index).toString(date_form("field", "yyyy.MM.dd.") + " HH:mm")
            p.drawText(QRect(left, int(r.top()) + 27, room, 18), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, room))
        p.restore()

    @staticmethod
    def picture_box(r) -> QRectF:
        return QRectF(r.x() + 8, r.y() + (r.height() - THUMB.height()) / 2, THUMB.width(), THUMB.height())

    @staticmethod
    def picture(p, box, index):
        """A sor bélyegképe: mappa, előkép vagy a fájl fajtájának jele."""
        model, c = index.model(), tones()
        path = model.filePath(index)
        if model.isDir(index):
            draw_folder(p, box.adjusted(6, 2, -5, -3))
        else:
            kind, loader = kind_of(path), getattr(model, "thumbs", None)
            icon = loader.get(path) if kind and loader is not None else None
            if icon is not None:
                pm = icon.pixmap(256, 256)
                clip = QPainterPath()
                clip.addRoundedRect(box, 3, 3)
                p.save()
                p.setClipPath(clip)
                p.drawPixmap(box, pm, cover(pm, THUMB))
                p.restore()
                if kind == "video":
                    m = box.center()
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(0, 0, 0, 120))
                    p.drawEllipse(m, 11, 11)
                    p.setBrush(QColor("#FFFFFF"))
                    p.drawPolygon(QPolygonF([m + QPointF(-3.5, -5.5), m + QPointF(-3.5, 5.5), m + QPointF(6, 0)]))
            else:
                name = {"image": "image", "video": "film"}.get(kind, "file-text")
                pm = lucide_pixmap(name, 52, c["icon"], 1.6)
                if pm is not None:
                    p.drawPixmap(QRectF(box.center().x() - 13, box.center().y() - 13, 26, 26), pm, QRectF(pm.rect()))


def folder_totals(model, root: QModelIndex) -> tuple:
    """(elemek száma, a fájlok összmérete) – a modell már betöltött adataiból."""
    count = model.rowCount(root)
    return count, sum(model.size(i) for i in (model.index(n, 0, root) for n in range(count)) if not model.isDir(i))


def wildcard(text: str) -> list:
    """Keresőszövegből névszűrő: a különleges jelek ([ ] * ?) is betűként számítanak."""
    text = text.strip()
    return ["*" + re.sub(r"([\[\]*?])", r"[\1]", text) + "*"] if text else []


# ---------------------------------------------------------------- gyors elérés
class QuickAccess(QFrame):
    """Bal oldali lista. chosen(kulcs): mit választottak; a mostani helyet a set_current jelöli.
    Az első szerver a „nas” sor, a többi közvetlenül alatta kap egyet-egyet (set_servers)."""
    chosen = pyqtSignal(str)
    ITEMS = (("home", "laptop", "Saját gép"), ("nas", "server", "Otthoni NAS"), ("gdrive", "cloud", "Google Drive"),
             ("phone", "smartphone", "Telefon (KDE Connect)"), ("usb", "usb", "USB meghajtó"), None,
             ("fav", "star", "Kedvencek"), ("pictures", "image", "Képek"), ("documents", "folder", "Dokumentumok"),
             ("movies", "film", "Filmek és videók"), ("downloads", "download", "Letöltések"),
             ("backup", "history", "Biztonsági mentés"))

    def __init__(self, themed: Themed, parent=None):
        super().__init__(parent)
        self.themed = themed
        self.setObjectName("ftpSide")
        self.setFixedWidth(204)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("clear")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(10, 14, 10, 10)
        lay.setSpacing(3)
        head = QLabel("GYORS ELÉRÉS")
        head.setProperty("muted", True)
        head.setContentsMargins(8, 0, 0, 6)
        lay.addWidget(head)
        self.buttons = {}
        for item in self.ITEMS:
            if item is None:
                lay.addSpacing(6)
                lay.addWidget(line())
                lay.addSpacing(6)
                continue
            key, icon, text = item
            lay.addWidget(self._row(key, icon, text))
        lay.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        self.rows = lay
        self.extra = []                               # a második szervertől a sorok kulcsai
        self.dots = {}                                # zöldes pont: elérhető telefon, csatlakoztatott szerver
        self.dot = self._dot("phone")
        self.buttons["gdrive"].hide()                 # csak ha csatolva van (FtpPage.refresh_places)
        self.current = ""

    def _row(self, key, icon, text):
        b = QPushButton("  " + text)
        b.setProperty("side", True)
        b.setCheckable(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.themed.icon(b, icon)
        b.clicked.connect(lambda _=False, k=key: self._clicked(k))
        self.buttons[key] = b
        return b

    def _dot(self, key):
        dot = self.dots.get(key)
        if dot is None:
            dot = self.dots[key] = QLabel(self.buttons[key])
            dot.setFixedSize(8, 8)
            dot.setStyleSheet("background: #19B5A5; border-radius: 4px;")
            dot.hide()
        return dot

    def set_servers(self, rows: list):
        """[(kulcs, név, súgó, csatlakozva)] – az első kulcsa mindig „nas”."""
        keys = [r[0] for r in rows[1:]]
        if keys != self.extra:
            for key in self.extra:
                b = self.buttons.pop(key)
                self.dots.pop(key, None)
                self.themed.forget(b)
                self.rows.removeWidget(b)
                b.hide()
                b.deleteLater()
            at = self.rows.indexOf(self.buttons["nas"]) + 1
            for n, key in enumerate(keys):
                self.rows.insertWidget(at + n, self._row(key, "server", ""))
            self.extra = keys
        for key, name, tip, online in rows:
            self.set_text(key, name, tip)
            self._dot(key).setVisible(online)
        self.set_current(self.current)
        QTimer.singleShot(0, self._place_dots)

    def _clicked(self, key):
        self.set_current(self.current)                # a kijelölés a helyet mutatja, nem a kattintást
        self.chosen.emit(key)

    def set_current(self, key: str):
        self.current = key
        for k, b in self.buttons.items():
            b.setChecked(k == key)

    def set_text(self, key, text, tip=""):
        b = self.buttons[key]
        b.setText("  " + b.fontMetrics().elidedText(tr(text), Qt.TextElideMode.ElideRight, 128).replace("&", "&&"))
        b.setToolTip(tip or text)

    def set_phone(self, names: list):
        self.dot.setVisible(bool(names))
        self.set_text("phone", names[0] if len(names) == 1 else "Telefon (KDE Connect)",
                      "Elérhető: " + ", ".join(names) if names else "Nincs elérhető telefon (KDE Connect)")
        self._place_dots()

    def _place_dots(self):
        for key, dot in self.dots.items():
            b = self.buttons[key]
            dot.move(b.width() - 14, (b.height() - 8) // 2)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._place_dots)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._place_dots)


# ---------------------------------------------------------------- gyors előnézet
class Preview(QFrame):
    """A kijelölt elem képe és adatai. A lemezről / hálózatról háttérszálon olvas."""
    closed = pyqtSignal()
    open_wanted = pyqtSignal(str)
    share_wanted = pyqtSignal(str)
    delete_wanted = pyqtSignal(str)
    _ready = pyqtSignal(str, dict)

    def __init__(self, themed: Themed, parent=None):
        super().__init__(parent)
        self.setObjectName("ftpPreview")
        self.setFixedWidth(224)
        self.path, self.loader, self._icon, self._glyph = "", None, None, ("image", "")
        self._seen = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(11, 8, 11, 10)
        lay.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel("<b>Gyors előnézet</b>")
        head.addWidget(title, 1)
        x = themed.icon(QToolButton(), "x", 15)
        x.setToolTip("Előnézet bezárása")
        x.setAutoRaise(True)
        x.clicked.connect(self.closed)
        head.addWidget(x)
        lay.addLayout(head)
        self.image = QLabel()
        self.image.setFixedSize(200, 144)
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.image)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(1, 1)
        self.rows = {}
        for n, key in enumerate(("Név", "Méret", "Felbontás", "Dátum", "Helyszín")):
            k, v = QLabel(key + ":"), QLabel()
            k.setProperty("muted", True)
            v.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            v.setTextFormat(Qt.TextFormat.RichText if key == "Helyszín" else Qt.TextFormat.PlainText)
            grid.addWidget(k, n, 0)
            grid.addWidget(v, n, 1)
            self.rows[key] = (k, v)
        self.rows["Helyszín"][1].setOpenExternalLinks(True)
        lay.addLayout(grid)
        lay.addStretch(1)
        self.buttons = []
        for text, icon, sig in ((" Megnyitás", "external-link", self.open_wanted),
                                (" Megosztás linkkel", "link", self.share_wanted),
                                (" Törlés", "trash-2", self.delete_wanted)):
            b = themed.icon(QPushButton(text), icon, 15)
            b.clicked.connect(lambda _=False, s=sig: s.emit(self.path) if self.path else None)
            lay.addWidget(b)
            self.buttons.append(b)
        self.timer = QTimer(self, singleShot=True, interval=140)      # gyors lépkedésnél ne olvasson mindent
        self.timer.timeout.connect(self._read)
        self._ready.connect(self._show_details)
        self.show_paths([], None)

    def minimumSizeHint(self):
        return QSize(224, 200)

    def resizeEvent(self, e):
        """Alacsony ablakban a kép lesz kisebb, hogy az adatok és a gombok elférjenek."""
        super().resizeEvent(e)
        height = max(0, min(144, self.height() - 290))
        self.image.setVisible(height >= 50)
        if height >= 50 and height != self.image.height():
            self.image.setFixedSize(200, height)
            if self._icon is not None:
                self._draw_image()
            else:
                self._draw(*self._glyph)

    def _set(self, key, text, tip=""):
        k, v = self.rows[key]
        k.setVisible(bool(text))
        v.setVisible(bool(text))
        if key != "Helyszín":
            text = v.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, 128)
        v.setText(text)
        v.setToolTip(tip)

    def show_paths(self, paths: list, model):
        """A kijelölt elemek: egynél a kép és az adatok, többnél csak az összesítés."""
        one = paths[0] if len(paths) == 1 else ""
        idx = model.index(one) if one else None
        seen = (tuple(paths), on_dark(), one and (model.size(idx), model.lastModified(idx).toMSecsSinceEpoch()))
        if seen == self._seen:                         # a mappa más eleme változott: ne villogjon
            return
        self._seen = seen
        self.timer.stop()
        self.path, self._icon = one, None
        for key in self.rows:
            self._set(key, "")
        for b in self.buttons:
            b.setEnabled(bool(one))
        if self.loader is not None:
            try:
                self.loader.ready.disconnect(self._thumb_ready)
            except TypeError:
                pass
        self.loader = getattr(model, "thumbs", None)
        if self.loader is not None:
            self.loader.ready.connect(self._thumb_ready)
        if not paths:
            self._draw("image", "Jelölj ki egy fájlt")
            return
        if not one:
            size = sum(model.size(model.index(p)) for p in paths if not model.isDir(model.index(p)))
            self._draw("copy", f"{len(paths)} elem kijelölve")
            self._set("Méret", human_size(size))
            return
        folder = model.isDir(idx)
        self._set("Név", os.path.basename(one), one)
        if not folder:
            self._set("Méret", human_size(model.size(idx)))
        self._set("Dátum", model.lastModified(idx).toString("yyyy.MM.dd. HH:mm"), "Módosítva")
        self._draw("folder" if folder else {"image": "image", "video": "film"}.get(kind_of(one), "file-text"), "")
        if kind_of(one) and not folder:
            if self.loader is not None:
                self._icon = self.loader.get(one)
                self._draw_image()
            self.timer.start()

    def _thumb_ready(self, path):
        if path == self.path and self.loader is not None:
            self._icon = self.loader.get(path)
            self._draw_image()

    def _canvas(self):
        ratio = self.devicePixelRatioF()
        pm = QPixmap(self.image.size() * ratio)
        pm.setDevicePixelRatio(ratio)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        return pm, p

    def _draw(self, icon, text):
        self._glyph = (icon, text)
        pm, p = self._canvas()
        area, c = QRectF(0.5, 0.5, self.image.width() - 1, self.image.height() - 1), tones()
        back = QColor(c["text"])
        back.setAlpha(16)
        p.setBrush(back)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(area, 6, 6)
        glyph = lucide_pixmap(icon, 96, c["muted"], 1.4)
        if glyph is not None:
            p.drawPixmap(QRectF(area.center().x() - 24, area.center().y() - (34 if text else 24), 48, 48), glyph,
                         QRectF(glyph.rect()))
        p.setPen(QColor(c["muted"]))
        p.drawText(area.adjusted(6, 0, -6, -18), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, tr(text))
        p.end()
        self.image.setPixmap(pm)

    def _draw_image(self):
        if self._icon is None:
            return
        src = self._icon.pixmap(256, 256)
        pm, p = self._canvas()
        area = QRectF(0, 0, self.image.width(), self.image.height())
        if src.height() > src.width():                 # az álló kép teljes magasságában látszik
            w = area.height() * src.width() / src.height()
            area = QRectF((area.width() - w) / 2, 0, w, area.height())
        clip = QPainterPath()
        clip.addRoundedRect(area, 6, 6)
        p.setClipPath(clip)
        p.drawPixmap(area, src, cover(src, area.size().toSize()))
        p.end()
        self.image.setPixmap(pm)

    def _read(self):
        path = self.path
        if kind_of(path) != "image":
            return

        def work():
            separate_files()
            info = exif_info(path)
            reader = QImageReader(path)
            size = reader.size()
            if size.isValid():
                turned = reader.transformation().value & 4        # 90°-kal elforgatott telefonos kép
                info["size"] = (size.height(), size.width()) if turned else (size.width(), size.height())
            try:
                self._ready.emit(path, info)
            except RuntimeError:                               # közben bezárult az oldal
                pass
        threading.Thread(target=work, daemon=True).start()

    def _show_details(self, path, info):
        if path != self.path:
            return
        if "size" in info:
            self._set("Felbontás", "{} × {}".format(*info["size"]))
        if "taken" in info:
            self._set("Dátum", info["taken"].strftime("%Y.%m.%d. %H:%M"), "A felvétel ideje")
        if "gps" in info:
            self._set("Helyszín", f"<a style='color:{tones()['accent']}' href='{gps_url(info['gps'])}'>"
                                  "Térképen</a>", gps_text(info["gps"]) + " – megnyitás az OpenStreetMapen")

    def refresh_look(self, paths, model):
        self.show_paths(paths, model)
