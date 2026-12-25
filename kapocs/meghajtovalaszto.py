"""A fájlkezelő home gombja: az összes meghajtó egy üveglapon az aktív panel fölött, a bedugott pendrive-okkal együtt."""
from PyQt6.QtCore import QEvent, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QAbstractButton, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QScrollArea, QToolButton,
                             QVBoxLayout, QWidget)

from .common import human_size, lucide_icon, on_dark, page_text
from .meghajtok import drive_icon_for
from .nyelv import tr


def inks() -> tuple:
    """(szöveg, halványabb szöveg, figyelmeztetés). A lap teljesen áttetsző, ezért a betű a háttérhez igazodik."""
    if QColor(page_text("#F4FCFF" if on_dark() else "#1D2B33")).lightness() > 128:
        return QColor("#F4FCFF"), QColor("#C6E4EE"), QColor(255, 214, 140)
    return QColor("#12303C"), QColor("#36566A"), QColor("#8A4B00")


def space_note(drive) -> str:
    """Mennyi szabad, vagy miért nem használható."""
    if not drive.usable:
        if drive.external:
            return tr("Kattints a csatoláshoz")
        return tr("Nem elérhető") if not drive.online else tr("Nincs csatolva")
    if not drive.total:
        return ""
    return f"{human_size(drive.free)} {tr('szabad')} / {human_size(drive.total)}"


class DriveCard(QAbstractButton):
    """Egy meghajtó: ikon, név, hely, és mennyi szabad."""
    WIDE, HIGH = 236, 92

    def __init__(self, drive, here, parent):
        super().__init__(parent)
        self.drive, self.here = drive, here
        self.icon = drive_icon_for(drive)
        self.setMinimumWidth(self.WIDE)
        self.setFixedHeight(self.HIGH)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{drive.label}, {self.note()}")
        self.setToolTip(drive.describe())

    def sizeHint(self):
        return QSize(self.WIDE, self.HIGH)

    def note(self) -> str:
        return space_note(self.drive)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def event(self, event):
        if event.type() in (QEvent.Type.HoverEnter, QEvent.Type.HoverLeave, QEvent.Type.Enter, QEvent.Type.Leave):
            self.update()
        return super().event(event)

    def paintEvent(self, _event):
        drive, wide = self.drive, self.width()
        ink, soft, warn = inks()
        light = ink.lightness() > 128
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        path = QPainterPath()
        path.addRoundedRect(box, 14, 14)
        hot = self.underMouse() or self.hasFocus()
        shine = QLinearGradient(box.topLeft(), box.bottomLeft())
        for at, alpha in ((0, 74 if hot else 44), (.5, 34 if hot else 16), (1, 50 if hot else 26)):
            shine.setColorAt(at, QColor(255, 255, 255, alpha))
        p.fillPath(path, shine)
        edge = QColor(222, 246, 255, 210 if hot else 105) if light else QColor(18, 48, 60, 190 if hot else 90)
        here = QColor(120, 236, 218) if light else QColor(14, 138, 128)
        p.setPen(QPen(here if self.here else edge, 2.2 if self.here else 1.3))
        p.drawPath(path)
        self.icon.paint(p, 13, (self.height() - 46) // 2, 46, 46)
        left, room = 70, wide - 70 - 14
        font = p.font()
        small = p.font()
        small.setPointSizeF(max(7.0, font.pointSizeF() * .88))
        font.setBold(True)
        p.setFont(font)
        p.setPen(ink)
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine
        fm = p.fontMetrics()
        p.drawText(QRectF(left, 9, room, 22), flags, fm.elidedText(tr(drive.label), Qt.TextElideMode.ElideRight, room))
        p.setFont(small)
        fm = p.fontMetrics()
        p.setPen(soft)
        p.drawText(QRectF(left, 30, room, 18), flags, fm.elidedText(drive.path, Qt.TextElideMode.ElideMiddle, room))
        full = drive.usable and drive.total > 0
        if full:                                             # a sáv azt mutatja, mennyi foglalt
            part = max(0.0, min(1.0, 1 - drive.free / drive.total))
            bar = QRectF(left, 53, room, 6)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 46) if light else QColor(18, 48, 60, 46))
            p.drawRoundedRect(bar, 3, 3)
            p.setBrush(QColor(255, 122, 96) if part > .92 else QColor(255, 196, 92) if part > .8 else QColor(84, 222, 202))
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), max(6.0, bar.width() * part), bar.height()), 3, 3)
        p.setPen(ink if full or not drive.external else warn)
        p.drawText(QRectF(left, 62 if full else 52, room, 18), flags,
                   fm.elidedText(self.note(), Qt.TextElideMode.ElideRight, room))
        p.end()


