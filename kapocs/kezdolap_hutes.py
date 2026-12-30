"""Kezdőlap – CoolerControl kártya: ventilátorok, pumpák és hűtési módok (Mode) váltása."""
from .kezdolap_elemek import *  # noqa: F401,F403
from .nyelv import tr

import base64
import http.cookiejar
import math
import urllib.error
import urllib.request
from PyQt6.QtCore import QEvent, QObject, QPointF, QUrl, pyqtSignal  # noqa: E402
from PyQt6.QtGui import QDesktopServices, QPainterPath  # noqa: E402
from PyQt6.QtWidgets import QComboBox, QGridLayout, QLineEdit  # noqa: E402

DEFAULT_CC_URL = "http://127.0.0.1:11987"
DEFAULT_CC_PASS = "coolAdmin"


def _fan_pixmap(dark: bool) -> QPixmap:
    """Lucide-stílusú ventilátor-ikon a kártya fejlécébe (világos / sötét módhoz)."""
    size = 18
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = QColor(page_icon("#C9D3DA" if dark else "#5D6166"))
    pen = QPen(color, 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    cx, cy = size / 2.0, size / 2.0
    p.drawEllipse(QPointF(cx, cy), 1.9, 1.9)

    for i in range(4):
        ang = math.radians(i * 90 - 25)
        a_mid = ang + math.radians(38)
        a_end = ang + math.radians(72)
        p0 = QPointF(cx + 2.2 * math.cos(ang), cy + 2.2 * math.sin(ang))
        c1 = QPointF(cx + 6.8 * math.cos(ang - 0.15), cy + 6.8 * math.sin(ang - 0.15))
        c2 = QPointF(cx + 7.4 * math.cos(a_mid), cy + 7.4 * math.sin(a_mid))
        p1 = QPointF(cx + 2.2 * math.cos(a_end), cy + 2.2 * math.sin(a_end))
        path = QPainterPath(p0)
        path.cubicTo(c1, c2, p1)
        p.drawPath(path)

    p.end()
    return pm


class CoolerControlClient:
    """Könnyűsúlyú REST kliens a helyi coolercontrold démonhoz (sütikezeléssel)."""

    def __init__(self, base_url: str = DEFAULT_CC_URL, password: str = DEFAULT_CC_PASS):
        self.base_url = (base_url or DEFAULT_CC_URL).rstrip("/")
        self.password = password or DEFAULT_CC_PASS
        self._jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self._jar))
        self.logged_in = False
        self._meta_cache = None

    def configure(self, base_url: str, password: str):
        base_url = (base_url or DEFAULT_CC_URL).rstrip("/")
        password = password or DEFAULT_CC_PASS
        if base_url != self.base_url or password != self.password:
            self.base_url = base_url
            self.password = password
            self.logged_in = False
            self._meta_cache = None

    def _raw_req(self, path: str, method: str = "GET", payload=None, headers: dict = None, timeout: float = 1.0):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        hdrs = {"Accept": "application/json"}
        if data is not None:
            hdrs["Content-Type"] = "application/json"
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=hdrs, method=method)
        with self._opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, (json.loads(raw) if raw.strip() else {})

    def _req(self, path: str, method: str = "GET", payload=None, timeout: float = 1.0):
        """Kérés küldése; ha 401/403 jön, automatikusan belép és újrapróbálja."""
        try:
            return self._raw_req(path, method=method, payload=payload, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                ok, err = self.login()
                if ok:
                    return self._raw_req(path, method=method, payload=payload, timeout=timeout)
                raise PermissionError(err or "auth") from e
            raise

    def is_alive(self) -> bool:
        try:
            st, _ = self._raw_req("/handshake", timeout=0.5)
            return st == 200
        except Exception:  # noqa: BLE001
            return False

    def login(self) -> tuple[bool, str]:
        token = base64.b64encode(f"CCAdmin:{self.password}".encode("utf-8")).decode("ascii")
        try:
            st, _ = self._raw_req(
                "/login",
                method="POST",
                headers={"Authorization": f"Basic {token}"},
                timeout=1.0,
            )
            self.logged_in = st in (200, 204)
            return self.logged_in, ("" if self.logged_in else f"HTTP {st}")
        except urllib.error.HTTPError as e:
            self.logged_in = False
            if e.code in (401, 403):
                return False, "auth"
            return False, f"HTTP {e.code}"
        except Exception as e:  # noqa: BLE001
            self.logged_in = False
            return False, str(e)

    def _load_meta(self) -> dict:
        """Lekéri az eszközök és csatornák neveit (a felhasználó által átnevezetteket is)."""
        if self._meta_cache is not None:
            return self._meta_cache
        meta = {}
        _, dev_data = self._req("/devices", timeout=1.0)
        devices = dev_data if isinstance(dev_data, list) else dev_data.get("devices", [])
        for d in devices:
            uid = d.get("uid")
            if not uid:
                continue
            ch_labels = {}
            custom_keys = set()
            info = d.get("info") or {}
            for ch_key, ch_info in (info.get("channels") or {}).items():
                if isinstance(ch_info, dict) and ch_info.get("label"):
                    ch_labels[ch_key] = ch_info["label"]
            try:
                _, st_data = self._req(f"/devices/{uid}/settings", timeout=0.8)
                settings_list = st_data if isinstance(st_data, list) else st_data.get("settings", [])
                for s in settings_list:
                    cname = s.get("channel_name")
                    custom = s.get("name")
                    if cname and custom:
                        ch_labels[cname] = custom
                        custom_keys.add(cname)
            except Exception:  # noqa: BLE001
                pass
            meta[uid] = {
                "name": d.get("name") or uid,
                "type": d.get("type") or "",
                "channels": ch_labels,
                "custom": custom_keys,
            }
        self._meta_cache = meta
        return meta

    def poll(self) -> dict:
        """Egy teljes állapotlekérdezés (háttérszálról hívandó)."""
        if not self.is_alive():
            self._meta_cache = None
            return {"alive": False}

        try:
            meta = self._load_meta()

            _, m_data = self._req("/modes", timeout=0.8)
            raw_modes = m_data if isinstance(m_data, list) else m_data.get("modes", [])
            modes = [{"uid": m.get("uid"), "name": m.get("name", "Mód")}
                     for m in raw_modes if isinstance(m, dict) and m.get("uid")]

            active_uid = None
            for ep in ("/modes-active", "/modes/active"):
                try:
                    _, a_data = self._req(ep, timeout=0.8)
                    if isinstance(a_data, dict):
                        active_uid = (
                            a_data.get("current_mode_uid")
                            or a_data.get("active_mode_uid")
                            or a_data.get("uid")
                        )
                    elif isinstance(a_data, str) and a_data.strip():
                        active_uid = a_data.strip().strip('"')
                    if active_uid:
                        break
                except Exception:  # noqa: BLE001
                    pass

            try:
                _, s_data = self._req("/status", method="POST", payload={"all": False}, timeout=1.0)
            except urllib.error.HTTPError as e:
                if e.code in (400, 405, 422):
                    _, s_data = self._req("/status", method="GET", timeout=1.0)
                else:
                    raise

            raw_devs = s_data if isinstance(s_data, list) else s_data.get("devices", [])
            channels = []
            temps = []
            for dev in raw_devs:
                uid = dev.get("uid", "")
                dmeta = meta.get(uid, {})
                dname = dmeta.get("name", "")
                dtype = dmeta.get("type", dev.get("type", ""))
                ch_labels = dmeta.get("channels", {})
                custom_keys = dmeta.get("custom", set())
                hist = dev.get("status_history") or []
                if not hist:
                    continue
                snap = hist[-1]
                if dtype == "Liquidctl":
                    for t in snap.get("temps") or []:
                        val = t.get("temp")
                        if isinstance(val, (int, float)):
                            temps.append((t.get("name", "Folyadék"), float(val)))
                for ch in snap.get("channels") or []:
                    rpm = ch.get("rpm")
                    duty = ch.get("duty")
                    if rpm is None and duty is None:
                        continue
                    raw_name = ch.get("name", "fan")
                    label = ch_labels.get(raw_name) or raw_name
                    if rpm is None and (raw_name.lower().endswith("load") or label.lower().endswith("load")):
                        continue
                    has_custom_name = (raw_name in custom_keys) or (label.strip().lower() != raw_name.strip().lower())
                    channels.append({
                        "id": f"{uid}:{raw_name}",
                        "raw_name": raw_name,
                        "label": label,
                        "device": dname,
                        "custom": has_custom_name,
                        "rpm": int(round(rpm)) if isinstance(rpm, (int, float)) else None,
                        "duty": float(duty) if isinstance(duty, (int, float)) else None,
                    })

            return {
                "alive": True,
                "error": "",
                "modes": modes,
                "active_uid": active_uid,
                "channels": channels,
                "temps": temps,
            }
        except PermissionError:
            return {"alive": True, "error": "auth"}
        except Exception as e:  # noqa: BLE001
            return {"alive": True, "error": str(e)}

    def set_mode(self, mode_uid: str) -> tuple[bool, str]:
        try:
            st, _ = self._req(f"/modes-active/{mode_uid}", method="POST", timeout=1.0)
            return st in (200, 204), ("" if st in (200, 204) else f"HTTP {st}")
        except PermissionError:
            return False, "auth"
        except urllib.error.HTTPError as e:
            return False, f"HTTP {e.code}"
        except Exception as e:  # noqa: BLE001
            return False, str(e)


class _FanRow(QWidget):
    """Egyetlen ventilátor vagy pumpa kompakt sora: név, RPM / %, és vékony terheléscsík."""

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 2)
        v.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.name_lbl = QLabel()
        self.name_lbl.setMinimumWidth(40)
        self.name_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(self.name_lbl, 1)
        self.val_lbl = QLabel()
        self.val_lbl.setTextFormat(Qt.TextFormat.RichText)
        top.addWidget(self.val_lbl)
        v.addLayout(top)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(5)
        v.addWidget(self.bar)
        self._last_col = None

    def update_data(self, ch: dict):
        self.name_lbl.setText(ch["label"])
        rpm, duty = ch.get("rpm"), ch.get("duty")
        parts = []
        if rpm is not None:
            rpm_fmt = f"{rpm:,}".replace(",", " ")
            parts.append(f"<b>{rpm_fmt} RPM</b>")
        if duty is not None:
            parts.append(f"<span style='opacity:0.78'>{duty:.0f}%</span>")
        self.val_lbl.setText(" · ".join(parts) if parts else "–")

        tip = f"{ch['label']} ({ch['device']})"
        if rpm is not None:
            tip += tr(f"\nFordulatszám: {rpm} RPM")
        if duty is not None:
            tip += tr(f"\nTeljesítmény: {duty:.0f}%")
        self.setToolTip(tip)

        if duty is not None:
            pct = int(round(duty))
        elif rpm:
            pct = min(100, int(rpm / 25))
        else:
            pct = 0
        self.bar.setValue(max(0, min(100, pct)))

        if pct >= 85:
            col = "#D9453A"
        elif pct >= 65:
            col = "#E0A030"
        else:
            col = VIVID_MAIN

        if col != self._last_col:
            self._last_col = col
            self.bar.setStyleSheet(
                "QProgressBar { border: 0; border-radius: 2px; background: rgba(127,127,127,50); }"
                f"QProgressBar::chunk {{ border-radius: 2px; background: {col}; }}"
            )


