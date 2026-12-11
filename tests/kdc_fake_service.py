"""Ál-KDE Connect szolgáltatás a próbákhoz (a valódival egyező utak, felületek és tulajdonságok)."""
import sys
from PyQt6.QtCore import QCoreApplication, QObject, pyqtSlot, pyqtProperty, pyqtClassInfo
from PyQt6.QtDBus import QDBusConnection, QDBusAbstractAdaptor

import os
import tempfile
app = QCoreApplication(sys.argv)
MOUNT = os.environ.get("KDC_FAKE_MOUNT") or tempfile.mkdtemp(prefix="kdc-mount-")
os.makedirs(MOUNT + "/storage/emulated/0", exist_ok=True)
bus = QDBusConnection.sessionBus()

@pyqtClassInfo("D-Bus Interface", "org.kde.kdeconnect.daemon")
class Daemon(QDBusAbstractAdaptor):
    @pyqtSlot(bool, bool, result="QStringList")
    def devices(self, onlyReachable, onlyPaired): return ["abc123"]

@pyqtClassInfo("D-Bus Interface", "org.kde.kdeconnect.device")
class Device(QDBusAbstractAdaptor):
    @pyqtProperty(str)
    def name(self): return "Galaxy Tab S9"
    @pyqtProperty(str)
    def type(self): return "tablet"
    @pyqtProperty(bool)
    def isReachable(self): return True
    @pyqtSlot(str, result=bool)
    def hasPlugin(self, name): return name in ("kdeconnect_sftp", "kdeconnect_photo")

@pyqtClassInfo("D-Bus Interface", "org.kde.kdeconnect.device.battery")
class Battery(QDBusAbstractAdaptor):
    @pyqtProperty(int)
    def charge(self): return 64
    @pyqtProperty(bool)
    def isCharging(self): return False

@pyqtClassInfo("D-Bus Interface", "org.kde.kdeconnect.device.notifications")
class Notes(QDBusAbstractAdaptor):
    @pyqtSlot(result="QStringList")
    def activeNotifications(self): return ["n1", "n2"]
    @pyqtSlot(str, str)
    def sendReply(self, rid, msg): print(f"REPLY {rid} {msg}", flush=True)

@pyqtClassInfo("D-Bus Interface", "org.kde.kdeconnect.device.notifications.notification")
class Note(QDBusAbstractAdaptor):
    @pyqtProperty(str)
    def appName(self): return "Viber"
    @pyqtProperty(str)
    def title(self): return "Anya"
    @pyqtProperty(str)
    def text(self): return "Hazaérsz vacsorára?"
    @pyqtProperty(bool)
    def dismissable(self): return True
    @pyqtProperty(str)
    def replyId(self): return "r-42"


@pyqtClassInfo("D-Bus Interface", "org.kde.kdeconnect.device.mprisremote")
class Mpris(QDBusAbstractAdaptor):
    vol = 60
    @pyqtProperty(str)
    def player(self): return "Spotify"
    @pyqtProperty(str)
    def title(self): return "Ha minden kötél szakad"
    @pyqtProperty(str)
    def artist(self): return "Halott Pénz"
    @pyqtProperty(bool)
    def isPlaying(self): return True
    def _get_vol(self): return Mpris.vol
    def _set_vol(self, v):
        Mpris.vol = v
        print(f"VOLUME {v}", flush=True)
    volume = pyqtProperty(int, fget=_get_vol, fset=_set_vol)
    @pyqtSlot(str)
    def sendAction(self, a): print(f"ACTION {a}", flush=True)


@pyqtClassInfo("D-Bus Interface", "org.kde.kdeconnect.device.sftp")
class Sftp(QDBusAbstractAdaptor):
    mounted = False
    @pyqtSlot()
    def mount(self):
        Sftp.mounted = True
        print("MOUNT", flush=True)
    @pyqtSlot(result=bool)
    def isMounted(self): return Sftp.mounted
    @pyqtSlot(result=str)
    def mountPoint(self): return MOUNT
    @pyqtSlot(result="QVariantMap")
    def getDirectories(self): return {MOUNT + "/storage/emulated/0": "Belső tárhely"}
    @pyqtSlot(result=str)
    def getMountError(self): return ""


@pyqtClassInfo("D-Bus Interface", "org.kde.kdeconnect.device.photo")
class Photo(QDBusAbstractAdaptor):
    @pyqtSlot(str)
    def requestPhoto(self, url):
        from PyQt6.QtCore import QUrl
        print(f"PHOTO {QUrl(url).toLocalFile()}", flush=True)


@pyqtClassInfo("D-Bus Interface", "org.kde.kdeconnect.device.share")
class Share(QDBusAbstractAdaptor):                 # régebbi KDE Connect: csak shareUrl (shareUrls nincs)
    @pyqtSlot(str)
    def shareUrl(self, url): print(f"SHARE {url}", flush=True)


@pyqtClassInfo("D-Bus Interface", "org.kde.kdeconnect.device.findmyphone")
class Find(QDBusAbstractAdaptor):
    @pyqtSlot()
    def ring(self): print("RING received", flush=True)

objs = []
def export(path, adaptor):
    o = QObject(); adaptor(o); objs.append(o)
    assert bus.registerObject(path, o, QDBusConnection.RegisterOption.ExportAdaptors), path
export("/modules/kdeconnect", Daemon)
export("/modules/kdeconnect/devices/abc123", Device)
export("/modules/kdeconnect/devices/abc123/battery", Battery)
export("/modules/kdeconnect/devices/abc123/notifications", Notes)
export("/modules/kdeconnect/devices/abc123/findmyphone", Find)
export("/modules/kdeconnect/devices/abc123/notifications/n2", Note)
export("/modules/kdeconnect/devices/abc123/mprisremote", Mpris)
export("/modules/kdeconnect/devices/abc123/sftp", Sftp)
export("/modules/kdeconnect/devices/abc123/photo", Photo)
export("/modules/kdeconnect/devices/abc123/share", Share)
assert bus.registerService("org.kde.kdeconnect")
print("fake kdeconnect ready", flush=True)
app.exec()
