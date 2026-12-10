"""Letöltéskezelő: a Firefox-bővítménytől (vagy kézzel beillesztett linkről) érkező letöltések.

A letöltés egy „.part” fájlba megy; ha megszakad (hálózat, szünet, kilépés), ugyanonnan folytatja
(HTTP Range). A lista a DATA_DIR/letoltesek.json fájlban marad meg, így a félbemaradt letöltések
a Kapocs következő indításakor maguktól folytatódnak.
"""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403

from urllib.parse import unquote as _unquote
from PyQt6.QtNetwork import (QNetworkAccessManager, QNetworkRequest, QNetworkReply,  # noqa: E402
                             QNetworkCookie, QNetworkCookieJar)

DL_STORE = os.path.join(DATA_DIR, "letoltesek.json")
MAX_PARALLEL = 3                       # alapból ennyi letöltés fut egyszerre, a többi sorban áll
PARALLEL_RANGE = (1, 10)               # a Letöltések oldalon ennyi között állítható
PARALLEL_KEY = "downloads/parallel"    # a beállítás kulcsa
SPENT_LINK_HTTP = (403, 404, 410)       # Firefoxból átvett linknél: valószínűleg elhasználódott
RETRY_DELAYS = (5, 15, 30, 60, 120)    # hálózati hiba után ennyi mp múlva próbálja újra
BUSY_DELAYS = (60, 300, 900, 1800, 3600)   # túlterhelt szerver / elfogyott forgalmi keret: ritkábban
TEMPORARY_HTTP = {408, 425, 429, 500, 502, 503, 504, 509, 520, 521, 522, 523, 524}  # átmeneti hibák
BUSY_HTTP = {429, 503, 509}            # ezeknél a szerver kifejezetten azt kéri, hogy várjunk
MAX_RETRY_AFTER = 6 * 3600             # a szerver kérte várakozás felső határa (mp)
KEEP_FINISHED = 60                     # ennyi kész/hibás letöltés marad a listán
NATIVE_HOST = "kapocs"                 # a Firefox natív üzenet-gazda neve
EXTENSION_ID = "kapocs-letolto@pezo"   # a Firefox-bővítmény azonosítója
PKG_DIR = os.path.dirname(os.path.abspath(__file__))
FIREFOX_DIR = os.path.join(PKG_DIR, "firefox")

STATE_TEXT = {"queued": "Sorban áll…", "running": "Letöltés…", "paused": "Szüneteltetve",
              "waiting": "Újrapróbálás…", "done": "Kész", "error": "Hiba", "cancelled": "Megszakítva"}


# ---------------------------------------------------------------- fájlnevek
def safe_name(name: str) -> str:
    """Csak fájlnév (mappa nélkül), vezérlőkarakterek és tiltott jelek nélkül."""
    name = os.path.basename(str(name or "").replace("\\", "/"))
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip().strip(".").strip()
    return name[:200]


def filename_from_disposition(cd: str) -> str:
    """Content-Disposition: filename*=UTF-8''… (előnyben) vagy filename="…"."""
    cd = cd or ""
    m = re.search(r"filename\*\s*=\s*([\w-]*)'[^']*'([^;]+)", cd, re.I)
    if m:
        try:
            return safe_name(_unquote(m.group(2).strip().strip('"'), encoding=m.group(1) or "utf-8",
                                      errors="replace"))
        except LookupError:
            pass
    m = re.search(r'filename\s*=\s*"([^"]*)"', cd, re.I) or re.search(r"filename\s*=\s*([^;]+)", cd, re.I)
    return safe_name(m.group(1).strip()) if m else ""


def name_from_url(url: str) -> str:
    try:
        return safe_name(_unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]))
    except ValueError:
        return ""


# (a /run/media – a KDE ide csatolja a pendrive-okat – és a /mnt, /media megengedett)
_SYSTEM_DIRS = ("/bin", "/boot", "/dev", "/efi", "/etc", "/lib", "/lib32", "/lib64", "/opt", "/proc",
                "/root", "/run/user", "/run/systemd", "/sbin", "/srv", "/sys", "/usr", "/var")


def safe_download_folder(folder: str) -> str:
    """A kért letöltési mappa, ha biztonságos; különben '' (ilyenkor a mentési mappa lesz).
    Tilos: nem létező vagy relatív út, rejtett mappa (pl. ~/.config/autostart – ott egy fájl
    bejelentkezéskor lefuthatna), és a rendszermappák. A szimbolikus linkeket feloldja."""
    folder = str(folder or "").strip()
    if not folder or not os.path.isabs(folder):
        return ""
    real = os.path.realpath(folder)
    if not os.path.isdir(real):
        return ""
    if any(part.startswith(".") for part in real.split(os.sep) if part):
        return ""
    if real == "/" or any(real == d or real.startswith(d + os.sep) for d in _SYSTEM_DIRS):
        return ""
    if not os.access(real, os.W_OK):
        return ""
    return real


def valid_url(url) -> bool:
    try:
        u = urlsplit(str(url or "").strip())
    except ValueError:
        return False
    return u.scheme in ("http", "https") and bool(u.netloc)


# ---------------------------------------------------------------- ellenőrzőösszeg
HASH_BY_LEN = {32: "md5", 40: "sha1", 64: "sha256", 96: "sha384", 128: "sha512"}


