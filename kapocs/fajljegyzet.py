"""Szöveges fájl a kis előnézetben: kijelölés, másolás, törlés, javítás. A fájlba csak a Mentés gomb ír."""
import os
import shutil
import stat
import tempfile
from dataclasses import dataclass

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QKeySequence, QShortcut
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .elemek import confirm

EDIT_BYTES = 512 * 1024          # ennél nagyobb fájlnak csak az eleje látszik, és nem szerkeszthető
HEAD_BYTES = 6000
LONG_LINE = 20_000               # ilyen hosszú sorok tördelése megakasztaná az ablakot
BOM = b"\xef\xbb\xbf"


@dataclass
class TextFile:
    path: str
    text: str
    note: str = ""               # miért nem szerkeszthető; üresen szerkeszthető
    bom: bool = False
    crlf: bool = False
    stamp: tuple = ()

    def head(self) -> str:
        """Az eleje a nagyítónak, ami csak kirajzolja."""
        return "\n".join(line[:200].expandtabs(4) for line in self.text[:HEAD_BYTES].splitlines()[:40])


class Changed(Exception):
    """A fájlt a megnyitása óta más is módosította."""


def stamp_of(path) -> tuple:
    info = os.stat(path)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def read_text(path):
    """TextFile, vagy None, ha nem UTF-8 szöveg. Háttérszálon fut."""
    stamp = stamp_of(path)
    with open(path, "rb") as stream:
        raw = stream.read(EDIT_BYTES + 1)
    whole = len(raw) <= EDIT_BYTES
    if b"\0" in raw:
        return None
    bom, data = raw.startswith(BOM), raw.removeprefix(BOM)
    if not whole:
        data = data[:HEAD_BYTES]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:                          # a beolvasott rész egy betű közepén is érhet véget
        if whole or e.start <= len(data) - 4:
            return None
        text = data[:e.start].decode("utf-8")
    if not whole:
        return TextFile(path, _short(text), "Nagy fájl: csak az eleje látszik")
    if max(map(len, text.split("\n"))) > LONG_LINE:
        return TextFile(path, _short(text[:HEAD_BYTES]), "Hosszú sorok: csak az eleje látszik")
    crlf = "\r\n" in text and text.count("\n") == text.count("\r\n")
    if crlf:
        text = text.replace("\r\n", "\n")
    note = ""
    if any(ch in text for ch in "\r\u2028\u2029\ufdd0\ufdd1"):       # ezeket a szövegmező átírná
        note = "Vegyes sorvégek: csak olvasható"
    elif not os.access(path, os.W_OK):
        note = "Csak olvasható fájl"
    return TextFile(path, text, note, bom, crlf, stamp)


def _short(text) -> str:
    return "\n".join(line[:2000] for line in text.splitlines())


def write_text(file: TextFile, text, force=False) -> TextFile:
    """A teljes új tartalom előbb egy ideiglenes fájlba kerül, így félbeszakadt mentés nem ronthatja el az eredetit."""
    path = os.path.realpath(file.path)                       # a szimbolikus link megmarad
    now = stamp_of(path)
    if now != file.stamp and not force:
        raise Changed(path)
    data = (BOM if file.bom else b"") + (text.replace("\n", "\r\n") if file.crlf else text).encode("utf-8")
    info = os.stat(path)
    if not os.access(path, os.W_OK):
        raise PermissionError(13, "A fájl csak olvasható", path)
    temp = None
    try:
        if info.st_nlink == 1 and info.st_uid == os.getuid():
            handle, temp = tempfile.mkstemp(prefix=".kapocs-", dir=os.path.dirname(path))
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            shutil.copystat(path, temp)
            os.chmod(temp, stat.S_IMODE(info.st_mode))
            os.utime(temp)
            os.replace(temp, path)
            temp = None
        else:                                                # más tulajdonos vagy több név: a csere ezt elrontaná
            _write_over(path, data)
    finally:
        if temp is not None:
            os.unlink(temp)
    return TextFile(file.path, text, "", file.bom, file.crlf, stamp_of(path))


def _write_over(path, data):
    with open(path, "r+b") as stream:
        stream.write(data)
        stream.truncate()
        stream.flush()
        os.fsync(stream.fileno())


