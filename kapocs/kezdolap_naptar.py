"""Kezdőlap – a naptárkártya: havi nézet, emlékeztető-ablak, napnevek."""
from .idojaras import *  # noqa: F401,F403
from .naptar import *  # noqa: F401,F403
from .kdeconnect import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .lemezallapot import nvme_health, detail_text, GOOD, WARN, BAD  # noqa: F401

import pwd as _pwd
import html as _html
from PyQt6.QtCore import QRectF as _QRectF, QPointF as _QPointF
from PyQt6.QtWidgets import QGridLayout, QSizePolicy, QDateEdit, QTimeEdit, QComboBox, QPlainTextEdit
from PyQt6.QtCore import QDate as _QDate, QTime as _QTime
from datetime import date as _dt_date, timedelta as _dt_td
from .kezdolap_elemek import *  # noqa: F401,F403
from .nyelv import date_form, dated, day_short, tr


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
        sunday = QColor("#E06C75" if on_dark() else "#C0392B")
        f = self.font()
        f.setPixelSize(13 if compact else 14)
        f.setBold(True)
        p.setFont(f)
        p.setPen(txt)
        p.drawText(_QRectF(0, 0, self.width(), head), Qt.AlignmentFlag.AlignCenter,
                   dated("month", _dt_date(self.year, self.month, 1), f"{self.year}. {HU_MONTHS[self.month - 1]}"))
        ic_sz = 15 if compact else 17
        for i, ic in ((0, "chevron-left"), (1, "chevron-right")):
            pm = lucide_pixmap(ic, ic_sz, txt.name(), 2)
            if pm is not None:
                p.drawPixmap(int(6 if i == 0 else self.width() - ic_sz - 6),
                             int((head - ic_sz) / 2), pm)
        f.setPixelSize(10 if compact else 11)
        p.setFont(f)
        p.setPen(muted)
        p.drawText(_QRectF(0, head, cw, ch), Qt.AlignmentFlag.AlignCenter, tr("hét"))
        for i, n in enumerate(HU_WD_SHORT):
            p.setPen(sunday if i == 6 else muted)
            p.drawText(_QRectF((i + 1) * cw, head, cw, ch), Qt.AlignmentFlag.AlignCenter, day_short(i, n))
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


# E-mailes emlékeztető: (perc a kezdés előtt, felirat). Egész naposnál a nap éjfélkor kezdődik.
MAIL_TIMED = ((30, "30 perccel előtte"), (60, "1 órával előtte"), (120, "2 órával előtte"),
              (1440, "1 nappal előtte"), (2880, "2 nappal előtte"), (10080, "1 héttel előtte"))
MAIL_ALLDAY = ((360, "előző nap 18:00-kor"), (900, "előző nap 9:00-kor"), (2340, "2 nappal előtte 9:00-kor"),
               (9540, "1 héttel előtte 9:00-kor"))


