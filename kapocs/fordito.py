"""Szöveg fordítása a Google Fordító hivatalos oldalával, külön kis ablakban.

Magától soha nem küld el semmit: csak a kijelölt (vagy a képernyőről felismert) szöveget, és csak kattintásra.
Az oldal a webkártyák böngészőprofilját használja, így a sütikre egyszer kell válaszolni.
Kikapcsolható: Beállítások → Általános → Fordítás.
"""
import re
from urllib.parse import urlencode

from PyQt6 import sip
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWebEngineCore import QWebEngineLoadingInfo, QWebEnginePage, QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QComboBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from . import nyelv
from .nyelv import tr
from .uvegkerdes import MARGINS, GlassDialog

OPTION = "translate"
TARGET_KEY = "translate/target"
PAGE = "https://translate.google.com/"
HOSTS = re.compile(r"(translate|consent|accounts)\.google\.(com|[a-z]{2,3}|com?\.[a-z]{2})")
LIMIT = 4000                                         # ennél hosszabb webcímet a Google már visszautasíthat
TARGETS = (("hu", "Magyar"), ("en", "Angol"), ("de", "Német"))


def enabled(settings) -> bool:
    return settings.value("opt/" + OPTION, True, type=bool)


def address(text, target) -> tuple:
    """(webcím, hány karakter fért bele). A túl hosszú szövegnek az eleje megy, lehetőleg szóhatárig."""
    def link(part):
        return PAGE + "?" + urlencode({"sl": "auto", "tl": target, "hl": nyelv.language, "op": "translate", "text": part})
    if len(link(text)) <= LIMIT:
        return link(text), len(text)
    low, high = 0, min(len(text), LIMIT)
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if len(link(text[:middle])) <= LIMIT else (low, middle - 1)
    word = max(text.rfind(" ", 0, low + 1), text.rfind("\n", 0, low + 1))
    size = word if word > low // 2 else low
    return link(text[:size]), size


def own_address(url) -> bool:
    """A fordító, a sütikérdés és a bejelentkezés maradhat az ablakban, minden más hivatkozás a böngészőbe való."""
    return url.scheme() in ("about", "data", "blob") or url.scheme() == "https" and bool(HOSTS.fullmatch(url.host()))


class TranslatePage(QWebEnginePage):
    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if is_main_frame and not own_address(url):
            if url.scheme() in ("http", "https"):
                QDesktopServices.openUrl(QUrl(url))
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def createWindow(self, _type):
        """Új lapot kérő hivatkozás: egy láthatatlan oldal fogja fel a címét, és adja tovább."""
        page = TranslatePage(self.profile(), self)
        page.urlChanged.connect(lambda url: self._handed(page, url))
        return page

    def _handed(self, page, url):
        if url.scheme() == "https":                          # a saját címek ugyanitt nyílnak meg
            self.setUrl(QUrl(url))
        page.deleteLater()


