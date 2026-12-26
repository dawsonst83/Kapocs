"""A médiaeszköztár műveletei, felület nélkül: videó, hang, kép, PDF és metaadatok.

Az eredeti fájlhoz egyik sem nyúl. Az új fájl rejtett, félkész néven készül a célmappában, és csak akkor kapja meg a
végleges nevét, ha hibátlanul elkészült; megszakításkor és hibánál a félkész törlődik. Meglévőt nem ír felül.
A videóhoz és a hanghoz az ffmpeg kell, a képekhez és a PDF-hez elég a Qt. Minden háttérszálra való."""
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from PyQt6.QtCore import QBuffer, QIODevice, QMarginsF, QRectF, QSize, QSizeF, Qt
from PyQt6.QtGui import QColor, QImage, QImageIOHandler, QImageReader, QImageWriter, QPageLayout, QPageSize, QPainter, QPdfWriter

from .common import unique_path
from .duplikatum import VIDEO_EXT
from .nyelv import tr
from .tulajdonsagok import _num

AUDIO_EXT = {".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wav", ".wma", ".mka", ".ac3", ".eac3", ".dts"}
PICTURE_EXT = {".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff", ".avif", ".jxl", ".heic", ".heif"}
LOSSY = {"jpg", "webp", "avif", "jxl"}
FORMATS = (("jpg", "JPG"), ("png", "PNG"), ("webp", "WebP"), ("avif", "AVIF"), ("tiff", "TIFF"))
WORKERS = max(1, min(4, os.cpu_count() or 1))              # egyszerre ennyi kép van a memóriában
BIG_IMAGE_MB = 1024                                        # a 200 megapixeles telefonos kép is beférjen


class Cancelled(Exception):
    pass


class MediaError(ValueError):
    """A felhasználónak szóló hiba, a fájl nevével."""

    def __init__(self, text, path=""):
        super().__init__(tr(text) + (f": {os.path.basename(path)}" if path else ""))


def has_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def readable_formats() -> set:
    return {"." + bytes(f).decode().lower() for f in QImageReader.supportedImageFormats()}


def writable_formats() -> list:
    ready = {bytes(f).decode().lower() for f in QImageWriter.supportedImageFormats()}
    return [(fmt, name) for fmt, name in FORMATS if fmt in ready]


_PICTURES = set()


def kind_of(path) -> str:
    """„image”, „video”, „audio” vagy üres: a név alapján, a fájl olvasása nélkül."""
    if not _PICTURES:
        _PICTURES.update(PICTURE_EXT & readable_formats())
    ext = os.path.splitext(path)[1].lower()
    return "image" if ext in _PICTURES else "video" if ext in VIDEO_EXT else "audio" if ext in AUDIO_EXT else ""


def human_error(text) -> str:
    low = text.lower()
    for sign, meaning in (("no space left", "megtelt a meghajtó"), ("permission denied", "ide nem lehet írni"),
                          ("read-only file system", "ez a hely csak olvasható"),
                          ("invalid data found", "a fájl sérült, vagy nem támogatott formátumú"),
                          ("moov atom not found", "a fájl sérült vagy hiányos")):
        if sign in low:
            return tr(meaning)
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return lines[-1][:200] if lines else "ismeretlen hiba"


