"""Torrent letöltés (libtorrent): magnet linkek és .torrent fájlok a Letöltések között.

A libtorrent választható csomag (Arch: libtorrent-rasterbar, Debian/Ubuntu: python3-libtorrent).
Ha nincs fent, a Kapocs ugyanúgy működik, csak torrentet nem tölt.

Egy torrent állapotai: running (adatok lekérése, ellenőrzés, letöltés), paused, seeding (kész,
feltölt a beállított arányig / ideig), done, error, cancelled. A folytatási adatok (melyik darab van
meg, mennyit töltött fel) a DATA_DIR/torrentek mappába kerülnek, így újraindítás után nem kell
mindent újra ellenőrizni.
"""
from .common import *  # noqa: F401,F403

import shutil as _shutil
from urllib.parse import parse_qs as _parse_qs

try:                                           # választható: nélküle nincs torrent, minden más megy
    import libtorrent as lt
except Exception:                              # noqa: BLE001 – ImportError, vagy rossz bináris
    lt = None

TORRENT_DIR = os.path.join(DATA_DIR, "torrentek")
LISTEN_PORT = 6881
SEED_MODE_KEY = "torrent/seed_mode"            # stop | ratio | always
SEED_RATIO_KEY = "torrent/seed_ratio"          # ennyiszer töltse fel (1,0 = amennyit letöltött; 0: korlátlan)
SEED_MINUTES_KEY = "torrent/seed_minutes"      # de legfeljebb ennyi percig (0: nincs időkorlát)
UP_LIMIT_KEY = "torrent/up_limit_kb"           # feltöltés sebességkorlátja KB/s (0: nincs)
DOWN_LIMIT_KEY = "torrent/down_limit_kb"       # letöltés sebességkorlátja KB/s (0: nincs)
FOLDER_KEY = "torrent/folder"                  # az utoljára választott mappa
PORT_KEY = "torrent/port"                      # a bejövő kapcsolatok portja (alapból 6881)
DHT_KEY = "torrent/dht"                        # partnerkeresés tracker nélkül, a DHT-hálózaton (alapból be)
SEED_DEFAULTS = {"mode": "ratio", "ratio": 1.0, "minutes": 60}
SEED_MODE_TEXT = (("stop", "Letöltés után azonnal leáll"),
                  ("ratio", "Feltölt egy arányig vagy ideig, aztán leáll"),
                  ("always", "Addig tölt fel, amíg a Kapocs fut"))
PRIO_SKIP, PRIO_NORMAL = 0, 4


# ---------------------------------------------------------------- segédek (libtorrent nélkül is)
def torrent_available() -> bool:
    return lt is not None


def torrent_install_hint() -> str:
    if shutil.which("pacman"):
        return "sudo pacman -S libtorrent-rasterbar"
    if shutil.which("apt-get"):
        return "sudo apt install python3-libtorrent"
    if shutil.which("dnf"):
        return "sudo dnf install rb_libtorrent-python3"
    if shutil.which("zypper"):
        return "sudo zypper install python3-libtorrent-rasterbar"
    return "a libtorrent Python-csomagja (python3-libtorrent / libtorrent-rasterbar)"


def is_magnet(text) -> bool:
    t = str(text or "").strip().lower()
    return t.startswith("magnet:?") and ("xt=urn:btih:" in t or "xt=urn:btmh:" in t)


def is_torrent_file(path) -> bool:
    p = str(path or "")
    return p.lower().endswith(".torrent") and os.path.isfile(p)


def magnet_name(uri: str) -> str:
    """A magnet link „dn” (megjelenő név) mezője, ha van."""
    try:
        q = _parse_qs(urlsplit(str(uri).strip()).query)
    except ValueError:
        return ""
    return (q.get("dn") or [""])[0].strip().replace("/", "_").lstrip(".")[:200]


def magnet_hash(uri: str) -> str:
    """A magnet link azonosítója (kisbetűvel), a duplikátumok kiszűréséhez."""
    try:
        q = _parse_qs(urlsplit(str(uri).strip()).query)
    except ValueError:
        return ""
    for xt in q.get("xt") or []:
        xt = xt.strip().lower()
        for pre in ("urn:btih:", "urn:btmh:"):
            if xt.startswith(pre):
                return xt[len(pre):]
    return ""


