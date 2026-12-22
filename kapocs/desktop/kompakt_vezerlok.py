"""A kis asztali OpenRGB- és hűtéskártya vezérlői."""

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QSizePolicy, QWidget

from kapocs.common import desktop_prism, prism_stops, crystal, crystal_fill, glass_color, on_dark, paint_crystal
from kapocs.kezdolap_hutes import _CoolerControlController
from kapocs.kezdolap_openrgb import OpenRGBCard


def paint_desktop_glass(widget, glass, layer="cards"):
    rect = QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
    if rect.isEmpty():
        return
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    dark = on_dark()
    if glass:
        gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        gradient.setColorAt(0, glass_color(53, 56, 76, 182) if dark else glass_color(255, 255, 255, 174))
        gradient.setColorAt(1, glass_color(24, 28, 38, 150) if dark else glass_color(255, 244, 244, 108))
        if desktop_prism():
            gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
            gradient.setStops(prism_stops())
        from kapocs.felulet import alpha
        brush = crystal_fill(gradient)
        if isinstance(brush, QColor):
            brush.setAlpha(alpha(layer, brush.alpha()))
        else:
            for pos, color in brush.stops():
                color.setAlpha(alpha(layer, color.alpha()))
                brush.setColorAt(pos, color)
        painter.setBrush(brush)
    else:
        painter.setBrush(widget.palette().base())
    border = QColor(255, 255, 255, 110 if dark else 225)
    sparkling = glass and crystal()["strength"] > 0
    painter.setPen(Qt.PenStyle.NoPen if sparkling else QPen(border, 1))
    painter.drawRoundedRect(rect, 14, 14)
    painter.end()
    if sparkling:
        paint_crystal(widget)


class DesktopOpenRGBCard(OpenRGBCard):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("desktop_openrgb")
        self.setAutoFillBackground(False)
        self.glass_options = getattr(parent, "ctrl", None)
        self.lay.setContentsMargins(12, 8, 12, 8)
        self.lay.setSpacing(3)
        self.side.setMinimumWidth(0)
        self.side.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

        panel = QWidget()
        grid = QGridLayout(panel)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        for control in (self.refresh, self.effects_button, self.device, self.mode, self.pick_color,
                        self.set_brightness, self.brightness, self.apply, self.profiles,
                        self.load_profile, self.save_profile):
            control.setParent(panel)
            control.setFixedHeight(21)
            control.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            control.setStyleSheet("font-size: 11px; padding: 1px 5px;")

        for control, label in ((self.device, "Eszköz"), (self.mode, "Mód"), (self.profiles, "Profil")):
            control.setAccessibleName(label)
            control.setToolTip(label)
            control.setPlaceholderText(label)
            control.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            control.setMinimumContentsLength(4)

        self.refresh.setText("Keresés")
        self.effects_button.setText("Effektek")
        self.pick_color.setText("Szín…")
        self.set_brightness.setText("Fényerő")
        self.brightness.setMinimumWidth(47)
        self.load_profile.setText("Profil betöltése")
        self.save_profile.setText("Profil mentése")

        brightness = QHBoxLayout()
        brightness.setSpacing(1)
        brightness.addWidget(self.set_brightness, 1)
        brightness.addWidget(self.brightness, 1)
        for row, pair in enumerate((
            (self.refresh, self.effects_button),
            (self.device, self.mode),
            (self.pick_color, None),
            (self.apply, self.profiles),
            (self.load_profile, self.save_profile),
        )):
            for column, control in enumerate(pair):
                if control is not None:
                    grid.addWidget(control, row, column)
        grid.addLayout(brightness, 2, 1)
        self.controls.setWidget(panel)
        self.controls.viewport().setAutoFillBackground(False)
        panel.setAutoFillBackground(False)


    def paintEvent(self, event):
        glass = self.glass_options is None or self.glass_options.opt("glass", True)
        paint_desktop_glass(self, glass)


class DesktopCoolingController(_CoolerControlController):
    def __init__(self, ctrl, card):
        super().__init__(ctrl, card)
        card.lay.setContentsMargins(12, 8, 12, 8)
        card.lay.setSpacing(3)
        card.side.setMinimumWidth(0)
        card.side.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.mode_picker.setFixedHeight(22)
        self.fans_grid.setVerticalSpacing(3)

    def _arrange_fans(self):
        for row in self._fan_rows:
            row.layout().setContentsMargins(0, 0, 0, 0)
            row.layout().setSpacing(1)
            row.bar.setFixedHeight(4)
        super()._arrange_fans()