class DrivePicker(QWidget):
    """Az üveglap. Esc, a home gomb vagy az üres rész bezárja; a két panel közös."""

    def __init__(self, page):
        super().__init__(page)
        self.page, self.sig, self.cards, self.columns = page, None, [], 0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        self.title = QLabel(tr("Meghajtók"))
        font = self.title.font()
        font.setPointSizeF(font.pointSizeF() * 1.25)
        font.setBold(True)
        self.title.setFont(font)
        self.shut = QToolButton()
        self.shut.setText("✕")
        self.shut.setProperty("keepColor", True)
        self.shut.setToolTip(tr("Bezárás"))
        self.shut.clicked.connect(self.close_picker)
        head.addWidget(self.title)
        head.addStretch(1)
        head.addWidget(self.shut)
        lay.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.body.setObjectName("drivesBody")
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(12)
        self.scroll.setWidget(self.body)
        lay.addWidget(self.scroll, 1)
        self.style_ink()
        self.scroll.viewport().setAutoFillBackground(False)
        self.timer = QTimer(self, interval=3000)             # a közben bedugott pendrive is jelenjen meg
        self.timer.timeout.connect(self.refresh)
        self.hide()

    def style_ink(self):
        ink = inks()[0]
        color, glass = ink.name(), "255,255,255" if ink.lightness() > 128 else "18,48,60"
        self.setStyleSheet(f"QLabel {{ color: {color}; background: transparent; }}"
                           f"QToolButton {{ color: {color}; background: rgba({glass},30); border: 1px solid"
                           f" rgba({glass},110); border-radius: 12px; min-width: 24px; min-height: 24px; }}"
                           f"QToolButton:hover {{ background: rgba({glass},80); }}"
                           "QScrollArea, QWidget#drivesBody { background: transparent; border: 0; }")

    def showEvent(self, event):
        super().showEvent(event)
        self._clip_panes()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._clip_panes()

    def _clip_panes(self):
        """Nyitva a panel fájljai nem látszanak, így az üveg teljesen áttetsző lehet."""
        for pane in self.page.panes():
            pane.clip_files()

    def drives(self) -> list:
        return self.page.ctrl.window.drive_list(everything=True)

    def toggle(self):
        if self.isVisible():
            self.close_picker()
            return
        self.sig = None
        self.style_ink()
        self.refresh()
        self.place()
        self.show()
        self._on_top()
        self.timer.start()
        here = next((card for card in self.cards if card.here), self.cards[0] if self.cards else self)
        here.setFocus()

    def close_picker(self):
        if self.isVisible():
            self.dismiss()
            self.page.pane().view.setFocus()

    def dismiss(self):
        self.timer.stop()
        self.hide()

    def refresh(self):
        drives = self.drives()
        open_now = self.page.pane().drive
        key = open_now.key if open_now is not None else None
        sig = [(d.key, d.label, d.path, d.usable, d.total, d.free // (1 << 26), d.key == key) for d in drives]
        if sig == self.sig:
            return
        self.sig = sig
        focus = next((card.drive.key for card in self.cards if card.hasFocus()), None)
        for card in self.cards:
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = []
        for drive in drives:
            card = DriveCard(drive, drive.key == key, self.body)
            card.clicked.connect(lambda _=False, d=drive: self.choose(d))
            self.cards.append(card)
        self.columns = 0
        self._arrange()
        for card in self.cards:
            if card.drive.key == focus:
                card.setFocus()

    def choose(self, drive):
        self.dismiss()
        self.page.ctrl.window.open_any_drive(drive)

    def menu(self, pane) -> QMenu:
        """Az útvonalsáv „/” gombjának listája: minden meghajtó, a végén a rendszer gyökérmappája."""
        pane.activate()
        menu = QMenu(pane)
        for drive in self.drives():
            action = menu.addAction(drive_icon_for(drive), tr(drive.label).replace("&", "&&") + "\t" + space_note(drive))
            action.setToolTip(drive.describe())
            action.triggered.connect(lambda _=False, d=drive: self.choose(d))
            if pane.drive is not None and pane.drive.key == drive.key:
                font = action.font()
                font.setBold(True)
                action.setFont(font)
        menu.addSeparator()
        menu.addAction(lucide_icon("folder", "#5D6166"), tr("Gyökérmappa") + " ( / )", lambda: pane.go("/"))
        return menu

    def _arrange(self):
        room = max(1, self.width() - 36)
        columns = max(1, min(len(self.cards) or 1, (room + 12) // (DriveCard.WIDE + 12)))
        if columns == self.columns:
            return
        self.columns = columns
        for n, card in enumerate(self.cards):
            self.grid.addWidget(card, n // columns, n % columns)
            card.show()
        for n in range(self.grid.columnCount()):
            self.grid.setColumnStretch(n, 1 if n < columns else 0)
        for n in range(self.grid.rowCount()):
            self.grid.setRowStretch(n, 0)
        self.grid.setRowStretch((len(self.cards) + columns - 1) // columns, 1)

    def place(self):
        """Az aktív panel fájljai fölött."""
        frame = self.page.pane().frame
        top = frame.mapTo(self.page, frame.rect().topLeft())
        crumb, drawer = self.page.pane().crumb, self.page.pane().drawer
        head, foot = ((5, drawer.height() + 2 * drawer.EDGE) if drawer.on      # az elérési út alul van
                      else (crumb.geometry().bottom() + 5, 5))
        self.setGeometry(top.x() + 5, top.y() + head, frame.width() - 10, frame.height() - head - foot)
        self._arrange()
        if self.isVisible():
            self._on_top()

    def _on_top(self):
        self.raise_()
        self.page.bin.raise_()                               # két panelnél a Kuka félig alá lógna

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()

    def mousePressEvent(self, event):
        event.accept()                                       # az alatta lévő fájlokra ne menjen át
        self.close_picker()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close_picker()
        else:
            super().keyPressEvent(event)
