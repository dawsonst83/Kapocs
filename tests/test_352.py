"""Kapocs 3.5.2: Élő tolmács. Modell, internet és hangszóró nélkül: a háttérfolyamatot egy kis próbaprogram helyettesíti."""
import ast
import hashlib
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QMimeData, QPoint, QPointF, QSettings, Qt, QUrl

ROOT = Path(__file__).parents[1]
FOLDER = ROOT / "kapocs/tolmacs"


def wait(app, ready, seconds=8):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    assert ready()


# ---------------------------------------------------------------- beszédszakaszok
def _slice(chances, **kw):
    from kapocs.tolmacs.beszed_erzekeles import Slicer
    slicer, out = Slicer(**kw), []
    for n, chance in enumerate(chances):
        out += slicer.add(n, chance)
    return out + slicer.flush()


def _seconds(value, seconds):
    return [value] * round(seconds / 0.032)


def test_beszed_szunetnel_vag():
    out = _slice(_seconds(0, 1) + _seconds(.9, 3) + _seconds(0, 1) + _seconds(.9, 2) + _seconds(0, 1))
    assert len(out) == 2 and not any(p.forced for p in out)
    assert .6 < out[0].start < 1.01 and 4.0 < out[0].end < 4.4 and out[1].start > out[0].end
    assert len(_slice(_seconds(0, 1) + _seconds(.9, .15) + _seconds(0, 1))) == 0          # koppanás, nem beszéd
    assert _slice(_seconds(0, 5)) == []


def test_folyamatos_beszed_atfedessel():
    out = _slice(_seconds(.9, 20))
    assert len(out) >= 2 and all(p.end - p.start <= 8.1 for p in out) and out[0].forced
    assert .3 < out[0].end - out[1].start < .5                                          # ennyi van mindkettőben
    dip = _seconds(.9, 6.5) + _seconds(.1, .1) + _seconds(.9, 6)                        # rövid levegővétel a 8 másodpercen belül
    first = _slice(dip)[0]
    assert not first.forced and 6.3 < first.end < 6.9


def test_ismetlesek_szurese():
    from kapocs.tolmacs.felismero import is_ghost, without_loops, without_overlap
    assert without_overlap("we need to remove the four screws", "the four screws on the back.") == "on the back."
    assert without_overlap("hello there", "something else") == "something else"
    assert without_loops("no no no no no no no no").count("no") < 5
    assert is_ghost("Thanks for watching!", .9) and not is_ghost("We need to remove the screws.", .1)


# ---------------------------------------------------------------- időzítés
def test_elo_sebesseg_es_kihagyas():
    from kapocs.tolmacs.szinkron import FASTEST, Line, Overflow, fitted_speed, live_speed
    assert live_speed(1) == 1 and 1 < live_speed(6) < live_speed(9) == live_speed(60) == FASTEST
    assert live_speed(0, 1.2) == 1.2
    assert fitted_speed(3, 4) == 1 and fitted_speed(4.4, 4) == pytest.approx(1.1) and fitted_speed(20, 2) == fitted_speed(1, 0) == FASTEST
    queue = Overflow(limit=14)
    assert queue.keep(Line(1, 0, 10, "a"), 20) and not queue.overloaded(20)
    assert not any(queue.keep(Line(n, 0, 1, "a"), 20 + n) for n in range(3)) and queue.overloaded(24) and not queue.overloaded(200)


def test_mondatok_osszefuzese():
    from kapocs.tolmacs.szinkron import Joiner
    joiner = Joiner()
    assert joiner.add(0, 2, "The engine is", "en", "en") == []                           # befejezetlen: vár a folytatásra
    assert joiner.late(2.5) == [] and joiner.late(5)[0][2] == "The engine is"
    joiner.add(0, 2, "The engine is", "en", "en")
    done = joiner.add(2.3, 4, "very small. It works.", "en", "en")
    assert [d[2] for d in done] == ["The engine is very small.", "It works."] and done[0][0] == 0 and done[-1][1] == 4
    joiner.add(10, 11, "The engine is", "en", "en")
    assert [d[2] for d in joiner.add(11.2, 12, "Guten Tag.", "de", "de")] == ["The engine is", "Guten Tag."]      # nyelvváltásnál nem fűzi össze


def test_felolvashato_szoveg():
    from kapocs.tolmacs.beszedszintezis import spoken
    text = spoken("Kb. 12 kg, 50% és 800 $ (nevet)")
    assert "kilogramm" in text and "százalék" in text and "dollár" in text and "(" not in text


# ---------------------------------------------------------------- feliratok
SRT = "1\n00:00:01,000 --> 00:00:02,500\n<i>This is the first line</i>\nand it goes on.\n\n2\n00:01:00,000 --> 00:01:01,000\n{\\an8}We have the second.\n\n"


def test_felirat_olvasasa(tmp_path):
    from kapocs.tolmacs import felirat_olvaso as reader
    path = tmp_path / "film.srt"
    path.write_bytes(SRT.encode("utf-8-sig"))
    rows = reader.read(str(path))
    assert [(a, b) for a, b, _ in rows] == [(1.0, 2.5), (60.0, 61.0)] and "<i>" not in rows[0][2] and rows[1][2] == "We have the second."
    vtt = tmp_path / "film.vtt"
    vtt.write_text("WEBVTT\n\n00:01.000 --> 00:02.000 align:start\nEz a magyar szöveg és nem más.\n", encoding="utf-8")
    assert reader.read(str(vtt))[0][0] == 1.0
    old = tmp_path / "regi.srt"
    old.write_bytes("1\n00:00:01,000 --> 00:00:02,000\nőszi eső\n\n".encode("cp1250"))
    assert reader.read(str(old))[0][2] == "őszi eső"
    assert [reader.guess_language(t) for t in ("this is what we have and you are not", "das ist nicht der Hund und die Katze", "ez nem az, és van egy", "")] == ["en", "de", "hu", ""]
    with pytest.raises(RuntimeError, match="felirat nem olvasható"):
        reader.read(str(tmp_path / "nincs.srt"))


# ---------------------------------------------------------------- hangútvonal
def _node(number, name, **more):
    return {"id": number, "object.serial": 100 + number, "node.name": name, "media.class": "Stream/Output/Audio", "state": "running",
            **{k.replace("_", "."): v for k, v in more.items()}}


def test_hangforrasok():
    from kapocs.tolmacs import hangforras as sources
    listed = [_node(1, "Firefox", application_name="Firefox", application_process_binary="firefox", media_name="Motor – YouTube"),
              _node(2, "Firefox", application_name="Firefox", application_process_binary="firefox", media_name="AudioStream"),
              _node(3, "zene", application_name="VLC", application_process_binary="vlc") | {"state": "idle"},
              _node(4, "ertesites", application_name="Plasma", media_role="Notification"),
              _node(5, "kapocs_tolmacs_hang", application_name="Kapocs"),
              _node(6, "hangszoro") | {"media.class": "Audio/Sink"}]
    found = sources.programs(listed)
    assert [(s.key, s.title, s.detail, s.playing) for s in found] == [
        ("program:firefox", "Firefox", "Motor – YouTube", True), ("program:vlc", "VLC", "", False)]
    assert [n["id"] for n in sources.streams(listed, "program:firefox")] == [1, 2]
    assert [n["id"] for n in sources.streams(listed, sources.ALL)] == [1, 2, 3]              # a saját hangja és az értesítés soha