def parse_checksum(text: str):
    """A weboldalról bemásolt ellenőrzőösszeg: „abc…”, „sha256:abc…” vagy „abc…  fájl.iso”.
    Visszaad: 'sha256:abc…' (kisbetűvel), vagy '' ha nincs benne értelmes érték."""
    for tok in re.findall(r"[0-9a-fA-F]{32,128}", str(text or "")):
        algo = HASH_BY_LEN.get(len(tok))
        if algo:
            return f"{algo}:{tok.lower()}"
    return ""


def file_hash(path: str, algo: str, chunk: int = 4 * 1024 * 1024) -> str:
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def parse_total(status: int, content_length, content_range: str, offset: int) -> int:
    """A teljes fájlméret: Content-Range „…/össz”, különben a hossz (+ a már meglévő rész)."""
    m = re.search(r"/(\d+)\s*$", content_range or "")
    if m:
        return int(m.group(1))
    if content_length:
        return int(content_length) + (offset if status == 206 else 0)
    return 0


# ---------------------------------------------------------------- egy letöltés
class Download(QObject):
    changed = pyqtSignal(object)

    FIELDS = ("id", "url", "name", "folder", "path", "total", "done", "state", "error", "referrer",
              "ua", "cookies", "added", "ended", "source", "note", "checksum", "verify")

    def __init__(self, mgr, **kw):
        super().__init__(mgr)
        self.mgr = mgr
        self.id = str(kw.get("id") or uuid.uuid4().hex[:12])
        self.url = str(kw.get("url") or "")
        self.name = safe_name(kw.get("name") or "")
        self.folder = safe_download_folder(kw.get("folder")) or save_dir()   # a mentett listára is
        self.path = str(kw.get("path") or "")
        self.total = int(kw.get("total") or 0)
        self.done = int(kw.get("done") or 0)
        self.state = str(kw.get("state") or "queued")
        self.error = str(kw.get("error") or "")
        self.referrer = str(kw.get("referrer") or "")
        self.ua = str(kw.get("ua") or "")
        self.cookies = list(kw.get("cookies") or [])
        self.added = float(kw.get("added") or time.time())
        self.ended = float(kw.get("ended") or 0)
        self.source = str(kw.get("source") or "")
        self.note = str(kw.get("note") or "")
        self.checksum = parse_checksum(kw.get("checksum") or "")
        self.verify = str(kw.get("verify") or "")       # "" | running | ok | bad | error
        if self.verify == "running":
            self.verify = ""
        self.reply = None
        self.fh = None
        self.resume = False
        self.retries = 0
        self.speed = 0.0
        self._samples = deque(maxlen=24)
        self._last_emit = 0.0
        self._retry_timer = QTimer(self, singleShot=True)
        self._retry_timer.timeout.connect(self._retry_now)

    # --- állapot
    @property
    def part(self) -> str:
        return self.path + ".part" if self.path else ""

    @property
    def active(self) -> bool:
        return self.state in ("queued", "running", "waiting")

    @property
    def finished(self) -> bool:
        return self.state in ("done", "error", "cancelled")

    def to_dict(self) -> dict:
        d = {f: getattr(self, f) for f in self.FIELDS}
        if self.state == "done":
            d["cookies"] = []                 # kész letöltésnél már nem kell
        if self.state == "running":
            d["state"] = "queued"             # újraindításkor folytatja
        return d

    def eta(self) -> float:
        if self.speed <= 0 or not self.total:
            return -1
        return max(0.0, (self.total - self.done) / self.speed)

    def _emit(self, force=False):
        now = time.monotonic()
        if force or now - self._last_emit > 0.25:
            self._last_emit = now
            self.changed.emit(self)

    # --- indítás / folytatás
    def start(self):
        if self.reply is not None:
            return
        self._retry_timer.stop()
        req = QNetworkRequest(QUrl(self.url))
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        req.setRawHeader(b"Accept-Encoding", b"identity")      # tömörítés nélkül: a méret és a folytatás stimmel
        if self.ua:
            req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, self.ua)
        if self.referrer and valid_url(self.referrer):
            req.setRawHeader(b"Referer", self.referrer.encode("utf-8", "ignore"))
        self.mgr.add_cookies(self.cookies)
        offset = 0
        if self.part and os.path.isfile(self.part):
            offset = os.path.getsize(self.part)
        self.resume = offset > 0
        if self.resume:
            req.setRawHeader(b"Range", f"bytes={offset}-".encode())
        self.done = offset
        self.state, self.error = "running", ""
        self.speed = 0.0
        self._samples.clear()
        self._samples.append((time.monotonic(), self.done))
        self._head = False
        self.reply = self.mgr.nam.get(req)
        self.reply.metaDataChanged.connect(self._meta)
        self.reply.readyRead.connect(self._read)
        self.reply.finished.connect(self._finished)
        self._emit(True)

    def _status(self):
        v = self.reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) if self.reply else None
        return int(v) if v is not None else 0

    def _meta(self):
        r = self.reply
        if r is None or self._head:
            return
        status = self._status()
        if not status or 300 <= status < 400 or status >= 400:
            return                                    # átirányítás, vagy hiba: a végén kezeljük
        self._head = True
        if self.resume and status != 206:
            self.resume = False                       # a szerver nem tud folytatni: elölről
            self.note = "A szerver nem engedte a folytatást, ezért elölről kezdte."
        length = r.header(QNetworkRequest.KnownHeaders.ContentLengthHeader)
        crange = bytes(r.rawHeader(b"Content-Range")).decode("latin-1", "ignore")
        self.total = parse_total(status, length, crange, self.done if self.resume else 0)
        if not self.path:
            cd = bytes(r.rawHeader(b"Content-Disposition")).decode("utf-8", "replace")
            name = (self.name or filename_from_disposition(cd) or name_from_url(r.url().toString())
                    or name_from_url(self.url) or "letoltes")
            try:
                os.makedirs(self.folder, exist_ok=True)
            except OSError as e:
                self._fail(f"Nem sikerült a mappát létrehozni: {e}")
                return
            self.path = self.mgr.reserve_path(self.folder, name)
            self.name = os.path.basename(self.path)
        try:
            self.fh = open(self.part, "ab" if self.resume else "wb")
        except OSError as e:
            self._fail(f"Nem írható: {short_path(self.part)} ({e.strerror or e})")
            return
        if not self.resume:
            self.done = 0
        self.mgr.save_soon()
        self._emit(True)

    def _read(self):
        r = self.reply
        if r is None:
            return
        data = bytes(r.readAll())
        if self.fh is None or not data:
            return
        try:
            self.fh.write(data)
        except OSError as e:
            self._fail(f"Írási hiba (megtelt a lemez?): {e.strerror or e}")
            return
        self.done += len(data)
        now = time.monotonic()
        self._samples.append((now, self.done))
        t0, d0 = self._samples[0]
        if now - t0 > 0.5:
            self.speed = (self.done - d0) / (now - t0)
        self._emit()

    def _close_file(self):
        if self.fh is not None:
            try:
                self.fh.close()
            except OSError:
                pass
            self.fh = None

    def _fail(self, msg):
        self.state, self.error = "error", msg
        if self.reply is not None:
            r, self.reply = self.reply, None
            r.abort()
            r.deleteLater()
        self._close_file()
        self.ended = time.time()
        self.mgr.item_done(self)

    def _finished(self):
        r = self.reply
        if r is None:
            return
        self.reply = None
        if r.bytesAvailable():
            self.reply = r
            self._read()
            self.reply = None
        self._close_file()
        status = self._status_of(r)
        err = r.error()
        err_text = r.errorString()
        retry_after = parse_retry_after(bytes(r.rawHeader(b"Retry-After")).decode("latin-1", "ignore"))
        r.deleteLater()
        self.speed = 0.0
        if self.state == "paused":
            self.mgr.save_soon()
            self._emit(True)
            return
        if self.state == "cancelled":
            self._remove_part()
            return
        if self.state == "error":
            return
        if status >= 400:
            if status == 416 and self.total and self.done >= self.total:
                return self._complete()
            if status in TEMPORARY_HTTP:
                delays = BUSY_DELAYS if status in BUSY_HTTP else RETRY_DELAYS
                if self.retries < len(delays):
                    delay = retry_after if retry_after is not None else delays[self.retries]
                    self.retries += 1
                    self._wait_retry(f"{http_error_text(status)} – újrapróbálja {delay_text(delay)} múlva.", delay)
                    return
                self.error = f"{http_error_text(status)}. A Folytatás gombbal később újrapróbálhatod."
            else:
                self.error = http_error_text(status)
                if self.source == "firefox" and self.done == 0 and status in SPENT_LINK_HTTP:
                    self.error += (". Ha a link egyszer használatos volt, a Firefox már felhasználta: "
                                   "kapcsold ki a Kapocs letöltőt a Firefoxban, és töltsd le újra")
            self.state = "error"
            self.ended = time.time()
            self.mgr.item_done(self)
            return
        if err != QNetworkReply.NetworkError.NoError or (self.total and self.done < self.total):
            if self.retries < len(RETRY_DELAYS):
                delay = RETRY_DELAYS[self.retries]
                self.retries += 1
                self._wait_retry(f"Megszakadt ({network_error_text(err, err_text)}) – "
                                 f"újrapróbálja {delay_text(delay)} múlva.", delay)
                return
            self.state = "error"
            self.error = (f"Megszakadt: {network_error_text(err, err_text)}. "
                          "A Folytatás gombbal ott folytatja, ahol abbahagyta.")
            self.ended = time.time()
            self.mgr.item_done(self)
            return
        self._complete()

    def _wait_retry(self, msg, delay):
        self.state, self.error = "waiting", msg
        self._retry_timer.start(max(1, int(delay * 1000)))
        self.mgr.save_soon()
        self._emit(True)

    @staticmethod
    def _status_of(r):
        v = r.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        return int(v) if v is not None else 0

    def _complete(self):
        if not self.path:
            self.state, self.error = "error", "A szerver nem küldött adatot."
            self.mgr.item_done(self)
            return
        final = self.path
        if os.path.lexists(final):
            final = unique_path(os.path.dirname(final), os.path.basename(final))
        try:
            if not os.path.exists(self.part):
                open(self.part, "wb").close()          # üres fájl
            os.replace(self.part, final)
        except OSError as e:
            self.state, self.error = "error", f"Nem sikerült a helyére tenni: {e.strerror or e}"
            self.mgr.item_done(self)
            return
        self.path, self.name = final, os.path.basename(final)
        if not self.total:
            self.total = self.done
        self.state, self.error, self.ended = "done", "", time.time()
        self.cookies = []
        self.mgr.item_done(self)

    def _retry_now(self):
        if self.state == "waiting":
            self.state = "queued"
            self.mgr.schedule()

    def set_checksum(self, text: str) -> bool:
        cs = parse_checksum(text)
        if not cs:
            return False
        self.checksum, self.verify = cs, ""
        if self.state == "done":
            self.mgr.verify(self)
        else:
            self.mgr.save_soon()
            self._emit(True)
        return True

    # --- kezelés
    def pause(self):
        if self.state in ("queued", "waiting"):
            self._retry_timer.stop()
            self.state = "paused"
            self.mgr.save_soon()
            self._emit(True)
        elif self.state == "running" and self.reply is not None:
            self.state = "paused"
            self.reply.abort()                          # a _finished menti a helyzetet

    def resume_(self):
        if self.state in ("paused", "error", "waiting"):
            self._retry_timer.stop()
            self.retries = 0
            self.state, self.error = "queued", ""
            self.mgr.schedule()
            self._emit(True)

    def cancel(self):
        self._retry_timer.stop()
        if self.reply is not None:
            self.state = "cancelled"
            self.reply.abort()
        else:
            self.state = "cancelled"
            self._remove_part()

    def _remove_part(self):
        if self.part:
            try:
                os.remove(self.part)
            except OSError:
                pass
        self.mgr.release_path(self.path)


