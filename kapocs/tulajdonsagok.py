"""Tulajdonságok ablak a fájlkezelőhöz: név, típus, hely, méret (mappánál a tartalommal), dátumok,
tulajdonos és jogosultságok (a sajátjainál módosítható). Több kijelölt elemnél az összesítés."""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .nyelv import dated, tr

import configparser
import grp as _grp
import pwd as _pwd
import stat as _stat
from PyQt6.QtCore import QFileInfo, QMimeDatabase  # noqa: E402
from . import rejtett  # noqa: E402
from PyQt6.QtWidgets import QFileIconProvider, QFormLayout, QGridLayout  # noqa: E402

HIDDEN_TYPES = "files/hidden_extensions"


def hidden_types(settings):
    return frozenset(settings.value(HIDDEN_TYPES, [], type=list))


PERM_BITS = (("owner", "Tulajdonos", _stat.S_IRUSR, _stat.S_IWUSR, _stat.S_IXUSR),
             ("group", "Csoport", _stat.S_IRGRP, _stat.S_IWGRP, _stat.S_IXGRP),
             ("other", "Mindenki más", _stat.S_IROTH, _stat.S_IWOTH, _stat.S_IXOTH))


def tree_size(paths, stop=None, progress=None) -> tuple:
    """(bájt, fájlok, mappák) – mappák tartalmával; a szimbolikus linkeket nem követi.
    stop(): igaz, ha abba kell hagyni; progress(bájt, fájlok, mappák): időnként hívja."""
    size = files = dirs = 0
    last = time.monotonic()
    stack = []
    for p in paths:
        try:
            st = os.lstat(p)
        except OSError:
            continue
        if _stat.S_ISDIR(st.st_mode):
            stack.append(p)
        else:
            size += st.st_size
            files += 1
    while stack:
        if stop is not None and stop():
            break
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            dirs += 1
                            stack.append(e.path)
                        else:
                            size += e.stat(follow_symlinks=False).st_size
                            files += 1
                    except OSError:
                        continue
        except OSError:
            continue
        if progress is not None and time.monotonic() - last > 0.2:
            last = time.monotonic()
            progress(size, files, dirs)
    return size, files, dirs


def mode_text(mode: int) -> str:
    """rwxr-xr-x (és a szám, pl. 755)."""
    return f"{_stat.filemode(mode)[1:]}  ({mode & 0o777:03o})"


def owner_name(uid: int) -> str:
    try:
        return _pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


def group_name(gid: int) -> str:
    try:
        return _grp.getgrgid(gid).gr_name
    except KeyError:
        return str(gid)


def read_only_fs(path: str) -> bool:
    """Csak olvashatóan csatolt meghajtón van-e (pl. írásvédett pendrive)?"""
    try:
        return bool(os.statvfs(path).f_flag & os.ST_RDONLY)
    except OSError:
        return False


def size_text(n: int) -> str:
    # csak az ezreseket választja el szóközzel (a „2,1 GB” tizedesvesszője marad)
    return f"{human_size(n)}  ({format(int(n), ',').replace(',', ' ')} bájt)"


# ---------------------------------------------------------------- videó / hang adatai (ffprobe)
CODECS = {"h264": "H.264 (AVC)", "hevc": "H.265 (HEVC)", "av1": "AV1", "vp9": "VP9", "vp8": "VP8",
          "mpeg4": "MPEG-4", "mpeg2video": "MPEG-2", "msmpeg4v3": "DivX 3", "theora": "Theora",
          "aac": "AAC", "ac3": "Dolby Digital (AC-3)", "eac3": "Dolby Digital Plus (E-AC-3)",
          "dts": "DTS", "truehd": "Dolby TrueHD", "opus": "Opus", "mp3": "MP3", "mp2": "MP2",
          "flac": "FLAC", "vorbis": "Vorbis", "alac": "ALAC", "pcm_s16le": "PCM (WAV)",
          "pcm_s24le": "PCM 24 bit (WAV)", "subrip": "SRT", "ass": "ASS", "hdmv_pgs_subtitle": "PGS",
          "dvd_subtitle": "VobSub", "mov_text": "MP4 felirat", "webvtt": "WebVTT"}
