"""Videó letöltése (yt-dlp): Videólink → MP4 videó vagy MP3 hang, a Letöltések között.

A yt-dlp és az ffmpeg választható csomag (Arch és Ubuntu: yt-dlp, ffmpeg). Ha nincs fent, a
Kapocs ugyanúgy működik, csak videót nem tölt le; a link beillesztésekor szól, mit kell telepíteni.

A letöltés a DATA_DIR/videok/<azonosító> mappában készül (ide kerülnek a félkész darabok), és csak
a kész, átalakított fájl kerül a Letöltések mappába. Így a szünet és a folytatás működik (a yt-dlp
onnan folytatja), a megszakításkor pedig egyszerűen törölhető a saját ideiglenes mappa.
"""
import hashlib

from .common import *  # noqa: F401,F403

VIDEO_DIR = os.path.join(DATA_DIR, "videok")
VIDEO_FORMATS = ("mp4", "mp3")
VIDEO_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com")
PROGRESS_TAG = "KAPOCS-P"
NAME_TAG = "KAPOCS-N"
PATH_TAG = "KAPOCS-F"
TITLE_LIMIT = 150                     # a fájlnév legfeljebb ennyi bájt a címből


# ---------------------------------------------------------------- segédek (yt-dlp nélkül is)
def ytdlp_path() -> str:
    return shutil.which("yt-dlp") or ""


def ffmpeg_path() -> str:
    return shutil.which("ffmpeg") or ""


def video_available() -> bool:
    return bool(ytdlp_path() and ffmpeg_path())


def video_install_hint() -> str:
    if shutil.which("pacman"):
        return "sudo pacman -S yt-dlp ffmpeg"
    if shutil.which("apt-get"):
        return "sudo apt install yt-dlp ffmpeg"
    if shutil.which("dnf"):
        return "sudo dnf install yt-dlp ffmpeg"
    if shutil.which("zypper"):
        return "sudo zypper install yt-dlp ffmpeg"
    return "a yt-dlp és az ffmpeg csomag"


def video_update_hint() -> str:
    if shutil.which("pacman"):
        return "sudo pacman -Syu yt-dlp"
    if shutil.which("apt-get"):
        return "sudo apt update && sudo apt install --only-upgrade yt-dlp"
    return "frissítsd a yt-dlp csomagot"


def valid_video_link(url) -> bool:
    """Kézi videóletöltésnél az oldal támogatását a yt-dlp dönti el."""
    value = str(url or "").strip()
    if any(c.isspace() or ord(c) < 32 for c in value):
        return False
    try:
        u = urlsplit(value)
        if u.scheme not in ("http", "https") or not u.hostname or u.username is not None or u.port == 0:
            return False
    except ValueError:
        return False
    return not u.path.lower().endswith((".zip", ".rar", ".7z", ".torrent"))


def is_video_url(url) -> bool:
    """Csak az egyértelmű videólinkeket irányítjuk át az általános mezőből."""
    if not valid_video_link(url):
        return False
    u = urlsplit(str(url).strip())
    host = (u.hostname or "").lower()
    path = u.path or "/"
    if path.lower().endswith((".pdf", ".mp3", ".mp4", ".mkv", ".webm", ".png", ".jpg", ".iso", ".exe")):
        return False
    parts = path.strip("/").split("/")
    if host in ("vimeo.com", "www.vimeo.com", "player.vimeo.com"):
        return parts[0].isdigit() or (len(parts) > 1 and parts[0] == "video" and parts[1].isdigit())
    if host in ("dailymotion.com", "www.dailymotion.com"):
        return len(parts) == 2 and parts[0] == "video" and bool(parts[1])
    if host == "dai.ly":
        return bool(parts[0])
    if host in ("www.tiktok.com", "tiktok.com"):
        return len(parts) == 3 and parts[0].startswith("@") and parts[1] == "video" and parts[2].isdigit()
    if host in ("www.instagram.com", "instagram.com"):
        return len(parts) == 2 and parts[0] in ("reel", "tv")
    if not any(host == h or host.endswith("." + h) for h in VIDEO_HOSTS):
        return False
    if host.endswith("youtu.be"):
        return len(path.strip("/")) > 0
    if path.startswith("/watch"):
        return "v" in parse_qs(u.query)
    return any(path.startswith(p) for p in ("/shorts/", "/live/", "/embed/", "/v/"))


