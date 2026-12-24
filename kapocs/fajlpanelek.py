"""A fájlkezelő üvegkukája és előnézeti ablaka; mindkettő a fájlok fölött lebeg."""
import os
import shutil
import subprocess

from PyQt6.QtCore import (QFileSystemWatcher, QObject, QPoint, QPointF, QRect, QRectF, QRunnable, QSize,
                          Qt, QThreadPool, QTimer, pyqtSignal)
from PyQt6.QtGui import (QColor, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen,
                         QPixmap)
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

from . import kuka
from .common import human_size, local_paths_from_mime
from .elokep import MAX_IMAGE_BYTES, kind_of, make_thumb
from .fajlikonok import document_icon
from .fajljegyzet import TextFile, TextPad, read_text

PLAIN = (".txt", ".md", ".log", ".ini", ".conf", ".csv", ".json")           # üresen is szövegként nyílnak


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
    PLACE_KEY = "files/bin_place"

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.icon, self.count, self.hot = None, 0, False
        self.setFixedSize(self.SIZE)
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setToolTip("Kattintás – a Kuka tartalma\nHúzz ide fájlt, és a Kukába kerül\n"
                        "Egérrel elhúzva máshová tehető, jobb gombbal elrejthető")
        self.grab, self.dragging = None, False               # az áthelyezés közben fogott pont
        self.watcher = QFileSystemWatcher(self)
        self.delay = QTimer(self, singleShot=True, interval=250)
        self.delay.timeout.connect(lambda: page.tools.refresh_bin())
        self.watcher.directoryChanged.connect(lambda _p: self.delay.start())
        self.watch()

    def watch(self, others=None):
        """others: a többi meghajtó kukái; nélküle azok figyelése nem változik."""
        known, home = self.watcher.directories(), os.path.join(kuka.home_trash(), "files")
        if others is not None:
            gone = [folder for folder in known if folder != home and folder not in others]
            if gone:
                self.watcher.removePaths(gone)
        for folder in [home, *(others or ())]:
            if folder not in known and os.path.isdir(folder):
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
        return "Kuka: üres" if not self.count else f"Kuka: {'1000+' if self.count >= 1000 else self.count} elem"

    # --- a helye: alapból alul középen, egérrel máshová húzható
    def moved_to(self):
        """A választott hely a fájlterület arányában (0–1, 0–1), vagy None az alaphelyen. Arány, hogy az ablak
        átméretezése után is ugyanott legyen."""
        try:
            x, y = (float(part) for part in str(self.page.ctrl.settings.value(self.PLACE_KEY, "") or "").split(";"))
        except ValueError:
            return None
        return (min(1.0, max(0.0, x)), min(1.0, max(0.0, y))) if x == x and y == y else None

    def spot(self, area) -> QRect:
        at = self.moved_to()
        if at is None:
            return QRect(QPoint(area.center().x() - self.width() // 2, area.bottom() - self.height() - 8), self.size())
        room = self._room(area)
        return QRect(QPoint(room.x() + round(at[0] * room.width()), room.y() + round(at[1] * room.height())), self.size())

    def _room(self, area) -> QRect:
        """Ahol a bal felső sarka állhat."""
        return QRect(area.x() + 6, area.y() + 6, max(1, area.width() - self.width() - 12),
                     max(1, area.height() - self.height() - 14))

    def place(self, area):
        if not self.dragging:
            self.move(self.spot(area).topLeft())
        self.raise_()

    def reset_place(self):
        self.page.ctrl.settings.remove(self.PLACE_KEY)
        self.page.place_overlays()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.grab = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if self.grab is None or not event.buttons() & Qt.MouseButton.LeftButton:
            return
        pos = event.position().toPoint()
        if not self.dragging:
            if (pos - self.grab).manhattanLength() < QApplication.startDragDistance():
                return
            self.dragging = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        at, room = self.mapToParent(pos - self.grab), self._room(self.page.float_rect())
        self.move(max(room.x(), min(room.x() + room.width(), at.x())),
                  max(room.y(), min(room.y() + room.height(), at.y())))

    def _drop_place(self):
        room = self._room(self.page.float_rect())
        self.page.ctrl.settings.setValue(self.PLACE_KEY, f"{(self.x() - room.x()) / room.width():.4f};"
                                                         f"{(self.y() - room.y()) / room.height():.4f}")

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.fill_menu(menu)
        menu.popup(event.globalPos())

    def fill_menu(self, menu):
        menu.addAction("Kuka megnyitása", self.page.tools.show_bin)
        menu.addAction("Vissza az alaphelyére", self.reset_place).setEnabled(self.moved_to() is not None)
        menu.addSeparator()
        menu.addAction("Kuka elrejtése", self.hide_for_good)

    def hide_for_good(self):
        """A jobb gombos menüből: ugyanaz a kapcsoló, mint a Beállítások Meghajtók lapján."""
        self.page.ctrl.settings.setValue("opt/trash_preview", False)
        box = getattr(getattr(self.page.ctrl.window, "settings_form", None), "files_bin", None)
        if box is not None:                                  # a nyitott beállítások mentése ne hozza vissza
            box.setChecked(False)
        self.page.tools.apply()
        self.page._set_status("A Kuka elrejtve. Visszakapcsolás: Beállítások → Meghajtók.")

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
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.grab = None
        if self.dragging:
            self.dragging = False
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self._drop_place()
            self.page.place_overlays()
        elif self.rect().contains(event.position().toPoint()):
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
    """(kép, TextFile vagy None, felirat). Háttérszálon fut, ezért csak QImage-et használ."""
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
        text = read_text(path)
        if text is not None and (text.text or ext in PLAIN):
            return text, f"{name} ({size})"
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
    """A kijelölt fájl képe a jobb alsó sarokban. Kattintásra a nagy gyorsnézet nyílik meg. A szöveg helyben
    szerkeszthető; amíg mentetlen módosítás van benne, más fájl kijelölésekor is ez marad kint."""
    info_changed = pyqtSignal(str)
    EDGE = 8

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.path, self.content, self.active, self.token = "", None, False, 0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pad = TextPad(self)
        self.pad.changed.connect(lambda dirty: dirty or self.follow())       # mentés után a most kijelölt fájl jön
        self.pad.big_wanted.connect(self.show_big)
        self.pad.left.connect(lambda: self.page.pane().view.setFocus())
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.signals = _Signals(self)
        self.signals.ready.connect(self.show_result)
        self.delay = QTimer(self, singleShot=True, interval=120)
        self.delay.timeout.connect(self.load)
        self.hide()

    def unsaved(self) -> str:
        """A mentetlenül módosított fájl neve, vagy üres."""
        return os.path.basename(self.pad.file.path) if self.pad.dirty() else ""

    def may_leave(self) -> bool:
        """Kikapcsolás, kilépés előtt: a mentetlen szöveg csak kérdés után veszhet el."""
        from .elemek import confirm
        return not self.unsaved() or confirm(
            self.page.window(), f"Mentetlen módosítás van az előnézetben: {self.unsaved()}\n\nElveted?")

    def set_active(self, on):
        self.active = on
        self.path = ""
        self.pad.shut()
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
        self.pad.shut()
        self.pool.clear()
        self.hide()
        self.info_changed.emit("")

    def limits(self):
        area = self.page.panes_rect()
        return QSize(max(200, min(560, round(area.width() * .38))), max(130, min(400, round(area.height() * .36))))

    def load(self):
        if self.pad.dirty():
            return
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
        if token != self.token or not self.active or self.pad.dirty():
            return
        text = isinstance(result, TextFile)
        if not text:
            self.pad.shut()
        self.setToolTip("" if text else "Kattintás – nagy előnézet")
        if isinstance(result, QImage):
            self.content = QPixmap.fromImage(result)
        elif result is None:
            self.content = document_icon(path.rpartition(".")[2])
        else:
            self.content = result.text
            self.pad.open(result)
            self.pad.show()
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
        area = self.page.float_rect()
        spot = QRect(QPoint(area.right() - self.width() - 28, area.bottom() - self.height() - 8), self.size())
        tree = self.page.ftree                              # balra a mappafa füle mellé
        left, right = area.left() + (34 if tree.left and tree.isVisible() else 10), spot.left()
        bin_ = self.page.bin
        bin_rect = bin_.geometry() if not bin_.isHidden() and bin_.moved_to() is not None else QRect()
        if spot.intersects(self.page.selected_rect()):      # a kijelölt fájlt ne takarja el
            spot.moveLeft(left)
        if spot.intersects(bin_rect):                       # az áthelyezett Kukát se
            for corner in (QPoint(right, spot.top()), QPoint(left, spot.top()),
                           QPoint(right, area.top() + 8), QPoint(left, area.top() + 8)):
                other = QRect(corner, spot.size())
                if not other.intersects(bin_rect) and not other.intersects(self.page.selected_rect()):
                    spot = other
                    break
        self.move(spot.topLeft())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.pad.setGeometry(self.rect().adjusted(self.EDGE, self.EDGE, -self.EDGE, -self.EDGE))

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
        elif self.content is not None and not isinstance(self.content, str):       # a szöveget a TextPad mutatja
            side = 110
            self.content.paint(p, QRect(round(area.center().x() - side / 2), round(area.center().y() - side / 2),
                                        side, side))
        p.end()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.show_big()

    def show_big(self):
        if self.path:
            from .fajleszkozok import quicklook
            quicklook(self.page, self.path)
