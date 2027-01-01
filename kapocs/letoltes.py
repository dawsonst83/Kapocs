"""Letöltéskezelő: a Firefox-bővítménytől (vagy kézzel beillesztett linkről) érkező letöltések.

A letöltés egy „.part” fájlba megy; ha megszakad (hálózat, szünet, kilépés), ugyanonnan folytatja
(HTTP Range). A lista a DATA_DIR/letoltesek.json fájlban marad meg, így a félbemaradt letöltések
a Kapocs következő indításakor maguktól folytatódnak.
"""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .torrent import *  # noqa: F401,F403
import html
import re
from . import biztonsag as security
from .video import *  # noqa: F401,F403

from urllib.parse import unquote as _unquote
from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QFont, QPainterPath
from PyQt6.QtWidgets import QBoxLayout, QSizePolicy

from .atvitel_stilus import _GLASS, accent, base_style, glass_fill, ink, panel, themed, translate
from .letoltes_vezerlok import DownloadGrid, DownloadTools, category, folded_width, sorted_folder, type_folder
from .tarhely_nev import provider
from . import felulet
from .letoltes_uveg import CardGlass, paint_card, shine_band
from .lathatosag import on_screen
from .letoltes_statisztika import DownloadSpeedChart, DownloadStatistics, download_status
from .nyelv import tr
from .uveguzenet import dress
from PyQt6.QtNetwork import (QNetworkAccessManager, QNetworkRequest, QNetworkReply,  # noqa: E402
                             QNetworkCookie, QNetworkCookieJar)

DL_STORE = os.path.join(DATA_DIR, "letoltesek.json")
MAX_PARALLEL = 3                       # alapból ennyi letöltés fut egyszerre, a többi sorban áll
MAX_SEEDS = 30                # egyszerre legfeljebb ennyi kész torrentet oszt vissza
PARALLEL_RANGE = (1, 10)               # a Letöltések oldalon ennyi között állítható
PARALLEL_KEY = "downloads/parallel"    # a beállítás kulcsa
SPENT_LINK_HTTP = (403, 404, 410)       # Firefoxból átvett linknél: valószínűleg elhasználódott
STALL_TIMEOUT_MS = 30_000  # adatforgalom nélküli várakozás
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
    if len(name) > 200 or len(name.encode("utf-8")) > 230:
        stem, suffix = os.path.splitext(name)
        if len(suffix) > 24:
            stem, suffix = name, ""
        stem = stem[:200-len(suffix)].encode("utf-8")[:230-len(suffix.encode("utf-8"))].decode("utf-8", "ignore")
        return stem + suffix
    return name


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



def url_tooltip(url: str, limit: int = 90) -> str:
    """Rövid, olvasható súgó a linkhez: gép + (dekódolt) útvonal, a hosszú lekérdezés nélkül, középen
    rövidítve. A teljes linket a „Link másolása” adja (a hosszú link egy sorban kilógna a képernyőről)."""
    try:
        u = urlsplit(str(url or "").strip())
    except ValueError:
        u = urlsplit("")
    if not u.netloc:
        text = str(url or "")
    else:
        text = u.netloc + _unquote(u.path or "")
        if u.query or u.fragment:
            text += "?…"
    if len(text) > limit:
        half = (limit - 1) // 2
        text = text[:half] + "…" + text[-half:]
    return text + "\n(A teljes link: jobb klikk → Link másolása)" if text else ""

def name_from_url(url: str) -> str:
    try:
        return safe_name(_unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]))
    except ValueError:
        return ""


def _opaque_name(name):
    stem = os.path.splitext(name)[0]
    return (not stem or stem.lower() in {"download", "file", "get", "letoltes", "letöltés", "attachment"}
            or bool(re.fullmatch(r"[a-fA-F0-9-]{12,}", stem))
            or bool(re.fullmatch(r"(?=(?:[^0-9]*[0-9]){3})(?=.*[a-zA-Z])[a-zA-Z0-9]{16,}", stem)))


def _link_name(url):
    from urllib.parse import parse_qsl
    try:
        pairs = parse_qsl(urlsplit(url).query, max_num_fields=100)
    except ValueError:
        pairs = []
    for key, value in pairs:
        if key.lower() == "response-content-disposition":
            name = filename_from_disposition(value)
        elif key.lower() in ("filename", "file_name", "download", "name", "file"):
            name = safe_name(value)
        else:
            continue
        if name and os.path.splitext(name)[1] and not _opaque_name(name):
            return name
    return ""


def download_name(url, suggested="", mime="", original="", title=""):
    """A szerver neve, majd fájlnevet tartalmazó link és végül a tartalomtípus."""
    name = safe_name(suggested)
    path = name_from_url(url) if url.lower().startswith(("http://", "https://")) else ""
    mime = str(mime).partition(";")[0].strip().lower()
    ext = {"application/pdf": ".pdf", "application/zip": ".zip", "application/x-7z-compressed": ".7z",
           "application/vnd.rar": ".rar", "application/x-rar-compressed": ".rar",
           "application/x-bittorrent": ".torrent", "video/x-matroska": ".mkv",
           "video/mp4": ".mp4", "audio/mpeg": ".mp3", "image/jpeg": ".jpg",
           "image/png": ".png", "image/webp": ".webp", "text/plain": ".txt"}.get(mime, "")
    if not name or _opaque_name(name):
        suffix = os.path.splitext(name)[1]
        choices = [_link_name(url), path, _link_name(original), name_from_url(original)]
        match = re.search(r"(?i)(?:^|download\s+)([^|/\\]+?\.(?:zip|rar|7z|pdf|mkv|mp4|mp3|jpg|png|torrent))(?=\s+[-|]|$)", title)
        if match:
            choices.append(safe_name(match.group(1)))
        usable = next((v for v in choices if v and not _opaque_name(v)
                       and os.path.splitext(v)[1].lower() not in ("", ".php", ".asp", ".aspx", ".html")
                       and (not suffix or v.lower().endswith(suffix.lower()))), "")
        name = usable or name or path or "Letöltés"
    if _opaque_name(name):
        suffix = os.path.splitext(name)[1]
        if suffix.lower() in (".php", ".asp", ".aspx", ".jsp"):
            suffix = ""
        name = "Letöltés" + suffix
    if not os.path.splitext(name)[1]:
        name += ext
    return safe_name(name)


def web_download_name(req):
    page = req.page() if hasattr(req, "page") else None
    return download_name(req.url().toString(), req.suggestedFileName() or req.downloadFileName(),
                         req.mimeType() if hasattr(req, "mimeType") else "",
                         title=page.title() if page else "")


def _response_name(reply, original):
    cd = bytes(reply.rawHeader(b"Content-Disposition")).decode("utf-8", "replace")
    mime = bytes(reply.rawHeader(b"Content-Type")).decode("ascii", "ignore")
    return download_name(reply.url().toString(), filename_from_disposition(cd), mime, original)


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
def _public_address(url):
    address = QUrl(url)
    return address.adjusted(QUrl.UrlFormattingOption.RemoveUserInfo |
                            QUrl.UrlFormattingOption.RemoveQuery |
                            QUrl.UrlFormattingOption.RemoveFragment).toString()


def _protect_history(d):
    """Csak a mentett példányt módosítja. Csonkított címet sosem kérünk le újra."""
    raw = d.get("url") or ""
    address = QUrl(raw)
    sensitive = (d.get("needs_link") or d.get("cookies") or address.hasQuery()
                 or address.hasFragment() or address.userInfo())
    d.update(cookies=[], referrer="")
    if d.get("page"):
        d["page"] = _public_address(d["page"])
    if sensitive or (d.get("source") == "firefox" and d.get("state") == "done"):
        address.setUserInfo("")
        address.setPath("/")
        d["url"] = _public_address(address.toString())
        d["needs_link"] = True
        d["note"] = ""
        if d.get("state") != "done":
            d.update(state="error", error="Az adatok védelmében új letöltési link szükséges.")
        else:
            d["error"] = ""


IN_TRASH = re.compile(r"/(?:Trash|\.Trash-\d+|\.Trash/\d+)/files/")


