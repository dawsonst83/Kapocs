"""A Kapocs szerkesztőjének szabad pozíciói ablakos és asztali módban."""

import json

from PyQt6 import sip
from PyQt6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QGridLayout, QToolButton, QWidget, QWidgetItem

from kapocs import kezdolap_racs
from kapocs.common import GAP, lucide_icon
from kapocs.kezdolap_racs import MIME, DashWidget, EditOverlay
from kapocs.nyelv import tr


POSITIONS_KEY = "home/desktop_card_positions"
RESPONSIVE_HEIGHT_CARDS = ("clean", "cpu", "gpu", "mem", "net", "openrgb", "cooling")


BASE_COLUMNS = kezdolap_racs.COLS
BASE_SIZES = kezdolap_racs.SIZES


def fit_grid_to_width(dash, width):
    from kapocs import kezdolap

    columns = max(BASE_COLUMNS, round(width * 48 / 3440))
    previous = kezdolap_racs.COLS
    kezdolap.COLS = kezdolap_racs.COLS = columns
    kezdolap_racs.SIZES = tuple((name, round(span * columns / BASE_COLUMNS)) for name, span in BASE_SIZES)
    kezdolap_racs.SNAP = tuple(range(1, columns + 1))
    for column in range(max(previous, columns)):
        dash.grid.setColumnStretch(column, int(column < columns))
    return columns


def snap_position(target, neighbors, gap, tolerance=16):
    x, y = target.x(), target.y()
    right, bottom = x + target.width(), y + target.height()
    gap_x, gap_y, align_x, align_y, trailing_x, trailing_y = [], [], [], [], [], []
    for neighbor in neighbors:
        left, top = neighbor.x(), neighbor.y()
        outer_right, outer_bottom = left + neighbor.width(), top + neighbor.height()
        if y < outer_bottom and bottom > top:
            gap_x.extend((outer_right + gap, left - target.width() - gap))
        if x < outer_right and right > left:
            gap_y.extend((outer_bottom + gap, top - target.height() - gap))
        if min(abs(x - outer_right - gap), abs(right + gap - left)) <= tolerance:
            align_y.append(top)
            trailing_y.append(outer_bottom - target.height())
        if min(abs(y - outer_bottom - gap), abs(bottom + gap - top)) <= tolerance:
            align_x.append(left)
            trailing_x.append(outer_right - target.width())

    def nearest(value, *groups):
        for choices in groups:
            if choices:
                candidate = min(choices, key=lambda edge: abs(edge - value))
                if abs(candidate - value) <= tolerance:
                    return candidate
        return value

    return QPoint(nearest(x, align_x, gap_x, trailing_x), nearest(y, align_y, gap_y, trailing_y))


def free_card_position(target, neighbors, bounds, gap):
    """A legközelebbi, hézaggal együtt szabad hely a kártyának."""
    blocked = [rect.adjusted(-gap, -gap, gap, gap) for rect in neighbors]
    if not any(target.intersects(rect) for rect in blocked):
        return target.topLeft()

    max_x = max(0, bounds.width() - target.width())
    max_y = max(0, bounds.height() - target.height())
    xs = {target.x(), 0, max_x}
    ys = {target.y(), 0, max_y}
    for rect in blocked:
        xs.update((rect.left() - target.width(), rect.right() + 1))
        ys.update((rect.top() - target.height(), rect.bottom() + 1))
    candidates = sorted(
        ((x, y) for x in xs for y in ys if 0 <= x <= max_x and 0 <= y <= max_y),
        key=lambda xy: ((xy[0] - target.x()) ** 2 + (xy[1] - target.y()) ** 2, xy[1], xy[0]),
    )
    for x, y in candidates:
        candidate = QRect(QPoint(x, y), target.size())
        if not any(candidate.intersects(rect) for rect in blocked):
            return candidate.topLeft()
    return QPoint(target.x(), max(rect.bottom() + 1 for rect in blocked))


def even_gaps(rects, gap):
    """{azonosító: QRect} → {azonosító: (x, y)}: a szomszédos kártyák közti kis eltérések (0–24 képpont
    hézag vagy enyhe átfedés) egységesen gap szélesek lesznek. A szándékos nagy üres helyek maradnak."""
    def along(start, size, cross, cross_size):
        result = {}
        for cid in sorted(rects, key=lambda c: start(rects[c])):
            here = rects[cid]
            edge = 0 if start(here) <= 24 else None
            for other, value in result.items():
                before = rects[other]
                beside = (cross(before) < cross(here) + cross_size(here)
                          and cross(here) < cross(before) + cross_size(before))
                space = start(here) - start(before) - size(before)
                if beside and start(before) < start(here) and -20 <= space <= 24:
                    edge = max(edge or 0, value + size(before) + gap)
            result[cid] = start(here) if edge is None else edge
        return result

    xs = along(QRect.x, QRect.width, QRect.y, QRect.height)
    ys = along(QRect.y, QRect.height, QRect.x, QRect.width)
    return {cid: (xs[cid], ys[cid]) for cid in rects}