def http_error_text(status: int) -> str:
    known = {401: "be kell jelentkezni", 403: "a szerver megtagadta (lejárt link?)",
             404: "a fájl nem található", 408: "a szerver nem várt tovább", 410: "a fájl már nem elérhető",
             429: "túl sok kérés", 500: "szerverhiba", 502: "szerverhiba", 503: "a szerver nem elérhető",
             504: "a szerver nem válaszolt időben",
             509: "a szerver forgalmi kerete elfogyott (ez nem a te hibád, később újra megy)",
             520: "szerverhiba", 521: "a szerver nem elérhető", 522: "a szerver nem válaszolt időben",
             523: "a szerver nem elérhető", 524: "a szerver nem válaszolt időben"}
    return f"HTTP {status}: {known.get(status, 'hiba')}"


def parse_retry_after(value, now=None):
    """A Retry-After fejléc (másodperc vagy HTTP-dátum) → várakozás mp-ben, vagy None."""
    value = (value or "").strip()
    if not value:
        return None
    if value.isdigit():
        secs = float(value)
    else:
        try:
            from email.utils import parsedate_to_datetime
            secs = parsedate_to_datetime(value).timestamp() - (time.time() if now is None else now)
        except (TypeError, ValueError, IndexError, OverflowError):
            return None
    return float(min(max(secs, 1), MAX_RETRY_AFTER))


