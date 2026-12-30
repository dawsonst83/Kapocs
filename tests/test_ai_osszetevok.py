"""Offline ellenőrzés, valódi csomagtelepítés és modellletöltés nélkül."""
import unittest
from unittest.mock import patch
from PyQt6.QtWidgets import QApplication, QMessageBox
from kapocs import osszetevok as ui, fuggosegek as deps


class Components(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.manager = ui.Manager()
        self.data = dict(missing=[], available=[], database=False, timer=False)

    def test_ai_only(self):
        with patch.object(ui.modellek, "state", return_value=""), patch.object(ui.Path, "exists", return_value=False):
            self.manager.render(self.data)
            with patch.object(ui, "terminal", return_value=["mock"]) as term, \
                    patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
                    patch.object(self.manager, "run"):
                self.manager.everything()
            packages, _, models = term.call_args.args
            self.assertEqual(packages, [])
            self.assertEqual(models[0], "motor")
            self.assertEqual(set(models), set(ui.modellek.BY_KEY) - {"cuda"})
            self.assertTrue(set(ui.modellek.BASIC) <= set(models))
            self.manager.render(self.data)
            self.assertIn("Nem települt", self.manager.status.text())

    def test_full(self):
        self.assertTrue(set(deps.ALL) <= set(ui.PURPOSE))
        self.data.update(missing=["mpv", "fd"], available=["mpv"])
        with patch.object(ui.modellek, "state", side_effect=lambda k: "regi" if k == "motor" else "kesz"):
            self.manager.render(self.data)
            self.manager.profile.setCurrentIndex(self.manager.profile.findData("full"))
            self.assertEqual(set(self.manager.rows), {"mpv", "motor"})
            self.assertTrue(all(row.checkState(0) == ui.CHECK for row in self.manager.rows.values()))

    def test_complete(self):
        with patch.object(ui.modellek, "state", return_value="kesz"):
            self.manager.render(self.data)
            self.assertFalse(self.manager.rows)

    def test_cli(self):
        with patch.object(deps, "install_selection") as packages, patch.object(deps.subprocess, "run") as run:
            run.return_value.returncode = 0
            deps.cli(["--models", "motor"])
            packages.assert_not_called()
            self.assertEqual(run.call_args.args[0][-2:], ["--telepit", "motor"])
            deps.cli(["--selected", "mpv", "--models", "hang-anna"])
            packages.assert_called_once_with(["mpv"], False)
            self.assertEqual(run.call_args.args[0][-1], "hang-anna")


if __name__ == "__main__":
    unittest.main()
