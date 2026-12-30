import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from PyQt6.QtWidgets import QApplication
from kapocs import gepadatok as g


class TestConfiguration(unittest.TestCase):
    def test_inventory(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "proc").mkdir()
            (root / "proc/meminfo").write_text("MemTotal: 33554432 kB")
            samples = {"lscpu": ["Model name: Ryzen 5 5500U"], "udevadm": [
                "MEMORY_DEVICE_0_TYPE=DDR4", "MEMORY_DEVICE_0_SERIAL_NUMBER=PRIVATE"],
                "lspci": ['00:01.0 "VGA compatible controller" "AMD" "Radeon"']}
            with patch.object(g, "command", side_effect=lambda exe, *a: samples[exe]):
                rows = str(g.inventory(root))
            for value in ("Ryzen", "DDR4", "32.00 GiB", "Radeon"):
                self.assertIn(value, rows)
            self.assertNotIn("PRIVATE", rows)

    def test_filter_copy(self):
        app = QApplication.instance() or QApplication([])
        with patch.object(g.Configuration, "scan"):
            dialog = g.Configuration(None)
        dialog.show_rows([("Memória", "Típus", "DDR4"), ("Grafika", "GPU", "Radeon")])
        dialog.search.setText("ddr")
        self.assertEqual(dialog.tree.topLevelItemCount(), 1)
        with patch.object(g.QApplication, "clipboard") as cb:
            dialog.copy_rows()
            cb.return_value.setText.assert_called_once_with("Memória\n  Típus: DDR4")
        dialog.search.setText("nincs ilyen")
        self.assertFalse(dialog.copy.isEnabled())


if __name__ == "__main__":
    unittest.main()
