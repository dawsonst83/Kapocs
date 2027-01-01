"""Az újraindítás célja csak tesztfolyamat, a valódi Kapocs nem indul el."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PyQt6.QtCore import QSettings
from kapocs.inditasvedelem import StartupGuard, OPTION, PENDING


class Startup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "attempt"
        self.settings = QSettings(str(self.path.with_suffix(".ini")), QSettings.Format.IniFormat)
        command = [sys.executable, "-I", "-B", "-c",
                   "import os,sys,pathlib;pathlib.Path(sys.argv[1]).write_text(os.environ['KAPOCS_STARTUP_RETRY'])",
                   str(self.path)]
        self.guard = StartupGuard(self.settings, command)
        self.addCleanup(self.guard.finish)

    def test_disabled(self):
        self.settings.setValue(OPTION, False)
        self.guard.begin()
        self.assertIsNone(self.guard.child)
        self.assertFalse(self.settings.contains(PENDING))

    def test_quit(self):
        self.guard.begin()
        self.guard.closing()
        self.guard.child.wait(timeout=5)
        self.assertFalse(self.path.exists())
        self.assertFalse(self.settings.contains(PENDING))

    def test_unexpected_exit(self):
        self.guard.begin()
        self.guard.child.stdin.close()
        self.guard.child.wait(timeout=6)
        self.assertEqual(self.path.read_text(), "1")
        self.assertTrue(StartupGuard(self.settings, [], retry=True).safe)
        self.settings.setValue(PENDING, True)
        retry = StartupGuard(self.settings, [])
        self.assertTrue(retry.safe)
        retry.begin()
        self.assertIsNone(retry.child)
        self.assertFalse(StartupGuard(self.settings, []).safe)

    def controller(self):
        ctrl = Mock(quitting=False, locked=False)
        ctrl._busy.return_value = False
        ctrl.updater.busy = False
        ctrl.app.activeModalWidget.return_value = None
        ctrl.window.isVisible.return_value = True
        ctrl.window.isMinimized.return_value = False
        ctrl.window.width.return_value = 900
        ctrl.window.height.return_value = 600
        return ctrl

    def test_healthy(self):
        self.guard.begin()
        self.guard.shown = -10
        self.guard.check(self.controller())
        self.guard.child.wait(timeout=5)
        self.assertTrue(self.guard.finished)
        self.assertFalse(self.path.exists())

    def test_strip_and_busy(self):
        c = self.controller()
        c.window.height.return_value = 6
        self.guard.started = True
        self.guard.child = Mock()
        self.guard.child.poll.return_value = None
        with patch("kapocs.inditasvedelem.time.monotonic", side_effect=[1, 5, 14, 15]):
            self.guard.check(c)
            self.guard.check(c)
            c.app.quit.assert_not_called()
            c._busy.return_value = True
            self.guard.check(c)
            c.app.quit.assert_not_called()
            c._busy.return_value = False
            self.guard.check(c)
            c.app.quit.assert_called_once()
            self.assertTrue(self.guard.retry_on_exit)
