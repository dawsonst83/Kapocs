"""Kezdőlap: köszönés és dátum, időjárás, gépterhelés (CPU, GPU, memória, hálózat, hűtés),
tárolók (pendrive is, kiadás gombbal), átvitelek és letöltések, elérhető eszközök, Messenger."""
from .idojaras import *  # noqa: F401,F403
from .naptar import *  # noqa: F401,F403
from .naptar_iras import CalendarLinkDialog
from .kdeconnect import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .lemezallapot import nvme_health, detail_text, GOOD, WARN, BAD  # noqa: F401

import pwd as _pwd
import html as _html
from PyQt6.QtCore import QRectF as _QRectF, QPointF as _QPointF
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import (QGridLayout, QSizePolicy, QDateEdit, QTimeEdit, QStyledItemDelegate, QStyle,
                             QStyleOptionViewItem)
from PyQt6.QtCore import QDate as _QDate, QTime as _QTime, pyqtSlot as _pyqtSlot
from datetime import date as _dt_date, timedelta as _dt_td
from .kezdolap_elemek import *  # noqa: F401,F403
from .kezdolap_naptar import *  # noqa: F401,F403
from .kezdolap_lemezek import *  # noqa: F401,F403
from .kezdolap_programok import *  # noqa: F401,F403
from .kezdolap_racs import *  # noqa: F401,F403
from .desktop.szabad_racs import WindowDashboard as DashWidget
from .kezdolap_web import *  # noqa: F401,F403
from .common import header_icon
from .lathatosag import on_screen
from .turbo import TurboButton
from .ertesitesek import NoticeButton
from .kezdolap_hutes import *  # noqa: F401,F403
from .kezdolap_openrgb import OpenRGBCard
from .kezdolap_konsole import KonsoleCard
from .kezdolap_halozat import NetworkCard
from .kuldes_valaszto import pick
from .kezdolap_gpu import GpuDetails, HardwareDetails
from .rendszer import fmt_uptime, power_action, system_uptime
from .kezdolap_mentes import BackupStatusCard
from . import elokeszites, frissitesablak
from .folyamatok import ProcessSampler, LoadWatcher  # noqa: F401
from . import nyelv
from .nyelv import tr
from PyQt6.QtWidgets import QBoxLayout  # noqa: E402

PACE_MS = (2000, 10000)                      # a gépadatok üteme: (rendes, Energiatakarékos mód)
WEATHER_MS = (30 * 60 * 1000, 60 * 60 * 1000)

MID_SIDE_BY_SIDE = 1150          # ennél szélesebb ablakban a Programok a meghajtók mellett van
DISK_SPAN = 4                    # egy külön meghajtókártya alapértelmezett szélessége (⅓)


def _hdr_icon_color() -> str:
    """A Kezdőlap jobb felső ikongombjainak színe az aktuális (világos/sötét) módhoz."""
    return page_icon("#C9D3DA" if on_dark() else "#3B4350")


class TransferHistoryDelegate(QStyledItemDelegate):
    """Egy sor: balra a név (ha kell, rövidítve), a jobb szélen a többi adat (%, sebesség, hátralévő idő)."""
    PartsRole = Qt.ItemDataRole.UserRole + 1
    SEPARATOR = "   "

    def _text_area(self, option):
        style = option.widget.style()
        area = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, option, option.widget)
        margin = style.pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, option, option.widget) + 1
        area.setRight(option.rect.right())                  # a sor végéig, a szöveg hosszától függetlenül
        return area.adjusted(margin, 0, -margin, 0)

    def fit(self, option, parts):
        """(név, adatok) úgy rövidítve, hogy egymás mellett elférjenek; az adatok az elsők."""
        name, details = parts
        width = max(0, self._text_area(option).width())
        metrics = option.fontMetrics
        details_width = metrics.horizontalAdvance(details)
        if details_width >= width:
            return "", metrics.elidedText(details, Qt.TextElideMode.ElideLeft, width)
        name_width = width - details_width - metrics.horizontalAdvance(self.SEPARATOR)
        return metrics.elidedText(name, Qt.TextElideMode.ElideRight, max(0, name_width)), details

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        parts = index.data(self.PartsRole)
        if not parts or option.rect.isEmpty() or option.widget is None:
            return
        name, details = self.fit(option, parts)
        option.text = f"{name}{self.SEPARATOR}{details}" if name else details

    def paint(self, painter, option, index):
        parts = index.data(self.PartsRole)
        if not parts or option.widget is None:
            super().paint(painter, option, index)
            return
        row = QStyleOptionViewItem(option)
        self.initStyleOption(row, index)
        area = self._text_area(row)
        name, details = self.fit(row, parts)
        row.text = ""                                       # a háttér és az ikon a megszokott, a szöveg a miénk
        row.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, row, painter, row.widget)
        group = (QPalette.ColorGroup.Disabled if not row.state & QStyle.StateFlag.State_Enabled
                 else QPalette.ColorGroup.Active if row.state & QStyle.StateFlag.State_Active
                 else QPalette.ColorGroup.Inactive)
        role = (QPalette.ColorRole.HighlightedText if row.state & QStyle.StateFlag.State_Selected
                else QPalette.ColorRole.Text)
        painter.save()
        painter.setFont(row.font)
        painter.setPen(row.palette.color(group, role))
        middle = Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine
        painter.drawText(area, Qt.AlignmentFlag.AlignLeft | middle, name)
        painter.drawText(area, Qt.AlignmentFlag.AlignRight | middle, details)
        painter.restore()


