"""Kezdőlap: köszönés és dátum, időjárás, gépterhelés (CPU, GPU, memória, hálózat),
tárolók (pendrive is, kiadás gombbal), legutóbbi átvitelek, elérhető eszközök, Messenger."""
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
from .kezdolap_naptar import *  # noqa: F401,F403
from .kezdolap_lemezek import *  # noqa: F401,F403
from .kezdolap_programok import *  # noqa: F401,F403
from .kezdolap_racs import *  # noqa: F401,F403
from .folyamatok import ProcessSampler, LoadWatcher  # noqa: F401
from PyQt6.QtWidgets import QBoxLayout  # noqa: E402

MID_SIDE_BY_SIDE = 1150          # ennél szélesebb ablakban a Programok a meghajtók mellett van


class HomePage(QWidget):
    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.cpu, self.net, self.gpu = CpuMeter(), NetMeter(), GpuMeter()
        self.alerted = set()
        self.health = {}                 # NVMe-egészség: {'nvme0': {...}} (félóránként, háttérben)
        self.disk_sig = None
        self.dev_sig = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(26, 20, 26, 24)
        lay.setSpacing(16)

        # --- fejléc
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        self.hello = QLabel()
        f = self.hello.font()
        f.setPixelSize(26)
        f.setBold(True)
        self.hello.setFont(f)
        col.addWidget(self.hello)
        drow = QHBoxLayout()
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
        self.app_upd.setProperty("warn", True)
        self.app_upd.clicked.connect(self.install_app_update)
        self.app_upd.hide()
        self.app_version = None
        drow.addWidget(self.app_upd)
        drow.addStretch(1)
        col.addLayout(drow)
        head.addLayout(col, 1)
        # középen: a csatlakozott külső eszközök akkuja (egér, billentyűzet, fejhallgató…)
        self.periph_row = QHBoxLayout()
        self.periph_row.setSpacing(8)
        head.addLayout(self.periph_row)
        head.addStretch(1)
        self.periph_chips = {}
        self.periph_timer = QTimer(self)
        self.periph_timer.timeout.connect(self.refresh_periph)
        self.periph_timer.start(60000)
        QTimer.singleShot(1500, self.refresh_periph)
        # jobb felső sarok: zárolás / kijelentkezés / újraindítás / leállítás, alatta a felirat
        rcol = QVBoxLayout()
        rcol.setSpacing(6)
        prow = QHBoxLayout()
        prow.setSpacing(4)
        prow.addStretch(1)
        for icon, tip, action in (("lock", "Zárolás", "lock"), ("log-out", "Kijelentkezés", "logout"),
                                  ("rotate-cw", "Újraindítás", "reboot"), ("power", "Leállítás", "shutdown")):
            b = QToolButton()
            b.setIcon(lucide_icon(icon, "#50565E" if not is_dark() else "#C9D3DA", 40))
            b.setIconSize(QSize(18, 18))
            b.setFixedSize(32, 32)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            hover = ("stop:0 #F2A7B4, stop:1 #E07088" if action == "shutdown"
                     else "stop:0 #EEB04A, stop:1 #E07D2C")
            b.setStyleSheet("QToolButton { border: 0; border-radius: 8px; background: transparent; }"
                            "QToolButton:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
                            + hover + "); }")
            b.clicked.connect(lambda _=False, a=action: self._power(a))
            prow.addWidget(b)
        self.edit_btn = QToolButton()
        self.edit_btn.setIcon(lucide_icon("layout-grid", "#50565E" if not is_dark() else "#C9D3DA", 40))
        self.edit_btn.setIconSize(QSize(18, 18))
        self.edit_btn.setFixedSize(32, 32)
        self.edit_btn.setCheckable(True)
        self.edit_btn.setToolTip("A Kezdőlap testreszabása: kártyák áthúzása, mérete, elrejtése")
        self.edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_btn.setStyleSheet("QToolButton { border: 0; border-radius: 8px; background: transparent; }"
                                    "QToolButton:hover, QToolButton:checked { background: qlineargradient("
                                    "x1:0, y1:0, x2:1, y2:1, stop:0 #93C5FD, stop:1 #3B82F6); }")
        self.edit_btn.toggled.connect(self.set_editing)
        prow.insertWidget(1, self.edit_btn)
        rcol.addLayout(prow)
        rcol.addStretch(1)
        self.host = QLabel("Created by Pezo")
        self.host.setProperty("muted", True)
        self.host.setToolTip(f"Gép: {socket.gethostname().split('.')[0]}")
        rcol.addWidget(self.host, 0, Qt.AlignmentFlag.AlignRight)
        head.addLayout(rcol)
        lay.addLayout(head)

        # szerkesztés módban: tájékoztató sáv a rejtett kártyákkal és az alaphelyzettel
        self.edit_bar = QFrame()
        self.edit_bar.setObjectName("editbar")
        self.edit_bar.setStyleSheet("QFrame#editbar { background: rgba(37,99,235,0.10); "
                                    "border: 1px solid rgba(37,99,235,0.45); border-radius: 10px; }")
        eb = QHBoxLayout(self.edit_bar)
        eb.setContentsMargins(12, 6, 8, 6)
        tip = QLabel("✥  Fogd meg és húzd a kártyákat a helyükre. A kártya sarkában: méret és elrejtés.")
        tip.setWordWrap(True)
        eb.addWidget(tip, 1)
        self.hidden_btn = QToolButton()
        self.hidden_btn.setText("Rejtett kártyák")
        self.hidden_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.hidden_btn.setMenu(QMenu(self.hidden_btn))
        self.hidden_btn.menu().aboutToShow.connect(self._fill_hidden)
        eb.addWidget(self.hidden_btn)
        reset = QPushButton("Alaphelyzet")
        reset.setToolTip("Az eredeti elrendezés visszaállítása")
        reset.clicked.connect(self._dash_reset)
        eb.addWidget(reset)
        done = QPushButton("Kész")
        done.clicked.connect(lambda: self.edit_btn.setChecked(False))
        eb.addWidget(done)
        self.edit_bar.hide()

        # --- időjárás (bal fele) és naptár (jobb fele)
        self.weather = HCard()
        wtop = QHBoxLayout()
        wtop.setSpacing(16)
        self.w_icon = QLabel()
        self.w_icon.setFixedSize(76, 76)
        wtop.addWidget(self.w_icon)
        wcol = QVBoxLayout()
        wcol.setSpacing(0)
        self.w_place = QLabel()
        self.w_place.setProperty("muted", True)
        wcol.addWidget(self.w_place)
        self.w_temp = QLabel()
        f = self.w_temp.font()
        f.setPixelSize(40)
        f.setBold(True)
        self.w_temp.setFont(f)
        wcol.addWidget(self.w_temp)
        self.w_desc = QLabel()
        self.w_desc.setProperty("muted", True)
        self.w_desc.setWordWrap(True)
        wcol.addWidget(self.w_desc)
        wtop.addLayout(wcol, 1)
        self.weather.lay.addLayout(wtop)
        self.weather.lay.addSpacing(6)
        wrow = QHBoxLayout()
        wrow.setSpacing(2)
        self.days = [DayWidget() for _ in range(7)]
        for d in self.days:
            wrow.addWidget(d, 1)
        self.weather.lay.addLayout(wrow)
        self.weather.lay.addStretch(1)

        self.c_cal = HCard("Naptár", "calendar")
        crow = QHBoxLayout()
        crow.setSpacing(14)
        self.month = MonthView()
        self.month.day_selected.connect(lambda _d: self.refresh_calendar_list())
        self.month.day_double.connect(self.add_reminder)
        crow.addWidget(self.month, 5)
        rcol = QVBoxLayout()
        rcol.setSpacing(4)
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
        self.cal_list.setStyleSheet("QListWidget { background: transparent; }")
        self.cal_list.setIconSize(QSize(14, 14))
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
        self.cal_err = ""
        self.cal_notified = set()

        # --- gép
        self.c_cpu = HCard("Processzor", "cpu")
        self.cpu_name = self._muted(cpu_model())
        self.c_cpu.lay.addWidget(self.cpu_name)
        self.cpu_big = big_label()
        self.c_cpu.lay.addWidget(self.cpu_big)
        self.cpu_line = Sparkline("#2E86C1")
        self.cpu_line.floor = 20
        self.c_cpu.lay.addWidget(self.cpu_line)

        self.c_gpu = HCard("Videókártya", "gpu")
        self.gpu_name = self._muted(self.gpu.name or "Nem található")
        self.c_gpu.lay.addWidget(self.gpu_name)
        self.gpu_big = big_label("green")
        self.c_gpu.lay.addWidget(self.gpu_big)
        self.gpu_line = Sparkline("#27AE60")
        self.gpu_line.floor = 20
        self.c_gpu.lay.addWidget(self.gpu_line)

        self.c_mem = HCard("Memória", "memory-stick")
        self.mem_total = self._muted("")
        self.c_mem.lay.addWidget(self.mem_total)
        self.mem_big = big_label()
        self.c_mem.lay.addWidget(self.mem_big)
        self.c_mem.lay.addSpacing(10)
        self.mem_bar = MemBar()
        self.c_mem.lay.addWidget(self.mem_bar)
        legend = QLabel("<span style='color:#2E86C1'>■</span> használt &nbsp; "
                        "<span style='color:#7FB3D5'>■</span> gyorsítótár")
        legend.setProperty("muted", True)
        self.c_mem.lay.addWidget(legend)
        self.c_mem.lay.addStretch(1)

        self.c_net = HCard("Hálózat", "wifi")
        self.net_sub = self._muted("Le / fel")
        self.c_net.lay.addWidget(self.net_sub)
        self.net_big = big_label("pink")
        self.c_net.lay.addWidget(self.net_big)
        self.net_line = Sparkline("#C2448A")
        self.c_net.lay.addWidget(self.net_line)

        self.hw_cards = [self.c_cpu] + ([self.c_gpu] if self.gpu.vendor else []) + [self.c_mem, self.c_net]
        self.c_gpu.setVisible(bool(self.gpu.vendor))

        # --- programok (mint a Mission Center „Alkalmazások” listája)
        self.proc_feed = ProcFeed(gpu=bool(self.gpu.vendor), parent=self)
        self.c_procs = ProgramsCard(self, self.proc_feed, show_gpu=bool(self.gpu.vendor))
        self.load_sampler = ProcessSampler(gpu=False)      # percenkénti figyeléshez (háttérben is)
        self.load_watch = LoadWatcher(cores=1.0, minutes=3)

        # --- tárolók (a meghajtókártyák saját rácsban; a Programok mellett alapból)
        self.disk_box = QWidget()
        self.disk_grid = QGridLayout(self.disk_box)
        self.disk_grid.setContentsMargins(0, 0, 0, 0)
        self.disk_grid.setSpacing(14)
        self.disk_cards = []

        # --- alsó sor: előzmények, eszközök, Messenger
        self.c_hist = HCard("Legutóbbi átvitelek", "arrow-down")
        self.hist_list = QListWidget()
        self.hist_list.setFrameShape(QFrame.Shape.NoFrame)
        self.hist_list.setStyleSheet("QListWidget { background: transparent; }")
        self.hist_list.setIconSize(QSize(20, 20))
        self.hist_list.setMinimumHeight(150)
        self.hist_list.itemDoubleClicked.connect(self._open_hist)
        self.hist_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.hist_list.customContextMenuRequested.connect(self._hist_menu)
        self.c_hist.lay.addWidget(self.hist_list)
        self.hist_empty = self._muted("Még nem volt átvitel. A kapott és küldött fájlok itt jelennek meg.")
        self.hist_empty.setWordWrap(True)
        self.c_hist.lay.addWidget(self.hist_empty)

        # csatlakozott telefon/tablet (KDE Connect): a „Legutóbbi átvitelek” helyén jelenik meg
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
        self.c_phone.hide()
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
        self.c_upd = HCard("Rendszerfrissítések", "download")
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

        # tisztítás kártya (a mérést a főablak Cleaner-e adja: attach_cleaner)
        self.cleaner = None
        self.c_clean = HCard("Tisztítás", "trash-2")
        crow = QHBoxLayout()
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
        cb = QHBoxLayout()
        self.clean_go = QPushButton("Tisztítás…")
        self.clean_go.setToolTip("A Részletekben bejelölt (alapból javasolt) tételek törlése, kérdés után")
        self.clean_go.clicked.connect(self._quick_clean)
        cb.addWidget(self.clean_go)
        more = QPushButton("Részletek")
        more.clicked.connect(lambda: ctrl.show_window(ctrl.window.clean_index))
        cb.addWidget(more)
        cb.addStretch(1)
        self.c_clean.lay.addLayout(cb)

        # „Legutóbbi átvitelek” és „Telefonom” egy helyen (ha van telefon, az látszik)
        self.hist_slot = QWidget()
        hs = QVBoxLayout(self.hist_slot)
        hs.setContentsMargins(0, 0, 0, 0)
        hs.addWidget(self.c_hist)
        hs.addWidget(self.c_phone)

        # --- a testreszabható rács (sorrend, méret, elrejtés: Szerkesztés gomb a jobb felső sarokban)
        hw = 3 if self.gpu.vendor else 4
        self.dash_defaults = {"weather": 6, "calendar": 6, "cpu": hw, "gpu": 3, "mem": hw, "net": hw,
                              "programs": 5, "disks": 7, "history": 3, "devices": 3, "updates": 3, "clean": 3}
        self.dash = DashWidget(ctrl.settings, {
            "weather": (self.weather, "Időjárás"), "calendar": (self.c_cal, "Naptár"),
            "cpu": (self.c_cpu, "Processzor"), "gpu": (self.c_gpu, "Videókártya"),
            "mem": (self.c_mem, "Memória"), "net": (self.c_net, "Hálózat"),
            "programs": (self.c_procs, "Programok"), "disks": (self.disk_box, "Meghajtók"),
            "history": (self.hist_slot, "Átvitelek / Telefonom"), "devices": (self.c_devs, "Elérhető eszközök"),
            "updates": (self.c_upd, "Rendszerfrissítések"), "clean": (self.c_clean, "Tisztítás")},
            self.dash_defaults)
        if not self.gpu.vendor:
            self.dash.extra_hidden.add("gpu")
        self.dash.changed.connect(self._dash_changed)
        lay.addWidget(self.edit_bar)
        lay.addWidget(self.dash)
        lay.addStretch(1)

        self.setStyleSheet(home_style(ctrl.opt("glass", True)))

        # időzítők: gépadatok 2 mp-enként, de csak amíg a Kezdőlap látszik
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.alert_timer = QTimer(self)               # figyelmeztetések a háttérben is (1 perc)
        self.alert_timer.timeout.connect(self.check_alerts)
        self.alert_timer.start(60000)
        self.fetcher = WeatherFetcher(ctrl.settings, self)
        self.fetcher.done.connect(self._weather_done)
        self.w_timer = QTimer(self)
        self.w_timer.timeout.connect(self.refresh_weather)
        self.w_timer.start(30 * 60 * 1000)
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
        self._reflow()
        self.tick()

    # --- segédek
    def _muted(self, text) -> QLabel:
        lbl = QLabel(text)
        lbl.setProperty("muted", True)
        return lbl

    def city(self) -> str:
        return str(self.ctrl.settings.value("weather/city", "") or "")

    def apply_style(self, glass: bool):
        self.setStyleSheet(home_style(glass))
        if hasattr(self, "days"):
            for d in self.days:
                d.update()

    def _set_upd_warn(self, on: bool):
        self.upd.setProperty("warn", on)
        self.upd.style().unpolish(self.upd)
        self.upd.style().polish(self.upd)

    def _place_cols(self, grid, widgets, cols):
        while grid.count():
            grid.takeAt(0)
        for i, w in enumerate(widgets):
            grid.addWidget(w, i // cols, i % cols)
        for c in range(8):
            grid.setColumnStretch(c, 1 if c < cols else 0)
        rows = (len(widgets) + cols - 1) // cols
        for r in range(12):                          # a kártyák felülre kerülnek, alattuk üres hely
            grid.setRowStretch(r, 1 if r == rows else 0)

    def _place(self, grid, widgets, min_w):
        while grid.count():
            grid.takeAt(0)
        for r in range(12):
            grid.setRowStretch(r, 0)
        cols = max(1, min(len(widgets), (self.width() - 52 + 14) // (min_w + 14))) if widgets else 1
        for i, w in enumerate(widgets):
            grid.addWidget(w, i // cols, i % cols)
        for c in range(8):
            grid.setColumnStretch(c, 1 if c < cols else 0)

    def _reflow(self):
        n = len(getattr(self, "periph_last", []))
        compact = self.width() < 1100 or n > 3
        for d in getattr(self, "periph_last", []):
            if d["name"] in self.periph_chips:
                chip = self.periph_chips[d["name"]]
                chip.set(d, compact)
                chip.setVisible(self.width() > 640 + 110 * n)       # nagyon keskeny ablakban elrejti
        self.weather.setMinimumHeight(300)
        self.c_cal.setMinimumHeight(300)
        (self.c_hist if self.phone_id else self.c_phone).hide()
        (self.c_phone if self.phone_id else self.c_hist).show()
        width = self.width()
        self.dash.place(width)
        # a meghajtók a saját helyükön oszlopokban (a hely szélessége szerint)
        pos = self.dash.row_of("disks")
        span = pos[2] if pos else 12
        avail = (width - 52) * span // 12
        dcols = max(1, min(len(self.disk_cards) or 1, avail // 290))
        self._place_cols(self.disk_grid, self.disk_cards, dcols)
        # a Programok, ha egy sorban van a meghajtókkal: legalább két meghajtósor magas, és kinyúlik
        prog = self.dash.row_of("programs")
        side = bool(pos and prog and pos[0] == prog[0] and prog[2] < 12)
        self.c_procs.set_fill(side)
        if side:
            dh = max([dc.sizeHint().height() for dc in self.disk_cards] or [140])
            self.c_procs.setMinimumHeight(2 * dh + self.disk_grid.spacing())
        else:
            self.c_procs.setMinimumHeight(0)
        wide = self.weather.width() > 470
        for i, d in enumerate(self.days):
            d.setVisible(wide or i < 5)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._reflow()

    # --- testreszabás (szerkesztés mód)
    def set_editing(self, on: bool):
        self.edit_bar.setVisible(on)
        self.dash.set_editing(on)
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
        self.tick()
        self.timer.start(2000)
        if not self.fetcher.cached() or time.time() - (self.fetcher.cached() or {}).get("fetched", 0) > 1800:
            self.refresh_weather()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    # --- frissítés
    def tick(self):
        now = datetime.now()
        name = str(self.ctrl.settings.value("home/name", "") or "") or user_first_name()
        self.hello.setText(f"{greeting(now.hour)}{', ' + name if name else ''}!")
        week = now.isocalendar()[1]
        self.date.setText(f"{HU_DAYS[now.weekday()].capitalize()}, {HU_MONTHS[now.month - 1]} "
                          f"{now.day}. · {week}. hét · {now:%H:%M}")

        c = self.cpu.sample()
        if c is not None:
            self.cpu_line.push(c)
            ghz = cpu_freq()
            extra = (f" <span style='font-size:14px;font-weight:400'>· {fmt_ghz(ghz)}</span>"
                     if ghz else "")
            self.cpu_big.setText(f"{c:.0f}%{extra}")
        t = cpu_temp()
        self.c_cpu.side.setText(f"{t:.0f} °C" if t else "")
        fans = board_fans()
        by_key = {f["key"]: f["rpm"] for f in fans}
        cpu_key, case_keys = fan_choice(self.ctrl.settings, fans)
        cpu_rpm = rpm_text([by_key.get(cpu_key)])
        self.cpu_name.setText(cpu_model() + (f"  ·  {cpu_rpm}" if cpu_rpm else ""))
        case_rpm = rpm_text([by_key.get(k) for k in case_keys])

        if self.gpu.vendor:
            g = self.gpu.sample()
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
            self.mem_total.setText(f"{human_size(total)} összesen" + (f"  ·  {case_rpm}" if case_rpm else ""))
            self.mem_total.setToolTip("RPM: a ház ventilátorai (Beállítások → Kezdőlap)" if case_rpm else "")
            self.mem_big.setText(f"{human_size(used)}")
            rt = ram_temps()
            pct = f"{100 * used / total:.0f}%"
            self.c_mem.side.setText(f"{pct} · {max(rt):.0f} °C" if rt else pct)
            self.c_mem.side.setToolTip(
                "Modulonként: " + ", ".join(f"{t:.0f} °C" for t in rt) if rt else
                "A memória hőfoka nem olvasható. DDR5 esetén:  sudo modprobe spd5118")
            self.mem_bar.set(used / total, cache / total)

        n = self.net.sample()
        self.c_net.title.setText(f"<b>{iface_label(self.net.iface)}</b>")
        self.c_net.side.setText(iface_ipv4(self.net.iface) or "" if self.net.iface else "nincs kapcsolat")
        if n is not None:
            down, up = n
            self.net_line.push(down)
            self.net_big.setText(f"{human_rate(down)} <span style='font-size:14px;font-weight:400'>"
                                 f"↓ · {human_rate(up)} ↑</span>")

        self.rebuild_disks()
        temps = nvme_temps()
        for dc in self.disk_cards:
            dc.refresh(temps)
        self.refresh_devices()
        self.proc_feed.request()

    def rebuild_disks(self, force=False):
        drives = [d for d in mounted_drives() if d.key != HOME_KEY]
        sig = [(d.key, d.label, d.usable) for d in drives]
        if sig == self.disk_sig and not force:
            return
        self.disk_sig = sig
        for dc in self.disk_cards:
            dc.deleteLater()
        self.disk_cards = [DiskCard(self, d) for d in drives]
        temps = nvme_temps()
        for dc in self.disk_cards:
            dc.refresh(temps)
        self._reflow()

    def open_drive(self, drive):
        w = self.ctrl.window
        for i, d in w.drive_ids.items():
            if d.key == drive.key:
                w.select(i)
                return
        w.files_page.open_drive(drive)          # nincs a sávban: akkor is megnyitja
        w.stack.setCurrentIndex(w.files_index)
        for b in w.group.buttons():
            b.setChecked(False)

    def refresh_phone(self):
        """Csatlakozott telefon (KDE Connect) – 10 mp-enként; ha van, a „Legutóbbi átvitelek” helyére kerül."""
        self.kdc_tick = (self.kdc_tick + 1) % 5
        if self.kdc_tick != 1:
            return
        devs = self.ctrl.kdc.devices()
        had = self.phone_id is not None
        if not devs:
            self.phone_id = None
            if had:
                self._reflow()
            return
        d = devs[0]
        self.phone_id = d["id"]
        self.c_phone.title.setText(f"<b>{d['name']}</b>")
        pm = lucide_pixmap("tablet" if d.get("type") == "tablet" else "smartphone", 18, "#5D6166", 2)
        if pm is not None and self.c_phone.lay.itemAt(0) and self.c_phone.lay.itemAt(0).layout():
            ic = self.c_phone.lay.itemAt(0).layout().itemAt(0).widget()
            if isinstance(ic, QLabel):
                ic.setPixmap(pm)
        self.phone_status.set(d)
        if not had:
            self._reflow()

    def _phone_send(self):
        if not self.phone_id:
            return
        paths, _ = QFileDialog.getOpenFileNames(self.window(), "Fájlok küldése a telefonra",
                                                os.path.expanduser("~"))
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
        self.dev_empty.setText("A Közeli eszközök ki van kapcsolva (Beállítások)." if core is None else
                               "Most nincs látható eszköz. Nyisd meg a LocalSendet a telefonon.")

    def refresh_history(self):
        self.hist_list.clear()
        items = load_history()[:6]
        for h in items:
            arrow = "download" if h.get("dir") == "in" else "upload"
            color = "#1E8449" if h.get("dir") == "in" else "#1D6FA5"
            when = datetime.fromtimestamp(h.get("t", 0))
            day = "ma" if when.date() == datetime.now().date() else f"{when:%m.%d.}"
            way = "←" if h.get("dir") == "in" else "→"
            it = QListWidgetItem(lucide_icon(arrow, color), f"{h.get('name')}   {way} {h.get('peer')} · {day} {when:%H:%M}")
            it.setData(Qt.ItemDataRole.UserRole, h.get("path", ""))
            it.setToolTip(h.get("path", ""))
            self.hist_list.addItem(it)
        self.hist_list.setVisible(bool(items))
        self.hist_empty.setVisible(not items)

    def _open_hist(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path and os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            QMessageBox.information(self, APP_NAME, "Ez a fájl már nincs meg ezen a helyen.")

    def _hist_menu(self, pos):
        item = self.hist_list.itemAt(pos)
        if not item:
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        m = QMenu(self)
        m.addAction("Megnyitás", lambda: self._open_hist(item))
        m.addAction("Mappa megnyitása",
                    lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path) or save_dir())))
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
            it = QListWidgetItem("Nincs közelgő esemény.")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.cal_list.addItem(it)
        if self.cal_err:
            self.cal_status.setText(f"⚠ Google Naptár: {self.cal_err}")
        elif not self.cal_fetcher.urls():
            self.cal_status.setText("Google Naptár: ⚙ Beállítások → Kezdőlap")
        else:
            self.cal_status.setText("")

    def _cal_done(self, events, err):
        if events is not None:
            self.cal_events = events
        self.cal_err = err if events is None else ""
        self.refresh_calendar()

    def add_reminder(self, day):
        dlg = ReminderDialog(day, self.window())
        if dlg.exec() == QDialog.DialogCode.Accepted:
            ev = local_reminders(self.ctrl.settings) + [dlg.event_data()]
            save_local_reminders(self.ctrl.settings, ev)
            self.refresh_calendar()

    def _cal_menu(self, pos):
        it = self.cal_list.itemAt(pos)
        e = it.data(Qt.ItemDataRole.UserRole) if it else None
        if not e:
            return
        m = QMenu(self)
        if e.get("src") == "local":
            m.addAction("Emlékeztető törlése", lambda: self._del_reminder(e))
        else:
            a = m.addAction("Google Naptár eseménye (itt csak olvasható)")
            a.setEnabled(False)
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
        self.refresh_calendar_list()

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
        self.w_icon.setPixmap(weather_pixmap(data.get("kind", "cloudy"), data.get("night"), 84))
        self.w_place.setText(data.get("place", ""))
        self.w_temp.setText(fmt_temp(data.get("temp")))
        self.w_desc.setText(f"{data.get('desc', '')} · szél {fmt_wind(data.get('wind'))}")
        for i, w in enumerate(self.days):
            days = data.get("days") or []
            w.set(days[i] if i < len(days) else None, i == 0)

    # --- külső eszközök akkuja
    def _kdc_batteries(self, have) -> list:
        """A KDE Connecttel párosított telefon / tablet akkuja (a fő szálon: D-Bus)."""
        out = []
        try:
            devs = self.ctrl.kdc.devices()
        except Exception:                                   # noqa: BLE001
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

        def work():
            try:
                devs = peripheral_batteries()
            except Exception:                               # noqa: BLE001 – a Kezdőlap ettől ne álljon le
                devs = []
            self.periph_bridge.emit(devs)
        threading.Thread(target=work, daemon=True).start()

    def _periph_done(self, devs):
        self.periph_busy = False
        devs = list(devs or []) + self._kdc_batteries([d["name"] for d in devs or []])
        self.periph_last = devs
        names = [d["name"] for d in devs]
        for n in list(self.periph_chips):
            if n not in names:
                self.periph_chips.pop(n).deleteLater()
        compact = self.width() < 1100 or len(devs) > 3
        for d in devs:
            chip = self.periph_chips.get(d["name"])
            if chip is None:
                chip = self.periph_chips[d["name"]] = PeriphChip()
                self.periph_row.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
            chip.set(d, compact)
            chip.setVisible(self.width() > 640 + 110 * len(devs))
            # lemerülőben: egyszer szól (újra, ha közben fel lett töltve)
            key = "periph:" + d["name"]
            if d["pct"] <= 15 and not d.get("charging"):
                if key not in _LOW_WARNED:
                    _LOW_WARNED.add(key)
                    self.ctrl._notify(f"{d['name']}: {d['pct']}%", "Lemerülőben az akku – tedd töltőre!",
                                      self.ctrl.app_icon, 8000)
            elif d["pct"] > 20 or d.get("charging"):
                _LOW_WARNED.discard(key)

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
        page = getattr(self.ctrl.window, "clean_page", None)
        keys = page.keys() if page is not None and page.checks else {i["key"] for i in items if i["default"]}
        self.clean_big.setText(human_size(self.cleaner.total(keys)))
        top = sorted((i for i in items if i["key"] in keys and i["size"]), key=lambda i: -i["size"])[:3]
        self.clean_info.setText(" · ".join(f"{i['name']} {human_size(i['size'])}" for i in top)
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

    def _fill_update_card(self, pkgs, err):
        self.upd_list.clear()
        if err and not pkgs:
            self.c_upd.side.setText("")
            self.upd_status.setText(f"⚠ {err}")
        elif pkgs:
            self.c_upd.side.setText(f"{len(pkgs)} db")
            self.upd_status.setText("Ezekhez van újabb verzió:")
            for line in pkgs:
                if line.startswith("flatpak: "):
                    text, icon = line[9:] + "   (Flatpak)", "layout-grid"
                else:
                    parts = line.split()
                    text = (f"{parts[0]}   {parts[1]} → {parts[-1]}"
                            if len(parts) >= 4 and parts[2] == "->" else line)
                    icon = "download"
                self.upd_list.addItem(QListWidgetItem(lucide_icon(icon, "#C0571F", 32), text))
        else:
            self.c_upd.side.setText("")
            self.upd_status.setText("✓ A rendszer naprakész.")
        self.upd_list.setVisible(bool(pkgs))
        self.upd_go.setVisible(bool(pkgs))

    def _recheck(self):
        self.upd_status.setText("Ellenőrzés…")
        self.upd.setText("· frissítések ellenőrzése…")
        self.check_updates()

    def run_update(self):
        if open_terminal(update_command()):
            self.upd_status.setText("A frissítés a terminálban fut. Utána a lista magától frissül.")
            QTimer.singleShot(5 * 60 * 1000, self.check_updates)
        else:
            QMessageBox.warning(self.window(), APP_NAME,
                                f"Nem találtam terminált. Futtasd kézzel:\n{update_command()}")

    def _updates_done(self, pkgs, err):
        self.upd_busy = False
        self.updates, self.upd_err = pkgs, err
        self._fill_update_card(pkgs, err)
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

    # --- új Kapocs-verzió
    def set_app_update(self, version):
        """A vezérlő hívja: van új Kapocs-verzió (version), vagy nincs (None)."""
        self.app_version = version or None
        self._place_app_update()

    def _place_app_update(self):
        v = self.app_version
        self.app_upd.setVisible(bool(v))
        if v:
            self.app_upd.setText(f"· új verzió {v} elérhető")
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
            self.app_upd.setText("· új Kapocs telepítése…")
            self.ctrl.check_update_now(confirmed=True)

    def show_updates(self):
        """A dátum melletti feliratra kattintva: a Frissítések kártyára ugrik."""
        if self.updates is None:
            self._recheck()
        self.c_upd.setFocus()
        sa = self.findChild(QScrollArea)
        if sa is not None:
            sa.ensureWidgetVisible(self.c_upd)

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
        temps = nvme_temps()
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
        temps = nvme_temps()
        for d in usable_drives():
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