class Download(QObject):
    changed = pyqtSignal(object)

    FIELDS = ("id", "url", "name", "folder", "path", "total", "done", "state", "error", "referrer",
              "ua", "cookies", "added", "ended", "source", "note", "checksum", "verify", "final_name")

    def __init__(self, mgr, **kw):
        super().__init__(mgr)
        self.mgr = mgr
        self.id = str(kw.get("id") or uuid.uuid4().hex[:12])
        self.url = str(kw.get("url") or "")
        self.name = safe_name(kw.get("name") or "")
        self.final_name = safe_name(kw.get("final_name") or "")
        self.folder = safe_download_folder(kw.get("folder")) or save_dir()   # a mentett listára is
        self.path = str(kw.get("path") or "")
        self.total = int(kw.get("total") or 0)
        self.done = int(kw.get("done") or 0)
        self.state = str(kw.get("state") or "queued")
        self.error = str(kw.get("error") or "")
        self.referrer = str(kw.get("referrer") or "")
        self.ua = str(kw.get("ua") or "")
        self.cookies = list(kw.get("cookies") or [])
        self.needs_link = bool(kw.get("needs_link"))
        self.saved_resume = kw.get("resume_box")
        self.check_tail = bool(kw.get("check_tail"))
        self.overlap = b""
        self._had_cookies = bool(self.cookies)
        self._mark = None                               # a félkész fájl azonosítója (eszköz, inode): átnevezve is megvan
        self.nam = None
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
        if self.needs_link or self._had_cookies:
            d["needs_link"] = True
        if self.state == "running":
            d["state"] = "queued"             # újraindításkor folytatja
        _protect_history(d)
        if self.check_tail:
            d["check_tail"] = True
        return d

    def _forget_session(self):
        self._had_cookies = self._had_cookies or bool(self.cookies)
        self.cookies = []
        self.referrer = ""
        if self.nam is not None:
            self.nam.deleteLater()
            self.nam = None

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
        if self.needs_link:
            self.state = "error"
            return
        req = QNetworkRequest(QUrl(self.url))
        req.setTransferTimeout(STALL_TIMEOUT_MS)
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        req.setRawHeader(b"Accept-Encoding", b"identity")      # tömörítés nélkül: a méret és a folytatás stimmel
        if self.ua:
            req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, self.ua)
        if self.referrer and valid_url(self.referrer):
            req.setRawHeader(b"Referer", self.referrer.encode("utf-8", "ignore"))
        if self.nam is None:
            self.nam = QNetworkAccessManager(self)
            self.nam.setCookieJar(QNetworkCookieJar(self.nam))
            self.mgr.add_cookies(self.nam.cookieJar(), self.cookies)
        offset = 0
        self._find_part()                               # szünet közben átnevezték a meghajtón
        if self.part and os.path.isfile(self.part):
            offset = os.path.getsize(self.part)
        self.resume = offset > 0
        self.overlap = b""
        if self.resume:
            if self.check_tail:
                try:
                    with open(self.part, "rb") as part:
                        part.seek(max(0, offset - 65536))
                        self.overlap = part.read(65536)
                except OSError:
                    self._fail("Nem olvasható a részfájl.")
                    return
            req.setRawHeader(b"Range", f"bytes={offset - len(self.overlap)}-".encode())
        self.done = offset
        self.state, self.error = "running", ""
        self.speed = 0.0
        self._samples.clear()
        self._samples.append((time.monotonic(), self.done))
        self._head = False
        self.reply = self.nam.get(req)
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
        ctype = bytes(r.rawHeader(b"Content-Type")).decode("latin-1", "ignore").lower()
        if ctype.startswith("text/html") and (self.resume or self.html_means_error()):
            # folytatás helyett weboldal jött (pl. lejárt link → a letöltőoldal): a .part marad
            self._fail(tr("A szerver fájl helyett weboldalt küldött") + (self.spent_link_hint(status) or
                       tr(". A már letöltött rész megmaradt; a Folytatás gombbal később újrapróbálhatod")))
            return
        if self.resume and status != 206 and (self.html_means_error() or self.check_tail or self.saved_resume):
            # fájltárhely: az elölről kezdés eldobná a már letöltött részt (és a link úgyis új kell)
            self._fail(tr("A szerver nem engedte a folytatást") + self.spent_link_hint(status))
            return
        if self.resume and status != 206:
            self.resume = False                       # a szerver nem tud folytatni: elölről
            self.note = "A szerver nem engedte a folytatást, ezért elölről kezdte."
        length = r.header(QNetworkRequest.KnownHeaders.ContentLengthHeader)
        crange = bytes(r.rawHeader(b"Content-Range")).decode("latin-1", "ignore")
        if self.resume:
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", crange.strip(), re.I)
            if (not match or int(match[1]) != self.done - len(self.overlap)
                    or int(match[2]) < int(match[1])
                    or (self.total and str(self.total) != match[3])
                    or (match[3] != "*" and int(match[2]) >= int(match[3]))):
                self._fail("A szerver eltérő fájlrészt küldött. A részfájl megmaradt.")
                return
        self.total = parse_total(status, length, crange, self.done - len(self.overlap) if self.resume else 0)
        if not self.path:
            name = self.name or _response_name(r, self.url)
            if self.source == "firefox" and self.name and _opaque_name(name):
                response = _response_name(r, self.url)
                if not _opaque_name(response) or not os.path.splitext(name)[1]:
                    name = response
            self.folder = sorted_folder(self.folder, self.final_name or name)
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
            if self.overlap:
                count = min(len(data), len(self.overlap))
                if data[:count] != self.overlap[:count]:
                    self._fail("A link másik fájlra mutat. A részfájl megmaradt.")
                    return
                self.overlap = self.overlap[count:]
                data = data[count:]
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

    def _part_file(self) -> str:
        """A félkész fájl a saját nevén, vagy ''."""
        return self.part if self.part and os.path.exists(self.part) else ""

    def _find_part(self):
        """Ha a félkész fájlt a meghajtón átnevezték, az új néven veszi át (ugyanabban a mappában keresi)."""
        if self._mark is None or not self.path or self._part_file():
            return
        try:
            with os.scandir(os.path.dirname(self.path)) as entries:
                for e in entries:
                    if e.inode() == self._mark[1] and e.is_file(follow_symlinks=False):
                        st = e.stat(follow_symlinks=False)
                        if (st.st_dev, st.st_ino) == self._mark and st.st_size == self.done:
                            self._adopt_part(e.path)
                            return
        except OSError:
            pass

    def _follow_part(self):
        """A nyitott félkész fájl mostani helye: ha közben átnevezték vagy áttették, onnan folytatja."""
        try:
            st = os.fstat(self.fh.fileno())
            self._mark = (st.st_dev, st.st_ino)
            if self._part_file() and os.path.samestat(st, os.stat(self.part)):
                return
            now = os.readlink(f"/proc/self/fd/{self.fh.fileno()}")
            if st.st_nlink and os.path.samestat(st, os.lstat(now)) and not IN_TRASH.search(now):
                self._adopt_part(now)
        except OSError:
            pass                                        # törölték, vagy nem deríthető ki

    def _adopt_part(self, now: str):
        """A félkész fájl új neve lesz a letöltésé; a végéig .part a kiterjesztése."""
        path = now.removesuffix(".part")
        try:
            if path == now:
                if path in self.mgr.reserved or os.path.lexists(path + ".part"):
                    path = self.mgr.reserve_path(*os.path.split(now))
                os.rename(now, path + ".part")
        except OSError:
            return
        self.mgr.release_path(self.path)
        self.mgr.reserved.add(path)
        self.path = path
        self.folder, self.name = os.path.split(path)
        self.mgr.save_soon()

    def _close_file(self):
        if self.fh is not None:
            try:
                self.fh.flush()
            except OSError:
                pass
            self._follow_part()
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
            self.mgr.schedule()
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
                self.error = http_error_text(status) + self.spent_link_hint(status)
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

    def html_means_error(self) -> bool:
        """Hiba-e, ha a szerver fájl helyett weboldalt küld (új letöltésnél nem: lehet, hogy az kell)."""
        return False

    def spent_link_hint(self, status: int) -> str:
        """Kiegészítés a hibához, ha a link valószínűleg egyszer használatos volt."""
        if self.source == "firefox" and self.done == 0 and status in SPENT_LINK_HTTP:
            return (tr(". Ha a link egyszer használatos volt, a Firefox már felhasználta: "
                    "kapcsold ki a Kapocs letöltőt a Firefoxban, és töltsd le újra"))
        return ""

    def _wait_retry(self, msg, delay):
        self.state, self.error = "waiting", msg
        self._retry_timer.start(max(1, int(delay * 1000)))
        self.mgr.schedule()
        self._emit(True)

    @staticmethod
    def _status_of(r):
        v = r.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        return int(v) if v is not None else 0

    def rename_on_completion(self, name):
        if self.finished:
            return False
        self.final_name = safe_name(name)
        self.mgr.save()
        self._emit(True)
        return True

    def _complete(self):
        if not self.path:
            self.state, self.error = "error", "A szerver nem küldött adatot."
            self.mgr.item_done(self)
            return
        if self.done and not self._part_file():
            self.state, self.done, self.ended = "error", 0, time.time()
            self.error = ("A félkész fájl letöltés közben eltűnt a meghajtóról. "
                          "A Folytatás gombbal elölről kezdi.")
            self.mgr.item_done(self)
            return
        final = self.path
        renamed = bool(self.final_name and self.final_name != os.path.basename(final))
        if renamed:
            final = self.mgr.reserve_path(os.path.dirname(final), self.final_name)
        elif os.path.lexists(final):
            final = unique_path(os.path.dirname(final), os.path.basename(final))
        try:
            if not os.path.exists(self.part):
                open(self.part, "wb").close()          # üres fájl
            os.replace(self.part, final)
        except OSError as e:
            if renamed:
                self.mgr.release_path(final)
            self.state, self.error = "error", f"Nem sikerült a helyére tenni: {e.strerror or e}"
            self.mgr.item_done(self)
            return
        self.mgr.release_path(self.path)
        self.path, self.name = final, os.path.basename(final)
        self.final_name = ""
        if not self.total:
            self.total = self.done
        self.state, self.error, self.ended = "done", "", time.time()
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

    def replace_link(self, url):
        if self.state != "error" or not valid_url(url):
            return
        self._forget_session()
        self.url = url
        self.saved_resume = None
        self.needs_link = self._had_cookies = False
        self.check_tail = True
        self.resume_()

    def resume_(self):
        if self.needs_link:
            return
        if self.state in ("paused", "error", "waiting"):
            self._retry_timer.stop()
            self.retries = 0
            self.state, self.error = "queued", ""
            self.mgr.schedule()
            self._emit(True)

    def cancel(self):
        self._retry_timer.stop()
        self._forget_session()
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
    torrent_files = pyqtSignal(object)            # magnetnél megjött a fájllista: válassz fájlokat

    def __init__(self, parent=None, store: str = DL_STORE, autostart: bool = True):
        super().__init__(parent)
        from .folytatas import ResumeStore
        self.resume_store = ResumeStore(store == DL_STORE)
        self.store = store
        self._backup_needed = False
        self.items = []                  # a legújabb elöl
        self._torrents = None            # a libtorrent munkamenet (csak ha van torrent)
        self.reserved = set()
        self.closing = False
        self.max_parallel = self._clamp_parallel(QSettings(APP_ID, APP_ID).value(PARALLEL_KEY, MAX_PARALLEL))
        self.max_seeds = MAX_SEEDS
        self._save_timer = QTimer(self, singleShot=True, interval=1500)
        self._save_timer.timeout.connect(self.save)
        self._tick = QTimer(self, interval=5000)        # futás közben 5 mp-enként menti a helyzetet
        self._tick.timeout.connect(self._autosave)
        self.item_changed.connect(self._keep_saving)
        self._hash_done.connect(self._on_hash_done)
        self.load()
        if autostart:
            QTimer.singleShot(0, self.schedule)

    # --- tárolás
    def load(self):
        try:
            with open(self.store, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            data = None
        self._backup_needed = not isinstance(data, list)
        migrate = False
        for d in data if isinstance(data, list) else []:
            if not isinstance(d, dict):
                self._backup_needed = True
                continue
            for key in ("total", "done"):
                try:
                    d[key] = max(0, int(d.get(key) or 0))
                except (TypeError, ValueError, OverflowError):
                    self._backup_needed = True
                    d[key] = 0
            try:
                if d.get("kind") not in ("video", "torrent") and valid_url(d.get("url")):
                    before = d.copy()
                    _protect_history(d)
                    migrate |= before != d
                    self.resume_store.restore(d)
                previous = len(self.items)
                self._restore_item(d)
                if len(self.items) > previous and isinstance(d.get("scan"), str) and d["scan"] in security.SCAN_TEXT:
                    self.items[-1].scan_state = d["scan"]
            except (TypeError, ValueError, OverflowError):
                self._backup_needed = True

        if migrate and not self._backup_needed:
            self.save()

    def _restore_item(self, d):
        if isinstance(d, dict) and d.get("kind") == "torrent":
            self._load_torrent(d)
            return
        if isinstance(d, dict) and d.get("kind") == "video":
            if valid_video_link(d.get("url")):
                item = self._wrap(VideoItem(self, **d))
                if item.state == "waiting":
                    item.state = "queued"
                self.items.append(item)
            return
        if not isinstance(d, dict) or not valid_url(d.get("url")):
            return
        if d.get("web"):                           # fájltárhely-ablakból indult letöltés
            from .fajltarhely import WebDownload
            item = self._wrap(WebDownload(self, **d))
        else:
            item = self._wrap(Download(self, **d))
        if item.state == "waiting":
            item.state = "queued"
        if item.path and not item.finished:
            self.reserved.add(item.path)
        self.items.append(item)

    # --- torrent
    @property
    def torrents(self):
        """A libtorrent munkamenet; az első torrentnél jön létre. RuntimeError, ha nincs libtorrent."""
        if self._torrents is None:
            self._torrents = TorrentEngine(self)
            self._torrents.files_needed.connect(self.torrent_files)
        return self._torrents

    def _load_torrent(self, d):
        item = self._wrap(TorrentItem(self, **d))
        self.items.append(item)
        if item.state in ("running", "queued", "seeding", "seed_wait", "paused"):
            if item.state == "running":
                item.state = "queued"
            elif item.state == "seeding":
                item.state = "seed_wait"
            if not torrent_available():
                item.state, item.error = "error", "A torrenthez telepíteni kell: " + torrent_install_hint()
                return
            try:
                self.torrents.add(item)
            except ValueError as e:
                item.state, item.error = "error", str(e)

    def add_torrent(self, source: str, folder: str, priorities=None, source_tag="kézi") -> "TorrentItem":
        """Magnet link vagy .torrent fájl; a folder a választott letöltési mappa. ValueError: hiba."""
        if not torrent_available():
            raise ValueError("A torrenthez telepíteni kell a libtorrent csomagot:\n" + torrent_install_hint())
        folder = safe_download_folder(folder)
        if not folder:
            raise ValueError("Ebbe a mappába nem tudok letölteni (nem létezik, rejtett, rendszermappa, "
                             "vagy nincs rá írási jogod).")
        source = str(source or "").strip()
        if is_magnet(source):
            ih = magnet_hash(source)
            kw = dict(url=source, name=magnet_name(source))
            single = False
        elif is_torrent_file(source):
            try:
                ti = lt.torrent_info(source)
            except RuntimeError as e:
                raise ValueError(f"Ez nem érvényes .torrent fájl: {e}") from e
            ih = info_hash_of(ti)
            kw = dict(name=ti.name(), total=ti.total_size())
            single = len(files_of(ti)) <= 1
        else:
            raise ValueError("Ez se nem magnet link, se nem .torrent fájl.")
        dup = next((i for i in self.items if getattr(i, "kind", "") == "torrent" and ih
                    and i.info_hash and (i.info_hash == ih or ih in i.url.lower()) and i.state != "cancelled"
                    and not i.finished), None)
        if dup is not None:
            raise ValueError(f"Ez a torrent már a listán van: {dup.name}")
        item = TorrentItem(self, folder=folder, source=source_tag, info_hash=ih, state="queued",
                           priorities=list(priorities or []), files_chosen=priorities is not None or single,
                           **kw)
        if is_torrent_file(source):
            try:
                item.torrent_file = self.torrents.copy_torrent_file(item.id, source)
            except OSError as e:
                raise ValueError(f"Nem sikerült elmenteni a .torrent fájlt: {e}") from e
        self.torrents.add(item)
        self._wrap(item)
        self.items.insert(0, item)
        self.added.emit(item)
        self.schedule()
        return item

    def save(self):
        self._save_timer.stop()
        data = []
        for item in self.items:
            if item.state != "cancelled":
                entry = item.to_dict()
                if isinstance(item, Download):
                    self.resume_store.save(item, entry)
                if getattr(item, "scan_state", "") in security.SCAN_TEXT:
                    entry["scan"] = item.scan_state
                data.append(entry)
        try:
            os.makedirs(os.path.dirname(self.store), exist_ok=True)
            if self._backup_needed:
                # A mentés csak akkor írhatja felül az eredetit, ha a másolat már elkészült.
                backup = self.store + ".serult-" + uuid.uuid4().hex
                with open(self.store, "rb") as src:
                    fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    with os.fdopen(fd, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                self._backup_needed = False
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
        else:
            self._tick.stop()

    def _keep_saving(self, item):
        if item.state == "running" and not self.closing and not self._tick.isActive():
            self._tick.start()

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
    @staticmethod
    def add_cookies(jar, cookies):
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

    def add_item(self, item):
        """Egy kívül létrehozott (pl. a fájltárhely-ablakban már elindult) letöltés a listára."""
        self._wrap(item)
        self.items.insert(0, item)
        self.added.emit(item)
        self.schedule()
        self.save_soon()
        return item

    def add_video(self, url, fmt="mp4", folder="", source="kézi") -> "VideoItem":
        """Videólink → MP4 videó vagy MP3 hang (yt-dlp). ValueError: hiba."""
        url = str(url or "").strip()
        if not valid_video_link(url):
            raise ValueError("Adj meg egy érvényes HTTP- vagy HTTPS-videólinket.")
        if fmt not in VIDEO_FORMATS:
            raise ValueError("Csak MP4 videó vagy MP3 hang tölthető le.")
        if not video_available():
            raise ValueError("A videó letöltéséhez telepíteni kell a yt-dlp és az ffmpeg csomagot:\n"
                             + video_install_hint())
        dup = next((i for i in self.items if getattr(i, "kind", "") == "video" and i.url == url
                    and i.fmt == fmt and (i.active or i.state == "paused")), None)
        if dup is not None:
            raise ValueError(f"Ez a videó már a listán van: {dup.name or url}")
        folder = safe_download_folder(folder) or (type_folder("Videó") if fmt == "mp4" else "") or save_dir()
        item = self._wrap(VideoItem(self, url=url, fmt=fmt, folder=folder, source=source))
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
        # A kész torrentek saját sorban állnak. A kézzel szüneteltetett
        # letöltések egyik sorból sem indulnak újra maguktól.
        seeds = [d for d in reversed(self.items) if d.state == "seeding"]
        for d in seeds[self.max_seeds:]:
            d.handle.pause()
            d.state, d.up_speed = "seed_wait", 0
            d.seeds = d.peers = 0
            d._emit(True)
        seed_slots = self.max_seeds - len(seeds)
        free = self.max_parallel - len(self.running())
        for d in reversed(self.items):
            if seed_slots > 0 and d.state == "seed_wait" and d.handle is not None:
                d.handle.resume()
                d.state = "seeding"
                d._emit(True)
                seed_slots -= 1
            elif free > 0 and d.state == "queued":
                d.start()
                free = self.max_parallel - len(self.running())
        self.save_soon()

    def item_done(self, item):
        if isinstance(item, Download):
            if item.state == "done":
                public = item.to_dict()
                if public.get("needs_link"):
                    item.url = public["url"]
                    item.needs_link = True
                    if hasattr(item, "page"):
                        item.page = public.get("page", "")
            item._forget_session()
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
        elif getattr(item, "kind", "") == "torrent":
            item.detach()                                # kész / feltöltő torrent: a fájlok maradnak
        if item in self.items:
            self.items.remove(item)
            self.removed.emit(item)
            item.deleteLater()
        self.schedule()

    def clear_finished(self):
        for d in [d for d in self.items if d.state in ("done", "cancelled")]:
            self.remove(d)

    def shutdown(self):
        """Kilépéskor: a futók megállnak, de a következő indításkor folytatódnak."""
        self.closing = True
        for d in self.items:
            if getattr(d, "kind", "") == "video" or getattr(d, "req", None) is not None:
                d.shutdown()                             # videó / a böngészőmotor letöltése
                continue
            if d.reply is not None:
                d.state = "paused"
                d.reply.abort()
                d.state = "queued"
        if self._torrents is not None:
            self._torrents.shutdown()
        self.save()


# ---------------------------------------------------------------- Firefox natív üzenet-gazda
def host_manifest_dirs() -> list:
    home = os.path.expanduser("~")
    dirs = [os.path.join(home, ".mozilla", "native-messaging-hosts")]
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    dirs.append(os.path.join(config, "mozilla", "native-messaging-hosts"))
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
    def version(path):
        suffix = os.path.basename(path)[:-4].rsplit("-", 1)[-1]
        return tuple(int(part) for part in suffix.split(".") if part.isdigit())
    return max((x for x in xpis if version(x) >= (1, 2, 0)), key=version, default="")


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
class DownloadBarLabel(QLabel):
    def __init__(self, alignment, elide):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAlignment(alignment | Qt.AlignmentFlag.AlignVCenter)
        self.elide = elide
        self.short = ()                                   # egyre rövidebb változatok, ha a teljes szöveg nem fér el

    def set_texts(self, text, *short):
        self.short = short
        self.setText(text)
        self.update()

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def paintEvent(self, event):
        rect = self.contentsRect()
        painter = QPainter(self)
        texts = (tr(self.text()), *map(tr, self.short))
        text = next((t for t in texts if self.fontMetrics().horizontalAdvance(t) <= rect.width()), texts[-1])
        text = self.fontMetrics().elidedText(text, self.elide, max(0, rect.width()))
        own, card = self.palette().text().color(), self.parentWidget()
        if not isinstance(card, DownloadCard):
            painter.setPen(own)
            painter.drawText(rect, int(self.alignment()), text)
            return
        if uses_glass_tiles():
            if self is card.title and card._tone == "green" and card.item.state != "error":
                painter.setPen(QPen(QColor("#64ffb7" if on_dark() else "#007449"), 2.4))
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                y = rect.center().y()
                painter.drawLine(1, y, 5, y + 4)
                painter.drawLine(5, y + 4, 14, y - 5)
                rect.adjust(20, 0, 0, 0)
                text = self.fontMetrics().elidedText(self.text(), self.elide, max(0, rect.width()))
            painter.setPen(QColor("#ffffff" if on_dark() else "#061b2b"))
            painter.drawText(rect, int(self.alignment()), text)
            return
        # a kitöltés széle a szövegen is átmehet: a két oldalán külön, a háttérhez illő színnel
        edge = max(0, min(self.width(), card.fill_width() - self.mapTo(card, QPoint()).x()))
        track, fill = card.colors()
        for left, width, back in ((0, edge, fill), (edge, self.width() - edge, track)):
            if width > 0:
                painter.setClipRect(left, 0, width, self.height())
                painter.setPen(readable(back, own))
                painter.drawText(rect, int(self.alignment()), text)


def _luminance(color: QColor) -> float:
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
               for c in (color.redF(), color.greenF(), color.blueF()))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one: QColor, other: QColor) -> float:
    a, b = sorted((_luminance(one), _luminance(other)))
    return (b + 0.05) / (a + 0.05)


