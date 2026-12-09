"""Fájlkezelő: meghajtók felismerése, betűs ikonok, böngésző oldal."""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .messenger import *  # noqa: F401,F403
from .localsend import *  # noqa: F401,F403
from .tavoli import *  # noqa: F401,F403
from .kozeli import *  # noqa: F401,F403



from PyQt6.QtWidgets import QStyledItemDelegate, QStyle, QStyleOptionViewItem  # noqa: E402
from PyQt6.QtGui import QTextLayout, QTextOption, QPalette  # noqa: E402
from PyQt6.QtCore import QPointF, QRect  # noqa: E402

NAME_LINES = 3  # ennyi sorban fér ki a fájlnév az ikonnézetben


class IconNameDelegate(QStyledItemDelegate):
    """Ikonnézet: a fájlnév több sorba törve (szóköz nélkül is),
    és csak az utolsó sor rövidül középen, hogy a vége (pl. .part1.rar) látsszon."""

    def sizeHint(self, option, index):
        # a rácsot a FilesPage._set_icon_size adja meg; az elem töltse ki a cellát
        view = self.parent()
        if isinstance(view, QListView) and view.gridSize().isValid():
            return view.gridSize() - QSize(4, 4)
        return super().sizeHint(option, index)

    def _lines(self, text, fm, width):
        # aláhúzás, kötőjel és pont után is törhet a sor (mint a Dolphinban)
        zw = "\u200b"
        text = re.sub(r"([_\-.])", r"\1" + zw, text)
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout = QTextLayout(text)
        layout.setTextOption(opt)
        layout.beginLayout()
        lines = []
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width)
            lines.append((line.textStart(), line.textLength()))
        layout.endLayout()
        out = [text[a:a + n] for a, n in lines]
        if len(out) > NAME_LINES:
            rest = text[lines[NAME_LINES - 1][0]:]
            out = out[:NAME_LINES - 1] + [
                fm.elidedText(rest, Qt.TextElideMode.ElideMiddle, width)]
        return [t.replace(zw, "").rstrip() for t in out]

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()
        painter.save()
        style.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem, opt, painter, opt.widget)
        r = opt.rect
        isz = opt.decorationSize
        top = r.top() + 4
        mode = QIcon.Mode.Selected if opt.state & QStyle.StateFlag.State_Selected else QIcon.Mode.Normal
        opt.icon.paint(painter, QRect(r.left() + (r.width() - isz.width()) // 2, top,
                                      isz.width(), isz.height()),
                       Qt.AlignmentFlag.AlignCenter, mode)
        fm = opt.fontMetrics
        width = r.width() - 8
        y = top + isz.height() + 4
        role = (QPalette.ColorRole.HighlightedText if opt.state & QStyle.StateFlag.State_Selected
                else QPalette.ColorRole.Text)
        painter.setPen(opt.palette.color(role))
        painter.setFont(opt.font)
        for t in self._lines(opt.text or "", fm, width):
            painter.drawText(QRect(r.left() + 4, y, width, fm.height()),
                             Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, t)
            y += fm.height()
        painter.restore()


def ask_name(parent, title, label, text, stem_only=False):
    """Névbekérő ablak, ami elég széles a hosszú fájlnevekhez is.
    stem_only: csak a nevet jelöli ki, a kiterjesztést nem (mint a Dolphin)."""
    dlg = QInputDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setLabelText(label)
    dlg.setTextValue(text)
    width = max(480, min(900, dlg.fontMetrics().horizontalAdvance(text) + 140))
    dlg.resize(width, dlg.sizeHint().height())
    if stem_only:
        stem = len(text)
        if text.lower().endswith((".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst")):
            stem = len(text) - len(text.rsplit(".", 2)[1]) - len(text.rsplit(".", 1)[1]) - 2
        elif "." in text.lstrip("."):
            stem = text.rfind(".")
        edit = dlg.findChild(QLineEdit)
        if edit is not None:
            QTimer.singleShot(0, lambda: edit.setSelection(0, stem))
    ok = dlg.exec() == QInputDialog.DialogCode.Accepted
    return dlg.textValue(), ok

# ---------------------------------------------------------------- meghajtók
_SKIP_FS = {"tmpfs", "devtmpfs", "overlay", "squashfs", "proc", "sysfs", "efivarfs", "ramfs",
            "autofs", "devpts", "cgroup", "cgroup2", "securityfs", "pstore", "bpf", "tracefs",
            "debugfs", "configfs", "fusectl", "mqueue", "hugetlbfs", "nsfs", "binfmt_misc",
            "fuse.portal", "fuse.gvfsd-fuse", "fuse.xdg-document-portal", "zram"}
_SKIP_PREFIX = ("/boot", "/efi", "/snap", "/var", "/tmp", "/run/user", "/proc", "/sys", "/dev",
                "/srv", "/opt", "/root", "/usr", "/home")
HOME_KEY = "~"


class Drive:
    """Egy meghajtó (vagy a saját mappa) a bal sávhoz és a fájlkezelőhöz."""
    def __init__(self, key, path, label, mounted=True, total=0, free=0):
        self.key, self.path, self.label, self.mounted = key, path, label, mounted
        self.total, self.free = total, free

    @property
    def letter(self) -> str:
        own = drive_letters().get(self.key, "").strip()
        if own:
            return own[:2].upper()          # a Beállításokban megadott saját betű
        for ch in self.label:
            if ch.isalnum():
                return ch.upper()
        return "?"

    def describe(self) -> str:
        if not self.mounted:
            return f"{self.label} – nincs csatolva ({self.path})"
        extra = f"  •  {human_size(self.free)} szabad / {human_size(self.total)}" if self.total else ""
        return f"{self.label}  –  {self.path}{extra}"


def drive_letters() -> dict:
    """{meghajtó-kulcs: saját betű} a Beállításokból (Meghajtók fül)."""
    try:
        d = json.loads(str(QSettings(APP_ID, APP_ID).value("files/letters", "{}") or "{}"))
        return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except ValueError:
        return {}


