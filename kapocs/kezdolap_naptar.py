"""Kezdőlap – a naptárkártya: havi nézet, emlékeztető-ablak, napnevek."""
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


HU_MONTHS_CAP = [m.capitalize() for m in HU_MONTHS]
HU_WD_SHORT = ("H", "K", "Sze", "Cs", "P", "Szo", "V")


class MonthView(QWidget):
    """Havi naptár: balra a hét száma, a mai nap kiemelve, eseményes napok alatt pötty."""
    day_selected = pyqtSignal(object)
    day_double = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        today = _dt_date.today()
        self.year, self.month, self.selected = today.year, today.month, today
        self.marks = {}                     # dátum -> (google?, saját?)
        self.setMinimumSize(250, 165)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)

    def set_marks(self, marks):
        self.marks = marks
        self.update()

    def shift(self, delta):
        m = self.month - 1 + delta
        self.year, self.month = self.year + m // 12, m % 12 + 1
        self.update()

    def go_today(self):
        t = _dt_date.today()
        self.year, self.month, self.selected = t.year, t.month, t
        self.update()
        self.day_selected.emit(t)

    def _grid(self):
        w, h = self.width(), self.height()
        head = 24 if h < 210 else 28
        cols, rows = 8, 7                   # hét-oszlop + 7 nap; fejléc + 6 sor
        cw = w / cols
        ch = (h - head) / rows
        return head, cw, ch

    def _first(self):
        first = _dt_date(self.year, self.month, 1)
        return first - _dt_td(days=first.weekday())

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        head, cw, ch = self._grid()
        compact = ch < 24
        pal = self.palette()
        txt, muted = pal.text().color(), pal.placeholderText().color()
        accent = QColor("#3D8BD9")
        sunday = QColor("#E06C75" if is_dark() else "#C0392B")
        f = self.font()
        f.setPixelSize(13 if compact else 14)
        f.setBold(True)
        p.setFont(f)
        p.setPen(txt)
        p.drawText(_QRectF(0, 0, self.width(), head), Qt.AlignmentFlag.AlignCenter,
                   f"{self.year}. {HU_MONTHS[self.month - 1]}")
        ic_sz = 15 if compact else 17
        for i, ic in ((0, "chevron-left"), (1, "chevron-right")):
            pm = lucide_pixmap(ic, ic_sz, txt.name(), 2)
            if pm is not None:
                p.drawPixmap(int(6 if i == 0 else self.width() - ic_sz - 6),
                             int((head - ic_sz) / 2), pm)
        f.setPixelSize(10 if compact else 11)
        p.setFont(f)
        p.setPen(muted)
        p.drawText(_QRectF(0, head, cw, ch), Qt.AlignmentFlag.AlignCenter, "hét")
        for i, n in enumerate(HU_WD_SHORT):
            p.setPen(sunday if i == 6 else muted)
            p.drawText(_QRectF((i + 1) * cw, head, cw, ch), Qt.AlignmentFlag.AlignCenter, n)
        today = _dt_date.today()
        d = self._first()
        for r in range(6):
            y = head + (r + 1) * ch
            f.setBold(False)
            f.setPixelSize(10 if compact else 11)
            p.setFont(f)
            p.setPen(muted)
            p.drawText(_QRectF(0, y, cw, ch), Qt.AlignmentFlag.AlignCenter, str(d.isocalendar()[1]))
            for c in range(7):
                x = (c + 1) * cw
                cell = _QRectF(x, y, cw, ch)
                rad = min(cw, ch) * (0.45 if compact else 0.42)
                center = cell.center()
                other = d.month != self.month
                if d == today:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(accent)
                    p.drawEllipse(center, rad, rad)
                elif d == self.selected:
                    p.setPen(QPen(accent, 1.5))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(center, rad, rad)
                f.setPixelSize(11 if compact else 13)
                f.setBold(d == today)
                p.setFont(f)
                col = QColor("white") if d == today else (sunday if c == 6 else txt)
                if other and d != today:
                    col = QColor(col)
                    col.setAlpha(90)
                p.setPen(col)
                p.drawText(cell, Qt.AlignmentFlag.AlignCenter, str(d.day))
                mk = self.marks.get(d)
                if mk:
                    dots = [QColor("#3D8BD9") for _ in range(1 if mk[0] else 0)] + \
                           [QColor("#E67E22") for _ in range(1 if mk[1] else 0)]
                    if d == today:
                        dots = [QColor("white")] * len(dots)
                    dot_r = 1.8 if compact else 2.2
                    for k, dc in enumerate(dots):
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(dc)
                        dx = (k - (len(dots) - 1) / 2) * (5 if compact else 6)
                        p.drawEllipse(_QPointF(center.x() + dx, center.y() + rad * 0.74), dot_r, dot_r)
                d += _dt_td(days=1)
        p.end()

    def _date_at(self, pos):
        head, cw, ch = self._grid()
        if pos.y() < head:
            return "prev" if pos.x() < 40 else ("next" if pos.x() > self.width() - 40 else "today")
        r = int((pos.y() - head) // ch) - 1
        c = int(pos.x() // cw) - 1
        if r < 0 or not (0 <= c < 7) or r > 5:
            return None
        return self._first() + _dt_td(days=r * 7 + c)

    def mousePressEvent(self, e):
        d = self._date_at(e.position())
        if d == "prev":
            self.shift(-1)
        elif d == "next":
            self.shift(1)
        elif d == "today":
            self.go_today()
        elif d is not None:
            self.selected = d
            if d.month != self.month:
                self.year, self.month = d.year, d.month
            self.update()
            self.day_selected.emit(d)

    def mouseDoubleClickEvent(self, e):
        d = self._date_at(e.position())
        if isinstance(d, _dt_date):
            self.day_double.emit(d)

    def wheelEvent(self, e):
        self.shift(-1 if e.angleDelta().y() > 0 else 1)


class ReminderDialog(QDialog):
    """Új saját emlékeztető (csak a Kapocsban; a Google Naptárba nem kerül át)."""
    def __init__(self, day, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Új emlékeztető – {APP_NAME}")
        form = QFormLayout(self)
        self.title = QLineEdit()
        self.title.setPlaceholderText("pl. Gyógyszer kiváltása")
        form.addRow("Mi legyen?", self.title)
        self.date = QDateEdit(_QDate(day.year, day.month, day.day))
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy. MM. dd.")
        form.addRow("Nap:", self.date)
        self.allday = QCheckBox("Egész napos (nincs pontos idő)")
        form.addRow(self.allday)
        self.time = QTimeEdit(_QTime(9, 0))
        self.time.setDisplayFormat("HH:mm")
        form.addRow("Időpont:", self.time)
        self.allday.toggled.connect(lambda on: self.time.setEnabled(not on))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Mentés")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        bb.accepted.connect(lambda: self.title.text().strip() and self.accept())
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def event_data(self):
        q = self.date.date()
        d = _dt_date(q.year(), q.month(), q.day())
        if self.allday.isChecked():
            start = d
        else:
            t = self.time.time()
            start = datetime(d.year, d.month, d.day, t.hour(), t.minute())
        return dict(start=start, allday=self.allday.isChecked(), title=self.title.text().strip(),
                    id=uuid.uuid4().hex[:12], src="local")


def day_label(d) -> str:
    today = _dt_date.today()
    if d == today:
        return "Ma"
    if d == today + _dt_td(days=1):
        return "Holnap"
    return f"{HU_DAYS[d.weekday()].capitalize()}, {HU_MONTHS[d.month - 1][:3]}. {d.day}."


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
