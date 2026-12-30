"""Két egymás melletti panelnél a mappafa és alatta az elérési út a panel alján lévő fülből nyílik felfelé, így több hely
marad a fájloknak. A gombostűvel nyitva marad, és a fájlok fölötte férnek el. A magassága a felső szélével állítható."""
import os

from PyQt6.QtCore import QEasingCurve, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QAbstractItemView, QFrame, QHBoxLayout, QLabel, QToolButton, QTreeView, QVBoxLayout, QWidget

from . import felulet
from .common import lucide_pixmap, on_dark, page_icon, page_text
from .meghajtosorok import DriveRows
from .nyelv import tr


class _PathHandle(QWidget):
    """A mindig látszó fül: nyíl és az aktuális mappa neve."""

    def __init__(self, drawer):
        super().__init__(drawer)
        self.drawer = drawer
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def text(self) -> str:
        page = self.drawer.page
        if page._drives_open() and page.pane() is page:      # a Meghajtók lapon még nincs mappa
            return tr("Mappák")
        path = self.drawer.crumb._current_path
        return os.path.basename(path) or path

    def mousePressEvent(self, event):
        event.accept()
        if event.button() == Qt.MouseButton.LeftButton:
            self.drawer.page.activate()
            self.drawer.open_now()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        light = self.drawer.light_ink                        # világos betű alá sötét, sötét alá világos sáv
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(4, 20, 30, 120) if light else QColor(255, 255, 255, 150))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 6, 6)
        font = p.font()
        font.setPixelSize(13)                                # a fül magasságához mérve, nagy betűméretnél is kifér
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        metrics = p.fontMetrics()
        text = metrics.elidedText(self.text(), Qt.TextElideMode.ElideMiddle, max(0, self.width() - 48))
        wide = metrics.horizontalAdvance(text) + 20
        left = (self.width() - wide) // 2
        arrow = lucide_pixmap("chevron-down" if self.drawer.is_open() else "chevron-up", 14,
                              page_icon("#9FE8DD" if on_dark() else "#17838F"), 2)
        if arrow is not None:
            p.drawPixmap(left, (self.height() - 14) // 2, arrow)
        p.setPen(QColor("#FFFFFF" if light else "#12303C"))
        p.drawText(QRect(left + 20, 0, wide, self.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine, text)
        p.end()


class _Grip(QWidget):
    """A nyitott fiók felső széle: húzva a magassága állítható, dupla kattintásra megint az alapméret."""

    def __init__(self, drawer):
        super().__init__(drawer)
        self.drawer, self.held = drawer, None                # held: ennyivel a felső szél alatt fogták meg
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setToolTip("Húzd fel vagy le a magasság állításához; dupla kattintásra az alapméret")

    def mousePressEvent(self, event):
        event.accept()
        if event.button() == Qt.MouseButton.LeftButton:
            self.held = event.position().y()

    def mouseMoveEvent(self, event):
        if self.held is not None:
            top = self.mapTo(self.drawer.page.frame, event.position().toPoint()).y() - self.held
            self.drawer.resize_to(self.drawer.geometry().bottom() + 1 - top)

    def mouseReleaseEvent(self, _event):
        if self.held is not None:
            self.held = None
            self.drawer.resized()

    def mouseDoubleClickEvent(self, event):
        event.accept()
        self.held = None
        self.drawer.part = self.drawer.PART
        self.drawer.resize_to(self.drawer.full())
        self.drawer.resized()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 150) if self.drawer.light_ink else QColor(18, 48, 60, 120))
        p.drawRoundedRect(QRectF(self.width() / 2 - 21, 3, 42, 3), 1.5, 1.5)
        p.end()


