"""Programok erőforrás-használata: /proc feldolgozás, csoportosítás, GPU, figyelés, leállítás."""
import os
import subprocess
import sys
import tempfile
import time


def test_stat_ertelmezese():
    from kapocs.folyamatok import parse_stat
    s = "1234 (Web Content (2)) S 1000 1234 1234 0 -1 4194560 100 0 0 0 250 50 0 0 20 0 30 0 1 2 3"
    assert parse_stat(s) == ("Web Content (2)", 1000, 300)
    assert parse_stat("rossz") is None


def test_alkalmazas_azonosito_cgroupbol():
    from kapocs.folyamatok import app_id_from_cgroup as f
    base = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/"
    assert f(base + "app-org.kde.dolphin-1234.scope") == "org.kde.dolphin"
    assert f(base + "app-flatpak-io.missioncenter.MissionCenter-5678.scope") == "io.missioncenter.MissionCenter"
    assert f(base + "app-firefox@3f2a9c.service") == "firefox"
    assert f(base + "app-gnome-org.gnome.Nautilus-99.scope") == "org.gnome.Nautilus"
    assert f(base + "app-kapocs\\x2dlet-12.scope") == "kapocs-let"
    assert f("0::/user.slice/user-1000.slice/session-2.scope") == ""


def test_szkript_neve():
    from kapocs.folyamatok import own_label
    assert own_label("1", "python3", ["venv/bin/python3", "main.py"], proc="/nincs") == "python3 (main.py)"
    assert own_label("1", "python3", ["python3", "/home/n/turing-smart-screen-python/main.py"]) == \
        "turing-smart-screen-python (main.py)"
    assert own_label("1", "python3", ["/usr/bin/python3", "/home/n/.local/bin/kapocs", "--hidden"]) == "Kapocs"
    assert own_label("1", "node", ["node", "/srv/bot.js"]) == "bot.js"
    assert own_label("1", "steam", ["/usr/bin/steam"]) == "steam"


def test_nvidia_pmon():
    from kapocs.folyamatok import parse_pmon
    out = """# gpu         pid   type     sm    mem    enc    dec    jpg    ofa     fb   ccpm    command
# Idx           #    C/G      %      %      %      %      %      %     MB     MB    name
    0       2210     G     12      3      -      -      -      -    310      0    Xorg
    0       5120     G      -      -      -      -      -      -     95      0    firefox
"""
    assert parse_pmon(out) == {2210: (12.0, 310.0), 5120: (0.0, 95.0)}


def test_terheles_figyelo():
    from kapocs.folyamatok import LoadWatcher
    w = LoadWatcher(cores=1.0, minutes=3, calm=0.5)
    busy = [dict(key="turing", cores=2.3)]
    assert w.feed(busy) == [] and w.feed(busy) == []
    assert [a["key"] for a in w.feed(busy)] == ["turing"]     # 3. percben szól
    assert w.feed(busy) == []                                  # többször nem
    w.feed([dict(key="turing", cores=0.1)])                    # lenyugodott
    for _ in range(2):
        assert w.feed(busy) == []
    assert len(w.feed(busy)) == 1                              # újra elszabadult: újra szól


def test_mintavetel_es_leallitas(tmp):
    from kapocs.folyamatok import ProcessSampler, terminate
    # A program neve a mappájáé: egyedi legyen, különben az egyszerre futó tesztek egymásét is leállítanák.
    tmp = tempfile.mkdtemp(prefix="mintavetel-", dir=tmp)
    script = os.path.join(tmp, "main.py")
    open(script, "w").write("import time\nend=time.time()+20\nwhile time.time()<end: pass\n")
    # héjból indítva (mint a terminálból): a héj „gyökér”, így a szkript önálló program lesz
    p = subprocess.Popen(["sh", "-c", f"'{sys.executable}' main.py; true"], cwd=tmp)
    try:
        time.sleep(0.5)                              # induljon el a szkript
        s = ProcessSampler(gpu=False)
        s.sample()
        time.sleep(1.0)
        apps = s.sample()
        name = f"{os.path.basename(tmp)} (main.py)"
        hit = [a for a in apps if a["name"] == name]
        assert hit, [a["name"] for a in apps][:10]
        assert hit[0]["cores"] > 0.2 and hit[0]["mem"] > 0 and p.pid not in hit[0]["pids"]
        assert terminate(hit[0]["pids"]) == 1
        p.wait(5)                                   # a szkript leállt, így a héj is kilép
        assert p.returncode is not None
    finally:
        if p.poll() is None:
            p.kill()


def test_programok_kartya(app):
    from kapocs.kezdolap_programok import ProcFeed, ProgramsCard, ProgramsDialog

    class Page:
        class ctrl:
            app_icon = None

            @staticmethod
            def _notify(*a):
                pass
    feed = ProcFeed(gpu=False)
    card = ProgramsCard(Page(), feed)
    apps = [dict(key=f"p{i}", name=f"Program {i}", icon="", pids=[100 + i], cores=i / 10, cpu=i * 2.0,
                 mem=i * 1048576, read=0.0, write=2048.0 * i, gpu=0.0, vram=0) for i in range(8, 0, -1)]
    feed.apps = apps
    feed.updated.emit(apps)
    assert card.tree.topLevelItemCount() == 5
    assert card.tree.topLevelItem(0).text(0) == "Program 8" and card.tree.topLevelItem(0).text(1) == "16%"
    dlg = ProgramsDialog(None, feed, notify=None)
    assert dlg.tree.topLevelItemCount() == 8
    feed.updated.emit(apps[:3])
    assert dlg.tree.topLevelItemCount() == 3
    dlg.timer.stop()


def test_kapocsbol_inditott_program_sajat_neven(monkeypatch):
    """A Claude segédfolyamatai a Kapocs cgroup-ját öröklik: mégse legyen belőlük második „Kapocs” sor."""
    from kapocs import folyamatok as F
    me = str(os.getpid())

    def p(comm, ppid, app):
        return dict(comm=comm, ppid=ppid, ticks=0, rss=1 << 20, rb=0, wb=0, app=app)

    def scan():
        return {me: p("python3", "1", "kapocs"), "900001": p("QtWebEngineProc", me, "kapocs"),
                "900002": p("QtWebEngineProc", "900001", "kapocs"), "900003": p("ffmpeg", me, "kapocs"),
                "900010": p("claude-desktop", "1", "com.anthropic.Claude"),
                "900011": p("claude-desktop", "900010", "kapocs"), "900012": p("claude-desktop", "900011", "kapocs"),
                "900020": p("steam", "1", "kapocs"), "900021": p("steamwebhelper", "900020", "kapocs")}
    sampler = F.ProcessSampler(gpu=False)
    monkeypatch.setattr(sampler, "_scan", scan)
    groups = {a["key"]: sorted(a["pids"]) for a in sampler.sample()}
    assert groups == {"Kapocs": sorted([int(me), 900001, 900002, 900003]),
                      "com.anthropic.Claude": [900010, 900011, 900012], "steam": [900020, 900021]}
