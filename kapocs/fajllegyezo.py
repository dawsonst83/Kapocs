"""Legyező görgővel: a mappa ikonján görgetve a benne lévő fájlok térben szétnyílnak, a görgő lapoz köztük.

Az elöl lévő lapra vagy a nevére kattintva megnyitja az elemet. A lista görgetését nem veszi el: ott csak akkor nyílik ki, ha
az egér már egy ideje a mappa ikonján áll."""
import heapq
import math
import os
import threading
import time

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QRadialGradient, QTransform
from PyQt6.QtWidgets import QApplication, QWidget, QLineEdit, QTextEdit, QPlainTextEdit

from . import felulet, nevsav
from .common import uses_glass_tiles
from .elokep import kind_of

MOST = 60                                      # ennyi elemet mutat, a legfrissebbel kezdve
REST = .6                                      # görgethető listában ennyit kell állnia az egérnek a mappán
SIZE = QSize(640, 236)
MIDDLE = QPointF(320, 96)                      # az elöl álló lap közepe a rétegen belül


def contents(folder) -> tuple:
    """([(útvonal, mappa-e)] a legfrissebb elöl, az összes látható elem száma). Háttérszálon fut."""
    rows, total = [], 0
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                total += 1
                if len(rows) < 3000:
                    try:
                        inner = entry.is_dir()
                        rows.append((inner, -entry.stat(follow_symlinks=False).st_mtime, entry.path))
                    except OSError:
                        continue
    except OSError:
        return [], 0
    rows = heapq.nsmallest(MOST, rows)                                              # előbb a fájlok, utánuk az almappák
    return [(path, inner) for inner, _when, path in rows], total


