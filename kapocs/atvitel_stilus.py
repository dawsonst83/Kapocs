"""A fájlküldés és letöltés felületének közös színei."""
import re
import weakref

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QFrame, QLabel, QVBoxLayout

from .common import crystal, desktop_prism, glass_clear, glass_css, is_dark, on_dark, page_ink, page_look, page_pane, page_text
from .elemek import button_qss

# (az üveg árnyalata, a felirat színe)
COLORS = {
    "blue": ((74, 139, 226), "#143C77"), "purple": ((150, 104, 220), "#43217E"),
    "teal": ((60, 178, 190), "#0E4A54"), "orange": ((240, 160, 72), "#6B3C08"),
    "red": ((236, 108, 118), "#7C1F2C"), "green": ((66, 178, 136), "#10503A"),
    "navy": ((104, 92, 158), "#2E2257"), "aqua": ((48, 160, 214), "#0D4564"),
}
# Az oldalak színei világos módra vannak megadva. Sötét módban és üveg hatásnál a translate() alakítja át
# őket, a themed() pedig megjegyzi, hogy téma- vagy üvegváltáskor a restyle() újra beállíthassa.
_GLASS = {"on": True}
_THEMED = weakref.WeakKeyDictionary()
_RULE = re.compile(r"(?<![\w-])(background-color|background|color|border(?:-[a-z]+)*)(\s*:\s*)([^;{}]+)")
_HEX = re.compile(r"#[0-9a-fA-F]{6}\b|\bwhite\b")


def ink(color: str) -> str:
    """Egy világos felületre szánt betűszín; sötét módban ugyanaz az árnyalat világosan."""
    c = QColor(color)
    if page_ink() and _GLASS["on"] and c.lightness() < 190 and c.hslSaturation() < 90:
        return page_text(color)                      # semleges felirat: a Beállításokban választott betűszín
    if not on_dark():
        return color
    if c.lightness() > 190:
        return color
    hue, sat = max(0, c.hslHue()), c.hslSaturation()
    return QColor.fromHsl(hue, min(sat, 215), 224 if sat < 90 else 196).name()


def deep(color: str) -> QColor:
    """Egy világos felület színének sötét párja (a zöldes zöldes, a narancsos narancsos marad)."""
    c = QColor(color)
    return QColor.fromHsv(max(0, c.hsvHue()), min(130, c.hsvSaturation() * 4), 62)


def solid(color: str) -> str:
    return deep(color).name() if on_dark() else color


def _surface(match):
    c = QColor(match.group(0))
    if c.lightness() < 190:                          # telt szín (címke, kiemelés): így marad
        return match.group(0)
    if on_dark():
        c = deep(match.group(0))
        return glass_css(c.red(), c.green(), c.blue(), 150, True) if _GLASS["on"] else c.name()
    if not _GLASS["on"] or not (glass_clear() or page_look()["tint"] or page_pane()):
        return match.group(0)
    return glass_css(c.red(), c.green(), c.blue(), 235, False)


def _edge(match):
    return "rgba(255,255,255,80)" if on_dark() and QColor(match.group(0)).lightness() > 170 else match.group(0)


def translate(css: str) -> str:
    def rule(m):
        name, sep, value = m.groups()
        if name == "color":
            # telt színű címkén a fehér betű marad
            value = _HEX.sub(lambda h: h.group(0) if h.group(0) == "white" else ink(h.group(0)), value)
        else:
            value = _HEX.sub(_edge if name.startswith("border") else _surface, value)
        return name + sep + value
    return _RULE.sub(rule, css)


def themed(widget, css):
    """Stíluslap, amely követi a témát és az üveget. css: világos módra írt szöveg, vagy egy függvény."""
    make = css if callable(css) else lambda: translate(css)
    _THEMED[widget] = make
    widget.setStyleSheet(make())


def restyle(glass: bool):
    _GLASS["on"] = bool(glass)
    for widget, make in list(_THEMED.items()):
        try:
            css = make()
            if widget.styleSheet() != css:
                widget.setStyleSheet(css)
        except RuntimeError:                         # a Qt már törölte
            _THEMED.pop(widget, None)


