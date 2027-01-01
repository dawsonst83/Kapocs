"""Meghajtók: felismerés (helyi, pendrive, Google Drive), betűk, színek, ikonok."""
from .nyelv import tr
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .messenger import *  # noqa: F401,F403
from .localsend import *  # noqa: F401,F403
from .tavoli import *  # noqa: F401,F403
from .kozeli import *  # noqa: F401,F403
from .halozati import SPACE, network_mounts, parse_mounts, reconnect as reconnect_network, STATUS as NET_STATUS  # noqa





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
    def __init__(self, key, path, label, mounted=True, total=0, free=0, cloud=False, network="", online=True):
        self.key, self.path, self.label, self.mounted = key, path, label, mounted
        self.device, self.external = "", False
        self.total, self.free, self.cloud = total, free, cloud
        self.network, self.online = network, online      # hálózati meghajtó (NAS): a szerver, és elérhető-e

    @property
    def folder(self) -> bool:
        """Csak egy megnyitott mappa vagy a telefon tárhelye (MainWindow.open_folder), nem valódi meghajtó."""
        return self.key.startswith(("mappa:", "kdc:"))

    @property
    def usable(self) -> bool:
        """Csatolva van és elérhető – csak ilyenkor szabad a tartalmát / foglaltságát lekérdezni."""
        return self.mounted and self.online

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
        return tr(self._describe())

    def _describe(self) -> str:
        if self.network and not self.usable:
            why = "nem elérhető" if not self.online else "nincs csatolva"
            return f"{self.label} – {why} ({self.network}) – kattints az újracsatoláshoz"
        if not self.mounted:
            return f"{self.label} – nincs csatolva ({self.path})"
        if self.cloud:
            extra = f"  •  {human_size(self.free)} szabad / {human_size(self.total)}" if self.total else ""
            return f"{self.label}  –  {self.key}{extra}"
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
    """A csatolt, valódi meghajtók (rendszer és külsők); a btrfs-alkötetek egybe számítva.
    A hálózati meghajtókat (NAS) csak akkor kérdezi le, ha a szerverük elérhető – különben „nem
    elérhető” állapotban adja vissza (így egy kikapcsolt NAS nem akasztja meg a Kapocsot); az
    fstab-ban beállított, de épp nem csatolt hálózati meghajtók is benne vannak (mounted=False)."""
    from PyQt6.QtCore import QStorageInfo
    home = os.path.expanduser("~")
    try:
        hs = os.statvfs(home)
        home_total, home_free = hs.f_blocks * hs.f_frsize, hs.f_bavail * hs.f_frsize
    except OSError:
        home_total = home_free = 0
    out = [Drive(HOME_KEY, home, "Saját mappa", True, home_total, home_free)]
    try:
        nets = {n["path"]: n for n in network_mounts()}
    except Exception:
        nets = {}
    seen = {}
    try:
        with open("/proc/mounts", encoding="utf-8", errors="replace") as f:
            mounts = parse_mounts(f.read())
    except OSError:
        mounts = []
    for dev, root, fs, _opts in mounts:
        if fs in _SKIP_FS or fs.startswith("fuse.") and "gvfs" in fs:
            continue
        if root != "/" and root.startswith(_SKIP_PREFIX):
            continue
        prev = seen.get(dev)
        if prev is not None and len(prev.path) <= len(root):
            continue                       # ugyanaz az eszköz rövidebb úton már megvan
        net = nets.get(root)
        base = os.path.basename(root.rstrip("/")) or root
        if net is not None and not net["online"]:
            d = Drive(root, root, base, True, network=net["host"], online=False)
        elif fs == "fuse.rclone":
            total, free, dead = SPACE.read(root)
            if dead:
                continue
            d = Drive(root, root, base, True, total, free)
        elif net is not None:
            total, free, dead = SPACE.read(root)
            d = Drive(root, root, base, net["mounted"], total, free, network=net["host"], online=not dead)
        else:
            st = QStorageInfo(root)
            try:
                if not (st.isValid() and st.isReady()):
                    continue
                name = (st.name() or "").strip()
                total, free = st.bytesTotal(), st.bytesAvailable()
            except Exception:
                continue
            label = "Rendszer" if root == "/" else (base if net else name or base)
            d = Drive(root, root, label, True, total, free, network=net["host"] if net else "")
        if prev is not None:
            out.remove(prev)
        d.device = os.path.realpath(dev) if dev.startswith("/dev/") else ""
        seen[dev] = d
        out.append(d)
    for path, net in nets.items():          # beállított, de most nem csatolt NAS-mappák
        if not net["mounted"] and not any(d.path == path for d in out):
            out.append(Drive(path, path, os.path.basename(path.rstrip("/")) or path, False,
                             network=net["host"], online=net["online"]))
    return out


