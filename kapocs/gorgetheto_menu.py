"""Görgethető menü hosszú listákhoz (Másolás ide / Áthelyezés ide): egyszerre annyi sor látszik, amennyi kényelmesen
elfér, a többihez az egér görgője vagy a felső és alsó nyíl visz."""
from PyQt6.QtCore import QEvent, QPoint, Qt, QTimer
from PyQt6.QtWidgets import QMenu

FEWEST, MOST = 8, 24                  # ennyi sor közé esik az egyszerre látható rész
STEP = 3                              # egy görgetés ennyi sor


class ScrollMenu(QMenu):
    def __init__(self, title="", parent=None):
        super().__init__(title, parent)
        self._reset()
        self.timer = QTimer(self, interval=90)           # amíg az egér a nyílon áll, folyamatosan görget
        self.timer.timeout.connect(self._hold)
        self.hovered.connect(self._hover)
        self.aboutToHide.connect(self.timer.stop)

    def _reset(self):
        self.entries, self.make, self.made = [], None, []
        self.first = self.rows = self._wheel = 0
        self.up = self.down = None

    def clear(self):
        self.timer.stop()
        for action in self.made:                         # a régi almenük se maradjanak meg
            if action.menu() is not None:
                action.menu().deleteLater()
        super().clear()
        self._reset()

    def set_entries(self, entries, make):
        """A hosszú lista. make(menü, elem) → a hozzáadott QAction; csak akkor hívjuk, amikor a sor először látszik."""
        self.entries, self.make = list(entries), make
        height = self.fontMetrics().height() + 12
        self.rows = max(FEWEST, min(MOST, int(self.screen().availableGeometry().height() * 0.6 / height)))
        if len(self.entries) <= self.rows:
            self.rows = len(self.entries)
        else:
            self.up = self.addAction("▲")
            self.down = self.addAction("▼")
        self._show_from(0)

    def _show_from(self, first):
        first = max(0, min(first, len(self.entries) - self.rows))
        while len(self.made) < first + self.rows:
            action = self.make(self, self.entries[len(self.made)])
            if self.down is not None:                    # a lefelé nyíl elé
                self.removeAction(action)
                self.insertAction(self.down, action)
            self.made.append(action)
        self.first = first
        for i, action in enumerate(self.made):
            action.setVisible(first <= i < first + self.rows)
        if self.up is not None:
            below = len(self.entries) - self.rows - first
            self.up.setText(f"▲  még {first} feljebb" if first else "▲  a lista eleje")
            self.down.setText(f"▼  még {below} lejjebb" if below else "▼  a lista vége")
            self.setMinimumWidth(max(self.minimumWidth(), self.sizeHint().width()))      # ne ugráljon a szélessége

    def scroll_rows(self, by):
        if self.up is None:
            return
        active = self.activeAction()
        if active is not None and active.menu() is not None:
            active.menu().hide()                         # a nyitott almenü már nem a mellette lévő sorhoz tartozna
        self._show_from(self.first + by)

    # --- nyilak
    def _hover(self, action):
        if action is not None and action in (self.up, self.down):
            if not self.timer.isActive():
                self.timer.start()
        else:
            self.timer.stop()

    def _hold(self):
        active = self.activeAction()
        if active is None or active not in (self.up, self.down):
            self.timer.stop()
            return
        self.scroll_rows(-1 if active is self.up else 1)

    def _on_arrow(self, event) -> bool:
        action = self.actionAt(event.position().toPoint())
        return action is not None and action in (self.up, self.down)

    def mouseReleaseEvent(self, event):
        if self._on_arrow(event):                        # a nyílra kattintás görget, nem zárja be a menüt
            self.scroll_rows(-STEP if self.actionAt(event.position().toPoint()) is self.up else STEP)
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) \
                and self.activeAction() is not None and self.activeAction() in (self.up, self.down):
            return
        super().keyPressEvent(event)

    # --- görgő
    def showEvent(self, event):
        super().showEvent(event)
        # nyitott almenünél a Qt eldobja a szülő menü görgetését, ezért már az ablaknál elkapjuk
        if self.windowHandle() is not None:
            self.windowHandle().removeEventFilter(self)
            self.windowHandle().installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel and self.up is not None and obj is self.windowHandle():
            self._turn(event)
            return True
        return super().eventFilter(obj, event)

    def wheelEvent(self, event):
        if self.up is None:
            super().wheelEvent(event)
            return
        self._turn(event)
        event.accept()

    def _turn(self, event):
        delta: QPoint = event.angleDelta()
        self._wheel += delta.y()                         # az érintőpad apró lépéseit összegyűjti
        steps = int(self._wheel / 120)
        if steps:
            self._wheel -= steps * 120
            self.scroll_rows(-steps * STEP)