def port_setting(settings=None) -> int:
    st = settings or QSettings(APP_ID, APP_ID)
    try:
        port = int(st.value(PORT_KEY, LISTEN_PORT))
    except (TypeError, ValueError):
        return LISTEN_PORT
    return port if 0 <= port <= 65535 else LISTEN_PORT


def dht_setting(settings=None) -> bool:
    st = settings or QSettings(APP_ID, APP_ID)
    return str(st.value(DHT_KEY, True)).lower() not in ("false", "0")


def seed_settings(settings=None) -> dict:
    st = settings or QSettings(APP_ID, APP_ID)
    mode = str(st.value(SEED_MODE_KEY, SEED_DEFAULTS["mode"]) or SEED_DEFAULTS["mode"])
    try:
        ratio = float(st.value(SEED_RATIO_KEY, SEED_DEFAULTS["ratio"]))
    except (TypeError, ValueError):
        ratio = SEED_DEFAULTS["ratio"]
    try:
        minutes = int(st.value(SEED_MINUTES_KEY, SEED_DEFAULTS["minutes"]))
    except (TypeError, ValueError):
        minutes = SEED_DEFAULTS["minutes"]
    return dict(mode=mode if mode in ("stop", "ratio", "always") else SEED_DEFAULTS["mode"],
                ratio=0.0 if ratio <= 0 else max(0.1, min(10.0, ratio)), minutes=max(0, min(7 * 24 * 60, minutes)))


def seed_goal_reached(cfg: dict, ratio: float, seeded_secs: float) -> bool:
    """Leállhat-e a feltöltés a beállítás szerint."""
    if cfg["mode"] == "stop":
        return True
    if cfg["mode"] == "always":
        return False
    if cfg["ratio"] > 0 and ratio >= cfg["ratio"]:
        return True
    return cfg["minutes"] > 0 and seeded_secs >= cfg["minutes"] * 60


def seed_left(cfg: dict, ratio: float, seeded_secs: float, total: int, up_rate: float) -> float:
    """Kb. mennyi ideig tölt még fel (mp); -1: nem tudni (pl. „amíg a Kapocs fut”)."""
    if cfg["mode"] != "ratio":
        return -1
    by_time = cfg["minutes"] * 60 - seeded_secs if cfg["minutes"] > 0 else -1
    by_ratio = (cfg["ratio"] - ratio) * total / up_rate if cfg["ratio"] > 0 and up_rate > 0 and total else -1
    cands = [x for x in (by_time, by_ratio) if x >= 0]
    return max(0.0, min(cands)) if cands else -1


def fmt_ratio(r: float) -> str:
    return f"{r:.1f}".replace(".", ",")


# --- libtorrent 2.0 és 2.1 közös nevei. A rendszerek egy része az elavult függvények nélkül fordítja
# a libtorrentet (pl. Arch: nincs torrent_handle.has_metadata), ezért csak ezeken át hívjuk.
def _layout(ti):
    """A torrent fájllistája (2.1: layout(), 2.0: files())."""
    f = getattr(ti, "layout", None)
    return f() if f is not None else ti.files()


def _has_meta(h) -> bool:
    try:
        return bool(h.status().has_metadata)
    except (AttributeError, RuntimeError):
        return h.torrent_file() is not None


def _magnet(h, ti=None) -> str:
    for obj in (ti, h):
        if obj is None:
            continue
        try:
            return lt.make_magnet_uri(obj)
        except (AttributeError, TypeError, RuntimeError):
            continue
    return ""


def tracker_state(trackers) -> tuple:
    """(állapot, a tracker üzenete) a torrent_handle.trackers() listájából.
    ok: legalább egy tracker elfogadta a jelentkezést; wait: még nem válaszolt; error: elutasította vagy nem érhető el;
    "" ha nincs tracker. Egy trackerhez hálózati kártyánként külön jelentkezés tartozik, abból egy is elég."""
    tries = [x for t in trackers or () for e in t.get("endpoints") or [t] for x in e.get("info_hashes") or [e]]
    if not tries:
        return "", ""
    if any(x.get("start_sent") and not x.get("fails") for x in tries):
        return "ok", ""
    bad = [x for x in tries if x.get("fails")]
    if not bad:
        return "wait", ""
    return "error", next((str(x["message"]) for x in bad if x.get("message")), "")