def ytdlp_args(url: str, fmt: str, folder: str, temp: str) -> list:
    """A yt-dlp parancssora (a program neve nélkül). Csak egy videót tölt le, lejátszási listát nem."""
    # Azonos című, de eltérő forrású videók külön fájlba kerüljenek.
    source_id = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
    tpl = ("download:" + PROGRESS_TAG + " %(progress.downloaded_bytes)s %(progress.total_bytes)s "
           "%(progress.total_bytes_estimate)s %(progress.speed)s %(progress.eta)s")
    args = ["--no-playlist", "--playlist-items", "1", "--newline", "--no-colors", "--continue", "--no-mtime",
            "--no-simulate", "--progress", "--progress-template", tpl,
            "--print", "before_dl:" + NAME_TAG + " %(title)s",
            "--print", "after_move:" + PATH_TAG + " %(filepath)s",
            "-P", "home:" + folder, "-P", "temp:" + temp,
            "-o", f"%(title).{TITLE_LIMIT}B [{source_id}].%(ext)s"]
    if fmt == "mp3":
        args += ["-f", "bestaudio/best", "-x", "--audio-format", "mp3", "--audio-quality", "0"]
    else:
        # H.264 + AAC: minden lejátszó és telefon megnyitja; ha nincs ilyen, a legjobb, MP4-be csomagolva
        args += ["-f", "bv*[vcodec^=avc1]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
                 "--merge-output-format", "mp4", "--remux-video", "mp4"]
    return args + ["--", url]


def _num(s):
    try:
        v = float(s)
    except (TypeError, ValueError):
        return None
    return v if v >= 0 else None


def parse_progress(line: str):
    """A saját sablonunk szerinti folyamatsor → (letöltve, összesen, sebesség, hátralévő) vagy None."""
    line = str(line or "").strip()
    if not line.startswith(PROGRESS_TAG + " "):
        return None
    f = line.split()[1:]
    if len(f) < 5:
        return None
    done, total, est, speed, eta = (_num(x) for x in f[:5])
    return (int(done or 0), int(total or est or 0), float(speed or 0), eta)


def ytdlp_error_text(text: str) -> str:
    """A yt-dlp hibaüzenetéből érthető magyar szöveg."""
    t = str(text or "")
    low = t.lower()
    if "requested format is not available" in low:
        return "A kért formátum nem érhető el ennél a videónál. Próbálj másik formátumot."
    if "http error 404" in low:
        return "A videó vagy az oldal nem található (HTTP 404). Ellenőrizd a linket."
    if "unsupported url" in low:
        return "A yt-dlp nem talált támogatott videót. Illeszd be a videó saját oldalának linkjét."
    if "private video" in low:
        return "Ez a videó privát, nem tölthető le."
    if "sign in to confirm your age" in low or "age-restricted" in low or "inappropriate for some users" in low:
        return "Ez a videó korhatáros: csak bejelentkezve nézhető, így a Kapocs nem tudja letölteni."
    if "members-only" in low or "join this channel" in low:
        return "Ez a videó csak a csatorna tagjainak érhető el."
    if "not available in your country" in low or "blocked it in your country" in low:
        return "Ez a videó ebben az országban nem érhető el."
    if "video unavailable" in low or "this video has been removed" in low or "is not available" in low:
        return "A videó nem érhető el (törölték, vagy hibás a link)."
    if "premieres in" in low or "live event will begin" in low:
        return "Ez a videó még nem indult el (bemutató vagy élő adás lesz)."
    if "sign in to confirm you" in low and "bot" in low:
        return ("Az oldal most ellenőrzést kér (azt hiszi, robot vagy). Próbáld újra később; ha tartósan "
                "így marad, frissítsd a yt-dlp-t: " + video_update_hint())
    if "ffmpeg" in low and ("not found" in low or "not installed" in low):
        return "Az átalakításhoz kell az ffmpeg: " + video_install_hint()
    if "no space left" in low:
        return "Elfogyott a hely a lemezen."
    if ("http error 403" in low or "unable to extract" in low
            or "nsig" in low or "signature" in low):
        return ("A yt-dlp nem tudta letölteni a videót erről az oldalról. "
                "Frissítsd a yt-dlp-t (" + video_update_hint() + "), aztán nyomd meg az „Újra” gombot.")
    if ("unable to download" in low or "timed out" in low or "connection" in low
            or "name resolution" in low or "network is unreachable" in low):
        return "Nincs internetkapcsolat, vagy megszakadt. Az „Újra” gombbal ott folytatja, ahol abbamaradt."
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    errs = [ln for ln in lines if ln.startswith("ERROR:")]
    last = (errs or lines or ["ismeretlen hiba"])[-1]
    return "A videó letöltése nem sikerült: " + last.replace("ERROR:", "").strip()[:300]