LANGS = {"hun": "magyar", "eng": "angol", "ger": "német", "deu": "német", "fre": "francia", "fra": "francia",
         "spa": "spanyol", "ita": "olasz", "rus": "orosz", "jpn": "japán", "pol": "lengyel", "cze": "cseh",
         "ces": "cseh", "slo": "szlovák", "slk": "szlovák", "rum": "román", "ron": "román", "por": "portugál",
         "dut": "holland", "nld": "holland", "swe": "svéd", "nor": "norvég", "dan": "dán", "fin": "finn",
         "tur": "török", "gre": "görög", "ell": "görög", "chi": "kínai", "zho": "kínai", "kor": "koreai",
         "ukr": "ukrán", "hrv": "horvát", "srp": "szerb", "bul": "bolgár", "ara": "arab", "heb": "héber",
         "hin": "hindi", "tha": "thai", "vie": "vietnámi", "ind": "indonéz"}
COLOR = {"bt709": "BT.709", "bt2020nc": "BT.2020", "bt2020c": "BT.2020", "bt470bg": "BT.601 (PAL)",
         "smpte170m": "BT.601 (NTSC)", "smpte240m": "SMPTE 240M"}
CHANNELS = {1: "mono", 2: "sztereó", 6: "5.1", 8: "7.1"}
MONTHS = ("január", "február", "március", "április", "május", "június", "július", "augusztus",
          "szeptember", "október", "november", "december")
DAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")
PROBE_TIMEOUT = 20


