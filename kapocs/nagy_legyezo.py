"""A fájllegyező nagyított nézete."""
import os
import time
from collections import OrderedDict
from .profil import file_limits
from concurrent.futures import ThreadPoolExecutor

from PyQt6.QtCore import Qt, QSize, QTimer, QVariantAnimation, QEasingCurve, pyqtSignal
from PyQt6.QtGui import QImageReader, QPixmap
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QToolButton, QSizePolicy
from PyQt6.QtCore import QEvent, QUrl, QRectF
from PyQt6.QtGui import QPainter, QTransform, QLinearGradient, QColor, QPen, QIcon
from PyQt6.QtWidgets import QFrame
from .elokep import kind_of, MAX_IMAGE_BYTES
from . import felulet


def read_image(path, limit):
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > MAX_IMAGE_BYTES:
            return None
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid() and (size.width() > limit.width() or size.height() > limit.height()):
            reader.setScaledSize(size.scaled(limit, Qt.AspectRatioMode.KeepAspectRatio))
        return reader.read()
    except OSError:
        return None


class _ImageCache:
    """Egyetlen háttérszál kezeli, csak a megnyitott nézet élettartama alatt."""
    def __init__(self):
        self.images = OrderedDict()
        self.used = 0

    def read(self, path, limit, budget):
        try:
            st = os.stat(path)
        except OSError:
            return None
        key = (path, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns,
               limit.width(), limit.height())
        self.trim(budget)
        if key in self.images:
            self.images.move_to_end(key)
            return self.images[key]
        img = read_image(path, limit)
        if img is not None and not img.isNull() and img.sizeInBytes() <= budget:
            self.trim(budget - img.sizeInBytes())
            self.images[key] = img
            self.used += img.sizeInBytes()
        return img

    def trim(self, limit):
        while self.images and self.used > limit:
            self.used -= self.images.popitem(last=False)[1].sizeInBytes()


class _Frame(QFrame):
    colors = ()

    def reflect(self, image):
        if image is None:
            self.colors = ()
        else:
            sample = image.scaled(4, 4, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.colors = [sample.pixelColor(x, y).lighter(135) for x, y in ((0, 3), (1, 2), (2, 1), (3, 0))]
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.colors:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        g = QLinearGradient(r.bottomLeft(), r.topRight())
        for i, color in enumerate(self.colors):
            g.setColorAt(i/3, color)
        for width, opacity in ((30, .055), (14, .12), (6, .22), (2, .95)):
            p.setOpacity(opacity)
            p.setPen(QPen(g, width))
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 16, 16)
        p.end()


