"""Fájlműhely – izolált, helyi próbák."""
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
import zipfile

from PyQt6.QtWidgets import QApplication, QWidget, QMenu
from PyQt6.QtCore import QSettings
from PyQt6.QtGui import QImage
from kapocs import mappamuvelet as ops, fajlmuhely as ui


def running():
    return False


class Workshop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.a, self.b = root/"a", root/"b"
        self.a.mkdir()
        self.b.mkdir()
        (self.a/"teszt.txt").write_text("Árvíz")
        self.page = QWidget()
        self.page.light = SimpleNamespace(on=lambda key: False)
        self.page.ctrl = SimpleNamespace(settings=QSettings(str(root/"prefs.ini"), QSettings.Format.IniFormat))
        self.page.icons = QWidget()
        self.page.main = self.page
        self.page.second = None
        self.page._open_path = lambda path: None
        self.page.current = lambda: str(self.a)

    def tearDown(self):
        for win in self.page.findChildren(ui.Panel):
            win.close()
        self.page.deleteLater()
        self.app.processEvents()

    def test_compare(self):
        self.assertEqual(ops.compare(self.a, self.b, running), [("Csak a forrásban", "teszt.txt")])
        pairs = [("teszt.txt", "teszt.txt")]
        ops.copy_new(self.a, self.b, pairs)
        self.assertFalse(ops.compare(self.a, self.b, running))
        (self.b/"teszt.txt").write_text("Árvíx")
        self.assertEqual(len(ops.compare(self.a, self.b, running)), 1)
        with self.assertRaises(OSError):
            ops.copy_new(self.a, self.b, pairs)
        self.assertEqual((self.b/"teszt.txt").read_text(), "Árvíx")

    def test_links(self):
        (self.b/"link").symlink_to(self.a)
        self.assertEqual(ops.scan(self.b, running), {})
        for name in ("link/kint", "../kint", "/kint"):
            with self.assertRaises(ValueError):
                ops.copy_new(self.a, self.b, [("teszt.txt", name)])

    def test_history(self):
        old = ops.scan(self.a, running)
        path = self.a/"teszt.txt"
        self.assertTrue(ops.matches(path, ["*.txt","ÁRVÍZ","kék",1], old[path.name], "Kék"))
        path.rename(self.a/"új.txt")
        self.assertEqual(list(ops.changes(old, ops.scan(self.a, running))), [("Átnevezve innen: teszt.txt","új.txt")])

    def test_recipe(self):
        img = QImage(40,40,QImage.Format.Format_RGB32)
        img.fill(1234)
        src = self.a/"kép.png"
        img.save(str(src))
        ops.recipe([src], self.b, "minta", 10, True)
        with zipfile.ZipFile(self.b/"minta.zip") as z:
            self.assertEqual(QImage.fromData(z.read("minta001.png")).width(), 10)

    def test_views(self):
        page = self.page
        menu = QMenu(page)
        ui.menu(menu, page, [str(self.a/"teszt.txt")], str(self.a))
        self.assertEqual(menu.actions()[0].text(), "Fájlműhely")
        ui.dashboard(page, self.a, False)
        ui.dashboard(page, self.a, True)
        ui.view(page, self.a, "Kitekintő")
        ui.view(page, self.a, "Galériafal")
        ui.view(page, self.a, "Típus")
        ui.timeline(page, self.a)
        ui.pair(page, self.a, self.b)
        ui.organize(page, self.a, "Dátum")
        ui.search(page, self.a, [str(self.a), ["*", "árvíz", "", 0]])
        panels = page.findChildren(ui.Panel)
        self.assertEqual(len(panels), 9)
        end = time.monotonic()+5
        while time.monotonic() < end and any(w.info.text().startswith("Folyamatban") for w in panels):
            self.app.processEvents()
            time.sleep(.01)
        for w in panels:
            self.assertGreater(w.list.count(), 0, w.windowTitle() + w.info.text())

    def test_hidden_and_cancel(self):
        (self.a/".hidden").write_text("teszt.txt\n")
        self.assertEqual(ops.scan(self.a, running), {})
        (self.a/"visible").touch()
        with self.assertRaises(InterruptedError):
            ops.scan(self.a, lambda: True)

    def test_effects(self):
        from PyQt6.QtCore import QRect, QSize
        from PyQt6.QtGui import QPainter
        from PyQt6.QtWidgets import QListView
        self.page.icons = QListView()
        self.page.icons.setIconSize(QSize(64, 64))
        self.page.light.on = lambda key: True
        ui.setup(self.page)
        paint = self.page.icons.folder_layers
        model = SimpleNamespace(filePath=lambda i: str(self.a), isDir=lambda i: True)
        index = SimpleNamespace(model=lambda: model)
        img = QImage(120,120,QImage.Format.Format_RGB32)
        img.fill(0)
        painter = QPainter(img)
        paint.paint(painter, index, QRect(0,0,100,100))
        painter.end()
        self.assertTrue(paint.pool.waitForDone(3000))
        self.app.processEvents()
        self.assertEqual(paint.cache[str(self.a)][1]["Dokumentumok"], len("Árvíz".encode()))
        win = ui.Panel(self.page, "Próba", self.a)
        values = []
        ui.animate(win, values.append)
        win.animation.setCurrentTime(380)
        self.assertEqual(values[-1], 1.)
        self.page.light.on = lambda key: False
        values.clear()
        ui.animate(win, values.append)
        self.assertEqual(values, [1.])

    def test_fat_copy(self):
        from unittest.mock import patch
        with patch.object(ops.os, "link", side_effect=PermissionError()):
            ops.copy_new(self.a, self.b, [("teszt.txt", "mappa/fájl.txt")])
        self.assertEqual((self.b/"mappa/fájl.txt").read_text(), "Árvíz")
