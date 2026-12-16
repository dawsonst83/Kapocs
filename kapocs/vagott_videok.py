"""Ugyanannak a videónak a másképp vágott példányai (más az eleje vagy a vége).

Ha a vágás újratömörítés nélkül történt, a közös rész tömörített képadatai bájtra pontosan megegyeznek, csak
máshol vannak a fájlban. Minden videó közepéből (legfeljebb REGION másodperc) kiolvassa az adatcsomagok
ellenőrzőösszegét, ezekből a tartalom alapján kiválaszt egy részt (így két példányból ugyanazok maradnak meg),
és azokat a párokat keresi, ahol ezek végig ugyanakkora időeltolással egyeznek. Az újratömörített videót nem
ismeri fel. Az ujjlenyomatok a gyorsítótárba kerülnek, így a következő keresés gyors. Qt nélküli modul.
"""
import hashlib
import json
import os
import shutil
import subprocess
import threading
from array import array
from collections import Counter

REGION = 600                     # ennyi másodpercet olvas a közepéből (a rövidebbet végig)
MIN_PACKET = 200                 # ennél kisebb csomag (pl. fekete kép) két különböző filmben is egyforma lehet
MIN_MATCHES = 8                  # legalább ennyi egyező csomag kell
MIN_SPAN = 10                    # és ennyi másodpercen át
MIN_RATIO = 0.5                  # a közös szakasz csomagjainak legalább ekkora része egyezzen
MAX_FILES = 40                   # ennél több fájlban is meglévő csomag nem jellemző egyik filmre sem
SAME = 0.6                       # ennyi másodperc eltérés még nem különbség
CACHE_VERSION = 2


def available() -> bool:
    return shutil.which("ffprobe") is not None


def cache_dir() -> str:
    d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kapocs",
                     "video-ujjlenyomat")
    os.makedirs(d, exist_ok=True)
    return d


