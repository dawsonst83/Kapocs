"""A Beállítások „Üvegeffektek” lapja: kipróbálható ikonok, minden hatás külön kapcsolható.

A lap egyetlen helyi HTML-fájl (extra_uveg.html), hálózatot nem használ. A választást a lap címén
keresztül adja vissza („kapocs:{…}”), így nem kell hozzá külön csatorna. Csak a Mentés írja ki."""
import json
import re
from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

KEY = "extra/glass_fx"
PAGE = Path(__file__).with_name("extra_uveg.html")
# Ezek már a valódi fájlkezelőben is élnek; a lapon jelölés kerül melléjük
LIVE = ("fBub", "fMelt", "fGlint", "fTense", "fThread", "fAmb", "fCau", "fLoad", "fVers", "fFan", "fHalo", "fTrail",
        "fLens", "fDay", "fPeek", "fEtch", "fAuto", "fDeep", "fSize", "fFind", "fGhost", "fFresh", "fJoin", "fDive",
        "fXray", "fLock", "fGrain", "fPane", "fSoap", "fRefr", "fRim", "fSplit", "fLami", "fDens", "fDew", "fWorn",
        "fObs", "fFog", "fSnow", "fAqua", "fVol", "fBreath", "fCast",
        "fWave", "fNeigh", "fIris", "fHeal", "fSlosh", "fSnap", "fTint", "fCut", "fEvap", "fAfter",
        "fFloat", "fMag", "fDrift", "fTune", "fBrz", "fWsh", "fBridge", "fHeat", "fSync",
        "fStamp")
NOTE = ("Itt mindent kipróbálhatsz. A Kapocs a Mentés gombbal megjegyzi a választásodat. "
        "Mindegyik működik a valódi fájlkezelő ikonnézetében is, a Folyékony üveg stílusnál. A lap alján leírás van mindegyikhez.")
# A lap „Letisztult” csomagja: ez él, amíg a felhasználó nem választott (extra_uveg.html, CLEAN)
DEFAULT = frozenset("fMelt fPeek fAmb fEtch fAuto fDeep fSize fVers fLoad fFind fGlint fGhost fTense fFresh fJoin fFan "
                    "fDive fXray fLock fBub".split())
_ID = re.compile(r"f[A-Za-z]{2,12}$")


def clean(value):
    """Az elmentett vagy a laptól kapott választás ellenőrzése; hibás adatnál None."""
    try:
        value = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("on"), list):
        return None
    on = [k for k in value["on"][:200] if isinstance(k, str) and _ID.match(k)]
    return {"on": list(dict.fromkeys(on)), "sound": value.get("sound") is True}


def selected(st):
    """A bekapcsolt hatások azonosítói; None, ha a felhasználó még nem választott."""
    state = clean(st.value(KEY, ""))
    return None if state is None else frozenset(state["on"])


def active(st, key) -> bool:
    """Él-e egy hatás a fájlkezelőben. Energiatakarékos módban egyik sem."""
    if st.value("extra/eco", False, type=bool):
        return False
    chosen = selected(st)
    return key in (DEFAULT if chosen is None else chosen)


class GlassLab(QWidget):
    """A böngészőnézet csak a lap első megnyitásakor jön létre."""
    def __init__(self, st, parent=None):
        super().__init__(parent)
        self.st = st
        self.view = None
        self.state = None                                   # csak akkor nem None, ha a lap már válaszolt
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.setMinimumHeight(420)

    def showEvent(self, event):
        super().showEvent(event)
        if self.view is None:
            self.load()

    def script(self):
        config = clean(self.st.value(KEY, "")) or {}
        marks = ",".join(f"label:has(#{key})::after,#what dt[data-k={key}]::after" for key in LIVE)
        style = marks + ("{content:'él';margin-left:6px;padding:0 7px;border-radius:9px;font-size:.8em;"
                         "background:#8fe8ff;color:#0d3a4c}")
        mark = ("addEventListener('DOMContentLoaded',()=>{const s=document.createElement('style');"
                f"s.textContent={json.dumps(style, ensure_ascii=False)};document.head.append(s)}});")
        return mark + "window.KAPOCS=" + json.dumps(dict(config, note=NOTE), ensure_ascii=False).replace("<", "\\u003c") + ";"

    def load(self):
        from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineScript, QWebEngineSettings
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        from .kezdolap_web import web_profile

        class Page(QWebEnginePage):
            def acceptNavigationRequest(self, url, kind, main):
                return url.isLocalFile() and Path(url.toLocalFile()) == PAGE

            def createWindow(self, kind):
                return None

        self.view = QWebEngineView(self)
        page = Page(web_profile("extrak"), self.view)
        settings = page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        page.setBackgroundColor(QColor("#2b5f70"))
        script = QWebEngineScript()
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setSourceCode(self.script())
        page.scripts().insert(script)
        page.titleChanged.connect(self.title_changed)
        page.renderProcessTerminated.connect(self.failed)
        self.view.setPage(page)
        self.box.addWidget(self.view)
        page.load(QUrl.fromLocalFile(str(PAGE)))

    def title_changed(self, title):
        if title.startswith("kapocs:"):
            state = clean(title[7:])
            if state is not None:
                self.state = state

    def failed(self, *_):
        view, self.view = self.view, None
        if view is None:
            return
        view.hide()
        view.deleteLater()
        label = QLabel("Az üvegeffektek próbafelülete leállt.")
        again = QPushButton("Újratöltés")
        self.box.addWidget(label)
        self.box.addWidget(again)

        def reload():
            for widget in (label, again):
                widget.hide()
                widget.deleteLater()
            self.load()
        again.clicked.connect(reload)

    def save(self):
        if self.state is not None:
            self.st.setValue(KEY, json.dumps(self.state))
