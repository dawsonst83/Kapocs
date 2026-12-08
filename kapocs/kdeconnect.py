"""KDE Connect: a párosított telefon/tablet állapota (akku, térerő, értesítések) és műveletek
(csörgetés, fájl küldése) a KDE Connect szolgáltatáson keresztül (D-Bus). Ha a KDE Connect
nincs telepítve vagy nem fut, minden függvény csendben üres eredményt ad."""
from .common import *  # noqa: F401,F403

try:
    from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
except ImportError:                       # QtDBus nélkül nincs KDE Connect
    QDBusConnection = QDBusInterface = QDBusMessage = None


def _ok(msg) -> bool:
    """Igaz, ha a D-Bus válasz nem hiba (pl. a telefon nem ad térerőt: nincs ilyen objektum)."""
    return msg.type() != QDBusMessage.MessageType.ErrorMessage

SERVICE = "org.kde.kdeconnect"
BASE = "/modules/kdeconnect"


class KDEConnect:
    def __init__(self):
        self.bus = QDBusConnection.sessionBus() if QDBusConnection else None

    def _iface(self, path, iface):
        i = QDBusInterface(SERVICE, path, iface, self.bus)
        i.setTimeout(1500)
        return i if i.isValid() else None

    def available(self) -> bool:
        if not self.bus:
            return False
        reg = self.bus.interface()
        try:
            r = reg.isServiceRegistered(SERVICE)
            return bool(r.value() if hasattr(r, "value") else r)
        except Exception:                                  # noqa: BLE001
            return False

    @staticmethod
    def installed() -> bool:
        return bool(shutil.which("kdeconnectd") or shutil.which("kdeconnect-app")
                    or os.path.exists("/usr/lib/kdeconnectd"))

    def _call(self, path, iface, method, *args):
        i = self._iface(path, iface)
        if i is None:
            return None
        msg = i.call(method, *args)
        if not _ok(msg):
            return None
        a = msg.arguments()
        return a[0] if a else None

    def _prop(self, path, iface, name):
        """Egy D-Bus-tulajdonság a szabványos Properties.Get hívással. (A QDBusInterface.property()
        PyQt6-ban nem működik a távoli tulajdonságokra – ezért látszott csak „Telefon”.)"""
        if not self.bus:
            return None
        props = QDBusInterface(SERVICE, path, "org.freedesktop.DBus.Properties", self.bus)
        props.setTimeout(1500)
        msg = props.call("Get", iface, name)
        if not _ok(msg):
            return None
        args = msg.arguments()
        if not args:
            return None
        v = args[0]
        if hasattr(v, "variant"):                      # QDBusVariant → a benne lévő érték
            v = v.variant()
        return v

    def devices(self) -> list:
        """A párosított és elérhető eszközök adatai."""
        if not self.available():
            return []
        ids = self._call(BASE, "org.kde.kdeconnect.daemon", "devices", True, True) or []
        out = []
        for did in ids:
            p = f"{BASE}/devices/{did}"
            d = dict(id=did, name=self._prop(p, "org.kde.kdeconnect.device", "name") or "Telefon",
                     type=self._prop(p, "org.kde.kdeconnect.device", "type") or "smartphone")
            d["charge"] = self._prop(p + "/battery", "org.kde.kdeconnect.device.battery", "charge")
            d["charging"] = bool(self._prop(p + "/battery", "org.kde.kdeconnect.device.battery", "isCharging"))
            d["signal"] = self._prop(p + "/connectivity_report",
                                     "org.kde.kdeconnect.device.connectivity_report", "cellularNetworkStrength")
            d["net"] = self._prop(p + "/connectivity_report",
                                  "org.kde.kdeconnect.device.connectivity_report", "cellularNetworkType") or ""
            notes = self._call(p + "/notifications", "org.kde.kdeconnect.device.notifications",
                               "activeNotifications")
            d["notifications"] = len(notes) if isinstance(notes, (list, tuple)) else None
            out.append(d)
        return out

    def ring(self, did):
        self._call(f"{BASE}/devices/{did}/findmyphone", "org.kde.kdeconnect.device.findmyphone", "ring")

    def ping(self, did):
        self._call(f"{BASE}/devices/{did}/ping", "org.kde.kdeconnect.device.ping", "sendPing")

    def share(self, did, paths):
        for path in paths:
            self._call(f"{BASE}/devices/{did}/share", "org.kde.kdeconnect.device.share",
                       "shareUrl", QUrl.fromLocalFile(path).toString())


def kdc_summary(d) -> str:
    """Rövid szöveg: „87% (tölt) · 4G ▂▄▆_ · 3 értesítés”."""
    parts = []
    if isinstance(d.get("charge"), int) and d["charge"] >= 0:
        parts.append(f"{d['charge']}%" + (" (tölt)" if d.get("charging") else ""))
    sig = d.get("signal")
    net = str(d.get("net") or "")
    has_mobile = net and net.lower() not in ("unknown", "none", "no signal")
    if isinstance(sig, int) and sig >= 0 and (has_mobile or sig > 0):   # wifis tabletnél nincs térerő
        bars = "▂▄▆█"
        parts.append(f"{d.get('net') or 'térerő'} " + "".join(bars[i] if i < sig else "·" for i in range(4)))
    n = d.get("notifications")
    if isinstance(n, int):
        parts.append(f"{n} értesítés" if n else "nincs értesítés")
    return " · ".join(parts)


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
