"""A fájlkezelő üvegkukája és előnézeti ablaka; mindkettő a fájlok fölött lebeg."""
import os
import shutil
import subprocess

from PyQt6.QtCore import (QFileSystemWatcher, QObject, QPoint, QPointF, QRect, QRectF, QRunnable, QSize,
                          QStandardPaths, Qt, QThreadPool, QTimer, pyqtSignal)
from PyQt6.QtGui import (QColor, QFont, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen,
                         QPixmap)
from PyQt6.QtWidgets import QWidget

from .common import human_size, local_paths_from_mime
from .elokep import MAX_IMAGE_BYTES, kind_of, make_thumb
from .fajlikonok import document_icon

TEXT_BYTES = 6000


def glass_plate(p, rect, radius=14, hot=False):
    """Sötét üveglap világos peremmel; a felirat minden háttér előtt olvasható rajta."""
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    p.fillPath(path, QColor(120, 34, 44, 205) if hot else QColor(16, 58, 76, 200))
    shine = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    for at, alpha in ((0, 58), (.45, 14), (1, 26)):
        shine.setColorAt(at, QColor(255, 255, 255, alpha))
    p.fillPath(path, shine)
    edge = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    for at, alpha in ((0, 190), (.5, 90), (1, 130)):
        edge.setColorAt(at, QColor(222, 246, 255, alpha))
    p.setPen(QPen(edge, 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


class GlassBin(QWidget):
    """Üvegkuka alul középen: ráejtve a Kukába tesz, kattintásra megmutatja a tartalmát."""
    SIZE = QSize(150, 68)

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.icon, self.count, self.hot = None, 0, False
        self.setFixedSize(self.SIZE)
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setToolTip("Kattintás – a Kuka tartalma\nHúzz ide fájlt, és a Kukába kerül")
        self.watcher = QFileSystemWatcher(self)
        self.delay = QTimer(self, singleShot=True, interval=250)
        self.delay.timeout.connect(lambda: page.tools.refresh_bin())
        self.watcher.directoryChanged.connect(lambda _p: self.delay.start())
        self.watch()

    def watch(self):
        folder = os.path.join(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.GenericDataLocation), "Trash", "files")
        if os.path.isdir(folder) and folder not in self.watcher.directories():
            self.watcher.addPath(folder)

    def setIcon(self, icon):
        self.icon = icon
        self.update()

    def set_count(self, count):
        self.count = count
        self.setAccessibleName(self.text())
        self.watch()                                        # az első törlés hozhatja létre a mappát
        self.update()

    def text(self):
        return "Kuka: üres" if not self.count else f"Kuka: {'100+' if self.count >= 100 else self.count} elem"

    def place(self, area):
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 8)
        self.raise_()

    def paintEvent(self, _event):
        from .nyelv import tr
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        glass_plate(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), 14, self.hot)
        if self.icon is not None:
            self.icon.paint(p, 8, 8, 52, 52)
        p.setPen(QColor("#F2FBFF"))
        text = "Kuka: üres" if not self.count else self.text()
        p.drawText(QRect(62, 0, self.width() - 68, self.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, tr(text))
        if self.hasFocus():
            p.setPen(QPen(QColor("#FFFFFF"), 2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(3, 3, -3, -3), 12, 12)
        p.end()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.page.tools.show_bin()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.page.tools.show_bin()
        else:
            super().keyPressEvent(event)

    def set_hot(self, on):
        self.hot = on
        self.update()

    def dragEnterEvent(self, event):
        if local_paths_from_mime(event.mimeData()):
            self.set_hot(True)
            # Másolásként fogadjuk el, hogy a nézet ne próbálja meg maga törölni a forrást.
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dragMoveEvent(self, event):
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def dragLeaveEvent(self, _event):
        self.set_hot(False)

    def dropEvent(self, event):
        self.set_hot(False)
        paths = local_paths_from_mime(event.mimeData())
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        if paths:                                           # a kérdés már a húzás lezárása után jöjjön
            QTimer.singleShot(0, lambda: self.page.pane().trash(paths))


class _Signals(QObject):
    ready = pyqtSignal(int, str, object, str)


def load_preview(path, limit):
    """(kép vagy szöveg vagy None, felirat). Háttérszálon fut, ezért csak QImage-et használ."""
    name = os.path.basename(path)
    size = human_size(os.path.getsize(path))
    kind, ext = kind_of(path), os.path.splitext(path)[1].lower()
    if kind == "image" and os.path.getsize(path) <= MAX_IMAGE_BYTES:
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        full = reader.size()
        if full.isValid() and (full.width() > limit.width() or full.height() > limit.height()):
            reader.setScaledSize(full.scaled(limit, Qt.AspectRatioMode.KeepAspectRatio))
        photo = reader.read()
        if not photo.isNull():
            real = full if full.isValid() else photo.size()
            return photo, f"{name} ({real.width()}×{real.height()}, {size})"
    elif kind == "video":
        photo = make_thumb(path)
        if photo is not None:
            return photo, f"{name} ({size})"
    elif ext == ".pdf" and shutil.which("pdftoppm"):
        try:
            result = subprocess.run(["pdftoppm", "-singlefile", "-scale-to", str(limit.height()), "-png",
                                     os.path.abspath(path)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=6)
        except (OSError, subprocess.SubprocessError):
            result = None
        photo = QImage()
        if result is not None and photo.loadFromData(result.stdout):
            return photo, f"{name} ({size})"
    elif ext != ".pdf":
        with open(path, "rb") as stream:
            raw = stream.read(TEXT_BYTES)
        if raw and b"\0" not in raw:
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError as e:                 # a beolvasott rész egy betű közepén is érhet véget
                text = raw[:e.start].decode("utf-8") if e.start > len(raw) - 4 else None
            if text:
                return "\n".join(line[:200].expandtabs(4) for line in text.splitlines()[:40]), f"{name} ({size})"
    return None, f"{name} ({size})"


class _Task(QRunnable):
    def __init__(self, token, path, limit, signals):
        super().__init__()
        self.args, self.signals = (token, path, limit), signals

    def run(self):
        token, path, limit = self.args
        try:
            result, info = load_preview(path, limit)
        except (OSError, ValueError):
            result, info = None, os.path.basename(path)
        try:
            self.signals.ready.emit(token, path, result, info)
        except RuntimeError:                                # közben bezárták a programot
            pass


class PreviewPanel(QWidget):
    """A kijelölt fájl képe a jobb alsó sarokban. Kattintásra a nagy gyorsnézet nyílik meg."""
    info_changed = pyqtSignal(str)
    EDGE = 8

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.path, self.content, self.active, self.token = "", None, False, 0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Kattintás – nagy előnézet")
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.signals = _Signals(self)
        self.signals.ready.connect(self.show_result)
        self.delay = QTimer(self, singleShot=True, interval=120)
        self.delay.timeout.connect(self.load)
        self.hide()

    def set_active(self, on):
        self.active = on
        self.path = ""
        if on:
            self.follow()
        else:
            self.clear()

    def follow(self):
        """A kijelölés változott: gyors lépkedésnél csak az utolsó fájl töltődik be."""
        if self.active:
            self.delay.start()

    def clear(self):
        self.token += 1
        self.path, self.content = "", None
        self.pool.clear()
        self.hide()
        self.info_changed.emit("")

    def limits(self):
        area = self.page.panes_rect()
        return QSize(max(200, min(560, round(area.width() * .38))), max(130, min(400, round(area.height() * .36))))

    def load(self):
        chosen = self.page.pane().selected()
        if not self.active or len(chosen) != 1 or not os.path.isfile(chosen[0]):
            self.clear()
            return
        if chosen[0] == self.path and self.isVisible():
            return
        self.token += 1
        self.path = chosen[0]
        self.pool.clear()
        self.pool.start(_Task(self.token, self.path, self.limits() * 2, self.signals))

    def show_result(self, token, path, result, info):
        if token != self.token or not self.active:
            return
        if isinstance(result, QImage):
            self.content = QPixmap.fromImage(result)
        elif result is None:
            self.content = document_icon(path.rpartition(".")[2])
        else:
            self.content = result
        self.info_changed.emit(info)
        self.place()
        self.show()
        self.raise_()
        self.update()

    def place(self):
        if self.content is None:
            return
        limit, gap = self.limits(), 2 * self.EDGE
        if isinstance(self.content, QPixmap):
            size = self.content.size()
            if size.width() > limit.width() or size.height() > limit.height():
                size = size.scaled(limit, Qt.AspectRatioMode.KeepAspectRatio)
            size = size.expandedTo(QSize(120, 90))
        else:
            size = limit if isinstance(self.content, str) else QSize(170, 150)
        self.resize(size.width() + gap, size.height() + gap)
        area = self.page.panes_rect()
        spot = QRect(QPoint(area.right() - self.width() - 28, area.bottom() - self.height() - 8), self.size())
        if spot.intersects(self.page.selected_rect()):      # a kijelölt fájlt ne takarja el
            spot.moveLeft(area.left() + 10)
        self.move(spot.topLeft())

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        glass_plate(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), 10)
        area = QRectF(self.rect()).adjusted(self.EDGE, self.EDGE, -self.EDGE, -self.EDGE)
        clip = QPainterPath()
        clip.addRoundedRect(area, 6, 6)
        p.setClipPath(clip)
        if isinstance(self.content, QPixmap):
            size = self.content.size()
            if size.width() > area.width() or size.height() > area.height():
                size = size.scaled(area.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
            spot = QRectF(QPointF(0, 0), size.toSizeF())
            spot.moveCenter(area.center())
            p.drawPixmap(spot, self.content, QRectF(self.content.rect()))
        elif isinstance(self.content, str):
            p.fillPath(clip, QColor(6, 24, 34, 190))
            font = QFont("monospace")
            font.setStyleHint(QFont.StyleHint.Monospace)
            font.setPointSizeF(max(7.0, self.font().pointSizeF() * .82))
            p.setFont(font)
            p.setPen(QColor("#E8F6FB"))
            p.drawText(area.adjusted(9, 7, -9, -7), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                       self.content)
        elif self.content is not None:
            side = 110
            self.content.paint(p, QRect(round(area.center().x() - side / 2), round(area.center().y() - side / 2),
                                        side, side))
        p.end()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.path:
            from .fajleszkozok import quicklook
            quicklook(self.page, self.path)
