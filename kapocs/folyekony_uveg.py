"""Felbontásfüggetlen üvegfelületek a Kapocs ikonjaihoz."""
from functools import lru_cache

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QIcon, QLinearGradient, QPainter, QPainterPath,
                         QPen, QPixmap, QRadialGradient)


def _gradient(a, b, stops):
    g = QLinearGradient(a, b)
    for pos, color in stops:
        g.setColorAt(pos, QColor(color))
    return g


def lens(p, path, tint):
    """A rajz koordinátarendszere 100 × 100 egység."""
    p.save()
    r = path.boundingRect()
    a, b = r.topLeft(), r.bottomRight()
    for i in range(1, 7):
        p.fillPath(path.translated(i * .48, i), QColor(4, 33, 65, 14))
    base = QColor(tint)
    top, bottom = base.lighter(145), base.darker(118)
    top.setAlpha(138)
    bottom.setAlpha(194)
    p.fillPath(path, _gradient(a, r.bottomLeft(), [(0, top), (1, bottom)]))
    p.fillPath(path, _gradient(a, b, [(0, '#aaffffff'), (.22, '#30ffffff'),
                                    (.42, '#08ffffff'), (.78, '#004eeaff'), (1, '#acdcffff')]))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for width, color in [(3.2, '#45204769'), (1.9, '#95b3deef')]:
        p.setPen(QPen(QColor(color), width))
        p.drawPath(path)
    edge = _gradient(a, b, [(0, 'white'), (.22, '#ffecfdff'), (.35, '#72669fbd'),
                            (.55, 'white'), (.73, '#7083bada'), (.94, 'white')])
    p.setPen(QPen(edge, .93))
    p.drawPath(path)
    p.setClipPath(path)
    p.setPen(QPen(QColor('#55ffffff'), .65))
    p.drawPath(path.translated(1.7, 1.8))
    if r.width() > 40:
        from PyQt6.QtGui import QTransform
        for inset, width, opacity in [(1.4, 1.6, 105), (2.5, .65, 155), (4, 2.4, 30)]:
            transform = QTransform()
            transform.translate(r.center().x(), r.center().y())
            transform.scale(1 - 2*inset/r.width(), 1 - 2*inset/r.height())
            transform.translate(-r.center().x(), -r.center().y())
            p.setPen(QPen(QColor(13, 65, 106, opacity) if inset < 2 else
                          QColor(210, 253, 255, opacity), width))
            p.drawPath(transform.map(path))
    for cx, cy in [(.112, .104), (.893, .90)]:
        spot = QRadialGradient(QPointF(r.x()+cx*r.width(), r.y()+cy*r.height()), 13)
        for t, c in [(0, 'white'), (.14, '#c9ffffff'), (1, '#00b5faff')]:
            spot.setColorAt(t, QColor(c))
        p.fillPath(path, spot)
    p.restore()


def caption(p, rect, light_text, selected=False):
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r = QRectF(rect)
    colors = ('#c5193955', '#cc102e48') if light_text else ('#daffffff', '#bed7eaf7')
    if selected:
        colors = ('#ec186983', '#eb0b4562')
    p.setBrush(_gradient(r.topLeft(), r.bottomLeft(), list(enumerate(colors))))
    p.setPen(QPen(QColor('#b5e7ff' if selected else '#96c8ddf0' if light_text else '#799fb6'), 1))
    radius = min(15, r.height()/2)
    p.drawRoundedRect(r, radius, radius)
    p.restore()


