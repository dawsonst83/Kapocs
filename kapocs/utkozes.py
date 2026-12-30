"""Másolás és áthelyezés: mi legyen, ha a célban már van ugyanilyen nevű elem; és húzás egy mappára."""
import os

from PyQt6.QtCore import QEvent, QObject, QRect, Qt
from PyQt6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QGridLayout, QLabel, QLineEdit, QMessageBox,
                             QRubberBand)

from .common import APP_NAME, local_paths_from_mime
from .elemek import center_over
from .nyelv import tr
from .uveguzenet import question_tile

DOUBLE = (".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst")


def split_name(name, folder=False):
    """(név, kiterjesztés) – mappánál és rejtett fájlnál nincs kiterjesztés."""
    if folder:
        return name, ""
    for ext in DOUBLE:
        if name.lower().endswith(ext) and len(name) > len(ext):
            return name[:-len(ext)], name[-len(ext):]
    return os.path.splitext(name)


def _suffixes():
    letters = "abcdefghijklmnopqrstuvwxyz"
    yield from letters
    number = 2
    while True:
        for letter in letters:
            yield f"{letter}{number}"
        number += 1


def lettered_path(dest, name, folder=False, taken=()):
    """„Mappa 1” → „Mappa 1a”, ha az is foglalt, „Mappa 1b”…"""
    base, ext = split_name(name, folder)
    for suffix in _suffixes():
        path = os.path.join(dest, f"{base}{suffix}{ext}")
        if path not in taken and not os.path.lexists(path):
            return path


def distinct_names(paths, dest, move, names=None) -> dict:
    """A különböző mappákból jött, azonos nevű elemek közül a másodiktól mindegyik új nevet kap. Különben a célban
    egymást írnák felül, áthelyezéskor pedig az egyik végleg elveszne."""
    out, wanted = dict(names or {}), {}
    for path in dict.fromkeys(paths):
        if move and path not in out and os.path.dirname(path) == os.path.normpath(dest):
            wanted.setdefault(os.path.basename(path), path)            # ez a helyén marad, a neve foglalt
    for path in dict.fromkeys(paths):
        name = out.get(path) or os.path.basename(path)
        if wanted.setdefault(name, path) == path:
            continue
        base, ext = split_name(name, os.path.isdir(path) and not os.path.islink(path))
        others = {out.get(p) or os.path.basename(p) for p in paths}
        out[path] = next(new for new in (f"{base}{suffix}{ext}" for suffix in _suffixes())
                         if new not in wanted and new not in others)
        wanted[out[path]] = path
    return out


def same_item(a, b) -> bool:
    try:
        return os.path.samestat(os.lstat(a), os.lstat(b))
    except OSError:
        return False


def conflicts(paths, dest, move, names=None) -> list:
    """Azok a források, amelyeknek a neve a célmappában már foglalt."""
    found = []
    for path in map(os.path.normpath, paths):
        target = os.path.join(dest, (names or {}).get(path) or os.path.basename(path))
        if os.path.lexists(target) and not (move and same_item(path, target)):
            found.append(path)
    return found


class TransferDialog(QDialog):
    """Egy elem másolása / áthelyezése: hova kerül, és milyen néven. Az Enter rögtön indítja."""

    def __init__(self, parent, verb, path, dest):
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        old = os.path.basename(path)
        lay = QGridLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setHorizontalSpacing(14)
        lay.setVerticalSpacing(8)
        icon = QLabel()
        icon.setPixmap(question_tile(self.devicePixelRatioF()))
        lay.addWidget(icon, 0, 0, 3, 1, Qt.AlignmentFlag.AlignTop)
        text = QLabel(f"{verb} ide: {dest}?")
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setWordWrap(True)
        lay.addWidget(text, 0, 1)
        hint = QLabel("Név (itt át is nevezheted):")
        lay.addWidget(hint, 1, 1)
        self.edit = QLineEdit(old)
        self.edit.setAccessibleName("Név")
        self.edit.setMinimumWidth(max(420, min(820, self.edit.fontMetrics().horizontalAdvance(old) + 40)))
        lay.addWidget(self.edit, 2, 1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Yes | QDialogButtonBox.StandardButton.No)
        self.yes = self.buttons.button(QDialogButtonBox.StandardButton.Yes)
        self.yes.setText("Igen")
        self.yes.setDefault(True)
        self.buttons.button(QDialogButtonBox.StandardButton.No).setText("Nem")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons, 3, 0, 1, 2)
        self.edit.textChanged.connect(lambda _t: self.yes.setEnabled(bool(self.name())))
        self.edit.setFocus()
        self.edit.setSelection(0, len(split_name(old, os.path.isdir(path))[0]))      # a kiterjesztés maradjon

    def name(self) -> str:
        """A beírt név; üres, ha nem használható."""
        text = self.edit.text().strip()
        return "" if text in (".", "..") or "/" in text or "\0" in text or len(text.encode()) > 255 else text


def ask_transfer(parent, verb, path, dest, page=None):
    """(induljon-e, új név). Az új név üres, ha nem változott."""
    dlg = TransferDialog(parent, verb, path, dest)
    center_over(dlg, page)
    ok = dlg.exec() == QDialog.DialogCode.Accepted
    name = dlg.name()
    dlg.deleteLater()
    return ok, name if name != os.path.basename(path).strip() else ""


