"""Firefox / Netscape könyvjelző-HTML beolvasása. Nem nyit meg linket."""
from glob import escape, glob
from html.parser import HTMLParser
import os
import shutil
import sqlite3
import tempfile

from PyQt6.QtCore import QUrl


def identity(url):
    q = QUrl(url)
    if not q.isValid() or q.scheme() not in ("http", "https") or not q.host() or q.userInfo():
        return ""
    if not q.path():
        q.setPath("/")
    if (q.scheme(), q.port()) in (("http", 80), ("https", 443)):
        q.setPort(-1)
    return bytes(q.toEncoded()).decode("ascii")


class FirefoxHTML(HTMLParser):
    def __init__(self, existing):
        super().__init__()
        self.seen = {identity(url) for url in existing}
        self.items = {}
        self.stack = []
        self.pending = self.tag = self.url = ""
        self.parts = []
        self.duplicates = self.skipped = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("h3", "a"):
            self.parts, self.tag = [], tag
            self.url = (dict(attrs).get("href") or "").strip()
        elif tag == "dl":
            if len(self.stack) >= 64:
                raise ValueError
            self.stack.append(self.pending)
            self.pending = ""

    def handle_data(self, data):
        if self.tag:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "dl" and self.stack:
            self.stack.pop()
        if tag != self.tag:
            return
        self.tag = ""
        title = " ".join("".join(self.parts).split())
        if tag == "h3":
            self.pending = title.replace("/", "∕")
        elif tag == "a":
            self.add(self.url, title, "/".join(filter(None, self.stack)))

    def add(self, url, title, folder):
        from .kezdolap_web import normalize_url
        key = identity(url)
        if not key or not normalize_url(url):
            self.skipped += 1
        elif key in self.seen:
            self.duplicates += 1
        else:
            self.seen.add(key)
            self.items[key] = (title or key, folder)


def read_html(path, existing):
    with open(path, "rb") as stream:
        raw = stream.read(32 * 1024 * 1024 + 1)
    if len(raw) > 32 * 1024 * 1024:
        raise ValueError
    parser = FirefoxHTML(existing)
    parser.feed(raw.decode("utf-8-sig"))
    parser.close()
    return parser


ROOT_NAMES = {"menu________": "", "toolbar_____": "Eszköztár", "unfiled_____": "Egyéb könyvjelzők",
              "mobile______": "Mobil könyvjelzők"}


def newest_profile(home=None):
    """A legutóbb használt Firefox-profil könyvjelző-adatbázisa; "" ha nincs."""
    home = home or os.path.expanduser("~")
    roots = (".mozilla/firefox", ".config/mozilla/firefox", ".var/app/org.mozilla.firefox/.mozilla/firefox",
             "snap/firefox/common/.mozilla/firefox")
    found = [path for root in roots for path in glob(os.path.join(escape(home), root, "*", "places.sqlite"))]

    def used(path):
        return max((os.path.getmtime(p) for p in (path, path + "-wal") if os.path.exists(p)), default=0)
    return max(found, key=used, default="")


def read_profile(path, existing):
    """A places.sqlite könyvjelzői. Futó Firefox mellett is működik: másolatot olvas."""
    result = FirefoxHTML(existing)
    with tempfile.TemporaryDirectory(prefix="kapocs-firefox-") as folder:
        copy = os.path.join(folder, "places.sqlite")
        shutil.copyfile(path, copy)
        if os.path.exists(path + "-wal"):
            shutil.copyfile(path + "-wal", copy + "-wal")
        db = sqlite3.connect(copy)
        try:
            folders = {row[0]: row[1:] for row in db.execute(
                "SELECT id, parent, title, guid FROM moz_bookmarks WHERE type = 2")}
            rows = db.execute("SELECT b.parent, b.title, p.url FROM moz_bookmarks b JOIN moz_places p ON p.id = b.fk "
                              "WHERE b.type = 1 ORDER BY b.parent, b.position").fetchall()
        finally:
            db.close()
    for parent, title, url in rows:
        names, guard, tags = [], 0, False
        while parent in folders and guard < 64:
            up, name, guid = folders[parent]
            if guid == "root________":
                break
            if guid == "tags________":            # a címkék ugyanazokat a lapokat sorolják fel újra
                tags = True
                break
            names.append(ROOT_NAMES.get(guid, " ".join((name or "").split()).replace("/", "∕")))
            parent, guard = up, guard + 1
        if not tags:
            result.add(url or "", " ".join((title or "").split()), "/".join(filter(None, reversed(names))))
    return result