@lru_cache(maxsize=64)
def file_icon(kind, mark=None, *, tint='#3bb9fa'):
    pm = QPixmap(384, 384)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(3.84, 3.84)
    path = QPainterPath()
    if kind == 'folder':
        path.moveTo(10, 78)
        path.lineTo(10, 20)
        path.quadTo(10, 14, 16, 14)
        path.lineTo(41, 14)
        path.cubicTo(48, 14, 46, 21, 54, 21)
        path.lineTo(84, 21)
        path.quadTo(90, 21, 90, 27)
        path.lineTo(90, 78)
        path.closeSubpath()
        lens(p, path, QColor(tint).darker(135))
        front = QPainterPath()
        front.moveTo(7, 78)
        front.lineTo(7, 41)
        front.quadTo(7, 35, 13, 35)
        front.lineTo(32, 35)
        front.cubicTo(38, 35, 38, 28, 45, 28)
        front.lineTo(87, 28)
        front.quadTo(93, 28, 93, 35)
        front.lineTo(93, 78)
        front.quadTo(93, 85, 86, 85)
        front.lineTo(14, 85)
        front.quadTo(7, 85, 7, 78)
        lens(p, front, tint)
    else:
        path.moveTo(18, 83)
        path.lineTo(18, 11)
        path.quadTo(18, 5, 24, 5)
        path.lineTo(62, 5)
        path.lineTo(82, 25)
        path.lineTo(82, 83)
        path.quadTo(82, 89, 76, 89)
        path.lineTo(24, 89)
        path.quadTo(18, 89, 18, 83)
        lens(p, path, '#abc2da')
        fold = QPainterPath()
        fold.moveTo(62, 5)
        fold.lineTo(62, 21)
        fold.quadTo(62, 25, 66, 25)
        fold.lineTo(82, 25)
        fold.closeSubpath()
        lens(p, fold, '#e1efff')
        if mark is not None:
            p.drawPixmap(30, 34, 40, 40, mark)
        else:
            for i, length in enumerate([34, 34, 18, 34, 30, 18, 34, 26]):
                for offset, color in [(.65, '#cfffffff'), (0, '#94607890')]:
                    pen = QPen(QColor(color), 1.25)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    p.setPen(pen)
                    y = 34 + i * 4.7 + offset
                    p.drawLine(QPointF(33, y), QPointF(33 + length, y))
    p.end()
    return QIcon(pm)


def tile(mark, tint, px, letter=None, *, logo=False):
    from PyQt6.QtGui import QFont
    side = max(128, px)
    pm = QPixmap(side, side)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(side / 100, side / 100)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(6, 4, 87, 87), 24, 24)
    lens(p, shape, tint)
    p.setClipPath(shape)
    shine = QPainterPath()
    shine.moveTo(9, 62)
    shine.lineTo(9, 7)
    shine.lineTo(84, 7)
    shine.cubicTo(80, 31, 39, 39, 9, 62)
    p.fillPath(shine, _gradient(QPointF(10, 7), QPointF(51, 53),
                               [(0, '#74ffffff'), (1, '#05ffffff')]))
    p.setClipping(False)
    if logo:
        p.drawPixmap(17, 15, 65, 65, mark)
        p.end()
        return pm
    for dy, ink in [(1.15, '#b8eeffff'), (0, '#ed10334b')]:
        p.save()
        p.translate(0, dy)
        if mark is not None:
            layer = QPixmap(mark)
            q = QPainter(layer)
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            fill = QColor(ink) if dy else _gradient(
                QPointF(0, 0), QPointF(0, layer.height()),
                [(0, '#bc244563'), (.6, '#df0d3149'), (1, '#ca194d64')])
            q.fillRect(layer.rect(), fill)
            q.end()
            p.drawPixmap(15, 13, 69, 69, layer)
        else:
            font = QFont()
            font.setBold(True)
            font.setPixelSize(40)
            p.setFont(font)
            p.setPen(QColor(ink))
            p.drawText(QRectF(6, 4, 87, 87), Qt.AlignmentFlag.AlignCenter, letter or '')
        p.restore()
    p.end()
    return pm if px == side else pm.scaledToWidth(px, Qt.TransformationMode.SmoothTransformation)


def shade(name, color):
    fixed = {'arrow-left': '#409fea', 'arrow-right': '#65808b',
             'arrow-up': '#3ccad7', 'house': '#3ccad7'}
    if name in fixed:
        return fixed[name]
    c = QColor(color)
    if c.isValid() and c.saturation() > 105:
        return c.lighter(125) if c.value() < 165 else c
    tint = QColor(('#42b8d5', '#55a8ea', '#42c9ca', '#83afdd')[sum(map(ord, name)) % 4])
    return tint.lighter(124) if c.lightness() > 160 else tint


STOPS = (0, .09, .43, .47, .86, 1)
ACTIVE = "82c9de 14697f 0a576f 09506b 14758a 67cada"


def tab_surface(dark, checked, hover):
    colors = ACTIVE if checked else button_colors(dark, hover)
    g = QLinearGradient(0, 0, 0, 1)
    g.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
    for pos, rgb in zip(STOPS, colors.split()):
        c = QColor('#' + rgb)
        c.setAlpha(213)
        g.setColorAt(pos, c)
    return g


def button_colors(dark, hover):
    if dark:
        return "d2ffff 419eb2 176779 115e72 105569 47aebb" if hover else "b3edff 4789a4 245973 20506a 164963 468ba8"
    return "ffffff ccffff 8de8eb 78d8e2 65c7d7 d2ffff" if hover else "ffffff ecfcff c0e8f7 b7e2f5 98cde6 d2f6ff"