def usable_drives() -> list:
    """Csak a csatolt és elérhető meghajtók (aminek a foglaltsága / tartalma lekérdezhető)."""
    return [d for d in mounted_drives() if d.usable]


def set_places(dialog, extra=()):
    """A Qt saját fájlválasztójának bal oldali helyei: a gép, a saját mappa, a meghajtók és az extra mappák.
    A Qt elmenti és minden ilyen ablakban megmutatja a listát, ezért mindig teljesen újra kell írni."""
    from PyQt6.QtCore import QUrl
    from PyQt6.QtWidgets import QSplitter
    paths = [os.path.expanduser("~"), *(d.path for d in usable_drives()), *extra]
    paths = dict.fromkeys(os.path.normpath(p) for p in paths if os.path.isdir(p))
    dialog.setSidebarUrls([QUrl("file:"), *map(QUrl.fromLocalFile, paths)])
    dialog.resize(max(dialog.width(), 960), max(dialog.height(), 620))
    for splitter in dialog.findChildren(QSplitter):      # a nevek férjenek ki
        splitter.setSizes([190, 770])


# ---------------------------------------------------------------- Google Drive (KDE)
# A KDE Online fiókokban (kio-gdrive) beállított Google Drive-ot a kio-fuse csatolja helyi
# mappaként (gdrive:/ → /run/user/…/kio-fuse-…/gdrive). Csak akkor, ha a Beállításokban be van
# kapcsolva; a felismerés háttérszálon fut, hogy a hálózat ne akassza meg az ablakot.
KIO_FUSE_SERVICE = ("/usr/share/dbus-1/services/org.kde.KIOFuse.service",
                    "/usr/local/share/dbus-1/services/org.kde.KIOFuse.service")
_GD = {"drives": [], "busy": False, "at": 0.0}
_GD_LOCK = threading.Lock()
_GD_TTL = 120                      # ennyi mp-enként nézi meg újra a fiókokat


def gdrive_enabled() -> bool:
    return QSettings(APP_ID, APP_ID).value("opt/gdrive", False, type=bool)


def kio_fuse_installed() -> bool:
    return any(os.path.exists(f) for f in KIO_FUSE_SERVICE)


def _parse_dbus_path(out: str) -> str:
    """gdbus: "('/run/…/gdrive',)"  –  qdbus: "/run/…/gdrive"."""
    out = (out or "").strip()
    m = re.match(r"^\(\s*'(.*)'\s*,\s*\)$", out, re.S)
    path = m.group(1) if m else (out.splitlines()[0].strip() if out else "")
    return path if path.startswith("/") else ""


def kio_fuse_mount(url: str, timeout: float = 30) -> str:
    """A KIO-címet (pl. gdrive:/) a kio-fuse-szal csatolja; a helyi mappa útja, vagy ''."""
    cmds = [["gdbus", "call", "--session", "--dest", "org.kde.KIOFuse", "--object-path",
             "/org/kde/KIOFuse", "--method", "org.kde.KIOFuse.VFS.mountUrl", url]]
    cmds += [[q, "org.kde.KIOFuse", "/org/kde/KIOFuse", "org.kde.KIOFuse.VFS.mountUrl", url]
             for q in ("qdbus6", "qdbus-qt6", "qdbus")]
    for cmd in cmds:
        if not shutil.which(cmd[0]):
            continue
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0:
            path = _parse_dbus_path(r.stdout)
            if path and os.path.isdir(path):
                return path
    return ""


def gdrive_accounts(root: str) -> list:
    """A gdrive:/ gyökerében a fiókok (e-mail-címek); az „Új fiók” bejegyzés kimarad."""
    try:
        return sorted(n for n in os.listdir(root) if "@" in n)
    except OSError:
        return []


def gdrive_drives_from(root: str) -> list:
    accs = gdrive_accounts(root) if root else []
    out = []
    for a in accs:
        label = "Google Drive" if len(accs) == 1 else f"Google Drive ({a.split('@')[0]})"
        out.append(Drive(f"gdrive:/{a}", os.path.join(root, a), label, True, cloud=True))
    return out


def _gdrive_scan():
    drives = []
    try:
        drives = gdrive_drives_from(kio_fuse_mount("gdrive:/"))
    except Exception:
        drives = []
    finally:
        with _GD_LOCK:
            _GD.update(drives=drives, busy=False, at=time.monotonic())


def gdrive_reset():
    """A Beállítások mentése után: a következő kérésnél újra keres."""
    with _GD_LOCK:
        _GD.update(drives=[] if not gdrive_enabled() else _GD["drives"], at=0.0)


