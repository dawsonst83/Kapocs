"""Kezdőlap – építőelemek: stílus, kártyakeret, grafikonok, akkujelzők, eszközgombok."""
from .idojaras import *  # noqa: F401,F403
from .naptar import *  # noqa: F401,F403
from .kdeconnect import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .lemezallapot import nvme_health, detail_text, GOOD, WARN, BAD  # noqa: F401
from .kuldes_valaszto import pick
from .nyelv import tr

import pwd as _pwd
import html as _html
from PyQt6.QtCore import QRectF as _QRectF, QPointF as _QPointF
from PyQt6.QtWidgets import QGridLayout, QSizePolicy, QDateEdit, QTimeEdit, QToolTip
from PyQt6.QtCore import QDate as _QDate, QTime as _QTime
from datetime import date as _dt_date, timedelta as _dt_td
from PyQt6.QtCore import QEvent  # noqa: E402

HU_DAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")
HU_MONTHS = ("január", "február", "március", "április", "május", "június", "július",
             "augusztus", "szeptember", "október", "november", "december")
HISTORY_LEN = 60                     # ennyi mérés látszik a grafikonokon (2 mp-enként = 2 perc)
MUTED = "color: #50565E;"          # (régi; a színeket már a home_style adja)


def user_first_name() -> str:
    try:
        gecos = _pwd.getpwuid(os.getuid()).pw_gecos.split(",")[0].strip()
        if gecos:
            return gecos.split()[0]
    except (KeyError, IndexError):
        pass
    return os.environ.get("USER", "")


def greeting(hour: int) -> str:
    return ("Jó reggelt" if 5 <= hour < 10 else "Szép napot" if hour < 18 and hour >= 10
            else "Jó estét" if 18 <= hour < 23 else "Jó éjszakát")


def home_style(glass: bool, dark: bool = None, theme="", inner=False) -> str:
    """A Kezdőlap teljes színezése egy helyen (világos / sötét, üveg / sima).
    inner: az oldal kártyái egy közös üveglapon vannak, ne kapjanak még egy réteg színt."""
    own = dark is None
    if dark is None:
        dark = on_dark()
    if dark:
        bg = glass_css(28, 33, 40, 175, True) if glass else "palette(base)"
        border = "rgba(255,255,255,40)"
        muted, blue, green, pink, warn = "#AEB6C0", "#6CB8F0", "#5FD38D", "#F27BB8", "#F0A060"
        amber, red = "#F0C05A", "#F07070"
        if glass and (glass_shade() < 50 or glass_clear() > 30):      # világosabb, átlátszóbb üvegen erősebb feliratok
            muted, blue, green, pink, warn = "#D3DAE2", "#A5D8FB", "#98EDB8", "#FBB2DA", "#FFC594"
            amber, red = "#FFDD8F", "#FFB0B0"
    else:
        bg = glass_css(255, 255, 255, 150, False) if glass else "palette(base)"
        border = "rgba(255,255,255,200)" if glass else "rgba(0,0,0,30)"
        muted, blue, green, pink, warn = "#50565E", "#1D6FA5", "#1E8449", "#B03A7A", "#C0571F"
        amber, red = "#B7791F", "#C0392B"
        if glass and (glass_shade() > 50 or glass_clear() > 30):      # sötétebb, átlátszóbb üvegen erősebb feliratok
            muted, blue, green, pink, warn = "#343A42", "#12496F", "#14592F", "#7D2353", "#7F3711"
            amber, red = "#74490B", "#8C231A"
    light_ink = glass and not dark and QColor(page_text("#000000")).lightness() > 128
    if light_ink:                                        # világos témában is világos betű: a kiemelések is azok
        blue, green, pink, warn, amber, red = "#A5D8FB", "#98EDB8", "#FBB2DA", "#FFC594", "#FFDD8F", "#FFB0B0"
    accents = GLASS_ACCENTS.get(theme) if glass else None
    if accents:
        ink, lit = accents
        if dark:
            bg = glass_css(25, 27, 42, 188, True)
            border = "rgba(255,255,255,76)"
            blue = lit
        else:
            bg = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 " + glass_css(255, 255, 255, 205, False)
                  + ", stop:1 " + glass_css(255, 255, 255, 113, False) + ")")
            border = "rgba(255,255,255,220)"
            blue = lit if light_ink else ink
    if glass and dark and glass_clear():                  # kitöltés nélkül a keret jelzi a kártya szélét
        border = f"rgba(255,255,255,{76 + round(glass_clear() * 0.6)})"
    if glass and theme == "Prizma":
        # A háttér színei átderengenek a hideg, félig áttetsző felületen.
        top = glass_css(75, 84, 112, 82, True) if dark else glass_css(255,255,255,175,False)
        bottom = glass_css(32, 43, 62, 105, True) if dark else glass_css(250,253,255,93,False)
        bg = f"qlineargradient(x1:0,y1:0,x2:0.7,y2:1,stop:0 {top},stop:1 {bottom})"
        border = "rgba(240,245,255,66)" if dark else "rgba(255,255,255,224)"
        muted = "#d4dceb" if dark else "#35415d"
    crystal_now = glass and own and crystal()["strength"] > 0
    if crystal_now:                                      # a csillogó peremet a kártya rajzolja (paint_glass_rim)
        border = "rgba(255,255,255,0)"
        if crystal()["light"]:
            c = crystal_fill(None)
            bg = "transparent" if inner and crystal()["framed"] else f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"
    muted = page_text(muted, 200) if glass else muted
    if glass and icon_style() == "glass" and (dark or light_ink):      # a csillanó peremet a kártya rajzolja
        border = "rgba(255,255,255,0)"
    if glass and page_pane():                            # ugyanaz az üveg, mint a másolásnál
        bg, border = pane_css(), "rgba(255,255,255,150)"
        muted = page_text(muted, 225)
        blue = green = pink = page_text(blue)
    if glass and own and desktop_prism():
        bg = "transparent" if inner and crystal()["framed"] else prism_css()
        border = "rgba(255,255,255,70)" if dark else "rgba(255,255,255,215)"
        muted = "#d6deef" if dark else "#374466"
        blue, green, pink = ("#75ebff", "#8ff9ca", "#ffc2eb") if dark else ("#00517a", "#075c4f", "#86275a")
    if glass and bg != "transparent":
        import re
        from .felulet import alpha
        bg = re.sub(r"(rgba\([^)]*,\s*)(\d+)(\))",
                    lambda m: m[1] + str(alpha("cards", int(m[2]))) + m[3], bg)
    return (f"QFrame#hcard {{ background: {bg}; border: 1px solid {border}; border-radius: 14px; }}"
            "QFrame#hcard QLabel { background: transparent; }"
            f"QFrame#pchip {{ background: {bg}; border: 1px solid {border}; border-radius: 12px; }}"
            "QFrame#pchip QLabel { background: transparent; }"
            f'QLabel[muted="true"] {{ color: {muted}; }}'
            f'QLabel[big="blue"] {{ color: {blue}; }} QLabel[big="green"] {{ color: {green}; }}'
            f'QLabel[big="pink"] {{ color: {pink}; }}'
            f'QLabel[big="amber"] {{ color: {amber}; }} QLabel[big="red"] {{ color: {red}; }}'
            f'QLabel[warn="true"] {{ color: {red}; font-weight: 600; }}'
            f"QPushButton#upd {{ border: 0; padding: 0; text-align: left; color: {muted}; background: transparent; }}"
            f'QPushButton#upd[warn="true"] {{ color: {warn}; }}'
            "QPushButton#upd:hover { text-decoration: underline; }")


