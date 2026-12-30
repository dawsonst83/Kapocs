"""Ismert adathalász webhelyek listái a webkártyához.

Két nyilvános lista kerül a gépre, és a megnyitott címet a Kapocs helyben veti össze velük: a meglátogatott oldalakról
semmi nem megy ki. A lemezen és a memóriában csak a nevek 8 bájtos lenyomatai vannak rendezve (fél millió név kb. 4 MB).
A frissítés háttérszálon fut, és szándékosan nem küld Qt-jelzést: kilépéskor sincs mire várni.
"""
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.request
from array import array
from bisect import bisect_left
from hashlib import blake2b
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, QUrl

from .biztonsag import atomic, event
from .common import APP_NAME, APP_VERSION, DATA_DIR
from .nyelv import tr

KEY = "security/phishing_lists"
FOLDER = Path(DATA_DIR) / "adathalasz"
HOUR = 3600
# kulcs: (név, cím, ennyi óránként). A Phishing.Database kiszolgálója a gyakori lekérést kitiltja.
SOURCES = {
    "cert": ("CERT Polska", "https://hole.cert.pl/domains/v2/domains.txt", 6),
    "pdb": ("Phishing.Database", "https://phish.co.za/latest/phishing-domains-ACTIVE.txt", 24),
}
MAX_BYTES = 64 * 1024 * 1024
LEAST_NAMES = 1000                       # ennél rövidebb válasz hibaoldal vagy csonka fájl
STALE = 30 * 24 * HOUR                   # ennél régebbi lista már sok megszűnt vagy megtisztított webhelyet tiltana
_NAME = re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)+")
_IP = re.compile(r"[0-9.]+")
# Közös szolgáltatások, ahol bárkinek lehet oldala: a teljes webhelyet egy-egy csaló miatt sem tiltjuk (a sites.google.com
# valóban szerepel az egyik listán). A külön aldomainen futó csaló oldalak (valami.weebly.com) ettől még tiltottak.
SHARED = frozenset("""
google.com www.google.com accounts.google.com sites.google.com docs.google.com drive.google.com forms.gle goo.gl
storage.googleapis.com googleapis.com googleusercontent.com appspot.com web.app firebaseapp.com blogspot.com youtube.com
www.youtube.com facebook.com www.facebook.com messenger.com www.messenger.com instagram.com www.instagram.com whatsapp.com
microsoft.com www.microsoft.com live.com office.com outlook.com sharepoint.com windows.net azurewebsites.net
1drv.ms onedrive.live.com apple.com www.apple.com icloud.com www.icloud.com amazon.com www.amazon.com amazonaws.com
s3.amazonaws.com cloudfront.net paypal.com www.paypal.com github.com github.io gist.github.com raw.githubusercontent.com
githubusercontent.com gitlab.com gitlab.io cloudflare.com pages.dev workers.dev r2.dev vercel.app netlify.app
herokuapp.com weebly.com wix.com wixsite.com wordpress.com webflow.io godaddysites.com glitch.me repl.co replit.app
gitbook.io square.site notion.site notion.so linktr.ee bit.ly tinyurl.com is.gd t.co t.me telegram.org discord.com
discord.gg twitter.com x.com reddit.com www.reddit.com linkedin.com www.linkedin.com dropbox.com www.dropbox.com
wikipedia.org duckdns.org ddns.net eu.cc my.id
""".split())

_lock = threading.Lock()                 # egyszerre egy frissítés
_lists = None                            # {kulcs: (lenyomatok, letöltés ideje)}
_opened = set()                          # „Mégis megnyitom”: a Kapocs bezárásáig


def _mark(name: str) -> int:
    return int.from_bytes(blake2b(name.encode(), digest_size=8).digest(), "little")


def parse(text: str) -> array:
    """A soronként egy nevet tartalmazó lista rendezett lenyomatai; a hibás sorok kimaradnak."""
    marks = set()
    for line in text.splitlines():
        name = line.strip().lower().rstrip(".")
        if len(name) < 254 and _NAME.fullmatch(name) and name not in SHARED:
            marks.add(_mark(name))
    return array("Q", sorted(marks))


def _meta(key) -> dict:
    try:
        meta = json.loads((FOLDER / f"{key}.json").read_text(encoding="utf-8"))
        return meta if isinstance(meta, dict) else {}
    except (OSError, ValueError):
        return {}


def _number(meta, name) -> float:
    value = meta.get(name)
    return float(value) if isinstance(value, (int, float)) else 0.0


def _read(key):
    try:
        marks = array("Q")
        marks.frombytes((FOLDER / f"{key}.bin").read_bytes())
    except (OSError, ValueError):
        return None
    return marks, _number(_meta(key), "fresh")


