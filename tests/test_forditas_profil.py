"""Profilkövetés és gépteszt valódi modell vagy mikrofon nélkül."""
from types import SimpleNamespace
from unittest.mock import patch

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QComboBox, QDialog, QTabWidget, QVBoxLayout

from kapocs.forditas_beallitasok import TranslationSettings
from kapocs.tolmacs import diagnosztika, modellek
from kapocs.tolmacs.vezerlo import Vezerlo


def test_ajanlas():
    sample = dict(arany=.04, forditas=.2, hangido=.1, hossz=5, eszkoz="NVIDIA GPU", vram=8000)
    suggest = diagnosztika.suggested_profile
    assert suggest("whisper-small", sample, 16000) == "ultra"
    assert suggest("whisper-small", dict(sample, vram=2000), 16000) == "normal"
    assert suggest("whisper-small", dict(sample, arany=.8), 16000) == "eco"
    assert suggest("whisper-small", sample, 1500) == "eco"
    del sample["forditas"]
    assert suggest("whisper-small", sample, 16000) == "normal"


def test_profil_es_meres(app, tmp_path):
    st = QSettings(str(tmp_path / "profil.ini"), QSettings.Format.IniFormat)
    st.setValue("tolmacs/whisper", "whisper-base")
    dialog = QDialog()
    dialog.ctrl = SimpleNamespace(settings=st, window=dialog, opt=lambda _, default: default)
    dialog.performance = QComboBox(dialog)
    for mode in ("eco", "normal", "ultra", "legacy"):
        dialog.performance.addItem(mode, mode)
    dialog.tabs = QTabWidget(dialog)
    with patch.object(modellek, "usable", return_value=False):
        page = TranslationSettings(dialog, QVBoxLayout(dialog))
        page.benchmark.click()
        assert "Whisper" in page.result.text()
    page.profile.setCurrentIndex(page.profile.findData("linked"))
    assert page.fields["whisper"].currentData() == "whisper-tiny"
    dialog.performance.setCurrentIndex(2)
    assert page.fields["kontextus"].currentData()
    st.setValue("performance/mode", "ultra")
    page.save()
    assert page.options["whisper"] == "whisper-large-v3"
    assert st.value("tolmacs/whisper") == "whisper-base"
    st.setValue("performance/mode", "eco")
    assert page.options["whisper"] == "whisper-tiny"
    with patch.object(modellek, "installed", side_effect=lambda g: ["hang-anna" if g == "hang" else "whisper-small"]), \
            patch.object(modellek, "usable", return_value=True), patch.object(Vezerlo, "measure"):
        page.benchmark.click()
        page.benchmark.click()
        assert page.probe is None
        page.benchmark.click()
        page.memory = 8000
        page.probe.measured.emit(dict(arany=.2, forditas=.2, hangido=.1, hossz=5, eszkoz="CPU", masodperc=1))
        assert "Közepes" in page.result.text()
        page.accept_profile.click()
        assert page.options["profil"] == "linked"
        page.save()
        assert page.options["profil"] == "normal"
    page.profile.setCurrentIndex(page.profile.findData("custom"))
    page.save()
    assert page.options["whisper"] == "whisper-base"
    dialog.close()


def test_meresi_folyamat():
    from threading import Event
    from kapocs.tolmacs import worker, beszedszintezis

    done = Event()
    messages = []

    def tell(kind, **data):
        messages.append((kind, data))
        done.set()

    with patch.object(beszedszintezis, "Voice") as voice, patch.object(worker, "Recognizer") as recognizer, \
            patch.object(worker, "Translator") as translator, patch.object(diagnosztika, "free_vram_mb", return_value=8000):
        voice.return_value.rate = 16000
        voice.return_value.say.return_value = bytes(32000)
        recognizer.return_value.device = "CPU"
        translator.return_value.translate.return_value = "Rövid próba."
        engine = worker.Engine(tell)
        engine.measure({"hang": "teszt", "whisper": "teszt", "profil": True, "forditok": {"en-hu": "teszt"}})
        assert done.wait(5)
        kind, data = messages[0]
        assert kind == "sebesseg" and data["hossz"] == 1
        assert recognizer.return_value.hear.call_count == 3
        assert voice.return_value.say.call_count == 2
        assert "forditas" in data and "hangido" in data
        for _ in range(2):
            engine.pieces.put(None)
        assert engine._catch_up()
        engine.options["felzarkozas"] = False
        assert not engine._catch_up()