class HomePage(QWidget):
    web_title_changed = pyqtSignal()
    web_page_changed = pyqtSignal()              # egy webkártyán másik lap címe látszik

    def __init__(self, ctrl, parent=None, styled=True):
        """styled=False: a hívó állítja be a stílust (apply_style), így nem kell kétszer végigszámolni."""
        super().__init__(parent)
        self.ctrl = ctrl
        set_fancy_charts(ctrl.opt("fancy_charts", True))
        self.cpu, self.net, self.gpu = CpuMeter(include_cores=True), NetMeter(), elokeszites.take("gpu", GpuMeter)
        self.alerted = set()
        self.health = {}                 # NVMe-egészség: {'nvme0': {...}} (félóránként, háttérben)
        self.disk_sig = None
        self.dev_sig = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = self.home_scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = self.home_body_layout = QVBoxLayout(body)
        lay.setContentsMargins(26, 20, 26, 24)
        lay.setSpacing(16)

        # --- fejléc
        head = self.header_layout = QHBoxLayout()
        col = self.header_left = QVBoxLayout()
        col.setSpacing(2)
        self.hello = QLabel()
        f = self.hello.font()
        f.setPixelSize(26)
        f.setBold(True)
        self.hello.setFont(f)
        greeting_row = QHBoxLayout()
        greeting_row.setSpacing(8)
        greeting_row.addWidget(self.hello)
        self.language_btn = nyelv.selector(self)
        greeting_row.addWidget(self.language_btn, 0, Qt.AlignmentFlag.AlignTop)
        greeting_row.addStretch(1)
        col.addLayout(greeting_row)
        drow = self.date_layout = QHBoxLayout()
        drow.setSpacing(6)
        self.date = QLabel()
        self.date.setProperty("muted", True)
        drow.addWidget(self.date)
        self.upd = QPushButton("· frissítések ellenőrzése…")
        self.upd.setFlat(True)
        self.upd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upd.setObjectName("upd")
        self.upd.clicked.connect(self.show_updates)
        drow.addWidget(self.upd)
        # új Kapocs-verzió: a „rendszer naprakész” helyén (vagy a rendszerfrissítések mellett)
        self.app_upd = QPushButton()
        self.app_upd.setFlat(True)
        self.app_upd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.app_upd.setObjectName("upd")
        self.app_upd.setStyleSheet(
            "QPushButton { background: #184588; color: white; border: 1px solid #d6e5ff;"
            " border-radius: 9px; padding: 5px 11px; font-weight: 700; }"
            " QPushButton:hover { background: #2457a4; }"
            " QPushButton:focus { border: 1px solid white; }"
        )
        self.app_upd.clicked.connect(self.install_app_update)
        self.app_upd.hide()
        self.app_version = None
        drow.addWidget(self.app_upd)
        self.scan_chip = QPushButton()               # futó víruskeresés, majd az eredménye (show_scan)
        self.scan_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_chip.setObjectName("upd")
        self.scan_chip.setIcon(QIcon.fromTheme("security-high", lucide_icon("search", "#FFFFFF")))
        self.scan_chip.clicked.connect(self.open_scan)
        self.scan_chip.hide()
        self.scan_dialog, self.scan_alerts = None, []
        self.scan_hide = QTimer(self, singleShot=True, interval=30000)
        self.scan_hide.timeout.connect(self.scan_chip.hide)
        drow.addWidget(self.scan_chip)
        drow.addStretch(1)
        col.addLayout(drow)
        head.addLayout(col, 1)
        # középen: a laptop és a csatlakozott külső eszközök akkuja (egér, billentyűzet, fejhallgató…)
        self.periph_panel = QWidget()
        self.periph_rows = QVBoxLayout(self.periph_panel)
        self.periph_rows.setContentsMargins(0, 0, 0, 0)
        self.periph_rows.setSpacing(6)
        self.periph_groups = []
        self.periph_inline = True
        self.periph_panel.hide()
        head.addWidget(self.periph_panel)
        head.addStretch(1)
        self.periph_chips, self.note_tabs = {}, []   # és előttük a felső sávba csukott jegyzetek (jegyzetek.py)
        self.laptop = None                       # a gép saját akkuja; asztali gépen None marad
        self.power_watch = False                 # figyeljük-e már a rendszer jelzését a töltőről
        self.periph_timer = QTimer(self)
        self.periph_timer.timeout.connect(self.refresh_periph)
        self.periph_timer.start(60000)
        QTimer.singleShot(1500, self.refresh_periph)
        # jobb felső sarok: zárolás / kijelentkezés / újraindítás / leállítás, alatta a felirat
        rcol = self.header_right = QVBoxLayout()
        rcol.setSpacing(6)
        prow = QHBoxLayout()
        prow.setSpacing(4)
        prow.addStretch(1)
        self._hdr_icons = []                     # (gomb, ikonnév): témaváltáskor újraszínezzük
        for icon, tip, action in (("lock", "Zárolás", "lock"), ("log-out", "Kijelentkezés", "logout"),
                                  ("rotate-cw", "Újraindítás", "reboot"), ("power", "Leállítás", "shutdown")):
            b = QToolButton()
            b.setIcon(header_icon(icon, _hdr_icon_color(), 40))
            self._hdr_icons.append((b, icon))
            b.setIconSize(QSize(HEADER_ICON, HEADER_ICON))
            b.setFixedSize(HEADER_BUTTON, HEADER_BUTTON)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            hover = ("stop:0 #F2A7B4, stop:1 #E07088" if action == "shutdown"
                     else "stop:0 #EEB04A, stop:1 #E07D2C")
            b.setStyleSheet("QToolButton { border: 0; border-radius: 8px; background: transparent; }"
                            "QToolButton:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
                            + hover + "); }")
            b.clicked.connect(lambda _=False, a=action: self._power(a))
            prow.addWidget(b)
        self.turbo_btn = TurboButton(ctrl.settings, _hdr_icon_color())
        prow.insertWidget(1, self.turbo_btn)
        self.notice_btn = NoticeButton(ctrl.notices, _hdr_icon_color(), lambda: getattr(ctrl, "locked", False))
        ctrl.notices.turbo_status = lambda: self.turbo_btn.status
        self.turbo_btn.status_changed.connect(self.notice_btn.sync)
        prow.insertWidget(1, self.notice_btn)
        self.edit_btn = QToolButton()
        self.edit_btn.setIcon(header_icon("layout-grid", _hdr_icon_color(), 40))
        self._hdr_icons.append((self.edit_btn, "layout-grid"))
        self.edit_btn.setIconSize(QSize(HEADER_ICON, HEADER_ICON))
        self.edit_btn.setFixedSize(HEADER_BUTTON, HEADER_BUTTON)
        self.edit_btn.setCheckable(True)
        self.edit_btn.setToolTip("A Kezdőlap testreszabása: kártyák áthúzása, mérete, elrejtése")
        self.edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_btn.setStyleSheet("QToolButton { border: 0; border-radius: 8px; background: transparent; }"
                                    "QToolButton:hover, QToolButton:checked { background: qlineargradient("
                                    "x1:0, y1:0, x2:1, y2:1, stop:0 #93C5FD, stop:1 #3B82F6); }")
        self.edit_btn.toggled.connect(self.set_editing)
        prow.insertWidget(3, self.edit_btn)
        self.search_btn = QToolButton()
        self.search_btn.setIcon(header_icon("search", _hdr_icon_color(), 40))
        self._hdr_icons.append((self.search_btn, "search"))
        self.search_btn.setIconSize(QSize(HEADER_ICON, HEADER_ICON))
        self.search_btn.setFixedSize(HEADER_BUTTON, HEADER_BUTTON)
        self.search_btn.setToolTip("Keresés: fájlok, programok, könyvjelzők, beállítások, parancsok  (Ctrl+Alt+Shift+K)")
        self.search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.search_btn.setStyleSheet(self.edit_btn.styleSheet())
        self.search_btn.clicked.connect(lambda: ctrl.extras.run("search"))
        prow.insertWidget(1, self.search_btn)
        rcol.addLayout(prow)
        rcol.addStretch(1)
        credit = QHBoxLayout()
        credit.setSpacing(6)
        credit.addStretch(1)
        self.host = QLabel("Created by Pezo")
        self.host.setProperty("muted", True)
        self.host.setToolTip(f"Gép: {socket.gethostname().split('.')[0]}")
        credit.addWidget(self.host)
        self.version_button = QPushButton(f"v{APP_VERSION}")
        self.version_button.setFlat(True)
        self.version_button.setObjectName("upd")
        self.version_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.version_button.setToolTip("A Kapocs újraindítása megerősítés után")
        self.version_button.clicked.connect(lambda: self.ctrl.request_restart())
        credit.addWidget(self.version_button)
        rcol.addLayout(credit)
        head.addLayout(rcol)
        lay.addLayout(head)

        # szerkesztés módban: tájékoztató sáv a rejtett kártyákkal és az alaphelyzettel
        self.edit_bar = QFrame()
        self.edit_bar.setObjectName("editbar")
        self.edit_bar.setStyleSheet("QFrame#editbar { background: rgba(37,99,235,0.10); "
                                    "border: 1px solid rgba(37,99,235,0.45); border-radius: 10px; }")
        eb = self.edit_layout = QHBoxLayout(self.edit_bar)
        eb.setContentsMargins(12, 6, 8, 6)
        tip = QLabel("✥ Húzd a kártyát bárhová. A Shift nyomva tartásával kikapcsolhatod az igazítást. Méretezéshez húzd a jobb vagy az alsó szélét. A Rögzítés gombbal a kártya a helyén marad.")
        tip.setWordWrap(True)
        eb.addWidget(tip, 1)
        # QPushButton, saját nyíllal: a QToolButton a menünyílnak nem hagyott helyet, és levágta a szöveget
        self.hidden_btn = QPushButton("Rejtett kártyák  ▾")
        self.hidden_btn.setStyleSheet("QPushButton::menu-indicator { image: none; width: 0px; }")
        self.hidden_btn.setMenu(QMenu(self.hidden_btn))
        self.hidden_btn.menu().aboutToShow.connect(self._fill_hidden)
        eb.addWidget(self.hidden_btn)
        add_web = QPushButton("＋ Weblap kártya")
        add_web.setToolTip("Egy weboldal (pl. portfolio.hu, hvg.hu) a Kezdőlapon – akár több is")
        add_web.clicked.connect(self.new_webcard)
        eb.addWidget(add_web)
        if getattr(ctrl, "desktop_area", None) in ("szabad", "teljes"):
            # a bal sáv gyorsműveleteiből jobb oldalt megnyíló programablakok
            self.quick_width_btn = QPushButton("Képernyő leosztása  ▾")
            self.quick_width_btn.setStyleSheet("QPushButton::menu-indicator { image: none; width: 0px; }")
            self.quick_width_btn.setToolTip("Milyen szélesen nyíljanak meg a bal sávba felvett programok")
            width_menu = QMenu(self.quick_width_btn)
            self.quick_width_btn.setMenu(width_menu)

            def fill_widths():
                from .desktop.programablak import fill_width_menu
                fill_width_menu(width_menu, ctrl.window)

            width_menu.aboutToShow.connect(fill_widths)
            eb.addWidget(self.quick_width_btn)
        self.unpin_btn = QPushButton("Minden kártya feloldása")
        self.unpin_btn.setToolTip("Minden rögzített kártya újra húzható és méretezhető lesz")
        self.unpin_btn.clicked.connect(lambda: self.dash.unpin_all())
        eb.addWidget(self.unpin_btn)
        reset = QPushButton("Alaphelyzet")
        reset.setToolTip("Az eredeti elrendezés visszaállítása")
        reset.clicked.connect(self._dash_reset)
        eb.addWidget(reset)
        done = QPushButton("Kész")
        done.clicked.connect(lambda: self.edit_btn.setChecked(False))
        eb.addWidget(done)
        self.edit_bar.hide()

        # --- időjárás (bal fele) és naptár (jobb fele)
        from .uveg_idojaras import WeatherGlass
        self.weather = WeatherGlass()
        self.weather.setMinimumHeight(240)
        self.weather.lay.setContentsMargins(16, 12, 16, 12)
        self.weather.lay.setSpacing(12)
        wtop = QHBoxLayout()
        wtop.setSpacing(12)
        self.w_icon = self.weather.icon
        self.w_icon.setFixedSize(70, 70)
        wtop.addWidget(self.w_icon)
        wcol = QVBoxLayout()
        wcol.setSpacing(0)
        self.w_place = QLabel()
        self.w_place.setStyleSheet("font-size: 17px; font-weight: bold;")
        wcol.addWidget(self.w_place)
        self.w_temp = QLabel()
        f = self.w_temp.font()
        f.setPixelSize(32)
        f.setBold(True)
        self.w_temp.setFont(f)
        wcol.addWidget(self.w_temp)
        self.w_desc = QLabel()
        self.w_desc.setWordWrap(True)
        wcol.addWidget(self.w_desc)
        wtop.addLayout(wcol, 1)
        self.weather_details_layout = QHBoxLayout()
        self.weather_details_layout.setSpacing(12)
        self.weather_details_layout.addLayout(wtop, 1)
        details = QVBoxLayout()
        details.setSpacing(3)
        self.weather_values = {}
        for key, label in (("feels", "Hőérzet"), ("wind", "Szél"),
                           ("humidity", "Páratartalom"), ("pressure", "Légnyomás")):
            value = QLabel(f"{label}: –")
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setProperty("detail", True)
            details.addWidget(value)
            self.weather_values[key] = (label, value)
        self.weather_details_layout.addLayout(details)
        self.weather.lay.addLayout(self.weather_details_layout)
        wrow = QHBoxLayout()
        wrow.setSpacing(2)
        self.days = [DayWidget() for _ in range(7)]
        for d in self.days:
            if d.layout() is not None:
                d.layout().setContentsMargins(4, 4, 4, 4)
                d.layout().setSpacing(1)
            wrow.addWidget(d, 1)
        self.weather.lay.addLayout(wrow)

        self.c_cal = HCard("Naptár", "calendar", title_label=CalendarTitle)
        self.c_cal.setMinimumHeight(240)
        self.c_cal.lay.setContentsMargins(16, 12, 16, 12)
        self.c_cal.lay.setSpacing(6)
        crow = self.calendar_layout = QHBoxLayout()
        crow.setSpacing(12)
        self.month = MonthView()
        self.month.day_selected.connect(lambda _d: self.refresh_calendar_list())
        self.month.day_double.connect(self.add_reminder)
        crow.addWidget(self.month, 5)
        rcol = QVBoxLayout()
        rcol.setSpacing(2)
        rh = QHBoxLayout()
        self.cal_head = QLabel("<b>Emlékeztetők</b>")
        rh.addWidget(self.cal_head, 1)
        addb = QToolButton()
        addb.setIcon(lucide_icon("plus", "#3D8BD9"))
        addb.setToolTip("Új emlékeztető (vagy dupla kattintás egy napra)")
        addb.setAutoRaise(True)
        addb.clicked.connect(lambda: self.add_reminder(self.month.selected))
        rh.addWidget(addb)
        rcol.addLayout(rh)
        self.cal_list = QListWidget()
        self.cal_list.setFrameShape(QFrame.Shape.NoFrame)
        self.cal_list.setStyleSheet("QListWidget { background: transparent; }"
                                    "QListWidget::item { padding: 1px 0px; }")
        self.cal_list.setIconSize(QSize(13, 13))
        self.cal_list.setWordWrap(True)
        self.cal_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.cal_list.customContextMenuRequested.connect(self._cal_menu)
        rcol.addWidget(self.cal_list, 1)
        self.cal_status = self._muted("")
        self.cal_status.setWordWrap(True)
        rcol.addWidget(self.cal_status)
        crow.addLayout(rcol, 4)
        self.c_cal.lay.addLayout(crow, 1)

        self.cal_fetcher = CalendarFetcher(ctrl.settings, self)
        self.cal_fetcher.done.connect(self._cal_done)
        self.cal_events = self.cal_fetcher.cached()
        self.cal_writer = CalendarWriter(self)
        self.cal_writer.done.connect(self._cal_written)
        self.cal_err = ""
        self.cal_notified = set()

        # --- gép
        self.c_cpu = HCard("Processzor", "cpu")
        self.cpu_name = self._muted(cpu_model())
        self.cpu_name.setWordWrap(True)
        self.c_cpu.lay.addWidget(self.cpu_name)
        self.cpu_details = HardwareDetails(
            (("temp", "Hőmérséklet"), ("uptime", "Üzemidő")), 2)
        self.cpu_details.metrics["uptime"].setToolTip("A rendszer indulása óta eltelt idő")
        self.c_cpu.lay.addWidget(self.cpu_details)
        self.cpu_big = big_label()
        self.c_cpu.lay.addWidget(self.cpu_big)
        self.cpu_line = Sparkline("#2E86C1")
        self.cpu_line.floor = 20
        self.c_cpu.lay.addWidget(self.cpu_line)
        self.cpu_cores = CoreBars()
        self.c_cpu.lay.addWidget(self.cpu_cores)
        self.cpu_cores.hide()

        self.c_gpu = HCard("Videókártya", "gpu")
        self.gpu_name = self._muted(self.gpu.name or "Nem található")
        self.gpu_name.setWordWrap(True)
        self.c_gpu.lay.addWidget(self.gpu_name)
        self.gpu_big = big_label("green")
        self.c_gpu.lay.addWidget(self.gpu_big)
        self.gpu_line = Sparkline("#27AE60")
        self.gpu_line.floor = 20
        self.c_gpu.lay.addWidget(self.gpu_line)
        self.gpu_details = GpuDetails(frequency_ratio=self.gpu.load_label != "terhelés")
        self.c_gpu.lay.addWidget(self.gpu_details)
        self.gpu_details.hide()

        self.c_mem = HCard("Memória", "memory-stick")
        self.mem_total = self._muted("")
        self.c_mem.lay.addWidget(self.mem_total)
        self.mem_big = big_label()
        self.c_mem.lay.addWidget(self.mem_big)
        self.c_mem.lay.addSpacing(10)
        self.mem_bar = MemBar()
        self.c_mem.lay.addWidget(self.mem_bar)
        # élénk stílusban a sáv helyett térbeli gyűrű: használt / gyorsítótár / szabad, mellette a számok
        self.mem_ring_row = QWidget()
        rr = QHBoxLayout(self.mem_ring_row)
        rr.setContentsMargins(0, 0, 0, 0)
        rr.setSpacing(14)
        self.mem_ring = Donut("#FF5A00")
        rr.addWidget(self.mem_ring)
        self.mem_ring_text = QLabel()
        self.mem_ring_text.setTextFormat(Qt.TextFormat.RichText)
        rr.addWidget(self.mem_ring_text, 1)
        self.c_mem.lay.addWidget(self.mem_ring_row)
        legend = QLabel("<span style='color:#2E86C1'>■</span> használt &nbsp; "
                        "<span style='color:#7FB3D5'>■</span> gyorsítótár")
        legend.setProperty("muted", True)
        self.c_mem.lay.addWidget(legend)
        self.mem_legend = legend
        self._mem_style()
        self.c_mem.lay.addStretch(1)

        self.c_net = NetworkCard(ctrl.settings)
        self.net_line = self.c_net.chart

        # --- CoolerControl hűtéskártya
        self.c_cool = CoolerControlCard(ctrl, self)
        self.c_cool.availability_changed.connect(self._cooling_avail)
        self.c_rgb = OpenRGBCard(self)
        self.c_konsole = KonsoleCard(ctrl.settings, self)
        self.c_backup = BackupStatusCard(ctrl.settings, self)

        self.c_cpu.has_chart = self.c_gpu.has_chart = self.c_mem.has_chart = True
        self.c_cpu.has_mini = self.c_gpu.has_mini = self.c_mem.has_mini = True
        self.hw_cards = [self.c_cpu] + ([self.c_gpu] if self.gpu.vendor else []) + [self.c_mem, self.c_net]
        if not self.gpu.vendor:                   # különben a rács jeleníti meg, a helyén
            self.c_gpu.hide()

        # --- programok (mint a Mission Center „Alkalmazások” listája)
        self.proc_feed = ProcFeed(gpu=bool(self.gpu.vendor), parent=self)
        self.c_procs = ProgramsCard(self, self.proc_feed, show_gpu=bool(self.gpu.vendor))
        self.load_sampler = ProcessSampler(gpu=False)      # percenkénti figyeléshez (háttérben is)
        self.load_watch = LoadWatcher(cores=1.0, minutes=3)

        # --- tárolók (minden meghajtó önállóan mozgatható és méretezhető kártya)
        self.disk_cards = []
        self._disk_by_key = {}

        # --- alsó sor: előzmények, eszközök, Messenger
        self.c_hist = HCard("Átvitelek és letöltések", "arrow-down")
        self._hist_keys = None
        self._prog_seen = {}                 # folyamatban lévő átvitel: (első látás ideje, akkori %)
        self.hist_list = QListWidget()
        self.hist_list.setFrameShape(QFrame.Shape.NoFrame)
        self.hist_list.setStyleSheet("QListWidget { background: transparent; }")
        self.hist_list.setIconSize(QSize(20, 20))
        self.hist_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.hist_list.setItemDelegate(TransferHistoryDelegate(self.hist_list))
        self.hist_list.setMinimumHeight(150)
        self.hist_list.itemDoubleClicked.connect(self._open_hist)
        self.hist_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.hist_list.customContextMenuRequested.connect(self._hist_menu)
        self.c_hist.lay.addWidget(self.hist_list)
        self.c_hist.side.setText("<a href='torles'>Törlés</a>")
        self.c_hist.side.setToolTip("A lista ürítése (a fájlok megmaradnak)")
        self.c_hist.side.linkActivated.connect(lambda _=None: self._clear_hist())
        self.hist_empty = self._muted("Még nem volt átvitel. A kapott, küldött és letöltött fájlok itt jelennek meg.")
        self.hist_empty.setWordWrap(True)
        self.c_hist.lay.addWidget(self.hist_empty)

        # csatlakozott telefon/tablet (KDE Connect): saját kártyán, csak ha van ilyen eszköz
        self.c_phone = HCard("Telefonom", "smartphone")
        self.phone_status = PhoneStatus(
            ctrl.kdc, 3, notify=lambda t, b: ctrl._notify(t, b, ctrl.app_icon, 8000))
        self.c_phone.lay.addWidget(self.phone_status)
        self.c_phone.lay.addStretch(1)
        prow = QHBoxLayout()
        self.ring_btn = QPushButton("🔔 Csörgetés")
        self.ring_btn.setToolTip("Megcsörgeti a telefont – ha nem találod")
        self.ring_btn.clicked.connect(lambda: self.phone_id and ctrl.kdc.ring(self.phone_id))
        prow.addWidget(self.ring_btn)
        send_btn = QPushButton("Fájl küldése…")
        send_btn.clicked.connect(self._phone_send)
        prow.addWidget(send_btn)
        more = QPushButton("Részletek")
        more.clicked.connect(lambda: ctrl.show_window(ctrl.window.phone_index))
        prow.addWidget(more)
        prow.addStretch(1)
        self.c_phone.lay.addLayout(prow)
        self.phone_id = None
        self.kdc_tick = 0

        self.c_devs = HCard("Elérhető eszközök", "radio")
        hint = self._muted("Húzz egy fájlt az eszközre, és máris küldi. Jobb klikk: vágólap küldése.")
        hint.setWordWrap(True)
        self.c_devs.lay.addWidget(hint)
        self.dev_row = QHBoxLayout()
        self.dev_row.setSpacing(4)
        self.c_devs.lay.addLayout(self.dev_row)
        self.dev_empty = self._muted("Most nincs látható eszköz. Nyisd meg a LocalSendet a telefonon.")
        self.dev_empty.setWordWrap(True)
        self.c_devs.lay.addWidget(self.dev_empty)
        self.c_devs.lay.addStretch(1)

        # rendszerfrissítések kártya (a csomagok listájával)
        self.updates_window = None                   # a jobb oldalon megnyíló ablak (show_updates)
        self.c_upd = ClickCard("Rendszerfrissítések", "download")
        self.c_upd.setToolTip("Kattints: megnyitás jobb oldalt, külön füllel")
        self.c_upd.clicked.connect(self.show_updates)
        self.upd_status = self._muted("Ellenőrzés…")
        self.upd_status.setWordWrap(True)
        self.c_upd.lay.addWidget(self.upd_status)
        self.upd_list = QListWidget()
        self.upd_list.setFrameShape(QFrame.Shape.NoFrame)
        self.upd_list.setStyleSheet("QListWidget { background: transparent; }")
        self.upd_list.setMinimumHeight(120)
        self.upd_list.setIconSize(QSize(16, 16))
        self.upd_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.upd_list.hide()
        self.upd_list.itemClicked.connect(lambda _item: self.show_updates())
        self.c_upd.lay.addWidget(self.upd_list, 1)
        brow = QHBoxLayout()
        self.upd_go = QPushButton("Frissítés terminálban")
        self.upd_go.clicked.connect(self.run_update)
        self.upd_go.hide()
        brow.addWidget(self.upd_go)
        again = QPushButton("Újraellenőrzés")
        again.clicked.connect(self._recheck)
        brow.addWidget(again)
        brow.addStretch(1)
        self.c_upd.lay.addLayout(brow)
        self.c_upd.upd_status, self.c_upd.upd_list, self.c_upd.upd_go = self.upd_status, self.upd_list, self.upd_go

        # tisztítás kártya (a mérést a főablak Cleaner-e adja: attach_cleaner)
        self.cleaner = None
        self.c_clean = HCard("Tisztítás", "trash-2")
        self.c_clean.min_card_width = 215
        crow = self.clean_summary_layout = QVBoxLayout()
        self.clean_big = big_label("green")
        self.clean_big.setText("…")
        crow.addWidget(self.clean_big)
        hint = self._muted("felszabadítható")
        crow.addWidget(hint, 0, Qt.AlignmentFlag.AlignBottom)
        crow.addStretch(1)
        self.c_clean.lay.addLayout(crow)
        self.clean_info = self._muted("Mérés…")
        self.clean_info.setWordWrap(True)
        self.c_clean.lay.addWidget(self.clean_info)
        self.c_clean.lay.addStretch(1)
        cb = self.clean_button_layout = QVBoxLayout()
        self.clean_go = QPushButton("Tisztítás…")
        self.clean_go.setToolTip("A Részletekben bejelölt (alapból javasolt) tételek törlése, kérdés után")
        self.clean_go.clicked.connect(self._quick_clean)
        cb.addWidget(self.clean_go)
        more = QPushButton("Részletek")
        more.clicked.connect(lambda: ctrl.show_window(ctrl.window.clean_index))
        cb.addWidget(more)
        cb.addStretch(1)
        self.c_clean.lay.addLayout(cb)

        # --- a testreszabható rács (sorrend, méret, elrejtés: Szerkesztés gomb a jobb felső sarokban)
        hw = 3 if self.gpu.vendor else 4
        self.c_messages = HCard("Üzenetek", "message-circle")
        self.c_messages.setMinimumHeight(450)
        self.dash_defaults = {"messages": 6, "weather": 6, "calendar": 6, "cpu": hw, "gpu": 3, "mem": hw, "net": hw,
                              "cooling": 4, "openrgb": 4, "konsole": 3, "backup": 4,
                              "programs": 5, "history": 6, "devices": 3, "updates": 3, "clean": 3,
                              "phone": 4}
        self.dash = DashWidget(ctrl.settings, {
            "messages": (self.c_messages, "Üzenetek"),
            "weather": (self.weather, "Időjárás"), "calendar": (self.c_cal, "Naptár"),
            "cpu": (self.c_cpu, "Processzor"), "gpu": (self.c_gpu, "Videókártya"),
            "mem": (self.c_mem, "Memória"), "net": (self.c_net, "Hálózat"),
            "cooling": (self.c_cool, "Hűtés (CoolerControl)"),
            "openrgb": (self.c_rgb, "OpenRGB"),
            "konsole": (self.c_konsole, "Konsole"),
            "backup": (self.c_backup, "Mentések"),
            "programs": (self.c_procs, "Programok"),
            "history": (self.c_hist, "Átvitelek és letöltések"),
            "phone": (self.c_phone, "Telefonom"), "devices": (self.c_devs, "Elérhető eszközök"),
            "updates": (self.c_upd, "Rendszerfrissítések"), "clean": (self.c_clean, "Tisztítás")},
            self.dash_defaults)
        # egyedi meghajtók és weblap-kártyák regisztrálása a mentett elrendezés betöltése előtt
        for d in mounted_drives():
            if d.key != HOME_KEY:
                self.dash_defaults[f"disk:{d.key}"] = DISK_SPAN
        self.web_cards = {}
        saved = load_webcards(ctrl.settings)
        for d in saved:
            self.dash_defaults[d["id"]] = WEB_SPAN
        self.dash.layout_data = load_layout(ctrl.settings, self.dash_defaults)
        for d in saved:
            self._attach_webcard(d, store=False)
        if not self.gpu.vendor:
            self.dash.extra_hidden.add("gpu")
        if not self.c_cool.client.is_alive():
            self.dash.extra_hidden.add("cooling")
        self.dash.extra_hidden.add("phone")                    # csak csatlakozott telefonnál (refresh_phone)

        # egyszeri átállás: az Átvitelek és letöltések alapból kétszer olyan széles (3 → 6); ha valaki
        # a régi alapméreten hagyta, az övé is kiszélesedik, a kézzel beállított méreteket nem bántja
        st = ctrl.settings
        if not st.value("home/hist_wide_v2", False, type=bool):
            st.setValue("home/hist_wide_v2", True)
            if self.dash.layout_data["span"].get("history") == 3:
                self.dash.layout_data["span"]["history"] = 6
                save_layout(st, self.dash.layout_data)
        self.dash.scroll = self.home_scroll
        self.dash.load_positions()
        self.dash.changed.connect(self._dash_changed)
        lay.addWidget(self.edit_bar)
        lay.addWidget(self.dash)
        lay.addStretch(1)

        if styled:
            self.setStyleSheet(home_style(ctrl.opt("glass", True), theme=self._glass_theme()))

        # időzítők: gépadatok 2 mp-enként, de csak amíg a Kezdőlap látszik (run)
        self.paused = False                          # asztali mód: „Háttér szüneteltetése”
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        # az óra addig jár, amíg látszik: asztali módban a fejléc minden oldalon ott van, és a háttér szünetelhet.
        # Csak percváltáskor szól; pontos időzítő kell, a szokásos 3 mp-et is tévedhetne.
        self.clock_timer = QTimer(self, singleShot=True, timerType=Qt.TimerType.PreciseTimer)
        self.clock_timer.timeout.connect(self.show_time)
        self.date.installEventFilter(self)
        self.alert_timer = QTimer(self)               # figyelmeztetések a háttérben is (1 perc)
        self.alert_timer.timeout.connect(self.check_alerts)
        self.alert_timer.start(60000)
        self.fetcher = WeatherFetcher(ctrl.settings, self)
        self.fetcher.done.connect(self._weather_done)
        self.w_timer = QTimer(self)
        self.w_timer.timeout.connect(self._weather_due)
        self.w_timer.start(WEATHER_MS[self._eco()])
        self._weather_late = self._calendar_late = False       # rejtve lejárt: megjelenéskor frissül (tick)
        self.updates, self.upd_err, self.upd_busy = None, "", False
        self.upd_bridge = _UpdBridge()
        self.upd_bridge.done.connect(self._updates_done)
        self.u_timer = QTimer(self)
        self.u_timer.timeout.connect(self.check_updates)
        self.u_timer.start(2 * 60 * 60 * 1000)                # kétóránként
        QTimer.singleShot(8000, self.check_updates)           # induláskor kis késéssel
        self.health_bridge = _HealthBridge()
        self.health_bridge.done.connect(self._health_done)
        self.health_busy = False
        self.h_timer = QTimer(self)
        self.h_timer.timeout.connect(self.check_health)
        self.h_timer.start(30 * 60 * 1000)                     # lemezek egészsége: félóránként
        QTimer.singleShot(20000, self.check_health)
        history_bus().changed.connect(self.refresh_history)
        dl = getattr(ctrl, "downloads", None)
        if dl is not None:                                     # új / eltűnt / kész letöltés: azonnal
            for sig in (dl.added, dl.removed, dl.completed):
                sig.connect(lambda *_: self.refresh_history())
        self.cal_timer = QTimer(self)
        self.cal_timer.timeout.connect(self.cal_fetcher.fetch)
        self.cal_timer.start(15 * 60 * 1000)                   # Google Naptár: 15 percenként
        self.alert_timer.timeout.connect(self.check_reminders)  # emlékeztetők: percenként
        QTimer.singleShot(3000, self.cal_fetcher.fetch)

        # régebbi verzióról jövőknek: ha még nincs elmentett város, a legutóbb mutatott marad
        st = ctrl.settings
        if not st.contains("weather/city") and self.fetcher.cached():
            st.setValue("weather/city", self.fetcher.cached().get("place", ""))
        cached = self.fetcher.cached()
        if not self.city():
            self.w_place.setText("Időjárás")
            self.w_desc.setText("Add meg a városodat: ⚙ Beállítások → Kezdőlap")
        elif cached:
            self._show_weather(cached)
        else:
            self.w_place.setText(self.city())
            self.w_desc.setText("Időjárás betöltése…")
        self.refresh_weather()
        self.refresh_history()
        self.refresh_calendar()
        self.rebuild_disks(force=True)
        self.reflow_timer = QTimer(self, singleShot=True)
        self.reflow_timer.timeout.connect(self._reflow)
        self.home_scroll.viewport().installEventFilter(self)
        from .kis_merok import KisMerok
        self.minis = self.dash.minis = KisMerok(ctrl, self)
        self._reflow()
        self.tick()

    # --- segédek
    def _muted(self, text) -> QLabel:
        lbl = QLabel(text)
        lbl.setProperty("muted", True)
        return lbl

    def _cooling_avail(self, alive: bool):
        was_hidden = "cooling" in self.dash.extra_hidden
        if alive:
            self.dash.extra_hidden.discard("cooling")
        else:
            self.dash.extra_hidden.add("cooling")
        if was_hidden != ("cooling" in self.dash.extra_hidden):
            self._reflow()

    def city(self) -> str:
        return str(self.ctrl.settings.value("weather/city", "") or "")

    def _glass_theme(self):
        st = self.ctrl.settings
        return st.value("glass/theme", DEFAULT_THEME, type=str) if st.value("glass/mode", "theme") == "theme" else ""

    def apply_style(self, glass: bool):
        self.setStyleSheet(home_style(glass, theme=self._glass_theme()))
        # a jobb felső gombok ikonjai egyszer, induláskor készülnek: világos/sötét váltáskor
        # újra kell rajzolni őket, különben sötét módú (halvány) ikon marad világos háttéren
        color = _hdr_icon_color()
        for b, name in getattr(self, "_hdr_icons", ()):
            b.setIcon(header_icon(name, color, 40))
        self.turbo_btn.set_color(color)
        self.notice_btn.set_color(color)
        if getattr(self, "header_glass", None) is not None:
            self.header_glass.update()
        if hasattr(self, "days"):
            for d in self.days:
                d.update()
        if hasattr(self, "c_cool"):
            self.c_cool.apply_theme()

    def _set_upd_warn(self, on: bool):
        self.upd.setProperty("warn", on)
        self.upd.style().unpolish(self.upd)
        self.upd.style().polish(self.upd)

    def _home_width(self):
        margins = self.home_body_layout.contentsMargins()
        return max(1, self.home_scroll.viewport().width() - margins.left() - margins.right())

    def _wifi_panel_fits(self, span, width):
        return span >= COLS // 2 and width * span >= 390 * COLS

    def _reflow(self):
        width = self._home_width()
        horizontal = QBoxLayout.Direction.LeftToRight
        vertical = QBoxLayout.Direction.TopToBottom
        self.header_layout.setDirection(horizontal if width >= 720 else vertical)
        self.date_layout.setDirection(horizontal if width >= 620 else vertical)
        self.edit_layout.setDirection(horizontal if width >= 900 else vertical)
        self.unpin_btn.setEnabled(bool(self.dash.pinned))
        calendar_span = effective_span(self.dash.layout_data["span"]["calendar"], width)
        self.calendar_layout.setDirection(horizontal if width * calendar_span >= 500 * COLS else vertical)
        self._layout_peripherals(width)
        weather_span = effective_span(self.dash.layout_data["span"]["weather"], width)
        self.weather_details_layout.setDirection(horizontal if width * weather_span >= 500 * COLS else vertical)
        for i, day in enumerate(self.days):
            day.setVisible(width * weather_span >= 470 * COLS or i < 5)
        cpu_span = self.dash.card_span("cpu", self.dash.layout_data["span"]["cpu"], width)
        self._show_charts()
        self.cpu_cores.setVisible(self.dash.chart_on("cpu") and cpu_span >= COLS // 2 and width * cpu_span >= 390 * COLS)
        gpu_span = self.dash.card_span("gpu", self.dash.layout_data["span"]["gpu"], width)
        gpu_wide = gpu_span >= COLS // 2 and width * gpu_span >= 390 * COLS
        self.gpu_details.setVisible(gpu_wide)
        self.gpu_big.setVisible(not gpu_wide)
        net_span = self.dash.card_span("net", self.dash.layout_data["span"]["net"], width)
        self.c_net.set_wifi_expanded(self._wifi_panel_fits(net_span, width))
        clean_span = effective_span(self.dash.layout_data["span"]["clean"], width, self.c_clean.min_card_width)
        clean_direction = horizontal if width * clean_span >= 315 * COLS else vertical
        self.clean_summary_layout.setDirection(clean_direction)
        self.clean_button_layout.setDirection(clean_direction)
        self.dash.place(width)
        self.clean_info.setMaximumHeight(16777215)
        # a Programok, ha egy sorban van más kártyával vagy magasra van állítva: kitölti a magasságot
        prog = self.dash.row_of("programs")
        same_row = [c for c, r, _col, _s in self.dash.placed if prog and r == prog[0] and c != "programs"]
        self.c_procs.set_fill(
            bool(same_row)
            or self.dash.height_of("programs") > 0
            or self.dash.rowspan_of("programs") > 1
        )
        if not self.dash.height_of("programs"):
            self.c_procs.setMinimumHeight(0)

    def equalize_disks(self) -> int:
        return 140

    def apply_chart_style(self, fancy: bool):
        """Élénk/térbeli vagy egyszerű grafikonok (Beállítások → Kezdőlap) – azonnal átrajzol."""
        set_fancy_charts(fancy)
        for w in self.findChildren(Sparkline) + self.findChildren(Donut):
            w.apply_style()
        self._mem_style()
        self._reflow()

    def _show_charts(self):
        """Kártyánként kikapcsolható grafikonok (Szerkesztés → Grafikon); a számok maradnak."""
        self.cpu_line.setVisible(self.dash.chart_on("cpu"))
        self.gpu_line.setVisible(self.dash.chart_on("gpu"))
        self.c_net.show_chart(self.dash.chart_on("net"))
        self._mem_style()
        for cid, card in (("cpu", self.c_cpu), ("gpu", self.c_gpu)):      # a sorok felül maradnak együtt
            card.lay.setAlignment(Qt.AlignmentFlag(0) if self.dash.chart_on(cid) else Qt.AlignmentFlag.AlignTop)
        for key, card in self._disk_by_key.items():
            card.donut.setVisible(self.dash.chart_on(f"disk:{key}"))

    def _mem_style(self):
        """A memória: élénk stílusban gyűrű a számokkal, különben a régi sáv jelmagyarázattal;
        kikapcsolt grafikonnal csak a számok."""
        fancy = FANCY_CHARTS[0]
        chart = not hasattr(self, "dash") or self.dash.chart_on("mem")
        self.mem_ring.setVisible(chart)
        self.mem_ring_row.setVisible(fancy or not chart)
        self.mem_bar.setVisible(chart and not fancy)
        self.mem_legend.setVisible(chart and not fancy)

    def eventFilter(self, watched, event):
        if watched is self.date:
            if event.type() == event.Type.Show:
                self.show_time()
            elif event.type() == event.Type.Hide:
                self.clock_timer.stop()
        elif watched is self.home_scroll.viewport() and event.type() == event.Type.Resize:
            if event.size().width() != event.oldSize().width() or hasattr(self.dash, "viewport_height"):
                self.reflow_timer.start(40)
        return super().eventFilter(watched, event)

    # --- testreszabás (szerkesztés mód)
    def set_editing(self, on: bool):
        self.edit_bar.setVisible(on)
        self.dash.set_editing(on)
        self._reflow()
        if on:
            self.dash.set_editing(True)
        if self.edit_btn.isChecked() != on:
            self.edit_btn.setChecked(on)

    def _dash_changed(self):
        self._reflow()
        if self.dash.editing:
            self.dash.set_editing(True)              # az új / visszahozott kártyák is kapjanak réteget

    def _dash_reset(self):
        if confirm(self.window(), "Visszaállítod a Kezdőlap eredeti elrendezését?\n"
                                  "(sorrend, méretek, és a rejtett kártyák is visszajönnek)"):
            self.dash.reset()

    # --- weblap-kártyák
    def _download_web_video(self, url):
        if self.ctrl.window.downloads_page.add_video(url) is not None:
            self.ctrl.window.select(self.ctrl.window.downloads_index)

    def _attach_webcard(self, data: dict, store: bool = True) -> "WebCard":
        card = WebCard(data, settings=self.ctrl.settings)
        download_handler = getattr(self.ctrl, "on_download", None)
        if download_handler is not None:
            card.download_requested.connect(download_handler)
        card.video_requested.connect(self._download_web_video)
        card.home_width_requested.connect(self._set_home_web_width)
        card.changed.connect(self._webcard_changed)
        card.page_changed.connect(self.web_page_changed)
        card.remove_requested.connect(self.remove_webcard)
        self.web_cards[data["id"]] = card
        self.dash.add_card(data["id"], card, data["title"], WEB_SPAN, store=store)
        return card

    def _save_webcards(self):
        save_webcards(self.ctrl.settings, [c.data for c in self.web_cards.values()])

    def add_webcard(self, url: str, title: str = "", panel_pct: int = PANEL_PCT_DEFAULT) -> "WebCard":
        """Új weblap-kártya a Kezdőlap végére. ValueError: nem weblap."""
        data = new_webcard(url, title, panel_pct=panel_pct)
        dash = self.dash
        if dash.viewport_height >= 200 and dash.width() > 0:
            cid = data["id"]
            width = max(1, round(dash.width() * data["panel_pct"] / 100))
            height = dash.viewport_height
            if self.edit_bar.isVisible():
                height += self.edit_bar.height() + self.home_body_layout.spacing()
            data["height"] = min(8192, height)
            dash.positions[cid] = (dash.width() - width, 0)
            dash.web_widths[cid] = width
            dash.moved.append(cid)
            dash.save_positions()
        card = self._attach_webcard(data)
        self._save_webcards()
        return card

    def new_webcard(self):
        r = ask_webcard(self.window())
        if r:
            self.add_webcard(*r)
            self.home_scroll.verticalScrollBar().setValue(0)

    def _set_home_web_width(self, cid, pct):
        """A Kezdőlap a jobb paneltől eltérően pixelben menti a szélességet."""
        dash = self.dash
        if cid not in self.web_cards or dash.width() <= 1:
            return
        card = self.web_cards[cid]
        width = max(1, round(dash.width() * pct / 100))
        x, y = dash.positions.get(cid, (card.x(), card.y()))
        right = x + dash.web_widths.get(cid, card.width())
        dash.positions[cid] = (max(0, min(right, dash.width()) - width), y)
        dash.web_widths[cid] = width
        if cid in dash.moved:
            dash.moved.remove(cid)
        dash.moved.append(cid)
        dash.save_positions()

    def _webcard_changed(self, data: dict):
        self.dash.rename_card(data["id"], data["title"])
        self.web_title_changed.emit()
        self._save_webcards()
        self._reflow()

    def current_webcard(self):
        """A jobb panelen lévő, legutóbb használt vagy a jobb szélső látható webkártya."""
        ids = [cid for cid in self.dash.visible_ids() if cid in self.web_cards]
        if not ids:
            return None
        panel = getattr(self.window(), "web_panel", None)
        selected = panel.selected if panel is not None else None
        if selected not in ids:
            selected = max(ids, key=lambda cid: self.web_cards[cid].geometry().center().x())
        return self.web_cards[selected]

    def remove_webcard(self, cid: str):
        card = self.web_cards.pop(cid, None)
        if card is None:
            return
        self.dash.remove_card(cid)
        card.shutdown()
        card.forget_tabs()
        card.deleteLater()
        self._save_webcards()

    def _fill_hidden(self):
        m = self.hidden_btn.menu()
        m.clear()
        ids = self.dash.hidden_ids()
        if not ids:
            a = m.addAction("Nincs rejtett kártya")
            a.setEnabled(False)
            return
        for cid in ids:
            m.addAction(f"Visszahozás: {self.dash.cards[cid][1]}", lambda c=cid: self.dash.show_card(c))

    def showEvent(self, e):
        super().showEvent(e)
        self.run()
        if self.paused:
            self.tick()                              # szünetelő háttérnél is friss adatokkal jelenjen meg
        if (not self.fetcher.cached() or time.time() - (self.fetcher.cached() or {}).get("fetched", 0)
                > WEATHER_MS[self._eco()] / 1000):
            self.refresh_weather()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    def _eco(self) -> bool:
        from .profil import eco
        return eco(self.ctrl.settings)

    def run(self, *_):
        """A gépadatok mérése csak addig jár, amíg a Kezdőlap tényleg látszik, és nincs szüneteltetve."""
        if self.paused or not on_screen(self):
            self.timer.stop()
            return
        from .profil import pace as interval
        pace = interval(self.ctrl.settings)
        if not self.timer.isActive():
            self.tick()
            self.timer.start(pace)
        elif self.timer.interval() != pace:
            self.timer.setInterval(pace)

    def screen_changed(self, *_):
        """A főablak eltűnt vagy előkerült (minimalizálás, tálca, másik asztal)."""
        self.run()
        for card in self.web_cards.values():
            card._video_pace()
        if on_screen(self.date):
            self.show_time()
        else:
            self.clock_timer.stop()

    def set_pace(self):
        """Az Energiatakarékos mód átállítása után."""
        self.run()
        if self.w_timer.interval() != WEATHER_MS[self._eco()]:
            self.w_timer.start(WEATHER_MS[self._eco()])

    def _weather_due(self):
        if on_screen(self):
            self.refresh_weather()
        else:
            self._weather_late = True

    # --- frissítés
    def _nvme_latest(self):
        """A legutóbbi NVMe-hőfokok. Háttérszál olvassa, legfeljebb 10 mp-enként: egy energiatakarékos
        állapotból ébredő SSD-nél a hőmérő olvasása 1 mp-nél is tovább tarthat."""
        if not getattr(self, "_nvme_busy", False) and time.monotonic() - getattr(self, "_nvme_at", -1e9) > 10:
            self._nvme_busy = True

            def work():
                try:
                    self._nvme_last = nvme_temps()
                finally:
                    self._nvme_at = time.monotonic()
                    self._nvme_busy = False
            threading.Thread(target=work, name="kapocs-nvme", daemon=True).start()
        return getattr(self, "_nvme_last", {})

    def _gpu_latest(self):
        """A legutóbbi GPU-minta; NVIDIA-nál háttérszál méri, mert az nvidia-smi megakasztaná az ablakot."""
        if self.gpu.vendor != "NVIDIA":
            return self.gpu.sample()
        if not getattr(self, "_gpu_busy", False):
            self._gpu_busy = True

            def work():
                try:
                    self._gpu_last = self.gpu.sample()
                finally:
                    self._gpu_busy = False
            threading.Thread(target=work, name="kapocs-gpu", daemon=True).start()
        return getattr(self, "_gpu_last", None) or dict.fromkeys(
            ("load", "temp", "vram_used", "vram_total", "fan_rpm", "fan_pct"))

    def show_time(self):
        """A köszöntés, a dátum és az óra; amíg látszik, a következő percváltáskor újra szól."""
        now = datetime.now()
        if on_screen(self.date):
            self.clock_timer.start(60020 - now.second * 1000 - now.microsecond // 1000)
        name = str(self.ctrl.settings.value("home/name", "") or "") or user_first_name()
        self.hello.setText(f"{nyelv.tr(greeting(now.hour))}{', ' + name if name else ''}!")
        week = now.isocalendar()[1]
        if nyelv.language != "hu":
            self.date.setText(nyelv.date_text(now, week))
            return
        self.date.setText(f"{HU_DAYS[now.weekday()].capitalize()}, {HU_MONTHS[now.month - 1]} "
                          f"{now.day}. · {week}. hét · {now:%H:%M}")

    def tick(self):
        self.show_time()
        c = self.cpu.sample()
        self.cpu_cores.set_loads(self.cpu.per_core)
        if c is not None:
            self.cpu_line.push(c)
            ghz = cpu_freq()
            extra = (f" <span style='font-size:14px;font-weight:400'>· {fmt_ghz(ghz)}</span>"
                     if ghz else "")
            self.cpu_big.setText(f"{c:.0f}%{extra}")
        t = cpu_temp()
        self.cpu_details.set_values({
            "temp": f"{t:.0f} °C" if t is not None else "–",
            "uptime": fmt_uptime(system_uptime()),
        })
        fans = board_fans()
        by_key = {f["key"]: f["rpm"] for f in fans}
        cpu_key, case_keys = fan_choice(self.ctrl.settings, fans)
        cpu_rpm = rpm_text([by_key.get(cpu_key)])
        self.cpu_name.setText(cpu_model() + (f"  ·  {cpu_rpm}" if cpu_rpm else ""))
        case_rpm = rpm_text([by_key.get(k) for k in case_keys])

        if self.gpu.vendor:
            g = self._gpu_latest()
            self.gpu_details.set_sample(g)
            if g["load"] is not None:
                self.gpu_line.push(g["load"])
                lbl = "" if self.gpu.load_label == "terhelés" else \
                    " <span style='font-size:14px;font-weight:400'>órajel</span>"
                self.gpu_big.setText(f"{g['load']:.0f}%{lbl}")
            else:
                self.gpu_big.setText("–")
            self.c_gpu.side.setText(f"{g['temp']:.0f} °C" if g["temp"] else "")
            fan = (rpm_text([g["fan_rpm"]]) if g.get("fan_rpm") is not None
                   else f"ventilátor: {g['fan_pct']:.0f}%" if g.get("fan_pct") is not None else "")
            name = self.gpu.name or "Videókártya"     # az nvidia-smi később adja meg a pontos nevet
            self.gpu_name.setText(name + (f"  ·  {fan}" if fan else ""))
            if g["vram_total"]:
                self.c_gpu.title.setToolTip(f"Videómemória: {human_size(g['vram_used'] or 0)} / "
                                            f"{human_size(g['vram_total'])}")

        total, used, cache = memory()
        if total:
            self.mem_total.setText(tr(f"{human_size(total)} összesen") + (f"  ·  {case_rpm}" if case_rpm else ""))
            self.mem_total.setToolTip("RPM: a ház ventilátorai (Beállítások → Kezdőlap)" if case_rpm else "")
            self.mem_big.setText(f"{human_size(used)}")
            rt = ram_temps()
            pct = f"{100 * used / total:.0f}%"
            self.c_mem.side.setText(f"{pct} · {max(rt):.0f} °C" if rt else pct)
            self.c_mem.side.setToolTip(
                "Modulonként: " + ", ".join(f"{t:.0f} °C" for t in rt) if rt else
                "A memória hőfoka nem olvasható. DDR5 esetén:  sudo modprobe spd5118")
            self.mem_bar.set(used / total, cache / total)
            self.mem_ring.set(100 * used / total, extra=100 * cache / total)
            free = max(0, total - used - cache)
            self.mem_ring_text.setText(
                f"<span style='color:#FF7A00'>■</span> használt <b>{human_size(used)}</b><br>"
                f"<span style='color:#E8C46A'>■</span> gyorsítótár <b>{human_size(cache)}</b><br>"
                f"<span style='color:#9AA3AE'>■</span> szabad <b>{human_size(free)}</b>")

        rates = self.net.sample()
        self.c_net.set_sample(self.net.iface, rates)

        self.c_cool.request_refresh()
        self.rebuild_disks()
        temps = self._nvme_latest()
        for dc in self.disk_cards:
            dc.refresh(temps)
        self.refresh_history()                  # a folyamatban lévő átvitelek és letöltések állása
        self.refresh_devices()
        self.proc_feed.request()
        if self._calendar_late:
            self.refresh_calendar_list()
        if self._weather_late:
            self._weather_late = False
            self.refresh_weather()

    def rebuild_disks(self, force=False):
        drives = [d for d in mounted_drives() if d.key != HOME_KEY]
        sig = [(d.key, d.label, d.usable) for d in drives]
        if sig == self.disk_sig and not force:
            return
        self.disk_sig = sig
        wanted = {d.key for d in drives}
        for key in list(self._disk_by_key):
            if key not in wanted:
                dc = self._disk_by_key.pop(key)
                cid = f"disk:{key}"
                self.dash.cards.pop(cid, None)
                self.dash.defaults.pop(cid, None)
                ov = self.dash.overlays.pop(cid, None)
                if ov is not None:
                    ov.deleteLater()
                self.dash.grid.removeWidget(dc)
                dc.deleteLater()
        ordered = []
        for d in drives:
            cid = f"disk:{d.key}"
            dc = self._disk_by_key.get(d.key)
            if dc is None:
                dc = DiskCard(self, d)
                self._disk_by_key[d.key] = dc
                self.dash.add_card(cid, dc, d.label, DISK_SPAN, store=False)
            else:
                self.dash.rename_card(cid, d.label)
            ordered.append(dc)
        self.disk_cards = ordered
        temps = self._nvme_latest()
        for dc in self.disk_cards:
            dc.refresh(temps)
        self._reflow()
        if self.dash.editing:
            self.dash.set_editing(True)

    def open_drive(self, drive):
        w = self.ctrl.window
        for i, d in w.drive_ids.items():
            if d.key == drive.key:
                w.select(i)
                return
        w.files_page.pane().open_drive(drive)   # nincs a sávban: akkor is megnyitja
        w.stack.setCurrentIndex(w.files_index)
        w._mark_pane_drive()

    def refresh_phone(self):
        """Csatlakozott telefon (KDE Connect) – 10 mp-enként; a saját kártyája csak ilyenkor látszik."""
        self.kdc_tick = (self.kdc_tick + 1) % 5
        if self.kdc_tick != 1:
            return
        devs = self.ctrl.kdc.devices()
        had = self.phone_id is not None
        if not devs:
            self.phone_id = None
            if had:
                self.dash.extra_hidden.add("phone")
                self._dash_changed()
            return
        d = devs[0]
        self.phone_id = d["id"]
        self.c_phone.title.setText(f"<b>{_html.escape(str(d['name']))}</b>")
        pm = lucide_pixmap("tablet" if d.get("type") == "tablet" else "smartphone", 18, "#5D6166", 2)
        if pm is not None and self.c_phone.lay.itemAt(0) and self.c_phone.lay.itemAt(0).layout():
            ic = self.c_phone.lay.itemAt(0).layout().itemAt(0).widget()
            if isinstance(ic, QLabel):
                ic.setPixmap(pm)
        self.phone_status.set(d)
        if not had:
            self.dash.extra_hidden.discard("phone")
            self._dash_changed()
        # a felső sor akku-chipje is azonnal kövesse (töltőre tétel / levétel), ne csak percenként
        sig = [(x.get("name"), x.get("charge"), bool(x.get("charging"))) for x in devs]
        if sig != getattr(self, "kdc_sig", None):
            self.kdc_sig = sig
            others = [p for p in getattr(self, "periph_last", []) if p.get("kind") not in ("smartphone", "tablet")]
            self._periph_done(others, kdc_devs=devs)   # a friss listával (ne kérdezzen még egyszer)

    def _phone_send(self):
        if not self.phone_id:
            return
        paths = pick(self.ctrl, self.window(), "Fájlok küldése a telefonra", "files")
        if paths:
            self.ctrl.kdc.share(self.phone_id, paths)

    def refresh_devices(self):
        self.refresh_phone()
        core = self.ctrl.ls_core
        devs = sorted(core.devices.values(), key=lambda d: d.alias.lower()) if core else []
        sig = (core is not None, [(d.fingerprint, d.alias) for d in devs])
        if sig == self.dev_sig:
            return
        self.dev_sig = sig
        while self.dev_row.count():
            it = self.dev_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for d in devs[:6]:
            self.dev_row.addWidget(DeviceChip(self.ctrl, d))
        self.dev_row.addStretch(1)
        self.dev_empty.setVisible(not devs)
        self.dev_empty.setText("A Fájlküldés wifin ki van kapcsolva (Beállítások)." if core is None else
                               "Most nincs látható eszköz. Nyisd meg a LocalSendet a telefonon.")

    # Az ikon színe: türkiz – wifin (telefon, közeli gép); narancs – folyamatban (neten, letöltés);
    # zöld / kék – kész fogadás / küldés neten.
    def active_transfers(self) -> list:
        """A folyamatban lévő átvitelek: fájlküldés neten és wifin, valamint a letöltések."""
        out = []
        w = getattr(self.ctrl, "window", None)
        for page, kind, idx in ((getattr(w, "remote_page", None), "tavoli", "remote_index"),
                                (getattr(w, "nearby_page", None), "kozeli", "nearby_index")):
            if page is None:
                continue
            for c in page.cards.cards():
                if getattr(c, "ended", True) or getattr(c, "cancelled", False):
                    continue
                bar = c.bar
                pct = int(100 * bar.value() / bar.maximum()) if bar.maximum() > 0 else -1
                send = c.mode == "send"
                if kind == "tavoli":
                    name = os.path.basename(os.path.normpath(c.path)) if c.path else "Fogadás kóddal"
                    peer = "neten"
                else:
                    name = c.summary.text().split("  –  ")[0] or ("Küldés" if send else "Fogadás")
                    peer = c.peer
                key = f"{kind}:{id(c)}"
                eta = self._eta_from_pct(key, pct)
                out.append(dict(key=key, kind=kind, dir="out" if send else "in", name=name, peer=peer, pct=pct,
                                extra=clock_time(eta) if eta >= 0 else "",
                                page=getattr(w, idx, None)))
        dl = getattr(self.ctrl, "downloads", None)
        for d in (dl.items if dl is not None else []):
            if d.state not in ("queued", "running", "waiting", "paused"):
                continue
            pct = int(100 * d.done / d.total) if d.total else -1
            extra = {"queued": "sorban áll", "waiting": "újrapróbálás…", "paused": "szünetel"}.get(d.state)
            if extra is None:                                   # fut: sebesség és hátralévő idő
                eta = d.eta()
                extra = " · ".join(([f"{human_size(d.speed)}/s"] if d.speed else [])
                                   + ([clock_time(eta)] if eta >= 0 else []))
            out.append(dict(key=f"dl:{d.id}", kind="letoltes", dir="in", name=d.name or "Letöltés", peer="",
                            pct=pct, extra=extra, page=getattr(w, "downloads_index", None)))
        live = {a["key"] for a in out}
        self._prog_seen = {k: v for k, v in self._prog_seen.items() if k in live}
        return out

    def _eta_from_pct(self, key: str, pct: int) -> float:
        """Hátralévő idő a százalék változásából (a wormhole- és wifis átvitelekhez). -1: még nem tudni."""
        now = time.time()
        if pct < 0:
            return -1
        t0, p0 = self._prog_seen.setdefault(key, (now, pct))
        if pct <= p0 or now - t0 < 3:
            return -1
        return (100 - pct) * (now - t0) / (pct - p0)

    def refresh_history(self):
        """Felül a folyamatban lévők (narancs), alattuk a korábbiak. Ha csak a számok változnak,
        a sorokat helyben frissíti (nem villog, és a kijelölés is megmarad)."""
        active = self.active_transfers()
        hist = load_history()[:max(3, 6 - len(active))]
        rows = []
        for a in active:
            way = "↓" if a["dir"] == "in" else "↑"
            bits = [f"{a['pct']}%" if a["pct"] >= 0 else "folyamatban"] + ([a["extra"]] if a["extra"] else [])
            details = f"{way} " + (f"{a['peer']} · " if a["peer"] else "") + " · ".join(bits)
            color = WIFI_COLOR if a["kind"] == "kozeli" else "#D68910"
            rows.append((a["key"], "download" if a["dir"] == "in" else "upload", color, (a["name"], details),
                         "Folyamatban – dupla kattintásra megnyílik az oldala", ("active", a["page"])))
        for h in hist:
            when = datetime.fromtimestamp(h.get("t", 0))
            day = "ma" if when.date() == datetime.now().date() else f"{when:%m.%d.}"
            way = "↓" if h.get("dir") == "in" else "↑"
            rows.append((f"h:{h.get('t')}", "download" if h.get("dir") == "in" else "upload",
                         WIFI_COLOR if h.get("kind") == "kozeli"
                         else "#1E8449" if h.get("dir") == "in" else "#1D6FA5",
                         (str(h.get("name") or ""), f"{way} {h.get('peer', '')} · {day} {when:%H:%M}"),
                         h.get("path", ""), ("hist", h.get("path", ""), h.get("t", 0))))
        keys = [r[0] for r in rows]
        if keys == self._hist_keys:
            for i, r in enumerate(rows):
                it = self.hist_list.item(i)
                if it is not None:
                    self._set_history_text(it, r[3])
        else:
            self._hist_keys = keys
            self.hist_list.clear()
            for _key, icon, color, parts, tip, data in rows:
                it = QListWidgetItem(lucide_icon(icon, color), "")
                self._set_history_text(it, parts)
                it.setToolTip(plain_html(f"{parts[0]}\n{tip}" if tip else parts[0]))
                it.setData(Qt.ItemDataRole.UserRole, data)
                self.hist_list.addItem(it)
        self.hist_list.setVisible(bool(rows))
        self.hist_empty.setVisible(not rows)
        self.c_hist.side.setVisible(bool(hist))

    @staticmethod
    def _set_history_text(item, parts):
        if item.data(TransferHistoryDelegate.PartsRole) != parts:
            item.setData(TransferHistoryDelegate.PartsRole, parts)
            item.setText("   ".join(parts))

    def _clear_hist(self):
        if not load_history():
            return
        ok = QMessageBox.question(
            self, APP_NAME, "Törlöd a korábbi átvitelek és letöltések listáját?\n\n"
            "A fájlok megmaradnak, csak a listából tűnnek el. A folyamatban lévőket nem érinti.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if ok == QMessageBox.StandardButton.Yes:
            clear_history()

    def _open_data(self, data):
        if not data:
            return
        if data[0] == "active":
            if data[1] is not None:
                self.ctrl.show_window(data[1])
            return
        path = data[1]
        if path and os.path.exists(path):
            open_file(path)
        else:
            QMessageBox.information(self, APP_NAME, "Ez a fájl már nincs meg ezen a helyen.")

    def _open_hist(self, item):
        self._open_data(item.data(Qt.ItemDataRole.UserRole))

    def _hist_menu(self, pos):
        item = self.hist_list.itemAt(pos)
        if not item:
            return
        data = item.data(Qt.ItemDataRole.UserRole)     # a lista közben frissülhet: az adatot fogjuk meg
        m = QMenu(self)
        if data[0] == "active":
            m.addAction("Megnyitás a saját oldalán", lambda: self._open_data(data))
        else:
            from .kozeli import show_inside
            path, t = data[1], data[2]
            m.addAction("Megnyitás", lambda: self._open_data(data))
            m.addAction("Mappa megnyitása",
                        lambda: show_inside(self.window(), path if os.path.exists(path)
                                            else os.path.dirname(path) or save_dir()))
            m.addSeparator()
            m.addAction("Eltávolítás a listából", lambda: remove_history(t))
            m.addAction("Lista törlése…", self._clear_hist)
        m.exec(self.hist_list.viewport().mapToGlobal(pos))

    # --- naptár
    def all_events(self):
        return sorted(self.cal_events + local_reminders(self.ctrl.settings), key=ev_sort_key)

    def refresh_calendar(self):
        marks = {}
        for e in self.all_events():
            g, l_ = marks.get(ev_date(e), (False, False))
            marks[ev_date(e)] = (g or e.get("src") != "local", l_ or e.get("src") == "local")
        self.month.set_marks(marks)
        self.refresh_calendar_list()

    def refresh_calendar_list(self):
        self._calendar_late = False
        sel = self.month.selected
        today = _dt_date.today()
        start = sel if sel != today else today
        now = datetime.now()
        items = [e for e in self.all_events() if ev_date(e) >= start and not (
            ev_date(e) == today and not e.get("allday") and isinstance(e["start"], datetime)
            and e["start"] < now - _dt_td(hours=1))][:12]
        self.cal_head.setText("<b>Emlékeztetők</b>" if sel == today else f"<b>{day_label(sel)}-től</b>")
        self.cal_list.clear()
        last_day = None
        for e in items:
            d = ev_date(e)
            if d != last_day:
                hdr = QListWidgetItem(day_label(d))
                f = hdr.font()
                f.setBold(True)
                hdr.setFont(f)
                hdr.setFlags(Qt.ItemFlag.ItemIsEnabled)          # nem jelölhető ki, de nem is szürke
                self.cal_list.addItem(hdr)
                last_day = d
            when = "" if e.get("allday") else f"{e['start']:%H:%M}  "
            it = QListWidgetItem(lucide_icon("bell" if e.get("src") == "local" else "calendar",
                                             "#E67E22" if e.get("src") == "local" else "#3D8BD9"),
                                 f"{when}{e['title']}")
            it.setData(Qt.ItemDataRole.UserRole, e)
            if e.get("where"):
                it.setToolTip(e["where"])
            self.cal_list.addItem(it)
        if not items:
            it = QListWidgetItem(tr("Nincs közelgő esemény."))
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.cal_list.addItem(it)
        if self.cal_writer.busy:
            self.cal_status.setText("Mentés a Google Naptárba…")
        elif self.cal_err:
            self.cal_status.setText(f"⚠ Google Naptár: {self.cal_err}")
        elif not self.cal_fetcher.urls() and not linked():
            self.cal_status.setText("Google Naptár: ⚙ Beállítások → Kezdőlap")
        else:
            self.cal_status.setText("")

    def _cal_done(self, events, err):
        if self.cal_fetcher.again:             # közben mentettünk valamit: ez a lista már elavult
            self.cal_fetcher.again = False
            self.cal_fetcher.fetch()
            return
        if events is not None:
            self.cal_events = events
        self.cal_err = err if events is None else self.cal_fetcher.script_err
        self.refresh_calendar()

    def add_reminder(self, day, event=None, error=""):
        dlg = ReminderDialog(day, self.window(), google=linked(), event=event, error=error)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data = dlg.event_data()
        if data["src"] == "google":
            self._cal_send("uj", data)
            return
        save_local_reminders(self.ctrl.settings, local_reminders(self.ctrl.settings) + [data])
        self.refresh_calendar()

    def edit_event(self, old, event=None, error=""):
        dlg = ReminderDialog(ev_date(old), self.window(), google=True, event=event or old, edit=True, error=error)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._cal_send("modosit", dlg.event_data(), old)

    def delete_event(self, e):
        extra = " Az ismétlődő eseménynek csak ez az alkalma törlődik." if e.get("rec") else ""
        box = QMessageBox(QMessageBox.Icon.Question, f"Esemény törlése – {APP_NAME}",
                          f"Törlöd a Google Naptárból: {e['title']} ({day_label(ev_date(e))})?{extra}",
                          parent=self.window())
        box.setTextFormat(Qt.TextFormat.PlainText)
        yes = box.addButton("Törlés", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole))
        box.exec()
        if box.clickedButton() is yes:
            self._cal_send("torol", None, e)

    def _cal_send(self, what, event=None, old=None):
        self.cal_writer.send(what, event, old)
        self.refresh_calendar_list()

    def _cal_written(self, what, event, old, new, err):
        self.cal_writer.busy -= 1
        if err:
            self.refresh_calendar_list()
            text = f"Nem sikerült a Google Naptárba menteni: {err}."
            if what == "uj":                   # a beírt adatok nem vesznek el
                self.add_reminder(ev_date(event), event, text)
            elif what == "modosit":
                self.edit_event(old, event, text)
            else:
                QMessageBox.warning(self.window(), APP_NAME, f"Nem sikerült törölni: {err}.")
            return
        gone = [x for x in (old, new) if x]
        self.cal_events = [e for e in self.cal_events if not any(same_event(e, x) for x in gone)]
        if new:
            self.cal_events.append(new)
        self.cal_fetcher.store(self.cal_events)
        self.refresh_calendar()
        self.cal_fetcher.fetch()

    def link_calendar(self):
        CalendarLinkDialog(self.window()).exec()
        self.calendar_source_changed()

    def calendar_source_changed(self):
        if not linked():
            self.cal_events = [e for e in self.cal_events if not e.get("script")]
            self.cal_fetcher.store(self.cal_events)
        self.cal_err = ""
        self.refresh_calendar()
        self.cal_fetcher.fetch()

    def _cal_menu(self, pos):
        it = self.cal_list.itemAt(pos)
        e = it.data(Qt.ItemDataRole.UserRole) if it else None
        if not e:
            return
        m = QMenu(self)
        if e.get("src") == "local":
            m.addAction("Emlékeztető törlése", lambda: self._del_reminder(e))
        elif e.get("script") and e.get("own") and linked():
            only = " (csak ez az alkalom)" if e.get("rec") else ""
            m.addAction(f"Szerkesztés…{only}", lambda: self.edit_event(e))
            m.addAction(f"Törlés a Google Naptárból…{only}", lambda: self.delete_event(e))
        else:
            a = m.addAction("Ez az esemény itt csak olvasható")
            a.setEnabled(False)
            if not linked():
                m.addAction("Írás a Google Naptárba…", self.link_calendar)
        m.exec(self.cal_list.viewport().mapToGlobal(pos))

    def _del_reminder(self, e):
        keep = [x for x in local_reminders(self.ctrl.settings) if x.get("id") != e.get("id")]
        save_local_reminders(self.ctrl.settings, keep)
        self.refresh_calendar()

    def check_reminders(self):
        """Értesítés N perccel az esemény előtt; egész napos eseményről reggel 7 után egyszer."""
        mins = int(self.ctrl.settings.value("cal/notify", 10) or 0)
        if not mins:
            return
        now = datetime.now()
        for e in self.all_events():
            key = f"{e.get('src')}|{e.get('uid') or e.get('id')}|{e['start']}"
            if key in self.cal_notified:
                continue
            if e.get("allday"):
                due = ev_date(e) == now.date() and now.hour >= 7
                body = "Ma"
            else:
                left = (e["start"] - now).total_seconds() / 60
                due = 0 <= left <= mins
                body = f"{e['start']:%H:%M}" + (f" · {e['where']}" if e.get("where") else "")
            if due:
                self.cal_notified.add(key)
                title = e["title"] if not self.ctrl.locked else "Esemény"
                self.ctrl._notify(f"🔔 {title}", body, self.ctrl.app_icon, 10000)
        if on_screen(self):
            self.refresh_calendar_list()
        else:
            self._calendar_late = True                      # a listát rejtve fölösleges újraépíteni

    # --- időjárás
    def refresh_weather(self):
        self.fetcher.fetch(self.city())

    def _weather_done(self, data, err):
        if data:
            self._show_weather(data)
        elif err and not self.fetcher.cached():
            self.w_place.setText(self.city())
            self.w_desc.setText(f"⚠ {err}")

    def _show_weather(self, data):
        self.weather.set_forecast(data)
        self.w_place.setText(data.get("place", ""))
        self.w_temp.setText(fmt_temp(data.get("temp")))
        self.w_desc.setText(data.get("desc", ""))
        wind = data.get("wind")
        direction = data.get("wind_direction")
        wind_text = f"{wind * 3.6:.0f} km/h" if wind is not None else "–"
        if wind is not None and direction is not None:
            compass = ("É", "ÉK", "K", "DK", "D", "DNy", "Ny", "ÉNy")
            if nyelv.language != "hu":
                compass = ("N", "NE", "E", "SE", "S", "SW", "W", "NW") if nyelv.language == "en" else (
                    "N", "NO", "O", "SO", "S", "SW", "W", "NW")
            wind_text += f" ({compass[int((direction + 22.5) % 360 // 45)]})"
        humidity, pressure = data.get("humidity"), data.get("pressure")
        values = {
            "feels": fmt_temp(data.get("feels")),
            "wind": wind_text,
            "humidity": f"{humidity:.0f}%" if humidity is not None else "–",
            "pressure": f"{pressure:.0f} hPa" if pressure is not None else "–",
        }
        for key, (label, widget) in self.weather_values.items():
            widget.setText(f"{label}: {values[key]}")
        for i, w in enumerate(self.days):
            days = data.get("days") or []
            w.set(days[i] if i < len(days) else None, i == 0)

    # --- a laptop és a külső eszközök akkuja
    def _kdc_batteries(self, have, devs=None) -> list:
        """A KDE Connecttel párosított telefon / tablet akkuja (a fő szálon: D-Bus). devs: ha a hívó
        épp most kérdezte le, azt használja."""
        out = []
        if devs is None:
            try:
                devs = self.ctrl.kdc.devices()
            except Exception:                               # noqa: BLE001
                return out
        for d in devs:
            pct = d.get("charge")
            if not isinstance(pct, int) or pct < 0 or d.get("name") in have:
                continue
            kind = "tablet" if "tablet" in str(d.get("type", "")).lower() else "smartphone"
            out.append(dict(name=d.get("name") or "Telefon", kind=kind, pct=pct,
                            charging=bool(d.get("charging")), full=pct >= 100 and bool(d.get("charging"))))
        return out

    def refresh_periph(self):
        """Háttérszálon kérdez (a Solaar akár pár másodperc is lehet), az eredmény a _periph_done-ba megy."""
        if getattr(self, "periph_busy", False):
            return
        self.periph_busy = True
        if not hasattr(self, "periph_bridge"):
            self.periph_bridge = _HealthBridge()
            self.periph_bridge.done.connect(self._periph_done)
            self.laptop_bridge = _HealthBridge()
            self.laptop_bridge.done.connect(self._laptop_done)

        def work():
            self.laptop_bridge.emit(laptop_battery())       # előbb ez: a Solaarra ne kelljen várnia
            try:
                devs = peripheral_batteries()
            except Exception:                               # noqa: BLE001 – a Kezdőlap ettől ne álljon le
                devs = []
            self.periph_bridge.emit(devs)
        threading.Thread(target=work, daemon=True).start()

    def _laptop_done(self, battery):
        """A laptop saját akkuja, külön a külső eszközöktől: ha változott, azonnal kiírja."""
        if battery == self.laptop:
            return
        if not self.power_watch and QDBusConnection is not None:
            self.power_watch = True
            # A töltő be- és kihúzását a rendszer jelzi, így nem kell a következő percre várni.
            QDBusConnection.systemBus().connect(
                "org.freedesktop.UPower", "/org/freedesktop/UPower/devices/DisplayDevice",
                "org.freedesktop.DBus.Properties", "PropertiesChanged", self._power_changed)
        self.laptop = battery
        busy = getattr(self, "periph_busy", False)          # a külső eszközök lekérdezése még tarthat
        self._periph_done(getattr(self, "periph_last", []), kdc_devs=[])
        self.periph_busy = busy

    @_pyqtSlot(QDBusMessage or object)                      # QtDBus nélkül is betölthető maradjon
    def _power_changed(self, message):
        changed = message.arguments()[1:2]
        if changed and {"State", "Percentage"} & set(changed[0]):
            threading.Thread(target=lambda: self.laptop_bridge.emit(laptop_battery()), daemon=True).start()

    def _periph_done(self, devs, kdc_devs=None):
        self.periph_busy = False
        devs = [d for d in devs or [] if d["kind"] != "laptop"]
        if self.laptop:
            devs.insert(0, self.laptop)
        devs += self._kdc_batteries([d["name"] for d in devs], kdc_devs)
        self.periph_last = devs
        names = [d["name"] for d in devs]
        for n in list(self.periph_chips):
            if n not in names:
                chip = self.periph_chips.pop(n)
                chip.hide()
                chip.deleteLater()
        for d in devs:
            if d["name"] not in self.periph_chips:
                self.periph_chips[d["name"]] = PeriphChip(self.periph_panel)
            # lemerülőben: egyszer szól (újra, ha közben fel lett töltve)
            key = "periph:" + d["name"]
            if d["pct"] <= 15 and not d.get("charging"):
                if key not in _LOW_WARNED:
                    _LOW_WARNED.add(key)
                    self.ctrl._notify(f"{d['name']}: {d['pct']}%", "Lemerülőben az akku – tedd töltőre!",
                                      self.ctrl.app_icon, 8000)
            elif d["pct"] > 20 or d.get("charging"):
                _LOW_WARNED.discard(key)
        self._layout_peripherals(self._home_width())

    def show_notes(self, tabs):
        self.note_tabs = tabs
        self._layout_peripherals(self._home_width())

    def _layout_peripherals(self, width):
        devices = {d["name"]: d for d in getattr(self, "periph_last", [])}
        chips = [self.periph_chips[name] for name in devices]
        for name, chip in zip(devices, chips):
            chip.set(devices[name], compact=width < 200)
        chips = self.note_tabs + chips

        gap = 8
        chip_widths = [chip.sizeHint().width() for chip in chips]
        inline_width = self.header_left.minimumSize().width() + self.header_right.minimumSize().width()
        inline_width += sum(chip_widths) + gap * (len(chips) + 2)
        inline = width >= 720 and inline_width <= width
        if inline != self.periph_inline:
            old_layout = self.header_layout if self.periph_inline else self.home_body_layout
            old_layout.removeWidget(self.periph_panel)
            if inline:
                self.header_layout.insertWidget(1, self.periph_panel)
            else:
                self.home_body_layout.insertWidget(1, self.periph_panel)
            self.periph_inline = inline

        groups = []
        row_width = 0
        for chip, chip_width in zip(chips, chip_widths):
            if not groups or (not inline and row_width + chip_width > width):
                groups.append([])
                row_width = 0
            groups[-1].append(chip)
            row_width += chip_width + gap
        if groups != self.periph_groups:
            while self.periph_rows.count():
                row = self.periph_rows.takeAt(0).layout()
                while row.count():
                    row.takeAt(0)
                row.deleteLater()
            for group in groups:
                row = QHBoxLayout()
                row.setSpacing(gap)
                for chip in group:
                    row.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
                    chip.show()
                row.addStretch(1)
                self.periph_rows.addLayout(row)
            self.periph_groups = groups
        self.periph_panel.setVisible(bool(chips))

    # --- gép: zárolás, kijelentkezés, újraindítás, leállítás
    POWER_ASK = {
        "lock": "Tényleg zárolod a képernyőt?",
        "logout": "Tényleg kijelentkezel?\nA nem mentett munkák elveszhetnek.",
        "reboot": "Tényleg újraindítod a gépet?\nA nem mentett munkák elveszhetnek.",
        "shutdown": "Tényleg leállítod a gépet?\nA nem mentett munkák elveszhetnek.",
    }

    def _power(self, action):
        if not confirm(self.window(), self.POWER_ASK[action]):
            return
        if not power_action(action):
            QMessageBox.warning(self.window(), APP_NAME, "Ezt most nem sikerült végrehajtani.")

    # --- tisztítás kártya
    def attach_cleaner(self, cleaner):
        self.cleaner = cleaner
        cleaner.measured.connect(self._clean_measured)
        cleaner.cleaned.connect(lambda freed, err: self.clean_info.setText(
            f"✅ {human_size(freed)} szabadult fel." + (f" ⚠ {err}" if err and err != "nopkexec" else "")))

    def _clean_measured(self, items):
        if not items:
            self.clean_big.setText("–")
            self.clean_info.setText("A mérés nem sikerült. Próbáld újra.")
            return
        page = built_page(self.ctrl.window, "clean_page")
        keys = page.keys() if page is not None and page.checks else {i["key"] for i in items if i["default"]}
        self.clean_big.setText(human_size(self.cleaner.total(keys)))
        top = sorted((i for i in items if i["key"] in keys and i["size"]), key=lambda i: -i["size"])[:3]
        self.clean_info.setText(" · ".join(f"{tr(i['name'])} {human_size(i['size'])}" for i in top)
                                or "Nincs mit takarítani. ✨")

    def _quick_clean(self):
        page = getattr(self.ctrl.window, "clean_page", None)
        if page is None or self.cleaner is None:
            return
        if not self.cleaner.items:
            self.cleaner.measure()
            return
        keys = page.keys() if page.checks else {i["key"] for i in self.cleaner.items if i["default"]}
        page.run(keys)

    # --- rendszerfrissítések
    def check_updates(self):
        if self.upd_busy or not self.ctrl.opt("check_updates", True):
            if not self.ctrl.opt("check_updates", True):
                self.upd.hide()
            return
        self.upd.show()
        self.upd_busy = True
        threading.Thread(target=lambda: self.upd_bridge.emit(*check_updates()), daemon=True).start()

    def _update_views(self) -> list:
        """A Kezdőlap kártyája és a jobb oldali ablak: ugyanazt mutatják."""
        return [self.c_upd] + ([self.updates_window] if self.updates_window is not None else [])

    def _update_state(self, text):
        for view in self._update_views():
            view.upd_status.setText(text)

    def _recheck(self):
        self._update_state("Ellenőrzés…")
        self.upd.setText("· frissítések ellenőrzése…")
        self.check_updates()

    def run_update(self):
        if self.ctrl.locked:
            return
        window, mark = self.window(), frissitesablak.TERMINAL["target"]
        if hasattr(window, "desktop_content_row"):               # jobb oldalt, saját füllel
            from .desktop.programablak import arm_quick_launch
            if arm_quick_launch(window, frissitesablak.TERMINAL):
                return                                           # már fut: a meglévőt hozta elő
        if open_terminal(update_command(), mark):
            self._update_state("A frissítés a terminálban fut. Utána a lista magától frissül.")
            QTimer.singleShot(5 * 60 * 1000, self.check_updates)
        else:
            QMessageBox.warning(self.window(), APP_NAME,
                                f"Nem találtam terminált. Futtasd kézzel:\n{update_command()}")

    def _updates_done(self, pkgs, err):
        self.upd_busy = False
        self.updates, self.upd_err = pkgs, err
        for view in self._update_views():
            frissitesablak.fill_updates(view, pkgs, err)
        if err and not pkgs:
            self._set_upd_warn(False)
            self.upd.setText("· frissítések: nem sikerült ellenőrizni")
            self.upd.setToolTip(err)
        elif pkgs:
            self.upd.setText(f"· {len(pkgs)} frissítés elérhető")
            self._set_upd_warn(True)
            self.upd.setToolTip("Kattints a részletekért")
        else:
            self._set_upd_warn(False)
            self.upd.setText("· a rendszer naprakész")
            self.upd.setToolTip("")
        self._place_app_update()

    # --- víruskeresés a fejlécben
    def show_scan(self, dlg):
        """A víruskereső hívja. A találat addig látszik, amíg meg nem nyitják; a tiszta eredmény fél perc múlva eltűnik."""
        self.scan_dialog = dlg
        if dlg.found and not dlg.running and dlg not in self.scan_alerts:
            self.scan_alerts.append(dlg)
        self._draw_scan()

    def _draw_scan(self):
        from PyQt6 import sip
        self.scan_alerts = [d for d in self.scan_alerts if not sip.isdeleted(d)]
        dlg = self.scan_alerts[0] if self.scan_alerts else self.scan_dialog
        self.scan_hide.stop()
        if dlg is None or sip.isdeleted(dlg):
            self.scan_chip.hide()
            return
        if dlg.found:
            text, color = f"Fenyegetés: {dlg.found}", "#A32020"
        elif dlg.running:
            text, color = "Víruskeresés", "#184588"
        elif dlg.stopped:
            text, color = "Víruskeresés leállítva", "#56606C"
        elif dlg.errors or dlg.limits or not dlg.count:
            text, color = "Hiányos víruskeresés", "#8A5200"
        else:
            text, color = "Nincs fenyegetés", "#17693B"
        text += f" · {dlg.place()}"
        if dlg.running:
            text += tr(f" · {dlg.count} fájl") if dlg.count else tr(" · előkészítés…")
        elif color in ("#17693B", "#56606C"):
            self.scan_hide.start()
        self.scan_chip.setText(text.replace("&", "&&"))
        self.scan_chip.setToolTip("Kattints a részletekért")
        self.scan_chip.setStyleSheet(
            f"QPushButton {{ background: {color}; color: white; border: 1px solid #d6e5ff;"
            " border-radius: 9px; padding: 5px 11px; font-weight: 700; }"
            " QPushButton:hover, QPushButton:focus { border: 1px solid white; }")
        self.scan_chip.show()

    def open_scan(self):
        from PyQt6 import sip
        dlg = self.scan_alerts.pop(0) if self.scan_alerts else self.scan_dialog
        if dlg is not None and not sip.isdeleted(dlg):
            dlg.showNormal()
            dlg.raise_()
            dlg.activateWindow()
            if not dlg.running and dlg is self.scan_dialog:
                self.scan_dialog = None              # megnézte: a fejlécből eltűnhet
        self._draw_scan()

    # --- új Kapocs-verzió
    def set_app_update(self, version):
        """A vezérlő hívja: van új Kapocs-verzió (version), vagy nincs (None)."""
        self.app_version = version or None
        self._place_app_update()

    def _place_app_update(self):
        v = self.app_version
        self.app_upd.setVisible(bool(v))
        if v:
            self.app_upd.setText(f"Frissítés · {v}")
            self.app_upd.setToolTip(f"Most: {APP_VERSION} → új: {v}. Kattints a telepítéshez.")
        # ha a rendszer naprakész, annak a helyén csak az új Kapocs látszik
        sys_ok = self.updates is not None and not self.updates and not self.upd_err
        if self.ctrl.opt("check_updates", True):
            self.upd.setVisible(not (v and sys_ok))

    def install_app_update(self):
        v = self.app_version
        if not v:
            return
        extra = ""
        if self.ctrl.downloads.active():
            extra = "\nA folyamatban lévő letöltések az újraindítás után ott folytatódnak, ahol abbamaradtak."
        if confirm(self.window(), f"Új Kapocs-verzió: {v} (most: {APP_VERSION}).\n\n"
                                  f"Telepíted most? Utána a Kapocs újraindul.{extra}"):
            if self.ctrl.check_update_now(confirmed=True):
                self.app_upd.setText("· új Kapocs telepítése…")

    def show_updates(self):
        """A dátum melletti feliratra vagy a Rendszerfrissítések kártyára kattintva: a lista jobb oldalt,
        a megnyitott programok helyén nyílik meg, saját füllel."""
        window = self.window()
        if self.ctrl.locked:
            return
        view = self.updates_window
        if view is None or not view.isVisible():
            if view is not None:                 # az újra megmutatott ablakot a KWin már nem ismerné fel a címéről
                view.deleteLater()
            view = self.updates_window = frissitesablak.UpdatesWindow(self)
        if self.updates is None:
            self._recheck()
        else:
            frissitesablak.fill_updates(view, self.updates, self.upd_err)
            if self.upd_busy:                        # az eddigi lista az új eredményig is látszik
                view.upd_status.setText("Ellenőrzés…")
        from .desktop.programablak import dock_own_window
        docked = dock_own_window(window, view, frissitesablak.WINDOW)
        if view.isVisible():
            if not docked:
                view.showNormal()
                view.raise_()
                view.activateWindow()
            return
        view.set_docked(docked)
        if not docked:
            center_over(view, self)
            view.resize(view.sizeHint())             # a középre igazítás a tartalomhoz zsugorítja
        view.show()

    # --- lemezek egészsége (NVMe SMART, UDisks2-n át)
    def check_health(self):
        if self.health_busy:
            return
        self.health_busy = True

        def work():
            try:
                data = nvme_health()
            except Exception:
                data = {}
            self.health_bridge.emit(data)
        threading.Thread(target=work, daemon=True).start()

    def _health_done(self, data):
        self.health_busy = False
        self.health = data or {}
        temps = self._nvme_latest()
        for dc in self.disk_cards:
            dc.refresh(temps)
        self.alert_health()

    def alert_health(self):
        """Egyszer szól, ha egy lemez állapota romlik (újra csak akkor, ha tovább romlik)."""
        if not self.ctrl.opt("alerts", True):
            return
        st = self.ctrl.settings
        try:
            seen = json.loads(str(st.value("health/notified", "{}") or "{}"))
        except ValueError:
            seen = {}
        rank = {GOOD: 0, WARN: 1, BAD: 2}
        changed = False
        for name, info in self.health.items():
            lvl, serial = info.get("level"), info.get("serial") or name
            if lvl not in rank:
                continue
            if rank[lvl] > rank.get(seen.get(serial), 0):
                title = "Egy lemez cserére szorul" if lvl == BAD else "Figyelj egy lemezre"
                self.ctrl._notify(title, f"{info.get('model') or name}: {info['short']}. "
                                         "Ments róla időben!", self.ctrl.app_icon, 15000)
            if seen.get(serial) != lvl:
                seen[serial] = lvl
                changed = True
        if changed:
            st.setValue("health/notified", json.dumps(seen))

    def alert_load(self):
        """Ha egy program percek óta sok processzort használ (pl. egy beragadt szkript), egyszer szól."""
        try:
            apps = self.load_sampler.sample()
        except Exception:
            return
        for a in self.load_watch.feed(apps):
            self.ctrl._notify("Egy program sokat terhel",
                              f"{a['name']}: már {self.load_watch.minutes} perce kb. {a['cores']:.1f} "
                              "processzormagot használ. A Kezdőlap Programok kártyáján jobb klikkel bezárhatod.",
                              self.ctrl.app_icon, 12000)

    # --- figyelmeztetések (asztali értesítés)
    def check_alerts(self):
        if not self.ctrl.opt("alerts", True):
            return
        temps = self._nvme_latest()
        for d in usable_drives():
            if getattr(d, "network", "") or getattr(d, "cloud", False):
                continue                     # NAS / felhő: a statvfs elakadhat, és a szabad hely nem a miénk
            try:
                st = os.statvfs(d.path)
            except OSError:
                continue
            if not st.f_blocks:
                continue
            key = f"free:{d.key}"
            low = st.f_bavail / st.f_blocks < 0.10
            if low and key not in self.alerted:
                self.alerted.add(key)
                self.ctrl._notify("Kevés a szabad hely",
                                  f"{d.label}: már csak {human_size(st.f_bavail * st.f_frsize)} szabad.",
                                  self.ctrl.app_icon, 8000)
            elif not low:
                self.alerted.discard(key)
        self.alert_load()
        for ctrl_name, (t, model) in temps.items():
            key = f"temp:{ctrl_name}"
            if t >= 70 and key not in self.alerted:
                self.alerted.add(key)
                self.ctrl._notify("Melegszik egy meghajtó", f"{model}: {t:.0f} °C", self.ctrl.app_icon, 8000)
            elif t < 65:
                self.alerted.discard(key)


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
