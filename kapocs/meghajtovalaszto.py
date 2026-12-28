"""A Meghajtók lap (bal sáv, home gomb): az összes meghajtó az aktív panel fölött, a bedugott pendrive-okkal együtt."""
import os
import threading

from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QAbstractButton, QFrame, QGridLayout, QHBoxLayout, QMenu, QScrollArea, QToolButton, QWidget)

from .common import human_size, local_paths_from_mime, lucide_icon, lucide_pixmap, on_dark, page_text
from .elemek import SideButton
from .lemezallapot import GOOD, WARN
from .meghajtoadatok import Facts, collect
from .meghajtok import drive_icon_for
from .nyelv import tr


class DrivesButton(SideButton):
    """A bal sáv Meghajtók gombja. Ha fájlt tartanak fölé, kinyitja a listát, hogy egy kártyára lehessen ejteni."""
    def __init__(self, icon, tooltip, show, parent=None):
        super().__init__(icon, tooltip, on_drop=lambda _paths: show(), parent=parent)
        self.hold = QTimer(self, singleShot=True, interval=350)
        self.hold.timeout.connect(show)

    def dragEnterEvent(self, event):
        super().dragEnterEvent(event)
        if self._drag:
            self.hold.start()

    def dragLeaveEvent(self, event):
        self.hold.stop()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self.hold.stop()
        super().dropEvent(event)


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


def total_space(drives) -> tuple:
    """(szabad, összes) bájtban. Ami ugyanazon a köteten van (a Saját mappa és a Rendszer), csak egyszer számít."""
    from .rendszer import drive_device                       # (körbe hivatkoznának)
    seen = {}
    for drive in drives:
        if drive.usable and drive.total:
            device = drive.device or (drive_device(drive.path) if not drive.network and not drive.cloud else "")
            if device and device.startswith("/dev/"):
                device = os.path.realpath(device)
            else:
                device = drive.key
            seen[device] = (drive.free, drive.total)
    return sum(free for free, _total in seen.values()), sum(total for _free, total in seen.values())


class _Eject(QAbstractButton):
    """Leválasztó gomb a kártya sarkában; a betűk színével rajzolva, hogy minden háttéren kivehető legyen."""
    def __init__(self, card):
        super().__init__(card)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def paintEvent(self, _event):
        ink = inks()[0]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setOpacity(1 if self.isEnabled() else .4)
        glass = QColor(255, 255, 255) if ink.lightness() > 128 else QColor(18, 48, 60)
        glass.setAlpha(90 if self.underMouse() or self.hasFocus() else 34)
        p.setPen(QPen(ink, 1))
        p.setBrush(glass)
        p.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        mark = lucide_pixmap("eject", 42, ink.name(), 2, raw=True)
        if mark is not None and not mark.isNull():
            p.drawPixmap(self.rect().adjusted(6, 6, -6, -6), mark)
        else:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "⏏")
        p.end()


