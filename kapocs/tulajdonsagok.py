"""Tulajdonságok ablak a fájlkezelőhöz: név, típus, hely, méret (mappánál a tartalommal), dátumok,
tulajdonos és jogosultságok (a sajátjainál módosítható). Több kijelölt elemnél az összesítés."""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403

import grp as _grp
import pwd as _pwd
import stat as _stat
from PyQt6.QtCore import QFileInfo, QMimeDatabase  # noqa: E402
from PyQt6.QtWidgets import QFileIconProvider, QFormLayout, QGridLayout  # noqa: E402

PERM_BITS = (("owner", "Tulajdonos", _stat.S_IRUSR, _stat.S_IWUSR, _stat.S_IXUSR),
             ("group", "Csoport", _stat.S_IRGRP, _stat.S_IWGRP, _stat.S_IXGRP),
             ("other", "Mindenki más", _stat.S_IROTH, _stat.S_IWOTH, _stat.S_IXOTH))


def tree_size(paths, stop=None, progress=None) -> tuple:
    """(bájt, fájlok, mappák) – mappák tartalmával; a szimbolikus linkeket nem követi.
    stop(): igaz, ha abba kell hagyni; progress(bájt, fájlok, mappák): időnként hívja."""
    size = files = dirs = 0
    last = time.monotonic()
    stack = []
    for p in paths:
        try:
            st = os.lstat(p)
        except OSError:
            continue
        if _stat.S_ISDIR(st.st_mode):
            stack.append(p)
        else:
            size += st.st_size
            files += 1
    while stack:
        if stop is not None and stop():
            break
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            dirs += 1
                            stack.append(e.path)
                        else:
                            size += e.stat(follow_symlinks=False).st_size
                            files += 1
                    except OSError:
                        continue
        except OSError:
            continue
        if progress is not None and time.monotonic() - last > 0.2:
            last = time.monotonic()
            progress(size, files, dirs)
    return size, files, dirs


def mode_text(mode: int) -> str:
    """rwxr-xr-x (és a szám, pl. 755)."""
    return f"{_stat.filemode(mode)[1:]}  ({mode & 0o777:03o})"


def owner_name(uid: int) -> str:
    try:
        return _pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


def group_name(gid: int) -> str:
    try:
        return _grp.getgrgid(gid).gr_name
    except KeyError:
        return str(gid)


def size_text(n: int) -> str:
    return f"{human_size(n)}  ({n:,} bájt)".replace(",", " ")


def _when(dt) -> str:
    return dt.toString("yyyy.MM.dd. HH:mm:ss") if dt is not None and dt.isValid() else "–"


