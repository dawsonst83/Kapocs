"""Csevegők átlátszó háttere és saját stílusa (CSS).

A böngésző maga tömör marad (egy valóban áttetsző weblap a kinyíló bal sávot is eltakarná): az asztal
háttérképének a lap mögé eső része kerül a tartalom alá, egy rögzített rajzvászonra.

Az oldalak osztálynevei kiszámíthatatlanok és gyakran változnak, ezért a háttér nem név, hanem méret szerint
tűnik el: ami nagy felület és tömör hátterű, az átlátszó lesz. Az üzenetbuborékok, gombok, fejlécek kicsik,
a felugró ablakok pedig kimaradnak, így azok tömörek. A fedés színe az oldal eredeti háttere, ezért világos
és sötét oldalon is olvasható marad a szöveg.

Saját stílus: DATA_DIR/csevego-stilus/<kulcs>.css – mentés után azonnal érvényes.
"""
import base64
import json
import os
import threading
import time

from PyQt6.QtCore import QBuffer, QByteArray, QEvent, QFileSystemWatcher, QIODevice, QObject, QPoint, QRect, Qt
from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtGui import QImage, QImageReader
from PyQt6.QtWebEngineCore import QWebEngineScript

from .common import DATA_DIR, glass_clear

STYLE_DIR = os.path.join(DATA_DIR, "csevego-stilus")
SCRIPT_NAME = "kapocs-csevego-uveg"
MAX_CSS = 200_000
WORLD = QWebEngineScript.ScriptWorldId.ApplicationWorld
TEMPLATE = """/* {name} – saját stílus a Kapocsban. Mentés után azonnal látszik.
   Ha valami elromlik, töröld a fájl tartalmát.

   Példa: nagyobb betűk
   body {{ font-size: 17px !important; }}

   A nagy felületek átlátszóságát a Beállítások → Üzenetküldés → Átlátszó kapcsolója intézi.
   Ha egy felület tömör maradt, itt kézzel is átlátszóvá tehető:
   [role="navigation"] {{ background: transparent !important; }}
*/
"""