class Job:
    """Egy futó művelet: megszakítható, és 0–1 között jelzi, hol tart."""

    def __init__(self, progress=None):
        self.stopped, self.running = threading.Event(), set()
        self.guard = threading.Lock()
        self.progress = progress or (lambda _share: None)

    def cancel(self):
        self.stopped.set()
        with self.guard:
            for process in self.running:
                if process.poll() is None:
                    process.kill()

    def check(self):
        if self.stopped.is_set():
            raise Cancelled

    def _start(self, args, **pipes):
        low = ["nice", "-n", "10"] if shutil.which("nice") else []         # közben a gép maradjon használható
        with self.guard:
            self.check()
            process = subprocess.Popen([*low, *args], stdin=subprocess.DEVNULL, **pipes)
            self.running.add(process)
        return process

    def _end(self, process):
        process.wait()
        with self.guard:
            self.running.discard(process)

    def ffmpeg(self, args, seconds=0.0, base=0.0, share=1.0):
        """Futtatás; a folyamat a [base, base + share] szakaszban halad."""
        with tempfile.TemporaryFile() as errors:
            process = self._start(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-nostats", "-y",
                                   "-progress", "pipe:1", *args], stdout=subprocess.PIPE, stderr=errors)
            try:
                for line in process.stdout:
                    if line.startswith(b"out_time_us=") and seconds > 0:
                        done = _num(line[12:].strip().decode()) / 1e6 / seconds
                        self.progress(base + share * max(0.0, min(1.0, done)))
            finally:
                process.stdout.close()
                self._end(process)
            self.check()
            if process.returncode:
                errors.seek(0)
                raise MediaError(human_error(errors.read().decode("utf-8", "replace")))
        self.progress(base + share)

    def measure(self, args) -> int:
        """Hány bájt lenne a kimenet (nem kerül lemezre)."""
        process = self._start(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "quiet", *args, "pipe:1"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        size = 0
        try:
            while chunk := process.stdout.read(1 << 16):
                size += len(chunk)
        finally:
            process.stdout.close()
            self._end(process)
        self.check()
        if process.returncode:
            raise MediaError("a minta nem készült el")
        return size


class Output:
    """Félkész fájl a célmappában; keep() adja meg a végleges nevét."""

    def __init__(self, folder, name):
        stem, ext = os.path.splitext(name)
        self.folder, self.name = folder, name
        self.path = os.path.join(folder, f".{stem[:80]}.{uuid.uuid4().hex[:6]}.resz{ext}")

    def __enter__(self):
        return self

    def keep(self) -> str:
        final = unique_path(self.folder, self.name)
        os.rename(self.path, final)
        return final

    def __exit__(self, *_exc):
        try:
            os.remove(self.path)
        except OSError:
            pass


def stem_of(path) -> str:
    return os.path.splitext(os.path.basename(path))[0]


# ---------------------------------------------------------------- videó és hang
@dataclass
class Clip:
    path: str
    size: int
    seconds: float
    video: dict = None
    audio: list = field(default_factory=list)
    subs: list = field(default_factory=list)
    others: list = field(default_factory=list)
    width: int = 0
    height: int = 0
    fps: float = 0.0
    hdr: bool = False
    turned: int = 0


def clip(path, job=None) -> Clip:
    try:
        size = os.path.getsize(path)
        done = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                               "-show_data_hash", "md5", path], capture_output=True, timeout=30, check=False)
        data = json.loads(done.stdout.decode("utf-8", "replace") or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        data, size = {}, 0
    if job is not None:
        job.check()
    streams = data.get("streams") or []
    found = Clip(path, size, _num((data.get("format") or {}).get("duration")))
    for s in streams:
        kind = s.get("codec_type")
        if kind == "video" and not (s.get("disposition") or {}).get("attached_pic") and found.video is None:
            found.video = s
        elif kind == "audio":
            found.audio.append(s)
        elif kind == "subtitle":
            found.subs.append(s)
        else:
            found.others.append(s)
    if found.video is None and not found.audio:
        raise MediaError("nem olvasható", path)
    if (v := found.video) is not None:
        found.width, found.height = int(_num(v.get("width"))), int(_num(v.get("height")))
        found.turned = next((int(_num(x["rotation"])) % 360 for x in v.get("side_data_list") or [] if "rotation" in x), 0)
        if found.turned in (90, 270):
            found.width, found.height = found.height, found.width
        found.fps = _num(v.get("avg_frame_rate")) or _num(v.get("r_frame_rate")) or 25.0
        found.hdr = v.get("color_transfer") in ("smpte2084", "arib-std-b67")
        found.seconds = found.seconds or _num(v.get("duration"))
    return found


def _has_filter(name, _seen={}) -> bool:           # noqa: B006 – szándékos gyorsítótár
    if "all" not in _seen:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, check=False).stdout
        _seen["all"] = set(re.findall(r"^ [T.][S.] ?(\w+) ", out.decode("utf-8", "replace"), re.M))
    return name in _seen["all"]


def _plain_colours(c) -> str:
    """HDR-videóból (telefon, UHD) hagyományos színek; enélkül fakó, szürkés lenne a kép."""
    if not c.hdr or not (_has_filter("zscale") and _has_filter("tonemap")):
        return ""
    return ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
            "zscale=t=bt709:m=bt709:r=tv,")


def _fit(side) -> str:
    """A rövidebb oldal legfeljebb ennyi képpont; páros méret, mert a kódoló csak azt fogadja el."""
    if not side:
        return "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    return (f"scale='if(gt(iw,ih),-2,trunc(min(iw,{side})/2)*2)':'if(gt(iw,ih),trunc(min(ih,{side})/2)*2,-2)'"
            ":flags=lanczos")


CRF = {"h264": {"good": 21, "middle": 24, "small": 28}, "h265": {"good": 23, "middle": 26, "small": 30}}


def _video_codec(c, options) -> list:
    """Kép kódolása. A HDR-videó mindig H.265: a H.264 a színeit nem tudná megőrizni."""
    vf = ["-vf", _fit(options.get("side"))]
    if options.get("codec") == "h265" or c.hdr:
        depth = "yuv420p10le" if c.hdr or "10" in str(c.video.get("pix_fmt")) else "yuv420p"
        return [*vf, "-c:v", "libx265", "-preset", "medium", "-tag:v", "hvc1", "-pix_fmt", depth,
                "-x265-params", "log-level=error"]
    return [*vf, "-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p"]