class TextDialog(GlassDialog):
    """Egy szöveg, fordításkor a helyén a Google Fordító oldala. A Kapocs közben használható marad."""

    def __init__(self, parent, settings, text, title, note=""):
        super().__init__(parent, bare=True)
        self.settings, self.view = settings, None
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowTitle(tr(title))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*MARGINS)
        lay.setSpacing(10)
        self.head = QLabel(title)
        self.head.setObjectName("glassTitle")
        lay.addWidget(self.head)
        self.source = QPlainTextEdit(text)
        self.source.setProperty("keepColor", True)
        self.source.setTabChangesFocus(True)
        lay.addWidget(self.source, 1)
        self.state = QLabel(note)
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.state.setWordWrap(True)
        self.state.setVisible(bool(note))
        lay.addWidget(self.state)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.target = QComboBox()
        for code, name in TARGETS:
            self.target.addItem(tr(name), code)
        wanted = str(settings.value(TARGET_KEY, nyelv.language) or nyelv.language)
        self.target.setCurrentIndex(max(0, self.target.findData(wanted)))
        self.target.setToolTip("Erre a nyelvre fordítson")
        self.target.activated.connect(self._target_chosen)
        self.go = self._button({"en": "Translate", "de": "Übersetzen"}.get(nyelv.language, "Fordítás"), self.translate)
        self.copy = self._button("Másolás", self.copy_text)
        self.page = self._button("Megnyitás a böngészőben", self.open_page)
        self.page.hide()
        self.shut = self._button("Bezárás", self.close)
        for part in (self.target, self.go, self.copy, self.page):
            row.addWidget(part)
        row.addStretch(1)
        row.addWidget(self.shut)
        lay.addLayout(row)
        self.own_look(self.go, self.copy, self.page, self.shut)
        self.shade(self.head, self.state)
        if not enabled(settings):
            self.target.hide()
            self.go.hide()
        self.resize(560, 300)

    @staticmethod
    def _button(text, action):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: action())
        return button

    def _say(self, text):
        self.state.setText(tr(text))
        self.state.setVisible(bool(text))

    def _target_chosen(self):
        self.settings.setValue(TARGET_KEY, self.target.currentData())
        if self.view is not None:                            # már fordított: az új nyelven is
            self.translate()

    def _build_view(self):
        from .kezdolap_web import web_profile
        self.view = QWebEngineView(self)
        page = TranslatePage(web_profile(), self.view)       # a nézeté: vele együtt, a profil előtt szűnik meg
        page.loadingChanged.connect(self._loading)
        # e nélkül az oldal másolás gombja nem írhatna a vágólapra (olvasni ezzel sem tudja)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        self.view.setPage(page)
        self.layout().insertWidget(1, self.view, 1)
        self.view.show()
        self.source.hide()                                   # a szöveg az oldalon látszik, ott javítható is
        self.go.hide()
        self.copy.setText(tr("Eredeti másolása"))
        self.page.show()
        self.resize(max(self.width(), 780), max(self.height(), 640))

    def translate(self):
        text = self.source.toPlainText().strip()
        if not text:
            return
        if self.view is None:
            self._build_view()
        link, size = address(text, self.target.currentData())
        self.note = "" if size >= len(text) else tr(
            "Csak az első {n} karakter fért bele. A teljes szöveghez: Eredeti másolása, majd illeszd be az oldalon."
        ).format(n=size)
        self._say(self.note)
        self.view.setUrl(QUrl.fromEncoded(link.encode()))

    def _loading(self, info):
        if info.status() != QWebEngineLoadingInfo.LoadStatus.LoadFailedStatus:
            if info.status() == QWebEngineLoadingInfo.LoadStatus.LoadSucceededStatus:
                self._say(self.note)
            return
        answered = info.errorDomain() == QWebEngineLoadingInfo.ErrorDomain.HttpStatusCodeDomain
        self._say("A Google Fordító nem adott választ." if answered else
                  "A Google Fordító nem érhető el. Ellenőrizd az internetkapcsolatot.")

    def copy_text(self):
        QApplication.clipboard().setText(self.source.toPlainText())
        self._say("A vágólapra került.")

    def open_page(self):
        link, _ = address(self.source.toPlainText().strip(), self.target.currentData())
        QDesktopServices.openUrl(QUrl.fromEncoded(link.encode()))


def show(parent, settings, text, title, note="", translate=False):
    if parent is not None and (sip.isdeleted(parent) or not parent.isVisible()):
        parent = None
    dialog = TextDialog(parent, settings, text, title, note)
    _open.add(dialog)                                        # szülő nélkül is életben marad, zároláskor bezárható
    dialog.destroyed.connect(lambda _=None, d=dialog: _open.discard(d))
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    if translate:
        dialog.translate()
    return dialog


def close_all():
    """Zároláskor és kilépéskor: a szövegek ne látszódjanak, az oldalak a profiljuk előtt szűnjenek meg."""
    for dialog in list(_open):
        _open.discard(dialog)
        if not sip.isdeleted(dialog):
            dialog.hide()
            sip.delete(dialog)


_open = set()
