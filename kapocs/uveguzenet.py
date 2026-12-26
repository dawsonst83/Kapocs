"""Minden párbeszédablak a Kapocs üvegkeretével: az üzenetek, a beviteli ablakok és a program saját ablakai.

A hívások ugyanazok maradnak: a megjelenítés előtt kapja meg az ablak az üveget, a vonalas ikont és a gombokat."""
import re
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QRect, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPixmap
from PyQt6.QtWidgets import (QAbstractSpinBox, QApplication, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                             QFileDialog, QGraphicsDropShadowEffect, QInputDialog, QLabel, QLineEdit, QMessageBox,
                             QPlainTextEdit, QPushButton, QTextEdit, QToolButton, QWidget)

from .common import APP_NAME, lucide_pixmap
from .folyekony_uveg import field_style, indicator_style
from .nyelv import tr
from .uveglap import faded, icon_ink, paint_glass, text_ink
from .uvegkerdes import GAP, MARGINS, breakable, dialog_style, paint_bare

ICONS = {QMessageBox.Icon.Warning: ("triangle-alert", "#FFC861"), QMessageBox.Icon.Critical: ("triangle-alert", "#FF8E7A"),
         QMessageBox.Icon.Information: ("info", None), QMessageBox.Icon.Question: ("circle-question-mark", None)}
NAMES = {QMessageBox.StandardButton.Yes: "Igen", QMessageBox.StandardButton.No: "Nem",     # a Qt magyarul nem tudja
         QMessageBox.StandardButton.Cancel: "Mégse"}
WIDEST = 470                    # a szöveg legfeljebb ilyen széles, mint a GlassConfirm ablakán
TITLE = 30                      # a saját cím magassága: a rendszer címsora nélkül máshol nem látszana

CLOSE = 26                      # a bezáró gomb mérete
TICK = Path(__file__).with_name("uveg_pipa.svg").as_posix()
DARK_RED = re.compile("#(?:B03A2E|C0392B|dc2626)", re.IGNORECASE)
_E, _C = Qt.Edge, Qt.CursorShape
CURSORS = {_E.LeftEdge: _C.SizeHorCursor, _E.RightEdge: _C.SizeHorCursor, _E.TopEdge: _C.SizeVerCursor,
           _E.BottomEdge: _C.SizeVerCursor, _E.LeftEdge | _E.TopEdge: _C.SizeFDiagCursor,
           _E.RightEdge | _E.BottomEdge: _C.SizeFDiagCursor, _E.RightEdge | _E.TopEdge: _C.SizeBDiagCursor,
           _E.LeftEdge | _E.BottomEdge: _C.SizeBDiagCursor}


def _tile(name, color, scale):
    """Kis üveglap az ikonnal, mint a GlassConfirm ablakán."""
    picture = QPixmap(round(58 * scale), round(58 * scale))
    picture.setDevicePixelRatio(scale)
    picture.fill(Qt.GlobalColor.transparent)
    p = QPainter(picture)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    paint_glass(p, 58, 58, 14)
    mark = lucide_pixmap(name, 60, color or icon_ink())
    if mark is not None:
        p.drawPixmap(QRect(14, 14, 30, 30), mark)
    p.end()
    return picture


def question_tile(scale):
    return _tile("circle-question-mark", None, scale)


def _title_font(box):
    font = QFont(box.font())
    font.setPixelSize(17)
    font.setWeight(QFont.Weight.DemiBold)
    return font