class HCard(QFrame):
    def __init__(self, title: str = None, icon: str = None, parent=None, *, title_label=QLabel):
        super().__init__(parent)
        self.setObjectName("hcard")
        self._icon_name, self._icon_lbl, self._icon_dark = icon, None, None
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 14, 16, 14)
        self.lay.setSpacing(4)
        if title:
            head = QHBoxLayout()
            head.setSpacing(8)
            if icon:
                self._icon_lbl = QLabel()
                head.addWidget(self._icon_lbl)
                self._update_icon()
            self.title = title_label(f"<b>{title}</b>")
            head.addWidget(self.title, 1)
            self.side = QLabel()
            self.side.setProperty("muted", True)
            head.addWidget(self.side)
            self.lay.addLayout(head)


    def _update_icon(self):
        """A fejléc ikonja: sötét módban világosabb (különben alig látszik), témaváltáskor újraszínez."""
        if self._icon_lbl is None or not self._icon_name or self._icon_dark == (on_dark(), page_icon("")):
            return
        self._icon_dark = (on_dark(), page_icon(""))
        pm = lucide_pixmap(self._icon_name, 18, page_icon("#C9D3DA" if on_dark() else "#5D6166"), 2)
        if pm is not None:
            self._icon_lbl.setPixmap(pm)

    inner = False                        # egy másik üveglapon belül van: csak a perem csillog

    def paintEvent(self, e):
        super().paintEvent(e)
        paint_glass_rim(self, inner=self.inner and crystal()["framed"])

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            self._update_icon()


class ClickCard(HCard):
    """Kártya, amelynek az üres részére és a felirataira is lehet kattintani."""
    clicked = pyqtSignal()

    def __init__(self, *args):
        super().__init__(*args)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()