def test_utvonal_visszaallitasa(monkeypatch):
    from kapocs.tolmacs import pipewire
    calls, before = [], {"1": "", "2": "key:'target.object' value:'555' type:'Spa:Id'", "3": "key:'target.object' value:'77' type:'Spa:Id'"}

    def run(*args, timeout=5):
        calls.append(args)
        return before.get(args[1], "") if len(args) == 2 else ""
    monkeypatch.setattr(pipewire, "_run", run)
    route = pipewire.Route()
    sink = {**_node(50, route.name), "media.class": "Audio/Sink"}
    listed = [_node(1, "a"), _node(2, "b"), _node(3, "c"), sink, _node(51, route.name + "_ki"), {"id": 60, "object.serial": 555, "node.name": "usb"}]
    assert not route.found([]) and route.found(listed)
    assert route.follow(listed[:3], listed) == [1, 2, 3] and route.follow(listed[:3], listed) == []
    assert ("pw-metadata", "1", "target.object", "150", "Spa:Id") in calls
    again = [{**listed[0], "object.serial": 999}, *listed[1:]]                                # új hangfolyam a régi azonosítójával
    route.forget(again)
    assert route.follow(again[:3], again) == [1] and route.follow(again[:3], again) == []
    route.volume(.25)
    assert calls[-1][:3] == ("pw-cli", "set-param", "51") and "0.2500" in calls[-1][-1]      # csak a saját kimenetét halkítja
    calls.clear()
    route.release()
    assert set(calls) == {("pw-metadata", "-d", "1", "target.object"), ("pw-metadata", "2", "target.object", "555", "Spa:Id"),
                          ("pw-metadata", "-d", "3", "target.object")}                       # a 77-es kimenet már nem létezik
    assert not route.moved
    assert all(pipewire.own({"node.name": json.loads(command[command.index("-P") + 1])["node.name"]})
               for command in (pipewire.play_command(22050), pipewire.record_command("x")))
    # a nyelő eltűnésekor ne a mikrofonra álljon át; a mikrofonnál viszont ettől nem találná meg a forrást
    assert ["node.dont-fallback" in c[c.index("-P") + 1] for c in (pipewire.record_command("x"), pipewire.record_command("", False))] == [True, False]


def test_lejatszo_a_kapoccsal_egyutt_all_le(tmp_path):
    fake = tmp_path / "mpv"
    fake.write_text(f"#!/bin/sh\necho $$ > '{tmp_path}/pid'\nexec sleep 30\n")
    fake.chmod(0o755)
    code = ("import sys, time; from PyQt6.QtCore import QCoreApplication; from kapocs.tolmacs.lejatszo import Player\n"
            f"app = QCoreApplication([]); player = Player(None, 'film.mp4', '{tmp_path}'); print('kész', flush=True); app.exec()")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parent = subprocess.Popen([sys.executable, "-B", "-c", code], cwd=root, stdout=subprocess.PIPE,
                              env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"})
    try:
        assert parent.stdout.readline().strip() == "kész".encode()
        until = time.monotonic() + 5
        while not ((tmp_path / "pid").exists() and (tmp_path / "pid").read_text().strip()) and time.monotonic() < until:
            time.sleep(0.02)
        player = int((tmp_path / "pid").read_text())
        os.kill(player, 0)                                                                    # még fut
    finally:
        parent.kill()                                                                         # mint egy összeomlás
        parent.wait()
    until = time.monotonic() + 5
    while os.path.exists(f"/proc/{player}") and time.monotonic() < until:
        time.sleep(0.02)
    assert not os.path.exists(f"/proc/{player}")


def test_osszeomlas_utani_takaritas(monkeypatch):
    from kapocs.tolmacs import pipewire
    killed = []
    monkeypatch.setattr(pipewire.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    monkeypatch.setattr(pipewire, "_command", lambda pid: "pw-loopback --name kapocs_tolmacs_4194999" if pid == "777" else "másik program")
    dead = {"node.name": "kapocs_tolmacs_4194999", "application.process.id": 777}
    alive = {"node.name": f"kapocs_tolmacs_{os.getpid()}", "application.process.id": 778}
    foreign = {"node.name": "kapocs_tolmacs_4194998", "application.process.id": 779}         # ez a szám már másé
    assert pipewire.clean_up([dead, alive, foreign, {"node.name": "firefox"}]) == 1 and killed == [(777, 15)]


def test_halkitas_fokozatos():
    from kapocs.tolmacs.hangkevero import Ducker
    seen = []
    duck = Ducker(seen.append, low=.25, hold=.05)
    duck.speaking(True)
    end = time.monotonic() + 3
    while (not seen or seen[-1] > .25) and time.monotonic() < end:
        time.sleep(.01)
    assert seen[-1] == .25 and len(seen) >= 6 and seen == sorted(seen, reverse=True)
    duck.speaking(False)
    while seen[-1] < 1 and time.monotonic() < end:
        time.sleep(.01)
    assert seen[-1] == 1
    duck.speaking(True)
    time.sleep(.1)
    duck.close()
    assert seen[-1] == 1                                                                 # bárhol tart, az eredeti hangerő jön vissza


def test_mpris_szunet_es_ugras():
    from kapocs.tolmacs.lejatszo import Mpris
    answers = {"status": "Playing", "at": 10.0}

    def ask(*args):
        if args[-1] == "ListNames":
            return [[["org.mpris.MediaPlayer2.firefox", "org.mpris.MediaPlayer2.vlc", "más"]]]
        if "GetConnectionUnixProcessID" in args:
            return [[5 if "firefox" in args[-1] else 6]]
        assert args[1].endswith("firefox"), "csak a kiválasztott program lejátszóját kérdezi"
        return [answers["status"], answers["at"] * 1e6]
    player = Mpris(ask)
    assert player.check({5}, 0) == (False, False)
    answers["at"] = 11.0
    assert player.check({5}, 1) == (False, False)
    answers["at"] = 200.0
    assert player.check({5}, 2) == (False, True)
    answers["at"] = 20.0
    assert player.check({5}, 3) == (False, True)
    answers["status"] = "Paused"
    assert player.check({5}, 4) == (True, False)
    assert player.check({99}, 5) == (None, False)


# ---------------------------------------------------------------- a háttérfolyamat
class _Speaker:
    def __init__(self):
        self.said, self.held = [], False

    def play(self, sound, rate):
        self.said.append(sound)

    def hold(self, on):
        self.held = on

    def stop(self):
        pass


@pytest.fixture
def engine(monkeypatch):
    from kapocs.tolmacs import worker
    out = []
    one = worker.Engine(lambda kind, **values: out.append((kind, values)))
    one.speaker, one.out = _Speaker(), out
    voice = SimpleNamespace(rate=1000, say=lambda text, speed=1, volume=1: text.encode().ljust(20))
    monkeypatch.setattr(one, "_voice", lambda: voice)
    monkeypatch.setattr(one, "_translator", lambda: SimpleNamespace(translate=lambda text, _l: "HU " + text, path=lambda code: ["en"]))
    yield one
    one.stop()


def _until(ready, seconds=5):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        time.sleep(.01)
    assert ready()


def test_feliratbol_idozitve(engine, tmp_path):
    path = tmp_path / "f.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:02,000\nThis is the first one and it is good.\n\n2\n00:00:30,000 --> 00:00:31,000\nThis is the other one.\n\n"
                    "3\n00:05:00,000 --> 00:05:01,000\nThis is the last one.\n\n", encoding="utf-8")
    engine.handle({"mit": "indit", "beallitas": {"video": "x.mkv", "felirat": {"fajl": str(path)}, "beszed": True, "nyelv": "en"}})
    _until(lambda: len([o for o in engine.out if o[0] == "mondat"]) == 2)
    time.sleep(.2)
    assert not engine.speaker.said and len([o for o in engine.out if o[0] == "mondat"]) == 2      # csak kicsit jár előre, és megvárja a videót
    engine.handle({"mit": "hely", "hely": 1.0, "megy": True})
    _until(lambda: len(engine.speaker.said) == 1)
    engine.handle({"mit": "hely", "hely": 30.0, "megy": False})
    time.sleep(.2)
    assert len(engine.speaker.said) == 1 and engine.speaker.held                          # álló videónál nem kezd új mondatba
    engine.handle({"mit": "hely", "hely": 30.0, "megy": True})
    _until(lambda: len(engine.speaker.said) == 2)
    engine.handle({"mit": "ugras", "hely": 299.0})                                       # előre: a kihagyott rész mondatai nem jönnek
    engine.handle({"mit": "hely", "hely": 300.0, "megy": True})
    _until(lambda: ("kesz", {"epoch": 0}) in engine.out)
    assert b"last" in engine.speaker.said[-1] and len(engine.speaker.said) == 3


def test_ugras_betoltes_kozben(engine):
    engine.handle({"mit": "ugras", "hely": 12.0})
    assert engine.options["kezdet"] == 12.0 and not engine.out


def test_elo_szunet_es_ujraszinkron(engine):
    from kapocs.tolmacs.szinkron import Line
    engine.options = {"beszed": True}
    threading.Thread(target=engine._guard, args=(engine._speak, engine.run), daemon=True).start()
    engine.pause()
    for n in range(3):
        engine.lines.put(Line(n, engine.now(), engine.now(), f"{n}"))
    time.sleep(.2)
    assert not engine.speaker.said and engine.speaker.held
    engine.resync()                                                                     # a sor kiürül, a már kivett mondat is érvényét veszti
    engine.resume()
    time.sleep(.2)
    assert not engine.speaker.said and not engine.speaker.held


def test_magyar_beszed_kihagyasa(engine):
    engine.options = {"beszed": True}
    engine._pass_on(0, 1, "Ez magyar.", "hu", "hu")
    assert engine.out[-1][1]["magyar"] == "" and engine.lines.empty()
    engine.options["magyart_is"] = True
    engine._pass_on(0, 1, "Ez magyar.", "hu", "hu")
    assert engine.out[-1][1]["magyar"] == "Ez magyar." and engine.lines.qsize() == 1


def test_hibas_uzenet_nem_allitja_le(engine, tmp_path):
    engine.handle({"mit": "indit", "beallitas": {"video": "x.mkv", "felirat": {"fajl": str(tmp_path / "nincs.srt")}}})
    _until(lambda: engine.out[-1][0] == "hiba")
    assert engine.out[-1][1]["szoveg"] == "A felirat nem olvasható."


# ---------------------------------------------------------------- modellek
@pytest.fixture
def store_dir(tmp_path, monkeypatch):
    from kapocs.tolmacs import modellek
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "adat"))
    return modellek


