"""A webkártya üveg háttere: a weblap mögött az látszik, ami a kártya mögött van.

A böngésző nézete tömör marad (lásd csevego_uveg.py), ezért a kártya hátterének képe kerül a lap tartalma alá, és a
lap nagy, tömör felületei átlátszóvá válnak. A képre csak annyi fedés kerül, amennyi az olvasáshoz kell, és az a
változat nyer, amelyikhez kevesebb: sötét üvegnél a Chromium kivilágosítja a lap betűit, világosnál maradnak."""
import json
import threading
import time

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QRegion
from PyQt6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
from PyQt6.QtWidgets import QWidget

from .common import on_dark
from .csevego_uveg import JS, WORLD, encode, wall_piece

SCRIPT_NAME = "kapocs-web-uveg"
ASK_AGAIN = 20                                               # másodperc: ennél sűrűbben nem kérdezi a háttérképet
LEAST = .12                                                  # ennyi fedés mindig van
DARK, LIGHT = QColor(9, 34, 46), QColor(246, 251, 253)
DARK_MOST, LIGHT_LEAST = 88, 214                             # a háttér legvilágosabb, illetve legsötétebb része


def _gray(color) -> float:
    return color.red() * .299 + color.green() * .587 + color.blue() * .114


def cover(image: QImage) -> tuple:
    """(fedés sötét üveghez, fedés világoshoz): ennyi kell, hogy a kép legkedvezőtlenebb részén is olvasható legyen
    a világos, illetve a sötét szöveg."""
    small = image.scaled(16, 16, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    grays = sorted(_gray(small.pixelColor(x, y)) for x in range(16) for y in range(16))
    high, low = grays[-6], grays[5]
    return (max(0, (high - DARK_MOST) / (high - _gray(DARK))) if high > DARK_MOST else 0,
            max(0, (LIGHT_LEAST - low) / (_gray(LIGHT) - low)) if low < LIGHT_LEAST else 0)


def tint(image: QImage, dark: bool) -> QImage:
    p = QPainter(image)
    p.setOpacity(max(LEAST, min(.94, cover(image)[0 if dark else 1])))
    p.fillRect(image.rect(), DARK if dark else LIGHT)
    p.end()
    return image


class WebGlass(QObject):
    """Egy webkártya összes lapjának háttere."""
    _found = pyqtSignal(str)                                 # háttérszálból: az asztal háttérképének útvonala

    def __init__(self, card):
        super().__init__(card)
        self.card, self.path, self.asked, self.look = card, "", None, None
        self._found.connect(self._set_wallpaper)
        self.settle = QTimer(self, singleShot=True, interval=250)
        self.settle.timeout.connect(self.refresh)
        card.tabs.installEventFilter(self)

    def on(self) -> bool:
        return self.card.data.get("glass", False) and not self.card.firefox_mode

    def eventFilter(self, _obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show) and self.on():
            self.settle.start()
        return False

    # --- a kép
    def _on_desktop(self) -> bool:
        """Szabad asztali mód: az ablak mögött az asztal háttérképe van."""
        return getattr(getattr(self.card.window(), "ctrl", None), "desktop_area", None) == "szabad"

    def _look_up(self):
        now = time.monotonic()                               # közben másik háttérképet is választhattak
        if self.asked is not None and now - self.asked < ASK_AGAIN:
            return
        self.asked = now

        def work():
            from .ablak import kde_wallpaper
            path = kde_wallpaper() or ""                     # a Plasma válasza késhet
            try:
                self._found.emit(path)
            except RuntimeError:                             # közben megszűnt a kártya
                pass
        threading.Thread(target=work, daemon=True).start()

    def _set_wallpaper(self, path):
        if path != self.path:
            self.path = path
            self.refresh()

    def picture(self) -> QImage:
        """Ami a weblap helyén látszana, ha a böngésző nem lenne ott: az asztal és a kártya alatti üveglapok."""
        tabs, window = self.card.tabs, self.card.window()
        area = QRect(tabs.mapTo(window, QPoint(0, 0)), tabs.size())
        image = QImage(area.size(), QImage.Format.Format_RGB32)
        image.fill(DARK if on_dark() else LIGHT)
        p = QPainter(image)
        if self._on_desktop():
            self._look_up()
            wall = wall_piece(self.path, tabs.screen().size(), area, 1.0) if self.path else None
            if wall is not None:
                p.drawImage(0, 0, wall)
        else:
            p.fillRect(image.rect(), window.palette().window())
        chain, widget = [], tabs.parentWidget()
        while widget is not None:
            chain.append(widget)
            widget = None if widget is window else widget.parentWidget()
        for widget in reversed(chain):                       # kívülről befelé, mindegyik csak a saját festésével
            # Külön rétegre: asztali módban a főablak átlátszóra törli a területét, ami a képet is kitörölné.
            layer = QImage(area.size(), QImage.Format.Format_ARGB32_Premultiplied)
            layer.fill(Qt.GlobalColor.transparent)
            spot = QRect(tabs.mapTo(widget, QPoint(0, 0)), tabs.size())
            widget.render(layer, QPoint(0, 0), QRegion(spot), QWidget.RenderFlag.IgnoreMask)     # lapváltás közben a kártya takarva van
            p.drawImage(0, 0, layer)
        p.end()
        return image

    # --- a lapok
    def refresh(self):
        """Bekapcsoláskor, méretezéskor és témaváltáskor. Kikapcsolva az oldalakhoz nem nyúl."""
        card = self.card
        if card.closing or sip.isdeleted(card.tabs):
            return
        if not self.on():
            if self.look is not None:
                self.look = None
                for page in self._pages():
                    self._undress(page)
            return
        if not card.tabs.isVisible() or card.tabs.width() < 40 or card.tabs.height() < 40:
            return                                           # a megjelenéskor úgyis újra sorra kerül
        image = self.picture()
        for_dark, for_light = cover(image)
        dark = for_dark < for_light or for_dark == for_light and on_dark()
        tint(image, dark)
        middle = image.scaled(1, 1, Qt.AspectRatioMode.IgnoreAspectRatio,
                              Qt.TransformationMode.SmoothTransformation).pixelColor(0, 0)
        look = (encode(image, 92), middle.name(), dark)
        if look != self.look:
            self.look = look
            for page in self._pages():
                self.dress(page)

    def _pages(self) -> list:
        return [self.card.tabs.widget(n).page() for n in range(self.card.tabs.count())]

    def attach(self, page):
        """Új lap: megkapja a mostani hátteret, és később is követi a kapcsolót."""
        page.lifecycleStateChanged.connect(lambda state: self._woken(page, state))
        self.dress(page)

    def _run(self, page, code):
        """A háttérben lévő, befagyasztott lapon a szkript nem futna le: az majd ébredéskor kapja meg.
        A még meg nem nyitott lap a betöltésekor úgyis megkapja (dress); addig ne induljon miatta webes folyamat."""
        if page.url().isEmpty():
            return
        if page.lifecycleState() == page.LifecycleState.Active:
            page.setProperty("glassLater", None)
            page.runJavaScript(code, WORLD.value)
        else:
            page.setProperty("glassLater", code)

    def _woken(self, page, state):
        code = page.property("glassLater")
        if code and state == page.LifecycleState.Active:
            self._run(page, code)

    def dress(self, page):
        """Újratöltés nélkül érvényes."""
        if self.look is None or not self.on():
            return
        image, color, dark = self.look
        color = QColor(color)
        options = dict(css="", clear=True, image=image, fill=0, dark=0, light=0, thin=True,
                       tone=[color.red(), color.green(), color.blue()])
        code = JS % json.dumps(options).replace("<", "\\u003c")
        self._drop_script(page)
        script = QWebEngineScript()
        script.setName(SCRIPT_NAME)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
        script.setWorldId(WORLD)
        script.setRunsOnSubFrames(False)
        script.setSourceCode(code)
        page.scripts().insert(script)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode, dark)
        page.setBackgroundColor(color)                       # betöltés közben se villanjon fehéren
        self._run(page, code)

    @staticmethod
    def _drop_script(page):
        for old in page.scripts().find(SCRIPT_NAME):
            page.scripts().remove(old)

    def _undress(self, page):
        self._drop_script(page)
        page.settings().resetAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode)
        page.setBackgroundColor(Qt.GlobalColor.white)
        self._run(page, JS % "null")