def delay_text(secs) -> str:
    secs = int(round(secs))
    if secs < 90:
        return f"{secs} mp"
    if secs < 3600:
        return f"{round(secs / 60)} perc"
    h = secs / 3600
    return f"{h:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " óra"


def network_error_text(err, text: str) -> str:
    E = QNetworkReply.NetworkError
    known = {E.HostNotFoundError: "a szerver nem található", E.TimeoutError: "időtúllépés",
             E.RemoteHostClosedError: "a szerver bontotta a kapcsolatot",
             E.ConnectionRefusedError: "a kapcsolatot elutasították",
             E.TemporaryNetworkFailureError: "nincs hálózat", E.NetworkSessionFailedError: "nincs hálózat",
             E.NoError: "a kapcsolat idő előtt véget ért"}
    return known.get(err, text or "hálózati hiba")


# ---------------------------------------------------------------- kezelő
class DownloadManager(QObject):
    verified = pyqtSignal(object)                 # ellenőrzés vége (item.verify: ok / bad / error)
    _hash_done = pyqtSignal(str, str)             # háttérszálból: (azonosító, eredmény)
    added = pyqtSignal(object)
    removed = pyqtSignal(object)
    item_changed = pyqtSignal(object)
    completed = pyqtSignal(object)

    def __init__(self, parent=None, store: str = DL_STORE, autostart: bool = True):
        super().__init__(parent)
        self.store = store
        self.nam = QNetworkAccessManager(self)
        self.nam.setCookieJar(QNetworkCookieJar(self.nam))
        self.items = []                  # a legújabb elöl
        self.reserved = set()
        self.closing = False
        self.max_parallel = self._clamp_parallel(QSettings(APP_ID, APP_ID).value(PARALLEL_KEY, MAX_PARALLEL))
        self._save_timer = QTimer(self, singleShot=True, interval=1500)
        self._save_timer.timeout.connect(self.save)
        self._tick = QTimer(self, interval=5000)        # futás közben 5 mp-enként menti a helyzetet
        self._tick.timeout.connect(self._autosave)
        self._tick.start()
        self._hash_done.connect(self._on_hash_done)
        self.load()
        if autostart:
            QTimer.singleShot(0, self.schedule)

    # --- tárolás
    def load(self):
        try:
            with open(self.store, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = []
        for d in data if isinstance(data, list) else []:
            if not isinstance(d, dict) or not valid_url(d.get("url")):
                continue
            item = self._wrap(Download(self, **d))
            if item.state == "waiting":
                item.state = "queued"
            if item.path and not item.finished:
                self.reserved.add(item.path)
            self.items.append(item)

    def save(self):
        self._save_timer.stop()
        data = [d.to_dict() for d in self.items if d.state != "cancelled"]
        try:
            os.makedirs(os.path.dirname(self.store), exist_ok=True)
            tmp = self.store + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # sütik is lehetnek benne
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, self.store)
        except OSError:
            pass

    def save_soon(self):
        self._save_timer.start()

    def _autosave(self):
        if self.running():
            self.save()

    # --- nevek
    def reserve_path(self, folder: str, name: str) -> str:
        """Szabad név a mappában: se kész fájl, se másik (folyamatban lévő) letöltés ne ütközzön."""
        base, ext = os.path.splitext(name)
        if base == "":
            base, ext = name, ""
        i = 0
        while True:
            cand = os.path.join(folder, name if i == 0 else f"{base} ({i}){ext}")
            if not (os.path.lexists(cand) or os.path.lexists(cand + ".part") or cand in self.reserved):
                self.reserved.add(cand)
                return cand
            i += 1

    def release_path(self, path: str):
        self.reserved.discard(path)

    # --- sütik (a Firefoxból: csak az adott letöltéshez, a lemezre a Kapocs nem írja ki külön)
    def add_cookies(self, cookies):
        jar = self.nam.cookieJar()
        for c in cookies or []:
            try:
                name, value = str(c.get("name", "")), str(c.get("value", ""))
                domain = str(c.get("domain", "")).strip()
                if not name or not domain:
                    continue
                if not c.get("hostOnly") and not domain.startswith("."):
                    domain = "." + domain
                ck = QNetworkCookie(name.encode("utf-8"), value.encode("utf-8"))
                ck.setDomain(domain)
                ck.setPath(str(c.get("path") or "/"))
                ck.setSecure(bool(c.get("secure")))
                jar.insertCookie(ck)
            except (AttributeError, TypeError):
                continue

    # --- lista
    def _wrap(self, item):
        item.changed.connect(self.item_changed)
        return item

    def add(self, url, name="", folder="", referrer="", ua="", cookies=None, source="") -> "Download":
        url = str(url or "").strip()
        if not valid_url(url):
            raise ValueError("Csak http:// vagy https:// link tölthető le.")
        folder = safe_download_folder(folder)
        item = self._wrap(Download(self, url=url, name=name, folder=folder or save_dir(),
                                   referrer=referrer, ua=ua, cookies=cookies or [], source=source))
        self.items.insert(0, item)
        self.added.emit(item)
        self.schedule()
        self.save_soon()
        return item

    def running(self) -> list:
        return [d for d in self.items if d.state == "running"]

    def active(self) -> list:
        return [d for d in self.items if d.active]

    @staticmethod
    def _clamp_parallel(value) -> int:
        try:
            n = int(value)
        except (TypeError, ValueError):
            n = MAX_PARALLEL
        return max(PARALLEL_RANGE[0], min(PARALLEL_RANGE[1], n))

    def set_max_parallel(self, value):
        """Egyszerre futó letöltések száma. Növelésnél azonnal indulnak a sorban állók; csökkentésnél
        a már futók befejeződnek, csak újak nem indulnak, amíg a szám a korlát fölött van."""
        self.max_parallel = self._clamp_parallel(value)
        QSettings(APP_ID, APP_ID).setValue(PARALLEL_KEY, self.max_parallel)
        self.schedule()

    def schedule(self):
        if self.closing:
            return
        free = self.max_parallel - len(self.running())
        for d in reversed(self.items):                 # a legrégebbi sorban álló indul előbb
            if free <= 0:
                break
            if d.state == "queued":
                d.start()
                free -= 1
        self.save_soon()

    def item_done(self, item):
        if item.state == "done":
            self.release_path(item.path)
            self.completed.emit(item)
            if item.checksum:
                self.verify(item)
        item.changed.emit(item)
        self._trim()
        self.schedule()
        self.save()

    # --- ellenőrzőösszeg (háttérszálon: egy nagy ISO is pár másodperc)
    def verify(self, item):
        if not item.checksum or item.state != "done" or item.verify == "running":
            return
        algo, want = item.checksum.split(":", 1)
        path, iid = item.path, item.id
        item.verify = "running"
        item.changed.emit(item)

        def work():
            try:
                res = "ok" if secrets.compare_digest(file_hash(path, algo), want) else "bad"
            except (OSError, ValueError):
                res = "error"
            try:
                self._hash_done.emit(iid, res)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _on_hash_done(self, iid, res):
        item = next((d for d in self.items if d.id == iid), None)
        if item is None:
            return
        item.verify = res
        item.changed.emit(item)
        self.verified.emit(item)
        self.save_soon()

    def _trim(self):
        fin = [d for d in self.items if d.finished]
        for d in fin[KEEP_FINISHED:]:
            self.remove(d)

    def remove(self, item):
        if item.active or item.state == "paused":
            item.cancel()
        if item in self.items:
            self.items.remove(item)
            self.removed.emit(item)
            item.deleteLater()
        self.save_soon()

    def clear_finished(self):
        for d in [d for d in self.items if d.state in ("done", "cancelled")]:
            self.remove(d)

    def shutdown(self):
        """Kilépéskor: a futók megállnak, de a következő indításkor folytatódnak."""
        self.closing = True
        for d in self.items:
            if d.reply is not None:
                d.state = "paused"
                d.reply.abort()
                d.state = "queued"
        self.save()


