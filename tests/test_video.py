"""Videó letöltése (yt-dlp): a link felismerése, a parancssor, a kimenet feldolgozása, és egy
álságos yt-dlp-vel (shell-szkript) a teljes folyamat: letöltés, szünet, megszakítás, hiba."""
import os
import stat
import time

import pytest


def test_youtube_link_felismerese():
    from kapocs.video import is_video_url
    for u in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ",
              "https://m.youtube.com/watch?v=abc&t=10s", "https://youtube.com/shorts/abc123",
              "https://music.youtube.com/watch?v=abc", "http://www.youtube.com/live/xyz"):
        assert is_video_url(u), u
    for u in ("https://www.youtube.com/", "https://www.youtube.com/watch", "https://youtu.be/",
              "https://example.com/watch?v=abc", "https://notyoutube.com/watch?v=abc",
              "ftp://youtube.com/watch?v=abc", "magnet:?xt=urn:btih:abc", "", None,
              "https://www.youtube.com/playlist?list=PL123"):
        assert not is_video_url(u), u


def test_parancssor_mp4_es_mp3():
    from kapocs.video import ytdlp_args
    a = ytdlp_args("https://youtu.be/x", "mp4", "/le", "/tmp/t")
    assert a[-2:] == ["--", "https://youtu.be/x"]                 # a link nem lehet kapcsoló
    assert "--no-playlist" in a and "home:/le" in a and "temp:/tmp/t" in a
    assert a[a.index("--merge-output-format") + 1] == "mp4"
    m = ytdlp_args("https://youtu.be/x", "mp3", "/le", "/tmp/t")
    assert "-x" in m and m[m.index("--audio-format") + 1] == "mp3"
    assert "--merge-output-format" not in m


def test_folyamatsor_feldolgozasa():
    from kapocs.video import parse_progress
    assert parse_progress("KAPOCS-P 1024 4096 NA 512.5 6") == (1024, 4096, 512.5, 6.0)
    assert parse_progress("KAPOCS-P 1024 NA 8192 NA NA") == (1024, 8192, 0.0, None)   # becsült méret
    assert parse_progress("[download] 10% of 4MiB") is None
    assert parse_progress("KAPOCS-P 1 2") is None


def test_hibauzenetek_magyarul():
    from kapocs.video import ytdlp_error_text
    assert "privát" in ytdlp_error_text("ERROR: [youtube] x: Private video. Sign in")
    assert "korhatáros" in ytdlp_error_text("ERROR: Sign in to confirm your age")
    assert "Frissítsd" in ytdlp_error_text("ERROR: unable to download video data: HTTP Error 403: Forbidden")
    assert "nem érhető el" in ytdlp_error_text("ERROR: [youtube] x: Video unavailable")
    assert ytdlp_error_text("valami\nERROR: furcsa dolog").endswith("furcsa dolog")


# ---------------------------------------------------------------- álságos yt-dlp
FAKE = r"""#!/bin/sh
# a valódi yt-dlp helyett: kiírja a címet, a folyamatot, és létrehozza a kész fájlt
home=""; fmt=mp4; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -P) case "$2" in home:*) home="${2#home:}";; esac; shift 2;;
    --audio-format) fmt="$2"; shift 2;;
    --) url="$2"; shift 2;;
    *) shift;;
  esac
done
case "$url" in
  *hibas*) echo "ERROR: [youtube] hibas: Video unavailable"; exit 1;;
esac
echo "KAPOCS-N Próba videó"
i=1
while [ $i -le 4 ]; do
  echo "KAPOCS-P $((i*1000)) 4000 NA 1000 $((4-i))"
  case "$url" in *lassu*) sleep 1;; esac
  i=$((i+1))
done
echo "[Merger] Merging formats"
printf 'adat' > "$home/Próba videó.$fmt"
echo "KAPOCS-F $home/Próba videó.$fmt"
exit 0
"""


@pytest.fixture
def fake_ytdlp(tmp, monkeypatch):
    bindir = os.path.join(tmp, "bin")
    os.makedirs(bindir)
    for name, body in (("yt-dlp", FAKE), ("ffmpeg", "#!/bin/sh\nexit 0\n")):
        p = os.path.join(bindir, name)
        with open(p, "w") as f:
            f.write(body)
        os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", bindir + os.pathsep + os.environ.get("PATH", ""))
    return bindir


def _wait(app, cond, secs=10):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def _mgr(tmp):
    from kapocs.letoltes import DownloadManager
    return DownloadManager(store=os.path.join(tmp, "l.json"), autostart=False)


def test_video_letoltes_mp4_es_mp3(app, tmp, fake_ytdlp):
    from kapocs import video
    dl = os.path.join(tmp, "le")
    os.makedirs(dl)
    m = _mgr(tmp)
    done = []
    m.completed.connect(done.append)
    it = m.add_video("https://www.youtube.com/watch?v=abc", "mp4", folder=dl)
    assert it.kind == "video" and it.state == "running"
    assert _wait(app, lambda: it.state == "done"), (it.state, it.error)
    assert it.path == os.path.join(dl, "Próba videó.mp4") and os.path.isfile(it.path)
    assert it.name == "Próba videó.mp4" and done == [it]
    assert not os.path.exists(it.temp)                            # az ideiglenes mappa eltűnt
    assert os.path.dirname(it.temp) == video.VIDEO_DIR
    a = m.add_video("https://youtu.be/abc", "mp3", folder=dl)
    assert _wait(app, lambda: a.state == "done"), (a.state, a.error)
    assert a.path.endswith(".mp3") and a.label == "MP3 hang"
    m.shutdown()


