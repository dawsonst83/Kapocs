"""GitHub-frissítés: a Kapocs jelzi az új verziót, majd kérésre vagy kilépéskor telepíti.
A telepített példány frissül (~/.local/lib/kapocs-app), és az előző verzió visszaállítható."""
from .common import *  # noqa: F401,F403

import tarfile as _tarfile
import py_compile as _py_compile
import urllib.request as _ureq
import urllib.error as _uerr

UPDATE_REPO = "dawsonst83/Kapocs"
UPDATE_BRANCH = "main"
API = f"https://api.github.com/repos/{UPDATE_REPO}"
RAW = f"https://raw.githubusercontent.com/{UPDATE_REPO}"
RELEASES = f"https://github.com/{UPDATE_REPO}/releases/download"
CHANGES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "valtozasok.txt")
PKG_DIR = os.path.dirname(os.path.abspath(__file__))          # …/kapocs-app/kapocs
APP_DIR = os.path.dirname(PKG_DIR)                             # …/kapocs-app
BACKUP_DIR = os.path.join(APP_DIR, "kapocs.elozo")


def version_tuple(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4]) or (0,)


def is_installed_copy() -> bool:
    """Igaz, ha ez a telepített példány (nem a forrásmappából, inditas.py-val fut)."""
    return os.path.basename(APP_DIR) == "kapocs-app" and not os.path.exists(
        os.path.join(APP_DIR, ".git"))


