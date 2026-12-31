"""Előképek (bélyegképek) a fájlkezelőhöz: képek és videók kicsinyített képe az ikon helyett.

Először a rendszer közös bélyegkép-tárát nézi (~/.cache/thumbnails – a Dolphin és a Nemo is ide
ment, így amit ők már elkészítettek, azonnal megvan); ha nincs, maga készíti el: képnél
kicsinyítéssel, videónál egy kockával kb. a 10%-ánál (ffmpegthumbnailer, vagy ffmpeg).
A munka háttérszálakon fut; a kész képet a `ready` jelzés adja tovább (a fő szálon).
"""
import stat
import tempfile
import hashlib
import os
import shutil
import subprocess
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from PyQt6 import sip
from PyQt6.QtCore import QObject, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QIcon, QImage, QImageReader, QPixmap, QPainter, QColor, QPen

from .lathatosag import visible_rows
from .sajat_fajlok import separate_files

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".svg"}
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".m2ts",
             ".3gp", ".ogv"}
SIZE = 256                       # ekkora előképet készít (a „large” mérete a közös tárban)
MAX_IMAGE_BYTES = 80 * 1024 * 1024
RECHECK, RECHECK_LIMIT = 2.0, 60.0      # mp: ennyi idő múlva nézi meg újra a még íródó fájlt; változás nélkül egyre ritkábban
KEPT_BYTES = 64 * 1024 * 1024     # ennyi helyet foglalhatnak a kész előképek a memóriában (kb. 400 kép)
IN_USE = 10.0                    # mp: az ennél frissebben kirajzolt előkép a korláton felül is megmarad
FRESH = 30.0                     # mp: ennél frissebben módosult fájl még íródhat


def kind_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return "image" if ext in IMAGE_EXT else "video" if ext in VIDEO_EXT else ""


def _cache_root():
    return os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")


def shared_thumb_paths(path: str) -> list:
    """A freedesktop-szabvány szerinti helyek: ~/.cache/thumbnails/{large,normal,x-large}/<md5(URI)>.png"""
    # ugyanaz az URI-forma, amit a Dolphin (KIO) és a GLib hashel: a ( ) , + nincs %-kódolva,
    # és a kanonikus (linkek nélküli) út
    uri = bytes(QUrl.fromLocalFile(os.path.realpath(path)).toEncoded())
    h = hashlib.md5(uri).hexdigest()
    return [os.path.join(_cache_root(), "thumbnails", d, h + ".png") for d in ("large", "x-large", "normal")]


def file_stamp(path: str):
    """Ebből látszik, hogy egy fájl változott-e. A ctime is kell: a kicsomagoló a végén visszaállítja az eredeti dátumot."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_size, st.st_mtime_ns, st.st_ctime_ns


def own_thumb_path(path: str, st) -> str:
    key = hashlib.blake2b(f"{path}|{st.st_mtime}|{st.st_size}".encode(), digest_size=12).hexdigest()
    d = os.path.join(_cache_root(), "kapocs", "elokep")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return os.path.join(d, key + ".png")


def _read_scaled(src: str):
    r = QImageReader(src)
    r.setAutoTransform(True)                       # a telefonos képek álló/fekvő iránya
    sz = r.size()
    if sz.isValid() and not sz.isEmpty():
        scale = min(SIZE / sz.width(), SIZE / sz.height(), 1.0)
        r.setScaledSize(QSize(max(1, int(sz.width() * scale)), max(1, int(sz.height() * scale))))
    img = r.read()
    return None if img.isNull() else img


def make_thumb(path: str):
    """QImage (legfeljebb SIZE×SIZE), vagy None. Háttérszálon hívható (csak QImage-et használ)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    for t in shared_thumb_paths(path):               # a Dolphin / Nemo már elkészítette?
        try:
            info = os.lstat(t)
            if (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                    and info.st_size <= MAX_IMAGE_BYTES and info.st_mtime >= st.st_mtime):
                img = _read_scaled(t)
                if img is not None:
                    return img
        except OSError:
            continue
    kind = kind_of(path)
    if kind == "image":
        if st.st_size > MAX_IMAGE_BYTES:
            return None
        return _read_scaled(path)
    if kind == "video":
        out = own_thumb_path(path, st)
        try:
            info = os.lstat(out)
        except FileNotFoundError:
            info = None
        if info and stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077:
            img = _read_scaled(out)
            if img is not None:
                return img
        # A félkész előkép csak egy privát munkamappában létezik.
        try:
            with tempfile.TemporaryDirectory(dir=os.path.dirname(out)) as private:
                tmp = os.path.join(private, "frame.png")
                if shutil.which("ffmpegthumbnailer"):
                    cmd = ["ffmpegthumbnailer", "-i", path, "-o", tmp, "-s", str(SIZE), "-t", "10%", "-c", "png"]
                elif shutil.which("ffmpeg"):
                    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", "5", "-i", path,
                           "-frames:v", "1", "-vf", f"scale={SIZE}:-1", tmp]
                else:
                    return None
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               stdin=subprocess.DEVNULL, timeout=40, check=True)
                os.chmod(tmp, 0o600)
                img = _read_scaled(tmp)
                if img is not None and file_stamp(path) == (st.st_size, st.st_mtime_ns, st.st_ctime_ns):
                    if info is None or stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid():
                        os.replace(tmp, out)
                    return img
        except (OSError, subprocess.SubprocessError):
            return None
    return None


