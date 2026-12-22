"""Közös megjelenítési beállítások. A csúszkák százalékban értendők."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSlider

OPTIONS = {
    "buttons": ("Gombok áttetszősége", 70, 0, 95),
    "cards": ("Kártyák áttetszősége", 50, 0, 100),
    "bars": ("Sávok áttetszősége", 50, 0, 100),
    "motion": ("Animációk sebessége", 100, 25, 200),
}
VALUES = {key: opt[1] for key, opt in OPTIONS.items()}
KEYS = tuple("ui/" + key for key in OPTIONS)


def read(settings, key):
    _, default, low, high = OPTIONS[key]
    try:
        return max(low, min(high, int(settings.value("ui/" + key, default))))
    except (TypeError, ValueError):
        return default


def load(settings):
    from .folyekony_uveg import button_style
    VALUES.update({key: read(settings, key) for key in OPTIONS})
    VALUES["quiet"] = any(settings.value(key, False, type=bool)
                          for key in ("glass/reduced", "extra/eco"))
    button_style.cache_clear()


def quiet_motion():
    return VALUES.get("quiet", False)


def controls(settings, layout):
    sliders = {}
    for key, (title, default, low, high) in OPTIONS.items():
        row = QHBoxLayout()
        row.addWidget(QLabel(title))
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setAccessibleName(title)
        slider.setRange(low, high)
        slider.setValue(read(settings, key))
        row.addWidget(slider, 1)
        value = QLabel(f"{slider.value()}%")
        value.setMinimumWidth(value.fontMetrics().horizontalAdvance("200%"))
        slider.valueChanged.connect(lambda n, label=value: label.setText(f"{n}%"))
        row.addWidget(value)
        layout.addLayout(row)
        sliders[key] = slider
    return sliders


def speed():
    return VALUES["motion"] / 100


def duration(ms):
    return max(1, round(ms / speed()))


def alpha(key, original):
    # A középállás megtartja a téma árnyalatait és a saját üvegbeállítást.
    value = VALUES[key]
    mid = OPTIONS[key][1]
    if value >= mid:
        return round(original * (100 - value) / (100 - mid))
    return round(255 - (255 - original) * value / mid)