def _probe(args, path, stop=None) -> str:
    """Az ffprobe kimenete; Megállításkor azonnal leáll. A fájl neve nem lehet kapcsoló."""
    p = subprocess.Popen(["ffprobe", "-v", "error", *args, "-i", "file:" + os.path.abspath(path)],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    done = threading.Event()

    def watch():
        while not done.wait(0.2):
            if stop.is_set():
                p.kill()
                return
    if stop is not None:
        threading.Thread(target=watch, daemon=True).start()
    try:
        return p.communicate()[0].decode("utf-8", "replace")
    finally:
        done.set()


def parse_packets(text, start=0.0) -> dict:
    """{ellenőrzőösszeg: idő} a kiválasztott csomagokról; ami egy fájlon belül ismétlődik, kimarad."""
    out, repeated = {}, set()
    for line in text.splitlines():
        f = line.split(",")
        # az ffmpeg változataitól függően a sor végén még más (üres) mezők is állhatnak
        digest = next((x.split(":", 1)[1].strip().lower() for x in f[4:] if x.startswith("MD5:")), "")
        if not digest:
            continue
        try:
            t = float(f[0] if f[0] != "N/A" else f[1]) - start
            size = int(f[2])
            number = int(digest[:16], 16)
        except ValueError:
            continue
        # minden kulcskocka, a többiből a tartalma szerint kb. minden 16.
        if size < MIN_PACKET or not ("K" in f[3] or digest[0] == "0"):
            continue
        if number in out:
            repeated.add(number)
        out[number] = t
    for number in repeated:
        del out[number]
    return out


def fingerprint(path, stop=None):
    """dict(path, size, duration, width, height, marks={ellenőrzőösszeg: idő}) vagy None, ha nem olvasható."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = hashlib.blake2b(f"{CACHE_VERSION}|{path}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8", "surrogateescape"),
                          digest_size=16).hexdigest()
    cached = os.path.join(cache_dir(), key)
    try:
        with open(cached, "rb") as f:
            info = json.loads(f.readline())
            numbers, times = array("Q"), array("f")
            numbers.frombytes(f.read(8 * info["n"]))
            times.frombytes(f.read(4 * info["n"]))
        if len(numbers) == len(times) == info["n"]:
            return dict(path=path, size=st.st_size, duration=info["duration"], width=info["width"],
                        height=info["height"], marks=dict(zip(numbers, times)))
    except (OSError, ValueError, KeyError, TypeError, EOFError):
        pass
    try:
        data = json.loads(_probe(["-select_streams", "V:0", "-show_entries",
                                  "format=duration,start_time:stream=width,height", "-of", "json"], path, stop))
        stream = data["streams"][0]
        duration = float(data["format"]["duration"])
        start = float(data["format"].get("start_time") or 0)
    except (ValueError, KeyError, IndexError, TypeError, OSError):
        return None
    region = []
    if duration > REGION * 1.2:
        region = ["-read_intervals", f"{start + (duration - REGION) / 2:.3f}%+{REGION}"]
    try:
        text = _probe(["-select_streams", "V:0", *region, "-show_packets", "-show_data_hash", "MD5", "-show_entries",
                       "packet=pts_time,dts_time,size,flags,data_hash", "-of", "csv=p=0"], path, stop)
    except OSError:
        return None
    if stop is not None and stop.is_set():
        return None                                  # félbehagyott olvasás: ne kerüljön a gyorsítótárba
    marks = parse_packets(text, start)
    info = dict(duration=duration, width=int(stream.get("width") or 0), height=int(stream.get("height") or 0))
    try:
        tmp = f"{cached}.{os.getpid()}.tmp"
        with open(tmp, "wb") as f:
            f.write(json.dumps(dict(info, n=len(marks))).encode() + b"\n")
            f.write(array("Q", marks.keys()).tobytes() + array("f", marks.values()).tobytes())
        os.replace(tmp, cached)
    except OSError:
        pass
    return dict(info, path=path, size=st.st_size, marks=marks)


def offset_of(a, b, shared=None):
    """Ennyivel későbbi ugyanaz a kép a b-ben, mint az a-ban (mp); None, ha nem ugyanaz a videó."""
    ma, mb = a["marks"], b["marks"]
    pairs = [(ma[n], mb[n]) for n in (shared if shared is not None else ma.keys() & mb.keys())]
    if len(pairs) < MIN_MATCHES:
        return None
    best = Counter(round(tb - ta) for ta, tb in pairs).most_common(1)[0][0]
    near = sorted(tb - ta for ta, tb in pairs if abs(tb - ta - best) <= 1)
    off = near[len(near) // 2]
    good = [ta for ta, tb in pairs if abs(tb - ta - off) <= 0.3]
    if len(good) < MIN_MATCHES or max(good) - min(good) < MIN_SPAN:
        return None
    lo = max(min(ma.values()), min(mb.values()) - off)
    hi = min(max(ma.values()), max(mb.values()) - off)
    inside = min(sum(lo <= t <= hi for t in ma.values()), sum(lo <= t - off <= hi for t in mb.values()))
    return off if len(good) >= MIN_RATIO * max(1, inside) else None


def identical(a, b, off) -> bool:
    """Teljes másolat: azt a tartalom szerinti keresés találja meg, itt nem érdekes."""
    return a["size"] == b["size"] and abs(off) < 0.05 and abs(a["duration"] - b["duration"]) < 0.05


def clock(seconds) -> str:
    s = round(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def span_text(seconds) -> str:
    s = round(seconds)
    if s < 60:
        return f"{max(1, s)} mp"
    return f"{s // 60} perc" + (f" {s % 60} mp" if s % 60 else "")


def difference(longest, other, off) -> str:
    """Az other mihez képest hol kezdődik és ér véget. off: offset_of(longest, other)."""
    start = -off                                     # az other eleje a leghosszabb idejében
    end = longest["duration"] - (start + other["duration"])
    parts = []
    if abs(start) >= SAME:
        parts.append(f"{span_text(abs(start))}-cel {'később' if start > 0 else 'korábban'} kezdődik")
    if abs(end) >= SAME:
        parts.append(f"{span_text(abs(end))}-cel {'hamarabb' if end > 0 else 'később'} ér véget")
    text = ", ".join(parts).replace("perc-cel", "perccel")
    return text or "ugyanaddig tart, más fájlban"


def group_cuts(prints):
    """[[(ujjlenyomat, leírás), …], …] – csoportonként a leghosszabb elöl."""
    where = {}
    for i, p in enumerate(prints):
        for number in p["marks"]:
            where.setdefault(number, []).append(i)
    shared = {}
    for number, files in where.items():
        if 2 <= len(files) <= MAX_FILES:
            for x, i in enumerate(files):
                for j in files[x + 1:]:
                    shared.setdefault((i, j), []).append(number)
    parent = list(range(len(prints)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    copies = set()
    for (i, j), numbers in shared.items():
        if len(numbers) < MIN_MATCHES:
            continue
        off = offset_of(prints[i], prints[j], numbers)
        if off is None:
            continue
        parent[find(j)] = find(i)
        if identical(prints[i], prints[j], off):
            copies.add(j)
    groups = {}
    for i in range(len(prints)):
        if i not in copies:
            groups.setdefault(find(i), []).append(prints[i])
    out = []
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda p: (-p["duration"], -p["size"], p["path"]))
        longest, rows = members[0], []
        for p in members:
            size = f"{p['width']}×{p['height']}" if p["width"] else ""
            off = 0.0 if p is longest else offset_of(longest, p)
            note = "a leghosszabb" if p is longest else difference(longest, p, off) if off is not None else ""
            rows.append((p, " · ".join(x for x in (clock(p["duration"]), size, note) if x)))
        out.append(rows)
    out.sort(key=lambda rows: -sum(p["size"] for p, _ in rows[1:]))
    return out


def find_cuts(paths, progress=None, stop=None):
    """(csoportok útvonalai, {útvonal: leírás}, hány videót nem tudott elolvasni)."""
    prints, unread = [], 0
    for n, path in enumerate(paths):
        if stop is not None and stop.is_set():
            return [], {}, 0
        if progress:
            progress(f"Videók vizsgálata ({n + 1}/{len(paths)})…", n, len(paths))
        p = fingerprint(path, stop)
        if p is None or not p["marks"]:
            unread += 1
        else:
            prints.append(p)
    groups = group_cuts(prints)
    return ([[p["path"] for p, _ in rows] for rows in groups],
            {p["path"]: note for rows in groups for p, note in rows}, unread)