def _get(url, timeout=20, limit=50 * 1024 * 1024) -> bytes:
    req = _ureq.Request(url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}",
                                      "Accept": "application/vnd.github+json",
                                      "Cache-Control": "no-cache"})
    with _ureq.urlopen(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("túl nagy letöltés")
    return data


def latest_commit() -> str:
    """A tároló legfrissebb mentésének azonosítója (sha)."""
    return json.loads(_get(f"{API}/commits/{UPDATE_BRANCH}", limit=4 * 1024 * 1024))["sha"]


def remote_version(sha: str):
    """Az adott mentésben lévő verzió (szöveg), vagy None."""
    text = _get(f"{RAW}/{sha}/kapocs/common.py", limit=2 * 1024 * 1024).decode("utf-8", "ignore")
    m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else None


def ci_verdict(data: dict) -> str:
    """A GitHubon lefutott automatikus próbák eredménye:
    nincs (nincs próba) / fut (még tart) / piros (valami hibás) / zold (minden rendben)."""
    runs = (data or {}).get("check_runs") or []
    if not runs:
        return "nincs"
    if any(r.get("status") != "completed" for r in runs):
        return "fut"
    if any(r.get("conclusion") not in ("success", "neutral", "skipped") for r in runs):
        return "piros"
    return "zold"


def ci_status(sha: str) -> str:
    return ci_verdict(json.loads(_get(f"{API}/commits/{sha}/check-runs", limit=4 * 1024 * 1024)))


def load_changes(path: str = CHANGES_FILE):
    """[(verzió, [pontok…]), …] a valtozasok.txt-ből (## 1.8 / - pont)."""
    out, cur = [], None
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip()
                m = re.match(r"^##\s*([\d.]+)", line)
                if m:
                    cur = (m.group(1), [])
                    out.append(cur)
                elif cur and line.startswith("- "):
                    cur[1].append(line[2:])
                elif cur and line.startswith("  ") and cur[1]:
                    cur[1][-1] += " " + line.strip()
    except OSError:
        pass
    return out


def changes_since(old: str):
    """A régi verzió óta megjelent újdonságok, a legújabb elöl."""
    return [(v, items) for v, items in load_changes() if version_tuple(v) > version_tuple(old)]


def _signed_release(version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Érvénytelen kiadási verzió.")
    public_key = os.path.join(PKG_DIR, "update-public.pem")
    openssl = shutil.which("openssl")
    if not openssl or not os.path.isfile(public_key):
        raise ValueError("A frissítéshez szükséges ellenőrzőkulcs vagy az OpenSSL hiányzik.")
    url = f"{RELEASES}/v{version}/Kapocs-{version}.tar.gz"
    data = _get(url)
    signature = _get(url + ".sig", limit=64)
    if len(signature) != 64:
        raise ValueError("Érvénytelen frissítési aláírás.")
    with tempfile.TemporaryDirectory(prefix="kapocs-alairas-") as tmp:
        payload = os.path.join(tmp, "update.tar.gz")
        sigfile = os.path.join(tmp, "update.sig")
        with open(payload, "wb") as file:
            file.write(data)
        with open(sigfile, "wb") as file:
            file.write(signature)
        check = subprocess.run(
            [openssl, "pkeyutl", "-verify", "-pubin", "-inkey", public_key,
             "-rawin", "-in", payload, "-sigfile", sigfile],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        )
        if check.returncode:
            raise ValueError("A frissítési csomag aláírása nem érvényes.")
    return data


def _install_from_tarball(data: bytes, expected_version=None) -> str:
    """Kicsomagolja, ellenőrzi, és kicseréli a programot. Visszaadja az új verziót."""
    tmp = tempfile.mkdtemp(prefix="kapocs-frissites-", dir=APP_DIR)
    try:
        with _tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
            members = []
            for m in tf.getmembers():
                parts = m.name.split("/")
                # csak a tároló kapocs/ mappája kell; semmi abszolút út, „..”, link vagy eszközfájl
                if (len(parts) < 3 or parts[1] != "kapocs" or ".." in parts or m.name.startswith("/")
                        or not (m.isfile() or m.isdir())):
                    continue
                m.name = "/".join(parts[1:])
                members.append(m)
            if not members:
                raise ValueError("a letöltésben nincs kapocs/ mappa")
            try:
                tf.extractall(tmp, members=members, filter="data")
            except TypeError:                                   # régebbi Python
                tf.extractall(tmp, members=members)
        new_pkg = os.path.join(tmp, "kapocs")
        common = os.path.join(new_pkg, "common.py")
        if not os.path.isfile(os.path.join(new_pkg, "main.py")) or not os.path.isfile(common):
            raise ValueError("hiányos letöltés")
        for root, _dirs, files in os.walk(new_pkg):           # minden modul lefordul?
            for fn in files:
                if fn.endswith(".py"):
                    _py_compile.compile(os.path.join(root, fn), doraise=True,
                                        cfile=os.path.join(tmp, "_ellenorzes.pyc"))
        with open(common, encoding="utf-8") as f:
            m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', f.read(), re.M)
        new_version = m.group(1) if m else "?"
        if expected_version is not None and new_version != expected_version:
            raise ValueError("A hitelesített csomag verziója eltér a kért kiadástól.")
        # csere: a régi megy félre (visszaállítható), az új a helyére
        _force_remove(BACKUP_DIR)
        os.rename(PKG_DIR, BACKUP_DIR)
        try:
            os.rename(new_pkg, PKG_DIR)
        except OSError:
            os.rename(BACKUP_DIR, PKG_DIR)
            raise
        return new_version
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _force_remove(path):
    """A régi mentés biztosan eltűnik a csere előtt (írásvédett fájl, vagy fájl a mappa helyén is)."""
    if not os.path.lexists(path):
        return
    if os.path.islink(path) or not os.path.isdir(path):
        os.unlink(path)
        return
    for root, dirs, files in os.walk(path):
        for n in dirs + files:
            try:
                os.chmod(os.path.join(root, n), 0o700)
            except OSError:
                pass
    shutil.rmtree(path, ignore_errors=True)


def rollback() -> str:
    """Visszaállítja az előző verziót. Üres szöveg = siker."""
    if not os.path.isdir(BACKUP_DIR):
        return "Nincs elmentett előző verzió."
    tmp = PKG_DIR + ".csere"
    try:
        shutil.rmtree(tmp, ignore_errors=True)
        os.rename(PKG_DIR, tmp)
        os.rename(BACKUP_DIR, PKG_DIR)
        os.rename(tmp, BACKUP_DIR)                  # így az újabbra is vissza lehet váltani
    except OSError as e:
        return f"Nem sikerült: {e}"
    return ""


def backup_version():
    try:
        with open(os.path.join(BACKUP_DIR, "common.py"), encoding="utf-8") as f:
            m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', f.read(), re.M)
        return m.group(1) if m else None
    except OSError:
        return None


def restart_command(show: bool = True, argv=None, drop_mode: bool = False) -> list:
    """Az újraindítás parancsa. show: az új példány ablakkal induljon (a felhasználó kérte), vagy
    rejtve, a tálcán (háttérben frissült, miközben az ablak nem látszott).
    drop_mode: a --window / --desktop kapcsoló nélkül, mert a Beállításokban most választott mód az érvényes."""
    import shlex as _shlex  # noqa: F401
    argv = list(sys.argv if argv is None else argv)
    args = [a for a in argv[1:] if a != "--hidden" and not (
        drop_mode and (a in ("--window", "--desktop") or a.startswith("--desktop=")))] + ([] if show else ["--hidden"])
    prog = os.path.realpath(argv[0]) if argv else ""
    if prog and not prog.startswith(PKG_DIR + os.sep):
        return [sys.executable, prog] + args              # indító (~/.local/bin/kapocs, inditas.py)
    # a csomagon belüli fájlból (python -m kapocs) közvetlenül nem indítható: a csomagot töltjük be
    code = f"import sys; sys.path.insert(0, {APP_DIR!r}); from kapocs.main import main; sys.exit(main())"
    return [sys.executable, "-c", code] + args


def restart_app(show: bool = True, drop_mode: bool = False, *, manual=False):
    """Újraindítás: a régi példány kilép, az új 2 mp múlva indul (az egypéldányos zár miatt)."""
    import shlex as _shlex
    # Kézi újraindításkor ne ismételjük meg az indításkori küldést vagy letöltést.
    argv = None
    if manual:
        argv = sys.argv[:1] + [a for a in sys.argv[1:] if a in ("--window", "--desktop") or a.startswith("--desktop=")]
    cmd = "sleep 2; exec " + " ".join(_shlex.quote(x) for x in restart_command(show, argv, drop_mode))
    QProcess.startDetached("sh", ["-c", cmd])


class Updater(QObject):
    """Háttérben ellenőriz és telepít; a felület a jelzéseket kapja (a fő szálon)."""
    sig_result = pyqtSignal(str, str, str)       # (állapot, verzió, üzenet)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy = False
        self._swap = threading.Lock()
        self._cancelled = self._installing = False

    def check(self, install: bool):
        if self.busy:
            return
        self.busy = True
        self._cancelled = self._installing = False
        threading.Thread(target=self._work, args=(install,), daemon=True).start()

    def cancel(self) -> bool:
        """A letöltés eldobása. Hamis, ha már a programfájlok cseréje tart: azt meg kell várni, mert félbehagyva
        a Kapocs nem indulna el."""
        with self._swap:
            if self._installing:
                return False
            self._cancelled = True
            return True

    def _begin_swap(self) -> bool:
        with self._swap:
            self._installing = not self._cancelled
            return self._installing

    def _emit(self, *a):
        try:
            self.sig_result.emit(*a)
        except RuntimeError:
            pass

    def _work(self, install):
        try:
            sha = latest_commit()
            rv = remote_version(sha)
            if not rv:
                self._emit("error", "", "Nem található verziószám a GitHubon.")
            elif version_tuple(rv) <= version_tuple(APP_VERSION):
                self._emit("latest", rv, "")
            else:
                ci = ci_status(sha)
                if ci == "nincs":
                    # a feltöltés utáni pár másodpercben a GitHub még nem hozta létre a próbákat:
                    # próba nélkül nem telepítünk (csak zöld próbák után)
                    self._emit("waiting", rv, "Az új verzió próbái még nem indultak el a GitHubon – "
                                              "később újra megnézem.")
                elif ci == "fut":
                    self._emit("waiting", rv, "Az új verzió próbái még futnak a GitHubon – később újra megnézem.")
                elif ci == "piros":
                    self._emit("blocked", rv, "Az új verzió nem ment át az automatikus próbákon, "
                                              "ezért nem telepítem. A mostani változat marad.")
                elif not install or not is_installed_copy():
                    self._emit("available", rv, "")
                else:
                    data = _signed_release(rv)
                    if not self._begin_swap():
                        return                       # közben letelt a várakozás, a gép már leáll
                    v = _install_from_tarball(data, expected_version=rv)
                    self._emit("installed", v, "")
        except _py_compile.PyCompileError:
            self._emit("error", "", "A letöltött új verzió hibás, ezért nem telepítettem. "
                                    "A mostani változat marad.")
        except _uerr.HTTPError as e:
            msg = ("A GitHub óránkénti lekérdezési korlátja most betelt – később újra megnézem."
                   if e.code in (403, 429) else f"A GitHub hibát adott (HTTP {e.code}).")
            self._emit("error", "", msg)
        except (OSError, ValueError, KeyError, _tarfile.TarError) as e:
            msg = "Nincs internetkapcsolat, vagy a GitHub most nem elérhető." if isinstance(e, OSError) \
                and not isinstance(e, PermissionError) else str(e)
            self._emit("error", "", msg)
        finally:
            self.busy = False


# Amire a Kapocs épül: (csoport, ((név, webcím, mire való), …)). A Névjegyben látszik.
CREDITS = (
    ("A programmal együtt érkezik", (
        ("Lucide", "https://lucide.dev/", "ikonok (ISC licenc)"),
        ("xterm.js", "https://xtermjs.org/", "a beépített terminál (MIT licenc)"),
        ("wireproxy", "https://github.com/windtf/wireproxy", "a VPN-ablak kapcsolata (ISC licenc)"))),
    ("A felület alapja", (
        ("Python", "https://www.python.org/", "a program nyelve"),
        ("Qt", "https://www.qt.io/", "a felület és a beépített böngésző (Qt WebEngine, Chromium)"),
        ("PyQt6", "https://www.riverbankcomputing.com/software/pyqt/", "a Qt Pythonból"),
        ("LayerShellQt", "https://invent.kde.org/plasma/layer-shell-qt", "az asztali mód"))),
    ("Fájlküldés és eszközök", (
        ("Magic Wormhole", "https://magic-wormhole.readthedocs.io/", "fájlküldés és élő beszélgetés neten"),
        ("LocalSend", "https://localsend.org/", "fájlküldés wifin (a protokollja)"),
        ("KDE Connect", "https://kdeconnect.kde.org/", "telefon és tablet"),
        ("scrcpy", "https://github.com/Genymobile/scrcpy", "a telefon képernyője a gépen"),
        ("Tailscale", "https://tailscale.com/", "elérés házon kívülről"),
        ("WireGuard", "https://www.wireguard.com/", "a VPN-ablak protokollja"),
        ("python-qrcode", "https://github.com/lincolnloop/python-qrcode", "QR-kód a párosításhoz"))),
    ("Letöltés, fájlok és videók", (
        ("libtorrent", "https://libtorrent.org/", "torrentek"),
        ("yt-dlp", "https://github.com/yt-dlp/yt-dlp", "YouTube-videók"),
        ("FFmpeg", "https://ffmpeg.org/", "videó és hang"),
        ("ffmpegthumbnailer", "https://github.com/dirkvdb/ffmpegthumbnailer", "videók előnézete"),
        ("rclone", "https://rclone.org/", "FTP, SFTP, NAS és Google Drive"),
        ("7-Zip", "https://www.7-zip.org/", "tömörítés és kibontás"),
        ("OpenSSL", "https://www.openssl.org/", "titkosítás és a frissítések aláírása"))),
    ("A gép kezelése", (
        ("CoolerControl", "https://gitlab.com/coolercontrol/coolercontrol", "hűtés"),
        ("OpenRGB", "https://openrgb.org/", "világítás"),
        ("sched-ext (scx)", "https://github.com/sched-ext/scx", "a Túrbó mód ütemezői"),
        ("pacman-contrib", "https://gitlab.archlinux.org/pacman/pacman-contrib", "frissítések és a csomagok takarítása"),
        ("Restic", "https://restic.net/", "biztonsági mentés"),
        ("Borg", "https://www.borgbackup.org/", "biztonsági mentés"))),
    ("Szolgáltatások", (
        ("Open-Meteo", "https://open-meteo.com/", "időjárás"),
        ("GitHub", "https://github.com/", "a Kapocs frissítései"))),
)


def credits_html() -> str:
    parts = ["<p><b>Felhasznált szoftverek és szolgáltatások</b><br>"
             "Nem mind kell hozzá: ami nincs telepítve, annak csak a saját funkciója hiányzik.</p>"]
    for group, items in CREDITS:
        rows = " · ".join(f"<a href='{url}'>{name}</a> – {what}" for name, url, what in items)
        parts.append(f"<p style='margin-top:6px; margin-bottom:0'><b>{group}:</b> {rows}</p>")
    return "".join(parts)


def about_html() -> str:
    gh = f"https://github.com/{UPDATE_REPO}"
    return (f"<h2 style='margin-bottom:0'>{APP_NAME} {APP_VERSION}</h2>"
            "<p style='margin-top:4px'>Csevegés, fájlküldés és fájlkezelés egy ablakban, CachyOS-re és KDE Plasmára.</p>"
            f"<p><b>Amire szükség van:</b> {APP_PLATFORM} 6, Wayland munkamenettel. "
            "Más Linuxon a működése nem garantált.</p>"
            f"<p><b>Készítette:</b> Pezo<br>"
            f"<b>Forráskód és frissítések:</b> <a href='{gh}'>{gh.replace('https://', '')}</a><br>"
            f"<b>Licenc:</b> MIT – szabadon használható és terjeszthető</p>"
            + credits_html() +
            "<p>Gyorsbillentyűk: F1 névjegy · Ctrl+, beállítások · Alt+Home Kezdőlap · "
            "Ctrl+Shift+K küldés · Ctrl+Shift+F fogadás kóddal · Ctrl+Shift+L fájlküldés wifin · "
            "Ctrl+Q kilépés</p>")


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
