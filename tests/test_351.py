"""Kapocs 3.5.1: szövegfelismerés a képernyőről, kijelölt szöveg fordítása, a felület teljes angol és német szövege."""
import json
import os
import re
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace
from urllib import parse

import pytest
from PyQt6.QtCore import QSettings

ROOT = Path(__file__).parents[1]
PLACE = re.compile(r"\{(\w+)(?::t)?\}")


def wait(app, ready, seconds=5):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    assert ready()


@pytest.fixture
def store(tmp_path):
    return QSettings(str(tmp_path / "proba.ini"), QSettings.Format.IniFormat)


@pytest.fixture
def english():
    """Az angol szótár, a Qt-ablakokhoz tartozó eseményszűrő nélkül."""
    from kapocs import nyelv
    old = nyelv.language
    nyelv.language = "en"
    nyelv._load(json.loads((ROOT / "kapocs/ui_en.json").read_text(encoding="utf-8")))
    yield nyelv
    nyelv.language = old
    nyelv._load({})


@pytest.fixture
def english_ui(app, english):
    labels = english.Labels(app)
    app.installEventFilter(labels)
    yield english
    app.removeEventFilter(labels)


# ---------------------------------------------------------------- a Google Fordító oldala
def _query(link):
    return {key: value[0] for key, value in parse.parse_qs(parse.urlsplit(link).query).items()}


def test_forditas_cime():
    from kapocs import fordito
    text = "Jó napot & viszlát?\nKöszönöm! 100% #1"
    link, size = fordito.address(text, "en")
    assert link.startswith("https://translate.google.com/?") and size == len(text)
    assert _query(link) == {"sl": "auto", "tl": "en", "hl": "hu", "op": "translate", "text": text}
    for text in ("szép időnk van ma " * 600, "á" * 9000, "a" * 3900 + "\n" + "b" * 3900):
        link, size = fordito.address(text, "de")
        assert len(link) <= fordito.LIMIT and 0 < size < len(text)
        assert _query(link)["text"] == text[:size]
    assert fordito.address("szép időnk van ma " * 600, "de")[1] % 18 in (4, 10, 14, 17)      # szóhatáron vág


@pytest.mark.parametrize("url,own", [
    ("https://translate.google.com/?op=translate", True), ("https://consent.google.com/ml", True),
    ("https://translate.google.hu/", True), ("https://translate.google.co.uk/", True),
    ("https://accounts.google.com/signin", True), ("about:blank", True),
    ("http://translate.google.com/", False), ("https://translate.google.rossz.com/", False),
    ("https://policies.google.com/privacy", False), ("https://pelda.hu/translate.google.com", False)])
def test_fordito_sajat_cimei(url, own):
    from PyQt6.QtCore import QUrl
    from kapocs import fordito
    assert fordito.own_address(QUrl(url)) is own


# ---------------------------------------------------------------- a fordító ablak
@pytest.fixture
def links(monkeypatch):
    """A fordító ablak oldala helyett csak a kért címek: a próba nem megy ki az internetre."""
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    seen = []
    monkeypatch.setattr(QWebEngineView, "setUrl", lambda _view, url: seen.append(bytes(url.toEncoded()).decode()))
    return seen