def _crf(c, options) -> str:
    return str(CRF["h265" if options.get("codec") == "h265" or c.hdr else "h264"][options.get("quality", "middle")])


def _audio_rate(stream) -> int:
    """bit/s; a már takarékos AAC-hang változatlanul átkerül."""
    rate = int(_num(stream.get("bit_rate")))
    if stream.get("codec_name") == "aac" and 0 < rate <= 200_000:
        return rate
    return 384_000 if int(_num(stream.get("channels"))) > 2 else 160_000


def _audio_codec(c) -> list:
    args = []
    for n, stream in enumerate(c.audio):
        rate = _audio_rate(stream)
        copied = stream.get("codec_name") == "aac" and rate == int(_num(stream.get("bit_rate")))
        args += ["-map", f"0:{stream['index']}", f"-c:a:{n}", "copy"] if copied else [
            "-map", f"0:{stream['index']}", f"-c:a:{n}", "aac", f"-b:a:{n}", str(rate)]
    return args


def _captions(c) -> tuple:
    """(kiterjesztés, a feliratok paraméterei): MKV-ból MKV lesz, hogy a képes feliratok is megmaradjanak."""
    if c.subs and c.path.lower().endswith(".mkv"):
        fonts = ["-map", "0:t?", "-c:t", "copy"] if any(s.get("codec_type") == "attachment" for s in c.others) else []
        return ".mkv", ["-map", "0:s", "-c:s", "copy", *fonts]
    texts = [s for s in c.subs if s.get("codec_name") in ("mov_text", "subrip", "webvtt", "ass", "ssa", "text")]
    return ".mp4", [x for s in texts for x in ("-map", f"0:{s['index']}")] + (["-c:s", "mov_text"] if texts else [])


def compress_videos(job, paths, folder, options) -> list:
    """options: quality (good/middle/small vagy target), target (bájt), side (0: marad), codec (h264/h265)."""
    clips = [clip(p, job) for p in paths]
    whole, base, out = sum(c.seconds for c in clips) or 1, 0.0, []
    for c in clips:
        if c.video is None:
            raise MediaError("ebben nincs kép", c.path)
        share = c.seconds / whole
        ext, captions = _captions(c)
        with Output(folder, f"{stem_of(c.path)} {tr('(kisebb)')}{ext}") as part:
            head = ["-i", c.path, "-map", f"0:{c.video['index']}"]
            tail = [*_audio_codec(c), *captions, "-map_metadata", "0", "-max_muxing_queue_size", "4096",
                    *(["-movflags", "+faststart"] if ext == ".mp4" else []), part.path]
            if options.get("quality") == "target":
                rate = target_rate(c, options["target"])
                with tempfile.TemporaryDirectory() as work:
                    log = os.path.join(work, "menet")
                    for turn in range(4):              # 0: felmérés, 1: kódolás; ha mégis nagyobb lett, kisebbel újra
                        code = _video_codec(c, options)
                        if "libx265" in code:
                            code[-1] += f":pass={min(turn, 1) + 1}:stats={log}"
                        else:
                            code += ["-pass", str(min(turn, 1) + 1), "-passlogfile", log]
                        job.ffmpeg([*head, *code, "-b:v", str(rate), *(
                            ["-an", "-sn", "-f", "null", os.devnull] if turn == 0 else tail)],
                            c.seconds, base + share * (.4 if turn else 0), share * (.6 if turn else .4))
                        made = os.path.getsize(part.path) if turn else 0
                        if turn and made <= options["target"]:
                            break
                        rate = int(rate * .96 * options["target"] / made) if turn else rate
                    else:
                        raise MediaError("ekkora méretbe nem fér bele", c.path)
            else:
                job.ffmpeg([*head, *_video_codec(c, options), "-crf", _crf(c, options), *tail], c.seconds, base, share)
            if os.path.getsize(part.path) >= c.size:
                out.append((c.path, None))             # ezt már nem lehetett kisebbre tömöríteni: nem marad meg
            else:
                out.append((c.path, part.keep()))
        base += share
    return out


def target_rate(c, target) -> int:
    """A kép bitsebessége, hogy a kész fájl a megadott méret alatt maradjon."""
    if c.seconds <= 0:
        raise MediaError("nem ismert a hossza", c.path)
    rate = int(target * 8 * .965 / c.seconds) - sum(map(_audio_rate, c.audio))
    if rate < 60_000:
        raise MediaError("ekkora méretbe nem fér bele", c.path)
    return rate


SAMPLE = 3.0


