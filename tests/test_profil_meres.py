import unittest
from unittest.mock import patch, Mock
from PyQt6.QtWidgets import QApplication, QComboBox
from PyQt6.QtCore import QEventLoop, QTimer
from kapocs import profil_meres as pm


class TestProfile(unittest.TestCase):
    def test_profiles(self):
        for inputs, expected in [
            ((10, 20, 5, 15, 120, False, 2), "ultra"),
            ((10, 20, 5, 15, 120, True, 2), "auto"),
            ((85, 20, 5, 15, 120, False, 2), "eco"),
            ((10, 1, 5, 15, 120, False, 2), "eco"),
            ((10, 20, 5, None, 120, False, 2), "normal"),
            ((10, 20, 5, 15, None, False, 2), "normal"),
            ((10, 20, 240, 15, 120, False, 2), "eco"),
        ]:
            self.assertEqual(pm.recommend(*inputs)[0], expected)

    def test_measure(self):
        system = Mock()
        system.CpuMeter.return_value.sample.return_value = 12
        system.GpuMeter.return_value.sample.return_value = {"load": 16}
        system.memory.return_value = (32 << 30, 8 << 30, 0)
        with patch("kapocs.rendszer", system, create=True), patch("kapocs.profil.battery", return_value=False), \
                patch.object(pm, "write_speed", return_value=200):
            self.assertEqual(pm.measure()[0], "ultra")

    def test_ui(self):
        app = QApplication.instance() or QApplication([])
        combo = QComboBox()
        combo.addItem("Eco", "eco")
        combo.addItem("Ultra", "ultra")
        widget = pm.ProfileTest(combo)
        loop = QEventLoop()
        timer = QTimer()
        timer.timeout.connect(lambda: loop.quit() if widget.start.isEnabled() else None)
        timer.start(10)
        QTimer.singleShot(2000, loop.quit)
        with patch.object(pm, "measure", return_value=("ultra", "Teszt")):
            widget.start.click()
            loop.exec()
        self.assertEqual(widget.result.text(), "Teszt")
        self.assertEqual(combo.currentData(), "eco")
        widget.apply.click()
        self.assertEqual(combo.currentData(), "ultra")
        widget.finish("auto", "Akkumulátor")
        self.assertIn("Teszt", widget.comparison.text())
        self.assertFalse(widget.comparison.isHidden())


if __name__ == "__main__":
    unittest.main()
