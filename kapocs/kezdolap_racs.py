"""Kezdőlap – testreszabható rács: a kártyák sorrendje, szélessége, magassága és elrejtése.

Szerkesztés módban (a Kezdőlap jobb felső sarkában a rács-ikon) minden kártya fölé egy átlátszó
réteg kerül: a kártya megfogható és áthúzható, a jobb felső sarkában a méret (szélesség, magasság,
rácssorok) és az elrejtés gombja van, a grafikonos kártyákon a grafikon kapcsolója is. Az elrendezés a beállításokba kerül (home/layout).
"""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .nyelv import tr

from PyQt6.QtGui import QDrag, QPainterPath  # noqa: E402
from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtWidgets import QGridLayout, QRubberBand  # noqa: E402
from PyQt6.QtCore import QMimeData as _QMimeData, QRectF as _QRectF  # noqa: E402

COLS = 12
MIME = "application/x-kapocs-kartya"
SIZES = (("Kicsi (¼)", 3), ("Közepes (⅓)", 4), ("Fél (½)", 6), ("Nagy (⅔)", 8), ("Teljes szélesség", 12))
NARROW = "Keskeny (⅙)"             # széles képernyőn a Kicsinél is kisebb szélesség
HEIGHTS = (
    ("Automatikus (alap)", 0),
    ("Nagyon kompakt (215 px)", 215),
    ("Kompakt (240 px)", 240),
    ("Közepes (270 px)", 270),
    ("Normál (300 px)", 300),
)
ROWSPANS = (("1 sor magas", 1), ("2 sor magas (dupla)", 2))
MIN_CARD_PX = 270                 # ennél keskenyebb kártya nem lesz (kisebb ablakban szélesebbek a kártyák)
SNAP = (3, 4, 6, 8, 12)           # ha a kártyát szélesíteni kell, ezek közül a legközelebbi nagyobb