def estimate_videos(job, paths, options) -> int:
    """Várható méret: a videók három helyéről egy-egy rövid részt a választott beállítással be is kódol."""
    clips = [clip(p, job) for p in paths]
    if options.get("quality") == "target":
        return sum(min(c.size, int(options["target"])) for c in clips if target_rate(c, options["target"]))
    tested, ratio = clips[:4], []
    total = 0
    with ThreadPoolExecutor(3) as pool:
        for c in tested:
            if c.video is None or c.seconds <= 0:
                raise MediaError("nem ismert a hossza", c.path)
            length = min(SAMPLE, c.seconds)
            starts = [0.0] if c.seconds <= 3 * SAMPLE else [c.seconds * k - length / 2 for k in (.2, .5, .8)]
            if len(starts) == 1:
                length = c.seconds
            code = [*_video_codec(c, options), "-crf", _crf(c, options), "-an", "-sn", "-f",
                    "hevc" if options.get("codec") == "h265" or c.hdr else "h264"]
            sizes = list(pool.map(lambda at, c=c, code=code, length=length: job.measure(
                ["-ss", f"{at:.2f}", "-t", f"{length:.2f}", "-i", c.path, "-map", f"0:{c.video['index']}", *code]), starts))
            sound = sum(map(_audio_rate, c.audio)) * c.seconds / 8
            size = sum(sizes) / (len(starts) * length) * c.seconds + sound
            total += min(size, c.size)
            ratio.append(size / max(1, c.size))
    rest = sum(c.size for c in clips[4:])
    return int(total + rest * min(1.0, sum(ratio) / len(ratio)))


COPY_EXT = {"aac": ".m4a", "alac": ".m4a", "mp3": ".mp3", "opus": ".opus", "vorbis": ".ogg", "flac": ".flac",
            "ac3": ".ac3", "eac3": ".eac3", "dts": ".dts"}


def extract_audio(job, paths, folder, options) -> list:
    """options: fmt (copy/mp3/flac), track (hányadik hangsáv, 0-tól)."""
    clips = [clip(p, job) for p in paths]
    whole, base, out = sum(c.seconds for c in clips) or 1, 0.0, []
    for c in clips:
        if not c.audio:
            raise MediaError("ebben nincs hang", c.path)
        stream = c.audio[min(options.get("track", 0), len(c.audio) - 1)]
        codec = stream.get("codec_name", "")
        fmt = options.get("fmt", "copy")
        ext = {"mp3": ".mp3", "flac": ".flac"}.get(fmt) or (
            ".wav" if codec.startswith("pcm_") else COPY_EXT.get(codec, ".mka"))
        code = {"mp3": ["-c:a", "libmp3lame", "-b:a", "192k"], "flac": ["-c:a", "flac"]}.get(fmt, ["-c:a", "copy"])
        with Output(folder, stem_of(c.path) + ext) as part:
            job.ffmpeg(["-i", c.path, "-map", f"0:{stream['index']}", "-vn", *code, "-map_metadata", "0", part.path],
                       c.seconds, base, c.seconds / whole)
            out.append((c.path, part.keep()))
        base += c.seconds / whole
    return out


def estimate_audio(job, paths, options):
    total = 0
    for path in paths:
        c = clip(path, job)
        if not c.audio:
            raise MediaError("ebben nincs hang", path)
        stream = c.audio[min(options.get("track", 0), len(c.audio) - 1)]
        if options.get("fmt") == "mp3":
            total += 24_000 * c.seconds
        elif options.get("fmt") == "flac":
            total += job.measure(["-ss", f"{c.seconds / 3:.2f}", "-t", "10", "-i", path, "-map", f"0:{stream['index']}",
                                  "-c:a", "flac", "-f", "flac"]) / max(.1, min(10, c.seconds)) * c.seconds
        else:
            rate = _num(stream.get("bit_rate")) or _num((stream.get("tags") or {}).get("BPS"))
            if not rate:                               # a tároló nem árulja el: egy részlet alapján
                rate = job.measure(["-ss", f"{c.seconds / 3:.2f}", "-t", "10", "-i", path, "-map",
                                    f"0:{stream['index']}", "-c:a", "copy", "-f", "matroska"]) * 8 / max(
                                        .1, min(10, c.seconds))
            total += rate * c.seconds / 8
    return int(total)


def _gif_args(c, options, start, length) -> list:
    width = options.get("width", 480)
    size = f"scale={min(width, c.width) if width else c.width}:-1:flags=lanczos"
    return ["-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", c.path, "-an", "-sn", "-filter_complex",
            f"[0:{c.video['index']}]{_plain_colours(c)}fps={options.get('fps', 15)},{size},split[a][b];"
            "[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"]


def make_gif(job, paths, folder, options) -> list:
    """options: start, length (mp), width (0: eredeti), fps."""
    c = clip(paths[0], job)
    start, length = _gif_part(c, options)
    with Output(folder, stem_of(c.path) + ".gif") as part:
        job.ffmpeg([*_gif_args(c, options, start, length), "-loop", "0", part.path], length)
        return [(c.path, part.keep())]


