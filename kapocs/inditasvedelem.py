"""Egyetlen védett indítás. A figyelő nem állítja le a futó alkalmazást."""
import os
import subprocess
import sys
import threading
import time

OPTION = "opt/startup_guard"
RETRY = "KAPOCS_STARTUP_RETRY"
PENDING = "app/startup_pending"


def watch(stream, command):
    # Sikeres indulás vagy rendes kilépés esetén egy bájt érkezik.
    # Váratlan folyamatleálláskor a cső másik vége magától bezárul.
    if not stream.read(1):
        time.sleep(2)
        os.execve(command[0], command, dict(os.environ, KAPOCS_STARTUP_RETRY="1"))


if __name__ == "__main__":
    watch(sys.stdin.buffer, sys.argv[1:])
    sys.exit(0)


class StartupGuard:
    def __init__(self, settings, command, retry=False):
        self.settings = settings
        self.command = command
        self.safe = retry or settings.value(PENDING, False, type=bool)
        self.child = None
        self.started = self.finished = False
        self.retry_on_exit = False
        self.bad_since = None
        self.timer = None
        if self.safe:
            settings.remove(PENDING)
            settings.sync()

    def begin(self):
        if self.finished or self.started or self.safe:
            return
        if not self.settings.value(OPTION, True, type=bool):
            self.finish()
            return
        self.started = True
        self.settings.setValue(PENDING, True)
        self.settings.sync()
        try:
            self.child = subprocess.Popen(
                [sys.executable, "-I", "-B", os.path.abspath(__file__), *self.command],
                stdin=subprocess.PIPE, start_new_session=True, close_fds=True)
            threading.Thread(target=self.child.wait, daemon=True).start()
        except OSError:
            # A jelző alapján a következő kézi indítás is védelemben indul.
            self.child = None

    def finish(self, retry=False):
        if self.finished:
            return
        self.finished = True
        if self.timer is not None:
            self.timer.stop()
        if self.started and not retry:
            self.settings.remove(PENDING)
            self.settings.sync()
        if self.child is not None and not self.child.stdin.closed:
            try:
                if not retry:
                    self.child.stdin.write(b"1")
                self.child.stdin.close()
            except OSError:
                pass

    def closing(self):
        if not self.retry_on_exit:
            self.finish()

    def observe(self, ctrl):
        from PyQt6.QtCore import QTimer
        if self.finished or not self.started or self.timer is not None:
            return
        self.timer = QTimer(ctrl.window)
        self.timer.timeout.connect(lambda: self.check(ctrl))
        self.timer.start(1000)
        self.shown = time.monotonic()

    def check(self, ctrl):
        w = ctrl.window
        if (ctrl.quitting or not self.settings.value(OPTION, True, type=bool)
                or w.isMinimized() or not w.isVisible()):
            self.finish()
            return
        now = time.monotonic()
        if w.width() >= 240 and w.height() >= 120:
            self.bad_since = None
            if now - self.shown >= 8:
                self.finish()
            return
        if self.bad_since is None:
            self.bad_since = now
        if now - self.bad_since < 12:
            return
        if ctrl.locked or ctrl._busy() or ctrl.updater.busy or ctrl.app.activeModalWidget():
            return
        if self.child is None or self.child.poll() is not None:
            # A következő kézi indításra marad a javítás.
            return
        self.retry_on_exit = True
        ctrl.quitting = True
        ctrl.app.quit()