class GlassFrame(QFrame):
    """Üveglap keret (stíluslapos háttérrel), amelyen világos témában a csillogó perem is látszik."""
    def paintEvent(self, e):
        super().paintEvent(e)
        if self.styleSheet():                        # a Kezdőlap körül nincs keret
            paint_crystal(self, self.glass_rect())

    def glass_rect(self):
        return None


WIFI_COLOR = "#0FA3A3"               # wifin (telefonnal, közeli géppel) zajló átvitelek ikonja: türkiz

BATTERY_COLORS = {"green": "#2EAA5E", "amber": "#E0A030", "red": "#D9453A"}
_LOW_WARNED = set()          # melyik eszközre szóltunk már, hogy lemerülőben van


class PhoneStatus(QWidget):
    """A KDE Connect-eszköz állapota: akku (színes szint, töltés, figyelmeztetés),
    mobilhálózat és térerő, a legutóbbi értesítések (✕-szel eltüntethetők).
    A Kezdőlapon és a Telefon oldalon is ez látszik."""

    def __init__(self, kdc, max_notes=5, notify=None, parent=None):
        super().__init__(parent)
        self.kdc, self.max_notes, self.notify = kdc, max_notes, notify
        self.did, self.note_sig = None, None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        top = QHBoxLayout()
        self.big = big_label("green")
        top.addWidget(self.big)
        self.charging = QLabel()
        self.charging.setProperty("muted", True)
        top.addWidget(self.charging, 0, Qt.AlignmentFlag.AlignBottom)
        top.addStretch(1)
        lay.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        lay.addWidget(self.bar)
        self.warn = QLabel("⚠ Lemerülőben – tedd töltőre!")
        self.warn.setProperty("warn", True)
        self.warn.hide()
        lay.addWidget(self.warn)
        self.net = QLabel()
        self.net.setProperty("muted", True)
        lay.addWidget(self.net)
        self.notes_head = QLabel()
        self.notes_head.setProperty("muted", True)
        lay.addWidget(self.notes_head)
        self.notes_box = QVBoxLayout()
        self.notes_box.setSpacing(2)
        lay.addLayout(self.notes_box)

    def set(self, d):
        self.did = d["id"]
        ch = d.get("charge")
        has = isinstance(ch, int) and ch >= 0
        level = battery_level(ch)
        self.big.setText(f"{ch}%" if has else "Csatlakozva")
        if self.big.property("big") != level:
            self.big.setProperty("big", level)
            self.big.style().unpolish(self.big)
            self.big.style().polish(self.big)
        self.charging.setText("⚡ tölt" if d.get("charging") else ("" if not has else "nem tölt"))
        self.bar.setVisible(has)
        self.bar.setValue(ch if has else 0)
        self.bar.setStyleSheet(
            "QProgressBar { border: 0; border-radius: 3px; background: rgba(127,127,127,55); }"
            f"QProgressBar::chunk {{ border-radius: 3px; background: {BATTERY_COLORS[level]}; }}")
        low = has and ch <= 15 and not d.get("charging")
        self.warn.setVisible(low)
        if low and self.did not in _LOW_WARNED:
            _LOW_WARNED.add(self.did)
            if self.notify:
                self.notify(f"{d.get('name', 'Telefon')}: {ch}%", "Lemerülőben az akku – tedd töltőre!")
        elif has and (ch > 20 or d.get("charging")):
            _LOW_WARNED.discard(self.did)
        net = network_text(d)
        self.net.setText("📶 " + net if net else "")
        self.net.setVisible(bool(net))
        self._set_notes(d)

    def _set_notes(self, d):
        notes = (d.get("notes") or [])[: self.max_notes]
        n = d.get("notifications")
        sig = (n, [(x["id"], x["title"], x["text"], x.get("reply", "")) for x in notes])
        if sig == self.note_sig:
            return
        self.note_sig = sig
        self.notes_head.setText("" if n is None else
                                (f"🔔 {n} értesítés" if n else "nincs értesítés"))
        self.notes_head.setVisible(n is not None)
        while self.notes_box.count():
            it = self.notes_box.takeAt(0)
            if it.layout():
                while it.layout().count():
                    w = it.layout().takeAt(0).widget()
                    if w:
                        w.deleteLater()
            elif it.widget():
                it.widget().deleteLater()
        for x in notes:
            row = QHBoxLayout()
            row.setSpacing(4)
            lbl = QLabel()
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            body = " – ".join(t for t in (x["title"], x["text"]) if t)
            full = f"{x['app']}: {body}" if x["app"] else body
            lbl.setText(full)
            lbl.setToolTip(full)
            lbl.setMinimumWidth(40)
            lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            row.addWidget(lbl, 1)
            if x.get("reply"):                      # az app engedi a választ (SMS, Viber, Signal…)
                r = QToolButton()
                r.setText("↩ Válasz")
                r.setAutoRaise(True)
                r.setToolTip("Válasz innen a gépről")
                r.clicked.connect(lambda _=False, x=x: self._reply(x))
                row.addWidget(r)
            if x["dismissable"]:
                b = QToolButton()
                b.setText("✕")
                b.setAutoRaise(True)
                b.setToolTip("Eltüntetés a telefonon")
                b.clicked.connect(lambda _=False, nid=x["id"]: self._dismiss(nid))
                row.addWidget(b)
            self.notes_box.addLayout(row)

    def _reply(self, x):
        if not self.did:
            return
        who = x["title"] or x["app"] or "értesítés"
        msg = str(x["text"] or "")
        preview = msg[:240] + ("…" if len(msg) > 240 else "")          # egy hosszú levél ne nyújtsa szét
        text, ok = QInputDialog.getText(self.window(), "Válasz", f"Válasz – {x['app']}: {who}\n\n{preview}")
        if not ok or not text.strip():
            return
        if not self.kdc.reply(self.did, x["reply"], text.strip()):
            QMessageBox.warning(self.window(), APP_NAME, "Nem sikerült elküldeni a választ. "
                                "Lehet, hogy a telefon közben elérhetetlenné vált.")

    def _dismiss(self, nid):
        if self.did:
            self.kdc.dismiss(self.did, nid)
            self.note_sig = None


