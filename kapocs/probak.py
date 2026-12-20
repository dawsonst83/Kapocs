"""A telepített példányban is elérhető gyors próbák."""
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class KapocsTests(unittest.TestCase):
    def test_felulet(self):
        from kapocs.beallitasok import SettingsDialog
        from kapocs.main import Controller
        self.assertTrue(callable(SettingsDialog) and callable(Controller))

    def test_fajlkuldes_utvonal(self):
        from kapocs.localsend import safe_parts
        self.assertEqual(safe_parts("../képek/nyár.jpg"), ["képek", "nyár.jpg"])

    def test_frissites_verzioszam(self):
        from kapocs.frissites import version_tuple
        self.assertGreater(version_tuple("v3.10.0"), version_tuple("3.9.9"))

    def test_forditasok(self):
        for lang in ("en", "de"):
            path = Path(__file__).with_name(f"ui_{lang}.json")
            self.assertTrue(json.loads(path.read_text(encoding="utf-8"))["Lebegő gombok"])

    def test_beallitasok_visszaallitasa(self):
        from PyQt6.QtCore import QSettings
        from kapocs.extra_adatok import remember, restore
        with TemporaryDirectory() as folder:
            st = QSettings(folder + "/test.ini", QSettings.Format.IniFormat)
            st.setValue("extra/rim", True)
            remember(st, "themes", "próba")
            st.setValue("extra/rim", False)
            restore(st, "themes", "próba")
            self.assertTrue(st.value("extra/rim", type=bool))

    def test_gomb_es_fenyperem(self):
        import PyQt6.QtWebEngineWidgets  # noqa: F401
        from PyQt6.QtWidgets import QApplication, QToolButton
        from kapocs.extrak import ButtonLift, Glow
        app = QApplication.instance() or QApplication([])
        button = QToolButton()
        button.resize(38, 38)
        glow = Glow(button, compact=True)
        glow.setGeometry(button.rect())
        effect = ButtonLift(button)
        button.setGraphicsEffect(effect)
        effect.frame(1.0)
        button.show()
        app.processEvents()
        self.assertFalse(button.grab().isNull())
        self.assertEqual(button.height(), 38)
        button.close()


if __name__ == "__main__":
    if importlib.util.find_spec("pytest"):
        import pytest
        print("Kapocs önellenőrzés · pytest")
        sys.exit(pytest.main(["-v", "--color=no", "-p", "no:cacheprovider", "--noconftest",
                              "-c", "/dev/null", __file__]))
    print("Kapocs önellenőrzés · unittest")
    unittest.main(verbosity=2)
