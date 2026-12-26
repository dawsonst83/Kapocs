"""Mi szól éppen a megnyitott programokban: a médialejátszók (MPRIS) figyelése a D-Buson.

Ugyanaz a forrás, amelyből a Plasma médiavezérlője dolgozik: a Firefox, a Spotify, a VLC stb. is ide
jelenti a lejátszott címet. Minden kérés a háttérben fut, így egy lefagyott lejátszó sem akasztja meg a Kapocsot."""
from PyQt6.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher, QDBusPendingReply

PREFIX = "org.mpris.MediaPlayer2."
PLAYER = "org.mpris.MediaPlayer2.Player"
INTERVAL_MS, TIMEOUT_MS = 10000, 1500       # ritkán: a lejátszók többsége magától is jelez (PropertiesChanged)


def _value(v):
    return v.variant() if hasattr(v, "variant") else v


def _first(v) -> str:
    """Az előadó szövegként: a szabvány listát ír elő, de van, amelyik sima szöveget ad."""
    v = _value(v)
    if isinstance(v, (list, tuple)):
        v = v[0] if v else ""
    return str(v or "").strip()


def playing_text(props: dict) -> str:
    """„Cím – Előadó”, ha épp szól; különben üres."""
    if str(_value(props.get("PlaybackStatus"))) != "Playing":
        return ""
    meta = _value(props.get("Metadata"))
    meta = meta if isinstance(meta, dict) else {}
    title, artist = _first(meta.get("xesam:title")), _first(meta.get("xesam:artist"))
    if title and artist and artist.casefold() not in title.casefold():
        return f"{title} – {artist}"
    return title or artist or "lejátszás"


class PlayerWatcher(QObject):
    """changed: változott, hogy melyik program mit játszik (lásd: text_for)."""
    changed = pyqtSignal()

    def __init__(self, parent=None, bus=None):
        super().__init__(parent)
        self.bus = bus or QDBusConnection.sessionBus()
        self.names = {}                       # D-Bus-név → a program azonosítói (kisbetűvel)
        self.texts = {}                       # D-Bus-név → a lejátszott cím
        self.waiting = set()
        self.again = set()                    # ami a válaszra várva változott: utána újra meg kell kérdezni
        self.timer = QTimer(self, interval=INTERVAL_MS)
        self.timer.timeout.connect(self.poll)
        self.soon = QTimer(self, singleShot=True, interval=150)       # egy számváltás több jelzés: együtt elég egyszer
        self.soon.timeout.connect(self.poll)
        if self.bus.isConnected():
            self.bus.connect("", "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "PropertiesChanged",
                             self._signalled)
            self.bus.connect("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                             "NameOwnerChanged", self._owner_changed)

    @pyqtSlot(QDBusMessage)
    def _signalled(self, _message):
        if self.timer.isActive() and not self.soon.isActive():
            self.soon.start()

    @pyqtSlot(str, str, str)
    def _owner_changed(self, name, _old, _new):
        if name.startswith(PREFIX):
            self._signalled(None)

    def set_active(self, on):
        """Csak addig kérdez, amíg van megnyitott program, amelyhez kiírná."""
        if on and not self.timer.isActive() and self.bus.isConnected():
            self.timer.start()
            QTimer.singleShot(0, self.poll)
        elif not on:
            self.timer.stop()
            self.soon.stop()

    def text_for(self, app_ids) -> str:
        ids = set(app_ids)
        return next((text for name, text in self.texts.items() if text and self.names.get(name, set()) & ids), "")

    def _ask(self, service, path, interface, method, args, done):
        key = (service, interface, method, *args)
        if key in self.waiting:                # az előző kérdésre sem válaszolt még; a válasza már elavult lehet
            self.again.add(key)
            return
        self.waiting.add(key)

        def answered(value):
            self.waiting.discard(key)
            done(value)
            if key in self.again:
                self.again.discard(key)
                if self.timer.isActive():
                    self._ask(service, path, interface, method, args, done)

        self._send(service, path, interface, method, args, answered)

    def _send(self, service, path, interface, method, args, answered):
        message = QDBusMessage.createMethodCall(service, path, interface, method)
        message.setArguments(list(args))
        watcher = QDBusPendingCallWatcher(self.bus.asyncCall(message, TIMEOUT_MS), self)

        def finished(*_):
            reply = QDBusPendingReply(watcher).reply()
            watcher.deleteLater()
            good = reply.type() == QDBusMessage.MessageType.ReplyMessage and reply.arguments()
            answered(reply.arguments()[0] if good else None)

        watcher.finished.connect(finished)

    def poll(self):
        self._ask("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames", (),
                  self._listed)

    def _listed(self, names):
        if names is None:
            return
        players = [str(n) for n in names if str(n).startswith(PREFIX)]
        gone = [n for n in self.names if n not in players]
        for name in gone:
            self.names.pop(name)
            if self.texts.pop(name, ""):
                self.changed.emit()
        for name in players:
            if name not in self.names:
                self.names[name] = {name[len(PREFIX):].split(".")[0].casefold()}
                self._ask(name, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "Get",
                          ("org.mpris.MediaPlayer2", "DesktopEntry"), lambda v, n=name: self._entry(n, v))
            self._ask(name, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "GetAll", (PLAYER,),
                      lambda v, n=name: self._state(n, v))

    def _entry(self, name, value):
        entry = str(_value(value) or "").casefold().removesuffix(".desktop")
        if entry and name in self.names:
            self.names[name].add(entry)
            self.changed.emit()

    def _state(self, name, props):
        if name not in self.names:
            return
        text = playing_text(props) if isinstance(props, dict) else ""
        if self.texts.get(name, "") != text:
            self.texts[name] = text
            self.changed.emit()
