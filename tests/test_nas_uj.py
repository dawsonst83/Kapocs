"""Kapcsolat nélkül, ideiglenes fájlokkal futó NAS-próbák."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from kapocs import halozati as net
from kapocs.fajlkezelo import FileOps


class Network(unittest.TestCase):
    def test_address(self):
        self.assertEqual(net.server_of("sshfs#user@[fd00::7]:/video", "fuse.sshfs"), "fd00::7")

    def test_discovery(self):
        record = "=;eth0;IPv4;NAS;_smb._tcp;local;nas.local;192.168.1.4;445;"
        self.assertEqual(net.advertised("\n".join([record, record, record.replace("445", "0"),
                          record.replace("_smb", "_http")])), [("192.168.1.4", "smb", 445)])

    def test_parallel(self):
        status = net.NetStatus()
        wait, fast = threading.Event(), threading.Event()
        def probe(host, port):
            if host == "slow":
                wait.wait(2)
            else:
                fast.set()
            return False
        with patch.object(net, "reachable", probe):
            status.is_up("slow", 445)
            status.is_up("fast", 445)
            try:
                self.assertTrue(fast.wait(1))
            finally:
                status.forget()
                wait.set()

    def test_capacity(self):
        cache = net.Capacity()
        with tempfile.TemporaryDirectory() as folder:
            cache._probe(folder)
            total, free, dead = cache.read(folder)
            self.assertGreater(total, 0)
            self.assertFalse(dead)
            self.assertLessEqual(free, total)


class Transfers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "film"
        self.src.write_bytes(b"0123456789" * 50)
        self.dest = Path(tmp.name) / "out"
        self.dest.mkdir()
        self.part = self.dest / "film.kapocs-part"
        self.target = self.dest / "film"
        self.ops = FileOps()
        self.ops.CHUNK = 100
        self.ops._tick = lambda *args: self.ops.cancel()

    def test_resume(self):
        self.ops._resume(str(self.src), str(self.dest))
        self.assertEqual(self.part.read_bytes(), self.src.read_bytes()[:100])
        op = FileOps()
        op._resume(str(self.src), str(self.dest))
        self.assertEqual(self.target.read_bytes(), self.src.read_bytes())
        self.assertFalse(self.part.exists())

    def test_wrong_partial(self):
        self.part.write_bytes(b"wrong")
        self.ops._resume(str(self.src), str(self.dest))
        self.assertEqual(self.part.read_bytes(), b"wrong")
        self.assertFalse(self.target.exists())

    def test_existing(self):
        self.target.write_bytes(b"existing")
        self.ops._resume(str(self.src), str(self.dest))
        self.assertEqual(self.target.read_bytes(), b"existing")

    def test_cancel_copy_and_move(self):
        for move in (False, True):
            self.ops._cancel.clear()
            self.ops._same_fs = lambda *_: False
            self.ops._work([str(self.src)], str(self.dest), move)
            self.assertEqual(self.src.read_bytes(), b"0123456789" * 50)
            self.assertFalse(self.target.exists())

    def test_cancel_same_volume(self):
        self.ops.sig_cancellable.connect(lambda active: self.ops.cancel() if active else None)
        self.ops._work([str(self.src)], str(self.dest), True)
        self.assertTrue(self.src.exists())
        self.assertFalse(self.target.exists())
