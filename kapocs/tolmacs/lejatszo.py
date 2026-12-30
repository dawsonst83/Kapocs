"""A lejátszók követése: a helyi videó az mpv-ben (IPC), más programoké az MPRIS-en át (szünet, tekerés)."""
import json
import os
import shutil
import subprocess
import time

from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSignal
from PyQt6.QtNetwork import QLocalSocket

from .pipewire import bound

VIDEO = (".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".mpg", ".mpeg", ".ts", ".m2ts", ".wmv", ".flv", ".ogv")


def has_player() -> bool:
    return bool(shutil.which("mpv") and shutil.which("ffmpeg") and shutil.which("ffprobe"))


class Player(QObject):
    """Egy mpv-ablak. A helyét, a szünetet és az ugrást azonnal jelzi."""
    moved = pyqtSignal(float, bool, float)               # (hely, megy-e, tempó)
    audio_changed = pyqtSignal(int)
    jumped = pyqtSignal(float)
    closed = pyqtSignal(str)                             # hibaüzenet, vagy üres
    WATCH = ("time-pos", "pause", "speed", "eof-reached", "core-idle", "aid")

    def __init__(self, parent, path, folder, volume=100, audio=0):
        super().__init__(parent)
        self.socket_path = os.path.join(folder, f"tolmacs-mpv-{os.getpid()}-{id(self):x}.sock")
        self.audio = audio
        self.pending_play = False
        self.at, self.paused, self.speed, self.idle, self.over, self.told, self.seeking = 0.0, True, 1.0, False, False, 0.0, False
        self.buffer, self.tries, self.ended = b"", 0, False
        self.socket = QLocalSocket(self)
        self.socket.connected.connect(self._connected)
        self.socket.readyRead.connect(self._read)
        self.process = QProcess(self)
        self.process.setStandardOutputFile(QProcess.nullDevice())
        self.process.setStandardErrorFile(QProcess.nullDevice())
        self.process.finished.connect(lambda *_: self._closed(""))
        self.process.errorOccurred.connect(lambda e: e == QProcess.ProcessError.FailedToStart and self._closed("Az mpv nem indult el."))
        # a Kapocs összeomlásakor a lejátszó is bezárul: különben ottmaradna, akár lehalkítva
        program, *args = bound(["mpv", "--input-ipc-server=" + self.socket_path, "--force-window=yes", "--pause", "--no-terminal", "--sub-visibility=no",
                                "--keep-open=yes", f"--aid={audio + 1}", f"--volume={volume}", "--", path])
        self.process.start(program, args)
        self.timer = QTimer(self, interval=60)
        self.timer.timeout.connect(self._connect)
        self.timer.start()

    def _connect(self):
        self.tries += 1
        if self.tries > 170:
            self.timer.stop()
            self.stop()
            self._closed("Az mpv nem válaszol.")
        elif self.socket.state() == QLocalSocket.LocalSocketState.UnconnectedState and os.path.exists(self.socket_path):
            self.socket.connectToServer(self.socket_path)

    def _connected(self):
        self.timer.stop()
        for n, name in enumerate(self.WATCH, 1):
            self.send("observe_property", n, name)
        if self.pending_play:
            self.play()

    def send(self, *command):
        if self.socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
            self.socket.write(json.dumps({"command": list(command)}).encode() + b"\n")

    def play(self):
        self.pending_play = self.socket.state() != QLocalSocket.LocalSocketState.ConnectedState
        if not self.pending_play:
            self.send("set_property", "pause", False)

    def volume(self, percent):
        """Lineáris erősítés százalékban; az mpv köbös skálán számol, a PipeWire-útvonal nem."""
        self.send("set_property", "volume", round(100 * (max(0.0, percent) / 100) ** (1 / 3), 1))

    def _read(self):
        self.buffer += bytes(self.socket.readAll())
        *rows, self.buffer = self.buffer.split(b"\n")
        for row in rows:
            try:
                self._event(json.loads(row))
            except ValueError:
                continue

    def _event(self, message):
        kind, name, value = message.get("event"), message.get("name"), message.get("data")
        if kind == "seek":
            self.seeking = True
        elif kind == "playback-restart":
            if self.seeking:
                self.seeking = False
                self.jumped.emit(self.at)
        elif kind == "property-change" and value is not None:
            if name == "aid":
                if str(value).isdigit() and int(value) > 0 and int(value) - 1 != self.audio:
                    self.audio = int(value) - 1
                    self.audio_changed.emit(self.audio)
                return
            if name == "time-pos":
                self.at = float(value)
                if time.monotonic() - self.told > 0.2 and not self.seeking:
                    self._tell()
                return
            if name in ("pause", "core-idle", "eof-reached"):
                setattr(self, {"pause": "paused", "core-idle": "idle"}.get(name, "over"), bool(value))
            elif name == "speed":
                self.speed = float(value)
            self._tell()

    def _tell(self):
        self.told = time.monotonic()
        self.moved.emit(self.at, not self.paused and not self.idle, self.speed)

    def _closed(self, problem):
        if not self.ended:
            self.ended = True
            self.timer.stop()
            try:
                os.unlink(self.socket_path)
            except OSError:
                pass
            self.closed.emit(problem)

    def stop(self):
        """Bezárja a lejátszót."""
        self.timer.stop()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.terminate()
            if not self.process.waitForFinished(1500):
                self.process.kill()
                self.process.waitForFinished(500)


class Mpris:
    """A kiválasztott program médialejátszója a D-Buson (Firefox, VLC, Chromium…). Háttérszálról hívható, Qt nélkül.
    Szünetnél a tolmács is megáll, tekerésnél vagy új videónál a régi mondatokat eldobja."""
    NAME, PATH, PLAYER = "org.mpris.MediaPlayer2.", "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player"

    def __init__(self, ask=None):
        self.ask = ask or self._ask
        self.names, self.looked = {}, 0.0
        self.last = {}

    @staticmethod
    def _ask(*args):
        try:
            done = subprocess.run(["busctl", "--user", "--json=short", "--timeout=1", *args], capture_output=True, text=True, timeout=2)
            return [json.loads(row).get("data") for row in done.stdout.splitlines() if row]
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
            return []

    def _players(self, pids) -> list:
        if time.monotonic() - self.looked > 4 or not self.looked:
            self.looked = time.monotonic()
            answer = self.ask("call", "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames")
            found = {n for n in (answer[0][0] if answer and answer[0] else []) if n.startswith(self.NAME)}
            self.names = {n: self.names.get(n) or self._pid(n) for n in found}
        return [n for n, pid in self.names.items() if pid in pids]

    def _pid(self, name):
        answer = self.ask("call", "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetConnectionUnixProcessID", "s", name)
        return answer[0][0] if answer and answer[0] else 0

    def check(self, pids, now=None) -> tuple:
        """(szünetel-e: igaz/hamis/None, ha nem tudni; ugrás történt-e az előző kérdés óta)."""
        now = time.monotonic() if now is None else now
        states, jumped = [], False
        for name in self._players(pids):
            answer = self.ask("get-property", name, self.PATH, self.PLAYER, "PlaybackStatus", "Position")
            if not answer:
                continue
            status, position = str(answer[0]), answer[1] if len(answer) > 1 and isinstance(answer[1], (int, float)) else None
            states.append(status)
            before = self.last.get(name)
            self.last[name] = (now, status, position)
            if before and position is not None and before[2] is not None and status == before[1] == "Playing":
                moved, passed = (position - before[2]) / 1e6, now - before[0]
                # akinek a helye áll, az nem tekert, csak nem jelenti; a kétszeres tempó sem ugrás
                jumped |= moved < -1.5 or moved > passed * 2.2 + 2.5
        if not states:
            return None, False
        return "Playing" not in states and "Paused" in states, jumped
