"""Az Élő tolmács háttérfolyamata: hang → beszéd → szöveg → magyar szöveg → magyar hang.

A saját Python-környezetében fut, a Kapoccsal soronként egy-egy JSON-üzenetet vált a szabványos be- és kimeneten.
A hang végig a memóriában marad, fájlba nem kerül. Ha a Kapocs megszűnik, a bemenet lezárul, és ez is kilép.

Üzenetek ide:  indit, beallit, szunet, folytat, szinkron, hely, hangproba, sebesseg, leallit, kilep
Üzenetek innen: allapot, mondat, beszel, kesz, hiba, figyelmeztet, sebesseg"""
import json
import os
import queue
import subprocess
import sys
import threading
import time

if __package__ in (None, ""):                            # önálló folyamatként indítva
    sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    __package__ = "kapocs.tolmacs"
    import kapocs.tolmacs                                # noqa: F401 – a lenti relatív importokhoz

from . import felirat_olvaso as subtitles, gyorsitotar
from .beszed_erzekeles import FRAME, RATE, Detector, Slicer, suppress_background
from .diagnosztika import threads
from .felismero import Recognizer, without_overlap
from .fordito import Translator, sentences
from .hangkevero import Speaker
from .pipewire import record_command
from .szinkron import Joiner, Line, Overflow, fitted_speed, live_speed

AHEAD = 45.0                                             # a videóból ennyi másodpercet dolgoz fel előre
CROWD = 4                                                # élőben ennél több felismerésre váró darab már túlterhelés


class Stopped(Exception):
    """Leállították vagy átállították, amíg dolgozott."""


