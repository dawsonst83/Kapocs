"""Kezdőlap – testreszabható rács: a kártyák sorrendje, szélessége, magassága és elrejtése.

Szerkesztés módban (a Kezdőlap jobb felső sarkában a rács-ikon) minden kártya fölé egy átlátszó
réteg kerül: a kártya megfogható és áthúzható, a jobb felső sarkában a méret (szélesség, magasság,
rácssorok) és az elrejtés gombja van. Az elrendezés a beállításokba kerül (home/layout).
"""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403

from PyQt6.QtGui import QDrag, QPainterPath  # noqa: E402
from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtWidgets import QGridLayout  # noqa: E402
from PyQt6.QtCore import QMimeData as _QMimeData, QRectF as _QRectF  # noqa: E402

COLS = 12
MIME = "application/x-kapocs-kartya"
SIZES = (("Kicsi (¼)", 3), ("Közepes (⅓)", 4), ("Fél (½)", 6), ("Nagy (⅔)", 8), ("Teljes szélesség", 12))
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


def min_span(width: int) -> int:
    """A legkisebb szélesség (oszlopban), amivel egy kártya még elfér ebben az ablakszélességben."""
    width = max(1, int(width))
    need = -(-MIN_CARD_PX * COLS // width)          # felfelé kerekítve
    return max(1, min(COLS, need))


def effective_span(span: int, width: int) -> int:
    """A beállított méret a mostani ablakszélességhez igazítva: amíg elfér, a beállított marad; ha nem,
    a legkisebb elférő méret (keskenyebb ablakban így is látszik a különbség a méretek között)."""
    span = max(1, min(COLS, int(span)))
    low = min_span(width)
    if span >= low:
        return span
    return next(s for s in SNAP if s >= low)


def pack(items, width: int) -> list:
    """[(azonosító, szélesség[, sor_db])] → [(azonosító, sor, oszlop, szélesség, sor_db)];
    2D rácsba pakolva, megtartva a kártyák sorrendjét."""
    out, occupied = [], set()
    cur_r, cur_c = 0, 0
    for item in items:
        cid, span = item[0], item[1]
        rs = max(1, min(2, int(item[2]))) if len(item) > 2 else 1
        s = effective_span(span, width)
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
    """{"order": [...], "span": {...}, "height": {...}, "rowspan": {...}, "hidden": [...]}"""
    try:
        d = json.loads(str(settings.value("home/layout", "") or "{}"))
    except ValueError:
        d = {}
    order = [c for c in d.get("order", []) if c in defaults]
    order += [c for c in defaults if c not in order]          # új kártya (újabb verzióból): a végére
    span = {c: int(d.get("span", {}).get(c, defaults[c])) for c in defaults}
    raw_h = d.get("height", {})
    height = {c: int(raw_h[c]) for c in defaults if int(raw_h.get(c, 0)) > 0}
    raw_rs = d.get("rowspan", {})
    rowspan = {c: max(1, min(2, int(raw_rs[c]))) for c in defaults if int(raw_rs.get(c, 1)) > 1}
    hidden = [c for c in d.get("hidden", []) if c in defaults]
    return dict(order=order, span=span, height=height, rowspan=rowspan, hidden=hidden)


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


class EditOverlay(QWidget):
    """Szerkesztés módban a kártya fölötti réteg: keret, név, méret- és elrejtés-gomb, húzás."""

    def __init__(self, card: QWidget, cid: str, title: str, dash):
        super().__init__(card)
        self.card, self.cid, self.title, self.dash = card, cid, title, dash
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.press = None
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
        for b in (self.size_btn, self.hide_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet("QToolButton { background: rgba(37,99,235,0.92); color: white; border: 0; "
                            "border-radius: 8px; padding: 3px 9px; font-weight: 600; } "
                            "QToolButton:hover { background: rgba(29,78,216,1); } "
                            "QToolButton::menu-indicator { image: none; }")
            row.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)
        card.installEventFilter(self)
        self.setGeometry(card.rect())
        self.raise_()

    def _fill_sizes(self):
        m = self.size_btn.menu()
        m.clear()
        cur_h = self.dash.height_of(self.cid)
        cur_rs = self.dash.rowspan_of(self.cid)
        width = self.dash.width() or self.dash.window().width()

        if not self.dash.full_width:
            cur_span = self.dash.layout_data["span"].get(self.cid)
            hdr_w = m.addAction("Szélesség")
            hdr_w.setEnabled(False)
            for label, n in SIZES:
                shown = effective_span(n, width)
                a = m.addAction(label if shown == n else f"{label} – ebben az ablakban szélesebb")
                a.setCheckable(True)
                a.setChecked(cur_span == n)
                a.triggered.connect(lambda _=False, n=n: self.dash.resize_card(self.cid, n))
            m.addSeparator()

        hdr_h = m.addAction("Magasság")
        hdr_h.setEnabled(False)
        for label, px in HEIGHTS:
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(cur_h == px)
            a.triggered.connect(lambda _=False, px=px: self.dash.set_card_height(self.cid, px))

        m.addSeparator()
        hdr_r = m.addAction("Rácssorok")
        hdr_r.setEnabled(False)
        for label, rs in ROWSPANS:
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(cur_rs == rs)
            a.triggered.connect(lambda _=False, rs=rs: self.dash.set_card_rowspan(self.cid, rs))

        if not self.dash.full_width and min_span(width) > SIZES[0][1]:
            m.addSeparator()
            tip = m.addAction("Nagyobb ablakban a kisebb méretek is látszanak")
            tip.setEnabled(False)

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
        text = f"⠿  {self.title}"
        tw = p.fontMetrics().horizontalAdvance(text) + 18
        th = p.fontMetrics().height() + 8
        pill = _QRectF(10, self.height() - th - 10, tw, th)
        pp = QPainterPath()
        pp.addRoundedRect(pill, th / 2, th / 2)
        p.fillPath(pp, QColor(37, 99, 235, 235))
        p.setPen(QColor("white"))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.press = e.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseReleaseEvent(self, e):
        self.press = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseMoveEvent(self, e):
        if self.press is None or (e.position().toPoint() - self.press).manhattanLength() < 8:
            return
        drag = QDrag(self)
        md = _QMimeData()
        md.setData(MIME, self.cid.encode())
        drag.setMimeData(md)
        pm = self.card.grab()
        if pm.width() > 360:
            pm = pm.scaledToWidth(360, Qt.TransformationMode.SmoothTransformation)
        drag.setPixmap(pm)
        drag.setHotSpot(QPoint(pm.width() // 2, 20))
        self.press = None
        drag.exec(Qt.DropAction.MoveAction)
        self.setCursor(Qt.CursorShape.OpenHandCursor)


class DashWidget(QWidget):
    """A kártyák rácsa: elhelyezés, húzás-ejtés, méretezés, elrejtés; a változásokat elmenti."""
    changed = pyqtSignal()

    def __init__(self, settings, cards: dict, defaults: dict, parent=None, *, full_width=False):
        """cards: {azonosító: (widget, megjelenő név)} – defaults: {azonosító: alapméret} (sorrendben)."""
        super().__init__(parent)
        self.settings, self.cards, self.defaults = settings, cards, defaults
        self.full_width = full_width
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(14)
        for c in range(COLS):
            self.grid.setColumnStretch(c, 1)
        self.layout_data = load_layout(settings, defaults)
        self.editing = False
        self.overlays = {}
        self.extra_hidden = set()                  # a program rejti el (pl. nincs videókártya)
        self.placed = []
        self.placed_full = []
        self._auto_min_h = {}
        self.setAcceptDrops(True)

    # --- lekérdezők
    def height_of(self, cid: str) -> int:
        return int(self.layout_data.get("height", {}).get(cid, 0))

    def rowspan_of(self, cid: str) -> int:
        return max(1, min(2, int(self.layout_data.get("rowspan", {}).get(cid, 1))))

    # --- elhelyezés
    def visible_ids(self) -> list:
        hid = set(self.layout_data["hidden"]) | self.extra_hidden
        return [c for c in self.layout_data["order"] if c not in hid and c in self.cards]

    def place(self, width: int):
        while self.grid.count():
            self.grid.takeAt(0)
        for r in range(40):
            self.grid.setRowStretch(r, 0)
        vis = self.visible_ids()
        for cid, (w, _t) in self.cards.items():
            w.setVisible(cid in vis)
            h = self.height_of(cid)
            if h > 0:
                if cid not in self._auto_min_h:
                    self._auto_min_h[cid] = w.minimumHeight()
                w.setMinimumHeight(h)
                w.setMaximumHeight(h)
            else:
                w.setMaximumHeight(16777215)
                if cid in self._auto_min_h:
                    w.setMinimumHeight(self._auto_min_h.pop(cid))
        self.placed_full = pack(
            [(c, COLS if self.full_width else self.layout_data["span"][c], self.rowspan_of(c)) for c in vis],
            width,
        )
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
        self.changed.emit()

    def resize_card(self, cid, span):
        self.layout_data["span"][cid] = span
        self._store()

    def set_card_height(self, cid: str, px: int):
        heights = self.layout_data.setdefault("height", {})
        if px > 0:
            heights[cid] = int(px)
        else:
            heights.pop(cid, None)
        self._store()

    def set_card_rowspan(self, cid: str, rs: int):
        rowspans = self.layout_data.setdefault("rowspan", {})
        rs = max(1, min(2, int(rs)))
        if rs > 1:
            rowspans[cid] = rs
        else:
            rowspans.pop(cid, None)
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
                                height={}, rowspan={}, hidden=[])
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