# ---------------------------------------------------------------- egy videó a Letöltések között
class VideoItem(QObject):
    """A letöltéskezelő listájában ugyanúgy viselkedik, mint egy http-letöltés (Download)."""
    changed = pyqtSignal(object)
    kind = "video"

    FIELDS = ("id", "kind", "url", "fmt", "name", "folder", "path", "total", "done", "state", "error",
              "added", "ended", "source", "note")

    def __init__(self, mgr, **kw):
        super().__init__(mgr)
        self.mgr = mgr
        self.id = str(kw.get("id") or uuid.uuid4().hex[:12])
        self.url = str(kw.get("url") or "")
        self.fmt = str(kw.get("fmt") or "mp4")
        if self.fmt not in VIDEO_FORMATS:
            self.fmt = "mp4"
        self.name = str(kw.get("name") or "")
        self.folder = str(kw.get("folder") or save_dir())
        self.path = str(kw.get("path") or "")
        self.total = int(kw.get("total") or 0)
        self.done = int(kw.get("done") or 0)
        self.state = str(kw.get("state") or "queued")
        self.error = str(kw.get("error") or "")
        self.added = float(kw.get("added") or time.time())
        self.ended = float(kw.get("ended") or 0)
        self.source = str(kw.get("source") or "")
        self.note = str(kw.get("note") or "")
        # a http-letöltés mezői, amelyekre a közös kód hivatkozik
        self.checksum, self.verify, self.reply = "", "", None
        self.referrer, self.ua, self.cookies = "", "", []
        # futás közben
        self.proc = None
        self.speed = 0.0
        self._eta = -1.0
        self._parts_done = 0           # a már kész darabok (pl. a videósáv, ha most a hang jön)
        self._cur_done = 0
        self._cur_total = 0
        self._log = deque(maxlen=40)
        self._buf = b""
        self._stopping = ""            # "pause" | "cancel" | "shutdown": mi miatt állítjuk le
        self._last_emit = 0.0

    # --- a Download-dal közös felület
    @property
    def temp(self) -> str:
        return os.path.join(VIDEO_DIR, self.id)

    @property
    def active(self) -> bool:
        return self.state in ("queued", "running", "waiting")

    @property
    def finished(self) -> bool:
        return self.state in ("done", "error", "cancelled")

    @property
    def label(self) -> str:
        return "MP3 hang" if self.fmt == "mp3" else "MP4 videó"

    def to_dict(self) -> dict:
        d = {f: getattr(self, f) for f in self.FIELDS}
        if self.state == "running":
            d["state"] = "queued"             # újraindításkor folytatja
        return d

    def eta(self) -> float:
        return self._eta if self._eta is not None else -1

    def _emit(self, force=False):
        now = time.monotonic()
        if force or now - self._last_emit > 0.25:
            self._last_emit = now
            self.changed.emit(self)

    # --- indítás
    def start(self):
        if self.proc is not None:
            return
        exe = ytdlp_path()
        if not exe or not ffmpeg_path():
            self.state = "error"
            self.error = "A videó letöltéséhez telepíteni kell: " + video_install_hint()
            self.ended = time.time()
            self.mgr.item_done(self)
            return
        try:
            os.makedirs(self.temp, exist_ok=True)
        except OSError as e:
            self._fail(f"Nem tudom létrehozni az ideiglenes mappát: {e}")
            return
        self.state, self.error, self.note = "running", "", ""
        self.speed, self._eta = 0.0, -1
        self._parts_done = self._cur_done = self._cur_total = 0
        self._log.clear()
        self._buf = b""
        self._stopping = ""
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("LC_ALL", "C.UTF-8")
        p.setProcessEnvironment(env)
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(self._finished)
        p.errorOccurred.connect(self._proc_error)
        self.proc = p
        p.start(exe, ytdlp_args(self.url, self.fmt, self.folder, self.temp))
        self._emit(True)

    # --- a yt-dlp kimenete
    def _read(self):
        if self.proc is None:
            return
        self._buf += bytes(self.proc.readAllStandardOutput())
        *lines, self._buf = self._buf.split(b"\n")
        for raw in lines:
            self._line(raw.decode("utf-8", "replace").rstrip("\r"))

    def _line(self, line: str):
        line = line.strip()
        if not line:
            return
        prog = parse_progress(line)
        if prog is not None:
            done, total, speed, eta = prog
            if total and self._cur_total and total != self._cur_total and done < self._cur_done:
                self._parts_done += self._cur_total            # új darab (pl. a videó után a hang)
            self._cur_done, self._cur_total = done, total or self._cur_total
            self.done = self._parts_done + self._cur_done
            self.total = self._parts_done + self._cur_total
            self.speed = speed
            self._eta = eta if eta is not None else -1
            self.note = ""
            self._emit()
            return
        self._log.append(line)
        if line.startswith(NAME_TAG + " "):
            title = line[len(NAME_TAG) + 1:].strip()
            if title:
                self.name = f"{title}.{self.fmt}"
                self._emit(True)
        elif line.startswith(PATH_TAG + " "):
            self.path = line[len(PATH_TAG) + 1:].strip()
            self.name = os.path.basename(self.path) or self.name
        elif line.startswith(("[Merger]", "[ExtractAudio]", "[VideoRemuxer]", "[VideoConvertor]",
                              "[FixupM3u8]", "[FixupM4a]")):
            self.note = "Átalakítás " + ("MP3-ba…" if self.fmt == "mp3" else "MP4-be…")
            self.speed, self._eta = 0.0, -1
            self._emit(True)

    def _proc_error(self, err):
        if err == QProcess.ProcessError.FailedToStart and self.proc is not None:
            self.proc = None
            self._fail("Nem sikerült elindítani a yt-dlp-t: " + video_install_hint())

    def _finished(self, code, status):
        if self.proc is None:
            return
        if self._buf:
            self._line(self._buf.decode("utf-8", "replace"))
            self._buf = b""
        self.proc.deleteLater()
        self.proc = None
        self.speed, self._eta = 0.0, -1
        reason, self._stopping = self._stopping, ""
        if reason == "pause":
            self.state = "paused"
            self.mgr.item_done(self)
            return
        if reason == "shutdown":
            self.state = "queued"
            return
        if reason == "cancel":
            self._remove_temp()
            return
        if code == 0 and status == QProcess.ExitStatus.NormalExit and self.path and os.path.isfile(self.path):
            try:
                self.total = self.done = os.path.getsize(self.path)
            except OSError:
                pass
            self.state, self.note = "done", ""
            self.ended = time.time()
            self._remove_temp()
            self.mgr.item_done(self)
            return
        self._fail(ytdlp_error_text("\n".join(self._log)))

    def _fail(self, msg):
        self.state, self.error, self.note = "error", msg, ""
        self.ended = time.time()
        self.mgr.item_done(self)

    def _stop(self, reason: str):
        if self.proc is None:
            return False
        self._stopping = reason
        self.proc.terminate()
        if not self.proc.waitForFinished(3000) and self.proc is not None:
            self.proc.kill()
            if self.proc is not None:
                self.proc.waitForFinished(2000)
        return True

    # --- gombok
    def pause(self):
        if self.state == "running" and self._stop("pause"):
            return
        if self.active:
            self.state = "paused"
            self.mgr.item_done(self)

    def resume_(self):
        if self.state in ("paused", "error"):
            self.state, self.error = "queued", ""
            self._emit(True)
            self.mgr.schedule()

    def cancel(self):
        self.state = "cancelled"
        if not self._stop("cancel"):
            self._remove_temp()
        self.state = "cancelled"
        self.ended = time.time()
        self._emit(True)

    def shutdown(self):
        """Kilépéskor: megáll, a következő indításkor onnan folytatja."""
        if self._stop("shutdown"):
            self.state = "queued"

    def _remove_temp(self):
        t = self.temp
        if os.path.dirname(t) == VIDEO_DIR and os.path.isdir(t):
            shutil.rmtree(t, ignore_errors=True)


__all__ = [n for n in list(globals()) if not n.startswith("__")]