def _install(modellek, *keys):
    """Késznek jelölt részek, tartalom nélkül."""
    for key in keys:
        modellek.folder(key).mkdir(parents=True, exist_ok=True)
        mark = {"valtozat": modellek.BY_KEY[key].version, "python": "%d.%d" % sys.version_info[:2]}
        modellek._marker(key).write_text(json.dumps(mark), encoding="utf-8")
        if key.startswith("hang-"):
            (modellek.folder(key) / "hang.onnx").touch()


def test_katalogus(store_dir):
    groups = {g for g, _ in store_dir.GROUPS}
    assert len(store_dir.BY_KEY) == len(store_dir.MODELS) and set(store_dir.BASIC) <= set(store_dir.BY_KEY)
    for m in store_dir.MODELS:
        assert m.group in groups and m.licence and m.source.startswith("https://") and m.version and m.size > 0 and m.room > 0
        for f in m.files:
            assert f.url.startswith("https://") and f.size > 0 and "/" not in f.name
            assert re.fullmatch(r"[0-9a-f]{64}|git:[0-9a-f]{40}", f.check) or m.inside, "minden letöltés ellenőrizhető"
        for _, check in m.inside:
            assert re.fullmatch(r"[0-9a-f]{64}", check)
    assert not store_dir.installed("felismeres") and store_dir.translators() == {} and store_dir.used() == 0


def test_modell_allapota(store_dir):
    assert store_dir.state("whisper-small") == "" and not store_dir.usable("motor")
    _install(store_dir, "motor", "whisper-small", "en-hu")
    assert store_dir.state("whisper-small") == "kesz" and store_dir.translators() == {"en-hu": str(store_dir.folder("en-hu"))}
    _install(store_dir, "en-hu-pontos")
    assert store_dir.translators()["en-hu"].endswith("pontos")
    store_dir._marker("whisper-small").write_text('{"valtozat": "regi"}', encoding="utf-8")
    assert store_dir.state("whisper-small") == "regi" and store_dir.usable("whisper-small")          # frissítésig használható
    store_dir._marker("motor").write_text(json.dumps({"valtozat": store_dir.BY_KEY["motor"].version, "python": "3.1"}), encoding="utf-8")
    assert store_dir.state("motor") == "regi" and not store_dir.usable("motor")                       # más Pythonhoz készült
    store_dir.remove("whisper-small")
    assert store_dir.state("whisper-small") == "" and not store_dir.folder("whisper-small").exists()