def mounted_drives() -> list:
    """A csatolt, valódi meghajtók (rendszer és külsők); a btrfs-alkötetek egybe számítva."""
    from PyQt6.QtCore import QStorageInfo
    home = os.path.expanduser("~")
    try:
        hs = os.statvfs(home)
        home_total, home_free = hs.f_blocks * hs.f_frsize, hs.f_bavail * hs.f_frsize
    except OSError:
        home_total = home_free = 0
    out = [Drive(HOME_KEY, home, "Saját mappa", True, home_total, home_free)]
    seen = {}
    for st in QStorageInfo.mountedVolumes():
        try:
            if not (st.isValid() and st.isReady()):
                continue
            root = st.rootPath()
            fs = bytes(st.fileSystemType()).decode(errors="ignore")
            dev = bytes(st.device()).decode(errors="ignore")
        except Exception:
            continue
        if fs in _SKIP_FS or fs.startswith("fuse.") and "gvfs" in fs:
            continue
        if root != "/" and root.startswith(_SKIP_PREFIX):
            continue
        prev = seen.get(dev)
        if prev is not None and len(prev.path) <= len(root):
            continue                       # ugyanaz az eszköz rövidebb úton már megvan
        name = (st.name() or "").strip()
        label = ("Rendszer" if root == "/" else name or os.path.basename(root.rstrip("/")) or root)
        d = Drive(root, root, label, True, st.bytesTotal(), st.bytesAvailable())
        if prev is not None:
            out.remove(prev)
        seen[dev] = d
        out.append(d)
    return out


def drive_color(key: str) -> str:
    pal = ("#2563EB", "#DC2626", "#D97706", "#059669", "#DB2777", "#0891B2", "#65A30D", "#9333EA")
    return pal[int(hashlib.md5(key.encode()).hexdigest(), 16) % len(pal)]


def draw_drive_icon(letter: str, color: str, home=False) -> QIcon:
    """Lekerekített négyzet nagy betűvel (a kör alakú ikonoktól jól elüt)."""
    pm, p = _canvas()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    if home:
        p.setBrush(QColor("white"))
        p.drawPolygon(QPolygon([QPoint(32, 14), QPoint(50, 30), QPoint(14, 30)]))
        p.drawRect(19, 30, 26, 19)
        p.setBrush(QColor(color))
        p.drawRect(28, 37, 8, 12)
    else:
        f = QFont()
        f.setBold(True)
        f.setPixelSize(36)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, letter)
    p.end()
    return QIcon(pm)



# ================================================================ fájlkezelő
ARCHIVE_EXT = (".zip", ".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2",
               ".tar.zst", ".7z", ".rar", ".7z.001", ".zip.001")
_PART_RE = re.compile(r"^(.*?)\.part0*(\d+)\.rar$", re.I)          # név.part1.rar, név.part01.rar
_VOL_RE = re.compile(r"^(.*\.(?:7z|zip))\.0*(\d+)$", re.I)          # név.7z.001


class PasswordNeeded(Exception):
    """Az archívum jelszavas (vagy hibás volt a megadott jelszó)."""


def first_volume(path: str) -> str:
    """Darabolt archívumnál az első rész (a többit a kibontó magától megtalálja)."""
    d, name = os.path.split(path)
    m = _PART_RE.match(name)
    if m:
        for cand in sorted(os.listdir(d or ".")):
            mm = _PART_RE.match(cand)
            if mm and mm.group(1) == m.group(1) and int(mm.group(2)) == 1:
                return os.path.join(d, cand)
    m = _VOL_RE.match(name)
    if m:
        for cand in sorted(os.listdir(d or ".")):
            mm = _VOL_RE.match(cand)
            if mm and mm.group(1) == m.group(1) and int(mm.group(2)) == 1:
                return os.path.join(d, cand)
    return path


def is_archive(path: str) -> bool:
    name = os.path.basename(path)
    return os.path.isfile(path) and (name.lower().endswith(ARCHIVE_EXT) or bool(_VOL_RE.match(name)))


def archive_stem(path: str) -> str:
    name = os.path.basename(path)
    m = _PART_RE.match(name) or _VOL_RE.match(name)
    if m:
        name = m.group(1)
    for ext in sorted(ARCHIVE_EXT, key=len, reverse=True):
        if name.lower().endswith(ext):
            return name[: -len(ext)] or "kibontva"
    return name


def make_archive(paths, target, fmt, progress=None):
    """ZIP vagy TAR.GZ készítése; a mappák a nevükkel együtt kerülnek bele."""
    import zipfile
    import tarfile
    files = []
    for p in paths:
        p = os.path.normpath(p)
        base = os.path.dirname(p)
        if os.path.isdir(p) and not os.path.islink(p):
            for root, dirs, names in os.walk(p):
                dirs.sort()
                rel_root = os.path.relpath(root, base)
                files.append((root, rel_root, True))
                for n in sorted(names):
                    full = os.path.join(root, n)
                    files.append((full, os.path.relpath(full, base), False))
        else:
            files.append((p, os.path.basename(p), False))
    tmp = target + ".resz"
    try:
        if fmt == "zip":
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for i, (full, arc, is_dir) in enumerate(files, 1):
                    if progress and i % 20 == 0:
                        progress(i, len(files))
                    if is_dir:
                        z.write(full, arc + "/")
                    elif os.path.islink(full):
                        continue                         # a ZIP nem tud linket: kimarad
                    else:
                        z.write(full, arc)
        else:
            with tarfile.open(tmp, "w:gz", compresslevel=6) as t:
                for i, (full, arc, is_dir) in enumerate(files, 1):
                    if progress and i % 20 == 0:
                        progress(i, len(files))
                    t.add(full, arc, recursive=False)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def extract_archive(path, dest, password=None, progress=None):
    """Kibontás a dest mappába. ZIP/TAR: Pythonnal, biztonságosan (semmi sem kerülhet a mappán
    kívülre); 7z/RAR és a többi: bsdtar-ral (a libarchive része, Archon mindig ott van)."""
    import zipfile
    import tarfile
    low = path.lower()
    os.makedirs(dest, exist_ok=True)
    real_dest = os.path.realpath(dest)
    if low.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            for info in infos:
                target = os.path.realpath(os.path.join(dest, info.filename))
                if not (target == real_dest or target.startswith(real_dest + os.sep)):
                    raise ValueError(f"veszélyes útvonal az archívumban: {info.filename}")
            total = sum(i.file_size for i in infos) or 1
            done = 0
            for info in infos:
                z.extract(info, dest)
                done += info.file_size
                if progress:
                    progress(done * 100 // total)
        return
    if low.endswith((".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2")):
        with tarfile.open(path) as t:
            try:
                t.extractall(dest, filter="data")
            except TypeError:                                   # régebbi Python: kézi ellenőrzés
                for m in t.getmembers():
                    target = os.path.realpath(os.path.join(dest, m.name))
                    if not target.startswith(real_dest + os.sep) or m.issym() or m.islnk():
                        raise ValueError(f"veszélyes elem az archívumban: {m.name}")
                t.extractall(dest)
        return
    _extract_external(path, dest, password, progress)


def _run_with_progress(cmd, progress):
    """Lefuttatja a parancsot, és a kimenetéből kiolvasott „45%”-okat továbbadja.
    (A 7z és az unrar a százalékot visszatörlő karakterekkel frissíti egy sorban.)"""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL)
    chunks, tail, last = [], b"", -1
    while True:
        chunk = p.stdout.read1(4096)
        if not chunk:
            break
        chunks.append(chunk)
        if progress:
            found = re.findall(rb"(\d{1,3})%", tail + chunk)
            if found:
                pct = int(found[-1])
                if 0 <= pct <= 100 and pct != last:
                    last = pct
                    progress(pct)
        tail = chunk[-8:]
    p.wait()
    return p.returncode, b"".join(chunks).decode("utf-8", errors="replace")


