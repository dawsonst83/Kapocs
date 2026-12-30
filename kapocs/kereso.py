"""Kapocs kereső: fájlok, mappák, programok, könyvjelzők, letöltések, beállítások, jegyzetek és egyszerű parancsok.

A fájlokat gépelés közben, élőben keresi az engedélyezett helyeken: az fd programmal (ha van), különben saját bejárással.
Nem készít indexet, így nem foglal memóriát, és nem is maradhat le a változásokról. Helyenként külön szál dolgozik:
egy lassú meghajtó sem az ablakot, sem a többi helyet nem tartja fel. A rejtett elemek nem jelennek meg."""
import ast
import json
import operator
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from dataclasses import dataclass, field

from PyQt6.QtCore import QObject, QProcess, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDialog, QFileDialog, QGroupBox, QHBoxLayout,
                             QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton, QStyle,
                             QStyledItemDelegate, QVBoxLayout)

from . import rejtett
from .common import lucide_icon, save_dir, short_path
from .nyelv import tr
from .uveglap import faded, text_ink

PLACES, OFF = "search/places", "search/off"
SOURCES = (("files", "Fájlok és mappák"), ("apps", "Programok"), ("marks", "Könyvjelzők"), ("downloads", "Letöltések"),
           ("notes", "Jegyzetek"), ("settings", "Oldalak és beállítások"), ("commands", "Parancsok és számológép"))
SHORTEST = 2                               # a fájlneveket ennyi betűtől keresi
MOST = 4000                                # helyenként ennyi találat után megáll
SHOWN, OTHERS = 60, 14                     # ennyi fájl, illetve egyéb találat látszik
SKIP = {"node_modules", "__pycache__", "lost+found"}
ROW = 46


# ---------------------------------------------------------------- egyeztetés
def fold(text) -> str:
    """Kis- és nagybetű, ékezet nem számít: „kepek” megtalálja a „Képek” mappát is."""
    plain = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in plain if not unicodedata.combining(c))


def _variants() -> dict:
    found = {}
    for code in range(0xC0, 0x250):
        c = chr(code)
        base = fold(c)
        if len(base) == 1 and base != c and base.isalpha():
            found.setdefault(base, set()).add(c.lower())
    return found


VARIANTS = _variants()


def pattern(term) -> str:
    """Az fd mintája: minden betűnek az ékezetes párjai is jók."""
    out = ""
    for c in fold(term):
        if c in VARIANTS:
            out += "[" + c + "".join(sorted(VARIANTS[c])) + r"]\p{M}*"
        else:
            out += re.sub(r"([^\w\s])", r"\\\1", c)
    return out


def score(name, terms):
    """Minél kisebb, annál jobb; None, ha valamelyik szó hiányzik."""
    plain = fold(name)
    if not all(t in plain for t in terms):
        return None
    whole = " ".join(terms)
    if whole in (plain, os.path.splitext(plain)[0]):
        return 0
    if plain.startswith(whole):
        return 1
    if all(re.search(r"(?:^|[\W_])" + re.escape(t), plain) for t in terms):
        return 2
    return 3


# ---------------------------------------------------------------- számológép
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


def calculate(text):
    """Az eredmény szövegként, vagy None. Tizedesvessző, ^ hatvány, % százalék és gyök(…) is használható."""
    source = fold(text).strip().lstrip("=").replace("×", "*").replace("·", "*").replace("÷", "/").replace("−", "-")
    source = re.sub(r"(?<=\d)\s+(?=\d{3}(?:\D|$))", "", source).replace(",", ".").replace("^", "**")
    source = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", source)
    if len(source) > 120 or not re.search(r"\d", source) or not (
            re.search(r"[-+*/]", source.strip()[1:]) or "gyok" in source or text.strip().startswith("=")):
        return None
    if re.sub(r"gyok|[\d\s.+*/()-]", "", source):
        return None

    def value(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = value(node.left), value(node.right)
            if isinstance(node.op, ast.Pow) and (abs(right) > 1000 or abs(left) > 1e12):
                raise ValueError
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](value(node.operand))
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "gyok" and len(node.args) == 1:
            return value(node.args[0]) ** .5
        raise ValueError
    try:
        found = value(ast.parse(source.strip(), mode="eval").body)
        if isinstance(found, complex) or abs(found) > 1e15:
            return None
        return f"{found:.10f}".rstrip("0").rstrip(".").replace(".", ",").replace("-0", "0") if found == 0 else (
            f"{found:.10f}".rstrip("0").rstrip(".").replace(".", ","))
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, RecursionError, MemoryError):
        return None


