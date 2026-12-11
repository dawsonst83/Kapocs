"""Duplikált fájlok keresése egy megadott mappában vagy egész meghajtón (képek, videók vagy minden).
Tartalom szerint hasonlít: előbb méret, aztán az eleje+vége, végül a teljes fájl ellenőrzőösszege
(BLAKE2) – így az átnevezett másolatokat is megtalálja. A törlés alapból a Kukába történik, és egy
csoportból mindig megmarad legalább egy példány."""
from .kezdolap import *  # noqa: F401,F403
from .fajlkezelo import *  # noqa: F401,F403
import hashlib as _hashlib
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem, QHeaderView, QComboBox, QGridLayout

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
TILE_COLS = 4                    # az előnézetben soronként ennyi példány (a többi új sorba kerül)
SIZE_ROLE = Qt.ItemDataRole.UserRole + 1


def foreign_mounts(root: str, mounts=None) -> set:
    """A root alatti, MÁSIK eszközről csatolt mappák (pl. /mnt/backup egy külső lemezen): ezekbe a
    keresés nem lép be. A btrfs-alkötetek (pl. /home) ugyanarról az eszközről vannak: azok maradnak
    (az st_dev ott is más lenne, ezért nem az alapján döntünk)."""
    if mounts is None:
        try:
            with open("/proc/mounts", encoding="utf-8", errors="replace") as f:
                mounts = parse_mounts(f.read())
        except OSError:
            return set()
    root = os.path.normpath(root)
    inside = lambda mp: mp == root or root == "/" or mp.startswith(root.rstrip("/") + "/")  # noqa: E731
    own = max((m for m in mounts if m[1] == "/" or root == m[1] or root.startswith(m[1].rstrip("/") + "/")),
              key=lambda m: len(m[1]), default=None)
    own_dev = own[0] if own else None
    return {os.path.normpath(mp) for dev, mp, _fs, _o in mounts
            if mp != (own[1] if own else None) and inside(mp) and dev != own_dev}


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
    skip = SKIP_DIRS | foreign_mounts(root)          # külső lemez, mentés: nem hasonlítjuk a rendszerhez
    for dirpath, dirs, files in os.walk(root, onerror=lambda e: None):
        if stop is not None and stop.is_set():
            return []
        dirs[:] = [d for d in dirs if os.path.join(dirpath, d) not in skip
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


# ---------------------------------------------------------------- előnézet
THUMB_W, THUMB_H = 220, 150


def thumb_cache_dir():
    d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kapocs", "elonezet")
    os.makedirs(d, exist_ok=True)
    return d


def load_thumb(path):
    """Kicsinyített előnézet (QImage) – képnél a kép, videónál egy kocka az elejéről
    (ffmpegthumbnailer vagy ffmpeg, ha van). None, ha nem készíthető."""
    from PyQt6.QtGui import QImage, QImageReader
    ext = os.path.splitext(path)[1].lower()
    src = path
    if ext in VIDEO_EXT:
        try:
            st = os.stat(path)
        except OSError:
            return None
        key = _hashlib.blake2b(f"{path}|{st.st_mtime}|{st.st_size}".encode(), digest_size=12).hexdigest()
        out = os.path.join(thumb_cache_dir(), key + ".png")
        if not os.path.exists(out):
            if shutil.which("ffmpegthumbnailer"):
                cmd = ["ffmpegthumbnailer", "-i", path, "-o", out, "-s", str(THUMB_W * 2), "-t", "10%"]
            elif shutil.which("ffmpeg"):
                cmd = ["ffmpeg", "-loglevel", "error", "-ss", "3", "-i", path, "-frames:v", "1",
                       "-vf", f"scale={THUMB_W * 2}:-1", "-y", out]
            else:
                return None
            try:
                subprocess.run(cmd, capture_output=True, timeout=30)
            except (OSError, subprocess.SubprocessError):
                return None
            if not os.path.exists(out):
                return None
        src = out
    r = QImageReader(src)
    r.setAutoTransform(True)                         # a telefonos képek álló/fekvő iránya
    sz = r.size()
    if sz.isValid() and sz.width() > 0:
        scale = min(THUMB_W * 2 / sz.width(), THUMB_H * 2 / sz.height(), 1.0)
        r.setScaledSize(QSize(max(1, int(sz.width() * scale)), max(1, int(sz.height() * scale))))
    img = r.read()
    return None if img.isNull() else img


class _Tile(QFrame):
    """Egy példány előnézete: kép, alatta útvonal, méret, dátum és a jelölés.
    Kattintás: megmarad ↔ törlésre; dupla kattintás: megnyitás."""

    def __init__(self, card, item):
        super().__init__()
        self.card, self.item = card, item
        self.path = item.data(0, Qt.ItemDataRole.UserRole)
        self.setObjectName("tile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(4)
        self.img = QLabel("Előnézet…")
        self.img.setFixedSize(THUMB_W, THUMB_H)
        self.img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img.setStyleSheet("background: rgba(127,127,127,40); border-radius: 6px; color: #7A828A;")
        v.addWidget(self.img)
        self.cap = QLabel()
        self.cap.setWordWrap(True)
        self.cap.setFixedWidth(THUMB_W)
        self.cap.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.cap)
        self.setToolTip(self.path + "\nKattintás: megmarad / törlésre · Dupla kattintás: megnyitás")
        self.refresh()

    def refresh(self):
        import html as _h
        dele = self.item.checkState(0) == Qt.CheckState.Checked
        col, word = ("#C0392B", "törlésre") if dele else ("#1E8449", "megmarad")
        self.setStyleSheet("QFrame#tile { border-radius: 10px; border: 2px solid %s; background: %s; }"
                           % (col, "rgba(229,87,74,22)" if dele else "rgba(46,170,94,18)"))
        d, n = os.path.split(self.path)
        meta = f"{self.item.text(1)} · {self.item.text(2).split('  · ')[0]}"
        self.cap.setText(f"<b>{_h.escape(n)}</b><br><span style='color:#6A727A'>{_h.escape(d)}</span>"
                         f"<br>{meta}<br><b style='color:{col}'>{word}</b>")

    def set_image(self, img):
        from PyQt6.QtGui import QPixmap
        if img is None:
            ext = os.path.splitext(self.path)[1].lower()
            self.img.setText("Nincs előnézet" + ("\n(telepítsd az ffmpegthumbnailer-t)"
                                                 if ext in VIDEO_EXT else ""))
            return
        pm = QPixmap.fromImage(img).scaled(THUMB_W, THUMB_H, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
        self.img.setPixmap(pm)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            st = self.item.checkState(0)
            self.item.setCheckState(0, Qt.CheckState.Unchecked if st == Qt.CheckState.Checked
                                    else Qt.CheckState.Checked)
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        open_file(self.path)


class _DupBridge(QObject):
    progress = pyqtSignal(str, int, int)
    done = pyqtSignal(list)
    thumb = pyqtSignal(int, str, object)            # (kérés-sorszám, útvonal, QImage vagy None)


class DupCard(HCard):
    """„Duplikált fájlok” kártya a Tisztítás oldal alján."""

    def __init__(self, ctrl, parent=None):
        super().__init__("Duplikált fájlok", "layout-grid", parent)
        self.ctrl = ctrl
        self.stop_ev = None
        self.bridge = _DupBridge()
        self.bridge.progress.connect(self._progress)
        self.bridge.done.connect(self._done)
        self.bridge.thumb.connect(self._thumb_ready)
        self.tiles, self.preview_gen = [], 0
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
        self.tree.setMinimumHeight(170)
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
        self.tree.itemChanged.connect(self._item_changed)
        self.tree.itemDoubleClicked.connect(self._open_item)
        self.tree.currentItemChanged.connect(lambda cur, _prev: self.show_preview(cur))
        self.tree.hide()
        self.lay.addWidget(self.tree)

        # előnézet: a kijelölt csoport összes példánya egymás mellett
        self.prev_scroll = QScrollArea()
        self.prev_scroll.setWidgetResizable(True)
        self.prev_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.prev_scroll.setMinimumHeight(THUMB_H + 160)
        self.prev_scroll.setMaximumHeight(2 * (THUMB_H + 140))
        self.prev_scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.prev_body = QWidget()
        self.prev_col = QVBoxLayout(self.prev_body)
        self.prev_col.setContentsMargins(0, 4, 0, 4)
        self.prev_col.setSpacing(12)
        self.blocks = {}                                 # csoport (fa-elem) -> előnézet-sor
        self.prev_scroll.setWidget(self.prev_body)
        self.prev_scroll.hide()
        self.lay.addWidget(self.prev_scroll)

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
        for d in usable_drives():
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
        self.preview_gen += 1
        self.prev_scroll.hide()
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
                ch.setData(0, SIZE_ROLE, size)               # összesítéshez: ne kelljen a lemezhez nyúlni
                ch.setToolTip(0, p + ("\n(megtartandó – a legrégebbi)" if i == 0 else ""))
                ch.setFlags(ch.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                ch.setCheckState(0, Qt.CheckState.Unchecked if i == 0 else Qt.CheckState.Checked)
                top.addChild(ch)
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
        self.tree.blockSignals(False)
        self.tree.show()
        self.actions.show()
        self.build_gallery()
        self.status.setText(f"{len(groups)} csoport – {human_size(waste)} foglalnak a fölösleges példányok. "
                            "Mindegyikből a legrégebbi marad meg (nincs bepipálva); ezt átállíthatod.")
        self._update_sel()

    # --- előnézet: a találatok után kattintás nélkül, csoportonként egy sorban
    GALLERY_MAX = 60                                     # ennyi csoport előnézete készül el magától

    def build_gallery(self):
        while self.prev_col.count():
            it = self.prev_col.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.blocks, self.tiles, self.tile_by_path = {}, [], {}
        self.preview_gen += 1
        n = self.tree.topLevelItemCount()
        for i in range(min(n, self.GALLERY_MAX)):
            self._add_block(self.tree.topLevelItem(i))
        self.prev_col.addStretch(1)
        self.prev_scroll.setVisible(n > 0)
        self._load([t.path for t in self.tiles])

    def _add_block(self, top, at=None):
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        head = QLabel(f"<b>{top.text(0)}</b> · {top.text(1)}")
        head.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(head)
        grid = QGridLayout()                              # sok másolatnál új sorba tördel
        grid.setSpacing(10)
        new = [_Tile(self, top.child(j)) for j in range(top.childCount())]
        for i, t in enumerate(new):
            grid.addWidget(t, i // TILE_COLS, i % TILE_COLS)
            self.tile_by_path[t.path] = t
        grid.setColumnStretch(TILE_COLS, 1)
        v.addLayout(grid)
        if at is None:
            self.prev_col.addWidget(box)
        else:
            self.prev_col.insertWidget(at, box)
        self.blocks[id(top)] = box
        self.tiles += new
        return new

    def show_preview(self, item):
        """A listában kijelölt csoporthoz görget (ha még nincs előnézete, elkészíti)."""
        if item is None:
            return
        top = item.parent() or item
        box = self.blocks.get(id(top))
        if box is None:
            new = self._add_block(top, at=0)
            box = self.blocks[id(top)]
            self._load([t.path for t in new])
        QTimer.singleShot(0, lambda: self.prev_scroll.ensureWidgetVisible(box, 0, 0))

    def _load(self, paths):
        gen = self.preview_gen

        def work():
            for p in paths:
                if gen != self.preview_gen:
                    return                               # közben új keresés vagy törlés jött
                try:
                    img = load_thumb(p)
                except Exception:                        # noqa: BLE001
                    img = None
                self._emit(self.bridge.thumb, gen, p, img)
        threading.Thread(target=work, daemon=True).start()

    def _thumb_ready(self, gen, path, img):
        if gen != self.preview_gen:
            return
        for t in self.tiles:
            if t.path == path:
                try:
                    t.set_image(img)
                except RuntimeError:
                    pass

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

    def _mark(self, ch):
        mt = ch.text(2).split("  · ")[0]
        ch.setText(2, mt + ("  · törlésre" if ch.checkState(0) == Qt.CheckState.Checked else "  · megmarad"))

    def _item_changed(self, item, _col=0):
        """Egy pipa változott: csak azt a sort és a hozzá tartozó előnézetet frissíti
        (több ezer duplikátumnál se akadjon meg a kattintás)."""
        p = item.data(0, Qt.ItemDataRole.UserRole)
        if not p:
            return
        self.tree.blockSignals(True)
        self._mark(item)
        self.tree.blockSignals(False)
        t = self.tile_by_path.get(p)
        if t is not None:
            try:
                t.refresh()
            except RuntimeError:
                pass
        self._update_sel(all_rows=False)

    def _update_sel(self, all_rows=True):
        if all_rows:
            self.tree.blockSignals(True)
            for i in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(i)
                for j in range(top.childCount()):
                    self._mark(top.child(j))
            self.tree.blockSignals(False)
            for t in self.tiles:
                try:
                    t.refresh()
                except RuntimeError:
                    pass
        paths, size = [], 0
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                ch = top.child(j)
                if ch.checkState(0) == Qt.CheckState.Checked:
                    paths.append(ch.data(0, Qt.ItemDataRole.UserRole))
                    size += int(ch.data(0, SIZE_ROLE) or 0)
        self.sel.setText(f"Kijelölve: {len(paths)} fájl, {human_size(size)}")
        self.trash_btn.setEnabled(bool(paths))
        self.del_btn.setEnabled(bool(paths))

    def _open_item(self, item, _col):
        p = item.data(0, Qt.ItemDataRole.UserRole)
        if not p:
            return
        win = getattr(self.ctrl, "window", None) if getattr(self, "ctrl", None) is not None else None
        if win is None or not hasattr(win, "show_in_files") or not win.show_in_files(p):
            open_file(os.path.dirname(p))                # a Kapocs fájlkezelőjében, ha a meghajtóján van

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
            else:                                        # a fejléc darabszáma is frissül
                first = top.child(0).data(0, Qt.ItemDataRole.UserRole)
                top.setText(0, f"{top.childCount()} példány · {os.path.basename(first)}")
        self.build_gallery()
        where = "véglegesen törölve" if permanent else "a Kukában"
        self.status.setText(f"✅ {ok} fájl {where} ({human_size(freed)})."
                            + (f"\n⚠ {len(errs)} nem sikerült: " + "; ".join(errs[:3]) if errs else ""))
        self._update_sel()
        if not self.tree.topLevelItemCount():
            self.tree.hide()
            self.actions.hide()


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
