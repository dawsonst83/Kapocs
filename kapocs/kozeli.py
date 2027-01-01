"""Fájlküldés wifin: a LocalSend mag összekötése a felülettel, kártyák, oldal."""
import html
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .messenger import *  # noqa: F401,F403
from .localsend import *  # noqa: F401,F403
from .tavoli import *  # noqa: F401,F403
from .kuldes_valaszto import pick
from .nyelv import tr

# ================================================================ Fájlküldés wifin (LocalSend)
class LSBridge(QObject):
    """A LocalSend mag (másik szálak) és a felület összekötése Qt-jelzésekkel."""
    sig_device = pyqtSignal(object)
    sig_cleared = pyqtSignal()
    sig_status = pyqtSignal(str)
    sig_incoming = pyqtSignal(object)
    sig_text = pyqtSignal(object, str, bool)
    sig_recv_started = pyqtSignal(object)
    sig_recv_progress = pyqtSignal(object)
    sig_recv_done = pyqtSignal(object, bool, str)
    sig_scan_done = pyqtSignal()
    sig_trust_added = pyqtSignal(object)

    def _emit(self, sig, *args):
        try:
            sig.emit(*args)
        except RuntimeError:          # kilépés közben a felület már törlődhetett
            pass

    def device(self, dev): self._emit(self.sig_device, dev)
    def devices_cleared(self): self._emit(self.sig_cleared)
    def status(self, text): self._emit(self.sig_status, text)
    def text(self, sender, text, trusted=False): self._emit(self.sig_text, sender, text, trusted)
    def recv_started(self, s): self._emit(self.sig_recv_started, s)
    def recv_progress(self, s): self._emit(self.sig_recv_progress, s)
    def recv_done(self, s, ok, msg): self._emit(self.sig_recv_done, s, ok, msg)
    def scan_done(self): self._emit(self.sig_scan_done)
    def trust_added(self, dev): self._emit(self.sig_trust_added, dev)

    def incoming(self, req) -> bool:
        self._emit(self.sig_incoming, req)
        req.event.wait(LS_ACCEPT_TIMEOUT + 5)
        return req.accepted


class PinRequest:
    def __init__(self, retry):
        self.retry, self.value, self.event = retry, None, threading.Event()


def show_inside(window, path):
    """A fájl (vagy mappa) helye a Kapocsban. A rendszer fájlkezelője csak akkor nyílik meg, ha ez nem lehetséges."""
    if window is not None and hasattr(window, "show_in_files"):
        if window.show_in_files(path):
            return
        folder = path if os.path.isdir(path) else os.path.dirname(path)
        if os.path.isdir(folder) and not window.ctrl.locked:       # nem meghajtón van: saját gyökérrel nyílik meg
            window.open_folder(folder, reveal=path if path != folder else "")
            return
    open_file(path if os.path.isdir(path) else os.path.dirname(path))


