"""A Kezdőlap aktív webkártyája az oldalsávból megnyitott nézet mellett."""
from PyQt6.QtWidgets import QComboBox, QSizePolicy, QVBoxLayout, QWidget


class WebPanel(QWidget):
    def __init__(self, window):
        super().__init__(window.central)
        self.owner = window
        self.home = window.home_page
        self.selected = None
        self.card = None
        self.choices = QComboBox()
        self.choices.setAccessibleName("Webkártya a jobb oldalon")
        self.choices.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.choices.activated.connect(self.choose)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(8, 8, 8, 8)
        self.box.addWidget(self.choices)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setMinimumWidth(270)
        self.hide()
        window.stack.currentChanged.connect(self.sync)
        self.home.dash.changed.connect(self.sync)
        self.home.web_title_changed.connect(self.sync)

    def remember(self, widget):
        if self.owner.stack.currentWidget() is self.home:
            for cid, card in self.home.web_cards.items():
                if card is widget or card.isAncestorOf(widget):
                    self.selected = cid
                    break

    def choose(self, index):
        self.selected = self.choices.itemData(index)
        self.sync()

    def release(self):
        card = self.card
        if card is None:
            return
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

    def sync(self, *_):
        home = self.home
        stack = self.owner.stack
        ids = [] if stack.currentWidget() is home else [
            cid for cid in home.dash.visible_ids() if cid in home.web_cards]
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
        self.setVisible(not self.owner.ctrl.locked)
