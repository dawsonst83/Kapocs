#!/usr/bin/env python3
"""
Kapocs – a Facebook Messenger saját ablakban, Linuxra.
Created by Pezo & Claude (Anthropic)

Csak hivatalos Arch/CachyOS csomagokat használ:
    sudo pacman -S --needed python-pyqt6 python-pyqt6-webengine

Tudja:
  - tartós bejelentkezés (saját, elkülönített böngészőprofil)
  - asztali értesítések; rákattintva a megfelelő csevegés nyílik meg
  - ikon az óra mellett (tálca) az összes olvasatlan üzenet számával;
    bezáráskor ide kerül, kilépés a tálcaikon menüjéből vagy Ctrl+Q
  - külső linkek a rendes böngésződben nyílnak meg
  - letöltések a Letöltések mappába
  - mikrofon/kamera hívásokhoz – csak a saját szolgáltatás oldalai kaphatják meg
  - Beállítások ablak (tálcaikon menü vagy Ctrl+,): automatikus indítás,
    bezárás viselkedése, értesítések, számláló, alapértelmezett nagyítás
  - billentyűk: Ctrl+R / F5 újratöltés, Ctrl +/-/0 nagyítás, F1 névjegy
Indítás a háttérben (pl. automatikus indításhoz):  kapocs --hidden
"""
import os
import re
import sys
from urllib.parse import urlparse, parse_qs

from PyQt6 import sip
from PyQt6.QtCore import Qt, QUrl, QSize, QSettings, QStandardPaths, QProcess
from PyQt6.QtGui import (QIcon, QPixmap, QPainter, QColor, QFont, QPolygon,
                         QDesktopServices, QKeySequence, QShortcut, QAction)
from PyQt6.QtCore import QPoint
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QMainWindow, QSystemTrayIcon, QMenu,
                             QWidget, QHBoxLayout, QVBoxLayout, QStackedWidget,
                             QToolButton, QButtonGroup, QFrame,
                             QMessageBox, QDialog, QDialogButtonBox, QCheckBox,
                             QGroupBox, QSpinBox, QLabel)
from PyQt6.QtWebEngineCore import (QWebEngineProfile, QWebEnginePage,
                                   QWebEngineSettings, QWebEngineDownloadRequest)
from PyQt6.QtWebEngineWidgets import QWebEngineView

try:  # Qt 6.8+
    from PyQt6.QtWebEngineCore import QWebEnginePermission
except ImportError:
    QWebEnginePermission = None

APP_ID = "kapocs"
APP_NAME = "Kapocs"
APP_VERSION = "1.0"
APP_AUTHORS = "Pezo & Claude (Anthropic)"
AUTOSTART_FILE = os.path.expanduser(f"~/.config/autostart/{APP_ID}.desktop")

# Szolgáltatások: a "domains" listán kívüli linkek a rendes böngészőben nyílnak meg,
# és csak ezek az oldalak kaphatnak értesítési / mikrofon / kamera engedélyt.
SERVICES = [
    dict(key="messenger", name="Messenger",
         url="https://www.facebook.com/messages/",
         domains=("facebook.com", "messenger.com"),
         color="#0a7cff"),
    # További szolgáltatás ide vehető fel ugyanígy; kettő vagy több esetén
    # automatikusan megjelenik a bal oldali váltósáv.
]

PERMISSION_NAMES = ("Notifications", "MediaAudioCapture", "MediaVideoCapture",
                    "MediaAudioVideoCapture", "DesktopVideoCapture",
                    "DesktopAudioVideoCapture")


# ---------------------------------------------------------------- segédfüggvények
def redirect_target(url: QUrl):
    """Átirányító linkekből (Facebook l.php, Google /url) kiveszi a valódi címet."""
    host = url.host().lower()
    query = parse_qs(urlparse(url.toString()).query)
    if host in ("l.facebook.com", "lm.facebook.com", "l.messenger.com"):
        key = "u"
    elif host in ("www.google.com", "google.com") and url.path() == "/url":
        key = "q" if "q" in query else "url"
    else:
        return None
    target = query.get(key)
    return QUrl(target[0]) if target else None


def open_external(url: QUrl):
    real = redirect_target(url) or url
    if real.scheme() in ("http", "https", "mailto"):
        QDesktopServices.openUrl(real)


def parse_unread(title: str) -> int:
    m = (re.search(r"\((\d+)\)", title or "")
         or re.search(r"(\d+)\s*(?:unread|olvasatlan)", title or "", re.I))
    return int(m.group(1)) if m else 0