def _is_pad(fs, i) -> bool:
    try:
        return bool(fs.file_flags(i) & lt.file_storage.flag_pad_file)
    except (AttributeError, RuntimeError):
        return False


def files_of(ti) -> list:
    """[(sorszám, útvonal, méret)] egy libtorrent torrent_info-ból. A kitöltő („.pad”) fájlok nélkül:
    a sorszám a torrentben elfoglalt hely, ezért nem mindig folytonos."""
    if ti is None:
        return []
    fs = _layout(ti)
    return [(i, fs.file_path(i), fs.file_size(i)) for i in range(fs.num_files()) if not _is_pad(fs, i)]


def file_count(ti) -> int:
    return _layout(ti).num_files() if ti is not None else 0


def full_priorities(count: int, chosen: dict) -> list:
    """{sorszám: prioritás} → a torrent összes fájljára (a kitöltő fájloké 0)."""
    return [int(chosen.get(i, PRIO_SKIP)) for i in range(count)]


def info_hash_of(obj) -> str:
    """torrent_handle / torrent_info / add_torrent_params → v1 (vagy v2) azonosító hexában."""
    try:
        ih = obj.info_hashes()
    except (AttributeError, RuntimeError):
        try:
            ih = obj.info_hashes
        except AttributeError:
            ih = None
    for part in (getattr(ih, "v1", None), getattr(ih, "v2", None)) if ih is not None else ():
        s = str(part or "")
        if s and s.strip("0"):
            return s.lower()
    try:
        return str(obj.info_hash()).lower()
    except (AttributeError, RuntimeError):
        return ""


