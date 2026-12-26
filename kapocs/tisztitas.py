"""Tisztítás: helyfelszabadítás a saját mappában (gyorsítótár, bélyegképek, Kuka, régi letöltések)
és a rendszerben (csomag-gyorsítótár, árva csomagok, régi naplók). Előbb megméri, mennyi hely
szabadulna fel; a rendszer-tisztítás egyetlen jelszókéréssel (pkexec) fut. A Kezdőlap kártyája
és a bal sáv Tisztítás oldala is ezt használja."""
from .kezdolap import *  # noqa: F401,F403
from .rendszer import *  # noqa: F401,F403
from .duplikatum import *  # noqa: F401,F403
from . import kuka
from .nyelv import tr

DOWNLOADS_DAYS = 90          # ennél régebbi letöltések (alapból nincs bejelölve)
JOURNAL_KEEP = "2weeks"      # a rendszernaplóból ennyi marad


# ---------------------------------------------------------------- mérés
def dir_usage(path, skip=()) -> int:
    """Egy mappa valódi helyfoglalása bájtban (linkeket nem követ, olvashatatlant kihagy)."""
    total = 0
    stack = [path]
    while stack:
        p = stack.pop()
        try:
            with os.scandir(p) as it:
                for e in it:
                    if p == path and e.name in skip:
                        continue
                    try:
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    total += getattr(st, "st_blocks", 0) * 512 or st.st_size
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
        except OSError:
            continue
    return total


_UNITS = {"b": 1, "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3, "tib": 1024 ** 4,
          "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3, "t": 1024 ** 4,
          "kb": 1000, "mb": 1000 ** 2, "gb": 1000 ** 3}


def parse_size(num: str, unit: str) -> int:
    try:
        return int(float(num.replace(",", ".")) * _UNITS.get(unit.strip().lower(), 1))
    except ValueError:
        return 0


def _run(cmd, timeout=60) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, LC_ALL="C"))
        return r.stdout + r.stderr
    except (OSError, subprocess.SubprocessError):
        return ""


def paccache_saving(args) -> int:
    """paccache próbafutás: „disk space saved: 1.53 GiB” → bájt."""
    m = re.search(r"disk space saved:\s*([\d.,]+)\s*([KMGT]?i?B)", _run(["paccache", "-d", *args]))
    return parse_size(m.group(1), m.group(2)) if m else 0


def pacman_orphans():
    """Árva csomagok (függőségként kerültek fel, de már semmi sem kell nekik): (nevek, méret)."""
    names = [ln.strip() for ln in _run(["pacman", "-Qdtq"]).splitlines() if ln.strip()]
    if not names:
        return [], 0
    size = 0
    for m in re.finditer(r"Installed Size\s*:\s*([\d.,]+)\s*([KMGT]?i?B)", _run(["pacman", "-Qi", *names])):
        size += parse_size(m.group(1), m.group(2))
    return names, size


def journal_usage() -> int:
    m = re.search(r"take up\s*([\d.,]+)\s*([KMGT]?)", _run(["journalctl", "--disk-usage"]))
    return parse_size(m.group(1), m.group(2) or "b") if m else 0


def _home(*p):
    return os.path.join(os.path.expanduser("~"), *p)


def cache_dir():
    return os.environ.get("XDG_CACHE_HOME") or _home(".cache")


def trash_dir():
    return kuka.home_trash()


def thumb_dirs() -> list:
    """A közös bélyegkép-tár és a Kapocs saját előkép-tárai (a fájlkezelőé és a duplikátumkeresőé).
    A ~/.cache/kapocs többi része (pl. a csevegők böngészős gyorsítótára) marad."""
    cd = cache_dir()
    return [os.path.join(cd, "thumbnails"), os.path.join(cd, "kapocs", "elokep"),
            os.path.join(cd, "kapocs", "elonezet")]


def _own_cache_names():
    """A saját (futó) Kapocs gyorsítótára kimarad, különben a Messenger menet közben elveszítené."""
    try:
        return {n for n in os.listdir(cache_dir()) if "kapocs" in n.lower()} | {"thumbnails"}
    except OSError:
        return {"thumbnails"}