_FUSE_CLOUD = {"fuse.rclone", "fuse.google-drive-ocamlfuse", "fuse.gdfs"}


def fuse_cloud_drives() -> list:
    """Az rclone-nal / google-drive-ocamlfuse-zal csatolt felhő-mappák (pl. ~/GoogleDrive)."""
    out = []
    try:
        with open("/proc/mounts", encoding="utf-8", errors="replace") as f:
            mounts = parse_mounts(f.read())
    except OSError:
        mounts = []
    for _dev, root, fs, _o in mounts:            # (a többi – pl. egy kikapcsolt NAS – nem érdekes itt)
        if fs not in _FUSE_CLOUD:
            continue
        try:                                     # leállt rclone („Transport endpoint is not connected”)
            st = os.statvfs(root)                # (a QStorageInfo háttérszálból is megállítaná az ablakot)
            total, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
        except Exception:                        # noqa: BLE001 – egy hibás csatolás ne vigye el a többit
            continue
        name = os.path.basename(root.rstrip("/")) or root
        google = "google" in name.lower() or "gdrive" in name.lower() or "ocamlfuse" in fs
        label = "Google Drive" if google else name
        out.append(Drive(root, root, label, True, total, free, cloud=True))
    return out


_FUSE = {"drives": [], "busy": False, "at": 0.0, "scan": None, "begun": 0.0}


def _fuse_scan():
    drives = []
    try:
        drives = fuse_cloud_drives()
    except Exception:                            # noqa: BLE001
        pass
    finally:
        with _GD_LOCK:
            _FUSE.update(drives=drives, busy=False, at=time.monotonic())


def _fuse_latest(wait=True) -> list:
    """A legutóbb látott felhő-csatolások; háttérszál frissíti, mert a lekérdezésük a hálózatra várhat."""
    with _GD_LOCK:
        first = not _FUSE["at"]
        if not _FUSE["busy"] and (first or time.monotonic() - _FUSE["at"] > 10):
            th = threading.Thread(target=_fuse_scan, name="kapocs-felho", daemon=True)
            _FUSE.update(busy=True, scan=th, begun=time.monotonic())
            th.start()
        scan, left = _FUSE["scan"], _FUSE["begun"] + 0.3 - time.monotonic()
    if wait and first and left > 0:
        scan.join(left)                          # induláskor rövid ideig megvárja, hogy az ikon azonnal meglegyen
    with _GD_LOCK:
        return list(_FUSE["drives"])


def look_up_clouds():
    """Induláskor, még az ablak előtt: a felhő-csatolások lekérdezése elkezdődik, senki nem vár rá."""
    if gdrive_enabled():
        _fuse_latest(wait=False)


def cloud_drives(wait: float = 0) -> list:
    """A Google Drive (KDE-fiók és rclone-csatolás) – csak ha be van kapcsolva. Nem blokkol."""
    if not gdrive_enabled():
        return []
    fuse = _fuse_latest()
    th = None
    with _GD_LOCK:
        if not _GD["busy"] and (not _GD["at"] or time.monotonic() - _GD["at"] > _GD_TTL):
            _GD["busy"] = True
            th = threading.Thread(target=_gdrive_scan, name="kapocs-gdrive", daemon=True)
            th.start()
    if th is not None and wait > 0:
        th.join(wait)
    with _GD_LOCK:
        return list(_GD["drives"]) + fuse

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


def drive_icon_for(drive: Drive) -> QIcon:
    if drive.key == HOME_KEY:
        return mac_tile_icon("folder", "#E8437F",
                             fallback=lambda: draw_drive_icon("H", drive_color(drive.key), home=True))
    icon = mac_tile_icon(None, drive_color(drive.key), letter=drive.letter)
    if not drive.usable:                                 # nem elérhető NAS: szürke ikon
        icon = QIcon(icon.pixmap(64, 64, QIcon.Mode.Disabled))
    return icon


class ReconnectJob(QObject):
    """Hálózati meghajtó újracsatolása a háttérben (a jelszót a rendszer grafikusan kéri)."""
    done = pyqtSignal(str)                               # hibaszöveg, vagy '' ha sikerült

    def start(self, drive: Drive, wake: bool = False):
        def work():
            err = ""
            if wake:                                     # Wake-on-LAN: előbb felébresztjük a NAS-t
                from .halozati import port_for
                from .ebresztes import wake as wol
                host, port = port_for(drive.path)
                err = wol(host or drive.network, port or 445)
                NET_STATUS.forget(host or drive.network)
            if not err:
                err = reconnect_network(drive.path, drive.mounted)
            try:
                self.done.emit(err)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