def beside_rects(rects, limit, width, gap, min_size):
    """{azonosító: QRect} → a módosult helyek, ha a limit képponttól jobbra egy programablak van.
    A bal oldali kártyák arányosan keskenyednek, hogy elférjenek mellette; ami közben magasabb lesz vagy
    összeérne, lejjebb csúszik. A jobb oldaliak maradnak (azokat az ablak takarja).
    min_size(azonosító, szélesség) → (legkisebb szélesség, legkisebb magasság)."""
    edge = max(limit, width // 2) + width * 0.03       # a középen álló kártya is balra igazodik
    group = [cid for cid, r in rects.items() if r.x() + r.width() / 2 < edge]
    reach = max((rects[cid].x() + rects[cid].width() for cid in group), default=0)
    if limit < 200 or reach <= limit + 2:
        return {}
    scale = (limit + gap) / (reach + gap)
    ends = {cid: rects[cid].x() + rects[cid].width() for cid in group}
    # jobbról balra, oszloponként: ahol a legkisebb szélesség miatt több hely kell, a tőle balra lévő
    # kártyák adják, így az oszlopok egymás mellett maradnak
    columns, sides = [], {}
    for start in sorted({rects[cid].x() for cid in group}, reverse=True):
        column = [cid for cid in group if rects[cid].x() == start]
        left = round(start * scale)
        for cid in column:
            right = round((ends[cid] + gap) * scale) - gap
            right = min([limit, right] + [new - gap for old, new in columns if old >= ends[cid]])
            sides[cid] = right
            left = min(left, right - min_size(cid, right - left)[0])
        left = max(0, left)
        columns.append((start, left))
        for cid in column:
            sides[cid] = (left, sides[cid])
    placed = {}
    for cid in sorted(group, key=lambda c: (rects[c].y(), rects[c].x())):
        old, (left, right) = rects[cid], sides[cid]
        wide = min(limit, max(right - left, min_size(cid, max(1, right - left))[0]))
        here = QRect(max(0, min(left, limit - wide)), old.y(), wide, max(old.height(), min_size(cid, wide)[1]))
        while True:
            hit = [r for r in placed.values() if here.intersects(r.adjusted(-gap + 1, -gap + 1, gap - 1, gap - 1))]
            if not hit:
                break
            here.moveTop(max(r.y() + r.height() for r in hit) + gap)
        placed[cid] = here
    return placed


class WebGridItem(QWidgetItem):
    """A rács csak helyet számol. A böngésző kizárólag a végleges méretet kapja."""
    def setGeometry(self, rect):
        self.target = QRect(rect)


class DesktopCardGrid(QGridLayout):
    again = False
    planned = {}                               # a programablak melletti webkártyák helye, amíg az elrendezés tart
    settled = None                             # a kész elrendezés bemenetei programablak mellett

    def addWidget(self, widget, *args):
        dash = self.parentWidget()
        if any(cid in dash.web_widths and card is widget for cid, (card, _) in dash.cards.items()):
            self.addChildWidget(widget)
            self.addItem(WebGridItem(widget), *args)
        else:
            super().addWidget(widget, *args)

    def hasHeightForWidth(self):
        """A kártyák a saját helyükön állnak, nem a rácsban: az oldal magassága az ő aljukig tart (setMinimumHeight).
        A rácsé hosszabb lehet, és a kártyák alatt üres, görgethető részt hagyna."""
        return False

    def natural_height(self, width):
        """Ennyi kell, ha a kártyák a rács szerint állnak egymás alatt."""
        return super().heightForWidth(width) if super().hasHeightForWidth() else 0

    def setGeometry(self, geometry):
        dash = self.parentWidget()
        if dash.arranging:                     # egy átméretezett kártya kért új elrendezést, miközben ez még tart
            self.again = True
            return
        # Programablak mellett a kártyák előbb a rács szerinti, aztán a keskenyebb méretüket kapják. Ez maga is új
        # elrendezést kér, ezért ha közben semmi nem változott, itt vége: különben folyamatosan újrarendezné magát.
        if dash.beside and self.inputs(dash, geometry) == self.settled:
            return
        for _ in range(2):                     # a kérését egy második kör teljesíti; több nem kell, és nem pöröghet
            self.again = False
            self.settle(geometry)
            if not self.again:
                break
        self.settled = self.inputs(dash, geometry) if dash.beside else None

    def inputs(self, dash, geometry):
        """Minden, amitől a kártyák helye függ."""
        cards = []
        for cid in dash.visible_ids():
            card = dash.cards[cid][0]
            cards.append((cid, card.geometry(), card.minimumSize(), card.maximumSize(), card.minimumSizeHint(),
                          card.sizeHint(), dash.minimum_card_height(cid, card.width())))
        return (QRect(geometry), dash.beside, dash.editing, dash.viewport_height, self.spacing(), list(dash.moved),
                list(dash.pinned), dict(dash.positions), dict(dash.web_widths), cards,
                [self.getItemPosition(n) for n in range(self.count())])

    def where(self, card) -> QRect:
        return QRect(self.planned.get(card) or card.geometry())

    def put(self, dash, cid, card, target):
        """Programablak mellett a webkártya végleges helyét a fit_beside adja meg. Addig nem méretezzük át, mert
        a szélesből keskenyre váltás új elrendezést kérne, az megint szélesre állítaná, és így tovább."""
        if dash.beside and not dash.editing and cid.startswith("web-"):
            size = target.size().expandedTo(card.minimumSize()).boundedTo(card.maximumSize())
            self.planned[card] = QRect(target.topLeft(), size)
        elif card.geometry() != target:
            card.setGeometry(target)

    def settle(self, geometry):
        dash = self.parentWidget()
        self.planned = {}
        dash.room_height = max(geometry.height(), self.natural_height(geometry.width()))
        dash.arranging = True                  # a magasság csak a végleges helyekből számolódjon
        try:
            self.arrange(geometry)
            bottom = dash.fit_beside(geometry.width())
            for card, rect in self.planned.items():
                card.setGeometry(rect)
        finally:
            self.planned = {}
            dash.arranging = False
        wanted = max(dash.wanted_height, bottom)
        dash.setMinimumHeight(max(wanted, self.natural_height(geometry.width())) if dash.editing else wanted)

    def arrange(self, geometry):
        grid_geometry = QRect(geometry)
        grid_geometry.setHeight(min(self.parentWidget().room_height, self.sizeHint().height()))
        super().setGeometry(grid_geometry)
        dash = self.parentWidget()
        active = [cid for cid in dash.visible_ids() if cid != dash.panel_id]
        # A kézzel mozgatott kártyák elsőbbséget élveznek, a legutóbbi kerül előre.
        # A többi kártya ütközéskor a legközelebbi szabad helyre kerül.
        if dash.moved or dash.pinned or self.needs_room(dash, active):
            self.place_free(dash, active, geometry, grid_geometry)
            return
        for cid, (x, y) in dash.positions.items():
            if cid in active and cid not in dash.web_widths:
                card, _ = dash.cards[cid]
                card.move(dash.limit_position(card, QPoint(x, y)))
                card.raise_()

        gap = self.spacing()
        separate_cooling = False
        if "cooling" in active and "openrgb" in active:
            cooling = dash.cards["cooling"][0]
            rgb_rect = dash.cards["openrgb"][0].geometry()
            cooling_rect = cooling.geometry()
            separate_cooling = cooling_rect.intersects(rgb_rect.adjusted(0, -gap, 0, gap))

        adjusted = [cid for cid in active if cid.startswith("web-")]
        if separate_cooling:
            adjusted.insert(0, "cooling")
        occupied = [dash.cards[cid][0].geometry() for cid in active if cid not in adjusted]
        base_height = max(dash.viewport_height, grid_geometry.height())
        bounds = QRect(0, 0, geometry.width(), base_height)
        for cid in adjusted:
            card = dash.cards[cid][0]
            target = card.geometry()
            if cid in dash.web_widths:
                item = self.itemAt(self.indexOf(card))
                if isinstance(item, WebGridItem) and hasattr(item, "target"):
                    target = QRect(item.target)
                    target.setHeight(max(card.minimumHeight(), min(target.height(), card.maximumHeight())))
                target.setWidth(dash.web_widths[cid])
                target.moveTop(max(0, min(dash.positions[cid][1], dash.room_height - target.height())))
                anchor = dash.positions[cid][0]
                minimum = max(1, card.minimumWidth(), card.minimumSizeHint().width())
                target.moveLeft(min(max(0, anchor), max(0, bounds.width() - minimum)))
                target.setWidth(dash.web_width(cid, target, occupied, bounds.width()))
                target.setWidth(min(target.width(), card.maximumWidth()))
            if cid == "cooling":
                target.moveTop(rgb_rect.bottom() + gap + 1)
            target.moveTopLeft(free_card_position(target, occupied, bounds, gap))
            self.put(dash, cid, card, target)
            if cid in dash.positions:
                card.raise_()
            occupied.append(self.where(card))
        dash.setMinimumHeight(max(dash.viewport_height, max((r.bottom() + 1 for r in occupied), default=0)))

    @staticmethod
    def needs_room(dash, active):
        """Igaz, ha a mentett (vagy kezdő) helyek mellett egy kártya a másikra kerülne: van, aminek
        nincs saját helye (pl. később csatolt meghajtó), vagy két hely fedi egymást."""
        cards = [cid for cid in active if cid not in dash.web_widths and not cid.startswith("web-")]
        fixed = [cid for cid in cards if cid in dash.positions]
        if not fixed:
            return False
        if len(fixed) < len(cards):
            return True
        rects = [QRect(dash.limit_position(dash.cards[cid][0], QPoint(*dash.positions[cid])),
                       dash.cards[cid][0].size()) for cid in fixed]
        return any(one.intersects(two) for i, one in enumerate(rects) for two in rects[i + 1:])

    def place_free(self, dash, active, geometry, grid_geometry):
        gap = self.spacing()
        bounds = QRect(0, 0, geometry.width(), max(dash.viewport_height, grid_geometry.height()))
        occupied = []
        # a rögzített kártyák az elsők: azok nem mozdulnak, a többi igazodik hozzájuk
        pinned = [cid for cid in dash.pinned if cid in active and cid in dash.positions]
        priority = pinned + [cid for cid in reversed(dash.moved) if cid in active and cid not in pinned]
        ordered = priority + [cid for cid in active if cid in dash.positions and cid not in priority]
        # a hely nélküliek közül a kisebb kártyák előbb, hogy a nagy webkártya ne szorítsa őket a lap aljára
        ordered.extend(sorted((cid for cid in active if cid not in dash.positions),
                              key=lambda cid: cid.startswith("web-")))
        for cid in ordered:
            card = dash.cards[cid][0]
            target = card.geometry()
            if cid in dash.web_widths:
                item = self.itemAt(self.indexOf(card))
                if isinstance(item, WebGridItem) and hasattr(item, "target"):
                    target.setHeight(max(card.minimumHeight(), min(item.target.height(), card.maximumHeight())))
                minimum = max(card.minimumWidth(), card.minimumSizeHint().width())
                target.setWidth(max(minimum, min(dash.web_widths[cid], bounds.width(), card.maximumWidth())))
            if cid in dash.positions:
                x, y = dash.positions[cid]
                target.moveTo(max(0, min(x, bounds.width() - target.width())), max(0, y))
            bounds.setHeight(max(bounds.height(), target.bottom() + 1))
            if cid not in pinned or any(target.intersects(rect) for rect in occupied):
                target.moveTopLeft(free_card_position(target, occupied, bounds, gap))
            self.put(dash, cid, card, target)
            occupied.append(self.where(card))
            bounds.setHeight(max(bounds.height(), self.where(card).bottom() + 1))
        dash.setMinimumHeight(max(dash.viewport_height, max((r.bottom() + 1 for r in occupied), default=0)))


class DesktopEditOverlay(EditOverlay):
    """Szerkesztőréteg rögzítés gombbal: a rögzített kártya nem mozdul, amíg fel nem oldják."""
    NOTICE_MS, BLINK_MS = 3000, 250

    def __init__(self, card, cid, title, dash):
        super().__init__(card, cid, title, dash)
        self.pin_btn = None
        self.held = None                                    # itt fogták meg a rögzített kártyát
        self.notice = QTimer(self, interval=self.NOTICE_MS, singleShot=True)
        self.blink = QTimer(self, interval=self.BLINK_MS)
        self.lit = False
        self.notice.timeout.connect(self._notice_over)
        self.blink.timeout.connect(self._blink)
        if not hasattr(dash, "set_pinned"):
            return
        on = self.pinned
        self.pin_btn = QToolButton(self)
        self.pin_btn.setIcon(lucide_icon("pin", "#FFFFFF"))
        self.pin_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.pin_btn.setText("Rögzítve" if on else "Rögzítés")
        self.pin_btn.setToolTip("A kártya a helyén marad. Kattints a feloldáshoz." if on else
                                "A kártya a helyén marad, a többi sem tolhatja el")
        self.pin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        style = self.hide_btn.styleSheet()
        if on:
            style = style.replace("rgba(37,99,235,0.92)", "rgba(4,120,87,0.95)").replace(
                "rgba(29,78,216,1)", "rgba(6,95,70,1)")
        self.pin_btn.setStyleSheet(style)
        self.pin_btn.clicked.connect(lambda: dash.set_pinned(self.cid, not self.pinned))
        self.layout().insertWidget(self.layout().indexOf(self.size_btn), self.pin_btn, 0, Qt.AlignmentFlag.AlignTop)
        if on:
            self.size_btn.hide()
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.setToolTip("Rögzített kártya. Mozgatáshoz vagy méretezéshez előbb oldd fel a „Rögzítve” gombbal.")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "pin_btn", None) is not None:      # keskeny kártyán csak a jel, hogy a cím látszódjon
            narrow = self.width() < 480
            self.pin_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly if narrow
                                            else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

    @property
    def pinned(self):
        return self.cid in getattr(self.dash, "pinned", ())

    def mousePressEvent(self, event):
        if not self.pinned:
            super().mousePressEvent(event)
        elif event.button() == Qt.MouseButton.LeftButton:
            self.held = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if self.held is None:
            super().mouseMoveEvent(event)
        elif (event.position().toPoint() - self.held).manhattanLength() >= 8:      # ennyitől indulna a húzás is
            self.held = None
            self.show_pinned()

    def mouseReleaseEvent(self, event):
        self.held = None
        super().mouseReleaseEvent(event)

    def show_pinned(self):
        """Húzni vagy méretezni próbálták a rögzített kártyát: felirat, és a „Rögzítve” gomb körül villogó keret."""
        self.lit = True
        self.notice.start()
        self.blink.start()
        self.update()

    def _blink(self):
        self.lit = not self.lit
        self.update()

    def _notice_over(self):
        self.blink.stop()
        self.lit = False
        self.update()

    def _paint_notice(self):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        button = QRectF(self.pin_btn.geometry())
        if self.lit:
            painter.setPen(QPen(QColor("#fbbf24"), 3))
            painter.drawRoundedRect(button.adjusted(-4, -4, 4, 4), 11, 11)
        paint_note(painter, self, tr("Rögzítve van. Feloldás: a bekeretezett gombbal."), button.bottom() + 8)

    def _hover_cursor(self, pos):
        if not self.pinned:
            super()._hover_cursor(pos)

    def paintEvent(self, event):
        self._paint_frame(event)
        if self.notice.isActive():
            self._paint_notice()

    def _paint_frame(self, event):
        if self.cid != "clean":
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(37, 99, 235, 28))
        painter.setPen(QPen(QColor(37, 99, 235, 200), 2, Qt.PenStyle.DashLine))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 14, 14)
        painter.setPen(QPen(QColor(37, 99, 235), 2))
        w, h = self.width(), self.height()
        painter.drawLine(w - 6, h // 2 - 7, w - 6, h // 2 + 7)
        painter.drawLine(w // 2 - 7, h - 6, w // 2 + 7, h - 6)
        painter.drawLine(w - 15, h - 6, w - 6, h - 15)
        painter.drawLine(w - 10, h - 6, w - 6, h - 10)

    def height_references(self):
        if self.cid == "gpu":
            ids = ["cpu"]
        elif self.cid in ("clean", "mem"):
            ids = [cid for cid in self.dash.visible_ids() if cid.startswith("disk:")]
        else:
            ids = []
        visible = set(self.dash.visible_ids())
        return [
            (title, card.height()) for cid in ids if cid in visible
            for card, title in (self.dash.cards[cid],) if card.height() > 0
        ]

    def _requested_size(self, position):
        span, height = super()._requested_size(position)
        if height is not None:
            nearby = [size for _, size in self.height_references() if abs(size - height) <= 10]
            if nearby:
                height = min(nearby, key=lambda size: abs(size - height))
        return span, height

    def _preview_geometry(self, position):
        if not (self.cid.startswith("web-") and self.resize_axes[0]):
            return super()._preview_geometry(position)
        target = self.card.geometry()
        delta = position - self.resize_origin
        if self.resize_axes[1]:
            target.setHeight(max(target.height() + delta.y(),
                                 self.dash.minimum_card_height(self.cid, target.width())))
        target.setWidth(max(1, target.width() + delta.x()))
        neighbors = [self.dash.cards[cid][0].geometry() for cid in self.dash.visible_ids() if cid != self.cid]
        target.setWidth(self.dash.web_width(self.cid, target, neighbors, self.dash.width()))
        return target

    def _commit_resize(self, position):
        if not (self.cid.startswith("web-") and self.resize_axes[0]):
            super()._commit_resize(position)
            return
        target = self._preview_geometry(position)
        if target == self.card.geometry():
            return
        self.dash.positions[self.cid] = (target.x(), target.y())
        self.dash.web_widths[self.cid] = target.width()
        self.dash.save_positions()
        height = target.height() if self.resize_axes[1] else None
        self.dash.resize_card(self.cid, height=height)

    def _fill_sizes(self):
        super()._fill_sizes()
        references = self.height_references()
        if not references:
            return
        menu = self.size_btn.menu()
        menu.addSeparator()
        for title, height in references:
            action = menu.addAction(f"Igazítás ehhez: {title} ({height} px)")
            action.triggered.connect(lambda checked=False, size=height: self.dash.set_card_height(self.cid, size))


class LandingMark(QWidget):
    """Húzás közben a kártya leendő helye: kék, vagy sárga, ha egy rögzített kártya miatt máshová kerül."""

    def __init__(self, dash):
        super().__init__(dash)
        self.blocked = False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def show_at(self, rect, blocked):
        if self.isVisible() and rect == self.geometry() and blocked == self.blocked:
            return
        self.blocked = blocked
        self.setGeometry(rect)
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor("#fbbf24" if self.blocked else "#60a5fa")
        fill = QColor(color)
        fill.setAlpha(70)
        painter.setPen(QPen(color, 3))
        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 14, 14)
        if self.blocked:
            paint_note(painter, self, tr("Rögzített kártya van az útban, ezért ide kerül."))


def paint_note(painter, widget, text, top=0):
    """Sárga keretes felirat a widget közepén, de legalább a top alatt."""
    font = widget.font()
    font.setBold(True)
    painter.setFont(font)
    flags = int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap)
    room = QRect(0, 0, max(60, min(widget.width() - 48, 420)), 400)
    size = painter.fontMetrics().boundingRect(room, flags, text).size()
    box = QRectF(0, 0, size.width() + 28, size.height() + 16)
    box.moveCenter(QRectF(widget.rect()).center())
    box.moveTop(max(top, min(box.top(), widget.height() - box.height() - 6)))
    painter.setPen(QPen(QColor("#fbbf24"), 2))
    painter.setBrush(QColor(17, 24, 39, 240))
    painter.drawRoundedRect(box, 10, 10)
    painter.setPen(QColor("white"))
    painter.drawText(box, flags, text)