def old_downloads():
    """A Letöltések mappa közvetlen elemei közül a DOWNLOADS_DAYS napnál régebbiek."""
    d = downloads_dir()
    limit = time.time() - DOWNLOADS_DAYS * 86400
    out = []
    try:
        for e in os.scandir(d):
            try:
                if e.stat(follow_symlinks=False).st_mtime < limit:
                    out.append(e.path)
            except OSError:
                pass
    except OSError:
        pass
    return out


def measure() -> list:
    """Az összes tisztítható tétel a becsült felszabaduló hellyel (háttérszálban fut).
    Tétel: dict(key, group, name, desc, size, default, detail)."""
    items = []
    cd = cache_dir()
    items.append(dict(key="cache", group="home", name="Programok gyorsítótára",
                      desc=f"{cd} – a programok újra létrehozzák, amire szükségük van",
                      size=dir_usage(cd, skip=_own_cache_names()), default=True))
    items.append(dict(key="thumbs", group="home", name="Bélyegképek",
                      desc="A fájlkezelők (a Kapocsé is) előnézeti képei – kell esetén újra elkészülnek",
                      size=sum(dir_usage(d) for d in thumb_dirs()), default=True))
    bins = [(drive, folder, dir_usage(folder)) for drive, folder in kuka.trashes()
            if folder == trash_dir() or os.access(folder, os.W_OK)]          # csak olvasható meghajtón nincs mit üríteni
    full = [(drive, size) for drive, folder, size in bins if kuka.contents(folder, 1)]
    items.append(dict(key="trash", group="home", name="Kuka ürítése",
                      desc=(tr("A kukába tett fájlok végleges törlése") + ": "
                            + ", ".join(f"{tr(drive)} ({human_size(size)})" for drive, size in full)) if full
                      else "A kukába tett fájlok végleges törlése",
                      size=sum(size for _drive, _folder, size in bins), default=True,
                      detail=[folder for _drive, folder, _size in bins]))
    old = old_downloads()
    items.append(dict(key="downloads", group="home", name=f"{DOWNLOADS_DAYS} napnál régebbi letöltések",
                      desc=f"{len(old)} elem a Letöltések mappában – végleges törlés, nézd át előtte!",
                      # a link csak link: a clean_home is csak azt törli, a célját nem
                      size=sum(dir_usage(p) if os.path.isdir(p) and not os.path.islink(p)
                               else os.lstat(p).st_size for p in old if os.path.lexists(p)),
                      default=False, detail=old))

    if shutil.which("pacman"):
        if shutil.which("paccache"):
            items.append(dict(key="pkgcache", group="system", name="Csomag-gyorsítótár",
                              desc="Régi csomagverziók a /var/cache/pacman/pkg-ben – a legutóbbi megmarad",
                              size=paccache_saving(["-k1"]) + paccache_saving(["-uk0"]), default=True))
        names, size = pacman_orphans()
        items.append(dict(key="orphans", group="system", name=f"Árva csomagok ({len(names)} db)",
                          desc=("Függőségként települtek, de már semmi sem használja őket: "
                                + ", ".join(names[:8]) + (" …" if len(names) > 8 else "")) if names
                          else "Nincs árva csomag.",
                          size=size, default=False, detail=names))
    elif shutil.which("apt-get"):
        items.append(dict(key="aptcache", group="system", name="Csomag-gyorsítótár",
                          desc="Letöltött .deb csomagok a /var/cache/apt/archives-ben",
                          size=dir_usage("/var/cache/apt/archives"), default=True))
        rm = re.findall(r"^Remv (\S+)", _run(["apt-get", "-s", "autoremove"]), re.M)
        items.append(dict(key="autoremove", group="system", name=f"Nem használt csomagok ({len(rm)} db)",
                          desc=("Függőségként települtek, már semmi sem kell nekik: "
                                + ", ".join(rm[:8]) + (" …" if len(rm) > 8 else "")) if rm
                          else "Nincs ilyen csomag.", size=None, default=False, detail=rm))
    if shutil.which("journalctl"):
        items.append(dict(key="journal", group="system", name="Régi rendszernaplók",
                          desc=f"A 2 hétnél régebbi naplók törlése (most összesen {human_size(journal_usage())})",
                          size=None, default=True))
    return items


