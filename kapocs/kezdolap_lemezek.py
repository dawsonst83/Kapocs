"""Kezdőlap – meghajtókártyák (foglaltság, hőfok, egészség) és a háttérszálak jelzői."""
import html
from .idojaras import *  # noqa: F401,F403
from .naptar import *  # noqa: F401,F403
from .kdeconnect import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .lemezallapot import nvme_health, detail_text, GOOD, WARN, BAD  # noqa: F401

import pwd as _pwd
import html as _html
from PyQt6.QtCore import QRectF as _QRectF, QPointF as _QPointF
from PyQt6.QtWidgets import QGridLayout, QSizePolicy, QDateEdit, QTimeEdit
from PyQt6.QtCore import QDate as _QDate, QTime as _QTime
from datetime import date as _dt_date, timedelta as _dt_td
from .kezdolap_elemek import *  # noqa: F401,F403


class DiskCard(HCard):
    has_chart = True                     # a gyűrű a kártya szerkesztésekor kikapcsolható
    has_mini = True                      # kis, lebegő mérőként is kitehető

    def __init__(self, page, drive, parent=None):
        super().__init__(parent=parent)
        self.page, self.drive = page, drive
        self.dev = None if drive.network else drive_device(drive.path)
        row = QHBoxLayout()
        row.setSpacing(14)
        self.donut = Donut(drive_color(drive.key))
        row.addWidget(self.donut)
        col = QVBoxLayout()
        col.setSpacing(2)
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(drive_icon_for(drive).pixmap(22, 22))
        head.addWidget(icon)
        self.name = QLabel(f"<b>{html.escape(drive.label)}</b>")
        head.addWidget(self.name, 1)
        self.removable = is_removable(drive.path, self.dev)
        if self.removable:
            b = QToolButton()
            b.setIcon(lucide_icon("eject", "#5D6166"))
            b.setToolTip("Leválasztás és leállítás")
            b.setAutoRaise(True)
            b.clicked.connect(self.eject)
            head.addWidget(b)
        col.addLayout(head)
        self.model = QLabel(f"Hálózati meghajtó · {drive.network}" if drive.network
                            else drive_model(self.dev) or drive.path)
        self.model.setProperty("muted", True)
        col.addWidget(self.model)
        self.free = QLabel()
        col.addWidget(self.free)
        self.temp = QLabel()
        self.temp.setProperty("muted", True)
        col.addWidget(self.temp)
        self.health = QLabel()
        self.health.hide()
        col.addWidget(self.health)
        row.addLayout(col, 1)
        self.lay.addLayout(row)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{drive.path}\nKattints a megnyitáshoz a fájlkezelőben.\n"
                        "Jobb klikk: mi foglalja a helyet?")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

    def _menu(self, pos):
        m = QMenu(self)
        if self.drive.usable:
            from .virusvizsgalat import add_action
            add_action(m, self.page.ctrl, [self.drive.path], "Meghajtó vírusvizsgálata")
            m.addAction("Megnyitás a fájlkezelőben", lambda: self.page.open_drive(self.drive))
            window = self.page.ctrl.window
            last = window.add_last_folder(m, self.drive)
            last.triggered.connect(lambda: window.open_any_drive(self.drive, last.data()))
            m.addAction(lucide_icon("hard-drive", "#5D6166"), "Mi foglalja a helyet?", self.usage)
        else:
            m.addAction("Újracsatolás", lambda: self.page.ctrl.window.reconnect_drive(self.drive))
        m.exec(self.mapToGlobal(pos))

    def usage(self):
        from .helyfoglalas import UsageDialog
        UsageDialog(self.drive.path, self.page.ctrl, self.window()).show()

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(e)
        if not self.drive.usable:
            self.page.ctrl.window.reconnect_drive(self.drive)
            return
        self.page.open_drive(self.drive)

    def refresh(self, temps):
        if not self.drive.usable:                       # kikapcsolt NAS: nem kérdezzük (elakadna)
            self.donut.set(0, "#9AA0A6")
            self.free.setText("⚠ Nem elérhető" if not self.drive.online else "⚠ Nincs csatolva")
            self.free.setStyleSheet("color: #DC2626;")
            self.temp.setText("Kattints az újracsatoláshoz")
            self.health.hide()
            self.setToolTip(f"{self.drive.path}\nA NAS ({self.drive.network}) most nem érhető el.")
            self.pct, self.free_frac, self.temp_c = 0, 1, None
            return
        self.free.setStyleSheet("")
        try:
            st = os.statvfs(self.drive.path)
        except OSError:
            return
        total, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
        used = max(0, total - free)
        pct = 100.0 * used / total if total else 0
        self.donut.set(pct, "#E67E22" if pct >= 90 else drive_color(self.drive.key))
        self.free.setText(f"{human_size(free)} szabad / {human_size(total)}")
        m = re.search(r"(nvme\d+)", self.dev or "")
        t = temps.get(m.group(1)) if m else None
        kind = "NVMe" if m else ("USB / külső" if self.removable else "")
        self.temp.setText(" · ".join(x for x in (kind, f"{t[0]:.0f} °C" if t else "") if x))
        info = self.page.health.get(m.group(1)) if m else None
        if info and info.get("level") in (GOOD, WARN, BAD):
            mark, color = {GOOD: ("✓", "#1E8449"), WARN: ("⚠", "#D97706"), BAD: ("✖", "#DC2626")}[info["level"]]
            self.health.setText(f"{mark} {info['short']}")
            self.health.setStyleSheet(f"color: {color};")
            self.health.setToolTip(detail_text(info))
            self.health.show()
        else:
            self.health.hide()
        self.pct, self.free_frac, self.temp_c = pct, (free / total if total else 1), (t[0] if t else None)

    def eject(self):
        if not self.dev:
            return
        self.page.ctrl.window.external_volumes.stop(self.dev, self.drive.label)      # az eredményről értesítés jön


class _HealthBridge(QObject):
    done = pyqtSignal(object)

    def emit(self, data):
        try:
            self.done.emit(data)
        except RuntimeError:
            pass


class _UpdBridge(QObject):
    done = pyqtSignal(object, str)

    def emit(self, pkgs, err):
        try:
            self.done.emit(pkgs, err)
        except RuntimeError:
            pass


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
