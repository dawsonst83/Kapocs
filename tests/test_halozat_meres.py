import unittest
from unittest.mock import patch
from kapocs import halozat_meres as hm


class Speed(unittest.TestCase):
    def test_bad_reply(self):
        with patch.object(hm.http.client, "HTTPSConnection") as factory:
            connection = factory.return_value
            connection.getresponse.return_value.status = 503
            with self.assertRaises(ValueError):
                hm.measure(lambda _: None)
            connection.close.assert_called_once()

    def test_widget(self):
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        with patch.object(hm, "QThreadPool") as pool:
            widget = hm.SpeedTest()
            pool.globalInstance.assert_not_called()
            widget.button.click()
            pool.globalInstance.return_value.start.assert_called_once()
            self.assertFalse(widget.button.isEnabled())
            widget.finish("OK")
            self.assertTrue(widget.button.isEnabled())


if __name__ == "__main__":
    unittest.main()