class PeriphChip(QFrame):
    """Egy külső eszköz (egér, billentyűzet, fejhallgató…) vagy a laptop saját akkuja a Kezdőlap felső sorában:
    ikon, név, százalék (színes) és kis akkucsík."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pchip")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 6, 12, 6)
        h.setSpacing(8)
        self.icon = QLabel()
        h.addWidget(self.icon)
        v = QVBoxLayout()
        v.setSpacing(3)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.text)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(5)
        self.bar.setMinimumWidth(70)
        v.addWidget(self.bar)
        h.addLayout(v)
        self.kind = None
        self.compact = False

    def set(self, d, compact=False):
        if (d["kind"], on_dark()) != self.kind:       # témaváltáskor is újraszínez
            self.kind = (d["kind"], on_dark())
            pm = lucide_pixmap(d["kind"], 20, "#C9D3DA" if on_dark() else "#3B4350", 2)
            if pm is not None:
                self.icon.setPixmap(pm)
        pct = d["pct"]
        col = BATTERY_COLORS[battery_level(pct)]
        extra = " ⚡" if d.get("charging") else ""
        full = str(d["name"])
        short = full if len(full) <= 18 else full[:17].rstrip() + "…"   # a felső sor ne nyúljon szét
        name = "" if compact else f"<b>{_html.escape(short)}</b>&nbsp; "
        self.text.setText(f"{name}<span style='color:{col}'><b>{pct}%</b></span>{extra}")
        self.bar.setValue(pct)
        if compact != self.compact:
            self.compact = compact
            self.bar.setMinimumWidth(30 if compact else 70)
            self.bar.setMaximumWidth(30 if compact else 16777215)
            self.layout().setContentsMargins(*((8, 5, 8, 5) if compact else (10, 6, 12, 6)))
        self.bar.setStyleSheet(
            "QProgressBar { border: 0; border-radius: 2px; background: rgba(127,127,127,55); }"
            f"QProgressBar::chunk {{ border-radius: 2px; background: {col}; }}")
        self.setToolTip(f"{d['name']}: {pct}%" + (" – tölt" if d.get("charging") else
                                                  tr(" – hálózatról megy, most nem tölt") if d.get("plugged") else
                                                  tr(" – most nem válaszol (alhat), ez a legutóbb mért érték") if d.get("asleep") else ""))


FANCY_CHARTS = [True]                # térbeli gyűrű és lágy grafikon (Beállítások → Kezdőlap)
VIVID_MAIN = "#12B5C4"               # élénk türkiz: a grafikonok fő sorozata
VIVID_ALT = "#FFB21E"                # sárga-narancs: a második sorozat (pl. feltöltés)
RING_FROM, RING_TO = "#FF5A00", "#FFD000"        # a foglalt rész: narancs → sárga
RING_WARN_FROM, RING_WARN_TO = "#E5242B", "#FF8A00"   # majdnem tele (≥ 90%): piros → narancs
RING_EXTRA = ("#FFE3A1", "#C9A55A", "#D9B45F", "#8A6E2E")  # második rész (memória: gyorsítótár):
                                                          # teteje / oldala világosban, sötétben


def set_fancy_charts(on: bool):
    FANCY_CHARTS[0] = bool(on)


def smooth_path(pts):
    """Lágy görbe a pontokon át (Catmull–Rom → Bézier), a csúcsokat nem lövi túl."""
    from PyQt6.QtGui import QPainterPath
    path = QPainterPath(pts[0])
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else p2
        c1 = _QPointF(p1.x() + (p2.x() - p0.x()) / 6, p1.y() + (p2.y() - p0.y()) / 6)
        c2 = _QPointF(p2.x() - (p3.x() - p1.x()) / 6, p2.y() - (p3.y() - p1.y()) / 6)
        lo, hi = min(p1.y(), p2.y()), max(p1.y(), p2.y())      # ne lógjon túl a két pont között
        c1.setY(max(lo, min(hi, c1.y())))
        c2.setY(max(lo, min(hi, c2.y())))
        path.cubicTo(c1, c2, p2)
    return path


class Sparkline(QWidget):
    """Kis vonalgrafikon kitöltéssel; az értékek 0..max között. Lágy stílusban: hullámos vonal,
    lefelé halványuló kitöltés, ragyogás, a csúcsnál és a mostani értéknél buborék. Opcionálisan
    egy második sorozat (pl. a hálózat feltöltése) ugyanazon a skálán."""
    def __init__(self, color: str, parent=None, fmt=None, color2: str = None):
        super().__init__(parent)
        self.color = QColor(color)
        self.color2 = QColor(color2) if color2 else None
        self.values = deque(maxlen=HISTORY_LEN)
        self.values2 = deque(maxlen=HISTORY_LEN)
        self.fixed_max = None
        self.floor = 1e-9            # a skála legalább eddig ér (alacsony terhelésnél ráközelít)
        self.fmt = fmt or (lambda v: f"{round(v)}%")
        self.setMinimumHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.apply_style()

    def apply_style(self):
        self.setFixedHeight(84 if FANCY_CHARTS[0] else 52)
        self.update()

    def push(self, v, v2=None):
        self.values.append(max(0.0, float(v or 0)))
        if v2 is not None:
            self.values2.append(max(0.0, float(v2 or 0)))
        self.update()

    def _points(self, values, w, top, h, mx):
        n = HISTORY_LEN - 1
        off = HISTORY_LEN - len(values)
        return [_QPointF(w * (off + i) / n, top + h - h * min(v, mx) / mx) for i, v in enumerate(values)]

    def paintEvent(self, _e):
        if len(self.values) < 2:
            return
        if FANCY_CHARTS[0]:
            self._paint_fancy()
            return
        from PyQt6.QtGui import QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height() - 2
        mx = self.fixed_max or max(max(self.values) * 1.25, self.floor)
        pts = self._points(self.values, w, 1, h, mx)
        line = QPainterPath(pts[0])
        for pt in pts[1:]:
            line.lineTo(pt)
        area = QPainterPath(line)
        area.lineTo(_QPointF(pts[-1].x(), h + 1))
        area.lineTo(_QPointF(pts[0].x(), h + 1))
        fill = QColor(self.color)
        fill.setAlpha(45)
        p.fillPath(area, fill)
        pen = QPen(self.color, 2)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawPath(line)
        p.end()

    def _series(self, p, pts, color, bottom, fill_alpha):
        from PyQt6.QtGui import QLinearGradient, QPainterPath
        line = smooth_path(pts)
        if fill_alpha:
            area = QPainterPath(line)
            area.lineTo(_QPointF(pts[-1].x(), bottom))
            area.lineTo(_QPointF(pts[0].x(), bottom))
            area.closeSubpath()
            top = min(pt.y() for pt in pts)
            g = QLinearGradient(0, top, 0, bottom)
            c0, c1 = QColor(color), QColor(color)
            c0.setAlpha(fill_alpha)
            c1.setAlpha(0)
            g.setColorAt(0, c0)
            g.setColorAt(1, c1)
            p.fillPath(area, g)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for width, alpha in ((7, 30), (4, 55)):                   # ragyogás a vonal körül
            glow = QColor(color)
            glow.setAlpha(alpha)
            pen = QPen(glow, width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawPath(line)
        pen = QPen(color, 2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawPath(line)

    def _bubble(self, p, pt, text, color, bottom, right_edge=False):
        f = self.font()
        f.setPixelSize(10)
        f.setBold(True)
        p.setFont(f)
        fm = p.fontMetrics()
        tw, th = fm.horizontalAdvance(text) + 10, fm.height() + 3
        x = pt.x() - tw / 2
        x = max(0.0, min(self.width() - tw, x))
        y = max(0.0, pt.y() - th - 7)
        dash = QPen(QColor(color), 1, Qt.PenStyle.DotLine)       # szaggatott vonal a csúcstól le
        p.setPen(dash)
        p.drawLine(_QPointF(pt.x(), pt.y() + 4), _QPointF(pt.x(), bottom))
        p.setPen(Qt.PenStyle.NoPen)
        halo = QColor(color)
        halo.setAlpha(70)
        p.setBrush(halo)
        p.drawEllipse(pt, 5.5, 5.5)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(pt, 3, 3)
        bg = QColor(color)
        p.setBrush(bg)
        p.drawRoundedRect(_QRectF(x, y, tw, th), 6, 6)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(_QRectF(x, y, tw, th), Qt.AlignmentFlag.AlignCenter, text)

    def _paint_fancy(self):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width() - 7                                     # jobbra hely a mostani érték pontjának
        top, bottom = 22, self.height() - 2                    # fent hely a buborékoknak
        h = bottom - top
        both = list(self.values) + (list(self.values2) if self.color2 else [])
        mx = self.fixed_max or max(max(both) * 1.15, self.floor)
        grid = QColor(self.palette().text().color())
        grid.setAlpha(22)
        p.setPen(QPen(grid, 1, Qt.PenStyle.DotLine))
        for frac in (0.0, 0.5, 1.0):                             # halvány segédvonalak
            y = top + h * frac
            p.drawLine(_QPointF(0, y), _QPointF(w, y))
        main, alt = QColor(VIVID_MAIN), QColor(VIVID_ALT)
        pts = self._points(self.values, w, top, h, mx)
        self._series(p, pts, main, bottom, 150)
        has2 = self.color2 is not None and len(self.values2) >= 2
        if has2:                                                  # a második vonal fölül, kitöltés nélkül
            pts2 = self._points(self.values2, w, top, h, mx)
            self._series(p, pts2, alt, bottom, 0)
        vals = list(self.values)
        peak = max(range(len(vals)), key=lambda i: vals[i])
        last = len(vals) - 1
        # a csúcs buboréka, ha nem a mostani érték – és elfér mellette (pixelben, nem mintában mérve)
        if vals[peak] > 0 and peak != last and pts[last].x() - pts[peak].x() > 44:
            self._bubble(p, pts[peak], self.fmt(vals[peak]), main, bottom)
        self._bubble(p, pts[last], self.fmt(vals[last]), main, bottom)
        if has2:
            v2 = list(self.values2)
            pk2 = max(range(len(v2)), key=lambda i: v2[i])
            if v2[pk2] > 0 and abs(pts2[pk2].x() - pts[peak].x()) > 40 and abs(pts2[pk2].x() - pts[last].x()) > 40:
                self._bubble(p, pts2[pk2], self.fmt(v2[pk2]), alt, bottom)
        p.end()


class CoreBars(QWidget):
    """Egy oszlop minden logikai processzorhoz, közös 0–100%-os skálán."""

    def __init__(self):
        super().__init__()
        self.loads = []
        self.setMinimumHeight(76)
        self.setAccessibleName("Logikai processzorok terhelése")

    def set_loads(self, loads):
        self.loads = sorted(loads.items())
        self.update()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip and self.loads:
            i = int(event.pos().x() * len(self.loads) / max(1, self.width()))
            if 0 <= i < len(self.loads):
                cpu, load = self.loads[i]
                value = f"{load:.0f}%" if load is not None else "nincs minta"
                QToolTip.showText(event.globalPos(), f"CPU {cpu}: {value}", self)
                return True
        return super().event(event)

    def paintEvent(self, event):
        if not self.loads:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        slot = self.width() / len(self.loads)
        labels = slot >= 19
        top = 4
        bottom = self.height() - (painter.fontMetrics().height() + 4 if labels else 4)
        width = min(36, max(1, slot * 0.72))
        track = QColor(self.palette().text().color())
        track.setAlpha(23)
        label_color = self.palette().text().color()
        for i, (cpu, load) in enumerate(self.loads):
            x = i * slot + (slot - width) / 2
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(track)
            painter.drawRoundedRect(_QRectF(x, top, width, bottom - top), 3, 3)
            if load is not None and load > 0:
                height = (bottom - top) * load / 100
                painter.setBrush(QColor(VIVID_MAIN))
                painter.drawRoundedRect(_QRectF(x, bottom - height, width, height), 3, 3)
            if labels:
                painter.setPen(label_color)
                painter.drawText(_QRectF(i * slot, bottom + 2, slot, self.height() - bottom - 2),
                                 Qt.AlignmentFlag.AlignCenter, str(cpu))
        painter.end()


class Donut(QWidget):
    """Foglaltság körben. Térbeli stílusban: megdöntött, vastag gyűrű oldalfallal; a foglalt rész
    a meghajtó színében (színátmenettel), a szabad rész szürke, középen a százalék."""
    def __init__(self, color: str, size: int = 84, parent=None):
        super().__init__(parent)
        self.color, self.pct = QColor(color), 0.0
        self.extra = 0.0                             # második rész (pl. a memória gyorsítótára), %
        self.size_ = size
        self.apply_style()

    def apply_style(self):
        if FANCY_CHARTS[0]:
            self.setFixedSize(int(self.size_ * 1.18), int(self.size_ * 0.9))
        else:
            self.setFixedSize(self.size_, self.size_)
        self.update()

    def set(self, pct, color=None, extra=None):
        self.pct = max(0.0, min(100.0, pct))
        if color:
            self.color = QColor(color)
        if extra is not None:
            self.extra = max(0.0, min(100.0 - self.pct, extra))
        self.update()

    def paintEvent(self, _e):
        if FANCY_CHARTS[0]:
            self._paint_3d()
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.width()
        r = _QRectF(6, 6, s - 12, s - 12)
        track = QPen(QColor(120, 130, 150, 45), 10)
        p.setPen(track)
        p.drawEllipse(r)
        pen = QPen(self.color, 10)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(r, 90 * 16, -int(360 * 16 * self.pct / 100))
        self._label(p, self.rect(), max(12, s // 5))
        p.end()

    def _label(self, p, rect, px):
        f = self.font()
        f.setBold(True)
        f.setPixelSize(px)
        p.setFont(f)
        p.setPen(self.palette().text().color())
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"{round(self.pct)}%")

    @staticmethod
    def _segment(outer, inner, start, sweep):
        from PyQt6.QtGui import QPainterPath
        path = QPainterPath()
        path.arcMoveTo(outer, start)
        path.arcTo(outer, start, sweep)
        path.arcTo(inner, start + sweep, -sweep)
        path.closeSubpath()
        return path

    def _paint_3d(self):
        from PyQt6.QtGui import QLinearGradient
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        depth = max(5.0, h * 0.11)                   # a gyűrű vastagsága (oldalfal)
        rx = w / 2 - 3
        ry = (h - depth - 6) / 2
        cx, cy = w / 2, 3 + ry
        k = 0.6                                      # a belső lyuk aránya
        outer = _QRectF(cx - rx, cy - ry, 2 * rx, 2 * ry)
        inner = _QRectF(cx - rx * k, cy - ry * k, 2 * rx * k, 2 * ry * k)
        dark = on_dark()
        free_top = QColor("#4A5058" if dark else "#D9DEE5")
        free_side = QColor("#30353B" if dark else "#AEB6C1")
        warn = self.pct >= 90
        c_from = QColor(RING_WARN_FROM if warn else RING_FROM)
        c_to = QColor(RING_WARN_TO if warn else RING_TO)
        used_side = c_from.darker(160)
        used = 360.0 * self.pct / 100
        extra = 360.0 * self.extra / 100
        start = 90.0                                 # fentről, az óramutató járásával
        ex_top = QColor(RING_EXTRA[2] if dark else RING_EXTRA[0])
        ex_side = QColor(RING_EXTRA[3] if dark else RING_EXTRA[1])
        parts = []                                   # (kezdet, ív, fajta: used / extra / free)
        if used > 0:
            parts.append((start, -used, "used"))
        if extra > 0:
            parts.append((start - used, -extra, "extra"))
        if used + extra < 360:
            parts.append((start - used - extra, -(360 - used - extra), "free"))
        sides = {"used": used_side, "extra": ex_side, "free": free_side}
        for i in range(int(depth), 0, -1):           # oldalfal: lefelé eltolt rétegek, sötétebb árnyalat
            for st, sw, kind in parts:
                path = self._segment(outer.translated(0, i), inner.translated(0, i), st, sw)
                p.fillPath(path, sides[kind])
        for st, sw, kind in parts:                   # a gyűrű teteje
            path = self._segment(outer, inner, st, sw)
            is_used = kind == "used"
            if kind == "extra":
                p.fillPath(path, ex_top)
            elif is_used:
                g = QLinearGradient(outer.bottomLeft(), outer.topRight())
                g.setColorAt(0, c_from)
                g.setColorAt(1, c_to)
                p.fillPath(path, g)
            else:
                p.fillPath(path, free_top)
        shine = QColor(255, 255, 255, 70 if dark else 110)  # fényes perem a külső élen, felül
        p.setPen(QPen(shine, 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(outer.adjusted(1, 1, -1, -1), 20 * 16, 140 * 16)
        if 0 < used < 360:                           # a vágásnál egy világos él
            from math import cos, sin, radians
            a = radians(start - used)
            o = _QPointF(cx + rx * cos(a), cy - ry * sin(a))
            n = _QPointF(cx + rx * k * cos(a), cy - ry * k * sin(a))
            p.setPen(QPen(QColor(255, 236, 170), 1.4))
            p.drawLine(n, o)
        self._label(p, inner.toRect().adjusted(-8, -4, 8, 4), max(11, int(ry * k * 0.95)))
        p.end()


class MemBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.used = self.cache = 0.0
        self.setFixedHeight(14)

    def set(self, used_frac, cache_frac):
        self.used, self.cache = used_frac, cache_frac
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(120, 130, 150, 45))
        p.drawRoundedRect(0, 0, w, h, h / 2, h / 2)
        p.setClipRect(0, 0, w, h)
        from PyQt6.QtGui import QPainterPath
        clip = QPainterPath()
        clip.addRoundedRect(_QRectF(0, 0, w, h), h / 2, h / 2)
        p.setClipPath(clip)
        p.setBrush(QColor("#2E86C1"))
        p.drawRect(_QRectF(0, 0, w * self.used, h))
        p.setBrush(QColor("#A9CCE3"))
        p.drawRect(_QRectF(w * self.used, 0, w * self.cache, h))
        p.end()


def big_label(kind="blue") -> QLabel:
    lbl = QLabel()
    lbl.setTextFormat(Qt.TextFormat.RichText)
    f = lbl.font()
    f.setPixelSize(28)
    f.setBold(True)
    lbl.setFont(f)
    lbl.setProperty("big", kind)
    return lbl


class DayWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.d, self.today = None, False
        self.setMinimumSize(46, 118)

    def set(self, d, today):
        self.d, self.today = d, today
        self.setToolTip(d.get("desc", "") if d else "")
        self.update()

    def paintEvent(self, _e):
        if not self.d:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        hot = self.underMouse()
        p.setPen(QPen(QColor(225, 247, 255, 135 if self.today or hot else 45), 1))
        p.setBrush(QColor(227, 243, 255, 65 if hot else 48 if self.today else 20))
        p.drawRoundedRect(_QRectF(1, 1, w - 2, self.height()-2), 12, 12)
        txt = QColor("#ffffff" if on_dark() else "#102239")
        muted = QColor("#d8eaff" if on_dark() else "#334964")
        f = self.font()
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        p.setPen(txt)
        p.drawText(0, 4, w, 18, Qt.AlignmentFlag.AlignHCenter, tr(self.d["name"]))
        from .egbolt_ikon import weather_icon
        weather_icon(p, (w - 36) / 2, 24, 36, self.d["kind"])
        f.setBold(False)
        f.setPixelSize(12)
        p.setFont(f)
        if self.d.get("rain") is not None:
            p.setPen(QColor("#bcf0ff" if on_dark() else "#055481"))
            label = tr(f"{self.d['rain']}% eső")
            if QFontMetrics(f).horizontalAdvance(label) > w - 2:      # keskeny oszlop: csak a szám
                label = f"{self.d['rain']}%"
            p.drawText(0, 62, w, 16, Qt.AlignmentFlag.AlignHCenter, label)
        f.setBold(True)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(txt)
        p.drawText(0, 80, w, 18, Qt.AlignmentFlag.AlignHCenter, fmt_temp(self.d.get("hi")))
        f.setBold(False)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(muted)
        p.drawText(0, 98, w, 16, Qt.AlignmentFlag.AlignHCenter, fmt_temp(self.d.get("lo")))
        p.end()


class DeviceChip(QToolButton):
    """Egy közeli eszköz: kattintásra a Fájlküldés wifin oldal, ráhúzott fájlt azonnal küld."""
    def __init__(self, ctrl, dev, parent=None):
        super().__init__(parent)
        self.ctrl, self.dev = ctrl, dev
        self.setAcceptDrops(True)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setIcon(mac_tile_icon("smartphone" if dev.type == "mobile" else "laptop",
                                   "#8B5CF6" if dev.type == "mobile" else "#475569"))
        self.setIconSize(QSize(40, 40))
        self.setText(dev.alias if len(dev.alias) <= 16 else dev.alias[:15] + "…")
        self.setToolTip(plain_html(f"{dev.alias} – {dev.describe()}\nHúzz rá fájlt vagy mappát a küldéshez.\n"
                                   "Jobb klikk: vágólap küldése"))
        self.setAutoRaise(True)
        self.setFixedWidth(104)
        self.clicked.connect(lambda: ctrl.show_window(ctrl.window.nearby_index))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

    def _menu(self, pos):
        m = QMenu(self)
        m.addAction("Vágólap küldése", lambda: self.ctrl.send_clipboard(self.dev))
        m.addAction("Fájlok küldése…", self._pick_files)
        m.exec(self.mapToGlobal(pos))

    def _pick_files(self):
        paths = pick(self.ctrl, self.window(), f"Fájlok küldése: {self.dev.alias}", "files")
        if paths:
            self.ctrl.send_nearby(self.dev, paths)

    def dragEnterEvent(self, e):
        if local_paths_from_mime(e.mimeData()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        self.dragEnterEvent(e)

    def dropEvent(self, e):
        paths = local_paths_from_mime(e.mimeData())
        if paths:
            e.acceptProposedAction()
            self.ctrl.send_nearby(self.dev, paths)


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