# ---------------------------------------------------------------- Firefox natív üzenet-gazda
def host_manifest_dirs() -> list:
    home = os.path.expanduser("~")
    dirs = [os.path.join(home, ".mozilla", "native-messaging-hosts")]
    for extra in (".librewolf", ".waterfox", ".floorp"):
        if os.path.isdir(os.path.join(home, extra)):
            dirs.append(os.path.join(home, extra, "native-messaging-hosts"))
    return dirs


def _write_if_changed(path: str, text: str, mode: int):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                if (os.stat(path).st_mode & 0o777) != mode:
                    os.chmod(path, mode)
                return
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def install_firefox_host(data_dir: str = DATA_DIR, dirs=None) -> str:
    """Bejegyzi a Firefoxnak a Kapocs natív gazdáját (a bővítmény ezen át ad át letöltést).
    Minden induláskor lefut; csak akkor ír, ha valami változott. Visszaad: a hibaüzenet vagy ''."""
    script = os.path.join(data_dir, "kapocs-firefox-host")
    host_py = os.path.join(PKG_DIR, "firefox_host.py")
    py = sys.executable or "/usr/bin/python3"
    wrapper = ("#!/bin/sh\n# A Kapocs Firefox-gazdája – a Kapocs írja, minden induláskor.\n"
               f"exec {shlex_quote(py)} {shlex_quote(host_py)} \"$@\"\n")
    manifest = json.dumps({
        "name": NATIVE_HOST,
        "description": "Kapocs letöltéskezelő",
        "path": script,
        "type": "stdio",
        "allowed_extensions": [EXTENSION_ID],
    }, ensure_ascii=False, indent=2) + "\n"
    try:
        _write_if_changed(script, wrapper, 0o755)
        for d in (dirs if dirs is not None else host_manifest_dirs()):
            _write_if_changed(os.path.join(d, NATIVE_HOST + ".json"), manifest, 0o644)
    except OSError as e:
        return f"A Firefox-kapcsolat nem állítható be: {e}"
    return ""