# dark/light: a legkisebb fedés sötét, illetve világos oldalon; tone: kész, már színezett képnél a lap színe (a
# webkártyáé, webuveg.py); thin: a keskeny, teljes magas oldalsáv is átlátszó legyen
JS = r"""
(function (o) {
  const W = window, D = document, MARK = "data-kapocs-uveg";
  if (W.__kapocsUveg) W.__kapocsUveg.stop();
  if (!o) return;
  const user = new CSSStyleSheet(), glass = new CSSStyleSheet();
  user.replaceSync(o.css || "");
  const others = () => Array.from(D.adoptedStyleSheets).filter(s => s !== user && s !== glass);
  D.adoptedStyleSheets = [...others(), glass, user];
  let timer = 0, last = 0, seen = null, best = 0, watch = null, wall = null, bitmap = null, skin = null;
  const parse = c => { const m = (c || "").match(/[\d.]+/g); return m && m.length >= 3 ? m.map(Number) : null; };
  function cover() {
    const c = o.tone || seen || [255, 255, 255];
    const dark = (c[0] * 299 + c[1] * 587 + c[2] * 114) / 1000 < 128;
    const a = o.tone ? 0 : Math.max(dark ? o.dark : o.light, o.fill);
    const tone = "rgba(" + c.slice(0, 3).join(",") + "," + a + ")";
    glass.replaceSync("html{background:rgb(" + c.slice(0, 3).join(",") + ") !important}" +
      "canvas[data-kapocs-hatter]{position:fixed;left:0;top:0;width:100vw;height:100vh;z-index:-1;" +
      "pointer-events:none}" +
      "body,[" + MARK + "]{background-color:transparent !important;background-image:none !important}");
    if (!bitmap || wall && wall.dataset.kapocsHatter === tone && wall.isConnected) return;
    if (!wall) wall = D.createElement("canvas");
    wall.width = bitmap.width; wall.height = bitmap.height;
    const g = wall.getContext("2d");
    g.drawImage(bitmap, 0, 0);
    g.fillStyle = tone;
    g.fillRect(0, 0, wall.width, wall.height);
    wall.dataset.kapocsHatter = tone;
    if (!wall.isConnected) D.documentElement.append(wall);
  }
  function scan() {
    timer = 0; last = Date.now();
    if (!D.body) return;
    const vw = W.innerWidth, vh = W.innerHeight, queue = [D.body];
    let left = 4000;
    while (queue.length && left-- > 0) {
      const el = queue.shift(), tag = el.tagName;
      if (/^(IMG|VIDEO|CANVAS|IFRAME|SVG|SCRIPT|STYLE)$/i.test(tag)) continue;
      const r = el.getBoundingClientRect();
      const empty = r.width < 1 || r.height < 1;
      const side = o.thin && r.width >= 40 && r.height >= vh * .9;
      if (el !== D.body && !empty && !side && (r.width < Math.min(220, vw * .5) || r.height < vh * .45)) continue;
      if (el.getAttribute("role") === "dialog" || el.getAttribute("aria-modal") === "true") continue;
      if (!empty && !el.hasAttribute(MARK)) {
        const s = getComputedStyle(el), c = parse(s.backgroundColor);
        const alpha = c ? (c.length > 3 ? c[3] : 1) : 0;
        if (alpha > .5 || /gradient/.test(s.backgroundImage)) {
          const area = Math.min(r.width, vw) * Math.min(r.height, vh);
          if (alpha > .5 && area > best * 1.05) { best = area; seen = c; }
          el.setAttribute(MARK, "");
        }
      }
      for (const kid of el.children) queue.push(kid);
    }
    cover();
  }
  const unmark = () => {
    glass.replaceSync("");                             // jelölés és saját szabály nélkül látszik az eredeti szín
    D.querySelectorAll("[" + MARK + "]").forEach(e => e.removeAttribute(MARK));
  };
  const plan = () => { if (!timer) timer = setTimeout(scan, Math.max(60, 700 - (Date.now() - last))); };
  if (o.clear) {
    const raw = Uint8Array.from(atob(o.image), ch => ch.charCodeAt(0));
    createImageBitmap(new Blob([raw], {type: "image/jpeg"})).then(b => { bitmap = b; if (watch) cover(); });
    scan();
    watch = new MutationObserver(plan);
    watch.observe(D.documentElement, {childList: true, subtree: true});
    // világos / sötét váltás az oldalon: az eredeti színeket újra meg kell nézni
    skin = new MutationObserver(() => { seen = null; best = 0; unmark(); last = 0; plan(); });
    for (const el of [D.documentElement, D.body])
      if (el) skin.observe(el, {attributes: true, attributeFilter: ["class", "data-theme", "data-color-mode"]});
    W.addEventListener("resize", plan);
    W.addEventListener("load", plan);                  // a stíluslapok csak a lap után érkeznek meg
    [1500, 4000].forEach(ms => setTimeout(() => W.__kapocsUveg && plan(), ms));
  }
  W.__kapocsUveg = {stop() {
    clearTimeout(timer);
    if (watch) watch.disconnect();
    if (skin) skin.disconnect();
    watch = null;
    if (wall) wall.remove();
    W.removeEventListener("resize", plan);
    W.removeEventListener("load", plan);
    D.adoptedStyleSheets = others();
    unmark();
    delete W.__kapocsUveg;
  }};
})(%s);
"""


def clear_key(key: str) -> str:
    return f"services/clear/{key}"


def clear_enabled(settings, key: str) -> bool:
    return settings.value(clear_key(key), False, type=bool)


def style_path(key: str) -> str:
    return os.path.join(STYLE_DIR, key + ".css")


def user_css(key: str) -> str:
    try:
        with open(style_path(key), encoding="utf-8", errors="replace") as f:
            return f.read(MAX_CSS)
    except OSError:
        return ""


def ensure_style(key: str, name: str) -> str:
    """A saját stílus fájlja; ha még nincs, egy magyarázatos mintával jön létre."""
    path = style_path(key)
    if not os.path.exists(path):
        os.makedirs(STYLE_DIR, exist_ok=True)
        with open(path, "x", encoding="utf-8") as f:
            f.write(TEMPLATE.format(name=name))
    return path


def build_script(css: str, image: str = "") -> str:
    """A lapba kerülő kód. image: a lap mögé kerülő kép (JPEG, base64); üresen nincs átlátszóság."""
    if not image and not css.strip():
        return JS % "null"                                    # csak a korábbit veszi vissza
    fill = round(0.9 * (100 - glass_clear()) / 100, 2)
    options = json.dumps(dict(css=css, clear=bool(image), image=image, fill=fill, dark=0.4, light=0.66))
    return JS % options.replace("<", "\\u003c")


_scaled = {}                                                  # az utolsó, képernyőre méretezett háttérkép