def base_style() -> str:
    if on_dark():
        field = ("QLineEdit, QPlainTextEdit {background:rgba(8,12,18,120); color:#F1F5F9;"
                 " border:1px solid rgba(255,255,255,80); border-radius:5px; padding:4px;"
                 " selection-background-color:#3769cc;}")
        text = "QLabel {color:#EDF2F7; background:transparent;} QCheckBox {color:#EDF2F7; spacing:4px;}"
    else:
        field = ("QLineEdit, QPlainTextEdit {background:rgba(255,255,255,185); color:#192336;"
                 " border:1px solid #cbd4e1; border-radius:5px; padding:4px; selection-background-color:#3769cc;}")
        text = "QLabel {color:#212c3e; background:transparent;} QCheckBox {color:#273344; spacing:4px;}"
    if page_ink() and _GLASS["on"]:
        own = page_text("")
        text = f"QLabel {{color:{own}; background:transparent;}} QCheckBox {{color:{own}; spacing:4px;}}"
    return text + field + button_qss(on_dark(), solid=on_dark() and not is_dark()) + "QPushButton {padding:4px 8px; min-height:0; font-size:12px;}"


def glass_fill(rgb, top=235, bottom=150):
    r, g, b = rgb
    if on_dark():
        low = ",".join(str(round(c * 0.5)) for c in rgb)
        return (f"qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba({r},{g},{b},{round(top * 0.7)}),"
                f"stop:1 rgba({low},{min(255, bottom + 50)}))")
    light = ",".join(str(round(255 - (255 - c) * 0.16)) for c in rgb)
    return (f"qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba({light},{top}),"
            f"stop:1 rgba({r},{g},{b},{bottom}))")


def accent(button, color):
    """Színezett üveggomb, ugyanazzal a fényes peremmel, mint a többi oldalon."""
    rgb, dark_ink = COLORS[color]

    def css():
        text = "#FFFFFF" if on_dark() else dark_ink
        edge = "rgba({},{},{},150)".format(*rgb)
        shine = 120 if on_dark() else 230
        return f"""
        QPushButton:enabled {{color:{text}; border:1px solid {edge}; border-top-color:rgba(255,255,255,{shine});
        border-radius:7px; padding:4px 8px; background:{glass_fill(rgb)};}}
        QPushButton:enabled:hover {{background:{glass_fill(rgb, 245, 215)};}}
        QPushButton:enabled:pressed {{background:{glass_fill(rgb, 170, 245)};}}
        QPushButton:enabled:focus {{border:1px solid {text};}}
    """
    themed(button, css)


def panel(widget, color="#f7fafd", border="#cad8e6", cover=False):
    """cover: tömör felület (a beszélgetés buborékai, ahol a szöveghatás takarja a feliratot)."""
    widget.setObjectName("transferPanel")

    def css():
        edge = translate(f"border:1px solid {border};")
        fill = f"background:{solid(color)};" if cover else translate(f"background:{color};")
        if not cover and _GLASS["on"] and desktop_prism() and crystal()["framed"]:
            # A közös asztali üveglap már megadja a teljes fedést.
            fill = "background:transparent;"
        return f"QFrame#transferPanel {{{fill} {edge} border-radius:8px;}}"
    themed(widget, css)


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


_SEND = """
QFrame#sendSection {background:#fafdff; border:1px solid #c9d6e3; border-radius:9px;}
QGroupBox {font-weight:600; color:#1e3047; border-radius:8px; padding-top:16px;}
QGroupBox::title {subcontrol-origin:margin; subcontrol-position:top center; top:5px;}
QGroupBox#outgoing {background:#fff9e6; border:1px solid #ead8aa;}
QGroupBox#incoming {background:#ecf5ff; border:1px solid #c8dbee;}
QFrame#drop {background:#fff2cf; color:#795320;}
QFrame#card {background:white;}
"""


def send_style() -> str:
    return base_style() + translate(_SEND)