# ---------------------------------------------------------------- programok
@dataclass
class App:
    name: str
    path: str
    icon: str = ""
    words: str = ""


def read_app(path, lang):
    """A menübejegyzés, vagy None, ha nem a programmenübe való."""
    row = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            inside = False
            for line in f:
                if line.startswith("["):
                    if inside:
                        break
                    inside = line.strip() == "[Desktop Entry]"
                elif inside and "=" in line and line[0] != "#":
                    key, _, value = line.partition("=")
                    row[key.strip()] = value.strip()
    except OSError:
        return None

    def local(key):
        return row.get(f"{key}[{lang}]") or row.get(key, "")
    desktops = os.environ.get("XDG_CURRENT_DESKTOP", "KDE").split(":")
    only, never = row.get("OnlyShowIn", ""), row.get("NotShowIn", "")
    if (row.get("Type") != "Application" or "true" in (row.get("NoDisplay"), row.get("Hidden")) or not row.get("Name")
            or only and not set(only.split(";")) & set(desktops) or set(never.split(";")) & set(desktops)
            or row.get("TryExec") and not shutil.which(row["TryExec"])):
        return None
    return App(local("Name"), path, row.get("Icon", ""),
               " ".join((row["Name"], local("GenericName"), local("Keywords").replace(";", " "))))


def app_folders() -> list:
    home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    shared = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    more = [os.path.join(home, "flatpak/exports/share"), "/var/lib/flatpak/exports/share"]
    return [os.path.join(d, "applications") for d in dict.fromkeys([home, *filter(None, shared.split(":")), *more])]


def installed_apps(lang="hu", folders=None) -> list:
    found, seen = [], set()
    for folder in folders or app_folders():
        for place, _dirs, names in os.walk(folder):
            for name in sorted(names):
                path = os.path.join(place, name)
                key = os.path.relpath(path, folder).replace(os.sep, "-")
                if name.endswith(".desktop") and key not in seen:
                    seen.add(key)                      # a felhasználó saját bejegyzése elrejtheti a rendszerét
                    app = read_app(path, lang)
                    if app is not None:
                        found.append(app)
    return found


# ---------------------------------------------------------------- fájlok
def places(settings) -> list:
    """Hol kereshet: alapból csak a saját mappában."""
    saved = settings.value(PLACES, None)
    try:
        rows = json.loads(saved) if saved else None
    except (TypeError, ValueError):
        rows = None
    if not isinstance(rows, list):
        rows = [os.path.expanduser("~")]
    return list(dict.fromkeys(os.path.normpath(p) for p in rows if isinstance(p, str) and os.path.isabs(p)))


def switched_off(settings) -> set:
    return set(filter(None, str(settings.value(OFF, "") or "").split(",")))


def fd_program() -> str:
    return shutil.which("fd") or shutil.which("fdfind") or ""


def outer(paths) -> list:
    """Egymásba ágyazott helyek közül a külső elég, ha ugyanazon a meghajtón van."""
    def inside(p):
        for q in paths:
            if q != p and p.startswith(q.rstrip("/") + "/"):
                try:
                    return os.stat(p).st_dev == os.stat(q).st_dev
                except OSError:
                    return False
        return False
    return [p for p in paths if not inside(p)]