# ---------------------------------------------------------------- egy torrent a listán
class TorrentItem(QObject):
    """A letöltéskezelő listájában ugyanúgy viselkedik, mint egy http-letöltés (Download)."""
    changed = pyqtSignal(object)
    kind = "torrent"

    FIELDS = ("id", "kind", "url", "torrent_file", "info_hash", "name", "folder", "total", "done",
              "state", "error", "added", "ended", "source", "note", "priorities", "files_chosen",
              "seeded", "uploaded")

    def __init__(self, mgr, **kw):
        super().__init__(mgr)
        self.mgr = mgr
        self.id = str(kw.get("id") or uuid.uuid4().hex[:12])
        self.url = str(kw.get("url") or "")                    # magnet link (a .torrent-ből is készül)
        self.torrent_file = str(kw.get("torrent_file") or "")  # a .torrent saját másolata
        self.info_hash = str(kw.get("info_hash") or "")
        self.name = str(kw.get("name") or "") or magnet_name(self.url) or "Torrent"
        self.folder = str(kw.get("folder") or save_dir())
        self.total = int(kw.get("total") or 0)
        self.done = int(kw.get("done") or 0)
        self.state = str(kw.get("state") or "running")
        self.error = str(kw.get("error") or "")
        self.added = float(kw.get("added") or time.time())
        self.ended = float(kw.get("ended") or 0)
        self.source = str(kw.get("source") or "")
        self.note = str(kw.get("note") or "")
        self.priorities = [int(p) for p in kw.get("priorities") or []]
        self.files_chosen = bool(kw.get("files_chosen"))
        self.seeded = float(kw.get("seeded") or 0)
        self.uploaded = int(kw.get("uploaded") or 0)
        # a http-letöltés mezői, amelyekre a közös kód hivatkozik
        self.checksum, self.verify, self.reply = "", "", None
        self.referrer, self.ua, self.cookies = "", "", []
        # futás közben
        self.handle = None
        self.speed = self.up_speed = 0.0
        self.seeds = self.peers = 0
        self.swarm_seeds = self.swarm_peers = 0     # a trackertől / DHT-ből ismert összes partner
        self.ratio = 0.0
        self.tracker, self.tracker_text = "", ""    # "" | wait | ok | error, és a tracker üzenete (tracker_state)
        self._tracker_at = self._announced_at = 0.0
        self.phase = ""                # metadata | checking | downloading | seeding
        self.has_meta = bool(self.priorities) or bool(self.torrent_file)
        self.num_files = len(self.priorities)
        self._asked_files = self.files_chosen
        self._last_emit = 0.0

    # --- a Download-dal közös felület
    @property
    def path(self) -> str:
        return os.path.join(self.folder, self.name) if self.name else ""

    @property
    def active(self) -> bool:
        return self.state in ("queued", "running", "waiting")

    @property
    def finished(self) -> bool:
        return self.state in ("done", "error", "cancelled")

    @property
    def complete(self) -> bool:
        """A kért fájlok megvannak (feltöltés közben is)."""
        return self.state in ("seeding", "seed_wait", "done")

    def to_dict(self) -> dict:
        return {f: getattr(self, f) for f in self.FIELDS}

    def eta(self) -> float:
        if self.speed <= 0 or not self.total or self.state != "running":
            return -1
        return max(0.0, (self.total - self.done) / self.speed)

    def _emit(self, force=False):
        now = time.monotonic()
        if force or now - self._last_emit > 0.25:
            self._last_emit = now
            self.changed.emit(self)

    def start(self):
        if self.state == "queued":
            self.mgr.torrents.resume(self)

    def set_checksum(self, text: str) -> bool:
        return False

    # --- kezelés
    def _engine(self, create=False):
        """A munkamenet; libtorrent nélkül None (akkor a torrent csak a listán van, hibával)."""
        if getattr(self.mgr, "_torrents", None) is None and not (create and torrent_available()):
            return None
        return self.mgr.torrents

    def pause(self):
        eng = self._engine()
        if self.state in ("running", "queued") and eng is not None:
            eng.pause(self)
            self.mgr.schedule()

    def resume_(self):
        if self.state not in ("paused", "error"):
            return
        eng = self._engine(create=True)
        if eng is None:
            self.state, self.error = "error", "A torrenthez telepíteni kell: " + torrent_install_hint()
            self._emit(True)
            return
        self.state, self.error = "queued", ""
        self._emit(True)
        self.mgr.schedule()

    def cancel(self):
        """Megszakítás: a félkész fájlok törlődnek (mint a http-letöltés .part fájlja)."""
        eng = self._engine()
        if eng is not None:
            eng.drop(self, delete_files=not self.complete)
        self.state = "cancelled"

    def detach(self):
        """Levétel a listáról: a letöltött fájlok megmaradnak."""
        eng = self._engine()
        if eng is not None:
            eng.drop(self, delete_files=False)

    def stop_seeding(self):
        eng = self._engine()
        if self.state in ("seeding", "seed_wait") and eng is not None:
            eng.finish(self)
            self.mgr.schedule()

    def announce(self) -> bool:
        """Azonnal újra jelentkezik a trackereknél. Percenként legfeljebb egyszer, hogy ne tiltsák le érte."""
        now = time.monotonic()
        if self.handle is None or (self._announced_at and now - self._announced_at < 60):
            return False
        try:
            self.handle.force_reannounce(0, -1, lt.reannounce_flags_t.ignore_min_interval)
        except RuntimeError:
            return False
        self._announced_at, self._tracker_at = now, 0.0
        return True

    def files(self) -> list:
        """[(sorszám, útvonal, méret)] – a metaadat megérkezése után."""
        if self.handle is None:
            return []
        try:
            return files_of(self.handle.torrent_file())
        except RuntimeError:
            return []

    def set_files(self, priorities):
        """priorities: teljes lista, vagy {sorszám: prioritás} (a files() sorszámaival)."""
        if self._engine() is None:
            return
        if isinstance(priorities, dict):
            try:
                priorities = full_priorities(file_count(self.handle.torrent_file()), priorities)
            except (AttributeError, RuntimeError):
                return
        self.mgr.torrents.set_files(self, priorities)


