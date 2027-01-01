"""Az Extrák „Üvegeffektek” lapja: a választás ellenőrzése, mentése és a valódi lap betöltése."""
import json
import os
import re

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from kapocs import extra_uveg


def store(tmp_path):
    return QSettings(str(tmp_path / "uveg.ini"), QSettings.Format.IniFormat)


def test_hibas_adat():
    assert extra_uveg.clean("nem json") is None
    assert extra_uveg.clean("[1]") is None
    assert extra_uveg.clean('{"on": "fPeek"}') is None
    state = extra_uveg.clean({"on": ["fPeek", "fPeek", 3, "</script>", "fObs"], "sound": 1})
    assert state == {"on": ["fPeek", "fObs"], "sound": False}


def test_mentes(app, tmp_path):
    st = store(tmp_path)
    lab = extra_uveg.GlassLab(st)
    lab.save()                                              # meg nem nyitott lap nem írhat felül semmit
    assert not st.contains(extra_uveg.KEY) and extra_uveg.selected(st) is None
    lab.title_changed("Kapocs élő üvegikonok")
    assert lab.state is None
    lab.title_changed('kapocs:{"on":["fSnow","fObs"],"sound":true}')
    assert not st.contains(extra_uveg.KEY)                  # a Mégse nem ment
    lab.save()
    assert extra_uveg.selected(st) == {"fSnow", "fObs"}
    assert '"sound": true' in lab.script()
    lab.deleteLater()


def test_a_lap_onallo():
    html = extra_uveg.PAGE.read_text(encoding="utf-8")
    assert not re.search(r"""(src|href)=["']?(https?:)?//""", html)
    ids = set(re.findall(r'type="checkbox" id="(f[A-Za-z]+)"', html))
    assert ids - {"fAll", "fSlow", "fReal", "fSound"} == set(extra_uveg.LIVE)
    assert all(extra_uveg._ID.match(i) for i in ids)
    packs = html[html.index("const CLEAN="):html.index("const FX=")]
    assert set(re.findall(r"\bf[A-Z][A-Za-z]+", packs)) <= ids


def test_valodi_lap(app, tmp_path):
    from PyQt6.QtCore import QEventLoop, QTimer
    st = store(tmp_path)
    st.setValue(extra_uveg.KEY, json.dumps({"on": ["fPeek", "fObs"], "sound": False}))
    host = QWidget()
    QVBoxLayout(host).addWidget(lab := extra_uveg.GlassLab(st))
    host.resize(900, 700)
    assert lab.view is None                                 # megnyitásig nincs böngésző
    host.show()
    loop = QEventLoop()
    timer = QTimer()
    timer.timeout.connect(lambda: lab.state and loop.quit())
    timer.start(50)
    QTimer.singleShot(40000, loop.quit)
    loop.exec()
    timer.stop()
    assert lab.state == {"on": ["fPeek", "fObs"], "sound": False}
    view = lab.view
    view.page().runJavaScript("document.querySelector('[data-p=use]').click()")
    QTimer.singleShot(1500, loop.quit)
    loop.exec()
    assert set(lab.state["on"]) == extra_uveg.DEFAULT | {"fSync", "fHeat", "fStamp"}      # Hasznos
    pressed = []
    view.page().runJavaScript("[...document.querySelectorAll('#packs [aria-pressed=true]')].map(b=>b.textContent).join()",
                              lambda text: (pressed.append(text), loop.quit()))
    loop.exec()
    assert pressed == ["Hasznos"]
    if os.environ.get("KAPOCS_KEP_CSOMAG"):
        view.page().runJavaScript("document.getElementById('packs').scrollIntoView({block:'center'})")
        QTimer.singleShot(1500, loop.quit)
        loop.exec()
        host.grab().save(os.environ["KAPOCS_KEP_CSOMAG"])
    view.page().runJavaScript("document.querySelector('[data-p=all]').click()")
    QTimer.singleShot(1500, loop.quit)
    loop.exec()
    lab.save()
    assert set(extra_uveg.selected(st)) == set(extra_uveg.LIVE) - {"fObs"}
    host.hide()
    host.deleteLater()


