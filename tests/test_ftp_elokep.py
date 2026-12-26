"""Az FTP / NAS oldalon a képeknek és a videóknak előképük van, a saját arányukban."""
import shutil
import subprocess
import time

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage

from kapocs.ftp_oldal import FtpPage


def _wait(app, ready, seconds=8.0):
    until = time.monotonic() + seconds
    while time.monotonic() < until and not ready():
        app.processEvents()
        time.sleep(.01)
    return bool(ready())


@pytest.fixture
def page(app, shared_ctrl, tmp_path):
    page = FtpPage(shared_ctrl, servers_file=str(tmp_path / "s.json"), mount_root=str(tmp_path / "m"))
    page.resize(1200, 760)
    page.show()
    page.set_dual(True, save=False)
    yield page
    page.hide()
    page.deleteLater()


def _picture(panel, path):
    """Amit a nézet ennél a fájlnál ikonként mutat."""
    return panel.model.data(panel.model.index(path), Qt.ItemDataRole.DecorationRole).pixmap(256, 256).toImage()


@pytest.mark.parametrize("mode", ["rows", "grid", "details"])
def test_kepek(app, page, tmp_path, mode):
    folder = tmp_path / "kepek"
    folder.mkdir()
    image = QImage(400, 200, QImage.Format.Format_RGB32)
    image.fill(QColor("#c02020"))
    paths = [str(folder / f"{n}.jpg") for n in range(5)]                        # több, mint ahány szál
    assert all(image.save(path) for path in paths)
    for panel in (page.local, page.remote):
        panel.set_view(mode)
        panel.go(str(folder))
    for panel in (page.local, page.remote):
        assert _wait(app, lambda: all(panel.model.thumbs.icons.get(path) for path in paths))
        assert not panel.model.thumbs.active
        shown = _picture(panel, paths[0])
        assert abs(shown.width() / shown.height() - 2) < .05                    # nem négyzetbe foglalva
        middle = shown.pixelColor(shown.rect().center())
        assert middle.red() > 150 and middle.green() < 80


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="nincs ffmpeg")
def test_video(app, page, tmp_path):
    path = str(tmp_path / "film.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=0x20a040:s=320x180:d=3", "-pix_fmt", "yuv420p", path],
                   check=True)
    page.remote.set_view("grid")
    page.remote.go(str(tmp_path))
    assert _wait(app, lambda: page.remote.model.thumbs.icons.get(path), 20)
    shown = _picture(page.remote, path)
    assert shown.width() > shown.height() and shown.pixelColor(shown.width() // 4, shown.height() // 4).green() > 120