class FileSearch(QObject):
    """Élő keresés; új kérésnél az előző leáll."""
    found = pyqtSignal(int, object)            # sorszám, [(pont, mélység, név, útvonal, mappa-e)]
    ended = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.serial, self.left = 0, 0
        self.guard, self.running = threading.Lock(), set()

    def stop(self):
        with self.guard:
            self.serial += 1
            for process in self.running:
                if process.poll() is None:
                    process.kill()

    def start(self, terms, roots, excluded=()) -> int:
        self.stop()
        serial, self.left = self.serial, 1
        threading.Thread(target=self._begin, args=(serial, terms, roots, excluded), name="kapocs-kereso",
                         daemon=True).start()
        return serial

    def _begin(self, serial, terms, roots, excluded):
        from .sajat_fajlok import separate_files
        separate_files()
        roots = outer(roots)
        with self.guard:
            self.left = len(roots)
        if not roots:
            self._tell(self.ended, serial)
        for root in roots:
            threading.Thread(target=self._look, args=(serial, terms, root, excluded), name="kapocs-kereso", daemon=True).start()

    def _tell(self, signal, *values):
        if values[0] == self.serial:
            try:
                signal.emit(*values)
            except RuntimeError:                       # közben bezárták az ablakot
                pass

    def _look(self, serial, terms, root, excluded):
        from .sajat_fajlok import separate_files
        separate_files()
        rows, last, hidden = [], time.monotonic(), {}

        def give():
            """A legjobbak elöl; a rejtettek kimaradnak."""
            rows.sort()
            best = []
            for row in rows:
                if len(best) >= SHOWN:
                    break
                if self._visible(row[3], root, hidden):
                    best.append(row)
            self._tell(self.found, serial, best)
        for path, folder in self._names(serial, terms, root):
            name = os.path.basename(path)
            points = score(name, terms)
            if points is None or not folder and os.path.splitext(name)[1].casefold() in excluded:
                continue
            rows.append((points, path.count("/"), fold(name), path, folder))
            if len(rows) >= MOST:
                break
            if time.monotonic() - last > .25:
                give()
                last = time.monotonic()
        give()
        with self.guard:
            self.left -= 1
            done = self.left <= 0
        if done:
            self._tell(self.ended, serial)

    @staticmethod
    def _visible(path, root, known) -> bool:
        while path != root and len(path) > len(root):
            folder, name = os.path.split(path)
            if folder not in known:
                known[folder] = rejtett.names(folder)
            if name in known[folder]:
                return False
            path = folder
        return True

    def _names(self, serial, terms, root):
        """(útvonal, mappa-e) párok a hely alól; más meghajtóra nem megy át."""
        program = fd_program()
        if program:
            first, *more = map(pattern, terms)
            args = [program, "--ignore-case", "--no-ignore", "--color", "never", "--print0", "--one-file-system",
                    "--max-results", str(MOST), *(x for s in sorted(SKIP) for x in ("--exclude", s)),
                    *(x for p in more for x in ("--and", p)), "--", first, root]
            with self.guard:
                if serial != self.serial:
                    return
                process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                self.running.add(process)
            count, rest = 0, b""
            try:
                while chunk := process.stdout.read1(1 << 16):
                    *whole, rest = (rest + chunk).split(b"\0")
                    for raw in whole:
                        count += 1
                        path = os.fsdecode(raw)
                        yield path.rstrip("/"), path.endswith("/")
            finally:
                process.stdout.close()
                if process.poll() is None:
                    process.kill()
                process.wait()
                with self.guard:
                    self.running.discard(process)
            if count or process.returncode in (0, 1, -9) or serial != self.serial:
                return                                 # egy régi fd nem ismeri az „--and”-et: akkor a saját bejárás jön
        yield from self._walk(serial, terms, root)

    def _walk(self, serial, terms, root):
        try:
            device = os.stat(root).st_dev
        except OSError:
            return
        level = [root]
        while level:
            deeper = []
            for folder in level:
                if serial != self.serial:
                    return
                try:
                    with os.scandir(folder) as entries:
                        rows = [e for e in entries if not e.name.startswith(".") and e.name not in SKIP]
                except OSError:
                    continue
                for entry in rows:
                    try:
                        is_folder = entry.is_dir(follow_symlinks=False)
                    except OSError:
                        continue
                    if all(t in fold(entry.name) for t in terms):
                        yield entry.path, is_folder
                    if is_folder:
                        try:
                            if entry.stat(follow_symlinks=False).st_dev == device:
                                deeper.append(entry.path)
                        except OSError:
                            pass
            level = deeper


# ---------------------------------------------------------------- egy találat
@dataclass
class Hit:
    title: str
    kind: str                                  # a sor jobb szélén: mi ez
    act: object
    note: str = ""
    words: str = ""                            # ezekre a szavakra is megtalálható
    icon: object = None                        # QIcon, vagy függvény, ami elkészíti
    path: str = ""
    points: int = 9
    weight: int = 0                            # azonos pontnál a kisebb kerül előre
    key: str = field(default="")

    def __post_init__(self):
        self.key = self.key or f"{self.kind}|{self.title}|{self.path or self.note}"


def rank(rows, terms) -> list:
    """Az egyéb találatok sorrendben. A cím találata többet ér, mint a kulcsszóé."""
    good = []
    for row in rows:
        points = score(row.title, terms)
        if points is None:
            points = score(f"{row.title} {row.kind} {row.note} {row.words}", terms)
            points = None if points is None else 4 if points < 3 else 5
        if points is not None:
            row.points = points
            good.append(row)
    return sorted(good, key=lambda r: (r.points, r.weight, len(r.title), fold(r.title)))


