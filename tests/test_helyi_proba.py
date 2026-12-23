"""A helyi próba (tests/helyi_proba.py) kijelzőváltása: a végén mindig az eredeti mód áll vissza."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("helyi_proba", Path(__file__).with_name("helyi_proba.py"))
hp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hp)


def _screen(current="1"):
    mode = lambda n, w, h, r: {"id": n, "size": {"width": w, "height": h}, "refreshRate": r}
    return {"name": "DP-1", "enabled": True, "connected": True, "currentModeId": current,
            "modes": [mode("1", 3440, 1440, 144), mode("7", 1920, 1080, 60), mode("8", 1920, 1080, 120)]}


@pytest.fixture
def modes(monkeypatch):
    calls = []
    monkeypatch.setattr(hp, "set_mode", lambda name, mode: calls.append((name, mode)) or True)
    monkeypatch.setattr(hp, "read_outputs", lambda: [_screen()])
    return calls


def test_kis_kepernyo_es_vissza(modes, monkeypatch):
    monkeypatch.setattr(hp.select, "select", lambda *a: ([1], [], []))
    monkeypatch.setattr(hp.sys, "stdin", type("S", (), {"readline": lambda self: "\n"})())
    assert hp.shrink() == (("DP-1", "1"), True) and modes == [("DP-1", "8")]


def test_valasz_nelkul_visszaall(modes, monkeypatch):
    monkeypatch.setattr(hp.select, "select", lambda *a: ([], [], []))
    assert hp.shrink() == (None, False) and modes == [("DP-1", "8"), ("DP-1", "1")]


def test_megszakitaskor_visszaall(modes, monkeypatch):
    def stop(*_):
        raise KeyboardInterrupt
    monkeypatch.setattr(hp.select, "select", stop)
    with pytest.raises(KeyboardInterrupt):
        hp.shrink()
    assert modes[-1] == ("DP-1", "1")


def test_tobb_vagy_mar_kicsi_kijelzohoz_nem_nyul(modes, monkeypatch):
    monkeypatch.setattr(hp, "read_outputs", lambda: [_screen(), _screen()])
    assert hp.shrink() == (None, False)
    monkeypatch.setattr(hp, "read_outputs", lambda: [_screen("7")])
    assert hp.shrink() == (None, True) and not modes


def test_szeles_kepernyo_felismerese(monkeypatch):
    for screens, wide in (([_screen()], True), ([_screen("7")], False), ([], True)):
        monkeypatch.setattr(hp, "read_outputs", lambda screens=screens: screens)
        assert hp.is_wide() is wide
