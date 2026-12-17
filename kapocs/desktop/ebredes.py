"""Az asztali Kapocs visszaállítása rendszeralvás után, és amikor a monitor visszakapcsol."""

from PyQt6.QtCore import QObject, QTimer, pyqtSlot
from PyQt6.QtGui import QGuiApplication

from ..kdeconnect import QDBusConnection


def screen_ready() -> bool:
    """Van-e valódi kijelző. Kikapcsolt monitornál a Qt egy név nélküli helyettesítő képernyőt ad."""
    return any(s.name() and not s.geometry().isEmpty() for s in QGuiApplication.screens())


class DesktopResumeWatcher(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.was_visible = False
        self.restore_timer = QTimer(self, singleShot=True, interval=800)
        self.restore_timer.timeout.connect(self.restore)
        self.return_timer = QTimer(self, interval=1500)
        self.return_timer.timeout.connect(self.come_back)
        if QDBusConnection is not None:
            bus = QDBusConnection.systemBus()
            if bus.isConnected():
                bus.connect("org.freedesktop.login1", "/org/freedesktop/login1",
                            "org.freedesktop.login1.Manager", "PrepareForSleep", self.prepare_for_sleep)

    def dismissed(self):
        """A monitor elaludt, ezért a rendszer bezárta a háttérréteget: amint van kijelző, ugyanott folytatja."""
        self.return_timer.start()

    @pyqtSlot()
    def come_back(self):
        if self.window.ctrl.quitting or self.window.isVisible():
            self.return_timer.stop()
        elif screen_ready():
            self.return_timer.stop()
            self.window.show()
            self.window.central.update()

    @pyqtSlot(bool)
    def prepare_for_sleep(self, sleeping):
        if sleeping:
            self.restore_timer.stop()
            self.was_visible = self.window.isVisible()
        elif self.was_visible:
            self.restore_timer.start()

    @pyqtSlot()
    def restore(self):
        if not self.was_visible:
            return
        self.was_visible = False
        if self.window.ctrl.quitting:
            return
        if not self.window.ctrl.locked:
            self.window.select(self.window.home_index)
        self.window.show()
        self.window.central.update()