def blend(others, files) -> list:
    """Elöl a program, parancs vagy oldal, amit beírtak, és a pontosan ilyen nevű mappa; a kulcsszóra illő néhány
    egyéb találat után jönnek a fájlok, hogy azok se csússzanak le."""
    place = {-1: -1, 0: 0, 1: 1, 2: 2, 3: 2.4, 4: 2.5}
    rows, close = [], 0
    for hit in others:
        value = place.get(hit.points, 6)
        close += value >= 2
        rows.append((5.5 if 2 <= value < 6 and close > 5 else value, hit))
    rows += [(.5 if hit.kind == "Mappa" and hit.points == 0 else 3 + hit.points / 2, hit) for hit in files]
    return [hit for _value, hit in sorted(rows, key=lambda r: r[0])]


class HitRow(QStyledItemDelegate):
    def sizeHint(self, _option, _index):
        return QSize(200, ROW)

    def paint(self, p, option, index):
        hit = index.data(Qt.ItemDataRole.UserRole)
        if hit is None:
            return
        rect, ink = option.rect.adjusted(3, 2, -3, -2), QColor(text_ink())
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        if chosen or option.state & QStyle.StateFlag.State_MouseOver:
            p.setPen(QPen(QColor(255, 255, 255, 120 if chosen else 45), 1))
            p.setBrush(QColor(95, 205, 225, 95) if chosen else QColor(255, 255, 255, 22))
            p.drawRoundedRect(rect, 9, 9)
        icon = hit.icon() if callable(hit.icon) else hit.icon
        if icon is not None:
            hit.icon = icon
            icon.paint(p, QRect(rect.left() + 8, rect.top() + 6, 30, 30))
        font = option.font
        font.setPixelSize(11)
        p.setFont(font)
        kind = tr(hit.kind)
        wide = p.fontMetrics().horizontalAdvance(kind)
        p.setPen(faded(ink, 170))
        p.drawText(QRect(rect.right() - wide - 10, rect.top(), wide, rect.height()), Qt.AlignmentFlag.AlignVCenter, kind)
        left, room = rect.left() + 48, rect.width() - 48 - wide - 24
        if hit.note:
            p.drawText(QRect(left, rect.top() + 22, room, 16), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(hit.note, Qt.TextElideMode.ElideMiddle, room))
        font.setPixelSize(13)
        p.setFont(font)
        p.setPen(ink)
        p.drawText(QRect(left, rect.top() + (3 if hit.note else 0), room, 20 if hit.note else rect.height()),
                   Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(hit.title, Qt.TextElideMode.ElideMiddle, room))
        p.restore()