class _Glass(QObject):
    """Az ablak hátterét és címét rajzolja; az üres részénél fogva húzható, a szélénél (ha lehet) méretezhető."""

    def eventFilter(self, box, event):
        kind = event.type()
        if kind == QEvent.Type.Paint:
            self.paint(box)
            return True
        if kind in (QEvent.Type.Resize, QEvent.Type.Show):
            place_close(box)
        elif kind == QEvent.Type.WindowTitleChange:
            box.update()
        elif kind == QEvent.Type.MouseMove and not event.buttons() and box.property("kapocsMeretezheto"):
            box.setCursor(CURSORS.get(edges_at(box, event.position()), Qt.CursorShape.ArrowCursor))
        elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            handle = box.windowHandle()
            if handle is not None:
                edges = edges_at(box, event.position()) if box.property("kapocsMeretezheto") else Qt.Edge(0)
                handle.startSystemResize(edges) if edges else handle.startSystemMove()
        return False

    @staticmethod
    def paint(box):
        p = QPainter(box)
        paint_bare(p, box.rect())
        title = title_of(box)
        if title:
            p.setFont(_title_font(box))
            right = MARGINS[2] + (CLOSE + 8 if box.property("kapocsMeretezheto") else 0)
            area = box.rect().adjusted(MARGINS[0], MARGINS[1] - 2, -right, 0)
            area.setHeight(TITLE - 6)
            ink = QColor(text_ink())
            text = p.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, area.width())
            if ink.lightness() > 120:
                p.setPen(QColor(20, 35, 45, 170))
                p.drawText(area.translated(0, 1), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
            p.setPen(ink)
            p.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
        p.end()


def title_of(box) -> str:
    """Az ablak címe a program neve nélkül."""
    title = tr(box.windowTitle())
    if title == APP_NAME:
        return ""
    for mark in ("–", "•", "·"):
        title = title.removesuffix(f" {mark} {APP_NAME}").removeprefix(f"{APP_NAME} {mark} ")
    return title


def edges_at(box, pos):
    """Az ablaknak az a széle, amelyiknél a méretezés elkezdhető."""
    edges, near = Qt.Edge(0), GAP + 7
    if pos.x() < near:
        edges |= Qt.Edge.LeftEdge
    elif pos.x() > box.width() - near:
        edges |= Qt.Edge.RightEdge
    if pos.y() < near:
        edges |= Qt.Edge.TopEdge
    elif pos.y() > box.height() - near:
        edges |= Qt.Edge.BottomEdge
    return edges


def place_close(box):
    button = box.findChild(QToolButton, "glassClose", Qt.FindChildOption.FindDirectChildrenOnly)
    if button is not None:
        button.move(box.width() - MARGINS[2] - CLOSE + 6, MARGINS[1] - 4)
        button.raise_()


_glass = None


def _palette(light) -> QPalette:
    """A téma helyett az üveghez illő színek; a lenyíló listák miatt tömör háttérrel."""
    ink, role = QColor(text_ink()), QPalette.ColorRole
    base, other, window = ("#222A33", "#2A343F", "#2F373F") if light else ("#F4F8FA", "#E4ECF0", "#D5DEE3")
    hint = QColor(ink)
    hint.setAlpha(175)
    pal = QPalette(QApplication.palette())
    for which in (role.WindowText, role.Text, role.ButtonText):
        pal.setColor(which, ink)
        pal.setColor(QPalette.ColorGroup.Disabled, which, faded(ink, 110))
    for which, color in ((role.PlaceholderText, hint), (role.Base, QColor(base)), (role.AlternateBase, QColor(other)),
                         (role.Window, QColor(window)), (role.Button, QColor(other)),
                         (role.Link, QColor("#8FD3FF" if light else "#0B5C9E")),
                         (role.Highlight, QColor("#1E9BA8")), (role.HighlightedText, QColor("#FFFFFF"))):
        pal.setColor(which, color)
    return pal


def _style(light) -> str:
    """A közös üvegstílus (uvegkerdes.dialog_style), és ami a nagyobb ablakokban még előfordul."""
    ink = QColor(text_ink())
    color = f"rgb({ink.red()},{ink.green()},{ink.blue()})"
    solid, chosen = "#222A33" if light else "#F4F8FA", "#1E9BA8"
    field, line = "rgba(12,20,30,95)" if light else "rgba(255,255,255,120)", "rgba(255,255,255,90)"
    me = 'QDialog[kapocsUveg="true"]'
    lists = ", ".join(f"{me} {kind}" for kind in ("QTreeView", "QTableView", "QTextEdit", "QListView#listView",
                                                  "QListView#sidebar"))
    marks = re.sub(r"(QCheckBox|QRadioButton)::", me + r" \1::", indicator_style(light))
    return dialog_style().replace("QDialog#glassDialog", me) + marks + f"""
        {me} QCheckBox, {me} QRadioButton, {me} QGroupBox {{color:{color}; background:transparent;}}
        {me} QPushButton:disabled {{color:{faded(ink, 120).name(QColor.NameFormat.HexArgb)};
            background:rgba(255,255,255,18); border-color:rgba(255,255,255,50);}}
        {me} QPushButton:checked {{background:rgba(63,193,176,150); border-color:rgba(255,255,255,190);}}
        {lists} {{color:{color}; background:{field}; alternate-background-color:rgba(255,255,255,16); outline:0;
            border:1px solid {line}; border-radius:10px; padding:4px; gridline-color:rgba(255,255,255,40);}}
        {me} QTreeView::item:selected, {me} QTableView::item:selected {{color:white; background:#1E9BA8;}}
        {me} QHeaderView {{background:transparent;}}
        {me} QHeaderView::section {{color:{color}; background:rgba(255,255,255,30); border:0;
            border-right:1px solid rgba(255,255,255,45); padding:4px 16px 4px 8px;}}
        {me} QProgressBar {{color:{color}; text-align:center;}}
        {me} QAbstractItemView::indicator {{width:14px; height:14px; border:1px solid {color}; border-radius:4px;
            background:{field};}}
        {me} QAbstractItemView::indicator:checked {{background:{chosen}; image:url("{TICK}");}}
        {me} QComboBox QAbstractItemView, {me} QCalendarWidget QAbstractItemView {{color:{color}; background:{solid};
            selection-color:white; selection-background-color:{chosen}; border:1px solid {line}; border-radius:0;}}
        {me} QCalendarWidget QWidget#qt_calendar_navigationbar {{background:{solid};}}
        {me} QCalendarWidget QToolButton {{color:{color}; background:transparent;}}
        {me} QCalendarWidget QSpinBox {{color:{color}; background:{solid};}}
        {me} QTableCornerButton::section {{background:transparent; border:0;}}
        {me} QScrollBar:horizontal {{background:transparent; border:0; height:9px; margin:2px;}}
        {me} QScrollArea, {me} QScrollArea > QWidget > QWidget {{background:transparent;}}
        {me} QToolTip {{color:{"#F2F6FA" if light else "#14202B"}; background:{"#26303A" if light else "#F4F8FA"};
            border:1px solid {line};}}
        {me} QToolButton#glassClose {{background:transparent; border:0; border-radius:13px;}}
        {me} QToolButton#glassClose:hover {{background:rgba(255,255,255,70);}}
    """


def _plain(box) -> bool:
    """Kapjon-e üveget: ami maga rajzolja a hátterét, a rendszer saját ablaka vagy egy oldal része, az nem."""
    if box.property("kapocsUveg") or box.isVisible() or not box.isWindow() or hasattr(box, "apply_ink"):
        return False
    if isinstance(box, (QFileDialog, QColorDialog)):
        return box.testOption(type(box).Option.DontUseNativeDialog if isinstance(box, QFileDialog)
                              else QColorDialog.ColorDialogOption.DontUseNativeDialog)
    return not getattr(box, "own_frame", False)


def _controls(box, light):
    """A gombok és a mezők az ablak üvegéhez igazodnak, nem a téma színeihez."""
    for kind in (QPushButton, QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QAbstractSpinBox):
        for child in box.findChildren(kind):
            inside = isinstance(child.parentWidget(), (QComboBox, QAbstractSpinBox))
            child.setProperty("keepColor", True)
            own = child.property("glassOriginal")
            own = child.styleSheet() if own is None else own
            child.setProperty("glassResult", None)           # a közös gombstílus ne higgye a sajátjának, és ne vegye le
            if kind in (QComboBox, QAbstractSpinBox):
                child.setProperty("kapocsGlass", True)
                child.setStyleSheet(own + field_style(kind.__name__, light, False))
            elif child.property("kapocsGlass"):
                child.setProperty("kapocsGlass", False)
                child.setStyleSheet(own)
            if inside:                                       # a lenyíló és a számláló saját szövegmezője
                child.setStyleSheet("background:transparent; border:0; padding:0; min-height:0;")


def _hints(box, light):
    """A feliratok saját színei: a halvány segédszöveg és a hibák pirosa a téma hátteréhez készült."""
    hint = faded(text_ink(), 185).name(QColor.NameFormat.HexArgb)
    for child in box.findChildren(QWidget):
        css = child.styleSheet()
        if not css:
            continue
        new = css.replace("palette(placeholder-text)", hint)
        if light:
            new = DARK_RED.sub("#FFA294", new)
        if new != css:
            child.setStyleSheet(new)


def _message_parts(box):
    if not box.buttons():                                    # a Qt is ezt tenné, de csak a megjelenéskor
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
    for button in box.buttons():
        name = NAMES.get(box.standardButton(button))
        if name:
            button.setText(name)


def _message_text(box, room):
    mark = box.findChild(QLabel, "qt_msgboxex_icon_label")
    if box.icon() in ICONS and mark is not None:
        mark.setPixmap(_tile(*ICONS[box.icon()], box.devicePixelRatioF()))
    for name in ("qt_msgbox_label", "qt_msgbox_informativelabel"):
        label = box.findChild(QLabel, name)
        if label is None:
            continue
        shown = tr(label.text())
        rich = label.textFormat() == Qt.TextFormat.RichText or (
            label.textFormat() == Qt.TextFormat.AutoText and Qt.mightBeRichText(shown))
        wide = room - 58
        if rich:
            wide = max(wide, label.minimumSizeHint().width())
        else:
            if breakable(shown) != shown:
                label.setText(breakable(shown))
            wide = max(wide, *(label.fontMetrics().horizontalAdvance(line) + 8 for line in shown.split("\n")))
        label.setWordWrap(True)
        label.setMinimumWidth(max(230, min(WIDEST, wide)))


def dress(box):
    """Üvegkeretet kap egy még meg nem jelent párbeszédablak."""
    global _glass
    if not _plain(box):
        return box
    if _glass is None:
        _glass = _Glass()
    light = QColor(text_ink()).lightness() > 120
    message, small = isinstance(box, QMessageBox), isinstance(box, (QMessageBox, QInputDialog))
    sized = box.testAttribute(Qt.WidgetAttribute.WA_Resized)
    box.setProperty("kapocsUveg", True)
    box.setProperty("kapocsMeretezheto", not small)
    box.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    box.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    if message:
        _message_parts(box)
    elif small:
        box.sizeHint()                                       # a QInputDialog csak ekkor építi fel a tartalmát
    for button in box.findChildren(QPushButton):
        plain = button.text().replace("&", "")
        if plain in ("Cancel", "Close"):                     # a Qt gyári gombjai magyarul nem tudnak
            button.setText({"Cancel": "Mégse", "Close": "Bezárás"}[plain])
        if small or isinstance(button.parentWidget(), QDialogButtonBox):
            button.setIcon(QIcon())
            button.setMinimumWidth(92)
    _controls(box, light)
    _hints(box, light)
    box.setStyleSheet(box.styleSheet() + _style(light))
    box.ensurePolished()
    box.setPalette(_palette(light))                          # a stíluslap után: az visszaállítaná a régit
    box.setSizeGripEnabled(False)                            # a szélénél méretezhető; a fogantyú a kereten kívülre esne
    title, layout = title_of(box), box.layout()
    if layout is not None:
        old = layout.contentsMargins()
        layout.setContentsMargins(MARGINS[0], MARGINS[1] + (TITLE if title or not small else 0), MARGINS[2], MARGINS[3])
        layout.setSpacing(max(12 if small else 8, layout.spacing()))
        new = layout.contentsMargins()
        wide = new.left() + new.right() - old.left() - old.right()
        high = new.top() + new.bottom() - old.top() - old.bottom()
        if box.minimumWidth() > 0:                           # a megadott méret a tartalomé: a keret ezen felül van
            box.setMinimumWidth(box.minimumWidth() + wide)
        if sized and not small:
            box.resize(box.width() + wide, box.height() + high)
    room = QFontMetrics(_title_font(box)).horizontalAdvance(title) + 8 if title else 0
    if message:
        _message_text(box, room)
    elif room:
        box.setMinimumWidth(max(box.minimumWidth(), min(620, room + MARGINS[0] + MARGINS[2] + (0 if small else CLOSE + 8))))
    for label in box.findChildren(QLabel):
        if light and label.pixmap().isNull():                # árnyék a világos betűk alá
            effect = QGraphicsDropShadowEffect(label)
            effect.setBlurRadius(5)
            effect.setOffset(0, 1)
            effect.setColor(QColor(20, 35, 45, 170))
            label.setGraphicsEffect(effect)
    if not small:
        close = QToolButton(box)
        close.setObjectName("glassClose")
        close.setProperty("keepColor", True)
        close.setFixedSize(CLOSE, CLOSE)
        close.setIcon(QIcon(lucide_pixmap("x", 48, text_ink(), raw=True)))
        close.setIconSize(QSize(17, 17))
        close.setToolTip("Bezárás")
        close.setAccessibleName("Bezárás")
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(box.close)
        box.setMouseTracking(True)                           # a szélén a méretező egérmutató látsszon
        for child in box.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if not child.testAttribute(Qt.WidgetAttribute.WA_SetCursor):
                child.setCursor(Qt.CursorShape.ArrowCursor)  # az ablak méretező mutatója ne öröklődjön
        place_close(box)
        if not sized:                                        # a több sorba tört szövegek magassága csak így fér ki
            box.adjustSize()
        for _round in range(3):                              # a sorok magassága csak elrendezés után derül ki
            if layout is None or not layout.hasHeightForWidth():
                break
            layout.activate()
            most = box.screen().availableGeometry().height()
            box.resize(box.width(), max(box.height(), min(most, layout.totalHeightForWidth(box.width()))))
    box.installEventFilter(_glass)
    return box


def _drop(box):
    if not sip.isdeleted(box):                               # a szülő ablakkal együtt közben megszűnhetett
        box.deleteLater()


def _message(icon, usual):
    def show(parent, title, text, buttons=usual, defaultButton=QMessageBox.StandardButton.NoButton):
        box = QMessageBox(icon, title, text, buttons, parent)
        if defaultButton != QMessageBox.StandardButton.NoButton:
            box.setDefaultButton(defaultButton)
        try:
            return QMessageBox.StandardButton(box.exec())
        finally:
            _drop(box)
    return staticmethod(show)


def _ask(parent, title, label, prepare, value):
    box = QInputDialog(parent)
    box.setWindowTitle(title)
    box.setLabelText(label)
    prepare(box)
    try:
        ok = box.exec() == QDialog.DialogCode.Accepted
        return (None, False) if sip.isdeleted(box) else (value(box), ok)
    finally:
        _drop(box)


def get_text(parent, title, label, echo=QLineEdit.EchoMode.Normal, text=""):
    def prepare(box):
        box.setTextEchoMode(echo)
        box.setTextValue(text)
    value, ok = _ask(parent, title, label, prepare, QInputDialog.textValue)
    return (value, True) if ok else ("", False)


def get_multiline(parent, title, label, text=""):
    def prepare(box):
        box.setOption(QInputDialog.InputDialogOption.UsePlainTextEditForTextInput)
        box.setTextValue(text)
    value, ok = _ask(parent, title, label, prepare, QInputDialog.textValue)
    return (value, True) if ok else ("", False)


def get_item(parent, title, label, items, current=0, editable=True):
    items = list(items)
    first = items[current] if 0 <= current < len(items) else ""

    def prepare(box):
        box.setComboBoxItems(items)
        box.setComboBoxEditable(editable)
        box.setTextValue(first)
    value, ok = _ask(parent, title, label, prepare, QInputDialog.textValue)
    return (value, True) if ok else (first, False)


def get_int(parent, title, label, value=0, min=-2147483647, max=2147483647, step=1):     # noqa: A002 – a Qt nevei
    def prepare(box):
        box.setInputMode(QInputDialog.InputMode.IntInput)
        box.setIntRange(min, max)
        box.setIntStep(step)
        box.setIntValue(value)
    number, ok = _ask(parent, title, label, prepare, QInputDialog.intValue)
    return (number, True) if ok else (value, False)


def get_color(native, initial=Qt.GlobalColor.white, parent=None, title="", options=None):
    own = QColorDialog.ColorDialogOption.DontUseNativeDialog
    if options is None or not options & own:                 # a rendszer saját színválasztója
        return native(initial, parent, title) if options is None else native(initial, parent, title, options)
    box = QColorDialog(QColor(initial), parent)
    box.setOptions(options)
    box.setWindowTitle(title)
    try:
        return box.selectedColor() if box.exec() == QDialog.DialogCode.Accepted else QColor()
    finally:
        _drop(box)


def install():
    """Egyszer, induláskor: ettől kezdve minden üzenet- és beviteli ablak üvegkeretes."""
    if getattr(QMessageBox, "kapocs_glass", False):
        return
    QMessageBox.kapocs_glass = True
    for cls in (QDialog, QMessageBox, QInputDialog, QFileDialog, QColorDialog):
        for name in ("exec", "open", "show"):
            if name not in vars(cls) and cls is not QDialog:
                continue                                     # az ősétől örökli, az már be van kötve
            def wrapped(box, *args, _own=getattr(cls, name)):
                dress(box)
                return _own(box, *args)
            setattr(cls, name, wrapped)
    ok, either = QMessageBox.StandardButton.Ok, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    QMessageBox.information = _message(QMessageBox.Icon.Information, ok)
    QMessageBox.warning = _message(QMessageBox.Icon.Warning, ok)
    QMessageBox.critical = _message(QMessageBox.Icon.Critical, ok)
    QMessageBox.question = _message(QMessageBox.Icon.Question, either)
    native = QColorDialog.getColor
    QColorDialog.getColor = staticmethod(lambda *args, **kw: get_color(native, *args, **kw))
    QInputDialog.getText, QInputDialog.getItem = staticmethod(get_text), staticmethod(get_item)
    QInputDialog.getInt, QInputDialog.getMultiLineText = staticmethod(get_int), staticmethod(get_multiline)
