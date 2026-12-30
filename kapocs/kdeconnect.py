"""KDE Connect: a párosított telefon/tablet állapota (akku, térerő, értesítések) és műveletek
(csörgetés, fájl küldése) a KDE Connect szolgáltatáson keresztül (D-Bus). Ha a KDE Connect
nincs telepítve vagy nem fut, minden függvény csendben üres eredményt ad."""
from .common import *  # noqa: F401,F403
from .nyelv import tr

try:
    from PyQt6.QtDBus import QDBus, QDBusConnection, QDBusInterface, QDBusMessage
except ImportError:                       # QtDBus nélkül nincs KDE Connect
    QDBus = QDBusConnection = QDBusInterface = QDBusMessage = None


def _ok(msg) -> bool:
    """Igaz, ha a D-Bus válasz nem hiba (pl. a telefon nem ad térerőt: nincs ilyen objektum)."""
    return msg.type() != QDBusMessage.MessageType.ErrorMessage

def _is_int(v) -> bool:
    """Egész szám, de nem bool (a True is int Pythonban: ne látsszon 1% akkunak)."""
    return isinstance(v, int) and not isinstance(v, bool)


SERVICE = "org.kde.kdeconnect"
NOTIF_IF = "org.kde.kdeconnect.device.notifications.notification"
NOTIFS_IF = "org.kde.kdeconnect.device.notifications"
MPRIS_IF = "org.kde.kdeconnect.device.mprisremote"
SFTP_IF = "org.kde.kdeconnect.device.sftp"
PHOTO_IF = "org.kde.kdeconnect.device.photo"
BASE = "/modules/kdeconnect"
MEDIA_ACTIONS = ("Previous", "PlayPause", "Next")


