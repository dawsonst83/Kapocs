"""Lebegő jegyzetek: áttetsző, átméretezhető kártyák az asztalon vagy az ablakok fölött.

Egy jegyzet szöveg vagy pipálható lista (tennivalók, bevásárlólista); lehet rajta emlékeztető, és fájlok, mappák
csatolhatók hozzá. Minden változás magától mentődik a jegyzetek.json fájlba. A törölt jegyzet 30 napig visszahozható."""
import json
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from ipaddress import ip_address

from PyQt6.QtCore import QDateTime, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QAction, QActionGroup, QColor, QFontMetrics, QGuiApplication, QIcon, QLinearGradient, QPainter,
                         QPainterPath, QPalette, QPen, QSyntaxHighlighter, QTextCharFormat, QTextCursor)
from PyQt6.QtWidgets import (QAbstractButton, QApplication, QDateTimeEdit, QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QHBoxLayout,
                             QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QToolButton, QVBoxLayout, QWidget)

from . import common
from .common import local_paths_from_mime, lucide_icon, lucide_pixmap, short_path
from .elemek import center_over
from .kis_merok import DESKTOP, EVERYTHING, LEVELS, WINDOWS, Arnyek, Lebego
from .nyelv import Own, date_form, tr

KEEP_DAYS = 30                                  # ennyi napig hozható vissza a törölt jegyzet
SMALLEST, USUAL = QSize(190, 120), QSize(280, 260)
GRIP = 14                                       # a jobb alsó sarok fogója
BOX = 26                                        # a jelölőnégyzetek sávja
SAVE_MS, REMIND_MS = 700, 60000
MOST_LINKS = 20
MOST_HEARD = 200                                # a telefonról utoljára beírt változások jele: kétszer ne kerüljön be
COLORS = {"glass": ("Üveg", (44, 58, 70)), "yellow": ("Sárga", (112, 88, 18)), "green": ("Zöld", (22, 88, 56)),
          "blue": ("Kék", (22, 70, 124)), "pink": ("Rózsaszín", (122, 38, 78)), "purple": ("Lila", (76, 48, 130))}
CLEAR = ((95, "Nagyon áttetsző"), (160, "Áttetsző"), (232, "Alig áttetsző"))
KINDS = (("text", "Új jegyzet", "file-text"), ("todo", "Új tennivalólista", "list-checks"),
         ("shop", "Új bevásárlólista", "shopping-cart"))
INK = "#F4FAFC"


def store_path() -> str:
    return os.path.join(common.DATA_DIR, "jegyzetek.json")


# ---------------------------------------------------------------- adatok
def fresh(kind="text", **more) -> dict:
    title = {"todo": tr("Tennivalók"), "shop": tr("Bevásárlólista")}.get(kind, "")
    return {"id": uuid.uuid4().hex[:12], "title": title, "text": "", "done": [], "list": kind != "text", "links": [],
            "color": {"todo": "blue", "shop": "green"}.get(kind, "glass"), "clear": CLEAR[1][0], "level": DESKTOP,
            "top": False, "w": USUAL.width(), "h": USUAL.height(), "open": True, "remind": "", "due": False, "deleted": 0,
            "heard": [], "shared": False, "items": [], "changed": time.time(), **more}


def checked(row):
    """Egy beolvasott jegyzet, csak ép adatokkal; None, ha nem jegyzet."""
    if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
        return None
    note = fresh()
    for key, usual in note.items():
        value = row.get(key, usual)
        good = isinstance(value, (int, float)) if isinstance(usual, (int, float)) and not isinstance(usual, bool) \
            else isinstance(value, type(usual))
        note[key] = value if good else usual
    note["done"] = [n for n in note["done"] if isinstance(n, int)]
    note["links"] = [x for x in note["links"] if isinstance(x, dict) and isinstance(x.get("path"), str)
                     and os.path.isabs(x["path"])][:MOST_LINKS]
    note["heard"] = [x for x in note["heard"] if isinstance(x, str)][-MOST_HEARD:]
    note["color"] = note["color"] if note["color"] in COLORS else "glass"
    note["level"] = note["level"] if note["level"] in dict(LEVELS) else DESKTOP
    note["clear"] = max(60, min(245, int(note["clear"])))
    if when(note) is None:
        note["remind"] = ""
    for key in ("x", "y"):
        if isinstance(row.get(key), int):
            note[key] = row[key]
    if isinstance(row.get("screen"), str):
        note["screen"] = row["screen"]
    return note


def when(note):
    try:
        return datetime.fromisoformat(note["remind"]) if note["remind"] else None
    except (TypeError, ValueError):
        return None


def load_notes(path) -> list:
    """A mentett jegyzetek. A sérült fájlt félreteszi, és az előző jó mentést olvassa be helyette."""
    for source in (path, path + ".elozo"):
        try:
            with open(source, encoding="utf-8") as f:
                rows = json.load(f)["notes"]
            limit = time.time() - KEEP_DAYS * 86400
            found = {n["id"]: n for n in map(checked, rows) if n is not None and not 0 < n["deleted"] < limit}
            return list(found.values())
        except FileNotFoundError:
            continue
        except (OSError, ValueError, KeyError, TypeError):
            if source == path:
                try:
                    os.replace(path, f"{path}.hibas-{int(time.time())}")
                except OSError:
                    pass
    return []


def packed(notes) -> str:
    return json.dumps({"notes": list(notes)}, ensure_ascii=False, indent=1)


