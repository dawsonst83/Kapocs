"""Firefox / Netscape könyvjelző-HTML beolvasása. Nem nyit meg linket."""
from html.parser import HTMLParser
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
            from .kezdolap_web import normalize_url
            key = identity(self.url)
            if not key or not normalize_url(self.url):
                self.skipped += 1
            elif key in self.seen:
                self.duplicates += 1
            else:
                self.seen.add(key)
                folder = "/".join(filter(None, self.stack))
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