class KDEConnect:
    def __init__(self):
        self.bus = QDBusConnection.sessionBus() if QDBusConnection else None
        self._last_ok = False

    def _iface(self, path, iface):
        i = QDBusInterface(SERVICE, path, iface, self.bus)
        i.setTimeout(1500)
        return i if i.isValid() else None

    def _msg(self, path, iface, method, *args):
        """Közvetlen D-Bus-hívás: a QDBusInterface minden példánya egy rejtett Introspect-kérés is
        lenne – a 5–10 mp-enkénti frissítésnél ez a forgalom fele."""
        if not self.bus:
            self._last_ok = False
            return None
        m = QDBusMessage.createMethodCall(SERVICE, path, iface, method)
        if args:
            m.setArguments(list(args))
        rep = self.bus.call(m, QDBus.CallMode.Block, 1500)
        self._last_ok = _ok(rep)
        return rep if self._last_ok else None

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
        rep = self._msg(path, iface, method, *args)
        if rep is None:
            return None
        a = rep.arguments()
        return a[0] if a else None

    def _prop(self, path, iface, name):
        """Egy D-Bus-tulajdonság a szabványos Properties.Get hívással. (A QDBusInterface.property()
        PyQt6-ban nem működik a távoli tulajdonságokra – ezért látszott csak „Telefon”.)"""
        rep = self._msg(path, "org.freedesktop.DBus.Properties", "Get", iface, name)
        if rep is None or not rep.arguments():
            return None
        v = rep.arguments()[0]
        if hasattr(v, "variant"):                      # QDBusVariant → a benne lévő érték
            v = v.variant()
        return v

    def _all(self, path, iface) -> dict:
        """Egy objektum összes D-Bus-tulajdonsága egyetlen hívással."""
        rep = self._msg(path, "org.freedesktop.DBus.Properties", "GetAll", iface)
        if rep is None or not rep.arguments():
            return {}
        out = {}
        for k, v in dict(rep.arguments()[0]).items():
            out[str(k)] = v.variant() if hasattr(v, "variant") else v
        return out

    def devices(self) -> list:
        """A párosított és elérhető eszközök adatai."""
        if not self.available():
            return []
        ids = self._call(BASE, "org.kde.kdeconnect.daemon", "devices", True, True) or []
        out = []
        for did in ids:
            p = f"{BASE}/devices/{did}"
            dev = self._all(p, "org.kde.kdeconnect.device")           # objektumonként egy GetAll
            bat = self._all(p + "/battery", "org.kde.kdeconnect.device.battery")
            con = self._all(p + "/connectivity_report", "org.kde.kdeconnect.device.connectivity_report")
            d = dict(id=did, name=str(dev.get("name") or "Telefon"), type=str(dev.get("type") or "smartphone"))
            d["charge"] = bat.get("charge") if _is_int(bat.get("charge")) else None
            d["charging"] = bool(bat.get("isCharging"))
            sig = con.get("cellularNetworkStrength")
            d["signal"] = sig if _is_int(sig) else None
            d["net"] = str(con.get("cellularNetworkType") or "")
            d["connectivity"] = bool(con)
            links = dev.get("reachableAddresses")
            providers = dev.get("activeProviderNames")
            d["addresses"] = tuple(str(address) for address in links if address) if isinstance(links, (list, tuple)) else ()
            d["connection_types"] = tuple(str(provider) for provider in providers if provider) if isinstance(providers, (list, tuple)) else ()
            d["connection_description"] = str(dev.get("connectionDescription") or "")
            notes = self._call(p + "/notifications", "org.kde.kdeconnect.device.notifications",
                               "activeNotifications")
            d["notifications"] = len(notes) if isinstance(notes, (list, tuple)) else None
            d["notes"] = []
            for nid in list(notes or [])[-6:][::-1]:            # a legújabbak elöl
                pr = self._all(f"{p}/notifications/{nid}", NOTIF_IF)
                if not pr:
                    continue
                d["notes"].append(dict(id=str(nid), app=str(pr.get("appName") or ""),
                                       title=str(pr.get("title") or ""),
                                       text=str(pr.get("text") or pr.get("ticker") or ""),
                                       dismissable=bool(pr.get("dismissable", True)),
                                       reply=str(pr.get("replyId") or "")))
            d["media"] = self.media(did)
            d["sftp"] = self._has_plugin(did, "kdeconnect_sftp")
            d["photo"] = self._has_plugin(did, "kdeconnect_photo")
            d["clipboard"] = self._has_plugin(did, "kdeconnect_clipboard")
            d["mousepad"] = self._has_plugin(did, "kdeconnect_mousepad")
            d["sms"] = self._has_plugin(did, "kdeconnect_sms")
            out.append(d)
        return out

    def sftp_devices(self) -> list:
        """A fájlmegosztásra kész (elérhető, párosított, SFTP-bővítményes) telefonok, könnyű
        lekérdezéssel (az értesítések, a médialejátszó nélkül): [(azonosító, név)]."""
        if not self.available():
            return []
        out = []
        for did in self._call(BASE, "org.kde.kdeconnect.daemon", "devices", True, True) or []:
            did = str(did)
            if not self._has_plugin(did, "kdeconnect_sftp"):
                continue
            name = self._prop(f"{BASE}/devices/{did}", "org.kde.kdeconnect.device", "name")
            out.append((did, str(name or "Telefon")))
        return out

    def _has_plugin(self, did, name) -> bool:
        return bool(self._call(f"{BASE}/devices/{did}", "org.kde.kdeconnect.device", "hasPlugin", name))

    # --- médiavezérlés (a telefonon szóló zene, podcast, YouTube)
    def media(self, did):
        """{player, title, artist, playing, volume} – vagy None, ha nem szól semmi / nincs ilyen modul."""
        pr = self._all(f"{BASE}/devices/{did}/mprisremote", MPRIS_IF)
        if not pr:
            return None
        title, artist = str(pr.get("title") or ""), str(pr.get("artist") or "")
        player = str(pr.get("player") or "")
        if not player or not (title or artist):        # bezárt lejátszó: a régi cím még ott maradhat
            return None
        vol = pr.get("volume")
        return dict(player=player, title=title, artist=artist, playing=bool(pr.get("isPlaying")),
                    volume=int(vol) if _is_int(vol) and 0 <= vol <= 100 else None)

    def media_action(self, did, action):
        if action in MEDIA_ACTIONS:
            self._call(f"{BASE}/devices/{did}/mprisremote", MPRIS_IF, "sendAction", action)

    def set_volume(self, did, volume: int):
        """A hangerő (0–100) – írható D-Bus-tulajdonság, a szabványos Properties.Set hívással."""
        if not self.bus:
            return
        from PyQt6.QtDBus import QDBusVariant
        props = QDBusInterface(SERVICE, f"{BASE}/devices/{did}/mprisremote",
                               "org.freedesktop.DBus.Properties", self.bus)
        props.setTimeout(1500)
        props.call("Set", MPRIS_IF, "volume", QDBusVariant(max(0, min(100, int(volume)))))

    # --- értesítésre válasz (csak ahol az app engedi: van replyId)
    def reply(self, did, reply_id, text) -> bool:
        if not reply_id or not str(text).strip():
            return False
        self._call(f"{BASE}/devices/{did}/notifications", NOTIFS_IF, "sendReply", str(reply_id), str(text))
        return self._last_ok

    # --- a telefon fájljai (SFTP-csatolás)
    def sftp_mount(self, did):
        """Csatolást indít (nem vár rá); utána sftp_status() mondja meg, kész-e."""
        self._call(f"{BASE}/devices/{did}/sftp", SFTP_IF, "mount")

    def sftp_status(self, did) -> dict:
        """{mounted, point, dirs: {út: név}, error}"""
        p = f"{BASE}/devices/{did}/sftp"
        mounted = bool(self._call(p, SFTP_IF, "isMounted"))
        point = str(self._call(p, SFTP_IF, "mountPoint") or "") if mounted else ""
        dirs = self._call(p, SFTP_IF, "getDirectories") if mounted else None
        dirs = {str(k): str(v.variant() if hasattr(v, "variant") else v)
                for k, v in dict(dirs or {}).items()}
        err = "" if mounted else str(self._call(p, SFTP_IF, "getMountError") or "")
        return dict(mounted=mounted, point=point, dirs=dirs, error=err)

    # --- fotó kérése (a telefon kamerája nyílik meg; a kép ide érkezik)
    def request_photo(self, did, path):
        self._call(f"{BASE}/devices/{did}/photo", PHOTO_IF, "requestPhoto", QUrl.fromLocalFile(path).toString())

    def dismiss(self, did, nid):
        """Egy értesítés eltüntetése a telefonon."""
        self._call(f"{BASE}/devices/{did}/notifications/{nid}", NOTIF_IF, "dismiss")

    def send_clipboard(self, did):
        self._call(f"{BASE}/devices/{did}/clipboard", "org.kde.kdeconnect.device.clipboard", "sendClipboard")
        return self._last_ok

    def open_sms(self, did):
        self._call(f"{BASE}/devices/{did}/sms", "org.kde.kdeconnect.device.sms", "launchApp")
        return self._last_ok

    def ring(self, did):
        self._call(f"{BASE}/devices/{did}/findmyphone", "org.kde.kdeconnect.device.findmyphone", "ring")

    def ping(self, did):
        self._call(f"{BASE}/devices/{did}/ping", "org.kde.kdeconnect.device.ping", "sendPing")

    def share(self, did, paths):
        """Egy átvitelként (shareUrls, újabb KDE Connect), különben fájlonként (shareUrl)."""
        urls = [QUrl.fromLocalFile(p).toString() for p in paths]
        if not urls:
            return
        path, iface = f"{BASE}/devices/{did}/share", "org.kde.kdeconnect.device.share"
        if len(urls) > 1:
            self._call(path, iface, "shareUrls", urls)
            if self._last_ok:
                return
        for u in urls:
            self._call(path, iface, "shareUrl", u)

    def share_text(self, did, text):
        """Szöveg a telefonra; ott a vágólapra kerül."""
        self._call(f"{BASE}/devices/{did}/share", "org.kde.kdeconnect.device.share", "shareText", text)


