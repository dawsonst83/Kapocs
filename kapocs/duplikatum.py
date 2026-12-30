"""Duplikált fájlok keresése egy vagy több mappában, akár egész meghajtókon (képek, videók vagy minden).
Tartalom szerint hasonlít: előbb méret, aztán az eleje+vége, végül a teljes fájl ellenőrzőösszege
(BLAKE2) – így az átnevezett másolatokat is megtalálja. A törlés a Kukába vagy végleges; ha egy csoportból
minden példány ki van jelölve, arra külön figyelmeztet."""
import html
from .kezdolap import *  # noqa: F401,F403
from .fajlkezelo import *  # noqa: F401,F403
from .nyelv import tr
from . import szelfujas, vagott_videok
import hashlib as _hashlib
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem, QHeaderView, QComboBox, QGridLayout, QAbstractItemView, QListView, QTreeView

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff",
             ".raw", ".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2", ".avif", ".jxl"}
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".mpg", ".mpeg",
             ".3gp", ".ts", ".mts", ".m2ts", ".vob", ".ogv"}
KINDS = [("Képek", IMAGE_EXT, 1),
         ("Videók", VIDEO_EXT, 1),               # ezeknél a másképp vágott példányokat is (vagott_videok.py)
         ("Minden fájl (100 KB fölött)", None, 100 * 1024)]
SKIP_DIRS = {"/proc", "/sys", "/dev", "/run", "/tmp", "/var/lib/docker"}
PART = 64 * 1024
ROWS_SHOWN = 3                   # ennyi sor előnézet és ennyi csoport látszik egyszerre, a többihez görgetni kell
TILE_COLS = 4                    # az előnézetben soronként ennyi példány (a többi új sorba kerül)
SIZE_ROLE = Qt.ItemDataRole.UserRole + 1
NOTE_ROLE = Qt.ItemDataRole.UserRole + 2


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


def _walk_roots(roots):
    """os.walk több helyen egymás után; az egymásba eső helyek közös részét csak egyszer járja be."""
    seen = set()
    for root in roots:
        root = os.path.normpath(root)
        if root in seen:
            continue
        skip = SKIP_DIRS | foreign_mounts(root)      # külső lemez, mentés: csak ha külön is kiválasztották
        for dirpath, dirs, files in os.walk(root, onerror=lambda e: None):
            seen.add(dirpath)
            dirs[:] = [d for d in dirs if (p := os.path.join(dirpath, d)) not in skip and p not in seen
                       and not os.path.islink(p)]
            yield dirpath, files


def collect_files(roots, exts=None, min_size=1, progress=None, stop=None):
    """[(útvonal, méret, módosítás)] a roots alatt (egy útvonal vagy több listában); a hard linkek közül csak
    az egyik. None: megállították."""
    out, seen_inode = [], set()
    for dirpath, files in _walk_roots([roots] if isinstance(roots, str) else roots):
        if stop is not None and stop.is_set():
            return None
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
            out.append((p, st.st_size, st.st_mtime))
            if progress and len(out) % 500 == 0:
                progress(f"Fájlok összegyűjtése… {len(out)} db", 0, 0)
    return out


def find_duplicates(roots, exts=None, min_size=1, progress=None, stop=None):
    """Duplikátum-csoportok: [[útvonal, …], …] – minden csoportban azonos tartalmú fájlok
    (a roots egy útvonal vagy több listában: a különböző helyeken lévőket egymással is összeveti),
    a legrégebbi (módosítási idő), azon belül a legrövidebb útvonal elöl.
    progress(szöveg, kész, összes); stop: threading.Event a megszakításhoz."""
    found = collect_files(roots, exts, min_size, progress, stop)
    if found is None:
        return []
    by_size = {}
    for p, size, mtime in found:
        by_size.setdefault(size, []).append((p, mtime))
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


def merge_groups(exact, cuts, notes):
    """Az egyforma és a másképp vágott csoportok együtt. Egy fájl csak egy csoportban lehet (különben a két helyen
    külön kijelölve minden példánya törölhető lenne): a vágott csoport tagjának pontos másolatai oda kerülnek."""
    cuts, left = [list(g) for g in cuts], []
    for group in exact:
        home = next((c for c in cuts if set(c) & set(group)), None)
        if home is None:
            left.append(group)
            continue
        twin = next(p for p in group if p in home)
        for p in group:
            if p not in home:
                home.insert(home.index(twin) + 1, p)
                notes[p] = f"pontos másolat: {os.path.basename(twin)}"
    return cuts + left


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
        note = self.item.data(0, NOTE_ROLE) or ""
        meta = (f"<b>{_h.escape(note)}</b><br>" if note else "") + f"{self.item.text(1)} · {self.item.text(2).split('  · ')[0]}"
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