def test_video_duplikatum_es_rossz_link(app, tmp, fake_ytdlp):
    m = _mgr(tmp)
    with pytest.raises(ValueError):
        m.add_video("file:///tmp/video.mp4", "mp4")
    with pytest.raises(ValueError):
        m.add_video("https://youtu.be/abc", "avi")
    m.add_video("https://youtu.be/lassu", "mp4", folder=tmp)
    with pytest.raises(ValueError):
        m.add_video("https://youtu.be/lassu", "mp4", folder=tmp)  # ugyanaz már fut
    m.shutdown()


def test_video_hiba_szunet_megszakitas_es_mentes(app, tmp, fake_ytdlp):
    from kapocs.video import VideoItem
    m = _mgr(tmp)
    bad = m.add_video("https://youtu.be/hibas", "mp4", folder=tmp)
    assert _wait(app, lambda: bad.state == "error")
    assert "nem érhető el" in bad.error

    slow = m.add_video("https://youtu.be/lassu", "mp3", folder=tmp)
    assert _wait(app, lambda: slow.done > 0)
    slow.pause()
    assert _wait(app, lambda: slow.state == "paused")
    assert slow.proc is None and os.path.isdir(slow.temp)       # a félkész rész megmarad a folytatáshoz
    m.save()
    m2 = _mgr(tmp)                                                 # újraindítás után is megvan
    again = next(i for i in m2.items if i.id == slow.id)
    assert isinstance(again, VideoItem) and again.fmt == "mp3" and again.state == "paused"
    m2.closing = True
    slow.resume_()
    assert _wait(app, lambda: slow.state == "running")
    m.remove(slow)                                                 # megszakítás: törlődik a félkész rész
    assert slow.state == "cancelled" and not os.path.exists(slow.temp)
    m.shutdown()


def test_video_nelkul_telepitesi_tipp(app, tmp, monkeypatch):
    from kapocs import letoltes
    monkeypatch.setattr(letoltes, "video_available", lambda: False)
    m = _mgr(tmp)
    with pytest.raises(ValueError) as e:
        m.add_video("https://youtu.be/abc", "mp4")
    assert "yt-dlp" in str(e.value)


def test_video_kartya_es_link_beillesztes(app, tmp, fake_ytdlp, monkeypatch):
    from kapocs.letoltes import DownloadsPage, VideoCard
    m = _mgr(tmp)
    page = DownloadsPage(None, m)
    monkeypatch.setattr(page, "ask_video_format", lambda: "mp3")
    page.link.setText("https://www.youtube.com/watch?v=lassu")
    page._add_link()
    assert page.link.text() == ""
    it = m.items[0]
    card = page.cards_by_id[it.id]
    assert isinstance(card, VideoCard) and card.badge.text() == "MP3 hang"
    assert _wait(app, lambda: it.name)
    card.refresh()
    assert card.title.text().startswith("Próba videó")
    monkeypatch.setattr(page, "ask_video_format", lambda: None)  # Mégse: nem kerül a listára
    n = len(m.items)
    page._add_link("https://youtu.be/masik")
    assert len(m.items) == n
    m.remove(it)
    m.shutdown()


def test_video_kulon_sor_mp4_mp3_gombbal(app, tmp, fake_ytdlp, monkeypatch):
    from kapocs.letoltes import DownloadsPage
    from PyQt6.QtWidgets import QMessageBox
    m = _mgr(tmp)
    page = DownloadsPage(None, m)
    page.link.setText("valami")
    page.video_link.setText("https://youtu.be/lassu")
    page.mp3_btn.click()                                         # nincs kérdés: a gomb dönt
    assert m.items[0].fmt == "mp3" and page.video_link.text() == ""
    assert page.link.text() == "valami"                          # a fenti mezőhöz nem nyúl
    page.video_link.setText("https://youtu.be/masik")
    page.mp4_btn.click()
    assert m.items[0].fmt == "mp4" and m.items[0].url == "https://youtu.be/masik"
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a))
    page.video_link.setText("https://example.com/x.zip")       # archívum: szól, nem tölti
    n = len(m.items)
    page.mp4_btn.click()
    assert len(m.items) == n and shown and page.video_link.text() == "https://example.com/x.zip"
    for it in list(m.items):
        m.remove(it)
    m.shutdown()


def test_tobb_videooldal(app, tmp, fake_ytdlp):
    from kapocs.video import is_video_url, valid_video_link, ytdlp_error_text
    for url in ("https://vimeo.com/123", "https://www.tiktok.com/@user/video/123",
                "https://www.dailymotion.com/video/abc", "https://instagram.com/reel/abc/"):
        assert is_video_url(url)
    assert "támogatott" in ytdlp_error_text("ERROR: Unsupported URL: x")
    for url in ("file:///tmp/x", "https://:80", "https://host:bad/x", "https://host/a.zip"):
        assert not valid_video_link(url)
    url = "https://example.org/watch/123"
    assert valid_video_link(url) and not is_video_url(url)
    m = _mgr(tmp)
    try:
        item = m.add_video(url, "mp4", folder=tmp)
        assert _wait(app, lambda: item.state == "done")
    finally:
        m.shutdown()