def battery_level(charge) -> str:
    """Az akku színe: green (50% fölött), amber (16–50%), red (15% és alatta)."""
    if not _is_int(charge) or charge < 0:
        return "green"
    return "green" if charge > 50 else "amber" if charge > 15 else "red"


def network_text(d) -> str:
    """„5G ▂▄▆_ (3/4)”, vagy üres, ha nincs mobilhálózat (pl. wifis tablet)."""
    sig = d.get("signal")
    net = str(d.get("net") or "")
    has_mobile = net and net.lower() not in ("unknown", "none", "no signal")
    if not (_is_int(sig) and sig >= 0 and (has_mobile or sig > 0)):
        return ""
    bars = "▂▄▆█"
    return f"{net or tr('Mobilhálózat')}  " + "".join(bars[i] if i < sig else "·" for i in range(4)) + f"  ({sig}/4)"


def kdc_summary(d) -> str:
    """Rövid szöveg: „87% (tölt) · 4G ▂▄▆_ · 3 értesítés”."""
    parts = []
    if _is_int(d.get("charge")) and d["charge"] >= 0:
        parts.append(f"{d['charge']}%" + (tr(" (tölt)") if d.get("charging") else ""))
    if network_text(d):                          # wifis tabletnél nincs térerő
        sig, bars = d["signal"], "▂▄▆█"
        parts.append(f"{d.get('net') or tr('térerő')} " + "".join(bars[i] if i < sig else "·" for i in range(4)))
    n = d.get("notifications")
    if isinstance(n, int):
        parts.append(f"{n} értesítés" if n else "nincs értesítés")
    return " · ".join(parts)


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