def _extract_external(path, dest, password, progress=None):
    """7z/RAR (darabolt és jelszavas is): 7z → unrar → bsdtar, ami épp van.
    A jelszót csak ennek a futásnak adja át, sehová nem menti."""
    is_rar = ".rar" in path.lower()
    attempts = []
    sz = shutil.which("7z") or shutil.which("7za")
    if sz:
        # -p mindig megadva (üresen is), így a 7z nem áll meg jelszót kérni
        attempts.append([sz, "x", "-y", "-bsp1", f"-o{dest}", f"-p{password or ''}", path])
    if is_rar and shutil.which("unrar"):
        attempts.append(["unrar", "x", "-o+", f"-p{password}" if password else "-p-", path, dest + os.sep])
    if shutil.which("bsdtar") and not password:
        attempts.append(["bsdtar", "-xf", path, "-C", dest, "--no-same-owner"])
    if not attempts:
        raise ValueError("ehhez kell a 7zip csomag:  sudo pacman -S 7zip")
    last = ""
    for cmd in attempts:
        code, out = _run_with_progress(cmd, progress)
        if code == 0:
            return
        low = out.lower()
        if any(k in low for k in ("wrong password", "incorrect password", "enter password",
                                  "encrypted", "password is incorrect", "can not open encrypted",
                                  "checksum error in the encrypted")):
            raise PasswordNeeded(path)
        if "missing volume" in low or "unexpected end of archive" in low and ".part" in path.lower():
            raise ValueError("hiányzik az archívum valamelyik része (minden résznek egy mappában kell lennie)")
        last = out.strip()[-300:]
    raise ValueError(last or "a kibontás nem sikerült")