def draw_service_icon(color: str) -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(2, 2, 60, 60)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(15, 18, 34, 22, 8, 8)
    p.drawPolygon(QPolygon([QPoint(22, 38), QPoint(32, 38), QPoint(20, 48)]))
    p.end()
    return QIcon(pm)


def badge_icon(base: QIcon, count: int) -> QIcon:
    if not count:
        return base
    pm = base.pixmap(64, 64)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#e41e3f"))
    p.drawEllipse(30, 0, 34, 34)
    p.setPen(QColor("white"))
    f = QFont()
    f.setBold(True)
    f.setPixelSize(20 if count < 10 else 15)
    p.setFont(f)
    p.drawText(30, 0, 34, 34, Qt.AlignmentFlag.AlignCenter,
               str(count) if count < 100 else "99+")
    p.end()
    return QIcon(pm)


def load_app_icon() -> QIcon:
    """A Kapocs saját ikonja: a program mellől vagy a telepített ikonok közül."""
    here = os.path.dirname(os.path.realpath(sys.argv[0]))
    for path in (os.path.join(here, f"{APP_ID}.png"),
                 os.path.expanduser(f"~/.local/share/icons/hicolor/256x256/apps/{APP_ID}.png")):
        if os.path.exists(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    for name in (APP_ID, "internet-chat"):
        icon = QIcon.fromTheme(name)
        if not icon.isNull():
            return icon
    return draw_service_icon("#0F766E")


# ---------------------------------------------------------------- szolgáltatás
class Service:
    def __init__(self, key, name, url, domains, color):
        self.key, self.name, self.url, self.domains = key, name, url, domains
        self.icon = draw_service_icon(color)
        self.count = 0
        self.profile = None
        self.view = None
        self.button = None

    def allowed(self, url: QUrl) -> bool:
        h = url.host().lower()
        return any(h == d or h.endswith("." + d) for d in self.domains)

    def is_external(self, url: QUrl) -> bool:
        return redirect_target(url) is not None or not self.allowed(url)


class Page(QWebEnginePage):
    def __init__(self, svc: Service, ctrl, parent=None):
        super().__init__(svc.profile, parent)
        self.svc, self.ctrl = svc, ctrl
        ctrl.pages.add(self)
        self.destroyed.connect(lambda _=None, p=self: ctrl.pages.discard(p))
        if QWebEnginePermission is not None and hasattr(self, "permissionRequested"):
            self.permissionRequested.connect(self._on_permission)
        else:
            self.featurePermissionRequested.connect(self._on_feature)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if (nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
                and self.svc.is_external(url)):
            open_external(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def createWindow(self, _type):
        return self.ctrl.new_popup_page(self.svc)

    def _on_permission(self, perm):
        T = QWebEnginePermission.PermissionType
        ok = {getattr(T, n) for n in PERMISSION_NAMES if hasattr(T, n)}
        if self.svc.allowed(perm.origin()) and perm.permissionType() in ok:
            perm.grant()
        else:
            perm.deny()

    def _on_feature(self, origin, feature):
        F = QWebEnginePage.Feature
        P = QWebEnginePage.PermissionPolicy
        ok = {getattr(F, n) for n in PERMISSION_NAMES if hasattr(F, n)}
        policy = (P.PermissionGrantedByUser
                  if self.svc.allowed(origin) and feature in ok
                  else P.PermissionDeniedByUser)
        self.setFeaturePermission(origin, feature, policy)


# ---------------------------------------------------------------- főablak
class MainWindow(QMainWindow):
    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self.settings = QSettings(APP_ID, APP_ID)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(ctrl.app_icon)

        central = QWidget(self)
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        side = QWidget(central)
        side.setFixedWidth(58)
        col = QVBoxLayout(side)
        col.setContentsMargins(7, 10, 7, 10)
        col.setSpacing(8)

        self.stack = QStackedWidget(central)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)

        for i, svc in enumerate(ctrl.services):
            btn = QToolButton(side)
            btn.setCheckable(True)
            btn.setAutoRaise(True)
            btn.setIcon(svc.icon)
            btn.setIconSize(QSize(32, 32))
            btn.setFixedSize(44, 44)
            btn.setToolTip(f"{svc.name}  (Ctrl+{i + 1})")
            self.group.addButton(btn, i)
            col.addWidget(btn)
            svc.button = btn

            view = QWebEngineView(self.stack)
            page = Page(svc, ctrl, view)
            view.setPage(page)
            page.titleChanged.connect(lambda t, s=svc: ctrl.on_title(s, t))
            view.setZoomFactor(float(self.settings.value(f"zoom/{svc.key}", ctrl.default_zoom())))
            view.load(QUrl(svc.url))
            svc.view = view
            self.stack.addWidget(view)
        col.addStretch(1)

        line = QFrame(central)
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)

        if len(ctrl.services) < 2:   # egy szolgáltatásnál nem kell váltósáv
            side.hide()
            line.hide()
        row.addWidget(side)
        row.addWidget(line)
        row.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.group.idClicked.connect(self.select)
        self.select(int(self.settings.value("last", 0)))

        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        else:
            self.resize(1150, 780)

        def sc(keys, fn):
            for k in keys:
                QShortcut(QKeySequence(k), self, activated=fn)
        sc(["Ctrl+R", "F5"], lambda: self.current().view.reload())
        sc(["Ctrl+Q"], ctrl.quit)
        sc(["F1"], ctrl.show_about)
        sc(["Ctrl+,"], ctrl.show_settings)
        sc(["Ctrl++", "Ctrl+="], lambda: self.zoom(0.1))
        sc(["Ctrl+-"], lambda: self.zoom(-0.1))
        sc(["Ctrl+0"], lambda: self.zoom(None))
        for i in range(len(ctrl.services)):
            sc([f"Ctrl+{i + 1}"], lambda i=i: self.select(i))

    def current(self) -> Service:
        return self.ctrl.services[self.stack.currentIndex()]

    def select(self, index: int):
        if not 0 <= index < len(self.ctrl.services):
            index = 0
        self.stack.setCurrentIndex(index)
        self.ctrl.services[index].button.setChecked(True)
        self.ctrl.services[index].view.setFocus()
        self.settings.setValue("last", index)

    def zoom(self, delta):
        svc = self.current()
        z = (self.ctrl.default_zoom() if delta is None
             else min(3.0, max(0.3, svc.view.zoomFactor() + delta)))
        svc.view.setZoomFactor(z)
        self.settings.setValue(f"zoom/{svc.key}", z)

    def closeEvent(self, event):
        self.settings.setValue("geometry", self.saveGeometry())
        if (self.ctrl.tray is not None and not self.ctrl.quitting
                and self.ctrl.opt("close_to_tray", True)):
            event.ignore()
            self.hide()
        else:
            event.accept()
            self.ctrl.quit()


