import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from kapocs import tarhely as t
from kapocs.tolmacs import modellek as m


class Storage(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "tolmacs"
        fake = patch.object(m, "base", return_value=self.root)
        fake.start()
        self.addCleanup(fake.stop)

    def put(self, rel):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"test")
        return path

    def test_scoped_removal(self):
        keep = [self.put(name) for name in ("elozmenyek/test", "hibak.txt", "modellek/egyeb/adat")]
        files = [self.put(name) for name in ("motor/test", "modellek/hang-anna/test", "letoltes/whisper-base/test")]
        self.assertEqual(t.snapshot()["ai"], 12)
        m.remove_all()
        self.assertTrue(all(path.exists() for path in keep))
        self.assertFalse(any(path.exists() for path in files))
        self.assertEqual(t.snapshot()["ai"], 0)

    def test_link(self):
        keep = self.put("egyeb/test")
        (self.root / "motor").symlink_to(keep.parent)
        with self.assertRaises(RuntimeError):
            m.remove_all()
        self.assertTrue(keep.exists())

    def test_lock(self):
        keep = self.put("motor/test")
        with m.exclusive(), self.assertRaises(RuntimeError):
            m.remove_all()
        self.assertTrue(keep.exists())

    def test_resume(self):
        model = m.BY_KEY["whisper-small"]
        path = "letoltes/whisper-small/" + model.files[0].name
        self.put(path + ".part")
        self.assertEqual(t.remaining(model), model.size)
        self.put(path + ".etag")
        self.assertEqual(t.remaining(model), model.size - 4)

    def test_pacman(self):
        with patch.object(t.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "42\n24\n"
            self.assertEqual(t.packages(["mpv"]), 66)
            self.assertIn("-Sp", run.call_args.args[0])
            run.return_value.returncode = 1
            self.assertIsNone(t.packages(["mpv"]))


if __name__ == "__main__":
    unittest.main()