def lists() -> dict:
    global _lists
    if _lists is None:
        _lists = {key: found for key in SOURCES if (found := _read(key)) is not None}
    return _lists


def _candidates(host: str):
    """A név és a fölöttes nevei (a.b.hu → a.b.hu, b.hu): a listázott webhely aldomainjei is tiltottak."""
    yield host
    if not _IP.fullmatch(host):
        parts = host.split(".")
        for start in range(1, len(parts) - 1):
            yield ".".join(parts[start:])


def _host(url) -> str:
    return url.host(QUrl.ComponentFormattingOption.FullyEncoded).lower().rstrip(".")


def listed(url, settings) -> str:
    """Annak a listának a neve, amelyen a webhely szerepel; "" ha egyiken sem, vagy a szűrő ki van kapcsolva."""
    if url.scheme() not in ("http", "https") or not settings.value(KEY, True, type=bool):
        return ""
    host = _host(url)
    if not host or host in _opened:
        return ""
    marks = [_mark(name) for name in _candidates(host) if name not in SHARED]
    for key, (known, fresh) in lists().items():
        if time.time() - fresh > STALE:
            continue
        for mark in marks:
            at = bisect_left(known, mark)
            if at < len(known) and known[at] == mark:
                return SOURCES[key][0]
    return ""


def open_anyway(url):
    _opened.add(_host(url))


def _download(url, etag):
    """(szöveg, etag); a szöveg None, ha a lista nem változott."""
    headers = {"User-Agent": f"{APP_NAME}/{APP_VERSION}"}
    if etag:
        headers["If-None-Match"] = etag
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as answer:
            if not answer.geturl().startswith("https://"):
                raise ValueError("nem titkosított átirányítás")
            data = answer.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("túl nagy lista")
            return data.decode("utf-8", "replace"), answer.headers.get("ETag") or ""
    except urllib.error.HTTPError as error:
        if error.code == 304:
            return None, etag
        raise


def update(download=_download) -> bool:
    """Az esedékes listák frissítése. Hiba esetén a régi lista marad, és csak a következő esedékességkor próbálja újra."""
    if not _lock.acquire(blocking=False):
        return False
    global _lists
    changed = False
    try:
        for key, (_name, url, hours) in SOURCES.items():
            meta, now = _meta(key), time.time()
            if 0 <= now - _number(meta, "tried") < hours * HOUR:
                continue
            here = lists().get(key)
            meta["tried"] = now
            try:
                FOLDER.mkdir(mode=0o700, parents=True, exist_ok=True)
                atomic(FOLDER / f"{key}.json", json.dumps(meta).encode())      # összeomlás után se kérje újra rögtön
                text, etag = download(url, str(meta.get("etag") or "") if here else "")
                if text is not None:
                    marks = parse(text)
                    if len(marks) < LEAST_NAMES:
                        raise ValueError("hiányos lista")
                    atomic(FOLDER / f"{key}.bin", marks.tobytes())
                elif here:
                    marks = here[0]
                else:
                    raise ValueError("nincs mihez hasonlítani")
                meta.update(etag=etag, fresh=now)
                atomic(FOLDER / f"{key}.json", json.dumps(meta).encode())
                _lists = {**lists(), key: (marks, now)}      # új szótár: a felület közben a régit olvashatja
                changed = True
            except (OSError, ValueError, http.client.HTTPException):      # az URLError is OSError
                event("Adathalász-lista frissítése sikertelen")
    finally:
        _lock.release()
    return changed


def status() -> str:
    """A Beállításokba: melyik lista hány webhelyet ismer, és mikori."""
    rows = []
    for key, (name, _url, _hours) in SOURCES.items():
        found = lists().get(key)
        if found is None:
            rows.append(f"{name}: még nincs letöltve")
        else:
            count = f"{len(found[0]):,}".replace(",", " ")
            rows.append(f"{name}: {count} webhely, {time.strftime('%Y-%m-%d %H:%M', time.localtime(found[1]))}"
                        + (tr(" (túl régi, nem használja)") if time.time() - found[1] > STALE else ""))
    return "\n".join(rows)


class ListUpdater(QObject):
    """Induláskor kis késéssel, aztán óránként megnézi, esedékes-e valamelyik lista."""

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.first = QTimer(self, singleShot=True, interval=20000)
        self.timer = QTimer(self, interval=HOUR * 1000)
        for timer in (self.first, self.timer):
            timer.timeout.connect(self.check)
            timer.start()

    def check(self):
        if self.settings.value(KEY, True, type=bool):
            threading.Thread(target=update, daemon=True).start()