def _gif_part(c, options) -> tuple:
    if c.video is None:
        raise MediaError("ebben nincs kép", c.path)
    start = max(0.0, min(options.get("start", 0.0), max(0.0, c.seconds - .2)))
    return start, max(.2, min(options.get("length", 5.0), (c.seconds or 1e9) - start))


def estimate_gif(job, paths, options) -> int:
    c = clip(paths[0], job)
    start, length = _gif_part(c, options)
    probe = min(1.5, length)
    return int(job.measure([*_gif_args(c, options, start + (length - probe) / 2, probe), "-f", "gif"]) / probe * length)


def still(job, path, at, width=360) -> QImage:
    """Egy kocka a videóból az előnézethez."""
    c = clip(path, job)
    with tempfile.TemporaryDirectory() as work:
        out = os.path.join(work, "kocka.png")
        job.ffmpeg(["-ss", f"{max(0.0, min(at, c.seconds - .1)):.2f}", "-i", path, "-map", f"0:{c.video['index']}",
                    "-frames:v", "1", "-vf", f"{_plain_colours(c)}scale={width}:-2", out])
        return QImage(out)


def _joinable(clips) -> bool:
    """Újrakódolás nélkül csak a mindenben azonos (jellemzően ugyanazzal a készülékkel készült) videók fűzhetők össze."""
    def marks(c):
        keys = ("codec_name", "profile", "width", "height", "pix_fmt", "r_frame_rate", "time_base", "extradata_hash")
        sound = ("codec_name", "profile", "sample_rate", "channels", "time_base", "extradata_hash")
        return (c.turned, tuple(str(c.video.get(k)) for k in keys),
                tuple(tuple(str(a.get(k)) for k in sound) for a in c.audio[:1]), os.path.splitext(c.path)[1].lower())
    return len({marks(c) for c in clips}) == 1 and not any("\n" in c.path for c in clips)


