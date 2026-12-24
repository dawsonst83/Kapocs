"""Ikonhoz igazított névsáv, a lista felett kibomló teljes fájlnév és alatta a fájl mérete."""
from . import felulet
from PyQt6.QtCore import QEvent, QRect, QSize, Qt, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QPainter, QColor
from PyQt6.QtWidgets import QWidget
from .fajlikonok import folder_icon


def layout(rect, fm, icon, px):
    media = QSize(256, 160) in icon.availableSizes()
    folder = not media and (icon.cacheKey() == folder_icon().cacheKey() or QSize(192, 192) in icon.availableSizes())
    width = min(rect.width()-6, max(68, round(px*(1.17 if media else .97 if folder else .8))))
    strip = QRect(rect.x()+(rect.width()-width)//2, rect.bottom()-2*fm.height()-11, width, 2*fm.height()+9)
    box = QRect(rect.x(), rect.y()+3, rect.width(), strip.top()-rect.y()-7)
    if media:
        box.setSize(QSize(width, round(width*160/256)))
        box.moveCenter(QRect(rect.x(), rect.y()+3, rect.width(), strip.top()-rect.y()-7).center())
    else:
        size = min(px, box.width(), box.height())
        center = box.center()
        box.setSize(QSize(size, size))
        box.moveCenter(center)
    return box, strip, media


def label_lines(name, fm, width):
    """Két sorban a név elejét és a megkülönböztető végződést tartsuk meg."""
    if fm.horizontalAdvance(name) <= width:
        return [name]
    lo, hi = 0, len(name)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if fm.horizontalAdvance(name[:mid]) <= width:
            lo = mid
        else:
            hi = mid
    if fm.horizontalAdvance(name[lo:]) <= width:
        for i in range(lo, 0, -1):
            if name[i] in " _-" and fm.horizontalAdvance(name[i:]) <= width:
                lo = i
                break
        return [name[:lo], name[lo:].lstrip()]
    return [name[:lo], fm.elidedText(name[lo:], Qt.TextElideMode.ElideLeft, width)]


def expanded(strip, viewport, fm, name, size=""):
    width = min(viewport.width()-2, fm.horizontalAdvance(name)+20)
    left = strip.left() if strip.left()+width < viewport.width() else strip.right()+1-width
    left = max(1, min(left, viewport.width()-width-1))
    height = strip.height()
    if fm.horizontalAdvance(name) > width-16:
        flags = Qt.TextFlag.TextWrapAnywhere | Qt.AlignmentFlag.AlignCenter
        height = max(height, fm.boundingRect(QRect(0, 0, max(1, width-16), 10000), flags, name).height()+12)
    if size:                                                 # a méret külön sorban a név alatt
        height += fm.height()+2
    y = max(0, min(strip.top(), viewport.height()-height))
    return QRect(left, y, width, height)


def size_tag(strip, viewport, fm, size):
    """Rövid névnél csak a méret jelenik meg, a felirat alsó szélén; a nevet nem takarja."""
    width, height = fm.horizontalAdvance(size)+18, fm.height()+4
    left = max(1, min(strip.center().x()-width//2, viewport.width()-width-1))
    return QRect(left, max(0, min(strip.bottom()-fm.height()//3, viewport.height()-height)), width, height)


class FullName(QWidget):
    """Nem vesz el egérkattintást, és nem foglal helyet a rácsban."""
    def __init__(self, view):
        super().__init__(view.viewport())
        self.view = view
        self.size_column = 1                                 # a modell ebben az oszlopban adja a fájl méretét
        self.name, self.size, self.cell, self.whole = "", "", QRect(), False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.animation = QPropertyAnimation(self, b"geometry", self)
        self.animation.setDuration(145)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.hide()
        view.setMouseTracking(True)
        view.viewport().installEventFilter(self)
        view.verticalScrollBar().valueChanged.connect(self.dismiss)
        view.horizontalScrollBar().valueChanged.connect(self.dismiss)
        if view.model() is not None:
            view.model().modelAboutToBeReset.connect(self.dismiss)
            view.model().layoutAboutToBeChanged.connect(self.dismiss)
            view.model().rowsAboutToBeRemoved.connect(self.dismiss)

    def dismiss(self, *_):
        self.animation.stop()
        self.hide()

    def eventFilter(self, obj, event):
        from .common import icon_style
        kind = event.type()
        if kind in (QEvent.Type.Leave, QEvent.Type.Resize, QEvent.Type.Hide,
                    QEvent.Type.MouseButtonPress, QEvent.Type.Wheel):
            self.dismiss()
        elif kind == QEvent.Type.MouseMove and not event.buttons() and icon_style() == "liquid":
            pos = event.position().toPoint()
            if self.isVisible() and self.whole and self.geometry().contains(pos):
                return False
            index = self.view.indexAt(pos)
            if not index.isValid():
                self.dismiss()
                return False
            name = str(index.data() or "")
            rect = self.view.visualRect(index)
            if self.isVisible() and self.cell == rect and self.name == name:
                return False
            self.dismiss()
            fm = self.view.fontMetrics()
            icon = index.data(Qt.ItemDataRole.DecorationRole)
            if not hasattr(icon, "availableSizes"):
                return False
            _, strip, _ = layout(rect, fm, icon, self.view.iconSize().width())
            size = str(index.siblingAtColumn(self.size_column).data() or "")       # mappánál üres
            whole = fm.horizontalAdvance(name) > strip.width()-14
            if not (whole or size) or obj.width() < 30:
                return False
            self.name, self.size, self.cell, self.whole = name, size, rect, whole
            self.target = expanded(strip, obj, fm, name, size) if whole else size_tag(strip, obj, fm, size)
            if not whole:                                    # a felirat alól csúszik elő
                strip = self.target.translated(0, -self.target.height()//2)
            self.setGeometry(strip)
            self.show()
            self.raise_()
            self.animation.setStartValue(strip)
            self.animation.setEndValue(self.target)
            self.animation.setDuration(felulet.duration(145))
            self.animation.start()
        return False

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        painter.setPen(QColor("#c1ebff"))
        painter.setBrush(QColor("#1e4968"))
        radius = min(14, r.height()/2)
        painter.drawRoundedRect(r, radius, radius)
        painter.setFont(self.view.font())
        painter.setPen(QColor("white"))
        area = self.target.translated(-self.x(), -self.y()).adjusted(8, 0, -8, 0)
        if self.size:
            line = self.view.fontMetrics().height()+2
            if self.whole:
                painter.drawText(area.adjusted(0, 0, 0, -line), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWrapAnywhere,
                                 self.name)
                area.setTop(area.bottom()+1-line-3)
                painter.setPen(QColor("#a9dcf5"))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, self.size)
        else:
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWrapAnywhere, self.name)
        painter.end()
