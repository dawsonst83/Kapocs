"""Ál-KDE Connect szolgáltatás a próbákhoz (a valódival egyező utak, felületek és tulajdonságok)."""
import sys
from PyQt6.QtCore import QCoreApplication, QObject, pyqtSlot, pyqtProperty, pyqtClassInfo
from PyQt6.QtDBus import QDBusConnection, QDBusAbstractAdaptor

app = QCoreApplication(sys.argv)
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
assert bus.registerService("org.kde.kdeconnect")
print("fake kdeconnect ready", flush=True)
app.exec()