class FolderFan(QWidget):
    """A két panel közös rétege a fájlok fölött; az egérnek átlátszó."""
    ready = pyqtSignal(str, list, int)

    def __init__(self, page, light):
        super().__init__(page)
        self.page, self.light = page, light
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.resize(SIZE)
        self.folder, self.cards, self.total, self.pane = "", [], 0, None
        self.to = self.pos_ = self.speed = self.k = self.want = 0.0
        self.hit = None
        self.last = 0.0
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.step)
        self.snap = QTimer(self, singleShot=True, interval=130)
        self.snap.timeout.connect(self._snap)
        self.leaving = QTimer(self, singleShot=True, interval=260)
        self.leaving.timeout.connect(self.shut)
        self.ready.connect(self._show)
        self.preview = None
        self.hide()

    def showEvent(self, event):
        super().showEvent(event)
        QApplication.instance().installEventFilter(self)

    def hideEvent(self, event):
        QApplication.instance().removeEventFilter(self)
        super().hideEvent(event)

    def eventFilter(self, obj, event):
        if (event.type() in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress)
                and event.key() == Qt.Key.Key_Space and not event.modifiers()
                and self.cards and self.want and not self.preview
                and QApplication.activeWindow() is self.window()
                and not isinstance(QApplication.focusWidget(), (QLineEdit, QTextEdit, QPlainTextEdit))
                and not QApplication.activePopupWidget()):
            event.accept()
            if event.type() == QEvent.Type.KeyPress and not event.isAutoRepeat():
                from .nagy_legyezo import FanPreview
                self.leaving.stop()
                self.snap.stop()
                self.timer.stop()
                self.preview = FanPreview(self)
                self.preview.open()
            return True
        return False

    # --- vezérlés
    def begin(self, pane, folder, anchor):
        """anchor: az ikon helye a fő oldalon."""
        self.folder, self.pane, self.anchor = folder, pane, anchor
        self.hit = None
        self.cards, self.want = [], 1.0

        def read(folder=folder):
            rows, total = contents(folder)
            try:
                self.ready.emit(folder, rows, total)
            except RuntimeError:                             # közben bezárult az oldal
                pass
        threading.Thread(target=read, daemon=True).start()

    def _show(self, folder, rows, total):
        if folder != self.folder or not self.want:
            return
        if not rows:                                         # üres mappa: a görgő marad a listáé
            self.want = 0.0
            return
        self.cards, self.total = rows, total
        self.to = self.pos_ = self.speed = self.k = 0.0
        area = self.page.panes_rect()
        edge = min(250, area.width() // 2)                   # a szélen lévő mappánál beljebb nyílik
        x = max(area.left() + edge, min(area.right() - edge, self.anchor.center().x()))
        y = max(area.top() + 96, min(area.bottom() - 124, self.anchor.top() + round(self.anchor.height() * .3)))
        self.home = QPointF(self.anchor.center() - QPoint(x, y))     # innen nyílik ki, és ide csukódik
        self.move(round(x - MIDDLE.x()), round(y - MIDDLE.y()))
        self.show()
        self.raise_()
        self._wake()

    def turn(self, step):
        self.leaving.stop()
        self.want = 1.0
        if self.cards:
            self.to = max(-.35, min(len(self.cards) - .65, self.to + step))
            self.snap.start()
            self._wake()

    def _snap(self):
        self.to = float(max(0, min(len(self.cards) - 1, round(self.to))))
        self._wake()

    def shut(self, now=False):
        if self.preview:
            return
        self.leaving.stop()
        self.want = 0.0
        if now or not self.isVisible():
            self.timer.stop()
            self.k, self.folder, self.cards = 0.0, "", []
            self.hide()
        else:
            self._wake()

    def _wake(self):
        if not self.timer.isActive():
            self.last = time.monotonic()
            self.timer.start()

    def step(self):
        now = time.monotonic()
        gone, self.last = min(.033, now - self.last), now
        if felulet.quiet_motion():
            self.pos_, self.k, self.speed = self.to, self.want, 0.0
        else:
            for _ in range(4):
                h = gone / 4
                self.speed += (190 * (self.to - self.pos_) - 19 * self.speed) * h
                self.pos_ += self.speed * h
            self.k += (self.want - self.k) * (1 - math.exp(-gone * (9 if self.want else 13)))
        if not self.want and self.k < .02:
            self.shut(now=True)
            return
        if abs(self.want - self.k) < .004 and abs(self.to - self.pos_) < .003 and abs(self.speed) < .01:
            self.k, self.pos_, self.speed = self.want, self.to, 0.0
            if not self.snap.isActive():
                self.timer.stop()
        self.update()

    # --- rajz
    def _icon(self, path, folder):
        from .fajlikonok import document_icon, folder_icon
        if folder:
            return folder_icon(), QSize(112, 112)
        if kind_of(path) and self.pane is not None and self.page.ctrl.opt("files_thumbs", True):
            thumb = self.pane.thumb_loader.get(path)
            if thumb is not None:
                return thumb, QSize(136, 136)
        return document_icon(path.rpartition(".")[2] if "." in os.path.basename(path) else ""), QSize(134, 134)

    def paintEvent(self, _event):
        if not self.cards:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        e = self.k
        middle = MIDDLE + self.home * (1 - e)
        dim = QRadialGradient(QPointF(0, 0), 1)              # halvány árnyék, hogy a lapok elváljanak a fájloktól
        for at, alpha in ((0, 190), (.55, 150), (1, 0)):
            dim.setColorAt(at, QColor(8, 34, 48, round(alpha * min(1.0, e * 1.3))))
        p.save()
        p.translate(middle + QPointF(0, 14))
        p.scale(315 * max(.05, e), 118 * max(.05, e))
        p.fillRect(QRectF(-1, -1, 2, 2), dim)
        p.restore()
        near = [n for n in range(len(self.cards)) if abs(n - self.pos_) < 3.9]
        front = max(0, min(len(self.cards) - 1, round(self.pos_)))
        for n in sorted(near, key=lambda n: (n == front, -abs(n - self.pos_))):
            d = n - self.pos_
            far, side = abs(d), (d > 0) - (d < 0)
            x = side * (far * 88 if far < 1 else 88 + (far - 1) * 54) * e
            y = far ** 1.35 * 9 * e
            shrink = 900 / (900 + min(far, 5) * 62 * e) * (.34 + .66 * e)
            icon, size = self._icon(*self.cards[n])
            t = QTransform()
            t.translate(middle.x() + x * (.5 + .5 * shrink), middle.y() + y)
            t.rotate(max(-1.0, min(1.0, d)) * -42 * e, Qt.Axis.YAxis)
            t.rotate(max(-4.0, min(4.0, d)) * 4.2 * e)
            t.scale(shrink, shrink)
            p.setWorldTransform(t)
            p.setOpacity(max(0.0, min(1.0, 3.9 - far)) * min(1.0, e * 2.2))
            shade = QRadialGradient(QPointF(0, 0), 60)
            shade.setColorAt(0, QColor(0, 18, 30, 120))
            shade.setColorAt(1, QColor(0, 18, 30, 0))
            p.save()
            p.translate(0, size.height() * .36)
            p.scale(1, .28)
            p.fillRect(QRectF(-60, -60, 120, 120), shade)
            p.restore()
            w, h = size.width(), size.height()
            rect = QRect(round(-w / 2), round(-h / 2), round(w), round(h))
            icon.paint(p, rect)
            if n == front:
                actual = icon.actualSize(size)
                face = QRectF(0, 0, actual.width(), actual.height())
                face.moveCenter(QPointF())
                self.hit = (self.cards[n][0], t.inverted()[0], face)
        p.resetTransform()
        self._paint_name(p, middle, max(0.0, e * 2 - 1))
        p.end()

    def _paint_name(self, p, middle, k):
        n = max(0, min(len(self.cards) - 1, round(self.pos_)))
        font = p.font()
        font.setPixelSize(14)
        p.setFont(font)
        name = p.fontMetrics().elidedText(os.path.basename(self.cards[n][0]), Qt.TextElideMode.ElideMiddle, 330)
        text = f"{name}  ·  {n + 1} / {self.total}"
        width = p.fontMetrics().horizontalAdvance(text) + 32
        tag = QRectF(middle.x() - width / 2, middle.y() + 78, width, 32)
        self.tag = tag
        p.setOpacity(k)
        p.setPen(QPen(QColor(200, 240, 250, 190), 1))
        p.setBrush(QColor(16, 50, 70, 240))
        p.drawRoundedRect(tag, 16, 16)
        p.setPen(QColor("#f4fdff"))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, text)


