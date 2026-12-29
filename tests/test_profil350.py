import threading
from types import SimpleNamespace
import pytest
from PyQt6.QtCore import QSettings
from kapocs import profil


@pytest.fixture
def st(tmp_path):
    return QSettings(str(tmp_path/"local.ini"), QSettings.Format.IniFormat)


def test_pace(st, monkeypatch):
    for mode, ms in zip(profil.PROFILES, [2000, 5000, 2000, 1000, 2000]):
        st.setValue("performance/mode", mode)
        assert profil.pace(st) == ms
    monkeypatch.setattr(profil, "_on_battery", True)
    assert profil.pace(st) == 5000 and profil.eco(st)


def test_battery(tmp_path):
    d = tmp_path/"BAT"
    d.mkdir()
    (d/"type").write_text("Battery")
    (d/"status").write_text("Discharging")
    assert profil.battery(tmp_path)
    (d/"status").write_text("Charging")
    assert not profil.battery(tmp_path)


def test_web():
    changes = []
    p = SimpleNamespace(LifecycleState=SimpleNamespace(Active=0, Frozen=1), lifecycleState=lambda: 0,
                        isVisible=lambda: False, recentlyAudible=lambda: True, setLifecycleState=changes.append)
    profil.background(p, 1, "eco")
    assert not changes
    p.recentlyAudible = lambda: False
    profil.background(p, 1, "normal")
    p.lifecycleState = lambda: 1
    profil.background(p, 1, "ultra")
    assert changes == [1, 0]


def test_recovery(st):
    from kapocs.kenyelem import Comfort
    log = []
    c = SimpleNamespace(settings=st, locked=False, opt=lambda *a: True)
    obj = SimpleNamespace(ctrl=c, resume=log.append)
    st.setValue("performance/recover", True)
    st.setValue("session/checkpoint", {"page":"home"})
    Comfort.restore(obj, True)
    Comfort.restore(obj, True)
    assert log == [{"page":"home"}]


def test_recovery_kept_for_normal_start(st):
    """Összeomlás után jegyzettel vagy magnet linkkel indulva a mentett állapot a következő rendes indításé marad."""
    from kapocs.kenyelem import Comfort
    log, allowed = [], {"restore_session": True}
    c = SimpleNamespace(settings=st, locked=False, opt=lambda key, default: allowed.get(key, default))
    obj = SimpleNamespace(ctrl=c, resume=log.append)
    st.setValue("performance/recover", True)
    st.setValue("session/checkpoint", {"page": "files"})
    Comfort.restore(obj, False)
    assert log == [] and not st.contains("session/checkpoint")
    st.remove("session/checkpoint")                     # a szabályos kilépés csak az ideiglenes állapotot törli
    Comfort.restore(obj, False)
    Comfort.restore(obj, True)
    Comfort.restore(obj, True)
    assert log == [{"page": "files"}]
    # újabb összeomlás után a frissebb állapot jön vissza
    st.setValue("session/resume", {"page": "files"})
    st.setValue("session/checkpoint", {"page": "downloads"})
    Comfort.restore(obj, True)
    assert log[1:] == [{"page": "downloads"}] and not st.contains("session/resume")
    # kikapcsolt visszaállításnál semmi nem marad meg
    allowed["restore_session"] = False
    st.setValue("session/checkpoint", {"page": "home"})
    Comfort.restore(obj, False)
    assert len(log) == 2 and not st.contains("session/resume") and not st.contains("session/checkpoint")


def test_monitor(tmp_path):
    from kapocs.eroforras import Monitor, plugins
    (tmp_path/"a.json").write_text('{"version":1,"executable":"bash"}')
    (tmp_path/"b.json").write_text('{"version":1,"executable":"bad/command"}')
    assert list(plugins(tmp_path)) == [("bash", True)]
    m = Monitor()
    assert "Főprogram" in m.sample()
    assert str(tmp_path) not in m.sample()


def test_sync(tmp_path):
    from kapocs.telefon_szinkron import collect
    root = tmp_path/"phone"
    folder = root/"a"
    folder.mkdir(parents=True)
    target = tmp_path/"local"
    target.mkdir()
    source = folder/"x.jpg"
    source.write_bytes(b"abc")
    (folder/"other").symlink_to(source)
    (folder/".private").write_bytes(b"secret")
    stop = threading.Event()
    assert collect(root, "a", target, stop) == (1, 0)
    assert collect(root, "a", target, stop) == (0, 0)
    source.write_bytes(b"updated")
    assert collect(root, "a", target, stop) == (1, 0)
    assert (target/"x.jpg").read_bytes() == b"abc"
    source.unlink()
    assert collect(root, "a", target, stop) == (0, 0)
    assert len(list(target.iterdir())) == 2
    with pytest.raises(ValueError):
        collect(root, "..", target, stop)


def test_rights():
    from kapocs.kapocs_connect import rights, media
    assert rights({"rights":["files","upload","remote"]}, {"files"}) == {"files"}
    assert not rights(None, {"home"})
    assert not media("Other")


def test_profile_ui(shared_ctrl, app):
    from kapocs.beallitasok import SettingsDialog
    from kapocs.felulet import quiet_motion
    from kapocs.oldalvaltas import slides_enabled
    c = shared_ctrl
    st = c.settings
    old = st.value("performance/mode")
    try:
        form = SettingsDialog(c, None, "general")
        form.performance.setCurrentIndex(form.performance.findData("eco"))
        profil.save(form)
        assert quiet_motion() and not slides_enabled(st)
        assert profil.pace(st) == 5000
        form.performance.setCurrentIndex(form.performance.findData("ultra"))
        profil.save(form)
        assert profil.pace(st) == 1000
        form.reject()
    finally:
        if old is None:
            st.remove("performance/mode")
        else:
            st.setValue("performance/mode", old)
        profil.refresh(c, True)


def test_sync_background(app, st, tmp_path):
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QWidget
    from kapocs.telefon_szinkron import Sync
    phone = tmp_path/"device"
    folder = phone/"photos"
    local = tmp_path/"dest"
    folder.mkdir(parents=True)
    local.mkdir()
    (folder/"a.jpg").write_bytes(b"sample")
    kdc = SimpleNamespace(sftp_devices=lambda: [("a","test")],
                          sftp_status=lambda device: dict(mounted=True, point=str(phone)))
    ctrl = SimpleNamespace(window=QWidget(), settings=st, closing=False, locked=False, kdc=kdc)
    sync = Sync(ctrl)
    sync.tick()
    assert not sync.running
    st.setValue("phone_sync/pair", dict(device="a", source="photos", destination=str(local)))
    ctrl.locked = True
    sync.tick()
    assert not sync.running
    ctrl.locked = False
    sync.tick()
    for _ in range(100):
        QTest.qWait(20)
        if not sync.running:
            break
    assert (local/"a.jpg").read_bytes() == b"sample" and not sync.running
    sync.first.stop()
    sync.timer.stop()


def test_log_privacy(tmp_path, monkeypatch):
    from kapocs import eroforras
    monkeypatch.setattr(eroforras, "DATA_DIR", str(tmp_path))
    (tmp_path/"hibanaplo.txt").write_text("Fatal Python error: PRIVATE\nTraceback (most recent call last):")
    text = eroforras.Monitor().sample()
    assert "PRIVATE" not in text and "1 hibanyom" in text and "1 végzetes" in text
