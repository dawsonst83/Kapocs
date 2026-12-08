"""A vezérlő (tálca, értesítések, küldések összehangolása) és az indítás."""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .messenger import *  # noqa: F401,F403
from .localsend import *  # noqa: F401,F403
from .tavoli import *  # noqa: F401,F403
from .kozeli import *  # noqa: F401,F403
from .fajlkezelo import *  # noqa: F401,F403
from .beallitasok import *  # noqa: F401,F403
from .rendszer import *  # noqa: F401,F403
from .idojaras import *  # noqa: F401,F403
from .kezdolap import *  # noqa: F401,F403
from .frissites import *  # noqa: F401,F403
from .zar import *  # noqa: F401,F403
from .ablak import *  # noqa: F401,F403

# ================================================================ vezérlő
class Controller:
    def __init__(self, app: QApplication):
        self.app = app
        self.quitting = False
        self.pages, self.pending, self.popups = set(), set(), set()
        self.last_notification = None
        self.settings = QSettings(APP_ID, APP_ID)
        self.services = [Service(**d) for d in SERVICES]
        self.ls_core = None
        self.ls_bridge = LSBridge()
        self.recv_cards = {}             # LocalSend munkamenet-azonosító -> kártya

        for svc in self.services:
            # Külön, tartós profil szolgáltatásonként:
            # ~/.local/share/kapocs/QtWebEngine/<név>
            prof = QWebEngineProfile(svc.key)
            prof.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
            # Normál Chrome-ként mutatkozik be (a "QtWebEngine" jelölést egyes oldalak tiltják)
            prof.setHttpUserAgent(re.sub(r"\s*QtWebEngine/\S+", "", prof.httpUserAgent()))
            s = prof.settings()
            W = QWebEngineSettings.WebAttribute
            s.setAttribute(W.PlaybackRequiresUserGesture, False)
            s.setAttribute(W.ScreenCaptureEnabled, True)
            s.setAttribute(W.JavascriptCanPaste, True)
            s.setAttribute(W.JavascriptCanAccessClipboard, True)
            prof.downloadRequested.connect(self.on_download)
            prof.setNotificationPresenter(lambda n, s=svc: self.on_notification(s, n))
            svc.profile = prof

        self.app_icon = load_app_icon()
        self.remote_icon = mac_tile_icon("globe", "#12A38C", fallback=draw_remote_icon)
        self.nearby_icon = mac_tile_icon("radio", "#8B5CF6", fallback=draw_nearby_icon)
        self.home_icon = mac_tile_icon("house", "#F7931E", fallback=lambda: draw_service_icon("#F39C12"))
        self.gear_icon = mac_tile_icon("settings", "#8A929C", fallback=draw_gear_icon)

        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.app_icon)
            self.tray.setToolTip(APP_NAME)
            menu = QMenu()
            act = QAction("Megnyitás", menu)
            act.triggered.connect(lambda: self.show_window())
            menu.addAction(act)
            if len(self.services) > 1:
                menu.addSeparator()
                for i, svc in enumerate(self.services):
                    a = QAction(svc.icon, svc.name, menu)
                    a.triggered.connect(lambda _=False, i=i: self.show_window(i))
                    menu.addAction(a)
            menu.addSeparator()
            self.tray_remote = QAction(self.remote_icon, "Távoli küldés", menu)
            self.tray_remote.triggered.connect(
                lambda: self.show_window(self.window.remote_index))
            menu.addAction(self.tray_remote)
            self.tray_nearby = QAction(self.nearby_icon, "Közeli eszközök", menu)
            self.tray_nearby.triggered.connect(
                lambda: self.show_window(self.window.nearby_index))
            menu.addAction(self.tray_nearby)
            menu.addSeparator()
            self.tray_lock = QAction("Zárolás", menu)
            self.tray_lock.triggered.connect(lambda: (self.lock(), self.window.hide()))
            menu.addAction(self.tray_lock)
            a = QAction("Beállítások…", menu)
            a.triggered.connect(self.show_settings)
            menu.addAction(a)
            a = QAction("Névjegy", menu)
            a.triggered.connect(self.show_about)
            menu.addAction(a)
            a = QAction("Kilépés", menu)
            a.triggered.connect(self.quit)
            menu.addAction(a)
            self.tray_menu = menu
            menu.aboutToShow.connect(self._update_tray_menu)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self.on_tray_activated)
            self.tray.messageClicked.connect(self.on_message_clicked)
            self.tray.show()

        b = self.ls_bridge
        b.sig_device.connect(lambda d: self.window.nearby_page.add_device(d))
        b.sig_cleared.connect(lambda: self.window.nearby_page.clear_devices())
        b.sig_status.connect(lambda t: self.window.nearby_page.set_status(t))
        b.sig_scan_done.connect(lambda: self.window.nearby_page.scan_done())
        b.sig_incoming.connect(self.on_ls_incoming)
        b.sig_text.connect(self.on_ls_text)
        b.sig_recv_started.connect(self.on_ls_recv_started)
        b.sig_recv_progress.connect(self.on_ls_recv_progress)
        b.sig_recv_done.connect(self.on_ls_recv_done)
        b.sig_trust_added.connect(self.on_ls_trust_added)

        self.locked = False
        self.window = MainWindow(self)
        if self.lock_enabled():
            self.lock()                                    # induláskor zárolva
        self.idle = IdleWatcher()
        self.app.installEventFilter(self.idle)
        self.idle_timer = QTimer()
        self.idle_timer.timeout.connect(self._check_idle)
        self.idle_timer.start(30000)
        if self.opt("show_nearby", True):
            self.start_nearby()

        # önfrissítés a GitHubról: induláskor (10 mp múlva), majd 6 óránként
        self.updater = Updater()
        self.updater.sig_result.connect(self.on_update_result)
        self.update_manual = False
        self.restart_pending = False
        QTimer.singleShot(10000, self.auto_update)
        self.update_timer = QTimer()
        self.update_timer.timeout.connect(self.auto_update)
        self.update_timer.start(6 * 60 * 60 * 1000)

    def _update_tray_menu(self):
        self.tray_lock.setVisible(self.lock_enabled() and not self.locked)
        self.tray_remote.setVisible(self.opt("show_remote", True))
        self.tray_nearby.setVisible(self.opt("show_nearby", True))

    # --- olvasatlan számlálók
    def on_title(self, svc: Service, title: str):
        svc.count = parse_unread(title)
        self.refresh_counts()

    def refresh_counts(self):
        show = self.opt("badge", True)
        for svc in self.services:
            svc.button.setIcon(badge_icon(svc.icon, svc.count if show else 0))
            svc.button.setToolTip(
                f"{svc.name} – {svc.count} olvasatlan" if svc.count else svc.name)
        total = sum(s.count for s in self.services)
        icon = badge_icon(self.app_icon, total if show else 0)
        self.window.setWindowTitle(f"{APP_NAME} ({total})" if total else APP_NAME)
        self.window.setWindowIcon(icon)
        if self.tray is not None:
            self.tray.setIcon(icon)
            parts = [f"{s.name}: {s.count}" for s in self.services if s.count]
            self.tray.setToolTip(APP_NAME + (" – " + ", ".join(parts) if parts else ""))

    # --- értesítések
    def on_notification(self, svc: Service, notification):
        if not self.opt("notifications", True):
            return
        self.last_notification = (svc, notification)
        if self.opt("notif_preview", True) and not self.locked:
            title = f"{svc.name} – {notification.title()}"
            body = notification.message()
        else:
            title, body = svc.name, "Új üzeneted érkezett"
        self._notify(title, body, svc.icon, 6000)
        notification.show()

    def _notify(self, title, body, icon, ms):
        if self.tray is not None and self.tray.supportsMessages():
            self.tray.showMessage(title, body, icon, ms)
        else:
            QProcess.startDetached("notify-send", ["-a", APP_NAME, title, body])

    def notify(self, title, body):
        """Fájlküldési értesítés – csak ha az ablak nincs előtérben."""
        if not (self.window.isVisible() and self.window.isActiveWindow()):
            self.last_notification = None
            self._notify(title, body, self.app_icon, 6000)

    def on_message_clicked(self):
        if self.last_notification is None:
            self.show_window()
            return
        svc, n = self.last_notification
        self.show_window(self.services.index(svc))
        try:
            n.click()
        except RuntimeError:
            pass

    # --- böngészős letöltések
    def on_download(self, dl: QWebEngineDownloadRequest):
        dl.setDownloadDirectory(save_dir())
        dl.accept()

        def done():
            if dl.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
                self._notify("Letöltés kész", dl.downloadFileName(), self.app_icon, 4000)
        dl.isFinishedChanged.connect(done)

    # --- távoli küldés (Magic Wormhole)
    def _dialog_parent(self):
        return self.window if self.window.isVisible() else None

    def _wormhole(self):
        exe = find_wormhole()
        if not exe:
            QMessageBox.warning(
                self._dialog_parent(), APP_NAME,
                "A távoli küldéshez telepíteni kell a magic-wormhole csomagot.\n\n"
                f"Terminálban:\n{wormhole_install_hint()}\n\n"
                "(vagy futtasd újra a Kapocs telepítőjét: bash install.sh)")
        return exe

    def send_path(self, path: str = None, folder: bool = False):
        self.show_window(self.window.remote_index)
        exe = self._wormhole()
        if not exe:
            return
        if not path:
            home = os.path.expanduser("~")
            if folder:
                path = QFileDialog.getExistingDirectory(self.window, "Melyik mappát küldöd?", home)
            else:
                path, _ = QFileDialog.getOpenFileName(self.window, "Melyik fájlt küldöd?", home)
        if not path:
            return
        if not os.path.exists(path):
            QMessageBox.warning(self.window, APP_NAME, f"Nem található:\n{path}")
            return
        card = TransferCard(self, exe, "send", path=path)
        self.window.remote_page.cards.add(card)
        card.start()

    def start_receive(self, code: str):
        exe = self._wormhole()
        if not exe:
            return
        card = TransferCard(self, exe, "receive", code=code)
        self.window.remote_page.cards.add(card)
        card.start()

    def show_remote_receive(self):
        self.show_window(self.window.remote_index)
        self.window.remote_page.focus_receive()

    # --- közeli eszközök (LocalSend)
    def ls_alias(self) -> str:
        default = (socket.gethostname() or "Kapocs").split(".")[0]
        return str(self.settings.value("ls/alias", default))[:40] or "Kapocs"

    def alias_changed(self, alias):
        self.window.nearby_page.set_alias(alias)
        if self.ls_core is not None:
            self.ls_core.alias = alias
            self.ls_core.announce()

    def start_nearby(self):
        if self.ls_core is not None:
            return
        self.ls_core = LocalSendCore(self.ls_alias(), save_dir(), DATA_DIR, self.ls_bridge)
        self.ls_core.trusted = set(self.trusted_devices())
        self.ls_core.start()
        self.window.nearby_page.clear_devices()
        self.window.nearby_page.refresh()
        self.window.nearby_page._update_buttons()

    def stop_nearby(self):
        if self.ls_core is None:
            return
        for card in self.window.nearby_page.cards.cards():
            card.abort()
        self.ls_core.stop()
        self.ls_core = None
        self.window.nearby_page.clear_devices()
        self.window.nearby_page.set_status("Kikapcsolva.")

    def send_nearby(self, dev, paths, text=None):
        if self.ls_core is None:
            return
        self.show_window(self.window.nearby_index)
        if text is not None:
            items = [ls_text_item(text)]
            summary = "💬 " + (text if len(text) <= 80 else text[:77] + "…")
        else:
            items = ls_items_from_paths(paths)
            if not items:
                QMessageBox.information(self.window, APP_NAME, "Nincs küldhető fájl (üres mappa?).")
                return
            first = os.path.basename(os.path.normpath(paths[0]))
            n = len(items)
            summary = (f"{first}" if n == 1 and len(paths) == 1 and os.path.isfile(paths[0])
                       else f"{first} és még {len(paths) - 1}" if len(paths) > 1
                       else f"{first} ({n} fájl)")
        total = sum(i["size"] for i in items)
        card = LocalCard(self, "send", dev.alias,
                         summary + (f"  –  {human_size(total)}" if text is None else ""), total)
        job = LSSendJob(self.ls_core, dev, items, card)
        card.job = job
        card.paths = list(paths or [])
        self.window.nearby_page.cards.add(card)
        job.start()

    def on_ls_incoming(self, req: LSRequest):
        """Valaki küldeni szeretne – megkérdezzük a felhasználót."""
        names = [i["name"] for i in req.items]
        shown = "\n".join("•  " + n for n in names[:8])
        if len(names) > 8:
            shown += f"\n…és még {len(names) - 8} fájl"
        self.notify("Fájl érkezik", f"{req.sender.alias} fájlt szeretne küldeni")
        self.show_window(self.window.nearby_index)
        box = QMessageBox(self.window)
        box.setWindowTitle(f"Fájl érkezik – {APP_NAME}")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"<b>{req.sender.alias}</b> ({req.sender.describe()}) "
                    f"fájlt szeretne küldeni neked:")
        box.setInformativeText(f"{shown}\n\nÖsszesen: {len(names)} fájl, {human_size(req.total)}\n"
                               f"Ide kerülnek: {short_path(save_dir())}")
        trust = None
        if req.verified:
            trust = QCheckBox("Ettől az eszköztől mindig fogadd el, kérdés nélkül")
            box.setCheckBox(trust)
        yes = box.addButton("Elfogadás", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Elutasítás", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(yes)
        timer = QTimer(box)
        timer.setSingleShot(True)
        timer.timeout.connect(box.reject)
        timer.start(LS_ACCEPT_TIMEOUT * 1000)
        box.exec()
        req.accepted = box.clickedButton() == yes
        req.trust = req.accepted and trust is not None and trust.isChecked()
        req.event.set()

    # --- megbízható eszközök: {ujjlenyomat: név}
    def trusted_devices(self) -> dict:
        try:
            d = json.loads(str(self.settings.value("ls/trusted", "{}") or "{}"))
            return {str(k).upper(): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
        except ValueError:
            return {}

    def set_trusted_devices(self, d: dict):
        self.settings.setValue("ls/trusted", json.dumps(d, ensure_ascii=False))
        if self.ls_core is not None:
            self.ls_core.trusted = set(d)

    def on_ls_trust_added(self, dev):
        d = self.trusted_devices()
        d[str(dev.fingerprint).upper()] = f"{dev.alias} ({dev.model or dev.type})"
        self.set_trusted_devices(d)

    def selected_drive_keys(self) -> list:
        try:
            v = json.loads(str(self.settings.value("files/drives", "[]") or "[]"))
            return [str(k) for k in v] if isinstance(v, list) else []
        except ValueError:
            return []

    def save_dir_changed(self):
        if self.ls_core is not None:
            self.ls_core.download_dir = save_dir()

    def on_ls_text(self, sender, text):
        self.notify("Üzenet érkezett", f"{sender.alias}: {text[:80]}")
        self.show_window(self.window.nearby_index)
        box = QMessageBox(self.window)
        box.setWindowTitle(f"Üzenet – {APP_NAME}")
        box.setText(f"<b>{sender.alias}</b> üzenete:")
        box.setInformativeText(text)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        copy = box.addButton("Másolás", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Bezárás", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() == copy:
            QApplication.clipboard().setText(text)

    def on_ls_recv_started(self, s):
        names = [i["name"] for i in s.items.values()]
        tops = []
        for n in names:
            t = n.split("/")[0]
            if t not in tops:
                tops.append(t)
        summary = tops[0] if len(tops) == 1 else f"{tops[0]} és még {len(tops) - 1}"
        if len(names) > 1:
            summary += f" ({len(names)} fájl)"
        card = LocalCard(self, "receive", s.sender.alias, f"{summary}  –  {human_size(s.total)}",
                         s.total)
        card.session = s
        card.status.setText("Fogadás…")
        self.recv_cards[s.sid] = card
        self.window.nearby_page.cards.add(card)

    def on_ls_recv_progress(self, s):
        card = self.recv_cards.get(s.sid)
        if card is not None and not sip.isdeleted(card):
            card.on_progress(s.received(), s.total)

    def on_ls_recv_done(self, s, ok, msg):
        card = self.recv_cards.pop(s.sid, None)
        if card is not None and not sip.isdeleted(card):
            card.results = list(s.results)
            card.on_finished(ok, msg)

    # --- felugró ablakot kérő linkek és hívásablakok
    def new_popup_page(self, svc: Service):
        page = Page(svc, self)
        self.pending.add(page)

        def first_url(url: QUrl):
            if url.isEmpty() or url.scheme() == "about":
                return
            page.urlChanged.disconnect(first_url)
            self.pending.discard(page)
            if svc.is_external(url):
                open_external(url)
                page.deleteLater()
                return
            view = QWebEngineView()
            view.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            page.setParent(view)
            view.setPage(page)
            view.setWindowTitle(svc.name)
            view.setWindowIcon(svc.icon)
            view.resize(900, 700)
            page.windowCloseRequested.connect(view.close)
            page.titleChanged.connect(view.setWindowTitle)
            self.popups.add(view)
            view.destroyed.connect(lambda _=None, v=view: self.popups.discard(v))
            view.show()

        page.urlChanged.connect(first_url)
        return page

    # --- beállítások
    def opt(self, key, default):
        return self.settings.value(f"opt/{key}", default, type=bool)

    def default_zoom(self) -> float:
        return float(self.settings.value("opt/default_zoom", 1.0))

    def set_autostart(self, enabled: bool, hidden: bool):
        if not enabled:
            if os.path.exists(AUTOSTART_FILE):
                os.remove(AUTOSTART_FILE)
            return
        prog = os.path.realpath(sys.argv[0])
        exec_line = f'"{prog}"' if os.access(prog, os.X_OK) else f'"{sys.executable}" "{prog}"'
        if hidden:
            exec_line += " --hidden"
        os.makedirs(os.path.dirname(AUTOSTART_FILE), exist_ok=True)
        with open(AUTOSTART_FILE, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\n"
                    f"Name={APP_NAME}\nExec={exec_line}\nIcon={APP_ID}\n"
                    f"Terminal=false\nStartupWMClass={APP_ID}\n"
                    "X-GNOME-Autostart-enabled=true\n")

    def show_settings(self, tab: str = None):
        if self.locked:
            self.show_window()
            return
        parent = self._dialog_parent()
        dlg = SettingsDialog(self, parent, tab)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                dlg.save()
            except OSError as e:
                QMessageBox.warning(parent, APP_NAME,
                                    f"Nem sikerült menteni az automatikus indítást:\n{e}")
            self.refresh_counts()

    # --- névjegy
    def show_about(self):
        box = QMessageBox(self._dialog_parent())
        box.setWindowTitle(f"Névjegy – {APP_NAME}")
        box.setIconPixmap(self.app_icon.pixmap(64, 64))
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(about_html())
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        box.exec()

    # --- ablakkezelés
    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.window.isVisible() and self.window.isActiveWindow():
                self.window.hide()
            else:
                self.show_window()

    def show_window(self, index=None):
        if index is not None:
            self.window.select(index)
        self.window.show()
        self.window.setWindowState(
            self.window.windowState() & ~Qt.WindowState.WindowMinimized)
        self.window.raise_()
        self.window.activateWindow()

    def _busy_cards(self):
        cards = self.window.remote_page.cards.cards() + self.window.nearby_page.cards.cards()
        return [c for c in cards if c.running()]

    # --- jelszavas védelem
    def lock_enabled(self) -> bool:
        return bool(self.settings.value("lock/hash", ""))

    def lock(self):
        if not self.lock_enabled():
            return
        self.locked = True
        self.window.set_locked(True)

    def unlock(self):
        self.locked = False
        self.window.set_locked(False)
        self.window.select(self.window.home_index if self.opt("start_home", True)
                           else int(self.settings.value("last", 0)))

    def _check_idle(self):
        minutes = int(self.settings.value("lock/idle", 10) or 0)
        if (minutes and not self.locked and self.lock_enabled()
                and time.monotonic() - self.idle.last > minutes * 60):
            self.lock()

    # --- önfrissítés
    def auto_update(self):
        if self.restart_pending:
            self._restart_if_idle()
        elif self.opt("auto_update", True):
            self.update_manual = False
            self.updater.check(install=True)

    def check_update_now(self):
        self.update_manual = True
        self.updater.check(install=True)

    def on_update_result(self, state, version, msg):
        manual, self.update_manual = self.update_manual, False
        parent = self._dialog_parent()
        if state == "installed":
            self.restart_pending = True
            self._notify("Kapocs frissítve", f"Új verzió: {version} – a Kapocs újraindul.",
                         self.app_icon, 6000)
            self._restart_if_idle()
        elif state == "available":
            if manual:
                QMessageBox.information(parent, APP_NAME,
                                        f"Új verzió érhető el: {version}\n\nEz a példány nem a "
                                        "telepített (inditas.py-val fut), ezért nem frissül magától. "
                                        "Frissítéshez futtasd: bash install.sh")
        elif manual:
            text = (f"A Kapocs naprakész ({APP_VERSION})." if state == "latest"
                    else f"A frissítés nem sikerült: {msg}")
            QMessageBox.information(parent, APP_NAME, text)

    def _restart_if_idle(self):
        """Csak akkor indul újra, ha épp nincs fájlátvitel; különben percenként újrapróbálja."""
        if self._busy_cards():
            QTimer.singleShot(60000, self._restart_if_idle)
            return
        self.restart_pending = False
        restart_app()
        self.quitting = True
        self.window.settings.setValue("geometry", self.window.saveGeometry())
        self.app.quit()

    def rollback_update(self):
        err = rollback()
        if err:
            QMessageBox.warning(self._dialog_parent(), APP_NAME, err)
            return
        # vissza ne frissüljön azonnal: az önfrissítés kikapcsol, amíg vissza nem kapcsolod
        self.settings.setValue("opt/auto_update", False)
        QMessageBox.information(self._dialog_parent(), APP_NAME,
                                "Visszaállítva. Az automatikus frissítést kikapcsoltam (Beállítások → "
                                "Általános), hogy ne frissüljön vissza rögtön. A Kapocs újraindul.")
        self._restart_if_idle()

    def quit(self):
        if self.quitting:
            return
        if self._busy_cards() and not confirm(
                self._dialog_parent(),
                "Fájlátvitel van folyamatban. Kilépéskor megszakad.\nBiztosan kilépsz?"):
            return
        self.quitting = True
        self.window.settings.setValue("geometry", self.window.saveGeometry())
        self.app.quit()

    def shutdown(self):
        """Az oldalakat a profilok előtt kell törölni, különben a QtWebEngine figyelmeztet."""
        if self.tray is not None:
            self.tray.hide()
        for card in self.window.remote_page.cards.cards() + self.window.nearby_page.cards.cards():
            card.abort()
        if self.ls_core is not None:
            self.ls_core.stop()
            self.ls_core = None
        for obj in list(self.popups) + [self.window] + list(self.pending) + list(self.pages):
            if not sip.isdeleted(obj):
                sip.delete(obj)
        for svc in self.services:
            if svc.profile is not None and not sip.isdeleted(svc.profile):
                sip.delete(svc.profile)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)

    # Csak egy példány fusson: ha már fut, azt hozzuk előre
    sock = QLocalSocket()
    sock.connectToServer(APP_ID)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return 0

    ctrl = Controller(app)

    QLocalServer.removeServer(APP_ID)
    server = QLocalServer()
    server.listen(APP_ID)

    def on_connection():
        conn = server.nextPendingConnection()
        if conn is not None:
            conn.disconnectFromServer()
        ctrl.show_window()
    server.newConnection.connect(on_connection)

    if "--hidden" not in sys.argv or ctrl.tray is None:
        ctrl.show_window()

    code = app.exec()
    ctrl.shutdown()
    return code