@pytest.fixture
def site():
    """Kis fájlkiszolgáló, amely tud folytatni, és kérésre a felénél megszakítja a kapcsolatot."""
    data, asked = bytes(range(256)) * 4000, []

    class Handler(http.server.BaseHTTPRequestHandler):
        cut = False

        def do_GET(self):
            wanted = self.headers.get("Range")
            asked.append(wanted)
            start = int(wanted[6:-1]) if wanted and self.headers.get("If-Range") == '"v1"' else 0
            body = data[start:]
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("ETag", '"v1"')
            self.end_headers()
            if Handler.cut and not start:
                body = body[:len(body) // 2]
            self.wfile.write(body)

        def log_message(self, *_):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield SimpleNamespace(url=f"http://127.0.0.1:{server.server_port}/modell", data=data, asked=asked, handler=Handler)
    server.shutdown()
    server.server_close()


def test_letoltes_folytatasa(store_dir, site, tmp_path):
    site.handler.cut = True
    file = store_dir.File(site.url, "m.bin", len(site.data), hashlib.sha256(site.data).hexdigest())
    steps = []
    done = store_dir.fetch(file, tmp_path / "le", steps.append, lambda: False)
    assert done.read_bytes() == site.data and sum(steps) == len(site.data)
    assert site.asked[0] is None and site.asked[1].startswith("bytes=")                  # a megszakadás után onnan kérte
    assert [f.name for f in (tmp_path / "le").iterdir()] == ["m.bin"]


def test_megszakitas_es_serult_fajl(store_dir, site, tmp_path):
    file = store_dir.File(site.url, "m.bin", len(site.data), "0" * 64)
    seen = []
    with pytest.raises(store_dir.Cancelled):
        store_dir.fetch(file, tmp_path / "le", seen.append, lambda: sum(seen) > 300000)
    assert 300000 < (tmp_path / "le/m.bin.part").stat().st_size < len(site.data)          # innen folytatható
    with pytest.raises(RuntimeError, match="sérült"):
        store_dir.fetch(file, tmp_path / "le", lambda n: None, lambda: False)
    assert site.asked[-1].startswith("bytes=") and not list((tmp_path / "le").iterdir())


def test_telepites_a_helyere(store_dir, site, monkeypatch):
    check = hashlib.sha256(site.data).hexdigest()
    model = store_dir.Model("hang-anna", "hang", "Anna", len(site.data), len(site.data), "CC0", "https://pelda.hu", "v1",
                            (store_dir.File(site.url, "hang.onnx", len(site.data), check),))
    monkeypatch.setitem(store_dir.BY_KEY, "hang-anna", model)
    store_dir.Install(model).run()
    assert store_dir.state("hang-anna") == "kesz" and (store_dir.folder("hang-anna") / "hang.onnx").read_bytes() == site.data
    assert store_dir.leftovers() == 0
    monkeypatch.setattr(store_dir.shutil, "disk_usage", lambda _p: SimpleNamespace(free=1000))
    with pytest.raises(RuntimeError, match="Kevés a szabad hely"):
        store_dir.Install(model).run()
    monkeypatch.undo()


def test_forditomodellhez_motor_kell(store_dir):
    with pytest.raises(RuntimeError, match="motorját"):
        store_dir.Install(store_dir.BY_KEY["en-hu"]).run()


def test_letoltesi_sor(app, store_dir, monkeypatch):
    from kapocs.tolmacs import modell_kezelo
    gate, order = threading.Event(), []

    class Install:
        def __init__(self, model, progress):
            self.model, self.progress, self.stopped = model, progress, False

        def cancel(self):
            self.stopped = True
            gate.set()

        def run(self):
            order.append(self.model.key)
            self.progress(5, 10, "Letöltés…")
            gate.wait(5)
            if self.stopped:
                raise store_dir.Cancelled
    monkeypatch.setattr(store_dir, "Install", Install)
    jobs, over = modell_kezelo.Downloads(), []
    jobs.finished.connect(lambda key, problem: over.append((key, problem)))
    jobs.add(["motor", "whisper-tiny"])
    jobs.add(["motor"])
    wait(app, lambda: jobs.now[0] == 5)
    assert jobs.busy == "motor" and jobs.queue == ["whisper-tiny"]
    jobs.cancel("motor")
    wait(app, lambda: over)
    assert over[0][0] == "motor" and "Megszakítva" in over[0][1] and not jobs.queue and not jobs.busy       # motor nélkül a többi sem mehet
    jobs.add(["whisper-tiny", "whisper-base"])
    wait(app, lambda: len(over) == 3)
    assert order == ["motor", "whisper-tiny", "whisper-base"] and [o[1] for o in over[1:]] == ["", ""]


# ---------------------------------------------------------------- beállítások
@pytest.fixture
def store(tmp_path):
    return QSettings(str(tmp_path / "proba.ini"), QSettings.Format.IniFormat)


def test_beallitasok_alapertekei(store):
    from kapocs.tolmacs.beallitasok import BOTH, DEFAULTS, SUBTITLE, VOICE, Options
    o = Options(store)
    assert all(o[key] == value for key, value in DEFAULTS.items())
    assert not o["mikrofon"] and not o["elozmeny"] and o["mod"] == BOTH and o["eredeti"] == 25 and o["magyar"] == 95
    for key, bad, good in (("eredeti", 500, 100), ("sebesseg", 1, 70), ("mod", "rossz", BOTH), ("szin", "x", "#FFFFFF"), ("magyar", "abc", 95)):
        store.setValue("tolmacs/" + key, bad)
        assert o[key] == good
    o["mod"] = SUBTITLE
    assert o.shows and not o.speaks
    o["mod"] = VOICE
    assert o.speaks and not o.shows


def test_ajanlott_modell():
    from kapocs.tolmacs.diagnosztika import recommended
    assert recommended("small", .02, 30000) == "large-v3" and recommended("small", .02, 1500) == "small"
    assert recommended("small", .3, 30000) == "small" and recommended("small", 3, 30000) == "tiny"


# ---------------------------------------------------------------- vezérlő egy próba-háttérfolyamattal
WORKER = """
import json, sys
def tell(kind, **v): print(json.dumps({"mi": kind, **v}), flush=True)
tell("allapot", allapot="kesz")
for row in sys.stdin:
    m = json.loads(row); print(row.strip(), file=sys.stderr, flush=True)
    if m["mit"] == "indit":
        tell("allapot", allapot="betolt", eszkoz="CPU"); tell("allapot", allapot="figyel")
        print("nem json", flush=True)
        tell("mondat", n=1, kezdet=1.0, veg=2.0, nyelv="en", eredeti="Hello there.", magyar="Üdv!", keses=1.2)
        tell("beszel", be=True, n=1, keses=1.5); tell("beszel", be=False, n=1)
    elif m["mit"] == "hangproba": tell("probavege")
    elif m["mit"] == "szinkron": sys.exit(3)
    elif m["mit"] == "kilep": break
"""


@pytest.fixture
def control(app, store, store_dir, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QWidget
    from kapocs.tolmacs import vezerlo
    script = tmp_path / "worker.py"
    script.write_text(WORKER, encoding="utf-8")
    monkeypatch.setattr(vezerlo, "WORKER", script)
    monkeypatch.setattr(store_dir, "python", lambda: sys.executable)
    stopped = []

    class Follower:
        def __init__(self, key, tell, output=""):
            self.key, self.tell, self.route = key, tell, SimpleNamespace(volume=lambda v: None)

        def start(self):
            self.tell("kesz", "nyelo")

        def stop(self):
            stopped.append(self.key)
    monkeypatch.setattr(vezerlo, "Follower", Follower)
    window = QWidget()
    one = vezerlo.Vezerlo(SimpleNamespace(window=window, settings=store, locked=False))
    one.stopped, one.keep, one.sent = stopped, window, lambda: [json.loads(r) for r in one._log().read_text(encoding="utf-8").splitlines()]
    yield one
    one.shutdown()


def test_vezerlo_futasa(app, control):
    from kapocs.tolmacs import vezerlo
    lines, subs = [], []
    control.line.connect(lines.append)
    control.subtitle.connect(lambda *a: subs.append(a))
    assert control.process is None and control.state == vezerlo.OFF and control.usage() is None          # kikapcsolva semmi nem fut
    control.start(source="program:firefox")
    wait(app, lambda: control.delay is not None)
    assert control.state == vezerlo.RUNNING and control.device == "CPU" and lines[0]["magyar"] == "Üdv!" and subs[-1][:2] == ("Hello there.", "Üdv!")
    first = control.sent()[0]["beallitas"]
    assert first["forras"] == "nyelo" and first["nyelo"] is True and control.usage()[1] > 0
    control.pause()
    wait(app, lambda: any(m["mit"] == "szunet" and m["azonnal"] for m in control.sent()))
    control.follower.tell("all", True)                                                                    # közben a videót is megállítják
    control.follower.tell("all", False)
    app.processEvents()
    assert control.state == vezerlo.PAUSED                                                                # a felhasználó szünete erősebb
    control.pause()
    assert control.state == vezerlo.RUNNING
    control.stop()
    assert control.state == vezerlo.OFF and control.stopped == ["program:firefox"] and subs[-1] == ("", "", 0.0) and control.path is None
    assert not (control._log().parent / "elozmenyek").exists()                                            # magától semmit nem ment


def test_vezerlo_osszeomlas(app, control):
    from kapocs.tolmacs import vezerlo
    control.start(source="program:vlc")
    wait(app, lambda: control.state == vezerlo.RUNNING)
    control.resync()                                                                                      # a próbaprogram ettől kilép
    wait(app, lambda: control.problem)
    assert "váratlanul leállt" in control.problem and control.state == vezerlo.OFF and control.stopped == ["program:vlc"]
    control.start(source="program:vlc")
    wait(app, lambda: control.state == vezerlo.RUNNING)
    assert not control.problem


def test_vezerlo_hibas_utvonal(app, control):
    from kapocs.tolmacs import vezerlo
    control.start(source="program:vlc")
    control.follower.tell("hiba", "A virtuális hangútvonal nem készült el.")
    wait(app, lambda: control.problem)
    assert control.state == vezerlo.OFF and control.process is None


def test_elozmeny_csak_keresre(app, control):
    control.options["elozmeny"] = True
    control.start(source="program:vlc")
    path = control.path
    wait(app, lambda: control.delay is not None)
    control.stop()
    assert path.read_text(encoding="utf-8") == "EN  Hello there.\nHU  Üdv!\n\n" and path.stat().st_mode & 0o077 == 0


def test_hianyzo_reszek(control, store_dir):
    assert control.missing() == ["motor", "whisper-small", "en-hu-pontos", "hang-anna"]
    assert control.missing(subtitle=True) == ["motor", "en-hu-pontos", "hang-anna"]
    control.options["mod"] = "felirat"
    control.options["nyelv"] = "de"
    assert control.missing() == ["motor", "whisper-small", "de-hu"]
    control.options["nyelv"] = "it"
    assert control.missing(subtitle=True) == ["motor", "en-hu-pontos", "it-en"]
    _install(store_dir, "motor", "whisper-base", "en-hu", "hang-berta")
    control.options["nyelv"], control.options["mod"] = "", "mindketto"
    assert control.missing() == [] and control.options["whisper"] == "whisper-base" and control.options["hang"] == "hang-berta"


# ---------------------------------------------------------------- ablakok
@pytest.fixture
def windows(app, control, store_dir, monkeypatch):
    """A tolmács gazdája a próbavezérlővel, valódi ablakokkal."""
    from kapocs import osszetevok
    from kapocs.tolmacs import ablak
    notes = []
    monkeypatch.setattr(ablak, "Vezerlo", lambda ctrl: control)
    monkeypatch.setattr(ablak.pipewire, "nodes", lambda text=None: [])
    monkeypatch.setattr(osszetevok, "ensure", lambda *a: True)
    ctrl = control.ctrl
    ctrl.notify, ctrl.interpreter_changed, ctrl.notes = lambda *a: notes.append(a), lambda: None, notes
    owner = ablak.Tolmacs(ctrl)
    monkeypatch.setattr(owner, "_floater", lambda: None)
    yield owner
    owner.downloads.shutdown()
    for name in ("mini", "subtitle", "look", "models", "window"):
        owner._close(name)
    app.processEvents()


def test_hianyzo_modell_felajanlasa(app, windows, monkeypatch):
    from kapocs.tolmacs import ablak
    asked, added = [], []
    monkeypatch.setattr(ablak, "ask_for", lambda parent, keys: asked.append(keys) or len(asked) > 1)
    monkeypatch.setattr(windows.downloads, "add", added.append)
    windows.show()
    windows.start("program:firefox")
    assert asked == [["motor", "whisper-small", "en-hu-pontos", "hang-anna"]] and not added and not windows.engine.running      # „Most nem”
    windows.start("program:firefox")
    assert added == [asked[0]] and windows.models.isVisible() and not windows.engine.running          # a letöltés végén sem indul el magától


def test_modellek_ablaka(app, windows, store_dir, monkeypatch):
    from kapocs.tolmacs import modell_kezelo
    _install(store_dir, "motor", "hang-anna")
    windows.open_models()
    rows = windows.models.rows
    assert set(rows) == set(store_dir.BY_KEY)
    assert rows["hang-anna"].play.isEnabled() and not rows["hang-berta"].play.isEnabled() and rows["whisper-tiny"].play.isHidden()
    assert "Telepítve" in rows["motor"].state.text() and rows["whisper-tiny"].act.text() == "Letöltés" and "MIT" in rows["whisper-tiny"].about.text()
    asked = []
    monkeypatch.setattr(modell_kezelo, "confirm", lambda parent, text, **kw: asked.append(text) or False)
    added = []
    monkeypatch.setattr(windows.downloads, "add", added.append)
    rows["cuda"].act.click()
    assert "NVIDIA" in asked[0] and not added                                             # a zárt licencet előbb el kell fogadni
    rows["hang-anna"].drop.click()
    assert len(asked) == 2 and store_dir.state("hang-anna") == "kesz"
    needed = modell_kezelo.Needed(None, ["motor", "hang-anna"])
    texts = " ".join(label.text() for label in needed.findChildren(modell_kezelo.QLabel))
    assert "GPL-3.0" in texts and "pypi.org" in texts and "153 MB" in texts
    needed.deleteLater()


def test_ablak_es_lebego_reszei(app, windows, store_dir):
    _install(store_dir, "motor", "whisper-small", "en-hu-pontos", "hang-anna")
    windows.show()
    window = windows.window
    window._fill_sources([SimpleNamespace(key="program:firefox", title="Firefox", detail="Motor")])
    assert window.source.currentData() == "program:firefox" and window.source.currentText() == "Firefox – Motor"
    assert not window.stop.isEnabled() and windows.mini is None
    window.go.click()
    wait(app, lambda: windows.engine.delay is not None)
    assert windows.mini.isVisible() and windows.mini.status() == "1,5 mp" and window.stop.isEnabled() and not window.source.isEnabled()
    assert windows.subtitle.isVisible() and (windows.subtitle.original, windows.subtitle.text) == ("Hello there.", "Üdv!")
    assert "Hello there." in window.text.toPlainText() and "Offline" in window.foot.text()
    window.close()
    assert windows.engine.running                                                         # az ablak bezárása nem állítja le
    windows.mini_action("elrejt")
    assert windows.mini is None and windows.engine.running
    windows.hidden = False
    windows._changed()
    windows.mini_action("szunet")
    assert windows.mini.status() == "szünet"
    windows.set_look("lebego", False)
    assert windows.subtitle is None and not window.options["lebego"]
    windows.mini_action("allj")
    assert windows.mini is None and not windows.engine.running


def test_felirat_helye_es_sorai(app, windows):
    windows._show_subtitle("The original sentence.", "Egy nagyon hosszú mondat. " * 30, 5, sample=True)
    one = windows.subtitle
    size = one.screen().geometry().size()
    assert one.width() <= size.width() and len([r for r in one.lines if not r[1]]) == 3
    assert abs(one.spot.x() + one.width() / 2 - size.width() / 2) <= 1 and one.spot.y() + one.height() < size.height()
    bottom = one.spot.y() + one.height()
    windows._show_subtitle("", "Rövid.", 5, sample=True)
    assert one.spot.y() + one.height() == bottom                                          # az alja a helyén marad

    def mouse(kind, x, y):
        from PyQt6.QtGui import QMouseEvent
        event = QMouseEvent(kind, QPointF(x, y), QPointF(x, y), Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        {QMouseEvent.Type.MouseButtonPress: one.mousePressEvent, QMouseEvent.Type.MouseMove: one.mouseMoveEvent,
         QMouseEvent.Type.MouseButtonRelease: one.mouseReleaseEvent}[kind](event)
    from PyQt6.QtCore import QEvent
    before = QPoint(one.spot)
    mouse(QEvent.Type.MouseButtonPress, 10, 10)
    mouse(QEvent.Type.MouseMove, 10, -190)
    assert one.ghost is not None and one.spot == before                                   # húzás közben az árnyék mutatja
    mouse(QEvent.Type.MouseButtonRelease, 10, -190)
    assert one.spot == before + QPoint(0, -200) and one.ghost is None
    windows._show_subtitle("", "Egy másik mondat.", 5, sample=True)
    assert one.spot.y() + one.height() == bottom - 200                                    # a húzott helyét megjegyzi


def test_mikrofon_alapbol_tiltva(app, windows, monkeypatch):
    from kapocs.tolmacs import ablak
    windows.show()
    window = windows.window
    window._fill_sources([])
    answers = []
    monkeypatch.setattr(ablak, "confirm", lambda *a, **kw: answers.append(a[1]) or len(answers) > 1)
    windows.start("mikrofon")
    assert not windows.engine.running
    for allowed in (False, True):
        window.source.setCurrentIndex(window.source.findData("mikrofon"))
        window._source_chosen()
        assert windows.options["mikrofon"] is allowed
        window.reading = False
        window._fill_sources([])
    assert "alapból ki van kapcsolva" in answers[0]


def test_zarolas_kozben(app, windows, store_dir):
    _install(store_dir, "motor", "whisper-small", "en-hu-pontos", "hang-anna")
    windows.show()
    windows.start("program:firefox")
    wait(app, lambda: windows.engine.delay is not None)
    windows.lock()
    assert windows.engine.running and windows.mini.isVisible() and not windows.window.isVisible() and not windows.window.text.toPlainText()
    windows.engine.stop()
    windows.options["mikrofon"] = True
    windows.start("mikrofon")
    wait(app, lambda: windows.engine.delay is not None)
    windows.lock()
    assert not windows.engine.running                                                     # zárolva a mikrofon nem figyelhet


def test_video_kerdese(app, windows, tmp_path, monkeypatch):
    from kapocs.tolmacs import ablak
    film = tmp_path / "Film.mkv"
    film.touch()
    (tmp_path / "Film.en.srt").write_text(SRT, encoding="utf-8")
    (tmp_path / "Masik.srt").write_text(SRT, encoding="utf-8")
    monkeypatch.setattr(ablak, "has_player", lambda: True)
    monkeypatch.setattr(ablak.felirat_olvaso, "tracks", lambda path: [(0, "eng", "")])
    got = []
    windows._subtitles.disconnect()
    windows._subtitles.connect(lambda path, found: got.append(found))
    windows.open_film(str(film))
    wait(app, lambda: got)
    assert got[0] == [("Film.en.srt", {"fajl": str(tmp_path / "Film.en.srt")}), ("Beágyazott felirat – eng", {"fajl": str(film), "sav": 0})]
    question = ablak.FilmQuestion(None, str(film), got[0])
    assert question.box.count() == 3 and question.box.currentData()["fajl"].endswith("en.srt") and question.box.itemData(2) is None
    question.deleteLater()
    windows.show()
    windows.open_film(str(tmp_path / "kep.png"))
    assert "nem videófájl" in windows.window.note.text() and len(got) == 1
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(film))])
    assert windows.window._dropped(SimpleNamespace(mimeData=lambda: mime)) == str(film)


