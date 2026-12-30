"""A lebegő felirat: minden ablak, a teljes képernyős videó fölött is. Húzható, a stílusa a beállításokból jön."""
import json

from PyQt6.QtCore import QPoint, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QTextLayout, QTextOption
from PyQt6.QtWidgets import QMenu

from ..kis_merok import EVERYTHING, Arnyek, Lebego
from ..nyelv import tr
from .beallitasok import BACKS, COLORS, SIZES


class Movable(Lebego):
    """Húzható lebegő ablak. Húzás közben egy árnykép mutatja az új helyet, elengedéskor kerül oda."""

    def __init__(self, screen, width, height, floater):
        super().__init__(screen, 60, EVERYTHING, floater)
        self.setFixedSize(width, height)
        self.press = self.ghost = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def dropped(self, spot):
        """Elengedve: a leszármazott megjegyzi a helyet."""

    def inside(self, spot):
        area = self.screen().geometry().size()
        return QPoint(max(0, min(spot.x(), area.width() - self.width())), max(0, min(spot.y(), area.height() - self.height())))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if self.press is None:
            return
        spot = self.inside(self.spot + event.position().toPoint() - self.press)
        if self.ghost is None:
            if (event.position().toPoint() - self.press).manhattanLength() < 6:
                return
            self.ghost = Arnyek(self.grab(), self.screen(), 60, EVERYTHING, self.floater)
            self.ghost.setFixedSize(self.size())
            self.ghost.put(spot)
            self.ghost.show()
        self.ghost.put(spot)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.press is not None:
            if self.ghost is not None:
                spot = self.inside(self.spot + event.position().toPoint() - self.press)
                self.put(spot)
                self.dropped(spot)
            self.drop_ghost()

    def drop_ghost(self):
        self.press = None
        if self.ghost is not None:
            self.ghost.hide()
            self.ghost.deleteLater()
            self.ghost = None

    def hideEvent(self, event):
        self.drop_ghost()
        super().hideEvent(event)


def saved_place(text, screens):
    """(képernyő, x, y) a mentett helyből, vagy None; a már nem csatlakozó képernyőé nem érvényes."""
    try:
        name, x, y = json.loads(text)
        screen = next(s for s in screens if s.name() == name)
        return screen, int(x), int(y)
    except (ValueError, TypeError, StopIteration):
        return None


class Subtitle(Movable):
    """Fent halványabban az eredeti, alatta a magyar szöveg. A helye az alsó széle közepe: a szöveggel felfelé nő."""
    PAD, GAP = 18, 6

    def __init__(self, owner, screen, floater):
        super().__init__(screen, 200, 60, floater)
        self.owner, self.options = owner, owner.options
        self.setWindowTitle("Kapocs – Élő felirat")
        self.setAccessibleName(tr("Élő felirat"))
        self.original = self.text = ""
        self.lines = []
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)
        if self.options["atkattinthato"]:
            self.setWindowFlag(Qt.WindowType.WindowTransparentForInput)

    # --- tartalom
    def show_text(self, original, text, seconds):
        self.timer.stop()
        if not text:
            self.hide()
            return
        self.original, self.text = original if self.options["eredeti_szoveg"] else "", text
        self.arrange()
        self.setAccessibleDescription(text)
        self.show()
        if seconds < 3600:
            self.timer.start(round(seconds * 1000))

    def _font(self, small):
        size = next(s[2] for s in SIZES if s[0] == self.options["betu"])
        font = QFont(self.font())
        font.setPixelSize(max(12, round(size * (0.68 if small else 1))))
        font.setWeight(QFont.Weight.Medium if small else QFont.Weight.DemiBold)
        return font

    @staticmethod
    def _wrapped(text, font, width) -> list:
        layout, rows = QTextLayout(text, font), []
        layout.setTextOption(QTextOption(Qt.AlignmentFlag.AlignLeft))
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(width)
            rows.append(text[line.textStart():line.textStart() + line.textLength()].strip())
        layout.endLayout()
        return rows

    def arrange(self):
        """A sorok, az ablak mérete és helye a szöveghez."""
        area = self.screen().geometry().size()
        most = min(area.width() - 40, max(420, min(1500, round(area.width() * 0.62)))) - 2 * self.PAD
        self.lines, height, wide = [], self.PAD * 0.7, 0
        for text, small in ((self.original, True), (self.text, False)):
            if not text:
                continue
            font = self._font(small)
            metrics = QFontMetricsF(font)
            for row in self._wrapped(text, font, most)[-3:]:           # három sornál több nem fér az olvasó szemébe
                self.lines.append((row, small, height + metrics.ascent()))
                height += metrics.height()
                wide = max(wide, metrics.horizontalAdvance(row))
            height += self.GAP if small else 0
        self.setFixedSize(min(area.width(), round(wide) + 2 * self.PAD + 4), round(height + self.PAD * 0.7))
        middle, bottom = self.owner.subtitle_place(self.screen())
        self.put(self.inside(QPoint(middle - self.width() // 2, bottom - self.height())))
        self.update()

    def dropped(self, spot):
        self.options["felirat_hely"] = json.dumps([self.screen().name(), spot.x() + self.width() // 2, spot.y() + self.height()])

    # --- rajz
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        back, ink = QColor(self.options["hatter"]), QColor(self.options["szin"])
        back.setAlphaF(self.options["fedes"] / 100)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(back)
        p.drawRoundedRect(QRectF(self.rect()), 14, 14)
        edge = QColor("#000000" if ink.lightness() > 110 else "#FFFFFF")
        for row, small, base in self.lines:
            font = self._font(small)
            shape = QPainterPath()
            shape.addText((self.width() - QFontMetricsF(font).horizontalAdvance(row)) / 2, base, font, row)
            edge.setAlphaF(0.75)
            p.strokePath(shape, self._pen(edge, 3.2 if not small else 2.4))
            ink.setAlphaF(0.78 if small else 1.0)
            p.fillPath(shape, ink)
        p.end()

    @staticmethod
    def _pen(color, width):
        return QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)

    # --- menü
    def contextMenuEvent(self, event):
        self.drop_ghost()
        menu = QMenu(self)
        for title, key, rows in (("Betűméret", "betu", [(s[0], s[1]) for s in SIZES]), ("Betűszín", "szin", COLORS), ("Háttér", "hatter", BACKS)):
            sub = menu.addMenu(title)
            for value, name in rows:
                action = sub.addAction(tr(name), lambda k=key, v=value: self.owner.set_look(k, v))
                action.setCheckable(True)
                action.setChecked(self.options[key] == value)
        menu.addAction("Vissza az alsó szélre", lambda: self.owner.set_look("felirat_hely", ""))
        menu.addSeparator()
        menu.addAction("Lebegő felirat elrejtése", lambda: self.owner.set_look("lebego", False))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(event.globalPos())


def default_place(screen):
    """Alul középen, a panel és a lejátszó gombjai fölött."""
    area, usable = screen.geometry(), screen.availableGeometry()
    return area.width() // 2, min(usable.bottom() - area.top(), area.height() - 1) - round(area.height() * 0.09)
