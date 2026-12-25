"""A kattintható asztal kompakt kártyanézetei."""

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from kapocs import kezdolap_racs
from kapocs.kezdolap import HomePage
from kapocs.common import icon_style, paint_bar_rim
from .kompakt_vezerlok import paint_desktop_glass


class DesktopHeaderGlass(QWidget):
    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(6)

    def paintEvent(self, event):
        glass = self.ctrl.opt("glass", True)
        paint_desktop_glass(self, glass, "bars")
        if glass and icon_style() == "liquid":
            paint_bar_rim(self, QRectF(self.rect()))


class DesktopHomePage(HomePage):
    def __init__(self, *args, **kwargs):
        self.compact_sizes = {}
        self.gpu_row = None
        self.gpu_side_by_side = False
        self.header_glass = None
        super().__init__(*args, **kwargs)
        self.wrap_header()

    def wrap_header(self):
        outer = self.home_body_layout
        index = next(i for i in range(outer.count()) if outer.itemAt(i).layout() is self.header_layout)
        outer.takeAt(index)
        self.header_layout.setParent(None)
        self.header_glass = DesktopHeaderGlass(self.ctrl)
        self.header_glass.layout().addLayout(self.header_layout)
        outer.insertWidget(index, self.header_glass)
        margins = outer.contentsMargins()
        outer.setContentsMargins(margins.left(), 0, margins.right(), margins.bottom())
        self.home_scroll.setViewportMargins(0, 0, 0, 0)
        self._layout_peripherals(self._home_width())

    def _layout_peripherals(self, width):
        super()._layout_peripherals(width)
        if self.header_glass is not None and not self.periph_inline:
            layout = self.header_glass.layout()
            if layout.indexOf(self.periph_panel) < 0:
                layout.addWidget(self.periph_panel)


    def _wifi_panel_fits(self, span, width):
        return width * span >= 390 * kezdolap_racs.COLS

    def _reflow(self):
        super()._reflow()
        changed = self.update_compact_cards()
        clean_is_sized = self.update_compact_clean()
        memory_is_sized = self.update_compact_memory()
        if changed or clean_is_sized or memory_is_sized:
            self.dash.place(self._home_width())

    def update_compact_memory(self):
        height = self.dash.height_of("mem")
        compact = 0 < height <= 185
        layout = self.c_mem.lay
        self.mem_big.setVisible(not compact)
        layout.setContentsMargins(*(12, 8, 12, 8) if compact else (16, 14, 16, 14))
        layout.setSpacing(3 if compact else 4)
        layout.itemAt(layout.indexOf(self.mem_big) + 1).spacerItem().changeSize(
            0, 0 if compact else 10, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed
        )
        return height > 0

    def update_compact_clean(self):
        self.c_clean.lay.setContentsMargins(12, 8, 12, 8)
        self.c_clean.lay.setSpacing(3)
        self.clean_summary_layout.setDirection(QBoxLayout.Direction.LeftToRight)
        self.clean_button_layout.setDirection(QBoxLayout.Direction.LeftToRight)
        line_height = self.clean_info.fontMetrics().lineSpacing()
        self.clean_info.setFixedHeight(2 * line_height + 4)
        self.clean_info.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.clean_info.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.clean_info.setToolTip(self.clean_info.text())
        spacer = self.c_clean.lay.itemAt(self.c_clean.lay.count() - 2).spacerItem()
        spacer.changeSize(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.c_clean.lay.setStretch(self.c_clean.lay.count() - 2, 0)
        self.c_clean.lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        return self.dash.height_of("clean") > 0

    def update_compact_cards(self):
        width = self._home_width()
        modes = {}
        gpu_side_by_side = False
        for cid in ("cpu", "gpu", "net"):
            span = self.dash.card_span(cid, self.dash.layout_data["span"][cid], width)
            card_width = width * span / kezdolap_racs.COLS
            height = self.dash.height_of(cid)
            compact_height = 320 if cid == "gpu" else 260
            modes[cid] = card_width < 560 or 0 < height < compact_height
            if cid == "gpu":
                right_minimum = max(175, self.gpu_details.minimumSizeHint().width())
                gpu_side_by_side = card_width >= 44 + 3 * right_minimum

        self.cpu_cores.setVisible(self.dash.chart_on("cpu"))
        self.gpu_details.show()
        self.gpu_big.hide()
        if self.gpu_row is None:
            self.gpu_row = QBoxLayout(QBoxLayout.Direction.TopToBottom)
            self.gpu_row.setSpacing(12)
            for widget in (self.gpu_line, self.gpu_details):
                self.c_gpu.lay.removeWidget(widget)
                self.gpu_row.addWidget(widget)
            self.c_gpu.lay.addLayout(self.gpu_row)
        if self.compact_sizes == modes and self.gpu_side_by_side == gpu_side_by_side:
            return False
        self.compact_sizes = modes
        self.gpu_side_by_side = gpu_side_by_side
        self.gpu_row.setDirection(QBoxLayout.Direction.LeftToRight if gpu_side_by_side else QBoxLayout.Direction.TopToBottom)
        self.gpu_row.setStretch(0, 2 if gpu_side_by_side else 0)
        self.gpu_row.setStretch(1, 1 if gpu_side_by_side else 0)

        self.apply_compact_chart_heights()
        compact_gpu = modes["gpu"]
        self.gpu_details.grid.setVerticalSpacing(3 if compact_gpu else 9)
        for index, value in enumerate(self.gpu_details.metrics.values()):
            layout = self.gpu_details.grid.itemAt(index).layout()
            caption = layout.itemAt(0).widget()
            caption.setStyleSheet("font-size: 11px;" if compact_gpu else "")
            pixels = 12 if compact_gpu else 15
            value.setStyleSheet(f"font-weight: 650; font-size: {pixels}px;")
        return True

    def apply_compact_chart_heights(self):
        for cid, chart, compact_height in (
                ("cpu", self.cpu_line, 50),
                ("gpu", self.gpu_line, 50),
                ("net", self.c_net.chart, 96)):
            if self.compact_sizes[cid]:
                chart.setFixedHeight(compact_height)
            else:
                chart.apply_style()
        if self.gpu_side_by_side:
            self.gpu_line.setMaximumHeight(16777215)
        if self.compact_sizes["cpu"]:
            self.cpu_cores.setFixedHeight(42)
        else:
            self.cpu_cores.setMaximumHeight(16777215)
            self.cpu_cores.setMinimumHeight(76)

        net_font = QFont(self.c_net.font())
        if self.compact_sizes["net"]:
            net_font.setPixelSize(10)
        self.c_net.chart.setFont(net_font)

    def apply_chart_style(self, fancy):
        super().apply_chart_style(fancy)
        if self.compact_sizes:
            self.apply_compact_chart_heights()
