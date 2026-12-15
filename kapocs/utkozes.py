"""Másolás és áthelyezés: mi legyen, ha a célban már van ugyanilyen nevű elem; és húzás egy mappára."""
import os

from PyQt6.QtCore import QEvent, QObject, QRect, Qt
from PyQt6.QtWidgets import QCheckBox, QMessageBox, QRubberBand

from .common import APP_NAME, local_paths_from_mime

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


def same_item(a, b) -> bool:
    try:
        return os.path.samestat(os.lstat(a), os.lstat(b))
    except OSError:
        return False


def conflicts(paths, dest, move) -> list:
    """Azok a források, amelyeknek a neve a célmappában már foglalt."""
    found = []
    for path in map(os.path.normpath, paths):
        target = os.path.join(dest, os.path.basename(path))
        if os.path.lexists(target) and not (move and same_item(path, target)):
            found.append(path)
    return found


def ask(parent, path, dest, more):
    """("rename" | "overwrite" | "skip" | None, vonatkozik-e a többire). None: az egész művelet elmarad."""
    name = os.path.basename(path)
    target = os.path.join(dest, name)
    folder = os.path.isdir(path) and not os.path.islink(path)
    new = os.path.basename(lettered_path(dest, name, folder))
    text = f"„{name}” már van ebben a mappában:\n{dest}\n\n"
    if same_item(path, target):
        text += "Ugyanezt az elemet másolod. Felülírásnál marad, ahogy van."
    elif folder and os.path.isdir(target):
        text += ("Felülírásnál a két mappa összeolvad: az azonos nevű fájlok helyére a most másoltak kerülnek, "
                 "a többi megmarad.")
    else:
        text += "Felülírásnál a régi tartalma elvész."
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
    box.exec()
    choice = {rename: "rename", overwrite: "overwrite", skip: "skip"}.get(box.clickedButton())
    result = choice, bool(every is not None and every.isChecked())
    box.deleteLater()
    return result


def transfer(ops, parent, paths, dest, move, asker=None) -> bool:
    """Másolás / áthelyezés, ütközésnél kérdéssel. False: nem indult el."""
    paths = [os.path.normpath(p) for p in paths]
    policy = {}
    # Sorba állításkor is most kérdez. Ha a név csak később, egy előtte álló művelettől lesz foglalt,
    # az elem számozott nevet kap: kérdés nélkül semmit nem ír felül.
    clash = conflicts(paths, dest, move)
    for number, path in enumerate(clash):
        if path in policy:
            continue
        choice, every = (asker or ask)(parent, path, dest, len(clash) - number - 1)
        if choice is None:
            return False
        policy[path] = choice
        if every:
            policy.update({other: choice for other in clash[number + 1:]})
            break
    todo = [p for p in paths if policy.get(p) != "skip"]
    return bool(todo) and ops.run(todo, dest, move, policy)


class FolderDrop(QObject):
    """A listában megfogott elemek egy mappára húzva oda kerülnek (Ctrl: másolás)."""

    def __init__(self, view, model, start):
        super().__init__(view)
        self.view, self.model, self.start = view, model, start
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

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.DragLeave:
            self.mark.hide()
            return False
        if kind not in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop):
            return False
        if event.source() is not self.view:
            return False                                 # máshonnan jött: a nézet dönt róla
        paths = local_paths_from_mime(event.mimeData())
        folder, rect = self.target(event.position().toPoint(), paths)
        # Másolásként fogadjuk el, hogy a nézet ne próbálja meg maga törölni a forrást.
        event.setDropAction(Qt.DropAction.CopyAction)
        if kind == QEvent.Type.DragEnter:
            event.accept()
        elif kind == QEvent.Type.DragMove:
            self.mark.setGeometry(rect)
            self.mark.setVisible(bool(folder))
            event.accept() if folder else event.ignore()
        else:
            self.mark.hide()
            if not folder or not paths:
                event.ignore()
                return True
            event.accept()
            copy = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            self.start(paths, folder, not copy)
        return True