@lru_cache(maxsize=8)
def button_style(dark, solid, local=False):
    """Qt-stíluslap a feliratos és eszköztárgombokhoz."""
    from .felulet import alpha as surface_alpha

    def surface(colors, opacity):
        stops = []
        for pos, rgb in zip(STOPS, colors.split()):
            c = QColor('#' + rgb)
            alpha = 249 if solid else surface_alpha("buttons", opacity)
            stops.append(f"stop:{pos} rgba({c.red()},{c.green()},{c.blue()},{alpha})")
        return "qlineargradient(x1:0,y1:0,x2:0,y2:1," + ",".join(stops) + ")"

    if dark:
        ink, muted, focus = "#f4fdff", "#c2d3de", "#ffda89"
        off = "rgba(57,83,100,175)"
    else:
        ink, muted, focus = "#102f46", "#536777", "#07568e"
        off = "rgba(210,225,236,190)"
    normal = surface(button_colors(dark, False), 76)
    hover = surface(button_colors(dark, True), 115)
    active = surface(ACTIVE, 186)
    down = surface("14324e 0b3d58 104862 14516b 1c6380 50a1b3", 205)
    css = f"""
    QPushButton, QToolButton {{
        background: {normal}; color: {ink}; border-radius: 10px;
        border: 1px solid rgba(147,214,238,215);
        border-top-color: #e6ffff; border-bottom-color: #64abc8;
    }}

    QPushButton:hover, QToolButton:hover {{ background: {hover}; border-color: #65d8e8; }}
    QPushButton[primary="true"], QPushButton:checked, QToolButton:checked {{ background: {active}; color: white; }}
    QPushButton:pressed, QToolButton:pressed {{ background: {down}; color: white; }}
    QPushButton:focus, QToolButton:focus {{ border: 1px solid {focus}; }}
    QPushButton:disabled, QToolButton:disabled {{
        background: {off}; color: {muted}; border-color: rgba(144,177,197,135);
    }}
    """
    if local:
        # A helyi :checked és :enabled:hover szabályoknál erősebb szelektor.
        for kind in ("QPushButton", "QToolButton"):
            css = css.replace(kind, kind + '[kapocsGlass="true"]:enabled')
        return css.replace(':enabled:disabled', ':disabled')
    return css + "QPushButton {padding:5px 14px; min-height:18px;}" + indicator_style(dark)


def indicator_style(dark):
    from pathlib import Path
    tick = Path(__file__).with_name("uveg_pipa.svg").as_posix()
    edge = "#98d2e5" if dark else "#49849d"
    fill = "rgba(57,122,151,90)" if dark else "rgba(173,222,242,100)"
    return f"""
    QCheckBox::indicator, QRadioButton::indicator {{
        width: 14px; height: 14px; border: 1px solid {edge};
        background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba(230,250,255,140),
                                    stop:0.35 {fill},stop:1 {fill}); border-radius: 4px;
    }}
    QRadioButton::indicator {{border-radius:8px;}}
    QCheckBox::indicator:checked, QCheckBox::indicator:indeterminate,
    QRadioButton::indicator:checked {{
        background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #429caf,stop:0.5 #075873,stop:1 #11778a);
    }}
    QCheckBox::indicator:checked {{image:url("{tick}");}}
    QCheckBox::indicator:indeterminate {{background:#21899a; border:3px solid {edge}; width:10px; height:10px;}}
    QRadioButton::indicator:checked {{background:qradialgradient(cx:.5,cy:.5,radius:.5,fx:.5,fy:.5,
        stop:0 white,stop:.45 white,stop:.52 #08637b,stop:1 #188e9e);}}
    QCheckBox::indicator:hover, QRadioButton::indicator:hover {{border-color:#29c8d8;}}
    QCheckBox::indicator:focus, QRadioButton::indicator:focus {{border-color:{"#ffda89" if dark else "#07568e"};}}
    QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{border-color:#8399a2; background:rgba(110,133,145,145);}}
    """