def test_fordito_ablak(app, store, links, monkeypatch):
    from PyQt6.QtWebEngineCore import QWebEngineSettings
    from PyQt6.QtWidgets import QApplication
    from kapocs import fordito
    dialog = fordito.show(None, store, "alma", "Fordítás")
    assert not links and dialog.view is None and dialog.source.isVisible()       # magától nem küld semmit
    assert dialog in fordito._open and dialog.target.currentData() == "hu"
    dialog.copy.click()
    assert QApplication.clipboard().text() == "alma"
    dialog.target.setCurrentIndex(dialog.target.findData("en"))
    dialog.target.activated.emit(dialog.target.currentIndex())
    assert store.value(fordito.TARGET_KEY) == "en" and not links
    dialog.source.setPlainText("körte")                             # a felismerés hibája előbb kijavítható
    dialog.go.click()
    assert _query(links[-1])["text"] == "körte" and _query(links[-1])["tl"] == "en"
    clipboard = QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard
    assert dialog.view.settings().testAttribute(clipboard)           # az oldal másolás gombja csak így működik
    assert dialog.view.isVisible() and dialog.source.isHidden() and dialog.go.isHidden() and dialog.state.isHidden()
    dialog.target.setCurrentIndex(dialog.target.findData("de"))    # nyelvváltás a fordítás után: azonnal az új nyelven
    dialog.target.activated.emit(dialog.target.currentIndex())
    assert len(links) == 2 and _query(links[-1])["tl"] == "de"
    QApplication.clipboard().setText("más")
    dialog.copy.click()
    assert QApplication.clipboard().text() == "körte"
    opened = []
    monkeypatch.setattr(fordito.QDesktopServices, "openUrl", lambda url: opened.append(bytes(url.toEncoded()).decode()))
    dialog.page.click()
    assert opened == links[-1:]
    dialog.source.setPlainText("hosszú szöveg " * 900)
    dialog.translate()
    assert "Csak az első" in dialog.state.text() and dialog.state.isVisible()
    dialog.close()
    wait(app, lambda: dialog not in fordito._open)


def test_fordito_ablak_hibai(app, store, links):
    from PyQt6.QtWebEngineCore import QWebEngineLoadingInfo as Info
    from kapocs import fordito
    dialog = fordito.show(None, store, "alma", "Fordítás", translate=True)

    def tell(status, domain=None):
        dialog._loading(SimpleNamespace(status=lambda: status, errorDomain=lambda: domain))
        return dialog.state.text()
    assert "internetkapcsolatot" in tell(Info.LoadStatus.LoadFailedStatus, Info.ErrorDomain.ConnectionErrorDomain)
    assert "nem adott választ" in tell(Info.LoadStatus.LoadFailedStatus, Info.ErrorDomain.HttpStatusCodeDomain)
    assert not tell(Info.LoadStatus.LoadSucceededStatus) and dialog.state.isHidden()
    fordito.close_all()                                             # zárolás, kilépés
    assert not fordito._open


def test_zarolas_bezarja(shared_ctrl, app, links, monkeypatch):
    from PyQt6 import sip
    from kapocs import fordito
    c = shared_ctrl
    dialog = fordito.show(None, c.settings, "titkos szöveg", "Felismert szöveg", translate=True)
    monkeypatch.setattr(c, "lock_enabled", lambda: True)
    try:
        c.lock()
        assert sip.isdeleted(dialog) and not fordito._open
    finally:
        c.locked = False
        c.window.set_locked(False)


def test_fordito_ablak_kikapcsolva(app, store):
    from kapocs import fordito
    store.setValue("opt/translate", False)
    dialog = fordito.TextDialog(None, store, "alma", "Felismert szöveg")
    dialog.show()
    assert dialog.go.isHidden() and dialog.target.isHidden() and dialog.copy.isVisible()
    dialog.close()


def test_webkartya_menuje(app, store, monkeypatch):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QContextMenuEvent
    from PyQt6.QtWidgets import QMenu
    from kapocs import fordito
    from kapocs.kezdolap_web import CardView
    view = CardView(None, store)
    shown = []
    monkeypatch.setattr(fordito, "show", lambda *args, **kw: shown.append((args[2], kw)))
    view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, QPoint(1, 1), QPoint(1, 1)))     # nem omlik össze
    monkeypatch.setattr(view, "createStandardContextMenu", lambda: QMenu(view))      # a valódi menühöz valódi kattintás kell

    def entry():
        return [a for a in view.context_menu().actions() if a.text() == "Kijelölt szöveg fordítása"]
    english_menu = QMenu(view)
    for name in ("Copy", "Copy link address", "Ismeretlen"):
        english_menu.addAction(name)
    with monkeypatch.context() as m:
        m.setattr(view, "createStandardContextMenu", lambda: english_menu)
        m.setattr(view, "selectedText", lambda: "")
        assert [x.text() for x in view.context_menu().actions()] == ["Másolás", "Hivatkozás címének másolása", "Ismeretlen"]
    monkeypatch.setattr(view, "selectedText", lambda: "")
    assert not entry()                                            # nincs kijelölés: a menüpont sem látszik
    monkeypatch.setattr(view, "selectedText", lambda: "  Guten Tag \n")
    entry()[0].trigger()
    assert shown == [("Guten Tag", {"translate": True})]
    store.setValue("opt/translate", False)
    assert not entry()
    view.deleteLater()