# ---------------------------------------------------------------- a libtorrent munkamenet
class TorrentEngine(QObject):
    """Egy libtorrent munkamenet a Kapocs egészére. Másodpercenként frissíti a torrentek állását."""
    files_needed = pyqtSignal(object)            # magnetnél megjött a fájllista: kérdezzük meg, mi kell

    def __init__(self, mgr, data_dir: str = TORRENT_DIR, port: int = None):
        super().__init__(mgr)
        if lt is None:
            raise RuntimeError("Nincs telepítve a libtorrent.")
        self.mgr = mgr
        self.data_dir = data_dir
        os.makedirs(self.data_dir, exist_ok=True)
        self.port = port_setting() if port is None else port
        cat = lt.alert.category_t
        self.ses = lt.session({
            "listen_interfaces": self._interfaces(),
            "alert_mask": int(cat.error_notification | cat.status_notification | cat.storage_notification),
            "user_agent": f"Kapocs/{APP_VERSION} libtorrent/{lt.__version__}",
            "enable_dht": dht_setting(), "enable_lsd": True, "enable_upnp": True, "enable_natpmp": True,
        })
        self.items = []
        self._last = time.monotonic()
        self._last_resume = time.monotonic()
        self.apply_limits()
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self.poll)

    # --- beállítások
    def _interfaces(self) -> str:
        return f"0.0.0.0:{self.port},[::]:{self.port}"

    def apply_network(self, settings=None):
        """A port és a DHT menet közben is átállítható. Új portnál a trackerek azonnal megkapják az új számot."""
        port = port_setting(settings)
        changed, self.port = port != self.port, port
        new = {"enable_dht": dht_setting(settings)}
        if changed:
            new["listen_interfaces"] = self._interfaces()
        self.ses.apply_settings(new)
        for item in self.items if changed else ():
            if item.handle is not None and item.state in ("running", "seeding"):
                item._announced_at = 0.0
                item.announce()

    def apply_limits(self, settings=None):
        st = settings or QSettings(APP_ID, APP_ID)

        def kb(key):
            try:
                return max(0, int(st.value(key, 0))) * 1024
            except (TypeError, ValueError):
                return 0
        self.ses.apply_settings({"upload_rate_limit": kb(UP_LIMIT_KEY),
                                 "download_rate_limit": kb(DOWN_LIMIT_KEY)})

    # --- fájlok
    def _resume_path(self, item) -> str:
        return os.path.join(self.data_dir, item.id + ".resume")

    def copy_torrent_file(self, item_id: str, src: str) -> str:
        dst = os.path.join(self.data_dir, item_id + ".torrent")
        _shutil.copyfile(src, dst)
        return dst

    def _forget_files(self, item):
        for p in (self._resume_path(item), item.torrent_file):
            if p and os.path.dirname(os.path.abspath(p)) == os.path.abspath(self.data_dir):
                try:
                    os.remove(p)
                except OSError:
                    pass

    def _params(self, item):
        atp = None
        rp = self._resume_path(item)
        if os.path.isfile(rp):
            try:
                with open(rp, "rb") as f:
                    atp = lt.read_resume_data(f.read())
            except (OSError, RuntimeError, ValueError):
                atp = None
        if atp is None and item.torrent_file and os.path.isfile(item.torrent_file):
            atp = lt.add_torrent_params()
            atp.ti = lt.torrent_info(item.torrent_file)
        if atp is None and is_magnet(item.url):
            atp = lt.parse_magnet_uri(item.url)
        if atp is None:
            raise ValueError("A torrent adatai elvesztek – add hozzá újra.")
        atp.save_path = item.folder
        if item.priorities and getattr(atp, "ti", None) is not None:
            atp.file_priorities = item.priorities
        flags = atp.flags & ~lt.torrent_flags.auto_managed        # mi döntjük el, mikor fut
        if item.state in ("paused", "queued", "seed_wait"):
            flags |= lt.torrent_flags.paused
        else:
            flags &= ~lt.torrent_flags.paused
        atp.flags = flags
        return atp

    # --- lista
    def add(self, item):
        """Elindítja (vagy újraindítás után visszaveszi) a torrentet. Hibánál ValueError."""
        try:
            atp = self._params(item)
            h = self.ses.add_torrent(atp)
        except RuntimeError as e:
            raise ValueError(f"A torrentet nem sikerült elindítani: {e}") from e
        item.handle = h
        if item.priorities and h.torrent_file() is not None:
            h.prioritize_files(item.priorities)           # biztosra: a paraméterben nem mindig érvényesül
        item.info_hash = info_hash_of(h) or item.info_hash
        if item not in self.items:
            self.items.append(item)
        item.has_meta = _has_meta(h) or item.has_meta
        self.timer.start()
        return item

    def find(self, info_hash: str):
        ih = (info_hash or "").lower()
        return next((i for i in self.items if ih and i.info_hash and i.info_hash == ih), None)

    def _of(self, handle):
        return next((i for i in self.items if i.handle is not None and i.handle == handle), None)

    def pause(self, item):
        if item.handle is not None:
            item.handle.pause()
            self._save_resume(item)
        item.state = "paused"
        item.speed = item.up_speed = 0.0
        item._emit(True)
        self.mgr.save_soon()

    def resume(self, item):
        item.error = ""
        if item.handle is None or not item.handle.is_valid():
            item.state = "running"
            try:
                self.add(item)
            except ValueError as e:
                item.state, item.error = "error", str(e)
                item._emit(True)
                return
        else:
            item.handle.resume()
            item.state = "running"
        item._emit(True)
        self.mgr.save_soon()

    def set_files(self, item, priorities):
        item.priorities = [int(p) for p in priorities]
        item.files_chosen = item._asked_files = True
        if item.handle is not None:
            item.handle.prioritize_files(item.priorities)
            if item.state == "running":
                item.handle.resume()
        item._emit(True)
        self.mgr.save_soon()

    def finish(self, item):
        """Kész, a feltöltés leáll: kivesszük a munkamenetből, a fájlok maradnak."""
        if item.handle is not None:
            try:
                st = item.handle.status()
                item.uploaded = int(st.all_time_upload)
            except RuntimeError:
                pass
        self._remove_handle(item, delete_files=False)
        self._forget_files(item)
        item.state = "done"
        item.ended = item.ended or time.time()
        item.speed = item.up_speed = 0.0
        item.seeds = item.peers = 0
        item._emit(True)
        self.mgr.save_soon()

    def drop(self, item, delete_files: bool):
        self._remove_handle(item, delete_files)
        self._forget_files(item)
        if item in self.items:
            self.items.remove(item)

    def _remove_handle(self, item, delete_files: bool):
        h, item.handle = item.handle, None
        if h is None:
            return
        try:
            if h.is_valid():
                if delete_files:
                    flag = getattr(getattr(lt, "options_t", None), "delete_files", None)
                    if flag is None:
                        flag = lt.session.delete_files
                    self.ses.remove_torrent(h, flag)
                else:
                    self.ses.remove_torrent(h)
        except RuntimeError:
            pass

    # --- folytatási adatok
    def _save_resume(self, item):
        h = item.handle
        if h is None or not h.is_valid():
            return False
        try:
            if not _has_meta(h) and not is_magnet(item.url):
                return False
            flags = getattr(lt.save_resume_flags_t, "save_info_dict", 0)
            h.save_resume_data(flags)
            return True
        except RuntimeError:
            return False

    def _write_resume(self, alert):
        item = self._of(alert.handle)
        if item is None:
            return
        try:
            data = lt.write_resume_data_buf(alert.params)
            tmp = self._resume_path(item) + ".tmp"
            with open(tmp, "wb") as f:
                f.write(bytes(data))
            os.replace(tmp, self._resume_path(item))
        except (OSError, RuntimeError, TypeError):
            pass

    # --- másodpercenként
    def poll(self):
        now = time.monotonic()
        dt, self._last = now - self._last, now
        for a in self.ses.pop_alerts():
            self._alert(a)
        cfg = seed_settings()
        for item in list(self.items):
            h = item.handle
            if h is None or not h.is_valid():
                continue
            try:
                s = h.status()
            except RuntimeError:
                continue
            previous = item.state
            self._update(item, s)
            if s.errc.value() and item.state != "error":
                item.state, item.error = "error", s.errc.message() or "Torrent hiba"
                h.pause()
            elif item.state == "running" and item.has_meta and not item._asked_files \
                    and item.num_files > 1:
                item._asked_files = True
                h.pause()                                   # amíg a fájlokat ki nem választod
                self.files_needed.emit(item)
            elif item.state == "running" and s.is_finished and item.has_meta:
                self._completed(item, cfg)
            elif item.state == "seeding":
                item.seeded += dt
                if seed_goal_reached(cfg, item.ratio, item.seeded):
                    self.finish(item)
            if previous != item.state:
                self.mgr.schedule()
            item._emit()
        if now - self._last_resume > 60:                      # percenként mentjük a helyzetet
            self._last_resume = now
            for item in self.items:
                if item.handle is not None and item.state in ("running", "seeding"):
                    self._save_resume(item)
        if not any(i.handle is not None for i in self.items):
            self.timer.stop()

    def _update(self, item, s):
        S = lt.torrent_status.states
        if s.state in (S.checking_files, S.checking_resume_data):
            item.phase = "checking"
        elif s.state == S.downloading_metadata:
            item.phase = "metadata"
        elif s.state in (S.finished, S.seeding):
            item.phase = "seeding"
        else:
            item.phase = "downloading"
        if s.has_metadata:
            if not item.has_meta or not item.num_files:
                item.has_meta = True
                item.num_files = len(item.files())
                if item.num_files <= 1:
                    item.files_chosen = item._asked_files = True
            if s.name:
                item.name = s.name
            if not is_magnet(item.url):
                try:
                    ti = item.handle.torrent_file()
                except RuntimeError:
                    ti = None
                item.url = _magnet(item.handle, ti) or item.url
        item.total = int(s.total_wanted)
        item.done = int(s.total_wanted_done)
        item.progress_check = float(s.progress)
        paused = bool(s.flags & lt.torrent_flags.paused)
        item.speed = 0.0 if paused else float(s.download_payload_rate)
        item.up_speed = 0.0 if paused else float(s.upload_payload_rate)
        item.seeds = 0 if paused else max(0, int(s.num_seeds))
        item.peers = 0 if paused else max(0, int(s.num_peers) - item.seeds)
        # num_complete / num_incomplete: -1, amíg a tracker nem válaszolt
        item.swarm_seeds = max(item.seeds, int(s.num_complete), int(s.list_seeds))
        item.swarm_peers = max(item.peers, int(s.num_incomplete), int(s.list_peers) - int(s.list_seeds))
        item.uploaded = max(item.uploaded, int(s.all_time_upload))
        now = time.monotonic()
        if paused or item.handle is None:
            item.tracker, item.tracker_text = "", ""
        elif not item._tracker_at or now - item._tracker_at > 4:
            item._tracker_at = now
            try:
                item.tracker, item.tracker_text = tracker_state(item.handle.trackers())
            except RuntimeError:
                pass
        item.ratio = item.uploaded / item.total if item.total else 0.0

    def _completed(self, item, cfg):
        item.ended = time.time()
        item.speed = 0.0
        self._save_resume(item)
        self.mgr.completed.emit(item)
        if seed_goal_reached(cfg, item.ratio, item.seeded):
            self.finish(item)
        else:
            item.state = "seeding"
            item._emit(True)
            self.mgr.save_soon()

    def _alert(self, a):
        if isinstance(a, lt.save_resume_data_alert):
            self._write_resume(a)
        elif isinstance(a, lt.metadata_received_alert):
            item = self._of(a.handle)
            if item is not None:
                item.has_meta = True
                item.num_files = len(item.files())
                if item.num_files <= 1:
                    item.files_chosen = item._asked_files = True
                self.mgr.save_soon()

    # --- kilépés
    def shutdown(self, timeout: float = 4.0):
        """Kilépéskor elmenti, hol tart minden torrent (a következő indításkor innen folytatja)."""
        self.timer.stop()
        waiting = sum(1 for i in self.items if self._save_resume(i))
        end = time.monotonic() + timeout
        while waiting > 0 and time.monotonic() < end:
            if self.ses.wait_for_alert(200) is None:
                continue
            for a in self.ses.pop_alerts():
                if isinstance(a, lt.save_resume_data_alert):
                    self._write_resume(a)
                    waiting -= 1
                elif isinstance(a, lt.save_resume_data_failed_alert):
                    waiting -= 1
        try:
            self.ses.pause()
        except RuntimeError:
            pass


__all__ = [n for n in list(globals()) if not n.startswith("__")]