def to_square(img: QImage, video=False) -> QImage:
    """Négyzetes, átlátszó vászon közepére teszi (így a nevek egy vonalba kerülnek, mint a
    mappáknál), vékony kerettel; videónál alul egy kis „filmszalag” jellel. QImage: háttérszálon is jó."""
    side = max(img.width(), img.height(), 64)      # apró képnél se legyen aránytalan a keret
    out = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(0)
    x, y = (side - img.width()) // 2, (side - img.height()) // 2
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.drawImage(x, y, img)
    p.setPen(QPen(QColor(0, 0, 0, 60), 2))
    p.drawRect(x, y, img.width() - 1, img.height() - 1)
    if video:
        r = max(8, side // 9)
        p.setPen(QPen(QColor(255, 255, 255, 230), max(2, side // 80)))
        p.setBrush(QColor(0, 0, 0, 120))
        cx, cy = side // 2, side // 2
        p.drawEllipse(cx - r, cy - r, 2 * r, 2 * r)
        p.setBrush(QColor(255, 255, 255, 230))
        p.setPen(QPen(QColor(0, 0, 0, 0)))
        from PyQt6.QtCore import QPointF
        from PyQt6.QtGui import QPolygonF
        p.drawPolygon(QPolygonF([QPointF(cx - r * 0.35, cy - r * 0.5), QPointF(cx - r * 0.35, cy + r * 0.5),
                                 QPointF(cx + r * 0.55, cy)]))
    p.end()
    return out


def video_tool_missing() -> bool:
    return not (shutil.which("ffmpegthumbnailer") or shutil.which("ffmpeg"))


class ThumbLoader(QObject):
    """Előkép-gyár: get() azonnal visszaadja, ha már kész (különben None-t, és elkezdi elkészíteni);
    ha elkészült, a `ready(útvonal)` jelzés szól.

    Kicsomagolás vagy másolás közben a fájl még csonka: ilyenkor az előkép nem sikerül, vagy hiányos. Ezeket
    figyeli, és ha a fájl már nem változik, újra elkészíti az előképüket."""
    ready = pyqtSignal(str)
    _done = pyqtSignal(str, object, object)
    _seen = pyqtSignal(str, object)

    def __init__(self, workers=3, limit=3000, parent=None, kept_bytes=KEPT_BYTES):
        super().__init__(parent)
        self.workers = workers
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="kapocs-elokep",
                                       initializer=separate_files)
        self.icons = OrderedDict()                 # útvonal → QIcon (vagy None: nem készíthető)
        self.limit, self.kept_bytes = limit, kept_bytes
        self.sizes, self.shown = {}, {}            # útvonal → a kép helye bájtban; mikor kérték utoljára
        self.used_bytes = 0                        # a sizes összege; csak a _put és a _drop írja
        self.views = []                            # az előképeket mutató nézetek: ami bennük látszik, nem eshet ki
        self.looked, self.looking_round = 0.0, False
        self.late = QTimer(self, singleShot=True)  # a korlát fölött maradt képek utólagos ellenőrzése
        self.late.timeout.connect(self._late_check)
        self.queue = []                            # várólista – a legutóbb kért kerül sorra először
        self.queued = set()
        self.active = set()                        # épp készülők (a háttérszálakon)
        self.watched = {}                          # útvonal → [bélyeg, változott-e az előkép óta, várakozás, mikor nézze meg]
        self.looking = set()                       # amelyiknek épp a bélyegét kérdezi egy háttérszál
        self._done.connect(self._finish)
        self._seen.connect(self._checked)
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self._recheck)

    @property
    def pending(self) -> set:
        return self.queued | self.active

    def get(self, path: str):
        if path in self.icons:
            self.icons.move_to_end(path)
            self.shown[path] = time.monotonic()
            self._arm()
            return self.icons[path]
        if self.looking_round:
            return None
        if path not in self.queued and path not in self.active:
            self.queued.add(path)
            self.queue.append(path)
            self._pump()
        return None

    def clear_pending(self):
        """Mappaváltáskor: a még el nem kezdett előképek kimaradnak (a látható képek jönnek először)."""
        self.queue.clear()
        self.queued.clear()
        for path in self.watched:                  # félbehagyott figyelés: visszatéréskor elölről kezdi
            self._drop(path)
        self.watched.clear()
        self.timer.stop()
        self._arm()

    def _pump(self):
        while len(self.active) < self.workers and self.queue:
            path = self.queue.pop()                # LIFO: gyors görgetésnél a most látható előre
            self.queued.discard(path)
            self.active.add(path)
            self.pool.submit(self._work, path)

    def known(self, path: str) -> bool:
        return path in self.icons

    def _work(self, path):
        stamp = file_stamp(path)
        try:
            img = make_thumb(path)
            if img is not None:
                img = self.finish(img, path)
        except Exception:                          # noqa: BLE001 – egy hibás fájl ne állítsa le a többit
            img = None
        try:
            self._done.emit(path, img, stamp)
        except RuntimeError:
            pass

    def finish(self, img, path):
        """A kész kép kerete, háttérszálon. A leszármazottak ezt cseréljék le, ne a _work-öt."""
        from .common import icon_style
        render = glass_preview if icon_style() == "liquid" else to_square
        return render(img, video=kind_of(path) == "video")

    def _finish(self, path, img, stamp=None):
        self.active.discard(path)
        self._pump()
        if img is not None or self.icons.get(path) is None:      # a meglévő képet a sikertelen újabb próba nem veszi el
            self._put(path, img)
        if stamp is not None and (img is None or abs(time.time() - stamp[2] / 1e9) < FRESH):
            self.watched[path] = [stamp, False, RECHECK, time.monotonic() + RECHECK]
            if not self.timer.isActive():
                self.timer.start()
        self._make_room()
        if img is not None:
            self.ready.emit(path)

    def _put(self, path, img):
        self._drop(path)
        self.icons[path] = QIcon(QPixmap.fromImage(img)) if img is not None else None
        self.sizes[path] = img.sizeInBytes() if img is not None else 0
        self.used_bytes += self.sizes[path]
        self.shown[path] = time.monotonic()

    def _drop(self, path):
        self.icons.pop(path, None)
        self.used_bytes -= self.sizes.pop(path, 0)
        self.shown.pop(path, None)

    def _wait(self) -> float:
        """Ennyi mp múlva járhat le a legrégebben látott kép védelme; 0 vagy kevesebb: már lejárt."""
        return self.shown[next(iter(self.icons))] + IN_USE - time.monotonic()

    def _make_room(self):
        """A legrégebben látott előképek kiesnek. A most láthatók akkor sem, ha együtt túllépik a korlátot:
        különben egy nagy képernyőnyi mappa előképei folyton egymást szorítanák ki, és újra meg újra készülnének."""
        if self.used_bytes > self.kept_bytes and self._wait() < 0 and time.monotonic() - self.looked > 1:
            self._look_round()
        while self.icons and (len(self.icons) > self.limit
                              or self.used_bytes > self.kept_bytes and self._wait() < 0):
            self._drop(next(iter(self.icons)))
        self._arm()

    def _look_round(self):
        """A nézetekben most látható előképek számítsanak frissnek: a mozdulatlan mappát a Qt nem rajzolja újra,
        így magától senki nem kérné őket. Ami még nem készült el, azt itt nem kezdi el."""
        self.looked, self.looking_round = time.monotonic(), True
        try:
            for view in self.views:
                if not sip.isdeleted(view) and view.isVisible():
                    for index in visible_rows(view):
                        index.data(Qt.ItemDataRole.DecorationRole)       # a modell a get() hívással kéri el
        finally:
            self.looking_round = False

    def _arm(self):
        """A korlát fölött egyszer, a legkorábbi védelmi idő lejártakor újra ránéz. A korláton belül nem jár időzítő."""
        if self.used_bytes <= self.kept_bytes:
            self.late.stop()
        elif not self.late.isActive() and not self.looking_round:
            self.late.start(max(250, int(self._wait() * 1000) + 50))

    def _late_check(self):
        start = time.monotonic()
        self._look_round()
        self._make_room()
        if self.icons and self.shown[next(iter(self.icons))] >= start:
            self.late.stop()                       # mind látszik: a következő görgetés vagy mappaváltás indítja újra

    def _recheck(self):
        """A figyelt fájlok közül a soron következők bélyegét háttérszálon kérdezi le: egy NAS lassan is válaszolhat."""
        now = time.monotonic()
        for path, (_stamp, _changed, _wait, due) in self.watched.items():
            if due <= now and path not in self.looking:
                self.looking.add(path)
                self.pool.submit(self._look, path)
        if not self.watched:
            self.timer.stop()

    def _look(self, path):
        stamp = file_stamp(path)
        try:
            self._seen.emit(path, stamp)
        except RuntimeError:
            pass

    def _checked(self, path, stamp):
        self.looking.discard(path)
        entry = self.watched.get(path)
        if entry is None:
            return
        old, changed, wait, _due = entry
        if stamp is None:                          # időközben törölték
            del self.watched[path]
        elif stamp != old:                         # még íródik
            self.watched[path] = [stamp, True, RECHECK, time.monotonic() + RECHECK]
        elif changed:                              # elkészült: most már a teljes fájlból készül
            del self.watched[path]
            if path not in self.queued and path not in self.active:
                self.queued.add(path)
                self.queue.append(path)
                self._pump()
        elif wait >= RECHECK_LIMIT:                # régóta változatlan: ebből tényleg nem lesz jobb kép
            del self.watched[path]
        else:
            self.watched[path] = [stamp, False, wait * 2, time.monotonic() + wait * 2]

    def forget(self, path: str):
        self._drop(path)
        self.watched.pop(path, None)

    def shutdown(self):
        self.timer.stop()
        self.late.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)


def glass_preview(img, video=False):
    """Üveges bélyegkép külön vásznon, az eredeti képarány megőrzésével."""
    from PyQt6.QtCore import Qt, QRectF, QPointF
    from PyQt6.QtGui import QLinearGradient, QPainterPath, QPolygonF
    out = QImage(256, 160, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(0)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    rim = QLinearGradient(0, 0, 0, 160)
    rim.setColorAt(0, QColor(211, 245, 255, 235))
    rim.setColorAt(.55, QColor(96, 182, 232, 150))
    rim.setColorAt(1, QColor(172, 221, 255, 220))
    p.setPen(QPen(rim, 1.4))
    p.setBrush(QColor(84, 164, 220, 126))
    p.drawRoundedRect(QRectF(1, 1, 254, 158), 10, 10)
    area = QRectF(3, 3, 250, 154)
    mask = QPainterPath()
    mask.addRoundedRect(area, 8, 8)
    p.setClipPath(mask)
    p.fillPath(mask, QColor(10, 34, 55, 215))
    size = img.size().scaled(250, 154, Qt.AspectRatioMode.KeepAspectRatio)
    dest = QRectF(0, 0, size.width(), size.height())
    dest.moveCenter(area.center())
    if size.width() < 249 or size.height() < 153:
        p.setOpacity(.32)
        p.drawImage(area, img.scaled(12, 8, Qt.AspectRatioMode.IgnoreAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))
        p.setOpacity(1)
    p.drawImage(dest, img)
    shine = QLinearGradient(0, 0, 65, 155)
    for stop, alpha in ((0, 112), (.59, 19), (.61, 0), (1, 0)):
        shine.setColorAt(stop, QColor(255, 255, 255, alpha))
    p.fillPath(mask, shine)
    if video:
        p.setBrush(QColor(8, 32, 52, 140))
        p.setPen(QPen(QColor(255, 255, 255, 228), 1.2))
        p.drawEllipse(QPointF(128, 80), 16, 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawPolygon(QPolygonF([QPointF(124, 71), QPointF(137, 80), QPointF(124, 89)]))
    p.end()
    return out
