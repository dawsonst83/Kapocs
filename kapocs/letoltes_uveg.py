"""A letöltési kártyák közös üvegfelülete és élő előnézete."""
from . import felulet
from PyQt6.QtCore import Qt, QRectF, QPoint
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSlider,
                             QButtonGroup, QVBoxLayout)

PRESETS = (
    ("Kristálytiszta (Aero)", "#2588dc", 16, 3),
    ("Enyhén fagyott", "#abcde8", 34, 9),
    ("Smaragd", "#17b89e", 23, 4),
    ("Kék-türkiz", "#0fbddd", 28, 5),
)


class CardGlass(QFrame):
    def __init__(self, page, settings):
        super().__init__(page)
        self.page, self.settings = page, settings
        self.cache = None
        self.setObjectName("glassOptions")
        self.setStyleSheet("""
        QFrame#glassOptions {border:1px solid rgba(164,210,239,145); border-radius:14px;
          background:rgba(78,133,173,35);}
        QSlider::groove:horizontal {height:5px; background:rgba(112,162,200,125);
          border:1px solid rgba(187,225,249,150); border-radius:3px;}
        QSlider::sub-page:horizontal {background:#359fce; border-radius:3px;}
        QSlider::handle:horizontal {width:16px; margin:-6px 0; border-radius:7px;
          border:1px solid #e6f8ff; background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 white,stop:1 #47baf5);}
        QSlider::handle:horizontal:disabled {background:#7993a5;}
        """)
        self.presets = QButtonGroup(self)
        layout = QVBoxLayout(self)
        choices = QHBoxLayout()
        layout.addLayout(choices)
        for i, (name, *_) in enumerate(PRESETS):
            button = QPushButton(name)
            button.setCheckable(True)
            self.presets.addButton(button, i)
            choices.addWidget(button)
        choices.addStretch()
        row = QHBoxLayout()
        layout.addLayout(row)
        self.cover = self.slider(row, "Háttérfedés", 85, "%")
        self.blur = self.slider(row, "Homályosítás", 18, " px")
        self.choose(self.read("preset", 0, len(PRESETS)-1))
        self.cover.setValue(self.read("cover", self.cover.value(), 85))
        self.blur.setValue(self.read("blur", self.blur.value(), 18))
        self.presets.idClicked.connect(self.choose)
        self.cover.valueChanged.connect(self.refresh)
        self.blur.valueChanged.connect(self.refresh)
        self.hide()

    def read(self, key, default, limit):
        try:
            return max(0, min(limit, int(self.settings.value("downloads/glass/" + key, default))))
        except (ValueError, TypeError):
            return default

    def slider(self, row, name, maximum, unit):
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setAccessibleName(name)
        slider.setRange(0, maximum)
        value = QLabel("0" + unit)
        value.setMinimumWidth(44)
        slider.valueChanged.connect(lambda n: value.setText(str(n) + unit))
        row.addWidget(QLabel(name))
        row.addWidget(slider, 1)
        row.addWidget(value)
        return slider

    def choose(self, i):
        self.presets.button(i).setChecked(True)
        _, _, cover, blur = PRESETS[i]
        self.cover.setValue(cover)
        self.blur.setValue(blur)
        if self.isVisible():
            self.refresh()

    def refresh(self):
        for key, value in (("preset", self.presets.checkedId()), ("cover", self.cover.value()),
                           ("blur", self.blur.value())):
            self.settings.setValue("downloads/glass/" + key, value)
        for card in self.page.cards_by_id.values():
            card.update()

    def background(self):
        central = getattr(self.page.window(), "central", None)
        if getattr(central, "transparent_home", False) or getattr(central, "page_boundary", None) is not None:
            return None
        if not getattr(central, "enabled", False) or not hasattr(central, "background"):
            return None
        return central

    def showEvent(self, event):
        super().showEvent(event)
        enabled = self.background() is not None
        self.blur.setEnabled(enabled)
        self.blur.setToolTip("" if enabled else "A homályosításhoz kapcsold be a Kapocs saját üveghátterét.")

    def paint_blur(self, p, card, shape):
        central = self.background()
        radius = self.blur.value()
        if not radius or central is None or not central.isAncestorOf(card):
            return
        source = central.background()
        key = (source.cacheKey(), radius, central.width(), central.height())
        if self.cache is None or self.cache[0] != key:
            smooth = Qt.TransformationMode.SmoothTransformation
            small = source.scaled(max(1, central.width() // (radius+1)),
                                  max(1, central.height() // (radius+1)),
                                  Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
            small.setDevicePixelRatio(1)
            self.cache = key, small
        p.save()
        p.setClipPath(shape)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pos = card.mapTo(central, QPoint())
        p.drawPixmap(central.rect().translated(-pos), self.cache[1])
        p.restore()


def shine_band(width, phase):
    """Egy kör alatt a teljes kitöltést bejárja, a két végén kifut a képből."""
    radius = min(54, max(10, width // 12))
    return round((width + 2 * radius) * phase) - radius, radius


def progress_color(card):
    state = getattr(card.item, "state", "")
    if state == "error":
        return "#ed414b"
    if card._tone == "green":
        return None
    if state in ("paused", "waiting"):
        return "#ff9428"
    return "#00c65b"


def paint_card(card, dark):
    options = getattr(card.page, "card_glass", None)
    preset = PRESETS[options.presets.checkedId() if options else 0]
    cover = options.cover.value() if options else preset[2]
    p = QPainter(card)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = QRectF(card.rect()).adjusted(.8, .8, -.8, -.8)
    shape = QPainterPath()
    shape.addRoundedRect(rect, 14, 14)
    if options:
        options.paint_blur(p, card, shape)
    # A hagyományos kártya „green” állapota a befejezett letöltés.
    color = progress_color(card)
    tint = QColor(color or "transparent")
    body = QColor("#041930" if dark else "#f5fbff")
    body.setAlpha(felulet.alpha("cards", round(cover*2.55)))
    p.fillPath(shape, body)
    width = card.fill_width() if color else 0
    if width:
        p.save()
        p.setClipRect(0, 0, width, card.height())
        tint.setAlpha(128)
        p.fillPath(shape, tint)
        if card.shine.isActive() and card._can_shine():
            x, radius = shine_band(width, card.shine_phase)
            light = QLinearGradient(x - radius, 0, x + radius, 0)
            for pos, opacity in ((0, 0), (.36, 55), (.5, 160), (.64, 55), (1, 0)):
                light.setColorAt(pos, QColor(230, 255, 249, opacity))
            p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
            p.fillRect(x - radius, 0, 2 * radius, card.height(), light)
        p.restore()
    # Az áttetsző kártyán a háttérkép ne nyelje el az apró feliratokat.
    veil = QColor("#031528" if dark else "#f5fbff")
    veil.setAlpha(felulet.alpha("cards", max(0, round((70 - cover) * 1.9))))
    p.fillPath(shape, veil)
    gleam = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    for at, alpha in ((0, 118), (.18, 24 if dark else 54), (.46, 9), (1, 0)):
        gleam.setColorAt(at, QColor(226, 246, 255, alpha))
    p.fillPath(shape, gleam)
    if 0 < width < card.width():
        p.save()
        p.setClipPath(shape)
        p.fillRect(0, card.height()-4, width, 3, tint.lighter(125) if dark else tint.darker(135))
        p.restore()
    if color and card.item.state in ("error", "paused", "waiting"):
        p.save()
        p.setClipPath(shape)
        p.fillRect(1, 1, 5, card.height() - 2, QColor(color))
        p.restore()
    card.paint_flow(p, shape)
    edge = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    edge.setColorAt(0, QColor(255, 255, 255, 220))
    edge.setColorAt(1, QColor(196, 230, 255, 155) if dark else QColor(56, 121, 165, 165))
    p.setPen(QPen(edge, 1.25))
    p.drawPath(shape)
    p.end()
