"""Helyi interaktív shell Linux pszeudoterminálon, Qt eseményhurokkal."""
from base64 import b64decode, b64encode
import errno
import fcntl
import os
import signal
import struct
import subprocess
import sys
import termios
import threading

from PyQt6.QtCore import QObject, QSocketNotifier, QTimer, pyqtSignal, pyqtSlot


# Külön folyamatban állítjuk be a vezérlőterminált: a több szálon futó Qt
# folyamatban a subprocess preexec_fn használata holtpontot okozhatna.
_SHELL_BOOTSTRAP = (
    "import fcntl, os, sys, termios;"
    "fcntl.ioctl(0, termios.TIOCSCTTY, 0);"
    "os.execvp(sys.argv[1], [sys.argv[1], '-i'])"
)


def _reap(process):
    try:
        process.wait(timeout=1)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


class TerminalSession(QObject):
    output = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = None
        self.master = None
        self.reader = None
        self.writer = None
        self.write_buffer = bytearray()
        self.cols, self.rows = 80, 24
        self.poll = QTimer(self, interval=200)            # csak a kilépett shell maradék kimenetéig jár
        self.poll.timeout.connect(self._check_child)
        self.exit_fd = self.exited = None                 # a shell kilépését a rendszer jelzi, nem kell kérdezgetni

    @property
    def running(self):
        return self.process is not None

    def start(self, path):
        if self.running:
            return
        master, slave = os.openpty()
        try:
            self._set_size(slave)
            os.set_blocking(master, False)
            env = dict(os.environ, TERM="xterm-256color", COLORTERM="truecolor")
            shell = env.get("SHELL") or "/bin/sh"
            process = subprocess.Popen(
                [sys.executable, "-c", _SHELL_BOOTSTRAP, shell],
                cwd=path, env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
            )
        except BaseException:
            os.close(master)
            raise
        finally:
            os.close(slave)
        self.process, self.master = process, master
        self.reader = QSocketNotifier(master, QSocketNotifier.Type.Read, self)
        self.reader.activated.connect(self._read)
        self.writer = QSocketNotifier(master, QSocketNotifier.Type.Write, self)
        self.writer.setEnabled(False)
        self.writer.activated.connect(self._write)
        try:
            self.exit_fd = os.pidfd_open(process.pid)
        except (AttributeError, OSError):                 # régi rendszermag
            self.poll.start()
        else:
            self.exited = QSocketNotifier(self.exit_fd, QSocketNotifier.Type.Read, self)
            self.exited.activated.connect(self._child_exited)

    @pyqtSlot(int, int)
    def resize(self, cols, rows):
        self.cols = max(2, min(cols, 1000))
        self.rows = max(1, min(rows, 1000))
        if self.master is not None:
            try:
                self._set_size(self.master)
            except OSError:
                self.stop()

    def _set_size(self, fd):
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", self.rows, self.cols, 0, 0))

    @pyqtSlot(str)
    def input(self, text):
        self._send(text.encode("utf-8"))

    @pyqtSlot(str)
    def binary_input(self, encoded):
        try:
            data = b64decode(encoded, validate=True)
        except ValueError:
            return
        self._send(data)

    def _send(self, data):
        if self.master is not None and data:
            self.write_buffer.extend(data)
            self._write()

    def _write(self):
        if self.master is None or not self.write_buffer:
            return
        try:
            count = os.write(self.master, self.write_buffer)
        except BlockingIOError:
            self.writer.setEnabled(True)
            return
        except OSError:
            self.stop()
            return
        del self.write_buffer[:count]
        self.writer.setEnabled(bool(self.write_buffer))

    def _read(self):
        if self.master is None:
            return
        try:
            data = os.read(self.master, 65536)
        except BlockingIOError:
            return False
        except OSError as error:
            if error.errno != errno.EIO:
                self.stop()
                return
            data = b""
        if data:
            self.output.emit(b64encode(data).decode("ascii"))
            return True
        else:
            self.stop()

    def _forget_exit(self):
        if self.exited is not None:
            self.exited.setEnabled(False)
            self.exited.deleteLater()
            os.close(self.exit_fd)
            self.exit_fd = self.exited = None

    def _child_exited(self, *_):
        self._forget_exit()
        self.poll.start()

    def _check_child(self):
        if self.process is not None and self.process.poll() is not None:
            # A már kilépett shell utolsó sorait is adjuk át a megjelenítőnek.
            if not self._read() and self.master is not None:
                self.stop()

    def stop(self):
        if not self.running:
            return
        process, self.process = self.process, None
        self.poll.stop()
        self._forget_exit()
        for notifier in (self.reader, self.writer):
            notifier.setEnabled(False)
            notifier.deleteLater()
        self.reader = self.writer = None
        os.close(self.master)
        self.master = None
        self.write_buffer.clear()
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGHUP)
            except ProcessLookupError:
                pass
            threading.Thread(target=_reap, args=(process,), daemon=True).start()
        self.finished.emit()