def min_span(width: int, minimum: int = MIN_CARD_PX) -> int:
    """A legkisebb szélesség (oszlopban), amivel egy kártya még elfér ebben az ablakszélességben."""
    width = max(1, int(width))
    need = -(-minimum * COLS // width)          # felfelé kerekítve
    return max(1, min(COLS, need))


def effective_span(span: int, width: int, minimum: int = MIN_CARD_PX) -> int:
    """A beállított méret a mostani ablakszélességhez igazítva: amíg elfér, a beállított marad; ha nem,
    a legkisebb elférő méret (keskenyebb ablakban így is látszik a különbség a méretek között)."""
    span = max(1, min(COLS, int(span)))
    low = min_span(width, minimum)
    if span >= low:
        return span
    return next(s for s in SNAP if s >= low)


def pack(items, width: int, *, fitted=False) -> list:
    """[(azonosító, szélesség[, sor_db])] → [(azonosító, sor, oszlop, szélesség, sor_db)];
    2D rácsba pakolva, megtartva a kártyák sorrendjét."""
    out, occupied = [], set()
    cur_r, cur_c = 0, 0
    for item in items:
        cid, span = item[0], item[1]
        rs = max(1, min(2, int(item[2]))) if len(item) > 2 else 1
        s = span if fitted else effective_span(span, width)
        r, c = cur_r, cur_c
        while True:
            if c + s > COLS:
                r += 1
                c = 0
                continue
            if all((rr, cc) not in occupied for rr in range(r, r + rs) for cc in range(c, c + s)):
                break
            c += 1
        for rr in range(r, r + rs):
            for cc in range(c, c + s):
                occupied.add((rr, cc))
        out.append((cid, r, c, s, rs))
        cur_r = r
        cur_c = c + s
        if cur_c >= COLS:
            cur_r += 1
            cur_c = 0
    return out


def load_layout(settings, defaults: dict) -> dict:
    """{"order": [...], "span": {...}, "height": {...}, "rowspan": {...}, "hidden": [...], "nochart": [...]}"""
    try:
        d = json.loads(str(settings.value("home/layout", "") or "{}"))
    except ValueError:
        d = {}
    if not isinstance(d, dict):
        d = {}

    def cards(key):
        raw = d.get(key)
        if not isinstance(raw, list):
            return []
        return list(dict.fromkeys(c for c in raw if isinstance(c, str) and c in defaults))

    def number(key, cid, fallback):
        raw = d.get(key)
        try:
            return int(raw[cid]) if isinstance(raw, dict) and cid in raw else fallback
        except (ValueError, TypeError, OverflowError):
            return fallback

    saved = cards("order")
    order = saved + [c for c in defaults if c not in saved]
    span = {c: max(1, min(COLS, number("span", c, defaults[c]))) for c in defaults}
    height = {c: h for c in defaults if 0 < (h := number("height", c, 0)) <= 16777215}
    rowspan = {c: 2 for c in defaults if number("rowspan", c, 1) > 1}
    hidden = cards("hidden")
    if "messages" in defaults and "messages" not in saved and "messages" not in hidden:
        hidden.append("messages")
    raw = d.get("nochart")                       # a most nem csatlakoztatott meghajtóké is megmarad
    nochart = list(dict.fromkeys(c for c in raw if isinstance(c, str))) if isinstance(raw, list) else []
    return dict(order=order, span=span, height=height, rowspan=rowspan, hidden=hidden, nochart=nochart)


def save_layout(settings, layout: dict):
    settings.setValue("home/layout", json.dumps(layout, ensure_ascii=False))


def move_card(order: list, cid: str, target: str, after: bool) -> list:
    """cid áthelyezése target elé (vagy mögé)."""
    if cid == target or cid not in order:
        return list(order)
    o = [c for c in order if c != cid]
    i = o.index(target) + (1 if after else 0) if target in o else len(o)
    o.insert(i, cid)
    return o


from .common import GAP  # noqa: E402


class EditOverlay(QWidget):
    """Szerkesztés módban a kártya fölötti réteg: keret, név, méret- és elrejtés-gomb, húzás."""

    def __init__(self, card: QWidget, cid: str, title: str, dash):
        super().__init__(card)
        self.card, self.cid, self.title, self.dash = card, cid, title, dash
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.press = None
        self.resize_origin = None
        self.resize_axes = (False, False)
        self.preview = None
        self.setMouseTracking(True)
        self.setToolTip("A jobb és az alsó szél húzásával állíthatod a kártya méretét.")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 10, 8)
        row.addStretch(1)
        self.size_btn = QToolButton(self)
        self.size_btn.setText("⤢ Méret")
        self.size_btn.setToolTip("A kártya szélessége és magassága")
        self.size_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.size_btn.setMenu(QMenu(self.size_btn))
        self.size_btn.menu().aboutToShow.connect(self._fill_sizes)
        self.hide_btn = QToolButton(self)
        self.hide_btn.setText("✕")
        self.hide_btn.setToolTip("Elrejtés (a „Rejtett kártyák” menüből visszahozható)")
        self.hide_btn.clicked.connect(lambda: dash.hide_card(self.cid))
        self.chart_btn = None
        if getattr(card, "has_chart", False):
            on = dash.chart_on(cid)
            self.chart_btn = QToolButton(self)
            self.chart_btn.setIcon(lucide_icon("chart-line", "#FFFFFF"))
            self.chart_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self.chart_btn.setText(tr("Grafikon: be" if on else "Grafikon: ki"))
            self.chart_btn.setToolTip("A grafikon elrejtése, a számok maradnak" if on else "A grafikon megjelenítése")
            self.chart_btn.clicked.connect(lambda: dash.set_chart(self.cid, not dash.chart_on(self.cid)))
        self.mini_btn = None                         # kis, lebegő mérő (kis_merok.py)
        minis = getattr(dash, "minis", None)
        if minis is not None and getattr(card, "has_mini", False):
            self.mini_btn = QToolButton(self)
            self.mini_btn.setIcon(lucide_icon("picture-in-picture-2", "#FFFFFF"))
            self.mini_btn.setCheckable(True)
            self.mini_btn.setText("Kicsi")
            self.mini_btn.clicked.connect(lambda: (minis.toggle(cid), self._show_mini()))
            self._show_mini()
        for b in filter(None, (self.chart_btn, self.mini_btn, self.size_btn, self.hide_btn)):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet("QToolButton { background: rgba(37,99,235,0.92); color: white; border: 0; "
                            "border-radius: 8px; padding: 3px 9px; font-weight: 600; } "
                            "QToolButton:hover { background: rgba(29,78,216,1); } "
                            "QToolButton:checked { background: rgba(4,120,87,0.95); } "
                            "QToolButton::menu-indicator { image: none; }")
            row.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)
        if self.chart_btn is not None and not dash.chart_on(cid):       # kikapcsolva szürke
            self.chart_btn.setStyleSheet(self.chart_btn.styleSheet().replace(
                "rgba(37,99,235,0.92)", "rgba(100,116,139,0.92)").replace("rgba(29,78,216,1)", "rgba(71,85,105,1)"))
        card.installEventFilter(self)
        self.setGeometry(card.rect())
        self.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "chart_btn", None) is not None:    # keskeny kártyán csak a jel és a be / ki, hogy a cím látszódjon
            text = tr("Grafikon: be" if self.dash.chart_on(self.cid) else "Grafikon: ki")
            self.chart_btn.setText(text.split(": ")[-1] if self.width() < 480 else text)
        if getattr(self, "mini_btn", None) is not None:
            self.mini_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly if self.width() < 480
                                             else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self.size_btn.setText("⤢" if self.width() < 400 else tr("⤢ Méret"))     # a több gomb is elférjen

    def _show_mini(self):
        on = self.dash.minis.has(self.cid)
        self.mini_btn.setChecked(on)
        self.mini_btn.setToolTip("A kis mérő bezárása" if on else
                                 "Kis, 2,5 × 2,5 cm-es mérő, amely minden ablak fölött látszik")

    def _fill_sizes(self):
        m = self.size_btn.menu()
        m.clear()
        cur_span = self.dash.layout_data["span"].get(self.cid)
        cur_h = self.dash.height_of(self.cid)
        cur_rs = self.dash.rowspan_of(self.cid)
        width = self.dash.width() or self.dash.window().width()

        hdr_w = m.addAction("Szélesség")
        hdr_w.setEnabled(False)
        sizes = tuple(SIZES)
        if COLS > 12 and COLS % 6 == 0 and self.dash.card_span(self.cid, COLS // 6, width) == COLS // 6:
            sizes = ((NARROW, COLS // 6),) + sizes
        for label, n in sizes:
            shown = self.dash.card_span(self.cid, n, width)
            blocked = n != cur_span and self.dash.room_for(self.cid, n) == cur_span
            text = tr(label)
            if blocked:                                  # különben a kattintás szó nélkül nem csinálna semmit
                text += " " + tr("– nem fér el a rögzített kártya mellett")
            elif shown != n:
                text += " " + tr("– ebben az ablakban szélesebb")
            a = m.addAction(text)
            a.setEnabled(not blocked)
            a.setCheckable(True)
            a.setChecked(cur_span == n)
            a.triggered.connect(lambda _=False, n=n: self.dash.resize_card(self.cid, n))

        if cur_span not in {n for _, n in sizes}:
            custom = m.addAction(f"Egyéni ({cur_span}/{COLS})")
            custom.setCheckable(True)
            custom.setChecked(True)

        m.addSeparator()
        hdr_h = m.addAction("Magasság")
        hdr_h.setEnabled(False)
        for label, px in HEIGHTS:
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(cur_h == px)
            a.triggered.connect(lambda _=False, px=px: self.dash.set_card_height(self.cid, px))

        if cur_h not in {px for _, px in HEIGHTS}:
            custom = m.addAction(f"Egyéni ({cur_h} px)")
            custom.setCheckable(True)
            custom.setChecked(True)

        m.addSeparator()
        hdr_r = m.addAction("Rácssorok")
        hdr_r.setEnabled(False)
        for label, rs in ROWSPANS:
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(cur_rs == rs)
            a.triggered.connect(lambda _=False, rs=rs: self.dash.set_card_rowspan(self.cid, rs))

        if self.dash.card_span(self.cid, SIZES[0][1], width) > SIZES[0][1]:
            m.addSeparator()
            tip = m.addAction("Nagyobb ablakban a kisebb méretek is látszanak")
            tip.setEnabled(False)

        if hasattr(self.card, "_ask_panel_pct") and "panel_pct" in getattr(self.card, "data", {}):
            from .kezdolap_web import add_split_ratio_menu
            m.addSeparator()
            add_split_ratio_menu(m, self.card)

    def eventFilter(self, obj, e):
        if obj is self.card and e.type() == QEvent.Type.Resize:
            self.setGeometry(self.card.rect())
        return False

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = _QRectF(self.rect()).adjusted(2, 2, -2, -2)
        path = QPainterPath()
        path.addRoundedRect(r, 14, 14)
        p.fillPath(path, QColor(37, 99, 235, 28))
        pen = QPen(QColor(37, 99, 235, 200), 2, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawPath(path)
        # a név egy kis címkén a bal alsó sarokban (a kártya saját címét nem takarja)
        f = self.font()
        f.setBold(True)
        p.setFont(f)
        text = f"⠿  {tr(self.title)}"
        tw = p.fontMetrics().horizontalAdvance(text) + 18
        th = p.fontMetrics().height() + 8
        pill = _QRectF(10, self.height() - th - 10, tw, th)
        pp = QPainterPath()
        pp.addRoundedRect(pill, th / 2, th / 2)
        p.fillPath(pp, QColor(37, 99, 235, 235))
        p.setPen(QColor("white"))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
        p.setPen(QPen(QColor(37, 99, 235), 2))
        w, h = self.width(), self.height()
        p.drawLine(w - 6, h // 2 - 7, w - 6, h // 2 + 7)
        p.drawLine(w // 2 - 7, h - 6, w // 2 + 7, h - 6)
        p.drawLine(w - 15, h - 6, w - 6, h - 15)
        p.drawLine(w - 10, h - 6, w - 6, h - 10)
        p.end()

    def _edges(self, pos):
        return pos.x() >= self.width() - 12, pos.y() >= self.height() - 12

    def _hover_cursor(self, pos):
        right, bottom = self._edges(pos)
        cursors = {
            (True, True): Qt.CursorShape.SizeFDiagCursor,
            (True, False): Qt.CursorShape.SizeHorCursor,
            (False, True): Qt.CursorShape.SizeVerCursor,
            (False, False): Qt.CursorShape.OpenHandCursor,
        }
        self.setCursor(cursors[right, bottom])

    def _requested_size(self, position):
        delta = position - self.resize_origin
        right, bottom = self.resize_axes
        dash_width = max(1, self.dash.width())
        span = None
        if right and delta.x():
            current = self.dash.row_of(self.cid)[2]
            span = max(1, min(COLS, current + round(delta.x() * COLS / dash_width)))
            if span == current:
                span = None
        height = max(1, self.card.height() + delta.y()) if bottom and delta.y() else None
        return span, height

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            pos = e.position().toPoint()
            self.resize_axes = self._edges(pos)
            if any(self.resize_axes):
                self.resize_origin = e.globalPosition().toPoint()
                self.preview = QRubberBand(QRubberBand.Shape.Rectangle, self.dash)
                self.destroyed.connect(self.preview.deleteLater)
                self.preview.setGeometry(self.card.geometry())
                self.preview.show()
                self._hover_cursor(pos)
            else:
                self.press = pos
                self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def _commit_resize(self, position):
        span, height = self._requested_size(position)
        if span is not None or height is not None:
            self.dash.resize_card(self.cid, span, height)

    def _preview_geometry(self, position):
        span, height = self._requested_size(position)
        geometry = self.card.geometry()
        if span is not None:
            width = self.dash.width()
            actual_span = self.dash.card_span(self.cid, span, width)
            geometry.setWidth(round(width * actual_span / COLS))
            geometry.moveLeft(min(geometry.left(), width - geometry.width()))
        if height is not None:
            geometry.setHeight(max(height, self.dash.minimum_card_height(self.cid, geometry.width())))
        return geometry

    def mouseReleaseEvent(self, e):
        if self.resize_origin is not None and e.button() == Qt.MouseButton.LeftButton:
            self.preview.hide()
            self.preview.deleteLater()
            self.preview = None
            self._commit_resize(e.globalPosition().toPoint())
            self.resize_origin = None
        self.press = None
        self._hover_cursor(e.position().toPoint())

    def mouseMoveEvent(self, e):
        if self.resize_origin is not None:
            self.preview.setGeometry(self._preview_geometry(e.globalPosition().toPoint()))
            return
        if self.press is None:
            self._hover_cursor(e.position().toPoint())
            return
        if (e.position().toPoint() - self.press).manhattanLength() < 8:
            return
        drag = QDrag(self)
        md = _QMimeData()
        md.setData(MIME, self.cid.encode())
        drag.setMimeData(md)
        pm = self.card.grab()
        if pm.width() > 360:
            pm = pm.scaledToWidth(360, Qt.TransformationMode.SmoothTransformation)
        drag.setPixmap(pm)
        self.drag_offset = QPoint(self.press)
        drag.setHotSpot(QPoint(round(self.press.x() * pm.width() / self.width()),
                               round(self.press.y() * pm.height() / self.height())))
        self.press = None
        drag.exec(Qt.DropAction.MoveAction)
        self.setCursor(Qt.CursorShape.OpenHandCursor)


class DashWidget(QWidget):
    """A kártyák rácsa: elhelyezés, húzás-ejtés, méretezés, elrejtés; a változásokat elmenti."""
    changed = pyqtSignal()

    def __init__(self, settings, cards: dict, defaults: dict, parent=None):
        """cards: {azonosító: (widget, megjelenő név)} – defaults: {azonosító: alapméret} (sorrendben)."""
        super().__init__(parent)
        self.settings, self.cards, self.defaults = settings, cards, defaults
        self.panel_id = None
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(GAP)
        for c in range(COLS):
            self.grid.setColumnStretch(c, 1)
        self.layout_data = load_layout(settings, defaults)
        self.minis = None                          # a lebegő kis mérők kezelője, ha van
        self.editing = False
        self.overlays = {}
        self.extra_hidden = set()                  # a program rejti el (pl. nincs videókártya)
        self.placed = []
        self.placed_full = []
        self._auto_min_h = {}
        for widget, _title in cards.values():      # szülő nélkül a megjelenítéskor egy pillanatra külön ablak lenne
            if widget.parentWidget() is None:
                widget.setParent(self)
        self.setAcceptDrops(True)

    # --- lekérdezők
    def height_of(self, cid: str) -> int:
        return int(self.layout_data.get("height", {}).get(cid, 0))

    def rowspan_of(self, cid: str) -> int:
        return max(1, min(2, int(self.layout_data.get("rowspan", {}).get(cid, 1))))

    def chart_on(self, cid: str) -> bool:
        return cid not in self.layout_data.get("nochart", ())

    # --- elhelyezés
    def visible_ids(self) -> list:
        hid = set(self.layout_data["hidden"]) | self.extra_hidden
        return [c for c in self.layout_data["order"] if c not in hid and c in self.cards]

    def card_span(self, cid, span: int, width: int) -> int:
        card = self.cards[cid][0]
        minimum = max(getattr(card, "min_card_width", MIN_CARD_PX), card.minimumWidth(), card.minimumSizeHint().width())
        return effective_span(span, width, minimum)

    def minimum_card_height(self, cid, width: int) -> int:
        card = self.cards[cid][0]
        baseline = self._auto_min_h.get(cid, card.minimumHeight())
        layout = card.layout()
        if layout is None:
            return max(baseline, card.minimumSizeHint().height())
        return max(baseline, layout.totalMinimumSize().height(), layout.minimumHeightForWidth(width))

    def place(self, width: int):
        while self.grid.count():
            self.grid.takeAt(0)
        for r in range(40):
            self.grid.setRowStretch(r, 0)
        vis = [cid for cid in self.visible_ids() if cid != self.panel_id]
        self.placed_full = pack(
            [(c, self.card_span(c, self.layout_data["span"][c], width), self.rowspan_of(c))
             for c in vis],
            width,
            fitted=True,
        )
        spans = {cid: span for cid, _, _, span, _ in self.placed_full}
        for cid, (w, _t) in self.cards.items():
            if cid == self.panel_id:
                continue
            w.setVisible(cid in vis)
            h = self.height_of(cid)
            if h > 0:
                if cid not in self._auto_min_h:
                    self._auto_min_h[cid] = w.minimumHeight()
                card_width = round(width * spans.get(cid, COLS) / COLS)
                height = max(h, self.minimum_card_height(cid, card_width))
                if w.minimumHeight() != height or w.maximumHeight() != height:
                    w.setFixedHeight(height)
            elif hasattr(w, "home_height"):
                self._auto_min_h.pop(cid, None)
                if w.minimumHeight() != w.home_height or w.maximumHeight() != w.home_height:
                    w.setFixedHeight(w.home_height)
            else:
                w.setMaximumHeight(16777215)
                if cid in self._auto_min_h:
                    w.setMinimumHeight(self._auto_min_h.pop(cid))
        self.placed = [(cid, row, col, span) for cid, row, col, span, _rs in self.placed_full]
        for cid, row, col, span, rs in self.placed_full:
            self.grid.addWidget(self.cards[cid][0], row, col, rs, span)
        for ov in self.overlays.values():
            ov.raise_()

    def row_of(self, cid):
        for c, row, col, span in self.placed:
            if c == cid:
                return row, col, span
        return None

    # --- szerkesztés
    def set_editing(self, on: bool):
        self.editing = on
        for ov in self.overlays.values():
            ov.deleteLater()
        self.overlays = {}
        if on:
            for cid, (w, title) in self.cards.items():
                ov = EditOverlay(w, cid, title, self)
                ov.show()
                self.overlays[cid] = ov

    def _store(self):
        save_layout(self.settings, self.layout_data)
        self.settings.sync()
        self.changed.emit()

    def room_for(self, cid, span: int) -> int:
        """Ennyi oszlop lesz a kártya, ha ezt a szélességet választják."""
        return span

    def resize_card(self, cid, span=None, height=None):
        if span is not None:
            self.layout_data["span"][cid] = span
        if height is not None:
            heights = self.layout_data.setdefault("height", {})
            if height > 0:
                heights[cid] = int(height)
            else:
                heights.pop(cid, None)
        self._store()

    def set_card_height(self, cid: str, px: int):
        self.resize_card(cid, height=px)

    def set_card_rowspan(self, cid: str, rs: int):
        rowspans = self.layout_data.setdefault("rowspan", {})
        rs = max(1, min(2, int(rs)))
        if rs > 1:
            rowspans[cid] = rs
        else:
            rowspans.pop(cid, None)
        self._store()

    def set_chart(self, cid: str, on: bool):
        """A kártya grafikonja látszódjon-e; a számok mindig maradnak."""
        rest = [c for c in self.layout_data.get("nochart", ()) if c != cid]
        self.layout_data["nochart"] = rest if on else rest + [cid]
        self._store()

    def hide_card(self, cid):
        if cid not in self.layout_data["hidden"]:
            self.layout_data["hidden"].append(cid)
        self._store()

    def show_card(self, cid):
        self.layout_data["hidden"] = [c for c in self.layout_data["hidden"] if c != cid]
        self._store()

    def reset(self):
        self.layout_data = dict(order=list(self.defaults), span=dict(self.defaults),
                                height={}, rowspan={}, hidden=[], nochart=[])
        self.settings.remove("home/layout")
        self.changed.emit()

    # --- menet közben felvett / törölt kártyák (pl. weblap)
    def add_card(self, cid: str, widget: QWidget, title: str, span: int, store: bool = True):
        """Új kártya a rács végére (vagy induláskor a mentett helyére); elmenti az elrendezést."""
        self.cards[cid] = (widget, title)
        self.defaults[cid] = span
        if cid not in self.layout_data["order"]:
            self.layout_data["order"].append(cid)
        self.layout_data["span"].setdefault(cid, span)
        widget.setParent(self)
        if store:
            self._store()

    def rename_card(self, cid: str, title: str):
        if cid in self.cards:
            self.cards[cid] = (self.cards[cid][0], title)
            ov = self.overlays.get(cid)
            if ov is not None:
                ov.title = title
                ov.update()

    def remove_card(self, cid: str):
        """A kártya végleg kikerül (a widgetet a hívó törli); elmenti az elrendezést."""
        item = self.cards.pop(cid, None)
        self.defaults.pop(cid, None)
        self.layout_data["order"] = [c for c in self.layout_data["order"] if c != cid]
        self.layout_data["span"].pop(cid, None)
        self.layout_data.get("height", {}).pop(cid, None)
        self.layout_data.get("rowspan", {}).pop(cid, None)
        self.layout_data["hidden"] = [c for c in self.layout_data["hidden"] if c != cid]
        self._auto_min_h.pop(cid, None)
        ov = self.overlays.pop(cid, None)
        if ov is not None:
            ov.deleteLater()
        if item is not None:
            self.grid.removeWidget(item[0])
            item[0].hide()
        self._store()

    def hidden_ids(self) -> list:
        return [c for c in self.layout_data["hidden"] if c in self.cards and c not in self.extra_hidden]

    # --- húzás-ejtés
    def dragEnterEvent(self, e):
        if self.editing and e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if self.editing and e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dropEvent(self, e):
        if not (self.editing and e.mimeData().hasFormat(MIME)):
            return
        cid = bytes(e.mimeData().data(MIME)).decode()
        pos = e.position().toPoint()
        target, after = None, True
        for c in self.visible_ids():
            g = self.cards[c][0].geometry()
            if g.contains(pos):
                target, after = c, pos.x() > g.center().x()
                break
        if target is None:                          # üres helyre: a legközelebbi kártya után/elé
            best = None
            for c in self.visible_ids():
                g = self.cards[c][0].geometry()
                dist = abs(g.center().y() - pos.y()) * 3 + abs(g.center().x() - pos.x())
                if best is None or dist < best[0]:
                    best = (dist, c, pos.x() > g.center().x() or pos.y() > g.bottom())
            if best:
                _d, target, after = best
        if target and target != cid:
            self.layout_data["order"] = move_card(self.layout_data["order"], cid, target, after)
            self._store()
        e.acceptProposedAction()


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