def probe_media(path: str):
    """Az ffprobe JSON-kimenete (formátum + sávok), vagy None (nincs ffprobe / nem médiafájl)."""
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                              path], capture_output=True, timeout=PROBE_TIMEOUT, check=False).stdout
        data = json.loads(out.decode("utf-8", "replace") or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return data if data.get("streams") else None


def _num(v, default=0.0) -> float:
    try:
        if isinstance(v, str) and "/" in v:
            a, b = v.split("/", 1)
            return float(a) / float(b) if float(b) else default
        return float(v)
    except (TypeError, ValueError):
        return default


def duration_text(sec) -> str:
    sec = int(round(_num(sec)))
    return f"{sec // 3600}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"


def bitrate_text(bps) -> str:
    b = _num(bps)
    if b >= 1e6:
        return f"{b / 1e6:.2f} Mbit/s".replace(".", ",")
    return f"{b / 1e3:.0f} kbit/s"


def quality_text(w: int, h: int) -> str:
    """A felbontás szokásos neve. A szélességet is nézi: a mozis (pl. 1920×800) is Full HD."""
    if w >= 7600 or h >= 4300:
        return "8K"
    if w >= 3800 or h >= 2100:
        return "4K UHD (2160p)"
    if w >= 2500 or h >= 1400:
        return "QHD (1440p)"
    if w >= 1900 or h >= 1060:
        return "Full HD (1080p)"
    if w >= 1260 or h >= 700:
        return "HD (720p)"
    if h >= 560:
        return "SD (576p)"
    return f"SD ({h}p)" if h else "SD"


def lang_text(tags) -> str:
    code = str((tags or {}).get("language") or "").lower()
    return "" if code in ("", "und") else LANGS.get(code, code)


def _hdr(v: dict) -> str:
    for sd in v.get("side_data_list") or []:
        if "DOVI" in str(sd.get("side_data_type", "")):
            return "Dolby Vision"
    trc = v.get("color_transfer", "")
    if trc == "smpte2084":
        return "HDR10"
    if trc == "arib-std-b67":
        return "HLG"
    return ""


def _bits(pix_fmt: str) -> int:
    m = re.search(r"p(\d{2})(le|be)?$", pix_fmt or "")
    return int(m.group(1)) if m else 8


def date_text(iso: str) -> str:
    """2025-10-14T13:34:00Z → 2025. október 14., kedd, 13:34 (helyi idő)."""
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if dt.tzinfo is not None:
        dt = dt.astimezone()
    return dated("full", dt, f"{dt.year}. {MONTHS[dt.month - 1]} {dt.day}., {DAYS[dt.weekday()]}, {dt:%H:%M}")


def _audio_line(a: dict) -> str:
    codec = CODECS.get(a.get("codec_name", ""), (a.get("codec_name") or "").upper())
    ch = int(_num(a.get("channels"), 0))
    parts = [codec]
    if ch:
        parts.append(CHANNELS.get(ch, f"{ch} csatorna"))
    if a.get("sample_rate"):
        parts.append(f"{_num(a['sample_rate']) / 1000:g} kHz".replace(".", ","))
    lang = lang_text(a.get("tags"))
    return " · ".join(parts) + (f" · {lang}" if lang else "")


def media_rows(data: dict):
    """(cím, [(felirat, szöveg), …]) a Tulajdonságok ablakhoz; None, ha nincs mit mutatni."""
    if not data:
        return None
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    video = [s for s in streams if s.get("codec_type") == "video"
             and not (s.get("disposition") or {}).get("attached_pic")]       # a borítókép nem videó
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    subs = [s for s in streams if s.get("codec_type") == "subtitle"]
    dur = _num(fmt.get("duration")) or max((_num(s.get("duration")) for s in streams), default=0)
    rows = []
    if video:
        v = video[0]
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        q = quality_text(w, h)
        hdr = _hdr(v)
        rows.append(("Minőség", q + (f" · {hdr}" if hdr else "")))
        rows.append(("Méretek", f"{w} × {h}"))
    if dur:
        rows.append(("Időtartam", duration_text(dur)))
    if fmt.get("bit_rate"):
        rows.append(("Bitsebesség", bitrate_text(fmt["bit_rate"])))
    if video:
        v = video[0]
        codec = CODECS.get(v.get("codec_name", ""), (v.get("codec_name") or "").upper())
        if v.get("profile"):
            codec += f", {v['profile']}"
        rows.append(("Videokódoló", codec))
        fps = _num(v.get("avg_frame_rate")) or _num(v.get("r_frame_rate"))
        if fps:
            rows.append(("Képkockaszám", f"{fps:.3f}".rstrip("0").rstrip(".").replace(".", ",") + " fps"))
        dar = v.get("display_aspect_ratio") or ""
        if w and h:
            ratio = f"{w / h:.2f}:1".replace(".", ",")
            rows.append(("Méretarány", f"{dar} ({ratio})" if dar and dar != "0:1" else ratio))
        if v.get("pix_fmt"):
            rows.append(("Képpontformátum", f"{v['pix_fmt']} ({_bits(v['pix_fmt'])} bit)"))
        cs = v.get("color_space") or v.get("color_primaries") or ""
        if cs:
            rows.append(("Színtér", COLOR.get(cs, cs)))
    for i, a in enumerate(audio):
        rows.append(("Hang" if i == 0 else "", _audio_line(a)))
    if subs:
        langs = [lang_text(s.get("tags")) or CODECS.get(s.get("codec_name", ""), "?") for s in subs]
        rows.append(("Feliratok", ", ".join(dict.fromkeys(langs))))
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    if not video:                                     # zene: előadó, cím, album
        for key, label in (("artist", "Előadó"), ("title", "Cím"), ("album", "Album"), ("date", "Év")):
            if tags.get(key):
                rows.append((label, str(tags[key])))
    created = date_text(tags.get("creation_time", "")) if tags.get("creation_time") else ""
    if created:
        rows.append(("Felvétel dátuma", created))
    if not rows:
        return None
    return ("Videó" if video else "Hang"), rows


def _desktop_dirs():
    home = os.path.expanduser("~")
    xdg = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    bases = [os.path.join(home, ".local/share"), os.path.join(home, ".local/share/flatpak/exports/share"), "/var/lib/flatpak/exports/share"] + [d for d in xdg.split(":") if d]
    out = []
    for b in bases:
        ad = os.path.join(b, "applications")
        if os.path.isdir(ad) and ad not in out:
            out.append(ad)
    return out


def _read_desktop(did, app_dirs=None):
    if not did:
        return "", ""
    if not did.endswith(".desktop"):
        did += ".desktop"
    rel = did.replace("-", "/")
    for d in (app_dirs if app_dirs is not None else _desktop_dirs()):
        for cand in (os.path.join(d, did), os.path.join(d, rel)):
            if os.path.isfile(cand):
                cp = configparser.ConfigParser(interpolation=None, strict=False)
                try:
                    cp.read(cand, encoding="utf-8")
                except (OSError, configparser.Error):
                    continue
                if cp.has_section("Desktop Entry"):
                    sec = cp["Desktop Entry"]
                    lang = (os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "hu").split(".")[0].lower()
                    keys = [f"name[{lang}]", f"name[{lang.split(chr(95))[0]}]", "name[hu]", "name"]
                    name = next((sec.get(k) for k in keys if sec.get(k)), "")
                    if name:
                        return name.strip(), (sec.get("icon") or "").strip()
    return did[:-8], ""


def _default_desktop_id(mime):
    exe = shutil.which("xdg-mime")
    if exe:
        try:
            out = subprocess.run([exe, "query", "default", mime], capture_output=True, text=True, timeout=2, check=False).stdout.strip()
            if out:
                return out.split(";")[0].strip()
        except (OSError, subprocess.SubprocessError):
            pass
    home = os.path.expanduser("~")
    for path in (os.path.join(home, ".config/mimeapps.list"), os.path.join(home, ".local/share/applications/mimeapps.list"), "/etc/xdg/mimeapps.list", "/usr/share/applications/mimeapps.list"):
        if not os.path.isfile(path):
            continue
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            cp.read(path, encoding="utf-8")
        except (OSError, configparser.Error):
            continue
        for sec in ("Default Applications", "Added Associations"):
            if cp.has_section(sec) and cp[sec].get(mime):
                first = cp[sec][mime].split(";")[0].strip()
                if first:
                    return first
    return ""


def associated_app(mime, app_dirs=None):
    if not mime:
        return "", ""
    mt = QMimeDatabase().mimeTypeForName(mime)
    chain = [mime]
    if mt.isValid():
        for parent in mt.parentMimeTypes():
            if parent != "application/octet-stream" and parent not in chain:
                chain.append(parent)
    for m in chain:
        did = _default_desktop_id(m)
        if did:
            return _read_desktop(did, app_dirs=app_dirs)
    return "", ""


def _when(dt) -> str:
    return dt.toString("yyyy.MM.dd. HH:mm:ss") if dt is not None and dt.isValid() else "–"


class PropertiesDialog(QDialog):
    _sized = pyqtSignal(int, int, int, bool)          # háttérszálból: bájt, fájlok, mappák, kész-e
    _media = pyqtSignal(object)                       # háttérszálból: media_rows() eredménye

    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self.paths = [os.path.abspath(p) for p in paths]
        self._stop = False
        self.perm_boxes = {}
        self.setMinimumWidth(540)
        lay = QVBoxLayout(self)
        single = len(self.paths) == 1
        p = self.paths[0]
        info = QFileInfo(p)
        self.setWindowTitle(f"Tulajdonságok – {info.fileName() or p}" if single
                            else f"Tulajdonságok – {len(self.paths)} elem")

        head = QHBoxLayout()
        icon = QLabel()
        ic = QFileIconProvider().icon(info) if single else QIcon.fromTheme("document-multiple")
        icon.setPixmap(ic.pixmap(48, 48))
        head.addWidget(icon)
        title = QLabel(info.fileName() or p if single else f"{len(self.paths)} kijelölt elem")
        f = title.font()
        f.setPointSizeF(f.pointSizeF() * 1.25)
        f.setBold(True)
        title.setFont(f)
        title.setWordWrap(True)
        title.setTextFormat(Qt.TextFormat.PlainText)         # a fájlnévben lehet < vagy &
        title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        head.addWidget(title, 1)
        lay.addLayout(head)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        def row(label, text):
            lab = QLabel(text)
            lab.setTextFormat(Qt.TextFormat.PlainText)        # fájlnevek, utak: nem HTML
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(f"{label}:", lab)
            return lab

        folders = [x for x in self.paths if os.path.isdir(x) and not os.path.islink(x)]
        if single:
            if info.isSymLink():
                kind = "Szimbolikus link"
            elif info.isDir():
                kind = "Mappa"
            else:
                mt = QMimeDatabase().mimeTypeForFile(p)
                kind = f"{mt.comment()}  ({mt.name()})"
            row("Típus", kind)
            if info.isSymLink():
                row("Ide mutat", info.symLinkTarget() or os.readlink(p))
            elif info.isFile():
                app_name, app_icon = associated_app(mt.name())
                self._add_app_row(form, row, app_name, app_icon)
        else:
            row("Típus", f"{len(folders)} mappa, {len(self.paths) - len(folders)} fájl"
                if folders else f"{len(self.paths)} fájl")
        parents = {os.path.dirname(x) for x in self.paths}
        row("Hely", parents.pop() if len(parents) == 1 else "Több mappa")
        self.size_lab = row("Méret", "Számolás…" if folders else "")
        self.count_lab = row("Tartalom", "Számolás…") if folders else None
        try:
            du = shutil.disk_usage(os.path.dirname(p) or p)
            row("Szabad hely", f"{human_size(du.free)} a {human_size(du.total)}-ból")
        except OSError:
            pass
        if single:
            row("Létrehozva", _when(info.birthTime()))
            row("Módosítva", _when(info.lastModified()))
            row("Megnyitva", _when(info.lastRead()))
        self.hidden_type = None
        ext = os.path.splitext(info.fileName())[1].casefold()
        if single and info.isFile() and not info.isSymLink() and len(ext) > 1:
            from . import nyelv
            self.extension = ext
            self.type_settings = getattr(getattr(parent, "ctrl", None), "settings", None)
            if self.type_settings is None:
                self.type_settings = QSettings(APP_ID, APP_ID)
            label = {"hu": "Rejtett", "en": "Hidden", "de": "Ausgeblendet"}[nyelv.language]
            hint = {"hu": "Minden {ext} fájl a Kapocsban",
                    "en": "All {ext} files in Kapocs",
                    "de": "Alle {ext}-Dateien in Kapocs"}[nyelv.language]
            self.hidden_type = QCheckBox(hint.format(ext=ext.replace("&", "&&")) + "  (Ctrl+H)")
            self.hidden_type.setChecked(ext in hidden_types(self.type_settings))
            form.addRow(label + ":", self.hidden_type)
        self.hide_box = None
        if single and info.isDir() and info.fileName():
            self.hide_box = QCheckBox("Csak a rejtett fájlokkal együtt látszik  (Ctrl+H)")
            self.was_hidden = rejtett.hidden(p)
            dotted = info.fileName().startswith(".")
            self.hide_box.setChecked(self.was_hidden or dotted)
            if dotted:
                self.hide_box.setText("A ponttal kezdődő neve miatt rejtett")
            self.hide_box.setEnabled(not dotted and os.access(os.path.dirname(p), os.W_OK))
            form.addRow("Rejtett:", self.hide_box)
        lay.addLayout(form)

        # --- videó / hang adatai (egy médiafájlnál, a háttérben: hálózati meghajtón lassú lehet)
        self.media_box = None
        self.media_form = None
        mime = QMimeDatabase().mimeTypeForFile(p).name() if single and info.isFile() else ""
        if mime.startswith(("video/", "audio/")):
            self.media_box = QGroupBox("Videó" if mime.startswith("video/") else "Hang")
            self.media_form = QFormLayout(self.media_box)
            self.media_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
            self.media_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            wait = QLabel("Beolvasás…" if shutil.which("ffprobe") else
                          "A videó adataihoz telepíteni kell az ffmpeg csomagot.")
            self.media_form.addRow(wait)
            lay.addWidget(self.media_box)
            self._media.connect(self._on_media)
            if shutil.which("ffprobe"):
                threading.Thread(target=self._probe, args=(p,), daemon=True).start()

        # --- jogosultságok (egy elemnél)
        self.mode = None
        if single:
            try:
                st = os.lstat(p)
            except OSError:
                st = None
            if st is not None and not _stat.S_ISLNK(st.st_mode):
                self.mode = _stat.S_IMODE(st.st_mode)
                box = QGroupBox("Jogosultságok")
                g = QGridLayout(box)
                g.addWidget(QLabel(f"Tulajdonos: <b>{owner_name(st.st_uid)}</b>   "
                                   f"Csoport: <b>{group_name(st.st_gid)}</b>"), 0, 0, 1, 4)
                isdir = _stat.S_ISDIR(st.st_mode)
                for c, t in enumerate(("Olvasás", "Írás", "Belépés" if isdir else "Futtatás"), start=1):
                    g.addWidget(QLabel(t), 1, c)
                ro = read_only_fs(p)
                mine = (st.st_uid == os.getuid() or os.geteuid() == 0) and not ro
                for r, (key, label, rb, wb, xb) in enumerate(PERM_BITS, start=2):
                    g.addWidget(QLabel(label), r, 0)
                    for c, bit in enumerate((rb, wb, xb), start=1):
                        cb = QCheckBox()
                        cb.setChecked(bool(self.mode & bit))
                        cb.setEnabled(mine)
                        cb.toggled.connect(self._perm_changed)
                        self.perm_boxes[bit] = cb
                        g.addWidget(cb, r, c)
                self.mode_lab = QLabel(mode_text(self.mode))
                g.addWidget(self.mode_lab, 5, 0, 1, 4)
                if not mine:
                    note = QLabel("Csak olvasható meghajtón van, a jogosultságai nem módosíthatók."
                                  if ro else "Ez nem a te fájlod, a jogosultságait csak a tulajdonosa "
                                  "(vagy a rendszergazda) módosíthatja.")
                    note.setWordWrap(True)
                    g.addWidget(note, 6, 0, 1, 4)
                lay.addWidget(box)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        self._sized.connect(self._on_sized)
        if folders:
            threading.Thread(target=self._measure, daemon=True).start()
        else:
            self._on_sized(*tree_size(self.paths), True)

    @staticmethod
    def _add_app_row(form, row, app_name, app_icon):
        if not app_name:
            row("Társítva", "Nincs társítva")
            return
        ic = QIcon.fromTheme(app_icon) if app_icon else QIcon()
        if ic.isNull():
            row("Társítva", app_name)
            return
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        ic_lab = QLabel()
        ic_lab.setPixmap(ic.pixmap(16, 16))
        h.addWidget(ic_lab)
        txt = QLabel(app_name)
        txt.setTextFormat(Qt.TextFormat.PlainText)
        txt.setWordWrap(True)
        txt.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        h.addWidget(txt, 1)
        form.addRow("Társítva:", box)

    # --- méret a háttérben
    def _measure(self):
        def emit(s, f, d, done=False):
            try:
                self._sized.emit(s, f, d, done)
            except RuntimeError:                     # az ablakot közben bezárták
                self._stop = True
        res = tree_size(self.paths, stop=lambda: self._stop, progress=emit)
        emit(*res, True)

    def _on_sized(self, size, files, dirs, done):
        self.size_lab.setText(size_text(size) + ("" if done else "  …"))
        if self.count_lab is not None:
            self.count_lab.setText(tr(f"{files} fájl, {dirs} mappa") + ("" if done else "  …"))

    def done(self, r):
        self._stop = True
        super().done(r)

    # --- videó / hang
    def _probe(self, path):
        res = media_rows(probe_media(path))
        try:
            self._media.emit(res)
        except RuntimeError:                         # az ablakot közben bezárták
            pass

    def _on_media(self, res):
        f = self.media_form
        while f.rowCount():
            f.removeRow(0)
        if not res:
            lab = QLabel("Nem sikerült kiolvasni az adatait.")
            f.addRow(lab)
        else:
            title, rows = res
            self.media_box.setTitle(title)
            for label, text in rows:
                lab = QLabel(text)
                lab.setTextFormat(Qt.TextFormat.PlainText)
                lab.setWordWrap(True)
                lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                f.addRow(f"{label}:" if label else "", lab)
        # Az ffprobe után létrejövő sorok a párbeszédablak színeit kapják.
        for child in self.media_box.findChildren(QLabel):
            child.setPalette(self.palette())
        QTimer.singleShot(0, self._fit_height)          # az új sorok elrendezése után

    # --- a tördelt sorok ne vágódjanak le (nagy betűméretnél a Qt alulbecsüli a magasságot)
    def _fit_height(self):
        lay = self.layout()
        lay.activate()
        h = lay.totalHeightForWidth(self.width())
        if h > 0:
            self.setMinimumHeight(h)
            if self.height() < h:
                self.resize(self.width(), h)

    def showEvent(self, e):
        super().showEvent(e)
        from PyQt6.QtGui import QPalette, QColor
        role = QPalette.ColorRole
        palette = self.palette()
        background = palette.color(role.Window)
        foreground = palette.color(role.WindowText)
        if abs(background.lightness() - foreground.lightness()) < 100:
            foreground = QColor("#20252b" if background.lightness() >= 128 else "#f2f5f8")
        # A Qt a nem explicit szerepköröket az alkalmazás üvegtémájából örökölné.
        palette.setColor(role.WindowText, foreground)
        self.setPalette(palette)
        for child in self.findChildren(QWidget):
            if isinstance(child, (QLabel, QGroupBox, QCheckBox)):
                child.setPalette(palette)
        QTimer.singleShot(0, self._fit_height)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if e.oldSize().width() != e.size().width():
            QTimer.singleShot(0, self._fit_height)

    # --- jogosultságok
    def new_mode(self) -> int:
        m = self.mode & ~0o777
        for bit, cb in self.perm_boxes.items():
            if cb.isChecked():
                m |= bit
        return m

    def _perm_changed(self, *_):
        self.mode_lab.setText(mode_text(self.new_mode()))

    def accept(self):
        if self.mode is not None and self.perm_boxes:
            m = self.new_mode()
            if m != self.mode:
                try:
                    os.chmod(self.paths[0], m)
                except OSError as e:
                    QMessageBox.warning(self, APP_NAME, f"Nem sikerült módosítani a jogosultságokat:\n"
                                                        f"{e.strerror or e}")
                    return
        if self.hide_box is not None and self.hide_box.isEnabled() and self.hide_box.isChecked() != self.was_hidden:
            try:
                rejtett.mark(self.paths[0], self.hide_box.isChecked())
            except OSError as e:
                QMessageBox.warning(self, APP_NAME, f"Nem sikerült módosítani a mappa láthatóságát:\n{e.strerror or e}")
                return
        if self.hidden_type is not None:
            extensions = set(hidden_types(self.type_settings))
            if self.hidden_type.isChecked():
                extensions.add(self.extension)
            else:
                extensions.discard(self.extension)
            self.type_settings.setValue(HIDDEN_TYPES, sorted(extensions))
            self.type_settings.sync()
        super().accept()


__all__ = [n for n in list(globals()) if not n.startswith("__")]