# ---------------------------------------------------------------- beállítások
class SettingsDialog(QDialog):
    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.setWindowTitle(f"Beállítások – {APP_NAME}")
        self.setWindowIcon(ctrl.app_icon)
        lay = QVBoxLayout(self)
        has_tray = ctrl.tray is not None
        no_tray_tip = "A rendszeren nem érhető el tálca (óra melletti ikonok)."

        box = QGroupBox("Indítás")
        v = QVBoxLayout(box)
        self.autostart = QCheckBox("Induljon el bejelentkezéskor")
        self.hidden = QCheckBox("Ilyenkor ablak nélkül, csak a tálcán induljon")
        self.autostart.setChecked(os.path.exists(AUTOSTART_FILE))
        self.hidden.setChecked(ctrl.opt("start_hidden", True))
        self.autostart.toggled.connect(lambda on: self.hidden.setEnabled(on and has_tray))
        self.hidden.setEnabled(self.autostart.isChecked() and has_tray)
        v.addWidget(self.autostart)
        v.addWidget(self.hidden)
        lay.addWidget(box)

        box = QGroupBox("Ablak")
        v = QVBoxLayout(box)
        self.close_to_tray = QCheckBox("A bezárás gomb a tálcára tegye (ne lépjen ki)")
        self.close_to_tray.setChecked(ctrl.opt("close_to_tray", True))
        self.close_to_tray.setEnabled(has_tray)
        if not has_tray:
            self.close_to_tray.setToolTip(no_tray_tip)
        v.addWidget(self.close_to_tray)
        row = QHBoxLayout()
        row.addWidget(QLabel("Alapértelmezett nagyítás:"))
        self.zoom = QSpinBox()
        self.zoom.setRange(30, 300)
        self.zoom.setSingleStep(10)
        self.zoom.setSuffix(" %")
        self.zoom.setValue(round(ctrl.default_zoom() * 100))
        row.addWidget(self.zoom)
        row.addStretch(1)
        v.addLayout(row)
        lay.addWidget(box)

        box = QGroupBox("Értesítések")
        v = QVBoxLayout(box)
        self.notify = QCheckBox("Asztali értesítés új üzenetnél")
        self.preview = QCheckBox("Látszódjon a feladó és az üzenet szövege")
        self.badge = QCheckBox("Olvasatlan üzenetek száma a tálcaikonon")
        self.notify.setChecked(ctrl.opt("notifications", True))
        self.preview.setChecked(ctrl.opt("notif_preview", True))
        self.badge.setChecked(ctrl.opt("badge", True))
        self.notify.toggled.connect(self.preview.setEnabled)
        self.preview.setEnabled(self.notify.isChecked())
        self.badge.setEnabled(has_tray)
        for w in (self.notify, self.preview, self.badge):
            v.addWidget(w)
        lay.addWidget(box)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Mentés")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def save(self):
        st = self.ctrl.settings
        st.setValue("opt/start_hidden", self.hidden.isChecked())
        st.setValue("opt/close_to_tray", self.close_to_tray.isChecked())
        st.setValue("opt/notifications", self.notify.isChecked())
        st.setValue("opt/notif_preview", self.preview.isChecked())
        st.setValue("opt/badge", self.badge.isChecked())
        old_zoom = self.ctrl.default_zoom()
        new_zoom = self.zoom.value() / 100
        st.setValue("opt/default_zoom", new_zoom)
        if abs(new_zoom - old_zoom) > 0.001:
            for svc in self.ctrl.services:
                svc.view.setZoomFactor(new_zoom)
                st.setValue(f"zoom/{svc.key}", new_zoom)
        self.ctrl.set_autostart(self.autostart.isChecked(), self.hidden.isChecked())


