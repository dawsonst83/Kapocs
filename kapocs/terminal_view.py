"""A helyi pszeudoterminál megjelenítése az alkalmazás saját oldalán."""
from pathlib import Path

from PyQt6.QtCore import QEvent, QTimer, Qt, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QWidget

from .terminal_pty import TerminalSession


class _TerminalPage(QWebEnginePage):
    def __init__(self, source, parent):
        super().__init__(parent)
        self.source = source

    def acceptNavigationRequest(self, url, kind, is_main_frame):
        return is_main_frame and url == self.source


class _TerminalBridge(TerminalSession):
    frontend_ready = pyqtSignal()
    reset_view = pyqtSignal()
    paste = pyqtSignal(str)

    @pyqtSlot(int, int)
    def ready(self, cols, rows):
        self.resize(cols, rows)
        self.frontend_ready.emit()

    @pyqtSlot(str)
    def copy(self, text):
        if text:
            QApplication.clipboard().setText(text)

    @pyqtSlot()
    def request_paste(self):
        if self.running:
            self.paste.emit(QApplication.clipboard().text())


class EmbeddedTerminal(QWebEngineView):
    status_changed = pyqtSignal(str)
    activity_changed = pyqtSignal(bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.setMinimumHeight(190)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.pending_path = None
        self.frontend_ready = False
        self.loading = False
        self.bridge = _TerminalBridge(self)
        self.bridge.frontend_ready.connect(self._ready)
        self.bridge.finished.connect(self._finished)
        self.load_timeout = QTimer(self, singleShot=True, interval=7000)
        self.load_timeout.timeout.connect(self._frontend_failed)

        self.source = QUrl.fromLocalFile(str(Path(__file__).with_name("terminal_assets") / "index.html"))
        page = _TerminalPage(self.source, self)
        page.setBackgroundColor(QColor("#351329"))
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        channel = QWebChannel(page)
        channel.registerObject("session", self.bridge)
        page.setWebChannel(channel)
        self.setPage(page)
        self.loadFinished.connect(self._loaded)
        self.renderProcessTerminated.connect(self._frontend_failed)
        app = QApplication.instance()
        app.installEventFilter(self)
        app.aboutToQuit.connect(self.stop_session)

    def eventFilter(self, obj, event):
        if (self.bridge.running and event.type() == QEvent.Type.ShortcutOverride
                and isinstance(obj, QWidget) and (obj is self or self.isAncestorOf(obj))):
            event.accept()
            return True
        return super().eventFilter(obj, event)

    def start_session(self, path):
        if self.bridge.running:
            self.setFocus()
            return
        self.pending_path = path
        self.activity_changed.emit(True)
        if self.frontend_ready:
            self._start_shell()
        elif not self.loading:
            self.loading = True
            self.status_changed.emit("Terminál betöltése…")
            self.load_timeout.start()
            self.load(self.source)

    def stop_session(self):
        self.pending_path = None
        if self.loading:
            self.loading = False
            self.load_timeout.stop()
            self.stop()
            self._finished()
        else:
            self.bridge.stop()

    def _loaded(self, ok):
        if not ok and self.loading:
            self._frontend_failed()

    def _frontend_failed(self, *args):
        self.frontend_ready = False
        self.loading = False
        self.pending_path = None
        self.load_timeout.stop()
        self.bridge.stop()
        self.activity_changed.emit(False)
        self.status_changed.emit("A terminál felülete nem töltődött be.")

    def _ready(self):
        if not self.loading:
            return
        self.loading = False
        self.frontend_ready = True
        self.load_timeout.stop()
        self._start_shell()

    def _start_shell(self):
        path, self.pending_path = self.pending_path, None
        if path is None:
            return
        self.bridge.reset_view.emit()
        try:
            self.bridge.start(path)
        except OSError as error:
            self.status_changed.emit(f"A terminál nem indult el: {error.strerror or error}")
            self.activity_changed.emit(False)
            return
        self.status_changed.emit("")
        self.setFocus()

    def _finished(self):
        self.status_changed.emit("A terminál bezárult.")
        self.activity_changed.emit(False)