class WheelFan(QObject):
    """Egy panel ikonnézetének görgője."""
    def __init__(self, pane, fan):
        super().__init__(pane)
        self.pane, self.fan, self.view = pane, fan, pane.icons
        self.pressed = None
        self.under, self.since, self.scrolled = "", 0.0, 0.0
        self.view.viewport().installEventFilter(self)
        self.view.verticalScrollBar().valueChanged.connect(self._scrolled)
        pane.thumb_loader.ready.connect(self._thumb_ready)

    def _thumb_ready(self, _path):
        fan = self.fan
        if fan.isVisible() and fan.pane is self.pane and not fan.preview:
            if any(path == _path and abs(i - fan.pos_) < 3.9 for i, (path, _) in enumerate(fan.cards)):
                fan.update()

    def _scrolled(self, *_):
        self.scrolled = time.monotonic()
        if self.fan.pane is self.pane:
            self.fan.shut(now=True)

    def _folder_at(self, pos):
        """(mappa, az ikon helye a nézetben), ha az egér egy mappa ikonján áll, nem a feliratán."""
        index = self.view.indexAt(pos)
        if not index.isValid():
            return "", QRect()
        path = self.pane.model.filePath(index)
        rect = self.view.visualRect(index)
        icon, size = index.data(Qt.ItemDataRole.DecorationRole), self.view.iconSize()
        if uses_glass_tiles() and hasattr(icon, "availableSizes"):
            box = nevsav.layout(rect, self.view.fontMetrics(), icon, size.width())[0]
        else:
            box = QRect(rect.center().x() - size.width() // 2, rect.top() + 4, size.width(), size.height())
        return (path, box) if box.contains(pos) and os.path.isdir(path) else ("", QRect())

    def _front_at(self, event):
        fan = self.fan
        if not (fan.want and fan.hit and fan.isVisible() and fan.k > .55):
            return None
        pos = QPointF(fan.mapFromGlobal(event.globalPosition().toPoint()))
        path, inverse, face = fan.hit
        if face.contains(inverse.map(pos)) or fan.tag.contains(pos):
            return path
        return None

    def eventFilter(self, _obj, event):
        if self.fan.preview:
            return False
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            self.pressed = None
            if event.button() == Qt.MouseButton.LeftButton:
                path = self._front_at(event)
                if path:
                    self.fan.leaving.stop()
                    self.pressed = (self.fan.pane, path)
                    return True
            if self.fan.pane is self.pane:
                self.fan.shut(now=True)
        elif kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton and self.pressed:
            pane, path = self.pressed
            self.pressed = None
            if pane is self.fan.pane and path == self._front_at(event):
                self.fan.shut(now=True)
                pane._open_path(path)
            return True
        elif kind == QEvent.Type.MouseMove:
            if self._front_at(event):
                self.fan.leaving.stop()
                return bool(self.pressed)
            self._moved(event)
            if self.pressed:
                return True
        elif kind == QEvent.Type.Wheel:
            return self._wheel(event)
        elif kind in (QEvent.Type.Hide, QEvent.Type.Resize):
            self.pressed = None
            if self.fan.pane is self.pane:
                self.fan.shut(now=True)
        elif kind == QEvent.Type.Leave:
            self.under = ""
            if self.fan.folder and self.fan.pane is self.pane:
                self.fan.leaving.start()
        return False

    def _moved(self, event):
        index = self.view.indexAt(event.position().toPoint())
        path = self.pane.model.filePath(index) if index.isValid() else ""
        if path != self.under:
            self.pressed = None
        self.under, self.since = path, time.monotonic()
        if self.fan.folder and self.fan.pane is self.pane:
            if path == self.fan.folder:                      # visszatért rá, mielőtt becsukódott
                self.fan.leaving.stop()
            elif not self.fan.leaving.isActive():
                self.fan.leaving.start()

    def _wheel(self, event) -> bool:
        fan = self.fan
        if event.modifiers() or event.buttons() or not fan.light.on("fFan"):
            return False
        delta = event.angleDelta().y()
        if delta and self._front_at(event):
            fan.turn(max(-1.5, min(1.5, -delta / 120)))
            return True
        folder, box = self._folder_at(event.position().toPoint())
        if not delta or not folder:
            return False
        if fan.folder == folder and fan.pane is self.pane and fan.want:
            fan.turn(max(-1.5, min(1.5, -delta / 120)))
            return True
        now = time.monotonic()
        if self.view.verticalScrollBar().maximum() > 0:      # görgethető lista: az elsőbbség a görgetésé
            if folder != self.under or now - self.since < REST or now - self.scrolled < REST:
                return False
        corner = self.view.viewport().mapTo(self.pane.main, box.topLeft())
        if fan.isVisible():
            fan.shut(now=True)
        fan.begin(self.pane, folder, QRect(corner, box.size()))
        return True
