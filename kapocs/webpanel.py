"""A Kezdőlap aktív webkártyája az oldalsávból megnyitott nézet mellett."""
from . import felulet
from PyQt6.QtCore import Qt, QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRectF
from PyQt6.QtWidgets import QWidget, QComboBox, QSizePolicy, QVBoxLayout

from .common import GAP
from .kezdolap_elemek import GlassFrame
from .kezdolap_web import PANEL_PCT_DEFAULT, clamp_panel_pct


def split_line(width, pct) -> int:
    """Az osztásvonal a teljes szélességből számolva, ha a jobb oldal pct százalékot kap. A megnyitott
    programok is így kapnak helyet, ezért a webkártya bal széle pontosan az övékhez igazodik."""
    return width - round(width * pct / 100)


def split_percent(owner, card):
    """Asztalon a programok és a webkártyák egyetlen osztóvonalon osztoznak."""
    if hasattr(owner, "desktop_content_row") and hasattr(owner, "ctrl"):
        from .desktop.programablak import quick_width
        pct = quick_width(owner)
        if pct:
            return pct
    return clamp_panel_pct(card.data.get("panel_pct", PANEL_PCT_DEFAULT))


class SplitHandle(QWidget):
    """Húzáskor csak a kiosztás változik. Elengedéskor mentjük az arányt."""
    def __init__(self, panel):
        super().__init__(panel)
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setAccessibleName("Osztott nézet aránya")
        self.setToolTip("Húzd az osztóvonalat a webkártya méretezéséhez")
        self.setStyleSheet("background:rgba(56,198,211,148);border-radius:3px")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.drag_card = None

    def mousePressEvent(self, event):
        panel = self.parentWidget()
        if event.button() == Qt.MouseButton.LeftButton and not panel.owner.ctrl.locked and panel.card:
            self.drag_card = panel.card
            self.start_x = event.globalPosition().x()
            self.original = self.pct = split_percent(panel.owner, panel.card)
            event.accept()

    def mouseMoveEvent(self, event):
        panel = self.parentWidget()
        if self.drag_card is None or panel.owner.ctrl.locked or self.drag_card is not panel.card:
            return
        delta = self.start_x - event.globalPosition().x()
        width = panel.owner.central.width() if hasattr(panel.owner, "desktop_content_row") else (
            panel.width() + panel.owner.stack.width())
        self.pct = clamp_panel_pct(self.original + round(100 * delta / max(1, width)))
        panel._apply_split_ratio(panel.card, self.pct)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.drag_card:
            return
        self.mouseMoveEvent(event)
        panel = self.parentWidget()
        card, self.drag_card = self.drag_card, None
        if card is panel.card and not panel.owner.ctrl.locked and self.pct != self.original:
            card._set(panel_pct=self.pct)
            panel.align()
            if hasattr(panel.owner, "desktop_content_row"):
                from .desktop.programablak import panel_resized
                panel_resized(panel.owner, self.pct)
        panel.align()

    def hideEvent(self, event):
        self.drag_card = None
        super().hideEvent(event)