class TextPad(QWidget):
    """A szövegmező és alatta egy vékony sor: nagy előnézet, állapot, Elvetés, Mentés."""
    changed = pyqtSignal(bool)                               # van-e mentetlen módosítás
    big_wanted = pyqtSignal()
    left = pyqtSignal()                                      # Esc: vissza a fájlokhoz

    def __init__(self, parent):
        super().__init__(parent)
        self.file, self.was_dirty = None, False
        self.setObjectName("textPad")
        self.setCursor(Qt.CursorShape.ArrowCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.edit = QPlainTextEdit()
        self.edit.setAccessibleName("Szöveg")
        self.edit.setProperty("keepColor", True)             # a Folyékony üveg stílus világosra festené
        self.edit.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self.edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.edit.setTabChangesFocus(False)
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSizeF(max(8.0, self.font().pointSizeF() * .88))
        self.edit.setFont(font)
        self.edit.setTabStopDistance(4 * self.edit.fontMetrics().horizontalAdvance(" "))
        self.edit.document().modificationChanged.connect(self._modified)
        lay.addWidget(self.edit, 1)
        row = QHBoxLayout()
        row.setContentsMargins(2, 0, 2, 0)
        row.setSpacing(6)
        self.note = QLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        def button(text, tip, fn):
            b = QPushButton(text)
            b.setProperty("keepColor", True)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(fn)
            return b
        self.big = button("Nagyban", "Nagy előnézet", self.big_wanted.emit)
        self.drop = button("Elvetés", "A módosítások elvetése, a fájl marad, ahogy volt", self.revert)
        self.keep = button("Mentés", "Mentés a fájlba (Ctrl+S)", self.save)
        for widget, stretch in ((self.big, 0), (self.note, 1), (self.drop, 0), (self.keep, 0)):
            row.addWidget(widget, stretch)
        lay.addLayout(row)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Esc"), self, activated=self.left.emit,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.setStyleSheet(
            "QPlainTextEdit { color: #E8F6FB; background: rgba(6,24,34,190); border: 0; border-radius: 6px; padding: 4px;"
            " selection-color: #FFFFFF; selection-background-color: #1E9BA8; }"
            "QLabel { color: #D5EAF2; background: transparent; font-size: 12px; }"
            "QPushButton { color: #F2FBFF; background: rgba(255,255,255,38); border: 1px solid rgba(255,255,255,110);"
            " border-radius: 10px; padding: 1px 10px; min-height: 18px; font-size: 12px; }"
            "QPushButton:hover { background: rgba(255,255,255,75); }"
            "QScrollBar:vertical { background: transparent; border: 0; width: 9px; margin: 2px; }"
            "QScrollBar::handle { background: rgba(255,255,255,100); border-radius: 2px; min-height: 24px; }"
            "QScrollBar::add-line, QScrollBar::sub-line { height: 0; }"
            "QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }")
        self.hide()

    def text(self) -> str:
        """A toPlainText a nem törhető szóközt sima szóközre cserélné, ez nem."""
        return self.edit.document().toRawText().replace("\u2029", "\n")

    def dirty(self) -> bool:
        return self.file is not None and self.edit.document().isModified()

    def open(self, file: TextFile):
        self.file = file
        self.edit.setPlainText(file.text)
        if not file.note and self.text() != file.text:       # amit a mező nem tud változatlanul visszaadni, azt ne írja felül
            file.note = "Különleges jelek: csak olvasható"
        self.edit.setReadOnly(bool(file.note))
        # csak olvashatóan is lehessen egérrel és billentyűvel kijelölni, másolni
        self.edit.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction if not file.note else
                                          Qt.TextInteractionFlag.TextSelectableByMouse
                                          | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.edit.document().setModified(False)
        self._modified(False)

    def shut(self):
        self.file = None
        self.edit.clear()
        self.edit.document().setModified(False)
        self.hide()

    def _modified(self, on):
        on = bool(on and self.file is not None)
        self.keep.setVisible(on)
        self.drop.setVisible(on)
        self.say(f"● {os.path.basename(self.file.path)}" if on else self.file.note if self.file else "")
        if on != self.was_dirty:
            self.was_dirty = on
            self.changed.emit(on)

    def say(self, text):
        self.note.setText(text)
        self.note.setToolTip(text)

    def revert(self):
        if self.file is not None:
            self.open(self.file)

    def save(self) -> bool:
        if not self.dirty():
            return True
        name = os.path.basename(self.file.path)
        try:
            try:
                self.file = write_text(self.file, self.text())
            except Changed:
                if not confirm(self.window(), f"A fájlt közben más is módosította: {name}\n\n"
                                              "Felülírod a mostani szövegeddel?"):
                    return False
                self.file = write_text(self.file, self.text(), force=True)
        except FileNotFoundError:
            self.say("⚠ A fájl már nincs a helyén")
            return False
        except OSError as e:
            self.say(f"⚠ Nem sikerült menteni: {e.strerror or e}")
            return False
        self.edit.document().setModified(False)
        self.say("Mentve")
        return True
