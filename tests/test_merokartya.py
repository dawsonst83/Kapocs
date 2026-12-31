"""Offline mérések és valós Qt-rajzolás, hálózat és AI-modellek nélkül."""
import io
import unittest
from unittest.mock import patch, Mock

from PyQt6.QtWidgets import QApplication
from kapocs import halozat_meres as network
from kapocs.merokartya import Meter


class VisualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["meres"])

    def test_missing_gpu_and_retry(self):
        card = Meter("system")
        card.feed(dict(cpu=90, gpu=None, ram=65, disk=None))
        for _ in range(50):
            card.animate()
        self.assertEqual(card.display["cpu"], 90)
        self.assertNotIn("gpu", card.display)
        self.assertFalse(card.grab().isNull())
        card.clear()
        self.assertTrue(card.isHidden())
        self.assertFalse(card.timer.isActive())
        self.assertFalse(card.data)

    def test_translation_partial(self):
        card = Meter("translation")
        card.resize(310, 162)
        card.feed(dict(masodperc=0, hangido=0, profile="Közepes"))
        self.assertNotIn("forditas", card.data)
        self.assertFalse(card.grab().isNull())
        card.clear()

    def test_network_offline(self):
        card = Meter("network")
        with patch.object(network.http.client, "HTTPSConnection") as factory:
            connection = factory.return_value
            def response():
                path = connection.request.call_args.args[1]
                length = int(path.split("=")[-1]) if "=" in path else 0
                return Mock(status=200, read=io.BytesIO(bytes(length)).read)
            connection.getresponse.side_effect = response
            network.measure(lambda _: None, card.feed)
            self.assertEqual(connection.request.call_count, 12)
            self.assertEqual(len(card.history["down"]), 19)
            self.assertEqual(len(card.history["up"]), 3)
            self.assertIn("jitter", card.data)
            self.assertFalse(card.grab().isNull())
            card.clear()
            self.assertFalse(card.history["down"])
            connection.close.assert_called_once()

    def test_incomplete_download(self):
        with patch.object(network.http.client, "HTTPSConnection") as factory:
            connection = factory.return_value
            connection.getresponse.return_value = Mock(status=200, read=lambda _: b"")
            with self.assertRaises(ValueError):
                network.measure(lambda _: None)
            connection.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