class LocalCard(QFrame):
    """Egy közeli küldés vagy fogadás kártyája. Küldésnél ez az LSSendJob eseménykezelője is."""
    sig_progress = pyqtSignal(object, object)
    sig_state = pyqtSignal(str)
    sig_finished = pyqtSignal(bool, str)
    sig_pin = pyqtSignal(object)

    def __init__(self, ctrl, mode: str, peer: str, summary: str, total: int):
        super().__init__()
        card_frame(self)
        self.ctrl, self.mode, self.total = ctrl, mode, total
        self.peer, self.paths = peer, []
        self.dest = save_dir()
        self.job = None
        self.session = None
        self.results = []
        self.ended = False
        self.t0 = time.time()

        lay = QVBoxLayout(self)
        head = QHBoxLayout()
        arrow = "📤 Küldés →" if mode == "send" else "📥 Fogadás ←"
        title = QLabel(f"<b>{arrow} {html.escape(peer)}</b>")
        title.setTextFormat(Qt.TextFormat.RichText)
        head.addWidget(title, 1)
        self.open_btn = QPushButton("Mappa megnyitása")
        self.open_btn.setToolTip("A Kapocs fájlkezelőjében, az érkezett fájl kijelölve")
        self.open_btn.clicked.connect(self.open_folder)
        self.open_btn.hide()
        self.close_btn = QPushButton("Mégse")
        self.close_btn.clicked.connect(self.remove)
        head.addWidget(self.open_btn)
        head.addWidget(self.close_btn)
        lay.addLayout(head)
        self.summary = QLabel(summary)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        self.status = QLabel("Előkészítés…")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        from .atviteli_uveg import TransferBar
        self.bar = TransferBar(self.ctrl)
        self.bar.setRange(0, 0)
        lay.addWidget(self.bar)
        self.detail = QLabel()
        self.detail.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.detail)

        self.sig_progress.connect(self.on_progress)
        self.sig_state.connect(self.status.setText)
        self.sig_finished.connect(self.on_finished)
        self.sig_pin.connect(self._ask_pin)

    # --- LSSendJob események (másik szálról hívódnak)
    def _emit(self, sig, *args):
        try:
            sig.emit(*args)
        except RuntimeError:
            pass

    def progress(self, done, total): self._emit(self.sig_progress, done, total)
    def state(self, text): self._emit(self.sig_state, text)
    def finished(self, ok, msg): self._emit(self.sig_finished, ok, msg)

    def need_pin(self, retry):
        req = PinRequest(retry)
        self._emit(self.sig_pin, req)
        req.event.wait(300)
        return req.value

    def _ask_pin(self, req):
        text, ok = QInputDialog.getText(
            self.window(), APP_NAME,
            ("Hibás PIN-kód. Próbáld újra:" if req.retry
             else "A másik eszköz PIN-kódot kér. Add meg:"),
            QLineEdit.EchoMode.Normal, "")
        req.value = text.strip() if ok and text.strip() else None
        req.event.set()

    # --- megjelenítés
    def on_progress(self, done, total):
        total = total or self.total or 1
        if self.bar.maximum() == 0:
            self.bar.setRange(0, 1000)
            self.t0 = time.time()
        self.bar.transferred(done)
        self.bar.setValue(int(1000 * min(done, total) / total))
        el = max(time.time() - self.t0, 0.001)
        speed = done / el
        txt = f"{human_size(done)} / {human_size(total)}"
        if done and done < total and el > 1:
            txt += tr(f"  •  {human_size(speed)}/s  •  még kb. {human_time((total - done) / max(speed, 1))}")
        self.detail.setText(txt)

    def on_finished(self, ok, msg):
        if self.ended:
            return
        self.ended = True
        self.close_btn.setText("Eltávolítás")
        self.bar.setRange(0, 1000)
        if ok:
            self.bar.setValue(1000)
            if self.mode == "send":
                self.status.setText("✅ " + (msg or "Kész!"))
                self.ctrl.notify("Elküldve", self.summary.text())
                record_transfer("kozeli", "out", self.summary.text().split("  –  ")[0], self.peer,
                                self.paths[0] if self.paths else "")
            else:
                names = ", ".join(os.path.basename(p) for p in self.results[:5])
                if len(self.results) > 5:
                    names += f" … (+{len(self.results) - 5})"
                self.status.setText(f"✅ Megérkezett ide: {short_path(self.dest)}")
                self.detail.setText(names)
                self.open_btn.show()
                self.ctrl.notify("Fájl megérkezett", names)
                if self.results:
                    extra = f" (+{len(self.results) - 1})" if len(self.results) > 1 else ""
                    record_transfer("kozeli", "in", os.path.basename(self.results[0]) + extra,
                                    self.peer, self.results[0])
        else:
            self.bar.setValue(0)
            self.status.setText("❌ " + msg)
            if msg != "Megszakítva.":                # amit a felhasználó állított le, arról nem szól
                self.ctrl.notify("A fájlküldés nem sikerült" if self.mode == "send"
                                 else "A fájl fogadása nem sikerült", msg)

    def open_folder(self):
        """Az érkezett fájl a Kapocs fájlkezelőjében, kijelölve; ha már nincs meg, a mappája."""
        first = next((p for p in self.results if os.path.exists(p)), self.dest)
        show_inside(getattr(self.ctrl, "window", None), first)

    def running(self) -> bool:
        return not self.ended

    def abort(self):
        if self.ended:
            return
        if self.job is not None:
            self.job.cancel()
        elif self.session is not None and self.ctrl.ls_core is not None:
            self.ctrl.ls_core.cancel_incoming()
        self.on_finished(False, "Megszakítva.")

    def remove(self):
        if self.running() and not confirm(self.window(), "Megszakítod az átvitelt?"):
            return
        self.abort()
        self.deleteLater()


