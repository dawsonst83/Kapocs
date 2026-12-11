"""Előképek (bélyegképek) a fájlkezelőhöz: képek és videók kicsinyített képe az ikon helyett.

Először a rendszer közös bélyegkép-tárát nézi (~/.cache/thumbnails – a Dolphin és a Nemo is ide
ment, így amit ők már elkészítettek, azonnal megvan); ha nincs, maga készíti el: képnél
kicsinyítéssel, videónál egy kockával kb. a 10%-ánál (ffmpegthumbnailer, vagy ffmpeg).
A munka háttérszálakon fut; a kész képet a `ready` jelzés adja tovább (a fő szálon).
"""
import hashlib
import os
import shutil
import subprocess
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from PyQt6.QtCore import QObject, QSize, QUrl, pyqtSignal
from PyQt6.QtGui import QIcon, QImage, QImageReader, QPixmap, QPainter, QColor, QPen

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".svg"}
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".m2ts",
             ".3gp", ".ogv"}
SIZE = 256                       # ekkora előképet készít (a „large” mérete a közös tárban)
MAX_IMAGE_BYTES = 80 * 1024 * 1024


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


def own_thumb_path(path: str, st) -> str:
    key = hashlib.blake2b(f"{path}|{st.st_mtime}|{st.st_size}".encode(), digest_size=12).hexdigest()
    d = os.path.join(_cache_root(), "kapocs", "elokep")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, key + ".png")


def _read_scaled(src: str):
    r = QImageReader(src)
    r.setAutoTransform(True)                       # a telefonos képek álló/fekvő iránya
    sz = r.size()
    if sz.isValid() and sz.width() > 0:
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
    for t in shared_thumb_paths(path):               # a Dolphin / Nemo már elkészítette?
        try:
            if os.path.getmtime(t) >= st.st_mtime:
                img = QImage(t)
                if not img.isNull():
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
        if not os.path.exists(out):
            if shutil.which("ffmpegthumbnailer"):
                cmd = ["ffmpegthumbnailer", "-i", path, "-o", out, "-s", str(SIZE), "-t", "10%", "-c", "png"]
            elif shutil.which("ffmpeg"):
                cmd = ["ffmpeg", "-loglevel", "error", "-ss", "5", "-i", path, "-frames:v", "1",
                       "-vf", f"scale={SIZE}:-1", "-y", out]
            else:
                return None
            try:
                subprocess.run(cmd, capture_output=True, timeout=40)
            except (OSError, subprocess.SubprocessError):
                return None
            if not os.path.exists(out):
                return None
        return _read_scaled(out)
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
    ha elkészült, a `ready(útvonal)` jelzés szól."""
    ready = pyqtSignal(str)
    _done = pyqtSignal(str, object)

    def __init__(self, workers=3, limit=3000, parent=None):
        super().__init__(parent)
        self.workers = workers
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="kapocs-elokep")
        self.icons = OrderedDict()                 # útvonal → QIcon (vagy None: nem készíthető)
        self.limit = limit
        self.queue = []                            # várólista – a legutóbb kért kerül sorra először
        self.queued = set()
        self.active = set()                        # épp készülők (a háttérszálakon)
        self._done.connect(self._finish)

    @property
    def pending(self) -> set:
        return self.queued | self.active

    def get(self, path: str):
        if path in self.icons:
            self.icons.move_to_end(path)
            return self.icons[path]
        if path not in self.queued and path not in self.active:
            self.queued.add(path)
            self.queue.append(path)
            self._pump()
        return None

    def clear_pending(self):
        """Mappaváltáskor: a még el nem kezdett előképek kimaradnak (a látható képek jönnek először)."""
        self.queue.clear()
        self.queued.clear()

    def _pump(self):
        while len(self.active) < self.workers and self.queue:
            path = self.queue.pop()                # LIFO: gyors görgetésnél a most látható előre
            self.queued.discard(path)
            self.active.add(path)
            self.pool.submit(self._work, path)

    def known(self, path: str) -> bool:
        return path in self.icons

    def _work(self, path):
        try:
            img = make_thumb(path)
            if img is not None:
                img = to_square(img, video=kind_of(path) == "video")
        except Exception:                          # noqa: BLE001 – egy hibás fájl ne állítsa le a többit
            img = None
        try:
            self._done.emit(path, img)
        except RuntimeError:
            pass

    def _finish(self, path, img):
        self.active.discard(path)
        self._pump()
        self.icons[path] = QIcon(QPixmap.fromImage(img)) if img is not None else None
        while len(self.icons) > self.limit:
            self.icons.popitem(last=False)
        if img is not None:
            self.ready.emit(path)

    def forget(self, path: str):
        self.icons.pop(path, None)

    def shutdown(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