@lru_cache(maxsize=12)
def field_style(kind, dark, compact):
    """A beviteli mező belső árnyéka és a fókuszjelzés nem változtatja a méretét."""
    if dark:
        ink, hint, edge, focus = "#f4fcff", "#bfd5e3", "#78acc3", "#6ef3ef"
        top, middle, bottom = "14,43,65", "20,59,80", "52,108,133"
        muted = "#abc0cc"
    else:
        ink, hint, edge, focus = "#102f46", "#416079", "#79afc9", "#007184"
        top, middle, bottom = "174,215,234", "232,248,255", "255,255,255"
        muted = "#526878"
    selector = kind + '[kapocsGlass="true"]'
    radius, padding = (6, "0px 4px") if compact else (9, "4px 8px")
    nested = ""
    if kind in ("QComboBox", "QAbstractSpinBox"):
        padding = "0px 3px" if compact else "4px 5px"
        from pathlib import Path
        prefix = Path(__file__).with_name("uveg_dark" if dark else "uveg_light").as_posix()
        nested = f"""
        {selector}::drop-down {{
            subcontrol-origin:border; subcontrol-position:center right; width:24px;
            border:0; background:transparent;
        }}
        {selector}::up-button, {selector}::down-button {{
            subcontrol-origin:border; width:22px; border:0; background:transparent;
        }}
        {selector}::up-button {{subcontrol-position:top right;}}
        {selector}::down-button {{subcontrol-position:bottom right;}}
        {selector}::up-arrow {{image:url("{prefix}_up.svg");width:10px;height:7px;}}
        {selector}::down-arrow {{image:url("{prefix}_down.svg");width:10px;height:7px;}}

        {selector} QLineEdit {{
            background:transparent; color:{ink}; border:none; padding:0;
            selection-background-color:#09677e; selection-color:white; placeholder-text-color:{hint};
        }}
        """
    return nested + f"""
    {selector} {{
        background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
            stop:0 rgba({top},225),stop:0.14 rgba({middle},186),
            stop:0.82 rgba({middle},170),stop:1 rgba({bottom},201));
        color:{ink}; placeholder-text-color:{hint};
        selection-background-color:#09677e; selection-color:white;
        border:1px solid {edge}; border-radius:{radius}px; padding:{padding};
    }}
    {selector}:hover {{border-color:{"#b0e8fb" if dark else "#39849f"};}}
    {selector}:focus {{border-color:{focus};}}
    {selector}:disabled {{color:{muted}; border-color:rgba(127,153,167,155);}}
    """


def install_controls(app):
    """A helyi gombstílusok mellett is megtartja a közös színeket és a helyi elrendezést."""
    from PyQt6.QtCore import QEvent, QObject
    from PyQt6.QtWidgets import (QPushButton, QToolButton, QLineEdit, QPlainTextEdit,
                                 QTextEdit, QTextBrowser, QAbstractSpinBox, QComboBox)
    fields = (QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QAbstractSpinBox)
    controls = (QPushButton, QToolButton) + fields
    from .common import uses_glass_tiles, on_dark

    if hasattr(app, "_kapocs_controls"):
        return

    class Controls(QObject):
        def eventFilter(self, obj, event):
            if (isinstance(obj, controls)
                    and event.type() in (QEvent.Type.Polish, QEvent.Type.StyleChange, QEvent.Type.Show)
                    and not getattr(obj, "_setting_glass", False)):
                self.update_control(obj)
            return False

        def update_control(self, widget):
            field = isinstance(widget, fields)
            if field and (isinstance(widget, QTextBrowser)
                          or isinstance(widget.parentWidget(), (QComboBox, QAbstractSpinBox))
                          or (isinstance(widget, (QPlainTextEdit, QTextEdit)) and widget.isReadOnly())):
                return
            current = widget.styleSheet()
            # Qt-tulajdonságban, mert a Qt saját belső gombjainál (pl. a lapfülek görgetőnyilai) a Python-objektum
            # két esemény között megszűnik: onnan elveszne, és a stílus minden oldalváltáskor újra hozzáfűződne.
            if current == widget.property("glassResult"):
                original = widget.property("glassOriginal")
            else:
                original = current
            result = original
            if (uses_glass_tiles() and not widget.property("keepColor")
                    and widget.objectName() not in ("kapocsSelfTest", "konsolePreview", "upd")
                    and (field or not widget.objectName().startswith("qt_"))
                    and type(widget).__name__ != "SideButton"):
                # Egy rövid, szelektor nélküli Qt-stíluslapot szabállyá kell alakítani.
                kind = "QPushButton" if isinstance(widget, QPushButton) else "QToolButton"
                if field:
                    kind = next(cls.__name__ for cls in fields if isinstance(widget, cls))
                if original.strip() and "{" not in original:
                    result = kind + " {" + original + "}"
                if not widget.property("kapocsGlass"):
                    widget.setProperty("kapocsGlass", True)
                if field:
                    compact = widget.maximumHeight() < widget.fontMetrics().height() + 12
                    result += field_style(kind, on_dark(), compact)
                else:
                    result += button_style(on_dark(), False, local=True)
            if result != current:
                widget.setProperty("glassOriginal", original)
                widget.setProperty("glassResult", result)
                widget._setting_glass = True
                try:
                    widget.setStyleSheet(result)
                finally:
                    widget._setting_glass = False

    app._kapocs_controls = Controls(app)
    app.installEventFilter(app._kapocs_controls)
