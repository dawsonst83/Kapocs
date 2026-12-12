"""Az asztali Kapocs visszaállítása rendszeralvás után."""

from PyQt6.QtCore import QObject, QTimer, pyqtSlot

from ..kdeconnect import QDBusConnection


class DesktopResumeWatcher(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.was_visible = False
        self.restore_timer = QTimer(self, singleShot=True, interval=800)
        self.restore_timer.timeout.connect(self.restore)
        if QDBusConnection is not None:
            bus = QDBusConnection.systemBus()
            if bus.isConnected():
                bus.connect("org.freedesktop.login1", "/org/freedesktop/login1",
                            "org.freedesktop.login1.Manager", "PrepareForSleep", self.prepare_for_sleep)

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
