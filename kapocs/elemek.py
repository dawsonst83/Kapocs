"""Közös felületi elemek: oldalfejléc, kártyák, ráhúzható területek, oldalsáv-gomb."""
from PyQt6.QtCore import QVariantAnimation
from .common import *  # noqa: F401,F403

# ================================================================ közös felületi elemek
def page_header(title: str, subtitle: str, lay: QVBoxLayout):
    t = QLabel(f"<h2 style='margin:0'>{title}</h2>")
    s = QLabel(subtitle)
    s.setWordWrap(True)
    s.setStyleSheet("color: palette(placeholder-text);")
    lay.addWidget(t)
    lay.addWidget(s)


def card_frame(w: QFrame):
    w.setFrameShape(QFrame.Shape.StyledPanel)
    w.setObjectName("card")
    w.setStyleSheet("QFrame#card { border: 1px solid rgba(190,205,212,115); border-radius: 10px; }")


class DropArea(QFrame):
    """Szaggatott keretes terület: ide lehet húzni, vagy rákattintva fájlt választani."""

    def __init__(self, text: str, on_drop, on_click=None, parent=None):
        super().__init__(parent)
        self.on_drop, self.on_click = on_drop, on_click
        self.setAcceptDrops(True)
        self.setMinimumHeight(110)
        if on_click:                                     # csak ha kattintani is lehet rá
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("drop")
        self._style(False)
        lay = QVBoxLayout(self)
        lbl = QLabel(text)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        lay.addWidget(lbl)

    def _style(self, hot: bool):
        color = "palette(highlight)" if hot else "palette(mid)"
        self.setStyleSheet(f"QFrame#drop {{ border: 2px dashed {color}; border-radius: 10px; }}")

    def mousePressEvent(self, event):
        if self.on_click and event.button() == Qt.MouseButton.LeftButton:
            self.on_click()

    def dragEnterEvent(self, event):
        if local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
            self._style(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._style(False)

    def dropEvent(self, event):
        self._style(False)
        paths = local_paths_from_mime(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.on_drop(paths)


class CardList(QScrollArea):
    """Görgethető lista az átvitelek kártyáinak (a legújabb felül)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.addStretch(1)
        self.setWidget(inner)
        self.hide()

    def add(self, card):
        self.box.insertWidget(0, card)
        card.destroyed.connect(self._update)
        self.show()

    def _update(self, *_):
        QTimer.singleShot(0, lambda: self.setVisible(self.box.count() > 1)
                          if not sip.isdeleted(self) else None)

    def cards(self):
        out = []
        for i in range(self.box.count()):
            w = self.box.itemAt(i).widget()
            if w is not None and not sip.isdeleted(w):
                out.append(w)
        return out


from PyQt6.QtGui import QLinearGradient, QFontMetrics, QPalette  # noqa: E402
from PyQt6.QtCore import QEvent, QRect, QRectF  # noqa: E402

SIDE_ICON_COL = 44          # a sáv ikonoszlopának szélessége (összecsukva ennyi a gomb)
SIDE_HOVER = ("#EEB04A", "#E07D2C")   # az egér alatti gomb háttere: narancs színátmenet


def button_qss(dark: bool, solid: bool = False) -> str:
    """Üveghatású gombok a Kapocs világos és sötét témájához. solid: bármilyen háttéren olvasható, tömörebb."""
    if uses_glass_tiles():
        from .folyekony_uveg import button_style
        return button_style(dark, solid)
    if dark:
        gloss, tint = "rgba(147,232,224,105)", "rgba(26,118,134,170)"
        hover, pressed = "rgba(95,209,196,180)", "rgba(22,108,124,210)"
        border, focus, foreground = "rgba(192,251,245,145)", "#9FE8DD", "#F1FFFD"
        disabled, muted = "rgba(123,158,168,60)", "#B5C9CB"
        if solid:
            gloss, tint = "rgba(44,134,143,225)", "rgba(18,88,102,225)"
            hover, pressed, disabled = "rgba(50,146,152,240)", "rgba(16,78,92,245)", "rgba(52,78,88,200)"
    else:
        gloss, tint = "rgba(248,255,255,218)", "rgba(121,208,218,156)"
        hover, pressed = "rgba(136,226,223,203)", "rgba(111,194,206,214)"
        border, focus, foreground = "rgba(255,255,255,225)", "#147782", "#174955"
        disabled, muted = "rgba(212,225,236,132)", "#586B7F"
    gradient = f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {gloss}, stop:1 {tint})"
    return (
        f"QPushButton, QToolButton {{ background: {gradient}; color: {foreground};"
        f" border: 1px solid {border}; border-radius: 7px; }}"
        "QPushButton { padding: 5px 14px; min-height: 18px; }"
        f"QPushButton:hover, QToolButton:hover {{ background: {hover}; }}"
        f"QPushButton:pressed, QPushButton:checked, QToolButton:pressed, QToolButton:checked"
        f" {{ background: {pressed}; }}"
        f"QPushButton:focus, QToolButton:focus {{ border: 1px solid {focus}; }}"
        f"QPushButton:disabled, QToolButton:disabled {{ background: {disabled}; color: {muted}; }}"
        "QPushButton:flat { padding: 5px 14px; }"
    )


def side_label(tooltip: str) -> str:
    """A kicsúszó sávban látszó név a buboréksúgó első részéből."""
    first = (tooltip or "").split("\n")[0]
    return first.split("  (")[0].split(" – ")[0].strip()


def merge_order(first, other) -> list:
    """first sorrendje, kiegészítve other többi elemével: mindegyik az other szerinti elődje után kerül."""
    out = list(dict.fromkeys(first))
    previous = None
    for key in other:
        if key not in out:
            out.insert(out.index(previous) + 1 if previous is not None else 0, key)
        previous = key
    return out


class SideOrder:
    """A bal sáv egy csoportja, amelynek az ikonjai egérrel át is rendezhetők.

    Minden gombnak order és order_key mezője van; a sorrend húzás közben azonnal látszik."""
    def __init__(self, layout, saved=None, on_saved=None):
        """saved() → a mentett kulcsok; on_saved(gombok) a húzás végén menti az új sorrendet."""
        self.layout, self.saved, self.on_saved = layout, saved, on_saved

    def add(self, button, key):
        button.order, button.order_key = self, key

    def _slots(self):
        widgets = ((i, self.layout.itemAt(i).widget()) for i in range(self.layout.count()))
        return [(i, w) for i, w in widgets if w is not None and getattr(w, "order", None) is self]

    def buttons(self):
        return [w for _i, w in self._slots()]

    def _place(self, buttons):
        slots = [i for i, _w in self._slots()]
        for button in buttons:
            self.layout.removeWidget(button)
        for slot, button in zip(slots, buttons):
            self.layout.insertWidget(slot, button)

    def apply(self, default):
        """A mentett sorrend visszaállítása; az új ikon a default szerinti szomszédja mellé kerül."""
        by_key = {button.order_key: button for button in self.buttons()}
        saved = [key for key in (self.saved() if self.saved else []) if key in by_key]
        self._place([by_key[key] for key in merge_order(saved, default) if key in by_key])

    def drag(self, button, y):
        """A húzott gomb helyet cserél a szomszédjával, ha az egér (képernyő-y) túljutott annak a közepén."""
        middle = lambda w: w.mapToGlobal(w.rect().center()).y()
        while True:
            buttons = self.buttons()
            shown = [b for b in buttons if not b.isHidden()]
            at = shown.index(button)
            if at > 0 and y < middle(shown[at - 1]):
                other = shown[at - 1]
            elif at + 1 < len(shown) and y > middle(shown[at + 1]):
                other = shown[at + 1]
            else:
                return
            a, b = buttons.index(button), buttons.index(other)
            buttons.insert(b, buttons.pop(a))
            before = button.pos()
            self._place(buttons)
            self.layout.activate()
            if button.pos() == before:                     # (még nincs elrendezve) ne keringjen
                return

    def finish(self):
        if self.on_saved is not None:
            self.on_saved(self.buttons())


class SideButton(QToolButton):
    """Bal sávos ikon. Ha `on_drop` meg van adva, fájlt is lehet rá húzni.
    Saját rajzolás: egér alatt narancs háttér; ha a sáv kicsúszott, az ikon mellett a név.
    Ha a név nem fér ki, rámutatáskor a gomb jobbra megnyúlik, és a teljes név olvasható (savnev.py)."""
    names_alone = False                      # a sáv keskeny marad: a szomszédok neve is látszik halványan
    wave = set()
    named = None                             # az a gomb, amelyiknek a teljes neve látszik; a hullám középpontja

    def __init__(self, icon: QIcon, tooltip: str, on_drop=None, parent=None, label=None):
        super().__init__(parent)
        self.on_drop = on_drop
        self.label = label
        self._drag = False
        self.live = False                    # piros pont az ikonon: most is dolgozik (Élő tolmács)
        self.order = None                    # SideOrder: ha van, a gomb húzással áthelyezhető
        self.order_key = ""
        self.moving = False
        self._pressed_at = None
        self.setCheckable(True)
        self.setAutoRaise(True)
        self.setIcon(icon)
        self.setIconSize(QSize(32, 32))
        self.setFixedSize(SIDE_ICON_COL, 44)
        self.setToolTip(tooltip)
        self.setAcceptDrops(on_drop is not None)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.whole = None                    # a teljes név rétege, amíg látszik (savnev.SideName)
        self.setMouseTracking(True)
        self.glow = QVariantAnimation(self)
        self.glow.setStartValue(0.)
        self.glow.setEndValue(1.)
        self.glow.setDuration(80)
        self.glow.valueChanged.connect(self.update_glow)
        self.whole_timer = QTimer(self, singleShot=True, interval=140)
        self.whole_timer.timeout.connect(self._show_whole)
        self.wave_exit = QTimer(self, singleShot=True, interval=85)
        self.wave_exit.timeout.connect(self._leave_wave)

    def text_label(self) -> str:
        return self.label or side_label(self.toolTip())

    def _name_font(self, bold) -> QFont:
        f = QFont(self.font())
        ps = f.pointSizeF()
        if ps > 0:
            f.setPointSizeF(ps * 1.05)
        elif f.pixelSize() > 0:                          # pixelben megadott betű (ott nincs pontméret)
            f.setPixelSize(round(f.pixelSize() * 1.05))
        if bold:
            f.setWeight(QFont.Weight.DemiBold)
        return f

    def _show_whole(self):
        """Ha a kicsúszott sávban nem fér ki a név, vagy a sáv keskeny marad, a gomb megnyúlik."""
        room = self.width() - SIDE_ICON_COL - 10
        need = self._name_width(True)
        if (self.whole is not None or self.names_alone or room <= 12 or need <= room or self.moving or self.isDown()
                or not self.underMouse() or not self.isVisible()):
            return
        from .savnev import SideName
        SideButton.drop_name()
        SideButton.named = self
        screen = self.screen().availableGeometry()
        most = screen.right() - 8 - self.mapToGlobal(QPoint(0, 0)).x()
        margin = SIDE_ICON_COL + 10
        full = max(self.width(), min(margin + need, most))
        self.whole = SideName(self, full)

    def _name_width(self, bold) -> int:
        return QFontMetrics(self._name_font(bold)).horizontalAdvance(self.text_label()) + 4

    @staticmethod
    def drop_name():
        """A kint lévő név eltüntetése, bármelyik gombé is."""
        for b in tuple(SideButton.wave):
            if not sip.isdeleted(b):
                b._hide_whole()
        SideButton.wave.clear()
        button, SideButton.named = SideButton.named, None
        if button is not None and not sip.isdeleted(button):
            button._hide_whole()

    def _hide_whole(self):
        SideButton.wave.discard(self)
        self.whole_timer.stop()
        if self.whole is not None:
            self.whole.grow.stop()
            self.whole.hide()
            self.whole.deleteLater()
            self.whole = None
        if SideButton.named is self:
            SideButton.named = None
            for b in tuple(SideButton.wave):
                if not sip.isdeleted(b) and b.whole:
                    b.whole.retract()

    def update_glow(self, _value):
        self.update()

    def _leave_wave(self):
        if SideButton.named is self:
            for b in tuple(SideButton.wave):
                if not sip.isdeleted(b) and b.whole:
                    b.whole.retract()

    def _wave(self, y=None):
        self.wave_exit.stop()
        from .savnev import SideName
        from PyQt6.QtWidgets import QListWidget
        root = self.parentWidget()
        while root.parentWidget() and root.objectName() != "side" and not isinstance(root, QListWidget):
            root = root.parentWidget()
        rows = sorted((b for b in root.findChildren(SideButton)
                       if b.isVisible() and b.names_alone and b.visibleRegion().contains(b.rect().center())),
                      key=lambda b: b.mapToGlobal(QPoint()).y())
        if self not in rows:
            return
        i = rows.index(self)
        offset = 0. if y is None else y / self.height() - .5
        center = max(0., min(len(rows) - 1, i + offset))
        active = {}
        for j in range(max(0, i - 2), min(len(rows), i + 3)):
            distance = abs(j - center)
            if distance < 2:
                active[rows[j]] = 1 - .54 * distance if distance <= 1 else .46 * (2 - distance)
        SideButton.named = self
        for b in tuple(SideButton.wave):
            if sip.isdeleted(b):
                SideButton.wave.discard(b)
            elif b not in active and b.whole:
                b.whole.retract()
        for b, level in active.items():
            if b.whole:
                b.whole.set_level(level)
                continue
            room = b.screen().availableGeometry().right() - b.mapToGlobal(QPoint()).x() - 8
            width = max(b.width(), min(room, max(206, SIDE_ICON_COL + 18 + b._name_width(True))))
            b.whole = SideName(b, width, level)
            SideButton.wave.add(b)

    def _hover_delay(self):
        if self.names_alone:
            if self.underMouse() and not self.moving and not self.isDown():
                self._wave()
            return
        self.whole_timer.start(140)

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip and self.names_alone:
            return True                                  # a név kinyílik; a buboréksúgó a következő ikont takarná
        return super().event(e)

    def enterEvent(self, e):
        super().enterEvent(e)
        self._hover_delay()
        if self.names_alone:
            self.glow.setDirection(QVariantAnimation.Direction.Forward)
            self.glow.start()
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        if self.names_alone:
            self.glow.setDirection(QVariantAnimation.Direction.Backward)
            self.glow.start()
        if self.names_alone and self.whole is not None:
            self.wave_exit.start()
        else:
            self._hide_whole()
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._hide_whole()
        if self.underMouse():                            # a sáv most csúszik ki: a név akkor jöjjön, ha már megállt
            self._hover_delay()

    def moveEvent(self, e):
        super().moveEvent(e)
        self._hide_whole()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._hide_whole()
        self.glow.stop()
        self.glow.setCurrentTime(0)

    def wheelEvent(self, e):
        self._hide_whole()                               # a sáv elgördül a név alól; megállva újra megjelenik
        self._hover_delay()
        super().wheelEvent(e)

    def contextMenuEvent(self, e):
        self._hide_whole()
        super().contextMenuEvent(e)

    def mousePressEvent(self, e):
        SideButton.drop_name()
        if e.button() == Qt.MouseButton.LeftButton and self.order is not None:
            self._pressed_at = e.globalPosition().toPoint()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.names_alone and not e.buttons() and not self.moving and not self.isDown():
            self._wave(e.position().y())
        here = e.globalPosition().toPoint()
        if self._pressed_at is None or not e.buttons() & Qt.MouseButton.LeftButton:
            super().mouseMoveEvent(e)
            return
        if not self.moving:
            if abs(here.y() - self._pressed_at.y()) < QApplication.startDragDistance():
                super().mouseMoveEvent(e)
                return
            self.moving = True
            self.setDown(False)                            # így az elengedés nem számít kattintásnak
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.order.drag(self, here.y())
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None:                               # sok ikonnál a sáv a húzással együtt görög
            area.ensureWidgetVisible(self, 0, 12)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self._pressed_at = None
        if self.moving:
            self.moving = False
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.update()
            self.order.finish()

    def _glass_row(self, p, r, hot):
        from .common import _tile_args
        dark = on_dark()
        selected = self.isChecked() or self.isDown()
        ink = QColor("#f4fdff" if dark or selected else "#102f46")
        r = r.adjusted(1, 2, -1, -2)
        gradient = QLinearGradient(r.topLeft(), r.bottomLeft())
        if selected:
            colors = ("#8beeff", "#167990", "#06506a", "#43cbdc")
            alpha = 210 if self.isDown() else 177
        else:
            colors = (("#c4faff", "#4386a8", "#104465", "#65bddd") if dark else
                      ("#ffffff", "#d0f1ff", "#8acbea", "#edffff"))
            alpha = 144 if hot else 76
        for pos, rgb, extra in zip((0, .13, .86, 1), colors, (63, 12, 0, 29)):
            color = QColor(rgb)
            color.setAlpha(min(255, alpha + extra))
            gradient.setColorAt(pos, color)
        edge = QLinearGradient(r.topLeft(), r.bottomLeft())
        edge.setColorAt(0, QColor(255, 255, 255, 225))
        edge.setColorAt(.55, QColor(150, 214, 240, 104))
        edge.setColorAt(1, QColor(95, 190, 218, 183))
        p.setBrush(gradient)
        p.setPen(QPen(QColor("#ffda89") if self.hasFocus() else edge, 1))
        p.drawRoundedRect(r, 10, 10)
        p.setPen(ink)
        p.setBrush(Qt.BrushStyle.NoBrush)
        x = (SIDE_ICON_COL - 22) // 2
        y = (self.height() - 22) // 2
        icon = self.icon()
        if icon_style() in PASTEL_STYLES:
            size = min(36, self.height() - 4)
            styled_icon(icon).paint(p, QRect((SIDE_ICON_COL-size)//2, (self.height()-size)//2, size, size))
            return ink
        glyph, _, letter = _tile_args.get(icon.cacheKey(), (None, None, None))
        mark = lucide_pixmap(glyph, 66, ink.name(), 1.8, raw=True) if glyph else None
        if mark is not None:
            p.drawPixmap(x, y, 22, 22, mark)
        elif letter:
            p.save()
            p.drawRoundedRect(QRectF(x+1, y+1, 20, 20), 4, 4)
            font = self.font()
            font.setPixelSize(12)
            p.setFont(font)
            p.drawText(QRect(x, y, 22, 22), Qt.AlignmentFlag.AlignCenter, letter[:2])
            p.restore()
        else:
            icon.paint(p, QRect(x-1, y-1, 24, 24))
        return ink

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_row(p, self.width(), (self.underMouse() or self._drag or self.moving) and self.isEnabled())
        if self.names_alone and self.isEnabled() and self.glow.currentValue():
            p.setOpacity(self.glow.currentValue())
            p.setPen(QPen(QColor(102, 240, 255, 190), 1.5))
            p.setBrush(QColor(64, 225, 245, 35))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 3, -2, -3), 9, 9)
        p.end()

    def paint_row(self, p, width, hot, opacity=1.):
        """A gomb a megadott szélességben: a sávban a sajátjában, a teljes névhez szélesebben."""
        r = QRectF(0, 0, width, self.height()).adjusted(0.5, 0.5, -0.5, -0.5)
        liquid = uses_glass_tiles()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, liquid)
        if liquid:
            ink = self._glass_row(p, r, hot)
        elif hot:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            a, b = QColor(SIDE_HOVER[0]), QColor(SIDE_HOVER[1])
            if self.isDown():
                a, b = a.darker(112), b.darker(112)
            g.setColorAt(0, a)
            g.setColorAt(1, b)
            p.setBrush(g)
        elif self.isChecked():
            p.setBrush(QColor(255, 255, 255, 46) if on_dark() else QColor(0, 0, 0, 30))
        else:
            p.setBrush(Qt.BrushStyle.NoBrush)
        if not liquid:
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(r, 9, 9)
            isz = self.iconSize().width()
            off = (SIDE_ICON_COL - isz) // 2
            styled_icon(self.icon()).paint(p, QRect(off, (self.height() - isz) // 2, isz, isz))
        if self.live:
            from .tolmacs.jelzes import dot
            dot(p, QRect((SIDE_ICON_COL - 30) // 2, (self.height() - 30) // 2, 30, 30))
        # név: csak ha a gomb szélesebb az ikonoszlopnál (kicsúszott sáv)
        room = width - SIDE_ICON_COL - 10
        if room > 12:
            col = ink if liquid else QColor("#FFFFFF") if hot else self.palette().color(QPalette.ColorRole.WindowText)
            col.setAlphaF(opacity * min(1.0, room / (40 if self.names_alone else 90)))   # becsúszás közben fokozatosan jelenik meg
            p.setPen(col)
            f = self._name_font(hot or self.isChecked())
            p.setFont(f)
            text = QFontMetrics(f).elidedText(self.text_label(), Qt.TextElideMode.ElideRight, room)
            p.drawText(QRect(SIDE_ICON_COL + 2, 0, room, self.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

    def dragEnterEvent(self, event):
        if self.on_drop and local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
            self._drag = True
            self.update()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._drag:                                   # már elfogadtuk: ne elemezze újra minden mozdulatnál
            event.acceptProposedAction()
        else:
            self.dragEnterEvent(event)

    def dragLeaveEvent(self, event):
        self._drag = False
        self.update()

    def dropEvent(self, event):
        self._drag = False
        self.update()
        paths = local_paths_from_mime(event.mimeData())
        if paths and self.on_drop:
            event.acceptProposedAction()
            self.on_drop(paths)


def center_over(dialog, page):
    """Megnyitás előtt hívandó: az ablak a page közepén jelenjen meg (ha az épp nem látszik, a nyitott oldalén)."""
    main = page.window() if page is not None else None
    if main is None or not main.isVisible() or main.isMinimized():
        return
    if not page.isVisible():
        page = getattr(main, "stack", None) or main
    box = QRect(page.mapTo(main, QPoint(0, 0)), page.size())
    if QApplication.platformName().startswith("wayland"):          # ott csak a KWin teheti arrébb az ablakot
        from .desktop.programablak import center_dialog
        center_dialog(dialog, main, box)
        return
    box.moveTopLeft(main.mapToGlobal(box.topLeft()))

    def put():
        place = QRect(QPoint(0, 0), dialog.size())
        place.moveCenter(box.center())
        dialog.move(place.topLeft())
    dialog.adjustSize()
    put()
    again = QTimer(dialog, singleShot=True, interval=0)            # a kérdések végső mérete csak megnyitáskor dől el
    again.timeout.connect(put)
    again.timeout.connect(again.deleteLater)
    again.start()


def confirm(parent, text: str, default_yes: bool = False, center=None) -> bool:
    """Igen/Nem kérdés magyar gombokkal; alapból a Nem van kiválasztva (törlésnél maradjon is így).
    default_yes: az Igen az alap, az Enter rögtön indítja. center: ennek az oldalnak a közepén nyílik meg."""
    from .uvegkerdes import GlassConfirm
    box = GlassConfirm(parent, APP_NAME, text, default_yes)
    if center is not None:
        center_over(box, center)
    yes = box.exec() == GlassConfirm.DialogCode.Accepted
    box.deleteLater()
    return yes


# ---------------------------------------------------------------- saját hátterek
from PyQt6.QtGui import QRadialGradient as _QRadialGradient
from PyQt6.QtCore import QPointF as _QPointF

BG_THEMES = {        # saját, kóddal rajzolt hátterek: (alapszín, [(x, y, sugár, szín), …])
    "Prizma": ("#e6edff", [(.08,.06,.55,"#caa7ff"),(.50,.40,.37,"#ffb6c4"),
                           (.31,.94,.52,"#a4c5ff"),(.95,.90,.48,"#65e7f2")]),
    "Naplemente": ("#FFE2C9", [(0.04, 0.06, 0.68, "#FFBE6A"), (0.98, 0.08, 0.76, "#F885A3"),
                               (0.84, 1.02, 0.72, "#FF7859"), (0.12, 1.0, 0.54, "#EA447D")]),
    "Kristály": ("#DAF3FF", [(0.02, 0.12, 0.68, "#78DFFE"), (0.9, 0.06, 0.65, "#B4A7FF"),
                             (0.91, 0.96, 0.74, "#45D9EA"), (0.12, 1.0, 0.54, "#8BA6F5")]),
    "Sarki fény": ("#DCECF8", [(0.04, 0.08, 0.62, "#A28AFE"), (0.87, 0.0, 0.62, "#4DCFBF"),
                               (0.95, 1.0, 0.78, "#718DFF"), (0.10, 1.0, 0.52, "#EA77D9")]),
    "Lagúna": ("#E4F2EF", [(0.0, 0.05, 0.6, "#7EC8E3"), (0.97, 0.05, 0.55, "#A8D5A2"),
                          (0.5, 1.1, 0.6, "#7FD6C2"), (0.8, 0.9, 0.35, "#9FC9F5")]),
    "Levendula": ("#ECEAF3", [(0.05, 0.0, 0.55, "#F7B7CF"), (0.95, 0.15, 0.5, "#9FC9F5"), (0.5, 1.05, 0.55, "#C9B6F2")]),
    "Hajnal": ("#FDE9E4", [(0.05, 0.0, 0.6, "#F9A8B8"), (0.9, 0.1, 0.55, "#FFC98B"), (0.55, 1.05, 0.6, "#E9B8F0")]),
    "Óceán": ("#E3F1F7", [(0.0, 0.1, 0.6, "#7EC8E3"), (0.95, 0.0, 0.55, "#9FB8F5"), (0.5, 1.1, 0.6, "#7FD6C2")]),
    "Erdő": ("#E8F1E6", [(0.0, 0.0, 0.6, "#A8D5A2"), (0.95, 0.2, 0.5, "#D9E6A0"), (0.45, 1.1, 0.6, "#8FCBB8")]),
    "Homok": ("#F5EFE6", [(0.1, 0.0, 0.6, "#F2D3A8"), (0.9, 0.1, 0.5, "#E8C1A0"), (0.5, 1.1, 0.6, "#F5E1B8")]),
    "Grafit": ("#E6E8EC", [(0.05, 0.0, 0.6, "#B8C2D1"), (0.95, 0.1, 0.5, "#C9D3E0"), (0.5, 1.1, 0.6, "#A9B4C4")]),
}
DEFAULT_THEME = "Prizma"
GLASS_ACCENTS = {
    "Prizma": ("#005a86", "#65edff"),
    "Naplemente": ("#8E274D", "#FFCA9F"),
    "Kristály": ("#154681", "#ACEBF7"),
    "Sarki fény": ("#552999", "#C9B0FF"),
}


def _mix(c1: str, c2: str, t: float) -> QColor:
    a, b = QColor(c1), QColor(c2)
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


def paint_theme(p, w, h, theme, dark=None):
    """A saját háttér; sötét módban ugyanaz a színvilág, esti (mély) változatban."""
    if dark is None:
        dark = is_dark()
    base, blobs = BG_THEMES.get(theme, BG_THEMES[DEFAULT_THEME])
    if dark and theme == "Prizma":
        base = "#070b15"
        blobs = [(.12,.06,.46,"#522795"),(.57,.40,.31,"#773737"),
                 (.34,.80,.42,"#284f99"),(.91,.92,.44,"#007c99")]
    elif dark:
        base = _mix(base, "#0E1216", 0.9).name()
        blobs = [(x, y, r, _mix(c, "#0E1216", 0.55).name()) for x, y, r, c in blobs]
    p.fillRect(0, 0, w, h, QColor(base))
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    for fx, fy, fr, c in blobs:
        r = fr * max(w, h)
        g = _QRadialGradient(_QPointF(fx * w, fy * h), r)
        col = QColor(c)
        g.setColorAt(0, col)
        col = QColor(c)
        col.setAlpha(0)
        g.setColorAt(1, col)
        p.setBrush(g)
        p.drawEllipse(_QPointF(fx * w, fy * h), r, r)


def theme_preview(theme, w=150, h=56, dark=None) -> QPixmap:
    pm = QPixmap(w, h)
    p = QPainter(pm)
    paint_theme(p, w, h, theme, dark)
    p.end()
    return pm



# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