class FileOps(QObject):
    """Másolás/áthelyezés a háttérben, hogy a nagy fájloknál se fagyjon le az ablak."""
    sig_progress = pyqtSignal(str)
    sig_percent = pyqtSignal(int)      # 0–100: a folyamatjelző értéke; -1: nincs (elrejtés)
    sig_done = pyqtSignal(str)
    sig_password = pyqtSignal(str, str, bool, bool)   # (archívum, célmappa, saját mappa?, hibás volt?)

    def run(self, paths, dest, move):
        threading.Thread(target=self._work, args=(list(paths), dest, move), daemon=True).start()

    def compress(self, paths, target, fmt):
        def work():
            name = os.path.basename(target)
            try:
                def prog(i, n):
                    self._emit(self.sig_progress, f"Tömörítés… {i * 100 // n}% – {name}")
                    self._emit(self.sig_percent, i * 100 // n)
                make_archive(paths, target, fmt, prog)
                self._emit(self.sig_done, f"✅ Elkészült: {name} ({human_size(os.path.getsize(target))})")
            except (OSError, ValueError) as e:
                self._emit(self.sig_done, f"⚠ A tömörítés nem sikerült: {e}")
        self._emit(self.sig_progress, f"Tömörítés… {os.path.basename(target)}")
        threading.Thread(target=work, daemon=True).start()

    def extract(self, archives, folder, own_folder=True, password=None):
        # darabolt archívumból csak egyszer (az első részből) bont ki
        firsts = list(dict.fromkeys(first_volume(a) for a in archives))

        def work():
            bad = 0
            for n, a in enumerate(firsts, 1):
                name = os.path.basename(a)
                count = f" ({n}/{len(firsts)})" if len(firsts) > 1 else ""

                def prog(pct, name=name, count=count):
                    self._emit(self.sig_progress, f"Kibontás{count}… {pct}% – {name}")
                    self._emit(self.sig_percent, pct)
                self._emit(self.sig_progress, f"Kibontás{count}… {name}")
                self._emit(self.sig_percent, 0)
                dest = unique_path(folder, archive_stem(a)) if own_folder else folder
                try:
                    extract_archive(a, dest, password, prog)
                except PasswordNeeded:
                    if own_folder:
                        shutil.rmtree(dest, ignore_errors=True)     # félkész mappa ne maradjon
                    try:
                        self.sig_password.emit(a, folder, own_folder, password is not None)
                    except RuntimeError:
                        pass
                    continue
                except (OSError, ValueError, EOFError) as e:
                    bad += 1
                    self._emit(self.sig_progress, f"⚠ {os.path.basename(a)}: {e}")
                    continue
            self._emit(self.sig_done, f"⚠ Kibontás: {bad} archívum nem sikerült." if bad
                       else "✅ Kibontás kész.")
        threading.Thread(target=work, daemon=True).start()

    def _emit(self, sig, value):
        try:
            sig.emit(value)
        except RuntimeError:
            pass

    def _work(self, paths, dest, move):
        verb = "Áthelyezés" if move else "Másolás"
        errors = 0
        for n, src in enumerate(paths, 1):
            self._emit(self.sig_progress, f"{verb}… ({n}/{len(paths)}) {os.path.basename(src)}")
            try:
                src_n = os.path.normpath(src)
                if os.path.normpath(dest) == src_n or os.path.normpath(dest).startswith(src_n + os.sep):
                    errors += 1                 # mappát önmagába nem lehet
                    continue
                target = unique_path(dest, os.path.basename(src_n))
                if move and os.path.dirname(src_n) == os.path.normpath(dest):
                    continue                    # ugyanoda áthelyezés: nincs teendő
                if move:
                    shutil.move(src_n, target)
                elif os.path.isdir(src_n) and not os.path.islink(src_n):
                    shutil.copytree(src_n, target, symlinks=True)
                else:
                    shutil.copy2(src_n, target, follow_symlinks=False)
            except (OSError, shutil.Error):
                errors += 1
        self._emit(self.sig_done, f"⚠ {verb}: {errors} elem nem sikerült." if errors
                   else f"✅ {verb} kész ({len(paths)} elem).")


class HuFileModel(QFileSystemModel):
    """Magyar oszlopfejlécek és méretek."""
    HEADERS = ("Név", "Méret", "Típus", "Módosítva")

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if (orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole
                and 0 <= section < len(self.HEADERS)):
            return self.HEADERS[section]
        return super().headerData(section, orientation, role)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and index.column() in (1, 3):
            if index.column() == 1:
                return "" if self.isDir(index) else human_size(self.size(index))
            return self.lastModified(index).toString("yyyy.MM.dd. HH:mm")
        if role == Qt.ItemDataRole.DecorationRole and index.column() == 0:
            ic = super().data(index, role)
            if isinstance(ic, QIcon) and not ic.isNull() and ic.availableSizes():
                return ic
            if not hasattr(self, "_fallback"):
                st = QApplication.style()
                self._fallback = (QIcon.fromTheme("folder", st.standardIcon(QStyle.StandardPixmap.SP_DirIcon)),
                                  QIcon.fromTheme("text-x-generic", st.standardIcon(QStyle.StandardPixmap.SP_FileIcon)))
            return self._fallback[0 if self.isDir(index) else 1]
        if role == Qt.ItemDataRole.TextAlignmentRole and index.column() == 1:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return super().data(index, role)


def move_to_trash(path: str) -> bool:
    try:
        r = QFile.moveToTrash(path)
        if (r[0] if isinstance(r, tuple) else r):
            return True
    except Exception:
        pass
    gio = shutil.which("gio")
    if gio:
        return subprocess.run([gio, "trash", path], capture_output=True).returncode == 0
    return False



from PyQt6.QtCore import QVariantAnimation as _QVA, QEasingCurve as _QEC, QDir as _QDir  # noqa: E402


class _TreeHandle(QWidget):
    """A jobb szélen álló keskeny fül: mappa-ikon és függőleges „Mappák” felirat."""

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = is_dark()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 30) if dark else QColor(0, 0, 0, 14))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 6, 6)
        pm = lucide_pixmap("folder-open", 14, "#9FE8DD" if dark else "#17838F", 2)
        if pm is not None:
            p.drawPixmap((self.width() - 14) // 2, 10, pm)
        p.setPen(QColor("#C9D3DA") if dark else QColor("#50565E"))
        p.translate(self.width() / 2 + 4, 34)
        p.rotate(90)
        p.drawText(0, 0, "Mappák")
        p.end()


class FolderTreePanel(QFrame):
    """Kicsúszó mappafa a fájlkezelő jobb szélén: egérrávitelre balra kicsúszik,
    az aktuális mappa ki van jelölve, kattintásra oda ugrik; az egér elvitelére visszacsúszik."""
    NARROW, WIDE = 22, 330

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setObjectName("ftree")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.handle = _TreeHandle(self)
        self.handle.setFixedWidth(self.NARROW)
        h.addWidget(self.handle)
        self.dmodel = QFileSystemModel(self)
        self.dmodel.setFilter(_QDir.Filter.AllDirs | _QDir.Filter.NoDotAndDotDot)
        self.tree = QTreeView(self)
        self.tree.setModel(self.dmodel)
        for c in (1, 2, 3):
            self.tree.hideColumn(c)
        self.tree.setHeaderHidden(True)
        self.tree.setAnimated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setFrameShape(QFrame.Shape.NoFrame)
        self.tree.setMouseTracking(True)
        self.tree.clicked.connect(self._clicked)
        # a fa fölött: cím és rögzítő gomb
        self.body = QWidget(self)
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(4, 4, 2, 2)
        bl.setSpacing(2)
        head = QHBoxLayout()
        head.setContentsMargins(6, 0, 0, 0)
        cap = QLabel("<b>Mappák</b>")
        head.addWidget(cap)
        head.addStretch(1)
        self.pin = QToolButton(self.body)
        self.pin.setText("📌")
        self.pin.setCheckable(True)
        self.pin.setAutoRaise(True)
        self.pin.setToolTip("Rögzítés: a mappafa nyitva marad, a fájlok mellé kerülnek")
        self.pin.toggled.connect(self._pin_toggled)
        head.addWidget(self.pin)
        bl.addLayout(head)
        bl.addWidget(self.tree, 1)
        self.body.hide()
        h.addWidget(self.body, 1)
        self.root = None
        self.anim = _QVA(self)
        self.anim.setDuration(190)
        self.anim.setEasingCurve(_QEC.Type.OutCubic)
        self.anim.valueChanged.connect(lambda v: self._set_width(int(v)))
        self.open_timer = QTimer(self, singleShot=True, interval=250)
        self.open_timer.timeout.connect(lambda: self._slide(True))
        self.close_timer = QTimer(self, singleShot=True, interval=300)
        self.close_timer.timeout.connect(lambda: self._slide(False))
        self._w = self.NARROW
        self.pinned = False
        self._style()

    def _style(self):
        dark = is_dark()
        bg, border, text = (("#1B2027", "rgba(255,255,255,35)", "#E6EAEE") if dark
                            else ("#F6FAFB", "rgba(0,0,0,40)", "#1D2B33"))
        self.setStyleSheet(
            f"QFrame#ftree {{ background: {bg}; border: 1px solid {border};"
            " border-top-left-radius: 10px; border-bottom-left-radius: 10px; }"
            f"QTreeView {{ background: transparent; color: {text}; padding: 2px; outline: 0; }}"
            f"QLabel {{ color: {text}; background: transparent; }}"
            "QToolButton { border-radius: 6px; padding: 2px 4px; }"
            "QToolButton:checked { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            " stop:0 #3FC1B0, stop:1 #1E9BA8); }"
            "QTreeView::item { padding: 3px 2px; border-radius: 5px; }"
            "QTreeView::item:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            " stop:0 #EEB04A, stop:1 #E07D2C); color: #FFFFFF; }"
            "QTreeView::item:selected { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            " stop:0 #3FC1B0, stop:1 #1E9BA8); color: #FFFFFF; }"
            "QScrollBar:vertical, QScrollBar:horizontal { background: transparent; border: 0;"
            " width: 9px; height: 9px; margin: 2px; }"
            f"QScrollBar::handle {{ background: {'rgba(255,255,255,70)' if dark else 'rgba(0,0,0,55)'};"
            " border-radius: 4px; min-height: 28px; min-width: 28px; }"
            "QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }"
            "QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }")

    # --- elhelyezés a fájlnézet jobb szélén
    def place(self):
        v = self.page.views.geometry()
        self.setGeometry(v.right() + 1 - self._w, v.top(), self._w, v.height())
        self.raise_()

    def _set_width(self, w):
        self._w = w
        self.body.setVisible(w > self.NARROW + 20)
        self.place()

    def set_pinned(self, on):
        """Rögzítve: mindig nyitva, és a fájlnézet helyet ad neki (nem takarja ki)."""
        self.pin.blockSignals(True)
        self.pin.setChecked(on)
        self.pin.blockSignals(False)
        self._pin_toggled(on, save=False)

    def _pin_toggled(self, on, save=True):
        self.pinned = on
        if save:
            self.page.ctrl.settings.setValue("opt/files_tree_pinned", on)
        self.handle.setVisible(not on)
        self.page.views.setContentsMargins(0, 0, (self.WIDE if on else self.NARROW) + 4, 0)
        if on:
            self.anim.stop()
            self._style()
            self._set_width(self.WIDE)
            self.sync(self.page.current())
        elif not self.underMouse():
            self._slide(False)
        QTimer.singleShot(0, self.place)

    def _slide(self, wide):
        if self.pinned:
            return
        if wide and not self.underMouse():
            return
        if wide:
            self._style()
            self.sync(self.page.current())
        self.anim.stop()
        self.anim.setStartValue(self._w)
        self.anim.setEndValue(self.WIDE if wide else self.NARROW)
        self.anim.start()

    def enterEvent(self, e):
        super().enterEvent(e)
        self.close_timer.stop()
        if self._w < self.WIDE and not self.pinned:
            self.open_timer.start()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.open_timer.stop()
        self.close_timer.start()

    # --- tartalom
    def set_root(self, path):
        path = os.path.normpath(path or "/")
        if path == self.root:
            return
        self.root = path
        self.tree.setRootIndex(self.dmodel.setRootPath(path))

    def set_hidden(self, on):
        f = _QDir.Filter.AllDirs | _QDir.Filter.NoDotAndDotDot
        self.dmodel.setFilter(f | _QDir.Filter.Hidden if on else f)

    def sync(self, path):
        """Az aktuális mappa kijelölése a fában (a szülők kinyílnak)."""
        idx = self.dmodel.index(path)
        if idx.isValid():
            self.tree.setCurrentIndex(idx)
            self.tree.scrollTo(idx, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _clicked(self, idx):
        path = self.dmodel.filePath(idx)
        if path and os.path.normpath(path) != self.page.current():
            self.page.go(path)


class FilesPage(QWidget):
    """Egyszerű fájlkezelő: böngészés, megnyitás, küldés, másolás, átnevezés, kuka."""

    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.drive = None
        self.history, self.future = [], []
        self.cut_mode = False
        self.ops = FileOps()
        self.ops.sig_progress.connect(self._set_status)
        self.ops.sig_done.connect(self._ops_done)
        self.ops.sig_percent.connect(self._set_percent)
        self.ops.sig_password.connect(self._ask_archive_password)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 10)
        lay.setSpacing(8)

        top = QHBoxLayout()
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.RichText)
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.35)
        self.title.setFont(f)
        top.addWidget(self.title)
        top.addStretch(1)
        self.free = QLabel()
        self.free.setStyleSheet("color: palette(placeholder-text);")
        top.addWidget(self.free)
        lay.addLayout(top)

        bar = QHBoxLayout()
        st = self.style()

        lucide_for = {"go-previous": "arrow-left", "go-next": "arrow-right", "go-up": "arrow-up",
                      "view-list-icons": "layout-grid", "view-list-details": "list",
                      "folder-new": "folder-plus", "system-file-manager": "folder-open"}

        def tbtn(sp, theme, tip, fn):
            b = QToolButton()
            ic = lucide_icon(lucide_for.get(theme, ""), "#3B4350") if theme in lucide_for else QIcon()
            b.setIcon(ic if not ic.isNull() else QIcon.fromTheme(theme, st.standardIcon(sp)))
            b.setIconSize(QSize(20, 20))
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.clicked.connect(fn)
            bar.addWidget(b)
            return b
        SP = QStyle.StandardPixmap
        self.b_back = tbtn(SP.SP_ArrowBack, "go-previous", "Vissza (Alt+Bal)", self.back)
        self.b_fwd = tbtn(SP.SP_ArrowForward, "go-next", "Előre (Alt+Jobb)", self.forward)
        self.b_up = tbtn(SP.SP_ArrowUp, "go-up", "Fel egy szintet (Backspace)", self.up)
        self.path = QLineEdit()
        self.path.setToolTip("Írj be egy útvonalat, és nyomj Entert")
        self.path.returnPressed.connect(lambda: self.go(os.path.expanduser(self.path.text().strip())))
        bar.addWidget(self.path, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 Szűrés ebben a mappában…")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(240)
        self.search.textChanged.connect(self._filter)
        bar.addWidget(self.search)
        self.b_icons = tbtn(SP.SP_FileDialogContentsView, "view-list-icons",
                            "Ikonok nézet (Ctrl + görgő: ikonméret)", lambda: self.set_mode("icons"))
        self.b_details = tbtn(SP.SP_FileDialogDetailedView, "view-list-details",
                              "Részletek nézet", lambda: self.set_mode("details"))
        for b in (self.b_icons, self.b_details):
            b.setCheckable(True)
        tbtn(SP.SP_FileDialogNewFolder, "folder-new", "Új mappa (Ctrl+Shift+N)", self.new_folder)
        self.b_hidden = QToolButton()
        eye = lucide_icon("eye", "#3B4350")
        if eye.isNull():
            self.b_hidden.setText("👁")
        else:
            self.b_hidden.setIcon(eye)
            self.b_hidden.setIconSize(QSize(20, 20))
        self.b_hidden.setCheckable(True)
        self.b_hidden.setAutoRaise(True)
        self.b_hidden.setToolTip("Rejtett fájlok mutatása (Ctrl+H)")
        self.b_hidden.setChecked(ctrl.opt("files_hidden", False))
        self.b_hidden.toggled.connect(self._toggle_hidden)
        bar.addWidget(self.b_hidden)
        tbtn(SP.SP_DirOpenIcon, "system-file-manager", "Megnyitás a rendszer fájlkezelőjében (Dolphin)",
             lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.current())))
        lay.addLayout(bar)

        self.model = HuFileModel(self)
        self.model.setReadOnly(True)
        self.model.setNameFilterDisables(False)
        self._apply_hidden()
        # két nézet ugyanazon az adaton: részletes lista és ikonok (mint a Dolphinban)
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree.setRootIsDecorated(False)
        self.tree.setItemsExpandable(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, hdr.ResizeMode.Stretch)
        for c, w in ((1, 100), (2, 150), (3, 150)):
            hdr.resizeSection(c, w)

        self.icons = QListView()
        self.icons.setModel(self.model)
        self.icons.setViewMode(QListView.ViewMode.IconMode)
        self.icons.setResizeMode(QListView.ResizeMode.Adjust)
        self.icons.setMovement(QListView.Movement.Static)
        self.icons.setWordWrap(True)
        self.icons.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.icons.setItemDelegate(IconNameDelegate(self.icons))
        self.icons.setUniformItemSizes(True)
        self.icons.setSpacing(6)
        self.icons.viewport().installEventFilter(self)
        self._set_icon_size(int(ctrl.settings.value("files/icon_size", 64)))

        for v in (self.tree, self.icons):
            v.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            v.setDragEnabled(True)
            v.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
            v.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            v.customContextMenuRequested.connect(self._menu)
            v.activated.connect(self._activated)
            v.selectionModel().selectionChanged.connect(lambda *_: self._update_status())
        self.model.directoryLoaded.connect(lambda _p: self._update_status())
        self.views = QStackedWidget()
        self.views.addWidget(self.tree)
        self.views.addWidget(self.icons)
        lay.addWidget(self.views, 1)
        # kicsúszó mappafa a jobb szélen; a nézetek jobbról helyet hagynak a fülének
        self.ftree = FolderTreePanel(self)
        self.ftree.set_hidden(self.b_hidden.isChecked())
        self.apply_tree_opt()
        self.view = self.tree

        self.status = QLabel()
        self.status.setStyleSheet("color: palette(placeholder-text);")
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setFixedWidth(220)
        self.bar.setFixedHeight(16)
        self.bar.setFormat("%p%")
        self.bar.hide()
        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.addWidget(self.status, 1)
        status_row.addWidget(self.bar)
        lay.addLayout(status_row)

        def key(keys, fn):
            for k in keys:
                for v in (self.tree, self.icons):
                    QShortcut(QKeySequence(k), v, activated=fn,
                              context=Qt.ShortcutContext.WidgetShortcut)
        key(["Backspace", "Alt+Up"], self.up)
        key(["Alt+Left"], self.back)
        key(["Alt+Right"], self.forward)
        key(["F2"], self.rename)
        key(["Delete"], self.delete_key)
        key(["Shift+Delete"], self.delete_forever)
        key(["Ctrl+C"], lambda: self.copy(False))
        key(["Ctrl+X"], lambda: self.copy(True))
        key(["Ctrl+V"], self.paste)
        key(["Ctrl+Shift+N"], self.new_folder)
        QShortcut(QKeySequence("Ctrl+H"), self, activated=self.b_hidden.toggle,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self._focus_path,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._update_nav()
        self.set_mode(str(ctrl.settings.value("files/view", "icons")))

    # --- nézet: ikonok / részletek
    def set_mode(self, mode):
        mode = "details" if mode == "details" else "icons"
        new = self.icons if mode == "icons" else self.tree
        root = self.view.rootIndex()
        self.view = new
        new.setRootIndex(root)
        self.views.setCurrentWidget(new)
        self.b_icons.setChecked(mode == "icons")
        self.b_details.setChecked(mode == "details")
        self.ctrl.settings.setValue("files/view", mode)
        new.setFocus()
        self._update_status()

    def _set_icon_size(self, px):
        px = max(32, min(192, px))
        self.icons.setIconSize(QSize(px, px))
        lines = self.icons.fontMetrics().height() * NAME_LINES
        self.icons.setGridSize(QSize(px + 72, px + lines + 16))
        self.ctrl.settings.setValue("files/icon_size", px)

    def eventFilter(self, obj, event):
        # Ctrl + egérgörgő az ikonnézetben: ikonméret (mint a Dolphinban)
        if (obj is self.icons.viewport() and event.type() == event.Type.Wheel
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            step = 16 if event.angleDelta().y() > 0 else -16
            self._set_icon_size(self.icons.iconSize().width() + step)
            return True
        return super().eventFilter(obj, event)

    # --- navigáció
    def current(self) -> str:
        return self.model.rootPath() or os.path.expanduser("~")

    def apply_tree_opt(self):
        on = self.ctrl.opt("files_tree", True)
        self.ftree.setVisible(on)
        if on:
            self.ftree.set_pinned(self.ctrl.opt("files_tree_pinned", False))
        else:
            self.views.setContentsMargins(0, 0, 0, 0)
        QTimer.singleShot(0, self.ftree.place)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self.ftree.place)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.ftree.place)

    def open_drive(self, drive: Drive, path: str = None):
        self.drive = drive
        self.title.setText(f"<b>{drive.label}</b>")
        target = path if path and os.path.isdir(path) and self._inside(path) else drive.path
        self.ftree.set_root(drive.path)
        self.history.clear()
        self.future.clear()
        self.go(target, remember=False)
        self._update_free()

    def _inside(self, path):
        if self.drive is None:
            return True
        root = os.path.normpath(self.drive.path)
        p = os.path.normpath(path)
        return root == "/" or p == root or p.startswith(root + os.sep)

    def go(self, path: str, remember=True):
        if not path or not os.path.isdir(path):
            self._set_status(f"⚠ Nem található mappa: {path}")
            self.path.setText(self.current())
            return
        path = os.path.normpath(path)
        if remember and self.model.rootPath() and path != self.current():
            self.history.append(self.current())
            self.future.clear()
        self.search.clear()
        idx = self.model.setRootPath(path)
        for v in (self.tree, self.icons):
            v.clearSelection()
            v.setRootIndex(idx)
            v.scrollToTop()
        self.path.setText(path)
        self.ftree.sync(path)
        self.view.setFocus()
        self._update_nav()
        self._update_status()
        if self.drive is not None:
            self.ctrl.settings.setValue(f"files/last/{self.drive.key}", path)

    def back(self):
        if self.history:
            self.future.append(self.current())
            self.go(self.history.pop(), remember=False)

    def forward(self):
        if self.future:
            self.history.append(self.current())
            self.go(self.future.pop(), remember=False)

    def up(self):
        cur = self.current()
        parent = os.path.dirname(cur.rstrip(os.sep)) or os.sep
        if parent != cur:
            self.go(parent)
            idx = self.model.index(cur)
            if idx.isValid():
                self.view.setCurrentIndex(idx)

    def refresh(self):
        self.go(self.current(), remember=False)
        self._update_free()

    def _update_nav(self):
        self.b_back.setEnabled(bool(self.history))
        self.b_fwd.setEnabled(bool(self.future))
        self.b_up.setEnabled(self.current().rstrip(os.sep) != "")

    def _focus_path(self):
        self.path.setFocus()
        self.path.selectAll()

    def _activated(self, idx):
        p = self.model.filePath(idx)
        if os.path.isdir(p):
            self.go(p)
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    # --- szűrés, rejtett fájlok
    def _filter(self, text):
        text = text.strip()
        self.model.setNameFilters([f"*{text}*"] if text else [])

    def _apply_hidden(self):
        from PyQt6.QtCore import QDir
        F = QDir.Filter
        flt = F.AllEntries | F.NoDotAndDotDot | F.AllDirs
        if self.b_hidden.isChecked():
            flt |= F.Hidden
        self.model.setFilter(flt)
        if hasattr(self, "ftree"):
            self.ftree.set_hidden(self.b_hidden.isChecked())

    def _toggle_hidden(self, on):
        self.ctrl.settings.setValue("opt/files_hidden", on)
        self._apply_hidden()

    # --- kijelölés, állapotsor
    def selected(self) -> list:
        rows = [i for i in self.view.selectionModel().selectedIndexes() if i.column() == 0]
        return list(dict.fromkeys(self.model.filePath(i) for i in rows))

    def _update_status(self):
        n = self.model.rowCount(self.view.rootIndex())
        sel = self.selected()
        txt = f"{n} elem"
        if sel:
            size = sum(os.path.getsize(p) for p in sel if os.path.isfile(p))
            txt += f"  •  kijelölve: {len(sel)}" + (f" ({human_size(size)})" if size else "")
        self.status.setText(txt)

    def _set_status(self, text):
        self.status.setText(text)

    def _set_percent(self, pct):
        if pct < 0:
            self.bar.hide()
        else:
            self.bar.setValue(pct)
            self.bar.show()

    def _ops_done(self, text):
        self.bar.hide()
        self.status.setText(text)
        self._update_free()
        QTimer.singleShot(5000, self._update_status)

    def _update_free(self):
        try:
            s = os.statvfs(self.current())
            self.free.setText(f"{human_size(s.f_bavail * s.f_frsize)} szabad "
                              f"/ {human_size(s.f_blocks * s.f_frsize)}")
        except OSError:
            self.free.setText("")

    # --- műveletek
    def new_folder(self):
        name, ok = ask_name(self.window(), "Új mappa", "Az új mappa neve:", "Új mappa")
        name = name.strip() if ok else ""
        if not name:
            return
        target = unique_path(self.current(), name.replace("/", "-"))
        try:
            os.makedirs(target)
        except OSError as e:
            QMessageBox.warning(self.window(), APP_NAME, f"Nem sikerült létrehozni:\n{e}")

    def rename(self):
        sel = self.selected()
        if len(sel) != 1:
            return
        old = sel[0]
        name, ok = ask_name(self.window(), "Átnevezés", "Új név:", os.path.basename(old),
                            stem_only=os.path.isfile(old))
        name = name.strip() if ok else ""
        if not name or name == os.path.basename(old):
            return
        new = os.path.join(os.path.dirname(old), name.replace("/", "-"))
        if os.path.lexists(new):
            QMessageBox.warning(self.window(), APP_NAME, "Már van ilyen nevű elem.")
            return
        try:
            os.rename(old, new)
        except OSError as e:
            QMessageBox.warning(self.window(), APP_NAME, f"Nem sikerült átnevezni:\n{e}")

    def delete_key(self):
        """Del: alapból végleges törlés; kukába csak, ha a Beállításokban be van kapcsolva."""
        if self.ctrl.opt("files_trash", False):
            self.trash()
        else:
            self.delete_forever()

    def trash(self):
        sel = self.selected()
        if not sel:
            return
        what = os.path.basename(sel[0]) if len(sel) == 1 else f"{len(sel)} elem"
        if not confirm(self.window(), f"Kukába teszed: {what}?"):
            return
        bad = [p for p in sel if not move_to_trash(p)]
        if not bad:
            self._set_status(f"🗑 Kukába téve: {what}")
            return
        names = "\n".join("• " + os.path.basename(p) for p in bad[:10])
        if len(bad) > 10:
            names += f"\n…és még {len(bad) - 10}"
        box = QMessageBox(self.window())
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText("Ezen a meghajtón nem lehet kukába tenni (nincs kuka, vagy nincs hozzá jog).")
        box.setInformativeText(f"{names}\n\nVéglegesen törlöd őket? Ez NEM vonható vissza.")
        yes = box.addButton("Végleges törlés", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() == yes:
            self._delete_paths(bad)

    def delete_forever(self):
        sel = self.selected()
        if not sel:
            return
        what = os.path.basename(sel[0]) if len(sel) == 1 else f"{len(sel)} elem"
        box = QMessageBox(self.window())
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText(f"Véglegesen törlöd: <b>{what}</b>?")
        box.setInformativeText("Nem kerül a kukába, és NEM vonható vissza.")
        yes = box.addButton("Végleges törlés", QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        if box.clickedButton() == yes:
            self._delete_paths(sel)

    def _delete_paths(self, paths):
        bad = []
        for p in paths:
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
            except OSError as e:
                bad.append(f"{os.path.basename(p)}: {e.strerror or e}")
        if bad:
            QMessageBox.warning(self.window(), APP_NAME,
                                "Ezeket nem sikerült törölni:\n" + "\n".join(bad[:10]))
        else:
            self._set_status(f"❌ Véglegesen törölve: {len(paths)} elem")

    def copy(self, cut):
        sel = self.selected()
        if not sel:
            return
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(p) for p in sel])
        # a Dolphin/KDE is így jelzi a kivágást
        md.setData("application/x-kde-cutselection", b"1" if cut else b"0")
        QApplication.clipboard().setMimeData(md)
        self.cut_mode = cut
        self._set_status(("✂ Kivágva: " if cut else "📋 Másolva: ") + f"{len(sel)} elem")

    def paste(self):
        md = QApplication.clipboard().mimeData()
        paths = local_paths_from_mime(md)
        if not paths:
            return
        cut = bytes(md.data("application/x-kde-cutselection")) == b"1"
        self.ops.run(paths, self.current(), cut)
        if cut:
            QApplication.clipboard().clear()

    def _ask_archive_password(self, archive, folder, own, wrong):
        text = ("Hibás jelszó. Próbáld újra:" if wrong else
                f"A(z) „{os.path.basename(archive)}” jelszóval védett.\nAdd meg a jelszót:")
        pw, ok = QInputDialog.getText(self.window(), "Jelszavas archívum", text, QLineEdit.EchoMode.Password)
        if ok and pw:
            self.ops.extract([archive], folder, own, pw)
        else:
            self._set_status(f"Kibontás megszakítva: {os.path.basename(archive)}")

    def compress(self, sel, fmt):
        ext = ".zip" if fmt == "zip" else ".tar.gz"
        default = (os.path.splitext(os.path.basename(sel[0]))[0] if os.path.isfile(sel[0])
                   else os.path.basename(os.path.normpath(sel[0]))) if len(sel) == 1 else "Archívum"
        name, ok = ask_name(self.window(), "Tömörítés", "Az archívum neve:", default)
        name = name.strip().replace("/", "-") if ok else ""
        if not name:
            return
        if not name.lower().endswith(ext):
            name += ext
        self.ops.compress(sel, unique_path(self.current(), name), fmt)

    def send_remote(self, paths):
        for p in paths:
            self.ctrl.send_path(p)

    def _menu(self, pos):
        idx = self.view.indexAt(pos)
        if idx.isValid() and not self.view.selectionModel().isSelected(idx):
            self.view.setCurrentIndex(idx)
        sel = self.selected() if idx.isValid() else []
        m = QMenu(self)
        if sel:
            if len(sel) == 1:
                m.addAction("Megnyitás", lambda: self._activated(self.model.index(sel[0])))
            if self.ctrl.ls_core is not None:
                sub = m.addMenu(self.ctrl.nearby_icon, "Küldés közeli eszközre")
                devs = sorted(self.ctrl.ls_core.devices.values(), key=lambda d: d.alias.lower())
                for dev in devs:
                    sub.addAction(f"{dev.alias}  ({dev.model or dev.type})",
                                  lambda d=dev: self.ctrl.send_nearby(d, sel))
                if not devs:
                    a = sub.addAction("Nincs látható eszköz – nyisd meg a LocalSendet")
                    a.setEnabled(False)
            if find_wormhole():
                m.addAction(self.ctrl.remote_icon, "Küldés távolra (kóddal)",
                            lambda: self.send_remote(sel))
            m.addSeparator()
            sub = m.addMenu(lucide_icon("download", "#5D6166"), "Tömörítés")
            sub.addAction("ZIP-be (Windowson, telefonon is megnyílik)", lambda: self.compress(sel, "zip"))
            sub.addAction("TAR.GZ-be (Linuxos, megtartja a jogosultságokat)",
                          lambda: self.compress(sel, "tar.gz"))
            arcs = [p for p in sel if is_archive(p)]
            if arcs and len(arcs) == len(sel):
                m.addAction(lucide_icon("folder-open", "#5D6166"),
                            "Kibontás saját mappába", lambda: self.ops.extract(arcs, self.current(), True))
                m.addAction("Kibontás ide", lambda: self.ops.extract(arcs, self.current(), False))
            m.addSeparator()
            m.addAction("Másolás\tCtrl+C", lambda: self.copy(False))
            m.addAction("Kivágás\tCtrl+X", lambda: self.copy(True))
        a = m.addAction("Beillesztés ide\tCtrl+V", self.paste)
        a.setEnabled(bool(local_paths_from_mime(QApplication.clipboard().mimeData())))
        m.addSeparator()
        if len(sel) == 1:
            m.addAction("Átnevezés\tF2", self.rename)
        if sel:
            use_trash = self.ctrl.opt("files_trash", False)
            if use_trash:
                m.addAction(QIcon.fromTheme("user-trash"), "Kukába\tDel", self.trash)
            m.addAction(QIcon.fromTheme("edit-delete"),
                        "Végleges törlés\tShift+Del" if use_trash else "Törlés\tDel",
                        self.delete_forever)
            m.addAction("Elérési út másolása",
                        lambda: QApplication.clipboard().setText("\n".join(sel)))
        m.addAction("Új mappa…", self.new_folder)
        m.addAction("Megnyitás a Dolphinban",
                    lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(
                        sel[0] if len(sel) == 1 and os.path.isdir(sel[0]) else self.current())))
        m.exec(self.view.viewport().mapToGlobal(pos))


def drive_icon_for(drive: Drive) -> QIcon:
    if drive.key == HOME_KEY:
        return mac_tile_icon("folder", "#E8437F",
                             fallback=lambda: draw_drive_icon("H", drive_color(drive.key), home=True))
    return mac_tile_icon(None, drive_color(drive.key), letter=drive.letter)


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