class Engine:
    def __init__(self, tell):
        self.cache_key = self.cached = None
        self.context = None
        self.tell, self.options = tell, {}
        self.local = threading.local()
        self.epoch = self.reset = 0
        self.pipeline = threading.RLock()
        self.run = 0                                     # minden indítás, leállítás és ugrás növeli: a régi szálak ebből tudják
        self.paused, self.paused_at, self.lost = False, 0.0, 0.0
        self.place = (0.0, time.monotonic(), False)      # videó: (hely, mikor, megy-e)
        self.halted = False                              # áll a videó
        self._pieces, self._lines = queue.Queue(), queue.Queue()
        self.recorder = None
        self.speaker = Speaker(os.environ.get("KAPOCS_TOLMACS_KIMENET", ""))
        self.models, self.lock = {}, threading.Lock()
        self.cues, self.ready, self.number = None, False, 0

    # --- idő
    def now(self) -> float:
        """Élőben a szünetek nélkül eltelt idő: szünet után a várakozó mondatok nem számítanak elavultnak."""
        return (self.paused_at if self.paused else time.monotonic()) - self.lost

    def position(self) -> float:
        at, when, going = self.place
        return at + (time.monotonic() - when) * self.options.get("tempo", 1.0) if going else at

    # --- modellek
    def model(self, kind, path, build):
        """Egyszer betöltött modell; más választásakor a régit elengedi."""
        with self.lock:
            old = self.models.get(kind)
            if old is None or old[0] != path:
                self.models.pop(kind, None)
                self.models[kind] = (path, build())
            return self.models[kind][1]

    def _voice(self):
        from .beszedszintezis import Voice
        path = self.options["hang"]
        return self.model("hang", path, lambda: Voice(path))

    def _translator(self):
        folders = {tuple(pair.split("-")): path for pair, path in self.options.get("forditok", {}).items()}
        return self.model("fordito", tuple(sorted(folders.items())), lambda: Translator(folders, min(4, threads(self.options.get("eszkoz", "auto")))))

    def _recognizer(self):
        o = self.options
        return self.model("whisper", (o["whisper"], o.get("eszkoz", "auto")), lambda: Recognizer(o["whisper"], o.get("eszkoz", "auto")))

    # --- vezérlés
    def start(self, options):
        self.stop()
        self.close_context()
        self.options = options
        self.cache_key = gyorsitotar.key(options)
        self.cached = gyorsitotar.load(self.cache_key)
        if options.get("kontextus") and self.cached is None:
            from .szovegkornyezet import Context
            try:
                self.context = Context(options["kontextus"], threads(options.get("eszkoz", "auto")))
                self.tell("forditomotor", pid=self.context.process.pid)
            except OSError:
                self._fallback()
        self.paused, self.lost, self.cues, self.ready = False, 0.0, None, False
        turn = self.run
        self.place = (float(options.get("kezdet", 0.0)), time.monotonic(), False)
        threading.Thread(target=self._guard, args=(self._begin, turn), name="tolmacs-indit", daemon=True).start()

    def close_context(self):
        if self.context is not None:
            self.context.close()
            self.context = None

    def _fallback(self):
        self.tell("figyelmeztet", szoveg="A helyi fordító nem válaszolt. Az OPUS-MT fordít tovább.")

    def _translate(self, text, language, start, end):
        draft = self._translator().translate(text, language)
        self._current()
        context = self.context
        if context is not None and not getattr(self.local, "failed", False):
            last, code, history = getattr(self.local, "history", (start, language, []))
            if start - last > 15 or code != language:
                history = []
            self.local.history = (end, language, history[-1:] + [text[-350:]])
            if self._catch_up():
                return draft
            result = context.translate(text, history, self.options.get("szotar", ""), not self.options.get("video"), language, draft)
            self._current()
            if result:
                return result
            self.local.failed = True
            self._fallback()
        return draft

    def _catch_up(self):
        """Csak automatikus élő módban rövidítünk, amíg több hangdarab is várakozik."""
        return (not self.options.get("video") and self.cues is None and self.options.get("eszkoz", "auto") == "auto"
                and self.options.get("felzarkozas", True) and self.pieces.qsize() >= 2)

    def _begin(self, turn):
        o, cues = self.options, None
        self.tell("allapot", allapot="betolt")
        if self.cached is not None:
            cues = self.cached
        elif o.get("felirat") is not None:                  # meglévő felirat: nem kell beszédfelismerés
            cues = subtitles.joined_cues(subtitles.read(o["felirat"]["fajl"], o["felirat"].get("sav")))
            if not cues:
                raise RuntimeError("A feliratban nincs olvasható szöveg.")
        else:
            recognizer = self._recognizer()
            if recognizer.note:
                self.tell("figyelmeztet", szoveg="Az NVIDIA-gyorsítás nem indult el, a processzor dolgozik.", reszlet=recognizer.note[:300])
            self.tell("allapot", allapot="betolt", eszkoz=recognizer.device)
        if o.get("beszed"):
            self._voice().say("Jó.")                      # az első mondatnál már ne kelljen várni
        self._check(turn)
        with self.pipeline:
            self._check(turn)
            self.cues, self.ready = cues, True
            self.tell("allapot", allapot="figyel")
            self._threads(turn)

    def _threads(self, turn):
        self._pieces, self._lines = queue.Queue(), queue.Queue()
        work = [(self._read_cues, turn, self.cues)] if self.cues is not None else [
            (self._read_video if self.options.get("video") else self._listen, turn), (self._recognize, turn)]
        for name, args in [(w[0].__name__, w) for w in work] + [("_speak", (self._speak, turn))]:
            threading.Thread(target=self._guard, args=args, name="tolmacs" + name, daemon=True).start()

    @property
    def lines(self):
        return getattr(self.local, "lines", self._lines)

    @property
    def pieces(self):
        return getattr(self.local, "pieces", self._pieces)

    def _current(self):
        self._check(getattr(self.local, "turn", self.run))

    def _emit(self, kind, **values):
        self._current()
        epoch = getattr(self.local, "epoch", self.epoch)
        values["epoch"] = epoch
        self.tell(kind, **values)

    def _guard(self, work, *args):
        """Egy szál hibája üzenet legyen, ne néma leállás."""
        try:
            self.local.turn = args[0]
            self.local.lines, self.local.pieces = self.lines, self.pieces
            self.local.epoch = self.epoch
            if (self.cache_key and self.cached is None and not self.options.get("kezdet")
                    and work in (self._read_cues, self._recognize)):
                self.local.pending = []
            self._current()
            work(*args)
        except Stopped:
            pass
        except Exception as error:                        # noqa: BLE001
            import traceback
            traceback.print_exc()
            if args[0] == self.run:
                self.stop()
                self.tell("hiba", szoveg=str(error) if isinstance(error, RuntimeError) else "Váratlan hiba a tolmács háttérfolyamatában.",
                          reszlet=f"{type(error).__name__}: {error}"[:400])

    def _check(self, turn):
        if turn != self.run:
            raise Stopped

    def stop(self):
        with self.pipeline:
            self.run += 1
            self.speaker.stop()
            recorder, self.recorder = self.recorder, None
        if recorder is not None and recorder.poll() is None:
            recorder.terminate()
            try:
                recorder.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                recorder.kill()
                recorder.wait()

    def shutdown(self):
        """Leállítja a segédprogramokat, majd hagyja lefutni a Python kilépési műveleteit."""
        self.stop()
        self.close_context()
        deadline = time.monotonic() + 0.8
        for thread in threading.enumerate():
            if thread.name.startswith("tolmacs") and thread is not threading.current_thread():
                thread.join(max(0, deadline - time.monotonic()))

    def pause(self):
        if not self.paused:
            self.paused_at, self.paused = time.monotonic(), True
            self.speaker.hold(True)

    def resume(self):
        if self.paused:
            self.lost += time.monotonic() - self.paused_at
            self.paused = False
            self.speaker.hold(False)

    def resync(self):
        """Élőben a várakozó mondatok eldobása: a most elhangzó beszédtől folytatja."""
        if self.ready:
            self.stop()
            self.speaker.hold(self.paused)
            self._threads(self.run)
            return
        self.reset += 1
        for waiting in (self.pieces, self.lines):
            while True:
                try:
                    waiting.get_nowait()
                except queue.Empty:
                    break
        self.speaker.stop()

    def seek(self, at):
        """Ugrás a videóban: onnan újrakezdi, a régi mondatokat eldobja. A modellek betöltve maradnak."""
        self.options["kezdet"] = max(0.0, at)
        self.place = (at, time.monotonic(), self.place[2])
        if self.ready:                                   # betöltés közben elég a kezdőpontot átírni
            self.stop()
            self._threads(self.run)

    # --- hangforrások
    def _open(self, command):
        with self.pipeline:
            self._current()
            self.recorder = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            return self.recorder

    def _listen(self, turn):
        """Élő hang a PipeWire-ből, kockánként a beszédérzékelőbe."""
        import numpy as np
        detector, slicer, process = Detector(), Slicer(), None
        crowded = 0.0
        while turn == self.run:
            if process is None:
                process = self._open(record_command(self.options.get("forras", ""), self.options.get("nyelo", True)))
                began = time.monotonic()
            raw = process.stdout.read(FRAME * 4)
            self._check(turn)
            if len(raw) < FRAME * 4:                      # megszűnt a forrás: rövid várakozás után újra
                process.wait()
                if time.monotonic() - began < 1:
                    raise RuntimeError("A hangforrás nem érhető el.")
                process = None
                slicer.flush()
                continue
            if self.paused:
                detector.reset()
                slicer.reset(slicer.at)
                continue
            frame = np.frombuffer(raw, "<f4")
            for piece in slicer.add(frame, detector.chance(frame)):
                length = piece.end - piece.start
                piece.end = self.now() - (slicer.at - piece.end)              # innentől a közös órához mérve
                piece.start = piece.end - length
                self.pieces.put(piece)
                if self.pieces.qsize() > CROWD:                               # nem bírja a tempót: a legrégebbi kimarad
                    try:
                        self.pieces.get_nowait()
                    except queue.Empty:
                        continue
                    if time.monotonic() - crowded > 20:
                        crowded = time.monotonic()
                        self.tell("figyelmeztet", szoveg="A gép nem bírja a tempót, egy-egy mondat kimarad. Válassz kisebb felismerőmodellt.",
                                  tulterhelt=True)

    def _read_video(self, turn):
        """Egy videófájl hangja, a lejátszás előtt járva."""
        import numpy as np
        start = float(self.options.get("kezdet", 0.0))
        process = self._open(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{start:.3f}", "-i", self.options["video"], "-map",
                              f"0:a:{int(self.options.get('hangsav', 0))}", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"])
        detector, slicer = Detector(), Slicer(at=start, soft=14, hard=22) if self.context else Slicer(at=start)
        while True:
            while slicer.at > self.position() + AHEAD or self.pieces.qsize() > 6:
                time.sleep(0.1)
                self._check(turn)
            raw = process.stdout.read(FRAME * 4)
            self._check(turn)
            if len(raw) < FRAME * 4:
                break
            frame = np.frombuffer(raw, "<f4")
            for piece in slicer.add(frame, detector.chance(frame)):
                self.pieces.put(piece)
        if process.wait():
            raise RuntimeError("A videó hangja nem olvasható.")
        for piece in slicer.flush():
            self.pieces.put(piece)
        self.pieces.put(None)

    def _read_cues(self, turn, cues):
        """Meglévő felirat: csak fordítani és felolvasni kell, a lejátszás előtt járva."""
        cached = cues is self.cached
        language = self.options.get("nyelv")
        if not cached and not language:
            language = subtitles.guess_language(" ".join(c[2] for c in cues[:400]))
        if not cached and not language:
            raise RuntimeError("A felirat nyelve nem ismerhető fel. Válaszd ki a forrásnyelvet.")
        start = float(self.options.get("kezdet", 0.0))
        for first, last, text, *saved in cues:
            if last <= start:
                continue
            while first > self.position() + AHEAD:
                time.sleep(0.1)
                self._check(turn)
            self._check(turn)
            if cached:
                self._pass_on(first, last, text, *saved)
            else:
                self._pass_on(first, last, text, language, language)
        self._finish(turn)

    def _finish(self, turn):
        self._check(turn)
        rows = getattr(self.local, "pending", None)
        if (rows and not getattr(self.local, "failed", False)
                and (not self.options.get("kontextus") or self.context is not None)
                and self.cache_key == gyorsitotar.key(self.options)):
            self._check(turn)
            gyorsitotar.save(self.cache_key, rows)
        self._check(turn)
        self.lines.put(None)

    # --- szöveg
    def _recognize(self, turn):
        import numpy as np
        recognizer, joiner, before = self._recognizer(), Joiner(), ""
        recognizer.language = ""
        live = not self.options.get("video")
        language = self.options.get("nyelv")
        if live and language and language != "hu":
            self._translator().prepare(language)
        while turn == self.run:
            try:
                piece = self.pieces.get(timeout=0.3)
            except queue.Empty:
                if live and not self.paused:
                    self._sentences(joiner.late(self.now()))
                continue
            self._check(turn)
            if piece is None:
                self._sentences(joiner.flush())
                self._finish(turn)
                return
            started = time.monotonic()
            audio = np.concatenate(piece.frames)
            if self.options.get("zajszures"):
                audio = suppress_background(audio)
            text, language, spoken, _ = recognizer.hear(audio, self.options.get("nyelv", ""), self._direct,
                                                         catch_up=self._catch_up())
            self._check(turn)
            self.took = time.monotonic() - started
            whole, forced = text, piece.forced
            if before:
                text = without_overlap(before, text)
            before = whole if forced else ""
            if text:
                self._sentences(joiner.add(piece.start, piece.end, text, language, spoken, forced))
            elif not forced:
                self._sentences(joiner.flush())

    def _direct(self, language) -> bool:
        return language == "hu" or bool(self._translator().path(language))

    def _sentences(self, ready):
        for start, end, text, language, spoken in ready:
            self._pass_on(start, end, text, language, spoken)

    def _pass_on(self, start, end, text, language, spoken, translated=None):
        """Fordítás, kijelzés, és ha kell, a felolvasás sorába."""
        hungarian = language == "hu"
        if translated is None:
            translated = text if hungarian else self._translate(text, language, start, end)
        result = "" if hungarian and not self.options.get("magyart_is", False) else translated
        self._current()
        pending = getattr(self.local, "pending", None)
        if pending is not None:
            pending.append((start, end, text, language, spoken, translated))
        self.number += 1
        self._emit("mondat", n=self.number, kezdet=round(start, 2), veg=round(end, 2), nyelv=spoken, eredeti=text, magyar=result,
                  keses=0 if self.options.get("video") or self.cues is not None else round(self.now() - end, 2))
        if result and self.options.get("beszed"):
            parts = sentences(result) if not (self.options.get("video") or self.cues is not None) else [result]
            for part in parts:
                line = Line(self.number, start, end, part)
                if self.options.get("video") or self.cues is not None:
                    while start > self.position() + 15:
                        time.sleep(0.05)
                        self._current()
                    if self.options.get("beszed"):
                        key = self._voice_key()
                        line.sound = (key, self._voice().say(part, *key[1:]))
                self._current()
                self.lines.put(line)

    def _voice_key(self):
        return (self.options.get("hang"), float(self.options.get("sebesseg", 1.0)),
                float(self.options.get("hangero", 0.95)))

    # --- felolvasás
    def _speak(self, turn):
        timed = bool(self.options.get("video") or self.cues is not None)
        overflow, warned, following = Overflow(), 0.0, None
        while turn == self.run:
            line, following = following, None
            if line is None:
                try:
                    line = self.lines.get(timeout=0.3)
                except queue.Empty:
                    continue
            self._check(turn)
            if line is None:                              # a videó végéig minden elkészült
                self._emit("kesz")
                continue
            if not self.options.get("beszed"):            # közben felirat módra váltott
                continue
            reset = self.reset
            sound = None
            if timed:
                following = self._await(turn, line)
                if line.end + 2.0 < self.position():       # ez már elmúlt
                    continue
                if not self.options.get("beszed"):
                    continue
                key = self._voice_key()
                _, base, volume = key
                voice = self._voice()
                sound = line.sound[1] if line.sound and line.sound[0] == key else voice.say(line.text, base, volume)
                length = len(sound) / 2 / voice.rate
                room = (following.start if following is not None else line.end + 1.5) - self.position()
                tempo = max(0.01, self.options.get("tempo", 1.0))
                room /= tempo
                speed = fitted_speed(length * base, room, base, tempo) if length > room and self.options.get("auto_tempo", True) else base
            else:
                while self.paused:
                    time.sleep(0.05)
                    self._check(turn)
                now = self.now()
                if not overflow.keep(line, now):
                    if overflow.overloaded(now) and time.monotonic() - warned > 30:
                        warned = time.monotonic()
                        self.tell("figyelmeztet", szoveg="A felolvasás lemaradt, a régi mondatok kimaradnak.", tulterhelt=True)
                    continue
                _, base, volume = self._voice_key()
                voice = self._voice()
                speed = live_speed(now - line.end, base) if self.options.get("auto_tempo", True) else base
            if sound is None or speed != base:
                sound = voice.say(line.text, speed, volume)
            self._check(turn)
            if not sound or reset != self.reset:
                continue
            self._emit("beszel", be=True, n=line.number, keses=round((self.position() - line.start) if timed else self.now() - line.end, 2),
                      sebesseg=round(speed, 2))
            try:
                self.speaker.play(sound, voice.rate)
            finally:
                self._emit("beszel", be=False, n=line.number)

    def _await(self, turn, line):
        """Megvárja, míg a videó odaér a mondathoz. A következő mondatot is kiveszi, ha már elkészült: abból látszik,
        mennyi idő jut erre. Álló videónál nem kezd új mondatba."""
        following, last = None, False
        while True:
            if following is None and not last:
                try:
                    following = self.lines.get_nowait()
                    if following is None:                  # ez volt az utolsó mondat
                        last = True
                        self.lines.put(None)
                except queue.Empty:
                    pass
            if self.position() >= line.start - 0.12 and not self.halted:
                return following
            time.sleep(0.03)
            self._check(turn)

    # --- próbák
    def sample(self, options):
        """Hangpróba: csak a beszédhang töltődik be."""
        def work(_turn):
            from .beszedszintezis import Voice
            voice = self.model("hang", options["hang"], lambda: Voice(options["hang"]))
            self.tell("beszel", be=True, n=0)
            try:
                self.speaker.play(voice.say(options["szoveg"], float(options.get("sebesseg", 1)), float(options.get("hangero", 0.95))), voice.rate)
            finally:
                self.tell("beszel", be=False, n=0)
                self.tell("probavege")
        threading.Thread(target=self._guard, args=(work, self.run), name="tolmacs-proba", daemon=True).start()

    def measure(self, options):
        """Sebességpróba: a gép saját hangjával felolvasott mintát ismertet fel, hangszóró nélkül."""
        def work(_turn):
            import numpy as np
            from .beszedszintezis import Voice
            voice = Voice(options["hang"])
            raw = np.frombuffer(voice.say("Ez egy rövid próba. A Kapocs azt méri, milyen gyorsan érti meg a beszédet ezen a gépen."), "<i2") / 32768
            audio = np.interp(np.arange(0, len(raw), voice.rate / RATE), np.arange(len(raw)), raw).astype("float32")
            from .diagnosztika import free_vram_mb
            vram = free_vram_mb() if options.get("profil") else None
            recognizer = Recognizer(options["whisper"], options.get("eszkoz", "auto"))
            recognizer.hear(audio, "hu")                  # az első futás a bemelegítés
            took = []
            for _ in range(2):
                started = time.monotonic()
                recognizer.hear(audio, "hu")
                took.append(time.monotonic() - started)
            if not options.get("profil"):
                self.tell("sebesseg", arany=round(min(took) / (len(audio) / RATE), 4),
                          masodperc=round(min(took), 2), eszkoz=recognizer.device)
                return
            extra = {"vram": vram}
            if "en-hu" in options.get("forditok", {}):
                translator = Translator(options["forditok"], threads())
                translator.prepare("en")
                start = time.monotonic()
                result = translator.translate("This is a short test. We are measuring how quickly this computer can translate speech.", "en")
                extra["forditas"] = time.monotonic() - start
                if not result.strip():
                    raise ValueError("A próbafordítás üres.")
            else:
                result = "Ez egy rövid próba. A Kapocs azt méri, milyen gyorsan érti meg a beszédet ezen a gépen."
            start = time.monotonic()
            voice.say(result)
            extra["hangido"] = time.monotonic() - start
            extra["hossz"] = len(audio) / RATE
            self.tell("sebesseg", **extra, arany=round(min(took) / (len(audio) / RATE), 4), masodperc=round(min(took), 2), eszkoz=recognizer.device)
        threading.Thread(target=self._guard, args=(work, self.run), name="tolmacs-meres", daemon=True).start()

    def handle(self, message) -> bool:
        """Egy üzenet a Kapocstól. Hamis: ki kell lépni."""
        what = message.get("mit")
        if what == "indit":
            self.start(message["beallitas"])
        elif what == "beallit":
            self.options.update(message["beallitas"])
        elif what == "hely":
            going = bool(message.get("megy"))
            self.place = (float(message["hely"]), time.monotonic(), going)
            self.halted = not going and not message.get("vege")           # a film végén az utolsó mondatot még elmondja
            self.speaker.hold(self.halted)
            self.options["tempo"] = float(message.get("tempo", 1.0))
        elif what == "ugras":
            self.epoch = message.get("epoch", self.epoch)
            if "hangsav" in message and int(message["hangsav"]) != self.options.get("hangsav", 0):
                self.start({**self.options, "hangsav": int(message["hangsav"]), "kezdet": float(message["hely"])})
                return True
            self.seek(float(message["hely"]))
        elif what == "szunet":
            self.pause()
            if message.get("azonnal"):
                self.speaker.stop()
        elif what == "folytat":
            self.resume()
        elif what == "szinkron":
            self.epoch = message.get("epoch", self.epoch)
            self.resync()
        elif what == "hangproba":
            self.sample(message["beallitas"])
        elif what == "sebesseg":
            self.measure(message["beallitas"])
        elif what == "leallit":
            self.stop()
            self.tell("allapot", allapot="all")
        return what != "kilep"


def main():
    os.environ.setdefault("CT2_USE_MKL", "0")            # az MKL nélkül közel feleannyi memória kell, alig lassabban
    # A felismerő szálai alapból pörögve várnak egymásra: ha más program is dolgoztatja a gépet, egyetlen mondattal sem végeznek.
    # Alva várakozva terhelt gépen is tartják a tempót (24 leterhelt magnál 5 mp hang 2,7 mp), egyedül alig lassabbak.
    os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")
    # a könyvtárak üzenetei ne keveredjenek a válaszok közé
    out = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    os.dup2(2, 1)
    lock = threading.Lock()

    def tell(kind, **values):
        with lock:
            try:
                out.write(json.dumps({"mi": kind, **values}, ensure_ascii=False) + "\n")
            except (OSError, ValueError):                 # a Kapocs már nem hallgatja
                return
    try:
        os.nice(5)                                       # a videó lejátszása legyen az első
    except OSError:
        pass
    engine = Engine(tell)
    tell("allapot", allapot="kesz")
    for row in sys.stdin:
        try:
            if not engine.handle(json.loads(row)):
                break
        except (ValueError, KeyError, TypeError) as error:
            tell("hiba", szoveg="Érvénytelen kérés a tolmácsnak.", reszlet=f"{type(error).__name__}: {error}")
    engine.shutdown()
    out.flush()


if __name__ == "__main__":
    main()