def save_notes(path, text, purge=False):
    """Előbb egy új fájlba ír, és csak a kész fájl kerül a régi helyére: félbeszakadva sem vész el semmi.
    purge: a végleg törölt jegyzet az előző mentésből is kerüljön ki."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = path + ".uj"
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    if os.path.exists(path):
        os.replace(path, path + ".elozo")
    os.replace(part, path)
    if purge:
        os.unlink(path + ".elozo")


def name_of(note) -> str:
    first = next((line.strip() for line in note["text"].splitlines() if line.strip()), "")
    return note["title"].strip() or first or tr("Üres jegyzet")


def as_text(note) -> str:
    """A jegyzet sima szövegként, küldéshez és másoláshoz."""
    lines = note["text"].split("\n")
    if note["list"]:
        done = set(note["done"])
        lines = [("☑ " if n in done else "☐ ") + line for n, line in enumerate(lines) if line.strip()]
    return "\n".join(filter(None, [note["title"].strip(), "\n".join(lines).strip()]))


def last_row(lines) -> int:
    """Az utolsó kitöltött sor száma; -1, ha mind üres."""
    return max((n for n, line in enumerate(lines) if line.strip()), default=-1)


def moment(at) -> str:
    """Rövid időpont: „ma 18:00”, „holnap 9:00”, „12. 31. 9:00”."""
    days = (at.date() - datetime.now().date()).days
    day = {0: tr("ma"), 1: tr("holnap"), -1: tr("tegnap")}.get(days, f"{at:%m. %d.}")
    return f"{day} {at.hour}:{at:%M}"


# ---------------------------------------------------------------- szerkesztő
class _Done(QSyntaxHighlighter):
    """A kipipált sorok halványak és áthúzottak."""

    def highlightBlock(self, text):
        if self.parent().boxes and self.currentBlock().userState() == 1:
            look = QTextCharFormat()
            look.setFontStrikeOut(True)
            look.setForeground(QColor(244, 250, 252, 130))
            self.setFormat(0, len(text), look)


class _Boxes(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for block, top, height in self.editor.lines():
            if not block.text().strip():
                continue
            box, done = QRectF(5, top + (height - 15) / 2, 15, 15), block.userState() == 1
            p.setPen(QPen(QColor(244, 250, 252, 120 if done else 210), 1.4))
            p.setBrush(QColor(255, 255, 255, 40 if done else 14))
            p.drawRoundedRect(box, 4, 4)
            if done:
                p.setPen(QPen(QColor(150, 240, 200), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                              Qt.PenJoinStyle.RoundJoin))
                tick = QPainterPath(box.topLeft() + QPoint(3, 8).toPointF())
                tick.lineTo(box.topLeft() + QPoint(6, 11).toPointF())
                tick.lineTo(box.topLeft() + QPoint(12, 4).toPointF())
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(tick)

    def mousePressEvent(self, event):
        y = event.position().y()
        for block, top, height in self.editor.lines():
            if top <= y < top + max(height, self.editor.blockBoundingRect(block).height()) and block.text().strip():
                self.editor.toggle(block)
                return

    def wheelEvent(self, event):
        QApplication.sendEvent(self.editor.viewport(), event)


class Editor(QPlainTextEdit):
    """Szöveg, vagy lista, ahol minden sor előtt jelölőnégyzet áll."""
    edited = pyqtSignal()
    dropped = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.boxes = False
        self.side = _Boxes(self)
        self.marks = _Done(self)
        self.marks.setDocument(self.document())
        self.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self.setTabChangesFocus(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self.updateRequest.connect(lambda *_: self.side.update())
        self.textChanged.connect(self.edited)

    # --- tartalom
    def fill(self, text, done, boxes):
        self.blockSignals(True)
        self.setPlainText(text)
        self.boxes = boxes
        block, n, marked = self.document().firstBlock(), 0, set(done)
        while block.isValid():
            block.setUserState(1 if n in marked else 0)
            block, n = block.next(), n + 1
        self.blockSignals(False)
        self.setViewportMargins(BOX if boxes else 0, 0, 0, 0)
        self.side.setVisible(boxes)
        self.setPlaceholderText(tr("Új tétel…") if boxes else tr("Írj ide…"))
        self.marks.rehighlight()

    def done(self) -> list:
        found, block, n = [], self.document().firstBlock(), 0
        while block.isValid():
            if block.userState() == 1:
                found.append(n)
            block, n = block.next(), n + 1
        return found

    def lines(self):
        """A látható sorok: (blokk, teteje, az első képernyősor magassága)."""
        block = self.firstVisibleBlock()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        while block.isValid() and top < self.viewport().height():
            height = self.blockBoundingRect(block).height()
            first = block.layout().lineAt(0).height() if block.layout().lineCount() else height
            yield block, top, first
            block, top = block.next(), top + height

    def toggle(self, block):
        block.setUserState(0 if block.userState() == 1 else 1)
        self.marks.rehighlightBlock(block)
        self.side.update()
        self.edited.emit()

    # --- kívülről, a telefonról: közben a gépen is írhatnak bele, ezért a kurzor a helyén marad
    def mark(self, n, on):
        block = self.document().findBlockByNumber(n)
        if block.isValid() and (block.userState() == 1) != on:
            self.toggle(block)

    def add_row(self, text):
        """Új sor az utolsó kitöltött sor után."""
        n = last_row(self.toPlainText().split("\n"))
        block = self.document().findBlockByNumber(max(n, 0))
        at, state = QTextCursor(block), max(0, block.userState())
        if n < 0:
            at.insertText(text + "\n")                     # üres lista: a gépelés a következő sorban folytatódhat
            block, state = self.document().firstBlock(), 0
        else:
            at.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            end, own = at.position(), self.textCursor()
            ends = [own.anchor(), own.position()]
            at.insertText("\n" + text)
            if end in ends:                                # a sor végén álló kurzort a beszúrás magával vitte
                anchor, place = (p if p <= end else p + len(text) + 1 for p in ends)
                own.setPosition(anchor)
                own.setPosition(place, QTextCursor.MoveMode.KeepAnchor)
                self.setTextCursor(own)
            block = self.document().findBlockByNumber(n)
        block.setUserState(state)
        block.next().setUserState(0)
        self.marks.rehighlight()
        self.side.update()
        self.edited.emit()

    def drop_row(self, n):
        block = self.document().findBlockByNumber(n)
        if not block.isValid():
            return
        states = [b.userState() for b in self._blocks() if b.blockNumber() != n]
        at = QTextCursor(block)
        if block.next().isValid():
            at.movePosition(QTextCursor.MoveOperation.NextBlock, QTextCursor.MoveMode.KeepAnchor)
        else:
            at.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            if n:
                at.setPosition(block.position() - 1)
                at.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
        at.removeSelectedText()
        for b, state in zip(self._blocks(), states or [0]):
            b.setUserState(state)
        self.marks.rehighlight()
        self.side.update()
        self.edited.emit()

    def _blocks(self):
        block = self.document().firstBlock()
        while block.isValid():
            yield block
            block = block.next()

    # --- billentyűk
    def keyPressEvent(self, event):
        key, alt = event.key(), event.modifiers() == Qt.KeyboardModifier.AltModifier
        if self.boxes and alt and key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.move_line(-1 if key == Qt.Key.Key_Up else 1)
            return
        if self.boxes and event.modifiers() == Qt.KeyboardModifier.ControlModifier and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.textCursor().block().text().strip():
                self.toggle(self.textCursor().block())
            return
        if self.boxes and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            cursor = self.textCursor()
            state = cursor.block().userState()
            whole = cursor.atBlockStart() and not cursor.hasSelection() and bool(cursor.block().text())
            super().keyPressEvent(event)
            block = self.textCursor().block()              # a pipa a szövegével együtt menjen a következő sorba
            block.setUserState(state if whole else 0)
            if whole:
                block.previous().setUserState(0)
            self.marks.rehighlight()
            self.side.update()
            self.edited.emit()
            return
        super().keyPressEvent(event)

    def move_line(self, step):
        """Alt+fel, Alt+le: a sor áthelyezése."""
        rows, marked, at = self.toPlainText().split("\n"), set(self.done()), self.textCursor().blockNumber()
        to = at + step
        if 0 <= to < len(rows):
            column, rows[at], rows[to] = self.textCursor().positionInBlock(), rows[to], rows[at]
            marked = {to if n == at else at if n == to else n for n in marked}
            self.fill("\n".join(rows), marked, True)
            cursor = QTextCursor(self.document().findBlockByNumber(to))
            cursor.movePosition(QTextCursor.MoveOperation.Right, n=column)
            self.setTextCursor(cursor)
            self.edited.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        area = self.contentsRect()
        self.side.setGeometry(area.left(), area.top(), BOX, area.height())

    # --- fájl ráejtése vagy beillesztése: csatolás
    def canInsertFromMimeData(self, md):
        return bool(local_paths_from_mime(md)) or super().canInsertFromMimeData(md)

    def insertFromMimeData(self, md):
        paths = local_paths_from_mime(md)
        if paths:
            self.dropped.emit(paths)
        else:
            super().insertFromMimeData(md)


# ---------------------------------------------------------------- egy kártya
def card_style() -> str:
    ink = "244,250,252"
    return f"""
        QWidget#noteCard {{background:transparent;}}
        QLabel {{color:rgba({ink},215); background:transparent; font-size:11px;}}
        QLineEdit {{color:rgb({ink}); background:transparent; border:0; padding:0 2px; font-size:14px; font-weight:600;
            selection-background-color:rgba(120,220,240,120);}}
        QPlainTextEdit {{color:rgb({ink}); background:transparent; border:0; font-size:13px;
            selection-background-color:rgba(120,220,240,120);}}
        QToolButton {{color:rgb({ink}); background:rgba(255,255,255,26); border:1px solid rgba(255,255,255,60);
            border-radius:8px; padding:2px 6px; font-size:11px;}}
        QToolButton:hover {{background:rgba(255,255,255,62);}}
        QToolButton::menu-indicator {{image:none; width:0;}}
        QToolButton#notePlain {{background:transparent; border:0; padding:2px;}}
        QToolButton#notePlain:hover {{background:rgba(255,255,255,56); border-radius:7px;}}
        QScrollBar:vertical {{background:transparent; border:0; width:9px; margin:2px;}}
        QScrollBar::handle {{background:rgba(255,255,255,110); border-radius:3px; min-height:24px;}}
        QScrollBar::add-line, QScrollBar::sub-line {{height:0;}}
        QScrollBar::add-page, QScrollBar::sub-page {{background:transparent;}}"""


def own_look(widget):
    """A Kapocs közös üvegstílusa ne rajzoljon rá külön dobozt: a jegyzet egyetlen áttetsző lap."""
    widget.setProperty("keepColor", True)
    return widget


def tally(note) -> tuple:
    """(kipipált, összes) tétel; szöveges vagy üres jegyzetnél (0, 0)."""
    rows = {n for n, line in enumerate(note["text"].split("\n")) if line.strip()} if note["list"] else set()
    return len(rows & set(note["done"])), len(rows)


def paint_sheet(p, rect, note, radius, solid=False) -> None:
    """A jegyzet színes üveglapja. solid: szövegek fölé nyílik, ezért alig látszik át."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(rect, radius, radius)
    r, g, b = COLORS[note["color"]][1]
    alpha = max(note["clear"], 225) if solid else note["clear"]
    fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
    fill.setColorAt(0, QColor(min(255, r + 34), min(255, g + 34), min(255, b + 34), alpha))
    fill.setColorAt(1, QColor(r // 2, g // 2, b // 2, min(255, alpha + 20)))
    p.fillPath(shape, fill)
    edge = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    edge.setColorAt(0, QColor(255, 255, 255, 170))
    edge.setColorAt(.5, QColor(255, 255, 255, 60))
    edge.setColorAt(1, QColor(255, 255, 255, 120))
    p.setPen(QPen(QColor("#FFB21E"), 2.6) if note["due"] else QPen(edge, 1.3))
    p.drawPath(shape)


class NoteTab(QAbstractButton):
    """A Kapocs felső sávjába csukott jegyzet: cím és számláló. Kattintásra a jegyzet lefelé kinyílik."""

    def __init__(self, owner, note):
        super().__init__()
        self.owner, self.note, self.words, self.sum = owner, note, "", ""
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.clicked.connect(lambda: owner.unfold(note["id"]))
        self.refresh()

    def _font(self, bold):
        font = self.font()
        font.setPixelSize(14 if bold else 11)
        font.setBold(bold)
        return font

    def refresh(self) -> bool:
        """Igaz, ha a szélessége is változott."""
        note, before = self.note, self.sizeHint()
        done, rows = tally(note)
        self.words = QFontMetrics(self._font(True)).elidedText(name_of(note), Qt.TextElideMode.ElideRight, 150)
        self.sum = f"{done}/{rows}" if rows else ""
        self.setAccessibleName(f"{name_of(note)} {self.sum}".strip())
        self.setToolTip("\n".join(as_text(note).split("\n")[:20])[:600])
        self.updateGeometry()
        self.update()
        return self.sizeHint() != before

    def sizeHint(self):
        width = QFontMetrics(self._font(True)).horizontalAdvance(self.words) + 42
        return QSize(width + (QFontMetrics(self._font(False)).horizontalAdvance(self.sum) + 8 if self.sum else 0), 34)

    minimumSizeHint = sizeHint

    def moveEvent(self, event):
        super().moveEvent(event)
        self.owner.settle.start()

    def paintEvent(self, _event):
        if self.owner.down == self.note["id"]:                        # kinyitva a jegyzet ül a helyén: ne látszódjon át alatta
            return
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        paint_sheet(p, rect, self.note, 11)
        if self.underMouse() or self.hasFocus():
            shape = QPainterPath()
            shape.addRoundedRect(rect, 11, 11)
            p.fillPath(shape, QColor(255, 255, 255, 34))
        p.setPen(QColor(INK))
        p.setFont(self._font(True))
        p.drawText(rect.adjusted(11, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.words)
        p.setFont(self._font(False))
        p.drawText(rect.adjusted(0, 0, -27, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self.sum)
        mark = lucide_pixmap("chevron-down", 32, INK, 2.2, raw=True)
        if mark is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(QRectF(self.width() - 25, self.height() / 2 - 8, 16, 16), mark, QRectF(mark.rect()))

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def contextMenuEvent(self, event):
        menu = self.owner.menu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(event.globalPos())


class NoteCard(Lebego):
    def __init__(self, owner, note, screen, floater, host, level):
        super().__init__(screen, note["w"], level, floater, host, keys=True)
        self.setMinimumSize(SMALLEST)
        self.setMaximumSize(16777215, 16777215)
        self.resize(note["w"], note["h"])
        self.owner, self.note = owner, note
        self.press = self.ghost = self.grip = None
        self.setObjectName("noteCard")
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setStyleSheet(card_style())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 9)
        lay.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(2)
        self.title = own_look(QLineEdit(note["title"]))
        self.title.setPlaceholderText(tr("A jegyzet címe"))
        self.title.setAccessibleName(tr("A jegyzet címe"))
        self.title.setMaxLength(200)
        self.title.setCursor(Qt.CursorShape.OpenHandCursor)
        self.title.setFocusPolicy(Qt.FocusPolicy.TabFocus)             # kattintáskor előbb húzható, csak utána szerkeszthető
        self.title.installEventFilter(self)
        head.addWidget(self.title, 1)
        self.count = QLabel()
        head.addWidget(self.count)
        self.roll = self._button("chevron-up", "Visszacsukás a felső sávba" if note["top"] else "Felcsukás a Kapocs felső sávjába",
                                 lambda: owner.fold(note["id"]))
        head.addWidget(self.roll)
        self.more = self._button("ellipsis-vertical", "A jegyzet beállításai", self.show_menu)
        head.addWidget(self.more)
        if not note["top"]:
            head.addWidget(self._button("x", "Levétel az asztalról (a jegyzet megmarad)", lambda: owner.hide(note["id"])))
        lay.addLayout(head)
        self.body = own_look(Editor())
        self.body.setAccessibleName(tr("A jegyzet szövege"))
        ink = self.body.palette()
        ink.setColor(QPalette.ColorRole.PlaceholderText, QColor(244, 250, 252, 120))
        self.body.setPalette(ink)
        lay.addWidget(self.body, 1)
        self.chips = QWidget()
        self.grid = QGridLayout(self.chips)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(4)
        lay.addWidget(self.chips)
        self.bell = own_look(QToolButton())
        self.bell.setToolTip(tr("Az emlékeztető módosítása"))
        self.bell.clicked.connect(self._bell_clicked)
        foot = QHBoxLayout()
        foot.addWidget(self.bell)
        foot.addStretch(1)
        lay.addLayout(foot)
        self.refill()
        self.title.textEdited.connect(self._changed)
        self.title.returnPressed.connect(self.body.setFocus)
        self.body.edited.connect(self._changed)
        self.body.dropped.connect(lambda paths: owner.attach(note["id"], paths))

    def _button(self, icon, tip, act):
        button = own_look(QToolButton())
        button.setObjectName("notePlain")
        button.setFixedSize(24, 24)
        button.setIconSize(QSize(16, 16))
        mark = lucide_pixmap(icon, 32, INK, 2.2, raw=True)
        button.setIcon(QIcon(mark) if mark is not None else QIcon())
        button.setToolTip(tr(tip))
        button.setAccessibleName(tr(tip))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(act)
        return button

    # --- tartalom
    def refill(self):
        self.body.fill(self.note["text"], self.note["done"], self.note["list"])
        self.refresh()

    def refresh(self):
        """Minden, ami nem a szöveg: szám, emlékeztető, csatolt fájlok, színek."""
        note = self.note
        self.setWindowTitle(f"Kapocs – {name_of(note)}")
        self.setAccessibleName(name_of(note))
        self.refresh_count()
        at = when(note)
        self.bell.setVisible(at is not None)
        if at is not None:
            self.bell.setText(("⏰ " if note["due"] else "🔔 ") + moment(at))
            self.bell.setToolTip(tr("Kattints, ha láttad: az emlékeztető lekerül") if note["due"]
                                 else tr("Az emlékeztető módosítása"))
        while self.grid.count():
            self.grid.takeAt(0).widget().deleteLater()
        from .polc import icon_for
        columns = max(1, (self.width() - 20) // 130)
        wide = (self.width() - 20 - 4 * (columns - 1)) // columns
        for n, link in enumerate(note["links"]):
            chip, path = own_look(QToolButton()), link["path"]
            chip.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            chip.setIcon(icon_for(path, link.get("folder", False)))
            chip.setText(QFontMetrics(chip.font()).elidedText(os.path.basename(path) or path, Qt.TextElideMode.ElideMiddle,
                                                              max(30, wide - 40)))
            chip.setFixedWidth(wide)
            chip.setToolTip(short_path(path))
            chip.setAccessibleName(os.path.basename(path))
            chip.clicked.connect(lambda _=False, p=path: self.owner.open_link(p))
            chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            chip.customContextMenuRequested.connect(lambda pos, c=chip, p=path: self._chip_menu(c, p, pos))
            self.grid.addWidget(chip, n // columns, n % columns)
        self.chips.setVisible(bool(note["links"]))
        self.update()

    def _changed(self, *_):
        self.note.update(title=self.title.text(), text=self.body.toPlainText(), done=self.body.done() if self.body.boxes else
                         self.note["done"], changed=time.time())
        self.refresh_count()
        self.owner.later()

    def refresh_count(self):
        done, rows = tally(self.note)
        self.count.setText(f"{done}/{rows}" if rows else "")

    def focus(self):
        """Írásra készen: új jegyzetnél a cím vagy a szöveg, különben a szöveg vége."""
        self.raise_()
        self.activateWindow()
        self.body.setFocus()
        self.body.moveCursor(QTextCursor.MoveOperation.End)

    def _bell_clicked(self):
        if self.note["due"]:
            self.owner.set_reminder(self.note["id"], None)
        else:
            self.owner.ask_reminder(self.note["id"])

    def _chip_menu(self, chip, path, pos):
        menu = QMenu(self)
        menu.addAction("Megnyitás", lambda: self.owner.open_link(path))
        menu.addAction("Megjelenítés a fájlkezelőben", lambda: self.owner.open_link(path, True))
        menu.addAction("Leválasztás a jegyzetről", lambda: self.owner.detach(self.note["id"], path))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(chip.mapToGlobal(pos))

    # --- rajz
    def paintEvent(self, _event):
        p = QPainter(self)
        paint_sheet(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), self.note, 14, solid=self.note["top"])
        p.setPen(QPen(QColor(255, 255, 255, 130), 1.4))
        right, bottom = self.width() - 5, self.height() - 5
        for step in (4, 8):
            p.drawLine(right - step, bottom, right, bottom - step)

    # --- mozgatás és méretezés
    def _on_grip(self, pos):
        return pos.x() > self.width() - GRIP and pos.y() > self.height() - GRIP

    def eventFilter(self, obj, event):
        """A cím sorát megfogva a kártya húzható; egy sima kattintás szerkeszti."""
        kind = event.type()
        if obj is self.title and not self.title.hasFocus() and kind in (
                event.Type.MouseButtonPress, event.Type.MouseMove, event.Type.MouseButtonRelease):
            here = self.title.mapTo(self, event.position().toPoint())
            if kind == event.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._grab(here, event.globalPosition().toPoint())
                return True
            if kind == event.Type.MouseMove and self.press is not None:
                self._drag(here, event.globalPosition().toPoint(), event.modifiers())
                return True
            if kind == event.Type.MouseButtonRelease and self.press is not None:
                if not self._drop(here, event.globalPosition().toPoint(), event.modifiers()):
                    self.title.setFocus()
                    self.title.setCursorPosition(self.title.cursorPositionAt(event.position().toPoint()))
                return True
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            here = event.position().toPoint()
            self.raise_()
            if self._on_grip(here):
                self.grip = QPoint(self.width(), self.height()) - here
            else:
                self._grab(here, event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        here = event.position().toPoint()
        if self.grip is not None:
            limit = self.screen().geometry().size() if self.host is None else self.host.size()
            size = QSize(here.x() + self.grip.x(), here.y() + self.grip.y()).expandedTo(SMALLEST)
            self.owner.resized(self, size.boundedTo(QSize(limit.width() - self.spot.x(), limit.height() - self.spot.y())))
        elif self.press is not None:
            self._drag(here, event.globalPosition().toPoint(), event.modifiers())
        else:
            self.setCursor(Qt.CursorShape.SizeFDiagCursor if self._on_grip(here) else
                           Qt.CursorShape.ArrowCursor if self.note["top"] else Qt.CursorShape.OpenHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.grip is not None:
            self.grip = None
            self.refresh()
            self.owner.later()
        elif self.press is not None:
            self._drop(event.position().toPoint(), event.globalPosition().toPoint(), event.modifiers())

    def _grab(self, here, there):
        self.press, self.begun = (here, there, QPoint(self.spot)), False
        self.raise_()

    def _where(self, here, there, modifiers):
        """Rétegen a kártya húzás közben áll, ezért a saját pontjai is jók; az ablakban vele mozog, ott a képernyőé kell."""
        moved = here - self.press[0] if self.floater is not None and self.host is None else there - self.press[1]
        return self.owner.fit(self, self.press[2] + moved, not modifiers & Qt.KeyboardModifier.ShiftModifier)

    def _drag(self, here, there, modifiers):
        if self.note["top"]:                               # a felső sávból kinyitva a helye kötött
            return
        if not self.begun:
            if (there - self.press[1]).manhattanLength() < 5 and (here - self.press[0]).manhattanLength() < 5:
                return
            self.begun = True
            if self.host is None and self.floater is None and QGuiApplication.platformName().startswith("wayland"):
                self.press = None                          # réteg nélkül a rendszer mozgatja
                self.windowHandle().startSystemMove()
                return
            if self.host is None and self.floater is not None:
                self.ghost = Arnyek(self.grab(), self.screen(), 10, EVERYTHING, self.owner.ghost_floater())
                self.ghost.setFixedSize(self.size())
        spot = self._where(here, there, modifiers)
        if self.ghost is None:
            self.put(spot)
            return
        self.ghost.put(spot)
        if not self.ghost.isVisible():
            self.ghost.show()

    def _drop(self, here, there, modifiers) -> bool:
        """Igaz, ha a kártya tényleg elmozdult."""
        moved = self.begun
        if moved:
            self.owner.moved(self, self._where(here, there, modifiers))
        self.press = None
        self.drop_ghost()
        return moved

    def drop_ghost(self):
        if self.ghost is not None:
            self.ghost.hide()
            self.ghost.deleteLater()
            self.ghost = None

    # --- fájlok ráejtése
    def dragEnterEvent(self, event):
        if local_paths_from_mime(event.mimeData()):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event):
        paths = local_paths_from_mime(event.mimeData())
        if paths:
            event.setDropAction(Qt.DropAction.CopyAction)          # az eredeti a helyén marad
            event.accept()
            self.owner.attach(self.note["id"], paths)

    # --- menü
    def contextMenuEvent(self, event):
        self.show_menu(event.globalPos())

    def show_menu(self, where=None):
        menu = self.owner.menu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(where if isinstance(where, QPoint) else self.more.mapToGlobal(QPoint(0, self.more.height() + 2)))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.note["top"]:
            self.owner.fold(self.note["id"])
        elif event.key() == Qt.Key.Key_Escape:
            self.setFocus()
        else:
            super().keyPressEvent(event)


class ReminderDialog(QDialog):
    def __init__(self, at, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Emlékeztető")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Mikor szóljon a Kapocs?"))
        self.field = QDateTimeEdit(QDateTime(at.year, at.month, at.day, at.hour, at.minute))
        self.field.setCalendarPopup(True)
        self.field.setDisplayFormat(date_form("field", "yyyy. MM. dd.") + "  HH:mm")
        self.field.setMinimumDateTime(QDateTime.currentDateTime())
        lay.addWidget(self.field)
        hint = QLabel("Csak akkor tud szólni, ha a gép és a Kapocs fut; ami közben lejárt, azt induláskor jelzi.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Mentés")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def chosen(self) -> datetime:
        return self.field.dateTime().toPyDateTime().replace(second=0, microsecond=0)


# ---------------------------------------------------------------- a kezelő
class Jegyzetek(QObject):
    """A jegyzetek adatai, kártyái, emlékeztetői és mentése."""
    _seen = pyqtSignal(str, object)
    _written = pyqtSignal(str)                                        # "" vagy a hiba szövege

    def __init__(self, ctrl):
        super().__init__(ctrl.window)
        self.ctrl, self.settings, self.path = ctrl, ctrl.settings, store_path()
        self.notes = {n["id"]: n for n in load_notes(self.path)}
        self.cards, self.floater, self.ghosts, self.asked = {}, None, None, False
        self.tabs, self.down = {}, None                               # a felső sávba csukottak, és amelyik épp nyitva van
        self.saved, self.pen, self.last = packed(self.notes.values()), None, None
        self.over = self.broken = False
        self.timer = QTimer(self, singleShot=True, interval=SAVE_MS)
        self.timer.timeout.connect(self.store)
        self.clock = QTimer(self, interval=REMIND_MS)                 # csak akkor jár, ha van beállított emlékeztető
        self.clock.timeout.connect(self.remind)
        self.again = QTimer(self, singleShot=True, interval=400)      # képernyő ki- és bedugásakor, együtt
        self.again.timeout.connect(self.rebuild)
        self.settle = QTimer(self, singleShot=True, interval=30)      # a lenyílt jegyzet kövesse a fülét
        self.settle.timeout.connect(self._under_tab)
        self._panel = ctrl.window.home_page.periph_panel
        app = QGuiApplication.instance()
        app.installEventFilter(self)
        app.screenAdded.connect(self.again.start)
        app.screenRemoved.connect(self.again.start)
        self._seen.connect(self._look_done)
        self._written.connect(self._stored)
        ctrl.window.stack.currentChanged.connect(self._page_changed)
        ctrl.window.files_page.traces.followers.append(self.followed)
        if self.notes:
            QTimer.singleShot(1200, self.start)

    def start(self):
        self.apply()
        self.remind()

    def enabled(self) -> bool:
        return self.ctrl.opt("notes", True)

    def alive(self) -> list:
        """A nem törölt jegyzetek, a legutóbb módosított elöl."""
        return sorted((n for n in self.notes.values() if not n["deleted"]), key=lambda n: -n["changed"])

    # --- mentés
    def later(self):
        self.timer.start()
        self._show_tabs()
        shared = getattr(self.ctrl, "shared_list", None)
        if shared is not None:
            shared.later()

    def store(self, purge=False):
        """Háttérszálon ír, sorban: nagy másolás közben a lemezre várva sem akad meg a gépelés."""
        self.timer.stop()
        text = packed(self.notes.values())
        if text == self.saved:
            return
        self.saved = text
        if self.pen is None:
            self.pen = ThreadPoolExecutor(1, "kapocs-jegyzet")
        self.last = self.pen.submit(self._write, self.path, text, purge)

    def _write(self, path, text, purge):
        try:
            save_notes(path, text, purge)
            error = ""
        except OSError as e:
            error = str(e) or type(e).__name__
        try:
            self._written.emit(error)
        except RuntimeError:                               # közben kilépett
            pass

    def _stored(self, error):
        if not error:
            self.broken = False
            return
        self.saved = ""
        if not self.broken:                                # egyszer szól, és tovább próbálja
            self.broken = True
            self.ctrl.notify(tr("A jegyzetek mentése nem sikerült"), error)
        if not self.over:
            self.timer.start(5000)

    def finish(self):
        """Megvárja az utolsó mentést."""
        if self.last is not None:
            self.last.result()

    # --- kártyák
    def _floaters(self):
        if not self.asked:
            self.asked = True
            from .desktop import float_window, note_window, runtime_directory
            try:
                self.floater, self.ghosts = note_window(runtime_directory()), float_window(runtime_directory())
            except Exception:                                         # noqa: BLE001 – nincs fordító vagy layer-shell: sima ablak
                self.floater = self.ghosts = None
        return self.floater

    def ghost_floater(self):
        return self.ghosts

    def _host(self, screen, level):
        """Ha a Kapocs maga a teljes asztal, az asztalra tett jegyzet az ő ablakába kerül."""
        window = self.ctrl.window
        whole = window.screen() is screen and window.size() == screen.geometry().size()
        return window if level == DESKTOP and getattr(self.ctrl, "desktop_area", None) and whole else None

    def apply(self):
        """Kiteszi, aminek látszania kell, és beveszi a többit."""
        show = self._visible()
        self.down = self.down if show else None
        for nid in list(self.cards):
            note = self.notes.get(nid)
            if not show or note is None or note["deleted"] or not note["open"] or note["top"] and nid != self.down:
                self._close(nid)
        self._show_tabs()
        for note in reversed(self.alive() if show else []):
            if not note["open"] or note["id"] in self.cards:
                continue
            if note["top"]:
                if note["id"] == self.down:
                    self._drop_down(note)
                continue
            screens = QGuiApplication.screens()
            screen = next((s for s in screens if s.name() == note.get("screen")), None) or (
                self.ctrl.window.screen() or QGuiApplication.primaryScreen())
            host, area = self._host(screen, note["level"]), screen.geometry().size()
            note["w"] = max(SMALLEST.width(), min(int(note["w"]), area.width()))
            note["h"] = max(SMALLEST.height(), min(int(note["h"]), area.height()))
            if "x" not in note:
                spot = self._free(screen, QSize(note["w"], note["h"]), host)
                note.update(x=spot.x(), y=spot.y(), screen=screen.name())
                self.later()
            card = self.cards[note["id"]] = NoteCard(self, note, screen, self._floaters() if host is None else None, host,
                                                     note["level"])
            card.put(self._inside(QPoint(note["x"], note["y"]), card.size(), area))
            if host is None or self._home():
                card.show()
        self._pace()
        watcher = getattr(self.ctrl.window, "desktop_input", None)
        if watcher is not None:
            watcher.later()

    # --- a Kapocs felső sávja
    def _visible(self) -> bool:
        return self.enabled() and not self.over and not self.ctrl.locked and not getattr(self.ctrl, "closing", False)

    def _show_tabs(self):
        """A felcsukott jegyzetek füle a külső eszközök akkuja elé kerül; a régebbi elöl, hogy íráskor ne cserélődjenek."""
        home = self.ctrl.window.home_page
        want = [n for n in self.notes.values() if n["top"] and n["open"] and not n["deleted"]] if self._visible() else []
        changed = list(self.tabs) != [n["id"] for n in want]
        old, self.tabs = self.tabs, {n["id"]: self.tabs.get(n["id"]) or NoteTab(self, n) for n in want}
        for tab in self.tabs.values():
            changed |= tab.refresh()
        if changed:
            home.show_notes(list(self.tabs.values()))
        for nid, tab in old.items():
            if nid not in self.tabs:
                tab.hide()
                tab.deleteLater()

    def _drop_down(self, note):
        """A kinyitott jegyzet a füle helyén kezdődik, és lefelé lóg le. Asztali módban az ablakok fölé kerül, mert
        a fejléc alatt programok is lehetnek; különben a Kapocs ablakában marad."""
        window, nid = self.ctrl.window, note["id"]
        screen = window.screen()
        floater = self._floaters() if self._host(screen, DESKTOP) is not None else None
        host = None if floater is not None else window
        area = window.size() if host is not None else screen.geometry().size()
        note["w"] = max(SMALLEST.width(), min(int(note["w"]), area.width()))
        note["h"] = max(SMALLEST.height(), min(int(note["h"]), area.height()))
        card = self.cards[nid] = NoteCard(self, note, screen, floater, host, WINDOWS)
        self._under_tab()
        card.show()
        self.settle.start()                                           # ha a fül csak most került a sávba, addigra áll a helyén

    def _under_tab(self):
        """Jobbra igazítva a füléhez: a mellette lévő akku így nyitva is látszik."""
        card, tab, window = self.cards.get(self.down), self.tabs.get(self.down), self.ctrl.window
        if self.over or card is None or tab is None or card.grip is not None:
            return
        area = window.size() if card.host is not None else card.screen().geometry().size()
        spot = self._inside(tab.mapTo(window, QPoint(tab.width() - card.width(), 0)), card.size(), area)
        if spot != card.spot or not card.isVisible():
            card.put(spot)

    def eventFilter(self, obj, event):
        kind = event.type()
        if obj is self._panel and kind in (event.Type.Move, event.Type.Resize) and self.down:
            self.settle.start()
        if kind not in (event.Type.MouseButtonPress, event.Type.ApplicationDeactivate):
            return False
        if QApplication.activePopupWidget() or QApplication.activeModalWidget():
            return False
        for nid, card in tuple(self.cards.items()):
            note = card.note
            if not note["list"] or not card.isVisible() or card.grip is not None:
                continue
            if not note["shared"] and note["title"] != tr("Bevásárlólista"):
                continue
            if kind == event.Type.MouseButtonPress:
                if not isinstance(obj, QWidget):
                    continue
                pos = event.globalPosition().toPoint()
                if any(w is not None and (obj is w or w.isAncestorOf(obj)
                       or w.rect().contains(w.mapFromGlobal(pos))) for w in (card, self.tabs.get(nid))):
                    continue
            # A kattintást előbb a célkapcsoló kapja meg.
            QTimer.singleShot(0, lambda n=nid, c=card: self._fold_outside(n, c))
        return False

    def _fold_outside(self, nid, card):
        if self.cards.get(nid) is card and card.isVisible():
            self.fold(nid)

    def unfold(self, nid):
        """A fülre kattintva: lenyílik, vagy ha már nyitva van, visszacsukódik."""
        self.fold(nid) if self.down == nid else self.show(nid)

    def fold(self, nid):
        """A jegyzet felkerül a Kapocs felső sávjába, illetve visszacsukódik oda."""
        note = self.notes.get(nid)
        if note is None:
            return
        self.down = None if self.down == nid else self.down
        note.update(top=True, open=True)
        self._close(nid)
        self.apply()
        self.store()

    def _home(self):
        window = self.ctrl.window
        return window.stack.currentWidget() is window.home_page

    def _page_changed(self, *_):
        """Az ablakon belüli jegyzet az asztalhoz tartozik: más oldalt nem takar el."""
        for card in self.cards.values():
            if card.host is not None:
                card.setVisible(self._home())

    def _close(self, nid):
        card = self.cards.pop(nid, None)
        if card is not None:
            card.drop_ghost()
            card.hide()
            card.deleteLater()

    def rebuild(self, nid=None):
        for key in [nid] if nid else list(self.cards):
            self._close(key)
        self.apply()

    def shutdown(self):
        self.store()
        self.finish()
        self.over = True
        for timer in (self.clock, self.again, self.timer, self.settle):
            timer.stop()
        for nid in list(self.cards):
            self._close(nid)

    # --- hely
    @staticmethod
    def _inside(spot, size, area):
        return QPoint(max(0, min(spot.x(), area.width() - size.width())), max(0, min(spot.y(), area.height() - size.height())))

    def _others(self, screen, but=None):
        return [QRect(c.spot, c.size()) for c in self.cards.values() if c is not but and c.screen() is screen]

    def _free(self, screen, size, host):
        """Szabad hely jobbról balra, fentről lefelé; az asztali kártyákat is kikerüli."""
        taken, area, edge = self._others(screen), screen.geometry().size(), 48
        if host is not None:
            home = host.home_page
            taken += [QRect(card.mapTo(host, QPoint()), card.size()) for card, *_rest in
                      (home.dash.cards[cid] for cid in home.dash.visible_ids()) if card.isVisible()]
            header = getattr(home, "header_glass", None)
            if header is not None:
                taken.append(QRect(header.mapTo(host, QPoint()), header.size()))
        for x in range(area.width() - size.width() - edge, edge, -40):
            for y in range(edge + 40, area.height() - size.height() - edge, 40):
                place = QRect(QPoint(x, y), size)
                if not any(place.adjusted(-8, -8, 8, 8).intersects(t) for t in taken):
                    return place.topLeft()
        step = 28 * (len(self.cards) % 8)
        return self._inside(QPoint(area.width() - size.width() - edge - step, edge + 60 + step), size, area)

    def fit(self, card, spot, snap=True):
        """A képernyőn belül marad, és közel a széléhez vagy egy másik jegyzethez odaigazodik (Shift: nem)."""
        area = card.screen().geometry().size()
        spot = self._inside(spot, card.size(), area)
        if snap:
            from .desktop.szabad_racs import snap_position
            spot = snap_position(QRect(spot, card.size()), self._others(card.screen(), card), 8, 12)
        return self._inside(spot, card.size(), area)

    def moved(self, card, spot):
        card.put(spot)
        card.note.update(x=spot.x(), y=spot.y(), screen=card.screen().name())
        self.later()

    def resized(self, card, size):
        card.resize(size)
        card.note.update(w=size.width(), h=size.height())
        if card.host is None and card.floater is not None:
            card.put(card.spot)                            # a réteg is megtudja az új méretet

    # --- műveletek
    def new(self, kind="text", paths=(), **more):
        """Új jegyzet az asztalon, írásra készen. A kész kártyát adja vissza (None, ha most nem látszhat)."""
        if self.ctrl.locked or not self.enabled():
            return None
        note = fresh(kind, **more)
        if "level" not in more and self._host(self.ctrl.window.screen(), DESKTOP) is None:
            note["level"] = WINDOWS                        # ablakos módban az asztalon a Kapocs ablaka eltakarná
        self.notes[note["id"]] = note
        if paths:
            note["title"] = note["title"] or (os.path.basename(os.path.normpath(paths[0])) if len(paths) == 1 else "")
            self.attach(note["id"], paths)
        return self.show(note["id"])

    def show(self, nid):
        note = self.notes.get(nid)
        if note is None or note["deleted"] or self.ctrl.locked:
            return None
        note["open"] = True
        if note["top"]:
            self.down = nid                                # egyszerre egy lóg le
        self.apply()
        self.later()
        card = self.cards.get(nid)
        if card is None:
            return None
        if card.host is not None:
            window = self.ctrl.window
            if not self._home():
                window.select(window.home_index)
            card.setVisible(True)
        card.focus()
        return card

    def hide(self, nid):
        """Lekerül az asztalról; ha üres, nem is marad meg."""
        note = self.notes.get(nid)
        if note is None:
            return
        note["open"] = False
        if not note["text"].strip() and not note["links"] and not note["shared"] and note["title"] in ("", tr("Tennivalók"), tr("Bevásárlólista")):
            del self.notes[nid]
        self.apply()
        self.store()

    def show_all(self, on):
        for note in self.alive():
            note["open"] = on
        self.apply()
        self.store()

    def delete(self, nid):
        self.notes[nid].update(deleted=time.time(), open=False)
        self.apply()
        self.store()

    def restore(self, nid):
        self.notes[nid].update(deleted=0)
        self.show(nid)

    def empty_trash(self):
        gone = [n for n in self.notes.values() if n["deleted"]]
        box = QMessageBox(QMessageBox.Icon.Question, tr("Törölt jegyzetek"),
                          tr("Végleg törlöd ezeket a jegyzeteket? Ezután nem hozhatók vissza.") + f"\n\n{len(gone)}",
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self.ctrl.window)
        box.button(QMessageBox.StandardButton.Yes).setText(tr("Végleges törlés"))
        box.button(QMessageBox.StandardButton.No).setText(tr("Mégse"))
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            for note in gone:
                self.notes.pop(note["id"], None)
            self.store(purge=True)

    def set(self, nid, **values):
        note = self.notes[nid]
        note.update(values, changed=time.time())
        if {"level", "top"} & set(values):
            self.rebuild(nid)
        elif nid in self.cards:
            card = self.cards[nid]
            card.refill() if {"list", "text", "done"} & set(values) else card.refresh()
        self.later()

    # --- csatolt fájlok
    def attach(self, nid, paths):
        note = self.notes[nid]
        have = {x["path"] for x in note["links"]}
        new = [p for p in dict.fromkeys(map(os.path.normpath, paths)) if p not in have]
        fits = new[:max(0, MOST_LINKS - len(have))]
        # A mappa-jelleg a háttérben derül ki: egy nem válaszoló meghajtó az ablakot nem foghatja meg.
        self.set(nid, links=note["links"] + [{"path": p, "folder": False} for p in fits])
        if fits:
            self._look(fits, lambda path, state, n=nid: self._kind_known(n, path, state))

    def _kind_known(self, nid, path, state):
        note = self.notes.get(nid)
        for link in note["links"] if note else ():
            if link["path"] == path and link.get("folder", False) != state[1]:
                link["folder"] = state[1]
                self.later()
                if nid in self.cards:
                    self.cards[nid].refresh()

    def detach(self, nid, path):
        self.set(nid, links=[x for x in self.notes[nid]["links"] if x["path"] != path])

    def attached_to(self, path) -> list:
        path = os.path.normpath(path)
        return [n for n in self.alive() if any(x["path"] == path for x in n["links"])]

    def followed(self, pairs):
        """A fájlkezelőben átnevezett vagy áthelyezett elemet a jegyzet is követi."""
        names, touched = dict(pairs), False
        for note in self.notes.values():
            for link in note["links"]:
                for old, new in names.items():
                    if link["path"] == old or link["path"].startswith(old + "/"):
                        link["path"], touched = new + link["path"][len(old):], True
                        if note["id"] in self.cards:
                            self.cards[note["id"]].refresh()
                        break
        if touched:
            self.later()

    def _look(self, paths, then):
        def work():
            from .polc import state_of
            from .sajat_fajlok import separate_files
            separate_files()
            for path in paths:
                state = state_of(path)
                try:
                    self._seen.emit(path, (then, state))
                except RuntimeError:                       # közben kilépett
                    return
        threading.Thread(target=work, name="kapocs-jegyzet", daemon=True).start()

    def _look_done(self, path, answer):
        then, state = answer
        if not self.over:
            then(path, state)

    def open_link(self, path, reveal=False):
        def go(_path, state):
            if self.ctrl.locked:
                return
            if state[0] != "ok":
                self.ctrl.notify(tr("A csatolt elem most nem érhető el"), short_path(path))
            elif reveal or state[1]:
                self.ctrl.extras.show_file(path)
                self.ctrl.show_window()
            else:
                self.ctrl.window.files_page.pane()._open_path(path)
        self._look([path], go)

    # --- emlékeztető
    def set_reminder(self, nid, at):
        self.set(nid, remind=at.isoformat(timespec="minutes") if at else "", due=False)
        self._pace()

    def ask_reminder(self, nid):
        at = when(self.notes[nid]) or datetime.now() + timedelta(hours=1)
        dialog = ReminderDialog(max(at, datetime.now()), self.ctrl.window)
        center_over(dialog, self.ctrl.window)
        if dialog.exec() and nid in self.notes:
            self.set_reminder(nid, dialog.chosen())
        dialog.deleteLater()

    def _waiting(self):
        return [n for n in self.alive() if n["remind"] and not n["due"]]

    def _pace(self):
        """Csak várakozó emlékeztetőnél jár az óra; az utolsó percben pontosan az időpontra."""
        waiting = [when(n) for n in self._waiting()] if self.enabled() and not self.over else []
        if not waiting:
            self.clock.stop()
            return
        left = (min(waiting) - datetime.now()).total_seconds() * 1000
        self.clock.start(int(max(200, min(left + 200, REMIND_MS))))

    def remind(self):
        if self.over or not self.enabled():
            return
        now = datetime.now()
        for note in self._waiting():
            if when(note) <= now:
                note["due"] = True
                if self.ctrl.locked:
                    self.ctrl._notify("🔔 " + tr("Emlékeztető"), "", self.ctrl.app_icon, 10000)
                else:
                    text = next((line.strip() for line in note["text"].splitlines() if line.strip()), "")
                    self.ctrl._notify(Own(f"🔔 {name_of(note)}"), Own(text if note["title"].strip() else ""), self.ctrl.app_icon, 10000,
                                      page=self.ctrl.window.home_index)
                note["open"] = True                        # a kártya is előkerül, kiemelt kerettel
                self.apply()
                if note["id"] in self.cards:
                    self.cards[note["id"]].refresh()
                    self.cards[note["id"]].raise_()
                self.later()
        self._pace()

    # --- a telefon böngészőjéből (telefon_listak.py)
    def phone_lists(self) -> list:
        """A pipálható listák, a legutóbb módosított elöl; a szöveges jegyzetek nem mennek ki."""
        out = []
        for note in self.alive() if self.enabled() else ():
            if note["list"]:
                done = set(note["done"])
                out.append({"id": note["id"], "title": note["title"].strip() or "Lista",
                            "color": "rgb({},{},{})".format(*COLORS[note["color"]][1]),
                            "rows": [[n, line.strip(), n in done] for n, line in enumerate(note["text"].split("\n")) if line.strip()]})
        return out

    def from_phone(self, ops=()):
        """Beírja a telefonon tett változásokat, és visszaadja a listák mostani állapotát; None, ha a Kapocs épp kilép."""
        if self.over:
            return None
        missed = 0
        for op in ops if self.enabled() else ():
            note = self.notes.get(op["list"])
            if note is None or note["deleted"] or not note["list"]:
                missed += 1
            elif op["id"] not in note["heard"]:            # a válasz elveszhetett, és a telefon újraküldte
                missed += not self._from_phone(note, op)
                note["heard"] = [*note["heard"], op["id"]][-MOST_HEARD:]
        if ops:
            self.store()
        return {"lists": self.phone_lists(), "off": not self.enabled(), "missed": missed}

    def arrange(self, nid, ticks, drop, add):
        """A másik gépről jött változások (kozos_lista.py): pipák, törölt sorok, új tételek. Nyitott kártyán a kurzor marad."""
        note, card = self.notes[nid], self.cards.get(nid)
        if card is not None:
            for n, on in ticks.items():
                card.body.mark(n, on)
            for n in reversed(drop):
                card.body.drop_row(n)
            for text, on in add:
                card.body.add_row(text)
                card.body.mark(last_row(note["text"].split("\n")), on)
        elif ticks or drop or add:
            done = set(note["done"]) | {n for n, on in ticks.items() if on}
            rows = [[line, n in done and ticks.get(n, True)] for n, line in enumerate(note["text"].split("\n")) if n not in drop]
            n = last_row([line for line, _on in rows]) + 1
            rows[n:n] = [[text, on] for text, on in add]
            self.set(nid, text="\n".join(line for line, _on in rows), done=[n for n, (_line, on) in enumerate(rows) if on])

    def _from_phone(self, note, op) -> bool:
        lines, card, text = note["text"].split("\n"), self.cards.get(note["id"]), op["text"]
        if op["kind"] == "add":
            if not text:
                return False
            if card is not None:
                card.body.add_row(text)
            else:
                n = last_row(lines)
                self.set(note["id"], text="\n".join([*lines[:n + 1], text, *lines[n + 1:]]), done=[k for k in note["done"] if k <= n])
            return True
        same = [n for n, line in enumerate(lines) if line.strip() == text]     # a gépen közben elcsúszhattak a sorok
        if not same:
            return False
        n = same[-1] if op["n"] is None else min(same, key=lambda k: abs(k - op["n"]))
        if card is not None:
            card.body.mark(n, op["done"])
        elif op["done"] != (n in note["done"]):
            self.set(note["id"], done=sorted(set(note["done"]) ^ {n}))
        return True

    # --- küldés
    def send_menu(self, menu, nid):
        ctrl, note = self.ctrl, self.notes[nid]
        text = as_text(note)
        for device in ctrl.kdc.devices():
            menu.addAction(ctrl.phone_icon, device["name"], lambda d=device: ctrl.kdc.share_text(d["id"], text))
        near = list(getattr(ctrl.ls_core, "devices", {}).values()) if ctrl.ls_core is not None else []
        for device in near:
            menu.addAction(ctrl.nearby_icon, f"{device.alias}  ·  Wi-Fi", lambda d=device: ctrl.send_nearby(d, None, text=text))
        if ctrl.ls_core is not None and not near:
            menu.addAction("Wi-Fi-n: most nincs a közelben LocalSend").setEnabled(False)
        menu.addAction(lucide_icon("qr-code", "#5D6166"), "QR-kód a telefon kamerájához…", lambda: self.show_code(nid))
        menu.setEnabled(bool(text) or note["list"])
        if note["list"]:
            menu.addSeparator()
            menu.addAction(lucide_icon("list-checks", "#5D6166"), "Pipálható lista a telefon böngészőjében…",
                           lambda: self.show_web(nid))

    def show_code(self, nid):
        """A telefon kamerája külön alkalmazás nélkül is beolvassa a jegyzet szövegét."""
        text = as_text(self.notes[nid])
        code = self._code(text)
        if code is None:
            QApplication.clipboard().setText(text)
        self._code_dialog(nid, code, "Irányítsd rá a telefon kameráját: a jegyzet szövege megjelenik, és kimásolható."
                          if code is not None else
                          "Ez a jegyzet QR-kódnak túl hosszú, vagy hiányzik a python-qrcode csomag. A szövege a vágólapra került.")

    def show_web(self, nid):
        """A lista címe a telefon böngészőjéhez: ott pipálható és bővíthető, és minden visszakerül ide."""
        web = self.ctrl.web
        paired = sorted(web.sessions().values(), key=lambda s: -s.get("last", 0)) if web.httpd is not None else []
        if not paired:
            box = QMessageBox(QMessageBox.Icon.Information, name_of(self.notes[nid]), tr(
                "Ehhez a telefont egyszer párosítani kell: a Telefon és tablet oldalon kapcsold be a „Kapocs a telefon "
                "böngészőjében” részt, és olvasd be a QR-kódot. Utána a telefonon a Listák lapon látod a listáidat."),
                parent=self.ctrl.window)
            go = box.addButton(tr("Telefon és tablet megnyitása"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(tr("Bezárás"), QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is go:
                self.ctrl.show_window()
                self.ctrl.window.select(self.ctrl.window.phone_index)
            box.deleteLater()
            return
        from .web import TAILSCALE_NET, away_rights, lan_url
        # Amelyik címen a telefont legutóbb használták: a két cím a böngészőnek két külön, külön párosított oldal.
        away = web.tailscale_url() if "lists" in away_rights(self.ctrl.settings) else ""
        try:
            away = away if ip_address(paired[0].get("ip", "")) in TAILSCALE_NET else ""
        except ValueError:
            away = ""
        url = f"{away or lan_url(web.port)}/listak"
        self._code_dialog(nid, self._code(f"{url}#{nid}"), tr(
            "Olvasd be a telefonnal: a lista megnyílik a böngészőben. Ott pipálhatsz és új tételt is írhatsz, "
            "minden változás magától ide is bekerül.") + f"\n\n{url}")

    @staticmethod
    def _code(text):
        from .web import qr_pixmap
        try:
            return qr_pixmap(text, 420) if len(text.encode()) <= 2000 else None
        except Exception:                                  # noqa: BLE001 – a qrcode saját hibája, ha mégsem fér bele
            return None

    def _code_dialog(self, nid, code, text):
        dialog = QDialog(self.ctrl.window)
        dialog.setWindowTitle(name_of(self.notes[nid]))
        lay = QVBoxLayout(dialog)
        if code is not None:
            picture = QLabel()
            picture.setPixmap(code)
            lay.addWidget(picture, 0, Qt.AlignmentFlag.AlignCenter)
        words = QLabel(text)
        words.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        words.setWordWrap(True)
        lay.addWidget(words)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Bezárás")
        buttons.rejected.connect(dialog.reject)
        lay.addWidget(buttons)
        center_over(dialog, self.ctrl.window)
        dialog.exec()
        dialog.deleteLater()

    # --- menük
    def menu(self, card) -> QMenu:
        note, nid, menu = card.note, card.note["id"], QMenu(card)
        if note["list"]:
            menu.addAction("Pipák levétele", lambda: self.set(nid, done=[])).setEnabled(bool(note["done"]))
            menu.addAction("Kipipáltak törlése", lambda: self.drop_done(nid)).setEnabled(bool(note["done"]))
            shared = getattr(self.ctrl, "shared_list", None)
            if shared is not None and shared.on and shared.peers and not note["shared"]:
                menu.addAction("Ez legyen a két gép közös listája", lambda: shared.share(nid))
        menu.addAction("Átalakítás szöveggé" if note["list"] else "Átalakítás pipálható listává",
                       lambda: self.set(nid, list=not note["list"]))
        menu.addSeparator()
        remind = menu.addMenu(lucide_icon("bell", "#5D6166"), "Emlékeztető")
        now = datetime.now()
        for label, at in (("1 óra múlva", now + timedelta(hours=1)), ("Ma 18:00", now.replace(hour=18, minute=0)),
                          ("Holnap 9:00", (now + timedelta(days=1)).replace(hour=9, minute=0)),
                          ("Egy hét múlva 9:00", (now + timedelta(days=7)).replace(hour=9, minute=0))):
            if at > now:
                remind.addAction(label, lambda t=at: self.set_reminder(nid, t.replace(second=0, microsecond=0)))
        remind.addAction("Más időpont…", lambda: self.ask_reminder(nid))
        if note["remind"]:
            remind.addSeparator()
            remind.addAction("Emlékeztető törlése", lambda: self.set_reminder(nid, None))
        menu.addAction(lucide_icon("file-plus", "#5D6166"), "Fájl csatolása…", lambda: self._choose(nid, False))
        menu.addAction(lucide_icon("folder-plus", "#5D6166"), "Mappa csatolása…", lambda: self._choose(nid, True))
        self.send_menu(menu.addMenu(lucide_icon("smartphone", "#5D6166"), "Küldés telefonra"), nid)
        menu.addAction(lucide_icon("copy", "#5D6166"), "Másolás a vágólapra",
                       lambda: QApplication.clipboard().setText(as_text(note)))
        menu.addSeparator()
        for title, rows, key in (("Szín", [(k, label) for k, (label, _rgb) in COLORS.items()], "color"),
                                 ("Áttetszőség", CLEAR, "clear"),
                                 ("Hol látszódjon?", ((None, "A Kapocs felső sávjában"), *LEVELS), "level")):
            part = menu.addMenu(title)
            group = QActionGroup(part)
            for value, label in rows:
                on = value == (None if key == "level" and note["top"] else note[key])
                action = QAction(tr(label), part, checkable=True, checked=on)
                action.triggered.connect(lambda _=False, k=key, v=value: self.fold(nid) if v is None else
                                         self.set(nid, **{k: v}, **({"top": False} if k == "level" else {})))
                group.addAction(action)
                part.addAction(action)
        screens = [s for s in QGuiApplication.screens() if s is not card.screen()] if not note["top"] else []
        for screen in screens:
            menu.addAction(f"{tr('Áthelyezés ide:')} {screen.name()}", lambda s=screen: self._to_screen(nid, s))
        menu.addSeparator()
        menu.addAction("Levétel az asztalról", lambda: self.hide(nid))
        menu.addAction(lucide_icon("trash-2", "#5D6166"), "Jegyzet törlése", lambda: self.delete(nid))
        return menu

    def _to_screen(self, nid, screen):
        self.notes[nid]["screen"] = screen.name()
        self.rebuild(nid)
        self.later()

    def drop_done(self, nid):
        note = self.notes[nid]
        done = set(note["done"])
        self.set(nid, text="\n".join(line for n, line in enumerate(note["text"].split("\n")) if n not in done), done=[])

    def _choose(self, nid, folder):
        parent, start = self.ctrl.window, os.path.expanduser("~")
        paths = [QFileDialog.getExistingDirectory(parent, tr("Mappa csatolása"), start)] if folder else \
            QFileDialog.getOpenFileNames(parent, tr("Fájl csatolása"), start)[0]
        paths = [p for p in paths if p]
        if paths and nid in self.notes:
            self.attach(nid, paths)

    def side_menu(self, parent) -> QMenu:
        """A bal sáv gombjának menüje: új jegyzet, a meglévők és a töröltek."""
        menu = QMenu(parent)
        menu.setToolTipsVisible(True)
        for kind, label, icon in KINDS:
            menu.addAction(lucide_icon(icon, "#5D6166"), label, lambda k=kind: self.new(k))
        notes = self.alive()
        if notes:
            menu.addSeparator()
            for note in notes[:25]:
                action = menu.addAction(self._short(name_of(note)))
                action.setCheckable(True)
                action.setChecked(note["open"])
                action.setToolTip(as_text(note)[:400])
                action.triggered.connect(lambda on, n=note["id"]: self.show(n) if on else self.hide(n))
            menu.addSeparator()
            menu.addAction("Mind megjelenítése", lambda: self.show_all(True)).setEnabled(not all(n["open"] for n in notes))
            menu.addAction("Mind elrejtése", lambda: self.show_all(False)).setEnabled(any(n["open"] for n in notes))
        gone = sorted((n for n in self.notes.values() if n["deleted"]), key=lambda n: -n["deleted"])
        if gone:
            trash = menu.addMenu(lucide_icon("trash-2", "#5D6166"), "Törölt jegyzetek")
            for note in gone[:25]:
                trash.addAction(f"{tr('Visszahozás:')} {self._short(name_of(note))}", lambda n=note["id"]: self.restore(n))
            trash.addSeparator()
            trash.addAction("Végleges törlés…", self.empty_trash)
        return menu

    def popup(self, button):
        menu = self.side_menu(button)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(button.mapToGlobal(QPoint(button.width() + 4, 0)))

    @staticmethod
    def _short(text):
        text = text.replace("&", "&&")
        return text if len(text) <= 42 else text[:41] + "…"

    def fill(self, menu, paths):
        """A fájlkezelő menüjébe: új jegyzet a kijelöltekhez, és a már hozzájuk kapcsoltak."""
        if not self.enabled() or not paths:
            return
        have = {n["id"]: n for p in paths for n in self.attached_to(p)}
        part = menu.addMenu(lucide_icon("notebook-pen", "#5D6166"), "Jegyzetek")
        part.addAction("Új jegyzet ehhez" if len(paths) == 1 else "Új jegyzet ezekhez", lambda: self.new(paths=paths))
        for note in have.values():
            part.addAction(self._short(name_of(note)), lambda n=note["id"]: self.show(n))
        part.menuAction().setText(f"{tr('Jegyzetek')} ({len(have)})" if have else tr("Jegyzetek"))

    def hits(self, hit, mark) -> list:
        """A Kapocs kereső találatai."""
        if not self.enabled():
            return []
        return [hit(name_of(n), "Jegyzet", lambda i=n["id"]: self.show(i), " · ".join(n["text"].split("\n"))[:160],
                    " ".join([n["text"], "jegyzet", *(os.path.basename(x["path"]) for x in n["links"])]), mark("notebook-pen"),
                    weight=-1, key="jegyzet|" + n["id"]) for n in self.alive()]

