"""🎬 Szétcsúszás (megnyitási effekt): csíkok, erősség, hang, és hogy magától / kattintásra eltűnik."""
import random
import time
import wave


def test_erosseg_csillapodik():
    from kapocs.intro import strength, DURATION
    nincs_rangas = lambda: 1.0                       # noqa: E731
    vals = [strength(t, rnd=nincs_rangas) for t in (0, 1, 2, 3, 4, 4.9)]
    assert vals[0] == 1.0 and vals == sorted(vals, reverse=True)
    assert strength(DURATION) == 0 and strength(DURATION + 1) == 0
    assert strength(0.5, rnd=lambda: 0.0) > strength(0.5, rnd=nincs_rangas)   # néha visszarándul


def test_csikok_lefedik_a_kepet():
    from kapocs.intro import make_strips
    for seed in range(20):
        s = make_strips(731, random.Random(seed))
        assert s[0][0] == 0 and sum(h for _, h, _ in s) == 731
        assert all(-0.5 <= lvl <= 0.5 and 0 < h <= 90 for _, h, lvl in s)


def test_hang(tmp):
    from kapocs.intro import _sound_samples, write_wav, SR, DURATION
    s = _sound_samples(rnd=random.Random(1))
    assert len(s) > SR * DURATION and max(map(abs, s)) <= 1.0
    p = f"{tmp}/i.wav"
    write_wav(p, s)
    with wave.open(p) as w:
        assert w.getframerate() == SR and w.getnframes() == len(s)


def _wait(app, cond, timeout=8):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_osszeall_es_eltunik(app, monkeypatch):
    import kapocs.intro as I
    from PyQt6.QtWidgets import QMainWindow, QLabel
    from PyQt6 import sip
    monkeypatch.setattr(I, "DURATION", 0.3)
    w = QMainWindow()
    w.setCentralWidget(QLabel("Kapocs"))
    w.resize(400, 300)
    w.show()
    ov = I.Szetcsuszas.play(w, w.centralWidget(), sound=False)
    assert _wait(app, lambda: ov.pix is not None)
    assert ov.geometry() == w.centralWidget().geometry()
    assert _wait(app, lambda: sip.isdeleted(ov) or not ov.isVisible())
    monkeypatch.setattr(I, "DURATION", 60)
    ov2 = I.Szetcsuszas.play(w, w.centralWidget(), sound=False)
    assert _wait(app, lambda: ov2.pix is not None)
    from PyQt6.QtTest import QTest
    QTest.mouseClick(ov2, I.Qt.MouseButton.LeftButton)         # kattintásra azonnal összeáll
    assert sip.isdeleted(ov2) or not ov2.isVisible()
    w.close()
