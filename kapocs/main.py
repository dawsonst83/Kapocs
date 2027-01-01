"""A vezérlő (tálca, értesítések, küldések összehangolása) és az indítás."""
import html
from . import biztonsag as security
import subprocess

from PyQt6.QtCore import QThread

from . import fajlikonok as _art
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
from .kdeconnect import *  # noqa: F401,F403
from .web import *  # noqa: F401,F403
from .telefon import *  # noqa: F401,F403
from .letoltes import *  # noqa: F401,F403
from .kepernyokep import ShotJob  # noqa: F401
from .desktop import RUN_MODE_KEY
from .ertesitesek import NoticeCenter
from .kuldes_valaszto import pick
from .uveglap import load_ink
from .ablak import *  # noqa: F401,F403
from .nyelv import Own, tr, translate_menu

def dark_palette():
    from PyQt6.QtGui import QPalette
    p = QPalette()
    R = QPalette.ColorRole
    for role, c in ((R.Window, "#1E2227"), (R.WindowText, "#E6E9ED"), (R.Base, "#16191D"),
                    (R.AlternateBase, "#22262C"), (R.Text, "#E6E9ED"), (R.Button, "#2A2F36"),
                    (R.ButtonText, "#E6E9ED"), (R.Highlight, "#3D8BD9"), (R.HighlightedText, "#FFFFFF"),
                    (R.ToolTipBase, "#2A2F36"), (R.ToolTipText, "#E6E9ED"), (R.PlaceholderText, "#8A929C"),
                    (R.Link, "#6CB8F0"), (R.Mid, "#3A4048"), (R.Midlight, "#353B43"), (R.Dark, "#121418"),
                    (R.Light, "#3F4650"), (R.Shadow, "#000000")):
        p.setColor(role, QColor(c))
    for role in (R.WindowText, R.Text, R.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor("#6B727B"))
    return p