class DesktopDashboard(DashWidget):
    positions_key = POSITIONS_KEY
    keep_all = True                  # rendezés után minden kártya helyét megjegyzi, nem csak a húzottét

    def __init__(self, *args, **kwargs):
        self.pinned = []
        self.positions = {}
        self.web_widths = {}
        self.moved = []
        self.default_span_scale = 1.0
        self.viewport_height = 0
        self.room_height = 0                 # eddig lehet kártya: a látható rész vagy a rács teljes magassága
        self.initial = None                  # a kezdőelrendezést beállító függvény (szabad asztali módban)
        self.beside = 0                      # ettől jobbra most egy programablak van; 0: nincs
        self.arranging = False
        self.wanted_height = 0
        super().__init__(*args, **kwargs)
        sip.delete(self.grid)
        self.grid = DesktopCardGrid(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(GAP)
        for column in range(kezdolap_racs.COLS):
            self.grid.setColumnStretch(column, 1)
        self.mark = LandingMark(self)
        self.dragging = None                 # amit most húznak: (kártya, hely, igazítás nélkül)
        self.scroll = None
        self.scroll_timer = QTimer(self, interval=35)
        self.scroll_timer.timeout.connect(self._scroll_step)

    def setMinimumHeight(self, height):
        self.wanted_height = height
        if not self.arranging:
            super().setMinimumHeight(height)

    def set_beside(self, limit):
        """limit: a jobb oldali programablak bal széle (a saját koordinátáinkban), vagy 0, ha nincs.
        A mentett helyeket nem érinti: az ablak bezárásakor minden kártya visszaáll."""
        if limit != self.beside:
            self.beside = limit
            self.grid.invalidate()
            self.grid.activate()

    def fit_beside(self, width) -> int:
        if not self.beside or self.editing:
            return 0

        def least(cid, wide):
            card = self.cards[cid][0]
            return (max(card.minimumWidth(), card.minimumSizeHint().width()),
                    min(card.maximumHeight(), self.minimum_card_height(cid, wide)))
        rects = {cid: self.grid.where(self.cards[cid][0]) for cid in self.visible_ids() if cid != self.panel_id}
        places = beside_rects(rects, self.beside, width, self.grid.spacing(), least)
        for cid, rect in places.items():
            card = self.cards[cid][0]
            self.grid.planned.pop(card, None)
            card.setGeometry(rect)
        return max((rect.y() + rect.height() for rect in places.values()), default=0)

    def _scroll_step(self):
        bar = self.scroll.verticalScrollBar()
        before = bar.value()
        bar.setValue(before + self.scroll_delta)
        if self.mark.isVisible() and self.dragging is not None:        # álló egérnél is kövesse a görgetést
            cid, target, free = self.dragging
            self._show_landing((cid, target + QPoint(0, bar.value() - before), free))

    def dragMoveEvent(self, event):
        super().dragMoveEvent(event)
        self._show_landing(self._dragged(event))
        if not event.isAccepted() or self.scroll is None:
            self.scroll_timer.stop()
            return
        viewport = self.scroll.viewport()
        y = self.mapTo(viewport, event.position().toPoint()).y()
        self.scroll_delta = -18 if y < 36 else 18 if y >= viewport.height() - 36 else 0
        if not self.scroll_delta:
            self.scroll_timer.stop()
        elif not self.scroll_timer.isActive():
            self.scroll_timer.start()

    def dragLeaveEvent(self, event):
        self.scroll_timer.stop()
        self.mark.hide()
        super().dragLeaveEvent(event)

    def set_editing(self, on):
        self.scroll_timer.stop()
        self.mark.hide()
        self.editing = on
        for overlay in self.overlays.values():
            overlay.hide()
            overlay.deleteLater()
        self.overlays.clear()
        if on:
            for cid, (card, title) in self.cards.items():
                overlay = DesktopEditOverlay(card, cid, title, self)
                overlay.show()
                self.overlays[cid] = overlay
        if self.beside:                      # szerkesztéskor a valódi, mentett elrendezés látszik
            self.grid.invalidate()
            self.grid.activate()

    def add_card(self, cid, widget, title, span, store=True):
        span = max(1, round(span * self.default_span_scale))
        super().add_card(cid, widget, title, span, store)

    def load_positions(self):
        try:
            values = json.loads(self.settings.value(self.positions_key, "{}"))
            self.positions = {
                cid: (int(point[0]), int(point[1]))
                for cid, point in values.items()
                if isinstance(point, list) and len(point) in (2, 3)
            }
            self.web_widths = {
                cid: int(values[cid][2]) for cid in self.positions
                if cid.startswith("web-") and len(values[cid]) == 3 and int(values[cid][2]) > 0
            }
        except (ValueError, TypeError, OverflowError, AttributeError):
            self.positions = {}
            self.web_widths = {}

        self.moved = [cid for cid in self.settings.value(self.positions_key + "_moved", [], type=list)
                      if cid in self.positions]
        self.pinned = [cid for cid in self.settings.value(self.positions_key + "_pinned", [], type=list)
                       if cid in self.positions]

    def remember_places(self):
        """A látható kártyák mostani helye lesz a saját helyük, így később nem vándorolnak el."""
        for cid in self.visible_ids():
            if cid != self.panel_id:
                card = self.cards[cid][0]
                self.positions[cid] = (card.x(), card.y())

    def even_out(self):
        """A régebbi, 14 képpontos hézaggal mentett elrendezést egyszer az egységes hézaghoz igazítja."""
        key = self.positions_key + "_gap"
        if not (self.keep_all and self.isVisible() and self.positions):
            return
        if self.settings.value(key, 0, type=int) == self.grid.spacing():
            return
        self.settings.setValue(key, self.grid.spacing())
        self.grid.activate()
        # a mentett helyekből számol, nem a képernyőn lévőkből: ott az ütközők már arrébb ugorhattak
        rects = {cid: QRect(QPoint(*self.positions[cid]), self.cards[cid][0].size())
                 for cid in self.visible_ids() if cid != self.panel_id and cid in self.positions}
        self.positions.update(even_gaps(rects, self.grid.spacing()))
        self.save_positions()
        self.grid.invalidate()
        self.grid.activate()

    def set_pinned(self, cid, on=True):
        """Egy kártya rögzítése a mostani helyén és méretében, vagy a feloldása."""
        if cid not in self.cards or on == (cid in self.pinned):
            return
        if on:
            card = self.cards[cid][0]
            if self.keep_all:
                self.remember_places()
            self.positions[cid] = (card.x(), card.y())
            self.pinned.append(cid)
            if not self.height_of(cid) and not hasattr(card, "home_height"):
                self.layout_data.setdefault("height", {})[cid] = card.height()
        else:
            self.pinned.remove(cid)
        self.save_positions()
        self._store()

    def unpin_all(self):
        """Minden rögzítés feloldása; a kártyák ott maradnak, ahol vannak."""
        if not self.pinned:
            return
        for cid in self.visible_ids():
            if cid in self.pinned:
                card = self.cards[cid][0]
                self.positions[cid] = (card.x(), card.y())
        self.pinned.clear()
        self.save_positions()
        self._store()

    def save_positions(self):
        self.settings.setValue(self.positions_key + "_pinned", self.pinned)
        self.settings.setValue(self.positions_key + "_moved", self.moved)
        values = {cid: [*point, self.web_widths[cid]] if cid in self.web_widths else point
                  for cid, point in self.positions.items()}
        self.settings.setValue(self.positions_key, json.dumps(values))
        self.settings.sync()

    def web_width(self, cid, target, neighbors, right_edge):
        card = self.cards[cid][0]
        minimum = max(1, card.minimumWidth(), card.minimumSizeHint().width())
        gap = self.grid.spacing()
        right_limits = [right_edge]
        right_limits.extend(rect.left() - gap for rect in neighbors
                            if rect.left() > target.left()
                            and target.top() <= rect.bottom() + gap
                            and target.bottom() >= rect.top() - gap)
        return max(minimum, min(target.width(), min(right_limits) - target.left()))

    def fit_to_pinned(self, cid, span, height):
        """A kért méret legfeljebb a rögzített szomszédig: különben a kártya elugrana mellőle."""
        here, gap = self.cards[cid][0].geometry(), self.grid.spacing()
        visible = self.visible_ids()
        rects = [self.cards[c][0].geometry() for c in self.pinned if c in visible and c != self.panel_id]
        if span is not None:
            room = [rect.left() - gap - here.left() for rect in rects if rect.left() > here.right()
                    and rect.top() <= here.bottom() and rect.bottom() >= here.top()]
            if room:
                span = max(1, min(span, int((min(room) + gap) * kezdolap_racs.COLS / (self.width() + gap))))
        if height:
            width = here.width() if span is None else round(self.width() * span / kezdolap_racs.COLS)
            room = [rect.top() - gap - here.top() for rect in rects if rect.top() > here.bottom()
                    and rect.left() < here.left() + width and rect.right() >= here.left()]
            if room:
                height = max(1, min(height, min(room)))
        return span, height

    def keeps_place(self, cid) -> bool:
        return bool(self.keep_all and self.positions and cid in self.visible_ids() and cid not in self.pinned)

    def room_for(self, cid, span):
        return self.fit_to_pinned(cid, span, None)[0] if self.keeps_place(cid) else span

    def resize_card(self, cid, span=None, height=None):
        if span is not None and cid in self.web_widths:
            self.web_widths.pop(cid)
            self.save_positions()
        if self.keeps_place(cid):
            card = self.cards[cid][0]                # a méretezett kártya marad, a szomszédai igazodnak
            span, height = self.fit_to_pinned(cid, span, height)
            self.positions.setdefault(cid, (card.x(), card.y()))
            if cid in self.moved:
                self.moved.remove(cid)
            self.moved.append(cid)
            self.save_positions()
        super().resize_card(cid, span, height)

    def remove_card(self, cid):
        for group in (self.moved, self.pinned):
            if cid in group:
                group.remove(cid)
        if cid in self.positions:
            self.positions.pop(cid)
            self.web_widths.pop(cid, None)
            self.save_positions()
        super().remove_card(cid)


    def minimum_card_height(self, cid, width):
        if cid not in RESPONSIVE_HEIGHT_CARDS:
            return super().minimum_card_height(cid, width)
        card, _ = self.cards[cid]
        layout = card.layout()
        if layout is None:
            return max(0, card.minimumSizeHint().height())
        return max(0, layout.totalMinimumSize().height(), layout.minimumHeightForWidth(width))

    def place(self, width):
        if self.scroll is not None:
            viewport = self.scroll.viewport()
            viewport_offset = self.mapTo(viewport, QPoint()).y()
            scroll_offset = self.scroll.verticalScrollBar().value()
            page = self.parentWidget().layout() if self.parentWidget() is not None else None
            below = page.contentsMargins().bottom() if page is not None else 0      # e nélkül mindig görgethető lenne
            self.viewport_height = max(0, viewport.height() - viewport_offset - scroll_offset - below)
        for cid in RESPONSIVE_HEIGHT_CARDS:
            if cid in self._auto_min_h:
                self._auto_min_h[cid] = 0
        super().place(width)

    def limit_position(self, card, position):
        return QPoint(
            min(max(0, position.x()), max(0, self.width() - card.width())),
            min(max(0, position.y()), max(0, max(self.height(), self.room_height) - card.height())),
        )

    def _dragged(self, event):
        """(kártya, az egér szerinti helye, igazítás nélkül kérik-e); None, ha nem mozgatható kártyát húznak."""
        if not (self.editing and event.mimeData().hasFormat(MIME)):
            return None
        try:
            cid = bytes(event.mimeData().data(MIME)).decode()
        except UnicodeDecodeError:
            return None
        if cid not in self.visible_ids() or cid == self.panel_id or cid in self.pinned:
            return None

        card, _ = self.cards[cid]
        source = event.source()
        offset = getattr(source, "drag_offset", QPoint(card.width() // 2, 20))
        return cid, event.position().toPoint() - offset, bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

    def _wanted(self, cid, target, free):
        """A húzott kártya kért helye: a lapon belül, a szomszédaihoz igazítva."""
        card = self.cards[cid][0]
        position = self.limit_position(card, target)
        if not free:
            neighbors = [self.cards[other][0].geometry() for other in self.visible_ids() if other != cid]
            position = self.limit_position(
                card, snap_position(QRect(position, card.size()), neighbors, self.grid.spacing())
            )
        return position

    def landing(self, cid, position):
        """(ahová a kártya a rögzítettek miatt kerül, az útban lévő rögzített kártyák). A többi kártya kitér előle."""
        gap, wanted = self.grid.spacing(), QRect(position, self.cards[cid][0].size())
        visible = self.visible_ids()
        fixed = {c: self.cards[c][0].geometry() for c in self.pinned if c in visible and c in self.positions}
        height = max([self.viewport_height, min(self.room_height, self.grid.sizeHint().height()), wanted.bottom() + 1]
                     + [rect.bottom() + 1 for rect in fixed.values()])
        place = free_card_position(wanted, list(fixed.values()), QRect(0, 0, self.width(), height), gap)
        if (place - position).manhattanLength() <= 40:         # ennyi csak a hézag igazítása
            return QRect(place, wanted.size()), []
        return QRect(place, wanted.size()), [c for c, rect in fixed.items()
                                             if wanted.intersects(rect.adjusted(-gap, -gap, gap, gap))]

    def _show_landing(self, dragged):
        self.dragging = dragged
        if dragged is None:
            self.mark.hide()
            return
        rect, blockers = self.landing(dragged[0], self._wanted(*dragged))
        self.mark.show_at(rect, bool(blockers))

    def dropEvent(self, event):
        self.scroll_timer.stop()
        self.mark.hide()
        dragged = self._dragged(event)
        if dragged is None:
            return
        cid, position = dragged[0], self._wanted(*dragged)
        for blocker in self.landing(cid, position)[1]:         # ezek nem engedték oda: rajtuk van a feloldó gomb
            if blocker in self.overlays:
                self.overlays[blocker].show_pinned()
        if cid in self.moved:
            self.moved.remove(cid)
        self.moved.append(cid)
        self.positions.pop(cid, None)
        self.positions[cid] = (position.x(), position.y())
        self.save_positions()
        self.grid.invalidate()
        self.grid.activate()
        if self.keep_all:
            self.remember_places()
            self.save_positions()
        event.acceptProposedAction()

    def reset(self):
        self.positions.clear()
        self.web_widths.clear()
        self.settings.remove(self.positions_key)
        self.moved.clear()
        self.settings.remove(self.positions_key + "_moved")
        self.pinned.clear()
        self.settings.remove(self.positions_key + "_pinned")
        super().reset()
        if self.initial is not None:         # „Alaphelyzet”: ugyanaz, mint az első indításkor
            self.initial()
            self.load_positions()
            self.changed.emit()


class WindowDashboard(DesktopDashboard):
    """Az ablakos elrendezést az asztali koordinátáktól külön tároljuk."""
    positions_key = "home/window_card_positions"
    keep_all = False                 # az ablak átméretezésekor a nem húzott kártyák a rácsot követik