# ---------------------------------------------------------------- vezérlő
class Controller:
    def __init__(self, app: QApplication):
        self.app = app
        self.quitting = False
        self.pages, self.pending, self.popups = set(), set(), set()
        self.last_notification = None
        self.settings = QSettings(APP_ID, APP_ID)
        self.services = [Service(**d) for d in SERVICES]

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

        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.app_icon)
            self.tray.setToolTip(APP_NAME)
            menu = QMenu()
            act = QAction("Megnyitás", menu)
            act.triggered.connect(self.show_window)
            menu.addAction(act)
            if len(self.services) > 1:
                menu.addSeparator()
                for i, svc in enumerate(self.services):
                    a = QAction(svc.icon, svc.name, menu)
                    a.triggered.connect(lambda _=False, i=i: self.show_window(i))
                    menu.addAction(a)
            menu.addSeparator()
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
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self.on_tray_activated)
            self.tray.messageClicked.connect(self.on_message_clicked)
            self.tray.show()

        self.window = MainWindow(self)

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
        if self.opt("notif_preview", True):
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

    # --- letöltések
    def on_download(self, dl: QWebEngineDownloadRequest):
        dl.setDownloadDirectory(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation))
        dl.accept()

        def done():
            if dl.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
                self._notify("Letöltés kész", dl.downloadFileName(), self.app_icon, 4000)
        dl.isFinishedChanged.connect(done)

    # --- új ablakot kérő linkek és hívásablakok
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

    def show_settings(self):
        parent = self.window if self.window.isVisible() else None
        dlg = SettingsDialog(self, parent)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                dlg.save()
            except OSError as e:
                QMessageBox.warning(parent, APP_NAME,
                                    f"Nem sikerült menteni az automatikus indítást:\n{e}")
            self.refresh_counts()

    # --- névjegy
    def show_about(self):
        names = ", ".join(s.name for s in self.services)
        QMessageBox.about(
            self.window if self.window.isVisible() else None,
            f"Névjegy – {APP_NAME}",
            f"<h3>{APP_NAME} {APP_VERSION}</h3>"
            f"<p>{names} saját ablakban.</p>"
            f"<p><b>Created by {APP_AUTHORS}</b></p>")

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

    def quit(self):
        if self.quitting:
            return
        self.quitting = True
        self.window.settings.setValue("geometry", self.window.saveGeometry())
        self.app.quit()

    def shutdown(self):
        """Az oldalakat a profilok előtt kell törölni, különben a QtWebEngine figyelmeztet."""
        if self.tray is not None:
            self.tray.hide()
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


if __name__ == "__main__":
    sys.exit(main())
