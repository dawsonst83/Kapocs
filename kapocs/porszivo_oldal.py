"""Porszívó oldal a bal sávban (a Router fölött): Xiaomi-bejelentkezés, a porszívó kiválasztása,
állapot (akku, mit csinál, hiba) és gombok: takarítás, szünet, leállítás, dokkoló, keress meg.

A hálózati munka (Xiaomi felhő) mind háttérszálon fut, a felület nem akad meg tőle.
"""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from PyQt6.QtWidgets import QComboBox, QStackedWidget  # noqa: E402
from .porszivo import (XiaomiCloud, XiaomiError, NeedVerification, NeedCaptcha, REGIONS, vacuums,  # noqa: F401
                       fetch_spec, parse_spec, status_text, load_store, save_store, forget_store)

VACUUM_COLOR = "#10B981"
REFRESH_MS = 20000


class _Job(QObject):
    """Egy háttérszálon futó feladat; az eredmény (vagy a kivétel) a fő szálon érkezik."""
    done = pyqtSignal(object, object)                    # (eredmény, kivétel)

    def run(self, fn):
        def work():
            try:
                res, err = fn(), None
            except Exception as e:                       # noqa: BLE001
                res, err = None, e
            try:
                self.done.emit(res, err)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()


class VacuumPage(QWidget):
    def __init__(self, ctrl, parent=None, store_path: str = None, cloud_factory=None, spec_loader=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.store_path = store_path
        self.cloud_factory = cloud_factory or (lambda region, state=None: XiaomiCloud(region, state=state))
        self.spec_loader = spec_loader or fetch_spec
        self.store = load_store(store_path)
        self.cloud = None
        self.ids = {}                                      # parse_spec eredménye
        self.busy = False
        self.jobs = set()
        self._creds = None                                 # (felhasználó, jelszó) – csak a belépés idejére

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        page_header("🧹 Porszívó",
                    "Xiaomi robotporszívó a Xiaomi felhőjén át (ugyanúgy, mint a Xiaomi Home app). Ez nem hivatalos "
                    "csatorna: ha a Xiaomi változtat rajta, átmenetileg leállhat.", lay)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.status)

        # --- 1. bejelentkezés
        login = QFrame()
        card_frame(login)
        form = QFormLayout(login)
        tip = QLabel("Jelentkezz be azzal a Xiaomi-fiókkal, amivel a Xiaomi Home appba. A jelszót a Kapocs nem "
                     "menti el, csak a belépés után kapott kulcsot (csak te olvashatod).")
        tip.setWordWrap(True)
        form.addRow(tip)
        self.user = QLineEdit(str(self.store.get("user") or ""))
        self.user.setPlaceholderText("e-mail-cím, telefonszám vagy Xiaomi-azonosító")
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.returnPressed.connect(self.login)
        self.region = QComboBox()
        for key, label in REGIONS:
            self.region.addItem(label, key)
        self.region.setCurrentIndex(max(0, self.region.findData(self.store.get("region", "de"))))
        self.region.setToolTip("Ahol a Xiaomi Home appban a fiókod régiója van (Magyarországon: Európa)")
        form.addRow("Xiaomi-fiók:", self.user)
        form.addRow("Jelszó:", self.pw)
        form.addRow("Régió:", self.region)
        self.cap_img = QLabel()
        self.cap_code = QLineEdit()
        self.cap_code.setPlaceholderText("a képen látható karakterek")
        self.cap_code.returnPressed.connect(self.login)
        self.cap_row = QWidget()
        cr = QHBoxLayout(self.cap_row)
        cr.setContentsMargins(0, 0, 0, 0)
        cr.addWidget(self.cap_img)
        cr.addWidget(self.cap_code, 1)
        self.cap_row.hide()
        form.addRow(self.cap_row)
        self.verify_box = QLabel()
        self.verify_box.setWordWrap(True)
        self.verify_box.setTextFormat(Qt.TextFormat.RichText)
        self.verify_box.setOpenExternalLinks(True)
        self.verify_box.hide()
        form.addRow(self.verify_box)
        self.login_btn = QPushButton("Bejelentkezés")
        self.login_btn.clicked.connect(self.login)
        form.addRow(self.login_btn)
        self.stack.addWidget(login)

        # --- 2. a porszívó kiválasztása
        pick = QFrame()
        card_frame(pick)
        pl = QVBoxLayout(pick)
        pl.addWidget(QLabel("<b>Melyik porszívó legyen?</b>"))
        self.dev_list = QListWidget()
        self.dev_list.itemDoubleClicked.connect(lambda _i: self.choose_device())
        pl.addWidget(self.dev_list, 1)
        prow = QHBoxLayout()
        prow.addStretch(1)
        b = QPushButton("Kiválasztás")
        b.clicked.connect(self.choose_device)
        prow.addWidget(b)
        pl.addLayout(prow)
        self.stack.addWidget(pick)

        # --- 3. vezérlés
        ctl = QFrame()
        card_frame(ctl)
        cl = QVBoxLayout(ctl)
        cl.setSpacing(10)
        top = QHBoxLayout()
        self.name = QLabel()
        f = self.name.font()
        f.setPointSizeF(f.pointSizeF() * 1.4)
        f.setBold(True)
        self.name.setFont(f)
        top.addWidget(self.name, 1)
        self.refresh_btn = QPushButton("Frissítés")
        self.refresh_btn.clicked.connect(self.refresh)
        top.addWidget(self.refresh_btn)
        out = QPushButton("Kijelentkezés")
        out.setToolTip("A Xiaomi-belépés törlése erről a gépről")
        out.clicked.connect(self.logout)
        top.addWidget(out)
        cl.addLayout(top)
        self.state_lbl = QLabel("…")
        f2 = self.state_lbl.font()
        f2.setPointSizeF(f2.pointSizeF() * 1.6)
        self.state_lbl.setFont(f2)
        cl.addWidget(self.state_lbl)
        brow = QHBoxLayout()
        brow.addWidget(QLabel("Akku:"))
        self.batt = QProgressBar()
        self.batt.setRange(0, 100)
        self.batt.setFormat("%p%")
        brow.addWidget(self.batt, 1)
        self.charging = QLabel()
        brow.addWidget(self.charging)
        cl.addLayout(brow)
        self.fault = QLabel()
        self.fault.setWordWrap(True)
        self.fault.setStyleSheet("color: #dc2626;")
        cl.addWidget(self.fault)
        acts = QHBoxLayout()
        self.act_btns = {}
        for key, label, tip in (("start", "▶ Takarítás", "Az egész lakás kitakarítása"),
                                ("pause", "⏸ Szünet", "A takarítás szüneteltetése"),
                                ("stop", "⏹ Leállítás", "A takarítás leállítása"),
                                ("dock", "⌂ Dokkolóba", "Vissza a töltőállomásra"),
                                ("find", "🔔 Keress meg", "A porszívó megszólal, hogy megtaláld")):
            bt = QPushButton(label)
            bt.setToolTip(tip)
            bt.clicked.connect(lambda _=False, k=key: self.do_action(k))
            acts.addWidget(bt)
            self.act_btns[key] = bt
        cl.addLayout(acts)
        cl.addStretch(1)
        self.stack.addWidget(ctl)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self._restore()

    # --- állapot
    def _save(self):
        try:
            save_store(self.store, self.store_path)
        except OSError as e:
            self.status.setText(f"Nem sikerült menteni: {e}")

    def _restore(self):
        cs = self.store.get("cloud") or {}
        if cs.get("ssecurity") and cs.get("service_token"):
            self.cloud = self.cloud_factory(cs.get("region") or self.store.get("region", "de"), state=cs)
            if self.store.get("device"):
                self._show_device()
                return
        self.stack.setCurrentIndex(0)

    def _run(self, fn, on_done, text=""):
        if self.busy:
            return
        self.busy = True
        self.status.setText(text)
        self._enable(False)
        job = _Job(self)
        self.jobs.add(job)

        def finished(res, err, job=job):
            self.jobs.discard(job)
            job.deleteLater()
            self.busy = False
            self._enable(True)
            on_done(res, err)
        job.done.connect(finished)
        job.run(fn)

    def _enable(self, on):
        self.login_btn.setEnabled(on)
        self.refresh_btn.setEnabled(on)
        for k, b in self.act_btns.items():
            b.setEnabled(on and k in self.ids)

    # --- bejelentkezés
    def login(self):
        user, pw = self.user.text().strip(), self.pw.text()
        region = self.region.currentData()
        captcha = self.cap_code.text().strip() if self.cap_row.isVisible() else ""
        if self.cloud is None or self.cloud.region != region or not captcha:
            self.cloud = self.cloud_factory(region, state={"device_id": (self.store.get("cloud") or {}).get("device_id")})
        cloud = self.cloud

        def work():
            cloud.login(user, pw, captcha)
            return vacuums(cloud.devices())
        self._run(work, lambda res, err: self._logged_in(user, region, res, err), "Bejelentkezés…")

    def _logged_in(self, user, region, devs, err):
        self.cap_row.hide()
        self.verify_box.hide()
        if isinstance(err, NeedVerification):
            self.verify_box.setText(f"<b>A Xiaomi ellenőrzést kér.</b> Nyisd meg <a href='{err.url}'>ezt a linket</a> a "
                                    "böngészőben, jelentkezz be, és hagyd jóvá (kódot kapsz e-mailben vagy SMS-ben). "
                                    "Utána nyomd meg újra a „Bejelentkezés” gombot.")
            self.verify_box.show()
            self.status.setText("")
            return
        if isinstance(err, NeedCaptcha):
            pm = QPixmap()
            pm.loadFromData(err.image)
            self.cap_img.setPixmap(pm)
            self.cap_code.clear()
            self.cap_row.show()
            self.cap_code.setFocus()
            self.status.setText("Írd be a képen látható karaktereket, és nyomd meg a „Bejelentkezés” gombot.")
            return
        if err is not None:
            self.status.setText(f"⚠ {err}")
            return
        self.pw.clear()
        self.store.update(user=user, region=region, cloud=self.cloud.state())
        self._save()
        if not devs:
            self.status.setText("Bejelentkeztél, de ebben a fiókban (és régióban) nem találtam porszívót. "
                                "Nézd meg a régiót: ugyanaz legyen, mint a Xiaomi Home appban.")
            return
        if len(devs) == 1:
            self._set_device(devs[0])
            return
        self.dev_list.clear()
        for d in devs:
            it = QListWidgetItem(f"{d['name']}  ({d['model']})" + ("" if d["online"] else "  – nem elérhető"))
            it.setData(Qt.ItemDataRole.UserRole, d)
            self.dev_list.addItem(it)
        self.dev_list.setCurrentRow(0)
        self.stack.setCurrentIndex(1)
        self.status.setText("")

    def choose_device(self):
        it = self.dev_list.currentItem()
        if it is not None:
            self._set_device(it.data(Qt.ItemDataRole.UserRole))

    def _set_device(self, d):
        self.store["device"] = dict(did=d["did"], name=d["name"], model=d["model"])
        self._save()
        self._show_device()

    def _show_device(self):
        d = self.store["device"]
        self.name.setText(d.get("name") or "Porszívó")
        self.name.setToolTip(d.get("model", ""))
        self.stack.setCurrentIndex(2)
        self.ids = {}
        model = d.get("model", "")
        loader = self.spec_loader

        def work():
            return parse_spec(loader(model))
        self._run(work, self._spec_ready, "A porszívó leírásának betöltése…")

    def _spec_ready(self, ids, err):
        if err is not None:
            self.status.setText(f"⚠ {err}")
            return
        self.ids = ids or {}
        self._enable(True)
        self.refresh()

    def logout(self):
        if not confirm(self.window(), "Kijelentkezel a Xiaomi-fiókból ezen a gépen?\n"
                                      "(A porszívóhoz és az apphoz nem nyúl.)"):
            return
        self.timer.stop()
        forget_store(self.store_path)
        self.store, self.cloud, self.ids = {"user": self.user.text().strip()}, None, {}
        self.stack.setCurrentIndex(0)
        self.status.setText("Kijelentkeztél.")

    # --- állapot és parancsok
    def refresh(self):
        if self.stack.currentIndex() != 2 or self.cloud is None or not self.ids:
            return
        did = self.store["device"]["did"]
        pairs = [self.ids[k] for k in ("status", "fault", "battery", "charging") if k in self.ids]
        cloud = self.cloud
        self._run(lambda: cloud.get_props(did, pairs), self._props, "")

    def _props(self, vals, err):
        if err is not None:
            self.status.setText(f"⚠ {err}")
            if "lejárt" in str(err):
                self.stack.setCurrentIndex(0)
            return
        ids = self.ids
        st = vals.get(tuple(ids["status"])) if "status" in ids else None
        self.state_lbl.setText(status_text(ids.get("status_names", {}), st) if st is not None else "ismeretlen")
        b = vals.get(tuple(ids["battery"])) if "battery" in ids else None
        if isinstance(b, (int, float)):
            self.batt.setValue(int(b))
        ch = vals.get(tuple(ids["charging"])) if "charging" in ids else None
        self.charging.setText("⚡" if ch == 1 else "")
        fl = vals.get(tuple(ids["fault"])) if "fault" in ids else None
        fname = ids.get("fault_names", {}).get(fl, "") if fl not in (None, 0) else ""
        self.fault.setText(f"⚠ Hiba: {fname or fl}" if fl not in (None, 0) else "")
        self.status.setText("Frissítve: " + datetime.now().strftime("%H:%M:%S"))

    def do_action(self, key):
        if key not in self.ids or self.cloud is None:
            return
        siid, aiid = self.ids[key]
        did = self.store["device"]["did"]
        cloud = self.cloud
        label = self.act_btns[key].text()

        def done(_res, err):
            if err is not None:
                self.status.setText(f"⚠ {err}")
            else:
                self.status.setText(f"✓ Elküldve: {label}")
                QTimer.singleShot(3000, self.refresh)
        self._run(lambda: cloud.action(did, siid, aiid), done, f"Küldés: {label}…")

    def showEvent(self, e):
        super().showEvent(e)
        if self.stack.currentIndex() == 2:
            self.refresh()
            self.timer.start(REFRESH_MS)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()


__all__ = [n for n in list(globals()) if not n.startswith("_")]