def pick_folders(parent, title, start):
    """Mappaválasztó, amelyben Ctrl-lal vagy Shifttel egyszerre több mappa is kijelölhető. A rendszer saját ablaka
    ezt mappáknál nem engedi, ezért ez a Qt-é."""
    dialog = QFileDialog(parent, title, start)
    dialog.setFileMode(QFileDialog.FileMode.Directory)
    dialog.setOptions(QFileDialog.Option.DontUseNativeDialog | QFileDialog.Option.ShowDirsOnly)
    label = QFileDialog.DialogLabel
    for which, text in ((label.Accept, "Kiválasztás"), (label.Reject, "Mégse"), (label.LookIn, "Hely:"),
                        (label.FileName, "Mappák:"), (label.FileType, "Típus:")):
        dialog.setLabelText(which, text)
    set_places(dialog)
    for view in dialog.findChildren(QListView, "listView") + dialog.findChildren(QTreeView, "treeView"):
        view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    picked = dialog.selectedFiles() if dialog.exec() else []
    dialog.deleteLater()
    return picked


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
        self.breaking = None                          # a most futó törlési hatás
        hint = QLabel("Add meg, hol keressen: egy vagy több mappát, akár egész meghajtókat. A Tallózásnál Ctrl-lal vagy "
                      "Shifttel egyszerre több mappát is kijelölhetsz. "
                      "A fájlokat tartalom szerint hasonlítja össze, így az átnevezett másolatokat is megtalálja.")
        hint.setProperty("muted", True)
        hint.setWordWrap(True)
        self.lay.addWidget(hint)

        self.places = []                              # a listához adott helyek; üresen csak a mező számít
        self.places_box = QWidget()
        self.places_lay = QVBoxLayout(self.places_box)
        self.places_lay.setContentsMargins(0, 0, 0, 0)
        self.places_lay.setSpacing(2)
        self.places_box.hide()
        self.lay.addWidget(self.places_box)

        row = QHBoxLayout()
        self.path = QLineEdit(os.path.expanduser("~"))
        self.path.setPlaceholderText("Mappa vagy meghajtó, pl. /mnt/samsung")
        self.path.setToolTip("Enter: hozzáadás a keresési helyekhez")
        self.path.returnPressed.connect(self._add_typed)
        row.addWidget(self.path, 1)
        b = QPushButton("Tallózás…")
        b.clicked.connect(self._browse)
        row.addWidget(b)
        self.drive = QComboBox()
        self.drive.setToolTip("Egy egész meghajtó hozzáadása")
        self.drive.activated.connect(self._pick_drive)
        row.addWidget(self.drive)
        self.lay.addLayout(row)

        row = QHBoxLayout()
        self.kind = QComboBox()
        for name, _e, _m in KINDS:
            self.kind.addItem(name)
        self.error, self.looked, self.known, self.videos = "", 0, 0, False
        self.notes, self.unread = {}, 0            # a másképp vágott videók leírása: {útvonal: szöveg}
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

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel("Ez maradjon meg:"))
        self.keep = QComboBox()
        self.keep.setToolTip("A csoportokból melyik példány maradjon. Ha egy csoportnak nincs példánya a választott "
                             "mappában,\nabból a legrégebbi marad. Váltáskor a pipák újra beállnak.")
        self.keep.activated.connect(self._keep_chosen)
        self.keep_folder = ""                         # "": a legrégebbi marad
        row.addWidget(self.keep)
        row.addStretch(1)
        self.keep_row = QWidget()
        self.keep_row.setLayout(row)
        self.keep_row.hide()
        self.lay.addWidget(self.keep_row)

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
        self.trash_btn.setToolTip("Onnan visszahozhatók. A hely a Kuka ürítésekor szabadul fel.")
        self.trash_btn.clicked.connect(lambda: self.remove(False))
        row.addWidget(self.trash_btn)
        self.del_btn = QPushButton("Kijelöltek végleges törlése")
        self.del_btn.clicked.connect(lambda: self.remove())
        row.addWidget(self.del_btn)
        self.actions = QWidget()
        self.actions.setLayout(row)
        self.actions.hide()
        self.lay.addWidget(self.actions)
        self._fill_drives()

    # --- hely kiválasztása
    def _fill_drives(self):
        self.drive.clear()
        self.drive.addItem(tr("Meghajtó…"), "")
        for d in usable_drives():
            self.drive.addItem(f"{tr(d.label)}  ({d.path})", d.path)

    def _pick_drive(self, i):
        p = self.drive.itemData(i)
        if p:
            self.add_places([p])
        self.drive.setCurrentIndex(0)

    def _browse(self):
        start = os.path.expanduser(self.path.text().strip())
        if not start and self.places:
            start = os.path.dirname(self.places[-1])      # az előző mellett folytatja
        self.add_places(pick_folders(self.window(), "Hol keressek duplikátumokat? (Ctrl: több mappa)",
                                     start or os.path.expanduser("~")))

    def add_places(self, paths):
        """Helyek a listához. A mezőbe kézzel beírt mappa is megmarad, csak az induló érték tűnik el."""
        if not paths:
            return
        typed = os.path.expanduser(self.path.text().strip())
        if typed and self.path.isModified() and os.path.isdir(typed):
            paths = [typed, *paths]
        self._set_places(self.places + list(paths))

    def _add_typed(self):
        typed = os.path.expanduser(self.path.text().strip())
        if not typed:
            return
        if os.path.isdir(typed):
            self._set_places(self.places + [typed])
        else:
            self.status.setText(f"⚠ Nincs ilyen mappa: {typed}")

    def _set_places(self, paths):
        self.places = list(dict.fromkeys(os.path.abspath(p) for p in paths))
        while self.places_lay.count():
            w = self.places_lay.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for p in self.places:
            line = QWidget()
            h = QHBoxLayout(line)
            h.setContentsMargins(0, 0, 0, 0)
            name = QLabel(p)
            name.setTextFormat(Qt.TextFormat.PlainText)
            name.setWordWrap(True)
            h.addWidget(name, 1)
            b = QPushButton("Eltávolítás")
            b.setToolTip("Itt ne keressen (a mappához nem nyúl)")
            b.clicked.connect(lambda _c=False, p=p: self._set_places([x for x in self.places if x != p]))
            h.addWidget(b)
            self.places_lay.addWidget(line)
        self.places_box.setVisible(bool(self.places))
        self.path.setText("" if self.places else os.path.expanduser("~"))
        self.path.setPlaceholderText("Még egy mappa (nem kötelező)" if self.places else
                                     "Mappa vagy meghajtó, pl. /mnt/samsung")

    def showEvent(self, e):
        super().showEvent(e)
        self._fill_drives()
        if self.breaking is None:
            self._fit_heights()                      # a keresés máshol járva is véget érhetett

    # --- keresés
    def start(self):
        self._stop_breaking()
        typed = os.path.expanduser(self.path.text().strip())
        roots = self.places + ([typed] if typed else [])
        missing = [p for p in roots if not os.path.isdir(p)]
        if missing or not roots:                         # pl. közben lecsatolt meghajtó: ne keressen félig
            self.status.setText("⚠ Nincs ilyen mappa" + (": " + ", ".join(missing) if missing else "."))
            return
        _n, exts, min_size = KINDS[self.kind.currentIndex()]
        self.videos = exts is VIDEO_EXT
        cuts = self.videos and vagott_videok.available()
        self.notes, self.unread = {}, 0
        self.searched = [os.path.abspath(p) for p in roots]
        self.stop_ev = threading.Event()
        self.tree.clear()
        self.tree.hide()
        self.keep_row.hide()
        self.actions.hide()
        self.preview_gen += 1
        self.prev_scroll.hide()
        self.go.setEnabled(False)
        self.stop_btn.show()
        self.bar.setValue(0)
        self.bar.show()
        self.status.setText("Fájlok összegyűjtése…")
        ev = self.stop_ev

        def tell(text, done, total):
            self._emit(self.bridge.progress, text, done, total)

        self.error, self.looked, self.known = "", 0, 0

        def work():
            groups = []
            try:
                groups = find_duplicates(roots, exts, min_size, tell, ev)
                if cuts and not ev.is_set():
                    files = collect_files(roots, exts, min_size, tell, ev) or []
                    self.looked = len(files)
                    self.known = sum(vagott_videok.known(f[0]) for f in files)      # ezeket már nem kell beolvasni
                    found, notes, self.unread = vagott_videok.find_cuts([f[0] for f in files], tell, ev,
                                                                               exact=groups)
                    groups = merge_groups(groups, found, notes)
                    self.notes = notes
            except Exception as e:                      # noqa: BLE001 – különben a keresés örökre futónak látszana
                self.error = f"{type(e).__name__}: {e}"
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
        self._show_result(groups)
        if groups != [None] and not self.isVisible() and hasattr(self.ctrl, "notify"):      # közben máshol járt
            found = self.tree.topLevelItemCount()
            self.ctrl.notify("Duplikált fájlok", "A keresés hibával leállt." if self.error else
                             f"Kész a keresés: {found} csoportot találtam. Az eredmény a Tisztítás oldalon van."
                             if found else "Kész a keresés: nincs találat.")

    def _show_result(self, groups):
        self.go.setEnabled(True)
        self.stop_btn.hide()
        self.bar.hide()
        if groups == [None]:
            self.status.setText("Megállítva.")
            return
        if self.error:
            self.status.setText(f"⚠ A keresés hibával leállt: {self.error}")
            return
        extra = f" {self.unread} videót nem sikerült elolvasni." if self.unread else ""
        if self.known:                                   # ettől ilyen gyors: a változatlan videókat nem olvassa újra
            extra += (tr(f"\n{self.looked} videóból {self.known} már ismert volt egy korábbi keresésből, ezeket nem kellett "
                      "újra beolvasni."))
        if self.videos and not vagott_videok.available():
            extra = " A másképp vágott videók kereséséhez az ffmpeg csomag kell: sudo pacman -S ffmpeg"
        if not groups:
            self.status.setText((f"✨ {self.looked} videó között nincs egyforma vagy másképp vágott. Amit vágáskor "
                                 "újratömörítettek, azt ez a keresés nem ismeri fel." if self.looked else
                                 "✨ Nincs duplikált fájl.") + extra)
            return
        self.tree.blockSignals(True)
        waste = cut_groups = 0
        for g in groups:
            cuts = g[0] in self.notes                        # másképp vágott példányok: más a méretük, te döntesz
            cut_groups += cuts
            try:
                size = os.path.getsize(g[0])
            except OSError:
                continue
            waste += 0 if cuts else size * (len(g) - 1)
            top = QTreeWidgetItem([tr(f"{len(g)} példány{', másképp vágva' if cuts else ''} · {os.path.basename(g[0])}"),
                                   human_size(size), ""])
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            top.setFirstColumnSpanned(False)
            for i, p in enumerate(g):
                note = self.notes.get(p, "") if cuts else ""
                if cuts:                                     # itt a példányok nem egyforma nagyok
                    try:
                        size = os.path.getsize(p)
                    except OSError:
                        size = 0
                try:
                    mt = datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y.%m.%d %H:%M")
                except OSError:
                    mt = ""
                ch = QTreeWidgetItem([f"{p}   ({note})" if note else p, human_size(size), mt])
                ch.setData(0, NOTE_ROLE, note)
                ch.setData(0, Qt.ItemDataRole.UserRole, p)
                ch.setData(0, SIZE_ROLE, size)               # összesítéshez: ne kelljen a lemezhez nyúlni
                ch.setToolTip(0, p + (f"\n{note}" if cuts else "\n(a legrégebbi)" if i == 0 else ""))
                ch.setFlags(ch.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                ch.setCheckState(0, Qt.CheckState.Unchecked if i == 0 or cuts else Qt.CheckState.Checked)
                top.addChild(ch)
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
        self.tree.blockSignals(False)
        self._fill_keep()
        self._apply_keep()
        self.tree.show()
        self.actions.show()
        self.build_gallery()
        same, text = len(groups) - cut_groups, []
        if same:
            text.append(f"{same} csoport egyforma fájl – {human_size(waste)} foglalnak a fölösleges példányok. "
                        "Mindegyikből egy példány marad meg (nincs bepipálva); ezt átállíthatod.")
        self.keep_row.setVisible(bool(same))
        if cut_groups:
            text.append(f"{cut_groups} csoport ugyanaz a felvétel, másképp vágva. A leghosszabb van elöl. Ezekből "
                        "törlésre semmi nincs kijelölve: nézd meg őket, és pipáld be, ami nem kell.")
        self.status.setText("\n".join(text) + extra)
        self._update_sel()

    # --- melyik példány maradjon
    def _fill_keep(self, extra=""):
        places = list(dict.fromkeys([p for p in getattr(self, "searched", []) if p != "/"] + [extra or self.keep_folder]))
        self.keep.clear()
        self.keep.addItem("a legrégebbi példány", "")
        for p in places:
            if p:
                self.keep.addItem(f"ebben a mappában: {p}", p)
        self.keep.addItem("Másik mappa…", None)
        self.keep.setCurrentIndex(max(0, self.keep.findData(self.keep_folder)))

    def _keep_chosen(self, index):
        folder = self.keep.itemData(index)
        if folder is None:
            folder = QFileDialog.getExistingDirectory(self.window(), tr("Melyik mappában maradjon meg a példány?"),
                                                      self.keep_folder or os.path.expanduser("~"))
            if not folder:
                self.keep.setCurrentIndex(max(0, self.keep.findData(self.keep_folder)))
                return
        self.keep_folder = os.path.abspath(folder) if folder else ""
        self._fill_keep()
        self._apply_keep()
        self._update_sel()

    def _apply_keep(self):
        """Csoportonként egy példány marad: a választott mappában lévők közül a legrégebbi, vagy ha ott nincs, akkor
        az egész csoportból. A másképp vágott videókhoz nem nyúl: azokból te választasz."""
        inside = self.keep_folder.rstrip("/") + "/"
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            rows = [top.child(j) for j in range(top.childCount())]
            paths = [ch.data(0, Qt.ItemDataRole.UserRole) for ch in rows]
            if not rows or any(p in self.notes for p in paths):
                continue
            stay = next((j for j, p in enumerate(paths) if self.keep_folder and p.startswith(inside)), 0)
            for j, ch in enumerate(rows):
                ch.setCheckState(0, Qt.CheckState.Unchecked if j == stay else Qt.CheckState.Checked)
        self.tree.blockSignals(False)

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
        self._fit_heights()
        self._load([t.path for t in self.tiles])

    def _fit_heights(self):
        """A lista és az előnézet akkora, hogy az első három csoport, illetve képsor görgetés nélkül kiférjen.
        Kevesebb találatnál kisebb. Törlési hatás közben nem hívódik: ott a képeknek a helyükön kell maradniuk."""
        n = self.tree.topLevelItemCount()
        if not n:
            return
        lines = [self.tree.topLevelItem(i) for i in range(min(n, ROWS_SHOWN))]
        line = max(self.tree.sizeHintForRow(0), self.tree.fontMetrics().height() + 4)
        count = sum(1 + min(top.childCount(), TILE_COLS) for top in lines)
        self.tree.setFixedHeight(max(120, self.tree.header().sizeHint().height() + count * line
                                     + 2 * self.tree.frameWidth() + 4))
        margins, height, rows = self.prev_col.contentsMargins(), 0, 0
        for i in range(self.prev_col.count()):
            box = self.prev_col.itemAt(i).widget()
            if box is None or rows >= ROWS_SHOWN:
                break
            lay = box.layout()
            grid = lay.itemAt(1).layout()
            height += (self.prev_col.spacing() if i else 0) + lay.itemAt(0).sizeHint().height() + lay.spacing()
            tiles = [grid.itemAt(j).widget() for j in range(grid.count())]
            for start in range(0, len(tiles), TILE_COLS):
                if rows >= ROWS_SHOWN:
                    break
                height += (grid.verticalSpacing() if start else 0) + max(
                    t.heightForWidth(t.sizeHint().width()) if t.hasHeightForWidth() else t.sizeHint().height()
                    for t in tiles[start:start + TILE_COLS])
                rows += 1
        self.prev_scroll.setFixedHeight(height + margins.top() + margins.bottom())

    def _add_block(self, top, at=None):
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        head = QLabel(f"<b>{html.escape(top.text(0))}</b> · {html.escape(top.text(1))}")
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
        self.del_btn.setEnabled(bool(paths))
        self.trash_btn.setEnabled(bool(paths))

    def _open_item(self, item, _col):
        p = item.data(0, Qt.ItemDataRole.UserRole)
        if not p:
            return
        win = getattr(self.ctrl, "window", None) if getattr(self, "ctrl", None) is not None else None
        if win is None or not hasattr(win, "show_in_files") or not win.show_in_files(p):
            open_file(os.path.dirname(p))                # a Kapocs fájlkezelőjében, ha a meghajtóján van

    def remove(self, permanent=True):
        paths = self._checked()
        if not paths:
            return
        bad = self._all_checked_groups()
        size = sum(os.path.getsize(p) for p in paths if os.path.exists(p))
        if permanent:
            q = f"{len(paths)} fájlt ({human_size(size)}) VÉGLEG törlök. Nem lehet visszahozni.\nBiztos?"
        else:
            q = f"{len(paths)} fájlt ({human_size(size)}) a Kukába teszek. Onnan visszahozható.\nMehet?"
        if bad:                                          # lehet, hogy egyik sem kell: engedi, de külön figyelmeztet
            q = ("⚠ Ezekből EGY PÉLDÁNY SEM marad meg, mert mind ki van jelölve:\n"
                 + "\n".join("• " + b for b in bad[:6]) + (tr(f"\n… és még {len(bad) - 6}") if len(bad) > 6 else "")
                 + "\n\n" + q)
        if not confirm(self.window(), q):
            return
        self._stop_breaking()
        shots = self._shots(paths) if permanent else {}                 # a törlés előtt, amíg a képek a helyükön vannak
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
        if not self._break_glass(shots):
            self.build_gallery()
        where = "véglegesen törölve" if permanent else "a Kukában"
        self.status.setText(f"✅ {ok} fájl {where} ({human_size(freed)})."
                            + ("" if permanent or not ok else " A hely a Kuka ürítésekor szabadul fel.")
                            + (tr(f"\n⚠ {len(errs)} nem sikerült: ") + "; ".join(errs[:3]) if errs else ""))
        self._update_sel()
        if self.breaking is None:
            self._hide_if_empty()

    def _hide_if_empty(self):
        if not self.tree.topLevelItemCount():
            self.tree.hide()
            self.keep_row.hide()
            self.actions.hide()

    # --- a véglegesen törölt képek porrá válnak
    def _shots(self, paths):
        """{útvonal: pillanatkép} a legalább félig látszó törlendő képekről."""
        if not self.ctrl.opt("glass_break", True) or not self.isVisible():
            return {}
        out = {}
        for p in paths:
            t = self.tile_by_path.get(p)
            if t is None or not t.isVisible() or len(out) >= szelfujas.MAX_TILES:
                continue
            seen = t.visibleRegion().boundingRect()
            if seen.width() * seen.height() * 2 >= t.width() * t.height():
                out[p] = szelfujas.Kep(t, "+" + human_size(int(t.item.data(0, SIZE_ROLE) or 0)))
        return out

    def _break_glass(self, shots) -> bool:
        """Csak a ténylegesen törölteket fújja el. A többi kép addig a helyén marad, a végén rendeződik át a lista."""
        gone = {p: shot for p, shot in shots.items() if not os.path.lexists(p)}
        if not gone:
            return False
        effect = szelfujas.play_break(self.ctrl, self.window(), list(gone.values()), self.ctrl.opt("glass_break_sound", True))
        if effect is None:
            return False
        for p in gone:
            tile = self.tile_by_path[p]
            policy = tile.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            tile.setSizePolicy(policy)
            tile.hide()
        self.tiles = [t for t in self.tiles if os.path.lexists(t.path)]
        self.tile_by_path = {t.path: t for t in self.tiles}
        self.breaking = effect
        self.status.setMinimumHeight(self.status.height())         # rövidebb szövegtől se csússzon fel a kép
        effect.finished.connect(self._glass_done)
        return True

    def _glass_done(self):
        self.breaking = None
        self.status.setMinimumHeight(0)
        self._hide_if_empty()
        self.build_gallery()

    def _stop_breaking(self):
        effect, self.breaking = self.breaking, None
        if effect is not None and not sip.isdeleted(effect):
            effect.stop()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._stop_breaking()                            # másik oldalra váltott: ott ne hulljon tovább


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