class WebPanel(GlassFrame):
    def __init__(self, window):
        super().__init__(window.central)
        self.setObjectName("webPanelFrame")
        self.owner = window
        self.home = window.home_page
        self.selected = None
        self.slide = None
        self.card = None
        self.handle = SplitHandle(self)
        self.choices = QComboBox()
        self.choices.setAccessibleName("Webkártya a jobb oldalon")
        self.choices.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.choices.activated.connect(self.choose)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.addWidget(self.choices)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setMinimumWidth(270)
        self.apply_style(window.ctrl.opt("glass", True))
        self.hide()
        window.stack.currentChanged.connect(self.sync)
        self.home.dash.changed.connect(self.sync)
        self.home.web_title_changed.connect(self.sync)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.handle.setGeometry(0, max(0, (self.height() - 70) // 2), GAP, min(70, self.height()))

    def glass_rect(self):
        """A keret a stíluslap margóin belül van (lásd: apply_style)."""
        side = 0 if hasattr(self.owner, "desktop_page_frame") else GAP
        return QRectF(self.rect()).adjusted(GAP, side, -side, -side)

    def apply_style(self, glass):
        from .kezdolap_elemek import home_style
        frame = home_style(glass).replace("#hcard", "#webPanelFrame")
        # Asztali módban a fejléc és az alsó hézag az elrendezésből jön, ablakban a kerettől.
        margin = f"margin-left: {GAP}px;" if hasattr(self.owner, "desktop_page_frame") else f"margin: {GAP}px;"
        self.setStyleSheet(frame + """
            QFrame#webPanelFrame { """ + margin + """ }
            QFrame#webPanelFrame > QFrame#hcard { background: transparent; border: 0; }
        """)

    def remember(self, widget):
        if self.owner.stack.currentWidget() is self.home:
            for cid, card in self.home.web_cards.items():
                if card is widget or card.isAncestorOf(widget):
                    self.selected = cid
                    break

    def effect_area(self):
        """A kártya helye a panelben: itt fut a lapváltási effekt (oldalvaltas.Slide)."""
        area = self.contentsRect()                        # a box.geometry() átrendezés közben üres
        if not self.choices.isHidden():
            area.setTop(self.choices.geometry().bottom() + 1 + self.box.spacing())
        return area

    def choose(self, index):
        self.selected = self.choices.itemData(index)
        self.sync()

    def release(self):
        card = self.card
        if card is None:
            return
        slide, self.slide = self.slide, None
        if slide is not None:
            slide.stop()
            slide.deleteLater()
        self.handle.drag_card = None
        self.card = None
        dash = self.home.dash
        dash.panel_id = None
        self.box.removeWidget(card)
        card.hide()
        if card.data["id"] in self.home.web_cards:
            card.in_panel = False
            card.setParent(dash)
            card.setMinimumHeight(card.data["height"])
            card.setMaximumHeight(16777215)
            self.home._reflow()

    def _apply_split_ratio(self, card, preview=None, show=False):
        pct = preview if preview is not None else split_percent(self.owner, card)
        layout = getattr(self.owner, "desktop_content_row", None)
        left = getattr(self.owner, "desktop_page_frame", None)
        if layout is None or left is None:
            layout = self.owner.central.layout()
            left = self.owner.stack
        if layout is None:
            return
        left_idx = layout.indexOf(left)
        right_idx = layout.indexOf(self)
        if left_idx < 0 or right_idx < 0:
            return
        shares = (100 - pct, pct)
        if layout is getattr(self.owner, "desktop_content_row", None):
            # A program helyét egyetlen lépésben veszi át a webkártya: az elrendezés csak akkor fusson le, amikor
            # már minden a helyén van, különben egy képkockára a bal lap feleződne meg vagy nyúlna szét.
            area = layout.geometry()                     # bármelyik lenti módosítás törli, ezért előbb kell kiolvasni
            if area.isEmpty():
                self.owner.central.layout().activate()
                area = layout.geometry()
            space = getattr(self.owner, "desktop_right_space", None)
            if space is not None and not space.isHidden():
                space.hide()
            framed = getattr(self.owner, "desktop_page_margins", None)
            if show and framed is not None and layout.getContentsMargins() != framed:
                layout.setContentsMargins(*framed)       # a Kezdőlapról jövet még annak a margói élnének
            # asztali módban a bal sáv és a margók is a bal oldal részei, különben az oldal a
            # megnyitott program alá lógna
            margins = layout.contentsMargins()
            start = area.x() + margins.left()
            total = area.width() - margins.left() - margins.right()
            page = split_line(self.owner.central.width(), pct) - start
            if 0 < page < total:
                shares = (page, total - page)
        if (layout.stretch(left_idx), layout.stretch(right_idx)) != shares:
            layout.setStretch(left_idx, shares[0])
            layout.setStretch(right_idx, shares[1])
        if show:
            self.show()
        self.owner.central.layout().activate()

    def align(self):
        """Ablakméret vagy margó változása után újra az osztásvonalhoz igazít."""
        if self.card is not None:
            self._apply_split_ratio(self.card, self.handle.pct if self.handle.drag_card is self.card else None)

    def sync(self, *_):
        home = self.home
        stack = self.owner.stack
        ids = [] if stack.currentWidget() is home else [
            cid for cid in home.dash.visible_ids() if cid in home.web_cards]
        manager = getattr(self.owner, "_quick_windows", None)
        paged = manager is not None and manager.pager is not None and manager.pager.active
        if paged and not str(manager.active).startswith("web:"):
            ids = []                                  # két lapnál csak a 2. lapon látszik, ott teljes méretben
        stack.split = bool(ids)
        stack.updateGeometry()
        if not ids:
            self.hide()
            self.release()
            return
        if self.selected not in ids:
            self.selected = max(ids, key=lambda cid: home.web_cards[cid].geometry().center().x())
        self.choices.clear()
        for cid in ids:
            self.choices.addItem(home.web_cards[cid].data["title"], cid)
        self.choices.setCurrentIndex(ids.index(self.selected))
        self.choices.setVisible(len(ids) > 1)
        card = home.web_cards[self.selected]
        from .oldalvaltas import TAB_SLIDE_MS, slides_enabled, snapshot, switch_card
        animate = (self.card is not None and self.card is not card and self.isVisible()
                   and not self.owner.ctrl.locked and slides_enabled(self.owner.settings))
        before, outgoing = self.card.data["id"] if animate else None, None
        if animate and self.slide is not None:
            self.slide.stop()                             # gyors váltásnál a félbemaradt effekt ne kerüljön a képre
        if animate and not card.firefox_mode and not self.card.firefox_mode:       # a Firefox külön ablak, arról nincs kép
            outgoing = snapshot(self.card)
        if self.card is not card:
            self.release()
            self.card = card
            home.dash.panel_id = self.selected
            home.dash.grid.removeWidget(card)
            card.in_panel = True
            card.setMinimumHeight(0)
            card.setMaximumHeight(16777215)
            self.box.addWidget(card, 1)
            card.show()
        self.handle.setVisible(not paged)
        self.handle.raise_()
        self._apply_split_ratio(card, show=not self.owner.ctrl.locked)
        self.setVisible(not self.owner.ctrl.locked)
        if animate:
            self.box.activate()
            self.choices.raise_()
            if switch_card(self, outgoing, [(cid, home.web_cards[cid].data["title"]) for cid in ids], before):
                self.handle.raise_()
                return
            self.slide = QPropertyAnimation(card, b"pos", self)
            self.slide.setDuration(felulet.duration(TAB_SLIDE_MS))
            curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
            curve.addCubicBezierSegment(QPointF(1/3, 0), QPointF(2/3, 1), QPointF(1, 1))
            self.slide.setEasingCurve(curve)
            self.slide.setStartValue(card.pos() + QPoint(card.width(), 0))
            self.slide.setEndValue(card.pos())
            self.slide.finished.connect(self.box.invalidate)
            self.slide.start()
