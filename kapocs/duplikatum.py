"""Duplikált fájlok keresése egy megadott mappában vagy egész meghajtón (képek, videók vagy minden).
Tartalom szerint hasonlít: előbb méret, aztán az eleje+vége, végül a teljes fájl ellenőrzőösszege
(BLAKE2) – így az átnevezett másolatokat is megtalálja. A törlés alapból a Kukába történik, és egy
csoportból mindig megmarad legalább egy példány."""
from .kezdolap import *  # noqa: F401,F403
from .fajlkezelo import *  # noqa: F401,F403
import hashlib as _hashlib
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem, QHeaderView, QComboBox

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff",
             ".raw", ".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2", ".avif", ".jxl"}
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".mpg", ".mpeg",
             ".3gp", ".ts", ".mts", ".m2ts", ".vob", ".ogv"}
KINDS = [("Képek és videók", IMAGE_EXT | VIDEO_EXT, 1),
         ("Csak képek", IMAGE_EXT, 1),
         ("Csak videók", VIDEO_EXT, 1),
         ("Minden fájl (100 KB fölött)", None, 100 * 1024)]
SKIP_DIRS = {"/proc", "/sys", "/dev", "/run", "/tmp", "/var/lib/docker"}
PART = 64 * 1024


def _hash(path, part=False):
    h = _hashlib.blake2b(digest_size=20)
    with open(path, "rb") as f:
        if part:
            h.update(f.read(PART))
            try:
                f.seek(-PART, os.SEEK_END)
            except OSError:
                pass
            h.update(f.read(PART))
        else:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
    return h.hexdigest()


def find_duplicates(root, exts=None, min_size=1, progress=None, stop=None):
    """Duplikátum-csoportok: [[útvonal, …], …] – minden csoportban azonos tartalmú fájlok,
    a legrégebbi (módosítási idő), azon belül a legrövidebb útvonal elöl.
    progress(szöveg, kész, összes); stop: threading.Event a megszakításhoz."""
    by_size, seen_inode = {}, set()
    scanned = 0
    root = os.path.normpath(root)
    for dirpath, dirs, files in os.walk(root, onerror=lambda e: None):
        if stop is not None and stop.is_set():
            return []
        dirs[:] = [d for d in dirs if os.path.join(dirpath, d) not in SKIP_DIRS
                   and not os.path.islink(os.path.join(dirpath, d))]
        for n in files:
            if exts is not None and os.path.splitext(n)[1].lower() not in exts:
                continue
            p = os.path.join(dirpath, n)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if not stat_is_file(st) or st.st_size < min_size:
                continue
            key = (st.st_dev, st.st_ino)
            if key in seen_inode:                  # ugyanannak a fájlnak egy másik neve (hard link)
                continue
            seen_inode.add(key)
            by_size.setdefault(st.st_size, []).append((p, st.st_mtime))
            scanned += 1
            if progress and scanned % 500 == 0:
                progress(f"Fájlok összegyűjtése… {scanned} db", 0, 0)
    cands = [g for g in by_size.values() if len(g) > 1]
    total = sum(len(g) for g in cands)
    done = 0
    groups = []
    for g in cands:
        n, cur = len(g), g
        for quick in (True, False):                 # előbb gyors (eleje+vége), aztán teljes
            buckets = {}
            for p, mt in cur:
                if stop is not None and stop.is_set():
                    return []
                try:
                    buckets.setdefault(_hash(p, part=quick), []).append((p, mt))
                except OSError:
                    pass
            cur = [x for b in buckets.values() if len(b) > 1 for x in b]
            if not cur:
                break
            if not quick:
                for b in buckets.values():
                    if len(b) > 1:
                        b.sort(key=lambda x: (x[1], len(x[0]), x[0]))
                        groups.append([p for p, _ in b])
        done += n
        if progress:
            progress("Összehasonlítás…", done, total)

    def waste(b):
        try:
            return os.path.getsize(b[0]) * (len(b) - 1)
        except OSError:
            return 0
    groups.sort(key=lambda b: -waste(b))
    return groups


def stat_is_file(st):
    import stat as _stat
    return _stat.S_ISREG(st.st_mode)


def trash_or_delete(paths, permanent=False):
    """Kukába (vagy véglegesen); visszaadja (sikeres darab, felszabadult bájt, hibák)."""
    ok, freed, errs = 0, 0, []
    for p in paths:
        try:
            size = os.path.getsize(p)
            if permanent:
                os.remove(p)
            else:
                res = QFile.moveToTrash(p)
                if not (res[0] if isinstance(res, tuple) else res):
                    raise OSError("nem sikerült a Kukába tenni")
            ok += 1
            freed += size
        except OSError as e:
            errs.append(f"{os.path.basename(p)}: {e}")
    return ok, freed, errs


class _DupBridge(QObject):
    progress = pyqtSignal(str, int, int)
    done = pyqtSignal(list)