# ---------------------------------------------------------------- beépülés a Kapocsba
def test_indulaskor_nem_toltodik_be(shared_ctrl):
    assert shared_ctrl.interpreter is None and not shared_ctrl.interpreting
    code = "import sys; import PyQt6.QtWebEngineWidgets, kapocs.main; print([m for m in sys.modules if m.startswith('kapocs.tolmacs')])"
    import subprocess
    out = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60, check=True)
    assert out.stdout.strip() == "[]"


def test_belepesi_pontok(shared_ctrl, app, monkeypatch, tmp_path):
    from kapocs.main import command_from_argv
    film = tmp_path / "a.mp4"
    film.touch()
    assert command_from_argv(["--tolmacs"]) == ("interpreter", []) and command_from_argv(["--tolmacs", str(film)]) == ("interpreter", [str(film)])
    opened = []
    monkeypatch.setattr(shared_ctrl, "open_interpreter", lambda film="": opened.append(film))
    shared_ctrl.handle_command("interpreter", [str(film)])
    shared_ctrl.window.interpreter_btn.click()
    assert opened == [str(film), ""]
    from kapocs.tolmacs.jelzes import listening_icon
    assert listening_icon(shared_ctrl.app_icon).pixmap(48).toImage() != shared_ctrl.app_icon.pixmap(48).toImage()
    button = shared_ctrl.window.interpreter_btn
    pictures = []
    for on in (True, False):
        monkeypatch.setattr(type(shared_ctrl), "interpreting", on)
        shared_ctrl.interpreter_changed()
        assert button.live == on
        pictures.append(button.grab().toImage())
    assert pictures[0] != pictures[1]                                                         # figyelés közben piros pont van rajta