class _Picture(QLabel):
    old = None
    phase = 1.
    direction = 1

    def paintEvent(self, event):
        if not self.old:
            return super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for pix, offset in ((self.old, -self.phase), (self.pixmap(), 1-self.phase)):
            if not pix or pix.isNull():
                continue
            t = QTransform()
            t.translate(self.width()/2 + self.direction*offset*self.width()*.72, self.height()/2)
            t.rotate(-self.direction*offset*44, Qt.Axis.YAxis, max(1400., self.width()*1.8))
            t.scale(1-.24*abs(offset), 1-.24*abs(offset))
            p.setTransform(t)
            p.setOpacity(1-abs(offset))
            size = pix.deviceIndependentSize()
            p.drawPixmap(QRectF(-size.width()/2, -size.height()/2, size.width(), size.height()), pix, QRectF(pix.rect()))
        p.end()


    resized = pyqtSignal()

    def sizeHint(self):
        return QSize(1, 1)

    def minimumSizeHint(self):
        return QSize(1, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()


class FanPreview(QDialog):
    own_frame = True
    loaded = pyqtSignal(int, object)

    def __init__(self, fan):
        super().__init__(fan.page, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.fan = fan
        opt = fan.page.ctrl.opt
        self.tint = opt("fan_tint", True)
        self.turn = opt("fan_turn", True) and not felulet.quiet_motion()
        self.video = opt("fan_video", True)
        self.cache = _ImageCache()
        self.render_key = None
        self.last_frame = 0.
        self.release = QTimer(self, singleShot=True, interval=1800)
        self.release.timeout.connect(self.release_player)
        self.player = self.target = None
        self.hover = QTimer(self, singleShot=True, interval=280)
        self.hover.timeout.connect(self.play)
        self.slide = QVariantAnimation(self)
        self.slide.setStartValue(0.)
        self.slide.setEndValue(1.)
        self.slide.setDuration(felulet.duration(270))
        self.slide.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.slide.valueChanged.connect(self.rotate)
        self.slide.finished.connect(self.finish_turn)
        self.index = max(0, min(len(fan.cards)-1, round(fan.pos_)))
        self.pool = ThreadPoolExecutor(1)
        self.job = None
        self.generation = 0
        self.picture = QPixmap()
        self.closing = False
        self.zoom = 0.88
        self.motion = QVariantAnimation(self)
        self.motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.motion.valueChanged.connect(self.scale_picture)
        self.motion.finished.connect(self.end_motion)
        self.loaded.connect(self.receive)
        self.finished.connect(self.restore)
        self.setWindowTitle("Nagyított előnézet")
        screen = fan.screen().availableGeometry()
        self.resize(int(screen.width()*.84), int(screen.height()*.86))
        self.move(screen.center() - self.rect().center())
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = self.frame = _Frame()
        frame.setObjectName("fanFrame")
        outer.addWidget(frame)
        frame.setStyleSheet("""
            #fanFrame {background:rgba(9,42,49,243);border:1px solid #68d6de;border-radius:16px;}
            QLabel {background:transparent;color:#ecffff;border:none;}
            QToolButton {background:rgba(68,147,155,60);color:white;border:1px solid #559ea7;
                         border-radius:10px;padding:5px;font-size:19px;}
            QToolButton:hover {background:#206975;}
            QToolButton:checked {border:2px solid #63f4fc;background:#145366;}
            QToolButton:disabled {color:#699399;}
        """)
        box = QVBoxLayout(frame)
        box.setContentsMargins(14, 10, 14, 10)
        head = QHBoxLayout()
        box.addLayout(head)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head.addWidget(self.title, 1)
        self.count = QLabel()
        head.addWidget(self.count)
        self.button(head, "⛶", "Teljes képernyő", self.full)
        self.button(head, "×", "Bezárás", self.reject)
        body = QHBoxLayout()
        box.addLayout(body, 1)
        self.prev = self.button(body, "‹", "Előző", lambda: self.select(self.index-1))
        self.image = _Picture()
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image.resized.connect(self.render_picture)
        body.addWidget(self.image, 1)
        self.next = self.button(body, "›", "Következő", lambda: self.select(self.index+1))
        strip = QHBoxLayout()
        box.addLayout(strip)
        strip.addStretch()
        self.tiles = []
        for i in range(min(7, len(fan.cards))):
            tile = self.button(strip, "", "", lambda checked=False, i=i: self.select(self.start+i))
            tile.setCheckable(True)
            tile.setIconSize(QSize(72, 48))
            self.tiles.append(tile)
        strip.addStretch()
        if self.video:
            for target in [self.image, *self.tiles]:
                target.installEventFilter(self)
        hint = QLabel("←  →   Lapozás         Enter   Megnyitás         Esc   Bezárás")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        box.addWidget(hint)
        fan.pane.thumb_loader.ready.connect(self.refresh)
        self.select(self.index)
        self.animate(1.)

    def button(self, row, text, tip, fn):
        b = QToolButton()
        b.setProperty("keepColor", True)
        b.setText(text)
        b.setAccessibleName(tip)
        b.setToolTip(tip)
        b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.clicked.connect(fn)
        row.addWidget(b)
        return b

    def rotate(self, phase):
        self.image.phase = phase
        self.image.update()

    def finish_turn(self):
        self.image.old = None
        self.image.update()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Enter and not self.closing:
            self.stop_video()
            i = self.index if obj is self.image else self.start + self.tiles.index(obj)
            path, folder = self.fan.cards[i]
            if not folder and kind_of(path) == "video":
                self.target, self.movie = obj, path
                self.hover.start()
        elif event.type() in (QEvent.Type.Leave, QEvent.Type.Hide) and obj is self.target:
            self.stop_video()
        return False

    def play(self):
        if self.closing or self.target is None:
            return
        self.release.stop()
        self.last_frame = 0.
        self.fps = file_limits(self.fan.page.ctrl.settings)[1]
        self.next_profile_check = time.monotonic() + 1
        if not self.player:
            try:
                from PyQt6.QtMultimedia import QMediaPlayer, QVideoSink
            except ImportError:
                return
            self.player = QMediaPlayer(self)
            self.sink = QVideoSink(self)
            self.player.setVideoSink(self.sink)
            self.player.setAudioOutput(None)
            self.sink.videoFrameChanged.connect(self.video_frame)
            self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.player.setSource(QUrl.fromLocalFile(self.movie))
        self.player.play()

    def video_frame(self, frame):
        if self.target is None or self.closing or not frame.isValid():
            return
        if not self.isVisible() or self.isMinimized() or not self.windowHandle().isExposed():
            return
        now = time.monotonic()
        if now >= self.next_profile_check:
            self.fps = file_limits(self.fan.page.ctrl.settings)[1]
            self.next_profile_check = now + 1
        if self.fps and now - self.last_frame < .95/self.fps:
            return
        self.last_frame = now
        size = self.image.size() if self.target is self.image else self.target.iconSize()
        image = frame.toImage()
        if image.isNull():
            return
        pix = QPixmap.fromImage(image.scaled(size, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
        if self.target is self.image:
            self.image.setPixmap(pix)
        else:
            self.target.setIcon(QIcon(pix))

    def release_player(self):
        if self.player:
            self.player.setVideoSink(None)
            self.sink.deleteLater()
            self.player.deleteLater()
            self.sink = self.player = None

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self.isMinimized() and hasattr(self, "hover"):
            self.stop_video()

    def stop_video(self):
        self.hover.stop()
        target, self.target = self.target, None
        if self.player and target is not None:
            self.player.stop()
            self.player.setSource(QUrl())
            self.release.start()
        if target is not None and not self.closing:
            self.refresh()

    def full(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def select(self, index):
        if self.closing or not 0 <= index < len(self.fan.cards):
            return
        self.stop_video()
        self.slide.stop()
        self.finish_turn()
        old = self.image.pixmap() if self.turn and index != self.index else None
        if old and not old.isNull():
            self.image.old = old
            self.image.direction = 1 if index > self.index else -1
            self.rotate(0.)
            self.slide.start()
        self.frame.reflect(None)
        self.index = index
        self.generation += 1
        if self.job:
            self.job.cancel()
        path, folder = self.fan.cards[index]
        self.title.setText(os.path.basename(path))
        self.count.setText(f"{index+1} / {len(self.fan.cards)}")
        self.prev.setEnabled(index > 0)
        self.next.setEnabled(index+1 < len(self.fan.cards))
        self.picture = QPixmap()
        self.refresh()
        if not folder and kind_of(path) == "image":
            limit = self.screen().size() * self.devicePixelRatioF()
            self.job = self.pool.submit(self.cache.read, path, limit, file_limits(self.fan.page.ctrl.settings)[0] * 1048576)
            token = self.generation
            def deliver(job):
                if not job.cancelled() and not job.exception():
                    try:
                        self.loaded.emit(token, job.result())
                    except RuntimeError:
                        pass
            self.job.add_done_callback(deliver)

    def receive(self, token, image):
        if token == self.generation and image is not None and not image.isNull():
            if self.tint:
                self.frame.reflect(image)
            self.picture = QPixmap.fromImage(image)
            self.render_picture()

    def refresh(self, changed=None):
        if self.fan.preview not in (None, self) or self.closing or not self.fan.cards:
            return
        self.start = max(0, min(self.index-len(self.tiles)//2, len(self.fan.cards)-len(self.tiles)))
        for i, tile in enumerate(self.tiles, self.start):
            card = self.fan.cards[i]
            if tile is self.target or (changed is not None and card[0] != changed):
                continue
            tile.setIcon(self.fan._icon(*card)[0])
            tile.setChecked(i == self.index)
            tile.setToolTip(os.path.basename(card[0]))
            tile.setAccessibleName(tile.toolTip())
        if changed is None or (self.picture.isNull() and changed == self.fan.cards[self.index][0]):
            self.render_picture()

    def render_picture(self):
        size = self.image.size() * self.zoom
        if size.isEmpty() or self.target is self.image or not self.fan.cards:
            return
        if self.picture.isNull():
            self.render_key = None
            icon, _ = self.fan._icon(*self.fan.cards[self.index])
            self.image.setPixmap(icon.pixmap(size.boundedTo(QSize(512, 512))))
        else:
            ratio = self.devicePixelRatioF()
            key = self.picture.cacheKey(), size, ratio
            if self.render_key == key:
                return
            self.render_key = key
            pix = self.picture.scaled(size * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
            pix.setDevicePixelRatio(ratio)
            self.image.setPixmap(pix)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "tiles"):
            width = max(20, min(72, (self.width()-40)//len(self.tiles)-22))
            for tile in self.tiles:
                tile.setIconSize(QSize(width, min(48, width)))
            self.render_picture()

    def animate(self, end):
        self.motion.stop()
        self.motion.setDuration(1 if felulet.quiet_motion() else felulet.duration(160))
        self.motion.setStartValue(self.zoom)
        self.motion.setEndValue(end)
        self.motion.start()

    def scale_picture(self, value):
        self.zoom = value
        self.render_picture()

    def end_motion(self):
        if self.closing:
            super().reject()

    def reject(self):
        if not self.closing:
            self.closing = True
            self.animate(.88)

    def restore(self, result):
        self.closing = True
        self.generation += 1
        self.stop_video()
        self.slide.stop()
        self.release.stop()
        self.release_player()
        self.cache = None
        self.pool.shutdown(wait=False, cancel_futures=True)
        fan = self.fan
        fan.preview = None
        fan.leaving.stop()
        fan.to = fan.pos_ = float(self.index)
        fan.speed = 0.
        fan.k = 1.
        fan.update()
        if result == QDialog.DialogCode.Accepted:
            path = fan.cards[self.index][0]
            fan.shut(now=True)
            fan.pane._open_path(path)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.select(self.index + (1 if key == Qt.Key.Key_Right else -1))
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not self.closing:
                self.accept()
        elif key in (Qt.Key.Key_Space, Qt.Key.Key_Escape):
            if not event.isAutoRepeat():
                self.reject()
        elif key == Qt.Key.Key_F11:
            self.full()
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self.select(self.index + (-1 if delta > 0 else 1))
        event.accept()