# ---------------------------------------------------------------- tisztítás
def _empty_dir(path, skip=()):
    for name in os.listdir(path) if os.path.isdir(path) else []:
        if name in skip:
            continue
        p = os.path.join(path, name)
        try:
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p, ignore_errors=True)
            else:
                os.remove(p)
        except OSError:
            pass


def clean_home(keys, detail):
    """A saját mappás tételek törlése (jelszó nélkül)."""
    if "cache" in keys:
        _empty_dir(cache_dir(), skip=_own_cache_names())
    if "thumbs" in keys:
        for d in thumb_dirs():
            _empty_dir(d)
    if "trash" in keys:
        # csak az a kuka ürül, amelyik a mérésben szerepelt, és most is ugyanott van
        known = {folder for _drive, folder in kuka.trashes()}
        for folder in detail.get("trash") or [trash_dir()]:
            if folder not in known:
                continue
            for sub in ("files", "info", "expunged"):
                if not os.path.islink(os.path.join(folder, sub)):
                    _empty_dir(os.path.join(folder, sub))
            try:                                 # a mappák méretének gyorsítótára (Dolphin)
                os.remove(os.path.join(folder, "directorysizes"))
            except OSError:
                pass
    if "downloads" in keys:
        for p in detail.get("downloads") or []:
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p, ignore_errors=True)
                elif os.path.lexists(p):
                    os.remove(p)
            except OSError:
                pass


def system_script(keys, detail) -> str:
    """A rendszer-tisztítás parancsai egyben (egy jelszókéréssel fut, rootként)."""
    cmds = []
    if "pkgcache" in keys:
        cmds += ["paccache -rk1", "paccache -ruk0"]
    if "orphans" in keys and detail.get("orphans"):
        names = " ".join(re.sub(r"[^A-Za-z0-9@._+-]", "", n) for n in detail["orphans"])
        cmds.append(f"pacman -Rns --noconfirm {names}")
    if "aptcache" in keys:
        cmds.append("apt-get clean")
    if "autoremove" in keys and detail.get("autoremove"):
        cmds.append("DEBIAN_FRONTEND=noninteractive apt-get -y autoremove")
    if "journal" in keys:
        cmds.append(f"journalctl --vacuum-time={JOURNAL_KEEP}")
    return " && ".join(cmds)              # az első hibánál megáll, és annak az oka látszik


def run_system(script) -> str:
    """pkexec-kel futtatja (grafikus jelszókérés). Hibaszöveget ad vissza, vagy üreset."""
    if not script:
        return ""
    if not shutil.which("pkexec"):
        return "nopkexec"
    try:
        r = subprocess.run(["pkexec", "sh", "-c", script], capture_output=True, text=True, timeout=1800)
    except (OSError, subprocess.SubprocessError) as e:
        return str(e)
    if r.returncode in (126, 127):
        return "A jelszókérést megszakítottad – a rendszer-tisztítás kimaradt."
    if r.returncode != 0:
        return (r.stderr or r.stdout).strip()[-300:] or "A rendszer-tisztítás nem sikerült."
    return ""