# ---------------------------------------------------------------- az ablak
class SearchDialog(QDialog):
    _apps = pyqtSignal(object)
    _wifi = pyqtSignal(str)

    def __init__(self, extras):
        super().__init__(extras.w)
        self.extras, self.ctrl, self.w, self.st = extras, extras.ctrl, extras.w, extras.st
        self.off, self.chosen, self.beside = switched_off(self.st), None, False
        self.setWindowTitle("Keresés a Kapocsban")
        self.resize(720, 540)
        layout = QVBoxLayout(self)
        self.field = QLineEdit()
        self.field.setPlaceholderText("Fájl, mappa, program, könyvjelző, beállítás, parancs vagy számolás…")
        self.field.setClearButtonEnabled(True)
        layout.addWidget(self.field)
        self.results = QListWidget()
        self.results.setItemDelegate(HitRow(self.results))
        self.results.setMouseTracking(True)
        self.results.setFocusPolicy(Qt.FocusPolicy.NoFocus)            # a nyilak a keresőmezőből is működnek
        self.results.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.results.customContextMenuRequested.connect(self._menu)
        self.results.itemClicked.connect(lambda _item: self.finish())
        self.results.setAccessibleName(tr("Találatok"))
        layout.addWidget(self.results, 1)
        foot = QHBoxLayout()
        self.state = QLabel()
        self.state.setStyleSheet("color: palette(placeholder-text);")
        foot.addWidget(self.state, 1)
        where = QPushButton("Hol keressen?")
        where.setAutoDefault(False)
        where.clicked.connect(lambda: self.leave(lambda: self.show_settings("extras")))
        foot.addWidget(where)
        layout.addLayout(foot)
        self.files, self.file_rows, self.moved = FileSearch(self), {}, False
        self.files.found.connect(self._found)
        self.files.ended.connect(self._ended)
        self.rows = self._pages() + self._commands() + self._downloads() + self._bookmarks() + self._notes()
        self.pause = QTimer(self, singleShot=True, interval=120)
        self.pause.timeout.connect(self._files)
        self.field.textChanged.connect(self.typed)
        self.field.installEventFilter(self)
        self._apps.connect(self._add_apps)
        self._wifi.connect(self._add_wifi)
        if "apps" not in self.off or "commands" not in self.off:
            threading.Thread(target=self._gather, name="kapocs-kereso-programok", daemon=True).start()
        self.typed("")

    # --- források
    def _pages(self) -> list:
        if "settings" in self.off:
            return []
        from .extrak import KEYS, NAMES, enabled
        w, rows = self.w, []
        for label, key, icon in (("Kezdőlap", "home", "house"), ("Letöltések", "downloads", "download"),
                                 ("Telefon", "phone", "smartphone"), ("Programok", "programs", "layout-grid"),
                                 ("Fájlküldés", "remote", "send"), ("Takarítás", "clean", "trash-2")):
            rows.append(Hit(tr(label), "Oldal", lambda k=key: w.select(getattr(w, k + "_index")), icon=_mark(icon)))
        for label, tab in (("Általános", "general"), ("Kezdőlap", "home"), ("Üveghatás", "glass"),
                           ("Biztonság", "security"), ("Meghajtók", "drives"), ("Extrák", "extras"),
                           ("Üvegeffektek", "effects"), ("Üzenetküldés", "messaging"), ("Fájlküldés", "send")):
            rows.append(Hit(tr(label), "Beállítás", lambda t=tab: self.show_settings(t), icon=_mark("settings"), weight=1,
                            words="beállítások settings", key="beallitas|" + tab))
        for key, label in NAMES.items():
            direct = key in KEYS and key not in ("search", "panic") and enabled(self.st, key)
            rows.append(Hit(tr(label), "Extra", (lambda k=key: self.extras.run(k)) if direct
                            else lambda: self.show_settings("extras"), icon=_mark("sparkles"), weight=1))
        return rows

    def _commands(self) -> list:
        if "commands" in self.off:
            return []
        ctrl, rows = self.ctrl, []

        def add(title, icon, act, words="", note=""):
            rows.append(Hit(tr(title), "Parancs", act, tr(note) if note else "", words, _mark(icon)))
        if shutil.which("spectacle"):
            add("Képernyőkép", "monitor", lambda: later("spectacle", "-f"), "képlopás screenshot spectacle", "Az egész képernyő")
            add("Képernyőkép egy területről", "monitor", lambda: later("spectacle", "-r"), "képlopás screenshot spectacle kijelölés")
            add("Képernyőkép küldése a telefonra", "smartphone", lambda: ctrl.handle_command("screenshot", []), "screenshot")
            add("Szöveg felismerése a képernyőről", "scan", lambda: ctrl.handle_command("read-screen", []),
                "ocr kimásolás szövegfelismerés kép fordítás")
        if ctrl.opt("interpreter", True):
            add("Élő tolmács", "headphones", lambda: ctrl.handle_command("interpreter", []),
                "fordítás felirat szinkron videó youtube film angol német hang tolmácsolás subtitle", "Idegen nyelvű videók magyar hanggal és felirattal")
        calc = next(filter(shutil.which, ("kcalc", "gnome-calculator", "qalculate-qt")), "")
        if calc:
            add("Számológép", "plus", lambda: later(calc), "kalkulátor calculator számolás",
                "Ide is beírható a művelet, például: 1200*27%")
        if ctrl.lock_enabled():
            add("Kapocs zárolása", "lock", ctrl.lock, "zár lock")
        if getattr(ctrl, "shelf", None) is not None and ctrl.shelf.enabled():
            add("Kapocs polc", "package", ctrl.shelf.toggle, "gyűjtő fájlok")
        notes = getattr(ctrl, "notes", None)
        if notes is not None and notes.enabled():
            from .jegyzetek import KINDS
            for kind, title, icon in KINDS:
                add(title, icon, lambda k=kind: notes.new(k), "jegyzet cetli todo emlékeztető")
        add("Kapocs újraindítása", "rotate-cw", ctrl.request_restart, "restart")
        if shutil.which("systemsettings"):
            for title, icon, module, words in (
                    ("Hálózat beállításai", "wifi", "kcm_networkmanagement", "wifi wi-fi internet vpn network"),
                    ("Bluetooth beállításai", "bluetooth", "kcm_bluetooth", "fejhallgató egér"),
                    ("Hang beállításai", "volume-2", "kcm_pulseaudio", "hangerő mikrofon hangszóró audio sound"),
                    ("Kijelző beállításai", "monitor", "kcm_kscreen", "monitor felbontás képernyő display"),
                    ("Energiagazdálkodás", "zap", "kcm_powerdevilprofilesconfig", "alvás akkumulátor power"),
                    ("Billentyűparancsok beállítása", "keyboard", "kcm_keys", "gyorsbillentyű shortcut")):
                add(title, icon, lambda m=module: later("systemsettings", m), words, "Rendszerbeállítások")
        return rows

    def _downloads(self) -> list:
        w = self.w
        return [] if "downloads" in self.off else [
            Hit(item.name, "Letöltés", (lambda i=item: self.extras.show_file(i.path)) if item.state == "done" and item.path
                else lambda: w.select(w.downloads_index), icon=_mark("download"), weight=2, path=item.path or "")
            for item in self.ctrl.downloads.items if item.name]

    def _bookmarks(self) -> list:
        if "marks" in self.off:
            return []
        from .konyvjelzok import BOOKMARKS_KEY
        saved = self.st.value(BOOKMARKS_KEY, {}, type=dict)
        return [Hit(str(title) or url, "Könyvjelző", lambda u=url: self.open_link(u), url, icon=_mark("star"), weight=2)
                for url, title in saved.items() if url.startswith(("http://", "https://"))]

    def _notes(self) -> list:
        notes = getattr(self.ctrl, "notes", None)
        return [] if "notes" in self.off or notes is None else notes.hits(Hit, _mark)

    def _gather(self):
        """Ami lassabban derül ki: a telepített programok és a Wi-Fi állapota."""
        from . import nyelv
        signals = []
        if "commands" not in self.off and shutil.which("nmcli"):
            try:
                signals.append((self._wifi, subprocess.run(["nmcli", "radio", "wifi"], capture_output=True, text=True, timeout=3,
                                                           env=dict(os.environ, LC_ALL="C")).stdout.strip()))
            except (OSError, subprocess.SubprocessError):
                pass
        if "apps" not in self.off:
            signals.insert(0, (self._apps, installed_apps(nyelv.language)))
        for signal, value in signals:
            try:
                signal.emit(value)
            except RuntimeError:                       # közben bezárták
                return

    def _add_apps(self, apps):
        self.rows += [Hit(a.name, "Program", lambda p=a.path: launch_app(p), words=a.words, icon=lambda i=a.icon: app_icon(i),
                          path=a.path) for a in apps]
        self.show_rows()

    def _add_wifi(self, state):
        if state in ("enabled", "disabled"):
            on = state == "enabled"
            self.rows.append(Hit(tr("Wi-Fi kikapcsolása") if on else tr("Wi-Fi bekapcsolása"), "Parancs",
                                 lambda: later("nmcli", "radio", "wifi", "off" if on else "on"), tr("Most be van kapcsolva") if on
                                 else tr("Most ki van kapcsolva"), "wifi vezeték nélküli hálózat", _mark("wifi")))
            self.show_rows()

    # --- keresés
    def terms(self) -> list:
        return [t for t in fold(self.field.text()).split() if t]

    def typed(self, _text):
        self.moved = False
        self.files.stop()
        self.file_rows = {}
        terms = self.terms()
        self.searching = "files" not in self.off and len("".join(terms)) >= SHORTEST
        if self.searching:
            self.pause.start()
        else:
            self.pause.stop()
        self.show_rows()

    def _files(self):
        model = getattr(self.w.files_page, "model", None)
        roots = places(self.st)
        here = self.w.files_page.current() or save_dir()
        if here and os.path.isabs(here) and not any(here == r or here.startswith(r.rstrip("/") + "/") for r in roots):
            roots.append(here)                         # ami épp nyitva van, abban mindig keres
        self.serial = self.files.start(self.terms(), roots, tuple(getattr(model, "excluded", ())))

    def _found(self, serial, rows):
        if serial == self.files.serial:
            self.file_rows.update((row[3], row) for row in rows)
            self.show_rows()

    def _ended(self, serial):
        if serial == self.files.serial:
            self.searching = False
            self.show_rows()

    def show_rows(self):
        """Újrarajzolja a listát; amíg a felhasználó nem lépett, az első sor a kijelölt, utána a kiválasztottja marad."""
        terms = self.terms()
        if terms:
            others = rank(self.rows, terms)[:OTHERS]
            answer = calculate(self.field.text()) if "commands" not in self.off else None
            if answer is not None:
                others.insert(0, Hit("= " + answer, "Számológép", lambda: self.copy(answer), tr("Enter: az eredmény másolása"),
                                     icon=_mark("plus"), points=-1, key="szamolas"))
            files = [self._file_hit(row) for row in sorted(self.file_rows.values())[:SHOWN]]
            hits = blend(others, files)
        else:
            hits = [r for r in self.rows if r.kind in ("Oldal", "Parancs", "Extra", "Jegyzet")]
        keep = self.current().key if self.moved and self.current() else None
        self.results.clear()
        at = 0
        for n, hit in enumerate(hits):
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, hit)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, f"{hit.title}, {tr(hit.kind)}")
            if hit.path:
                item.setToolTip(hit.path)
            self.results.addItem(item)
            if hit.key == keep:
                at = n
        if hits:
            self.results.setCurrentRow(at)
        if getattr(self, "searching", False):
            text = tr("Fájlok keresése…")
        elif terms and not hits:
            text = tr("Nincs találat")
        elif any(h.path and h.kind in ("Fájl", "Mappa") for h in hits):
            text = tr("Enter: megnyitás  ·  Ctrl+Enter: megjelenítés a mappájában")
        else:
            text = ""
        self.state.setText(text)

    def _file_hit(self, row) -> Hit:
        points, _depth, _name, path, folder = row
        from .polc import icon_for
        return Hit(os.path.basename(path), "Mappa" if folder else "Fájl", lambda: self.open_path(path, folder),
                   short_path(os.path.dirname(path)), icon=lambda: icon_for(path, folder), path=path, points=points)

    def current(self):
        item = self.results.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    # --- billentyűk és egér
    def eventFilter(self, obj, event):
        if obj is self.field and event.type() == event.Type.KeyPress:
            key, count = event.key(), self.results.count()
            step = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1, Qt.Key.Key_PageDown: 8, Qt.Key.Key_PageUp: -8}.get(key)
            if step and count:
                self.moved = True
                now = self.results.currentRow() + step
                self.results.setCurrentRow(now % count if abs(step) == 1 else max(0, min(count - 1, now)))
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.finish(bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier))
                return True
        return super().eventFilter(obj, event)

    def finish(self, beside=False):
        """beside: a fájl helyett a mappája nyíljon meg, benne kijelölve."""
        hit = self.current()
        if hit is not None:
            self.leave((lambda: self.extras.show_file(hit.path)) if beside and hit.kind in ("Fájl", "Mappa") else hit.act)

    def leave(self, act):
        self.chosen = act                              # a művelet az ablak bezárása után indul
        self.accept()

    def done(self, result):
        self.pause.stop()
        self.files.stop()
        super().done(result)

    def _menu(self, pos):
        item = self.results.itemAt(pos)
        hit = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if hit is None or hit.kind not in ("Fájl", "Mappa"):
            return
        self.results.setCurrentItem(item)
        menu = QMenu(self)
        menu.addAction("Megnyitás", self.finish)
        menu.addAction("Megjelenítés a fájlkezelőben", lambda: self.finish(True))
        if self.ctrl.shelf.enabled():
            menu.addAction("Kapocs polcra", lambda: self.ctrl.shelf.add([hit.path]))
        menu.addAction("Elérési út másolása", lambda: QApplication.clipboard().setText(hit.path))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.results.viewport().mapToGlobal(pos))

    # --- műveletek
    def copy(self, text):
        QApplication.clipboard().setText(text)

    def show_settings(self, tab):
        w = self.w
        if w.settings_form:
            w.stack.setCurrentIndex(w.settings_index)
            w.settings_form.show_tab(tab)
        else:
            w.open_settings(tab)

    def open_path(self, path, folder):
        if folder or not os.path.exists(path):
            self.extras.show_file(path)
        else:
            self.w.files_page.pane()._open_path(path)

    def open_link(self, url):
        """Új lapon, a Kezdőlap első látható webkártyáján; ha nincs ilyen, a rendszer böngészőjében."""
        home = self.w.home_page
        shown = home.dash.visible_ids()
        for cid, card in home.web_cards.items():
            if cid in shown and card.private_profile is None:
                card.open_url(url)
                self.w.open_webcard(cid)
                return
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(url))


