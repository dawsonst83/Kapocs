"""Üvegkeretes párbeszédablakok, a másolás ablakával (atvitel.py) megegyező kinézettel."""
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QDialog, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .common import lucide_pixmap
from .uveglap import icon_ink, ink_bus, paint_backdrop, paint_frame, paint_glass, text_ink

GAP = 12                        # az üvegkeret ennyivel van beljebb az ablak szélénél
MARGINS = (GAP + 18, GAP + 14, GAP + 18, GAP + 16)


class GlassDialog(QDialog):
    """Üvegkeretes ablak; követi a Beállításokban választott szöveg- és ikonszínt."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("glassDialog")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._shades = []
        ink_bus().changed.connect(self.apply_ink)
        self.apply_ink()

    def shade(self, *labels):
        """Árnyék a világos betűk alá, hogy az üvegen is olvashatók legyenek."""
        for label in labels:
            effect = QGraphicsDropShadowEffect(label)
            effect.setBlurRadius(5)
            effect.setOffset(0, 1)
            label.setGraphicsEffect(effect)
            self._shades.append(effect)
        self.apply_ink()

    @staticmethod
    def own_look(*buttons):
        """A Folyékony üveg ikonstílus gombszínei itt nem kellenek: a sötét üvegen nem lennének olvashatók."""
        for button in buttons:
            button.setProperty("keepColor", True)

    def apply_ink(self):
        text = QColor(text_ink())
        light = text.lightness() > 120
        ink = f"rgb({text.red()},{text.green()},{text.blue()})"
        field = "rgba(12,20,30,95)" if light else "rgba(255,255,255,120)"
        self.setStyleSheet(f"""
            QDialog#glassDialog QLabel {{color:{ink}; background:transparent;}}
            QDialog#glassDialog QLabel#glassTitle {{font-size:17px; font-weight:600;}}
            QDialog#glassDialog QPushButton {{color:{ink}; background:rgba(255,255,255,44);
                border:1px solid rgba(255,255,255,115); border-radius:14px; padding:4px 18px; min-height:18px;}}
            QDialog#glassDialog QPushButton:hover {{background:rgba(255,255,255,80);}}
            QDialog#glassDialog QPushButton:pressed {{background:rgba(255,255,255,30);}}
            QDialog#glassDialog QPushButton:focus {{border:1px solid {ink};}}
            QDialog#glassDialog QPlainTextEdit {{color:{ink}; background:{field};
                border:1px solid rgba(255,255,255,90); border-radius:10px; padding:6px;}}
            QDialog#glassDialog QListWidget {{color:{ink}; background:{field}; outline:0;
                border:1px solid rgba(255,255,255,90); border-radius:12px; padding:6px;}}
            QDialog#glassDialog QListWidget::item {{padding:5px 8px; border-radius:8px;}}
            QDialog#glassDialog QListWidget::item:hover {{color:white;
                background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #EEB04A,stop:1 #E07D2C);}}
            QDialog#glassDialog QListWidget::item:selected {{color:white;
                background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #3FC1B0,stop:1 #1E9BA8);}}
            QDialog#glassDialog QScrollBar:vertical {{background:transparent; border:0; width:9px; margin:2px;}}
            QDialog#glassDialog QScrollBar::handle {{background:rgba(255,255,255,110); border-radius:3px;
                min-height:28px;}}
            QDialog#glassDialog QScrollBar::add-line, QDialog#glassDialog QScrollBar::sub-line {{height:0;}}
            QDialog#glassDialog QScrollBar::add-page, QDialog#glassDialog QScrollBar::sub-page
                {{background:transparent;}}
            QDialog#glassDialog QProgressBar {{background:rgba(255,255,255,45); border:1px solid rgba(255,255,255,115);
                border-radius:7px; min-height:14px; max-height:14px;}}
            QDialog#glassDialog QProgressBar::chunk {{background:#5FB4F0; border-radius:6px;}}
        """)
        for effect in self._shades:
            effect.setColor(QColor(20, 35, 45, 170 if light else 0))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_backdrop(p, self.rect())
        paint_frame(p, QRectF(self.rect()).adjusted(GAP, GAP - 2, -GAP, -GAP))
        p.end()


class _Tile(QLabel):
    """Kis üveglap egy vonalas ikonnal."""

    def __init__(self, icon):
        super().__init__()
        self.icon = icon
        self.setFixedSize(58, 58)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        paint_glass(p, self.width(), self.height(), 14)
        pm = lucide_pixmap(self.icon, 60, icon_ink())
        if pm is not None:
            p.drawPixmap(self.rect().adjusted(14, 14, -14, -14), pm)
        p.end()


class GlassQuestion(GlassDialog):
    """Igen / Nem kérdés, amely mellett a Kapocs használható marad. Az Esc és a bezárás: nem."""

    def __init__(self, parent, title, name, question, icon="usb"):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowTitle(title)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*MARGINS)
        lay.setSpacing(14)
        lay.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(_Tile(icon))
        column = QVBoxLayout()
        column.setSpacing(3)
        self.name, self.question = QLabel(), QLabel(question)
        self.name.setTextFormat(Qt.TextFormat.PlainText)         # a meghajtó neve ne érvényesüljön formázásként
        self.name.setObjectName("glassTitle")
        self.name.setText(name)
        for label in (self.name, self.question):
            label.setWordWrap(True)
            label.setFixedWidth(290)
            column.addWidget(label)
        head.addLayout(column)
        lay.addLayout(head)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        self.yes, self.no = QPushButton("Igen"), QPushButton("Nem")
        self.own_look(self.yes, self.no)
        self.yes.clicked.connect(self.accept)
        self.no.clicked.connect(self.reject)
        self.yes.setDefault(True)
        for button in (self.yes, self.no):
            button.setMinimumWidth(92)
            row.addWidget(button)
        lay.addLayout(row)
        self.shade(self.name, self.question)
