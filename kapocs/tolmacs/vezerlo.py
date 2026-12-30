"""Az Élő tolmács vezérlője a Kapocsban: a háttérfolyamat, a hangútvonal, a halkítás és a lejátszó összehangolása.

Kikapcsolva semmi nem fut belőle: a háttérfolyamat az indításkor indul, és a leállításkor a modellekkel együtt megszűnik."""
import json
import os
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QStandardPaths, QTimer, pyqtSignal

from . import hangforras, modellek, pipewire
from .beallitasok import Options
from .diagnosztika import Load
from .hangkevero import Ducker
from .lejatszo import Mpris, Player

OFF, LOADING, RUNNING, PAUSED = "all", "betolt", "figyel", "szunet"
WORKER = Path(__file__).with_name("worker.py")
SAMPLE = "Üdvözöllek! Én vagyok a Kapocs magyar nyelvű tolmácsa."


class Follower(threading.Thread):
    """A hangútvonal gazdája: elkészíti, a program később induló hangjait is beleviszi, és a végén mindent visszaállít.
    A nyelőt fenntartó folyamat ehhez a szálhoz kötődik, ezért a szál a leállításig él."""

    def __init__(self, key, tell, output=""):
        super().__init__(name="kapocs-tolmacs-hangut", daemon=True)
        self.key, self.tell = key, tell                  # tell(mi, érték)
        self.route, self.over = pipewire.Route(output), threading.Event()
        self.players = Mpris()

    def run(self):
        process = None
        try:
            pipewire.clean_up()
            if self.key == hangforras.MIC:
                self.tell("kesz", "")
                self.over.wait()
                return
            process = subprocess.Popen(self.route.command(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            until = time.monotonic() + 5
            while not self.route.found(pipewire.nodes()):
                if self.over.wait(0.05):
                    return
                if process.poll() is not None or time.monotonic() > until:
                    raise RuntimeError("A virtuális hangútvonal nem készült el.")
            self.tell("kesz", self.route.name)
            held = None
            while not self.over.wait(0.6):
                if process.poll() is not None:
                    raise RuntimeError("Megszakadt a hangútvonal. Az eredeti hang visszaállt.")
                listed = pipewire.nodes()
                if not listed:                           # a PipeWire épp újraindul
                    continue
                chosen = hangforras.streams(listed, self.key)
                self.route.forget(listed)
                self.route.follow(chosen, listed)
                stopped, jumped = self.players.check(hangforras.processes(chosen)) if chosen else (None, False)
                silent = bool(chosen) and not any(n.get("state") == "running" for n in chosen)
                if jumped:
                    self.tell("ugrott", None)
                if (hold := bool(stopped) or silent) != held:
                    held = hold
                    self.tell("all", hold)
        except (RuntimeError, OSError) as error:
            self.tell("hiba", str(error))
        finally:
            self.route.release()
            if process is not None:
                process.terminate()
                try:
                    process.wait(2)
                except subprocess.TimeoutExpired:
                    process.kill()

    def stop(self):
        self.over.set()
        if self.is_alive() and threading.current_thread() is not self:
            self.join(4)


class Vezerlo(QObject):
    changed = pyqtSignal()                               # állapot, eszköz, figyelmeztetés
    line = pyqtSignal(dict)                              # egy lefordított mondat
    subtitle = pyqtSignal(str, str, float)               # a lebegő feliratra: (eredeti, magyar, hány másodpercig)
    measured = pyqtSignal(dict)
    sampled = pyqtSignal()
    _route = pyqtSignal(int, str, object)                # háttérszálból: (futás, mi, érték)
    _loud = pyqtSignal(int, float)

    def __init__(self, ctrl):
        super().__init__(ctrl.window)
        self.ctrl, self.options = ctrl, Options(ctrl.settings)
        self.state, self.device, self.problem, self.notice, self.delay = OFF, "", "", "", None
        self.turn, self.process, self.follower, self.ducker, self.player, self.load = 0, None, None, None, None, None
        self.held = self.by_user = self.done = False     # a forrás szünetel; a felhasználó szüneteltette; a videó végig kész
        self.buffer, self.rows, self.shown, self.video, self.path = b"", [], None, None, None
        self._route.connect(self._routed)
        self._loud.connect(lambda turn, value: turn == self.turn and self.player is not None and self.player.volume(round(value * 100)))
        self.waiting = False
        self.epoch = 0
        self.gate = QTimer(self, singleShot=True, interval=8000)      # a videó legfeljebb ennyit vár az első mondatra
        self.gate.timeout.connect(self._open_gate)

    # --- mi kell hozzá
    def missing(self, subtitle=False) -> list:
        """A letöltendő részek a mostani beállításokkal, a letöltés sorrendjében."""
        need = [] if modellek.usable("motor") else ["motor"]
        if self.options["kontextus"] and not modellek.usable("qwen4b"):
            need.append("qwen4b")
        if not subtitle and not modellek.usable(self.options["whisper"]):
            ready = modellek.installed("felismeres")
            if ready and self.options["profil"] == "custom" and not self.options.settings.contains("tolmacs/whisper"):  # a választott még nincs meg, de van másik
                self.options["whisper"] = ready[-1]
            else:
                need.append(self.options["whisper"] if self.options["whisper"] in modellek.BY_KEY else "whisper-small")
        pairs, language = modellek.translators(), self.options["nyelv"]
        if language != "hu":
            if language in ("de", "fr") and language + "-hu" not in pairs and (subtitle or "en-hu" not in pairs):
                need.append(language + "-hu")
            elif language not in ("de", "fr") and "en-hu" not in pairs:
                need.append("en-hu-pontos")
            if subtitle and language in ("es", "it") and language + "-en" not in pairs:
                need.append(language + "-en")
        if self.options.speaks and not modellek.usable(self.options["hang"]):
            ready = modellek.installed("hang")
            if ready and not self.options.settings.contains("tolmacs/hang"):
                self.options["hang"] = ready[0]
            else:
                need.append(self.options["hang"] if self.options["hang"] in modellek.BY_KEY else "hang-anna")
        return need

    @property
    def running(self) -> bool:
        return self.state != OFF

    def _live(self) -> dict:
        """Futás közben is átállítható beállítások."""
        o = self.options
        voice = modellek.folder(o["hang"]) / "hang.onnx"
        return {"felzarkozas": o["felzarkozas"], "auto_tempo": o["auto_tempo"], "beszed": o.speaks and voice.is_file(), "hang": str(voice), "sebesseg": o["sebesseg"] / 100, "hangero": o["magyar"] / 100,
                "magyart_is": not o["magyar_kihagyas"]}

    # --- indítás
    def start(self, source="", video="", subtitle=None, language=None, audio=0):
        """source: hangforrás; video: helyi fájl; subtitle: {„fajl”, „sav”}, ha meglévő feliratból dolgozik."""
        self.stop()
        if self.ctrl.locked:
            return
        self.problem = self.notice = ""
        self.turn += 1
        self.held = self.by_user = self.done = False
        self.rows, self.shown, self.delay, self.video = [], None, None, video or None
        self.request = {**self._live(), "zajszures": self.options["zajszures"], "whisper": str(modellek.folder(self.options["whisper"])), "eszkoz": self.options["eszkoz"],
                        "nyelv": self.options["nyelv"] if language is None else language, "forditok": modellek.translators()}
        if self.options["kontextus"]:
            self.request.update(kontextus=str(modellek.folder("qwen4b")), szotar=self.options["szotar"])
        if video:
            self.request.update(gyorsitotar=self.options["gyorsitotar"], video=video, felirat=subtitle, hangsav=audio)
        self.path = self._history() if self.options["elozmeny"] else None
        self.epoch = 0
        self._spawn()
        self._set(LOADING)
        turn = self.turn
        if video:
            folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.RuntimeLocation) or "/tmp"
            self.waiting = True
            self.player = Player(self, video, folder, audio=audio)
            self.player.moved.connect(self._moved)
            self.player.jumped.connect(self._jumped)
            self.player.audio_changed.connect(self._audio_changed)
            self.player.closed.connect(self._player_closed)
            self.ducker = Ducker(lambda v: self._loud.emit(turn, v), self._low())
            self._send(mit="indit", beallitas=self.request)
            return
        self.follower = Follower(source, lambda what, value: self._route.emit(turn, what, value), os.environ.get("KAPOCS_TOLMACS_KIMENET", ""))
        if source != hangforras.MIC:
            self.ducker = Ducker(self.follower.route.volume, self._low())
        self.request["nyelo"] = source != hangforras.MIC
        self.follower.start()

    def _low(self) -> float:
        return self.options["eredeti"] / 100 if self.options["halkitas"] else 1.0

    def _spawn(self):
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.setStandardErrorFile(str(self._log()), QProcess.OpenModeFlag.Truncate)
        process, turn = self.process, self.turn
        process.finished.connect(lambda *_: self._ended(process, turn))
        process.errorOccurred.connect(lambda e: e == QProcess.ProcessError.FailedToStart and self._ended(process, turn))
        self.buffer = b""
        process.start(modellek.python(), ["-I", "-B", str(WORKER)])
        self.load = self.context_load = None

    @staticmethod
    def _log() -> Path:
        """A háttérfolyamat hibaüzenetei; beszéd és szöveg nem kerül bele."""
        modellek.base().mkdir(parents=True, exist_ok=True)
        return modellek.base() / "hibak.txt"

    def _history(self):
        folder = modellek.base() / "elozmenyek"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{datetime.now():%Y-%m-%d %H.%M.%S}.txt"
        path.touch(0o600)
        return path

    def _send(self, **message):
        if self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")

    # --- események
    def _routed(self, turn, what, value):
        if turn != self.turn or not self.running:
            return
        if what == "kesz":
            self._send(mit="indit", beallitas={**self.request, "forras": value})
        elif what == "all":
            self.held = value
            self._hold()
        elif what == "ugrott":
            self.resync()
        elif what == "hiba":
            self._fail(value)

    def _read(self):
        if self.process is None:
            return
        self.buffer += bytes(self.process.readAllStandardOutput())
        *rows, self.buffer = self.buffer.split(b"\n")
        for row in rows:
            try:
                message = json.loads(row)
            except ValueError:
                continue
            self._message(message)
            if self.process is None:                     # egy hiba közben mindent leállított
                return

    def _message(self, m):
        kind = m.get("mi")
        if m.get("epoch", self.epoch) != self.epoch:
            return
        if kind == "forditomotor":
            self.context_load = Load(int(m["pid"]))
        elif kind == "allapot":
            self.device = m.get("eszkoz", self.device)
            if m["allapot"] == "figyel" and self.state == LOADING:
                self._set(RUNNING)
                self._hold()
                if self.waiting:
                    self.gate.start()
            else:
                self.changed.emit()
        elif kind == "mondat":
            self._sentence(m)
        elif kind == "beszel":
            if self.ducker is not None:
                self.ducker.speaking(m["be"])
            if m["be"] and m.get("n"):
                self.delay = max(0.0, m.get("keses", 0.0))
                self.changed.emit()
        elif kind == "kesz":
            self.done = True
            self._open_gate()
            self._at_end()
        elif kind == "figyelmeztet":
            self.notice = m["szoveg"]
            self.changed.emit()
        elif kind == "sebesseg":
            self.measured.emit(m)
        elif kind == "probavege":
            self.sampled.emit()
        elif kind == "hiba":
            if self.running:
                self._fail(m["szoveg"])
            else:
                self.problem = m["szoveg"]
                self.changed.emit()
                self.measured.emit({})
                self.sampled.emit()

    def _sentence(self, m):
        skipped = not m["magyar"]
        self.line.emit(m)
        if self.path is not None:
            try:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(f"{m['nyelv'].upper()}  {m['eredeti']}\n" + (f"HU  {m['magyar']}\n" if m["magyar"] else "") + "\n")
            except OSError:
                self.path, self.notice = None, "Az előzmények mentése nem sikerült."
        if self.video:
            self.rows.append((m["kezdet"], m["veg"], m["eredeti"], m["magyar"]))
            self._open_gate()
        elif not skipped:
            self.subtitle.emit(m["eredeti"], m["magyar"], max(3.0, len(m["magyar"]) / 14))
        if self.delay is None and not self.options.speaks:
            self.delay = m.get("keses")
            self.changed.emit()

    def _open_gate(self):
        """A videó akkor indul, amikor az első mondatok már készen vannak."""
        if self.waiting:
            self.waiting = False
            self.gate.stop()
            if self.player is not None:
                self.player.play()

    def _moved(self, at, going, speed):
        over = self.player is not None and self.player.over
        self._send(mit="hely", hely=at, megy=going, tempo=speed, vege=over)
        if self.rows and self.rows[0][1] + 0.5 < at:
            self.rows = [r for r in self.rows if r[1] + 0.5 >= at]
        now = next((r for r in reversed(self.rows) if r[0] - 0.1 <= at <= r[1] + 0.5), None)
        if now is not self.shown:
            self.shown = now
            if now is not None and now[3]:
                self.subtitle.emit(now[2], now[3], 3600.0)
            else:
                self.subtitle.emit("", "", 0.0)
        if self.state in (RUNNING, PAUSED) and not self.waiting:
            self.held = not going and not over
            self._hold(tell=False)
        self._at_end()

    def _at_end(self):
        """A film és a tolmácsolás is a végére ért: bezár."""
        if self.done and self.player is not None and self.player.over:
            QTimer.singleShot(0, self.stop)

    def _audio_changed(self, audio):
        if self.player is not None and self.request.get("felirat") is None:
            self.request["hangsav"] = audio
            self._jumped(self.player.at)

    def _jumped(self, at):
        self.rows, self.shown, self.done = [], None, False
        self.subtitle.emit("", "", 0.0)
        self._invalidate()
        self._send(mit="ugras", hely=at, epoch=self.epoch, hangsav=self.request.get("hangsav", 0))

    def _player_closed(self, problem):
        if problem:
            self._fail(problem)
        else:
            self.stop()

    def _hold(self, tell=True):
        """A forrás vagy a felhasználó szünete; a felhasználóé erősebb."""
        if self.state not in (RUNNING, PAUSED):
            return
        stop = self.held or self.by_user
        if stop != (self.state == PAUSED):
            if tell:
                self._send(mit="szunet" if stop else "folytat", azonnal=self.by_user)
            self._set(PAUSED if stop else RUNNING)

    def _ended(self, process, turn):
        if process is not self.process:
            process.deleteLater()
            return
        self.process = None
        process.deleteLater()
        if self.running and turn == self.turn:
            self._fail("A tolmács háttérfolyamata váratlanul leállt. Az eredeti hang visszaállt.")
        self.measured.emit({})
        self.sampled.emit()

    def _fail(self, text):
        self.stop()
        self.problem = text
        self.changed.emit()

    def _set(self, state):
        self.state = state
        self.changed.emit()

    # --- kezelés
    def pause(self):
        """Szünet és folytatás. Videónál a lejátszó áll meg, a tolmács követi."""
        if self.player is not None:
            self.player.send("cycle", "pause")
            return
        self.by_user = not self.by_user
        self._hold()

    def _invalidate(self):
        self.epoch += 1
        if self.ducker is not None:
            self.ducker.speaking(False)

    def resync(self):
        """A régi mondatok eldobása; videónál onnan kezdi újra, ahol a lejátszás tart."""
        if self.player is not None:
            self._jumped(self.player.at)
        else:
            self._invalidate()
            self._send(mit="szinkron", epoch=self.epoch)
            self.subtitle.emit("", "", 0.0)

    def apply(self):
        """A hangerő, a sebesség, a hang és az üzemmód futás közben is azonnal átáll."""
        if self.running:
            self._send(mit="beallit", beallitas=self._live())
            if self.ducker is not None:
                self.ducker.levels(self._low())
            if not self.options.shows:
                self.subtitle.emit("", "", 0.0)
        self.changed.emit()

    def sample(self, key):
        """Hangpróba. Futó tolmácsolás közben nem indul külön folyamat."""
        if self.process is None:
            self._spawn()
        self._send(mit="hangproba", beallitas={"hang": str(modellek.folder(key) / "hang.onnx"), "szoveg": SAMPLE,
                                               "sebesseg": self.options["sebesseg"] / 100, "hangero": self.options["magyar"] / 100})

    def measure(self, whisper, voice, *, profile=False):
        if self.running:
            return
        self.release()
        self._spawn()
        self._send(mit="sebesseg", beallitas={"whisper": str(modellek.folder(whisper)), "hang": str(modellek.folder(voice) / "hang.onnx"),
                                              "profil": profile, "eszkoz": "auto" if profile else self.options["eszkoz"],
                                              "forditok": modellek.translators() if profile else {}})

    def usage(self):
        """A háttérfolyamat (processzor %, memória bájt), vagy None."""
        if self.process is None or not self.process.processId():
            return None
        if self.load is None or self.load.pid != self.process.processId():
            self.load = Load(self.process.processId())
        worker = self.load.sample()
        extra = self.context_load.sample() if self.context_load else None
        if not worker or not extra:
            return worker
        return (worker[0] or 0) + (extra[0] or 0), worker[1] + extra[1]

    def release(self):
        """A háttérfolyamat leállítása; ezzel a modellek is kikerülnek a memóriából."""
        process, self.process = self.process, None
        if process is None:
            return
        if process.state() != QProcess.ProcessState.NotRunning:
            process.write(b'{"mit":"kilep"}\n')
            process.closeWriteChannel()
            late = QTimer(process, singleShot=True, interval=1500)       # a folyamaté: ha addig kilép, vele együtt megszűnik
            late.timeout.connect(process.kill)
            late.start()

    def stop(self):
        """Leállít mindent, és visszaállítja az eredeti hangot."""
        was = self.running
        self.turn += 1
        self.waiting = False
        self.gate.stop()
        follower, self.follower = self.follower, None
        ducker, self.ducker = self.ducker, None
        player, self.player = self.player, None
        self.release()
        if follower is not None:                         # előbb az útvonal áll vissza, így a halkítás sem marad benne
            follower.stop()
        if ducker is not None:
            ducker.close()
        if player is not None:
            player.blockSignals(True)
            player.stop()
            player.deleteLater()
        self.rows, self.shown, self.video, self.path, self.delay, self.device = [], None, None, None, None, ""
        if was:
            self.subtitle.emit("", "", 0.0)
            self._set(OFF)

    def shutdown(self):
        """Kilépéskor."""
        self.blockSignals(True)
        self.stop()
        for process in self.findChildren(QProcess):
            if process.state() != QProcess.ProcessState.NotRunning and not process.waitForFinished(800):
                process.kill()
                process.waitForFinished(500)