def _mark(name):
    return lambda: lucide_icon(name, text_ink())


def app_icon(name) -> QIcon:
    icon = QIcon(name) if os.path.isabs(name) else QIcon.fromTheme(name)
    return icon if not icon.isNull() else lucide_icon("layout-grid", text_ink())


def later(program, *args):
    """Rövid várakozás után indul, hogy a keresőablak addigra eltűnjön (pl. képernyőképnél)."""
    QTimer.singleShot(350, lambda: QProcess.startDetached(program, list(args)))


def launch_app(path):
    if shutil.which("gio"):
        QProcess.startDetached("gio", ["launch", path])
    elif shutil.which("kioclient"):
        QProcess.startDetached("kioclient", ["exec", path])


def open_search(extras):
    dialog = SearchDialog(extras)
    dialog.field.setFocus()
    if dialog.exec() and not extras.ctrl.locked and dialog.chosen is not None:
        dialog.chosen()
    dialog.deleteLater()


# ---------------------------------------------------------------- beállítások
class SearchSettings(QGroupBox):
    """Miben és hol kereshet (Beállítások → Extrák)."""

    def __init__(self, ctrl):
        super().__init__("Gyorskereső: miben és hol keressen")
        self.ctrl = ctrl
        lay = QVBoxLayout(self)
        off = switched_off(ctrl.settings)
        row = QHBoxLayout()
        self.sources = {}
        columns = [QVBoxLayout() for _ in range(2)]
        for n, (key, label) in enumerate(SOURCES):
            check = QCheckBox(label)
            check.setChecked(key not in off)
            self.sources[key] = check
            columns[n * 2 // len(SOURCES)].addWidget(check)
        for column in columns:
            column.addStretch(1)
            row.addLayout(column)
        lay.addLayout(row)
        hint = QLabel("A fájlokat csak a bejelölt helyeken keresi, élőben, tárolt lista nélkül. A rejtett elemek nem jelennek meg. "
                      "Hálózati meghajtón a keresés lassabb. Rendszerszintű gyorsbillentyűhöz: kapocs --kereses")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(hint)
        self.list = QListWidget()
        self.list.setFixedHeight(150)
        self.list.setAccessibleName(tr("Hol keressen?"))
        lay.addWidget(self.list)
        chosen = places(ctrl.settings)
        drives = [d for d in getattr(ctrl.window, "drive_ids", {}).values() if getattr(d, "usable", True)]
        names = {os.path.expanduser("~"): tr("Saját mappa")}
        names.update({os.path.normpath(d.path): d.label for d in drives if d.path})
        for path in dict.fromkeys([*names, *chosen]):
            self._add(path, names.get(path, ""), path in chosen)
        more = QPushButton("Mappa hozzáadása…")
        more.clicked.connect(self._choose)
        lay.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)
        self.sources["files"].toggled.connect(self.list.setEnabled)
        self.list.setEnabled(self.sources["files"].isChecked())

    def _add(self, path, label, on):
        item = QListWidgetItem(f"{label}  ·  {short_path(path)}" if label else short_path(path))
        item.setData(Qt.ItemDataRole.UserRole, path)
        item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.list.addItem(item)

    def _choose(self):
        path = QFileDialog.getExistingDirectory(self, tr("Melyik mappában kereshet?"), os.path.expanduser("~"))
        rows = [self.list.item(n) for n in range(self.list.count())]
        same = next((r for r in rows if path and r.data(Qt.ItemDataRole.UserRole) == os.path.normpath(path)), None)
        if same is not None:
            same.setCheckState(Qt.CheckState.Checked)
        elif path:
            self._add(os.path.normpath(path), "", True)

    def save(self):
        rows = [self.list.item(n) for n in range(self.list.count())]
        self.ctrl.settings.setValue(PLACES, json.dumps([r.data(Qt.ItemDataRole.UserRole) for r in rows if r.checkState()
                                                        == Qt.CheckState.Checked], ensure_ascii=False))
        self.ctrl.settings.setValue(OFF, ",".join(k for k, check in self.sources.items() if not check.isChecked()))