def shlex_quote(s: str) -> str:
    import shlex
    return shlex.quote(s)


def signed_extension() -> str:
    """Az aláírt bővítmény (.xpi) útja a kapocs/firefox mappában, ha van."""
    try:
        xpis = [os.path.join(FIREFOX_DIR, n) for n in os.listdir(FIREFOX_DIR) if n.endswith(".xpi")]
    except OSError:
        return ""
    return max(xpis, key=os.path.getmtime) if xpis else ""


def parse_download_command(data: bytes):
    """A futó Kapocsnak küldött {"cmd": "download", "dl": {...}} üzenet, vagy None."""
    try:
        obj = json.loads(bytes(data).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not (isinstance(obj, dict) and obj.get("cmd") == "download" and isinstance(obj.get("dl"), dict)):
        return None
    dl = obj["dl"]
    if not valid_url(dl.get("url")):
        return None
    cookies = dl.get("cookies") if isinstance(dl.get("cookies"), list) else []
    return dict(url=str(dl["url"]), name=safe_name(dl.get("filename") or ""),
                folder=str(dl.get("folder") or ""), referrer=str(dl.get("referrer") or ""),
                ua=str(dl.get("ua") or "")[:400],
                cookies=[c for c in cookies[:300] if isinstance(c, dict)],
                source=str(dl.get("source") or "firefox")[:20])


# ---------------------------------------------------------------- felület
class DownloadCard(QFrame):
    def __init__(self, page, item: Download):
        super().__init__()
        card_frame(self)
        self.page, self.item = page, item
        lay = QVBoxLayout(self)
        lay.setSpacing(6)
        head = QHBoxLayout()
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        f = self.title.font()
        f.setBold(True)
        self.title.setFont(f)
        self.title.setMinimumWidth(80)
        head.addWidget(self.title, 1)
        self.pause_btn = QPushButton()
        self.pause_btn.clicked.connect(self._toggle)
        self.open_btn = QPushButton("Megnyitás")
        self.open_btn.clicked.connect(self._open)
        self.folder_btn = QPushButton("Mappa")
        self.folder_btn.clicked.connect(self._folder)
        self.more_btn = QPushButton("⋯")
        self.more_btn.setFixedWidth(36)
        self.more_btn.clicked.connect(self._menu)
        self.close_btn = QPushButton("Mégse")
        self.close_btn.clicked.connect(self._close)
        for b in (self.pause_btn, self.open_btn, self.folder_btn, self.more_btn, self.close_btn):
            head.addWidget(b)
        lay.addLayout(head)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        lay.addWidget(self.bar)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.detail)
        self.check = QLabel()
        self.check.setWordWrap(True)
        self.check.hide()
        lay.addWidget(self.check)
        self.refresh()

    def refresh(self):
        d = self.item
        self.title.setText(d.name or name_from_url(d.url) or d.url)
        self.title.setToolTip(d.url)
        if d.total:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(1000 * min(d.done, d.total) / d.total))
        elif d.state == "running":
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(1000 if d.state == "done" else 0)
        self.bar.setVisible(d.state != "done")
        size = human_size(d.done) + (f" / {human_size(d.total)}" if d.total else "")
        parts = []
        if d.state == "running":
            parts.append(size)
            if d.speed > 0:
                parts.append(f"{human_size(d.speed)}/s")
            eta = d.eta()
            if eta >= 0:
                parts.append(f"még {human_time(eta)}")
        elif d.state == "done":
            parts.append(human_size(d.total or d.done))
            parts.append(short_path(os.path.dirname(d.path)))
            if d.ended:
                parts.append(datetime.fromtimestamp(d.ended).strftime("%m.%d. %H:%M"))
        elif d.state in ("paused", "queued"):
            parts.append(STATE_TEXT[d.state])
            if d.done:
                parts.append(size)
        elif d.state in ("waiting", "error"):
            parts.append(d.error or STATE_TEXT[d.state])
            if d.done:
                parts.append(size)
        if d.note and d.state != "done":
            parts.append(d.note)
        self.detail.setText("  ·  ".join(p for p in parts if p))
        self.detail.setStyleSheet("color: #dc2626;" if d.state == "error"
                                  else "color: palette(placeholder-text);")
        self.pause_btn.setVisible(d.state in ("running", "queued", "waiting", "paused", "error"))
        self.pause_btn.setText("Szünet" if d.active else ("Újra" if d.state == "error" and not d.done
                                                          else "Folytatás"))
        done = d.state == "done"
        self.open_btn.setVisible(done)
        self.folder_btn.setVisible(done)
        self.more_btn.setVisible(d.state != "cancelled")
        self._refresh_check()
        self.close_btn.setText("✕" if d.finished else "Mégse")
        self.close_btn.setToolTip("Levétel a listáról (a fájl megmarad)" if d.finished
                                  else "A letöltés megszakítása")

    def _refresh_check(self):
        d = self.item
        if not d.checksum:
            self.check.hide()
            return
        algo = d.checksum.split(":", 1)[0].upper()
        text, color = {
            "ok": (f"✓ {algo} egyezik – a fájl hibátlan és eredeti", "#1E8449"),
            "bad": (f"✖ {algo} NEM egyezik – a fájl sérült, vagy nem az, amit a weboldal ígér. "
                    "Ne futtasd/telepítsd!", "#DC2626"),
            "error": (f"{algo}: a fájl nem olvasható, nem sikerült ellenőrizni", "#D97706"),
            "running": (f"{algo} ellenőrzése…", ""),
        }.get(d.verify, (f"{algo} ellenőrzés a letöltés végén", ""))
        self.check.setText(text)
        self.check.setStyleSheet(f"color: {color};" if color else "color: palette(placeholder-text);")
        self.check.setToolTip(d.checksum.split(":", 1)[1])
        self.check.show()

    def _ask_checksum(self):
        clip = parse_checksum(QApplication.clipboard().text())
        cur = self.item.checksum.split(":", 1)[1] if self.item.checksum else ""
        text, ok = QInputDialog.getText(
            self, APP_NAME, "A weboldalon megadott ellenőrzőösszeg (SHA256 vagy más):\n"
                            "(a teljes sort is bemásolhatod, a Kapocs kikeresi belőle)",
            QLineEdit.EchoMode.Normal, cur or (clip.split(":", 1)[1] if clip else ""))
        if not ok or not text.strip():
            return
        if not self.item.set_checksum(text):
            QMessageBox.information(self, APP_NAME, "Ebben nem találtam ellenőrzőösszeget "
                                                    "(32–128 hexadecimális karakter).")

    def _toggle(self):
        d = self.item
        if d.active:
            d.pause()
        else:
            d.resume_()

    def _open(self):
        if os.path.exists(self.item.path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.item.path))
        else:
            QMessageBox.information(self, APP_NAME, "Ez a fájl már nincs meg ezen a helyen.")

    def _folder(self):
        folder = os.path.dirname(self.item.path)
        if not QProcess.startDetached("dolphin", ["--select", self.item.path]):
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def _menu(self):
        m = QMenu(self)
        p = self.item.path
        ctrl = self.page.ctrl
        m.addAction("Ellenőrzőösszeg (SHA256) megadása…", self._ask_checksum)
        if self.item.checksum and self.item.state == "done":
            m.addAction("Ellenőrzés újra", lambda: self.page.mgr.verify(self.item))
        m.addSeparator()
        if ctrl is not None and self.item.state == "done" and os.path.exists(p):
            m.addAction("Küldés közeli eszközre…", lambda: ctrl.handle_command("send-nearby", [p]))
            m.addAction("Küldés távolra (kóddal)", lambda: ctrl.handle_command("send-remote", [p]))
            m.addSeparator()
        m.addAction("Link másolása", lambda: QApplication.clipboard().setText(self.item.url))
        m.exec(self.more_btn.mapToGlobal(QPoint(0, self.more_btn.height())))

    def _close(self):
        d = self.item
        if d.finished:
            self.page.mgr.remove(d)
            return
        if d.done and not confirm(self, f"Megszakítod a letöltést?\n{d.name}\n\n"
                                        "A már letöltött rész törlődik."):
            return
        self.page.mgr.remove(d)