class PropertiesDialog(QDialog):
    _sized = pyqtSignal(int, int, int, bool)          # háttérszálból: bájt, fájlok, mappák, kész-e

    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self.paths = [os.path.abspath(p) for p in paths]
        self._stop = False
        self.perm_boxes = {}
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        single = len(self.paths) == 1
        p = self.paths[0]
        info = QFileInfo(p)
        self.setWindowTitle(f"Tulajdonságok – {info.fileName() or p}" if single
                            else f"Tulajdonságok – {len(self.paths)} elem")

        head = QHBoxLayout()
        icon = QLabel()
        ic = QFileIconProvider().icon(info) if single else QIcon.fromTheme("document-multiple")
        icon.setPixmap(ic.pixmap(48, 48))
        head.addWidget(icon)
        title = QLabel(info.fileName() or p if single else f"{len(self.paths)} kijelölt elem")
        f = title.font()
        f.setPointSizeF(f.pointSizeF() * 1.25)
        f.setBold(True)
        title.setFont(f)
        title.setWordWrap(True)
        title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        head.addWidget(title, 1)
        lay.addLayout(head)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        def row(label, text):
            lab = QLabel(text)
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(f"{label}:", lab)
            return lab

        folders = [x for x in self.paths if os.path.isdir(x) and not os.path.islink(x)]
        if single:
            if info.isSymLink():
                kind = "Szimbolikus link"
            elif info.isDir():
                kind = "Mappa"
            else:
                mt = QMimeDatabase().mimeTypeForFile(p)
                kind = f"{mt.comment()}  ({mt.name()})"
            row("Típus", kind)
            if info.isSymLink():
                row("Ide mutat", info.symLinkTarget() or os.readlink(p))
        else:
            row("Típus", f"{len(folders)} mappa, {len(self.paths) - len(folders)} fájl"
                if folders else f"{len(self.paths)} fájl")
        row("Hely", os.path.dirname(p))
        self.size_lab = row("Méret", "Számolás…" if folders else "")
        self.count_lab = row("Tartalom", "Számolás…") if folders else None
        try:
            du = shutil.disk_usage(os.path.dirname(p) or p)
            row("Szabad hely", f"{human_size(du.free)} a {human_size(du.total)}-ból")
        except OSError:
            pass
        if single:
            row("Létrehozva", _when(info.birthTime()))
            row("Módosítva", _when(info.lastModified()))
            row("Megnyitva", _when(info.lastRead()))
        lay.addLayout(form)

        # --- jogosultságok (egy elemnél)
        self.mode = None
        if single:
            try:
                st = os.lstat(p)
            except OSError:
                st = None
            if st is not None and not _stat.S_ISLNK(st.st_mode):
                self.mode = _stat.S_IMODE(st.st_mode)
                box = QGroupBox("Jogosultságok")
                g = QGridLayout(box)
                g.addWidget(QLabel(f"Tulajdonos: <b>{owner_name(st.st_uid)}</b>   "
                                   f"Csoport: <b>{group_name(st.st_gid)}</b>"), 0, 0, 1, 4)
                isdir = _stat.S_ISDIR(st.st_mode)
                for c, t in enumerate(("Olvasás", "Írás", "Belépés" if isdir else "Futtatás"), start=1):
                    g.addWidget(QLabel(t), 1, c)
                mine = st.st_uid == os.getuid()
                for r, (key, label, rb, wb, xb) in enumerate(PERM_BITS, start=2):
                    g.addWidget(QLabel(label), r, 0)
                    for c, bit in enumerate((rb, wb, xb), start=1):
                        cb = QCheckBox()
                        cb.setChecked(bool(self.mode & bit))
                        cb.setEnabled(mine)
                        cb.toggled.connect(self._perm_changed)
                        self.perm_boxes[bit] = cb
                        g.addWidget(cb, r, c)
                self.mode_lab = QLabel(mode_text(self.mode))
                self.mode_lab.setStyleSheet("color: palette(placeholder-text);")
                g.addWidget(self.mode_lab, 5, 0, 1, 4)
                if not mine:
                    note = QLabel("Ez nem a te fájlod, a jogosultságait csak a tulajdonosa "
                                  "(vagy a rendszergazda) módosíthatja.")
                    note.setWordWrap(True)
                    note.setStyleSheet("color: palette(placeholder-text);")
                    g.addWidget(note, 6, 0, 1, 4)
                lay.addWidget(box)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        self._sized.connect(self._on_sized)
        if folders:
            threading.Thread(target=self._measure, daemon=True).start()
        else:
            self._on_sized(*tree_size(self.paths), True)

    # --- méret a háttérben
    def _measure(self):
        def emit(s, f, d, done=False):
            try:
                self._sized.emit(s, f, d, done)
            except RuntimeError:                     # az ablakot közben bezárták
                self._stop = True
        res = tree_size(self.paths, stop=lambda: self._stop, progress=emit)
        emit(*res, True)

    def _on_sized(self, size, files, dirs, done):
        self.size_lab.setText(size_text(size) + ("" if done else "  …"))
        if self.count_lab is not None:
            self.count_lab.setText(f"{files} fájl, {dirs} mappa" + ("" if done else "  …"))

    def done(self, r):
        self._stop = True
        super().done(r)

    # --- jogosultságok
    def new_mode(self) -> int:
        m = self.mode & ~0o777
        for bit, cb in self.perm_boxes.items():
            if cb.isChecked():
                m |= bit
        return m

    def _perm_changed(self, *_):
        self.mode_lab.setText(mode_text(self.new_mode()))

    def accept(self):
        if self.mode is not None and self.perm_boxes:
            m = self.new_mode()
            if m != self.mode:
                try:
                    os.chmod(self.paths[0], m)
                except OSError as e:
                    QMessageBox.warning(self, APP_NAME, f"Nem sikerült módosítani a jogosultságokat:\n"
                                                        f"{e.strerror or e}")
                    return
        super().accept()


__all__ = [n for n in list(globals()) if not n.startswith("__")]