class DriveCard(QAbstractButton):
    """Egy meghajtó sora: ikon, név, állapot, a lemez adatai, és mennyi a foglalt és a szabad hely. Fájlt is lehet
    rá húzni, a külsőn leválasztó gomb van."""
    WIDE, CELL, LEFT = 236, 122, 96
    ROOMY = 820                                              # ennél keskenyebb sorban a jobb oldali adatok kimaradnak

    def __init__(self, drive, here, parent, window=None):
        super().__init__(parent)
        self.drive, self.here, self.window_, self._drag = drive, here, window, False
        self.icon = drive_icon_for(drive)
        self.eject, self.facts = None, Facts([drive.path])
        if window is not None:
            self.setAcceptDrops(drive.usable)
            if drive.external or drive.usable:
                self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                self.customContextMenuRequested.connect(lambda pos: window._volume_menu(self, self.drive, pos))
            if drive.external and drive.usable:
                self.eject = _Eject(self)
                self.eject.setToolTip(tr("Leválasztás"))
                self.eject.setAccessibleName(f"{tr('Leválasztás')}: {drive.label}")
                self.eject.setEnabled(drive.device not in window.external_volumes.jobs)
                self.eject.clicked.connect(lambda: window.eject_drive(self.drive))
        self.setMinimumWidth(self.WIDE)
        self._measure()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{drive.label}, {self.note()}")
        self.setToolTip(drive.describe())

    def _fonts(self) -> tuple:
        """(név és értékek, minden más)"""
        big, small = QFont(self.font()), QFont(self.font())
        size = max(8.0, self.font().pointSizeF())
        big.setBold(True)
        big.setPointSizeF(size * 1.18)
        small.setPointSizeF(size * .92)
        return big, small

    def _measure(self):
        """A sorok helye a betűmérethez igazodik, így nagy betűvel sem érnek egymásba."""
        big, small = (QFontMetrics(font).height() for font in self._fonts())
        self.name_at = 12, big
        self.info_at = 12 + big + 4, small
        self.bar_at = self.info_at[0] + small + 8
        self.space_at = self.bar_at + 9 + 7, small
        self.setFixedHeight(max(92, self.space_at[0] + small + 13))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._measure()

    def set_facts(self, facts):
        if facts != self.facts:
            self.facts = facts
            self.setToolTip(self.drive.describe() + (f"\n\n{facts.tip}" if facts.tip else ""))
            self.setAccessibleDescription(", ".join([*facts.details, facts.badge,
                                                     *(f"{name}: {value}" for name, value in facts.cells)]))
            self.update()

    def sizeHint(self):
        return QSize(self.WIDE, self.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.eject is not None:
            self.eject.setGeometry(self.width() - 44, (self.height() - 28) // 2, 28, 28)

    def dragEnterEvent(self, event):
        self._drag = bool(local_paths_from_mime(event.mimeData()))
        event.acceptProposedAction() if self._drag else event.ignore()
        self.update()

    def dragLeaveEvent(self, _event):
        self._drag = False
        self.update()

    def dropEvent(self, event):
        self._drag = False
        self.update()
        paths = local_paths_from_mime(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.window_._drop_on_drive(self.drive, paths)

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
        hot = self.underMouse() or self.hasFocus() or self._drag
        shine = QLinearGradient(box.topLeft(), box.bottomLeft())
        for at, alpha in ((0, 74 if hot else 44), (.5, 34 if hot else 16), (1, 50 if hot else 26)):
            shine.setColorAt(at, QColor(255, 255, 255, alpha))
        p.fillPath(path, shine)
        edge = QColor(222, 246, 255, 210 if hot else 105) if light else QColor(18, 48, 60, 190 if hot else 90)
        here = QColor(120, 236, 218) if light else QColor(14, 138, 128)
        p.setPen(QPen(here if self.here else edge, 2.2 if self.here else 1.3))
        p.drawPath(path)
        self.icon.paint(p, 16, (self.height() - 62) // 2, 62, 62)
        big, small = self._fonts()
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine
        edge_right = wide - (54 if self.eject is not None else 20)
        cells = self.facts.cells if wide >= self.ROOMY else []
        side = edge_right - len(cells) * self.CELL           # innen jobbra vannak a lemez adatai
        left, room = self.LEFT, side - self.LEFT - (24 if cells else 0)
        top, high = self.name_at
        p.setFont(big)
        p.setPen(ink)
        name = p.fontMetrics().elidedText(tr(drive.label), Qt.TextElideMode.ElideRight, room)
        p.drawText(QRectF(left, top, room, high), flags, name)
        self._paint_badge(p, small, ink, left + p.fontMetrics().horizontalAdvance(name) + 14, left + room)
        top, high = self.info_at
        p.setFont(small)
        fm = p.fontMetrics()
        p.setPen(soft)
        p.drawText(QRectF(left, top, room, high), flags,
                   fm.elidedText("   •   ".join(self.facts.details), Qt.TextElideMode.ElideRight, room))
        if drive.usable and drive.total > 0:                 # a sáv azt mutatja, mennyi foglalt
            part = max(0.0, min(1.0, 1 - drive.free / drive.total))
            bar = QRectF(left, self.bar_at, room, 9)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 46) if light else QColor(18, 48, 60, 46))
            p.drawRoundedRect(bar, 4.5, 4.5)
            p.setBrush(QColor(255, 122, 96) if part > .92 else QColor(255, 196, 92) if part > .8 else QColor(84, 222, 202))
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), max(9.0, bar.width() * part), bar.height()), 4.5, 4.5)
            top, high = self.space_at
            p.setPen(ink)
            used, free = f"{human_size(drive.total - drive.free)} {tr('foglalt')} ({part * 100:.0f}%)", self.note()
            if fm.horizontalAdvance(used) + fm.horizontalAdvance(free) + 16 <= room:
                p.drawText(QRectF(left, top, room, high), flags, used)
                p.drawText(QRectF(left, top, room, high), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, free)
            else:                                            # keskeny panelben a szabad hely a fontosabb
                p.drawText(QRectF(left, top, room, high), flags, fm.elidedText(free, Qt.TextElideMode.ElideRight, room))
        else:
            p.setPen(warn if drive.external else ink)
            p.drawText(QRectF(left, self.bar_at, room, self.space_at[1]), flags,
                       fm.elidedText(self.note(), Qt.TextElideMode.ElideRight, room))
        self._paint_cells(p, big, small, ink, soft, side, cells)
        p.end()

    def _paint_badge(self, p, font, ink, x, limit):
        """Az állapot a név mellett; ha nem fér ki, a buboréksúgóban akkor is ott van."""
        if not self.facts.badge:
            return
        p.setFont(font)
        wide, (top, high) = p.fontMetrics().horizontalAdvance(self.facts.badge) + 33, self.name_at
        if x + wide > limit:
            return
        tall = min(high, p.fontMetrics().height() + 5)
        chip = QRectF(x, top + (high - tall) / 2, wide, tall)
        color = {GOOD: QColor(84, 222, 202), WARN: QColor(255, 196, 92)}.get(self.facts.level, QColor(255, 122, 96))
        fill, line = QColor(color), QColor(color)
        fill.setAlpha(46)
        line.setAlpha(170)
        p.setBrush(fill)
        p.setPen(QPen(line, 1))
        p.drawRoundedRect(chip, tall / 2, tall / 2)
        p.setBrush(color)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(x + 12, chip.center().y()), 3.5, 3.5)
        p.setPen(ink)
        p.drawText(chip.adjusted(21, 0, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.facts.badge)

    def _paint_cells(self, p, big, small, ink, soft, x, cells):
        high_big, high_small = QFontMetrics(big).height(), QFontMetrics(small).height()
        top = (self.height() - high_big - high_small - 6) / 2
        line = QColor(ink)
        line.setAlpha(60)
        for name, value in cells:
            p.setPen(QPen(line, 1))
            p.drawLine(QPointF(x, 24), QPointF(x, self.height() - 24))
            for font, color, text, y, high in ((small, soft, name, top, high_small),
                                               (big, ink, value, top + high_small + 6, high_big)):
                p.setFont(font)
                p.setPen(color)
                p.drawText(QRectF(x + 4, y, self.CELL - 8, high), Qt.AlignmentFlag.AlignCenter,
                           p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, self.CELL - 8))
            x += self.CELL