class DownloadsPage(QWidget):
    def __init__(self, ctrl, mgr: DownloadManager, parent=None):
        super().__init__(parent)
        self.ctrl, self.mgr = ctrl, mgr
        self.cards_by_id = {}
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        page_header("⬇ Letöltések",
                    "A Firefox letöltései a Kapocs-bővítménnyel ide érkeznek, vagy illessz be egy linket. "
                    "Ha megszakad, ott folytatja, ahol abbahagyta – a Kapocs újraindítása után is.",
                    lay)
        row = QHBoxLayout()
        self.link = QLineEdit()
        self.link.setPlaceholderText("Link beillesztése (https://…) – vagy húzd ide a böngészőből")
        self.link.returnPressed.connect(self._add_link)
        row.addWidget(self.link, 1)
        b = QPushButton("Letöltés")
        b.clicked.connect(self._add_link)
        row.addWidget(b)
        lay.addLayout(row)

        self.ff_box = QFrame()
        card_frame(self.ff_box)
        fl = QHBoxLayout(self.ff_box)
        self.ff_text = QLabel()
        self.ff_text.setWordWrap(True)
        self.ff_text.setTextFormat(Qt.TextFormat.RichText)
        fl.addWidget(self.ff_text, 1)
        self.ff_btn = QPushButton("Bővítmény telepítése a Firefoxba")
        self.ff_btn.clicked.connect(self._install_ext)
        fl.addWidget(self.ff_btn)
        lay.addWidget(self.ff_box)

        tools = QHBoxLayout()
        tools.addWidget(QLabel("Egyszerre:"))
        self.parallel = QSpinBox()
        self.parallel.setRange(*PARALLEL_RANGE)
        self.parallel.setSuffix(" letöltés")
        self.parallel.setToolTip("Ennyi letöltés fut egyszerre, a többi sorban áll, amíg sorra nem kerül.")
        self.parallel.setValue(mgr.max_parallel)
        self.parallel.valueChanged.connect(mgr.set_max_parallel)
        tools.addWidget(self.parallel)
        tools.addSpacing(12)
        self.summary = QLabel()
        self.summary.setStyleSheet("color: palette(placeholder-text);")
        tools.addWidget(self.summary, 1)
        self.clear_btn = QPushButton("Kész letöltések levétele a listáról")
        self.clear_btn.clicked.connect(mgr.clear_finished)
        tools.addWidget(self.clear_btn)
        lay.addLayout(tools)

        self.cards = CardList()
        lay.addWidget(self.cards, 1)
        self.empty = QLabel("Még nincs letöltés.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.empty, 1)

        for item in reversed(mgr.items):
            self._added(item)
        mgr.added.connect(self._added)
        mgr.removed.connect(self._removed)
        mgr.item_changed.connect(self._changed)
        self.refresh_extension()
        self._update_summary()

    def refresh_extension(self):
        xpi = signed_extension()
        self.ff_btn.setVisible(bool(xpi))
        if xpi:
            self.ff_text.setText("<b>Firefox:</b> a Kapocs letöltő bővítménnyel minden letöltés ide kerül. "
                                 "Ha még nincs fent, telepítsd egy kattintással. A Firefox eszköztárán a "
                                 "bővítmény ikonjával ki-be kapcsolhatod.")
        else:
            self.ff_text.setText("<b>Firefox:</b> a bővítmény még nincs aláírva. A Telepités.txt "
                                 "„LETÖLTÉSEK” részében leírom, hogyan (egyszer kell, pár perc). Addig a "
                                 "linkeket ide is beillesztheted, vagy jobb klikk → Hivatkozás másolása.")

    def _install_ext(self):
        xpi = signed_extension()
        if xpi and not QProcess.startDetached("firefox", [xpi]):
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(xpi)))

    def _ask_name(self, url: str):
        """Megkérdezi, milyen néven mentse. None: mégse; "": a szerver/link szerinti automatikus név."""
        guess = name_from_url(url)
        text, ok = QInputDialog.getText(
            self, "Letöltés neve",
            "Milyen néven mentsem?\n(Ha nem írod át, vagy üresen hagyod, a szerver által küldött nevet kapja.)",
            QLineEdit.EchoMode.Normal, guess)
        if not ok:
            return None
        return self.custom_name(text, guess)

    @staticmethod
    def custom_name(text: str, guess: str) -> str:
        """A beírt név; ha változatlan vagy üres: "" (automatikus). A lefelejtett kiterjesztést pótolja."""
        name = safe_name(text)
        if not name or name == guess:
            return ""
        ext = os.path.splitext(guess)[1]
        if ext and not os.path.splitext(name)[1]:
            name += ext
        return name

    def _add_link(self, url=None):
        url = (url if isinstance(url, str) else self.link.text()).strip()
        if not url:
            return
        if not valid_url(url):
            QMessageBox.information(self, APP_NAME, "Csak http:// vagy https:// link tölthető le.")
            return
        name = self._ask_name(url)
        if name is None:
            return
        try:
            self.mgr.add(url, name=name, source="kézi")
        except ValueError as e:
            QMessageBox.information(self, APP_NAME, str(e))
            return
        self.link.clear()

    def _added(self, item):
        card = DownloadCard(self, item)
        self.cards_by_id[item.id] = card
        self.cards.add(card)
        self._update_summary()

    def _removed(self, item):
        card = self.cards_by_id.pop(item.id, None)
        if card is not None and not sip.isdeleted(card):
            card.deleteLater()
        self._update_summary()

    def _changed(self, item):
        card = self.cards_by_id.get(item.id)
        if card is not None and not sip.isdeleted(card):
            card.refresh()
        self._update_summary()

    def _update_summary(self):
        n = len(self.mgr.active())
        total = len(self.mgr.items)
        self.empty.setVisible(total == 0)
        self.cards.setVisible(total > 0)
        speed = sum(d.speed for d in self.mgr.running())
        self.summary.setText(f"{n} folyamatban" + (f" · {human_size(speed)}/s" if speed > 0 else "")
                             if n else "")
        self.clear_btn.setVisible(any(d.state == "done" for d in self.mgr.items))

    # --- link ráhúzása a böngészőből
    @staticmethod
    def _web_urls(md):
        if md is None:
            return []
        urls = [u.toString() for u in md.urls() if not u.isLocalFile()] if md.hasUrls() else []
        if not urls and md.hasText():
            urls = [t for t in md.text().split() if valid_url(t)]
        return [u for u in urls if valid_url(u)]

    def dragEnterEvent(self, e):
        if self._web_urls(e.mimeData()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if self._web_urls(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = self._web_urls(e.mimeData())
        if urls:
            e.acceptProposedAction()
            for u in urls:
                self._add_link(u)


__all__ = [n for n in list(globals()) if not n.startswith("__")]