class DeviceList(QListWidget):
    """Eszközlista; egy eszközre közvetlenül rá lehet húzni a fájlokat."""

    def __init__(self, on_drop, parent=None):
        super().__init__(parent)
        self.on_drop = on_drop
        self.setAcceptDrops(True)
        self.setIconSize(QSize(36, 36))
        self.setSpacing(3)
        self.setFlow(QListWidget.Flow.LeftToRight)
        self.setWrapping(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.setFixedHeight(86)
        self.setStyleSheet("QListWidget {background:transparent; border:0;} QListWidget::item:selected {background:transparent;}")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_cards()

    def fit_cards(self):
        width = self.viewport().width()
        cards = [self.itemWidget(self.item(i)) for i in range(self.count())]
        need = max([310] + [card.minimumSizeHint().width() + 18 for card in cards if card is not None])     # a pipa is férjen ki
        columns = min(3, max(1, width // need))
        size = QSize(max(100, width // columns - 18), 76)
        for i in range(self.count()):
            if self.item(i).sizeHint() != size:
                self.item(i).setSizeHint(size)

    def _item_at(self, event):
        return self.itemAt(event.position().toPoint())

    def dragEnterEvent(self, event):
        if local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        item = self._item_at(event)
        if item is not None and local_paths_from_mime(event.mimeData()):
            self.setCurrentItem(item)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        item = self._item_at(event)
        paths = local_paths_from_mime(event.mimeData())
        if item is not None and paths:
            event.acceptProposedAction()
            self.on_drop(item.data(Qt.ItemDataRole.UserRole), paths)


class NearbyPage(QFrame):
    def paintEvent(self, e):
        super().paintEvent(e)
        if not crystal()["framed"]:                  # asztali módban az oldal kerete csillog
            paint_crystal(self)

    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.setObjectName("hcard")
        self.ctrl = ctrl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(10)
        from .atvitel_stilus import section, accent, send_style
        self.setStyleSheet(send_style())
        section(self, "Wi-Fi",
                    "Küldés és fogadás a közös wifin lévő telefonokkal és gépekkel, kód nélkül, "
                    "titkosítva. A másik eszközön a LocalSend app (vagy egy másik Kapocs) "
                    "legyen megnyitva.", lay)

        row = QHBoxLayout()
        self.me = QLabel()
        self.me.setTextFormat(Qt.TextFormat.RichText)
        row.addWidget(self.me)
        row.addStretch(1)
        self.refresh_btn = QPushButton("🔄  Keresés újra")
        self.refresh_btn.clicked.connect(self.refresh)
        row.addWidget(self.refresh_btn)
        lay.addLayout(row)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.status)

        self.list = DeviceList(on_drop=self._drop_on_device)
        self.list.hide()
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.list.currentItemChanged.connect(self._highlight)
        self.list.itemDoubleClicked.connect(lambda _i: self.send_files())
        lay.addWidget(self.list, 2)
        self.empty = QLabel("Keresés… Ha nem jelenik meg semmi: nyisd meg a LocalSendet a másik "
                            "eszközön, és nézd meg, hogy ugyanazon a wifin vagytok-e.")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.empty)

        btns = QHBoxLayout()
        self.b_files = QPushButton("📄  Fájlok küldése…")
        self.b_files.clicked.connect(self.send_files)
        self.b_folder = QPushButton("📁  Mappa küldése…")
        self.b_folder.clicked.connect(self.send_folder)
        self.b_text = QPushButton("💬  Szöveg küldése…")
        self.b_text.clicked.connect(self.send_text)
        self.b_clip = QPushButton("📋  Vágólap küldése")
        self.b_clip.setToolTip("A vágólapon lévő szöveg vagy link (vagy kimásolt fájlok) küldése")
        self.b_clip.clicked.connect(lambda: self.selected_device() and
                                    self.ctrl.send_clipboard(self.selected_device()))
        accent(self.refresh_btn, "blue")
        for b, color in zip((self.b_files, self.b_folder, self.b_text, self.b_clip),
                            ("blue", "orange", "teal", "purple")):
            accent(b, color)
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)
        tip = QLabel("Tipp: a fájlokat közvetlenül egy eszközre is ráhúzhatod a listában. "
                     "A kapott fájlok mentési helye a Beállításokban (Ctrl+,) állítható.")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(tip)

        self.cards = CardList()
        lay.addWidget(self.cards, 3)
        self.set_alias(ctrl.ls_alias())
        self._update_buttons()

    def set_alias(self, alias):
        self.me.setText(f"Ez a gép így látszik: <b>{alias}</b>")

    def set_status(self, text):
        self.status.setText(text)

    def _icon_for(self, dev):
        from .common import uses_glass_tiles, lucide_icon
        if uses_glass_tiles():
            return lucide_icon("smartphone" if dev.type == "mobile" else "monitor")
        names = (("smartphone", "phone", "pda") if dev.type == "mobile"
                 else ("computer", "computer-laptop", "video-display"))
        for n in names:
            ic = QIcon.fromTheme(n)
            if not ic.isNull():
                return ic
        sp = (QStyle.StandardPixmap.SP_DriveNetIcon if dev.type == "mobile"
              else QStyle.StandardPixmap.SP_ComputerIcon)
        return self.style().standardIcon(sp)

    def _highlight(self, *_):
        from .atvitel_stilus import themed
        for i in range(self.list.count()):
            item = self.list.item(i)
            card = self.list.itemWidget(item)
            if card is not None:
                color, bg = card.colors
                edge = color if item.isSelected() else "#cad7e2"
                themed(card, f"QFrame#device {{background:{bg}; border:1px solid {edge};"
                             f"border-left:4px solid {color}; border-radius:7px;}}")

    def add_device(self, dev):
        from .atvitel_stilus import accent, themed
        from PyQt6.QtWidgets import QSizePolicy
        fp = dev.fingerprint
        item = next((self.list.item(i) for i in range(self.list.count())
                     if self.list.item(i).data(Qt.ItemDataRole.UserRole) == fp), None)
        if item is None:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, fp)
            self.list.addItem(item)
        item.setData(Qt.ItemDataRole.AccessibleTextRole, dev.alias)
        item.setToolTip(plain_html(dev.describe()))
        card = QFrame()
        card.setObjectName("device")
        known = self.ctrl.trusted_devices()
        trusted = fp.upper() in known and dev.protocol == "https"
        palette = (("teal", "#219bb5", "#e6f8fc"), ("purple", "#8053d8", "#f2edfc"))
        index = sum(self.list.item(i).data(Qt.ItemDataRole.UserRole).upper() not in known
                    for i in range(self.list.row(item)))
        tone, edge, bg = ("red", "#db535b", "#ffeded") if trusted else palette[index % 2]
        card.colors = edge, bg
        row = QHBoxLayout(card)
        row.setContentsMargins(10, 3, 10, 3)
        icon = QLabel()
        icon.setPixmap(self._icon_for(dev).pixmap(27, 27))
        row.addWidget(icon)
        info = QVBoxLayout()
        info.setSpacing(0)
        for text, style in ((("Megbízható eszköz" if trusted else ""), "color:#9e3941;font-size:10px;"),
                            (dev.alias, "font-weight:700;"), (dev.describe(), "color:#40516a;")):
            if text:
                label = QLabel()
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setText(text)
                themed(label, style)
                label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                info.addWidget(label)
        info.addLayout(self._last_line(card, dev))
        row.addLayout(info, 1)
        send = QPushButton("Küldés")
        accent(send, tone)
        def select_and_send():
            self.list.setCurrentItem(item)
            self.send_files()
        send.clicked.connect(select_and_send)
        row.addWidget(send)
        self.list.setItemWidget(item, card)
        self.list.show()
        self.list.fit_cards()
        self.list.doItemsLayout()
        self.empty.hide()
        if self.list.count() == 1:
            self.list.setCurrentItem(item)
        self._highlight()
        self._update_buttons()

    def _last_line(self, card, dev):
        """„Húzz ide fájlt a küldéshez • ☑ Bevásárlólista”; a pipa csak másik számítógépnél."""
        from .atvitel_stilus import themed
        line, style = QHBoxLayout(), "font-size:10px;color:#536578;"
        line.setSpacing(6)
        hint = QLabel("Húzz ide fájlt a küldéshez")
        themed(hint, style)
        line.addWidget(hint)
        card.share, sharing = None, getattr(self.ctrl, "shared_list", None)
        if sharing is not None and sharing.possible(dev):
            dot = QLabel("•")
            themed(dot, style)
            line.addWidget(dot)
            card.share, card.hint, card.dot, card.dev = QCheckBox("Bevásárlólista"), hint, dot, dev
            themed(card.share, style)
            self._show_share(card, sharing)
            card.share.toggled.connect(lambda on: sharing.tick(dev, on))
            line.addWidget(card.share)
        line.addStretch(1)
        return line

    @staticmethod
    def _show_share(card, sharing):
        words, tip = sharing.words(card.dev)
        card.share.blockSignals(True)
        card.share.setChecked(sharing.ticked(card.dev))
        card.share.blockSignals(False)
        card.hint.setText(words if sharing.on else "Húzz ide fájlt a küldéshez")
        card.share.setToolTip(tip)
        for part in (card.dot, card.share):              # Beállítások → Általános
            part.setVisible(sharing.on)

    def show_sharing(self):
        for i in range(self.list.count()):
            card = self.list.itemWidget(self.list.item(i))
            if card is not None and card.share is not None:
                self._show_share(card, self.ctrl.shared_list)
        self.list.fit_cards()

    def clear_devices(self):
        self.list.clear()
        self.list.hide()
        self.empty.show()
        self._update_buttons()

    def refresh(self):
        if self.ctrl.ls_core is None:
            return
        self.refresh_btn.setEnabled(False)
        self.empty.setText("Keresés…")
        self.ctrl.ls_core.refresh()

    def scan_done(self):
        self.refresh_btn.setEnabled(True)
        self.empty.setText("Nem található eszköz. Nyisd meg a LocalSendet a másik eszközön, "
                           "nézd meg, hogy ugyanazon a wifin vagytok-e, és hogy a tűzfal "
                           "engedi-e az 53317-es portot.")

    def selected_device(self):
        it = self.list.currentItem()
        core = self.ctrl.ls_core
        if it is None or core is None:
            return None
        return core.devices.get(it.data(Qt.ItemDataRole.UserRole))

    def _update_buttons(self):
        ok = self.list.currentItem() is not None and self.ctrl.ls_core is not None
        for b in (self.b_files, self.b_folder, self.b_text, self.b_clip):
            b.setEnabled(ok)

    def _drop_on_device(self, fingerprint, paths):
        core = self.ctrl.ls_core
        dev = core.devices.get(fingerprint) if core else None
        if dev:
            self.ctrl.send_nearby(dev, paths)

    def send_files(self):
        dev = self.selected_device()
        if not dev:
            return
        paths = pick(self.ctrl, self.window(), f"Fájlok küldése: {dev.alias}", "files")
        if paths:
            self.ctrl.send_nearby(dev, paths)

    def send_folder(self):
        dev = self.selected_device()
        if not dev:
            return
        paths = pick(self.ctrl, self.window(), f"Mappa küldése: {dev.alias}", "folder")
        if paths:
            self.ctrl.send_nearby(dev, paths)

    def send_text(self):
        dev = self.selected_device()
        if not dev:
            return
        text, ok = QInputDialog.getMultiLineText(self.window(), f"Szöveg küldése: {dev.alias}",
                                                 "Az üzenet (például egy link vagy jegyzet):")
        if ok and text.strip():
            self.ctrl.send_nearby(dev, None, text=text)


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