class Cleaner(QObject):
    """Mérés és tisztítás a háttérben; az eredményt jelzésekkel adja a felületnek."""
    measured = pyqtSignal(list)
    cleaned = pyqtSignal(int, str)          # (felszabadult bájt, hibaüzenet)
    _m = pyqtSignal(list)
    _c = pyqtSignal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items, self.busy = [], False
        self._m.connect(self._measured)
        self._c.connect(self._cleaned)

    def measure(self):
        if self.busy:
            return
        self.busy = True

        def work():
            try:
                items = measure()
            except Exception:  # a mérés hibája után is lehessen újra próbálkozni
                import logging
                logging.exception("A helyfelszabadítás mérése sikertelen")
                items = []
            self._tell("_m", items)
        threading.Thread(target=work, daemon=True).start()

    def _tell(self, name, *args):
        """A jelzést csak a munka végén szabad elővenni: ha az ablak közben törlődött, így hibát ad, és nem
        felszabadított memóriára mutat (attól kilépéskor összeomlott a Kapocs)."""
        try:
            getattr(self, name).emit(*args)
        except RuntimeError:
            pass

    def _measured(self, items):
        self.busy = False
        self.items = items
        self.measured.emit(items)

    def total(self, keys=None) -> int:
        return sum(i["size"] or 0 for i in self.items
                   if (i["default"] if keys is None else i["key"] in keys))

    def clean(self, keys):
        if self.busy:
            return
        self.busy = True
        detail = {i["key"]: i.get("detail") for i in self.items}
        places = {}                              # eszközönként egy hely, hogy semmi ne számítson kétszer
        for place in [os.path.expanduser("~"), "/"] + (list(detail.get("trash") or ()) if "trash" in keys else []):
            if os.path.isdir(place):
                places.setdefault(kuka.device(place), place)

        def free():
            out = {}
            for place in places.values():
                try:
                    out[place] = shutil.disk_usage(place).free
                except OSError:                  # közben leválasztották
                    pass
            return out
        before = free()

        def work():
            clean_home(keys, detail)
            err = run_system(system_script(keys, detail))
            freed = sum(max(0, now - before[place]) for place, now in free().items() if place in before)
            self._tell("_c", freed, err)
        threading.Thread(target=work, daemon=True).start()

    def _cleaned(self, freed, err):
        self.busy = False
        self.cleaned.emit(freed, err)
        self.measure()


def confirm_clean(parent, items, keys) -> bool:
    chosen = [i for i in items if i["key"] in keys]
    if not chosen:
        return False
    lines = [f"• {i['name']}" + (f" – {human_size(i['size'])}" if i["size"] else "") for i in chosen]
    sys_part = any(i["group"] == "system" for i in chosen)
    text = ("Ezeket törlöm:\n" + "\n".join(lines)
            + ("\n\nA rendszer-tisztításhoz a gép jelszót kér." if sys_part else "")
            + "".join(f"\n\n⚠ {i['desc']}" for i in chosen if i["key"] == "trash" and i["size"])
            + ("\n\n⚠ A régi letöltések véglegesen törlődnek!" if "downloads" in keys else ""))
    return confirm(parent, text)