def ask(parent, path, dest, more, page=None, name=None):
    """("rename" | "overwrite" | "skip" | None, vonatkozik-e a többire). None: az egész művelet elmarad."""
    name = name or os.path.basename(path)
    target = os.path.join(dest, name)
    folder = os.path.isdir(path) and not os.path.islink(path)
    new = os.path.basename(lettered_path(dest, name, folder))
    text = f"„{name}” már van ebben a mappában:\n{dest}\n\n"
    if same_item(path, target):
        text += tr("Ugyanezt az elemet másolod. Felülírásnál marad, ahogy van.")
    elif folder and os.path.isdir(target):
        text += (tr("Felülírásnál a két mappa összeolvad: az azonos nevű fájlok helyére a most másoltak kerülnek, "
                 "a többi megmarad."))
    else:
        text += tr("Felülírásnál a régi tartalma elvész.")
    box = QMessageBox(QMessageBox.Icon.Question, APP_NAME, text, parent=parent)
    rename = box.addButton(f"Átnevezés erre: {new}", QMessageBox.ButtonRole.AcceptRole)
    overwrite = box.addButton("Felülírás", QMessageBox.ButtonRole.DestructiveRole)
    skip = box.addButton("Kihagyás", QMessageBox.ButtonRole.ActionRole)
    cancel = box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(rename)
    box.setEscapeButton(cancel)
    every = None
    if more:
        every = QCheckBox(f"A többi ütközésnél is ({more})")
        box.setCheckBox(every)
    center_over(box, page)
    box.exec()
    choice = {rename: "rename", overwrite: "overwrite", skip: "skip"}.get(box.clickedButton())
    result = choice, bool(every is not None and every.isChecked())
    box.deleteLater()
    return result


def transfer(ops, parent, paths, dest, move, asker=None, names=None) -> bool:
    """Másolás / áthelyezés, ütközésnél kérdéssel. names: {forrás: új név}. False: nem indult el."""
    names = {os.path.normpath(path): name for path, name in (names or {}).items() if name}
    paths = [os.path.normpath(p) for p in paths]
    names = distinct_names(paths, dest, move, names)
    policy = {}
    if asker is None:                                 # a kérdés annak az oldalnak a közepén, ahonnan indult
        def asker(parent, path, *args):
            return ask(parent, path, *args, page=ops.parent(), name=names.get(path))
    # Sorba állításkor is most kérdez. Ha a név csak később, egy előtte álló művelettől lesz foglalt,
    # az elem számozott nevet kap: kérdés nélkül semmit nem ír felül.
    clash = conflicts(paths, dest, move, names)
    for number, path in enumerate(clash):
        if path in policy:
            continue
        choice, every = asker(parent, path, dest, len(clash) - number - 1)
        if choice is None:
            return False
        policy[path] = choice
        if every:
            policy.update({other: choice for other in clash[number + 1:]})
            break
    todo = [p for p in paths if policy.get(p) != "skip"]
    return bool(todo) and ops.run(todo, dest, move, policy, **({"names": names} if names else {}))


class FolderDrop(QObject):
    """A listában megfogott elemek egy mappára húzva oda kerülnek (Ctrl: másolás)."""

    def __init__(self, view, model, start, peers=None, here=None):
        """peers(): a másik panel nézetei, ahonnan húzni lehet; here(): a megnyitott mappa, az üres helyre ejtéshez."""
        super().__init__(view)
        self.view, self.model, self.start = view, model, start
        self.peers, self.here = peers, here
        self.fx = None                                   # a fájlkezelő üvegeffektjei (fajleffektek.GlassFx)
        self.mark = QRubberBand(QRubberBand.Shape.Rectangle, view.viewport())
        view.viewport().setAcceptDrops(True)
        view.viewport().installEventFilter(self)

    def target(self, pos, paths):
        index = self.view.indexAt(pos)
        if not index.isValid():
            return "", QRect()
        index = index.siblingAtColumn(0)
        path = os.path.normpath(self.model.filePath(index))
        if not os.path.isdir(path):
            return "", QRect()
        for source in map(os.path.normpath, paths):
            if path == source or path.startswith(source + os.sep):
                return "", QRect()
        return path, self.view.visualRect(index)

    def open_folder(self, paths):
        """A panel megnyitott mappája, ha oda ejteni értelmes."""
        folder = os.path.normpath(self.here()) if self.here else ""
        for source in map(os.path.normpath, paths):
            if os.path.dirname(source) == folder or folder == source or folder.startswith(source + os.sep):
                return ""
        return folder

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.DragLeave:
            self.mark.hide()
            if self.fx is not None:
                self.fx.leave()
            return False
        if kind not in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop):
            return False
        foreign = event.source() is not self.view
        shelf = getattr(event.source(), "is_shelf", False)          # a Kapocs polcáról (polc.py)
        if foreign and (self.peers is None or not shelf and event.source() not in self.peers()):
            return False                                 # máshonnan jött: a nézet dönt róla
        paths = local_paths_from_mime(event.mimeData())
        spot = event.position().toPoint()
        folder, rect = self.target(spot, paths)
        whole = foreign and not folder
        if whole:
            folder, rect = self.open_folder(paths), self.view.viewport().rect()
        # Másolásként fogadjuk el, hogy a nézet ne próbálja meg maga törölni a forrást.
        event.setDropAction(Qt.DropAction.CopyAction)
        if kind == QEvent.Type.DragEnter:
            event.accept()
        elif kind == QEvent.Type.DragMove:
            self.mark.setGeometry(rect)
            if self.fx is not None:
                self.fx.dragged(self.view, spot)
            drawn = self.fx is not None and self.fx.hover(self.view, self.model, spot, folder, rect, paths, whole)
            self.mark.setVisible(bool(folder) and not drawn)
            event.accept() if folder else event.ignore()
        else:
            self.mark.hide()
            if not folder or not paths:
                if self.fx is not None:
                    self.fx.leave()
                event.ignore()
                return True
            event.accept()
            copy = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            if shelf:                                    # onnan csak a Shift helyez át: az eredeti helye nem látszik
                copy = not event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            if self.fx is not None:
                self.fx.leave()
            self.start(paths, folder, not copy)
        return True