class PathDrawer(QFrame):
    """A panel aljához simuló fül. Rámutatásra vagy kattintásra a mappafa és az útvonalsáv felfelé kicsúszik
    belőle a fájlok fölé; az egér elvitelére visszacsúszik, de kézi szerkesztés közben és rögzítve nyitva marad."""
    NARROW, EDGE = 22, 4
    PART, MOST, LEAST = .25, .7, 60                          # a panel magasságának ekkora része; legfeljebb; a fa legalább

    def __init__(self, page):
        super().__init__(page.frame)
        self.page, self.crumb = page, page.crumb
        self.on, self.pinned, self.folders = False, False, None
        self.setObjectName("path_drawer")
        self.body = QWidget(self)                            # ez vágja le a még ki nem csúszott részt
        self.handle = _PathHandle(self)
        self.grip = _Grip(self)
        self.part = self.PART
        self.anim = QVariantAnimation(self)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(lambda value: self._set_height(int(value)))
        self.open_timer = QTimer(self, singleShot=True, interval=250)
        self.open_timer.timeout.connect(lambda: self._slide(True))
        self.close_timer = QTimer(self, singleShot=True, interval=300)
        self.close_timer.timeout.connect(lambda: self._slide(False))
        self._h, self.behind = self.NARROW, None
        self.crumb.path_shown.connect(self._path_shown)
        self.crumb.edit_finished.connect(self.close_timer.start)
        self.crumb.menu_closed.connect(self.close_timer.start)
        self.style()
        self.hide()

    def style(self):
        self.glass = self.page.ctrl.opt("glass", True)
        default = "#E6EAEE" if on_dark() else "#1D2B33"
        self.light_ink = QColor(page_text(default) if self.glass else default).lightness() > 128
        if self.folders is not None:
            self.folders.setStyleSheet(self.page.ftree.tree_sheet())
        self.update()

    # --- mappafa
    def add_tree(self, side):
        """A szélső mappafa (side) mappái itt is megnyithatók; a modelljük közös."""
        self.folders = QWidget(self.body)
        box = QVBoxLayout(self.folders)
        box.setContentsMargins(4, 0, 2, 0)
        box.setSpacing(2)
        head = QHBoxLayout()
        head.setContentsMargins(6, 0, 0, 0)
        head.addWidget(QLabel("<b>Mappák</b>"))
        head.addStretch(1)
        self.pin = QToolButton(self.folders)
        self.pin.setText("📌")
        self.pin.setCheckable(True)
        self.pin.setAutoRaise(True)
        self.pin.setToolTip("Rögzítés: a mappafa nyitva marad, a fájlok fölé kerülnek")
        self.pin.toggled.connect(self._pin_toggled)
        head.addWidget(self.pin)
        box.addLayout(head)
        self.tree = QTreeView(self.folders)
        self.tree.setModel(side.dmodel)
        for column in (1, 2, 3):
            self.tree.hideColumn(column)
        self.tree.setHeaderHidden(True)
        self.tree.setAnimated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setFrameShape(QFrame.Shape.NoFrame)
        self.tree.setMouseTracking(True)
        self.tree.clicked.connect(side._clicked)
        self.drives = DriveRows(self.page, self.folders)     # alacsony, széles hely: a meghajtók a mappák mellett
        both = QHBoxLayout()
        both.setSpacing(8)
        both.addWidget(self.drives, 1)
        both.addWidget(self.tree, 2)
        box.addLayout(both, 1)
        self.style()

    def tree_high(self) -> int:
        """A mappafa magassága; 0, ha a Beállításokban ki van kapcsolva."""
        if self.folders is None or not self.page.ctrl.opt("files_tree", True):
            return 0
        frame = self.page.frame
        high = round(self.part * frame.height())
        if self.pinned:                                      # a fájloknak is marad hely, különben az ablak nőne meg tőle
            above = frame.layout().contentsMargins().top() + self.page.views.minimumSizeHint().height()
            high = min(high, frame.height() - above - 2 * self.EDGE - 12)
        return max(self.LEAST, high - self._rest())

    def _rest(self) -> int:
        """A mappafa alatti rész: az elérési út és a fül."""
        return self.NARROW + self.crumb.height() + 6

    def resize_to(self, high):
        """Húzás közben: a fiók ekkora legyen."""
        self.anim.stop()
        self.part = max(.1, min(self.MOST, high / max(1, self.page.frame.height())))
        self._set_height(self.full())

    def resized(self):
        """A méret a két panelen közös, és megmarad."""
        self.page.ctrl.settings.setValue("files/drawer_part", self.part)
        for page in self.page.panes():
            if page.drawer is not self:
                page.drawer.part = self.part
                page.drawer.place()
        if not self.pinned:
            self.page.views.clearMask()                      # a mögötte sejlő kép az új mérethez
            self._take_behind()
            self.page.clip_files()
            self.update()
            if not self.underMouse():
                self.close_timer.start()

    def sync(self):
        """Az aktuális mappa kijelölése a fában (a szülők kinyílnak)."""
        if not self.on or not self.tree_high():
            return
        self.drives.mark()
        root = self.page.ftree.tree.rootIndex()
        if self.tree.rootIndex() != root:
            self.tree.setRootIndex(root)
        index = self.page.ftree.dmodel.index(self.crumb._current_path or "")
        if index.isValid():
            self.tree.setCurrentIndex(index)
            self.tree.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _pin_key(self) -> str:
        return "files_drawer_pinned_first" if self.page.main is self.page else "files_drawer_pinned"

    def _pin_toggled(self, on, save=True):
        self.pinned = on
        if save:
            self.page.ctrl.settings.setValue("opt/" + self._pin_key(), on)
        self.anim.stop()
        if on:
            self.behind = None
            self._set_height(self.full())
            self.drives.refresh()
            self.sync()
        else:
            self._make_room()
            self.close_timer.start()

    def _make_room(self):
        """Rögzítve a fájlok a nyitott fiók fölött érnek véget."""
        inside = self.page.frame.layout()
        low = (self.full() if self.pinned else self.NARROW) + 2 * self.EDGE if self.on else 5
        if inside.contentsMargins().bottom() != low:
            inside.setContentsMargins(5, 5, 5, low)
            inside.activate()

    def full(self) -> int:
        return self._rest() + self.tree_high()

    def is_open(self) -> bool:
        return self._h > self.NARROW

    def set_on(self, on):
        """Be: az útvonalsáv ide költözik. Ki: vissza a panel tetejére."""
        if on == self.on:
            return
        self.on = on
        self.anim.stop()
        self.open_timer.stop()
        self.close_timer.stop()
        self.crumb.end_edit(submit=False)
        self.close_timer.stop()
        self._h, self.behind = self.NARROW, None
        try:
            self.part = max(.1, min(self.MOST, float(self.page.ctrl.settings.value("files/drawer_part", self.PART))))
        except (TypeError, ValueError):
            self.part = self.PART
        pinned = on and self.tree_high() > 0 and self.page.ctrl.opt(self._pin_key(), False)
        self.pinned = pinned
        if self.folders is not None:
            self.pin.blockSignals(True)
            self.pin.setChecked(pinned)
            self.pin.blockSignals(False)
        inside = self.page.frame.layout()
        if on:
            inside.removeWidget(self.crumb)
            self.crumb.setParent(self.body)
        else:
            inside.insertWidget(0, self.crumb)
        self._make_room()
        self.crumb.show()
        self.setVisible(on)
        self.body.setVisible(pinned)
        inside.activate()
        self.style()
        self.place()
        if pinned:
            self.drives.refresh()
            self.sync()

    def place(self):
        if self.on:
            frame = self.page.frame
            if self.pinned:                                  # az ablak átméretezésekor is a teljes magasságában áll
                self._h = self.full()
                self._make_room()
            self.setGeometry(5, frame.height() - self.EDGE - self._h, max(1, frame.width() - 10), self._h)
            self.raise_()
        self.page.clip_files()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        room = max(0, self.height() - self.NARROW)
        self.body.setGeometry(0, 0, self.width(), room)
        self.handle.setGeometry(0, room, self.width(), self.NARROW)
        self.grip.setGeometry(0, 0, max(1, self.width()), 9)
        self.grip.setVisible(self.on and self.is_open() and self.tree_high() > 0)
        self.grip.raise_()
        if self.on:
            high = self.tree_high()
            if self.folders is not None:
                self.folders.setVisible(high > 0)
                self.folders.setGeometry(4, 8, max(1, self.width() - 8), max(0, high - 8))
            self.crumb.setGeometry(4, 4 + high, max(1, self.width() - 8), self.crumb.height())

    def covered(self, widget) -> int:
        """A widget alsó részéből ennyi képpont van a nyitott sáv alatt."""
        if not self.on or not self.is_open() or not widget.isVisible():
            return 0
        return min(widget.height(), max(0, widget.geometry().bottom() + 1 - self.y()))

    # --- nyitás, csukás
    def _set_height(self, height):
        self._h = height
        self.body.setVisible(self.is_open())
        self.place()
        self.page.path_moved()
        self.update()

    def _slide(self, up, forced=False):
        if not self.on or (up and not forced and not self.underMouse()):
            return
        if not up and (self.pinned or self.grip.held is not None or self.crumb._editing or self.crumb.menu is not None
                       or self.underMouse()):
            return
        if up:
            self.close_timer.stop()
            self.style()
            if not self.is_open():
                self._take_behind()
                if self.folders is not None:
                    self.drives.refresh()
                self.sync()
                self.body.show()                             # a szerkesztőmező csak látható sávban kaphat fókuszt
        self.anim.stop()
        self.anim.setStartValue(self._h)
        self.anim.setEndValue(self.full() if up else self.NARROW)
        self.anim.setDuration(felulet.duration(190))
        self.anim.start()

    def open_now(self):
        self.open_timer.stop()
        self._slide(True, forced=True)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.close_timer.stop()
        if self._h < self.full():
            self.open_timer.start()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.open_timer.stop()
        self.close_timer.start()

    def _path_shown(self, path):
        self.handle.setToolTip(path)
        self.handle.update()
        if self.is_open():
            self.sync()

    # --- tejüveg
    def _take_behind(self):
        """A sáv alá kerülő fájlok elmosott képe."""
        self.behind = None
        views = self.page.results if self.page.results.isVisible() else self.page.views
        high = self.full() - self.NARROW
        if not self.glass or not views.isVisible() or views.height() <= high:
            return
        shot = views.grab(QRect(0, views.height() - high, views.width(), high))
        self.behind = shot.scaled(max(1, views.width() // 14), max(1, high // 14),
                                  Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        box = QRectF(self.rect()).adjusted(.8, .8, -.8, -.8)
        path = QPainterPath()
        path.addRoundedRect(box, 9, 9)
        if not self.glass:
            dark = on_dark()
            p.setPen(QPen(QColor(255, 255, 255, 35) if dark else QColor(0, 0, 0, 40), 1))
            p.setBrush(QColor("#1B2027" if dark else "#F6FAFB"))
            p.drawPath(path)
            p.end()
            return
        if self.behind is not None and self.is_open():
            p.save()
            p.setClipPath(path)
            p.setOpacity(.75)
            p.drawPixmap(QRect(0, self._h - self.full(), self.width(), self.full() - self.NARROW), self.behind)
            p.restore()
        light = self.light_ink                               # világos betű alá sötétebb, sötét alá világos üveg
        p.fillPath(path, QColor(6, 22, 32, 145) if light else QColor(255, 255, 255, 150))
        edge = QLinearGradient(QPointF(0, 0), QPointF(self.width(), 0))
        for at, alpha in ((0, 190), (.3, 90), (.7, 70), (1, 170)):
            edge.setColorAt(at, QColor(255, 255, 255, alpha))
        p.setPen(QPen(edge, 1.4))
        p.drawPath(path)
        p.end()