def join_videos(job, paths, folder, options) -> list:
    """options: name (a kész fájl neve kiterjesztés nélkül)."""
    clips = [clip(p, job) for p in paths]
    if any(c.video is None for c in clips):
        raise MediaError("ebben nincs kép", next(c for c in clips if c.video is None).path)
    whole = sum(c.seconds for c in clips)
    name = options.get("name") or stem_of(paths[0]) + " " + tr("(összefűzve)")
    if _joinable(clips):
        ext = os.path.splitext(paths[0])[1].lower()
        with Output(folder, name + ext) as part, tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8") as rows:
            for path in paths:
                rows.write("file '" + os.path.abspath(path).replace("'", "'\\''") + "'\n")
            rows.flush()
            job.ffmpeg(["-f", "concat", "-safe", "0", "-i", rows.name, "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
                        *(["-movflags", "+faststart"] if ext in (".mp4", ".mov", ".m4v") else []), part.path], whole)
            return [(paths[0], part.keep())]
    big = max(clips, key=lambda c: c.width * c.height)
    width, height, fps = big.width // 2 * 2, big.height // 2 * 2, min(60.0, max(c.fps for c in clips))
    chain, pads, inputs = [], "", []
    for n, c in enumerate(clips):
        inputs += ["-i", c.path]
        chain.append(f"[{n}:{c.video['index']}]{_plain_colours(c)}scale={width}:{height}:force_original_aspect_ratio="
                     f"decrease:flags=lanczos,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps:.3f},"
                     f"format=yuv420p,setpts=PTS-STARTPTS[v{n}]")
        sound = (f"[{n}:{c.audio[0]['index']}]aresample=48000:async=1,aformat=channel_layouts=stereo,apad,"
                 if c.audio else "anullsrc=r=48000:cl=stereo,")           # néma videó is lehet köztük
        chain.append(f"{sound}atrim=duration={max(.1, c.seconds):.3f},asetpts=PTS-STARTPTS[a{n}]")
        pads += f"[v{n}][a{n}]"
    chain.append(f"{pads}concat=n={len(clips)}:v=1:a=1[v][a]")
    with Output(folder, name + ".mp4") as part:
        job.ffmpeg([*inputs, "-filter_complex", ";".join(chain), "-map", "[v]", "-map", "[a]", "-c:v", "libx264",
                    "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                    part.path], whole)
        return [(paths[0], part.keep())]


def estimate_join(job, paths, _options) -> int:
    clips = [clip(p, job) for p in paths]
    if _joinable(clips):
        return sum(c.size for c in clips)
    size = 0
    for c in clips[:6]:
        length = min(SAMPLE, max(.2, c.seconds))
        big = max(clips, key=lambda c: c.width * c.height)
        size += job.measure(["-ss", f"{max(0, c.seconds / 2 - length / 2):.2f}", "-t", f"{length:.2f}", "-i", c.path, "-map",
                             f"0:{c.video['index']}", "-an", "-vf", f"{_plain_colours(c)}scale={big.width // 2 * 2}:-2",
                             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-f", "h264"]) / length * c.seconds
    tested = sum(c.seconds for c in clips[:6]) or 1
    whole = sum(c.seconds for c in clips)
    return int(size / tested * whole + 24_000 * whole)


# ---------------------------------------------------------------- képek
def read_image(path, side=0) -> QImage:
    """A kép a helyes állásában; side: a hosszabbik oldala legfeljebb ennyi képpont."""
    if QImageReader.allocationLimit() and QImageReader.allocationLimit() < BIG_IMAGE_MB:
        QImageReader.setAllocationLimit(BIG_IMAGE_MB)
    reader = QImageReader(path)
    reader.setDecideFormatFromContent(True)            # a rossz kiterjesztésű képet is megnyitja
    reader.setAutoTransform(True)
    size = reader.size()
    if side and size.isValid() and max(size.width(), size.height()) > side and reader.supportsOption(
            QImageIOHandler.ImageOption.ScaledSize):
        reader.setScaledSize(size.scaled(QSize(side * 2, side * 2), Qt.AspectRatioMode.KeepAspectRatio)
                             if max(size.width(), size.height()) > side * 2 else size)
    image = reader.read()
    if image.isNull():
        raise MediaError("nem olvasható kép", path)
    if side and max(image.width(), image.height()) > side:
        image = image.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return image


def _flat(image) -> QImage:
    """Átlátszóság nélküli formátumhoz fehér háttér."""
    if not image.hasAlphaChannel():
        return image
    flat = QImage(image.size(), QImage.Format.Format_RGB32)
    flat.setColorSpace(image.colorSpace())
    flat.fill(QColor("white"))
    p = QPainter(flat)
    p.drawImage(0, 0, image)
    p.end()
    return flat


def write_image(image, target, fmt, quality=90):
    """target: útvonal vagy QIODevice."""
    writer = QImageWriter(target, fmt.encode())
    if fmt in LOSSY:
        writer.setQuality(quality)
    if fmt == "tiff":
        writer.setCompression(1)
    if not writer.write(_flat(image) if fmt in ("jpg", "bmp") else image):
        raise MediaError(human_error(writer.errorString()))


def _own_format(path) -> str:
    """Amilyen formátumú, olyan maradjon; amit nem lehet írni, abból JPG lesz."""
    ext = os.path.splitext(path)[1][1:].lower()
    ext = {"jpeg": "jpg", "jfif": "jpg", "tif": "tiff"}.get(ext, ext)
    ready = {bytes(f).decode().lower() for f in QImageWriter.supportedImageFormats()}
    return ext if ext in ready else "jpg"


def _each(job, paths, work) -> list:
    """Több képen párhuzamosan; az eredmény a bemenet sorrendjében."""
    done, guard = [0], threading.Lock()

    def one(path):
        job.check()
        result = work(path)
        with guard:
            done[0] += 1
            job.progress(done[0] / len(paths))
        return path, result
    with ThreadPoolExecutor(WORKERS) as pool:
        waiting = [pool.submit(one, p) for p in paths]
        try:
            return [f.result() for f in waiting]
        except BaseException:
            for f in waiting:
                f.cancel()
            raise


def _picture_plan(path, options) -> tuple:
    """(formátum, a kész név) – átméretezés vagy formátumváltás."""
    fmt = options.get("fmt") or _own_format(path)
    tail = f" ({options['side']} px)" if options.get("side") else ""
    return fmt, f"{stem_of(path)}{tail}.{fmt}"


def change_images(job, paths, folder, options) -> list:
    """options: side (a hosszabbik oldal, 0: marad), fmt (üres: marad), quality."""
    def one(path):
        fmt, name = _picture_plan(path, options)
        with Output(folder, name) as part:
            write_image(read_image(path, options.get("side", 0)), part.path, fmt, options.get("quality", 90))
            return part.keep()
    return _each(job, paths, one)


def _spread(paths, most) -> list:
    """Legfeljebb ennyi, egyenletesen elosztott minta."""
    return paths if len(paths) <= most else [paths[len(paths) * n // most] for n in range(most)]


def estimate_images(job, paths, options) -> int:
    tested = _spread(paths, 4)

    def one(path):
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        write_image(read_image(path, options.get("side", 0)), buffer, _picture_plan(path, options)[0],
                    options.get("quality", 90))
        return buffer.size()
    return int(sum(size for _p, size in _each(job, tested, one)) / len(tested) * len(paths))


def _pdf(job, paths, target, options):
    """options: page (a4 / image), margin (mm), dpi."""
    dpi, margin = options.get("dpi", 200), options.get("margin", 0)
    writer = QPdfWriter(target)
    writer.setResolution(300)
    writer.setCreator("Kapocs")
    writer.setTitle(options.get("name", ""))
    p = None
    try:
        for n, path in enumerate(paths):
            job.check()
            whole = options.get("page", "a4") == "a4"
            image = _flat(read_image(path, round((297 if whole else 420) / 25.4 * dpi)))
            wide = image.width() > image.height()
            if whole:
                page = QPageSize(QPageSize.PageSizeId.A4)
            else:                                      # a lap a kép alakját követi, a hosszabbik oldala A4-es
                k = 297 / max(image.width(), image.height())
                page = QPageSize(QSizeF(min(image.width(), image.height()) * k + 2 * margin, 297 + 2 * margin),
                                 QPageSize.Unit.Millimeter, "", QPageSize.SizeMatchPolicy.ExactMatch)
            writer.setPageLayout(QPageLayout(
                page, QPageLayout.Orientation.Landscape if wide else QPageLayout.Orientation.Portrait,
                QMarginsF(margin, margin, margin, margin), QPageLayout.Unit.Millimeter))
            if p is None:
                p = QPainter()
                if not p.begin(writer):
                    raise MediaError("a PDF nem hozható létre ezen a helyen")
            elif not writer.newPage():
                raise MediaError("a PDF írása nem sikerült")
            area = QRectF(0, 0, writer.width(), writer.height())
            size = QSizeF(image.size()).scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
            p.drawImage(QRectF(area.center().x() - size.width() / 2, area.center().y() - size.height() / 2,
                               size.width(), size.height()), image)
            job.progress((n + 1) / len(paths))
    finally:
        if p is not None and p.isActive():
            p.end()


def images_to_pdf(job, paths, folder, options) -> list:
    with Output(folder, (options.get("name") or stem_of(paths[0])) + ".pdf") as part:
        _pdf(job, paths, part.path, options)
        if not os.path.getsize(part.path):
            raise MediaError("a PDF írása nem sikerült")
        return [(paths[0], part.keep())]


def estimate_pdf(job, paths, options) -> int:
    tested = _spread(paths, 3)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    _pdf(job, tested, buffer, options)
    return int(buffer.size() / len(tested) * len(paths))


# ---------------------------------------------------------------- metaadatok
def _orientation(tiff) -> int:
    """A kép állása (1–8) az EXIF-adatból; 1, ha nincs vagy hibás."""
    try:
        order = {b"II": "<", b"MM": ">"}[tiff[:2]]
        at = struct.unpack_from(order + "I", tiff, 4)[0]
        for n in range(struct.unpack_from(order + "H", tiff, at)[0]):
            tag, _kind, _count, value = struct.unpack_from(order + "HHIH", tiff, at + 2 + n * 12)
            if tag == 0x0112:
                return value if 1 <= value <= 8 else 1
    except (KeyError, struct.error):
        pass
    return 1


def _only_orientation(value) -> bytes:
    return b"II*\0\x08\0\0\0" + struct.pack("<HHHIHHI", 1, 0x0112, 3, 1, value, 0, 0)


_SCAN_END = re.compile(rb"\xff+([\x01-\xcf\xd8-\xfe])", re.S)


def strip_jpeg(data) -> bytes:
    """EXIF, hely, XMP, IPTC, megjegyzés, beágyazott előkép és a kép mögé fűzött adat (pl. mozgó fotó) nélkül. A képpontok
    bájtra ugyanazok; a kép állása és a színprofil megmarad."""
    if data[:2] != b"\xff\xd8":
        raise MediaError("nem JPG-kép")
    kept, at, turned = [], 2, 1
    while True:
        while data[at:at + 2] == b"\xff\xff":
            at += 1
        if data[at:at + 2] == b"\xff\xd9":
            kept.append(b"\xff\xd9")
            break
        if data[at:at + 1] != b"\xff" or at + 4 > len(data):
            raise MediaError("sérült JPG-kép")
        mark = data[at + 1]
        end = at + 2 + struct.unpack_from(">H", data, at + 2)[0]
        body = data[at + 4:end]
        if mark == 0xE1 and body[:6] == b"Exif\0\0":
            turned = _orientation(body[6:])
        elif (mark == 0xE0 and body[:5] == b"JFIF\0") or (mark == 0xE2 and body[:12] == b"ICC_PROFILE\0") or (
                mark == 0xEE and body[:5] == b"Adobe") or not (0xE0 <= mark <= 0xEF or mark == 0xFE):
            if mark == 0xDA:                           # a képadat a következő valódi jelölőig tart
                found = _SCAN_END.search(data, end)
                end = found.end() - 2 if found else len(data)
                kept.append(data[at:end])
                if not found:
                    kept.append(b"\xff\xd9")
                    break
                at = end
                continue
            kept.append(data[at:end])
        at = end
    if turned != 1:
        exif = b"Exif\0\0" + _only_orientation(turned)
        place = 1 if kept and kept[0][:2] == b"\xff\xe0" else 0
        kept.insert(place, b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif)
    return b"\xff\xd8" + b"".join(kept)


_PNG_KEEP = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"cICP", b"mDCV", b"cLLI",
             b"sBIT", b"bKGD", b"pHYs", b"acTL", b"fcTL", b"fdAT", b"hIST"}


def strip_png(data) -> bytes:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise MediaError("nem PNG-kép")
    kept, at, turned = [data[:8]], 8, 1
    while at + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, at)
        end = at + 12 + size
        if end > len(data):
            raise MediaError("sérült PNG-kép")
        if kind in _PNG_KEEP:
            kept.append(data[at:end])
        elif kind == b"eXIf":
            turned = _orientation(data[at + 8:at + 8 + size])
        at = end
        if kind == b"IEND":
            break
    if turned != 1:
        exif = _only_orientation(turned)
        kept.insert(2, struct.pack(">I", len(exif)) + b"eXIf" + exif + struct.pack(">I", zlib.crc32(b"eXIf" + exif)))
    return b"".join(kept)


def strip_webp(data) -> bytes:
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise MediaError("nem WebP-kép")
    kept, at, turned = [], 12, 1
    while at + 8 <= len(data):
        kind, size = struct.unpack_from("<4sI", data, at)
        body = data[at + 8:at + 8 + size]
        if len(body) < size:
            raise MediaError("sérült WebP-kép")
        if kind == b"EXIF":
            turned = _orientation(body[6:] if body[:6] == b"Exif\0\0" else body)
        elif kind in (b"VP8X", b"VP8 ", b"VP8L", b"ALPH", b"ANIM", b"ANMF", b"ICCP"):
            kept.append([kind, body])
        at += 8 + size + size % 2
    if kept and kept[0][0] == b"VP8X":
        flags = kept[0][1][0] & ~0x0C | (0x08 if turned != 1 else 0)
        kept[0][1] = bytes([flags]) + kept[0][1][1:]
        if turned != 1:
            kept.append([b"EXIF", _only_orientation(turned)])
    out = b"".join(kind + struct.pack("<I", len(body)) + body + b"\0" * (len(body) % 2) for kind, body in kept)
    return b"RIFF" + struct.pack("<I", len(out) + 4) + b"WEBP" + out


STRIP = {"jpg": strip_jpeg, "jpeg": strip_jpeg, "jfif": strip_jpeg, "png": strip_png, "webp": strip_webp}


def _strip_image(path, folder) -> str:
    stem, ext = os.path.splitext(os.path.basename(path))
    way = STRIP.get(ext[1:].lower())
    fmt = ext[1:].lower() if way else _own_format(path)
    with Output(folder, f"{stem} {tr('(metaadatok nélkül)')}.{fmt}") as part:
        if way is None:                                # ezeket csak újra elmentve lehet megtisztítani
            image = read_image(path)
            for key in image.textKeys():
                image.setText(key, "")
            write_image(image, part.path, fmt, 95)
        else:
            with open(path, "rb") as f:
                clean = way(f.read())
            with open(part.path, "wb") as f:
                f.write(clean)
            if QImageReader(part.path).size() != QImageReader(path).size():
                raise MediaError("nem sikerült megtisztítani", path)
        return part.keep()


def _strip_media(job, path, folder, base, share) -> str:
    """Újrakódolás nélkül; a kamera adatsávja (helyadat) és a borítókép is kimarad, a sávok nyelve megmarad."""
    c = clip(path, job)
    stem, ext = os.path.splitext(os.path.basename(path))
    streams = ([c.video] if c.video else []) + c.audio + c.subs
    maps = [x for s in streams for x in ("-map", f"0:{s['index']}")]
    langs = [x for n, s in enumerate(streams) if (lang := (s.get("tags") or {}).get("language"))
             for x in (f"-metadata:s:{n}", f"language={lang}")]
    with Output(folder, f"{stem} {tr('(metaadatok nélkül)')}{ext}") as part:
        job.ffmpeg(["-i", path, *maps, "-c", "copy", "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1",
                    *langs, "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
                    *(["-movflags", "+faststart"] if ext.lower() in (".mp4", ".mov", ".m4v", ".m4a") else []), part.path],
                   c.seconds, base, share)
        return part.keep()


def remove_metadata(job, paths, folder, _options) -> list:
    pictures = [p for p in paths if kind_of(p) == "image"]
    others = [p for p in paths if p not in pictures]
    out, share = {}, 1 / len(paths)
    for n, path in enumerate(others):
        out[path] = _strip_media(job, path, folder, n * share, share)
    if pictures:
        inner = Job(lambda k: job.progress(share * (len(others) + k * len(pictures))))
        inner.stopped = job.stopped
        out.update(_each(inner, pictures, lambda p: _strip_image(p, folder)))
    return [(p, out[p]) for p in paths]


def estimate_same(_job, paths, _options) -> int:
    return sum(os.path.getsize(p) for p in paths)
