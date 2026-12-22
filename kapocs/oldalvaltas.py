"""Felfelé lapozás a bal oldalsáv belső oldalain."""

from . import felulet
from PyQt6 import sip
from PyQt6.QtCore import QElapsedTimer, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter
from PyQt6.QtWidgets import QWidget

from .prizma_inditas import smooth, snapshot


SLIDE_MS = 540
TAB_SLIDE_MS = 160
SHINE_START = 0.43
SHINE_SECONDS = 1.44


class Slide(QWidget):
    def __init__(self, stack, previous):
        super().__init__(stack)
        self.stack = stack
        self.page = stack.currentWidget()
        self.previous = previous
        self.elapsed = QElapsedTimer()
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.tick)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setGeometry(stack.rect())
        self.t = 0.0
        self.show()
        self.raise_()
        self.elapsed.start()
        self.timer.start()
        self.tick()

    def tick(self):
        if self.stack.currentWidget() is not self.page or not self.stack.isVisible():
            self.stop()
            return
        self.frame(self.elapsed.elapsed() * felulet.speed() / 1000)

    def frame(self, t):
        if t >= SHINE_START + SHINE_SECONDS:
            self.stop()
            return
        self.t = t
        self.setGeometry(self.stack.rect())
        self.yoffset = round(self.height() * (1 - smooth(t * 1000 / SLIDE_MS)))
        self.page.move(0, self.yoffset)
        self.update()

    def stop(self):
        self.timer.stop()
        if not sip.isdeleted(self.page):
            self.page.move(0, 0)
        if getattr(self.stack, "slide", None) is self:
            self.stack.slide = None
        self.hide()
        self.deleteLater()

    def paintEvent(self, event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        if self.yoffset > 0:
            p.save()
            p.setClipRect(0, 0, w, self.yoffset)
            p.setOpacity(1 - smooth(self.t / 0.51))
            p.drawPixmap(0, self.yoffset - h, self.previous)
            p.restore()
        if self.t > SHINE_START:
            x = (w + h * 0.55 + w * 0.4) * (self.t - SHINE_START) / SHINE_SECONDS - w * 0.2
            g = QLinearGradient(x - w * 0.15, 0, x + w * 0.15, w * 0.165)
            for pos, alpha in ((0, 0), (0.38, 15), (0.5, 68), (0.62, 28), (1, 0)):
                g.setColorAt(pos, QColor(225, 246, 255, alpha))
            p.fillRect(QRectF(self.rect()), g)
        p.end()


def slides_enabled(settings):
    return (settings.value("glass/slide_pages", True, type=bool)
            and not settings.value("glass/reduced", False, type=bool))


def select_side(win, index):
    stack = win.stack
    if getattr(stack, "slide", None):
        stack.slide.stop()
    enabled = (
        not (index == win.home_index == stack.currentIndex())
        and stack.isVisible()
        and not win.ctrl.locked
        and slides_enabled(win.settings)
    )
    old = stack.currentWidget()
    outgoing = snapshot(old) if enabled and old is not None else None
    win.select(win.first_send_index() if index == win.remote_index else index)
    if outgoing is not None and stack.currentWidget() is not old and not win.ctrl.locked:
        stack.slide = Slide(stack, outgoing)