def readable(back: QColor, own: QColor) -> QColor:
    """A választott betűszín, ha ezen a háttéren olvasható; különben a jobban látszó sötét vagy fehér."""
    if contrast(back, own) >= 5:
        return own
    return max(QColor("#141c28"), QColor("#ffffff"), key=lambda c: contrast(back, c))


class DownloadProgress(QProgressBar):
    """A haladás értéke. Nem látszik: a kártya háttere mutatja (DownloadCard.paintEvent)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hide()

    def percentage(self):
        value, maximum = self.value(), self.maximum()
        return 100 * value // maximum if maximum and value >= 0 else None


# állapot: (a kártya alapszíne, a kitöltés színe) világos és sötét módban
CARD_COLORS = {"blue": (("#fdeebb", "#4a70d0"), ("#39352a", "#3a5cb4")),
               "orange": (("#ffeadc", "#f3b58a"), ("#3d2f27", "#8a4a1c")),
               "green": (("#edf5ec", "#cfebd9"), ("#26332c", "#22543f"))}


def _select_download_name(edit):
    """A Qt UTF-16 kódegységekben számolja a kijelölés hosszát."""
    if edit.isModified():
        return
    name = edit.text()
    stem, suffix = os.path.splitext(name)
    if suffix == ".":
        stem = name
    edit.setSelection(0, len(stem.encode("utf-16-le")) // 2)


def _download_name_edit(dialog):
    edit = dialog.findChild(QLineEdit)
    # A QInputDialog megjelenéskor magától kijelöli az egész sort.
    timer = QTimer(dialog, singleShot=True)
    timer.timeout.connect(lambda: _select_download_name(edit))
    timer.start(0)
    return edit


class DownloadCard(QFrame):
    ONE_ROW = 64                                          # ennyi karakternyi szélességtől fér egy sorba a név és az állapot

    def __init__(self, page, item: Download):
        super().__init__()
        self.setProperty("kapocsCard", True)
        card_frame(self)
        self.page, self.item, self._tone = page, item, "blue"
        lay = QVBoxLayout(self)
        liquid = uses_glass_tiles()
        lay.setSpacing(2 if liquid else 5)
        frame_style = self.styleSheet()
        themed(self, lambda: "QFrame#card {background:transparent; border:none;}" if uses_glass_tiles() else frame_style)
        if liquid:
            lay.setContentsMargins(15, 5, 15, 5)
        else:
            lay.setContentsMargins(11, 7, 11, 7)
        self.head = head = QHBoxLayout()
        head.setSpacing(12)
        self.title = DownloadBarLabel(Qt.AlignmentFlag.AlignLeft, Qt.TextElideMode.ElideRight)
        title_font = self.title.font()
        if liquid:
            title_font.setPixelSize(max(15, self.fontMetrics().height() - 1))
        title_font.setBold(True)
        self.title.setFont(title_font)
        self.title.setMinimumWidth(40)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head.addWidget(self.title, 1)
        self.detail = DownloadBarLabel(Qt.AlignmentFlag.AlignRight, Qt.TextElideMode.ElideMiddle)

        self.detail.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        head.addWidget(self.detail)
        lay.addLayout(head)
        self.actions = actions = QHBoxLayout()
        actions.setSpacing(4)
        self.bar = DownloadProgress(self)
        from .atviteli_uveg import Flow
        self.flow = Flow(self, getattr(page, "ctrl", None))
        self.shine_phase = 0.0
        self.shine = QTimer(self, interval=33)
        self.shine.timeout.connect(self._shine_frame)
        self.info = DownloadBarLabel(Qt.AlignmentFlag.AlignLeft, Qt.TextElideMode.ElideRight)      # a gombok előtt, kisebb betűvel
        small = self.info.font()
        if liquid:
            small.setPixelSize(max(14, self.fontMetrics().ascent()))
            small.setWeight(QFont.Weight.Medium)
            self.detail.setFont(small)
        else:
            small.setPixelSize(11)
        self.info.setFont(small)
        self.info.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        actions.addWidget(self.info, 1)
        self.pause_btn = QPushButton()
        self.pause_btn.clicked.connect(self._primary)
        self.folder_btn = QPushButton("Mappa")
        self.folder_btn.clicked.connect(self._folder)
        self.close_btn = QPushButton("Mégse")
        self.close_btn.clicked.connect(self._close)
        button_height = 27
        button_width = max(self.pause_btn.fontMetrics().horizontalAdvance(label)
                           for label in ("Megnyitás", "Folytatás", "Leállítás")) + 32
        for button in (self.pause_btn, self.folder_btn, self.close_btn):
            button.setFixedSize(button_width, button_height)
            actions.addWidget(button)
        self.extract_btn = QPushButton("Kibontás")        # csak kész archívumnál, és ha elfér
        self.extract_btn.setFixedSize(button_width, button_height)
        self.extract_btn.setToolTip("Kibontás saját mappába, az archívum mellé. Az archívum megmarad.")
        self.extract_btn.clicked.connect(lambda: self.page.extract(self.item))
        actions.insertWidget(1, self.extract_btn)
        accent(self.extract_btn, "purple")
        self.extract_btn.hide()
        self.badge = QLabel()                             # a letöltés típusa, a gombokkal egy sorban, a Mégse előtt
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        actions.insertWidget(actions.indexOf(self.close_btn), self.badge)
        self._set_type("HTTP", (150, 188, 226), "#33485F")
        self.setToolTip("Jobb kattintás a további műveletekhez")
        lay.addLayout(actions)
        self.check = QLabel()
        self.check.setWordWrap(True)
        self.check.hide()
        lay.addWidget(self.check)
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_head()

    def _set_type(self, text, rgb, dark_ink):
        self.badge.setText(text)
        self.badge.setToolTip("A letöltés típusa")
        themed(self.badge, lambda: DownloadCard._badge_css(text) if uses_glass_tiles() else f"QLabel {{color:{'#FFFFFF' if on_dark() else dark_ink}; border:1px solid "
               f"rgba({rgb[0]},{rgb[1]},{rgb[2]},150); border-radius:7px; background:{glass_fill(rgb)}; font-size:12px;}}")

    @staticmethod
    def _badge_css(text):
        hue = {"Torrent": "179,110,32", "Videó": "121,87,177"}.get(text, "30,120,168")
        ink = "#ffffff" if on_dark() else "#061b2b"
        base = "20,40,58,145" if on_dark() else "235,248,255,90"
        return (f"QLabel {{color:{ink}; border:1px solid rgba(232,246,255,177);"
                f"border-radius:9px; background:qlineargradient("
                f"x1:0,y1:0,x2:0,y2:1,stop:0 rgba(248,249,255,85),stop:.32 rgba({hue},115),"
                f"stop:1 rgba({base})); font-size:12px; font-weight:600;}}")

    # --- a kártya maga a folyamatjelző
    def colors(self):
        return tuple(map(QColor, CARD_COLORS[self._tone][1 if on_dark() else 0]))

    def paint_flow(self, painter, shape):
        from .atviteli_uveg import enabled
        if enabled(self.flow.ctrl):
            d = self.item
            self.flow.paint(painter, shape, self.fill_width(), d.state == "running",
                            (d.done, self.bar.value()), getattr(d, "speed", None))
        else:
            self.flow.timer.stop()

    def fill_width(self) -> int:
        bar = self.bar
        if not bar.maximum():
            return 0
        width = round(self.width() * max(0, bar.value()) / bar.maximum())
        if 0 < bar.value() < bar.maximum() and self.width() > 1:
            return max(1, min(self.width() - 1, width))
        return width

    def paintEvent(self, event):
        if uses_glass_tiles():
            if not self.shine.isActive() and self._can_shine():
                self.shine.start()
            paint_card(self, on_dark())
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        track, fill = self.colors()
        painter.fillPath(shape, track)
        if self.fill_width() > 0:
            painter.setClipRect(0, 0, self.fill_width(), self.height())
            painter.fillPath(shape, fill)
            painter.setClipping(False)
        # Témaváltáskor az üveg animációja se rajzolja újra az egyszínű kártyát.
        self.flow.timer.stop()
        # a gombok üvege alatt egyszínű alap: ne látsszon át rajtuk a kitöltés széle
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#2b3038") if on_dark() else QColor("#ffffff"))
        for button in (self.extract_btn, self.pause_btn, self.folder_btn, self.badge, self.close_btn):
            if not button.isHidden():
                painter.drawRoundedRect(QRectF(button.geometry()).adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
        painter.end()
        super().paintEvent(event)                        # a keret

    def can_extract(self) -> bool:
        from .archivum import is_archive
        return isinstance(self.item, Download) and self.item.state == "done" and is_archive(self.item.path)

    def _fit_head(self):
        """Az állapot a név mellett, jobbra; keskeny kártyán alatta. Csak a kártya szélessége dönt, hogy letöltés
        közben, a változó számoktól ne ugráljon."""
        width, button = self.contentsRect().width() - (30 if uses_glass_tiles() else 22), self.close_btn.width()
        align = Qt.AlignmentFlag.AlignLeft if uses_glass_tiles() else Qt.AlignmentFlag.AlignRight
        self.detail.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
        one_row = not uses_glass_tiles() and width >= self.ONE_ROW * self.fontMetrics().averageCharWidth()
        if one_row != (self.head.indexOf(self.detail) >= 0):
            if one_row:
                self.layout().removeWidget(self.detail)
                self.head.insertWidget(1, self.detail)
            else:
                self.head.removeWidget(self.detail)
                self.layout().insertWidget(1, self.detail)
        roomy = width >= round(4.7 * button)                 # elfér-e a típus és a kis szöveg a gombok sorában
        if roomy != (self.actions.indexOf(self.badge) >= 0):
            if roomy:
                self.head.removeWidget(self.badge)
                self.layout().removeWidget(self.info)
                self.actions.insertWidget(0, self.info, 1)
                self.actions.insertWidget(self.actions.indexOf(self.close_btn), self.badge)
            else:
                self.actions.removeWidget(self.badge)
                self.head.addWidget(self.badge)
                self.actions.removeWidget(self.info)
                self.layout().insertWidget(self.layout().indexOf(self.actions), self.info)
        self.info.setVisible(roomy or bool(self.info.text()))
        self.badge.setFixedSize(button if roomy else self.badge.fontMetrics().horizontalAdvance(self.badge.text()) + 18,
                                self.close_btn.height() if roomy else 19)
        self.extract_btn.setVisible(self.can_extract() and width >= 6 * self.extract_btn.width())
        # a technikai adat mindig teljes: ha nem fér ki minden, csak a név rövidül
        name = min(self.title.sizeHint().width(), 48)
        self.detail.setMaximumWidth(max(40, width - name - 12) if one_row else 16777215)

    def refresh(self):
        d = self.item
        self.title.setText(getattr(d, "final_name", "") or d.name or name_from_url(d.url) or d.url)
        hint = "" if getattr(d, "needs_link", False) else url_tooltip(d.url)
        self.title.setToolTip(plain_html(self.title.text() + "\n" + hint))
        if d.state == "done":
            self.bar.setRange(0, 1000)
            self.bar.setValue(1000)
        elif d.total:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(1000 * min(d.done, d.total) / d.total))
        elif d.state == "running":
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(1000 if d.state == "done" else 0)
        self._progress_style(d.state == "done")
        size = human_size(d.done) + (f" / {human_size(d.total)}" if d.total else "")
        parts = [provider(d)] if d.state != "done" else []
        if d.state == "running":
            parts.append(f"Hátra {human_size(max(0, d.total - d.done))} / {human_size(d.total)}"
                         if d.total else f"Letöltve {human_size(d.done)}")
            if d.speed > 0:
                parts.append(f"{human_size(d.speed)}/s")
            eta = d.eta()
            if d.total and eta >= 0:
                parts.append(f"még {human_time(eta)}")
        elif d.state == "done":
            parts.append("✓ Kész")
            parts.append(f"Hátra 0 B / {human_size(d.total or d.done)}")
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
        if getattr(d, "scan_state", "") in security.SCAN_TEXT:
            parts.insert(0, security.SCAN_TEXT[d.scan_state])
        self.detail.setText("  ·  ".join(p for p in parts if p))
        self.detail.setToolTip(self.detail.text())
        done = d.state == "done"
        self.pause_btn.setEnabled((done and not security.blocked(d)) or (not done and d.state != "cancelled"))
        self.pause_btn.setText("Megnyitás" if done else "Szünet" if d.active
                               else "Újra" if d.state == "error" and not d.done else "Folytatás")
        if not done and getattr(d, "needs_link", False):
            self.pause_btn.setText("Új link")
        if done and getattr(d, "scan_state", "") == "error":
            self.pause_btn.setEnabled(True)
            self.pause_btn.setText("Új vizsgálat")
        self.folder_btn.setEnabled(bool(d.folder))
        share = self.bar.percentage()
        self.info.set_texts(*((f"{share}%  ·  ↓ Letöltve: {human_size(d.done)}", f"{share}%")
                              if d.total and not done and d.done else ("",)))
        self._fit_head()
        self._refresh_check()
        self.close_btn.setText("Törlés" if d.finished else "Mégse")
        self.close_btn.setToolTip("Törlés a listából (a fájl megmarad)" if d.finished
                                  else "A letöltés megszakítása")

    def _shine_frame(self):
        if not self._can_shine():
            self.shine.stop()
            return
        width = self.fill_width()
        previous = self.shine_phase
        self.shine_phase = (previous + self.shine.interval() / felulet.duration(2200)) % 1
        # A régi és az új fénysáv helyét rajzoljuk újra, nem a teljes kártyát.
        for phase in (previous, self.shine_phase):
            x, radius = shine_band(width, phase)
            self.update(x - radius - 1, 0, 2 * radius + 2, self.height())

    def _can_shine(self):
        from .atviteli_uveg import enabled
        return (not enabled(self.flow.ctrl) and self.isVisible() and not self.visibleRegion().isEmpty() and uses_glass_tiles()
                and self.item.state == "running"
                and self._tone == "blue" and 0 < self.fill_width() < self.width()
                and not felulet.quiet_motion())

    def _progress_style(self, done):
        warning = self.item.state in ("error", "waiting")
        tone = "green" if done else "orange" if warning else "blue"
        if not getattr(self, "_styled", False) or self._tone != tone:
            self._tone, self._styled = tone, True
            accent(self.folder_btn, "orange")
            accent(self.close_btn, "red")
            accent(self.pause_btn, "green" if done else "blue")
        self._fit_head()
        self.update()

    def _rename(self):
        item = self.item
        current = item.final_name or item.name or name_from_url(item.url)
        dialog = QInputDialog(self)
        dialog.setWindowTitle("Letöltés átnevezése")
        dialog.setLabelText(tr("A kész fájl neve:"))
        dialog.setTextValue(current)
        dress(dialog)
        _download_name_edit(dialog)
        size = dialog.sizeHint()                          # háromszoros szélesség: a hosszú fájlnevek is kiférjenek
        dialog.resize(min(3 * size.width(), self.screen().availableGeometry().width() * 9 // 10), size.height())
        accepted, text = dialog.exec(), dialog.textValue()
        dialog.deleteLater()
        if not accepted:
            return
        name = self.page.custom_name(text, current)
        if not name:
            return
        destination = os.path.join(item.folder, name)
        if (destination != item.path and
                (destination in item.mgr.reserved or os.path.lexists(destination)
                 or os.path.lexists(destination + ".part"))):
            QMessageBox.information(self, "Letöltés átnevezése", "Ez a név már foglalt. Válassz másikat.")
            return
        if not item.rename_on_completion(name):
            QMessageBox.information(self, "Letöltés átnevezése", "A letöltés időközben befejeződött.")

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
        self.check.setStyleSheet(f"color: {ink(color)};" if color else "color: palette(placeholder-text);")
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

    def _primary(self):
        if self.item.state == "done":
            self._open()
        else:
            self._toggle()

    def _new_link(self):
        from PyQt6.QtWidgets import QInputDialog
        url, ok = QInputDialog.getText(self, "Folytatás új linkkel",
                                       "Ugyanannak a fájlnak az új, közvetlen letöltési címe:")
        if ok and valid_url(url.strip()):
            self.item.replace_link(url.strip())
        elif ok:
            QMessageBox.warning(self, APP_NAME, "Érvényes HTTP- vagy HTTPS-címet adj meg.")

    def _toggle(self):
        d = self.item
        if getattr(d, "needs_link", False):
            self._new_link()
        elif d.active:
            d.pause()
        else:
            d.resume_()

    def _open(self):
        if security.blocked(self.item):
            if self.item.scan_state == "error" and getattr(self.page.ctrl, "scanner", None):
                self.page.ctrl.scanner.submit(self.item.path, self.item, manual=True)
            else:
                QMessageBox.warning(self, "ClamAV", security.SCAN_TEXT[self.item.scan_state])
            return
        if os.path.exists(self.item.path):
            open_file(self.item.path)
        else:
            QMessageBox.information(self, APP_NAME, "Ez a fájl már nincs meg ezen a helyen.")

    def _folder(self):
        """A Kapocs saját fájlkezelőjében, a fájl kijelölve; ha az nem megy, a Dolphinban."""
        path = self.item.path
        if not path or not os.path.exists(path):
            open_file(self.item.folder)
            return
        win = getattr(self.page.ctrl, "window", None) if self.page.ctrl is not None else None
        if win is not None and hasattr(win, "show_in_files") and win.show_in_files(path):
            return
        if not QProcess.startDetached("dolphin", ["--select", path]):
            open_file(os.path.dirname(path))

    def _menu_pos(self):
        """Egérrel az egérnél, billentyűvel a kártya végén nyílik a menü."""
        pos = getattr(self, "_ctx_pos", None)
        return pos if pos is not None else self.close_btn.mapToGlobal(QPoint(0, self.close_btn.height()))

    def contextMenuEvent(self, e):
        """Jobb kattintás a kártyán: a további letöltési műveletek."""
        if self.item.state == "cancelled":
            return
        self._ctx_pos = e.globalPos()
        try:
            self._menu()
        finally:
            self._ctx_pos = None

    def _menu(self):
        if security.blocked(self.item):
            QMessageBox.warning(self, "ClamAV", security.SCAN_TEXT[self.item.scan_state])
            return
        m = QMenu(self)
        p = self.item.path
        ctrl = self.page.ctrl
        if self.item.state == "done" and is_torrent_file(p):
            m.addAction(lucide_icon("download", "#5D6166"), "Letöltés torrentként…",
                        lambda: self.page.add_torrent(p))
            m.addSeparator()
        if isinstance(self.item, Download) and not self.item.finished:
            m.addAction("Átnevezés…", self._rename)
        if self.can_extract():
            m.addAction("Kibontás saját mappába", lambda: self.page.extract(self.item))
        m.addAction("Ellenőrzőösszeg (SHA256) megadása…", self._ask_checksum)
        if self.item.checksum and self.item.state == "done":
            m.addAction("Ellenőrzés újra", lambda: self.page.mgr.verify(self.item))
        m.addSeparator()
        if ctrl is not None and self.item.state == "done" and not security.blocked(self.item) and os.path.exists(p):
            m.addAction("Küldés közeli eszközre…", lambda: ctrl.handle_command("send-nearby", [p]))
            m.addAction("Küldés távolra (kóddal)", lambda: ctrl.handle_command("send-remote", [p]))
            m.addSeparator()
        if isinstance(self.item, Download) and self.item.state == "error":
            m.addAction("Folytatás új linkkel…", self._new_link)
        page = getattr(self.item, "page", "")
        if page and self.item.state != "done":
            m.addAction(lucide_icon("globe", "#5D6166"), "Fájltárhely-oldal megnyitása",
                        lambda: self.page.open_hoster(page))
            m.addSeparator()
        if not getattr(self.item, "needs_link", False):
            m.addAction("Link másolása", lambda: QApplication.clipboard().setText(page or self.item.url))
        m.exec(self._menu_pos())

    def _close(self):
        d = self.item
        if d.finished:
            self.page.mgr.remove(d)
            return
        if d.done and not confirm(self, f"Megszakítod a letöltést?\n{d.name}\n\n"
                                        "A már letöltött rész törlődik."):
            return
        self.page.mgr.remove(d)


TORRENT_COLOR = "#F59E0B"                 # a torrent kártya folyamatjelzője: borostyán
SEED_COLOR = "#1E8449"


class TorrentCard(DownloadCard):
    """Egy torrent a Letöltések között: seedek/peerek, le- és feltöltési sebesség, arány, Fájlok gomb."""

    def __init__(self, page, item):
        self._ready = False
        super().__init__(page, item)
        self.info.setToolTip("Feltöltő: a teljes torrent megvan neki. Letöltő: még tölti.\n"
                             "Csatlakozott / a hálózaton ismert partnerek, aztán ennyit töltöttél le és fel.\n"
                             "Szűk helyen rövidítve: Partner: feltöltők/letöltők.")
        self._set_type("Torrent", (240, 190, 110), "#6B4300")
        self._ready = True
        self.refresh()

    def refresh(self):
        if not getattr(self, "_ready", False):
            return
        d = self.item
        cfg = seed_settings()
        self.title.setText(d.name)
        self.title.setToolTip(short_path(d.path) if d.path else "")
        running = d.state == "running"
        if running and d.phase == "metadata":
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            frac = 1.0 if d.complete else (d.done / d.total if d.total else 0.0)
            if running and d.phase == "checking":
                frac = getattr(d, "progress_check", 0.0)
            self.bar.setValue(int(1000 * max(0.0, min(1.0, frac))))
        self._progress_style(d.complete)
        size = human_size(d.done) + (f" / {human_size(d.total)}" if d.total else "")
        parts = []
        if running and d.phase == "metadata":
            parts += [tr("Adatok lekérése a hálózatról…"), tr("Kapcsolódás")]
        elif running and d.phase == "checking":
            parts += [tr(f"Ellenőrzés… {int(100 * getattr(d, 'progress_check', 0.0))}%")]
        elif running:
            pct = int(100 * d.done / d.total) if d.total else 0
            parts += [f"{pct}%", size, f"↓ {human_size(d.speed)}/s", f"↑ {human_size(d.up_speed)}/s"]
            eta = d.eta()
            if eta >= 0:
                parts.append(clock_time(eta))

        elif d.state == "seeding":
            parts += [{"wait": tr("Kész, jelentkezik a trackernél…"),
                       "error": tr("Kész, de a tracker nem fogadja")}.get(d.tracker, tr("Kész, feltölt")), human_size(d.total), f"↑ {human_size(d.up_speed)}/s"]
            if cfg["mode"] == "ratio":
                parts.append(tr(f"arány {fmt_ratio(d.ratio)}") + (f" / {fmt_ratio(cfg['ratio'])}" if cfg["ratio"] else ""))
                left = seed_left(cfg, d.ratio, d.seeded, d.total, d.up_speed)
                if left >= 0:
                    parts.append(f"a feltöltés még kb. {clock_time(left)}")
            else:
                parts += [tr(f"arány {fmt_ratio(d.ratio)}"), tr("feltölt, amíg a Kapocs fut")]
        elif d.state == "done":
            parts += [human_size(d.total), short_path(d.folder)]
            if d.ended:
                parts.append(datetime.fromtimestamp(d.ended).strftime("%m.%d. %H:%M"))
            if d.uploaded:
                parts.append(f"arány {fmt_ratio(d.ratio or (d.uploaded / d.total if d.total else 0))}")
        elif d.state == "seed_wait":
            parts += [tr("Kész · Várakozás visszaosztásra"), human_size(d.total)]
        elif d.state == "queued":
            parts += [tr("Sorban áll"), size]
        elif d.state == "paused":
            parts += [tr("Szüneteltetve"), size]
        elif d.state == "error":
            parts.append(d.error or "Hiba")
        elif d.state == "cancelled":
            parts.append("Megszakítva")
        if getattr(d, "scan_state", "") in security.SCAN_TEXT:
            parts.insert(0, security.SCAN_TEXT[d.scan_state])
        self.detail.setText("  ·  ".join(p for p in parts if p))
        answer = {"ok": "A tracker elfogadta a jelentkezést.", "wait": "A tracker még nem válaszolt.",
                  "error": "A tracker válasza: " + (d.tracker_text or tr("nem érhető el"))}.get(d.tracker, "")
        self.detail.setToolTip(html.escape(self.detail.text()) + (f"<br>{html.escape(answer)}" if answer else ""))
        self.pause_btn.setEnabled(d.state != "cancelled" and not (d.state == "done" and security.blocked(d)))
        known = [f"{now}" + (f" / {swarm}" if swarm > now else "")
                 for now, swarm in ((d.seeds, d.swarm_seeds), (d.peers, d.swarm_peers))]
        self.info.set_texts(f"Feltöltők: {known[0]}  ·  Letöltők: {known[1]}  ·  ↓ Letöltve: {human_size(d.done)}  ·  "
                            f"↑ Feltöltve: {human_size(d.uploaded)}",
                            f"Partner: {d.seeds}/{d.peers} · ↓ {human_size(d.done)} · ↑ {human_size(d.uploaded)}"
                            + {"ok": " · Tracker: rendben", "wait": " · Tracker: vár",
                               "error": f" · Tracker: {(d.tracker_text or 'nem érhető el')[:60]}"}.get(d.tracker, ""),
                            f"Partner: {d.seeds}/{d.peers}")
        self._fit_head()
        self.pause_btn.setText({"queued": "Szünet", "seed_wait": "Leállítás", "running": "Szünet", "seeding": "Leállítás", "done": "Megnyitás",
                                "error": "Újra"}.get(d.state, "Folytatás"))
        self.pause_btn.setToolTip("Feltöltés leállítása" if d.state == "seeding" else "")
        self.folder_btn.setEnabled(d.complete or bool(d.done))
        self.check.hide()
        stop = d.finished or d.complete
        self.close_btn.setText("Törlés" if stop else "Mégse")
        self.close_btn.setToolTip("Levétel a listáról (a letöltött fájlok megmaradnak)" if stop
                                  else "A torrent megszakítása (a félkész fájlok törlődnek)")

    def _toggle(self):
        d = self.item
        if d.state in ("seeding", "seed_wait"):
            d.stop_seeding()
        elif d.state in ("running", "queued"):
            d.pause()
        else:
            d.resume_()

    def _menu(self):
        m = QMenu(self)
        d, ctrl = self.item, self.page.ctrl
        if d.complete:
            m.addAction("Megnyitás", self._open)
        if d.handle is not None and d.tracker:
            m.addAction("Jelentkezés a trackernél most", d.announce)
        if d.url:
            m.addAction("Magnet link másolása", lambda: QApplication.clipboard().setText(d.url))
        if d.has_meta and d.num_files > 1 and d.state in ("running", "paused"):
            m.addAction("Fájlok kiválasztása…", lambda: self.page.choose_files(d, initial=False))
        if ctrl is not None and d.complete and not security.blocked(d) and os.path.exists(d.path):
            m.addSeparator()
            m.addAction("Küldés közeli eszközre…", lambda: ctrl.handle_command("send-nearby", [d.path]))
            m.addAction("Küldés távolra (kóddal)", lambda: ctrl.handle_command("send-remote", [d.path]))
        m.exec(self._menu_pos())

    def _close(self):
        d = self.item
        if d.finished or d.complete:
            self.page.mgr.remove(d)
            return
        if d.done and not confirm(self, f"Megszakítod a torrentet?\n{d.name}\n\n"
                                        "A már letöltött rész törlődik."):
            return
        self.page.mgr.remove(d)


VIDEO_COLOR = "#E11D48"                   # a videó kártya címkéje: piros


class VideoCard(DownloadCard):
    """Egy videó a Letöltések között: MP4 videó / MP3 hang címkével."""

    def __init__(self, page, item):
        self._ready = False
        super().__init__(page, item)
        self._set_type(item.label, (240, 150, 175), "#8A1238")
        self._ready = True
        self.refresh()

    def refresh(self):
        if not getattr(self, "_ready", False):
            return
        super().refresh()
        d = self.item
        self.title.setText(d.name or "Videó")
        self.title.setToolTip(plain_html(self.title.text() + "\n" + url_tooltip(d.url)))
        if d.state == "running" and d.note:                   # átalakítás: nincs mit mérni
            self.bar.setRange(0, 0)
            self.info.set_texts("")
            self.update()
        self.check.hide()

    def _menu(self):
        m = QMenu(self)
        p = self.item.path
        ctrl = self.page.ctrl
        if ctrl is not None and self.item.state == "done" and not security.blocked(self.item) and os.path.exists(p):
            m.addAction("Küldés közeli eszközre…", lambda: ctrl.handle_command("send-nearby", [p]))
            m.addAction("Küldés távolra (kóddal)", lambda: ctrl.handle_command("send-remote", [p]))
            m.addSeparator()
        m.addAction("Megnyitás a böngészőben", lambda: QDesktopServices.openUrl(QUrl(self.item.url)))
        m.addAction("Link másolása", lambda: QApplication.clipboard().setText(self.item.url))
        m.exec(self._menu_pos())

    def _close(self):
        d = self.item
        if d.finished:
            self.page.mgr.remove(d)
            return
        if d.done and not confirm(self, f"Megszakítod a letöltést?\n{d.name or d.url}\n\n"
                                        "A már letöltött rész törlődik."):
            return
        self.page.mgr.remove(d)


class TorrentFilesDialog(QDialog):
    """Melyik fájlok kellenek a torrentből (pipák, méret, a kiválasztott összeg és a szabad hely)."""

    def __init__(self, parent, name: str, files: list, folder: str, priorities=None, initial=True):
        super().__init__(parent)
        self.setWindowTitle("Fájlok kiválasztása")
        self.files = files
        self.folder = folder
        lay = QVBoxLayout(self)
        head = QLabel(f"<b>{_html_escape(name)}</b><br>Melyik fájlok kellenek? "
                      f"Ide kerülnek: {_html_escape(short_path(folder))}")
        head.setWordWrap(True)
        lay.addWidget(head)
        tools = QHBoxLayout()
        b_all = QPushButton("Mind")
        b_all.clicked.connect(lambda: self._set_all(True))
        b_none = QPushButton("Egyik sem")
        b_none.clicked.connect(lambda: self._set_all(False))
        tools.addWidget(b_all)
        tools.addWidget(b_none)
        tools.addStretch(1)
        lay.addLayout(tools)
        self.list = QListWidget()
        self.list.setMinimumSize(520, 280)
        for i, path, size in files:
            it = QListWidgetItem(f"{path}    ({human_size(size)})")
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            on = priorities[i] > 0 if priorities and i < len(priorities) else True
            it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            it.setData(Qt.ItemDataRole.UserRole, size)
            self.list.addItem(it)
        self.list.itemChanged.connect(lambda *_: self._update())
        lay.addWidget(self.list, 1)
        self.sum = QLabel()
        self.sum.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.sum)
        bb = QDialogButtonBox()
        self.ok = bb.addButton("Letöltés" if initial else "Mentés", QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton("Mégse", QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._update()

    def _set_all(self, on: bool):
        for r in range(self.list.count()):
            self.list.item(r).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def priorities(self) -> dict:
        """{a fájl sorszáma a torrentben: prioritás}"""
        return {self.files[r][0]: (PRIO_NORMAL if self.list.item(r).checkState() == Qt.CheckState.Checked
                                   else PRIO_SKIP) for r in range(self.list.count())}

    def _update(self):
        chosen = sum(self.list.item(r).data(Qt.ItemDataRole.UserRole) for r in range(self.list.count())
                     if self.list.item(r).checkState() == Qt.CheckState.Checked)
        try:
            free = _shutil_free(self.folder)
        except OSError:
            free = -1
        text = f"Kiválasztva: {human_size(chosen)}"
        if free >= 0:
            text += tr(f"  ·  szabad hely: {human_size(free)}")
            if chosen > free:
                text += "  ·  ⚠ nem fér el!"
        self.sum.setText(text)
        self.ok.setEnabled(chosen > 0)


def _html_escape(s: str) -> str:
    return html.escape(str(s or ""))


def _shutil_free(folder: str) -> int:
    import shutil as _sh
    return _sh.disk_usage(folder).free


def moving(item) -> bool:
    """Tölt-e le vagy fel épp most."""
    return item.state == "running" or getattr(item, "up_speed", 0) > 0


class DownloadsPage(QWidget):
    def __init__(self, ctrl, mgr: DownloadManager, parent=None):
        super().__init__(parent)
        self.ctrl, self.mgr = ctrl, mgr
        self.cards_by_id = {}
        self._extract_ops, self._extracting = None, None
        self._extract_error, self._extract_locked = "", (False, False)
        self.selected_status = None
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        self.setObjectName("downloads")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # üveg hatásnál az oldalnak nincs saját háttere: ugyanaz látszik mögötte, mint a Kezdőlap mögött
        themed(self, lambda: base_style() + translate(
            ("QWidget#downloads {background:transparent;}" if _GLASS["on"] else
             "QWidget#downloads {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,"
             "stop:0 #e9eff8,stop:0.6 #e2edf5,stop:1 #e4eaf5);}")
            + "QSpinBox {background:white;color:#243452;border:1px solid #bccbdc;border-radius:4px;padding:3px;}"))
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(7)
        header = QHBoxLayout()
        header.addWidget(QLabel("<b style='font-size:19px'>Letöltések</b>  <span style='color:#5078cb'>●</span>"), 1)
        self.total_label = QLabel()
        header.addWidget(self.total_label)
        self.card_glass = CardGlass(self, getattr(ctrl, "settings", None) or QSettings(APP_ID, APP_ID))
        self.glass_toggle = QPushButton("Kártyák", self)
        self.glass_toggle.setToolTip("Az üveg színe, fedése és homályosítása")
        self.glass_toggle.setCheckable(True)
        self.glass_toggle.toggled.connect(self.card_glass.setVisible)
        self.glass_toggle.setVisible(uses_glass_tiles())
        header.addWidget(self.glass_toggle)
        lay.addLayout(header)
        lay.addWidget(self.card_glass)
        self.input_panels = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        lay.addLayout(self.input_panels)
        link_panel = QFrame()
        panel(link_panel, "#f4f8fc")
        link_layout = QVBoxLayout(link_panel)
        link_layout.addWidget(QLabel("Letöltés linkből"))
        row = QHBoxLayout()
        self.link = QLineEdit()
        self.link.setPlaceholderText("Link vagy magnet link (https://… / magnet:?…) – "
                                     "vagy húzd ide a böngészőből (.torrent fájlt is)")
        self.link.returnPressed.connect(self._add_link)
        row.addWidget(self.link, 1)
        tb = QPushButton(".torrent megnyitása…")
        tb.setToolTip("Egy .torrent fájl letöltése: előbb megkérdezem, hova kerüljön")
        tb.clicked.connect(self._open_torrent_file)
        row.addWidget(tb)
        b = QPushButton("Letöltés")
        b.clicked.connect(self._add_link)
        row.addWidget(b)
        link_layout.addLayout(row)
        self.input_panels.addWidget(link_panel, 1)

        # külön sor a videóknak: MP4 videó vagy MP3 hang, egy kattintással
        video_panel = QFrame()
        panel(video_panel, "#f4f8fc")
        video_layout = QVBoxLayout(video_panel)
        video_layout.addWidget(QLabel("Videó letöltése"))
        vrow = QHBoxLayout()
        self.video_link = QLineEdit()
        self.video_link.setPlaceholderText("Videólink (YouTube, Vimeo, TikTok vagy más, a yt-dlp által támogatott oldal)")
        self.video_link.returnPressed.connect(lambda: self._add_video_link("mp4"))
        vrow.addWidget(self.video_link, 1)
        self.mp4_btn = QPushButton("MP4 videó")
        self.mp4_btn.setToolTip("A videó letöltése MP4 fájlként (kép és hang)")
        self.mp4_btn.clicked.connect(lambda: self._add_video_link("mp4"))
        vrow.addWidget(self.mp4_btn)
        self.mp3_btn = QPushButton("MP3 hang")
        self.mp3_btn.setToolTip("Csak a hang letöltése MP3 fájlként (pl. zene)")
        self.mp3_btn.clicked.connect(lambda: self._add_video_link("mp3"))
        vrow.addWidget(self.mp3_btn)
        for button, color in ((tb, "purple"), (b, "blue"), (self.mp4_btn, "blue"), (self.mp3_btn, "navy")):
            accent(button, color)
        for layout in (link_layout, video_layout):
            layout.setContentsMargins(7, 5, 7, 6)
            layout.setSpacing(4)
        video_layout.addLayout(vrow)
        self.input_panels.addWidget(video_panel, 1)

        self.overview = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        lay.insertLayout(1, self.overview)
        graph_card = QFrame()
        panel(graph_card, "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #f4f8fc,stop:1 #d5e4f2)")
        graph_layout = QVBoxLayout(graph_card)
        graph_layout.setContentsMargins(8, 6, 8, 4)
        graph_head = QHBoxLayout()
        graph_head.addWidget(QLabel("<b>Letöltési sebesség</b>"))
        self.summary = QLabel()
        self.summary.setStyleSheet("background:#3f74ad; color:white; border-radius:4px; padding:2px 6px;")
        graph_head.addWidget(self.summary)
        graph_head.addStretch()
        self.peak = QLabel()
        graph_head.addWidget(self.peak)
        graph_layout.addLayout(graph_head)
        self.chart = DownloadSpeedChart()
        graph_card.setToolTip("Piros: letöltés · Türkiz: torrentfeltöltés")
        graph_layout.addWidget(self.chart, 1)
        self.overview.addWidget(graph_card, 1)
        self.stats = DownloadStatistics(self._filter_downloads)
        self.overview.addWidget(self.stats, 1)
        for row in (self.overview, self.input_panels):    # a rés egy vonalban legyen a letöltések két oszlopa közöttivel
            row.setSpacing(8)

        panel(self.stats, "#f4f8fc")
        self.clear_btn = QPushButton("✓ Kész letöltések levétele a listáról")
        self.clear_btn.clicked.connect(mgr.clear_finished)
        self.tools = DownloadTools(self)
        lay.addWidget(self.tools)
        self.cards = DownloadGrid()
        lay.addWidget(self.cards, 1)
        self.empty = QLabel("Még nincs letöltés.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.empty, 1)

        for item in reversed(mgr.items):
            self._added(item)
        mgr.added.connect(self._added)
        mgr.torrent_files.connect(lambda item: self.choose_files(item, initial=True))
        mgr.removed.connect(self._removed)
        mgr.item_changed.connect(self._changed)
        self._update_summary()
        self.speed_timer = QTimer(self, interval=1000)
        self.speed_timer.timeout.connect(self._speed_step)
        self._sample_speed()

    def _needed_width(self, side_by_side: bool) -> int:
        return folded_width(self.layout(), (self.overview, self.input_panels), side_by_side)

    def minimumSizeHint(self):
        """Mindig a keskeny elrendezés szélessége: különben a széles ablakot nem lehetne fél képernyőre
        húzni (az ablakkezelő 50/50-es osztásnál a másik ablak alá csúsztatná)."""
        size = super().minimumSizeHint()
        size.setWidth(self._needed_width(side_by_side=False))
        return size

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.stats.fit((event.size().width() - 32) // 2)
        wide = event.size().width() >= max(1080, self._needed_width(side_by_side=True))
        direction = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        self.input_panels.setDirection(direction)
        self.overview.setDirection(direction)
        self._update_summary()

    def _filter_downloads(self, status):
        self.selected_status = status
        self._update_summary()

    def showEvent(self, event):
        super().showEvent(event)
        self.pace()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.pace()

    def _speed_step(self):
        self._sample_speed()
        self.pace(sample=False)

    def pace(self, *_, sample=True):
        """Forgalomnál, és amíg a kirajzolt csúcs ki nem fut a grafikonból, másodpercenként mér. Nyugalomban csak az
        időtengely halad, ritkán; rejtett oldalnál semmi."""
        busy, seen = any(moving(d) for d in self.mgr.items), on_screen(self)
        if not busy and not seen:
            self.speed_timer.stop()
            return
        pace = 1000 if busy or self.chart.busy() else 10000
        if not self.speed_timer.isActive() or self.speed_timer.interval() != pace:
            if sample:
                self._sample_speed()
            self.speed_timer.start(pace)

    def _sample_speed(self):
        speed = sum(d.speed for d in self.mgr.running())
        self.chart.add_sample(speed, sum(getattr(d, "up_speed", 0) for d in self.mgr.items))
        self.peak.setText(f"Csúcs: {max(s for _, s in self.chart.samples)*8/1e6:.2f} Mbps")
        active = len(self.mgr.running())
        self.total_label.setText(f"{active} aktív letöltés  ·  {human_size(speed)}/s")
        self.summary.setText(human_size(speed) + "/s")

    def _ask_name(self, url: str):
        """Megkérdezi, milyen néven mentse. None: mégse; "": a szerver/link szerinti automatikus név."""
        guess = download_name(url)
        dialog = QInputDialog(self)
        dialog.setWindowTitle("Letöltés neve")
        dialog.setLabelText(tr("Milyen néven mentsem? A változatlan nevet a szerver pontosíthatja."))
        dialog.setTextValue(guess)
        dialog.setOkButtonText("Letöltés")
        dialog.setCancelButtonText("Mégse")
        dialog.resize(510, dialog.sizeHint().height())
        edit = _download_name_edit(dialog)
        reply = None
        if _opaque_name(guess) or not os.path.splitext(guess)[1] or guess.lower().endswith((".php", ".asp", ".aspx")):
            dialog.setLabelText(tr("Fájlnév lekérése a szervertől… Közben saját nevet is megadhatsz."))
            manager = QNetworkAccessManager(dialog)
            request = QNetworkRequest(QUrl(url))
            request.setTransferTimeout(5000)
            reply = manager.head(request)

            def received():
                nonlocal guess
                if reply.error() == QNetworkReply.NetworkError.NoError:
                    candidate = _response_name(reply, url)
                    if candidate and candidate != "Letöltés":
                        guess = candidate
                        if not edit.isModified():
                            dialog.setTextValue(guess)
                            _select_download_name(edit)
                dialog.setLabelText(tr("Milyen néven mentsem? A változatlan nevet a szerver pontosíthatja."))

            reply.finished.connect(received)
        accepted = dialog.exec()
        if reply is not None and reply.isRunning():
            reply.finished.disconnect(received)
            reply.abort()
        text = dialog.textValue()
        dialog.deleteLater()
        return self.custom_name(text, guess) if accepted else None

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

    # --- kibontás a kártyáról
    def extract(self, item, password=None):
        if security.blocked(item):
            return
        from .archivum import is_archive
        from .fajlkezelo import FileOps
        if self._extracting is not None:
            QMessageBox.information(self, APP_NAME, "Előbb az előző kibontás fejeződjön be.")
            return
        if not is_archive(item.path):
            QMessageBox.information(self, APP_NAME, "Ez a fájl már nincs meg ezen a helyen.")
            return
        if self._extract_ops is None:
            self._extract_ops = ops = FileOps(self)
            ops.sig_percent.connect(lambda pct: self._extract_label(f"{pct}%"))
            ops.sig_progress.connect(self._extract_note)
            ops.sig_password.connect(lambda _a, _f, _own, wrong: setattr(self, "_extract_locked", (True, wrong)))
            ops.sig_done.connect(self._extract_done)
        self._extracting, self._extract_error, self._extract_locked = item, "", (False, False)
        self._extract_label("Kibontás…")
        self._extract_ops.extract([item.path], os.path.dirname(item.path), True, password)

    def _extract_label(self, text):
        card = self.cards_by_id.get(self._extracting.id) if self._extracting is not None else None
        if card is not None:
            card.extract_btn.setText(text or "Kibontás")
            card.extract_btn.setEnabled(not text)

    def _extract_note(self, text):
        if text.startswith("⚠"):
            self._extract_error = text[1:].strip()

    def _extract_done(self, _text):
        self._extract_label("")
        item, self._extracting = self._extracting, None
        if item is None:
            return
        name = os.path.basename(item.path)
        locked, wrong = self._extract_locked
        if locked:
            password, ok = QInputDialog.getText(
                self, "Jelszavas archívum", "Hibás jelszó. Próbáld újra:" if wrong else
                f"A(z) „{name}” jelszóval védett.\nAdd meg a jelszót:", QLineEdit.EchoMode.Password)
            if ok and password:
                self.extract(item, password)
        elif self._extract_error:
            QMessageBox.warning(self, APP_NAME, f"A kibontás nem sikerült.\n\n{self._extract_error}")
        elif self.ctrl is not None:
            self.ctrl.notify("Kibontás kész", f"{name}: a tartalma az archívum melletti mappában van.")

    # --- torrent
    def _open_torrent_file(self):
        path, _f = QFileDialog.getOpenFileName(self, tr("Torrent fájl megnyitása"), save_dir(),
                                               tr("Torrent fájlok (*.torrent)"))
        if path:
            self.add_torrent(path)

    def ask_torrent_folder(self, name: str) -> str:
        """Hova töltse le? Mappaválasztó (új mappa is létrehozható); "": mégse."""
        st = QSettings(APP_ID, APP_ID)
        start = type_folder("Torrent") or str(st.value(FOLDER_KEY, "") or "")
        if not os.path.isdir(start):
            start = save_dir()
        title = f"Hova töltsem le? – {name}" if name else "Hova töltsem le a torrentet?"
        folder = QFileDialog.getExistingDirectory(self, title, start)
        if folder:
            st.setValue(FOLDER_KEY, folder)
        return folder

    def add_torrent(self, source: str):
        """Magnet link vagy .torrent: előbb a mappa, aztán (több fájlnál) a fájlok, majd indul."""
        source = str(source or "").strip()
        from .osszetevok import ensure
        if not ensure(self, ("libtorrent-rasterbar",), torrent_available):
            return None
        name, files, count = "", [], 0
        if is_torrent_file(source):
            try:
                ti = lt.torrent_info(source)
            except RuntimeError as e:
                QMessageBox.information(self, APP_NAME, f"Ez nem érvényes .torrent fájl:\n{e}")
                return None
            name, files, count = ti.name(), files_of(ti), file_count(ti)
        elif is_magnet(source):
            name = magnet_name(source)
        else:
            QMessageBox.information(self, APP_NAME, "Ez se nem magnet link, se nem .torrent fájl.")
            return None
        folder = self.ask_torrent_folder(name)
        if not folder:
            return None
        prios = None
        if len(files) > 1:
            dlg = TorrentFilesDialog(self, name, files, folder)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return None
            prios = full_priorities(count, dlg.priorities())
        try:
            item = self.mgr.add_torrent(source, folder, prios)
        except ValueError as e:
            QMessageBox.information(self, APP_NAME, str(e))
            return None
        self.link.clear()
        return item

    def choose_files(self, item, initial: bool):
        """Fájlválasztó: magnetnél, amint megjött a fájllista (addig a torrent áll), vagy a Fájlok gombbal."""
        files = item.files()
        if not files:
            return
        if initial and self.ctrl is not None:
            self.ctrl.show_window(self.ctrl.window.downloads_index)
        dlg = TorrentFilesDialog(self, item.name, files, item.folder,
                                 item.priorities if item.files_chosen else None, initial=initial)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            item.set_files(dlg.priorities())
        elif initial:
            self.mgr.remove(item)                         # nem kell: a félkész rész törlődik

    def _add_link(self, url=None):
        url = (url if isinstance(url, str) else self.link.text()).strip()
        if not url:
            return
        if is_magnet(url):
            self.add_torrent(url)
            return
        if is_video_url(url):                          # a fenti mezőbe tett Videólink: rákérdez
            if self.add_video(url) is not None:
                self.link.clear()
            return
        if not valid_url(url):
            QMessageBox.information(self, APP_NAME, "Csak http:// vagy https:// link tölthető le.")
            return
        if self.open_hoster(url):                      # Rapidgator és társai: a saját kis ablakában
            self.link.clear()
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

    # --- fájltárhelyek (egyszer használatos link: captcha után a böngészőmotor tölti le)
    def open_hoster(self, url: str) -> bool:
        from .fajltarhely import is_hoster_url, open_hoster_window
        if not is_hoster_url(url):
            return False
        open_hoster_window(self.mgr, url, parent=None)
        return True

    # --- Videó
    def ask_video_format(self):
        """MP4 videó vagy MP3 hang? None: mégse."""
        box = QMessageBox(self)
        box.setWindowTitle("Videó letöltése")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("Mit töltsek le?")
        box.setInformativeText("A fájl a Letöltések mappába kerül. Csak olyan videót tölts le, amihez "
                               "jogod van (pl. a sajátod, vagy a feltöltő engedi).")
        mp4 = box.addButton("MP4 videó", QMessageBox.ButtonRole.AcceptRole)
        mp3 = box.addButton("MP3 hang", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(mp4)
        box.exec()
        return {mp4: "mp4", mp3: "mp3"}.get(box.clickedButton())

    def _add_video_link(self, fmt: str):
        url = self.video_link.text().strip()
        if not url:
            return
        if not valid_video_link(url):
            QMessageBox.information(self, APP_NAME, "Adj meg egy érvényes HTTP- vagy HTTPS-videólinket.\n(Más letöltéshez "
                                    "használd a fenti mezőt.)")
            return
        if self.add_video(url, fmt) is not None:
            self.video_link.clear()

    def add_video(self, url: str, fmt: str = ""):
        from .osszetevok import ensure
        if not ensure(self, ("yt-dlp", "ffmpeg"), video_available):
            return None
        fmt = fmt or self.ask_video_format()
        if not fmt:
            return None
        try:
            item = self.mgr.add_video(url, fmt)
        except ValueError as e:
            QMessageBox.information(self, APP_NAME, str(e))
            return None
        return item

    def _added(self, item):
        kind = getattr(item, "kind", "")
        card = {"torrent": TorrentCard, "video": VideoCard}.get(kind, DownloadCard)(self, item)
        self.cards_by_id[item.id] = card
        card.setParent(self.cards.widget())
        self._update_summary()

    def _removed(self, item):
        card = self.cards_by_id.pop(item.id, None)
        if card is not None and not sip.isdeleted(card):
            card.hide()
            card.deleteLater()
        self._update_summary()

    def _changed(self, item):
        card = self.cards_by_id.get(item.id)
        if card is not None and not sip.isdeleted(card):
            card.refresh()
        self._update_summary()
        if moving(item) and not (self.speed_timer.isActive() and self.speed_timer.interval() == 1000):
            self.pace()

    def _update_summary(self):
        items = self.mgr.items
        kind = self.tools.kind
        if kind == "HTTP":
            filtered = [d for d in items if isinstance(d, Download)]
        else:
            filtered = [d for d in items if kind == "Összes" or category(d) == kind]
        self.stats.refresh(filtered, self.selected_status)
        self.tools.refresh()
        shown = []
        allowed = {d.id for d in filtered}
        for card in reversed(list(self.cards_by_id.values())):
            item = card.item
            match = item.id in allowed and (self.selected_status is None or (
                item.state != "cancelled" and download_status(item) == self.selected_status))
            if match:
                shown.append(card)
            else:
                card.hide()
        self.cards.arrange(shown, 2 if self.width() >= 980 else 1)
        visible = len(shown)
        self.empty.setText("Még nincs letöltés." if not items else "Nincs a szűrésnek megfelelő letöltés.")
        self.empty.setVisible(visible == 0)
        self.cards.setVisible(visible > 0)
        self.clear_btn.setEnabled(any(d.state == "done" for d in items))

    # --- link ráhúzása a böngészőből
    @staticmethod
    def _web_urls(md):
        """A ráhúzott linkek: http(s), magnet, és a gépen lévő .torrent fájlok."""
        if md is None:
            return []
        urls = []
        if md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    if is_torrent_file(u.toLocalFile()):
                        urls.append(u.toLocalFile())
                else:
                    urls.append(u.toString())
        if not urls and md.hasText():
            urls = md.text().split()
        return [u for u in urls if valid_url(u) or is_magnet(u) or is_torrent_file(u)]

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
                if is_torrent_file(u):
                    self.add_torrent(u)
                else:
                    self._add_link(u)


__all__ = [n for n in list(globals()) if not n.startswith("__")]