def wall_piece(path: str, screen, area: QRect, ratio: float):
    """A háttérképnek a képernyő area részére eső darabja. A kép kitölti a képernyőt, a széle középről
    vágva – a Plasma alapbeállítása („Méretezett és vágott”) szerint. None, ha nem olvasható."""
    try:
        key = (path, os.stat(path).st_mtime_ns, screen.width(), screen.height(), ratio)
    except OSError:
        return None
    if key not in _scaled:
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            return None
        w, h = round(screen.width() * ratio), round(screen.height() * ratio)
        big = image.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                           Qt.TransformationMode.SmoothTransformation)
        _scaled.clear()
        _scaled[key] = big.copy((big.width() - w) // 2, (big.height() - h) // 2, w, h)
    return _scaled[key].copy(round(area.x() * ratio), round(area.y() * ratio),
                             max(1, round(area.width() * ratio)), max(1, round(area.height() * ratio)))


def backdrop(path: str, screen, area: QRect, ratio: float) -> str:
    """Ugyanez a lapba tehető formában; üres, ha nem olvasható."""
    piece = wall_piece(path, screen, area, ratio)
    return encode(piece) if piece is not None else ""


def encode(piece: QImage, quality=88) -> str:
    """JPEG, base64."""
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    piece.convertToFormat(QImage.Format.Format_RGB32).save(buffer, "JPEG", quality)
    return base64.b64encode(bytes(data)).decode("ascii")


class ChatGlass(QObject):
    """Egy csevegő lapjának háttere és stílusa. wallpaper: függvény, az asztal háttérképének útvonala."""
    _found = pyqtSignal(str)                                  # háttérszálból: a háttérkép útvonala
    RECHECK = 20

    def __init__(self, view, key: str, settings, wallpaper):
        super().__init__(view)
        self.view, self.page, self.key, self.settings = view, view.page(), key, settings
        self.wallpaper = wallpaper
        self.path, self.checked = "", None
        self.state = None
        self.allowed = False
        self.watcher = QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(lambda _p: self.refresh())
        self.watcher.fileChanged.connect(lambda _p: self.refresh())
        self._found.connect(self._set_wallpaper)
        self.settle = QTimer(self, singleShot=True, interval=250)
        self.settle.timeout.connect(self.refresh)
        view.installEventFilter(self)

    def eventFilter(self, _obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show) and self._clear():
            self.settle.start()
        return False

    def _clear(self) -> bool:
        return self.allowed and clear_enabled(self.settings, self.key)

    def apply(self, allowed: bool):
        """allowed: szabad asztali mód, üveg hatással (a többi oldal mögött is az asztal látszik)."""
        self.allowed = allowed
        self.refresh()

    def _look_up(self):
        """A háttérkép lekérdezése külön szálon (a Plasma válasza késhet), de nem túl gyakran."""
        now = time.monotonic()
        if self.checked is not None and now - self.checked < self.RECHECK:
            return
        self.checked = now

        def work():
            path = self.wallpaper() or ""
            try:
                self._found.emit(path)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _set_wallpaper(self, path):
        if path != self.path:
            self.path = path
            self.refresh()

    def refresh(self):
        for path in (STYLE_DIR, style_path(self.key)):       # mentéskor a szerkesztő új fájlt is létrehozhat
            if os.path.exists(path) and path not in self.watcher.files() + self.watcher.directories():
                self.watcher.addPath(path)
        css, where = user_css(self.key), None
        if self._clear():
            self._look_up()
            window, screen = self.view.window(), self.view.screen()
            if self.path and screen is not None and self.view.isVisible():
                area = QRect(self.view.mapTo(window, QPoint()), self.view.size())
                where = (self.path, area.getRect(), screen.size().width(), screen.size().height(),
                         self.view.devicePixelRatioF(), glass_clear())
            elif self.state is not None and self.state[0] is not None:
                where = self.state[0]                         # rejtve: marad, ami volt
        state = (where, css)
        if state == self.state:
            return
        first, self.state = self.state is None, state
        if first and where is None and not css.strip():
            return                                            # nincs beállítva: a laphoz nem nyúlunk
        image = ""
        if where is not None:
            image = backdrop(where[0], self.view.screen().size(), QRect(*where[1]), where[4])
        scripts = self.page.scripts()
        for old in scripts.find(SCRIPT_NAME):
            scripts.remove(old)
        code = build_script(css, image)
        if image or css.strip():
            script = QWebEngineScript()
            script.setName(SCRIPT_NAME)
            script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
            script.setWorldId(WORLD)
            script.setRunsOnSubFrames(False)
            script.setSourceCode(code)
            scripts.insert(script)
        self.page.runJavaScript(code, WORLD.value)