# ================================================================ vezérlő
class Controller:
    def __init__(self, app: QApplication, desktop_area=None, desktop_runtime=None, desktop_attach=None):
        self.app = app
        self.desktop_area = desktop_area
        self.desktop_runtime = desktop_runtime
        self.desktop_attach = desktop_attach
        self.desktop_configured = False
        self.quitting = False
        self.pages, self.pending, self.popups = set(), set(), set()
        self.last_notification = None
        self.notification_page = None
        self.settings = QSettings(APP_ID, APP_ID)
        protect_settings(self.settings)
        from . import felulet
        felulet.load(self.settings)
        set_icon_style(self.settings.value(ICON_STYLE_KEY, DEFAULT_ICON_STYLE))     # az ikonok már ezzel a stílussal készülnek
        _art.set_folder_color(self.settings.value(_art.FOLDER_KEY, _art.COLORS[0][1]))
        load_page_look(self.settings)
        from .porszallas import take_new_default
        take_new_default(self.settings)
        self.notices = NoticeCenter(self.settings)
        add_new_services(self.settings)             # pl. a Gmail egyszer bekapcsol a frissítés után
        self.services = [Service(**d) for d in enabled_services(self.settings)]
        self.ls_core = None
        self.ls_bridge = LSBridge()
        self.recv_cards = {}             # LocalSend munkamenet-azonosító -> kártya

        for svc in self.services:
            # Külön, tartós profil szolgáltatásonként:
            # ~/.local/share/kapocs/QtWebEngine/<név>
            prof = QWebEngineProfile(svc.key)
            if hasattr(prof, "setPersistentPermissionsPolicy"):
                prof.setPersistentPermissionsPolicy(prof.PersistentPermissionsPolicy.AskEveryTime)
            prof.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
            # Normál Chrome-ként mutatkozik be (a "QtWebEngine" jelölést egyes oldalak tiltják)
            prof.setHttpUserAgent(re.sub(r"\s*QtWebEngine/\S+", "", prof.httpUserAgent()))
            if svc.ua == "firefox":                  # a Google csak így engedi a bejelentkezést
                make_firefox_profile(prof)
            s = prof.settings()
            W = QWebEngineSettings.WebAttribute
            s.setAttribute(W.PlaybackRequiresUserGesture, False)
            s.setAttribute(W.ScreenCaptureEnabled, True)
            s.setAttribute(W.JavascriptCanPaste, False)     # a lap magától ne olvashassa a vágólapot (a Ctrl+V megy)
            s.setAttribute(W.JavascriptCanAccessClipboard, True)
            prof.downloadRequested.connect(self.on_download)
            prof.setNotificationPresenter(lambda n, s=svc: self.on_notification(s, n))
            svc.profile = prof
            self.allow_notifications(svc)

        self.app_icon = load_app_icon()
        self.remote_icon = mac_tile_icon("globe", "#12A38C", fallback=draw_remote_icon)
        self.nearby_icon = mac_tile_icon("radio", "#8B5CF6", fallback=draw_nearby_icon)
        self.home_icon = mac_tile_icon("house", "#F7931E", fallback=lambda: draw_service_icon("#F39C12"))
        self.gear_icon = mac_tile_icon("settings", "#8A929C", fallback=draw_gear_icon)
        self.phone_icon = mac_tile_icon("smartphone", "#0EA5E9", fallback=lambda: draw_service_icon("#0EA5E9"))
        self.kdc = KDEConnect()
        self.web = WebCompanion(self, DATA_DIR)
        # letöltéskezelő (a Firefox-bővítménytől vagy kézzel); a félbemaradtakat folytatja
        self.downloads_icon = mac_tile_icon("download", "#6366F1")
        self.scanner = security.Scanner(self)
        self.page_downloads = set()                 # a futó böngészős mentések, hogy a szemétgyűjtő ne vigye el őket
        if not os.environ.get("KAPOCS_NO_PHISHING_LISTS"):   # a próbák ne töltsék le
            from .adathalasz import ListUpdater
            self.phishing_lists = ListUpdater(self.settings, app)
        self.downloads = DownloadManager(app)
        self.retention_timer = QTimer(app)
        self.retention_timer.timeout.connect(lambda: security.expire(self.settings, self.downloads))
        self.retention_timer.start(3600000)
        security.expire(self.settings, self.downloads)
        self.downloads.completed.connect(self.on_download_done)
        for item in self.downloads.items:
            if getattr(item, "scan_state", "") == "pending":
                if self.scanner.enabled() and item.path and os.path.exists(item.path):
                    self.scanner.submit(item.path, item)
                else:
                    item.scan_state = "error"
        self.downloads.verified.connect(self.on_download_verified)
        if not os.environ.get("KAPOCS_NO_FIREFOX_HOST"):     # a próbák ne írják át a valódit
            install_firefox_host()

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
            self.tray_send = QAction(self.remote_icon, "Fájlküldés", menu)
            self.tray_send.triggered.connect(
                lambda: self.show_window(self.window.first_send_index()))
            menu.addAction(self.tray_send)
            self.tray_clip = menu.addMenu(self.nearby_icon, "Vágólap küldése")
            self.tray_clip.aboutToShow.connect(self._fill_clip_menu)
            self.clip_action = menu.addAction("Vágólap-előzmények", lambda: self.comfort.history())
            shot = menu.addMenu(self.phone_icon, "Képernyőkép a telefonra")
            shot.addAction("Teljes képernyő", lambda: self.screenshot_to_phone(False))
            shot.addAction("Terület kijelölése…", lambda: self.screenshot_to_phone(True))
            menu.addAction("Szöveg felismerése a képernyőről…", self.read_screen)
            self.tray_interpreter = menu.addAction("Élő tolmács…", self.open_interpreter)
            self.tray_interpreter_stop = menu.addAction("Élő tolmács leállítása", lambda: self.interpreter.engine.stop())
            menu.addSeparator()
            self.tray_lock = QAction("Zárolás", menu)
            self.tray_lock.triggered.connect(lambda: (self.lock(), self.window.hide()))
            menu.addAction(self.tray_lock)
            a = QAction("Beállítások…", menu)
            a.triggered.connect(self.show_settings)
            menu.addAction(a)
            menu.addAction("Próbaértesítés",
                           lambda: self._notify(APP_NAME, "A Kapocs értesítései működnek.", self.app_icon, 5000,
                                                force=True))
            a = QAction("Névjegy", menu)
            a.triggered.connect(self.show_about)
            menu.addAction(a)
            self.tray_restart = QAction("Újraindítás", menu)
            self.tray_restart.triggered.connect(self.request_restart)
            menu.addAction(self.tray_restart)
            a = QAction("Kilépés", menu)
            a.triggered.connect(self.quit)
            menu.addAction(a)
            translate_menu(menu)
            self.tray_menu = menu
            menu.aboutToShow.connect(self._update_tray_menu)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self.on_tray_activated)
            self.tray.messageClicked.connect(self.on_message_clicked)
            self.tray.show()

        self.closing = False
        b = self.ls_bridge
        b.sig_device.connect(self._until_exit(lambda d: self.window.nearby_page.add_device(d)))
        b.sig_cleared.connect(self._until_exit(lambda: self.window.nearby_page.clear_devices()))
        b.sig_status.connect(self._until_exit(lambda t: self.window.nearby_page.set_status(t)))
        b.sig_scan_done.connect(self._until_exit(lambda: self.window.nearby_page.scan_done()))
        b.sig_incoming.connect(self._until_exit(self.on_ls_incoming))
        b.sig_text.connect(self._until_exit(self.on_ls_text))
        b.sig_recv_started.connect(self._until_exit(self.on_ls_recv_started))
        b.sig_recv_progress.connect(self._until_exit(self.on_ls_recv_progress))
        b.sig_recv_done.connect(self._until_exit(self.on_ls_recv_done))
        b.sig_trust_added.connect(self._until_exit(self.on_ls_trust_added))

        self.locked = False
        self.pending_texts = []
        self._orig_style = app.style().name()
        if desktop_area == "szabad":
            clear_desktop_once(self.settings)
        self._decide_dark()                       # a főablak már a jó színekkel épül fel
        self.apply_look()                         # az ablak előtt: így nem kell mindent kétszer stílusozni
        self.window = MainWindow(self)
        from .kenyelem import Comfort
        self.comfort = Comfort(self)
        from .telefon_szinkron import Sync
        self.phone_sync = Sync(self)
        from .extrak import Extras
        self.extras = Extras(self)
        from .jegyzetek import Jegyzetek
        from .polc import Polc
        self.shelf = Polc(self)
        self.notes = Jegyzetek(self)
        from .kozos_lista import KozosLista
        self.shared_list = KozosLista(self)
        self.shared_list.changed.connect(self.window.nearby_page.show_sharing)
        self.ls_bridge.sig_device.connect(self._until_exit(self.shared_list.seen))
        from .mediaeszkozok import MediaTools
        self.media = MediaTools(self)
        chat = self.window.remote_page.chat
        chat.unread_changed.connect(lambda _n: self.refresh_counts())
        chat.presence_changed.connect(self.refresh_counts)
        if self.opt("web_enabled", False):
            err = self.web.start()
            if err:
                self._notify("Kapocs a telefonon", err, self.app_icon, 8000)
        hints = app.styleHints()
        if hasattr(hints, "colorSchemeChanged"):  # a KDE témaváltását élőben követi
            hints.colorSchemeChanged.connect(lambda *_: self.apply_look())
        if self.lock_enabled():
            self.lock()                                    # induláskor zárolva
        self.idle = IdleWatcher()
        self.app.installEventFilter(self.idle)
        self.idle_timer = QTimer()
        self.idle_timer.timeout.connect(self._check_idle)
        self.idle_timer.start(5000)
        from .kepernyovedo import Kepernyovedo
        self.saver = Kepernyovedo(self)
        if self.opt("show_nearby", True):
            self.start_nearby()

        # önfrissítés a GitHubról
        self.updater = Updater()
        self.updater.sig_result.connect(self._until_exit(self.on_update_result))
        self.update_manual = False
        self.update_peek = False
        self.restart_pending = False
        self.update_offer = ""                      # ezt a talált új verziót kell még felajánlani
        self.mode_changed = False                   # a Beállításokban másik megjelenési módot választottak
        # Indulásonként egyszer nézi meg, van-e új verzió; telepíteni csak rákérdezés után telepít.
        QTimer.singleShot(10000, self.peek_update)

    def _update_tray_menu(self):
        self.tray_restart.setEnabled(not self.locked and not self.quitting)
        self.clip_action.setVisible(not self.locked and self.opt("clip_history", True))
        self.tray_clip.menuAction().setVisible(self.ls_core is not None)
        self.tray_lock.setVisible(self.lock_enabled() and not self.locked)
        self.tray_send.setVisible(self.opt("show_remote", True) or self.opt("show_nearby", True))
        self.tray_interpreter.setVisible(self.opt("interpreter", True) and not self.locked)
        self.tray_interpreter_stop.setVisible(self.interpreting)
        translate_menu(self.tray_menu)

    def allow_notifications(self, svc: Service):
        """A bekapcsolt csevegő saját oldala indulástól küldhet értesítést. Az engedélyt a profil nem
        jegyzi meg (AskEveryTime), az oldalak pedig maguktól nem mindig kérik újra."""
        if QWebEnginePermission is None or not hasattr(svc.profile, "queryPermission"):
            return
        url = QUrl(svc.url)
        origin = QUrl(f"{url.scheme()}://{url.authority()}")
        permission = svc.profile.queryPermission(origin, QWebEnginePermission.PermissionType.Notifications)
        if self.opt("notifications", True):
            permission.grant()
        else:
            permission.reset()                   # a Beállításokban kikapcsolva a korábbi sem marad

    # --- olvasatlan számlálók
    def on_title(self, svc: Service, title: str):
        svc.count = parse_unread(title)
        self.refresh_counts()
        if svc.key == "gmail":
            # a számláló mappánként változik: csak a betöltött Beérkező levelek száma számít
            if "@" not in title or svc.view is None or svc.view.url().fragment() not in ("", "inbox"):
                return
            if svc.announced is None:                  # induláskor a régi olvasatlanokról nem szól
                svc.announced = svc.count
        svc.unread = svc.count
        if svc.unread > svc.announced:
            QTimer.singleShot(3000, lambda: self._announce_unread(svc))
        elif svc.unread < svc.announced:                # a cím villoghat: csak a tartós csökkenés számít
            QTimer.singleShot(10000, lambda n=svc.unread: self._lower_announced(svc, n))

    def _lower_announced(self, svc: Service, count: int):
        if svc.unread == count and svc.announced is not None:
            svc.announced = min(svc.announced, count)

    def _announce_unread(self, svc: Service):
        """Tartalék: ha nőtt az olvasatlanok száma, de az oldal maga nem küldött értesítést."""
        if self.quitting or svc.announced is None or svc.unread <= svc.announced:
            return
        svc.announced = svc.unread
        if (not self.opt("notifications", True)
                or time.monotonic() - svc.last_web_note < 15):
            return
        what = "levél" if svc.key == "gmail" else "beszélgetés"
        self._notify(svc.name, f"{svc.unread} olvasatlan {what}", svc.icon, 6000,
                     page=self.services.index(svc))

    def refresh_counts(self):
        show = self.opt("badge", True)
        for svc in self.services:
            svc.button.setIcon(badge_icon(svc.icon, svc.count if show else 0))
            svc.button.setToolTip(
                f"{svc.name} – {svc.count} olvasatlan" if svc.count else svc.name)
        chat = getattr(getattr(self.window, "remote_page", None), "chat", None)
        chat_unread = chat.unread_count() if chat is not None else 0
        if hasattr(self.window, "send_btn"):
            self.window.send_btn.setIcon(badge_icon(self.remote_icon, chat_unread if show else 0))
            self.window.send_btn.setToolTip(
                f"Fájlküldés – {chat_unread} olvasatlan"
                if chat_unread else "Fájlküldés – interneten vagy Wi-Fi-n")
        total = sum(s.count for s in self.services) + chat_unread
        icon = badge_icon(self.app_icon, total if show else 0)
        self.window.setWindowTitle(f"{APP_NAME} ({total})" if total else APP_NAME)
        self.window.setWindowIcon(icon)
        if self.tray is not None:
            if self.opt("tray_progress", True):
                from .kenyelem import progress_icon
                icon = progress_icon(icon, self.downloads)
            if self.interpreting:
                from .tolmacs.jelzes import listening_icon
                icon = listening_icon(icon)
            self.tray.setIcon(icon)
            parts = [tr("az Élő tolmács figyel")] if self.interpreting else []
            parts += [f"{s.name}: {s.count}" for s in self.services if s.count]
            if chat_unread:
                parts.append(f"Élő beszélgetés: {chat_unread}")
            elif chat is not None and chat.ready:
                parts.append(tr(f"Élő beszélgetés ({chat.display_peer_name()}): ")
                             + ("online" if chat.peer_online else "offline"))
            self.tray.setToolTip(APP_NAME + (" – " + ", ".join(parts) if parts else ""))

    # --- értesítések
    def on_notification(self, svc: Service, notification):
        svc.last_web_note = time.monotonic()
        if not self.opt("notifications", True):
            return
        if self.opt("notif_preview", True) and not self.locked:
            title = f"{svc.name} – {notification.title()}"
            body = notification.message()
        else:
            title, body = svc.name, tr("Új üzeneted érkezett")
        self._notify(title, body, svc.icon, 6000, notification=(svc, notification))
        notification.show()

    def _notify(self, title, body, icon, ms, *, notification=None, page=None, force=False):
        """Minden értesítés ezen megy át: bekerül a harang listájába, és felugrik, ha nincs Ne zavarjanak."""
        if getattr(getattr(self, "extras", None), "shield", None):
            return
        if notification is None:                          # az üzenetküldő oldalak szövege marad, ahogy jött
            title, body = tr(title), tr(body)
        if notification is not None:
            def action():
                self._open_notice(notification, None)
        elif page is not None:
            def action():
                self._open_notice(None, page)
        else:
            action = None
        if not self.notices.add(title, body, icon, action) and not force:
            return
        self.last_notification = notification
        self.notification_page = page
        if self.tray is not None and self.tray.supportsMessages():
            self.tray.showMessage(title, body, icon, ms)
        else:
            program = shutil.which("notify-send")
            if program:
                QProcess.startDetached(program, ["-a", APP_NAME, "-i", APP_ID, "-t", str(ms),
                                                 "-h", f"string:desktop-entry:{APP_ID}", "--", title, body])

    def notify(self, title, body):
        """Fájlküldési és egyéb esemény: mindig eljut a rendszer értesítései közé, akkor is, ha a
        Kapocs van előtérben (asztali módban szinte mindig az aktív)."""
        self._notify(title, body, self.app_icon, 6000)

    def on_message_clicked(self):
        notification, self.last_notification = self.last_notification, None
        page, self.notification_page = self.notification_page, None
        self._open_notice(notification, page)

    def _open_notice(self, notification, page):
        if notification is None:
            self.show_window(page)
            return
        svc, n = notification
        self.show_window(self.services.index(svc))
        try:
            n.click()
        except RuntimeError:
            pass

    # --- böngészős letöltések
    def on_download(self, dl: QWebEngineDownloadRequest):
        from .fajltarhely import WebDownload, is_hoster_url

        url = dl.url().toString()
        page = dl.page()
        source_page = page.url().toString() if page is not None else ""
        if dl.url().scheme() not in ("http", "https"):
            # A böngésző által előállított fájl ugyanúgy menthető, mint korábban.
            dl.setDownloadDirectory(save_dir())
            dl.setDownloadFileName(web_download_name(dl))

            def done():
                self.page_downloads.discard(dl)
                if dl.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
                    self.scanner.submit(os.path.join(dl.downloadDirectory(), dl.downloadFileName()))
                    self._notify("Letöltés kész", dl.downloadFileName(), self.app_icon, 4000)

            self.page_downloads.add(dl)
            dl.isFinishedChanged.connect(done)
            dl.accept()
            return

        item = WebDownload(
            self.downloads, url=url, folder=save_dir(), source="Kapocs böngésző",
            referrer=source_page if valid_url(source_page) else "",
            page=source_page if is_hoster_url(source_page) else "",
            ua=page.profile().httpUserAgent() if page is not None else "",
        )
        try:
            item.attach(dl)
        except OSError:
            dl.cancel()
            item.deleteLater()
            self._notify("A letöltés nem indult el", "A letöltési mappa nem írható.", self.downloads_icon, 5000)
            return
        self.downloads.add_item(item)

    # --- letöltéskezelő
    def handle_download(self, dl: dict):
        from .fajltarhely import is_hoster_url, open_hoster_window
        if is_hoster_url(dl.get("url")):                # pl. jobb klikk → Letöltés Kapoccsal egy Rapidgator-linken
            open_hoster_window(self.downloads, dl["url"], dl.get("folder") or "")
            return
        try:
            item = self.downloads.add(**dl)
        except (ValueError, TypeError):
            return
        self._notify("Kapocs letölti", item.name or urlsplit(item.url).hostname or "Letöltés", self.downloads_icon, 3000)

    def on_download_done(self, item):
        self.scanner.submit(item.path, item)
        peer = "torrent" if getattr(item, "kind", "") == "torrent" else (urlsplit(item.url).hostname or "")
        record_transfer("letoltes", "in", item.name, peer, item.path)
        self._notify("Letöltés kész", item.name, self.downloads_icon, 5000)

    def on_download_verified(self, item):
        if item.verify == "bad":
            self._notify("Sérült vagy hamis letöltés!", f"{item.name}: az ellenőrzőösszeg nem egyezik. "
                         "Ne nyisd meg, töltsd le újra.", self.downloads_icon, 15000)

    # --- fájlküldés neten (Magic Wormhole)
    def _dialog_parent(self):
        return self.window if self.window.isVisible() else None

    def _wormhole(self):
        from .osszetevok import ensure
        if ensure(self._dialog_parent(), ("magic-wormhole",), find_wormhole):
            return find_wormhole()
        return None

    def send_path(self, path: str = None, folder: bool = False):
        self.show_window(self.window.remote_index)
        exe = self._wormhole()
        if not exe:
            return
        if not path:
            path = next(iter(pick(self, self.window, "Melyik mappát küldöd?" if folder else "Melyik fájlt küldöd?",
                                  "folder" if folder else "file")), "")
        if not path:
            return
        if not os.path.exists(path):
            QMessageBox.warning(self.window, APP_NAME, f"Nem található:\n{path}")
            return
        chat = self.window.remote_page.chat
        if chat.ready and os.path.isfile(path):
            if chat.attachment and not confirm(self.window, "Lecseréled a beszélgetéshez csatolt fájlt?"):
                return
            chat._set_attachment(path, "")
            self.window.send_scroll.ensureWidgetVisible(chat.send)
            return
        card = TransferCard(self, exe, "send", path=path)
        self.window.remote_page.add_sender(card)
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

    # --- fájlküldés wifin (LocalSend)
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
        self.ls_core.trusted_ips = self.trusted_ips()
        self.ls_core.policy = security.device_policy(self.settings)
        self.ls_core.deny_unknown = self.settings.value("security/unknown", False, type=bool)
        self.ls_core.lists = self.shared_list
        self.ls_core.start()
        self.shared_list.later(5000)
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

    def send_nearby(self, dev, paths, text=None, show=True):
        if self.ls_core is None:
            return
        if show:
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
        if self.locked:
            req.accepted = False
            req.event.set()
            security.event("Zárolás alatt érkező fájlkérés elutasítva")
            return
        names = [i["name"] for i in req.items]
        shown = "\n".join("•  " + n for n in names[:8])
        if len(names) > 8:
            shown += tr(f"\n…és még {len(names) - 8} fájl")
        self.notify("Fájl érkezik", f"{req.sender.alias} fájlt szeretne küldeni")
        self.show_window(self.window.nearby_index)
        box = QMessageBox(self.window)
        box.setWindowTitle(f"Fájl érkezik – {APP_NAME}")
        box.setIcon(QMessageBox.Icon.Question)
        # a nevet és a fájlneveket a küldő adja meg: formázásként ne érvényesüljenek
        box.setText(f"<b>{html.escape(req.sender.alias)}</b> ({html.escape(req.sender.describe())}) "
                    f"fájlt szeretne küldeni neked:")
        box.setInformativeText(plain_html(tr(f"{shown}\n\nÖsszesen: {len(names)} fájl, {human_size(req.total)}\n"
                                          f"Ide kerülnek: {short_path(save_dir())}")
                                          + (tr("\n\nEz az eszköz a megbízhatóid között van, de most más hálózati címről "
                                             "jelentkezik. Ez routercsere vagy új wifi után megszokott; idegen "
                                             "hálózaton légy óvatos.") if req.moved else "")))
        trust = None
        if req.verified and str(req.sender.fingerprint).upper() not in self.trusted_devices():
            trust = QCheckBox("Ettől az eszköztől mindig fogadd el, kérdés nélkül")
            box.setCheckBox(trust)
        yes = box.addButton("Elfogadás", QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton("Elutasítás", QMessageBox.ButtonRole.RejectRole)
        # gépelés közben felugorva egy véletlen Enter ne fogadjon el semmit
        box.setDefaultButton(no)
        timer = QTimer(box)
        timer.setSingleShot(True)
        timer.timeout.connect(box.reject)
        timer.start(LS_ACCEPT_TIMEOUT * 1000)
        box.exec()
        req.accepted = box.clickedButton() == yes and not self.locked
        security.event("Fájlfogadás jóváhagyva" if req.accepted else "Fájlfogadás elutasítva")
        req.trust = req.accepted and trust is not None and trust.isChecked()
        req.event.set()

    # --- megbízható eszközök: {ujjlenyomat: név}
    def trusted_devices(self) -> dict:
        try:
            d = json.loads(str(self.settings.value("ls/trusted", "{}") or "{}"))
            return {str(k).upper(): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
        except ValueError:
            return {}

    def trusted_ips(self) -> dict:
        try:
            d = json.loads(str(self.settings.value("ls/trusted_ips", "{}") or "{}"))
            return {str(k).upper(): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
        except ValueError:
            return {}

    def set_trusted_devices(self, d: dict):
        self.settings.setValue("ls/trusted", json.dumps(d, ensure_ascii=False))
        self.settings.setValue("ls/trusted_ips", json.dumps(
            {k: v for k, v in self.trusted_ips().items() if k in d}))
        if self.ls_core is not None:
            self.ls_core.trusted = set(d)
            self.ls_core.policy = security.device_policy(self.settings)
            self.ls_core.deny_unknown = self.settings.value("security/unknown", False, type=bool)

    def on_ls_trust_added(self, dev):
        ips = self.trusted_ips()
        ips[str(dev.fingerprint).upper()] = dev.ip
        self.settings.setValue("ls/trusted_ips", json.dumps(ips))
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

    def on_ls_text(self, sender, text, trusted=False):
        if trusted and not self.locked and self.opt("clip_auto", True):
            QApplication.clipboard().setText(text)        # megbízható eszközről: egyenesen a vágólapra
            preview = "" if self.locked else f": {text[:80]}"
            self._notify("Vágólapra került", Own(f"{sender.alias}{preview}"), self.app_icon, 5000)
            return
        if self.locked:                                   # zárolva: a szöveg nem látszik, feloldás után igen
            self.pending_texts.append((sender, text))
            self._notify("Üzenet érkezett", f"{sender.alias} – oldd fel a Kapocsot", self.app_icon, 6000)
            return
        self.notify("Üzenet érkezett", Own(f"{sender.alias}: {text[:80]}"))
        self.show_window(self.window.nearby_index)
        box = QMessageBox(self.window)
        box.setWindowTitle(f"Üzenet – {APP_NAME}")
        box.setText(f"<b>{html.escape(sender.alias)}</b> üzenete:")
        box.setInformativeText(plain_html(text))
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        copy = box.addButton("Másolás", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Bezárás", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() == copy:
            QApplication.clipboard().setText(text)

    # --- parancsok (Dolphin jobb klikk, második indítás)
    def handle_command(self, cmd, paths):
        if self.locked:                                  # előbb a jelszó, utána a küldés
            self.pending_cmd = (cmd, paths)
            self.show_window()
            return
        if cmd == "send-remote" and paths:
            for p in paths:
                self.send_path(p)
        elif cmd == "send-nearby" and paths:
            self.show_window(self.window.nearby_index)
            self._send_nearby_pick(paths, tries=0)
        elif cmd == "shelf":
            self.shelf.command(paths)
        elif cmd == "note":
            if not self.locked:
                self.notes.new(paths=paths)
        elif cmd == "search":
            self.show_window()
            QTimer.singleShot(0, lambda: self.extras.in_dialog or self.extras.run("search"))
        elif cmd in ("screenshot", "screenshot-region"):
            self.screenshot_to_phone(cmd == "screenshot-region")
        elif cmd == "read-screen":
            self.read_screen()
        elif cmd == "interpreter":
            self.open_interpreter(paths[0] if paths else "")
        elif cmd == "torrent" and paths:
            self.show_window(self.window.downloads_index)
            for src in paths:
                if is_magnet(src) or is_torrent_file(src):
                    self.window.downloads_page.add_torrent(src)
        else:
            self.show_window(launch=cmd == "show")

    # --- képernyőkép a telefonra (tálcamenü, Telefon oldal, vagy gyorsbillentyű: kapocs --kepernyokep)
    def screenshot_to_phone(self, region=False):
        if getattr(self, "_shot_busy", False):
            return
        self._shot_busy = True
        job = ShotJob(self.app)
        job.done.connect(lambda path, err, job=job: self._shot_done(path, err, job))
        QTimer.singleShot(400, lambda: job.start(region))    # a menü/ablak előbb tűnjön el

    def _shot_done(self, path, err, job):
        self._shot_busy = False
        job.deleteLater()
        if not path:
            if err:
                self._notify("Képernyőkép", err, self.phone_icon, 6000)
            return
        name = os.path.basename(path)
        devs = self.kdc.devices()
        if len(devs) > 1:
            names = [d["name"] for d in devs]
            choice, ok = QInputDialog.getItem(self._dialog_parent(), APP_NAME, "Melyik eszközre küldjem?",
                                              names, 0, False)
            devs = [devs[names.index(choice)]] if ok else []
            if not ok:
                self._notify("Képernyőkép elmentve", short_path(path), self.phone_icon, 5000)
                return
        if devs:
            self.kdc.share(devs[0]["id"], [path])
            record_transfer("kozeli", "out", name, devs[0]["name"], path)
            self._notify("Képernyőkép elküldve", f"{devs[0]['name']} – {name}", self.phone_icon, 4000)
        elif self.ls_core is not None:
            self.handle_command("send-nearby", [path])        # LocalSend: eszköz választása
        else:
            self._notify("Képernyőkép elmentve", f"{short_path(path)} – nincs csatlakozott telefon "
                         "(KDE Connect vagy Fájlküldés wifin).", self.phone_icon, 8000)

    # --- szöveg a képernyőről (tálcamenü, kereső, vagy gyorsbillentyű: kapocs --kepernyoszoveg)
    def read_screen(self):
        from . import szovegfelismeres as reader
        if self.locked or getattr(self, "_shot_busy", False):
            return
        # a felület nyelvi csomagját egyszer ajánlja fel; nélküle a meglévő nyelvekkel is működik
        if not reader.ready() and not (reader.languages() and self.settings.value(reader.ASKED_KEY, False, type=bool)):
            from .osszetevok import ensure
            self.settings.setValue(reader.ASKED_KEY, True)
            ensure(self._dialog_parent(), reader.PACKAGES, reader.ready)
        codes = reader.languages()
        if not codes:
            return
        self._shot_busy = True
        job = reader.ReadJob(self.app)
        job.done.connect(lambda text, problem, job=job: self._screen_read(text, problem, job))
        QTimer.singleShot(400, lambda: job.start(codes))     # a menü/ablak előbb tűnjön el

    def _screen_read(self, text, problem, job):
        self._shot_busy = False
        job.deleteLater()
        if not text:
            self._notify("Szövegfelismerés", problem or "Nem találtam szöveget a kijelölt területen.", self.app_icon, 6000)
            return
        if self.locked:                                      # közben zárolt: a szöveg ne látszódjon
            return
        from . import fordito
        QApplication.clipboard().setText(text)
        fordito.show(self._dialog_parent(), self.settings, text, "Felismert szöveg", tr("A vágólapra került."))

    # --- Élő tolmács (oldalsáv, tálcamenü, kereső, vagy: kapocs --tolmacs [videó])
    interpreter = None                                       # az első használatkor jön létre, addig semmi nem fut belőle

    @property
    def interpreting(self) -> bool:
        return self.interpreter is not None and self.interpreter.engine.running

    def open_interpreter(self, film=""):
        if self.locked or not self.opt("interpreter", True):
            return
        if self.interpreter is None:
            from .tolmacs.ablak import Tolmacs
            self.interpreter = Tolmacs(self)
        self.interpreter.show()
        if film:
            self.interpreter.open_film(film)

    def interpreter_changed(self):
        """Elindult vagy leállt: a tálcán és a bal sávban is látsszon, hogy figyel."""
        if self.interpreting != getattr(self, "_interpreting_shown", False):
            self._interpreting_shown = self.interpreting
            self.window.interpreter_btn.live = self.interpreting
            self.window.interpreter_btn.update()
            self.refresh_counts()

    def _send_nearby_pick(self, paths, tries):
        """Eszköz választása a Dolphinból küldött fájlokhoz (frissen indulva pár mp-et vár)."""
        if self.ls_core is None:
            QMessageBox.information(self.window, APP_NAME,
                                    "A Fájlküldés wifin ki van kapcsolva (Beállítások → Fájlküldés wifin).")
            return
        devs = sorted(self.ls_core.devices.values(), key=lambda d: d.alias.lower())
        if not devs and tries < 6:
            QTimer.singleShot(700, lambda: self._send_nearby_pick(paths, tries + 1))
            return
        if not devs:
            QMessageBox.information(self.window, APP_NAME, "Nem látok közeli eszközt. Nyisd meg a LocalSendet "
                                    "a telefonon, majd próbáld újra.")
            return
        names = [f"{d.alias}  ({d.model or d.type})" for d in devs]
        what = os.path.basename(paths[0]) + (tr(f" és még {len(paths) - 1}") if len(paths) > 1 else "")
        choice, ok = QInputDialog.getItem(self.window, f"Küldés – {APP_NAME}",
                                          f"Hova küldjem?\n{what}", names, 0, False)
        if ok:
            self.send_nearby(devs[names.index(choice)], paths)

    def send_clipboard(self, dev):
        """A vágólap küldése: szöveg/link szövegként, kimásolt fájlok fájlként."""
        md = QApplication.clipboard().mimeData()
        paths = local_paths_from_mime(md)
        if paths:
            self.send_nearby(dev, paths)
            return
        text = QApplication.clipboard().text()
        if not text.strip():
            self._notify(APP_NAME, "A vágólap üres.", self.app_icon, 3000)
            return
        self.send_nearby(dev, None, text=text, show=False)
        self._notify("Vágólap elküldve", f"→ {dev.alias}", self.app_icon, 3000)

    def _fill_clip_menu(self):
        m = self.tray_clip
        m.clear()
        devs = sorted(self.ls_core.devices.values(), key=lambda d: d.alias.lower()) if self.ls_core else []
        for d in devs:
            m.addAction(d.alias, lambda d=d: self.send_clipboard(d))
        if not devs:
            a = m.addAction("Nincs látható eszköz")
            a.setEnabled(False)

    def on_ls_recv_started(self, s):
        names = [i["name"] for i in s.items.values()]
        tops = []
        for n in names:
            t = n.split("/")[0]
            if t not in tops:
                tops.append(t)
        summary = tops[0] if len(tops) == 1 else f"{tops[0]} és még {len(tops) - 1}"
        if len(names) > 1:
            summary += tr(f" ({len(names)} fájl)")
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
        for path in s.results:
            self.scanner.submit(path)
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
            if svc.view is not None and svc.opens_inline(url):    # pl. Gmail-belépés: a Kapocs ablakában
                svc.view.setUrl(url)
                page.deleteLater()
                if svc in self.services:
                    self.show_window(self.services.index(svc))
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
        if self.desktop_area and not self.settings.value(RUN_MODE_KEY, ""):
            exec_line += f" --desktop={self.desktop_area}"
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
        self.show_window()
        self.window.open_settings(tab)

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

    def show_window(self, index=None, *, launch=False):
        startup = getattr(self, "startup_guard", None)
        if startup is not None:
            startup.begin()
        opening = index is None and (launch or not self.window.isVisible() or self.window.isMinimized())
        if opening and not self.locked and self.opt("start_home", True):
            index = self.window.home_index
        if not getattr(self, "_changes_shown", False) and not self.locked:
            self._changes_shown = True
            QTimer.singleShot(700, self.show_changes_if_updated)
        if index is not None:
            self.window.select(index)
        if self.desktop_area:
            if not self.desktop_configured:
                from .desktop import configure_desktop

                configure_desktop(self, self.desktop_runtime, self.desktop_attach, self.desktop_area)
                self.desktop_configured = True
                if index is not None:
                    self.window.select(index)
        self.window.show()
        if startup is not None:
            startup.observe(self)
        if not self.desktop_area:
            self.window.setWindowState(
                self.window.windowState() & ~Qt.WindowState.WindowMinimized)
            self.window.raise_()
            self.window.activateWindow()
        if self.update_offer:
            QTimer.singleShot(1200, self._until_exit(self.offer_update))
        if opening:
            if self.locked:
                self._intro_pending = True
            else:
                self._play_intro()

    def _play_intro(self):
        if getattr(getattr(self, "startup_guard", None), "safe", False):
            return
        from .intro import Szetcsuszas
        if any(layer.isVisible() for layer in self.window.findChildren(Szetcsuszas)):
            return
        if self.opt("intro", True) and not os.environ.get("KAPOCS_NO_INTRO"):
            from .prizma import play_home, options
            if not options(self.settings)[2]:
                if self.settings.value("glass/classic_intro", False, type=bool):
                    Szetcsuszas.play(self.window, self.window.central, sound=self.opt("intro_sound", True))
                elif self.opt("glass", True) and self.window.stack.currentIndex() == self.window.home_index:
                    play_home(self.window, self.settings)

    def _busy_cards(self):
        cards = self.window.remote_page.cards.cards() + self.window.nearby_page.cards.cards()
        return [c for c in cards if c.running()]

    def _busy(self) -> bool:
        """Fut-e bármi, amit egy újraindítás megszakítana (átvitel vagy letöltés)."""
        return bool(self.downloads.active() or self._other_work_active())

    def _other_work_active(self) -> bool:
        return bool(self._busy_cards() or self._file_ops_busy() or self._unsaved_text() or self.interpreting
                    or getattr(self.window, "vpn_process", None))

    def _unsaved_text(self) -> str:
        """A fájlkezelő előnézetében módosított, még nem mentett fájl neve."""
        preview = getattr(self.window.files_page, "preview", None)
        return preview.unsaved() if preview is not None else ""

    def _file_ops_busy(self) -> bool:
        """Fut vagy sorban áll-e másolás a fájlkezelőben vagy az FTP / NAS oldalon, vagy dolgozik-e a médiaeszköztár."""
        if self.media.busy:
            return True
        return any(page.ops.busy or page.ops.queued for page in (self.window.files_page, built_page(self.window, "ftp_page")) if page is not None)

    # --- világos / sötét mód
    def _system_scheme(self):
        """Sötét-e a rendszer témája; None, ha a Qt nem tudja megmondani."""
        hints = self.app.styleHints()
        scheme = hints.colorScheme() if hasattr(hints, "colorScheme") else None
        return {Qt.ColorScheme.Dark: True, Qt.ColorScheme.Light: False}.get(scheme) if scheme is not None else None

    def system_is_dark(self) -> bool:
        known = self._system_scheme()
        return known if known is not None else self.app.palette().window().color().lightness() < 128

    # Az egész program átöltöztetése több másodperc, ezért csak akkor fut, ha ezek közül változott valami.
    LOOK_GROUPS = ("look/", "glass/", "extra/", "ui/")
    # Ezeket csak az effektek olvassák, az öltözék nem függ tőlük.
    EFFECT_KEYS = ("glass/slide_", "glass/sand_", "glass/effect", "glass/speed", "glass/intro_choice", "glass/classic_intro",
                   "glass/profiles", "ui/motion")

    def _look_state(self):
        """Minden, amitől a program öltözéke függ. None: a rendszer témája csak a visszaöltöztetés után derülne ki."""
        if getattr(self, "_forced", False) and self._system_scheme() is None:
            return None
        values = ((key, self.settings.value(key)) for key in sorted(self.settings.allKeys())
                  if key.startswith(self.LOOK_GROUPS) and not key.startswith(self.EFFECT_KEYS))
        # a fájlból olvasott "true" és a most mentett True ugyanaz
        return (self.system_is_dark(), getattr(self, "desktop_area", None),
                tuple((key, str(value).lower() if isinstance(value, bool) else str(value)) for key, value in values))

    def _decide_dark(self) -> bool:
        mode = str(self.settings.value("look/mode", "system") or "system")
        sys_dark = self.system_is_dark() if not getattr(self, "_forced", False) else self._sys_dark
        self._sys_dark = sys_dark
        dark = sys_dark if mode == "system" else (mode == "dark")
        set_dark(dark)
        set_glass_shade(self.settings.value(GLASS_SHADE_KEY, GLASS_SHADE_DEFAULT))
        set_glass_clear(self.settings.value(GLASS_CLEAR_KEY, GLASS_CLEAR_DEFAULT))
        set_icon_style(self.settings.value(ICON_STYLE_KEY, DEFAULT_ICON_STYLE))
        _art.set_folder_color(self.settings.value(_art.FOLDER_KEY, _art.COLORS[0][1]))
        return dark

    def apply_look(self):
        """Rendszer szerint / Világos / Sötét. Ha a választás eltér a rendszer témájától,
        a Kapocs saját (Fusion) palettát kap; különben a rendszer (Breeze) marad.
        Ha a legutóbbi óta semmi nem változott, a stílus, a paletta és a stíluslap marad, csak az üveg frissül."""
        from PyQt6.QtGui import QPalette
        mode = str(self.settings.value("look/mode", "system") or "system")
        state = self._look_state()
        same = state is not None and state == getattr(self, "_look_now", None)
        if getattr(self, "_forced", False) and not same:            # előbb vissza a rendszer palettájára
            self.app.setStyle(self._orig_style)
            self.app.setPalette(QPalette())
            self._forced = False
        sys_dark = self._sys_dark if same else self.system_is_dark()
        self._sys_dark = sys_dark
        dark = sys_dark if mode == "system" else (mode == "dark")
        set_dark(dark)
        if dark != sys_dark and not same:
            self._forced = True
            self.app.setStyle("Fusion")
            self.app.setPalette(dark_palette() if dark else self.app.style().standardPalette())
        set_glass_shade(self.settings.value(GLASS_SHADE_KEY, GLASS_SHADE_DEFAULT))
        set_glass_clear(self.settings.value(GLASS_CLEAR_KEY, GLASS_CLEAR_DEFAULT))
        load_ink(self.settings)
        load_page_look(self.settings)
        set_icon_style(self.settings.value(ICON_STYLE_KEY, DEFAULT_ICON_STYLE))
        _art.set_folder_color(self.settings.value(_art.FOLDER_KEY, _art.COLORS[0][1]))
        from . import felulet
        felulet.load(self.settings)
        from .folyekony_uveg import install_controls
        install_controls(self.app)
        from .uveguzenet import install as install_messages
        install_messages()
        buttons = button_qss(dark)                       # türkiz gombok mindenhol
        if not same or self.app.styleSheet() != buttons:             # a Beállítások előnézete is átírhatta
            self.app.setStyleSheet(buttons)
        self._look_now = self._look_state()
        if hasattr(self, "window"):
            self.window.apply_glass()

    # --- jelszavas védelem
    def lock_enabled(self) -> bool:
        return bool(self.settings.value("lock/hash", ""))

    def lock(self):
        if not self.lock_enabled():
            return
        self.locked = True
        if hasattr(self, "phone_sync"):
            self.phone_sync.stop.set()
        if hasattr(self, "comfort"):
            self.comfort.clear()
        if hasattr(self, "shelf"):
            self.shelf.apply()                 # a fájlnevek zárolás alatt ne látszódjanak
            self.media.hide_all()
            self.notes.store()
            self.notes.apply()
        if hasattr(self, "extras"):
            self.extras.unshield()
            if self.extras.in_dialog:
                dialog = self.app.activeModalWidget()
                if isinstance(dialog, QDialog) and self.window.isAncestorOf(dialog):
                    dialog.reject()
        from PyQt6 import sip
        dialog = getattr(self, "manual_scan", None)
        if dialog is not None and not sip.isdeleted(dialog):
            dialog.hide()
        from . import fordito
        fordito.close_all()                    # a felismert és fordított szöveg se
        if self.interpreter is not None:
            self.interpreter.lock()
        security.event("Kapocs zárolva")
        self.window.set_locked(True)

    def unlock(self):
        security.event("Sikeres feloldás")
        self.idle.last = time.monotonic()
        self.locked = False
        self.window.set_locked(False)
        self.shelf.apply()
        self.notes.apply()
        comfort = getattr(self, "comfort", None)
        if getattr(comfort, "after_unlock", None):
            comfort.resume(comfort.after_unlock)
            comfort.after_unlock = None
        else:
            self.window.select(self.window.home_index if self.opt("start_home", True)
                               else int(self.settings.value("last", 0)))
        if not getattr(self, "_changes_shown", False):
            self._changes_shown = True
            QTimer.singleShot(500, self.show_changes_if_updated)
        pc, self.pending_cmd = getattr(self, "pending_cmd", None), None
        if getattr(self, "_intro_pending", False):
            self._intro_pending = False
            if not pc and self.window.isVisible():
                self._play_intro()
        if pc:
            QTimer.singleShot(300, lambda: self.handle_command(*pc))
        from .virusvizsgalat import ask_waiting
        QTimer.singleShot(400, lambda: ask_waiting(self))
        QTimer.singleShot(1200, self._until_exit(self.offer_update))
        pending, self.pending_texts = self.pending_texts, []
        for snd, txt in pending:                          # zárolás alatt érkezett üzenetek
            QTimer.singleShot(800, lambda snd=snd, txt=txt: self.on_ls_text(snd, txt))

    def _check_idle(self):
        minutes = int(self.settings.value("lock/idle", 10) or 0)
        if (minutes and not self.locked and self.lock_enabled()
                and time.monotonic() - self.idle.last > minutes * 60):
            self.lock()

    # --- önfrissítés
    def check_update_now(self, confirmed=False):
        if self.updater.busy or self.restart_pending:
            return False
        self.update_confirmed = confirmed
        self.update_offer = ""
        self.update_manual = True
        self.update_peek = False
        self.updater.check(install=True)
        return True

    def peek_update(self):
        """Csak megnézi, van-e új verzió (nem telepít); ha van, a Kapocs felajánlja, és a Kezdőlap is jelzi."""
        if not self.opt("auto_update", True):
            return
        if self.updater.busy or self.restart_pending:
            return
        self.update_peek = True
        self.updater.check(install=False)

    def on_update_result(self, state, version, msg):
        if state in ("installed", "error", "blocked"):
            security.event("Frissítés telepítve" if state == "installed" else "Frissítés sikertelen vagy elutasítva")
        from .frissites import version_tuple
        if state == "available" and version_tuple(version) <= version_tuple(APP_VERSION):
            state = "latest"
        manual, self.update_manual = self.update_manual, False
        peek, self.update_peek = self.update_peek, False
        home = self.window.home_page
        if state == "available":
            home.set_app_update(version)
            if peek and is_installed_copy():
                self.update_offer = version
                if not self.window.isVisible():     # a tálcán indult: a kérdés az ablak megnyitásakor jön
                    self._notify("Új Kapocs-verzió érhető el",
                                 f"Verzió: {version}. A frissítés a Kezdőlapról indítható.",
                                 self.app_icon, 7000, page=self.window.home_index)
                self.offer_update()
        elif state in ("latest", "installed"):
            home.set_app_update(None)
        if peek:
            return                                  # háttér-ellenőrzésnél nem nyitunk párbeszédablakot
        parent = self._dialog_parent()
        if state == "installed":
            self.restart_pending = True
            confirmed, self.update_confirmed = getattr(self, "update_confirmed", False), False
            if confirmed and not self._busy_cards():
                self._restart_now()                 # a Kezdőlapon már rábólintott
                return
            if manual and not self._busy_cards() and self.downloads.active():
                n = len(self.downloads.active())
                box = QMessageBox(parent)
                box.setWindowTitle(APP_NAME)
                box.setText(f"A Kapocs frissült ({version}), de {n} letöltés folyamatban van.\n\n"
                            "Újraindítás most? A letöltések utána ott folytatódnak, ahol abbamaradtak.")
                now = box.addButton("Újraindítás most", QMessageBox.ButtonRole.AcceptRole)
                box.addButton("Ha végeztek a letöltések", QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() == now:
                    self._restart_now()
                    return
            self._notify("Kapocs frissítve", f"Új verzió: {version} – a Kapocs újraindul, "
                         "amint nincs folyamatban átvitel vagy letöltés.", self.app_icon, 6000)
            self._restart_if_idle()
        elif state == "available":
            if manual:
                QMessageBox.information(parent, APP_NAME,
                                        f"Új verzió érhető el: {version}\n\nEz a példány nem a "
                                        "telepített (inditas.py-val fut), ezért nem frissül magától. "
                                        "Frissítéshez futtasd: bash install.sh")
        elif state in ("waiting", "blocked"):
            if state == "blocked" and self.settings.value("update/blocked") != version:
                self.settings.setValue("update/blocked", version)          # csak egyszer szól
                self._notify("Frissítés kihagyva", f"{version}: {msg}", self.app_icon, 8000)
            if manual:
                QMessageBox.information(parent, APP_NAME, f"Új verzió: {version}\n\n{msg}")
        elif manual:
            text = (f"A Kapocs naprakész ({APP_VERSION})." if state == "latest"
                    else f"A frissítés nem sikerült: {msg}")
            QMessageBox.information(parent, APP_NAME, text)

    def offer_update(self):
        """Rákérdez az induláskor talált új verzió telepítésére, indulásonként egyszer. Zárolva és elrejtett
        ablaknál nem zavar: a feloldás és az ablak megnyitása újra meghívja."""
        if not self.update_offer or self.quitting or self.locked or not self.window.isVisible():
            return
        if self.app.activeModalWidget() is not None or self.app.activePopupWidget() is not None:
            QTimer.singleShot(3000, self._until_exit(self.offer_update))      # előbb a nyitott kérdés vagy menü
            return
        self.update_offer = ""
        self.window.home_page.install_app_update()

    def show_changes_if_updated(self):
        """Frissítés utáni első megnyitáskor: „Mi változott?”"""
        last = str(self.settings.value("app/last_version", "") or "")
        if last == APP_VERSION:
            return
        if (is_installed_copy() or os.path.abspath(__file__).startswith("/usr/lib/kapocs/")) and os.path.isfile("/usr/bin/pacman") and not self.locked:
            from .fuggosegek import offer
            offer(self._dialog_parent(), automatic=True)
        self.settings.setValue("app/last_version", APP_VERSION)
        news = changes_since(last) if last else []
        if not news:
            return
        html = "".join(f"<h3 style='margin-bottom:2px'>{v}</h3><ul style='margin-top:2px'>"
                       + "".join(f"<li>{x}</li>" for x in items) + "</ul>" for v, items in news)
        box = QMessageBox(self._dialog_parent())
        box.setWindowTitle(f"Mi változott? – {APP_NAME} {APP_VERSION}")
        box.setIconPixmap(self.app_icon.pixmap(56, 56))
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(f"<b>A Kapocs frissült: {last} → {APP_VERSION}</b>{html}")
        box.exec()

    def _restart_if_idle(self):
        """Csak akkor indul újra, ha épp nincs fájlátvitel vagy letöltés; különben percenként
        újrapróbálja."""
        if self._busy():
            QTimer.singleShot(60000, self._restart_if_idle)
            return
        self._restart_now()

    def restart_after_settings(self):
        """Újraindítás egy olyan beállítás miatt, amely csak induláskor érvényesül."""
        self.restart_pending = True
        if self._busy():
            self._notify("A Kapocs később indul újra", "Amint véget ér a folyamatban lévő átvitel vagy letöltés.",
                         self.app_icon, 6000)
        self._restart_if_idle()

    def desktop_possible(self) -> bool:
        return bool(self.desktop_area) or _desktop_possible(self.app)

    def request_restart(self, *, language=None):
        if self.locked or self.quitting:
            return
        warned = bool(self.downloads.active())
        warning = ("Aktív vagy várakozó letöltések vannak. Biztosan újraindítod a Kapocsot?\n"
                   "A Kapocs menti a letöltések állapotát. A folytatható letöltések újraindítás után "
                   "folytatódnak, másokat esetleg újra kell indítanod.")
        if self._unsaved_text():
            self._notify("A Kapocs most nem indítható újra",
                         f"Előbb mentsd vagy vesd el az előnézetben módosított szöveget: {self._unsaved_text()}",
                         self.app_icon, 6000)
            return
        note = "A beállításaid megmaradnak. A megnyitott weboldalakon a nem mentett adatok elveszhetnek."
        question = warning if warned else "Újraindítod a Kapocs alkalmazást?"
        if not confirm(self._dialog_parent(), question + "\n" + note):
            return
        if self.locked or self.quitting:
            return
        # A megerősítő ablak közben is indulhat letöltés.
        if not warned and self.downloads.active():
            if not confirm(self._dialog_parent(), warning):
                return
            warned = True
        if self.locked or self.quitting:
            return
        from PyQt6 import sip
        scan = getattr(self, "manual_scan", None)
        scanning = scan is not None and not sip.isdeleted(scan) and scan.running
        busy = self._other_work_active() if warned else self._busy()
        if scanning or self.updater.busy or self.restart_pending or busy:
            self._notify("A Kapocs most nem indítható újra",
                         "Folyamatban lévő művelet vagy nyitott VPN-ablak miatt próbáld meg később.",
                         self.app_icon, 6000)
            return
        from .nyelv import KEY, LANGUAGES
        if language in LANGUAGES:
            self.settings.setValue(KEY, language)
        self.settings.sync()
        self._restart_now(manual=True)

    def _restart_now(self, *, manual=False):
        self.restart_pending = False
        if self.opt("restore_session", True) and not self.locked:
            self.comfort.remember()
        # A torrentek mentése tovább tarthat az indító két másodperces késleltetésénél.
        if manual:
            self._manual_restart = (True, self.mode_changed)
        else:
            restart_app(show=self.window.isVisible(), drop_mode=self.mode_changed, manual=False)
        self.quitting = True
        if not self.desktop_area:
            self.window.settings.setValue("geometry", self.window.saveGeometry())
        self.app.quit()

    def rollback_update(self):
        err = rollback()
        if err:
            QMessageBox.warning(self._dialog_parent(), APP_NAME, err)
            return
        QMessageBox.information(self._dialog_parent(), APP_NAME,
                                "Visszaállítva. A Kapocs újraindul.")
        self._restart_if_idle()

    def quit(self):
        if self.quitting or (self.updater.busy and self.update_manual):
            return
        if getattr(self.window, "vpn_process", None) and not confirm(
                self._dialog_parent(), "A VPN-ablak is bezárul, és az ott futó letöltések megszakadnak. Kilépsz?"):
            return
        if (self._busy_cards() or self._file_ops_busy()) and not confirm(
                self._dialog_parent(),
                "Fájlátvitel vagy másolás van folyamatban. Kilépéskor megszakad.\nBiztosan kilépsz?"):
            return
        if self._unsaved_text() and not self.window.files_page.preview.may_leave():
            return
        self._finish_quit()

    def _finish_quit(self):
        self.quitting = True
        if not self.desktop_area:
            self.window.settings.setValue("geometry", self.window.saveGeometry())
        self.app.quit()

    def _until_exit(self, slot):
        """Más szál jelzéséhez: ami a kilépés közben érkezik, az már ne nyúljon a törölt ablakhoz."""
        return lambda *args: None if self.closing else slot(*args)

    def shutdown(self):
        """Az oldalakat a profilok előtt kell törölni, különben a QtWebEngine figyelmeztet."""
        self.closing = True
        self.phone_sync.stop.set()
        if hasattr(self, "profile_timer"):
            self.profile_timer.stop()
            self.settings.remove("session/checkpoint")
        self.saver.shutdown()
        self.window.home_page.minis.shutdown()
        self.shelf.shutdown()
        self.shared_list.shutdown()
        self.notes.shutdown()
        self.media.shutdown()
        if self.interpreter is not None:
            self.interpreter.shutdown()        # az eredeti hang visszaáll
        self.comfort.timer.stop()
        self.comfort.clear()
        QApplication.clipboard().dataChanged.disconnect(self.comfort.capture)
        self.app.removeEventFilter(self.window)
        if self.tray is not None:
            self.tray.hide()
        vpn = getattr(self.window, "vpn_process", None)
        if vpn is not None:
            vpn.terminate()
            vpn.waitForFinished(1500)
        phone = built_page(self.window, "phone_page")
        if phone is not None:
            phone.screen_card.stop(wait=True)      # a felvétel is rendben lezárul
        self.downloads.shutdown()             # a félbemaradt letöltések a következő induláskor folytatódnak
        self.web.stop()
        self.window.remote_page.chat.stop()
        for card in self.window.remote_page.cards.cards() + self.window.nearby_page.cards.cards():
            card.abort()
        if self.ls_core is not None:
            self.ls_core.stop()
            self.ls_core = None
        updates = [self.window.home_page.updates_window] if self.window.home_page.updates_window else []
        from . import fordito
        fordito.close_all()
        for obj in updates + list(self.popups) + [self.window] + list(self.pending) + list(self.pages):
            if not sip.isdeleted(obj):
                sip.delete(obj)
        self.app.processEvents()
        for svc in self.services:
            if svc.profile is not None and not sip.isdeleted(svc.profile):
                sip.delete(svc.profile)
        from .fajltarhely import shutdown_session
        shutdown_session()                    # a fájltárhely-ablakok, aztán a profiljuk
        from .kezdolap_web import shutdown_profiles
        shutdown_profiles()


def parse_command(data: bytes):
    """A futó példánynak küldött üzenet: régi „show”, vagy JSON {"cmd": …, "paths": […]}."""
    try:
        obj = json.loads(bytes(data).decode("utf-8"))
        if isinstance(obj, dict) and isinstance(obj.get("cmd"), str):
            paths = [str(p) for p in (obj.get("paths") or []) if isinstance(p, str)]
            return obj["cmd"], paths
    except (ValueError, UnicodeDecodeError):
        pass
    return "show", []


def command_from_argv(argv):
    """--send-nearby / --send-remote fájlokkal (a Dolphin jobb klikkes menüjéből);
    --kepernyokep / --kepernyokep-terulet: képernyőkép a telefonra (gyorsbillentyűhöz);
    --kepernyoszoveg: szöveg felismerése a képernyő kijelölt részéről; --tolmacs: az Élő tolmács, videófájllal együtt azt játssza le;
    --polc: a Kapocs polc nyitása vagy zárása, fájlokkal együtt azok a polcra kerülnek; --kereses: a kereső;
    --jegyzet: új lebegő jegyzet, fájlokkal együtt azokhoz kapcsolva."""
    if "--jegyzet" in argv:
        paths = [os.path.abspath(a) for a in argv if not a.startswith("--")]
        return "note", [p for p in paths if os.path.lexists(p)]
    if "--kereses" in argv:
        return "search", []
    if "--polc" in argv:
        paths = [os.path.abspath(a) for a in argv[argv.index("--polc") + 1:] if not a.startswith("--")]
        return "shelf", [p for p in paths if os.path.lexists(p)]
    if "--kepernyokep-terulet" in argv:
        return "screenshot-region", []
    if "--kepernyokep" in argv:
        return "screenshot", []
    if "--kepernyoszoveg" in argv:
        return "read-screen", []
    if "--tolmacs" in argv:
        paths = [os.path.abspath(a) for a in argv[argv.index("--tolmacs") + 1:] if not a.startswith("--")]
        return "interpreter", [p for p in paths[:1] if os.path.isfile(p)]
    torrents = [a if is_magnet(a) else os.path.abspath(a) for a in argv
                if is_magnet(a) or (a.lower().endswith(".torrent") and os.path.isfile(a))]
    if torrents:                                   # magnet link a böngészőből, .torrent a fájlkezelőből
        return "torrent", torrents
    for flag, cmd in (("--send-nearby", "send-nearby"), ("--send-remote", "send-remote")):
        if flag in argv:
            paths = [os.path.abspath(a) for a in argv[argv.index(flag) + 1:] if not a.startswith("--")]
            return cmd, [p for p in paths if os.path.exists(p)]
    return "show", []


ERROR_LOG = os.path.join(DATA_DIR, "hibanaplo.txt")


def install_error_handlers(log_path: str = ERROR_LOG):
    """A PyQt6 egy kezeletlen Python-hibánál (pl. egy gombnyomás közben) azonnal leállítja a programot.
    Helyette: a hiba a naplóba kerül (DATA_DIR/hibanaplo.txt), és egy ablak szól róla – a Kapocs fut
    tovább. Ha mégis összeomlik (pl. a Qt-ban), a faulthandler a naplóba írja, hol tartott."""
    import faulthandler
    import traceback
    from . import fagyasor
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        fh = open(log_path, "a", encoding="utf-8")            # nyitva marad: a faulthandler ide ír
        faulthandler.enable(file=fh, all_threads=True)
    except OSError:
        fh = None

    def hook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        if fh is not None:
            try:
                fh.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} – Kapocs {APP_VERSION}\n{text}")
                fh.flush()
            except OSError:
                pass
            fagyasor.trim(log_path)
        sys.__stderr__.write(text)
        if issubclass(etype, KeyboardInterrupt):
            return
        app = QApplication.instance()
        if app is not None and app.thread() == QThread.currentThread() and not getattr(hook, "showing", False):
            hook.showing = True
            # Rajzolás közben megnyitott ablaktól a Qt összeomlana, ezért az üzenet csak a mostani esemény után jön.
            QTimer.singleShot(0, lambda: report(f"{etype.__name__}: {value}", text))

    def report(summary, text):
        try:
            box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME,
                              f"Hiba történt, de a Kapocs fut tovább.\n\n{summary}\n\n"
                              f"A részletek: {short_path(log_path)}")
            box.setDetailedText(text)
            box.exec()
        finally:
            hook.showing = False
    sys.excepthook = hook
    return hook


def _desktop_possible(app) -> bool:
    return app.platformName().startswith("wayland") and "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


def main():
    from .desktop import choose_area, desktop_arguments

    force_window = "--window" in sys.argv[1:]
    try:
        desktop_area, argv = desktop_arguments(sys.argv[1:])
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    install_error_handlers()
    app = QApplication([sys.argv[0], *argv])
    from . import nyelv
    nyelv.install(app, QSettings(APP_ID, APP_ID))
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    cmd, paths = command_from_argv(argv)
    mode = str(QSettings(APP_ID, APP_ID).value(RUN_MODE_KEY, "") or "")
    desktop_area, explicit_desktop = choose_area(desktop_area, force_window, mode, _desktop_possible(app), cmd)

    # Csak egy példány fusson: ha már fut, annak adjuk át a feladatot
    from . import helyi_kapcsolat
    try:
        if helyi_kapcsolat.send(json.dumps({"cmd": cmd, "paths": paths}).encode()):
            if explicit_desktop and cmd == "show":
                print("A Kapocs már fut. Váltáshoz lépj ki belőle a tálcaikon menüjében.", file=sys.stderr)
                return 1
            return 0
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1

    from PyQt6.QtCore import QLockFile
    instance_lock = QLockFile(str(helyi_kapcsolat.directory() / "instance.lock"))
    instance_lock.setStaleLockTime(0)
    if not instance_lock.tryLock():
        print("A Kapocs már indul vagy fut.", file=sys.stderr)
        return 1
    from .inditasvedelem import StartupGuard, OPTION, RETRY, PENDING
    settings = QSettings(APP_ID, APP_ID)
    retry = os.environ.pop(RETRY, "") == "1"
    startup = None
    if not settings.value(OPTION, True, type=bool):
        settings.remove(PENDING)
    elif cmd == "show":
        # A védett mód csak erre az indításra szól, ne öröklődjön egy későbbi frissítésre.
        command = restart_command(True, sys.argv[:1] if sys.argv[0] != "-c" else [])
        startup = StartupGuard(settings, command, retry)
        if startup.safe:
            desktop_area = None
        if "--hidden" not in argv:
            startup.begin()
        app.aboutToQuit.connect(startup.closing)
    from . import elokeszites, fagyasor
    guard = fagyasor.start(ERROR_LOG, str(QSettings(APP_ID, APP_ID).value("app/last_version", "") or ""))
    look_up_clouds()
    elokeszites.start("gpu", GpuMeter)                  # külső programok: addig fussanak, amíg a többi töltődik
    if settings.value("opt/glass", True, type=bool) and settings.value("glass/mode", "theme") == "wallpaper":
        elokeszites.start("hatterkep", kde_wallpaper)
    desktop_runtime = desktop_attach = None
    desktop_error = ""
    if desktop_area:
        if not app.platformName().startswith("wayland"):
            print("Az asztali módhoz KDE Plasma Wayland munkamenet szükséges.", file=sys.stderr)
            return 1
        from .desktop import apply_desktop_widgets, build_desktop_layer, runtime_directory

        desktop_runtime = runtime_directory()
        try:
            desktop_attach = build_desktop_layer(desktop_runtime)
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"Az asztali réteg nem indítható. Ellenőrizd a telepítő --desktop opcióját. ({error})",
                  file=sys.stderr)
            if mode != "desktop":
                return 1
            desktop_area, desktop_error = None, str(error)      # a Beállításokban választotta: ablakban azért elindul
        else:
            apply_desktop_widgets(desktop_area)

    ctrl = Controller(app, desktop_area, desktop_runtime, desktop_attach)
    ctrl.startup_guard = startup
    if startup is not None and startup.safe:
        QTimer.singleShot(2000, lambda: ctrl.notify("Kapocs – indításvédelem",
                          "A Kapocs most saját ablakban, indítási animáció nélkül fut. A beállításaid megmaradtak."))
    if guard is not None:
        guard.window = ctrl.window

    if desktop_error:
        QTimer.singleShot(1500, lambda: QMessageBox.warning(
            ctrl._dialog_parent(), APP_NAME, "A háttérként futó mód nem indítható, ezért a Kapocs most ablakban nyílt meg."
            f"\nEllenőrizd a telepítő --desktop opcióját.\n\n{desktop_error}"))

    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)

    def dispatch(data):
        dl = parse_download_command(data)
        if dl is not None:
            ctrl.handle_download(dl)          # a Firefox-bővítménytől (kapocs/firefox_host.py)
        else:
            ctrl.handle_command(*parse_command(data or b"show"))
    helyi_kapcsolat.listen(server, dispatch, lambda: security.event("Helyi kérés elutasítva"))

    if cmd != "show":
        QTimer.singleShot(300, lambda: ctrl.handle_command(cmd, paths))
    elif "--hidden" not in argv or ctrl.tray is None:
        ctrl.show_window()
    ctrl.comfort.restore(cmd == "show")
    from . import profil
    profil.start(ctrl)

    code = app.exec()
    if guard is not None:
        guard.stop()                      # a leállás tovább is tarthat, az nem fagyás
    ctrl.shutdown()
    if startup is not None and startup.retry_on_exit:
        startup.finish(retry=True)
    pending = getattr(ctrl, "_manual_restart", None)
    if pending:
        restart_app(show=pending[0], drop_mode=pending[1], manual=True)
    return code
