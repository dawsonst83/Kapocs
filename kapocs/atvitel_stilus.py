"""A fájlküldés és letöltés felületének közös színei."""
from PyQt6.QtWidgets import QFrame, QLabel, QVBoxLayout

COLORS = {
    "blue": ("#3285dc", "#3064d8"), "purple": ("#9855d6", "#7042ce"),
    "teal": ("#1faabe", "#098aa8"), "orange": ("#f6ae45", "#e68036"),
    "red": ("#ed7276", "#da4c54"), "green": ("#42b58f", "#248e74"),
    "navy": ("#524675", "#392c5b"), "aqua": ("#11b4c3", "#3566eb"),
}
BASE = """
QLabel {color:#212c3e; background:transparent;}
QLineEdit, QPlainTextEdit {background:rgba(255,255,255,185); color:#192336;
 border:1px solid #cbd4e1; border-radius:5px; padding:4px; selection-background-color:#3769cc;}
QPushButton {color:#23354a; background:#f6f9fc; border:1px solid #ced7e1;
 border-radius:5px; padding:4px 8px; font-size:12px;}
QPushButton:hover {border-color:#548be0; background:#e2eeff;}
QPushButton:focus {border:1px solid #1e59ae;}
QPushButton:disabled {background:#e8ecf1; color:#737e90;}
QCheckBox {color:#273344; spacing:4px;}
"""


def accent(button, color):
    first, last = COLORS[color]
    button.setStyleSheet(f"""
        QPushButton:enabled {{color:white; border:1px solid {last}; border-radius:5px; padding:4px 8px;
        background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {first},stop:1 {last});}}
        QPushButton:hover {{background:{last}; border-color:#284667;}}
        QPushButton:pressed {{background:#233e67;}}
        QPushButton:focus {{border:1px solid #142b54;}}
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