class DrivePicker(QWidget):
    """Az üveglap. Esc, a home gomb vagy az ✕ bezárja, az üres részre kattintás nem; a két panel közös."""
    facts_ready = pyqtSignal(dict)

    def __init__(self, page):
        super().__init__(page)
        self.page, self.sig, self.cards = page, None, []
        self.facts, self._asking, self._ticks = {}, False, 0  # {kulcs: Facts}: háttérszál olvassa ki
        self.facts_ready.connect(self._show_facts)
        self.space, self._told = (0, 0), False               # (szabad, összes) minden meghajtón együtt
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(10)
        self.shut = QToolButton()
        self.shut.setText("✕")
        self.shut.setProperty("keepColor", True)
        self.shut.setToolTip(tr("Bezárás"))
        self.shut.clicked.connect(self.close_picker)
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
        lay.addWidget(self.shut, 0, Qt.AlignmentFlag.AlignTop)
        self.style_ink()
        self.scroll.viewport().setAutoFillBackground(False)
        self.timer = QTimer(self, interval=3000)             # a közben bedugott pendrive is jelenjen meg
        self.timer.timeout.connect(self._tick)
        self.hide()

    def style_ink(self):
        ink = inks()[0]
        color, glass = ink.name(), "255,255,255" if ink.lightness() > 128 else "18,48,60"
        self.setStyleSheet(f"QToolButton {{ color: {color}; background: rgba({glass},30); border: 1px solid"
                           f" rgba({glass},110); border-radius: 12px; min-width: 24px; min-height: 24px; }}"
                           f"QToolButton:hover {{ background: rgba({glass},80); }}"
                           "QScrollArea, QWidget#drivesBody { background: transparent; border: 0; }")

    def showEvent(self, event):
        super().showEvent(event)
        if not self.timer.isActive():
            self._ticks = 0
            self.timer.start()
        self._clip_panes()
        self._tell()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()                                    # más oldalon vagy a tálcán ne kérdezgesse a lemezeket
        self._clip_panes()
        self._tell()

    def is_open(self) -> bool:
        """Nyitva van-e; akkor is igaz, ha közben másik oldal látszik."""
        return not self.isHidden()

    def _tell(self):
        """Nyitáskor és csukáskor a cím, az összesített hely és a bal sáv is vált."""
        if self._told != self.is_open():
            self._told = self.is_open()
            self.page.drives_toggled()

    def _clip_panes(self):
        """Nyitva a panel fájljai nem látszanak, így az üveg teljesen áttetsző lehet."""
        for pane in self.page.panes():
            pane.clip_files()

    def drives(self) -> list:
        return self.page.ctrl.window.drive_list(everything=True)

    def toggle(self):
        if self.isVisible():
            self.close_picker()
        else:
            self.open()

    def open(self, effect=True):
        """effect: a fájlok helyén a böngészés effektjével jelenjen meg; más oldalról jövet nem kell."""
        if self.isVisible():
            return
        pane = self.page.pane()
        if effect:
            pane.leave_view()
        self.sig = None
        self.style_ink()
        self.refresh()
        self.place()
        self.show()
        self._on_top()
        self._ticks = 0
        self.ask_facts()
        here = next((card for card in self.cards if card.here), self.cards[0] if self.cards else self)
        here.setFocus()
        pane.arrive_view()

    def close_picker(self):
        if self.isVisible():
            pane = self.page.pane()
            pane.leave_view()
            self.dismiss()
            pane.view.setFocus()
            # A fókuszváltás és az eszköztár átrendezése után az aktuális mérettel rajzoljunk.
            pane.clip_files()
            pane.view.viewport().update()
            pane.arrive_view(forward=True)

    def dismiss(self):
        self.hide()

    def _tick(self):
        self.refresh()
        self._ticks += 1
        if self._ticks % 3 == 0:                             # a hőmérséklet változik
            self.ask_facts()

    def ask_facts(self):
        """A lemezek adatai háttérszálon: egy lassú lemez se akassza meg az ablakot."""
        if self._asking:
            return
        self._asking = True

        def work(drives=[card.drive for card in self.cards]):
            try:
                facts = collect(drives)
            except Exception:                                # noqa: BLE001 – adatok nélkül is használható a lap
                facts = {}
            try:
                self.facts_ready.emit(facts)
            except RuntimeError:                             # közben bezárták
                pass
        threading.Thread(target=work, name="kapocs-lemezadatok", daemon=True).start()

    def _show_facts(self, facts):
        self._asking = False
        self.facts.update(facts)
        self._show_known()

    def _show_known(self):
        for card in self.cards:
            if card.drive.key in self.facts:
                card.set_facts(self.facts[card.drive.key])

    def refresh(self):
        window, drives = self.page.ctrl.window, self.drives()
        open_now, jobs = self.page.pane().drive, window.external_volumes.jobs
        key = open_now.key if open_now is not None else None
        space, self.space = self.space, total_space(drives)
        sig = [(d.key, d.label, d.path, d.usable, d.external, d.device in jobs, d.key == key) for d in drives]
        if sig == self.sig:
            for card, drive in zip(self.cards, drives):      # csak a szabad hely változhatott
                card.drive = drive
                card.update()
            if space != self.space and self._told:
                self.page._update_free()
            return
        self.sig = sig
        focus = next((card.drive.key for card in self.cards if card.hasFocus()), None)
        for card in self.cards:
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = []
        for drive in drives:
            card = DriveCard(drive, drive.key == key, self.body, window)
            card.clicked.connect(lambda _=False, c=card: self.choose(c.drive))
            self.cards.append(card)
        self._arrange()
        self._show_known()
        if self.isVisible():
            self.ask_facts()
        for card in self.cards:
            if card.drive.key == focus:
                card.setFocus()
        if self._told:
            self.page._update_free()
            self.page.pane()._update_status()

    def choose(self, drive):
        pane = self.page.pane()
        if drive.usable:                                     # a még nem csatoltnál a lista marad, amíg elkészül
            pane.leave_view()
            self.dismiss()
        self.page.ctrl.window.open_any_drive(drive)
        pane._left = None                                    # ha mégsem nyílt meg, a képe ne maradjon a következő váltásra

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
        """Egymás alá, a teljes szélességben."""
        for n in range(self.grid.rowCount()):
            self.grid.setRowStretch(n, 0)
        for n, card in enumerate(self.cards):
            self.grid.addWidget(card, n, 0)
            card.show()
        self.grid.setRowStretch(len(self.cards), 1)

    def place(self):
        """Az aktív panel fájljai fölött."""
        frame = self.page.pane().frame
        top = frame.mapTo(self.page, frame.rect().topLeft())
        drawer = self.page.pane().drawer
        foot = drawer.height() + 2 * drawer.EDGE if drawer.on else 5           # a mappafa füle alul van
        self.setGeometry(top.x() + 5, top.y() + 5, frame.width() - 10, frame.height() - 5 - foot)
        if self.isVisible():
            self._on_top()

    def _on_top(self):
        self.raise_()
        self.page.bin.raise_()                               # két panelnél a Kuka félig alá lógna

    def mousePressEvent(self, event):
        event.accept()                                       # az alatta lévő fájlokra ne menjen át, és a lap is maradjon

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close_picker()
        else:
            super().keyPressEvent(event)