@pytest.fixture
def kept_settings(shared_ctrl):
    """A Mentés minden beállítást kiír: a közös próbabeállítások utána legyenek a régiek."""
    st = shared_ctrl.settings
    old = {key: st.value(key) for key in st.allKeys()}
    yield
    for key in set(st.allKeys()) - set(old):
        st.remove(key)
    for key, value in old.items():
        st.setValue(key, value)


def test_beallitas_ki_es_be(shared_ctrl, app, kept_settings):
    from kapocs import fordito
    from kapocs.beallitasok import SettingsDialog
    settings = shared_ctrl.settings
    old = settings.value("opt/translate")
    try:
        for value in (False, True):
            dialog = SettingsDialog(shared_ctrl)
            assert dialog.translate.isChecked() is fordito.enabled(settings)
            dialog.translate.setChecked(value)
            dialog.save()
            assert fordito.enabled(settings) is value
            dialog.deleteLater()
    finally:
        settings.remove("opt/translate") if old is None else settings.setValue("opt/translate", old)


# ---------------------------------------------------------------- szövegfelismerés
def test_felismert_szoveg_tisztitasa():
    from kapocs.szovegfelismeres import clean
    assert clean("\n\n Első sor  \n\n\n\nMásodik\t\n\f") == "Első sor\n\nMásodik"
    assert clean(" \n\f") == ""


def test_nyelvi_adatok(monkeypatch):
    from kapocs import nyelv, szovegfelismeres as reader
    monkeypatch.setattr(reader.shutil, "which", lambda name: "/usr/bin/" + name)
    have = ["osd", "eng", "hun"]
    monkeypatch.setattr(reader.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(stdout="List of langs:\n" + "\n".join(have), stderr="", returncode=0))
    assert reader.languages() == ["hun", "eng"] and reader.ready()
    monkeypatch.setattr(nyelv, "language", "en")
    assert reader.languages() == ["eng", "hun"]                   # a felület nyelve az első
    have.remove("eng")
    assert reader.languages() == ["hun"] and not reader.ready()
    monkeypatch.setattr(reader.shutil, "which", lambda name: None)
    assert reader.languages() == [] and not reader.ready()


def test_felismeres_parancsa(monkeypatch):
    from kapocs import szovegfelismeres as reader
    calls, answers = [], [b" \n\f", "Őrült űr\n\f".encode()]

    def run(args, **_):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout=answers.pop(0))
    monkeypatch.setattr(reader.subprocess, "run", run)
    assert reader.recognize("/x/kep.png", ["hun", "eng"]) == "Őrült űr"      # egyetlen szónál a második mód találja meg
    assert [c[-1] for c in calls] == ["3", "6"] and calls[0][:5] == ["tesseract", "/x/kep.png", "stdout", "-l", "hun+eng"]
    monkeypatch.setattr(reader.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout=b""))
    with pytest.raises(RuntimeError):
        reader.recognize("/x/kep.png", ["hun"])