class _CoolerControlController(QObject):
    """A HCard kártyát vezérlő objektum közvetlen üveghatású kártyastílussal."""
    availability_changed = pyqtSignal(bool)
    _polled = pyqtSignal(object)
    _mode_done = pyqtSignal(bool, str, str)

    def __init__(self, ctrl, card: HCard):
        super().__init__(card)
        self.ctrl = ctrl
        self.card = card
        self.card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.client = CoolerControlClient(self._url(), self._password())
        self._polled.connect(self._on_polled)
        self._mode_done.connect(self._on_mode_done)
        self._busy = False
        self._alive = None
        self._modes_sig = None
        self._active_uid = None
        self._modes_available = False
        self._mode_buttons = {}
        self._fan_rows = []
        self._fan_icon_dark = None

        # ventilátor ikon beszúrása a HCard fejlécének elejére
        self._icon_lbl = QLabel()
        head_item = card.lay.itemAt(0)
        if head_item and head_item.layout():
            head_item.layout().insertWidget(0, self._icon_lbl)
        self._refresh_fan_icon()

        card.installEventFilter(self)
        card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        card.customContextMenuRequested.connect(self._context_menu)

        # módváltó gombok sora (Csendes / Normál / Performance…)
        self.mode_wrap = QWidget()
        self.mode_lay = QHBoxLayout(self.mode_wrap)
        self.mode_lay.setContentsMargins(0, 2, 0, 4)
        self.mode_lay.setSpacing(6)
        card.lay.addWidget(self.mode_wrap)
        self.mode_picker = QComboBox()
        self.mode_picker.setAccessibleName("Hűtési mód")
        self.mode_picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.mode_picker.setMinimumContentsLength(8)
        self.mode_picker.activated.connect(lambda _: self._activate_mode(self.mode_picker.currentData()))
        card.lay.addWidget(self.mode_picker)
        self.mode_picker.hide()

        # ventilátorok és pumpák rácsa
        self.fans_wrap = QWidget()
        self.fans_grid = QGridLayout(self.fans_wrap)
        self.fans_grid.setContentsMargins(0, 0, 0, 0)
        self.fans_grid.setHorizontalSpacing(14)
        self.fans_grid.setVerticalSpacing(6)
        card.lay.addWidget(self.fans_wrap)

        # állapot / hibaüzenet + jelszógomb
        self.empty_lbl = QLabel("Kapcsolódás a CoolerControlhoz…")
        self.empty_lbl.setProperty("muted", True)
        self.empty_lbl.setWordWrap(True)
        card.lay.addWidget(self.empty_lbl)

        self.auth_btn = QPushButton("Jelszó megadása…")
        self.auth_btn.clicked.connect(lambda: self._ask_password())
        self.auth_btn.hide()
        card.lay.addWidget(self.auth_btn, 0, Qt.AlignmentFlag.AlignLeft)
        card.lay.addStretch(1)

        card.availability_changed = self.availability_changed
        card.request_refresh = self.request_refresh
        card.client = self.client
        card.apply_theme = self.apply_theme
        self.apply_theme()

    def eventFilter(self, obj, e):
        if obj is self.card:
            if e.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
                self._refresh_fan_icon()
            elif e.type() == QEvent.Type.Resize:
                self._arrange_modes()
                self._arrange_fans()
        return False

    def _refresh_fan_icon(self):
        if self._fan_icon_dark == (on_dark(), page_icon("")):
            return
        self._fan_icon_dark = (on_dark(), page_icon(""))
        self._icon_lbl.setPixmap(_fan_pixmap(on_dark()))

    def _url(self) -> str:
        return str(self.ctrl.settings.value("coolercontrol/url", DEFAULT_CC_URL) or DEFAULT_CC_URL)

    def _password(self) -> str:
        if not hasattr(self, "_secret"):
            from .biztonsag import wallet
            self._secret = wallet(self.ctrl.settings) or DEFAULT_CC_PASS
        return self._secret

    def _show_idle(self) -> bool:
        return bool(self.ctrl.settings.value("coolercontrol/show_idle", False, type=bool))

    def request_refresh(self):
        if self._busy:
            return
        self._busy = True
        self.client.configure(self._url(), self._password())

        def work():
            res = self.client.poll()
            self._polled.emit(res)

        threading.Thread(target=work, daemon=True).start()

    def _on_polled(self, data: dict):
        self._busy = False
        alive = bool(data and data.get("alive"))
        if alive != self._alive:
            self._alive = alive
            self.availability_changed.emit(alive)

        if not alive:
            self.card.side.setText("nem fut")
            self._modes_available = False
            self._arrange_modes()
            self.fans_wrap.hide()
            self.auth_btn.hide()
            self.empty_lbl.setText("A CoolerControl démon nem elérhető.")
            self.empty_lbl.show()
            return

        err = data.get("error") or ""
        if err == "auth":
            self.card.side.setText("jelszó szükséges")
            self._modes_available = False
            self._arrange_modes()
            self.fans_wrap.hide()
            self.empty_lbl.setText("A CoolerControl adataihoz add meg a CCAdmin jelszót.")
            self.empty_lbl.show()
            self.auth_btn.show()
            return
        if err:
            self.card.side.setText("hiba")
            self._modes_available = False
            self._arrange_modes()
            self.fans_wrap.hide()
            self.auth_btn.hide()
            self.empty_lbl.setText(f"⚠ CoolerControl API hiba: {err}")
            self.empty_lbl.show()
            return

        self.auth_btn.hide()
        modes = data.get("modes") or []
        active_uid = data.get("active_uid")
        self._active_uid = active_uid

        active_name = next((m["name"] for m in modes if m["uid"] == active_uid), "")
        temps = data.get("temps") or []
        temp_txt = f"{temps[0][1]:.0f} °C" if temps else ""
        self.card.side.setText(" · ".join(x for x in (active_name, temp_txt) if x))

        sig = [(m["uid"], m["name"]) for m in modes]
        if sig != self._modes_sig:
            self._modes_sig = sig
            self._rebuild_modes(modes)
        self._sync_mode_buttons()
        self._modes_available = bool(modes)
        self._arrange_modes()

        all_channels = data.get("channels") or []
        if self._show_idle():
            channels = all_channels
        else:
            channels = [
                ch for ch in all_channels
                if ch.get("custom")
                or (ch.get("rpm") or 0) > 0
                or (ch.get("rpm") is None and (ch.get("duty") or 0) > 0)
            ]
        self._render_channels(channels)

        if not channels and not modes:
            self.empty_lbl.setText("A CoolerControl fut, de még nincs beállított mód vagy ventilátor-csatorna.")
            self.empty_lbl.show()
        elif not channels:
            self.empty_lbl.setText("Nincs aktív ventilátor-csatorna (jobb klikk: összes csatorna mutatása).")
            self.empty_lbl.show()
        else:
            self.empty_lbl.hide()

    def _render_channels(self, channels: list):
        self.fans_wrap.setVisible(bool(channels))
        while len(self._fan_rows) < len(channels):
            self._fan_rows.append(_FanRow(self.fans_wrap))
        while len(self._fan_rows) > len(channels):
            w = self._fan_rows.pop()
            self.fans_grid.removeWidget(w)
            w.deleteLater()

        for row, channel in zip(self._fan_rows, channels):
            row.update_data(channel)
        self._arrange_fans()

    def _arrange_fans(self):
        cols = 2 if self.card.width() >= 430 and len(self._fan_rows) > 2 else 1
        for i, row in enumerate(self._fan_rows):
            self.fans_grid.addWidget(row, i // cols, i % cols)
        for c in range(2):
            self.fans_grid.setColumnStretch(c, 1 if c < cols else 0)

    def _rebuild_modes(self, modes: list):
        while self.mode_lay.count():
            it = self.mode_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self._mode_buttons.clear()
        self.mode_picker.clear()
        for m in modes:
            uid = m["uid"]
            b = QToolButton()
            b.setText(m["name"])
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(f"Hűtési mód váltása: {m['name']}")
            b.clicked.connect(lambda _=False, u=uid: self._activate_mode(u))
            self.mode_lay.addWidget(b)
            self._mode_buttons[uid] = b
            self.mode_picker.addItem(m["name"], uid)
        self.mode_lay.addStretch(1)
        self.apply_theme()

    def _arrange_modes(self):
        margins = self.card.lay.contentsMargins()
        available = self.card.width() - margins.left() - margins.right()
        compact = self.card.width() < 340 or self.mode_lay.minimumSize().width() > available
        self.mode_wrap.setVisible(self._modes_available and not compact)
        self.mode_picker.setVisible(self._modes_available and compact)

    def _sync_mode_buttons(self):
        self.mode_picker.setCurrentIndex(self.mode_picker.findData(self._active_uid))
        self.mode_picker.setEnabled(True)
        for uid, b in self._mode_buttons.items():
            b.setChecked(uid == self._active_uid)
            b.setEnabled(True)

    def apply_theme(self):
        self._refresh_fan_icon()
        dark = on_dark()
        glass = self.ctrl.opt("glass", True)
        if dark:
            bg = glass_css(28, 33, 40, 175, True) if glass else "palette(base)"
            border = f"rgba(255,255,255,{76 + round(glass_clear() * 0.6) if glass and glass_clear() else 40})"
            muted = "#D3DAE2" if glass and glass_clear() > 30 else "#AEB6C0"
            idle_bg = "rgba(255,255,255,22)"
            idle_fg = "#D8E0E8"
            hover_bg = "rgba(255,255,255,38)"
        else:
            bg = glass_css(255, 255, 255, 150, False) if glass else "palette(base)"
            border = "rgba(255,255,255,200)" if glass else "rgba(0,0,0,30)"
            muted = "#343A42" if glass and glass_clear() > 30 else "#50565E"
            idle_bg = "rgba(0,0,0,16)"
            idle_fg = "#2C3440"
            hover_bg = "rgba(0,0,0,28)"

        muted = page_text(muted, 200) if glass else muted
        if glass and icon_style() == "glass" and (dark or QColor(page_text("#000000")).lightness() > 128):
            border = "rgba(255,255,255,0)"
        if glass and crystal()["strength"] > 0:
            border = "rgba(255,255,255,0)"
            if crystal()["light"]:
                c = crystal_fill(None)
                bg = f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"
        if glass and page_pane():
            bg, border, muted = pane_css(), "rgba(255,255,255,150)", page_text(muted, 225)
        self.card.setStyleSheet(
            f"QFrame#hcard {{ background-color: {bg}; border: 1px solid {border}; border-radius: 14px; }}"
            "QFrame#hcard QLabel { background: transparent; }"
            f'QFrame#hcard QLabel[muted="true"] {{ color: {muted}; }}'
        )

        btn_style = (
            f"QToolButton {{ background-color: {idle_bg}; color: {idle_fg}; border: 1px solid transparent; "
            "border-radius: 8px; padding: 4px 10px; font-weight: 500; }"
            f"QToolButton:hover {{ background-color: {hover_bg}; }}"
            "QToolButton:checked { background-color: #2563EB; color: #FFFFFF; font-weight: 600; }"
            "QToolButton:disabled { opacity: 0.6; }"
        )
        for b in self._mode_buttons.values():
            b.setStyleSheet(btn_style)

    def _activate_mode(self, mode_uid: str):
        self.mode_picker.setEnabled(False)
        for b in self._mode_buttons.values():
            b.setEnabled(False)

        def work():
            ok, err = self.client.set_mode(mode_uid)
            self._mode_done.emit(ok, mode_uid, err)

        threading.Thread(target=work, daemon=True).start()

    def _on_mode_done(self, ok: bool, mode_uid: str, err: str):
        if ok:
            self._active_uid = mode_uid
            self._sync_mode_buttons()
            self.request_refresh()
            return
        self._sync_mode_buttons()
        if err == "auth":
            self._ask_password(retry_mode=mode_uid)
            return
        QMessageBox.warning(
            self.card.window(),
            APP_NAME,
            f"Nem sikerült átváltani a CoolerControl módot.\n\nHiba: {err or 'ismeretlen hiba'}",
        )

    def _context_menu(self, pos):
        m = QMenu(self.card)
        m.addAction("Frissítés most", self.request_refresh)
        m.addAction("CoolerControl felület megnyitása",
                    lambda: QDesktopServices.openUrl(QUrl(self._url())))
        m.addSeparator()
        act_idle = m.addAction("Üres (0 RPM) csatornák mutatása")
        act_idle.setCheckable(True)
        act_idle.setChecked(self._show_idle())
        act_idle.triggered.connect(self._toggle_idle)
        m.addAction("Admin jelszó megadása…", lambda: self._ask_password())
        m.exec(self.card.mapToGlobal(pos))

    def _toggle_idle(self, checked: bool):
        self.ctrl.settings.setValue("coolercontrol/show_idle", bool(checked))
        self.request_refresh()

    def _ask_password(self, retry_mode: str = None):
        pw, ok = QInputDialog.getText(
            self.card.window(),
            "CoolerControl jelszó",
            "CCAdmin jelszó (alapértelmezett: coolAdmin):",
            QLineEdit.EchoMode.Password,
            self._password(),
        )
        if ok and pw:
            from .biztonsag import wallet
            self._secret = pw
            if not wallet(self.ctrl.settings, pw):
                from PyQt6.QtWidgets import QMessageBox
                QMessageBox.warning(self.card, "KWallet", "Az új jelszó csak a jelenlegi munkamenetben használható.")
            self.client.configure(self._url(), pw)
            if retry_mode:
                self._activate_mode(retry_mode)
            else:
                self.request_refresh()


class CoolerControlCard(HCard):
    """Hűtéskártya, amely keskeny helyen egy oszlopba rendezi a csatornákat."""

    min_card_width = 215

    def __init__(self, ctrl, parent=None):
        super().__init__("Hűtés", parent=parent)
        self.side.setMinimumWidth(55)
        self.side.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        _CoolerControlController(ctrl, self)

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        hint.setWidth(self.min_card_width)
        return hint


__all__ = [n for n in list(globals()) if not n.startswith("__")]