class DupCard(HCard):
    """„Duplikált fájlok” kártya a Tisztítás oldal alján."""

    def __init__(self, ctrl, parent=None):
        super().__init__("Duplikált fájlok", "layout-grid", parent)
        self.ctrl = ctrl
        self.stop_ev = None
        self.bridge = _DupBridge()
        self.bridge.progress.connect(self._progress)
        self.bridge.done.connect(self._done)
        hint = QLabel("Add meg, hol keressen: egy mappát vagy egy egész meghajtót. "
                      "A fájlokat tartalom szerint hasonlítja össze, így az átnevezett másolatokat is megtalálja.")
        hint.setProperty("muted", True)
        hint.setWordWrap(True)
        self.lay.addWidget(hint)

        row = QHBoxLayout()
        self.path = QLineEdit(os.path.expanduser("~"))
        self.path.setPlaceholderText("Mappa vagy meghajtó, pl. /mnt/samsung")
        row.addWidget(self.path, 1)
        b = QPushButton("Tallózás…")
        b.clicked.connect(self._browse)
        row.addWidget(b)
        self.drive = QComboBox()
        self.drive.setToolTip("Egy egész meghajtó kiválasztása")
        self.drive.activated.connect(self._pick_drive)
        row.addWidget(self.drive)
        self.lay.addLayout(row)

        row = QHBoxLayout()
        self.kind = QComboBox()
        for name, _e, _m in KINDS:
            self.kind.addItem(name)
        row.addWidget(self.kind)
        self.go = QPushButton("Keresés")
        self.go.clicked.connect(self.start)
        row.addWidget(self.go)
        self.stop_btn = QPushButton("Megállítás")
        self.stop_btn.clicked.connect(self.stop)
        self.stop_btn.hide()
        row.addWidget(self.stop_btn)
        row.addStretch(1)
        self.lay.addLayout(row)

        self.status = QLabel("")
        self.status.setProperty("muted", True)
        self.status.setWordWrap(True)
        self.lay.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setFixedHeight(14)
        self.bar.hide()
        self.lay.addWidget(self.bar)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Fájl", "Méret", "Módosítva"])
        self.tree.setMinimumHeight(260)
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        # jól látható jelölőnégyzet: üres = megmarad, piros pipa = törlésre jelölve
        self.tree.setStyleSheet(
            "QTreeWidget::indicator { width: 15px; height: 15px; border-radius: 4px;"
            " border: 1.5px solid #8A939C; background: #FFFFFF; }"
            "QTreeWidget::indicator:checked { border: 1.5px solid #C0392B; background: #E5574A; }")
        self.tree.itemChanged.connect(lambda *_: self._update_sel())
        self.tree.itemDoubleClicked.connect(self._open_item)
        self.tree.hide()
        self.lay.addWidget(self.tree)

        row = QHBoxLayout()
        self.sel = QLabel("")
        self.sel.setProperty("muted", True)
        row.addWidget(self.sel, 1)
        self.trash_btn = QPushButton("Kijelöltek a Kukába")
        self.trash_btn.clicked.connect(lambda: self.remove(False))
        row.addWidget(self.trash_btn)
        self.del_btn = QPushButton("Végleges törlés")
        self.del_btn.clicked.connect(lambda: self.remove(True))
        row.addWidget(self.del_btn)
        self.actions = QWidget()
        self.actions.setLayout(row)
        self.actions.hide()
        self.lay.addWidget(self.actions)
        self._fill_drives()

    # --- hely kiválasztása
    def _fill_drives(self):
        self.drive.clear()
        self.drive.addItem("Meghajtó…", "")
        for d in mounted_drives():
            self.drive.addItem(f"{d.label}  ({d.path})", d.path)

    def _pick_drive(self, i):
        p = self.drive.itemData(i)
        if p:
            self.path.setText(p)
        self.drive.setCurrentIndex(0)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self.window(), "Hol keressek duplikátumokat?",
                                             self.path.text() or os.path.expanduser("~"))
        if d:
            self.path.setText(d)

    def showEvent(self, e):
        super().showEvent(e)
        self._fill_drives()

    # --- keresés
    def start(self):
        root = os.path.expanduser(self.path.text().strip())
        if not os.path.isdir(root):
            self.status.setText("⚠ Nincs ilyen mappa.")
            return
        _n, exts, min_size = KINDS[self.kind.currentIndex()]
        self.stop_ev = threading.Event()
        self.tree.clear()
        self.tree.hide()
        self.actions.hide()
        self.go.setEnabled(False)
        self.stop_btn.show()
        self.bar.setValue(0)
        self.bar.show()
        self.status.setText("Fájlok összegyűjtése…")
        ev = self.stop_ev

        def work():
            groups = find_duplicates(root, exts, min_size,
                                     lambda t, d, n: self._emit(self.bridge.progress, t, d, n), ev)
            self._emit(self.bridge.done, groups if not ev.is_set() else [None])
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _emit(sig, *a):
        try:
            sig.emit(*a)
        except RuntimeError:
            pass

    def stop(self):
        if self.stop_ev:
            self.stop_ev.set()

    def _progress(self, text, done, total):
        if total:
            pct = done * 100 // total
            self.bar.setRange(0, 100)
            self.bar.setValue(pct)
            self.status.setText(f"{text} {pct}%")
        else:
            self.bar.setRange(0, 0)                    # még nem tudni, mennyi lesz: futó csík
            self.status.setText(text)

    def _done(self, groups):
        self.go.setEnabled(True)
        self.stop_btn.hide()
        self.bar.hide()
        if groups == [None]:
            self.status.setText("Megállítva.")
            return
        if not groups:
            self.status.setText("✨ Nincs duplikált fájl.")
            return
        self.tree.blockSignals(True)
        waste = 0
        for g in groups:
            try:
                size = os.path.getsize(g[0])
            except OSError:
                continue
            waste += size * (len(g) - 1)
            top = QTreeWidgetItem([f"{len(g)} példány · {os.path.basename(g[0])}", human_size(size), ""])
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            top.setFirstColumnSpanned(False)
            for i, p in enumerate(g):
                try:
                    mt = datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y.%m.%d %H:%M")
                except OSError:
                    mt = ""
                ch = QTreeWidgetItem([p, human_size(size), mt])
                ch.setData(0, Qt.ItemDataRole.UserRole, p)
                ch.setToolTip(0, p + ("\n(megtartandó – a legrégebbi)" if i == 0 else ""))
                ch.setFlags(ch.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                ch.setCheckState(0, Qt.CheckState.Unchecked if i == 0 else Qt.CheckState.Checked)
                top.addChild(ch)
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
        self.tree.blockSignals(False)
        self.tree.show()
        self.actions.show()
        self.status.setText(f"{len(groups)} csoport – {human_size(waste)} foglalnak a fölösleges példányok. "
                            "Mindegyikből a legrégebbi marad meg (nincs bepipálva); ezt átállíthatod.")
        self._update_sel()

    def _checked(self):
        out = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                ch = top.child(j)
                if ch.checkState(0) == Qt.CheckState.Checked:
                    out.append(ch.data(0, Qt.ItemDataRole.UserRole))
        return out

    def _all_checked_groups(self):
        bad = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            n = top.childCount()
            if n and all(top.child(j).checkState(0) == Qt.CheckState.Checked for j in range(n)):
                bad.append(top.text(0))
        return bad

    def _update_sel(self):
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                ch = top.child(j)
                mt = ch.text(2).split("  · ")[0]
                ch.setText(2, mt + ("  · törlésre" if ch.checkState(0) == Qt.CheckState.Checked
                                    else "  · megmarad"))
        self.tree.blockSignals(False)
        paths = self._checked()
        size = sum(os.path.getsize(p) for p in paths if os.path.exists(p))
        self.sel.setText(f"Kijelölve: {len(paths)} fájl, {human_size(size)}")
        self.trash_btn.setEnabled(bool(paths))
        self.del_btn.setEnabled(bool(paths))

    def _open_item(self, item, _col):
        p = item.data(0, Qt.ItemDataRole.UserRole)
        if p:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(p)))

    def remove(self, permanent):
        paths = self._checked()
        if not paths:
            return
        bad = self._all_checked_groups()
        if bad:
            QMessageBox.warning(self.window(), APP_NAME,
                                "Ezekből minden példány ki van jelölve – legalább egyet hagyj meg:\n"
                                + "\n".join("• " + b for b in bad[:6]))
            return
        size = sum(os.path.getsize(p) for p in paths if os.path.exists(p))
        if permanent:
            q = f"{len(paths)} fájlt ({human_size(size)}) VÉGLEG törlök. Nem lehet visszahozni.\nBiztos?"
        else:
            q = f"{len(paths)} fájlt ({human_size(size)}) a Kukába teszek. Onnan visszahozható.\nMehet?"
        if not confirm(self.window(), q):
            return
        ok, freed, errs = trash_or_delete(paths, permanent)
        # a törölt sorok eltűnnek; az egy példányra fogyott csoportok is
        for i in reversed(range(self.tree.topLevelItemCount())):
            top = self.tree.topLevelItem(i)
            for j in reversed(range(top.childCount())):
                if not os.path.exists(top.child(j).data(0, Qt.ItemDataRole.UserRole)):
                    top.removeChild(top.child(j))
            if top.childCount() < 2:
                self.tree.takeTopLevelItem(i)
        where = "véglegesen törölve" if permanent else "a Kukában"
        self.status.setText(f"✅ {ok} fájl {where} ({human_size(freed)})."
                            + (f"\n⚠ {len(errs)} nem sikerült: " + "; ".join(errs[:3]) if errs else ""))
        self._update_sel()
        if not self.tree.topLevelItemCount():
            self.tree.hide()
            self.actions.hide()


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
