"""A médiaeszköztár műveletei valódi fájlokon: videó, hang, GIF, összefűzés, képek, PDF, metaadatok."""
import json
import os
import shutil
import struct
import subprocess
import threading
import time

import pytest
from PyQt6.QtCore import QSize
from PyQt6.QtGui import QColor, QImage, QImageReader

from kapocs import mediamuvelet as mm

need = pytest.mark.skipif(not mm.has_ffmpeg(), reason="nincs ffmpeg")


def ff(*args):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *args], check=True)


def video(path, seconds=2, size="320x240", rate=25, sound=True, extra=(), source="testsrc2"):
    ff("-f", "lavfi", "-t", str(seconds), "-i", f"{source}=s={size}:r={rate}",
       *(["-f", "lavfi", "-t", str(seconds), "-i", "sine=440"] if sound else []), "-c:v", "libx264", "-crf", "10", "-preset",
       "ultrafast", "-pix_fmt", "yuv420p", *(["-c:a", "aac"] if sound else []), *extra, path)
    return path


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                         capture_output=True, check=True).stdout
    return json.loads(out)


def picture(path, w=1600, h=1200, fmt=None):
    image = QImage(w, h, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    for x in range(0, w, 7):
        for y in range(0, h, 40):
            image.setPixelColor(x, y, QColor((x * 7) % 256, (y * 3) % 256, 90))
    assert image.save(path, fmt)
    return path


def left_over(folder):
    return [n for n in os.listdir(folder) if n.startswith(".")]


# ---------------------------------------------------------------- videó és hang
@need
def test_videotomorites(app, tmp):
    src = video(os.path.join(tmp, "film.mp4"), 3, "1280x720")
    seen, before = [], open(src, "rb").read()
    options = dict(quality="small", side=480, codec="h264")
    guess = mm.estimate_videos(mm.Job(), [src], options)
    [(source, out)] = mm.compress_videos(mm.Job(seen.append), [src], tmp, options)
    c = mm.clip(out)
    assert source == src and os.path.basename(out) == "film (kisebb).mp4"
    assert (c.width, c.height) == (854, 480) and len(c.audio) == 1 and abs(c.seconds - 3) < .2
    assert c.size < os.path.getsize(src) and seen[-1] == pytest.approx(1) and seen == sorted(seen)
    assert .6 < guess / c.size < 1.6                                  # a becslés is használható
    assert open(src, "rb").read() == before and not left_over(tmp)


@need
def test_allo_video_es_h265(app, tmp):
    src = video(os.path.join(tmp, "allo.mp4"), 1, "720x1280")
    [(_s, out)] = mm.compress_videos(mm.Job(), [src], tmp, dict(quality="middle", side=360, codec="h265"))
    c = mm.clip(out)
    assert (c.width, c.height) == (360, 640) and c.video["codec_name"] == "hevc"


@need
def test_adott_meret_ala(app, tmp):
    src = video(os.path.join(tmp, "film.mp4"), 6, "640x480", extra=("-x264-params", "keyint=25"), source="mandelbrot")
    if os.path.getsize(src) < 500_000:
        pytest.skip("túl kicsi a minta")
    for codec in ("h264", "h265"):
        [(_s, out)] = mm.compress_videos(mm.Job(), [src], tmp, dict(quality="target", target=400_000, codec=codec))
        assert out and os.path.getsize(out) <= 400_000
    with pytest.raises(mm.MediaError):
        mm.compress_videos(mm.Job(), [src], tmp, dict(quality="target", target=20_000))


@need
def test_ami_nem_lesz_kisebb_nem_marad_meg(app, tmp):
    src = os.path.join(tmp, "kicsi.mp4")
    ff("-f", "lavfi", "-i", "testsrc2=s=320x240:d=2", "-c:v", "libx264", "-crf", "45", src)
    assert mm.compress_videos(mm.Job(), [src], tmp, dict(quality="good")) == [(src, None)]
    assert os.listdir(tmp) == ["kicsi.mp4"]


@need
def test_feliratok_megmaradnak(app, tmp):
    srt = os.path.join(tmp, "f.srt")
    open(srt, "w", encoding="utf-8").write("1\n00:00:00,000 --> 00:00:01,000\nŐszi felirat\n")
    src = os.path.join(tmp, "film.mkv")
    ff("-f", "lavfi", "-i", "testsrc2=s=640x480:d=2", "-i", srt, "-c:v", "libx264", "-crf", "5", "-c:s", "srt",
       "-metadata:s:s:0", "language=hun", src)
    [(_s, out)] = mm.compress_videos(mm.Job(), [src], tmp, dict(quality="small"))
    assert out.endswith(".mkv") and mm.clip(out).subs[0]["tags"]["language"] == "hun"


@need
def test_megszakitas_utan_nem_marad_felkesz(app, tmp):
    src = video(os.path.join(tmp, "film.mp4"), 15, "1920x1080")
    job, result = mm.Job(), []

    def work():
        try:
            mm.compress_videos(job, [src], tmp, dict(quality="good", codec="h265"))
        except mm.Cancelled:
            result.append("megszakítva")
    thread = threading.Thread(target=work)
    thread.start()
    end = time.monotonic() + 10
    while not left_over(tmp) and time.monotonic() < end:
        time.sleep(.02)
    job.cancel()
    thread.join(10)
    assert result == ["megszakítva"] and os.listdir(tmp) == ["film.mp4"] and not job.running


@need
def test_hang_kinyerese(app, tmp):
    src = video(os.path.join(tmp, "film.mp4"))
    for fmt, name, codec in (("copy", "film.m4a", "aac"), ("mp3", "film.mp3", "mp3"), ("flac", "film.flac", "flac")):
        guess = mm.estimate_audio(mm.Job(), [src], dict(fmt=fmt))
        [(_s, out)] = mm.extract_audio(mm.Job(), [src], tmp, dict(fmt=fmt))
        c = mm.clip(out)
        assert os.path.basename(out) == name and c.video is None and c.audio[0]["codec_name"] == codec
        assert .4 < guess / c.size < 2.5
    [(_s, again)] = mm.extract_audio(mm.Job(), [src], tmp, dict(fmt="mp3"))
    assert os.path.basename(again) == "film (1).mp3"                  # meglévőt nem ír felül
    mute = video(os.path.join(tmp, "nema.mp4"), 1, sound=False)
    with pytest.raises(mm.MediaError, match="nincs hang"):
        mm.extract_audio(mm.Job(), [mute], tmp, {})


@need
def test_gif(app, tmp):
    src = video(os.path.join(tmp, "film.mp4"), 4)
    options = dict(start=1.0, length=2.0, width=160, fps=10)
    guess = mm.estimate_gif(mm.Job(), [src], options)
    [(_s, out)] = mm.make_gif(mm.Job(), [src], tmp, options)
    reader = QImageReader(out)
    assert reader.size() == QSize(160, 120) and reader.imageCount() == 20 and reader.loopCount() == -1
    assert .5 < guess / os.path.getsize(out) < 2
    frame = mm.still(mm.Job(), src, 2.0, 160)
    assert frame.width() == 160 and not mm.still(mm.Job(), src, 99.0).isNull()


@need
def test_osszefuzes_ujrakodolas_nelkul(app, tmp):
    a = video(os.path.join(tmp, "a'b.mp4"), 1)
    b = video(os.path.join(tmp, "c d.mp4"), 2)
    [(_s, out)] = mm.join_videos(mm.Job(), [a, b], tmp, dict(name="Nyaralás"))
    c = mm.clip(out)
    assert os.path.basename(out) == "Nyaralás.mp4" and abs(c.seconds - 3) < .25 and c.width == 320
    assert abs(c.size - os.path.getsize(a) - os.path.getsize(b)) < 20_000      # a kép bájtra ugyanaz maradt
    assert mm.estimate_join(mm.Job(), [a, b], {}) == os.path.getsize(a) + os.path.getsize(b)


@need
def test_kulonbozo_videok_osszefuzese(app, tmp):
    a = video(os.path.join(tmp, "a.mp4"), 1, "640x360", 30)
    b = video(os.path.join(tmp, "b.mkv"), 1, "360x640", 25, sound=False)       # álló, néma, más tároló
    assert mm.estimate_join(mm.Job(), [a, b], {}) > 0
    [(_s, out)] = mm.join_videos(mm.Job(), [a, b], tmp, {})
    c = mm.clip(out)
    assert (c.width, c.height) == (640, 360) and abs(c.seconds - 2) < .2 and len(c.audio) == 1
    assert os.path.basename(out) == "a (összefűzve).mp4"


@need
def test_hdr_video_szinei(app, tmp):
    src = os.path.join(tmp, "hdr.mp4")
    ff("-f", "lavfi", "-i", "testsrc2=s=640x480:d=1,format=yuv420p10le,setparams=color_primaries=bt2020:"
       "color_trc=arib-std-b67:colorspace=bt2020nc", "-c:v", "libx265", "-crf", "5", "-pix_fmt", "yuv420p10le", "-x265-params",
       "log-level=error", src)
    assert mm.clip(src).hdr
    [(_s, out)] = mm.compress_videos(mm.Job(), [src], tmp, dict(quality="small", codec="h264"))
    c = mm.clip(out)
    assert c.hdr and c.video["codec_name"] == "hevc" and c.video["pix_fmt"] == "yuv420p10le"
    if mm._has_filter("zscale"):
        assert not mm.still(mm.Job(), src, .2).isNull()
        mm.make_gif(mm.Job(), [src], tmp, dict(length=.5))


@need
def test_hibas_fajl_ertheto_uzenettel(app, tmp):
    bad = os.path.join(tmp, "rossz.mp4")
    open(bad, "wb").write(b"nem video" * 99)
    with pytest.raises(mm.MediaError, match="nem olvasható"):
        mm.compress_videos(mm.Job(), [bad], tmp, {})
    assert mm.human_error("av_interleaved_write_frame(): No space left on device\n") == "megtelt a meghajtó"


# ---------------------------------------------------------------- képek
def test_atmeretezes_es_formatumvaltas(app, tmp):
    src = picture(os.path.join(tmp, "kep.png"))
    guess = mm.estimate_images(mm.Job(), [src], dict(side=800))
    [(_s, out)] = mm.change_images(mm.Job(), [src], tmp, dict(side=800))
    assert os.path.basename(out) == "kep (800 px).png" and QImage(out).size() == QSize(800, 600)
    assert guess == os.path.getsize(out)
    seen, many = [], [picture(os.path.join(tmp, f"k{n}.png"), 200, 100) for n in range(9)]
    done = mm.change_images(mm.Job(seen.append), many, tmp, dict(fmt="jpg", quality=80))
    assert [os.path.basename(o) for _p, o in done] == [f"k{n}.jpg" for n in range(9)] and seen[-1] == 1
    [(_s, same)] = mm.change_images(mm.Job(), [many[0]], tmp, dict(side=5000))
    assert QImage(same).size() == QSize(200, 100)                     # nagyítani nem nagyít


def test_atlatszo_kepbol_feher_hatter(app, tmp):
    src = os.path.join(tmp, "a.png")
    image = QImage(20, 20, QImage.Format.Format_ARGB32)
    image.fill(0)
    image.save(src)
    [(_s, out)] = mm.change_images(mm.Job(), [src], tmp, dict(fmt="jpg"))
    assert QImage(out).pixelColor(5, 5) == QColor("white")


def test_kepek_megszakitasa_es_hibaja(app, tmp):
    src = picture(os.path.join(tmp, "a.png"), 50, 50)
    job = mm.Job()
    job.cancel()
    with pytest.raises(mm.Cancelled):
        mm.change_images(job, [src], tmp, {})
    bad = os.path.join(tmp, "b.jpg")
    open(bad, "wb").write(b"x")
    with pytest.raises(mm.MediaError, match="b.jpg"):
        mm.change_images(mm.Job(), [src, bad], tmp, dict(side=10))
    assert not left_over(tmp)


def test_pdf(app, tmp):
    paths = [picture(os.path.join(tmp, "a.jpg"), 1200, 800), picture(os.path.join(tmp, "b.png"), 600, 900)]
    for page in ("a4", "image"):
        options = dict(page=page, dpi=100, margin=10 if page == "a4" else 0, name="Album")
        guess = mm.estimate_pdf(mm.Job(), paths, options)
        [(_s, out)] = mm.images_to_pdf(mm.Job(), paths, tmp, options)
        data = open(out, "rb").read()
        assert data[:5] == b"%PDF-" and data.count(b"/Type /Page\n") == 2 and .8 < guess / len(data) < 1.2
        if shutil.which("pdfinfo"):
            info = subprocess.run(["pdfinfo", "-l", "9", out], capture_output=True, text=True).stdout
            sizes = [line.split()[3:6:2] for line in info.splitlines() if line.startswith("Page") and " size:" in line]
            first, second = [[float(v) for v in s] for s in sizes]
            assert first[0] > first[1] and second[0] < second[1]      # a fekvő kép lapja is fekvő
    assert os.path.basename(out) == "Album (1).pdf"


# ---------------------------------------------------------------- metaadatok
def exif(orientation=6, order=">"):
    text = b"Titkos Telefon\0"
    head = (b"MM\0*" if order == ">" else b"II*\0") + struct.pack(order + "I", 8)
    rows = struct.pack(order + "H", 2) + struct.pack(order + "HHII", 0x010F, 2, len(text), 38) + struct.pack(
        order + "HHIHH", 0x0112, 3, 1, orientation, 0) + struct.pack(order + "I", 0)
    return b"Exif\0\0" + head + rows + text


def test_jpg_megtisztitasa(app, tmp):
    src = picture(os.path.join(tmp, "foto.jpg"), 300, 200)
    data = open(src, "rb").read()
    body = exif()
    dirty = data[:2] + b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body + b"\xff\xfe\x00\x09Titkos\0" + data[2:]
    open(src, "wb").write(dirty + b"MotionPhoto Titkos video")
    assert QImageReader(src).transformation().value                   # elforgatva áll
    [(_s, out)] = mm.remove_metadata(mm.Job(), [src], tmp, {})
    clean = open(out, "rb").read()
    assert os.path.basename(out) == "foto (metaadatok nélkül).jpg"
    assert b"Titkos" in dirty and b"Titkos" not in clean and clean.endswith(b"\xff\xd9")
    assert mm.read_image(out) == mm.read_image(src) and mm.read_image(out).size() == QSize(200, 300)
    assert b"Titkos" in open(src, "rb").read()                        # az eredetihez nem nyúl


def test_progressziv_jpg_minden_resze_megmarad(app, tmp):
    from PyQt6.QtGui import QImageWriter
    src = os.path.join(tmp, "p.jpg")
    writer = QImageWriter(src)
    writer.setProgressiveScanWrite(True)
    assert writer.write(QImage(picture(os.path.join(tmp, "x.png"), 400, 300)))
    data = open(src, "rb").read()
    assert data.count(b"\xff\xda") > 1 and mm.strip_jpeg(data) == data
    with pytest.raises(mm.MediaError):
        mm.strip_jpeg(data[:3])


def test_png_es_webp_megtisztitasa(app, tmp):
    src = os.path.join(tmp, "kep.png")
    image = QImage(picture(os.path.join(tmp, "x.png"), 60, 40))
    image.setText("Comment", "Titkos hely")
    image.save(src)
    [(_s, out)] = mm.remove_metadata(mm.Job(), [src], tmp, {})
    assert b"Titkos" in open(src, "rb").read() and b"Titkos" not in open(out, "rb").read()
    assert QImage(out).convertToFormat(QImage.Format.Format_RGB32) == image.convertToFormat(QImage.Format.Format_RGB32)
    plain = os.path.join(tmp, "w.webp")
    if not image.save(plain, "WEBP"):
        pytest.skip("nincs WebP")
    data = open(plain, "rb").read()
    note = exif(1, "<")[6:]
    chunks = b"VP8X" + struct.pack("<I", 10) + bytes([0x0C, 0, 0, 0, 59, 0, 0, 39, 0, 0]) + data[12:] + b"EXIF" + struct.pack(
        "<I", len(note)) + note + b"\0" * (len(note) % 2)
    open(plain, "wb").write(b"RIFF" + struct.pack("<I", len(chunks) + 4) + b"WEBP" + chunks)
    [(_s, out)] = mm.remove_metadata(mm.Job(), [plain], tmp, {})
    clean = open(out, "rb").read()
    assert b"Titkos" not in clean and b"EXIF" not in clean and QImage(out) == QImage(plain)


@need
def test_video_megtisztitasa(app, tmp):
    src = video(os.path.join(tmp, "v.mp4"), 1, extra=(
        "-metadata", "location=+47.4979+019.0402/", "-metadata", "title=Titkos", "-metadata", "creation_time=2026-01-02T03:04:05Z",
        "-metadata:s:a:0", "language=hun", "-metadata:s:v:0", "handler_name=Titkos kamera", "-movflags", "use_metadata_tags"))
    assert b"+47.4979" in open(src, "rb").read()
    [(_s, out)] = mm.remove_metadata(mm.Job(), [src], tmp, {})
    data, info = open(out, "rb").read(), probe(out)
    assert b"+47.4979" not in data and b"Titkos" not in data and "2026-01-02" not in json.dumps(info)
    assert [s.get("tags", {}).get("language") for s in info["streams"] if s["codec_type"] == "audio"] == ["hun"]
    assert abs(mm.clip(out).seconds - 1) < .1


def test_fajtak():
    assert mm.kind_of("/a/B.JPG") == "image" and mm.kind_of("/a/b.mkv") == "video" and mm.kind_of("x.mp3") == "audio"
    assert mm.kind_of("/a/b.txt") == "" and mm.kind_of("/a/jpg") == ""