class ReminderDialog(QDialog):
    """Új esemény vagy emlékeztető, illetve egy Google-esemény szerkesztése.

    google=True: választható, hogy a Google Naptárba kerüljön-e. event: a kitöltött adatok;
    edit=True: meglévő Google-eseményt módosít (a helye nem változtatható)."""
    def __init__(self, day, parent=None, google=False, event=None, edit=False, error=""):
        super().__init__(parent)
        self.setWindowTitle(f"{'Esemény szerkesztése' if edit else 'Új esemény' if google else 'Új emlékeztető'}"
                            f" – {APP_NAME}")
        self.edit = edit
        ev = event or {}
        self.event_id = ev.get("id") or uuid.uuid4().hex[:12]
        self.form = form = QFormLayout(self)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #C0392B;")
        form.addRow(self.error)
        self._error(error)
        self.title = QLineEdit(ev.get("title", ""))
        self.title.setPlaceholderText("pl. Gyógyszer kiváltása")
        form.addRow("Mi legyen?", self.title)
        self.target = QComboBox()
        if google:
            self.target.addItem("Google Naptár", "google")
        self.target.addItem("Csak a Kapocs", "local")
        form.addRow("Hova kerüljön:", self.target)
        form.setRowVisible(self.target, google and not edit)
        start = ev.get("start") or datetime(day.year, day.month, day.day, 9, 0)
        allday = bool(ev.get("allday"))
        end = event_end(ev) if ev.get("start") else start + _dt_td(hours=1)
        self.date = self._date_edit(start)
        form.addRow("Nap:", self.date)
        self.allday = QCheckBox("Egész napos (nincs pontos idő)")
        self.allday.setChecked(allday)
        form.addRow(self.allday)
        self.time = self._time_edit(_QTime(9, 0) if allday else _QTime(start.hour, start.minute))
        form.addRow("Időpont:", self.time)
        self.end_date = self._date_edit(end)
        form.addRow("Vége, nap:", self.end_date)
        self.end_time = self._time_edit(_QTime(10, 0) if allday else _QTime(end.hour, end.minute))
        form.addRow("Vége, időpont:", self.end_time)
        self.where = QLineEdit(ev.get("where", ""))
        form.addRow("Helyszín:", self.where)
        self.desc = QPlainTextEdit(ev.get("desc", ""))
        self.desc.setFixedHeight(64)
        self.desc.setTabChangesFocus(True)
        form.addRow("Megjegyzés:", self.desc)
        self._mail_before = list(ev.get("mail") or [])
        self.mail = QComboBox()
        self.mail.setToolTip("A Google küldi a saját Google-címedre, akkor is, ha ez a gép ki van kapcsolva.")
        self._fill_mail(self._mail_before[0] if self._mail_before else 0)
        form.addRow("E-mail nekem:", self.mail)
        self._length = self._span()
        self.date.dateChanged.connect(self._start_moved)
        self.time.timeChanged.connect(self._start_moved)
        self.end_date.dateChanged.connect(self._end_moved)
        self.end_time.timeChanged.connect(self._end_moved)
        self.allday.toggled.connect(self._mail_kind)
        self.allday.toggled.connect(self._show_rows)
        self.target.currentIndexChanged.connect(self._show_rows)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Mentés")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self._show_rows()
        self.title.setFocus()

    @staticmethod
    def _date_edit(d):
        w = QDateEdit(_QDate(d.year, d.month, d.day))
        w.setCalendarPopup(True)
        w.setDisplayFormat(date_form("field", "yyyy. MM. dd."))
        return w

    @staticmethod
    def _time_edit(t):
        w = QTimeEdit(t)
        w.setDisplayFormat("HH:mm")
        return w

    @staticmethod
    def _moment(d, t):
        q, t = d.date(), t.time()
        return datetime(q.year(), q.month(), q.day(), t.hour(), t.minute())

    def _fill_mail(self, minutes):
        choices = list(MAIL_ALLDAY if self.allday.isChecked() else MAIL_TIMED)
        if minutes and minutes not in [m for m, _ in choices]:          # a Google oldalán megadott egyéni idő
            choices.append((minutes, f"{minutes} perccel előtte"))
        self.mail.clear()
        for value, text in [(0, "Nem kell")] + choices:
            self.mail.addItem(text, value)
        self.mail.setCurrentIndex(self.mail.findData(minutes))

    def _mail_kind(self, allday):
        """Egész napos és időpontos esemény között váltva a választás marad, a hozzá illő idővel."""
        self._fill_mail((900 if allday else 1440) if self.mail.currentData() else 0)

    def _mail_list(self):
        chosen, before = self.mail.currentData(), self._mail_before
        if chosen == (before[0] if before else 0):
            return list(before)                        # nem nyúlt hozzá: a többi e-mailes idő is marad
        return [chosen] if chosen else []

    def to_google(self):
        return self.edit or self.target.currentData() == "google"

    def _show_rows(self, *_):
        google, timed = self.to_google(), not self.allday.isChecked()
        self.time.setEnabled(timed)
        for w, on in ((self.end_date, google), (self.end_time, google and timed), (self.where, google),
                      (self.desc, google), (self.mail, google)):
            self.form.setRowVisible(w, on)
        self._fit()

    def _span(self):
        return self._moment(self.end_date, self.end_time) - self._moment(self.date, self.time)

    def _start_moved(self, *_):
        """A kezdéssel a vége is elmozdul, az esemény hossza megmarad."""
        end = self._moment(self.date, self.time) + self._length
        for w in (self.end_date, self.end_time):
            w.blockSignals(True)
        self.end_date.setDate(_QDate(end.year, end.month, end.day))
        self.end_time.setTime(_QTime(end.hour, end.minute))
        for w in (self.end_date, self.end_time):
            w.blockSignals(False)

    def _end_moved(self, *_):
        self._length = max(self._span(), _dt_td(0))

    def _error(self, text):
        self.error.setText(text)
        self.form.setRowVisible(self.error, bool(text))
        self._fit()

    def _fit(self):
        """A rejtett sorok helye ne maradjon üresen."""
        self.form.invalidate()
        self.form.activate()
        self.resize(max(self.width(), 460) if self.isVisible() else 460, self.form.sizeHint().height())

    def _save(self):
        if not self.title.text().strip():
            self._error("Írd be, mi legyen az esemény.")
            return
        if self.to_google():
            bad = (self.end_date.date() < self.date.date() if self.allday.isChecked()
                   else self._span() <= _dt_td(0))
            if bad:
                self._error("Az esemény vége nem lehet a kezdése előtt.")
                return
        self.accept()

    def event_data(self):
        allday = self.allday.isChecked()
        start, end = self._moment(self.date, self.time), self._moment(self.end_date, self.end_time)
        if allday:
            start, end = start.date(), end.date()
        data = dict(start=start, allday=allday, title=self.title.text().strip(), id=self.event_id, src="local")
        if self.to_google():
            data.update(src="google", end=end.isoformat(), where=self.where.text().strip(),
                        desc=self.desc.toPlainText().strip(), mail=self._mail_list())
        return data


def day_label(d) -> str:
    today = _dt_date.today()
    if d == today:
        return "Ma"
    if d == today + _dt_td(days=1):
        return "Holnap"
    return dated("day", d, f"{HU_DAYS[d.weekday()].capitalize()}, {HU_MONTHS[d.month - 1][:3]}. {d.day}.")


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
