"""A rendszerfrissítések saját ablaka. Asztali módban a megnyitott programok helyén, jobb oldalt jelenik meg,
füllel a fejlécben; ablakos módban külön ablakként. A tartalmát a Kezdőlap (kezdolap.HomePage) tölti ki."""
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

from .common import lucide_icon
from .uvegkerdes import GlassDialog
from .uveglap import paint_backdrop

# a megnyitott programok közötti azonosítók (desktop/programablak.py)
WINDOW = dict(kind="updates", label="Frissítések", target="kapocs-rendszerfrissites-ablak")
TERMINAL = dict(kind="updates", label="Frissítés", target="kapocs-rendszerfrissites-terminal", terminal=True)


def fill_updates(view, pkgs, err):
    """view: aminek van side és upd_status felirata, upd_list listája és upd_go gombja (a kártya és az ablak)."""
    view.upd_list.clear()
    if err and not pkgs:
        view.side.setText("")
        view.upd_status.setText(f"⚠ {err}")
    elif pkgs:
        view.side.setText(f"{len(pkgs)} db")
        view.upd_status.setText("Ezekhez van újabb verzió:")
        for line in pkgs:
            if line.startswith("flatpak: "):
                text, icon = line[9:] + "   (Flatpak)", "layout-grid"
            else:
                parts = line.split()
                text = (f"{parts[0]}   {parts[1]} → {parts[-1]}"
                        if len(parts) >= 4 and parts[2] == "->" else line)
                icon = "download"
            view.upd_list.addItem(QListWidgetItem(lucide_icon(icon, "#C0571F", 32), text))
    else:
        view.side.setText("")
        view.upd_status.setText("✓ A rendszer naprakész.")
    view.upd_list.setVisible(bool(pkgs))
    view.upd_go.setVisible(bool(pkgs))


class UpdatesWindow(GlassDialog):
    def __init__(self, home):
        super().__init__(None)                               # szülő nélkül: a KWin önálló ablaknak vegye
        self.home = home
        self.setWindowFlags(Qt.WindowType.Window)
        self.setWindowTitle("Rendszerfrissítések • Kapocs")
        self.setMinimumSize(280, 200)
        self.resize(620, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        title = QLabel("Rendszerfrissítések")
        title.setObjectName("glassTitle")
        self.side = QLabel()
        head.addWidget(title, 1)
        head.addWidget(self.side)
        lay.addLayout(head)
        self.upd_status = QLabel()
        self.upd_status.setWordWrap(True)
        self.upd_status.setTextFormat(Qt.TextFormat.PlainText)
        lay.addWidget(self.upd_status)
        self.upd_list = QListWidget()
        self.upd_list.setIconSize(QSize(18, 18))
        self.upd_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        lay.addWidget(self.upd_list, 1)
        lay.addStretch(0)
        row = QHBoxLayout()
        self.upd_go = QPushButton("Frissítés terminálban")
        self.upd_go.clicked.connect(home.run_update)
        self.again = QPushButton("Újraellenőrzés")
        self.again.clicked.connect(home._recheck)
        self.shut = QPushButton("Bezárás")
        self.shut.clicked.connect(self.close)
        for button in (self.upd_go, self.again, self.shut):
            button.setAutoDefault(False)                     # az Enter ne indítson frissítést
        row.addWidget(self.upd_go)
        row.addWidget(self.again)
        row.addStretch(1)
        row.addWidget(self.shut)
        lay.addLayout(row)
        self.own_look(self.upd_go, self.again, self.shut)
        self.shade(title, self.side, self.upd_status)

    def sizeHint(self):
        return QSize(620, 560)

    def set_docked(self, docked):
        """Jobb oldalt a fül és a főablak kerete adja az ablak szélét; máshol marad a rendszer címsora."""
        frameless = bool(self.windowFlags() & Qt.WindowType.FramelessWindowHint)
        if frameless != docked:
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint, docked)

    def reject(self):                                        # Esc
        self.close()

    def closeEvent(self, event):
        event.accept()                                       # a QDialog itt a reject()-et hívná vissza

    def paintEvent(self, _event):
        p = QPainter(self)
        paint_backdrop(p, self.rect())
        p.end()