def test_kikapcsolhato(shared_ctrl):
    from kapocs.beallitasok import SettingsDialog
    st = shared_ctrl.settings
    old = {key: st.value(key) for key in st.allKeys()}
    try:
        dialog = SettingsDialog(shared_ctrl)
        assert dialog.interpreter.isChecked() and not dialog.interpreter_mic.isChecked()
        dialog.interpreter.setChecked(False)
        dialog.save()
        dialog.deleteLater()
        shared_ctrl.window.update_sidebar()
        assert shared_ctrl.window.interpreter_btn.isHidden()
        shared_ctrl.open_interpreter()
        assert shared_ctrl.interpreter is None
    finally:
        for key in set(st.allKeys()) - set(old):
            st.remove(key)
        for key, value in old.items():
            st.setValue(key, value)
        shared_ctrl.window.update_sidebar()


def _said(path):
    """A felületre szánt szövegek: a tr() hívások, a hibák és a katalógus."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = getattr(node.func, "id", "") or getattr(node.func, "attr", "")
            if name in ("tr", "RuntimeError", "QLabel", "QCheckBox", "QPushButton", "_say", "button", "line", "setToolTip", "addAction"):
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        yield arg.value


@pytest.mark.parametrize("language", ["en", "de"])
def test_minden_szoveg_le_van_forditva(language):
    from kapocs.tolmacs import beallitasok, modellek
    texts = json.loads((ROOT / f"kapocs/ui_{language}.json").read_text(encoding="utf-8"))
    said = {t for path in FOLDER.glob("*.py") for t in _said(path)}
    said |= {name for rows in (beallitasok.MODES, beallitasok.LANGUAGES, beallitasok.DEVICES, beallitasok.COLORS, beallitasok.BACKS) for _, name in rows}
    said |= {s[1] for s in beallitasok.SIZES} | {t for m in modellek.MODELS for t in (m.title, m.note, m.licence)} | {t for _, t in modellek.GROUPS}
    names = {"Anna", "Berta", "Imre", "MIT", "megszakadt", "Whisper Tiny", "Whisper Base", "Whisper Small", "Whisper Medium", "Whisper Large"}
    missing = [t for t in said if re.search(r"[A-Za-zÁ-ű]{2}", t) and t not in texts and t.strip() not in texts and t not in names
               and not t.startswith(("MIT (", "<"))]
    assert not missing


def test_inditas_idokorlat_utan_egyszer(app, control):
    calls = []
    control.player = SimpleNamespace(play=lambda: calls.append(True))
    try:
        control.waiting = True
        control.gate.start(10)
        wait(app, lambda: calls, 1)
        control._open_gate()
        assert calls == [True]
    finally:
        control.player = None


def test_tekeres_kozben_keszulo_forditas(engine, monkeypatch):
    begun, finish = threading.Event(), threading.Event()

    def slow(text, language):
        begun.set()
        finish.wait(2)
        return "régi"

    monkeypatch.setattr(engine, "_translator", lambda: SimpleNamespace(translate=slow))
    engine.options = {"video": "x", "nyelv": "en"}
    engine.ready = True
    engine.cues = [(1, 3, "old"), (500, 502, "next")]
    old = threading.Thread(target=engine._guard, args=(engine._read_cues, engine.run, engine.cues), daemon=True)
    old.start()
    assert begun.wait(1)
    engine.handle({"mit": "ugras", "hely": 100, "epoch": 1})
    finish.set()
    old.join(1)
    assert not old.is_alive() and not engine.out


def test_hang_elore_egyszer(engine, monkeypatch):
    calls = []
    voice = SimpleNamespace(rate=1000, say=lambda text, *_: calls.append(text) or bytes(200))
    monkeypatch.setattr(engine, "_voice", lambda: voice)
    engine.options = {"video": "x", "beszed": True, "hang": "teszt"}
    engine._pass_on(5, 7, "hello", "en", "en")
    assert calls == ["HU hello"] and not engine.speaker.said
    engine.handle({"mit": "hely", "hely": 5, "megy": True})
    threading.Thread(target=engine._guard, args=(engine._speak, engine.run), daemon=True).start()
    _until(lambda: engine.speaker.said)
    assert len(calls) == 1


def test_felirat_lista_es_regi_uzenet(control):
    control.rows = [(n, n + 1, str(n), "hu") for n in range(1001)]
    control._moved(999, True, 1)
    assert len(control.rows) == 3 and control.shown[0] == 999
    control.epoch = 1
    control._message({"mi": "mondat", "epoch": 0})
    assert len(control.rows) == 3


def test_motor_hibas_csere_visszaall(store_dir, monkeypatch):
    _install(store_dir, "motor")
    old = store_dir.folder("motor")
    (old / "regi").touch()
    new = old.parent / "uj"
    new.mkdir()
    rename = Path.rename

    def fail(path, dest):
        if path == new:
            raise OSError("csere sikertelen")
        return rename(path, dest)

    monkeypatch.setattr(Path, "rename", fail)
    with pytest.raises(OSError, match="csere sikertelen"):
        store_dir.Install(store_dir.BY_KEY["motor"])._finish(new)
    assert (old / "regi").exists() and store_dir.usable("motor")


def test_hangsav_valtas(control, monkeypatch):
    sent = []
    monkeypatch.setattr(control, "_send", lambda **kw: sent.append(kw))
    control.player = SimpleNamespace(at=12.5)
    control.request = {"felirat": None}
    try:
        control._audio_changed(2)
        assert sent[-1] == {"mit": "ugras", "hely": 12.5, "epoch": 1, "hangsav": 2}
        control.request["felirat"] = {"fajl": "a.srt"}
        control._audio_changed(1)
        assert len(sent) == 1
    finally:
        control.player = None


def test_szovegkornyezet_elozmeny_es_tartalek(engine):
    seen = []

    def translate(text, previous, glossary, live, language, draft):
        assert draft == "HU " + text
        seen.append((text, previous, glossary, live))
        return "" if text == "hiba" else "fordítás"

    engine.context = SimpleNamespace(translate=translate)
    engine.options = {"szotar": "bank = part"}
    for n in range(4):
        assert engine._translate(str(n), "en", n, n + 1) == "fordítás"
    assert seen[-1] == ("3", ["1", "2"], "bank = part", True)
    engine._translate("új", "en", 25, 26)
    assert seen[-1][1] == []
    engine._translate("más", "de", 26, 27)
    assert seen[-1][1] == []
    assert engine._translate("hiba", "de", 27, 28) == "HU hiba"
    assert engine._translate("utána", "de", 28, 29) == "HU utána"
    assert seen[-1][0] == "hiba"


def test_szotar_szoegyezes():
    from kapocs.tolmacs.szovegkornyezet import terms_for
    assert terms_for("Long TRUNKS!", "trunk = törzs\ntrunks = ormány\nrossz") == {"trunks": "ormány"}


def test_qwen_valaszthato(control, store_dir):
    assert "qwen4b" not in control.missing()
    control.options["kontextus"] = True
    assert "qwen4b" in control.missing()
    _install(store_dir, "qwen4b")
    assert "qwen4b" not in control.missing()
    assert "en-hu-pontos" in control.missing()


def test_forditovalaszto(windows, monkeypatch):
    from PyQt6.QtWidgets import QInputDialog
    windows.show()
    w = windows.window
    assert not w.glossary.isEnabled()
    w.pairs.setCurrentIndex(1)
    w.pairs.activated.emit(1)
    assert w.options["kontextus"] and w.glossary.isEnabled()
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *args: ("bank = part", True))
    w.glossary.click()
    assert w.options["szotar"] == "bank = part"
    w.pairs.setCurrentIndex(0)
    w.pairs.activated.emit(0)
    assert not w.options["kontextus"] and not w.glossary.isEnabled()


def test_korlatozott_szalszam(monkeypatch):
    from kapocs.tolmacs import diagnosztika
    for cpus, wanted in ((1, 1), (2, 2), (4, 2), (12, 6), (24, 8)):
        monkeypatch.setattr(os, "sched_getaffinity", lambda _, n=cpus: set(range(n)))
        assert diagnosztika.threads() == wanted
        assert diagnosztika.threads("eco") == min(cpus, 2)


def test_kulso_csend_felolvasaskor():
    np = pytest.importorskip("numpy")
    from kapocs.tolmacs.beszedszintezis import trim_edges
    sound = np.zeros(1100, dtype="float32")
    sound[200:250] = .05
    sound[850:900] = -.05
    assert np.array_equal(trim_edges(sound, 1000), sound[135:995])
    assert np.array_equal(trim_edges(sound[200:900], 1000), sound[200:900])
    assert len(trim_edges(np.zeros(50), 1000)) == 50


def test_szamok_vedelme():
    from kapocs.tolmacs.szovegkornyezet import checked_result
    source = "It costs 12 euros."
    draft = "12 euróba kerül."
    assert checked_result(source, draft, "20 euró.") == draft
    assert checked_result(source, draft, "12 euró.") == "12 euró."
    assert checked_result(source, draft, "12 vagy 30 euró.") == draft
    assert checked_result(source, draft, "") == draft


def test_automatikus_felzarkozas(engine):
    engine.options = {"eszkoz": "auto"}
    engine.pieces.put("a")
    assert not engine._catch_up()
    engine.pieces.put("b")
    assert engine._catch_up()
    engine.options["eszkoz"] = "cpu"
    assert not engine._catch_up()
    engine.options.update(eszkoz="auto", video="teszt.mkv")
    assert not engine._catch_up()
    engine.options.pop("video")
    engine.pieces.get_nowait()
    assert not engine._catch_up()


def test_motor_indito_utvonalak(tmp_path):
    from kapocs.tolmacs.modellek import _relocate_launchers
    staging = tmp_path / "ideiglenes" / "motor"
    final = tmp_path / "motor"
    bin_dir = staging / "bin"
    bin_dir.mkdir(parents=True)
    (staging / "pyvenv.cfg").write_text(f"command = python -m venv {staging}")
    pip = bin_dir / "pip"
    pip.write_text(f"#!{staging}/bin/python\n")
    pip.chmod(0o755)
    external = tmp_path / "python"
    external.write_text(str(staging))
    (bin_dir / "python").symlink_to(external)
    _relocate_launchers(staging, final)
    staging.rename(final)
    assert (final / "bin/pip").read_text() == f"#!{final}/bin/python\n"
    assert os.access(final / "bin/pip", os.X_OK)
    assert (final / "pyvenv.cfg").read_text().endswith(str(final))
    assert external.read_text() == str(staging)


def test_gyors_video_felolvasasa():
    from kapocs.tolmacs.szinkron import fitted_speed
    assert fitted_speed(5, 2, tempo=2) == 2
    assert fitted_speed(1, 2, tempo=2) == 1
    assert fitted_speed(3, 2, tempo=2) == 1.5
    assert fitted_speed(3, 0, tempo=4) == 2
    assert fitted_speed(5, 2, tempo=1) == 1.4


def test_forditas_idopontok():
    from kapocs.tolmacs.szovegkornyezet import checked_result
    assert checked_result("At 10:15", "10:15-kor", "15:10-kor") == "10:15-kor"
    assert checked_result("12.5 euros", "12,5 euró", "12,5 euróba kerül") == "12,5 euróba kerül"


def test_szovegkornyezeti_szojelentes():
    from kapocs.tolmacs.szovegkornyezet import contextual_terms
    assert contextual_terms("Long trunks.", ["Elephants."], "", "en") == {"trunks": "ormány"}
    assert contextual_terms("The trunk.", ["A car."], "", "en") == {"trunk": "csomagtartó"}
    assert contextual_terms("The bank.", ["River."], "bank = bank", "en") == {"bank": "bank"}
    assert contextual_terms("The bank.", ["River and loan."], "", "en") == {}
    assert contextual_terms("The bank.", ["River."], "", "de") == {}
    assert contextual_terms("Tree trunks.", ["Elephants."], "", "en") == {}


def test_cuda_szamabrazolas():
    from kapocs.tolmacs.felismero import cuda_precision
    assert cuda_precision({"float16", "float32"}) == "float16"
    assert cuda_precision({"float32", "int8_float32"}) == "int8_float32"
    assert cuda_precision({"float32"}) == "float32"
    with pytest.raises(RuntimeError):
        cuda_precision(set())


def test_forditas_lap(app, shared_ctrl, monkeypatch):
    from kapocs.beallitasok import SettingsDialog
    from kapocs.forditas_beallitasok import TranslationSettings
    monkeypatch.setattr(TranslationSettings, "scan", lambda self: None)
    st = shared_ctrl.settings
    old = {key: st.value(key) for key in st.allKeys()}
    try:
        dialog = SettingsDialog(shared_ctrl, tab="forditas")
        dialog.show()
        app.processEvents()
        assert dialog.tabs.currentIndex() == dialog.TABS.index("translation")
        page = dialog.translation
        fields = page.fields
        assert not fields["gyorsitotar"].isChecked()
        dialog.interpreter.setChecked(False)
        assert not any(w.isEnabled() for w in fields.values())
        from kapocs.forditas_beallitasok import TranslationGuide
        from kapocs.uvegkerdes import GlassDialog
        from PyQt6.QtWidgets import QTextBrowser
        assert page.guide.isEnabled()
        page.guide.click()
        app.processEvents()
        guide = dialog.findChild(TranslationGuide)
        assert isinstance(guide, GlassDialog) and guide.isVisible()
        assert guide.windowFlags() & Qt.WindowType.FramelessWindowHint      # csak a saját üvegkerete legyen, a rendszeré ne
        assert "Whisper" in guide.findChild(QTextBrowser).toPlainText()
        guide.reject()
        app.processEvents()
        assert dialog.isVisible() and not dialog.interpreter.isChecked()
        dialog.interpreter.setChecked(True)
        assert fields["nyelv"].isEnabled()
        fields["gyorsitotar"].setChecked(True)
        assert not st.value("tolmacs/gyorsitotar", False, type=bool)
        dialog.reject()
        dialog = SettingsDialog(shared_ctrl, tab="translation")
        page = dialog.translation
        fields = page.fields
        assert not fields["gyorsitotar"].isChecked()
        fields["gyorsitotar"].setChecked(True)
        fields["auto_tempo"].setChecked(False)
        fields["zajszures"].setChecked(False)
        fields["sebesseg"].setValue(110)
        for key, value in (("nyelv", "de"), ("hang", "hang-imre"), ("kontextus", True), ("whisper", "whisper-base")):
            fields[key].setCurrentIndex(fields[key].findData(value))
        assert fields["szotar"].isEnabled()
        assert fields["forras"].findData("mikrofon") == -1
        dialog.interpreter_mic.setChecked(True)
        assert fields["forras"].findData("mikrofon") >= 0
        dialog.save()
        assert page.options["gyorsitotar"] and page.options["sebesseg"] == 110
        assert page.options["hang"] == "hang-imre" and page.options["nyelv"] == "de"
        assert not page.options["auto_tempo"] and not page.options["zajszures"]
        dialog.deleteLater()
    finally:
        for key in set(st.allKeys()) - set(old):
            st.remove(key)
        for key, val in old.items():
            st.setValue(key, val)


def test_kivalasztott_modell_megmarad(control, store_dir):
    _install(store_dir, "motor", "whisper-base", "en-hu", "hang-berta")
    control.options["hang"] = "hang-imre"
    control.options["whisper"] = "whisper-small"
    assert control.missing() == ["whisper-small", "hang-imre"]


def test_gyorsitotar_ujranezes(engine, tmp_path, monkeypatch):
    from kapocs.tolmacs import gyorsitotar as cache
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    path = tmp_path / "test.srt"
    path.write_text("1\n00:00:00,000 --> 00:00:03,000\nHello world.\n\n")
    video = tmp_path / "a.mkv"
    video.touch()
    options = dict(video=str(video), felirat={"fajl": str(path)}, nyelv="en", beszed=False)
    assert cache.key(options) is None and cache.key({"gyorsitotar": True}) is None
    options["gyorsitotar"] = True
    key = cache.key(options)
    engine.start(dict(options))
    _until(lambda: cache.load(key))
    engine.stop()
    assert cache.load(key)[0][-1] == "HU Hello world."
    assert cache.key(dict(options, hang="hang-imre")) == key
    for field in ("hangsav", "nyelv", "szotar", "zajszures"):
        assert cache.key(dict(options, **{field: 1})) != key
    monkeypatch.setattr(engine, "_translator", lambda: None)
    engine.out.clear()
    engine.start(dict(options))
    _until(lambda: any(t == "mondat" for t, _ in engine.out))
    assert next(m for t, m in engine.out if t == "mondat")["magyar"] == "HU Hello world."
    path.write_text("más")
    assert cache.key(options) != key
    (cache.folder() / (key + ".json")).write_text("{")
    assert cache.load(key) is None
    cache.clear()
    assert not list(cache.folder().glob("*.json"))


def test_automatikus_nyelv():
    from kapocs.tolmacs.felismero import Recognizer
    r = Recognizer.__new__(Recognizer)
    r.beam = 5
    r.language = ""
    responses = iter([("en", .94, []), ("de", .4, []), ("de", .95, [])])
    r.model = SimpleNamespace(detect_language=lambda _: next(responses), transcribe=lambda *a, **k: ([], None))
    assert r.hear(None, "fr")[2] == "fr"
    assert [r.hear(None)[2] for _ in range(3)] == ["en", "en", "de"]


def test_zajszures():
    np = pytest.importorskip("numpy")
    from kapocs.tolmacs.beszed_erzekeles import suppress_background
    t = np.arange(16000) / 16000
    noise = (.1 * np.sin(2 * np.pi * 50 * t)).astype("float32")
    signal = noise.copy()
    signal[6000:9000] += .3 * np.sin(2 * np.pi * 450 * t[6000:9000])
    clean = suppress_background(signal)
    assert clean.shape == signal.shape and np.isfinite(clean).all()
    assert clean[:5000].std() < noise[:5000].std() / 2
    assert clean[6100:8900].std() > .15


def test_forditas_kikapcsolas_leallitja(windows, app, store_dir, monkeypatch):
    from kapocs.forditas_beallitasok import TranslationSettings
    from kapocs.tolmacs.ablak import enabled
    _install(store_dir, "motor", "whisper-small", "en-hu", "hang-anna")
    windows.show()
    windows.start("program:firefox")
    assert windows.engine.running
    options = windows.options
    options.settings.setValue("opt/interpreter", False)
    switch = SimpleNamespace(isChecked=lambda: False)
    page = SimpleNamespace(dialog=SimpleNamespace(ctrl=SimpleNamespace(interpreter=windows), interpreter=switch),
                           values=lambda: {"forras": ""}, initial={"forras": ""})
    TranslationSettings.save(page)
    assert not enabled(options.settings)
    assert not windows.engine.running and not windows.window.isVisible()
    windows.start("program:firefox")
    assert not windows.engine.running
    options.settings.setValue("opt/interpreter", True)
    windows.show()
    assert not windows.engine.running
    windows.start("program:firefox")
    assert windows.engine.running