def _draw(path, text):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QImage, QPainter
    image = QImage(620, 80, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    font = QFont("DejaVu Sans")
    font.setPixelSize(22)
    painter.setFont(font)
    painter.drawText(image.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    image.save(path, "PNG")


def test_valodi_felismeres(app, tmp):
    from kapocs import szovegfelismeres as reader
    codes = reader.languages()
    if not codes:
        pytest.skip("nincs tesseract")
    path = os.path.join(tmp, "kep.png")
    _draw(path, "Kapocs reads this text")
    reader.prepare(path)
    from PyQt6.QtGui import QImage
    assert QImage(path).width() == 1860                            # a kis betűket nagyítva olvassa
    assert reader.recognize(path, codes) == "Kapocs reads this text"


def test_felismero_munka(app, monkeypatch):
    from kapocs import szovegfelismeres as reader
    seen, folders = [], []

    def capture(region, path):
        folders.append(os.path.dirname(path))
        _draw(path, "a")
        return path, ""
    monkeypatch.setattr(reader, "capture", capture)
    monkeypatch.setattr(reader, "recognize", lambda path, codes: f"{os.path.exists(path)} {codes}")
    job = reader.ReadJob()
    job.done.connect(lambda *args: seen.append(args))
    job.start(["hun"])
    wait(app, lambda: len(seen) == 1)
    assert seen == [("True ['hun']", "")] and not os.path.exists(folders[0])     # a kép nem marad meg
    monkeypatch.setattr(reader, "capture", lambda region, path: ("", "Nem sikerült."))
    job.start(["hun"])
    wait(app, lambda: len(seen) == 2)

    def broken(*_):
        raise RuntimeError("A szövegfelismerés nem sikerült.")
    monkeypatch.setattr(reader, "capture", capture)
    monkeypatch.setattr(reader, "recognize", broken)
    job.start(["hun"])
    wait(app, lambda: len(seen) == 3)
    assert seen[1:] == [("", "Nem sikerült."), ("", "A szövegfelismerés nem sikerült.")]


def test_kepernyo_olvasasa(shared_ctrl, app, monkeypatch):
    from PyQt6.QtWidgets import QApplication
    from kapocs import fordito, osszetevok, szovegfelismeres as reader
    shown, notes, asked, started = [], [], [], []
    monkeypatch.setattr(fordito, "show", lambda *args, **kw: shown.append((args[2], args[3], kw)))
    # A közös ablak közben másról is értesíthet, például a meghajtók állapotáról.
    def record_notification(title, message, *args, **kwargs):
        if title == "Szövegfelismerés":
            notes.append(message)

    monkeypatch.setattr(shared_ctrl, "_notify", record_notification)
    monkeypatch.setattr(osszetevok, "ensure", lambda *args: asked.append(args[1]))
    monkeypatch.setattr(reader.ReadJob, "start", lambda job, codes: (started.append(codes), job.done.emit("Szöveg", "")))
    monkeypatch.setattr(reader, "languages", lambda: ["eng"])
    try:
        shared_ctrl.read_screen()                                  # magyar adat nélkül egyszer felajánlja
        wait(app, lambda: shown)
        shared_ctrl.read_screen()
        wait(app, lambda: len(shown) == 2)
        assert asked == [reader.PACKAGES] and started == [["eng"]] * 2
        assert shown[0] == ("Szöveg", "Felismert szöveg", {})      # a fordítás itt is csak gombnyomásra indul
        assert QApplication.clipboard().text() == "Szöveg"
        shared_ctrl._screen_read("", "", reader.ReadJob())
        assert notes == ["Nem találtam szöveget a kijelölt területen."]
        monkeypatch.setattr(shared_ctrl, "locked", True)
        shared_ctrl.read_screen()
        shared_ctrl._screen_read("titok", "", reader.ReadJob())
        assert len(started) == 2 and len(shown) == 2 and QApplication.clipboard().text() == "Szöveg"
    finally:
        shared_ctrl.settings.remove(reader.ASKED_KEY)


def test_csomagok_mindenhol(app):
    from kapocs import fuggosegek, osszetevok, szovegfelismeres as reader
    listed = (ROOT / "PKGBUILD").read_text(encoding="utf-8")
    for name in reader.PACKAGES:
        assert name in fuggosegek.ALL and re.search(rf"\b{name}\b", listed)
    assert set(reader.PACKAGES) <= {name for group in osszetevok.__dict__.values() if isinstance(group, (dict, tuple, list))
                                    for name in str(group).replace("'", " ").replace(",", " ").split()}


# ---------------------------------------------------------------- a két szótár
def test_szotarak_egyformak():
    hungarian = re.compile("[őűŐŰ]")
    books = {code: json.loads((ROOT / f"kapocs/ui_{code}.json").read_text(encoding="utf-8")) for code in ("en", "de")}
    assert set(books["en"]) == set(books["de"])
    for code, book in books.items():
        for key, value in book.items():
            assert value.strip(), (code, key)
            assert not hungarian.search(value), (code, key)
            if not key.startswith("Jelek: "):                      # az átnevezés jelei nyelvenként mások
                assert set(PLACE.findall(key)) == set(PLACE.findall(value)), (code, key)
            assert key.count("\n") == value.count("\n"), (code, key)
            assert len(re.findall("<[^>]+>", key)) == len(re.findall("<[^>]+>", value)), (code, key)


def test_sablonok_es_osszetett_szovegek(english):
    tr = english.tr
    assert tr("Beállítások") == "Settings" and tr("  Beállítások ") == "  Settings "
    assert tr("Összesen 28,0 KB ebben: /home/én/Ősz · szabad: 31,1 GB. Dupla kattintás egy mappán: befelé.") == (
        "Total 28,0 KB in: /home/én/Ősz · free: 31,1 GB. Double-click a folder to go into it.")
    assert tr("&Kivágás\tCtrl+X") == "Cu&t\tCtrl+X"
    assert tr("KDE Partíciókezelő indítása") == "Start KDE Partition Manager"
    for text in ("", "xyz", "Ősz", "1 · 2", "Ismeretlen magyar mondat, amely nincs a szótárban.", "a. b. c.", ": ", " · ",
                 "((", "<b></b>", "{0}", "\n\n"):
        assert tr(text) == text
    assert tr(english.Own("Beállítások")) == "Beállítások"        # az üzenet, a jegyzet nem felirat
    assert tr(None) is None and tr(5) == 5


def test_sablon_nem_nyul_at_a_szomszedba(english):
    english._load({"{0} szabad / {1}": "{0} free / {1}", "Kuka": "Trash", "{0}: {1} elem": "{0:t}: {1} items",
                   "{0} elem": "{0} items"})
    assert english.tr("Kuka · 5 GB szabad / 9 GB") == "Trash · 5 GB free / 9 GB"
    assert english.tr("Kuka: 3 elem") == "Trash: 3 items"
    assert english.tr("Minden elem") == "Minden elem"             # rövid sablon csak számmal kezdődő szövegre illik


def test_hosszu_szoveg_nem_akad_meg(english):
    start = time.monotonic()
    english.tr("ismeretlen szó · " * 400)
    english.tr("Mondat. " * 400)
    assert time.monotonic() - start < 3


def test_feliratok_a_kirajzolaskor(app, english_ui):
    from PyQt6.QtWidgets import QComboBox, QLabel
    label = QLabel("Mégse")
    label.show()
    app.processEvents()
    assert label.text() == "Cancel"
    label.setText("Letöltés")                                     # a megjelenés után átírt felirat is
    label.grab()                                                  # valódi kirajzolás, ablakkezelőtől függetlenül
    assert label.text() == "Download"
    label.own_text = True
    label.setText("Letöltés")
    label.grab()
    assert label.text() == "Letöltés"
    label.close()
    combo = QComboBox()
    combo.addItems(["Letöltés", "saját"])
    combo.show()
    assert [combo.itemText(i) for i in range(2)] == ["Download", "saját"]
    combo.close()


def test_kerdes_valaszai_valtozatlanok(app, english_ui):
    """A QInputDialog a látható szöveget adja vissza: ha a szűrő átírná, a hívó nem ismerné fel."""
    from PyQt6.QtWidgets import QComboBox, QInputDialog
    dialog = QInputDialog()
    dialog.setComboBoxItems(["Letöltés", "Mégse"])
    dialog.show()
    combo = dialog.findChild(QComboBox)
    assert [combo.itemText(i) for i in range(2)] == ["Letöltés", "Mégse"]
    dialog.close()


def test_talca_menuje(app, english):
    from PyQt6.QtWidgets import QMenu
    menu = QMenu()
    menu.addAction("Beállítások…")
    menu.addMenu("Letöltés").addAction("Mégse")
    english.translate_menu(menu)
    assert menu.actions()[0].text() == "Settings…"


def test_telefonos_lap(english):
    page = english.web("<h1>Beállítások</h1><button title='Mégse'>Letöltés</button><script>const a='Letöltés', b=`ismeretlen ő`;</script>")
    assert "<h1>Settings</h1>" in page and "title='Cancel'" in page and "const a='Download'" in page and "ismeretlen ő" in page
    english._load({"Kész": "It's <done>"})
    assert "'" not in english.web("<i>Kész</i>") and "<done>" not in english.web("<i>Kész</i>")
    english._load({})
    assert english.web("<h1>Beállítások</h1>") == "<h1>Beállítások</h1>"


@pytest.mark.parametrize("code,month,day,short,field", [
    ("hu", "kész", "kész", "H", "yyyy. MM. dd."), ("en", "December 2026", "Tuesday, Dec 29", "Mon", "yyyy-MM-dd"),
    ("de", "Dezember 2026", "Dienstag, 29. Dez.", "Mo", "dd.MM.yyyy")])
def test_datumok(monkeypatch, code, month, day, short, field):
    from datetime import date
    from kapocs import nyelv
    monkeypatch.setattr(nyelv, "language", code)
    assert nyelv.dated("month", date(2026, 12, 29), "kész") == month
    assert nyelv.dated("day", date(2026, 12, 29), "kész") == day
    assert nyelv.day_short(0, "H").rstrip(".") == short
    assert nyelv.date_form("field", "yyyy. MM. dd.") == field


def test_atnevezes_jelei(tmp_path):
    from kapocs.atnevezes import TOKENS, new_name
    path = tmp_path / "{date} kép.png"
    path.write_text("a")
    for name, number, date, clock in TOKENS.values():              # bármelyik nyelv jele érvényes
        out = new_name(str(path), 1, pattern=f"{name}-{number}-{date}-{clock}")
        assert re.fullmatch(r"\{date\} kép-002-\d{4}-\d\d-\d\d-\d\d-\d\d-\d\d\.png", out)
    assert new_name(str(path), 0, pattern="{más}") == "{más}.png"


def test_potlo_nyelve(app, monkeypatch):
    from kapocs import nyelv, osszetevok
    real = Path.is_file                       # a GitHub próbagépén nincs terminál: a Konsole-t itt odaképzeljük
    monkeypatch.setattr(Path, "is_file", lambda self, **kw: str(self) == "/usr/bin/konsole" or real(self, **kw))
    assert "KAPOCS_NYELV" not in " ".join(osszetevok.terminal(["clamav"], False))
    monkeypatch.setattr(nyelv, "language", "de")
    assert "KAPOCS_NYELV=de" in " ".join(osszetevok.terminal(["clamav"], False))
    script = ("import runpy, sys; sys.argv = ['x', '--status']; import subprocess\n"
              "subprocess.run = lambda *a, **k: type('R', (), dict(returncode=0, stdout=''))\n"
              "print(runpy.run_path(%r, run_name='__main__')['say']('Hiányzó csomagok:'))" % str(ROOT / "kapocs/fuggosegek.py"))
    for code, text in (("de", "Fehlende Pakete:"), ("en", "Missing packages:"), ("", "Hiányzó csomagok:"), ("../x", "Hiányzó csomagok:")):
        done = subprocess.run(["/usr/bin/python3", "-I", "-c", script], capture_output=True, text=True,
                              env={**os.environ, "KAPOCS_NYELV": code}, check=True)
        assert done.stdout.splitlines()[-1] == text