# ---------------------------------------------------------------- Tisztítás oldal
class CleanPage(QWidget):
    def __init__(self, ctrl, cleaner, parent=None):
        super().__init__(parent)
        self.ctrl, self.cleaner = ctrl, cleaner
        self.checks, self.sizes = {}, {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = self.scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(26, 20, 26, 24)
        self.lay.setSpacing(14)
        title = QLabel("Tisztítás")
        f = title.font()
        f.setPixelSize(26)
        f.setBold(True)
        title.setFont(f)
        self.lay.addWidget(title)

        top = HCard()
        top.inner = True
        row = QHBoxLayout()
        self.total = big_label("green")
        self.total.setText("…")
        row.addWidget(self.total)
        self.total_hint = QLabel("felszabadítható a kijelöltekkel")
        self.total_hint.setProperty("muted", True)
        row.addWidget(self.total_hint, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        self.go_btn = QPushButton("Tisztítás")
        self.go_btn.clicked.connect(lambda: self.run())
        row.addWidget(self.go_btn)
        self.again_btn = QPushButton("Újramérés")
        self.again_btn.clicked.connect(self.remeasure)
        row.addWidget(self.again_btn)
        top.lay.addLayout(row)
        self.status = QLabel("Mérés…")
        self.status.setProperty("muted", True)
        self.status.setWordWrap(True)
        top.lay.addWidget(self.status)
        self.lay.addWidget(top)

        self.home_card = HCard("Saját mappa", "folder")
        self.sys_card = HCard("Rendszer – jelszót kér", "hard-drive")
        self.home_card.inner = self.sys_card.inner = True
        self.lay.addWidget(self.home_card)
        self.lay.addWidget(self.sys_card)
        self.dup = DupCard(ctrl)
        self.lay.addWidget(self.dup)
        self.lay.addStretch(1)
        self.setStyleSheet(home_style(ctrl.opt("glass", True), inner=True))
        cleaner.measured.connect(self.fill)
        cleaner.cleaned.connect(self.done)

    def apply_style(self, glass):
        self.setStyleSheet(home_style(glass, inner=True))

    def showEvent(self, e):
        super().showEvent(e)
        if not self.cleaner.items and not self.cleaner.busy:
            self.remeasure()

    def remeasure(self):
        self.status.setText("Mérés…")
        self.go_btn.setEnabled(False)             # mérés közben nincs mit tisztítani
        self.again_btn.setEnabled(False)
        self.cleaner.measure()

    def _row(self, card, it):
        r = QHBoxLayout()
        cb = QCheckBox(it["name"])
        cb.setChecked(self.checks[it["key"]].isChecked() if it["key"] in self.checks else it["default"])
        cb.toggled.connect(self._update_total)
        cb.setToolTip(it["desc"])
        r.addWidget(cb, 1)
        size = QLabel(human_size(it["size"]) if it["size"] else ("–" if it["size"] is None else "0 B"))
        size.setProperty("muted", True)
        r.addWidget(size)
        card.lay.addLayout(r)
        desc = QLabel(it["desc"])
        desc.setProperty("muted", True)
        desc.setWordWrap(True)
        desc.setContentsMargins(26, 0, 0, 6)
        card.lay.addWidget(desc)
        self.checks[it["key"]] = cb

    def _clear(self, card):
        while card.lay.count() > 1:                       # a fejléc (cím) marad
            it = card.lay.takeAt(1)
            lay = it.layout()
            if lay is not None:
                while lay.count():
                    w = lay.takeAt(0).widget()
                    if w:
                        w.deleteLater()
            elif it.widget():
                it.widget().deleteLater()

    def fill(self, items):
        old = {k: cb.isChecked() for k, cb in self.checks.items()}
        self._clear(self.home_card)
        self._clear(self.sys_card)
        self.checks = {}
        for it in items:
            self._row(self.home_card if it["group"] == "home" else self.sys_card, it)
            if it["key"] in old:
                self.checks[it["key"]].setChecked(old[it["key"]])
        self.sys_card.setVisible(any(i["group"] == "system" for i in items))
        self.status.setText("A rendszernaplóknál a felszabaduló hely előre nem mérhető, "
                            "ezért nincs benne az összegben.")
        if not items:
            self.status.setText("A mérés nem sikerült. Próbáld újra.")
        self.go_btn.setEnabled(bool(items))
        self.again_btn.setEnabled(True)
        self._update_total()

    def keys(self):
        return {k for k, cb in self.checks.items() if cb.isChecked()}

    def _update_total(self):
        self.total.setText(human_size(self.cleaner.total(self.keys())))

    def run(self, keys=None):
        keys = self.keys() if keys is None else keys
        if not keys or self.cleaner.busy:
            return
        if not confirm_clean(self.window(), self.cleaner.items, keys):
            return
        self.status.setText("Tisztítás folyamatban… (a rendszer-tisztításhoz jelszót kér a gép)")
        self.go_btn.setEnabled(False)
        self.again_btn.setEnabled(False)
        self.cleaner.clean(keys)

    def done(self, freed, err):
        # a gombok a tisztítás utáni újramérés végén (fill) kapcsolnak vissza
        if err == "nopkexec":
            err = ("A rendszer-tisztításhoz nem találtam a pkexec-et. Futtasd terminálban:\n"
                   + system_script(self.keys(), {i["key"]: i.get("detail") for i in self.cleaner.items}))
        msg = f"✅ Kész: {human_size(freed)} szabadult fel." + (f"\n⚠ {err}" if err else "")
        self.status.setText(msg)
        self.ctrl.notify(APP_NAME, msg)


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