def test_beallitasok_ablak(shared_ctrl):
    from PyQt6.QtCore import QEventLoop, QTimer
    from kapocs.beallitasok import SettingsDialog
    st = shared_ctrl.settings
    old = st.value(extra_uveg.KEY)
    form = SettingsDialog(shared_ctrl, None, "effects")
    try:
        names = [form.tabs.tabText(i) for i in range(form.tabs.count())]
        at = names.index("Üvegeffektek")
        assert names[at - 1] == "Üveghatás" and names[at + 1] == "Biztonság" and form.tabs.currentIndex() == at
        assert form.glass_lab.view is None
        form.show()
        screen = form.screen().availableGeometry()
        bar = form.tabs.tabBar()
        assert (screen.width(), screen.height()) == (1920, 1080)
        # A rejtett fülsor helyett a látható kategóriamenünek kell elférnie.
        menu = form.menu
        assert bar.isHidden() and menu.list.isVisible() and not menu.compact.isVisible()
        assert form.width() <= screen.width() and form.height() <= screen.height()
        assert menu.list.horizontalScrollBar().maximum() == 0
        assert menu.list.currentRow() >= 0 and menu.targets[menu.list.currentRow()][0] == "effects"
        assert menu.switch.isVisible() and menu.switch.text() == "Megjelenés"
        loop = QEventLoop()
        timer = QTimer()
        timer.timeout.connect(lambda: form.glass_lab.state and loop.quit())
        timer.start(50)
        QTimer.singleShot(40000, loop.quit)
        loop.exec()
        timer.stop()
        assert form.glass_lab.state and set(form.glass_lab.state["on"]) == extra_uveg.DEFAULT      # alap: Letisztult
        if os.environ.get("KAPOCS_KEP"):
            QTimer.singleShot(2500, loop.quit)
            loop.exec()
            form.grab().save(os.environ["KAPOCS_KEP"])
        form.glass_lab.title_changed('kapocs:{"on":["fSnow"],"sound":false}')
        form.save()
        assert extra_uveg.selected(st) == {"fSnow"}
    finally:
        form.reject()
        if old is None:
            st.remove(extra_uveg.KEY)
        else:
            st.setValue(extra_uveg.KEY, old)


def test_el_jelzes_minden_mukodo_hatasnal():
    """Az „él” jelzés pontosan azoknál a hatásoknál van, amelyeket a fájlkezelő kódja használ."""
    root = extra_uveg.PAGE.parent
    code = "".join((root / name).read_text(encoding="utf-8") for name in ("fajleffektek.py", "fajlfenyek.py", "fajltoltes.py", "fajlverziok.py", "fajllegyezo.py", "fajlnagyito.py", "fajluveg.py", "fajlanyag.py",
                                                                          "fajlmozgas.py", "fajljelenetek.py",
                                                                          "fajlnaplo.py", "fajlmuhely.py"))
    assert set(re.findall(r'\bon\("(f[A-Z][A-Za-z]+)"\)', code)) == set(extra_uveg.LIVE)
    html = extra_uveg.PAGE.read_text(encoding="utf-8")
    assert all(f'id="{key}"' in html for key in extra_uveg.LIVE)


def test_minden_hatasnak_van_leirasa():
    html = extra_uveg.PAGE.read_text(encoding="utf-8")
    ids = set(re.findall(r'type="checkbox" id="(f[A-Za-z]+)"', html)) - {"fAll", "fSlow", "fReal", "fSound"}
    about = json.loads(re.search(r"^const ABOUT=(\{.*\});$", html, re.M)[1])
    assert set(about) == ids and all(len(text) > 25 for text in about.values())
