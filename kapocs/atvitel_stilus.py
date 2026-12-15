"""A fájlküldés és letöltés felületének közös színei."""
from PyQt6.QtWidgets import QFrame, QLabel, QVBoxLayout

from .elemek import button_qss

# (az üveg árnyalata, a felirat színe)
COLORS = {
    "blue": ((74, 139, 226), "#143C77"), "purple": ((150, 104, 220), "#43217E"),
    "teal": ((60, 178, 190), "#0E4A54"), "orange": ((240, 160, 72), "#6B3C08"),
    "red": ((236, 108, 118), "#7C1F2C"), "green": ((66, 178, 136), "#10503A"),
    "navy": ((104, 92, 158), "#2E2257"), "aqua": ((48, 160, 214), "#0D4564"),
}
# Ezek az oldalak mindig világosak, ezért sötét témában is a világos üveggombok illenek rájuk.
BASE = """
QLabel {color:#212c3e; background:transparent;}
QLineEdit, QPlainTextEdit {background:rgba(255,255,255,185); color:#192336;
 border:1px solid #cbd4e1; border-radius:5px; padding:4px; selection-background-color:#3769cc;}
QCheckBox {color:#273344; spacing:4px;}
""" + button_qss(False) + "QPushButton {padding:4px 8px; min-height:0; font-size:12px;}"


def glass_fill(rgb, top=235, bottom=150):
    r, g, b = rgb
    light = ",".join(str(round(255 - (255 - c) * 0.16)) for c in rgb)
    return (f"qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba({light},{top}),"
            f"stop:1 rgba({r},{g},{b},{bottom}))")


def accent(button, color):
    """Színezett üveggomb, ugyanazzal a fényes peremmel, mint a többi oldalon."""
    rgb, ink = COLORS[color]
    edge = "rgba({},{},{},150)".format(*rgb)
    button.setStyleSheet(f"""
        QPushButton:enabled {{color:{ink}; border:1px solid {edge}; border-top-color:rgba(255,255,255,230);
        border-radius:7px; padding:4px 8px; background:{glass_fill(rgb)};}}
        QPushButton:enabled:hover {{background:{glass_fill(rgb, 245, 215)};}}
        QPushButton:enabled:pressed {{background:{glass_fill(rgb, 170, 245)};}}
        QPushButton:enabled:focus {{border:1px solid {ink};}}
    """)


def panel(widget, color="#fff9fb", border="#decfd6"):
    widget.setObjectName("transferPanel")
    widget.setStyleSheet(f"QFrame#transferPanel {{background:{color}; border:1px solid {border}; border-radius:8px;}}")


def section(widget, title, description, layout):
    widget.setObjectName("sendSection")
    layout.setContentsMargins(10, 8, 10, 8)
    layout.setSpacing(6)
    head = QFrame()
    panel(head, "qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #edeefe,stop:1 #e3f3ff)", "#d2dfef")
    box = QVBoxLayout(head)
    box.setContentsMargins(12, 6, 12, 6)
    box.setSpacing(2)
    box.addWidget(QLabel(f"<b style='font-size:17px'>{title}</b>"))
    hint = QLabel(description)
    hint.setWordWrap(True)
    box.addWidget(hint)
    layout.addWidget(head)


SEND_STYLE = BASE + """
QFrame#sendSection {background:#fafdff; border:1px solid #c9d6e3; border-radius:9px;}
QGroupBox {font-weight:600; color:#1e3047; border-radius:8px; padding-top:16px;}
QGroupBox::title {subcontrol-origin:margin; subcontrol-position:top center; top:5px;}
QGroupBox#outgoing {background:#fff9e6; border:1px solid #ead8aa;}
QGroupBox#incoming {background:#ecf5ff; border:1px solid #c8dbee;}
QFrame#drop {background:#fff2cf; color:#795320;}
QFrame#card {background:white;}
"""
