"""A széles GPU-kártyán megjelenő hardverértékek."""
from PyQt6.QtWidgets import QGridLayout, QLabel, QVBoxLayout, QWidget


def _value(value, unit, decimals=0, factor=1):
    if value is None:
        return "–"
    return f"{value / factor:.{decimals}f}".replace(".", ",") + f" {unit}"


def _pair(data, key, reference, unit, decimals=0, factor=1):
    current = data.get(key)
    maximum = data.get(reference)
    value = _value(current, unit, decimals, factor)
    if maximum is not None:
        value += " / " + _value(maximum, unit, decimals, factor)
    return value


class GpuDetails(QWidget):
    def __init__(self, *, frequency_ratio=False):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(9)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)
        titles = (
            ("load", "Órajelarány" if frequency_ratio else "Kihasználtság"), ("clock", "Grafikus órajel"),
            ("power", "Energiafogyasztás"), ("memory", "Videómemória"),
            ("memory_clock", "Memóriaórajel"), ("temp", "Hőmérséklet"),
            ("encoder", "Videókódolás"), ("decoder", "Videódekódolás"),
        )
        self.metrics = {}
        for i, (key, caption) in enumerate(titles):
            cell = QVBoxLayout()
            cell.setSpacing(2)
            label = QLabel(caption)
            label.setWordWrap(True)
            label.setProperty("muted", True)
            cell.addWidget(label)
            value = QLabel("–")
            value.setWordWrap(True)
            value.setStyleSheet("font-weight: 650; font-size: 15px;")
            cell.addWidget(value)
            self.grid.addLayout(cell, i // 2, i % 2)
            self.metrics[key] = value

    def set_sample(self, data):
        values = {
            "load": _value(data.get("load"), "%"),
            "clock": _pair(data, "clock", "clock_max", "GHz", 2, 1000),
            "power": _pair(data, "power", "power_limit", "W", 1),
            "memory": _pair(data, "vram_used", "vram_total", "GiB", 2, 2 ** 30),
            "memory_clock": _pair(data, "memory_clock", "memory_clock_max", "GHz", 2, 1000),
            "temp": _value(data.get("temp"), "°C"),
            "encoder": _value(data.get("encoder"), "%"),
            "decoder": _value(data.get("decoder"), "%"),
        }
        for key, text in values.items():
            self.metrics[key].setText(text)
